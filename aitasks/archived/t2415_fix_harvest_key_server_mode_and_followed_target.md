---
priority: high
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: []
issue_type: bug
status: Done
labels: [minimonitor, monitor, sitrep]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
premise_baseline: 7a8cc524f28000f308337d95f94e3e8e1c6332e7 @ 2026-12-02 14:18
file_references: [.aitask-scripts/monitor/sitrep_close.py:393-444, .aitask-scripts/monitor/sitrep_close.py:577-614]
assigned_to: dario-e@beyond-eye.com
implemented_with: codex/gpt6_2_sol
created_at: 2026-12-02 14:18
updated_at: 2026-12-03 09:31
completed_at: 2026-12-03 09:31
---

# Show the error in the Harvest result dialog

## Problem

When Harvest catches an exception, the result dialog shows only its type.
For example, `HARVEST FAILED: internal:AttributeError` gives no detail about
which operation failed. The pane may disappear or change before the identity
recheck, so the dialog can only confirm that Harvest itself took no close
action.

## Scope

Update the shared Harvest result dialog used by Monitor and Minimonitor.
Show the actual exception message as plain text when available and retain
the reported reason for other failures. State “Harvest stopped before
closing the agent.” The failure dialog should offer only dismissal.
Preserve the existing toast text and Harvest behavior.

## Verification

- Render the result of a Harvest exception with a multiline message containing
  markup-like square brackets at a narrow terminal size. Check that the text
  appears literally, and dismiss the dialog by clicking its only button.
- Exercise a failed identity recheck after the pane changes or disappears.
  Check that the dialog retains the failure reason and confirms only that
  Harvest stopped before closing. Verify that the short toast is unchanged
  and that the failure flow makes no close or drop call.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-02T21:41:30Z status=pass attempt=1 type=human
>
> Note: approval:a552dff3eaa14b55ae1535fc68b85b2e:029bd798d3cca978

> **✅ gate:review_approved** run=2026-12-03T07:28:30Z status=pass attempt=1 type=human
>
> Note: approval:982348d10d2c41c898b1643c704703d1:c71d044a4c91177e

> **🔄 gate:risk_evaluated** run=2026-12-03T07:28:52Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:2a2d58d5ae2974c2

> **✅ gate:risk_evaluated** run=2026-12-03T07:28:52Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2415/risk_evaluated_2026-12-03T07:28:52Z-risk_evaluated-a1.log`
