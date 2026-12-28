---
priority: medium-low
effort: low
depends: []
issue_type: performance
status: Ready
labels: [sitrep]
gates: [risk_evaluated]
anchor: 2525
followup_kind: review_finding
created_at: 2026-12-28 15:16
updated_at: 2026-12-28 15:16
---

## Origin

Review finding on t2525_2, kept out of that change on purpose.

## Problem

`aitask_priority.sh pending <id>...` runs the complete `survey()` of
`.aitask-scripts/lib/priority_pending.py` and judges every harvested follow-up to answer for the
named ones. Measured on this repository on 2026-12-28: 103 to 105 task lookups and about 0.4 s for
one task. The call runs directly before every priority question, and a backlog sweep (t2525_4) would
repeat it far more often.

## Proposed change

An optional set of requested ids that is applied before `_judge`. Discovery (banners, created lines,
review items, open questions) and the eligibility rules stay shared, so a named lookup cannot
disagree with the full survey. Without the argument nothing changes: `--summary`, `--questions`,
`--batch` and the plain listing still judge everything.

## Verification

- For every follow-up in a store, the named answer equals its line in the full survey, in all five
  states, and also for a dismissed question and for a task that is no follow-up.
- The number of task lookups for one id no longer grows with the number of follow-ups.
