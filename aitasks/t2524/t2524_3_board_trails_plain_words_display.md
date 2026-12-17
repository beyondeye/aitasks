---
priority: medium
effort: medium
depends: [2524_1]
issue_type: feature
status: Ready
labels: [board, trails]
gates: [risk_evaluated]
anchor: 2524
created_at: 2026-12-17 09:52
updated_at: 2026-12-17 09:52
---

## Context

Parent t2524 saves a plain-words description per task (store built by t2524_1:
`.aitask-scripts/lib/plain_words_store.py`, API
`read_entry(root, task_id) -> Entry(state, reasons, text, generated_at, producer, plan_source)`,
never raises). This child shows it in the `ait board` task detail and in the
`ait trails` task detail, above the technical task body, with its staleness
mark. Read `aidocs/framework/tui_conventions.md` and
`aidocs/framework/plain_words_store.md` first. Full contract: parent plan
`aiplans/p2524_cached_plain_words_task_description.md`.

## Behaviour

- `fresh`: show the text. `stale`/`unknown`: show the text with an "out of
  date" / "cannot be checked" mark naming the reasons in plain words and the
  refresh route: "open a shadow on the agent working this task (`e`) and type
  `>tr`". `absent` (including `other_incarnation`): show nothing.
- The text is agent-written: render it as plain text (`Static(Content(text))`,
  `Text.append`, or `markup=False`), never as Rich markup or Markdown.

## Key files to modify

- `.aitask-scripts/board/board_detail_screen.py` — `TaskDetailScreen.compose()`
  (around the `#md_view` yield): a `Collapsible` "Plain words" `meta-section`
  placed just before `#md_view`; title carries the state (e.g. "Plain words —
  out of date"); body `Static(Content(text))`. Absent when no entry. The module
  must not import `aitask_board` (rule C1) — pass the reader in through the
  existing provider pattern if needed. Decide whether the section stays visible
  in the Task/Plan toggle (`toggle_view`).
- `.aitask-scripts/board/board_trail_view.py` — `TrailDetailScreen._sections()`:
  a block right after `_task_header()`, plain `Text.append`, never inlining the
  task body (a test pins that). The modal resolves no task itself (rule C2):
  the host (`board_trail_screen.py` `_open_trail_entry_detail`) passes the
  entry in alongside `entry_task`.
- Board and trails website docs pages that describe the task detail.

## Reference files for patterns

- Plan-approved marker rows in `_build_tracking_fields` (escape + absent row).
- `_build_gate_fields` + the gates `Collapsible` (computed title).
- Tests: `tests/test_board_detail_gates_section.py` (live mount, section
  order), `tests/test_board_plan_approved_marker.py` (literal bracket),
  `tests/test_board_bytrail_view.py` (`_sections().plain` ordering),
  `tests/test_trails_app.py` (end-to-end detail open); fixtures in
  `tests/lib/board_fixture.py`.

## Verification

- New tests: section present/absent per state; order before `#md_view`; a
  `[bold]` bracket in the text renders literally; a fixture record whose `show`
  verdict is `stale` / `plan_appeared` renders the "out of date" mark in both
  surfaces; trails block placed after the header and the body still not
  inlined.
- Existing board and trails test files pass.
- `cd website && python3 check_links.py --build` after the docs edits.
