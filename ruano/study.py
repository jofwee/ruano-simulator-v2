"""The experiment runner (plan.md 6c and section 7): 5 fire scenarios x 4 groups x 3 trials = 60 runs.

    python -m ruano.study run --scenario 1 --group dynamic-dijkstra --trial 1
    python -m ruano.study all                      # the 60 runs; skips any that are already done (resume)
    python -m ruano.study rehearsal                # 1 scenario x 4 groups x 1 trial at a reduced population

Within a scenario and trial all four groups use the same seed (so the same starting positions, sexes and
first 21%). The fire is the same for the three trials. Every trial writes one row to runs/study/trials.csv
(its identity, settings, outcome and versions) and one JSON file; positions are kept only when asked for.

What stops a run from being a study run: no FDS output for the scenario (MissingFireData), no official
routes for a static group (MissingOfficialRoutes). A rehearsal may use a made-up fire and the nearest-stair
start instead; its rows say so in the `placeholders` column and are never mixed with study rows.
"""
import argparse
import csv
import json
import time
from pathlib import Path

from . import results
from .building import read
from .guidance import GROUPS, DijkstraAdvisor, MissingOfficialRoutes, official_routes
from .measures import peak_memory_mb
from .hazard import UPDATE_EVERY, FdsFire, MissingFireData, SyntheticFire, for_world
from .observe import Observer
from .scenarios import building_start
from .world import World

ROOT = Path(__file__).resolve().parent.parent
STUDY = ROOT / "runs" / "study"
SCENARIOS = ROOT / "data" / "scenarios.json"
FDS = ROOT / "data" / "fds"
POPULATION = 2919
TIME_LIMIT = 1800.            # s of simulated time (plan.md section 4; provisional)
TRIALS = 3
COLUMNS = ["trial_id", "scenario", "group", "trial", "seed", "people", "status", "eet_s", "arrived", "remaining",
           "never_responded", "stranded", "reroutes", "reroutes_closure", "cycles", "route_update_count", "route_update_mean_ms",
           "route_update_max_ms", "longest_stall_s", "crowded_square_samples", "worst_density", "wall_s", "peak_memory_mb", "sim_end_s",
           "fire", "limits_status", "response", "placeholders", "checkpoint", "code_version", "building_sha256"]


def scenarios():
    return {row["id"]: row for row in json.loads(SCENARIOS.read_text(encoding="utf-8"))["scenarios"]}


def trial_seed(scenario, trial):
    """The seed sets the starting positions, who is male or female and who is in the first 21%."""
    return 100 * scenario + trial


def trial_id(scenario, group, trial, count):
    return f"s{scenario}-{group}-t{trial}" + ("" if count == POPULATION else f"-n{count}")


def make_fire(world, scenario, kind):
    """The scenario's fire: its FDS output, or (rehearsals only) a made-up growing circle."""
    if kind == "fds":
        folder = FDS / scenario["fds_folder"]
        if not folder.is_dir():
            raise MissingFireData(f"no FDS output for scenario {scenario['id']}: expected {folder}")
        return for_world(world, FdsFire, folder)
    room = world.room_boxes[scenario["ignition_rooms"][0]]
    floor = int(scenario["ignition_rooms"][0][1])
    centre = room.centroid
    return for_world(world, SyntheticFire, floor=floor, x=centre.x, y=centre.y, start_radius=3., growth_m_per_s=.04)


def make_advisors(group, checkpoint):
    advisors = {"dijkstra": DijkstraAdvisor()}
    if GROUPS[group].advisor == "dqn":
        if checkpoint is None:
            raise FileNotFoundError("The ML groups need a frozen checkpoint (--checkpoint). Train one with python -m ruano.dqn train.")
        from .dqn import DQNAdvisor
        advisors["dqn"] = DQNAdvisor.load(checkpoint)
    return advisors


def run_trial(scenario_id, group, trial, count=POPULATION, fire="fds", response="21/79", placeholder_routes=False,
              checkpoint=None, traces=False, limit=TIME_LIMIT, out=STUDY, csv_name="trials.csv", report=None):
    scenario = scenarios()[scenario_id]
    spec = GROUPS[group]
    seed = trial_seed(scenario_id, trial)
    started = time.time()
    world = World()
    routes, placeholders = None, []
    if not spec.dynamic:
        try:
            routes = official_routes()
        except MissingOfficialRoutes:
            if not placeholder_routes:
                raise
            placeholders.append("static groups use the nearest-stair start instead of the official routes (Q8)")
    if fire != "fds":
        placeholders.append("made-up fire, not FDS")
    world.configure(make_fire(world, scenario, fire), spec, make_advisors(group, checkpoint), scenario["locked_exits"])
    building_start(world, count, seed, response=response, routes=routes)
    observer = Observer(world)
    done = False
    while len(world.arrived) < len(world.plans) and world.time < limit:
        world.step()
        observer.look()
        if not any(plan.person.arrived_at is None and plan.stranded_since is None and
                   (world.response is None or world.response.records[plan.person.id].triggered_at is not None)
                   for plan in world.plans.values()):
            break                       # nobody is walking and nobody can be reached any more: the rest never respond
        if report and round(world.time / world.dt) % round(10 / world.dt) == 0:
            report(world)
    done = len(world.arrived) == len(world.plans)
    from .metrics import summary
    people = [plan.person for plan in world.plans.values()]
    squeezed = set().union(*(r.squeezed for r in (*world.floors.values(), *(p.region for p in world.pieces))))
    stats = summary(people, squeezed)
    never = world.response.never_responded() if world.response else []
    crowd = observer.report()
    updates = world.route_seconds
    remaining = [plan for plan in world.plans.values() if plan.person.arrived_at is None]
    never_ids = {i for i in never}
    # Option A (decided 3 Dec 2026): EET is when the last person who responded got out; people nobody reached are reported, not timed.
    done = all(plan.person.id in never_ids for plan in remaining)
    name = trial_id(scenario_id, group, trial, count)
    row = {
        "trial_id": name, "scenario": scenario_id, "group": group, "trial": trial, "seed": seed, "people": count,
        "status": "completed" if done else "incomplete", "eet_s": round(max(p.arrived_at for p in people if p.arrived_at is not None), 2) if done and world.arrived else "",
        "arrived": len(world.arrived), "remaining": len(remaining), "never_responded": len(never),
        "stranded": sum(1 for plan in remaining if plan.stranded_since is not None),
        "reroutes": sum(len(plan.reroutes) for plan in world.plans.values()),
        "reroutes_closure": sum(1 for plan in world.plans.values() for r in plan.reroutes if r["cause"] == "closure"),
        "cycles": sum(plan.cycles for plan in world.plans.values()),
        "route_update_count": len(updates), "route_update_mean_ms": round(1000 * sum(updates) / max(1, len(updates)), 2),
        "route_update_max_ms": round(1000 * max(updates, default=0.), 2), "longest_stall_s": round(stats["longest_stall_s"], 1),
        "crowded_square_samples": crowd["crowded_square_samples"], "worst_density": crowd["worst_density_people_per_m2"],
        "wall_s": round(time.time() - started), "peak_memory_mb": peak_memory_mb(), "sim_end_s": round(world.time, 1),
        "fire": world.hazard.description, "limits_status": world.hazard.limits.status, "response": response,
        "placeholders": "; ".join(placeholders), "checkpoint": checkpoint or "", "code_version": results.CODE_VERSION,
        "building_sha256": world.building.source_sha256[:12],
    }
    extra = {"study": {**{k: v for k, v in row.items()}, "limits": world.hazard.limits.describe(),
                       "crowding": crowd, "never_responded_people": never,
                       "remaining_people": [{"id": plan.person.id, "place": plan.person.history[-1][4],
                                             "xy_m": [round(plan.person.history[-1][1], 2), round(plan.person.history[-1][2], 2)],
                                             "stranded": plan.stranded_since is not None} for plan in remaining],
                       "response_records": {str(i): {"first": r.first, "triggered_at_s": r.triggered_at, "by": r.triggered_by, "how": r.how}
                                            for i, r in (world.response.records.items() if world.response else [])} if traces else {}}}
    out = Path(out)
    results.write(world, f"school-egress-{name}", f"Egress {name}", seed, count, folder=out / "json", traces=traces, extra=extra)
    append_row(out / csv_name, row)
    return row


def append_row(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = not path.is_file()
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, COLUMNS)
        if fresh:
            writer.writeheader()
        writer.writerow(row)


def done_ids(path):
    """Trials already finished, from this CSV and from every worker's CSV next to it."""
    ids = set()
    for file in sorted(Path(path).parent.glob("trials*.csv")):
        with file.open(newline="", encoding="utf-8") as handle:
            ids |= {row["trial_id"] for row in csv.DictReader(handle)}
    return ids


def merge(folder):
    """Put every worker's rows into trials.csv (one row per trial)."""
    folder = Path(folder)
    rows = {}
    for file in sorted(folder.glob("trials*.csv")):
        with file.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                rows[row["trial_id"]] = row
    for file in folder.glob("trials-w*.csv"):
        file.unlink()
    target = folder / "trials.csv"
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, COLUMNS)
        writer.writeheader()
        writer.writerows(rows[k] for k in sorted(rows))
    return len(rows)


def plan_of_trials(scenario_ids=None, groups=None, trials=TRIALS):
    return [(s, g, t) for s in (scenario_ids or sorted(scenarios())) for t in range(1, trials + 1) for g in (groups or GROUPS)]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "all", "rehearsal"):
        p = sub.add_parser(name)
        p.add_argument("--count", type=int, default=POPULATION if name != "rehearsal" else 700)
        p.add_argument("--fire", choices=("fds", "synthetic"), default="fds" if name != "rehearsal" else "synthetic")
        p.add_argument("--response", choices=("21/79", "all"), default="21/79")
        p.add_argument("--placeholder-routes", action="store_true", help="rehearsal only: static groups use the nearest-stair start")
        p.add_argument("--checkpoint", default=None)
        p.add_argument("--traces", action="store_true", help="keep every person's positions (large files)")
        p.add_argument("--out", default=str(STUDY))
        p.add_argument("--limit", type=float, default=TIME_LIMIT)
    merge_parser = sub.add_parser("merge")
    merge_parser.add_argument("--out", default=str(STUDY))
    sub.choices["run"].add_argument("--scenario", type=int, required=True)
    sub.choices["run"].add_argument("--group", choices=list(GROUPS), required=True)
    sub.choices["run"].add_argument("--trial", type=int, required=True)
    sub.choices["rehearsal"].add_argument("--scenario", type=int, default=1)
    sub.choices["all"].add_argument("--scenarios", type=int, nargs="*")
    sub.choices["all"].add_argument("--groups", nargs="*", choices=list(GROUPS))
    sub.choices["all"].add_argument("--worker", type=int, default=0, help="with --workers N: do only the trials whose number is worker (mod N)")
    sub.choices["all"].add_argument("--workers", type=int, default=1)
    args = parser.parse_args(argv)
    if args.command == "merge":
        print(merge(args.out), "trials in", Path(args.out) / "trials.csv")
        return
    out = Path(args.out)
    csv_name = f"trials-w{args.worker}.csv" if args.command == "all" and args.workers > 1 else "trials.csv"
    if args.command == "run":
        todo = [(args.scenario, args.group, args.trial)]
    elif args.command == "rehearsal":
        args.placeholder_routes = True
        todo = [(args.scenario, g, 1) for g in GROUPS]
        out = out.parent / "rehearsal" if out == STUDY else out
    else:
        todo = [t for i, t in enumerate(plan_of_trials(args.scenarios, args.groups)) if i % args.workers == args.worker]
    finished = done_ids(out / "trials.csv")
    for scenario, group, trial in todo:
        name = trial_id(scenario, group, trial, args.count)
        if name in finished:
            print("skip (done)", name, flush=True)
            continue
        print("run", name, flush=True)
        row = run_trial(scenario, group, trial, args.count, args.fire, args.response, args.placeholder_routes,
                        args.checkpoint, args.traces, args.limit, out, csv_name,
                        report=lambda w: print(f"  {w.time:5.0f}s simulated, {len(w.arrived)} out", flush=True))
        print("  ", {k: row[k] for k in ("status", "eet_s", "arrived", "remaining", "never_responded", "reroutes")}, flush=True)


if __name__ == "__main__":
    main()
