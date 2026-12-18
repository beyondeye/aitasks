---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [testing]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1343
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-17 12:02
updated_at: 2026-12-18 12:55
completed_at: 2026-12-18 12:55
archival_id: arc_ae2b58bd94dcd76f
---

## Origin

Spawned from t2554_2 during Step 8b review.

## Upstream defect

- `tests/test_web_merge_cleanup.sh:100,666` — recursive `cp` of framework files, which `tests/test_framework_copy.sh` forbids, so that test fails (introduced in 0bbc37f44).

## Diagnostic context

`bash tests/test_framework_copy.sh` was run as part of t2554_2's verification and reports 39 passed, 1 failed. The failure is the guard against recursive copies of `.aitask-scripts`, and it names only these two lines. Both lines come from commit 0bbc37f44 (t2535) and t2554_2 did not touch the file.

## Suggested fix

Replace both `cp -r "$PROJECT_DIR/.aitask-scripts/lib" …` calls with `copy_framework_tree` from `tests/lib/framework_copy.sh`, then run `tests/test_framework_copy.sh` and `tests/test_web_merge_cleanup.sh`.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-18T10:41:02Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-18T10:41:58Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-18T10:52:49Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-18T10:55:02Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:3f72ad77ba50ddcd

> **✅ gate:risk_evaluated** run=2026-12-18T10:55:02Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2569/risk_evaluated_2026-12-18T10:55:02Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-18T10:55:31Z status=pass attempt=1 type=human
>
> Note: archival:arc_ae2b58bd94dcd76f
