"""The whole building: floors and stairs as separate simulations, with people handed between them.

People move from a floor into a stair only through a stair's entrance, and only when their body
fits there. Nobody is ever moved in the middle of a flight.
"""
from dataclasses import dataclass, field
from math import dist
from time import perf_counter

from shapely import Point, box, get_parts, union_all
from shapely.geometry import mapping

from . import apart, signs, waits
from .building import Building, read
from .crowd import RELEASE_PATIENCE, TIME_GAP, Region
from .floors import floor_region
from .hazard import UPDATE_EVERY
from .stairs import LANES, RELEASE_SPOT, StairPiece, load_pieces

HOLD_UNTIL = .5            # m: a person left behind on the floor is let go once their new body has walked this far
REROUTE_COOLDOWN = 30.     # s: guidance may change a person's route at most this often (closures may change it at once)
COMMIT_DISTANCE = 6.       # m: this close to the next stair's entrance, guidance can no longer change the route (closures still can)
MAX_GUIDANCE_REROUTES = 2  # a person changes their mind because of guidance at most this many times
QUEUE_BACK = .55          # m: while the stair's queue reaches the gate, people on the floor wait this far behind it
QUEUE_LOOKAHEAD = .9       # a person waits on the floor while the stair has a queue this close to where they would stand
RECALL_EVERY = .4         # s: how often people waiting behind a gate look whether the stair's queue has cleared
HANDOVER_TOLERANCE = .03  # people change simulation only where they can keep their exact position
GATE_REACH = .12         # a person this close to a stair's gate line is ready to enter the stair
GATE_PATIENCE = 10.      # s held at a stair's gate, no queue in the way, before a person may sidestep into it
GATE_SIDESTEP = .25      # m: the longest such sidestep (shoulders coming off the wall beside the entrance)
EXIT_BEYOND = 1.0        # floor added beyond an exit line so people can cross it
EXIT_LANES = (.25, .5, .75)


@dataclass
class Plan:
    """Where one person is going: a floor, then stairs, then the exit."""
    person: object
    start_floor: int
    stairs: list                   # StairPieces in order, from the start floor down to floor 1
    exit_id: int
    stage: int = 0                 # 0: on the start floor, 1: in the first stair, 2: on the next floor, ...
    place: object = None           # the Region the person is in
    room: str = None               # the room they started in
    backed_off: bool = False       # waiting behind the gate because the stair's queue reaches it
    reroutes: list = field(default_factory=list)       # (time, cause, old route, new route)
    stranded_since: float = None   # set while every way out is closed to them
    held_at_mouth: float = None    # set while they wait to step out of a stair because someone stands there
    cycles: int = 0                # times guidance sent them back to a route they had left
    gate_since: float = None       # set while they stand at a stair's gate where their full body does not fit the stair
    gate_seen: float = 0.          # the last time that was so


class World:
    def __init__(self, building=None, dt=.04):
        self.building, self.dt, self.time = building or Building(), dt, 0.
        records = load_pieces(self.building.folder)
        self.pieces = [StairPiece(s["id"], p, dt) for s in records for p in s["pairs"]]
        self.by_stair = {}
        for piece in self.pieces:
            self.by_stair.setdefault(piece.stair_id, {})[piece.upper_floor] = piece
        self.exits = {row["exit"]: row for row in read("route-audit", self.building.folder)["exits"]}
        self.closed_ledges = []
        self.floors = {}
        for number in sorted(self.building.levels):
            area, closed = floor_region(self.building, self.pieces, number)
            self.closed_ledges += closed
            if number == 1:
                area = union_all([area, *(box(e["endpoints_xy_m"][0][0], e["supported_interior_threshold_y_m"] - .2,
                                              e["endpoints_xy_m"][1][0], e["supported_interior_threshold_y_m"] + EXIT_BEYOND)
                                          for e in self.exits.values())])
            area = max(get_parts(area), key=lambda part: part.area)    # JuPedSim needs one connected area
            z = self.building.levels[number]["candidate_slab_top_z_m"]
            self.floors[number] = Region(area, f"floor {number}", dt, z_at=lambda point, z=z: z, reach=GATE_REACH)
        for piece in self.pieces:
            piece.connect(self.floors[piece.upper_floor].area, self.floors[piece.lower_floor].area)
        self.holds = []
        self.plans = {}
        self.arrived = []
        self.waits, self.last_seen, self.doors = {}, {}, None      # why people stood still (waits.py)
        self._piece_samples = {}
        self._loads = {}
        self.response = None                       # a ResponseModel, or None: everyone starts at time zero
        spaces = read("route-audit", self.building.folder)["spaces"]
        self.room_boxes = {row["space_id"]: box(*row["bounds_xy_m"][0], *row["bounds_xy_m"][1]) for row in spaces}
        self._rooms_by_floor = {}
        for row in spaces:
            self._rooms_by_floor.setdefault(row["floor"], []).append((row["space_id"], self.room_boxes[row["space_id"]]))

    def rooms_on(self, place_name):
        return self._rooms_by_floor.get(int(place_name.split()[1]), ())

    def set_response(self, model):
        self.response = model

    # ----- fire, closures and guidance (plan.md 6a, 6b)
    def configure(self, hazard=None, group=None, advisors=None, locked_exits=()):
        """Give the run a fire, a group (see guidance.py) and the advisors that group can ask.
        `advisors` maps "dijkstra" / "dqn" to an object with a `chooser` (None means cheapest)."""
        from .network import Network
        self.hazard, self.group, self.advisors = hazard, group, advisors or {}
        self.locked_exits = set(locked_exits)
        self.network = Network(self)
        self.closed_pieces, self.closed_exits, self.closure_log = set(), set(self.locked_exits), []
        self.route_seconds = []                 # wall-clock seconds for each full guidance update (plan.md section 7)
        self.sign_log, self.sign_state, self.sign_arrows = [], {}, {}      # what every sign shows (signs.py)
        self.next_update = 0.

    def context(self):
        """What a learned guide sees of this run (the same numbers the fast mode gives it)."""
        from .fast import STAIR_FLOW, Features

        world = self

        class Context(Features):
            horizon = 1800.
            stair_capacity = {piece.name: STAIR_FLOW * piece.upper.width for piece in world.pieces}

            @property
            def time(self):
                return world.time

            @property
            def total(self):
                return float(len(world.plans))

            @property
            def inside(self):
                return float(len(world.plans) - len(world.arrived))

            def load(self, piece_name):
                return world._loads.get(piece_name, 0.) / max(1e-9, self.stair_capacity[piece_name] * 60.)

        return Context()

    def _count_loads(self):
        """People at the entrance of each stair (on its floor within 8 m of the gate) or inside it."""
        loads = {piece.name: float(len(piece.region.slots)) for piece in self.pieces}
        for plan in self.plans.values():
            if plan.stage % 2 or plan.person.arrived_at is not None or plan.stage // 2 >= len(plan.stairs) or plan.place is None:
                continue
            piece = plan.stairs[plan.stage // 2]
            if dist(plan.place.position(plan.person), piece.gate.point(.5)) < 8.:
                loads[piece.name] += 1
        self._loads = loads

    def _samples(self, piece):
        if piece.name not in self._piece_samples:
            area, points = piece.area, [piece.gate.point(.5)]
            minx, miny, maxx, maxy = area.bounds
            x = minx + .5
            while x < maxx:
                y = miny + .5
                while y < maxy:
                    if area.covers(Point(x, y)):
                        points.append((x, y))
                    y += 1.5
                x += 1.5
            self._piece_samples[piece.name] = points
        return self._piece_samples[piece.name]

    def _floor_at_height(self, z):
        return min(self.building.levels, key=lambda f: abs(self.building.levels[f]["candidate_slab_top_z_m"] - z))

    def _closures_now(self):
        time, hazard = self.time, self.hazard
        polygons = {f: hazard.closed_polygon(f, time) for f in self.floors}
        pieces = set()
        for piece in self.pieces:
            for point in self._samples(piece):
                on = piece.upper_floor if point == piece.gate.point(.5) else self._floor_at_height(piece.z_at(point))
                if hazard.unsafe_at(on, point[0], point[1], time):
                    pieces.add(piece.name)
                    break
        exits = set(self.locked_exits)
        for number, row in self.exits.items():
            (x0, _), (x1, _) = row["endpoints_xy_m"]
            if hazard.unsafe_at(1, (x0 + x1) / 2, row["supported_interior_threshold_y_m"], time):
                exits.add(number)
        return polygons, pieces, exits

    def _update_guidance(self):
        """Every 5 s: read the fire, close what is unsafe, and let people change route."""
        started = perf_counter()
        polygons, pieces, exits = self._closures_now()
        changed = [f for f, polygon in polygons.items() if self.floors[f].set_closed(polygon)]
        if changed or pieces != self.closed_pieces or exits != self.closed_exits:
            self.closure_log.append({"time_s": self.time, "floors": {f: mapping(p.simplify(.25)) for f, p in polygons.items() if p is not None},
                                     "stairs": sorted(pieces), "exits": sorted(exits)})
        self.closed_pieces, self.closed_exits = pieces, exits
        self.network.set_closures(polygons, pieces, exits)
        advisor = self.advisors.get(self.group.advisor) if self.group else None
        if advisor is not None and hasattr(advisor, "context"):
            self._count_loads()
            advisor.context = self.context()
        chooser = getattr(advisor, "chooser", None)
        for plan in self.plans.values():
            if plan.person.arrived_at is not None or plan.place is None:
                continue
            if self.response is not None and self.response.records[plan.person.id].triggered_at is None:
                continue
            self._guide(plan, chooser)
        if advisor is not None:
            signs.update(self, chooser)          # inside the timing: a full update covers all signs (plan.md section 7)
        self.route_seconds.append(perf_counter() - started)

    def _where_to_decide(self, plan):
        """The floor and sign node this person is at now, and the index in plan.stairs of the next stair to choose."""
        if plan.stage % 2:                                         # inside a stair: decide for the floors below it
            piece = plan.stairs[plan.stage // 2]
            return piece.lower_floor, f"arrival {piece.name}", plan.stage // 2 + 1
        floor = int(plan.place.name.split()[1])
        return floor, self.network.nearest_node(floor, plan.place.position(plan.person)), plan.stage // 2

    def _unusable(self, plan):
        rest = plan.stairs[plan.stage // 2:]
        if plan.exit_id in self.closed_exits or any(piece.name in self.closed_pieces for piece in rest):
            return True
        if plan.stage % 2 == 0 and plan.place is not None:             # on a floor: is closed ground in the way of where they are going?
            slot = plan.place.slots.get(plan.person.id)
            return bool(slot and not slot.dormant and plan.place.router.blocked(plan.place.position(plan.person), slot.goal))
        return False

    def _guide(self, plan, chooser):
        group = self.group
        if group is None:
            return
        if not group.dynamic and not self._unusable(plan):
            return
        floor, node, index = self._where_to_decide(plan)
        advice = self.network.advice(floor, node, chooser)
        if advice is None:
            plan.stranded_since = plan.stranded_since if plan.stranded_since is not None else self.time
            return
        plan.stranded_since = None
        new_rest = advice.stairs
        old_rest = plan.stairs[index:]
        if [p.name for p in new_rest] == [p.name for p in old_rest] and advice.exit == plan.exit_id:
            return
        cause = "closure" if self._unusable(plan) else "guidance"
        if cause == "guidance" and plan.reroutes and self.time - plan.reroutes[-1]["time_s"] < REROUTE_COOLDOWN:
            return                           # people do not change their mind every 5 s: a sign's advice needs time to be followed
        stair_m = None
        if plan.stage % 2 == 0 and plan.stage // 2 < len(plan.stairs):
            stair_m = plan.stairs[plan.stage // 2].upper.distance_to(plan.place.position(plan.person))
        if cause == "guidance" and ((stair_m is not None and stair_m <= COMMIT_DISTANCE) or
                                    sum(1 for r in plan.reroutes if r["cause"] == "guidance") >= MAX_GUIDANCE_REROUTES):
            return                           # already heading into a stair, or has changed their mind enough times
        new_names, new_exit = [p.name for p in new_rest], advice.exit
        if any(r["from"] == new_names and r["exit_from"] == new_exit for r in plan.reroutes):
            plan.cycles += 1                 # back to a route they had already left (plan.md 6b: log repeated cycles)
        plan.reroutes.append({"time_s": round(self.time, 2), "cause": cause, "from": [p.name for p in old_rest],
                              "to": [p.name for p in new_rest], "exit_from": plan.exit_id, "exit_to": advice.exit,
                              "stair_m": None if stair_m is None else round(stair_m, 1)})
        plan.stairs = plan.stairs[:index] + new_rest
        plan.exit_id = advice.exit
        if plan.stage % 2 == 0:
            goal, line = self.goal_on_floor(plan.person, plan.stairs, plan.stage, plan.exit_id)
            plan.place.set_goal(plan.person, goal, line)

    # ----- setting people up
    def route(self, stair_id, start_floor):
        return [self.by_stair[stair_id][f] for f in range(start_floor, 1, -1)]

    def exit_goal(self, person, exit_id):
        row = self.exits[exit_id]
        (x0, y), (x1, _) = row["endpoints_xy_m"]
        lane = EXIT_LANES[person.id % len(EXIT_LANES)]
        return (x0 + lane * (x1 - x0), row["supported_interior_threshold_y_m"] + .5)

    def goal_on_floor(self, person, stairs, stage, exit_id):
        """Where a person aims on the floor they are on, and the entrance line that ends the trip
        on this floor: the next stair's entrance, or nothing (the exit is checked separately)."""
        if stage // 2 < len(stairs):
            gate = stairs[stage // 2].gate
            return gate.lane(person), gate
        return self.exit_goal(person, exit_id), None

    def start(self, person, point, floor, stair_id, exit_id, room=None):
        plan = Plan(person, floor, self.route(stair_id, floor), exit_id, place=self.floors[floor], room=room)
        goal, line = self.goal_on_floor(person, plan.stairs, 0, exit_id)
        waiting = self.response is not None and not self.response.starts_now(person.id)
        if not self.floors[floor].try_add(person, point, point if waiting else goal, None if waiting else line, dormant=waiting):
            raise ValueError(f"No room to start person {person.id} at {point} on floor {floor}")
        self.plans[person.id] = plan

    # ----- running
    def step(self):
        self.time = round(self.time + self.dt, 6)
        apart.look(self, TIME_GAP)
        for region in (*self.floors.values(), *(p.region for p in self.pieces)):
            region.step()
        if getattr(self, "hazard", None) is not None and self.time >= self.next_update - 1e-9:
            self.next_update += UPDATE_EVERY
            self._update_guidance()
        if self.response is not None:
            for plan in self.response.update(self, self.time):
                goal, line = self.goal_on_floor(plan.person, plan.stairs, 0, plan.exit_id)
                plan.place.wake(plan.person, goal, line)
                if getattr(self, "group", None) is not None and self.group.dynamic:     # guided from the moment they start
                    advisor = self.advisors.get(self.group.advisor)
                    self._guide(plan, getattr(advisor, "chooser", None))
        for piece in self.pieces:                 # free the stair exits first, then fill the entrances
            for person in piece.region.waiting_at_goal():
                self._leave_stair(piece, self.plans[person.id])
        if round(self.time / self.dt) % round(RECALL_EVERY / self.dt) == 0:
            self._recall_backed_off()
        for number, floor in self.floors.items():
            for person in floor.waiting_at_goal():
                plan = self.plans[person.id]
                if plan.stage // 2 < len(plan.stairs):
                    self._enter_stair(floor, plan)
        for person in list(self.floors[1].people.values()):
            self._check_exit(self.plans[person.id])
        still_held = []
        for hold in self.holds:                  # let go of a body left behind once its owner has walked away
            floor, agent, where, region, person = hold
            gone = person.id not in region.slots or dist(region.position(person), where) > HOLD_UNTIL
            if gone:
                floor.release(agent)
            else:
                still_held.append(hold)
        self.holds = still_held
        if round(self.time / self.dt) % round(waits.LOOK_EVERY / self.dt) == 0:
            waits.look(self)

    def _recall_backed_off(self):
        """Send people waiting behind a gate back up to it once the stair's entrance has no queue. This must not
        depend on them having reached their waiting spot: in a crowd most of them never can."""
        queued = {}
        for plan in self.plans.values():
            if not plan.backed_off or plan.stage % 2 or plan.person.arrived_at is not None:
                continue
            piece = plan.stairs[plan.stage // 2]
            if piece.name not in queued:
                queued[piece.name] = any(piece.region.standing_near(piece.region.clear_spot(piece.gate.point(f), plan.person.radius),
                                                                    QUEUE_LOOKAHEAD) for f in LANES)
            if not queued[piece.name]:
                plan.backed_off = False
                goal, line = self.goal_on_floor(plan.person, plan.stairs, plan.stage, plan.exit_id)
                plan.place.set_goal(plan.person, goal, line)

    def _enter_stair(self, floor, plan):
        piece = plan.stairs[plan.stage // 2]
        person, point = plan.person, floor.position(plan.person)
        spot = piece.region.clear_spot(point, person.radius)
        if dist(spot, point) > HANDOVER_TOLERANCE and not self._held_at_gate(plan, dist(spot, point)):
            return                                     # not yet where the stair has room for their body
        goal = piece.release.lane(person)
        if piece.region.standing_near(spot, QUEUE_LOOKAHEAD):    # the stair's queue reaches the floor: wait outside it
            if not plan.backed_off:          # the floor cannot see the stair's queue, so stand clear of it
                floor.set_goal(person, piece.gate.lane(person, -QUEUE_BACK), None)
                plan.backed_off = True
            return
        if piece.region.try_add(person, spot, goal, piece.release, speed=floor.current_speed(person)):
            agent, where = floor.hold(person)
            self.holds.append((floor, agent, where, piece.region, person))
            plan.stage += 1
            plan.place = piece.region

    def _held_at_gate(self, plan, off):
        """True once someone has stood at a gate GATE_PATIENCE seconds, a short way from where their full body fits
        in the stair. Squeezed against the wall beside the entrance they cannot walk that last bit: JuPedSim gives
        a body that overlaps a wall no speed (tests/test_entrance.py)."""
        if off > GATE_SIDESTEP:
            plan.gate_since = None
            return False
        if plan.gate_since is None or self.time - plan.gate_seen > 1.:
            plan.gate_since = self.time
        plan.gate_seen = self.time
        return self.time - plan.gate_since >= GATE_PATIENCE

    def _leave_stair(self, piece, plan):
        """Someone who has walked out to the stair's exit line steps onto the floor RELEASE_SPOT metres from
        the entrance, if the floor has room there. Until then they wait inside the stair's own keep-out,
        where no floor walker can be, so two simulations never put bodies in the same place."""
        person, point = plan.person, piece.region.position(plan.person)
        floor = self.floors[piece.lower_floor]
        mouth, out = piece.lower, (-piece.lower.inward[0], -piece.lower.inward[1])
        depth = (point[0] - mouth.a[0]) * out[0] + (point[1] - mouth.a[1]) * out[1]      # metres outside the entrance
        step = max(0., RELEASE_SPOT - depth)
        spot = floor.clear_spot((point[0] + out[0] * step, point[1] + out[1] * step), person.radius)
        goal, line = self.goal_on_floor(person, plan.stairs, plan.stage + 1, plan.exit_id)
        if apart.taken(piece.region, person.id, spot, person.radius):       # someone in the stair stands where they would
            plan.held_at_mouth = self.time if plan.held_at_mouth is None else plan.held_at_mouth
            if self.time - plan.held_at_mouth < RELEASE_PATIENCE:
                return
        if floor.try_add(person, spot, goal, line, speed=piece.region.current_speed(person)):
            piece.region.remove(person)
            plan.held_at_mouth = None
            plan.stage += 1
            plan.place = floor

    def _check_exit(self, plan):
        if plan.stage // 2 < len(plan.stairs):
            return
        person, row = plan.person, self.exits[plan.exit_id]
        x, y = self.floors[1].position(person)
        (x0, _), (x1, _) = row["endpoints_xy_m"]
        if y >= row["supported_interior_threshold_y_m"] and x0 <= x <= x1:
            person.arrived_at = self.time
            person.history.append((self.time, x, y, 1.0, "exit"))
            self.floors[1].remove(person)
            self.arrived.append(person)

    def run(self, limit=300., report=None):
        while len(self.arrived) < len(self.plans) and self.time < limit:
            self.step()
            if report and round(self.time / self.dt) % round(10 / self.dt) == 0:
                report(self)
        return len(self.arrived) == len(self.plans)
