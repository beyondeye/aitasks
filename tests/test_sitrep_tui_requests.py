#!/usr/bin/env python3
"""The sitrep TUI's agent-request keys (t2211_4) — App-level behaviour.

The delivery protocol itself is pinned in ``tests/test_sitrep_request_delivery.py``
(pure) and ``tests/test_sitrep_request_delivery_live.sh`` (real tmux). Here the
app's ``deliver`` seam is a recording fake, and what is pinned is the TUI side:

* ``AGENT_REQUESTS`` is ONE table — the bindings, the How-text keys and the
  re-export the skill's parity test imports all come from it;
* a request key is shown only where its item fits AND the agent runs, is
  disabled while a request is in flight, and every action re-checks (a moved
  rev from details sends nothing; a second press is refused, never queued);
* the ask dialog refuses what cannot be typed safely and its callback
  re-resolves the item; it stays usable in a short pane (real clicks);
* every outcome is toasted, and anything but ``submitted`` opens the result
  panel.

Run: python3 tests/test_sitrep_tui_requests.py
"""

from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / ".aitask-scripts"
for _p in (str(HERE), str(SCRIPTS), str(SCRIPTS / "lib")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import test_sitrep_tui_actions as ta  # noqa: E402  (helpers only, never a test class)

from monitor import agent_request_delivery as delivery  # noqa: E402
from sitrep_tui import sitrep_tui_actions as actions  # noqa: E402
from sitrep_tui import sitrep_tui_app as appmod  # noqa: E402
from sitrep_tui import sitrep_tui_model as model  # noqa: E402
from sitrep_tui import sitrep_tui_requests as reqs  # noqa: E402

SIZE = (120, 30)
RUNNING = (True, "%1", "%2")


def setUpModule():  # noqa: N802
    ta.setUpModule()


def tearDownModule():  # noqa: N802
    ta.tearDownModule()


class FakeDeliver:
    """The app's ``deliver`` seam: records each line; answers ``result`` (a
    code), optionally holding until ``release`` is set.

    Like the real delivery it awaits a ``precheck`` (t2335_5) at its
    after-readiness point and types nothing when it returns a reason;
    ``during_readiness`` (async) runs inside the readiness window, before it.
    ``typed`` holds the lines that got past the precheck. An ``enter_check``
    (t2416_3) is awaited after the "paste", after ``during_submit`` (async):
    a reason is ``typed_not_submitted:stale_target``; ``submitted`` holds the
    lines that got past it too."""

    def __init__(self, code: str = delivery.SUBMITTED, detail: str = "", hold: bool = False):
        self.lines: list = []
        self.typed: list = []
        self.submitted: list = []
        self.prechecked: list = []
        self.during_submit = None
        self.code = code
        self.detail = detail
        self.during_readiness = None
        self.release = asyncio.Event()
        if not hold:
            self.release.set()

    async def __call__(self, line: str, precheck=None, enter_check=None):
        self.lines.append(line)
        self.prechecked.append(precheck is not None)
        await self.release.wait()
        if self.during_readiness is not None:
            await self.during_readiness()
        if precheck is not None:
            try:
                stale = await precheck()
            except Exception:  # noqa: BLE001 - fails closed, as the real one
                stale = "precheck_error"
            if stale:
                return delivery.DeliveryResult(
                    f"{delivery.REFUSED}:{delivery.R_STALE_TARGET}", stale, line)
        self.typed.append(line)
        if enter_check is not None:
            if self.during_submit is not None:
                await self.during_submit()
            try:
                stale = await enter_check()
            except Exception:  # noqa: BLE001 - fails closed, as the real one
                stale = "precheck_error"
            if stale:
                return delivery.DeliveryResult(delivery.TYPED_STALE, stale, line)
        self.submitted.append(line)
        return delivery.DeliveryResult(self.code, self.detail, line)


class _ReqCase(ta._Case):
    def make_app(self, runner=None, deliver=None, probe=RUNNING, **kw):
        self.deliver = deliver if deliver is not None else FakeDeliver()
        return super().make_app(runner, roles_probe=lambda: probe, deliver=self.deliver, **kw)

    async def started(self, app, pilot):
        await self.until(pilot, lambda: app.agent_state == "running", "agent running")

    def trail_watch(self, app) -> int:
        """Make the fixture's watch a trail-checked one (what refresh reports)."""
        num = self.ids["watch"]
        app._checks[num] = "trail"
        app.refresh_bindings()
        return num


# -- the one table --------------------------------------------------------------------

class TableTests(unittest.TestCase):
    def test_one_table_feeds_the_bindings_and_the_reexport(self):
        self.assertIs(appmod.AGENT_REQUESTS, reqs.AGENT_REQUESTS)
        rows = set(actions.ACTION_BINDINGS)
        for r in reqs.AGENT_REQUESTS:
            self.assertIn((r.action, r.key, r.label), rows)
            self.assertTrue(r.template.startswith(">"), r)
        self.assertEqual(actions.REQUEST_ACTIONS, {r.action for r in reqs.AGENT_REQUESTS})
        self.assertTrue(reqs.ITEM_REQUESTS <= actions.ITEM_ACTIONS)

    def test_no_key_collides(self):
        # The app's BINDINGS already carry every ACTION_BINDINGS row.
        keys = [b.key for b in appmod.SitrepTuiApp.BINDINGS]
        self.assertTrue({k for _a, k, _l in actions.ACTION_BINDINGS} <= set(keys))
        dupes = sorted({k for k in keys if keys.count(k) > 1})
        self.assertEqual(dupes, [], "two bindings on one key")

    def test_how_text_defaults_follow_the_bindings(self):
        defaults = {a: k for a, k, _l in actions.ACTION_BINDINGS}
        for placeholder, action in actions._KEY_PLACEHOLDERS.items():
            with self.subTest(placeholder):
                self.assertEqual(model.DEFAULT_KEYS[placeholder], defaults[action])


class BuildRequestTests(unittest.TestCase):
    def item(self, num=12, ref=""):
        from sitrep_todo import Item
        kind = "task" if ref else "question"
        return Item(num, 1, kind, "open", "now", "", ref, "", "", "t")

    def test_the_lines(self):
        it = self.item()
        by = reqs.REQUESTS_BY_ACTION
        self.assertEqual(reqs.build_request(by["request_triage"], it), ">t c12")
        self.assertEqual(reqs.build_request(by["request_trail_refresh"], it), ">tr c12")
        self.assertEqual(reqs.build_request(by["request_pick_advice"]), ">p")
        self.assertEqual(reqs.build_request(by["request_what_now"]), ">n")
        self.assertEqual((by["request_priorities"].key,
                          reqs.build_request(by["request_priorities"])), ("i", ">i"))
        self.assertEqual((by["request_what_now"].key, by["request_pick_advice"].key),
                         ("n", "N"), "t2391: What now took n; Pick advice moved to N")
        self.assertEqual(reqs.build_request(by["request_ask"], it, text="  why   {x}?  "),
                         ">q c12 why {x}?")

    def test_the_directions_lines(self):
        by = reqs.REQUESTS_BY_ACTION
        d = by["request_directions"]
        self.assertEqual((d.key, d.label, d.template, d.bare),
                         ("D", "Summarise", ">d {direction}", ">d"))
        self.assertEqual(reqs.build_request(d, direction="alpha"), ">d alpha")
        self.assertEqual(reqs.build_request(d, direction=""), ">d", "store-wide")
        self.assertEqual(reqs.build_request(d), ">d", "nothing in view: store-wide")
        for bad in ("Alpha", "a b", "-x", "a{b}", "a\nb"):
            self.assertEqual(reqs.build_request(d, direction=bad), "", bad)
        # A template with no bare form still refuses an empty direction.
        self.assertEqual(reqs.build_request(by["request_situation"], direction=""), "")
        self.assertEqual(reqs.build_request(by["request_situation"], direction="beta"),
                         ">w beta")

    def test_the_frozen_review_line(self):
        """t2416_3: only a canonical 8-hex record id is ever typed."""
        r = reqs.REQUESTS_BY_ACTION["request_frozen_review"]
        self.assertEqual((r.key, r.template), ("v", ">a {record}"))
        self.assertIn(r.action, reqs.FROZEN_REQUESTS)
        self.assertNotIn(r.action, reqs.ITEM_REQUESTS, "never on the main list")
        self.assertEqual(reqs.build_request(r, record="0123abcd"), ">a 0123abcd")
        self.assertEqual(reqs.build_request(r, self.item(), record="0123abcd"), ">a 0123abcd")
        for bad in ("", "0123ABCD", "0123abc", "0123abcd9", "0123abcd x", "{cid}xxxx",
                    "0123abc\n"):
            with self.subTest(repr(bad)):
                self.assertEqual(reqs.build_request(r, record=bad), "")

    def test_unbuildable_requests_are_empty(self):
        by = reqs.REQUESTS_BY_ACTION
        self.assertEqual(reqs.build_request(by["request_triage"], None), "")
        self.assertEqual(reqs.build_request(by["request_situation"], self.item()), "",
                         "no direction")
        for bad in ("", "a\nb", "a\tb", "see @tests/x", "x" * 301):
            with self.subTest(repr(bad)):
                self.assertEqual(reqs.build_request(by["request_ask"], self.item(), text=bad),
                                 "")

    def direction_store(self, num: int, direction: str):
        from sitrep_todo import ContextEntry, TodoStore
        return TodoStore(contexts={num: ContextEntry(background="b", direction=direction)})

    def test_a_recovery_item_names_the_reserved_direction(self):
        # t2318: a recovery context names no direction (the detector owns it), so
        # `w` maps the item to the reserved `crashed-agents` direction.
        sit = reqs.REQUESTS_BY_ACTION["request_situation"]
        rec = self.item(ref="recover:t42")
        for store in (None, self.direction_store(rec.num, "")):
            with self.subTest(store=store is not None):
                self.assertEqual(reqs.item_direction(store, rec), "crashed-agents")
                self.assertEqual(reqs.build_request(sit, rec, store), ">w crashed-agents")
        with self.subTest("an invalid context direction falls back"):
            store = self.direction_store(rec.num, "Not A Direction")
            self.assertEqual(reqs.item_direction(store, rec), "crashed-agents")

    def test_an_explicit_direction_wins_and_other_items_get_none(self):
        sit = reqs.REQUESTS_BY_ACTION["request_situation"]
        rec = self.item(ref="recover:t42")
        self.assertEqual(reqs.build_request(sit, rec, self.direction_store(rec.num, "sitrep")),
                         ">w sitrep")
        # Negative control: a plain task item with no direction still names none.
        for ref in ("t42", "", "push:main@0123456"):
            with self.subTest(ref=ref):
                plain = self.item(ref=ref)
                self.assertEqual(reqs.item_direction(self.direction_store(plain.num, ""), plain), "")
                self.assertEqual(reqs.build_request(sit, plain, None), "")
        self.assertEqual(reqs.item_direction(None, None), "")

    def test_the_reserved_direction_is_the_skills(self):
        skill = (HERE.parent / ".claude" / "skills" / "aitask-sitrep"
                 / "SKILL.md.j2").read_text(encoding="utf-8")
        self.assertIn(f"**`{reqs.st.RECOVERY_DIRECTION}` is the direction of every crash-recovery item**",
                      skill)

    def test_a_question_may_start_with_any_character(self):
        by = reqs.REQUESTS_BY_ACTION
        for text in ("/tmp/report.md is this related?", "#2211 is this the same issue?",
                     "$PATH looks wrong here"):
            with self.subTest(text):
                self.assertEqual(reqs.ask_text_error(text), "")
                self.assertEqual(reqs.build_request(by["request_ask"], self.item(), text=text),
                                 f">q c12 {text}")

    def test_ask_reasons(self):
        self.assertIn("@mention", reqs.ask_text_error("look at @a/b"))
        self.assertIn("one plain line", reqs.ask_text_error("a\nb"))
        self.assertEqual(reqs.ask_text_error("is @a/b related"), "")
        self.assertEqual(reqs.normalize_ask_text("  a   b  "), "a b")


# -- bindings ------------------------------------------------------------------------------

class BindingTests(_ReqCase):
    ITEM_ACTIONS = ("request_triage", "request_ask", "request_situation",
                    "request_trail_refresh")
    # name: (triage, ask, situation, trail refresh)
    EXPECT = {
        "triage": (True, True, False, False),
        "review": (True, True, False, False),
        "task": (False, True, True, False),        # the fixture's task has direction=sitrep
        "question": (False, True, False, False),
        "watch": (False, True, False, True),       # made trail-checked below
        "done": (False, True, False, False),
    }

    async def test_the_matrix_on_the_main_list_and_on_details(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            self.trail_watch(app)
            await pilot.press("d")
            await pilot.pause()
            for name, want in self.EXPECT.items():
                num = self.ids[name]
                with self.subTest(item=name, where="main"):
                    self.select(app, num)
                    self.assertEqual(tuple(self.shown(app, a) for a in self.ITEM_ACTIONS), want)
                    self.assertTrue(self.shown(app, "request_pick_advice"))
                    self.assertTrue(self.shown(app, "request_what_now"))
                    self.assertTrue(self.shown(app, "request_priorities"))
                with self.subTest(item=name, where="details"):
                    await self.open_details(app, pilot, num)
                    self.assertEqual(tuple(self.shown(app, a) for a in self.ITEM_ACTIONS), want)
                    self.assertTrue(self.shown(app, "request_pick_advice"))
                    self.assertTrue(self.shown(app, "request_what_now"))
                    self.assertTrue(self.shown(app, "request_priorities"))
                    await pilot.press("escape")
                    await pilot.pause()
            with self.subTest(where="review frozen: details with a source only"):
                # No frozen scan here: the key is never shown, main or details.
                self.select(app, self.ids["question"])
                self.assertFalse(self.shown(app, "request_frozen_review"))
            with self.subTest(where="viewer screens"):
                await pilot.press("l")
                await pilot.pause()
                for a in actions.REQUEST_ACTIONS:
                    self.assertFalse(self.shown(app, a), a)

    async def test_hidden_unless_the_agent_runs(self):
        for probe in ((True, None, "%2"), (False, None, None)):
            with self.subTest(probe=probe):
                app = self.make_app(probe=probe)
                async with app.run_test(size=SIZE) as pilot:
                    want = "absent" if probe[0] else "unknown"
                    await self.until(pilot, lambda: app.agent_state == want, want)
                    self.select(app, self.ids["triage"])
                    for a in actions.REQUEST_ACTIONS:
                        self.assertFalse(self.shown(app, a), a)
        app = self.make_app()
        app._deliver = None                        # not in tmux
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            self.select(app, self.ids["triage"])
            self.assertFalse(self.shown(app, "request_triage"))

    async def test_the_footer_names_the_keys(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            self.select(app, self.ids["triage"])
            app.refresh_bindings()
            await pilot.pause()
            active = app.screen.active_bindings
            for key in ("t", "a", "n", "N"):
                self.assertIn(key, active)


class RecoverySituationTests(_ReqCase):
    """t2318: `w` on a crash-recovery item (no context direction) types
    `>w crashed-agents`, from the list and from details."""

    # The real-writer fixture of the `p` tests: a `recover:` item whose context
    # names no direction, exactly as the crash detector writes it.
    recover_item = ta.RecoverPickTests.recover_item

    async def test_w_on_a_recovery_item(self):
        num = self.recover_item("42", "crashed", "0123456789ab")
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            self.assertEqual(app.store.contexts[num].direction, "", "the detector writes no direction")
            self.select(app, num)
            self.assertTrue(self.shown(app, "request_situation"), "main list")
            await self.open_details(app, pilot, num)
            self.assertTrue(self.shown(app, "request_situation"), "details")
            await pilot.press("w")
            await self.until(pilot, lambda: self.deliver.lines, "sent")
        self.assertEqual(self.deliver.lines, [">w crashed-agents"])

    async def test_hidden_while_the_agent_does_not_run(self):
        num = self.recover_item("42", "crashed", "0123456789ab")
        app = self.make_app(probe=(False, None, None))
        async with app.run_test(size=SIZE) as pilot:
            await self.until(pilot, lambda: app.agent_state == "unknown", "unknown")
            self.select(app, num)
            self.assertFalse(self.shown(app, "request_situation"))


# -- sending ------------------------------------------------------------------------------

class SendTests(_ReqCase):
    async def test_triage_from_details_sends_and_toasts(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            num = self.ids["triage"]
            await self.open_details(app, pilot, num)
            await pilot.press("t")
            await self.until(pilot, lambda: self.toast_with("Sent to the sitrep agent"),
                             "toast")
            self.assertEqual(self.deliver.lines, [f">t c{num}"])
            self.assertIsInstance(app.screen, appmod.ItemDetailScreen, "no result panel")

    async def test_pick_advice_and_situation(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            self.select(app, self.ids["task"])
            await pilot.press("w")
            await self.until(pilot, lambda: len(self.deliver.lines) == 1, "situation sent")
            await self.until(pilot, lambda: not app._request_inflight, "settled")
            await pilot.press("N")
            await self.until(pilot, lambda: len(self.deliver.lines) == 2, "pick advice sent")
            await self.until(pilot, lambda: not app._request_inflight, "settled")
            await pilot.press("n")
            await self.until(pilot, lambda: len(self.deliver.lines) == 3, "what now sent")
        self.assertEqual(self.deliver.lines, [">w sitrep", ">p", ">n"])

    async def test_trail_refresh(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            num = self.trail_watch(app)
            self.select(app, num)
            await pilot.press("T")
            await self.until(pilot, lambda: self.deliver.lines, "sent")
        self.assertEqual(self.deliver.lines, [f">tr c{num}"])

    async def test_every_other_outcome_opens_the_result_panel(self):
        for code, detail in ((delivery.TYPED_IN_MODE, ""), (delivery.UNKNOWN, "enter"),
                             ("refused:not_ready:dialog", ""), (delivery.SKIPPED, "in_mode")):
            with self.subTest(code=code):
                self.toasts.clear()
                app = self.make_app(deliver=FakeDeliver(code, detail))
                async with app.run_test(size=SIZE) as pilot:
                    await self.started(app, pilot)
                    self.select(app, self.ids["triage"])
                    await pilot.press("t")
                    await self.until(pilot, lambda: isinstance(app.screen, actions.ResultDialog),
                                     "result panel")
                    body = app.screen.body_text()
                    self.assertIn(f"result: {code}", body)
                    self.assertIn(delivery.DeliveryResult(code).message(), body)
                    self.assertFalse(self.toast_with("Sent to the sitrep agent"))

    async def test_a_moved_rev_from_details_sends_nothing(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            num = self.ids["triage"]
            await self.open_details(app, pilot, num)
            self.writer("set-state", f"c{num}", "open", "--outcome", "touched")
            await app._poll_store()
            await pilot.press("t")
            await self.until(pilot, lambda: self.toast_with("changed since these details"),
                             "freshness toast")
        self.assertEqual(self.deliver.lines, [])

    async def test_one_request_at_a_time(self):
        held = FakeDeliver(hold=True)
        app = self.make_app(deliver=held)
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            self.select(app, self.ids["triage"])
            await pilot.press("t")
            await self.until(pilot, lambda: held.lines, "first sent")
            self.assertIsNone(app.check_action("request_triage", ()), "disabled, not hidden")
            app.action_request_triage()                 # the action re-checks
            await pilot.pause()
            self.assertTrue(self.toast_with("already being delivered"))
            held.release.set()
            await self.until(pilot, lambda: not app._request_inflight, "settled")
            self.assertTrue(app.check_action("request_triage", ()))
        self.assertEqual(len(held.lines), 1)

    async def test_the_how_text_names_a_remapped_key(self):
        import keybinding_registry

        real = keybinding_registry.resolve_key

        def remap(scope, action, default=None):
            return "g" if action == "request_triage" else real(scope, action, default)

        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            with mock.patch.object(keybinding_registry, "resolve_key", side_effect=remap):
                screen = await self.open_details(app, pilot, self.ids["triage"])
            body = screen.body_text(model.resolve_now())
        self.assertIn("Press  g  to have the sitrep agent", body)
        self.assertIn(f">t c{self.ids['triage']}", body)


# -- the direction request (t2335_5) ------------------------------------------------

class _DirReqCase(_ReqCase, ta._DirCase):
    async def open_direction(self, app, pilot, slug: str):
        await self.to_directions(app, pilot)
        self.select_row(app, f"dir:{slug}")
        await pilot.press("enter")
        await pilot.pause()
        self.assertIsInstance(app.screen, appmod.DirectionDetailScreen)
        return app.screen

    def rename_on_disk(self, title: str = "Renamed meanwhile"):
        async def write():
            ta.base.direction_set(self.root, "alpha", "--title", title)
        return write

    async def settled(self, app, pilot):
        await self.until(pilot, lambda: not app._request_inflight, "settled")
        await app.workers.wait_for_complete()
        await pilot.pause()


class DirectionRequestTests(_DirReqCase):
    async def test_where_the_key_is_shown(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            self.assertFalse(self.shown(app, "request_directions"), "item tabs: hidden")
            await self.open_details(app, pilot, self.ids["task"])
            self.assertFalse(self.shown(app, "request_directions"), "item details")
            await pilot.press("escape")
            await pilot.pause()
            await self.to_directions(app, pilot)
            for oid in ("dir:alpha", "dir:gamma", "unassigned"):
                self.select_row(app, oid)
                self.assertTrue(self.shown(app, "request_directions"), oid)
            screen = await self.open_direction(app, pilot, "beta")
            self.assertTrue(self.shown(app, "request_directions"), "direction details")
            self.assertTrue(self.shown(app, "request_pick_advice"), ">p is store-wide")
            self.assertTrue(self.shown(app, "request_what_now"), ">n is store-wide")
            self.assertTrue(self.shown(app, "request_priorities"), ">i is store-wide")
            for action in reqs.ITEM_REQUESTS:
                self.assertFalse(self.shown(app, action), action)
            self.assertIs(app.screen, screen)

    async def test_hidden_while_the_agent_does_not_run(self):
        app = self.make_app(probe=(True, None, "%2"))
        async with app.run_test(size=SIZE) as pilot:
            await self.until(pilot, lambda: app.agent_state == "absent", "absent")
            await self.to_directions(app, pilot)
            self.assertFalse(self.shown(app, "request_directions"))

    async def test_the_lines_sent(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            await self.to_directions(app, pilot)
            self.select_row(app, "dir:alpha")
            await pilot.press("D")
            await self.settled(app, pilot)
            self.select_row(app, "unassigned")
            await pilot.press("D")
            await self.settled(app, pilot)
            await self.open_direction(app, pilot, "gamma")
            await pilot.press("D")
            await self.settled(app, pilot)
        self.assertEqual(self.deliver.typed, [">d alpha", ">d", ">d gamma"])
        self.assertEqual(self.deliver.prechecked, [True, False, True],
                         "only a named direction is re-checked")

    async def test_the_empty_state_sends_the_store_wide_form(self):
        app = self.make_app()
        with mock.patch.object(appmod.dirs, "direction_views", return_value=[]):
            async with app.run_test(size=SIZE) as pilot:
                await self.started(app, pilot)
                await self.to_directions(app, pilot)
                ol = app.screen_stack[0].query_one("#st-list")
                ol.highlighted = None
                app.refresh_bindings()
                self.assertTrue(self.shown(app, "request_directions"))
                await pilot.press("D")
                await self.settled(app, pilot)
        self.assertEqual(self.deliver.typed, [">d"])

    async def test_a_change_during_readiness_types_nothing_from_the_row(self):
        app = self.make_app()
        self.deliver.during_readiness = self.rename_on_disk()
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            await self.to_directions(app, pilot)
            drawn = app._dir_revs["alpha"]
            self.select_row(app, "dir:alpha")
            await pilot.press("D")
            await self.settled(app, pilot)
            self.assertEqual(self.deliver.lines, [">d alpha"], "the fast check passed")
            self.assertEqual(self.deliver.typed, [], "the precheck refused")
            self.assertIsInstance(app.screen, actions.ResultDialog)
            self.assertIn(f"result: {actions.STALE_TARGET_CODE}", app.screen.body_text())
            self.assertTrue(self.toast_with("alpha changed since the row was drawn — "
                                            "press D again"))
            self.assertGreater(app._dir_revs["alpha"], drawn, "the ordered reload drew it")
            await pilot.press("escape")
            await pilot.pause()
            # Positive control: nothing changes now, so the same key types.
            self.deliver.during_readiness = None
            self.select_row(app, "dir:alpha")
            await pilot.press("D")
            await self.settled(app, pilot)
        self.assertEqual(self.deliver.typed, [">d alpha"])

    async def test_a_change_during_readiness_types_nothing_from_details(self):
        app = self.make_app()
        self.deliver.during_readiness = self.rename_on_disk()
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            first = await self.open_direction(app, pilot, "alpha")
            await pilot.press("D")
            await self.settled(app, pilot)
            self.assertEqual(self.deliver.typed, [])
            self.assertIsInstance(app.screen, actions.ResultDialog)
            await pilot.press("escape")
            await pilot.pause()
            screen = app.screen
            self.assertIsInstance(screen, appmod.DirectionDetailScreen)
            self.assertIsNot(screen, first, "replaced")
            self.assertEqual(screen.direction_rev, app.store.directions["alpha"].rev,
                             "from the applied store")
            self.assertIn("Renamed meanwhile", str(screen.query_one("#dd-title").content))
            self.assertTrue(self.toast_with("details refreshed; press D again"))

    async def test_a_store_damaged_during_readiness_types_nothing(self):
        app = self.make_app()

        async def damage():
            ta._damage(self.store_dir)

        self.deliver.during_readiness = damage
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            first = await self.open_direction(app, pilot, "alpha")
            await pilot.press("D")
            await self.settled(app, pilot)
            self.assertEqual(self.deliver.typed, [])
            self.assertIsInstance(app.screen, actions.ResultDialog)
            self.assertIn("detail: store_unreadable:", app.screen.body_text())
            self.assertTrue(app.todo_error, "the ordered reload saw the damage")
            await pilot.press("escape")
            await pilot.pause()
            self.assertIs(app.screen, first, "not replaced from the cached store")
            self.assertTrue(self.toast_with("the store could not be read"))
            self.assertFalse(app._request_inflight)

    async def test_a_transient_read_failure_says_try_again_not_restore(self):
        """A reload that RAISED (no store problem diagnosed) is not a damaged
        store: the hint is a retry, and Restore stays out of it."""
        app = self.make_app()
        patcher = mock.patch.object(model, "load_snapshot",
                                    side_effect=RuntimeError("read failed"))

        async def flaky():
            patcher.start()

        self.deliver.during_readiness = flaky
        try:
            async with app.run_test(size=SIZE) as pilot:
                await self.started(app, pilot)
                first = await self.open_direction(app, pilot, "alpha")
                await pilot.press("D")
                await self.settled(app, pilot)
                patcher.stop()
                self.assertEqual(self.deliver.typed, [])
                self.assertIsInstance(app.screen, actions.ResultDialog)
                self.assertIn("precheck_error", app.screen.body_text())
                await pilot.press("escape")
                await pilot.pause()
                self.assertIs(app.screen, first, "not replaced from the cached store")
                self.assertEqual(app.todo_error, "")
                self.assertTrue(self.toast_with(
                    "alpha: the store could not be re-read just now — nothing sent; "
                    "press D to try again"))
                self.assertFalse(self.toast_with("restore"))
                self.assertFalse(app._request_inflight)
        finally:
            mock.patch.stopall()

    async def test_the_fast_check_refuses_details_opened_before_a_poll(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            first = await self.open_direction(app, pilot, "alpha")
            ta.base.direction_set(self.root, "alpha", "--title", "Polled meanwhile")
            await app._poll_store()
            await pilot.press("D")
            await self.until(pilot, lambda: app.screen is not first, "replaced")
            await app.workers.wait_for_complete()
            await pilot.pause()
            self.assertEqual(self.deliver.lines, [], "never reached the delivery")
            self.assertEqual(app.screen.direction_rev, app.store.directions["alpha"].rev)
            self.assertFalse(app._request_inflight)

    async def test_a_name_too_long_to_type_is_handed_over_to_type_by_hand(self):
        slug = "s" * 513
        num = ta.base._added(self.writer("add", "--kind", "task", "--title", "Long",
                                         "--ref", "t77", "--group", "now"))
        ta.base.assign(self.root, slug, num)
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            await self.to_directions(app, pilot)
            self.select_row(app, f"dir:{slug}")
            self.assertTrue(self.shown(app, "request_directions"))
            await pilot.press("D")
            await pilot.pause()
            dialog = app.screen
            self.assertIsInstance(dialog, actions.ManualRequestDialog)
            self.assertEqual(dialog.line, f">d {slug}")
            self.assertGreater(len(dialog.line), delivery.REQUEST_MAX_CHARS)
            self.assertIn(f"the request is {len(dialog.line)} characters, and the TUI "
                          f"types at most {delivery.REQUEST_MAX_CHARS}", dialog.explanation)
            self.assertEqual(reqs.build_request(reqs.REQUESTS_BY_ACTION["request_directions"],
                                                direction=slug), "",
                             "the delivery's limit is kept")
            await pilot.click("#mr-close")
            await pilot.pause()
        self.assertEqual(self.deliver.lines, [], "nothing typed")

    async def test_the_manual_dialog_keeps_its_buttons_in_a_short_pane(self):
        """At the documented pane sizes Copy and Close are painted (docked;
        the long line scrolls in what is left), the fixed warning is painted
        in full, and Copy hands over the EXACT line."""
        slug = "s" * 513
        num = ta.base._added(self.writer("add", "--kind", "task", "--title", "Long",
                                         "--ref", "t77", "--group", "now"))
        ta.base.assign(self.root, slug, num)
        for size in ((80, 16), (80, 20), (30, 16)):
            with self.subTest(size=size):
                app = self.make_app()
                copied = []
                with mock.patch.object(actions, "copy_to_system_clipboard",
                                       side_effect=lambda _app, text: copied.append(text)):
                    async with app.run_test(size=size) as pilot:
                        await self.started(app, pilot)
                        await self.to_directions(app, pilot)
                        self.select_row(app, f"dir:{slug}")
                        await pilot.press("D")
                        await pilot.pause()
                        await pilot.pause()
                        screen = app.screen
                        self.assertIsInstance(screen, actions.ManualRequestDialog)
                        region = screen.region
                        for bid in ("#mr-copy", "#mr-close"):
                            button = screen.query_one(bid)
                            r = button.region
                            self.assertTrue(r.height > 0 and region.contains_region(r),
                                            (size, bid))
                            widget, _ = screen.get_widget_at(r.x + r.width // 2,
                                                             r.y + r.height // 2)
                            self.assertIs(widget, button, (size, bid))
                        warning = screen.query_one("#mr-warning")
                        wr = warning.region
                        self.assertEqual(wr.height, len(screen.MANUAL_WARNING), size)
                        for y in range(wr.y, wr.y + wr.height):
                            widget, _ = screen.get_widget_at(wr.x, y)
                            self.assertIs(widget, warning, (size, y))
                        painted = ["".join(s.text for s in warning.render_line(i)).strip()
                                   for i in range(wr.height)]
                        self.assertEqual(painted, list(screen.MANUAL_WARNING), size)
                        title = screen.query_one("#mr-title")
                        self.assertEqual(title.region.height, 1, size)
                        self.assertTrue("".join(s.text for s in title.render_line(0))
                                        .rstrip().endswith("…"), size)
                        await pilot.click("#mr-copy")
                        await pilot.pause()
                        self.assertEqual(copied, [f">d {slug}"], size)
                        self.assertIs(app.screen, screen, "Copy keeps the dialog")
                        await pilot.click("#mr-close")
                        await pilot.pause()
                        self.assertNotIsInstance(app.screen, actions.ManualRequestDialog)
                self.assertEqual(self.deliver.lines, [], "nothing typed")

    async def test_two_reloads_apply_in_read_order(self):
        """The ordering rule: a slow read that started first can never be
        applied over a newer one (the reload lock serializes read+apply)."""
        import threading
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            applied = []
            real_apply = app._apply

            def record(snap):
                if snap.store is not None:
                    applied.append(snap.store.directions["alpha"].rev)
                real_apply(snap)

            app._apply = record
            gate = threading.Event()
            real_load = model.load_snapshot
            blocked = []

            def slow_first(store_dir, prev=None):
                snap = real_load(store_dir, prev)
                if not blocked:
                    blocked.append(True)
                    gate.wait(30)
                return snap

            ta.base.direction_set(self.root, "alpha", "--title", "Rev one")
            with mock.patch.object(model, "load_snapshot", side_effect=slow_first):
                first = asyncio.ensure_future(app._poll_store())     # reads rev one
                await pilot.pause(0.2)
                ta.base.direction_set(self.root, "alpha", "--title", "Rev two")
                second = asyncio.ensure_future(app._reload_now())    # reads rev two
                await pilot.pause(0.2)
                gate.set()
                await first
                usable = await second
            self.assertTrue(usable)
            self.assertEqual(applied, sorted(applied), "never a regression")
            self.assertEqual(len(applied), 2)
            self.assertEqual(app.store.directions["alpha"].title, "Rev two")


# -- the ask dialog -----------------------------------------------------------------------

class AskTests(_ReqCase):
    async def open_ask(self, app, pilot, num):
        self.select(app, num)
        await pilot.press("a")
        await self.until(pilot, lambda: isinstance(app.screen, actions.AskAgentDialog),
                         "ask dialog")
        return app.screen

    async def test_a_question_is_sent_as_q(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            num = self.ids["question"]
            dlg = await self.open_ask(app, pilot, num)
            dlg.query_one("#aq-text").value = "why   is it waiting?"
            await pilot.click("#aq-ask")
            await self.until(pilot, lambda: self.deliver.lines, "sent")
        self.assertEqual(self.deliver.lines, [f">q c{num} why is it waiting?"])

    async def test_unsafe_text_is_refused_in_the_dialog(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            dlg = await self.open_ask(app, pilot, self.ids["question"])
            for bad, why in (("look at @tests/x", "@mention"), ("", "Type a question"),
                             ("tab\there", "one plain line")):
                with self.subTest(repr(bad)):
                    # Enter in the input (on_input_submitted): back-to-back clicks
                    # on one button read as a double press.
                    box = dlg.query_one("#aq-text")
                    box.value = bad
                    box.focus()
                    await pilot.press("enter")
                    await pilot.pause()
                    self.assertIs(app.screen, dlg, "the dialog stays open")
                    notice = dlg.query_one("#aq-notice")
                    self.assertIn(why, str(notice.content))
                    self.assertNotIn("hidden", notice.classes)
            await pilot.press("escape")
            await pilot.pause()
        self.assertEqual(self.deliver.lines, [])

    async def test_the_callback_re_resolves_the_item(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            num = self.ids["question"]
            dlg = await self.open_ask(app, pilot, num)
            # The item is dismissed while the dialog is open.
            self.writer("dismiss", f"c{num}", "--outcome", "user: gone")
            await app._poll_store()
            app.store.items.pop(num, None)
            dlg.query_one("#aq-text").value = "still there?"
            await pilot.click("#aq-ask")
            await self.until(pilot, lambda: self.toast_with("changed while the dialog was open"),
                             "refusal")
        self.assertEqual(self.deliver.lines, [])

    async def test_the_dialog_fits_a_short_pane(self):
        for rows in (10, 12, 16):
            with self.subTest(rows=rows):
                self.deliver = None
                app = self.make_app()
                async with app.run_test(size=(60, rows)) as pilot:
                    await self.started(app, pilot)
                    dlg = await self.open_ask(app, pilot, self.ids["question"])
                    await pilot.pause()
                    for sel in ("#aq-text", "#aq-ask", "#aq-cancel"):
                        region = dlg.query_one(sel).region
                        self.assertGreater(region.height, 0, sel)
                        self.assertLessEqual(region.bottom, rows, sel)
                    dlg.query_one("#aq-text").value = "fits?"
                    await pilot.click("#aq-ask")
                    await self.until(pilot, lambda: self.deliver.lines, "sent")


# -- saved shortcuts after the default-key move (t2391) ---------------------------------

class SavedShortcutTests(_ReqCase):
    """t2391 gave `n` to What now and moved Pick advice to `N`. A saved shortcut
    onto one of those keys must keep its key (`_settle_displaced_defaults`): the
    displaced default takes the saver's freed default key, or goes unbound with
    a notice naming its typed code. Real key presses, through the delivery stub;
    the overrides are what the registry would load from userconfig.yaml."""

    def make_app_with(self, overrides: dict):
        import keybinding_registry
        # The switcher registers its "shared" binding at import; a module that
        # ran earlier in this process may have cleared the registry
        # (`_reset_for_tests`), and without that registration a `shared`
        # override is never applied. Re-establish it, as the import does.
        from tui_switcher import TuiSwitcherMixin
        keybinding_registry.register_app_bindings("shared", TuiSwitcherMixin.SWITCHER_BINDINGS)
        patcher = mock.patch.object(keybinding_registry, "load_user_overrides",
                                    return_value=overrides)
        patcher.start()
        self.addCleanup(patcher.stop)
        return self.make_app()

    def actions_on(self, app, key: str) -> list:
        return [b.action for b in app._bindings.key_to_bindings.get(key, [])]

    async def press_sends(self, app, pilot, key: str, line: str):
        before = len(self.deliver.lines)
        await pilot.press(key)
        await self.until(pilot, lambda: len(self.deliver.lines) > before, f"{key} sent")
        await self.until(pilot, lambda: not app._request_inflight, "settled")
        self.assertEqual(self.deliver.lines[-1], line, key)

    async def test_no_override_the_new_defaults(self):
        app = self.make_app_with({})
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            self.assertEqual(app._displaced, {})
            await self.press_sends(app, pilot, "n", ">n")
            await self.press_sends(app, pilot, "N", ">p")
            await self.press_sends(app, pilot, "i", ">i")

    async def test_a_shortcut_saved_on_i_keeps_its_key(self):
        app = self.make_app_with({"sitrep_tui": {"toggle_situation": "i"}})
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            self.assertEqual(self.actions_on(app, "i"), ["toggle_situation"])
            moved = app.key_for("request_priorities")
            self.assertEqual(app._displaced, {"request_priorities": moved})
            self.assertNotEqual(moved, "i")
            shown = app._show_situation
            await pilot.press("i")
            await pilot.pause()
            self.assertEqual(app._show_situation, not shown)
            await self.press_sends(app, pilot, moved, ">i")

    async def test_saved_pick_advice_on_n_swaps(self):
        app = self.make_app_with({"sitrep_tui": {"request_pick_advice": "n"}})
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            self.assertEqual(self.actions_on(app, "n"), ["request_pick_advice"])
            self.assertEqual(self.actions_on(app, "N"), ["request_what_now"])
            self.assertEqual(app.key_for("request_what_now"), "N")
            await self.press_sends(app, pilot, "n", ">p")
            await self.press_sends(app, pilot, "N", ">n")
            app.refresh_bindings()
            await pilot.pause()
            self.assertEqual(app.screen.active_bindings["N"].binding.action,
                             "request_what_now", "the footer names the moved key")

    async def test_no_free_key_leaves_what_now_unbound(self):
        app = self.make_app_with({"sitrep_tui": {"request_pick_advice": "n",
                                                 "toggle_situation": "N"}})
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            self.assertEqual(app._displaced, {"request_what_now": ""})
            self.assertEqual(app.key_for("request_what_now"), "")
            self.assertTrue(self.toast_with("Type >n in the sitrep agent"), self.toasts)
            # Both saved bindings fire.
            await self.press_sends(app, pilot, "n", ">p")
            shown = app._show_situation
            await pilot.press("N")
            await pilot.pause()
            self.assertEqual(app._show_situation, not shown, "N toggles the situation")
            self.assertEqual(self.deliver.lines, [">p"], "N sent nothing")

    async def test_shared_switcher_on_N_moves_pick_advice_to_j(self):
        app = self.make_app_with({"shared": {"tui_switcher": "N"}})
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            self.assertEqual(self.actions_on(app, "N"), ["tui_switcher"])
            self.assertEqual(self.actions_on(app, "j"), ["request_pick_advice"])
            self.assertEqual(app.key_for("request_pick_advice"), "j")
            await self.press_sends(app, pilot, "j", ">p")
            await self.press_sends(app, pilot, "n", ">n")

    async def test_shared_switcher_on_n_moves_what_now_to_j(self):
        app = self.make_app_with({"shared": {"tui_switcher": "n"}})
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            self.assertEqual(self.actions_on(app, "n"), ["tui_switcher"])
            self.assertEqual(self.actions_on(app, "j"), ["request_what_now"])
            await self.press_sends(app, pilot, "j", ">n")
            await self.press_sends(app, pilot, "N", ">p")

    async def test_an_unmoved_default_is_left_as_the_mixin_built_it(self):
        """Regression (review of t2391): `r` (Refresh) never moved, so a saved
        `shared.tui_switcher: r` is not settled -- Refresh keeps its key and
        stays bound, exactly as before t2391; only the moved defaults are."""
        app = self.make_app_with({"shared": {"tui_switcher": "r"},
                                  "sitrep_tui": {"toggle_situation": "j"}})
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            self.assertEqual(app._displaced, {})
            self.assertEqual(self.actions_on(app, "r")[0], "harvest_refresh")
            self.assertEqual(app.key_for("harvest_refresh"), "r")
            self.assertFalse(self.toast_with("taken by your saved shortcut"), self.toasts)

    async def test_control_override_equal_to_the_default(self):
        app = self.make_app_with({"sitrep_tui": {"request_what_now": "n",
                                                 "request_pick_advice": "N"}})
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            self.assertEqual(app._displaced, {})
            await self.press_sends(app, pilot, "n", ">n")
            await self.press_sends(app, pilot, "N", ">p")


if __name__ == "__main__":
    unittest.main(verbosity=1)
