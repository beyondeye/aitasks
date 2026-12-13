---
priority: medium
effort: medium
depends: [2392_3]
issue_type: bug
status: Ready
labels: [verification, bug]
anchor: 2392
followup_kind: verification_failure
created_at: 2026-12-13 17:48
updated_at: 2026-12-13 17:48
---

## Failed verification item from t2392_3

> [t2392_3] Freeze a Claude agent mid-implementation and press C: before continuing, the replacement shows a reconciliation of plan steps, git state and what the prior session reported, and does not treat an uncommitted step as done

### Source

- **Manual-verification task:** `aitasks/t2392/t2392_6_manual_verification_repick_with_prior_session_context.md` (item #12)
- **Origin feature task:** t2392_3
- **Origin archived plan:** `aiplans/archived/p2392/p2392_3_repick_context_task_workflow_consumption.md`

### Commits that introduced the failing behavior

- 9b0cba35b feature: Consume the prior-session digest in task-workflow (t2392_3)

### Files touched by those commits

- .agents/skills/task-workflow-remote-codex-/crash-recovery.md
- .agents/skills/task-workflow-remote-codex-/cross-repo-child-assignment.md
- .agents/skills/task-workflow-remote-codex-/planning.md
- .agents/skills/task-workflow-remote-codex-/prior-session-context.md
- .agents/skills/task-workflow-remote-codex-/SKILL.md
- .agents/skills/task-workflow-remote-codex-/workflow-end.md
- .claude/skills/task-workflow/crash-recovery.md
- .claude/skills/task-workflow/cross-repo-child-assignment.md
- .claude/skills/task-workflow/planning.md
- .claude/skills/task-workflow/prior-session-context.md
- .claude/skills/task-workflow-remote-/crash-recovery.md
- .claude/skills/task-workflow-remote-/cross-repo-child-assignment.md
- .claude/skills/task-workflow-remote-/planning.md
- .claude/skills/task-workflow-remote-/prior-session-context.md
- .claude/skills/task-workflow-remote-/SKILL.md
- .claude/skills/task-workflow-remote-/workflow-end.md
- .claude/skills/task-workflow/SKILL.md
- .claude/skills/task-workflow/workflow-end.md
- .opencode/skills/task-workflow-remote-/crash-recovery.md
- .opencode/skills/task-workflow-remote-/cross-repo-child-assignment.md
- .opencode/skills/task-workflow-remote-/planning.md
- .opencode/skills/task-workflow-remote-/prior-session-context.md
- .opencode/skills/task-workflow-remote-/SKILL.md
- .opencode/skills/task-workflow-remote-/workflow-end.md
- tests/golden/procs/task-workflow/cross-repo-child-assignment-default.md
- tests/golden/procs/task-workflow/planning-default.md
- tests/golden/procs/task-workflow/planning-fast.md
- tests/golden/procs/task-workflow/planning-remote.md
- tests/golden/procs/task-workflow/SKILL-default.md
- tests/golden/procs/task-workflow/SKILL-fast.md
- tests/golden/procs/task-workflow/SKILL-remote.md
- tests/test_prior_session_context_procedure.sh

### Next steps

Reproduce the failure locally (see the commits and files above, and the origin archived plan for implementation context), identify the offending change, and fix. This task was auto-generated from a manual-verification failure in t2392_6 item #12.
