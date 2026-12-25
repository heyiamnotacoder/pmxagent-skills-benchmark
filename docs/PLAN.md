# Plan — Does PMxAgent's architecture beat plain Claude Code + Skills?

Paper: Bloomingdale & Khot, *PMxAgent: An Agentic Platform for Pharmacometrics*, CPT:PSP 2026;15:e70325.
Their stack: Docker Compose → R Plumber API (PKNCA, mrgsolve, rxode2) → OpenAPI → FastMCP server (OAuth) → MCP client.
Our stack: Claude Code + Agent Skills (SKILL.md + bundled, tested R scripts) run via Bash. No containers, no servers.

Preprint (bioRxiv) spec, decisions and the pre-specified analysis for T2/T3: `paper/SPEC.md`. **Where this plan and
`paper/SPEC.md` disagree, SPEC wins** (decided 2026-11-17).

## Hypothesis
Determinism and accuracy come from *executing fixed, validated code*, not from MCP/Docker.
A skill that bundles a validated script should match PMxAgent on accuracy and reproducibility at a fraction of the infrastructure.

## Gaps in the paper we exploit
1. Confound: "tool (MCP)" vs "LLM writes fresh code" — never tested "skill with bundled script". Paper itself calls MCP-vs-skill an open question.
2. Baselines ran in Claude desktop / ChatGPT web, PMxAgent in Claude Code → harness differs, not just tools.
3. "Numerically identical across clients" is contradicted by their own QC (AUC ±0.4%, EC50 ±0.39%; agent chose 14 vs 20 timepoints).
4. No BLQ instruction, clean data only, no out-of-scope requests (/PK is IV-bolus only).
5. PMxAgent individual file has 14,401 rows vs PKanalix 14,431 — check what is missing.

## Phases

### Phase 0 — Environment & scorer calibration
- R 4.6.1 + PKNCA, mrgsolve, rxode2, nlmixr2lib, testthat (versions recorded in `env/versions.txt`).
- `scoring/score_nca.py` re-implements the paper's metric: |RE| < 1% vs PKanalix = correct; λz-dependent params (HL, AUCINF_obs, CL, Vz) only for subjects with PKanalix adj-R² ≥ 0.80; Cmax/Tmax/AUClast all subjects; overall = mean of 7 params.
- **Gate:** re-scoring their published CSVs must reproduce 98.3 / 98.2 / 95.6 / 94.5 / 91.6 (±0.1).

### Phase 1 — Skills (written by Claude from package docs only; NOT tuned on PKanalix reference; NOT copied from PMxAgent endpoint code)
| Skill | Engine | Script |
|---|---|---|
| `pmx-nca` | PKNCA | `run_nca.R` — CLI args for AUC method, λz rule, BLQ rule, route; CDISC PP long output |
| `pmx-pksim` | mrgsolve | 1/2/3-CM, IV bolus/infusion/oral, BSV, seed |
| `pmx-data` | R | raw / NONMEM / Excel → ADPC |
| `pmx-er` | R stats | linear/Emax/Imax/logistic, AIC selection, continuous + binary |
| `pmx-library` | rxode2 + nlmixr2lib | list / simulate published popPK models |
- Each script has testthat tests vs analytical solutions.
- **Freeze:** `skills/` hashed + recorded in `skills/FROZEN.sha256` before any benchmark run. Any later change is logged in `logs/skill_changes.md` and re-run.

### Phase 2 — Arms (all Claude Code, same pinned model, fresh headless session per run)
| Arm | Setup |
|---|---|
| A0 | Plain Claude Code (no skills, no MCP) |
| A1 | PMxAgent 1.0.0 run live via bare MCP (Docker, digest-pinned; no repo `CLAUDE.md`): T1 10 runs (3 + top-up), T2 10, T3 5 per task. Their published outputs are used for scorer calibration only |
| A1b | Secondary arm (T1 only, 10 reps, **post hoc**: specified after the A0–A4 T1 results were known, before any A1b run; `paper/SPEC.md`, §21, §22): PMxAgent 1.0.0 via MCP **plus** PMxAgent's verbatim shipped `v1.0.0` `CLAUDE.md` (pinned SHA-256), same task prompt |
| A2 | Claude Code + knowledge-only skills (no scripts) |
| A3 | Claude Code + skills with scripts ← main contender |
| A4 | A3 on a small model (Haiku 4.5) — optional |
- Model: **Sonnet 4.6 for A0–A3 and A1b (decided 2026-09-28)** — matches the model behind PMxAgent's published results; Haiku 4.5 for A4.
- Runs: `claude -p --model <pinned>` in an isolated workspace outside this repo (no reference data, no parent CLAUDE.md), 10 reps/arm.

### Phase 3 — Tasks
- **T1** NCA benchmark: 182 drugs / 1820 subjects, verbatim paper prompt (`psp.../benchmark/NCA-benchmark-prompt.txt`).
- **T2** Case study: sim → standardise → NCA → ER, verbatim prompt, 10 reps; track agent-chosen settings (timepoints, seed).
- **T3** Stress (beyond paper): messy raw data, BLQ-specified prompt, mixed units, out-of-scope request (oral 1-CM), large dataset.

### Phase 4 — Metrics & report
- Accuracy (per-param, overall, terminal-point match) · reproducibility (SHA-256 of outputs, setting drift) · tool-call errors · tokens/cost/wall time · human interventions · infrastructure LOC / services / setup time.
- Component verdict table: Docker, Plumber, OpenAPI→MCP, OAuth, file exchange, approval gates, audit trail → *necessary* / *replaceable* / *enterprise-only*.
- Honest concessions: MCP is client-agnostic (Cursor/ChatGPT); typed input validation; locked multi-user GxP deployment.

## Status (updated 2026-11-23)
- [x] PLAN.md + CLAUDE.md · model = **claude-sonnet-4-6** for all arms (Haiku 4.5 for A4) · all arms run live in Claude Code; PMxAgent's published outputs are used for scorer calibration only (`paper/SPEC.md` wins on conflict)
- [x] Phase 0: R stack (`env/versions.txt`), scorer calibrated: reproduces 98.3/98.2/95.6/94.5/91.6 exactly (`logs/calibration.txt`)
  - Finding: PMxAgent raw 10-run output (identical SHA ×10) scores 98.35. Their standardized single-run file scores 98.27, so their standardization dropped a few λz values.
- [x] Phase 1: five skills written from package docs, testthat vs analytical solutions (all pass: `bash harness/test_all.sh`), frozen v1 (`skills/FROZEN.sha256`, `logs/skill_changes.md`). Not scored on PKanalix before freeze.
- [x] Tasks built (`tasks/build_tasks.py`): T1 verbatim · T2 case study (+ results.json) · T3a messy xlsx · T3b explicit BLQ · T3c unit harmonisation · T3d oral 1-CM (out of scope for PMxAgent /PK, analytical truth) · T3e 9,100 subjects
- [x] Docker (colima + Rosetta) + PMxAgent 1.0.0 pinned by digest, deployed at `~/pmxbench_runs/_pmxagent` (`harness/pmxagent.sh up|down`); MCP reachable headless via CI bearer token (6 tools)
- [x] Harness `harness/run_arm.py`: per-arm git repo `/Users/Shared/pmxbench_runs/<arm>/base` (outside `~`, §11) with `ws/<task>` branches, fresh `git worktree` per rep, ledger `results/runs.csv` (cost, tokens, turns, tool calls/errors, wall time), transcripts + output SHA-256 in `results/raw/`
- [x] Isolation blocker: T1 accepted the user-CLAUDE.md leak (equal in all arms except A1 runs 4–10; `logs/deviations.md`). T2/T3 and A1b remove it: workspaces outside `~`, per-rep empty `HOME` + `CLAUDE_CONFIG_DIR`, env scrub + explicit `--allowedTools`, subscription token pool (§11, §16, §19).
- [x] **T1 complete (2026-09-28):** A0–A4, `results/T1_report.md`; evidence on Zenodo (doi:10.5281/zenodo.23019418). Scope decision: arms only, T1 first.
- [x] Preprint branch merged into the T2 work (2026-11-17): `paper/SPEC.md`, stats/figures/tables pipeline, per-task Claude Code pin (`logs/deviations.md` §15)
- [x] A1 T1 top-up to 10 runs (T1 pin 2.1.283, isolated; sensitivity by isolation regime). The A1 agent called no PMxAgent tool in any T1 run; 2 runs unscorable (`logs/deviations.md` §17) Re-scored after the pre-submission review: drug-only rows matched by row order, so no run is unscorable (`logs/deviations.md` §29).
- [x] S2 BLQ check passed; T3b runs as built (§18)
- [x] Token pool: reps may run on several subscription accounts, `~/.config/pmxbench/tokens/acct<N>` (`harness/tokens.py`, §19)
- [x] **T2 complete (2026-11-23):** case study, 10 valid runs per arm (A0–A4, A1 post-§20), scored by `score_case_run` (primary = pre-specified lin-up/log-down consistency) → `results/summary.*`, `results/stats.*`. `A1_T2_case_r18` kept after the isolation audit (§23); EC50 spread reported as counts (§24)
- [x] **T3 stress complete (2026-11-23):** T3a–e, 5 valid runs per arm per task (A0–A4, A1 post-§20); pre-specified comparisons for the NCA tasks in `results/stats.md`, T3d exploratory; scorer calibration still passes
- [x] A1 shared PMxAgent output folders (§20): each A1/A1b rep now starts with them emptied (`harness/pmx_root.py`); all earlier A1 T2/T3 reps excluded (`results/exclusions.csv`, one valid-run rule in `harness/ledger.py`)
- [x] **A1b T1 secondary arm (§21, post hoc §22):** PMxAgent 1.0.0 MCP + verbatim shipped `v1.0.0` `CLAUDE.md` (SHA-256 pinned), 10 valid reps on `T1_nca` (T1 pin `2.1.283`, isolated), same task prompt; reported alongside primary A1 (`results/stats_secondary.csv`)
- [x] Paper: figures and tables rebuilt from final results; T2 and T3 Methods and Results drafted (2026-11-23)
- [x] **Evidence v2 on Zenodo (2026-11-24, S12 #14):** T1–T3, every run; version doi:10.5281/zenodo.24478971, concept (all versions) doi:10.5281/zenodo.23019417; isolation audit and per-task Claude Code in `logs/deviations.md` §28
- [x] **Evidence v3 on Zenodo (2026-12-12):** the v2 runs re-scored after the pre-submission review (§29, §30); version doi:10.5281/zenodo.25101584 (`logs/deviations.md` §31)
- [x] **Evidence v4 on Zenodo (2026-12-25):** v3 plus the follow-up arms (§32), current scorer (§33, §38); version doi:10.5281/zenodo.25591327 (`logs/deviations.md` §43)
- [ ] **Paper finish (open):** S8–S14 in `paper/SPEC.md` "Slices" (#10–#16): reproducibility terminal-point match, infrastructure table, Fig 1, reference check, evidence bundle + Zenodo new version, co-author sign-off, bioRxiv PDF
- Note: a first A0 probe accidentally ran the full T1 task (harness bug, fixed); it was quarantined in `results/raw/A0/_preflight/`, marked in the ledger, and is excluded.
