---
Task: t2542_2_merge_workspace_in_worktree.md
Parent Task: aitasks/t2542_merge_workspace_publish_without_clean_root.md
Sibling Tasks: aitasks/t2542/t2542_1_*.md, aitasks/t2542/t2542_3_*.md, aitasks/t2542/t2542_4_*.md
Archived Sibling Plans: aiplans/archived/p2542/p2542_*_*.md
Base branch: main
Output branch: main
---

# t2542_2 — merge workspace and `--in-worktree`

Design: parent plan `aiplans/p2542_merge_workspace_publish_without_clean_root.md`,
sections **State**, **Broker flow**, **The approval cutoff**, **t2542_2**. Requires
t2542_1 to have passed its decision gate and landed `lib/merge_publish.py`.

## Step 0 — `[workspace_verification_spike]` (before any code change)

1. In a linked worktree with `AITASKS_LOCK_DIR` set to the root's lock base, run
   both of these, then run them again in a clean root at the same commit:
   - `./ait gates run` on a scratch task;
   - `bash tests/run_all_python_tests.sh`.
2. Compare the two runs.
3. Sign a human gate in the worktree. Move the target to that same commit, then
   from a dirty root run `aitask_gate.sh archive-ready`. The signature must still
   count.
4. If it does not count, stop and re-plan where signing happens.

Record the results in this plan.

## Step 1 — workspace lifecycle (`aitask_merge_task.sh`)

**Where commands run:**
- `--in-worktree <path>` routes every git call of a verb through `git -C <path>`.
- `--workspace` means `--in-worktree aiwork/.merge-workspace`.
- The broker itself always runs from the root's copy of the script, because
  `ait_lock_dir` is keyed by the script's own repo root.

**Creating and resetting the workspace** (under the mutex):
- Create it with `git worktree add --detach`.
- Link task data with `aitask_init_data.sh --link-worktree`.
- Validate it: refuse any path that is not our registered worktree.
- Reset it with `checkout --detach <X>`, then `git clean -fd`. Never use `-x`, so
  ignored dependencies survive.

**Commands that must never touch the root:**
- The merge directory comes from the recorded reservation, in
  `<git-common-dir>/aitask-merge/current.json`. As a result `abort`,
  `abort --reset-hard`, `force-release` and `handoff-repair` never reset the root
  for a workspace merge.

**Verification environment:**
- Export `AITASKS_LOCK_DIR` set to the root's lock base.
- Set cwd to the workspace.

**Refs:** `refs/aitask-merge/<task>/{merged,verified}`.

`begin` without `--workspace` behaves as today, including its `DIRTY_TREE`
answer.

## Step 2 — candidate binding

`verify-begin <task>`:
1. Refuse any change, untracked files included.
2. Check lineage: both `X` and `S` must be ancestors of `M`, else
   `CANDIDATE_LINEAGE:<missing X|missing source>`.
3. Record the round id, `M`, `X`, the target branch, `S`, and the HEAD reflog
   position.

`verify-end <task> --round <id> --outcome pass|skip|accepted-fail`:
- If HEAD, the reflog position and cleanliness are all unchanged, write the
  evidence.
- Otherwise answer `CANDIDATE_CHANGED:<old>:<new>` or `WORKSPACE_DIRTY:<paths>`.
  The round is void.

## Step 3 — `publish <task>`

1. Accept only evidence that matches this round, `M`, `X`, the branch and `S`.
2. Fill in the approval-cutoff hook of `lib/merge_publish.py`. It runs last in the
   locked checks, after all waiting:
   - `aitask/<task_name>` still resolves to `S`, else `SOURCE_CHANGED`;
   - in Codex sessions, `aitask_gate.sh merge-guard` approves the same revision,
     else `APPROVAL_REFUSED:<reason>`;
   - `M` still contains `X` and `S`.
3. Then publish through t2542_1's protocol.

## Step 4 — `cleanup` → `aitask_task_worktree.sh remove --merged-into <ref>`

`cleanup` passes the target that was recorded with the publish. The helper then
runs these steps in order:

1. Read the exact tip `T`.
2. Check that `T` is an ancestor of `<ref>`, else
   `BRANCH_KEPT unmerged_into:<ref>`. This runs **before** any deletion path, and
   ignores HEAD and the upstream.
3. Check git's own in-use protection:
   - a HEAD in any worktree;
   - `rebase-merge/head-name` and `rebase-apply/head-name`;
   - `rebase-merge/update-refs`;
   - `BISECT_START`.

   Any hit → `BRANCH_KEPT checked_out:<wt>`. Today's worktree-record safeguard
   also applies.
4. Delete with `git update-ref -d refs/heads/<branch> <T>`. If that fails →
   `BRANCH_KEPT moved`.

Without `--merged-into` nothing changes, and `branch -D` is never used. Document
the residual window between steps 3 and 4.

## Step 5 — docs

- One `merge-broker.md` row per new verdict.
- Regenerate goldens, then run `aitask_skill_verify.sh`.

## Verification

**Workspace:**
- the full workspace lifecycle;
- the dirty root stays untouched at every stage;
- the mutex is shared between root and workspace callers;
- `--in-worktree` on an attached branch (t2510_4's case).

**Cleanup:**
- root switched to an unrelated branch → `CLEANED`;
- an extra commit the target lacks → `BRANCH_KEPT unmerged_into`, including when
  the root's branch contains that commit, and with an upstream set;
- a seam that moves the tip → `BRANCH_KEPT moved`;
- a worktree mid-bisect (detached) and one mid-rebase → `BRANCH_KEPT
  checked_out`; afterwards `git bisect reset` still returns to the branch;
- a differential check of step 3 against `git branch -D` in a throwaway clone.

**Binding:**
- a clean commit added between `verify-begin` and `verify-end`;
- a commit added and then undone in that window;
- a commit added after `verify-end`;
- a workspace reset to `X` plus an unrelated commit → `CANDIDATE_LINEAGE`;
- a candidate that lost `S` → refused at the cutoff.

**Approval:** revoked between `begin` and `publish`, and revoked during the
`index.lock` wait.

**Controls:** the binding tests must fail when `verify-end` skips its HEAD
comparison.

**Suites:** as in t2542_1.

## Risk

### Goal-achievement risk: medium
- Gates, builds and human-gate signatures may behave differently in a linked worktree · severity: low (residual — measured first) · → mitigation: inline pre-phase workspace_verification_spike

### Planned mitigations
- timing: pre-phase | name: workspace_verification_spike | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: gates, builds and signatures may differ in a linked worktree | desc: run real gates and the Python suite from a linked worktree and check signature validity from the root
