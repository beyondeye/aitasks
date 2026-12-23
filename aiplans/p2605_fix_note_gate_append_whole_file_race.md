---
Task: t2605_fix_note_gate_append_whole_file_race.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2605: note and gate appends must exclude each other

## Context

`ait note` appends to a task file under the `note_<id>` lock. `aitask_gate.sh`
appends under the `gate_<id>` lock. Each reads the whole file, adds a record and
replaces the whole file. Neither takes the other's lock, so two simultaneous
appends can lose a record: the later swap is built from a copy without the
earlier one. t2170 fixed the same problem for `ait update` by holding both
locks. This task does the same for the append writers.

## Approach

One helper in `lib/ledger_block.sh` takes a task's whole lock pair, note before
gate. Every task-file writer that uses these locks calls it, so the lock order
is written once. It reuses `ait_ledger_lock_set_acquire` and the existing
release and EXIT-trap functions, which already cover a lock set.

The second acquire can now die while the first lock is held. Therefore every
call site must arm its EXIT trap **before** acquiring; today all of them arm it after.

Both note sections run in a `( … )` subshell, but `stale_lock.sh` records `$$`,
the parent's PID, as the holder. If the parent dies while the subshell is still
writing, a gate writer sees a dead holder, reclaims both locks, and a record can
be lost. So both note sections must record the PID of the process that writes.

## Files to change

- `.aitask-scripts/lib/ledger_block.sh`
- `.aitask-scripts/aitask_gate.sh`
- `.aitask-scripts/aitask_note.sh`
- `.aitask-scripts/aitask_update.sh`
- `aidocs/framework/task_note_mailbox.md`
- `tests/test_update_ledger_lock.sh`
- `tests/test_gate_lock_characterization.sh`

## Steps

1. **`lib/ledger_block.sh`**: after `ait_ledger_lock_set_acquire`, add:

   ```bash
   # ait_ledger_lock_task <key> -- every ledger lock of one task, in lock order.
   ait_ledger_lock_task() {
       ait_ledger_lock_set_acquire \
           note "$1" "note lock" "note append lock" \
           gate "$1" "gate lock" "gate append lock"
   }
   ```

   Its comment states the rule: anything that rewrites a task file takes the
   pair through this helper, with its EXIT trap already armed. Update the
   lock-order comment that says "The only multi-lock holder is
   aitask_update.sh", and the "one-lock writers" wording. The single slot stays
   for `release_notify` and `release_issues`.

2. **`aitask_gate.sh`**: make `acquire_gate_lock` call `ait_ledger_lock_task "$1"`.
   Keep the function name, since three sections and the tests use it. In
   `_cmd_append_guarded`, `cmd_append` and `cmd_begin_procedure`, change the order to:

   ```bash
   trap 'ait_ledger_lock_exit_trap' EXIT
   ait_archive_rearm_exit_trap
   acquire_gate_lock "$key"
   ```

   The trap text stays exact. Release needs no change. Update the comment block
   above `acquire_gate_lock`. The Python backend and `append-guarded` run inside
   these sections, so they are covered without editing `gate_ledger.py`.

3. **`aitask_note.sh`**: in `_note_append_inner` and `_note_read_inner`, move the
   trap and re-arm lines above the acquire, and acquire with
   `ait_ledger_lock_task "$LOCK_KEY"`. The read path keeps both locks through
   its commit, because its rollback rewrites the file. Lock exhaustion still
   yields `NOTE_ERROR:lock-unavailable:<id>` / `READ_ERROR:lock-unavailable:<id>`,
   and stderr names which lock was unavailable.

   In both functions, bind the holder identity to the writing subshell before
   acquiring. `local` is enough: `stale_lock_acquire` runs below this function
   and reads the variable through dynamic scope.

   ```bash
   # The holder is THIS subshell. $$ would name the parent, whose death would
   # let a contender reclaim the locks while this process is still writing.
   # bash 3.2 has no BASHPID; an exec'd sh reports this shell as its parent.
   local STALE_LOCK_IDENTITY_PID="${BASHPID:-}"
   [[ -n "$STALE_LOCK_IDENTITY_PID" ]] \
       || STALE_LOCK_IDENTITY_PID="$(exec sh -c 'echo "$PPID"')"
   ```

   Probed on bash 5.3: the fallback prints the same PID as `BASHPID` in a
   subshell. An empty or non-numeric result must die before the acquire, so it
   can never fall back to `$$`. The change stays in these two functions.

4. **`aitask_update.sh`**: `update_ledger_lock` and `update_ledger_extend` call
   the helper instead of repeating the pair. Behaviour is unchanged.

5. **`aidocs/framework/task_note_mailbox.md`**: where the append lock is
   described, say that a note append also holds the task's gate lock, and why.

6. **`tests/test_gate_lock_characterization.sh`**, Test 8:
   - 8a: require the seam trap and the re-arm line immediately *before* each of
     the three acquisitions.
   - The 8b/8c driver reads the single slot, which is now empty. Check
     `ait_ledger_lock_set_holds gate "$t8_key"` and print the resolved directory.
   - Correct the header text where it describes the old behaviour.

7. **`tests/test_update_ledger_lock.sh`**:
   - Group 3: `ait_ledger_lock_set_acquire` is called only in `ledger_block.sh`.
     `ait_ledger_lock_task` has exactly the expected callers, and each caller
     that arms a trap does so first. No script acquires namespace `note` or
     `gate` through the single-lock function.
   - New group 13, deterministic, using the existing `hold_lock` helper. A
     `sleep` wrapper on the competing writer's `PATH` touches a file when its
     argument is `0.3`, then runs the real `sleep`. Only the lock retry loop
     sleeps 0.3 s (`stale_lock.sh:636`; its other sleeps are 0.05 s), so the file
     shows that the writer is waiting for a lock.
     - Hold `gate_<id>` and start `ait note`: wait for the retry file, check that
       the note has not landed, release, and check that it lands. Do the same for `ait note read`.
     - Hold `note_<id>` and start `gate append`: same checks. Repeat for
       `begin-procedure`, `append --only-if-archived-by`, and
       `AIT_GATES_BACKEND=python`.
     - Hold `gate_<id>` past the retry budget: the note reports
       `lock-unavailable`, stderr names the gate lock, the file is unchanged and
       the note lock is released. Repeat with a gate append.
   - Group 13, writer identity, following the group 4d pattern. For both
     `ait note` and `ait note read`, use the existing `AIT_NOTE_ID_CMD` seam. It
     runs inside the locked section, in a command substitution. Set it to
     `exec <helper script>`: the `exec` is required, because it replaces the
     command-substitution shell, so the helper's `$PPID` is the writer. Without
     it, `$PPID` is that intermediate shell and a correct implementation would
     fail the test (reproduced with the real `note_mint_id`). The helper records
     `$PPID`, pauses, then prints a valid id. While paused, assert that the `pid` file of both the note lock and
     the gate lock equals the writer's PID and differs from the script's PID.
     Repeat with `BASH_ENV` pointing to a file that runs `unset BASHPID`, which
     drives the fallback. No process is killed.
   - Group 11: add the mixed note+gate stress case, with the same
     all-records-present and no-locks-left checks. Remove "never note+gate
     mixed" from the header.

### Post-phase (risk mitigations)

1. [slow_receipt_commit_test] In group 13, run `ait note read` with a `git`
   wrapper on its `PATH` that, on `commit`, creates a `paused` file and waits for
   `resume`. Then, in order:
   - Wait for `paused`: the receipt is written and the commit has started.
   - Start `gate append` with the `sleep` wrapper and wait for its retry file.
   - While the commit is still paused, assert that the gate process is alive and
     its record is absent.
   - Create `resume`. Assert that both commands exit 0, both records are present
     and no lock is left.

   The pause stays well under the 6 s retry budget.

## Verification

- **Pre-fix control:** run groups 11 and 13 against an untouched copy of
  `.aitask-scripts` from `HEAD`, exported to a scratch directory, through the
  existing `ULL_SCRIPTS` override. The blocking, writer-identity and
  slow-commit checks in group 13 must fail there. The stress case may pass by luck, so it is not used as proof.
- `bash tests/test_update_ledger_lock.sh` and
  `bash tests/test_gate_lock_characterization.sh`
- Every `tests/test_gate*.sh`, `tests/test_note*.sh` and `tests/test_ledger*.sh`,
  plus `tests/test_archive_rearm_exit_trap.sh`, `tests/test_release_notify.sh`
  and `tests/test_archive_rearm_tripwire.py`. Compare any failure with the same
  test on the `HEAD` copy.
- The PID fallback is tested with `BASHPID` unset. This machine has no bash 3.2,
  so a real 3.2 run is not covered, and the final summary will say so.
- `shellcheck` on the four changed scripts shows nothing new.

Then **Step 9 (Post-Implementation)**: gates, archival and push. Work is on the
current branch, so there is no merge.

## Out of scope

`aitask_verification_parse.py` and `lib/frontmatter_patch.py` also replace whole
task files. Whether their callers hold these locks was not checked in depth, so
this goes to the Step 8b upstream-defect review.
So does one more case: `aitask_gate.sh` holds its lock in the main process while
short-lived child processes do the write, so killing only the main process
leaves a much smaller version of the same window. The unrelated uncommitted
sitrep and frozen-processing files in this checkout are not touched.

## Risk

### Code-health risk: low
- `ait note read` now holds the gate lock through its git commit. A gate append waits, and fails if that commit outlasts the retry budget of about 6 s; `ait update` already has this exposure · severity: low (residual: behaviour within the budget is tested by the inline post-phase) · → mitigation: inline post-phase slow_receipt_commit_test

### Goal-achievement risk: low
None identified.

### Planned mitigations
- timing: post-phase | name: slow_receipt_commit_test | type: test | priority: low | effort: low | inline_risk: low | added_complexity: low | addresses: gate append waiting on a receipt commit | desc: Gate append during a slow receipt commit; both records kept

## Post-Review Changes

### Change Request 1 (2026-12-23)
- **Lock set split at the first tab (`lib/ledger_block.sh`):** fixed. With a tab in `AITASKS_LOCK_DIR`, a gate append exited 0 and left both locks behind. Entries are now split at the last tab, since tokens contain none. Reproduced first by the new group 2e cases, which failed 3 checks before the fix.
- **PID probe path quoting (`tests/test_update_ledger_lock.sh`):** fixed. The helper path is passed in `ULL_HELPER` and run with `exec "$ULL_HELPER"`. Groups 2, 3, 11 and 13 pass with a space in `TMPDIR`.

## Final Implementation Notes
- **Actual work done:** `ait_ledger_lock_task` (`lib/ledger_block.sh`) takes a task's note lock and then its gate lock. `ait note`, `ait note read`, the three `aitask_gate.sh` append sections and `ait update` all use it. Every site arms its EXIT trap before acquiring. The two note sections record the writing subshell's PID as the lock holder. The inline post-phase `slow_receipt_commit_test` landed as case 13s.
- **Deviations from plan:** The lock-set entry is now split at its last tab (Change Request 1). The doc text became its own "The append lock" section instead of an addition to "Note identity".
- **Files added during implementation:** None
- **Issues encountered:** The pre-fix control (groups 11 and 13 against `HEAD`) failed 27 of 90 checks, including every exclusion, writer-identity and slow-commit case. The mixed stress case passes on the old code by luck, so it is not proof.
- **Key decisions:** `ait note read` keeps both locks through its commit because its rollback rewrites the file. The PID fallback for bash 3.2 was tested by unsetting `BASHPID` on bash 5.3; no real 3.2 run was made.
- **Documentation review:** `aidocs/framework/task_note_mailbox.md` — level=findings:1, prose=ok, reader=not-run(untagged), claims=ok. Finding: the page sets no `depth`; left as is, because no page in `aidocs/framework` sets one.
- **Upstream defects identified:**
  - `.aitask-scripts/aitask_verification_parse.py:77 — `_write_task_file` replaces the whole task file without the note or gate lock, so `set`, `seed` and `convert` can lose a concurrent note or gate record`
  - `.aitask-scripts/lib/frontmatter_patch.py:230 — `append` and `remove` (used by attach, artifact and fold) replace the whole task file without the note or gate lock, so they can lose a concurrent note or gate record`
  - `.aitask-scripts/aitask_gate.sh:565 — the gate locks name the main process while child processes do the write, so killing only the main process lets a contender reclaim the locks during that write`
