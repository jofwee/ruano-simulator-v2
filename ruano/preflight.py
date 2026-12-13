"""Check a computer (and this folder) before the long jobs. Nothing here changes any file.

    python -m ruano.preflight           # the checks
    python -m ruano.preflight --smoke   # also run a 60-second rehearsal trial to prove the whole chain works

It prints what is ready, what is missing and how many runs can share this computer.
"""
import argparse
import os
import platform
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GB = 1e9
PER_RUN_GB = 2.5            # 2,919-person runs peaked at 1.6 to 2.2 GB (Dec 2026, positions kept); the rest is margin


def check():
    rows = []

    def add(name, ok, detail, needed=True):
        rows.append(("OK" if ok else ("MISSING" if needed else "later"), name, detail))

    add("Python 3.12", sys.version_info[:2] == (3, 12), platform.python_version())
    for module in ("jupedsim", "shapely", "numpy", "torch", "pandas", "scipy", "statsmodels", "fdsreader", "psutil", "tabulate"):
        try:
            imported = __import__(module)
            add(f"library {module}", True, getattr(imported, "__version__", ""))
        except Exception as error:
            add(f"library {module}", False, f"not installed ({error.__class__.__name__}); run python -m pip install -r requirements.txt")
    try:
        from .building import Building, read
        building = Building()
        add("building data matches the Blender file", read("route-audit")["source_sha256"] == building.source_sha256, building.source_sha256[:12])
    except Exception as error:
        add("building data", False, str(error))
    fds = shutil.which("fds") or next(iter(ROOT.glob("external/fds/**/fds.exe")), None)
    add("FDS (fire simulator)", bool(fds), str(fds) if fds else "not found: unpack FDS into external/fds or install it", needed=False)
    try:
        import psutil
        memory, cores = psutil.virtual_memory().total / GB, os.cpu_count() or 1
        free = shutil.disk_usage(ROOT).free / GB
        add("memory", memory >= 8, f"{memory:.0f} GB")
        add("disk space for 60 runs (about 11 GB if positions are kept, 1 GB if not)", free >= 20, f"{free:.0f} GB free")
        workers = max(1, min(cores - 1, int(memory * .7 / PER_RUN_GB)))
        rows.append(("OK", "runs at the same time", f"{workers} (cores {cores}, memory {memory:.0f} GB, about {PER_RUN_GB} GB per run)"))
    except Exception:
        pass
    from .study import FDS, scenarios
    for number, row in scenarios().items():
        folder = FDS / row["fds_folder"]
        add(f"FDS output, scenario {number}", folder.is_dir(), str(folder), needed=False)
    add("official evacuation routes (static groups)", (ROOT / "data" / "official-routes.json").is_file(),
        "data/official-routes.json (not given yet, plan.md Q8)", needed=False)
    add("frozen DQN checkpoint (ML groups)", any(ROOT.glob("runs/checkpoints/*/checkpoint.json")),
        "train one with python -m ruano.dqn train, after the real FDS training fires exist", needed=False)
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args(argv)
    rows = check()
    width = max(len(name) for _, name, _ in rows)
    for status, name, detail in rows:
        print(f"{status:8} {name.ljust(width)}  {detail}")
    if args.smoke:
        import tempfile
        from . import study
        with tempfile.TemporaryDirectory() as folder:
            row = study.run_trial(1, "dynamic-dijkstra", 1, count=60, fire="synthetic", response="all", out=folder, limit=300.)
            print(f"smoke trial: {row['status']}, {row['arrived']} of {row['people']} out, {row['wall_s']} s")
    return 0 if all(status != "MISSING" for status, _, _ in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
