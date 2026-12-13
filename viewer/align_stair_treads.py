"""Place stair transitions at the edges of the original support triangles."""

import argparse
import hashlib
import json
from math import hypot
from pathlib import Path

from audit_descents import STEP_HEIGHT, SURFACE_SEAM_M
from audit_routes import navigation_faces
from check_descent_geometry import ELEVATION_TOLERANCE, GEOMETRY_TOLERANCE, cross, triangle_interval


def interpolate(start, end, fraction):
    return tuple(a + fraction * (b - a) for a, b in zip(start, end))


def triangle_plane_height(point, triangle):
    # Clipping already establishes coverage. Evaluate the plane directly at its edge.
    a, b, c = triangle
    denominator = cross(a, b, c)
    return (a[2] * cross(b, c, point) + b[2] * cross(c, a, point)
            + c[2] * cross(a, b, point)) / denominator


def support_spans(path, faces):
    x_min, y_min, z_min = (min(axis) for axis in zip(*path))
    x_max, y_max, z_max = (max(axis) for axis in zip(*path))
    support = []
    for name, index, triangle in faces:
        low = tuple(min(axis) for axis in zip(*triangle))
        high = tuple(max(axis) for axis in zip(*triangle))
        if high[2] - low[2] > ELEVATION_TOLERANCE or cross(*triangle) <= 1e-9:
            continue
        if (high[0] < x_min or low[0] > x_max or high[1] < y_min or low[1] > y_max
                or high[2] < z_min - ELEVATION_TOLERANCE or low[2] > z_max + ELEVATION_TOLERANCE):
            continue
        support.append((name, index, triangle, low[2], high[2]))

    for segment, (a, b) in enumerate(zip(path, path[1:])):
        start, end = a[:2], b[:2]
        minimum, maximum = sorted((a[2], b[2]))
        margin = STEP_HEIGHT + ELEVATION_TOLERANCE
        portions = []
        for name, index, face, bottom, top in support:
            if bottom < minimum - margin or top > maximum + margin:
                continue
            interval = triangle_interval(start, end, face)
            if interval and interval[1] - interval[0] > 1e-8:
                portions.append((*interval, name, index, face))
        cuts = sorted({0.0, 1.0, *(round(bound, 8) for lo, hi, *_ in portions for bound in (lo, hi))})
        for lo, hi in zip(cuts, cuts[1:]):
            midpoint = (lo + hi) / 2
            left, right = interpolate(start, end, lo), interpolate(start, end, hi)
            choices = []
            for begin, finish, name, index, face in portions:
                if not begin <= midpoint <= finish:
                    continue
                first_z, last_z = triangle_plane_height(left, face), triangle_plane_height(right, face)
                choices.append((first_z, last_z, name, index))
            yield segment, left, right, interpolate(a, b, midpoint)[2], choices


def align(path, faces):
    """Select a support surface for each span without inventing step heights."""
    spans = []
    seam_gaps = []
    for span in support_spans(path, faces):
        segment, left, right, _, options = span
        length = hypot(right[0] - left[0], right[1] - left[1])
        if not options and length <= GEOMETRY_TOLERANCE:
            seam_gaps.append({"segment": segment, "gap_m": length})
        else:
            spans.append(span)
    predecessor_layers = []
    previous = [(path[0][2], path[0][2], "", 0)]
    costs = {0: 0.0}
    for segment, left, right, nominal, options in spans:
        predecessors = {}
        next_costs = {}
        length = hypot(right[0] - left[0], right[1] - left[1])
        for option, (start_z, end_z, _, _) in enumerate(options):
            for old, cost in costs.items():
                drop = previous[old][1] - start_z
                if not -SURFACE_SEAM_M - 1e-8 <= drop <= STEP_HEIGHT + 1e-8:
                    continue
                candidate = cost + abs((start_z + end_z) / 2 - nominal) * length + abs(drop) * 0.001
                if candidate < next_costs.get(option, float("inf")):
                    next_costs[option] = candidate
                    predecessors[option] = old
        if not predecessors:
            return {"status": "unresolved_source_transition", "first_unresolved_segment": segment,
                    "at_xy_m": list(left)}
        predecessor_layers.append(predecessors)
        previous, costs = options, next_costs

    endings = [i for i in costs if abs(previous[i][1] - path[-1][2]) <= ELEVATION_TOLERANCE]
    if not endings:
        return {"status": "unresolved_destination_level"}
    choice = min(endings, key=costs.get)
    aligned = []
    for span, predecessors in zip(reversed(spans), reversed(predecessor_layers)):
        _, left, right, _, options = span
        start_z, end_z, name, face = options[choice]
        aligned.append({"from_xyz_m": [*left, start_z], "to_xyz_m": [*right, end_z],
                        "object": name, "triangle": face})
        choice = predecessors[choice]
    aligned.reverse()
    drops = [a["to_xyz_m"][2] - b["from_xyz_m"][2] for a, b in zip(aligned, aligned[1:])]
    return {"status": "source_treads_aligned", "largest_step_down_m": max(drops, default=0.0),
            "largest_upward_seam_m": max((-drop for drop in drops if drop < 0), default=0.0),
            "submillimetre_seams": seam_gaps, "spans": aligned}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("building_dir", type=Path)
    args = parser.parse_args()
    mesh = json.loads((args.building_dir / "v2-mesh.json").read_text(encoding="utf-8"))
    route_path = args.building_dir / "v2-route-audit.json"
    routes = json.loads(route_path.read_text(encoding="utf-8"))
    if mesh["source"]["sha256"] != routes["source_sha256"]:
        raise ValueError("The mesh and route audit use different source models.")
    faces, _ = navigation_faces(mesh, args.building_dir,
                                expected_hash=routes.get("navigation_corrections_sha256"))
    rows = []
    for route in routes["stair_descents"]:
        path = route["path_xyz_m"]
        result = align(path, faces) if path else {"status": "no_sampled_path"}
        rows.append({"staircase": route["staircase"], "between_floors": route["between_floors"], **result})
        print(route["staircase"], route["between_floors"], result["status"],
              result.get("first_unresolved_segment", result.get("largest_step_down_m", "")))
    output = {"source_sha256": routes["source_sha256"],
              "route_audit_sha256": hashlib.sha256(route_path.read_bytes()).hexdigest(),
              "maximum_step_down_m": STEP_HEIGHT, "descents": rows}
    (args.building_dir / "v2-aligned-treads.json").write_text(
        json.dumps(output, separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
