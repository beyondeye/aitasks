---
Task: t2510_8_e2e_acceptance_under_preview.md
Parent Task: aitasks/t2510_parent_integration_branch_for_child_tasks.md
Sibling Tasks: aitasks/t2510/t2510_10_integration_branch_docs.md, aitasks/t2510/t2510_11_retrospective.md, aitasks/t2510/t2510_9_activate_integration_mode.md
Archived Sibling Plans: aiplans/archived/p2510/p2510_12_fresh_attempt_gate_verification.md, aiplans/archived/p2510/p2510_1_integration_frontmatter_fields.md, aiplans/archived/p2510/p2510_2_integration_resolver_and_worktree.md, aiplans/archived/p2510/p2510_3_child_inheritance_in_workflow.md, aiplans/archived/p2510/p2510_4_child_merge_in_integration_worktree.md, aiplans/archived/p2510/p2510_5_gated_final_merge_and_parent_archival.md, aiplans/archived/p2510/p2510_6_followup_routing.md, aiplans/archived/p2510/p2510_7_integration_visibility.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_6 @ 2026-12-30 23:38
---

# t2510_8 — one end-to-end run of an integration parent, and the session-death test

## Context

A parent task can declare an integration branch: its children land there, and the
branch reaches the target once, after the last child. All parts exist (t2510_1 to _7,
_12) behind `AIT_INTEGRATION_PREVIEW=1`, and each has its own tests. Two things are missing
before t2510_9 may switch the mode on:

1. **One run through the whole life of such a parent**, in one repository, with real task
   creation, claims, a remote, archiving and the final merge.
2. **The result of the session-death test**: what happens when an agent session dies in the
   middle of a landing and another task takes over its merge reservation. t2510_9 must
   show you that result before the gate is removed.

This task adds one test file. It changes no framework script unless the run finds a defect
(step 5).

## What changed since the old plan

- The two records `integration_intent` / `integration_landed` are one field now:
  `integration_landing`, with the state `intent` or `landed`.
- `resolve` prints more fields (`wt=`, `landing=`, `found=`); a claim prints `PRIOR_STATUS:`
  before `OWNED:`, so output is parsed by prefix.
- Most follow-ups default to `after_merge`, no longer to `child` (your decision, 2026-12-28).
- t2542_1 ran its checkout experiment, and it **failed its gate**: no order of git locks
  makes a landing safe against a suspended git process. Its writer-lock experiment was not
  run, so there is no ready fix to build on. It did find a better pause point: git's
  `post-index-change` hook.

## Files to change

- `tests/test_integration_e2e.sh` (new)

## Pieces to reuse

- `tests/lib/integration_fixture.sh`: `mk_repo` (branch mode; `main` plus `dev` with a commit
  of its own), `int_anchor` / `int_stop_anchor` (a process that stands for a session), `status_of`,
  `approve`, `land`, `brk`, `landing_line`, `ready_family`, `wait_file`, `mutex`.
- `setup` and `claim` in `tests/test_integration_start_check.sh` (bare remote, lock branch).
- Argument forms: `ext`, `own_child` in `tests/test_task_workflow_integration.sh`; `t_scripts`,
  `t_carryover` in `tests/test_integration_followup_routing.sh`; `start_land` in `t_outlive`
  of `tests/test_integration_final_merge.sh`.
- `AIT_MERGE_BROKER_HOOK`: the broker evaluates it in its own shell just before the merge,
  when the lock directory holds `.ait_merge_test_seams`. It can define a `git` function that
  adds `-c` options to the landing's `git merge` only. No new seam is needed.

## Implementation steps

The file follows the group layout of `test_integration_final_merge.sh`: every group has its
own repository and lock directory, groups run side by side, counters are file-backed
(`assert_counters_init` / `assert_counters_load`), and a group that stops early is a failure. The
preview variable is exported in one place, so t2510_9 can delete one line. Every assertion that proves
an acceptance criterion starts with its number (`AC1:` … `AC8:`; AC9 is proved by an existing test, see step 2).

### Pre-phase (risk mitigations)

1. [pause_points_probe] In a throwaway repository in the scratchpad, before any test code is
   written, start `git merge --ff-only` with each of the three pauses and record: did git
   stop; does `.git/index.lock` exist; which files are on disk; where does the branch point; what
   does `git status` say. Then kill the process that reads git's output, let git go on, and record the same again.
   Also check that the FIFO reports end-of-file when the last process has exited, and not earlier.
   Then let one run fail on purpose right after the pause is reached: the cleanup of step 3 must leave no
   process and no waiting reader behind. Let another run expire, with a short limit: it must report
   `expired` and give no result.
   Write the answers and the git version into this plan.
   - All three stop where step 3 says → go on.
   - `reads_main` cannot be forced → the collision is **unmeasured** (step 3, "How the result is
     pinned"). Delaying the start of git is a different case, because git then reads the finished
     result of the other merge. It may be tested as `starts_late_main`, but it never answers for `reads_main`.
   - `writes_*` or `indexed_main` cannot be forced → stop and ask.

   In the finished test, a pause that is never reached is a failure that names the git version, never
   a skip.

### 1. Group `life`: the whole run

Base is `dev`, target is `main`. After **every** row, `still_off_main` checks that the main checkout is
still on `main`, that no child's commit is in `main` locally or on the remote, and that the parent is
still active (AC2, AC8).

| # | What happens | What is asserted |
|---|---|---|
| 1 | Parent and children A, B, C are created with `aitask_create.sh --batch --commit`; the parent has `--integration-*` and a machine gate | `resolve` answers the same for each child; `cut=no` (AC6) |
| 2 | **A, shared mode**, planned under a profile that names other branches and wants worktrees: claim, externalize, `child-plan`, `ensure`, commit, gate attempt, archive | the header names the integration branch, not the profile's; the branch is cut from `dev`; the commit is on it (AC1, AC6) |
| 3 | **B, shared mode**: planned in session 1, which dies; session 2 claims it under another profile | the mode comes from the header; `ensure` says `EXISTS` and does not cut again (AC4). With the parent's target edited meanwhile, `child-plan --approved` says `DISAGREE:`; restored, it agrees (AC6) |
| 4 | **C, own worktree**: root made dirty, `begin … --in-worktree`, attempt, `cleanup`, `finish`, archive | root HEAD, branch and edit are byte-identical (AC2) |
| 5 | **Follow-ups** through `followup-route`: `upstream_defect` → standalone, `risk_mitigation` → `after_merge` | the standalone one is claimed and merged into `main` now, which also moves the target (AC7); the other depends on the parent and its claim is refused, also with `--force` (AC7) |
| 6 | **Manual-verification child** with three items | item 1's command passes in the integration worktree and **fails on `main`** (the control). Item 2 fails: the helper creates a bug child, and the final merge waits (AC7). Item 3 is deferred: its carry-over waits for the parent and does not hold the merge |
| 7 | Final merge tried while the bug child is open | `NEXT:CHILDREN_PENDING`; `final-land` answers `CHILDREN_CHANGED` (AC3) |
| 8 | The bug child is fixed and archived, as the last child | `PARENT_INTEGRATION_PENDING:`, no `PARENT_ARCHIVED:`; archiving the parent directly is refused (AC8) |
| 9 | Session 3 claims the parent; the root is dirty | `ROOT_DIRTY:1`; `final-land` answers `NOT_LANDED:DIRTY_TREE:1`; the parent stays `Implementing`, with no landing record and a free mutex (AC3) |
| 10 | Session 3 dies, session 4 claims again: approve, sync, verify, `release-sync`, `final-land`, as listed below the table | exactly the verified commit lands (AC3, AC4) |
| 11 | `cleanup`, `finish`, archive the parent | record `landed <sha>`; every child's commit is in `main`; worktree and branch are gone; parent archived (AC1, AC8) |
| 12 | The `after_merge` task and the carry-over are claimed again | both start now (AC7) |

**Row 10 in detail.** `final-land` does not look at gate results, so the test proves the link between
"verified" and "landed" itself, in the order of `integration-final-merge.md` items 4 to 7:

1. Approve: keep commit, `DECLARATION` and `CHILDREN` of one `final-status` answer.
2. Control before the sync: `TARGET_IN_INTEGRATION:no`, and a `--fresh-attempt` of the parent's gate
   answers `verdict=fail`, because the gate needs the file from row 5 and every child's file.
3. Sync with `begin … --in-worktree`: `MERGE_OK:`.
4. Read the candidate with `--approved`: `TARGET_IN_INTEGRATION:yes`, `NEXT:READY`, declaration and children
   as approved, `SINCE_APPROVAL:none`. Keep its `VERIFY_KEY`, which differs from the one before the sync.
5. `--fresh-attempt` in the integration worktree: exactly one `ATTEMPT:` line, `verdict=pass`. The gate writes
   down the commit it ran on, and that is the candidate's `INTEGRATION_TIP`.
6. `archive-ready` answers `ALL_PASS`.
7. Read again: the same `VERIFY_KEY`, `INTEGRATION_TIP` and `TARGET_TIP`. This reading supplies `--source` and
   `--target-tip`.
8. `release-sync` → `RELEASED`; `final-land` → `LANDED:<source>`; the tip of `main` **equals** the commit the
   gate ran on, and so does the landing record.

### 2. Group `off`: the same declaration with the gate closed

The variable is unset. The setters refuse; with the fields written by hand, `resolve` and `child-plan`
answer `NONE`, the children are committed on `main`, and archiving the last one archives the
parent (`PARENT_ARCHIVED:`). No branch and no `aiwork/` directory appears.

This shows that the closed gate works. It does not show AC9, which is about parents **without** a
declaration while the preview is on. That proof exists: `tests/test_integration_undeclared_paths.sh` runs
the ordinary commands on an undeclared parent with the preview off and on, and compares the two transcripts.
The acceptance table names its assertion "an undeclared parent gives the same transcript with the preview
on" for AC9, and the test is part of the verification below.

### 3. Four `death` groups: a session dies during a landing

One function, called with a pause point and with where the other task merges.

| Case | Landing's git is paused | How | Other task merges in | Expected |
|---|---|---|---|---|
| `writes_main` | while writing files | smudge filter on one file | the main checkout | refused, because git holds `index.lock` |
| `writes_linked` | while writing files | the same | another parent's integration worktree | it merges |
| `indexed_main` | files and index written, branch not moved | `post-index-change` hook | the main checkout | refused as `DIRTY_TREE` |
| `reads_main` | HEAD and index read, nothing written | `core.fsmonitor` hook | the main checkout | it merges, and the two collide |

Sequence, ordered with files and signals only:

1. `approve`, then `final-land` in the background as session 1. Wait for the pause file.
2. Kill session 1 and `final-land`. In `writes_linked` and `reads_main` kill the broker too, so both
   kinds of orphan are covered (with and without a parent that still reads git's output).
3. Try to create a child: **refused**, because the dead reservation is still there. This is the
   control: what opens the gap is the takeover, not the death.
4. Session 2 takes the reservation over with `begin`, merges or is refused, and it ends free. When it merges,
   keep the commit from its `MERGE_OK:<sha>` and check at once that its destination contains it.
5. Try to create a child again; record whether it is admitted.
6. Only now create the "go on" file, so that the old git process continues. Every process of the landing
   inherits a FIFO; a background reader sees end-of-file when the last one has exited, and then creates a
   marker file.
7. Check that the pause held (next paragraph). Only then, with the old git gone, record:
   - did the landing's commit reach `main`;
   - is the commit kept in step 4 still an ancestor of its destination, and is its file in that branch's tree.
     The destination is `main`, or in `writes_linked` the other parent's integration branch;
   - is the main checkout clean; what does the landing record say.

**The pause must have held until step 6.** The pause script ends in exactly one of two ways and writes
which one: `released` (it saw the "go on" file) or `expired` (its time ran out). The "go on" file does not exist
before the takeover and the child attempt are over, so `released` proves the order. Without `released`, or
with `expired`, the case **fails** as "pause expired, nothing measured", and no result is read
from it: not `open`, not `closed`, not `unmeasured`.

**No wait is unbounded, and nothing is left behind:**

- Every rendezvous, the end-of-file marker included, uses the fixture's `wait_file` (20 s). A timeout is a
  failure that names the step, and the group ends there.
- The pause script gives up after 180 s, more than the waits before the release can add up to, and
  writes `expired`. It also ends when its directory is gone. This is only a safety net against a stuck process.
- The group's EXIT handler, today only `int_stop_anchors`, first creates the "go on" file, then kills the
  recorded processes of this group that are still alive (`final-land`, broker, git, pause script, FIFO
  reader), then stops the anchors. This is local to the new file: no shared supervisor, and
  no permanent failure-injection tests.

What I expect from reading the code and from t2542_1, **not yet measured**: in the first three cases
the child is admitted **and** the landing still completes, without a record. In `reads_main` the landing
fails when it moves the branch, but leaves its files in the index of the main checkout, as if the other
task's work were being undone. The other task's commit itself should stay `intact` in every case where it merged,
because git moves `main` only when it still has the value git read at the start.

**How the result is pinned: per case.** A table at the top of the file holds one expected row for each case,
with what was measured:

| Field | Values |
|---|---|
| `child` | `admitted` or `refused` (step 5) |
| `landing` | `completed` or `failed` (did the old git still move `main`) |
| `other` | `intact` or `lost` (the other task's merge, as checked in step 7), or `refused` (it never merged) |
| `checkout` | `clean` or `mixed` (the main checkout afterwards) |

The test compares every case with its own row. The gaps follow from the row and are not set by hand:

- **child gap** of a case: `open` when `child=admitted` and `landing=completed`, otherwise `closed`;
- **checkout gap** of a case: `open` when `checkout=mixed`, otherwise `closed`;
- **lost work** of a case: `open` when `other=lost`, otherwise `closed`. It does not depend on the checkout: a
  clean checkout can stand on a history without the other task's commit.

An open gap prints `KNOWN GAP: <case>: …`. When a case differs from its row, the test fails, names the case and
the field, and says to update that row and to tell t2510_9. So a fix that closes one path and leaves another
open shows as exactly that.

When the probe could not force `reads_main`, its row is the single word `unmeasured`: the case is not run, and
the test prints `NOT MEASURED: two merges colliding in the main checkout`. All three gaps of that case are then
`unmeasured`. `starts_late_main` has a row of its
own and never fills this one. No other case may be `unmeasured`.

The last lines are a summary for the rollout, one for each gap and one for all together: `open` when any case is open; otherwise
`unmeasured` when a case is; `closed` only when every case was measured and is closed. So lost work in one
case is enough to keep the whole result from being `closed`. For t2510_9,
`unmeasured` counts as **not closed**: the gate then needs your explicit acceptance, as for `open`.

**What the gap costs**, for your decision in t2510_9: when `writes_linked` really admitted a child, the case goes
on. The late child is finished and the parent lands again. Asserted: whether that landing works, and that
the first landing's commit, the late child's commit and the other task's commit are all still in their branches. When the child was refused, this part does not run and the test says so; the case can still
pass, as `closed`.

### 4. Report the result

- Final Implementation Notes: the table criterion → assertion (AC1 to AC9; for a criterion that is
  about skill text, the existing render test by name), and for each case its measured row and gaps, with the
  summary (`open`, `closed` or `unmeasured`).
- `./ait note 2510_9 --from 2510_8`: the same results per case in plain words, and the summary, what a crash must hit for the gap to
  open, what it costs, and that t2542_1's gate failed, so it offers no ready fix.
- `./ait note 2510_11 --from 2510_8`: where the table is.

### 5. When the run finds a defect

All sibling tasks are archived, so a defect is fixed here, with its own assertion, and recorded in the
plan. **Limit:** a fix that changes a rule, a lock, a stored record or an answer other code reads is not
made silently: I stop and ask you. The session-death gap itself is not fixed here; t2510_9 decides.
An unrelated defect gets its own bug task.

### 6. After the implementation

Step 9 (Post-Implementation): review, commit by path as `test: … (t2510_8)`, verify, archive, push.

## Verification

- `bash tests/test_integration_e2e.sh` passes; each group also passes alone (by name).
- `bash tests/run_shell_test.sh tests/test_integration_e2e.sh` reports no leftovers, and no process of
  the test is alive afterwards, also after the deliberate failure in the pre-phase.
- The test can fail. On scratch copies of the framework, each of these must turn it red:
  - the archive script completes the parent with its last child;
  - `final-land` skips the check of the children;
  - `ensure` cuts from the target instead of the base;
  - `followup-route` answers `child` for `risk_mitigation`;
  - a commit is added to the integration branch between verification and landing, and the test takes the
    new tip as `--source` without verifying again (row 10 must notice).
- Determinism: the four `death` groups 20 times in a row, and once under CPU load, with the same rows and
  `released` every time.
- `shellcheck tests/test_integration_e2e.sh`.
- `bash tests/test_integration_undeclared_paths.sh` passes: this is the evidence for AC9.
- Still green: `test_integration_final_merge.sh`, `test_integration_start_check.sh`,
  `test_integration_followup_routing.sh`, `test_task_workflow_integration.sh`. The tests copy the working
  tree's scripts, and another session has uncommitted edits there (monitor and sitrep files), so a failure is first
  compared with a copy of the last commit.

## Risk

### Code-health risk: low
- The `death` cases pin when git runs its hooks and filters, which another git version may change; the test would then fail although the framework is fine · severity: low (residual — addressed by inline pre-phase pause_points_probe) · → mitigation: inline pre-phase pause_points_probe

### Goal-achievement risk: low
- The `reads_main` pause is read from git's code and never tried. If it cannot be forced, the only case where two merges collide in the main checkout stays unmeasured, and is reported as `unmeasured`, never as closed · severity: low (residual — addressed by inline pre-phase pause_points_probe) · → mitigation: inline pre-phase pause_points_probe
- The full run may find a defect whose fix is larger than a test task should carry · severity: low · → mitigation: none (limit in step 5)

### Planned mitigations
- timing: pre-phase | name: pause_points_probe | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: the unproven reads_main pause and the dependence on git's hook timing | desc: try the three git pause points and the end-of-file signal in a throwaway repository before writing the session-death test
