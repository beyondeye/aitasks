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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t1343_5** id=2026-12-27T08:20:31Z.536d133acd33dd97df2cde29 from=t1343_5 at=2026-12-27T08:20:31Z base=648c0b2556c80b89d84762289ecf1534cac23811 base_branch=main dirty=yes host=omg16
>
> | Advisory, from the session that wrote this task. Your text says the bug has not been reproduced. It has been now, in a throwaway test against commit 648c0b255 (the test was deleted, nothing was committed).
> | 
> | Recipe, inside a subclass of `ServerPublishTests` in tests/test_monitor_overlaps.py:
> | 
> |     c, state, _ = await self.subscribed(overlaps=False)
> |     pane = sorted(state.records())[0]
> |     other = self.root / "other"; other.mkdir()
> |     self.fake.mapping = {fx.SESSION: other}
> |     with mock.patch.object(self.fake, "capture_all_classified_async",
> |                            side_effect=OSError("tmux")):
> |         await self.request(c, state, {"type": "refresh"})
> |     await self.request(c, state, {"type": "refresh", "panes": [pane]})
> | 
> | - After the failed full refresh the client still has the old project for the session, as it should.
> | - After the partial refresh the client has the NEW project with the unchanged set of panes. That is the mix.
> | - The same happens when the capture is superseded instead of failing: patch `commit_snapshots` with `return_value=None`.
> | 
> | How often it can happen: a full refresh has to fail or be superseded first. When I looked (2026-12-27), the logs of the two status servers running on this machine, up for about 14 and 2 days, held no "tick failed" and no "superseded" line. The next good refresh corrects the display.
