# What each FDS fire must save (so the simulator can read it)

Give this page to whoever writes the FDS input files. If one item is missing the fire still runs in FDS,
but the simulator cannot use it. `python -m ruano.preflight` will say which floor or quantity is missing.

1. **Same coordinates as the building model.** FDS x, y and z must match the Blender/Egress building, or
   the closed areas land in the wrong place. If the FDS model is shifted, tell us the shift (x, y, z).
2. **One horizontal slice per floor, about 2 m above that floor's level** (within 0.25 m), for each of these
   four quantities (exact FDS names):
   - `TEMPERATURE`
   - `SOOT VISIBILITY`
   - `CARBON MONOXIDE VOLUME FRACTION`
   - `INTEGRATED INTENSITY` (heat radiation)
   All 5 floors, so 4 quantities x 5 floors = 20 slices per fire.
3. **Save every 5 seconds** (`DT_SLCF = 5`), from the start of the fire to the end of the simulated time
   (at least 1,800 s = the 30-minute limit, unless the team agrees a shorter fire is enough).
4. **Put the output in** `data/fds/scenario-N/` (N = 1 to 5 for the study fires). The folder name for each
   scenario is in `data/scenarios.json` (`fds_folder`).
5. **Fires**: 5 study fires (the scenarios) and, for training the AI, about 12 training and 3 check fires in
   rooms that are NOT one of the five study rooms. One folder of FDS output per fire: training fires in `data/fds/training/train/<name>/`, check fires in `data/fds/training/check/<name>/`.
6. **The adviser reviews the FDS input files** before the runs start. Safety limits used by the simulator
   (visibility, temperature, CO, radiation) are placeholders until the adviser confirms them
   (see `placeholders.md`).

You do not need Smokeview for the simulator. It is only for looking at the fire yourself.
