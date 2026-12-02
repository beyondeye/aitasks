---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: test
status: Done
labels: [tests, tmux, frozen_agents, sitrep]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_5
created_at: 2026-12-02 10:22
updated_at: 2026-12-02 18:35
completed_at: 2026-12-02 18:35
---

Run the five live tmux tests tracked in sitrep item c256 (test-health). Earlier verification left them unrun:

- t2175_2 named the freeze engine, restore flows, and frozen agents acceptance tests.
- t2175_4 and t2211_2 named the cleanup rule parity test.
- t2211_2 named the sitrep window hook test.

The tests arm real `pane-died` cleanup hooks. The guard in `tests/lib/tmux_isolation.sh` exits 2 when run inside tmux or while there are panes on the dedicated `-L ait` server.

## Run the tests

1. Use a plain terminal on the other PC before starting ait there. Verify that `$TMUX` is unset and that `tmux -L ait list-panes -a` shows no panes. If that machine already has an ait session, finish and save its work before clearing the server.
2. Run these from the repository root. Keep each exit status and summary, and continue through the list if a test fails.

   ```bash
   bash tests/test_freeze_engine_live.sh
   bash tests/test_restore_flows_live.sh
   bash tests/test_frozen_agents_acceptance.sh
   bash tests/test_cleanup_rule_parity.sh
   bash tests/test_sitrep_window_hook_live.sh
   ```

3. If any of the first three fails, run `bash tests/test_frozen_standin_spike.sh` and include its result to help distinguish a tmux baseline failure from a failure in the framework.

Leave `AIT_LIVE_TMUX_TEST_FORCE` unset so the preflight checks run.

## Completion

Record each test's PASS or FAIL summary, the repository commit, and the tmux version. If a test fails, file a follow-up with the output and link it from the results. Report the results back to sitrep item c256.

## Results

Run on 2026-12-02 on macOS (Darwin 24.6.0), tmux 3.6a, at commit
`95f617310b6b2dcabd8be4d611920f2aae2bb82c`. The terminal was not inside tmux
(`$TMUX` unset). The `-L ait` server was stopped before the run, and each test
started and ended with zero panes on it. `AIT_LIVE_TMUX_TEST_FORCE` was unset.

| Test | Exit | Summary | Time |
|---|---|---|---|
| `tests/test_freeze_engine_live.sh` | 0 | PASS — `Passed: 110 / 110`, `ALL TESTS PASSED` | 45s |
| `tests/test_restore_flows_live.sh` | 0 | PASS — `Passed: 100 / 100`, `ALL TESTS PASSED` | 79s |
| `tests/test_frozen_agents_acceptance.sh` | 0 | PASS — `Passed: 160 / 160`, `ALL TESTS PASSED` | 89s |
| `tests/test_cleanup_rule_parity.sh` | 0 | PASS — `Passed: 87 / 87`, `ALL TESTS PASSED` | 10s |
| `tests/test_sitrep_window_hook_live.sh` | 1 | FAIL — `Results: 4 passed, 4 failed, 8 total` → follow-up t2413 | 1s |

The first three passed, so `tests/test_frozen_standin_spike.sh` was not needed
and was not run.

**`test_sitrep_window_hook_live.sh` failure.** This is a test-fixture defect on
macOS, not a framework failure. The test puts `TMUX_TMPDIR` under `$TMPDIR` and
resolves it with `pwd -P`, so the private socket path is 110 bytes, over
macOS's ~104-byte AF_UNIX limit. Every tmux call failed with `File name too long`,
and the 4 "passes" compare empty output to empty output. A diagnostic rerun with
`TMPDIR=/tmp` on the same machine and commit gave `Results: 8 passed, 0 failed,
8 total`, so the test body, and the hook behaviour it checks, holds. The sibling
`tests/test_sitrep_window_live.sh` (not in this task's list) has the same defect
and hangs in case C. Both are covered by t2413.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-02T08:35:31Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-02T16:33:31Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-02T16:35:27Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:fe74b2c279fff3c7

> **✅ gate:risk_evaluated** run=2026-12-02T16:35:27Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2412/risk_evaluated_2026-12-02T16:35:27Z-risk_evaluated-a1.log`
