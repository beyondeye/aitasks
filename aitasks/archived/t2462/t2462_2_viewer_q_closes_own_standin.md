---
priority: medium
risk_code_health: low
risk_goal_achievement: medium
effort: medium
depends: [t2462_1]
issue_type: feature
status: Done
labels: [frozen_agents, tmux]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2462
implemented_with: claudecode/opus5_5
created_at: 2026-12-09 12:55
updated_at: 2026-12-15 10:06
completed_at: 2026-12-15 10:06
---

## Context

This is the second child of t2462. Today, `q` in a frozen-agent viewer (`ait frozenagent --record <id>`) leaves a dead pane (`remain-on-exit`), and a monitor's reconcile resurrects it within one maintenance interval, so quitting a viewer never sticks. The user decided that `q` in the record's **own** stand-in **closes** the viewer through the engine verb `close` from t2462_1. That removes the viewer and its associated minimonitor and keeps the record `frozen`. Design: decisions 3 and 4 in the parent plan `aiplans/p2462_frozen_viewers_open_close_dialog.md`, and this child's plan `aiplans/p2462/p2462_2_*.md`.

## Key files

- `.aitask-scripts/frozenagent/frozenagent_app.py`:
  - `action_quit` override (the action id stays `quit`);
  - `_own_standin_pane()`;
  - `_poll_close`;
  - `check_action` pending tuple;
  - `_run_frozen` (:990, `run-shell -b`);
  - `_TMUX` (:87).
- `.aitask-scripts/lib/agent_sessions.py`: new `read_record_strict` (uses `load()`, never `load_safe`) and pure `close_verdict`, next to `drop_verdict` (:1847).
- `tests/test_frozenagent_app.py`, plus a live case in `tests/test_frozen_close_live.sh` or `tests/test_frozenagent_standin_stamp.sh`.

## `q` decision table, evaluated at `q` time with no caching

| Evidence | `q` does |
|---|---|
| `--record`, `$TMUX_PANE`'s `@aitask_frozen` equals the id, the strict read is ok, state `frozen` and `pane_id == $TMUX_PANE` | `run-shell -b <frozen.sh> close <id> --expect-pane $TMUX_PANE`, the pending guard, and a poll |
| the stamp equals the id, but the strict read is unreadable | stays open: "could not read the session store — not closing" |
| the stamp read failed (tmux unreachable) | stays open |
| the stamp equals the id, but the state is not `frozen` | stays open: "a restore is in progress" |
| the record does not track this pane, or the record is missing | plain quit |
| no stamp, list mode, or a list-opened record | plain quit |

- The in-flight notice names no exit key.
- **Ctrl+C is unchanged**: it stays the copy shortcut (`copy_or_quit_hint`).
- `close_verdict` order:
  1. unreadable: keep polling, then "unknown";
  2. missing;
  3. not frozen ("restore took over");
  4. a live lease: keep polling;
  5. `pane_id == ""`: closed;
  6. pane gone, location not recorded;
  7. pane unknown;
  8. close did not complete.

## Verification

- `python3 -m pytest tests/test_frozenagent_app.py`. Every row of the table is covered, plus a mid-poll unreadable store, a concurrent restore, and `FooterCopyKeysTests` unchanged.
- Live: `send-keys q` in a real viewer removes the viewer and its minimonitor; the record is `frozen` with an empty `pane_id`; reconcile does not resurrect it; reopen brings it back.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-15T07:09:45Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-15T07:58:35Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-15T08:06:48Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:0cc74f7beb33d1bb

> **✅ gate:risk_evaluated** run=2026-12-15T08:06:48Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2462_2/risk_evaluated_2026-12-15T08:06:48Z-risk_evaluated-a1.log`
