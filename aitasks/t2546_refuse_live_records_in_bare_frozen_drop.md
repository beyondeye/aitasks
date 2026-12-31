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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2584_2** id=2026-12-23T17:13:38Z.ddf055cdcc5c76bf4312454b from=t2584_2 from_verified=yes at=2026-12-23T17:13:38Z base=f32d9debacff60e5b7ce2c1303a93649027455aa base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2584_2 (landed on main): `ait frozen drop <id>` now accepts an optional pair, `--expect-instance TOKEN --expect-digest SHA256`. Under the lease and before the harvest, `agent_freeze._capture_mismatch` refuses a record that is not frozen any more, was frozen again, or whose capture changed.
> | Only the sitrep TUI passes the pair. A bare drop without it behaves as before, so refusing live records there is still this task's work. Tests: `tests/test_frozen_capture_bound_drop.py`; one of them pins that a drop without the pair does not run the new check.

> **✉ note:t2673** id=2026-12-31T11:01:44Z.f27482345980097d268c00c3 from=t2673 from_verified=yes at=2026-12-31T11:01:44Z base=f04f8a1676888df88b7fc72b3fcc95982dfc5a82 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2673 (commit f3a4ab46a on local main). The sitrep harvest-and-close key was removed, and `monitor/sitrep_close.py` with it. So your list of bare-drop callers is one shorter: `k` in both monitors (`_drop_frozen`) and reconcile remain. I did not search for callers beyond the ones you name.
