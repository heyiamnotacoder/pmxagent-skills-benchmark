"""stats.py isolation-regime sensitivity (paper/SPEC.md; logs/deviations.md §15). Run: python3 -m unittest discover -s scoring/tests"""
import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import score_nca as sn
import stats


class Regime(unittest.TestCase):
    def test_empty_config_is_the_T1_user_config_regime(self):
        self.assertEqual(stats.regime({"claude_config": ""}), "user")
        self.assertEqual(stats.regime({}), "user")
        self.assertEqual(stats.regime({"claude_config": "isolated"}), "isolated")

    def test_sensitivity_only_for_arms_with_more_than_one_regime(self):
        by = {"T1_nca": {"A1": {"user": [98.0, 98.2, 98.3], "isolated": [98.1] * 7},
                         "A3": {"user": [98.64] * 10}}}
        arms, pairs = stats.sensitivity(by, [("A3", "A1"), ("A3", "A2")], b=200, seed=1)
        self.assertEqual({(r["arm"], r["regime"]) for r in arms}, {("A1", "user"), ("A1", "isolated")})
        self.assertEqual({(r["comparison"], r["split_arm"], r["regime"]) for r in pairs},
                         {("A3 - A1", "A1", "user"), ("A3 - A1", "A1", "isolated")})
        iso = next(r for r in pairs if r["regime"] == "isolated")
        self.assertEqual((iso["n_x"], iso["n_y"]), (10, 7))
        self.assertAlmostEqual(iso["diff"], 0.54)


class PostHocUnscorable(unittest.TestCase):
    """Post-hoc sensitivity (logs/deviations.md §17): drop completed runs with no scorable individual file."""

    def test_recomputed_only_for_tasks_where_a_run_is_dropped(self):
        rows = [{"task": "T1_nca", "arm": "A1", "overall": "0.0", "note": "no scorable individual file"},
                {"task": "T1_nca", "arm": "A1", "overall": "98.0", "note": ""},
                {"task": "T1_nca", "arm": "A1", "overall": "98.4", "note": ""},
                {"task": "T1_nca", "arm": "A2", "overall": "98.7", "note": ""},
                {"task": "T1_nca", "arm": "A2", "overall": "98.6", "note": ""},
                {"task": "T3c_units", "arm": "A1", "overall": "97.0", "note": ""},
                {"task": "T3c_units", "arm": "A2", "overall": "98.0", "note": ""}]
        arms, pairs = stats.posthoc_unscorable(rows, [("A2", "A1"), ("A3", "A1")], b=200, seed=1)
        self.assertEqual([(r["task"], r["arm"], r["n"], r["n_dropped"]) for r in arms],
                         [("T1_nca", "A1", 2, 1), ("T1_nca", "A2", 2, 0)])
        self.assertEqual([(r["task"], r["comparison"], r["n_x"], r["n_y"]) for r in pairs], [("T1_nca", "A2 - A1", 2, 2)])
        self.assertAlmostEqual(pairs[0]["diff"], 0.45)

    def test_nothing_dropped_gives_nothing(self):
        rows = [{"task": "T1_nca", "arm": a, "overall": "98", "note": ""} for a in ("A1", "A2")]
        self.assertEqual(stats.posthoc_unscorable(rows, [("A2", "A1")], b=200, seed=1), ([], []))


class CharacterOrderSensitivity(unittest.TestCase):
    """Post hoc (logs/deviations.md §29): runs scored by row order, re-scored in character order of subject number."""

    def test_recomputes_only_arms_with_a_replaced_run_and_their_pairs(self):
        rows = [{"runid": "a", "task": "T1_nca", "arm": "A1b", "overall": "16.5"},
                {"runid": "b", "task": "T1_nca", "arm": "A1b", "overall": "98.0"},
                {"runid": "c", "task": "T1_nca", "arm": "A3", "overall": "98.6"},
                {"runid": "d", "task": "T1_nca", "arm": "A3", "overall": "98.6"}]
        arms, pairs = stats.with_replacements(rows, {"a": 98.0}, [("A3", "A1b"), ("A3", "A2")], b=200, seed=1)
        self.assertEqual([(r["task"], r["arm"], r["n"], r["n_replaced"], r["mean"]) for r in arms],
                         [("T1_nca", "A1b", 2, 1, 98.0)])
        self.assertEqual([r["comparison"] for r in pairs], ["A3 - A1b"])
        self.assertAlmostEqual(pairs[0]["diff"], 0.6)

    def test_upper_bound_keeps_only_higher_character_order_scores(self):
        rows = [{"runid": "a", "overall": "16.5", "overall_charorder": "98.3"},
                {"runid": "b", "overall": "98.3", "overall_charorder": "15.7"},
                {"runid": "c", "overall": "98.6", "overall_charorder": ""}]
        self.assertEqual(stats.favourable_order_scores(rows), {"a": 98.3})

    def test_no_replacement_gives_nothing(self):
        rows = [{"runid": "a", "task": "T1_nca", "arm": "A1", "overall": "98"}]
        self.assertEqual(stats.with_replacements(rows, {}, [("A2", "A1")], b=200, seed=1), ([], []))


class TerminalPoints(unittest.TestCase):
    """Per-arm pooling of score_nca.terminal_point_breakdown (descriptive; logs/deviations.md §26)."""

    def test_pools_subjects_over_reporting_runs_only(self):
        b1 = {"subjects": 10, "match": 9, "lz_match_n": 36, "lz_match_err": 0, "lz_differ_n": 4, "lz_differ_err": 2,
              "lz_none_n": 0, "lz_none_err": 0}
        b2 = {"subjects": 10, "match": 8, "lz_match_n": 32, "lz_match_err": 1, "lz_differ_n": 4, "lz_differ_err": 3,
              "lz_none_n": 4, "lz_none_err": 4}
        self.assertEqual(stats.terminal_points([b1, None, b2]),
                         {"npts_runs": 2, "npts_match_pct": 85.0, "lz_errors": 10, "lz_errors_npts_differ": 5,
                          "lz_errors_npts_none": 4, "lz_errors_npts_match": 1})

    def test_no_run_reported_points_is_na(self):
        na = {"npts_runs": 0, "npts_match_pct": "n/a", "lz_errors": "n/a", "lz_errors_npts_differ": "n/a",
              "lz_errors_npts_none": "n/a", "lz_errors_npts_match": "n/a"}
        self.assertEqual(stats.terminal_points([None, None]), na)
        empty = dict.fromkeys(stats.sn.BREAKDOWN_KEYS, 0)
        self.assertEqual(stats.terminal_points([empty])["npts_match_pct"], "n/a")


class WriteCsv(unittest.TestCase):
    def test_header_covers_keys_that_only_later_rows_have(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            old, stats.RES = stats.RES, d
            try:
                stats.write_csv("x.csv", [{"task": "T2_case"}, {"task": "T1_nca", "npts_runs": 3}], ["task"])
                self.assertEqual(open(os.path.join(d, "x.csv")).read().splitlines(), ["task,npts_runs", "T2_case,", "T1_nca,3"])
            finally:
                stats.RES = old


class ValueSetHash(unittest.TestCase):
    """Distinct value sets are counted on the scored table, as Methods 2.5 says: the seven scored parameters, no
    R2adj or terminal-point columns, no empty cells (peer review S3; logs/deviations.md §29)."""

    BASE = {("s1", "Cmax"): 10.0, ("s1", "HL"): 5.0}

    def test_unscored_columns_and_empty_cells_do_not_change_the_hash(self):
        extra = {**self.BASE, ("s1", "R2ADJ"): 0.9512, ("s1", "NPTS"): 3.0, ("s1", "Vz"): float("nan")}
        self.assertEqual(stats.value_set_hash(self.BASE), stats.value_set_hash(extra))

    def test_a_scored_value_beyond_six_significant_digits_does_not_count(self):
        self.assertEqual(stats.value_set_hash(self.BASE),
                         stats.value_set_hash({**self.BASE, ("s1", "Cmax"): 10.0000001}))
        self.assertNotEqual(stats.value_set_hash(self.BASE), stats.value_set_hash({**self.BASE, ("s1", "Cmax"): 10.01}))


class BlqSplit(unittest.TestCase):
    """Post hoc, descriptive (logs/deviations.md §30): T1 subjects with a BLQ record after Tmax, and how many AUClast
    values outside 1% fall in them (peer review C4/M3: the Skills carry the reference's BLQ rule)."""

    def test_subjects_with_blq_after_tmax(self):
        rows = [{"DRUG": "d", "USUBJID": "1", "EVID": "0", "ATPTN": t, "AVAL": a, "BLQ": b}
                for t, a, b in (("1", "5", "0"), ("2", "9", "0"), ("4", ".", "1"))]          # BLQ after Tmax
        rows += [{"DRUG": "d", "USUBJID": "2", "EVID": "0", "ATPTN": t, "AVAL": a, "BLQ": b}
                 for t, a, b in (("0.5", ".", "1"), ("2", "9", "0"), ("4", "3", "0"))]       # BLQ before Tmax only
        rows += [{"DRUG": "d", "USUBJID": "3", "EVID": "1", "ATPTN": "0", "AVAL": ".", "BLQ": "."}]
        self.assertEqual(stats.post_tmax_blq_subjects(rows), {"d_1"})

    def test_auclast_errors_split_by_blq(self):
        ref = {("d_1", "AUClast"): 10.0, ("d_2", "AUClast"): 10.0, ("d_3", "AUClast"): 10.0}
        run = {("d_1", "AUClast"): 12.0, ("d_2", "AUClast"): 10.0, ("d_3", "AUClast"): 15.0}
        self.assertEqual(stats.auclast_error_split(run, ref, {"d_1"}), (2, 1))


class SecondaryPairs(unittest.TestCase):
    def test_a1b_secondary_pairs_are_defined(self):
        self.assertIn(("A1b", "A1"), stats.SECONDARY_PAIRS)
        self.assertIn(("A3", "A1b"), stats.SECONDARY_PAIRS)


class FollowUp(unittest.TestCase):
    """Follow-up arms (paper/SPEC.md "Follow-up arms"; logs/deviations.md §32): own comparisons, never in the primary ones."""

    def row(self, runid, arm, overall, task="T1_nca", **kw):
        return {"runid": runid, "task": task, "arm": arm, "overall": overall, "note": "", **kw}

    def test_pairs_are_the_specified_ones(self):
        nca = {("A3", "A1t"), ("A2", "A1t"), ("A4", "A1t"), ("A1t", "A1")}
        for task in ("T3a_messy", "T3b_blq", "T3c_units", "T3e_large"):
            self.assertEqual(set(stats.followup_pairs(task)), nca)
        self.assertEqual(set(stats.followup_pairs("T1_nca")),
                         nca | {("A1bt", "A1b"), ("A1bt", "A1t"), ("A3", "A1bt"), ("A3n", "A3"), ("A3n", "A1"), ("A3n", "A2")})
        self.assertEqual(stats.followup_pairs("T3d_oral"), [])

    def test_original_rows_leave_out_every_follow_up_arm(self):
        rows = [self.row(a, a, "98") for a in ("A0", "A1", "A1b", "A2", "A3", "A4", "A1t", "A1bt", "A3n", "A3r")]
        self.assertEqual([r["arm"] for r in stats.original_rows(rows)], ["A0", "A1", "A1b", "A2", "A3", "A4"])

    def test_every_valid_run_counts_as_assigned(self):
        rows = [self.row("a", "A1t", "98", pmxagent_nca_calls_ok="1"), self.row("b", "A1t", "0", pmxagent_nca_calls_ok="0"),
                self.row("c", "A1", "98"), self.row("d", "A1", "98")]
        _, pairs = stats.followup(rows, {}, b=200, seed=1)
        self.assertEqual([(r["comparison"], r["n_x"], r["n_y"], r["diff"]) for r in pairs], [("A1t - A1", 2, 2, -49.0)])

    def test_tool_use_split_is_reported_per_arm(self):
        rows = [self.row("a", "A1t", "98", pmxagent_nca_calls_ok="2"), self.row("b", "A1t", "96", pmxagent_nca_calls_ok="1"),
                self.row("c", "A1t", "50", pmxagent_nca_calls_ok="0"), self.row("d", "A3n", "97"),
                self.row("e", "A3", "98")]
        arms, _ = stats.followup(rows, {("T1_nca", "A1t"): {"h1", "h2"}}, b=200, seed=1)
        a1t, a3n = arms
        self.assertEqual((a1t["arm"], a1t["n"], a1t["nca_ok_runs"], a1t["mean_nca_ok"], a1t["mean_rest"]), ("A1t", 3, 2, 97.0, 50.0))
        self.assertEqual(a1t["distinct_value_sets"], 2)
        self.assertEqual((a3n["arm"], a3n["nca_ok_runs"], a3n["mean_nca_ok"], a3n["mean_rest"]), ("A3n", None, None, None))   # no PMxAgent in a Skills arm
        self.assertEqual(a3n["distinct_value_sets"], "n/a")

    def test_runs_without_a_file_are_counted(self):
        rows = [self.row("a", "A1t", "98"), {**self.row("b", "A1t", "0"), "note": stats.score_all.UNSCORABLE}]
        self.assertEqual(stats.followup(rows, {}, b=50, seed=1)[0][0]["no_file"], 1)

    def test_alternative_scores_only_where_the_rule_changes_the_score(self):
        rows = [self.row("a", "A1t", "98.35", overall_exactid="0.0"), self.row("b", "A1t", "98.35", overall_exactid=""),
                self.row("c", "A1t", "98.35", overall_exactid="98.35"), self.row("d", "A1b", "16.5", overall_exactid="x")]
        self.assertEqual(stats.alternative_scores(rows, "overall_exactid"), {"a": 0.0})

    def test_drift_check_needs_both_arms_and_one_shared_value_set(self):
        t = "T1_nca"
        self.assertEqual(stats.drift({(t, "A3"): {"h"}, (t, "A3r"): {"h"}}), "same")
        self.assertEqual(stats.drift({(t, "A3"): {"h"}, (t, "A3r"): {"h", "g"}}), "differs")
        self.assertEqual(stats.drift({(t, "A3"): {"h"}}), "n/a")
        self.assertEqual(stats.drift({}), "n/a")


class Precision(unittest.TestCase):
    """Distinct sets at the stated precision and at the full precision written to the file (issue #52)."""

    def test_full_precision_hash_separates_values_equal_at_six_digits(self):
        a, b = {("s1", "Cmax"): 1.2345671}, {("s1", "Cmax"): 1.2345672}
        self.assertEqual(stats.value_set_hash(a), stats.value_set_hash(b))
        self.assertNotEqual(stats.value_set_hash(a, stats.FULL_DIGITS), stats.value_set_hash(b, stats.FULL_DIGITS))

    def test_counts_per_arm_for_nca_and_ec50(self):
        rows = [{"runid": x, "task": "T1_nca", "arm": "A4"} for x in "abc"]
        rows += [{"runid": e, "task": "T2_case", "arm": "A3", "ec50": e} for e in ("2127.285", "2127.2849", "9.36", "")]
        values = {"a": {"value_set": "h", "value_set_full": "f1"}, "b": {"value_set": "h", "value_set_full": "f2"}, "c": None}
        self.assertEqual(stats.precision(rows, values), [
            {"task": "T1_nca", "arm": "A4", "runs": 2, "digits": 6, "distinct": 1, "distinct_full": 2},
            {"task": "T2_case", "arm": "A3", "runs": 3, "digits": 3, "distinct": 2, "distinct_full": 3}])


class DirectNcaAnswer(unittest.TestCase):
    """The saved value sets of the runs scored through the ID prefix rule are PMxAgent's own answer to the direct call
    (results/nca_direct/), whatever label the run wrote (logs/deviations.md §39)."""

    def test_saved_sets_equal_the_direct_answer(self):
        import csv, glob, json
        root = stats.ROOT
        with open(glob.glob(os.path.join(root, "results", "nca_direct", "T1_nca", "*", "response.body"))[0]) as f:
            answer = json.load(f)["individual_results"]
        names = {"Cmax": "Cmax", "Tmax": "Tmax", "auclast": "AUClast", "aucinf_obs": "AUCINF_obs", "half_life": "HL",
                 "cl_obs": "CL", "vz_obs": "Vz"}
        table = {(f"{r['drug']}_{r['subject_id'].rsplit('_', 1)[1]}", p): float(r[k]["value"])
                 for r in answer for k, p in names.items() if r.get(k) and r[k]["value"] not in (None, "NA")}
        with open(os.path.join(root, "results", "scores.csv")) as f:
            runs = {r["runid"] for r in csv.DictReader(f) if r["note"] == stats.score_all.PREFIXED}
        with open(os.path.join(root, "results", "run_values.csv")) as f:
            saved = {r["value_set"] for r in csv.DictReader(f) if r["runid"] in runs}
        self.assertEqual((len(runs), saved), (7, {stats.value_set_hash(table)}))


class RunValuesFallback(unittest.TestCase):
    """Without raw files or reference, per-run numbers come from results/run_values.csv (scoring/run_values.py; §39)."""
    RV = {"value_set": "h1", "value_set_full": "f1", "auclast_err": "3", "auclast_err_blq": "2", **dict.fromkeys(sn.BREAKDOWN_KEYS, "4")}

    def test_saved_row_gives_the_same_fields_as_the_table(self):
        import run_values
        ref = {("s1", "NPTS"): 3.0, ("s1", "HL"): 2.0, ("s1", "AUClast"): 10.0}
        table = {("s1", "NPTS"): 4.0, ("s1", "HL"): 5.0, ("s1", "AUClast"): 11.0}
        saved = {k: str(v) for k, v in run_values.run_values(table, ref, {"s1"}).items()}   # as read back from the CSV
        got = stats.saved_values(saved)
        self.assertEqual(got["value_set"], stats.value_set_hash(table))
        self.assertEqual(got["breakdown"], sn.terminal_point_breakdown(table, ref))
        self.assertEqual(got["auclast"], stats.auclast_error_split(table, ref, {"s1"}))
        self.assertEqual(got["value_set_full"], stats.value_set_hash(table, stats.FULL_DIGITS))

    def test_missing_or_unscorable_runs_have_no_values(self):
        import run_values
        self.assertIsNone(stats.saved_values(None))
        saved = {k: str(v) for k, v in run_values.run_values(None, {("s1", "AUClast"): 1.0}, set()).items()}
        self.assertIsNone(stats.saved_values(saved))

    def test_run_without_terminal_points_has_no_breakdown(self):
        got = stats.saved_values({**self.RV, **dict.fromkeys(sn.BREAKDOWN_KEYS, "")})
        self.assertIsNone(got["breakdown"])
        self.assertIsNone(stats.saved_values({**self.RV, "auclast_err": "", "auclast_err_blq": ""})["auclast"])

    def test_blq_split_uses_saved_errors(self):
        rows = [{"runid": "a", "task": "T1_nca", "arm": "A0"}, {"runid": "b", "task": "T1_nca", "arm": "A0"}]
        got = stats.blq_split(rows, {"a": stats.saved_values(self.RV), "b": None})
        self.assertEqual([(r["arm"], r["runs"], r["runs_err"], r["runs_all_blq"], r["err"], r["err_blq"]) for r in got],
                         [("A0", 1, 1, 0, 3, 2)])



if __name__ == "__main__":
    unittest.main()
