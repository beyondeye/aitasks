---
Task: t2462_4_docs_frozen_viewer_lifecycle.md
Parent Task: aitasks/t2462_frozen_viewers_open_close_dialog.md
Sibling Tasks: aitasks/t2462/t2462_1_*.md, aitasks/t2462/t2462_2_*.md, aitasks/t2462/t2462_3_*.md
Archived Sibling Plans: aiplans/archived/p2462/p2462_*_*.md
Base branch: main
Output branch: main
---

# t2462_4 — docs frozen viewer lifecycle

This plan is extracted from the approved parent plan `aiplans/p2462_frozen_viewers_open_close_dialog.md`, which was reviewed through eight rounds of concerns; its "Review concerns" table is reproduced at the end. The design decisions below are binding. Line numbers were measured on 2026-12-09 and may have drifted; re-locate them by symbol name.

## Viewer lifecycle (the contract every child implements)

| Event | Viewer pane | Its minimonitor | Record |
|---|---|---|---|
| **Open**: `reopen <id>` from F or `ait ide` | Fresh window, or an adopted stranded viewer (existing `_fresh` / `_adopt`) | Started by `agent_restore._spawn_companion` → `maybe_spawn_minimonitor`. This is the normal launch path: it honours `tmux.minimonitor.auto_spawn` and the occupancy and lock gates, and arms the viewer pane's `pane-died` cleanup hook (`attach_companion_cleanup_hook`) | `frozen`, location set (`standin-respawned`) |
| **Close**: `close <id>` from F, or `q` in the stand-in | Stamp-guarded `kill-pane` | Guarded kill of the window's managed minimonitor when no other real occupant remains. The window goes with its last pane | `frozen`, location cleared, lease released |
| **Viewer process dies** (crash, or killed from outside; there is no key for this — Ctrl+C is the copy shortcut, `copy_or_quit_hint`, and stays so) | Dead pane (`remain-on-exit`), still stamped | Kept: `aitask_companion_cleanup.sh` abstains for a dying frozen pane by design | `frozen`. The census reports **`exited`** right away. F's *Open* restarts it in place at once; otherwise a monitor's reconcile respawns it within one maintenance interval |
| **Drop** (`k`) | Killed | Goes with the window (existing drop) | Deleted |

`kill-pane` fires no `pane-died`, so close cannot rely on the hook. It removes
the minimonitor explicitly. The hook still covers every exit that does fire
it.

## Child 4 — t2462_4 docs

Current-state prose only:
- **`tuis/frozenagent/how-to.md` and `tuis/frozenagent/reference.md`:**
  - `q` in the record's own stand-in closes the viewer and its minimonitor
    and keeps the record;
  - `q` elsewhere quits: list mode, a list-opened record, or a stray viewer
    the record does not track;
  - Ctrl+C stays the copy shortcut;
  - if the viewer process dies, F shows `exited` and *Open* restarts it in
    place; otherwise reconcile restores it.
- **`tuis/minimonitor/{how-to,reference}.md` and
  `tuis/monitor/{how-to,reference}.md`:**
  - the `F` dialog: its rows, keys and session rule;
  - which roots are selectable;
  - opening starts the minimonitor through the normal launch path, so
    `auto_spawn: false` means none;
  - closing removes it unless another agent shares the window.
- **`workflows/freeze-and-restore-agents.md`:** the lifecycle table
  (open / close / q / viewer process dies / drop).

Run `cd website && python3 check_links.py --build`, and keep the `KEY_HELP`
citations in step with the anchors.

## Verification (whole parent, for context)

- Unit tests:
  - `python3 -m pytest tests/test_agent_freeze.py tests/test_agent_reopen.py
    tests/test_agent_frozen_ops.py tests/test_frozenagent_app.py
    tests/test_monitor_frozen_filter.py
    tests/test_minimonitor_key_hints_modes.py
    tests/test_minimonitor_top_chrome_render.py
    tests/test_shortcut_overrides_survive.py`, plus the dialog tests;
  - `bash tests/test_shortcuts_registry_coverage.sh`.
- Shell and live:
  - `bash tests/test_frozen_dry_run_wrapper.sh`;
  - `bash tests/test_frozen_close_live.sh`;
  - re-run `bash tests/test_frozen_reopen_live.sh`,
    `bash tests/test_freeze_engine_live.sh` and
    `bash tests/test_frozenagent_standin_stamp.sh`;
  - `bash tests/test_no_raw_tmux.sh`;
  - `shellcheck .aitask-scripts/aitask_frozen.sh`.
- Docs: `python3 website/check_links.py --build`.
- Manual check, by the manual-verification sibling:
  1. freeze agents in two repos;
  2. open `F` in the minimonitor at 40 columns; close one repo's viewers and
     see the windows and minimonitors go and the records stay;
  3. open them again and see them land with their minimonitors in the right
     sessions;
  4. press `q` in a stand-in: it closes, and is still closed 10+ minutes
     later;
  5. `kill -KILL` a stand-in's process from another shell: F shows it
     `exited`, and Open restarts it in place with one minimonitor;
  6. press Ctrl+C with a selection in a viewer: it copies, and does not
     exit.

## Step 9 (Post-Implementation)

Follow the normal Step 9: review, commit, archival, and merge to main (current branch, no worktree). The parent archives when the last child is archived.

## Risk

### Code-health risk: low
- Docs only · severity: low · → mitigation: none

### Goal-achievement risk: low
- Docs could drift from the implemented key bindings · severity: low · → mitigation: none (written after t2462_1-3 land; `check_links.py --build`)

## Review concerns: what carries over after the rescope

| Concern | Status |
|---|---|
| Window collapse / companion identity / occupant count / minimonitor process type | Kept, for close's associated-minimonitor cleanup (decision 2). |
| Close after partial failure | Kept (decision 1, step 5; Child 1 tests). |
| Viewer outcome evidence / poll always runs | Kept, now for `q` (decisions 3-4, Child 2). |
| Current-root eligibility | Kept (decision 6). |
| Dead viewer census (round 5) | The census kind `exited` (tracked + `claim.dead`), with survivor still decided first. Open on an exited viewer respawns it in place under the lease, with a re-classification, through the core shared with reconcile. Tested before any reconcile, in unit and live tests. |
| Quit target pane (round 5) | `q` sends `close <id> --expect-pane $TMUX_PANE` only when the stamp matches and a strict read shows that the record tracks this pane. The engine re-validates `rec.pane_id == expected` under the lease before any kill. F passes the census pane the same way. A stamped but untracked pane is tested in both the engine and the viewer. |
| Ctrl+C shortcut (round 5) | Ctrl+C stays `copy_or_quit_hint`, and every "hard exit" claim is removed. Crash recovery is tested by an external `kill -KILL` in an isolated tmux. |
| Stale recovery snapshot (round 6) | `respawn_if_stamped(require_dead=True)` puts `#{pane_dead}` in the same guarded dispatch, before the ready-mark clear and the respawn. The new `pane-live` miss leads reconcile to `KEEP|pane_live` with no write. Tested in unit (old observation, then a live pane at the pause) and live (paused reconcile, then F restart) (decision 1c). |
| Restore rollback regression (round 8) | Confirmed: `_respawn_standin` is also called from `_reconcile_freezing`, `_reconcile_restoring` (session-mismatch rollback over a live restore process) and `_reconcile_aborting`. `require_dead` is now a keyword with no default, True only for frozen-viewer recovery (reconcile and reopen). The other three callers keep today's dispatch byte-for-byte. Covered by `ReconcileRestoringTests` unchanged, new live-pane rollback rows, and a call-site pin. |
| Unknown tmux outcome (round 7) | In `require_dead` mode, `pane-gone` means verified absence only. A failed pre-read, or a failed or unparseable after-read following the dispatch, returns `unknown`. The core then keeps the location, writes nothing and releases the lease. Reconcile reports `RECONCILE_FAILED|outcome unknown`, and reopen reports `REOPEN_FAILED`. Tested: an unreadable after-read after the dispatch leaves the location in place (decision 1c, Child 1 tests). |
| Restart race live test (round 7) | A new `pause_at("reconcile_pre_lease")` sits between the dead-pane observation and the lease. The live test pauses there, lets `reopen` finish, resumes reconcile, and asserts that the viewer pid and stored pane are unchanged. A unit row covers the same ordering. |
| Restart outcome contract (round 6) | The core returns distinct outcomes. Reopen spawns the companion and reports `REOPENED` only on `respawned` (verified respawn plus store write). Pane disappearing after classification is tested (decision 1b table). |
| Quit when check fails (round 6) | A confirmed stamp with an unreadable store, an unreachable tmux, or a non-frozen state keeps the viewer open with the reason. The in-flight hint names no exit key. Tested (decision 3 table, Child 2). |
| Explicit companion spawn, companion spawn eligibility, hand-started process control | Removed by the user's rescope. Opening uses the normal launch path; F has no companion actions; hand-started minimonitors are never touched. |
