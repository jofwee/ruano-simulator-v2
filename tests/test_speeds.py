"""The speed verification the manuscript names (pp. 60-61): one walker, no fire, same start and exit."""
import unittest

from ruano.building import Building
from ruano.validate import FLAT_SPEEDS, STAIR_SPEEDS, flat_walk, stair_walk


class FlatSpeedTests(unittest.TestCase):
    def test_a_flat_walk_takes_the_distance_divided_by_the_speed(self):
        for speed in FLAT_SPEEDS:
            with self.subTest(speed=speed):
                row = flat_walk(speed)
                self.assertLessEqual(abs(row["took_s"] - row["expected_s"]), row["step_s"] + 1e-9, row)


class StairSpeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.building = Building()

    def test_the_time_is_the_sum_of_the_flat_and_stair_segments(self):
        # Speed changes used to be gradual at the edges of a flight, which made whole walks up to 8% shorter than
        # the sum. Now the ground's speed applies at once there, and only the one step at the stair's foot is left.
        for speed in STAIR_SPEEDS:
            with self.subTest(speed=speed):
                row = stair_walk(speed, building=self.building)
                self.assertAlmostEqual(row["flight_speed_ratio"], 1., delta=.01, msg=row)
                self.assertLessEqual(abs(row["took_s"] - row["expected_s"] - row["foot_step_s"]), 2 * row["step_s"] + 1e-9, row)
                self.assertLess(row["foot_step_m"], .45, row)


if __name__ == "__main__":
    unittest.main()
