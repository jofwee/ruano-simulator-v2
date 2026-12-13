"""Who starts walking when (plan.md section 4, "People and response").

The alarm sounds the moment the fire starts. 21% of people, chosen at random, start walking at once.
Everyone else keeps standing where they are until they meet one of those: they share a room with a
person who has started, or a person who has started passes within 10 m of them (they hear or see them). They then start
immediately, with no added reaction delay. Anyone who is already moving can wake others, so the wake-up
spreads as a chain (the manuscript's wording only names the first 21%; real people see others move).
People nobody reaches stay where they are and are recorded as non-responders.

Provisional (plan.md Q7): the meaning of "meeting" and who can trigger. Both are one setting each.
"""
from dataclasses import dataclass
from math import dist
from random import Random

from shapely import Point

RESPONDER_SHARE = .21
MEETING_DISTANCE = 10.       # m, provisional (plan.md Q7): a person this close, on the same floor, who is moving is heard or seen
CHECK_EVERY = .5             # s between looks at who has met whom
ONLY_FIRST_CAN_TRIGGER = False   # decided 3 Dec 2026: anyone already moving can wake others (a chain)


@dataclass
class Response:
    person_id: int
    first: bool                      # one of the chosen 21%
    triggered_at: float = None
    triggered_by: int = None
    how: str = None                  # "alarm", "same room" or "passed within 10 m"


class ResponseModel:
    """Decides who responds. `mode` is "all" (everyone starts at the alarm, for clear-building benchmarks)
    or "21/79" (the thesis rule)."""

    def __init__(self, mode, ids, seed, share=RESPONDER_SHARE, meeting_distance=MEETING_DISTANCE):
        if mode not in ("all", "21/79"):
            raise ValueError(f"unknown response mode {mode!r}")
        self.mode, self.meeting_distance = mode, meeting_distance
        ids = sorted(ids)
        chosen = set(Random(f"response-{seed}").sample(ids, round(share * len(ids)))) if mode == "21/79" else set(ids)
        self.records = {i: Response(i, i in chosen) for i in ids}
        for record in self.records.values():
            if record.first:
                record.triggered_at, record.how = 0., "alarm"
        self.next_check = 0.

    def starts_now(self, person_id):
        return self.records[person_id].first

    def update(self, world, time):
        """Look for new meetings. Returns the people who start walking now."""
        if self.mode == "all" or time < self.next_check:
            return []
        self.next_check = time + CHECK_EVERY
        sleepers = [plan for plan in world.plans.values() if self.records[plan.person.id].triggered_at is None]
        if not sleepers:
            return []
        movers = [plan for plan in world.plans.values()
                  if (self.records[plan.person.id].first or not ONLY_FIRST_CAN_TRIGGER)
                  and self.records[plan.person.id].triggered_at is not None and plan.person.arrived_at is None]
        cells, busy_rooms = {}, {}
        for plan in movers:
            point = plan.place.position(plan.person)
            cells.setdefault((plan.place.name, int(point[0] // self.meeting_distance), int(point[1] // self.meeting_distance)), []).append((plan.person.id, point))
            if plan.place.name.startswith("floor "):
                for room, shape in world.rooms_on(plan.place.name):
                    if shape.covers(Point(point)):
                        busy_rooms.setdefault(room, plan.person.id)
        woken = []
        for plan in sleepers:
            here = plan.place.position(plan.person)
            trigger = None
            if plan.room in busy_rooms:
                trigger = (busy_rooms[plan.room], "same room")
            else:
                cx, cy = int(here[0] // self.meeting_distance), int(here[1] // self.meeting_distance)
                near = ((other_id, there) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                        for other_id, there in cells.get((plan.place.name, cx + dx, cy + dy), ()))
                other_id = next((i for i, there in near if dist(here, there) <= self.meeting_distance), None)   # stops at the first one
                if other_id is not None:
                    trigger = (other_id, f"passed within {self.meeting_distance:g} m")
            if trigger:
                record = self.records[plan.person.id]
                record.triggered_at, record.triggered_by, record.how = time, trigger[0], trigger[1]
                woken.append(plan)
        return woken

    def never_responded(self):
        return [i for i, record in self.records.items() if record.triggered_at is None]
