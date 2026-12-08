---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [frozen_agents, session_persistence]
gates: [risk_evaluated]
anchor: 2392
followup_kind: upstream_defect
created_at: 2026-12-08 11:01
updated_at: 2026-12-08 11:01
---

## Origin
Spawned from t2392_2 during Step 8b review.

## Upstream defect
- `tests/test_repick_context.py:697` — `CleanupTokenTests::test_collision_during_publish_stall`
  waits a fixed `wait_for(mark.exists, 4.0)` wall clock for the publish child to
  reach its stall, under the same short `BUDGET` the build itself runs in.
- `tests/test_repick_context.py:1050` — `SweepTests::test_failed_rollback_leaves_the_entry_ineligible`
  is time-sensitive in the same way.

Both are t2392_1's tests. Under the Python runner's default parallel lane
(`-n 4 --dist loadfile`) each failed intermittently (about one run in five in
the t2392_2 session: `1 failed, 865 passed`), while `tests/test_repick_context.py`
alone passed 57/57 in five consecutive isolated runs.

## Diagnostic context
From the t2392_2 plan (`aiplans/archived/p2392/p2392_2_*.md`, Final Implementation
Notes → Issues encountered):
- Neither `.aitask-scripts/lib/repick_context.py` nor `tests/test_repick_context.py`
  was modified by t2392_2; the failures reproduce only under parallel load.
- Earlier in the same session the SweepTests failure also showed up in a single
  checkout because of a stale `__pycache__/repick_context.cpython-314.pyc`
  (same-second mtime as the source). That cause was ruled out for the later
  failures — the cache had been deleted — so these are load-dependent timing.

## Suggested fix
Make the waits load-tolerant: derive stall/marker deadlines from the test's
seam delays (e.g. wait as long as the injected delay allows, not a fixed 4 s),
widen `BUDGET` where the test only needs "the child reached the stall", and
assert ordering through markers rather than elapsed time. Verify with several
runs of `bash tests/run_all_python_tests.sh` under the default 4-worker lane.
