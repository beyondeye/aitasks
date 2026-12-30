---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: []
issue_type: enhancement
status: Done
labels: [shadow, concern_format, aitask_monitormini, aitask_monitor]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_6
created_at: 2026-12-30 09:00
updated_at: 2026-12-30 12:04
completed_at: 2026-12-30 12:04
archival_id: arc_f76edff5da2bc2c7
---

## Goal

After `>ct`, the shadow's prose ends with the list of concerns it suggests
forwarding ("Forward 1a, 2a, 3 and 4. Leave 5"). Put that same list in the
concern block in a form the parser can read, and let the concern picker
highlight those rows, for example with a green background on the concern id
instead of the plain highlight.

User's decision: the marker can be anything that parses easily. It is data only.
How a suggested concern looks is up to the picker.

## Why the block does not say it today

`>ct` tags (`rec`, `swap`, `drop`, `ask`) go only on the concerns it triaged.
Cheap concerns pass through with no tag, so the block does not say whether to
send them.

Measured on 149 distinct `>ct` blocks from local Claude and Codex transcripts
(869 rows):

- 357 rows (41%) have no tag, and 134 blocks contain at least one such row.
- The prose list could be read by a script in 123 blocks (approximate reading).
  Of those:
  - `rec` rows alone equal the list in 23;
  - `rec` plus every untagged row: 82;
  - `rec` plus untagged rows that are not `informational`: 97, the best guess;
  - 95 lists include an untagged row;
  - 9 lists leave out a `rec` row (for example "keep concern 2 with t78").

So the picker cannot work the list out from existing data. The shadow has to
write it.

## Proposed marker

One line inside the fences, directly under the `Round:` header:

```
Send: 1a, 2, 3
```

`Send: none` when the block has rows and none is suggested. No `Send:` line on a
metadata-only block: `is_metadata_only_block` accepts only the round header, and
a probe with `Send: none` there returned False.

Reasons to prefer it over a mark on each row:

- It has the same shape as the prose list, so the two are easy to keep equal.
- It uses none of the ~30 characters of a row's `region`.
- It is not part of any concern, so it is not in the forwarded payload, the
  rejection store or `concern_already_recorded`.
- The current parser ignores it. Probed with `-` and `•` rows, on one line and
  wrapped onto two: concerns, block metadata and triage detection were unchanged
  and nothing was reported as unrecovered.

**Check first: does the line survive the renderers?** If a renderer joins it onto
the `Round:` line, today's `parse_block_meta` returns
`reviewed_at='2026-08-11T14:03:27Z Send: 1a, 2'`, which breaks the review time.
Capture a real Codex and a real OpenCode shadow pane (and Claude) with this line
before settling on it. Either the parser handles the joined form, or use the
fallback: a plain word in the region next to the existing tag. Avoid markdown
punctuation such as `*`, which those renderers rewrite. A symbol in front of the
id (`+2a`, `*2a`) also makes the current parser lose the id.

## Touchpoints

- `.claude/skills/aitask-shadow/concern-triage.md`: section 6 (and the example)
  writes the line. It must be the same set as the prose recommendation, and may
  include untagged rows and leave out a `rec` row. Every id must be in the block.
  Cover the pass-through cases too: nothing selected but a block still emitted,
  and a second triage of a triaged block.
- `.claude/skills/aitask-shadow/concern-format.md`: "Round header", "Triage
  blocks", "What the picker shows".
- `.aitask-scripts/monitor/concern_parser.py`: read the line (near
  `parse_block_meta`) and expose the suggested ids to the picker. New `Concern`
  fields, if any, go at the end, because many call sites build it by position.
- `.aitask-scripts/monitor/monitor_shared.py`: `_ConcernRow._id_seg` (now
  `[bold reverse]`), and the picker modal that builds the rows. Monitor and
  minimonitor share this picker.
- Docs: `website/content/docs/skills/aitask-shadow.md` ("Cost-benefit triage",
  "The concern block"), `website/content/docs/tuis/monitor/reference.md` (picker
  "Rows"), `website/content/docs/tuis/minimonitor/how-to.md` (step on triage),
  and the triage section of `aidocs/framework/shadow_agent.md`.
- Tests: `tests/test_concern_parser.py`, `tests/test_concern_picker_modal.py`
  (`ConcernIdColumnTests`), and `tests/test_markup_colour_contract.py` for the new
  colour (Textual silently ignores unknown colour names).

## Behaviour to keep

- A hint only: nothing is preselected, forwarded, rejected or spun off by it.
- The id column keeps its width; only its colour changes.
- A block with no `Send:` line, or one that cannot be read, looks exactly as it
  does now. The picker does not guess from tags.
- Ids are labels, not keys. An unknown id highlights nothing, and an id that
  occurs more than once must not make the wrong row look suggested.
- The suggested look must stay readable on focused, dimmed (informational) and
  rejected rows.

## Out of scope

- A key that selects all suggested rows.
- Suggestions on ordinary review blocks (`>pc`, `>pa`, `>d`, `>i`).

## Related

- t1506 shows `follow-up` against `blocking` on the same picker row. Different
  question, same row: keep the two signals distinct.
- t2630 is the live check of concern numbering, including `>ct`.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-30T08:40:57Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-30T08:50:13Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-30T10:03:45Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-30T10:04:24Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:728c57c4831d723b

> **✅ gate:risk_evaluated** run=2026-12-30T10:04:24Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2691/risk_evaluated_2026-12-30T10:04:24Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-30T10:04:52Z status=pass attempt=1 type=human
>
> Note: archival:arc_f76edff5da2bc2c7
