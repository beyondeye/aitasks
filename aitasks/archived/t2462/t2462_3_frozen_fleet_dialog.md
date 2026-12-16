---
priority: medium
risk_code_health: low
risk_goal_achievement: medium
effort: high
depends: [t2462_2]
issue_type: feature
status: Done
labels: [frozen_agents, minimonitor, monitor, ui]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2462
implemented_with: claudecode/opus5_5
created_at: 2026-12-09 12:55
updated_at: 2026-12-16 12:56
completed_at: 2026-12-16 12:56
---

## Context

This is the third child of t2462. It adds the `F` dialog to monitor and minimonitor. The dialog lists frozen records grouped by repository with their viewer state (open / exited / closed / stranded / survivor), and opens or closes the viewers of selected roots or records. It reads `aitask_frozen.sh census --all-roots` and dispatches `reopen <id>` / `close <id> --expect-pane <pane>`, the engine verbs from t2462_1. The records are never deleted. There are no companion actions: opening starts the minimonitor through the normal launch path, and closing removes it. Design: decisions 5, 6 and 7 in the parent plan `aiplans/p2462_frozen_viewers_open_close_dialog.md`, and this child's plan `aiplans/p2462/p2462_3_*.md`.

## Key files

- New `.aitask-scripts/monitor/frozen_fleet_dialog.py`:
  - pure functions `parse_census`, `root_actionable`, `record_selectable`, `plan_dispatch`, `expected_kind`;
  - `FrozenFleetModal(GuardedModalScreen)`.
- `.aitask-scripts/monitor/monitor_shared.py` (`AgentMarksMixin`):
  - `action_frozen_fleet`, a census worker;
  - close confirmation through `FreezeConfirmDialog`;
  - `_run_frozen_detached_batch`;
  - `_poll_census_outcome`.
- `monitor_app.py` and `minimonitor_app.py`: `Binding("F", "frozen_fleet", "Frozen")` (`show=False` in the minimonitor).
- `minimonitor_keys.py`: a `HintSeg` on the freeze line (≤ 38 cells) and a `KEY_HELP` entry.
- `lib/shortcut_scopes.py`, if the drift guard requires it.

## Rules

- One root predicate: `root_actionable = state == "ok" or canonical(root) == canonical(current_root)` (the `ide_frozen_offer.sh` rule).
- Open passes `--session <followed session>` only for the current root.
- Open applies to `gone`, `stranded` and `exited` records. Close applies to `open` and `exited` records, passing the census `<pane>` as `--expect-pane`.
- Survivors and non-actionable roots are never selectable.
- Rows use mark glyphs (the `_RejectedRow` pattern), clipped with `_clip`, and must fit 40 columns.
- Keys: space, `a`, `o`, `c`, `r`, escape / `q`.
- Dispatch is one `run-shell -b`. The outcome poll uses a grace that scales with the target count and is capped at 60 s.

## Verification

- Unit tests for `parse_census` / `plan_dispatch`.
- The modal at 40 and 80 columns.
- Mixin argv and poll messages.
- Key dispatch in both apps.
- Parity lists:
  - `test_monitor_frozen_filter.py`
  - `test_shortcut_overrides_survive.py`
  - `test_minimonitor_key_hints_modes.py`
  - `test_minimonitor_top_chrome_render.py`
  - `test_minimonitor_concern_action.py`
  - `bash tests/test_shortcuts_registry_coverage.sh`

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-16T08:05:49Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-16T10:53:12Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-16T10:56:11Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:aa8e9e69475abb3e

> **✅ gate:risk_evaluated** run=2026-12-16T10:56:11Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2462_3/risk_evaluated_2026-12-16T10:56:11Z-risk_evaluated-a1.log`
