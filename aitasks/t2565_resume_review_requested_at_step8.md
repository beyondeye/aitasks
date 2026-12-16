---
priority: low
effort: medium
depends: []
issue_type: enhancement
status: Ready
labels: [gates, task_workflow]
anchor: 2536
followup_kind: risk_mitigation
created_at: 2026-12-16 19:24
updated_at: 2026-12-16 19:24
---

## Origin
Risk-mitigation ("after") follow-up for t2536, created at Step 8d after implementation landed.

## Risk addressed
crash at Step 8 re-runs Step 7 before the review instead of resuming at the review

- **After a crash at Step 8, re-entry resumes at Step 7, not directly at the review** · severity: medium · optional per the task. The hold keeps archival withheld across any number of interruptions · → mitigation: resume_review_requested_at_step8

## Goal
Let task-workflow Re-entry Routing resume a task whose review hold is active
(`aitask_gate.sh review-hold <id>` exits 0) straight at the Step 8 review,
instead of re-running Step 7 first — but only after establishing that the
approved plan's implementation is present in the CURRENT checkout: inspect the
working tree / HEAD against the plan's touched paths. Never use a commit-history
grep: it matches message bodies and unrelated or reverted branches. When
presence is not established, fall back to Step 7 as today.

Scope: Re-entry Routing in `.claude/skills/task-workflow/SKILL.md`,
`crash-recovery.md`, the regenerated goldens and prerenders. The
`resume_point` contract stays 3-state; the hold and REVIEW display semantics
from t2536 (`gate_ledger._review_cycle`) are unchanged.
