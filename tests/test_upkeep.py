"""Checks added in the 10 December 2026 review: a faster routing line that must not change any result, and a
short command-line run that must not overwrite a finished result."""
import io
import random
import sys
import unittest
from contextlib import redirect_stdout
from unittest import mock

from shapely import LineString, Polygon, prepare

from ruano import results, run
from ruano.routing import segment


class SegmentTests(unittest.TestCase):
    def test_the_fast_line_is_exactly_the_shapely_line_and_gives_the_same_answers(self):
        rng = random.Random(1)
        room = Polygon([(0, 0), (6, 0), (6, 2), (2.5, 2), (2.5, 5), (0, 5)])        # an L, so some lines leave it
        prepare(room)
        for _ in range(2000):
            a = (rng.uniform(-1, 7), rng.uniform(-1, 6))
            b = (rng.uniform(-1, 7), rng.uniform(-1, 6))
            fast, slow = segment(a, b), LineString([a, b])
            self.assertTrue(fast.equals_exact(slow, 0))
            self.assertEqual(room.covers(fast), room.covers(slow))


class ShortRunTests(unittest.TestCase):
    def test_a_run_stopped_by_its_time_limit_is_saved_under_its_own_name(self):
        saved = []
        def fake_write(world, name, *args, **kwargs):
            saved.append(name)
            return name
        argv = ["ruano.run", "--count", "4", "--seed", "42", "--limit", "0.5"]
        with mock.patch.object(sys, "argv", argv), mock.patch.object(results, "write", fake_write), redirect_stdout(io.StringIO()):
            run.main()
        self.assertEqual(saved, ["school-ruano-v2-4-seed-42-incomplete-0.5s"])


if __name__ == "__main__":
    unittest.main()
