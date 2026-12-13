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

> [t2392_3] Freeze a Claude agent mid-planning after answering one of its questions, then press C: the replacement shows "Prior session: digest read" naming the record and attempt

### Source

- **Manual-verification task:** `aitasks/t2392/t2392_6_manual_verification_repick_with_prior_session_context.md` (item #9)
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

Reproduce the failure locally (see the commits and files above, and the origin archived plan for implementation context), identify the offending change, and fix. This task was auto-generated from a manual-verification failure in t2392_6 item #9.

### Observed (t2392_6 live runs, 2026-12-13, framework HEAD d278f2c4a)

- **Claude Sonnet 5.5, 2 of 2 runs, paraphrased the survey line.** One was a real freeze mid-planning after both questions were answered; the other was a C on a Ready-task record. In both, `status` returned `PRIOR_CONTEXT:<record>|<nonce>|…` and `show` succeeded. The agent then printed prose such as "Digest <record> was read from the prior session and is N bytes with no truncation…" and never printed `Prior session: digest read — record …, attempt …, sources …`. The attempt (nonce) was never named. In run A the crash-recovery block also printed "Prior session: digest read, record <id> (…)" without the attempt. In the first run the agent had grepped the `## Survey line` section just before paraphrasing it.
- **Claude Opus 5.5 (2 of 2) and Codex `gpt6_2_sol` (1 of 1) printed the line verbatim.**
- So the `repick-survey-line-verbatim-v1` rule holds for the default pick model but not for Sonnet. A fix is likely needed in `prior-session-context.md` `## Survey line`, and possibly in how `crash-recovery.md` quotes the line. One option: have `aitask_repick_context.sh status` emit the finished line itself, so the agent only echoes it. Then reproduce with `claudecode/sonnet5_5`.
- Full run record: `aiplans/p2392/p2392_6_manual_verification_auto.md` (Item 9).
