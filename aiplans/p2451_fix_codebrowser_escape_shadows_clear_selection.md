---
Task: t2451_fix_codebrowser_escape_shadows_clear_selection.md
Base branch: main
Output branch: main
---

# t2451 — Escape clears the codebrowser line selection; correct the trails `L` guard comment

## Context

The codebrowser binds `escape` at the app level with `priority=True`
(`.aitask-scripts/codebrowser/codebrowser_app.py:416`), so
`action_handle_escape_key` (`:749-764`) always takes the key. On the main
screen none of its branches applies: no focused search box, no
`handle_escape`, not a modal, no `action_dismiss_screen`. So with the code
viewer focused Escape does nothing, and the viewer's own
`escape` → `clear_selection` binding (`code_viewer.py:87`) never runs. Today a
click is the only way to clear a selection, and the docs say so.

The second defect is a comment in `.aitask-scripts/board/board_trail_screen.py:1321-1322`.
It claims "the palette and a remap reach this directly". Neither does:
- `check_action` hides `trail_linked` without a loaded trail (`aitask_board.py:2577-2581`, `trails_app.py:1162-1165`).
- `KanbanCommandProvider._COMMANDS` has no linked-trails entry.
- A remap is still a binding, so it goes through `check_action` too.

So the `Trail not loaded — nothing to search from` notice is unreachable. The
guard is kept as a defensive re-check, and the comment is corrected to say so.

## Implementation

1. **`codebrowser_app.py` `action_handle_escape_key`.** Add one step after the
   search-box check and before the screen delegation:
   ```python
   focused = self.focused
   if isinstance(focused, CodeViewer) and focused.get_selected_range() is not None:
       focused.clear_selection()
       return
   ```
   - `self.focused` is scoped to the active screen, so a modal or the history
     screen never reaches this branch.
   - The check is limited to a focused viewer that holds a selection. In every
     other state the behaviour is unchanged: no selection, a search box with
     text, a dialog, or the history screen.
   - Update the docstring to name the new step: "clear search if active, clear
     a focused code viewer's selection, delegate …".

2. **`code_viewer.py` `clear_selection()` (`:445`) notifies the app.**
   Today it resets the range and redraws, but posts nothing. The info bar and
   the detail pane are refreshed only from `on_code_viewer_cursor_moved`
   (`codebrowser_app.py:942`), so the bar would keep reading `Sel 2–5` and an
   open detail pane would keep showing the old range's tasks. Make it:
   ```python
   def clear_selection(self) -> None:
       if self._selection_bounds()[0] is None:
           return          # nothing selected: no redraw, no notification
       self._selection_start = None
       self._selection_end = None
       self._selection_active = False
       self._rebuild_display()
       self.post_message(self.CursorMoved(self._cursor_line + 1, self._total_lines))
   ```
   The early return matters on the remapped-fallback route. There, physical
   Escape reaches the viewer binding with no selection guard in front of it.
   Without the return, a zero-byte file that is open would get `Line 1/0`
   painted in its info bar. (`_update_info_bar`, `codebrowser_app.py:839`,
   paints only while a file is open.) The default app route already guards for
   a selection, so this keeps the two routes the same.

   This reuses the existing notification with the current cursor line. The app
   recomputes `get_selected_range()`, which is now `None`, and calls
   `_update_detail_pane(line, None)`. Putting the post inside `clear_selection()`
   covers both Escape routes: the app handler and the viewer's own binding
   below. `clear_selection()` has no other callers (`action_clear_selection` is
   its only one), so no other path changes.

   **Keep** the viewer's `Binding("escape", "clear_selection", …)` (`:87`) and
   its `action_clear_selection` wrapper. They are a live fallback, not dead
   code. `CodeBrowserApp` uses `ShortcutsMixin`, which re-keys the priority
   `handle_escape_key` binding when the user remaps it (for example
   `codebrowser.handle_escape_key: f8`). Physical Escape then reaches the
   focused viewer's own binding. Add a short comment on the binding saying so.

2b. **`codebrowser_app.py` detail-pane lookup: stale results must not land.**
   `_update_detail_pane` (`:1181`) clears the pane, or shows a multi-task list,
   without touching the `_load_task_detail` worker (`:1223`, `@work(exclusive=True, group="detail_load")`)
   that an earlier refresh started. `exclusive` cancels an older load only when
   a *new load* starts. After its `await asyncio.to_thread(...)`, the worker
   calls `detail.update_content(...)` unconditionally. A slow lookup for a task
   in the old range therefore repopulates a pane that Escape (or any cursor
   move to an unannotated line) just cleared. Fix it with a generation guard:
   - `__init__`: `self._detail_gen = 0`.
   - The first line of `_update_detail_pane`, before any branch: `self._detail_gen += 1; gen = self._detail_gen`. Every refresh, whichever branch it takes, invalidates every earlier lookup.
   - Call the worker as `self._load_task_detail(task_ids[0], gen)`.
   - In `_load_task_detail(self, task_id, gen)`, right after the `await`: `if gen != self._detail_gen: return`. The worker still runs to the end on its thread, but its result is dropped.

   A counter is used instead of only `workers.cancel_group`, because the check
   at the landing point holds whatever the cancellation timing is.
   `_load_task_detail` has no other caller.

3. **`board_trail_screen.py:1321-1322`.** Replace the comment with an accurate
   one. `check_action` already hides `L` unless the view is By-Trail with a
   loaded trail, and no palette command reaches this action. These two checks
   are defensive re-checks that stay correct if a route that skips
   `check_action` is ever added, such as a palette entry. No code change, and
   the trails reference keeps omitting the unreachable notice.
   - `tests/test_board_bytrail_view.py:5696` has the same false claim in the
     docstring of `test_the_action_refuses_outside_bytrail_and_without_a_trail`:
     "A binding gate is not an action guard: the palette calls it." Rewrite it
     to describe what the test does. The test calls the action directly,
     bypassing `check_action`, to pin the defensive guard. Leave the assertions
     unchanged.

4. **Docs (current-state only).**
   - `website/content/docs/tuis/codebrowser/reference.md`:
     - Global key table, `Escape` row (`:45`): add "in the code viewer, clear the selection".
     - Code Viewer table: add a row `Escape` | Clear the selection.
     - Replace the line "`Escape` does not clear the selection. Click a line to clear it." (`:64`). Delete it, because the table row now covers it.
   - `website/content/docs/tuis/codebrowser/how-to.md:37`: change it to "To
     clear the selection, press **Escape** or click a line." Keep the relref to
     the code-viewer keys.
   - `aidocs/framework/tui_conventions.md:1298-1308`: rewrite the Escape
     code-map bullet to describe the current order and update the line numbers:
     1. a focused, non-empty search box is cleared;
     2. a focused `CodeViewer` with a selection has it cleared;
     3. otherwise the screen's `handle_escape`, modal dismiss, or `action_dismiss_screen` runs;
     4. otherwise nothing happens.

     `CodeViewer`'s own `escape` → `clear_selection` binding fires only when
     the user has remapped `handle_escape_key` away from Escape. It is a
     fallback, not dead code. `clear_selection()` posts `CursorMoved`, so the
     info bar and detail pane follow on both routes.

5. **Test: new `tests/test_codebrowser_escape_selection.py`**
   (`unittest.IsolatedAsyncioTestCase`, `App.run_test`). Reuse the fixture
   shape of `tests/test_codebrowser_startup_focus.py`:
   - a temp git repo with an 8-line `src/alpha.py`;
   - boot with `CodeBrowserApp(initial_focus="src/alpha.py:2-5")`, chdir and restore;
   - sleep in wall time for the 0.15s `_apply_focus` timer.

   Cases:
   - **viewer focused, selection 2-5 → `escape` → `get_selected_range()` is `None`**, and the cursor line is unchanged.
     After `pilot.pause()` (so the posted `CursorMoved` is handled), the
     displayed state must change too:
     - `app._cursor_info` / the `#file_info_bar` text no longer contains `Sel`;
     - it does contain it before the key, which is the positive control.
   - **remapped Escape**: patch `keybinding_registry.load_user_overrides` to
     return `{"codebrowser": {"handle_escape_key": "f8"}}`, the pattern in
     `tests/test_shortcut_overrides_survive.py`. Construct the app inside the
     patch, because `ShortcutsMixin.__init__` resolves the overrides.
     - viewer focused with a selection → physical `escape` clears the range and the `Sel` text;
     - `f8` also clears it, through the app handler.
     - Restore the registry cache after the test with `keybinding_registry.refresh()`.
     - **remapped, no selection, empty file open**:
       - The fixture adds a zero-byte `src/empty.py`, committed. Boot with `initial_focus="src/empty.py"`, or open it via `_open_file_by_path`.
       - With the viewer focused, press physical `escape` and `pilot.pause()`.
       - The `#file_info_bar` text is unchanged and contains no `Line 1/0`.

       A file must be open: with no file, `_update_info_bar` returns before
       painting, so the assertion would pass vacuously. This pins the early
       return.
   - **stale detail lookup cannot repopulate a cleared pane**:
     - Inject `_current_explain_data` for `src/alpha.py` with one annotation
       covering lines 4-5 only (task `t9`).
     - Replace `explain_manager.get_task_detail` with a stub that sets a
       `started` event, blocks on a `release` event, and returns a real
       `TaskDetailContent(task_id="9", task_content="DETAIL-MARKER-t9", has_task=True)`
       (from `annotation_data`). `DetailPane.update_content`
       (`detail_pane.py:65`) reads the fields, so a bare string would raise
       instead of landing.
     - Register `release.set()` with `addCleanup` (and in a `finally`), so the
       worker thread is released even when an assertion fails.
     - Show the detail pane (`d`). Put the cursor on line 5 and extend the
       selection up to line 1 (`Shift+Up` ×4). The cursor is now on
       unannotated line 1, and the selection 1-5 overlaps the annotation, so
       the newest lookup is for `t9`.
     - `exclusive=True` cancels the lookups from the earlier steps. Clear
       `started` before the last step, then pump `pilot.pause()` until
       `started.is_set()` (bounded loop, fail on timeout). This makes sure the
       lookup that matters is in flight before Escape.
     - Press `escape`: the selection clears, the cursor line has no task, and
       the pane is cleared.
     - `release.set()`, wait for the `detail_load` workers to finish, then
       `pilot.pause()`. Assert that the pane's `_current_task_id` is not `"9"`,
       that the placeholder is displayed, and that the markdown does not
       contain `DETAIL-MARKER-t9`.
     - Positive control in its own test: same fixture, but the stub returns
       immediately and the cursor is on line 5. The pane shows
       `DETAIL-MARKER-t9` and `_current_task_id == "9"`. This proves that the
       stub and the pane-read work.
   - **viewer focused, no selection → `escape`**: no exception, still on the main screen.
   - **search box focused with text → `escape`** clears the search, and the viewer's selection is untouched. This pins the order of the steps.
   - **selection present but focus on the file tree → `escape`**: the selection is kept, because the clear is limited to the focused viewer.

   Pre-fix control: run the file against the unmodified
   `codebrowser_app.py` with a stash-free method. Copy the HEAD version
   (`git show HEAD:…`) into a scratch dir that is first on `sys.path`.
   - With the old `codebrowser_app.py`, the first case must fail.
   - The remapped physical-Escape case passes on the range assertion but fails
     on the `Sel` text, because the old `clear_selection()` posts nothing.
   - With the old `code_viewer.py` plus the new app, the first case's `Sel`
     assertion must fail. The remapped empty-file case **passes** there,
     because the old viewer posts nothing.
   - With only the new `clear_selection()` early-return guard removed (the
     post stays), the remapped empty-file case must fail (`Line 1/0` appears).
   - With the `_detail_gen` guard removed, the stale-lookup case must fail
     (`DETAIL t9` lands).

   Record which assertion each control flips.
   Python test runs are subject to the `--dist loadfile` rule. The module
   chdirs, which is fine under loadfile.

## Verification

- `python3 -m pytest tests/test_codebrowser_escape_selection.py -v`, plus the
  pre-fix control above.
- Regression: `tests/test_codebrowser_startup_focus.py`,
  `tests/test_codebrowser_dialog_run_dispatch.py`,
  `tests/test_codebrowser_open_in_editor.py`.
- After the docstring change (assertions untouched), run the two methods by node ID:
  `python3 -m pytest "tests/test_board_bytrail_view.py::LinkedTrailsTests::test_L_is_shown_only_in_bytrail_with_a_loaded_trail" "tests/test_board_bytrail_view.py::LinkedTrailsTests::test_the_action_refuses_outside_bytrail_and_without_a_trail"`.
  Check that the exit is 0 and that 2 tests were collected and passed.
- `cd website && python3 check_links.py --build` after the doc edits.
- Step 9 (Post-Implementation): archival and commit per the workflow. This is
  current-branch mode, so there is no merge.

## Risk

### Code-health risk: low
- `_detail_gen` changes the detail-pane lookup that every cursor move uses, not only Escape. It is contained: one counter, one landing check, one caller, pinned by the stale-lookup test and its control · severity: low · → mitigation: none

### Goal-achievement risk: low
None identified.

## Post-Review Changes

### Change Request 1 (2026-12-09 10:20)
- **Requested by user:** three review concerns, all verified as valid.
  1. Escape can now turn a multi-task selection into a single-task cursor line
     and start a detail lookup. Both file-opening paths cleared the pane
     without advancing `_detail_gen`, so a late result for the previous file
     still landed after a switch.
  2. The test fixture let `CodeBrowserApp` detect the inherited tmux session,
     so inside tmux its focus poller could consume and unset a real
     `AITASK_CODEBROWSER_FOCUS` request.
  3. The default-route tests did not pin the shortcut map, so a cached remap
     could route them through the viewer fallback.
- **Changes made:**
  1. New `CodeBrowserApp._reset_detail_for_new_file()` bumps `_detail_gen`
     and clears the pane. `on_directory_tree_file_selected` and
     `_open_file_by_path` both call it in place of their inline `clear()`.
  2. Test `setUp` removes `TMUX`/`TMUX_PANE` from the environment and stubs
     `CodeBrowserApp._detect_tmux_session` to return `None`. `_booted`
     asserts `app._tmux_session is None` before booting.
  3. `_booted` always patches `load_user_overrides`, with `{}` for the default
     keys. The default Escape test asserts that `escape` is bound to
     `handle_escape_key`.
  4. Two new tests (11 in total):
     - setup: a two-task selection (t7 on lines 2-3, t9 on lines 4-5);
       Escape leaves the cursor on line 5, which starts a lookup for t9;
     - while that lookup is blocked, `src/empty.py` opens via
       `_open_file_by_path` in one test and via `on_directory_tree_file_selected`
       in the other;
     - after release, the pane stays empty.
  5. The `tui_conventions.md` detail-pane bullet now names both file-opening
     paths.
- **Controls** (all in scratch copies; each fails exactly as expected):
  - C1 (HEAD app): the transition tests time out waiting for the t9 lookup.
    The old Escape starts none.
  - C2 (HEAD viewer): same timeout.
  - C4 (landing check removed): the stale test and both transition tests
    fail, because `'9'` lands.
  - C5 (bump removed from `_reset_detail_for_new_file`): exactly the two
    transition tests fail.
  - C6 (tmux isolation removed, run inside tmux): all 11 fail at
    `_tmux_session is None` (`'aitasks'`) before any app boots.
  - C7 (default case fed an F8 remap): only the default Escape test fails, on
    the binding assertion.
  - C3 is unchanged: only the remapped empty-file test fails.
- **Files affected:** `.aitask-scripts/codebrowser/codebrowser_app.py`,
  `tests/test_codebrowser_escape_selection.py`,
  `aidocs/framework/tui_conventions.md`
- **Concern resolutions:** documentation item, fixed in
  `aidocs/framework/tui_conventions.md` (detail-pane bullet). Re-reviewed:
  `claims=ok`, and the claims of both site pages were re-checked against the
  new `codebrowser_app.py`.

## Final Implementation Notes
- **Actual work done:**
  - `codebrowser_app.py`:
    - `action_handle_escape_key` clears a focused `CodeViewer`'s selection,
      after the search-box step and before the screen and modal delegation.
    - `_detail_gen` generation guard: `_update_detail_pane` and the new
      `_reset_detail_for_new_file()` bump it. `_load_task_detail(task_id, gen)`
      drops a superseded result.
  - `code_viewer.py`: `clear_selection()` returns early with nothing selected
    and otherwise posts `CursorMoved`. The viewer's own Escape binding is kept
    as the remapped-Escape fallback, with a comment saying so.
  - `board_trail_screen.py` guard comment and the matching
    `test_board_bytrail_view.py` docstring now describe the checks as
    defensive.
  - Docs: codebrowser reference (Escape rows) and how-to (clearing a
    selection); `aidocs/framework/tui_conventions.md` (the Escape order, the
    remap fallback, the detail-pane guard).
  - New `tests/test_codebrowser_escape_selection.py`, 11 cases.
- **Deviations from plan:**
  - The approved plan already had three review rounds folded in: the
    `CursorMoved` notification, keeping the viewer binding, and the
    `_detail_gen` guard.
  - Change Request 1 added `_reset_detail_for_new_file()`, the test's tmux
    isolation and the pinned shortcut map.
  - The detail-lookup tests wait only for the `detail_load` worker group.
    `app.workers.wait_for_complete()` hangs on the app's long-lived workers.
- **Issues encountered:**
  - A callable-instance stub patched onto the `ExplainManager` class is not
    bound as a method; it is wrapped in a plain function.
  - `tui_conventions.md` had another session's uncommitted hunks (t2449).
    The edit waited until t2449 committed it (39f6e70b2). Handover was
    verified: the file was clean against HEAD, and HEAD contained t2449's
    hunk.
- **Key decisions:**
  - The landing check uses a generation counter, which holds whatever the
    Textual cancellation timing is.
  - Escape clears the selection only while the viewer has focus.
  - The trails guard is kept as a defensive re-check, and its unreachable
    notice stays out of the trails reference.
- **Documentation review:** all `current`, no open finding.
  - `website/content/docs/tuis/codebrowser/how-to.md`: level=ok prose=ok
    reader=not-run(not-beginner) claims=ok.
  - `website/content/docs/tuis/codebrowser/reference.md`: level=ok prose=ok
    reader=not-run(not-beginner) claims=ok.
  - `aidocs/framework/tui_conventions.md`: level=findings:1 prose=ok
    reader=not-run(untagged) claims=ok. The missing-`depth` finding was left
    as is, because aidocs pages carry no frontmatter.
  - One prose fix on my own text (a "not X but Y" contrast). Fresh-reader
    tests used: 0 of 3. No page was deleted or renamed.
- **Upstream defects identified:**
  - `tests/test_codebrowser_startup_focus.py:173-185` — `_booted` builds
    `CodeBrowserApp` with the inherited `TMUX` environment and no
    `_detect_tmux_session` stub. Run inside tmux, the app detects the real
    session, and its startup and periodic focus poller
    (`_consume_codebrowser_focus`, `codebrowser_app.py:577`) can consume and
    unset a live `AITASK_CODEBROWSER_FOCUS` request meant for a real
    codebrowser. Fix: the same isolation `test_codebrowser_escape_selection.py`
    uses (drop `TMUX`/`TMUX_PANE`, stub `_detect_tmux_session`, assert
    `_tmux_session is None`).
