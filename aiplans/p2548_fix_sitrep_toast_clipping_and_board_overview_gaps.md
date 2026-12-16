---
Task: t2548_fix_sitrep_toast_clipping_and_board_overview_gaps.md
Base branch: main
Output branch: main
---

# Fix Sitrep startup sizing and clarify the board overview

## Findings

The existing six-scene pytest replay passes while the startup message is clipped. A probe of `agent-sitrep.1` measured a 99×16 pane. The private tmux server inherited exported dimensions of 80×24. Bash passed 140×16 to the Sitrep Python process, the size before the full-height minimonitor split. Textual's Linux driver calls `shutil.get_terminal_size()`, which prefers these variables over the terminal. Removing both variables from the private server and session restored the complete toast and wrapped footer at 99×16 and all six scenes passed. Recalculating layout with the same stale dimensions would repeat the problem.

## Implementation

- [ ] In `tests/test_screenshots_session_live.py`, add live regression coverage with disposable tmux sessions. Extend the native-window isolation check to start with exported `COLUMNS` and `LINES` and check both tmux scopes and the child process. Separately exercise the real Sitrep launcher with stale exported dimensions inside a smaller pane, independent of the screenshot cleanup. Use the existing sample data, lock isolation and pane polling helpers. Confirm the failure before changing the launcher. During startup check for the full “Nothing new to harvest” and the refresh verdict in the same visible toast. Check footer wrapping against the same pane with clean dimensions after the toast clears. Use visible key labels and line breaks, avoiding exact timing and colour assumptions.
- [ ] In `.aitask-scripts/aitask_sitrep_tui.sh`, drop the two exported size overrides just before executing Python when stdout is a terminal (`if [[ -t 1 ]]; then unset COLUMNS LINES; fi`). This lets Textual measure the pane at startup and on later resize events. Preserve redirected output, notification content, timeouts and the existing companion launch order.
- [ ] In `website/screenshots/session.py`, include both size variables in the existing global and session `set-environment -u` cleanup in `start()`. Reuse the existing shell and setup exclusions so panes created directly by tmux get the same isolation. Preserve the screenshot recipe's completion and disappearance checks, the final SVG assertions and the shipped images. Update the obsolete clipping comment in the test.
- [ ] Revise `website/content/docs/tuis/board/_index.md` at main-concept depth. Use one example to distinguish a planning column from task status. Briefly explain All, Locked, Free, In-Flight, By-Topic and By-Trail. Explain whose email the lock shows, what picking does and how `?` shows keys and lets users change them. Separate board operations such as marking, column management and syncing from viewing and editing a task in its details dialog. Give the default sync key in context, including By-Trail's `S` and the command palette for a focused In-Flight card where `s` signs off a gate. Link detailed rules to the how-to and reference. Keep the annotated images, headings and relative `[How to Mark Tasks](how-to/#how-to-mark-tasks)` checker control.

## Verification

- [ ] Run `bash -n .aitask-scripts/aitask_sitrep_tui.sh`. Use the framework Python for pytest. Run the new live checks, the original `AgentsDatasetTests::test_the_shipped_multi_pane_recipes_replay` and the Sitrep app and actions tests. Repeat the pane probe with inherited dimensions and verify the toast, footer and final unobscured frame. Confirm a later resize reflows the footer.
- [ ] Check the board claims against `.aitask-scripts/board/aitask_board.py`, `board_detail_screen.py`, `board_trail_screen.py` and the shortcut implementation. Run the workflow documentation review including a fresh reader familiar with Git and a terminal. Verify the reader can tell where to act, what a lock means and how to sync safely. Run `python3 website/check_links.py --build`, `python3 website/check_screenshots.py` and a scoped diff check.
- [ ] After review and approval, commit only the reviewed changes. Follow Step 9 (Post-Implementation) for gates, cleanup and archival. Work stays on main, with no branch merge.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.
