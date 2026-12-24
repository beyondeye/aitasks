---
priority: low
priority_changed_at: 1798132412234-5a465782
priority_reasons: [edge_case]
priority_explanation: "No known caller repeats a merge in the main checkout with a different source branch."
priority_verified_at: 2026-12-24 19:13
effort: low
depends: []
issue_type: bug
status: Ready
labels: [task-workflow, worktree, git]
gates: [risk_evaluated]
anchor: 600
followup_kind: upstream_defect
created_at: 2026-12-24 19:09
updated_at: 2026-12-24 19:13
---

## Origin

Spawned from t2510_4 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_merge_task.sh:385 — in the main checkout, a repeated begin by the same owner accepts a different source branch, while the reservation keeps recording the first one`

## Diagnostic context

A repeated `begin` by the owner re-enters its reservation. For `linked` and old-style reservations, t2510_4 made it refuse (exit 2, still held) when the source or output branch differs from the recorded one. `root` reservations are exempt from that comparison, so the second source is merged while `cleanup` still acts on the recorded first one.

## Suggested fix

Check whether a legitimate caller repeats `begin` in the main checkout with another source. If none does, drop the `root` exemption from the comparison and add a case next to the existing re-entry cases in `tests/test_merge_lock_broker.sh`.
