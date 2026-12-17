---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [monitor]
gates: [risk_evaluated]
anchor: 1913
followup_kind: upstream_defect
created_at: 2026-12-18 00:23
updated_at: 2026-12-18 00:23
---

## Origin

Spawned from t1925 during Step 8b review (split out of t2578, which keeps the
unrelated archive-script defect).

## Upstream defect

- `.aitask-scripts/monitor/frozen_fleet_dialog.py:64` — `"bold bright_blue"` is a Rich colour name Textual cannot parse, so the style is silently inert; fails `tests/test_textual_markup_colours.py::test_no_unparsable_style_token_outside_the_waivers`

## Diagnostic context

t1925's full Python-suite run had one non-flaky failure,
`test_textual_markup_colours`, pointing at the `"gone": "bold bright_blue"`
style in `frozen_fleet_dialog.py`. The style came in with t2570 (commit
7fb93df56), which styled the frozen agents dialog. It predates t1925 and is
unrelated to it.

## Suggested fix

Replace `bright_blue` with a hex colour Textual parses (for example a value
from the monitor palette in `monitor_shared.py`), then confirm
`tests/test_textual_markup_colours.py` passes.
