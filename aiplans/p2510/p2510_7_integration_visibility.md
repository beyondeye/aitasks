---
Task: t2510_7_integration_visibility.md
Parent Task: aitasks/t2510_parent_integration_branch_for_child_tasks.md
Sibling Tasks: aitasks/t2510/t2510_*_*.md
Archived Sibling Plans: aiplans/archived/p2510/p2510_*_*.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2510_7 — integration visibility

## Context

With an integration branch, an archived child is not on `main` yet, and a
parent with no pending children is not finished. The listing, the board and the
monitor must say so, or archived children read as landed.

Design source of truth: `aiplans/p2510_parent_integration_branch_for_child_tasks.md`. Line numbers below were read on
2026-12-13 and will have drifted — locate by name.

## Shared design (read first)

The approved design for the whole feature is in the parent plan,
`aiplans/p2510_parent_integration_branch_for_child_tasks.md` (sections **Decisions**, **Design / Shape**, **Rollout**,
**Review concerns addressed**). It is the source of truth; this task implements
one slice of it. The rules every slice must respect:

- **Fields** (parent tasks only): `integration_branch`, `integration_base`,
  `integration_target` (branch names), and the workflow-written records
  `integration_intent` and `integration_landed` (`<full sha> @ YYYY-MM-DD HH:MM`).
  Children never carry them; they look the parent up.
- **One resolver**: `./.aitask-scripts/aitask_integration.sh resolve <task_id>`
  prints `NONE` or
  `INTEGRATION:<branch>|<base>|<target>|parent=<id>|worktree=<path>|cut=<yes|no>`.
  Scripts and skills never re-derive the mode.
- **Rollout gate**: until t2510_9 lands, `resolve` answers `NONE` unless
  `AIT_INTEGRATION_PREVIEW=1`, and the setters refuse. Every child lands on
  `main` on its own, so nothing here may change behaviour for a real project
  while the gate is closed. Add a test that, without the variable, a declared
  parent behaves exactly like an undeclared one.
- **Legacy mode** (task data on the code branch): integration branches are
  refused and `resolve` answers `NONE`.
- **Tasks without the declaration behave exactly as today.**

## Files

- `.aitask-scripts/aitask_ls.sh` — `parse_yaml_frontmatter` (505), `process_task_file` (747), verbose segments 862-905 (pattern: `plan_info` 901-903).
- `.aitask-scripts/board/board_widgets.py` — `TaskCard.compose()` (348), `status_parts` (427-446), `_plan_approved_marker` (547) as the pattern; `board_detail_screen.py` (rows near 1849; `ChildrenField` 447).
- `.aitask-scripts/monitor/monitor_core.py` — `TaskInfo` (6739; built at 7330 and 7481); `monitor_shared.py` `TaskDetailDialog` (2540, fields 2585-2588).

## Reference

- `aidocs/framework/tui_conventions.md` (board package import contract), `aidocs/framework/testing_conventions.md` (`App.run_test` and `@work`).
- `tests/test_ls_display_and_filters.sh`, `tests/test_board_plan_approved_marker.py`.

## Steps

1. One derivation, shared: a small function (Python, plus the shell equivalent in `aitask_ls.sh`) returning the integration state of a task from frontmatter only — `declared, not cut` / `not landed` / `landed <sha>` for a parent, and "on integration branch of t<N>, not on <target>" for a child of an unlanded parent. It respects the preview gate and legacy mode the same way the resolver does; do not shell out to the resolver per row.
2. `aitask_ls.sh -v`: a trailing `, Integration: <branch> (not landed)` segment; a parent with no pending children and no landing reads "awaiting final merge" instead of plain Ready.
3. Board: card badge + two detail rows; archived children of an unlanded parent carry the marker wherever archived tasks are shown.
4. Monitor / minimonitor: `TaskInfo` carries the state; `TaskDetailDialog` shows one line. If the new helper is imported by a tmux-facing module, update the tests' patch lists.
5. Check label width budgets on the card — the marker must fit one row at the narrowest supported width.

## Verification

- Extend `tests/test_ls_display_and_filters.sh`; new `tests/test_board_integration_marker.py` and a monitor `TaskInfo` test; all with the gate closed (nothing shown) and open.
- `bash tests/run_all_python_tests.sh --test-dir tests` — last line only; `shellcheck .aitask-scripts/aitask_ls.sh`.

## Step 9 (Post-Implementation)

Review, commit by path with `<issue_type>: <description> (t2510_7)`, verify,
archive with `./.aitask-scripts/aitask_archive.sh 2510_7`, push. Write Final
Implementation Notes including "Notes for sibling tasks".
