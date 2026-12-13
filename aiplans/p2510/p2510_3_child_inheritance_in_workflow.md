---
Task: t2510_3_child_inheritance_in_workflow.md
Parent Task: aitasks/t2510_parent_integration_branch_for_child_tasks.md
Sibling Tasks: aitasks/t2510/t2510_*_*.md
Archived Sibling Plans: aiplans/archived/p2510/p2510_*_*.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2510_3 — child inheritance in workflow

## Context

This child makes the task workflow use the resolver: a child of an
integration parent takes the parent's branch as base and output whatever the
profile says, works in the parent's integration worktree by default (or in its
own worktree cut from that branch), and keeps that on resume under any profile.
It also covers the two paths the Step 7 changes cannot reach: the first child,
whose integration branch does not exist yet, and manual-verification children,
which skip Step 7 entirely.

Design source of truth: `aiplans/p2510_parent_integration_branch_for_child_tasks.md`. Line numbers below were read on
2026-12-13 and will have drifted — locate by name.

## Shared design (read first)

The approved design for the whole feature is in the parent plan,
`aiplans/p2510_parent_integration_branch_for_child_tasks.md` (sections **Decisions**, **Design / Shape**, **Rollout**,
**Review concerns addressed**). It is the source of truth; this task implements
one slice of it. The rules every slice must respect:

- **Fields** (parent tasks only): `integration_branch`, `integration_base`,
  `integration_target` (branch names), and the workflow-written records
  `integration_intent` and `integration_landed` (`<full sha> @ YYYY-MM-DD HH:MM`).
  Children never carry them; they look the parent up.
- **One resolver**: `./.aitask-scripts/aitask_integration.sh resolve <task_id>`
  prints `NONE` or
  `INTEGRATION:<branch>|<base>|<target>|parent=<id>|worktree=<path>|cut=<yes|no>`.
  Scripts and skills never re-derive the mode.
- **Rollout gate**: until t2510_9 lands, `resolve` answers `NONE` unless
  `AIT_INTEGRATION_PREVIEW=1`, and the setters refuse. Every child lands on
  `main` on its own, so nothing here may change behaviour for a real project
  while the gate is closed. Add a test that, without the variable, a declared
  parent behaves exactly like an undeclared one.
- **Legacy mode** (task data on the code branch): integration branches are
  refused and `resolve` answers `NONE`.
- **Tasks without the declaration behave exactly as today.**

## Files

- `.claude/skills/task-workflow/SKILL.md` (the Jinja source; there is no `.j2`) — Step 3 Check 3, Step 5 (about lines 430-487), Re-entry Routing (351-428), Step 7 deferred fork (541-630), Step 8 commit, Step 9 entry for shared-mode children.
- `.claude/skills/task-workflow/planning.md` — the Checkpoint: sibling-concurrency warning before the approval prompt; `remote-drift-check.md`, `merge-target-sync.md` — the cut-state rule.
- `.claude/skills/task-workflow/manual-verification.md`, `auto-verification.md` — working directory for integration children.
- `.claude/skills/task-workflow/plan-externalization.md`, `.aitask-scripts/aitask_plan_externalize.sh` — `--integration-parent <id>`; header shape; `build_header` (708-773), `splice_header_branches` (about 800).
- `tests/golden/procs/task-workflow/*`, `tests/golden/skills/*` — regenerate in the same commit.

## Reference

- `aidocs/framework/skill_authoring_conventions.md` ("Regenerate goldens after any `.md.j2` or closure edit", lines 544-585), `aidocs/framework/stub-skill-pattern.md`, `aidocs/framework/agent_runtime_guards_audit.md`.
- `.claude/skills/task-workflow/parallel-admission-checker.md` — the overlap classification to reuse for the sibling warning, scoped to the active siblings.
- `tests/test_task_workflow_reentry_drift.sh`, `tests/test_skill_render_task_workflow.sh`, `tests/test_plan_externalize.sh`.

## Steps

1. **Step 5**: call the resolver before any profile key is read. On `INTEGRATION:` display "Parent t<N> declares integration branch <branch>; using it as base and output" and, when the profile or an answer would have chosen otherwise, say that the parent's declaration wins. The only remaining choice is the existing `create_worktree` one: no -> shared mode (work in the parent's integration worktree), yes -> own worktree cut from the integration branch.
2. **Externalize helper**: `--integration-parent <id>` writes `Base branch:` = `Output branch:` = the integration branch and `Integration parent: t<N>`; shared mode `Worktree: aiwork/<parent_task_name>` + `Branch: <integration branch>`; own-worktree mode `Worktree: aiwork/<child>` + `Branch: aitask/<child>`. It overrides profile branches and is carried in `<branch-flags>` on every call (Step 6, Step 8, retries).
3. **Cut-state rule** in `remote-drift-check.md` / `merge-target-sync.md`: with `cut=no` run the base pass against `integration_base` and the `--unsynced` pass against `integration_target` when it differs; never pass the not-yet-existing integration branch. With `cut=yes` check the integration branch itself. Both callers take the refs from the resolver.
4. **Sibling-concurrency warning (advisory, never a guard)** — a new procedure file referenced from the Checkpoint (after the plan is saved, before the approval prompt) and from Re-entry Routing's `IMPLEMENT` route and the re-pick of a deferred approved plan. It runs `active-children`, names the active children, flags likely overlap between their plans and this one, and says they share Git's staging area when they would share the worktree. Options: continue / wait (Approved-Plan Stop Sequence, plan kept) / use a separate child worktree. Silent when no sibling is in flight. When adding the new procedure file, grep a sibling procedure for inventories that list procedure files.
5. **Worktree-switch rule**: on a fresh pick the switch re-externalizes the header before the approval prompt. On resume the switch is offered only when no edits have started (no uncommitted path in the parent worktree and no `(t<child>)` commit on the integration branch); choosing it rewrites the header and returns to the Checkpoint for a renewed approval. With edits started there is no switch option and the warning says why. No transfer of unfinished edits.
6. **Re-entry Routing**: resolve from the plan header as today, then compare with the resolver; a disagreement (declaration removed or changed) stops and asks. `BASE_MISMATCH` compares against the resolver.
7. **Step 7**: `ensure` (first child cuts; later ones find it), then shared mode works in the integration worktree, own-worktree mode forks `aitask/<child>` from the integration branch. **Step 8**: path-scoped commit in the directory the header names. **Step 9**: shared mode has nothing to merge — verification runs in the integration worktree; the own-worktree merge is t2510_4's.
8. **Manual-verification children**: Check 3 / `manual-verification.md` / `auto-verification.md` call the resolver; automated checks run in the existing integration worktree, every human check displays that directory, `cut=no` stops with a message. Nothing is cut or merged on this path.
9. Regenerate goldens; `./.aitask-scripts/aitask_skill_verify.sh`.

## Verification

- New render/text tests in `tests/test_task_workflow_integration.sh` (with a mutation control for each pinned string) and helper tests: first pick and resume with **different** parent base and target; a paused shared-mode child with uncommitted edits is warned but offered no switch; one with no edits is offered it and gets a renewed approval; header/parent disagreement stops; a manual-verification child's automated check runs in the integration worktree.
- `bash tests/test_plan_externalize.sh`, `bash tests/test_task_workflow_reentry_drift.sh`, `bash tests/test_skill_render_task_workflow.sh`, `./.aitask-scripts/aitask_skill_verify.sh`.
- With the preview variable unset, the rendered workflow for an undeclared task is unchanged apart from the resolver call returning `NONE`.

## Step 9 (Post-Implementation)

Review, commit by path with `<issue_type>: <description> (t2510_3)`, verify,
archive with `./.aitask-scripts/aitask_archive.sh 2510_3`, push. Write Final
Implementation Notes including "Notes for sibling tasks".
