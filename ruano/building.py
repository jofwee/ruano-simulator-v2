"""Load the building data and turn the 3D mesh into a flat walkable map for each floor.

The Blender model is 1:1 with the real building and is never edited. The only changes
to the walkable map are the corrections in v2-navigation-corrections.json, each with its
own provenance.
"""
import hashlib
import json
from dataclasses import dataclass
from functools import cached_property
from math import ceil, floor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from shapely import box, union_all

DATA = Path(__file__).resolve().parent.parent / "data" / "building"
CACHE = Path(__file__).resolve().parent.parent / ".cache"
RASTER = .05            # metres per cell when the floor is traced
WALL_SLICE = .12        # a wall is cut this high above the slab
LEVEL_TOLERANCE = .025  # a face counts as floor if it is this close to the slab height
FLOOR_BOUNDS = (-55.75, -21.7, 55.75, 21.8)


def read(name, folder=DATA):
    return json.loads((Path(folder) / f"v2-{name}.json").read_text(encoding="utf-8"))


def triangles(mesh):
    """Every mesh face as (object name, index, three corner points)."""
    for obj in mesh["objects"]:
        for index, face in enumerate(obj["triangles"]):
            yield obj["name"], index, tuple(tuple(obj["vertices"][v]) for v in face)


def with_corrections(mesh, folder=DATA):
    """The mesh faces plus the approved floor patches. Returns the faces and the file's hash."""
    faces = list(triangles(mesh))
    path = Path(folder) / "v2-navigation-corrections.json"
    raw = path.read_bytes() if path.is_file() else b""
    digest = hashlib.sha256(raw).hexdigest()
    if not raw:
        return faces, digest
    corrections = json.loads(raw)
    if corrections["source_sha256"] != mesh["source"]["sha256"]:
        raise ValueError("The navigation corrections refer to a different source model.")
    counts = {obj["name"]: len(obj["triangles"]) for obj in mesh["objects"]}
    for patch in corrections["thresholds"]:
        name, (x, y, right, top), z = patch["mesh_object"], patch["bounds_xy_m"], patch["elevation_m"]
        if name not in counts or not (x < right and y < top):
            raise ValueError(f"The correction {patch['id']} has invalid geometry.")
        a, b, c, d = (x, y, z), (right, y, z), (right, top, z), (x, top, z)
        faces += [(name, counts[name], (a, b, c)), (name, counts[name] + 1, (a, c, d))]
        counts[name] += 2
    return faces, digest


def wall_segments(faces, z):
    """Line segments where the mesh crosses the height z (the walls, seen from above)."""
    for _, _, tri in faces:
        points = set()
        for a, b in zip(tri, (*tri[1:], tri[0])):
            if abs(a[2] - z) < 1e-9:
                points.add(a[:2])
            if min(a[2], b[2]) < z < max(a[2], b[2]):
                t = (z - a[2]) / (b[2] - a[2])
                points.add((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
        if len(points) == 2:
            yield tuple(sorted(points))


class Grid:
    """A pixel grid laid over the building, used to trace the floor."""
    def __init__(self, low, high, spacing=RASTER):
        self.spacing = spacing
        self.x = floor(low[0]) - 1
        self.y = floor(low[1]) - 1
        self.width = ceil((high[0] - self.x + 1) / spacing)
        self.height = ceil((high[1] - self.y + 1) / spacing)

    def pixel(self, point):
        return round((point[0] - self.x) / self.spacing), round((point[1] - self.y) / self.spacing)

    def point(self, pixel):
        return self.x + pixel[0] * self.spacing, self.y + pixel[1] * self.spacing

    def image(self):
        return Image.new("1", (self.width, self.height))


@dataclass
class Building:
    folder: Path = DATA

    @cached_property
    def mesh(self):
        return read("mesh", self.folder)

    @cached_property
    def source_sha256(self):
        return self.mesh["source"]["sha256"]

    @cached_property
    def faces_and_hash(self):
        return with_corrections(self.mesh, self.folder)

    @property
    def faces(self):
        return self.faces_and_hash[0]

    @cached_property
    def levels(self):
        """Floor number -> the record with its mesh object and slab height."""
        return {row["floor"]: row for row in read("surface-audit", self.folder)["provisional_floor_levels"]}

    @cached_property
    def grid(self):
        return Grid(self.mesh["minimum_m"], self.mesh["maximum_m"])

    def floor_mask(self, floor_number):
        """True where a person's centre can stand on this floor, before body clearance."""
        level = self.levels[floor_number]
        z = level["candidate_slab_top_z_m"]
        support, walls = self.grid.image(), self.grid.image()
        draw_floor, draw_wall = ImageDraw.Draw(support), ImageDraw.Draw(walls)
        for name, _, tri in self.faces:
            if name != level["mesh_object"] and "back stairs" not in name.casefold():
                continue
            a, b, c = tri
            facing_up = (b[0] - a[0]) * (c[1] - a[1]) > (b[1] - a[1]) * (c[0] - a[0])
            if facing_up and all(abs(p[2] - z) <= LEVEL_TOLERANCE for p in tri):
                draw_floor.polygon([self.grid.pixel(p) for p in tri], fill=1)
        for a, b in wall_segments(self.faces, z + WALL_SLICE):
            draw_wall.line([self.grid.pixel(a), self.grid.pixel(b)], fill=1)
        return np.asarray(support) & ~np.asarray(walls)

    def floor_polygon(self, floor_number, bounds=FLOOR_BOUNDS):
        """The walkable floor as one shape in metres. Traced once, then kept in .cache."""
        mask = self.floor_mask(floor_number)
        key = hashlib.sha1(mask.tobytes() + repr((bounds, self.grid.spacing, mask.shape)).encode()).hexdigest()
        cached = CACHE / f"floor-{key}.wkb"
        import shapely
        if cached.exists():
            return shapely.from_wkb(cached.read_bytes())
        x_lo, y_lo = self.grid.pixel(bounds[:2])
        x_hi, y_hi = self.grid.pixel(bounds[2:])
        half = self.grid.spacing / 2
        rectangles = []
        for y in range(y_lo, y_hi + 1):
            row = mask[y, x_lo:x_hi + 1]
            edges = np.flatnonzero(np.diff(row, prepend=False, append=False))
            for left, right in zip(edges[::2], edges[1::2]):
                x0, yy = self.grid.point((x_lo + int(left), y))
                x1, _ = self.grid.point((x_lo + int(right) - 1, y))
                rectangles.append((x0 - half, yy - half, x1 + half, yy + half))
        polygon = union_all(box(*np.asarray(rectangles).T), grid_size=.0001)
        CACHE.mkdir(exist_ok=True)
        cached.write_bytes(shapely.to_wkb(polygon))
        return polygon
