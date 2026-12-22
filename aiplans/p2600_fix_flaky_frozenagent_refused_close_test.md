---
Task: t2600_fix_flaky_frozenagent_refused_close_test.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2600: Stop frozen-viewer poll timers from ticking into a torn-down screen

## Context

`QuitClosesStandinTests.test_a_refused_close_settles_through_the_scheduled_timer`
fails intermittently with `NoMatches: No nodes match '#fa-header' on _ViewerScreen()`.
The task suspected a query before mount. Measurement says otherwise: it is a
**teardown** race.

- Looped in 12 processes, 51 of 663 runs failed. In all 12 recorded failures the
  app had `_running=False` and the screen was already closed but still on the stack.
- The test ends with a second `q`, which starts a new 50 ms close poll. When
  teardown is slow, that poll passes the patched 0.2 s grace inside it:
  `_poll_close` → `_finish` → `_set_note` → `_refresh_header` → `query_one` raises.
- Textual 8.2.7 `App._shutdown` sets `_running = False`, prunes the screens
  (`_close_all`), stops the app's timers (`_close_messages`), and only then
  dispatches `Unmount`. So `FrozenAgentApp.on_unmount`, which stops the timers
  for exactly this reason, runs too late.
- **Production:** a normal quit is not exposed. `App.exit()` sets `_exit`, and
  Textual's `Timer._tick` returns early on it. `run_test` shuts down without
  `exit()`, so this is a test-visible defect. The fix still belongs in the app,
  whose teardown guard does not do what its comment says, and waiting for mount
  in the test would not help.

## Implementation

1. **`.aitask-scripts/frozenagent/frozenagent_app.py`**: add one helper beside
   `on_unmount`, and use it for all four poll timers:

   ```python
   def _start_poll(self, key: str, poll: Callable[[], None]) -> None:
       """Run `poll` every POLL_INTERVAL until its timer is stopped.

       Textual removes the widgets before it stops the app's timers and
       dispatches `Unmount`, so a tick can land on a screen with no header.
       `is_running` goes false before any widget is removed.
       """
       def tick() -> None:
           if self.is_running:
               poll()

       self._op_timers[key] = self.set_interval(POLL_INTERVAL, tick)
   ```

   Call sites: `_watch_until_settled`, `_start_restore`, `action_drop`,
   `action_quit`. Each keeps its own state dict and callback. The callbacks are
   synchronous, so shutdown cannot begin between the check and the query.
   Correct the `on_unmount` comment: it releases the handles; the tick guard is
   what covers shutdown. Add the `Callable` import.

2. **`tests/test_frozenagent_app.py`**: add a deterministic regression test
   covering the four routes (settle watch, restore, drop, close), one subtest
   each. It ticks **inside the vulnerable interval**, not after `run_test` exits:
   by then `Unmount` has run, so a guard activated too late, in `on_unmount`,
   would pass too.
   - Wrap `app.set_interval` on the instance to keep the real callback.
   - Wrap `app._close_all` on the instance: await the original, then call the
     callback past every grace, recording any exception. This is after the
     widgets are gone and before `Unmount` is dispatched.
   - Prove the position: at that moment the route's key is still in
     `app._op_timers`, which `on_unmount` clears.
   - Expect no exception, an unchanged `_header_note`, exactly one captured
     callback, and that the window was reached. If a Textual upgrade renames the
     private `_close_all`, the last check fails instead of passing vacuously.

   The existing flaky test stays as it is: no added sleeps or waits.

Nothing else changes. Both files are clean in the shared checkout, so other
sessions' uncommitted edits are not involved.

## Verification

- **Negative controls**, on scratch copies of the app module (not the shared
  checkout). Every subtest must fail under each:
  1. no guard: drop the `is_running` check;
  2. late guard: replace it with a flag that `on_unmount` sets.
- `python -m pytest -q tests/test_frozenagent_app.py`: whole module passes.
- Repeat the 12-process, 40 s loop that gave 51/663 failures: expect 0.
- `bash tests/run_all_python_tests.sh`: read the final `PYTHON SUITE:` line.

Then Step 8 (review, commit) and Step 9 (Post-Implementation: gates, archival,
push). Work is on the current branch, so there is no merge or worktree cleanup.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.

## Post-Review Changes

### Change Request 1 (2026-12-22 16:15)
- **Requested by user:** The regression test's `set_interval` wrapper took two positional arguments only, so under `TEXTUAL=debug` Textual's own CSS-monitor interval (`name=`) raised `TypeError` before the test reached shutdown.
- **Changes made:** Reproduced (4 of 4 subtests). The wrapper now forwards every argument, and the test ticks only the callbacks whose timers are in `app._op_timers`, so Textual's own intervals are ignored.
- **Files affected:** `tests/test_frozenagent_app.py`

### Change Request 2 (2026-12-22 16:27)
- **Requested by user:** The callback-count assertion ran inside the shutdown hook, so a missing timer raised there and left the app half shut down for the following subtests.
- **Changes made:** Reproduced by suppressing the settle timer. The hook now only records; the count is asserted after the `run_test` block.
- **Files affected:** `tests/test_frozenagent_app.py`

## Final Implementation Notes
- **Actual work done:** Added `FrozenAgentApp._start_poll`, whose tick does nothing once `is_running` is false, and moved all four poll timers (settle watch, restore, drop, close) onto it. Corrected the `on_unmount` comment. Added `test_no_poll_runs_once_shutdown_has_removed_the_widgets`, which ticks each poll after the widgets are removed and before `Unmount`.
- **Deviations from plan:** The test ticks only callbacks whose timers are in `app._op_timers`, instead of every captured interval (Change Request 1), and asserts nothing inside the shutdown hook (Change Request 2).
- **Issues encountered:** The task's pre-mount diagnosis was wrong; the failure is a teardown race. It did not reproduce in 32 plain runs, only under load (51 of 663 looped runs, then 0 of 657 with the fix). The full suite reported 2 failures in `tests/test_board_dialog_run_dispatch.py`, which another session was editing at the time; both pass on clean HEAD, on HEAD plus this change, and in the live tree afterwards. The full suite was not rerun after the two test-only review rounds; the module was (128 passed).
- **Key decisions:** The guard lives in the tick, not in `on_unmount`, because Textual dispatches `Unmount` after it removes the screens. A normal quit was never exposed: `App.exit()` sets `_exit`, and Textual's timer checks it.
- **Documentation review:** No documentation changed
- **Upstream defects identified:** None
