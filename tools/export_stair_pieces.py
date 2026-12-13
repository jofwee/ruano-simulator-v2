"""One-off bridge: export each stair's shape from the old project's verified derivation.

Reads the old project (../ruano-simulator) and writes data/building/v2-stair-pieces.json.
Only geometry is exported, no movement code. Run it with the OLD project's Python:

    ..\ruano-simulator\.venv-jupedsim\Scripts\python.exe tools\export_stair_pieces.py
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
OLD = HERE.parent / "ruano-simulator"
sys.path.insert(0, str(OLD))

from audit_routes import navigation_faces                      # noqa: E402  (old project)
from run_jupedsim_route import ROUTES, read, trip_geometry     # noqa: E402  (old project)
from shapely import Polygon, box, get_parts, union_all         # noqa: E402

# Only the three rear stairs reach floors 4 and 5 (the thesis says the upper floors connect in the back half only).
TOP_FLOOR = {"rear-middle": 5, "rear-negative-x": 5, "rear-positive-x": 5}
DEFAULT_TOP = 3


def rings(polygon):
    return [[[round(x, 4), round(y, 4)] for x, y in ring.coords]
            for ring in (polygon.exterior, *polygon.interiors)]


def point(axis, run, cross):
    """Plan coordinates from a position along the run and one across it."""
    return [round(cross, 4), round(run, 4)] if axis == 1 else [round(run, 4), round(cross, 4)]


def entrance(cut, floor_z):
    f = cut.flight
    inward = 1 if f.landing_y > f.floor_y else -1
    vector = [0, inward] if cut.axis == 1 else [inward, 0]
    return {"line": [point(cut.axis, f.floor_y, f.left), point(cut.axis, f.floor_y, f.right)],
            "inward": vector, "floor_z_m": round(floor_z, 4)}


def flight(cut):
    f = cut.flight
    return {"axis": cut.axis, "toward_landing": cut.toward_landing,
            "left": round(f.left, 4), "right": round(f.right, 4),
            "floor_end": round(f.floor_y, 4), "landing_end": round(f.landing_y, 4),
            "plan_speed_m_s": round(f.speed, 5),
            "profile_run": [round(v, 4) for v in f.profile_y], "profile_z": [round(v, 4) for v in f.profile_z]}


def real_landing(faces, first, second, piece_area):
    """The flat slab the two flights meet at, taken straight from the mesh.

    The old landing measurement sometimes picked the last tread on one side instead of the slab
    (a strip 0.27 m wide), which left no room to turn the corner. Look for flat, upward faces just
    beyond the landing end of the flights, within half a step of the landing height, and keep all of
    them, so the landing joins both flights. Returns a polygon, or None if the piece already contains it.
    """
    f1, f2 = first.flight, second.flight
    axis = first.axis
    z = f1.height(f1.landing_y)
    away = -1 if f1.floor_y > f1.landing_y else 1                 # from the entrances toward the landing
    run = sorted((f1.landing_y - away * .4, f1.landing_y + away * 3.2))
    across = (min(f1.left, f2.left) - .05, max(f1.right, f2.right) + .05)
    window = box(run[0], across[0], run[1], across[1]) if axis == 0 else box(across[0], run[0], across[1], run[1])
    groups = {}
    for _, _, tri in faces:
        a, b, c = tri
        flat = all(abs(v[2] - tri[0][2]) < .02 for v in tri) and abs(tri[0][2] - z) <= .35
        up = (b[0] - a[0]) * (c[1] - a[1]) > (b[1] - a[1]) * (c[0] - a[0])
        if flat and up and window.intersects(Polygon([v[:2] for v in tri])):
            groups.setdefault(round(tri[0][2], 2), []).append(Polygon([v[:2] for v in tri]).intersection(window))
    # The slab itself, plus the last tread on each side of it (half a step above and below it).
    best = union_all([shape for group in groups.values() for shape in group]) if groups else None
    if best is None or best.difference(piece_area).area < 1.:
        return None
    return best


def main():
    building = OLD / "building"
    faces, _ = navigation_faces(read(building, "mesh"), building)
    stairs, source, fingerprint = [], None, None
    for name in ROUTES:
        top = TOP_FLOOR.get(name, DEFAULT_TOP)
        patches, cuts, heights, _, _, _, source, fingerprint = trip_geometry(building, name, top_floor=top, full_floor=True)
        pairs = []
        for k in range(len(cuts) // 2):
            upper, lower = top - k, top - k - 1
            area = patches[2*k + 1].area
            slab = real_landing(faces, cuts[2*k], cuts[2*k + 1], area)
            if slab is not None:
                print(f"  {name} {upper}-{lower}: added the real landing slab, {slab.difference(area).area:.2f} m2 beyond the old piece")
                # close hairline gaps where the slab meets the flights, so the shape is one clean polygon
                area = union_all([area, slab]).buffer(.003, join_style=2).buffer(-.003, join_style=2).simplify(.0005)
                assert area.is_valid and area.geom_type == "Polygon", f"{name} {upper}-{lower}: the joined shape is not a clean polygon"
            pairs.append({"upper_floor": upper, "lower_floor": lower,
                          "walkable_plan": [rings(part) for part in get_parts(area)],
                          "flights": [flight(cuts[2*k]), flight(cuts[2*k + 1])],
                          "entrance_upper": entrance(cuts[2*k], heights[upper]),
                          "entrance_lower": entrance(cuts[2*k + 1], heights[lower])})
        stairs.append({"id": name, "pairs": pairs})
    result = {"source_sha256": source, "navigation_corrections_sha256": fingerprint,
              "provenance": "Derived by the old project's trip_geometry from the stair, landing and aligned-tread data, "
                            "checked there against the Blender mesh. Rear stairs cover floors 5 to 1, the others 3 to 1.",
              "stairs": stairs}
    out = HERE / "data" / "building" / "v2-stair-pieces.json"
    out.write_text(json.dumps(result, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {out.name}: {len(stairs)} stairs, {sum(len(s['pairs']) for s in stairs)} pieces")


if __name__ == "__main__":
    main()
