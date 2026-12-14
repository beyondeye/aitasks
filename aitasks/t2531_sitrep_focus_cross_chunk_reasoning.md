---
priority: medium
effort: high
depends: [2520]
issue_type: feature
status: Ready
labels: [sitrep]
gates: [risk_evaluated]
anchor: 2416
created_at: 2026-12-14 15:44
updated_at: 2026-12-14 15:44
---

## Origin

Follow-up requested by the user while planning t2520 (durable `>a` findings),
kept out of t2520's scope on purpose. Plan of t2520:
`aiplans/p2520_sitrep_focus_long_capture_budget.md`.

## Problem

`>a <agent>` (sitrep skill) reads a frozen agent's capture chunk by chunk and,
after t2520, stores one finding per line (`ait sitrep focus note`: a capture
range plus one line of text). Findings are independent notes. Whether an early
finding is still valid depends on what happens later in the transcript: a
question gets answered, a failure gets fixed, a decision is revised, a
commitment is cancelled. Today that is left to the reviewing agent's memory
while it folds the findings page by page, so an obsolete finding can become a
sitrep item, and two findings about the same work can become two items.

## Goal

Structured reasoning across chunks: track **commitments, decisions, questions
and failures** together with their later **resolutions, revisions or
cancellations**, so that obsolete findings do not become sitrep items.

## Requirements

- A finding can be marked as resolving, revising or cancelling an earlier one,
  by reference (finding numbers are stable once the list is closed).
- The fold in step 5 of `>a` uses those links mechanically instead of relying
  on what the session remembers.
- Exact evidence ranges are kept for both the original and the resolving
  passage.
- Works with paged reading of the findings list (a resolution may be many
  pages after what it resolves).
- Single user approval for the batch stays.
- Evaluate against the review-quality benchmark
  (`sitrep_focus_review_quality_benchmark`) when it exists: distant
  resolutions and contradictory decisions are its test cases.

## Where to look

- `.aitask-scripts/lib/sitrep_focus.py` and `lib/sitrep_focus_notes.py`
  (the findings list format and its limits: 2000 findings, 500 bytes of text
  each, 128 KiB in total).
- `.claude/skills/aitask-sitrep/SKILL.md.j2`, `>a` steps 4 and 5.
- `aidocs/framework/sitrep.md`, "Focused review of one frozen agent".
