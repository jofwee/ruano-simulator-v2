"""What plan.md milestone 5 asks to see in every result: distance walked, flow through exits and doorways,
steps off the walkable floor, and the memory the run needed. All are read from the recorded positions."""
from collections import Counter, defaultdict
from math import dist

import numpy as np
import shapely

from .building import read

SAME_DOOR = .35          # m: the two faces of one doorway are listed separately in the building data
OFF_FLOOR = .05          # m outside the walkable area before a recorded position counts as off the floor


def peak_memory_mb():
    """The most memory this process has used so far, in MB (to plan how many runs can share one computer)."""
    try:
        import psutil
        info = psutil.Process().memory_info()
        return round(getattr(info, "peak_wset", info.rss) / 1e6)
    except Exception:
        return ""


def travel_distances(people):
    lengths = [sum(dist(a[1:3], b[1:3]) for a, b in zip(h, h[1:])) for h in (p.moving_history() for p in people) if len(h) > 1]
    if not lengths:
        return {}
    return {"shortest": round(min(lengths), 1), "mean": round(sum(lengths) / len(lengths), 1), "longest": round(max(lengths), 1)}


def exit_flow(world):
    """For each exit: how many left through it, when the first and last did, and people per second in between."""
    times = defaultdict(list)
    for plan in world.plans.values():
        if plan.person.arrived_at is not None:
            times[plan.exit_id].append(plan.person.arrived_at)
    out = {}
    for number, row in sorted(times.items()):
        span = max(row) - min(row)
        out[str(number)] = {"people": len(row), "first_s": round(min(row), 1), "last_s": round(max(row), 1),
                            "people_per_s": round((len(row) - 1) / span, 2) if span > 0 else None}
    return out


def doorways(folder):
    """The doorway lines of the building, one per doorway."""
    kept = []
    for row in read("route-audit", folder)["candidate_interior_openings"]:
        middle = tuple(sum(axis) / 2 for axis in zip(*row["endpoints_xy_m"]))
        if not any(other["floor"] == row["floor"] and dist(middle, m) < SAME_DOOR for other, m in kept):
            kept.append((row, middle))
    return [row for row, _ in kept]


def door_flow(people, folder):
    """How many times people crossed each doorway line on its floor. Doorways nobody used are left out."""
    steps = defaultdict(list)
    for person in people:
        for a, b in zip(person.history, person.history[1:]):
            if a[4] == b[4] and a[4].startswith("floor "):
                steps[int(a[4].split()[1])].append((a[1], a[2], b[1], b[2]))
    arrays = {floor: np.array(rows) for floor, rows in steps.items()}
    out = {}
    for row in doorways(folder):
        walked = arrays.get(row["floor"])
        if walked is None:
            continue
        (ax, ay), (bx, by) = row["endpoints_xy_m"]
        x0, y0, x1, y1 = walked.T
        before = (bx - ax) * (y0 - ay) - (by - ay) * (x0 - ax)
        after = (bx - ax) * (y1 - ay) - (by - ay) * (x1 - ax)
        left = (x1 - x0) * (ay - y0) - (y1 - y0) * (ax - x0)
        right = (x1 - x0) * (by - y0) - (y1 - y0) * (bx - x0)
        crossings = int(np.count_nonzero(((before < 0) != (after < 0)) & ((left < 0) != (right < 0))))
        if crossings:
            out[row["opening_id"]] = {"floor": row["floor"], "width_m": row["mesh_width_m"], "crossings": crossings}
    return out


def off_floor_samples(people, world):
    """Recorded positions farther than OFF_FLOOR outside the walkable area of the place they were recorded in."""
    areas = {region.name: region.area for region in world.floors.values()}
    areas.update({piece.name: piece.walk_area for piece in world.pieces})
    points = defaultdict(list)
    for person in people:
        for _, x, y, _, place in person.history:
            if place in areas:
                points[place].append((x, y))
    count = Counter()
    for place, rows in points.items():
        allowed = areas[place].buffer(OFF_FLOOR)
        shapely.prepare(allowed)
        x, y = np.array(rows).T
        count[place] = int(np.count_nonzero(~shapely.intersects_xy(allowed, x, y)))
    return sum(count.values())


def all_measures(world):
    people = [plan.person for plan in world.plans.values()]
    return {"travel_distance_m": travel_distances(people), "exit_flow": exit_flow(world),
            "door_flow": door_flow(people, world.building.folder), "off_floor_samples": off_floor_samples(people, world),
            "peak_memory_mb": peak_memory_mb()}
