import unittest
from random import Random

from ruano.crowd import Region
from ruano.metrics import summary
from ruano.people import Person, thesis_person
from tests.layouts import room_with_door, spread_people


def evacuate(count, seed, door_w=.875, limit=240.):
    area, bounds, _, goal = room_with_door(door_w=door_w)
    region = Region(area)
    rng = Random(seed)
    people = []
    for i, point in enumerate(spread_people(count, bounds, seed), start=1):
        people.append(thesis_person(i, rng.random()))
        region.add(people[-1], point, goal)
    region.run(limit)
    return region, summary(people, region.squeezed)


class DoorTests(unittest.TestCase):
    def test_two_people_pass_a_door_one_after_another(self):
        # The old project jammed here: two bodies side by side, both aiming at the door centre.
        area, _, door, goal = room_with_door()
        region = Region(area)
        people = [Person(1, .2, 1.5), Person(2, .225, 1.5)]      # 0.40 m and 0.45 m wide
        region.add(people[0], (door[0] - .2, 1.2), goal)
        region.add(people[1], (door[0] + .25, 1.2), goal)
        self.assertTrue(region.run(60.), summary(people))
        result = summary(people)
        self.assertEqual(result["arrived"], 2)
        self.assertLess(result["longest_stall_s"], 5.)

    def test_one_person_passes_a_door_beside_a_wall(self):
        area, _, door, goal = room_with_door()
        region = Region(area)
        person = Person(1, .225, 1.5)
        region.add(person, (door[0] + .35, .3), goal)
        self.assertTrue(region.run(60.), summary([person]))


class RoomEvacuationTests(unittest.TestCase):
    def test_54_people_leave_a_room_through_one_door(self):
        # 54 is the crowd of one classroom in the 750-person test.
        for seed in (42, 71, 103, 7, 11, 19, 23, 29, 31, 37):
            with self.subTest(seed=seed):
                region, result = evacuate(54, seed)
                self.assertEqual(result["arrived"], 54, result)
                self.assertLess(result["longest_stall_s"], 15., result)


if __name__ == "__main__":
    unittest.main()
