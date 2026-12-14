---
priority: medium
effort: medium
depends: [t2520_2]
issue_type: manual_verification
status: Ready
labels: [verification, manual]
verifies: [2520_1, 2520_2]
premise_baseline: 4952425ef3934e04d6ab39643c51fb35ce8b0f6d @ 2026-12-14 15:43
anchor: 2416
followup_kind: manual_verification
created_at: 2026-12-14 15:43
updated_at: 2026-12-14 15:43
---

## Manual Verification Task

This task is handled by the manual-verification module: run
`/aitask-pick <id>` and the workflow will dispatch to the
interactive checklist runner. Each item below must reach a
terminal state (Pass / Fail / Skip) before the task can be
archived; Defer is allowed but creates a carry-over task.
