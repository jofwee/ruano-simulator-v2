# Ruaño evacuation simulator, version 2

Started 2 December 2026. A clean rewrite of the movement code. The old project, [ruano-simulator](../ruano-simulator/), is frozen and kept as a reference. Thesis scope and decisions stay in [plan.md](plan.md).

## Decisions (confirmed by the user, 2 December 2026)

1. **The Blender file is 1:1 with the real building.** It is never edited. The only exceptions are the corrections in `data/building/v2-navigation-corrections.json`, each with provenance.
2. **Building data is reused.** The files in `data/building/` come from the old project and were checked against `v2.blend` (same source hash). The movement code, stair handling, tests and viewer are rewritten.
3. **Stairs are one piece per whole stair.** Each stair (all flights and landings between two floors) is one JuPedSim simulation. Floors are separate simulations. They join only at the stair entrances.
4. **JuPedSim 1.4.2, Collision Free Speed Model V2.** JuPedSim computes every walking step. Our code only routes, joins pieces and records.

## What the old project taught us (each one cost days)

| Lesson | Rule for v2 |
| --- | --- |
| Most jams came from the building data, not the crowd. | Audit the walkable map before any crowd run. List narrow gaps, slivers, overlaps. |
| A 0.875 m door became 0.825 m after a 2.5 cm wall inset. Two bodies that fit the real door did not fit the simulated one. | Simulated walls sit at the measured boundary. Any inset is only for route planning. |
| The router put a waypoint at the exact centre of a door. Two people side by side each waited for the other. | A waypoint counts as reached within a body radius. Drop waypoints closer than 0.25 m together. |
| JuPedSim freezes a body that overlaps a wall or touches a body it cannot pass. | A stalled, squeezed walker shrinks its radius a little at a time (at most 25%) and its wall-repulsion margin, then recovers. Count and report every case. |
| Cutting flights in the middle with handoffs caused overlaps and long queues. | Pieces join only at entrances. A walker enters only when the entrance has room for a whole body. |
| A thin 0.5 m ledge of floor inside a stair footprint trapped people. | Floor inside a stair footprint that is narrower than 0.6 m is not walkable. The list is printed and saved with every run. |
| Full 750-person runs took 7 minutes and showed only "N arrived". | Small, fast tests first. Report people who stand still, not only arrivals. |
| One seed hides instability. Results swung from 644 to 750 of 750 after tiny changes. | Every result is judged on at least three seeds. |

## Layers

```
data/building/*.json  ->  ruano/building.py   load and hash-check the building data
                          ruano/audit.py      find slivers, narrow gaps, overlaps (reports, never edits)
                          ruano/stairs.py     one walkable piece per whole stair
                          ruano/floors.py     one walkable region per floor
                          ruano/routing.py    waypoints and detours
                          ruano/crowd.py      JuPedSim wrapper, entrances, squeeze handling
                          ruano/run.py        command line, seeds, result files
                          ruano/metrics.py    arrivals, stalled people, waits, gaps
```

The research layers (3 Dec 2026), each with tests:

```
                          ruano/response.py   the 21/79 alarm rule: who starts when, who is never reached
                          ruano/hazard.py     fire data (FDS slices or a made-up fire), the unsafe-to-pass limits, closed ground
                          ruano/network.py    the building as signs, stair gates and exits; free-flow costs; Dijkstra
                          ruano/guidance.py   the four groups; the official-routes loader (refuses to invent routes)
                          ruano/fast.py       the fast mode: crowds as counts, for training
                          ruano/dqn.py        the DQN, its training, frozen checkpoints
                          ruano/observe.py    crowding flags, stair occupancy ratio, flow per stair
                          ruano/study.py      the 60-run runner (resume, workers), trial rows
                          ruano/analysis.py   tables, two-way ANOVA, route-time tests, incomplete-run handling
                          ruano/validate.py   response, individual and time-limit checks
                          ruano/preflight.py  checks a computer before the long jobs
```

How a fire acts on people: every 5 s the world reads the fire, finds the closed ground on each floor (1 m squares), the stair pieces and exits that are unsafe, and tells each floor's router to route around the closed ground. People already inside closed ground still get a route out. Dynamic groups are then guided from the nearest sign; static groups keep their route until it uses something closed (then they take the group's guidance). People cannot walk back up a stair, so someone with every way down closed is recorded as stranded. Placeholders are listed in [placeholders.md](placeholders.md).

Result files keep the old replay format, so the existing viewer still opens them until a new viewer exists.

## Milestones and "done when"

| # | Build | Done when | Status (2 Dec 2026) |
| --- | --- | --- | --- |
| M0 | Project, data, tests, audit report | The audit lists every narrow passage on floors 1-3. Tests run from a clean checkout. | **Done.** Only two ledges found, both on floor 2 beside the front stairs. |
| M1 | One floor with JuPedSim | Two people pass a 0.875 m door. 54 people leave a room through one door. | **Done.** 30 of 30 seeds. |
| M2 | One whole stair | 108 people use one stair from two floors, on three seeds. | **Done.** 35 of 35 runs (7 stairs x 5 seeds), last arrival 116-152 s. |
| M3 | All seven stairs, 350 people | 350/350 on seeds 42, 71, 103. | **Done.** Last arrival about 115 s. |
| M4 | 750 people | 750/750 on at least three seeds, nobody stuck for good. | **Done** on seeds 42, 71, 103 (205 s, 308 s, 165 s). Seed 71 has a 207 s wait (a real crowd at the middle stair). |
| M5 | 1,000, then 2,919 | Same rule. Runtime and memory recorded. | **Done.** 1,000: 1000/1000 on three seeds (204-208 s). 2,919: 2919/2919 on three seeds (517-520 s). About 45 minutes of computer time for one 2,919-person run. Memory not yet recorded. **Reopened and passed again 4 Dec 2026** (current code, after two stuck-for-good fixes): 750/750 on seeds 42, 71, 103 (184, 185, 185 s); 1,000/1,000 (225, 226, 225 s, 5 Dec); 2919/2919 on seeds 42, 71, 103 (601, 606, 598 s). One run peaks near 1.9 GB and takes 1.5 to 2 hours on the development laptop. **Passed again 6 Dec 2026** on the current code (rules 7, 13, 15 and apart.py): 750 (188, 188, 189 s; also at half the time step), 1,000 (231, 233, 232 s) and 2,919 (620, 615, 619 s), everyone out on seeds 42, 71, 103; peak 2.2 GB. **Passed again 6 Dec 2026 (evening)** after rule 16 (walking-time start): 750 (190, 188, 190 s; half step 188, 187, 188 s), 1,000 (240, 239, 239 s) and 2,919 (632, 631, 618 s), everyone out on seeds 42, 71, 103; peak 1.9 GB, 2.0 to 2.7 hours per 2,919 run. |

Changes from the first plan:
- "Nobody stalled for more than 15 s while the entrance was clear" was not testable, because people queueing for a stair stand still legitimately. The rule used is: **everyone arrives, nobody stalls for good, and the longest waits are listed in every result so they can be explained.**
- The floor regions use only the flights that meet a floor (not the whole stair footprint), because floors are real floor above the lower parts of a stair.

## Jam rules that are in the code (each has a test that fails without it)

1. **Replan when pushed off the route** (routing.py). A crowd shoves people sideways, and a straight line to the goal may then run through a wall.
2. **Reach a waypoint within a body radius; drop waypoints closer than 0.25 m** (routing.py).
3. **Turn the shoulders** (crowd.py). A stalled, squeezed person shrinks up to 25%, then recovers.
4. **Step aside in a stand-off** (crowd.py). Two people heading toward each other for the same point, both stalled: the one with the higher id steps back 0.5 m for 1.5 s. A queue is not a stand-off, because the person ahead walks away.
5. **Entrance counts as reached anywhere along its line** (world.py). Not at one assigned lane point, which a row of bodies can block.
6. **Floor ledges 0.3-0.6 m thick inside a stair footprint are closed** (floors.py), and listed in every result.

## Handing people between a floor and a stair (2 Dec 2026)

Floors and stairs are separate simulations that cannot see each other, so where they meet needs rules. Each has a test.

**Keeping bodies apart across the two (apart.py, 5 Dec 2026, user's choice: as realistic as possible).** Near a stair's entrances each step looks across: someone with a body of the other simulation in their way walks no faster than the free gap divided by the 0.55 s time gap (the movement model's own rule for a neighbour ahead), and a floor person nearly stopped for 0.5 s steps back 0.4 m. Nobody is held longer than 3 s (9 s to step out of a stair), so two crowds cannot lock each other. In the 108-person stair test (seeds 42, 71, 103) overlaps of more than a third of the body sizes fell from 18 moments to 0, more than 15% from 323 to 7, and more than 5% from 659 to 21. All 108 get out in 144-148 s (about 141-147 s before). Light touches remain.

7. **Speed changes gradually, except at the edge of a flight** (crowd.py). People keep their speed when they change simulation, and speed up at 1.0 m/s², slow down at 1.5 m/s² (starting off, and in crowds). Flights are walked at 0.44 m/s, landings at flat speed (plan.md Q2). Stepping onto or off a flight, the speed for the new ground applies at once (5 Dec 2026, user's choice): with a gradual change there, whole walks were up to 8% shorter than the hand sum the manuscript's speed check asks for (pp. 60-61).
8. **Going into a stair, a person keeps their exact place.** The stair simulation also covers a strip of floor outside each upper entrance; people join it at a gate line 0.65 m outside the entrance. The strips are slightly narrower than the entrance, so they are no shortcut to the neighbouring flights (a floor strip is a level above them).
9. **The first 0.35 m of floor in front of each entrance belongs to the stair simulation** (floors.py: keep-out). A floor walker can never stand where a stair walker is.
10. **Coming out of a stair, a person walks to a mark 0.6 m outside the exit (aiming 0.12 m past it, counted as reached within 0.22 m) and steps onto the floor at that mark when the floor has room.** The floor keeps 0.5 m clear in front of each exit (`LOWER_KEEP_OUT`). The stair simulation ends 0.75 m outside the exit so its bodies never reach the floor's.
11. **A body left behind stays as a standing body** on the floor until its owner has walked 0.5 m into the stair (world.py holds), so the person behind does not walk into the place they have just left. A person also waits on the floor while the stair has a queue within 0.9 m of where they would stand.
12. **Crossing a hand-over line counts as reaching it** (stairs.py `through`), and people aim for the nearest point on it, not a lane chosen in advance.
13. **Swapped aims are a stand-off** (crowd.py): two people who each aim for the other's spot, two checks in a row, are handled by the existing step-aside rule even though they keep moving. Also, two heading at each other who have both been stalled for 12 s are a stand-off even when their aim points are more than 0.8 m apart: at a wall corner on floor 2 two people aimed 0.86 m apart, each past the other, and stood for good (half time step check, 750 people, seeds 42 and 71; the two alone also stick at 0.04 s, `tests/test_standoff.py`, 5 Dec 2026).
14. **A body pressed into a wall may turn further sideways** (crowd.py). A crowd can push squeezed bodies into a wall and into each other; JuPedSim then gives a touching pair no speed, ever (three people stood at a stair foot for 1,000 s, 2,919 people, seed 103). Someone stalled for 30 s whose body overlaps a wall shrinks to clear it, down to 0.12 m radius, and recovers once clear. A shrunk person still aims for a point on a gate where their *whole* body fits: aiming by the small body took two people (seed 103, after this rule) to the very end of a gate, where the stair, which takes people only where a whole body fits, never took them.
15. **Held at a gate, a short sidestep** (world.py, 5 Dec 2026). Someone who has stood at a stair's gate for 10 s, with no stair queue in the way, within 0.25 m of where their full body fits in the stair, steps in there. Found with 2,919 people, seed 42: a person with turned shoulders had crossed the entrance line right beside the side wall with the body overlapping it; "arrived" people are not checked for being stuck, JuPedSim gave the body no speed, and it and the two behind stood for 18 minutes (`tests/test_entrance.py`). This is the one case where a person is moved up to 0.25 m at a hand-over.
16. **The crowd-check start uses walking time, not straight-line distance** (scenarios.py `quickest_way`, 6 Dec 2026). Found in the 2,919 replays: the 94 people of the middle room on floor 2 (F2-S22) went to the rear-middle stair across the front of the middle stairs (6.7 s of walking to a middle stair, 16 s to rear-middle), and people from the rear stairs went to the side exits (about 49 s) with the middle exits about 34 s away. Each room now takes the stair quickest to walk to around the walls, then the exit quickest to walk to from where that stair lets out (`tests/test_nearest_stair.py`). It changed 7 of 92 rooms on floors 2 to 5 and 9 of 37 on floor 1. It ignores queues, so exit 4 takes 44% of 2,919 people and the rear-middle stair queues for 5 to 6.6 minutes. It is not the thesis routing: the official routes (Q8) replace it for the static groups and the signs for the dynamic groups.

Measured on the 750-person runs (seeds 42, 71, 103): pairs of bodies closer than 80% of their summed radii fell from about 900 to about 110-150 per run, mostly people on neighbouring flights of one stair (a 2 cm wall apart in plan view).

**Why people wait (waits.py, 5 Dec 2026).** Once a second, anyone who has moved less than 0.15 m gets one cause (queue for a stair, queue at a doorway, queue on a stair, waiting to leave a stair, giving way at a stair doorway, stepping aside, blocked by people ahead, crowd slowdown, against a wall, closed in, or "no cause found"). Results give the total person-seconds per cause (`wait_causes_person_s`) and a cause for each of the longest stalls. It only looks; a test checks that every position is the same with it switched off.

**Stair-foot settings (chosen 2 Dec 2026).** A floor and a stair cannot see each other, so bodies at an exit either overlap a little or one of them steps. Settings tried (floor keep-out / stair end / hand-over mark): 0.35 / 0.43 / 0.12 stepped up to 0.7 m (median 1.8 times walking speed, up to 4.6); 0.6 / 0.95 / 0.8 was smooth but bodies could overlap by 56%; 0.8 / 0.95 / 0.8 had no overlap but a 1.55 times step. Chosen: **0.5 / 0.75 / 0.6**: median step 1.18 times walking speed, deepest overlap in the 108-person test 72% of the summed radii (a brush, not a body inside another). The test allows brushes (pairs no closer than 65% of the summed radii) and forbids anything deeper.

**Exit aim.** Someone aiming exactly at the exit mark slows to a crawl just short of it (a person on seed 103 waited 207 s 0.13 m from a mark that counted from 0.12 m). They now aim 0.12 m past the mark and the mark counts from 0.22 m.

**Guidance stability (3 Dec 2026).** An advisor that re-scores every 5 s can make people zigzag (the DQN group once made 7,839 reroutes and 2,771 returns to an earlier route in 700 people). Guidance may change a route only if: the last reroute was 30 s ago or more (`REROUTE_COOLDOWN`); the person is farther than 6 m from the next stair's entrance (`COMMIT_DISTANCE`); and they have changed their mind because of guidance fewer than 2 times (`MAX_GUIDANCE_REROUTES`). A closure overrides all three. `cycles` in the results counts returns to a route the person had left. While a stair's queue reaches its gate, people on the floor wait `QUEUE_BACK` (0.55 m) behind the gate. Every 0.4 s (`RECALL_EVERY`) the world sends them back up once nobody is queueing at the stair's entrance. This check must not depend on a person reaching their waiting spot: there are only three, and in the first 2,919-person run with this rule most people never reached one, so empty flights stayed empty and 796 people were left inside.

**Wake-up (3 Dec 2026).** Under the 21/79 rule, 21% start at the alarm. Anyone already moving wakes anyone in the same room or within 10 m on the same floor (chain). The paper names only the first 21%; both the chain and the 10 m are placeholders (Q7). Study EET = the time the last person who responded got out; people nobody reached are reported (`never_responded`), not timed (option A).

## Rules for changing the code

- Every bug gets a small test that fails first, then passes.
- No fix is accepted on one seed.
- A change that touches the building shape is reported with a picture before it is kept.
