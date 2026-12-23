---
priority: medium
effort: medium
depends: []
issue_type: bug
status: Ready
labels: [task-workflow, tests]
gates: [risk_evaluated]
anchor: 600
followup_kind: upstream_defect
created_at: 2026-12-23 09:09
updated_at: 2026-12-23 09:09
---

## Origin

Spawned from t2510_3 during Step 8b review.

## Upstream defect

- `tests/test_task_workflow_reentry_drift.sh:448 — its negative controls rewrite the live skill sources in place, so any suite running beside it can read broken text`

## Diagnostic context

`negctrl()` runs `_sed_swap` on files under the live `.claude/skills/task-workflow/`, runs the suite again as a child, then restores them. While a control runs, every other reader of that tree (render, golden and skill-verify suites, or another agent's session) sees the broken text. During t2510_3 suites that ran beside it gave false failures and had to be run in separate checkouts. A killed run can also leave the source broken.

## Suggested fix

Copy the files the guards read into a scratch directory and point both the parent and the `AIT_NEGCTRL_CHILD=1` run at that copy. Each control must still fail for its named guard. Add a check that the live sources are byte-identical before and after.

t2580 edits the same file (stale POSTIMPL anchors); coordinate the order.
