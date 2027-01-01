---
priority: medium
effort: high
depends: [2291_1]
issue_type: feature
status: Ready
labels: [tmp_cleanup, frozen_agents, monitor]
gates: [risk_evaluated]
anchor: 2291
created_at: 2027-01-01 12:42
updated_at: 2027-01-01 12:42
---

## Context

Part of t2291 (clear finished agent sessions' temporary folders). t2291_1 built the helper
that decides and deletes. This child adds the **automatic part, off by default**: cleanup when
a frozen agent is dropped, and a sweep every 6 hours from the monitors' maintenance pass.

User decisions: one per-user setting for all projects; the sweep only takes folders untouched
for 24 hours; confirming a drop also confirms the cleanup, but only if the dialog really showed
the folder. Cleanup never changes a drop's result. Turning the setting off stops a running
sweep before its next folder.

Facts from planning:

- The dialogs' existing `ProcessingLine` (`lib/frozen_drop_line.py`) is advisory: buttons
  never wait for it or read it. It proves nothing about what the user saw, so the cleanup line
  is a separate widget.
- Exactly four dialogs drop a frozen agent: monitor, minimonitor, frozen-agent viewer and
  sitrep. The fleet dialog's `ProcessingLine` is on a details view that never drops.
- Drops with no such dialog (`ait frozen drop` in a shell, the pick flow, killing a frozen
  pane) skip the cleanup and leave the folder to the sweep.
- `test_maintenance_pass.py` runs with the real `HOME`. With `AITASKS_TEST_MODE=1` and no test
  world the helper refuses to run, which keeps those tests away from real data.

The exact rules and the full test list are in
`aiplans/p2291/p2291_3_automatic_tmp_cleanup.md`.

**Shared files.** Check `git diff --quiet HEAD -- <file>` for each one before the first edit.
Related open tasks touch the same code: t2546 (bare drop of a live record), t1818 (confirm
dialog overflow at 40 columns), t2482, t2491 and t2492 (maintenance pass).

## Key Files to Modify

- `.aitask-scripts/lib/tmp_cleanup_line.py` (new): the dialog line that holds the approval.
- `.aitask-scripts/lib/agent_freeze.py`: `_parse_drop_args` (`--cleanup-report`),
  `drop_record`, `_drop_record_bound`, and the detached start next to `_spawn_context_sweep`.
- `.aitask-scripts/lib/maintenance_pass.py`: the third unit, `tmp`.
- `.aitask-scripts/frozenagent/frozenagent_app.py` (`action_drop`),
  `.aitask-scripts/monitor/monitor_shared.py` (`FreezeConfirmDialog`, `_drop_frozen`,
  `_drop_frozen_record`), `monitor_app.py` and `minimonitor_app.py` (`_confirm_drop_frozen`),
  `.aitask-scripts/sitrep_tui/sitrep_tui_actions.py` (`ConfirmDialog`, `_drop_flow`).
- The command `ait tmp-cleanup auto on|off|status`. `on` and `off` must not be reachable
  through an allow-listed read command.
- Their tests, `tests/test_tmp_cleanup_live.sh` (new), and the frozen-agent, monitor and
  minimonitor docs.

## Reference Files for Patterns

- `.aitask-scripts/lib/frozen_drop_line.py`: async worker and timeout in a dialog line.
- `.aitask-scripts/lib/agent_freeze.py`: `_capture_mismatch` (re-reading a record under its
  lease), `_spawn_harvest_detached` (detached `Popen`, `start_new_session=True`).
- `.aitask-scripts/lib/maintenance_pass.py`: `_run_marks`, `unit_base`, `unit_due`,
  `claims_dir`.
- `tests/test_frozen_close_live.sh`, `tests/lib/maintenance_live_driver.py`: private tmux
  server, scratch stores, stubbed helpers.
- `aidocs/framework/tui_conventions.md` and `tmux_gateway.md`.

## Implementation Plan

1. `settings.json` and the `auto` command. Only a literal `true` means on.
2. The cleanup line: starts as "Temp folder: checking…", makes a `drop` report bound to the
   record id and freeze instance, and shows one folder with path, task and size. It holds an
   approval only after those details are fully visible. No approval means a normal drop.
3. `drop … --cleanup-report <id>`: under the lease, before the kill, compare session id and
   freeze instance. A mismatch cancels only the cleanup.
4. After `DROPPED:`, start `remove --kind drop --report <id> --dropped <record-id>` detached.
5. The `tmp` unit: every 6 hours, one claim per user, before the long `sessions` unit. It makes
   and applies a `sweep` report. Add the new helper to the stub lists of the maintenance tests.
6. `log.jsonl`, with a size limit: evidence for every deleted folder, a reason for every one
   kept, and a note when a sweep stopped because the setting went off.

## Verification Steps

- `python3 -m pytest tests/test_tmp_cleanup.py tests/test_maintenance_pass.py
  tests/test_frozen_capture_bound_drop.py tests/test_monitor_frozen_drop_line.py
  tests/test_frozenagent_app.py tests/test_sitrep_tui_frozen_tab.py`
- `bash tests/test_tmp_cleanup_live.sh`, in a test world only: drops before and after the line
  appears and with the setting off, one full sweep, and one stopped halfway. The real setting
  and a removable folder in a second world stay unchanged.
- The dialogs still fit at 40x20.
- Never turn the real setting on to test: an open monitor would sweep real folders.
