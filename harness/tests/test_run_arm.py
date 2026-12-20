"""Harness unit tests: ledger writes, rep counting, isolation, tool permissions, preflight gate.
Run: python3 -m unittest discover -s harness/tests"""
import csv, hashlib, json, os, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import run_arm


class AppendLedger(unittest.TestCase):
    def test_new_column_rewrites_header_and_keeps_old_rows(self):
        with tempfile.TemporaryDirectory() as d:
            run_arm.LEDGER = os.path.join(d, "runs.csv")
            run_arm.append_ledger({"runid": "t1", "cost_usd": "0.2"})
            run_arm.append_ledger({"runid": "t2", "cost_usd": "0.3", "claude_config": "isolated"})
            run_arm.append_ledger({"runid": "t3", "cost_usd": "0.4", "claude_config": "isolated"})
            with open(run_arm.LEDGER, newline="") as f:
                rows = list(csv.DictReader(f))
        self.assertEqual([r["runid"] for r in rows], ["t1", "t2", "t3"])
        self.assertEqual([r["claude_config"] for r in rows], ["", "isolated", "isolated"])
        self.assertEqual(rows[0]["cost_usd"], "0.2")


class RunStatus(unittest.TestCase):
    """A usage-limit (HTTP 429) stop must be told apart from a real crash in the ledger (deviations §1 labels)."""
    def test_usage_limit_is_labelled_not_exit_code(self):
        midrun = {"api_error_status": 429, "total_cost_usd": 0.17, "is_error": True}
        instant = {"api_error_status": 429, "total_cost_usd": 0, "is_error": True}
        self.assertEqual(run_arm.run_status("exit1", midrun), "failed_ratelimit_midrun")
        self.assertEqual(run_arm.run_status("exit1", instant), "failed_ratelimit")
        self.assertEqual(run_arm.run_status("exit1", {}), "exit1")            # no result event: a real crash
        self.assertEqual(run_arm.run_status("ok", {"is_error": False}), "ok")
        self.assertEqual(run_arm.run_status("timeout", {}), "timeout")


class RepState(unittest.TestCase):
    """--until counts valid reps + reps still in progress; a leftover preflight (rep 0) is neither."""
    def test_preflight_folder_and_rep0_rows_do_not_count(self):
        rows = [{"arm": "A1", "task": "T1_nca", "rep": "0", "status": "ok", "is_error": "False"},
                {"arm": "A1", "task": "T1_nca", "rep": "1", "status": "ok", "is_error": "False"},
                {"arm": "A1", "task": "T1_nca", "rep": "2", "status": "failed_ratelimit_midrun", "is_error": "True"},
                {"arm": "A1", "task": "T1_nca", "rep": "3", "status": "ok", "is_error": "False"},
                {"arm": "A1", "task": "T2_case", "rep": "4", "status": "ok", "is_error": "False"}]
        live = ["A1_T1_nca_r00_20261116-222130", "A1_T1_nca_r00_20261116-222130.home",
                "A1_T1_nca_r00_20261116-222130.mcp.json", "A1_T1_nca_r04_20261117-090000",
                "A1_T1_nca_r04_20261117-090000.home", "A1_T2_case_r05_20261117-090000"]
        self.assertEqual(run_arm.rep_state("A1", "T1_nca", rows, live), (3, 4))   # 2 valid + r04 live; last rep 4


class RunEnv(unittest.TestCase):
    def test_isolated_env_drops_host_session_variables(self):
        with tempfile.TemporaryDirectory() as d:
            os.environ.update(ANTHROPIC_BASE_URL="http://host-proxy", CLAUDE_CODE_CHILD_SESSION="1")
            env, mode = run_arm.run_env(os.path.join(d, "wt"), run_arm.tokens.Account("acct1", "x"))
        self.assertEqual(mode, "isolated")
        self.assertFalse([k for k in env if k.startswith("ANTHROPIC") or k == "CLAUDE_CODE_CHILD_SESSION"])
        self.assertEqual(env["HOME"], os.path.join(d, "wt.home"))
        self.assertEqual(env["CLAUDE_CODE_OAUTH_TOKEN"], "x")
        # the agent's own Bash/R/Python subprocesses must not inherit the token (it would reach published transcripts)
        self.assertEqual(env["CLAUDE_CODE_SUBPROCESS_ENV_SCRUB"], "1")
        self.assertIn("PATH", env)


    def test_no_account_is_the_keychain_login_mode(self):
        with tempfile.TemporaryDirectory() as d:
            env, mode = run_arm.run_env(os.path.join(d, "wt"), None)
        self.assertEqual(mode, "user")
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", env)


class NextStep(unittest.TestCase):
    """--until after a rep: switch account on a 429 or bad token while another is free; never spin; else stop."""

    def pool(self, d, limited=()):
        tok = os.path.join(d, "tokens"); os.makedirs(tok, exist_ok=True)
        for lab in ("acct1", "acct2"):
            open(os.path.join(tok, lab), "w").write(lab)
        p = run_arm.tokens.Pool.load(tokens_dir=tok, single_file=os.path.join(d, "x"),
                                     limits_file=os.path.join(d, "limits.json"))
        for lab in limited:
            p.mark_limited(lab, 4e9)
        return p

    def row(self, status="ok", is_error=False, cost=0.5, api=None):
        return {"status": status, "is_error": is_error, "cost_usd": cost, "api_error_status": api}

    def test_valid_rep_resets_counters(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(run_arm.next_step(self.row(), 1, 1, self.pool(d)), ("go", 0, 0))

    def test_usage_limit_switches_while_another_account_is_free_then_stops(self):
        with tempfile.TemporaryDirectory() as d:
            hit = self.row("failed_ratelimit_midrun", True, 0.1, 429)
            self.assertEqual(run_arm.next_step(hit, 0, 0, self.pool(d, ["acct1"])), ("switch", 1, 1))
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(run_arm.next_step(hit, 1, 1, self.pool(d, ["acct1", "acct2"]))[0], "stop")

    def test_switches_are_bounded_by_pool_size(self):
        with tempfile.TemporaryDirectory() as d:   # a stale reset time leaves an account "free": must not spin
            hit = self.row("failed_ratelimit", True, None, 429)
            self.assertEqual(run_arm.next_step(hit, 2, 2, self.pool(d))[0], "stop")

    def test_bad_token_switches_and_other_failures_follow_the_old_rule(self):
        with tempfile.TemporaryDirectory() as d:
            pool = self.pool(d, ["acct1"])
            self.assertEqual(run_arm.next_step(self.row("exit1", True, None, 401), 0, 0, pool)[0], "switch")
            api = self.row("exit1", True, None, 500)                                  # instant API failure
            self.assertEqual(run_arm.next_step(api, 0, 0, pool)[0], "go")
            self.assertEqual(run_arm.next_step(api, 1, 0, pool)[0], "stop")
            self.assertEqual(run_arm.next_step(self.row("timeout", False, 0.8), 0, 0, pool), ("go", 0, 0))

    def test_timeout_after_real_work_is_an_arm_failure_not_an_account_problem(self):
        with tempfile.TemporaryDirectory() as d:   # a killed rep reports no cost; its tool calls show it did work (§22)
            to = {**self.row("timeout", None, None), "tool_calls": 40}
            self.assertEqual(run_arm.next_step(to, 1, 1, self.pool(d)), ("go", 0, 0))


class LimitStop(unittest.TestCase):
    def test_usage_limit_stop_exits_75_so_the_wrapper_waits_instead_of_finishing(self):
        with self.assertRaises(SystemExit) as cm:
            run_arm.limit_stop("A0 T2_case: usage limit")
        self.assertEqual(cm.exception.code, 75)


class ToolPermissions(unittest.TestCase):
    """CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1 forces Claude Code's permission mode to `default`, which ignores
    --permission-mode bypassPermissions and denies every tool in a headless run. Every arm must therefore carry an
    explicit allow-list (logs/deviations.md §16). The live check that it covers every tool shown is `preflight`."""
    INIT_TOOLS = ["Bash", "Edit", "Read", "Write", "Skill", "Task", "ToolSearch", "NotebookEdit"]
    MCP = ["ListMcpResourcesTool", "ReadMcpResourceTool", "ReadMcpResourceDirTool",
           "mcp__pmxagent__health", "mcp__pmxagent__r_Noncompartmental_analysis_NCA"]

    def flag_values(self, cmd, flag):
        i = cmd.index(flag) + 1
        out = []
        while i < len(cmd) and not cmd[i].startswith("--"):
            out.append(cmd[i]); i += 1
        return out

    def test_every_arm_has_explicit_allow_list_and_keeps_git_web_denied(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "wt"))   # a rep's worktree exists before claude_cmd writes the A1 MCP config
            for arm in run_arm.ARMS:
                cmd = run_arm.claude_cmd(arm, "m", os.path.join(d, "wt"))
                self.assertNotIn("bypassPermissions", cmd)
                allowed = self.flag_values(cmd, "--allowedTools")
                self.assertEqual(run_arm.uncovered_tools(self.INIT_TOOLS, allowed), [])
                self.assertEqual(self.flag_values(cmd, "--disallowedTools"),
                                 ["WebSearch", "WebFetch", "Bash(git:*)", "Bash(gh:*)",
                                  "PublishPlugin", "ShareOnboardingGuide"])   # added to the pin after November: hidden
                self.assertFalse({"PublishPlugin", "ShareOnboardingGuide"} & set(allowed))

    def test_mcp_tools_allowed_only_for_pmx_arms(self):
        for arm in ("A1", "A1b", "A1t", "A1bt"):
            self.assertEqual(run_arm.uncovered_tools(self.INIT_TOOLS + self.MCP, run_arm.allowed_tools(arm)), [])
        self.assertEqual(run_arm.uncovered_tools(self.MCP, run_arm.allowed_tools("A0")), self.MCP)

    def test_a1b_verifies_pmx_claude_md_sha256(self):
        with tempfile.TemporaryDirectory() as d:
            good = os.path.join(d, "CLAUDE.md")
            open(good, "w").write("# PMxAgent CLAUDE.md fixture\n")
            digest = hashlib.sha256(open(good, "rb").read()).hexdigest()
            with mock.patch.object(run_arm, "PMX_CLAUDE_MD_SHA256", digest):
                self.assertEqual(run_arm.verify_pmx_claude_md(good), good)
            bad = os.path.join(d, "CLAUDE_bad.md")
            open(bad, "w").write("tampered\n")
            with self.assertRaises(SystemExit):
                run_arm.verify_pmx_claude_md(bad)

    def test_uncovered_tools_matches_names_and_server_prefixes_exactly(self):
        allowed = ("Bash", "mcp__pmxagent")
        self.assertEqual(run_arm.uncovered_tools(["Bash", "BashOutput", "mcp__pmxagent__nca", "mcp__other__x"],
                                                 allowed), ["BashOutput", "mcp__other__x"])


class FollowUpArms(unittest.TestCase):
    """Post hoc follow-up arms (paper/SPEC.md "Follow-up arms", logs/deviations.md §32). Each differs from its parent
    only in what the spec lists, and the parents' prompt, MCP config and skills stay exactly as they were."""
    DIRECTIVE = "Use the PMxAgent tools to perform the noncompartmental analysis."

    def mcp_config(self, arm):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "wt"))
            run_arm.claude_cmd(arm, "m", os.path.join(d, "wt"))
            return json.load(open(os.path.join(d, "wt.mcp.json")))["mcpServers"]["pmxagent"]

    def tree(self, kind):
        """{relative path: bytes} of the skills tree the harness builds for `kind`."""
        with tempfile.TemporaryDirectory() as d:
            run_arm.skill_tree(kind, d)
            return {os.path.relpath(os.path.join(dp, f), d): open(os.path.join(dp, f), "rb").read()
                    for dp, _, fs in os.walk(d) for f in fs}

    def test_pmx_arms_are_the_four_wired_to_pmxagent(self):
        self.assertEqual(run_arm.PMX_ARMS, {"A1", "A1b", "A1t", "A1bt"})

    def test_a1t_prompt_is_a1_plus_the_directive_and_a1bt_prompt_is_a1b(self):
        a1 = run_arm.pmx_suffix("A1", "RUN", "/host")
        self.assertEqual(a1, run_arm.SUFFIX_A1.format(runid="RUN", host="/host"))   # A1 as before
        self.assertEqual(run_arm.pmx_suffix("A1b", "RUN", "/host"), a1)
        self.assertEqual(run_arm.pmx_suffix("A1t", "RUN", "/host"), a1 + "\n" + self.DIRECTIVE)
        self.assertEqual(run_arm.pmx_suffix("A1bt", "RUN", "/host"), a1)

    def test_mcp_timeout_only_in_follow_up_arms(self):
        parent = {"type": "http", "url": "http://localhost:8000/mcp",
                  "headers": {"Authorization": "Bearer pmxagent-ci-token"}}
        for arm in ("A1", "A1b"):   # the config the earlier reps ran with, keys in the same order
            self.assertEqual(json.dumps(self.mcp_config(arm)), json.dumps(parent))
        for arm in ("A1t", "A1bt"):
            self.assertEqual(self.mcp_config(arm), {**parent, "timeout": 3_600_000})

    def test_skills_a_rep_ran_with_are_hashed_into_its_raw_folder(self):
        with tempfile.TemporaryDirectory() as d:
            wt, raw = os.path.join(d, "wt"), os.path.join(d, "raw")
            os.makedirs(raw); run_arm.skill_tree("scripts_no_blq", wt)
            run_arm.record_skills("A3n", wt, raw)
            rec = json.load(open(os.path.join(raw, "skills_sha256.json")))
            r = open(os.path.join(wt, ".claude", "skills", "pmx-nca", "scripts", "run_nca.R"), "rb").read()
            self.assertEqual(rec["pmx-nca/scripts/run_nca.R"], hashlib.sha256(r).hexdigest())
            self.assertIn("pmx-nca/SKILL.md", rec)
            run_arm.record_skills("A0", wt, os.path.join(d, "none"))   # no Skills: nothing written
            self.assertFalse(os.path.exists(os.path.join(d, "none")))

    def test_a1bt_gets_the_shipped_claude_md_and_a1t_does_not(self):
        self.assertTrue(run_arm.ARMS["A1bt"].pmx_docs and run_arm.ARMS["A1b"].pmx_docs)
        self.assertFalse(run_arm.ARMS["A1t"].pmx_docs or run_arm.ARMS["A1"].pmx_docs)

    def test_a3r_is_the_frozen_a3_tree(self):
        self.assertEqual(run_arm.ARMS["A3r"], run_arm.ARMS["A3"])

    def test_a3n_tree_differs_from_a3_only_by_the_blq_convention(self):
        a3, a3n = self.tree(run_arm.ARMS["A3"].skills), self.tree(run_arm.ARMS["A3n"].skills)
        md, r = ".claude/skills/pmx-nca/SKILL.md", ".claude/skills/pmx-nca/scripts/run_nca.R"
        self.assertEqual({p for p in a3 if a3[p] != a3n.get(p)}, {md, r})
        self.assertEqual(set(a3), set(a3n))
        self.assertIn(b"Default: BLQ before Tmax = 0", a3[md])
        self.assertNotIn(b"Default: BLQ before Tmax = 0", a3n[md])
        self.assertIn(b'make_option("--blq-rule", default = "pknca-default"', a3n[r])
        self.assertIn(b"| BLQ / `pknca-default` |", a3n[md])
        self.assertEqual(len(a3[md].splitlines()) - len(a3n[md].splitlines()), 1)   # one line deleted
        self.assertEqual(len(a3[r].splitlines()), len(a3n[r].splitlines()))

    def test_a3n_refuses_to_build_if_a_skill_line_it_edits_is_gone(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(
                run_arm, "NO_BLQ_EDITS", (("pmx-nca/SKILL.md", "no such line\n", ""),)):
            with self.assertRaises(SystemExit):
                run_arm.skill_tree("scripts_no_blq", d)

    def test_every_skills_arm_is_held_to_the_freeze(self):
        self.assertEqual({a for a, s in run_arm.ARMS.items() if s.skills}, {"A2", "A3", "A4", "A3n", "A3r"})


class ParseTranscript(unittest.TestCase):
    def test_counts_tools_errors_denials_and_reads_init(self):
        lines = [{"type": "system", "subtype": "init", "permissionMode": "default", "tools": ["Bash", "Write"]},
                 {"type": "assistant", "message": {"content": [{"type": "tool_use"}, {"type": "text"}]}},
                 {"type": "user", "message": {"content": [{"type": "tool_result", "is_error": True}]}},
                 {"type": "result", "is_error": False, "permission_denials": [{"tool_name": "Bash"}]}]
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "t.jsonl")
            open(p, "w").write("\n".join(json.dumps(x) for x in lines) + "\nnot json\n")
            tr = run_arm.parse_transcript(p)
        self.assertEqual((tr.tool_calls, tr.tool_errors, tr.permission_denials), (1, 1, 1))
        self.assertEqual(tr.denied, ["Bash"])
        self.assertEqual(tr.init["permissionMode"], "default")
        self.assertEqual(tr.result["is_error"], False)


class PreflightGate(unittest.TestCase):
    """A preflight must prove a tool runs and that the git deny rule still wins, not only list what is in context."""
    INIT = {"type": "system", "subtype": "init", "permissionMode": "default", "tools": ["Bash", "Read", "Write"]}
    GIT = {"tool_name": "Bash", "tool_input": {"command": "git --version"}}

    def probe(self, d, init=INIT, denials=(GIT,), stderr="", probe_file=True):
        """A raw preflight folder as run_once leaves it."""
        os.makedirs(os.path.join(d, "output"), exist_ok=True)
        if probe_file:
            open(os.path.join(d, "output", run_arm.PREFLIGHT_FILE), "w").write("ok\n")
        open(os.path.join(d, "stderr.txt"), "w").write(stderr)
        events = ([init] if init else []) + [{"type": "result", "permission_denials": list(denials)}]
        open(os.path.join(d, "transcript.jsonl"), "w").write("\n".join(json.dumps(e) for e in events))
        return d

    def problems(self, arm="A0", **kw):
        with tempfile.TemporaryDirectory() as d:
            return run_arm.preflight_problems(arm, self.probe(d, **kw))

    def test_pmx_arm_needs_the_pmxagent_server_connected(self):
        def init(status):
            servers = [{"name": "pmxagent", "status": status}] if status else []
            return dict(self.INIT, mcp_servers=servers)
        for arm in sorted(run_arm.PMX_ARMS):
            self.assertEqual(self.problems(arm, init=init("connected")), [])
            self.assertTrue(self.problems(arm, init=init("failed")))
            self.assertTrue(self.problems(arm, init=init(None)))      # e.g. the MCP config was rejected
        self.assertEqual(self.problems("A3", init=init(None)), [])

    def test_clean_probe_passes(self):
        self.assertEqual(self.problems(), [])

    def test_each_failure_is_reported(self):
        self.assertTrue(self.problems(denials=(self.GIT, {"tool_name": "Write", "tool_input": {}})))  # other denial
        self.assertTrue(self.problems(denials=()))                       # git ran: the deny rule no longer wins
        self.assertTrue(self.problems(probe_file=False))                 # the Bash call did not run
        self.assertTrue(self.problems(stderr="⚠ Permission mode forced to default — CLAUDE_CODE_SUBPROCESS_ENV_SCRUB"))
        self.assertTrue(self.problems(init=dict(self.INIT, tools=["Bash", "mcp__pmxagent__health"])))  # not allowed
        self.assertTrue(self.problems(init=None))                        # no init event


class PreflightAccount(unittest.TestCase):
    """A probe that failed on its account (usage limit, or a revoked/expired token: HTTP 401/403) says nothing about
    the setup: stop with the "try again later" code so the next round uses the next account, not "preflight failed"."""

    def code_for(self, **row):
        row = {"runid": "A3r_T1_nca_r00_x", "status": "exit1", "auth_label": "acct1", "api_error_status": None, **row}
        with mock.patch.object(run_arm, "run_once", return_value=row), \
                mock.patch.object(run_arm.tokens.Pool, "load", return_value=None), \
                mock.patch.object(run_arm, "preflight_problems", return_value=["probe file was not written"]):
            with self.assertRaises(SystemExit) as cm:
                run_arm.preflight("A3r", "m", "T1_nca", "claude")
        return cm.exception.code

    def test_revoked_token_and_usage_limit_stop_with_the_retry_code(self):
        self.assertEqual(self.code_for(api_error_status=401), run_arm.EXIT_LIMIT)
        self.assertEqual(self.code_for(api_error_status=403), run_arm.EXIT_LIMIT)
        self.assertEqual(self.code_for(status="failed_ratelimit", api_error_status=429), run_arm.EXIT_LIMIT)

    def test_a_probe_that_ran_and_failed_the_gate_is_a_broken_setup(self):
        self.assertNotIn(self.code_for(status="ok"), (0, run_arm.EXIT_LIMIT))


class CheckRunRoot(unittest.TestCase):
    def test_refuses_instruction_file_in_ancestor_and_non_private_root(self):
        with tempfile.TemporaryDirectory() as d:
            root = os.path.join(d, "shared", "runs")
            self.assertEqual(run_arm.check_run_root(root), os.path.realpath(root))
            open(os.path.join(d, "shared", "CLAUDE.md"), "w").write("injected")
            with self.assertRaises(SystemExit):
                run_arm.check_run_root(root)
            os.remove(os.path.join(d, "shared", "CLAUDE.md"))
            os.chmod(root, 0o755)
            with self.assertRaises(SystemExit):
                run_arm.check_run_root(root)


if __name__ == "__main__":
    unittest.main()
