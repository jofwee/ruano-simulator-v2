# Placeholders and missing inputs

Updated 6 December 2026. Nothing here has been confirmed by the adviser except what is in the thesis paper drafts. Each placeholder is one setting in the code (the file is named), so it can be changed without editing logic. Every study result records which limits and placeholders it used.

## Missing: waiting on the team or adviser (nothing is invented)

| Item | Where it plugs in | What happens without it |
| --- | --- | --- |
| Official evacuation routes for the two static groups (plan.md Q8) | `data/official-routes.json` | The static groups refuse to run (`MissingOfficialRoutes`). |
| Hazard-assessment obstruction data (Q9) | building data, added later | Nothing is blocked beyond the fire closures. |
| FDS input files for the 5 study fires, and about 12 training + 3 check fires | `data/fds-input/`, output in `data/fds/scenario-N/` | The study runner stops (`MissingFireData`). The AI trains on made-up fires and says so. |
| Which exit is the padlocked back exit in scenario 3 | `data/scenarios.json` `locked_exits` | No exit is locked. |
| A stronger computer for the 5 fires, the AI training and the 60 runs | see `SETUP_AND_RUN.md` | The jobs wait. |

## Placeholders I chose (not in the paper)

**Fire and safety** (`ruano/hazard.py`, `Limits`)

| Setting | Value | Source |
| --- | --- | --- |
| Visibility, rooms over 100 m² / smaller rooms | below 10 m / below 5 m | Swedish BBRAD 3 as tabulated by Rosberg (2018). The manuscript names visibility and heat but gives no values (plan.md Q10). |
| Temperature | above 80 °C | same |
| CO | above 2,000 ppm | same |
| Heat radiation | above 2.5 kW/m² | same |
| Height of measurement | 2 m above the floor | provisional |
| CO2 limit (5%) | available, switched off | one source mentions it |
| Closure rule | A closed place stops new entry; people turn back or reroute; people inside leave by an open way. | plan.md 6a (proposed) |
| Fire sample used | the most recent one at or before the simulation time, every 5 s | plan.md 6a |

**People** (`ruano/people.py`, `ruano/response.py`, `ruano/scenarios.py`)

| Setting | Value |
| --- | --- |
| Body width | men 0.45 m, women 0.40 m (Del Prado-Lu 2007, Filipino workers; students' average used for now); clearance 0.05 m (Q4) |
| Male / female | random, 50% each (Q3) |
| Starting positions | in rooms, in proportion to area (Q5); no one in the ten disconnected rooms or the normally empty electrical room |
| First 21% | chosen at random from the seed, start at the alarm (decided) |
| "Meeting" | the same room, or within 10 m on the same floor (heard or seen), of anyone already moving, so the wake-up spreads in a chain (changed 3 Dec 2026; the paper names only the first 21%); instant start (Q7, provisional) |
| People nobody reaches | stay where they are, recorded as non-responders |
| Other start patterns (5 Dec) | "concentrated": rooms on floors 4 and 5 get twice their share of people. "held-out": rooms on the positive-x wing get twice their share; keep it out of all tuning and training. Both factors are made up (`ruano/scenarios.py`, `python -m ruano.run --scenario building --start ...`). |

**Movement** (`ruano/crowd.py`, `ruano/stairs.py`)

| Setting | Value |
| --- | --- |
| Speeds | 1.95 m/s men, 1.79 m/s women; 0.44 m/s along stair slopes; landings at flat speed (Q2, decided) |
| Slowing in crowds | above 0.54 people/m² the speed is multiplied by (1 − 0.266 D) / (1 − 0.266 × 0.54), clamped to [0, 1] (decided in plan.md; constants to verify against the handbook). D is measured as the people within 1.5 m of a person, over the disc's area. On stairs it is not applied within 2 m of an entrance or exit, where the floor's and the stair's people cannot see each other and a slow queue would pile bodies together. |
| Speed changes | speed up at most 1.0 m/s per second, slow down at most 1.5 m/s per second |
| Stair-foot distances | floor keeps 0.5 m clear in front of each exit; stair ends 0.75 m out; handover at 0.6 m (see DESIGN.md) |
| Ledge | the 0.5 m ledge beside the front stairs on floor 2 is treated as not walkable |
| Where people go in the clear-building crowd checks (6 Dec) | each room takes the stair quickest to walk to on its floor, then the exit quickest to walk to from where that stair lets out (`quickest_way` in `ruano/scenarios.py`). It ignores queues, so exit 4 takes 44% of 2,919 people. A stand-in only: the static groups use the official routes (Q8), the dynamic groups use the signs |
| Held at a stair entrance (5 Dec) | after 10 s at a gate with no stair queue, a person within 0.25 m of where their body fits steps in (`GATE_PATIENCE`, `GATE_SIDESTEP` in `ruano/world.py`) |
| Why someone waited (5 Dec) | read once a second from anyone who moved under 0.15 m; "someone in front" means a body within 0.4 m ahead; "at a doorway" means within 1.5 m of a doorway (`ruano/waits.py`). It only records. |

**Guidance** (`ruano/network.py`, `ruano/guidance.py`, `ruano/dqn.py`, `ruano/fast.py`)

| Setting | Value |
| --- | --- |
| Update | every 5 s for the dynamic groups (plan.md section 7) |
| Dijkstra costs | seconds at one reference speed: 1.87 m/s on floors (mean of the two thesis speeds), the plan speed on flights, 3 m of landing; queues are not counted |
| Decision points | the middle of every room, the entrance to each stair, the foot of each stair |
| DQN input | 10 numbers per option (walking time, total time, how much worse than the best, stair load, exit or stair, floor, share inside, time, closed, stair width); one shared network; closed moves masked |
| DQN reward | −(5 s / 1800 s) per interval until everyone is out, minus the share still inside at the cutoff (proposed, plan.md 6b) |
| Fast training mode | crowds as counts; stairs pass 0.67 people per metre of width per second; everyone starts at the alarm |
| Training fires | until the real FDS fires exist: made-up growing circles in non-study rooms (the five study rooms are excluded); the checkpoint says "placeholder, not FDS" |
| Floors up | people cannot walk back up a stair. A person with every way down closed is recorded as stranded. |

**Analysis and limits** (`ruano/analysis.py`, `ruano/study.py`)

| Setting | Value |
| --- | --- |
| Time limit | 30 minutes of simulated time (Q16, provisional; the slowest clear-building run so far is about 9 minutes) |
| EET analysis | two-way ANOVA (strategy × intelligence) with the scenario as a block, α = 0.05; proposed, not approved (Q16, Q17) |
| Route-determination time | the manuscript's independent-samples t-test and the recommended paired t-test, side by side |
| Incomplete runs | reported separately with the people left; no EET is invented; a complete-case claim is not made when groups differ |
| Seeds | seed = 100 × scenario + trial; the four groups share it within a scenario and trial |

## Things that differ from the paper

- The paper's random draw of fires 4 and 5 is fixed to the rooms in `data/scenarios.json` (plan.md section 7).
- The fast training mode and the AI's inputs are my design; the paper only names a DQN.
- Walking back up a stair is not modelled.

## Decided 3 December 2026
- Study runs use the 21/79 response rule. EET is the time the last person who responded got out. People nobody reached (about 23% in a 700-person test) stay where they are and are reported in the `never_responded` column, not timed. A run is "incomplete" only if someone who started is still inside or stranded at the limit. Because the count of non-responders changes EET, always read EET together with `never_responded`. Pass `--response all` for the everyone-at-alarm variant.
