"""A person who travels through the building. Regions only borrow them."""
from dataclasses import dataclass, field


@dataclass
class Person:
    id: int
    radius: float                  # half the shoulder width, m
    speed: float                  # flat walking speed, m/s
    history: list = field(default_factory=list)    # (time, x, y, z, place)
    arrived_at: float = None       # when they passed the exit
    started_at: float = 0.         # when they began to respond to the alarm

    def moving_history(self):
        """The samples from when they began to walk (waiting for the alarm to reach them is not a stall)."""
        return [h for h in self.history if h[0] >= self.started_at - 1e-9]

    @property
    def width(self):
        return 2 * self.radius


def thesis_person(person_id, draw):
    """Men are 0.45 m wide and walk 1.95 m/s; women 0.40 m and 1.79 m/s (thesis values).

    `draw` is a random number in [0, 1): below 0.5 is a man.
    """
    return Person(person_id, .225, 1.95) if draw < .5 else Person(person_id, .2, 1.79)
