"""Queue release where two streams meet on a stair (plan.md M2): people coming down from floor 3 and people
starting on floor 2 both use the stair from floor 2 down, which is blocked and then opened."""
import unittest
from math import dist

from shapely import Point

from ruano.people import Person
from ruano.world import World

BLOCK_DEPTH = 1.3          # m down the stair from its entrance


def merge_run(stair):
    world = World()
    upper, lower = world.by_stair[stair][3], world.by_stair[stair][2]
    exit_id = min(world.exits, key=lambda n: dist([sum(c) / 2 for c in zip(*world.exits[n]["endpoints_xy_m"])], lower.lower.point(.5)))
    blockers = [Person(900 + i, .22, 1.5) for i in range(int(lower.upper.width / .45))]      # a row of people across the stair
    for i, person in enumerate(blockers):
        spot = lower.region.clear_spot(lower.upper.point((i + .5) / len(blockers), BLOCK_DEPTH), person.radius)
        lower.region.add(person, spot, spot)
        lower.region.slots[person.id].dormant = True

    streams, number = {3: [], 2: []}, 0
    for floor, piece in ((3, upper), (2, lower)):
        for point in (piece.upper.point(f, -depth) for depth in (1.0, 1.6, 2.2, 2.8) for f in (.2, .5, .8)):
            if len(streams[floor]) < 10 and world.floors[floor].area.buffer(-.25).covers(Point(point)):
                number += 1
                person = Person(number, .2, 1.8)
                world.start(person, point, floor, stair, exit_id)
                streams[floor].append(person)

    through_stage = {3: 4, 2: 2}                                   # the plan stage once someone is off the blocked stair
    worst = 0.

    def run(seconds, watch=lambda: None):
        nonlocal worst
        for step in range(round(seconds / world.dt)):
            world.step()
            watch()
            if step % 5 == 0:
                for region in (*world.floors.values(), *(p.region for p in world.pieces)):
                    bodies = [region.sim.agent(slot.agent) for slot in region.slots.values()]
                    for i, a in enumerate(bodies):
                        for b in bodies[i + 1:]:
                            worst = max(worst, a.model.radius + b.model.radius - dist(tuple(a.position), tuple(b.position)))

    run(60.)
    def past(person):
        plan = world.plans[person.id]
        return plan.stage >= through_stage[plan.start_floor] or (
            plan.place is lower.region and dist(lower.region.position(person), lower.upper.point(.5)) > BLOCK_DEPTH + .3)

    got_past = [p.id for p in (*streams[3], *streams[2]) if past(p)]
    waiting_on_floor_2 = sum(1 for p in streams[3] if world.plans[p.id].stage == 2)
    before = {p.id: (world.plans[p.id].place, world.plans[p.id].place.position(p)) for p in (*streams[3], *streams[2])}
    for person in blockers:
        lower.region.remove(person)
    opened, moved, through = world.time, {}, {}

    def watch():
        for floor, people in streams.items():
            for p in people:
                plan = world.plans[p.id]
                place, point = before[p.id]
                if p.id not in moved and (plan.place is not place or dist(plan.place.position(p), point) > .1):
                    moved[p.id] = world.time - opened
                if p.id not in through and plan.stage >= through_stage[floor]:
                    through[p.id] = world.time - opened

    run(60., watch)
    return {"streams": streams, "got_past": got_past, "waiting_on_floor_2": waiting_on_floor_2,
            "first_move_s": moved, "through_s": through, "worst_overlap_m": worst}


class StairMergeQueueTests(unittest.TestCase):
    def test_both_streams_wait_then_drain_when_the_stair_opens(self):
        for stair in ("middle-negative-x", "rear-middle"):          # a wide stair and the narrowest one
            with self.subTest(stair=stair):
                found = merge_run(stair)
                self.assertEqual(found["got_past"], [], "nobody may get past the blocked stair")
                self.assertGreater(found["waiting_on_floor_2"], 4, "the stream from floor 3 must have reached the merge")
                for floor, people in found["streams"].items():
                    self.assertGreaterEqual(len(people), 8)
                    self.assertLess(min(found["first_move_s"][p.id] for p in people), 1., f"floor {floor} stream did not start")
                    self.assertTrue(all(p.id in found["through_s"] for p in people), f"floor {floor} stream did not drain")
                # two bodies in the same crowd can dip a few cm into each other for an instant: looking every step, 3.4 to
                # 5.6 cm was seen here under the old and the new rules alike. 8 cm is a fifth of a body width.
                self.assertLess(found["worst_overlap_m"], .08)


if __name__ == "__main__":
    unittest.main()
