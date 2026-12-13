# Ruaño evacuation simulator: implementation plan

Updated 6 December 2026 (first written 28 November 2026). This is the thesis scope and the implementation handoff. The copy before the 4 December review is in [research-notes/plan-history/plan-before-review-20261204.md](reference/research-notes/plan-history/plan-before-review-20261204.md).

## 0. Where things stand (read first)

- **The active build is [ruano-simulator-v2](./)** (started 2 December 2026, JuPedSim 1.4.2). The old [ruano-simulator](../ruano-simulator/) is frozen; only its viewer, **Egress**, in `ruano-simulator/web/`, is still used.
- **Read in this order:** [handover.md](handover.md) (current results and where to resume), [DESIGN.md](DESIGN.md) (how the movement works, every jam rule and its test), [placeholders.md](placeholders.md) (what is missing or made up), [SETUP_AND_RUN.md](SETUP_AND_RUN.md) (the borrowed computer and the 60 runs).
- **Sources:** the [thesis manuscript](reference/AY2627-B6-Ch1-3-Manuscript.pdf) (readable text in [research-notes/manuscript-readable.txt](reference/research-notes/manuscript-readable.txt)) and the [Blender model](reference/v2.blend). Both are present.
- **Milestones:** M1 to M3 done. M4 done; video recording was re-checked in Egress on 5 Dec. M5 movement: 350, 750 and 1,000 people pass on seeds 42, 71 and 103; 2,919 people passes on seeds 42, 71 and 103 (6 Dec). M6: everything that does not need the missing team data is built and tested. §10 lists where the build and this plan still differ.
- **Blocked on the team (§8):** official routes (Q8), obstruction data (Q9), the FDS input files for all fires, the adviser's sign-off on the provisional items, and the borrowed computer for the heavy jobs.

Page references use **PDF viewer page numbers** in [the manuscript extract](reference/research-notes/manuscript-readable.txt). The number printed on each page is 7 lower than its PDF number. For example, PDF p. 48 is printed as page 41.

Each value in this plan carries one of three statuses:

- **Decided:** confirmed by the team on 28 November 2026.
- **Provisional:** a working default. Work can continue on it, but it must be confirmed or replaced before the final study.
- **Open:** waiting on a team input.

[§9](#9-questions-and-decisions) lists every question with its current status.

---

## 1. Scope

Build a new, independent application in an empty project directory. It needs its own launcher, declared dependencies, tests and output folder. Write every part afresh: building importer, simulation, routing, training integration, fire-data adapter, viewer and exports.

**Clean-start rule.** The app must run from a clean checkout using only its declared dependencies and the source inputs listed in §2. The old code, checkpoints, generated navigation maps, settings, run formats and replays play no part.

**Exception, decided 2 December 2026.** v2 reuses the derived building data in `data/building/` from the old project, after checking it against `v2.blend` (same source hash, tested). The movement code, stairs, tests and runner were written afresh.

**Next task.** Not "create the project": that is done. Start from "Where to resume" in [handover.md](handover.md).

## 2. Source inputs and provenance

| Input | Use | Rule |
| --- | --- | --- |
| [Delivered Blender file](reference/v2.blend) | Building geometry and the **five exits** used in the study | Read-only. Record its file hash and the coordinate transform into simulation coordinates. |
| Blender geometry | Sole source for the school layout, space boundaries and modeled openings | Record source hash and derive measurements in simulation metres. |
| Supplied floor-plan PDF and manuscript figures | Study-room and classroom labels matched to Blender space IDs | Use them for names. Use Blender for geometry and doorway measurements. Where labels repeat, check the manuscript figure. |
| [Thesis manuscript](reference/AY2627-B6-Ch1-3-Manuscript.pdf) | Research requirements and parameter values | Cite the PDF page for each value used. |
| Team corrections file (new) | Confirmed fixes to the derived building | Each entry records what changed, who confirmed it, the date and the evidence. |
| Hazard-assessment obstructions (team, **open**) | Permanent obstructions in egress paths (pp. 62–63) | Added later as building data with provenance. Temporary obstructions are excluded, as the manuscript specifies. |
| Official evacuation route assignments (team, **open**) | Routes for the two static groups | Added later as scenario data with provenance. |

Before making any distance or capacity claim, check the following against the delivered model:

- the **111.5 m delivered Blender length**, confirmed by the user on 28 November 2026. Convert authored units to metres and verify the imported extent. The earlier 115 m figure is superseded. Preserve the authored proportions
- the **floor heights** and **scale**
- the **mean stair slope of 32.47°** (p. 43), which justifies the 0.44 m/s stair speed

The manuscript derives step dimensions from overall stair measurements (p. 50) and floor thickness from stair and ceiling heights (p. 51). Record both the measured and the derived values.

## 3. Architecture rules

- **Separate layers, one clock.**
  - The *building* describes physical space only.
  - The *scenario* describes the people present at the start, their response, the permitted exits and the hazards.
  - A *routing policy* sets the guidance at each decision point.
  - The *movement engine* decides physical positions for every policy alike.
  - The *viewer* only reads recorded positions.
  - One simulation clock drives all of them.
- **Physical openings.** An opening has its full supported width. Routing picks the opening; local movement picks a reachable position across it. The engine checks clearance around every moving body.
- **Explicit inputs.** Body width, speeds, clearance and density rules are configuration with a source or a *provisional* label. None are hard-coded constants.
- **Building data stays in data.** Room names, floor-specific observations and corrections live in building data and test cases, never in engine code.
- **Fixed run identity.** Every run records:
  - building version (hash)
  - scenario
  - parameter set
  - seed
  - policy and checkpoint version
  - code version
  - completion status (completed, stopped at the time limit, or interrupted)

## 4. Parameters

### Movement

| Parameter | Value | Source | Status |
| --- | --- | --- | --- |
| Free walking speed, men | 1.95 m/s | p. 43 (Xiao et al., 2022) | Thesis value |
| Free walking speed, women | 1.79 m/s | p. 43 (Xu et al., 2024) | Thesis value |
| Male/female assignment | Each person is randomly assigned male or female with 50% probability, from the run seed. | Team | **Decided** |
| Stair descent speed | 0.44 m/s, applied only while on stair steps and measured along the slope. Landings use flat walking speed. | p. 43 (SFPE Handbook, 32.47° slope) | **Decided** |
| Slowing down in crowds | Above 0.54 people/m², multiply free speed by (1 − 0.266·D) / (1 − 0.266·0.54), where D is local density in people/m². Clamp the multiplier to [0, 1]. The proposed curve reaches zero at about 3.76 people/m². Applies on flat ground and on stairs. | SFPE hydraulic model, scaled to the thesis free speeds. The manuscript cites SFPE (2019) for density reducing flow (p. 25) but gives no formula. | **Decided** to include. Verify the constants against the cited handbook edition. **As built (3 Dec 2026):** density is counted in a 1.5 m circle around each person (all directions, own floor or stair only), updated every 1 s; it is not applied on the floor strips or within 2 m of a stair's entrance or exit (`stairs.py`, `HANDOVER_ZONE`). This differs from the 1 m forward semicircle proposed in milestone 2 (§10). It made the 2,919-person runs about 16% slower (about 518 s before, about 600 s after). |
| Hallway crowding (4 people/m²) | Flagged in the results wherever it is exceeded; not a hard limit. | p. 48 (UST Safety and Security Office) | **Decided** |
| Stair capacity (Ns = Ws / 0.2 in per person; Ro = N_current / Ns) | Checked in the results afterwards; not a live limit. | p. 48 (IBC 2012) | **Decided** |
| Body width (shoulder) | Men 0.45 m; women 0.40 m | Del Prado-Lu (2007), *Int. J. Industrial Ergonomics* 37(6): mean shoulder width of 1,805 Filipino manufacturing workers was 44.67 cm (men) and 40.24 cm (women). No college-student data found; values read from a secondary copy. | **Provisional.** Confirm against the original paper, or measure a sample of students. |
| Minimum clearance between bodies | 0.05 m | none | **Provisional.** Not a separate setting in v2: JuPedSim keeps bodies apart by their radius and a 0.55 s time gap, and a squeezed body may shrink (DESIGN.md rules 3 and 14). |
| Standing headroom | Record measured overhead clearance as a diagnostic. Determine walkability from floor support, allowable step heights and lateral wall clearance. Use the ordinary walking and stair speeds. | User direction for the fresh build | **Decided** for the current movement model |
| Time step | 0.05 s | Engineering choice | Results must not change meaningfully at half the step. **As built:** v2 uses 0.04 s. At half that step (0.02 s) the 750-person results agree: last arrival within 1%, everyone out (6 Dec). |

### People and response

| Parameter | Value | Source | Status |
| --- | --- | --- | --- |
| Study population | 2,919 (75% of 3,892) | p. 48 | Thesis value |
| Starting positions | Everyone starts inside rooms. Rooms are filled in proportion to usable floor area, with random positions inside each room. Rooms normally unoccupied, such as the electrical room (p. 57), stay empty. | Team; area weighting is provisional | **Decided** (in rooms) / **Provisional** (area weighting) |
| Time zero | The alarm sounds the moment the fire starts. No alarm delay. | Team | **Decided** |
| Response | 21% are chosen at random and start at time zero. The other 79% start the instant they meet one of the chosen 21%, with no added reaction delay. | p. 43 and team | **Decided** |
| What counts as "meeting" | Sharing a room with, or being within 10 m on the same floor of, anyone who is already moving (chain). Changed 3 December 2026 from "within 2 m of one of the chosen 21%": with that rule about 23% of people were never reached, which real buildings do not show. The manuscript names only the chosen 21%; the chain and the 10 m are placeholders. | p. 43 and team | **Provisional** |
| People never reached | Recorded as non-responders with their location. | none | **Decided** |
| EET with non-responders (option A) | EET is the time the last person who responded got out. People nobody reached are reported (`never_responded`), not timed. A run is incomplete only if someone who started is still inside or stranded at the limit. | Team, 3 December 2026 | **Decided** (provisional until the adviser confirms) |

### Exits and fire

| Parameter | Value | Source | Status |
| --- | --- | --- | --- |
| Exits | The five exits modelled in the Blender file | Team | **Decided** |
| Counted as "out" | When a person's body centre passes through one of the five exits | Team | **Decided** |
| Elevators | Not used for evacuation | none | **Provisional** |
| Unsafe-to-pass limits | A region closes when any of these is breached: visibility under 10 m in spaces over 100 m², or under 5 m in smaller spaces; temperature over 80 °C; CO over 2,000 ppm; radiation over 2.5 kW/m². | Swedish building regulations (BBRAD 3), as tabulated by Rosberg (2018). The manuscript names visibility and heat limits (p. 47) but gives no values. | **Provisional.** Height of measurement provisionally 2 m. Adviser to confirm. |
| Fire data interval | FDS writes smoke, visibility, temperature, CO and incident radiant heat flux every 5 s, with units, sampling height and orientation documented. | none | **Provisional** |
| Run time limit | 30 minutes of simulated time | Team asked for a time limit; the value is provisional | **Decided** (a limit) / **Provisional** (value). Revisit once milestone 5 shows the slowest clear-building time. The slowest clear-building time so far is about 630 s for 2,919 people (6 Dec 2026), about a third of the limit. Response and fire runs will be slower. |

## 5. Build order

Each milestone lists what to build, the tests that mark it done, and what is still open. A milestone is done only when all of its tests pass in the automated suite.

### Milestone 1: A working simulation from zero

**Build**
- A flat rectangular test room, one person, one exit line, the simulation clock, and movement in metres.
- A simple run format with three parts:
  - a metadata header (run identity from §3)
  - positions at each step
  - an event list (start, exit crossing, end)

**Definition.** A person *crosses* an exit when their body centre passes the exit line.

**Done when**
- A walker whose body centre starts 10 m from the exit, moving at 1 m/s, crosses at 10 s, within one time step.
- A second hand-checked case also passes: 7.5 m at 1.5 m/s crosses at 5 s.
- Reopening the saved run gives the same trajectory and exactly one arrival.
- Two runs with the same seed and inputs produce identical files.

### Milestone 2: General walking and stairs

**Build**
- Walls, doorways, open hallways, stair flights, landings and merging streams, in small purpose-built layouts.
- Openings with their physical width.
- Routing that chooses an opening, and local movement that chooses reachable positions across it.
- The crowd slowdown rule and stair speed from §4. The 0.44 m/s applies on steps only; landings use flat speed.
- A recorded cause for every wait, for example "blocked by person", "receiving area full" or "door width".
- Crowding flags: hallway density over 4 people/m², and stair occupancy ratio Ro over 1.

**Done when**
- *Passing:* two people pass side by side wherever measured clearance allows it, and not where it doesn't. Any claim that three people fit abreast is tested against the measured flight width, landing size and body widths (0.45 m and 0.40 m).
- *Switchback:* on a switchback stair, two streams can take different arcs.
- **Queue release.** Start with an empty flight and a dense queue above 3.76 people/m², block the receiving area, then reopen it. Verify that a person with a clear step starts moving within the next movement update and the queue drains. Repeat at a stair merge with a second arriving stream. Record first movement, both streams’ waiting times and any collision.
- **Proposed density implementation.** For each feasible direction, count other people in a 1 m forward semicircle on connected walkable surfaces, divided by its accessible area. Exclude the walker, walls, voids and overlapping storeys. Recompute every step, including for stopped walkers. This lets the front person detect new space even with a dense queue behind. Body clearance still determines whether a step fits. Use area-wide density separately for reporting. Compare the 1 m choice with shorter and longer ranges and check measured discharge or drill observations where available before final calibration.
- *Mirror test:* mirror every layout and repeat it with the same rules. Results must match within tolerance.
- *Physical checks:* every person stays on a supported walkable surface, no bodies overlap beyond tolerance, and every wait has a recorded cause.
- *Crowd slowdown:* measured speed in a corridor held at a fixed density matches the §4 rule.
- *Crowding flags:* they fire, and only fire, when their limits are exceeded.
- *Flat-speed verification (pp. 60–61):* no fire; same start and exit; flat path only; speeds of 2.0, 1.5 and 1.0 m/s. Arrival times match the path length divided by speed, within one time step.
- *Stair-speed verification (pp. 60–61):* flat speed 1.5 m/s; stair descent of 0.8, 0.6 and 0.4 m/s; same start and exit. Arrival times match the hand-computed sum of the flat, landing and step segments.

### Milestone 3: Import the actual school

**Build**
- Load `v2.blend` into the simulation coordinate system, recording the hash and transform.
- For all five floors, derive:
  - walkable surfaces
  - full-width connections
  - doors and stairs
  - shaft boundaries
  - the five exits
- Apply team corrections from the corrections file, each with its provenance.
- Keep an empty slot for the hazard-assessment obstructions, so they can be added later without code changes.
- Audit every connection. Produce a listing of each one: its type, width, the floors it joins, and whether it was derived or corrected.

**Done when**
- Top and side views of the derived building match the source model.
- The model length, floor heights, scale and stair slope have each been checked against the delivery (§2).
- From every eligible starting space, at least one of the five exits is reachable. The approved exclusion list governs disconnected areas in the development runs.
- People can travel between every pair of floors where the building allows it. This includes the manuscript's statement that the 4th and 5th floors connect only in the back half (p. 58).
- Shaft boundaries cannot be walked through.
- Every stair is reviewed by the same procedure: measured width, step dimensions and landing sizes.
- A test covers each fire-scenario room named in §7, along with Room 110.
- An example obstruction file loads and narrows the affected path as expected.

**Milestone 3 handoff.** The geometry audit uses the delivered Blender mesh. All 20 stair links are aligned and timed, and separate single-walker runs reach each of the five supported interior exit thresholds. The obstruction fixture produces a body-clear alternative on Floor 1. The space audit gives geometry IDs to 155 candidate regions and finds sampled routes for 135. Of the 20 disconnected candidates, ten are thin front-slab strips and ten need their use and access confirmed. The supplied floor-plan labels and manuscript figures identify the seven study rooms and Room 110. One walker from each of the eight matched Blender spaces reached a tested exit threshold. See the [milestone results](../ruano-simulator/README.md#milestone-3-blender-only-handoff).

**Status.** Milestone 3 is complete for the approved development scope. The user confirmed excluding the ten disconnected spaces from evacuation starts. The [starting-space manifest](../ruano-simulator/building/v2-starting-spaces.json) lists 129 eligible development starts. The geometry still shows all source spaces. The F3-S01 doorway patch gives that room a checked hallway route and keeps it eligible. Confirm final occupancy and add permanent obstruction data when the team supplies it (Q9).

### Milestone 4: The app and recording workflow

**Build**
- One runner for both interactive and headless batch runs.
- 2D and 3D views and replay controls, all reading the same recorded run.
- CSV exports with units, run identity and per-person outcomes.

**Routing interface (fixed here, used by both Dijkstra and the Deep Q-Network (DQN)):**
- **Decision points:** room doors, corridor junctions, stair entries and stair landings, all derived from the building.
- **Guidance:** at each decision point, the policy points to one neighbouring area. Everyone arriving there follows it, like an exit sign (p. 49).
- **Updates:** guidance is recomputed every 5 s, in step with the fire data. A person reads the guidance when they reach a decision point; they normally continue to the next decision point. A newly closed segment triggers the shared recovery rule in §6a.
- **What policies see:** the building graph, which regions are closed, fire conditions per region, and people counts per region. Every group gets the same information.

**Done when**
- A run started from the app and the same seeded case run headlessly produce identical event lists.
- The 2D view, the 3D view and the CSV agree on floor transitions, exit crossings and arrival times.
- A deliberately interrupted run is marked as interrupted when reopened, and is never mistaken for a completed run or one stopped at the time limit.
- Replay can be recorded to video, for the final presentation and for route evidence (p. 63).
- Replays show the guidance at each decision point.

**Status.** The development app is available on port 8765. It opens saved school runs in 2D and 3D, plays or seeks the timeline, downloads results and event CSVs, and records the browser canvas. A browser-started test matched its headless run's arrival and events. The app can reopen interrupted jobs and display their status. It shows the current walking, stair or exit phase. Live guidance at decision points will need a routing policy to generate those events.

**Status (4 December 2026).** The paragraph above describes the old project's app. Now: the viewer is **Egress**. Since 6 December 2026 it lives in `viewer/` inside v2 (`6-SHOW-REPLAYS.bat`, or `python viewer/app.py --port 8789`) so the whole project, app included, travels as one folder; the old copy in `ruano-simulator/web/` is left as it was. It opens v2 result files copied with `tools/publish_to_viewer.py`, and shows closed ground, stairs and exits in sync with the run. Runs are started headless (`python -m ruano.run`, `python -m ruano.study`), not from the app. Video recording was checked on 5 Dec with a 2,919-person v2 replay: it saves a playable .webm at the size of the view. Guidance arrows added 5 Dec (§10).

### Milestone 5: Qualify school movement and scale

**Status (6 December 2026, v2).** The old project's checkpoints (rear and middle stair merges, the 350-walker reruns up to 614.5 s) are kept in [plan-before-review-20261204.md](reference/research-notes/plan-history/plan-before-review-20261204.md). They describe the old engine and no longer apply. v2 results, all from the clear building with everyone starting at the alarm, the stair and exit quickest to walk to (changed on 6 Dec evening from straight-line "nearest", which sent the middle room on floor 2 to the rear-middle stair and the rear stairs to the side exits; see handover.md):

| Load step | Result (seeds 42, 71, 103) |
| --- | --- |
| 54 people, one room, one door | 30 of 30 seeds |
| 108 people, one stair, two floors | 35 of 35 runs (7 stairs x 5 seeds) |
| 350 people, all seven stairs | 350/350 on each seed |
| 750 people (current code) | 750/750, last arrival 190 s, 188 s, 190 s; also at half the time step (187 to 188 s) |
| 1,000 people (current code) | 1000/1000, last arrival 240 s, 239 s, 239 s |
| 2,919 people (current code) | 2919/2919 on each seed, last arrival 632 s, 631 s, 618 s; longest waits 397 s, 296 s, 356 s (people on floors 4 and 5 at the rear-middle stair). One run peaks near 1.9 GB and takes 2.0 to 2.7 hours on the development laptop. Exit 4 takes 44% of everyone, exit 1 is empty by about 195 s. |

Results now carry distance walked, flow per exit and per doorway, positions off the floor (none), peak memory, and a cause for every wait. The concentrated and held-out start patterns exist (`python -m ruano.run --start`) but have not been run at full size.


**Build**
- Room-based starting positions (§4), with three kinds of start:
  - normal area-weighted
  - concentrated (a few floors packed)
  - at least one held-out pattern not used during tuning
- The response model: 21% start at the alarm, and the rest start on meeting one of them. Record non-responders.

**Load steps:** small groups → 350 → 750 → 1,000 → 2,919. Do not move to the next step until any sustained stall is explained.

**Done when**
- In clear-building movement benchmarks, everyone starts at the alarm and must reach an available exit within the test window. In the separate 21/79 response runs, report never-triggered occupants, people who started but could not reach an exit, and arrivals. Record each trigger time. Anyone remaining makes whole-building EET incomplete.
- For each load step, the following are inspected and recorded:
  - the longest waits while space was available
  - flow per doorway and per stair
  - stair occupancy ratio Ro
  - hallway crowding flags
  - crossing paths
  - travel distance per person
  - floor support violations
  - runtime and peak memory
- *Response verification (p. 61):* two no-fire runs, one with everyone starting at the alarm and one with the 21/79 rule. The difference is reported and explained.
- *Individual-level validation (p. 61):* a single occupant's travel distance, path and time are consistent with each other and with the real building.
- *Aggregate-level validation (p. 61):* occupant distribution is compared with registrar or schedule data when it becomes available.
- *Scenario-level validation (p. 62):* congestion and interaction in a full-population run are reviewed against the density figures.
- *Time limit check:* the slowest clear-building evacuation time is recorded, and the 30-minute limit is confirmed to sit well above it, or revised.

### Milestone 6: The research system

Build and qualify these parts in order, then run a small rehearsal before the approved study.

**6a. Fire-data adapter**

**Status (3 December 2026).** Built and tested on the small sample fire (`ruano/hazard.py`, `ruano/network.py`, `ruano/world.py`): the adapter reads FDS slices, applies the named limits (marked provisional) to the most recent 5 s sample, closes ground, stairs and exits, documents its coverage, and refuses a run whose fire data is missing. Closure ahead, closure around an occupant and loss of the last exit each have a test. Walking back up a stair is not modelled (a person with every way down closed is recorded as stranded). Waiting on: the team's FDS input files and the adviser's sign-off on the limits.
- FDS runs offline and writes every 5 s.
- The adapter maps smoke, visibility, temperature, CO and radiation onto the same floors, regions, stairs and clock as the simulation.
- Apply adviser-reviewed limits to the most recent available sample at or before simulation time. Map the five exit openings by ID and specify initial locked doors and subsequent closures per scenario. Missing required samples invalidate the run.
- **Proposed simulation rule.** A closure stops new entry at its boundary. Someone approaching it can turn toward a reachable open connection. Someone already inside can leave through a physically reachable open boundary, including back the way they came. Preserve position and record time spent in the closed region. If all options are blocked, record the stranded state and recheck availability at each update. Test closure ahead, closure around an occupant and loss of the last exit. Apply the same rule to all four groups.
- *Done when:*
  - coordinates line up with the building model
  - sampling and coverage are documented
  - closures follow the limits
  - replay shows the hazard overlay and closures in sync with movement

**6a-guide. Making the FDS fires (added 4 December 2026)**

Nobody has written the FDS input files yet. This guide splits what the manuscript fixes from what the team must choose. Values marked *proposed* are common FDS and fire-engineering practice, not thesis values: the adviser confirms them, and each goes into [placeholders.md](placeholders.md) until confirmed. What each fire must save is in [FDS_CHECKLIST.md](FDS_CHECKLIST.md).

*Fixed by the manuscript (pp. 44–47):*
- Fire growth follows the time-squared law Q = α·t² (Yan et al., 2023).
- Characteristic fire diameter D* = (Q / (ρ∞·cp·T∞·√g))^(2/5), with ρ∞ = 1.2 kg/m³, cp = 1.0062 kJ/kg·K, T∞ = 293.15 K (20 °C) and g = 9.8 m/s². Set the FDS ambient temperature to 20 °C.
- Visibility S = C / K, with K = Km · soot density. FDS computes this as `SOOT VISIBILITY`. Its default C is 3 (light-reflecting signs); C = 8 is for light-emitting signs. Pick one and record it.
- The quantities to read: visibility, temperature, CO and heat radiation (p. 47). The ignition rooms are listed in §7. Training fires use other rooms plus random ignition points (p. 44).

*To be chosen by the team (the manuscript gives no value):*
| Item | Proposed | Note |
| --- | --- | --- |
| Growth factor α for each fire | Standard t² classes: slow 0.00293, medium 0.01172, fast 0.0469, ultra-fast 0.1876 kW/s². For example, fast for the labs and the machine shop. | Choose one per scenario and give the reason (room contents). |
| Peak heat release rate | Set from the room's fuel load, for example 1–5 MW for a furnished lab or classroom | Growth stops at the peak. Without a peak the fire grows for ever. |
| Fuel and its smoke and CO yields | One FDS `REAC` for the whole building, for example a polyurethane- or wood-like fuel with documented soot and CO yields | These set visibility and CO, so they drive most of the closures. |
| Grid cell size | D*/dx between 4 and 16 near the fire (a common FDS rule of thumb). For a 1 MW fire, D* ≈ 0.96 m, so cells of 0.06–0.24 m. Coarser cells (0.4–0.5 m) are possible away from the fire. | Use several meshes. A whole 111.5 m, five-floor building at 0.2 m is many millions of cells, far beyond the laptop. |
| Doors and windows | Which are open; whether the padlocked exit in scenario 3 is closed | Must match the exits the simulator treats as locked. |
| Simulated duration | 1,800 s (the 30-minute run limit) | Shorter only if the team agrees. |
| Walls and floors | Concrete, with properties from a cited source | |

*Steps:*
1. **Geometry from the Blender model, never redrawn by hand.** The FDS model must use the same x, y, z as the simulator (checklist item 1). No export tool exists yet. One would turn the walls and slabs of `v2.blend` into FDS obstructions on the chosen grid. Ask the user before building it.
2. Write one `.fds` file per fire in `data/fds-input/`: the 5 study fires, about 12 training fires and 3 check fires. Add the 20 slices per fire listed in the checklist, saved every 5 s.
3. **The adviser reviews the input files before any long run.**
4. Test each file for a few seconds on the development laptop (does it start, and are the slices written?). Then run the full fires on the borrowed computer: `3-RUN-FIRES.bat`, or `tools\run_fds.ps1` (see SETUP_AND_RUN.md). FDS 6.11.2 is in `external/fds`. A 30 s fire in a 10 x 10 x 5 m room took 5 minutes on the laptop, so whole-building fires take hours to days each.
5. Put the output in `data/fds/scenario-N/` (training fires in `data/fds/training/train/<name>/` and `.../check/<name>/`). Then run `python -m ruano.preflight`, which reports any missing floor or quantity.
6. Open one result in Egress and check that the closed areas appear where the fire is.

**6b. Routing policies**

**Status (3 December 2026).** Dijkstra and the DQN are built (`ruano/network.py`, `ruano/dqn.py`, `ruano/fast.py`). The DQN trained on made-up fires as a rehearsal and its checkpoint is marked "placeholder, not FDS"; it beats free-flow Dijkstra in the fast mode because Dijkstra ignores queues. Closed moves are masked and a frozen checkpoint repeats its choice on identical input. Waiting on: the real training and check fires, and the stronger computer. The static groups need the official routes (Q8) and refuse to run without them. Guidance is stable by rule: at most one change per 30 s, no change within 6 m of the next stair's entrance, at most 2 changes of mind per person (closures override). Training can use real FDS fires with `--fires-dir`.
- **Dijkstra:** minimum estimated walking time across open connections, recomputed for all decision points at each 5 s update. Use flat and sloped distances and a common reference speed for each surface, since one sign serves multiple walkers. This baseline uses free-flow costs and current closures. Record its weights and tie-breaking order.
- **DQN in PyTorch:**
  - *What it controls:* guidance at decision points. One shared network is applied at each decision point, given local and building-wide conditions.
  - **Proposed training objective.** Share one reward across signs each interval. Penalize elapsed time until everyone exits, plus the fraction still inside at cutoff multiplied by the trial horizon in seconds. This is a training score. Report observed EET and incomplete outcomes separately. Both policies receive the same current hazard and occupancy observations. Mask closed or disconnected moves, record a wait when no feasible move exists, and log repeated cycles. Test a fork with a shorter open route, a closure and a single remaining exit.
  - *Training fires:* about 12 fires in rooms that are not study rooms, spread across floors and wings, plus random ignition points (p. 44).
  - *Check fires:* about 3 more fires, used only to test the trained network.
  - **The five study fires are never used in training or checking.**
  - Increase the number of fires if the check results are poor and FDS runtime allows.
  - *How it trains:*
    1. Most training runs in a **fast mode** of the same simulator. It uses the same building, fire data, decision points and information, but moves crowds as counts between areas with capacity limits instead of as individual bodies.
    2. It is then fine-tuned on the full simulation.
    3. It is tested on the check fires in the full simulation.
  - *Recorded:* geometry version, observations, guidance choices, reward, training seeds and fire cases.
  - The trained network is saved under a checkpoint ID and frozen before any study run.
- *Done when:* the frozen checkpoint repeats its guidance on identical inputs, selects zero closed or disconnected moves, completes the solvable fork and closure tests, and reports completion, waits, cycles and EET alongside Dijkstra on the full simulator. Fix the validation cases and acceptance criteria before training. Reserve the five study fires for the final comparison regardless of which method performs better.

**6c. Experiment runner and analysis**

**Status (3 December 2026).** Built and tested (`ruano/study.py`, `ruano/analysis.py`, `ruano/observe.py`, `ruano/validate.py`, `ruano/preflight.py`). A rehearsal (one scenario × four groups × one trial at reduced population, made-up fire, nearest-stair start for the static groups) runs end to end. Waiting on: everything listed in section 8. The helper layer for a non-coder (double-click `.bat` files, plain-words checks, progress with time left, `START_HERE.txt`) is in ruano-simulator-v2. Study runs use the 21/79 rule with option A for EET.
- The runner produces the 60-run design in §7. Analysis scripts reproduce every reported number from the saved data alone.
- *Done when:* a rehearsal (for example one scenario × four groups × one trial at reduced population) runs end to end. Every trial must trace back to its building version, assumptions, group, fire history, seed and policy checkpoint.

## 6. Engineering practice

- **Bugs.**
  - Every reported bug gets a reproducible starting state and an observable failure.
  - Record the first blocked decision.
  - After the fix, test a second layout as well as the original.
- **Movement quality over total time.** A shorter complete run does not by itself show realistic movement. Track wait causes, separation and support alongside total time.
- **Cheap inspection.**
  - Routine runs keep compact metrics.
  - Failures and selected replay cases keep detailed traces.
- **Evidence retention.** Decide before the study what is kept for every final trial: at minimum the run identity, events, per-person outcomes, guidance history and route histories. Also decide which trials keep full position traces.

## 7. Final study design

**Fire scenarios (pp. 53–58).** Each scenario's history comes from an approved FDS run.

| # | Ignition | Notes from the manuscript |
| --- | --- | --- |
| 1 | Electrical Engineering Laboratory 14, 2nd floor, right wing | Shares a common exit with EE Lab 8 and EE Lab 9 |
| 2 | Computer Laboratory B, 3rd floor, right wing | Main exit next to the front-right stairwell |
| 3 | Machine Shop, 1st floor, left wing | Back exit normally padlocked; usable exit near the fire |
| 4 | Ground-floor electrical room + Room 307 | Randomly drawn in the manuscript; now fixed. Electrical room normally unoccupied. |
| 5 | Room 44 (4th floor) + Room 59 (5th floor) | Randomly drawn in the manuscript; now fixed. Room 59 cuts off the right-wing stair for part of the 5th floor. |

**Groups (pp. 59–60).** All four groups share the same movement engine, body sizes, starting occupants, fire history, information and exits.

| Group | How occupants choose a route |
| --- | --- |
| Static, non-ML | Follow the official assigned route. Where it becomes unusable, follow Dijkstra guidance. |
| Static, ML | Follow the same assignment. Where it becomes unusable, follow the frozen DQN's guidance. |
| Dynamic, non-ML | Follow Dijkstra guidance from the start, updated every 5 s. |
| Dynamic, ML | Follow the frozen DQN's guidance from the start, updated every 5 s. |

A route becomes *unusable* when it is blocked or passes a region closed by the unsafe-to-pass limits. The manuscript's examples are path blockage, toxic gas and no visibility (p. 59).

The static groups cannot run their final trials until the official assignments are provided (Q8).

**Trials.**
- 5 scenarios × 4 groups × 3 trials = 60 runs at 2,919 occupants.
- Each trial has its own seed. The seed sets where people start in their rooms, who is male or female, and who is in the first 21%.
- Within a scenario and trial, all four groups use the same seed. The fire history is the same for all three trials.

**Outcomes recorded per run.**
- Each person's route, reroutes (with count and cause) and arrival time.
- Completion status, the number of people still inside, and where they are.
- **Estimated Evacuation Time (EET):** time from the alarm until the last person passes through one of the five exits.
- A run still going at the 30-minute limit is stopped and marked *incomplete*. It records how many people remain and where.
- **Route-determination time:** wall-clock time for each 5 s guidance update in the two dynamic groups, measured on the same hardware. It excludes training, FDS, rendering and file writes.

**Analysis (pp. 64–66).**
- Means and standard deviations for each group and each scenario.
- **EET:** two-way ANOVA covering routing strategy, intelligence type and their interaction, at α = 0.05. The proposed analysis accounts for each matched scenario/trial set. Ask the adviser to approve a blocked or repeated-measures analysis for the two factors and their interaction before running the study.
- **Route-determination time:** the manuscript specifies an independent-samples t-test at α = 0.05. The planned inputs create 15 matched pairs of run means. Recommend a paired comparison with the adviser reviewing scenario effects, assumptions and any manuscript amendment before the trials. Time one full update of all signs on the same hardware and report per-update timings descriptively. [NIST on paired observations](https://www.itl.nist.gov/div898/handbook/prc/section3/prc311.htm)
- **Incomplete runs:** reported separately, with the number of people remaining. Their EET is never invented. Before final trials, agree how to report completion per group and analyze cutoff-censored times. Report completed-run EET summaries with their denominators and avoid a complete-case significance claim when failures differ by group.
- **Egress capacity, travel distance and occupant flow** (research question 3, pp. 11–12) are reviewed with the adviser against the applicable NFPA 101 criteria. Stair capacity is assessed against the IBC formula on p. 48.
- **Deliverables:**
  - trial-level CSVs with units, scenario, group, seed and versions
  - a reproducible results table
  - recordable 2D/3D replays

## 8. Team inputs still needed

Milestones 1–5 can proceed now. The study needs these first:

- **Official evacuation route assignments** for the static groups (Q8).
- **Hazard-assessment obstruction data** (Q9).
- **Adviser confirmation** of the provisional items:
  - body width (Q4)
  - unsafe-to-pass limits (Q10)
  - DQN training set and method (Q11, Q14)
  - analysis rules (Q16, Q17)
- **Reviewed FDS input files** for the five study fires, plus the training and check fires.
- **The borrowed computer** (Ryzen 5 5600, 16 GB, Windows) for the heavy jobs: the FDS fires, DQN training and the 60 study runs. A 30 s test fire took 5 minutes on the development laptop, and one 2,919-person run takes 1.6 to 2.4 hours there.

## 9. Questions and decisions

| # | Question | Answer or working default | Status |
| --- | --- | --- | --- |
| Q1 | When a stair or hallway gets crowded, block entry or flag it? | Flag it in the results | **Decided** |
| Q2 | Should people slow down in crowds? How is stair speed measured? | Include the SFPE slowdown. 0.44 m/s on steps only, along the slope; landings at flat speed. | **Decided** |
| Q3 | Male/female split? | Random, 50% each | **Decided** |
| Q4 | How wide is a person, and what gap do people keep? | Men 0.45 m, women 0.40 m (Filipino worker data); 0.05 m gap | **Provisional.** Confirm the source or measure students. |
| Q5 | Where are people at the alarm? | In their rooms, filled by usable area | **Decided** (rooms) / **Provisional** (area weighting) |
| Q6 | When does the clock start, and is there an alarm delay? | Alarm at fire start, no delay | **Decided** |
| Q7 | What does "meeting" mean, and who can trigger others? | Same room, or within 10 m on the same floor, of anyone already moving (chain). They start instantly. | **Decided** (instant) / **Provisional** (meeting definition, who triggers) |
| Q8 | Official routes, allowed exits, where "out" is? | Five Blender exits; out once through one. Official routes not yet given. | **Decided** (exits) / **Open** (routes) |
| Q9 | Obstruction data? | Added later | **Open** |
| Q10 | When is a place too smoky, hot or toxic to pass? | Swedish BBRAD 3 limits at 2 m height (§4). FDS gives the conditions; these limits decide when they are unsafe. The manuscript gives no values. | **Provisional** |
| Q11 | Which practice fires does the AI learn from? | About 12 training and 3 check fires in non-study rooms; study fires never used | **Provisional** |
| Q12 | Does the AI guide each person or control signs? | Signs at decision points (p. 49) | **Provisional** (recommended) |
| Q13 | When can people change route? | Guidance updates every 5 s; people act on it at decision points | **Provisional** (recommended) |
| Q14 | Train on full or simplified simulation? | Fast mode first, then fine-tune and test on the full simulation | **Provisional** (recommended) |
| Q15 | What changes between the three trials? | Seed for start positions, sex and the first 21%; fire fixed | **Provisional** (recommended) |
| Q16 | Account for scenario differences? How to handle unfinished runs? | Account for matched scenario/trial sets, propose a 30-minute limit and predeclare incomplete-run handling | **Decided** (time limit) / **Provisional** (rest) |
| Q17 | Time each decision, or one average per run? | One mean per run, paired by scenario and trial for adviser review | **Provisional** (recommended) |
| Q18 | Which length applies to the supplied Blender model? | 111.5 m at import, with authored proportions preserved | **Decided**, user correction, 28 November 2026 |
| Q19 | How is EET counted when some people are never reached by the 21/79 rule? | Option A: EET is the time the last person who responded got out. People never reached are reported (`never_responded`), not timed. | **Decided** by the user, 3 December 2026 (provisional until the adviser confirms) |

Record each confirmation here, with its date and who gave it, and version any change from the manuscript that the authors approve.

## 10. Where the build and this plan still differ (6 December 2026)

Checked against the v2 code and its tests. None of these needs the team's missing data, so they can be worked on now. They are listed roughly by importance for the thesis.

| Plan item | State in v2 | What to do |
| --- | --- | --- |
| Time step (§4) | 0.04 s, not 0.05 s. The half-step check passes (6 Dec, 750 people, seeds 42, 71, 103). | Nothing. |
| Density rule (M2) | 1.5 m circle, all directions (see §4), not the proposed 1 m forward semicircle. A corridor test of the speed it gives is in `tests/test_checks.py`. | Recommended: keep the circle. It is what the full-crowd checks were passed with; changing it means repeating all of them. Adviser to confirm. |
| Wait causes (M2) | Recorded since 6 Dec (`ruano/waits.py`): once a second for everyone standing still. 0.2% of the standing time in the 2,919-person runs has no cause found. | Nothing. |
| M1 and M2 hand-checked tests | Done: flat and stair speed checks (pp. 60–61, `tests/test_speeds.py`), same seed identical, mirrored doorway (tolerance 5% of the time, 1 s per person, chosen by us), blocked queue release (also at a stair merge with a second stream), saved run reopens, density corridor. Stair walks are within 0.5 to 0.9% of the hand sum (the speed of the new ground applies at once, decided 5 Dec). One person over four floors (F5-S03, rear-negative-x to exit 2 since 6 Dec): 113.5 s; flights and floor walking by hand 107.0 s, plus about 6.5 s for the four landings. | Nothing. |
| Start patterns (M5) | `normal`, `concentrated` and `held-out` exist since 6 Dec; only `normal` has been run at full size. The factors are made up (placeholders.md). **Decided 6 Dec 2026 (user): not needed, because the thesis does not ask for them; they stay unrun.** | Nothing, unless the adviser asks. If asked, run them on the stronger computer (about 5 hours each set here). |
| Qualification measures (M5) | In every result (`diagnostics.measures`): travel distance, flow per exit, crossings per doorway, positions off the floor, peak memory. The 750, 1,000 and 2,919 results of 6 Dec have them. | Nothing. |
| Guidance shown in replays (M4) | Built 5 Dec: guided results save where every sign points (`ruano/signs.py`, only changes) and Egress draws arrows (`Signs` button). All signs are now read inside the timed guidance update, as a full update. Static groups show the backup signs only; official routes are not drawn until the team gives them. The manuscript asks for a recording of each simulation with routes and route changes (p. 63): keep positions (`--traces`) for study runs to be recorded. | Draw the official routes once given. |

## 11. Working rules for whoever continues

These come from the user and from what went wrong before.

- **Explain in very simple words.** The user is not a programmer. Use short sentences and analogies, and keep the jargon out.
- **Ask before starting new or heavy work.** Report what finished and what you suggest next, then wait for a yes.
- **The Blender model is 1:1 with the real building and is never edited.** Fixes to the walkable map go in `data/building/v2-navigation-corrections.json`, with provenance.
- **Do not build parts that need missing data** (official routes, obstruction data). Build everything else.
- **Every bug gets a small test that fails first.** No fix is accepted on one seed: judge on 42, 71 and 103.
- **A movement fix is done only when the full crowd passes.** Two fixes on 4 Dec each passed their small test and still caused the next jam at 2,919 people. After any change to `crowd.py`, `world.py` or `stairs.py`, run 750 people on three seeds at least, and 2,919 people before calling M5 done.
- **Heavy jobs go to the borrowed computer** (§8). The development laptop has 8 GB; at most two 2,919-person runs fit at once.
- **Keep the notes current.** Results go in handover.md, movement rules in DESIGN.md, made-up values in placeholders.md, and decisions in §9 of this plan.

---

## Appendix A: Storage housekeeping (outside the build)

This work is separate from the build order. It does not involve the new app.

- Keep the delivered assets, papers and research evidence identifiable.
- Cleanup completed on 28 November 2026. Old replay files and training checkpoints were removed. The verified old source archive, study inputs, CSV results and research notes were retained.
- Review any proposed deletion separately before carrying it out.
