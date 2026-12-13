"""Turn a goal into the next point a walker should steer for.

JuPedSim moves the walkers. This only chooses where they aim. It keeps each person a body
width away from the walls and applies the rules learned from the old project:

- A waypoint counts as reached within a body radius, so two people side by side in a door
  do not both wait to stand on the same point.
- Waypoints less than 0.25 m apart are noise from the traced floor edge and are dropped.
- A walker pushed off the planned line gets a new route (at most once a second), because the
  crowd shoves people sideways and a straight line to the goal may now run through a wall.
"""
from math import dist

import jupedsim as jps
import numpy as np
from shapely import Point, get_parts, lib, prepare
from shapely.ops import nearest_points

BODY_CLEARANCE = .24     # route this far from the walls (the widest body radius is 0.225 m)
MIN_HOP = .25            # waypoints closer together than this are dropped
REACH_MARGIN = .06       # a waypoint is reached within radius + this
REPLAN_EVERY = 1.0       # seconds, at most, between new routes for one walker
GOAL_MOVED = .5         # a goal that moved this far needs a new route
NEAR_ROUTE = .3          # a walker this close to the next waypoint is on route
KEEP_NAN = np.intc(0)


def segment(a, b):
    """The straight line from a to b. The same geometry as shapely.LineString([a, b]), built about three times
    faster: this runs twice for every walker on every tick and was most of a crowd run's time (profiled 10 Dec 2026)."""
    return lib.linestrings(np.array((a[:2], b[:2]), dtype=float), KEEP_NAN)


class Router:
    def __init__(self, area, _open=False):
        self.area = area
        self.open_router = None        # the same floor without the closed ground, once something has closed
        self.closed = None
        clearance = area.buffer(-BODY_CLEARANCE, quad_segs=12)
        self.parts = []
        for part in get_parts(clearance):
            if part.area > .1:
                prepare(part)
                self.parts.append((part, jps.RoutingEngine(part), part.buffer(-.001)))
        self.paths = {}
        self.planned_at = {}
        self.goals = {}

    def close(self, closed):
        """Route around `closed` (a polygon, or None for nothing closed). People already inside it, or going
        to a place inside it, still get a route, the one that ignores the closure."""
        if (closed is None and self.closed is None) or (closed is not None and self.closed is not None and closed.equals(self.closed)):
            return False
        self.closed = closed
        self.open_router = None if closed is None else Router(self.area.difference(closed), _open=True)
        self.paths.clear()
        self.planned_at.clear()
        return True

    def blocked(self, point, goal):
        """True when closed ground lies between `point` and `goal`: there is no way round it, or one of them is inside it."""
        if self.open_router is None:
            return False
        here, there = Point(point), Point(goal)
        joined = any(part.covers(here) and part.covers(there) for part, _, _ in self.parts)
        return joined and not any(part.covers(here) and part.covers(there) for part, _, _ in self.open_router.parts)

    def _plan(self, point, goal):
        if self.open_router is not None:
            here, there = Point(point), Point(goal)
            for part, _, _ in self.open_router.parts:
                if part.covers(here) and part.covers(there):
                    return self.open_router._plan(point, goal)
        return self._plan_base(point, goal)

    def _plan_base(self, point, goal):
        here, there = Point(point), Point(goal)
        region, engine, inner = min(self.parts, key=lambda p: p[0].distance(here) + p[0].distance(there))
        start = point if engine.is_routable(point) else tuple(nearest_points(inner, here)[0].coords[0])
        finish = goal if engine.is_routable(goal) else tuple(nearest_points(inner, there)[0].coords[0])
        path = list(engine.compute_waypoints(start, finish))[1:]
        kept = []
        for waypoint in path[:-1]:
            if dist(waypoint, kept[-1] if kept else start) >= MIN_HOP:
                kept.append(waypoint)
        path = kept + path[-1:]
        if not region.covers(here):
            path.insert(0, start)
        return region, path + [goal]

    def target(self, walker_id, point, goal, radius, now=0.):
        """The point this walker should steer for now."""
        moved_goal = walker_id in self.goals and dist(goal, self.goals[walker_id]) > GOAL_MOVED
        if walker_id not in self.paths or (moved_goal and now - self.planned_at[walker_id] >= REPLAN_EVERY):
            self.paths[walker_id] = self._plan(point, goal)
            self.planned_at[walker_id] = now
            self.goals[walker_id] = goal
        region, path = self.paths[walker_id]
        reached = max(.07, radius + REACH_MARGIN)
        while len(path) > 1 and (dist(point, path[0]) < reached or region.covers(segment(point, path[1]))):
            path.pop(0)
        off_route = dist(point, path[0]) > NEAR_ROUTE and not region.covers(segment(point, path[0]))
        if off_route and now - self.planned_at[walker_id] >= REPLAN_EVERY:
            self.paths[walker_id] = self._plan(point, goal)
            self.planned_at[walker_id] = now
            region, path = self.paths[walker_id]
        return tuple(path[0])

    def forget(self, walker_id):
        self.paths.pop(walker_id, None)
        self.planned_at.pop(walker_id, None)
        self.goals.pop(walker_id, None)
