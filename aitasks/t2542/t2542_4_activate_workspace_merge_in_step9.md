---
priority: high
effort: medium
depends: [t2542_3]
issue_type: feature
status: Ready
labels: [task-workflow, git, worktree, merge-broker]
gates: [risk_evaluated]
anchor: 2542
created_at: 2026-12-18 00:01
updated_at: 2026-12-18 00:01
---

## Context

Parent t2542 (full design: `aiplans/p2542_merge_workspace_publish_without_clean_root.md`,
sections "Broker flow", "Recovery" (user resolutions) and "t2542_4"). Depends on t2542_1-3.
Until this child, `begin --workspace` is opt-in and only `sync-target` changed behaviour for users.
This child switches Step 9 (Post-Implementation, worktree merge) to the workspace flow, so an
unrelated dirty root no longer blocks a merge.

## Key Files to Modify

- `.claude/skills/task-workflow/SKILL.md` — Step 9 and Re-entry Routing: `begin --workspace`;
  gates and build run from the workspace; repairs committed there; `verify-begin`/`verify-end`
  around every verification round; then `publish` → `cleanup` → `finish`. In-flight exits say
  `main` was NOT changed. A parked merge lists the exact root files to commit and how to resume.
  `RECOVERY_NEEDS_USER` shows the evidence and asks the user which resolution to run (offering
  only the allowed ones: accept / forward / back / keep-reversal), never choosing itself;
  `keep-reversal` is never the recommended option.
- `.claude/skills/task-workflow/merge-broker.md` — carried state gains `parked`, release-decision
  table, repair section, recovery ladder.
- `.claude/skills/task-workflow/merge-target-sync.md`, `crash-recovery.md`, `build-verification.md`.
- `website/content/docs/development/merge-mutex.md` (run `python3 website/check_links.py --build`).
- Goldens; the rendered-verdict, re-entry and render tests.
- **No Codex/OpenCode port tasks** — they render the same Claude source. Re-render the tracked
  headless prerenders (`.claude/skills/task-workflow-remote-/`, `.opencode/skills/task-workflow-remote-/`,
  `.agents/skills/task-workflow-remote-codex-/` and any other tree `aitask_skill_verify.sh` reports)
  instead of editing them. Helper allowlists only if a new top-level script is added (none planned).

## Post-phase mitigation (before this child's commit)

`[activation_dogfood]`: in a scratch clone with a dirty root, run the complete rendered Step 9 flow
four times — a clean merge; a merge parked on overlap and resumed; a target that advances during
verification; a publisher killed mid-publish. Record each verdict sequence and the root's
before/after state in this child's plan. **Do not land the activation unless all four end in the
documented state.**

## Reference Files for Patterns

- Current Step 9 worktree block in `.claude/skills/task-workflow/SKILL.md` (~540-620 at planning time).
- `aidocs/framework/skill_authoring_conventions.md` — "Regenerate goldens after any `.md.j2` or
  closure edit".

## Verification

`tests/test_merge_broker_rendered_verdicts.sh`, `tests/test_skill_render_task_workflow.sh`,
re-entry tests, `./.aitask-scripts/aitask_skill_verify.sh`, `tests/test_merge_lock_broker.sh`,
`tests/test_merge_lock_concurrency.sh`, website `check_links.py --build`, plus the four dogfood runs.
