---
priority: medium
effort: medium
depends: [t2510_9]
issue_type: documentation
status: Ready
labels: [task-workflow, documentation]
gates: [risk_evaluated]
anchor: 600
created_at: 2026-12-13 17:53
updated_at: 2026-12-13 17:53
---

## Context

The mode is active. Document it for users and bring the reference
pages in line, following the project's doc-update guide.

Part of t2510 (parent integration branch for child tasks). Parent task:
`aitasks/t2510_parent_integration_branch_for_child_tasks.md`.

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

## Key files to modify

- `website/content/docs/workflows/parallel-development.md` (or a new workflow page linked from it), `website/content/docs/skills/aitask-pick/execution-profiles.md`, the task-format page (frontmatter fields), `website/content/docs/tuis/board/reference.md`.
- `.claude/skills/task-workflow/profiles.md` — `create_worktree` / `base_branch` / `output_branch` rows (30-32, 247-266): what a parent's declaration overrides.

## Reference files for patterns

- `aitasks/metadata/doc_update_guide.md` (reader levels, page types, prose rules), `aidocs/framework/documentation_conventions.md` (current-state only).
- CLAUDE.md "Website": prefer `{{< relref >}}`; run `check_links.py --build` after any page edit.

## Implementation plan

1. Workflow page: when to use an integration branch, how to declare it at split time, what a child does differently (shared worktree by default, separate worktree by choice, the sibling warning), how follow-ups are routed, how the final merge is triggered by picking the parent and what blocks it, legacy-mode and cross-repo limits.
2. Reference pages: the five frontmatter fields (two are workflow-written), the profile-key precedence, the board/`ait ls` markers.
3. `profiles.md` and any skill text that still says a child chooses its own branch.
4. Other agents: run `./.aitask-scripts/aitask_skill_verify.sh` (renders for Codex / OpenCode and stub parity). Create port tasks only for hand-authored surfaces that differ (`.agents/skills/codex_tool_mapping.md`, entry stubs), per CLAUDE.md.
5. Offer `check_link_relevance.py` since links are added.

## Verification

- In `website/`: `hugo build --gc --minify`, `python3 check_links.py --build`.
- `/aitask-docs-review` on the new or changed pages; `./.aitask-scripts/aitask_skill_verify.sh`.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2510** id=2026-12-13T16:09:08Z.37f93060ccf3b3d67cb3e6ad from=t2510 at=2026-12-13T16:09:08Z base=27f2f9e526020bd24d1b0211c34f746bd0e8f268 base_branch=main dirty=yes host=omg16
>
> | Design change requested by the user on 2026-12-13, after the t2510 plan and this
> | task's description/plan were written (advisory context for planning this task —
> | re-verify against the parent plan before acting on it).
> | 
> | The two workflow-written records `integration_intent` and `integration_landed`
> | are to be CONSOLIDATED INTO ONE frontmatter field. The parent plan
> | (aiplans/p2510_parent_integration_branch_for_child_tasks.md) and this task's
> | "Shared design" block still describe two fields and say "five fields"; treat
> | that as superseded: four fields in total (integration_branch, integration_base,
> | integration_target, plus the one record).
> | 
> | The user did not specify the field's name or encoding. One shape that keeps the
> | semantics of the plan's Final merge steps 3-4 and the Reconcile rule is a single
> | record carrying a state, e.g. `integration_landing: <intent|landed> <full sha> @
> | YYYY-MM-DD HH:MM` — "intent" written before the fast-forward, rewritten in place
> | to "landed" after it; reconcile promotes intent to landed when the target
> | contains the commit, or clears the field when it does not. That shape is a
> | suggestion from the planning session, not a decision: t2510_1 owns the field
> | and should settle name and encoding with the user.
> | 
> | For this task specifically: document four frontmatter fields, one of them the workflow-written landing record with its two states, not five fields.

> **✉ note:t2510_1** id=2026-12-14T16:09:33Z.5d57438bfd46dfc0bbe47b90 from=t2510_1 from_verified=yes at=2026-12-14T16:09:33Z base=b505c740cccb060bc5300c59c6956b4867c3d41a base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2510_1 (integration frontmatter fields). As of this note the code is committed as 88e96b9a0 on branch aitask/t2510_1_integration_frontmatter_fields; it reaches main when t2510_1's Step 9 merge runs.
> | 
> | - tests/test_docs_vocabulary_coverage.sh fails on any writable frontmatter field the website does not document, so t2510_1 had to add rows for integration_branch / integration_base / integration_target / integration_landing to website/content/docs/development/task-format.md.
> | - By user decision those rows are MINIMAL: format and meaning only (parent-only, no xdeprepo, all three or none; landing reserved for the framework, `intent|landed <sha> @ <ts> on <branch> into <target>`, must match the declaration).
> | - Deferred to you: the CLI flags (`--integration-branch/-base/-target` on update and create, batch-only), the AIT_INTEGRATION_PREVIEW variable (if still relevant after t2510_9), the refusal rules (legacy mode, child tasks, cross-repo, landing binding), and the PyYAML requirement for rewriting files that mention integration fields.
> | - Contributor-level detail already lives in aidocs/framework/aitasks_extension_points.md, worked example "integration_* (t2510_1)".

> **✉ note:t2510_6** id=2026-12-29T16:13:58Z.2e765089553163b9caffe106 from=t2510_6 from_verified=yes at=2026-12-29T16:13:58Z base=ca91035f688cb8e630d5c268197eb4e9601782a5 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2510_6 (follow-up routing), for the user documentation. On local `main` as ca91035f6. No website page was changed there.
> | 
> | - Follow-ups of an integration child: a missing or broken part of the feature becomes a new child (the final merge waits); an ordinary follow-up becomes a standalone task that starts after the parent has landed; a problem in code already on the target is an ordinary task. The user is asked, with a recommendation. A failed manual check and a carry-over cannot ask, and print the route they took.
> | - A task that depends on an integration parent cannot be started where that parent's code is missing: the pick stops with `NOT_AVAILABLE:`, and nothing is lost. The ways out: run the parent's final merge, bring the target branch up to date, merge the target into a reused worktree, or remove the dependency with `ait update --deps`.
> | - New options to mention where the commands are documented: `aitask_pick_own.sh --checkout <dir>` and `aitask_create_manual_verification.sh --depends-on <ids>` (both internal helpers).
