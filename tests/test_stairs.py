import unittest
from math import dist

from shapely import Point, Polygon, get_parts

from shapely import box

from ruano.building import Building
from ruano.crowd import Region
from ruano.floors import floor_region
from ruano.metrics import summary
from ruano.routing import Router
from ruano.people import Person, thesis_person
from ruano.scenarios import STAIR_TEST, building_start, stair_test
from ruano.stairs import KEEP_OUT, LOWER_KEEP_OUT, StairPiece, load_pieces
from ruano.world import World


class StairGeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.building = Building()
        cls.pieces = [StairPiece(s["id"], p) for s in load_pieces() for p in s["pairs"]]
        cls.regions = {f: floor_region(cls.building, cls.pieces, f) for f in sorted(cls.building.levels)}

    def test_every_stair_has_the_right_pieces_and_every_piece_two_entrances(self):
        # the rear stairs run from floor 5 to floor 1 (4 pieces each); the others from 3 to 1 (2 each)
        self.assertEqual(len(self.pieces), 3 * 4 + 4 * 2)
        for piece in self.pieces:
            self.assertEqual(piece.lower_floor, piece.upper_floor - 1)
            # the rear-middle stair is the narrowest, 1.55 m; the others are 2.2 m or more
            self.assertGreater(piece.upper.width, 1.5, piece.name)
            self.assertGreater(piece.lower.width, 1.5, piece.name)

    def test_every_stair_can_be_walked_from_its_top_to_its_bottom(self):
        # A body is at most 0.45 m wide, so a route 0.5 m wide must exist. The upper pieces of the
        # rear-middle stair once had a landing only 0.27 m wide, and everyone got stuck there.
        for piece in self.pieces:
            core = piece.area.buffer(-.25)
            start, end = Point(piece.upper.point(.5, .5)), Point(piece.lower.point(.5, .5))
            home = next((part for part in get_parts(core) if part.covers(start)), None)
            self.assertIsNotNone(home, f"{piece.name}: no room to stand just inside the top entrance")
            self.assertTrue(home.covers(end), f"{piece.name}: no body-wide route from the top to the bottom")

    def test_there_is_floor_outside_every_entrance(self):
        # Without floor there, nobody could queue to go in. The old project lost days to a case like this.
        for piece in self.pieces:
            for floor, mouth, keep in ((piece.upper_floor, piece.upper, KEEP_OUT), (piece.lower_floor, piece.lower, LOWER_KEEP_OUT)):
                # the floor just outside the entrance (the first metres belong to the stair)
                apron = Polygon([mouth.point(0., -keep), mouth.point(1., -keep), mouth.point(1., -keep - .55), mouth.point(0., -keep - .55)])
                share = self.regions[floor][0].intersection(apron).area / apron.area
                self.assertGreater(share, .9, f"{piece.name}, floor {floor}")

    def test_only_the_two_known_ledges_are_closed(self):
        closed = [row for _, report in self.regions.values() for row in report]
        self.assertEqual(len(closed), 2)
        self.assertEqual({row["floor"] for row in closed}, {2})
        self.assertTrue(all(abs(row["bounds_xy_m"][0]) > 39 for row in closed))


class BuildingStartTests(unittest.TestCase):
    def test_everyone_is_placed_on_all_five_floors(self):
        world = World()
        building_start(world, 2919, 42)
        floors = {plan.start_floor for plan in world.plans.values()}
        self.assertEqual(len(world.plans), 2919)
        self.assertEqual(floors, {1, 2, 3, 4, 5})
        # floors 4 and 5 are reached only by the three rear stairs
        for plan in world.plans.values():
            if plan.start_floor >= 4:
                self.assertTrue(plan.stairs[0].stair_id.startswith("rear-"))
            self.assertEqual(len(plan.stairs), max(0, plan.start_floor - 1))


class StandoffTests(unittest.TestCase):
    def test_two_people_meeting_in_the_middle_of_a_real_door_get_through(self):
        # Door D53 of room F3-S21, from the real building. Both aim at the door's middle from opposite
        # sides, 0.75 m apart, and without a rule to break the tie they wait for each other for ever.
        # This stopped 2 people in a 750-person run.
        world = World()
        first, second = Person(277, .225, 1.95), Person(403, .225, 1.95)
        world.start(first, (-38.82, 10.75), 3, "front-negative-x", 1)
        world.start(second, (-38.07, 10.81), 3, "front-negative-x", 1)
        for _ in range(round(40 / world.dt)):
            world.step()
        floor = world.floors[3]
        self.assertNotIn(first.id, floor.slots)
        self.assertNotIn(second.id, floor.slots)


class OneStairTests(unittest.TestCase):
    def test_108_people_use_one_stair_from_two_floors(self):
        # 54 start on the 3rd floor and 54 on the 2nd; the 3rd-floor stream merges into the 2nd.
        for seed in (42, 71):
            with self.subTest(seed=seed):
                world = World()
                stair_test(world, 108, seed, only_stair="middle-negative-x")
                self.assertTrue(world.run(300.), len(world.arrived))
                result = summary([plan.person for plan in world.plans.values()])
                self.assertEqual(result["arrived"], 108)
                self.assertLess(result["longest_stall_s"], 60., result)

    def test_speed_changes_gradually_except_at_the_edge_of_a_flight(self):
        # People keep their speed across the handoff between a floor and a stair and change it at a walking
        # pace. Only stepping onto or off a flight changes it at once (DESIGN.md rule 7).
        world = World()
        stair_test(world, 20, 42, only_stair="middle-negative-x")
        regions = [*world.floors.values(), *(piece.region for piece in world.pieces)]
        before, worst, moves, edges = {}, 0., 0, 0
        for _ in range(round(70 / world.dt)):
            world.step()
            for region in regions:
                for person_id, slot in region.slots.items():
                    if person_id in before:
                        speed, place, surface = before[person_id]
                        moves += place != region.name
                        if surface and slot.surface and abs(surface - slot.surface) > 1e-9:
                            edges += 1
                        else:
                            worst = max(worst, abs(slot.speed - speed))
                    before[person_id] = slot.speed, region.name, slot.surface
        self.assertGreater(moves, 10)                      # people really did move between floors and stairs
        self.assertGreater(edges, 10)                      # and onto and off flights
        self.assertLess(worst, 1.5 * world.dt + 1e-6, worst)

    def test_nobody_jumps_when_handed_between_a_floor_and_a_stair(self):
        # People used to be placed up to a metre ahead when they changed between a floor and a stair,
        # which looked like teleporting. Going into a stair they now keep their exact place. Coming out,
        # the stair ends a little short of the floor's reach, so they step from the stair's last 0.12 m
        # mark to the floor spot (RELEASE_SPOT) once, when the floor has room: at most 0.7 m.
        world = World()
        stair_test(world, 20, 42, only_stair="middle-negative-x")
        regions = [*world.floors.values(), *(piece.region for piece in world.pieces)]
        last, worst, moves = {}, 0., 0
        for _ in range(round(90 / world.dt)):
            world.step()
            for region in regions:
                for person_id in region.slots:
                    here = region.position(region.people[person_id])
                    if person_id in last:
                        worst = max(worst, dist(here, last[person_id][0]))
                        moves += last[person_id][1] != region.name
                    last[person_id] = (here, region.name)
        self.assertGreater(moves, 10)
        self.assertLess(worst, .7, worst)

    def test_two_people_aiming_for_each_others_spot_are_noticed_but_a_queue_is_not(self):
        # Floor 2 beside the middle-right stair, seed 42, 750 people (before the stair entrances were
        # reshaped): one person walked east along the hall, the other west to the stair gate, each aiming
        # for the spot the other stood on. They kept moving a little, so they never counted as stalled,
        # and shuffled round each other for 280 s. The stand-off rule now looks for exactly that.
        area = box(0, 0, 10, 4)
        region = Region(area, "hall", .04)
        first, second, third = thesis_person(1, .3), thesis_person(2, .6), thesis_person(3, .5)
        for person, where in ((first, (4.8, 2.)), (second, (5.3, 2.)), (third, (3.9, 2.))):
            self.assertTrue(region.try_add(person, where, (9., 2.)))
        body = lambda person: region.sim.agent(region.slots[person.id].agent)
        # swapped: the first aims for the second's spot, the second for the first's
        body(first).target, body(second).target = (5.3, 2.), (4.8, 2.)
        self.assertTrue(region._swapping(body(first), (4.8, 2.)))
        self.assertTrue(region._swapping(body(second), (5.3, 2.)))
        # a queue: both aim ahead, to the right, the front one further
        body(first).target, body(second).target = (7., 2.), (9., 2.)
        self.assertFalse(region._swapping(body(first), (4.8, 2.)))
        self.assertFalse(region._swapping(body(second), (5.3, 2.)))

    def test_people_in_the_floor_and_in_a_stair_never_stand_in_each_other(self):
        # A floor and a stair are separate simulations that cannot see each other. Where they meet, a person
        # waiting on the floor used to step into the place a person had just left for the stair, while that
        # person was still there, and people leaving the stair stood among the people on the floor. apart.py now
        # looks across: looking 5 times a second at seeds 42, 71 and 103, moments with a body more than a third
        # inside another fell from 18 to 0, and more than 15% inside from 323 to 7 (5 Dec 2026).
        for seed in (42, 71, 103):
            with self.subTest(seed=seed):
                world = World()
                stair_test(world, 108, seed, only_stair="front-negative-x")
                regions = [*world.floors.values(), *(piece.region for piece in world.pieces)]
                deep = light = 0
                for _ in range(round(170 / world.dt)):
                    world.step()
                    if round(world.time / world.dt) % 5:
                        continue
                    bodies = [(region.name, tuple(region.sim.agent(slot.agent).position), region.sim.agent(slot.agent).model.radius,
                               region.z_at(tuple(region.sim.agent(slot.agent).position)))
                              for region in regions for slot in region.slots.values()]
                    for i, (name, where, radius, level) in enumerate(bodies):
                        for other_name, other_where, other_radius, other_level in bodies[i + 1:]:
                            if name != other_name and abs(level - other_level) < .1:
                                share = dist(where, other_where) / (radius + other_radius)
                                deep += share < .65
                                light += share < .85
                self.assertEqual(len(world.arrived), 108)
                self.assertEqual(deep, 0)
                self.assertLessEqual(light, 30)

    def test_the_floor_strips_outside_the_entrances_are_no_shortcut_through_the_stair(self):
        # The stair simulation also covers a strip of floor outside each entrance. The strip outside the
        # upper entrance is a level above the lower flight beside it, so the way from the upper entrance
        # to the lower exit must be as long as it is through the stair alone.
        world = World()
        for piece in world.pieces:
            with self.subTest(piece=piece.name):
                start, finish = piece.upper.point(.5, .6), piece.lower.point(.5, .6)
                lengths = []
                for area in (piece.area, piece.walk_area):
                    _, path = Router(area)._plan(start, finish)
                    lengths.append(sum(dist(a, b) for a, b in zip([start] + path, path)))
                self.assertLess(lengths[1], lengths[0] * 1.02 + .01)
                self.assertGreater(lengths[1], lengths[0] * .98 - .01)

    def test_two_people_aiming_for_each_others_spot_do_not_circle_for_ever(self):
        # Floor 2 beside the middle-right stair, seed 42 with 750 people: one person walks east along the
        # hall, the other west to the stair gate, each aiming for the spot the other stands on. They kept
        # moving a little, so they never counted as stalled, and shuffled round each other for 280 s.
        world = World()
        floor, piece = world.floors[2], world.by_stair["middle-positive-x"][2]
        walker, gate_goer = thesis_person(293, .3), thesis_person(359, .6)
        destination = world.by_stair["rear-middle"][2].gate.lane(walker)          # the rear-middle stair, far down the hall
        self.assertTrue(floor.try_add(walker, (7.68, 7.93), destination))
        self.assertTrue(floor.try_add(gate_goer, (8.13, 7.45), piece.gate.lane(gate_goer), piece.gate))
        for _ in range(round(60 / world.dt)):
            floor.step()
        self.assertTrue(floor.slots[gate_goer.id].at_goal)
        self.assertLess(dist(floor.position(walker), destination), 1.)

    def test_people_walk_a_landing_at_their_flat_speed_and_the_flights_at_stair_speed(self):
        world = World()
        person = thesis_person(1, .5)
        for piece in world.pieces:
            x0, y0, x1, y1 = piece.area.bounds
            landing = [(x0 + i * .1, y0 + j * .1) for i in range(round((x1 - x0) / .1)) for j in range(round((y1 - y0) / .1))
                       if piece.area.buffer(-.05).covers(Point(x0 + i * .1, y0 + j * .1)) and piece._flight_at((x0 + i * .1, y0 + j * .1)) is None]
            self.assertTrue(landing, piece.name)
            for point in landing:
                self.assertEqual(piece.speed_at(point, person), person.speed, (piece.name, point))     # plan.md Q2
            for flight in piece.flights:
                inside = ((flight.floor_end + flight.landing_end) / 2, (flight.left + flight.right) / 2)
                point = inside if flight.axis == 0 else inside[::-1]
                self.assertLess(piece.speed_at(point, person), .5, (piece.name, point))


class PressedIntoTheWallTests(unittest.TestCase):
    def test_two_squeezed_people_overlapping_a_stair_wall_get_out(self):
        """2,919-person run, seed 103: three people stood at the foot of rear-negative-x 5-4 for 1,000 s. The crowd had
        pushed their squeezed bodies into the side wall and into each other; at 75% of their width they could not turn
        any further, and JuPedSim gave both of a touching pair no speed at all. These two are the smallest such case."""
        from unittest import mock

        from ruano import crowd
        from ruano.people import Person
        from ruano.world import World
        piece = World().by_stair["rear-negative-x"][5]
        region = piece.region
        for number, point, radius, speed, full in ((2665, (-44.2357, -16.0398), .169, 1.95, .225),
                                                   (2671, (-44.2232, -16.3486), .15, 1.79, .2)):
            person = Person(number, .1, speed)
            with mock.patch.object(crowd, "WALL_REPULSION_RANGE", .002):      # JuPedSim only lets a small body in this close
                region.add(person, point, piece.release.lane(person), piece.release)
            slot = region.slots[number]
            body = region.sim.agent(slot.agent)
            body.model.radius, body.model.range_geometry_repulsion = radius, .005
            slot.full_radius, person.radius = full, full
        self.assertTrue(region.run(90.), f"still stuck: {[(i, region.position(region.people[i])) for i in region.slots]}")

    def test_a_person_turned_fully_sideways_still_enters_the_stair(self):
        """2,919-person run, seed 103, after the rule above: two people, each shrunk to 0.12 m, stood at a stair gate for
        1,000 s. Small, they aimed for the very end of the gate, where only a small body fits; the stair takes a person
        only where their whole body fits, so it never took them. They must aim where their whole body will fit."""
        from unittest import mock

        from ruano import crowd
        world = World()
        person = Person(1479, .12, 1.95)
        with mock.patch.object(crowd, "WALL_REPULSION_RANGE", .002):
            world.start(person, (-41.89, -15.16), 3, "rear-negative-x", 1)
        slot = world.floors[3].slots[1479]
        world.floors[3].sim.agent(slot.agent).model.range_geometry_repulsion = .005
        slot.full_radius, person.radius = .225, .225
        for _ in range(round(10 / world.dt)):
            world.step()
        self.assertEqual(world.plans[1479].stage, 1, f"still on the floor at {world.plans[1479].place.position(person)}")


if __name__ == "__main__":
    unittest.main()
