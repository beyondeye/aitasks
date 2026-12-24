---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: []
issue_type: bug
status: Done
labels: [shadow, concern_format]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2608
followup_kind: review_finding
implemented_with: claudecode/opus5_6
created_at: 2026-12-23 11:31
updated_at: 2026-12-24 19:21
completed_at: 2026-12-24 19:21
archival_id: arc_11a33893a03b9656
---

## Problem

A marker-looking row that the concern parser cannot use stays in the body of the
concern before it and is reported by `unrecovered_markers`. When that row carries
a trailer of its own, the trailer becomes the terminal one, so the preceding
concern takes over the row's disposition and impact vector, even though its own
trailer was already complete.

Reproduced with a complete concern followed by an outside-bracket row whose
priority is unknown:

```
- [high | first] A. Improves: correctness(high). Worsens: nothing. Effort: low. Disposition: blocking.
- 2 [urgent | second] B. Improves: correctness(low). Worsens: nothing. Effort: low. Disposition: informational.
```

- `parse_concerns` gives the first concern `informational`, `correctness(low)`.
- `read_raw_concerns` counts zero actionable and zero blocking concerns, so the
  minimonitor card can hide a blocking concern.
- With the two dispositions swapped, an informational concern turns blocking.

This is older than t2608. Before t2608 the row was not even reported.

## Goal

When a marker-looking row is reported and the body before it already ends in a
complete trailer, the preceding concern keeps its own disposition, verdict,
impact vector and effort.

## Constraints

- No text is lost: the body, the clipboard payload and the store line stay as they
  are now, including the reported row.
- Keep the wrap-collision guard: a quoted marker inside an unfinished body stays
  body text, and the concern's real trailer, which comes after it, still counts.
- An uncertain row is still never promoted to a concern.
- The picker and `read_raw_concerns` must agree on the counts.

## Starting points

- `.aitask-scripts/monitor/concern_parser.py`: `_scan_items` (the branch that
  appends to `unrecovered`), `_body_is_finished`, `_parse_trailer`.
- Check what `Concern.display_body()` shows when the metadata comes from an
  earlier trailer than the terminal one.

## Tests and docs

- Both directions: blocking followed by an informational row, and informational
  followed by a blocking one. Assert disposition, impact vector, exact body,
  payload, the report and the `read_raw_concerns` tally.
- Cover every reported shape, not only the unknown priority: a split bracket, the
  other glyph, a bracket-stripped marker.
- Update the "Misplaced ids" section of
  `.claude/skills/aitask-shadow/concern-format.md`, which states today's limit.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-24T16:36:27Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-24T16:41:25Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-24T17:16:54Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-24T17:20:59Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:907638bcc1955e20

> **✅ gate:risk_evaluated** run=2026-12-24T17:20:59Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2624/risk_evaluated_2026-12-24T17:20:59Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-24T17:21:28Z status=pass attempt=1 type=human
>
> Note: archival:arc_11a33893a03b9656
