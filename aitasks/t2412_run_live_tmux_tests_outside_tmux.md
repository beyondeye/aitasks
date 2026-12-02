---
priority: medium
effort: low
depends: []
issue_type: test
status: Implementing
labels: [tests, tmux, frozen_agents, sitrep]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_5
created_at: 2026-12-02 10:22
updated_at: 2026-12-02 10:35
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

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-02T08:35:31Z status=pass attempt=1 type=human
