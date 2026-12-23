---
Task: t2524_4_minimonitor_plain_words_key.md
Parent Task: aitasks/t2524_cached_plain_words_task_description.md
Sibling Tasks: aitasks/t2524/t2524_5_*.md
Archived Sibling Plans: aiplans/archived/p2524/p2524_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_6 @ 2026-12-22 19:04
---

# Plan — t2524_4: minimonitor key `w` for the saved plain-words description

## Context

The shadow's `>t` description of a task is saved per task (t2524_1, t2524_2)
and already shown in the board and trails (t2524_3). In the minimonitor, the
pane beside the agent, there is still no way to read it without scrolling the
shadow pane. This child adds `w`, which opens the followed agent's saved
description with its out-of-date mark.

Verified against the current tree:

- `w` is free in `ait minimonitor` and `ait monitor`.
- The store's shared wording exists (`display_entry`, `STATE_LABELS`,
  `REFRESH_HINT`, `READ_ERROR_HINT`) and covers every reason code named in the
  two sibling notes. No new per-reason wording is needed.
- The manual-verification sibling already exists (t2524_5), so none is offered.

## Changes from the earlier plan

- **The hint label is `gist`, not `words`.** Measured on the real app: any
  placement of `w:words` takes the band at 15x30 from 28 to **33** rows
  (budget 29), because it overflows, gains a scrollbar and re-wraps.
  `c:concerns p:pick w:gist` with **single** spaces costs nothing there:

  | width | 15 | 18 | 22 | 40 |
  |---|---|---|---|---|
  | now | 28 | 24 | 20 | 10 |
  | with `w:gist` | 28 | 24 | 21 | 10 |

- **A task that is no longer active gets its own message.** Archival prunes
  the entry, but the agent's window often stays open afterwards. "Open a shadow
  and type `>t`" would then fail, since the store refuses archived tasks. A
  record left by a failed prune is not shown either, as on the board.
- **Dialog layout follows `KeyHelpModal`**, not `HarvestResultDialog`: full
  height, scrolling body, fixed footer. The help line then stays visible at any
  size down to 24 columns.
- **The task id comes from the pane's current window name**, not from
  `_task_cache.get_task_id_for_pane`. That cache is keyed by pane id for the
  pane's lifetime, so a pane renamed from `agent-pick-41` to `agent-pick-42` or
  `agent-raw-1` would still answer 41 (`pane_still_holds_task` documents this).
- **`e` and `E` use the same current-window id.** Both pass the cached id to the
  shadow command and to the spawned shadow, so following the dialog's refresh
  hint after a rename would regenerate the *previous* task's description. The
  fix is local to these two actions; the shared cache is unchanged.
- **The project root is strict.** `_root_for_snap`, which the task named, falls
  back to `_project_root` when the session has no mapping, so a missed discovery
  could show this project's task of the same number. `_strict_root_for_snap`
  answers `None` instead, and `w` declines. There is no "own session" exception:
  the followed pane is always in the minimonitor's own session, so an exception
  would restore the fallback. A local session is mapped by discovery like any
  other, so normal use is unaffected.
- **The refresh hint names the key actually bound.** `REFRESH_HINT` hardcodes
  `e`, which is wrong for a user who rebound the shadow key.

## Files to change

- `.aitask-scripts/lib/plain_words_store.py`
- `.aitask-scripts/monitor/plain_words_dialog.py` (new)
- `.aitask-scripts/monitor/minimonitor_app.py`
- `.aitask-scripts/monitor/minimonitor_keys.py`
- `tests/test_minimonitor_plain_words.py` (new)
- `tests/test_minimonitor_shadow_pick.py`
- `website/content/docs/tuis/minimonitor/reference.md`
- `website/content/docs/tuis/minimonitor/how-to.md`
- `website/content/docs/tuis/minimonitor/_index.md`
- `aidocs/framework/plain_words_store.md`

## Shared file: check before the first edit

`minimonitor_app.py` currently holds two uncommitted hunks from another session
(t2352: the snapshot client call near line 2341 and the badge kick near 2527).
They do not overlap this task's edits. Before editing, re-read `git diff` on
every file listed above:

- t2352 has landed → proceed normally;
- its hunks are still there → ask the user whether to wait or to go on. Going on
  means committing only this task's hunks, and testing that exact content in a
  separate checkout first, because t2352's hunks depend on its other files.

## Implementation

1. **`lib/plain_words_store.py`**
   - `refresh_hint(shadow_key="e")` returns today's sentence with that key;
     `REFRESH_HINT = refresh_hint()` stays for the board and trails.
   - `display_entry(entry, *, shadow_key="e")` uses it. The reason wording and
     `READ_ERROR_HINT` are untouched, and existing callers are unchanged.

2. **`monitor/plain_words_dialog.py`**
   - `lookup_plain_words(root, task_id, shadow_key) -> (display, active)`: runs
     off the UI thread and never raises.
     - `display = display_entry(read_entry(root, task_id), shadow_key=shadow_key)`.
     - `active` is false only when `find_task(root, task_id)` answers
       `missing`. A lookup *error* is not an absence, so it keeps the store's
       `unknown` display.
   - `PlainWordsDialog(GuardedModalScreen)`:
     `__init__(task_id, display, close_keys=())`.
     - Title: `t<id> in plain words`, plus ` — <label>` when there is a mark
       (same rule as the board).
     - `VerticalScroll`: the mark (`$warning`) when present, then the text when
       present. A record that cannot be read shows the mark alone. The mark sits
       inside the scroll so a long one cannot starve the text.
     - Footer: `↑/↓ scroll  Esc/<key> close`.
     - Every string is rendered with `Static(Content(...))`, never markup.
     - Esc, `q` and the active `w` key close it; the scroll takes focus on
       mount.

3. **`minimonitor_app.py`**
   - `_current_task_id(snap)` (static): the one lookup,
     `monitor_core.task_id_from_window_name(snap.pane.window_name)`. Used by `w`
     and, in place of `_task_cache.get_task_id_for_pane`, by
     `action_launch_shadow` and `action_launch_shadow_pick`.
   - `Binding("w", "show_plain_words", "Task in plain words", show=False)`
     after `c`.
   - `action_show_plain_words`:
     - no followed agent → warn "No followed agent";
     - task id from `_current_task_id(snap)` (the regex behind it already limits it to `N` or `N_M`); `None` → warn "The
       followed agent has no task";
     - root from `_strict_root_for_snap(snap)`; `None` → warn "Cannot tell which
       project this agent belongs to — try again in a moment", and read nothing;
     - shadow key: `key_display(self._active_keymap()["launch_shadow"])`, used
       for both the mark and the "nothing saved" message;
     - `run_worker(self._show_plain_words(tid, root, key, self.screen),
       exclusive=True, group="mini-plain-words", exit_on_error=False)`.
       `exclusive` makes a double press open one dialog.
   - `_show_plain_words(tid, root, key, origin)`: awaits
     `asyncio.to_thread(lookup_plain_words, root, tid, key)`, then:
     - `self.screen is not origin` → return, so it never stacks on a dialog
       opened meanwhile;
     - not active → notify "t<id> is no longer an active task — no saved
       description is kept";
     - no display → notify "No saved description for t<id> — open a shadow
       (<key>) and type >t", with that shadow key;
     - otherwise push `PlainWordsDialog`.
     - Every `notify` uses `markup=False`.

4. **`minimonitor_keys.py`**
   - Line 7: separator `" "`, append `HintSeg(("show_plain_words",), "gist")`.
   - Add a `t2524_4` row to the measured table and one history bullet saying
     why the label is `gist` and the separator is single.
   - `HelpEntry(("show_plain_words",), "Task in plain words", …)` after
     `pick_task_by_number` (band order), with its `# Source: how-to.md` comment.

5. **Docs** (current state only)
   - `reference.md`: a `w` row after `c`, Acts on = "Followed agent".
   - `how-to.md`: "How to Read the Task in Plain Words" after "How to Open a
     Scratchpad": what `w` shows, the out-of-date mark, how to refresh (`e`,
     then `>tr`), what it says when nothing is saved or the task is archived.
     Link to the shadow skill's `>t` section with a relref.
   - `_index.md`: one `w` bullet in the companions list.
   - `plain_words_store.md`: a short paragraph on the minimonitor reader (root
     strict, task id from the current window name, inactive-task rule, and the
     `shadow_key` parameter); correct the line there that says the minimonitor
     passes its own snapshot root.

## Tests — `tests/test_minimonitor_plain_words.py`

Records are written with the store's own cores against real task files, as in
`tests/test_plain_words_display.py`, so the verdicts are the production ones.

- **Lookup:** fresh; stale after a body edit; no record; archived with a
  leftover record → inactive; unlistable task directory with a record →
  `unknown`, still active.
- **Action, on the real app under `run_test`:**
  - `w` opens the dialog with the text; the stale case shows "out of date", the
    reason and `>tr`;
  - `[bold]x[/bold]` appears literally on the composited screen;
  - **two roots with the same id and different texts:** the text comes from the
    root mapped to the followed pane's session, not from `_project_root`;
  - **missing mapping, colliding ids:** the session has no mapping and
    `_project_root` holds a record for the same number → the "which project"
    warning, no dialog, store not read. Control: a mapped local session opens
    normally;
  - **renamed pane, populated cache:** prime the real `TaskInfoCache` with
    `agent-pick-41`, then rename the same pane. `agent-pick-42` shows 42's text;
    `agent-raw-1` gives the "no task" warning; 41's text appears in neither.
    The test first asserts that the cache still answers 41. On the same renamed
    pane, with the launcher mocked:
    - `e` passes `["%1", "42"]` to `resolve_dry_run_command` and `task_id="42"`
      to `spawn_shadow`; after `agent-raw-1` it passes the pane id alone;
    - `E` gives the picker's `operation_args` and prompt text 42, and confirming
      it spawns with `task_id="42"`.
    Pre-fix control: with the cached lookup restored in either action, its case
    fails with 41;
  - **shadow key rebound** (saved as an override): the stale mark and the
    "nothing saved" message both name the new key and not `e`; an entry with
    `read_error` keeps `READ_ERROR_HINT`;
  - nothing saved, inactive task, no task id, no followed agent → the right
    notification and no dialog;
  - a dialog opened while the read is held (blocked on an event) is not covered;
    two quick presses open one dialog;
  - Esc, `q` and a rebound key close it.
- **`tests/test_minimonitor_shadow_pick.py`:** its fake pane is named `agent-w`
  and gets its id from a fake cache. Name the window `agent-pick-<id>` (or
  `agent-raw-1` for the no-task case) so the existing assertions run on the
  real lookup.
- **Geometry:** at 40x20 and 24x20, with a long text, the footer is on screen
  and the end of the text is reachable by scrolling.
- **Band:** the hint band is ≤ 29 rows at 15x30 and exactly 10 at width 40, with
  `short` removed. Control: the same measurement with the label `words` exceeds
  29, so the test does detect the overflow.

## Verification

- `python3 -m pytest tests/test_minimonitor_plain_words.py -v`
- `tests/test_minimonitor_key_hints_modes.py`,
  `tests/test_minimonitor_top_chrome_render.py`,
  `tests/test_minimonitor_row_budget.py`, `tests/test_shortcut_scopes.py`,
  `tests/test_minimonitor_own_header_session.py`,
  `tests/test_monitor_frozen_filter.py`, `tests/test_plain_words_display.py`
- `tests/test_minimonitor_shadow_pick.py`,
  `tests/test_minimonitor_concern_action.py`,
  `tests/test_shadow_phase_restamp.py`
- `bash tests/test_shortcuts_registry_coverage.sh`
- `bash tests/run_all_python_tests.sh` (last-line verdict)
- `cd website && python3 check_links.py --build`
- The live end-to-end checks across board, trails and minimonitor are already
  on t2524_5's checklist.
- Step 9 (Post-Implementation): commit by path and archive per the shared
  workflow. The tree holds other sessions' uncommitted files; only the files
  listed above are committed.

Out of scope, to be reported at review:

- The full monitor's shadow launch and the minimonitor's other actions still use
  the pane-id cache. This plan changes only the lookups the `w` dialog leads to.
- `aitasks_minimonitor_main_view.svg` shows the key band and is
  already behind it (no `F:frozen`). Regenerating it goes through the reviewed
  screenshot batch.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.

## Post-Review Changes

### Change Request 1 (2026-12-22 22:55)
- **Requested by user:** two concerns to verify and, if valid, address. (1) After a window rename the shadow's spawn-time phase and its restamps still came from the pane-lifetime task cache. (2) With no saved record, a failed task lookup was reported as "nothing saved, type `>t`".
- **Changes made:** both confirmed and fixed. (1) `_task_info_for_pane` resolves the task with `_current_task_id`, and `_restamp_shadow_phase` now goes through it. The stale-feedback check (`_phase_evidence_for_pane`) shares that helper and follows the rename too. (2) `lookup_plain_words` returns the lookup error; with no record, `w` says "Cannot check t<id>: <reason>. Fix that, then press w again".
- **Tests:** the renamed-pane tests assert which task each phase came from (`e`, `E`, restamp, stale check); lookup error without a record, at the lookup and through `w`. Undoing either fix fails its tests. Fake snapshots in `test_minimonitor_concern_action.py` gained the window name every real pane has.
- **Files affected:** `minimonitor_app.py`, `plain_words_dialog.py`, `test_minimonitor_plain_words.py`, `test_minimonitor_concern_action.py`, minimonitor `reference.md`, `plain_words_store.md`
- **Concern resolutions:** (1) fixed, noted in `plain_words_store.md`; (2) fixed, new row in the message table of `reference.md`

### Change Request 2 (2026-12-22 23:05)
- **Requested by user:** low-severity follow-up concern: with no record and a task file that is not valid UTF-8, `w` suggests `>t`, which then stops.
- **Changes made:** confirmed. No code change: the store reads no task file when there is no record, and `w` keeps that. The message table in the minimonitor `reference.md` now says the file is not opened and that `>t` stops and says why when it cannot be read.
- **Files affected:** minimonitor `reference.md`
- **Concern resolutions:** fixed in the documentation wording; the message itself is left as it is

## Final Implementation Notes
- **Actual work done:** `w` in the minimonitor opens the followed agent's saved plain-words description (`monitor/plain_words_dialog.py`: `lookup_plain_words`, `PlainWordsDialog`) or says why there is none. `plain_words_store.display_entry` takes the shadow key to name. `e`, `E`, the shadow's phase stamp, its restamps and the stale-feedback check read the task from the pane's current window name.
- **Deviations from plan:** the phase lookups and the lookup-error message came from review (Change Requests 1 and 2). `w` returns a third value, `error`, from its lookup. The hint-table row and history bullet carry no task id, per the project rule on source comments, so the row is labelled `+ w:gist`.
- **Issues encountered:** the first double-press test passed even without `exclusive=True`, because the origin guard also stops a second dialog; a no-record case now catches it. Fake snapshots in two test files had no window name, which every real pane has. The first full suite run passed. The run after the review fixes had two failures (`test_repick_context` cleanup after rename, `test_sitrep_tui_actions` repair while the dialog is open). Each then passed 3 of 3 alone, on this tree and on clean HEAD; neither was reproduced on clean HEAD.
- **Key decisions:** strict project root with no own-session exception; only `missing` counts as inactive; no task file is read when there is no record, so an undecodable file is documented rather than detected; the shared `TaskInfoCache` is unchanged.
- **Documentation review:** minimonitor `reference.md`, `how-to.md`, `_index.md` and `aidocs/framework/plain_words_store.md`: level ok, prose ok, claims ok; reader not run (no beginner page); no unresolved findings.
- **Upstream defects identified:**
  - `.aitask-scripts/monitor/monitor_app.py:3415 — after a window rename the full monitor's shadow launches (also :3444) and shadow phase (:3521) use the pane-lifetime task id cache, so a shadow is started for the previous task`
- **Notes for sibling tasks:** `w`, `e` and `E` identify the task with `_current_task_id`; other minimonitor actions still use the pane-id cache. `w`'s root is `_strict_root_for_snap`, not `_root_for_snap`. A shadow already open keeps its last phase when its agent's window is renamed to one with no task. `aitasks_minimonitor_main_view.svg` does not show `F:frozen` or `w:gist`. `BandBudgetTests` measures the hint band; it has one row to spare at width 15.
