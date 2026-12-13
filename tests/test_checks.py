"""Small hand-checked tests plan.md milestones 1 and 2 ask for."""
import unittest
from math import dist, pi
from unittest import mock

from shapely import box, union_all

from ruano import observe
from ruano.crowd import DENSITY_RADIUS, Region, crowd_factor
from ruano.people import Person
from ruano.scenarios import stair_test
from ruano.stairs import Mouth
from ruano.world import World


class CrowdingFlagTests(unittest.TestCase):
    def setUp(self):
        self.world = World()
        # a clear 1 m square of hallway floor, found rather than typed in
        area = self.world.floors[2].area
        self.square = next((i, j) for i in range(-50, 50) for j in range(-20, 20) if area.covers(box(i - .3, j - .3, i + 1.3, j + 1.3)))

    def _stand(self, count):
        i, j = self.square
        spots = [(i + .02, j + .02), (i + .98, j + .02), (i + .02, j + .98), (i + .98, j + .98), (i + .5, j + .5)]
        for number, spot in enumerate(spots[:count], 1):
            self.assertTrue(self.world.floors[2].try_add(Person(number, .2, 1.79), spot, spot, dormant=True))
        observer = observe.Observer(self.world)
        observer.look()
        return observer.report()

    def test_four_people_on_a_square_metre_are_not_flagged(self):
        report = self._stand(4)
        self.assertEqual(report["crowded_square_samples"], 0)

    def test_five_people_on_a_square_metre_are_flagged(self):
        report = self._stand(5)
        self.assertEqual(report["crowded_square_samples"], 1)
        self.assertEqual(report["worst_density_people_per_m2"], 5)
        self.assertEqual(report["stairs_over_capacity"], [])

    def test_a_stair_is_flagged_only_when_it_holds_more_than_its_capacity(self):
        piece = self.world.by_stair["middle-negative-x"][2]
        for number, depth in ((1, 1.0), (2, 2.0)):
            spot = piece.region.clear_spot(piece.upper.point(.5, depth), .2)
            self.assertTrue(piece.region.try_add(Person(number, .2, 1.79), spot, spot, dormant=True))
        for capacity, expected in ((2., []), (1.5, [piece.name])):
            with mock.patch.object(observe, "stair_capacity_people", lambda p: capacity):
                observer = observe.Observer(self.world)
                observer.look()
                self.assertEqual(observer.report()["stairs_over_capacity"], expected)


class SameSeedTests(unittest.TestCase):
    def test_two_runs_with_the_same_seed_are_identical(self):
        runs = []
        for _ in range(2):
            world = World()
            stair_test(world, 20, 42)
            world.run(30.)
            runs.append([plan.person.history for plan in world.plans.values()])
        self.assertEqual(runs[0], runs[1])


def doorway_run(mirrored):
    """Twelve people walk through a 0.9 m doorway; mirrored=True flips the whole layout left to right."""
    flip = (lambda x: 8. - x) if mirrored else (lambda x: x)
    shape = lambda x0, y0, x1, y1: box(min(flip(x0), flip(x1)), y0, max(flip(x0), flip(x1)), y1)
    region = Region(union_all([shape(0, 0, 4, 4), shape(4, 1.2, 4.2, 2.1), shape(4.2, 0, 8, 4)]))
    people = [Person(n, .2, 1.5) for n in range(1, 13)]
    for n, person in enumerate(people):
        region.add(person, (flip(.5 + .7 * (n % 3)), .6 + .8 * (n // 3)), (flip(7.5), 1.65))
    done = region.run(60.)
    return done, sorted(person.arrived_at for person in people)


class MirrorTests(unittest.TestCase):
    def test_a_mirrored_doorway_gives_matching_results(self):
        done, times = doorway_run(False)
        mirrored_done, mirrored_times = doorway_run(True)
        self.assertTrue(done and mirrored_done)
        # a crowd at a door is not mirror-exact in floating point; the tolerance is 5% of the time, 1 s per person
        self.assertLess(abs(times[-1] - mirrored_times[-1]), .05 * times[-1], (times, mirrored_times))
        self.assertLess(max(abs(a - b) for a, b in zip(times, mirrored_times)), 1., (times, mirrored_times))


class QueueReleaseTests(unittest.TestCase):
    def test_a_blocked_queue_starts_moving_when_the_way_opens_and_drains(self):
        region = Region(union_all([box(0, 0, 5, 3), box(5, 1.2, 5.6, 1.8), box(5.6, 0, 8, 3)]))    # a door one body wide
        blocker = Person(99, .225, 1.5)
        region.add(blocker, (5.3, 1.5), (5.3, 1.5))
        region.slots[blocker.id].dormant = True
        queue = [Person(n, .2, 1.5) for n in range(1, 11)]
        for n, person in enumerate(queue):
            region.add(person, (4.4 - .45 * (n % 5), 1.05 + .45 * (n // 5)), (7.5, 1.5))
        for _ in range(round(10 / region.dt)):
            region.step(remove_on_arrival=True)
        self.assertEqual(len(region.slots), 11, "nobody may get past the blocked door")
        front = min(queue, key=lambda p: dist(region.position(p), (5.3, 1.5)))
        before = region.position(front)
        region.remove(blocker)
        for _ in range(round(1. / region.dt)):
            region.step(remove_on_arrival=True)
        self.assertGreater(dist(region.position(front), before), .2)
        self.assertTrue(region.run(60.), f"{len(region.slots)} still queueing")


class CrowdSpeedTests(unittest.TestCase):
    def test_a_walker_in_a_crowd_of_known_density_walks_at_the_speed_the_rule_gives(self):
        # A walker in a narrow lane, with two rows of people standing the whole way beyond a thin wall, so the
        # density around the walker stays high and nobody is in the way.
        region = Region(box(0, 0, 16, 3.).difference(box(0, 1., 15.5, 1.05)), reach=0.)
        line = Mouth((14., 0.), (14., 1.), (-1., 0.), 0., -1)
        walker = Person(1, .2, 1.5)
        region.add(walker, (1., .5), (14., .5), line)
        number = 1
        for y in (1.35, 1.8):
            for i in range(30):
                number += 1
                spot = (.5 + .5 * i, y)
                self.assertTrue(region.try_add(Person(number, .2, 1.5), spot, spot, dormant=True))
        for _ in range(round(2. / region.dt)):
            region.step()
        start, began, rule = region.position(walker)[0], region.time, []
        for _ in range(round(4. / region.dt)):
            here = region.position(walker)
            near = sum(1 for _ in region.sim.agents_in_range(here, DENSITY_RADIUS))
            rule.append(1.5 * crowd_factor(near / (pi * DENSITY_RADIUS ** 2)))
            region.step()
        walked = (region.position(walker)[0] - start) / (region.time - began)
        expected = sum(rule) / len(rule)
        self.assertLess(expected, 1.3, "the crowd must be dense enough to slow anyone")
        self.assertAlmostEqual(walked, expected, delta=.05 * expected)


if __name__ == "__main__":
    unittest.main()
