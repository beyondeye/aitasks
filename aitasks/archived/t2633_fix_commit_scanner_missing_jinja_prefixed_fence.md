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
assigned_to: daelyasy@hotmail.com
anchor: 1343
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-23 17:36
updated_at: 2026-12-24 19:16
completed_at: 2026-12-24 19:16
archival_id: arc_83b282628d8a4ed0
---

## Origin

Spawned from t1343_2 during Step 8b review.

## Upstream defect

- `.claude/skills/task-workflow/integration-child.md:437 — test_no_unscoped_task_commit.sh reports this commit instruction as unscoped although it has a pathspec, so 1 assertion fails; either the instruction or the scanner needs a change`

## Diagnostic context

`bash tests/test_no_unscoped_task_commit.sh` on main ends 102 passed, 1 failed:

```
FAIL: unscoped MAIN-branch commit(s) INSTRUCTED — an agent will run these:
  UNSCOPED: .claude/skills/task-workflow/integration-child.md:437:    git commit -F - -- ":(literal)<changed file>"... <<'MSG'
```

The line arrived with t2510_3 (commit 9fcfddea9) and fails on a clean copy of that commit too.

Cause, read from the scanner's code: `MD_JOIN_AWK` recognises a fence only when a line starts with optional spaces and three backticks. The opener at line 432 follows a Jinja tag on the same line (`{% if … %}` and then the fence), so it is missed. The block is then read as prose, and `scan_md_plain` reports any unformatted `git commit -…` in prose without looking for a pathspec.

The missed opener also inverts the fence state up to the next recognised fence line. Text there is judged by the wrong rules, so a real unscoped commit could be judged wrongly as well.

## Suggested fix

Let the fence pattern accept leading Jinja tags (`{% … %}`), and add fixtures for an `{% if %}` / `{% else %}` pair of such fences: one scoped commit that must pass and one unscoped commit that must be reported in each. Changing only the instruction's layout would leave the blind spot. Check that no other scanned file changes its verdict.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-24T15:01:24Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-24T15:03:38Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-24T17:15:43Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-24T17:16:37Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:ed8c677f06aa9c3b

> **✅ gate:risk_evaluated** run=2026-12-24T17:16:37Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2633/risk_evaluated_2026-12-24T17:16:37Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-24T17:17:06Z status=pass attempt=1 type=human
>
> Note: archival:arc_83b282628d8a4ed0
