"""Someone squeezed against the side wall of a stair entrance must still get in.
Found 5 Dec 2026 by the full crowd: 2,919 people, seed 42. Three floor-5 people stood at the rear-middle stair for
18 minutes. The front one had crossed the entrance line with turned shoulders, so close to the side wall that the
body overlapped it. Having "arrived" they were no longer checked for being stuck, and could not move."""
import unittest

from ruano.people import Person
from ruano.world import World

# (spot, shoulders turned to, target) of the two who stood at the entrance, as recorded in the run
PRESSED = {2827: ((5.3063, -4.3308), .12, (5.195, -4.55)), 2825: ((5.0498, -4.4632), .1688, (5.195, -4.55))}


def pressed(world, person_id):
    spot, radius, target = PRESSED[person_id]
    floor = world.floors[5]
    person = Person(person_id, .1, 1.95)                      # added small, because a full body does not fit there
    world.start(person, spot, 5, "rear-middle", 4)
    person.radius = .225                                      # their real size, with the shoulders turned as in the run
    slot = floor.slots[person.id]
    slot.full_radius = .225
    agent = floor.sim.agent(slot.agent)
    agent.model.radius, agent.model.range_geometry_repulsion, agent.target = radius, .005, target
    return person


class PressedAtTheEntranceTests(unittest.TestCase):
    def test_people_pressed_against_the_wall_beside_the_entrance_get_into_the_stair(self):
        for who in ((2827,), (2825,), (2827, 2825)):
            with self.subTest(who=who):
                world = World()
                people = [pressed(world, person_id) for person_id in who]
                for _ in range(round(60 / world.dt)):
                    world.step()
                self.assertEqual([person.id for person in people if not world.plans[person.id].stage], [])


if __name__ == "__main__":
    unittest.main()
