---
Task: t2438_fix_stale_test_guards_and_xdist_stall_after_worker_crash.md
Base branch: main
Output branch: main
---

# Plan: t2438 — fix three stale test guards and the xdist stall after a worker crash

## Context

t2426's full Python suite hit four defects outside its own change. I re-checked all
four at HEAD 3a607a439 and all four still occur:

1. `tests/test_shadow_disposition_surfaces.py` fails. Its SITES anchor
   `### Review the implementation` matches 0 lines because t2258_11 (3f3727f75)
   promoted that heading to `## Review the implementation` in
   `website/content/docs/workflows/shadow-agent.md`. The section still lists all
   three dispositions ("blocking first, then follow-up, then informational"), so
   the guard only needs the new anchor.
2. `tests/test_control_routed_explicit_targets.py` fails on two sites in
   `monitor/minimonitor_app.py`, both added by t2418:
   - `_publish_filter_loop` runs `["set-option", "-s", OPT, value]`
   - `_read_shared_filter` runs `["show-options", "-sqv", OPT]`

   Both are server options and need no target. **In-flight t2432 is already
   fixing this** in the shared checkout (uncommitted), so this task leaves it to
   t2432. See step 2.
3. `tests/test_metadata_writer_inventory.py` fails because
   `.aitask-scripts/lib/doc_review_record.py` (t2369) and
   `.aitask-scripts/aitask_skill_verify.sh` (t2430 landed it, so its owner is now
   in) are unclassified. Neither writes under `aitasks/metadata`:
   - `doc_review_record.py` reads `project_config.yaml` and the guide path. It
     writes only under `.aitask-gates/<task>/doc_review/`: the lock, the record
     and the snapshots.
   - `aitask_skill_verify.sh` reads `aitasks/metadata/profiles/*.yaml`. It writes
     only into its own `mktemp -d` (`$VERIFY_TMP`).

   Both therefore go in `PINNED_FILES` with a reason.
4. **The xdist stall is deterministic.** It is an xdist bug, not a load effect. I
   reproduced it with a 7-file synthetic fixture in which one test calls
   `os._exit(3)`:
   - `-n 4 --dist loadfile` hangs at 96% every time.
   - `--dist load` finishes.

   A scheduler trace (monkeypatched `LoadScopeScheduling`, xdist 3.8.0) shows the
   mechanism. `remove_node` re-queues the crashed worker's **whole** workload,
   including file units it had already finished. The replacement worker is handed
   one of those finished units, which is an **empty** batch. A worker asks for
   more work only when it completes a test, so it never asks again. The crashed
   file stays queued forever while the other workers shut down, and the serial
   carve-out never runs.

   `--max-worker-restart 0` ends the lane cleanly in 3–5 s at both `-n 2` and
   `-n 4`. It reports the crashed test as FAILED and exits non-zero. Because
   there is no replacement worker, the faulty re-queue path is never reached.
   The cost: files still **queued** when the crash happens are not run in that
   lane. Files already sent to live workers still finish. The run is already
   FAILED (a crash is a failure), and xdist names the crash in its summary.

   I chose this over a timing watchdog or per-test timeout, which the task
   suggested only as options:
   - it removes the actual trigger;
   - it is deterministic;
   - it needs no new dependency (pytest-timeout is not in the dev tier).

## Implementation steps

1. **`tests/test_shadow_disposition_surfaces.py`**: in `SITES`, change
   `(WEBSITE, "### Review the implementation")` to
   `(WEBSITE, "## Review the implementation")`. The prefix match cannot hit a
   `###` line, and the only `## Review the implementation` heading is at line 38.

2. **Defect 2 is dropped from this task: it is owned by in-flight t2432.**
   While this plan was being reviewed, t2432 (status Implementing: share the
   minimonitor key-hints mode) left uncommitted edits in the shared checkout's
   `tests/test_control_routed_explicit_targets.py`:
   - `TARGET_FREE` entries for `set-option -s` and `show-options -sqv`, matched
     as exact tokens;
   - a self-control test that server options pass and session (`-g`) options are
     flagged.

   It also adds `.aitask-scripts/monitor/shared_server_option.py`. With those
   edits the routing test passes (12 passed). This task does **not** edit,
   stage or commit that file, or `minimonitor_app.py`. The `_has_flag`
   cluster matcher in the earlier draft is withdrawn. It searched every constant
   token, including option values, so `list-panes -F -abc` would have been
   wrongly exempted. t2432's exact-token form avoids that. Step 8b records the
   disposition: owned by t2432, no follow-up needed.

3. **`tests/test_metadata_writer_inventory.py`**: add both files to the
   explicit `PINNED_FILES` set, each with a comment in the file's existing style:
   - `doc_review_record.py`: "reads project_config.yaml and the doc-update guide
     path; writes only its review record, lock and snapshots under
     `.aitask-gates/<task>/doc_review/` (t2369). Classified in t2438."
   - `aitask_skill_verify.sh`: "reads `aitasks/metadata/profiles/*.yaml` to
     enumerate render targets; writes only into its own `mktemp -d`. Classified
     in t2438."

4. **`tests/run_all_python_tests.sh`**:
   - Add `--max-worker-restart 0` to the parallel phase command, after
     `--dist loadfile` and before `"$@"`, so a caller can still override it.
   - Add a header paragraph in the existing "Parallel lane" comment block. It
     states the xdist defect (loadscope/loadfile crash re-queue hands the
     replacement worker an empty batch and the lane hangs, observed in t2426,
     reproduced in t2438). It also states the trade-off: a crash ends the lane,
     and files still queued are not run until the crash is fixed.
   - Leave the lane announcement line unchanged.

5. **`tests/test_python_runner_exit_status.sh`**: update `lane_vector` to append
   `--max-worker-restart\n0`. This one helper feeds every exact-argv assertion.
   Update the comment above `test_lane_argv_default_is_load_aware` to name the
   flag as the third pinned item, and why.

6. **New `tests/test_python_runner_worker_crash.sh`**: a real-xdist regression
   test, built on the same skeleton as `test_python_runner_exit_status.sh`
   (`asserts.sh`, a `mktemp -d` with a trap, `require_ait_python`).
   - **Skip gate**: SKIP, exit 0, unless the venv python can
     `import pytest, xdist`. The probe does not run the runner.
   - **Fixture**:
     - `test_a1.py` … `test_a4.py`: 3 fast tests each.
     - `test_zz_crash.py`: one class, `class PrecheckTests(unittest.TestCase)`,
       holding three methods:
       - `test_a_first` passes;
       - `test_b_crash` calls `os._exit(3)`;
       - `test_c_after` passes.

       The unittest base class is required. A plain `PrecheckTests` class
       collects zero tests, and module-level functions carry no class in their
       ids. Either way the node ids would not be the
       `test_zz_crash.py::PrecheckTests::<method>` form the status witnesses
       match. Sorting it last makes the crashing
       worker always hold finished units, which is the exact hang shape.
     - `test_board_header_row_live.py`: a serial carve-out basename, with one
       test that writes a marker file.
   - **Pinned environment, for both invocations below**: run each under
     `env -u PYTEST_ADDOPTS -u PYTEST_PLUGINS -u PYTEST_DISABLE_PLUGIN_AUTOLOAD`.
     Two inherited settings would otherwise mislead:
     - `PYTEST_ADDOPTS=--max-worker-restart=0` would end the control early and
       read as "the upstream hang is gone".
     - `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` leaves both imports working but stops
       xdist loading. pytest then rejects `-n` / `--dist` and exits 4 (verified).

     The skip gate's `import pytest, xdist` probe cannot see either.
   - Both commands below build their environment through one shell array,
     `PIN_ENV=(env -u PYTEST_ADDOPTS -u PYTEST_PLUGINS -u PYTEST_DISABLE_PLUGIN_AUTOLOAD)`,
     so the two cannot drift apart.
   - **Main case**: run `timeout 120 "${PIN_ENV[@]}" AIT_TEST_PARALLEL=1
     AIT_TEST_WORKERS=2 bash run_all_python_tests.sh --test-dir <fix>`. `AIT_TEST_PARALLEL=1` is forced because an inherited `0`
     would bypass the lane under test. Assert:
     - the output contains `parallel lane: -n 2 --dist loadfile`. This is
       positive evidence that the lane ran, so the case cannot pass vacuously on
       the serial path;
     - it did not time out (rc ≠ 124);
     - rc ≠ 0;
     - the last line is `PYTHON SUITE: FAILED (runner=pytest, …)`;
     - the output contains `crashed while running` and `test_b_crash`;
     - the carve-out marker exists, which proves the serial phase ran after the
       crash.
   - **Pre-fix control (informational, never fails the file)**: run the same pool
     (the five non-carved files) directly: `-m pytest <files> -v -n 2 --dist
     loadfile -p no:cacheprovider`, without the flag, under `timeout -k 5 20`,
     with the pinned environment **plus `PYTHONUNBUFFERED=1`**. The runner
     exports `PYTHONUNBUFFERED=1` but this direct call does not inherit it. A
     block-buffered pytest killed by `timeout` loses its unflushed stdout,
     including the `replacing crashed worker` line, so a reproduced hang would
     read as inconclusive. `timeout` is used without `--foreground`, so the
     signal goes to its whole process group and the idle replacement worker
     dies with the controller.

     **No survivor assertion in the test, by decision.** Worker cleanup relies
     on `timeout`'s documented process-group kill (TERM, then KILL after
     `-k 5`). Two earlier drafts tried to assert it, and both were wrong:
     - a name search misses the execnet workers, which run as
       `python -c "import sys;exec(eval(sys.stdin.readline()))"`;
     - `pgrep -g` also lists **zombies**, which stay in the group until they
       are reaped, already dead and immune to `kill`. That would make a clean
       run fail.

     A correct assertion would need its own process-state machinery for a
     control that is only informational. That is out of proportion, so the
     check is a one-off manual verification step (below) instead. Classify the result by **evidence**, never by exit
     code alone:
     - **Crash witnessed**: the output contains `replacing crashed worker`. Only
       xdist prints this, and only on its restart path after the intended
       `os._exit`. So it shows both that xdist loaded and that the crash
       happened.
     - rc 124 **and** crash witnessed: print `CONTROL: hang reproduced (xdist
       re-queue defect still present)`.
     - rc ≠ 124 **and** crash witnessed **and** `test_b_crash` failed **and**
       `test_c_after` passed: print `NOTE: xdist no longer hangs on this fixture — the
       --max-worker-restart 0 workaround can be revisited`. Only this outcome
       may claim the upstream fix.
     - Anything else: print `CONTROL INCONCLUSIVE: <reason>`, with rc and which
       witness is missing. This covers a usage error (rc 4), rc 124 with no
       crash witness (stalled before the crash), and a finish without
       `test_c_after`. It claims neither outcome.

     Status witnesses are matched as **status and full node id on one line**,
     because xdist's `-v` line prints the status first
     (`[gw1] [ 90%] PASSED <path>::PrecheckTests::test_c_after`). They are
     regexes applied with `grep -E`:
     - passed: `PASSED .*test_zz_crash\.py::PrecheckTests::test_c_after( |$)`
     - failed: `FAILED .*test_zz_crash\.py::PrecheckTests::test_b_crash( |$)`.
       This matches both the `-v` line and the short-summary `FAILED <nodeid>`
       line.

     This records whether the defect still exists without making the guard
     depend on an upstream bug, and a setup failure cannot pose as a result.
   - The main case's `crashed while running` / `test_b_crash` assertion is also
     its proof that xdist loaded and the intended crash happened. A setup
     failure (for example rc 4) fails the main case on that assertion. It cannot
     pass on rc ≠ 0 alone.

7. **`website/content/docs/development/_index.md`**: in the paragraph "What
   switches the parallel lane on", add one sentence: when a test crashes its
   worker process, the lane stops instead of restarting the worker, the crashed
   test is reported as failed, and test files not yet started are skipped until
   the crash is fixed. Current state only. I will not edit `CLAUDE.md`: its
   uncommitted hunks belong to another session, and its Testing section does not
   describe crash behaviour.

## Verification

- `pytest -q tests/test_shadow_disposition_surfaces.py tests/test_metadata_writer_inventory.py`: all green. The routing test is t2432's to land.
- `bash tests/test_python_runner_exit_status.sh`: all PASS.
- `bash tests/test_python_runner_worker_crash.sh`: PASS, and the control prints `CONTROL: hang reproduced`. Run it 3× to confirm the classification is stable.
- One-off manual cleanup check, not in the test: run the control command by hand as `timeout -k 5 20 … & ctl=$!; wait $ctl`. Then count **live** group members with `ps -eo pid=,pgid=,stat= | awk -v g=$ctl '$2==g && $3 !~ /^Z/'`, which excludes zombies. Expect no output. If anything is alive, report it rather than add an assertion.
- Negative check of the new test: with step 4's flag temporarily removed, the
  main case fails on the timeout (rc 124). This runs in an isolated copy of the
  runner, never by editing or restoring the shared worktree file.
- `shellcheck tests/run_all_python_tests.sh tests/test_python_runner_worker_crash.sh`
- `cd website && python3 check_links.py --build`, after the docs edit.
- Full suite `bash tests/run_all_python_tests.sh`: verdict line, with the failures it reports compared against the known load-only sitrep flakes.

## Risk

### Code-health risk: low
- The worktree is shared with in-flight t2432, which is editing `tests/test_control_routed_explicit_targets.py` and `minimonitor_app.py`. This task touches neither, and Step 8 commits by explicit path only. · severity: low · → mitigation: none
- The new real-xdist test starts worker processes. It takes about 5 s, plus up to 20 s for the control while the hang exists. It skips without the dev tier, and its skip gate does not run the code under test. · severity: low · → mitigation: none

### Goal-achievement risk: medium
- `--max-worker-restart 0` removes the hang that **a worker crash** causes, which is the one observed and reproduced. A test that hangs on its own (a deadlock, a wait with no timeout) still stalls the lane indefinitely, and nothing bounds the lane's wall-clock time. · severity: medium · → mitigation: lane_hang_watchdog
- After a crash, test files still queued are not run in that lane. The verdict is already FAILED, but how many tests went unrun shows only in xdist's pass/fail counts. · severity: low · → mitigation: none

### Planned mitigations
- timing: after | name: lane_hang_watchdog | type: enhancement | priority: low | effort: medium | inline_risk: medium | added_complexity: medium | addresses: goal-achievement — a self-hanging test still stalls the parallel lane | desc: Bound non-crash hangs in tests/run_all_python_tests.sh's parallel lane (idle-output watchdog, a wall-clock cap, or pytest-timeout in the dev tier) so the lane fails with a named reason and the serial carve-out still runs | created: t2459

## Step 9 (Post-Implementation)

Current-branch profile: commit the code with the `bug: … (t2438)` message and
commit the plan through `./ait git`, then archive per Step 9.

## Post-Review Changes

### Change Request 1 (2026-12-08 00:30)
- **Requested by user:** two review concerns, both verified before acting.
  1. (high) `--max-worker-restart 0` gives a false green when a worker dies
     during collection. Reproduced with xdist 3.8.0: the lane printed "no tests
     ran", xdist exited 0, and the runner ended `PYTHON SUITE: PASSED`. A
     mid-run crash was red only because xdist turns the crashed test into a
     failure; a collection crash has no test to blame. Valid.
  2. (low) `tests/test_python_runner_worker_crash.sh` kept going after a failed
     `mktemp -d`. The empty `TMP` resolved the fixture paths to `/fix` and
     `/carve_out_ran`. Valid.
- **Changes made:**
  - `tests/run_all_python_tests.sh`: new `run_lane_phase()`. The xdist lane's
    stdout is copied to a log through a FIFO with a known `tee` pid. Waiting on
    a process substitution needs bash 4.4, and the floor is 4.0. xdist's own
    `pytest_testnodedown` hook prints `[gwN] node down: <error>` for every
    errored worker and never for a clean shutdown. That line now fails the
    phase even when xdist exited 0, with a stderr notice naming it. The serial
    phase is unchanged and still runs.
  - Further `run_lane_phase()` details:
    - When the runner's stdout is a terminal and neither `PY_COLORS` nor
      `NO_COLOR` is set, it exports `PY_COLORS=1`, because pytest now writes to
      the FIFO, not the terminal.
    - If the FIFO cannot be created, it warns and runs the lane unchecked.
  - The test file has a new case, `test_runner_fails_a_collection_time_crash`.
    A module calls `os._exit` only in gw1 while it collects. The case asserts:
    - the lane ran;
    - `[gw1] node down:` was printed;
    - the runner's notice was printed;
    - the run did not time out and its rc ≠ 0;
    - the last line is the FAILED banner;
    - the carve-out marker exists.
  - The test file checks the result of `mktemp -d`. If it fails, the file prints
    FAIL and exits 1 before it writes anything.
  - Docs paragraph: one added sentence. A worker that dies while collecting
    tests fails the run too, even though no test failed.
- **Verification:**
  - Crash test: 14/14, run 3×. The control printed "hang reproduced" each time.
  - Contract test: 61/61.
  - Negative check, using an isolated runner copy with the node-down grep
    disabled: the collection case fails 3 assertions, including rc 0 →
    exit-nonzero and the banner. That is the false green, caught.
  - `TMPDIR=/nonexistent/x`: the test prints FAIL, rc 1, and neither `/fix` nor
    `/carve_out_ran` exists.
  - `run_shell_test.sh`: no TMPDIR leftovers.
  - `shellcheck -S warning`: clean.
  - Full suite: re-running.
- **Files affected:** tests/run_all_python_tests.sh, tests/test_python_runner_worker_crash.sh, website/content/docs/development/_index.md
- **Concern resolutions:** (1) fixed: runner node-down check, regression case and doc sentence; the page was re-reviewed (claims=ok). (2) fixed: mktemp result checked.

### Change Request 2 (2026-12-08)
- **Requested by user:** two review concerns about Change Request 1's text-based check. Both were verified as valid.
  1. (high) The capture could silently fail open, giving a false green:
     - the mkfifo fallback ran the lane unchecked;
     - a tee failure was ignored;
     - a grep read error counted as "no crash".
  2. (medium) The unanchored `node down:` regex matched ordinary output, for
     example a passing parametrized test whose id was
     `[gw1] node down: sample event`. That gave a false red, exit 1.
- **Changes made:** the FIFO, tee and grep check (`run_lane_phase()`) is removed
  entirely. The verdict now comes from xdist's own event, not from printed text:
  - New `tests/lib/pytest_xdist_lane.py`. The lane runs `"$PY"
    tests/lib/pytest_xdist_lane.py <args>` instead of `"$PY" -m pytest <args>`.
    It calls `pytest.main(args, plugins=[WorkerCrashGuard()])`, so the plugin
    exists on the controller only.
  - `WorkerCrashGuard` records `pytest_testnodedown(node, error)` whenever
    `error` is set. In `pytest_sessionfinish` (trylast) it sets
    `session.exitstatus` to TESTS_FAILED when that status was OK or
    NO_TESTS_COLLECTED. pytest returns `session.exitstatus` after the
    sessionfinish hooks (`_pytest/main.py` wrap_session).
  - A terminal-summary line names the workers that went down.
  - The launcher sets `sys.path[0]` to cwd, the same as `-m pytest`. A probe
    confirmed that the test-visible sys.path is identical to `-m pytest` in the
    controller and in a worker (t1236 bootstrap honesty).
  - `tests/test_python_runner_exit_status.sh`:
    - The stub `pytest` package now models the launcher's interface (`main`,
      `hookimpl`, `ExitCode`). Both entry points record the same way.
    - `STUB_PLUGIN_LOG` records the plugins each phase receives. A new
      assertion pins that the pool phase carries `WorkerCrashGuard` and the
      serial phase carries none.
  - `tests/test_python_runner_worker_crash.sh`:
    - The collection case now asserts the guard's own notice.
    - New case: a passing test whose id contains `[gw1] node down: sample event`
      must keep the run green (rc 0, PASSED banner, guard silent).
- **Verification:**
  - Crash test: 19/19 in each of 3 runs. The control reported "hang reproduced"
    each time.
  - Contract test: 62/62.
  - Isolation test: pass.
  - `run_shell_test.sh`: no leftovers.
  - shellcheck: clean.
  - Mutant (a), the lane back on `-m pytest`: the collection case fails 3
    assertions and the contract wiring pin fails.
  - Mutant (b), the guard ignoring `error`: the lookalike case fails 3
    assertions.
  - Docs page: text unchanged, claim re-checked against the new sources
    (claims=ok).
- **Files affected:**
  - tests/lib/pytest_xdist_lane.py (new)
  - tests/run_all_python_tests.sh
  - tests/test_python_runner_exit_status.sh
  - tests/test_python_runner_worker_crash.sh
- **Concern resolutions:**
  1. fixed. The text capture is gone; the verdict uses xdist's event, so no
     capture can fail open.
  2. fixed. No display text is matched. The lookalike regression case and
     mutant (b) back this.

### Change Request 3 (2026-12-08)
- **Requested by user:** one low concern, disposition follow-up. The launcher
  calls `pytest.main` directly and so bypasses the BrokenPipeError handling in
  pytest's `console_main()`.
- **Verified:** with stdout closed after the first line, `-m pytest` exits 1
  quietly. The launcher prints a BrokenPipeError traceback and exits 120, from
  the second failed flush at shutdown. Both exits are non-zero, so the verdict
  is unaffected.
- **Disposition:** follow-up, as the reviewer set it. Created t2456
  (enhancement, low/low, followup_kind review_finding) to mirror
  `console_main()`'s handler and add a closed-pipe check. No code change in
  t2438.

### Inbox note from t2442 (2026-12-08, advisory)
- **Defect 2 (routing test):** fixed and committed by t2442 in 4a4ee5222, which
  touched only tests/test_control_routed_explicit_targets.py. Verified: the file
  is clean in the checkout and passes 17/17 at HEAD. This task did not touch it.
  The Step 8b disposition is: landed by t2442, no follow-up.
- **SITES / PINNED_FILES edits:** t2442 confirmed they are this task's and left
  them alone. They are committed with this task.
- **t2442's full-suite stall at 99%:** t2442 ran the runner at HEAD, which
  predates `--max-worker-restart 0`, so the stall fits this task's defect 4. Its
  crash witness was not confirmed. Nothing further is needed here.

## Final Implementation Notes
- **Actual work done:**
  - Defect 1: in `test_shadow_disposition_surfaces.py`, the SITES anchor changed
    from `### Review the implementation` to `## Review the implementation`.
  - Defect 3: `doc_review_record.py` and `aitask_skill_verify.sh` were added to
    `PINNED_FILES` in `test_metadata_writer_inventory.py`, each with a comment
    stating its reason.
  - Defect 4, the hang fix: the lane passes `--max-worker-restart 0`.
  - Defect 4, the worker-crash guard:
    - The lane runs through the new `tests/lib/pytest_xdist_lane.py`, which
      calls `pytest.main(args, plugins=[WorkerCrashGuard()])`. The plugin
      exists on the controller only.
    - It fails the session on xdist's `pytest_testnodedown` event when that
      event carries an error and the session would otherwise exit OK or
      NO_TESTS_COLLECTED.
    - It never matches printed text.
  - Defect 4, tests and docs:
    - The stub contract test now models `main`, `hookimpl` and `ExitCode`. It
      pins the argv, now 62 assertions, and pins that only the pool phase
      carries the plugin.
    - New real-xdist test `tests/test_python_runner_worker_crash.sh` covers
      three cases: a mid-run crash, a crash during collection, and a test whose
      id looks like a worker-down line. It also runs an informational pre-fix
      control.
    - The development docs page gained two sentences.
- **Deviations from plan:**
  - Step 2 (the routing test) was dropped. The plan named t2432 as its owner;
    it was finally landed by t2442 in 4a4ee5222, and this task never touched
    that file.
  - The plan had only the restart flag. Review added the collection-crash guard
    in two rounds:
    - CR1 used a FIFO/tee text check. It was replaced because the capture could
      fail open and the regex produced false positives.
    - CR2 moved to the event-based plugin.
  - CR1 also added a `mktemp` check to the new test.
- **Issues encountered:**
  - The xdist hang is deterministic, not a load effect. The cause is
    `LoadScopeScheduling.remove_node`: it re-queues finished units, which hands
    the replacement worker an empty batch.
  - `--max-worker-restart 0` alone turns a collection-time crash into exit 0
    with "no tests ran"; review caught this. The guard plugin fixes it.
  - Full suite: 14063 passed, plus 66 in the serial carve-out. Only the two
    sitrep `SavedShortcutTests` load flakes failed, and both pass alone (7/7).
- **Key decisions:**
  - Remove the restart trigger rather than add a watchdog. Non-crash hangs are
    left to the `lane_hang_watchdog` after-mitigation.
  - Base the verdict on xdist's event, not output text.
  - The launcher keeps the `-m pytest` sys.path shape. A probe confirmed the
    test-visible sys.path is the same in the controller and in workers.
  - Closed-pipe traceback noise went to follow-up t2456 (review_finding), as the
    reviewer's disposition asked.
- **Documentation review:** `website/content/docs/development/_index.md` was
  reviewed with these results:
  - level=findings:1, prose=ok, reader=not-run (the page is untagged),
    claims=ok.
  - Claims were re-checked after each change request. The final basis is the
    runner, `pytest_xdist_lane.py` and the crash test.
  - Unresolved finding: the page has no `depth` field. That predates this task
    and is deferred to t2258_7, which audits every section `_index.md`. A note
    goes to t2258_7 at Step 8e.
- **Upstream defects identified:**
  - pytest-xdist 3.8.0 `xdist/scheduler/loadscope.py` `remove_node`: under
    `--dist loadfile/loadscope`, it re-queues a crashed worker's whole workload,
    including units already finished, so the replacement worker gets an empty
    batch and the lane hangs. This is a third-party defect, worked around here
    with `--max-worker-restart 0`, and the control in
    `tests/test_python_runner_worker_crash.sh` reports when it is fixed
    upstream.
  - `.aitask-scripts/monitor/minimonitor_app.py` (`_publish_filter_loop`,
    `_read_shared_filter`) — untargeted server-option calls flagged by the
    routing test; already resolved by t2442 (4a4ee5222).
