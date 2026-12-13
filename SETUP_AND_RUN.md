# Running the heavy jobs on another computer

This folder is the whole project. Copy it (or the zip of it) to the other Windows computer. Nothing in the
code needs editing. The only thing that changes between computers is how many runs go at the same time.

**If the project came from git:** the fire simulator (FDS 6.11.2) is not in git, because its files are too
large for GitHub. Copy the `external` folder (about 250 MB) from the original computer into this folder, so
that `external\fds\fds.exe` exists. Only the fire jobs need it.

## 1. One-time setup (about 10 minutes)

1. Install Python 3.12 from python.org (tick "Add python.exe to PATH").
2. Open PowerShell in this folder and run:

   ```powershell
   powershell -ExecutionPolicy Bypass -File tools\setup.ps1
   ```

   It makes the `.venv` folder, installs the libraries and prints a check list. `OK` means ready, `MISSING`
   means fix it, `later` means that input does not exist yet (see section 3).
3. Run the 60-second proof that the whole chain works:

   ```powershell
   .\.venv\Scripts\python.exe -m ruano.preflight --smoke
   ```

## 2. What the heavy jobs are

| Job | Command | When it can run |
| --- | --- | --- |
| The 5 study fires (FDS) | `powershell -File tools\run_fds.ps1 -InputFile data\fds-input\scenario-1.fds -Name scenario-1` (one per fire) | After the team writes and the adviser reviews the FDS input files |
| Training and check fires for the AI | same, with their own input files | Same |
| Train the AI (DQN) | `.\.venv\Scripts\python.exe -m ruano.dqn train --episodes 2000 --fires-dir data\fds\training --out runs\checkpoints\final` | After the training fires exist: one folder per fire in `data\fds\training\train\` (about 12) and `data\fds\training\check\` (about 3). Without `--fires-dir` it uses made-up fires and says so. |
| The 60 study runs | `powershell -File tools\run_study.ps1 -Workers 4 -Checkpoint runs\checkpoints\final` | After the fires, the checkpoint and the official routes exist |
| Analysis | `.\.venv\Scripts\python.exe -m ruano.analysis runs\study\trials.csv` | After the runs |

Every job can be stopped and started again. Finished runs are skipped, and the AI training continues from its
last save (every 10 episodes; run the same command again). Add `--threads N` to the training command to limit how
many processor cores it uses.

## 3. What is still missing (nothing is invented)

- **FDS input and output** for the 5 study fires, and for about 12 training and 3 check fires. Put each run's
  FDS output in `data\fds\scenario-N\` (the runner looks there). Without it the runner stops with
  `MissingFireData`.
- **Official evacuation routes** for the two static groups, in `data\official-routes.json` (Q8). Without it
  the two static groups stop with `MissingOfficialRoutes`. The two dynamic groups do not need it.
- **Obstruction data** from the hazard assessment (Q9). It is added as building data when the team gives it.
- **Adviser sign-off** on the placeholder limits and analysis rules (listed in `placeholders.md`). Every
  result names the limits it used.
- **Which exit is the padlocked back exit** in scenario 3 (`data\scenarios.json`, `locked_exits`).

## 4. How many runs at the same time

Each 2,919-person run uses one core. Its memory peaked at 1.6 to 2.2 GB (December 2026 runs), so 2.5 GB is
allowed per run. Use `Workers` = the smaller of (cores - 1) and (memory in GB x 0.7 / 2.5). `ruano.preflight`
prints the number. A Ryzen 5 5600 with 16 GB gives 4. One run took 1.4 to 2.7 hours on the development laptop (the
slow ones while it was busy with other work) and may take up to 3, so the 60 runs take roughly 1 to 3 days of running time on such a computer. Keep the computer awake (Settings > Power: never sleep) and turn off automatic restarts
for updates while the job runs.

## 5. Where things end up

- `runs\study\trials.csv`: one row per trial (identity, settings, outcome, versions, placeholders used).
- `runs\study\json\`: one result file per trial, replayable in the Egress viewer. The paper asks for a recording of
  each run (p. 63), so positions are kept: about 180 MB each, about 11 GB for the 60 (they zip much smaller).
  `tools\run_study.ps1 -NoPositions` leaves them out; those runs cannot be replayed.
- `runs\study\analysis.md` and the `analysis-*.csv` tables.
- **The replay app (Egress) is part of this folder.** Double-click `6-SHOW-REPLAYS.bat` (it uses the `.venv` that `1-SETUP.bat`
  made). It opens http://127.0.0.1:8789/ and lists what is in `viewer\replays`. To add a run:
  `.\.venv\Scripts\python.exe tools\publish_to_viewer.py runs\study\json\FILE.json --title "Scenario 1, group A"`
  (a thinned copy of about 40 MB; `--full` copies the whole file), then restart the app.
- `runs\checkpoints\<id>\`: the frozen AI (weights, hash and a record of what it trained on).
- The FDS checklist for your team: `FDS_CHECKLIST.md`.

- Easy mode: see `START_HERE.txt` (double-click `.bat` files, no typing). This page is the detailed version.
