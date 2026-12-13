"""Ways to place people in the building at the start of a run."""
from math import dist
from random import Random

from shapely import box

from .building import read
from .people import thesis_person

# The stair test. Each stair gets one room on the 3rd floor and one on the 2nd, and its own exit.
# People are spread evenly over these 14 combinations so every stair, merge and exit is used.
STAIR_TEST = {
    "rear-middle": ("F3-S06", "F2-S02", 3),
    "rear-negative-x": ("F3-S02", "F2-S07", 2),
    "rear-positive-x": ("F3-S09", "F2-S07", 4),
    "middle-negative-x": ("F3-S24", "F2-S36", 2),
    "middle-positive-x": ("F3-S27", "F2-S28", 4),
    "front-negative-x": ("F3-S21", "F2-S34", 1),
    "front-positive-x": ("F3-S30", "F2-S30", 5),
}
MIN_SPACING = .49          # people start at least this far apart
WALL_MARGIN = .31          # and this far from any wall
# The kinds of start (plan.md milestone 5). Each multiplies a room's share of the people; the factors are made up
# (placeholders.md). "held-out" is for checking only: never tune the movement or the AI on it.
START_PATTERNS = {
    "normal": lambda floor, x: 1.,                          # in proportion to usable floor area
    "concentrated": lambda floor, x: 2. if floor >= 4 else 1.,     # the top two floors packed
    "held-out": lambda floor, x: 2. if x > 0 else 1.,       # the wing on the positive-x side packed
}


def stair_test(world, count, seed, only_stair=None):
    """Start `count` people in rooms on floors 3 and 2, heading down the stair assigned to the room."""
    rooms = {row["space_id"]: row["bounds_xy_m"] for row in read("route-audit", world.building.folder)["spaces"]}
    assignments = [(stair, floor, room, exit_id) for stair, (up, mid, exit_id) in STAIR_TEST.items()
                   for floor, room in ((3, up), (2, mid)) if only_stair in (None, stair)]
    rng = Random(seed)
    taken = {3: [], 2: []}
    for i in range(count):
        stair, floor, room, exit_id = assignments[i % len(assignments)]
        bounds = rooms[room]
        usable = box(*bounds[0], *bounds[1]).intersection(world.floors[floor].area).buffer(-WALL_MARGIN)
        for _ in range(12000):
            point = tuple(rng.uniform(lo, hi) for lo, hi in zip(*bounds))
            if usable.covers(__import__("shapely").Point(point)) and all(dist(point, q) >= MIN_SPACING for q in taken[floor]):
                break
        else:
            raise ValueError(f"No room left to start people in {room}")
        taken[floor].append(point)
        world.start(thesis_person(i + 1, rng.random()), point, floor, stair, exit_id)


def _allocate(total, weights):
    """Split `total` people over rooms in proportion to `weights` (largest remainder, so the sum is exact)."""
    scale = total / sum(weights)
    shares = [w * scale for w in weights]
    counts = [int(share) for share in shares]
    order = sorted(range(len(shares)), key=lambda i: shares[i] - counts[i], reverse=True)
    for i in order[:total - sum(counts)]:
        counts[i] += 1
    return counts


def quickest_way(world, network, room):
    """(stair id or None, exit number) for people starting in `room` (a route-audit row): the stair that is
    quickest to walk to on their floor, then the exit quickest to walk to from where that stair lets out.
    Walking time is around the walls: the nearest in a straight line can be the long way round."""
    here = f"room {room['space_id']}"
    stair = None
    if room["floor"] > 1:
        pieces = [piece for piece in world.pieces if piece.upper_floor == room["floor"]]
        stair = min(pieces, key=lambda piece: (network.floor_seconds(room["floor"], here, f"gate {piece.name}"), piece.name)).stair_id
    origin = f"arrival {world.by_stair[stair][2].name}" if stair else here
    exit_id = min(room["exit_ids"], key=lambda number: (network.floor_seconds(1, origin, f"exit {number}"), number))
    return stair, exit_id


def building_start(world, count, seed, response="all", routes=None, pattern="normal"):
    """People start in every eligible room, in proportion to its area, and head for the nearest way out.

    This is the movement-qualification setup, not the thesis routing. Each person takes the stair
    that is quickest to walk to from their room on their floor, then the exit quickest to walk to
    from where that stair lets out (see `quickest_way`).
    """
    from shapely import Point
    if pattern not in START_PATTERNS:
        raise ValueError(f"Unknown start pattern {pattern!r}; choose one of {', '.join(START_PATTERNS)}")
    folder = world.building.folder
    audit = {row["space_id"]: row for row in read("route-audit", folder)["spaces"]}
    eligible = [row for row in read("starting-spaces", folder)["spaces"] if row["status"] == "eligible_development_start"]
    rooms = []
    for row in eligible:
        space = audit[row["space_id"]]
        if row["floor"] in world.floors and world.floors[row["floor"]].area.covers(Point(space["seed_xy_m"])):
            rooms.append(space)
    counts = _allocate(count, [room["sampled_area_m2"] * START_PATTERNS[pattern](room["floor"], room["seed_xy_m"][0]) for room in rooms])
    from .network import Network
    from .response import ResponseModel
    network = Network(world)
    world.set_response(ResponseModel(response, range(1, count + 1), seed))
    rng = Random(seed)
    taken = {floor: [] for floor in world.floors}
    next_id = 1
    for room, n in zip(rooms, counts):
        floor, bounds = room["floor"], room["bounds_xy_m"]
        usable = box(*bounds[0], *bounds[1]).intersection(world.floors[floor].area).buffer(-WALL_MARGIN)
        if routes is not None:                       # the official assignment (plan.md Q8): the room names its stair and exit
            official = routes[room["space_id"]]
            stair, exit_id = official["stair"], official["exit"]
        else:
            stair, exit_id = quickest_way(world, network, room)
        for _ in range(n):
            for _ in range(12000):
                point = tuple(rng.uniform(lo, hi) for lo, hi in zip(*bounds))
                if usable.covers(Point(point)) and all(dist(point, q) >= MIN_SPACING for q in taken[floor]):
                    break
            else:
                raise ValueError(f"No room left to start {n} people in {room['space_id']}")
            taken[floor].append(point)
            world.start(thesis_person(next_id, rng.random()), point, floor, stair, exit_id, room=room["space_id"])
            next_id += 1
