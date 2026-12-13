"""What a run records about crowding (plan.md section 5, "Done when" for each load step).

Every 5 s it looks at the floors and stairs and keeps:

- hallway crowding: squares of 1 m x 1 m holding more than 4 people per m2 (UST Safety and Security Office,
  manuscript p. 48). These are FLAGGED, never a hard limit (plan.md Q1);
- stair occupancy ratio Ro = people on the stair / Ns, where Ns = Ws / 0.2 (Ws is the stair width in inches,
  0.2 inch per person; IBC 2012, manuscript p. 48). Checked afterwards, not a live limit;
- flow per stair: how many people entered each stair.
"""
from collections import Counter, defaultdict

CROWDED = 4.             # people per m2
INCH = .0254
INCHES_PER_PERSON = .2


def stair_capacity_people(piece):
    """Ns = Ws / 0.2, with the stair width Ws in inches."""
    return (piece.upper.width / INCH) / INCHES_PER_PERSON


class Observer:
    def __init__(self, world, every=5.):
        self.world, self.every, self.next = world, every, 0.
        self.crowded = Counter()                    # (floor, x, y) -> samples above the limit
        self.worst = {}                             # (floor, x, y) -> highest density seen
        self.ro = defaultdict(float)                # piece name -> highest Ro
        self.entered = Counter()                    # piece name -> people who entered
        self._inside = defaultdict(set)
        self.samples = 0

    def look(self):
        world = self.world
        if world.time < self.next - 1e-9:
            return
        self.next += self.every
        self.samples += 1
        for floor_number, floor in world.floors.items():
            cells = Counter()
            for person_id, slot in floor.slots.items():
                x, y = floor.position(floor.people[person_id])
                cells[(int(x // 1), int(y // 1))] += 1
            for (i, j), count in cells.items():
                if count > CROWDED:
                    key = (floor_number, i, j)
                    self.crowded[key] += 1
                    self.worst[key] = max(self.worst.get(key, 0), count)
        for piece in world.pieces:
            inside = set(piece.region.slots)
            self.ro[piece.name] = max(self.ro[piece.name], len(inside) / stair_capacity_people(piece))
            self.entered[piece.name] += len(inside - self._inside[piece.name])
            self._inside[piece.name] = inside

    def report(self):
        spots = sorted(((count, key) for key, count in self.crowded.items()), reverse=True)[:10]
        return {
            "sample_interval_s": self.every, "samples": self.samples,
            "crowded_square_limit_people_per_m2": CROWDED,
            "crowded_square_samples": sum(self.crowded.values()),
            "crowded_squares": len(self.crowded),
            "worst_density_people_per_m2": max(self.worst.values(), default=0),
            "most_crowded": [{"floor": key[0], "x": key[1] + .5, "y": key[2] + .5, "samples": count, "peak_people_per_m2": self.worst[key]}
                             for count, key in spots],
            "stair_occupancy_ratio_max": {name: round(value, 3) for name, value in sorted(self.ro.items())},
            "stairs_over_capacity": sorted(name for name, value in self.ro.items() if value > 1.),
            "stair_entries": dict(sorted(self.entered.items())),
        }
