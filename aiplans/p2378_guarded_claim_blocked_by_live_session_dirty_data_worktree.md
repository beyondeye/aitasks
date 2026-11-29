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

## Post-Review Changes

### Change Request 1 (2026-11-29 13:10)
- **Requested by user:** (1) the report dropped a staged rename's source path and derived ownership from the destination alone, so a t2→t3 rename read as t3 with `./ait sync`, which the sweep skips for cross-task renames; (2) the stderr prose went through `info` (`echo -e`), so a literal backslash in a path or in the quoted command was escape-processed.
- **Changes made:** `BLOCKING_FILE:` gained a `<from>` field (rename/copy source, empty otherwise); ownership mirrors the sweep (ownerless destination first, then a rename whose ends do not share one owner → holder `cross_task_rename`, task `-`, advice: commit both ends together with a literal, path-scoped `./ait git commit -- <from> <path>`, or undo with `./ait git mv`); the stderr line uses `printf '%s'`. Protocol docs (header, `--help`) and the Step 4 skill text updated; goldens and remote variants regenerated (one hunk each).
- **Files affected:** `.aitask-scripts/aitask_pick_own.sh`, `.claude/skills/task-workflow/SKILL.md`, the three goldens, the three remote variants, `tests/test_pick_own_expect_status.sh` (cases 9c, 9d; case 9's expected line).
- **Verification:** suite 146/146; mutant `info` → 9d red; mutant without the rename branch → 9c red (5 assertions).

### Change Request 2 (2026-11-29 13:30)
- **Requested by user:** the ownerless-destination branch ran before rename handling, so a staged rename `aitasks/t2_source.md` → `aitasks/unsorted.md` got one-file ownerless advice that committed only the destination and left the source's deletion staged.
- **Changes made:** a rename/copy is judged as a pair first. Only a rename whose two ends share one owning task falls through to the per-task holder logic. Any other rename gets pair advice: commit both ends together, literal and path-scoped, or undo it with `./ait git mv`. The holder is `ownerless` when neither end has an owner and `cross_task_rename` otherwise. The skill wording for `cross_task_rename` is updated, and the goldens and remote variants are regenerated.
- **Files affected:** `.aitask-scripts/aitask_pick_own.sh`, `.claude/skills/task-workflow/SKILL.md`, the three goldens, the three remote variants, `tests/test_pick_own_expect_status.sh` (new case 9e).
- **Verification:** suite 151/151. An old-order mutant turns 9e red: it reports `ownerless`, commits only the destination, and leaves `aitasks/unsorted.md` staged.

### Change Request 3 (2026-11-29 13:45)
- **Requested by user:** the status probe inherited `status.renames=copies`, so a staged copy arrived as a `C` record paired with its source and was advised as a two-path commit, which would also commit the source's own unstaged edits.
- **Changes made:** the probe runs `status --renames` (rename-only detection regardless of configuration). The parser also pairs only `R` records: a `C` record's source record is consumed but never used as `<from>` (defence in depth).
- **Files affected:** `.aitask-scripts/aitask_pick_own.sh`, `tests/test_pick_own_expect_status.sh` (new case 9f).
- **Verification:** suite 156/156. A mutant without `--renames` that pairs `C` records turns 9f red: the copy gets a source path and pair advice.

### Change Request 4 (2026-11-29 16:10)
- **Requested by user:** "do the merge". While verifying the prospective merge commit, `tests/test_sync_auto_commit_scoping.sh` Test 7 failed. It asserted the old ownerless advice text (`./ait git add`), which this task replaced with the path-scoped metadata helper.
- **Verification miss:** the earlier sweep reported every `test_sync*.sh` as passing. That was wrong. The loop read `${PIPESTATUS[0]}` after a variable assignment, so each file showed rc=0 whatever its real exit status. All 17 suites were re-run with real exit codes, and this was the only failure. The same test fails identically on the task branch, so the merge did not cause it.
- **Changes made:** Test 7 now asserts the metadata remedy, `GIT_LITERAL_PATHSPECS=1 ./.aitask-scripts/aitask_metadata_commit.sh aitasks/metadata/stats_config.json`, and that the report contains no pathspec-less `git commit -m`.
- **Files affected:** `tests/test_sync_auto_commit_scoping.sh`.
- **Verification:** 39/39 pass.

### Change Request 5 (2026-11-29 17:00)
- **Requested by user:** keep t2378 to explaining guarded-claim refusals, and move the `ait sync` ownerless-message change into its own follow-up, leaving sync's sweep behaviour out. Before merging:
  1. treat a lock listing that ends in `LOCKS_UNAVAILABLE` as unverified, even when it started with `LOCKS_OK`;
  2. read both git status columns so a rename keeps both paths, and offer recovery only where the command works for the reported state, otherwise naming the paths for a manual review;
  3. fix and re-run `tests/test_premise_check_workflow.sh` for both profiles, keeping the three standalone refusals and checking `BLOCKING_FILE` as a continuation of `STATUS_UNVERIFIED:dirty_worktree`.
  Also update the t1956 handoff if the patch changes what its note describes.
- **Changes made:**
  - `aitask_sync.sh` is restored to main's ownerless message. Its only remaining diff is the behaviour-neutral `_owner_of_path` move. `tests/test_sync_auto_commit_scoping.sh` is restored to main. The message change is now follow-up t2400.
  - `BLOCKING_FILE:` is now `<task>|<state>|<path>|<from>|<holder>|<pid>|<action>`. `<state>` holds both status columns, with `.` for an unchanged column. A rename or copy in either column consumes its source record, and only a rename keeps it as `<from>`.
  - Lock snapshot: the last verdict line decides, and any `LOCKS_UNAVAILABLE` makes it unreadable, so every holder reads `unverified`.
  - Actions: a command is given only for `.M` (`./ait sync`, `--commit-for-task`, or the ownerless helper) and `R.` (the pair commit). Every other state gets `review manually: …` naming its paths. `other`/`unverified` holders always get "wait for that session".
  - The `--help` text documents `BLOCKING_FILE` as indented continuation lines of `STATUS_UNVERIFIED:dirty_worktree`. Its `--expect-status` entry names `./ait sync`.
  - Step 4 skill text is updated, and the goldens and remote variants are regenerated.
  - `tests/test_premise_check_workflow.sh`: the token scan stops at the next token before matching. The sync-classifier line pins `./ait sync`. New checks assert `BLOCKING_FILE` is documented under `STATUS_UNVERIFIED` as a continuation of `dirty_worktree`, has no top-level Step 4 branch, and is handled inside the `dirty_worktree` reason.
  - `tests/test_pick_own_expect_status.sh` gets new cases: 9g (degraded lock listing), 9h (worktree rename ` R`), 9i (staged deletion). 9f now asserts manual review for the copy (`A.`) and its source (`MM`). 9b now runs all three ownerless command forms on an unstaged edit.
- **Verification:**
  - `test_pick_own_expect_status.sh` 177/177. Mutants: dropping the `LOCKS_UNAVAILABLE` handling fails 9g; reading only the first column fails 9h (3 checks); offering commands for every state fails 9c, 9e, 9f and 9i (9 checks).
  - `test_premise_check_workflow.sh` 215/215 (default and fast).
  - Render tests, skill verify, `test_task_push.sh`, all 12 `test_sync*.sh`, and the metadata-commit and staged-entry suites pass, each judged by its real exit status.
  - Shellcheck counts equal main's.

### Change Request 6 (2026-11-29 17:40)
- **Requested by user:**
  1. (blocking) the `R.` command committed both paths from the working tree, so a source path recreated after staging the rename (hidden from the `-uno` probe) had its unrelated bytes committed instead of the deletion.
  2. (blocking) the per-file ownerless hint still appended `./ait sync --commit-unowned`, a bulk commit of every ownerless file.
  3. (follow-up) an unreadable lock listing told the user to "wait for that session" although no session was established.
  4. (follow-up) the claim and sync reports keep two percent encoders.
- **Changes made:**
  1. `R.` gets a command only when the source path is absent (`_blocking_path_present`, data-worktree aware). Otherwise it gets manual review. The command itself starts with `test ! -e <from> && test ! -L <from> &&`, so it re-checks when it runs.
  2. `ait_ownerless_recovery_hint` is strictly one file: the `--commit-unowned` alternative is removed.
  3. An unreadable listing gets its own message: the holder is unknown, retry the claim, or run `aitask_lock_diag.sh`. A verified-unknown holder says that a session may still hold the file. `other` keeps "wait for that session".
  4. Deferred to t2400 by an advisory note (note `2026-11-29T16:41:33Z.2b534e27be8b78306a7a32ec`), because it touches `aitask_sync.sh`.
- **Files affected:** `.aitask-scripts/aitask_pick_own.sh`, `.aitask-scripts/lib/task_utils.sh`, `tests/test_pick_own_expect_status.sh` (new 9j, extended 9b and 9g).
- **Verification:**
  - Suite 187/187. Each fix has a mutant that fails its own checks: without the report-time presence check, 9j fails twice; without the execution-time guard, 9j's run-later check fails; with `--commit-unowned` restored, 9b fails three times.
  - The full set of 18 suites passes, judged by real exit status. Skill verify is clean, and shellcheck counts equal main's.

### Change Request 7 (2026-11-29 18:10)
- **Requested by user:** the `R.` command still used a path-scoped commit, which takes working-tree bytes. Running the printed command in two branch-mode fixtures committed a destination edited after the report. It also committed a source recreated after the report outside the linked trees, because the shell guard checked the main checkout while `./ait git commit` wrote the task-data worktree. Requested fix: report both paths and give manual-review guidance for `R.`.
- **Changes made:** the `R.` pair command, its `test ! -e` guard and `_blocking_path_present` are removed. Every rename now gets `review manually: …` naming both ends. Only `.M` keeps a command. The header comment records why no one-shot rename command is safe.
- **Files affected:** `.aitask-scripts/aitask_pick_own.sh`, `tests/test_pick_own_expect_status.sh` (9c, 9e and 9j assert manual review naming both ends and no `git commit`).
- **Verification:**
  - Suite 185/185. Putting the pair command back fails 9c, 9e and 9j (6 checks). All 18 suites pass, judged by real exit status. Skill verify is clean, and the shellcheck count equals main's.
  - The `sync.md` documentation review came back `rekeyed`: the doc guide gained rules on how-tos repeating skill steps and on repo-only scripts. A fresh round under the new key found no new finding: the page is a reference page and names no repo-only script. The two older findings are unchanged.

## Final Implementation Notes
- **Actual work done:** The guarded claim (`aitask_pick_own.sh --expect-status`) keeps its refusal, `STATUS_UNVERIFIED:dirty_worktree` with the lock released. After it, `_report_blocking_files` prints continuation lines `BLOCKING_FILE:<task>|<state>|<path>|<from>|<holder>|<pid>|<action>` (at most 20, then `BLOCKING_FILE_MORE:`; `BLOCKING_FILE_UNKNOWN:` when the listing fails), plus stderr prose printed with `printf '%s'`. In detail:
  - `<state>` is both git status columns, with `.` for an unchanged column. The probe runs `status --renames --no-optional-locks -uno`, and a rename or copy in either column consumes its source record, which only a rename keeps as `<from>`.
  - Holders follow the sync sweep's rule that nothing is named without proof (`self | other | none | ownerless | cross_task_rename | unverified`). "Me" is the configured userconfig email. A lock listing containing `LOCKS_UNAVAILABLE` is unreadable.
  - A recovery command is offered only for `.M`: `./ait sync`, `./ait sync --commit-for-task <id>`, or the per-file ownerless helper `ait_ownerless_recovery_hint` in `lib/task_utils.sh` (path-scoped, `%q`-quoted, `GIT_LITERAL_PATHSPECS=1`, no bulk alternative). Every other state, every rename included, gets `review manually: …` naming its paths. An unreadable lock listing, a holder that could not be verified, and another user's session each get their own message.
  - Other changes:
    - `_owner_of_path` moved into `lib/task_utils.sh`, a behaviour-neutral move; `aitask_sync.sh` is otherwise unchanged.
    - The sync warning prints once per claim attempt (opt-in `TASK_SYNC_WARN_DEDUPE`).
    - The `dirty_worktree` hint and the `--expect-status` help name `./ait sync`.
    - The Step 4 skill text documents the continuation lines; goldens and remote variants are regenerated.
    - The `sync.md` examples are updated.
    - `test_task_push.sh` and `test_premise_check_workflow.sh` assertions follow the new text.
- **Deviations from plan:** The scope moved over seven review rounds (Change Requests 1–7):
  - `BLOCKING_FILE` gained `<state>` and `<from>`.
  - Recovery commands were cut back to the one verified state.
  - The `ait sync` ownerless-message change was split out to t2400 at the user's request.
- **Issues encountered:**
  - The worktree's `website/` lacks `node_modules`, so `check_links.py` ran with a temporary link to the main checkout's.
  - The first commit check refused because `--mark-presented` had been skipped.
  - One test once `eval`'d a whole `&&` chain.
  - A suite sweep read `${PIPESTATUS[0]}` after an assignment and reported false passes. All suites were re-run with real exit codes, which surfaced the `test_sync_auto_commit_scoping.sh` pin (Change Request 4).
  - The doc guide changed mid-task (`rekeyed`), which needed a fresh review round.
- **Key decisions:**
  - Diagnostics only; making the claim succeed past unrelated edits stays with t1956.
  - Work was done in an isolated worktree, because the shared checkout carries another session's (t2370's) uncommitted hunks in eight of the touched files.
  - No one-shot rename command: a path-scoped commit takes working-tree bytes, and a guard run from the main checkout cannot see the task-data worktree.
- **Documentation review:** `website/content/docs/commands/sync.md` (intermediate, reference) was reviewed under the current guide: level=findings:1, prose=findings:1, reader=not-run(not-beginner), claims=ok against `lib/task_utils.sh`. Both findings predate this task and are left as they are: the status-line protocol tables and exit-codes section on an intermediate page, and the em dash used as the default connector.
- **Upstream defects identified:**
  - `.aitask-scripts/aitask_task_commit.sh:80 — paths are passed to git as ordinary (glob) pathspecs, so a path containing '*', '?' or '[' also matches siblings; callers must set GIT_LITERAL_PATHSPECS=1 (aitask_metadata_commit.sh:106-178 has the same shape)` (follow-up t2399 created)
