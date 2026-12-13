"""One whole stair between two floors as a single JuPedSim simulation.

A stair piece holds both flights and the landing between two floors. It joins the floors
only at its two entrances (the "mouths"), so nobody is ever cut in half mid-flight.
"""
import json
from bisect import bisect_right
from dataclasses import dataclass
from math import dist

import shapely
from shapely import Point, Polygon, box, get_parts, union_all

from .building import DATA
from .crowd import Region

STRIP_INSET = .04      # the floor strips stop this far short of the sides of an entrance
LOWER_KEEP_OUT = .5   # and this much in front of each exit, so people leave the stair almost where the floor takes over
KEEP_OUT = .35          # the floor simulation keeps out of this much floor in front of each entrance: the stair owns it
APRON_DEPTH = 1.0       # the stair simulation covers this much floor outside each entrance
GATE_SHIFT = .65        # people on the floor join the stair here, just where a body fits beside the keep-out
STAIR_END = .75         # past a lower entrance the stair simulation ends here, so its bodies never reach the floor simulation's
RELEASE_SHIFT = .6     # people leaving the stair walk out to here and wait for room on the floor
RELEASE_SPOT = .6      # and then step to here, the nearest place a body fits on the floor
LANES = (.22, .5, .78)  # where across the mouth people aim, by person id, to spread the crowd
EDGE = .1               # stay this far from the side of a mouth, beyond the body radius
CROSSED_WITHIN = .6     # having crossed a hand-over line by up to this far still counts as reaching it
HANDOVER_ZONE = 2.      # m from an entrance or exit within which the crowd slowdown is not applied
STAIR_REACH = .22       # a person this close to the release line is ready to step out


@dataclass
class Flight:
    axis: int                    # 1: the run is along y, 0: along x
    left: float                  # edges across the run
    right: float
    floor_end: float             # run coordinate where the flight meets its floor
    landing_end: float
    plan_speed: float            # m/s along the ground (the 0.44 m/s slope speed, flattened)
    run: tuple
    z: tuple

    def contains(self, point):
        across, along = point[1 - self.axis], point[self.axis]
        return self.left <= across <= self.right and min(self.floor_end, self.landing_end) <= along <= max(self.floor_end, self.landing_end)

    def height(self, along):
        i = max(0, min(len(self.run) - 2, bisect_right(self.run, along) - 1))
        t = min(1., max(0., (along - self.run[i]) / (self.run[i + 1] - self.run[i])))
        return self.z[i] + t * (self.z[i + 1] - self.z[i])


@dataclass
class Mouth:
    """Where a stair meets a floor."""
    a: tuple                     # the two ends of the entrance line
    b: tuple
    inward: tuple                # unit vector pointing into the stair
    floor_z: float
    through: int = 0             # +1: being past the line on the stair side counts as reached; -1: on the floor side

    @property
    def width(self):
        return dist(self.a, self.b)

    def point(self, fraction, depth=0.):
        """A point across the mouth (0 to 1) and `depth` metres into the stair (negative: onto the floor)."""
        return (self.a[0] + fraction * (self.b[0] - self.a[0]) + depth * self.inward[0],
                self.a[1] + fraction * (self.b[1] - self.a[1]) + depth * self.inward[1])

    def lane(self, person, depth=0.):
        return self.point(LANES[person.id % len(LANES)], depth)

    def fraction_of(self, point, radius):
        """Where across the mouth a point lies, kept clear of the sides by the body and a margin."""
        length = self.width
        t = ((point[0] - self.a[0]) * (self.b[0] - self.a[0]) + (point[1] - self.a[1]) * (self.b[1] - self.a[1])) / length ** 2
        margin = (radius + EDGE) / length
        return min(1 - margin, max(margin, t))

    def shifted(self, depth, through):
        """The same line moved `depth` metres out of the stair, onto the floor.

        A crowd pushes people past a line they are aiming at, so having crossed it counts as
        reaching it: `through` says which way they cross (+1 into the stair, -1 out onto the floor)."""
        return Mouth(self.point(0., -depth), self.point(1., -depth), self.inward, self.floor_z, through)

    def apron(self, depth=.6):
        """The strip of floor just outside the entrance, where people queue to go in."""
        return Polygon([self.a, self.b, self.point(1., -depth), self.point(0., -depth)])

    def distance_to(self, point):
        """How far a point is from the entrance line (zero once it has crossed it, if it has a direction)."""
        raw = ((point[0] - self.a[0]) * (self.b[0] - self.a[0]) + (point[1] - self.a[1]) * (self.b[1] - self.a[1])) / self.width ** 2
        nearest = self.point(max(0., min(1., raw)))
        along = ((point[0] - nearest[0]) * self.inward[0] + (point[1] - nearest[1]) * self.inward[1]) * self.through
        if self.through and 0. <= raw <= 1. and 0. < along < CROSSED_WITHIN:
            return 0.
        return dist(point, nearest)


def load_pieces(folder=DATA):
    data = json.loads((folder / "v2-stair-pieces.json").read_text(encoding="utf-8"))
    return data["stairs"]


class StairPiece:
    def __init__(self, stair_id, record, dt=.04):
        self.stair_id = stair_id
        self.upper_floor, self.lower_floor = record["upper_floor"], record["lower_floor"]
        self.area = union_all([Polygon(rings[0], rings[1:]) for rings in record["walkable_plan"]])
        self.flights = [Flight(f["axis"], f["left"], f["right"], f["floor_end"], f["landing_end"],
                               f["plan_speed_m_s"], tuple(f["profile_run"]), tuple(f["profile_z"]))
                        for f in record["flights"]]
        self.upper = self._mouth(record["entrance_upper"])
        self.lower = self._mouth(record["entrance_lower"])
        self.landing_z = self.flights[0].height(self.flights[0].landing_end)
        self.name = f"{stair_id} {self.upper_floor}-{self.lower_floor}"
        self.gate = self.upper.shifted(GATE_SHIFT, +1)          # where people on the floor hand over to the stair
        self.release = self.lower.shifted(RELEASE_SHIFT, -1)    # where people leave the stair for the floor
        self.dt, self.walk_area, self._region = dt, self.area, None
        shapely.prepare(self.area)

    def connect(self, upper_floor_area, lower_floor_area):
        """Let the stair simulation cover a strip of floor outside each entrance.

        People are handed over inside that strip, where both simulations have floor, so a person
        keeps their exact position and speed instead of being placed somewhere new.
        """
        # The strips are a little narrower than the entrance, so they touch the stair only through
        # the entrance and never beside it: the floor strip outside the upper entrance is a level
        # above the lower flights next to it, and must not become a shortcut to them.
        def strip(mouth, floor_area, depth, keep_out):
            inset = STRIP_INSET / mouth.width
            return Polygon([mouth.point(inset, .02), mouth.point(1 - inset, .02),
                            mouth.point(1 - inset, -depth), mouth.point(inset, -depth)]
                           ).intersection(union_all([floor_area, mouth.apron(keep_out)]))   # the keep-out is the stair's
        strips = [strip(self.upper, upper_floor_area, APRON_DEPTH, KEEP_OUT), strip(self.lower, lower_floor_area, STAIR_END, LOWER_KEEP_OUT)]
        joined = union_all([self.area, *strips]).buffer(.005).buffer(-.005)
        self.walk_area = max(get_parts(joined), key=lambda part: part.area)
        self._region = None

    @property
    def region(self):
        if self._region is None:
            self._region = Region(self.walk_area, self.name, self.dt, speed_at=self.speed_at, z_at=self.z_at, reach=STAIR_REACH,
                                  slows_in=self._slows_in)
        return self._region

    def _slows_in(self, point):
        """Where the crowd slowdown applies: on the stair itself, but not on the floor strips and not within
        HANDOVER_ZONE of an entrance or exit, where the floor's people cannot be seen and a slow queue would
        pile bodies on top of the floor's (tests/test_stairs.py, bodies never stand in each other)."""
        return (shapely.contains_xy(self.area, point[0], point[1])
                and self.upper.distance_to(point) > HANDOVER_ZONE and self.lower.distance_to(point) > HANDOVER_ZONE)

    @staticmethod
    def _mouth(row):
        (ax, ay), (bx, by) = row["line"]
        return Mouth((ax, ay), (bx, by), tuple(row["inward"]), row["floor_z_m"])

    def _flight_at(self, point):
        return next((f for f in self.flights if f.contains(point)), None)

    def speed_at(self, point, person):
        flight = self._flight_at(point)
        if flight:
            return flight.plan_speed
        if shapely.contains_xy(self.area, point[0], point[1]):
            return person.speed                            # a landing is flat: ordinary walking speed (plan.md Q2)
        return person.speed                                # the floor strip outside an entrance is ordinary floor

    def z_at(self, point):
        flight = self._flight_at(point)
        if flight:
            return flight.height(point[flight.axis])
        if shapely.contains_xy(self.area, point[0], point[1]):
            return self.landing_z
        return min((self.upper, self.lower), key=lambda mouth: mouth.distance_to(point)).floor_z

    def footprint(self):
        """The ground the stair covers, which the floors above and below must not walk through."""
        return self.area
