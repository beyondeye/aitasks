---
Task: t2644_fix_cd_guard_lint_violations_in_tests.md
Base branch: main
Output branch: main
plan_verified: []
---

# Fix cd-guard lint violations in tests (t2644)

## Context

`tests/test_cd_guard_lint.sh` checks that no test can keep running in the wrong
directory after a failed `cd`. It has been red since about 2026-12-15: 90 of 92
checks pass, with 25 reported sites in 10 files, plus 5 suites that never call
`enter_scratch_cwd`. While it is always red, a new and dangerous `cd` goes
unnoticed.

Outcome: the lint passes 92/92, the scanner is unchanged, and every edited suite
gives the same result as before.

What reading the sites showed:

- **No site reaches live files today.** The nine test files already start in the
  read-only scratch directory, and both suites that source
  `lib/integration_fixture.sh` do too.
- **A few sites can hide a failure.** A failed `cd` there gives the answer the test
  expects: `ce` prints `refused`, `rebase_in_progress` prints `no`, and `bg_ensure`
  records exit code `1`. The guarded form fixes this.
- **`set -e` does not protect the fixture blocks.** They run as `( set -e; … ) || …`,
  where bash ignores errexit, so their `cd` lines need a real guard.
- **Some sites are safe but not in an accepted form:** `&&` at a line end, `||`
  inside `[[ ]]`, and `;` inside `{ }`. I rewrite them and leave the scanner alone.
  The rewrites are trivial, and the guard stays strict.
- **The five suites do not depend on the starting directory.** Every path they use is
  absolute or behind an explicit `cd`. `stale_lock.sh` finds its root from its own
  file location.

## Steps

1. **Baseline, before any edit.** Run the 15 suites listed under Verification from the
   repo root. Save each one's output and exit status in the session scratchpad. Some may
   already fail for unrelated reasons, so the "after" run is compared per assertion.

2. **Plain unguarded `cd` → `cd "$X" || exit 1`.**
   - `test_integration_fields_roundtrip.sh:97`
   - `test_integration_resolver.sh:487, 495, 515, 519, 651` (the rest of each line stays
     after `|| exit 1;`)
   - `test_task_worktree_helper.sh:485`
   - `lib/integration_fixture.sh:31`

3. **`cd X && …` in a group that continues past `;`, a newline or `||` →
   `cd X || exit 1`, then the remaining commands.**
   - `test_integration_fields_roundtrip.sh:565` (`ce`) and `:693` (`prt`)
   - `test_integration_fields_sync.sh:171`
   - `test_integration_resolver.sh:407` (`bg_ensure`)
   - `test_merge_lock_broker.sh:1138` (`tree_state`)
   - `test_review_hold_pick_sequence.sh:300, 304`
   - `test_sync_branch_mode_automerge.sh:1565` (`git pull -q` moves to its own line)
   - `test_update_ledger_lock.sh:814`

   Example:
   ```bash
   ce() { ( cd "$S256" || exit 1
       SCRIPT_DIR="$R/.aitask-scripts" \
       && . "$R/.aitask-scripts/lib/task_utils.sh" \
       …
   ```

4. **`rebase_in_progress` (`test_integration_fields_sync.sh:116`).** Move the answer
   inside the group, so that a failed `cd` prints nothing instead of `no`:
   ```bash
   ( cd "$1/local/.aitask-data" || exit 1
     if [[ -e "$rm" || -e "$ra" ]]; then echo yes; else echo no; fi )
   ```

5. **Safe `&&` chains wrapped after `&&` → add a trailing `\`.** The commands are
   unchanged, and the scanner already accepts this form.
   - `test_merge_lock_broker.sh:1401` (two sites), `1486`, `1503`, `1538`

6. **`test_zip_old.sh:1064, 1066`.** Move `|| true` outside the substitution:
   `r1=$(cd "$T" && bash -c '…' 2>/dev/null) || true`. This still works under `set -e`.

7. **Add the scratch start directory to the five suites**, right after `PROJECT_DIR` is
   set, as the other suites do:
   ```bash
   # Start from an empty read-only dir, never the invoking one.
   # shellcheck source=lib/scratch_cwd.sh disable=SC1091
   . "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
   enter_scratch_cwd
   ```
   - `test_archive_utils.sh`, `test_frozen_fleet_batch_live.sh`,
     `test_session_hook_install.sh`, `test_stale_lock.sh`
   - `test_who_edits.sh`: this goes before `run_tmpdir_init`, as `run_tmpdir.sh`
     requires. Its own `cd "$RUN_TMPDIR" || exit 1` stays.

If a suite turns out to need the starting directory, give that call an explicit `cd` or
an absolute path. Do not drop the helper or add an exemption.

Before committing, check that each file's diff holds only these edits, because other
sessions share this checkout. Cleanup and archival follow Step 9 (Post-Implementation).

## Files to change

- `tests/test_integration_fields_roundtrip.sh`
- `tests/test_integration_fields_sync.sh`
- `tests/test_integration_resolver.sh`
- `tests/test_merge_lock_broker.sh`
- `tests/test_review_hold_pick_sequence.sh`
- `tests/test_sync_branch_mode_automerge.sh`
- `tests/test_task_worktree_helper.sh`
- `tests/test_update_ledger_lock.sh`
- `tests/test_zip_old.sh`
- `tests/lib/integration_fixture.sh`
- `tests/test_archive_utils.sh`
- `tests/test_frozen_fleet_batch_live.sh`
- `tests/test_session_hook_install.sh`
- `tests/test_stale_lock.sh`
- `tests/test_who_edits.sh`

## Verification

- `bash tests/test_cd_guard_lint.sh` passes 92/92, and `git diff` shows no change to
  `tests/lib/cd_guard_scan.py` or `tests/test_cd_guard_lint.sh`.
- `bash -n` on each edited file, one file at a time.
- Run the 14 edited suites, plus `test_task_workflow_integration.sh`, which also sources
  the fixture library. Each must match its step 1 baseline: same pass, fail and total
  counts, and the same failing assertions if there were any.
- Confirm the changed failure behaviour in a scratch shell: with a missing directory, the
  new `ce`, `rebase_in_progress` and `bg_ensure` forms no longer give `refused`, `no` or
  an `.rc` file holding `1`.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.

## Post-Review Changes

### Change Request 1 (2026-12-27 12:37)
- **Requested by user:** verify, and address if valid, that the W6, W8 and W10 negative controls in `tests/test_merge_lock_broker.sh` take any difference from the saved state as proof of damage, even when the state could not be read.
- **Changes made:** confirmed and fixed here. `tree_state` now returns non-zero when HEAD, the index or the diff cannot be read; its output is unchanged for a readable tree, a detached HEAD included. A new helper, `tree_change`, answers `same`, `changed` or `unreadable`, and the three controls require `changed`. With a missing directory, or one that is not a repository, the old comparison gave `lost` and the new one gives `unreadable`. Suite result: 572/572.
- **Files affected:** `tests/test_merge_lock_broker.sh`

### Change Request 2 (2026-12-27 13:09)
- **Requested by user:** verify, and address if valid, that (1) a failed baseline capture still reaches the W6, W8 and W10 controls, because only an empty baseline was rejected, and (2) a fatal `git symbolic-ref` error is ignored like a detached HEAD.
- **Changes made:** both confirmed and fixed in `tree_state`. It finishes every read before it prints, accepts only exit 1 from `symbolic-ref` as a detached HEAD, and otherwise prints one `unreadable:<random>` line. The failure is in the value because callers drop the status; it is random so that the "unchanged" assertions cannot pass on two failed reads. `tree_change` answers `unreadable` when either side carries the marker. Checked with an invalid `GIT_INDEX_FILE` and an injected exit 128, on the baseline and on the second read.
- **Files affected:** `tests/test_merge_lock_broker.sh`

### Change Request 3 (2026-12-27 22:04)
- **Requested by user:** verify, and address if valid, that the random `unreadable` marker can collide, while the comment says two failed reads never compare equal.
- **Changes made:** valid (a very small chance, but the comment overclaimed). The marker is now the path of a new `mktemp` file in the suite's own temp directory, so it is unique for the whole run. This also covers the older direct equality assertions. `tree_change` also answers `unreadable` when the second capture is empty.
- **Files affected:** `tests/test_merge_lock_broker.sh`

### Change Request 4 (2026-12-27 22:11)
- **Requested by user:** verify, and address if valid, that a failed `mktemp` leaves the marker empty, so two failed captures compare equal in the older equality assertions.
- **Changes made:** confirmed for the helper on its own, and fixed: a random marker is printed when `mktemp` fails, so the value is never empty. It could not have hidden a failure in the suite, because every repository the suite builds is under the same `$TMP`. No follow-up task is needed.
- **Files affected:** `tests/test_merge_lock_broker.sh`

### Late addition (2026-12-28 11:26)
- **Reason:** t2554_5 landed `tests/test_codex_edit_capture_setup.sh` while this task was in review and is now archived. The file had one reported `cd` and no `enter_scratch_cwd` call, so the lint stayed at 90/92 on `main` after the first commit (83f2af065).
- **Changes made:** the same two edits as in the other suites: a trailing `\` after `&&` in `merge`, and the scratch start directory after `PROJECT_DIR`. The suite gives 137/137 before and after, and the lint 92/92.
- **Files affected:** `tests/test_codex_edit_capture_setup.sh`

## Final Implementation Notes
- **Actual work done:** Every `cd` the lint reported now has an accepted form, and the suites that lacked it start with `enter_scratch_cwd`. Commit 83f2af065 covers the 15 planned files, d9010130b one more. The scanner (`tests/lib/cd_guard_scan.py`) and the lint are unchanged. The lint passes 92/92 on a clean clone of `main` at d9010130b.
- **Deviations from plan:** Two additions. (1) The review asked for a stricter `tree_state` in `tests/test_merge_lock_broker.sh`, plus a new `tree_change` helper for the W6, W8 and W10 controls (Change Requests 1 to 4). (2) `tests/test_codex_edit_capture_setup.sh` landed with the same problem while this task was in review, so it was fixed too (Late addition).
- **Files added during implementation:** `tests/test_codex_edit_capture_setup.sh`
- **Issues encountered:** Other sessions had uncommitted edits in this checkout, one of them in `tests/test_who_edits.sh`. The commit contents were therefore tested in a private clone: all 15 suites gave their baseline counts. `test_task_workflow_integration.sh` needs `aitasks/metadata/` and fails in a bare clone without it, with or without this change; with the metadata copied in it passes 497/497. By commit time the other session's edit to `tests/test_who_edits.sh` had landed, so that file held only this task's lines, and the suite passed 64/64 with both changes.
- **Key decisions:** A failed read must not give the answer an assertion expects. So `rebase_in_progress` answers inside its group, `ce` and `bg_ensure` exit on a failed `cd`, and `tree_state` puts its failure in the captured value, because callers drop the exit status. The failure marker is a new `mktemp` path, with a random fallback, so two failed reads do not compare equal. `set -e` does not protect a `( set -e; … ) || …` group, so the fixture `cd` lines carry their own guard.
- **Documentation review:** No documentation changed
- **Upstream defects identified:** None
