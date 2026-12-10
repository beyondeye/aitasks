---
priority: low
effort: medium
depends: []
issue_type: refactor
status: Ready
labels: [task-workflow, skills]
gates: [risk_evaluated]
anchor: 2464
created_at: 2026-12-10 10:09
updated_at: 2026-12-10 10:09
---

## Goal

One helper call that runs the detection half of SKILL.md Step 3 checks 1–5
(Done but unarchived, orphaned parent with empty `children_to_implement`,
manual-verification task, gated task now archive-ready, in-flight resume
point) and returns a single route. Estimated saving ~40 procedure lines of
the ~70 these checks take.

## Output

`ROUTE:done_unarchived|orphan_parent|manual_verification|archive_ready|resume:<point>|fresh`
plus the facts each prompt needs (plan file, archived children, gate status).
It composes the existing calls (`aitask_query_files.sh`,
`aitask_gate.sh archive-ready` / `resume-point`). The prompts and actions for
each route stay in prose. Checks 6–8 (inbox, premise, related work) are out of
scope.

## Verification

One fixture task per route, plus precedence when two conditions hold.
