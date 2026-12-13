"""The three kinds of start plan.md milestone 5 asks for: normal, a few floors packed, and a held-out one."""
import unittest

from ruano.building import Building
from ruano.scenarios import building_start
from ruano.world import World


class StartPatternTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.building = Building()

    def placed(self, pattern, seed=42, count=2919):
        world = World(self.building)
        building_start(world, count, seed, pattern=pattern)
        return [(plan.start_floor, plan.room, plan.person.history[0][1], plan.person.history[0][2]) for plan in world.plans.values()]

    def test_every_pattern_places_everyone_and_shifts_the_crowd_as_named(self):
        normal, packed, wing = (self.placed(name) for name in ("normal", "concentrated", "held-out"))
        for rows in (normal, packed, wing):
            self.assertEqual(len(rows), 2919)
        upper = lambda rows: sum(1 for row in rows if row[0] >= 4) / len(rows)
        right = lambda rows: sum(1 for row in rows if row[2] > 0) / len(rows)
        self.assertGreater(upper(packed), upper(normal) + .1)
        self.assertGreater(right(wing), right(normal) + .1)

    def test_the_same_seed_gives_the_same_start_and_normal_is_the_default(self):
        self.assertEqual(self.placed("concentrated", count=300), self.placed("concentrated", count=300))
        world = World(self.building)
        building_start(world, 300, 42)
        default = [(p.start_floor, p.room, p.person.history[0][1], p.person.history[0][2]) for p in world.plans.values()]
        self.assertEqual(default, self.placed("normal", count=300))

    def test_an_unknown_pattern_is_refused(self):
        with self.assertRaises(ValueError):
            self.placed("sideways", count=10)


if __name__ == "__main__":
    unittest.main()
