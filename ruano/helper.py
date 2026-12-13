"""Plain-words helpers for the double-click files (no coding needed).

    python -m ruano.helper workers     # prints how many runs this computer can do at the same time
    python -m ruano.helper ready       # says in plain words whether the 60 runs can start, and what is missing
    python -m ruano.helper progress    # "23 of 60 runs done, about 31 hours left"
    python -m ruano.helper fires       # which FDS fire files exist and which are already run

`ready` exits with 0 only when everything the 60 runs need exists.
"""
import csv
import os
import sys
import time
from pathlib import Path

from .preflight import GB, PER_RUN_GB, ROOT

STUDY = ROOT / "runs" / "study"
CHECKPOINT = ROOT / "runs" / "checkpoints" / "final"
FDS_INPUT = ROOT / "data" / "fds-input"
TOTAL_TRIALS = 60
QUICK_STATUS = ROOT / "runs" / "progress.txt"


def workers():
    import psutil
    memory, cores = psutil.virtual_memory().total / GB, os.cpu_count() or 1
    return max(1, min(cores - 1, int(memory * .7 / PER_RUN_GB)))


def missing():
    """Everything the 60 runs need that does not exist yet, as sentences a non-coder can act on."""
    from .study import FDS, scenarios
    problems = []
    for number, row in scenarios().items():
        if not (FDS / row["fds_folder"]).is_dir():
            problems.append(f"Fire {number} has no FDS output yet. Expected a folder: data\\fds\\{row['fds_folder']}. "
                            f"Run 3-RUN-FIRES.bat after the team has put the fire's .fds file in data\\fds-input.")
    if not (ROOT / "data" / "official-routes.json").is_file():
        problems.append("The official evacuation routes file is missing: data\\official-routes.json. Ask the research team for it.")
    if not (CHECKPOINT / "checkpoint.json").is_file():
        problems.append("The trained AI is missing: runs\\checkpoints\\final. It is made by training on the real FDS training fires "
                        "(see START_HERE.txt, step 'Train the AI').")
    return problems


def ready():
    problems = missing()
    if not problems:
        print("Everything the 60 runs need is here. You can run 4-RUN-STUDY.bat.")
        return 0
    print("The 60 runs cannot start yet. Still missing:")
    for line in problems:
        print(f"  - {line}")
    print("\nNothing is broken. These come from the research team, not from this computer.")
    return 1


def progress():
    done_rows, wall = [], 0.
    for csv_file in [STUDY / "trials.csv", *STUDY.glob("trials-w*.csv")]:
        if csv_file.is_file():
            with csv_file.open(encoding="utf-8") as handle:
                done_rows += list(csv.DictReader(handle))
    names = {r["trial_id"] for r in done_rows}
    walls = [float(r["wall_s"]) for r in done_rows if r.get("wall_s")]
    left = TOTAL_TRIALS - len(names)
    text = f"{len(names)} of {TOTAL_TRIALS} runs done."
    if walls and left:
        per_run = sum(walls) / len(walls)
        hours = per_run * left / max(1, workers()) / 3600
        text += f" About {hours:.0f} hours left at this speed (each run took about {per_run / 60:.0f} minutes)."
    elif not left:
        text += " All done. Run 5-SHOW-RESULTS.bat."
    incomplete = sum(1 for r in done_rows if r.get("status") != "completed")
    if incomplete:
        text += f" {incomplete} runs ended incomplete (people left inside); that is a result, not an error."
    text += f" (checked {time.strftime('%d %b %H:%M')})"
    print(text)
    QUICK_STATUS.parent.mkdir(parents=True, exist_ok=True)
    QUICK_STATUS.write_text(text + "\n", encoding="utf-8")
    return 0


def fires():
    from .study import FDS
    files = sorted(FDS_INPUT.glob("*.fds")) if FDS_INPUT.is_dir() else []
    if not files:
        print("No fire files found yet in data\\fds-input. The research team writes the .fds files and the adviser reviews them. "
              "Put them there, then run this again.")
        return 1
    for file in files:
        state = "already run" if (FDS / file.stem).is_dir() and any((FDS / file.stem).glob("*.sf")) else "to run"
        print(f"{file.name}: {state}")
    return 0


def main(argv=None):
    command = (argv or sys.argv[1:] or ["ready"])[0]
    table = {"workers": lambda: print(workers()) or 0, "ready": ready, "progress": progress, "fires": fires}
    if command not in table:
        print(__doc__)
        return 2
    return table[command]()


if __name__ == "__main__":
    sys.exit(main())
