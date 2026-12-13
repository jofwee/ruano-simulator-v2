"""Write a run to a file the replay viewer can open, with the numbers that show how healthy it was."""
import hashlib
import json
import platform
from importlib.metadata import version
from math import dist
from pathlib import Path

from . import crowd, measures, signs, waits
from .metrics import stall_episodes, summary

RESULTS = Path(__file__).resolve().parent.parent / "runs" / "results"


def fingerprint(folder, pattern):
    """A short name for the content of some files. Windows line endings do not change it."""
    digest = hashlib.sha256()
    for path in sorted(folder.glob(pattern)):
        digest.update(path.name.encode() + b"\0" + path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:12]


# Read once, when the program starts, so editing a file during a long run does not mislabel it.
CODE_VERSION = fingerprint(Path(__file__).resolve().parent, "*.py")


def made_by(world):
    """Which code, building data and main settings made a result."""
    return {"code_version": CODE_VERSION, "building_data_version": fingerprint(world.building.folder, "*.json"),
            "settings": {"time_step_s": world.dt, "time_gap_s": crowd.TIME_GAP, "crowd_slowdown": crowd.DENSITY_SLOWDOWN,
                         "crowd_slowdown_from_per_m2": crowd.DENSITY_FROM, "crowd_slowdown_slope": crowd.DENSITY_SLOPE,
                         "crowd_radius_m": crowd.DENSITY_RADIUS, "speed_up_m_s2": crowd.SPEED_UP, "slow_down_m_s2": crowd.SLOW_DOWN},
            "libraries": {"python": platform.python_version(), "jupedsim": version("jupedsim"), "shapely": version("shapely")}}


def floor_of(place, world):
    """The floor number the viewer should show someone in this place."""
    if place.startswith("floor "):
        return int(place.split()[1])
    if place == "exit":
        return 1
    return int(place.rsplit(" ", 1)[1].split("-")[0])        # a stair "name 3-2" is shown on its upper floor


def travel_distance(history):
    return sum(dist(a[1:3], b[1:3]) for a, b in zip(history, history[1:]))


def person_record(plan, world, traces=True):
    person, samples = plan.person, []
    previous = None
    for t, x, y, z, place in (person.history if traces else ()):
        waiting = previous is not None and dist((x, y), previous) < .03
        samples.append({"time_s": round(t, 2), "xyz_m": [round(x, 3), round(y, 3), round(z, 3)],
                        "floor": floor_of(place, world), "waiting": waiting})
        previous = (x, y)
    return {"id": person.id, "starting_floor": plan.start_floor, "group": f"Floor {plan.start_floor}",
            "exit": plan.exit_id, "staircase": plan.stairs[0].stair_id if plan.stairs else None,
            "arrival_time_s": person.arrived_at, "flat_speed_m_s": person.speed, "body_width_m": person.width,
            "positions": samples,
            "outcome": {"room": plan.room, "started_at_s": person.started_at, "final_exit": plan.exit_id,
                        "final_route": [piece.name for piece in plan.stairs], "reroutes": plan.reroutes,
                        "stranded_since_s": plan.stranded_since, "travel_distance_m": round(travel_distance(person.moving_history()), 1),
                        "last_place": person.history[-1][4], "last_xy_m": [round(person.history[-1][1], 2), round(person.history[-1][2], 2)]}}


def events_for(plan, world):
    out, place = [], None
    for t, x, y, z, name in plan.person.history:
        if place is None:
            out.append({"event": "start", "walker": plan.person.id, "floor": plan.start_floor, "time_s": round(t, 2)})
        elif name != place:
            if name.endswith(("3-2", "2-1")):
                out.append({"event": "stair_entry", "walker": plan.person.id, "floor": floor_of(name, world), "time_s": round(t, 2),
                            "staircase": plan.stairs[0].stair_id, "xyz_m": [round(x, 3), round(y, 3), round(z, 3)]})
            elif name.startswith("floor ") and place[-3:] in ("3-2", "2-1"):
                out.append({"event": "floor_transition", "walker": plan.person.id, "floor": floor_of(name, world),
                            "time_s": round(t, 2), "staircase": plan.stairs[0].stair_id})
            elif name == "exit":
                out.append({"event": "exit_crossing", "walker": plan.person.id, "floor": 1, "time_s": round(t, 2),
                            "exit": plan.exit_id})
        place = name
    return out


def write(world, name, title, seed, count, only_stair=None, folder=RESULTS, traces=True, extra=None):
    plans = list(world.plans.values())
    people = [plan.person for plan in plans]
    regions = (*world.floors.values(), *(p.region for p in world.pieces))
    squeezed = set().union(*(r.squeezed for r in regions))
    episodes = sorted(((*e, person.id) for person in people for e in stall_episodes(person)), reverse=True)[:15]
    done = len(world.arrived) == len(plans)
    why = waits.report(world, [{"person": e[5], "seconds": round(e[0], 1), "from_s": round(e[1], 1),
                                "x": round(e[2], 2), "y": round(e[3], 2), "where": e[4]} for e in episodes])
    result = {
        "id": name, "title": title, "status": "completed" if done else "incomplete",
        "starting_floor": None, "exit": None, "duration_s": world.time,
        "arrival_time_s": world.time if done else None, "stop": "supported_interior_threshold",
        "source_sha256": world.building.source_sha256,
        "made_by": made_by(world),
        "events": [e for plan in plans for e in events_for(plan, world)] if traces else [],
        "closures": getattr(world, "closure_log", []),
        "signs": signs.export(world),
        "walkers": [person_record(plan, world, traces) for plan in plans],
        "diagnostics": {
            "movement_engine": "JuPedSim 1.4.2, ruano v2", "seed": seed, "people": count, "only_stair": only_stair,
            **summary(people, squeezed),
            "measures": measures.all_measures(world),
            "closed_floor_ledges": world.closed_ledges,
            **(extra or {}),
            "wait_causes_person_s": why["person_seconds"],
            "longest_stalls": why["stalls"],
        },
    }
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"v2-{name}.json"
    path.write_text(json.dumps(result, separators=(",", ":")), encoding="utf-8")
    return path
