# Task Abort Procedure

This procedure is referenced from Step 6 (plan checkpoint) and Step 8 (user review) wherever the user selects "Abort task". It handles the ownership check, status revert, email clearing, file claims, worktree cleanup, and lock release, in that order.

**Run this procedure from the repo root.** Every step below invokes
`./.aitask-scripts/…` or `./ait git`, which an abort taken from inside
`aiwork/<task_name>` cannot even resolve — and the cleanup at the end removes
that directory, so a shell standing in it is left with no working directory at
all. `cd` to the repository root before starting.

When abort is selected at any checkpoint after Step 4, execute these steps:

- **Integration abort guard (child tasks; first, before anything is asked or written):** run `./.aitask-scripts/aitask_integration.sh repair-state <task_id>` and `./.aitask-scripts/aitask_integration.sh child-plan <task_id> --approved`. `REPAIR:none` or `REPAIR:closed|…` together with `NONE` → set `integration_abort=teardown` and continue. **Anything else, a non-zero exit included** → execute `integration-child.md` `## Abort guard`. It either refuses the abort, keeping the lock, the status and the worktree, or sets `integration_abort` and returns. Keep that value for the cleanup below: deleting the plan destroys what it was decided from.

- **Ask about plan file (if one was created):**
  Use `AskUserQuestion`:
  - Question: "A plan file was created. What should happen to it?"
  - Header: "Plan file"
  - Options:
    - "Keep for future reference" (description: "Plan file remains in aiplans/")
    - "Delete the plan file" (description: "Remove the plan file")

- **Ask for revert status:**
  Use `AskUserQuestion`:
  - Question: "What status should the task be set to?"
  - Header: "Status"
  - Options:
    - "Ready" (description: "Task available for others to pick up")
    - "Editing" (description: "Task needs modifications before ready")

- **Ownership guard (before anything is deleted or written):** the steps below
  revert the task, clear its file claims, delete its checkout and release its lock.
  None of them asks who holds the task, so prove it first:

  ```bash
  ./.aitask-scripts/aitask_premise_stale.sh abort-check <task_file> --owner "<email>"
  ```

  Branch on its one line:

  - `ABORT_OWNED` → this session holds the lock. Continue on the **owned route**.
  - `ABORT_LOCKLESS` → no lock exists and the task is still ours, or the project has
    no locks. Continue on the **lockless route**.
  - `ABORT_FOREIGN:<detail>` → execute `premise-staleness.md` `## Ownership lost`
    (terminal). The task, plan, claims, lock and worktree all stay.
  - `ABORT_UNVERIFIABLE:<record>|<detail>` → the lock names this user and host, but not
    provably this session (for example, outside tmux). Show the detail and use
    `AskUserQuestion`:
    - Question: "The lock on t\<N\> may belong to another session of yours: \<detail\>. Abort anyway?"
    - Header: "Ownership"
    - Options:
      - "Stop without changes" (description: "Leave the task, plan, lock and worktree as they are")
      - "Retry" (description: "Check the lock again")
      - "No other session is working on it: abort" (description: "Continue and release the lock")

    Only the last answer continues, on the **owned route**. Remember it together with
    `<record>` from the line it answered: it covers that lock and no other.
    "Retry" prints a new line, and an answer to that one carries its record.
  - `ABORT_UNAVAILABLE:<detail>`, a non-zero exit, or any other output → change
    nothing. Show it and ask "Retry" / "Stop without changes".

  "Stop without changes" shows the **Stopped** banner (see `workflow-end.md`) with
  the state-derived outcome (re-read the task's `status` read-only), reason "abort
  not started — lock ownership could not be proven", and next
  "`./.aitask-scripts/aitask_lock_diag.sh`, then abort again". Then end the workflow.

- **Delete the plan file, if the user chose "Delete":**
  ```bash
  rm aiplans/<plan_file> 2>/dev/null || true
  ```

- **Re-open a recorded plan approval (ledger-conditional, NOT profile-gated):** An abort rejects the plan, so a `plan_approved` pass recorded by an earlier session must not survive it. Check whether one exists:

  ```bash
  ./.aitask-scripts/aitask_gate.sh recorded-pass <task_id> plan_approved
  ```

  - Exit **0** — a previous session recorded the plan as approved. Append the demotion so the ledger stops claiming approval (the ledger is derived last-marker-wins, so a later `fail` correctly re-opens the checkpoint and `resume-point` falls back to `PLAN`):

    ```bash
    ./.aitask-scripts/aitask_gate_record.sh <task_id> plan_approved fail type=human note=aborted
    ```

  - Exit **1** — nothing recorded; skip. This is the common case, and the *only* case on a project that has never run a gate-recording profile.

  Then re-open a recorded **review approval** the same way. An abort re-opens the whole review cycle, so an approval from an earlier cycle must not carry over to the re-planned task (it would route a later re-entry straight to post-implementation, skipping the new review):

  ```bash
  ./.aitask-scripts/aitask_gate.sh recorded-pass <task_id> review_approved
  ```

  - Exit **0** — run `./.aitask-scripts/aitask_gate_record.sh <task_id> review_approved pending type=human note=aborted`, then run the same `recorded-pass` check again: the recorder exits 0 even when its append fails, so only the ledger can say whether the re-open landed. If it still exits 0, warn: "The review approval of an earlier cycle could not be re-opened for t\<task_id\>; re-open it with `./.aitask-scripts/aitask_gate.sh append <task_id> review_approved pending type=human note=aborted`." The abort itself continues either way.
  - Exit **1** — nothing to re-open; skip.

  **Why this is not wrapped in the `record_gates` guard.** A task recorded under a profile that sets `record_gates` (e.g. `fast`) can be aborted under one that does not (e.g. `default`), and a Jinja guard would render the demotion away in exactly the case where the stale entry exists. Gating on **ledger content** instead makes it a no-op wherever no approval was ever recorded — so behaviour under `record_gates: false` is unchanged. (This mirrors the reasoning in `aidocs/gates/ledger-driven-reentry.md` for why the re-entry prose itself is profile-invariant.) Without this step the safety would rest entirely on Step 3 Check 5's `Implementing` status gate — an accident of the status revert below, not an invariant.

- **Revert task status, clear assignment, and clear the deferred-plan marker:**
  ```bash
  ./.aitask-scripts/aitask_update.sh --batch <task_num> --status <selected_status> --assigned-to "" --plan-approved-at ""
  ```
  An abort rejects the plan, so `plan_approved_at` — "plan approved, implementation
  deliberately deferred" — must not survive it; otherwise every surface would keep
  advertising an approved plan the user just discarded. Like the ledger demotion
  above, it is unconditional and a no-op when no marker exists.

- **Commit the revert:**
  ```bash
  ./.aitask-scripts/aitask_task_commit.sh -m "ait: Abort t<N>: revert status to <status>" <task_file> <plan_file>
  ```

  `<task_file>` is **required**; `<plan_file>` is **optional** — an abort before
  externalization has none, and the helper reports that as
  `SKIPPED:unknown:<plan_file>` while still committing the task file at exit 0.
  Parse the output per the **outcome contract** in
  `.agents/skills/ait-git-remote-codex-/SKILL.md`: a `SKIPPED:` naming `<task_file>` is a
  failure even at exit 0; one naming `<plan_file>` is expected and needs no
  action. Name both files — the old `./ait git add aitasks/ aiplans/` was the
  widest pathspec in the workflow and swept both directories wholesale.

- **Check ownership again before the clear and the cleanup (both routes):** the
  steps above took time, and the next ones delete the task's file claims and its
  checkout, with any uncommitted work in it:

  ```bash
  ./.aitask-scripts/aitask_premise_stale.sh abort-check <task_file> --owner "<email>" --after-revert
  ```

  **When the user gave the explicit "abort" answer at the ownership guard**, append
  `--confirmed-record <record>`, the value remembered with it. Never take it from a
  later line.

  - **Owned route:** `ABORT_OWNED` → continue. `ABORT_CONFIRMED` → continue: the lock
    is still the one the user answered about.
  - **Lockless route:** `ABORT_LOCKLESS` → continue.
  - **Anything else, on either route** (on the owned route also `ABORT_LOCKLESS`: the
    lock this session held is gone, and `ABORT_UNVERIFIABLE`: the lock changed) →
    another session may have the task. **The explicit answer is void from here on:**
    drop the remembered `<record>`, even if a later check could match it. Skip the
    claims clear, the integration scope and the worktree cleanup, and name what was
    kept. Then go to the release step on the owned route, whose own check decides
    about the lock, or to **Inform user** on the lockless route.

- **Clear the file claims:**
  ```bash
  ./.aitask-scripts/aitask_claims.sh clear <task_id> || true
  ```
  This comes after the commit, because that commit names the plan file and records
  its list again. A failure here never stops the abort.

- **Integration abort scope (child tasks):** run the cleanup below only when `integration_abort` is `teardown` **and** `./.aitask-scripts/aitask_integration.sh child-plan <task_id> --approved` prints `NONE` now. **Otherwise** execute `integration-child.md` `## Abort scope`, which decides whether the cleanup runs at all. An earlier `keep` is final, even if the answer is `NONE` by now: this task's branch name may belong to the parent's integration branch.

- **Cleanup worktree/branch if created:**
  If a worktree was created — which happens at the top of **Step 7**, not in
  Step 5 (Step 5 only resolves the branch context):
  ```bash
  wt_rc=0
  wt_out="$(./.aitask-scripts/aitask_task_worktree.sh remove <task_name> --force)" || wt_rc=$?
  printf '%s\n' "$wt_out"
  ```
  Run this unconditionally. The helper resolves the worktree from its
  `git worktree list` record rather than from the conventional path, so a
  worktree that was moved out of `aiwork/<task_name>` is actually removed
  instead of silently missed (t1548). `--force` carries the abort's discard
  intent to `git worktree remove`.

  **Capture the status — do not run it under a bare `|| true`.** The exit status
  is non-zero for anything other than a fully clean teardown, so the procedure
  must not die on it; but `|| true` *alone* also swallows a usage or environment
  failure (exit 2 / 3 — not a repository, `git worktree list` failed), and those
  print **nothing** to stdout. An abort that treated no output as no residue
  would report a clean abort for a cleanup that never ran.

  So before reading the verdict, require a well-formed result: `wt_rc` is `0` or
  `1` **and** `$wt_out` is exactly three lines, the first starting `WORKTREE_`,
  the second `BRANCH_`, the third one of `CLEAN` / `PRESERVED` / `RESIDUE`.

  - **Anything else** (`wt_rc` of 2 or 3, empty output, a malformed shape) →
    **the cleanup did not run.** Report it as a failed cleanup, naming `wt_rc`
    and the helper's stderr, and tell the user the worktree and branch may both
    still exist. Do **not** report a clean abort. The usual cause is running the
    procedure from somewhere other than the repo root — see the prerequisite at
    the top of this file.

  An abort reached **before** the fork (a Step 6 "Abort task", or the Step 7
  ownership-guard abort that precedes the fork) is still a clean no-op: the
  helper prints `WORKTREE_NONE` / `BRANCH_NONE` / `CLEAN`, exits 0, and writes
  nothing to stderr. Nothing is removed and nothing is claimed to have been.

  **With a well-formed result, read the three lines and report what they say —
  do not assume a clean abort.** The last line is the verdict:

  - `CLEAN` — the worktree and branch are gone (or never existed). Report the
    abort normally.
  - `PRESERVED` — the teardown did exactly what it should and deliberately kept
    something. The case that reaches here is `BRANCH_KEPT unmerged_into:<ref>`:
    the branch carries commits that are not in `<ref>`, and the procedure uses
    `git branch -d`, never `-D`, so an abort never destroys them. Tell the user
    calmly: "your commits are still on `aitask/<task_name>`" — and mention
    `git branch -D aitask/<task_name>` only as the way to discard them *if they
    want to*, never as a cleanup step to run.
  - `RESIDUE` — the teardown could not finish. Name each `WORKTREE_KEPT
    <reason> <path>` / `BRANCH_KEPT <reason> <branch>` line with its remedy, and
    do **not** report a clean abort:
    - `stale_record` — the worktree was moved by hand; the record still names
      the old path. Nothing was pruned and the branch was left alone on purpose,
      because that record is what keeps the branch un-deletable while the user's
      work sits in the moved directory. Remedy: `git worktree repair <new path>`
      to re-link it, or `git worktree prune` if it really is abandoned.
    - `locked` — the user locked this worktree. Remedy: `git worktree unlock
      <path>`, then remove what is left by hand (see below).
    - `dirty` — uncommitted changes (only when `--force` was omitted).
    - `main_worktree` — `aitask/<task_name>` is checked out at the repo root.
      Remedy: check out another branch there first.
    - `unsafe_path` — the helper never touches this path, for one of two
      reasons:
      - **Malformed:** the path contains a tab, newline or carriage return,
        printed as `%09`, `%0A` or `%0D`. Remedy: move it somewhere without
        control characters (`git worktree move`), then remove what is left by
        hand (see below). If `git worktree list` does not show it, first find
        out what it is as for `unregistered_checkout`. This task's own worktree
        may enclose it and was then kept too.
      - **Protected:** the path is the repository's git directory or one of
        its ancestors, the `.aitask-data` task-data worktree, or an AgentCrew
        workspace under `.aitask-crews/`. That directory is not this task's
        worktree and must not be moved or deleted. Remedy: run
        `git worktree list` to see what it is. If `aitask/<task_name>` is
        checked out there, switch that checkout back to its own branch
        (`git -C <path> switch <its branch>`), then remove what is left by
        hand (see below).
    - `nested_worktree` — another registered worktree lies inside the named
      worktree, usually an AgentCrew workspace under `<path>/.aitask-crews/`.
      Removing the named worktree would destroy it, so that worktree was kept
      (other cleanup in the same run may still have happened). Remedy:
      - **AgentCrew workspace:** once the crew is terminal, clean it up from
        the enclosing checkout. Crew paths resolve against the current
        directory, so it must run there:
        `(cd <path> && ./ait crew cleanup --crew <id>)`. Then return to the
        primary repository root and remove what is left by hand (see below).
        Never `git worktree move` a crew workspace: crew cleanup finds it only
        at `.aitask-crews/crew-<id>`.
      - **Any other nested checkout:** finish or commit its work, move it out
        with `git worktree move <nested path> <new path>`, then remove what
        is left by hand (see below).
    - `other_worktree` — git has a worktree registered at `aiwork/<task_name>`
      that is not the one resolved for this task: another branch's, or one with a
      detached HEAD. It was not touched. `git worktree list` shows what it is.
      Remedy:
      - **Other work:** leave it alone, or let the user move it out of the way
        with `git worktree move aiwork/<task_name> <new path>`. If another
        worktree lies inside it, handle that one first (see `nested_worktree`).
      - **This task's own checkout with a detached HEAD**, for example in an
        unfinished rebase: finish or abort the rebase, then remove what is left
        by hand (see below).
    - `unregistered_checkout` — the directory `<path>` has a `.git` of its own,
      but git has no worktree registered there. It was not touched. When it lies
      inside this task's own worktree, that worktree was kept too, because
      removing it would delete this directory as well: get this one out first.
      Remedy: find out what it is, starting with the type of its `.git`, without
      opening it: `ls -ld <path>/.git`. The first character decides:
      - **`-`, a regular file:** only now read its first line
        (`head -n 1 <path>/.git`). It has the form `gitdir: <git directory>` and
        names the repository that the checkout belongs to:
        - **This repository's own git directory:** look for the checkout in
          `git worktree list`. Listed at this path: it was registered in the
          meantime, so follow `other_worktree`. Listed at another path that no
          longer exists: it was moved by hand. `git worktree repair <path>`
          links it again, and then the user can move it. Not listed: its
          registration is gone, and these files may be the only copy.
        - **Another repository:** the user moves it from that repository, with
          `git worktree move` there.
      - **`d`, a directory:** a standalone repository. Its commits may exist
        nowhere else. The user moves the whole directory away.
      - **Anything else** (a symlink, a special file, an entry that cannot be
        read, or a file without a `gitdir:` line): do not open or follow it, and
        change nothing. Leave the directory where it is until the user has
        inspected it.

      It is deleted by hand only when the user is sure that nothing in it is
      needed.
    - `symlink_to_checkout` — `aiwork/<task_name>` is only a symlink. The
      checkout it points to is somewhere else, where it belongs. Neither was
      touched. Remedy: once the user confirms that nothing uses the link, remove
      **the link only**, with no `-r` and no trailing slash:
      `[ -L aiwork/<task_name> ] && rm aiwork/<task_name>`. Never move or delete
      the checkout it points to: that is other work, and it may be a protected
      workspace (see `unsafe_path`).

  **After `RESIDUE`, recovery is the user's, never an automatic retry.** Go on to
  the release step below, and report the kept items after it. By the time the user
  acts on them, the task is normally back in the list and nothing holds it between
  a check and a removal: another session can pick it up at any
  moment and start working in that same checkout, and even a non-forced
  `git worktree remove` deletes a checkout that holds only ignored files. So
  **do not retry the teardown, and do not re-run any part of the abort.**
  Report each kept item with its remedy, and tell the user that once they have
  applied it, and are sure the task has not been picked up again, they remove
  what is left by hand (for example `git worktree remove <path>` and
  `git branch -d aitask/<task_name>`).

- **Release the task lock — owned route only, and last.** Reach this step whatever
  happened above: a failed commit or clear, a cleanup that is `CLEAN`, `PRESERVED` or
  `RESIDUE`, one that did not run, or one that the integration scope or the check
  before it skipped. None of them is a reason to keep the lock, and no question is
  asked in between.

  It comes after the cleanup because `remove --force` deletes the checkout. With the
  lock already free, a new claimant could be working in it: Step 7 reuses a usable
  worktree.

  First check ownership once more. Releasing removes the lock by task id, whoever holds
  it, and the same user can take a lock over from another host without forcing it:

  ```bash
  ./.aitask-scripts/aitask_premise_stale.sh abort-check <task_file> --owner "<email>" --after-revert
  ```

  Append `--confirmed-record <record>` again if it is still remembered.

  - `ABORT_OWNED` or `ABORT_CONFIRMED` → execute the **Lock Release Procedure** (see `lock-release.md`) for the task.
  - `ABORT_UNVERIFIABLE:<record>|<detail>` → keep the lock and show the detail. For a
    lock that names no session (taken outside tmux), the answer is also void after any
    other lock was taken or released in the project, so this may still be the user's
    own lock. Name `./.aitask-scripts/aitask_lock_diag.sh` and, once the user has
    confirmed that the lock is theirs, `./.aitask-scripts/aitask_lock.sh --unlock <task_id>`.
  - `ABORT_FOREIGN:<detail>` → keep the lock. Report the new holder.
  - `ABORT_LOCKLESS` → there is nothing to release.
  - `ABORT_UNAVAILABLE:<detail>`, a non-zero exit, or any other output → keep the
    lock. Say that the task may still be locked, and name
    `./.aitask-scripts/aitask_lock_diag.sh` and, once the user has confirmed that the
    lock is theirs, `./.aitask-scripts/aitask_lock.sh --unlock <task_id>`.

  **The lockless route never runs this step.** This session took no lock, so a lock
  that exists now belongs to someone else.

  **Known gaps:** each check and the step after it are separate, so a session that
  takes the task over in between can still be hurt. After the ownership guard, its
  status is overwritten by the revert. After the check before the clear, its claims
  and its uncommitted work in the task's checkout are deleted. After this last
  check, its lock is released.

- **Inform user:**
  "Task t<N> has been reverted to '<status>' and is available for others." When the
  lock was kept, or the check before the clear stopped the cleanup, do **not** say
  that the task is available: say what was kept and why.

- **Show the Stopped banner — last.** Execute the **Workflow End Banner
  Procedure** (see `workflow-end.md`) section `## Stopped` with
  `outcome=aborted`, reason "aborted — reverted to '\<status\>'" (append "commits
  kept on `aitask/<task_name>`" for `PRESERVED`, or "cleanup incomplete: \<kept
  items\>" for `RESIDUE` / a failed cleanup), and next "`/aitask-pick <N>` to
  start it again" (for `RESIDUE`, the remedy named above first). Then end the
  workflow.
