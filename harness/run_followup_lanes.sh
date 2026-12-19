#!/usr/bin/env bash
# Follow-up arms (post hoc; paper/SPEC.md "Follow-up arms", logs/deviations.md §32), at most 2 concurrent Claude Code
# sessions (§3):
#   lane 1 (PMxAgent; needs `bash harness/pmxagent.sh up`) = A1t T1 x10, A1bt T1 x10, then A1t T3a/T3b/T3c/T3e x5
#   lane 2 (no Docker)                                     = A3r T1 x5 (drift check), then A3n T1 x10
# Lane 1 runs only with NCA_DIRECT_OK=1: the agent-free /NCA check comes before the PMxAgent arms (SPEC slice S17).
# Without it this script runs lane 2 alone. --until tops each arm x task up to its target of valid reps, so a re-run
# resumes where a usage limit stopped it; harness/resume_lanes.sh harness/run_followup_lanes.sh does that for you
# (start it from a Terminal tab). Claude Code: T1 and T3 have different pins (env/versions.txt), checked here for the
# lanes that will run. Without NCA_DIRECT_OK=1 an exit code of 0 means the Skills lane is done, not everything.
# No follow-up rep may start before the "Follow-up arms" section of paper/SPEC.md is on main.
set -u
cd "$(dirname "$0")/.."
S=claude-sonnet-4-6
T3="T3a_messy T3b_blq T3c_units T3e_large"
PMX_LANE=${NCA_DIRECT_OK:-0}
mkdir -p logs
# fail here, in the foreground, rather than inside the background lanes
python3 -c 'import sys; sys.path.insert(0, "harness"); import run_arm
for task in sys.argv[1:]: run_arm.check_claude_version(task)' T1_nca $([ "$PMX_LANE" = 1 ] && echo $T3) || exit 1

run() { python3 harness/run_arm.py run "$1" "$2" "$3" $S --until; }   # run <arm> <task> <target reps>
stack_up() {   # PMxAgent stack answering, waiting at most 30 min
  for _ in $(seq 60); do curl -sf -o /dev/null http://localhost:5762/__docs__/ && return 0; sleep 30; done
  echo "PMxAgent stack not answering on :5762 after 30 min (bash harness/pmxagent.sh up)"; return 1
}
pmx_lane() {   # every arm passes the preflight gate on each pin it runs under before its first rep (§16)
  stack_up || return $?
  for arm in A1t A1bt; do python3 harness/run_arm.py preflight "$arm" $S T1_nca || return $?; done
  run A1t T1_nca 10 || return $?
  run A1bt T1_nca 10 || return $?
  python3 harness/run_arm.py preflight A1t $S "${T3%% *}" || return $?
  for task in $T3; do run A1t "$task" 5 || return $?; done
}
skills_lane() {
  for arm in A3r A3n; do python3 harness/run_arm.py preflight "$arm" $S T1_nca || return $?; done
  run A3r T1_nca 5 || return $?
  run A3n T1_nca 10
}

for arm in A3r A3n; do python3 harness/run_arm.py setup "$arm" || exit 1; done
s_pmx=0
if [ "$PMX_LANE" = 1 ]; then
  for arm in A1t A1bt; do python3 harness/run_arm.py setup "$arm" || exit 1; done
  pmx_lane >> logs/followup_lane_pmx.log 2>&1 &
  p_pmx=$!
else
  echo "PMxAgent lane skipped (set NCA_DIRECT_OK=1 after the agent-free /NCA check)"
fi
skills_lane >> logs/followup_lane_skills.log 2>&1 &
p_skills=$!
[ "$PMX_LANE" = 1 ] && { wait "$p_pmx"; s_pmx=$?; }
wait "$p_skills"; s_skills=$?
echo "follow-up lanes ended $(date): PMxAgent lane exit $s_pmx, Skills lane exit $s_skills"
# Exit codes as run_arm.py: 0 every lane done; 75 a lane stopped on a usage limit (re-run later); else broken.
for s in $s_pmx $s_skills; do [ "$s" -ne 0 ] && [ "$s" -ne 75 ] && exit "$s"; done
[ "$s_pmx" -eq 75 ] || [ "$s_skills" -eq 75 ] && exit 75
[ "$PMX_LANE" = 1 ] && echo "all follow-up lanes done" || echo "Skills lane done; PMxAgent lane still to run"
