"""Tests for the fast mode, the DQN and the experiment runner (plan.md milestone 6)."""
import csv
import shutil
import tempfile
import unittest
from pathlib import Path

import torch

from ruano import dqn, study
from ruano.dqn import STUDY_ROOMS, DQNAdvisor, QNet, fast_world, save, training_fires
from ruano.fast import dijkstra_chooser
from ruano.guidance import MissingOfficialRoutes
from ruano.hazard import MissingFireData, NoFire, SyntheticFire, for_world
from ruano.world import World


class FastModeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = World()

    def test_everyone_gets_out_and_nobody_is_made_up(self):
        sim = fast_world(self.world, 1000)
        finished, left = sim.run(dijkstra_chooser)
        self.assertAlmostEqual(left, 0., places=3)
        self.assertAlmostEqual(sim.out, 1000., places=3)
        self.assertLess(finished, 1800.)

    def test_the_fast_mode_finishes_when_the_full_simulation_did(self):
        # Mean last arrival of the full simulation on seeds 42, 71 and 103, clear building, everyone at the alarm,
        # quickest-walk start (6 Dec 2026, with the crowd slowdown and the walking-time stair and exit choice).
        # The study and the training use 2,919 people, so that size must match closely; one flow value cannot
        # also match the smaller crowds as well (fast mode is about 14% late at 750 and 6% at 1,000).
        for count, full, allowed in ((750, 189.2, .15), (1000, 239.5, .15), (2919, 627.0, .03)):
            finished, left = fast_world(self.world, count).run(dijkstra_chooser)
            self.assertAlmostEqual(left, 0., places=3)
            self.assertLess(abs(finished - full) / full, allowed, f"{count} people: fast {finished} s, full {full} s")

    def test_a_closed_exit_is_never_used(self):
        x0, x1 = (sum(p) / 2 for p in zip(*self.world.exits[1]["endpoints_xy_m"]))
        y = self.world.exits[1]["supported_interior_threshold_y_m"]
        fire = for_world(self.world, SyntheticFire, floor=1, x=x0, y=y, start_radius=3., growth_m_per_s=0.)
        sim = fast_world(self.world, 600, fire)
        used = set()

        def chooser(s, floor, node, options):
            choice = dijkstra_chooser(s, floor, node, options)
            if choice is not None and choice.kind == "exit":
                used.add(choice.key)
            return choice
        sim.run(chooser)
        self.assertNotIn(1, used)
        self.assertGreater(len(used), 0)

    def test_the_fire_rooms_of_the_study_are_never_training_or_check_rooms(self):
        for kind in ("train", "check"):
            for fire in training_fires(self.world, kind, 12, 0):
                x, y = fire.x, fire.y
                inside = [r for r, box in self.world.room_boxes.items() if box.covers(__import__("shapely").Point(x, y))
                          and r[1] == str(fire.floor)]
                self.assertFalse(set(inside) & STUDY_ROOMS)


class AdvisorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = World()
        torch.manual_seed(1)
        cls.advisor = DQNAdvisor(QNet(), {})
        cls.sim = fast_world(cls.world, 600)

    def test_it_never_picks_a_closed_move_and_repeats_on_identical_input(self):
        net = self.sim.net
        net.set_closures({}, {"front-negative-x 3-2", "rear-negative-x 3-2"}, set())
        options = net.options(3, "room F3-S21")
        first = self.advisor.pick(self.sim, 3, "room F3-S21", options)
        second = self.advisor.pick(self.sim, 3, "room F3-S21", options)
        self.assertEqual(first.key, second.key)
        self.assertNotIn(first.key, {"front-negative-x 3-2", "rear-negative-x 3-2"})
        net.set_closures({}, set(), set())

    def test_with_one_open_way_it_takes_it_and_with_none_it_says_so(self):
        net = self.sim.net
        every_stair = {p.name for p in self.world.pieces}
        keep = "middle-positive-x 3-2"
        net.set_closures({}, every_stair - {keep, "middle-positive-x 2-1"}, set())
        only = self.advisor.pick(self.sim, 3, "room F3-S27", net.options(3, "room F3-S27"))
        self.assertEqual(only.key, keep)
        net.set_closures({}, every_stair, set())
        self.assertIsNone(self.advisor.pick(self.sim, 3, "room F3-S27", net.options(3, "room F3-S27")))
        net.set_closures({}, set(), set())

    def test_a_changed_checkpoint_is_refused(self):
        folder = Path(tempfile.mkdtemp())
        try:
            save(QNet(), {"seed": 0}, folder / "ck")
            DQNAdvisor.load(folder / "ck")
            (folder / "ck" / "weights.pt").write_bytes((folder / "ck" / "weights.pt").read_bytes() + b"0")
            with self.assertRaises(Exception):
                DQNAdvisor.load(folder / "ck")
        finally:
            shutil.rmtree(folder)


class RealFireTrainingTests(unittest.TestCase):
    def test_training_can_use_real_fds_fires_and_says_so(self):
        folder = Path(tempfile.mkdtemp())
        try:
            sample = Path(__file__).resolve().parent.parent / "data" / "fds-sample"
            for part in ("train/a", "train/b", "check/c"):
                shutil.copytree(sample, folder / "fires" / part)
            _, info = dqn.train(episodes=2, count=150, seed=1, out=folder / "ck", fires_dir=folder / "fires", log=lambda *_: None)
            self.assertEqual(info["fire_kind"], "FDS")
            self.assertEqual(len(info["training_fires"]), 2)
            self.assertEqual(len(info["check_fires"]), 1)
            with self.assertRaises(Exception):
                dqn.train(episodes=1, count=150, fires_dir=folder / "nothing")
        finally:
            shutil.rmtree(folder)


class RunnerTests(unittest.TestCase):
    def test_a_rehearsal_trial_writes_its_row_and_its_file(self):
        folder = Path(tempfile.mkdtemp())
        try:
            row = study.run_trial(1, "dynamic-dijkstra", 1, count=120, fire="synthetic", response="all", out=folder, limit=400.)
            self.assertEqual(row["status"], "completed")
            self.assertEqual(row["never_responded"], 0)
            self.assertIn("not FDS", row["placeholders"])
            with (folder / "trials.csv").open(encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual([r["trial_id"] for r in rows], ["s1-dynamic-dijkstra-t1-n120"])
            self.assertTrue((folder / "json" / "v2-school-egress-s1-dynamic-dijkstra-t1-n120.json").is_file())
        finally:
            shutil.rmtree(folder)

    def test_people_nobody_reaches_do_not_stop_the_run_from_getting_a_time(self):
        folder = Path(tempfile.mkdtemp())
        try:
            row = study.run_trial(1, "dynamic-dijkstra", 1, count=120, fire="synthetic", response="21/79", out=folder, limit=600.)
            self.assertGreater(row["never_responded"], 0)
            self.assertEqual(row["status"], "completed")
            self.assertEqual(row["remaining"], row["never_responded"])
            self.assertNotEqual(row["eet_s"], "")
        finally:
            shutil.rmtree(folder)

    def test_a_study_run_needs_its_fire_and_the_static_groups_need_official_routes(self):
        folder = Path(tempfile.mkdtemp())
        try:
            with self.assertRaises(MissingFireData):
                study.run_trial(1, "dynamic-dijkstra", 1, count=50, fire="fds", out=folder)
            with self.assertRaises(MissingOfficialRoutes):
                study.run_trial(1, "static-dijkstra", 1, count=50, fire="synthetic", out=folder)
        finally:
            shutil.rmtree(folder)

    def test_the_four_groups_use_the_same_seed_within_a_scenario_and_trial(self):
        seeds = {study.trial_seed(2, 3) for _ in range(4)}
        self.assertEqual(len(seeds), 1)
        self.assertNotEqual(study.trial_seed(2, 3), study.trial_seed(2, 2))
        self.assertEqual(len(study.plan_of_trials()), 60)


if __name__ == "__main__":
    unittest.main()
