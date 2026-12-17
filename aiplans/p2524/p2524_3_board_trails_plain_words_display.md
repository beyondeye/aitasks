---
Task: t2524_3_board_trails_plain_words_display.md
Parent Task: aitasks/t2524_cached_plain_words_task_description.md
Sibling Tasks: aitasks/t2524/t2524_1_*.md, aitasks/t2524/t2524_2_*.md, aitasks/t2524/t2524_4_*.md
Archived Sibling Plans: aiplans/archived/p2524/p2524_*_*.md
Base branch: main
Output branch: main
---

# Plan — t2524_3: board and trails display

## Context

Third child of t2524 (parent plan:
`aiplans/p2524_cached_plain_words_task_description.md`). t2524_1 provides
`read_entry(root, task_id) -> Entry(state, reasons, text, generated_at, producer, plan_source)`
in `.aitask-scripts/lib/plain_words_store.py` (never raises; `root` explicit).
Read `aidocs/framework/plain_words_store.md` and
`aidocs/framework/tui_conventions.md` ("The board package", rules C1/C2) first.

### Library API for the TUIs

`read_entry(root, task_id) -> Entry(state, reasons, text, generated_at, producer, plan_source)`.

- It never raises: an exception becomes `unknown` with `read_error`.
- `root` is always explicit. Bare ids collide across projects, and this is what
  lets the minimonitor read via `_root_for_snap`.

### Rendering rule

- The text is agent-written. Every surface renders it as plain text, with
  `Static(Content(text))` or `markup=False`. Never as Rich markup or Markdown.
- The stale mark names the reasons in plain words and says how to refresh:
  "open a shadow on the agent working this task (`e`) and type `>tr`".

## Implementation


- **Board** (`TaskDetailScreen`, `board/board_detail_screen.py`):
  - a `Collapsible` "Plain words" `meta-section`, placed just before
    `#md_view`;
  - the title carries the state, e.g. "Plain words — out of date";
  - the body is `Static(Content(text))`;
  - the section is absent when there is no entry or the incarnation differs,
    like the plan-approved marker.
- **Trails** (`TrailDetailScreen._sections()`, `board/board_trail_view.py`):
  - a block after `_task_header()`, built with plain `Text.append`;
  - the host passes the entry in (rule C2), and the block never inlines the
    task body.
- **Tests:** follow `tests/test_board_detail_gates_section.py` and the
  `_sections().plain` tests in `tests/test_board_bytrail_view.py`. Cover a
  bracket in the text rendering literally.
- Update the board and trails docs.

Details found during parent planning (re-check line numbers; they drift):
- Board: `TaskDetailScreen` in `board/board_detail_screen.py` (~:1683);
  `compose()` (~:2008); `#md_view` (~:2102). Meta-sections are `Collapsible`
  with `classes="meta-section"`; the plan-approved marker in
  `_build_tracking_fields` (~:1950) shows the absent-row pattern; the gates
  section shows a computed title. `board_detail_screen.py` must not import
  `aitask_board` (rule C1): call the store library directly with the board's
  root, or receive a reader from the host.
- Decide and pin whether the section stays visible when `toggle_view`
  switches to the plan view.
- Trails: `TrailDetailScreen` in `board/board_trail_view.py` (~:1083);
  `_sections()` (~:1293), `_task_header()` (~:1442). The task body is not
  inlined (the `o` key opens `SectionViewerScreen`); keep it that way. Rule
  C2: the host `board_trail_screen.py` `_open_trail_entry_detail` resolves the
  entry and passes it in.
- State words: `stale` → "out of date"; `unknown` → "cannot be checked";
  reasons in plain words (a small mapping table in the store library or a
  shared helper, so board, trails and minimonitor say the same thing — put it
  in `plain_words_store.py` if t2524_1 did not).

## Verification

- the board and trails tests;
- `tests/test_minimonitor_key_hints_modes.py`;
- the row-budget tests;
- `check_links.py --build` after the docs edits.
- **t2524_3:** a fixture record whose `show` verdict is `stale` /
`plan_appeared` renders the "out of date" mark in the board section and the
trails block.
- New tests listed in the task description (present/absent per state, order
  before `#md_view`, literal `[bold]`, trails block after the header, body not
  inlined).

## Risk

### Code-health risk: low
- **Board module boundaries.** A store import in `board_detail_screen.py` or
  a resolution inside the trails modal would break rules C1/C2.
  - severity: low
  - → mitigation: none (the import-contract tests already pin the boundaries)

### Goal-achievement risk: low
- **Agent text rendered as markup.** A bracket in the text could restyle or
  break the section.
  - severity: low
  - → mitigation: none (a literal-bracket test is part of this child)
