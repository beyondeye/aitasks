---
priority: high
effort: medium
depends: []
issue_type: bug
status: Implementing
labels: [minimonitor, monitor, sitrep]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
premise_baseline: 7a8cc524f28000f308337d95f94e3e8e1c6332e7 @ 2026-12-02 14:18
file_references: [.aitask-scripts/monitor/sitrep_close.py:393-444, .aitask-scripts/monitor/sitrep_close.py:577-614]
assigned_to: dario-e@beyond-eye.com
created_at: 2026-12-02 14:18
updated_at: 2026-12-02 21:26
---

# Show the error in the Harvest result dialog

## Problem

When Harvest catches an exception, the result dialog shows only its type.
For example, `HARVEST FAILED: internal:AttributeError` gives no detail about
which operation failed. The dialog should show the exception message and
explicitly confirm that the agent was left open.

## Scope

Update the shared Harvest result dialog used by Monitor and Minimonitor.
Show the actual exception message as plain text when available, retain the
reported reason for other failures, and make the agent's outcome explicit.
The failure dialog should offer only dismissal. Preserve the existing toast
text and the existing Harvest behavior.

## Verification

- Simulate a Harvest exception with a diagnostic message. Check that the
  result dialog displays the message literally, says the agent was left
  open, and offers only dismissal.
- Check that the toast still shows the original short reason and that
  dismissing the failure dialog leaves the agent alone.
