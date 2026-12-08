---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [monitor, task_workflow]
gates: [risk_evaluated]
anchor: 2414
followup_kind: upstream_defect
created_at: 2026-12-08 11:07
updated_at: 2026-12-08 11:07
---

## Origin

Spawned from t2438 during Step 8b review.

## Upstream defect

- pytest-xdist 3.8.0 `xdist/scheduler/loadscope.py` `remove_node` — under `--dist loadfile/loadscope` re-queues a crashed worker's whole workload, units it already finished included; the replacement worker is handed one of those as an empty batch and never asks for more work, so the lane hangs (third-party; worked around in t2438 with `--max-worker-restart 0`, and the control in `tests/test_python_runner_worker_crash.sh` reports when it is fixed upstream).
- `.aitask-scripts/monitor/minimonitor_app.py` (`_publish_filter_loop`, `_read_shared_filter`) — untargeted server-option calls flagged by the routing test; already resolved by t2442 (4a4ee5222). Listed for completeness, no action needed.

## Diagnostic context

From t2438's Final Implementation Notes:

- A scheduler trace with a monkeypatched `LoadScopeScheduling` (xdist 3.8.0)
  shows the mechanism. `remove_node` re-queues the crashed node's whole
  workload, including file units it had already finished.
- The replacement worker receives `send_runtest_some([])`. A worker asks for
  more work only when a test completes, so it never asks again. The crashed
  file stays queued, the other workers shut down, and the run hangs at about
  96%.
- The hang is deterministic, not a load effect. It reproduces with a 7-file
  fixture in which one test calls `os._exit(3)`: `--dist loadfile` hangs every
  time, and `--dist load` finishes.
- `tests/run_all_python_tests.sh` passes `--max-worker-restart 0`, which avoids
  the hang.
  - The cost: files still queued at crash time do not run in that lane.
  - A collection-time crash is turned into a FAILED run by the controller-only
    guard in `tests/lib/pytest_xdist_lane.py`.
- `tests/test_python_runner_worker_crash.sh` runs an informational pre-fix
  control on every run. It prints `CONTROL: hang reproduced` while the defect
  exists, and `NOTE: xdist no longer hangs ...` once it is fixed.

## Suggested fix

This is third-party code, so there is nothing to patch locally. Check pytest-xdist's issue tracker for an existing report, and file one if none exists, with the minimal fixture from `tests/test_python_runner_worker_crash.sh`. When a fixed xdist release ships, upgrade it in the dev tier and confirm that the control prints `NOTE: xdist no longer hangs`. Then reconsider whether to keep `--max-worker-restart 0`, which also skips queued files after a crash.
