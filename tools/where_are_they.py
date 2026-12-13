"""Debug aid: run the stair test to a time and show where everyone is and what they wait for.

    python tools/where_are_they.py --count 108 --only-stair middle-negative-x --until 120
"""
import argparse
import sys
from collections import Counter
from math import dist
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ruano.metrics import longest_stall                      # noqa: E402
from ruano.scenarios import stair_test                      # noqa: E402
from ruano.world import World                               # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("--count", type=int, default=108)
parser.add_argument("--seed", type=int, default=42)
parser.add_argument("--only-stair", default=None)
parser.add_argument("--until", type=float, default=120)
args = parser.parse_args()
world = World()
stair_test(world, args.count, args.seed, args.only_stair)
world.run(args.until)
print(f"t = {world.time:.0f}s: {len(world.arrived)} of {len(world.plans)} out")
regions = {r.name: r for r in (*world.floors.values(), *(p.region for p in world.pieces))}
for name, region in regions.items():
    if not region.slots:
        continue
    waiting = region.waiting_at_goal()
    print(f"  {name:28s} {len(region.slots):3d} people, {len(waiting):3d} at their goal and waiting to move on")
stuck = Counter()
for plan in world.plans.values():
    if plan.person.arrived_at is None and len(plan.person.history) > 1:
        if longest_stall(plan.person.history) > 20 and plan.person.history[-1][0] > world.time - 5:
            stuck[plan.place.name] += 1
print("stalled >20 s and still stalled:", dict(stuck))
