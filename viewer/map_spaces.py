"""Find candidate spaces and openings directly from floor mesh sections."""

from collections import defaultdict

import numpy as np
from PIL import ImageDraw


LINE_TOLERANCE = 0.035


def wall_runs(segments):
    runs = defaultdict(list)
    for a, b in segments:
        axis = 0 if abs(a[1] - b[1]) < LINE_TOLERANCE else 1
        if abs(a[1 - axis] - b[1 - axis]) >= LINE_TOLERANCE:
            continue
        lo, hi = sorted((a[axis], b[axis]))
        if hi - lo < 0.002:
            continue
        fixed = round((a[1 - axis] + b[1 - axis]) / (2 * LINE_TOLERANCE))
        runs[axis, fixed].append((lo, hi))
    for key, intervals in runs.items():
        merged = []
        for lo, hi in sorted(intervals):
            if merged and lo <= merged[-1][1] + LINE_TOLERANCE:
                merged[-1] = merged[-1][0], max(hi, merged[-1][1])
            else:
                merged.append((lo, hi))
        runs[key] = merged
    return runs


def door_candidates(lower_sections, upper_sections):
    low, high = wall_runs(lower_sections), wall_runs(upper_sections)
    for (axis, fixed), runs in sorted(low.items()):
        across = round(fixed * LINE_TOLERANCE, 4)
        headers = [interval for neighbor in (fixed - 1, fixed, fixed + 1)
                   for interval in high.get((axis, neighbor), ())]
        for left, right in zip(runs, runs[1:]):
            lo, hi = left[1], right[0]
            if not 0.52 <= hi - lo <= 3.5:
                continue
            if any(a <= lo + 0.06 and b >= hi - 0.06 for a, b in headers):
                ends = [[round(v, 4) for v in point]
                        for point in (((lo, across), (hi, across)) if axis == 0
                                      else ((across, lo), (across, hi)))]
                yield {"endpoints_xy_m": ends, "mesh_width_m": round(hi - lo, 4),
                       "status": "candidate_header_gap"}


def map_spaces(grid, labels, floor, doors, components):
    barriers = grid.image()
    draw = ImageDraw.Draw(barriers)
    for door in doors:
        draw.line([grid.pixel(p) for p in door["endpoints_xy_m"]], fill=1, width=3)
    partitioned = components((labels > 0) & ~np.asarray(barriers))
    areas = np.bincount(partitioned.ravel())
    spaces = []
    for region in range(1, len(areas)):
        area = areas[region] * grid.spacing**2
        if area < 2:
            continue
        cells = np.argwhere(partitioned == region)
        mean = cells.mean(axis=0)
        y, x = cells[np.argmin(((cells - mean)**2).sum(axis=1))]
        lo_y, lo_x = cells.min(axis=0)
        hi_y, hi_x = cells.max(axis=0)
        spaces.append({"space_id": f"F{floor}-S{len(spaces) + 1:02d}", "floor": floor,
                       "seed_xy_m": grid.point((x, y)), "floor_component": int(labels[y, x]),
                       "bounds_xy_m": [grid.point((lo_x, lo_y)), grid.point((hi_x, hi_y))],
                       "sampled_area_m2": round(area, 2), "use": "unassigned"})
    if spaces:
        max(spaces, key=lambda s: s["sampled_area_m2"])["use"] = "main_circulation_candidate"
    return spaces
