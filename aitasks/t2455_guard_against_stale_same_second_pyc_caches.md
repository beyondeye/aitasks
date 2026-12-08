---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [tests]
gates: [risk_evaluated]
anchor: 2418
followup_kind: upstream_defect
created_at: 2026-12-08 10:22
updated_at: 2026-12-08 10:22
---

## Origin

Spawned from t2442 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/repick_context.py` — the repo's `.pyc` validation is mtime+size only, so a same-second same-size edit (a rename of equal length) leaves a stale cache that silently runs old code in tests and in production TUIs alike.
- (cross-reference only) `tests/run_all_python_tests.sh` — an xdist (loadfile) run hangs at 99% after a worker crash. It is already owned by in-flight t2438; do not re-fix it here.

## Diagnostic context

`SweepTests::test_failed_rollback_leaves_the_entry_ineligible` in `tests/test_repick_context.py` failed deterministically. The committed code and test were both correct.

- `.aitask-scripts/lib/__pycache__/repick_context.cpython-314.pyc` was written 82.7 ms *before* the last edit of `repick_context.py`, in the same second and at the same size. The edit swapped `_restore_quarantined` → `_abandon_quarantined` at line 511; the two names have equal length.
- CPython's default (timestamp) pyc validation compares only the integer-second mtime and the size, so it accepted the stale cache.
- `dis` of the loaded `_remove_judged` showed `LOAD_GLOBAL _restore_quarantined` at line 511.
- With `PYTHONPYCACHEPREFIX=<scratch>` the module passed 57/57. Deleting the cache file fixed it.

A repo-wide scan found no other instance. Its criterion: the pyc header's mtime and size equal the source's, but the pyc file's own mtime_ns is older than the source's.

The hazard is generic. It hits any agent edit tool that rewrites a file in the same second as an import that compiled it, and stays latent until the next edit changes the size.

## Suggested fix

Options:

- A cheap detector in the test runner and/or `ait setup`. It would walk the framework's `__pycache__`, flag (and remove) caches matching the criterion above, and warn.
- Have the Python test runner set `PYTHONPYCACHEPREFIX` to a per-run directory, so tests never read cached bytecode.
- Use checked-hash pycs (`py_compile`, `--invalidation-mode checked-hash`) for the framework.

Weigh the cost and coverage of each (tests only vs production TUIs) before choosing.
