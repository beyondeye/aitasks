---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [task-workflow, tests]
gates: [risk_evaluated]
anchor: 600
followup_kind: upstream_defect
created_at: 2026-12-18 00:21
updated_at: 2026-12-18 00:21
---

## Origin

Spawned from t2510_2 during Step 8b review (split out of t2573).

## Upstream defect

- `tests/test_task_workflow_reentry_drift.sh:282 — the POSTIMPL anchor regex no longer matches .claude/skills/task-workflow/SKILL.md, so two guards fail on main`

`bash tests/test_task_workflow_reentry_drift.sh` on main (2026-12-18):

```
FAIL: pa-reentry-preflight-is-on-the-implement-arm (expected '1', got '0')
sed: -e expression #1, char 1: unknown command: ','
FAIL: pa-postimpl-explains-the-omission (expected output containing 'The **Parallel-Admission Preflight** is omitted here', got '')
Results: 94/96 passed, 2 failed
```

(t2510_2 saw 4/96 failing on an earlier clean HEAD; two of those have since
gone green.)

## Diagnosis

Lines 282 and 293 locate the POSTIMPL re-entry route with the literal
`` **`POSTIMPL`** → **first run the merge-target sync ``. t2536 (commit
3d8e5ae90, 2026-12-16) reworded that line in `task-workflow/SKILL.md` (now
line ~430) to `` **`POSTIMPL`** → **first run the review-cycle self-heal
below, then the merge-target sync pre-flight, then** ``. The anchor finds
nothing, so:

- `pa-reentry-preflight-is-on-the-implement-arm` compares against an empty
  offset and fails;
- `postimpl_line` is empty, `sed -n ",\$p"` is the `unknown command: ','`
  error, and `pa-postimpl-explains-the-omission` searches an empty block.

The skill text is probably still correct (the preflight still sits on the
IMPLEMENT arm); the guard is stale. Confirm that before changing the test.

## Suggested fix

Re-anchor both guards on a stable prefix such as `` **`POSTIMPL`** → **first
run `` (or the route label alone), and make an empty anchor offset/line a
loud FAIL naming the missing anchor rather than an empty-input cascade. Check
the matching `negctrl` at line ~526 still bites after the change.
