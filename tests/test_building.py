import unittest

from ruano.audit import audit
from ruano.building import Building, read


class BuildingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.building = Building()

    def test_data_comes_from_the_blender_file(self):
        # every derived file must name the same source model
        for name in ("surface-audit", "stairs", "route-audit"):
            self.assertEqual(read(name)["source_sha256"], self.building.source_sha256, name)

    def test_floor_maps_match_the_verified_old_project(self):
        expected = {1: 4484.3175, 2: 3627.85, 3: 3776.2025}   # m2, from the old project's floor tracing
        for floor, area in expected.items():
            self.assertAlmostEqual(self.building.floor_polygon(floor).area, area, places=3, msg=f"floor {floor}")

    def test_audit_finds_only_the_two_ledges_beside_the_front_stairs(self):
        report, *_ = audit(self.building)
        self.assertEqual([row["floor"] for row in report], [2, 2])
        for row in report:
            self.assertAlmostEqual(row["thickness_m"], .5, delta=.05)
            self.assertAlmostEqual(row["long_side_m"], 2.4, delta=.1)
            self.assertTrue(any(name.startswith("front-") for name in row["near_stairs"]))
        xs = sorted(row["bounds_xy_m"][0] for row in report)
        self.assertLess(xs[0], -39)       # front-left stair
        self.assertGreater(xs[1], 39)     # front-right stair


if __name__ == "__main__":
    unittest.main()
