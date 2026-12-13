"""The measures plan.md milestone 5 asks to see in every result."""
import json
import tempfile
import unittest
from pathlib import Path

from ruano import measures, results
from ruano.scenarios import stair_test
from ruano.world import World


class MeasureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = World()
        stair_test(cls.world, 12, 42, only_stair="middle-negative-x")
        assert cls.world.run(200.)
        with tempfile.TemporaryDirectory() as folder:
            path = results.write(cls.world, "school-test", "test", 42, 12, folder=Path(folder))
            cls.saved = json.loads(path.read_text(encoding="utf-8"))["diagnostics"]["measures"]

    def test_travel_distance_is_summarised(self):
        distance = self.saved["travel_distance_m"]
        self.assertGreater(distance["shortest"], 10.)
        self.assertLessEqual(distance["shortest"], distance["mean"])
        self.assertLessEqual(distance["mean"], distance["longest"])

    def test_every_arrival_is_counted_at_one_exit(self):
        self.assertEqual(sum(row["people"] for row in self.saved["exit_flow"].values()), 12)

    def test_people_leaving_a_room_are_counted_at_its_door(self):
        doors = self.saved["door_flow"]
        self.assertTrue(doors)
        self.assertGreaterEqual(max(row["crossings"] for row in doors.values()), 3)

    def test_a_walk_stays_on_the_floor_and_a_place_outside_it_is_noticed(self):
        self.assertEqual(self.saved["off_floor_samples"], 0)
        person = next(iter(self.world.plans.values())).person
        person.history.append((999., 500., 500., 0., "floor 2"))
        try:
            self.assertEqual(measures.off_floor_samples([person], self.world), 1)
        finally:
            person.history.pop()

    def test_memory_is_recorded(self):
        self.assertGreater(self.saved["peak_memory_mb"], 50)

    def test_a_saved_run_reopens_with_the_same_path_and_one_arrival_each(self):
        with tempfile.TemporaryDirectory() as folder:
            record = json.loads(results.write(self.world, "school-test", "test", 42, 12, folder=Path(folder)).read_text(encoding="utf-8"))
        for walker in record["walkers"]:
            person = self.world.plans[walker["id"]].person
            self.assertEqual(len(walker["positions"]), len(person.history))
            self.assertEqual(walker["positions"][-1]["xyz_m"][:2], [round(person.history[-1][1], 3), round(person.history[-1][2], 3)])
            self.assertEqual(sum(1 for e in record["events"] if e["walker"] == walker["id"] and e["event"] == "exit_crossing"), 1)


if __name__ == "__main__":
    unittest.main()
