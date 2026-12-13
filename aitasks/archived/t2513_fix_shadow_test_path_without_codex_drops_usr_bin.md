---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [codex, shadow, testing]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2392
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-13 15:08
updated_at: 2026-12-13 22:57
completed_at: 2026-12-13 22:57
---

## Origin

Spawned from t2392_5 during Step 8b review.

## Upstream defect

- `tests/shadow_approval_stub.py:87-91` — `path_without_codex` drops every PATH directory holding a `codex`. On a host where codex is installed in `/usr/bin` (a system package), that removes `/usr/bin` itself, so the `#!/usr/bin/env bash` wrapper cannot find `bash` and exits 127. 34 tests in `test_shadow_approval.py` / `test_shadow_rule_apply.py` / `test_shadow_q_harness.py` fail this way at HEAD.
- `tests/test_screenshots_session_live.py` (`AgentsDatasetTests.test_the_shipped_multi_pane_recipes_replay`) — the `sitrep_window` recipe fails at step 2 (`'harvest' never appeared within 30s`) at HEAD too. The cause was not diagnosed.

## Diagnostic context

t2392_5's full Python suite (`bash tests/run_all_python_tests.sh`) ended `PYTHON SUITE: FAILED (exit=1)` with 36 failures, none from that change:
- The same 34 shadow failures reproduce on a clean `git archive HEAD` tree.
- Example: `CheckTests.test_bad_pattern_exits_2` gets `127 != 2`. Running `./.aitask-scripts/aitask_shadow_approval.sh check --pattern 'not json' …` directly exits 2 as expected, so the wrapper itself is fine and the test environment is not.
- `CheckTests.setUp` builds `PATH=path_without_codex([self.bin])`. On the host, `/usr/bin/codex` exists (a system-package install), alongside the user's wrapper at `~/.local/state/omarchy/agent-accounts/bin/codex`, so `/usr/bin` is filtered out of PATH entirely.
- The screenshots replay failure also reproduces on the clean HEAD tree when run alone (`-k test_the_shipped_multi_pane_recipes_replay`). Every other recipe in that run staged. Only `sitrep_window` failed, at its second step waiting for `harvest`.

## Suggested fix

- **Shadow stub:** hide codex without removing whole system directories. For example, build a scratch bin dir of symlinks to everything the wrapper needs except `codex`, or keep `/usr/bin` and shadow `codex` with a stub that exits "not found", as the tests intend.
- **Screenshots:** diagnose separately. It may belong to the owner of the `sitrep_window` recipe (`website/screenshots/`) rather than this task.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-13T19:45:17Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-13T20:43:10Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-13T20:57:29Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:a7347cd8d0aa3821

> **✅ gate:risk_evaluated** run=2026-12-13T20:57:29Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2513/risk_evaluated_2026-12-13T20:57:29Z-risk_evaluated-a1.log`
