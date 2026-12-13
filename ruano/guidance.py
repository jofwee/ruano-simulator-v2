"""The four groups of the study (plan.md section 7) and how each one chooses a route.

                 static                                  dynamic
    non-ML       official route; Dijkstra when unusable   Dijkstra from the start, every 5 s
    ML           official route; the frozen DQN when      the frozen DQN from the start, every 5 s
                 unusable

All four groups share everything else: the movement engine, body sizes, starting occupants, fire
history, information and exits. A route is *unusable* when a stair or exit on it is closed (plan.md section 7).

The OFFICIAL route assignments are not given yet (plan.md Q8). The static groups therefore need a routes
file, and without one they refuse to run (`MissingOfficialRoutes`). Nothing is invented. Dijkstra and the
DQN groups need no such file.
"""
import json
from dataclasses import dataclass
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
OFFICIAL_ROUTES = DATA / "official-routes.json"


class MissingOfficialRoutes(Exception):
    pass


def official_routes(path=OFFICIAL_ROUTES):
    """{room id: {"stair": stair id or None, "exit": exit number}}, from the team's assignment (plan.md Q8)."""
    path = Path(path)
    if not path.is_file():
        raise MissingOfficialRoutes(
            f"The static groups follow the official evacuation routes, which have not been given yet "
            f"(plan.md Q8). Put them in {path} as {{\"F2-S17\": {{\"stair\": \"front-negative-x\", \"exit\": 1}}, ...}}.")
    return json.loads(path.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Group:
    name: str
    dynamic: bool                 # True: guided from the start. False: follows the official route until it is unusable
    advisor: str                  # "dijkstra" or "dqn"
    placeholder_routes: bool = False   # True only in rehearsals: the static group uses the nearest-stair start, not official routes


GROUPS = {
    "static-dijkstra": Group("static-dijkstra", False, "dijkstra"),
    "static-dqn": Group("static-dqn", False, "dqn"),
    "dynamic-dijkstra": Group("dynamic-dijkstra", True, "dijkstra"),
    "dynamic-dqn": Group("dynamic-dqn", True, "dqn"),
}


class DijkstraAdvisor:
    """Minimum estimated walking time across open connections (plan.md 6b)."""
    name = "dijkstra"
    chooser = None            # the network's default: the cheapest option, ties to the earlier name

    def reset(self):
        pass


def piece_names(pieces):
    return [piece.name for piece in pieces]
