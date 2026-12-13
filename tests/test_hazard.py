import unittest
from pathlib import Path

import numpy as np
from shapely import box

from ruano.hazard import FdsFire, Limits, MissingFireData, NoFire, SyntheticFire, unsafe_reasons

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "fds-sample"


class LimitTests(unittest.TestCase):
    def test_each_limit_closes_a_place_on_its_own(self):
        limits = Limits()
        one = np.array([1.])
        ok = dict(visibility=one * 30, temperature=one * 20, co_fraction=one * 0, radiation=one * 0, large_space=np.array([True]))
        self.assertFalse(any(v.any() for v in unsafe_reasons(limits, **ok).values()))
        for name, change in (("visibility", dict(visibility=one * 9)), ("temperature", dict(temperature=one * 81)),
                             ("co", dict(co_fraction=one * .0021)), ("radiation", dict(radiation=one * 2.6))):
            reasons = unsafe_reasons(limits, **{**ok, **change})
            self.assertTrue(reasons[name].all(), name)

    def test_visibility_limit_is_smaller_in_small_spaces(self):
        limits = Limits()
        args = dict(temperature=np.array([20.]), co_fraction=np.array([0.]), radiation=np.array([0.]))
        seen = np.array([7.])
        self.assertTrue(unsafe_reasons(limits, visibility=seen, large_space=np.array([True]), **args)["visibility"].all())
        self.assertFalse(unsafe_reasons(limits, visibility=seen, large_space=np.array([False]), **args)["visibility"].any())

    def test_the_co2_limit_is_off_unless_asked_for(self):
        args = dict(visibility=np.array([30.]), temperature=np.array([20.]), co_fraction=np.array([0.]),
                    radiation=np.array([0.]), large_space=np.array([True]), co2_fraction=np.array([.08]))
        self.assertNotIn("co2", unsafe_reasons(Limits(), **args))
        self.assertTrue(unsafe_reasons(Limits(co2_fraction=.05), **args)["co2"].all())


class FireTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fire = FdsFire(SAMPLE, {1: 0.}, (0., 0., 10., 10.), {1: [(60., box(0, 0, 10, 10))]})

    def test_the_sample_fire_is_read_and_its_coverage_documented(self):
        report = self.fire.coverage()
        self.assertEqual(report["floors_with_data"], [1])
        self.assertEqual(report["problems"], [])
        self.assertEqual(report["floor 1"]["samples"], 7)
        self.assertIn("provisional", report["limits"]["status"])

    def test_nothing_is_closed_before_the_fire_and_the_flames_close_the_middle_later(self):
        self.assertFalse(self.fire.unsafe_mask(1, 0.).any())
        late = self.fire.unsafe_mask(1, 30.)
        self.assertTrue(late.any())
        self.assertTrue(late[5, 5])                      # right above the burner
        self.assertTrue(self.fire.unsafe_at(1, 5.5, 5.5, 30.))

    def test_the_sample_at_or_before_the_time_is_used(self):
        self.assertTrue((self.fire.unsafe_mask(1, 27.) == self.fire.unsafe_mask(1, 25.)).all())

    def test_a_run_longer_than_the_fire_data_is_invalid(self):
        with self.assertRaises(MissingFireData):
            self.fire.unsafe_mask(1, 300.)

    def test_a_floor_with_no_data_is_reported_not_guessed(self):
        fire = FdsFire(SAMPLE, {1: 0., 2: 4.}, (0., 0., 10., 10.), {1: [], 2: []})
        self.assertEqual(fire.coverage()["floors_with_data"], [1])
        self.assertTrue(any("floor 2" in p for p in fire.problems))


class SyntheticFireTests(unittest.TestCase):
    def test_the_closed_ground_grows_and_stays_on_its_floor(self):
        fire = SyntheticFire((0., 0., 40., 40.), {1: [], 2: []}, floor=2, x=20., y=20.)
        early, late = fire.closed_polygon(2, 0.), fire.closed_polygon(2, 200.)
        self.assertGreater(late.area, early.area)
        self.assertIsNone(fire.closed_polygon(1, 200.))
        self.assertFalse(NoFire((0., 0., 40., 40.), {1: []}).unsafe_mask(1, 10.).any())


if __name__ == "__main__":
    unittest.main()
