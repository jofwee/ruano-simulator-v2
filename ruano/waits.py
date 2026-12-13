"""Why people were standing still (plan.md milestone 2: "a recorded cause for every wait").

Once a second, everyone who has hardly moved since the last look gets one cause, read from what the
simulation knows about them at that moment. This only looks: it never changes how anyone walks.
"""
from collections import Counter
from math import dist

from shapely import LineString, Point

from .crowd import PATIENCE
from .metrics import STALL_DISTANCE

LOOK_EVERY = 1.0         # s between looks
AHEAD = .4               # m of free space in front below which a body ahead counts as blocking
AHEAD_WITHIN = 1.2       # m: how far to look for that body
NEAR_DOOR = 1.5          # m from a doorway line that counts as queuing at that door
AT_WALL = .05            # m between body and wall that counts as against it

STRANDED = "every way out is closed"
EXIT_HELD = "waiting to leave a stair: someone stands where they would step"
EXIT_FULL = "waiting to leave a stair: no room on the floor outside"
BEHIND_GATE = "queue for a stair: waiting behind the entrance"
AT_STAIR = "queue for a stair: at the entrance"
GIVING_WAY = "giving way where a floor and a stair meet"
ASIDE = "stepping aside from a stand-off"
AT_DOORWAY = "queue at a doorway"
ON_STAIR = "queue on a stair"
PEOPLE_AHEAD = "blocked by people ahead"
CROWD = "too crowded to walk (crowd slowdown rule)"
WALL = "against a wall"
UNEXPLAINED = "no cause found"


def _blocked(region, slot, point):
    agent = region.sim.agent(slot.agent)
    heading = (agent.target[0] - point[0], agent.target[1] - point[1])
    length = (heading[0] ** 2 + heading[1] ** 2) ** .5
    for other_id in region.sim.agents_in_range(point, AHEAD_WITHIN):
        if other_id == slot.agent:
            continue
        other = region.sim.agent(other_id)
        there = tuple(other.position)
        apart = dist(point, there)
        forward = length < 1e-6 or (heading[0] * (there[0] - point[0]) + heading[1] * (there[1] - point[1])) > .3 * length * apart
        if forward and apart - agent.model.radius - other.model.radius <= AHEAD:
            return True
    return False


def cause(plan, time, doors=()):
    """The one cause that best explains why this person is not moving now. `doors` are the doorway
    lines of the floor they are on."""
    region = plan.place
    slot = region.slots[plan.person.id]
    point = region.position(plan.person)
    in_stair = not region.name.startswith("floor ")
    if plan.stranded_since is not None:
        return STRANDED
    if in_stair and slot.at_goal:
        return EXIT_HELD if plan.held_at_mouth is not None else EXIT_FULL
    if plan.backed_off:
        return BEHIND_GATE
    if slot.waiting_since is not None and time - slot.waiting_since < PATIENCE:   # after that they push on
        return GIVING_WAY
    if not in_stair and plan.stage // 2 < len(plan.stairs) and plan.stairs[plan.stage // 2].gate.distance_to(point) <= 1.:
        return AT_STAIR
    if slot.aside_until > time:
        return ASIDE
    if _blocked(region, slot, point):
        if in_stair:
            return ON_STAIR
        here = Point(point)
        return AT_DOORWAY if any(LineString(door).distance(here) <= NEAR_DOOR for door in doors) else PEOPLE_AHEAD
    if slot.crowd_factor < .25:
        return CROWD
    if region.edges.distance(Point(point)) <= region.sim.agent(slot.agent).model.radius + AT_WALL:
        return WALL
    return UNEXPLAINED


def look(world):
    """Note a cause for everyone who has moved less than STALL_DISTANCE since the last look."""
    if world.doors is None:
        from .measures import doorways
        world.doors = {}
        for row in doorways(world.building.folder):
            world.doors.setdefault(f"floor {row['floor']}", []).append(tuple(map(tuple, row["endpoints_xy_m"])))
    for person_id, plan in world.plans.items():
        region = plan.place
        if plan.person.arrived_at is not None or region is None or person_id not in region.slots or region.slots[person_id].dormant:
            continue
        point = region.position(plan.person)
        before = world.last_seen.get(person_id)
        world.last_seen[person_id] = (region.name, point)
        if before is not None and before[0] == region.name and dist(before[1], point) < STALL_DISTANCE:
            world.waits.setdefault(person_id, []).append((world.time, cause(plan, world.time, world.doors.get(region.name, ()))))


def report(world, stalls):
    """Total person-seconds per cause, and for each of the given stalls (rows with person, from_s, seconds)
    its most common cause."""
    totals = Counter(name for rows in world.waits.values() for _, name in rows)
    described = []
    for row in stalls:
        inside = Counter(name for time, name in world.waits.get(row["person"], ())
                         if row["from_s"] - LOOK_EVERY <= time <= row["from_s"] + row["seconds"] + LOOK_EVERY)
        described.append({**row, "cause": inside.most_common(1)[0][0] if inside else UNEXPLAINED,
                          "cause_seconds": {name: round(n * LOOK_EVERY) for name, n in inside.most_common()}})
    return {"person_seconds": {name: round(n * LOOK_EVERY) for name, n in totals.most_common()}, "stalls": described}
