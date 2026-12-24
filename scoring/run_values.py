#!/usr/bin/env python3
"""Per-run numbers that need the raw output files and the PKanalix reference -> results/run_values.csv, so the
statistics of a run can be computed where neither is present (both are git-ignored). One row per scored NCA run in
results/scores.csv whose raw folder is on this machine; rows of other runs are kept (runstore.merge_rows).

`value_set`: stats.value_set_hash of the scored table (empty when nothing was scorable); `value_set_full`: the same at
the precision the run wrote. `auclast_err` /
`auclast_err_blq` (T1 only): stats.auclast_error_split. Other columns: score_nca.terminal_point_breakdown (empty when the
run reported no terminal-point count). No reference value is written.   Usage: python3 scoring/run_values.py
"""
import csv, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runstore
import score_all
import score_nca as sn
import stats


def run_values(table, ref, blq=None):
    """The run_values.csv fields of one scored table (None or {} = nothing scorable)."""
    out = {"value_set": stats.value_set_hash(table) if table else "",
           "value_set_full": stats.value_set_hash(table, stats.FULL_DIGITS) if table else ""}
    if blq is not None:
        out["auclast_err"], out["auclast_err_blq"] = stats.auclast_error_split(table or {}, ref, blq)
    b = sn.terminal_point_breakdown(table, ref) if table else None
    return {**out, **{k: b[k] if b else "" for k in sn.BREAKDOWN_KEYS}}


def main():
    out = os.path.join(runstore.ROOT, "results", "run_values.csv")
    with open(os.path.join(runstore.ROOT, "tasks", "T1_nca", "inputs", "nca_benchmark.csv")) as f:
        blq = stats.post_tmax_blq_subjects(csv.DictReader(f))
    rows = []
    for r in csv.DictReader(open(os.path.join(runstore.ROOT, "results", "scores.csv"))):
        run_dir = os.path.join(runstore.RAW, r["arm"], r["task"], r["runid"])
        if r["task"] not in score_all.NCA_TASKS or not os.path.isdir(run_dir):
            continue
        ref = stats.nca_ref(r["task"])
        if ref is None:
            sys.exit("no PKanalix reference: run tasks/build_tasks.py")
        table = score_all.load_scored(run_dir, r["scored_file"], ref, r.get("subject_order"))
        rows.append({"runid": r["runid"], "arm": r["arm"], "task": r["task"],
                     **run_values(table, ref, blq if r["task"] == "T1_nca" else None)})
    runstore.merge_rows(out, rows, {r["runid"] for r in rows})
    print(f"{len(rows)} runs -> {out}")


if __name__ == "__main__":
    main()
