"""Look for places in the walkable map that are too narrow for a person.

This only reports. It never changes the building. Run it with:  python -m ruano.audit
"""
import json
from pathlib import Path

import shapely
from PIL import Image, ImageDraw, ImageFont
from shapely import box, get_parts, union_all

from .building import Building, read

MIN_PASSAGE = .6        # a body is 0.45 m wide, and it needs a little room beside the walls
MIN_FOOTHOLD = .3       # thinner than this, nobody can step into it, so it can't trap anyone
OUT = Path(__file__).resolve().parent.parent / "runs" / "audit"


def tread_rectangle(tread):
    x, y = tread["center_xy_m"]
    across, along = tread["mesh_width_m"] / 2, tread["depth_m"] / 2
    return box(x - across, y - along, x + across, y + along) if tread["run_axis"] == 1 \
        else box(x - along, y - across, x + along, y + across)


def stair_footprints(building):
    """Each stair's treads in plan view: {(stair, lower floor, upper floor): shape}."""
    result = {}
    for stair in read("stairs", building.folder)["staircases"]:
        for link in stair["floor_connections"]:
            shape = union_all([tread_rectangle(t) for t in link["tread_candidates"]]).buffer(.15)
            result[(stair["id"], *link["between_floors"])] = shape
    return result


def thickness(piece):
    """Width of the widest circle that fits inside the piece."""
    return 2 * shapely.maximum_inscribed_circle(piece, tolerance=.01).length


def narrow_pieces(polygon, width=MIN_PASSAGE):
    """Parts of the floor that a person could step into but not pass: 0.3 m to 0.6 m thick."""
    core = polygon.buffer(-width / 2, join_style=2).buffer(width / 2, join_style=2)
    return [part for part in get_parts(polygon.difference(core.buffer(.002)))
            if part.area > .05 and MIN_FOOTHOLD <= thickness(part) < width]


def describe(piece, footprints, floor):
    rectangle = piece.minimum_rotated_rectangle
    xs, ys = rectangle.exterior.coords.xy
    sides = sorted([((xs[i+1]-xs[i])**2 + (ys[i+1]-ys[i])**2) ** .5 for i in range(2)])
    near = sorted({f"{name} ({low}-{up})" for (name, low, up), shape in footprints.items()
                   if floor in (low, up) and shape.distance(piece) < .3})
    return {"floor": floor, "bounds_xy_m": [round(v, 2) for v in piece.bounds],
            "thickness_m": round(thickness(piece), 2), "long_side_m": round(sides[1], 2),
            "area_m2": round(piece.area, 3), "near_stairs": near}


def audit(building=None, floors=(1, 2, 3)):
    building = building or Building()
    footprints = stair_footprints(building)
    report, shapes = [], {}
    for floor in floors:
        pieces = narrow_pieces(building.floor_polygon(floor))
        shapes[floor] = pieces
        report += [describe(piece, footprints, floor) for piece in pieces]
    return report, shapes, footprints, building


def draw(building, floor, pieces, footprints, path, scale=14):
    low, high = building.mesh["minimum_m"], building.mesh["maximum_m"]
    x0, y1 = low[0] - 1, high[1] + 1
    width, height = int((high[0] - low[0] + 2) * scale), int((high[1] - low[1] + 2) * scale)
    px = lambda x, y: ((x - x0) * scale, (y1 - y) * scale)
    image = Image.new("RGB", (width, height + 40), (30, 30, 33))
    d = ImageDraw.Draw(image)
    for part in get_parts(building.floor_polygon(floor)):
        d.polygon([px(*c) for c in part.exterior.coords], fill=(205, 203, 197))
        for ring in part.interiors:
            d.polygon([px(*c) for c in ring.coords], fill=(48, 48, 52))
    for (name, a, b), shape in footprints.items():
        if floor in (a, b):
            for part in get_parts(shape):
                d.line([px(*c) for c in part.exterior.coords], fill=(90, 130, 180), width=2)
    for piece in pieces:
        for part in get_parts(piece):
            d.polygon([px(*c) for c in part.exterior.coords], fill=(230, 120, 40))
        cx, cy = px(*piece.centroid.coords[0])
        d.ellipse([cx - 22, cy - 22, cx + 22, cy + 22], outline=(215, 60, 40), width=3)
    d.text((10, height + 10), f"Floor {floor}: orange = floor {MIN_FOOTHOLD}-{MIN_PASSAGE} m thick (circled), blue = stair treads",
           fill=(235, 235, 235), font=ImageFont.load_default(size=18))
    image.save(path)


def main():
    report, shapes, footprints, building = audit()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "narrow-passages.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    for floor, pieces in shapes.items():
        draw(building, floor, pieces, footprints, OUT / f"floor-{floor}.png")
    print(f"{len(report)} places on floors 1-3 that are {MIN_FOOTHOLD}-{MIN_PASSAGE} m thick: wide enough to step into, too narrow to pass")
    for row in sorted(report, key=lambda r: (r["floor"], -r["long_side_m"])):
        x0, y0, x1, y1 = row["bounds_xy_m"]
        near = ", ".join(row["near_stairs"]) or "not near a stair"
        print(f"  floor {row['floor']}: {row['long_side_m']:5.2f} m long, {row['thickness_m']:4.2f} m thick  at x {x0:7.2f}..{x1:7.2f}, y {y0:6.2f}..{y1:6.2f}  [{near}]")


if __name__ == "__main__":
    main()
