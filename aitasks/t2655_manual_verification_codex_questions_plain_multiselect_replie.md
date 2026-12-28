---
priority: medium
effort: medium
depends: [2649]
issue_type: manual_verification
status: Ready
labels: [verification, manual]
verifies: [2649]
premise_baseline: 4c0f0d1dffa605e8c833bb43e749b5358918b820 @ 2026-12-28 13:06
anchor: 2281
followup_kind: manual_verification
created_at: 2026-12-28 13:06
updated_at: 2026-12-28 13:06
---

## Manual Verification Task

This task is handled by the manual-verification module: run
`/aitask-pick <id>` and the workflow will dispatch to the
interactive checklist runner. Each item below must reach a
terminal state (Pass / Fail / Skip) before the task can be
archived; Defer is allowed but creates a carry-over task.

**Related to:** t2649
