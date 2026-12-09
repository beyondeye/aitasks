---
priority: medium
effort: medium
depends: [2443]
issue_type: manual_verification
status: Ready
labels: [verification, manual]
verifies: [2443]
premise_baseline: 8f433bc3e0149961e1b482b79706cb4cd5889113 @ 2026-12-09 18:16
anchor: 2034
followup_kind: manual_verification
created_at: 2026-12-09 18:16
updated_at: 2026-12-09 18:16
---

## Manual Verification Task

This task is handled by the manual-verification module: run
`/aitask-pick <id>` and the workflow will dispatch to the
interactive checklist runner. Each item below must reach a
terminal state (Pass / Fail / Skip) before the task can be
archived; Defer is allowed but creates a carry-over task.

**Related to:** t2443
