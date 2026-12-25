---
priority: medium-high
risk_code_health: medium
risk_goal_achievement: low
effort: medium
depends: [t2584_1]
issue_type: feature
status: Done
labels: [sitrep, frozen_agents, monitor]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2584
implemented_with: claudecode/opus5_6
created_at: 2026-12-21 22:52
updated_at: 2026-12-25 13:04
completed_at: 2026-12-25 13:04
archival_id: arc_3fa2ac3c597d1112
---

## Context

Part of t2584. This child shows **drop eligibility vs processing finished** on
every drop surface outside the sitrep TUI (gap G5), and makes the eligibility
wording one thing everywhere. Today `frozen_sitrep.describe` says "safe to
drop" even while triage or a review case is open, `h` waits up to 3 s for that
line before opening, the `k` confirms (`ait frozenagent`, monitor,
minimonitor) show no sitrep state, and the `F` fleet detail shows none. It
consumes `lib/frozen_processing.py` from t2584_1. The full design is in the
committed parent plan `aiplans/p2584_sitrep_guided_frozen_agent_workflow.md`
("t2584_3" and the post-phase). Read t2584_1's archived plan for the API that
landed.

Coordinate with **t2352**, which moves the badge pipeline in
`monitor_shared.py`, by sending it an `ait note`. This line is a separate
one-shot read at dialog open and does not use that pipeline.

## Shared presentation (all dialogs)

- The dialog opens at once. On drop confirms, Cancel is focused. The pending
  line reads `Processing: checking…`.
- A worker runs `asyncio.to_thread(frozen_processing.status…)` under
  `PROCESSING_LINE_TIMEOUT` (5 s) and fills in `drop_confirm_lines`
  (`ELIGIBILITY_TEXT`; finished or what is outstanding; the next action).
- A timeout or error → `Processing: unknown — <plain reason>`; never omitted
  silently.
- **Publication check** on the event loop, at delivery: one small registry
  read (`agent_sessions.load_safe().by_id`).
  - The current record's instance token must equal both the dialog-open token
    and the returned status's instance. A mismatch → "changed since this
    dialog opened".
  - The record must also be `frozen_sitrep.settled(current)`, since the token
    survives `restore_begin` / `lease_take`. Unsettled → the in-flight text.
  - A result after dismissal is dropped.
- The buttons, the harvest and the guarded drop never depend on the line.

## Key files to modify

- `.aitask-scripts/frozenagent/frozenagent_app.py`: `action_drop` and the
  local `ConfirmDialog`. Add a pending-line slot and focus Cancel initially.
  Import `frozen_processing` **lazily** inside the worker, so the stand-in
  still starts fast.
- `.aitask-scripts/monitor/monitor_shared.py` `FreezeConfirmDialog`: an
  optional `status_slot` and `focus_cancel` (drop only; freeze is unchanged).
- `.aitask-scripts/monitor/monitor_app.py` and `minimonitor_app.py`
  `_confirm_drop_frozen`: the badge beside the processing line; it wraps at 40
  columns.
- `.aitask-scripts/monitor/sitrep_close.py` (`h`): remove the pre-open
  `await asyncio.wait_for(describe_record…)` (around line 612) and the
  `Sitrep:` line. The harvest runs as before, the dialog opens at once, and
  the successful frozen path gets the async presentation.
- `.aitask-scripts/lib/frozen_sitrep.py`: retire `describe` /
  `describe_record` (`h` was the only consumer) and reword `describe_source`
  (the item details' `Frozen` line) to `ELIGIBILITY_TEXT`. No "safe to drop"
  may remain in code; the `drop ok, …` badges stay. **Gate** on that file's
  uncommitted edits by another session.
- `.aitask-scripts/monitor/frozen_fleet_dialog.py` `FrozenDetailModal`: a
  separate `status_loader` (the record id plus the census root, independent of
  `body_loader`) with its own worker, so taskless agents and missing task
  files still get the `Processing` field. An unknown root →
  `unknown(root_unresolved)`. The rows stay unchanged.
- `aidocs/framework/sitrep.md` "The monitor surface" (`k` / `h` / `F`, the
  wording rule).

## Post-phase (risk mitigation)

[drop_line_order_tests] Drive each dialog's worker with an Event-gated fake
`status`, using each dialog's **real** controls. No vacuous passes: assert
the fake was called.

- **Drop confirms**:
  - the result arrives before Drop;
  - Drop while pending → the drop is unchanged and the late result is
    dropped;
  - Cancel / Escape while pending → no raise;
  - Cancel stays focused.
- **HarvestResultDialog**:
  - it opens at once with a slow fake;
  - Confirm / Close behave as today;
  - dismissal while pending drops the late result.
- **FrozenDetailModal** (read-only: Enter / q / Escape close it):
  - close while pending → no late update;
  - the body and status workers finish in either order;
  - a taskless record still gets the field.
- **All four**:
  - an instance moved → "changed since this dialog opened";
  - **late publication**: hold a completed freeze-A result, re-freeze
    (instance B), release → never A's verdict;
  - hold a positive result, then `lease_take` (and, in a second case,
    `restore_begin`), then release → in-flight / unknown;
  - timeout and exception → an explicit unknown.

## Reference files

- `monitor/sitrep_close.py` (`HarvestResultDialog`, the run-identity checks);
- `monitor_shared.AgentMarksMixin._frozen_sitrep_state` (instance binding);
- `frozen_fleet_dialog.FrozenDetailModal._load_body` (worker pattern);
- the tests `tests/test_monitor_sitrep_harvest_close.py`,
  `tests/test_frozenagent_app.py`, `tests/test_frozen_fleet_dialog.py`,
  `tests/test_monitor_frozen_sitrep_badge.py`, `tests/test_frozen_sitrep.py`.

## Verification

- Extend the tests above:
  - replace the `describe` / "safe to drop" cases;
  - `h` opens with a slow status and never shows "safe to drop" beside an open
    triage;
  - a taskless agent and a missing task file in the fleet;
  - the frozenagent module does not import `frozen_processing` at startup;
  - the Drop button behaves the same with and without the line.
- `grep -rn 'safe to drop' .aitask-scripts` should be empty (except the
  minimonitor code comment).
- `bash tests/run_all_python_tests.sh --test-dir tests`.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-24T16:52:37Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-24T17:19:23Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-25T11:02:58Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-25T11:03:07Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:b2038a49a2450e46

> **✅ gate:risk_evaluated** run=2026-12-25T11:03:07Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2584_3/risk_evaluated_2026-12-25T11:03:07Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-25T11:05:15Z status=pass attempt=1 type=human
>
> Note: archival:arc_3fa2ac3c597d1112
