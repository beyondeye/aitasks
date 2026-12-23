#!/usr/bin/env python3
"""The sitrep TUI's frozen-source review key (t2416_3).

On an item's details that show a ``Frozen`` line (t2350), ``v`` types
``>a <record id>`` into the sitrep agent through ``AGENT_REQUESTS`` and the
guarded delivery. Pinned here:

* where the key is shown (details with a source, a verifier, a running agent;
  never the main list);
* one source sends it, several open a real picker, Cancel sends nothing;
* the screen's Frozen lines are only what the user CHOSE FROM -- the one
  authority is the delivery's precheck: a fresh store read (the item's rev as
  the details show it) and the verifier (the chosen record at its instance).
  A source removed while the picker covers the details, an item rewritten
  during readiness, a re-frozen record: nothing typed (``deliver.typed``;
  ``deliver.lines`` records every attempt BEFORE its precheck);
* a valid choice is typed even while the resume scan is still running;
* a missing / busy agent keeps the existing result panel;
* a saved shortcut on `v` (app, shared or Item details scope) keeps its key,
  and a details-only override never moves `n` / `N`.

The ``deliver`` seam is ``FakeDeliver`` (it awaits the precheck as the real
delivery does); the frozen scan and the verifier are stubs over a mutable
"registry" set. The real verifier is pinned in tests/test_frozen_sitrep.py,
the real delivery's refusal in tests/test_sitrep_request_delivery.py.

Run: ~/.aitask/venv/bin/python -m pytest tests/test_sitrep_tui_frozen_review.py -q
"""

from __future__ import annotations

import asyncio
import threading
import unittest
from unittest import mock

import test_sitrep_tui_requests as tr  # noqa: E402  (helpers only, never a test class)
from test_sitrep_tui_frozen_source import Scan  # noqa: E402

import frozen_sitrep as fs  # noqa: E402
from monitor import agent_request_delivery as delivery  # noqa: E402
from textual.app import App  # noqa: E402
from textual.widgets import OptionList  # noqa: E402
from sitrep_tui import sitrep_tui_actions as actions  # noqa: E402
from sitrep_tui import sitrep_tui_app as appmod  # noqa: E402

setUpModule = tr.setUpModule          # noqa: N816 - the shared fixture template
tearDownModule = tr.tearDownModule    # noqa: N816

SIZE = tr.SIZE
RID_A, RID_B = "0123abcd", "89abcdef"
STALE = f"{delivery.REFUSED}:{delivery.R_STALE_TARGET}"


def src(rid: str = RID_A, window: str = "agent-pick-7", pane: str = "%5",
        pid: int = 4242) -> fs.FrozenSource:
    return fs.FrozenSource(rid, window, "2337", "2026-11-22 10:00", "triage",
                           fs.FrozenSitrepState(fs.TRIAGE_OPEN, instance=(rid, pane, pid)))


class Verify:
    """The ``frozen_verify`` seam over a mutable set of live (record, instance)
    pairs -- the stand-in for the frozen registry. Records every call."""

    def __init__(self, *sources):
        self.live = {(s.record_id, s.state.instance) for s in sources}
        self.calls: list = []
        self.answer: "str | None" = None      # forced reason, when set

    def __call__(self, store_dir, num, rid, instance):
        self.calls.append((store_dir, num, rid, tuple(instance)))
        if self.answer is not None:
            return self.answer
        return "" if (rid, tuple(instance)) in self.live else fs.VERIFY_GONE


class _ReviewCase(tr._ReqCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(actions, "FROZEN_RESCAN_INTERVAL", 3600.0)
        patcher.start()
        self.addCleanup(patcher.stop)

    def review_app(self, sources, verify=True, deliver=None, probe=tr.RUNNING, **kw):
        num = self.ids["question"]
        self.scan = kw.pop("scan", None) or Scan({num: tuple(sources)})
        self.verify = Verify(*sources) if verify is True else verify
        return self.make_app(deliver=deliver, probe=probe, frozen_scan=self.scan,
                             frozen_verify=self.verify, **kw)

    async def details_with_sources(self, app, pilot, n: int = 1):
        await self.started(app, pilot)
        screen = await self.open_details(app, pilot, self.ids["question"])
        await self.until(pilot, lambda: len(screen.frozen_sources) == n, "frozen lines")
        await pilot.pause()
        return screen

    async def finished(self, app, pilot):
        await self.until(pilot, lambda: self.deliver.lines, "an attempt")
        await self.until(pilot, lambda: not app._request_inflight, "settled")
        await pilot.pause()


class WhereShownTests(_ReviewCase):
    async def test_shown_on_details_with_a_source(self):
        app = self.review_app([src()])
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            self.select(app, self.ids["question"])
            self.assertFalse(self.shown(app, "request_frozen_review"), "never the main list")
            await self.details_with_sources(app, pilot)
            self.assertTrue(self.shown(app, "request_frozen_review"))
            app.refresh_bindings()
            await pilot.pause()
            self.assertEqual(app.screen.active_bindings["v"].binding.action,
                             "request_frozen_review", "the details footer names v")

    async def test_hidden_cases(self):
        q = self.ids["question"]
        cases = {
            "no source": dict(sources=[], scan=Scan({})),
            "no verifier": dict(sources=[src()], verify=None),
            "agent not running": dict(sources=[src()], probe=(True, None, "%2")),
        }
        for name, kw in cases.items():
            with self.subTest(name):
                sources = kw.pop("sources")
                app = self.review_app(sources, **kw)
                async with app.run_test(size=SIZE) as pilot:
                    want = "absent" if name == "agent not running" else "running"
                    await self.until(pilot, lambda: app.agent_state == want, want)
                    await self.open_details(app, pilot, q)
                    await self.until(pilot, lambda: app.screen.wants_frozen_sources
                                     and self.scan.calls >= 1, "scanned")
                    await self.until(pilot, lambda: not app._frozen_busy, "scan done")
                    await pilot.pause()
                    self.assertFalse(self.shown(app, "request_frozen_review"))
                    await pilot.press("v")
                    await pilot.pause()
                    self.assertEqual(self.deliver.lines, [])

    async def test_an_unlinked_question_shows_no_key(self):
        """A source linked to ANOTHER item is not this item's."""
        other = self.ids["triage"]
        app = self.review_app([], scan=Scan({other: (src(),)}))
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            screen = await self.open_details(app, pilot, self.ids["question"])
            await self.until(pilot, lambda: self.scan.calls >= 1 and not app._frozen_busy,
                             "scanned")
            await pilot.pause()
            self.assertEqual(screen.frozen_sources, ())
            self.assertFalse(self.shown(app, "request_frozen_review"))


class SendTests(_ReviewCase):
    async def test_one_source_types_its_record_id(self):
        app = self.review_app([src()])
        async with app.run_test(size=SIZE) as pilot:
            await self.details_with_sources(app, pilot)
            await pilot.press("v")
            await self.finished(app, pilot)
            self.assertTrue(self.toast_with("Sent to the sitrep agent"))
        self.assertEqual(self.deliver.submitted, [f">a {RID_A}"])
        call = (self.store_dir, self.ids["question"], RID_A, (RID_A, "%5", 4242))
        self.assertEqual(self.verify.calls, [call, call], "before the paste and the Enter")

    async def test_a_source_dropped_after_the_paste_is_never_submitted(self):
        """The enter_check (review): the line is typed, then the record goes
        before the Enter -- typed, NOT submitted, a warning panel, a rescan."""
        app = self.review_app([src()])

        async def drop():
            self.verify.live.clear()

        self.deliver.during_submit = drop
        async with app.run_test(size=SIZE) as pilot:
            await self.details_with_sources(app, pilot)
            calls = self.scan.calls
            await pilot.press("v")
            await self.finished(app, pilot)
            await self.until(pilot, lambda: isinstance(app.screen, actions.ResultDialog),
                             "result panel")
            body = app.screen.body_text()
            self.assertIn(f"result: {delivery.TYPED_STALE}", body)
            self.assertIn(fs.VERIFY_GONE, body)
            self.assertGreater(self.scan.calls, calls, "a rescan was requested")
            self.assertTrue(self.toast_with("NOT submitted"), self.toasts)
        self.assertEqual(self.deliver.typed, [f">a {RID_A}"])
        self.assertEqual(self.deliver.submitted, [])

    async def test_several_sources_open_the_picker(self):
        app = self.review_app([src(RID_A, "agent-a"), src(RID_B, "agent-b")])
        async with app.run_test(size=SIZE) as pilot:
            await self.details_with_sources(app, pilot, 2)
            await pilot.press("v")
            await self.until(pilot, lambda: isinstance(app.screen, actions.FrozenSourceDialog),
                             "picker")
            self.assertEqual(self.deliver.lines, [], "nothing before the choice")
            await pilot.press("down", "enter")
            await self.finished(app, pilot)
        self.assertEqual(self.deliver.typed, [f">a {RID_B}"])

    async def test_cancel_sends_nothing(self):
        app = self.review_app([src(RID_A, "agent-a"), src(RID_B, "agent-b")])
        async with app.run_test(size=SIZE) as pilot:
            screen = await self.details_with_sources(app, pilot, 2)
            await pilot.press("v")
            await self.until(pilot, lambda: isinstance(app.screen, actions.FrozenSourceDialog),
                             "picker")
            await pilot.press("escape")
            await self.until(pilot, lambda: app.screen is screen, "back on the details")
            await pilot.pause()
        self.assertEqual(self.deliver.lines, [])

    async def test_a_source_removed_while_the_picker_is_open(self):
        """The details are covered (scans update only the active screen): the
        choice comes from the picker's snapshot, and the fresh verifier is
        what refuses it."""
        a, b = src(RID_A, "agent-a"), src(RID_B, "agent-b")
        num = self.ids["question"]
        scan = Scan({num: (a, b)}, {num: (a,)})
        app = self.review_app([a, b], scan=scan)
        async with app.run_test(size=SIZE) as pilot:
            await self.details_with_sources(app, pilot, 2)
            await pilot.press("v")
            await self.until(pilot, lambda: isinstance(app.screen, actions.FrozenSourceDialog),
                             "picker")
            self.verify.live.discard((RID_B, b.state.instance))   # dropped meanwhile
            await pilot.press("down", "enter")
            await self.finished(app, pilot)
            await self.until(pilot, lambda: isinstance(app.screen, actions.ResultDialog),
                             "result panel")
            self.assertIn(STALE, app.screen.body_text())
            self.assertIn(fs.VERIFY_GONE, app.screen.body_text())
        self.assertEqual(self.deliver.lines, [f">a {RID_B}"], "attempted")
        self.assertEqual(self.deliver.typed, [], "never typed")

    async def test_a_valid_choice_is_typed_while_the_resume_scan_is_gated(self):
        a, b = src(RID_A, "agent-a"), src(RID_B, "agent-b")
        num = self.ids["question"]
        scan = Scan({num: (a, b)})
        gate = threading.Event()
        scan.gates = [None, gate]                  # the resume scan waits
        app = self.review_app([a, b], scan=scan)
        try:
            async with app.run_test(size=SIZE) as pilot:
                screen = await self.details_with_sources(app, pilot, 2)
                await pilot.press("v")
                await self.until(pilot,
                                 lambda: isinstance(app.screen, actions.FrozenSourceDialog),
                                 "picker")
                await pilot.press("enter")
                await self.until(pilot, lambda: app.screen is screen, "resumed")
                self.assertEqual(screen.frozen_sources, (), "resume cleared the lines")
                await self.finished(app, pilot)
                self.assertFalse(gate.is_set())
                self.assertEqual(self.deliver.typed, [f">a {RID_A}"])
                gate.set()
                await self.until(pilot, lambda: len(screen.frozen_sources) == 2,
                                 "the lines are back")
        finally:
            gate.set()

    async def test_an_item_rewritten_during_readiness_types_nothing(self):
        """The record and its instance stay live: only the item's rev moved."""
        app = self.review_app([src()])
        num = self.ids["question"]

        async def rewrite():
            self.writer("set-state", f"c{num}", "open", "--outcome", "touched")

        self.deliver.during_readiness = rewrite
        async with app.run_test(size=SIZE) as pilot:
            screen = await self.details_with_sources(app, pilot)
            await pilot.press("v")
            await self.finished(app, pilot)
            await self.until(pilot, lambda: isinstance(app.screen, actions.ResultDialog),
                             "result panel")
            self.assertIn("item_rev_moved:", app.screen.body_text())
            await pilot.press("escape")
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod.ItemDetailScreen)
            self.assertIsNot(app.screen, screen, "the details were replaced")
        self.assertEqual(self.deliver.typed, [])
        self.assertEqual(self.verify.calls, [], "the rev check refuses first")

    async def test_a_re_frozen_record_types_nothing_and_rescans(self):
        app = self.review_app([src()])
        async with app.run_test(size=SIZE) as pilot:
            screen = await self.details_with_sources(app, pilot)
            calls = self.scan.calls
            self.verify.answer = fs.VERIFY_INSTANCE
            await pilot.press("v")
            await self.finished(app, pilot)
            await self.until(pilot, lambda: isinstance(app.screen, actions.ResultDialog),
                             "result panel")
            self.assertIn(fs.VERIFY_INSTANCE, app.screen.body_text())
            self.assertGreater(self.scan.calls, calls, "a rescan was requested")
            await pilot.press("escape")
            await pilot.pause()
            self.assertIs(app.screen, screen)
        self.assertEqual(self.deliver.typed, [])

    async def test_a_moved_rev_before_the_press_sends_nothing(self):
        app = self.review_app([src()])
        num = self.ids["question"]
        async with app.run_test(size=SIZE) as pilot:
            await self.details_with_sources(app, pilot)
            self.writer("set-state", f"c{num}", "open", "--outcome", "touched")
            await app._poll_store()
            await pilot.press("v")
            await self.until(pilot, lambda: self.toast_with("changed since these details"),
                             "freshness toast")
        self.assertEqual(self.deliver.lines, [])

    async def test_missing_or_busy_agent_opens_the_result_panel(self):
        for code in (f"{delivery.REFUSED}:{delivery.R_NO_AGENT}",
                     f"{delivery.REFUSED}:not_ready:working"):
            with self.subTest(code=code):
                self.toasts.clear()
                app = self.review_app([src()], deliver=tr.FakeDeliver(code))
                async with app.run_test(size=SIZE) as pilot:
                    await self.details_with_sources(app, pilot)
                    await pilot.press("v")
                    await self.until(pilot,
                                     lambda: isinstance(app.screen, actions.ResultDialog),
                                     "result panel")
                    self.assertIn(f"result: {code}", app.screen.body_text())
                    self.assertFalse(self.toast_with("Sent to the sitrep agent"))

    async def test_ask_still_sends_q_beside_a_frozen_line(self):
        app = self.review_app([src()])
        num = self.ids["question"]
        async with app.run_test(size=SIZE) as pilot:
            await self.details_with_sources(app, pilot)
            await pilot.press("a")
            await self.until(pilot, lambda: isinstance(app.screen, actions.AskAgentDialog),
                             "ask dialog")
            await pilot.press(*"why", "enter")
            await self.finished(app, pilot)
        self.assertEqual(self.deliver.typed, [f">q c{num} why"])


class SavedShortcutTests(_ReviewCase):
    """`v` is a default introduced after users could save shortcuts: a saved
    shortcut on `v` keeps its key (``CHANGED_DEFAULT_ACTIONS``), in the app,
    shared and Item details scopes; the details scope settles ONLY the
    details-only review key (``DETAIL_ONLY_ACTIONS``)."""

    def with_overrides(self, overrides: dict):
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

    def actions_on(self, app, key: str) -> list:
        return [b.action for b in app._bindings.key_to_bindings.get(key, [])]

    async def press_reviews(self, app, pilot, key: str):
        await pilot.press(key)
        await self.finished(app, pilot)
        self.assertEqual(self.deliver.typed[-1], f">a {RID_A}", key)

    async def test_no_override(self):
        self.with_overrides({})
        app = self.review_app([src()])
        async with app.run_test(size=SIZE) as pilot:
            await self.details_with_sources(app, pilot)
            self.assertEqual(app._displaced, {})
            await self.press_reviews(app, pilot, "v")

    async def test_saved_ask_on_v_moves_review_to_a(self):
        self.with_overrides({"sitrep_tui": {"request_ask": "v"}})
        app = self.review_app([src()])
        async with app.run_test(size=SIZE) as pilot:
            await self.details_with_sources(app, pilot)
            self.assertEqual(app._displaced, {"request_frozen_review": "a"})
            self.assertEqual(app.key_for("request_frozen_review"), "a")
            app.refresh_bindings()
            await pilot.pause()
            self.assertEqual(app.screen.active_bindings["a"].binding.action,
                             "request_frozen_review", "the footer names the moved key")
            await pilot.press("v")
            await self.until(pilot, lambda: isinstance(app.screen, actions.AskAgentDialog),
                             "v asks")
            await pilot.press("escape")
            await pilot.pause()
            await self.press_reviews(app, pilot, "a")

    async def test_shared_switcher_on_v_moves_review_to_j(self):
        self.with_overrides({"shared": {"tui_switcher": "v"}})
        app = self.review_app([src()])
        async with app.run_test(size=SIZE) as pilot:
            await self.details_with_sources(app, pilot)
            self.assertEqual(self.actions_on(app, "v"), ["tui_switcher"])
            self.assertEqual(app._displaced, {"request_frozen_review": "j"})
            await self.press_reviews(app, pilot, "j")

    async def test_details_close_on_v_moves_review_to_escape(self):
        self.with_overrides({"sitrep_tui.detail": {"close": "v"}})
        app = self.review_app([src()])
        async with app.run_test(size=SIZE) as pilot:
            screen = await self.details_with_sources(app, pilot)
            self.assertEqual(app._displaced, {"request_frozen_review": "escape"})
            self.assertEqual(app.key_for("request_frozen_review"), "escape")
            await self.press_reviews(app, pilot, "escape")
            self.assertIs(app.screen, screen, "escape reviewed, it did not close")
            await pilot.press("v")
            await pilot.pause()
            self.assertIsNot(app.screen, screen, "v closes the details")
            self.assertEqual(len(self.deliver.lines), 1)

    async def test_no_free_key_leaves_review_unbound(self):
        self.with_overrides({"sitrep_tui": {"request_ask": "v", "toggle_situation": "a"}})
        app = self.review_app([src()])
        async with app.run_test(size=SIZE) as pilot:
            await self.details_with_sources(app, pilot)
            self.assertEqual(app._displaced, {"request_frozen_review": ""})
            self.assertEqual(app.key_for("request_frozen_review"), "")
            self.assertTrue(self.toast_with("Type >a in the sitrep agent"), self.toasts)
            self.assertNotIn("request_frozen_review",
                             [b.action for bs in app._bindings.key_to_bindings.values()
                              for b in bs])
        self.assertEqual(self.deliver.lines, [])

    async def test_a_fallback_held_by_an_unchanged_details_key_is_unbound(self):
        """Regression (review): a saved `open_item: v` frees `enter` in the
        app's map, but on the details `enter` is the screen's own Open (a
        priority binding, unchanged default). Review must not move there --
        it would show as Open and never fire -- so it is unbound."""
        self.with_overrides({"sitrep_tui": {"open_item": "v"}})
        app = self.review_app([src()])
        async with app.run_test(size=SIZE) as pilot:
            screen = await self.details_with_sources(app, pilot)
            self.assertEqual(app._displaced, {"request_frozen_review": ""})
            self.assertEqual(app.key_for("request_frozen_review"), "")
            self.assertTrue(self.toast_with("Type >a in the sitrep agent"), self.toasts)
            app.refresh_bindings()
            await pilot.pause()
            self.assertNotIn("request_frozen_review",
                             [b.binding.action for b in app.screen.active_bindings.values()])
            for key in ("enter", "v"):
                if app.screen is not screen:
                    break
                await pilot.press(key)
                await pilot.pause()
        self.assertEqual(self.deliver.lines, [], "no key sends a review")

    async def test_details_open_on_v_leaves_review_unbound(self):
        """The details' own Open leaves `enter`, but the app's Details key still
        holds it: no free key, so review is unbound with a notice."""
        self.with_overrides({"sitrep_tui.detail": {"open_link": "v"}})
        app = self.review_app([src()])
        async with app.run_test(size=SIZE) as pilot:
            await self.details_with_sources(app, pilot)
            self.assertEqual(app._displaced, {"request_frozen_review": ""})
            self.assertTrue(self.toast_with("Type >a in the sitrep agent"), self.toasts)
        self.assertEqual(self.deliver.lines, [])

    async def test_the_users_own_review_key_is_never_moved(self):
        self.with_overrides({"sitrep_tui": {"request_frozen_review": "V"},
                             "sitrep_tui.detail": {"close": "v"}})
        app = self.review_app([src()])
        async with app.run_test(size=SIZE) as pilot:
            await self.details_with_sources(app, pilot)
            self.assertEqual(app._displaced, {})
            await self.press_reviews(app, pilot, "V")

    # -- a frozen agent's details (`sitrep_tui.frozen`) -----------------------------

    def test_an_override_that_is_taken_is_unbound(self):
        """`escape` / `enter` are free on neither details screen."""
        for action in ("close", "open_link"):
            with self.subTest(action):
                self.with_overrides({"sitrep_tui.frozen": {action: "v"}})
                app = self.review_app([src()])
                self.assertEqual(app._displaced, {"request_frozen_review": ""})
                self.assertIn("Type >a in the sitrep agent", app._displaced_notices[0])
                self.assertEqual(self.actions_on(app, "v"), [])

    def test_the_freed_key_is_taken_when_both_screens_free_it(self):
        self.with_overrides({"sitrep_tui.frozen": {"close": "v"},
                             "sitrep_tui.detail": {"close": "v"}})
        app = self.review_app([src()])
        self.assertEqual(app._displaced, {"request_frozen_review": "escape"})
        self.assertEqual(app._displaced_notices, [])
        self.assertEqual(self.actions_on(app, "escape"), ["request_frozen_review"])

    def test_a_frozen_override_elsewhere_moves_nothing(self):
        self.with_overrides({"sitrep_tui.frozen": {"close": "n"}})
        app = self.review_app([src()])
        self.assertEqual((app._displaced, app._displaced_notices), ({}, []))
        self.assertEqual(self.actions_on(app, "v"), ["request_frozen_review"])

    async def test_a_details_close_on_v_leaves_enter_for_a_frozen_agent(self):
        """The item details keep reviewing on `escape` (above); on an agent's
        details that is Back, so a notice names the other ways and Enter works."""
        import test_sitrep_tui_frozen_tab as tft
        self.with_overrides({"sitrep_tui.detail": {"close": "v"}})
        app = self.review_app([src()], frozen_status=tft.Source(tft.agent(RID_A)))
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            self.assertTrue(self.toast_with("Press Enter on its Next row there"), self.toasts)
            app.show_frozen_agent(RID_A, open_details=True)
            await self.until(pilot, lambda: isinstance(app.screen, appmod.FrozenAgentScreen)
                             and app.frozen_fresh(), "the agent")
            await pilot.pause()
            self.assertNotIn("request_frozen_review",
                             [b.binding.action for b in app.screen.active_bindings.values()])
            await pilot.press("enter")
            await self.finished(app, pilot)
            await pilot.press("escape")
            await pilot.pause()
            self.assertNotIsInstance(app.screen, appmod.FrozenAgentScreen)
        self.assertEqual(self.deliver.submitted, [f">a {RID_A}"])

    async def test_a_details_only_override_on_n_moves_nothing(self):
        """Regression (plan review): What now / Pick advice act on the main
        list too -- a details-only shortcut on `n` must not move them."""
        self.with_overrides({"sitrep_tui.detail": {"close": "n"}})
        app = self.review_app([src()])
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            self.assertEqual(app._displaced, {})
            self.assertEqual(app.key_for("request_what_now"), "n")
            self.assertFalse(self.toast_with("taken by your saved shortcut"), self.toasts)
            for key, line in (("n", ">n"), ("N", ">p")):
                before = len(self.deliver.lines)
                await pilot.press(key)
                await self.until(pilot, lambda: len(self.deliver.lines) > before, key)
                await self.until(pilot, lambda: not app._request_inflight, "settled")
                self.assertEqual(self.deliver.lines[-1], line)
            await self.details_with_sources(app, pilot)
            await self.press_reviews(app, pilot, "v")



class _PickerApp(App):
    def __init__(self, sources):
        super().__init__()
        self.sources = sources
        self.result = "unset"

    def on_mount(self):
        self.push_screen(actions.FrozenSourceDialog("c12", self.sources), self._done)

    def _done(self, value):
        self.result = value


class PickerTests(unittest.TestCase):
    """``FrozenSourceDialog`` alone: rows, a click only selects, Esc / Cancel
    return None, and the list fits a short pane (the shared
    ``fit_picker_list``, as the trail picker)."""

    SOURCES = tuple(src(f"{i:08x}", f"agent-{i}") for i in range(1, 9))

    def _run(self, body, size=(100, 30)):
        async def go():
            app = _PickerApp(self.SOURCES)
            async with app.run_test(size=size) as pilot:
                await pilot.pause()
                await body(app, pilot)
                await pilot.pause()
            return app
        return asyncio.run(go())

    def test_rows_and_enter_return_the_highlighted_source(self):
        async def body(app, pilot):
            lst = app.screen.query_one("#fs-list", OptionList)
            self.assertEqual(lst.option_count, len(self.SOURCES))
            self.assertIn("record 00000001", str(lst.get_option_at_index(0).prompt))
            await pilot.press("down", "enter")
        self.assertIs(self._run(body).result, self.SOURCES[1])

    def test_a_click_only_selects(self):
        async def body(app, pilot):
            lst = app.screen.query_one("#fs-list", OptionList)
            await pilot.click("#fs-list", offset=(4, 3))
            await pilot.pause()
            self.assertIsInstance(app.screen, actions.FrozenSourceDialog)
            self.assertEqual(lst.highlighted, 2)
            await pilot.press("enter")
        self.assertIs(self._run(body).result, self.SOURCES[2])

    def test_escape_and_cancel_return_none(self):
        async def esc(app, pilot):
            await pilot.press("escape")
        self.assertIsNone(self._run(esc).result)

        async def cancel(app, pilot):
            await pilot.click("#fs-cancel")
        self.assertIsNone(self._run(cancel).result)

    def test_the_list_and_button_fit_a_short_pane(self):
        for height in (10, 12, 16, 30):
            with self.subTest(height=height):
                async def body(app, pilot, height=height):
                    lst = app.screen.query_one("#fs-list", OptionList)
                    button = app.screen.query_one("#fs-cancel")
                    self.assertLessEqual(lst.region.bottom, button.region.y)
                    self.assertLessEqual(button.region.bottom, height)
                    await pilot.click("#fs-cancel")
                self.assertIsNone(self._run(body, size=(80, height)).result)


if __name__ == "__main__":
    unittest.main(verbosity=1)
