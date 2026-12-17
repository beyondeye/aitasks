---
priority: high
effort: high
depends: []
issue_type: feature
status: Implementing
labels: [task-workflow, git, worktree, merge-broker]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
children_to_implement: [t2542_1, t2542_2, t2542_3, t2542_4]
assigned_to: dario-e@beyond-eye.com
created_at: 2026-12-15 11:47
updated_at: 2026-12-18 00:01
---

## Problem

A task worktree cannot merge into `main` while the shared repository root has
**any** uncommitted tracked change, even in files the merge never touches.
`aitask_merge_task.sh begin` (`_tree_dirty_tracked`, ~line 257) refuses with
`DIRTY_TREE:<n>`, and `sync-target` (~line 449) does the same. This repo also
runs a lot of current-branch-mode work directly on `main`, so the root is almost
never clean. t2510_1 was blocked from merging for a long time, and several
plan-phase tasks had to be stopped just to clean `main`.

The guard is correct for today's design, because everything in the merge critical
section happens **in the shared root**: checkout, `git merge`, conflict
resolution, verification and gates, `handoff-repair`, and `abort --reset-hard`.
In the root, other sessions' uncommitted or **staged** edits could ride into the
merge commit, change verification results, or be wiped by a reset.

Goal: unrelated uncommitted work on `main` must never block a worktree merge,
while **every existing safety, approval and verification guarantee is kept**.

## Design: merge workspace + guarded publish

1. **Merge workspace.** Run the merge in a dedicated, broker-owned, clean
   worktree (detached at the `$output_branch` tip, reused across merges so
   ignored deps such as node_modules persist). Do the merge, conflict resolution,
   build verification, gates and repair rounds there, under the merge mutex as
   today, so broker merges stay serialized. The root is not touched until publish.
   Build on t2510_4's `--in-worktree <path>` plumbing (`begin` / `abort` /
   `cleanup` / `handoff-repair`) and don't build a second mechanism. Coordinate
   with t2510 (send a note).
2. **Publish** the verified merge commit `M` (first parent `X`) to `$output_branch`
   with a custom protocol, **not** `git merge --ff-only` (see the probe evidence
   below):
   - Take the root's `.git/index.lock` exclusively (O_EXCL/noclobber), with an
     owner marker. Ordinary `git commit` / `add` in the root is refused for the
     few ms the publish takes.
   - Write a durable **publish journal** (`X`, `M`, phase) before every mutation.
   - Re-read HEAD. If `refs/heads/$output_branch != X`, return `TARGET_ADVANCED`
     (see re-verify below).
   - **Overlap pre-check:** for every path in `git diff --name-only -z --no-renames X M`,
     plus every parent-directory component (file/dir collisions), check the
     root with `git status --porcelain -z --untracked-files=all --ignored=matching`.
     Any hit (modified, staged, unstaged deletion, untracked, **ignored**,
     type change) → `ROOT_OVERLAP:<paths>`. Nothing is mutated.
   - `cp .git/index <tmp>`. `GIT_INDEX_FILE=<tmp> git read-tree -m -u X M`
     (git's own up-to-date check is the second line of defence).
   - `git update-ref -m … refs/heads/$output_branch M X` (compare-and-swap).
     If it fails: `GIT_INDEX_FILE=<tmp> git read-tree -m -u M X` rolls back,
     remove `<tmp>` and the lock, and return `TARGET_ADVANCED`.
   - Rename `<tmp>` → `index.lock` → `index` (atomic; this releases the lock).
   - If the root's HEAD is not on `$output_branch`: CAS `update-ref` only, and no
     work-tree update.
   - Never pass through user git config that changes behaviour (`merge.autoStash`
     and the like). The plumbing route avoids them; if any porcelain is kept,
     pass `--no-autostash --no-overwrite-ignore` explicitly.
3. **ROOT_OVERLAP → park, release the mutex.** Record the parked merge (task,
   approved rev, `X`, `M`, the verification evidence, the overlapping paths) and
   release the mutex, so one blocked merge cannot stall unrelated merges. On
   resume, re-take the mutex. Publish only if the target is still `X`; otherwise
   take the re-verify path below. Report the paths so the user knows exactly which
   root edits to commit.
4. **Main advanced → ALWAYS re-merge and re-verify.** (User requirement: a clean
   merge can still introduce behavioural incompatibilities.) This applies whether
   the advance came from a direct root commit while the mutex was held or from
   anything while parked. No "clean catch-up merge without re-verify" shortcut.
   Bound the retries and ask the user when the limit is reached (a busy `main` can
   starve a long verification).
5. **Approval guarantees.** The merge approval (Step 9 + Codex `merge-guard`
   `approved_rev`) binds the task revision and the target branch, not the target
   tip. A re-merge of the same `approved_rev` keeps it. A re-merge that
   **conflicts** goes through the existing conflict path (user-driven, then
   re-verified). Check every approval site and make sure none of them binds the
   old tip.
6. **`sync-target`** (merge-target-sync pre-flight) uses the same publish
   protocol in place of its `DIRTY_TREE` refusal.

## Probe evidence (git 2.56.1, scratch repos)

`git merge --ff-only <M>` in a dirty root:
- Non-overlapping unstaged **and** staged changes are preserved. An overlapping
  tracked modification refuses atomically.
- **Ignored file loss:** a root-ignored `.env` that `M` adds as tracked is
  silently overwritten (`read-tree -m -u` too). `--no-overwrite-ignore` refuses.
  → the explicit pre-check is mandatory.
- **Unstaged deletion loss:** root `rm d` (unstaged) + `M` modifies `d` → `rc=0`,
  `d` silently comes back with the new content and the deletion is lost.
  `read-tree -m -u` does the same. → the pre-check is mandatory.
- **`merge.autoStash=true`** + overlap → the root ends up with `UU a`, conflict
  markers and a `stash@{0}: autostash` entry. `--no-autostash` refuses cleanly.
- **Ref update fails after checkout** (simulated with `refs/heads/main.lock`) →
  `rc=128`, HEAD old, index + work tree at `M` content: the merge's changes sit
  **staged** in the root, ready for another session's commit to sweep in. Git
  updates the work tree, releases `index.lock`, *then* moves the ref, so there is
  also a real race window with concurrent root commits.
- The lock-held protocol above, probed: happy path keeps unrelated
  unstaged/staged edits. The ref-lock failure rolls back to a byte-identical
  root. A concurrent `git commit` is refused while the lock is held. Tracked
  overlap and untracked collisions are refused by read-tree (ignored files and
  deletions need the pre-check).

## Crash-recovery requirements (user requirement)

Crash-recovery tests are required at **every** publication step. Kill the publisher
after each step and assert that the recovery ladder restores a safe state:
- after taking `index.lock`, before the journal
- after the journal, before `read-tree` (nothing changed → release)
- after `read-tree` (work tree at `M`, HEAD `X`) → roll back with
  `read-tree -m -u M X` from the journal's temp index
- **after `update-ref`, before the index swap** (HEAD `M`, real index still `X`,
  work tree `M`). This is the most dangerous state: a commit from that index
  would **revert the merge**. The stale `index.lock` blocks commits, and recovery
  must **roll forward** (install the temp index). Never blindly delete the lock.
- after the swap, before the journal is cleared
- a stale `index.lock` with a dead owner, versus one owned by an unrelated git process
  (never removed)
- a parked merge whose workspace or journal is missing or corrupt

`force-release` / the recovery ladder in `merge-broker.md` must cover the
journal states. Detecting a stale lock and finishing or rolling back must be
idempotent.

## Blast radius

- `.aitask-scripts/aitask_merge_task.sh`: `begin`, `sync-target`, `abort`
  (`ABORT_UNSAFE:dirty_tree` becomes a workspace concern), `handoff-repair`
  (repairs now live in the workspace), `cleanup`, `finish`, the recovery ladder,
  and the verdict vocabularies (`_VERDICTS_*`: add `ROOT_OVERLAP`,
  `TARGET_ADVANCED`, parked/resume verdicts, and retire or redefine `DIRTY_TREE`).
- `.claude/skills/task-workflow/merge-broker.md` (disposition tables, the
  `## Carried state` lock values gain "parked"), `merge-target-sync.md`, the
  Step 9 merge/verification block in `SKILL.md`, and `crash-recovery.md`.
  Regenerate goldens; run `aitask_skill_verify.sh`.
- Verification and gates must run with the workspace as cwd: check the env that
  `aiwork/` task worktrees already get (the `aitasks`/`aiplans` symlinks into
  `.aitask-data`, ignored deps, venvs).
- Tests: `tests/test_merge_lock_broker.sh`, `tests/test_merge_lock_concurrency.sh`,
  `tests/test_merge_broker_rendered_verdicts.sh`, plus new publish-protocol and
  crash-injection tests (scratch repos only; use `tests/run_shell_test.sh` to
  check for /tmp leftovers).
- macOS: case-insensitive filesystem collisions in the overlap pre-check, and BSD tools.
- After the Claude Code version: follow-up tasks to port the procedures to the
  Codex (`.agents/skills/`) and OpenCode trees.

## Related (not folded)

- t2510 / t2510_4: `--in-worktree` broker plumbing for integration-branch
  merges. This task generalizes it to `main`. Sequence after it or co-design.
- t2507: repair edits left uncommitted in the root after a passing repair round
  (its premise changes once repairs happen in the workspace; send it a note).
- t1592: the web-merge path merges in the root without the mutex (it should adopt
  the same workspace + publish protocol once this lands).

## Acceptance

- A worktree merge publishes to `main` while the root has unrelated modified,
  staged, deleted, untracked and ignored files, and all of them survive byte-identical.
- Overlapping root state of every kind (modified, staged, unstaged deletion,
  untracked, ignored, file/dir collision) → `ROOT_OVERLAP:<paths>` with nothing
  mutated, the mutex released, and the merge parked.
- Any advance of the target between verification and publish → re-merge +
  re-verify. A published commit is always the exact commit that was verified.
- Every crash point above recovers to a safe, consistent root. No merge content
  is ever left staged in the root under an old HEAD.
