---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [monitor, ui]
file_references: [.aitask-scripts/monitor/frozen_fleet_dialog.py:64]
premise_baseline: 7fb93df56df9eb809cf0f0f0b8c53bbe30f6c07d @ 2026-12-17 12:22
created_at: 2026-12-17 12:22
updated_at: 2026-12-17 12:22
---

## Problem

`tests/test_textual_markup_colours.py::MarkupColourScanTests::test_no_unparsable_style_token_outside_the_waivers`
fails on main:

    .aitask-scripts/monitor/frozen_fleet_dialog.py:64 [bright_blue] in MODULE

The line (`"gone": "bold bright_blue", "stranded": "bold red",`) landed with
commit 7fb93df56 (t2570, archived). `bright_blue` is a Rich xterm colour name
that Textual cannot parse, so the style is silently inert: the span keeps the
string, but the compositor paints the default foreground and drops `bold`.

Found while running the full Python suite for t2564; this task does not touch
the file.

## Fix

Replace `bright_blue` with a colour Textual parses (a CSS name or hex literal),
as the test's own remedy text describes (`bright_cyan -> cyan`,
`dodger_blue1 -> #1e90ff`; never `ansi_<name>`, which remaps per theme). If the
exact shade matters, use hex and say why at the call site
(see `monitor_shared.STATE_STYLE_DONE`).

## Verification

- `python3 -m pytest tests/test_textual_markup_colours.py -q` passes.
- The frozen agents dialog (`F` in monitor / minimonitor) shows the `gone`
  state in the new colour, bold.
