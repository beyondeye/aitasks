---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [codeagent]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1343
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-23 09:44
updated_at: 2026-12-23 17:27
completed_at: 2026-12-23 17:27
archival_id: arc_f11b67fb7737b009
---

## Origin

Spawned from t2554_3 during Step 8b review.

## Upstream defect

- `seed/claude_settings.hooks.json:9 — the session hook command does not quote $CLAUDE_PROJECT_DIR, so the hook cannot run in a project whose path has a space`

## Diagnostic context

Review of t2554_3 found the same mistake in the new edit-capture hook. There it was fixed by quoting the variable inside the command (`.aitask-scripts/lib/claude_edit_hook.json`) and tested by running the installed command from a project path with a space (`tests/test_edit_capture_setup.sh`). The session hook was left alone because it was outside that task.

## Suggested fix

Quote the variable in the seed. Projects that already have the unquoted entry need care: `.aitask-scripts/lib/claude_hooks_merge.py` must recognize the old command as ours and replace it, not add a second hook. Check `ait setup --hooks-only` and the hook status against both forms.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-23T14:33:39Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-23T14:34:24Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-23T15:24:32Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-23T15:27:08Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:809fd4b452dedf0d

> **✅ gate:risk_evaluated** run=2026-12-23T15:27:08Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2621/risk_evaluated_2026-12-23T15:27:08Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-23T15:27:39Z status=pass attempt=1 type=human
>
> Note: archival:arc_f11b67fb7737b009
