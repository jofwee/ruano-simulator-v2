"""Debug aid: run the stair test and list everyone who is stalled at the end.

    python tools/stuck_people.py --only-stair front-negative-x --seed 71 --until 200
"""
import argparse
import sys
from math import dist
from pathlib import Path

from shapely import Point

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ruano.metrics import longest_stall                      # noqa: E402
from ruano.scenarios import stair_test                      # noqa: E402
from ruano.world import World                               # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("--count", type=int, default=108)
parser.add_argument("--seed", type=int, default=42)
parser.add_argument("--only-stair", default=None)
parser.add_argument("--until", type=float, default=200)
args = parser.parse_args()
world = World()
stair_test(world, args.count, args.seed, args.only_stair)
world.run(args.until)
print(f"t = {world.time:.0f}s: {len(world.arrived)} of {len(world.plans)} out")
for plan in world.plans.values():
    person = plan.person
    if person.arrived_at is not None or longest_stall(person.history) < 30:
        continue
    region = plan.place
    slot = region.slots[person.id]
    point = region.position(person)
    agent = region.sim.agent(slot.agent)
    near = sorted(round(dist(point, tuple(region.sim.agent(o).position)), 2) for o in region.sim.agents_in_range(point, 1.2) if o != slot.agent)
    print(f"person {person.id} in {region.name}: at ({point[0]:.2f}, {point[1]:.2f}) radius now {agent.model.radius:.3f} (full {person.radius}) "
          f"goal ({slot.goal[0]:.2f}, {slot.goal[1]:.2f}) at_goal={slot.at_goal} wall {region.edges.distance(Point(point)):.3f} neighbours {near}")
