#!/usr/bin/env python3
"""The monitor's side of the sitrep maintenance steps (t2175_3, t2443).

The crash check and the refresh are steps of the maintenance pass
(`lib/maintenance_pass.py`), which a monitor or the status server starts.
What is left on the monitor is which project roots it hands to the pass; what
the pass does with them is pinned here at the caller-contract level (the
refresh's hard timeout must be at least budget + 15 s, so a kill can never
land inside a healthy run's write) and in full in `tests/test_maintenance_pass.py`.

Nothing here starts a process: the pass runs with a recorded executor.

Run: python3 tests/test_monitor_sitrep_refresh.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR / ".aitask-scripts"))
sys.path.insert(0, str(PROJECT_DIR / ".aitask-scripts" / "lib"))
sys.path.insert(0, str(PROJECT_DIR / "tests"))
os.environ.pop("TMUX", None)

import maintenance_pass as mp  # noqa: E402
import test_maintenance_pass as px  # noqa: E402
from monitor.monitor_shared import AgentMarksMixin  # noqa: E402


class _Host(AgentMarksMixin):
    def __init__(self, session_roots: dict):
        self._monitor = None
        self._session_root_map = dict(session_roots)
        self._roots = dict(session_roots)

    def _root_for_session(self, session):
        return self._roots.get(session)

    def _collect_marks_observation(self):
        return ({}, set(), True)


class RootsHandedToThePassTests(unittest.TestCase):
    def test_distinct_roots_of_the_ticks_sessions(self):
        host = _Host({"s1": "/a", "s2": "/a", "s3": "/c", "s4": "/b", "s5": None})
        *_rest, roots = host._maintenance_observation()
        self.assertEqual(roots, {"/a", "/b", "/c"})

    def test_no_sessions_no_roots(self):
        *_rest, roots = _Host({})._maintenance_observation()
        self.assertEqual(roots, set())


class SitrepStepsTests(px.PassCase):
    """One pass over roots with and without a store."""

    def setUp(self):
        super().setUp()
        self.a, self.c = self.b.root("ra"), self.b.root("rb")
        self.none = self.b.root("rc", store=False)

    def run_pass(self, roots, **kw):
        rec = self.rec(**kw)
        self.b.make(rec, roots).run()
        return rec

    def test_runs_once_per_distinct_root_with_a_store_only(self):
        rec = self.run_pass([self.a, self.a, self.none, self.c])
        self.assertEqual(
            [c["argv"][1:] for c in rec.calls if c["name"] == "refresh"],
            [["--root", r, "--budget", "60"] for r in (self.a, self.c)])
        self.assertEqual(
            [(c["argv"][1:], c["timeout"]) for c in rec.calls if c["name"] == "crashed"],
            [(["crashed", "--root", r], mp.NOMINAL["crashed"]) for r in (self.a, self.c)])

    def test_a_root_without_a_store_spawns_nothing(self):
        rec = self.run_pass([self.none])
        self.assertNotIn("refresh", rec.names())
        self.assertNotIn("crashed", rec.names())

    def test_the_caller_timeout_covers_budget_plus_margin(self):
        rec = self.run_pass([self.a])
        call = [c for c in rec.calls if c["name"] == "refresh"][0]
        budget = float(call["argv"][call["argv"].index("--budget") + 1])
        self.assertEqual(budget, 60.0)
        self.assertGreaterEqual(call["timeout"], budget + 15.0)
        self.assertEqual(mp.TIMING["refresh_overhead"], 15.0)

    def test_a_clamped_refresh_keeps_the_margin(self):
        # Slow earlier steps: whatever budget the refresh gets, its hard
        # timeout is still that budget plus the overhead.
        rec = self.run_pass([self.a], durations={
            "sessions_purge": "timeout", "reconcile": "timeout",
            "harvest": "timeout", "crashed": "timeout"})
        call = [c for c in rec.calls if c["name"] == "refresh"][0]
        budget = float(call["argv"][-1])
        self.assertLess(budget, 60.0)
        self.assertGreaterEqual(call["timeout"], budget + 15.0)

    def test_each_roots_crash_check_precedes_its_refresh(self):
        rec = self.run_pass([self.a, self.c])
        self.assertEqual(rec.names()[3:],
                         ["harvest", "crashed", "refresh", "crashed", "refresh"])

    def test_a_failing_root_does_not_stop_the_others(self):
        rec = self.run_pass([self.a, self.c], rc={"crashed": 1, "refresh": 1})
        self.assertEqual(rec.names().count("crashed"), 2)
        self.assertEqual(rec.names().count("refresh"), 2)

    def test_a_second_pass_inside_the_interval_runs_nothing(self):
        self.run_pass([self.a])
        self.b.clock.t += 300
        rec = self.run_pass([self.a])
        self.assertEqual(rec.calls, [])

    def test_a_running_pass_is_never_stacked(self):
        fd = mp.open_lock(mp.unit_base("sessions", self.b.sessions, px.KEY))
        self.addCleanup(os.close, fd)
        rec = self.run_pass([self.a])
        self.assertNotIn("refresh", rec.names())
        self.assertNotIn("crashed", rec.names())


if __name__ == "__main__":
    unittest.main(verbosity=2)
