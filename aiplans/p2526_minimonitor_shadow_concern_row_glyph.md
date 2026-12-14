---
Task: t2526_minimonitor_shadow_concern_row_glyph.md
Base branch: main
Output branch: main
---

# t2526 — Concern character on minimonitor's shadow marker

## Context

Each minimonitor agent row with a bound shadow shows `◆`, coloured by the
shadow's activity (idle / asking / active). The row says nothing about what the
shadow *found*. When you scan the list, the useful question is "does this
agent's shadow have something for me, and is it still current?". This task adds
**one cell** after `◆`. It shows the number of concerns that need addressing,
whether the review came back clean, whether the block can be read at all, and
whether the feedback is fresh, stale or of unknown freshness.

Decisions settled during planning:

- **Minimonitor only** (user's choice). `ait monitor` keeps `◆!` ("not opened
  with `c` yet"). The new encoding lives in a shared helper that t1448 can
  adopt. t1448 gets a note when this lands.
- **Every list row is a non-followed agent.** `_build_list_entries` excludes the
  followed pane, which lives in the docked `#mini-own-agent` panel. That panel
  is static by design and shows no shadow glyph. So the task's "followed-row
  agreement / deep capture wins" concern never arises on the list. No row
  competes with the `c` picker, the stale banner or t1159_6's status line.
- **Zero new tmux traffic.** The count comes from `shadow_snap.content`, the raw
  `-p -e` tick capture the snapshot already holds. In served mode the status
  server ships it, because minimonitor subscribes with the default
  `CONTENT_ALL` and `include_shadows=True`. Staleness is **block age only**:
  `compute_block_age_staleness` plus `get_last_change_wall`, an in-process
  lookup that `MonitorClient` serves too. Read recency (one tmux option read per
  shadow) is deliberately not used on rows. That leaves nothing to coordinate
  with t2485.
- The raw capture is not wrap-joined, and `concern_parser` forbids turning it
  into *forwardable* concerns. So the new entry point returns **counts only**.
  It never returns `Concern` objects.
- **Soft wraps are reconstructed, not tolerated.** Parsed as-is, the raw
  capture loses dispositions and headers under tmux soft wrap. This was
  reproduced: at width 40 an informational item turns actionable, at 30 a
  blocking item loses `blocking`, and at 30 the header parses with a
  truncated `reviewed_at` (`…10:00:00`, no `Z`). The fix is a pure,
  width-aware rejoin of the raw rows, using the pane width the snapshot
  already carries. A row that fills the width is a soft wrap and is joined
  with no separator. A row one cell short is a wrap whose trailing space tmux
  trimmed, and is joined with a space. A row that pushed a double-width
  character to the next row is joined with no separator. A row that starts a
  marker, fence or `Round:` header always starts a new line. So does any row
  after a line that is already a complete fence or a complete validated
  header. Prototyped against the simulated tmux shape over four fixtures
  (mixed dispositions, clean round, follow-up, header plus stray prose) at
  every width from 24 to 100: zero mismatches with the joined parser. Real tmux is measured first (step 0). **Where the rejoin
  cannot be trusted, the row shows `?`, never a guessed count.** That covers
  an unknown pane width and a row wider than the width (a resize that raced
  the capture).

## Encoding (one suffix cell, styled independently of `◆`)

| tally | char |
|---|---|
| no complete block (none, or the newest block still streaming) | — (row as today) |
| complete block, 0 actionable (metadata-only clean round, or informational only) | `0` |
| 1–9 actionable | `1`..`9` |
| ≥10 actionable | `+` |
| block present but not readable from the row (head-truncated, all markers malformed, empty, or soft-wrap reconstruction not trustworthy) | `?` |

**Colour encodes freshness only** (user revision during implementation:
severity colouring next to a count was confusing): fresh = `green`, stale =
`red` (the stale banner's colour), unknown = `yellow`, for every character
including `?`. Blocking vs follow-up is not shown on the row; the `c` picker
shows it. No bold/dim/italic attributes. Constants:
`CONCERN_STYLE_FRESH` / `CONCERN_STYLE_STALE` / `CONCERN_STYLE_UNKNOWN`.

**The count uses the picker's semantics**: the parsed items for which
`needs_addressing` holds, which is exactly what the minimonitor toast and the
`c` picker count. `unrecovered_markers` diagnostics are **not** added. The
scanner admits false positives there, for example an informational item
continued by `— [optional] Details. Disposition: informational.`. That line is
joined into the item's body and also reported as lost, so adding it would
count an informational item as actionable. Lost markers matter only when
**nothing** parsed, which gives `?`. That is the same case the minimonitor
"unparsed concerns" warning covers.

## Implementation steps

0. **Measure real tmux soft-wrap capture shape** (a spike that produces test
   data; no production code). On a private tmux socket (`-L ait_t2526_<pid>`,
   scratch `TMUX_TMPDIR`, killed by id at the end), print the four fixture
   blocks (mixed dispositions, clean round, follow-up, and a header followed
   by stray prose, each with a `Round:` header) and a double-width line into a pane at width 80. Then:
   - (a) at widths 80, 40, 32, 31 and 30, record `capture-pane -p -e` (the tick
     capture's exact argv, `TmuxMonitor._capture_args`) and `capture-pane -p -J`
     of the same pane, written **at** that width;
   - (b) record the same after **resizing** an 80-wide pane down to each of those widths
     (tmux reflows existing lines on resize, which is how a shadow pane gets
     soft wraps in practice).

   Confirm the model the rejoin assumes: a soft-wrapped row fills exactly W
   cells, trailing spaces are trimmed without `-N`, a double-width character
   that does not fit is pushed to the next row leaving the row at W−1, and
   reflowed rows look the same as rows written at that width. Commit the
   captures as goldens under `tests/data/concern_wrap/`
   (`<fixture>_<W>_<written|reflowed>.raw` / `.joined`), with a short README
   giving the tmux version and the generator command. **If any assumption
   fails, stop and revise the rejoin rule before step 1.** Do not ship a rule
   the goldens contradict.

1. **`.aitask-scripts/monitor/concern_parser.py`**
   - Add `fence_absence_is_evidence(pane_width: int) -> bool` →
     `pane_width >= _SENTINEL_SAFE_COLS`. It is the single home of the
     narrow-pane rule. At narrower widths the fences can wrap, so "no block"
     tells you nothing.
   - Add `rejoin_soft_wraps(text: str, pane_width: int) -> str | None`. It is
     pure, and works on **ANSI-stripped** text. It measures with a private,
     **dependency-free** `_cell_width(s)` (stdlib `unicodedata`: combining
     marks 0, East Asian `W`/`F` 2, everything else 1, so Ambiguous counts as
     1, the same convention the minimonitor budget block states). **No Rich
     import**: `monitor_core` imports this module under a headless contract,
     and both currently load with Rich and Textual unavailable (verified).
     Returns `None` when reconstruction is **untrustworthy**: `pane_width < 1`,
     or any row wider than `pane_width` (the capture and the width disagree,
     because a resize raced the capture). Otherwise it walks the rows, tracking
     the cell width of the previous **raw** row (not the joined line). For
     the next row:
     - if it matches the structural-start pattern (marker glyph + `[`, either
       fence, or `Round:`), start a new line;
     - **if the logical line built so far is already a complete structural
       line, start a new line.** That means a whole fence (the line is exactly
       a fence), or a **complete validated header**: `_META_LINE` matches the
       whole line, `at` is present, and `parse_reviewed_at_epoch(at)`
       succeeds. The header grammar ends at the `Z`, so nothing can continue
       it. Without this guard, a header that exactly fills the row (W = 31) or
       sits one short of it (W = 32) is glued to a following hard line of
       stray prose. The result is a single line the permissive `_META_LINE`
       accepts, so `is_metadata_only_block` flips to `True` and the row would
       show a **green `0` for a malformed review**. This was reproduced, and
       with the guard the sweep is clean;
     - previous row width `== W`: join with `""` (soft wrap, mid-cell);
     - previous row width `== W-1` and the next row starts with a
       double-width character: join with `""` (wide-char push);
     - previous row width `== W-1` and the previous row does **not** end in an
       intra-token break (`_INTRA_TOKEN_BREAK`): join with `" "` (a wrap at a
       space, which tmux trimmed). This is what `-J` would produce. If the row
       was really a hard line, joining with a space is what `_join_sep` does to
       a body continuation anyway;
     - otherwise start a new line, and the parser's own continuation rule
       applies.
   - Add `class ConcernTally(NamedTuple)`: `state` (`"counted"` |
     `"unreadable"`), `actionable: int`, `blocking: int`.
   - Add `class RawConcernView(NamedTuple)`: `tally: ConcernTally | None`,
     `identity: tuple[int, str] | None`, `text: str`. `text` is the rejoined
     text, or the stripped raw text when the rejoin was untrustworthy.
   - Add `read_raw_concerns(raw_text: str, pane_width: int) -> RawConcernView`.
     It is the one entry point, and a new row in the module docstring's tier
     table: input "raw tick capture + pane width", purpose "**display count and
     round identity only** — never yields `Concern`s". Logic:
     - `stripped = strip_ansi(raw_text)`; `joined = rejoin_soft_wraps(stripped, pane_width)`;
       `text = joined if joined is not None else stripped`.
     - `region = _last_block_region(text, require_close=True)`. If it is
       `None`, the tally is `unreadable` when `block_head_truncated(text)`,
       else `None`. A still-streaming block therefore shows no char, the same
       rule `concern_block_signature` uses.
     - A block is present but `joined is None` → `unreadable`. The row never
       guesses a count from text it could not reconstruct.
     - `items, _lost = _scan_items(region)`. With no items: `counted(0, 0)`
       when `is_metadata_only_block(text)` (a clean round), else `unreadable`.
       With items: `counted(actionable=sum(needs_addressing(c)),
       blocking=sum(c.disposition == "blocking"))`, the picker's own count.
       Lost-marker diagnostics are ignored (see "The count uses the picker's
       semantics").
     - `identity = round_identity(text)`.
   - Add `round_identity(text: str) -> tuple[int, str] | None`:
     `(meta.round, meta.reviewed_at)` **only if** `parse_block_meta(text)`
     parses **and** `parse_reviewed_at_epoch(meta.reviewed_at)` succeeds,
     else `None`. `parse_block_meta` returns `reviewed_at` verbatim and
     unvalidated, so a header clipped by a wrap would otherwise produce a
     different, wrong key (`…10:00:00` against `…10:00:00Z`).
   - Docstring: state that the reconstruction is exact under the measured tmux
     capture shape (step 0's goldens). The remaining blind spot is a hard line
     exactly W or W−1 cells wide followed by plain prose. Name its effect: two
     body lines joined without (or with) a space, a body-text difference only,
     because structural starts always break. Also name the **transient
     resize residual**: if the pane shrank between discovery and capture, the
     reported width is *larger* than the width the rows were wrapped at. No
     row reaches W or W−1, nothing is joined, and that tick reads the text as
     unrepaired, so dispositions can be lost and a count can be off for one
     tick. The guard only catches the opposite race, rows wider than W. It
     recovers on the next correctly sized refresh. A clipped header in that
     tick fails round-identity validation, so it can never reset a standing
     stale verdict. Deliberately not fixed here: detecting it would need the
     real width, which means a tmux read per shadow.

2. **`.aitask-scripts/monitor/monitor_shared.py`** (next to `SHADOW_GLYPH`)
   - Add the constants `CONCERN_STYLE_BLOCKING = "red"`,
     `CONCERN_STYLE_FOLLOWUP = "yellow"` and `CONCERN_STYLE_CLEAN = "green"`,
     plus the freshness attributes `CONCERN_ATTR_FRESH = "bold"`,
     `CONCERN_ATTR_STALE = "dim"` and `CONCERN_ATTR_UNKNOWN = "italic"`. Use
     names valid in both Rich and Textual, so Rule B in
     `tests/test_textual_markup_colours.py` stays green. The unreadable `?`
     has **no colour constant**: it renders in the standard text colour, and
     its style is the freshness attribute alone (`bold` / `dim` / `italic`).
     The mark's style is assembled as
     `" ".join(filter(None, (attr, colour)))`, so it is never empty. A bare
     `[]` tag would be invalid markup.
   - Add `class ShadowConcernMark(NamedTuple)`: `char`, `style`.
   - Add `shadow_concern_mark(tally, stale: bool | None) -> ShadowConcernMark | None`.
     It is the encoding table above, and the one place it lives.
   - Extend `format_shadow_glyph(shadow_snap, *, has_concerns=False, concern=None)`.
     `concern` is keyword-only and applied inside the `None` guard. Output:
     `[{state}]◆[/][{concern.style}]{concern.char}[/]`. Passing both
     `has_concerns=True` and `concern` raises `ValueError`, because the cell has
     one meaning per call. It still takes no `completed` parameter (t1322).
     Update its docstring.

3. **`.aitask-scripts/monitor/minimonitor_app.py`**
   - Add `_shadow_concern_mark(self, followed_pane_id, shadow_snap)`:
     - Per-followed-pane record
       `self._concern_row_state[followed] = _ConcernRowRecord(shadow_pane, feedback_key, tally, stale)`,
       where `view = read_raw_concerns(shadow_snap.content, shadow_snap.pane.width)`
       and `feedback_key = view.identity`. That is the **validated** round
       identity: `(round, reviewed_at)` only when `reviewed_at` passes
       `parse_reviewed_at_epoch`, else `None` ("identity unknown").
       `concern_block_signature` is deliberately **not** used: its docstring
       admits that a mid-word reflow re-hashes it, so the same review
       re-captured at another width would look like new feedback. The round
       header is the identity the toast's dedup key already uses
       (`round=…@reviewed_at`). With the rejoin the header survives a reflow
       intact. Where it does not (the rejoin was untrustworthy, or the header
       was clipped), validation turns the damaged value into `None`, **never**
       into a different key. That is the measured width-30 failure, where
       `parse_block_meta` returned `'2026-12-14T10:00:00'` against
       `'…10:00:00Z'`.
     - **Rebind**: if the record's `shadow_pane` differs from
       `shadow_snap.pane.pane_id`, drop the record first. A new shadow never
       inherits a tally or a verdict.
     - `tally = view.tally`; compute `stale_now` from block age on the
       **rejoined** text. `last_change = monitor.get_last_change_wall(followed)`
       is guarded with `hasattr` and `contextlib.suppress(Exception)` as
       `_refresh_shadow_stale_banner` does. Then
       `age = compute_block_age_staleness(view.text, last_change, self._shadow_freshness_eps())`
       and `stale_now = age.stale if age.applicable else None`.
     - **Authoritative tick** (`tally is not None`):
       - **Replacement** only on *positive* evidence: a record exists, **both**
         `record.feedback_key` and `feedback_key` are known, and they differ.
         The verdict then starts from `stale_now`. With no record the verdict
         is also `stale_now`.
       - **Missing identity is handled conservatively.** If either key is
         `None` (a header wrapped at a narrow width, clipped, or absent), the
         block is treated as the **same** feedback. A standing stale warning
         is never discarded on an identity we cannot read. The cost is the
         fail-safe one: a genuinely new block whose header is unreadable keeps
         a prior `dim` until its header parses, and a false "stale" costs one
         dim digit. The record keeps the last **known** key (`feedback_key or
         record.feedback_key`), so a later readable header is still compared
         against the right round.
       - for the same feedback, apply **the preserve rule**
         (`_record_combined_staleness`'s rule, restated for a per-row
         verdict): `stale = True if (stale_now is None and record.stale is True) else stale_now`.
         A standing `True` survives "cannot tell". A `False` may become `None`
         (an escalation, which is required). An explicit `True`/`False` always
         lands.
       - Store the new record.
     - **Uninformative absence** (`tally is None` and
       `not fence_absence_is_evidence(shadow_snap.pane.width)`): the same
       carry-forward rule as `monitor_app._scan_concern_signatures`. With a
       record for this shadow pane, render `record.tally` with
       `stale = True if record.stale is True else None`. A standing stale
       warning is kept, and a `False` degrades to unknown, because no block
       age can be read this tick. Update the record's `stale` to that value and
       keep its `feedback_key`, so the same block's next authoritative tick
       continues under the preserve rule. With no record, render no char.
     - **Evidential absence** (`tally is None`, wide pane): drop the record and
       render no char. The next block starts fresh.
     - Return `shadow_concern_mark(tally, stale)`.
     - Keep the record logic in a small pure helper,
       `_next_concern_row_record(record, shadow_pane, feedback_key, tally, stale_now, absence_is_evidence) -> (record | None, tally | None, stale)`,
       so the transition table is unit-testable without an app.
   - In `_agent_card_text`, the live branch only, pass
     `concern=self._shadow_concern_mark(...)` when the shadow snapshot is not
     `None`. Parked and frozen rows return earlier, so they never get the char,
     as before.
   - Initialise `self._concern_row_state: dict[str, _ConcernRowRecord] = {}`
     in `__init__`. In `_build_list_entries`, evict the keys whose followed pane
     is no longer in this build's snapshots. A followed pane that becomes
     parked or frozen keeps no record either, because those rows never call
     the helper, so evict them in the same pass.
   - Row budget block: `◆` + concern cell is now what production renders. The
     text "this pane never asks for it" becomes: prefix 9 with `◆` + concern
     char, name 14. The arithmetic is unchanged.
   - Import the new helpers. `strip_ansi` and `compute_block_age_staleness` are
     already imported or importable there.

4. **`.aitask-scripts/monitor/monitor_app.py`**: replace the two inline
   `width < _SENTINEL_SAFE_COLS` / `width >= _SENTINEL_SAFE_COLS` checks
   (`_scan_concern_signatures` and the offer probe) with
   `fence_absence_is_evidence(...)`, so both TUIs share one rule. Behaviour is
   unchanged.

5. **Tests**
   - `tests/test_concern_parser.py`: new `RejoinSoftWrapsTests`, `RoundIdentityTests`
     and `ReadRawConcernsTests`.
     - Rejoin: a full-width row joins with `""`; a W−1 row joins with `" "`;
       W−1 followed by a wide character joins with `""`; a W−1 row ending in
       an intra-token break keeps its newline; a structural start (marker,
       both fences, `Round:`) always breaks, even after a full-width row; and
       `None` for width < 1 or for a row wider than the width.
     - **Complete-structural-line guard**: a complete validated header that
       fills the row exactly (W = 31) or one short (W = 32), followed by a
       hard line of stray prose, stays two lines. Through `read_raw_concerns`
       it gives `unreadable`, **not** `counted(0)`. Add both widths to the
       existing header-plus-stray-prose regression case for
       `is_metadata_only_block`, so the strict clean-round certification is
       pinned through the rejoin too. Control: the same text joined without
       the guard certifies as metadata-only, which proves the case bites.
       Likewise, a whole fence exactly W wide (W = 21 / 18) is never glued to
       the next row.
     - `_cell_width`: ASCII 1, CJK 2, combining mark 0, and the
       East-Asian-Ambiguous `◆` 1.
   - **Headless import**: a test that imports `monitor.concern_parser` and
     `monitor.monitor_core` in a subprocess (`python3 -I`) with a meta-path
     finder that blocks `rich*` and `textual*`. Both must import, and
     `read_raw_concerns` must run on a fixture. This pins the no-Rich
     contract the rejoin must keep.
     - Identity: a valid header gives `(round, reviewed_at)`. The **measured
       width-30 clipped header** (`Round: 1 @ 2026-12-14T10:00:00` with the
       `Z` on the next row, not rejoined) gives `None`, **not**
       `(1, '2026-12-14T10:00:00')`. No header gives `None`.
     - Read: an untrustworthy rejoin with a block present gives `unreadable`
       and identity `None`.
   - `tests/test_concern_parser.py`, `ReadRawConcernsTests` (continued), covering no
     block → `None`, a streaming newest block → `None`, a header-only clean
     round → `counted(0)`, informational only → `counted(0)`, mixed
     dispositions (actionable count and blocking count), all-malformed →
     `unreadable`, head-truncated → `unreadable`, ANSI-coloured fences and
     items, and last block wins. **Picker-semantics pins**:
     - the reproduced ambiguous continuation: an informational item followed
       by `— [optional] Details. Disposition: informational.` gives
       `counted(actionable=0)`, while `unrecovered_markers` on the same text is
       non-empty (the control: the diagnostic really fires);
     - a mixed block (valid blocking, valid informational, one genuinely
       malformed marker) has an actionable count equal to
       `sum(needs_addressing(c) for c in parse_concerns(text))`, the toast and
       picker count, computed in the test from the forgiving `-J` parser on the
       same unwrapped text.
   - `tests/test_monitor_shadow_status.py`:
     - `FormatterTests`: every encoding state (`0`, `1`, `9`, `+` at 10, `?`;
       `?` carries no colour, so its style is exactly `bold` / `dim` /
       `italic`),
       red vs yellow by `blocking`, all three freshness attributes distinct
       (both polarities of stale/unknown against fresh), `concern=None` is
       byte-identical to today, `None` shadow → `""` whatever `concern` says,
       and `ValueError` when both flags are given.
     - `RowRenderTests`, minimonitor: the row shows `◆2` with the right style;
       a shadow without a block → `◆` only, byte-identical to today; a row
       without a shadow is unchanged; stale/fresh/unknown come from a fake
       `get_last_change_wall` (extend `_FakeShadowLookupMonitor`); parked and
       frozen rows have no char.
     - `ConcernRowRecordTests`, the transition table driven **across ticks**
       through `_agent_card_text` on one app, with the shadow content and pane
       width swapped between calls:
       - **stale → unknown keeps dim**: tick 1 is a wide pane with a block
         older than the last change (dim). Tick 2 is a narrow pane (width < 24)
         whose capture loses the fences: same char, still `dim`.
       - **stale → unknown, same block, last change unreadable**: tick 2 keeps
         the block but `get_last_change_wall` returns `None`: still `dim`.
       - **fresh → unknown escalates**: tick 1 is fresh (`bold`); tick 2 is
         narrow or has an unreadable last change: `italic`, never `bold`.
       - **actual reflow keeps dim**, driven by step 0's **reflowed goldens**:
         tick 1 is the stale block captured at width 80 (dim). Tick 2 is the
         same pane reflowed to width 30 (≥ 24, so authoritative). Two
         preconditions are asserted in the test: its `concern_block_signature`
         differs from tick 1's, and un-rejoined `parse_block_meta` returns the
         clipped `'2026-12-14T10:00:00'`. Those are the two traps. Result:
         same char, still `dim`, same identity as tick 1. Repeat at width 40.
       - **width-30 clipped header with the rejoin unavailable**: the same
         width-30 capture with a pane width that makes the rejoin untrustworthy
         (a row wider than the reported width). The tally is `?` and the
         identity is `None`. A standing dim is kept (the conservative
         missing-identity branch), never reset by the clipped key.
       - **replacement resets**: a standing dim verdict, then a block with a
         *different* round header (`Round: 3`) that is fresh: `bold`.
       - **unknown identity never resets**: a standing dim verdict, then a
         block whose header is missing, with unknown age: still `dim`. A
         following tick whose header parses as the same round keeps `dim`. A
         new round that is fresh turns `bold`.
       - **rebind resets**: a standing dim verdict, then the same block text on
         a different shadow pane id with unknown age: `italic`, not `dim`.
       - **resize race recovers next tick** (the transient residual): tick 1
         feeds a 40-column golden capture with a reported width of **80** (the
         pane shrank after discovery). The test pins today's behaviour rather
         than asserting it correct: the char may differ from the reference,
         and a standing `dim` from an earlier tick is **kept**, because the
         clipped or unvalidated identity never resets it. Tick 2 feeds the
         same capture with the correct width 40: the char, colour and
         identity equal the reference, with no tmux call in between (the fake
         monitor counts calls, and the count must be 0).
       - **evidential absence drops**: a wide pane with no block: no char, and
         the record is gone, so a later narrow blank tick shows no char.
       - Plus direct unit tests of `_next_concern_row_record` for the same
         rows.
   - `tests/test_minimonitor_row_budget.py`:
     - Drop the `format_shadow_glyph` patch (`_shadow_with_concerns`).
       `_WorstCaseHost`'s shadow snapshot gains a real `content` (a complete
       block with ≥10 follow-up concerns and a `Round:` header), a `pane`
       (`pane_id`, `width=80`), and the host monitor gets
       `get_last_change_wall`. The widest row is now produced by the
       **production** derivation, `◆+`. Update the docstrings ("production
       minimonitor never passes…") and the expected string to
       `"★ ● ◆+ ≈ pick-1351_12  PROMPT 240m"`. All existing width, wrap and
       clip assertions are kept, at both scrollbar states.
     - New mounted `CompositedConcernStyleTests`, width 40: tick 1 has a last
       change before the block's `reviewed_at`. Find the composited strip
       segment holding the suffix char after `◆` (through
       `render_strips()` segments, not `strip.text`) and assert
       `style.bold` and not `style.dim`. Then advance the fake last change past
       `reviewed_at` with the **same** block, run `_refresh_data()` again, and
       assert the same segment's text is unchanged, `style.dim`, and the row
       still fits the budget.

6. **Docs**
   - `website/content/docs/tuis/minimonitor/reference.md` (~:66, :70): replace
     "never shows `!`" with the concern character. Describe what each state
     means (count, `0`, `+`, `?`), with bold = current, dim = stale (the agent
     changed after the block was written) and italic = freshness unknown. Say
     that only blocking + follow-up concerns are counted, and update the row
     shape to `[◆[c]]`.
   - `website/content/docs/tuis/monitor/reference.md` (~:138): the
     shadow-marker legend gets one sentence saying minimonitor shows a concern
     count in that cell instead, with a relref link.
   - `aidocs/framework/shadow_agent.md`, "Feedback freshness": add a paragraph
     on the per-row char. It uses block age only, because read recency costs a
     tmux read per shadow. Note the residual: a shadow that read the pane
     before the agent's change but wrote the block after it can read fresh.
     Also note the one-tick resize residual: a pane narrowed between discovery
     and capture can misread a count until the next refresh. Name the shared
     encoding helper.
   - Run `python3 website/check_links.py --build`.

7. **After commit**: send notes with `./ait note` (the `/aitask-note`
   procedure). **t1448**: minimonitor now renders the concern cell through
   `shadow_concern_mark` / `format_shadow_glyph(concern=…)`, with block-age-only
   staleness, which reverses the "minimonitor has no `!`" asymmetry its body
   records. **t1159_6**: list rows never show the followed agent, and the row
   helper is block-age-only. Its status line should reuse
   `read_raw_concerns` / `shadow_concern_mark` for the count.

### Added during implementation (user request): agent-line legend in `H`

Minimonitor's `H` help listed keys only, with no legend for any row glyph or
colour, so the new concern cell would have been undiscoverable. The user chose
the full legend in this task:
- `monitor_shared.agent_line_legend()` → `LegendEntry(title, lines)` blocks
  (agent line shape, mark, state dot + status, shadow ◆, concern character +
  freshness colours, idle detection), every sample built from the rows' own
  constants/formatters so it cannot drift.
- `minimonitor_keys.KeyHelpModal` renders it after the key entries under an
  "Agent line legend" label, class `mm-help-legend` (kept off `mm-help-entry`,
  whose count the key-parity test pins). No key names are hard-coded (keys are
  rebindable).
- Tests: mounted `HelpModalTests.test_ends_with_the_agent_line_legend`;
  `AgentLineLegendTests` (every line parses in Textual and Rich; concern and
  state colours are the cell/dot constants).
- Docs: minimonitor reference `H` row and how-to step mention the legend.

### Post-phase (risk mitigations)

1. [raw_tally_wrap_differential] In `tests/test_concern_parser.py`, add
   `RawTallyWrapDifferentialTests`, comparing the row's reading with the
   joined parser. The reference is computed from the `-J` text with the
   existing parser: `parse_concerns` → actionable / blocking counts,
   `is_metadata_only_block`, and the validated round identity.
   - **Real-tmux goldens (step 0):** for each of the four fixtures (mixed
     dispositions, clean round, follow-up, header plus stray prose), at widths
     80, 40, 32, 31 and 30, both
     written-at-width and reflowed, `read_raw_concerns(raw, W)` must equal
     the reference *exactly*: tally state, actionable, blocking, identity, and
     the clean-round verdict. That covers the three reproduced failures
     (informational → actionable at 40/30, blocking lost at 40, clean round
     → unreadable at 30).
   - **Simulated sweep:** the same four fixtures through a tmux-shaped wrap
     simulator (fill W cells, push a double-width character that does not
     fit, trim trailing spaces). The simulator is checked against the goldens
     first, so it cannot drift from real tmux. Sweep every W from 24 to 100:
     exact equality, zero mismatches allowed.
   - **Controls (fail before the rejoin):** the same raw text fed to the
     parser **without** the rejoin must differ from the reference at 40 and
     30, as reproduced. That proves the sweep exercises real wraps, so its
     pass is not vacuous.
   - **Uncertainty:** a capture whose rows exceed the reported width gives
     `unreadable` (`?`), never a count.

Step 9 (post-implementation) handles archival. Profile `fast` works on the
current branch, with no merge.

## Verification

- `python3 tests/test_concern_parser.py`, `python3 tests/test_monitor_shadow_status.py`,
  `python3 tests/test_minimonitor_row_budget.py`, `python3 tests/test_monitor_completed_status.py`,
  `python3 tests/test_textual_markup_colours.py` and `python3 tests/test_shadow_seam.py`
  (all touch the changed helpers).
- `bash tests/run_all_python_tests.sh`. Read the last line only, and check
  `${PIPESTATUS[0]}` if piped.
- Render-level: the mounted 40-column `MiniMonitorApp` renders in
  `test_minimonitor_row_budget.py` now run the production tally (no glyph
  patch). They assert that the `◆+` row fits with the name floor (scrollbar
  hidden and visible), and that the composited suffix segment goes from
  `bold` to `dim` when the agent's last change passes the same block's
  `reviewed_at`.
- Live check, best effort: an isolated tmux socket with two agent windows, one
  of them carrying a fake shadow pane (`@aitask_shadow_target` set) that `cat`s
  a fixture concern block, and a minimonitor in a third window. Capture the
  row before and after a keystroke changes the shadowed agent's pane: fresh
  bold → dim.
- `python3 website/check_links.py --build`.

## Risk

### Code-health risk: low
- `format_shadow_glyph` is shared with `ait monitor`; the new `concern` keyword is additive, keyword-only, inside the `None` guard, and byte-identical by default · severity: low · → mitigation: none (pinned by the byte-identity tests in step 5)
- The `monitor_app` narrow-pane checks move to the shared `fence_absence_is_evidence` predicate; a slip would change when `ait monitor` carries a badge forward · severity: low · → mitigation: none (behaviour-preserving swap; existing monitor concern tests cover it)
- The per-row record restates `_record_combined_staleness`'s preserve rule for a second retained verdict (rows vs the banner), so the two copies could drift · severity: low · → mitigation: none (kept in one pure helper `_next_concern_row_record` with a transition-table test; its docstring cites the banner rule as the source)
- `rejoin_soft_wraps` is new text-reconstruction logic inside `concern_parser`, a module whose readers have repeatedly needed hardening against capture shapes · severity: low · → mitigation: none (pure and dependency-free (stdlib width measure, no Rich, so the headless import contract of `monitor_core` holds, pinned by a blocked-Rich import test); used only by the display tier, never by the picker or the forwarding path; the complete-structural-line guard keeps strict clean-round certification intact; pinned by unit tests, real-tmux goldens and the simulated sweep)

### Goal-achievement risk: medium
- The count is read from the raw, non-`-J` tick capture. Unrepaired, soft wrap drops dispositions and clips the round header (reproduced at widths 40 and 30). The width-aware rejoin repairs this exactly under the simulated tmux shape (zero mismatches at widths 24–89), but that shape is an assumption until real tmux is measured. The residual is a hard line exactly W or W−1 cells wide followed by prose, which affects body text only. An untrustworthy rejoin shows `?`, never a guessed count · severity: medium (residual — gated by step 0's real-tmux measurement, pinned by inline post-phase raw_tally_wrap_differential) · → mitigation: inline post-phase raw_tally_wrap_differential
- Count semantics follow the picker and toast (parsed `needs_addressing` items only), so a genuinely malformed marker beside valid items is not counted on the row, the same as the toast · severity: low · → mitigation: none (pinned by the picker-semantics tests in step 5; an all-malformed block still shows `?`)
- Feedback identity is the round header; when it cannot be read, the row keeps a standing dim, so a genuinely new block with an unreadable header shows dim until its header parses (false stale, the fail-safe direction) · severity: low · → mitigation: none (pinned by the reflow / unknown-identity transition tests in step 5)
- Resize race in the shrinking direction: a pane narrowed between discovery and capture reports a width larger than the rows were wrapped at, so the rejoin joins nothing and that tick can lose dispositions (reproduced: 40-column captures read at width 80). It recovers on the next correctly sized refresh, and a standing stale verdict is never reset by it · severity: low · → mitigation: none (documented transient residual in the parser docstring and shadow_agent.md; next-tick recovery pinned by a transition test; a real fix needs the actual width, i.e. a tmux read per shadow, which is out of scope)
- Block-age-only staleness on rows ignores read recency. A shadow that read the pane before the agent changed but wrote its block afterwards reads "fresh" · severity: low · → mitigation: none (documented residual in shadow_agent.md; read recency per row would cost a tmux read per shadow per tick)

### Planned mitigations
- timing: post-phase | name: raw_tally_wrap_differential | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement risk 1 (raw-capture soft-wrap loss) | desc: differential test of read_raw_concerns on real-tmux goldens and a calibrated wrap simulator (widths 24–100) vs the joined parser — exact equality for all four fixtures, with pre-rejoin controls and an untrustworthy-width `?` case

## Final Implementation Notes
- **Actual work done:** Steps 0–7 as planned. Step 0 measured real tmux 3.8a
  (5 fixtures × widths 80/40/32/31/30 × written/reflowed, `-p -e` and `-p -J`),
  goldens + generator + README in `tests/data/concern_wrap/`; every model
  assumption held (full-width soft rows, trailing-space trim → W-1, wide-char
  push → W-1, reflowed == written). `concern_parser` gained
  `fence_absence_is_evidence`, `_cell_width` (stdlib), `rejoin_soft_wraps`
  (with the complete-structural-line guard), `round_identity`, `ConcernTally`,
  `RawConcernView`, `read_raw_concerns`. `monitor_shared` gained the encoding
  helper `shadow_concern_mark`, `format_shadow_glyph(concern=…)` and
  `agent_line_legend()`. `minimonitor_app` renders the cell through the pure
  `_next_concern_row_record` transition with per-followed-pane records (lazy
  `_concern_rows()`, evicted in `_build_list_entries`). `monitor_app` uses the
  shared predicate. Post-phase `raw_tally_wrap_differential` landed as
  `RawTallyWrapDifferentialTests` (50 real-tmux goldens exact, calibrated
  simulator checked against the goldens, sweep W 24–100 zero mismatches,
  pre-rejoin controls, `?` uncertainty case, resize-race residual pin).
- **Deviations from plan:**
  1. **Colour = freshness only** (user request mid-implementation: severity
     colours on a count were confusing). Green current / red stale (the stale
     banner's colour) / yellow unknown, for every character including `?`; no
     bold/dim/italic, no severity colouring (the picker shows severity).
     Constants `CONCERN_STYLE_FRESH/STALE/UNKNOWN`.
  2. **Agent-line legend in minimonitor's `H` help** (user request, scoped into
     this task): `agent_line_legend()` built from the rows' own constants,
     rendered after the key entries (`mm-help-legend`); docs mention it.
  3. **Newer streaming round on a narrow pane drops the carried record**
     (review finding): a capture below 24 columns that names a different round
     than the record no longer keeps the old count.
  4. The composited style test asserts RGB (Textual composites `dim` as a
     colour blend, and later green→red); it clears `NO_COLOR` for its run.
  5. `_ConcernRowRecord` state is created lazily (test hosts build the app
     without `__init__`).
- **Issues encountered:** Textual's DimFilter turns `dim` into a colour blend
  (found by probing composited segments); `NO_COLOR=1` makes Textual's
  monochrome filter grey both colours (fixed with the t2331 env-isolation
  pattern); four review rounds' findings (streaming-round carry, NO_COLOR,
  legend `<t>` wording, stale style vocabulary in test names) all verified and
  fixed. Doc review corrected two wrong claims (minimonitor `c` acts on the
  followed agent, never a list card; the monitor-reference count is concerns
  that need addressing).
- **Key decisions:** count = picker semantics (lost-marker diagnostics never
  added); identity = validated round header, unknown identity = same feedback;
  block-age-only staleness (no per-row tmux); `?` instead of a guessed count
  whenever the rejoin is untrustworthy; one-tick shrink race documented, not
  fixed (needs a per-shadow tmux read).
- **Verification:** affected files all pass, including under `NO_COLOR=1`
  (test_concern_parser, test_monitor_shadow_status, test_minimonitor_row_budget,
  test_minimonitor_key_hints_modes, test_monitor_completed_status,
  test_textual_markup_colours, test_shadow_seam, test_monitor_concern_action,
  test_minimonitor_concern_action). Mutants caught: header guard, preserve
  rule, rebind, strict identity, carry-false, newer-round drop, stale-bold,
  stale-green. Full suite: FAILED only on test_sitrep_focus (passes alone,
  65/65), test_agent_restore outcome-table staging (passes alone) and the
  screenshots sitrep_window recipe ('harvest' never appeared) — none touch
  monitor code; the sitrep TUI has other sessions' uncommitted edits.
  `check_links.py --build` passes.
- **Documentation review:** aidocs/framework/shadow_agent.md,
  tuis/minimonitor/reference.md, tuis/minimonitor/how-to.md,
  tuis/monitor/reference.md — each level=ok prose=ok
  reader=not-run(not-beginner) claims=ok, no unresolved findings (two wrong
  claims corrected during the round, see above).
- **Upstream defects identified:** None
