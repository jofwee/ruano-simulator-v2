"""Put finished results where the replay app (viewer/app.py) can open them.

    python tools/publish_to_viewer.py runs/results/v2-school-ruano-v2-building-2919-seed-42.json
    python tools/publish_to_viewer.py FILE --title "Seed 42, 2,919 people" --full

By default the positions are thinned to about one a second and the copy is named `...-replay.json`: a
2,919-person result is about 190 MB, and a replay is about 43 MB and opens quickly. `--full` copies the
file as it is. Files go to viewer/replays; nothing else is changed. Restart the app to see new titles.
"""
import argparse
import json
import shutil
from pathlib import Path

REPLAYS = Path(__file__).resolve().parent.parent / "viewer" / "replays"
EVERY_S = 1.0


def thin(positions):
    """About one position a second, always keeping the first, the last and every change of floor."""
    kept = [positions[0]]
    for i, point in enumerate(positions[1:], 1):
        if point["time_s"] >= kept[-1]["time_s"] + EVERY_S - 1e-9 or point["floor"] != kept[-1]["floor"] or i == len(positions) - 1:
            kept.append(point)
    return kept


def publish(source, title=None, full=False):
    if not source.name.startswith("v2-school-"):
        raise SystemExit(f"{source.name}: the viewer only lists files named v2-school-*.json")
    REPLAYS.mkdir(parents=True, exist_ok=True)
    if full:
        target = REPLAYS / source.name
        shutil.copy2(source, target)
        return target
    data = json.loads(source.read_text(encoding="utf-8"))
    for walker in data.get("walkers", ()):
        if walker.get("positions"):
            walker["positions"] = thin(walker["positions"])
    data["id"] += "-replay"
    data["title"] = title or f"{data['title']} (replay)"
    target = REPLAYS / f"{source.stem}-replay.json"
    target.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--title", help="the name shown in the app's list (only with one file)")
    parser.add_argument("--full", action="store_true", help="copy the file unchanged")
    args = parser.parse_args()
    if args.title and len(args.files) > 1:
        parser.error("--title works with one file at a time")
    for file in args.files:
        target = publish(file, args.title, args.full)
        print("published", file.name, "->", target, f"({target.stat().st_size // 1_000_000} MB)")
