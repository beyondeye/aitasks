---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: []
issue_type: bug
status: Done
labels: [tests]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 600
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-23 17:46
updated_at: 2026-12-25 13:05
completed_at: 2026-12-25 13:05
archival_id: arc_3c93db7ebb6ccdb1
---

## Origin

Spawned from t2615 during Step 8b review.

## Upstream defect

- `tests/test_skill_render.sh:42 — writes _t777_2_test_* fixture skills into the live skill trees and a scratch profile into the live aitasks/metadata/profiles; tests/test_skill_render_uniform.sh:50, tests/test_skill_template.sh:177 and tests/test_skill_dispatch_contract.sh:76 write fixtures into the live skill trees the same way`

## Diagnostic context

These four suites create fixture skills in the project checkout and remove them on exit. Until then any suite, or `aitask_skill_verify.sh`, that walks the skill trees can pick them up, and a killed run leaves them behind. t2615 fixed the same defect in `tests/test_skill_verify.sh`. That suite copies the live tree at start, so it filters these suites' fixtures out of its copy by exact prefix (`FOREIGN_FIXTURE_PREFIXES`). A suite removing a fixture in the middle of that copy can still make the copy fail.

## Suggested fix

Run each suite in a scratch checkout, as `tests/test_skill_verify.sh` does: `hr_build_release_checkout` plus `.gitignore` and the profiles, then the copy's own scripts. If more suites need `carry_symlinks` or the setup steps, move them into a shared `tests/lib/` file instead of copying them. Assert isolation while a fixture exists, not after cleanup. When a suite stops writing live fixtures, drop its entry from `FOREIGN_FIXTURE_PREFIXES`.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-24T17:25:45Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-24T17:59:39Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-25T11:03:21Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-25T11:05:06Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:44557430eb5ecb34

> **✅ gate:risk_evaluated** run=2026-12-25T11:05:06Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2634/risk_evaluated_2026-12-25T11:05:06Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-25T11:06:31Z status=pass attempt=1 type=human
>
> Note: archival:arc_3c93db7ebb6ccdb1
