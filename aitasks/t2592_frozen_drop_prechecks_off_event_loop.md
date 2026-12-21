---
priority: medium
effort: medium
depends: []
issue_type: performance
status: Ready
labels: [frozen_agents, monitor, minimonitor, ui]
gates: [risk_evaluated]
anchor: 2462
followup_kind: review_finding
created_at: 2026-12-21 16:55
updated_at: 2026-12-21 16:55
---

## Problem

t2556 moved the frozen detached dispatches (the F dialog batch and the
drop) onto the async tmux gateway. The identity re-checks that run BEFORE a
drop dispatch still call the SYNCHRONOUS `self._monitor.get_pane_option_sync`
on the Textual event loop, so a slow tmux reply still stalls the UI in those
flows (found in t2556's plan review):

- `AgentMarksMixin._frozen_drop_veto` (`.aitask-scripts/monitor/monitor_shared.py`)
  re-reads the approved pane's `@aitask_frozen`. It is reached from the async
  `_startup_tick` (the pick flows' opt-in drop).
- `AgentMarksMixin._kill_target_state` (`monitor_shared.py`) falls back to a
  `get_pane_option_sync` read when neither the snapshot nor the cache says
  "frozen". It is used by the sitrep harvest-and-close and by the kill paths.
- `SitrepCloseMixin._drop_after_harvest` (`.aitask-scripts/monitor/sitrep_close.py`)
  re-reads the live `@aitask_frozen` before `_drop_frozen`.

## Wanted

- Move these reads to the async gateway `self._monitor.get_pane_option(...)`
  (`monitor_core.py`, same `(ok, value)` contract), turning their callers
  async or running them in a worker. Use the `_run_frozen_worker` helper
  t2556 added for exception-safe scheduling.
- Keep every identity check exactly: the same record id as the one approved
  or harvested, and fail-closed `"unverified"` / "not dropped" on a failed
  read. No check is dropped or reordered after the irreversible step.
- Keep `tests/test_control_routed_explicit_targets.py` in step if a call
  site's argv expression moves.

## Verification

- A fake async gateway that sleeps: the event loop stays responsive (a short
  scheduled callback fires on time) during each pre-check, with a harness
  control that blocks to prove the harness detects a stall.
- The existing sitrep harvest-and-close, pick-flow drop and kill-path tests
  keep passing (`tests/test_monitor_sitrep_harvest_close.py`,
  `tests/test_pick_frozen_drop.py`, `tests/test_monitor_frozen_filter.py`).
