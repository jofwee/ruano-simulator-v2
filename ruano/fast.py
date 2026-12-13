"""The fast mode (plan.md 6b, "How it trains").

Same building, fire, decision points and information as the full simulation, but crowds move as COUNTS
between areas with capacity limits, not as individual bodies. One full evacuation takes about a second
here instead of about 1.5 hours, so a network can practise on thousands of them.

Simplifications (all of them are limits of the fast mode, not of the study):
- everyone starts at the alarm (the 21/79 response rule is left to the full simulation);
- a group of people at a sign chooses once, when it reaches that sign (a room, or the foot of a stair);
- closed ground on a floor does not lengthen walks, but closed stairs and exits do remove their options;
- a stair passes at most `STAIR_FLOW` people per metre of entrance width per second (calibrated against
  the full simulation in `tests/test_research.py`). Exits do not limit the flow.
"""
from dataclasses import dataclass, field
from math import ceil

import numpy as np

from .hazard import UPDATE_EVERY
from .network import NO_ROUTE

STAIR_FLOW = .67         # people per metre of entrance width per second, calibrated so the fast mode matches the full runs (tests/test_research.py)
HORIZON = 1800.           # s: the time limit (plan.md section 4)
FEATURES = 10


@dataclass
class Cohort:
    count: float
    at: str                  # sign node name where the cohort stands
    ready: int               # step at which it makes its choice
    chain: int = 0           # the group of people this is, from start to exit (a learner follows a chain)


class Features:
    """What a chooser sees. The fast mode and the full simulation both supply `load`, `inside`, `total`,
    `time`, `horizon` and `stair_capacity`, so a network trained on one can be used in the other."""

    def load(self, piece_name):
        """People at or inside a stair, as a share of what it passes in a minute."""
        people = self.queues.get(piece_name, 0.) + self.in_stair.get(piece_name, 0.)
        return people / max(1e-9, self.stair_capacity[piece_name] * 60.)

    def option_features(self, floor, node, options, best_cost):
        """One row of FEATURES numbers per option (the same numbers the full simulation can supply)."""
        rows = []
        for option in options:
            kind = 1. if option.kind == "exit" else 0.
            cost = option.cost if option.cost < NO_ROUTE else 1e4
            load = 0. if kind else self.load(option.key)
            rows.append([min(option.to_option, 500.) / 100., min(cost, 1000.) / 200., min(max(cost - best_cost, 0.), 1000.) / 100.,
                         load, kind, floor / 5., self.inside / max(1., self.total), self.time / self.horizon,
                         1. if option.closed else 0., (self.stair_capacity.get(option.key, 1.) if not kind else 1.) / 2.])
        return rows



class FastSim(Features):
    """One evacuation as counts. `world` supplies the geometry (its network); it is only read."""

    def __init__(self, network, people_by_room, stair_capacity, hazard=None, horizon=HORIZON):
        self.net, self.hazard, self.horizon = network, hazard, horizon
        self.people_by_room = dict(people_by_room)
        self.stair_capacity = stair_capacity                  # people per second, by piece name
        self.total = float(sum(people_by_room.values()))
        self.reset()

    def reset(self):
        self.step_no = 0
        self.cohorts = [Cohort(n, f"room {room}", 0, i) for i, (room, n) in enumerate(self.people_by_room.items()) if n]
        self.queues = {}                 # piece name -> people waiting at its gate
        self.waiting = {}                # piece name -> [(people, chain)] in the order they joined
        self.in_stair = {}               # piece name -> people inside it
        self.moving = []                 # (arrive step, kind, key, count, chain): walking to a gate or exit
        self.on_stairs = []              # (arrive step, piece name, count, chain)
        self.out = 0.
        self.finished_at = None
        return self

    @property
    def time(self):
        return self.step_no * UPDATE_EVERY

    @property
    def inside(self):
        return self.total - self.out

    def closures(self):
        if self.hazard is None:
            return set(), set()
        t = self.time
        pieces = set()
        for piece in self.net.world.pieces:
            for point in self.net.world._samples(piece):
                floor = piece.upper_floor if point == piece.gate.point(.5) else self.net.world._floor_at_height(piece.z_at(point))
                if self.hazard.unsafe_at(floor, point[0], point[1], t):
                    pieces.add(piece.name)
                    break
        exits = set()
        for number, row in self.net.world.exits.items():
            (x0, _), (x1, _) = row["endpoints_xy_m"]
            if self.hazard.unsafe_at(1, (x0 + x1) / 2, row["supported_interior_threshold_y_m"], t):
                exits.add(number)
        return pieces, exits

    # ----- the clock
    def step(self, chooser):
        """Advance 5 s. `chooser(sim, floor, node, options)` returns an Option (or None). Returns (decisions, done).

        A decision is (floor, node, options, chosen index, feature rows) so a learner can record it."""
        closed_pieces, closed_exits = self.closures()
        self.net.set_closures({}, closed_pieces, closed_exits)
        decisions = []
        keep = []
        for cohort in self.cohorts:
            if cohort.ready > self.step_no:
                keep.append(cohort)
                continue
            floor = self.net.nodes[cohort.at][0]
            options = self.net.options(floor, cohort.at)
            open_options = [o for o in options if not o.closed and o.cost < NO_ROUTE]
            if not open_options:
                cohort.ready = self.step_no + 1          # stranded: wait and look again
                keep.append(cohort)
                continue
            choice = chooser(self, floor, cohort.at, options)
            if choice is None or choice.closed:
                choice = min(open_options, key=lambda o: (o.cost, str(o.key)))
            decisions.append((floor, cohort.at, options, options.index(choice), choice, cohort.count))
            delay = int(ceil(choice.to_option / UPDATE_EVERY))
            self.moving.append((self.step_no + max(1, delay), choice.kind, choice.key, cohort.count, cohort.chain))
            decisions[-1] = decisions[-1] + (cohort.chain,)
        self.cohorts = keep
        # arrivals at gates and exits
        later = []
        for arrive, kind, key, count, chain in self.moving:
            if arrive > self.step_no:
                later.append((arrive, kind, key, count, chain))
            elif kind == "exit":
                self.out += count
            else:
                self.queues[key] = self.queues.get(key, 0.) + count
                self.waiting.setdefault(key, []).append((count, chain))
        self.moving = later
        # stairs take people from their gate queue at their capacity
        for name, queued in list(self.queues.items()):
            if queued <= 0:
                continue
            room = min(queued, self.stair_capacity[name] * UPDATE_EVERY)
            arrive = self.step_no + max(1, int(ceil(self.net.stair_seconds[name] / UPDATE_EVERY)))
            line = self.waiting[name]
            while room > 1e-9 and line:                          # first come, first served
                count, chain = line[0]
                moved = min(count, room)
                room -= moved
                self.queues[name] -= moved
                self.in_stair[name] = self.in_stair.get(name, 0.) + moved
                self.on_stairs.append((arrive, name, moved, chain))
                if moved >= count - 1e-9:
                    line.pop(0)
                else:
                    line[0] = (count - moved, chain)
        remaining = []
        for arrive, name, count, chain in self.on_stairs:
            if arrive > self.step_no:
                remaining.append((arrive, name, count, chain))
            else:
                self.in_stair[name] -= count
                self.cohorts.append(Cohort(count, f"arrival {name}", self.step_no + 1, chain))
        self.on_stairs = remaining
        self.step_no += 1
        done = self.inside <= 1e-6 or self.time >= self.horizon
        if done and self.finished_at is None:
            self.finished_at = self.time
        return decisions, done

    def run(self, chooser):
        done = False
        while not done:
            _, done = self.step(chooser)
        return self.finished_at, self.inside


def dijkstra_chooser(sim, floor, node, options):
    open_options = [o for o in options if not o.closed and o.cost < NO_ROUTE]
    return min(open_options, key=lambda o: (o.cost, str(o.key))) if open_options else None
