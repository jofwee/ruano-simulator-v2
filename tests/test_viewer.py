"""The replay app (viewer/) must run from the v2 folder alone, so it can travel to another computer with it."""
import json
import sys
import unittest
from pathlib import Path

VIEWER = Path(__file__).resolve().parent.parent / "viewer"
sys.path.insert(0, str(VIEWER))
import app                                                     # noqa: E402  (the viewer's own app.py)


class ViewerTests(unittest.TestCase):
    def test_it_reads_only_files_inside_the_v2_folder(self):
        project = VIEWER.parent
        for path in (app.BUILDING, app.VIEWER_DATA, app.WALK_AREAS, VIEWER / "web" / "index.html"):
            self.assertTrue(path.exists(), path)
            self.assertIn(project, path.resolve().parents)

    def test_the_store_loads_the_building(self):
        store = app.RunStore(VIEWER)
        self.assertEqual(len({row["staircase"] for row in store.geometry["treads"]}), 7)
        self.assertEqual(len(store.geometry["floors"]), 5)
        self.assertGreater(len(store.geometry["triangles"]), 1000)
        self.assertEqual(sorted(app.stair_areas()), ["floors", "stairs"])

    def test_a_crowd_replay_is_sent_as_its_saved_file(self):
        replays = sorted(app.REPLAYS.glob("v2-school-*.json"), key=lambda path: path.stat().st_size)
        if not replays:
            self.skipTest("no replays in viewer/replays (a git copy has none)")
        store = app.RunStore(VIEWER)
        run_id = json.loads(replays[0].read_text(encoding="utf-8"))["id"]
        self.assertEqual(store.crowd_file(run_id), replays[0])
        self.assertIn(run_id, [record["id"] for record in store.list()])
        self.assertIsNone(store.crowd_file("school-no-such-run"))

    def test_the_page_has_no_single_walker_or_longest_wait_controls(self):
        page = (VIEWER / "web" / "index.html").read_text(encoding="utf-8")
        script = (VIEWER / "web" / "app.js").read_text(encoding="utf-8")
        for removed in ("new-run", "longest-wait", "/api/options"):
            self.assertNotIn(removed, page + script)


if __name__ == "__main__":
    unittest.main()
