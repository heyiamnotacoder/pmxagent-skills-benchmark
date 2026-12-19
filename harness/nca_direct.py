#!/usr/bin/env python3
"""Agent-free check of PMxAgent's /NCA endpoint on the benchmark inputs (paper/SPEC.md "Follow-up arms";
logs/deviations.md §32). Not an arm: no Claude Code session is involved.

For each task it sends the one call PMxAgent's shipped v1.0.0 CLAUDE.md gives for a multi-drug file,
    curl -X POST http://localhost:5762/NCA -d 'data_file=<input>.csv'
with the task input copied to the top of PMxAgent's /data folder, and records whether an answer came, the HTTP status,
the wall time and the raw answer. There is no client limit short of LIMIT_MIN (90 min, the rep limit). It holds the
PMxAgent rep lock and leaves the shared folders as empty as a rep finds them (pmx_root.py, §20).

Records go to results/nca_direct/<task>/<stamp>/: meta.json, response.body, pmxagent/ (what the call wrote).
The arms run as specified whatever this shows. T3a is left out: its input is a workbook. A call that gets no answer
ends the script: the R process may still be computing, so the stack is restarted before the remaining tasks.

Usage: nca_direct.py [task ...]      default: T1_nca T3b_blq T3c_units T3e_large   (needs `bash harness/pmxagent.sh up`)
"""
import datetime, glob, hashlib, http.client, json, os, shutil, sys, time
import urllib.error, urllib.parse, urllib.request
from typing import NamedTuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pmx_root, run_arm

TASKS = ("T1_nca", "T3b_blq", "T3c_units", "T3e_large")
API = "http://localhost:5762"
LIMIT_MIN = 90
OUT = os.path.join(run_arm.ROOT, "results", "nca_direct")


class Result(NamedTuple):
    finished: bool        # an HTTP answer came back (whatever its status) before the limit
    http_status: object   # int, or None when not finished
    seconds: float
    body: bytes
    error: str


def post_nca(api, data_file, limit_s):
    """POST /NCA data_file=<name>, form-encoded as curl -d sends it; never raises on HTTP errors or silence."""
    req = urllib.request.Request(f"{api}/NCA", data=urllib.parse.urlencode({"data_file": data_file}).encode(),
                                 headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=limit_s) as r:
            return Result(True, r.status, time.time() - t0, r.read(), "")
    except urllib.error.HTTPError as e:
        return Result(True, e.code, time.time() - t0, e.read(), "")
    except (OSError, http.client.HTTPException) as e:   # no answer in time; connection refused, dropped or cut short
        return Result(False, None, time.time() - t0, b"", f"{type(e).__name__}: {e}")


def write_record(out, task, data_file, input_sha256, res, written):
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "response.body"), "wb") as f:
        f.write(res.body)
    json.dump({"task": task, "request": f"POST /NCA data_file={data_file}", "input_sha256": input_sha256,
               "limit_min": LIMIT_MIN, "finished": res.finished, "http_status": res.http_status,
               "seconds": round(res.seconds, 1), "response_bytes": len(res.body), "error": res.error,
               "written_by_pmxagent": written}, open(os.path.join(out, "meta.json"), "w"), indent=1)


def check(task):
    """One call for one task -> (Result, record folder). The input copy is removed and the record written even if
    the call is interrupted."""
    csvs = glob.glob(os.path.join(run_arm.TASKS, task, "inputs", "*.csv"))
    if len(csvs) != 1:
        sys.exit(f"{task}: expected one input CSV, found {len(csvs)}")
    name = os.path.basename(csvs[0])
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out = os.path.join(OUT, task, stamp)
    stray_dest = os.path.join(run_arm.ARCHIVE, "_nca_direct", "_stray", f"{task}_{stamp}")
    stray = pmx_root.move_leftovers(run_arm.PMX, "", stray_dest)   # as before a rep: nothing of an earlier run in reach
    if stray:
        print(f"{task}: moved {len(stray)} leftover item(s) out of the shared folders", flush=True)
    shutil.copyfile(csvs[0], os.path.join(run_arm.PMX, "data", name))
    print(f"{task}: POST /NCA data_file={name} (limit {LIMIT_MIN} min) ...", flush=True)
    t0, res = time.time(), None
    try:
        res = post_nca(API, name, LIMIT_MIN * 60)
    except BaseException as e:   # Ctrl-C included: record it, then let it stop the script
        res = Result(False, None, time.time() - t0, b"", f"interrupted: {type(e).__name__}")
        raise
    finally:
        os.remove(os.path.join(run_arm.PMX, "data", name))   # our own copy of the input, not an output
        written = pmx_root.move_leftovers(run_arm.PMX, "", os.path.join(out, "pmxagent"))
        write_record(out, task, name, hashlib.sha256(open(csvs[0], "rb").read()).hexdigest(), res, written)
        print(f"{task}: finished={res.finished} http={res.http_status} {res.seconds:.0f}s "
              f"{len(res.body)} bytes {res.error} -> {os.path.relpath(out, run_arm.ROOT)}", flush=True)
    return res, out


def main():
    tasks = sys.argv[1:] or TASKS
    if bad := [t for t in tasks if t not in TASKS]:
        sys.exit(f"not a single-CSV NCA task: {bad} (choose from {TASKS})")
    if not run_arm.pmx_healthy():
        sys.exit("PMxAgent stack not reachable on :5762 - start it (bash harness/pmxagent.sh up)")
    with pmx_root.exclusive(run_arm.PMX):   # no PMxAgent rep may run at the same time
        for task in tasks:
            res, _ = check(task)
            if not res.finished:   # R may still be computing: another call would queue behind it and inherit its files
                sys.exit(f"{task}: no answer - restart the stack (bash harness/pmxagent.sh down, then up) before "
                         f"the remaining tasks: {list(tasks)[list(tasks).index(task) + 1:]}")


if __name__ == "__main__":
    main()
