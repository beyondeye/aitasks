---
Task: t2691_highlight_shadow_suggested_concerns.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2691: highlight the concerns a triage suggests forwarding

## Context

After `>ct` the shadow's prose ends with the concerns it suggests forwarding
("Forward 1a, 2a, 3 and 4. Leave 5"). The concern block does not carry that list,
and it cannot be worked out from the tags (41% of the rows in measured triage
blocks have none). The shadow will write the list into the block as one line, and
the picker (shared by monitor and minimonitor) will show those ids on a green
background. It is a hint only: nothing is preselected, forwarded, rejected or spun
off by it.

## Measured first: the line survives the renderers

The task asked for this check before settling the format. Blocks with
`Send: 1a, 2, 3a, 4, … 12` under `Round:` were printed by real agents in a private
tmux server at 100 and 42 columns, and captured with `capture-pane -p -J`:

| agent | result |
|---|---|
| Claude Code 2.1.358 | own row; at 42 columns wraps after `10,` onto a second row |
| Codex 0.180.0 | own row; same wrap |
| OpenCode 2.5.1 | own row; wraps after `9,` |

- No renderer joined it to `Round:`, so there is **no joined-form handling** and no
  fallback tag in the region.
- A long list does arrive on two rows, so the reader must rejoin them.
- Today's parser reads the same concerns and round metadata from all six captures,
  with nothing reported as unrecovered.

## Format

```
Round: 2 @ 2026-08-11T14:03:27Z
Send: 1a, 2, 3
```

- `Send: none` when the block has rows and none is suggested.
- No `Send:` line in a metadata-only block, because `is_metadata_only_block` must
  keep certifying it.

## Steps

### 1. Parser: `.aitask-scripts/monitor/concern_parser.py`

Add a separate `suggested_ids(capture_text) -> frozenset[str]` after
`parse_block_meta`. `BlockMeta` stays the round's identity, and `Concern` is
unchanged.

```python
_SEND_LINE = re.compile(r"^\s*Send:\s*(?P<ids>.*\S)\s*$")
_SEND_ID = re.compile(_ID_TOKEN)

def suggested_ids(capture_text):
    region = _last_block_region(capture_text, require_close=True)
    if region is None or review_label(capture_text):
        return frozenset()              # an ordinary review suggests nothing
    head = []
    for row in region.splitlines():
        if _looks_like_marker(row):
            break                       # the items start here
        if row.strip():
            head.append(row.strip())
    if not head or _META_LINE.match(head[0]) is None:
        return frozenset()
    match = _SEND_LINE.match(" ".join(head[1:]))
    if match is None:
        return frozenset()
    parts = [_SEND_ID.fullmatch(p.strip()) for p in match["ids"].split(",")]
    concerns, unparsed = _scan_items(region, triage=is_triage_block(capture_text))
    if unparsed or not all(parts):
        return frozenset()
    count = Counter(c.concern_id for c in concerns)
    ids = (m["cid"].lower() for m in parts)
    return frozenset(cid for cid in ids if count[cid] == 1)
```

- **One slot.** The list is read only directly under a valid `Round:` header: the
  first non-blank row is the header, and the rows from there to the first
  marker-like row must be exactly the list (one row, or wrapped). Prose before or
  after it, or a missing or malformed header, gives the empty set.
- **Not on ordinary reviews.** A block with one of the four review labels suggests
  nothing. A block whose label was lost is still read, since only `>ct` writes the
  line.
- **No ambiguity.** An id counts only when exactly one parsed row has it. When any
  marker-looking row could not be parsed, the whole block suggests nothing, because
  the lost row may carry the same id as a surviving one. This is the only home of
  the rule, so the picker needs none of its own.
- Otherwise all or nothing: `none`, an absent line or a damaged id gives the empty
  set, and the block looks as it does today.
- **Only a finished block.** Unlike `parse_concerns`, it requires the closing fence.
  `c` may open the picker while the shadow is still printing, and an id that is unique
  so far can turn out to be repeated; the open picker would keep the wrong highlight.
  `parse_concerns` stays forgiving, so an unfinished block can still be picked from,
  without highlights. The last block wins, as everywhere.
- Add it to the module docstring: the format sketch and the entry-point table.

A prototype of this reader returned the right ids for all six real captures. It
returned nothing for the unparsed-row case, a plan-challenge block, prose before or
after the line, a missing or malformed header, `none`, and an unfinished block. The tests in step 5 cover
the rest (damaged id, absent line, all four labels).

### 2. Picker: `.aitask-scripts/monitor/monitor_shared.py`

- Constant beside the id-column constants:
  `_SUGGESTED_ID_STYLE = "bold #000000 on #50FA7B"`. This is the board palette's
  green, as hex because named colours depend on the theme. The explicit foreground
  keeps it readable on focused, dimmed and rejected rows.
- `_ConcernRow.__init__` gets `suggested: bool = False`. In `_id_seg` the id's style
  is `_SUGGESTED_ID_STYLE` when suggested, else `bold reverse`. The plain text and
  the width do not change.
- `ConcernPickerModal.__init__` gets the keyword
  `suggested_ids: "frozenset[str]" = frozenset()`, and `compose` passes
  `suggested=concern.concern_id in self._suggested_ids`. A row without an id has
  `""`, which is never in the set.
- Pass `suggested_ids=suggested_ids(text)` at both `ConcernPickerModal(...)` calls
  and add the import: `monitor_app.py` (~3694) and `minimonitor_app.py` (~8140).
  `text` is the capture the concerns came from, including after the deeper
  re-capture.

### 3. Shadow procedure: `.claude/skills/aitask-shadow/`

`concern-triage.md`, section 6:

- The prose closes with one plain line naming what to forward and what to leave,
  covering **every** row of the new block and not only the triaged families.
- New bullet in the list of differences, **Send line**: directly under `Round:`,
  `Send: <ids>`, comma-separated, plain text.
  - It is the same set as that prose line. It may include untagged rows and may
    leave out a `rec` row.
  - Every id is one in this block. At most one row per family, and a covered
    concern is sent through its shared row.
  - `Send: none` when nothing is suggested; no line in a metadata-only block.
  - When the block was already a triage, write the line again for the new block;
    never copy the old one.
- "When nothing was selected" (step 3) and step 6: when a block is still emitted
  because step 2 removed a row, the forwarding line and `Send:` are still written.
- The worked example gets the `Send: 1, 2a` line and the matching prose sentence.
  The fences stay out of the example (`TestShadowDocsNotParserLive`).

`concern-format.md`:

- New "Send line" subsection after "Round header": grammar, placement, the measured
  renderer table, and how it reads when absent or unreadable.
- "Triage blocks": who writes it. "What the picker shows": the green id. "Where it
  lives": add `suggested_ids` to the parser's function list.

### 4. Documentation (current state only)

- `website/content/docs/skills/aitask-shadow.md`: "Cost-benefit triage" (suggested
  rows are highlighted in the picker; a hint only) and "The concern block" (a
  **Send line** bullet).
- `website/content/docs/tuis/monitor/reference.md`: the **Id** bullet under "Rows".
- `website/content/docs/tuis/minimonitor/how-to.md`: the paragraph on triage in step 3.
- `aidocs/framework/shadow_agent.md`, "Cost-benefit triage": why the shadow writes
  the list instead of the picker guessing from tags. Also correct "no grammar … of
  its own".

### 5. Tests

- `tests/test_concern_parser.py`, new `TestSuggestedIds`:
  - one row, and the measured two-row wraps from Codex and OpenCode;
  - `none`, absent, a bad id, a trailing comma → empty;
  - near misses (`#3`, `4A`) normalized;
  - slot: prose before the line, prose after it, no `Round:` or a malformed one →
    empty; `Send:` inside a body or after an item ignored; last block wins;
  - a block with each of the four review labels → empty; a lost label is still read;
  - an unknown id and an id on two rows are left out, and the other listed ids stay;
  - the reported case: a bracket-stripped `- high | 1 rec correct …` beside a
    surviving `- [low | 1 drop other] …` with `Send: 1` → empty; the control, the
    same block without the stripped row, gives `1`;
  - unfinished block: the same rows with `Send: 1` cut off before the second row that
    carries id 1 → empty, while `parse_concerns` still returns the first row; complete
    with a unique id → `1`; complete with the repeated id → empty;
  - concerns, `parse_block_meta`, `unrecovered_markers`, `is_triage_block` and the
    clipboard payload identical with and without the line; `read_raw_concerns`
    gives the same tally and identity at several widths;
  - a metadata-only block plus `Send: none` is not certified (this pins why the
    line is left out there).
- Same file, `TestTriageBlockConventions`: the worked example's `Send:` ids all
  exist in the example, and the procedure states the rule.
- `tests/test_concern_picker_modal.py`, `ConcernIdColumnTests`:
  - only suggested ids get the style, including an untagged row, and a `rec` row
    that is not listed does not;
  - end to end from block text: repeated ids and the reported unparsed-row case
    highlight nothing;
  - the prefix text and width are the same with and without a suggestion;
  - no row starts selected, and confirming at once forwards nothing.
- `tests/test_minimonitor_concern_action.py` and `tests/test_monitor_concern_action.py`:
  the `Send:` ids on the captured pane reach the modal.
- `tests/test_markup_colour_contract.py`: ratify the constant. Composited: a suggested
  id paints that background and foreground on a normal, focused, informational and
  rejected row, and differs from an ordinary id.

### 6. Tell the live-check task

t2630 is the live check of concern numbering and includes `>ct`. Send it an
`./ait note`: triage blocks now carry a `Send:` line, so its `>ct` item can also
compare that line with the prose and with the green ids.

### Post-phase (risk mitigations)

1. [live_send_line_trials] With the final wording of `concern-triage.md`, run `>ct`
   headless on synthetic blocks, in parallel, in five cases:

   | case | the raw block must have |
   |---|---|
   | first triage with cheap untagged rows | one `Send:` line with ids |
   | second triage of a triaged block | one `Send:` line with ids, written anew |
   | store removed a row, nothing left to select, rows remain | one `Send:` line |
   | rows remain, none worth forwarding | the literal line `Send: none` |
   | store removed every row | no `Send:` line, and `is_metadata_only_block` is true |

   Check the raw text first, because `suggested_ids()` returns the same empty set for
   an absent line, an unreadable one and `none`: the line's presence or absence, its
   place directly under `Round:`, and the literal `Send: none`. Then compare the raw
   list with the prose forwarding line, and check that `suggested_ids()` returns
   exactly that list. If a case fails, fix the wording and rerun all five. Record the
   results in the plan.

## Files to change

- `.aitask-scripts/monitor/concern_parser.py`
- `.aitask-scripts/monitor/monitor_shared.py`
- `.aitask-scripts/monitor/monitor_app.py`
- `.aitask-scripts/monitor/minimonitor_app.py`
- `.claude/skills/aitask-shadow/concern-triage.md`
- `.claude/skills/aitask-shadow/concern-format.md`
- `website/content/docs/skills/aitask-shadow.md`
- `website/content/docs/tuis/monitor/reference.md`
- `website/content/docs/tuis/minimonitor/how-to.md`
- `aidocs/framework/shadow_agent.md`
- `tests/test_concern_parser.py`
- `tests/test_concern_picker_modal.py`
- `tests/test_minimonitor_concern_action.py`
- `tests/test_monitor_concern_action.py`
- `tests/test_markup_colour_contract.py`

## Verification

- Run the five changed test files, plus `tests/test_textual_markup_colours.py`,
  `tests/test_concern_body_display_contract.py`, `tests/test_shadow_seam.py` and
  `tests/test_skill_render_aitask_shadow.sh`.
- `./.aitask-scripts/aitask_skill_verify.sh`; regenerate goldens only if a render
  changed.
- `python3 check_links.py --build` in `website/`.
- Feed the six real captures through `suggested_ids()`.
- Look at the picker in a real tmux pane, wide and at minimonitor width, with a block
  that has a suggested, an unsuggested, an informational and a repeated id.

Then Step 9 (Post-Implementation): gates, archival and push of the task data.

## Accepted limits

- One unparsed marker-looking row turns the highlight off for the whole block, even when
  that row is only a wrapped body row that looks like a marker. The picker already
  shows its "could not be parsed" warning then.
- A block with no closing fence, whether still printing or damaged, has no highlights.
  Pressing `c` again once it is finished shows them.
- If a second triage changes only the `Send:` line, minimonitor's toast does not fire
  again (its key is round plus payload). Pressing `c` always reads the current block.
- The highlight has no legend in the picker itself; the docs explain it.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
- The highlight is only as right as the line the shadow writes: a live shadow may leave `Send:` out or list a different set than its prose · severity: low (residual, addressed by inline post-phase live_send_line_trials; t2630 checks it again with real shadows) · → mitigation: inline post-phase live_send_line_trials

### Planned mitigations
- timing: post-phase | name: live_send_line_trials | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: the shadow omits the Send line or writes one that disagrees with its prose | desc: run >ct headless on five synthetic blocks with the final wording, assert the literal Send line, and compare it with the prose

## Implementation progress

- [x] Steps 1-5: parser, picker, both apps, shadow procedure, docs, tests.
- [x] Step 6: note sent to t2630.
- [x] Post-phase live_send_line_trials: passed.

### Trial results (final wording of `concern-triage.md`)

Each case ran headless on Claude Code and on Codex, on a synthetic plan (ten runs).
Raw text was checked first, then the prose, then `suggested_ids()`.

| case | Claude Code | Codex |
|---|---|---|
| first triage, cheap untagged rows | `Send: 1, 2a` | `Send: 1, 2a` |
| second triage of a triaged block (old line `1, 2a`) | `Send: 1, 2a, 3a` | `Send: 1, 2a, 3` |
| store removed a row, rows remain | `Send: 2a` | `Send: 2a` |
| rows remain, none worth forwarding | `Send: none` | `Send: none` |
| store removed every row | no line, metadata-only | no line, metadata-only |

Every line was directly under `Round:`, equal to the prose forwarding line, and read
back exactly. OpenCode was not part of the trials; only its rendering was measured.

### Notes

- The forwarding line in the prose was not asked for by the procedure before, although
  shadows wrote it. It is now a rule, because the `Send:` line repeats it.
- The sentence "then emit the block as step 6 describes" is pinned by
  `tests/test_skill_render_aitask_shadow.sh`, so it was kept.

## Post-Review Changes

### Change Request 1 (2026-12-30 11:52)
- **Requested by user:** three shadow concerns on the implementation, each verified and valid.
- **Changes made:**
  1. `SuggestedIdPaintingTests` removes `NO_COLOR` for its own run and restores it. The failure was reproduced first with `NO_COLOR=1`; the file now passes with and without it.
  2. `concern-format.md`: `rec` is the preferred remedy for its family, and the `Send:` line says what to forward. The review-label paragraph names both consumers of the labels.
  3. `suggested_ids` returns on an unreadable entry or `none` before it scans the items.
- **Files affected:** `tests/test_markup_colour_contract.py`, `.claude/skills/aitask-shadow/concern-format.md`, `.aitask-scripts/monitor/concern_parser.py`
- **Concern resolutions:** concern 2: fixed in `concern-format.md`; a search found no other page with either statement.

## Final Implementation Notes

- **Actual work done:** as planned. `>ct` writes `Send: <ids>` or `Send: none` directly under the `Round:` line; `concern_parser.suggested_ids` reads it strictly; the shared concern picker shows those ids in black on green in monitor and minimonitor. Nothing is selected, forwarded, rejected or stored by it.
- **Deviations from plan:** the triage procedure also makes the closing "Forward ... Leave ..." sentence a rule, because the `Send:` line repeats it and nothing asked for it before. `concern-format.md` got two corrections outside the planned sections after review: the meaning of `rec`, and the consumers of the review labels.
- **Files added during implementation:** None
- **Issues encountered:** the new colour test depended on `NO_COLOR` being unset (found in review, fixed). One sentence of the procedure is pinned by `tests/test_skill_render_aitask_shadow.sh` and was kept word for word.
- **Key decisions:** the set is written by the shadow and never derived from tags. Any doubt gives no highlight, and that rule lives only in the parser. The closing fence is required here although `parse_concerns` does not need it, because an open picker would keep a highlight that later rows make wrong.
- **Documentation review:** `skills/aitask-shadow.md`, `minimonitor/how-to.md`, `monitor/reference.md`: level ok, claims ok, reader not run (not beginner pages). `aidocs/framework/shadow_agent.md`: claims ok, no `depth` field (left: aidocs pages carry no site frontmatter). On all four, only the changed passages and the sections around them were read (left: the rest is unchanged by this task).
- **Upstream defects identified:** None
- **Not tested:** a live shadow session, and OpenCode writing the line itself. t2630 is the live check and was sent a note.
