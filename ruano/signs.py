"""Where every sign points, saved so a replay can draw arrows (plan.md M4, manuscript p. 49).

A sign stands at each decision point (network.py). It shows the first thing to walk to on the route a person
reading it would be given: a stair, or an exit, or nothing when every way out is closed. Only changes are kept.
Reading the signs never changes how anyone walks.
"""
from math import dist, hypot

from shapely import Point

ARROW_LOOK = 1.            # m along the walking path: the arrow points there, so it does not point through walls


OFF_FLOOR = .3             # m: a room whose middle is farther than this from walkable floor gets no sign


def _points(world):
    network = world.network
    return [(floor, name) for floor in sorted(network.by_floor) for name in network.by_floor[floor]
            if world.floors[floor].area.distance(Point(network.nodes[name][1])) <= OFF_FLOOR]


def _along(world, floor, node, target):
    """The unit direction to start walking from sign `node` toward `target` ("exit 3" or a stair piece name)."""
    network = world.network
    goal = target if target.startswith("exit ") else f"gate {target}"
    key = (node, goal, network._closure_key.get(floor))
    if key not in world.sign_arrows:
        start = network.nodes[node][1]
        piece = next((p for p in world.pieces if p.name == target), None)
        dx = dy = 0.
        if node != goal:
            _, path = world.floors[floor].router._plan(start, network.nodes[goal][1])
            here, left = start, ARROW_LOOK
            for point in path:
                step = dist(here, point)
                if step >= left:
                    here = (here[0] + (point[0] - here[0]) * left / step, here[1] + (point[1] - here[1]) * left / step)
                    break
                here, left = point, left - step
            dx, dy = here[0] - start[0], here[1] - start[1]
        if hypot(dx, dy) < .05:                          # standing at the target: point into the stair, or out of the door
            dx, dy = piece.upper.inward if piece else (0., 1.)
        length = hypot(dx, dy)
        world.sign_arrows[key] = [round(dx / length, 3), round(dy / length, 3)]
    return world.sign_arrows[key]


def update(world, chooser):
    """Read every sign at this guidance update and keep the ones that now say something else."""
    changed = {}
    for index, (floor, node) in enumerate(_points(world)):
        advice = world.network.advice(floor, node, chooser)
        value = None
        if advice is not None:
            target = advice.stairs[0].name if advice.stairs else f"exit {advice.exit}"
            value = {"to": target, "along": _along(world, floor, node, target)}
        if index not in world.sign_state or world.sign_state[index] != value:
            world.sign_state[index] = changed[str(index)] = value
    if changed:
        world.sign_log.append({"time_s": round(world.time, 2), "set": changed})


def export(world):
    """What goes into a result file; None for a run without guidance."""
    if not getattr(world, "sign_log", None):
        return None
    points = [{"name": name, "kind": name.split()[0], "floor": floor, "xy_m": [round(c, 3) for c in world.network.nodes[name][1]]}
              for floor, name in _points(world)]
    return {"advisor": world.group.advisor, "dynamic": world.group.dynamic, "points": points, "changes": world.sign_log}
