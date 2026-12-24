#!/usr/bin/env python3
"""Pre-specified arm comparisons (paper/SPEC.md, "Pre-specified analysis") -> results/stats.md + results/stats.csv.

For each task with a run-level accuracy (`overall` in results/scores.csv) and each pre-specified pair (X - Y):
  - difference in mean accuracy, 95% percentile bootstrap CI (resample runs within each arm; B = 10,000; fixed seed)
  - two-sided permutation p-value (exact when the number of splits is <= 200,000, else 100,000 random splits)
  - equivalence vs the +/-1.0 percentage-point margin: "equivalent" only if the whole 95% CI lies inside the margin
Per arm: n, mean, SD, min, max, and the number of distinct parameter-value sets (from results/raw/ and the reference,
else from results/run_values.csv, scoring/run_values.py; "n/a" without either);
for NCA tasks also the terminal-point match and how many lambda-z-dependent errors fall in subjects whose terminal
points differ from PKanalix (descriptive, post hoc; logs/deviations.md §26; same sources).
Sensitivity (pre-specified 2026-11-17, before A1 T1 runs 4-10; logs/deviations.md §15): for an arm whose runs in a
task used more than one isolation regime (ledger `claude_config`: empty/"user" = user instructions loaded, as in T1;
"isolated" = none), per-regime arm stats and every pair involving that arm recomputed on each regime alone.
Post-hoc sensitivity (decided 2026-11-20 after seeing T1 scores; logs/deviations.md §17; labelled post-hoc): in each
task where a completed run had no scorable individual file (scored 0 under the primary rule), per-arm stats and every
pair involving an arm that lost runs, recomputed without those runs -> results/stats_posthoc.csv.
Post-hoc upper bound (decided 2026-11-24 after the peer review; logs/deviations.md §29): each run scored by matching
drug-only rows in input order is also scored in character order of subject number (1, 10, 2, ...) and the higher
score kept -> results/stats_charorder{,_arms}.csv. It uses the reference to pick the order, so never the primary rule.
Distinct value sets: hashed on the seven scored parameters only, empty cells left out (Methods 2.5; §29).
Sensitivity, post hoc (logs/deviations.md §41): distinct value sets and EC50 values at the precision the runs wrote,
beside the stated six and three significant digits, for every arm -> results/stats_precision.csv.
Descriptive, post hoc (logs/deviations.md §30): where each T1 arm's AUClast errors fall relative to subjects with a
BLQ record after Tmax -> results/stats_blq.csv.
Per-arm rows of the sensitivity analyses: results/stats_{sensitivity,posthoc,charorder}_arms.csv (read by paper/tables.py).
Follow-up arms (post hoc; paper/SPEC.md "Follow-up arms"; logs/deviations.md §32): A1t, A1bt, A3n and A3r are left out of
everything above. Their comparisons -> results/stats_followup.csv, per-arm rows with the runs whose /NCA call returned
-> results/stats_followup_arms.csv, and every comparison touched by the two later scorer amendments, recomputed without
them (`inputorder`: before §33; `exactid`: before §38) -> results/stats_followup_scorer{,_arms}.csv.
Valid runs only (scores.csv already holds only those). Stdlib only.  Usage: stats.py [--b 10000] [--seed 20261116]
"""
import argparse, csv, functools, glob, hashlib, itertools, math, os, random, statistics as st, sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score_all
import score_nca as sn
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "results")
PAIRS = [("A2", "A1"), ("A3", "A1"), ("A3", "A2"), ("A4", "A3"), ("A0", "A3")]
SECONDARY_PAIRS = [("A1b", "A1"), ("A2", "A1b"), ("A3", "A1b"), ("A4", "A1b")]   # pre-specified secondary arm (§21)
FOLLOWUP_ARMS = ("A1t", "A1bt", "A3n", "A3r")
FOLLOWUP_PAIRS = [("A3", "A1t"), ("A2", "A1t"), ("A4", "A1t"), ("A1t", "A1")]
FOLLOWUP_T1_PAIRS = [("A1bt", "A1b"), ("A1bt", "A1t"), ("A3", "A1bt"), ("A3n", "A3"), ("A3n", "A1"), ("A3n", "A2")]
SCORER_AMENDMENTS = [("inputorder", "overall_inputorder"), ("exactid", "overall_exactid")]   # §33, §38: score without it
MARGIN = 1.0
EXACT_MAX = 200_000


def mean(xs):
    return sum(xs) / len(xs)


def boot_ci(x, y, b, rng):
    d = []
    for _ in range(b):
        d.append(mean([rng.choice(x) for _ in x]) - mean([rng.choice(y) for _ in y]))
    d.sort()
    return d[int(0.025 * b)], d[int(math.ceil(0.975 * b)) - 1]


def perm_p(x, y, rng, n_mc=100_000):
    obs = abs(mean(x) - mean(y))
    pool, nx = x + y, len(x)
    tot = sum(pool)
    eps = 1e-9

    def stat(sx):
        return abs(sx / nx - (tot - sx) / (len(pool) - nx))

    if math.comb(len(pool), nx) <= EXACT_MAX:
        hits = n = 0
        for idx in itertools.combinations(range(len(pool)), nx):
            n += 1
            hits += stat(sum(pool[i] for i in idx)) >= obs - eps
        return hits / n, "exact"
    hits = 0
    for _ in range(n_mc):
        hits += stat(sum(rng.sample(pool, nx))) >= obs - eps
    return (hits + 1) / (n_mc + 1), "MC"


NCA_DIGITS, EC50_DIGITS = 6, 3   # significant digits at which value sets and EC50 values are compared (Methods 2.5)
FULL_DIGITS = 17   # tells any two different numbers read from a file apart


def value_set_hash(d, digits=NCA_DIGITS):
    """Hash of a scored individual table as Methods 2.5 defines it: (subject, parameter, value at 6 significant
    digits) for the seven scored parameters, empty cells left out, sorted (peer review S3; logs/deviations.md §29).
    `digits=FULL_DIGITS`: at the precision the run wrote (sensitivity, issue #52)."""
    items = sorted((s, k, f"{v:.{digits}g}") for (s, k), v in d.items() if k in sn.PARAMS and not math.isnan(v))
    return hashlib.sha256(repr(items).encode()).hexdigest()


def terminal_points(breakdowns):
    """Pool score_nca.terminal_point_breakdown over an arm's runs (None = run reported no terminal-point count, left
    out). Descriptive, decided after the results were seen (logs/deviations.md §26): `npts_runs` runs reporting,
    `npts_match_pct` of their subjects with PKanalix's number of points, `lz_errors` lambda-z-dependent values outside
    1%, and how many of those are in subjects whose count differs / is missing / matches
    (`lz_errors_npts_differ` / `_none` / `_match`)."""
    bs = [b for b in breakdowns if b is not None]
    tot = {k: sum(b[k] for b in bs) for k in sn.BREAKDOWN_KEYS}
    split = {f"lz_errors_npts_{g}": tot[f"lz_{g}_err"] for g in ("differ", "none", "match")}
    if not tot["subjects"]:
        return {"npts_runs": len(bs), **dict.fromkeys(("npts_match_pct", "lz_errors", *split), "n/a")}
    return {"npts_runs": len(bs), "npts_match_pct": round(100 * tot["match"] / tot["subjects"], 2),
            "lz_errors": sum(split.values()), **split}


@functools.lru_cache(maxsize=None)
def nca_ref(task):
    """PKanalix reference of an NCA task, or None where it is not built (git-ignored; `tasks/build_tasks.py`)."""
    p = os.path.join(ROOT, "tasks", task, "reference", "pkanalix_individual.csv")
    return sn.load(p) if os.path.exists(p) else None


def regime(ledger_row):
    """Isolation regime of a run: T1-era runs have an empty `claude_config`, which meant user config loaded."""
    return (ledger_row.get("claude_config") or "user").strip() or "user"


def compare(x, y, b, rng):
    lo, hi = boot_ci(x, y, b, rng)
    p, how = perm_p(x, y, rng)
    return {"n_x": len(x), "n_y": len(y), "diff": mean(x) - mean(y), "ci_lo": lo, "ci_hi": hi, "p_perm": p,
            "p_method": how, "equivalent_1pp": -MARGIN < lo and hi < MARGIN}


def sensitivity(by, pairs, b, seed):
    """by[task][arm][regime] = accuracies. Only arms with >1 regime in a task are split."""
    arms, out = [], []
    for task in sorted(by):
        pooled = {arm: [v for vs in regs.values() for v in vs] for arm, regs in by[task].items()}
        for arm in sorted(by[task]):
            regs = by[task][arm]
            if len(regs) < 2:
                continue
            for reg in sorted(regs):
                x = regs[reg]
                arms.append({"task": task, "arm": arm, "regime": reg, "n": len(x), "mean": mean(x),
                             "sd": st.stdev(x) if len(x) > 1 else 0.0})
                for xa, ya in pairs:
                    if arm not in (xa, ya) or xa not in pooled or ya not in pooled:
                        continue
                    x_, y_ = (x if xa == arm else pooled[xa]), (x if ya == arm else pooled[ya])
                    rng = random.Random(f"{seed}-{task}-{xa}-{ya}-{arm}-{reg}")
                    out.append({"task": task, "comparison": f"{xa} - {ya}", "split_arm": arm, "regime": reg,
                                **compare(x_, y_, b, rng)})
    return arms, out


def subset_stats(acc, affected, pairs, b, seed, tag, count_key, all_arms):
    """Arm stats and pair comparisons for the tasks where `affected[task][arm]` (a count) is non-zero. acc[task][arm]
    = accuracies to use. Arms: every arm of such a task (`all_arms`) or only the affected ones; pairs: those involving
    an affected arm. Shared by the post hoc analyses below; `tag` keeps each one's bootstrap stream apart."""
    arms, out = [], []
    for task in sorted(t for t in affected if any(affected[t].values())):
        names = set(acc[task]) | set(affected[task]) if all_arms else {a for a, k in affected[task].items() if k}
        for arm in sorted(names):
            x = acc[task][arm]
            arms.append({"task": task, "arm": arm, "n": len(x), count_key: affected[task][arm],
                         "mean": mean(x) if x else None, "sd": st.stdev(x) if len(x) > 1 else 0.0})
        for xa, ya in pairs:
            if (affected[task][xa] or affected[task][ya]) and acc[task][xa] and acc[task][ya]:
                rng = random.Random(f"{seed}-{task}-{xa}-{ya}-{tag}")
                out.append({"task": task, "comparison": f"{xa} - {ya}", **compare(acc[task][xa], acc[task][ya], b, rng)})
    return arms, out


def posthoc_unscorable(rows, pairs, b, seed):
    """rows: scores.csv dicts. Returns (arm stats, pair comparisons) without runs noted UNSCORABLE, only for tasks
    where at least one such run exists, and only pairs involving an arm that lost runs."""
    kept, dropped = defaultdict(lambda: defaultdict(list)), defaultdict(lambda: defaultdict(int))
    for r in rows:
        try:
            v = float(r["overall"])
        except (KeyError, TypeError, ValueError):
            continue
        if (r.get("note") or "") == score_all.UNSCORABLE:
            dropped[r["task"]][r["arm"]] += 1
        else:
            kept[r["task"]][r["arm"]].append(v)
    return subset_stats(kept, dropped, pairs, b, seed, "posthoc", "n_dropped", all_arms=True)


def with_replacements(rows, repl, pairs, b, seed, tag="charorder"):
    """Post-hoc upper bound (logs/deviations.md §29): rows are scores.csv dicts, `repl` {runid: overall} the scores of
    runs re-scored another way. Returns (arm stats, pair comparisons) for tasks and arms with a replaced run, and the
    pairs involving such an arm."""
    acc, hit = defaultdict(lambda: defaultdict(list)), defaultdict(lambda: defaultdict(int))
    for r in rows:
        try:
            v = float(repl.get(r["runid"], r["overall"]))
        except (KeyError, TypeError, ValueError):
            continue
        acc[r["task"]][r["arm"]].append(v)
        hit[r["task"]][r["arm"]] += r["runid"] in repl
    return subset_stats(acc, hit, pairs, b, seed, tag, "n_replaced", all_arms=False)


def favourable_order_scores(rows):
    """{runid: overall_charorder} for runs scored by row order whose drug-only rows score higher matched in character
    order of subject number (scores.csv `overall_charorder`, written by score_all.py). Picking the higher of the two
    orders uses the reference, so this is an upper bound, labelled post hoc, never the primary rule (§29)."""
    out = {}
    for r in rows:
        try:
            alt, now = float(r.get("overall_charorder") or "nan"), float(r["overall"])
        except (KeyError, TypeError, ValueError):
            continue
        if alt > now:
            out[r["runid"]] = alt
    return out


def followup_pairs(task):
    """Follow-up comparisons of a task (paper/SPEC.md "Follow-up arms")."""
    if task not in score_all.NCA_TASKS:
        return []
    return FOLLOWUP_PAIRS + (FOLLOWUP_T1_PAIRS if task == "T1_nca" else [])


def original_rows(rows):
    return [r for r in rows if r["arm"] not in FOLLOWUP_ARMS]


def accuracies(rows):
    """[(row, overall as a number)] of the scored rows."""
    out = []
    for r in rows:
        try:
            out.append((r, float(r["overall"])))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def followup(rows, vsets, b, seed):
    """rows: every scores.csv dict; vsets {(task, arm): value-set hashes}. Returns (rows per follow-up arm, pair
    comparisons), by arm as assigned. `nca_ok_runs` (runs with an answered /NCA call) and the means within those runs
    and the rest are descriptive; empty for the Skills arms, which have no PMxAgent."""
    acc, ok = defaultdict(lambda: defaultdict(list)), defaultdict(lambda: ([], []))
    no_file = Counter((r["task"], r["arm"]) for r in rows if (r.get("note") or "") == score_all.UNSCORABLE)
    for r, v in accuracies(rows):
        acc[r["task"]][r["arm"]].append(v)
        ok[r["task"], r["arm"]][int(float(r.get("pmxagent_nca_calls_ok") or 0)) < 1].append(v)
    arms, pairs = [], []
    for task in sorted(acc):
        for arm in (a for a in FOLLOWUP_ARMS if a in acc[task]):
            x, (used, rest) = acc[task][arm], ok[task, arm] if arm in ("A1t", "A1bt") else (None, None)
            arms.append({"task": task, "arm": arm, "n": len(x), "mean": mean(x), "sd": st.stdev(x) if len(x) > 1 else 0.0,
                         "min": min(x), "max": max(x), "no_file": no_file[task, arm],
                         "distinct_value_sets": len(vsets.get((task, arm), ())) or "n/a",
                         "nca_ok_runs": None if used is None else len(used),
                         "mean_nca_ok": mean(used) if used else None, "mean_rest": mean(rest) if rest else None})
        pairs += compare_pairs(acc[task], task, followup_pairs(task), b, seed, suffix="-followup")
    return arms, pairs


def alternative_scores(rows, column):
    """{runid: score} of the runs whose score without a later scorer amendment (`column`) differs from `overall`."""
    out = {}
    for r, now in accuracies(rows):
        try:
            alt = float(r.get(column) or "nan")
        except ValueError:
            continue
        if not math.isnan(alt) and alt != now:
            out[r["runid"]] = alt
    return out


def drift(vsets, task="T1_nca"):
    """A3r against A3 (§32): "same" if every run of both arms gives one shared value set, "n/a" if either is unknown."""
    old, new = vsets.get((task, "A3")), vsets.get((task, "A3r"))
    return "n/a" if not old or not new else "same" if old == new and len(new) == 1 else "differs"


def followup_md(arms, pairs, alt, drift_result):
    """The follow-up section of stats.md."""
    head = ["| Comparison | n | Difference | 95% CI | p (perm.) | Equivalent (±1 pp) |", "|---|---|---|---|---|---|"]
    md = ["# Follow-up arms (post hoc)", "",
          "Specified after every original score was known (paper/SPEC.md \"Follow-up arms\"; logs/deviations.md §32) and "
          "reported beside the comparisons above, never instead of them. Every valid run counts in the arm it was "
          "assigned to, whether or not it used a tool.", "",
          "Drift check on T1 (`A3r` against `A3`): " + {
              "same": "every run gives the same value set, so model and setup are treated as unchanged for T1.",
              "differs": "the value sets differ, so every comparison of a follow-up arm with an original arm is confounded by time.",
              "n/a": "not available (value sets need results/run_values.csv)."}[drift_result], ""]
    for task in dict.fromkeys(r["task"] for r in arms):
        md += [f"## {task}: follow-up arms", "",
               "| Arm | n | Mean | SD | Min | Max | Runs without a results file | Distinct value sets | Runs with an answered /NCA call | Mean in those | Mean in the rest |",
               "|---|---|---|---|---|---|---|---|---|---|---|"]
        md += [f"| {r['arm']} | {r['n']} | {fmt(r['mean'])} | {fmt(r['sd'])} | {fmt(r['min'])} | {fmt(r['max'])} | "
               f"{r['no_file']} | {r['distinct_value_sets']} | {fmt(r['nca_ok_runs'], 0)} | {fmt(r['mean_nca_ok'])} | {fmt(r['mean_rest'])} |"
               for r in arms if r["task"] == task]
        md += ["", *head] + [md_pair(r) for r in pairs if r["task"] == task] + [""]
        for rule, what in (("inputorder", "before §33 (drug-only rows always read in input order)"),
                           ("exactid", "before §38 (subject IDs with a prefix not read)")):
            sel = [r for r in alt if r["task"] == task and r["rule"] == rule]
            if sel:
                md += [f"### {task}: scorer as it was {what}", "", *head] + [md_pair(r) for r in sel] + [""]
    return md


def post_tmax_blq_subjects(input_rows):
    """Subjects (drug_subject) with a BLQ observation after their Tmax in a task input (DRUG, USUBJID, EVID, ATPTN,
    AVAL, BLQ). Post hoc, descriptive (logs/deviations.md §30)."""
    obs = defaultdict(list)
    for r in input_rows:
        if r["EVID"] == "0":
            obs[f"{r['DRUG']}_{r['USUBJID']}"].append((float(r["ATPTN"]), r["AVAL"], r["BLQ"]))
    out = set()
    for s, pts in obs.items():
        vals = [(t, float(a)) for t, a, b in pts if b != "1" and a not in (".", "")]
        if vals:
            tmax = max(vals, key=lambda x: x[1])[0]
            if any(b == "1" and t > tmax for t, _, b in pts):
                out.add(s)
    return out


def auclast_error_split(run, ref, blq):
    """(AUClast values outside 1% of the reference, of which in `blq` subjects) for one run's table."""
    err = [s for s, p in ref if p == "AUClast" and sn.rel_err(run.get((s, p)), ref[(s, p)]) >= 0.01]
    return len(err), sum(s in blq for s in err)


def saved_values(saved):
    """One run's values from its results/run_values.csv row (scoring/run_values.py), as `raw_values` gives them; None
    when the run has no row or had nothing scorable."""
    if not saved or not saved["value_set"]:
        return None
    b = {k: int(saved[k]) for k in sn.BREAKDOWN_KEYS} if saved["subjects"] else None
    auc = (int(saved["auclast_err"]), int(saved["auclast_err_blq"])) if saved["auclast_err"] else None
    return {"value_set": saved["value_set"], "value_set_full": saved["value_set_full"], "breakdown": b, "auclast": auc}


def raw_values(row, blq):
    """The same from the run's raw files, or None without them or the reference (both git-ignored)."""
    ref = nca_ref(row["task"])
    d = (score_all.load_scored(os.path.join(RES, "raw", row["arm"], row["task"], row["runid"]), row.get("scored_file"), ref,
                               row.get("subject_order")) if ref is not None else None)
    if not d:
        return None
    return {"value_set": value_set_hash(d), "value_set_full": value_set_hash(d, FULL_DIGITS), "breakdown": sn.terminal_point_breakdown(d, ref),
            "auclast": auclast_error_split(d, ref, blq) if row["task"] == "T1_nca" else None}


def precision(rows, values):
    """Per task and arm (every arm): how many distinct results its runs gave at the stated precision and at the
    precision the runs wrote. NCA tasks: value sets, over runs with a scorable file (`values`: {runid: raw_values or
    saved_values}); T2: EC50 as reported. Sensitivity, post hoc (issue #52; logs/deviations.md §41)."""
    stated, full = defaultdict(list), defaultdict(list)
    for r in rows:
        k, v = (r["task"], r["arm"]), values.get(r["runid"])
        if v:
            stated[k].append(v["value_set"]); full[k].append(v["value_set_full"])
        elif r["task"] == "T2_case" and r.get("ec50"):
            e = float(r["ec50"])
            stated[k].append(f"{e:.{EC50_DIGITS}g}"); full[k].append(e)
    return [{"task": t, "arm": a, "runs": len(stated[t, a]), "digits": EC50_DIGITS if t == "T2_case" else NCA_DIGITS,
             "distinct": len(set(stated[t, a])), "distinct_full": len(set(full[t, a]))} for t, a in sorted(stated)]


def t1_blq_subjects():
    with open(os.path.join(ROOT, "tasks", "T1_nca", "inputs", "nca_benchmark.csv")) as f:
        return post_tmax_blq_subjects(csv.DictReader(f))


def blq_split(rows, values, task="T1_nca"):
    """Per arm: runs, runs with an AUClast error, runs whose AUClast errors all fall in post-Tmax-BLQ subjects, total
    errors and errors in those subjects; plus the number of such subjects. `values`: {runid: raw_values/saved_values}."""
    by = defaultdict(lambda: {"runs": 0, "runs_err": 0, "runs_all_blq": 0, "err": 0, "err_blq": 0})
    for r in rows:
        v = values.get(r["runid"]) if r["task"] == task else None
        if not v or v["auclast"] is None:
            continue
        n, nb = v["auclast"]
        b = by[r["arm"]]
        b["runs"] += 1; b["runs_err"] += n > 0; b["runs_all_blq"] += n > 0 and n == nb
        b["err"] += n; b["err_blq"] += nb
    n_blq = len(t1_blq_subjects()) if by else 0
    return [{"task": task, "arm": a, "blq_subjects": n_blq, **by[a]} for a in sorted(by)]


def md_pair(r, *lead):
    """One markdown comparison row: leading cells, then n, difference, CI, p and the equivalence verdict."""
    return "| " + " | ".join([r["comparison"], *lead, f"{r['n_x']} vs {r['n_y']}", f"{r['diff']:+.2f}",
                              f"{r['ci_lo']:+.2f} to {r['ci_hi']:+.2f}", f"{pfmt(r['p_perm'])} ({r['p_method']})",
                              "yes" if r["equivalent_1pp"] else "no"]) + " |"


def write_csv(name, rows, empty_cols):
    with open(os.path.join(RES, name), "w", newline="") as f:
        cols = list(dict.fromkeys(k for r in rows for k in r)) if rows else empty_cols   # keys in first-seen order
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows)


def pfmt(p):
    return "<0.0001" if p < 1e-4 else f"{p:.4f}"


def fmt(x, nd=2):
    return "" if x is None else f"{x:.{nd}f}"


def compare_pairs(by_arm, task, pairs, b, seed, suffix=""):
    """Compare each (xa, ya) in `pairs` where both arms have runs in `by_arm`."""
    out = []
    for xa, ya in pairs:
        if xa not in by_arm or ya not in by_arm:
            continue
        rng = random.Random(f"{seed}-{task}-{xa}-{ya}{suffix}")
        out.append({"task": task, "comparison": f"{xa} - {ya}", **compare(by_arm[xa], by_arm[ya], b, rng)})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--b", type=int, default=10_000)
    ap.add_argument("--seed", type=int, default=20261116)
    a = ap.parse_args()
    all_rows = list(csv.DictReader(open(os.path.join(RES, "scores.csv"))))
    ledger = {r["runid"]: r for r in csv.DictReader(open(os.path.join(RES, "runs.csv")))}
    acc = defaultdict(lambda: defaultdict(list))
    by_regime = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    vsets = defaultdict(lambda: defaultdict(set))
    tpts = defaultdict(lambda: defaultdict(list))   # task -> arm -> terminal_point_breakdown per scorable run
    rows = original_rows(all_rows)
    saved, blq = {}, t1_blq_subjects()
    if os.path.exists(os.path.join(RES, "run_values.csv")):
        saved = {r["runid"]: r for r in csv.DictReader(open(os.path.join(RES, "run_values.csv")))}
    values = {r["runid"]: raw_values(r, blq) or saved_values(saved.get(r["runid"]))
              for r in all_rows if r["task"] in score_all.NCA_TASKS}
    for r, v in accuracies(all_rows):
        acc[r["task"]][r["arm"]].append(v)
        by_regime[r["task"]][r["arm"]][regime(ledger.get(r["runid"], {}))].append(v)
        v = values.get(r["runid"])
        if v:
            vsets[r["task"]][r["arm"]].add(v["value_set"])
            tpts[r["task"]][r["arm"]].append(v["breakdown"])

    vs = {(t, m): s for t in vsets for m, s in vsets[t].items()}
    fu_arm, fu_pair = followup(all_rows, vs, a.b, a.seed)
    fu_alt, fu_alt_arm = [], []
    for rule, column in SCORER_AMENDMENTS:
        repl = alternative_scores(all_rows, column)
        for task in sorted(acc):
            alt_arm, alt = with_replacements([r for r in all_rows if r["task"] == task], repl,
                                       PAIRS + SECONDARY_PAIRS + followup_pairs(task), a.b, a.seed, tag=rule)
            fu_alt += [{"rule": rule, **r} for r in alt]
            fu_alt_arm += [{"rule": rule, **r} for r in alt_arm if r["n_replaced"]]
    drift_result = drift(vs)
    for by_arm in (*acc.values(), *by_regime.values()):   # the rest is the original arms only
        for arm in FOLLOWUP_ARMS:
            by_arm.pop(arm, None)

    out_arm, out_pair, out_sec = [], [], []
    for task in sorted(acc):
        for arm in sorted(acc[task]):
            x = acc[task][arm]
            out_arm.append({"task": task, "arm": arm, "n": len(x), "mean": mean(x),
                            "sd": st.stdev(x) if len(x) > 1 else 0.0, "min": min(x), "max": max(x),
                            "distinct_value_sets": len(vsets[task][arm]) if vsets[task][arm] else "n/a",
                            **(terminal_points(tpts[task][arm]) if task in score_all.NCA_TASKS else {})})
        out_pair += compare_pairs(acc[task], task, PAIRS, a.b, a.seed)
        out_sec += compare_pairs(acc[task], task, SECONDARY_PAIRS, a.b, a.seed, suffix="-secondary")
    sens_arm, sens_pair = sensitivity(by_regime, PAIRS, a.b, a.seed)
    ph_arm, ph_pair = posthoc_unscorable(rows, PAIRS, a.b, a.seed)
    co_arm, co_pair = with_replacements(rows, favourable_order_scores(rows), PAIRS + SECONDARY_PAIRS, a.b, a.seed)

    write_csv("stats.csv", out_pair, ["task"])
    write_csv("stats_secondary.csv", out_sec, ["task", "comparison"])
    write_csv("stats_arms.csv", out_arm, ["task", "arm"])
    write_csv("stats_sensitivity.csv", sens_pair, ["task", "comparison", "split_arm", "regime"])
    write_csv("stats_sensitivity_arms.csv", sens_arm, ["task", "arm", "regime", "n", "mean", "sd"])
    write_csv("stats_posthoc.csv", ph_pair, ["task", "comparison"])
    write_csv("stats_posthoc_arms.csv", ph_arm, ["task", "arm", "n", "n_dropped", "mean", "sd"])
    write_csv("stats_blq.csv", blq_split(rows, values), ["task", "arm"])
    write_csv("stats_charorder.csv", co_pair, ["task", "comparison"])
    write_csv("stats_charorder_arms.csv", co_arm, ["task", "arm", "n", "n_replaced", "mean", "sd"])
    write_csv("stats_precision.csv", precision(all_rows, values), ["task", "arm"])
    write_csv("stats_followup.csv", fu_pair, ["task", "comparison"])
    write_csv("stats_followup_arms.csv", fu_arm, ["task", "arm"])
    write_csv("stats_followup_scorer.csv", fu_alt, ["rule", "task", "comparison"])
    write_csv("stats_followup_scorer_arms.csv", fu_alt_arm, ["rule", "task", "arm", "n", "n_replaced", "mean", "sd"])

    md = ["# Pre-specified comparisons", "",
          f"Overall accuracy (paper metric, percentage points). Difference = mean(X) - mean(Y); 95% percentile "
          f"bootstrap CI over runs (B = {a.b:,}, seed {a.seed}); two-sided permutation p. Equivalent = whole CI inside "
          f"+/-{MARGIN} pp. With n = 3 in an arm the bootstrap has only 10 distinct resamples for it, so its CI is coarse. Generated by `scoring/stats.py`; do not edit by hand.", ""]
    for task in sorted(acc):
        nca = task in score_all.NCA_TASKS
        md += [f"## {task}", "", "| Arm | n | Mean | SD | Min | Max | Distinct value sets |" +
               (" Runs with terminal points | Terminal points match (%) | λz errors (in differing subjects) |" if nca else ""),
               "|---|---|---|---|---|---|---|" + ("---|---|---|" if nca else "")]
        md += [f"| {r['arm']} | {r['n']} | {fmt(r['mean'])} | {fmt(r['sd'])} | {fmt(r['min'])} | {fmt(r['max'])} | "
               f"{r['distinct_value_sets']} |" +
               (f" {r['npts_runs']} | {r['npts_match_pct']} | {r['lz_errors']} ({r['lz_errors_npts_differ']}) |" if nca else "")
               for r in out_arm if r["task"] == task]
        md += ["", "| Comparison | n | Difference | 95% CI | p (perm.) | Equivalent (±1 pp) |", "|---|---|---|---|---|---|"]
        md += [md_pair(r) for r in out_pair if r["task"] == task]
        md.append("")
        if any(r["task"] == task for r in out_sec):
            md += [f"### {task}: secondary arm A1b (PMxAgent MCP + shipped CLAUDE.md)", "",
                   "Pre-specified before any A1b run (paper/SPEC.md; logs/deviations.md §21). Reported alongside "
                   "primary A1, never instead of it.", "",
                   "| Comparison | n | Difference | 95% CI | p (perm.) | Equivalent (±1 pp) |", "|---|---|---|---|---|---|"]
            md += [md_pair(r) for r in out_sec if r["task"] == task]
            md.append("")
        if any(r["task"] == task for r in sens_arm):
            md += [f"### {task}: sensitivity by isolation regime", "",
                   "Arms whose runs used more than one isolation regime, split by regime (user = user instructions "
                   "loaded, as in T1 runs 1-3; isolated = none). Pre-specified before the runs it splits.", "",
                   "| Arm | Regime | n | Mean | SD |", "|---|---|---|---|---|"]
            md += [f"| {r['arm']} | {r['regime']} | {r['n']} | {fmt(r['mean'])} | {fmt(r['sd'])} |"
                   for r in sens_arm if r["task"] == task]
            md += ["", "| Comparison | Split arm: regime | n | Difference | 95% CI | p (perm.) | Equivalent (±1 pp) |",
                   "|---|---|---|---|---|---|---|"]
            md += [md_pair(r, f"{r['split_arm']}: {r['regime']}") for r in sens_pair if r["task"] == task]
            md.append("")
        if any(r["task"] == task for r in ph_arm):
            md += [f"### {task}: post-hoc, without runs that had no scorable file", "",
                   "**Post-hoc** (decided after seeing the scores; logs/deviations.md §17). Completed runs whose individual "
                   "file could not be matched to any subject score 0 in the primary analysis above; here they are left out.",
                   "", "| Arm | n | Dropped | Mean | SD |", "|---|---|---|---|---|"]
            md += [f"| {r['arm']} | {r['n']} | {r['n_dropped']} | {fmt(r['mean'])} | {fmt(r['sd'])} |"
                   for r in ph_arm if r["task"] == task]
            md += ["", "| Comparison | n | Difference | 95% CI | p (perm.) | Equivalent (±1 pp) |", "|---|---|---|---|---|---|"]
            md += [md_pair(r) for r in ph_pair if r["task"] == task]
            md.append("")
        if any(r["task"] == task for r in co_arm):
            md += [f"### {task}: post-hoc upper bound, drug-only files in character order", "",
                   "**Post-hoc** (decided after the peer review; logs/deviations.md §29). Runs scored by matching drug-only "
                   "rows in input order are also matched in character order of subject number (1, 10, 2, ...), and the "
                   "higher score is kept. Choosing the order uses the reference, so this is an upper bound, never the "
                   "primary rule.", "", "| Arm | n | Replaced | Mean | SD |", "|---|---|---|---|---|"]
            md += [f"| {r['arm']} | {r['n']} | {r['n_replaced']} | {fmt(r['mean'])} | {fmt(r['sd'])} |"
                   for r in co_arm if r["task"] == task]
            md += ["", "| Comparison | n | Difference | 95% CI | p (perm.) | Equivalent (±1 pp) |", "|---|---|---|---|---|---|"]
            md += [md_pair(r) for r in co_pair if r["task"] == task]
            md.append("")
    md += followup_md(fu_arm, fu_pair, fu_alt, drift_result) if fu_arm else []
    open(os.path.join(RES, "stats.md"), "w").write("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    main()
