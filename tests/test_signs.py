"""Sign directions are saved so a replay can draw them (plan.md M4: replays show the guidance at each decision point)."""
import json
import tempfile
import unittest
from math import hypot
from unittest import mock

from shapely import Point

from ruano import results, signs
from ruano.guidance import GROUPS, DijkstraAdvisor
from ruano.hazard import NoFire, SyntheticFire, for_world
from ruano.scenarios import stair_test
from ruano.world import World

CLOSING = "front-negative-x 3-2"


def guided(fire, group="dynamic-dijkstra", seconds=12., people=20, building=None):
    world = World(building)
    if fire:
        x, y = next(p for p in world.pieces if p.name == CLOSING).gate.point(.5)
        hazard = for_world(world, SyntheticFire, floor=3, x=x, y=y, start_radius=.5, growth_m_per_s=.5)
    else:
        hazard = for_world(world, NoFire)
    world.configure(hazard, GROUPS[group], {"dijkstra": DijkstraAdvisor()})
    stair_test(world, people, 42, only_stair="front-negative-x")
    world.run(seconds)
    return world


def shown_at(log, time):
    state = {}
    for entry in log["changes"]:
        if entry["time_s"] <= time + 1e-9:
            state.update(entry["set"])
    return state


class SignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = guided(fire=True)
        cls.log = signs.export(cls.world)

    def test_every_decision_point_has_a_sign_from_the_first_update(self):
        network = self.world.network
        expected = sum(1 for floor, names in network.by_floor.items() for name in names
                       if self.world.floors[floor].area.distance(Point(network.nodes[name][1])) <= signs.OFF_FLOOR)
        self.assertGreater(expected, 150)
        self.assertEqual(len(self.log["points"]), expected)
        self.assertEqual(len(self.log["changes"][0]["set"]), expected)
        self.assertTrue(self.log["dynamic"])

    def test_signs_stop_pointing_at_a_stair_once_the_fire_closes_it(self):
        first = shown_at(self.log, self.log["changes"][0]["time_s"])
        later = shown_at(self.log, self.world.time)
        self.assertIn(CLOSING, self.world.closed_pieces)
        self.assertIn(CLOSING, [value["to"] for value in shown_at(signs.export(guided(fire=False, seconds=1.)), 1.).values() if value])
        self.assertNotIn(CLOSING, [value["to"] for value in later.values() if value])
        self.assertEqual(len(first), len(later))

    def test_no_sign_ever_points_at_something_closed(self):
        for closure in self.world.closure_log:
            closed = {*closure["stairs"], *(f"exit {n}" for n in closure["exits"])}
            wrong = [v["to"] for v in shown_at(self.log, closure["time_s"]).values() if v and v["to"] in closed]
            self.assertEqual(wrong, [], closure["time_s"])

    def test_arrows_are_unit_length_and_start_along_walkable_floor(self):
        off = []
        for key, value in shown_at(self.log, self.log["changes"][0]["time_s"]).items():
            if not value:
                continue
            dx, dy = value["along"]
            self.assertAlmostEqual(hypot(dx, dy), 1., places=2)
            point = self.log["points"][int(key)]
            x, y = point["xy_m"]
            if point["kind"] == "gate" and value["to"] == point["name"].removeprefix("gate "):
                continue                                              # into the stair itself
            if not self.world.floors[point["floor"]].area.buffer(.3).covers(Point(x + .4 * dx, y + .4 * dy)):
                off.append((point["name"], value))
        self.assertEqual(off, [])

    def test_only_changes_are_saved(self):
        calm = signs.export(guided(fire=False))
        self.assertEqual(len(calm["changes"]), 1)

    def test_a_result_file_holds_the_signs_and_an_unguided_one_does_not(self):
        with tempfile.TemporaryDirectory() as folder:
            saved = json.loads(results.write(self.world, "school-sign-test", "test", 42, 20, folder=__import__("pathlib").Path(folder)).read_text())
            self.assertEqual(saved["signs"], json.loads(json.dumps(self.log)))
            plain = World(self.world.building)
            stair_test(plain, 4, 42)
            plain.run(1.)
            saved = json.loads(results.write(plain, "school-plain-test", "test", 42, 4, folder=__import__("pathlib").Path(folder)).read_text())
            self.assertIsNone(saved["signs"])

    def test_saving_the_signs_does_not_change_how_anyone_walks(self):
        with mock.patch.object(signs, "update", lambda world, chooser: None):
            without = guided(fire=True, seconds=self.world.time)
        self.assertEqual([p.person.history for p in without.plans.values()],
                         [p.person.history for p in self.world.plans.values()])
        self.assertEqual([p.reroutes for p in without.plans.values()], [p.reroutes for p in self.world.plans.values()])


if __name__ == "__main__":
    unittest.main()
