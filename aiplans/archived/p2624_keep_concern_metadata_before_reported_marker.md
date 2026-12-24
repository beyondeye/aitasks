---
Task: t2624_keep_concern_metadata_before_reported_marker.md
Base branch: main
Output branch: main
plan_verified: []
---

# Plan: a concern keeps its own metadata before a reported marker row (t2624)

## Context

A marker-looking row the parser cannot use is reported by `unrecovered_markers` and stays in the body of the concern before it. `_parse_trailer` reads the *terminal* trailer of that joined body, so the stray row's trailer overrides the concern's own. A blocking concern can then show as informational and drop out of the minimonitor count, and the reverse.

Probed on today's parser:

- With a blocking concern followed by an informational row, all seven shapes tried (unknown priority, split bracket, other glyph, stripped brackets, unclosed bracket, unmeasured glyph, bracket without `|`) give the first concern the stray row's disposition, impact and effort, and a card count of 0/0. `display_body()` hides the stray row's trailer and shows the concern's own.
- **The card has a second cause.** When the first concern's row is exactly W or W-1 cells wide, `rejoin_soft_wraps` glues the stray row to it before the scanner runs, because `_STRUCTURAL_START` does not know these shapes (7 of 10 shapes tried, at 47 and 48 cells).
- **Two different originals can look the same in a narrow pane.** At 24 and 25 cells, `- 2 [high | abcdefghijkl` + `mnop] B.` as two hard rows and as one soft-wrapped line give the same raw capture. The picker reads one concern in the first case and two in the second. The card always counts two.
- **`_body_is_finished` is too short-sighted.** It reads only the last 16 rows. A valid 20-row trailer with `Disposition:` first parses as `blocking`, but the check says "not finished".

## Approach

When a reported row follows a finished body, remember where that body ended and read the metadata from the text before that point. The body itself does not change. The raw rejoin keeps the same boundary, so the card and the picker agree.

Decisions:

1. **The first boundary wins.** Later reported rows do not move it.
2. **"Finished" means the body ends in a trailer with a `Disposition:`**, the rule that already decides whether an outside-bracket id may start an item. A concern without a disposition can still take over the stray row's metadata. This limit stays documented.
3. **The check reads each row at most once, with no row limit.** It keeps the rows from the latest `Disposition:` onwards. A terminal trailer that has a disposition always contains the latest one, so this is exact. After a check the rows are dropped: a marker-looking row can never be part of a trailer, so that `Disposition:` can no longer finish the body.
4. **Only reported rows set a boundary.** Ordinary text after a trailer keeps today's behaviour.
5. **Raw rejoin:** a marker-looking row starts a new line only after a finished body. In an unfinished body it is still glued, so genuine soft wraps of quoted markers read as before. `_STRUCTURAL_START` is not widened.
6. **Ambiguous narrow capture:** when an outside-bracket marker has no `]` yet at a width boundary, the raw text allows two readings, joined and split. If they give different counts, the card shows the existing `unreadable` state (`?`). If they agree, it counts as usual. Accepted cost: a genuine, valid outside-id row whose bracket wraps there also shows `?` in the card. The picker is unaffected.
7. **Display:** the concern's own trailer is removed (the badge and profile already show it). The stray row is shown in full, with its trailer, because nothing else shows that text.
8. **Accepted limit:** a body that quotes a finished trailer, directly followed by a marker-looking row, is read as finished there. The same holds in the raw capture when a soft wrap falls exactly between the two. The text alone cannot tell this from the bug being fixed.

## Files to change

- `.aitask-scripts/monitor/concern_parser.py`
- `tests/test_concern_parser.py`
- `.claude/skills/aitask-shadow/concern-format.md`

## Steps

All code is in `concern_parser.py`. No task id in comments.

1. **`Concern`**: append a last field, so positional construction stays valid:

   ```python
   # Length of the concern's own text in ``body`` when a reported marker row
   # follows its finished trailer; 0 when all of ``body`` is its own.
   own_length: int = 0
   ```

2. **`_looks_like_marker(row)`**: one predicate for the reported shapes (`_MARKER_LIKE`, `_BRACKETLESS_LIKE`, `_ID_OUTSIDE_LIKE`), used by the scanner and the rejoin.

3. **`_TrailerWatch`** replaces `_body_is_finished` and `_TRAILER_TAIL_ROWS`:

   ```python
   _DISPOSITION_KEY = re.compile(r"Disposition:", re.IGNORECASE)

   class _TrailerWatch:
       def __init__(self): self._rows = []
       def reset(self): self._rows = []
       def add(self, row):                  # a new row of the body
           if _DISPOSITION_KEY.search(row): self._rows = [row]
           elif self._rows: self._rows.append(row)
       def extend(self, line, glued):       # raw rejoin: `glued` joins `line`
           # 11 characters: a soft wrap can split the 12-character key.
           text = line[-11:] + glued
           if _DISPOSITION_KEY.search(text): self._rows = [text]
           elif self._rows: self._rows[-1] += glued
       def finished(self):                  # ask only before a marker-looking row
           rows, self._rows = self._rows, []
           return bool(rows) and bool(_parse_trailer(_join_body(rows))[0])
   ```

4. **`_scan_items`**: hold one watch, reset it at each new item and feed it that item's body rows. Ask once per row, before the outside-id branch, because asking clears the watch:

   ```python
   marker_like = m is None and _looks_like_marker(raw_lines[i])
   finished = marker_like and bool(items) and watch.finished()
   ```

   The outside-id branch uses `finished` where it called `_body_is_finished`. Each item gets a fifth slot, `own_rows = 0`. In the continuation branch, when `finished` is true and the slot is still 0, set it to the current number of body rows before appending. In the output loop:

   ```python
   own_length = len(_join_body(parts[:own_rows]))
   ... = _parse_trailer(body[:own_length] if own_length else body)
   ```

   `_join_body` only ever appends, so the joined first rows are always an exact prefix of `body`.

5. **`rejoin_soft_wraps`**: hold a watch over the logical lines. Reset it at a structural start, `add` each new line, and `extend` on each glue. New rule after the existing complete-line rule: `_looks_like_marker(row) and watch.finished()` starts a new line. Update the numbered rules and the residuals in the docstring.

6. **Ambiguity guard.** `rejoin_soft_wraps` gets a keyword `split_outside=False`. When true, a row after a logical line that matches `_ID_OUTSIDE_LIKE` and has no `]` yet starts a new line. `read_raw_concerns` moves its counting into a small local helper and, only when the two texts differ, counts both:

   ```python
   split = rejoin_soft_wraps(stripped, pane_width, split_outside=True)
   if split != joined and _count(split) != tally:
       tally = _UNREADABLE
   ```

   The round identity and the returned text stay those of the joined reading. Nothing else changes: no new state, no extra tmux capture, no UI change. The canonical `- [high | …]` marker is not affected, because the split join recovers it in both readings.

7. **`display_body()`**: remove the trailer from the own part, then re-attach the rest. With `own_length == 0` the result stays byte-identical to today.

   ```python
   own = self.body[:self.own_length] if self.own_length else self.body
   match = _TRAILER_SPAN.search(own)
   if match is None:
       return self.body
   shown = own[: match.start()].rstrip()
   return (shown + self.body[len(own):]).lstrip() if self.own_length else shown
   ```

8. **Docstrings**: the module header, `Concern`, `display_body` and `_scan_items` state the new rule. `read_raw_concerns` lists the new `unreadable` case.

9. **Tests** in `tests/test_concern_parser.py`, new class `TestMetadataBeforeAReportedRow`:
   - **Both directions over every shape** probed above, plus `2. [urgent | …]` and a split bracket with an id. Assert disposition, verdict, impact vector, effort, exact body, payload, marker line, the exact report and a single concern.
   - **Card equals picker** for the same matrix, with the first row exactly W and W-1 cells wide and at a wide pane. Also with the first concern's trailer hard-wrapped over several rows, the last one at W and W-1.
   - **Real soft wraps:** the matrix as logical lines run through the existing `_tmux_wrap` simulator at widths 24 to 100, compared with the joined reading. This includes widths that split `Disposition:` itself.
   - **Ambiguous narrow capture:** at 24 and 25 cells, build the raw capture from the hard-split and the soft-wrapped original, assert the two are identical, that the picker reads them differently, and that the card is `unreadable` with its round identity intact. Also when the marker is the block's first row.
   - **Counts stay normal** when the bracket closes before the boundary, when both readings agree (an informational stray row), in an unfinished body, for a canonical split marker, and at a wide pane.
   - **Quoted marker in an unfinished body** at W and W-1: still glued, the real trailer counts, `own_length` is 0. Also with a stray row after the real trailer.
   - **Long trailer:** the 20-row, disposition-first trailer followed by a stray row, in both readings, and followed by a valid outside-id row, which must now be separated.
   - **Work is bounded:** many reported rows in one long body. Count the characters handed to `_parse_trailer` by `finished()` and assert they do not exceed the input size. No wall-clock assertion.
   - Two stray rows with different trailers (the first boundary wins), a stray row without a trailer, and a valid item after a stray row.
   - Limits pinned: a concern without a disposition, ordinary text after a trailer, and a quoted finished trailer.
   - `display_body()`: own trailer gone and the stray row complete. A body that is only a trailer gives just the stray row.

   **Field-order test:** `test_the_new_field_is_last` becomes a check of the exact order of the existing nine fields, with `own_length` after them and defaulting to 0.

10. **`concern-format.md`**, three places:
   - "Misplaced ids": the last bullet states the new rule and its two limits.
   - "Terminal anchor": the trailer must end the concern's *own* text, which stops before a reported row that follows a finished trailer.
   - The report-only list ("It never steers parsing"): the split-marker recovery rules are unchanged. State them completely, because the text omits one: the rejoin also stops at a row with its id outside the bracket (`_ID_OUTSIDE_LIKE`), even when that row is then only reported. Separately, a reported row after a finished trailer ends the previous concern's own text. That affects metadata and display only, never which rows become items.
   - The "Misplaced ids" text also says when the card shows `?` for a wrapped outside-bracket marker.

   The rendered copies are untracked and re-render on demand. The frozen benchmark copies under `aidocs/benchmarks/` stay as they are.

## Verification

- Run the new test class against the unmodified parser first. Metadata, tally and long-trailer assertions must fail. Body, payload and report assertions must pass.
- Then run it with the rejoin rule alone removed: the W and W-1 card tests must fail, which shows they cover the second cause. Do the same with the ambiguity guard alone removed: its two tests must fail.
- In parallel: `test_concern_parser.py` (it includes the real-tmux goldens and the width sweep), `test_concern_body_display_contract.py`, `test_concern_picker_modal.py`, `test_monitor_concern_action.py`, `test_minimonitor_concern_action.py`, `test_monitor_shadow_status.py`, `test_minimonitor_row_budget.py`, `test_shadow_seam.py`, `test_markup_colour_contract.py`.
- `./.aitask-scripts/aitask_skill_verify.sh`, since a file under `.claude/skills/` changes.
- Then the task-workflow's **Step 9 (Post-Implementation)** for gates and archival. The work is on the current branch, so there is no merge.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.

## Post-Review Changes

### Change Request 1 (2026-12-24)
- **Requested by user:** (1) `read_raw_concerns` built the second reading for every complete capture; build it only when an ambiguity is possible. (2) The format doc and the `display_body()` docstring said the picker row shows the reported row whole, but a narrow row clips it.
- **Changes made:** (1) The rejoin loop moved to `_rejoin_rows`, which also returns whether another reading is possible, and `read_raw_concerns` runs the second pass only then. `rejoin_soft_wraps` keeps its original two-argument signature, so the `split_outside` keyword from step 6 is on the helper. Two new tests: the number of passes on ordinary and ambiguous captures, and that the flag is true exactly when the two readings differ. (2) Both texts now separate keeping the text from fitting it on screen. No UI change.
- **Files affected:** `.aitask-scripts/monitor/concern_parser.py`, `tests/test_concern_parser.py`, `.claude/skills/aitask-shadow/concern-format.md`

## Final Implementation Notes
- **Actual work done:** A reported marker row after a finished trailer now ends the concern's own text (`Concern.own_length`), and its derived fields are read from that part. `_TrailerWatch` answers "does the body end in a trailer with a disposition?" for the scanner and the raw rejoin. It reads each row at most once and has no row limit. `read_raw_concerns` reports `unreadable` when a bracket broken at the pane's edge allows two readings with different counts. `display_body()` removes the concern's own trailer and keeps the reported row.
- **Deviations from plan:** `split_outside` is a parameter of the new helper `_rejoin_rows`, not of `rejoin_soft_wraps` (review change request 1). The rest follows the plan.
- **Files added during implementation:** None
- **Issues encountered:** The picker and the card failed for different reasons. The scanner fix alone left the card wrong, because the raw rejoin glued the stray row on before scanning when the row before it was W or W-1 cells wide.
- **Key decisions:** Asking the watch clears it. That is safe because a marker-looking row can never match the trailer grammar, and it is what bounds the work. Accepted limits, each pinned by a test: a concern without a disposition still takes over the row's trailer, a quoted finished trailer directly before a marker-looking row counts as finished, and a valid outside-id row whose bracket wraps at the pane's edge can show `?` in the card.
- **Verification:** Controls on scratch copies: the original parser fails the metadata tests, removing the rejoin rule fails the W and W-1 card tests, and removing the ambiguity guard fails only its own tests. A ten-concern block takes about 471 µs to read, against 355 µs before the task.
- **Documentation review:** No documentation changed under the guide's roots (`concern-format.md` is a skill reference).
- **Upstream defects identified:** None
