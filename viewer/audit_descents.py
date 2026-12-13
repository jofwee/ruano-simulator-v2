"""Trace sampled walkable descents on the delivered school mesh."""

from collections import deque
from math import ceil

import numpy as np
from PIL import ImageDraw

from audit_landings import section_segments
from audit_routes import Grid, RADIUS, STEP, clear_body_centres


STEP_HEIGHT = 0.23
SURFACE_SEAM_M = 0.012


def layers_for_stair(faces, window, low, high, spacing, wall_padding_steps=0):
    left, right, back, front = window
    # Include the turn landings beyond the bounding range of repeated treads.
    pad = 2.0
    grid = Grid((left - pad, back - pad), (right + pad, front + pad), spacing)
    interior = np.zeros((grid.height, grid.width), dtype=bool)
    ix, iy = grid.pixel((left - pad, back - pad))
    ax, ay = grid.pixel((right + pad, front + pad))
    interior[iy:ay + 1, ix:ax + 1] = True
    low_z, high_z = (f["candidate_slab_top_z_m"] for f in (low, high))
    support = {}
    local = []
    for name, _, tri in faces:
        a, b, c = tri
        if any(min(p[d] for p in tri) > upper or max(p[d] for p in tri) < lower
               for d, lower, upper in ((0, grid.x, grid.x + grid.width * spacing),
                                       (1, grid.y, grid.y + grid.height * spacing))):
            continue
        zs = [p[2] for p in tri]
        if min(zs) > high_z + 0.5 or max(zs) < low_z - 0.025:
            continue
        local.append((tri, max(zs)))
        if max(zs) - min(zs) > 0.025:
            continue
        normal_z = ((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
        if normal_z <= 1e-8:
            continue
        z = sum(zs) / 3
        for record in (low, high):
            level = record["candidate_slab_top_z_m"]
            if abs(z - level) <= 0.025:
                # Floor and rear landings are separate objects in the source.
                if name == record["mesh_object"] or "back stairs" in name.casefold():
                    z = level
                break
        if not low_z <= z <= high_z:
            continue
        key = round(z, 3)
        if key not in support:
            support[key] = grid.image()
        ImageDraw.Draw(support[key]).polygon([grid.pixel(p) for p in tri], fill=1)

    # Fuse small export seams on a flat landing while retaining each riser.
    support_bands = {}
    levels = []
    for z in sorted(support):
        if (not levels or z - levels[-1] > SURFACE_SEAM_M
                or z in (low_z, high_z)):
            levels.append(z)
            support_bands[z] = np.zeros((grid.height, grid.width), dtype=bool)
        support_bands[levels[-1]] |= np.asarray(support[z]) & interior
    support = support_bands
    masks = []
    for z in levels:
        neighboring_support = np.zeros((grid.height, grid.width), dtype=bool)
        for other in levels:
            if abs(other - z) <= STEP_HEIGHT + 1e-8:
                neighboring_support |= support[other]
        walls = grid.image()
        draw = ImageDraw.Draw(walls)
        # Sample low wall cuts and tolerate geometry corresponding to ordinary risers.
        for a, b in section_segments((tri for tri, top in local if top > z + STEP_HEIGHT),
                                     z + 0.12):
            draw.line([grid.pixel(a), grid.pixel(b)], fill=1)
        wall_clearance = clear_body_centres(
            ~np.asarray(walls), spacing, RADIUS + wall_padding_steps * spacing
        )
        masks.append(support[z] & clear_body_centres(neighboring_support, spacing) & wall_clearance)
    return grid, levels, masks


def endpoint_points(probe, handoff):
    points = [s["xy_m"] for row in probe.get("probe_rows", ()) for s in row["samples"]
              if s["status"] != "missing_floor_support"]
    if handoff:
        points.extend(s["xy_m"] for t in handoff["tracks"] if t["passes_sampled_support_and_rise"]
                      for s in t["samples"] if s["destination_floor_supported"])
    return points


def find_descent(grid, levels, masks, start_xy, goal_xy, excluded=(), *, start_layer=None, goal_layer=0):
    """Search four-neighbour steps with a bounded drop and no upward moves."""
    if not levels:
        return None, 0, None
    if start_layer is None:
        start_layer = len(levels) - 1
    steps = [[j for j in range(i + 1) if levels[i] - levels[j] <= STEP_HEIGHT + 1e-8]
             for i in range(len(levels))]
    blocked = set()
    for px, py, z in excluded:
        x, y = grid.pixel((px, py))
        blocked.update((layer, y + dy, x + dx)
                       for layer, level in enumerate(levels) if abs(level - z) < 0.21
                       for dx in range(-3, 4) for dy in range(-3, 4))

    def possible(points, layer):
        result = set()
        for point in points:
            x, y = grid.pixel(point)
            if (0 <= x < grid.width and 0 <= y < grid.height and masks[layer][y, x]
                    and (layer, y, x) not in blocked):
                result.add((layer, y, x))
        return result

    starts, goals = possible(start_xy, start_layer), possible(goal_xy, goal_layer)
    parents = dict.fromkeys(sorted(starts))
    queue = deque(parents)
    while queue:
        state = queue.popleft()
        layer, y, x = state
        if state in goals:
            path = []
            while state is not None:
                layer, y, x = state
                path.append([*grid.point((x, y)), levels[layer]])
                state = parents[state]
            return path[::-1], len(parents), levels[goal_layer]
        for next_layer in steps[layer]:
            for row, col in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                neighbor = next_layer, row, col
                if (0 <= row < grid.height and 0 <= col < grid.width
                        and masks[next_layer][row, col] and neighbor not in parents and neighbor not in blocked):
                    parents[neighbor] = state
                    queue.append(neighbor)
    return None, len(parents), min((levels[layer] for layer, _, _ in parents), default=None)


def audit_descent(faces, stair, floors, upper_xy, lower_xy, wall_padding_steps=0,
                  spacings=(STEP / 2, STEP / 4)):
    required = [floor["candidate_slab_top_z_m"] for floor in floors]
    attempted_spacings = []
    for spacing in spacings:
        attempted_spacings.append(spacing)
        grid, levels, masks = layers_for_stair(
            faces, stair["inspection_window_m"], *floors, spacing, wall_padding_steps
        )
        path, explored, lowest = (find_descent(grid, levels, masks, upper_xy, lower_xy)
                                  if levels and [levels[0], levels[-1]] == required else (None, 0, None))
        if path:
            break
    return {"status": "sampled_descent_found" if path else "no_sampled_descent",
            "sampling_spacing_m": spacing, "attempted_spacings_m": attempted_spacings,
            "lowest_reached_z_m": lowest, "wall_padding_grid_steps": wall_padding_steps,
            "available_levels_m": levels, "explored_cells": explored, "path_xyz_m": path}
