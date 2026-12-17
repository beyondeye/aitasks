---
priority: low
effort: medium
depends: []
issue_type: enhancement
status: Ready
labels: [monitor, minimonitor]
gates: [risk_evaluated]
anchor: 1913
followup_kind: risk_mitigation
created_at: 2026-12-18 00:16
updated_at: 2026-12-18 00:16
---

## Origin

Risk-mitigation ("after") follow-up for t1925, created at Step 8d after implementation landed.

## Risk addressed

applink/status_server carries only DONE; ARCH panes are not on the wire

From t1925's plan, Goal-achievement risk: "applink carries only DONE · low · → mitigation: status_protocol_archived_member"

## Goal

t1925 split the monitors' completion state in two: blue `DONE` (archived, and
the task-workflow run recorded its end for this archival) and umber `ARCH`
(archived without that record). The status-server stream frame's `completed`
member carries only the DONE pane ids, so a mobile or other applink client
cannot show the ARCH state.

Add an `archived` pane-id set beside `completed` in the status-server stream
frame:

- `monitor/status_protocol.py`: validators and serializer accept an optional
  `archived` member; keep it version-compatible (an older peer that omits it
  still validates, and a newer frame still parses on an older reader).
- `monitor/status_server.py` `_build_frame`: fill it from
  `task_completion(info) == COMPLETION_ARCHIVED`, using the same per-tick
  completion map the `completed` set uses, so the two never overlap.
- `aidocs/applink/protocol.md`: document the member and its meaning.
- Tests for the frame, the validator (with and without the member), and the
  disjointness of `completed` and `archived`.
- Send a cross-repo note to the mobile app project so it can render the
  non-blue archived state.
