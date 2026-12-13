"""The checks plan.md milestone 5 asks for, as commands that print a short report.

    python -m ruano.validate response --count 750 --seed 42     # p. 61: everyone at the alarm vs the 21/79 rule
    python -m ruano.validate individual --room F5-S03 --seed 42  # p. 61: one occupant's distance, path and time agree
    python -m ruano.validate limit --count 2919 --seed 42        # the 30-minute limit sits well above the slowest clear run
    python -m ruano.validate speeds                              # pp. 60-61: flat and stair walking speeds

Reports go to runs/validation/<name>.md. They report; they do not decide whether the model is valid.
"""
import argparse
import json
from math import dist
from pathlib import Path

from shapely import box

from . import crowd
from .building import read
from .metrics import summary
from .crowd import Region
from .people import Person
from .results import travel_distance
from .scenarios import building_start
from .stairs import Mouth
from .world import World

REPORTS = Path(__file__).resolve().parent.parent / "runs" / "validation"
TIME_LIMIT = 1800.
FLAT_SPEEDS = (2.0, 1.5, 1.0)          # m/s, p. 60
STAIR_SPEEDS = (0.8, 0.6, 0.4)         # m/s down the slope, p. 61
FLAT_FOR_STAIRS = 1.5                  # m/s on the flat during the stair checks, p. 60
DECIDED_STAIR_SPEED = .44              # m/s down the slope: what the flights' plan speeds were made from
FLAT_LENGTH = 10.                      # m
TEST_STAIR = "middle-negative-x"       # from floor 2 down to floor 1


def _run(world, limit, report=None):
    while len(world.arrived) < len(world.plans) and world.time < limit:
        world.step()
        if report and round(world.time / world.dt) % round(30 / world.dt) == 0:
            report(world)
        if not any(p.person.arrived_at is None and (world.response is None or world.response.records[p.person.id].triggered_at is not None)
                   for p in world.plans.values()):
            break


def response(count, seed, log=print):
    rows = {}
    for mode in ("all", "21/79"):
        world = World()
        building_start(world, count, seed, response=mode)
        _run(world, TIME_LIMIT, lambda w: log(f"  {mode}: {w.time:.0f} s, {len(w.arrived)} out"))
        people = [p.person for p in world.plans.values()]
        arrived = [p.arrived_at for p in people if p.arrived_at is not None]
        never = world.response.never_responded()
        triggered = [r for r in world.response.records.values() if not r.first and r.triggered_at is not None]
        rows[mode] = {"people": count, "out": len(arrived), "last_out_s": round(max(arrived), 1) if arrived else None,
                      "mean_out_s": round(sum(arrived) / len(arrived), 1) if arrived else None,
                      "never_responded": len(never), "started_by_meeting": len(triggered),
                      "mean_trigger_s": round(sum(r.triggered_at for r in triggered) / len(triggered), 1) if triggered else None,
                      "max_trigger_s": round(max((r.triggered_at for r in triggered), default=0.), 1),
                      "by_same_room": sum(1 for r in triggered if r.how == "same room"),
                      "by_passing_within_10m": sum(1 for r in triggered if r.how == "passed within 10 m")}
    a, b = rows["all"], rows["21/79"]
    text = [f"# Response verification (no fire), {count} people, seed {seed}", "",
            "| | everyone at the alarm | 21% at the alarm, 79% when they meet one |", "| --- | --- | --- |"]
    for key in a:
        text.append(f"| {key} | {a[key]} | {b[key]} |")
    if a["last_out_s"] and b["last_out_s"]:
        text += ["", f"The 21/79 rule delays the last person out by {b['last_out_s'] - a['last_out_s']:.1f} s "
                     f"and the average person by {b['mean_out_s'] - a['mean_out_s']:.1f} s. "
                     f"{b['never_responded']} people were never reached and stay where they are (recorded as non-responders)."]
    return "\n".join(text) + "\n", rows


def flat_walk(speed):
    """One walker on flat ground from a fixed start across a fixed exit line FLAT_LENGTH away."""
    region = Region(box(-1, 0, FLAT_LENGTH + 2, 2), reach=0.)
    line = Mouth((FLAT_LENGTH, 0.), (FLAT_LENGTH, 2.), (-1., 0.), 0., -1)       # counted when the body centre crosses it
    person = Person(1, .225, speed)
    region.add(person, (0., 1.), (FLAT_LENGTH, 1.), line)
    region.run(60.)
    return {"speed_m_s": speed, "distance_m": FLAT_LENGTH, "took_s": person.arrived_at,
            "expected_s": FLAT_LENGTH / speed, "step_s": region.dt}


def stair_walk(stair_speed, walk=FLAT_FOR_STAIRS, building=None):
    """One walker from floor 2, down one stair, out of the building. The expected time is the sum, over the
    recorded path, of each segment's length divided by the speed set for that ground."""
    kept = crowd.RECORD_EVERY
    try:
        crowd.RECORD_EVERY = .04                                   # every step, so no segment straddles two surfaces
        world = World(building)
        for piece in world.pieces:
            for flight in piece.flights:
                flight.plan_speed *= stair_speed / DECIDED_STAIR_SPEED
        piece = world.by_stair[TEST_STAIR][2]
        exits = [(((e["endpoints_xy_m"][0][0] + e["endpoints_xy_m"][1][0]) / 2, e["supported_interior_threshold_y_m"]), e["exit"])
                 for e in world.exits.values()]
        exit_id = min(exits, key=lambda row: dist(piece.lower.point(.5), row[0]))[1]
        person = Person(1, .225, walk)
        world.start(person, piece.upper.point(.5, -2.), 2, TEST_STAIR, exit_id)
        world.run(200.)
    finally:
        crowd.RECORD_EVERY = kept
    flat = flight_length = expected = foot_m = foot_s = 0.
    ratios = []
    for a, b in zip(person.history, person.history[1:]):
        length, seconds = dist(a[1:3], b[1:3]), b[0] - a[0]
        flight = next((f for f in piece.flights if f.contains(a[1:3])), None) if a[4] == piece.name else None
        expected += length / (flight.plan_speed if flight else walk)
        if flight:
            flight_length += length
            ratios.append(length / seconds / flight.plan_speed)
        else:
            flat += length
        if a[4] == piece.name and b[4] != a[4]:                    # the step from the stair onto the floor below
            foot_m, foot_s = length, seconds - length / walk
    return {"stair_speed_m_s": stair_speed, "flat_speed_m_s": walk, "took_s": person.arrived_at, "expected_s": expected,
            "flat_m": flat, "flight_m": flight_length, "flight_speed_ratio": sorted(ratios)[len(ratios) // 2],
            "foot_step_m": foot_m, "foot_step_s": foot_s, "step_s": world.dt}


def speeds(log=print):
    flats = [flat_walk(v) for v in FLAT_SPEEDS]
    text = ["# Speed verification (pp. 60-61): one walker, no fire, same start and exit", "", "## Flat ground", "",
            "| speed (m/s) | distance (m) | expected (s) | simulated (s) | difference (s) |", "| --- | --- | --- | --- | --- |"]
    text += [f"| {r['speed_m_s']} | {r['distance_m']:.0f} | {r['expected_s']:.2f} | {r['took_s']:.2f} | {r['took_s'] - r['expected_s']:+.2f} |" for r in flats]
    text += ["", f"## Stairs (flat speed {FLAT_FOR_STAIRS} m/s, floor 2 down {TEST_STAIR} to the nearest exit)", "",
             "| stair speed (m/s) | speed on flights / set speed | sum of segments (s) | simulated (s) | simulated vs sum |",
             "| --- | --- | --- | --- | --- |"]
    stairs = []
    building = World().building
    for v in (*STAIR_SPEEDS, DECIDED_STAIR_SPEED):
        log(f"  stair {v} m/s")
        row = stair_walk(v, building=building)
        stairs.append(row)
        text.append(f"| {v}{' (the study value)' if v == DECIDED_STAIR_SPEED else ''} | {row['flight_speed_ratio']:.3f} | {row['expected_s']:.2f} | "
                    f"{row['took_s']:.2f} | {row['took_s'] - row['expected_s']:+.2f} s ({100 * (row['took_s'] / row['expected_s'] - 1):+.1f}%) |")
    step = stairs[0]
    text += ["", f"The remaining difference: where a person leaves the stair for the floor below they take one step of "
             f"{step['foot_step_m']:.2f} m ({-step['foot_step_s']:.2f} s sooner than walking it)."]
    return "\n".join(text) + "\n", {"flat": flats, "stairs": stairs}


def individual(room, seed, log=print):
    """One person alone in a room: their path length, time and speed must agree with each other."""
    world = World()
    audit = {row["space_id"]: row for row in read("route-audit", world.building.folder)["spaces"]}
    row = audit[room]
    floor, point = row["floor"], tuple(row["seed_xy_m"])
    from .people import thesis_person
    from .network import Network
    from .scenarios import quickest_way
    person = thesis_person(1, .25)                                    # a man: 1.95 m/s
    stair, exit_id = quickest_way(world, Network(world), row)
    exit_row = world.exits[exit_id]
    straight = dist(point, ((exit_row["endpoints_xy_m"][0][0] + exit_row["endpoints_xy_m"][1][0]) / 2, exit_row["supported_interior_threshold_y_m"]))
    world.start(person, point, floor, stair, exit_id, room=room)
    _run(world, 600.)
    history = person.history
    flat = stairs = 0.
    seconds_flat = seconds_stairs = 0.
    for a, b in zip(history, history[1:]):
        d, dt = dist(a[1:3], b[1:3]), b[0] - a[0]
        if abs(a[3] - b[3]) > 1e-4 or "-" in a[4].split()[-1]:
            stairs, seconds_stairs = stairs + d, seconds_stairs + dt
        else:
            flat, seconds_flat = flat + d, seconds_flat + dt
    total = travel_distance(history)
    text = [f"# Individual check: one man from {room} (floor {floor}) to Exit {exit_id}", "",
            f"- Stair: {stair}. Arrived at {person.arrived_at:.1f} s." if person.arrived_at else "- Did not arrive.",
            f"- Path length {total:.1f} m (flat {flat:.1f} m in {seconds_flat:.1f} s = {flat / max(seconds_flat, 1e-9):.2f} m/s; on the stair {stairs:.1f} m in {seconds_stairs:.1f} s = {stairs / max(seconds_stairs, 1e-9):.2f} m/s).",
            f"- Free walking speed {person.speed} m/s; thesis stair plan speed about 0.38 m/s on the flights.",
            f"- Straight-line distance from the room to the exit: {straight:.1f} m (the path is longer because of walls and stairs)."]
    return "\n".join(text) + "\n", {"time_s": person.arrived_at, "distance_m": total, "exit": exit_id, "straight_line_m": straight}


def limit(count, seed, log=print):
    world = World()
    building_start(world, count, seed, response="all")
    _run(world, TIME_LIMIT, lambda w: log(f"  {w.time:.0f} s, {len(w.arrived)} out"))
    people = [p.person for p in world.plans.values()]
    last = max((p.arrived_at for p in people if p.arrived_at is not None), default=None)
    text = [f"# Time-limit check: clear building, {count} people, seed {seed}", "",
            f"- Slowest clear-building evacuation: {last:.0f} s ({last / 60:.1f} min)." if last else "- Not everyone got out.",
            f"- The limit is {TIME_LIMIT:.0f} s ({TIME_LIMIT / 60:.0f} min): "
            + ("well above it." if last and last < TIME_LIMIT / 2 else "close to it. Revisit the limit (plan.md Q16).")]
    return "\n".join(text) + "\n", {"last_s": last}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("response", "limit"):
        p = sub.add_parser(name)
        p.add_argument("--count", type=int, default=750)
        p.add_argument("--seed", type=int, default=42)
    sub.add_parser("speeds")
    p = sub.add_parser("individual")
    p.add_argument("--room", default="F5-S03")
    p.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    text, data = {"response": lambda: response(args.count, args.seed), "limit": lambda: limit(args.count, args.seed),
                  "individual": lambda: individual(args.room, args.seed),
                  "speeds": speeds}[args.command]()
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / f"{args.command}.md").write_text(text, encoding="utf-8")
    (REPORTS / f"{args.command}.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
