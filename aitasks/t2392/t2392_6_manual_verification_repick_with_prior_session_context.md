---
priority: medium
effort: medium
depends: [t2392_5]
issue_type: manual_verification
status: Ready
labels: [verification, manual]
verifies: [2392_1, 2392_2, 2392_3, 2392_4, 2392_5]
premise_baseline: b64928a6413a8d60c30d2f96bd7d2c82ab170b8d @ 2026-11-30 09:30
anchor: 2392
followup_kind: manual_verification
created_at: 2026-11-30 09:30
updated_at: 2026-11-30 09:30
---

## Manual Verification Task

This task is handled by the manual-verification module: run
`/aitask-pick <id>` and the workflow will dispatch to the
interactive checklist runner. Each item below must reach a
terminal state (Pass / Fail / Skip) before the task can be
archived; Defer is allowed but creates a carry-over task.
