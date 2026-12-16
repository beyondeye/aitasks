---
priority: medium
risk_code_health: medium
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [frozen_agents, tmux]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2462
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-11 14:57
updated_at: 2026-12-16 12:50
completed_at: 2026-12-16 12:50
---

## Origin

Spawned from t2462_1 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/agent_freeze.py:1703` (`drop_record`) — when a frozen viewer's window is the server's **last** one, `drop` loses its record write. The viewer dispatches drop detached (`run-shell -b`), the job runs `kill-window`, tmux's `exit-empty` shuts the server down, and the job dies (or finds no server to answer) before the store write `drop`. The record survives with a stale location.
- `.aitask-scripts/frozenagent/frozenagent_app.py:1220` (`_poll_drop`) and `.aitask-scripts/monitor/monitor_shared.py:1499` (`_poll_frozen_outcome`) — both read `agent_sessions.drop_verdict` through `SessionsView` (`load_safe`), so an **unreadable** store reads as "dropped" (the record is absent from an empty view). A poll can report success for a drop that never happened.

## Diagnostic context

t2462_1 added `close` and hit the identical last-window shape on tmux 3.8 (user report, round 12). The fix there is a short-lived keepalive session scoped to the close:

- `agent_frozen_ops.keepalive_needed(target, include_target=...)`: one strict whole-server `list-panes -a` in the native `bound_helper_sweep_format`. True iff every pane on the server is in the removal set (the target plus its bound helpers). `None` on any malformed listing. Identical rows from linked windows are deduped by pane id.
- `agent_frozen_ops.keepalive_start(record_id, nonce)` / `keepalive_stop(keep)`: a detached `_ait_close_<rid>_<nonce8>` session, created in ONE `;` command queue together with its local `destroy-unattached off` / `remain-on-exit off`, marker and bounce hook (`tmux_exec.session_bounce_hook`). It is read back by `$ID` / `%P`, and stopped by a token-guarded `kill-session` as the very last action, after the store write. It is self-limiting (`sleep 120`).
- Live proof: `tests/test_frozen_close_live.sh` case 9 runs `q`'s exact `run-shell -b` command in the server's last window, with a deterministic pre-fix control (`AITASKS_CLOSE_NO_KEEPALIVE=1`).

drop removes a **window** (`kill-window`) instead of panes, so its removal set is every pane of the viewer's window plus the bound helpers.

## Suggested fix

1. drop: compute `keepalive_needed` over drop's removal set before the `kill-window` dispatch, wrap the kill, the helper sweep and the `drop` write in `keepalive_start` / `finally: keepalive_stop`, and add a live case mirroring close's case 9 (with its control).
2. Poll verdicts: read through `read_record_strict` (or an equivalent strict read) so an unreadable store is "unknown / keep polling", never "dropped".

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2462_3** id=2026-12-16T08:11:26Z.6535ced05bc4009d048f59b0 from=t2462_3 from_verified=yes at=2026-12-16T08:11:26Z base=f7f06a2a43b9d0ba7bfaed5210959acd5d28540f base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2462_3 (F frozen fleet dialog), working in the same checkout right now.
> | 
> | Two files you are editing also carry my uncommitted t2462_3 hunks:
> | - .aitask-scripts/lib/agent_sessions.py: new read_records_strict(); read_record_strict() now delegates to it (same contract).
> | - .aitask-scripts/monitor/monitor_shared.py: short_frozen_stamp(), _frozen_detached_batch_args() / _run_frozen_detached_batch(), and the F dialog mixin methods (in progress).
> | 
> | Our hunks are disjoint (yours: _parse hardening, drop_verdict status=, the strict drop poll). Please stage only your own hunks in those two files (a patch-limited `git apply --cached`, not `git add <file>`). I will do the same for mine. Observed at working-tree state on 2026-12-16; this goes stale as soon as either of us commits.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-15T10:39:33Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-16T10:50:42Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:2bf6460cac036ea6

> **✅ gate:risk_evaluated** run=2026-12-16T10:50:42Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2495/risk_evaluated_2026-12-16T10:50:42Z-risk_evaluated-a1.log`
