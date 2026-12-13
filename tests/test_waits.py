"""Every long wait gets a recorded cause (plan.md milestone 2)."""
import unittest
from unittest import mock

from shapely import box

from ruano import results, waits
from ruano.crowd import Region
from ruano.people import thesis_person
from ruano.scenarios import stair_test
from ruano.world import Plan, World


class CauseTests(unittest.TestCase):
    def test_someone_held_up_behind_a_standing_person_is_waiting_for_people_ahead(self):
        region = Region(box(0, 0, 6, .7), "floor 1")
        front, back = thesis_person(1, .1), thesis_person(2, .2)
        region.add(front, (3., .35), (3., .35))
        region.add(back, (1., .35), (5.5, .35))
        for _ in range(150):
            region.step()
        plan = Plan(back, 1, [], 1, place=region)
        self.assertEqual(waits.cause(plan, region.time, doors=()), waits.PEOPLE_AHEAD)
        self.assertEqual(waits.cause(plan, region.time, doors=(((3.2, 0.), (3.2, .7)),)), waits.AT_DOORWAY)
        plan.backed_off = True
        self.assertEqual(waits.cause(plan, region.time, doors=()), waits.BEHIND_GATE)


class GivingWayTests(unittest.TestCase):
    def test_giving_way_is_the_cause_only_while_they_are_still_holding_back(self):
        region = Region(box(0, 0, 6, .7), "floor 1")
        person = thesis_person(1, .1)
        region.add(person, (1., .35), (5.5, .35))
        region.step()
        plan = Plan(person, 1, [], 1, place=region)
        region.slots[1].waiting_since = region.time
        self.assertEqual(waits.cause(plan, region.time + 1.), waits.GIVING_WAY)
        self.assertNotEqual(waits.cause(plan, region.time + 20.), waits.GIVING_WAY)


class RecordedTests(unittest.TestCase):
    def run_stair(self):
        world = World()
        stair_test(world, 108, 42, only_stair="front-negative-x")
        for _ in range(round(90 / world.dt)):
            world.step()
        return world

    def test_long_waits_in_a_run_have_causes_and_looking_does_not_change_the_walking(self):
        world = self.run_stair()
        report = waits.report(world, [{"person": person, "from_s": start, "seconds": seconds}
                                      for person, rows in world.waits.items() for start, seconds in [(rows[0][0], 5.)]])
        self.assertTrue(report["person_seconds"])
        self.assertTrue(any(name in report["person_seconds"] for name in (waits.BEHIND_GATE, waits.AT_STAIR)), report)
        total = sum(report["person_seconds"].values())
        self.assertLess(report["person_seconds"].get(waits.UNEXPLAINED, 0), .1 * total, report)
        self.assertTrue(all(row["cause"] for row in report["stalls"]))
        with mock.patch.object(waits, "look", lambda world: None):
            unwatched = self.run_stair()
        self.assertEqual([p.person.history for p in world.plans.values()], [p.person.history for p in unwatched.plans.values()])


if __name__ == "__main__":
    unittest.main()
