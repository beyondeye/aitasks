---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [codeagent]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1343
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-23 17:27
updated_at: 2026-12-23 19:06
completed_at: 2026-12-23 19:06
archival_id: arc_a4bd6ec34a463472
---

## Origin

Spawned from t2621 during Step 8b review.

## Upstream defect

- `.claude/settings.json:9 — the PreToolUse guard command does not quote $CLAUDE_PROJECT_DIR, so guard_live_tmux.py cannot run in a checkout whose path has a space, and the tmux guard is silently off`

## Diagnostic context

t2621 fixed the same mistake in the SessionStart hook command, in the seed and in this repository's settings. The guard entry beside it was left alone because that task was limited to the session hook. Claude Code runs a hook command through a shell, so the unquoted path is split at the space and the shell exits 127. That status does not block the tool call, so nobody sees that the guard did not run.

This entry exists only in this repository's settings. It is not part of any shipped seed.

## Suggested fix

Use `"\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/guard_live_tmux.py"`. Test the command from `.claude/settings.json` through `sh -c` in a path with a space; Group C3 in `tests/test_session_hook_install.sh` shows the pattern, including a control that does not depend on `TMPDIR`.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-23T15:48:29Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-23T15:48:44Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-23T17:05:02Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-23T17:06:11Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:7630f5a13b977d6f

> **✅ gate:risk_evaluated** run=2026-12-23T17:06:11Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2631/risk_evaluated_2026-12-23T17:06:11Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-23T17:06:36Z status=pass attempt=1 type=human
>
> Note: archival:arc_a4bd6ec34a463472
