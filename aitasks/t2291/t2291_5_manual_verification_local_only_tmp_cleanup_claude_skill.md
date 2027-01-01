---
priority: medium
effort: medium
depends: [t2291_4]
issue_type: manual_verification
status: Ready
labels: [verification, manual]
verifies: [2291_1, 2291_2, 2291_3, 2291_4]
premise_baseline: b2ba9815b0c5cecf83b99d9daab9afb19ad84b55 @ 2027-01-01 13:38
anchor: 2291
followup_kind: manual_verification
created_at: 2027-01-01 13:38
updated_at: 2027-01-01 13:38
---

## Manual Verification Task

This task is handled by the manual-verification module: run
`/aitask-pick <id>` and the workflow will dispatch to the
interactive checklist runner. Each item below must reach a
terminal state (Pass / Fail / Skip) before the task can be
archived; Defer is allowed but creates a carry-over task.
