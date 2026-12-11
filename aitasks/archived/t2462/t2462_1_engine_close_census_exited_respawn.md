---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: high
depends: []
issue_type: feature
status: Done
labels: [frozen_agents, minimonitor, tmux]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2462
implemented_with: claudecode/opus5_5
created_at: 2026-12-09 12:54
updated_at: 2026-12-11 14:57
completed_at: 2026-12-11 14:57
---

## Context

This is the first child of t2462 (open and close frozen-agent viewers per repository; `q` closes a viewer). It builds the engine verbs that the viewer `q` (t2462_2) and the `F` dialog (t2462_3) dispatch through `aitask_frozen.sh`. The full design is in the parent plan `aiplans/p2462_frozen_viewers_open_close_dialog.md`: decisions 1, 1b, 1c, 2, 5, 6 and the viewer lifecycle table. Read it first, together with this child's plan `aiplans/p2462/p2462_1_*.md`.

What the code does today:
- The only per-agent way to remove a viewer is `drop`, which deletes the record.
- `q` in a viewer leaves a dead pane (`remain-on-exit`), and reconcile respawns it (`agent_freeze._reconcile_frozen` → `_respawn_standin`).
- `kill-pane` fires no `pane-died`, so a close has to remove the associated minimonitor explicitly.

## Key files

- `.aitask-scripts/lib/agent_freeze.py`:
  - new `close_record(id, *, expect_pane)` and `close_root`, next to `drop_record` (:1650);
  - extract `_standin_preflight` from drop's read-only steps (:1742-1768);
  - move `_other_real_agents` (:1513) to frozen_ops;
  - `_respawn_standin(..., *, require_dead)` (:1191). Only `_reconcile_frozen` (:1281) passes True. Freezing (:1263), the restoring abort / session-mismatch rollback (:1352) and aborting (:1446) keep today's behaviour;
  - `pause_at("reconcile_pre_lease")` before the lease in `_reconcile_frozen`;
  - CLI `main` (:1996).
- `.aitask-scripts/lib/agent_frozen_ops.py`:
  - `respawn_if_stamped` (:935): `require_dead` adds `#{pane_dead}` to the `if-shell -F` guard and to the after-read. In that mode it returns the new reasons `pane-live` and `unknown`, and `pane-gone` only on verified absence;
  - new `respawn_standin_in_place(pane_id, record_id, nonce, *, require_dead)` with the outcomes `respawned` / `pane_live` / `pane_gone` / `respawn_failed` / `unknown` / `store_failed` / `bad_command`. On `unknown`: no write, location kept, `lease-release`;
  - new `window_snapshot(anchor, *, expect_stamp)` and `close_minimonitor(snap, *, exclude)`: managed minimonitor only, with guarded `kill-pane` on `#{pid}`, `#{window_id}`, `#{window_panes}`, `#{pane_pid}`, `#{pane_start_command}` and the marker;
  - `other_real_agents`.
- `.aitask-scripts/lib/agent_reopen.py`:
  - `reopen_one` (:704): a `tracked` record whose `claim.dead` is set is respawned in place under the lease, with re-classification. The companion is spawned and `REOPENED` reported only on `respawned`;
  - new `census --root | --all-roots`, with the kinds `open` / `exited` / `stranded` / `gone` / `survivor` and the `<pane>` field.
- `.aitask-scripts/aitask_frozen.sh`: the `close` and `census` routes, and the header.
- Tests:
  - `tests/test_agent_freeze.py`, `tests/test_agent_frozen_ops.py`, `tests/test_agent_reopen.py`, `tests/test_frozen_dry_run_wrapper.sh`;
  - new `tests/test_frozen_close_live.sh`.

## Reference patterns

- drop's lease / probe / `kill_if_stamped` / `kill_bound_helpers` sequence.
- `frozen_ops.pause_at` (SIGSTOP seam, `AITASKS_FROZEN_PAUSE_AT`).
- `make_fail_at`.
- `monitor_core.classify_window_panes` / `count_other_real_agents`.
- `lib/monitor_marker.parse_monitor_marker`.
- `agent_launch_utils._COMPANION_START_COMMAND` / `maybe_spawn_minimonitor`.
- `ide_frozen_offer.sh` root rules.
- `gone_all_roots` / `_field()` wire rules.

## Pre-phase (risk mitigation: characterize_drop_kill_sequence)

Before touching `agent_freeze.py`, pin drop's full ordered fake-tmux and fake-store call sequence (`test_drop_call_sequence_is_pinned` in `DropVerbTests`, if none exists). It must be identical after the extraction.

## Verification

- `python3 -m pytest tests/test_agent_freeze.py tests/test_agent_reopen.py tests/test_agent_frozen_ops.py`, including `ReconcileTableTests` and `ReconcileRestoringTests` unchanged, plus the new rows.
- `bash tests/test_frozen_dry_run_wrapper.sh`
- `bash tests/test_frozen_close_live.sh`
- Re-run `bash tests/test_frozen_reopen_live.sh` and `bash tests/test_freeze_engine_live.sh`.
- `bash tests/test_no_raw_tmux.sh`
- `shellcheck .aitask-scripts/aitask_frozen.sh`

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-11T09:48:59Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-11T12:56:28Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-11T12:57:42Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:48867b8197a49315

> **✅ gate:risk_evaluated** run=2026-12-11T12:57:42Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2462_1/risk_evaluated_2026-12-11T12:57:42Z-risk_evaluated-a1.log`
