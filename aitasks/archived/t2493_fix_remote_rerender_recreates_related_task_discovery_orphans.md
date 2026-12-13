---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [task_workflow, claudeskills]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
risk_mitigation_tasks: [2512]
assigned_to: dario-e@beyond-eye.com
anchor: 2392
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-11 12:29
updated_at: 2026-12-13 15:15
completed_at: 2026-12-13 15:15
---

## Origin

Spawned from t2392_3 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_skill_rerender.sh` — a `remote` rerender writes `related-task-discovery.md` into the `task-workflow-remote-` prerender dirs (`.claude/skills/task-workflow-remote-/`, `.agents/skills/task-workflow-remote-codex-/`, `.opencode/skills/task-workflow-remote-/`). `aitask_skill_verify.sh`'s headless closure then classifies those files as `PRERENDER_ORPHAN`. Rerender and verify disagree on the closure, so every remote rerender reintroduces the orphans that t2430 (411c32fe5) removed.

## Diagnostic context

- t2392_3 ran `./.aitask-scripts/aitask_skill_rerender.sh remote` on a clean tree (all three remote trees clean against HEAD beforehand). Besides the expected task-workflow files, the run created an untracked `related-task-discovery.md` in each of the three remote prerender dirs.
- No file in `.claude/skills/task-workflow/` references `related-task-discovery.md`. It is referenced by `aitask-explore/SKILL.md.j2`, `aitask-fold/SKILL.md.j2`, `aitask-contribution-review/SKILL.md` and `aitask-note/SKILL.md`. The rerender's closure for one of those skills probably resolves the shared procedure into the `task-workflow-remote-` dir, and verify does not count it as part of any headless closure. This is a hypothesis to confirm.
- Right after the rerender, `./.aitask-scripts/aitask_skill_verify.sh` failed with three `PRERENDER_ORPHAN:` lines, one per tree. t2392_3 deleted the three untracked files by hand, and verify was then OK.
- Related tasks:
  - t2381 (`deliver_opencode_headless_prerenders_whole`, in flight) records the 411c32fe5 deletion and the `PRERENDER_ORPHAN` guard;
  - t2478 (`stale_closure_render_cleanup_command`) is about deleting stale closure files, not about the rerender creating them.

## Suggested fix

Make the rerender and the verify guard use one closure definition: either the rerender stops writing `related-task-discovery.md` into the `task-workflow-remote-` dirs, or verify's headless closure includes it, whichever is correct for the skills that reference it. Add a test that a `remote` rerender on a clean tree leaves `aitask_skill_verify.sh` clean, with no new untracked files in the prerender dirs.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-13T07:40:54Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-13T10:49:51Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-13T13:15:27Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:fdc17edd5931ddab

> **✅ gate:risk_evaluated** run=2026-12-13T13:15:27Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2493/risk_evaluated_2026-12-13T13:15:27Z-risk_evaluated-a1.log`
