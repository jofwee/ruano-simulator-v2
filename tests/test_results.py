"""Every result file says which code, building data and main settings made it (plan.md section 3)."""
import json
import tempfile
import unittest
from pathlib import Path

from ruano import results
from ruano.people import Person
from ruano.world import World


class RunIdentityTests(unittest.TestCase):
    def test_a_result_file_says_which_code_data_and_settings_made_it(self):
        world = World()
        world.start(Person(1, .225, 1.95), (-38.82, 10.75), 3, "front-negative-x", 1)
        with tempfile.TemporaryDirectory() as folder:
            path = results.write(world, "school-test", "test", 42, 1, folder=Path(folder))
            made_by = json.loads(path.read_text(encoding="utf-8"))["made_by"]
        self.assertEqual(made_by["code_version"], results.CODE_VERSION)
        self.assertEqual(len(made_by["building_data_version"]), 12)
        self.assertEqual(made_by["settings"]["time_step_s"], world.dt)
        self.assertIs(made_by["settings"]["crowd_slowdown"], True)
        self.assertEqual(made_by["libraries"]["jupedsim"][:3], "1.4")

    def test_the_version_changes_with_the_content_but_not_with_windows_line_endings(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "walk.py"
            source.write_bytes(b"speed = 1\nstep = 2\n")
            unix = results.fingerprint(Path(folder), "*.py")
            source.write_bytes(b"speed = 1\r\nstep = 2\r\n")
            self.assertEqual(results.fingerprint(Path(folder), "*.py"), unix)
            source.write_bytes(b"speed = 3\nstep = 2\n")
            self.assertNotEqual(results.fingerprint(Path(folder), "*.py"), unix)


if __name__ == "__main__":
    unittest.main()
