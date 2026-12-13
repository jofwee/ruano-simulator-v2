# Ruaño evacuation simulator handover

Updated 6 December 2026. Start here. [plan.md](plan.md) holds the thesis scope, milestones and decisions. The active project is now **[ruano-simulator-v2](./)**. The old [ruano-simulator](../ruano-simulator/) is frozen and kept as a reference only.

## Current status

**The full-crowd checks pass on the current code (6 December, evening): 750, 1,000 and 2,919 people, seeds 42, 71 and 103, everyone out.** Four movement changes since 4 Dec: the speed for a flight applies at once when stepping onto or off it; two people heading at each other who are both stalled for 12 s count as a stand-off; floor and stair bodies keep apart where they meet (`ruano/apart.py`); and someone held 10 s at a stair entrance, squeezed against the side wall, may sidestep up to 25 cm into it (found when 3 of 2,919 stayed inside on seed 42, `tests/test_entrance.py`).

**One change to the start, not the movement (6 Dec evening).** The full-building start sent each room to the stair and exit nearest *in a straight line through the walls*. The replays showed the 94 people of the middle room on floor 2 (F2-S22) walking to the rear-middle stair across the front of the middle stairs (6.7 s of walking to a middle stair, 16 s to rear-middle), and the rear stairs sent people to the side exits (about 49 s of walking) with the middle exits about 34 s away. Now `scenarios.quickest_way` picks the stair and the exit that are quickest to *walk* to around the walls (`tests/test_nearest_stair.py`; 7 of 92 rooms on floors 2 to 5 and 9 of 37 rooms on floor 1 changed). It is only the movement-qualification stand-in: the static groups use the official routes and the dynamic groups use the signs.

The movement code was rewritten from scratch in v2. The stair design changed: each whole stair (both flights and the landing between two floors) is one JuPedSim simulation, joined to the floors only at its entrances. Floors are separate simulations. Nobody is ever moved in the middle of a flight.

| Test | Result |
| --- | --- |
| One floor: 54 people leave a room through a 0.875 m door | 30 of 30 seeds pass |
| One whole stair, 108 people from two floors | 35 of 35 runs pass (7 stairs, 5 seeds), last arrival 116-152 s |
| All seven stairs, 350 people | 350/350 on seeds 42, 71, 103, last arrival about 115 s |
| Full building, 750 people (6 Dec) | 750/750 on seeds 42, 71, 103, last arrival 190 s, 188 s, 190 s, longest waits 20 s, 19 s, 19 s. At half the time step (0.02 s) also 750/750: last arrival 188 s, 187 s, 188 s |
| Full building, 1,000 people (6 Dec) | 1000/1000 on seeds 42, 71, 103, last arrival 240 s, 239 s, 239 s, longest waits 37 s, 36 s, 39 s |
| Full building, 2,919 people (6 Dec) | **2919/2919 on seeds 42, 71 and 103**, last arrival 632 s, 631 s, 618 s; longest waits 397 s, 296 s, 356 s. All the time people stood still fell by 12 to 15% (277,000 to 236,000 person-seconds on seed 42). Of it, about 50 to 52% was queueing on a stair, 22 to 24% blocked by people ahead, 7 to 8% at a doorway, 7% at a stair entrance. Nobody was ever off the floor. Computer time 2.0 to 2.7 hours per run (the laptop was also busy); peak memory 1.6 to 1.9 GB per run |

**Exit loads changed with the new start** (2,919 people, same on every seed): exit 1 271 people (was 895), exit 2 878 (300), exit 3 62 (15), exit 4 1,276 (776), exit 5 432 (933). Exit 4 now carries 44% of everyone and its last person out defines the finish (about 630 s), while exit 1 is empty by about 195 s. The longest waits are now people on floors 4 and 5 queueing at the rear-middle stair (5 to 4 and 4 to 3) and at its entrances; two rooms there (F4-S10, F5-S09) moved to it for a 1.3 to 1.5 s shorter walk. Walking time ignores queues. Real people may choose differently when a queue is long, and the official routes and the guidance signs replace this start for the study anyway.

All 108 automated tests pass (10 Dec 2026: 105 in a full run of 58 minutes, plus the 2 checks in `tests/test_upkeep.py` and, on 13 Dec, the reworked viewer tests (still 4), run on their own afterwards; `python -m unittest discover -s tests -t .`, about 15 to 60 minutes). The 10 Dec review also: pinned the library versions in `requirements.txt` and `tools/setup.ps1`; made `python -m ruano.run` save a run stopped by its time limit as `...-incomplete-<limit>s`, so it never overwrites a finished result; built the routing line faster (`segment` in `ruano/routing.py`; the first 60 s of the 2,919-person seed-42 run gave the same position for every person at every record, about 2% faster); fixed a pandas warning in `ruano/analysis.py`.

The old project reached 350 reliably but swung between 644 and 750 of 750 on tiny changes. Read [DESIGN.md](DESIGN.md) for the decisions, the jam rules and the milestones.

## The research system (built 3 December 2026)

Everything in plan.md milestone 6 that can be finished without the missing data is built and tested. Read [placeholders.md](placeholders.md) for what is missing and what is a placeholder, and [SETUP_AND_RUN.md](SETUP_AND_RUN.md) for lending the project to the stronger computer.

| Part | Status |
| --- | --- |
| 21% / 79% alarm response (`response.py`) | Done, tested. 21% start at the alarm; anyone already moving wakes people in the same room or within 10 m on the same floor (chain, placeholder). People nobody reaches are recorded. EET counts only people who responded. |
| Guidance stability (`world.py`) | Done, tested. 30 s between changes, commit within 6 m of a stair, at most 2 changes of mind; closures override. |
| Fire adapter (`hazard.py`) | Done. Reads FDS slice output, applies the limits to the most recent 5 s sample, closes ground, stairs and exits. Tested on the small sample fire. Real fires need the team's FDS input files. |
| Closures and rerouting (`world.py`, `routing.py`, `network.py`) | Done. A closure stops entry; people route around closed ground, take another stair, or are recorded as stranded. People cannot walk back up a stair. |
| Dijkstra guidance (`network.py`, `guidance.py`) | Done. Free-flow seconds, ties to the earlier name, recomputed every 5 s. |
| DQN guidance (`dqn.py`, `fast.py`) | Done and trained on made-up fires as a rehearsal (checkpoint `runs/checkpoints/rehearsal`, marked "placeholder, not FDS"). Real training needs the real training fires and the stronger computer. |
| Static groups | The mechanism is built. They refuse to run until `data/official-routes.json` exists (Q8). |
| Experiment runner (`study.py`) | Done: 5 scenarios x 4 groups x 3 trials, resume, workers, one CSV row per trial. |
| Analysis (`analysis.py`) | Done and tested on planted effects: group tables, two-way ANOVA, route-time tests, incomplete-run handling. |
| Validation commands (`validate.py`) | Response check, individual check, speed checks, time-limit check. |
| Reasons for waiting (`waits.py`) | Done, tested. Once a second everyone standing still gets a cause; results list totals and the cause of each long wait. |
| Start patterns (`run.py --start`) | `normal`, `concentrated` and `held-out`. The factors are made up (placeholders.md). Never tune or train on `held-out`. |
| Training can stop and continue (`dqn.py`) | Saves every 10 episodes; starting the same command again continues. `--threads` sets how many processor cores it uses. |
| Viewer (Egress, `viewer/`) | Shows closed ground, closed stairs and exits in sync with the run. Since 6 Dec 2026 it lives inside v2 and runs from this folder alone (`6-SHOW-REPLAYS.bat`, or `python viewer/app.py --port 8789`). It only plays crowd replays: the "New single-walker run" and "Longest wait" buttons were removed on 13 Dec 2026 at the user's request (the one-person check stays in `python -m ruano.validate individual`; the longest waits stay in every result file). Reworked 13 Dec 2026: 3D shows one floor with its walls as low outlines, and "All" shows the five floors at their real height, all see-through, so every floor and its people show and the stairs run straight from floor to floor (a stretched "exploded" view and a full-wall cutaway were tried on 13 Dec and dropped at the user's request); the rear-middle stair landing between floors 3-4 and 4-5, which the landing data measures as a 0.27 m strip, is drawn from the model's own flat surfaces there; a check of every person on a stair in the three 2,919-person replays found nobody standing on nothing in 2D or 3D (13 Dec); 2D shows, through each stair opening, the flight below that reaches the floor underneath (the front stairs on floor 2 were a black hole) and draws people on a stair by height as plain dots (larger on the flight from the floor above, smaller and faded on the flight going down; the old hollow rings and the 3D dark middle are gone); an evacuation curve (click to jump) and live exit and stair counts under the map; people per floor on the floor buttons; times as minutes:seconds; Space plays and pauses. Dragging and zooming move a saved picture of the building (2.6 ms a frame in 2D, was 65 ms); 3D is placed by the graphics card (turning "All" 19 ms a frame, was about 100 ms); a crowd replay is sent as its saved file (opens in about 0.5 to 3 s, was 5.5 s). |

Slowing in crowds (the SFPE rule decided in plan.md Q2) is now in the movement. It made the clear-building 350-person runs about 11% to 35% slower than before (128 s and 156 s on seeds 42 and 71, against about 115 s). The numbers in the table above from before 3 December do not include it.

## Bugs the full building found (and the tests that guard them)

- **A stair landing measured 0.27 m wide instead of 1.9 m** for the upper pieces of the rear-middle stair (floors 3 to 4 and 4 to 5). Everyone on floors 4 and 5 at that stair got stuck. `tools/export_stair_pieces.py` now takes the real landing slab from the mesh. Test: every stair must have a body-wide route from top to bottom.
- **Two people aiming at the middle of a door from opposite sides** waited for each other for good. Test: the exact pair from room F3-S21.
- **Floor was cut away over stairs that run under it.** Only the flights that meet a floor open it.

## Stair handover rules

See the section "Handing people between a floor and a stair" in [DESIGN.md](DESIGN.md). Landings are walked at flat speed (plan.md Q2). FDS 6.11.2 is unpacked in `external/fds` (not installed on Windows); a small sample run is in `data/fds-sample`. A 30 s test fire in a 10 x 10 x 5 m room took 5 minutes here, so the five study fires need a stronger computer.

## What to trust

- **Half time step check passes (6 Dec, 750 people, `runs/validation/halfstep`).** On 5 Dec two seeds had left a pair stuck for good on floor 2; fixed with `tests/test_standoff.py` and rerun.
- **Response check (6 Dec, 750 people, `runs/validation/response-750-seed-*.md`).** With the 10 m chain, everyone is woken within about 1 to 2 s, so the 21/79 rule hardly differs from everyone starting at the alarm (last person out +0.4, +2.8 and +0.6 s on seeds 42, 71, 103; average +0.7, +0.9, +0.7 s; nobody left unreached). The 62 s later finish seen on seed 103 on 5 Dec is gone. Ask the adviser about the meeting rule.
- **At the landings, people coming off a floor give way to the stream on the stair.** In the 2,919-person runs, floor people at the rear-middle stair entrances on floors 4 and 5 now wait the longest (5 to 6.6 minutes), as long as the longest wait on a stair itself. Ask the adviser whether the two streams should take turns instead.
- **Guided runs save their sign directions** (5 Dec), shown as arrows in Egress.
- **Results made after 5 Dec carry extra measures** (`diagnostics.measures`: distance walked, flow per exit, crossings per doorway, positions off the floor, peak memory). Older result files do not. The stair occupancy limit as written in the paper (Ns = stair width in inches / 0.2, about 400 people for a 2.2 m stair) is far above what fits on one flight pair at once, so `stairs_over_capacity` is not expected to fire; ask the adviser what it should count.
- **Speed checks from the paper (pp. 60-61), done:** flat walking matches distance / speed within one 0.04 s step. On stairs the flights are walked at exactly the set speed and a whole walk is within 0.5 to 0.9% of the hand sum; what is left is one 0.4 m step where people leave the stair. Over four floors (one man from F5-S03, now by the rear-negative-x stair to exit 2) the walk takes 113.5 s: the flights 63.9 s at their set speeds plus 84.0 m of floor at 1.95 m/s (43.1 s) is 107.0 s by hand, and the other 6.5 s is the four landings walked between flights; his flat speed came out at 1.94 m/s against 1.95 set. See `python -m ruano.validate speeds` and `individual`.
- **Every result file now says what made it** (`made_by`: code version, building data version, main settings, library versions), since 5 Dec. Results from 4 Dec and earlier do not have it.
- **The Blender model is 1:1 with the real building and is never edited.** The only changes to the walkable map are the corrections in `data/building/v2-navigation-corrections.json`. One exists (the F3-S01 doorway).
- **A 0.5 m ledge of floor beside the front stairs on floor 2 is real geometry** (x about +-42 to +-39.6, y 13.78 to 14.27). Walkers got stuck in it for good. The simulation treats floor 0.3-0.6 m thick inside a stair footprint as not walkable. Every result lists what was closed (`closed_floor_ledges`). Check `python -m ruano.audit` for the full list of narrow places.
- **Judge every result on at least three seeds (42, 71, 103).** One seed hid the instability for weeks.
- **Read the longest-stall list** in each result (`longest_stalls`). "Everyone arrived" hides people who waited 200 s.

## Run locally

Open PowerShell in `ruano-simulator-v2`. Python 3.12.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
.\.venv\Scripts\python.exe -m ruano.run --scenario building --count 750 --seed 42
```

Results go to `runs/results/`. To watch one, double-click `6-SHOW-REPLAYS.bat` (or run `.\.venv\Scripts\python.exe viewer\app.py --port 8789` and open http://127.0.0.1:8789/). A result is listed after `python tools\publish_to_viewer.py runs\results\FILE.json` copies a thinned version into `viewer\replays` (add `--title "..."` to name it; restart the app to see new titles).

Debug aids in `tools/`: `where_are_they.py` (people per region), `stuck_people.py` (who is stalled and why), `draw_piece.py` and `draw_area.py` (pictures with people on them).

## Where to resume

1. **The movement is qualified up to 2,919 people on the current code (6 Dec).** The fast mode was recalibrated the same day (`STAIR_FLOW` 0.67): it finishes 2,919 people at 625 s against 627 s (the mean of the three full runs), but 750 and 1,000 people about 14% and 6% late (one value cannot fit all three; the study and the training use 2,919). Recalibrate again after any change to movement, the start or the building. Read plan.md §10, the list of plan items the build does not yet meet. Any change to the movement or the start reopens the full-crowd check. The longest waits in the 2,919-person runs are 5 to 6.6 minutes, at and on the rear-middle stair, which is the narrowest (1.55 m). That is congestion, not a jam, but check it against the density figures when you do the scenario-level validation in the plan.
   If anyone is ever stuck for good, find them with `tools/stuck_people.py` or `tools/draw_stuck_spot.py` and reproduce the case with a small test before changing code. Every jam rule so far has a test that fails without it.
2. The full-building start sends each person to the stair and exit that are quickest to walk to (`scenarios.quickest_way`). It is a movement-qualification setup, not the thesis routing, and it ignores queues: exit 4 takes 44% of everyone and exit 3 only 2% (see the exit loads above). Decide whether that matters for qualification. The official routes (Q8) replace it for the static groups.
3. The thesis design from [plan.md](plan.md) is built except for what needs data: official static routes (Q8), obstruction data (Q9), the FDS fires, and the adviser's sign-off on the placeholders. Add those, train the real DQN, then run `python -m ruano.study all` (see SETUP_AND_RUN.md). The quickest-walk start in `scenarios.building_start` is now only the movement-qualification start and the rehearsal stand-in for the static groups.
4. The replay viewer is now named **Egress** (as in the thesis paper). It now lives in `viewer/` inside v2 (moved there from the old project on 6 Dec 2026, so one folder carries everything; the old copy is left untouched) and works with the v2 result files. Its data: building files from `data/building`, its own `viewer/data` (walk areas, saved room walks) and `viewer/replays`. The 3D view was mirrored against 2D until 6 Dec; both now show north at the top. It was reworked on 2 Dec 2026 (the web files below are `viewer/web/`): drag to move, scroll zooms at the cursor, pinch on touch screens, 3D has Move/Rotate buttons (right-drag also rotates), floors are buttons, "Follow walker" and the stair drop-down were removed. A new viewer is no longer needed. The 2D view fills every area people can walk on in the simulation, read from `viewer/data/v2-walk-areas.json`. Regenerate it with `python -m tools.export_viewer_areas` (in `ruano-simulator-v2`, using its `.venv`) whenever the floors, stairs or corrections change.
5. Archive the old project's 4,500 lines of hand-built walking code once nothing depends on it. Nothing in v2 imports it. The one-off script `tools/export_stair_pieces.py` still reads the old project to export stair shapes.
