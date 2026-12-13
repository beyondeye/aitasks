---
Task: t2510_2_integration_resolver_and_worktree.md
Parent Task: aitasks/t2510_parent_integration_branch_for_child_tasks.md
Sibling Tasks: aitasks/t2510/t2510_*_*.md
Archived Sibling Plans: aiplans/archived/p2510/p2510_*_*.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2510_2 — integration resolver and worktree

## Context

Everything else in the feature asks one helper whether a task is in
integration mode. This child adds that helper, the idempotent cut of the
integration branch and worktree, the branch-explicit worktree classifier it
needs, and one lock namespace for the whole repository — without which a session
working inside a linked worktree takes different locks than the root.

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

- **New** `.aitask-scripts/aitask_integration.sh` — verbs `resolve`, `ensure`, `active-children`, `final-status` (the `followup-route`, `final-land`, `reconcile` verbs come in t2510_6 / t2510_5). Whitelist it per `aidocs/framework/aitasks_extension_points.md` ("adding a new helper script").
- `.aitask-scripts/aitask_task_worktree.sh` — `resolve` and `remove` accept `--branch <ref>`; today line 104 hard-codes `BRANCH="aitask/$TASK_NAME"` and `classify_record` (about line 171) matches that ref. Keep the six states (`NONE` / `USABLE` / `STALE` / `LOCKED` / `MAIN` / `UNSAFE`), the three-line `remove` output and exit codes 0/1/2/3.
- `.aitask-scripts/lib/stale_lock.sh` — `_AIT_STALE_LOCK_ROOT` (line 87) resolves to the primary checkout when the script lives in a linked worktree (`git rev-parse --git-common-dir`); byte-identical in the primary checkout; `AITASKS_LOCK_DIR` still wins.

## Reference

- `aidocs/framework/shell_conventions.md`, `aidocs/framework/aitasks_extension_points.md`.
- `.aitask-scripts/aitask_init_data.sh --link-worktree <dir>` (lines 99-158) — gives a worktree its `aitasks/` / `aiplans/` layout; `ensure` must call it.
- `tests/test_task_worktree_helper.sh` — fixture style for worktree states.
- `lib/merge_lock.sh:133` (`merge_lock_dir` -> `ait_lock_dir merge`) and `aitask_create.sh` `acquire_child_lock` (about line 2510) — the two locks that must share a namespace.

## Steps

1. **Lock namespace first, characterization before change.** Write a test pinning today's `ait_lock_dir <name>` value in a primary checkout, then change `_AIT_STALE_LOCK_ROOT`, then add: the same lock name resolves to one directory from the root and from two linked worktrees each running its **own** copy of the scripts; `AITASKS_LOCK_DIR` still wins. Handle "not a git repository" by keeping today's value.
2. `aitask_task_worktree.sh --branch <ref>` for `resolve` and `remove`; without the flag both behave exactly as today (existing test file must pass unchanged).
3. `aitask_integration.sh resolve <task_id>`: read the parent's frontmatter (the task's own when it is a parent), apply the preview gate and the legacy-mode rule, classify the worktree with the helper from step 2, print `NONE` or the `INTEGRATION:` line. `cut=yes` iff `refs/heads/<branch>` exists. A declaration with a malformed branch name is an error on stderr and a non-zero exit, never `NONE`.
4. `ensure <parent_id>`: `CREATED <path>` / `EXISTS <path>`. Cut `git worktree add -b "$branch" "aiwork/<parent_task_name>" "$base"` from `integration_base`, then `aitask_init_data.sh --link-worktree`. Any classifier state other than `NONE` / `USABLE` is reported and nothing is repaired. Bind branch names to shell variables; never paste them into a command.
5. `active-children <parent_id> --exclude <child_id>`: `NONE`, or `ACTIVE:<child>|<shared|own>|<plan path>` per `Implementing` sibling (mode read from the sibling plan header's `Worktree:`), plus `DIRTY:<n>` (staged, unstaged and untracked paths in the integration worktree). Evidence only — no verdict.
6. `final-status <parent_id>`: evidence lines for pending children, integration tip, target tip, whether the target is contained in the integration tip.
7. Structured output documented in the script header; verbs listed by a `--help`.

## Verification

- New `tests/test_integration_resolver.sh`: inheritance from the parent for a child id; `NONE` without the preview variable and for undeclared tasks; a **legacy-mode fixture** where a hand-edited declaration resolves `NONE`; `ensure` cuts from `integration_base` in a fixture where base differs from target, is idempotent across re-runs, and refuses STALE / LOCKED; a non-default `integration_branch` resolves and is removed by `remove --branch`.
- `bash tests/test_task_worktree_helper.sh`, `bash tests/test_merge_lock_broker.sh`, `bash tests/test_merge_lock_concurrency.sh` pass unchanged.
- `shellcheck` on the three scripts. Trace any fixture helper before reusing it for the linked-worktree layout.

## Step 9 (Post-Implementation)

Review, commit by path with `<issue_type>: <description> (t2510_2)`, verify,
archive with `./.aitask-scripts/aitask_archive.sh 2510_2`, push. Write Final
Implementation Notes including "Notes for sibling tasks".
