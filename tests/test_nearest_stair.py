"""A room's people take the stair that is nearest to WALK to, not the one nearest through the walls.

Seen in the 2,919 replays (6 Dec 2026): everyone in the middle room on floor 2 (F2-S22) went to the
rear-middle stair. It is 6.7 m away in a straight line but 16 s of walking, while the middle-positive-x
stair is 6.7 s of walking. They crossed the front of the middle stairs and covered the people there.
"""
import unittest

from ruano.building import Building
from ruano.network import Network
from ruano.scenarios import building_start
from ruano.world import World

SLACK = .01      # s: rooms that are equally near may go either way


class NearestStairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = World(Building())
        building_start(cls.world, 2919, 42)
        cls.network = Network(cls.world)

    def test_every_room_sends_its_people_to_the_stair_it_is_quickest_to_walk_to(self):
        rooms = {}
        for plan in self.world.plans.values():
            if plan.start_floor > 1:
                rooms.setdefault(plan.room, set()).add((plan.start_floor, plan.stairs[0].name))
        self.assertGreater(len(rooms), 60)
        wrong = []
        for room, choices in rooms.items():
            self.assertEqual(len(choices), 1, f"{room} sends people to more than one stair")
            floor, chosen = next(iter(choices))
            seconds = {p.name: self.network.floor_seconds(floor, f"room {room}", f"gate {p.name}")
                       for p in self.world.pieces if p.upper_floor == floor}
            if seconds[chosen] > min(seconds.values()) + SLACK:
                wrong.append(f"{room}: {chosen} takes {seconds[chosen]:.1f} s, best is {min(seconds, key=seconds.get)} at {min(seconds.values()):.1f} s")
        self.assertEqual(wrong, [])

    def test_everyone_takes_the_exit_that_is_quickest_to_walk_to_from_where_they_come_out(self):
        """From the rear stairs people went to the side exits (about 49 s of walking) with the middle exits
        about 34 s away; the same for 9 of the 37 rooms on floor 1."""
        wrong = set()
        for plan in self.world.plans.values():
            origin = f"arrival {plan.stairs[-1].name}" if plan.stairs else f"room {plan.room}"
            seconds = {number: self.network.floor_seconds(1, origin, f"exit {number}") for number in self.world.exits}
            if seconds[plan.exit_id] > min(seconds.values()) + SLACK:
                wrong.add(f"{origin}: exit {plan.exit_id} takes {seconds[plan.exit_id]:.1f} s, best is {min(seconds, key=seconds.get)} at {min(seconds.values()):.1f} s")
        self.assertEqual(sorted(wrong), [])

    def test_the_middle_room_on_floor_2_does_not_use_the_rear_middle_stair(self):
        stairs = {plan.stairs[0].name for plan in self.world.plans.values() if plan.room == "F2-S22"}
        self.assertEqual(len(stairs), 1)
        self.assertFalse(next(iter(stairs)).startswith("rear-middle"))


if __name__ == "__main__":
    unittest.main()
