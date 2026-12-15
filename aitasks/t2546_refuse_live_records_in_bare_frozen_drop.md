---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [minimonitor, monitor, frozen_agents]
gates: [risk_evaluated]
anchor: 2528
followup_kind: upstream_defect
created_at: 2026-12-15 18:40
updated_at: 2026-12-15 18:40
---

## Origin

Spawned from t2528 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/agent_freeze.py:1703 — the bare drop_record path (k, sitrep harvest-and-close, reconcile) can delete a record that a completed in-place restore made live (standin_pid kept, lease_take accepts any state); refuse live in bare drops after checking those callers`
- `website/screenshots/scenes/sitrep_window.yaml:19-24 — the recipe's 'harvest' wait never appears within 30s, failing tests/test_screenshots_session_live.py::AgentsDatasetTests::test_the_shipped_multi_pane_recipes_replay on clean HEAD 45c4c7372`. Context only: at t2528's commit time another session had an uncommitted rewrite of these recipe steps (waiting for `refreshed` / `nothing to do now` instead). Check whether it landed before doing anything about it here; it is not this task's work unless it did not.

## Diagnostic context

t2528 added an expectation-bound drop (`drop <id> --expect-pane %N
--expect-standin-pid N`) for the pick flows, and left the bare drop
byte-identical for its existing callers. Plan review traced the hole the bound
path closes:

- An in-place restore (`restore_confirm`) calls `_set_location(pane,
  pane_pid)`, sets state `live` and clears the lease, but leaves
  `standin_pid` (`agent_sessions.py`, around `restore_confirm`).
- `lease_take` accepts a record in any state.
- So a restore finishing between a UI check and the bare drop's claim leaves a
  `live` record. The bare drop's preflight then finds no stamp
  (`must_kill=False`), skips the kill, and deletes the live record and its
  retained capture.

The bound path refuses this at its step 0c (`state == "frozen"` →
otherwise `DROP_REFUSED:<id>|not_frozen`). The bare path has no equivalent.

## Suggested fix

Refuse a record whose state is not `frozen` in the bare drop too
(`DROP_REFUSED:<id>|not_frozen`), after checking that none of its callers —
`k` in both monitors (`_drop_frozen`), sitrep harvest-and-close
(`sitrep_close.py`), and reconcile — relies on dropping a non-frozen record.
Reuse `_bound_store_check`'s state check in `agent_freeze.py`.
