# Ruaño Building evacuation simulator (v2)

A fire evacuation simulator for the Fr. Roque Ruaño, O.P. Building, University of Santo Tomas, made for an
undergraduate thesis. It moves up to 2,919 people (75% of the building's 3,892) through the real building, floor by
floor and down the stairs, and compares four ways of guiding them out:

|                    | Dynamic routing          | Static routing (official routes first) |
|--------------------|--------------------------|----------------------------------------|
| **Machine learning**   | AI guidance (Deep Q-learning) | official routes, then AI guidance     |
| **No machine learning** | quickest-route guidance       | official routes, then quickest-route  |

The study runs 5 fire scenarios × 4 groups × 3 trials = **60 runs** and compares the Estimated Evacuation Time (EET)
with a two-way ANOVA, and the route-decision time with a t-test.

- **Movement:** [JuPedSim](https://www.jupedsim.org/) 1.4.2. Every floor and every whole stair is its own region,
  and people are handed over between them.
- **Fire and smoke:** [FDS](https://pages.nist.gov/fds-smv/) (NIST Fire Dynamics Simulator) 6.11.2.
- **Building:** taken from a Blender model that matches the real building 1:1 (`data/building`).
- **Replays:** *Egress*, a small app in your browser that plays the runs back in 2D and 3D (`viewer/`).

## Where things stand

- **Done.** The movement passes with all 2,919 people on seeds 42, 71 and 103, with everyone out in about
  10½ minutes. The fire link, AI training, study runner, statistics and replay app are built and tested.
- **Waiting for data:** the official evacuation routes, the obstructions (bins and other objects), the adviser's
  approval of the placeholder values (`placeholders.md`) and the FDS fire files (`FDS_CHECKLIST.md`).
- **Waiting for a computer:** the fire runs, AI training and the 60 study runs take days, so they go to a stronger
  Windows PC.

See `handover.md` for the full status and the test results.

## Quick start (Windows)

1. Install Python 3.12 and tick "Add python.exe to PATH".
2. Double-click `1-SETUP.bat` (about 10 minutes), then `2-CHECK.bat`.
3. Double-click `6-SHOW-REPLAYS.bat` to open the replay app at http://127.0.0.1:8789/.

To run the heavy jobs, follow **`START_HERE.txt`** (plain steps, no coding) or **`SETUP_AND_RUN.md`** (the same steps
with commands).

**Not in git (too large):**
- the FDS program (`external/`, about 250 MB);
- run results (`runs/`);
- replays (`viewer/replays/`);
- the reference papers, floor plans and `v2.blend` (`reference/`).

Copy them over from the original computer.

## Folders and guides

| Path | What it is |
|---|---|
| `ruano/` | the simulator: building, people, stairs, routing, guidance, fire hazard, AI, study runner, statistics |
| `viewer/` | Egress, the replay app (`python viewer/app.py --port 8789`) |
| `data/` | building data taken from the Blender model, fire scenarios, a small FDS sample |
| `tests/` | the automated checks (`python -m unittest discover -s tests -t .`) |
| `tools/` | setup scripts, fire and study runners, the replay publisher and debugging helpers |
| `1-SETUP.bat` … `6-SHOW-REPLAYS.bat` | double-click shortcuts for each job, in order |
| `START_HERE.txt` | steps for whoever runs the heavy jobs |
| `SETUP_AND_RUN.md` | setup and run details, times and memory |
| `handover.md` | current status, results and open questions |
| `plan.md` | the plan, taken from the thesis manuscript |
| `DESIGN.md` | how the simulator is built and why |
| `placeholders.md` | values that still need the adviser's approval |
| `FDS_CHECKLIST.md` | what the fire files must contain |
