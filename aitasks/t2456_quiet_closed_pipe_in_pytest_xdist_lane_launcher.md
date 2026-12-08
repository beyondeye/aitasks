---
priority: low
effort: low
depends: []
issue_type: enhancement
status: Ready
labels: [testing]
gates: [risk_evaluated]
anchor: 2414
followup_kind: review_finding
created_at: 2026-12-08 10:26
updated_at: 2026-12-08 11:07
---

## Context

Review finding from t2438 (disposition: follow-up). t2438 added
`tests/lib/pytest_xdist_lane.py`, which `tests/run_all_python_tests.sh` uses
for its parallel lane instead of `python -m pytest`. The launcher calls
`pytest.main(args, plugins=[WorkerCrashGuard()])` directly. That skips the
`BrokenPipeError` handling in pytest's CLI entry point,
`_pytest/config/__init__.py` `console_main()`.

## Observed (t2438, pytest 8 / Python 3.14 venv)

Closing stdout after the first line, for example `... | head -1`:

- `python -m pytest <file> -v`: exits 1 and prints nothing on stderr.
- `python tests/lib/pytest_xdist_lane.py <file> -v`: prints a
  `BrokenPipeError: [Errno 32] Broken pipe` traceback and exits **120**,
  because Python's shutdown flush of stdout fails again.

Both exit statuses are non-zero, so the suite verdict is unaffected and this
cannot produce a false green. Only the noise and the exit code differ.

## Do

- In `pytest_xdist_lane.py`'s `__main__` block, mirror `console_main()`:
  - wrap `pytest.main(...)` and a following `sys.stdout.flush()` in
    `try/except BrokenPipeError`;
  - in the handler, `os.dup2` a devnull fd over `sys.stdout.fileno()` and
    exit 1.
- Keep the plugin registration as it is.
- Add a check, for example in `tests/test_python_runner_worker_crash.sh` or a
  small dedicated test. It runs the launcher on a trivial passing file with
  stdout closed early, and asserts exit 1 with no traceback on stderr, matching
  `-m pytest`. Run `-m pytest` the same way as a pre-fix comparison.
