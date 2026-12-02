---
Task: t2412_run_live_tmux_tests_outside_tmux.md
Base branch: main
Output branch: main
plan_verified: []
---

# Plan: Run the five live tmux tests outside tmux (t2412)

## Context

Sitrep item c256 (test-health) tracks five live tmux tests that earlier
verification (t2175_2, t2175_4, t2211_2) left unrun. They arm real `pane-died`
cleanup hooks, so `require_clean_ait_server` in `tests/lib/tmux_isolation.sh`
refuses (exit 2) inside tmux or while the dedicated `-L ait` server has panes.

Preflight already done in this session:
- `$TMUX` is unset (this session is not inside tmux).
- The `-L ait` server (sessions `_ait_control`, `animeless`) was killed at the
  user's explicit request. `tmux -L ait list-panes -a` now reports no server.
- Repository commit: `95f617310b6b2dcabd8be4d611920f2aae2bb82c`; tmux 3.6a.

No code changes. This task only runs tests and records the results.

## Steps

1. Re-check the preflight right before running, because something may restart
   the `-L ait` server meanwhile: `$TMUX` unset, and
   `tmux -L ait list-panes -a` shows no panes. If panes are back, stop and ask.
   Leave `AIT_LIVE_TMUX_TEST_FORCE` unset.
2. Run each test from the repo root in order, one at a time (they share the
   `-L ait` precondition, so no parallelism). Capture the full output to a
   scratchpad log per test, plus its exit status, and keep going after a failure:
   ```bash
   bash tests/test_freeze_engine_live.sh
   bash tests/test_restore_flows_live.sh
   bash tests/test_frozen_agents_acceptance.sh
   bash tests/test_cleanup_rule_parity.sh
   bash tests/test_sitrep_window_hook_live.sh
   ```
   Before each run, confirm `tmux -L ait list-panes -a` is still empty. A test
   that leaves the server behind would make the next one refuse with exit 2,
   and that is a result to report, not a reason to skip.
3. If any of the first three fails, also run
   `bash tests/test_frozen_standin_spike.sh` and record its result to
   separate a tmux-baseline failure from a framework failure.
4. An exit 2 from the guard counts as "refused", not "failed". Record it as
   such and report it, and don't retry with `AIT_LIVE_TMUX_TEST_FORCE`.

## Recording results

- Append a `## Results` section to the task file
  (`aitasks/t2412_run_live_tmux_tests_outside_tmux.md`). It gets one row per
  test with its exit status and PASS/FAIL summary line, plus the commit, the
  tmux version and the platform (macOS, Darwin 24.6.0). Commit it with
  `./.aitask-scripts/aitask_task_commit.sh`.
- For each failing test, create a follow-up task (type `bug` or `test`)
  containing the failing output excerpt, and link it from the results table.
- Sitrep item c256 is not in this checkout's sitrep store (`.aitask-sitrep/`
  holds only c1–c3), so it lives on the other PC. The task's results section
  and its Final Implementation Notes carry the report. The final message tells
  the user to update c256 there; the sitrep harvest on that machine picks up
  this task's wrap-up.

## Verification

- Every one of the five tests has a recorded exit status and summary line,
  taken verbatim from its output.
- The results section in the task file is committed.
- Each failure has a follow-up task that the results table links to.

## Step 9 (Post-Implementation)

Current-branch profile (`fast`). After review, archive t2412 and its plan per
the Step 9 workflow.

## Risk

### Code-health risk: low
None identified. No code changes, only test runs and a task-file update.

### Goal-achievement risk: low
None identified. The guard precondition is already met. A failure or refusal
is a valid outcome, and the plan records it and files a follow-up for it.

## Final Implementation Notes

- **Actual work done:** The five tests ran one at a time from a plain terminal
  (`$TMUX` unset), with the `-L ait` server stopped at the user's request and
  zero panes before and after each test. Four passed: freeze engine 110/110,
  restore flows 100/100, frozen agents acceptance 160/160, cleanup rule parity
  87/87. `test_sitrep_window_hook_live.sh` failed 4/8. The standin spike was not
  needed because the first three passed. The results table is in the task file
  (`## Results`).
- **Deviations from plan:** Two diagnostic runs were added beyond the plan, and
  neither changes the recorded verdict. (1) The hook test was rerun with
  `TMPDIR=/tmp` and passed 8/8, which isolates the failure to the fixture's
  socket path. (2) The sibling `tests/test_sitrep_window_live.sh`, which is not in
  scope, was run to check whether it has the same defect. It does, and it hung
  in case C. It was stopped after 37 minutes and left no processes or fixture
  dirs behind.
- **Issues encountered:** The macOS AF_UNIX `sun_path` limit (the t1729 / t2142
  class). `mktemp -d "${TMPDIR:-/tmp}/…"` plus `pwd -P` (which adds `/private`)
  produced a 110-byte socket path. The failure is vacuous-pass-prone: with no
  server, empty compares to empty and passes.
- **Key decisions:** The test fix was not applied here. This task only runs
  tests, so the fix went to follow-up t2413 (`upstream_defect`), which also
  suggests a fail-fast server-start check and a sweep of the other `*live*.sh`
  tests.
- **Upstream defects identified:** `tests/test_sitrep_window_hook_live.sh:51-55`
  and `tests/test_sitrep_window_live.sh:80-83`: the TMUX_TMPDIR socket path
  exceeds the macOS sun_path limit. Filed as t2413.
- **Sitrep c256:** Not present in this checkout's `.aitask-sitrep/` (c1–c3 only).
  Report these results on the machine that holds c256.
