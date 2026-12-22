---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [monitor, minimonitor]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2352
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-22 18:50
updated_at: 2026-12-22 22:48
completed_at: 2026-12-22 22:48
archival_id: arc_d98c5cdbffdc5488
---

## Origin

Spawned from t2352 during Step 8b review.

## Upstream defect

`tests/test_multi_session_monitor.sh:756` builds `MonitorApp` with `__new__` and never sets `_pane_completion`, so the test crashes in `_format_agent_card_text` (`monitor_app.py`) with `AttributeError: 'MonitorApp' object has no attribute '_pane_completion'`. `tests/test_multi_session_minimonitor.sh` fails the same way for `MiniMonitorApp`.

## Diagnostic context

The attribute arrived with b6ba28d67 (t1925). Both tests exit 1 with the same error on an export of 6e2f3b099 without t2352's changes, so t2352 did not cause it. The crash ends each run early: assertions after that point have not run since, and may hide further failures.

## Suggested fix

Set `_pane_completion` in the hand-built apps, then run both files to the end and fix whatever the crash was hiding.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-22T17:08:04Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-22T17:08:22Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-22T20:41:17Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-22T20:48:10Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:c529a4308c3804f1

> **✅ gate:risk_evaluated** run=2026-12-22T20:48:10Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2609/risk_evaluated_2026-12-22T20:48:10Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-22T20:48:39Z status=pass attempt=1 type=human
>
> Note: archival:arc_d98c5cdbffdc5488
