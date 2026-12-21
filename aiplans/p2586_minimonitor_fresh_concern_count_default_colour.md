---
Task: t2586_minimonitor_fresh_concern_count_default_colour.md
Base branch: main
Output branch: main
---

# t2586 — Render a fresh concern count in the default foreground

## Context

In `ait minimonitor`, a row with a bound shadow shows `◆` in the shadow's state
colour, then one concern-cell character whose colour encodes freshness only.
Fresh is green today, the same colour as `◆` for an Active shadow, so a green
count reads as part of the shadow's status. A fresh count should render
unstyled, like the agent name. Stale (red) and unknown (yellow) stay as they are.

## Approach

An empty style means "no style run". The cell stays one place, and one helper
renders it, so the row and the `H` legend cannot drift apart. No empty `[]` tag
is ever emitted. An empty `[]` tag is invalid markup.

### 1. `.aitask-scripts/monitor/monitor_shared.py`

- `CONCERN_STYLE_FRESH = ""`. Update the comment above the constants: fresh is
  unstyled, the terminal's regular foreground like the name, so it cannot be
  mistaken for the green `◆` of an Active shadow (`STATE_STYLE_ACTIVE`). The
  "every name is valid in Rich and Textual markup" note now covers the two named
  styles. Fresh has no name.
- New `format_concern_cell(mark: ShadowConcernMark) -> str`. It returns
  `mark.char` when `mark.style` is empty, otherwise `f"[{mark.style}]{mark.char}[/]"`.
  The concern chars (`0-9`, `+`, `?`) are markup-safe.
- `format_shadow_glyph`: `return glyph + format_concern_cell(concern)`. Update
  the docstring: the cell has its own style run, or none when fresh.
- `shadow_concern_mark` docstring: note that fresh has an empty style (unstyled).
- `agent_line_legend()`:
  - Sample "Agent line": replace `[{CONCERN_STYLE_FRESH}]2[/]` with
    `format_concern_cell(ShadowConcernMark("2", CONCERN_STYLE_FRESH))`.
  - Concerns block: build the three colour lines with `format_concern_cell` from
    the constants. Fresh line: `2  plain: written after the agent last changed`.
    Red and yellow keep their wording.

### 2. `tests/test_monitor_shadow_status.py`

- `_CELL` regex: accept a styled cell `[style]c[/]` or a bare cell char directly
  after `◆[/]`. A space still means no cell, so the no-cell assertions keep their
  meaning. `tick()` returns `(char, style)` with `style == ""` for a bare cell.
- Replace the `"green"` freshness expectations with a module constant
  `_PLAIN = ""`, so the change shows in every test.
- `test_colour_encodes_freshness_only`: expect `["", "red", "yellow"]`.
- `test_row_shows_count_after_the_shadow_glyph`: expect
  `f"[yellow]{SHADOW_GLYPH}[/]2 "` in the row markup.
- `test_both_flags_raise`: keep it, with the mark style changed to `"red"` (any value works).
- New tests in `ConcernCellFormatterTests`:
  - `test_fresh_cell_is_unstyled`: `format_shadow_glyph(shadow,
    concern=shadow_concern_mark(tally, False))` == `"[yellow]◆[/]2"`. The `2`
    carries no span in `Content.from_markup` or `Text.from_markup`.
  - `test_fresh_is_distinct_from_shadow_active`:
    `CONCERN_STYLE_FRESH != STATE_STYLE_ACTIVE` and `CONCERN_STYLE_FRESH == ""`.
- `test_concern_colours_are_the_cell_constants`: assert the stale and unknown
  styles appear as spans. Assert that the fresh line (the one containing
  "plain:") has no span covering its leading `2`.

### 2b. UI integration tests that pin green freshness

A sweep for `agent_line_legend`, `_cell_segment` and `◆+` finds only these two,
plus the file above.

- `tests/test_minimonitor_row_budget.py`
  `CompositedConcernStyleTests.test_same_block_goes_from_green_to_red` →
  rename it `test_same_block_goes_from_plain_to_red`. The fixture's
  `agent_prefixes = ["agent-"]` strips the prefix, so the screen shows the first
  card's name as `pick-1351_12` (row text `★ ● ◆+ ≈ pick-1351_12  PROMPT 240m`,
  pinned by `test_common_name_renders_whole_on_screen`). Changes:
  - Add `_segment_at(segments, index)`. It returns the composited segment that
    covers code-point `index` of the joined strip text. This is the same `pos`
    walk `_cell_segment` does today, factored out.
  - Change `_cell_segment(app)` to `(cell_seg, name_seg, row_text)`. It selects
    the strip whose text contains both `◆+` and `pick-1351_12`, so it never
    lands on another card's row. It takes `cell_seg = _segment_at(segments,
    at + 1)`, where `at = text.find("◆+")`, and asserts `text[at + 1] == "+"`.
    It takes `name_seg = _segment_at(segments, text.find("pick-1351_12", at))`.
    Everything is looked up by position: the unstyled `+` can share one segment
    with the space, the `≈` and even the name, so the code never assumes
    `seg.text == "+"`.
  - Drop the old `(f_seg.text, s_seg.text) == ("+", "+")` assertion. The
    by-position `text[at + 1] == "+"` check in the helper replaces it.

  Assertions:
  - fresh: `f_seg.style.color == name_seg.style.color`. That is the name's
    foreground, whatever it is, including `None`. When both are non-None, also
    compare the triplets.
  - stale (kept): `s_rgb.red > s_rgb.green`, and the stale colour differs from
    the fresh one.
  - the on-screen precondition and the row-width assertion
    (`cell_len(s_row.rstrip()) <= _TARGET_WIDTH`) stay.
  Update the class docstring: "current (plain) to stale (red)".
- `tests/test_minimonitor_key_hints_modes.py` `test_ends_with_the_agent_line_legend`:
  in the needle tuple, replace `"green"` with `"plain"`. `"red"` and `"yellow"`
  stay. Update the docstring wording ("freshness colours" → "freshness styles").

### 3. Docs

- `website/content/docs/tuis/minimonitor/reference.md` line 76: "green when the
  block was written…" becomes "the terminal's regular text colour, like the
  agent's name, when the block was written…".
- `aidocs/framework/shadow_agent.md` (~line 746): "green current" becomes
  "plain (default foreground) current, so it is never mistaken for an Active
  shadow's green `◆`". This file already has uncommitted edits from another
  session (hunk at ~line 152). Commit only this hunk, from a private index built
  from HEAD. Do not take or touch the other session's hunk.
- Then run `cd website && python3 check_links.py --build`.

## Verification

- `python3 -m pytest tests/test_monitor_shadow_status.py tests/test_minimonitor_row_budget.py tests/test_minimonitor_key_hints_modes.py tests/test_textual_markup_colours.py tests/test_minimonitor_concern_action.py -q`
  (with the `~/.aitask/venv` python).
- `grep -rn "\[{CONCERN_STYLE_FRESH}\]" .aitask-scripts` prints nothing (sources only).
  Tests are not grepped.
- `website/check_links.py --build` passes.

## Step 9

Post-implementation follows task-workflow Step 9 (archival, current branch, no merge).

## Risk

### Code-health risk: low
- The empty-string style is a new convention for the cell. Any future caller that
  formats `[{mark.style}]` directly would emit an invalid `[]` tag. This is
  contained by routing every render through `format_concern_cell`, and the legend
  test parses every line in both libraries, and the row/composited tests render the
  real cell. A static source guard was proposed, but the user's review dropped it
  (it misses renders through other variable names and false-positives on
  unrelated text). · severity: low · → mitigation: none

### Goal-achievement risk: low
None identified.

## Final Implementation Notes
- **Actual work done:** `CONCERN_STYLE_FRESH` is now `""`, and a new `format_concern_cell()` in `monitor_shared.py` renders the cell: the bare character when the style is empty, `[style]c[/]` otherwise. `format_shadow_glyph()` and `agent_line_legend()` (the sample "Agent line" and the three freshness lines, fresh now worded "plain: written after the agent last changed") both render through it. Tests: in `test_monitor_shadow_status.py` the `_CELL` regex accepts a bare cell, and every fresh expectation became `_PLAIN = ""`; there are two new formatter tests (fresh unstyled, fresh distinct from `STATE_STYLE_ACTIVE`), and the legend test asserts that the fresh line has no span. In `test_minimonitor_row_budget.py` the composited test became `test_same_block_goes_from_plain_to_red`, with a `_segment_at()` position lookup; it compares the fresh `+`'s colour with the displayed name `pick-1351_12` and keeps the stale-red check. In `test_minimonitor_key_hints_modes.py` the legend needle is `"plain"`. Docs: `website/.../minimonitor/reference.md` line 76, plus the `aidocs/framework/shadow_agent.md` concern-cell paragraph.
- **Deviations from plan:** (1) The plan's doc wording "the terminal's regular text colour / default foreground" was wrong. A composited probe showed that Textual draws unstyled text in the app's own text colour (`#211505` in the test fixture), which is the name's colour, not the terminal default. The docs and comments say "the same colour as the agent's name" instead. (2) The static source guard (the `guard_unstyled_cell_render` inline post-phase) was dropped at the user's plan review. The shared helper and the behavioural render tests cover the risk.
- **Issues encountered:** The probe confirmed that the unstyled `+` shares a composited segment with the following space (`'+ '`), so the test looks segments up by code-point position and never by `seg.text`. The other session's uncommitted hunk in `shadow_agent.md` (line 152) was committed by that session mid-run (3caeff618, t2567), so the file's diff held only this task's paragraph by commit time.
- **Key decisions:** Empty style means "no style run", and every render goes through one helper, so no empty `[]` tag is ever produced. The legend keeps building from the constants. Pre-fix control: with `CONCERN_STYLE_FRESH` patched back to `"green"` in memory, all five new or changed fresh assertions fail.
- **Documentation review:** `website/content/docs/tuis/minimonitor/reference.md`: level=ok, prose=ok, reader=not-run(not-beginner), claims=ok (basis `monitor_shared.py`, `minimonitor_app.py`). `aidocs/framework/shadow_agent.md`: level=findings:1, prose=findings:1, reader=not-run(untagged), claims=ok. Both findings are left as is: (a) no `depth` field, because aidocs design docs are outside the site's reader-level model; (b) the prose check covered only the edited paragraph, because the rest is pre-existing text. No page was deleted or renamed.
- **Upstream defects identified:** None
