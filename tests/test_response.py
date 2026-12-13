import unittest
from math import dist

from ruano.response import ResponseModel
from ruano.scenarios import building_start
from ruano.world import World


class ResponseModelTests(unittest.TestCase):
    def test_a_fifth_of_people_start_at_the_alarm_and_it_repeats_for_the_same_seed(self):
        a = ResponseModel("21/79", range(1, 1001), 42)
        b = ResponseModel("21/79", range(1, 1001), 42)
        c = ResponseModel("21/79", range(1, 1001), 43)
        first = {i for i, r in a.records.items() if r.first}
        self.assertEqual(len(first), 210)
        self.assertEqual(first, {i for i, r in b.records.items() if r.first})
        self.assertNotEqual(first, {i for i, r in c.records.items() if r.first})

    def test_everyone_starts_at_the_alarm_in_the_clear_building_mode(self):
        model = ResponseModel("all", range(1, 51), 1)
        self.assertTrue(all(model.starts_now(i) for i in range(1, 51)))


class ResponseInTheBuildingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = World()
        building_start(cls.world, 300, 42, response="21/79")
        cls.starts = {p.person.id: p.place.position(p.person) for p in cls.world.plans.values()}
        for _ in range(round(40 / cls.world.dt)):
            cls.world.step()

    def test_people_stand_still_until_someone_reaches_them(self):
        model = self.world.response
        for plan in self.world.plans.values():
            record = model.records[plan.person.id]
            if record.triggered_at is None:               # nobody reached them in 40 s
                self.assertLess(dist(plan.place.position(plan.person), self.starts[plan.person.id]), .3)

    def test_the_first_fifth_move_at_once_and_the_rest_start_when_met(self):
        model = self.world.response
        first = [r for r in model.records.values() if r.first]
        triggered = [r for r in model.records.values() if not r.first and r.triggered_at is not None]
        self.assertEqual(len(first), 63)
        self.assertGreater(len(triggered), 20)                      # the rule does wake people
        self.assertTrue(any(not model.records[r.triggered_by].first for r in triggered))   # the wake-up spreads in a chain
        for record in triggered:
            self.assertIsNotNone(model.records[record.triggered_by].triggered_at)   # whoever wakes you was already moving
            self.assertLess(model.records[record.triggered_by].triggered_at, record.triggered_at)
            self.assertIn(record.how, ("same room", "passed within 10 m"))
            self.assertGreater(record.triggered_at, 0.)

    def test_few_people_are_left_unreached_once_the_wake_up_has_spread(self):
        never = self.world.response.never_responded()
        self.assertLess(len(never), .10 * len(self.world.plans))

    def test_people_are_not_recorded_as_walking_before_they_are_triggered(self):
        model = self.world.response
        for plan in self.world.plans.values():
            record = model.records[plan.person.id]
            if record.triggered_at:
                before = [h for h in plan.person.history if h[0] < record.triggered_at - .6]
                for sample in before:
                    self.assertLess(dist(sample[1:3], self.starts[plan.person.id]), .3)


if __name__ == "__main__":
    unittest.main()
