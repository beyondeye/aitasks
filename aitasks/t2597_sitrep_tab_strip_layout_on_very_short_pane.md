---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [sitrep, ui]
gates: [risk_evaluated]
anchor: 2583
followup_kind: upstream_defect
created_at: 2026-12-21 19:13
updated_at: 2026-12-21 19:13
---

## Origin

Spawned from t2583 during Step 8b review.

## Upstream defect

- `tests/test_sitrep_tui_app.py:2212 — at a 30×9 pane the short-pane tab-strip test fails its strip-layout equality check (not the overflow check); ItemTabStrip's drawn layout may diverge from strip_segments() when the screen is very short (unverified root cause)`

## Diagnostic context

t2583 split the sitrep TUI's header into one-row title and status widgets, so
the header no longer wraps. The tab-strip test
`TabTests.test_a_short_pane_that_scrolls_keeps_every_tab` (formerly
`..._with_a_wrapped_header_...`) relied on the wrapped header to overflow the
main screen and force a scrollbar. It now forces the overflow with
`OVERFLOW_SIZE = (30, 12)`.

While choosing that size, the test was run at 30 columns and each height
8–16, by overriding `TabTests.OVERFLOW_SIZE` from a scratch script:

- 8, 10, 11, 12, 13: pass;
- 14, 15, 16: fail on the overflow assertion (expected: the stack no longer
  overflows);
- **9: fails on a different assertion**, the equality between
  `strip.drawn_text` and the layout `widgets.strip_segments(...)` computes for
  `strip.size.width` (the output showed a diff of the two segment strings).

So at 30×9 the strip's drawn text does not match the layout for its measured
width, although at 8 and 10 it does. The root cause is not established: it may
be a stale width (the strip drew before a scrollbar appeared or vanished at
that exact height), a settle race in the test's `settle()` helper, or a real
layout bug in `ItemTabStrip` (`.aitask-scripts/sitrep_tui/sitrep_tui_widgets.py`).

## Suggested fix

Reproduce at `run_test(size=(30, 9))` with the
`test_a_short_pane_that_scrolls_keeps_every_tab` body, print `strip.size`,
`strip.drawn_text` and the expected layout after each settle, and decide
whether the widget redraws too early on a width change (fix the widget) or the
test reads the strip before it settled (fix the helper).
