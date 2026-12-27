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
