#!/usr/bin/env python3
"""Behavioural pins for the sitrep TUI's actions (t2211_3).

The fixture store is the one ``tests/test_sitrep_tui_app.py`` builds through
the REAL writer (its ``build_fixture`` / ``writer`` helpers, imported by name --
never a test class), built once here into this module's own template and copied
per test. Writes in these tests go through the real writer too: the app's
runner is a recording wrapper that runs the store scripts for real and answers
the harvest / refresh / open scripts from canned output.

Groups worth naming:

``DismissTests``
    ``--expect-rev`` is the rev the user SAW. A change in between comes back
    ``STALE:`` and the dialog is asked again with the new rev -- the item is
    dismissed once, never blindly.

``RestoreRaceTests``
    The confirm dialog is gated on a cached parse error, but the writer decides
    under its lock (``restore --if-damaged``). A repair plus a newer write while
    the dialog is open must survive; the pre-fix control (the unconditional
    verb) rolls the newer write back, proving the test sees the hazard.

``DetailFreshnessTests``
    Details are snapshots. An item whose rev moved since they opened launches
    nothing: the details are refreshed and the key must be pressed again.

``OpenInBoardTests``
    The board may live in another session of the project; the client is
    switched there, and a failed switch is reported with the session's name.

Run: python3 -m pytest tests/test_sitrep_tui_actions.py -q
"""

from __future__ import annotations

import asyncio
import gc
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
import weakref
from pathlib import Path
from unittest import mock

from textual.color import Color

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / ".aitask-scripts"
for _p in (str(Path(__file__).resolve().parent), str(SCRIPTS), str(SCRIPTS / "lib")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import test_sitrep_tui_app as base  # noqa: E402  (helpers only, never a test class)

import agent_launch_utils as alu  # noqa: E402
import sitrep_todo as st  # noqa: E402
from monitor.sitrep_close import run_owned_group  # noqa: E402
from sitrep_tui import sitrep_tui_actions as actions  # noqa: E402
from sitrep_tui import sitrep_tui_app as appmod  # noqa: E402
from sitrep_tui import sitrep_tui_model as model  # noqa: E402

SIZE = (120, 30)
NOW = base.NOW

_TEMPLATE: "tempfile.TemporaryDirectory | None" = None
_FACTS: dict = {}


def setUpModule():  # noqa: N802
    global _TEMPLATE, _FACTS
    _TEMPLATE = tempfile.TemporaryDirectory(prefix="sitrep_actions_fx_")
    _FACTS = base.build_fixture(Path(_TEMPLATE.name))


def tearDownModule():  # noqa: N802
    if _TEMPLATE is not None:
        _TEMPLATE.cleanup()
    base.cleanup_fixtures()


class Runner:
    """The app's runner seam: records every argv; canned answers by
    ``"<script basename> <verb>"`` first, then by script basename (a list is
    consumed in order, a callable is called with the argv), everything else
    runs FOR REAL with the app's own cwd/env rule."""

    def __init__(self, root: str, canned: "dict | None" = None):
        self.root = root
        self.canned = dict(canned or {})
        self.calls: list = []

    async def __call__(self, argv, timeout):
        argv = [str(a) for a in argv]
        self.calls.append(argv)
        name = Path(argv[0]).name
        verb = argv[1] if len(argv) > 1 else ""
        answer = self.canned.get(f"{name} {verb}", self.canned.get(name))
        if isinstance(answer, list) and answer:
            answer = answer.pop(0)
        if callable(answer):
            answer = await answer(argv)
        if isinstance(answer, tuple):
            return answer
        return await run_owned_group(argv, timeout=timeout, cwd=self.root,
                                     env=actions.writer_env())

    def names(self) -> list:
        return [Path(c[0]).name for c in self.calls]


class _Case(unittest.IsolatedAsyncioTestCase):
    def template(self) -> str:
        return _TEMPLATE.name

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sitrep_actions_")
        self.addCleanup(tmp.cleanup)
        work = Path(tmp.name)
        shutil.copytree(self.template(), work, symlinks=True, dirs_exist_ok=True)
        link = work / "repo" / "escape.md"
        link.unlink()
        os.symlink(work / "outside" / "secret.txt", link)
        self.root = str(work / "repo")
        self.store_dir = os.path.join(self.root, ".aitask-sitrep")
        self.ids = _FACTS["ids"]
        patcher = mock.patch.dict(os.environ, {"AITASK_SITREP_NOW": NOW,
                                               "AIT_SKIP_TERMINAL_CHECK": "1"})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("AITASK_SITREP_DIR", None)
        self.toasts: list = []

    def make_app(self, runner=None, **kw) -> appmod.SitrepTuiApp:
        self.runner = runner or Runner(self.root)
        app = appmod.SitrepTuiApp(self.root, self.store_dir, reload_interval=3600.0,
                                  runner=self.runner, **kw)
        real_notify = app.notify

        def notify(message, *a, **k):
            self.toasts.append(str(message))
            return real_notify(message, *a, **k)

        app.notify = notify
        return app

    def writer(self, *args, stdin: str = "") -> str:
        return base.writer(self.root, *args, stdin=stdin)

    def item(self, name: str) -> "st.Item":
        store = st.load_todo_for_read(self.store_dir)
        return store.items[self.ids[name]]

    def todo_text(self) -> str:
        with open(os.path.join(self.store_dir, "todo.md"), encoding="utf-8") as fh:
            return fh.read()

    def select(self, app, num: int) -> None:
        ol = app.screen_stack[0].query_one("#st-list")
        ol.highlighted = ol.get_option_index(f"c{num}")

    async def until(self, pilot, cond, what: str = "condition", timeout: float = 30.0):
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while not cond():
            if loop.time() > end:
                self.fail(f"timed out waiting for {what}")
            await pilot.pause(0.05)

    async def open_details(self, app, pilot, num: int):
        self.select(app, num)
        await pilot.press("enter")
        await pilot.pause()
        self.assertIsInstance(app.screen, appmod.ItemDetailScreen)
        return app.screen

    def shown(self, app, action: str) -> bool:
        return bool(app.check_action(action, ()))

    def toast_with(self, text: str) -> bool:
        return any(text in t for t in self.toasts)


class _DirCase(_Case):
    """A copy of the directions world (``base.add_directions``, t2335_5):
    ``self.dir_ids`` names its items."""

    def template(self) -> str:
        return str(base._DirFixture.template())

    def setUp(self):
        super().setUp()
        self.dir_ids = base._DirFixture.ids

    def dir_list(self, app) -> list:
        ol = app.screen_stack[0].query_one("#st-list")
        return [ol.get_option_at_index(i).id for i in range(ol.option_count)]

    async def to_directions(self, app, pilot) -> None:
        app._select_tab("directions")
        await pilot.pause()

    def select_row(self, app, oid: str) -> None:
        ol = app.screen_stack[0].query_one("#st-list")
        ol.highlighted = ol.get_option_index(oid)
        app.refresh_bindings()


# -- dismiss ---------------------------------------------------------------------

class DismissTests(_Case):
    async def submit_reason(self, app, pilot, reason: str) -> None:
        await self.until(pilot, lambda: isinstance(app.screen, actions.DismissDialog),
                         "the dismiss dialog")
        app.screen.query_one("#dd-reason").value = reason
        await pilot.press("enter")

    async def test_dismiss_writes_the_reason_once(self):
        num = self.ids["push"]
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.select(app, num)
            await pilot.press("x")
            await self.submit_reason(app, pilot, "done by hand")
            await self.until(pilot, lambda: self.toast_with(f"c{num} dismissed"), "toast")
            it = self.item("push")
            self.assertEqual((it.state, it.outcome), ("dismissed", "user: done by hand"))
            self.assertEqual(app.store.items[num].state, "dismissed", "reloaded")
            dismisses = [c for c in self.runner.calls if c[1:2] == ["dismiss"]]
            self.assertEqual(len(dismisses), 1)
            self.assertIn("--expect-rev", dismisses[0])

    async def test_cancel_writes_nothing(self):
        before = self.todo_text()
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.select(app, self.ids["push"])
            await pilot.press("x")
            await self.until(pilot, lambda: isinstance(app.screen, actions.DismissDialog),
                             "the dismiss dialog")
            await pilot.press("escape")
            await self.until(pilot, lambda: not isinstance(app.screen, actions.DismissDialog),
                             "dialog closed")
            await app.workers.wait_for_complete()
        self.assertEqual(self.todo_text(), before)
        self.assertEqual(self.runner.calls, [])

    async def test_an_empty_reason_is_refused_in_the_dialog(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.select(app, self.ids["push"])
            await pilot.press("x")
            await self.submit_reason(app, pilot, "   ")
            await pilot.pause()
            self.assertIsInstance(app.screen, actions.DismissDialog)
            self.assertIn("required", str(app.screen.query_one("#dd-notice").content))
            await pilot.press("escape")
            await app.workers.wait_for_complete()
        self.assertEqual(self.runner.calls, [])

    async def test_stale_asks_again_with_the_new_rev_never_blind(self):
        num = self.ids["push"]
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            seen_rev = app.store.items[num].rev
            self.select(app, num)
            await pilot.press("x")
            await self.until(pilot, lambda: isinstance(app.screen, actions.DismissDialog),
                             "the dismiss dialog")
            # Someone changes the item while the dialog is open.
            self.writer("update", f"c{num}", "--title", "Push main (renamed)")
            new_rev = self.item("push").rev
            await self.submit_reason(app, pilot, "obsolete")
            await self.until(
                pilot, lambda: (isinstance(app.screen, actions.DismissDialog)
                                and "changed since you looked"
                                in str(app.screen.query_one("#dd-notice").content)),
                "the re-asked dialog")
            notice = str(app.screen.query_one("#dd-notice").content)
            self.assertIn(f"rev {seen_rev}→{new_rev}", notice)
            self.assertEqual(app.screen.query_one("#dd-reason").value, "obsolete",
                             "the typed reason is kept")
            self.assertEqual(self.item("push").state, "open", "the STALE write wrote nothing")
            await pilot.press("enter")
            await self.until(pilot, lambda: self.toast_with(f"c{num} dismissed"), "toast")
        dismisses = [c for c in self.runner.calls if c[1:2] == ["dismiss"]]
        self.assertEqual([c[c.index("--expect-rev") + 1] for c in dismisses],
                         [str(seen_rev), str(new_rev)])
        it = self.item("push")
        self.assertEqual((it.state, it.title), ("dismissed", "Push main (renamed)"))

    async def test_stale_on_an_item_closed_meanwhile_stops(self):
        num = self.ids["push"]
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.select(app, num)
            await pilot.press("x")
            await self.until(pilot, lambda: isinstance(app.screen, actions.DismissDialog),
                             "the dismiss dialog")
            self.writer("set-state", f"c{num}", "done", "--outcome", "elsewhere")
            await self.submit_reason(app, pilot, "obsolete")
            await self.until(pilot, lambda: self.toast_with("is now done"), "toast")
            self.assertNotIsInstance(app.screen, actions.DismissDialog)
        self.assertEqual(self.item("push").state, "done")

    async def test_lock_busy_offers_a_retry(self):
        num = self.ids["push"]
        runner = Runner(self.root, {"aitask_sitrep_todo.sh": [(3, "LOCK_BUSY")]})
        app = self.make_app(runner)
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.select(app, num)
            await pilot.press("x")
            await self.submit_reason(app, pilot, "busy test")
            await self.until(
                pilot, lambda: (isinstance(app.screen, actions.DismissDialog)
                                and "busy" in str(app.screen.query_one("#dd-notice").content)),
                "the retry dialog")
            self.assertEqual(self.item("push").state, "open")
            await pilot.press("enter")
            await self.until(pilot, lambda: self.toast_with(f"c{num} dismissed"), "toast")
        self.assertEqual(self.item("push").state, "dismissed")

    async def test_store_unusable_shows_an_error_with_the_restore_key(self):
        runner = Runner(self.root, {"aitask_sitrep_todo.sh": [(4, "Error: damaged")]})
        app = self.make_app(runner)
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.select(app, self.ids["push"])
            await pilot.press("x")
            await self.submit_reason(app, pilot, "x")
            await self.until(pilot, lambda: isinstance(app.screen, actions.ResultDialog),
                             "the error panel")
            body = app.screen.body_text()
            self.assertIn("Nothing was dismissed (exit 4)", body)
            self.assertIn("Press R to restore", body)

    async def test_dismiss_from_details_closes_the_snapshot(self):
        num = self.ids["push"]
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await self.open_details(app, pilot, num)
            await pilot.press("x")
            await self.submit_reason(app, pilot, "from details")
            await self.until(pilot, lambda: self.toast_with(f"c{num} dismissed"), "toast")
            await self.until(pilot, lambda: app._is_main_screen(app.screen),
                             "details closed")
        self.assertEqual(self.item("push").outcome, "user: from details")


# -- restore ---------------------------------------------------------------------

def _damage(store_dir: str) -> None:
    path = os.path.join(store_dir, "todo.md")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text.replace("kind=task", "kind=bogus", 1))


def _recovered(store_dir: str) -> list:
    try:
        return sorted(os.listdir(os.path.join(store_dir, "recovered")))
    except FileNotFoundError:
        return []


class RestoreTests(_Case):
    async def test_restore_recovers_a_damaged_store(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.assertFalse(self.shown(app, "restore_store"), "hidden on a healthy store")
            _damage(self.store_dir)
            await app._poll_store()
            await pilot.pause()
            self.assertTrue(app.todo_error)
            self.assertTrue(self.shown(app, "restore_store"))
            banner = str(app.screen_stack[0].query_one("#st-banner").content)
            self.assertIn("Press R to restore", banner)
            self.assertNotIn("aitask_sitrep_todo.sh", banner)
            for action in actions.ITEM_ACTIONS:
                self.assertFalse(self.shown(app, action), f"{action} on an unusable store")
            await pilot.press("R")
            await self.until(pilot, lambda: isinstance(app.screen, actions.ConfirmDialog),
                             "the confirm dialog")
            app.screen.query_one("#cd-confirm").press()
            await self.until(pilot, lambda: isinstance(app.screen, actions.ResultDialog),
                             "the result panel")
            self.assertIn("todo.md: restored the last good generation", app.screen.body_text())
            self.assertEqual(app.todo_error, "", "reloaded and readable")
        self.assertIn(["restore", "todo", "--if-damaged"], [c[1:] for c in self.runner.calls])

    async def _race(self, runner) -> str:
        app = self.make_app(runner)
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            _damage(self.store_dir)
            await app._poll_store()
            await pilot.press("R")
            await self.until(pilot, lambda: isinstance(app.screen, actions.ConfirmDialog),
                             "the confirm dialog")
            # While the dialog is open: a CLI repair, then a NEWER write.
            self.writer("restore", "todo")
            self.writer("add", "--kind", "action", "--title", "Newer than the repair",
                        "--group", "now")
            self.recovered_before = _recovered(self.store_dir)
            app.screen.query_one("#cd-confirm").press()
            await self.until(pilot, lambda: isinstance(app.screen, actions.ResultDialog),
                             "the result panel")
            return app.screen.body_text()

    async def test_a_repair_while_the_dialog_is_open_is_never_rolled_back(self):
        body = await self._race(Runner(self.root))
        self.assertIn("todo.md is healthy again — nothing restored", body)
        self.assertIn("Newer than the repair", self.todo_text())
        self.assertEqual(_recovered(self.store_dir), self.recovered_before,
                         "nothing preserved: nothing was restored")

    async def test_pre_fix_control_the_unconditional_verb_rolls_it_back(self):
        root = self.root

        class _Unconditional(Runner):
            """The same flow with `--if-damaged` stripped: the pre-fix verb."""

            async def __call__(self, argv, timeout):
                argv = [str(a) for a in argv if str(a) != "--if-damaged"]
                return await super().__call__(argv, timeout)

        await self._race(_Unconditional(root))
        self.assertNotIn("Newer than the repair", self.todo_text(),
                         "the hazard is real: the unconditional verb loses the write")


# -- harvest + refresh -----------------------------------------------------------

_HARVEST_OK = ("HARVEST_ITEM:rec1|c90|added|task|t50\n"
               "HARVESTED:rec1|added=1|existing=0\n"
               "HARVEST_NONE:rec2|already_harvested\n"
               "HARVESTED:rec3|added=0|existing=2\n")
_REFRESH_OK = ("REFRESH_ITEM:c1|task|open->done|applied|status: Done\n"
               "REFRESHED:checked=3|changed=1|stale=0|kept=0|unknown=0\n")
_CRASH_OK = ("CRASH_ITEM:t42|c91|added|crashed\n"
             "CRASH_SKIP:t43|alive\n"
             "CRASHED:crashed=1|orphans=0|stale_locks=0|skipped=1|added=1|reopened=0|warned=0\n")


class HarvestRefreshTests(_Case):
    def assert_progress(self, screen, label):
        progress = screen.query_one("#refresh-progress")
        self.assertTrue(progress.display)
        self.assertEqual(progress.region.height, 1)
        self.assertTrue(screen.region.contains_region(progress.region))
        self.assertIs(screen.get_widget_at(*progress.region.center)[0], progress)
        self.assertEqual(progress.render_line(0).text.strip(), label)

    async def test_long_result_scrolls_and_close_is_clickable(self):
        output = "".join(f"REFRESH_ITEM:c{i}|still pending\n" for i in range(1, 46))
        output += "REFRESHED:checked=45|changed=0|stale=0|kept=45|unknown=0\n"
        for size in ((80, 24), (120, 30)):
            with self.subTest(size=size):
                runner = Runner(self.root, {
                    "aitask_sitrep_harvest.sh all": (0, _HARVEST_OK),
                    "aitask_sitrep_harvest.sh crashed": (0, _CRASH_OK),
                    "aitask_sitrep_refresh.sh": (0, output),
                })
                app = self.make_app(runner)
                async with app.run_test(size=size) as pilot:
                    await pilot.press("r")
                    await self.until(pilot, lambda: isinstance(app.screen, actions.ResultDialog),
                                     "the result")
                    await pilot.pause()
                    dialog = app.screen
                    close = dialog.query_one("#rd-close")
                    buttons = close.parent
                    box = buttons.parent
                    self.assertGreater(close.region.height, 0)
                    self.assertTrue(box.content_region.contains_region(close.region),
                                    (size, box.region, close.region))
                    self.assertTrue(dialog.region.contains_region(close.region))
                    self.assertGreater(box.max_scroll_y, 0)
                    await pilot.press("shift+tab", "end")
                    await self.until(pilot, lambda: box.scroll_offset.y == box.max_scroll_y,
                                     "the bottom of the result")
                    await pilot.pause()
                    scroll_region = box.scrollable_content_region
                    viewport = dialog._compositor.render_strips()
                    painted = [
                        row.crop(scroll_region.x, scroll_region.right).text.strip()
                        for row in viewport[scroll_region.y:buttons.region.y]
                    ]
                    self.assertIn("refreshed c45: still pending", painted)
                    self.assertTrue(await pilot.click("#rd-close"))
                    await self.until(pilot, lambda: app.screen is not dialog, "the result closed")

    async def test_confirm_dialog_grows_to_fit_and_keeps_buttons_visible(self):
        app = self.make_app()
        async with app.run_test(size=(80, 24)) as pilot:
            heights = []
            for question in ("Restore the store?", "Restore the store?\n" * 45):
                dialog = actions.ConfirmDialog("Restore", question)
                await app.push_screen(dialog)
                await pilot.pause()
                cancel = dialog.query_one("#cd-cancel")
                box = cancel.parent.parent
                self.assertTrue(box.content_region.contains_region(cancel.region))
                heights.append(box.region.height)
                self.assertTrue(await pilot.click("#cd-cancel"))
                await self.until(pilot, lambda: app.screen is not dialog, "the confirm closed")
            self.assertLess(heights[0], heights[1])

    async def test_a_key_run_shows_both_verdicts_and_the_lines(self):
        runner = Runner(self.root, {"aitask_sitrep_harvest.sh": (0, _HARVEST_OK),
                                    "aitask_sitrep_harvest.sh crashed": (0, _CRASH_OK),
                                    "aitask_sitrep_refresh.sh": (0, _REFRESH_OK)})
        app = self.make_app(runner)
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await pilot.press("r")
            await self.until(pilot, lambda: isinstance(app.screen, actions.ResultDialog),
                             "the panel")
            body = app.screen.body_text()
            self.assertIn("Harvested: 1 added, 2 existing", body, "summed over records")
            self.assertIn("Refreshed: 3 checked, 1 changed", body)
            self.assertIn("harvested: c90 task", body)
            self.assertIn("Recovery: 1 crashed, 0 orphans, 0 stale locks (1 new, 0 reopened)",
                          body)
            self.assertIn("recovery: t42 crashed (added)", body)
            self.assertIn("refreshed c1: task|open->done|applied|status: Done", body)
            header = str(app.screen_stack[0].query_one("#st-header").content)
            self.assertIn("refreshed", header)
            self.assertIn(" ok", header)
        # harvest -> crash detector -> refresh, each on the TUI's root
        self.assertEqual(runner.calls[0][1:], ["all", "--root", self.root])
        self.assertEqual(runner.calls[1][1:], ["crashed", "--root", self.root])
        self.assertEqual(runner.calls[2][1:], ["--root", self.root, "--budget", "60"])

    async def test_r_works_from_the_details_that_advertise_it(self):
        release = asyncio.Event()

        async def slow(_argv):
            await release.wait()
            return 0, _HARVEST_OK

        runner = Runner(self.root, {"aitask_sitrep_harvest.sh all": slow,
                                    "aitask_sitrep_harvest.sh crashed": (0, _CRASH_OK),
                                    "aitask_sitrep_refresh.sh": (0, _REFRESH_OK)})
        app = self.make_app(runner)
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            screen = await self.open_details(app, pilot, self.ids["trailwatch"])
            self.assertIn("Press  r  to harvest + refresh",
                          screen.body_text(model.resolve_now()), "the advertised key")
            self.assertTrue(self.shown(app, "harvest_refresh"))
            await pilot.press("r")
            try:
                await pilot.pause()
                self.assert_progress(screen, "1/3 Harvesting")
                closed_progress = weakref.ref(screen.query_one("#refresh-progress"))
                await pilot.press("escape")
                await self.until(pilot, lambda: app._is_main_screen(app.screen),
                                 "back to the list")
                screen = await self.open_details(app, pilot, self.ids["trailwatch"])
                self.assert_progress(screen, "1/3 Harvesting")
                gc.collect()
                self.assertIsNone(closed_progress(), "the closed detail widget was released")
            finally:
                release.set()
            await self.until(pilot, lambda: isinstance(app.screen, actions.ResultDialog),
                             "the panel over the details")
            await pilot.press("escape")
            await pilot.pause()
            self.assertIs(app.screen, screen, "back on the same details")
            self.assertFalse(screen.query_one("#refresh-progress").display)
        self.assertEqual(runner.names(), ["aitask_sitrep_harvest.sh",
                                          "aitask_sitrep_harvest.sh",
                                          "aitask_sitrep_refresh.sh"])

    async def test_failures_are_reported_never_as_ok(self):
        runner = Runner(self.root, {
            "aitask_sitrep_harvest.sh": (1, "HARVESTED:rec1|added=1|existing=0\n"
                                            "HARVEST_FAILED:rec2|lock_busy\n"),
            "aitask_sitrep_refresh.sh": (1, "ERROR:aitask_sitrep_refresh.sh timed out after 75s"),
        })
        app = self.make_app(runner)
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await pilot.press("r")
            await self.until(pilot, lambda: isinstance(app.screen, actions.ResultDialog),
                             "the panel")
            body = app.screen.body_text()
            self.assertIn("Harvest failed: 1 record(s) failed", body)
            self.assertIn("harvest failed: rec2|lock_busy", body)
            self.assertIn("Refresh failed: aitask_sitrep_refresh.sh timed out after 75s", body)
            self.assertTrue(app.screen.has_class("-failed"))
            error_color = Color.parse(app.get_css_variables()["error"])
            box = app.screen.query_one(".dlg-box")
            self.assertEqual(box.styles.border.top, ("thick", error_color))

    async def test_progress_and_duplicate_guard_last_through_store_reload(self):
        releases = [asyncio.Event() for _ in range(3)]
        reload_started = asyncio.Event()
        reload_release = asyncio.Event()

        def wait_for_release(release, output):
            async def run(_argv):
                await release.wait()
                return 0, output
            return run

        runner = Runner(self.root, {
            "aitask_sitrep_harvest.sh all": wait_for_release(releases[0], _HARVEST_OK),
            "aitask_sitrep_harvest.sh crashed": wait_for_release(releases[1], _CRASH_OK),
            "aitask_sitrep_refresh.sh": wait_for_release(releases[2], _REFRESH_OK),
        })
        app = self.make_app(runner)
        poll_store = app._poll_store

        async def slow_reload():
            reload_started.set()
            await reload_release.wait()
            await poll_store()

        app._poll_store = slow_reload
        async with app.run_test(size=(30, 16)) as pilot:
            await pilot.pause()
            screen = app.screen
            await pilot.press("r")
            try:
                labels = ("1/3 Harvesting", "2/3 Checking for crashes", "3/3 Refreshing items")
                for step, (release, label) in enumerate(zip(releases, labels), 1):
                    await self.until(pilot, lambda: len(runner.calls) == step, label)
                    await pilot.pause()
                    self.assert_progress(screen, label)
                    release.set()
                await self.until(pilot, reload_started.is_set, "store reload started")
                self.assert_progress(screen, "3/3 Refreshing items")
                self.assertIsNone(app.check_action("harvest_refresh", ()), "shown disabled")
                await pilot.press("r")
                app.action_harvest_refresh()
                await pilot.pause()
                self.assertTrue(self.toast_with("already running"))
                self.assertEqual(len(runner.calls), 3)
            finally:
                for release in releases:
                    release.set()
                reload_release.set()
            await self.until(pilot, lambda: isinstance(app.screen, actions.ResultDialog),
                             "the panel")
            self.assertFalse(screen.query_one("#refresh-progress").display)
        self.assertEqual([c[1] for c in runner.calls
                          if Path(c[0]).name == "aitask_sitrep_harvest.sh"],
                         ["all", "crashed"], "one harvest + one detector run")

    async def test_startup_runs_once_and_only_toasts(self):
        release = asyncio.Event()

        async def slow(_argv):
            await release.wait()
            return 0, ""

        runner = Runner(self.root, {"aitask_sitrep_harvest.sh all": slow,
                                    "aitask_sitrep_harvest.sh crashed":
                                        (0, "CRASH_NONE:nothing_inflight\n"),
                                    "aitask_sitrep_refresh.sh": (0, "REFRESH_NONE:no_targets\n")})
        app = self.make_app(runner, startup_harvest=True)
        async with app.run_test(size=SIZE) as pilot:
            screen = app.screen
            try:
                await self.until(pilot, lambda: runner.calls, "startup harvest started")
                await pilot.pause()
                self.assert_progress(screen, "1/3 Harvesting")
            finally:
                release.set()
            await self.until(pilot, lambda: self.toast_with("Nothing new to harvest"), "toast")
            self.assertFalse(screen.query_one("#refresh-progress").display)
            self.assertTrue(self.toast_with("Nothing to refresh (no_targets)"))
            self.assertTrue(self.toast_with("Recovery: nothing in flight"))
            self.assertTrue(app._is_main_screen(app.screen), "no panel at startup")
        self.assertEqual(runner.names(), ["aitask_sitrep_harvest.sh",
                                          "aitask_sitrep_harvest.sh",
                                          "aitask_sitrep_refresh.sh"])

    def test_refresh_parser(self):
        ok = model.parse_refresh_output(0, _REFRESH_OK)
        self.assertTrue(ok.ok)
        self.assertEqual(dict(ok.counts)["changed"], "1")
        self.assertEqual(ok.items, ("c1|task|open->done|applied|status: Done",))
        failed = model.parse_refresh_output(1, "REFRESH_FAILED:lock_busy\n")
        self.assertEqual((failed.ok, failed.reason), (False, "lock_busy"))
        missing = model.parse_refresh_output(0, "REFRESH_ITEM:c1|x\n")
        self.assertEqual((missing.ok, missing.final_kind, missing.reason),
                         (False, "missing", "no_result"))
        lying = model.parse_refresh_output(1, _REFRESH_OK)
        self.assertEqual((lying.ok, lying.reason), (False, "exit 1"),
                         "a REFRESHED line under a non-zero exit is not proof")
        last = model.parse_refresh_output(0, "REFRESH_FAILED:deadline\nREFRESHED:checked=1\n")
        self.assertTrue(last.ok, "only the last final line counts")

    def test_harvest_all_summary(self):
        self.assertEqual(actions.summarize_harvest_all(0, "")[:2],
                         (True, "Nothing new to harvest"))
        ok, verdict, _ = actions.summarize_harvest_all(1, "")
        self.assertEqual((ok, verdict), (False, "Harvest failed: exit 1"))
        ok, verdict, lines = actions.summarize_harvest_all(
            0, "HARVEST_REVIEW:rec|c7|added|case=ab|banner\nHARVESTED:rec|added=0|existing=0\n")
        self.assertTrue(ok)
        self.assertIn("kept for review: c7 (the full output is in the store)", lines)


class CrashDetectorStepTests(_Case):
    """t2299_3: `r` runs harvest all -> crashed -> refresh, and reports all three."""

    async def run_r(self, canned):
        runner = Runner(self.root, canned)
        app = self.make_app(runner)
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await pilot.press("r")
            await self.until(pilot, lambda: isinstance(app.screen, actions.ResultDialog),
                             "the panel")
            body = app.screen.body_text()
            failed = app.screen.has_class("-failed")
        return runner, body, failed

    async def test_refresh_runs_after_a_failed_detector_run(self):
        runner, body, failed = await self.run_r({
            "aitask_sitrep_harvest.sh all": (0, _HARVEST_OK),
            "aitask_sitrep_harvest.sh crashed": (1, "CRASH_FAILED:harvest_lock_busy\n"),
            "aitask_sitrep_refresh.sh": (0, _REFRESH_OK)})
        self.assertEqual([Path(c[0]).name for c in runner.calls],
                         ["aitask_sitrep_harvest.sh", "aitask_sitrep_harvest.sh",
                          "aitask_sitrep_refresh.sh"])
        self.assertIn("Recovery check failed: harvest_lock_busy", body)
        self.assertIn("Refreshed: 3 checked, 1 changed", body)
        self.assertTrue(failed)

    async def test_detector_and_refresh_run_after_a_failed_harvest(self):
        runner, body, failed = await self.run_r({
            "aitask_sitrep_harvest.sh all": (1, "HARVEST_FAILED:rec2|lock_busy\n"),
            "aitask_sitrep_harvest.sh crashed": (0, _CRASH_OK),
            "aitask_sitrep_refresh.sh": (0, _REFRESH_OK)})
        self.assertEqual([c[1] for c in runner.calls], ["all", "crashed", "--root"])
        for verdict in ("Harvest failed", "Recovery: 1 crashed", "Refreshed: 3 checked"):
            self.assertIn(verdict, body)
        self.assertTrue(failed)

    async def test_a_partial_refresh_toasts_as_a_warning(self):
        partial = ("REFRESH_WARN:unverified|1 not verified\n"
                   "REFRESH_ITEM:c7|recovery|open->open|unverified|check error: OSError\n"
                   "REFRESHED:checked=1|changed=0|stale=0|kept=0|unknown=0\n")
        runner = Runner(self.root, {"aitask_sitrep_harvest.sh all": (0, ""),
                                    "aitask_sitrep_harvest.sh crashed": (0, _CRASH_OK),
                                    "aitask_sitrep_refresh.sh": (0, partial)})
        app = self.make_app(runner, startup_harvest=True)
        severities = []
        real = app.notify

        def notify(message, *a, **k):
            severities.append((str(message), k.get("severity")))
            return real(message, *a, **k)

        app.notify = notify
        async with app.run_test(size=SIZE) as pilot:
            await self.until(pilot, lambda: any("not verified" in m for m, _ in severities),
                             "the toast")
        msg, severity = next((m, sv) for m, sv in severities if "not verified" in m)
        self.assertIn("Refreshed: 1 checked, 0 changed, 1 not verified", msg)
        self.assertEqual(severity, "warning")

    def test_partial_refresh_report(self):
        rep = model.parse_refresh_output(0, "REFRESH_WARN:unverified|2 not verified\n"
                                            "REFRESHED:checked=2|changed=0|stale=0|kept=0|"
                                            "unknown=0\n")
        self.assertTrue(rep.ok)
        self.assertTrue(rep.partial)
        self.assertEqual(rep.verdict(), "Refreshed: 2 checked, 0 changed, 2 not verified")
        rep = model.parse_refresh_output(0, "REFRESH_WARN:budget_exhausted|3 not reached\n"
                                            "REFRESHED:checked=1|changed=1|stale=0|kept=0|"
                                            "unknown=0\n")
        self.assertTrue(rep.partial)
        self.assertIn("3 not reached", rep.verdict())
        full = model.parse_refresh_output(0, _REFRESH_OK)
        self.assertFalse(full.partial)
        self.assertEqual(full.verdict(), "Refreshed: 3 checked, 1 changed")
        failed = model.parse_refresh_output(1, "REFRESH_WARN:unverified|1 not verified\n"
                                               "REFRESH_FAILED:lock_busy\n")
        self.assertFalse(failed.partial, "a failed run is a failure, not a partial one")

    def test_direction_lines_in_the_refresh_report(self):
        out = ("REFRESH_ITEM:c1|task|open->done|applied|status: Done\n"
               "REFRESH_UNASSIGNED:4\n"
               "REFRESH_DIRECTION:alpha|current->stale|applied|member_closed:1:c2\n"
               "REFRESH_DIRECTION:beta|current->current|unchanged|\n"
               "REFRESH_DIRECTIONS:checked=2|changed=1|unknown=0|refused=0\n"
               "REFRESHED:checked=3|changed=1|stale=0|kept=0|unknown=0\n")
        rep = model.parse_refresh_output(0, out)
        self.assertTrue(rep.ok)
        self.assertFalse(rep.partial, "a stale direction is a result, not a partial run")
        self.assertEqual(rep.directions, ("alpha|current->stale|applied|member_closed:1:c2",
                                          "beta|current->current|unchanged|"))
        self.assertEqual(rep.unassigned, 4)
        self.assertEqual(rep.verdict(),
                         "Refreshed: 3 checked, 1 changed; directions: 2 checked, 1 changed")
        self.assertEqual(actions.refresh_lines(rep)[-3:],
                         ["direction alpha: current->stale|applied|member_closed:1:c2",
                          "direction beta: current->current|unchanged|",
                          "items in no direction: 4"])
        # An output with no direction line reads exactly as before.
        plain = model.parse_refresh_output(0, _REFRESH_OK)
        self.assertEqual((plain.directions, plain.direction_counts, plain.unassigned),
                         ((), (), None))
        self.assertEqual(plain.verdict(), "Refreshed: 3 checked, 1 changed")
        self.assertEqual(actions.refresh_lines(plain), ["refreshed c1: task|open->done|applied|status: Done"])
        # Only the count line: a store with no direction.
        only_count = model.parse_refresh_output(
            0, "REFRESH_UNASSIGNED:2\nREFRESHED:checked=1|changed=0|stale=0|kept=0|unknown=0\n")
        self.assertEqual(only_count.verdict(), "Refreshed: 1 checked, 0 changed")
        self.assertFalse(only_count.partial)

    def test_an_unknown_or_unreached_direction_makes_the_refresh_partial(self):
        base = "REFRESHED:checked=1|changed=0|stale=0|kept=0|unknown=0\n"
        unknown = model.parse_refresh_output(
            0, "REFRESH_WARN:direction_unknown|1 unknown\n"
               "REFRESH_DIRECTION:alpha|current->unknown|applied|trail_unreadable:1:art:trail-x\n"
               "REFRESH_DIRECTIONS:checked=1|changed=1|unknown=1|refused=0\n" + base)
        self.assertTrue(unknown.partial)
        self.assertEqual(unknown.verdict(), "Refreshed: 1 checked, 0 changed; "
                                            "directions: 1 checked, 1 changed, 1 unknown")
        missed = model.parse_refresh_output(
            0, "REFRESH_WARN:directions_not_reached|2 not reached\n" + base)
        self.assertTrue(missed.partial)
        self.assertEqual(missed.verdict(), "Refreshed: 1 checked, 0 changed; "
                                           "directions: 0 checked, 0 changed, 2 not reached")
        failed = model.parse_refresh_output(
            0, "REFRESH_WARN:directions_failed|lock_busy\n" + base)
        self.assertTrue(failed.partial)
        self.assertEqual(failed.verdict(),
                         "Refreshed: 1 checked, 0 changed; directions: not checked")
        run_failed = model.parse_refresh_output(
            1, "REFRESH_WARN:direction_unknown|1 unknown\nREFRESH_FAILED:lock_busy\n")
        self.assertFalse(run_failed.partial)

    def test_no_item_target_still_shows_what_happened_to_the_directions(self):
        """With no item target the final line is REFRESH_NONE:no_targets. A
        direction pass that failed or ran out of time must still be in the
        verdict: startup shows the verdict only, without the detail lines."""
        none = "REFRESH_UNASSIGNED:0\nREFRESH_NONE:no_targets\n"
        plain = model.parse_refresh_output(0, none)
        self.assertEqual((plain.verdict(), plain.partial),
                         ("Nothing to refresh (no_targets)", False))
        failed = model.parse_refresh_output(
            0, "REFRESH_WARN:directions_failed|lock_busy\nREFRESH_NONE:no_targets\n")
        self.assertTrue(failed.partial)
        self.assertEqual(failed.verdict(),
                         "Nothing to refresh (no_targets); directions: not checked")
        missed = model.parse_refresh_output(
            0, "REFRESH_WARN:directions_not_reached|3 not reached\nREFRESH_NONE:no_targets\n")
        self.assertTrue(missed.partial)
        self.assertEqual(missed.verdict(), "Nothing to refresh (no_targets); "
                                           "directions: 0 checked, 0 changed, 3 not reached")
        # Every partial report says why in its verdict.
        for rep in (failed, missed):
            self.assertIn("directions", rep.verdict())

    def test_crashed_summary(self):
        ok, verdict, lines = actions.summarize_crashed(0, _CRASH_OK)
        self.assertEqual((ok, verdict),
                         (True, "Recovery: 1 crashed, 0 orphans, 0 stale locks (1 new, 0 reopened)"))
        self.assertEqual(lines, ["recovery: t42 crashed (added)"])
        ok, verdict, lines = actions.summarize_crashed(0, (
            "CRASH_WARN:t9|unreadable: lock t9_lock.yaml: no task_id\n"
            "CRASH_ITEM:t3|c4|unchanged|orphan\n"
            "CRASH_ITEM:t5|c6|reopened|stale_lock\n"
            "CRASHED:crashed=0|orphans=1|stale_locks=1|skipped=0|added=0|reopened=1|warned=1\n"))
        self.assertTrue(ok)
        self.assertEqual(verdict, "Recovery: 0 crashed, 1 orphans, 1 stale locks "
                                  "(0 new, 1 reopened), 1 warned")
        self.assertEqual(lines, ["recovery warning: t9 unreadable: lock t9_lock.yaml: no task_id",
                                 "recovery: t5 stale_lock (reopened)"])
        self.assertEqual(actions.summarize_crashed(
            0, "CRASHED:crashed=0|orphans=0|stale_locks=0|skipped=2|added=0|reopened=0|"
               "warned=0\n")[:2], (True, "Recovery: nothing crashed"))
        self.assertEqual(actions.summarize_crashed(0, "CRASH_NONE:nothing_inflight\n")[:2],
                         (True, "Recovery: nothing in flight"))
        for rc, out, why in ((1, "CRASH_FAILED:no_lock_ref\n", "no_lock_ref"),
                             (1, "ERROR:aitask_sitrep_harvest.sh timed out after 120s",
                              "aitask_sitrep_harvest.sh timed out after 120s"),
                             (0, "", "no result"),
                             (2, "CRASHED:crashed=0\n", "exit 2")):
            ok, verdict, _ = actions.summarize_crashed(rc, out)
            self.assertEqual((ok, verdict), (False, f"Recovery check failed: {why}"), out)


class RecoverPickTests(_Case):
    """t2299_3: `p` on a crashed / orphan recovery item opens /aitask-pick <N>;
    a stale lock shows its unlock command and nothing runs it."""

    def recover_item(self, tid: str, category: str, inc: str) -> int:
        ctx = (f"- background: recovery fixture\n"
               f"- origin: task=t{tid} incarnation={inc}\n")
        out = self.writer("recovery-apply", "--ref", f"recover:t{tid}", "--expect-rev", "absent",
                          "--incarnation", inc, "--state", "open",
                          "--outcome", f"{category} · fixture evidence",
                          "--title", f"Recover t{tid} ({category})", "--group", "now",
                          "--checked-at", "now", "--context-file", "-", stdin=ctx)
        self.assertTrue(out.startswith("ADDED:c"), out)
        return int(out.split(":")[1].split("|")[0][1:])

    async def test_p_on_crashed_and_orphan_opens_the_pick_dialog(self):
        crashed = self.recover_item("42", "crashed", "0123456789ab")
        orphan = self.recover_item("43_2", "orphan", "89abcdef0123")
        fake = types.SimpleNamespace(full_command="agent-cmd")
        cfg = alu.TmuxLaunchConfig(session="s", window="w", new_session=False,
                                   new_window=True)
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            for num, tid in ((crashed, "42"), (orphan, "43_2")):
                self.select(app, num)
                with mock.patch.object(actions.alu, "focus_existing_agent_window",
                                       return_value=False) as focus, \
                        mock.patch.object(actions, "build_pick_screen",
                                          return_value=fake) as build, \
                        mock.patch.object(actions.alu, "launch_in_tmux",
                                          return_value=(1, None)) as launch, \
                        mock.patch.object(actions.alu, "maybe_spawn_minimonitor"):
                    self.assertTrue(self.shown(app, "pick_task"), tid)
                    with mock.patch.object(app, "push_screen") as push:
                        app.action_pick_task()
                    focus.assert_called_once_with(tid, Path(self.root))
                    build.assert_called_once_with(Path(self.root), tid, narrow=True)
                    push.call_args[0][1](cfg)       # control: unchanged -> launched
                    launch.assert_called_once_with("agent-cmd", cfg)
                self.assertTrue(self.toast_with(f"Launched /aitask-pick {tid}"))

    async def test_the_pick_callback_rechecks_the_recovery_category(self):
        num = self.recover_item("42", "crashed", "0123456789ab")
        fake = types.SimpleNamespace(full_command="agent-cmd")
        cfg = alu.TmuxLaunchConfig(session="s", window="w", new_session=False,
                                   new_window=True)
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.select(app, num)
            with mock.patch.object(actions.alu, "focus_existing_agent_window",
                                   return_value=False), \
                    mock.patch.object(actions, "build_pick_screen", return_value=fake), \
                    mock.patch.object(actions.alu, "launch_in_tmux",
                                      return_value=(1, None)) as launch:
                with mock.patch.object(app, "push_screen") as push:
                    app.action_pick_task()
                callback = push.call_args[0][1]
                # while the dialog is open the item becomes a stale lock
                self.writer("set-state", f"c{num}", "open", "--checked-at", "now",
                            "--outcome", "stale_lock · holder gone; task archived Done")
                await app._poll_store()
                callback(cfg)
                launch.assert_not_called()
            self.assertTrue(self.toast_with("changed while the dialog was open"))

    async def test_p_is_refused_on_a_stale_lock_and_how_shows_the_unlock(self):
        num = self.recover_item("44", "stale_lock", "0123456789ab")
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.select(app, num)
            self.assertFalse(self.shown(app, "pick_task"))
            with mock.patch.object(actions, "build_pick_screen") as build:
                app.action_pick_task()
                build.assert_not_called()
            self.assertTrue(self.toast_with(f"Pick does not apply to c{num}"))
            screen = await self.open_details(app, pilot, num)
            how = screen.body_text(model.resolve_now())
            self.assertIn("ait lock --unlock 44 ", how)
            self.assertIn("shown, never run", how)
        self.assertFalse(any("lock" in Path(c[0]).name for c in self.runner.calls),
                         "nothing runs the unlock")
        self.assertFalse(any("--unlock" in c for c in self.runner.calls))


# -- bindings --------------------------------------------------------------------

class BindingsTests(_Case):
    def add_triage_with_task_ref(self) -> int:
        out = self.writer("add", "--kind", "question", "--title",
                          "Triage wrap-up of t12 thing: turn its closing notes into "
                          "action/watch items", "--ref", "t12", "--group", "now")
        return int(out.split(":c")[1])

    EXPECT = {
        # name: (pick, board, push, dismiss)
        "task": (True, True, False, True),
        "triage": (False, False, False, True),
        "pushref": (False, False, True, True),
        "push": (False, False, False, True),
        "xref": (False, False, False, True),
        "unknowntask": (False, True, False, True),
        "done": (False, False, False, False),
        "dismissed": (False, False, False, False),
        "status_ready": (True, True, False, True),
    }
    ACTIONS = ("pick_task", "open_in_board", "show_push", "dismiss_item")

    async def test_the_matrix_on_the_main_list_and_on_details(self):
        triage_ref = self.add_triage_with_task_ref()
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await pilot.press("d")                    # show done / dismissed rows
            await pilot.pause()
            cases = dict(self.EXPECT)
            for name, want in cases.items():
                num = self.ids[name]
                with self.subTest(item=name, where="main"):
                    self.select(app, num)
                    self.assertEqual(tuple(self.shown(app, a) for a in self.ACTIONS), want)
                with self.subTest(item=name, where="details"):
                    await self.open_details(app, pilot, num)
                    self.assertEqual(tuple(self.shown(app, a) for a in self.ACTIONS), want)
                    await pilot.press("escape")
                    await pilot.pause()
            with self.subTest(item="triage naming a task in its ref"):
                self.select(app, triage_ref)
                self.assertEqual(app.store.items[triage_ref].ref, "t12")
                self.assertFalse(self.shown(app, "pick_task"), "p never applies to triage")
                self.assertFalse(self.shown(app, "open_in_board"))
            with self.subTest(where="viewer screens"):
                self.select(app, self.ids["task"])
                await pilot.press("l")
                await pilot.pause()
                self.assertIsInstance(app.screen, appmod.QaLogScreen)
                for a in (*self.ACTIONS, "harvest_refresh", "respawn_agent", "restore_store"):
                    self.assertFalse(self.shown(app, a), a)

    async def test_the_footer_carries_the_keys_that_apply(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.select(app, self.ids["task"])
            app.refresh_bindings()
            await pilot.pause()
            active = app.screen.active_bindings
            for key in ("p", "b", "x", "r"):
                self.assertIn(key, active)
            self.select(app, self.ids["triage"])
            app.refresh_bindings()
            await pilot.pause()
            self.assertFalse(self.shown(app, "pick_task"))

    async def test_how_texts_name_a_remapped_key(self):
        import keybinding_registry

        real = keybinding_registry.resolve_key

        def remap(scope, action, default=None):
            return "z" if action == "pick_task" else real(scope, action, default)

        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            with mock.patch.object(keybinding_registry, "resolve_key", side_effect=remap):
                screen = await self.open_details(app, pilot, self.ids["task"])
            self.assertIn("Press  z  to launch  /aitask-pick 10", screen.body_text(
                model.resolve_now()))


# -- agent status + respawn -------------------------------------------------------

class AgentTests(_Case):
    async def test_states_drive_the_header_and_the_respawn_key(self):
        state = {"v": (True, "%1", "%2")}
        app = self.make_app(roles_probe=lambda: state["v"], own_session=lambda: "s1")
        async with app.run_test(size=SIZE) as pilot:
            await self.until(pilot, lambda: app.agent_state == "running", "running")
            header = lambda: str(app.screen_stack[0].query_one("#st-header").content)  # noqa: E731
            self.assertIn("agent: running", header())
            self.assertFalse(self.shown(app, "respawn_agent"))
            state["v"] = (True, None, "%2")
            app._kick_agent_poll()
            await self.until(pilot, lambda: app.agent_state == "absent", "absent")
            self.assertIn("agent: not running — press A", header())
            self.assertTrue(self.shown(app, "respawn_agent"))
            state["v"] = (False, None, None)
            app._kick_agent_poll()
            await self.until(pilot, lambda: app.agent_state == "unknown", "unknown")
            self.assertFalse(self.shown(app, "respawn_agent"),
                             "a failed query is never read as 'no agent'")

    async def test_respawn_runs_open_and_decodes_its_line(self):
        runner = Runner(self.root, {"aitask_sitrep.sh":
                                    (0, "SITREP_RESPAWNED_AGENT:%5|s1:agent-sitrep\n")})
        app = self.make_app(runner, roles_probe=lambda: (True, None, "%2"),
                            own_session=lambda: "s1")
        async with app.run_test(size=SIZE) as pilot:
            await self.until(pilot, lambda: app.agent_state == "absent", "absent")
            await pilot.press("A")
            await self.until(pilot, lambda: isinstance(app.screen, actions.ConfirmDialog),
                             "confirm")
            app.screen.query_one("#cd-confirm").press()
            await self.until(pilot, lambda: self.toast_with("Sitrep agent restarted beside "
                                                             "its TUI"), "toast")
        self.assertEqual(runner.calls[-1][1:], ["open", "--root", self.root, "--session", "s1"])

    async def test_each_open_line_is_decoded(self):
        for line, want in (("SITREP_FOCUSED:%5", "Switched to the sitrep window"),
                           ("SITREP_ADDED_TUI:%5|s1:w", "Sitrep TUI added"),
                           ("SITREP_REFUSED:lock_busy", "Sitrep not opened: lock_busy")):
            with self.subTest(line=line):
                self.toasts.clear()
                runner = Runner(self.root, {"aitask_sitrep.sh": (0 if "REFUSED" not in line
                                                                 else 1, line)})
                app = self.make_app(runner, roles_probe=lambda: (True, None, "%2"),
                                    own_session=lambda: "s1")
                async with app.run_test(size=SIZE) as pilot:
                    await self.until(pilot, lambda: app.agent_state == "absent", "absent")
                    app.action_respawn_agent()
                    await self.until(pilot, lambda: isinstance(app.screen,
                                                               actions.ConfirmDialog), "confirm")
                    app.screen.query_one("#cd-confirm").press()
                    await self.until(pilot, lambda: self.toast_with(want), want)

    async def test_an_agent_that_came_back_is_not_respawned(self):
        probes = iter([(True, None, "%2"), (True, "%9", "%2")])
        runner = Runner(self.root)
        app = self.make_app(runner, roles_probe=lambda: next(probes, (True, "%9", "%2")),
                            own_session=lambda: "s1")
        async with app.run_test(size=SIZE) as pilot:
            await self.until(pilot, lambda: app.agent_state == "absent", "absent")
            await pilot.press("A")
            await self.until(pilot, lambda: self.toast_with("The sitrep agent is running"),
                             "re-check")
        self.assertEqual(runner.calls, [])


# -- launches and freshness ------------------------------------------------------

class DetailFreshnessTests(_Case):
    def patch_launchers(self):
        focus = mock.patch.object(actions.alu, "focus_existing_agent_window",
                                  return_value=False)
        build = mock.patch.object(actions, "build_pick_screen", return_value=None)
        self.focus_mock = focus.start()
        self.build_mock = build.start()
        self.addCleanup(focus.stop)
        self.addCleanup(build.stop)

    async def test_a_changed_ref_refreshes_the_details_and_launches_nothing(self):
        self.patch_launchers()
        num = self.ids["task"]
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            old = await self.open_details(app, pilot, num)
            self.writer("update", f"c{num}", "--ref", "t12")
            await app._poll_store()
            await pilot.press("p")
            await self.until(pilot, lambda: (isinstance(app.screen, appmod.ItemDetailScreen)
                                             and app.screen is not old), "fresh details")
            self.build_mock.assert_not_called()
            self.focus_mock.assert_not_called()
            self.assertTrue(self.toast_with("changed since these details were opened"))
            self.assertEqual(app.screen.item_rev, self.item("task").rev)
            await pilot.press("p")
            await pilot.pause()
            self.build_mock.assert_called_once_with(Path(self.root), "12", narrow=True)

    async def test_a_dismissed_item_closes_its_details_and_launches_nothing(self):
        self.patch_launchers()
        num = self.ids["task"]
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await self.open_details(app, pilot, num)
            self.writer("dismiss", f"c{num}", "--outcome", "gone")
            await app._poll_store()
            for key in ("p", "b"):
                await pilot.press(key)
                await pilot.pause()
            await self.until(pilot, lambda: app._is_main_screen(app.screen) or
                             isinstance(app.screen, appmod.ItemDetailScreen), "settled")
        self.build_mock.assert_not_called()
        self.focus_mock.assert_not_called()

    async def test_the_pick_dialog_callback_rechecks_the_item(self):
        num = self.ids["task"]
        fake = types.SimpleNamespace(full_command="agent-cmd")
        cfg = alu.TmuxLaunchConfig(session="s", window="w", new_session=False,
                                   new_window=True)
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.select(app, num)
            with mock.patch.object(actions.alu, "focus_existing_agent_window",
                                   return_value=False), \
                    mock.patch.object(actions, "build_pick_screen", return_value=fake), \
                    mock.patch.object(actions.alu, "launch_in_tmux",
                                      return_value=(1, None)) as launch, \
                    mock.patch.object(actions.alu, "maybe_spawn_minimonitor") as mm:
                with mock.patch.object(app, "push_screen") as push:
                    app.action_pick_task()
                callback = push.call_args[0][1]
                # Control: unchanged item -> the launch happens.
                callback(cfg)
                launch.assert_called_once_with("agent-cmd", cfg)
                mm.assert_called_once_with("s", "w")
                launch.reset_mock()
                with mock.patch.object(app, "push_screen") as push:
                    app.action_pick_task()
                callback = push.call_args[0][1]
                self.writer("update", f"c{num}", "--ref", "t12")
                await app._poll_store()
                callback(cfg)
                launch.assert_not_called()
                self.assertTrue(self.toast_with("changed while the dialog was open"))
                callback("run")
                launch.assert_not_called()

    async def test_run_in_this_pane_is_refused(self):
        num = self.ids["task"]
        fake = types.SimpleNamespace(full_command="agent-cmd")
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.select(app, num)
            with mock.patch.object(actions.alu, "focus_existing_agent_window",
                                   return_value=False), \
                    mock.patch.object(actions, "build_pick_screen", return_value=fake), \
                    mock.patch.object(actions.alu, "launch_in_tmux") as launch:
                with mock.patch.object(app, "push_screen") as push:
                    app.action_pick_task()
                push.call_args[0][1]("run")
                launch.assert_not_called()
            self.assertTrue(self.toast_with("cannot run the agent"))

    async def test_an_existing_agent_window_is_focused_instead(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.select(app, self.ids["task"])
            with mock.patch.object(actions.alu, "focus_existing_agent_window",
                                   return_value=True) as focus, \
                    mock.patch.object(actions, "build_pick_screen") as build:
                await pilot.press("p")
                await pilot.pause()
            focus.assert_called_once_with("10", Path(self.root))
            build.assert_not_called()


class PushTests(_Case):
    async def test_the_command_is_shown_and_never_run(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.select(app, self.ids["pushref"])
            await pilot.press("P")
            await self.until(pilot, lambda: isinstance(app.screen, actions.PushCommandDialog),
                             "the push dialog")
            dlg = app.screen
            self.assertEqual(dlg.command, "git push origin main")
            self.assertIn("no push remote is configured", dlg.note)
            buttons = sorted(b.id for b in dlg.query("Button"))
            self.assertEqual(buttons, ["pc-close", "pc-copy"], "no run path")
            await pilot.press("escape")
        self.assertEqual(self.runner.calls, [], "nothing was executed")

    def test_push_command_follows_the_push_remote_and_the_data_branch(self):
        root = self.root
        subprocess.run(["git", "-C", root, "config", "branch.main.pushRemote", "up"],
                       check=True)
        self.assertEqual(model.push_command(root, "main"), ("git push up main", ""))
        subprocess.run(["git", "-C", root, "config", "--unset", "branch.main.pushRemote"],
                       check=True)
        subprocess.run(["git", "-C", root, "config", "remote.pushDefault", "fork"],
                       check=True)
        self.assertEqual(model.push_command(root, "main")[0], "git push fork main")
        # A valid remote name with shell punctuation stays ONE argument.
        subprocess.run(["git", "-C", root, "config", "remote.pushDefault", "origin;printf"],
                       check=True)
        cmd = model.push_command(root, "main")[0]
        self.assertEqual(cmd, "git push 'origin;printf' main")
        import shlex
        self.assertEqual(shlex.split(cmd), ["git", "push", "origin;printf", "main"])
        subprocess.run(["git", "-C", root, "config", "remote.pushDefault", "fork"],
                       check=True)
        data = os.path.join(root, ".aitask-data")
        subprocess.run(["git", "init", "-q", "-b", "aitask-data", data], check=True)
        self.assertEqual(model.push_command(root, "aitask-data")[0], "./ait git push")
        self.assertEqual(model.push_command(root, "main")[0], "git push fork main",
                         "only the branch the data worktree has out is task data")


class TaskMetaTests(_Case):
    """A task item shows its task's priority / effort (short in the list, in
    full in the details, read from the task FILE) and links to the task's
    description."""

    def setUp(self):
        super().setUp()
        aitasks = Path(self.root) / "aitasks"
        (aitasks / "t10_demo.md").write_text(
            "---\npriority: high\neffort: low\nstatus: Ready\n---\n# t10 demo task\n"
            "The full description.\n")
        (aitasks / "archived").mkdir(exist_ok=True)
        (aitasks / "archived" / "t20_recheck.md").write_text(
            "---\npriority: low\neffort: medium\nstatus: Done\n---\n# t20\n")

    def cell(self, row: str, header: str) -> str:
        at = header.index("Pri/Eff")
        return row[at:at + model.PRI_EFF_W].strip()

    def test_the_short_cell(self):
        meta = model.TaskMeta("1", "aitasks/t1_x.md", "medium", "high")
        self.assertEqual(model.pri_eff_cell(meta), "med/hi")
        self.assertEqual(model.pri_eff_cell(model.TaskMeta("1", "p")), "?/?")
        self.assertEqual(model.pri_eff_cell(False), "—")
        self.assertEqual(model.pri_eff_cell(None), "")
        weird = model.TaskMeta("1", "p", "[bold]urgent[/]", "x" * 30)
        self.assertLessEqual(len(model.pri_eff_cell(weird)), model.PRI_EFF_W)

    def test_five_priority_levels_get_distinct_short_forms(self):
        """t2523: medium-high / medium-low must not collapse to `med` (the
        3-char fallback), and the widest pair still fits the column."""
        shorts = {}
        for prio in ("high", "medium-high", "medium", "medium-low", "low"):
            for eff in ("high", "medium", "low"):
                cell = model.pri_eff_cell(model.TaskMeta("1", "p", prio, eff))
                self.assertLessEqual(len(cell), model.PRI_EFF_W, cell)
                self.assertEqual(cell.count("/"), 1, cell)
                shorts.setdefault(prio, cell.split("/")[0])
        self.assertEqual(shorts, {"high": "hi", "medium-high": "mhi",
                                  "medium": "med", "medium-low": "mlo",
                                  "low": "lo"})

    def test_effort_keeps_the_three_level_short_forms(self):
        """t2523: `mhi` / `mlo` are priority-only. Effort has three levels, so
        a hand-typed five-level value there keeps the old 3-letter fallback."""
        cell = lambda p, e: model.pri_eff_cell(model.TaskMeta("1", "p", p, e))
        self.assertEqual(cell("medium", "medium-high"), "med/med")
        self.assertEqual(cell("medium", "medium-low"), "med/med")
        self.assertEqual(cell("medium-high", "low"), "mhi/lo")
        self.assertEqual(cell("medium-low", "high"), "mlo/hi")

    def test_lookup_active_archived_child_missing(self):
        self.assertEqual(model.task_meta(self.root, "10"),
                         model.TaskMeta("10", "aitasks/t10_demo.md", "high", "low", "Ready"))
        archived = model.task_meta(self.root, "20")
        self.assertEqual((archived.status, archived.archived), ("Done", True))
        child = Path(self.root) / "aitasks" / "t10"
        child.mkdir()
        (child / "t10_2_part.md").write_text("---\npriority: medium\neffort: high\n---\n")
        self.assertEqual(model.task_meta(self.root, "10_2").path, "aitasks/t10/t10_2_part.md")
        self.assertEqual(model.task_meta(self.root, "10").path, "aitasks/t10_demo.md",
                         "a parent id never matches its child's file")
        self.assertIs(model.task_meta(self.root, "15"), False)
        self.assertIsNone(model.task_meta(self.root, None))
        (Path(self.root) / "aitasks" / "t16_broken.md").write_text("---\n: [unclosed\n---\n")
        self.assertEqual(model.task_meta(self.root, "16").priority, "", "never raises")

    async def test_rows_carry_the_short_cell(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            ol = app.screen_stack[0].query_one("#st-list")
            header = model.header_text(model.cid_width(app.store))
            self.assertIn("Pri/Eff", str(app.screen_stack[0].query_one("#st-columns").content))
            row = lambda name: str(ol.get_option(f"c{self.ids[name]}").prompt)  # noqa: E731
            self.assertEqual(self.cell(row("task"), header), "hi/lo")
            self.assertEqual(self.cell(row("unknowntask"), header), "lo/med", "archived file")
            self.assertEqual(self.cell(row("status_ready"), header), "—", "no task file")
            for name in ("triage", "watch", "pushref", "xref"):
                self.assertEqual(self.cell(row(name), header), "", name)
            self.assertEqual(row("task").index("Pick t10"), header.index("What to do"))

    async def test_details_show_the_metadata_and_open_the_description(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            # The details read the file fresh, not the list's cached copy.
            with open(os.path.join(self.root, "aitasks", "t10_demo.md"), "w") as fh:
                fh.write("---\npriority: medium\neffort: low\nstatus: Implementing\n"
                         "created_at: 2026-11-04 09:30\n---\n"
                         "# t10 demo task\nThe full description.\n")
            screen = await self.open_details(app, pilot, self.ids["task"])
            body = screen.body_text(model.resolve_now())
            # t2211_9: priority and effort share one line; the creation time
            # is shown in full.
            for want in ("Priority    medium · effort low\n",
                         "Task status Implementing\n", "Created     2026-11-04 09:30\n"):
                self.assertIn(want, body)
            links = screen.query_one("#sd-links")
            first = links.get_option_at_index(0)
            self.assertEqual(first.id, "taskdesc")
            self.assertIn("Task description: t10 (aitasks/t10_demo.md)", str(first.prompt))
            links.highlighted = 0
            await pilot.press("enter")
            await self.until(pilot, lambda: isinstance(app.screen, appmod.PointerViewerScreen),
                             "the task viewer")
            self.assertIn("The full description.", app.screen.view.text)
            await pilot.press("escape")
            await pilot.pause()
            await pilot.press("escape")
            await pilot.pause()
            screen = await self.open_details(app, pilot, self.ids["unknowntask"])
            self.assertIn("Task status Done (archived)", screen.body_text(model.resolve_now()))
            await pilot.press("escape")
            await pilot.pause()
            screen = await self.open_details(app, pilot, self.ids["status_ready"])
            self.assertIn("Task        task file not found",
                          screen.body_text(model.resolve_now()))
            self.assertNotEqual(screen.query_one("#sd-links").get_option_at_index(0).id,
                                "taskdesc")
            await pilot.press("escape")
            await pilot.pause()
            screen = await self.open_details(app, pilot, self.ids["triage"])
            body = screen.body_text(model.resolve_now())
            self.assertNotIn("Priority", body, "a triage item names no task of its own")
            await app.workers.wait_for_complete()


# -- t2211_9: created time, labels, the visible `d` toggle, the label filter -------

_UTC = __import__("datetime").timezone.utc
_DT = __import__("datetime")


class CreatedCellTests(unittest.TestCase):
    """The "Created" cell: HH:MM today, MM-DD this year, YYYY-MM-DD otherwise
    (day precision kept), against `now` converted to the given zone."""

    NOW = _DT.datetime(2026, 11, 9, 12, 0, tzinfo=_UTC)

    def cell(self, created: str, now=None, tz=_UTC) -> str:
        meta = model.TaskMeta("1", "p", created_at=created)
        return model.created_cell(meta, now or self.NOW, tz)

    def test_the_table(self):
        cases = {
            "2026-11-09 10:04": "10:04",
            "2026-11-09 10:04:59": "10:04",
            "2026-11-09": "today",
            "2026-11-08 23:59": "11-08",
            "2026-01-01 00:00": "01-01",
            "2025-12-03 08:00": "2025-12-03",
            "2025-12-04 08:00": "2025-12-04",
            "2027-01-02 08:00": "2027-01-02",       # clock skew: still the day
            "": "—",
            "yesterday": "?",
            "2026-02-31 10:00": "?",
            "[bold]x[/]": "?",
        }
        for created, want in cases.items():
            got = self.cell(created)
            self.assertEqual(got, want, created)
            self.assertLessEqual(len(got), model.CREATED_W, created)
        self.assertEqual(model.created_cell(None, self.NOW), "")
        self.assertEqual(model.created_cell(False, self.NOW), "—")
        self.assertNotEqual(self.cell("2025-12-03 08:00"), self.cell("2025-12-04 08:00"),
                            "two days of one old month stay distinguishable")

    def test_midnight_moves_the_cell(self):
        created = "2026-11-09 23:30"
        before = _DT.datetime(2026, 11, 9, 23, 59, tzinfo=_UTC)
        after = _DT.datetime(2026, 11, 10, 0, 1, tzinfo=_UTC)
        self.assertEqual(self.cell(created, before), "23:30")
        self.assertEqual(self.cell(created, after), "11-09")

    def test_now_is_converted_to_the_local_zone(self):
        # 21:00Z is already the next day at +05:00: the file's local value
        # from that next day is "today" there, not in UTC.
        now = _DT.datetime(2026, 11, 9, 21, 0, tzinfo=_UTC)
        plus5 = _DT.timezone(_DT.timedelta(hours=5))
        self.assertEqual(self.cell("2026-11-10 01:30", now, plus5), "01:30")
        self.assertEqual(self.cell("2026-11-10 01:30", now, _UTC), "11-10")

    def test_created_text(self):
        self.assertEqual(model.created_text(model.TaskMeta("1", "p", created_at="x y")), "x y")
        self.assertEqual(model.created_text(model.TaskMeta("1", "p")), "unknown")
        self.assertEqual(model.created_text(False), "unknown")
        self.assertEqual(model.created_text(None), "unknown")


class LabelModelTests(unittest.TestCase):
    def test_label_shapes(self):
        self.assertEqual(model._labels(["a", "b", "a", "", "  ", "c d"]), ("a", "b", "c d"))
        self.assertEqual(model._labels("solo"), ("solo",))
        self.assertEqual(model._labels(""), ())
        self.assertEqual(model._labels(7), ())
        self.assertEqual(model._labels(None), ())
        self.assertEqual(model._labels(["x", 3, ["nested"], {"k": 1}]), ("x",))
        self.assertEqual(model._labels(["[b]x[/b]"]), ("[b]x[/b]",), "kept literal")

    def test_a_label_is_its_exact_value(self):
        # Review finding: clipping at 40 merged two labels sharing a prefix.
        one, two = "a" * 40 + "one", "a" * 40 + "two"
        self.assertEqual(model._labels([one, two]), (one, two), "never clipped or merged")
        self.assertEqual(model._labels(["y" * 99])[0], "y" * 99)
        first = model.TaskMeta("1", "p", labels=(one,))
        second = model.TaskMeta("2", "p", labels=(two,))
        self.assertTrue(model.filter_match(first, frozenset({one})))
        self.assertFalse(model.filter_match(second, frozenset({one})))

    def test_label_display_is_presentation_only(self):
        self.assertEqual(model.label_display("a\nb  c"), "a b c")
        long = "z" * 60
        self.assertEqual(model.label_display(long), long, "no limit: full value")
        clipped = model.label_display(long, model.LABEL_DISPLAY_MAX)
        self.assertEqual(len(clipped), model.LABEL_DISPLAY_MAX)
        self.assertTrue(clipped.endswith("…"))

    def test_filter_match(self):
        meta = model.TaskMeta("1", "p", labels=("sitrep", "tui"))
        self.assertTrue(model.filter_match(meta, frozenset()))
        self.assertTrue(model.filter_match(None, frozenset()), "no filter shows all")
        self.assertTrue(model.filter_match(meta, frozenset({"tui"})))
        self.assertTrue(model.filter_match(meta, frozenset({"ui", "sitrep"})), "any (OR)")
        self.assertFalse(model.filter_match(meta, frozenset({"ui"})))
        self.assertFalse(model.filter_match(None, frozenset({"tui"})), "non-task item")
        self.assertFalse(model.filter_match(False, frozenset({"tui"})), "file not found")
        self.assertFalse(model.filter_match(model.TaskMeta("1", "p"), frozenset({"tui"})))

    def test_label_counts(self):
        store = types.SimpleNamespace(items={1: None, 2: None, 3: None, 4: None})
        metas = {1: model.TaskMeta("1", "p", labels=("b", "a")),
                 2: model.TaskMeta("2", "p", labels=("a",)), 3: False}
        self.assertEqual(model.label_counts(store, metas), [("a", 2), ("b", 1)])
        self.assertEqual(model.label_counts(None, metas), [])


class _RefinedCase(_Case):
    """The fixture's task files with created_at + labels, in a pinned zone."""

    def setUp(self):
        super().setUp()
        import time
        tz = mock.patch.dict(os.environ, {"TZ": "UTC"})
        tz.start()
        time.tzset()
        self.addCleanup(time.tzset)
        self.addCleanup(tz.stop)
        aitasks = Path(self.root) / "aitasks"
        (aitasks / "t10_demo.md").write_text(
            "---\npriority: high\neffort: low\nstatus: Ready\nlabels: [sitrep, tui]\n"
            "created_at: 2026-11-05 09:30\n---\n# t10 demo task\n")
        (aitasks / "archived").mkdir(exist_ok=True)
        (aitasks / "archived" / "t20_recheck.md").write_text(
            "---\npriority: low\neffort: medium\nstatus: Done\nlabels: ['ui', '[b]x[/b]']\n"
            "created_at: 2025-12-03 08:00\n---\n# t20\n")

    def ol(self, app):
        return app.screen_stack[0].query_one("#st-list")

    def ids_in_list(self, app) -> list:
        ol = self.ol(app)
        return [ol.get_option_at_index(i).id for i in range(ol.option_count)]

    def header(self, app) -> str:
        return str(app.screen_stack[0].query_one("#st-header").content)

    def label_of(self, app, action: str) -> "str | None":
        for _key, active in app.screen.active_bindings.items():
            if active.binding.action == action:
                return active.binding.description
        return None


class CreatedColumnTests(_RefinedCase):
    async def test_rows_carry_the_created_cell_aligned(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            header = model.header_text(model.cid_width(app.store))
            at = header.index("Created")
            row = lambda name: str(self.ol(app).get_option(f"c{self.ids[name]}").prompt)  # noqa: E731
            cell = lambda name: row(name)[at:at + model.CREATED_W].strip()  # noqa: E731
            self.assertEqual(cell("task"), "09:30", "today (NOW is 2026-11-05)")
            self.assertEqual(cell("unknowntask"), "2025-12-03", "another year: full date")
            self.assertEqual(cell("status_ready"), "—", "no task file")
            for name in ("triage", "watch", "pushref", "xref"):
                self.assertEqual(cell(name), "", name)
            self.assertEqual(row("task").index("Pick t10"), header.index("What to do"))

    async def test_the_cell_follows_midnight_without_a_reparse(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            cid = f"c{self.ids['task']}"
            self.assertIn("09:30", str(self.ol(app).get_option(cid).prompt))
            with mock.patch.dict(os.environ, {"AITASK_SITREP_NOW": "2026-11-06T00:05:00Z"}), \
                    mock.patch.object(model, "load_snapshot",
                                      side_effect=AssertionError("reparsed")):
                app._refresh_ages()
            prompt = str(self.ol(app).get_option(cid).prompt)
            self.assertIn("11-05", prompt)
            self.assertNotIn("09:30", prompt)


class ClosedToggleTests(_RefinedCase):
    async def press_d(self, pilot, app, want: bool):
        await pilot.press("d")
        await pilot.pause()
        self.assertIs(app._show_closed, want)
        self.assertEqual("hdr:done" in self.ids_in_list(app), want)

    async def test_d_toggles_from_every_focus_state(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            ol = self.ol(app)
            states = [
                ("list, item highlighted", lambda: (ol.focus(), self.select(app, self.ids["task"]))),
                ("list, nothing highlighted", lambda: (ol.focus(), setattr(ol, "highlighted", None))),
                ("situation pane", lambda: app.screen_stack[0].query_one("#st-situation").focus()),
                ("no focus", lambda: app.set_focus(None)),
            ]
            want = False
            for name, enter in states:
                with self.subTest(state=name):
                    enter()
                    await pilot.pause()
                    want = not want
                    await self.press_d(pilot, app, want)
                    want = not want
                    await self.press_d(pilot, app, want)

    async def test_label_and_header_say_the_state(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.assertEqual(self.label_of(app, "toggle_closed"), "Show done")
            self.assertIn("· 1 done, 1 dismissed hidden", self.header(app))
            await self.press_d(pilot, app, True)
            self.assertEqual(self.label_of(app, "toggle_closed"), "Hide done")
            self.assertNotIn("hidden", self.header(app))
            footer = " ".join(str(w.render()) for w in app.screen.query("FooterKey"))
            self.assertIn("Hide done", footer)
            await self.press_d(pilot, app, False)
            self.assertEqual(self.label_of(app, "toggle_closed"), "Show done")
            self.assertIn("1 dismissed hidden", self.header(app))

    async def test_a_later_instance_starts_at_show_done(self):
        # binding_label_no_leak_control (i): the swap never edits a shared list.
        first = self.make_app()
        async with first.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await self.press_d(pilot, first, True)
        merged = [b.description for bs in appmod.SitrepTuiApp._merged_bindings
                  .key_to_bindings.values() for b in bs if b.action == "toggle_closed"]
        self.assertEqual(merged, ["Show done"], "class-level keymap untouched")
        second = self.make_app()
        async with second.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.assertEqual(self.label_of(second, "toggle_closed"), "Show done")

    async def test_a_remapped_key_toggles_and_relabels(self):
        # binding_label_no_leak_control (ii)
        import keybinding_registry
        keybinding_registry._reset_for_tests()
        self.addCleanup(keybinding_registry._reset_for_tests)
        keybinding_registry._OVERRIDES_CACHE = {"sitrep_tui": {"toggle_closed": "D"}}
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await pilot.press("D")
            await pilot.pause()
            self.assertTrue(app._show_closed)
            self.assertEqual(self.label_of(app, "toggle_closed"), "Hide done")
            self.assertEqual(app.screen.active_bindings["D"].binding.description, "Hide done")

    async def test_show_jumps_to_the_first_closed_item_in_a_short_pane(self):
        app = self.make_app()
        async with app.run_test(size=(100, 14)) as pilot:
            await pilot.pause()
            ol = self.ol(app)
            self.select(app, self.ids["task"])
            await pilot.pause()
            await self.press_d(pilot, app, True)
            done_cid = f"c{self.ids['done']}"
            self.assertEqual(ol.highlighted_option.id, done_cid)
            await pilot.pause()
            line = ol._index_to_line[ol.highlighted]
            top = int(ol.scroll_y)
            self.assertTrue(top <= line < top + ol.scrollable_content_region.height,
                            f"line {line} outside viewport {top}+{ol.scrollable_content_region.height}")
            # Hiding again: the highlighted (now hidden) item hands the
            # highlight on by position, clamped to the last row.
            await self.press_d(pilot, app, False)
            self.assertEqual(ol.highlighted_option.id, app._order[-1])


class LabelFilterTests(_RefinedCase):
    async def open_filter(self, pilot, app):
        await pilot.press("f")
        await self.until(pilot, lambda: isinstance(app.screen, actions.LabelFilterDialog),
                         "the label dialog")
        return app.screen

    async def test_filter_apply_header_clear_and_cancel(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            digest = app._digest
            before = self.ids_in_list(app)
            dialog = await self.open_filter(pilot, app)
            self.assertEqual([label for label, _n in dialog.rows],
                             ["[b]x[/b]", "sitrep", "tui", "ui"])
            sl = dialog.query_one("#lf-list")
            prompts = [str(sl.get_option_at_index(i).prompt) for i in range(sl.option_count)]
            self.assertIn("[b]x[/b] (1)", prompts, "a hostile label stays literal")
            # Cancel: nothing changes.
            await pilot.press("escape")
            await pilot.pause()
            self.assertEqual(self.ids_in_list(app), before)
            self.assertEqual(app._label_filter, frozenset())
            # Check "tui" (third row) and apply with Enter.
            dialog = await self.open_filter(pilot, app)
            dialog.query_one("#lf-list").select("tui")
            await pilot.press("enter")
            await pilot.pause()
            self.assertEqual(app._label_filter, frozenset({"tui"}))
            items = [i for i in self.ids_in_list(app) if not i.startswith("hdr:")]
            self.assertEqual(items, [f"c{self.ids['task']}"], "non-task items hidden")
            head = self.header(app)
            self.assertIn("filtered by: tui", head)
            self.assertRegex(head, r"· \d+ hidden \(F clears\)")
            self.assertNotIn("done, ", head, "closed counts follow the filter")
            # A reload keeps the filter.
            app._apply(model.load_snapshot(self.store_dir))
            await pilot.pause()
            self.assertEqual([i for i in self.ids_in_list(app) if not i.startswith("hdr:")],
                             [f"c{self.ids['task']}"])
            # F clears.
            await pilot.press("F")
            await pilot.pause()
            self.assertEqual(app._label_filter, frozenset())
            self.assertEqual(self.ids_in_list(app), before)
            self.assertNotIn("filtered by", self.header(app))
            self.assertEqual(model.load_snapshot(self.store_dir).digest, digest,
                             "the filter is never written to the store")

    async def test_hostile_label_in_header(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            dialog = await self.open_filter(pilot, app)
            dialog.query_one("#lf-list").select("[b]x[/b]")
            self.assertTrue(await pilot.click("#lf-apply"))
            await pilot.pause()
            self.assertIn("filtered by: [b]x[/b]", self.header(app))
            self.assertEqual([i for i in self.ids_in_list(app) if not i.startswith("hdr:")],
                             [f"c{self.ids['unknowntask']}"])

    async def test_clear_button_and_bindings_matrix(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.assertTrue(self.shown(app, "filter_labels"))
            self.assertFalse(self.shown(app, "clear_label_filter"), "no filter yet")
            app._apply_label_filter(["ui"])
            await pilot.pause()
            self.assertTrue(self.shown(app, "clear_label_filter"))
            dialog = await self.open_filter(pilot, app)
            self.assertEqual(set(dialog.query_one("#lf-list").selected), {"ui"})
            self.assertTrue(await pilot.click("#lf-clear"))
            await pilot.pause()
            self.assertEqual(app._label_filter, frozenset())
            await self.open_details(app, pilot, self.ids["task"])
            self.assertFalse(self.shown(app, "filter_labels"), "main screen only")
            self.assertFalse(self.shown(app, "clear_label_filter"))

    async def test_no_labels_hides_the_key(self):
        for name in ("t10_demo.md", "archived/t20_recheck.md"):
            path = Path(self.root) / "aitasks" / name
            path.write_text(path.read_text().replace("labels:", "x_labels:"))
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.assertFalse(self.shown(app, "filter_labels"))
            app.action_filter_labels()          # the action re-checks too
            await pilot.pause()
            self.assertNotIsInstance(app.screen, actions.LabelFilterDialog)

    async def test_a_kept_filter_label_with_no_item_is_still_listed(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            app._apply_label_filter(["gone"])
            await pilot.pause()
            dialog = await self.open_filter(pilot, app)
            self.assertIn(("gone", 0), dialog.rows)


class LabelFilterGeometryTests(_RefinedCase):
    """Review finding: the dialog's buttons were clipped or below the screen in
    a short pane / with many labels, while the old tests pressed them through
    Button.press(), bypassing visibility. Real clicks, in the real app."""

    SIZES = ((100, 16), (100, 12), (80, 10), (120, 30))

    def many_labels(self, n: int = 20) -> None:
        labels = ", ".join(f"label{i:02d}" for i in range(n))
        path = Path(self.root) / "aitasks" / "t10_demo.md"
        path.write_text(path.read_text().replace("labels: [sitrep, tui]",
                                                 f"labels: [{labels}]"))

    async def check(self, size, button: str, want) -> None:
        app = self.make_app()
        async with app.run_test(size=size) as pilot:
            await pilot.pause()
            await pilot.press("f")
            await self.until(pilot, lambda: isinstance(app.screen, actions.LabelFilterDialog),
                             "the label dialog")
            await pilot.pause()
            dialog = app.screen
            sl = dialog.query_one("#lf-list")
            screen_h = size[1]
            for bid in ("#lf-apply", "#lf-clear", "#lf-cancel"):
                region = dialog.query_one(bid).region
                self.assertGreater(region.height, 0, bid)
                self.assertLessEqual(region.bottom, screen_h, f"{bid} on screen")
                self.assertFalse(sl.region.overlaps(region), f"the list runs under {bid}")
            # The last label is reachable: it scrolls into the list's viewport.
            await pilot.press("end")
            await pilot.pause()
            line = sl._index_to_line[sl.highlighted]
            top = int(sl.scroll_y)
            self.assertTrue(top <= line < top + sl.scrollable_content_region.height)
            await pilot.press("space")              # check the last label
            await pilot.pause()
            last = dialog.rows[-1][0]
            self.assertTrue(await pilot.click(f"#{button}"), button)
            await self.until(pilot, lambda: not isinstance(app.screen, actions.LabelFilterDialog),
                             "the dialog closed by a click")
            expected = {"apply": frozenset({last}), "clear": frozenset(),
                        "cancel": frozenset()}[want]
            self.assertEqual(app._label_filter, expected)

    async def test_buttons_take_real_clicks_with_few_labels(self):
        for size in self.SIZES:
            for button, want in (("lf-apply", "apply"), ("lf-clear", "clear"),
                                 ("lf-cancel", "cancel")):
                with self.subTest(size=size, button=button):
                    await self.check(size, button, want)

    async def test_buttons_take_real_clicks_with_many_labels(self):
        self.many_labels()
        for size in self.SIZES:
            for button, want in (("lf-apply", "apply"), ("lf-cancel", "cancel")):
                with self.subTest(size=size, button=button):
                    await self.check(size, button, want)

    async def test_a_resize_in_place_keeps_the_highlight_visible(self):
        # Review finding: fresh windows at fixed sizes missed the transition --
        # shrinking an open dialog left the highlighted label outside the
        # smaller viewport, and Space toggled a row nobody could see.
        self.many_labels()
        app = self.make_app()
        async with app.run_test(size=(120, 30)) as pilot:
            await pilot.pause()
            await pilot.press("f")
            await self.until(pilot, lambda: isinstance(app.screen, actions.LabelFilterDialog),
                             "the label dialog")
            dialog = app.screen
            sl = dialog.query_one("#lf-list")
            await pilot.press("end")
            await pilot.pause()
            last = sl.highlighted

            def visible() -> bool:
                line = sl._index_to_line[sl.highlighted]
                top = int(sl.scroll_y)
                return top <= line < top + sl.scrollable_content_region.height

            for size in ((100, 16), (80, 10), (120, 30), (100, 12)):
                with self.subTest(size=size):
                    await pilot.resize_terminal(*size)
                    await pilot.pause()
                    await pilot.pause()
                    self.assertEqual(sl.highlighted, last, "the selection is unchanged")
                    self.assertTrue(visible(), f"highlight off-screen after resize to {size}")
            await pilot.press("space")
            await pilot.pause()
            self.assertEqual(list(sl.selected), [dialog.rows[last][0]],
                             "Space toggles the label the user sees highlighted")

    async def test_two_labels_sharing_a_long_prefix_stay_distinct(self):
        one, two = "a" * 40 + "one", "a" * 40 + "two"
        aitasks = Path(self.root) / "aitasks"
        path = aitasks / "t10_demo.md"
        path.write_text(path.read_text().replace("labels: [sitrep, tui]", f"labels: [{one}]"))
        path = aitasks / "archived" / "t20_recheck.md"
        path.write_text(path.read_text().replace("labels: ['ui', '[b]x[/b]']",
                                                 f"labels: [{two}]"))
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.assertEqual(model.label_counts(app.store, app._metas), [(one, 1), (two, 1)])
            app._apply_label_filter([one])
            await pilot.pause()
            items = [i for i in self.ids_in_list(app) if not i.startswith("hdr:")]
            self.assertEqual(items, [f"c{self.ids['task']}"], "only the exact label matches")


class RebuildHighlightMatrixTests(_RefinedCase):
    """rebuild_highlight_matrix: filter x closed groups x the highlighted item
    surviving the change or not."""

    async def test_matrix(self):
        task, done = f"c{self.ids['task']}", f"c{self.ids['done']}"
        watch = f"c{self.ids['watch']}"
        cases = [
            # (start filter, start closed, highlight, change, expected)
            ("off", False, task, "show", done),            # the show jump
            ("off", True, done, "hide", "clamp"),          # hidden -> by position
            ("off", True, task, "hide", task),             # survives
            ("on", False, task, "show", task),             # no closed item passes
            ("off", False, watch, "filter", "pos"),        # hidden by the filter
            ("off", False, task, "filter", task),          # survives the filter
            ("on", True, task, "unfilter", task),
        ]
        for start_filter, start_closed, highlight, change, expected in cases:
            with self.subTest(case=(start_filter, start_closed, highlight, change)):
                app = self.make_app()
                async with app.run_test(size=SIZE) as pilot:
                    await pilot.pause()
                    if start_filter == "on":
                        app._apply_label_filter(["tui"])
                    if start_closed:
                        app.action_toggle_closed()
                    await pilot.pause()
                    ol = self.ol(app)
                    ol.highlighted = ol.get_option_index(highlight)
                    pos = app._order.index(highlight)
                    if change in ("show", "hide"):
                        app.action_toggle_closed()
                    elif change == "filter":
                        app._apply_label_filter(["tui"])
                    else:
                        app._apply_label_filter([])
                    await pilot.pause()
                    got = ol.highlighted_option.id
                    if expected == "clamp" or expected == "pos":
                        want = app._order[min(pos, len(app._order) - 1)]
                    else:
                        want = expected
                    self.assertEqual(got, want)


class OpenInBoardTests(unittest.TestCase):
    def run_jump(self, own, owned, live="other", launch=(True, None), switch=True):
        with mock.patch.object(actions.alu, "current_tmux_session", return_value=own), \
                mock.patch.object(actions.alu, "session_owned_by",
                                  side_effect=lambda s, _r: owned.get(s, False)), \
                mock.patch.object(actions.alu, "live_project_session", return_value=live), \
                mock.patch.object(actions.alu, "launch_or_focus_board",
                                  return_value=launch) as lob, \
                mock.patch.object(actions.alu, "switch_client_to",
                                  return_value=switch) as sw:
            notes = actions.open_in_board("/repo", "10")
        return notes, lob, sw

    def test_own_session_needs_no_switch(self):
        notes, lob, sw = self.run_jump("mine", {"mine": True})
        lob.assert_called_once_with("mine", Path("/repo"), "10")
        sw.assert_not_called()
        self.assertEqual(notes, [("Showing t10 in the board", "information")])

    def test_another_session_switches_the_client(self):
        notes, lob, sw = self.run_jump("mine", {"other": True})
        lob.assert_called_once_with("other", Path("/repo"), "10")
        sw.assert_called_once_with("other")
        self.assertEqual(notes, [], "nobody is looking at this pane after the switch")

    def test_a_failed_switch_names_the_session(self):
        notes, _lob, sw = self.run_jump("mine", {"other": True}, switch=False)
        sw.assert_called_once_with("other")
        self.assertEqual(notes[0][1], "error")
        self.assertIn("session 'other'", notes[0][0])
        self.assertIn("tmux switch-client -t =other", notes[0][0])

    def test_not_in_tmux_is_refused_before_any_launch(self):
        notes, lob, sw = self.run_jump(None, {})
        lob.assert_not_called()
        sw.assert_not_called()
        self.assertIn("./ait board --focus 10", notes[0][0])

    def test_a_destination_no_longer_owned_is_refused(self):
        notes, lob, _sw = self.run_jump("mine", {}, live="reused")
        lob.assert_not_called()
        self.assertIn("changed before the jump", notes[0][0])

    def test_no_project_session(self):
        notes, lob, _sw = self.run_jump("mine", {}, live=None)
        lob.assert_not_called()
        self.assertEqual(notes[0][1], "error")

    def test_a_board_without_focus_support_is_a_warning(self):
        notes, _lob, _sw = self.run_jump("mine", {"mine": True},
                                         launch=(True, "the running board cannot take "
                                                       "focus requests"))
        self.assertEqual(notes, [("the running board cannot take focus requests", "warning")])


class RunnerCwdEnvTests(unittest.IsolatedAsyncioTestCase):
    async def test_cwd_and_env_are_honoured(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, SITREP_PROBE="seen")
            rc, out = await run_owned_group(
                ["sh", "-c", 'pwd; echo "$SITREP_PROBE"; echo "${AITASK_SITREP_DIR:-unset}"'],
                timeout=10, cwd=tmp, env={**env, **{}})
            self.assertEqual(rc, 0)
            lines = out.splitlines()
            self.assertEqual(os.path.realpath(lines[0]), os.path.realpath(tmp))
            self.assertEqual(lines[1], "seen")
            with mock.patch.dict(os.environ, {"AITASK_SITREP_DIR": "/elsewhere"}):
                rc, out = await run_owned_group(
                    ["sh", "-c", 'echo "${AITASK_SITREP_DIR:-unset}"'], timeout=10,
                    env=actions.writer_env())
            self.assertEqual(out.strip(), "unset", "the TUI's writer env drops the override")



# -- the "in no direction" view and the label filter (t2335_5) ------------------------

class DirectionFilterTests(_DirCase):
    def setUp(self):
        super().setUp()
        aitasks = Path(self.root) / "aitasks"
        for tid in ("40", "41"):
            (aitasks / f"t{tid}_labelled.md").write_text(
                f"---\npriority: low\neffort: low\nstatus: Ready\nlabels: [ui]\n---\n# t{tid}\n")
        self.loose = base._added(self.writer("add", "--kind", "task", "--title",
                                             "Loose labelled", "--ref", "t40",
                                             "--group", "now"))
        self.owned = base._added(self.writer("add", "--kind", "task", "--title",
                                             "Owned labelled", "--ref", "t41",
                                             "--group", "now"))
        base.assign(self.root, "alpha", self.owned)

    def order(self, app) -> set:
        return set(app._order)

    async def open_unassigned(self, app, pilot) -> None:
        await self.to_directions(app, pilot)
        self.select_row(app, "unassigned")
        await pilot.press("enter")
        await pilot.pause()

    async def test_the_two_filters_compose_and_f_clears_both(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            app._apply_label_filter(["ui"])
            await pilot.pause()
            self.assertEqual(self.order(app), {f"c{self.loose}", f"c{self.owned}"})
            await self.open_unassigned(app, pilot)
            self.assertEqual(self.order(app), {f"c{self.loose}"}, "the intersection")
            header = str(app.screen_stack[0].query_one("#st-header").content)
            self.assertIn("filtered by: ui", header)
            self.assertIn("in no direction (F clears)", header)
            self.assertTrue(self.shown(app, "clear_label_filter"))
            await pilot.press("F")
            await pilot.pause()
            self.assertFalse(app._unassigned_only)
            self.assertEqual(app._label_filter, frozenset())
            self.assertFalse(self.shown(app, "clear_label_filter"))

    async def test_the_view_alone_shows_the_clear_key(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            self.assertFalse(self.shown(app, "clear_label_filter"))
            await self.open_unassigned(app, pilot)
            self.assertTrue(self.shown(app, "clear_label_filter"))
            self.assertNotIn(f"c{self.owned}", app._order)

    async def test_item_keys_work_under_the_view(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await pilot.pause()
            await self.open_unassigned(app, pilot)
            self.select(app, self.loose)
            app.refresh_bindings()
            self.assertTrue(self.shown(app, "harvest_refresh"))
            self.assertTrue(self.shown(app, "dismiss_item"))
            self.assertTrue(self.shown(app, "open_item"))
            await pilot.press("enter")
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod.ItemDetailScreen)
            self.assertEqual(app.screen.item_num, self.loose)


if __name__ == "__main__":
    unittest.main()
