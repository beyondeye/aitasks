---
Task: t2639_bounded_run_interrupt_test_needs_default_sigint.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2639: Make the bounded_run interrupt test independent of the inherited SIGINT

## Context

`test_keyboard_interrupt_kills_the_child` in `tests/test_bounded_run.py` checks that
`run_bounded` puts the SIGINT handler back after its cleanup shield
(`_shielded_kill` in `.aitask-scripts/lib/bounded_run.py`). It does this by asserting
that the handler is `signal.default_int_handler`.

Python installs that handler only when SIGINT is not ignored at start. A
non-interactive shell starts its `&` jobs with SIGINT ignored, so a suite started that
way always fails this test. The shield itself is correct: it restores `SIG_IGN`.

Reproduced on the current tree: the test passes with the default SIGINT. With
`trap '' INT` before the start, it fails and the other 32 tests in the file pass.

The assertion has a second weakness: a shield that always resets SIGINT to the default,
instead of restoring what was there, passes it. The fix must close both.

## Files to change

- `tests/test_bounded_run.py`

## Implementation

In `test_keyboard_interrupt_kills_the_child`:

1. Install the test's own local `interrupt` function as the SIGINT handler before the
   attempts, and restore the previous handler in the `finally`, next to the existing
   SIGALRM setup:

   ```python
        previous = signal.signal(signal.SIGALRM, interrupt)
        # Not the inherited handler: a shell's background job starts with SIGINT
        # ignored. Not the default one: a shield that only resets would pass.
        previous_int = signal.signal(signal.SIGINT, interrupt)
        try:
            with patch.dict(os.environ, {br.GRACE_ENV: "1"}):
                pid = self._run_until_started(call, check, (0.5, 1, 2, 4))
        finally:
            signal.signal(signal.SIGINT, previous_int)
            signal.signal(signal.SIGALRM, previous)
   ```

2. In `check`, assert the identity of that handler:

   ```python
            self.assertIs(signal.getsignal(signal.SIGINT), interrupt,
                          "the SIGINT shield was not restored")
   ```

`interrupt` raises `KeyboardInterrupt`, so a real Ctrl-C during the test still behaves
as before. `bounded_run.py` does not change.

An in-memory trial of both handler choices, with SIGINT default and ignored at start
(same result for both):

| shield | installs `default_int_handler` | installs `interrupt` |
|---|---|---|
| real code | pass | pass |
| never restores | fail | fail |
| always resets SIGINT to the default | **pass (missed)** | fail |

## Verification

Independent runs go in parallel, in one call:

1. The whole file with the default SIGINT: 33 pass.
2. The whole file with SIGINT ignored at start: 33 pass.
3. Negative controls on the committed test text, with the shield changed in memory only:
   "never restores" and "always resets SIGINT to the default". Each must fail with "the
   SIGINT shield was not restored", with SIGINT default and with SIGINT ignored.
4. After the test, the SIGINT handler is the one that was in place before it.

Then follow Step 9 (Post-Implementation) for gates, archival and cleanup.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.

## Final Implementation Notes
- **Actual work done:** `test_keyboard_interrupt_kills_the_child` installs its own `interrupt` function as the SIGINT handler, asserts that this exact handler is back after `run_bounded`, and restores the previous handler in its `finally`. `bounded_run.py` did not change.
- **Deviations from plan:** None. The file has 36 tests, not 33: t1343_5 added three while this task was in planning.
- **Files added during implementation:** None
- **Issues encountered:** The first plan installed `signal.default_int_handler`. Plan review pointed out that a shield which always resets SIGINT to the default would pass that version, and an in-memory trial confirmed it.
- **Key decisions:** A handler that is neither the inherited one nor the default makes the test independent of the starting state and tells a real restore from a reset. Verified with SIGINT default and ignored at start: 36 of 36 pass in both; the "never restores" and "always resets to the default" shields fail in both with "the SIGINT shield was not restored"; the previous handler is back after the test.
- **Documentation review:** No documentation changed
- **Upstream defects identified:** None
