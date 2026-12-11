---
Task: t2448_fix_followup_kind_revert_advice.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2448 — Drop the "revert" advice from the Follow-up row's blocked notice

## Context

t2439 added a pending-edit guard for Depends/Verifies removal in Task Detail
(`_removal_blocked`, `.aitask-scripts/board/board_detail_screen.py:244`). Its
review rejected "revert" in that warning: Task Detail's **Revert** runs
`git checkout` on the task file. That also throws away unrelated unstaged
changes, and the button is disabled when the only changes are the ones pending
in the form. So t2439 says: "Save your pending changes first, or close and
reopen Task Detail to discard them".

`FollowupKindField` checks the same `has_unsaved_edits()` state but still says
"Save or revert":
- row hint `board_detail_screen.py:816`: `"  (save or revert pending edits first)"`
- Enter notice `board_detail_screen.py:829`: `"Save or revert your pending changes first — setting a follow-up kind writes immediately and reloads this screen."`

The board reference page (`website/content/docs/tuis/board/reference.md:199`)
quotes the old hint and also says "Save or revert first".

## Measured row budget (review concern 2)

Probe: the real `KanbanApp` under `run_test`, Task Detail open on the
`risk_mitigation` fixture, `FollowupKindField.content_region.width`:

| terminal cols | 80 | 90 | 100 | 106 | 120 | 160 |
|---|---|---|---|---|---|---|
| row content width | 51 | 59 | 67 | 71 | 83 | 115 |

Without the hint, the row (`"  Follow-up: ▲ <label>"`) takes 30 cells for
"risk mitigation" (15 chars). The longest label, "verification failure"
(20 chars), needs 35. So at 80 columns, a hint for the longest label has
51 − 35 = **16 cells** including its two leading spaces.

- `"  (save or revert pending edits first)"` (38): this is the old hint. It
  already clips the longest label below about 110 columns.
- `"  (save first, or reopen to discard edits)"` (43): clips risk_mitigation at
  106, as the reviewer reproduced. Rejected.
- `"  (save, or reopen to discard edits)"` (37): clips the longest label at 106.
  Rejected.
- **`"  (save first)"` (14)**: fits every label at 80 columns (35 + 14 = 49 ≤ 51).
  **Chosen.** The row stays a short pointer. The full remedy, including the
  discard path, goes in the Enter warning and the guide.

## Steps

1. **Share the remedy wording** (`board_detail_screen.py`, next to
   `_removal_blocked`). Add:
   ```python
   # The remedy for an immediate-write action blocked by pending form edits.
   # Never "revert": Task Detail's Revert runs `git checkout` on the file,
   # discarding unrelated unstaged changes, and is disabled when the only
   # changes are pending in the form (t2439, t2448).
   _PENDING_EDITS_REMEDY = ("Save your pending changes first, or close and "
                            "reopen Task Detail to discard them")
   ```
   `_removal_blocked` then uses
   `f"{_PENDING_EDITS_REMEDY} — removing an entry writes immediately and reloads this screen."`.
   That string is byte-identical to today's, so
   `tests/test_board_audit_defect_fixes.py:314-315` keeps passing unchanged.

2. **Enter notice** (line ~829): use
   `f"{_PENDING_EDITS_REMEDY} — setting a follow-up kind writes immediately and reloads this screen."`
   with severity `warning`, unchanged. This is where the full remedy lives.

3. **Row hint** (line ~816): `out.append("  (save first)", style="dim")`.
   Add a short comment explaining that the hint stays at 14 cells or fewer so
   the longest label fits at 80 columns, and that the full remedy is in the
   Enter warning.

4. **Tests** (`tests/test_board_detail_followup_kind.py`):
   - :185 and :355 → `assertIn("(save first)", plain)` and
     `assertNotIn("revert", plain.lower())`.
   - :378 → `assertIn("Save your pending changes", msg)`,
     `assertIn("close and reopen", msg)`, and
     `assertNotIn("revert", msg.lower())`. This is the same shape as
     `test_board_audit_defect_fixes.py:314-315`.
   - **New fit test** in `FollowupKindNarrowWidthTests`,
     `test_blocked_hint_fits_every_label_at_80_columns`:
     1. Open Task Detail on RISK at `size=(80, 40)` and dirty the screen with
        `cycle_next` on `#cf_priority`, the same path as `_dirty`.
     2. Assert the composited screen text (`_screen_text`) contains the whole
        `"(save first)"`. That checks what is actually drawn.
     3. Read `field.content_region.width` from the live widget.
     4. For **every** kind in `FOLLOWUP_KINDS`, build a
        `FollowupKindField(kind, …, read_only=False)`, set `blocked = True`,
        and assert `render().cell_len <= that width`. This covers the labels
        that have no fixture, including the longest one, against the measured
        width rather than a hard-coded number.
     5. Negative control in the same test: the old 38-cell hint on the longest
        label must exceed the width, so the check can actually fail.

5. **Docs** (`website/content/docs/tuis/board/reference.md:199`): change the
   bullet's tail to: "…So the row is inert while those fields have unsaved
   edits: it shows `(save first)`, and pressing `Enter` explains why. Save your
   changes first, or close and reopen the dialog to discard them, then set the
   kind." This quotes the final hint and matches the Depends/Verifies wording
   at :907-908.

6. **Commit safety.** The commit itself goes through the workflow's **Step 8**
   guarded code commit, not a command of our own. That means the
   `doc-review.md` `## Commit check` first, then
   `aitask_doc_review.sh guard 2448 --committing website/content/docs/tuis/board/reference.md -- <documentation set>`,
   with `git commit -F - -- <paths>` chained behind it. The guard is what proves
   the guide being committed is still the revision the user approved. An
   ownership diff check cannot show that.
   Before that guarded commit, also run an **ownership check**.
   `git commit -- <paths>` commits each named path's **working-tree** content,
   not the index, so hunk staging (`git apply --cached`) cannot keep another
   session's edits to the same file out of the commit. Right before the guarded
   commit, run `git status --short` and `git diff HEAD --` on the three edited
   paths (`board_detail_screen.py`, `test_board_detail_followup_kind.py`,
   `reference.md`) and confirm every hunk is ours. The page is clean today,
   because the Trails edits were committed in 4a2af1ab2.
   - If every hunk is ours, run the Step 8 guarded commit
     (`bug: Drop the revert advice from Task Detail's Follow-up row (t2448)`),
     then the plan commit with `aitask_task_commit.sh`.
   - If a foreign hunk appears in a path we touch, **do not commit from the
     shared tree**. Stop and ask the user. The fallback is an isolated checkout:
     a `git worktree` at HEAD, apply only our diff there, run the same guarded
     commit, then fast-forward.
   - Archival happens in Step 9, not here.

## Verification

- `~/.aitask/venv/bin/python -m pytest tests/test_board_detail_followup_kind.py tests/test_board_audit_defect_fixes.py -q`
  must pass. The new fit test includes its own negative control.
- `grep -rn "or revert" .aitask-scripts/board/ website/content/docs/tuis/board/`
  should find no Task Detail hits.
- `cd website && python3 check_links.py --build` because a docs page was edited.
- Step 8 does the documentation review, the approval prompt, the commit check
  and the guarded code commit, then the plan commit (see step 6). Step 9
  (Post-Implementation) handles archival only.

## Risk

### Code-health risk: low
- None identified. The change is string edits plus one shared constant, and the
  t2439 message is byte-identical. The one shared-file commit hazard is handled
  by step 6's pre-commit diff check.

### Goal-achievement risk: low
- A shorter hint carries less of the remedy · severity: low · → mitigation:
  covered in-plan. The Enter warning and the guide carry the full remedy, and
  the fit test pins the hint at 80 columns for every label.

## Implementation progress

- Steps 1–5 done as planned. One addition: the two read-only negative
  assertions (`assertNotIn("pending edits", …)` at the old :179/:193) would
  have passed vacuously once the old hint was gone, so they now check
  `assertNotIn("(save first)", …)`.
- Verification: `pytest tests/test_board_detail_followup_kind.py
  tests/test_board_audit_defect_fixes.py` → 74 passed. The grep for
  "or revert" in board code and the board docs finds nothing.
  `check_links.py --build` → SWEEP: PASSED.

## Change request 1 (review concern: narrow-width test measured unfocused)

- Confirmed: at 80 columns the row is 52 cells unfocused and 51 focused (the
  focus style takes a cell), so the fit test measured the wider state. A
  52-cell row would pass it and still clip when the user focuses it.
- Fixed: the test now focuses the row, settles, asserts `has_focus`, then
  measures the width and the composited strip. Re-run: 74 passed. The shipped
  hint uses at most 49 cells, so it fits.
- No documentation touched by this change.

## Final Implementation Notes
- **Actual work done:** Added `_PENDING_EDITS_REMEDY` in `board_detail_screen.py`
  and used it in both blocked-edit warnings. The t2439 removal warning is
  byte-identical; the Follow-up row's Enter warning now says "Save your pending
  changes first, or close and reopen Task Detail to discard them — setting a
  follow-up kind writes immediately and reloads this screen." The Follow-up
  row's blocked hint is now `(save first)`. Updated the test pins, added
  "no revert" assertions and an 80-column fit test with a negative control, and
  updated `website/content/docs/tuis/board/reference.md:199`.
- **Deviations from plan:** (1) The two read-only negative assertions
  (`assertNotIn("pending edits", …)`) would have passed vacuously once the old
  hint was gone, so they now check `(save first)`. (2) Change request 1: the fit
  test measures the row focused (51 cells at 80 columns, against 52 unfocused).
- **Issues encountered:** Plan review found two problems with the first draft.
  `git apply --cached` hunk staging does not isolate a commit, because
  `git commit -- <paths>` takes working-tree content. And the first proposed
  hints clipped at 106 columns. Measuring the real row width settled the hint;
  the commit goes through the Step 8 documentation guard after an ownership diff
  check.
- **Key decisions:** The row hint is a 14-cell pointer, `(save first)`, so the
  longest label ("verification failure") fits at 80 columns. The full remedy,
  including the discard path, lives in the Enter warning and the reference page.
  The fit test reads the live widget width instead of hard-coding a number.
- **Documentation review:** website/content/docs/tuis/board/reference.md:
  level=ok, prose=ok, reader=not-run(not-beginner), claims=ok (basis
  board_detail_screen.py; Close dismisses without saving, so a reopen re-reads
  disk). 0 unresolved. Other sessions' doc pages were excluded at the user's
  Doc-scope answer.
- **Upstream defects identified:** None
