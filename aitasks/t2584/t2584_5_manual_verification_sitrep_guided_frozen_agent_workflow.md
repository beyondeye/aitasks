---
priority: medium
effort: medium
depends: [t2584_4]
issue_type: manual_verification
status: Ready
labels: [verification, manual]
verifies: [2584_1, 2584_2, 2584_3, 2584_4]
premise_baseline: 5b2d1d4268afe3a2c96e2d7fa47c42e89f5998c8 @ 2026-12-21 22:54
anchor: 2584
followup_kind: manual_verification
created_at: 2026-12-21 22:54
updated_at: 2026-12-21 22:54
---

## Manual Verification Task

This task is handled by the manual-verification module: run
`/aitask-pick <id>` and the workflow will dispatch to the
interactive checklist runner. Each item below must reach a
terminal state (Pass / Fail / Skip) before the task can be
archived; Defer is allowed but creates a carry-over task.
