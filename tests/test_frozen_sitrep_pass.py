#!/usr/bin/env python3
"""The frozen-agent badge's background pass (lib/frozen_sitrep_pass.py).

* one pass runs at a time, and a kick while it runs queues only the newest ids;
* a failing pass leaves no verdict, and no ids clears them;
* a verdict is answered only for its own `(record, pane, stand-in pid)`;
* `pause` drops the verdicts and a pass begun before it never publishes, while
  the tracker is still used by one thread at a time;
* after `close` nothing starts again.

Run: python3 tests/test_frozen_sitrep_pass.py
"""

from __future__ import annotations

import asyncio
import sys
import threading
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))

import frozen_sitrep  # noqa: E402
from frozen_sitrep_pass import FrozenSitrepPass  # noqa: E402

RID = "0123abcd"
WHO = (RID, "%3", 100)


class Tracker:
    """`states` answers `state`, optionally held on a gate, and records its
    calls and whether two threads were ever inside at once."""

    def __init__(self, state=frozen_sitrep.NOTHING, *, held=False, exc=None):
        self.state, self.exc = state, exc
        self.calls: list = []
        self.entered = threading.Event()
        self.gate = threading.Event()
        if not held:
            self.gate.set()
        self.inside = 0
        self.overlapped = False

    def states(self, ids):
        self.calls.append(ids)
        self.inside += 1
        self.overlapped |= self.inside > 1
        state = self.state          # what the store said when the read began
        self.entered.set()
        self.gate.wait(10)
        self.inside -= 1
        if self.exc:
            raise self.exc
        return {rid: frozen_sitrep.FrozenSitrepState(state, instance=(rid, "%3", 100))
                for rid in ids}


class PassTests(unittest.IsolatedAsyncioTestCase):

    def make(self, tracker) -> FrozenSitrepPass:
        self.addCleanup(tracker.gate.set)
        return FrozenSitrepPass(tracker)

    async def entered(self, tracker) -> None:
        self.assertTrue(await asyncio.to_thread(tracker.entered.wait, 10))

    async def finish(self, p) -> None:
        await asyncio.wait_for(p._task, 10)

    async def test_a_kick_while_running_queues_only_the_newest_ids(self):
        t = Tracker(held=True)
        p = self.make(t)
        p.kick([RID, RID])
        await self.entered(t)
        p.kick(["old"])
        p.kick([RID, "new"])
        t.gate.set()
        await self.finish(p)
        self.assertEqual([(RID,), (RID, "new")], t.calls)
        self.assertFalse(t.overlapped)
        self.assertEqual(frozen_sitrep.NOTHING, p.state_for(*WHO))

    async def test_a_failing_pass_leaves_no_verdict(self):
        t = Tracker()
        p = self.make(t)
        p.kick([RID])
        await self.finish(p)
        self.assertEqual(frozen_sitrep.NOTHING, p.state_for(*WHO))
        t.exc = RuntimeError("boom")
        p.kick([RID])
        await self.finish(p)
        self.assertEqual("", p.state_for(*WHO))

    async def test_no_ids_clears_without_a_pass(self):
        t = Tracker()
        p = self.make(t)
        p.kick([RID])
        await self.finish(p)
        p.kick([])
        self.assertEqual("", p.state_for(*WHO))
        self.assertEqual(1, len(t.calls))

    async def test_a_verdict_answers_only_for_its_instance(self):
        p = self.make(Tracker())
        p.kick([RID])
        await self.finish(p)
        self.assertEqual(frozen_sitrep.NOTHING, p.state_for(*WHO))
        for other in ((RID, "%3", 200), (RID, "%9", 100), ("ffff0000", "%3", 100)):
            self.assertEqual("", p.state_for(*other), other)

    async def test_a_pass_held_across_a_pause_publishes_nothing(self):
        for paused in (True, False):     # False is the control
            with self.subTest(paused=paused):
                t = Tracker(held=True)
                p = self.make(t)
                p.kick([RID])
                await self.entered(t)
                if paused:
                    p.pause()
                    p.kick([RID])        # refused: nothing is queued
                t.gate.set()
                await self.finish(p)
                self.assertEqual("" if paused else frozen_sitrep.NOTHING,
                                 p.state_for(*WHO))
                self.assertEqual(1, len(t.calls))

    async def test_a_pause_before_the_pass_first_runs(self):
        """`kick` only schedules the task. A pause landing before its first
        event-loop turn invalidates it: no read, no verdict. Work a resume
        queued behind it still runs."""
        t = Tracker()
        p = self.make(t)
        p.kick([RID])
        p.pause()
        await self.finish(p)
        self.assertEqual([], t.calls)
        self.assertEqual("", p.state_for(*WHO))

        p.resume(["stale"])
        p.pause()
        p.resume([RID])
        await self.finish(p)
        self.assertEqual([(RID,)], t.calls)
        self.assertEqual(frozen_sitrep.NOTHING, p.state_for(*WHO))

    async def test_pause_drops_the_verdicts_and_resume_derives_at_once(self):
        t = Tracker()
        p = self.make(t)
        p.kick([RID])
        await self.finish(p)
        p.pause()
        self.assertEqual("", p.state_for(*WHO))
        p.kick([RID])
        self.assertEqual(1, len(t.calls), "a kick while paused started a pass")
        t.state = frozen_sitrep.UNHARVESTED
        p.resume([RID])
        await self.finish(p)
        self.assertEqual(frozen_sitrep.UNHARVESTED, p.state_for(*WHO))

    async def test_resume_queues_behind_the_abandoned_pass(self):
        """The old thread may still use the tracker, so the new pass waits, and
        only the new one's answer is published."""
        t = Tracker(held=True)
        p = self.make(t)
        p.kick([RID])
        await self.entered(t)
        p.pause()
        t.state = frozen_sitrep.UNHARVESTED
        p.resume([RID])
        await asyncio.sleep(0.05)
        self.assertEqual(1, len(t.calls))
        t.gate.set()
        await self.finish(p)
        self.assertEqual(2, len(t.calls))
        self.assertFalse(t.overlapped)
        self.assertEqual(frozen_sitrep.UNHARVESTED, p.state_for(*WHO))

    async def test_nothing_starts_after_close(self):
        t = Tracker(held=True)
        p = self.make(t)
        p.kick([RID])
        await self.entered(t)
        p.kick([RID, "queued"])
        await asyncio.wait_for(p.close(), 5)   # returns with the read still held
        t.gate.set()
        p.kick([RID])
        p.resume([RID])
        await asyncio.sleep(0.05)
        self.assertEqual([(RID,)], t.calls)
        self.assertEqual("", p.state_for(*WHO))
        await p.close()


class NoLoopTests(unittest.TestCase):

    def test_a_kick_without_a_loop_does_nothing(self):
        t = Tracker()
        p = FrozenSitrepPass(t)
        p.kick([RID])
        self.assertEqual([], t.calls)

    def test_construction_builds_no_tracker(self):
        self.assertIsNone(FrozenSitrepPass()._tracker)


if __name__ == "__main__":
    unittest.main(verbosity=2)
