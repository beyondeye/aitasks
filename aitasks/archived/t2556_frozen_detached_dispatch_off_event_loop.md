---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: []
issue_type: performance
status: Done
labels: [frozen_agents, monitor, minimonitor, ui]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2462
followup_kind: review_finding
implemented_with: claudecode/opus5_5
created_at: 2026-12-16 12:10
updated_at: 2026-12-21 17:26
completed_at: 2026-12-21 17:26
archival_id: arc_fdc4a98182d01a8a
---

## Problem

The F frozen viewers dialog (t2462_3) dispatches its batch through
`AgentMarksMixin._run_frozen_detached_batch` (`.aitask-scripts/monitor/monitor_shared.py`),
which calls the SYNCHRONOUS `self._monitor.tmux_run(...)` on the Textual event
loop (from `_start_fleet_batch`, reached from the dialog's choice handler and the
close confirmation's callback). A slow tmux call stalls the UI for its duration:
in review, a simulated 250 ms tmux call delayed a scheduled 20 ms heartbeat to
250 ms.

The single-agent drop path has the same shape: `_run_frozen_detached` (used by
`_drop_frozen_record`, i.e. `k` on a frozen agent and the pick flows' opt-in
drop) also calls sync `tmux_run` from UI handlers.

## Wanted

- Dispatch the detached `run-shell -b` job through the async gateway
  (`self._monitor.tmux_run_async`) or a worker, for the batch and the drop.
- Keep the batch's ownership rules from t2462_3: the lifecycle token
  (`_fleet_token`) is held by the dispatch and handed to the outcome poll on
  success, and released on a failed dispatch, a cancelled worker, or any other
  exit — never leaked, never released by a non-owner. Keep "one batch at a
  time" (a choice arriving while a dispatch is in flight is refused).
- Keep the drop's ordering: notify "Dropping…" and start `_poll_frozen_outcome`
  only after the dispatch succeeded.
- Keep `tests/test_control_routed_explicit_targets.py`'s REVIEWED entries in
  step with the call sites (it pins every control-routed tmux call's target).

## Verification

- A test with a fake async gateway that sleeps, asserting the event loop stays
  responsive (a scheduled short callback fires on time) while a dispatch is in
  flight, for both the batch and the drop.
- The existing t2462_3 batch / token tests (`tests/test_frozen_fleet_dialog.py`,
  FleetBatchTests) and the drop tests (`tests/test_monitor_frozen_filter.py`,
  `tests/test_pick_frozen_drop.py`) keep passing.
- `bash tests/test_frozen_fleet_batch_live.sh` still passes.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-21T14:55:14Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-21T15:04:09Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-21T15:23:59Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-21T15:25:58Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:e930b62b76f8a893

> **✅ gate:risk_evaluated** run=2026-12-21T15:25:58Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2556/risk_evaluated_2026-12-21T15:25:58Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-21T15:27:11Z status=pass attempt=1 type=human
>
> Note: archival:arc_fdc4a98182d01a8a
