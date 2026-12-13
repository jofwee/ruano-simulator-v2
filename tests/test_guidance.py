import unittest

from shapely import Point

from dataclasses import replace

from ruano.guidance import GROUPS, DijkstraAdvisor, MissingOfficialRoutes, official_routes
from ruano.hazard import NoFire, SyntheticFire, for_world
from ruano.scenarios import STAIR_TEST, stair_test
from ruano.world import World


class OfficialRouteTests(unittest.TestCase):
    def test_the_static_groups_refuse_to_invent_routes(self):
        with self.assertRaises(MissingOfficialRoutes):
            official_routes("no-such-file.json")


class ClosureGuidanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = World()
        cls.piece = next(p for p in cls.world.pieces if p.name == "front-negative-x 3-2")

    def _fire_at_gate(self, world):
        x, y = self.piece.gate.point(.5)
        return for_world(world, SyntheticFire, floor=3, x=x, y=y, start_radius=3., growth_m_per_s=0.)

    def test_a_closed_stair_is_not_chosen_and_an_open_one_is(self):
        world = self.world
        world.configure(for_world(world, NoFire))
        world.network.set_closures({}, set(), set())
        node = "room F3-S21"
        open_choice = world.network.advice(3, node)
        self.assertIsNotNone(open_choice)
        world.network.set_closures({}, {p.name for p in open_choice.stairs[:1]}, set())
        other = world.network.advice(3, node)
        self.assertIsNotNone(other)
        self.assertNotEqual(other.stairs[0].name, open_choice.stairs[0].name)
        world.network.set_closures({}, set(), set())

    def test_when_every_way_out_is_closed_there_is_no_route(self):
        world = self.world
        world.configure(for_world(world, NoFire))
        world.network.set_closures({}, {p.name for p in world.pieces}, set())
        self.assertIsNone(world.network.advice(3, "room F3-S21"))
        world.network.set_closures({}, set(), set(world.exits))
        self.assertIsNone(world.network.advice(1, "room F1-S26"))
        world.network.set_closures({}, set(), set())

    def test_people_never_enter_a_stair_the_fire_has_closed_and_all_get_out(self):
        world = World()
        world.configure(self._fire_at_gate(world), GROUPS["dynamic-dijkstra"], {"dijkstra": DijkstraAdvisor()})
        stair_test(world, 60, 42, only_stair="front-negative-x")        # 3rd floor room F3-S21 and 2nd floor room F2-S34
        world.run(300.)
        self.assertEqual(len(world.arrived), 60)
        self.assertIn("front-negative-x 3-2", world.closed_pieces)
        used = {name for plan in world.plans.values() for name in (p.name for p in plan.stairs) if name.endswith(" 3-2")}
        self.assertNotIn("front-negative-x 3-2", used)
        causes = {r["cause"] for plan in world.plans.values() for r in plan.reroutes}
        self.assertTrue(causes)

    def test_a_static_group_keeps_its_route_until_it_closes_then_changes(self):
        # The route here is the nearest-stair start of the stair test. It stands in for the official route,
        # which has not been given (plan.md Q8); only the rule "keep it until it is unusable" is under test.
        world = World()
        fire = self._fire_at_gate(world)
        world.configure(fire, GROUPS["static-dijkstra"], {"dijkstra": DijkstraAdvisor()})
        stair_test(world, 60, 42, only_stair="front-negative-x")
        world.run(300.)
        self.assertEqual(len(world.arrived), 60)
        third_floor = [plan for plan in world.plans.values() if plan.start_floor == 3]
        self.assertTrue(third_floor)
        for plan in third_floor:
            self.assertTrue(all(r["cause"] == "closure" for r in plan.reroutes))
            self.assertEqual(len(plan.reroutes), 1)
        second_floor = [plan for plan in world.plans.values() if plan.start_floor == 2]
        self.assertFalse(any(plan.reroutes for plan in second_floor))      # the fire is on floor 3

    def test_people_who_start_inside_the_closed_ground_walk_out_of_it(self):
        world = World()
        node = world.room_boxes["F3-S21"].centroid
        fire = for_world(world, SyntheticFire, floor=3, x=node.x, y=node.y, start_radius=4., growth_m_per_s=0.)
        world.configure(fire, GROUPS["dynamic-dijkstra"], {"dijkstra": DijkstraAdvisor()})
        stair_test(world, 20, 42, only_stair="front-negative-x")
        world.run(300.)
        self.assertEqual(len(world.arrived), 20)

    def test_closed_ground_across_the_only_way_to_a_gate_makes_a_route_unusable(self):
        # A wall of closed ground across the hallway between a person and their stair: the static route is unusable
        # even though the stair itself is not inside the fire.
        world = World()
        floor = world.floors[3]
        gate = self.piece.gate.point(.5)
        fire = for_world(world, SyntheticFire, floor=3, x=gate[0], y=gate[1], start_radius=2.5, growth_m_per_s=0.)
        world.configure(fire, GROUPS["static-dijkstra"], {"dijkstra": DijkstraAdvisor()})
        polygon = fire.closed_polygon(3, 0.)
        floor.set_closed(polygon)
        far = floor.clear_spot((gate[0] + 9., gate[1]), .225)
        near_far = floor.clear_spot((gate[0] + 7., gate[1]), .225)
        self.assertTrue(floor.router.blocked(far, gate))                       # the goal is inside the closed ground
        self.assertFalse(floor.router.blocked(far, near_far))                 # two places outside it are still joined
        floor.set_closed(None)
        self.assertFalse(floor.router.blocked(far, gate))

    def test_a_person_with_every_way_out_closed_is_recorded_as_stranded(self):
        world = World()
        world.configure(for_world(world, NoFire), GROUPS["dynamic-dijkstra"], {"dijkstra": DijkstraAdvisor()},
                        locked_exits=tuple(world.exits))
        stair_test(world, 4, 42, only_stair="front-negative-x")
        world.run(30.)
        self.assertEqual(len(world.arrived), 0)
        self.assertTrue(all(plan.stranded_since is not None for plan in world.plans.values()))


class BlockedWaitingSpotTests(unittest.TestCase):
    def test_a_backed_off_person_who_cannot_reach_the_waiting_spot_still_enters_an_empty_stair(self):
        """2,919-person run, seed 42: 796 people left inside. People who backed off a stair gate only asked "has the
        queue cleared?" once they reached their waiting spot; in a crowd most never could, so empty flights stayed empty."""
        from ruano.people import Person
        from ruano.world import QUEUE_BACK
        world = World()
        piece = world.by_stair["rear-negative-x"][3]
        blocker, waiter = Person(0, .2, 1.8), Person(3, .2, 1.8)          # same lane: ids 0 and 3
        spot = piece.gate.lane(waiter, -QUEUE_BACK)
        world.start(blocker, spot, 3, "rear-negative-x", 1)
        world.floors[3].slots[blocker.id].dormant = True                  # stands on the waiting spot and never moves
        world.start(waiter, piece.gate.lane(waiter, -.05), 3, "rear-negative-x", 1)
        plan = world.plans[waiter.id]
        plan.backed_off = True
        world.floors[3].set_goal(waiter, spot, None)
        for _ in range(round(10 / world.dt)):
            world.step()
            if plan.stage:
                break
        self.assertGreaterEqual(plan.stage, 1, "still waiting behind a gate whose stair is empty")


if __name__ == "__main__":
    unittest.main()


class IndecisiveAdvisorTests(unittest.TestCase):
    """An advisor that changes its answer every 5 s must not make people zigzag between stairs."""

    def test_people_commit_near_a_stair_and_changes_of_mind_are_capped(self):
        from ruano.world import COMMIT_DISTANCE, MAX_GUIDANCE_REROUTES
        world = World()

        class Flip:
            name = "flip"

            def chooser(self, floor, node, options):
                open_options = sorted((o for o in options if not o.closed and o.cost < 1e8), key=lambda o: str(o.key))
                return open_options[int(world.time // 5) % len(open_options)] if open_options else None

        world.configure(for_world(world, NoFire), replace(GROUPS["dynamic-dijkstra"], advisor="flip"), {"flip": Flip()})
        stair_test(world, 60, 42)
        world.run(400.)
        self.assertEqual(len(world.arrived), 60)
        for plan in world.plans.values():
            mine = [r for r in plan.reroutes if r["cause"] == "guidance"]
            self.assertLessEqual(len(mine), MAX_GUIDANCE_REROUTES)
            for r in mine:
                self.assertTrue(r["stair_m"] is None or r["stair_m"] >= COMMIT_DISTANCE - .05)   # the record is rounded to 0.1 m


class BackOffTests(unittest.TestCase):
    def test_someone_who_backed_off_the_gate_walks_back_up_when_the_queue_clears(self):
        """Seed-101 rehearsal, person 644: backed off the stair gate by 0.5 m, then stood there for 1,200 s because the
        'not yet at the entry spot' check came before the 'queue has cleared, walk back up' step."""
        from ruano import study
        world = World()
        scenario = study.scenarios()[1]
        world.configure(study.make_fire(world, scenario, "synthetic"), GROUPS["dynamic-dijkstra"], {"dijkstra": DijkstraAdvisor()},
                        scenario["locked_exits"])
        from ruano.scenarios import building_start
        building_start(world, 700, study.trial_seed(1, 1), response="21/79")
        world.run(100.)
        plan = world.plans[644]
        self.assertGreaterEqual(plan.stage, 1, "person 644 is still standing at the gate of the first stair")
