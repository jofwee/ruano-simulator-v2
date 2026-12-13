import csv
import random
import shutil
import tempfile
import unittest
from pathlib import Path

from ruano import analysis
from ruano.study import COLUMNS, GROUPS, trial_seed


def fake_rows(effect=0., complete=True):
    rng = random.Random(1)
    rows = []
    for scenario in range(1, 6):
        for trial in range(1, 4):
            for group in GROUPS:
                eet = 600 + 40 * scenario + (effect if group.endswith("dqn") else 0) + rng.gauss(0, 10)
                row = {c: "" for c in COLUMNS}
                row.update(trial_id=f"s{scenario}-{group}-t{trial}", scenario=scenario, group=group, trial=trial,
                           seed=trial_seed(scenario, trial), people=2919, status="completed", eet_s=round(eet, 1), arrived=2919,
                           remaining=0, never_responded=0, reroutes=100, route_update_mean_ms=300 if "dijkstra" in group else 3 if "dqn" in group else 0,
                           placeholders="", limits_status="provisional")
                if not complete and group == "static-dqn" and trial == 3:
                    row.update(status="incomplete", eet_s="", remaining=40, arrived=2879)
                rows.append(row)
    return rows


class AnalysisTests(unittest.TestCase):
    def run_analysis(self, rows):
        folder = Path(tempfile.mkdtemp())
        try:
            with (folder / "trials.csv").open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, COLUMNS)
                writer.writeheader()
                writer.writerows(rows)
            frame = analysis.load(folder / "trials.csv")
            return analysis.report(frame)
        finally:
            shutil.rmtree(folder)

    def test_a_planted_effect_of_intelligence_is_found_and_the_report_has_every_section(self):
        text, by_group, by_scenario, table, tests = self.run_analysis(fake_rows(effect=-60.))
        self.assertTrue(table.loc["C(intelligence)", "significant_at_0.05"])
        self.assertFalse(table.loc["C(strategy)", "significant_at_0.05"])
        self.assertEqual(tests["pairs"], 15)
        self.assertLess(tests["paired_p"], .05)
        for heading in ("## By group", "## Two-way ANOVA", "## Route-determination time"):
            self.assertIn(heading, text)

    def test_no_effect_is_not_called_significant(self):
        _, _, _, table, _ = self.run_analysis(fake_rows(effect=0.))
        self.assertFalse(table.loc["C(intelligence)", "significant_at_0.05"])

    def test_an_incomplete_run_has_no_eet_and_the_report_warns_about_complete_case_claims(self):
        text, by_group, _, _, _ = self.run_analysis(fake_rows(complete=False))
        self.assertEqual(by_group.loc["static-dqn", "completed"], 10)
        self.assertEqual(by_group.loc["static-dqn", "people_left"], 200)
        self.assertIn("complete-case", text)


if __name__ == "__main__":
    unittest.main()
