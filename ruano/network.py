"""The building as a small graph, for guidance (plan.md 6b).

Nodes are the places a sign can stand and the places a person can choose between:

    room       the middle of a room (a sign at its door)         floors 1-5
    gate       the entrance to a stair on a floor                   one per stair piece
    arrival    the floor just outside a stair's exit                one per stair piece
    exit       one of the five exits                                floor 1

Edges are walking, with a cost in seconds at a common reference speed for each surface (one sign serves
many walkers, so it cannot use anyone's own speed):

    floor      path length around the walls (and around closed ground) / FLOOR_SPEED
    stair      the time to walk the flights at their plan speed, plus a short landing

The costs are free-flow. Waiting in a queue is not counted. A closed stair or exit has no edge.
`Network.advice` answers the question a sign answers: from here, which way is out, and how long?
"""
import heapq
from dataclasses import dataclass, field
from math import dist

from shapely import LineString

from .building import read
from .stairs import RELEASE_SPOT

FLOOR_SPEED = 1.87         # m/s: the mean of the thesis free speeds, used for every floor walk
LANDING_WALK = 3.          # m of flat walking on a landing, at FLOOR_SPEED
NO_ROUTE = float("inf")


@dataclass
class Option:
    """One thing a person on a floor can walk to: a stair's gate, or an exit."""
    kind: str                      # "stair" or "exit"
    key: object                    # the piece name or the exit number
    piece: object = None
    cost: float = NO_ROUTE         # seconds from the decision point to the exit through this option
    to_option: float = NO_ROUTE    # seconds to reach the option itself
    closed: bool = False


@dataclass
class Advice:
    stairs: list                   # stair pieces to take, from this floor down (may be empty on floor 1)
    exit: int
    seconds: float


@dataclass
class Network:
    world: object
    nodes: dict = field(default_factory=dict)          # name -> (floor, point)
    by_floor: dict = field(default_factory=dict)       # floor -> [node names that are decision points]
    closed_pieces: set = field(default_factory=set)
    closed_exits: set = field(default_factory=set)

    def __post_init__(self):
        world = self.world
        for row in read("route-audit", world.building.folder)["spaces"]:
            self._add(f"room {row['space_id']}", row["floor"], tuple(row["seed_xy_m"]))
        for piece in world.pieces:
            self._add(f"gate {piece.name}", piece.upper_floor, piece.gate.point(.5))
            arrival = piece.lower.shifted(RELEASE_SPOT, -1).point(.5)
            self._add(f"arrival {piece.name}", piece.lower_floor, arrival)
        for number in world.exits:
            self._add(f"exit {number}", 1, world.exit_goal(_Anyone, number))
        self._distances = {}                           # (floor, from node, to node, closure key) -> seconds
        self._closure_key = {}
        self._costs = {}                               # node -> seconds to an exit, for the current closures
        self.stair_seconds = {piece.name: self._stair_time(piece) for piece in world.pieces}

    def _add(self, name, floor, point):
        self.nodes[name] = (floor, point)
        if not name.startswith("exit"):
            self.by_floor.setdefault(floor, []).append(name)

    @staticmethod
    def _stair_time(piece):
        flights = sum(abs(f.landing_end - f.floor_end) / f.plan_speed for f in piece.flights)
        return flights + LANDING_WALK / FLOOR_SPEED

    # ----- what is closed now
    def set_closures(self, floor_polygons, closed_pieces, closed_exits):
        """`floor_polygons`: floor -> closed ground (a polygon or None). The floors' routers must already know
        about them (World does that), so the distances here go around the closed ground."""
        self.closed_pieces, self.closed_exits = set(closed_pieces), set(closed_exits)
        for floor, polygon in floor_polygons.items():
            self._closure_key[floor] = None if polygon is None else polygon.wkb_hex
        self._costs.clear()

    def floor_seconds(self, floor, a, b):
        """Seconds to walk from node `a` to node `b` on `floor`, around closed ground. Remembered."""
        key = (floor, a, b, self._closure_key.get(floor))
        if key not in self._distances:
            router = self.world.floors[floor].router
            start, finish = self.nodes[a][1], self.nodes[b][1]
            try:
                _, path = router._plan(start, finish)
                points = [start, *path]
                length = sum(dist(p, q) for p, q in zip(points, points[1:]))
            except Exception:                                   # no way between them
                length = NO_ROUTE
            self._distances[key] = length / FLOOR_SPEED
        return self._distances[key]

    # ----- options and costs
    def options(self, floor, node):
        """Every stair gate (or exit, on floor 1) that can be walked to from `node`, with its total cost."""
        out = []
        if floor == 1:
            for number in self.world.exits:
                option = Option("exit", number, closed=number in self.closed_exits)
                option.to_option = self.floor_seconds(1, node, f"exit {number}")
                option.cost = NO_ROUTE if option.closed else option.to_option
                out.append(option)
            return out
        for piece in self.world.pieces:
            if piece.upper_floor != floor:
                continue
            option = Option("stair", piece.name, piece, closed=piece.name in self.closed_pieces)
            option.to_option = self.floor_seconds(floor, node, f"gate {piece.name}")
            option.cost = NO_ROUTE if option.closed else option.to_option + self.stair_seconds[piece.name] + self._cost_from(f"arrival {piece.name}")
            out.append(option)
        return out

    def _cost_from(self, node):
        """Cheapest seconds from `node` (on its floor) to an exit."""
        if node not in self._costs:
            floor = self.nodes[node][0]
            self._costs[node] = min((o.cost for o in self.options(floor, node)), default=NO_ROUTE)
        return self._costs[node]

    def best(self, floor, node):
        options = sorted(self.options(floor, node), key=lambda o: (o.cost, str(o.key)))      # ties go to the earlier name
        return options[0] if options and options[0].cost < NO_ROUTE else None

    def nearest_node(self, floor, point):
        """The sign nearest a person on `floor`."""
        return min(self.by_floor[floor], key=lambda name: dist(point, self.nodes[name][1]))

    def advice(self, floor, node, chooser=None):
        """The whole route from `node`, or None when every way out is closed. By default each step takes
        the cheapest option (Dijkstra). `chooser(floor, node, options)` may pick another one."""
        stairs, here = [], node
        while True:
            where = self.nodes[here][0]
            choice = self.best(where, here) if chooser is None else chooser(where, here, self.options(where, here))
            if choice is None or choice.closed or choice.cost == NO_ROUTE:
                return None
            if choice.kind == "exit":
                return Advice(stairs, choice.key, self.total_seconds(node, stairs, choice))
            stairs.append(choice.piece)
            here = f"arrival {choice.piece.name}"

    def total_seconds(self, node, stairs, last):
        seconds, here = 0., node
        for piece in stairs:
            seconds += self.floor_seconds(piece.upper_floor, here, f"gate {piece.name}") + self.stair_seconds[piece.name]
            here = f"arrival {piece.name}"
        return seconds + last.to_option


class _Anyone:
    id = 0
