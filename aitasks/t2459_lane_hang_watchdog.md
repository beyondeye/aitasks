---
priority: low
effort: medium
depends: []
issue_type: enhancement
status: Ready
labels: [monitor, task_workflow]
gates: [risk_evaluated]
anchor: 2414
followup_kind: risk_mitigation
created_at: 2026-12-08 11:20
updated_at: 2026-12-08 11:20
---

## Origin

Risk-mitigation ("after") follow-up for t2438, created at Step 8d after implementation landed.

## Risk addressed

goal-achievement — a self-hanging test still stalls the parallel lane

- `--max-worker-restart 0` removes the hang that **a worker crash** causes, which is the one observed and reproduced. A test that hangs on its own (a deadlock, a wait with no timeout) still stalls the lane indefinitely, and nothing bounds the lane's wall-clock time. · severity: medium · → mitigation: lane_hang_watchdog

## Goal

Bound non-crash hangs in `tests/run_all_python_tests.sh`'s parallel lane, so
that a self-hanging test fails the lane with a named reason instead of stalling
it forever, and the serial carve-out still runs afterwards. Candidate
approaches:

- an idle-output watchdog;
- a wall-clock cap;
- pytest-timeout added to the `ait setup --with-dev` tier.

Context from t2438:

- The parallel lane now runs through `tests/lib/pytest_xdist_lane.py`, a
  controller-only plugin launcher. A per-test or whole-session timeout can
  attach there, or go in through the dev tier.
- The watchdog must leave real slow tests alone. A full run takes about 37
  minutes at `-n 2` under heavy load, and individual live tests boot TUIs.
- The cleanup must kill the lane's whole process group. The runner's
  `tests/lib/tmpdir_guard.sh` already records the phase pgid.
- `tests/test_python_runner_worker_crash.sh` is the model for a real-xdist
  regression test.
