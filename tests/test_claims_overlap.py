"""Tests for lib/claims_overlap.py: the overlap rules and the background service.

The rule tests feed scan output lines. The service tests replace the two worker
functions (`lookup_checkout`, `scan_checkout`), so no process starts; the ones
that need real processes and the real lock are in tests/test_file_claims.py and
tests/test_monitor_overlaps.py.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
LIB = REPO / ".aitask-scripts" / "lib"
sys.path.insert(0, str(LIB))

import claims_overlap as co  # noqa: E402

T0 = 1_000_000.0


def task(tid, verdict="overlap", phase="IMPLEMENT", reason="-"):
    return f"TASK:{tid}|{verdict}|{phase}|declared|live|-|{reason}"


def pair(a, b, *paths, state="approved"):
    return [f"PAIR:{a}|{b}|{state}|{p}" for p in paths]


def scan_lines(*body, generated=T0, state="ok", reason="-"):
    return [*body, f"SCAN:{state}|{generated:.3f}|{reason}"]


def summary(*body, **kw):
    return co.summarize(co.parse(scan_lines(*body, **kw)))


class RuleTests(unittest.TestCase):
    def level(self, *paths):
        return summary(task("1"), task("2"), *pair("1", "2", *paths))["1"].level

    def test_levels(self):
        for paths, level in (
                (["a"], "low"), (["a", "b"], "medium"), (["a", "b", "c"], "medium"),
                (["a", "b", "c", "d"], "high"), (["a", "b", "c", "d", "e"], "high"),
                (["d/"], "medium"), (["d/", "a", "b"], "medium"),
                (["d/", "a", "b", "c"], "high")):
            self.assertEqual(self.level(*paths), level, paths)

    def test_a_path_shared_with_two_peers_counts_once(self):
        got = summary(task("1"), task("2"), task("3"),
                      *pair("1", "2", "a"), *pair("1", "3", "a"))
        self.assertEqual(got["1"], co.Overlap("low", "2", 1))
        got = summary(task("1"), task("2"), task("3"),
                      *pair("1", "2", "a"), *pair("1", "3", "b"))
        self.assertEqual(got["1"].level, "medium")

    def test_proposed_pairs_are_ignored(self):
        got = summary(task("1"), task("2"), task("3", "unknown"),
                      *pair("1", "2", "a"),
                      *pair("1", "3", "b", "c", "d", "e", state="proposed"))
        self.assertEqual(got["1"], co.Overlap("low", "2", 0))
        self.assertNotIn("3", got)

    def test_the_peer_with_the_most_paths_is_named(self):
        got = summary(task("1"), task("2"), task("30"),
                      *pair("1", "2", "a"), *pair("1", "30", "b", "c"))
        self.assertEqual((got["1"].peer, got["1"].more), ("30", 1))

    def test_a_tie_goes_to_the_lowest_id_as_numbers(self):
        # As text "1343_2" and "100" sort before "99".
        for ids, lowest in ((("99", "1343_2"), "99"), (("100", "99"), "99"),
                            (("1343_10", "1343_2"), "1343_2"), (("1343", "1343_2"), "1343")):
            body = [task("7"), *(task(i) for i in ids)]
            for i in ids:
                body += pair("7", i, "a")
            self.assertEqual(summary(*body)["7"].peer, lowest, ids)

    def test_clear_and_every_other_verdict(self):
        got = summary(task("1", "clear"), task("2", "unknown"), task("3", "surprise"))
        self.assertEqual(got, {"1": co.Overlap("clear", "", 0)})

    def test_an_overlap_without_an_approved_pair_is_unknown(self):
        body = [task("1"), task("2"), *pair("1", "2", "a", state="proposed")]
        self.assertEqual(summary(*body), {})
        d = co.detail(co.parse(scan_lines(*body)), "1")
        self.assertEqual((d["verdict"], d["reason"]), ("unknown", "contradictory_overlap"))

    def test_scans_that_are_not_ok_prove_nothing(self):
        body = [task("1"), task("2", "clear"), *pair("1", "2", "a")]
        self.assertEqual(set(summary(*body)), {"1", "2"})  # control
        for state in ("degraded", "expired"):
            self.assertEqual(summary(*body, state=state), {}, state)

    def test_one_bad_line_makes_the_whole_scan_unknown(self):
        good = [task("1"), task("2"), *pair("1", "2", "a")]
        for bad in ("TASK:x|clear|P|s|l|-|-", "TASK:3|clear", task("1"), "PAIR:1|2|approved|",
                    "PAIR:1|1|approved|a", "PAIR:1|2|maybe|a", "PAIR:1|zz|approved|a",
                    "PAIR:1|2\n|approved|a", "NEW:thing", ""):
            scan = co.parse(scan_lines(*good, bad))
            self.assertEqual((scan.state, co.summarize(scan)), ("malformed", {}), bad)
            self.assertEqual(scan.generated, T0)
        for lines in ([], ["TASK:1"], ["SCAN:ok"], ["SCAN:ok|x|-"], ["SCAN:ok|nan|-"],
                      ["SCAN:odd|1|-"]):
            scan = co.parse(lines)
            self.assertEqual((scan.state, scan.generated), ("malformed", None), lines)

    def test_unclaimed_lines_are_not_errors(self):
        got = summary(task("1", "clear"), "UNCLAIMED:a.py", "UNCLAIMED_UNKNOWN:git_failed")
        self.assertEqual(set(got), {"1"})

    def test_paths_are_decoded(self):
        scan = co.parse(scan_lines(task("1"), task("2"), *pair("1", "2", "a%7Cb%2525")))
        self.assertEqual(co.detail(scan, "1")["peers"][0]["paths"], ["a|b%25"])

    def test_current(self):
        for age, want in ((0, True), (29.9, True), (30, False), (31, False), (-0.1, False)):
            self.assertIs(co.is_current(T0, T0 + age), want, age)
        self.assertFalse(co.is_current(None, T0))


class DetailTests(unittest.TestCase):
    def test_entries(self):
        scan = co.parse(scan_lines(
            task("1", reason="approved_overlap:2,3"), task("2", phase="REVIEW"), task("3"),
            *pair("1", "2", "b", "a"), *pair("1", "3", "x", "y", "z"),
            *pair("1", "2", "p", "q", "r", "s", state="proposed"),
            *pair("1", "9", "k", state="proposed")))
        d = co.detail(scan, "1")
        self.assertEqual((d["generated"], d["verdict"], d["reason"], d["phase"]),
                         (T0, "overlap", "approved_overlap:2,3", "IMPLEMENT"))
        self.assertEqual([(p["task"], p["state"], p["phase"], p["total"]) for p in d["peers"]],
                         [("3", "approved", "IMPLEMENT", 3), ("2", "approved", "REVIEW", 2),
                          ("2", "proposed", "REVIEW", 4), ("9", "proposed", "", 1)])
        self.assertEqual(d["peers"][1]["paths"], ["a", "b"])

    def test_path_limit(self):
        for n in (200, 201):
            scan = co.parse(scan_lines(task("1"), task("2"),
                                       *pair("1", "2", *(f"f{i:03}" for i in range(n)))))
            peer = co.detail(scan, "1")["peers"][0]
            self.assertEqual((len(peer["paths"]), peer["total"]), (200, n))
        # The level counts the full list, not the shortened one.
        self.assertEqual(co.summarize(scan)["1"].level, "high")
        with mock.patch.object(co, "DETAIL_PATHS", 1):
            self.assertEqual(co.summarize(scan)["1"].level, "high")

    def test_a_path_too_long_to_send_still_counts(self):
        long = "x" * (co.DETAIL_PATH_CHARS + 1)
        scan = co.parse(scan_lines(task("1"), task("2"), *pair("1", "2", "a", long)))
        peer = co.detail(scan, "1")["peers"][0]
        self.assertEqual((peer["paths"], peer["total"]), (["a"], 2))
        self.assertEqual(co.summarize(scan)["1"].level, "medium")

    def test_unlisted_and_degraded(self):
        d = co.detail(co.parse(scan_lines(task("1", "clear"))), "2")
        self.assertEqual((d["verdict"], d["reason"], d["peers"]), ("unknown", "not_listed", []))
        d = co.detail(co.parse(scan_lines(state="degraded", reason="no_ref")), "1")
        self.assertEqual((d["verdict"], d["reason"]), ("unknown", "scan_degraded:no_ref"))


class WireTests(unittest.TestCase):
    def entry(self):
        return co.wire_entry(T0, {"1": co.Overlap("high", "2", 3), "2": co.Overlap("clear")})

    def test_round_trip(self):
        entry = self.entry()
        self.assertEqual(entry["tasks"]["2"], {"level": "clear"})
        self.assertEqual(co.from_wire(entry, "1", T0 + 1), co.Overlap("high", "2", 3))
        self.assertEqual(co.from_wire(entry, "2", T0 + 1), co.Overlap("clear", "", 0))

    def test_unknown(self):
        entry = self.entry()
        self.assertIsNone(co.from_wire(None, "1", T0))
        self.assertIsNone(co.from_wire(entry, "3", T0))
        self.assertIsNone(co.from_wire(entry, "1", T0 + 30))
        self.assertIsNone(co.from_wire(entry, "1", T0 - 1))
        entry["tasks"]["1"]["level"] = "extreme"
        self.assertIsNone(co.from_wire(entry, "1", T0))


class ImportTests(unittest.TestCase):
    def test_the_module_does_not_load_the_scan(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import claims_overlap; "
                "print([m for m in ('file_claims', 'bounded_run', 'textual', 'monitor')"
                " if m in sys.modules])")
        out = subprocess.run([sys.executable, "-c", code, str(LIB)], capture_output=True,
                             text=True, check=True, timeout=30).stdout
        self.assertEqual(out.strip(), "[]")


class _Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


class ServiceCase(unittest.TestCase):
    """A service whose two worker functions are stubs. ``self.scans`` and
    ``self.lookups`` list the calls that got as far as starting work."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.wall, self.mono = _Clock(T0), _Clock(50.0)
        self.scans, self.lookups, self.logs = [], [], []
        self.answers = {}          # checkout -> lines | callable
        self.checkout_of = {}      # root -> checkout | None
        self.gate = threading.Event()
        self.gate.set()
        self.lookup_gate = threading.Event()
        self.lookup_gate.set()
        for name, fn in (("scan_checkout", self._scan), ("lookup_checkout", self._lookup)):
            p = mock.patch.object(co, name, fn)
            p.start()
            self.addCleanup(p.stop)
        self.svc = self.service()

    def service(self, **kw):
        svc = co.OverlapService(clock=self.wall, monotonic=self.mono, log=self.logs.append, **kw)
        self.addCleanup(self.gate.set)
        self.addCleanup(self.lookup_gate.set)
        self.addCleanup(svc.cancel)
        return svc

    def _scan(self, checkout, cancelled, may_start):
        self.scans.append(checkout)
        self.assertTrue(self.gate.wait(20))
        answer = self.answers.get(checkout)
        if callable(answer):
            return answer()
        return answer or scan_lines(task("1", "clear"), generated=self.wall())

    def _lookup(self, root, cancelled, may_start):
        self.lookups.append(root)
        self.assertTrue(self.lookup_gate.wait(20))
        return self.checkout_of.get(root, root)

    def roots(self, *names):
        out = []
        for name in names:
            (self.base / name).mkdir(exist_ok=True)
            out.append(str(self.base / name))
        return out

    def settle(self, svc=None):
        """Let every submitted job end, without collecting it."""
        svc = svc or self.svc
        end = time.monotonic() + 20
        while any(not j.done for j in svc._jobs):
            self.assertLess(time.monotonic(), end)
            time.sleep(0.002)

    def run_until_idle(self, svc=None):
        svc = svc or self.svc
        for _ in range(50):
            svc.tick()
            if not svc._jobs:
                return
            self.settle(svc)
        self.fail("the service never became idle")

    def wait_for(self, calls):
        """Until a stub was entered, so its job is past every check."""
        end = time.monotonic() + 20
        while not calls:
            self.assertLess(time.monotonic(), end)
            time.sleep(0.002)

    def held_scan(self, root):
        """``root`` with a scan that is running, held by ``self.gate``."""
        self.svc.set_roots([root])
        self.gate.clear()
        self.svc.tick()
        self.settle()
        self.svc.tick()
        self.wait_for(self.scans)

    def advance(self, seconds):
        self.wall.t += seconds
        self.mono.t += seconds


class ServiceTests(ServiceCase):
    def test_a_result_and_its_rhythm(self):
        root, = self.roots("a")
        self.svc.set_roots([root])
        self.run_until_idle()
        self.assertEqual(self.svc.results(), {root: co.wire_entry(T0, {"1": co.Overlap("clear")})})
        for _ in range(14):
            self.advance(1)
            self.run_until_idle()
        self.assertEqual(len(self.scans), 1)
        self.advance(1)
        self.run_until_idle()
        self.assertEqual((len(self.scans), len(self.lookups)), (2, 1))

    def test_a_reused_snapshot_is_due_by_its_own_age(self):
        root, = self.roots("a")
        self.answers[root] = lambda: scan_lines(generated=self.wall() - 10)
        self.svc.set_roots([root])
        self.run_until_idle()
        self.advance(4.9)
        self.run_until_idle()
        self.assertEqual(len(self.scans), 1)
        self.advance(0.2)
        self.run_until_idle()
        self.assertEqual(len(self.scans), 2)

    def test_roots_of_one_checkout_share_one_scan(self):
        a, b = self.roots("a", "b")
        self.checkout_of = {a: a, b: a}
        self.svc.set_roots([a, b])
        self.run_until_idle()
        self.assertEqual((self.scans, sorted(self.lookups)), ([a], [a, b]))
        self.assertEqual(set(self.svc.results()), {a, b})

    def test_retries(self):
        root, = self.roots("a")
        for reason, wait in (("snapshot_expired", co.LOCK_RETRY), ("refresh_failed", co.SCAN_RETRY)):
            with self.subTest(reason):
                self.scans.clear()
                svc = self.service()
                self.answers[root] = [f"SCAN:expired|-|{reason}"]
                svc.set_roots([root])
                self.run_until_idle(svc)
                self.advance(wait - 0.1)
                self.run_until_idle(svc)
                self.assertEqual(len(self.scans), 1)
                self.advance(0.2)
                self.run_until_idle(svc)
                self.assertEqual(len(self.scans), 2)
        # A held lock is ordinary; a failure is logged once, not on each retry.
        self.assertEqual([m for m in self.logs if "refresh_failed" in m], self.logs)
        self.assertEqual(len(self.logs), 1)

    def test_a_failed_lookup_waits(self):
        root, = self.roots("a")
        self.checkout_of[root] = None
        self.svc.set_roots([root])
        self.run_until_idle()
        self.advance(co.LOOKUP_RETRY - 1)
        self.run_until_idle()
        self.assertEqual(len(self.lookups), 1)
        self.advance(2)
        self.run_until_idle()
        self.assertEqual((len(self.lookups), len(self.logs), self.scans), (2, 1, []))

    def test_an_expired_answer_keeps_the_held_result_and_a_completed_one_replaces_it(self):
        root, = self.roots("a")
        self.svc.set_roots([root])
        self.run_until_idle()
        held = self.svc.results()
        self.advance(15)
        self.answers[root] = [task("1", "unknown"), f"SCAN:expired|{T0:.3f}|refresh_timeout"]
        self.run_until_idle()
        self.assertEqual(self.svc.results(), held)
        self.advance(co.SCAN_RETRY)
        self.answers[root] = scan_lines(generated=self.wall(), state="degraded", reason="x")
        self.run_until_idle()
        self.assertEqual(self.svc.results(), {root: {"generated": self.wall(), "tasks": {}}})

    def test_a_clock_set_back_is_due_at_once_and_the_older_stamp_wins(self):
        root, = self.roots("a")
        self.svc.set_roots([root])
        self.run_until_idle()
        self.wall.t -= 3600
        self.run_until_idle()
        self.assertEqual(len(self.scans), 2)
        self.assertEqual(self.svc.results()[root]["generated"], T0 - 3600)

    def test_a_clock_set_back_with_a_held_lock_still_waits_for_the_retry(self):
        root, = self.roots("a")
        self.svc.set_roots([root])
        self.run_until_idle()
        self.wall.t -= 3600
        self.answers[root] = ["SCAN:expired|-|snapshot_expired"]
        for _ in range(3):
            self.run_until_idle()
        self.assertEqual(len(self.scans), 2)

    def test_an_inactive_root_loses_its_result(self):
        a, b = self.roots("a", "b")
        self.svc.set_roots([a, b])
        self.run_until_idle()
        self.svc.set_roots([b])
        self.assertEqual(set(self.svc.results()), {b})
        self.assertIsNone(self.svc.detail(a, "1"))
        self.svc.set_roots([a, b])
        self.assertEqual(set(self.svc.results()), {b})

    def test_a_checkout_that_is_gone_is_looked_up_again_later(self):
        root, = self.roots("a")
        gone = str(self.base / "gone")
        self.checkout_of[root] = gone
        self.svc.set_roots([root])
        self.run_until_idle()
        self.assertEqual((self.scans, self.svc.results()), ([], {}))
        self.checkout_of[root] = root
        self.advance(co.LOOKUP_RETRY)
        self.run_until_idle()
        self.assertEqual(set(self.svc.results()), {root})

    def test_an_exception_in_a_scan_is_a_failed_scan(self):
        root, = self.roots("a")

        def boom():
            raise ValueError("bad day")
        self.answers[root] = boom
        self.svc.set_roots([root])
        self.run_until_idle()
        self.assertEqual(len(self.logs), 1)
        self.answers[root] = None
        self.advance(co.SCAN_RETRY)
        self.run_until_idle()
        self.assertEqual(set(self.svc.results()), {root})

    def test_detail(self):
        root, = self.roots("a")
        self.answers[root] = scan_lines(task("1"), task("2"), *pair("1", "2", "a"))
        self.svc.set_roots([root])
        self.assertIsNone(self.svc.detail(root, "1"))
        self.run_until_idle()
        self.assertEqual(self.svc.detail(root, "1")["peers"][0]["paths"], ["a"])


class DemandTests(ServiceCase):
    def test_work_is_not_queued_and_a_pause_starts_nothing(self):
        roots = self.roots("a", "b", "c", "d", "e")
        self.svc.set_roots(roots)
        self.gate.clear()
        end = time.monotonic() + 20
        while len(self.scans) < co.WORKERS:
            self.assertLess(time.monotonic(), end)
            self.svc.tick()
            time.sleep(0.002)
        for _ in range(5):
            self.svc.tick()
        self.assertLessEqual(len(self.svc._jobs), co.WORKERS)
        self.svc.pause()
        self.gate.set()
        self.settle()
        time.sleep(0.05)
        self.assertEqual(len(self.scans), co.WORKERS)
        # Demand returns: everything is served, each checkout scanned once.
        self.run_until_idle()
        self.assertEqual(sorted(self.scans), sorted(roots))
        self.assertEqual(set(self.svc.results()), set(roots))

    def test_a_pause_between_submit_and_start(self):
        root, = self.roots("a")
        self.svc.set_roots([root])
        self.svc.tick()
        self.settle()
        entered, go = threading.Event(), threading.Event()
        real = self.svc._work

        def late(*args):
            entered.set()
            go.wait(20)
            return real(*args)
        with mock.patch.object(self.svc, "_work", late):
            self.svc.tick()
            self.assertTrue(entered.wait(20))
        self.svc.pause()
        go.set()
        self.settle()
        self.assertEqual(self.scans, [])
        self.svc.tick()     # skipped work is due at once, without a retry wait
        self.settle()
        self.assertEqual(self.scans, [root])

    def test_a_result_that_finishes_during_a_pause_is_kept(self):
        root, = self.roots("a")
        self.held_scan(root)
        self.svc.pause()
        self.gate.set()
        self.settle()
        self.svc.tick()
        self.assertEqual(set(self.svc.results()), {root})
        self.assertEqual(len(self.scans), 1)


class TaskIdTests(unittest.TestCase):
    """Any id that file_claims accepts parses. One that the wire cannot carry is
    left out alone."""

    def results(self, tid):
        scan = co.parse(scan_lines(task("2", "clear"), task(tid), task("3"), task("4"),
                                   *pair("3", tid, "a"), *pair("4", tid, "b"),
                                   *pair("4", "5", "c", "d")))
        self.assertEqual(scan.state, "ok")
        entry = co.wire_entry(T0, co.summarize(scan))
        return scan, {t: co.from_wire(entry, t, T0) for t in ("2", tid, "3", "4")}, entry

    def encode(self, entry, scan, *ids):
        """The protocol itself says what fits."""
        sys.path.insert(0, str(REPO / ".aitask-scripts"))
        from monitor import status_protocol as sp
        sp._v_overlaps({"/r": entry}, "x")
        for tid in ids:
            for peer in co.detail(scan, tid)["peers"]:
                sp._v_object(sp.OVERLAP_PEER_SCHEMA)(peer, "x")

    def test_up_to_64_characters(self):
        for tid in ("9" * 21, "9" * 64, "9" * 21 + "_1", "1_" + "9" * 21, "9" * 31 + "_" + "9" * 32):
            with self.subTest(tid=tid):
                scan, got, entry = self.results(tid)
                self.assertEqual(got, {"2": co.Overlap("clear"), tid: co.Overlap("medium", "3", 1),
                                       "3": co.Overlap("low", tid, 0),
                                       "4": co.Overlap("medium", "5", 1)})
                self.encode(entry, scan, "2", tid, "3", "4")

    def test_longer_ones_are_unknown_and_disturb_no_other_task(self):
        for tid in ("9" * 65, "9" * 32 + "_" + "9" * 32, "1_" + "9" * 63):
            with self.subTest(tid=tid):
                scan, got, entry = self.results(tid)
                self.assertEqual(got, {"2": co.Overlap("clear"), tid: None, "3": None,
                                       "4": co.Overlap("medium", "5", 1)})
                self.encode(entry, scan, "2", "3", "4")

    def test_the_grammar_is_file_claims_own(self):
        import file_claims
        for tid in ("1", "1_2", "0", "1_2_3", "_1", "1_", "x", "", "1 ", "9" * 200):
            self.assertEqual(bool(co._TASK_ID_RE.fullmatch(tid)),
                             bool(file_claims._TASK_ID_RE.fullmatch(tid)), tid)


class LaunchTests(unittest.TestCase):
    """Demand and owner are asked again right before a process starts. Everything
    down to ``run_bounded`` is real here; only ``Popen`` starts something harmless
    instead: a lookup that answers the root, a scan that fails."""

    def setUp(self):
        import bounded_run
        import file_claims
        self.fc = file_claims
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.realpath(tmp.name)
        os.mkdir(os.path.join(self.root, ".aitask-gates"))
        self.started = []

        popen = subprocess.Popen

        def start(cmd, **kw):
            self.started.append(cmd)
            return popen(["false"] if "scan" in cmd else ["printf", "%s", self.root], **kw)
        self.patch(bounded_run.subprocess, "Popen", start)
        self.runner = bounded_run
        self.mono = _Clock(50.0)
        self.svc = co.OverlapService(monotonic=self.mono)
        self.addCleanup(self.svc.cancel)
        self.svc.set_roots([self.root])

    def patch(self, owner, name, value):
        p = mock.patch.object(owner, name, value)
        p.start()
        self.addCleanup(p.stop)
        return p

    settle = ServiceCase.settle

    def during(self, name, call, action, owner=None):
        """Do ``action`` inside the ``call``-th call of ``name`` (of file_claims)."""
        owner = owner or self.fc
        real, calls = getattr(owner, name), []

        def wrapped(*args, **kw):
            calls.append(1)
            if len(calls) == call:
                action()
            return real(*args, **kw)
        return self.patch(owner, name, wrapped)

    def test_demand_lost_while_the_runner_prepares(self):
        """The runner's own preparation, after everything file_claims does."""
        for kind in ("lookup", "scan"):
            for step, owner in (("TemporaryFile", self.runner.tempfile),
                                ("_child_isolation", self.runner)):
                for action in (self.svc.pause, self.svc.reset):
                    with self.subTest(kind=kind, step=step, action=action.__name__):
                        self.svc.reset()
                        self.svc.set_roots([self.root])
                        if kind == "scan":
                            self.svc.tick()
                            self.settle()
                            self.svc._collect()
                        self.started.clear()
                        p = self.during(step, 1, action, owner)
                        self.svc.tick()
                        self.settle()
                        p.stop()
                        self.assertEqual(self.started, [])
                        if action == self.svc.pause:   # due at once, without a retry wait
                            self.svc.tick()
                            self.settle()
                            self.assertEqual(["scan" in c for c in self.started],
                                             [kind == "scan"])

    def test_demand_lost_while_a_scan_is_prepared(self):
        for action in (self.svc.pause, self.svc.reset):
            with self.subTest(action.__name__):
                self.svc.set_roots([self.root])
                self.svc.tick()
                self.settle()
                self.svc._collect()
                self.started.clear()
                # The second read is the last step before the scan process.
                p = self.during("read_snapshot", 2, action)
                self.svc.tick()
                self.settle()
                p.stop()
                self.assertEqual(self.started, [])
                self.svc.set_roots([self.root])
                self.svc.tick()              # still due, without a retry wait
                self.settle()
                self.svc.tick()              # after a reset the first was the lookup
                self.settle()
                self.assertEqual(len([c for c in self.started if "scan" in c]), 1)
                self.svc.reset()

    def test_an_earlier_owners_scan_stays_stopped_in_a_new_period(self):
        """After the reset the new period ticks again, so nothing is paused."""
        self.svc.tick()
        self.settle()
        self.svc._collect()
        entered, go = threading.Event(), threading.Event()
        self.addCleanup(go.set)
        self.during("read_snapshot", 2, lambda: (entered.set(), go.wait(20)))
        self.svc.tick()
        self.assertTrue(entered.wait(20))
        self.svc.reset()
        self.svc.set_roots([self.root])
        self.svc.tick()
        go.set()
        self.settle()
        self.assertEqual([c for c in self.started if "scan" in c], [])
        self.svc.tick()
        self.settle()
        self.assertEqual(len([c for c in self.started if "scan" in c]), 1)

    def test_demand_lost_while_a_lookup_is_prepared(self):
        for action in (self.svc.pause, self.svc.reset):
            with self.subTest(action.__name__):
                self.started.clear()
                self.svc.set_roots([self.root])
                p = self.during("resolve_root", 1, action)
                self.svc.tick()
                self.settle()
                p.stop()
                self.assertEqual(self.started, [])
                self.svc.set_roots([self.root])
                self.svc.tick()
                self.settle()
                self.assertEqual(len(self.started), 1)
                self.svc.reset()


class RegistrationTests(ServiceCase):
    """A project that was removed and added again is a new registration: what a
    job delivers for the old one is dropped."""

    def test_a_late_lookup(self):
        root, old = self.roots("a", "old")
        self.checkout_of[root] = old
        self.lookup_gate.clear()
        self.svc.set_roots([root])
        self.svc.tick()
        self.wait_for(self.lookups)
        self.svc.set_roots([])
        self.svc.set_roots([root])
        self.lookup_gate.set()
        self.settle()
        self.checkout_of[root] = root
        self.run_until_idle()
        self.assertEqual((self.svc._roots[root].checkout, self.scans), (root, [root]))

    def test_a_late_scan(self):
        root, = self.roots("a")
        self.answers[root] = lambda: scan_lines(task("1", "clear"), generated=T0 - 5)
        self.held_scan(root)
        self.svc.set_roots([])
        self.svc.set_roots([root])
        end = time.monotonic() + 20
        while self.svc._roots[root].checkout is None:
            self.assertLess(time.monotonic(), end)
            self.svc.tick()
            time.sleep(0.002)
        self.gate.set()
        self.settle()
        self.answers[root] = lambda: scan_lines(task("2", "clear"))
        self.svc.tick()
        self.assertEqual(self.svc.results(), {})
        self.run_until_idle()
        self.assertEqual(set(self.svc.results()[root]["tasks"]), {"2"})


class ThreadStartTests(ServiceCase):
    """No thread can be started for a while. Work that could not start must not
    turn up later beside the retry."""

    def no_threads(self):
        return mock.patch.object(threading.Thread, "start", side_effect=RuntimeError("none left"))

    def test_recovery_runs_each_piece_of_work_once(self):
        roots = self.roots("a", "b", "c")
        self.svc.set_roots(roots)
        with self.no_threads():
            for _ in range(3):
                self.svc.tick()
        self.assertEqual(self.svc._running, set())
        self.run_until_idle()
        time.sleep(0.05)
        self.assertEqual((sorted(self.lookups), sorted(self.scans)), (sorted(roots), sorted(roots)))
        self.assertEqual(set(self.svc.results()), set(roots))

    def test_a_scan_that_already_runs_stays_tracked(self):
        a, b = self.roots("a", "b")
        self.held_scan(a)
        self.svc.set_roots([a, b])
        with self.no_threads():
            for _ in range(3):
                self.svc.tick()
        for _ in range(5):
            self.svc.tick()
        self.assertLessEqual(len(self.svc._jobs), co.WORKERS)
        self.gate.set()
        self.run_until_idle()
        time.sleep(0.05)
        self.assertEqual((sorted(self.lookups), sorted(self.scans)), ([a, b], [a, b]))


class ResetTests(ServiceCase):
    """What a job of an earlier owner delivers is dropped, whatever it is."""

    def new_period(self, root):
        """After a reset, with the old scan still running: a new owner's period
        that has already found the checkout again."""
        self.svc.reset()
        self.svc.set_roots([root])
        end = time.monotonic() + 20
        while self.svc._roots[root].checkout is None:
            self.assertLess(time.monotonic(), end)
            self.svc.tick()
            time.sleep(0.002)

    def test_a_late_scan(self):
        root, = self.roots("a")
        self.answers[root] = lambda: scan_lines(task("1", "clear"), generated=T0 - 5)
        self.held_scan(root)
        self.new_period(root)
        self.gate.set()
        self.settle()
        self.answers[root] = lambda: scan_lines(task("2", "clear"), generated=T0)
        # The late result never shows, not even for one tick.
        self.svc.tick()
        self.assertEqual(self.svc.results(), {})
        self.run_until_idle()
        self.assertEqual(set(self.svc.results()[root]["tasks"]), {"2"})

    def test_a_late_failure_leaves_no_retry_wait(self):
        root, = self.roots("a")
        self.answers[root] = ["SCAN:expired|-|refresh_failed"]
        self.held_scan(root)
        self.new_period(root)
        self.gate.set()
        self.settle()
        self.answers[root] = None
        self.run_until_idle()
        self.assertEqual(set(self.svc.results()), {root})

    def test_a_late_lookup(self):
        root, other = self.roots("a", "other")
        self.checkout_of[root] = other
        self.lookup_gate.clear()
        self.svc.set_roots([root])
        self.svc.tick()
        self.wait_for(self.lookups)
        self.svc.reset()
        self.svc.set_roots([root])
        self.lookup_gate.set()
        self.settle()
        self.checkout_of[root] = root
        self.svc.tick()   # collects the late answer
        self.assertIsNone(self.svc._roots[root].checkout)
        self.run_until_idle()
        self.assertEqual((self.svc._roots[root].checkout, self.scans), (root, [root]))

    def test_the_running_mark_outlives_a_reset(self):
        root, = self.roots("a")
        self.held_scan(root)
        self.svc.reset()
        self.svc.set_roots([root])
        for _ in range(10):
            self.svc.tick()
            time.sleep(0.005)
        self.assertEqual(len(self.scans), 1)  # not a second scan beside the first

    def test_a_lock_that_cannot_be_released_is_logged_even_after_a_reset(self):
        root, = self.roots("a")
        self.answers[root] = ["SCAN:expired|-|lock_cleanup_failed"]
        self.held_scan(root)
        self.svc.reset()
        self.gate.set()
        self.settle()
        self.svc.tick()
        self.assertEqual(len(self.logs), 1)
        self.assertIn(root, self.logs[0])
        self.assertIn(str(os.getpid()), self.logs[0])

    def test_the_same_reason_without_a_reset_is_one_line_too(self):
        root, = self.roots("a")
        self.answers[root] = ["SCAN:expired|-|lock_cleanup_failed"]
        self.svc.set_roots([root])
        self.run_until_idle()
        self.assertEqual(len(self.logs), 1)


class CloseTests(ServiceCase):
    def test_nothing_starts_after_a_cancel(self):
        roots = self.roots("a", "b", "c")
        self.svc.set_roots(roots)
        self.svc.cancel()
        for _ in range(3):
            self.svc.tick()
        self.assertEqual((self.lookups, self.scans), ([], []))

    def test_the_cancel_reaches_a_running_job_and_close_waits_for_it(self):
        root, = self.roots("a")
        seen = []

        def scan(checkout, cancelled, may_start):
            self.scans.append(checkout)
            end = time.monotonic() + 20
            while not cancelled() and time.monotonic() < end:
                time.sleep(0.005)
            seen.append(cancelled())
            return ["SCAN:expired|-|cancelled"]
        self.svc.set_roots([root])
        self.svc.tick()
        self.settle()
        with mock.patch.object(co, "scan_checkout", scan):
            self.svc.tick()
            asyncio.run(self.svc.close())
        self.assertIn(seen, ([True], []))  # [] when the cancel came before the start
        self.assertTrue(all(j.done for j in self.svc._jobs))

    def test_close_is_bounded(self):
        root, = self.roots("a")
        self.held_scan(root)
        with mock.patch.object(co, "CLOSE_TIMEOUT", 0.2):
            start = time.monotonic()
            asyncio.run(self.svc.close())
        self.assertLess(time.monotonic() - start, 1.5)

    def test_the_budget_covers_a_cancelled_job(self):
        import bounded_run
        import file_claims
        worst = (bounded_run._POLL_SECONDS * 2 + co.KILL_GRACE + file_claims._GROUP_GONE_WAIT_S)
        self.assertLess(worst, co.CLOSE_TIMEOUT)


if __name__ == "__main__":
    unittest.main()
