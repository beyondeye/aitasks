---
Task: t2542_merge_workspace_publish_without_clean_root.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2542 — merge in a clean workspace, publish to a dirty root (parent plan)

## Context

Step 9 merges a task worktree inside the shared repository root, so
`aitask_merge_task.sh begin` refuses with `DIRTY_TREE` whenever the root has any
uncommitted tracked change, even in files the merge never touches. Much work here
happens directly on `main`, so merges are blocked for long stretches (t2510_1).

Goal: unrelated uncommitted work never blocks a worktree merge, with every
existing safety, approval and verification guarantee kept. The merge, conflict
resolution, verification and repairs move to a broker-owned clean worktree. The
root is touched only by a short, journaled **publish** of the verified commit.

**User decisions (planning):** split into four children; build the
`--in-worktree` plumbing here instead of waiting for t2510_4.

## Findings that change the task's design

| Finding | Consequence |
|---|---|
| `ait_lock_dir` is keyed by the script's own repo root (`lib/stale_lock.sh:87,153`) | The broker always runs from the **root's** copy. Verification in the workspace exports `AITASKS_LOCK_DIR` = the root's lock base, so ledger and data locks stay shared |
| `read-tree -u` writes work-tree files **before** it writes the index | A crash in the middle leaves a partly updated tree and an old temp index, which `read-tree -m -u M X` cannot undo. Recovery rolls the affected paths back one by one instead (Rollback, below) |
| Plain `read-tree -m X M` also checks the work tree, so it refuses (`not uptodate`, exit 128) once the work tree is at `M` (reproduced in review on git 2.56.1) | Roll-forward rebuilds the index with `read-tree -i -m X M`, and the result is validated before it is installed |
| With our lock gone, target ref + index entries cannot tell an untouched crash from a branch switch or a deliberate staged reversal (reproduced in review) | Automatic repair needs our lock to have stayed in place throughout; every other case is the user's decision |
| A SIGKILLed publisher's git child keeps writing; a dead publisher pid is not a quiet root | A writer flock whose fd every mutating child inherits (`pass_fds`, as `scratchpad/scratchpad_app.py` does). Recovery takes it before reading anything |
| `index.lock` stops git, not editors: a file can be deleted or truncated after a crash, or edited between classify and write | Rollback moves a file aside before judging it, and writes only over content it can prove is ours. Anything else is kept for the user |
| A branch-in-use check followed by a separate `update-ref` races a `git checkout` in a linked worktree: the ref moves under that worktree's index and files (reproduced in review). No lock we can take covers new worktrees | **Fail-closed scope:** a verified publish lands only on a branch checked out **in the root**. Git itself then refuses to check it out anywhere else (only `--ignore-other-worktrees` / `worktree add --force` bypass that), and our `index.lock` stops a root checkout. There is no ref-only publish |
| An ordinary `git switch` in the root writes the index and **releases `index.lock` before it changes HEAD**, then retries `HEAD.lock` for `core.filesRefLockTimeout` (100 ms by default). A publisher can pass every check in that gap and leave the merge staged on the branch the user switched to (reproduced in review). When that branch's tree equals `X` the index shows nothing | **Decision gate:** dirty-root publishing goes ahead only if the pre-phase spike shows a small, Git-native locking scheme that survives this interleaving. Otherwise the clean-root landing stays, and the dirty-root requirement goes back to the user |
| Checkout can convert bytes (CRLF, filters, `ident`), and a commit can change only the exec bit | Rollback judges files by the raw fingerprint, type and mode recorded in the `checked` journal, writes only what it can reproduce exactly, and sends conversion cases to the user |
| A fast-forwardable task branch gives no merge commit | The invariant is "`X` is an ancestor of `M`", not "first parent is `X`" |
| `sync-target` moves a branch that the root does not have checked out with `git fetch .`, which relies on git's own in-use check | That case stays exactly as it is (fast-forward sync, no verification claimed). Only its checked-out case, today's `DIRTY_TREE` refusal, moves to the publish protocol |
| `git status` hides edits to `assume-unchanged` / `skip-worktree` files | The pre-check inspects flagged paths itself |
| `aitask_task_worktree.sh remove` runs `git branch -d` against the root's HEAD, and publish releases `index.lock` before cleanup | A root switch in between makes `-d` refuse a branch that already landed. Cleanup passes the recorded target to the helper (`--merged-into`) |
| `test_merge_broker_rendered_verdicts.sh` requires one documented row per verdict in `--list-verdicts` | Each child documents its own new verdicts in the same commit |
| `git status` may rewrite the index just to refresh stat data | A byte hash of the index is not evidence of an edit. Recovery compares index **entries** (mode, object id) of the affected paths |
| `aitask_questions/approval.py` `merge()` refuses a revoked approval at the merge boundary, which is `begin` today | `publish` becomes the point where code lands, so `merge-guard` is asked again there and on `resume`, not only in `begin` |
| The gate engine binds human signatures and its stopping rule to the code state (HEAD + dirt) of the tree it runs in | Child 2 proves a signature made in the workspace is still valid for archival from the root |

## Design

Terms: `X` = target tip the merge was built on, `M` = the verified commit,
*affected paths* = `git diff --name-only -z --no-renames X M`.

### State

- Workspace: `aiwork/.merge-workspace` (already ignored), one per repository,
  always detached, reused so ignored dependencies persist. Data links come from
  `aitask_init_data.sh --link-worktree`.
- Records: `<git-common-dir>/aitask-merge/` holds `publish.json` (journal),
  `current.json` (merge record) and `parked/<task>.json`. Written to a temp file,
  fsynced, then renamed.
- Refs `refs/aitask-merge/<task>/{merged,verified}` keep `M` and repair commits
  from being garbage-collected.

### Publish protocol (new `lib/merge_publish.py`, called by the broker)

Python, because it needs `os.link`, `os.replace`, `fsync`, `lstat` and NUL-safe
paths on both Linux and macOS. It loads everything up front: publishing can
replace the framework's own scripts, so no framework helper is started after
the work tree changes.

0. Take the **writer flock** on `<git-common-dir>/aitask-merge/writer.flock`
   (stable per repository) and keep it for the whole publish. Its fd is made
   inheritable and passed (`pass_fds`) to every git child that can write. A child
   that outlives a killed publisher therefore keeps the flock until it exits.
   Children run with `core.fsmonitor=false`, `gc.auto=0` and
   `maintenance.auto=false`, so no long-lived helper inherits it. A busy flock waits
   for a bounded time, then `WRITER_ACTIVE`.
1. Write the journal, phase `intent`: nonce, `X`, `M`, branch, work tree, index
   path, publisher pid + start token, verification round. It records **nothing
   about the index**: before the lock is held, another writer can still change it.
2. Take the locks of the exact candidate the spike validated, in its order (at
   least `index.lock`). Each is created with `os.link` of a prepared marker
   file. This creates the
   lock **with its content** in one step, so there is never an empty lock that
   looks like git's own. Retry for a bounded time, then `ROOT_LOCKED`. All are
   released together at the end of step 6, and recovery treats them as one unit.
3. Under the lock, check without changing anything:
   - HEAD is a symbolic ref to the target branch, and no other worktree has that
     branch checked out, or `TARGET_NOT_CHECKED_OUT:<branch>:<head>` /
     `PREFLIGHT_FOREIGN_WORKTREE:<path>` (the merge parks; nothing is changed)
   - `X` is an ancestor of `M`, or `NOT_FAST_FORWARD` (nothing touched). Checked
     first, on every publish, whatever the caller already checked.
   - branch tip is exactly `X`, or `TARGET_ADVANCED`. A tip that contains `M` is
     *not* success. The only exception is a **publish receipt** for this task, round
     and `M` (written at `complete`, below): that is a retry of a publish that
     finished, and answers `PUBLISHED:<M>` with nothing touched.
   - a merge, rebase, cherry-pick, revert or bisect is in progress, or the index
     is unmerged → `ROOT_BUSY:<op>`
   - overlap → `ROOT_OVERLAP:<paths>` (percent-encoded, comma-separated)
   - **the approval cutoff** (below), last, after all waiting is over

   Then journal `checked` with the index evidence, read while no other git process
   can write: for each affected path, its entry in the locked index (proved equal
   to `X`) and the entry `M` gives it; and the path's **original on-disk state**:
   type (absent, file, symlink, directory), executable bit, and a raw fingerprint
   (SHA-256 of the bytes, or the link target), plus whether those raw bytes equal
   `X`'s blob with no conversion (`hash-object --no-filters`). When they do not
   (CRLF, a smudge filter, `ident`), git cannot rebuild the file, so a **copy of the
   original bytes** is saved into the backup area (`<git-dir>/aitask-merge/
   original/<nonce>/`), fsynced, and named in `checked` **before** `read-tree` runs.
   Ordinary files rely on git objects; no copy is made.
4. Copy the index to a temp index in the same git dir. Journal `tree_begin`, then
   `read-tree -m -u X M` on the temp index. **Validate the temp index** (below);
   a mismatch rolls the work tree back to `X` (Rollback, below) and returns
   `PUBLISH_FAILED:<reason>`. Journal `tree_done`.
5. `git update-ref` compare-and-swap `X` → `M`. On failure, roll back to `X` and
   return `TARGET_ADVANCED`.
6. `os.replace(temp index, index)` and fsync the directory. Write the **publish
   receipt** (`<git-common-dir>/aitask-merge/published/<task>.json`: nonce, round,
   `X`, `M`), then journal **`complete`**, both fsynced **while the lock is still
   held**. Only then unlink `index.lock`, clear the journal, and release the flock.

Step 6 replaces the spec's rename *through* `index.lock`: the lock keeps its owner
marker until the end, and `complete` is durable before any other git process can
touch the index again.

SIGINT/TERM/HUP are held back during steps 4-6. `M == X` answers `PUBLISHED`
without touching anything.

**Scope: the root's checked-out branch only.** There is no ref-only publish. When
the root is on another branch, the merge parks with `TARGET_NOT_CHECKED_OUT` and
the user decides: check the branch out in the root, or leave it parked. That is
no worse than today, where `begin` checks the branch out in the root and refuses a
dirty one. After the compare-and-swap, publish re-lists the worktrees. A linked
worktree on the branch at that point can only come from git's explicit override
(`--ignore-other-worktrees`, `worktree add --force`). It is reported as
`FOREIGN_CHECKOUT:<path>` with a warning that this worktree now shows the merge
reversed, staged; it is never repaired.

**The approval cutoff.** Taken last in step 3, with the flock and `index.lock`
held and all waiting over, then nothing else is waited for until the first
mutation. On a path that carries a merge approval:
- `aitask/<task_name>` still resolves to the approved source revision recorded
  with the verification evidence (else `SOURCE_CHANGED`);
- in an attended Codex session, `aitask_gate.sh merge-guard` still answers
  `approved` with that same revision (else `APPROVAL_REFUSED:<reason>`);
- the evidence names this round, `M`, `X` and that revision, and `M` still
  contains both `X` and `S`.

Only the pinned `M` is ever written. Once the cutoff passes, a later revocation or
branch move does not cancel the publish: the cutoff is the point of commitment,
and it is documented as such. No transaction spans the approval store and git
refs. `sync-target` carries no approval. Under the mutex, before any mutation and
in today's order: it reads `X`; answers `SYNC_UP_TO_DATE` when `X` already contains
the remote tip; answers `SYNC_DIVERGED:<X>:<remote>` unless `X` is an ancestor of the
remote tip; only then publishes the remote tip as `M` against that `X`. The
publish protocol's own `NOT_FAST_FORWARD` check guards the same thing again. A branch
the root does not have checked out keeps today's `git fetch .`; that path claims
no verification and is not changed.

**Index validation.** Used before any rebuilt index is installed, in publish and in
recovery. Compared with the index it was built from:
- every affected path has exactly the entry `M` gives it (mode, object id, stage 0),
  and no entry where `M` has none;
- every other entry is identical, including its `assume-unchanged`, `skip-worktree`
  and intent-to-add flags, and none is added or missing;
- no unmerged entries.

A temp index that fails is deleted, never installed.

**Overlap check, tracked paths.** From `git status --porcelain=v2 -z
--untracked-files=no`: any staged, unstaged, deleted or type-changed path that is
an affected path, an ancestor of one, or a descendant of one. Comparison is by
whole path component, so a dirty `src/other` never blocks adding `src/new`. Plus
flagged (`assume-unchanged` / `skip-worktree`) affected paths whose file differs.

**Overlap check, the filesystem.** For each path `p` that `M` adds or changes the
type of, walk down from the root with `lstat`, never following a link. "Removable"
means a tracked path, clean at `X`, that `M` removes.

| At | Found | Result |
|---|---|---|
| ancestor of `p` | nothing | fine, stop: nothing can exist below it |
| ancestor of `p` | a real directory | fine, continue down (the ordinary case) |
| ancestor of `p` | file, symlink (even to a directory) or other | fine only if removable (file → directory); otherwise overlap |
| `p` itself | nothing | fine |
| `p` itself | file or symlink | fine only if tracked and clean at `p`, or the same file as a removable path (case-only rename); otherwise overlap |
| `p` itself | a directory (directory → file) | scan it without following links: every non-directory inside must be removable. Any untracked or ignored descendant is an overlap, named by its own path |

The last row is essential: git replaces such a directory wholesale. Asking the
filesystem covers ignored files and case-insensitive collisions without listing
`node_modules`. Git runs with `GIT_OPTIONAL_LOCKS=0`.

**Accepted limit:** an editor that writes an affected path in the milliseconds
between the check and `read-tree` is caught for tracked files by git's own stat
check, but not for a newly created untracked file. Documented, not solved.

### Recovery (`recover-publish`; also run first by every verb that takes the mutex)

Runs only under the merge mutex, and only after it has taken the **writer flock**
(bounded wait, then `WRITER_ACTIVE`, nothing read or changed): a held flock means a
publisher or one of its git children is still writing, whatever the recorded pid
says. Its own git children inherit the flock the same way. An unreadable journal → `RECOVERY_NEEDS_USER:journal_corrupt`, nothing
changed.

**First, the two cases that depend on the journal alone.** Neither reads the index
or the checkout, and both only remove our lock (if present) and the journal:

| # | Journal phase | Why |
|---|---|---|
| 1 | `complete` | the publish finished; whatever happened later is legitimate |
| 2 | `intent`, `checked` | nothing was changed |

**Then three preconditions for automatic repair.** If any fails, nothing is changed
and the answer is `RECOVERY_NEEDS_USER:<reason>`:

- **Unbroken lock** (`lock_lost`): `index.lock` is present with our nonce, and the
  journal does not carry `lock_lost`. While it is in place no other git command can
  write the index or switch branches, so the recorded evidence still holds. A lock
  without our nonce is never removed (`ROOT_LOCKED`).
- **Same checkout** (`checkout_changed`): same work tree and git directory as
  recorded, and HEAD is a symbolic ref to the recorded branch. Checked as well as
  the lock, because `git symbolic-ref` does not take it.
- **No operation in progress** (`operation:<op>`): no merge, rebase, cherry-pick,
  revert or bisect, and no unmerged entries.

**Then the repair.** "Entries" are the affected paths' entries in the real index.

| # | Observed | Meaning | Action |
|---|---|---|---|
| 3 | target contains `M`, entries all at `M` | swap done, `complete` not written | write `complete`, release |
| 4 | target **is** `M`, entries all at `X` | ref moved, index did not | rebuild forward, write `complete`, release |
| 5 | target **is** `X`, entries all at `X` | ref did not move | roll the work tree back to `X` (Rollback, below), release |
| 6 | anything else | unknown | `RECOVERY_NEEDS_USER:<reason>` with the evidence |

- **Rebuild forward (rule 4)** touches only the index: copy the current index, run
  `read-tree -i -m X M` on the copy, run the index validation above, then install.
  `-i` skips the work-tree check, which must fail here because the work tree already
  holds `M`. It also skips git's own protection, which is why the validation is
  mandatory. Unrelated staged and unstaged changes are preserved.
- **Rule 5** finishes automatically only when Rollback reports nothing kept. If it
  kept anything, the answer is `RECOVERY_NEEDS_USER:work_tree_ambiguous` with the
  kept paths, and the journal stays. This deliberately asks the user in some crash
  states (a file `read-tree` had deleted and not yet rewritten) that an earlier
  draft repaired automatically.

**Rollback** (publish steps 4-5, rule 5, `--resolve back`). `index.lock` stops
git, but not an editor or a shell, so a file is never judged in place:
1. Rename the affected path into a backup directory on the same filesystem
   (`<git-dir>/aitask-merge/rollback/<nonce>/`, or beside the file when the rename
   crosses filesystems). Nothing can now change the copy being judged without
   that being seen.
2. Compare the moved copy with the **original state recorded in `checked`** (type,
   executable bit, raw fingerprint). Only these cases are provable:

| Moved copy | Original | Action |
|---|---|---|
| identical to the original, mode included | any | put it back |
| identical bytes and type, only the executable bit differs, and it matches `M`'s mode | any | put it back and restore the original bit |
| raw bytes equal `M`'s blob (`--no-filters`), with `M`'s type and mode | raw bytes equal `X`'s blob | write `X`'s blob with the original mode: temp file, then `os.link`, which fails if anything has appeared at the path |
| raw bytes equal `M`'s blob, with `M`'s type and mode | absent | leave it removed (the backup keeps it) |
| anything else (absent, truncated, converted bytes such as CRLF, other content, another type) | any | **ambiguous**: put it back unchanged and report it |

   A symlink is compared by its target string. A type change between file and
   directory is provable only when every path it involves is.
3. Any ambiguity → `RECOVERY_NEEDS_USER:work_tree_ambiguous` (through the existing
   recovery prompt), listing each kept path and its backup. There is no filter or
   checkout emulation: a path checked out through a conversion is always
   ambiguous, because git's checkout output cannot be proved ours. Its report names
   the saved original and the moved copy, so the user can restore it exactly.
4. Backups and saved originals are kept, never deleted by the broker, and named in
   the output, so a write that reached a moved file late is not lost.

A path is never overwritten without having been proved, after moving it, to hold
content the publisher wrote.

**When the user must decide.** After a lost lock, recovery never guesses: the same
ref and entries can mean an untouched crash, a switched branch, or a merge someone
deliberately reversed. `recover-publish` prints the evidence (phase, HEAD, target,
affected paths at `X` / `M` / other) and a token bound to it, like `force-release`
does.

**Staged reversal** is the one state no resolution may leave behind unless the user
asked for it by name: HEAD's commit contains `M`, and some affected path has an
index entry that differs from HEAD's and equals its entry in `X`. The next ordinary
commit from that index undoes the merge for that path. It is the state the crash in
rule 4 leaves, and also what `git revert -n M` produces.

The user picks one resolution, with `--expect <token>`. Each one takes our lock
again (refusing `ROOT_LOCKED` when a foreign lock is held), re-reads the evidence
under it, refuses if the token no longer matches, acts, and releases:

| Resolution | Allowed when | Effect |
|---|---|---|
| `accept` | no staged reversal | clears the journal and our lock; never touches the index, work tree or refs. Refused with `ACCEPT_UNSAFE:staged_reversal:<paths>` otherwise |
| `forward` | same checkout, no operation in progress, and rule 4's state exactly | rule 4's index rebuild |
| `back` | same checkout, no operation in progress, and rule 5's state exactly | Rollback; ambiguous paths are still kept and reported |
| `keep-reversal` | a staged reversal is present | releases with the reversal kept, for a user who means to undo the merge. The question names it: "your next commit will undo the merge of t\<id\> for: \<paths\>" |

When `accept` is refused and neither `forward` nor `back` applies (for example the
user switched branches and back), the output names the index-only remedy
`git restore --staged -- <paths>`, which aligns those entries with HEAD without
touching the work tree; recovery then re-reads the evidence. The journal records
`lock_lost` before the lock is taken again, so a crash inside a resolution never
becomes an automatic repair later.

A changed token is refused. Until this is settled the mutex is released, but every
broker verb that would publish to this root answers `RECOVERY_NEEDS_USER` first.
Every action is idempotent, so a crash during recovery is handled by the next run.

### Broker flow

`begin --workspace` (opt-in until child 4) → merge at detached `X` in the
workspace → `verify-begin` → verify there → `verify-end` → `publish` → `cleanup` →
`finish`.

- **Verification is bound to a candidate captured before it starts.**
  - `verify-begin <task>` refuses a workspace with any change (untracked files
    included), checks the candidate's **lineage**, and records it: round id, `M` =
    workspace HEAD, `X`, target branch, approved source revision `S`, and the HEAD
    reflog position. Lineage: `X` and `S` are both ancestors of `M` (or equal to it),
    else `CANDIDATE_LINEAGE:<missing X|missing source>`. A workspace reset to `X`
    with an unrelated commit is therefore never verified as this task's merge.
  - `verify-end <task> --round <id> --outcome <pass|skip|accepted-fail>` writes the
    evidence only if HEAD and the reflog position are unchanged and the workspace
    is still clean. Otherwise `CANDIDATE_CHANGED:<old>:<new>` or
    `WORKSPACE_DIRTY:<paths>`: the round is void and verification runs again. A new
    clean commit made in between can therefore never be published, nor can one that
    was made and undone.
  - **Limit:** a file edited and restored within one round, without a commit, is
    not detected. The mutex holder is the only expected writer there.
- `publish` and `resume` accept only evidence whose round, `M`, `X`, target branch
  and source revision all match the merge being published.
- **Approval is re-checked where code lands**, at the approval cutoff of every
  publish path, after all waiting (see the publish protocol). `resume` also checks
  source and approval before it takes the mutex, so an obviously stale merge is not
  re-merged. A refusal is `SOURCE_CHANGED` or `APPROVAL_REFUSED:<reason>`: nothing
  is published, the merge stays parked, the mutex is free, and the merge approval
  is asked again. Other agents have no revocation store; a re-picked task is always
  re-asked by Step 9.
- Repairs are therefore **committed in the workspace** and re-verified before
  publishing. A failed verification leaves `main` untouched, unlike today.
- `--in-worktree <path>` is the general option: the verb's git calls run in
  `<path>`. `--workspace` is that option pointed at the broker's own workspace.
  t2510_4 passes its integration worktree, where the branch is checked out and no
  publish is needed.
- `ROOT_OVERLAP`, `ROOT_BUSY` and `ROOT_LOCKED` park the merge and release the mutex.
- `resume <task>`: approval or source no longer stands → refused as above, never
  re-merged. Both stand, target still `X`, evidence matches → publish. Both stand
  but the target moved or the evidence does not match → re-merge the **same approved revision** on the new
  tip, replay recorded repair commits with `cherry-pick`, and verify again. A
  conflict goes to the existing `MERGE_CONFLICT` path.
- `TARGET_ADVANCED` always re-merges and re-verifies. After 3 rounds, ask the user.

Verdict `DIRTY_TREE` stays for the in-root `begin`, which t1592 and t2510 still
reference, and disappears from the Step 9 path and from `sync-target`.

## Children

Sequential (each depends on the previous one). Until child 4, only `sync-target`
changes behaviour for users.

**Decision gate.** t2542_1 starts with the `publish_protocol_spike`. It must show
one exact Git-native locking scheme that both publishes in an uncontended dirty
root and stays safe while an ordinary `git switch` runs there. If no scheme passes, t2542_1 stops before any broker change:
nothing is implemented, t2542_2-4 stay blocked, the existing clean-root landing
path stays as it is, and the dirty-root requirement goes back to the user for a
scope decision (with the spike's evidence). No custom protocol to coordinate
ordinary git commands is added in any case.

### Pre-phase (risk mitigations)

Each step runs inside the named child, before that child's first code change.

1. [publish_protocol_spike] (t2542_1) A bounded spike in scratch repos, run before
   any publisher design is committed to. Keep the scripts as the base of
   `tests/test_merge_publish_crash.sh`.
   - **Checkout safety (the gate).** Drive the interleaving deterministically: the
     user's `git switch <B>` runs with `core.filesRefLockTimeout` raised while the
     harness holds the root's `HEAD.lock`, so the switch stops after writing the
     index and before changing HEAD. The publisher runs in that gap, then the
     harness lets the switch finish. Cover `B` at `X` (index shows nothing) and `B`
     elsewhere. Each candidate is an exact sequence of Git-native locks and
     commands, fixed before it is run:
     (a) `index.lock` alone (the control; expected to fail as reproduced);
     (b) `index.lock` and `HEAD.lock` taken before the checks. Known: while HEAD
     points at the branch, `update-ref` also logs to HEAD and needs `HEAD.lock`, so
     (b) as written cannot publish at all (found in review). A variant may release
     `HEAD.lock` at a fixed point, and must then be tested as its own candidate.
     **A candidate passes only if it passes both:**
     1. **Progress:** in an uncontended root with unrelated modified, staged and
        untracked edits, it publishes a real `X` → `M` change, and every unrelated
        edit survives byte-identical;
     2. **Safety:** in every forced interleaving, at the forced and at the default
        lock timeout, it either completes with no merge content staged on any
        branch other than the target, or parks before changing any file, index
        entry or ref.

     A candidate that parks every race but cannot publish in the uncontended case
     fails.

     **Fixture-free entry (required for every candidate).** A harness lock must
     never be what a candidate parks on. Stall the switch with its raised lock
     timeout, then `SIGSTOP` it once it has written its index and released
     `index.lock`, and **remove the harness's `HEAD.lock`** before the publisher
     starts. The publisher then acquires its locks uncontested. Resume the switch
     (`SIGCONT`) at each point where the candidate releases any lock before it
     completes, and once more after it completes. The review reproduced the failure
     this way: resumed after a candidate dropped `HEAD.lock` for its
     compare-and-swap, the switch moved HEAD, and the swap left the merge staged on
     the other branch. A park or refusal caused by a lock the harness still holds
     counts as no result, not as a pass.
   - The protocol details the evidence does not cover: a kill inside `read-tree`,
     rollback back to `X`, a hard-linked `index.lock` seen by a concurrent
     `git commit`, flagged files, the index-only rebuild (plain `read-tree -m X M`
     refuses after the ref moved; `read-tree -i -m X M` succeeds for modified,
     added, deleted and file ↔ directory paths; validation rejects an index altered
     on an unrelated path), and the **writer flock** (SIGKILL only the publisher
     while `read-tree` runs a slow smudge filter and while a `filter.<x>.process`
     helper runs; recovery answers `WRITER_ACTIVE` until the last writer exits; no
     helper outlives git holding the flock).
   - **Stop rules.** No candidate passes both parts of the checkout gate → the
     Decision gate
     above. A writer escapes the flock → writer quiescence stays an open
     requirement; stop and re-plan t2542_1. Neither adds a process registry, an
     orphan killer, or coordination of ordinary git commands.
2. [workspace_verification_spike] (t2542_2) From a linked worktree, with
   `AITASKS_LOCK_DIR` set to the root's lock base, run `./ait gates run` on a
   scratch task and `tests/run_all_python_tests.sh`, and compare with a clean root
   at the same commit. Confirm that a human-gate signature made there still counts
   for `aitask_gate.sh archive-ready` from a dirty root after the target moved to
   the same commit. **If it does not, stop and re-plan where signing happens.**

### t2542_1 — publish protocol, recovery, `sync-target`

- **Files:** new `.aitask-scripts/lib/merge_publish.py` (journal, receipt, writer
  flock, rollback, index validation); `aitask_merge_task.sh`
  (`recover-publish [--resolve accept|forward|back|keep-reversal --expect <token>]`,
  `sync-target`, the `_VERDICTS_*` block, `status`
  reporting a pending journal, `force-release` refusing to free the mutex over one);
  `merge-target-sync.md`; rows and ladder step in `merge-broker.md`; goldens.
- **Reuse:** `lib/merge_lock.sh`, `lock_holder_liveness`, `lib/bounded_run.py`,
  `resolve_python`, and the marker-file test seams (extended with a named
  kill point per step, never reachable without the marker).
- **Tests:** new `tests/test_merge_publish.sh` and
  `tests/test_merge_publish_crash.sh`; sync cases in `tests/test_merge_lock_broker.sh`.

### t2542_2 — merge workspace and `--in-worktree`

- **Files:** `aitask_merge_task.sh` (`begin`, `abort`, `cleanup`,
  `handoff-repair`, `force-release`, new `verify-begin`, `verify-end`, `publish`);
  `aitask_task_worktree.sh` (`remove --merged-into <ref>`); `merge-broker.md` rows.
- **`remove --merged-into <ref>`:** `cleanup` passes the target recorded with the
  publish. With the flag, the helper:
  1. reads the task branch's exact tip `T`;
  2. requires `T` to be an ancestor of `<ref>`, **before any deletion path**, else
     `BRANCH_KEPT unmerged_into:<ref>`. HEAD and any configured upstream are not
     consulted: `git branch -d` judges against them, which can approve a tip the
     target lacks (found in review);
  3. keeps git's own in-use protection, which also covers detached operations: no
     worktree may have the branch as HEAD, be rebasing it (`rebase-merge/head-name`,
     `rebase-apply/head-name`, `rebase-merge/update-refs`) or be bisecting from it
     (`BISECT_START`), else `BRANCH_KEPT checked_out:<worktree>`. This is the set git
     itself refuses a branch deletion on; plus today's worktree-record safeguard;
  4. deletes with `git update-ref -d refs/heads/<branch> <T>`, a compare-and-swap
     on the tip just checked. A tip that moved meanwhile → `BRANCH_KEPT moved`.

  Without the flag nothing changes. `branch -D` is never used. A differential test
  checks step 3 against git's own refusal (`git branch -D` in a throwaway clone of
  each fixture: checked out in a linked worktree, mid-rebase, `rebase
  --update-refs`, mid-bisect from the branch, detached elsewhere, free), and the
  two must agree. **Residual window:** an operation started between step 3 and
  step 4 is not seen. Nothing is lost, because step 2 proved the tip is in the
  target, but a `git bisect reset` could then not return to the deleted branch name.
  This is documented.
- **Steps:** create, validate and reset the workspace under the mutex (refuse a
  path that is not our registered worktree; `checkout --detach`, then
  `git clean -fd`, never `-x`); resolve the merge directory from the recorded
  reservation, so `abort` and `force-release` can never reset the root for a
  workspace merge; `abort --reset-hard` acts in the workspace only; provide the
  verification environment (`AITASKS_LOCK_DIR`, cwd); bind evidence to the
  candidate; re-check source and `merge-guard` in `publish`.
- **Tests:** workspace lifecycle, dirty root untouched at every stage, shared
  mutex between root and workspace callers, `--in-worktree` on an attached branch
  (t2510_4's case); cleanup after the root switched to an unrelated branch →
  `CLEANED`; one extra commit on the task branch that the target lacks →
  `BRANCH_KEPT unmerged_into:<target>`, including when the root's current branch
  contains that commit (where `git branch -d` alone would delete it) and when an
  upstream is configured; the tip moved by a seam between the check and the
  delete → `BRANCH_KEPT moved`; a linked worktree mid-bisect from the merged task
  branch (detached, not listed by `git worktree list`; the reproduced case) and
  one mid-rebase of it → `BRANCH_KEPT checked_out`, and `git bisect reset` still
  returns to the branch; a clean commit added
  between `verify-begin` and `verify-end`, one added and undone, one added after
  `verify-end`; a workspace reset to `X` plus an unrelated commit before
  `verify-begin` → `CANDIDATE_LINEAGE`, and a candidate that lost `S` after
  `verify-end` → refused at the cutoff; an approval revoked between `begin` and `publish`, and during the
  `index.lock` wait (the cutoff tests above, through the broker).

### t2542_3 — park, resume, re-verify

- **Files:** `aitask_merge_task.sh` (`resume`, `parked`, `discard-parked`,
  parking on publish refusals); `merge-broker.md` rows;
  `aidocs/codeagents/codex_questions.md` and the Codex-specific
  `.agents/skills/codex_tool_mapping.md` (the guard is asked at `begin`, `publish`
  and `resume`). `approval.py` itself is not expected to change. The helper
  allowlists already cover `aitask_merge_task.sh`; `merge_publish.py` is called only
  by the broker, so no entry is added.
- **Steps:** parked record + refs; a parked merge whose record, refs or commit are
  missing or corrupt → `PARKED_INVALID:<reason>`, after which the merge is simply
  redone from the task branch; retry count stored in the record; re-check approval
  freshness, source and destination before `resume` takes the mutex; confirm that
  no approval site (Step 9 `merge_approved`, Codex `merge-guard`) binds the target's
  old tip, and pin it with a test.
- **Tests:** unrelated merge proceeds while one is parked; resume with an
  unchanged and an advanced target; repairs replayed; a re-merge conflict; the
  same `approved_rev` accepted again and a different one refused; **an approval
  revoked while parked**, and a task branch that moved while parked, both refused
  with nothing published; evidence from an older round refused.

### t2542_4 — activate in Step 9

- **Files:** `.claude/skills/task-workflow/` `SKILL.md` (Step 9, Re-entry Routing),
  `merge-broker.md` (carried state gains `parked`, release-decision table, repair
  section, recovery ladder), `merge-target-sync.md`, `crash-recovery.md`,
  `build-verification.md`; `website/content/docs/development/merge-mutex.md`;
  helper allowlists only if a new top-level script is added (none is planned);
  goldens; the rendered-verdict, re-entry and render tests.
- **Steps:** Step 9 uses `begin --workspace`, runs gates and the build from the
  workspace, commits repairs there, with `verify-begin` / `verify-end` around every
  round, then `publish` → `cleanup` → `finish`; in-flight exits say that `main` was
  **not** changed; a parked merge lists the exact root files to commit and how to
  resume; `RECOVERY_NEEDS_USER` shows the evidence and asks the user which
  resolution to run, never choosing one itself, offering only the allowed ones;
  `keep-reversal` is never the recommended option.
- **Other agents:** no port tasks; Codex and OpenCode render the same Claude
  source. Re-render the tracked headless prerenders
  (`.claude/skills/task-workflow-remote-/`, `.opencode/skills/task-workflow-remote-/`
  and any other tree `aitask_skill_verify.sh` reports) instead of editing them.

### Post-phase (risk mitigations)

1. [activation_dogfood] (t2542_4, before its commit) In a scratch clone with a
   dirty root, run the complete rendered Step 9 flow four times: a clean merge, a
   merge parked on overlap and resumed, a target that advances during verification,
   and a publisher killed mid-publish. Record each verdict sequence and the root's
   before/after state in the child plan. **Do not land the activation unless all
   four end in the documented state.**

## Coordination (notes sent right after approval)

- **t2510, t2510_4:** use `--in-worktree` from t2542_2 rather than adding it.
- **t2510_5:** its `begin --ff-only` in the root and its "dirty root leaves the
  parent in flight" rule can use `publish`.
- **t2507, t2466:** t2542_4 makes committing a successful repair mandatory, which
  covers t2507's gap. Re-check t2507 then; closing it is the user's call.
- **t1592:** can adopt workspace + publish once t2542_4 lands.

## Execution after approval

1. Create the four children with full context, set this parent back to `Ready`,
   release its lock.
2. Write and commit the four child plans, each carrying its slice of this design.
3. Send the notes above, offer the aggregate manual-verification sibling, then
   the child checkpoint (start t2542_1, or stop).

Each child ends with its own **Step 9 (Post-Implementation)**: review, path-scoped
commit, verification, archival.

## Verification

- **Survival:** publish with unrelated modified, staged, deleted, untracked and
  ignored files in the root; all byte-identical afterwards, index entries included.
- **No false refusal:** adding `src/new` and `src/deep/new` while `src/` exists and
  holds unrelated modified, untracked and ignored siblings publishes; so do a clean
  file → directory and a clean directory → file replacement.
- **Refusal:** each overlap kind (modified, staged, unstaged deletion, untracked,
  ignored, type change, flagged file, a file or symlink where a parent directory is
  needed, and directory → file with an untracked or an ignored descendant) →
  `ROOT_OVERLAP`, with root, index and refs unchanged.
- **Writer quiescence:** with the publisher SIGKILLed and its git child still
  running, recovery answers `WRITER_ACTIVE` and changes nothing; once the child
  exits it proceeds. The control (flock fd not passed to children) must fail.
- **Rollback ownership:** with our `index.lock` intact, after a crash in
  `read-tree`, a user deletes one affected file and truncates another → rule 5 keeps
  both, answers `RECOVERY_NEEDS_USER:work_tree_ambiguous`, and backs up nothing it
  overwrote. A seam edits a file between the move and the judgement, and another
  re-creates the path before `os.link` → both kept, nothing lost.
- **Target freshness:** an intervening tip `Y` (an ancestor of `M`, not `X`) and a
  descendant `D` that contains `M` → `TARGET_ADVANCED`, ref unchanged; the same
  descendant after our own completed publish (receipt present) → `PUBLISHED`.
- **Sync divergence:** the existing S3 case (`tests/test_merge_lock_broker.sh`,
  "Case S3") stays as it is, and runs again with `release` checked out in the root
  and an unrelated dirty file → `SYNC_DIVERGED`, local `release`, index and work
  tree unchanged, the local-only commit still on `release`. Also, a direct publish
  call with a diverged `M` → `NOT_FAST_FORWARD`, nothing touched.
- **Checkout race, deterministic:** a seam between the step-3 checks and the
  compare-and-swap runs `git checkout <target>` in a linked worktree → git refuses,
  and the publish completes with that worktree untouched. The same seam with
  `--ignore-other-worktrees` → the publish completes and reports
  `FOREIGN_CHECKOUT:<path>`. The root on another branch → `TARGET_NOT_CHECKED_OUT`
  and the merge parks with nothing changed. `sync-target` on a branch the root does
  not have checked out behaves exactly as before (existing cases unchanged).
- **Rollback cases:** a commit that only sets the executable bit, crashed after
  `read-tree` → rollback restores the original mode. A path checked out with CRLF
  conversion (`core.autocrlf=true` or `eol=crlf`), crashed after `read-tree` →
  reported ambiguous, nothing written over it, and the saved copy is
  byte-identical to the original (compared with a copy taken by the test before
  publish).
  Symlink, file → directory and directory → file cases, each provable and ambiguous.
- **Approval cutoff:** with a foreign `index.lock` held so that publish waits, a
  seam moves `aitask/<task_name>` during the wait → `SOURCE_CHANGED`; another
  revokes the merge approval during the wait (Codex question store fixture) →
  `APPROVAL_REFUSED`. Root, index and refs unchanged in both.
- **Crash:** kill the publisher after every protocol step **and inside**
  `read-tree`; run recovery twice; assert a consistent root and that a following
  `git commit` contains no merge content and reverts none. Also: kill recovery
  itself and a foreign `index.lock`.
- **Completion:** (a) killed after the swap, before and after `complete` is written;
  (b) killed after the unlink with the journal left behind, then ordinary commits,
  branch switches and edits to affected paths, or an unrelated git process holding
  `index.lock` → recovery only clears the journal; (c) an index changed by another
  process between `intent` and the lock.
- **Roll-forward:** killed between the ref move and the swap, with modified, added,
  deleted and file ↔ directory paths in `M` and unrelated staged, unstaged and
  flagged changes in the root → the rebuilt index passes validation and the
  unrelated state is identical. A seam that corrupts one unrelated entry must be
  caught before installation.
- **Lost lock, incomplete phases** (`tree_begin`, `tree_done` with the ref
  unmoved, `tree_done` with the ref at `M`): delete the lock, then do nothing, run
  `git status`, stage an unrelated file, commit from the old index, switch to
  another branch at `X` (the reproduced case), `git revert -n M`, or unstage the
  merge with `git restore --staged`. Every case → `RECOVERY_NEEDS_USER` with root,
  index and refs unchanged.
- **Lost lock, journal-only phases:** the same disturbances at `intent`, `checked`
  and `complete` → recovery clears the journal (rules 1-2), never asks, and never
  touches the index.
- **Resolutions, then the next commit.** For every resolution in every state where
  it is allowed, make an ordinary commit of an unrelated staged file afterwards and
  compare its tree with `M` and `X` on the affected paths: after `accept`, `forward`
  and `back` it never undoes the merge; after `keep-reversal` it undoes exactly the
  named paths. Also: `accept` is refused in rule 4's state and after `git revert -n
  M`; `forward` and `back` are refused after a branch switch and with a stale
  token; `git restore --staged` followed by `accept` succeeds; a crash inside
  `forward` still needs the user on the next run.
- **Checkout identity with the lock intact:** HEAD moved by `git symbolic-ref`, and
  a planted `MERGE_HEAD` → `RECOVERY_NEEDS_USER`, nothing changed.
- **Races:** a concurrent `git commit` in the root at each step either completes
  before the publish or is refused; `merge.autoStash=true` has no effect.
- **Controls:** the crash and overlap suites must fail against a build with the
  pre-check, the roll-forward rule, the index validation, the unbroken-lock
  precondition, the `complete` phase, the flock inheritance, the move-aside
  rollback, the expected-`X` check, or the late approval cutoff disabled; the binding
  tests must fail when `verify-end` skips its HEAD comparison.
- **Suites per child:** `tests/test_merge_lock_broker.sh`,
  `tests/test_merge_lock_concurrency.sh`,
  `tests/test_merge_broker_rendered_verdicts.sh`,
  `tests/test_skill_render_task_workflow.sh`, `aitask_skill_verify.sh`,
  `shellcheck`; new tests run once through `tests/run_shell_test.sh` for leftovers.
- **macOS:** case-collision and hard-link cases run where the filesystem supports
  them and report SKIP otherwise, so a Linux pass is not read as macOS coverage.

## Risk

### Code-health risk: high
- Publish writes to the root's index, work tree and target ref while other sessions work there; a protocol bug could lose edits or revert a merge · severity: high · → mitigation: inline pre-phase publish_protocol_spike
- Step 9 is used by every worktree task, so a wiring mistake in child 4 stops all merges · severity: medium (residual — exercised end to end before activation) · → mitigation: inline post-phase activation_dogfood
- The broker gains several verbs and verdicts on top of a 1000-line script and a 787-line procedure · severity: medium · → mitigation: none (the publish core is a separate module, and the verdict test forces a documented row for each)

### Goal-achievement risk: high
- The checkout-safety gate may show that no Git-native lock makes dirty-root publishing safe against an ordinary `git switch`; the task's central goal then goes back to the user, and t2542_2-4 do not run · severity: high · → mitigation: inline pre-phase publish_protocol_spike (decision gate: bounded spike first, nothing built on an unproven design)
- Gates, builds and human-gate signatures may behave differently in a linked worktree than in the root · severity: low (residual — measured before t2542_2 is built) · → mitigation: inline pre-phase workspace_verification_spike
- A busy `main` can force repeated re-verification and starve a slow merge · severity: medium · → mitigation: none (bounded to 3 rounds, then the user decides)
- macOS behaviour cannot be exercised on this machine · severity: low · → mitigation: none (explicit SKIPs)

### Planned mitigations
- timing: pre-phase | name: publish_protocol_spike | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: a publish protocol bug could lose root edits or revert a merge | desc: bounded spike before any publisher design: the checkout-safety gate against an ordinary git switch, then the unproven publish and recovery steps; stops t2542_1 if the gate fails (runs in t2542_1)
- timing: pre-phase | name: workspace_verification_spike | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: gates, builds and signatures may differ in a linked worktree | desc: run real gates and the Python suite from a linked worktree and check signature validity from the root (runs in t2542_2)
- timing: post-phase | name: activation_dogfood | type: test | priority: high | effort: medium | inline_risk: low | added_complexity: medium | addresses: a Step 9 wiring mistake stops all merges | desc: drive the full new Step 9 flow in a scratch clone with a dirty root before activation lands (runs in t2542_4)
