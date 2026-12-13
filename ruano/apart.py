"""Keep bodies apart where a floor meets a stair.

A floor and a stair are separate simulations that cannot see each other, so near a stair's entrances this
looks across for them. Someone with a body of the other simulation in their way slows by the same rule the
movement model uses for a neighbour ahead: no faster than the free gap divided by the time gap. When that
has brought them almost to a stop, the person on the floor, who has more room, steps back. Nobody is held
for more than PATIENCE seconds: two people who cannot give way would otherwise stand for ever, and a brief
brush is better than that.
"""
from math import dist

from shapely import Point

REACH_AHEAD = 1.2      # m between two bodies from which the one walking closer starts to slow
SIDE = .08             # m of clearance wanted when walking past
SAME_LEVEL = .1        # m
LOOK = 1.6             # m beyond half the entrance width: where bodies of the two simulations can meet
STOPPED = .15          # m/s allowed: at or below this they count as waiting
RETREAT_AFTER = .5     # s a floor person waits before stepping back
RETREAT = .4           # m they step back
RETREAT_FOR = .8       # s


def _bodies(region, point, reach):
    for agent_id in region.sim.agents_in_range(point, reach):
        person_id = region.owner.get(agent_id)
        if person_id is not None:
            agent = region.sim.agent(agent_id)
            yield person_id, tuple(agent.position), tuple(agent.target), agent.model.radius


def _gap_ahead(here, target, radius, other, other_radius):
    """The free distance to a body that lies in the way toward `target`, or None if it is not in the way."""
    length = dist(here, target)
    if length < 1e-6:
        return None
    ux, uy = (target[0] - here[0]) / length, (target[1] - here[1]) / length
    ahead = (other[0] - here[0]) * ux + (other[1] - here[1]) * uy
    aside = abs((other[0] - here[0]) * uy - (other[1] - here[1]) * ux)
    if ahead <= 0. or aside >= radius + other_radius + SIDE:
        return None
    return dist(here, other) - radius - other_radius


def _note(region, person_id, gap, step_from, time_gap):
    allowed = max(0., gap) / time_gap
    if person_id not in region.in_way or allowed < region.in_way[person_id][0]:
        region.in_way[person_id] = (allowed, step_from)


def look(world, time_gap):
    """Tell every region how fast each person may walk this step with the other simulation's bodies in view."""
    regions = (*world.floors.values(), *(p.region for p in world.pieces))
    for region in regions:
        region.in_way = {}
    for piece in world.pieces:
        stair = piece.region
        if not stair.slots:
            continue
        for mouth, floor in ((piece.upper, world.floors[piece.upper_floor]), (piece.lower, world.floors[piece.lower_floor])):
            centre, reach = mouth.point(.5), mouth.width / 2 + LOOK
            outside = [row for row in _bodies(stair, centre, reach) if abs(piece.z_at(row[1]) - mouth.floor_z) < SAME_LEVEL]
            if not outside:
                continue
            for ground in _bodies(floor, centre, reach):
                for climber in outside:
                    if ground[0] == climber[0] or dist(ground[1], climber[1]) - ground[3] - climber[3] >= REACH_AHEAD:
                        continue
                    gap = _gap_ahead(climber[1], climber[2], climber[3], ground[1], ground[3])
                    if gap is not None:
                        _note(stair, climber[0], gap, None, time_gap)                    # the stair person only slows
                    gap = _gap_ahead(ground[1], ground[2], ground[3], climber[1], climber[3])
                    if gap is not None:
                        _note(floor, ground[0], gap, climber[1], time_gap)               # the floor person may also step back


def step_back(region, point, other):
    """A clear spot a short step directly away from `other`, or None."""
    length = dist(point, other) or 1.
    spot = (point[0] + (point[0] - other[0]) / length * RETREAT, point[1] + (point[1] - other[1]) / length * RETREAT)
    return spot if any(part.covers(Point(spot)) for part, _, _ in region.router.parts) else None


def taken(region, person_id, spot, radius):
    """Is a body of another person in `region` where a body of `radius` at `spot` would be?"""
    return any(other != person_id and dist(spot, position) < radius + r
               for other, position, _, r in _bodies(region, spot, radius + .3))
