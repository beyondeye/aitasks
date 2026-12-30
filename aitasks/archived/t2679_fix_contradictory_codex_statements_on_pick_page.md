---
priority: low
priority_changed_at: 1798541675641-24ad6b58
priority_reasons: [cleanup, user_facing]
priority_explanation: "One outdated sentence from March 2026. The newer statement (May 2026) is already on six other pages, so the fix is probably to delete the old one."
priority_verified_at: 2026-12-29 12:54
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [docs]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2525
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-29 11:22
updated_at: 2026-12-30 18:47
completed_at: 2026-12-30 18:47
archival_id: arc_45e27ea96f9c3c3d
---

## Origin

Spawned from t2525_6 during Step 8b review.

## Upstream defect

- `website/content/docs/skills/aitask-pick/_index.md:21 — says Codex finishes the workflow by itself, while line 34 of the same page says that it does not`

## Diagnostic context

The documentation review of t2525_6 found two statements that contradict each other:

- Line 21 (the Codex CLI note): Codex carries the workflow through implementation, commit and archive
  on its own; a prompt is needed only if it stops short.
- Line 34 (step 10, "Post-implementation"): in Codex wrappers you will most of the time need to
  continue to this phase explicitly.

t2525_6 did not check which of the two describes the current behaviour.

## Suggested fix

Find out what Codex does with the question server that `ait setup` registers, keep the correct
statement in one place, and remove the other. Look for the same sentence on other skill pages.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-30T16:33:28Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-30T16:36:30Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-30T16:45:36Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-30T16:47:04Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:9c7ef720d8ef2c61

> **✅ gate:risk_evaluated** run=2026-12-30T16:47:04Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2679/risk_evaluated_2026-12-30T16:47:04Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-30T16:47:25Z status=pass attempt=1 type=human
>
> Note: archival:arc_45e27ea96f9c3c3d
