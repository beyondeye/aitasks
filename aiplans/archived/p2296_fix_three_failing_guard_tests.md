---
Task: t2296_fix_three_failing_guard_tests.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2296 — Fix the three failing guard tests

## Context

Three guard tests fail on `main`, so they no longer catch what they guard. The
task was written on 2026-11-13. I re-ran all three today; two now fail for a
different reason than the task describes.

| Test | Task says | Today | Stale side |
|---|---|---|---|
| `test_workflow_phase_standalone.sh` (12/13) | shadow-side count is 0, not 2 | That check passes. "five classify call sites" finds 4 | the test |
| `test_codex_no_plan_injection.sh` (28/29) | the retired-scripts manifest names the removed files | unchanged | the test |
| `test_cd_guard_lint.sh` (90/92) | `test_issue_update_ledger.sh:231` | That line was fixed by t2308. Six new unconfined `cd` chains in four files, and one missing `enter_scratch_cwd` | the flagged tests |

Why each verdict:

- **Classify count.** t2602 (`e5428aba0`) moved two of the five sites into one
  shared function, `_classify_pane` (`monitor_core.py:467`). Every classify call
  still resolves the agent. 5 − 2 + 1 = 4, on purpose.
- **Manifest.** `.aitask-scripts/retired_scripts_manifest.txt` must name deleted
  files so that upgrades can remove them.
  `tests/test_retired_scripts_manifest.sh` fails if a deleted path is missing.
- **cd lint.** The rule is right (`aidocs/framework/testing_conventions.md`).
  The flagged tests must use an accepted form.

No production code changes.

**Known limit.** One of the six `cd` violations, in the function `tree_sums()` of
`tests/test_headless_prerender_delivery.sh`, is not in any commit. It is part
of t2381's uncommitted work, which is in review now, so it can land at any time.
I will not edit that file. I send t2381 a note as the first step instead. Until
t2381 fixes that line, the lint stays at 91/92 in the shared working tree. The
committed tree plus this change passes 92/92 only while t2381 has not landed the
line unfixed, so I check the committed tree again before closing (step 6).

## Files to change

- `tests/test_workflow_phase_standalone.sh`
- `tests/test_codex_no_plan_injection.sh`
- `tests/test_child_number_archives.sh`
- `tests/test_integration_start_check.sh`
- `tests/test_ls_display_and_filters.sh`
- `tests/test_atomic_write_sh.sh`

All six are clean in the working tree, and no other task claims them.

## Implementation

1. **Note to t2381, before any edit or test run**, through the `/aitask-note` skill.
   - **Refresh first.** Run `cd_guard_scan.py --check` on the file. The violation
     moved from line 146 to 160 while I was planning, so the note names the function
     `tree_sums()` and gives the line only "as of this moment". If the scan is clean
     by then, send nothing.
   - **Write the note.** This is the durable result:

     ```bash
     ./ait note 2381 --from 2296 --with-live --file - <<'NOTE_BODY'
     Advisory, from t2296. Your uncommitted tests/test_headless_prerender_delivery.sh
     fails the cd lint (tests/test_cd_guard_lint.sh, "unconfined-andchain"): in
     tree_sums(), at line <N> as of this moment, `(cd "$1" 2>/dev/null && find … |
     while …; do` has `;` inside the group. The committed file is clean, so the lint
     starts to fail on main if this lands as it is.
     An accepted form: `(cd "$1" 2>/dev/null || exit 1; find … )`.
     t2296 does not edit this file.
     NOTE_BODY
     ```

   - **Read the two results separately.** `NOTE_APPENDED:` means that the note is
     stored and committed. The second line only says whether a live agent holds
     t2381; it delivers nothing. On `LIVE_PANE:` I follow the skill's delivery step
     and report the message as queued at most, never as delivered or read. On
     `LIVE_NONE:` or `LIVE_ERROR:` the stored note is still a success, and I do not resend it.

2. **`tests/test_workflow_phase_standalone.sh`, Guard 3 (about lines 143–156).**
   Expect 4 and name the sites, so that the next change of the count is easy to judge:

   ```bash
   #   * the four classify call sites in monitor_core.py, which PRODUCE it:
   #     `_classify_pane` (shared by the off-loop batch and the shadow
   #     refresh), `_finalize_capture`, `capture_pane_async` and
   #     `capture_pane_classified_async`;
   ...
   check "four classify call sites resolve the agent" "4" "$prod"
   ```

3. **`tests/test_codex_no_plan_injection.sh`, the `refs=$(grep …)` check.** Add
   `--exclude=retired_scripts_manifest.txt` to the grep, and say why in the comment:
   the manifest has to name deleted files, and `test_retired_scripts_manifest.sh`
   owns its content. Every other file under `.aitask-scripts` is still searched.

4. **Unconfined `cd` chains: use the guarded form `cd "$X" || exit 1`.** The
   commands after the `cd` stay the same.
   - `tests/test_child_number_archives.sh:61`:
     `( cd "$R/aitasks" || exit 1; find … | xargs cksum; git rev-parse HEAD )`.
     Its caller compares two snapshots. If the `cd` fails, both are empty and the
     "wrote nothing" checks pass. So line 160 becomes
     `before="$(tree)" || { echo "FAIL: cannot read $R/aitasks"; exit 1; }`.
   - `tests/test_integration_start_check.sh:386` and `:469`:
     `( cd "$R" || exit 1`, with the first command moved to its own line.
   - `tests/test_ls_display_and_filters.sh:634`: `limit_rows=$( cd "$LIMIT_REPO" || exit 1`,
     then `"$LS" … | grep -F … || true)` on the next line. The `|| true` then covers
     only the `grep`, so a failed `cd` stops the test (`set -e`).
   - `tests/test_ls_display_and_filters.sh:643`: this check expects an empty result,
     so inside the `assert_eq` argument a failed `cd` would still pass. Capture the
     output first, in an assignment of its own, and filter it in the assertion:

     ```bash
     limited_rows=$( cd "$LIMIT_REPO" || exit 1
         "$LS" -v --all-levels --no-unverified-priority 40 2>&1)
     assert_eq "control: a row limit before the Ready match finds none" "" \
         "$(grep -F '[Status: Ready, ' <<<"$limited_rows" || true)"
     ```

     A failing `ait ls` now stops the test here too.

   I ran the scanner on these forms in a scratch file: no violations.

5. **`tests/test_atomic_write_sh.sh`.** Directly after `PROJECT_DIR` is set (line 43), add:

   ```bash
   . "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
   enter_scratch_cwd
   ```

   The file uses absolute paths everywhere else, so the new start directory
   should not affect it. The test run in Verification confirms this.

6. **Check the committed tree again, just before closing.** Scan
   `HEAD:tests/test_headless_prerender_delivery.sh` and run the lint in a fresh
   scratch export of the then-current `HEAD`. Record the commit it was measured at.
   If t2381 has landed `tree_sums()` unfixed, I still leave its file alone: I report
   the lint as failing, name the function as the cause, and offer a follow-up task.

7. **Note to t2341, after the code commit**, the same way as step 1. Its first item is this same phase
   guard and is done here. Its second item (`_supervisor_loop`) is a separate
   runtime bug and stays open.

## Verification

Independent test files run in parallel.

- The three guard tests: the first two pass fully. The lint's live-tree check
  reports only t2381's `tree_sums()`.
- The four edited fixture tests pass, with the same number of checks as before
  the edit: `test_child_number_archives.sh`, `test_integration_start_check.sh`,
  `test_ls_display_and_filters.sh`, `test_atomic_write_sh.sh`.
- `test_cd_guard_lint.sh` passes 92/92 in a scratch export of `HEAD` plus this
  change. This runs twice: before the commit, and again just before closing (step 6).
- The guards still catch real problems, checked in a scratch copy:
  - a planted `codex_plan_policy` reference in a script is still reported, and the
    manifest is not;
  - removing one `agent_key_from_pane(pane.current_command` call makes the count check fail;
  - with the fixture directory missing, the checks at `test_ls_display_and_filters.sh:643`
    and `test_child_number_archives.sh:160` stop the test instead of passing.
- `test_retired_scripts_manifest.sh` still passes.
- `git diff --stat` shows only the six files from this task. I commit them by path,
  because other sessions have uncommitted work in this tree.

Then **Step 9 (Post-Implementation)**: gates, archival and push. There is no
branch to merge (current-branch mode).

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.

## Post-Review Changes

### Change Request 1 (2026-12-30)
- **Requested by user:** The reference scan in `tests/test_codex_no_plan_injection.sh`
  treated a failed `grep` (exit 2) like "no match" (exit 1), so it could pass
  without having searched everything.
- **Changes made:** Confirmed: with an unreadable script that contains a removed
  name, the test reported 29/29. The scan now keeps `grep`'s exit status. Only
  exit 1 passes, exit 0 reports the references, and any other status fails with
  "the reference scan did not complete" and the error text.
- **Files affected:** `tests/test_codex_no_plan_injection.sh`

## Final Implementation Notes
- **Actual work done:** The six test files listed in the plan were changed, and no
  production code. The phase guard expects four classify sites and names them. The
  codex guard leaves out the retired-scripts manifest and fails when its scan does
  not complete. Five `cd` chains use the guarded form. `test_atomic_write_sh.sh`
  starts from the scratch directory. Results: phase guard 13/13, codex guard 29/29,
  cd lint 92/92 in the shared tree and in an export of `d5349de87` plus this change.
  The four fixture tests kept their number of checks (114, 47, 216, 148).
- **Deviations from plan:** The scan-failure check in
  `test_codex_no_plan_injection.sh` was added after the review (Change Request 1).
- **Files added during implementation:** None
- **Issues encountered:** Two of the three failures no longer matched the task text,
  so each was diagnosed again. The cd violation in `tree_sums()` of
  `tests/test_headless_prerender_delivery.sh` was in t2381's uncommitted work. It
  was reported to t2381 by note 2026-12-30T20:51:29Z.68d7aedc4645c1943f07cfa6, and
  was gone from the shared tree at the second lint run. On 2026-12-31 the lint
  reported a new one at `tests/test_integration_e2e.sh:107`, an untracked file of
  t2510_8. It is not part of this change. It was reported to t2510_8 by note
  2026-12-31T10:52:43Z.9a8fa371fe3e51a0987d76c1, and a later scan of that file was
  clean.
- **Check before closing:** In an export of `f3a4ab46a`, the lint passes 92/92, the
  phase guard 13/13 and the codex guard 29/29.
- **Key decisions:** The count of 4 is right because t2602 moved two sites into
  `_classify_pane`. A check that expects an empty result takes its input from an
  assignment of its own, so that a failed `cd` stops the test. Negative controls ran
  in a scratch export: a planted reference, an unreadable script, a removed classify
  site and a missing fixture directory each make the test fail.
- **Documentation review:** No documentation changed
- **Upstream defects identified:** None
