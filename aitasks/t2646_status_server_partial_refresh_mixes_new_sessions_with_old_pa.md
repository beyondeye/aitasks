---
priority: low
priority_changed_at: 1798359549725-6d320b2f
priority_reasons: [edge_case]
priority_explanation: "Needs a failed refresh of the monitor server and then a request for a single pane before the next good refresh, which corrects the display. Two servers running for 14 and 2 days had logged no failed refresh."
priority_verified_at: 2026-12-27 10:19
effort: low
depends: []
issue_type: bug
status: Ready
labels: [aitask_monitormini]
gates: [risk_evaluated]
anchor: 1343
followup_kind: upstream_defect
created_at: 2026-12-27 09:00
updated_at: 2026-12-27 10:19
---

## Origin

Spawned from t1343_5 during Step 8b review.

## Upstream defect

- `.aitask-scripts/monitor/status_server.py:1543 — a partial refresh calls _commit() with the producer's live session map; after a tick whose capture failed (the map is stored at line 1199, before the capture) it can publish the new sessions with the old panes`

Line numbers are those of commit 648c0b255.

## Diagnostic context

Found by reading the code while planning t1343_5. It has not been reproduced.

- `_tick_locked` stores the new session-to-project map in `self._mapping` before it captures the panes. When the capture fails or is superseded, the map stays and the pane records are still those of the last good tick.
- A partial `refresh` that arrives then ends in `return self._commit()`, which builds a frame from the new map and the old pane records. The next successful tick corrects it.
- t1343_5 had to avoid the same mix when it publishes overlap results between slow ticks. It starts from the last adopted frame (`self._encoder.frame()`) and replaces only its own member. The test `ServerPublishTests::test_after_a_failed_capture_only_the_results_change` in `tests/test_monitor_overlaps.py` sets up a failed capture after a session change.

## Suggested fix

Reproduce it first with a test: change the session map, let the capture fail, then send a partial refresh. A likely fix is to adopt the new map only together with a successful capture, or to let the partial refresh use the map of the last adopted generation. Check which later steps of the tick read `self._mapping` before moving the assignment.
