---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: []
issue_type: bug
status: Done
labels: [tests]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 600
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-23 09:09
updated_at: 2026-12-23 17:46
completed_at: 2026-12-23 17:46
archival_id: arc_7d33eeac9bb106d4
---

## Origin

Spawned from t2510_3 during Step 8b review.

## Upstream defect

- `tests/test_skill_verify.sh:37 — creates _t777_4_test_* fixture skills in the live .claude, .agents and .opencode skill trees, where suites running beside it can pick them up`

## Diagnostic context

The suite writes fixture skills and OpenCode command files into the project checkout and removes them in an EXIT trap. Until then `aitask_skill_verify.sh`, or any suite that walks the skill trees, can discover them, and a killed run leaves them behind. Its pre-clean also deletes `_t777_2_test_*` directories, which belong to `tests/test_skill_render.sh`, so the two suites can disturb each other.

## Suggested fix

Run the verifier against a scratch copy of the project trees it reads, so nothing is written in the live checkout. Check whether `tests/test_skill_render.sh` needs the same change before choosing the shape; if it does, record that as its own task.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-23T14:13:29Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-23T14:45:13Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-23T15:43:03Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-23T15:46:25Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:25485c2e78dc9ab2

> **✅ gate:risk_evaluated** run=2026-12-23T15:46:25Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2615/risk_evaluated_2026-12-23T15:46:25Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-23T15:46:57Z status=pass attempt=1 type=human
>
> Note: archival:arc_7d33eeac9bb106d4
