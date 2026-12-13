"""Write the areas people can walk on, as the simulation sees them, for the replay viewer to fill in.

Usage: python -m tools.export_viewer_areas   (from the ruano-simulator-v2 folder)
Writes viewer/data/v2-walk-areas.json
"""
import json
from pathlib import Path

from shapely import get_parts
from shapely.geometry import mapping

from ruano.building import Building
from ruano.floors import floor_region
from ruano.stairs import StairPiece, load_pieces

OUT = Path(__file__).resolve().parents[1] / "viewer" / "data" / "v2-walk-areas.json"


def polygons(area):
    return [[[list(map(lambda v: round(v, 3), c)) for c in ring] for ring in mapping(part)["coordinates"]]
            for part in get_parts(area)]


def main():
    building = Building()
    records = load_pieces(building.folder)
    pieces = [StairPiece(s["id"], p, .04) for s in records for p in s["pairs"]]
    floors = {number: polygons(floor_region(building, pieces, number)[0]) for number in sorted(building.levels)}
    stairs = [{"stair": s["id"], "upper": p["upper_floor"], "lower": p["lower_floor"], "plan": p["walkable_plan"]}
              for s in records for p in s["pairs"]]
    OUT.write_text(json.dumps({"floors": floors, "stairs": stairs}), encoding="utf-8")
    print("wrote", OUT, OUT.stat().st_size // 1024, "KB")


main()
