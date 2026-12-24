"""paper/tables.py number macros.  Run: python3 -m unittest discover -s scoring/tests"""
import os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "paper"))
import tables  # noqa: E402


def run(calls):
    return {"pmxagent_tool_calls": calls}


class NcaToolUse(unittest.TestCase):
    """Runs with >= 1 PMxAgent tool call, summed over the NCA tasks only (issue #15: abstract claim)."""

    def test_sums_nca_tasks_and_ignores_others(self):
        scores = {"T1_nca": {"A1": [run("0")] * 10, "A3": [run("")] * 10},
                  "T3a_messy": {"A1": [run("34"), run("0"), run("0"), run("0"), run("0")]},
                  "T3b_blq": {"A1": [run("0")] * 4 + [run("")]},   # one run without a count: not scanned
                  "T2_case": {"A1": [run("6")] * 10},              # not an NCA task
                  "T3d_oral": {"A1": [run("2")] * 5}}              # not an NCA task
        self.assertEqual(tables.nca_tool_use_macros(scores),
                         ["\\newcommand{\\numNcaAonePmxRuns}{1}", "\\newcommand{\\numNcaAonePmxKnown}{19}"])


class ScorerV1Snapshot(unittest.TestCase):
    """Numbers from the previous scorer (results/scorer_v1/, commit 92d614c), so the paper can report what changed
    without typing a number (logs/deviations.md §29)."""

    def test_arm_and_pair_macros_carry_the_v1_suffix(self):
        arms = [{"task": "T1_nca", "arm": "A1b", "mean": "59.268"}]
        pairs = [{"task": "T1_nca", "comparison": "A2 - A1", "diff": "20.0754", "ci_lo": "0.397", "ci_hi": "49.518"}]
        self.assertEqual(tables.snapshot_macros(arms, pairs, "Vone"),
                         ["\\newcommand{\\numToneAonebAccVone}{59.27}",
                          "\\newcommand{\\numToneAtwoVsAoneVoneDiff}{+20.08}",
                          "\\newcommand{\\numToneAtwoVsAoneVoneCI}{+0.40 to +49.52}"])


class RowOrderRuns(unittest.TestCase):
    def test_counts_runs_scored_by_row_order(self):
        rows = [{"note": tables.score_all.ROW_ORDER}, {"note": ""}, {"note": tables.score_all.ROW_ORDER}, {}]
        self.assertEqual(tables.row_order_runs(rows), 2)


class ManuscriptMacros(unittest.TestCase):
    """Numbers the revised manuscript cites, generated rather than typed (logs/deviations.md §30)."""

    def test_accuracy_split_by_pmxagent_tool_use(self):
        rows = [{"overall": "98", "pmxagent_tool_calls": "3"}, {"overall": "90", "pmxagent_tool_calls": "0"},
                {"overall": "96", "pmxagent_tool_calls": "1"}, {"overall": "80", "pmxagent_tool_calls": ""},
                {"overall": "", "pmxagent_tool_calls": "5"}]   # T2: no accuracy
        self.assertEqual(tables.tool_use_split(rows), {"AccPmxUsed": "97.00", "AccPmxNotUsed": "90.00"})

    def test_run_dates_from_run_ids(self):
        ids = ["A1_T1_nca_r07_20261120-221734", "A0_T1_nca_r01_20260928-120000", "A1b_T1_nca_r01_20261121-150000"]
        self.assertEqual(tables.run_dates(ids), ("28 September 2026", "21 November 2026"))

    def test_t2_inputs_rows(self):
        rows = [{"seed": "42", "n_timepoints": "14"}, {"seed": "42", "n_timepoints": "18"},
                {"seed": "7", "n_timepoints": ""}]
        self.assertEqual(tables.t2_inputs(rows), {"seeds": 2, "seed42": 2, "tp": "14--18"})


class FollowUp(unittest.TestCase):
    """Follow-up arms (logs/deviations.md §32, §39): own macros and tables, never mixed into the original ones."""

    def test_tool_split_under_the_earlier_scorer(self):
        rows = [{"overall": "98", "overall_inputorder": "16", "pmxagent_tool_calls": "0"},
                {"overall": "98", "overall_inputorder": "", "pmxagent_tool_calls": "0"},
                {"overall": "94", "overall_inputorder": "", "pmxagent_tool_calls": "1"}]
        self.assertEqual(tables.tool_use_split(rows, "overall_inputorder", "Inputorder"),
                         {"AccPmxUsedInputorder": "94.00", "AccPmxNotUsedInputorder": "57.00"})

    def test_arm_macros(self):
        arm = {"task": "T3a_messy", "arm": "A1t", "n": "5", "mean": "75.97", "sd": "42.93", "min": "0.0", "max": "98.68",
               "distinct_value_sets": "4", "nca_ok_runs": "5", "mean_nca_ok": "75.97", "mean_rest": ""}
        rows = [{"runid": "a", "note": tables.score_all.UNSCORABLE}, {"runid": "b", "note": ""}]
        got = tables.followup_arm_macros(arm, rows, {"a": {"cost_usd": "2", "duration_s": "600"},
                                                     "b": {"cost_usd": "4", "duration_s": "1200"}})
        for want in ("{\\numTthreeaAonetAcc}{75.97}", "{\\numTthreeaAonetNoFile}{1}", "{\\numTthreeaAonetNcaOkRuns}{5}",
                     "{\\numTthreeaAonetAccNcaOk}{75.97}", "{\\numTthreeaAonetCost}{3.00}", "{\\numTthreeaAonetWall}{15.0}",
                     "{\\numTthreeaAonetDistinct}{4}"):
            self.assertIn("\\newcommand" + want, got)
        self.assertFalse(any("AccNcaRest" in m for m in got))   # no run without an answered call


class Verdict(unittest.TestCase):
    """A zero-width interval is an observed tie or a fixed difference, never "equivalent" (issue #54)."""

    def test_verdicts(self):
        row = lambda d, lo, hi, eq: {"diff": d, "ci_lo": lo, "ci_hi": hi, "equivalent_1pp": eq}
        self.assertEqual(tables.verdict(row("0.4", "0.3", "0.5", "True")), "yes")
        self.assertEqual(tables.verdict(row("5.4", "0.3", "9.5", "False")), "no")
        self.assertEqual(tables.verdict(row("0.0", "0.0", "0.0", "True")), "observed tie")
        self.assertEqual(tables.verdict(row("-13.2", "-13.2", "-13.2", "False")), "fixed difference")
        self.assertEqual(tables.verdict(row("1e-15", "0.0", "1e-15", "True")), "observed tie")   # float noise

    def test_half_point_margin(self):
        row = lambda lo, hi: {"ci_lo": lo, "ci_hi": hi, "equivalent_1pp": "True"}
        self.assertEqual(tables.margin_counts([row("0.3", "0.5005"), row("0.1", "0.4"), row("0.0", "0.0"),
                                               {"ci_lo": "0", "ci_hi": "9", "equivalent_1pp": "False"}]), (2, 1))


class AllLambdaZErrors(unittest.TestCase):
    """Lambda-z errors of every run, also those without a recognised terminal-point count (issue #55)."""

    def test_total_from_the_per_parameter_scores(self):
        full = dict.fromkeys(("AUCINF_obs_pct", "HL_pct", "CL_pct", "Vz_pct"), "100.0")
        self.assertEqual(tables.lz_errors_all([{**full, "HL_pct": "98.0"}, {**full, "Vz_pct": "99.0"}], 200), 6)


class SharedValueSets(unittest.TestCase):
    def test_runs_that_give_another_arms_most_common_set(self):
        self.assertEqual(tables.same_as_modal(["a", "b", "a", ""], ["a", "a", "b"]), 2)
        self.assertEqual(tables.same_as_modal(["a"], []), 0)


class NumbersFile(unittest.TestCase):
    def test_no_macro_is_defined_twice(self):
        import re
        p = os.path.join(ROOT, "paper", "tables", "numbers.tex")
        if not os.path.exists(p):
            self.skipTest("numbers.tex not built")
        names = re.findall(r"\\newcommand\{(\\num\w+)\}", open(p).read())
        self.assertEqual(len(names), len(set(names)), [n for n in set(names) if names.count(n) > 1])


class PrecisionTable(unittest.TestCase):
    """Distinct sets at the stated and at full precision, side by side (issue #52)."""

    def test_cells(self):
        rows = [{"task": "T1_nca", "arm": "A4", "distinct": "1", "distinct_full": "2"},
                {"task": "T2_case", "arm": "A3", "distinct": "2", "distinct_full": "5"}]
        body = tables.precision_table(rows)
        self.assertIn("A4 & 1 / 2 & -- & -- & -- & -- & -- \\\\", body)
        self.assertIn("A3 & -- & -- & -- & -- & -- & 2 / 5 \\\\", body)
        self.assertFalse(any(line.startswith("A0 ") for line in body))


if __name__ == "__main__":
    unittest.main()
