"""One JuPedSim simulation over one walkable area, with the fixes for jams learned so far.

JuPedSim (Collision Free Speed Model V2) computes every step. This class only sets where
people aim, keeps a record, and frees people who get squeezed.
"""
from dataclasses import dataclass
from math import cos, dist, pi, sin

import jupedsim as jps
import jupedsim.native as native
from shapely import Point
from shapely.ops import nearest_points

from . import apart
from .routing import Router

TIME_GAP = .55
WALL_REPULSION_RANGE = .04     # JuPedSim adds this margin on top of the body
CHECK_EVERY = 3.0              # seconds between stall checks for one person
STALLED_MOVE = .13             # moving less than this (m) between checks counts as stalled
PRESSED_CHECKS = 10            # stalled this many checks (30 s) with their body overlapping a wall: pressed into it
PRESSED_RADIUS = .12           # m: someone pressed into a wall may turn fully sideways, down to this, until they are clear of it
SHRINK_STEP = .006             # m of radius given up per check while squeezed
MIN_BODY_FRACTION = .75        # never shrink below this share of the real radius
RECORD_EVERY = .2              # seconds between recorded positions
STANDOFF_CHECKS = 2            # stalled this many checks in a row before stepping aside
CORNER_CHECKS = 4              # checks in a row both are stalled before two heading at each other count as a stand-off
PATIENCE = 3.                  # s: the longest anyone waits for a body of the neighbouring simulation (apart.py)
RELEASE_PATIENCE = 9.          # s: the longest someone waits to step out of a stair onto a spot another body holds
STEP_ASIDE = .5                # m to move away from the other person
STEP_ASIDE_FOR = 1.5           # seconds to stay there
QUEUING_BELOW = .15            # m/s: someone moving slower than this is standing in a queue
EXIT_OVERSHOOT = .12           # m: people leaving a stair aim this far beyond the hand-over line
# Slowing down in crowds (plan.md section 4, "Decided"): above 0.54 people/m2 free speed is multiplied by
# (1 - 0.266 D) / (1 - 0.266 * 0.54), clamped to [0, 1]; it reaches zero near 3.76 people/m2. D is the local
# density measured as the people within DENSITY_RADIUS of a person, counting the person, over the disc's area.
# The constants are the SFPE hydraulic model scaled to the thesis speeds (verify against the handbook edition).
DENSITY_SLOWDOWN = True
DENSITY_FROM = .54
DENSITY_SLOPE = .266
DENSITY_RADIUS = 1.5           # m
DENSITY_EVERY = 1.0            # seconds between density readings for one person
SPEED_UP = 1.0                 # m/s per second a person may speed up by
SLOW_DOWN = 1.5                # m/s per second a person may slow down by


@dataclass
class Slot:
    """What this region remembers about one person who is inside it."""
    agent: int
    goal: tuple
    line: object = None            # an entrance line: reaching it anywhere counts as arriving
    last_check: tuple = None
    full_radius: float = None      # set while the body is shrunk
    at_goal: bool = False
    stalls: int = 0                # checks in a row with no progress
    walking: float = 1.            # how fast they actually moved over the last tick (m/s)
    last_point: tuple = None
    swaps: int = 0                 # checks in a row aiming at the spot another person is standing on, and they at mine
    aside_until: float = 0.        # while time is below this, steer for aside_to
    aside_to: tuple = None
    speed: float = 0.              # the speed they are walking at now; it changes gradually
    dormant: bool = False          # standing where they are, not yet responding to the alarm
    crowd_factor: float = 1.       # the share of free speed the local density allows (SFPE, plan.md section 4)
    surface: float = None          # the free speed of the ground they were on at the last step
    waiting_since: float = None    # set while a body of the neighbouring simulation is in their way (apart.py)


def crowd_factor(density):
    """The share of free walking speed that a local density of `density` people/m2 allows."""
    if density <= DENSITY_FROM:
        return 1.
    return max(0., min(1., (1. - DENSITY_SLOPE * density) / (1. - DENSITY_SLOPE * DENSITY_FROM)))


class Region:
    def __init__(self, area, name="region", dt=.04, speed_at=None, z_at=None, reach=.5, slows_in=None):
        """`speed_at(point, person)` and `z_at(point)` let a stair change speed and height.

        A person within `reach` metres of their goal counts as having arrived.
        """
        self.area, self.name, self.dt, self.time, self.ticks, self.reach = area, name, dt, 0., 0, reach
        builder = native.GeometryBuilder()
        for part in ([area] if area.geom_type == "Polygon" else list(area.geoms)):
            builder.add_accessible_area(list(part.exterior.coords)[:-1])
            for hole in part.interiors:
                builder.exclude_from_accessible_area(list(hole.coords)[:-1])
        self.sim = native.Simulation(model=native.CollisionFreeSpeedModelV2Builder().build(),
                                     geometry=builder.build(), dt=dt)
        self.stage = self.sim.add_direct_steering_stage()
        self.journey = self.sim.add_journey(native.JourneyDescription([self.stage]))
        self.router = Router(area)
        self.edges = area.boundary
        self._inner = {}           # body radius -> the area a body of that size can stand in
        self.slots = {}            # person id -> Slot
        self.owner = {}            # JuPedSim agent id -> person id
        self.people = {}           # person id -> Person
        self.squeezed = set()      # everyone who ever had to turn their shoulders
        self.in_way = {}           # person id -> (speed allowed, point to step back from or None), set by apart.look
        self.speed_at = speed_at or (lambda point, person: person.speed)
        self.slows_in = slows_in            # where the crowd slowdown applies (None: everywhere)
        self.z_at = z_at or (lambda point: 0.)
        self.check_ticks = round(CHECK_EVERY / dt)
        self.record_ticks = round(RECORD_EVERY / dt)
        self.density_ticks = round(DENSITY_EVERY / dt)

    def try_add(self, person, point, goal, line=None, speed=None, dormant=False):
        """Put a person in at `point`. Returns False if there is no room for their body there.

        `goal` is where they steer. If `line` (something with distance_to(point)) is given,
        they count as arrived as soon as they are within `reach` of the line, anywhere along it.
        `speed` is the speed they arrive with (from the region they came from). They then speed up
        or slow down to the speed here at a walking pace, not all at once.
        """
        start_speed = 0. if dormant else (self.speed_at(point, person) if speed is None else speed)
        params = jps.CollisionFreeSpeedModelV2AgentParameters(
            position=tuple(point), radius=person.radius, desired_speed=start_speed,
            time_gap=TIME_GAP, range_geometry_repulsion=WALL_REPULSION_RANGE,
            stage_id=self.stage, journey_id=self.journey)
        try:
            agent = self.sim.add_agent(params.as_native())
        except RuntimeError as error:
            if "Model constraint violation" not in str(error):
                raise
            return False
        self.slots[person.id] = Slot(agent, tuple(goal), line, speed=start_speed, dormant=dormant)
        self.owner[agent] = person.id
        self.people[person.id] = person
        person.history.append((self.time, point[0], point[1], self.z_at(point), self.name))
        return True

    def add(self, person, point, goal, line=None):
        if not self.try_add(person, point, goal, line):
            raise ValueError(f"No room for person {person.id} at {point} in {self.name}")

    def remove(self, person):
        slot = self.slots.pop(person.id)
        self.owner.pop(slot.agent, None)
        self.people.pop(person.id)
        self.router.forget(person.id)
        self.sim.mark_agent_for_removal(slot.agent)

    def standing_near(self, point, distance):
        """How many people within `distance` of `point` are hardly moving: a queue."""
        count = 0
        for other in self.sim.agents_in_range(tuple(point), distance):
            person_id = self.owner.get(other)
            if person_id is not None and self.slots[person_id].walking < QUEUING_BELOW:
                count += 1
        return count

    def clear_spot(self, point, radius):
        """`point` itself if a body fits there, otherwise the nearest place where it does."""
        inner = self._inner.setdefault(round(radius, 3), self.area.buffer(-(radius + .02)))
        if inner.is_empty or inner.covers(Point(point)):
            return tuple(point)
        return tuple(nearest_points(inner, Point(point))[0].coords[0])

    def set_closed(self, polygon):
        """Tell this region which ground is closed (a polygon or None). People route around it."""
        return self.router.close(polygon)

    def set_goal(self, person, goal, line=None):
        """Send someone somewhere else. The router makes a new route the next time it is allowed to."""
        slot = self.slots[person.id]
        slot.goal, slot.line, slot.at_goal = tuple(goal), line, False

    def wake(self, person, goal, line=None):
        """A person who was standing still starts to respond: from now on they walk to `goal`."""
        slot = self.slots[person.id]
        slot.dormant = False
        person.started_at = self.time
        self.set_goal(person, goal, line)
        person.history.append((self.time, *self.position(person), self.z_at(self.position(person)), self.name))

    def current_speed(self, person):
        return self.slots[person.id].speed

    def hold(self, person):
        """A person has left for another simulation. Their body stays here, standing still, so the people
        behind do not walk into the place they have just left while their new body is still there. Pass
        what this returns to `release` when they have moved on."""
        slot = self.slots.pop(person.id)
        self.owner.pop(slot.agent, None)
        self.people.pop(person.id)
        self.router.forget(person.id)
        body = self.sim.agent(slot.agent)
        body.model.desired_speed = 0.
        body.target = tuple(body.position)
        return slot.agent, tuple(body.position)

    def release(self, agent):
        self.sim.mark_agent_for_removal(agent)

    def position(self, person):
        return tuple(self.sim.agent(self.slots[person.id].agent).position)

    def waiting_at_goal(self):
        """People who reached their goal and are waiting for the next step."""
        return [self.people[i] for i, slot in self.slots.items() if slot.at_goal]

    def _free_space(self, slot, point):
        """Distance from a person's centre to the nearest wall or neighbouring body."""
        room = self.edges.distance(Point(point))
        for other in self.sim.agents_in_range(point, 1.):
            if other != slot.agent:
                body = self.sim.agent(other)
                room = min(room, dist(point, tuple(body.position)) - body.model.radius)
        return room

    def _turn_shoulders(self, person, slot, agent, point):
        """A squeezed person turns their shoulders: shrink a little, never below 75%, then recover."""
        radius = agent.model.radius
        base = slot.full_radius or radius
        room = self._free_space(slot, point)
        if room <= radius + .002:
            smaller = max(MIN_BODY_FRACTION * base, min(radius - SHRINK_STEP, room - .004))
            if smaller < radius:
                slot.full_radius = base
                self.squeezed.add(person.id)
                agent.model.radius = smaller
                agent.model.range_geometry_repulsion = .005    # the margin must not use up the gap
        if slot.stalls >= PRESSED_CHECKS:
            wall = self.edges.distance(Point(point))
            if wall < agent.model.radius:                      # JuPedSim can leave two such people with no speed for ever
                slot.full_radius = slot.full_radius or radius
                self.squeezed.add(person.id)
                agent.model.radius = max(PRESSED_RADIUS, wall - .004)
                agent.model.range_geometry_repulsion = .005
        elif slot.full_radius and room > base + .02:
            agent.model.radius = slot.full_radius
            agent.model.range_geometry_repulsion = WALL_REPULSION_RANGE
            slot.full_radius = None

    def _step_aside(self, person, slot, agent, point):
        """Break a stand-off. Two people aiming at the same point (typically the middle of a door)
        from opposite sides can wait for each other for ever without touching. The one with the
        higher id steps back a little and lets the other through. It is a stand-off only if each
        is heading toward the other; the person behind someone in a queue is not, because the
        person ahead is walking away."""
        heading = (agent.target[0] - point[0], agent.target[1] - point[1])
        length = dist(point, agent.target) or 1.
        for other_id in self.sim.agents_in_range(point, 1.):
            owner = self.owner.get(other_id)
            other_slot = self.slots.get(owner)
            if other_slot is None or other_id == slot.agent or owner > person.id or max(other_slot.stalls, other_slot.swaps) < STANDOFF_CHECKS:
                continue
            other = self.sim.agent(other_id)
            there = tuple(other.position)
            gap = (there[0] - point[0], there[1] - point[1])
            theirs = (other.target[0] - there[0], other.target[1] - there[1])
            converging = heading[0] * gap[0] + heading[1] * gap[1] > 0 and theirs[0] * gap[0] + theirs[1] * gap[1] < 0
            # heading for the same spot (a door), or both stuck for a long time while heading at each other (a wall
            # corner, where the two aims can be farther apart). Only for a long time: a doorway queue pauses briefly.
            long_stuck = min(slot.stalls, other_slot.stalls) >= CORNER_CHECKS
            if converging and (dist(agent.target, other.target) < .8 or long_stuck):
                spot = self._room_to_step_aside(point, there, heading, length)
                if spot:
                    slot.aside_until, slot.aside_to = self.time + STEP_ASIDE_FOR, spot
                    return

    def _swapping(self, agent, point):
        """Is someone close by aiming for where I stand while I aim for where they stand? Two people can
        shuffle round each other like that for ever without ever standing still. A queue is not that:
        the person ahead is not aiming back at the person behind."""
        for other_id in self.sim.agents_in_range(point, 1.):
            other = self.sim.agent(other_id)
            if other_id != agent.id:
                there = tuple(other.position)
                if dist(agent.target, there) < dist(agent.target, point) and dist(other.target, point) < dist(other.target, there):
                    return True
        return False

    def _room_to_step_aside(self, point, other, heading, length):
        """The best clear spot to step to: farther from the other person, and not toward the door."""
        best = None
        here = dist(point, other)
        for k in range(8):
            angle = k * pi / 4
            direction = (cos(angle), sin(angle))
            if (direction[0] * heading[0] + direction[1] * heading[1]) / length > .2:
                continue
            spot = (point[0] + direction[0] * STEP_ASIDE, point[1] + direction[1] * STEP_ASIDE)
            gain = dist(spot, other) - here
            if gain > .1 and any(part.covers(Point(spot)) for part, _, _ in self.router.parts):
                if best is None or gain > best[0]:
                    best = (gain, spot)
        return best[1] if best else None

    def _aim(self, slot, point, agent):
        """Where to aim. For a hand-over line it is the nearest point on it: people walk straight at the
        line from where they are, not to a lane chosen in advance that may lie back the way they came."""
        line = slot.line
        if line is None or not getattr(line, "through", 0):
            return slot.goal
        aim = line.point(line.fraction_of(point, slot.full_radius or agent.model.radius))    # where the whole body fits:
        # a shrunk person aiming by their small body walks to the very end of a gate, where the next region cannot take them
        if line.through < 0:                     # an exit line: aim a little past it, or people slow to a crawl just short of it
            return (aim[0] + line.inward[0] * line.through * EXIT_OVERSHOOT, aim[1] + line.inward[1] * line.through * EXIT_OVERSHOOT)
        return aim

    def _give_way(self, person_id, slot):
        """How fast this person may walk with a body of the neighbouring simulation in their way (apart.py), and,
        if they are waiting for it and may step back, the point to step back from."""
        allowed, other = self.in_way.get(person_id, (None, None))
        if allowed is None:
            slot.waiting_since = None
            return slot.speed, None
        if allowed <= apart.STOPPED and slot.waiting_since is None:
            slot.waiting_since = self.time
        if slot.waiting_since is None:
            return min(slot.speed, allowed), None
        if self.time - slot.waiting_since >= PATIENCE:        # held long enough: a brief brush is better than standing for ever
            return slot.speed, None
        return min(slot.speed, allowed), other

    def step(self, remove_on_arrival=False):
        """Advance one tick. With remove_on_arrival, people who reach their goal leave for good."""
        self.ticks += 1
        for person_id, slot in list(self.slots.items()):
            person = self.people[person_id]
            agent = self.sim.agent(slot.agent)
            point = tuple(agent.position)
            if slot.dormant:                     # still waiting for the alarm to reach them
                agent.model.desired_speed = 0.
                agent.target = point
                slot.walking = 0.
                continue
            slot.walking = dist(point, slot.last_point) / self.dt if slot.last_point else 1.
            slot.last_point = point
            slot.at_goal = (slot.line.distance_to(point) if slot.line else dist(point, slot.goal)) <= self.reach
            if slot.at_goal:
                if remove_on_arrival:
                    person.arrived_at = self.time
                    person.history.append((self.time, *point[:2], self.z_at(point), self.name))
                    self.remove(person)
                    continue
                agent.model.desired_speed = self._give_way(person_id, slot)[0]    # still creeping to their spot, or waiting
                continue
            if (self.ticks + person.id) % self.check_ticks == 0:
                stalled = slot.last_check is not None and dist(point, slot.last_check) < STALLED_MOVE
                slot.stalls = slot.stalls + 1 if stalled else 0
                if stalled or slot.full_radius:
                    self._turn_shoulders(person, slot, agent, point)
                slot.swaps = slot.swaps + 1 if self._swapping(agent, point) else 0
                if max(slot.stalls, slot.swaps) >= STANDOFF_CHECKS and slot.aside_until <= self.time:
                    self._step_aside(person, slot, agent, point)
                slot.last_check = point
            if DENSITY_SLOWDOWN and (self.ticks + person.id) % self.density_ticks == 0:
                density = sum(1 for _ in self.sim.agents_in_range(point, DENSITY_RADIUS)) / (pi * DENSITY_RADIUS ** 2)    # includes themselves
                slot.crowd_factor = crowd_factor(density) if (self.slows_in is None or self.slows_in(point)) else 1.
            surface = self.speed_at(point, person)
            if slot.surface and surface != slot.surface:     # onto or off a flight: the new ground's speed applies at once
                slot.speed *= surface / slot.surface         # (they keep the same share of it: crowding, starting off)
            slot.surface = surface
            wanted = surface * slot.crowd_factor
            change = (SPEED_UP if wanted > slot.speed else SLOW_DOWN) * self.dt
            slot.speed += max(-change, min(change, wanted - slot.speed))
            walk, other = self._give_way(person_id, slot)
            if other is not None and slot.aside_until <= self.time and self.time - slot.waiting_since >= apart.RETREAT_AFTER:
                spot = apart.step_back(self, point, other)
                if spot:
                    slot.aside_until, slot.aside_to = self.time + apart.RETREAT_FOR, spot
            agent.model.desired_speed = walk
            if slot.aside_until > self.time:
                agent.target = slot.aside_to
            else:
                agent.target = self.router.target(person.id, point, self._aim(slot, point, agent), agent.model.radius, self.time)
            if self.ticks % self.record_ticks == 0:
                person.history.append((self.time, *point, self.z_at(point), self.name))
        if self.sim.agent_count():
            self.sim.iterate()
        self.time = round(self.time + self.dt, 6)

    def run(self, limit=120.):
        """Run until everyone has reached their goal and left, or the time limit passes."""
        while self.slots and self.time < limit:
            self.step(remove_on_arrival=True)
        return not self.slots
