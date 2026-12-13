"""The ML guidance: a DQN in PyTorch (plan.md 6b).

    python -m ruano.dqn train --episodes 400 --out runs/checkpoints/rehearsal    # run again to continue if stopped
    python -m ruano.dqn check --checkpoint runs/checkpoints/rehearsal

What it controls: guidance at decision points. One shared network scores every option (a stair's gate or an
exit) a group of people can walk to from a sign. The input is a row of FEATURES numbers about the option and the
building (fast.py: walking time, total time to an exit, how much worse than the best option, how crowded the
stair is, whether it is an exit, the floor, the share still inside, the time, whether it is closed, the stair's
width). The option with the highest Q is chosen. Closed options are masked and never chosen.

Training objective (proposed in plan.md 6b): every 5 s interval all signs share one reward, a penalty for the
elapsed time until everyone is out, plus (at the cutoff) the share still inside. Q is learned with one-step
bootstrapping along each group of people (their next decision, or the end of the evacuation) and a slowly
updated target network.

Training fires: about 12, in rooms that are NOT study rooms, spread across floors; check fires: about 3 more,
used only to test the trained network. The five study fires are never used here (`STUDY_ROOMS` is excluded).
Until the real FDS fires exist, `training_fires` makes SYNTHETIC ones; a checkpoint records which kind it saw.
"""
import argparse
import hashlib
import json
import os
import random
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn

from .building import read
from .fast import FEATURES, HORIZON, STAIR_FLOW, FastSim, dijkstra_chooser
from .hazard import UPDATE_EVERY, SyntheticFire, for_world
from .network import NO_ROUTE, Network
from .scenarios import _allocate

ROOT = Path(__file__).resolve().parent.parent
CHECKPOINTS = ROOT / "runs" / "checkpoints"
GAMMA = .99
LEARNING_RATE = 1e-3
BATCH = 256
UPDATES_PER_EPISODE = 40
TARGET_EVERY = 5               # episodes
EPSILON = (1., .05)            # from, to (linearly over the first 70% of the episodes)
TRAINING_FIRES, CHECK_FIRES = 12, 3
SAVE_EVERY = 10                # episodes between saves of the unfinished training
STATE_FILE = "training-state.pt"
STUDY_ROOMS = {"F2-S17", "F3-S19", "F1-S26", "F1-S21", "F3-S27", "F4-S09", "F5-S03"}    # the five study fires' rooms


class QNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.net = nn.Sequential(nn.Linear(FEATURES, 64), nn.ReLU(), nn.Linear(64, 64), nn.ReLU(), nn.Linear(64, 1))

    def forward(self, x):
        return self.net(x).squeeze(-1)


# ----- fires and populations ---------------------------------------------------------------------------------
def population(world, count):
    audit = {row["space_id"]: row for row in read("route-audit", world.building.folder)["spaces"]}
    rooms = [audit[r["space_id"]] for r in read("starting-spaces", world.building.folder)["spaces"] if r["status"] == "eligible_development_start"]
    counts = _allocate(count, [row["sampled_area_m2"] for row in rooms])
    return {row["space_id"]: n for row, n in zip(rooms, counts)}


def training_fires(world, kind, number, seed):
    """`number` made-up fires in rooms that are not study rooms, spread across floors and wings (placeholder
    for the FDS training and check fires)."""
    rng = random.Random(f"fires-{kind}-{seed}")
    audit = [row for row in read("route-audit", world.building.folder)["spaces"] if row["space_id"] not in STUDY_ROOMS]
    fires = []
    floors = [1, 2, 3, 4, 5]
    for i in range(number):
        floor = floors[i % len(floors)]
        row = rng.choice([r for r in audit if r["floor"] == floor])
        x, y = row["seed_xy_m"]
        fires.append(for_world(world, SyntheticFire, floor=floor, x=x, y=y, start_radius=rng.uniform(2., 4.),
                               growth_m_per_s=rng.uniform(.02, .08)))
    return fires


def fds_fires(world, folder):
    """The real FDS fires: every sub-folder of `folder` is one fire's FDS output."""
    from .hazard import FdsFire, MissingFireData
    folder = Path(folder)
    found = sorted(p for p in folder.glob("*") if p.is_dir()) if folder.is_dir() else []
    if not found:
        raise MissingFireData(f"no FDS fires in {folder}: put one folder of FDS output per fire there")
    return [for_world(world, FdsFire, p) for p in found]


def fast_world(world, count=2919, hazard=None, people=None):
    network = Network(world)
    capacity = {piece.name: STAIR_FLOW * piece.upper.width for piece in world.pieces}
    return FastSim(network, people or population(world, count), capacity, hazard)


# ----- choosing ----------------------------------------------------------------------------------------------
def score_options(net, rows):
    with torch.no_grad():
        return net(torch.tensor(rows, dtype=torch.float32)).numpy()


class DQNAdvisor:
    """A frozen network. `chooser(floor, node, options)` is what the full simulation calls; `fast_chooser` is
    for the fast mode. Both return the open option with the highest Q (ties go to the earlier name)."""
    name = "dqn"

    def __init__(self, net, info):
        self.net, self.info = net.eval(), info
        self.context = None                   # set by the full simulation: something with `load`, `inside`, `total`, `time`, ...
        self.guesses = 0

    @classmethod
    def load(cls, path):
        path = Path(path)
        info = json.loads((path / "checkpoint.json").read_text(encoding="utf-8"))
        net = QNet()
        net.load_state_dict(torch.load(path / "weights.pt", map_location="cpu", weights_only=True))
        if hashlib.sha256((path / "weights.pt").read_bytes()).hexdigest() != info["weights_sha256"]:
            raise ValueError("the checkpoint's weights do not match its record (it was changed after it was frozen)")
        return cls(net, info)

    def pick(self, sim, floor, node, options):
        open_options = [o for o in options if not o.closed and o.cost < NO_ROUTE]
        if not open_options:
            return None
        best = min(o.cost for o in open_options)
        rows = sim.option_features(floor, node, open_options, best)
        scores = score_options(self.net, rows)
        order = sorted(range(len(open_options)), key=lambda i: (-round(float(scores[i]), 6), str(open_options[i].key)))
        return open_options[order[0]]

    def fast_chooser(self, sim, floor, node, options):
        return self.pick(sim, floor, node, options)

    def chooser(self, floor, node, options):
        return self.pick(self.context, floor, node, options)


# ----- training ----------------------------------------------------------------------------------------------
def collect(sim, net, epsilon, rng):
    """Run one evacuation and return its transitions: (features, reward, next feature rows or None, weight)."""
    chains = {}
    step_rewards = []
    log = []

    def chooser(s, floor, node, options):
        open_options = [o for o in options if not o.closed and o.cost < NO_ROUTE]
        if not open_options:
            return None
        best = min(o.cost for o in open_options)
        rows = s.option_features(floor, node, open_options, best)
        pick = rng.randrange(len(open_options)) if rng.random() < epsilon else int(np.argmax(score_options(net, rows)))
        log.append((rows, pick))
        return open_options[pick]

    done = False
    while not done:
        log.clear()
        decisions, done = sim.step(chooser)
        # every step costs time until everyone is out (plan.md 6b); the share still inside is charged at the cutoff
        reward = -UPDATE_EVERY / HORIZON
        if done and sim.inside > 1e-6:
            reward -= sim.inside / sim.total
        step_rewards.append(reward)
        for (floor, node, options, index, choice, count, chain), (rows, pick) in zip(decisions, log):
            chains.setdefault(chain, []).append((sim.step_no - 1, rows, pick, count))
    prefix = np.concatenate([[0.], np.cumsum(step_rewards)])
    transitions = []
    for chain, items in chains.items():
        for k, (step, rows, pick, count) in enumerate(items):
            if k + 1 < len(items):
                next_step, next_rows = items[k + 1][0], items[k + 1][1]
                reward = sum(step_rewards[j] * GAMMA ** (j - step) for j in range(step, next_step))
                transitions.append((rows[pick], reward, next_rows, count, GAMMA ** (next_step - step)))
            else:                                                      # their last decision: reward until the end
                reward = sum(step_rewards[j] * GAMMA ** (j - step) for j in range(step, len(step_rewards)))
                transitions.append((rows[pick], reward, None, count, 0.))
    return transitions, (sim.finished_at, sim.inside)


def train(episodes=400, count=2919, seed=0, out=None, fire_kind="synthetic", log=print, fires_dir=None,
          save_every=SAVE_EVERY, stop_at=None):
    """Train and freeze a network. With `out`, the unfinished training is saved there every `save_every`
    episodes, and calling this again with the same settings continues it, ending exactly as if it had never
    stopped. `stop_at` stops after that many episodes (saved, not frozen) and returns (None, None)."""
    from .world import World
    world = World()
    rng = random.Random(seed)
    torch.manual_seed(seed)
    if fires_dir:                                                  # the real FDS fires: <fires_dir>/train/* and <fires_dir>/check/*
        fires, checks, fire_kind = fds_fires(world, Path(fires_dir) / "train"), fds_fires(world, Path(fires_dir) / "check"), "FDS"
    else:
        fires = training_fires(world, "train", TRAINING_FIRES, seed)
        checks = training_fires(world, "check", CHECK_FIRES, seed)
    net, target = QNet(), QNet()
    target.load_state_dict(net.state_dict())
    optimiser = torch.optim.Adam(net.parameters(), lr=LEARNING_RATE)
    buffer = []
    people = population(world, count)
    sim = fast_world(world, count, None, people)
    started = time.time()
    history = []
    first = 0
    state_path = Path(out) / STATE_FILE if out else None
    settings = {"episodes": episodes, "count": count, "seed": seed, "fire_kind": fire_kind,
                "fires": [f.description for f in (*fires, *checks)], "geometry_sha256": world.building.source_sha256}
    if state_path and state_path.is_file():
        saved = torch.load(state_path, map_location="cpu", weights_only=False)          # our own file
        if saved["settings"] != settings:
            raise ValueError(f"{state_path} holds a training with other settings (episodes, people, seed, fires or building). "
                             "Run with the same settings to continue it, or choose another --out folder.")
        net.load_state_dict(saved["net"])
        target.load_state_dict(saved["target"])
        optimiser.load_state_dict(saved["optimiser"])
        rng.setstate(saved["rng"])
        torch.set_rng_state(saved["torch_rng"])
        buffer, history, first = saved["buffer"], saved["history"], saved["next_episode"]
        log(f"continuing from episode {first} of {episodes}")
    for episode in range(first, episodes):
        epsilon = EPSILON[0] + (EPSILON[1] - EPSILON[0]) * min(1., episode / (.7 * episodes))
        sim.hazard = fires[episode % len(fires)]
        sim.reset()
        transitions, (finished, left) = collect(sim, net, epsilon, rng)
        buffer.extend(transitions)
        buffer = buffer[-60000:]
        loss = None
        if len(buffer) >= BATCH:
            for _ in range(UPDATES_PER_EPISODE):
                batch = rng.sample(buffer, BATCH)
                x = torch.tensor(np.array([b[0] for b in batch]), dtype=torch.float32)
                reward = torch.tensor([b[1] for b in batch], dtype=torch.float32)
                weight = torch.tensor([b[3] for b in batch], dtype=torch.float32)
                weight = weight / weight.mean()
                discount = torch.tensor([b[4] for b in batch], dtype=torch.float32)
                with torch.no_grad():
                    following = torch.zeros(len(batch))
                    for i, b in enumerate(batch):
                        if b[2] is not None:
                            following[i] = target(torch.tensor(np.array(b[2]), dtype=torch.float32)).max()
                    goal = reward + discount * following
                loss = (weight * nn.functional.smooth_l1_loss(net(x), goal, reduction="none")).mean()
                optimiser.zero_grad()
                loss.backward()
                optimiser.step()
        if episode % TARGET_EVERY == 0:
            target.load_state_dict(net.state_dict())
        history.append({"episode": episode, "epsilon": round(epsilon, 3), "finished_s": finished, "left": round(left, 1),
                        "loss": None if loss is None else float(loss.detach())})
        if episode % 20 == 0:
            log(f"episode {episode}: finished {finished} s, left {left:.0f}, loss {None if loss is None else round(float(loss.detach()), 4)}, {time.time() - started:.0f}s")
        done = episode + 1
        if state_path and done < episodes and (done % save_every == 0 or done == stop_at):
            state_path.parent.mkdir(parents=True, exist_ok=True)
            fresh = state_path.with_suffix(".new")                 # replaced in one go: a power cut cannot leave half a file
            torch.save({"settings": settings, "next_episode": done, "net": net.state_dict(), "target": target.state_dict(),
                        "optimiser": optimiser.state_dict(), "rng": rng.getstate(), "torch_rng": torch.get_rng_state(),
                        "buffer": buffer, "history": history}, fresh)
            os.replace(fresh, state_path)
        if done == stop_at and done < episodes:
            return None, None
    result = compare(world, DQNAdvisor(net, {}), checks, count)
    info = {"fire_kind": fire_kind if fire_kind == "FDS" else fire_kind + " (placeholder, not FDS)", "training_fires": [f.description for f in fires],
            "check_fires": [f.description for f in checks], "study_rooms_excluded": sorted(STUDY_ROOMS), "episodes": episodes,
            "seed": seed, "people": count, "features": FEATURES, "gamma": GAMMA, "check_results": result,
            "geometry_sha256": world.building.source_sha256, "network": "MLP 10-64-64-1",
            "reward": "-(5 s / 1800 s) per interval until everyone is out, minus the share still inside at the cutoff",
            "history_tail": history[-20:]}
    if out:
        save(net, info, out)
        state_path.unlink(missing_ok=True)
    return net, info


def compare(world, advisor, fires, count=2919):
    """Finish time with the network and with Dijkstra on the same fires (fast mode)."""
    sim = fast_world(world, count)
    out = []
    for fire in fires:
        sim.hazard = fire
        sim.reset()
        mine = sim.run(advisor.fast_chooser)
        sim.reset()
        base = sim.run(dijkstra_chooser)
        out.append({"fire": fire.description, "dqn_finish_s": mine[0], "dqn_left": round(mine[1], 1),
                    "dijkstra_finish_s": base[0], "dijkstra_left": round(base[1], 1)})
    return out


def save(net, info, folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    torch.save(net.state_dict(), folder / "weights.pt")
    info = {**info, "weights_sha256": hashlib.sha256((folder / "weights.pt").read_bytes()).hexdigest(),
            "checkpoint_id": folder.name, "frozen": True}
    (folder / "checkpoint.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    return info


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    t = sub.add_parser("train")
    t.add_argument("--episodes", type=int, default=400)
    t.add_argument("--count", type=int, default=2919)
    t.add_argument("--seed", type=int, default=0)
    t.add_argument("--out", default=str(CHECKPOINTS / "rehearsal"))
    t.add_argument("--fires-dir", help="folder with train/ and check/ sub-folders of real FDS output (default: made-up fires)")
    t.add_argument("--threads", type=int, default=0, help="processor cores the training may use (default: PyTorch decides)")
    c = sub.add_parser("check")
    c.add_argument("--checkpoint", required=True)
    c.add_argument("--count", type=int, default=2919)
    c.add_argument("--fires-dir")
    args = parser.parse_args(argv)
    if args.command == "train":
        if args.threads > 0:
            torch.set_num_threads(args.threads)
        _, info = train(args.episodes, args.count, args.seed, args.out, fires_dir=args.fires_dir)
        print(json.dumps(info["check_results"], indent=2))
    else:
        from .world import World
        world = World()
        advisor = DQNAdvisor.load(args.checkpoint)
        print(json.dumps(compare(world, advisor, fds_fires(world, Path(args.fires_dir) / "check") if args.fires_dir
                                   else training_fires(world, "check", CHECK_FIRES, advisor.info["seed"]), args.count), indent=2))


if __name__ == "__main__":
    main()
