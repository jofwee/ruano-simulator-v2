"""Check saved descent segments against the source triangles."""

import argparse
import json
from math import hypot
from pathlib import Path

from audit_descents import STEP_HEIGHT
from audit_landings import distance_to_segment, section_segments
from audit_routes import RADIUS, navigation_faces


GEOMETRY_TOLERANCE = 0.001
ELEVATION_TOLERANCE = 0.025


def cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def triangle_interval(start, end, triangle):
    """Clip a segment to the three half-planes of an upward projected triangle."""
    lower, upper = 0.0, 1.0
    for a, b in zip(triangle, (*triangle[1:], triangle[0])):
        left, right = cross(a, b, start), cross(a, b, end)
        if min(left, right) >= -1e-10:
            continue
        if max(left, right) < -1e-10:
            return None
        boundary = left / (left - right)
        if left < 0:
            lower = max(lower, boundary)
        else:
            upper = min(upper, boundary)
        if lower > upper + 1e-9:
            return None
    return lower, upper


def support_gap(start, end, faces):
    intervals = sorted(interval for tri in faces
                       if (interval := triangle_interval(start, end, tri)) is not None)
    covered = gap = 0.0
    for lo, hi in intervals:
        gap = max(gap, lo - covered)
        covered = max(covered, hi)
    return max(gap, 1 - covered) * hypot(end[0] - start[0], end[1] - start[1])


def segment_distance(start, end, wall):
    a, b = wall
    # Crossing lines have zero separation when the intersection lies on both segments.
    determinant = cross((0, 0), (end[0] - start[0], end[1] - start[1]),
                        (b[0] - a[0], b[1] - a[1]))
    if abs(determinant) > 1e-12 and (
        cross(start, end, a) * cross(start, end, b) <= 0
        and cross(a, b, start) * cross(a, b, end) <= 0
    ):
        return 0.0
    return min(distance_to_segment(start, wall), distance_to_segment(end, wall),
               distance_to_segment(a, (start, end)), distance_to_segment(b, (start, end)))


def check_path(path, mesh_faces):
    relevant = []
    lower = [min(axis) for axis in zip(*path)]
    upper = [max(axis) for axis in zip(*path)]
    for name, face, tri in mesh_faces:
        low, high = tuple(min(axis) for axis in zip(*tri)), tuple(max(axis) for axis in zip(*tri))
        if any(low[i] > upper[i] + 0.3 or high[i] < lower[i] - 0.3 for i in range(3)):
            continue
        relevant.append((name, face, tri, low, high))
    floor_faces = [row for row in relevant if cross(*row[2]) > 1e-9
                   and row[4][2] - row[3][2] <= ELEVATION_TOLERANCE]
    wall_cache = {}
    support_cache = {}
    neighboring_support_cache = {}
    flagged = []
    for i, (start, end) in enumerate(zip(path, path[1:])):
        z_min, z_max = sorted((start[2], end[2]))
        height_range = z_min, z_max
        if height_range not in support_cache:
            support_cache[height_range] = [tri for _, _, tri, low, high in floor_faces
                                           if low[2] >= z_min - ELEVATION_TOLERANCE
                                           and high[2] <= z_max + ELEVATION_TOLERANCE]
            neighboring_support_cache[height_range] = [
                tri for _, _, tri, low, high in floor_faces
                if low[2] >= z_min - STEP_HEIGHT - ELEVATION_TOLERANCE
                and high[2] <= z_max + STEP_HEIGHT + ELEVATION_TOLERANCE
            ]
        dx, dy = end[0] - start[0], end[1] - start[1]
        length = hypot(dx, dy)
        gaps = []
        alignment = []
        for offset in (-RADIUS, 0, RADIUS):
            shift = (-dy / length * offset, dx / length * offset)
            a = tuple(start[j] + shift[j] for j in range(2))
            b = tuple(end[j] + shift[j] for j in range(2))
            gap = support_gap(a, b, support_cache[height_range])
            if gap > GEOMETRY_TOLERANCE:
                adjoining_gap = support_gap(a, b, neighboring_support_cache[height_range])
                if adjoining_gap > GEOMETRY_TOLERANCE:
                    gaps.append({"offset_m": offset, "gap_m": round(adjoining_gap, 5)})
                else:
                    alignment.append({"offset_m": offset, "gap_at_recorded_z_m": round(gap, 5)})
        if z_min not in wall_cache:
            wall_cache[z_min] = [(name, face, wall) for name, face, tri, _, high in relevant
                                 if high[2] > z_min + STEP_HEIGHT
                                 for wall in section_segments([tri], z_min + 0.12)]
        hits = [{"object": name, "triangle": face, "clearance_m": round(distance, 5)}
                for name, face, wall in wall_cache[z_min]
                if (distance := segment_distance(start[:2], end[:2], wall)) < RADIUS - GEOMETRY_TOLERANCE]
        if gaps or hits or alignment:
            flagged.append({"segment": i, "from_xyz_m": start, "to_xyz_m": end,
                            "support_gaps": gaps, "wall_conflicts": hits,
                            "needs_elevation_alignment": alignment})
    return flagged


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("building_dir", type=Path)
    args = parser.parse_args()
    mesh = json.loads((args.building_dir / "v2-mesh.json").read_text(encoding="utf-8"))
    routes = json.loads((args.building_dir / "v2-route-audit.json").read_text(encoding="utf-8"))
    if mesh["source"]["sha256"] != routes["source_sha256"]:
        raise ValueError("The mesh and routes must use the same source asset.")
    faces, _ = navigation_faces(mesh, args.building_dir,
                                expected_hash=routes.get("navigation_corrections_sha256"))
    results = []
    for descent in routes["stair_descents"]:
        path = descent["path_xyz_m"]
        flagged = check_path(path, faces) if path else []
        gaps = sum(bool(segment["support_gaps"]) for segment in flagged)
        walls = sum(bool(segment["wall_conflicts"]) for segment in flagged)
        alignment = sum(bool(segment["needs_elevation_alignment"]) for segment in flagged)
        row = {"staircase": descent["staircase"], "between_floors": descent["between_floors"],
               "status": ("no_path" if path is None else
                          "needs_path_review" if flagged else "passes_segment_checks"),
               "segments": len(path) - 1 if path else 0, "support_gap_segments": gaps,
               "wall_conflict_segments": walls, "elevation_alignment_segments": alignment,
               "flagged": flagged}
        results.append(row)
        print(row["staircase"], row["between_floors"], gaps, walls, alignment)
    report = {"source_sha256": routes["source_sha256"], "walker_width_m": 2 * RADIUS,
              "segment_tolerance_m": GEOMETRY_TOLERANCE, "descents": results}
    (args.building_dir / "v2-descent-geometry.json").write_text(
        json.dumps(report, separators=(",", ":")) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
