#!/usr/bin/env python3
"""The processing line of the frozen-agent drop dialogs (lib/frozen_drop_line.py).

Every dialog is opened by its real caller and driven with its real controls:
the `k` confirms of `ait frozenagent`, the monitor and the minimonitor, the `h`
result dialog and the `F` fleet details. The derivation is a fake that finishes
its result and then holds it, so each completion order is produced on purpose;
every case asserts that the fake ran. The transient-registry cases run the real
derivation on a scratch repository.

Run: python3 tests/test_monitor_frozen_drop_line.py
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
for _p in (".aitask-scripts/board", ".aitask-scripts/lib", ".aitask-scripts", "tests"):
    sys.path.insert(0, str(REPO_ROOT / _p))

os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

from textual.app import App  # noqa: E402

# Modules, so their cases are not collected here a second time.
import test_frozen_processing as fpt  # noqa: E402
import test_frozenagent_app as fat  # noqa: E402
import test_monitor_sitrep_harvest_close as hct  # noqa: E402

import agent_sessions  # noqa: E402
import frozen_drop_line as fdl  # noqa: E402
import frozen_processing as fp  # noqa: E402
import frozen_sitrep as fs  # noqa: E402
import frozenagent.frozenagent_app as fa  # noqa: E402
import sitrep_focus as sfo  # noqa: E402
from monitor import frozen_fleet_dialog as ffd  # noqa: E402
from monitor.minimonitor_app import MiniMonitorApp  # noqa: E402
from monitor.monitor_app import MonitorApp  # noqa: E402

RID = "7f3a2c1d"
ROOT = "/fleet/alpha"
TS = "2026-09-04T09:20:00Z"
CHECKING = "Processing: checking…"
ELIGIBLE = "Drop: eligible"
CHANGED = "changed since this dialog opened"
IN_FLIGHT = "a restore, drop or harvest holds this agent"


def make_status(rec, *, drop="eligible", finished="yes", pending=(), reasons=()):
    info = fp.RecordInfo(rec.id, rec.window, rec.task_id, rec.frozen_at,
                         sfo.instance_token(rec), "d" * 64)
    F = fp.Field
    return fp.AgentStatus(
        info, F("present"), F("certified_linked"), fp.Review("done"), F("none"),
        F("none"), F(drop, "receipt_unreadable" if drop == "unknown" else ""),
        fp.Finished(finished, tuple(reasons), tuple(pending)),
        fp.NextAction("drop_ready" if finished == "yes" else "review_start"))


class Held:
    """A ``status_for`` that derives, then holds the finished result."""

    def __init__(self, make=make_status, *, held=True) -> None:
        self.calls: list = []
        self.derived = threading.Event()
        self.gate = threading.Event()
        self.make = make
        if not held:
            self.gate.set()

    def __call__(self, rec):
        self.calls.append(rec.id)
        got = self.make(rec)
        self.derived.set()
        self.gate.wait(10)
        return got


async def until(pilot, pred, what="the condition"):
    end = time.monotonic() + 8
    while not pred():
        if time.monotonic() > end:
            raise AssertionError(f"timed out waiting for {what}")
        await pilot.pause(0.01)


def screen_text(app) -> str:
    return "\n".join(s.text for s in
                     app.screen._compositor.render_strips(app.screen.size))


class HostApp(App):
    """Any app that shows the dialog a real caller built."""


# --- the surfaces: how each real dialog is opened ------------------------------

class Surface:
    name = ""
    confirm = cancel = focus = None        # button ids

    def __init__(self, case) -> None:
        self.case = case
        self.acted: list = []

    def app(self):
        return HostApp()

    async def open(self, app, pilot) -> None:
        raise NotImplementedError

    def drops(self) -> int:
        return len(self.acted)


class Viewer(Surface):
    name = "ait frozenagent k"
    confirm, cancel, focus = "fa-confirm-yes", "fa-confirm-no", "fa-confirm-no"

    def app(self):
        self.tmux = fat.FakeTmux()
        patcher = mock.patch.object(fa, "_TMUX", self.tmux)
        patcher.start()
        self.case.addCleanup(patcher.stop)
        return fa.FrozenAgentApp(RID)

    async def open(self, app, pilot):
        await pilot.press("k")

    def drops(self):
        return sum(f"drop {RID}" in str(c) for c in self.tmux.run_shell_argvs())


class MonitorK(Surface):
    name, cls = "monitor k", MonitorApp
    confirm, cancel, focus = "btn-confirm", "btn-cancel", "btn-cancel"
    state = ""

    async def open(self, app, pilot):
        owner = self.cls.__new__(self.cls)
        owner.push_screen = app.push_screen
        owner._drop_frozen = self.acted.append
        snap = hct.snapshot(frozen=True, record=RID)
        snap.frozen_sitrep = self.state
        owner._confirm_drop_frozen(snap)


class MiniK(MonitorK):
    name, cls = "minimonitor k", MiniMonitorApp


class HarvestH(Surface):
    name = "h"
    confirm, cancel = "btn-confirm", "btn-cancel"

    async def open(self, app, pilot):
        snap = hct.snapshot(frozen=True, record=RID)
        host = hct._Host(snap, state="frozen",
                         identities=[hct.ident_line(frozen=RID)],
                         harvest=(0, f"HARVEST_NONE:{RID}|nothing_found\n"))
        host._monitor.option = (True, RID)
        host.dropped = self.acted
        await host._harvest_close(snap, "frozen", ROOT)
        [(dialog, callback)] = host.pushed
        app.push_screen(dialog, callback)


class HarvestReviewH(HarvestH):
    """A successful harvest that also kept output for review: its verdict wraps
    to three lines in 40 columns, the tallest header and verdict of the four."""
    name = "h with a review"

    async def open(self, app, pilot):
        out = (f"HARVEST_ITEM:{RID}|c3|added|question|-\n"
               f"HARVEST_REVIEW:{RID}|c3|added|case=k1|banner_unparsed\n"
               f"HARVESTED:{RID}|added=1|existing=0|review=c3\n")
        report = hct.sc.parse_harvest_output(0, out)
        self.case.assertTrue(report.ok and report.reviews, report)
        app.push_screen(
            hct.sc.HarvestResultDialog("agent-pick-2584_3", "frozen", report,
                                       record_id=RID),
            lambda yes: self.acted.append(yes) if yes else None)


class FleetF(Surface):
    name = "F details"
    task = "1705"

    async def open(self, app, pilot):
        census = ffd.parse_census("\n".join([
            f"CENSUS_ROOT:ok|alpha|1|0|0|0|0|0|{ROOT}",
            f"CENSUS:{RID}|open|%9|agent-pick-1705|{self.task}|{TS}|{ROOT}",
            "CENSUS_COUNT:1"]))
        self.case.assertTrue(census.ok, census.problem)
        app.push_screen(ffd.FrozenFleetModal(census, {}, current_root=ROOT))
        await pilot.pause()
        await pilot.press("down", "enter")


DROP_CONFIRMS = (Viewer, MonitorK, MiniK)
WITH_BUTTONS = DROP_CONFIRMS + (HarvestH,)
ALL = WITH_BUTTONS + (FleetF,)


class Base(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name) / "agent_sessions.json"
        env = mock.patch.dict(os.environ, {
            "AITASKS_AGENT_SESSIONS_FILE": str(self.store),
            "AITASKS_FROZEN_DIR": tmp.name})
        env.start()
        self.addCleanup(env.stop)
        body = mock.patch.object(
            ffd.FrozenFleetModal, "_load_task_body",
            staticmethod(lambda root, task: ffd.TaskBody("ok", "The body")))
        body.start()
        self.addCleanup(body.stop)
        self.write()

    def write(self, **over) -> None:
        self.store.write_text(json.dumps(
            {"version": 1, "sessions": [fat._record(RID, root=ROOT, **over)]}))

    def change(self, fn) -> None:
        sf = agent_sessions.load()
        fn(sf)
        agent_sessions.dump(sf)

    @contextlib.asynccontextmanager
    async def shown(self, surface, held, size=(100, 40)):
        app = surface.app()
        try:
            with mock.patch.object(fp, "status_for", held):
                async with app.run_test(size=size) as pilot:
                    try:
                        await pilot.pause()
                        await surface.open(app, pilot)
                        await until(pilot, lambda: app.screen.query(fdl.ProcessingLine),
                                    "the dialog")
                        await pilot.pause()
                        line = app.screen.query_one(fdl.ProcessingLine)
                        yield app, pilot, line
                    finally:
                        held.gate.set()
        finally:
            held.gate.set()

    def each(self, surfaces, body, **kw):
        for cls in surfaces:
            with self.subTest(surface=cls.name):
                self.write()
                asyncio.run(body(cls(self), **kw))

    @staticmethod
    def text(line) -> str:
        return str(line.render())

    async def filled(self, pilot, line) -> str:
        await until(pilot, lambda: self.text(line) != CHECKING, "the filled line")
        return self.text(line)

    async def click(self, app, pilot, button) -> bool:
        region = app.screen.query_one(f"#{button}").region
        return await pilot.click(f"#{button}", offset=(region.width // 2,
                                                       region.height // 2))


class OrderTests(Base):
    """Every order of result, buttons and dismissal."""

    def test_opens_at_once_and_is_filled(self):
        async def body(surface):
            held = Held()
            async with self.shown(surface, held) as (app, pilot, line):
                await until(pilot, held.derived.is_set)
                self.assertEqual(CHECKING, self.text(line))
                if surface.focus:
                    self.assertEqual(surface.focus, app.focused.id)
                held.gate.set()
                got = await self.filled(pilot, line)
                self.assertIn(ELIGIBLE, got)
                self.assertIn("Processing: finished", got)
                if surface.focus:
                    self.assertEqual(surface.focus, app.focused.id)
            self.assertEqual([RID], held.calls)
            self.assertEqual(0, surface.drops())
        self.each(ALL, body)

    def test_the_drop_button_works_pending_and_filled(self):
        async def body(surface, pending):
            held = Held(held=pending)
            async with self.shown(surface, held) as (app, pilot, line):
                await until(pilot, held.derived.is_set)
                if not pending:
                    await self.filled(pilot, line)
                dialog = app.screen
                self.assertTrue(await self.click(app, pilot, surface.confirm))
                await until(pilot, lambda: app.screen is not dialog)
                self.assertEqual(1, surface.drops())
                held.gate.set()
                await pilot.pause(0.05)
                if pending:
                    self.assertEqual(CHECKING, self.text(line), "a late result landed")
            self.assertEqual([RID], held.calls)
        for pending in (True, False):
            with self.subTest(pending=pending):
                self.each(WITH_BUTTONS, body, pending=pending)

    def test_leaving_while_pending_drops_the_late_result(self):
        async def body(surface, how):
            held = Held()
            async with self.shown(surface, held) as (app, pilot, line):
                await until(pilot, held.derived.is_set)
                dialog = app.screen
                if how == "button":
                    self.assertTrue(await self.click(app, pilot, surface.cancel))
                else:
                    await pilot.press(how)
                await until(pilot, lambda: app.screen is not dialog)
                held.gate.set()
                await pilot.pause(0.05)
                self.assertEqual(CHECKING, self.text(line))
            self.assertEqual([RID], held.calls)
            self.assertEqual(0, surface.drops())
        for how in ("button", "escape"):
            with self.subTest(how=how):
                self.each(WITH_BUTTONS, body, how=how)
        for how in ("enter", "q", "escape"):
            with self.subTest(how=how):
                self.each((FleetF,), body, how=how)

    def test_enter_on_a_fresh_drop_confirm_cancels(self):
        async def body(surface):
            held = Held(held=False)
            async with self.shown(surface, held) as (app, pilot, line):
                await self.filled(pilot, line)
                dialog = app.screen
                await pilot.press("enter")
                await until(pilot, lambda: app.screen is not dialog)
            self.assertEqual(0, surface.drops())
        self.each(DROP_CONFIRMS, body)

    def test_fleet_body_and_status_finish_in_either_order(self):
        for first in ("body", "status"):
            with self.subTest(first=first):
                gate = threading.Event()
                self.addCleanup(gate.set)

                def loader(root, task):
                    gate.wait(10)
                    return ffd.TaskBody("ok", "The body")

                async def body():
                    held = Held()
                    with mock.patch.object(ffd.FrozenFleetModal, "_load_task_body",
                                           staticmethod(loader)):
                        async with self.shown(FleetF(self), held) as (app, pilot, line):
                            def body_shown():
                                return bool(app.screen.query("#frozen-detail-desc"))
                            try:
                                if first == "body":
                                    gate.set()
                                    await until(pilot, body_shown)
                                    self.assertEqual(CHECKING, self.text(line))
                                    held.gate.set()
                                    await self.filled(pilot, line)
                                else:
                                    held.gate.set()
                                    await self.filled(pilot, line)
                                    self.assertFalse(body_shown())
                                    gate.set()
                                    await until(pilot, body_shown)
                                self.assertIn(ELIGIBLE, self.text(line))
                            finally:
                                gate.set()
                    self.assertEqual([RID], held.calls)
                asyncio.run(body())

    def test_fleet_records_without_a_task_or_task_file(self):
        async def body(task):
            surface, held = FleetF(self), Held(held=False)
            surface.task = task
            async with self.shown(surface, held) as (_app, pilot, line):
                self.assertIn(ELIGIBLE, await self.filled(pilot, line))
            self.assertEqual([RID], held.calls)
        asyncio.run(body(""))
        with mock.patch.object(ffd.FrozenFleetModal, "_load_task_body",
                               staticmethod(lambda r, t: ffd.TaskBody("missing", ""))):
            asyncio.run(body("1705"))


class PublicationTests(Base):
    """A finished result is held while the registry moves, then released."""

    def after(self, change, want, *, make=make_status, surfaces=ALL):
        async def body(surface):
            held = Held(make)
            async with self.shown(surface, held) as (_app, pilot, line):
                await until(pilot, held.derived.is_set)
                change()
                held.gate.set()
                got = await self.filled(pilot, line)
                self.assertTrue(got.startswith("Processing: unknown — "), got)
                self.assertIn(want, got)
                self.assertNotIn(ELIGIBLE, got)
            self.assertEqual([RID], held.calls)
        self.each(surfaces, body)

    def test_frozen_again(self):
        self.after(lambda: self.write(frozen_at="2026-09-05T10:00:00Z"), CHANGED)

    def test_a_lease_taken(self):
        self.after(lambda: self.change(lambda sf: agent_sessions.lease_take(
            sf, RID, owner_pid=os.getpid())), IN_FLIGHT)

    def test_a_restore_begun(self):
        self.after(lambda: self.change(lambda sf: agent_sessions.restore_begin(
            sf, RID, mode="resume", owner_pid=os.getpid())), IN_FLIGHT)

    def test_dropped(self):
        self.after(lambda: self.store.write_text('{"version": 1, "sessions": []}'),
                   "no longer frozen")

    def test_an_unreadable_registry_is_not_a_vanished_agent(self):
        for how in (lambda: self.store.write_text(""), self.store.unlink,
                    lambda: self.store.write_text("{")):
            self.after(how, "the list of agent sessions cannot be read",
                       surfaces=(MiniK,))

    def test_an_exception(self):
        def boom(_rec):
            raise RuntimeError("[red]boom")

        async def body(surface):
            calls = []

            class Boom(Held):
                def __call__(self, rec):
                    calls.append(rec.id)
                    boom(rec)
            async with self.shown(surface, Boom()) as (_app, pilot, line):
                self.assertEqual("Processing: unknown — the check failed",
                                 await self.filled(pilot, line))
            self.assertEqual([RID], calls)
        self.each(ALL, body)

    def test_a_timeout(self):
        async def body(surface):
            held = Held()
            async with self.shown(surface, held) as (_app, pilot, line):
                self.assertEqual("Processing: unknown — the check took too long",
                                 await self.filled(pilot, line))
            self.assertEqual([RID], held.calls)
        with mock.patch.object(fdl, "PROCESSING_LINE_TIMEOUT", 0.1):
            self.each(ALL, body)

    def test_nothing_is_derived_for_an_unusable_record(self):
        async def run(line, want):
            held = Held(held=False)
            app = HostApp()
            with mock.patch.object(fp, "status_for", held):
                async with app.run_test() as pilot:
                    await app.mount(line)
                    self.assertIn(want, await self.filled(pilot, line))
            self.assertEqual([], held.calls)
        asyncio.run(run(fdl.ProcessingLine(""), "carries no record id"))
        asyncio.run(run(fdl.ProcessingLine("0badcafe"), "no longer frozen"))
        asyncio.run(run(fdl.ProcessingLine(RID, expect_frozen_at="2020-01-01T00:00:00Z"),
                        CHANGED))
        self.store.write_text("")
        asyncio.run(run(fdl.ProcessingLine(RID), "cannot be read"))

    def test_text_is_never_markup(self):
        held = Held(lambda rec: make_status(rec, finished="no",
                                            pending=("[red]x[/] [/]",)), held=False)

        async def run():
            async with self.shown(MiniK(self), held) as (_app, pilot, line):
                self.assertIn("[red]x[/] [/]", await self.filled(pilot, line))
        asyncio.run(run())


class BadgeTests(Base):
    """The snapshot's badge can be older than the line."""

    def shown_text(self, cls, state, make, *, change=None, timeout=5.0) -> str:
        surface, out = cls(self), {}
        surface.state = state
        self.write()

        async def run():
            held = Held(make)
            async with self.shown(surface, held) as (app, pilot, line):
                await until(pilot, held.derived.is_set)
                out["pending"] = screen_text(app)
                if change:
                    change()
                if timeout == 5.0:
                    held.gate.set()
                await self.filled(pilot, line)
                await pilot.pause()
                out["filled"] = screen_text(app)
            self.assertEqual([RID], held.calls)
        with mock.patch.object(fdl, "PROCESSING_LINE_TIMEOUT", timeout):
            asyncio.run(run())
        self.assertNotIn("drop ok", out["pending"])
        return out["filled"]

    @staticmethod
    def no_capture(rec):
        """The saved output is gone: eligible, with the processing unknown."""
        got = make_status(rec, finished="unknown", reasons=("capture_missing",))
        assert got.drop.value == fp.ELIGIBLE and got.has_unknown
        return got

    def test_the_positive_control_has_nothing_unknown(self):
        rec = agent_sessions.read_drop_record_strict(RID)[1]
        self.assertFalse(make_status(rec).has_unknown)

    def test_a_stale_positive_badge_is_never_shown(self):
        cases = (
            ("harvest first", dict(make=lambda r: make_status(
                r, drop="harvest_first", finished="no", pending=("a harvest",)))),
            ("unknown", dict(make=lambda r: make_status(
                r, drop="unknown", finished="unknown", reasons=("receipt_unreadable",)))),
            ("eligible, processing unknown", dict(make=self.no_capture)),
            ("refused", dict(make=make_status, change=lambda: self.write(
                frozen_at="2026-09-05T10:00:00Z"))),
            ("timeout", dict(make=make_status, timeout=0.3)),
        )
        for cls in (MonitorK, MiniK):
            for name, kw in cases:
                with self.subTest(app=cls.name, case=name):
                    self.assertNotIn("drop ok", self.shown_text(
                        cls, fs.TRIAGE_OPEN, **kw))

    def test_the_badge_beside_a_fresh_eligible(self):
        for cls in (MonitorK, MiniK):
            with self.subTest(app=cls.name):
                self.assertIn("Badge: drop ok, triage", self.shown_text(
                    cls, fs.TRIAGE_OPEN, make_status))
                self.assertNotIn("Badge:", self.shown_text(
                    cls, fs.UNHARVESTED, make_status))


class SmallScreenTests(Base):
    @staticmethod
    def long(rec):
        return make_status(rec, finished="no", pending=tuple(
            f"a decision on c{n} from the session" for n in range(10, 16)))

    async def press_one(self, surface, size, fill, button, resize=None):
        held = Held(self.long, held=not fill)
        async with self.shown(surface, held, size=size) as (app, pilot, line):
            await until(pilot, held.derived.is_set)
            if fill:
                await self.filled(pilot, line)
            if resize:
                await pilot.resize_terminal(*resize)
            await pilot.pause()
            await pilot.pause()
            dialog = app.screen
            self.assertTrue(await self.click(app, pilot, getattr(surface, button)))
            await until(pilot, lambda: app.screen is not dialog)
        self.assertEqual(int(button == "confirm"), surface.drops())

    def test_a_review_bearing_harvest_around_the_compact_breakpoint(self):
        for height in (18, 20, 22, 23, 24, 25, 26, 27, 28, 30):
            for fill in (False, True):
                for button in ("confirm", "cancel"):
                    with self.subTest(height=height, fill=fill, button=button):
                        self.write()
                        asyncio.run(self.press_one(
                            HarvestReviewH(self), (40, height), fill, button))

    def test_the_harvest_dialog_follows_a_resize(self):
        for start, end in (((80, 40), (40, 24)), ((40, 30), (40, 20))):
            for button in ("confirm", "cancel"):
                with self.subTest(end=end, button=button):
                    self.write()
                    asyncio.run(self.press_one(HarvestReviewH(self), start, True,
                                               button, resize=end))

    def test_both_buttons_take_a_centre_click(self):
        body = self.press_one
        for size in ((40, 20), (80, 24)):
            for fill in (False, True):
                for button in ("confirm", "cancel"):
                    with self.subTest(size=size, fill=fill, button=button):
                        self.each(WITH_BUTTONS, body, size=size, fill=fill,
                                  button=button)


class TransientRegistryTests(fpt.Case):
    """The real derivation, with the registry away while it reads."""

    def run_line(self, status_for) -> str:
        async def run():
            app, line = HostApp(), fdl.ProcessingLine(self.rid)
            with mock.patch.object(fp, "status_for", status_for):
                async with app.run_test() as pilot:
                    await app.mount(line)
                    await until(pilot, lambda: str(line.render()) != CHECKING)
                    return str(line.render())
        with mock.patch.dict(os.environ, self.env, clear=True):
            self.path = agent_sessions.sessions_path()
            self.saved = self.path.read_bytes()
            try:
                return asyncio.run(run())
            finally:
                self.path.write_bytes(self.saved)

    def away(self, how) -> None:
        self.path.write_bytes(b"") if how == "blank" else self.path.unlink()

    def test_a_brief_loss_is_not_a_vanished_agent(self):
        self.rid = self.make_record(fpt.TEXT)
        real, reasons = fp.status_for, []

        def first(rec):
            self.away(how)
            got = real(rec)
            self.path.write_bytes(self.saved)
            reasons.append((got.finished.reasons, bool(got.record.instance)))
            return got

        def second(rec):
            got = fp.status(rec.id, str(self.repo), str(self.store()),
                            seam=lambda p, _r: self.away(how) if p == "derived" else None)
            self.path.write_bytes(self.saved)
            reasons.append((got.finished.reasons, bool(got.record.instance)))
            return got

        for how in ("blank", "missing"):
            for read in (first, second):
                with self.subTest(how=how, read=read.__name__):
                    got = self.run_line(read)
                    self.assertIn("something changed while this was read", got)
                    self.assertNotIn("no longer frozen", got)
        gone = ("record_gone",)
        self.assertEqual([(gone, False), (gone, True)] * 2, reasons)

    def test_a_record_that_is_really_gone_says_so(self):
        self.rid = self.make_record(fpt.TEXT)
        real = fp.status_for

        def dropped(rec):
            self.path.write_text('{"version": 1, "sessions": []}')
            return real(rec)
        self.assertIn("no longer frozen", self.run_line(dropped))

    def test_the_undisturbed_line(self):
        self.rid = self.make_record(fpt.TEXT)
        got = self.run_line(fp.status_for)
        self.assertIn("Drop: harvest first", got)
        self.assertIn("Processing: not finished", got)


class StartupTests(unittest.TestCase):
    def test_the_viewer_does_not_import_the_derivation(self):
        code = ("import sys; import frozenagent.frozenagent_app as a; "
                "assert a.ProcessingLine; "
                "print('frozen_processing' in sys.modules)")
        scripts = REPO_ROOT / ".aitask-scripts"
        got = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, timeout=60,
            env={**os.environ, "PYTHONPATH": f"{scripts}:{scripts / 'lib'}"})
        self.assertEqual("False", got.stdout.strip(), got.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
