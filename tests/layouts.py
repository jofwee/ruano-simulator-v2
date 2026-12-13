"""Small synthetic layouts for tests. None of these are the real building."""
from random import Random
from shapely import box, union_all


def room_with_door(room_w=7.2, room_h=9.3, door_w=.875, wall=.4, corridor_len=8., corridor_w=3.):
    """A room whose south wall has one door into a corridor. The door is centred on the room.

    Returns (walkable area, room bounds, door centre, goal point at the far end of the corridor).
    Coordinates: the room spans x in [0, room_w], y in [0, room_h]; the wall sits below y = 0.
    """
    room = box(0, 0, room_w, room_h)
    cx = room_w / 2
    door = box(cx - door_w / 2, -wall, cx + door_w / 2, 0)
    corridor = box(cx - corridor_w / 2, -wall - corridor_len, cx + corridor_w / 2, -wall)
    area = union_all([room, door, corridor])
    return area, (0, 0, room_w, room_h), (cx, -wall / 2), (cx, -wall - corridor_len + 1.)


def spread_people(count, bounds, seed, margin=.3, spacing=.49):
    """Random start points inside `bounds`, at least `spacing` apart. Same seed, same points."""
    rng = Random(seed)
    x0, y0, x1, y1 = bounds
    points = []
    for _ in range(count * 4000):
        point = (rng.uniform(x0 + margin, x1 - margin), rng.uniform(y0 + margin, y1 - margin))
        if all(((point[0]-q[0])**2 + (point[1]-q[1])**2) ** .5 >= spacing for q in points):
            points.append(point)
            if len(points) == count:
                return points
    raise ValueError("Not enough room for that many people")
