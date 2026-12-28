"""The auto-recheck loop state other minimonitors show: the option value, its
rendering, the publisher and the owner side in minimonitor.

The publisher runs against ``FakeTmux``, which evaluates the guarded writes on its
own pane state and, like tmux, answers 0 whether or not a guard let the write
through. ``test_shadow_loop_state_live.py`` checks the same against real tmux.
"""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "board"))
sys.path.insert(0, str(REPO_ROOT / "tests"))
os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

from rich.text import Text  # noqa: E402

import test_minimonitor_concern_action as ca  # noqa: E402
from monitor import monitor_shared as ms  # noqa: E402
from monitor import review_loop as rl  # noqa: E402
from monitor import shadow_loop_publisher as slp  # noqa: E402
from monitor import shadow_status as st  # noqa: E402
from monitor.monitor_core import SHADOW_LOOP_OPTION, TmuxMonitor  # noqa: E402

OWNER = st.own_loop_owner()


class Process:
    """A real process to own a value. ``zombie()`` ends it without reaping it."""

    def __init__(self, test):
        self.proc = subprocess.Popen(["sleep", "600"])
        test.addCleanup(self.reap)
        stat = st._proc_stat(self.proc.pid) if st._LINUX else None
        self.owner = f"{self.proc.pid}.{stat[1] if stat else '-'}"

    def zombie(self):
        self.proc.kill()
        deadline = time.monotonic() + 10
        while st._proc_stat(self.proc.pid)[0] != "Z":
            if time.monotonic() > deadline:
                raise AssertionError("the child never became a zombie")
            time.sleep(0.01)

    def reap(self):
        self.proc.kill()
        self.proc.wait()


class ValueTests(unittest.TestCase):
    def test_a_live_value_reads_as_its_status(self):
        for status in ("waiting", "delivering", "fired", "holding", "new_status"):
            self.assertEqual(st.read_loop_state(
                st.format_loop_state(status, "%1", OWNER), "%1"), status)

    def test_anything_else_reads_as_off(self):
        good = st.format_loop_state("waiting", "%1", OWNER)
        for value in ("", None, "waiting", good + "x", good.replace("1|", "2|", 1),
                      good.replace("waiting", "Waiting"),
                      st.format_loop_state("waiting", "%2", OWNER),   # re-bound
                      "1|waiting|%1|0.5", "1|waiting|%1|9999999999.5"):
            with self.subTest(value=value):
                self.assertEqual(st.read_loop_state(value, "%1"), st.LOOP_OFF)

    @unittest.skipUnless(st._LINUX, "needs /proc")
    def test_a_reused_pid_is_not_the_owner(self):
        pid, start = OWNER.split(".")
        self.assertFalse(st.loop_owner_alive(f"{pid}.{int(start) + 1}"))

    @unittest.skipUnless(st._LINUX, "needs /proc")
    def test_an_exited_owner_is_gone_before_and_after_it_is_reaped(self):
        child = Process(self)
        self.assertTrue(st.loop_owner_alive(child.owner))
        child.zombie()
        os.kill(child.proc.pid, 0)      # the pid still "exists"
        self.assertFalse(st.loop_owner_alive(child.owner))
        child.reap()
        self.assertFalse(st.loop_owner_alive(child.owner))


class ListingTests(unittest.TestCase):
    def _shadow(self, *tail):
        fields = ["1", "agent-x", "1", "%9", "999991", "node", "80", "24", "%1",
                  "0", "", "", "", "", "0", "", "", *tail]
        agent = [*fields[:3], "%1", *fields[4:8], "", *fields[9:]]
        panes, shadows = TmuxMonitor(session="s")._parse_list_panes(
            "\n".join("\t".join(f) for f in (agent, fields)), "s")
        self.assertEqual([p.pane_id for p in panes], ["%1"])
        self.assertIsNone(panes[0].shadow_loop)
        return shadows[0].shadow_loop

    def test_the_listing_validates_the_value(self):
        self.assertEqual(
            self._shadow(st.format_loop_state("fired", "%1", OWNER)), "fired")
        self.assertEqual(self._shadow(""), "")
        self.assertEqual(
            self._shadow(st.format_loop_state("fired", "%2", OWNER)), "")

    def test_a_listing_without_the_field_says_nothing(self):
        self.assertIsNone(self._shadow())


class RenderTests(unittest.TestCase):
    def _mark(self, status):
        return Text.from_markup(ms.format_loop_mark(status)).plain

    def test_every_status_has_its_own_mark(self):
        marks = {s: self._mark(s) for s in
                 ("waiting", "delivering", "fired", "holding", "new_status", None, "")}
        self.assertEqual(marks, {
            "waiting": "∞·", "delivering": "∞→", "fired": "∞…", "holding": "∞!",
            "new_status": "∞?", None: "-", "": ""})

    def test_every_published_status_has_a_glyph(self):
        self.assertEqual(set(ms.LOOP_STATUS_GLYPHS), {
            st.LOOP_WAITING, st.LOOP_DELIVERING, st.LOOP_FIRED, st.LOOP_HOLDING})

    def test_the_glyph_is_unchanged_when_no_loop_is_armed(self):
        snap = SimpleNamespace(is_idle=False, awaiting_input=False)
        concern = ms.ShadowConcernMark("2", "red")
        plain = ms.format_shadow_glyph(snap, concern=concern)
        self.assertEqual(ms.format_shadow_glyph(
            snap, concern=concern, loop=ms.format_loop_mark("")), plain)
        self.assertEqual(ms.format_shadow_glyph(
            snap, concern=concern, loop=ms.format_loop_mark("waiting")), plain + "∞·")
        self.assertEqual(ms.format_shadow_glyph(None, loop="∞·"), "")


class FakeTmux:
    """Shadow panes by id: ``{"target", "loop"}``. A missing pane is gone."""

    def __init__(self, **panes):
        self.panes = {f"%{k[1:]}": dict(v) for k, v in panes.items()}
        self.writes = 0
        self.clears = 0
        self.calls = 0
        self.skip_writes = self.skip_clears = self.unreadable = False
        self.after_read = None

    async def tmux_run_async(self, args, timeout=5.0):
        self.calls += 1
        await asyncio.sleep(0)
        pane = self.panes.get(args[args.index("-t") + 1])
        if args[0] == "display-message":
            if self.unreadable:
                return 1, ""
            out = (f"{args[args.index('-t') + 1]}\t{pane['target']}\t{pane['loop']}\n"
                   if pane else "\t\t\n")
            if self.after_read is not None:
                hook, self.after_read = self.after_read, None
                hook()
            return 0, out
        assert args[0] == "if-shell", args
        condition, command = args[4], args[5]
        clear = " -u " in command
        if clear:
            self.clears += 1
        else:
            self.writes += 1
        if pane is None:
            return 1, ""
        if clear:
            owner = re.search(r"#\{m:\*\|([^,]+),", condition).group(1)
            if pane["loop"].endswith("|" + owner) and not self.skip_clears:
                pane["loop"] = ""
            return 0, ""
        followed = re.search(r"\)\*(%\d+)\(", condition).group(1)
        held = re.search(r"#\{==:#\{" + SHADOW_LOOP_OPTION + r"\},([^}]*)\}", condition)
        if (pane["target"] == followed and not self.skip_writes
                and (held is None or held.group(1) == pane["loop"])):
            pane["loop"] = re.search(r"(1\|[^'\"\s]+)", command).group(1)
        return 0, ""


class Publisher:
    """A ``LoopStatePublisher`` whose background work is run by the test."""

    def __init__(self, tmux, owner=OWNER, cls=slp.LoopStatePublisher):
        self.jobs = []
        self.tmux = tmux
        self.pub = cls(lambda: tmux, self.jobs.append, owner)

    async def run(self):
        while self.jobs:
            await self.jobs.pop(0)

    async def want(self, status, shadow="%9", followed="%1"):
        self.pub.want(slp.LoopTarget(shadow, followed, status) if status else None)
        await self.run()

    async def tick(self, observed="pane", shadow="%9"):
        if observed == "pane":     # what the producer's next listing would say
            pane = self.tmux.panes[shadow]
            observed = st.read_loop_state(pane["loop"], pane["target"])
        self.pub.tick(observed)
        await self.run()


def _pane(target="%1", loop=""):
    return {"target": target, "loop": loop}


class PublisherTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmux = FakeTmux(p9=_pane())
        self.p = Publisher(self.tmux)

    def value(self, status, owner=OWNER, followed="%1"):
        return st.format_loop_state(status, followed, owner)

    def loop(self, pane="%9"):
        return self.tmux.panes[pane]["loop"]

    async def _skipped_write_scenario(self, p):
        self.tmux.skip_writes = True        # rc 0, nothing written
        await p.want("waiting")
        self.assertEqual(self.loop(), "")
        await p.tick()
        await p.tick()
        self.assertNotEqual(p.pub.state, slp.CONFIRMED)
        self.tmux.skip_writes = False
        await p.tick()
        self.assertEqual(p.pub.state, slp.CONFIRMED)
        self.assertEqual(self.loop(), self.value("waiting"))

    async def test_a_skipped_write_is_retried_until_it_is_read_back(self):
        await self._skipped_write_scenario(self.p)

    async def test_control_trusting_the_exit_status_fails_that_scenario(self):
        class Trusting(slp.LoopStatePublisher):
            async def _publish(self, want):
                await slp.write_shadow_loop_state_async(
                    self._monitor(), want.shadow, want.followed,
                    st.format_loop_state(want.status, want.followed, self.owner))
                self._held.add(want.shadow)
                self.state = slp.CONFIRMED

        with self.assertRaises(AssertionError):
            await self._skipped_write_scenario(Publisher(self.tmux, cls=Trusting))

    async def test_a_confirmed_unchanged_state_costs_nothing(self):
        await self.p.want("waiting")
        calls = self.tmux.calls
        for _ in range(10):
            await self.p.want("waiting")
            await self.p.tick()
        self.assertEqual(self.tmux.calls, calls)

    async def test_one_late_listing_is_not_a_mismatch(self):
        await self.p.want("waiting")
        await self.p.want("fired")
        calls = self.tmux.calls
        await self.p.tick("waiting")
        await self.p.tick("fired")
        await self.p.tick("waiting")
        await self.p.tick(None)
        self.assertEqual(self.tmux.calls, calls)

    async def test_a_removed_value_is_written_again(self):
        await self.p.want("waiting")
        self.tmux.panes["%9"]["loop"] = ""
        for _ in range(slp.MISMATCH_TICKS):
            await self.p.tick()
        self.assertEqual(self.loop(), self.value("waiting"))

    async def test_a_write_waits_for_the_binding(self):
        self.tmux.panes["%9"]["target"] = "%2"
        await self.p.want("waiting")
        await self.p.tick(None)
        self.assertEqual((self.loop(), self.p.pub.state), ("", slp.UNCONFIRMED))
        self.tmux.panes["%9"]["target"] = "%1"
        await self.p.tick(None)
        self.assertEqual(self.loop(), self.value("waiting"))

    async def test_an_unreadable_pane_stays_unconfirmed(self):
        self.tmux.unreadable = True
        await self.p.want("waiting")
        await self.p.tick(None)
        self.assertEqual(self.p.pub.state, slp.UNCONFIRMED)
        self.assertEqual(self.tmux.writes, 1, "wrote over a value it could not read")
        self.tmux.unreadable = False
        await self.p.tick(None)
        self.assertEqual(self.p.pub.state, slp.CONFIRMED)

    async def test_a_skipped_clear_is_retried(self):
        await self.p.want("waiting")
        self.tmux.skip_clears = True
        await self.p.want(None)
        self.assertEqual(self.loop(), self.value("waiting"))
        self.tmux.skip_clears = False
        await self.p.tick(None)
        self.assertEqual(self.loop(), "")
        clears = self.tmux.clears
        await self.p.tick(None)
        self.assertEqual(self.tmux.clears, clears)

    async def test_a_new_shadow_clears_the_old_one(self):
        self.tmux.panes["%12"] = _pane()
        await self.p.want("waiting")
        await self.p.want("waiting", shadow="%12")
        self.assertEqual((self.loop(), self.loop("%12")),
                         ("", self.value("waiting")))

    async def test_a_vanished_pane_ends_the_clear(self):
        await self.p.want("waiting")
        del self.tmux.panes["%9"]
        await self.p.want(None)
        calls = self.tmux.calls
        await self.p.tick(None)
        self.assertEqual(self.tmux.calls, calls)

    async def test_close_removes_the_value_and_ends_publication(self):
        await self.p.want("waiting")
        await self.p.pub.close()
        self.assertEqual(self.loop(), "")
        await self.p.want("fired")
        await self.p.tick(None)
        self.assertEqual(self.loop(), "")

    async def test_close_never_removes_another_owners_value(self):
        other = Process(self)
        await self.p.want("waiting")
        self.tmux.panes["%9"]["loop"] = self.value("fired", other.owner)
        await self.p.pub.close()
        self.assertEqual(self.loop(), self.value("fired", other.owner))


class TwoPublisherTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmux = FakeTmux(p9=_pane())
        self.a = Publisher(self.tmux)
        self.other = Process(self)
        self.b = Publisher(self.tmux, self.other.owner)

    def loop(self):
        return self.tmux.panes["%9"]["loop"]

    def value(self, status, owner):
        return st.format_loop_state(status, "%1", owner)

    async def ticks(self, n):
        for _ in range(n):
            await self.a.tick()
            await self.b.tick()

    async def test_the_last_transition_is_shown_and_both_settle(self):
        await self.a.want("waiting")
        await self.b.want("holding")
        await self.ticks(4)
        writes = self.tmux.writes
        await self.ticks(20)
        self.assertEqual(self.tmux.writes, writes)
        self.assertEqual(self.loop(), self.value("holding", self.other.owner))
        await self.a.want("fired")      # a real change of the other loop
        self.assertEqual(self.loop(), self.value("fired", OWNER))
        writes = self.tmux.writes
        await self.ticks(20)
        self.assertEqual(self.tmux.writes, writes)
        self.assertEqual(self.loop(), self.value("fired", OWNER))

    async def test_an_unconfirmed_write_yields_to_a_live_owner(self):
        await self.b.want("holding")
        self.tmux.skip_writes = True
        await self.a.want("waiting")
        self.tmux.skip_writes = False
        self.assertEqual(self.a.pub.state, slp.YIELDED)
        await self.ticks(6)
        self.assertEqual(self.loop(), self.value("holding", self.other.owner))

    async def test_a_write_between_the_read_and_the_repair_survives(self):
        await self.a.want("waiting")
        self.tmux.panes["%9"]["loop"] = ""
        theirs = self.value("fired", self.other.owner)
        await self.a.tick("")
        self.tmux.after_read = lambda: self.tmux.panes["%9"].update(loop=theirs)
        await self.a.tick("")
        self.assertIsNone(self.tmux.after_read, "precondition: the read happened")
        self.assertEqual(self.loop(), theirs)
        self.assertEqual(self.a.pub.state, slp.YIELDED)

    async def test_publication_resumes_when_the_other_owner_is_gone(self):
        await self.a.want("waiting")
        await self.b.want("holding")
        await self.a.tick()
        self.other.reap()
        for _ in range(slp.MISMATCH_TICKS + 1):
            await self.a.tick()
        self.assertEqual(self.loop(), self.value("waiting", OWNER))


class PublishedStatusTests(unittest.TestCase):
    def test_every_state(self):
        ctrl = rl.ReviewLoopController()
        self.assertIsNone(rl.published_status(ctrl, None))
        ctrl.arm(pending_work=True)
        hold = rl.HOLD_PRE_ENTER_DIALOG
        self.assertTrue(rl.loop_hold_banner(hold), "precondition")
        self.assertEqual(rl.published_status(ctrl, None), "waiting")
        self.assertEqual(rl.published_status(ctrl, hold), "holding")
        self.assertEqual(rl.published_status(ctrl, "no such reason"), "waiting")
        ctrl.state = rl.DELIVERING
        self.assertEqual(rl.published_status(ctrl, hold), "delivering")
        ctrl.state = rl.FIRED
        self.assertEqual(rl.published_status(ctrl, hold), "fired")
        ctrl.disarm()
        self.assertIsNone(rl.published_status(ctrl, hold))


class _Recorder:
    def __init__(self):
        self.wanted = []
        self.ticks = []

    def want(self, target):
        if not self.wanted or self.wanted[-1] != target:
            self.wanted.append(target)

    def tick(self, observed):
        self.ticks.append(observed)

    def statuses(self):
        return [t.status if t is not None else None for t in self.wanted]


class OwnerSideTests(ca._LoopEventStoreMixin, unittest.TestCase):
    """The real minimonitor loop code, with the publisher replaced by a recorder."""

    def _app(self, **kw):
        app, mon, snap = ca._loop_app(self, **kw)
        app._loop_publisher = _Recorder()
        return app, mon, snap

    def _armed(self, **kw):
        app, mon, snap = self._app(**kw)
        asyncio.run(app.action_toggle_review_loop())
        self.assertTrue(app._review_loop.armed)
        return app, mon, snap

    def test_a_round_is_published_from_arming_to_fired(self):
        app, _mon, _snap = self._armed()
        self.assertEqual(app._loop_publisher.wanted,
                         [slp.LoopTarget("%5", "%1", "waiting")])
        ca._tick(app, 3)
        self.assertEqual(app._loop_publisher.statuses(),
                         ["waiting", "delivering", "fired"])
        self.assertEqual(len(app._loop_publisher.ticks), 3)

    def test_a_triage_is_published_as_a_delivery_not_as_a_round(self):
        case = ca.AutoTriageDeliveryTests("test_the_whole_cycle")
        case.setUp()
        self.addCleanup(case.doCleanups)
        app, _mon, _snap = case._app(armed=False)
        app._loop_publisher = _Recorder()
        app._loop_pair = ("%1", "%5")
        app._review_loop.arm(pending_work=False)
        app._loop_auto_triage = True
        app._sync_loop_publication()
        ca._tick(app, 4)
        case.assert_triaged_once(_mon)
        self.assertEqual(app._loop_publisher.statuses(),
                         ["waiting", "delivering", "waiting"])

    def test_a_vetoed_delivery_is_published_as_holding(self):
        app, _mon, _snap = self._armed(typed_tail=ca._rlfx.CLAUDE_DIALOG_RAW)
        ca._tick(app, 3)
        self.assertEqual(app._loop_publisher.statuses()[-1], "holding")

    def test_a_manual_disarm_withdraws_it(self):
        app, _mon, _snap = self._armed()
        asyncio.run(app.action_toggle_review_loop())
        self.assertIsNone(app._loop_publisher.wanted[-1])
        ca._tick(app, 1)
        self.assertEqual(len(app._loop_publisher.ticks), 1,
                         "a disarmed tick must still retry a failed clear")

    def test_an_automatic_disarm_withdraws_it(self):
        app, _mon, _snap = self._armed()
        app._loop_auto_disarm(rl.DISARM_NO_DETECTOR, subject="x")
        self.assertIsNone(app._loop_publisher.wanted[-1])

    def test_only_our_own_shadows_published_state_is_evidence(self):
        app, mon, _snap = self._armed()
        for pane_id, want in (("%5", "fired"), ("%6", None)):
            snap = SimpleNamespace(pane=SimpleNamespace(
                pane_id=pane_id, shadow_loop="fired"))
            mon.get_shadow_snapshot = lambda followed, snap=snap: snap
            self.assertEqual(app._observed_loop_state(), want)
        mon.get_shadow_snapshot = lambda followed: None
        self.assertIsNone(app._observed_loop_state())

    def test_unmount_clears_before_the_client_closes(self):
        order = []

        async def step(name):
            order.append(name)

        app, _mon, _snap = self._app()
        app._loop_publisher = SimpleNamespace(close=lambda: step("publisher"))
        app._monitor = SimpleNamespace(
            close_control_client=lambda: step("client"))
        asyncio.run(app.on_unmount())
        self.assertEqual(order, ["publisher", "client"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
