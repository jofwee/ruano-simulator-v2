"""Egress, the local replay app for the Ruano evacuation simulator (v2).

Run with `python viewer/app.py --port 8789` from the ruano-simulator-v2 folder, or double-click
6-SHOW-REPLAYS.bat. It reads the shared building data in ../data/building, its own small files in
./data, and opens every replay file in ./replays (put them there with tools/publish_to_viewer.py).
"""

import argparse
import csv
import io
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
from urllib.parse import urlsplit

from audit_routes import navigation_faces


ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent                                   # the ruano-simulator-v2 folder
BUILDING = PROJECT / "data" / "building"                # the building data the simulator itself uses
VIEWER_DATA = ROOT / "data"                             # files only the viewer needs
REPLAYS = ROOT / "replays"
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
RUN_PATH = re.compile(r"/api/runs/([a-zA-Z0-9-]+)(?:/(results|events)\.csv)?$")
WALK_AREAS = VIEWER_DATA / "v2-walk-areas.json"


def stair_areas():
    """Everywhere people can stand in the v2 simulation, so the viewer can fill it in."""
    if not WALK_AREAS.exists():
        return {"floors": {}, "stairs": []}
    return json.loads(WALK_AREAS.read_text(encoding="utf-8"))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def run_summary(record):
    return {key: record.get(key) for key in ("id", "title", "status", "exit", "starting_floor",
                                             "arrival_time_s", "space_id")}


def csv_output(record, kind):
    output = io.StringIO(newline="")
    if kind == "events":
        header = ("run_id", "walker_id", "event", "time_s", "floor", "staircase", "exit")
        rows = [[record["id"], event.get("walker", 1), *(event.get(column, "") for column in header[2:])]
                for event in record["events"]]
    else:
        header = ("run_id", "walker_id", "status", "starting_space", "starting_floor", "exit",
                  "arrival_time_s", "evacuation_boundary", "source_sha256")
        people = record.get("walkers") or [record]
        rows = [[record["id"], person["id"] if "walkers" in record else 1,
                 "completed" if person["arrival_time_s"] is not None else record["status"],
                 person.get("space_id", person.get("group", "")), person["starting_floor"],
                 person.get("exit", record["exit"]), person["arrival_time_s"], record["stop"], record["source_sha256"]]
                for person in people]
    writer = csv.writer(output)
    writer.writerow(header)
    writer.writerows(rows)
    return output.getvalue().encode("utf-8")


class RunStore:
    """The building drawing and the crowd replays in ./replays."""
    def __init__(self, root):
        self.root = root
        self.building = root.parent / "data" / "building"
        REPLAYS.mkdir(parents=True, exist_ok=True)
        routes = read_json(self.building / "v2-route-audit.json")
        mesh = read_json(self.building / "v2-mesh.json")
        faces, correction_hash = navigation_faces(
            mesh, self.building, expected_hash=routes["navigation_corrections_sha256"]
        )
        stair_data = read_json(self.building / "v2-stairs.json")
        landing_path = self.building / "v2-stair-landing-dimensions.json"
        landing_data = read_json(landing_path) if landing_path.is_file() else {}
        self.geometry = {
            "source_sha256": mesh["source"]["sha256"], "bounds": [mesh["minimum_m"], mesh["maximum_m"]],
            "navigation_corrections_sha256": correction_hash,
            "floors": read_json(self.building / "v2-surface-audit.json")["provisional_floor_levels"],
            "exits": routes["exits"],
            "treads": [dict(connection, staircase=stair["id"]) for stair in stair_data["staircases"]
                       for connection in stair["floor_connections"]],
            "landings": (landing_data["landings"]
                         if landing_data.get("source_sha256") == mesh["source"]["sha256"] else []),
            "triangles": [[name, tri] for name, _, tri in faces],
        }
        self.crowd_paths = {}
        self.crowd_summaries = {}
        self.refresh_crowd_runs()

    def refresh_crowd_runs(self):
        crowd_files = tuple(REPLAYS.glob("v2-school-*.json"))
        known = set(self.crowd_paths.values())
        for crowd_file in sorted(set(crowd_files) - known):
            summary = run_summary(read_json(crowd_file))
            run_id = summary["id"]
            self.crowd_paths[run_id] = crowd_file
            self.crowd_summaries[run_id] = summary

    def crowd_file(self, run_id):
        """The replay file of a crowd run, sent as it is: reading and re-writing 40 MB of JSON took most of the
        3 seconds a 2,919-person replay needed to open."""
        if run_id not in self.crowd_paths and run_id.startswith("school-"):
            self.refresh_crowd_runs()
        return self.crowd_paths.get(run_id)

    def get(self, run_id):
        path = self.crowd_file(run_id)
        return read_json(path) if path else None

    def list(self):
        self.refresh_crowd_runs()
        return list(self.crowd_summaries.values())


class Handler(BaseHTTPRequestHandler):
    def respond(self, status, data, content_type, download=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
        self.end_headers()
        self.wfile.write(data)

    def json(self, data, status=200):
        self.respond(status, json.dumps(data, separators=(",", ":")).encode(), "application/json")

    def do_GET(self):
        path = urlsplit(self.path).path
        store = self.server.store
        if path in ASSETS:
            file, mime = ASSETS[path]
            self.respond(200, (store.root / "web" / file).read_bytes(), mime)
        elif path == "/api/geometry":
            self.json(store.geometry)
        elif path == "/api/stair-areas":
            self.json(stair_areas())
        elif path == "/api/runs":
            self.json(store.list())
        elif match := RUN_PATH.fullmatch(path):
            run_id, kind = match.groups()
            if not kind and (crowd := store.crowd_file(run_id)):
                self.respond(200, crowd.read_bytes(), "application/json")
                return
            record = store.get(run_id)
            if record is None:
                self.json({"error": "Run not found."}, 404)
            elif kind:
                if record["status"] not in ("completed", "incomplete"):
                    self.json({"error": "The run has no replay results yet."}, 409)
                else:
                    self.respond(200, csv_output(record, kind), "text/csv; charset=utf-8", f"{run_id}-{kind}.csv")
            else:
                self.json(record)
        else:
            self.json({"error": "Page not found."}, 404)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    server = ThreadingHTTPServer(("127.0.0.1", parser.parse_args().port), Handler)
    server.store = RunStore(ROOT)
    print(f"Ruano replay ready at http://127.0.0.1:{server.server_port}", flush=True)
    with server:
        server.serve_forever()


if __name__ == "__main__":
    main()
