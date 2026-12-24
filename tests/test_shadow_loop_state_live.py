"""The published auto-recheck loop state against a REAL tmux server.

What a fake cannot prove: that a guarded write or clear lands exactly when its
condition holds, that a skipped one still exits 0, what a vanished pane answers,
and that the listing carries the value as its last field.

Each test has its own tmux server and scratch ``HOME``
(``test_shadow_phase_stamp_guard_live.py``'s set-up). Skips only when ``tmux`` is
missing.

Run:
  python3 tests/test_shadow_loop_state_live.py
"""
from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_shadow_loop_state as unit  # noqa: E402
import test_shadow_phase_stamp_guard_live as live  # noqa: E402
from monitor import monitor_core as mc  # noqa: E402
from monitor import shadow_loop_publisher as slp  # noqa: E402
from monitor import shadow_status as st  # noqa: E402

OWNER = st.own_loop_owner()


class LoopStateLiveTests(unittest.TestCase):
    # Borrowed one by one: subclassing would run that file's tests again.
    setUpClass = classmethod(live.GuardedStampLiveTest.setUpClass.__func__)
    setUp = live.GuardedStampLiveTest.setUp
    tmux = live.GuardedStampLiveTest.tmux
    bind = live.GuardedStampLiveTest.bind
    _start_control = live.GuardedStampLiveTest._start_control
    _routes = live.GuardedStampLiveTest._routes

    def raw(self) -> str:
        return self.tmux("show-options", "-pqv", "-t", self.shadow,
                         mc.SHADOW_LOOP_OPTION).rstrip("\n")

    def put(self, value: str) -> None:
        self.tmux("set-option", "-p", "-t", self.shadow, mc.SHADOW_LOOP_OPTION, value)

    def listed(self):
        """``shadow_loop`` as the producer's own listing reports it."""
        out = self.tmux("list-panes", "-s", "-t", "=proj:", "-F",
                        self.mon._LIST_PANES_FORMAT)
        _, shadows = self.mon._parse_list_panes(out, "proj")
        return {p.pane_id: p.shadow_loop for p in shadows}.get(self.shadow, "gone")

    def value(self, status, owner=OWNER):
        return st.format_loop_state(status, self.agent, owner)

    def write(self, value, **kw):
        return asyncio.run(mc.write_shadow_loop_state_async(
            self.mon, self.shadow, self.agent, value, **kw))

    def publisher(self):
        return unit.Publisher(self.mon)

    def want(self, p, status):
        asyncio.run(p.want(status, shadow=self.shadow, followed=self.agent))

    def tick(self, p, observed):
        asyncio.run(p.tick(observed))

    def test_a_write_is_listed_and_the_guards_hold(self):
        for route in self._routes():
            with self.subTest(route=route):
                self.bind(self.agent)
                self.put("")
                self.assertEqual(self.listed(), "")
                self.assertTrue(self.write(self.value("waiting")))
                self.assertEqual(self.raw(), self.value("waiting"))
                self.assertEqual(self.listed(), "waiting")
                # Compare-and-set: only over exactly the value that was read.
                self.assertTrue(self.write(self.value("fired"), replacing=""))
                self.assertEqual(self.listed(), "waiting")
                self.assertTrue(self.write(self.value("fired"),
                                           replacing=self.value("waiting")))
                self.assertEqual(self.listed(), "fired")
                self.put("")
                self.assertTrue(self.write(self.value("holding"), replacing=""))
                self.assertEqual(self.listed(), "holding")
                # Re-bound: the write exits 0 and does not land, and the value
                # left behind reads as off.
                self.bind(self.other)
                self.assertTrue(self.write(self.value("waiting")))
                self.assertEqual(self.raw(), self.value("holding"))
                self.assertEqual(self.listed(), "")

    def test_only_the_owner_clears(self):
        for route in self._routes():
            with self.subTest(route=route):
                self.bind(self.agent)
                theirs = self.value("fired", "1.1")
                self.put(theirs)
                clear = mc.clear_shadow_loop_state_async
                self.assertTrue(asyncio.run(clear(self.mon, self.shadow, OWNER)))
                self.assertEqual(self.raw(), theirs)
                self.put(self.value("fired"))
                self.bind(self.other)       # cleared even after a re-bind
                asyncio.run(clear(self.mon, self.shadow, OWNER))
                self.assertEqual(self.raw(), "")

    def test_the_publisher_reconciles_with_the_pane(self):
        for route in self._routes():
            with self.subTest(route=route):
                self.bind(self.other)
                self.put("")
                p = self.publisher()
                self.want(p, "waiting")      # skipped by the guard, exit 0
                self.assertEqual(self.raw(), "")
                self.tick(p, None)
                self.assertEqual(p.pub.state, slp.UNCONFIRMED)
                self.bind(self.agent)
                self.tick(p, None)
                self.assertEqual((p.pub.state, self.listed()),
                                 (slp.CONFIRMED, "waiting"))
                self.put("")                 # removed behind its back
                for _ in range(slp.MISMATCH_TICKS):
                    self.tick(p, self.listed())
                self.assertEqual(self.listed(), "waiting")
                self.want(p, None)
                self.assertEqual(self.raw(), "")

    def test_a_vanished_pane_ends_the_clear(self):
        for control in (False, True):
            with self.subTest(control=control):
                if control:
                    self._start_control()
                    self.shadow = self.tmux(
                        "split-window", "-d", "-P", "-F", "#{pane_id}",
                        "-t", self.agent, "sleep 3600").strip()
                self.bind(self.agent)
                p = self.publisher()
                self.want(p, "waiting")
                self.assertEqual(self.listed(), "waiting")
                self.tmux("kill-pane", "-t", self.shadow)
                seen = asyncio.run(mc.read_shadow_loop_state_async(
                    self.mon, self.shadow))
                self.assertTrue(seen is not None and seen.vanished, seen)
                self.want(p, None)
                self.assertFalse(p.pub._pending(), "the clear is still retried")

    @unittest.skipUnless(st._LINUX, "needs /proc")
    def test_an_exited_owner_removes_the_mark(self):
        owner = unit.Process(self)
        self.bind(self.agent)
        self.write(self.value("waiting", owner.owner))
        self.assertEqual(self.listed(), "waiting")
        owner.zombie()
        self.assertEqual(self.listed(), "", "a zombie owner kept the mark")
        owner.reap()
        self.assertEqual(self.listed(), "")


if __name__ == "__main__":
    unittest.main(verbosity=1)
