"""Probe floor support and body clearance at candidate stair entrances."""

import argparse
import json
from math import cos, hypot, sin, tau
from pathlib import Path


RADIUS = 0.225
BODY_HEIGHT = 1.8
FLOOR_TOLERANCE = 0.025
DISTANCES = (0.25, 0.4, 0.6, 0.8, 1.0, 1.25)
LATERAL_STEP = 0.10


def projected_height(x, y, triangle):
    a, b, c = triangle
    ux, uy = b[0] - a[0], b[1] - a[1]
    vx, vy = c[0] - a[0], c[1] - a[1]
    determinant = ux * vy - uy * vx
    if abs(determinant) < 1e-10:
        return None
    px, py = x - a[0], y - a[1]
    u, v = (px * vy - py * vx) / determinant, (ux * py - uy * px) / determinant
    if min(u, v, 1 - u - v) < -1e-8:
        return None
    return a[2] + u * (b[2] - a[2]) + v * (c[2] - a[2])


def section_segments(triangles, z):
    for triangle in triangles:
        points = set()
        for a, b in zip(triangle, (*triangle[1:], triangle[0])):
            if abs(a[2] - z) < 1e-9:
                points.add(a[:2])
            if min(a[2], b[2]) < z < max(a[2], b[2]):
                fraction = (z - a[2]) / (b[2] - a[2])
                points.add((a[0] + (b[0] - a[0]) * fraction,
                            a[1] + (b[1] - a[1]) * fraction))
        if len(points) == 2:
            yield tuple(sorted(points))


def distance_to_segment(point, segment):
    a, b = segment
    vx, vy = b[0] - a[0], b[1] - a[1]
    px, py = point[0] - a[0], point[1] - a[1]
    length_sq = vx * vx + vy * vy
    t = max(0, min(1, (px * vx + py * vy) / length_sq)) if length_sq else 0
    return hypot(px - t * vx, py - t * vy)


def approach_direction(treads, end):
    axis = end["run_axis"]
    center = end["center_xy_m"]
    neighbors = []
    for other in treads:
        rise = abs(end["elevation_m"] - other["elevation_m"])
        xy = other["center_xy_m"]
        run = abs(xy[axis] - center[axis])
        if (other["run_axis"] == axis and 0.08 <= rise <= 0.32
                and abs(xy[1 - axis] - center[1 - axis]) < 0.2
                and 0.19 <= run <= 0.38):
            neighbors.append((rise, xy[axis]))
    if neighbors:
        return -1 if min(neighbors)[1] > center[axis] else 1
    return None


def probe_end(treads, lower, floor, mesh):
    end = treads[0] if lower else treads[-1]
    axis = end["run_axis"]
    center = end["center_xy_m"]
    direction = approach_direction(treads, end)
    if direction is None:
        return {"status": "approach_direction_unresolved", "terminal_tread": end}
    z = floor["candidate_slab_top_z_m"]
    local, slab = [], []
    for obj in mesh["objects"]:
        for indices in obj["triangles"]:
            tri = tuple(tuple(obj["vertices"][i]) for i in indices)
            if any(min(p[d] for p in tri) > center[d] + 2.5
                   or max(p[d] for p in tri) < center[d] - 2.5 for d in (0, 1)):
                continue
            if min(p[2] for p in tri) <= z + BODY_HEIGHT and max(p[2] for p in tri) >= z + 0.08:
                local.append(tri)
            if obj["name"] == floor["mesh_object"] and all(abs(p[2] - z) <= FLOOR_TOLERANCE for p in tri):
                a, b, c = tri
                if (b[0] - a[0]) * (c[1] - a[1]) > (b[1] - a[1]) * (c[0] - a[0]):
                    slab.append(tri)
    sections = [edge for h in (0.15, 0.45, 0.8, 1.15, 1.5, 1.79)
                for edge in section_segments(local, z + h)]
    disk = [(0.0, 0.0)] + [(RADIUS * cos(tau * i / 8), RADIUS * sin(tau * i / 8)) for i in range(8)]
    rows = []
    across = int((end["mesh_width_m"] / 2 - RADIUS) / LATERAL_STEP)
    for distance in DISTANCES:
        samples = []
        for k in range(-across, across + 1):
            point = list(center)
            point[axis] += direction * (end["depth_m"] / 2 + distance)
            point[1 - axis] += k * LATERAL_STEP
            xy_samples = [(point[0] + x, point[1] + y) for x, y in disk]
            support = all(any(projected_height(x, y, tri) is not None for tri in slab)
                          for x, y in xy_samples)
            if not support:
                state = "missing_floor_support"
            elif any(distance_to_segment(point, edge) < RADIUS - 1e-8 for edge in sections):
                state = "body_section_intersection"
            elif any(z + 0.08 < hit < z + BODY_HEIGHT
                     for x, y in xy_samples for tri in local
                     if (hit := projected_height(x, y, tri)) is not None):
                state = "body_probe_intersection"
            else:
                state = "clear_at_samples"
            samples.append({"xy_m": [round(v, 5) for v in point], "status": state})
        longest = count = 0
        for sample in samples:
            count = count + 1 if sample["status"] == "clear_at_samples" else 0
            longest = max(longest, count)
        rows.append({
            "offset_from_tread_edge_m": distance,
            "clear_center_span_m": round(max(0, longest - 1) * LATERAL_STEP, 3),
            "samples": samples,
        })
    return {
        "status": "clear_samples_found" if any(
            sample["status"] == "clear_at_samples" for row in rows for sample in row["samples"]
        ) else "no_clear_samples",
        "terminal_tread": end,
        "floor_z_m": z,
        "terminal_step_height_m": round(abs(z - end["elevation_m"]), 5),
        "probe_rows": rows,
    }


def audit(mesh, surfaces, stairs):
    source = mesh["source"]["sha256"]
    if source != surfaces["source_sha256"] or source != stairs["source_sha256"]:
        raise ValueError("Building inputs must refer to the same source asset.")
    floors = {f["floor"]: f for f in surfaces["provisional_floor_levels"]}
    records = []
    for stair in stairs["staircases"]:
        for connection in stair["floor_connections"]:
            for lower, number in zip((True, False), connection["between_floors"]):
                record = probe_end(connection["tread_candidates"], lower, floors[number], mesh)
                records.append({"staircase": stair["id"], "connection": connection["between_floors"],
                                "floor": number, **record})
    return {"source_sha256": source, "body_diameter_m": RADIUS * 2,
            "body_height_m": BODY_HEIGHT, "landings": records}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("building_dir", type=Path)
    args = parser.parse_args()
    inputs = [json.loads((args.building_dir / name).read_text(encoding="utf-8"))
              for name in ("v2-mesh.json", "v2-surface-audit.json", "v2-stairs.json")]
    result = audit(*inputs)
    output = args.building_dir / "v2-landing-probes.json"
    output.write_text(json.dumps(result, separators=(",", ":")) + "\n", encoding="utf-8")
    rows = result["landings"]
    print(f"{sum(r['status'] == 'clear_samples_found' for r in rows)} of {len(rows)} endpoints have clear samples.")


if __name__ == "__main__":
    main()
