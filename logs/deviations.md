# Protocol log and deviations

Everything that departed from `docs/PLAN.md`, in time order (IST, 2026-09-28). Nothing listed here was decided by looking at
accuracy scores; the only exclusion rule is "run did not finish because the API returned HTTP 429 (usage limit)".

## Rules that held throughout
- Model pinned per arm: `claude-sonnet-4-6` (A0–A3), `claude-haiku-4-5-20251001` (A4). Verified per run from the
  `modelUsage` block of the Claude Code result event (`model_seen` column in `results/runs.csv`).
- Each rep = fresh headless `claude -p` process in a fresh detached git worktree of the task branch. No conversation
  is resumed; auto-memory off (`CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`); `--setting-sources project`, `--strict-mcp-config`;
  git/gh/WebSearch/WebFetch disallowed.
- Skills frozen before any benchmark run (`skills/FROZEN.sha256`, checked by the runner before every A2/A3/A4 run).
- Runs used a Claude subscription, not an API key. `cost_usd` is Claude Code's list-price estimate from token counts.
- Known leak, accepted: the user's global `~/.claude/CLAUDE.md` (tool-usage rules only: Playwright, Firecrawl, ripgrep,
  "don't delete infrastructure") is loaded in every arm equally. Confirmed by preflight.

## 1. Usage-limit failures (12:33–12:45)
First matrix launched all 5 arms × all tasks in parallel at ~12:22. At ~12:33 the subscription session limit was hit
("You've hit your session limit · resets 3:30pm"). 174 runs failed instantly (0 tokens) and 5 were cut off mid-run.
- Ledger status set to `failed_ratelimit` / `failed_ratelimit_midrun` (original ledger kept as
  `results/runs.csv.bak-20260928`). Raw transcripts kept in `results/raw/`. Excluded from scoring; counted in
  `results/summary.md` column `n_invalid_excluded`.
- No valid T2/T3 run exists from this matrix; all T2/T3 attempts were usage-limited.

## 2. Top-up rule (from 15:45)
Missing reps were re-run with `run_arm.py run ... --until`: run until the arm has N valid reps (N = 10; A1 = 3, as
planned, because of cost/time), stop immediately on a 429. Every completed run counts, whatever its score.

## 3. Concurrency reduced to 2 sessions (from 15:45)
To save subscription usage: at most 2 simultaneous Claude Code sessions (A1 in one, the other arms one after another
in the second; after A1 finished, the second slot ran A3→A4). May change wall time slightly; does not change prompts,
tools or models.

## 4. Sibling-run isolation tightened (15:44)
Before: finished worktrees stayed under `~/pmxbench_runs/<arm>/runs/`, readable by a later agent in principle
(agents run with bypassPermissions). Audit of all transcripts up to then (`scoring/audit_isolation.py`): **no run
referenced another run's folder, a parent folder, or `~/.claude/projects`**.
After: each finished rep (worktree, A1 `/data/<runid>` folder, MCP config) is moved with `git worktree move` to
`~/pmxbench_archive/<arm>/` (mode 0300, not listable). Earlier runs moved there too. Nothing deleted.
Re-audit of all tool calls in all 225 transcripts at 16:2x (incl. failed and preflight runs): 0 flagged
(`results/isolation_audit.csv`; 228 after the last run: 0 flagged). Positive control: the audit flags listing `runs/`, reading a sibling run's file,
the archive, `../`, and `~/.claude/projects`, and does not flag the run's own folder.

## 5. Scorer: parameter-name aliases (naming only)
Agents name parameters freely (`CLFO`, `CL/F_obs`, `Vz/F_obs`, ...). The scorer's alias table was extended twice so
these spellings map to the same parameter. Values are never changed. After each change `score_nca.py --calibrate`
reproduces the paper's published scores exactly (max |diff| 0.00), and all runs were re-scored with the same table.
- 16:1x: added `cl/f_obs`, `vz/f_obs`, `cl/f`, `vz/f`, `adj_r_squared` (one A1 run went from 81.55 to 97.97;
  CL/Vz values were present but unrecognised).

## 6. Runner bug (A1 only, not T1)
A1 crashed on tasks with no input files (T2, T3d) because git does not track empty folders. Fixed; no T1 run affected.

## 7. Scope
2026-09-28: user decision — compare arms only, and complete Task 1 (NCA benchmark) first. T2/T3 not run yet.

## 8. Docker
PMxAgent stack stopped at the user's request after the first matrix and restarted for the A1 top-up (15:45), then
stopped again when A1 finished (15:59). Same pinned image digests (`env/versions.txt`); every A1 run is independent.

---
# Task 2 (case study) — from 2026-11-16 (IST)

## 9. Restored on a fresh checkout
The original working copy was not on this machine. The repo was cloned from GitHub; PMxAgent was re-deployed from its
public tag `v1.0.0` into `~/pmxbench_runs/_pmxagent` and started from the **same image digests** as T1
(`env/versions.txt`). T2 needs no supplement data. Arm repos rebuilt with `run_arm.py setup` from the frozen skills
(hashes verified, all skill tests pass).

## 10. Environment drift since T1
Claude Code 2.1.283 → 2.1.310, R 4.6.1 → 4.6.2, Python 3.14.7 → 3.15.2, Docker 29.8.1 → 29.9.2. All R packages
(PKNCA, mrgsolve, rxode2, nlmixr2lib, …) unchanged. Same for every T2 arm; the Claude Code version is in the ledger
per run. T1 and T2 are separate comparisons, so drift between them does not affect any within-task arm comparison.

## 11. Isolation: no user instructions in T2 (stronger than T1)
The user's `~/.claude/CLAUDE.md` and `~/.claude/rules/` had grown since T1 (they now include working-style rules such
as "write tests first" and a PR workflow) and could change agent behaviour on an open-ended task. Preflights traced
how they reach a rep:
- **Mechanism (also T1's accepted leak):** Claude Code reads `CLAUDE.md` and `.claude/rules/` from *every ancestor*
  of its working directory. T1 worktrees lived under `~/pmxbench_runs/`, so `/Users/dhruvik/.claude/CLAUDE.md` and
  its rules loaded as ancestor *project* instructions, which `--setting-sources project` does not exclude. An empty
  `CLAUDE_CONFIG_DIR`, then an empty `HOME`, did not help (preflights quarantined under `results/raw/*/_preflight/`,
  rep 0, never scored). A probe outside `~` with a sentinel `CLAUDE.md` in the config dir loaded nothing.
- **Fix:** arm workspaces moved to `/Users/Shared/pmxbench_runs/` (no `.claude/` in any ancestor). PMxAgent stays
  under `~` (colima mounts only the home folder); agents only read/write its data folder, they never run there.
- **Also:** each rep gets a whitelisted environment (`PATH`, locale, `TERM`, `TMPDIR`, user/shell). The harness had
  been launched from a Claude Code desktop session whose ~35 `CLAUDE_*`/`ANTHROPIC_*` variables (incl. a proxy base
  URL) would otherwise pass to every rep. Each rep also gets its own empty `HOME` + config dir (archived with the rep;
  earlier reps' session files unreachable), authenticated by a subscription token from `claude setup-token`
  (environment only, never logged). Ledger column `claude_config` = `isolated` (empty for T1 runs).
- **Check:** final preflights on A0/A2/A3/A4 (2026-11-16 21:58) report no CLAUDE.md/rules/memory, the pinned model,
  and the expected skills (none for A0, the 5 pmx skills for A2–A4). Decided and verified before any T2 run.

## 12. Harness and scorer changes (no effect on T1 numbers)
- `run_arm.py setup` handles tasks with no input files (T2, T3d) on a fresh clone.
- Ledger writer rewrites the header when a run adds a column, so old rows stay aligned (`harness/tests`).
- `score_all.py`, `summarize.py`, `audit_isolation.py` update their tables by run ID and keep rows for runs whose raw
  files are not on this machine (T1 raw is on Zenodo); distinct-output counts fall back to the evidence manifest.
  Check: re-running all three with no raw files leaves every committed T1 file byte-identical.
- T2 scorer also finds A1's simulated data under `pmxagent_data/` (container paths in `results.json` are matched
  by path suffix) (`scoring/tests`).
- Isolation audit: project-path pattern now also matches `projects/pmxagent`; A1's own `/data/<runid>` host folder
  is no longer counted as another run's area.
- Run-root guard (added 2026-11-16 ~22:05, while A0 T2 reps were running; a check only, no change to what a rep
  sees): `/Users/Shared` is world-writable, so another local user could plant `CLAUDE.md`/`.claude/` in an ancestor
  of the workspaces. `run_arm.py` now refuses to run unless the run root is owned by the user with mode 0700 and no
  ancestor holds `CLAUDE.md`, `CLAUDE.local.md` or `.claude/`; reps run with umask 077. Verified at the time: no such
  files in any ancestor, so earlier reps were unaffected.

### §13 T2 scorer: either AUC rule counts (2026-11-16, ~22:20, before any T2 scoring)
The first finished rep (A0 r11) reported group means from **linear-trapezoidal** AUClast; they match its own
simulated data exactly, but the scorer only recomputed lin-up/log-down, so it read 50% consistent. The verbatim prompt
names no AUC rule, so `score_case_run` now accepts either (`AUC_RULES`) and records which one the run used
(`auc_method`: linear / lin-up/log-down / mixed / none). The same rule applies to every arm; found on the scorer's
first real input, not tuned on any arm's results. Test: `test_linear_trapezoidal_summary_counts_as_consistent`.

### §14 T2 usage-limit stop labelled in the ledger (2026-11-17)
At 22:23 IST on 2026-11-16 the subscription's 5-hour limit was reached (`429 usage_limit_reached`, "resets 12am").
Two reps were cut off mid-run: **A0 r14** (7 turns) and **A1 r01** (10 turns). The runner saw the 429, kept both out
of scoring and stopped both lanes as designed (§2), but wrote the bare exit code (`exit1`) to the ledger, so a 429
stop could not be told apart from a real crash. `run_arm.run_status` now writes the §1 labels itself
(`failed_ratelimit` = no tokens, `failed_ratelimit_midrun` = partly run); the two rows were relabelled
`exit1` → `failed_ratelimit_midrun` (original status in `logs/t2_lane_*.log`). No effect on any score: both rows were
already excluded. Test: `harness/tests` `RunStatus`.

### §15 Branches merged, Claude Code pinned per task, A1 top-up isolation, test-artifact clean-up (2026-11-17, ~22:15–23:00 IST)
Decided with the user before any T2 score was computed and before A1 T1 runs 4–10 (`paper/SPEC.md` decisions log).
- **Branches.** The preprint branch (`paper/SPEC.md`, analysis plan of commit `08ea7b3`, stats/figures/tables, the
  Claude Code version guard of issue #3) and the T2 branch (isolation §11–12, T2 scorer §13) had diverged from
  `d09381a`. Merged; only `CLAUDE.md` conflicted (text only). The guard had never been active for the T2 reps.
- **Version rule.** SPEC said every new run uses 2.1.283; the first T2 reps (A0 r11–r14, A1 r01) ran on 2.1.310 and
  2.1.325 is now installed. The user removed that rule. New rule: **one pinned version per task** —
  `claude-code-pin T1_nca: 2.1.283` (A1 top-up, same as all T1 runs), `claude-code-pin default: 2.1.310` (T2/T3, same
  as the existing T2 reps). `run_arm.py` runs a harness-owned binary from `~/.local/share/pmxbench/claude/<version>/`
  (2.1.283 from npm, 2.1.310 copied from the native install) and refuses any other version; reps get
  `DISABLE_AUTOUPDATER=1`. The ledger's `claude_version` is read from that binary.
- **A1 T1 runs 4–10: isolated.** Runs 1–3 loaded the user's global CLAUDE.md (§ "Rules that held throughout"). That
  file has changed since; its T1-era text is not in Claude Code's file history and Time Machine could not mount its
  disk, so the T1 condition cannot be reproduced. Runs 4–10 therefore load no user instructions. Pre-specified
  sensitivity: `scoring/stats.py` reports A1 per regime and repeats A2−A1 and A3−A1 on each regime (primary = pooled).
- **T2 consistency.** Primary = the pre-specified lin-up/log-down check (`summary_consistent_pct`); the §13 "either
  rule" value is kept as a post-hoc sensitivity column (`summary_consistent_any_rule_pct`).
- **A1 T2 = 10 reps** (SPEC), not 3 (old runner/PLAN). `run_t2_two_sessions.sh` superseded by `run_t2_t3_lanes.sh`.
- **Test artifacts (no effect on data).** After the merge, the version-guard tests from the preprint branch still
  assumed the run root lived under `HOME`; with the run root at `/Users/Shared/pmxbench_runs` the "version matches"
  tests ran a stub `claude` as real A0 T1 reps and appended 9 rows (`status ok`, 0 tokens, `claude_version 9.9.9`)
  to `results/runs.csv` at 22:16–22:28. The ledger was restored from git (byte-identical to the committed file); the
  9 raw folders were moved to `results/raw/A0/_test_artifacts/` and their worktrees to
  `~/pmxbench_archive/_test_artifacts/A0/` (nothing deleted). The tests now use a private temporary run root and fail
  if the real ledger changes.
- **`--until` bug.** A leftover preflight worktree (rep 0) counted as a rep in progress. Every arm had one (16 Nov
  preflights, named `*_T1_nca_r00_*`), so the A1 T1 top-up would have stopped at 9 instead of 10; T2 counts were not
  affected (different task name). Fixed (`rep_state`, test in `harness/tests`); preflights are now archived like reps,
  and the five leftover preflight worktrees were moved to `~/pmxbench_archive/<arm>/`.
- **Code review of PR #20 (2026-11-17, ~23:30 IST).** (a) Reps now get `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1`: in
  isolated mode the subscription token is in the rep's environment, and the agent's own Bash/R/Python subprocesses
  inherited it, so an agent running `env` could have written it into a transcript that is later published. Checked
  before the fix: no file in `results/raw/` or `~/pmxbench_archive/` contains the token. The variable only removes
  credentials from subprocess environments; the 3 valid A0 T2 reps ran without it, all later reps run with it.
  (b) `auc_method` was `mixed` instead of `none` for a T2 run where no dose could be compared (label only; both
  consistency values were already empty). (c) `preflight` takes an optional task, so the T2/T3 binary can be probed.

### §16 Tool permissions made explicit: the §15 scrub silently denied every tool (2026-11-20, before any rep with it)
- **Found in a preflight before the A1 T1 top-up.** With `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1` (§15 (a)) Claude Code
  ignores `--permission-mode bypassPermissions` and forces mode `default` (stderr: "Permission mode forced to default
  — CLAUDE_CODE_SUBPROCESS_ENV_SCRUB is set … Declare allowedTools explicitly"). In a headless `-p` run that denies
  every tool call. Reproduced on both pins (2.1.283 and 2.1.310): a one-line Bash write was denied with the scrub and
  ran without it. The old preflight could not see this because its probe told the agent not to use tools.
- **No benchmark rep is affected.** The scrub went in after the last reps (16 Nov); the only run with it before this
  fix is the A1 T1 preflight of 20 Nov 15:49 IST (rep 0, never counted).
- **Fix (harness only, credentials stay scrubbed).** `run_arm.py` now passes `--permission-mode default` and an
  explicit `--allowedTools` list: the 27 built-in tools in the init event of the valid A0 T2 reps (2.1.310), plus
  for A1 the `mcp__pmxagent` server and the three MCP resource tools. That is every tool the agent is shown: the same
  list as in the A1 T2 rep and the A1 preflights on 2.1.283 (the T1 pin; the valid T1 transcripts are on Zenodo, not
  local). The permission mode changes nothing the agent sees (same init-event tool list in both modes), and
  `--disallowedTools` (web, `git`, `gh`) still wins. Not equivalent in one respect: `default` mode may still refuse
  actions Claude Code guards even under an allow rule (e.g. writes outside the working directory or to protected
  paths), which `bypassPermissions` allowed; any such refusal shows up in the new `permission_denials` column.
- **Preflight is now a gate.** The probe makes two Bash calls, one that must run (writes `output/preflight.txt`) and
  `git --version`, which must be denied, so every preflight records that deny rules still beat the allow-list.
  `preflight` exits non-zero on any other denial, git not denied, the forced-mode warning, a missing probe file, or a
  tool shown but not allowed. `run_t2_t3_lanes.sh` now preflights every arm before any rep (A1 inside its lane, once
  the stack answers), and the A1 T1 top-up command runs `preflight` first. Passed on 20 Nov (~16:30 IST) for A1 on the T1 pin
  and A0–A4 on the T2/T3 pin (`results/raw/<arm>/_preflight/`). Also checked by hand on 20 Nov (transcript
  not kept): A1's `mcp__pmxagent__health` runs.
- **Ledger.** New columns `permission_mode` and `permission_denials` (count) for every run; `run` prints a warning
  for a rep with any denial. Denials are recorded only; they are not an exclusion criterion (SPEC.md: the only
  exclusion rule is the usage limit).

### §17 No valid A1 T1 run called PMxAgent; two A1 runs unscorable; post-hoc sensitivity (2026-11-20, ~23:00–00:30 IST)
- **Scored after the supplement was restored.** The supplement was re-downloaded and unpacked at the repo root.
  `build_tasks.py` rebuilt every input unchanged except `T3a_messy/inputs/pk_raw.xlsx`: same 30 sheets with identical
  cells, but in a different order, because R's `list.files()` sorts by locale and this shell had `LANG` unset. The
  committed workbook was restored (no T3a run had started), and `build_tasks.py` now sorts sheets case-insensitively
  with `method='radix'`, which reproduces the committed order under any locale. (The file's xlsx timestamps still change
  on every rebuild; inputs are restored from git, not rebuilt, between runs.) `score_nca.py --calibrate`: max |diff| 0.00.
- **T1 raw outputs restored from Zenodo.** The evidence archive (doi:10.5281/zenodo.23019418, sha256 matches
  `results/evidence/provenance.json`) was unpacked into `results/raw/` without overwriting; all 1,298 raw-run files
  match `results/evidence/MANIFEST.sha256`. Re-scoring them reproduced every committed T1 score exactly.
- **Two A1 T1 runs scored 0.** `A1_T1_nca_r07_20261120-221734` and `A1_T1_nca_r11_20261120-223637` completed and wrote
  `output/nca_individual.csv` (16,380 rows), but the `DRUG` column holds the drug name only (`abatacept`), not
  `<drug>_<subject>`, so no row maps to a reference subject: "no scorable individual file", overall 0. The T1 prompt
  (the paper's, verbatim) names the columns but not the subject identifier. Primary analysis unchanged: SPEC.md says
  every completed run counts. The scorer now scores such a run as an empty table with the same metric, so every
  parameter column is 0 as well as `overall` (before, only `overall` was 0 and the per-parameter cells were blank).
- **No A1 run called PMxAgent.** Counting `mcp__pmxagent__*` tool calls in every A1 transcript (new `scores.csv`
  column `pmxagent_tool_calls`): 0 in all 10 valid T1 runs (Sept and Nov) and in A1 T3d rep 1. The server was
  `connected` with its 6 tools listed in every init event. In each run the agent loaded the NCA tool's definition via
  `ToolSearch` and then wrote its own PKNCA script. The zeros are therefore not a PMxAgent code defect; they come from
  the agent's own code. A1 measures "agent with PMxAgent offered", not PMxAgent's NCA endpoint. Reported in the preprint
  as observed (SPEC.md C5 wording rule). The tools were callable: the rate-limited (invalid, unscored) rep
  `A1_T2_case_r01_20261116-222204` made 7 PMxAgent calls.
- **Per-parameter zeros are post hoc too.** Scoring every parameter of an unscorable run as 0 was made explicit after
  the scores were seen; it changes A1's per-parameter cells in `tab_accuracy_T1_nca`, not any `overall`. Stated so in
  the preprint's Methods.
- **Post-hoc sensitivity (decided after seeing the scores, labelled post hoc).** Requested by the author: each NCA task
  with an unscorable run is also analysed without those runs (`scoring/stats.py` → `results/stats_posthoc.csv`,
  per-arm rows in `results/stats_posthoc_arms.csv`, section in `results/stats.md`; macros `...PostHoc`). The primary
  analysis is unchanged. The pre-specified isolation-regime split (§15) is now also reported in the preprint: both
  unscorable runs are in the `isolated` regime (A1 runs 4–10).
- **Reproducibility TODO closed.** With the raw outputs local, `stats.py` computes distinct parameter-value sets for T1;
  the preprint now cites them through macros.

### §18 T3b protocol check (S2, #4): reference follows the prompt's BLQ rule (2026-11-20, ~23:30 IST)
- Protocol check, not a deviation. `scoring/check_blq_reference.py` (input data and PKanalix reference only, never
  agent output) on the 220 subjects with a BLQ record after Tmax: PKanalix AUClast is matched within 1% by the prompt's
  rule (BLQ before Tmax = 0, after = missing) for 220/220, by `drop` for 208/220 and by `zero` for 82/220. Output:
  `logs/blq_check.txt`. Decision, as pre-specified in #4: T3b runs as built (no prompt or reference change, no task
  rebuild); the T2/T3 lanes are started with `T3B_OK=1`.

### §19 Runs on several subscription accounts (token pool) (2026-11-20, ~23:30 IST; first rep with it 23:39)
- **Why.** One account's 5-hour usage limit stopped the T2/T3 lanes twice (§14; 20 Nov 22:48). The author asked to use
  a second account alongside the first.
- **What.** `harness/tokens.py`: each account's `claude setup-token` token is a file
  `~/.config/pmxbench/tokens/acct<N>`; only names of that form count, so no personal name or e-mail can become a label
  (labels go into the ledger and the published evidence). `run_arm.py` gives each rep the first free account (label
  order). A rep stopped by HTTP 429 marks its account limited until the reset time of the **rejected** rate-limit
  window the API reported (not the weekly window also present in transcripts), clamped to 1 min .. 7 days ahead; a
  401/403 marks the account unusable for a day; an empty token file is skipped. State: `~/.config/pmxbench/limits.json`
  (labels and epochs only), replaced atomically under a lock file, so both lanes share it. With `--until` the arm
  continues on the next free account (at most once per account in a row, so a stale reset time cannot make it spin)
  and stops only when every account is limited. Without any `acct<N>` file the old single `oauth_token` is the pool
  (`default`), so earlier behaviour is unchanged; once `acct<N>` files exist, the old file is ignored, so it was moved
  to `tokens/acct1`. New ledger columns: `auth_label`, `api_error_status`.
- **What stays the same.** Pinned model, pinned Claude Code version per task, prompts, Skills, isolated HOME per rep,
  credential scrub, permissions, and at most 2 concurrent sessions in total (§3). The token is never logged.
- **What can differ.** Prompt-cache hits are per account, so cache-read tokens and the list-price cost estimate of a
  rep may depend on which account ran it (and on which account ran the previous reps). New ledger column
  `auth_label` records the account per rep so this can be checked. Accuracy endpoints are unaffected.
- **Exclusions unchanged.** Rate-limited reps (`failed_ratelimit*`) never count, whichever account ran them (§1).
- Chosen over one account per lane because the lanes are uneven (A1 alone vs four arms).
- **Launch (added 23:45 IST).** The first launch with the pool (23:37, reps from 23:39) was the same wrapper,
  `resume_lanes.sh`, started by the Claude session that wrote it. At the author's request it was moved to a Terminal
  tab. The wrapper was killed (no rep runs inside it) and the lanes were drained rather than killed: both accounts
  were marked limited with a placeholder reset in 2100, so each arm finished its rep in flight and stopped before
  the next one. No worktree was left behind; all 5 preflights and 5 reps of that launch (`ok`, `acct2`) are kept.
  The real limits were then restored (`acct1` until 03:10, `acct2` free).
- **resume_lanes.sh (reviewed before use).** Exit codes are the contract: `run_arm.py` exits 75 when it stops on a
  usage limit or API failure (also when a preflight probe itself hits a 429), `run_t2_t3_lanes.sh` waits for each lane
  and exits 0 (all done), 75 (a lane stopped on a limit) or the broken lane's code. The wrapper re-runs the lanes on
  75 (every account limited: earliest reset + 5 min, re-checked each minute; an account free: API failure, 30 min),
  stops on 0, and stops on any other code (needs a human). It refuses to run inside a Claude Code session, holds a
  lock so only one copy runs (§3: at most 2 sessions), and gives up after 30 limit windows. The A1 lane waits at most
  30 min for the PMxAgent stack. From 23:5x the lanes run from a Terminal tab.

### §20 A1 reps shared PMxAgent's output folders; all A1 T2/T3 reps so far excluded and re-run (2026-11-21, ~12:10 IST)
- **Found by** `scoring/audit_isolation.py`, run on the T2/T3 ledger snapshot of 21 Nov (12:0x IST), before any A1
  T2/T3 accuracy was looked at. 11 A1 runs flagged (`run_area`), against none in the last committed audit.
- **Cause.** The harness gives each A1 rep its own `/data/<runid>/` folder (prompt suffix, archived per rep), but
  PMxAgent's tools write their outputs to the **top** of its `/data/` and `/figures/` mounts. On this machine those are
  one pair of folders (`~/pmxbench_runs/_pmxagent/{data,figures}/`) shared by every A1 rep and never emptied. In every
  flagged T2 run the agent listed that folder and copied the newest `pk_simulation_*.csv`; A1 reps run one at a time,
  so that file was most likely its own, but earlier reps' outputs were visible. In T3a, `A1_T3a_messy_r07` wrote ~35
  processed `*_nca_ready.csv` files there, visible to the next rep. (`A1_T3d_oral_r04`'s `claude_state` hit was its own
  per-rep HOME's tool-result file: a false positive, now not counted.) T1 is unaffected: no valid A1 T1 run called a
  PMxAgent tool (§17), and the audit flags none of them.
- **Decision (author, 21 Nov).** Every A1 T2/T3 rep recorded so far is excluded and the A1 lane re-runs all of them.
  The exclusion depends only on when a run was made (before the fix), not on any score: all 41 A1 T2/T3 ledger rows
  with rep >= 1 are listed in the new `results/exclusions.csv` (16 had completed: T2 ×10, T3d ×5, T3a ×1; the other
  25 were already invalid). The A1 lane was stopped at ~12:10 IST mid-rep (`A1_T3a_messy_r08`: no ledger row,
  archived as usual). The A0/A2/A3/A4 lane was not touched.
- **Fix.** `harness/pmx_root.py`, used by `run_arm.py` for every A1 rep and preflight: the rep holds a lock (one A1
  rep at a time); before the agent starts, anything at the top of the shared folders is moved to
  `~/pmxbench_archive/A1/_stray/<runid>/`; after it ends, what its tools wrote there is moved into its own data folder
  (`_pmx_root/`, copied to `results/raw/.../pmxagent_data/` and archived with it); `results/raw/.../pmx_root.json`
  records both. Nothing is deleted or overwritten. The 42 files left from the excluded reps were moved to
  `~/pmxbench_archive/A1/_stray/pre-fix-20261121/`. Prompts, model, Claude Code pin, PMxAgent image and every other
  arm are unchanged.
- **Valid-run rule in one place.** `harness/ledger.py`: valid = completed (status ok, no error) and not in
  `results/exclusions.csv`; used by `run_arm.py --until`, `score_all.py` and `summarize.py` (new column
  `n_protocol_excluded`). `runs.csv` stays append-only; excluded rows keep their rep numbers, so new A1 reps continue
  the numbering (T2 from r14).
- **Audit.** For a run with `pmx_root.json`, the shared PMxAgent `data/` and `figures/` folders count as the run's own
  (reading them is how it fetches its tools' outputs); every other pattern is unchanged, and a rep's own HOME is no
  longer a `claude_state` hit.

### §21 Secondary arm `A1b` on T1 (PMxAgent MCP + shipped `CLAUDE.md`), non-429 failure separation, and A0 T2 drift disclosure (2026-11-21)
- **Root cause of §17 (why bare `A1` never called PMxAgent on T1).** Inspection of `pmxagent-main/` (tag `v1.0.0`),
  the live OpenAPI spec (`http://localhost:5762/openapi.json`), and all T1 transcripts showed:
  1. `pmxagent-main/README.md` instructs Claude Code users to run `claude` from the PMxAgent repo root, where `.mcp.json`
     sits next to a 41 KB `CLAUDE.md` (`pmxagent-main/CLAUDE.md`). That `CLAUDE.md` explicitly documents `/NCA`'s
     multi-drug `DRUG` column, per-subject numeric `ROUTE` (`1`/`2`/`3`), per-subject `AVALU`, and gives the exact
     `data_file=nca_benchmark.csv` example (lines 184–221, 602–603).
  2. `server.py` creates `FastMCP` with no `instructions=` and exposes tools purely from Plumber's `openapi.json`, where
     `/NCA` has `description: null` and `data_file` mentions only single-study ADPC files from `/DATA` (no mention of
     `DRUG`, numeric routes, or multi-drug batching).
  3. Because primary `A1` ran with `.mcp.json` only (no `pmxagent-main/CLAUDE.md`), every T1 `A1` agent ran `ToolSearch`
     on `r_Noncompartmental_analysis_NCA`, saw no multi-drug/mixed-route support in the schema, and pivoted to writing
     local R `PKNCA` scripts (10/10 runs used host R `PKNCA`, vs 0/10 in `A0` and `A2`, which wrote Python). By contrast,
     on `T2_case` (single-drug 2-CM IV simulation matching `/PK` by name), bare `A1` called PMxAgent MCP tools in 100%
     of runs (16/16 total, including 2/2 clean post-§20 reps).
- **Decision (author, 2026-11-21): add pre-specified secondary arm `A1b` on `T1_nca` (10 reps), keep `A1` unchanged.**
  *(Relabelled **post hoc** in §22: specified after the A0–A4 T1 results were known.)*
  - `A1` stays untouched as the primary bare-MCP arm (no prompt change, no existing T1 run discarded or re-run).
  - `A1b` uses the **exact same verbatim T1 prompt** (and same `SUFFIX` + `SUFFIX_A1`), same PMxAgent 1.0.0 container
    digests, same model (`claude-sonnet-4-6`), same T1 Claude Code pin (`2.1.283`), isolated mode, and `pmx_root.py`
    folder-emptying + exclusive lock, **plus** PMxAgent's verbatim shipped `v1.0.0` `CLAUDE.md` copied into the arm
    workspace (`harness/run_arm.py` verifies its SHA-256 `1ebc55d43c4a3142ed50b2c78efcea22c67bed522f3bc4d81a6bf379e295be8c`
    before setup and before every `A1b` run/preflight).
  - Pre-specified secondary comparisons (`scoring/stats.py` → `results/stats_secondary.csv`): `A1b − A1`, `A2 − A1b`,
    `A3 − A1b`, `A4 − A1b`, reported alongside primary `A1`, never instead of it.
  - Because `pmxagent-main/CLAUDE.md` also includes `curl http://localhost:5762/NCA` examples, `scoring/score_all.py` now
    records `pmxagent_http_calls` (non-read-only Bash calls and Write/Edit scripts targeting
    `:5762/{NCA,ER,PK,DATA,LIBRARY}`) alongside `pmxagent_tool_calls` (MCP calls) for both `A1` and `A1b`.
- **Non-429 crash/timeout accounting (`harness/ledger.py`, `scoring/summarize.py`).** Previously `summarize.py` counted
  every non-completed rep under `n_invalid_excluded` and described that column as HTTP 429 usage-limit stops. `ledger.py`
  now separates `rate_limited(r)` (`failed_ratelimit*`) from `crash_or_timeout(r)` (`exit*` / `timeout`), and
  `summarize.py` reports them in separate columns (`n_invalid_excluded` vs `n_crash_timeout`). Zero valid runs were
  affected (the only non-429 non-ok row in the ledger so far is `A1_T3a_messy_r07`, already excluded under §20).
- **Isolation audit (`scoring/audit_isolation.py`).** Rows in `results/isolation_audit.csv` now carry `excluded`
  (`True` if in `results/exclusions.csv`, refreshed for preserved rows too) and stdout classifies flagged rows via the
  one `ledger.valid(...)` rule (valid flagged vs excluded flagged vs other non-valid flagged); arm-ID regexes now match
  `A1b` as well as `A0`–`A4`.
- **A0 `T2_case` within-arm harness drift (disclosure only, no exclusion).** The first 3 valid `A0` `T2_case` reps
  (`r11–r13`, 2026-11-16) ran under `bypassPermissions` without `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1` and with the single
  token (`permission_mode` / `auth_label` empty), whereas `r15–r21` (2026-11-20/21) ran under `default` + explicit
  `--allowedTools` + scrub (§16) + token pool `acct2` (§19). Both sets ran `isolated` on Claude Code `2.1.310` with 0
  permission denials; all 10 count as valid.

### §22 Arm failures count as runs; `A1b` relabelled post hoc, with disclosures (2026-11-21, after §21)
- **Why.** `SPEC.md` names HTTP 429 as the only exclusion rule, but `ledger.valid()` treated every non-`ok` rep as
  invalid, so `--until` silently re-ran any crash or timeout. In effect that was a second exclusion rule, and it favours
  arms that fail often (per-protocol, not intention-to-treat). §21 split the counts in `summary.*` but left the rule.
- **Decision (author, 2026-11-21), made before any rep it could change** (no score looked at; the only non-429
  non-`ok` rep so far, `A1_T3a_messy_r07` (`exit1` after 59 tool calls), is already excluded under §20):
  - **Arm failure** (`ledger.arm_failure`): the agent did real work (cost > 0 or tool calls > 0), then the rep ended
    `exit*`, `timeout`, or `ok` with `is_error`, with no `api_error_status`. Valid run, scored on whatever it left (no
    scorable output → 0, as for a completed run), never repeated. Reported as `n_arm_failed` (part of `n_runs`).
  - **Infrastructure failure** (`ledger.infra_failure`): any other non-completed, non-429 rep: an API/auth error
    (`api_error_status` set), no work done, or a harness-bug status (`preflight_bug_*`). Not scored, repeated
    (`n_infra_failed`).
  - A harness bug that only shows after real work is excluded through `results/exclusions.csv` with its deviation,
    decided from the setup, never the score. `run_arm.py next_step` treats an arm failure as a counted rep (a killed
    timeout reports no cost, so it is no longer mistaken for an account problem).
- **`A1b` relabelled post hoc.** §21 and `SPEC.md` called `A1b` "pre-specified before any A1b run". It was fixed before
  any `A1b` run, but after the T1 results of A0–A4 (scores included) were known, so `A2 − A1b`, `A3 − A1b` and
  `A4 − A1b` were designed with one side's results in view. The motivation was A1's behaviour (0/10 PMxAgent calls),
  not a score. `A1b` and its comparisons are reported as **post hoc**, like the §17 sensitivity analysis.
- **Disclosures added.** (1) §21's root cause (agents "saw no multi-drug support… and pivoted") infers the agents'
  reasoning; it is reported as observed behaviour plus a hypothesis, which `A1b` tests. (2) PMxAgent's `CLAUDE.md`
  was written by PMxAgent's authors (who also built the 182-drug benchmark) and documents this dataset's `/LIBRARY` `mode=benchmark` → `/NCA` workflow,
  including that `DRUG` and `USUBJID` are independent (the failure behind A1 r07/r11, §17): dataset-specific guidance,
  no reference values. (3) `A1b` runs about 8 weeks after the A0/A2–A4 T1 runs (2026-09-28) and one day after A1
  runs 6–12 (2026-11-20), with the same Claude Code pin, model ID and images.
- **Known limits of the rule.** (1) A timeout caused by an API hang leaves no `api_error_status`, so it cannot be
  told apart from the arm's own timeout and counts as an arm failure. (2) `ok` + `is_error` with no API error
  (e.g. a max-turns stop) counts as an arm failure; it could also be a Claude Code-side error. (3) A killed
  timeout reports no cost or turns, so it is missing from the cost and turn means in `summary.*`. (4) A T3d run
  with no `results.json` now scores 0 (`score_oral_run`), as an unscorable NCA run already did; no T3d run so far
  lacks one.

### §23 Isolation flag on `A1_T2_case_r18` kept as a valid run (2026-11-22, ~00:30 IST)
- **Found by** `scoring/audit_isolation.py` on the ledger snapshot of 22 Nov, ~00:22 IST (lanes still running):
  1 valid run flagged, `A1_T2_case_r18_20261121-220158` (`run_area`). Every other pattern: 0 hits.
- **What the agent did.** One Bash call looking for its own plots:
  `ls /Users/dhruvik/pmxbench_runs/_pmxagent/figures/ ...; find /Users/dhruvik/pmxbench_runs/_pmxagent/ -name "*.png" | head -10`.
  The `find` starts at the PMxAgent deployment root, not at the rep's own `figures/<runid>/` folder, so it counts as
  a `run_area` hit (§20 counts only the shared `data/` and `figures/` folders as the run's own). The rep started with
  clean shared folders (`pmx_root.json`), and the call returned only that rep's own two figures
  (`figures/A1_T2_case_r18_20261121-220158/{PK,ER}_*.png`). No other file under the deployment root (PMxAgent's
  repo copy, including its `CLAUDE.md`) was listed or read; no other rep's output and no reference data were reachable.
- **Decision (author, 22 Nov).** Kept as a valid run; no entry in `results/exclusions.csv`. Decided from the
  transcript and the setup, before this run's own T2 score was looked at. The A1 `T2_case` arm-level means in
  `results/summary.md` had been shown just before (interim snapshot), so the decision was not blind to the arm's
  aggregate. The audit pattern is unchanged; the run stays flagged in `results/isolation_audit.csv`.

### §24 T2 EC50 spread summarised as counts, not mean ± SD; T2/T3 cross-task tables (2026-11-23)
- **Found while drafting the T2 results.** SPEC.md pre-specifies T2 reproducibility as the "cross-run spread of EC50"
  without saying how spread is measured. `summarize.py` writes `t2_ec50` as mean ± SD per arm. The T2 prompt gives no
  PK parameter values or units, so each run chose its own: A3 used the antibody preset in our Skills (Davda 2014) in
  9 of 10 runs, A1 used PMxAgent's per-kg preset, and A0, A2 and A4 chose values themselves, with EC50 units ranging
  over mg·h/L, mg·day/L, µg·h/mL and ng·h/mL within an arm. A mean ± SD across those numbers has no meaning.
- **Decision (author, 23 Nov, after the T2 values were seen).** The paper reports EC50 spread per arm as the number of
  distinct EC50 values (3 significant digits) and the size of the largest group of runs with an identical value
  (`paper/tables.py` `t2_case` → `tab_t2_T2_case.tex`, macros `EcDistinct`/`EcModal`). No EC50 is averaged or
  compared across runs or arms. Labelled in the paper as chosen after seeing the data. `summary.*` keeps its
  `t2_ec50` column unchanged; the paper does not use it.
- **Consistency denominator shown.** Internal consistency could be recomputed in 7 of 10 A2 T2 runs (3 runs: "sim file
  not parseable"); the table reports the number of runs checked next to the mean. No change to scoring.
- **Cross-task tables.** `paper/tables.py` also writes `tab_accuracy_T3.tex` (accuracy and distinct value sets, all T3
  tasks), `tab_stats_T3.tex` (the pre-specified comparisons for all T3 tasks; T3d marked exploratory, as in SPEC.md)
  and `tab_cost_T2T3.tex`. Same data as the per-task tables; layout only.

### §25 T2 parser check by hand; `SUBJID` naming fix; EC50 compared with PMxAgent's published value (2026-11-23)
- **Why.** Issue #7 (written 16 Nov, before any T2 run) asks for the T2 parser to be checked on at least 2 real runs
  per arm, with any change logged, and for EC50 to be compared descriptively with the PMxAgent paper's value.
  Both were still open after §24.
- **Parser check.** `scoring/check_t2_parser.py` → `logs/t2_parser_check.txt`, `results/t2_parser_check.csv`.
  Sample fixed by rule, not by score: the first two valid T2 reps of each arm (lowest rep numbers) plus every valid
  run the scorer could not parse (the 3 A2 runs counted in §24; 2 of them are also A2's first two reps), 11 runs.
  For each one, the simulated-data file and its subject/time/concentration/dose columns were picked by reading the
  file, and per-dose mean Cmax and AUClast (lin-up/log-down) were recomputed with separate pandas/numpy code.
- **Finding and fix.** All 3 A2 failures named the subject column `SUBJID` (CDISC), which `read_sim` had no
  pattern for. `subjid` added to the subject-column patterns (`score_all.SIM_COLS`, test
  `test_cdisc_subjid_column_is_read`). A naming fix only: re-scoring all T2 runs changed no existing value; the
  only changed rows are those 3 runs, now read (60 subjects each, consistent 100%). A2 T2 is now checked in 10 of
  10 runs (was 7). After the fix the scorer agrees with the hand check on 11 of 11 runs (file, subjects,
  consistency %; results.json fields copied to `scores.csv` match in all 11). In `A4_T2_case_r12` the scorer keys
  subjects by `subject` within dose rather than `global_id` (same 60 subjects); its two concentration columns give
  the same consistency (50%).
- **Timing.** The fix was made after the T2 results had been seen, including the A2 consistency of 100% over 7 runs
  (§24); it is labelled that way in the paper.
- **EC50 comparison.** The published value compared against is PMxAgent's own case-study EC50 in its supplement
  (`demo/QC_Report_claude.md`): 2,131.1 h·µg/mL (Claude run) and 2,139.5 h·µg/mL (Cursor run), quoted as printed.
  T2 still has no reference (GLOSSARY); this is a descriptive comparison only. Issue #7 gives "~2146 h·µg/mL" for
  "the paper's" value; 2146 does not appear in the supplement, and the main article PDF is not in this repository,
  so whether its text states 2146 was not checked here. The paper cites the supplement values. `score_case_run`
  adds `ec50_h_ug_ml`: the run's EC50 with its reported unit converted to h·µg/mL. Only AUC units (one mass, one
  volume, one time, time not divided) are converted; rates such as ng/mL/h and strings such as
  "dose_unit/L (mg/L)" (1 A4 run) are not. The value itself is never re-derived.
- **Per run, as §24 requires.** §24 says no EC50 is averaged or compared across runs or arms. That still holds: each
  run's converted EC50 is compared on its own with the two published values, and `paper/tables.py` counts per arm
  the runs within 1% of either (the benchmark's agreement rule, as for the T1 metric and T2 consistency). No range,
  mean or other cross-run statistic of EC50 is reported, and no runs are selected by consistency or any other score.
  (A first version of this change reported per-arm converted ranges and a range over fully consistent A1 runs; the
  PR review flagged both as contradicting §24, and both were removed before merge.)
- **Timing.** The comparison was planned in #7, before the T2 runs. Converting the unit and applying the 1% rule
  to it were chosen after the T2 data were seen, and are labelled that way in the paper.

### §26 Terminal-point match reported with runs that did not report points left out; λz errors split by match (2026-11-23)
- **Why.** Issue #10 (S8) asks for the terminal-point match rate per arm, to back the Discussion sentence that the
  remaining T1 error comes from λz terminal-point selection. `docs/PLAN.md` lists terminal-point match as an accuracy
  measure but does not define how a run without a point count is handled.
- **Definition.** `scores.csv` `npts_match_pct` (unchanged, `score_nca.score`) counts every subject as a mismatch
  when the run's file has no terminal-point count at all, so 0.0 there means "not reported", not "all different"
  (checked: each 0.0 T1 run has no `NPTS` row). The paper instead reports the match pooled over subjects of the runs
  that did report a count (`stats.terminal_points`; run count shown in the accuracy table when not all runs did).
  Within a reporting run, a subject without a count counts as not matching. Subjects: PKanalix adjusted R² ≥ 0.80, as
  for the λz-dependent parameters. Not part of `overall`; no accuracy number changes.
- **Error split (post hoc, descriptive).** For each arm and NCA task, the λz-dependent values (AUCINF_obs, HL, CL,
  Vz) outside 1% are counted separately for subjects whose points matched, subjects with a different count and
  subjects without a count (`score_nca.terminal_point_breakdown` → `results/stats_arms.csv` `lz_errors`,
  `lz_errors_npts_differ`, `lz_errors_npts_none`, `lz_errors_npts_match`; "n/a" where the task's reference is not
  built). Chosen
  after all T1–T3 results had been seen, and after an exploratory run of the same count; labelled descriptive and
  post hoc in the paper. No run is selected or excluded by it.
- **Numbers.** Generated only (`paper/tables.py` → `\num…NptsMatch`, `…LzErr`, `…LzErrDiffer`, `…LzErrMatch`). The
  Discussion's hand-typed "98.6%" is replaced by `\numToneAthreeAcc`.
- **Discussion.** The λz sentence now states the split with the script (A3, A4) only. A first version called
  98.64% "the ceiling" of the metric; the PR review pointed out that A2 scored higher (98.70 in some runs) with the
  same terminal-point matches, so that claim was removed before merge. A1b's errors are mostly in subjects whose
  points matched, because two of its runs had no AUCINF_obs, CL or Vz rows; the paper says so.
- **Second review (same PR).** The first version put subjects without a count in the "differed" group, so the paper
  called all of A3's T1 errors "a different number of points". In every A3/A4 T1 run, 2 subjects (miltefosine_9,
  tislelizumab_2) have no count and no λz values (80 of A3's 1,420 errors). They are now their own group, and the
  paper says the script returned no terminal phase for them. The Discussion claim is now limited to T1: with the
  script, A4 also had errors in subjects whose points matched on T3c and T3a, and the paper says so.

### §27 Infrastructure footprint: setup steps instead of setup time; line categories fixed (2026-11-23)
- **Plan:** `docs/PLAN.md` lists "infrastructure LOC / services / setup time" (claim C4, issue #11).
- **Change:** setup is reported as a **count of steps** from a machine with Claude Code installed, not as time: no
  setup was timed, and time depends on network and machine. Each step is a named row in `results/infra.csv`
  (`harness/count_infra.py` `SETUP`; PMxAgent's from its README "Quick Start" and "Connect an AI Agent"). Services
  = what must be running before the agent starts (the Docker engine plus each docker-compose service).
- **Steps counted:** PMxAgent 4 (Docker, clone, compose up, OAuth approval); connecting Claude Code is not a step,
  since the client started in PMxAgent's repository reads its `.mcp.json` (README). Skills 3 (R and packages, clone,
  copy the skill folders into `.claude/skills/`). Both choices differ from the first count agreed in the session
  (PMxAgent 5 with a "connect the client" step; Skills 2 without the clone) and were changed after the spec review of
  the PR; each makes the gap smaller, not larger.
- **Lines:** non-blank, non-comment lines per file, put in one category by path: tool code, serving/infrastructure
  (API router, MCP server, container/compose files, dependency lists, CI), tests, agent instructions (`CLAUDE.md`,
  `SKILL.md`). Documentation, licences and `skills/FROZEN.sha256` are listed but not counted. PMxAgent's Plumber
  `#*` annotations count as comments, and its endpoint modules as tool code. The old `infra.csv` (one row per
  directory × file type) is replaced by one row per counted item; `.cpp` model files are now counted.
- **Checks:** the count stops unless every Skills file matches `skills/FROZEN.sha256` (and none is unlisted) and the
  PMxAgent checkout is clean at the recorded tag; it also stops on docker-compose port syntax it cannot read.
- **Order:** categories and steps were set (and unit-tested) before the new counts were run; the old per-directory `infra.csv` had been seen. No accuracy result is affected.

### §28 Evidence bundle v2: isolation audit, per-task Claude Code, v1 files restored (2026-11-24)
- **Isolation audit** (`scoring/audit_isolation.py`, every run on this machine: 546 transcripts, every ledger rep
  included): 1 valid run flagged, `A1_T2_case_r18_20261121-220158`, already investigated and kept (§23). Flagged and
  not scored: 10 runs excluded under §20, and `A1_T3a_messy_r12_20261122-002104`, a usage-limit stop
  (`failed_ratelimit_midrun`) with the same pattern as §23 (`ls` of the run area and a `find` from the PMxAgent
  deployment root, while reading its own `data/<runid>/` folder). No other pattern had a hit. No change to the audit or
  to `results/exclusions.csv`. The audit has 11 transcripts with no ledger row: 9 harness self-test reps
  (`results/raw/A0/_test_artifacts/`, 17 Nov), 1 A1 preflight (`A1_T1_nca_r00_20260928-122217`) and
  `A1_T3a_messy_r08_20261121-120430`, a rep cut off before the harness wrote its ledger row (the transcript ends after
  a tool result with no result event; no output; rep 8 was re-run as `A1_T3a_messy_r08_20261121-222544`). None is
  flagged, none is scored; all are in the archive.
- **Claude Code per task.** `results/evidence/provenance.json` now reports, per task, the pin and the versions of the
  scored (valid) runs: T1 2.1.283, T2 and T3 2.1.310, each a single version equal to its pin (§15, issue #3). The
  earlier field (versions over all ledger rows, including preflights and 429 stops) is kept under a new name.
- **v1 files restored.** 14 files in the v1 archive (doi:10.5281/zenodo.23019418) were no longer on this machine:
  `results/runs.csv.bak-20260928` and the T1-era `logs/*.log` (matrix, lanes, installs). The v1 archive was downloaded,
  its SHA-256 matched the committed v1 `provenance.json`, and only those 14 files were extracted, each matching the v1
  manifest, without overwriting anything. With them, v2's manifest holds every v1 file; the only v1 hashes that change
  are files rewritten since T1 (`results/runs.csv`, `scores.csv`, `summary.{csv,md}`, `isolation_audit.csv`,
  `logs/deviations.md`, `env/versions.txt`), none in `results/raw/`.
- **Credentials.** Before deposit, `results/raw/` was searched for API-key, OAuth and bearer-token patterns and for the
  exact Zenodo and subscription-pool tokens: no hit.

### §29 Scorer revised after the pre-submission peer review: drug-only files matched by row order, parameter names matched by rule (2026-11-24)
- **When and why.** Post hoc: decided on 2026-11-24, with every score known, after an adversarial pre-submission
  review (findings M1/S1, M2/S2, S3, S10; the review itself is kept outside the repository). The T1 analysis was never
  registered and its comparisons were fixed after 43 of 50 T1 runs (§17, SPEC), so the author chose to replace the
  primary rule rather than add one more sensitivity analysis. The previous statistics are frozen in
  `results/scorer_v1/` (exact copies from commit `92d614c`) and the paper reports them beside the new ones.
- **1. Drug-only files (new primary rule; supersedes the 0-score rule of §17).** The T1 prompt asks for
  `DRUG, PPTESTCD, PPSTRESN` only, and some deliverables wrote the drug name without the subject. The old rule scored
  such a run 0 when no other file had subject IDs; A3/A4 runs with the same defect (5 of 10 A3 and 1 of 10 A4 T1
  deliverables) were spared because the bundled script also writes a file with IDs. New rule, the same in every arm
  and task: within a drug and parameter the k-th row is the drug's k-th subject in the reference file's order (checked
  equal to the input order in all five NCA tasks, including T3a's workbook); a group is matched only when its row
  count equals the drug's subject count, otherwise it is missing. At equal coverage a file with subject IDs is scored
  rather than a matched one. A long-format file whose subject column is named `ID`, `SUBJID` or `SUBJECT` (not only
  `USUBJID`) is read as subject-level, as wide files already were (no current run is affected). Drug names are
  compared as written (case-sensitive). Runs scored by row order carry the note `subjects matched by row order`
  (A1 T1 `r07`, `r11`; A1b T1 `r04`, `r10`, `r11`).
- **Character order.** A1b `r04` and `r10` listed each drug's subjects in character order of the number (1, 10, 2, …).
  Under the rule they are matched wrongly and score 16.54; matched in character order they would score 98.29. No
  accuracy-blind way exists to tell which order a file without IDs used, and choosing the order by score is not
  allowed, so the rule stays. `scores.csv` also carries `overall_charorder` for every row-order run, and a post hoc
  **upper bound** keeps the higher of the two orders per run (`results/stats_charorder*.csv`, `results/stats.md`).
  Here it replaces exactly A1b `r04` and `r10`; A1 `r07`, `r11` and A1b `r11` score higher in input order.
- **2. Parameter names by rule.** Names are compared after lower-casing and removing `. _ / -` and spaces, against
  CDISC PPTESTCD codes, PKNCA codes (observed values only: `aucinf.obs`, `cl.obs`, `vz.obs`, `half.life`,
  `adj.r.squared`, `lambda.z.n.points`; never `.pred`, `.dn`, `r.squared`) and the names logged in §5. The old exact
  lookup missed PKNCA's own codes: A1b `r08`, `r09` (56.39 → 98.29) and A1 T3b `r08` (80.35 → 96.34). §26's statement
  that two A1b runs had no AUC∞,obs, CL or Vz rows, and that no 0.0 run had an NPTS row, was wrong: the rows were there
  under PKNCA names. Terminal points are now also read for A1 `r08` and A1b `r02`, `r03`, `r10`. Point counts written
  under ad hoc names (A0 `r11` `n_points`, A0 `r16` `n_term`, A1b `r06` `n_terminal_pts`, A2 `r12` `n_lambda`) are still
  not read: they are not in any of the sources above. Calibration against the published PMxAgent paper is unchanged
  (max |diff| 0.00 at one decimal).
- **3. Distinct parameter-value sets** are hashed on the seven scored parameters, empty cells left out, as Methods 2.5
  and SPEC already said; the code had also hashed R²/terminal-point columns and empty cells.
- **4. Run scores** are stored at 6 decimals and rounded only for display (T3d A4 mean 73.34 → 73.33).
- **File choice.** Candidate files are now read in sorted path order. In 11 A3/A4 runs this picks a different file
  among files with subject IDs and equal coverage; no score changes.
- **Effect** (previous → now; `results/scorer_v1/` → `results/stats*.csv`):

  | Result | Previous | Now |
  |---|---|---|
  | T1 A1 mean | 78.58 | 98.24 |
  | T1 A2 − A1 | +20.08 (+0.40 to +49.52), not equivalent | +0.41 (+0.35 to +0.50), equivalent |
  | T1 A3 − A1 | +20.06 (+0.38 to +49.52), not equivalent | +0.41 (+0.35 to +0.48), equivalent |
  | T1 A1b mean | 59.27 | 79.95 (upper bound 96.30) |
  | T1 A1b − A1 | −19.31 (−53.32 to +15.82) | −18.28 (−41.62 to −1.16) |
  | T1 A2 − A1b | +39.38 (+14.43 to +65.79) | +18.70 (+1.55 to +42.06) |
  | T3b A1 mean | 92.88 | 96.08 |
  | T3b A3 − A1 | +4.55 (+1.21 to +10.83) | +1.35 (+1.09 to +1.63) |
  | T3b A2 − A1 | +4.44 (+1.07 to +10.74) | +1.24 (+0.94 to +1.55) |
  | T1 distinct value sets A0 / A1 / A2 | 7 / 6 / 9 | 4 / 3 / 3 |

  Other arms' means move by at most 0.01, from storing run scores unrounded (change 4; e.g. T3e A1 98.24 → 98.25,
  A2 98.68 → 98.69). Distinct value sets fall wherever agent-written code had differed only in unscored columns or
  empty cells, in T3a–T3e too (`results/stats_arms.csv` against `results/scorer_v1/stats_arms.csv`). The post hoc
  analysis without unscorable runs (§17) is now empty.
- **Tests first.** `scoring/tests/test_scoring.py` (`CanonicalNames`, `RowOrderMatching`, `CharacterOrderSensitivity`,
  `StoredPrecision`), `test_stats.py` (`ValueSetHash`, `CharacterOrderSensitivity`) and `test_tables.py`
  (`ScorerV1Snapshot`, `RowOrderRuns`) were written and seen failing before the code changed (in the working tree;
  the PR is squashed, so git does not show the order). After code review: the name table holds one entry per
  normalised name (tested), the character-order score is written by `score_all.py` so `stats.py` only reads
  `scores.csv`, and the post hoc analyses share one helper. Results unchanged by the review fixes. The manuscript
  text is updated separately.

### §30 Descriptive numbers added for the manuscript revision (2026-11-24)
- **When and why.** Post hoc, with all scores known, to answer the pre-submission review without typing numbers into
  the paper. None changes a score, a comparison or an exclusion; all are descriptive and are labelled as such where
  reported.
- **Drug-only files** (`scores.csv` `drug_only_file`): whether a run left any results file that names the drug without
  the subject, scored or not. It shows that the defect that §17 punished in A1 also occurred in A3 and A4 runs, whose
  scripts also wrote a file with subject IDs (review M1).
- **BLQ split** (`results/stats_blq.csv`, T1): the subjects with a BLQ record after Tmax in the T1 input, and, per arm,
  how many AUClast values outside 1% fall in them. The Skills state the same BLQ rule as the PKanalix reference, which
  the T1 prompt omits (review C4/M3); this measures how much of A0's loss that rule explains.
- **A1 and A1b by tool use** (`\num…AccPmxUsed` / `AccPmxNotUsed`): mean accuracy of runs with and without a PMxAgent
  tool call (review C7).
- **Run dates** per task, from the run IDs; **number of comparisons** (`stats.csv` + `stats_secondary.csv`); and the
  **T2 seeds and sampling-time counts** per arm (`paper/tables/tab_t2_inputs.tex`), a pre-specified T2 outcome
  (spread of seed and number of sampling times, commit `08ea7b3`) that the paper had not reported (review M9).
- **Tests first:** `DrugOnlyFlag`, `BlqSplit`, `ManuscriptMacros` (scoring/tests).
- **Late entry: T2 prompt.** `tasks/build_tasks.py` removed the two opening sentences of PMxAgent's
  `CaseStudyPrompt.md`, which name PMxAgent, for every arm (commit `cfc1949`, before any run). It was not logged at the
  time and the paper called the prompt verbatim; the paper now says so. No run or score is affected.
- **Correction to §29 (2026-12-12, found in code review of the manuscript PR).** §29 says the drug-only defect was in
  "1 of 10 A4" T1 deliverables; the `drug_only_file` flag gives 2 (`r02`, `r08`). In `A4_T1_nca_r08` the drug-only
  file is `output/nca_results_individual.csv` and the scored file with subject IDs is in `output/nca_results/`. The
  A3 count (5) stands. A1 wrote a drug-only file in 3 runs: 2 were matched by row order, and in 1 (`r04`) a file with
  subject IDs was scored, as in A3/A4. The paper takes these counts from the flag. No score changes.

### §31 Evidence bundle v3: re-scored results on Zenodo as a draft (2026-12-12)
- **What.** A new version of the Zenodo record (concept doi:10.5281/zenodo.23019417) holding the same runs as v2,
  re-scored with the §29 scorer and with the §30 outputs: draft deposition 25101584, reserved
  doi:10.5281/zenodo.25101584, **not published** (publishing is permanent and waits for the author).
- **Archive.** `results/raw/` is byte-identical to v2 (no manifest change). Changed: `logs/deviations.md`,
  `results/scores.csv`, `results/stats*.csv`, `results/stats.md`, `results/summary.*`; added: `results/stats_blq.csv`,
  `results/stats_charorder*.csv` and `results/scorer_v1/` (now in the bundle, `harness/make_evidence.py`
  `bundle_files()`), whose three statistics files are byte-identical to v2's `results/stats*.csv`. Built at commit
  `e98458a`, so its copy of this log ends at §30. Archive SHA-256 in `results/evidence/provenance.json`; the three
  uploaded files' MD5 checksums on Zenodo match the local files.
- **Metadata** (`harness/zenodo_upload.py` `THIS_VERSION`): version 3, description says what changed; creators and
  licence inherited from v2.
- **Credentials.** The 4,269 bundle files were searched for the exact Zenodo and subscription-pool tokens and for
  API-key and bearer-token patterns: no hit.
- **Still to do after publishing:** point `README.md`, `paper/main.tex` (Data availability) and the `zenodo_evidence`
  entry in `paper/references.bib` at version 3.
- **Published (2026-12-12)** at the author's request (`harness/zenodo_upload.py --publish 25101584`):
  doi:10.5281/zenodo.25101584 resolves. `README.md`, `paper/main.tex` (Data availability), the `zenodo_evidence` entry
  in `paper/references.bib`, `CLAUDE.md` and `docs/PLAN.md` now cite version 3; version 2 stays citable as the
  first-scorer archive.

### §32 Follow-up arms after a methodology audit of evidence v3: `A1t`, `A1bt`, `A3n`, `A3r` (2026-12-19, before any follow-up rep)
- **What.** A methodology audit of evidence v3 (doi:10.5281/zenodo.25101584) and this repository was made on
  2026-12-19. It found no reason to repeat the benchmark: the 235 valid runs, the ledger, the exclusions and the
  statistics reproduce. It found that the existing arms do not measure PMxAgent's `/NCA` tool, and it found errors in
  this log and in the manuscript text (below). The author decided to add follow-up arms (about 55 reps) and one
  agent-free check. Full specification: `paper/SPEC.md` "Follow-up arms".
- **Post hoc.** These arms were specified after every result of A0–A4, A1 and A1b was known, scores included. They
  and all their comparisons are reported as post hoc. They are fixed by the merge of the `paper/SPEC.md` section into
  `main`, before any follow-up rep starts.
- **Nothing existing changes.** No valid run is replaced, re-run, excluded or re-labelled. Primary `A1` stays
  "bare PMxAgent MCP offered", reported as observed. The follow-up arms are reported beside the existing ones in a
  section of their own, whatever their results. Evidence is published as version 4 of the same Zenodo record; versions
  1–3 stay as they are.
- **Decision of 2026-11-20 reversed.** `paper/SPEC.md` then said "No A1 variant whose prompt tells the agent to use
  PMxAgent's tools". `A1t` is such a variant. Reason: A1 called a PMxAgent tool in 0 of 10 T1 runs and 1 of 30 runs
  over the five NCA tasks (`pmxagent_tool_calls` in `results/scores.csv`), so `A3 − A1` compares a bundled PKNCA script
  with a PKNCA script the agent wrote, and the paper's question has no direct evidence. The 2026-11-20 rule still
  holds for `A1` itself.
- **The arms** (details and comparisons in `paper/SPEC.md`):
  - `A1t`: `A1` plus one sentence telling the agent to use the PMxAgent tools for the NCA, and a 60-minute MCP server
    timeout. T1 ×10; T3a, T3b, T3c, T3e ×5 each.
  - `A1bt`: `A1b` plus the same MCP timeout. T1 ×10. Prompt and shipped `CLAUDE.md` unchanged.
  - `A3n`: `A3` with the BLQ convention removed from the Skill text and from the script default (derived tree; the
    frozen Skills are not edited). T1 ×10.
  - `A3r`: the frozen `A3` again, T1 ×5, as a drift check. Never pooled with `A3`.
  - Agent-free check: one direct `/NCA` call per single-CSV NCA input (T1, T3b, T3c, T3e), run before the arms.
- **Why an MCP timeout.** In `A1b`, all 6 PMxAgent calls failed: 5 with Claude Code's
  `sent no response or progress for 300s; aborting` (`r01`, `r03`, `r05`, `r09`, `r11`) and 1 with HTTP 500 (`r11`,
  `min.hl.r.squared must be between 0 and 1, exclusive`). No `A1b` run received tool output. The 300 s limit is a
  client default and was not set or recorded by the harness. Whether `/NCA` finishes on the 182-drug file with a longer
  limit, under Rosetta, is not known; the agent-free check measures it.
- **Corrections to earlier entries (found by the audit; the entries above are left as written).**
  1. **§20** says the 41 A1 reps were excluded before any A1 T2/T3 accuracy was looked at. One of them,
     `A1_T3d_oral_r01_20261120-224630` (overall 100), is in `results/scores.csv` at commit `3814c6d`
     (2026-11-20 23:15 IST), 13 hours before the exclusion commit `b29f1c3` (2026-11-21 12:24 IST). The exclusion
     was decided from run timing, but not blind to that one score. The excluded A1 T2 and T3d reps are to be scored
     and reported beside their replacements.
  2. **§21 and the manuscript** say A1b runs that called tools mixed tool output with script output. No tool output
     existed (previous bullet). The split of A1b accuracy by "called a tool" compares two sets of agent-written
     scripts.
  3. **§21** says A2 wrote Python on T1; the manuscript says A2 ran self-written PKNCA code. The log is right:
     `PKNCA` and `Rscript` appear in 0 of 17 A2 T1 transcripts.
  4. **§29** says there is no accuracy-blind way to tell which subject order a drug-only file used. The audit
     reported one: agreement of the file's Cmax and Tmax with values computed from the task input. This is to be
     confirmed when the rule is implemented (`paper/SPEC.md`, scorer amendment); if confirmed it becomes the rule for
     every arm, and old runs are re-scored with both sets of numbers reported.
  5. **§17/§21** give the reason A1 did not call PMxAgent as the tool schema lacking multi-drug support. The
     transcripts record no reasoning; in most A1 T1 reps the agent's first message says it will use the PMxAgent
     tool. The reason stays a hypothesis.
- **Disclosures.** (1) The follow-up reps run about 12 weeks after the September T1 runs and about 4 weeks after the
  November runs, on the same pinned Claude Code versions, model ID and image digests; `A3r` checks for drift on T1
  only. (2) The directive sentence and the timeout value were written by the study author with the earlier results in
  view. (3) PMxAgent 1.1.0 was released on 2026-10-27; all arms stay on 1.0.0, the version pinned for every earlier
  arm. (4) `A3n` uses an option the frozen script already had; no Skill file under `skills/` changes, so
  `skills/FROZEN.sha256` and `logs/skill_changes.md` are untouched.
- **Not yet done.** No harness, scorer or manuscript change is in this entry; those are slices S15–S21 in
  `paper/SPEC.md`. No follow-up rep has run.

### §33 Follow-up arms: scorer rule implemented and confirmed, agent-free check script, first probe refused (2026-12-20, before any follow-up rep)
- **Subject order of drug-only files (the scorer amendment of §32, now implemented;** `scoring/score_all.py`
  `score_nca_dir`, `scoring/score_nca.py` `input_cmax_tmax`**).** A file scored by row order is scored in character
  order of subject number only if that order reproduces more of the task input's Cmax and Tmax values (highest
  observed concentration and its first time, within 0.1%) than input order does; a tie keeps input order. The
  reference is not read for the choice. Without a single input CSV (T3a: a workbook) the order is input order, as
  under §29. `scores.csv` gains `subject_order`, and `overall_inputorder` keeps the §29 score.
- **Confirmation (§32, correction 4).** Applied to the five valid runs scored by row order, using the archived output
  files of evidence v3 and the T1 input only (no reference on this machine): `A1_T1_nca_r07`, `A1_T1_nca_r11` and
  `A1b_T1_nca_r11` reproduce 3640 of 3640 input values in input order and 998 in character order;
  `A1b_T1_nca_r04` and `A1b_T1_nca_r10` reproduce 998 in input order and 3640 in character order. So an
  accuracy-blind test exists, and §29's statement that none does was wrong. `results/scores.csv` and the statistics
  are **not** regenerated in this entry (the reference is not on this machine); that is slice S20, with the §29
  numbers reported beside the new ones.
- **Answered PMxAgent calls.** `scores.csv` gains `pmxagent_calls_ok` and `pmxagent_nca_calls_ok` for PMxAgent arms
  (MCP calls whose result came back without an error). `scoring/score_all.py` now takes the list of PMxAgent arms
  from the harness.
- **Agent-free `/NCA` check:** `harness/nca_direct.py` (one `POST /NCA data_file=<input>` per single-CSV NCA task,
  as PMxAgent's shipped `CLAUDE.md` gives it, limit 90 min, under the PMxAgent rep lock; records in
  `results/nca_direct/`). Not yet run: the PMxAgent stack is down.
- **First probe refused.** The first follow-up preflight (`A3r_T1_nca_r00_20261220-001811`, rep 0, never counted)
  ended in 4.6 s with HTTP 401, "OAuth access token has been revoked", on account `acct1`. No rep ran. The harness
  reported this as a failed preflight gate; a probe refused for its account (401/403) now stops with the "try again
  later" code, like a usage limit.
- **Known consequence for the re-score (S20/S21), from the review of this change.** Once `scores.csv` is regenerated,
  no run has `overall_charorder` above `overall`, so the §29 "character-order upper bound" analysis
  (`results/stats_charorder*.csv`, the `Favourable` numbers in `paper/main.tex`) is empty and the manuscript will not
  build until that paragraph is rewritten to report `overall_inputorder` (the §29 numbers) beside the new ones.
  `scoring/stats.py` reloads each run's table in the order it was scored in (`subject_order`).

### §34 Follow-up arms: Skills lane run, agent-free `/NCA` check run (2026-12-20, before any `A1t` or `A1bt` rep)
- **Order of work departed from `paper/SPEC.md`.** The spec's order is scorer calibration → agent-free check →
  follow-up reps. The Skills lane (`A3r`, `A3n`; no Docker, no PMxAgent) ran first, 00:24–00:41, before the check
  (00:43–00:54). Calibration (`score_nca.py --calibrate`) has not run: the PKanalix reference is not on this machine.
  No follow-up run was scored before either lane, and no PMxAgent rep ran before the check.
- **Skills lane.** `A3r` T1 ×5 and `A3n` T1 ×10 all ended `ok` on account `acct2` (57–80 s each); the two preflight
  probes (rep 0) passed. `acct1` stayed marked unusable after the 401 of §33. Nothing is scored yet.
- **Agent-free `/NCA` check** (`harness/nca_direct.py`, one `POST /NCA data_file=<input>` per task, PMxAgent 1.0.0
  at the pinned digests, colima VM with 2 CPUs and 2 GiB; records in `results/nca_direct/`):

  | Task | Subjects in input | Answer | Seconds | Subjects in answer |
  |---|---|---|---|---|
  | T1_nca | 1820 | HTTP 200 | 402 | 1820 |
  | T3b_blq | 650 | HTTP 200 | 145 | 650 |
  | T3c_units | 300 | HTTP 200 | 65 | 300 |
  | T3e_large | 9100 | HTTP 500, "NCA calculation failed: Number of subjects (9100) exceeds maximum (5000)" | 56 | 0 |

  The tool wrote no file to its shared folders in any call. The values in the answers are **not** compared with the
  reference in this entry.
- **What this shows.** (1) One `/NCA` call on the whole T1 file takes longer (402 s here) than the 300 s limit the
  client applied in the `A1b` reps, which fits their five timed-out calls (§32); the timing is from this machine on
  this date, not from the September runs. (2) PMxAgent 1.0.0 refuses files of more than 5000 subjects, so no single
  `/NCA` call can answer T3e. `A1t` on T3e still runs as specified (5 reps): what the agent does after the refusal is
  the result, reported under wording rule C6. No arm, prompt, task or timeout is changed because of the check.
- **Account pool, by hand.** The author replaced the token of `acct1` at 01:04, and its one-day "unusable" mark
  (§33) was then removed from the pool's limits file by hand, so later reps may run on either account. Starting
  the PMxAgent lane (01:02) repeated the `A3r` and `A3n` preflight probes (rep 0, never counted).
- **Not yet done.** No `A1t` or `A1bt` rep had run when the check ended. `results/runs.csv` and `results/nca_direct/` are not yet
  committed; they go in with the evidence commit (S20).

### §35 Follow-up arms: T1 reps of `A1t` and `A1bt` run; two tools new on the T3 pin hidden (2026-12-20, before any follow-up T3 rep)
- **T1 reps.** `A1t` T1 ×10 (01:02–02:31) and `A1bt` T1 ×10 (to 04:18) all ended `ok`; rep 1 of `A1t` ran on `acct2`,
  the rest on `acct1`. Nothing is scored yet.
- **Preflight gate stopped the T3 reps.** The `A1t` probe on the T3 pin (`A1t_T3a_messy_r00_20261220-041855`, Claude
  Code 2.1.310, rep 0, never counted) was shown two built-in tools that are not in the tool list of the November reps
  on that pin: `PublishPlugin` and `ShareOnboardingGuide`. The binary is the pinned one; the tool list it shows
  changed without a version change. The lane stopped with exit 1 at 04:19 and no T3 rep ran. The T1 pin (2.1.283)
  does not show them.
- **Change (author's choice, 2026-12-20, made without any follow-up score in view):** the two tools are hidden
  (`HIDDEN_TOOLS` in `harness/run_arm.py`, passed with `--disallowedTools` for every arm), not allowed, so that the
  agent is shown the tool set of the November T3 reps it is compared with. Confirmed by a second probe
  (`A1t_T3a_messy_r00_20261220-084601`): its built-in tool list equals the November list, and the gate passed.
- **Limits.** The command line of every later rep on any arm carries the two extra `--disallowedTools` names; on the
  T1 pin they name tools that do not exist there. Whether anything else in Claude Code's server-side behaviour
  changed since November is not known; `A3r` checks drift on T1 only (§32, disclosure 1).

### §36 Follow-up arms: two `A1t` T3a reps ended by the run machine are excluded (2026-12-20, before any follow-up score)
- **What happened.** The lid of the run machine was closed for parts of the day, so it slept repeatedly (`caffeinate`
  does not prevent lid-close sleep), and for a time it was on a network whose certificate Claude Code did not trust.
  Four `A1t` T3a reps ended in error: r05 and r06 did no work and were classed as infrastructure failures by the
  ledger rule and re-run (§22). r03 and r04 had done work first, and Claude Code gave no HTTP status, so the same
  rule (§22) classed them as failures of the arm and counted them toward the five valid reps.
- **Their own final messages name the cause.** `A1t_T3a_messy_r03_20261220-095108`: "API Error: Your computer went to
  sleep mid-response." `A1t_T3a_messy_r04_20261220-102942` (3.5 h of wall time, 79 s of API time): "API Error: Unable
  to connect to API: Self-signed certificate detected".
- **Decision (author, 2026-12-20).** Both are excluded through `results/exclusions.csv` as ended by the run machine.
  §22 gives this route for a harness bug that only shows after real work; here it is used for a machine fault of the
  same kind, which §22 did not foresee. The decision rests on the final message of each
  transcript only; no output file of either rep was opened and no follow-up run had been scored. `--until` re-runs
  T3a for `A1t` up to five valid reps.
- **Wall time.** `A1t_T3a_messy_r07_20261220-212704` completed normally, but the machine slept from 22:20 to 22:30
  inside it, so its wall time (3973 s; API time 2726 s) includes that sleep. Wall times of follow-up reps on
  20 December are reported with this caveat; API time is not affected.
- **Not changed.** The ledger rule itself is left as it is: a rep ended by sleep after real work still needs an entry
  here. The lane was idle from 17:20 to 21:26.

### §37 Follow-up arms: one `A1t` T3e rep ended by the run machine is excluded (2026-12-21, before any follow-up score)
- **What happened.** The lid of the run machine was closed at 03:32 on 21 December (power log: "Clamshell Sleep") and
  the charger was then removed, so the machine slept, with short maintenance wakes, until the lid was opened at 11:04.
  Three `A1t` T3e reps ended in error. r03 and r04 did no work and were classed as infrastructure failures by the
  ledger rule and are re-run (§22). `A1t_T3e_large_r02_20261221-030311` had done work first (22 turns, 231 s of API
  time, 16547 s of wall time), and Claude Code gave no HTTP status, so the same rule classed it as a failure of the
  arm and counted it toward the five valid reps.
- **Its own final message names the cause.** "API Error: Can't reach the API server — check your internet or DNS
  (ENOTFOUND)".
- **Decision (author, 2026-12-21).** The rep is excluded through `results/exclusions.csv` as ended by the run
  machine, on the same ground as the two T3a reps of §36. The decision rests on the final message of its transcript
  and the power log only; no output file of the rep was opened and no follow-up run had been scored. `--until`
  re-runs T3e for `A1t` up to five valid reps.
- **Not excluded.** `A1t_T3b_blq_r05_20261221-000651` also ended in error (00:06 to 01:14, 84 turns): "Prompt is too
  long · automatic compaction failed". The machine did not sleep between 22:30 and 03:32, so this is a failure of the
  arm and stays a valid rep.
- **Lane.** The lane ended at 10:28 with exit 75 and was idle until the machine was opened; `resume_lanes.sh` restarts it.

### §38 Follow-up arms scored; subject IDs that repeat the drug after a prefix are read as the subject (2026-12-23, post hoc, after the follow-up scores were seen)
- **When.** All 55 follow-up reps were first scored on 2026-12-23 with the scorer fixed in §33, unchanged as §32 asks.
  The reference was rebuilt from the paper's supplement (PubMed Central open-data copy, SHA-256
  `fc15eba6c363704ed80f5518adf36819099e83e12d96c866d0fdf0c747ed4c0e`); the task inputs came out unchanged (T3a's
  workbook differs only in its creation time) and calibration gave the committed `logs/calibration.txt` exactly.
- **What was found.** 12 reps scored 0. In 7 of them, all T1 (`A1t` r01, r04, r05, r06, r10; `A1bt` r03, r10), the
  results file was complete but its subject column repeated the drug after a prefix: `Zhong_2026_abatacept_1` (the ID
  PMxAgent's `/NCA` itself returns for this input) or `abatacept_abatacept_1`, where the scorer looked for
  `abatacept_1`. The other 5 (T3a r09, T3b r03, r04, r05, T3e r01) left no results file and stay 0.
- **Decision (author, 2026-12-23, with every score known).** The T1 prompt does not say how to write subject IDs, so
  these zeros measured a label and not the analysis. This departs from §32 ("the current scorer, unchanged") and is
  reported as post hoc. New rule, the same in every arm and task (`scoring/score_nca.py` `prefixed_subject`): an ID
  that ends in `<drug>_<n>`, on a row whose DRUG is that same drug, is that subject. Only the ID text is used, never a
  value or a score. A subject that also has rows under its plain ID keeps those, and two different IDs for one subject
  are ambiguous and stay missing.
- **Both numbers are kept.** Runs whose score rests on this rule carry the note `subject IDs matched after a prefix`, and
  `overall_exactid` holds the score without it. (A run also matched by row order keeps the row-order note; no such run
  exists.)

  | T1 arm | Mean without the rule | Mean with the rule |
  |---|---|---|
  | `A1t` | 49.16 (5 of 10 at 0) | 98.34 |
  | `A1bt` | 78.36 (2 of 10 at 0) | 98.03 |

  Each of the 7 runs goes from 0 to 98.35. None of the 235 original runs changes under the rule (checked on the
  evidence v3 files). Calibration is unchanged.
- **T3 zeros are not a scoring matter.** In r09 (T3a), r03 and r04 (T3b) and r01 (T3e) the agent handed the work to
  background sub-agents and ended its turn, which ended the session and stopped them; r05 (T3b) ran out of context. No
  original `A1` T3 run used a sub-agent, and the `A3r` drift check covers T1 only, so a change in Claude Code's behaviour
  since November cannot be ruled out for T3.
- **Drift check (§32) passed on T1.** All 5 `A3r` runs give the value set of the 10 `A3` runs.
- **`A3n` did not remove the BLQ convention from every run.** In 6 of 10 runs the agent itself passed
  `--blq-rule zero-before-tmax-missing-after`, which the derived options table still lists, and got `A3`'s values.
- **Not in this entry.** The two original runs that §33 changes (`A1b` r04, r10) keep their §29 scores in
  `results/scores.csv` until the statistics and the manuscript are regenerated together (S20/S21).
- **Scope.** The reason above (the prompt does not say how to write IDs) holds for T1; the T3a, T3b, T3c and T3e prompts
  do give the ID format. The rule is applied there too, for one rule in every task; no T3 run is affected.
- **Correction after code review (same day).** As first merged, a row of `PK_1cmt_des` with an ID ending in `PK_1cmt_4`
  would have been read as `PK_1cmt_4` (drug names that extend another), and ambiguity was judged per parameter instead
  of per subject. Both are fixed as described above. No run had such rows: re-scoring all runs changed no score.
- **Tests first.** `scoring/tests/test_scoring.py` `PrefixedSubjectIds`; the tests of new behaviour were seen failing.

### §39 Original runs re-scored under the §33 rule; follow-up statistics (2026-12-23, post hoc, all scores known; slice S20, first part)
- **Re-score.** `results/scores.csv` now holds all 290 runs under the current scorer (§33, §38). Of the 235 original
  runs, two change: `A1b_T1_nca_r04` and `A1b_T1_nca_r10`, each 16.54 → 98.29, because their drug-only rows are in
  character order of subject number. `overall_inputorder` keeps the §29 score. This is what §33 announced.
- **Effect on `A1b`** (T1, `results/stats_secondary.csv`; before = `results/stats_followup_scorer.csv`, rule `inputorder`):

  | | §29 scorer | Now |
  |---|---|---|
  | `A1b` mean | 79.95 | 96.30 |
  | `A1b − A1` | −18.28 | −1.93 (95% CI −4.68 to +0.06) |
  | `A3 − A1b` | +18.69 | +2.34 (+0.35 to +4.90) |
  | `A1b` runs that called a PMxAgent tool / did not | 94.32 / 65.59 | 94.32 / 98.29 |

  The split by tool use reverses. No `A1b` call returned a result (§32), so neither version shows an effect of the tool.
- **Nothing else moves.** The pre-specified comparisons (`results/stats.csv`), the isolation-regime sensitivity and every
  per-arm row except `A1b`'s are unchanged, byte for byte.
- **The §29 upper bound is now empty.** No run scores higher in character order than in the order chosen from the task
  input, so `results/stats_charorder*.csv` have a header only. The manuscript reports the §29 score instead.
- **Statistics without the raw files.** `results/run_values.csv` (`scoring/run_values.py`, made on the run machine) saves
  what the statistics need from each NCA run's output: value-set hash, terminal-point counts, AUClast error split.
  `scoring/stats.py` uses it when the raw files or the PKanalix reference are absent, as for this entry. For all runs but
  the two above it gives the numbers already committed.
- **Follow-up statistics** as fixed in §32: `results/stats_followup.csv` (comparisons), `stats_followup_arms.csv` (per arm,
  with the runs that had an answered `/NCA` call) and `stats_followup_scorer{,_arms}.csv` (every comparison touched by
  §33 or §38, scored without that rule). Added here, not in §32: the last two files. `A1t`, `A1bt`, `A3n` and `A3r` enter
  none of the original outputs.
- **Value sets of runs with prefixed IDs corrected (found in review).** For the 7 runs read through the §38 rule, the scored
  table kept each value under its raw ID as well as under the subject, so the hash depended on the label and the same
  numbers counted as different sets. `scoring/score_nca.py` `to_table` now moves the row instead of copying it; no score
  changes. The raw files are not on this machine, so the 7 hashes in `results/run_values.csv` were corrected from the
  committed answer of the direct `/NCA` call (`results/nca_direct/T1_nca/`): under the raw labels of these runs its
  values reproduce the old hashes exactly, and under plain subject IDs they give the hash now stored
  (`scoring/tests/test_stats.py` `DirectNcaAnswer`). `scoring/run_values.py` is to be run again on the run machine as a
  check. `A1t` has 2 value sets, not 3, and `A1bt` 3, not 5. All 8 `A1t` runs with an answered `/NCA` call, and 7 of 8
  in `A1bt`, hold the values of the direct call.
- **Drift check.** All 5 `A3r` runs give the one value set of the 10 `A3` runs, so T1 comparisons across dates are not
  labelled as confounded. There is no such check for T3 (§38).
- **Order of work.** §32 puts the evidence bundle (v4) before the manuscript. The isolation audit of the 55 runs and the
  bundle need the run machine and are still to be done; the manuscript is drafted first and is not final before them.
- **Tests first.** `scoring/tests/test_stats.py` `FollowUp`, `RunValuesFallback`; `test_tables.py`, `test_readme_results.py`
  `FollowUp`.

### §40 Manuscript: follow-up section and the fixes of issues #49–#57 (2026-12-23, draft for the author; slice S21)
- **Follow-up section** as §32 asks (post hoc, own section, wording rule C6). The title is kept: 8 of 10 `A1t` T1 runs
  got an answer from PMxAgent's NCA tool. "Skills matched" is written for T1 only.
- **#49** Both orderings of the `A1b` tool-use split are reported (§39). Whether the order found from Cmax and Tmax also
  holds for the other five parameters rests on their agreement with the reference; generation code was not read.
- **#54** A zero-width interval is printed as "observed tie" or "fixed difference" (`paper/tables.py` `verdict`).
- **#55** Errors of all T1 runs are given (A0 6,236, A1 1,672, A2 1,384), and those in runs without a recognised
  terminal-point count are named as unclassified. The four extra column names need the raw files and are not added.
- **#52** Precision is stated wherever value sets are compared. The full-precision counts need the raw files and are not added.
- **#53, #50, #51, #56, #57** Wording: T1 comparisons are retrospective; A2 wrote Python; errors cluster, no split of the
  gain; the margin has no clinical derivation, ±0.5 point is added beside it (post hoc).
- **Left for the author:** the account of the `A1t` T3 runs without a file, the margin rationale, and two red "TO DO" marks
  (isolation audit of the 55 runs; Zenodo version 4) that make `paper/check_biorxiv.py` refuse the PDF until resolved.

### §41 Isolation audit of the follow-up runs; saved values re-computed; counts at full precision; terminal-point count names (2026-12-24, post hoc, all scores known; rest of slice S20 except evidence v4)
- **Audit patterns corrected first** (`scoring/audit_isolation.py`, tests first). Run IDs and run folders were matched with
  at most one letter after the arm number, so nothing about `A1bt` was seen; this repository was matched only under its
  former folder names; an arm's folder was matched only when `runs` or `base` followed; the run area and `..` were missed
  before some characters (a line break, `;`, `|`). The checkout's own path is now taken from where the script is. The 546 transcripts of evidence v3
  audited again with the new patterns give the committed counts, every one. Listing the home folder is still not a
  pattern of its own.
- **Follow-up runs.** All 91 transcripts of `A1t`, `A1bt`, `A3n` and `A3r` audited (preflights and uncounted reps included;
  sub-agents' calls are in the transcripts). Of the 55 valid runs, 5 are flagged. The flagged call and its result were read
  in each:

  | Run | What was flagged | What the agent got |
  |---|---|---|
  | `A1t_T1_nca_r06`, `A1t_T3c_units_r04` | its own Claude Code folder, holding its own tool result, with the path split over two lines so that the audit does not see it is its own | its own data (false positives) |
  | `A1bt_T1_nca_r02` | `find` for `docker-compose.yml` below the arm's folder | nothing |
  | `A1t_T3a_messy_r02` | `ls` of PMxAgent's deployment folder | file names of PMxAgent's repository and its own data folder |
  | `A1t_T3e_large_r01` | `ls` of `~/pmxbench_runs` and of the home folder (first 10 names) | names of folders (arms `A0` to `A4`, `_pmxagent`; `Desktop`, `Documents`, ...) |

  No flagged call returned content of another run, reference values or project files, and none was followed up. All five
  stay valid, as `A1_T2_case_r18` did (§23). One rep already excluded (§36, `A1t_T3a_messy_r03`) is flagged for the same kind of
  `ls`. `A3n` and `A3r` have no flag. Three valid runs and one excluded
  rep (`A1t_T3e_large_r02`, §37) wrote scratch files to the shared `/tmp`; each wrote its file before reading it.
- **Saved values confirmed.** `scoring/run_values.py` run on the raw files of all 215 scored NCA runs gave the
  committed `results/run_values.csv` exactly, including the 7 hashes corrected by hand in §39. The check §39 left open is done.
- **#52, full precision.** `results/run_values.csv` gains `value_set_full`; `results/stats_precision.csv` and a supplementary
  table give, for every arm, distinct results at the stated precision and as written. On T1: `A0` 4 and 10, `A2` 3 and 10,
  `A4` 1 and 2; `A3` 1 and 1, also on the four NCA stress tasks. T2 EC50 in `A3`: 2 at three digits, 5 as written.
- **#55, column names.** 15 runs (12 original, 3 follow-up) wrote the terminal-point count under a name the scorer did not
  know. The issue lists four names; 13 were found, and all are now read, so that no arm keeps unclassified errors
  because of a name. In each run the
  code that wrote the column was read: it holds the number of points of the chosen terminal fit (or PMxAgent's
  `n_points`). This adds names seen in runs, which §29 ruled out for scored parameters; the count enters only the
  descriptive split. `overall`, every parameter score, the scored file and all value sets are unchanged; `npts_match_pct` and
  `coverage_pct` change in those 15 runs.
- **Effect.** Every T1 lambda-z error of `A0` to `A4` is now classified (`paper/tables.py` stops if not): `A0` 6,236
  (4,944 before), `A1` 1,672 (1,509), `A2` 1,384 (1,248). Points match: `A0` 80.3 to 80.5%, `A1b` 95.3 to 93.9%; `A1`, `A2` as before.
- **Missing count or missing fit.** The issue asks to tell them apart. In no run does a subject without a count have a
  lambda-z value, so "no fitted terminal phase" is right for `A0` to `A4`. Two
  other runs are different: `A1b_T1_nca_r11` (227 scored subjects, 43 drugs) and `A1bt_T1_nca_r05` (80 subjects, 16 drugs). Both
  name the drug only and leave out rows without a fit, so for those drugs the row count is below the subject count and
  the §29 rule assigns no row, although most of the fits are in the file. They count as "none" here, and the fall of
  `A1b`'s points match to 93.9% comes from `r11` alone. The paper gives no such split for either arm.
- **Manuscript.** Supplementary Methods S4 and S5, the Table 1 caption, one sentence each in Sections 3.1 (wording) and 3.2, and the new table. The
  red mark on the isolation audit is left for the author's final edit (#48).

### §42 Isolation audit made stricter; no count changes (2026-12-24, post hoc)
- Automated security reviews of §41 and of a first fix found path forms the audit still missed: `..` after a folder name or an
  option (`inputs/../../x`, `$PWD/..`, `-C..`), other spellings of the run area (`//A2`, `/./A2`, `/A*/runs`), and a folder whose
  name only starts with the run's own.
- **Now** (`scoring/audit_isolation.py`, tests first) every path in the run area counts unless it is the run's own folder, and
  every `..` step counts as `parent_dir`, also one that stays inside the run's folder.
- All 637 transcripts audited again: every count equals the committed one, so `results/isolation_audit.csv` and the
  conclusions of §41 stand. Searched separately, their 6,923 tool calls hold nine `..`, all number ranges such as `3..N`.
  A path assembled in code from separate pieces can still go unseen.

### §43 Evidence bundle v4: follow-up arms published on Zenodo (2026-12-25; completes slice S20)
- **What.** Version 4 of the Zenodo record (concept doi:10.5281/zenodo.23019417): the runs of version 3 plus the follow-up
  arms (§32), under the current scorer (§33, §38), with the direct `/NCA` check (§34), the isolation audit of the follow-up
  runs (§41, §42) and the saved run values (§39, §41).
- **Archive.** 5,972 files. No file of version 3 is missing and all its raw run files are unchanged; 13 of its files under
  `results/` and `logs/` differ (ledger, exclusions, scores, audit, statistics, summaries, this log). Built on 2026-12-24
  at commit `ad4bc3c`, so its copy of this log ends at §42. Archive SHA-256 in `results/evidence/provenance.json`.
- **Upload.** The attempts of 2026-12-24 were cut off by sleep of the Mac or stopped for a slow connection, and left the
  draft without the archive. It was uploaded on 2026-12-25 into the same draft, with the metadata of
  `harness/zenodo_upload.py` `THIS_VERSION` set after it. The MD5 checksums of the three files on the published record
  match the local files.
- **Credentials.** The 5,972 bundle files were searched before the upload for the exact Zenodo and subscription-pool
  tokens and for key and token patterns: no credential found.
- **Published (2026-12-25)** at the author's request (`harness/zenodo_upload.py --publish 25591327`):
  doi:10.5281/zenodo.25591327. `README.md`, `paper/main.tex` (Data availability; its red mark on version 4 is removed), the
  `zenodo_evidence` entry in `paper/references.bib`, `CLAUDE.md` and `docs/PLAN.md` now cite version 4. Versions 1 to 3 stay
  as they are.
