---
Task: t2378_guarded_claim_blocked_by_live_session_dirty_data_worktree.md
Worktree: aiwork/t2378_guarded_claim_blocked_by_live_session_dirty_data_worktree
Branch: aitask/t2378_guarded_claim_blocked_by_live_session_dirty_data_worktree
Base branch: main
Output branch: main
---

# t2378 — Explain a guarded claim blocked by other sessions' edits

## Context

`aitask_pick_own.sh --expect-status Ready` (the claim used while a premise answer
is pending) re-syncs the task data under the lock and refuses when the sync fails
(`STATUS_UNVERIFIED:dirty_worktree`). When the cause is another live session's
uncommitted edits in the shared task-data checkout, the refusal says nothing
useful. Its hint points at `ait syncer`, which shows no problem. It does not say
which files block the claim or who holds them. The warning is also printed twice,
because `main()`'s `sync_remote` and `verify_expected_status` each call
`task_sync`.

**Scope (user decision, 2026-11-29): this task keeps the existing guarded
refusal unchanged.** It only makes the refusal explain itself and prints the
warning once. Letting the claim succeed past unrelated edits stays with t1956
(the pick-time pull recovery).

## Landing (user decision)

The work is implemented, tested and committed in an isolated worktree,
`aiwork/<task_name>`, on `aitask/<task_name>`. The shared checkout's
`lib/task_utils.sh` and `task-workflow/SKILL.md` carry another session's
uncommitted hunks, and the Step 9 merge helper refuses a dirty tree. **Step 9
stops before the merge; the user merges the branch.**

- The `fast` profile sets `create_worktree: false`, so this session takes Step 5's
  **If Yes** branch with base `main`. The plan is externalized **without
  `--profile`**, using `--base-branch-file <scratch: main> --worktree aiwork/<task_name>`,
  and the same `<branch-flags>` are reused at Step 8. The saved header must then
  read `Worktree:` / `Branch: aitask/<task_name>` / `Base branch: main` /
  `Output branch: main`.
- After the Step 7 fork, and before the first edit, check that
  `git -C aiwork/<task_name> symbolic-ref HEAD` is `refs/heads/aitask/<task_name>`
  and that `aitask_task_worktree.sh resolve <task_name>` reports `USABLE`.

## Behavior

On the guarded path, when the under-lock sync fails with
`TASK_SYNC_REASON=dirty_worktree`, the refusal is still
`STATUS_UNVERIFIED:dirty_worktree` with the lock released. It is now followed by
one continuation line per blocking file:

```
STATUS_UNVERIFIED:dirty_worktree
BLOCKING_FILE:<task>|<path>|<holder>|<pid>|<action>
```

- **Blocking files:** the tracked files with uncommitted changes in the task-data
  checkout. They come from
  `_ait_data_git --no-optional-locks status --porcelain=v1 -z --untracked-files=no`,
  which is read-only and never refreshes the index. Untracked files do not block
  the rebase and are not listed. The list is capped at 20 lines, followed by
  `BLOCKING_FILE_MORE:<n>`.
- **`<task>`:** the owning task id derived from the path, or `-` when there is
  none. This uses `_owner_of_path`, **moved** from `aitask_sync.sh` into
  `lib/task_utils.sh` with no change. `aitask_sync.sh` sources that lib, so there
  is still one implementation.
- **`<holder>`**, from one `aitask_lock.sh --list --batch` snapshot. A holder is
  named only when it can be verified. "Me" is the **configured** email
  (`get_user_email`, i.e. userconfig), which is what `./ait sync --commit-for-task`
  authorizes against (`aitask_sync.sh` `_self_email`). The claim's `--email` is
  **not** used:
  - `self`: the lock is on this host, its email is non-empty and equals the
    configured email (also non-empty), and `lock_holder_liveness` says `alive`;
  - `other`: on this host, both emails non-empty and different, `alive`;
  - `none`: the file has an owning task, and there is either no lock or a lock
    whose holder is `dead`;
  - `ownerless`: the path has no derivable owning task;
  - `unverified`: anything else (another host, `unknown` liveness, a missing
    lock or configured email, or an unreadable lock snapshot). An unreadable
    snapshot never yields `none`.

  This is the vocabulary of `aitask_sync.sh`'s `_holder_class`, with the same
  "unverified unless proven" rule.
- **`<action>`:** the recovery command that applies. It matches what the sweep
  would actually do:
  - `self`: `./ait sync --commit-for-task <task>` (or finish or answer that
    session). It is offered **only** here, where the configured email equals the
    verified holder's, so the command's own authorization will accept it;
  - `other` / `unverified`: `wait for that session to commit, then retry`;
  - `none`: `./ait sync`. The sweep commits an owned file whose lock is free or
    dead;
  - `ownerless`: the sweep **skips** these. The action is a path-specific,
    **path-scoped** remedy from a new shared helper,
    `ait_ownerless_recovery_hint <path>` in `lib/task_utils.sh`. Every
    interpolated value is shell-quoted with `printf '%q'`, so a path or message
    with spaces or quotes stays one argument. **Every suggested command is
    prefixed with `GIT_LITERAL_PATHSPECS=1`**, so git matches the path
    literally: shell quoting alone still lets git expand `*`, `?` and `[`
    (reproduced: a quoted `a*b` also selected `axb`). The variable reaches every
    git call the helpers make. Neither helper nor `task_utils.sh` relies on
    pathspec magic (checked with grep for `:(`), and in scratch the env made
    `commit -- 'a*b'` take only that file. A `:(literal)` prefix is not used,
    because the helpers' `aitasks/` scope check would reject it.
    - under `aitasks/metadata/`:
      `GIT_LITERAL_PATHSPECS=1 ./.aitask-scripts/aitask_metadata_commit.sh <path>`;
    - elsewhere under `aitasks/` or `aiplans/`:
      `GIT_LITERAL_PATHSPECS=1 ./.aitask-scripts/aitask_task_commit.sh -m <ait_metadata_commit_message> <path>`.
      This is the path-scoped helper CLAUDE.md prescribes. It replaces today's
      `./ait git add '<path>' && ./ait git commit -m …`, whose pathspec-less
      commit takes the **whole shared index**, including another session's
      staged changes;
    - any other path (outside both trees):
      `GIT_LITERAL_PATHSPECS=1 ./ait git add -- <path> && GIT_LITERAL_PATHSPECS=1 ./ait git commit -m <msg> -- <path>`.
      The trailing pathspec scopes the commit to that path.
    - followed by "(or re-run `./ait sync` with `--commit-unowned`)".
    `aitask_sync.sh` L1181 builds its `ownerless` message from the same helper,
    so the unscoped advice is corrected there too, and the two cannot drift. No
    test asserts the old text (checked with grep).
- `<path>` and `<action>` are percent-encoded (`%25 %7C %0A %0D`), the same
  convention as `DEFERRED_FILE:`. `<pid>` is `-` when there is no lock.
- The same facts also go to stderr as one prose line per file, for a human
  reading the terminal.
- A failure while building the report never changes the refusal. The status line
  and the lock release come first. If the dirty listing fails, the output is
  `BLOCKING_FILE_UNKNOWN:<reason>`.

**Warning printed once:** `_task_sync_warn` routes its `warn` calls through
`_task_sync_emit_warning`. When the opt-in global `TASK_SYNC_WARN_DEDUPE=1` is
set, a message byte-identical to the last one emitted in this process is skipped.
`aitask_pick_own.sh` sets it in `main()`. The default is off, so other callers
and `tests/test_task_push.sh` (which calls `task_sync` repeatedly in one process)
are unchanged.

**Hint that applies:** `_task_push_reason_hint dirty_worktree` no longer says
`ait syncer`. It says: "the data worktree has uncommitted edits (often other live
sessions' task files) blocking the rebase; './ait sync' commits the ones no live
session holds and names the holder of each one it leaves".

## Implementation steps (inside `aiwork/<task_name>`)

1. `lib/task_utils.sh`: move `_owner_of_path` here (deleting it from
   `aitask_sync.sh`); add `ait_ownerless_recovery_hint` and switch
   `aitask_sync.sh`'s ownerless `_protect` message to use it (the corrected,
   path-scoped advice); add `_task_sync_emit_warning` and the dedupe; change the
   `dirty_worktree` hint text.
2. `aitask_pick_own.sh`: add `_report_blocking_files <email>`, called from
   `verify_expected_status`'s refusal arm only when the reason is
   `dirty_worktree`, after `_release_claim_lock` and the status line. Document
   `BLOCKING_FILE:` / `BLOCKING_FILE_MORE:` / `BLOCKING_FILE_UNKNOWN:` in the
   header protocol block and in `--help`. Set `TASK_SYNC_WARN_DEDUPE=1`.
3. `.claude/skills/task-workflow/SKILL.md`, Step 4 `STATUS_UNVERIFIED:<reason>`
   branch: add a `dirty_worktree` bullet. "Other sessions' uncommitted edits in
   the task data checkout block the re-sync, so t\<N\>'s status could not be
   confirmed. Nothing has been claimed." Then list each `BLOCKING_FILE:` line,
   decoded: the file, its task, its holder and the command. Options stay
   "Retry" / "Pick a different task". In the generic classifier text, replace
   "`ait syncer` reconciles a stuck sync" with "`./ait sync` reconciles the task
   data". Re-render the tracked remote variants
   (`aitask_skill_rerender.sh`), regenerate
   `tests/golden/procs/task-workflow/SKILL-{default,fast,remote}.md`, and check
   that each diff carries only this hunk.
4. `website/content/docs/commands/sync.md`: update the two quoted warning examples
   (~L251, ~L293) to the new hint, then run `python3 check_links.py --build`.
5. **One regression test** in `tests/test_pick_own_expect_status.sh` (legacy
   fixture: clone A is the shared task-data checkout). Add a tracked
   `aitasks/t2_other.md` to `new_fixture`; the existing cases only read t1.
   - **Session 2** holds t2: it takes t2's lock as `a@test.com` with
     `AIT_AGENT_PID` set to a live background `sleep` (killed in cleanup), and
     leaves an unstaged edit to t2. The fixture's
     `aitasks/metadata/userconfig.yaml` sets `email: a@test.com`, so the
     configured email matches the holder.
   - **Session 1** runs `aitask_pick_own.sh 1 --email a@test.com --expect-status Ready`.
     Capture stdout and stderr separately.
   - Assert:
     - `assert_refused` (exit 1, `STATUS_UNVERIFIED:dirty_worktree`, never
       `OWNED`, contributor list unchanged, no claim commit, t1's lock released);
     - exactly one `BLOCKING_FILE:` line, for t2, with holder `self`, the
       `sleep` pid, and action `./ait sync --commit-for-task 2`;
     - stderr has exactly **one** `task data sync failed` line, naming
       `./ait sync` and not `ait syncer`;
     - t2 is byte-identical and still unstaged, and t2's lock is still held by
       the live pid.
   - In the same test file, a small direct check of `ait_ownerless_recovery_hint`
     (sourcing the lib) for three paths: one under `aitasks/metadata/`, one plain
     `aitasks/` path containing a space **and a `*`** (e.g. `aitasks/odd *x.md`,
     with a sibling `aitasks/odd yx.md` that a glob would also match), and one
     outside both trees. Assert that every emitted command carries the path as
     a pathspec or helper argument and starts with `GIT_LITERAL_PATHSPECS=1`,
     and that `eval`-splitting the `%q` output yields the path as one argument.
     Then **execute** the emitted command for the `*` path in the fixture, with
     both files dirty, and assert that the resulting commit
     (`git show --name-only HEAD`) contains only that file, while the sibling
     stays dirty and uncommitted.

### Post-phase (risk mitigations)

6. **`selective_staging_audit` (inline).** In the worktree,
   `git diff main...HEAD` must touch only the files from steps 1–5. The shared
   checkout's `git diff` for `lib/task_utils.sh` and `task-workflow/SKILL.md`
   must be byte-identical to a snapshot taken before Step 7 (it was never
   written). Commit:
   `bug: Name the blocking files, holders and recovery when a guarded claim is refused (t2378)`.
7. **Note t1956** (`./ait note 1956 --from 2378`): the refusal now reports
   `BLOCKING_FILE:` lines, `_owner_of_path` moved into `task_utils.sh`, and the
   `dirty_worktree` hint changed. Making the claim succeed past unrelated edits
   remains theirs.

## Verification

- `bash tests/test_pick_own_expect_status.sh`: green. **Red proof:** the same case
  run against a scratch mirror of the pre-fix scripts (`SRC=`) fails on the
  `BLOCKING_FILE:` line and on the warning count.
- `bash tests/test_sync_*.sh` (the `_owner_of_path` move and the ownerless-message
  helper) and
  `bash tests/test_task_push.sh` (hint text and dedupe off by default).
- `bash tests/test_skill_render_task_workflow.sh`;
  `./.aitask-scripts/aitask_skill_verify.sh`.
- `shellcheck .aitask-scripts/aitask_pick_own.sh .aitask-scripts/lib/task_utils.sh .aitask-scripts/aitask_sync.sh`.
- `cd website && python3 check_links.py --build`.
- Step 9: review commit and `review_approved`, then **stop before the merge**.

## Risk

### Code-health risk: medium
- The shared files carry another session's uncommitted hunks · severity: medium ·
  → mitigation: isolated worktree + inline post-phase selective_staging_audit
- Moving `_owner_of_path` touches `aitask_sync.sh` · severity: low · → mitigation:
  the move is unchanged code; the sync suites run
- The changed hint is shared by push and sync warnings · severity: low · →
  mitigation: grep `tests/` for the old text; the suites above

### Goal-achievement risk: low
- The claim is still refused while other sessions hold edits (by design); only the
  message changes · severity: low · → mitigation: stated scope; note to t1956

### Planned mitigations
- selective_staging_audit · timing: inline post-phase · inline_risk: low · added_complexity: low
