"""Run the stair test from the command line:  python -m ruano.run --count 108 --seed 42"""
import argparse
import time

from . import results
from .metrics import summary
from .scenarios import START_PATTERNS, STAIR_TEST, building_start, stair_test
from .world import World


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=350)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--limit", type=float, default=300., help="simulated seconds")
    parser.add_argument("--only-stair", choices=list(STAIR_TEST))
    parser.add_argument("--scenario", choices=("stair-test", "building"), default="stair-test",
                        help="stair-test: rooms on floors 3 and 2 only. building: every eligible room on all five floors.")
    parser.add_argument("--start", choices=list(START_PATTERNS), default="normal", help="building only: where the people start")
    args = parser.parse_args()
    started = time.time()
    world = World()
    if args.scenario == "building":
        building_start(world, args.count, args.seed, pattern=args.start)
    else:
        stair_test(world, args.count, args.seed, args.only_stair)
    print(f"loaded in {time.time() - started:.0f}s", flush=True)
    done = world.run(args.limit, report=lambda w: print(f"{w.time:5.0f}s simulated, {len(w.arrived)} out", flush=True))
    people = [plan.person for plan in world.plans.values()]
    squeezed = set().union(*(r.squeezed for r in (*world.floors.values(), *(p.region for p in world.pieces))))
    result = summary(people, squeezed)
    print("completed" if done else "incomplete", result, f"| ledges closed: {len(world.closed_ledges)} | {time.time() - started:.0f}s wall")
    name = f"school-ruano-v2-{args.scenario}-{args.count}-seed-{args.seed}" if args.scenario == "building" else f"school-ruano-v2-{args.count}-seed-{args.seed}" + (f"-{args.only_stair}" if args.only_stair else "")
    if args.start != "normal":
        name += f"-{args.start}"
    if not done:                    # a short or stopped run must never overwrite a finished result of the same name
        name += f"-incomplete-{args.limit:g}s"
    path = results.write(world, name, f"JuPedSim v2 - {args.count} people, seed {args.seed}", args.seed, args.count, args.only_stair,
                         extra={"scenario": args.scenario, "start": args.start, "time_limit_s": args.limit})
    print("saved", path)


if __name__ == "__main__":
    main()
