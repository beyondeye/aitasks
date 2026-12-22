---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [testing, tui]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2503
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-22 09:08
updated_at: 2026-12-22 16:36
completed_at: 2026-12-22 16:36
archival_id: arc_a258702b243f0bd1
---

## Origin

Spawned from t2517_2 during Step 8b review.

## Upstream defect

- `tests/test_frozenagent_app.py:2897` — `QuitClosesStandinTests.test_a_refused_close_settles_through_the_scheduled_timer` is flaky. It raises `textual.css.query.NoMatches: No nodes match '#fa-header' on _ViewerScreen()` when it queries the header before the screen has mounted, and it failed about 1 run in 3 in isolation.

## Diagnostic context

The first full Python suite run for t2517_2 (`bash tests/run_all_python_tests.sh`, pytest-xdist lane) failed on this one test only. The module imports none of the modules t2517_2 changed (`archive_iter`, `trail_discovery`, `stats_data`, `history_data`, `sitrep_refresh`). Re-running the single test (`python3 -m pytest -q tests/test_frozenagent_app.py -k test_a_refused_close_settles`) three times gave 1 failure and 2 passes. The next two full suite runs PASSED. Observed on 2026-12-21, at tree `ab88c656d` plus uncommitted work, on a loaded box (1-minute load average up to ~7).

## Suggested fix

Wait for the stand-in viewer screen to finish mounting (for example `await pilot.pause()` / a settled-state wait on `#fa-header`) before the test, or the code under test, queries `#fa-header`. Then check whether the app itself can query the header before mount in production, which would make this a real race rather than a test-only one.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-22T10:27:49Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-22T12:37:18Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-22T14:35:28Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-22T14:35:57Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:c8c5e2d515a5c042

> **✅ gate:risk_evaluated** run=2026-12-22T14:35:57Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2600/risk_evaluated_2026-12-22T14:35:57Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-22T14:36:23Z status=pass attempt=1 type=human
>
> Note: archival:arc_a258702b243f0bd1
