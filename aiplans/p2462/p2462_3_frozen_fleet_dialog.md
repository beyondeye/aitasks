---
Task: t2462_3_frozen_fleet_dialog.md
Parent Task: aitasks/t2462_frozen_viewers_open_close_dialog.md
Sibling Tasks: aitasks/t2462/t2462_1_*.md, aitasks/t2462/t2462_2_*.md, aitasks/t2462/t2462_4_*.md
Archived Sibling Plans: aiplans/archived/p2462/p2462_*_*.md
Base branch: main
Output branch: main
---

# t2462_3 — frozen fleet dialog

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

## Design decisions

### 5. Census (`agent_reopen.py`), for F only

There are no companion fields.

```
census --root <path> | --all-roots
CENSUS_ROOT:<state>|<name>|<open>|<exited>|<closed>|<stranded>|<survivor>|<errors>|<root>
CENSUS:<id>|<kind>|<pane>|<window>|<task_id>|<frozen_at>|<root>
CENSUS_ERROR:<id>|<reason>|<root>
CENSUS_COUNT:<n>
```

- It is built on `_classified(None)` and `root_states()`, with one store read
  and one claims listing.
- `kind` is `open`, `exited`, `stranded`, `gone` or `survivor`. It is
  `classify_record`'s kind, refined: `tracked` with `claim.dead` →
  **`exited`**, other `tracked` → `open`. Survivor is still decided first,
  inside `classify_record`. The kind is claim-based, so a stale `pane_id`
  with no viewer reads `gone`.
- `<pane>` is the tracked claim's pane for `open` / `exited` records and `-`
  otherwise. F passes it as `--expect-pane`.
- The root is the last field and verbatim; text goes through `_field()`.
- Factor the grouping and `root_unprintable` handling shared with
  `gone_all_roots` into one helper.

### 6. One root-eligibility rule

`root_actionable(state, root, current_root) := state == "ok" or
canonical(root) == canonical(current_root)`. This is the
`ide_frozen_offer.sh` `_ide_frozen_actionable` rule. It is the only predicate
used to render, toggle and dispatch.

### 7. Dispatch and titles

- Dispatch is one `run-shell -b` per action, with the per-id commands joined by
  ` ; ` and each `shlex.join`ed.
- Open: `reopen <id>`, plus `--session <followed session>` for the current
  root only; other roots open in their own session. An exited viewer is
  respawned in place (decision 1b).
- Close: `close <id> --expect-pane <census pane>`.
- Titles are resolved in the TUI with `TaskInfoCache`.

## Child 3 — t2462_3 the `F` dialog (monitor + minimonitor)

Files:
- new `monitor/frozen_fleet_dialog.py`
- `monitor_shared.py`
- `monitor_app.py`
- `minimonitor_app.py`
- `minimonitor_keys.py`
- `lib/shortcut_scopes.py` (if the drift guard requires it)
- tests

1. **Pure layer:**
   - `parse_census`;
   - `root_actionable`;
   - `record_selectable` (actionable root, not a survivor);
   - `plan_dispatch(selection, action, *, current_root, session) -> (argvs,
     skipped)`, which re-checks `record_selectable`:
     - **open**: `reopen <id>` for `gone`, `stranded` **and `exited`**
       records (an exited one restarts in place), plus `--session` only for
       the current root;
     - **close**: `close <id> --expect-pane <pane>` for `open` and `exited`
       records;
     - **immediate** skip reasons: `already open`, `already closed`,
       `stranded — open adopts it`, `root not actionable`, `survivor`;
   - `expected_kind(action)`: open waits on `open`, close on `gone`.
2. **`FrozenFleetModal(GuardedModalScreen)`, with its own `DEFAULT_CSS`.**
   - **Rows:** mark-glyph rows (the `_RejectedRow` pattern, `mark_markup`),
     always expanded. Rendering and toggling use the same predicates.
     - Root row, line 1: `☐ <name>`. Line 2: `<n> open · <e> exited ·
       <m> closed`, or `<state> — not selectable`.
     - Record row, line 1: `  ☐ t<id> <title…>`. Line 2:
       `<open|exited|closed|stranded|survivor> · <window> · <MM-DD HH:MMZ>`
       (`_short_frozen_stamp`).
     - Clip with `_clip`. Width follows `FreezeConfirmDialog`, plus an
       `xnarrow` class.
   - **Keys:**
     - space: toggle;
     - `a`: all / none;
     - `o`: open selected;
     - `c`: close selected;
     - `r`: re-read;
     - `escape` / `q`: dismiss.

     A docked help line wraps in xnarrow.
3. **Mixin, in `AgentMarksMixin`:**
   - `action_frozen_fleet` runs a census worker (read-only subprocess via
     `_run_frozen_cmd`) and resolves titles off the UI thread, then pushes the
     modal.
   - Close asks for confirmation (`FreezeConfirmDialog(confirm_label="Close")`)
     with the count, and warns when this TUI's own window is among the
     targets.
   - Dispatch goes through `_run_frozen_detached_batch` (`run-shell -b -t
     <session scope>`).
   - `_poll_census_outcome` runs until every target has moved, or until the
     grace (`_FROZEN_DROP_GRACE + 2s × n`, capped at 60s) runs out. It reports
     per root, including the immediate skips and the targets "not yet moved".
     A second dispatch while one is polling is refused.
4. **Bindings:**
   - `Binding("F", "frozen_fleet", "Frozen")` in both apps; `show=False` in the
     minimonitor.
   - `minimonitor_keys.py`: a `HintSeg` on the freeze line (≤ 38 cells) and a
     `KEY_HELP` entry.
5. **Tests:**
   - `parse_census` and `plan_dispatch`:
     - an unregistered current root is selectable and dispatched, with
       `--session`;
     - a non-ok foreign root is neither;
     - a survivor is neither;
     - a stranded record under close gets the immediate reason;
     - **an exited record** is shown as `exited` (not open), is dispatched
       for open (`reopen <id>`), and is dispatched for close with its pane as
       `--expect-pane`;
     - a root with spaces is quoted.
   - The modal at 40 and 80 columns: no clipped border, and rendering agrees
     with `plan_dispatch`.
   - Mixin: the argv and the poll messages.
   - Key dispatch in both apps.
   - Parity lists:
     - `test_monitor_frozen_filter.py`
     - `test_shortcut_overrides_survive.py`
     - `test_minimonitor_key_hints_modes.py`
     - `test_minimonitor_top_chrome_render.py`
     - `test_minimonitor_concern_action.py:3548`
     - `test_shortcuts_registry_coverage.sh`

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
- A new modal plus a mixin action in the shared `AgentMarksMixin`; parity lists must all be updated · severity: low · → mitigation: none (parity tests enumerate every list)

### Goal-achievement risk: medium
- The dialog has to fit about 36 usable columns in the minimonitor · severity: medium · → mitigation: none (width tests at 40 and 80 columns, and the manual sibling)
- Opening relies on `maybe_spawn_minimonitor`'s normal policy, so `auto_spawn: false` opens a viewer with no minimonitor (intended, documented) · severity: low · → mitigation: none
- Outcome polling after a detached batch can exceed the grace on a slow multi-root open · severity: low · → mitigation: none (the grace scales; the message says "not yet moved")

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
