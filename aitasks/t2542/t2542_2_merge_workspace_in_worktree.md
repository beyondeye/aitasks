---
priority: high
effort: high
depends: [t2542_1]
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
sections "State", "Broker flow", "t2542_2"). Depends on t2542_1, which provides the publish
protocol (`lib/merge_publish.py`) and recovery. **If t2542_1 stopped at its decision gate,
this child does not run.**

This child moves the merge itself out of the root: a broker-owned, detached, reused worktree
`aiwork/.merge-workspace` (already gitignored) where the merge, conflict resolution, verification
and repair commits happen, and a general `--in-worktree <path>` option so the broker's git calls
run in a given worktree. `--workspace` is that option pointed at the broker's own workspace.
t2510_4 (child merge in the integration worktree, not yet implemented) will pass its integration
worktree with the branch checked out, where no publish is needed — this child builds that
plumbing for it.

Key facts from planning:
- `ait_lock_dir` is keyed by the script's own repo root (`lib/stale_lock.sh:87,153`): the broker
  always runs from the ROOT's copy, and verification in the workspace exports `AITASKS_LOCK_DIR`
  = the root's lock base so ledger/data locks stay shared.
- Data links for the workspace: `./.aitask-scripts/aitask_init_data.sh --link-worktree <dir>`.
- Approval: `aitask_gate.sh merge-guard` (~1009-1037) → `aitask_questions/approval.py merge()`
  checks destination, `store._commit_of(source) == target["source"]`, `standing == FRESH`.

## DECISION / PRE-PHASE — run first

`[workspace_verification_spike]`: from a linked worktree with `AITASKS_LOCK_DIR` set to the root's
lock base, run `./ait gates run` on a scratch task and `tests/run_all_python_tests.sh`, compare
with a clean root at the same commit; confirm a human-gate signature made in the worktree still
counts for `aitask_gate.sh archive-ready` from a dirty root after the target moved to the same
commit. **If not, stop and re-plan where signing happens.**

## Key Files to Modify

- `.aitask-scripts/aitask_merge_task.sh`: `begin --workspace` / `--in-worktree <path>` (create,
  validate, reset the workspace under the mutex; refuse a path that is not our registered
  worktree; `checkout --detach` then `git clean -fd`, never `-x`); resolve the merge directory
  from the recorded reservation so `abort` / `force-release` never reset the root for a
  workspace merge; `abort --reset-hard` acts in the workspace only; `cleanup`, `handoff-repair`,
  `force-release`; NEW `verify-begin` (clean workspace incl. untracked; lineage: X and S are
  ancestors of M, else `CANDIDATE_LINEAGE:<missing X|missing source>`; records round id, M, X,
  branch, S, HEAD reflog position), NEW `verify-end --round <id> --outcome pass|skip|accepted-fail`
  (HEAD + reflog unchanged and clean, else `CANDIDATE_CHANGED:<old>:<new>` / `WORKSPACE_DIRTY:<paths>`),
  NEW `publish` (only evidence matching round/M/X/branch/S; approval cutoff: `aitask/<task_name>`
  still at S → else `SOURCE_CHANGED`; Codex `merge-guard` → else `APPROVAL_REFUSED:<reason>`;
  M still contains X and S). Refs `refs/aitask-merge/<task>/{merged,verified}`; records in
  `<git-common-dir>/aitask-merge/current.json`.
- `.aitask-scripts/aitask_task_worktree.sh`: `remove --merged-into <ref>`:
  1. read the task branch's exact tip T;
  2. require T ancestor of `<ref>` BEFORE any deletion path, else `BRANCH_KEPT unmerged_into:<ref>`
     (HEAD / upstream are not consulted — `git branch -d` judges against them and can approve a tip
     the target lacks);
  3. git's own in-use protection incl. detached operations: no worktree has the branch as HEAD,
     is rebasing it (`rebase-merge/head-name`, `rebase-apply/head-name`, `rebase-merge/update-refs`)
     or bisecting from it (`BISECT_START`), else `BRANCH_KEPT checked_out:<worktree>`; plus today's
     worktree-record safeguard;
  4. `git update-ref -d refs/heads/<branch> <T>` (CAS); moved → `BRANCH_KEPT moved`.
  Without the flag nothing changes; never `branch -D`. Document the residual window (an operation
  started between steps 3 and 4).
- `.claude/skills/task-workflow/merge-broker.md`: one documented row per new verdict; goldens.

## Reference Files for Patterns

- Existing `begin`/`abort`/`cleanup` in `aitask_merge_task.sh`; `DIRTY_TREE` via
  `_tree_dirty_tracked` (~line 257) stays for the in-root `begin`.
- `tests/test_merge_lock_broker.sh` helpers (`new_repo`, `broker`, `spawn_anchor`, `enable_seams`).

## Verification

Workspace lifecycle; dirty root untouched at every stage; shared mutex between root and workspace
callers; `--in-worktree` on an attached branch (t2510_4's case); cleanup after the root switched
to an unrelated branch → `CLEANED`; extra commit the target lacks → `BRANCH_KEPT unmerged_into`,
incl. when the root's current branch contains it and with an upstream configured; tip moved by a
seam → `BRANCH_KEPT moved`; linked worktree mid-bisect from the merged branch (detached, not
listed by `git worktree list`) and mid-rebase → `BRANCH_KEPT checked_out`, `git bisect reset`
still returns; differential test of step 3 vs git's own `branch -D` refusal; clean commit added
between verify-begin/verify-end, added and undone, added after verify-end; workspace reset to X
plus unrelated commit → `CANDIDATE_LINEAGE`; candidate that lost S → refused at the cutoff;
approval revoked between begin and publish and during the `index.lock` wait. Suites as in t2542_1.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2510_4** id=2026-12-24T17:09:42Z.644f0ff639f20848105f3087 from=t2510_4 from_verified=yes at=2026-12-24T17:09:42Z base=b785f720f09ca4da8927259a6307a7eb6e7f72c0 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2510_4 (landed as b785f720f on main). It changed `.aitask-scripts/aitask_merge_task.sh`, `lib/merge_lock.sh`, `lib/stale_lock.sh` and `aitask_task_worktree.sh`, so line numbers and some assumptions about them may be out of date. Please check against the code.
> | 
> | - `begin --in-worktree <path>` exists. It takes a registered worktree that is on the output branch, proves it again after the wait for the mutex, never switches its HEAD, and merges `refs/heads/<branch>`.
> | - Every reservation now records `merge_mode` (`root` / `linked`) and `merge_dir` (absolute path, always set). `abort`, `handoff-repair` and `force-release` enter and prove that recorded checkout, whatever directory they are called from. A record with neither field is accepted only from the main checkout on the recorded output branch.
> | - A repeated `begin` on a linked reservation must name the same directory, source and output branch; otherwise exit 2, and the reservation stays held.
> | - `aitask_task_worktree.sh remove --merged-into <branch>` exists: it deletes the task branch with `branch -d` from the worktree holding `<branch>`. The broker's `cleanup` passes it for linked merges. `cleanup --branch <ref>` must equal the recorded source.
> | - A relative `AITASKS_LOCK_DIR` / `TMPDIR` is now resolved against the main checkout in `ait_lock_dir`, so all worktrees share one mutex.
> | - A detached merge workspace is not supported by `--in-worktree`: the worktree must have the output branch checked out.

> **✉ note:t2648** id=2026-12-27T08:06:26Z.13038933c19cc3b6cb4d9b6d from=t2648 at=2026-12-27T08:06:26Z base=648c0b2556c80b89d84762289ecf1534cac23811 base_branch=main dirty=yes host=omg16
>
> | Advisory from t2648, the brainstorm on merge policy for parallel agents. It adds no dependency or change to the approved scope of t2542_2.
> | 
> | For the merge workspace, keep verification evidence tied to the exact candidate, source, target and verification round. The existing gates can decide which tests to run. This lets ait testmap in aitasks_go reduce the cost of a round without teaching the broker about test selection or allowing stale results to authorize publication.

> **✉ note:t2510_5** id=2026-12-28T15:48:57Z.9560c9d324a95acba54a140f from=t2510_5 from_verified=yes at=2026-12-28T15:48:57Z base=793185fee3b9fa8b3b266a982e4e0b51d8bd5810 base_branch=main dirty=yes host=omg16
>
> | The final merge of a parent with an integration branch has landed (t2510_5, commit 793185fee), behind AIT_INTEGRATION_PREVIEW=1. It uses your planned answer names, but not your workspace or publish. Moving it over later is a real change to its sync, verify and land steps, and is not part of any task yet.
> | 
> | | | t2510_5 as landed | t2542 as planned |
> | |---|---|---|
> | | Merge and verification | in the integration worktree, on the integration branch | in the broker's own detached workspace, starting at the target tip |
> | | Proof of verification | remembered in one run only (`VERIFY_KEY` of `final-status`) | a stored round (`verify-begin` / `verify-end`) |
> | | Source and target | compared by `final-land`, then again by the broker under the mutex | lineage rule: the verified commit contains the approved source and the target tip |
> | | Merge mutex | released after verification, taken again to land | held from the merge through `publish` |
> | | Child-creation lock `child_<N>` | taken before the mutex | would have to be taken while the mutex is held |
> | | Refusal at landing | the parent stays in flight | the merge is parked and resumed |
> | | Fixes after approval | asked about again | kept under the same approval |
> | 
> | New in `aitask_merge_task.sh`:
> | - `begin … --expect-source <sha> --expect-target <sha> --child-lock <token>` lands exactly one commit on one tip. All three or none, not with `--in-worktree`. It adds the answers `SOURCE_CHANGED`, `TARGET_ADVANCED`, `NOT_FAST_FORWARD`, `CHILD_LOCK_LOST` and `WOULD_OVERWRITE:<paths>`.
> | - `recover-cleanup` finishes a landed merge from another session. `cleanup` and `recover-cleanup` answer `CLEANUP_UNLANDED_COMMITS:<n>` when the branch has commits the target lacks.
> | 
> | In `aitask_integration.sh`: `landing-check`, `final-status`, `final-land`, `reconcile`, `release-sync`.
> | 
> | Changes to existing behaviour:
> | - Every `begin --in-worktree` now resolves the incoming commit once and uses that commit for the check and for the merge. It refuses `WOULD_OVERWRITE` when an untracked or ignored file is in the way, or `WOULD_OVERWRITE:(not checked - …)` when the checked-out branch got a commit during the check. A plain `begin` in the root is unchanged and still overwrites ignored files, as git does by default.
> | - `cleanup --branch` keeps the reservation and removes nothing in the `CLEANUP_UNLANDED_COMMITS` case.
> | 
> | Two git facts found on the way (git 2.56.1): `--no-overwrite-ignore` protects ignored files only in a fast-forward, a real merge ignores it. And `git merge-tree` has to be given the same side names as the real merge, because in a file/directory conflict git writes `<path>~<side name>`.
> | 
> | Details: the final notes of the t2510_5 plan.
