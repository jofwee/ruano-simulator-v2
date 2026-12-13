"""The one-person check (plan.md M5, p. 61)."""
import unittest
from math import dist

from ruano.building import read
from ruano.validate import individual
from ruano.world import World


class IndividualCheckTests(unittest.TestCase):
    def test_the_straight_line_is_measured_to_the_exit_the_person_walks_to(self):
        world = World()
        room = next(r for r in read("route-audit", world.building.folder)["spaces"] if r["space_id"] == "F1-S09")
        text, data = individual("F1-S09", 42)
        row = world.exits[data["exit"]]
        mouth = ((row["endpoints_xy_m"][0][0] + row["endpoints_xy_m"][1][0]) / 2, row["supported_interior_threshold_y_m"])
        self.assertAlmostEqual(data["straight_line_m"], dist(room["seed_xy_m"], mouth), places=6)
        self.assertGreaterEqual(data["distance_m"], data["straight_line_m"] - 1.5)     # nobody walks less than the straight line
        self.assertIn(f"{data['straight_line_m']:.1f} m", text)


if __name__ == "__main__":
    unittest.main()
