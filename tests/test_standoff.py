"""Two people who meet at a wall corner, each aiming past the other, must not wait for each other for ever.
Found 5 Dec 2026 by the half time step check: 750 people, seeds 42 and 71, floor 2 near (7.9, 7.6)."""
import unittest

from ruano.people import Person
from ruano.world import World


def corner_run(dt):
    world = World(dt=dt)
    floor = world.floors[2]
    north = Person(291, .225, 1.95)                  # walking south, round the corner
    south = Person(360, .2, 1.79)                    # walking north-west, round the same corner
    floor.add(north, (7.743, 8.067), (4.92, -4.55))
    floor.add(south, (8.067, 7.536), (5.61, 8.12))
    floor.run(40.)
    return north.arrived_at, south.arrived_at


class CornerStandOffTests(unittest.TestCase):
    def test_both_get_past_each_other_at_either_time_step(self):
        for dt in (.02, .04):
            with self.subTest(dt=dt):
                arrived = corner_run(dt)
                self.assertTrue(all(arrived), arrived)


if __name__ == "__main__":
    unittest.main()
