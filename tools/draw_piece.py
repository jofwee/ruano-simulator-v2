"""Debug aid: draw one stair piece with the people inside it.

    python tools/draw_piece.py --stair middle-negative-x --pair 2 --until 100 --out runs/piece.png
"""
import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ruano.scenarios import stair_test            # noqa: E402
from ruano.world import World                     # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("--stair", required=True)
parser.add_argument("--pair", type=int, required=True, help="upper floor of the piece, 3 or 2")
parser.add_argument("--until", type=float, default=100)
parser.add_argument("--count", type=int, default=108)
parser.add_argument("--seed", type=int, default=42)
parser.add_argument("--out", default="runs/piece.png")
args = parser.parse_args()
world = World()
stair_test(world, args.count, args.seed, args.stair)
world.run(args.until)
piece = world.by_stair[args.stair][args.pair]
x0, y0, x1, y1 = piece.area.bounds
S = 100
W, H = int((x1 - x0 + 2) * S), int((y1 - y0 + 2) * S)
px = lambda x, y: ((x - x0 + 1) * S, (y1 + 1 - y) * S)
img = Image.new("RGB", (W, H + 40), (30, 30, 33))
d = ImageDraw.Draw(img)
for part in ([piece.area] if piece.area.geom_type == "Polygon" else list(piece.area.geoms)):
    d.polygon([px(*c) for c in part.exterior.coords], fill=(205, 203, 197))
    for ring in part.interiors:
        d.polygon([px(*c) for c in ring.coords], fill=(48, 48, 52))
for f in piece.flights:
    a, b = (f.left, f.floor_end), (f.right, f.landing_end)
    pts = [(f.left, f.floor_end), (f.right, f.floor_end), (f.right, f.landing_end), (f.left, f.landing_end)] if f.axis == 1 \
        else [(f.floor_end, f.left), (f.floor_end, f.right), (f.landing_end, f.right), (f.landing_end, f.left)]
    d.line([px(*p) for p in pts + [pts[0]]], fill=(90, 130, 180), width=2)
for name, m, color in (("upper entrance", piece.upper, (60, 170, 90)), ("lower entrance", piece.lower, (220, 90, 60))):
    d.line([px(*m.a), px(*m.b)], fill=color, width=5)
font = ImageFont.load_default(size=14)
for person_id, slot in piece.region.slots.items():
    person = piece.region.people[person_id]
    x, y = piece.region.position(person)
    r = person.radius * S
    cx, cy = px(x, y)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(96, 120, 150), outline=(20, 20, 24))
    gx, gy = px(*slot.goal)
    d.ellipse([gx - 3, gy - 3, gx + 3, gy + 3], fill=(220, 90, 60))
d.text((10, H + 12), f"{piece.name} at {world.time:.0f}s: {len(piece.region.slots)} people. green line = upper entrance, red = lower entrance (goals are red dots)", fill=(235, 235, 235), font=font)
Path(args.out).parent.mkdir(exist_ok=True)
img.save(args.out); print(args.out, img.size)
