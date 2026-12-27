---
Task: t2580_fix_stale_postimpl_anchor_in_reentry_drift_test.md
Base branch: main
Output branch: main
plan_verified: []
---

# Fix the stale POSTIMPL anchor in the re-entry tests (t2580)

## Context

Two suites locate the POSTIMPL re-entry route in
`.claude/skills/task-workflow/SKILL.md` by the literal
`` **`POSTIMPL`** → **first run the merge-target sync ``. The route now reads
`` **`POSTIMPL`** → **first run the review-cycle self-heal below, then the merge-target sync pre-flight … ``,
so the anchor finds nothing:

- `tests/test_task_workflow_reentry_drift.sh`: 94/96. One guard compares an
  empty offset; the other searches an empty block after a `sed` syntax error.
- `tests/test_prior_session_context_procedure.sh`: 205/208 (one failure per
  profile). Found by t2510_3's inbox note and reproduced here.

The skill text is correct: the preflight is on the IMPLEMENT arm (line 432,
before POSTIMPL at line 441) and the omission sentence is in the POSTIMPL block
(line 452). Only the tests change.

Also, Test 6b (negative control) in the second suite currently passes for the
wrong reason: with the anchor missing, `check_direct_resume` fails on any input.

`pa-postimpl-does-not-execute-the-preflight` has a second gap: it searches
case-sensitively for `Execute the **Parallel-Admission Preflight Procedure**`,
but the real instruction (line 432, its only occurrence) reads `Then execute the …`.
Copying that sentence into the POSTIMPL route would pass the guard.

The new anchor is `` **`POSTIMPL`** → **first run ``. It matches exactly once in
the source and once in each rendered profile. The route label alone is not
enough: `` **`POSTIMPL`** → the fork block does … `` (line 418) precedes the
IMPLEMENT route.

## Files to change

- `tests/test_task_workflow_reentry_drift.sh`
- `tests/test_prior_session_context_procedure.sh`

## Implementation

1. **`tests/test_task_workflow_reentry_drift.sh`, `guards_parallel_admission_order`**
   - Define the anchor once, as a fixed string, before its first use:
     ```bash
     # The stable prefix of the route line: what the route runs first may be reworded.
     local postimpl_anchor='**`POSTIMPL`** → **first run '
     ```
   - Offset: `grep -boF -- "$postimpl_anchor" "$WF/SKILL.md" | head -n1 | cut -d: -f1`.
     Line: the same with `grep -nF`.
   - Keep `pa-reentry-implement-has-preflight` and
     `pa-reentry-preflight-follows-drift` ahead of the new check; they do not
     need this anchor.
   - Then assert that the anchor matches exactly one line, with the anchor in
     the message, and return when it does not, so the dependent guards never run
     on empty input:
     ```bash
     n_postimpl="$(grep -cF -- "$postimpl_anchor" "$WF/SKILL.md")"
     assert_eq_trim "pa-postimpl-route-anchor: SKILL.md has exactly one '$postimpl_anchor' line" \
         "1" "$n_postimpl"
     [[ "$n_postimpl" -eq 1 ]] || return 0
     ```
   - The three dependent guards keep their ids. The first two keep their
     conditions. `pa-postimpl-does-not-execute-the-preflight` switches to the
     existing `assert_not_contains_ci` (`tests/lib/asserts.sh:249`) with the
     needle `execute the **Parallel-Admission Preflight Procedure**`.
   - Add two negative controls beside `pa-postimpl-explains-the-omission`, both
     on `$WF/SKILL.md`:
     - `pa-postimpl-route-anchor`: replace `` `POSTIMPL`** → **first run `` with
       `` `POSTIMPL`** → **BROKEN run `` and back (exact inverse).
     - `pa-postimpl-does-not-execute-the-preflight`: insert one whole line,
       `BROKEN-NEGCTRL: Then execute the **Parallel-Admission Preflight Procedure**`,
       before `### Step 5: Environment and Branch Setup` (inside the POSTIMPL
       block), and delete that line again. The original IMPLEMENT sentence and
       the omission sentence stay in place. Same insert/delete pattern as
       `sync-never-reverts-task`.

2. **`tests/test_prior_session_context_procedure.sh`, Tests 6 and 6b**
   - Extract the two lookups from `check_direct_resume` into
     `resume_route_bounds <file>`, which sets `ROUTE_A` (IMPLEMENT line, needle
     unchanged) and `ROUTE_B` (POSTIMPL line, new prefix, searched from
     `ROUTE_A`). `check_direct_resume` calls it and keeps its conditions.
   - In the per-profile loop, before the direct-resume assertion, add two
     `assert_ok` lines that name the anchor: IMPLEMENT found (`ROUTE_A > 0`),
     POSTIMPL found after it (`ROUTE_B > ROUTE_A`).
   - In Test 6b, also assert that both anchors are found in the mutant, so the
     control can fail only on the mutated sentence.

No task ids in new comments (CLAUDE.md).

## Verification

The drift suite's negative controls temporarily rewrite the workflow files of
the tree it runs in. Concurrent agents read those files, and the prior-session
suite renders them. So **nothing runs in the real tree**: each suite and each
probe gets its own scratch copy of the subtree it needs (`.aitask-scripts`,
`.claude/skills`, `tests/lib`, `tests/data/repick_context`, the profiles, the
two suites). Both suites derive every path from their own location, so they stay
inside the copy. The copies run in parallel.

- Drift suite: 0 failures, exit 0, including both new controls. The copy's
  workflow files match the real ones afterwards (exact inverses), and the real
  tree's `task-workflow/` files are unchanged throughout.
- Prior-session suite: 0 failures, exit 0.
- Probes in scratch copies (each must fail, naming the right assertion):
  - POSTIMPL prefix removed: both suites name the missing anchor, and there is
    no `sed` error.
  - The preflight heading moved below the POSTIMPL route:
    `pa-reentry-preflight-is-on-the-implement-arm` fails.
  - The `Then execute …` sentence copied into POSTIMPL: the new guard fails, and
    the old case-sensitive assertion passes on the same mutation (which confirms
    the gap).
- `shellcheck` on both files: no new findings against `HEAD`.

Then Step 9 (Post-Implementation): gates, archival and push. The work is on the
current branch, so there is no merge.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.

## Post-Review Changes

### Change Request 1 (2026-12-27 09:11)
- **Requested by user:** three concerns, all verified as valid:
  1. A negative control always applied its inverse, so a marker that was already in the file (interrupted or overlapping run) was silently rewritten or deleted.
  2. With the POSTIMPL anchor missing, the parent still launched the controls that depend on it and added misleading wrong-reason failures.
  3. The uniqueness check counted matching lines while the offset lookup returned every occurrence, so two prefixes on one line caused a Bash arithmetic error.
- **Changes made:**
  1. `negctrl` now runs `mutation_problem` first, on temp copies: the break must change the file, and break-then-restore must reproduce it exactly. Otherwise the control fails by name and the file is not touched. This covers every control in the suite. Both line-deletion inverses now match only the exact inserted line.
  2. The three POSTIMPL controls are skipped, with a message, when the baseline anchor does not resolve (`POSTIMPL_ANCHOR_OK`).
  3. One `grep -nboF` lookup supplies the count, the line and the offset; exactly one occurrence is required.
- **Files affected:** tests/test_task_workflow_reentry_drift.sh
- **Verified (scratch copies):** clean tree 99/99; missing anchor and doubled anchor each give exactly one failure, naming the anchor; a leftover `BROKEN run` marker and a leftover inserted line are each refused by name; an unrelated `BROKEN-NEGCTRL:` line survives and the suite passes. No probe changed its workflow files.

### Change Request 2 (2026-12-27 09:15)
- **Requested by user:** the new check does not close the window between validation and restoration; concurrent writes remain possible. Pre-existing limitation; a separate follow-up that runs the controls on isolated copies is appropriate.
- **Changes made:** none here. Recorded under "Upstream defects identified".
- **Files affected:** none

## Final Implementation Notes
- **Actual work done:** both suites now find the POSTIMPL route by its stable prefix and name a missing anchor. The drift suite also requires exactly one occurrence, its exclusion guard ignores case, it has two new negative controls, and `negctrl` refuses a mutation it cannot undo exactly. Test 6b of the prior-session suite now checks that its anchors resolve, so it cannot pass vacuously. No skill text changed: it was correct.
- **Deviations from plan:** `mutation_problem`, the skipped dependent controls and the occurrence count were added in review (Change Request 1).
- **Files added during implementation:** None
- **Issues encountered:** a scratch copy for these suites needs `.aitask-scripts/skill_templates/` as well as `lib/`; without it `planning.md` does not render and the prior-session suite reports 28 unrelated failures.
- **Key decisions:** the precondition is a break-then-restore round trip, not "the marker is absent", because the inverse of `pa-planning-preflight-follows-drift` matches text of the clean file.
- **Documentation review:** No documentation changed
- **Upstream defects identified:**
  - `tests/test_task_workflow_reentry_drift.sh:426 — negative controls rewrite the live .claude/skills/task-workflow files, so concurrent agents can read broken instructions and a write between validation and restoration can be lost or leave a marker`
