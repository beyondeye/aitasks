---
Task: t2589_minimonitor_next_sibling_dialog_button_spacing.md
Base branch: main
Output branch: main
---

# t2589: one blank row above the narrow "Pick Next Sibling" buttons

## Context

In the minimonitor (40-col companion pane), the narrow `NextSiblingDialog`
draws its three stacked buttons directly under the status line ("Current agent
pane will be killed (task is Done)") or the frozen-drop detail. That makes the
buttons hard to tell apart from the text above them. The fix is one blank row
between the buttons and whatever sits above them, in the narrow variant only.

## Approach (CSS only)

Two narrow-only rules change in `.aitask-scripts/monitor/monitor_shared.py`:

- `NextSiblingDialog.narrow #next-sib-buttons`: add `margin: 1 0 0 0`, the
  spacer.
- `NextSiblingDialog.narrow #next-sib-dialog`: change `max-height` from `90%`
  to **`95%`**. The extra row pays for the spacer on the tight 40x16 frozen
  pane. `height: auto` and the body's `min-height: 3` stay unchanged.

Why the cap and not the floor: the overlap is caused by the **height budget**,
not by `min-height`. Under the 90% cap the spacer alone (with `min-height: 3`
untouched) makes the body **overlap the dock** on short panes (40x14 frozen,
36x15 ticked, 32x15 frozen; the body jumps to 8–12 rows), and the task's
option 1 (`min-height: 2`) overlaps at exactly the same cells. So lowering the
floor fixes nothing. The 95% cap gives back the row the spacer costs, and no
measured cell overlaps. The task's option 2 (a height class toggled on resize)
is more machinery than needed.

## Measured (headless, in-memory patched CSS, frozen/plain, drop ticked/unticked, short and long titles)

Sizes: 40x14, 36x15, 32x15, 36x16, 40x15, 40x16, 40x20, 40x61, 36x20, 32x20.

- Dock height depends on width: 8 rows at 40 columns (frozen, with the spacer).
  At 36 columns it is 9 rows when the drop box is ticked; at 32 columns it is
  9 rows frozen either way, because the frozen status and the detail wrap
  further.

- With the 95% cap, the gap between the first button and the widget above it
  is exactly 1 row in every cell. Every Button/Checkbox stays inside the dialog,
  and body and dock never overlap.
- 40x16 frozen: the dialog is 15 rows, the body 3 and the dock 8, so the body
  keeps its floor of 3. The existing
  `NarrowFitTests._assert_body_and_dock` (`>= 3`) therefore passes unchanged.
- At 40x15 and smaller (frozen), the body falls below 3 rows. That happens at
  **exactly the same cells as today's code**, so the change shrinks no body
  that is ≥3 now. Those cells are outside the existing tests' sizes. They are
  pinned only for containment and no-overlap, never for a body floor.
- Trade-off: a capped dialog leaves about 1 row less exterior margin on short
  panes.
- All five existing layout tests (`NarrowFitTests` ×3 and
  `NarrowSiblingDialogHeightTests` ×2) pass against the patched CSS with
  **no assertion relaxed**.

## Coordination: `monitor_shared.py` is dirty from live t2586

`monitor_shared.py` has uncommitted hunks, around lines 365–530
(`format_concern_cell` / `CONCERN_STYLE_FRESH`). They belong to **t2586**,
which is `Implementing` in a live session (pid 593924). A whole-file commit by
either session would absorb the other's hunks.

## Implementation steps

### Pre-phase (risk mitigations)
1. [gate_shared_monitor_file] Right before the first edit of each file, run
   `git diff --quiet HEAD -- <file>`. For `monitor_shared.py`, also confirm the
   handover: `git show HEAD:.aitask-scripts/monitor/monitor_shared.py | grep -qF 'def format_concern_cell'`.
   Do the test edits first, because those files are clean now. If the
   `monitor_shared.py` gate still fails after them, **stop and ask the user**
   (wait for t2586, or agree an explicit handover). Before the commit, review
   the full `git diff HEAD` of every touched file and confirm it holds only this
   task's hunks.

### Main steps

1. **`tests/test_monitor_sibling_row_render.py`**, focused regression
   assertions. `test_pick_frozen_drop.py` is not changed.
   - `_NarrowSiblingHost`: add a `tick: bool = False` option. When set,
     `on_mount` ticks `#next-sib-drop` after the push, which shows the ticked
     drop detail. `_regions` also returns `#btn-pick-suggested`'s region and the
     region of the widget directly above the buttons: `#next-sib-drop-detail`,
     else `#next-sib-status`, else the body.
   - Extend `test_short_pane_keeps_every_control_inside` to the reproduced
     short panes: sizes `(40,14), (36,15), (32,15), (36,16), (40,15), (40,16), (40,20), (36,20), (32,20)`
     × plain / frozen / frozen-ticked. Keep its existing assertions (control
     count, every control inside the dialog, body not overlapping the dock).
   - New `test_blank_row_separates_buttons_from_content`: for (40,20) and
     (40,61) × plain / frozen / frozen-ticked, assert
     `pick.y == above.bottom + 1`, so exactly one blank row separates them. Also
     cover (40,16), the tight case the cap exists for.
   - New `test_tight_frozen_pane_keeps_the_body_floor`: (40,16) frozen,
     unticked and ticked, assert `body.height >= 3`. This is the 95% cap's
     purpose, pinned in the file that owns the dialog's geometry.
   - Update the `TALL_PANE_MAX_ROWS` comment to the measured heights at 40x61:
     plain 14, frozen 20. 25 still holds.

2. **`.aitask-scripts/monitor/monitor_shared.py`** (gated):
   - `NextSiblingDialog.narrow #next-sib-dialog { width: 90%; min-width: 30; height: auto; max-height: 95%; … }`
   - `NextSiblingDialog.narrow #next-sib-buttons { layout: vertical; height: auto; margin: 1 0 0 0; }`
   - Rewrite the narrow-variant comment:
     - "ONE docked wrapper (t1563) of at most 7 rows" becomes "ONE docked
       wrapper (t1563): 8 rows at 40 columns with a frozen agent, more on
       narrower panes, where the frozen status and detail wrap (9 measured at
       36 and 32 columns)". The first button sits one blank row below whatever
       precedes it (the status line, or the drop box and its detail).
     - "capped at 90% of the pane" becomes 95%.
     - Record the budget and its cause: at 40x16 with a frozen agent, the 95%
       cap leaves 11 content rows: dock 8, body 3 (its floor). Under the old
       90% cap, the spacer's extra row left too little height and the body
       overlapped the dock on short panes. Lowering the body's min-height does
       not help, because the shortfall is in the height budget.
     - Add no new task IDs in comment text (CLAUDE.md). The existing
       `t1563` / `t2528` references stay.
   - The wide variant stays unchanged.

3. No doc changes. The website and aidocs do not describe this dialog's row
   layout, and no screenshot marker shows it (checked with grep).

## Verification

- Pre-fix control: run the edited `tests/test_monitor_sibling_row_render.py`
  **before** step 2. Expected result: the spacer test fails (`gap=0`) and the
  40x16 body-floor test passes today (body 3) but would fail under margin-only.
  The extended containment cases pass both before and after, as regression
  guards; they fail under the rejected min-height-2 option.
- After step 2:
  - `python3 tests/test_monitor_sibling_row_render.py`
  - `python3 tests/test_pick_frozen_drop.py` (unchanged, must pass)
  - `python3 tests/test_monitor_unreadable_current_task.py`
  - Use `~/.aitask/venv/bin/python` if the system python lacks textual.
- Manual (task's Verify section): in the minimonitor, follow an agent whose
  task is Done and has a next sibling, then press `n`. The buttons should start
  one row below the "Current agent pane will be killed" line.

## Step 9

Post-implementation: commit with
`style: Add a blank row above the narrow next-sibling dialog buttons (t2589)`,
naming the paths only, after the pre-phase diff review. Then archive per Step 9
of the task workflow (current branch, `main`).

## Risk

### Code-health risk: low
- The edit lands in `monitor_shared.py`, which has uncommitted hunks from
  live t2586. A whole-file commit by either session could absorb the other's
  hunks · severity: low (residual — addressed by inline pre-phase gate_shared_monitor_file) · → mitigation: inline pre-phase gate_shared_monitor_file
- The 95% cap leaves about 1 row less exterior margin around a capped dialog
  on short panes. This is cosmetic, and the measured sweep shows no control
  clipped and no overlap · severity: low · → mitigation: none

### Goal-achievement risk: low
None identified.

### Planned mitigations
- inline-pre · gate_shared_monitor_file · inline_risk: low · added_complexity: low · clean-vs-HEAD + handover gate before the first edit of each file; full-diff ownership review before the path-scoped commit

## Implementation progress

- [x] Pre-phase `gate_shared_monitor_file`: the test file was clean vs HEAD at its
  first edit. `monitor_shared.py` was blocked first by t2586 (landed b5abe3ffb)
  and then by t2556, a second live writer whose hunks were at lines ~1750–2410.
  Edited only after the user reported t2556 landed (2403700dc), the gate read
  clean vs HEAD, and t2556's async-gateway hunks were confirmed in HEAD.
  Pre-commit diff review: both files hold only this task's hunks.
- [x] Step 1 (tests). Deviation: the drop box is ticked inside `_regions` after
  the dialog mounts, not through a `_NarrowSiblingHost` option. The host's
  `on_mount` runs before the pushed dialog's widgets exist.
- [x] Step 2 (CSS + comment) as planned.
- Pre-fix control: against the old CSS only the 9 blank-row subtests failed.
  The tests also tell the CSS options apart: margin-only (90%) and
  `min-height: 2` each fail 5 short-pane overlap subtests and 2 body-floor
  subtests; the 95% cap passes them all.
- Verification: test_monitor_sibling_row_render (18), test_pick_frozen_drop (53,
  unchanged by this task), test_monitor_unreadable_current_task (25), plus the
  other suites that reference the dialog: test_monitor_markup_literal_sinks,
  test_monitor_pick_launch_sites, test_sitrep_next_sibling and
  test_task_info_title_fallback. All OK.

## Final Implementation Notes
- **Actual work done:** The narrow `NextSiblingDialog` gets `margin: 1 0 0 0` on
  `#next-sib-buttons` (one blank row above the first button) and a dialog
  `max-height` of 95% instead of 90%. The CSS comment now records the per-width
  dock budget (8 rows at 40 columns with a frozen agent, 9 at 36/32) and why
  the cap pays for the spacer. Tests: a blank-row assertion, a 40x16
  frozen body-floor assertion, a short/narrow pane sweep (9 sizes × plain,
  frozen, frozen-ticked), and corrected `TALL_PANE_MAX_ROWS` measurements.
- **Deviations from plan:** The original plan lowered the narrow body
  `min-height` to 2 and relaxed `NarrowFitTests._assert_body_and_dock` for the
  sibling dialog. Two plan reviews replaced that with the 95% cap. A wider
  size sweep showed the spacer overlaps the dock under the 90% cap whatever
  the floor, so the shortfall was in the height budget. `tests/test_pick_frozen_drop.py`
  is unchanged. In the tests, the drop box is ticked in `_regions` after mount,
  not through a host option.
- **Issues encountered:** `monitor_shared.py` was dirty from two other live
  tasks in turn (t2586, then t2556). The CSS edit waited for t2556's commit
  2403700dc and an explicit handover from the user. During Step 8 I skipped the
  doc-review round's `--mark-presented` step, so the commit check returned
  `SCOPE:never_presented`. I finished the round and asked for approval again
  before committing.
- **Key decisions:** Cap over floor. In Textual, the body's `max-height: 100%`
  overrides its `min-height`, so a lower floor changes nothing at 40x16 and
  still overlaps on shorter panes. The 95% cap leaves the body below 3 rows
  only at the same (size, variant) cells where the 90% code already did.
- **Documentation review:** No documentation changed.
- **Upstream defects identified:** None
