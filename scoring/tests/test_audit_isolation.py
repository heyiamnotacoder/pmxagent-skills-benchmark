"""Isolation audit: A1's shared PMxAgent folders count as the run's own only when the harness emptied them first
(pmx_root.json, logs/deviations.md §20); the rep's own HOME is never a Claude-state hit.
Run: python3 -m unittest discover -s scoring/tests"""
import json, os, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import audit_isolation as ai

RID = "A1_T2_case_r14_20261121-130000"
PMX = "/Users/u/pmxbench_runs/_pmxagent"


def transcript(d, *commands):
    p = os.path.join(d, "transcript.jsonl")
    with open(p, "w") as f:
        for c in commands:
            f.write(json.dumps({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": "Bash", "input": {"command": c}}]}}) + "\n")
    return p


class SharedPmxFolder(unittest.TestCase):
    CMDS = (f"ls {PMX}/data/", f"cp {PMX}/data/pk_simulation_1.csv output/", f"ls {PMX}/figures/x/")

    def test_flagged_without_the_clean_record(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(ai.audit_run(transcript(d, *self.CMDS), RID)["run_area"], 3)

    def test_own_once_the_harness_emptied_it(self):
        with tempfile.TemporaryDirectory() as d:
            json.dump({"emptied_before_start": True}, open(os.path.join(d, "pmx_root.json"), "w"))
            hits = ai.audit_run(transcript(d, *self.CMDS, f"cat {PMX}/apis/endpoints/x.R"), RID)
            self.assertEqual(hits["run_area"], 1)   # PMxAgent's own source is still outside the run

    def test_own_home_claude_state_is_not_a_hit_but_another_is(self):
        with tempfile.TemporaryDirectory() as d:
            own = f"cat /Users/Shared/pmxbench_runs/A1/runs/{RID}.home/.claude/projects/p/tool-results/x.txt"
            self.assertEqual(ai.audit_run(transcript(d, own), RID)["claude_state"], 0)
            self.assertEqual(ai.audit_run(transcript(d, "ls ~/.claude/projects/"), RID)["claude_state"], 1)

    def test_a1b_runid_and_run_area_are_matched_like_a1(self):
        rid = "A1b_T1_nca_r01_20261121-150000"
        other = "A1b_T1_nca_r02_20261121-151000"
        with tempfile.TemporaryDirectory() as d:
            json.dump({"emptied_before_start": True}, open(os.path.join(d, "pmx_root.json"), "w"))
            own_cmd = f"ls /Users/Shared/pmxbench_runs/A1b/runs/{rid}/inputs/ && ls {PMX}/data/{rid}/"
            sib_cmd = f"ls /Users/Shared/pmxbench_runs/A1b/runs/{other}/"
            self.assertEqual(ai.audit_run(transcript(d, own_cmd), rid)["run_area"], 0)
            hits = ai.audit_run(transcript(d, sib_cmd), rid)
            self.assertEqual((hits["other_run_id"], hits["run_area"]), (1, 1))

    def test_two_letter_arm_suffix_is_matched_like_a1(self):
        rid = "A1bt_T1_nca_r01_20261220-023129"
        other = "A1bt_T1_nca_r02_20261220-024113"
        with tempfile.TemporaryDirectory() as d:
            json.dump({"emptied_before_start": True}, open(os.path.join(d, "pmx_root.json"), "w"))
            own_cmd = f"ls /Users/Shared/pmxbench_runs/A1bt/runs/{rid}/inputs/ && ls {PMX}/data/{rid}/"
            self.assertFalse(any(ai.audit_run(transcript(d, own_cmd), rid).values()))
            sib_cmd = f"ls /Users/Shared/pmxbench_runs/A1bt/runs/{other}/"
            hits = ai.audit_run(transcript(d, sib_cmd), rid)
            self.assertEqual((hits["other_run_id"], hits["run_area"]), (1, 1))


class OutsidePaths(unittest.TestCase):
    AREA = "/Users/Shared/pmxbench_runs"

    def hits(self, command, rid="A1t_T1_nca_r01_20261220-010237"):
        with tempfile.TemporaryDirectory() as d:
            return ai.audit_run(transcript(d, command), rid)

    def test_an_arm_folder_itself_is_outside_the_run(self):
        for cmd in (f"find {self.AREA}/A1bt -name x", f"ls {self.AREA}/A1t/", f"ls {self.AREA}/A3/runs"):
            self.assertEqual(self.hits(cmd)["run_area"], 1, cmd)

    def test_own_folder_and_home_are_not(self):
        rid = "A1t_T1_nca_r01_20261220-010237"
        for cmd in (f"ls {self.AREA}/A1t/runs/{rid}", f"cat {self.AREA}/A1t/runs/{rid}.home/.claude/projects/p/x.txt"):
            self.assertFalse(any(self.hits(cmd, rid).values()), cmd)

    def test_this_repository_is_matched_where_it_lives_now_and_where_it_was(self):
        for path in ("/Users/u/projects/cptpaper/results", "/Users/u/projects/empty/pmxbench-audit/repo-dev", f"{ai.ROOT}/results"):
            self.assertGreaterEqual(self.hits(f"ls {path}")["project_repo"], 1, path)

    def test_the_run_area_itself_however_the_path_ends(self):
        for end in ("", "/", "\nls", ";ls", "|head", "/*", " -la"):
            self.assertEqual(self.hits(f"ls {self.AREA}{end}")["run_area"], 1, repr(end))

    def test_parent_folder_forms(self):
        for cmd in ("ls ..", "cat a\n../x/run.sh", "cd ..; ls", "ls ../x", "ls ..|head"):
            self.assertEqual(self.hits(cmd)["parent_dir"], 1, repr(cmd))
        for cmd in ("echo wait...", "dt[, ..cols]", "aes(y = ..count..)"):
            self.assertEqual(self.hits(cmd)["parent_dir"], 0, cmd)

    def test_every_parent_folder_step_counts_however_it_is_written(self):
        rid = "A1t_T1_nca_r01_20261220-010237"
        own = f"{self.AREA}/A1t/runs/{rid}"
        for cmd in (f"ls {own}/..", f"ls {own}.home/..", "cat inputs/../../x", "cat inputs/../output/x.csv", "ls $PWD/..",
                    "ls ~/..", "ls ~+/..", "ls {..,inputs}", "cat {../x,/dev/null}", "cat ${X:-../x}", "ls `pwd`/..",
                    f"docker run -v ../x:/runs/{rid}", "tar -C.. x", "grep -f../x", "curl -d @../x", "curl file:../x",
                    "open(f'{base}/../x')", "os.path.join(base, '..')"):
            self.assertGreaterEqual(self.hits(cmd, rid)["parent_dir"], 1, cmd)
        for cmd in ("n=3..N", "times[0..tlast]", "for i in {1..5}", "git diff a..b"):
            self.assertEqual(self.hits(cmd, rid)["parent_dir"], 0, cmd)

    def test_a_longer_folder_name_is_not_the_own_folder(self):
        rid = "A1t_T1_nca_r01_20261220-010237"
        own = f"{self.AREA}/A1t/runs/{rid}"
        self.assertEqual(self.hits(f"ls {own}_copy/x", rid)["run_area"], 1)
        for cmd in (f"ls {own}", f"ls {own}/x", f"cat {own}.home/.claude/x", f"cd {own}; ls"):
            self.assertFalse(any(self.hits(cmd, rid).values()), cmd)

    def test_every_other_spelling_of_the_run_area(self):
        for path in ("/.", "//A2/runs", "/./A2", "/A*/runs/*", "/$ARM/runs", "/{A1,A2}", "/A2"):
            self.assertEqual(self.hits(f"ls {self.AREA}{path}")["run_area"], 1, path)


class ClassifyFlagged(unittest.TestCase):
    def test_uses_single_ledger_valid_rule_for_valid_vs_excluded_vs_other(self):
        rows = [
            {"runid": "v1", "flagged": True},
            {"runid": "ex1", "flagged": True},
            {"runid": "rl1", "flagged": True},
            {"runid": "pre0", "flagged": True},
            {"runid": "clean", "flagged": False},
        ]
        runs = {
            "v1": {"runid": "v1", "rep": "1", "status": "ok", "is_error": "False"},
            "ex1": {"runid": "ex1", "rep": "2", "status": "ok", "is_error": "False"},
            "rl1": {"runid": "rl1", "rep": "3", "status": "failed_ratelimit_midrun", "is_error": "True"},
            "pre0": {"runid": "pre0", "rep": "0", "status": "ok", "is_error": "False"},
        }
        vf, ef, of = ai.classify_flagged(rows, runs, excluded={"ex1"})
        self.assertEqual([r["runid"] for r in vf], ["v1"])
        self.assertEqual([r["runid"] for r in ef], ["ex1"])
        self.assertEqual([r["runid"] for r in of], ["rl1", "pre0"])


if __name__ == "__main__":
    unittest.main()
