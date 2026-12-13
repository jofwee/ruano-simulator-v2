"""Draw a floor window with the stair entrances and where people ended up stuck in a saved result.

    python tools/draw_stuck_spot.py runs/results/v2-....json --floor 5 --window=-2,-10,10,0 --out runs/spot.png
"""
import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from shapely import box

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ruano.world import World                     # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("result")
parser.add_argument("--floor", type=int, required=True)
parser.add_argument("--window", required=True)
parser.add_argument("--out", default="runs/spot.png")
args = parser.parse_args()
x0, y0, x1, y1 = (float(v) for v in args.window.split(","))
world = World()
data = json.load(open(args.result))
S = 100
W, H = int((x1 - x0) * S), int((y1 - y0) * S)
px = lambda x, y: ((x - x0) * S, (y1 - y) * S)
img = Image.new("RGB", (W, H + 36), (30, 30, 33)); d = ImageDraw.Draw(img)
d.rectangle([0, 0, W, H], fill=(48, 48, 52))
area = world.floors[args.floor].area.intersection(box(x0, y0, x1, y1))
for part in ([area] if area.geom_type == "Polygon" else list(area.geoms)):
    d.polygon([px(*c) for c in part.exterior.coords], fill=(205, 203, 197))
    for ring in part.interiors:
        d.polygon([px(*c) for c in ring.coords], fill=(48, 48, 52))
font = ImageFont.load_default(size=13)
for piece in world.pieces:
    for floor, m, color, label in ((piece.upper_floor, piece.upper, (60, 170, 90), "down-stair entrance"),
                                   (piece.lower_floor, piece.lower, (220, 90, 60), "arrival from above")):
        if floor == args.floor:
            d.line([px(*m.a), px(*m.b)], fill=color, width=5)
            d.text(px(*m.a), f"{piece.name} {label}", fill=color, font=font)
for w in data["walkers"]:
    if w["arrival_time_s"] is None and w["positions"][-1]["floor"] == args.floor:
        x, y, _ = w["positions"][-1]["xyz_m"]
        cx, cy = px(x, y); r = w["body_width_m"] / 2 * S
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(230, 130, 40), outline=(20, 20, 24))
d.text((10, H + 10), f"floor {args.floor}: orange = never got out ({Path(args.result).name[10:60]})", fill=(235, 235, 235), font=ImageFont.load_default(size=14))
Path(args.out).parent.mkdir(exist_ok=True); img.save(args.out); print(args.out)
