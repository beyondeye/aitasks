---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [task-workflow, tests]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 600
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-18 00:21
updated_at: 2026-12-27 10:51
completed_at: 2026-12-27 10:51
archival_id: arc_54d17bf26cb6088d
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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2510_3** id=2026-12-23T07:10:06Z.42a14c1e28b31d064ad8ae7e from=t2510_3 from_verified=yes at=2026-12-23T07:10:06Z base=9fcfddea9b30f1777224d441afd26c11bce36a07 base_branch=main dirty=yes host=omg16
>
> | Advisory, seen on main at t2510_3's commit 9fcfddea9: the same stale POSTIMPL anchor is also in tests/test_prior_session_context_procedure.sh:293 (check_direct_resume), which looks for "POSTIMPL → first run the merge-target sync". That suite fails 3 assertions, which looks like the same t2536 rewording. Consider fixing both files together. The reentry_drift suite is still at 94/96 with the two failures you list. t2510_3 also edited that suite's capture counts, so your line numbers may have moved.

> **👁 note:read** id=2026-12-24T17:10:14Z.4ce534304dace8e70f2bc8b7 by=t2580 at=2026-12-24T17:10:14Z mode=explicit ids=2026-12-23T07:10:06Z.42a14c1e28b31d064ad8ae7e

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-25T11:07:33Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-25T11:08:38Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-27T08:51:14Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-27T08:51:27Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:6e74289389cd82a7

> **✅ gate:risk_evaluated** run=2026-12-27T08:51:27Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2580/risk_evaluated_2026-12-27T08:51:27Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-27T08:51:46Z status=pass attempt=1 type=human
>
> Note: archival:arc_54d17bf26cb6088d
