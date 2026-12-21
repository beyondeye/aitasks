---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: style
status: Done
labels: [monitor, tui, ui]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_5
created_at: 2026-12-21 15:51
updated_at: 2026-12-21 17:40
completed_at: 2026-12-21 17:40
archival_id: arc_bb0f968eb3fd08f6
---

## Problem

In the minimonitor companion pane, the narrow "Pick Next Sibling" dialog
(`NextSiblingDialog` with `narrow=True`, `.aitask-scripts/monitor/monitor_shared.py`,
class starting around line 3909) draws its three stacked buttons directly under
the dialog content, with no blank row between them. Seen live in the
`agent-pick-2524_1` window's minimonitor (40x61):

```
  Suggested:   t2524_2: shadow t
  cached description
  Current agent pane will be
  killed (task is Done)
           Pick t2524_2          <- no gap above the buttons
          Choose sibling
              Cancel
```

Wanted: **one blank row between the buttons and the dialog content above them.**

## Where the layout lives

The narrow variant uses the BODY / DOCK model (t2528):
- `#next-sib-body` (VerticalScroll): Current / Suggested lines, plus the frozen
  target and its sitrep badge.
- `#next-sib-bottom-dock` (`dock: bottom`): the status line `#next-sib-status`
  (when present), the frozen-drop checkbox `#next-sib-drop` and its detail line
  `#next-sib-drop-detail` (when a frozen agent is shown), then
  `#next-sib-buttons` (vertical stack, borderless one-row buttons, `margin: 0`).

## Proposed change

- In the narrow CSS, give `#next-sib-buttons` a 1-row top margin
  (`NextSiblingDialog.narrow #next-sib-buttons { ... margin: 1 0 0 0; }`). That
  puts the gap between the buttons and whatever is directly above them: the
  status line, the drop checkbox/detail, or the body when neither is shown.
  Leave the wide variant unchanged.
- Update the CSS comment that calls the dock "ONE docked wrapper ... of at most
  7 rows".

## Row budget (measured headlessly against the current code)

| pane  | variant | dialog | content | body | dock |
|-------|---------|--------|---------|------|------|
| 40x16 | plain   | 13     | 9       | 4    | 5    |
| 40x16 | frozen  | 14     | 10      | 3    | 7    |
| 40x20 | plain   | 13     | 9       | 4    | 5    |
| 40x20 | frozen  | 18     | 14      | 7    | 7    |
| 40x61 | plain   | 13     | 9       | 4    | 5    |
| 40x61 | frozen  | 19     | 15      | 8    | 7    |

- Plain (no frozen agent): the dock grows 5 to 6 and fits at every size.
- **Frozen at 40x16 is the tight case**: the content area (10) is already
  exactly body min-height 3 + dock 7. A spacer row pushes it to 11. The fix has
  to keep every control inside the dialog there. Pick one option, measure it,
  and record the choice in the CSS comment:
  - lower `#next-sib-body` `min-height` from 3 to 2 for the narrow variant
    (check it still reads; the existing tests walk the body with focus/scroll), or
  - drop the spacer only on very short panes (for example with a height-based
    class toggled on resize). This is more machinery, so prefer the first
    option unless it reads badly.

`TaskPickConfirmDialog.narrow` (same file, about line 3486) uses the same
BODY / DOCK model and keeps its buttons margin-free to fit its 7-row budget. Its
dock already starts with a 1-row `#pick-confirm-row` margin. Do not change that
dialog in this task. It is listed only as the precedent for budget comments.

## Tests

- `tests/test_monitor_sibling_row_render.py`
  (`NarrowSiblingDialogHeightTests`): add an assertion that a blank row
  separates the top of the first button from the widget above it. Use
  regions, for example `btn-pick-suggested.region.y` greater than the bottom
  of the status / drop-detail widget, or of the body when neither exists.
  Check it for both plain and frozen at 40x20 and 40x61. Keep
  `test_short_pane_keeps_every_control_inside` green at (40, 16) and (40, 20),
  frozen and plain. `TALL_PANE_MAX_ROWS = 25` still holds (plain 14, frozen 20).
- `tests/test_pick_frozen_drop.py::test_sibling_dialog`: must stay green for
  every size in `SIZES` (body/dock non-overlap and the scroll walk).
- Run the two files plus `tests/test_monitor_unreadable_current_task.py`.

## Verify

Open the minimonitor, follow an agent whose task is Done and has a next sibling,
and press `n`. The buttons should start one row below the "Current agent pane
will be killed" line.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-21T15:18:57Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-21T15:28:55Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-21T15:37:42Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-21T15:40:55Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:0cf57b2b415ebce6

> **✅ gate:risk_evaluated** run=2026-12-21T15:40:55Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2589/risk_evaluated_2026-12-21T15:40:55Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-21T15:42:06Z status=pass attempt=1 type=human
>
> Note: archival:arc_bb0f968eb3fd08f6
