"""Derive floor connectivity, front exit openings, and room reachability."""

import argparse
from collections import Counter, deque
import hashlib
import json
from math import ceil, floor, hypot, isfinite
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from audit_landings import projected_height, section_segments
from map_spaces import door_candidates, map_spaces


STEP = 0.10
RADIUS = 0.225
FRONT_Y = 21.725
FRONT_APPROACH_Y = 21.20
THRESHOLD_Y = 21.50
WALL_SLICE = 0.12
# The apparent 2F center landing is a wall top, below a solid wall face.
BLOCKED_STAIR_LINKS = frozenset({(2, "rear-middle")})


class Grid:
    def __init__(self, bounds_min, bounds_max, spacing=STEP):
        self.spacing = spacing
        self.x = floor(bounds_min[0]) - 1
        self.y = floor(bounds_min[1]) - 1
        self.width = ceil((bounds_max[0] - self.x + 1) / spacing)
        self.height = ceil((bounds_max[1] - self.y + 1) / spacing)

    def pixel(self, point):
        return round((point[0] - self.x) / self.spacing), round((point[1] - self.y) / self.spacing)

    def point(self, pixel):
        return [round(self.x + pixel[0] * self.spacing, 3), round(self.y + pixel[1] * self.spacing, 3)]

    def image(self):
        return Image.new("1", (self.width, self.height))


def triangles(mesh):
    for obj in mesh["objects"]:
        for index, face in enumerate(obj["triangles"]):
            yield obj["name"], index, tuple(tuple(obj["vertices"][vertex]) for vertex in face)


def navigation_faces(mesh, building_dir, *, expected_hash=None):
    faces = list(triangles(mesh))
    path = building_dir / "v2-navigation-corrections.json"
    raw = path.read_bytes() if path.is_file() else b""
    digest = hashlib.sha256(raw).hexdigest()
    if expected_hash is not None and digest != expected_hash:
        raise ValueError("The navigation corrections have changed. Rebuild the route audit.")
    if not raw:
        return faces, digest
    corrections = json.loads(raw)
    if corrections["source_sha256"] != mesh["source"]["sha256"]:
        raise ValueError("The navigation corrections refer to a different source model.")
    counts = {obj["name"]: len(obj["triangles"]) for obj in mesh["objects"]}
    for threshold in corrections["thresholds"]:
        name = threshold["mesh_object"]
        x, y, right, top = threshold["bounds_xy_m"]
        z = threshold["elevation_m"]
        if not (name in counts and all(map(isfinite, (x, y, right, top, z))) and x < right and y < top):
            raise ValueError("A threshold correction has invalid geometry.")
        a, b, c, d = (x, y, z), (right, y, z), (right, top, z), (x, top, z)
        faces.append((name, counts[name], (a, b, c)))
        faces.append((name, counts[name] + 1, (a, c, d)))
        counts[name] += 2
    return faces, digest


def clear_body_centres(area, spacing=STEP, radius=RADIUS):
    result = area.copy()
    reach = ceil(radius / spacing + 0.5)
    # Include cells whose square intersects the body disk.
    for dy in range(-reach, reach + 1):
        for dx in range(-reach, reach + 1):
            if hypot(max(abs(dx) - 0.5, 0), max(abs(dy) - 0.5, 0)) * spacing <= radius:
                result &= np.roll(area, (dy, dx), (0, 1))
    return result


def components(mask):
    labels = np.zeros(mask.shape, dtype=np.int32)
    height, width = labels.shape
    count = 0
    for row, column in np.argwhere(mask):
        if labels[row, column]:
            continue
        count += 1
        labels[row, column] = count
        queue = deque([(row, column)])
        while queue:
            y, x = queue.popleft()
            for j, i in ((y + 1, x), (y, x + 1), (y - 1, x), (y, x - 1)):
                if 0 <= j < height and 0 <= i < width and mask[j, i] and not labels[j, i]:
                    labels[j, i] = count
                    queue.append((j, i))
    return labels


def floor_grid(grid, faces, floor_record, *, radius=RADIUS):
    level = floor_record["candidate_slab_top_z_m"]
    support, walls = grid.image(), grid.image()
    draw_floor, draw_wall = ImageDraw.Draw(support), ImageDraw.Draw(walls)
    for name, _, tri in faces:
        if name != floor_record["mesh_object"] and "back stairs" not in name.casefold():
            continue
        a, b, c = tri
        if all(abs(point[2] - level) <= 0.025 for point in tri) and (
            (b[0] - a[0]) * (c[1] - a[1]) > (b[1] - a[1]) * (c[0] - a[0])
        ):
            draw_floor.polygon([grid.pixel(point) for point in tri], fill=1)
    sections = list(section_segments((tri for _, _, tri in faces), level + WALL_SLICE))
    for a, b in sections:
        draw_wall.line([grid.pixel(a), grid.pixel(b)], fill=1)
    open_floor = np.asarray(support) & ~np.asarray(walls)
    return sections, clear_body_centres(open_floor, grid.spacing, radius=radius), np.asarray(walls)


def front_openings(sections):
    ranges = sorted(tuple(sorted((a[0], b[0]))) for a, b in sections
                    if abs(a[1] - FRONT_Y) < 0.015 and abs(b[1] - FRONT_Y) < 0.015)
    merged = []
    for lo, hi in ranges:
        if merged and lo <= merged[-1][1] + 0.015:
            merged[-1] = (merged[-1][0], max(hi, merged[-1][1]))
        elif hi - lo > 0.015:
            merged.append((lo, hi))
    return [(left[1], right[0]) for left, right in zip(merged, merged[1:])
            if right[0] - left[1] >= 2 * RADIUS]


def label_at(grid, labels, point):
    x, y = grid.pixel(point)
    return int(labels[y, x]) if 0 <= x < grid.width and 0 <= y < grid.height else 0


def plot_floor(grid, labels, walls, exits, spaces, output):
    pixels = np.full((*walls.shape, 3), (246, 247, 249), dtype=np.uint8)
    pixels[labels > 0] = (215, 230, 241)
    pixels[walls] = (37, 50, 60)
    image = Image.fromarray(pixels[::-1].copy())
    draw = ImageDraw.Draw(image)

    def canvas(point):
        x, y = grid.pixel(point)
        return x, grid.height - 1 - y

    for exit_record in exits:
        a, b = map(canvas, exit_record["endpoints_xy_m"])
        draw.line([a, b], fill=(0, 96, 74), width=4)
        draw.text(((a[0] + b[0]) / 2, a[1] - 11), str(exit_record["exit"]),
                  anchor="mm", fill=(0, 79, 60))
    for space in spaces:
        draw.text(canvas(space["seed_xy_m"]), space["space_id"],
                  anchor="mm", fill=(26, 47, 74))
    image.save(output)


def refine_descent(inputs, original):
    from align_stair_treads import align
    from audit_descents import find_descent, layers_for_stair
    from check_descent_geometry import check_path

    faces, stair, floors, upper, lower = inputs
    spacing = STEP / 4
    grid, levels, masks = layers_for_stair(faces, stair["inspection_window_m"], *floors, spacing, 1)
    if not levels or [levels[0], levels[-1]] != [f["candidate_slab_top_z_m"] for f in floors]:
        return original
    exclusions = []
    for _ in range(10):
        path, explored, lowest = find_descent(grid, levels, masks, upper, lower, exclusions)
        if not path:
            break
        aligned = align(path, faces)
        if aligned["status"] == "source_treads_aligned":
            flags = [flag for flag in check_path(path, faces) if flag["wall_conflicts"] or flag["support_gaps"]]
            if not flags:
                return {**original, "path_xyz_m": path, "sampling_spacing_m": spacing,
                        "available_levels_m": levels, "explored_cells": explored,
                        "lowest_reached_z_m": lowest, "wall_padding_grid_steps": 1,
                        "excluded_transition_samples_xyz_m": exclusions}
            exclusions.append(flags[0]["to_xyz_m"])
        elif "first_unresolved_segment" in aligned:
            point = path[aligned["first_unresolved_segment"]]
            exclusions.append([*aligned["at_xy_m"], point[2]])
        else:
            break
    return original


def route_through_landing(inputs, anchor):
    from audit_descents import find_descent, layers_for_stair

    faces, stair, floors, upper, lower = inputs
    spacing = STEP / 4
    grid, levels, masks = layers_for_stair(faces, stair["inspection_window_m"], *floors, spacing, 1)
    required = [f["candidate_slab_top_z_m"] for f in floors]
    if not levels or [levels[0], levels[-1]] != required or anchor[2] not in levels:
        raise ValueError("Landing anchor elevation is absent from the source bands.")
    layer = levels.index(anchor[2])
    approach, first_count, _ = find_descent(grid, levels, masks, upper, [anchor[:2]], goal_layer=layer)
    departure, second_count, lowest = find_descent(grid, levels, masks, [anchor[:2]], lower, start_layer=layer)
    if not approach or not departure:
        return None
    return {"status": "sampled_descent_found", "lowest_reached_z_m": lowest,
            "sampling_spacing_m": spacing, "attempted_spacings_m": [spacing],
            "wall_padding_grid_steps": 1, "landing_anchor_xyz_m": anchor,
            "available_levels_m": levels, "explored_cells": first_count + second_count,
            "path_xyz_m": approach + departure[1:]}


def main():
    from audit_descents import audit_descent, endpoint_points
    from align_stair_treads import align
    from check_descent_geometry import check_path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("building_dir", type=Path)
    args = parser.parse_args()
    mesh, surface, probes, handoffs, stairs = [
        json.loads((args.building_dir / f"v2-{name}.json").read_text(encoding="utf-8"))
        for name in ("mesh", "surface-audit", "landing-probes", "stair-handoffs", "stairs")
    ]
    source = mesh["source"]["sha256"]
    if any(item["source_sha256"] != source for item in (surface, probes, handoffs, stairs)):
        raise ValueError("Building inputs must refer to the same source asset.")
    grid = Grid(mesh["minimum_m"], mesh["maximum_m"])
    faces, correction_hash = navigation_faces(mesh, args.building_dir)
    floor_data = {}
    for record in surface["provisional_floor_levels"]:
        print(f"Checking floor {record['floor']}", flush=True)
        sections, mask, walls = floor_grid(grid, faces, record)
        floor_data[record["floor"]] = (sections, components(mask), walls)

    exits = []
    sections, labels, walls = floor_data[1]
    first_floor = surface["provisional_floor_levels"][0]
    z = first_floor["candidate_slab_top_z_m"]
    slab_faces = [tri for name, _, tri in faces if name == first_floor["mesh_object"]
                  and all(abs(point[2] - z) <= 0.025 for point in tri)]
    wall_clear = clear_body_centres(~walls)
    for index, (lo, hi) in enumerate(front_openings(sections), start=1):
        x_min = round(lo + RADIUS, 3)
        x_max = round(hi - RADIUS, 3)
        exit_components = set()
        approach_samples = []
        for x in np.arange(x_min, x_max + 1e-9, STEP):
            # Verify the opening separately from body-centre erosion at the slab edge.
            start_x, start_y = grid.pixel((x, FRONT_APPROACH_Y))
            _, finish_y = grid.pixel((x, FRONT_Y))
            y_cells = [(start_x, row) for row in range(start_y, finish_y + 1)]
            cell_x, cell_y = y_cells[0]
            if not labels[cell_y, cell_x] or not all(wall_clear[y, i] for i, y in y_cells):
                continue
            if not all(any(projected_height(x, y, tri) is not None for tri in slab_faces)
                       for y in np.linspace(FRONT_APPROACH_Y, THRESHOLD_Y, 7)):
                continue
            exit_components.add(int(labels[cell_y, cell_x]))
            approach_samples.append(round(float(x), 3))
        exits.append({"exit": index, "interior_approach_y_m": FRONT_APPROACH_Y,
                      "supported_interior_threshold_y_m": THRESHOLD_Y,
                      "endpoints_xy_m": [[round(lo, 3), FRONT_Y], [round(hi, 3), FRONT_Y]],
                      "mesh_width_m": round(hi - lo, 3), "floor_components": sorted(exit_components),
                      "threshold_crossing_sample_x_m": approach_samples})

    handoff_map = {(entry["staircase"], tuple(entry["connection"]), entry["floor"]): entry
                   for entry in handoffs["handoffs"]}
    landings = []
    landing_points = []
    for probe in probes["landings"]:
        floor_number = probe["floor"]
        label_grid = floor_data[floor_number][1]
        handoff = handoff_map.get((probe["staircase"], tuple(probe["connection"]), floor_number))
        points = endpoint_points(probe, handoff)
        reachable = sorted({label_at(grid, label_grid, point) for point in points} - {0})
        landing_points.append(points)
        landings.append({"staircase": probe["staircase"], "connection": probe["connection"],
                         "floor": floor_number, "floor_components": reachable})
    hallway_components = {}
    for number, (_, labels, _) in floor_data.items():
        counts = Counter(component for end in landings if end["floor"] == number
                         for component in end["floor_components"])
        areas = np.bincount(labels.ravel())
        hallway_components[number] = max(counts, key=lambda c: (counts[c], areas[c]), default=0)
    for landing, points in zip(landings, landing_points):
        number = landing["floor"]
        hallway = hallway_components[number]
        landing["reaches_reference_hallway"] = hallway > 0 and hallway in landing["floor_components"]
        points[:] = [point for point in points
                     if label_at(grid, floor_data[number][1], point) == hallway > 0]

    floor_records = {row["floor"]: row for row in surface["provisional_floor_levels"]}
    stair_records = {stair["id"]: stair for stair in stairs["staircases"]}
    anchor_file = args.building_dir / "v2-descent-anchors.json"
    anchor_data = json.loads(anchor_file.read_text(encoding="utf-8")) if anchor_file.is_file() else {}
    if anchor_data and anchor_data["source_sha256"] != source:
        raise ValueError("Landing anchors must refer to the same source asset.")
    anchors = {(row["staircase"], tuple(row["between_floors"])): row["anchor_xyz_m"]
               for row in anchor_data.get("anchors", [])}
    links = {}
    candidate_stair_links = []
    descents = []
    landing_pairs = range(0, len(landings), 2)
    for i in sorted(landing_pairs, key=lambda i: not (
        landings[i]["staircase"].startswith("front") and landings[i + 1]["floor"] == 3
    )):
        lower, upper = landings[i:i + 2]
        floor_pair = [lower["floor"], upper["floor"]]
        inputs = (faces, stair_records[lower["staircase"]], [floor_records[n] for n in floor_pair],
                  landing_points[i + 1], landing_points[i])
        anchor = anchors.get((lower["staircase"], tuple(floor_pair)))
        anchored = route_through_landing(inputs, anchor) if anchor else None
        if anchored:
            path = anchored["path_xyz_m"]
            if (align(path, faces)["status"] != "source_treads_aligned"
                    or any(flag["wall_conflicts"] or flag["support_gaps"] for flag in check_path(path, faces))):
                anchored = None
        report = anchored or audit_descent(*inputs)
        if report["path_xyz_m"]:
            original_flags = check_path(report["path_xyz_m"], faces)
            if any(flag["wall_conflicts"] for flag in original_flags):
                alternative = audit_descent(*inputs, wall_padding_steps=1)
                if alternative["path_xyz_m"]:
                    flags = check_path(alternative["path_xyz_m"], faces)
                    if not any(flag["wall_conflicts"] or flag["support_gaps"] for flag in flags):
                        report = alternative
            if align(report["path_xyz_m"], faces)["status"] != "source_treads_aligned":
                report = refine_descent(inputs, report)
        descents.append({"staircase": lower["staircase"], "between_floors": floor_pair, **report})
        if report["status"] != "sampled_descent_found":
            continue
        a, b = [(number, hallway_components[number]) for number in floor_pair]
        links.setdefault(a, set()).add(b)
        candidate_stair_links.append({"staircase": lower["staircase"], "floor_components": [a, b]})

    def potential_exits(exit_record):
        seen = {(1, c) for c in exit_record["floor_components"]}
        pending = list(seen)
        for node in pending:
            for next_node in sorted(links.get(node, set()) - seen):
                seen.add(next_node)
                pending.append(next_node)
        return seen

    exit_sets = [potential_exits(exit_record) for exit_record in exits]
    spaces, doors = [], []
    for number, (sections, labels, walls) in floor_data.items():
        z = floor_records[number]["candidate_slab_top_z_m"]
        headers = list(section_segments((tri for _, _, tri in faces), z + 2.25))
        openings = list(door_candidates(sections, headers))
        for index, opening in enumerate(openings, start=1):
            doors.append({"opening_id": f"F{number}-D{index:02d}", "floor": number, **opening})
        regions = map_spaces(grid, labels, number, openings, components)
        for region in regions:
            region["exit_ids"] = [exit_record["exit"] for exit_record, reachable in zip(exits, exit_sets)
                                  if (number, region["floor_component"]) in reachable]
        spaces.extend(regions)
        plot_floor(grid, labels, walls, exits if number == 1 else [], regions,
                   args.building_dir / ("v2-ground-exits.png" if number == 1 else f"v2-floor-{number}-spaces.png"))
    result = {"source_sha256": source, "navigation_corrections_sha256": correction_hash,
              "grid_spacing_m": STEP, "walkers_tested_width_m": 2 * RADIUS,
              "space_source": "v2.blend geometry and wall section gaps",
              "wall_slice_above_floor_m": WALL_SLICE, "reference_hallway_components": hallway_components,
              "exits": exits, "landing_links": landings, "sampled_stair_links": candidate_stair_links,
              "stair_descents": descents,
              "spaces": spaces, "candidate_interior_openings": doors}
    (args.building_dir / "v2-route-audit.json").write_text(json.dumps(result, indent=2) + "\n",
                                                         encoding="utf-8")
    print(f"{len(exits)} front openings, {sum(bool(e['floor_components']) for e in exits)} reached from the slab")
    print(f"{sum(row['reaches_reference_hallway'] for row in landings)}/{len(landings)} ends reach the reference hallway")
    print(f"{len(candidate_stair_links)}/{len(descents)} sampled descents connect the hallways")
    print(f"{sum(bool(space['exit_ids']) for space in spaces)}/{len(spaces)} candidate spaces have sampled exit routes")


if __name__ == "__main__":
    main()
