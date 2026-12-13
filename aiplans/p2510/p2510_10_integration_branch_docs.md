---
Task: t2510_10_integration_branch_docs.md
Parent Task: aitasks/t2510_parent_integration_branch_for_child_tasks.md
Sibling Tasks: aitasks/t2510/t2510_*_*.md
Archived Sibling Plans: aiplans/archived/p2510/p2510_*_*.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2510_10 — integration branch docs

## Context

The mode is active. Document it for users and bring the reference
pages in line, following the project's doc-update guide.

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

- `website/content/docs/workflows/parallel-development.md` (or a new workflow page linked from it), `website/content/docs/skills/aitask-pick/execution-profiles.md`, the task-format page (frontmatter fields), `website/content/docs/tuis/board/reference.md`.
- `.claude/skills/task-workflow/profiles.md` — `create_worktree` / `base_branch` / `output_branch` rows (30-32, 247-266): what a parent's declaration overrides.

## Reference

- `aitasks/metadata/doc_update_guide.md` (reader levels, page types, prose rules), `aidocs/framework/documentation_conventions.md` (current-state only).
- CLAUDE.md "Website": prefer `{{< relref >}}`; run `check_links.py --build` after any page edit.

## Steps

1. Workflow page: when to use an integration branch, how to declare it at split time, what a child does differently (shared worktree by default, separate worktree by choice, the sibling warning), how follow-ups are routed, how the final merge is triggered by picking the parent and what blocks it, legacy-mode and cross-repo limits.
2. Reference pages: the five frontmatter fields (two are workflow-written), the profile-key precedence, the board/`ait ls` markers.
3. `profiles.md` and any skill text that still says a child chooses its own branch.
4. Other agents: run `./.aitask-scripts/aitask_skill_verify.sh` (renders for Codex / OpenCode and stub parity). Create port tasks only for hand-authored surfaces that differ (`.agents/skills/codex_tool_mapping.md`, entry stubs), per CLAUDE.md.
5. Offer `check_link_relevance.py` since links are added.

## Verification

- In `website/`: `hugo build --gc --minify`, `python3 check_links.py --build`.
- `/aitask-docs-review` on the new or changed pages; `./.aitask-scripts/aitask_skill_verify.sh`.

## Step 9 (Post-Implementation)

Review, commit by path with `<issue_type>: <description> (t2510_10)`, verify,
archive with `./.aitask-scripts/aitask_archive.sh 2510_10`, push. Write Final
Implementation Notes including "Notes for sibling tasks".
