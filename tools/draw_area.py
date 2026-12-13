"""Debug aid: draw part of a floor with the people on it, plus the stair pieces beside it.

    python tools/draw_area.py --floor 2 --window -9,2,9,10 --until 100 --count 750 --seed 71 --out runs/area.png
Orange people have not moved in the last 5 s. Green and red lines are stair entrances.
"""
import argparse
import sys
from math import dist
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from shapely import box

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ruano.scenarios import stair_test            # noqa: E402
from ruano.world import World                     # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("--floor", type=int, required=True)
parser.add_argument("--window", required=True, help="x0,y0,x1,y1 in metres")
parser.add_argument("--until", type=float, default=100)
parser.add_argument("--count", type=int, default=750)
parser.add_argument("--seed", type=int, default=71)
parser.add_argument("--out", default="runs/area.png")
args = parser.parse_args()
x0, y0, x1, y1 = (float(v) for v in args.window.split(","))
world = World()
stair_test(world, args.count, args.seed)
world.run(args.until)
S = 90
W, H = int((x1 - x0) * S), int((y1 - y0) * S)
px = lambda x, y: ((x - x0) * S, (y1 - y) * S)
img = Image.new("RGB", (W, H + 36), (30, 30, 33)); d = ImageDraw.Draw(img)
d.rectangle([0, 0, W, H], fill=(48, 48, 52))
def fill(geom, color):
    for part in ([geom] if geom.geom_type == "Polygon" else list(geom.geoms)):
        d.polygon([px(*c) for c in part.exterior.coords], fill=color)
        for ring in part.interiors:
            d.polygon([px(*c) for c in ring.coords], fill=(48, 48, 52))
window = box(x0, y0, x1, y1)
fill(world.floors[args.floor].area.intersection(window), (205, 203, 197))
for piece in world.pieces:
    if args.floor in (piece.upper_floor, piece.lower_floor):
        for m, color in ((piece.upper, (60, 170, 90)), (piece.lower, (220, 90, 60))):
            if (piece.upper_floor if m is piece.upper else piece.lower_floor) == args.floor:
                d.line([px(*m.a), px(*m.b)], fill=color, width=5)
region = world.floors[args.floor]
count = 0
for person in region.people.values():
    x, y = region.position(person)
    if not (x0 - 1 < x < x1 + 1 and y0 - 1 < y < y1 + 1):
        continue
    count += 1
    recent = [s for s in person.history if s[0] >= world.time - 5]
    still = len(recent) > 1 and dist(recent[0][1:3], recent[-1][1:3]) < .15
    r = person.radius * S; cx, cy = px(x, y)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(230, 130, 40) if still else (96, 120, 150), outline=(20, 20, 24))
    d.text((cx - 8, cy - 7), str(person.id), fill=(255, 255, 255), font=ImageFont.load_default(size=11))
d.text((10, H + 10), f"floor {args.floor} at {world.time:.0f}s, window x {x0}..{x1}, y {y0}..{y1}: {count} people (orange = not moved in 5 s)", fill=(235, 235, 235), font=ImageFont.load_default(size=15))
Path(args.out).parent.mkdir(exist_ok=True); img.save(args.out); print(args.out, img.size, count, "people shown")
