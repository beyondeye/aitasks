---
Task: t2551_fix_tmux_run_async_reap_aborted_by_second_cancel.md
Worktree: aiwork/t2551_fix_tmux_run_async_reap_aborted_by_second_cancel
Branch: aitask/t2551_fix_tmux_run_async_reap_aborted_by_second_cancel
Base branch: main
Output branch: main
---

## Implementation

1. [x] Extend `TestRunAsyncContract` in `tests/test_tmux_exec.py` with event-controlled regression cases using a real child. Hold its observed `wait()` open after the gateway kills it and cancel the gateway during that wait. Cover both an initial caller cancellation and a real timeout. Verify that the gateway stays pending while cleanup is held, then propagates `CancelledError` after the observed reap finishes.
2. [x] Reuse the real-timeout fixture without an extra cancellation. Cover a child that fills its stdout pipe and a child that spawns a descendant holding stdout open. In the first case, hold the initial `communicate()` until the timeout and verify the pipe is paused. In both cases, assert the gateway closes local stdout and reaps the direct child before returning `(-1, "")`. In the inheritance case, keep the descendant alive until after the gateway returns. Bound the checks and release the fixtures even on failure. Confirm the repeated-cancellation and stdout regressions fail on the original code.
3. [x] Update `TmuxClient.run_async` in `.aitask-scripts/lib/tmux_exec.py`. Use one cleanup path for timeout and cancellation. Kill the direct child once, preserving the handling of `ProcessLookupError`. Close the local stdout pipe with `proc._transport.get_pipe_transport(1).close()` when the transport exists. Keep private `Process._transport` access in this cleanup branch. Await `proc.wait()` inline in a retry loop. Catch each `CancelledError` from the wait, retain the first caller cancellation, and retry with a fresh `proc.wait()` coroutine. After the wait completes, propagate the saved cancellation or return `(-1, "")` for an ordinary timeout.
4. [x] Verify shutdown through `asyncio.run()` with the gateway in a controlled wait on a real child. Run the probe in a separate interpreter with a wall-clock timeout. Trigger shutdown while the first reap wait is pending, then let the retry observe the real child exit. Assert the gateway's observed wait completed and its child had return code `-9` before the gateway propagated cancellation. Give the probe a fallback reap so a failing control still collects its child.
5. [x] Run the focused regressions, the tmux gateway suite, and the status server suite. Run the paused-stdout, inherited-stdout, and shutdown checks on CPython 3.12. Use Step 9 for landing, archival, and lock release after review and commit.

## Verification evidence

On CPython 3.12.16, a real subprocess filled the stdout pipe. After SIGKILL, its return code was already `-9` while a previously started `proc.wait()` remained pending. A probe through the current gateway reproduced the same hang on timeout. Draining stdout released the wait and the gateway returned `(-1, "")`.

Closing the local stdout transport released the direct-child wait on CPython 3.12.16 in both a paused-pipe probe and an inherited-pipe probe. In the second probe, the descendant was still alive when the wait returned.

On CPython 3.12.16, `asyncio.run()` shutdown cancelled a pending shielded cleanup task. Repeated shields immediately raised `CancelledError` until the control probe hit its retry cap. A second bounded probe with a real child showed that a terminal guard let the gateway propagate cancellation while the child's return code was still unset. Retrying `proc.wait()` inline completed the wait and observed return code `-9` before propagating cancellation.

The main checkout now has a concurrent edit to `tmux_exec.py`. Implement and review this task in the linked worktree above to keep the approved change scoped to this task.

## Risk

### Code-health risk: low

None identified.

### Goal-achievement risk: low

None identified.

## Post-Review Changes

### Change Request 1 (2026-12-16 12:44)

- **Requested by user:** Bound the entire regression scenario, including fixture teardown and event-loop shutdown.
- **Changes made:** Run each of the four new regression scenarios in a separate interpreter with an eight-second process timeout.
- **Files affected:** `tests/test_tmux_exec.py`

## Final Implementation Notes

- **Actual work done:** Unified timeout and cancellation cleanup in `TmuxClient.run_async`. It kills the direct child, closes the local stdout transport and retries `proc.wait()` inline until the reap completes. The first cancellation then propagates, or an ordinary timeout returns `(-1, "")`.
- **Deviations from plan:** The four regression scenarios now have an eight-second subprocess deadline that also covers teardown and event-loop shutdown.
- **Verification:** All four regressions failed against the original implementation and passed after the fix on CPython 3.12.16. The shutdown probe observed return code `-9` before cancellation propagated. Injected stalls in teardown and shutdown both failed at the subprocess deadline. The tmux gateway and status-server suites passed all 201 tests on Python 3.14.
- **Key decisions:** Closing local stdout releases paused and inherited pipes. The inline wait also handles cancellation during interpreter shutdown without a separate wait task.
- **Documentation review:** No documentation changed.
- **Upstream defects identified:** None
