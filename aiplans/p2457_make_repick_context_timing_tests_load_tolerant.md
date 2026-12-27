---
Task: t2457_make_repick_context_timing_tests_load_tolerant.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2457: make the repick-context tests tolerate load and a stray `/tmp/.git`

## Context

`tests/test_repick_context.py` fails now and then in the 4-worker Python lane and
passes alone. Two separate causes (t2643's requirement is merged into this task):

**A. A transient `/tmp/.git`.** Codex's bwrap sandbox creates `/tmp/.git` around
each sandboxed command (already recorded in `tests/test_goengines_export_integrity.sh:428`
and `aidocs/framework/go_engine.md:263`). No repository test creates it, so there is
no test to give "its own directory". `check_store_root()`
(`.aitask-scripts/lib/repick_context.py:213`) correctly refuses a store below any
`.git`. `scratch_base()` in the tests checks for `.git` once and then prefers
`$TMPDIR`, which is under `/tmp`, so the refusal can hit at any later moment:
- `prepare_context` returns `store_in_repo` (t2643, and the t2524_4 note);
- `sweep()` returns 0 without doing anything (`_sweep_locked`, `except StoreError`).
  `SweepTests::test_failed_rollback_leaves_the_entry_ineligible` has no wall-clock
  wait at all, so this is its likely cause. That is inferred: the original failure
  message was not recorded.

**B. Fixed wall clocks.** With `BUDGET = 5` a stalled build leaves the publish child
`PUBLISH_RESERVE - REAP_SLICE` = 0.75 s to start Python and rename. The tests also
use a 4 s marker wait, a 6 s cleanup wait and a 0.6 s elapsed slack.

Outcome: the tests no longer depend on `/tmp` or on how fast a child starts, and
still catch the same product bugs. **No product code changes**; the `store_in_repo`
check stays as it is.

## Files to change

- `tests/test_repick_context.py`
- `tests/test_repick_context_cli.sh`
- `tests/test_frozen_reopen_live.sh`
- `aidocs/framework/testing_conventions.md`

`tests/test_prior_session_context_procedure.sh` has the same scratch loop but carries
another session's uncommitted edits (its file is named in the t2580 plan). It is not
edited here; step 6 covers it.

## Implementation

### Pre-phase (risk mitigations)

1. [confirm_sweep_cause] Before any edit, run the unmodified
   `test_failed_rollback_leaves_the_entry_ineligible` repeatedly from a scratch copy:
   once with `.git` toggling above a scratch store, once under one-CPU starvation
   alone. Expected: only the `.git` case fails it. If starvation alone fails it, the
   inferred cause is incomplete: stop and revise this plan with the real message.

### Main steps

1. **Scratch location** (`scratch_base`, line 122). Take an optional `candidates`
   argument. Default order: `/dev/shm`, `/var/tmp`, then `$TMPDIR`,
   `tempfile.gettempdir()`. The first two are outside the roots the sandbox marks;
   where they are missing or read-only (macOS, inside a sandbox) it falls back as
   today. Say why in the docstring. `tests/test_agent_restore.py` uses `trc.Base` and
   `trc.scratch_base()`, so it gets this fix with no edit.
   - `test_scratch_base_skips_a_checkout` would now pass without testing anything
     (`/dev/shm` always wins). Pass it explicit candidates: the fake checkout's `tmp`
     and a clean directory, and assert that the clean one is chosen.
   - Add a test that the default order puts `$TMPDIR` / the default temp dir last.

2. **Generous hang guards.** `CHILD_TIMEOUT = 60` replaces the 10 / 15 / 30 s
   `subprocess` timeouts, and `wait_for` defaults to 60 s. Both return as soon as the
   condition holds, so a passing run is no slower. `CleanupTokenTests` and the others
   use the default instead of 4 s.

3. **Tests with no injected stall** use `LONG_BUDGET = 60`: healthy, healthy small
   pipe, publish spawn error, record mismatch, oversized record, existing staging,
   reused nonce. Drop `assertLess(elapsed, BUDGET)` in `test_healthy`.

4. **Tests with an injected stall** go through one `Base` helper,
   `run_stalled(record, *, build_stall=None, publish_stall=None, at_stall=None, token=None)`:
   - It tries budget scales `(1, 3, 9)`, so 5, 15, 45 s, and scales
     `rc.PUBLISH_RESERVE` with them (patched in-process). Injected delays become
     `STALL = 300`, far above any budget; the coordinator kills the child at its deadline.
   - It wraps `rc._run_child` to record, per child, whether it timed out and whether
     it had reached its stall: `(staging / "capture").is_dir()` when the build child
     returns, and the existing `PUBLISH_MARK` file for publish.
   - **The only reason to retry:** a child timed out *before* reaching its injected
     stall (or `at_stall` did not finish during the stall). Any other result, right or
     wrong, is returned at once, so a wrong reason is never retried away. If no
     scale reaches the stall, the test fails and prints what each child did.
   - Each retry uses a fresh store directory, so the previous attempt's detached
     cleanup cannot touch it.
   - It returns `ok, reason, token, elapsed, budget`. Elapsed is asserted with
     `elapsed <= budget * 1.6`. A bug that gave each child its own budget would take
     about 1.75 × budget or more, so the bound still catches it.
   - Users: `test_stalled_build_…`, `test_stalled_publish_…`, `test_both_slow_…`,
     `test_after_rename_timeout_…`, `test_collision_during_publish_stall`.
     `test_input_handoff_stall_on_small_pipe` gives the same result at any speed, so it
     only takes the new `STALL` and elapsed bound.

5. **Order by events instead of sleeps.**
   - `test_collision_during_publish_stall`: `at_stall` (a helper thread waiting for the
     mark) renames the foreign handoff into place. `rc.spawn_detached` is patched to
     record its arguments; the test asserts `--published-too`, then runs that discard
     through the real CLI **to completion** before checking that the foreign handoff is
     intact. This replaces `time.sleep(0.3)`, which could pass before the discard had
     looked at the handoff.
   - `test_second_sweep_exits_while_lock_is_held`: delay `STALL`; exit 0 and no mark
     are the proof. Drop the 3 s bound.
   - `test_deadline_ends_the_sweep`: delay `STALL`; `-SIGALRM` is the proof. Drop the
     4 s bound.

6. **Shell twins.** In `test_repick_context_cli.sh:57` and
   `test_frozen_reopen_live.sh:162` use the order `/dev/shm /var/tmp "${TMPDIR:-}" /tmp`,
   with a one-line reason. For `test_prior_session_context_procedure.sh`: if it is clean
   by then, make the same edit (and add it to the file list first); otherwise send its
   owner task an `./ait note` with the one-line change.

7. **Doc.** Add a short rule to `aidocs/framework/testing_conventions.md`: a fixture
   that must have no `.git` above it does not belong under `/tmp` or `$TMPDIR`
   (reason, and `scratch_base()` as the helper to reuse); and a timing test may retry
   only when a child missed its injected stall, never on a wrong result.

### Post-phase (risk mitigations)

1. [check_shm_leftovers] List `/dev/shm` and `/var/tmp` before and after the test runs.
   A passing run must leave no `repick_ctx_*`, `ctx_sweep_*`, `repick_cli.*` or
   `ait_reopen_ctx_*` directory of its own; fix the cleanup if one remains. Remove only
   directories these runs created.

## Verification

All controls run on copies in the session scratch directory. Nothing creates `.git` in
the real `/tmp`.

- **Before / after, cause A:** `TMPDIR=<scratch>/fake/tmp` while a helper toggles
  `<scratch>/fake/.git`. The current file must fail with `store_in_repo`, and
  `test_failed_rollback…` must fail too; the new file must pass.
- **Before / after, cause B:** run pinned to one CPU (`taskset`) with busy loops on that
  same CPU only, so the rest of the machine is unaffected. The current file must fail,
  the new one must pass.
- **The tests still catch bugs** — each mutant of a scratch copy of `repick_context.py`
  must fail its test: publish gets a fresh budget (both-slow); discard ignores the token
  (collision); capture committed after the transcript stage (stalled build); a sweep
  without its deadline.
- `python3 -m pytest tests/test_repick_context.py tests/test_agent_restore.py`;
  `bash tests/test_repick_context_cli.sh`; `bash tests/test_frozen_reopen_live.sh` where
  its tmux guard allows it (say so if it does not); `shellcheck` on both scripts.
- Three full runs of `bash tests/run_all_python_tests.sh` in the default lane, one after
  another, reading the `PYTHON SUITE:` line.

Not covered: `TestContextBuildDeadline` in `tests/test_agent_restore.py` has a similar
0.6 s slack. It is not in this task and has not been reported as flaky; it will be
offered as a follow-up.

Then Step 9 (Post-Implementation): review, commit, archive t2457 (t2643 is folded in).

## Risk

### Code-health risk: low
- Fixtures move to `/dev/shm`, which the `TMPDIR` leftover guard does not see, so a killed run can leave a small directory there · severity: low (residual — addressed by inline post-phase check_shm_leftovers) · → mitigation: inline post-phase check_shm_leftovers

### Goal-achievement risk: low
- The cause of the `SweepTests` flake is inferred, not observed; if it is wrong, that test would still flake · severity: low (residual — addressed by inline pre-phase confirm_sweep_cause) · → mitigation: inline pre-phase confirm_sweep_cause

### Planned mitigations
- timing: pre-phase | name: confirm_sweep_cause | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: inferred cause of the SweepTests flake | desc: Reproduce the unmodified SweepTests failure with a toggling .git and under starvation alone, before editing
- timing: post-phase | name: check_shm_leftovers | type: test | priority: low | effort: low | inline_risk: low | added_complexity: low | addresses: fixtures outside the TMPDIR leftover guard | desc: Compare /dev/shm and /var/tmp before and after the runs and fix any leftover directory
