"""Numbers that show whether a crowd run was healthy, beyond "everyone arrived"."""
from math import dist

STALL_DISTANCE = .15    # a person who has not moved this far has made no progress


def longest_stall(history):
    """The longest time (s) one person went without moving STALL_DISTANCE.

    `history` is a list of (time, x, y, z, place). Someone still standing at the end counts
    up to their last recorded time.
    """
    longest, anchor = 0., history[0]
    for sample in history[1:]:
        if dist(sample[1:3], anchor[1:3]) >= STALL_DISTANCE:
            anchor = sample
        longest = max(longest, sample[0] - anchor[0])
    return longest


def summary(people, squeezed=()):
    """Arrivals, the worst stall and how many people had to turn their shoulders."""
    people = list(people)
    arrived = [p.arrived_at for p in people if p.arrived_at is not None]
    stalls = {p.id: longest_stall(p.moving_history()) for p in people if len(p.moving_history()) > 1}
    return {
        "people": len(people),
        "arrived": len(arrived),
        "last_arrival_s": max(arrived) if arrived else None,
        "longest_stall_s": max(stalls.values(), default=0.),
        "stalled_over_15s": sum(1 for s in stalls.values() if s > 15.),
        "turned_shoulders": len(set(squeezed)),
    }


def stall_episodes(person, minimum=15.):
    """Every time this person stood still for at least `minimum` seconds: (seconds, start, x, y, place)."""
    history = person.moving_history()
    if not history:
        return []
    episodes, anchor = [], history[0]
    last_time = anchor[0]
    for sample in history[1:]:
        if dist(sample[1:3], anchor[1:3]) >= STALL_DISTANCE:
            if last_time - anchor[0] >= minimum:
                episodes.append((last_time - anchor[0], anchor[0], anchor[1], anchor[2], anchor[4]))
            anchor = sample
        last_time = sample[0]
    if last_time - anchor[0] >= minimum:
        episodes.append((last_time - anchor[0], anchor[0], anchor[1], anchor[2], anchor[4]))
    return episodes
