---
priority: medium
effort: high
depends: []
issue_type: bug
status: Ready
labels: [monitor, minimonitor, sitrep]
gates: [risk_evaluated]
anchor: 2034
followup_kind: risk_mitigation
created_at: 2026-12-09 18:16
updated_at: 2026-12-09 18:16
---

## Origin

Risk-mitigation ("after") follow-up for t2443, created at Step 8d after implementation landed.

## Risk addressed

Reconcile and the liveness purges acting on another tmux server's records when two sockets share one sessions store.

From the plan's `## Risk`: "With two tmux servers on one sessions store, reconcile can act on the other server's records; unchanged by this task but now documented · severity: medium".

`agent_freeze.reconcile()` walks every non-live record of the shared store by bare pane id. t2443 only stopped one server's maintenance run from suppressing the other's (the `sessions` claim is per tmux server key).

## Goal

Stamp each session-store record with its tmux server key and make reconcile and the purges act only on records of the answering server, with a safe no-op where a record's server is unknown. This is a store format change: plan the old-writer and old-record cases.
