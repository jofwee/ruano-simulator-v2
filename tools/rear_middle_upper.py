"""Reproduce the upper rear-middle stair (floors 5 to 4) with a small crowd and draw the stair piece."""
import sys
from pathlib import Path
from random import Random

from PIL import Image, ImageDraw, ImageFont
from shapely import Point

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ruano.metrics import longest_stall                       # noqa: E402
from ruano.people import thesis_person                        # noqa: E402
from ruano.world import World                                 # noqa: E402

COUNT, UNTIL = int(sys.argv[1]) if len(sys.argv) > 1 else 40, float(sys.argv[2]) if len(sys.argv) > 2 else 90
world = World()
piece = world.by_stair["rear-middle"][5]
floor = world.floors[5]
rng = Random(5)
near = Point(piece.upper.point(.5, -3.))
spots = []
while len(spots) < COUNT:
    p = (near.x + rng.uniform(-1, 4), near.y + rng.uniform(-2.2, 2.2))
    if floor.area.buffer(-.31).covers(Point(p)) and all(((p[0]-q[0])**2 + (p[1]-q[1])**2) ** .5 >= .49 for q in spots):
        spots.append(p)
for i, p in enumerate(spots, 1):
    world.start(thesis_person(i, rng.random()), p, 5, "rear-middle", 3)
world.run(UNTIL)
print(f"t={world.time:.0f}s: out {len(world.arrived)} of {COUNT}; in piece 5-4: {len(piece.region.slots)}; in piece 4-3: {len(world.by_stair['rear-middle'][4].region.slots)}")
x0, y0, x1, y1 = piece.area.bounds
S = 90
W, H = int((x1 - x0 + 2) * S), int((y1 - y0 + 2) * S)
px = lambda x, y: ((x - x0 + 1) * S, (y1 + 1 - y) * S)
img = Image.new("RGB", (W, H + 34), (30, 30, 33)); d = ImageDraw.Draw(img)
for part in ([piece.area] if piece.area.geom_type == "Polygon" else list(piece.area.geoms)):
    d.polygon([px(*c) for c in part.exterior.coords], fill=(205, 203, 197))
    for ring in part.interiors:
        d.polygon([px(*c) for c in ring.coords], fill=(48, 48, 52))
for f in piece.flights:
    pts = [(f.left, f.floor_end), (f.right, f.floor_end), (f.right, f.landing_end), (f.left, f.landing_end)] if f.axis == 1 \
        else [(f.floor_end, f.left), (f.floor_end, f.right), (f.landing_end, f.right), (f.landing_end, f.left)]
    d.line([px(*p) for p in pts + [pts[0]]], fill=(90, 130, 180), width=2)
for m, color in ((piece.upper, (60, 170, 90)), (piece.lower, (220, 90, 60))):
    d.line([px(*m.a), px(*m.b)], fill=color, width=5)
for pid, slot in piece.region.slots.items():
    person = piece.region.people[pid]; x, y = piece.region.position(person); r = person.radius * S; cx, cy = px(x, y)
    still = longest_stall(person.history) > 20 and person.history[-1][0] > world.time - 5
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(230, 130, 40) if still else (96, 120, 150), outline=(20, 20, 24))
    gx, gy = px(*slot.goal); d.ellipse([gx - 3, gy - 3, gx + 3, gy + 3], fill=(220, 90, 60))
d.text((10, H + 8), f"{piece.name} at {world.time:.0f}s. green = upper entrance, red = lower entrance, blue = flights, orange = stalled", fill=(235, 235, 235), font=ImageFont.load_default(size=14))
Path("runs").mkdir(exist_ok=True); img.save("runs/rear-middle-5-4.png"); print("runs/rear-middle-5-4.png", img.size)
