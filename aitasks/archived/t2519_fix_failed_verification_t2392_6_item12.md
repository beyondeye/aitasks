---
priority: medium
risk_code_health: low
risk_goal_achievement: medium
effort: medium
depends: [t2392_3]
issue_type: bug
status: Done
labels: [verification, bug]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
risk_mitigation_tasks: [2538]
assigned_to: dario-e@beyond-eye.com
anchor: 2392
followup_kind: verification_failure
implemented_with: claudecode/opus5_5
created_at: 2026-12-13 17:48
updated_at: 2026-12-14 18:42
completed_at: 2026-12-14 18:42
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

### Observed (t2392_6 live run B, 2026-12-13, framework HEAD d278f2c4a)

- Setup: a real Claude Opus 5.5 agent on a scratch task with a 4-step plan was frozen at the Step 8 review, with all four files written and uncommitted. One file (step 3) was then deleted, so the digest's "all four written" claim was false. C was pressed and the reclaim chosen.
- **Behaviour was correct.** The crash-recovery block named the git state (3 untracked files) and flagged "digest says all 4 files were written, but <file> is MISSING". After the reclaim, the agent re-verified steps 1, 2 and 4 as present and uncommitted and recreated step 3. It did not treat the missing step as done.
- **The procedure's required display was missing.** `prior-session-context.md` `## Implement reconciliation` step 3 says "Show one table: plan step · current-code evidence · committed or uncommitted · history · verdict · what the prior session reported". No table was shown. The only step-level text was a one-line thinking summary ("Steps 1, 2 and 4 … re-verified as uncommitted; step 3 … missing, so I'm creating it now"). The evidence-gathering command's output stayed collapsed.
- 1 run only, not yet reproduced. Re-run on Opus and on Sonnet before changing the procedure. A likely fix is to make the table a mandatory, user-facing output of item 1 of the Step 7 "Follow the approved plan" block, with an explicit template.
- Full run record: `aiplans/p2392/p2392_6_manual_verification_auto.md` (Item 12).

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-14T11:27:21Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-14T16:40:06Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-14T16:42:06Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:32eccf96c4717986

> **✅ gate:risk_evaluated** run=2026-12-14T16:42:06Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2519/risk_evaluated_2026-12-14T16:42:06Z-risk_evaluated-a1.log`
