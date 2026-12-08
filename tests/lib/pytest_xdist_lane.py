"""Run the pytest-xdist lane with a worker-crash guard (t2438).

tests/run_all_python_tests.sh runs its parallel lane through this file instead
of `python -m pytest`. The arguments are pytest's, unchanged.

Why it exists: the lane passes `--max-worker-restart 0`, because restarting a
crashed worker hangs xdist's loadfile scheduler. With restarts off, a worker
that dies while running a test turns that test into a failure — but a worker
that dies with no test to blame (during collection, say) makes xdist stop the
lane, print "no tests ran" and exit 0. That would read as a green run.

The guard is decided on xdist's own event, not on printed text: the controller
calls `pytest_testnodedown(node, error)` for every worker that goes down, with
`error` set only when the worker died rather than shut down cleanly. If any
worker went down with an error and the session would otherwise exit OK (or
"no tests collected"), the guard changes the exit status to "tests failed" and
says why in the terminal summary. pytest returns `session.exitstatus` after the
`pytest_sessionfinish` hooks, which is what makes the change stick.

The plugin is registered on the controller only (`pytest.main(plugins=...)`);
the workers never see it, and only the controller receives the event.
"""
import os
import sys

# `python -m pytest` puts the current directory first on sys.path; running a
# script puts the script's own directory there instead. Restore the `-m` shape:
# popen workers inherit the controller's sys.path, and tests/lib on it would
# let a test with a broken sys.path bootstrap pass here and fail elsewhere
# (t1236). Under safe_path (-P / PYTHONSAFEPATH) neither adds an entry.
if not getattr(sys.flags, "safe_path", False):
    sys.path[0] = os.getcwd()

import pytest  # noqa: E402  (after the sys.path repair above)


class WorkerCrashGuard:
    """Fail the session when any xdist worker went down with an error."""

    def __init__(self):
        self.down = []

    @pytest.hookimpl(optionalhook=True)
    def pytest_testnodedown(self, node, error):
        if error:
            gateway = getattr(node, "gateway", None)
            self.down.append((getattr(gateway, "id", "?"), str(error)))

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session, exitstatus):
        if self.down and session.exitstatus in (
                pytest.ExitCode.OK, pytest.ExitCode.NO_TESTS_COLLECTED):
            session.exitstatus = pytest.ExitCode.TESTS_FAILED

    def pytest_terminal_summary(self, terminalreporter):
        if not self.down:
            return
        workers = ", ".join(f"{wid} ({err})" for wid, err in self.down)
        terminalreporter.write_sep(
            "=", f"worker-crash guard: worker(s) went down: {workers} — "
            "the lane counts as FAILED even if no test failed")


if __name__ == "__main__":
    sys.exit(int(pytest.main(sys.argv[1:], plugins=[WorkerCrashGuard()])))
