---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: style
status: Done
labels: [sitrep, ui]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_5
created_at: 2026-12-21 10:40
updated_at: 2026-12-21 19:15
completed_at: 2026-12-21 19:15
archival_id: arc_2fd9e7aafe9c9bc2
---

## Problem

The sitrep TUI's main screen is a vertical stack. The top part is:

1. a title line, `Sitrep · <repo root>`
2. a status line: item counts, `read <time>`, the agent's state, `refreshed …`
3. a scrollable situation pane (the per-direction situation text)
4. the item-type tab strip

Parts 1, 2 and 3 look the same, so at first glance you cannot see where one
ends and the next begins.

## Where it comes from

- `.aitask-scripts/sitrep_tui/sitrep_tui_app.py`, `SitrepApp.CSS` and `compose()`
  (around lines 896–1006):
  - Parts 1 and 2 are a **single** `Static` (`#st-header`). `_render_header()`
    writes it as `f"Sitrep · {root}\n{state} · {tail}"` on one `$boost`
    background, so nothing separates the title from the status.
  - Part 3 is `#st-situation`, a `VerticalScroll` with `height: auto;
    max-height: 6`. It has no background, border or title. `_render_situation()`
    writes each direction as a raw `#### <slug>` line followed by its text, so
    the "heading" is the same plain text as everything around it.
- The tab strip (`ItemTabStrip`, `sitrep_tui_widgets.py`) uses `$panel`, and
  the error banner (`#st-banner`) uses `$error 30%`. Those two already stand
  out.

## Goal

Make each zone recognisable at first glance:

- Split the title and status into **separate widgets**, and style them
  differently (for example a bold or accent title row and a dimmer status row).
  Keep the existing text content.
- Give the situation pane its own identity: a border or a distinct background,
  and a title naming what it is (for example "Situation" with the direction
  count). Render each direction slug as a real heading (bold or accent) instead
  of a literal `####`.
- Keep the vertical budget. Each of the title and status takes one row (cut
  with an ellipsis rather than wrapping). The situation pane stays capped at
  `max-height: 6` including any border. On a short pane the list still gets
  most of the rows.
- Keep the existing behaviour: `s` toggles the situation pane, the pane stays
  hidden on the Directions tab, and the banner still appears only on errors.
- Use theme variables (`$boost`, `$panel`, `$accent`, …), not hard-coded
  colours, so every theme works.

## Tests and docs

- `tests/test_sitrep_tui_app.py` and `tests/test_sitrep_tui_actions.py` query
  `#st-header` / `#st-situation`. Update them to the new widget ids and add a
  check that the title and status are distinct widgets.
- Follow `aidocs/framework/tui_conventions.md`.
- `website/content/docs/tuis/sitrep/` (how-to "How to Read the List",
  reference): update any description of the header. If a screenshot marker
  covers the main screen, refresh it (see
  `aidocs/framework/docs_screenshots.md`).

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-21T15:45:05Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-21T16:00:26Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-21T17:12:58Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-21T17:15:45Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:37e8bbb33025be9a

> **✅ gate:risk_evaluated** run=2026-12-21T17:15:45Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2583/risk_evaluated_2026-12-21T17:15:45Z-risk_evaluated-a1.log`
