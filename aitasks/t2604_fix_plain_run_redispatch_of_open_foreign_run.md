---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [task-workflow, gates]
gates: [risk_evaluated]
anchor: 600
followup_kind: upstream_defect
created_at: 2026-12-22 16:27
updated_at: 2026-12-22 16:27
---

## Origin

Spawned from t2510_12 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/gate_orchestrator.py:795` — the plain run's dispatch loop re-dispatches a gate whose run is still open. That happens when its verifier writes its result under another gate's name with the run's id. The loop goes on until the backstop (6 dispatches in the case 15 fixture), and run ids built within one second collide. Case 15 of `tests/test_gate_fresh_attempt.sh` pins the current behaviour.

## Diagnostic context

While t2510_12 added `ait gates run --fresh-attempt`, a characterization run recorded before any edit showed the plain run's behaviour for a verifier that exits 0 and appends `pass` under gate `g_test` with its own run id (`aitask_gate.sh append <id> g_test pass run=$3`):

- `reconcile_terminal` reads the run's status by run id alone (`_current_run_status(file, run_id)`), sees the foreign `pass`, and returns without writing a terminal for `g_build`.
- `aitask_gate.sh append --only-if-running` (`_gate_run_is_running`) also matches the run id alone, so even a guarded terminal would be a no-op.
- `g_build`'s run therefore stays `running` (`gl.live_run` sees it open), and the next loop iteration dispatches it again: 6 invocations and 6 report lines `  g_build: pass (attempt 1)` in one call.
- The ledger ends with 6 pairs of `gate:g_build … status=running` / `gate:g_test run=<same id> status=pass`, and run ids built in the same second collide.

The fresh attempt handles this case: gate-filtered reads, `_foreign_run_gates`, `verdict=error` and a close under the run's own id. The plain run was deliberately left unchanged in t2510_12, and test case 15 pins its current output.

## Suggested fix

Make the plain run's reconciliation read gate-filtered (`_current_run_status(file, run_id, gate)`, already available) and close a run another gate wrote under its id with an engine `error`, as `_reconcile_fresh` does. Possibly also make `_gate_run_is_running` gate-aware. Update case 15 of `tests/test_gate_fresh_attempt.sh` to the fixed expectations.
