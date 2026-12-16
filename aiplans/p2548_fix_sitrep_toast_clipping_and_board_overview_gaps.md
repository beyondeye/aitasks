---
Task: t2548_fix_sitrep_toast_clipping_and_board_overview_gaps.md
Base branch: main
Output branch: main
---

# Fix Sitrep startup sizing and clarify the board overview

## Findings

The existing six-scene pytest replay passes while the startup message is clipped. A probe of `agent-sitrep.1` measured a 99×16 pane. The private tmux server inherited exported dimensions of 80×24. Bash passed 140×16 to the Sitrep Python process, the size before the full-height minimonitor split. Textual's Linux driver calls `shutil.get_terminal_size()`, which prefers these variables over the terminal. Removing both variables from the private server and session restored the complete toast and wrapped footer at 99×16 and all six scenes passed. Recalculating layout with the same stale dimensions would repeat the problem.

With Textual 8.2.7, stdin and stderr attached to a 99×16 pseudo-terminal and stdout redirected, the default Linux driver returned 140×24 with stale variables and 80×24 with them cleared. After resizing to 117×21 it still returned those same values. Rich can initially find a terminal via another stream, so the first frame alone cannot prove the resize path works. The Linux driver uses the same size query at startup and on SIGWINCH.

The board checks both the view and the active dialog. Only All, Locked and Free offer standard marking and column management. Child cards move with their parent. By-Trail has separate move commands.

## Implementation

- [ ] In `tests/test_screenshots_session_live.py`, extend native-window isolation coverage to start with exported `COLUMNS` and `LINES` and check both tmux scopes and the child process. In separate cases, run the real `./ait sitrep tui` in a disposable 99×16 pane with stale 140×24 overrides injected after screenshot session setup. Test ordinary output and stdout redirected to a scratch file, with stdin and stderr still on the pane. Prove the redirection and exercise both stale and absent variables with redirected stdout. Reuse the sample project, lock isolation and pane polling helpers.
- [ ] Confirm the failure first. Capture the full “Nothing new to harvest” and refresh verdict in one toast frame. After it clears, compare footer labels, row breaks and bottom alignment with a clean attached run. Resize the live pane to 117×21 without restarting Sitrep, verify the geometry, and wait for the new footer layout at the new bottom row. Use a width that changes the line breaks if necessary. Check that the redirected file stays free of UI output. Avoid fixed sleeps and assumptions about colour.
- [ ] In `.aitask-scripts/aitask_sitrep_tui.sh`, clear exported dimensions before Rich constructs its console when the UI has a terminal (`if [[ -t 2 || -t 0 ]]; then unset COLUMNS LINES; fi`). Keep the caller's streams intact. This prevents stale dimensions during initial layout. It does not by itself fix redirected stdout.
- [ ] In `.aitask-scripts/sitrep_tui/sitrep_tui_app.py`, use `SitrepTuiApp.get_driver_class()` to specialize only Textual's standard POSIX LinuxDriver. Preserve other platforms, custom drivers, headless tests and the existing in-band resize handling. Import the POSIX driver only on supported systems. In the local subclass override `_get_terminal_size()` to query the UI output terminal first and the input terminal second on each call. Leave signal handling with Textual. Keep the existing notification, footer and companion launch sequence.

  ```python
  for fd in (2, 0):
      try:
          width, height = os.get_terminal_size(fd)
      except OSError:
          continue
      if width > 0 and height > 0:
          return width, height
  return super()._get_terminal_size()
  ```

- [ ] In `tests/test_sitrep_tui_app.py`, check output preference, fallback to input on invalid or unavailable output dimensions, fallback to Textual when neither is usable, and remeasurement on successive calls. Keep the live tests as coverage of Textual's actual driver dispatch.
- [ ] In `website/screenshots/session.py`, include both size variables in the existing global and session `set-environment -u` cleanup in `start()`. Reuse the existing shell and setup exclusions so panes created directly by tmux get the same isolation. Preserve the screenshot recipe's completion and disappearance checks, the final SVG assertions and the shipped images. Update the obsolete clipping comment in the test.
- [ ] Revise `website/content/docs/tuis/board/_index.md` at main-concept depth. Use one example to distinguish a planning column from task status. Briefly explain All, Locked, Free, In-Flight, By-Topic and By-Trail. Explain whose email the lock shows, what picking does and how `?` shows keys and lets users change them. Separate board operations such as marking, column management and syncing from viewing and editing a task in its details dialog. Name **All**, **Locked** and **Free** as the views for marking parent cards and opening the column manager. Explain that **In-Flight**, **By-Topic** and **By-Trail** group tasks differently and hide those controls. Avoid implying By-Trail has no move commands. Give the default sync key in context, including By-Trail's `S` and the command palette for a focused In-Flight card where `s` signs off a gate. Link detailed rules to the how-to and reference. Keep the annotated images, headings and relative `[How to Mark Tasks](how-to/#how-to-mark-tasks)` checker control.

## Verification

- [ ] Run `bash -n .aitask-scripts/aitask_sitrep_tui.sh`. Use the framework Python for pytest. Run the new live checks, the original `AgentsDatasetTests::test_the_shipped_multi_pane_recipes_replay` and the Sitrep app and actions tests. Repeat the pane probe with inherited dimensions and verify the toast, footer and final unobscured frame. Confirm a later resize reflows the footer.
- [ ] Check the board claims against `.aitask-scripts/board/aitask_board.py`, `board_detail_screen.py`, `board_trail_screen.py` and the shortcut implementation. Run the workflow documentation review including a fresh reader familiar with Git and a terminal. Ask the reader how to mark several tasks and open the column manager when starting from In-Flight, By-Topic or By-Trail. Check that they can name All, Locked and Free as the views to switch to, distinguish board actions from dialog actions, explain the lock and pick, and sync safely. Run the view checks in `tests/test_board_marking.py` and `tests/test_board_column_dialog.py`. Run `python3 website/check_links.py --build`, `python3 website/check_screenshots.py` and a scoped diff check.
- [ ] After review and approval, commit only the reviewed changes. Follow Step 9 (Post-Implementation) for gates, cleanup and archival. Work stays on main, with no branch merge.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.
