---
Task: t2642_worktree_remove_deletes_unrelated_worktree.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2642: `remove` must not delete another checkout at `aiwork/<task_name>`

## Context

`aitask_task_worktree.sh remove <task_name>` without `--branch` handles two directories: the worktree git has registered for `aitask/<task_name>`, and the directory `aiwork/<task_name>`. The second one (the "fallback" below) exists to clean up an unregistered leftover directory. But the code adds it without asking what is there, so somebody else's checkout is removed too.

I reproduced the first five cases in scratch repositories. Each reported `WORKTREE_REMOVED` and exit 0:

| What sits at `aiwork/tA` | Flags | Lost |
|---|---|---|
| clean worktree on `feat/x` | none | the worktree and its ignored files |
| worktree on `feat/x` with uncommitted edits | `--force` | the edits |
| **locked** worktree on `feat/x` | `--force` | the worktree (`rm -rf`) |
| detached worktree with its own commit | none | the only reference to the commit |
| symlink to a worktree on `feat/x` elsewhere | `--force` | that worktree |
| worktree moved there by hand, or a checkout of another repository | `--force` | all of it (from reading the code: git declines, then `rm -rf` runs) |

The last row is not in this repository's worktree listing, so a check of the listing alone would miss it. The same goes for a worktree registered after the listing was read.

Two routes run this command without `--branch`: task abort (always with `--force`), and the merge broker's `cleanup` for merges in the main checkout.

Outcome: a checkout that is not this task's is not removed, and it is reported with a reason that leads to the right remedy. An ordinary leftover directory is still removed.

## Behaviour

Two guards apply to the fallback only:

1. **Listing guard.** Git has a worktree registered there that is not the one resolved for this task.
2. **Local guard, immediately before the `rm -rf`.** The directory's own `.git` suggests a checkout.

A kept fallback prints `WORKTREE_KEPT <reason> <path>`, then `BRANCH_KEPT skipped …` or `BRANCH_NONE`, then `RESIDUE` (exit 1). This follows the existing `nested_worktree` case. The merge broker already passes new reasons through, so it needs no code change.

| Reason | Meaning | Remedy |
|---|---|---|
| `other_worktree` | a real directory, registered to another branch or detached | the user moves it with `git worktree move` |
| `unregistered_checkout` | a real directory with its own `.git`, not in the listing | identify the type of its `.git` first, then act on what it is (step 4) |
| `symlink_to_checkout` | `aiwork/<task_name>` is only a link; the checkout is elsewhere | remove **the link only**; never move or delete what it points to |
| `unsafe_path` (existing) | the directory is really inside a protected place (`aiwork` itself links there) | existing guidance: never move or delete it |

- **The task branch stays whenever the result is not clean.** A resumed merge needs that branch.
- **The task's own worktree elsewhere is still removed** in the same run. If that one is kept as `dirty`, `dirty` is the reason reported, because it is the user's own work.
- **Detached worktrees are kept too.** The task text says "registered for another branch", but a detached worktree can hold commits that nothing else references.

### What this gives up

- A finished task merged in the main checkout is not archived while another checkout or link sits at `aiwork/<task_name>`. The user applies the remedy and chooses "Retry cleanup".
- A leftover that still has a `.git` file pointing to a deleted registration is now kept. It cannot be told apart from a moved worktree without following the pointer.
- Aborting a task whose own worktree is in the middle of a rebase (git lists it as detached) keeps that worktree and says so.
- If the task branch is checked out in two worktrees at once, which needs `git worktree add --force`, only the first is removed.
- **The race is narrowed, not closed.** A checkout created between the local guard and the `rm -rf`, or one whose `.git` is not written yet, can still be lost. The script header will say so. There is no registry lock and no second full listing.

## Files to change

- `.aitask-scripts/aitask_task_worktree.sh`
- `tests/test_task_worktree_helper.sh`
- `tests/test_merge_lock_broker.sh`
- `.claude/skills/task-workflow/task-abort.md`
- `.claude/skills/task-workflow/merge-broker.md`
- `tests/golden/procs/task-workflow/merge-broker-default.md`
- `.claude/skills/task-workflow-remote-/task-abort.md`
- `.claude/skills/task-workflow-remote-/merge-broker.md`
- `.agents/skills/task-workflow-remote-codex-/task-abort.md`
- `.agents/skills/task-workflow-remote-codex-/merge-broker.md`
- `.opencode/skills/task-workflow-remote-/task-abort.md`
- `.opencode/skills/task-workflow-remote-/merge-broker.md`

## Implementation

1. **Three small functions** in `.aitask-scripts/aitask_task_worktree.sh`, next to `has_nested_registration`:

   ```bash
   # holds_other_worktree <dir> - 0 when git has a worktree registered at <dir>
   # that is not the one resolved for this task ($REC_PATH). Uses the listing
   # classify_record read. Compared canonically too, so a symlink to such a
   # worktree counts. A symlink to $REC_PATH does not.
   holds_other_worktree() {
       local d="${1%/}" cdir r cr
       cdir="$(ait_canon_path "$d" 2>/dev/null)" || cdir=""
       for r in "${ALL_REC_PATHS[@]}"; do
           [[ "$r" == "$REC_PATH" ]] && continue
           [[ "$r" == "$d" ]] && return 0
           [[ -n "$cdir" && -d "$r" ]] || continue
           cr="$(ait_canon_path "$r" 2>/dev/null)" || continue
           [[ "$cr" == "$cdir" ]] && return 0
       done
       return 1
   }

   # suggests_checkout <dir> - 0 when <dir>/.git suggests a checkout. Only the
   # text of a regular `.git` file is read, and the pointer is never followed.
   # One text is no checkout: a pointer to this repository's own git dir, which a
   # linked worktree never has. Anything else, or unreadable, counts as a checkout.
   suggests_checkout() {
       local dotgit="$1/.git" line=""
       [[ -e "$dotgit" || -L "$dotgit" ]] || return 1
       [[ -f "$dotgit" && ! -L "$dotgit" ]] || return 0
       { IFS= read -r line < "$dotgit"; } 2>/dev/null || [[ -n "$line" ]] || return 0
       [[ "$line" != "gitdir: $GIT_COMMON_DIR" && "$line" != "gitdir: $GIT_COMMON_DIR_CANON" ]]
   }

   # fallback_reason <dir> <reason> - the reason to report for a kept fallback.
   fallback_reason() {
       if [[ -L "$1" ]]; then printf 'symlink_to_checkout'
       elif is_protected_path "$1"; then printf 'unsafe_path'
       else printf '%s' "$2"; fi
   }
   ```

2. **`cmd_remove` candidate loop.** "Fallback" means `"$target" != "$REC_PATH"`.
   - First thing in the loop: a fallback for which `holds_other_worktree` is true is kept (`other_worktree` through `fallback_reason`).
   - A fallback is **no longer passed to `git worktree remove`**. After the listing guard, that call could only succeed on a worktree registered since the listing, which must not be removed. This leaves `rm -rf` as the only destructive operation on a fallback.
   - Without `--force`: an existing fallback is still kept. The reason is `unregistered_checkout` when `suggests_checkout` is true, else `dirty` as today.
   - With `--force`: `suggests_checkout` runs directly before the fallback's `rm -rf "$target"`, after the existing protected-path checks. If it is true, the directory is kept.
   - The new reasons never overwrite one already recorded for the task's own worktree.
   - Nothing changes for the registered worktree (`$REC_PATH`).

3. **Script header**: the new reasons, one safety-contract line for the two guards, the remaining race window, and a corrected `--branch` note (it gives the old unguarded fallback as its reason).

4. **`task-abort.md`**, `RESIDUE` list: one entry per new reason.
   - `other_worktree`: not this task's worktree, and not touched. `git worktree list` shows what it is. Leave other work alone, or let the user move it with `git worktree move`. If another worktree lies inside it, follow `nested_worktree` first. If it is this task's own checkout in an unfinished rebase, finish or abort the rebase.
   - `unregistered_checkout`: look at the type of its `.git` first, without opening it: `ls -ld aiwork/<task_name>/.git`. The first character decides:
     - **`-`, a regular file:** only now read its one line (`head -n 1`). `gitdir: <path>` names the repository it belongs to.
       - A path under this repository's own git directory: check `git worktree list`. Listed at this path: it was registered in the meantime, so follow `other_worktree`. Listed at another path that no longer exists: it was moved by hand, so `git worktree repair aiwork/<task_name>` links it again and the user can then move it. Not listed: its registration is gone, and these files may be the only copy.
       - A path in another repository: the user moves it from that repository, with `git worktree move` there.
     - **`d`, a directory:** a standalone repository. Its commits may exist nowhere else. The user moves the whole directory away.
     - **Anything else** (a symlink, a special file, an unreadable entry, or a file without a `gitdir:` line): do not open or follow it. Change nothing, and leave the directory in place until the user has inspected it.

     Delete it by hand only when the user is sure that nothing in it is needed.
   - `symlink_to_checkout`: confirm with `[ -L aiwork/<task_name> ]` that it is a link and that nobody uses it, then `rm aiwork/<task_name>`, **without `-r` and without a trailing slash**. That removes only the link, and it refuses a real directory. Never move or delete the destination: it is where it belongs, and it may be a protected workspace.
   - The `unsafe_path` entry stays as it is.

5. **`merge-broker.md`**, section `cleanup / CLEANED_PARTIAL`: for these three reasons, follow the matching entry in the `RESIDUE` list of `task-abort.md`, then choose "Retry cleanup" instead of removing the rest by hand. It repeats one rule in place: for `symlink_to_checkout`, remove only the link. If the new file reference changes which files other skills render, I will name the procedure without the file name.

6. **Generated files**: regenerate `merge-broker-default.md` with `lib/skill_template.py`, and the six `remote` files with `aitask_skill_render.sh aitask-pickrem --profile remote --agent <claude|codex|opencode>`. Then check that the diff contains only the new text. Other sessions have uncommitted skill edits in this checkout, so I commit by path only.

7. **Tests** in `tests/test_task_worktree_helper.sh`, new Case 25. Each one checks output, exit status and what is left on disk. Assertion labels carry `[data]` (does the checkout survive?) or `[report]` (reason, verdict, exit status), so the controls below can be read per assertion.
   - *Registered, kept:* another branch's worktree that is clean with an ignored file (with and without `--force`), has uncommitted edits (`--force`), or is locked (`--force`, still locked afterwards); a detached worktree with its own commit.
   - *Not in the listing, kept as `unregistered_checkout`:* a worktree moved there by hand with uncommitted edits, a linked worktree of a second repository, a standalone clone. All with `--force`, and the moved one also without.
   - *Registered after the listing:* a `git` wrapper on `PATH` adds a clean worktree right after the real `worktree list` call. It must survive with and without `--force`.
   - *Symlink:* reported as `symlink_to_checkout`. After the documented `rm`, the destination is unchanged and a second run is `CLEAN`.
   - *Protected:* `aiwork` linked to `.aitask-crews` with a registered crew worktree gives `unsafe_path`.
   - *Own worktree elsewhere plus another at `aiwork/tA`:* own one removed, other kept, branch kept; after `git worktree move`, a second run is `CLEAN`. With uncommitted edits in the own one, the reason is `dirty` with the own path.
   - *Still removed:* a leftover without `.git` next to an own moved worktree, and a leftover symlink to the own moved worktree. Cases 15, 17 and 22 stay unchanged.

   In `tests/test_merge_lock_broker.sh`, extend Case 10 for `other_worktree` and `symlink_to_checkout`: `cleanup` answers `CLEANED_PARTIAL:WORKTREE_KEPT=<reason>,BRANCH_KEPT=skipped` and keeps the reservation. After the remedy, a retry answers `CLEANED`.

8. **Step 9 (Post-Implementation)** of the task workflow: gates, archival and push. The work is on the current branch, so there is nothing to merge.

## Verification

- `bash tests/test_task_worktree_helper.sh`
- **Three controls**, each in a scratch copy, compared per assertion with the table below. A result that differs from the table is investigated, not accepted.
  - **Pre-fix:** the committed helper.
  - **No local guard:** the new helper with `suggests_checkout` always false.
  - **Git call restored:** the new helper, but a fallback is passed to `git worktree remove` again.

  "Deleted" means that a `[data]` assertion fails, so the fix prevents a loss. "Reason only" means that the directory already survives and only the `[report]` assertion on the reason fails.

  | Fixture at `aiwork/tA` | Flags | Pre-fix | No local guard | Git call restored |
  |---|---|---|---|---|
  | other branch, clean | none and `--force` | deleted | passes | passes |
  | other branch, edits / locked | `--force` | deleted | passes | passes |
  | detached, own commit | none | deleted | passes | passes |
  | symlink to another worktree | `--force` | deleted (destination) | passes | passes |
  | `aiwork` linked to `.aitask-crews` | `--force` | deleted | passes | passes |
  | moved by hand, with edits | `--force` | deleted | deleted | passes |
  | moved by hand, with edits | none | **reason only** (`dirty`) | **reason only** (`dirty`) | passes |
  | second repository's worktree / clone | `--force` | deleted | deleted | passes |
  | registered after the listing | `--force` | deleted | deleted | deleted |
  | registered after the listing | none | deleted | **reason only** (`dirty`) | deleted |
  | own worktree elsewhere + other branch | none | deleted, and the task branch too | passes | passes |
  | own **dirty** elsewhere + other branch | none | deleted, while the report already passes | passes | passes |
  | leftovers that are still removed | `--force` | passes | passes | passes |

  The table comes from reading the code, except for the first five cases of the Context table, which I ran, and the non-forced moved checkout, which was reproduced in review.
- `bash tests/test_merge_lock_broker.sh`, `bash tests/test_integration_resolver.sh`, `bash tests/test_claims_workflow.sh`
- `bash tests/test_skill_render_task_workflow.sh`, `bash tests/test_merge_broker_rendered_verdicts.sh`, `bash tests/test_guard_contract_doc_drift.sh`, `./.aitask-scripts/aitask_skill_verify.sh`
- `shellcheck .aitask-scripts/aitask_task_worktree.sh`: no new findings

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.

## Post-Review Changes

### Change Request 1 (2026-12-28 12:17)
- **Requested by user:** three findings, each reproduced first and each valid.
  1. The task's own worktree can enclose the conventional path. With the task worktree at `aiwork`, `remove tA --force` deleted an independent clone at `aiwork/tA`.
  2. A symlink at the conventional path, pointing to a clone with a registered worktree in it, was reported as `nested_worktree`, whose remedy moves a checkout. Only the link is in the way.
  3. A clone inside a protected place was reported as `unsafe_path` without `--force` and as `unknown` with it. A symlink to such a clone lost `symlink_to_checkout` under `--force`.
- **Changes made:**
  1. `has_nested_registration` takes an optional extra path, checked by the same containment loop and kept apart from git's listing. `cmd_remove` passes the conventional directory's real location when `suggests_checkout` is true for it and it is not registered. The result is `unregistered_checkout` with the path of the inner checkout, and the task's worktree is kept. This also applies without `--force` (an ignored clone was deleted there too) and with `--branch`. A symlink inside the task's worktree that points outside it does not block the removal.
  2. The nested refusal of a fallback goes through `keep_fallback`, so a symlink or a protected place decides the reason first. A nested checkout under the task's own worktree still answers `nested_worktree`.
  3. The forced protected-path refusal uses the same reason selection when the fallback is a checkout. The refusal itself is unchanged.
  - `task-abort.md` now uses the printed path for `unregistered_checkout` and says to get an enclosed checkout out first. `merge-broker.md` says where the path is, because its verdict carries none.
- **Control:** the new assertions against the helper as it stood before this round gave 18 failures. All `[data]` failures were enclosed checkouts (finding 1). Findings 2 and 3 failed only on `[report]`, so nothing was deleted there.
- **Files affected:** the helper and its test, `task-abort.md`, `merge-broker.md` and the generated files. The set of 12 files is unchanged.
- **Concern resolutions:** no documentation page was touched.

### Change Request 2 (2026-12-28 13:01)
- **Requested by user:** two findings, both reproduced and valid.
  1. An inner checkout whose name contains a newline broke the three-line answer, and a newline at the end of the name was dropped, so another path was reported.
  2. The locked fixture did not check that the lock survives, which the approved plan requires.
- **Changes made:**
  1. `exact_canon_path` keeps the canonical path byte for byte. A kept path with a control character is reported as `unsafe_path`, and every `unsafe_path` is percent-encoded, as `resolve` already does. This is done once, where the line is built, so it also covers a repository whose own path contains a newline (found while checking, same broken answer).
  2. The locked fixture checks the lock afterwards, in the style of Case 8.
  - The "Malformed" entry in `task-abort.md` explains the encoding and what to do when git does not list the checkout, because `git worktree move` cannot help there.
- **Control:** the new assertions against the helper as it stood before this round gave 9 failures, all `[report]`. No checkout was lost. The lock assertion passed at once: the behaviour was right and only untested.
- **Files affected:** the helper, its test, `task-abort.md` and its three generated copies.
- **Concern resolutions:** no documentation page was touched.
- **Shared files:** t2510_5 is editing `merge-broker.md`, its generated copies and its golden file in the same checkout. The commit takes HEAD plus this task's one paragraph for those five files, and was tested in that form in a separate copy. The working files are left as they are.

## Final Implementation Notes
- **Actual work done:** `remove <task_name>` no longer deletes a checkout at `aiwork/<task_name>` that is not the task's own. The fallback has two guards: git's worktree listing (`holds_other_worktree`) and, directly before the `rm -rf`, the directory's own `.git` (`suggests_checkout`, which never follows the pointer). The same `.git` check protects an unregistered checkout at that path when the task's own worktree encloses it. New `WORKTREE_KEPT` reasons: `other_worktree`, `unregistered_checkout`, `symlink_to_checkout`. Every `unsafe_path` is percent-encoded. `task-abort.md` has a remedy for each reason, and `merge-broker.md` points to them. An ordinary leftover directory is still removed.
- **Deviations from plan:** two review rounds widened it, see "Post-Review Changes": the enclosed checkout, one reason per state with and without `--force`, and exact, encoded paths. The plan's file list did not change.
- **Files added during implementation:** None
- **Issues encountered:**
  - The three planned controls (pre-fix helper, no local guard, git call restored) gave the results in the plan's table, per assertion. Each review round has its own control.
  - While I wrote the tests, a heredoc ended early at an inner `EOF`, and a few test lines ran as shell commands in the real checkout. Checked afterwards: no branch, worktree or file was changed. Later edits used script files.
  - t2510_5 edited `merge-broker.md` and its generated copies in the same checkout during this task. Those five files were committed as HEAD plus this task's paragraph, tested in that form in a separate copy.
- **Key decisions:**
  - A fallback is never handed to `git worktree remove`. It is not in the listing, so that call could only succeed on a worktree registered since.
  - Any `.git` counts as a checkout except a file that points to this repository's own git directory. An unreadable one counts too.
  - Not covered: the race between the last check and the removal is narrowed, not closed. An unregistered checkout anywhere else inside the task's own worktree still goes with it, because only the conventional path is checked and nothing is scanned recursively.
- **Documentation review:** No documentation changed
- **Upstream defects identified:** None
