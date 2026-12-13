from ruano.people import Person
from ruano.world import World
def trial(a, b, seconds=60):
    world = World()
    people = [Person(277, .225, 1.95), Person(403, .225, 1.95)]
    world.start(people[0], a, 3, "front-negative-x", 1)
    world.start(people[1], b, 3, "front-negative-x", 1)
    floor = world.floors[3]
    for _ in range(int(seconds / world.dt)):
        world.step()
        if round(world.time / world.dt) % 125 == 0 and world.time < 30:
            s = [floor.slots.get(p.id) for p in people]
            print(f"t={world.time:4.0f}", [ (round(floor.position(p)[0],2), round(floor.position(p)[1],2), f"st={floor.slots[p.id].stalls}", "aside" if floor.slots[p.id].aside_until > floor.time else "-") if p.id in floor.slots else "gone" for p in people])
    return [p.id in floor.slots for p in people]
print("still on floor 3 after 60 s:", trial((-38.82, 10.75), (-38.07, 10.81)))
