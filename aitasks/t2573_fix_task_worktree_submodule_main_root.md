---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [task-workflow, worktree, git]
gates: [risk_evaluated]
anchor: 600
followup_kind: upstream_defect
created_at: 2026-12-17 21:48
updated_at: 2026-12-17 21:48
---

## Origin

Spawned from t2510_2 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_task_worktree.sh:140 — without --branch, MAIN_ROOT is dirname(git-common-dir), which is <super>/.git/modules inside a submodule, so plain resolve/remove there runs against the superproject (the --branch path uses the checked --same-repo root)`
- `tests/test_task_workflow_reentry_drift.sh — 4/96 guards fail on a clean HEAD checkout (pa-reentry-preflight-is-on-the-implement-arm, pa-postimpl-explains-the-omission; a sed expression error), independent of this task`

## Diagnostic context

t2510_2 added `--branch <name>` to `aitask_task_worktree.sh`. Review round 1
reproduced that `remove --branch feat/s`, run inside a submodule, deleted the
superproject's same-named worktree and branch: `dirname(git-common-dir)` is
`<super>/.git/modules`, and `cmd_remove` cds into `MAIN_ROOT`, so every later
git call ran against the superproject. t2510_2 fixed this for `--branch` only:
with `--branch` the main root comes from `ait_main_worktree_root "." --same-repo`
(lib/data_symlinks.sh), and an unprovable root is exit 3. Without `--branch`,
`MAIN_ROOT` is still `dirname(GIT_COMMON_DIR)` (around line 140), so a plain
`resolve` / `remove <task_name>` inside a submodule has the same superproject
problem. The record-0 = MAIN rule, the identity check and the protected-path
policy added in t2510_2 stop the worst outcomes (the submodule's own primary is
MAIN), but the conventional-path fallback and the `cd "$MAIN_ROOT"` still
point at the superproject.

The reentry-drift guard failures were observed while running regression
suites for t2510_2: 2/96 in the working tree and 4/96 on a clean HEAD
worktree. They are in guards that read `task-workflow/SKILL.md` and
`parallel-admission.md`, files t2510_2 did not touch.

## Suggested fix

Use the checked `ait_main_worktree_root "." --same-repo` root for every
invocation, not only `--branch` (fail with exit 3 when it cannot be proven),
and keep the six-state contract unchanged. Add a submodule fixture without
`--branch` to `tests/test_task_worktree_helper.sh`. Triage the reentry-drift
guards separately: confirm whether they are stale against the current
`SKILL.md` or are catching a real regression.
