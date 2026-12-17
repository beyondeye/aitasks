---
priority: medium
effort: medium
depends: [t2524_4]
issue_type: manual_verification
status: Ready
labels: [verification, manual]
verifies: [2524_1, 2524_2, 2524_3, 2524_4]
premise_baseline: 77a2e57aad4cb36a179cc212451b7af8944e8eaf @ 2026-12-17 10:03
anchor: 2524
followup_kind: manual_verification
created_at: 2026-12-17 10:03
updated_at: 2026-12-17 10:03
---

## Manual Verification Task

This task is handled by the manual-verification module: run
`/aitask-pick <id>` and the workflow will dispatch to the
interactive checklist runner. Each item below must reach a
terminal state (Pass / Fail / Skip) before the task can be
archived; Defer is allowed but creates a carry-over task.
