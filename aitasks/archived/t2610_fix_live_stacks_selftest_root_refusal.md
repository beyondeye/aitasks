---
priority: low
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [monitor, performance]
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
updated_at: 2026-12-23 09:36
completed_at: 2026-12-23 09:36
archival_id: arc_440ca042ba6e3c1d
---

## Origin

Spawned from t2352 during Step 8b review.

## Upstream defect

`aidocs/benchmarks/monitor_cpu/live_stacks.py:2834` — the check "the script itself refuses live mode without root" expects "only as root" on stderr. `live_capture.py` now exits before that point with "live mode is on hold", so `live_stacks.py --selftest` always ends in `SELFTEST FAILED`.

## Diagnostic context

Reproduced on an export of 6e2f3b099 without t2352's changes. The hold was added on purpose (t2484, `results_t2484.md`), so the check is stale, not the refusal. t2514 covers lifting the hold and would make the old message reachable again.

In the same run on a busy machine (load 10-15), the `fast` profile's fixture levels beside busy loops also failed with "only 9x% of read intervals within 2 slots". That was not compared with an earlier revision and may only be load.

## Suggested fix

Accept the "on hold" refusal while the hold stands. Coordinate with t2514.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-23T07:08:55Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-23T07:10:46Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-23T07:32:50Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-23T07:36:18Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:f009bd09d4cd7c2a

> **✅ gate:risk_evaluated** run=2026-12-23T07:36:18Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2610/risk_evaluated_2026-12-23T07:36:18Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-23T07:36:52Z status=pass attempt=1 type=human
>
> Note: archival:arc_440ca042ba6e3c1d
