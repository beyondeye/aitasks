---
Task: t2608_shadow_concern_ids_always_and_highlighted.md
Base branch: main
Output branch: main
plan_verified: []
---

# Plan: shadow concerns always carry a visible id (t2608)

## Context

Only the `>ct` triage numbers concerns. The four reviews (`>pc`, `>pa`, `>d`, `>i`) do not, so the user cannot match an explanation (and its `In plain words:` line) to a picker row. Where an id does exist, it is dim text buried after the priority badge, and the wrong row is easily picked.

After this change every review numbers its concerns, the prose list and the block show the same number, and the picker shows it highlighted next to the checkbox. Numbering mistakes by the agent never break selection and never lose text.

Probed on today's parser:
- `- 5 [high | b] y` after another item is glued onto that item's body, and nothing is reported.
- The first item also inherits that row's trailer: an `informational` concern turns `blocking` and forwards both bodies. `5. [high | b] y` does the same.
- The same row after an unclosed bracket fabricates one concern out of two.
- `- [5 | high | b] y` parses as priority `low`, region `high | b`; the `5` is lost.

## Decisions

1. **Id lifetime.** Ids are per block: 1..N in emitted order, assigned after rejection suppression. A recheck round numbers from 1 again, so an id is never a cross-round identity. Prose about an earlier round's concern names it by meaning, or as "round 2's concern 3".
2. **Suppression comes before numbering.** Producers consult the store before writing the prose list. A suppressed concern gets no number and appears only in the `Suppressed N …` line.
3. **Id grammar** (start of region): optional `#` or `(`, 1–99 without a leading zero, optional single letter, optional `)` `.` `:`, then whitespace or end of region. It is displayed normalized (`#3`, `3.`, `(3)` → `3`; `4A` → `4a`). `404 handling`, `3-way merge` and `2,5 x` are never ids.
4. **Decided per block, strongest evidence first.** A *candidate* is a row whose region starts with the id grammar.
   1. **Triage block:** the line directly above the opening fence is `Review: concern triage` (also when a renderer reflows it onto the fence row). `>ct` numbers every row, so every candidate is an id. This covers a lone surviving `2 verification`.
   2. **Majority:** more than half of the rows are candidates, and there are at least two.
   3. **Tie or single row:** at least half of the rows are candidates, and one of them carries strong evidence: a triage tag (`rec|swap|drop|ask`) after the id, or the block's first row is a bare `1`. So `1 validation` + `storage` is numbered, and `storage` shows the missing-id placeholder.
   4. Otherwise nothing is an id and the block renders exactly as today. `2 phase commit` + `verification`, or a lone `2 phase commit`, stays plain text.
   - Accepted residual: a legacy block whose first row is titled `1 GiB limit` can read as id 1, and a row that lost its id but starts with a number reads as that id. No text is lost, and `!` marks a clash.
5. **`region` stays as emitted.** Only the derived id and the display label are new. The payload, the store lines and the draft description keep the id.
6. **`- [5 | high | label]`** is recovered as priority `high`, region `5 label`. Today that row forwards as `- [low | high | label]`, which drops the 5 and lowers the priority, so the canonical form is the lossless one. It applies only when the first field is id-shaped and the second is exactly `high|medium|low`.
7. **Id outside the bracket becomes its own concern when that is certain; otherwise it stays body text and is reported.** Isolating the row is what stops it from changing the previous concern.
   - **Shapes:** `- 5 [high | label] body` (the block's own glyph) and the dashless `5. [high | label] body` / `5) …`, with a closed priority and the whole bracket on one row. Both are read as `- [high | 5 label] body`.
   - **Certain** means the row cannot be wrapped prose: either no concern precedes it in the block, or the concern before it already ends in a complete trailer with a `Disposition:`. The trailer is by contract the last thing in a body. One rule covers both shapes.
   - **Uncertain:** everything else (unfinished prose before it, the other glyph, an unknown priority, a split bracket). The row is never promoted. It stays body text, unmodified, and is counted in the "could not be parsed" banner and listed under `u`. A body that quotes `- 5 [high | label] …` at a wrap therefore stays one concern with its own disposition.
   - Accepted residual: when the concern before a genuine malformed row has no disposition trailer, the row is reported but not separated.

## Shared-file checks

Other sessions edit this checkout. The earlier edits to `monitor_shared.py` have landed (f0ca8e92a) and it is clean. `website/content/docs/tuis/minimonitor/how-to.md` currently has another session's uncommitted edits.

- **Before the first edit of each file, and again before the commit**, run `git status` and `git diff` on it. Every hunk must be this task's.
- For a file another session has open: do the other files first, and edit it once theirs has landed. If it is still open when everything else is done, stop and ask.
- Commit with the workflow's ordinary guarded, path-scoped `git commit -- <paths>`. Never stash or restore another session's edits.

## Implementation

### Pre-phase (risk mitigations)

1. [pin_idless_picker_render] Before editing any row code, add a characterization test to `tests/test_concern_picker_modal.py`. It pins the composited rows, height classes and `xshort`/`xnarrow` state of id-less blocks at widths 24, 30, 40, 80 and 120, for rows with and without an impact vector, with and without a region, and with the `≠` mark. Record the expected values from the unmodified code, see it pass, and keep them unchanged through the whole task.

### Main steps

1. **Parser: `.aitask-scripts/monitor/concern_parser.py`**
   - Add `_REGION_ID` (decision 3) and a pure `split_region_id(region) -> (id, rest)`.
   - Append `concern_id: str = ""` as the **last** `Concern` field, since about 40 call sites are positional. Add a method `display_region()`: the region without its id when `concern_id` is set, otherwise the region unchanged.
   - Add `_assign_ids(concerns)` (decision 4), called once at the end of `_scan_items`. Every entry point then agrees.
   - Add a line-local pre-pass that rewrites the `[5 | high | label]` shape (decision 6) to the canonical marker before `_yield_table`, `_block_glyph` and the split rejoin run, so all of them see one grammar. The original lines are kept: a row that ends up as body text or in a report uses the original.
   - In the scan loop, promote an outside-bracket row (decision 7, both shapes) only when there is no current item, or its body, joined so far, ends in a complete trailer with a disposition. This is decided here and not in the pre-pass, because it depends on the preceding body.
   - Add `_ID_OUTSIDE_LIKE` for the uncertain rows: reported, including when a split rejoin consumed them, and a stop in `_join_split_marker`.
   - Extend `_STRUCTURAL_START` with both forms, so `read_raw_concerns` (the minimonitor card count) counts the same items as the picker.
   - Read the triage label from the text above the last opening fence and pass it to `_assign_ids`.
   - Add `concern_already_recorded(concern, stored_lines)`:
     - current concern **without** an id: exact whole-line match, as today;
     - current concern **with** an id: same priority, same body, and `display_region()` equal to the stored region either as stored or with one id stripped.
     - Residual, documented: a stored numeric title whose number was never an id (`2 phase commit`) also matches a current `1 phase commit` with an identical body and priority.

2. **Spin-off: `monitor_shared.py`**
   - `_spawn_concern_tasks` uses `concern_already_recorded(...)` against the `spinoff` store entries. No store metadata and no migration.
   - `build_spinoff_name` receives `concern.display_region()`.
   - What is written to the store and the draft stays `concern_marker_line`.
   - Triage *tags* still defeat the match (`3 swap x` vs `3 x`). That is documented, not fixed: a tag is not the id.

3. **Picker row: `_ConcernRow`**
   - New keyword arguments `id_width: int = 0` and `duplicate_id: bool = False`. With `id_width=0` the row is byte-identical to today.
   - With ids, `_prefix_seg` renders `□ 2a HIGH ` instead of `□  HIGH `: mark, space, id padded to `id_width`, space, badge, space. Typical cost is 1–2 cells more prefix and 2–3 cells less region.
   - The id is `[bold reverse]`, so it stands out in any theme and on the focused row. A duplicate id gets a yellow `!` right after it. A missing id shows a dim `?`.
   - `_region_seg` uses `display_region()` when `id_width > 0`. In that mode the region budget floor is 4 instead of 6 and the `(no region)` placeholder is truncated too, so line 1 still fits the 18-cell row of a 24-column pane.
   - The layout choice and both region budgets already read `_prefix_seg().cells`, so they follow. `_NARROW_PREFIX_COLS` stays the id-less bound; update its comment.
   - The modal computes `id_width` (widest id plus its `!`) and the duplicate set once per block. Rows are still selected, forwarded, rejected and spun off by `original_index`.

4. **Family spacing: `ConcernPickerModal`**
   - A pure helper finds, within one section, runs of consecutive rows with the same number that contain a lettered id and at least two rows. The last row of such a run gets a `family-end` class (`margin-bottom: 1`), unless it is the section's last row.
   - It is a margin, not a widget, so navigation and child counts do not change.
   - The gaps sit inside the scrolling list, which the size tiers count only by its `min-height`. They therefore cannot move the help line or the tiers.
   - Shown all-or-nothing, only when the measured list viewport can seat the block's tallest family, its gap and the next row. At 40x20 that drops them; in a tall pane they show even when the list scrolls.
   - Applied after the fit tier has settled and re-evaluated when a row changes its height class. Once dropped, they stay dropped until the screen size changes, so a scrollbar cannot make them flicker.

5. **Producers: `.claude/skills/aitask-shadow/`** — `plan-challenge.md`, `plan-assumptions.md`, `plan-diagnose-errors.md`, `impl-challenge.md`
   - Prose-list step: start each item with its id, the same one its block row carries. In `plan-assumptions.md` only the dangerous assumptions reach the block, so only those are numbered; the others are plain bullets.
   - Suppression directive: consult the store before writing and numbering the list.
   - `region` rule: `<n> <label>`, for example `[high | 2 file.ext:120]`, with the whole region still ≤ ~30 characters, id included. Never outside the bracket, no `#` and no punctuation.
   - Number the example rows, and the bracket in the OpenCode code-span rule.
   - `impl-challenge.md`: tentative-ownership items continue the same numbering, and a tier's cap is applied before numbering.
   - Keep the edits small and identical in wording, because t2468_1 will measure this text.

6. **Triage and format docs**
   - `concern-triage.md` §3: reuse the ids the block shows; count positions only for a block without ids. §2: reword "the ids you add change the line".
   - `concern-format.md`: "Concern markers" gets the id convention, lifetime, near misses, the outside-bracket handling and the `[5 | high | …]` recovery. The `Review: concern triage` label is now read by the parser, so the "Nothing parses it" sentence and the `Prose around the block` section change; the other labels stay unparsed. "Triage blocks" and "Rejected-concern suppression" get the corrected spin-off check. `Concern` now carries an id, but it is a label and never a key.
   - `round-preamble.md`: one sentence on naming earlier concerns (decision 1).

7. **Framework and website docs**
   - `aidocs/framework/shadow_agent.md`: "Cost-benefit triage" (ids, the spin-off check) and "Spin-off triage arm" (name, dedupe).
   - Website: `skills/aitask-shadow.md`, `tuis/minimonitor/how-to.md`, `workflows/shadow-agent.md`. Also `tuis/monitor/reference.md` "Rows": the task does not list it, but it owns the row layout that changes here.

8. **Tests**
   - `test_concern_parser.py`: grammar table; near misses; gaps and out-of-order ids; `[5 | high | …]`; region and payload byte-exact.
     - Numbering: `1 validation` + `storage`; a lone `2 verification` with and without the triage label (also reflowed onto the fence row); `2 phase commit` alone and beside `verification`; minority blocks.
     - Outside-bracket rows, glyph and dashless: an `informational` concern followed by a `blocking` malformed row. Assert the first concern's exact body, disposition and payload, the second concern, and the warning list. A malformed row as the block's first item is recovered. **Wrap-collision regression:** the exact quoted `- 5 [high | label] …` and `5. [high | label] …` shapes inside unfinished prose give one concern with its original disposition and body, plus the warning. Other uncertain rows and genuine wrapped prose stay in the body byte for byte, with the warning. The raw-capture tally equals the picker's count.
     - Already recorded: `2 phase commit` and `3 phase commit` stay distinct when unnumbered; a stored legacy `2 phase commit` matches the current `1 2 phase commit`; ordinary renumbering matches; a different body or priority does not.
     A producer guard with a negative control checks that each producer states the numbering rule in both the prose and the region rule. Update the test near line 4924 that pins the old whole-line match.
   - `test_concern_picker_modal.py`: id column, alignment, the partial-numbering and lone-survivor blocks from the parser tests, `?`, `!`, prefix measurement, 24/30/40-column rows, id-less blocks unchanged. A block with duplicate ids where forward, reject and spin-off each act on the chosen row only. Family gaps: shown when tall, dropped at 40x20, split across sections, help line and tier classes the same with and without gaps.
   - `test_minimonitor_concern_action.py`, `test_monitor_concern_action.py`: spin-off skip across an id change; draft name without the id.
   - Regenerate the affected goldens under `tests/golden/procs/aitask-shadow/` in the same commit.

9. **Finish**
   - After landing, send notes to t2468_1, t2468_2 and t2468_4 (the producer text changed and is their new baseline) and to t1652 (the row prefix and gaps changed).
   - Then Step 9 (Post-Implementation) of the task workflow: gates, archival, push.

## Files to change

- `.aitask-scripts/monitor/concern_parser.py`
- `.aitask-scripts/monitor/monitor_shared.py`
- `.claude/skills/aitask-shadow/plan-challenge.md`
- `.claude/skills/aitask-shadow/plan-assumptions.md`
- `.claude/skills/aitask-shadow/plan-diagnose-errors.md`
- `.claude/skills/aitask-shadow/impl-challenge.md`
- `.claude/skills/aitask-shadow/concern-triage.md`
- `.claude/skills/aitask-shadow/concern-format.md`
- `.claude/skills/aitask-shadow/round-preamble.md`
- `aidocs/framework/shadow_agent.md`
- `website/content/docs/skills/aitask-shadow.md`
- `website/content/docs/tuis/minimonitor/how-to.md`
- `website/content/docs/tuis/monitor/reference.md`
- `website/content/docs/workflows/shadow-agent.md`
- `tests/test_concern_parser.py`
- `tests/test_concern_picker_modal.py`
- `tests/test_minimonitor_concern_action.py`
- `tests/test_monitor_concern_action.py`
- `tests/golden/procs/aitask-shadow/`

## Verification

- Run the four Python test files above, plus `test_concern_body_display_contract.py`, `test_markup_colour_contract.py`, `test_shadow_seam.py` and `test_monitor_shadow_status.py`; then `bash tests/run_all_python_tests.sh`, reading the final verdict line.
- `bash tests/test_skill_render_aitask_shadow.sh`, `bash tests/test_shadow_spinoff_create_contract.sh`, `./.aitask-scripts/aitask_skill_verify.sh`.
- `python3 check_links.py --build` in `website/`.
- By eye: open the picker on a sample block (families, a duplicate, a missing id) in a private tmux pane at 40x20, 40x50 and 120x40, and check the id column, the gaps and the help line.

## Risk

### Code-health risk: medium
- The picker row's width budget is tight and shared by both TUIs; a wider prefix could fold the body or profile away at narrow widths, or change id-less blocks · severity: low (residual — the id-less half is addressed by inline pre-phase pin_idless_picker_render) · → mitigation: inline pre-phase pin_idless_picker_render
- Several files this task edits are shared with live sessions; an unchecked commit would take their work · severity: low · → mitigation: handled by the shared-file checks above

### Goal-achievement risk: medium
- Numbering is prompt text: a live shadow may skip it, or number the prose and the block differently, and no unit test shows that · severity: medium · → mitigation: live_shadow_numbering_check
- The per-block id decision is a heuristic and can misread an unusual label · severity: low · → mitigation: none (no text is lost and selection is unaffected)

### Planned mitigations
- timing: pre-phase | name: pin_idless_picker_render | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: picker row width budget and unchanged id-less rendering | desc: Pin how id-less concern blocks render at widths 24-120 before the row code changes
- timing: after | name: live_shadow_numbering_check | type: manual_verification | priority: medium | effort: medium | inline_risk: medium | added_complexity: medium | addresses: live shadows may skip or mismatch concern numbering | desc: Run live Claude, Codex and OpenCode shadows through >pc, >pa, >d, >i, a recheck and >ct, and confirm the prose and block ids match and the picker shows them

## Post-Review Changes

### Change Request 1 (2026-12-23 09:40)
- **Requested by user:** three forwarded review concerns, each reproduced before the fix.
- **Changes made:**
  1. Fixed: a misplaced-id row with an unknown priority, or whose bracket breaks off after `[` or the priority, is now reported (`_ID_OUTSIDE_LIKE`). It is still never promoted. A bare number without glyph or punctuation needs a known priority, so ordinary prose is not reported.
  2. Fixed: a numbered region is clipped to exactly the cells left on line 1 (`render` budget and `_region_seg`), so the impact profile survives beside a scrollbar in a 24-column pane.
  3. Fixed: `- [5 | high | label]` split across rows is normalized again after the rejoin; its own continuation row is no longer reported as a stripped marker.
- **Files affected:** `concern_parser.py`, `monitor_shared.py`, `concern-format.md`, `tests/test_concern_parser.py`, `tests/test_concern_picker_modal.py`

### Change Request 2 (2026-12-23 09:55)
- **Requested by user:** a reported but unseparated row still replaces the previous concern's disposition and impact vector (marked pre-existing, follow-up).
- **Changes made:** reproduced in both directions, on HEAD too. Created t2624 (bug, `review_finding`) for the fix. `concern-format.md` now states the limit.
- **Files affected:** `.claude/skills/aitask-shadow/concern-format.md`

## Final Implementation Notes
- **Actual work done:** All nine main steps and the inline pre-phase `pin_idless_picker_render` were implemented. The parser derives `Concern.concern_id` per block and recovers misplaced ids; the picker shows a highlighted id column with `?` / `!` and a blank line after each family; the spin-off duplicate check and draft names ignore the id; the four producers number the prose list and the block alike; triage, format, framework and website docs follow.
- **Deviations from plan:** Id detection lives in `_id_flags` (called by `_scan_items`) instead of a function named `_assign_ids`. The duplicate-check statement that `Concern` reads its `body` had to be registered in the body-display contract test. The website skill page also gained a short "Concern numbers" section, because it owns the review output's rules.
- **Files added during implementation:** `tests/test_concern_body_display_contract.py`, `tests/data/concern_picker_idless_rows.json`
- **Issues encountered:** The id-less rows golden was recorded from the unmodified row code and never re-recorded; it passes unchanged.
- **Key decisions:** An id is a label and never a key: every action still uses the row's position, and `region` stays as emitted in payload and store. A row with its id outside the bracket is separated only where it cannot be wrapped prose; otherwise it is reported and left in the body.
- **Documentation review:** `website/content/docs/skills/aitask-shadow.md`, `tuis/minimonitor/how-to.md`, `tuis/monitor/reference.md`, `workflows/shadow-agent.md`: level ok, prose ok, reader not-run (not beginner pages), claims ok. `aidocs/framework/shadow_agent.md`: prose ok, claims ok, no `depth` field (left as it is: design records carry no reader level).
- **Upstream defects identified:** None
