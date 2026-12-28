---
priority: medium-low
priority_changed_at: 1798132327416-5bbc49ea
priority_reasons: [edge_case]
priority_explanation: "Only fails when the suite is started in the background; the tested code is fine."
priority_verified_at: 2026-12-24 19:12
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [test_infrastructure]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2525
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-24 19:05
updated_at: 2026-12-28 11:44
completed_at: 2026-12-28 11:44
archival_id: arc_14518919d91f5f6d
---

## Origin

Spawned from t2525_1 during Step 8b review.

## Upstream defect

- `tests/test_bounded_run.py:250` — `test_keyboard_interrupt_kills_the_child` requires the default SIGINT handler, so it always fails when the test run is started with SIGINT ignored.

## Diagnostic context

The test asserts `signal.getsignal(signal.SIGINT) is signal.default_int_handler` after `run_bounded` returns, to prove that the SIGINT shield was restored. Python installs that handler only when SIGINT is not ignored at start. A non-interactive shell starts its `&` jobs with SIGINT ignored, so a Python suite started that way (parallel shards from a script, for example) fails this one test every time.

Confirmed on 2026-12-24 by running only this test in a child process: with the default SIGINT it passes, with SIGINT set to `SIG_IGN` before the start it fails. The t2525_1 change does not touch this code; the same failure was in its baseline, before any edit.

## Suggested fix

Compare with the handler that was in place before the call instead of with `default_int_handler`, or install `default_int_handler` in the test's setup and restore the previous one afterwards. Keep the assertion that the shield is restored, and run the test once with SIGINT ignored to prove the fix.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-27T11:07:43Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-28T09:38:28Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-28T09:43:54Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-28T09:44:23Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:96face22c8ce13ed

> **✅ gate:risk_evaluated** run=2026-12-28T09:44:23Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2639/risk_evaluated_2026-12-28T09:44:23Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-28T09:44:48Z status=pass attempt=1 type=human
>
> Note: archival:arc_14518919d91f5f6d
