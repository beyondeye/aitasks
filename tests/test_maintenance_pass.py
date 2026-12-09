"""The maintenance pass: claims, schedule, deadlines, guards (t2443).

`lib/maintenance_pass.py` is the one implementation of the monitors' periodic
maintenance. These tests cover it at two levels:

* `Pass` with an injected clock and a recorded executor -- the scheduling
  arithmetic, order, guards and rotation, deterministically;
* the real CLI with stub helper scripts -- claims across processes, the
  deadline wrapper, lock descriptors, the status verb.

Run: python3 tests/test_maintenance_pass.py
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LIB = REPO / ".aitask-scripts" / "lib"
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(REPO / ".aitask-scripts"))

import maintenance_pass as mp  # noqa: E402

PASS_PY = str(LIB / "maintenance_pass.py")
KEY = "a1b2c3d4e5f60718"
KEY2 = "ffeeddccbbaa9988"


class Clock:
    def __init__(self, t: float = 1_000_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += seconds


class Recorder:
    """A recorded executor. ``durations`` maps a step name to how long the
    helper 'runs' (``"timeout"`` = it uses all it was given); ``rc`` maps a
    step name to its exit status; ``delay_after`` adds time after a step."""

    def __init__(self, clock: Clock, durations=None, rc=None, delay_after=None):
        self.clock = clock
        self.durations = durations or {}
        self.rc = rc or {}
        self.delay_after = delay_after or {}
        self.calls = []

    @staticmethod
    def name(argv) -> str:
        script = os.path.basename(argv[0])
        if script == "aitask_agent_marks.sh":
            return "marks_purge"
        if script == "aitask_agent_sessions.sh":
            return "sessions_purge"
        if script == "aitask_frozen.sh":
            return "reconcile"
        if script == "aitask_sitrep_refresh.sh":
            return "refresh"
        return "crashed" if argv[1] == "crashed" else "harvest"

    def __call__(self, argv, timeout, fds, *, share=False, slack=10.0):
        name = self.name(argv)
        self.calls.append({"name": name, "argv": list(argv), "timeout": timeout,
                           "fds": len(fds), "share": share, "at": self.clock.t})
        dur = self.durations.get(name, 0.0)
        self.clock.t += timeout if dur == "timeout" else min(dur, timeout)
        self.clock.t += self.delay_after.get(name, 0.0)
        return self.rc.get(name, 0)

    def names(self):
        return [c["name"] for c in self.calls]


class Bench:
    """A scratch world: stores, roots, an observation file."""

    def __init__(self, tmp: str):
        self.tmp = os.path.realpath(tmp)
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.cfg)
        self.sessions = os.path.join(self.cfg, "agent_sessions.json")
        self.marks = os.path.join(self.cfg, "agent_marks.json")
        self.clock = Clock()

    def root(self, name: str, store: bool = True) -> str:
        path = os.path.join(self.tmp, name)
        os.makedirs(os.path.join(path, ".aitask-sitrep") if store else path,
                    exist_ok=True)
        if store:
            Path(path, ".aitask-sitrep", "store.init").touch()
        return path

    def observed(self, *, complete: bool = True) -> str:
        fd, path = tempfile.mkstemp(dir=self.tmp, suffix=".tsv")
        with os.fdopen(fd, "w") as fh:
            if not complete:
                fh.write("INCOMPLETE\n")
            fh.write("ROOT\t/x\n")
        return path

    def make(self, rec: Recorder, roots=(), *, key=KEY, timing=None,
             complete=True, no_panes=False, sessions=None, marks=None,
             claims=True, runner="client", cls=mp.Pass):
        return cls(tmux_key=key, observed=self.observed(complete=complete),
                   roots=roots, runner=runner, no_panes=no_panes,
                   sessions_target=sessions or self.sessions,
                   marks_target=marks or self.marks,
                   timing=timing or mp.Timing(600.0, **mp.TIMING),
                   clock=self.clock, sleep=self.clock.sleep, executor=rec,
                   canon=os.path.realpath, scripts="/s", claims=claims)

    def record(self, unit: str, key=KEY, sessions=None, marks=None) -> dict:
        target = (marks or self.marks) if unit == "marks" else (sessions or self.sessions)
        return mp.read_record(mp.unit_base(unit, target, key))


class PassCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.b = Bench(self._tmp.name)

    def rec(self, **kw) -> Recorder:
        return Recorder(self.b.clock, **kw)


class OrderAndArgvTests(PassCase):
    def test_steps_run_in_order_with_todays_argv_and_timeouts(self):
        a, b = self.b.root("a"), self.b.root("b")
        rec = self.rec()
        p = self.b.make(rec, [b, a])
        self.assertEqual(p.run(), {"marks": "ran", "sessions": "ran"})
        self.assertEqual(rec.names(), [
            "marks_purge", "sessions_purge", "reconcile", "harvest",
            "crashed", "refresh", "crashed", "refresh"])
        by = {(c["name"], i): c for i, c in enumerate(rec.calls)}
        calls = rec.calls
        self.assertEqual(calls[0]["argv"][1:3], ["purge", "--observed"])
        self.assertEqual(calls[0]["argv"][0], "/s/aitask_agent_marks.sh")
        self.assertEqual(calls[1]["argv"][0], "/s/aitask_agent_sessions.sh")
        self.assertEqual(calls[1]["argv"][1:3], ["purge", "--observed"])
        self.assertEqual(calls[2]["argv"], ["/s/aitask_frozen.sh", "reconcile"])
        self.assertEqual(calls[3]["argv"], ["/s/aitask_sitrep_harvest.sh", "all"])
        self.assertEqual(calls[4]["argv"],
                         ["/s/aitask_sitrep_harvest.sh", "crashed", "--root", a])
        self.assertEqual(calls[5]["argv"],
                         ["/s/aitask_sitrep_refresh.sh", "--root", a, "--budget", "60"])
        self.assertEqual([c["timeout"] for c in calls],
                         [20.0, 20.0, 90.0, 300.0, 120.0, 75.0, 120.0, 75.0])
        self.assertTrue(by)

    def test_nominal_timeouts_are_the_monitors_values(self):
        from monitor import monitor_shared, sitrep_close
        self.assertEqual(mp.NOMINAL["marks_purge"], monitor_shared._MARKS_CMD_TIMEOUT)
        self.assertEqual(mp.NOMINAL["sessions_purge"], monitor_shared._MARKS_CMD_TIMEOUT)
        self.assertEqual(mp.NOMINAL["reconcile"], monitor_shared._FREEZE_ONE_TIMEOUT)
        self.assertEqual(mp.NOMINAL["harvest"], sitrep_close.HARVEST_ALL_TIMEOUT)
        self.assertEqual(mp.NOMINAL["crashed"], sitrep_close.HARVEST_CRASHED_TIMEOUT)
        self.assertEqual(mp.INTERVAL, 600.0)

    def test_one_failing_root_does_not_stop_the_next(self):
        a, b = self.b.root("a"), self.b.root("b")
        rec = self.rec(rc={"crashed": 1, "refresh": 2})
        self.b.make(rec, [a, b]).run()
        self.assertEqual(rec.names()[4:], ["crashed", "refresh", "crashed", "refresh"])
        self.assertIs(self.b.record("sessions")["ok"], False)

    def test_a_root_without_a_store_spawns_nothing(self):
        a = self.b.root("a")
        bare = self.b.root("bare", store=False)
        rec = self.rec()
        self.b.make(rec, [bare, a, a]).run()
        self.assertEqual(rec.names().count("crashed"), 1)
        self.assertEqual(rec.names().count("refresh"), 1)

    def test_the_observation_file_is_consumed(self):
        rec = self.rec()
        p = self.b.make(rec)
        path = p.observed
        p.run()
        self.assertFalse(os.path.exists(path))

    def test_lock_descriptors_follow_the_per_step_table(self):
        a = self.b.root("a")
        rec = self.rec()
        self.b.make(rec, [a]).run()
        table = {c["name"]: (c["fds"], c["share"]) for c in rec.calls}
        self.assertEqual(table, {
            "marks_purge": (1, False), "sessions_purge": (1, False),
            "reconcile": (1, False), "harvest": (2, False),
            "crashed": (2, False), "refresh": (2, True)})

    def test_claims_off_runs_everything_and_writes_nothing(self):
        a = self.b.root("a")
        rec = self.rec()
        self.b.make(rec, [a], claims=False).run()
        rec2 = self.rec()
        self.b.make(rec2, [a], claims=False).run()
        self.assertEqual(len(rec.calls), 6)
        self.assertEqual(len(rec2.calls), 6)
        self.assertFalse(os.path.exists(mp.claims_dir(self.b.sessions)))
        self.assertFalse(os.path.exists(mp.root_claims_dir(a)))
        self.assertEqual({c["fds"] for c in rec.calls}, {0})

    def test_no_tmux_key_runs_unclaimed(self):
        rec = self.rec()
        self.b.make(rec, key="").run()
        self.assertEqual(len(rec.calls), 4)
        self.assertFalse(os.path.exists(mp.claims_dir(self.b.sessions)))


class ClaimTests(PassCase):
    def test_fresh_until_exactly_one_interval(self):
        rec = self.rec()
        self.b.make(rec).run()
        first = len(rec.calls)
        claimed = self.b.record("sessions")["claimed_at"]
        self.b.clock.t = claimed + 599.9
        self.assertEqual(self.b.make(rec).run()["sessions"], "fresh")
        self.assertEqual(len(rec.calls), first)
        self.b.clock.t = claimed + 600.0
        self.assertEqual(self.b.make(rec).run()["sessions"], "ran")
        self.assertEqual(self.b.record("sessions")["claimed_at"], claimed + 600.0)

    def test_the_schedule_survives_a_change_of_runner(self):
        rec = self.rec()
        self.b.make(rec, runner="server").run()
        claimed = self.b.record("sessions")["claimed_at"]
        self.b.clock.t += 300
        self.assertEqual(self.b.make(rec, runner="client").run(),
                         {"marks": "fresh", "sessions": "fresh"})
        self.assertEqual(self.b.record("sessions")["runner"], "server")
        self.assertEqual(self.b.record("sessions")["claimed_at"], claimed)

    def test_a_held_lock_means_busy(self):
        base = mp.unit_base("sessions", self.b.sessions, KEY)
        fd = mp.open_lock(base)
        self.addCleanup(os.close, fd)
        rec = self.rec()
        self.assertEqual(self.b.make(rec).run()["sessions"], "busy")
        self.assertEqual(rec.names(), ["marks_purge"])
        self.assertIs(mp.lock_held(base), True)

    def test_invalid_and_future_records_are_due(self):
        base = mp.unit_base("sessions", self.b.sessions, KEY)
        os.makedirs(os.path.dirname(base))
        for body in ("not json", "[]", json.dumps({"claimed_at": "x"}),
                     json.dumps({"claimed_at": True}),
                     json.dumps({"claimed_at": self.b.clock.t + 3600})):
            with self.subTest(body=body):
                Path(base + ".json").write_text(body)
                rec = self.rec()
                self.assertEqual(self.b.make(rec).run()["sessions"], "ran")
                self.b.clock.t += 700

    def test_an_unusable_claim_directory_fails_open(self):
        # The claims directory's parent is a FILE: makedirs fails.
        marks = os.path.join(self.b.tmp, "plain", "agent_marks.json")
        Path(self.b.tmp, "plain").mkdir()
        Path(self.b.tmp, "plain", "maintenance-claims").write_text("in the way")
        rec = self.rec()
        self.assertEqual(self.b.make(rec, marks=marks).run()["marks"], "ran")
        self.assertIn("marks_purge", rec.names())

    def test_a_lock_that_is_not_a_regular_file_fails_open(self):
        base = mp.unit_base("marks", self.b.marks, KEY)
        os.makedirs(base + ".lock")
        rec = self.rec()
        self.assertEqual(self.b.make(rec).run()["marks"], "ran")

    def test_schedule_reads_the_records(self):
        env = {"AITASKS_AGENT_SESSIONS_FILE": self.b.sessions,
               "AITASKS_AGENT_MARKS_FILE": self.b.marks,
               "AITASKS_FROZEN_DIR": os.path.join(self.b.cfg, "frozen")}
        old = {k: os.environ.get(k) for k in env}
        os.environ.update(env)
        self.addCleanup(lambda: [os.environ.pop(k) if v is None
                                 else os.environ.__setitem__(k, v)
                                 for k, v in old.items()])
        self.assertIsNone(mp.schedule(KEY, now=self.b.clock.t)["due_at"])
        self.b.make(self.rec(), complete=False).run()
        claimed = self.b.record("sessions")["claimed_at"]
        got = mp.schedule(KEY, now=self.b.clock.t)
        self.assertEqual(got["due_at"], claimed + 600.0)
        self.assertEqual(got["sweep_pending"], {"marks": True, "sessions": True})
        self.assertIsNone(mp.schedule(KEY2, now=self.b.clock.t)["due_at"])
        self.assertIsNone(mp.schedule("bad key!", now=self.b.clock.t)["due_at"])


class DeadlineArithmeticTests(PassCase):
    def test_production_timetable_is_unclamped_when_steps_are_fast(self):
        t = mp.Timing(600.0, **mp.TIMING)
        self.assertEqual(t.pair_reserve, 76.0)
        end = t.end(0.0)
        self.assertEqual(end, 570.0)
        # Worst case before the roots: every pre-root step uses its nominal.
        now = 0.0
        for name in ("sessions_purge", "reconcile", "harvest"):
            timeout = t.step(mp.NOMINAL[name], end, now, t.pair_reserve)
            self.assertEqual(timeout, mp.NOMINAL[name], name)
            now += timeout + t.slack + t.step_gap
        self.assertGreaterEqual(end - now, t.pair_reserve)
        self.assertGreater(t.crash(end, now), t.floor)

    def test_every_nominal_timeout_is_below_the_interval(self):
        t = mp.Timing(600.0, **mp.TIMING)
        for name, value in mp.NOMINAL.items():
            self.assertLess(value + t.slack, t.interval - t.margin, name)

    def test_slow_steps_are_clamped_to_the_end(self):
        a = self.b.root("a")
        rec = self.rec(durations={"sessions_purge": "timeout", "reconcile": "timeout",
                                  "harvest": "timeout", "crashed": "timeout",
                                  "refresh": "timeout"})
        p = self.b.make(rec, [a])
        t = p.timing
        start = self.b.clock.t
        # Burn most of the interval before the pass's sessions unit starts
        # being served: make the harvest the step that gets clamped.
        p.run()
        end = self.b.record("sessions")["claimed_at"] + 570.0
        for call in rec.calls[1:]:
            self.assertLessEqual(call["at"] + call["timeout"] + t.slack, end + 1e-6,
                                 call["name"])
        self.assertLess(self.b.clock.t, start + 600.0)
        self.assertEqual(rec.names()[-2:], ["crashed", "refresh"])

    def test_a_step_under_the_floor_is_skipped_and_recorded(self):
        rec = self.rec(durations={"sessions_purge": 20.0})
        # Interval so short that only the first step fits.
        timing = mp.Timing(100.0, **mp.TIMING)
        self.b.make(rec, timing=timing).run()
        # end = +70; purge 20 -> 50 left; reconcile gets 50-10=40 >= 20 runs...
        self.assertIn("reconcile", rec.names())
        rec2 = self.rec(durations={"sessions_purge": 20.0, "reconcile": "timeout"})
        self.b.clock.t += 1000
        self.b.make(rec2, timing=timing).run()
        self.assertNotIn("harvest", rec2.names())
        self.assertIn("harvest", self.b.record("sessions")["skipped"])

    def test_live_test_settings_admit_the_first_step_and_one_pair(self):
        t = mp.Timing(12.0, margin=2, slack=1, floor=1, refresh_overhead=1,
                      refresh_floor=1, step_gap=0.5)
        end = t.end(0.0)
        self.assertGreaterEqual(t.step(20.0, end, 0.0, t.pair_reserve), t.floor)
        self.assertGreater(t.crash(end, 1.0), 0.0)
        self.assertGreaterEqual(t.refresh(end, 2.0), t.refresh_floor)

    def test_a_too_short_interval_skips_instead_of_going_negative(self):
        t = mp.Timing(8.0, **mp.TIMING)
        self.assertEqual(t.step(20.0, t.end(0.0), 0.0), 0.0)
        self.assertEqual(t.crash(t.end(0.0), 0.0), 0.0)
        self.assertEqual(t.refresh(t.end(0.0), 0.0), 0.0)


class NaiveTiming(mp.Timing):
    """Control: no reserve for the refresh -- the crash check may take
    everything up to the end."""

    @property
    def pair_reserve(self):
        return 0.0

    def crash(self, end, now):
        timeout = min(mp.NOMINAL["crashed"], end - self.slack - now)
        return timeout if timeout >= self.floor else 0.0


class PairReserveTests(PassCase):
    #: Pre-root steps eat the pass so one pair barely fits.
    SLOW = {"sessions_purge": "timeout", "reconcile": "timeout",
            "harvest": "timeout", "crashed": "timeout"}

    def test_repeated_slow_passes_one_root_still_refresh(self):
        a = self.b.root("a")
        for i in range(4):
            with self.subTest(round=i):
                rec = self.rec(durations=dict(self.SLOW))
                p = self.b.make(rec, [a])
                p.run()
                refresh = [c for c in rec.calls if c["name"] == "refresh"]
                self.assertEqual(len(refresh), 1)
                budget = float(refresh[0]["argv"][-1])
                self.assertGreaterEqual(budget, p.timing.refresh_floor)
                self.assertEqual(self.b.record("sessions")["skipped"], [])
                self.b.clock.t = self.b.record("sessions")["claimed_at"] + 600.0

    def test_control_without_the_reserve_never_refreshes(self):
        a = self.b.root("a")
        timing = NaiveTiming(600.0, **mp.TIMING)
        # Steps slow enough that the naive crash check runs up to the end.
        slow = {"sessions_purge": "timeout", "reconcile": "timeout",
                "harvest": "timeout", "crashed": "timeout"}
        for i in range(4):
            with self.subTest(round=i):
                rec = self.rec(durations=dict(slow), delay_after={"harvest": 40.0})
                self.b.make(rec, [a], timing=timing).run()
                self.assertNotIn("refresh", rec.names())
                self.b.clock.t = self.b.record("sessions")["claimed_at"] + 600.0

    def _at_the_boundary(self, delay: float):
        a = self.b.root("a")
        rec = self.rec(durations={"crashed": "timeout"},
                       delay_after={"crashed": delay})
        p = self.b.make(rec, [a])
        t = p.timing
        # Arrange that exactly PAIR_RESERVE is left when the root is reached.
        orig = p._harvest

        def harvest(unit_fd, me, end, reserve, record, pre):
            ran = orig(unit_fd, me, end, reserve, record, pre)
            self.b.clock.t = end - t.pair_reserve
            return ran
        p._harvest = harvest
        p.run()
        return rec, t

    def test_a_delay_inside_the_allowance_keeps_the_refresh_floor(self):
        # 2 s: inside STEP_GAP. 12 s: a crash check that also used its whole
        # kill-and-reap SLACK (10 s) plus 2 s of transition.
        for delay in (2.0, 12.0):
            with self.subTest(delay=delay):
                self.setUp()
                rec, t = self._at_the_boundary(delay)
                self.assertLess(delay, t.slack + t.step_gap)
                crash = [c for c in rec.calls if c["name"] == "crashed"][0]
                self.assertEqual(crash["timeout"], t.floor + t.step_gap)
                refresh = [c for c in rec.calls if c["name"] == "refresh"]
                self.assertEqual(len(refresh), 1)
                self.assertGreaterEqual(float(refresh[0]["argv"][-1]), t.refresh_floor)

    def test_a_longer_delay_skips_the_refresh_and_records_it(self):
        # Beyond SLACK + STEP_GAP: the refresh would start under its floor.
        rec, t = self._at_the_boundary(14.0)
        self.assertGreater(14.0, t.slack + t.step_gap)
        self.assertNotIn("refresh", rec.names())
        skipped = self.b.record("sessions")["skipped"]
        self.assertTrue(any(s.startswith("refresh_no_time:") for s in skipped), skipped)
        # ...and the root is not stamped as served.
        self.assertIsNone(mp.read_record(mp.root_base(os.path.join(self.b.tmp, "a"))))


class FixedOrderPass(mp.Pass):
    """Control: roots in name order, no rotation."""

    def _store_roots(self):
        roots, refused = super()._store_roots()
        return sorted(roots), refused


class RotationTests(PassCase):
    #: After the pre-root steps there is time for exactly two pairs.
    SLOW = {"sessions_purge": "timeout", "reconcile": "timeout", "harvest": 180.0,
            "crashed": 100.0, "refresh": 20.0}

    def _rounds(self, cls, n=6):
        roots = [self.b.root(f"r{i}") for i in range(5)]
        served = []
        for _ in range(n):
            rec = self.rec(durations=dict(self.SLOW))
            self.b.make(rec, roots, cls=cls).run()
            crashed = [c["argv"][-1] for c in rec.calls if c["name"] == "crashed"]
            refreshed = [c["argv"][2] for c in rec.calls if c["name"] == "refresh"]
            self.assertEqual(crashed, refreshed)   # every admitted root gets both
            served.append([os.path.basename(r) for r in refreshed])
            self.b.clock.t = self.b.record("sessions")["claimed_at"] + 600.0
        return served

    def test_skipped_roots_go_first_and_every_root_is_served(self):
        served = self._rounds(mp.Pass)
        self.assertTrue(all(len(s) == 2 for s in served), served)
        flat = [r for s in served for r in s]
        self.assertEqual(flat[:5], ["r0", "r1", "r2", "r3", "r4"])
        # None a second time before all were served once; then oldest first.
        self.assertEqual(flat[5:10], ["r0", "r1", "r2", "r3", "r4"])
        self.assertEqual(set(flat), {"r0", "r1", "r2", "r3", "r4"})

    def test_control_fixed_order_starves_the_last_roots(self):
        served = self._rounds(FixedOrderPass)
        self.assertEqual({r for s in served for r in s}, {"r0", "r1"})


class GuardTests(PassCase):
    def _stamp(self, base, unit, at):
        os.makedirs(os.path.dirname(base), exist_ok=True)
        mp.write_record(base, {"at": at, "unit": unit})

    def test_a_fresh_stamp_by_another_unit_skips_the_root(self):
        a = self.b.root("a")
        self._stamp(mp.root_base(a), "someone-else", self.b.clock.t - 100)
        rec = self.rec()
        self.b.make(rec, [a]).run()
        self.assertNotIn("crashed", rec.names())
        self.assertIn(f"root_covered:{a}", self.b.record("sessions")["skipped"])

    def test_own_stamp_and_stale_stamp_run(self):
        a = self.b.root("a")
        rec = self.rec()
        self.b.make(rec, [a]).run()                # stamps as this unit
        self.b.clock.t = self.b.record("sessions")["claimed_at"] + 600.0
        rec2 = self.rec()
        self.b.make(rec2, [a]).run()
        self.assertIn("refresh", rec2.names())     # own stamp, ~one interval old
        self._stamp(mp.root_base(a), "someone-else", self.b.clock.t - 600.0)
        self.b.clock.t = self.b.record("sessions")["claimed_at"] + 600.0
        rec3 = self.rec()
        self.b.make(rec3, [a]).run()
        self.assertIn("refresh", rec3.names())     # the peer stopped: stale

    def test_a_held_root_lock_skips_only_that_root(self):
        a, b = self.b.root("a"), self.b.root("b")
        fd = mp.open_lock(mp.root_base(a))
        self.addCleanup(os.close, fd)
        rec = self.rec()
        self.b.make(rec, [a, b]).run()
        self.assertEqual([c["argv"][-1] for c in rec.calls if c["name"] == "crashed"], [b])
        self.assertIn(f"root_busy:{a}", self.b.record("sessions")["skipped"])

    def test_a_held_harvest_lock_is_waited_for_then_skipped(self):
        a = self.b.root("a")
        base = mp.harvest_base(self.b.sessions)
        fd = mp.open_lock(base)
        released = []
        real_sleep = self.b.clock.sleep

        def sleep(seconds):
            real_sleep(seconds)
            if not released and self.b.clock.t >= start + 3.0:
                # The peer's harvest ends: it stamps, then unlocks.
                mp.write_record(base, {"at": self.b.clock.t, "unit": "peer"})
                os.close(fd)
                released.append(self.b.clock.t)
        start = self.b.clock.t
        rec = self.rec()
        p = self.b.make(rec, [a])
        p.sleep = sleep
        p.run()
        self.assertTrue(released)
        self.assertNotIn("harvest", rec.names())
        self.assertIn("harvest:covered", self.b.record("sessions")["skipped"])
        # Order kept: the crash check starts only after the peer's harvest ended.
        crash = [c for c in rec.calls if c["name"] == "crashed"][0]
        self.assertGreaterEqual(crash["at"], released[0])

    def test_a_harvest_still_busy_after_the_wait_defers_the_roots(self):
        """The timeout path of the harvest guard (the test above is the
        peer-releases path). The crash check and the refresh read what a
        harvest wrote, so neither starts beside one that is still running."""
        a, b = self.b.root("a"), self.b.root("b")
        fd = mp.open_lock(mp.harvest_base(self.b.sessions))
        start = self.b.clock.t
        rec = self.rec()
        try:
            self.b.make(rec, [a, b]).run()         # the peer never finishes
        finally:
            os.close(fd)
        self.assertGreater(self.b.clock.t - start, 60.0)     # it did wait
        self.assertEqual(rec.names(),
                         ["marks_purge", "sessions_purge", "reconcile"])
        skipped = self.b.record("sessions")["skipped"]
        self.assertIn("harvest:busy", skipped)
        self.assertIn(f"root_deferred:{a}", skipped)
        self.assertIn(f"root_deferred:{b}", skipped)
        # Nothing was stamped for the roots, so they come first next time.
        self.assertIsNone(mp.read_record(mp.root_base(a)))
        # Next interval, peer gone: harvest and both roots run.
        self.b.clock.t = self.b.record("sessions")["claimed_at"] + 600.0
        rec2 = self.rec()
        self.b.make(rec2, [a, b]).run()
        self.assertEqual(rec2.names()[2:], ["reconcile", "harvest", "crashed",
                                            "refresh", "crashed", "refresh"])

    def test_two_tmux_servers_one_store(self):
        a = self.b.root("a")
        rec1, rec2 = self.rec(), self.rec()
        self.b.make(rec1, [a], key=KEY).run()
        self.b.clock.t += 5
        self.b.make(rec2, [a], key=KEY2).run()
        # Each server's own observations: both purges and reconcile, each.
        for rec in (rec1, rec2):
            self.assertEqual(rec.names()[:3], ["marks_purge", "sessions_purge", "reconcile"])
        both = rec1.names() + rec2.names()
        self.assertEqual(both.count("harvest"), 1)
        self.assertEqual(both.count("crashed"), 1)
        self.assertEqual(both.count("refresh"), 1)
        # Next interval: still once each for the shared targets.
        self.b.clock.t = self.b.record("sessions", key=KEY)["claimed_at"] + 600.0
        rec3, rec4 = self.rec(), self.rec()
        self.b.make(rec3, [a], key=KEY).run()
        self.b.clock.t += 5
        self.b.make(rec4, [a], key=KEY2).run()
        both = rec3.names() + rec4.names()
        self.assertEqual(both.count("sessions_purge"), 2)
        self.assertEqual(both.count("reconcile"), 2)
        self.assertEqual(both.count("harvest"), 1)
        self.assertEqual(both.count("refresh"), 1)

    def _partial(self, claims: bool, **second):
        a = self.b.root("a")
        rec1, rec2 = self.rec(), self.rec()
        self.b.make(rec1, [a], claims=claims).run()
        self.b.clock.t += 5
        self.b.make(rec2, [a], claims=claims, **second).run()
        names = rec1.names() + rec2.names()
        return {n: names.count(n) for n in
                ("marks_purge", "sessions_purge", "reconcile", "harvest",
                 "crashed", "refresh")}

    def test_partial_mismatch_marks_store_differs(self):
        other = os.path.join(self.b.tmp, "other", "agent_marks.json")
        self.assertEqual(self._partial(True, marks=other), {
            "marks_purge": 2, "sessions_purge": 1, "reconcile": 1,
            "harvest": 1, "crashed": 1, "refresh": 1})

    def test_partial_mismatch_sessions_store_differs(self):
        other = os.path.join(self.b.tmp, "other", "agent_sessions.json")
        self.assertEqual(self._partial(True, sessions=other), {
            "marks_purge": 1, "sessions_purge": 2, "reconcile": 2,
            "harvest": 2, "crashed": 1, "refresh": 1})

    def test_control_claims_off_duplicates_everything(self):
        self.assertEqual(self._partial(False), {
            "marks_purge": 2, "sessions_purge": 2, "reconcile": 2,
            "harvest": 2, "crashed": 2, "refresh": 2})


class SweepRetryTests(PassCase):
    def test_incomplete_then_complete_reruns_only_the_purge(self):
        a = self.b.root("a")
        rec = self.rec()
        self.b.make(rec, [a], complete=False).run()
        self.assertEqual(len(rec.calls), 6)          # the pass still ran everything
        claimed = self.b.record("sessions")["claimed_at"]
        self.assertTrue(self.b.record("sessions")["sweep_pending"])
        self.assertTrue(self.b.record("marks")["sweep_pending"])

        self.b.clock.t += 30
        rec2 = self.rec()
        got = self.b.make(rec2, [a], complete=True).run(sweep_only=True)
        self.assertEqual(got, {"marks": "swept", "sessions": "swept"})
        self.assertEqual(rec2.names(), ["marks_purge", "sessions_purge"])
        self.assertEqual(self.b.record("sessions")["claimed_at"], claimed)
        self.assertFalse(self.b.record("sessions")["sweep_pending"])
        self.assertFalse(self.b.record("marks")["sweep_pending"])

        rec3 = self.rec()
        got = self.b.make(rec3, [a], complete=True).run(sweep_only=True)
        self.assertEqual(got, {"marks": "idle", "sessions": "idle"})
        self.assertEqual(rec3.calls, [])

    def test_an_incomplete_sweep_only_run_leaves_the_flag(self):
        self.b.make(self.rec(), complete=False).run()
        rec = self.rec()
        self.b.make(rec, complete=False).run(sweep_only=True)
        self.assertEqual(rec.calls, [])
        self.assertTrue(self.b.record("sessions")["sweep_pending"])

    def test_no_panes_keeps_only_the_sessions_sweep_pending(self):
        self.b.make(self.rec(), no_panes=True).run()
        self.assertFalse(self.b.record("marks")["sweep_pending"])
        self.assertTrue(self.b.record("sessions")["sweep_pending"])
        rec = self.rec()
        self.b.make(rec, no_panes=True).run(sweep_only=True)
        self.assertEqual(rec.calls, [])
        rec = self.rec()
        self.b.make(rec).run(sweep_only=True)
        self.assertEqual(rec.names(), ["sessions_purge"])

    def test_a_complete_pass_leaves_nothing_pending(self):
        self.b.make(self.rec()).run()
        rec = self.rec()
        self.b.make(rec).run(sweep_only=True)
        self.assertEqual(rec.calls, [])


class AliasTests(PassCase):
    def test_distinct_stores_in_one_directory_never_share_a_claim(self):
        """File names that differ only in characters a file-name sanitiser
        folds together, or only past a length cut, are still two stores."""
        long_a = "s" * 120 + "_a.json"
        long_b = "s" * 120 + "_b.json"
        for one, two in (("blue team.json", "blue_team.json"),
                         ("a:b.json", "a?b.json"), (long_a, long_b)):
            with self.subTest(one=one, two=two):
                first = os.path.join(self.b.cfg, one)
                second = os.path.join(self.b.cfg, two)
                self.assertNotEqual(mp.unit_base("sessions", first, KEY),
                                    mp.unit_base("sessions", second, KEY))
                self.assertNotEqual(mp.harvest_base(first), mp.harvest_base(second))
                self.assertLess(
                    len(os.path.basename(mp.unit_base("sessions", first, KEY))), 120)
                rec1, rec2 = self.rec(), self.rec()
                self.assertEqual(self.b.make(rec1, sessions=first).run()["sessions"], "ran")
                # Same tmux key, same moment, the OTHER store: it is due too.
                self.assertEqual(self.b.make(rec2, sessions=second).run()["sessions"], "ran")
                self.assertEqual(rec2.names().count("harvest"), 1)
                # ... and the first store reads fresh only for itself.
                rec3 = self.rec()
                self.assertEqual(self.b.make(rec3, sessions=first).run()["sessions"], "fresh")

    def test_a_symlink_alias_reaches_the_same_claim(self):
        alias_dir = os.path.join(self.b.tmp, "alias")
        os.symlink(self.b.cfg, alias_dir)
        Path(self.b.sessions).write_text("{}")
        link_file = os.path.join(self.b.tmp, "sessions-link.json")
        os.symlink(self.b.sessions, link_file)
        for alias in (os.path.join(alias_dir, "agent_sessions.json"), link_file):
            with self.subTest(alias=alias):
                self.assertEqual(mp.store_target(alias), self.b.sessions)
                self.assertEqual(
                    os.path.realpath(mp.unit_base("sessions", mp.store_target(alias), KEY)),
                    mp.unit_base("sessions", self.b.sessions, KEY))
        rec = self.rec()
        self.b.make(rec).run()
        rec2 = self.rec()
        got = self.b.make(rec2, sessions=mp.store_target(link_file),
                          marks=mp.store_target(os.path.join(alias_dir, "agent_marks.json"))).run()
        self.assertEqual(got, {"marks": "fresh", "sessions": "fresh"})
        self.assertEqual(rec2.calls, [])

    def test_control_an_unresolved_alias_makes_a_second_claim(self):
        alias_dir = os.path.join(self.b.tmp, "alias")
        os.symlink(self.b.cfg, alias_dir)
        link_file = os.path.join(self.b.tmp, "elsewhere", "s.json")
        os.makedirs(os.path.dirname(link_file))
        Path(self.b.sessions).write_text("{}")
        os.symlink(self.b.sessions, link_file)
        self.b.make(self.rec()).run()
        rec2 = self.rec()
        got = self.b.make(rec2, sessions=link_file).run()   # NOT resolved
        self.assertEqual(got["sessions"], "ran")
        self.assertTrue(os.path.isdir(mp.claims_dir(link_file)))

    def test_identity_is_equal_through_an_alias(self):
        alias_dir = os.path.join(self.b.tmp, "alias")
        os.symlink(self.b.cfg, alias_dir)
        Path(self.b.sessions).write_text("{}")
        Path(self.b.marks).write_text("{}")

        def ident(cfg):
            env = dict(os.environ,
                       AITASKS_AGENT_SESSIONS_FILE=os.path.join(cfg, "agent_sessions.json"),
                       AITASKS_AGENT_MARKS_FILE=os.path.join(cfg, "agent_marks.json"),
                       AITASKS_FROZEN_DIR=os.path.join(cfg, "frozen"))
            return subprocess.run([sys.executable, PASS_PY, "identity"], env=env,
                                  capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(ident(self.b.cfg), ident(alias_dir))
        other = os.path.join(self.b.tmp, "othercfg")
        os.makedirs(other)
        self.assertNotEqual(ident(self.b.cfg), ident(other))


class WorktreeTests(PassCase):
    def _repo(self):
        main = os.path.join(self.b.tmp, "main")
        os.makedirs(main)
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        run = lambda *a: subprocess.run(["git", "-C", main, *a], env=env,  # noqa: E731
                                        check=True, capture_output=True)
        subprocess.run(["git", "init", "-q", "-b", "main", main], check=True,
                       capture_output=True)
        Path(main, "f").write_text("x")
        run("add", "f")
        run("commit", "-q", "-m", "c")
        linked = os.path.join(self.b.tmp, "linked")
        run("worktree", "add", "-q", "-b", "side", linked)
        os.makedirs(os.path.join(main, ".aitask-sitrep"))
        Path(main, ".aitask-sitrep", "store.init").touch()
        return os.path.realpath(main), os.path.realpath(linked)

    def _pass(self, rec, roots, canon, **kw):
        p = self.b.make(rec, roots, **kw)
        p.canon = canon
        return p

    def test_main_checkout_and_linked_worktree_are_one_target(self):
        main, linked = self._repo()
        for roots in ([main, linked], [linked]):
            with self.subTest(roots=roots):
                rec = self.rec()
                self._pass(rec, roots, mp._default_canon).run()
                self.assertEqual([c["argv"][-1] for c in rec.calls if c["name"] == "crashed"],
                                 [main])
                self.assertEqual([c["argv"][2] for c in rec.calls if c["name"] == "refresh"],
                                 [main])
                self.b.clock.t = self.b.record("sessions")["claimed_at"] + 600.0
        self.assertTrue(os.path.exists(mp.root_base(main) + ".json"))
        self.assertFalse(os.path.exists(mp.root_claims_dir(linked)))

    def test_two_units_meet_at_the_one_guard(self):
        main, linked = self._repo()
        rec1, rec2 = self.rec(), self.rec()
        self._pass(rec1, [main], mp._default_canon, key=KEY).run()
        self.b.clock.t += 5
        self._pass(rec2, [linked], mp._default_canon, key=KEY2).run()
        self.assertEqual((rec1.names() + rec2.names()).count("refresh"), 1)

    def test_control_realpath_only_skips_the_worktree(self):
        main, linked = self._repo()
        rec = self.rec()
        self._pass(rec, [linked], os.path.realpath).run()
        self.assertNotIn("refresh", rec.names())

    def test_slow_root_resolution_never_holds_the_claim(self):
        """Resolving a root can take two 20 s Git calls and nothing bounds it,
        so it happens before the claim: 20 slow roots (800 s, more than one
        interval) cost this pass its start time and nothing else."""
        roots = [self.b.root(f"r{i:02d}") for i in range(20)]
        base = mp.unit_base("sessions", self.b.sessions, KEY)
        held_during = []

        def canon(path):
            held_during.append(mp.lock_held(base))
            self.b.clock.t += 40.0
            return os.path.realpath(path)
        start = self.b.clock.t
        rec = self.rec()
        self._pass(rec, roots, canon).run()
        self.assertEqual(len(held_during), 20)
        self.assertFalse(any(held_during), "the claim was held while resolving")
        record = self.b.record("sessions")
        # The schedule and every deadline start AFTER the resolution ...
        self.assertGreaterEqual(record["claimed_at"], start + 800.0)
        first = [c for c in rec.calls if c["name"] == "sessions_purge"][0]
        self.assertEqual(first["timeout"], mp.NOMINAL["sessions_purge"])
        # ... so the pass does its whole job and ends inside its own interval.
        self.assertEqual(rec.names().count("refresh"), 20)
        self.assertEqual(record["skipped"], [])
        end = record["claimed_at"] + 600.0 - mp.TIMING["margin"]
        self.assertLessEqual(record["finished_at"], end)

    def test_a_unit_that_is_not_due_resolves_no_root(self):
        a = self.b.root("a")
        self._pass(self.rec(), [a], os.path.realpath).run()
        calls = []

        def canon(path):
            calls.append(path)
            return os.path.realpath(path)
        self.b.clock.t += 30.0
        self.assertEqual(self._pass(self.rec(), [a], canon).run()["sessions"], "fresh")
        self.assertEqual(calls, [])

    def test_due_between_the_peek_and_the_lock_still_resolves_the_roots(self):
        """The unlocked "not due yet" read is a shortcut only. When the unit
        becomes due before the lock is taken, the pass must not stamp the
        interval with an empty root list."""
        a, b = self.b.root("a"), self.b.root("b")
        self._pass(self.rec(), [a, b], os.path.realpath).run()
        claimed = self.b.record("sessions")["claimed_at"]
        base = mp.unit_base("sessions", self.b.sessions, KEY)
        self.b.clock.t = claimed + 599.0           # the peek: one second early
        rec = self.rec()
        p = self._pass(rec, [a, b], os.path.realpath)
        real_claim, held_at_resolve = p._claim, []
        real_roots = p._store_roots

        def claim(which):
            if which == base and self.b.clock.t < claimed + 600.0:
                self.b.clock.t = claimed + 600.5   # due by the time it locks
            return real_claim(which)

        def store_roots():
            held_at_resolve.append(mp.lock_held(base))
            return real_roots()
        p._claim, p._store_roots = claim, store_roots
        self.assertEqual(p.run()["sessions"], "ran")
        self.assertEqual(held_at_resolve, [False])     # resolved with no claim held
        self.assertEqual(rec.names().count("crashed"), 2)
        self.assertEqual(rec.names().count("refresh"), 2)
        record = self.b.record("sessions")
        self.assertGreaterEqual(record["claimed_at"], claimed + 600.0)
        self.assertEqual(record["skipped"], [])

    def test_a_peer_that_claims_during_the_late_resolution_wins(self):
        """Releasing the lock to resolve lets another pass take the interval;
        this one then finds the unit fresh and runs nothing."""
        a = self.b.root("a")
        self._pass(self.rec(), [a], os.path.realpath).run()
        claimed = self.b.record("sessions")["claimed_at"]
        base = mp.unit_base("sessions", self.b.sessions, KEY)
        self.b.clock.t = claimed + 599.0
        rec = self.rec()
        p = self._pass(rec, [a], os.path.realpath)
        real_claim, real_roots = p._claim, p._store_roots

        def claim(which):
            if which == base and self.b.clock.t < claimed + 600.0:
                self.b.clock.t = claimed + 600.5
            return real_claim(which)

        def store_roots():
            peer = dict(self.b.record("sessions"), claimed_at=self.b.clock.t)
            mp.write_record(base, peer)            # a peer claimed meanwhile
            return real_roots()
        p._claim, p._store_roots = claim, store_roots
        self.assertEqual(p.run()["sessions"], "fresh")
        self.assertNotIn("sessions_purge", rec.names())

    def test_a_refused_root_is_skipped_and_recorded(self):
        a = self.b.root("a")
        rec = self.rec()

        def canon(path):
            if path.endswith("bad"):
                raise ValueError("root_unsupported")
            return os.path.realpath(path)
        self._pass(rec, ["/x/bad", a], canon).run()
        self.assertEqual(rec.names().count("refresh"), 1)
        self.assertIn("root_refused:/x/bad", self.b.record("sessions")["skipped"])


# --- real processes -----------------------------------------------------------

STUB = r"""#!/usr/bin/env bash
# Stub helper: logs START/END with pid, the lock variable, and how many of its
# open descriptors point at a claim lock.
name="$(basename "$0")"
locks=0
for f in /proc/$$/fd/*; do
    case "$(readlink "$f" 2>/dev/null)" in *.lock) locks=$((locks + 1)) ;; esac
done
echo "START $name $$ args=$* var=${AITASK_MAINTENANCE_LOCK_FDS:-none} locks=$locks" >> "$STUB_LOG"
if [[ -n "${STUB_HOLD:-}" && "$name $*" == *"$STUB_HOLD"* ]]; then
    sleep "${STUB_HOLD_SECS:-30}"
fi
echo "END $name $$" >> "$STUB_LOG"
"""

NAMES = ("aitask_agent_marks.sh", "aitask_agent_sessions.sh", "aitask_frozen.sh",
         "aitask_sitrep_harvest.sh", "aitask_sitrep_refresh.sh")


class ProcCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = os.path.realpath(self._tmp.name)
        self.stubs = os.path.join(self.tmp, "stubs")
        os.makedirs(self.stubs)
        for name in NAMES:
            path = os.path.join(self.stubs, name)
            Path(path).write_text(STUB)
            os.chmod(path, 0o755)
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.cfg)
        self.log = os.path.join(self.tmp, "log")
        Path(self.log).touch()
        self.root = os.path.join(self.tmp, "proj")
        os.makedirs(os.path.join(self.root, ".aitask-sitrep"))
        Path(self.root, ".aitask-sitrep", "store.init").touch()
        self.env = dict(
            os.environ, AITASKS_TEST_MODE="1",
            AITASKS_MAINTENANCE_SCRIPTS_DIR=self.stubs,
            AITASKS_AGENT_SESSIONS_FILE=os.path.join(self.cfg, "agent_sessions.json"),
            AITASKS_AGENT_MARKS_FILE=os.path.join(self.cfg, "agent_marks.json"),
            AITASKS_FROZEN_DIR=os.path.join(self.cfg, "frozen"),
            STUB_LOG=self.log)
        for name in ("AITASKS_MAINTENANCE_CLAIM", "AITASKS_MAINTENANCE_INTERVAL",
                     "AITASKS_MAINTENANCE_TIMING", "AITASK_MAINTENANCE_LOCK_FDS"):
            self.env.pop(name, None)
        self.procs = []
        self.addCleanup(self._reap)

    def _reap(self):
        for proc in self.procs:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    pass
                proc.wait()

    def obs(self) -> str:
        fd, path = tempfile.mkstemp(dir=self.tmp, suffix=".tsv")
        os.close(fd)
        Path(path).write_text(f"ROOT\t{self.root}\n")
        return path

    def argv(self, *extra, key=KEY):
        return [sys.executable, PASS_PY, "run", "--tmux-key", key,
                "--observed", self.obs(), "--root", self.root, *extra]

    def run_pass(self, *extra, env=None, key=KEY):
        return subprocess.run(self.argv(*extra, key=key), env=env or self.env,
                              capture_output=True, text=True, timeout=60)

    def start_pass(self, *extra, env=None):
        proc = subprocess.Popen(self.argv(*extra), env=env or self.env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
        self.procs.append(proc)
        return proc

    def lines(self, prefix="START"):
        return [ln for ln in Path(self.log).read_text().splitlines()
                if ln.startswith(prefix)]

    def wait_for(self, predicate, timeout=15.0, what="condition"):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if predicate():
                return
            time.sleep(0.05)
        self.fail(f"timed out waiting for {what}")

    def unit(self, unit="sessions"):
        target = self.env["AITASKS_AGENT_MARKS_FILE" if unit == "marks"
                          else "AITASKS_AGENT_SESSIONS_FILE"]
        return mp.unit_base(unit, mp.store_target(target), KEY)


class CliTests(ProcCase):
    def test_a_real_pass_runs_every_step_once_then_is_fresh(self):
        out = self.run_pass()
        self.assertEqual(out.stdout.strip(), "PASS:marks=ran|sessions=ran", out.stderr)
        starts = self.lines()
        self.assertEqual(len(starts), 6)
        self.assertEqual(len(self.lines("END")), 6)
        out = self.run_pass()
        self.assertEqual(out.stdout.strip(), "PASS:marks=fresh|sessions=fresh")
        self.assertEqual(len(self.lines()), 6)

    def test_only_the_refresh_receives_lock_descriptors(self):
        self.run_pass()
        for line in self.lines():
            with self.subTest(line=line):
                if "aitask_sitrep_refresh.sh" in line:
                    self.assertIn("locks=2", line)
                    self.assertNotIn("var=none", line)
                else:
                    self.assertIn("locks=0", line)
                    self.assertIn("var=none", line)

    def test_twelve_racing_passes_run_each_step_once(self):
        env = dict(self.env, STUB_HOLD="aitask_frozen.sh", STUB_HOLD_SECS="1")
        procs = [subprocess.Popen(self.argv(), env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True)
                 for _ in range(12)]
        outs = [p.communicate(timeout=60)[0].strip() for p in procs]
        self.assertEqual(len(self.lines()), 6, self.lines())
        self.assertEqual(sum("sessions=ran" in o for o in outs), 1, outs)
        self.assertEqual(sum("marks=ran" in o for o in outs), 1, outs)

    def test_control_distinct_keys_do_not_exclude_each_other(self):
        self.run_pass(key=KEY)
        self.run_pass(key=KEY2)
        purges = [ln for ln in self.lines() if "purge" in ln]
        self.assertEqual(len(purges), 4)

    def test_claims_off_creates_no_claim_files(self):
        env = dict(self.env, AITASKS_MAINTENANCE_CLAIM="0")
        self.run_pass(env=env)
        self.run_pass(env=env)
        self.assertEqual(len(self.lines()), 12)
        self.assertFalse(os.path.exists(os.path.join(self.cfg, "maintenance-claims")))

    def test_status_verb_reports_every_state(self):
        def status():
            return subprocess.run(
                [sys.executable, PASS_PY, "status", "--root", self.root],
                env=self.env, capture_output=True, text=True, check=True).stdout
        self.assertEqual(status().strip(), "NO_CLAIMS")
        self.assertFalse(os.path.exists(os.path.join(self.cfg, "maintenance-claims")))
        env = dict(self.env, STUB_HOLD="aitask_sitrep_harvest.sh all", STUB_HOLD_SECS="30")
        proc = self.start_pass(env=env)
        self.wait_for(lambda: any("harvest.sh" in ln for ln in self.lines()),
                      what="the harvest to start")
        out = status()
        self.assertRegex(out, r"CLAIM:sessions\.[^|]+\|[^|]+\|age=\d+\|running\|runner=client\|pid=\d+\|by=")
        self.assertRegex(out, r"CLAIM:marks\.[^|]+\|[^|]+\|age=\d+\|ended:ok\|")
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()
        # The helper's wrapper is in its own session: end it too.
        self.wait_for(lambda: True)
        for ln in self.lines():
            if "harvest.sh" in ln:
                try:
                    os.kill(int(ln.split()[2]), signal.SIGKILL)
                except OSError:
                    pass
        self.wait_for(lambda: mp.lock_held(self.unit()) is False, what="the lock to free")
        self.assertRegex(status(), r"CLAIM:sessions\.[^|]+\|[^|]+\|age=\d+\|ended:unknown\|")
        Path(self.unit() + ".json").write_text("{broken")
        self.assertIn("CLAIM_UNREADABLE:", status())


class DeadlineWrapperTests(ProcCase):
    def wrapper(self, timeout, *cmd, fds=(), share=False, **kw):
        argv = mp.deadline_argv(timeout, fds, share=share) + list(cmd)
        proc = subprocess.Popen(argv, start_new_session=True, pass_fds=fds, **kw)
        self.procs.append(proc)
        return proc

    def test_it_passes_the_exit_status(self):
        self.assertEqual(self.wrapper(10, "sh", "-c", "exit 7").wait(timeout=20), 7)
        self.assertEqual(self.wrapper(10, "true").wait(timeout=20), 0)

    def test_it_kills_child_and_grandchild_at_the_timeout(self):
        pidfile = os.path.join(self.tmp, "pids")
        proc = self.wrapper(1.0, "sh", "-c",
                            f"sleep 60 & echo $! > {pidfile}; echo $$ >> {pidfile}; wait")
        started = time.monotonic()
        rc = proc.wait(timeout=20)
        self.assertEqual(rc, -signal.SIGKILL)
        self.assertLess(time.monotonic() - started, 10)
        for pid in Path(pidfile).read_text().split():
            self.wait_for(lambda p=int(pid): not _alive(p), what=f"pid {pid} to die")

    def test_control_without_the_wrapper_the_helper_keeps_running(self):
        proc = subprocess.Popen(["sleep", "30"], start_new_session=True)
        self.procs.append(proc)
        time.sleep(1.5)
        self.assertIsNone(proc.poll())

    def test_the_lock_outlives_a_killed_pass_and_ends_at_the_deadline(self):
        # The helper hangs; its nominal timeout is replaced by a short one
        # through the test timing so the deadline is reachable.
        env = dict(self.env, STUB_HOLD="aitask_frozen.sh", STUB_HOLD_SECS="60",
                   AITASKS_MAINTENANCE_INTERVAL="12",
                   AITASKS_MAINTENANCE_TIMING=
                   "margin=2,slack=1,floor=1,refresh_overhead=1,refresh_floor=1,step_gap=0.5")
        proc = self.start_pass(env=env)
        self.wait_for(lambda: any("aitask_frozen.sh" in ln for ln in self.lines()),
                      what="reconcile to start")
        claimed = mp.read_record(self.unit())["claimed_at"]
        os.kill(proc.pid, signal.SIGKILL)       # the pass only, not its helper
        proc.wait()
        self.assertIs(mp.lock_held(self.unit()), True)
        # A takeover attempt while the helper lives runs nothing for the unit.
        out = self.run_pass(env=env)
        self.assertIn("sessions=busy", out.stdout)
        self.wait_for(lambda: mp.lock_held(self.unit()) is False, timeout=20,
                      what="the wrapper deadline")
        self.assertLess(time.time(), claimed + 12.0)   # free before the next due time
        self.assertFalse(any(ln.startswith("END aitask_frozen.sh") for ln in self.lines("END")))

    def test_the_wrapper_holds_but_does_not_share_unless_asked(self):
        base = os.path.join(self.tmp, "c", "x")
        fd = mp.open_lock(base)
        os.set_inheritable(fd, True)
        out = os.path.join(self.tmp, "out")
        script = ("n=0; for f in /proc/$$/fd/*; do case \"$(readlink $f)\" in "
                  "*.lock) n=$((n+1));; esac; done; "
                  f"echo \"$n ${{AITASK_MAINTENANCE_LOCK_FDS:-none}}\" > {out}; sleep 2")
        proc = self.wrapper(20, "bash", "-c", script, fds=(fd,))
        os.close(fd)                       # only the wrapper holds it now
        self.wait_for(lambda: os.path.exists(out) and Path(out).read_text().strip(),
                      what="the command to report")
        self.assertEqual(Path(out).read_text().split(), ["0", "none"])
        self.assertIs(mp.lock_held(base), True)
        proc.wait(timeout=20)
        self.assertIs(mp.lock_held(base), False)

        fd = mp.open_lock(base)
        os.set_inheritable(fd, True)
        os.unlink(out)
        proc = self.wrapper(20, "bash", "-c", script, fds=(fd,), share=True)
        os.close(fd)
        self.wait_for(lambda: os.path.exists(out) and Path(out).read_text().strip(),
                      what="the command to report")
        count, var = Path(out).read_text().split()
        self.assertEqual(count, "1")
        self.assertNotEqual(var, "none")
        proc.wait(timeout=20)


def _alive(pid: int) -> bool:
    try:
        with open(f"/proc/{pid}/stat") as fh:
            return fh.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


if __name__ == "__main__":
    unittest.main()
