"""Fire conditions as the simulation sees them (plan.md section 5, milestone 6a).

FDS runs offline and writes smoke, visibility, temperature, CO and radiation every 5 s. This module
reads that output, applies the unsafe-to-pass limits to the most recent sample at or before the
simulation time, and answers one question: which parts of each floor are closed right now?

The limits are PROVISIONAL (plan.md Q10): they come from the Swedish BBRAD 3 rules as tabulated by
Rosberg (2018), because the manuscript names visibility and heat but gives no values. The adviser has
not confirmed them. Each one is a setting here, and every result names the limits it was run with.
"""
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from shapely import box, unary_union

UPDATE_EVERY = 5.        # s between FDS samples and between guidance updates (plan.md section 4)
CELL = 1.                # m: the size of the squares a floor is divided into for closures


class MissingFireData(Exception):
    """The fire history does not cover what the run needs. The run is invalid (plan.md 6a)."""


@dataclass(frozen=True)
class Limits:
    visibility_large_m: float = 10.        # spaces over `large_space_m2`
    visibility_small_m: float = 5.         # smaller spaces
    large_space_m2: float = 100.
    temperature_c: float = 80.
    co_ppm: float = 2000.
    radiation_kw_m2: float = 2.5
    co2_fraction: float = None             # optional: unsafe above this volume fraction (for example 0.05)
    height_m: float = 2.                   # where conditions are measured above the floor
    status: str = "provisional, not yet confirmed by the adviser (plan.md Q10)"

    def describe(self):
        return asdict(self)


def unsafe_reasons(limits, visibility, temperature, co_fraction, radiation, large_space, co2_fraction=None):
    """Boolean arrays: where each limit is breached. All inputs are arrays of one shape."""
    seen = np.where(large_space, limits.visibility_large_m, limits.visibility_small_m)
    reasons = {
        "visibility": visibility < seen,
        "temperature": temperature > limits.temperature_c,
        "co": co_fraction * 1e6 > limits.co_ppm,
        "radiation": radiation > limits.radiation_kw_m2,
    }
    if limits.co2_fraction is not None and co2_fraction is not None:
        reasons["co2"] = co2_fraction > limits.co2_fraction
    return reasons


class FloorGrid:
    """The squares of one floor, and which of them belong to large spaces (hallways, big halls)."""

    def __init__(self, bounds, spaces, limits, cell=CELL):
        self.x0, self.y0, self.cell = bounds[0], bounds[1], cell
        self.nx, self.ny = int(np.ceil((bounds[2] - bounds[0]) / cell)), int(np.ceil((bounds[3] - bounds[1]) / cell))
        xs = self.x0 + (np.arange(self.nx) + .5) * cell
        ys = self.y0 + (np.arange(self.ny) + .5) * cell
        self.cx, self.cy = np.meshgrid(xs, ys, indexing="ij")
        large = np.ones((self.nx, self.ny), bool)                 # anything that is not a known room is a hallway or hall
        for area, shape in spaces:
            inside = (self.cx >= shape.bounds[0]) & (self.cx <= shape.bounds[2]) & (self.cy >= shape.bounds[1]) & (self.cy <= shape.bounds[3])
            large[inside] = area > limits.large_space_m2
        self.large = large

    def square(self, i, j):
        return box(self.x0 + i * self.cell, self.y0 + j * self.cell, self.x0 + (i + 1) * self.cell, self.y0 + (j + 1) * self.cell)

    def index(self, x, y):
        i, j = int((x - self.x0) // self.cell), int((y - self.y0) // self.cell)
        return (i, j) if 0 <= i < self.nx and 0 <= j < self.ny else None

    def polygon(self, mask):
        """The closed ground: the union of the unsafe squares."""
        cells = [self.square(i, j) for i, j in zip(*np.nonzero(mask))]
        return unary_union(cells) if cells else None


class Hazard:
    """What the simulation asks of a fire. Subclasses supply `unsafe_mask(floor, time)`."""
    description = "no fire"

    def __init__(self, building_bounds, spaces_by_floor, limits=None, cell=CELL):
        self.limits = limits or Limits()
        self.grids = {floor: FloorGrid(building_bounds, spaces, self.limits, cell) for floor, spaces in spaces_by_floor.items()}
        self._polygons = {}

    def unsafe_mask(self, floor, time):
        raise NotImplementedError

    def sample_index(self, time):
        """The fire sample used at `time`: the most recent one at or before it (plan.md 6a)."""
        return int(time // UPDATE_EVERY + 1e-9)

    def closed_polygon(self, floor, time):
        key = (floor, self.sample_index(time))
        if key not in self._polygons:
            self._polygons[key] = self.grids[floor].polygon(self.unsafe_mask(floor, time))
        return self._polygons[key]

    def unsafe_at(self, floor, x, y, time):
        cell = self.grids[floor].index(x, y)
        return bool(cell and self.unsafe_mask(floor, time)[cell])

    def last_time(self):
        return float("inf")


class NoFire(Hazard):
    description = "no fire (clear building)"

    def unsafe_mask(self, floor, time):
        grid = self.grids[floor]
        return np.zeros((grid.nx, grid.ny), bool)


class SyntheticFire(Hazard):
    """A made-up growing circle of closed ground. NOT FDS. It exists to test closures and rerouting and to
    exercise the training code before the real fires exist. Results that use it say so."""

    def __init__(self, *args, floor, x, y, start_radius=2., growth_m_per_s=.05, spreads_to_floors=(), **kw):
        super().__init__(*args, **kw)
        self.floor, self.x, self.y = floor, x, y
        self.start_radius, self.growth, self.spreads = start_radius, growth_m_per_s, tuple(spreads_to_floors)
        self.description = f"synthetic circle on floor {floor} at ({x:.1f}, {y:.1f}), not FDS"

    def radius_at(self, time):
        return self.start_radius + self.growth * self.sample_index(time) * UPDATE_EVERY

    def unsafe_mask(self, floor, time):
        grid = self.grids[floor]
        if floor != self.floor and floor not in self.spreads:
            return np.zeros((grid.nx, grid.ny), bool)
        return np.hypot(grid.cx - self.x, grid.cy - self.y) <= self.radius_at(time)


class FdsFire(Hazard):
    """Reads an FDS run (slice files) and applies the limits.

    The run needs one 2D horizontal slice per floor for each of TEMPERATURE, SOOT VISIBILITY, CARBON
    MONOXIDE VOLUME FRACTION and INTEGRATED INTENSITY, at `limits.height_m` above that floor, written
    every 5 s. `offset` shifts FDS coordinates onto the building's (x, y, z). Floors with no slice are
    listed by `coverage()` and treated as having no fire; a time with no sample raises MissingFireData.
    """
    QUANTITIES = {"temperature": "TEMPERATURE", "visibility": "SOOT VISIBILITY",
                  "co": "CARBON MONOXIDE VOLUME FRACTION", "radiation": "INTEGRATED INTENSITY"}
    HEIGHT_TOLERANCE = .25

    def __init__(self, folder, floor_z, *args, offset=(0., 0., 0.), **kw):
        super().__init__(*args, **kw)
        import logging
        logging.disable(logging.CRITICAL)                 # fdsreader complains about optional files that are not written
        import fdsreader
        self.folder, self.offset, self.floor_z = Path(folder), offset, floor_z
        simulation = fdsreader.Simulation(str(folder))
        self.description = f"FDS run {simulation.chid} ({self.folder.name})"
        self.fields = {}                                   # floor -> {name: (times, array [t, x, y], xs, ys)}
        self.problems = []
        for floor, z in floor_z.items():
            want = z + self.limits.height_m - offset[2]
            found = {}
            for name, quantity in self.QUANTITIES.items():
                best = None
                for sl in simulation.slices:
                    if sl.quantity.name != quantity or sl.orientation != 3:
                        continue
                    if best is None or abs(sl.extent.z_start - want) < abs(best.extent.z_start - want):
                        best = sl
                if best is None or abs(best.extent.z_start - want) > self.HEIGHT_TOLERANCE:
                    self.problems.append(f"floor {floor}: no {quantity} slice at {want:.2f} m")
                    continue
                array, coords = best.to_global(return_coordinates=True)
                found[name] = (np.asarray(best.times), np.asarray(array, np.float32),
                               np.asarray(coords["x"]) + offset[0], np.asarray(coords["y"]) + offset[1])
            if len(found) == len(self.QUANTITIES):
                self.fields[floor] = found
        self._masks = {}

    def coverage(self):
        """What the fire data covers, for the run's record (plan.md 6a: document sampling and coverage)."""
        out = {"floors_with_data": sorted(self.fields), "problems": self.problems, "limits": self.limits.describe()}
        for floor, found in self.fields.items():
            times, _, xs, ys = found["temperature"]
            out[f"floor {floor}"] = {"samples": len(times), "first_s": float(times[0]), "last_s": float(times[-1]),
                                     "x_range": [float(xs.min()), float(xs.max())], "y_range": [float(ys.min()), float(ys.max())]}
        return out

    def last_time(self):
        return min((float(found["temperature"][0][-1]) for found in self.fields.values()), default=0.)

    def unsafe_mask(self, floor, time):
        grid = self.grids[floor]
        if floor not in self.fields:
            return np.zeros((grid.nx, grid.ny), bool)
        key = (floor, self.sample_index(time))
        if key not in self._masks:
            found = self.fields[floor]
            times = found["temperature"][0]
            if time > times[-1] + UPDATE_EVERY:
                raise MissingFireData(f"the fire data ends at {times[-1]:.0f} s but the run needs {time:.0f} s")
            at = int(np.searchsorted(times, time + 1e-6, side="right") - 1)
            if at < 0:
                raise MissingFireData(f"no fire sample at or before {time:.0f} s")
            values = {}
            for name, (_, array, xs, ys) in found.items():
                ix = np.clip(np.searchsorted(xs, grid.cx), 0, len(xs) - 1)
                iy = np.clip(np.searchsorted(ys, grid.cy), 0, len(ys) - 1)
                inside = (grid.cx >= xs[0]) & (grid.cx <= xs[-1]) & (grid.cy >= ys[0]) & (grid.cy <= ys[-1])
                values[name] = np.where(inside, array[at][ix, iy], np.nan)
            outside = np.isnan(values["temperature"])               # not covered by the fire's mesh: no fire there
            values = {k: np.nan_to_num(v, nan=1e9 if k == "visibility" else 0.) for k, v in values.items()}
            reasons = unsafe_reasons(self.limits, values["visibility"], values["temperature"], values["co"],
                                     values["radiation"], grid.large)
            mask = np.zeros_like(outside)
            for flag in reasons.values():
                mask |= flag
            self._masks[key] = mask & ~outside
        return self._masks[key]


def for_world(world, kind, *args, **kw):
    """Build a fire of class `kind` for this building: its floors, its rooms (for the visibility limit) and its bounds."""
    from .building import FLOOR_BOUNDS, read
    spaces = {}
    for row in read("route-audit", world.building.folder)["spaces"]:
        (x0, y0), (x1, y1) = row["bounds_xy_m"]
        spaces.setdefault(row["floor"], []).append((row["sampled_area_m2"], box(x0, y0, x1, y1)))
    spaces = {floor: spaces.get(floor, []) for floor in world.floors}
    if kind is FdsFire:
        floor_z = {f: world.building.levels[f]["candidate_slab_top_z_m"] for f in world.floors}
        return kind(args[0], floor_z, FLOOR_BOUNDS, spaces, **kw)
    return kind(FLOOR_BOUNDS, spaces, *args, **kw)
