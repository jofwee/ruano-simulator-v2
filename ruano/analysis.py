"""Reproduce every reported number from the saved trial rows (plan.md 6c and section 7, "Analysis").

    python -m ruano.analysis runs/study/trials.csv

Reads only the trial CSV that the runner wrote. Writes tables and a short report next to it:

- means and standard deviations of EET for each group and each scenario (completed runs only, with the
  denominators, because an incomplete run has no EET and none is invented);
- the two-way ANOVA on EET: routing strategy (static, dynamic), intelligence (non-ML, ML) and their
  interaction, at alpha = 0.05, with the matched scenario as a blocking factor. This is the PROPOSED analysis
  (plan.md Q16/Q17); the adviser has not approved it;
- route-determination time (dynamic groups, mean milliseconds for one full update): the manuscript's
  independent-samples t-test, and the paired t-test the plan recommends, side by side;
- incomplete runs: how many, per group, with the people left. If the groups differ in how many runs finished,
  the report says a complete-case significance claim should not be made.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

ALPHA = .05
STRATEGY = {"static-dijkstra": "static", "static-dqn": "static", "dynamic-dijkstra": "dynamic", "dynamic-dqn": "dynamic"}
INTELLIGENCE = {"static-dijkstra": "non-ML", "static-dqn": "ML", "dynamic-dijkstra": "non-ML", "dynamic-dqn": "ML"}


def load(path):
    frame = pd.read_csv(path)
    frame["strategy"] = frame["group"].map(STRATEGY)
    frame["intelligence"] = frame["group"].map(INTELLIGENCE)
    frame["eet_s"] = pd.to_numeric(frame["eet_s"], errors="coerce")
    frame["placeholders"] = frame["placeholders"].astype(object).fillna("")     # an all-empty column reads as numbers
    return frame


def summarise(frame):
    done = frame[frame["status"] == "completed"]
    by_group = frame.groupby("group").agg(runs=("trial_id", "count"), completed=("status", lambda s: int((s == "completed").sum())),
                                          people_left=("remaining", "sum"), never_responded=("never_responded", "sum"),
                                          reroutes=("reroutes", "mean"))
    eet = done.groupby("group")["eet_s"].agg(["mean", "std"]).rename(columns={"mean": "eet_mean_s", "std": "eet_sd_s"})
    by_scenario = done.groupby(["scenario", "group"])["eet_s"].agg(["count", "mean", "std"]).rename(
        columns={"count": "completed", "mean": "eet_mean_s", "std": "eet_sd_s"})
    return by_group.join(eet), by_scenario


def anova(frame):
    """Two-way ANOVA on EET with the scenario as a block. Needs completed runs in every cell."""
    from statsmodels.formula.api import ols
    from statsmodels.stats.anova import anova_lm
    done = frame[frame["status"] == "completed"]
    cells = done.groupby(["strategy", "intelligence"]).size()
    if len(cells) < 4 or done["scenario"].nunique() < 1 or len(done) <= 5:
        return None, "Not enough completed runs in all four groups for the ANOVA."
    model = ols("eet_s ~ C(strategy) * C(intelligence) + C(scenario)", data=done).fit()
    table = anova_lm(model, typ=2)
    table["significant_at_0.05"] = table["PR(>F)"] < ALPHA
    return table, None


def route_time_tests(frame):
    """Route-determination time of Dijkstra vs the DQN (dynamic groups). 15 matched pairs of run means."""
    from scipy import stats
    dyn = frame[frame["strategy"] == "dynamic"]
    wide = dyn.pivot_table(index=["scenario", "trial"], columns="group", values="route_update_mean_ms")
    if not {"dynamic-dijkstra", "dynamic-dqn"} <= set(wide.columns):
        return None
    pairs = wide[["dynamic-dijkstra", "dynamic-dqn"]].dropna()
    if len(pairs) < 3:
        return None
    a, b = pairs["dynamic-dijkstra"], pairs["dynamic-dqn"]
    independent, paired = stats.ttest_ind(a, b, equal_var=False), stats.ttest_rel(a, b)
    return {"pairs": len(pairs), "dijkstra_mean_ms": float(a.mean()), "dqn_mean_ms": float(b.mean()),
            "independent_t": float(independent.statistic), "independent_p": float(independent.pvalue),
            "paired_t": float(paired.statistic), "paired_p": float(paired.pvalue)}


def report(frame):
    lines = ["# Analysis of the saved trials", ""]
    kinds = sorted(set(frame["placeholders"]) - {""})
    if kinds:
        lines += ["**These rows are rehearsal rows, not study results.** Placeholders used: " + "; ".join(kinds), ""]
    lines += [f"Trials read: {len(frame)}. Limits: {frame['limits_status'].iloc[0] if len(frame) else ''}.", ""]
    by_group, by_scenario = summarise(frame)
    lines += ["## By group", "", by_group.round(2).to_markdown(), "", "## By scenario and group (completed runs)", "", by_scenario.round(2).to_markdown(), ""]
    completed = frame.groupby("group")["status"].apply(lambda s: int((s == "completed").sum()))
    if completed.nunique() > 1:
        lines += ["**The groups finished a different number of runs** (" + ", ".join(f"{g}: {n}" for g, n in completed.items()) +
                  "). A complete-case significance claim should not be made; report completed-run EET with these denominators.", ""]
    table, why = anova(frame)
    lines += ["## Two-way ANOVA on EET (strategy x intelligence, scenario as a block; proposed, not approved)", ""]
    lines += [why] if why else [table.round(4).to_markdown(), ""]
    tests = route_time_tests(frame)
    lines += ["", "## Route-determination time, dynamic groups (mean ms for one full update)", ""]
    if tests is None:
        lines += ["Not enough matched pairs of dynamic Dijkstra and dynamic DQN runs."]
    else:
        lines += [f"- {tests['pairs']} matched pairs. Dijkstra {tests['dijkstra_mean_ms']:.1f} ms, DQN {tests['dqn_mean_ms']:.1f} ms.",
                  f"- Independent-samples t-test (the manuscript's plan): t = {tests['independent_t']:.2f}, p = {tests['independent_p']:.4f}.",
                  f"- Paired t-test (recommended): t = {tests['paired_t']:.2f}, p = {tests['paired_p']:.4f}."]
    return "\n".join(lines) + "\n", by_group, by_scenario, table, tests


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("trials", type=Path)
    args = parser.parse_args(argv)
    frame = load(args.trials)
    text, by_group, by_scenario, table, tests = report(frame)
    folder = args.trials.parent
    by_group.to_csv(folder / "analysis-by-group.csv")
    by_scenario.to_csv(folder / "analysis-by-scenario.csv")
    if table is not None:
        table.to_csv(folder / "analysis-anova.csv")
    (folder / "analysis.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
