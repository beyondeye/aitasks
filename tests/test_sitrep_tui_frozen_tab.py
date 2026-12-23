#!/usr/bin/env python3
"""The sitrep TUI's Frozen tab and a frozen agent's details.

What each status MEANS is pinned in tests/test_frozen_processing.py; here the
app's ``frozen_status`` seam is a fake whose answers a test sets, and pinned is
what the TUI does with them, by real key presses:

* every agent is listed and can be found, and "could not be read" never reads
  as "no agents";
* the next action, the direct keys and the labels act on their own agent and
  row, from facts checked since the view was last activated;
* a key that cannot run says why, before the press and after it;
* a target that changed is never typed, or never submitted;
* the view stays on the same agent and row across scans and opened items.

``FrozenWorkflowE2E`` runs the whole loop on real records, receipts and a real
store; only the sitrep agent is played by the test.

Run: ~/.aitask/venv/bin/python -m pytest tests/test_sitrep_tui_frozen_tab.py -q
"""

from __future__ import annotations

import dataclasses
import os
import threading
import unittest
from pathlib import Path
from unittest import mock

import test_sitrep_tui_requests as tr  # noqa: E402  (helpers only, never a test class)
import test_frozen_processing as tfp  # noqa: E402

import agent_sessions  # noqa: E402
import frozen_processing as fp  # noqa: E402
import sitrep_todo as st  # noqa: E402
from monitor import agent_request_delivery as delivery  # noqa: E402
from sitrep_tui import sitrep_tui_actions as actions  # noqa: E402
from sitrep_tui import sitrep_tui_app as appmod  # noqa: E402
from sitrep_tui import sitrep_tui_frozen as frozen  # noqa: E402

setUpModule = tr.setUpModule          # noqa: N816 - the shared fixture template
tearDownModule = tr.tearDownModule    # noqa: N816

SIZE = (150, 36)
A, B, C = "0123abcd", "89abcdef", "00ff00ff"
ABSENT = (True, None, "%2")
F = fp.Field


def agent(rid=A, window="agent-pick-7", task="42", *, instance="0" * 16, digest="d" * 64,
          next_=("review_start", ""),
          finished=fp.NO, pending=("review",), reasons=None, **kw) -> fp.AgentStatus:
    base = dict(capture=F("present"), harvest=F("certified_linked"),
                review=fp.Review("not_started"), triage=F("none"), decisions=F("none"),
                drop=F(fp.ELIGIBLE))
    base.update(kw)
    return fp.AgentStatus(
        record=fp.RecordInfo(rid, window, task, "2026-11-22T10:00:00Z", instance, digest),
        finished=fp.Finished(finished, pending if reasons is None else reasons, pending),
        next=fp.NextAction(*next_, "because of the test"), **base)


class Source:
    """The ``frozen_status`` seam. ``now`` is the truth (scans and fresh checks
    read it); ``hold`` makes scans wait, each answering what was true when it
    STARTED."""

    def __init__(self, *agents, problem=""):
        self.now = {s.record.id: s for s in agents}
        self.problem = problem
        self.tasks: dict = {}
        self.scans = self.counts = 0
        self.fresh_calls: list = []
        self.gate = threading.Event()
        self.gate.set()

    def set(self, *agents):
        self.now = {s.record.id: s for s in agents}

    def scan(self, root):
        self.scans += 1
        got = frozen.ScanResult({} if self.problem else dict(self.now), self.problem,
                                dict(self.tasks))
        self.gate.wait(20)
        return got

    def fresh(self, rid, root, store_dir):
        self.fresh_calls.append(rid)
        return self.now.get(rid) or fp.unknown_status(fp.RecordInfo(rid), "record_gone")

    def count(self, root):
        self.counts += 1
        return None if self.problem else len(self.now)


class _FrozenCase(tr._ReqCase):
    def setUp(self):
        super().setUp()
        for name in ("FROZEN_STATUS_INTERVAL", "FROZEN_COUNT_INTERVAL",
                     "FROZEN_RESCAN_INTERVAL"):
            patcher = mock.patch.object(actions, name, 3600.0)
            patcher.start()
            self.addCleanup(patcher.stop)

    def frozen_app(self, *agents, source=None, **kw):
        self.src = source or Source(*agents)
        self.addCleanup(self.src.gate.set)
        return self.make_app(frozen_status=self.src, **kw)

    def cid(self, name: str) -> str:
        return f"c{self.ids[name]}"

    def pair(self, name: str) -> tuple:
        return (self.cid(name), self.item(name).rev)

    def triage_agent(self, *, extra=(), **kw) -> fp.AgentStatus:
        """Next is Triage of the fixture's wrap-up question."""
        cid = self.cid("triage")
        return agent(next_=("triage", cid), triage=F("open"),
                     review=fp.Review("done", at="2026-11-23T00:00:00Z"),
                     pending=(f"triage {cid}",),
                     links=(("triage", cid, "open"), *extra),
                     triage_ready=(self.pair("triage"),), **kw)

    async def on_tab(self, app, pilot, state="running"):
        await self.until(pilot, lambda: app.agent_state == state, state)
        app._select_tab("frozen")
        await self.fresh(app, pilot)

    async def fresh(self, app, pilot):
        await self.until(pilot, lambda: app.frozen_fresh() and not app._agent_scan_busy,
                         "a fresh check")
        await pilot.pause()

    async def on_agent(self, app, pilot, state="running"):
        await self.on_tab(app, pilot, state)
        await pilot.press("enter")
        await self.until(pilot, lambda: isinstance(app.screen, appmod.FrozenAgentScreen),
                         "the agent's details")
        await self.fresh(app, pilot)
        return app.screen

    async def settled(self, app, pilot):
        await self.until(pilot, lambda: self.deliver.lines and not app._request_inflight,
                         "the request settled")
        await pilot.pause()

    def rows(self, app, sel="#st-list") -> list:
        ol = app.screen.query_one(sel)
        return [(ol.get_option_at_index(i).id, str(ol.get_option_at_index(i).prompt))
                for i in range(ol.option_count)]

    def next_row(self, app) -> str:
        return dict(self.rows(app, "#fa-links"))["next"]

    def footer(self, app) -> str:
        return " ".join(str(w.render()) for w in app.screen.query("FooterKey"))

    async def footer_has(self, app, pilot, text: str, gone: str = ""):
        await self.until(pilot, lambda: text in self.footer(app)
                         and (not gone or gone not in self.footer(app)),
                         f"footer {text!r}: {self.footer(app)}", 5.0)

    async def to_row(self, app, pilot, rid: str):
        ol = app.screen.query_one("#fa-links")
        for _ in range(ol.option_count):
            if app.screen.highlighted_row() == rid:
                return
            await pilot.press("down")
            await pilot.pause()
        self.assertEqual(app.screen.highlighted_row(), rid)


# -- the data module ---------------------------------------------------------------

class SourceTests(tfp.Case):
    def test_the_count_lists_again_only_when_the_registry_changed(self):
        self.make_record(tfp.TEXT)
        src = frozen.StatusSource()
        with mock.patch.dict(os.environ, {
                agent_sessions.SESSIONS_ENV: self.env[agent_sessions.SESSIONS_ENV]}), \
                mock.patch.object(frozen.fp, "list_records", wraps=fp.list_records) as listed:
            root = str(self.repo)
            self.assertEqual([src.count(root) for _ in range(3)], [1, 1, 1])
            self.assertEqual(listed.call_count, 1)
            self.make_record(tfp.TEXT, window="agent-pick-2", task="43")
            self.assertEqual([src.count(root), src.count(root)], [2, 2])
            self.assertEqual(listed.call_count, 2)
            path = Path(self.env[agent_sessions.SESSIONS_ENV])
            saved = path.read_text()
            path.write_text("{ not json")
            self.assertIsNone(src.count(root), "unreadable is not 0")
            path.write_text(saved)
            self.assertEqual(src.count(root), 2)
            self.assertEqual(len(src.scan(root).statuses), 2)
            n = listed.call_count
            self.assertEqual(src.count(root), 2)
            self.assertEqual(listed.call_count, n, "a scan's listing is reused")


    def test_a_scan_says_what_each_task_is(self):
        """From the task's own file, wherever it is, read again on each scan."""
        active = self.make_record(tfp.TEXT, window="agent-pick-4242", task="4242")
        child = self.make_record(tfp.TEXT, window="agent-pick-77_1", task="77_1")
        lost = self.make_record(tfp.TEXT, window="agent-pick-9999", task="9999")
        none = self.make_record(tfp.TEXT, window="agent-explore-1", task="")
        self.make_record(tfp.TEXT, window="agent-raw-4242", task="4242")
        tasks = self.repo / "aitasks"
        done = tasks / "archived" / "t77" / "t77_1_[b]old_step.md"
        done.parent.mkdir(parents=True)
        done.write_text("---\nstatus: Done\n---\n")
        path = tasks / "t4242_fix_the_login.md"
        path.write_text("---\nstatus: Implementing\n---\n")
        src = frozen.StatusSource()
        with mock.patch.dict(os.environ, {
                agent_sessions.SESSIONS_ENV: self.env[agent_sessions.SESSIONS_ENV]}):
            with mock.patch.object(frozen, "task_text", wraps=frozen.task_text) as read:
                got = src.scan(str(self.repo)).tasks
            self.assertEqual(read.call_count, 3, "a shared task is read once")
            self.assertEqual(got[active], "t4242 fix the login (Implementing)")
            self.assertEqual(got[child], "t77_1 [b]old step (Done, archived)")
            self.assertIn("t9999 (no task file found", got[lost])
            self.assertNotIn(none, got)
            path.write_text("---\nstatus: Done\n---\n")
            self.assertEqual(src.scan(str(self.repo)).tasks[active],
                             "t4242 fix the login (Done)")


class DataTests(unittest.TestCase):
    def test_an_item_linked_twice_is_one_row(self):
        s = agent(links=(("triage", "c9", "open"), ("review", "c9", "open")),
                  triage_ready=(("c9", 4),))
        rows = frozen.link_rows(s, {"c9": "[b]Both[/b]"})
        self.assertEqual([r[0] for r in rows], ["hdr:link", "link:c9"])
        self.assertIn("wrap-up question + review case", rows[1][1])
        self.assertIn("[b]Both[/b]", rows[1][1], "a title is never markup")

    def test_triage_targets_only_its_own_row(self):
        s = agent(next_=("triage", "c9"), triage_ready=(("c9", 4), ("c10", 5)))
        for row, want in (("next", ("c9", 4)), ("link:c9", ("c9", 4)),
                          ("link:c10", ("c10", 5)), ("link:c11", None), ("cand:c12", None)):
            self.assertEqual(frozen.triage_target(s, row), want, row)
        self.assertIsNone(frozen.triage_target(agent(triage_ready=(("c9", 4),)), "next"))

    def test_the_body_keeps_drop_and_processing_apart(self):
        s = agent(capture=F("missing"), review=fp.Review("unavailable", "capture_missing"),
                  finished=fp.UNKNOWN, reasons=("capture_missing",), pending=())
        body = frozen.body_fields(s)
        labels = [label for label, _t in body]
        self.assertEqual(labels[-2:], ["Drop", "Processing"])
        text = dict(body)
        self.assertTrue(text["Drop"].startswith("eligible"))
        self.assertTrue(text["Processing"].startswith("unknown"))
        self.assertTrue(text["Review"].startswith("? the saved output is gone"))

    def test_every_next_action_is_handled(self):
        handled = set(frozen.NEXT_ACTIONS) | frozen.OPENS_ITEM | {"wait", "none"}
        self.assertEqual(set(fp.NEXT_LABELS), handled)


# -- the tab -------------------------------------------------------------------------

class TabTests(_FrozenCase):
    def many(self):
        return [agent(A, "agent-pick-7", "42", harvest=F("unharvested"),
                      drop=F(fp.HARVEST_FIRST), pending=("review", "harvest")),
                agent(B, "agent-explore-1", "", triage=F("none")),
                fp.unknown_status(fp.RecordInfo(C, "agent-pick-9", "42"), "in_flight"),
                agent("aaaaaaaa", "agent-gone", "50", capture=F("missing"),
                      review=fp.Review("unavailable", "capture_missing"),
                      finished=fp.UNKNOWN, reasons=("capture_missing",), pending=(),
                      next_=("none", "")),
                agent("bbbbbbbb", "agent-done", "51", finished=fp.YES, pending=(),
                      review=fp.Review("done"), next_=("drop_ready", ""))]

    async def test_every_kind_of_agent_is_listed(self):
        app = self.frozen_app(*self.many())
        async with app.run_test(size=SIZE) as pilot:
            await self.on_tab(app, pilot)
            rows = dict(self.rows(app))
            self.assertEqual(list(rows), [f"frz:{r}" for r in (A, B, C, "aaaaaaaa", "bbbbbbbb")])
            self.assertIn("Drop: harvest first  ·  Finished: no", rows[f"frz:{A}"])
            self.assertIn("Next: Start the review (v)", rows[f"frz:{A}"])
            self.assertIn("agent-explore-1", rows[f"frz:{B}"])
            self.assertIn("Next: Wait", rows[f"frz:{C}"])
            self.assertIn("Finished: ?", rows["frz:aaaaaaaa"])
            self.assertIn("Finished: yes", rows["frz:bbbbbbbb"])
            tab = app.screen.query_one("#st-tabs")
            self.assertIn("5!", str(tab.render()))
            self.assertFalse(app.screen.query_one("#st-situation").display)
            for key in ("toggle_closed", "toggle_situation", "request_ask", "dismiss_item"):
                self.assertFalse(self.shown(app, key), key)

    async def test_the_task_of_an_agent_is_shown(self):
        app = self.frozen_app(agent(A), agent(B, "agent-explore-1", ""))
        self.src.tasks = {A: "t42 fix the [b]login (Ready)"}
        async with app.run_test(size=SIZE) as pilot:
            await self.on_tab(app, pilot)
            rows = dict(self.rows(app))
            self.assertEqual(rows[f"frz:{A}"].splitlines()[1],
                             "Task: t42 fix the [b]login (Ready)")
            self.assertEqual(len(rows[f"frz:{B}"].splitlines()), 2, "no task, no line")
            await self.on_agent(app, pilot)
            self.assertIn("t42 fix the [b]login (Ready)", app.screen.body_text())
            # Only the task changed: the details follow it too.
            self.src.tasks = {A: "t42 fix the [b]login (Done)"}
            app._frozen_facts_moved()
            await self.fresh(app, pilot)
            self.assertIn("t42 fix the [b]login (Done)", app.screen.body_text())

    async def test_an_unreadable_registry_is_not_no_agents(self):
        for source, want in ((Source(problem="registry_unreadable"), "could not be listed"),
                             (Source(), "No frozen agent in this repository")):
            app = self.frozen_app(source=source)
            async with app.run_test(size=SIZE) as pilot:
                await self.on_tab(app, pilot)
                [(rid, text)] = self.rows(app)
                self.assertIn(want, text)
                self.assertEqual("0!" in str(app.screen.query_one("#st-tabs").render()),
                                 bool(source.problem))

    async def test_without_a_source_nothing_is_claimed(self):
        app = self.make_app()
        async with app.run_test(size=SIZE) as pilot:
            app._select_tab("frozen")
            await pilot.pause()
            self.assertIn("not checked", self.rows(app)[0][1])

    async def test_find(self):
        app = self.frozen_app(*self.many())
        async with app.run_test(size=SIZE) as pilot:
            await self.on_tab(app, pilot)
            await self.footer_has(app, pilot, "Find agent")
            for query, want in ((B, [B]), ("agent-pick-9", [C]), ("t42", [A, C]),
                                ("42", [A, C]), ("agent-pick", [])):
                await pilot.press("f")
                await self.until(pilot, lambda: isinstance(app.screen, actions.FindAgentDialog),
                                 "find dialog")
                app.screen.query_one("#fa-query").value = query
                await pilot.press("enter")
                await self.fresh(app, pilot)
                self.assertEqual([r for r, _t in self.rows(app) if r.startswith("frz:")],
                                 [f"frz:{x}" for x in want], query)
            self.assertIn("No frozen agent has", self.rows(app)[0][1])
            await self.footer_has(app, pilot, "Clear find")
            await pilot.press("F")
            await pilot.pause()
            self.assertEqual(len(self.rows(app)), 5)
            app._select_tab("all")
            await self.footer_has(app, pilot, "Details", gone="Find agent")
            self.assertEqual([b.description for b in app._bindings.key_to_bindings["f"]],
                             ["Labels"])

    async def test_the_selection_survives_a_scan(self):
        a, b, c = agent(A), agent(B, "agent-b"), agent(C, "agent-c")
        app = self.frozen_app(a, b, c)
        async with app.run_test(size=SIZE) as pilot:
            await self.on_tab(app, pilot)
            await pilot.press("down")
            self.assertEqual(app._selected_row_id(), f"frz:{B}")
            self.src.set(b, c)
            app._frozen_facts_moved()
            await self.fresh(app, pilot)
            self.assertEqual(app._selected_row_id(), f"frz:{B}")
            self.src.set(a, c)
            app._frozen_facts_moved()
            await self.fresh(app, pilot)
            self.assertIn(app._selected_row_id(), (f"frz:{A}", f"frz:{C}"))

    async def test_scans_run_only_while_shown(self):
        app = self.frozen_app(agent())
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            app._agent_scan_tick()
            await app._poll_store()
            await pilot.pause()
            self.assertEqual(self.src.scans, 0)
            await self.on_tab(app, pilot)
            n = self.src.scans
            app._agent_scan_tick()
            await self.until(pilot, lambda: self.src.scans == n + 1, "a scan")
            await self.fresh(app, pilot)
            # One that lands after the view was left is not drawn.
            self.src.gate.clear()
            app._agent_scan_tick()
            await self.until(pilot, lambda: self.src.scans == n + 2, "a held scan")
            app._select_tab("all")
            seen = app._agents_seq
            self.src.gate.set()
            await self.until(pilot, lambda: not app._agent_scan_busy, "landed")
            self.assertEqual(app._agents_seq, seen)

    async def test_moving_the_highlight_redraws_no_row(self):
        app = self.frozen_app(agent(A), agent(B, "agent-b"), agent(C, "agent-c"))
        async with app.run_test(size=SIZE) as pilot:
            await self.on_tab(app, pilot)
            with mock.patch.object(frozen, "agent_row", wraps=frozen.agent_row) as drawn:
                await pilot.press("down", "down", "up")
                await pilot.pause()
                self.assertEqual(drawn.call_count, 0)
                app._request_inflight = True
                app.refresh_bindings()
                self.assertEqual(drawn.call_count, 3, "a changed state redraws them")
                self.assertIn("(v, busy)", self.rows(app)[0][1])
                app._request_inflight = False

    async def test_a_requested_agent_the_last_scan_did_not_have(self):
        app = self.frozen_app(agent(A))
        async with app.run_test(size=SIZE) as pilot:
            await self.on_tab(app, pilot)
            app._select_tab("all")
            self.src.set(agent(A), agent(B, "agent-b"))
            self.assertTrue(app.show_frozen_agent(B))
            await self.fresh(app, pilot)
            self.assertEqual(app._selected_row_id(), f"frz:{B}")
            # Found once, it no longer holds the highlight.
            await pilot.press("up")
            app._frozen_facts_moved()
            await self.fresh(app, pilot)
            self.assertEqual(app._selected_row_id(), f"frz:{A}")
            # One that does not exist is given up after a scan, not kept for later.
            app.show_frozen_agent(C)
            await self.fresh(app, pilot)
            self.src.set(agent(A), agent(C, "agent-c"))
            app._frozen_facts_moved()
            await self.fresh(app, pilot)
            self.assertEqual(app._selected_row_id(), f"frz:{A}")

    async def test_entry_points(self):
        app = self.frozen_app(agent(A), agent(B, "agent-b"), initial_tab="frozen")
        async with app.run_test(size=SIZE) as pilot:
            await self.fresh(app, pilot)
            self.assertEqual(len(self.rows(app)), 2, "opened on the tab")
            app._select_tab("all")
            app._find_agent = "agent-pick-7"
            self.assertTrue(app.show_frozen_agent(B))
            await self.fresh(app, pilot)
            self.assertEqual(app._selected_row_id(), f"frz:{B}")
            self.assertTrue(app.show_frozen_agent(A, open_details=True))
            await self.until(pilot, lambda: isinstance(app.screen, appmod.FrozenAgentScreen),
                             "details")
            await self.fresh(app, pilot)
            self.assertEqual(app.screen.status.record.id, A)
            self.assertFalse(app.show_frozen_agent(B), "never over another screen")
            self.assertEqual(app.screen.frozen_record_id, A)


# -- the details and the actions -------------------------------------------------------

class ActionTests(_FrozenCase):
    async def test_review_from_next_and_from_the_key(self):
        for where, key in (("details", "enter"), ("details", "v"), ("tab", "v")):
            with self.subTest(where=where, key=key):
                app = self.frozen_app(agent())
                async with app.run_test(size=SIZE) as pilot:
                    if where == "tab":
                        await self.on_tab(app, pilot)
                    else:
                        await self.on_agent(app, pilot)
                    n = self.src.scans
                    await pilot.press(key)
                    await self.settled(app, pilot)
                    self.assertTrue(self.toast_with("re-checking"), self.toasts)
                    self.assertGreater(self.src.scans, n)
                self.assertEqual(self.deliver.submitted, [f">a {A}"])
                self.assertEqual(self.src.fresh_calls, [A, A], "before paste and Enter")

    async def test_review_works_when_it_is_not_the_next_action(self):
        app = self.frozen_app(self.triage_agent())
        async with app.run_test(size=SIZE) as pilot:
            await self.on_agent(app, pilot)
            await pilot.press("v")
            await self.settled(app, pilot)
        self.assertEqual(self.deliver.submitted, [f">a {A}"])

    async def test_triage_from_next_the_row_and_the_tab(self):
        cid = self.cid("triage")
        for where in ("next", "next-key", "row", "tab"):
            with self.subTest(where):
                app = self.frozen_app(self.triage_agent())
                async with app.run_test(size=SIZE) as pilot:
                    if where == "tab":
                        await self.on_tab(app, pilot)
                    else:
                        await self.on_agent(app, pilot)
                    if where == "row":
                        await self.to_row(app, pilot, f"link:{cid}")
                    await pilot.press("enter" if where == "next" else "t")
                    await self.settled(app, pilot)
                self.assertEqual(self.deliver.submitted, [f">t {cid}"])

    async def test_each_surface_has_its_own_target(self):
        cid, other = self.cid("triage"), self.cid("question")
        s = self.triage_agent(candidates=(fp.ItemRef(other, "question", "open", "Other"),))
        app = self.frozen_app(s, agent(B, "agent-b", review=fp.Review(
            "unavailable", "capture_missing"), next_=("review_start", "")))
        async with app.run_test(size=SIZE) as pilot:
            await self.on_tab(app, pilot)
            rows = dict(self.rows(app))
            self.assertIn(f"Next: Triage {cid} (t)", rows[f"frz:{A}"])
            self.assertIn("(v, n/a)", rows[f"frz:{B}"])
            await self.footer_has(app, pilot, "Review frozen ", gone="Review frozen (")
            await pilot.press("down")
            await self.footer_has(app, pilot, "Review frozen (n/a)")
            self.assertEqual(dict(self.rows(app)), rows, "moving changes only the footer")
            await pilot.press("up", "enter")
            await self.until(pilot, lambda: isinstance(app.screen, appmod.FrozenAgentScreen),
                             "details")
            await self.fresh(app, pilot)
            await self.to_row(app, pilot, f"cand:{other}")
            await self.footer_has(app, pilot, "Triage (n/a)")
            self.assertNotIn("(n/a)", self.next_row(app))
            await pilot.press("t")
            await pilot.pause()
            self.assertEqual(self.deliver.lines, [])
            self.assertTrue(self.toast_with(f"{other} cannot be triaged"), self.toasts)
            app.screen.query_one("#fa-links").highlighted = 0
            await pilot.press("enter")
            await self.settled(app, pilot)
        self.assertEqual(self.deliver.submitted, [f">t {cid}"])

    async def test_the_footer_follows_the_highlight(self):
        cid, other = self.cid("triage"), self.cid("question")
        s = self.triage_agent(candidates=(fp.ItemRef(other, "question", "open", "Other"),))
        app = self.frozen_app(s)
        async with app.run_test(size=SIZE) as pilot:
            await self.on_agent(app, pilot)
            await self.to_row(app, pilot, f"link:{cid}")
            await self.footer_has(app, pilot, "Triage", gone="Triage (n/a)")
            scans = self.src.scans
            self.src.gate.clear()
            await pilot.press("down")
            await self.footer_has(app, pilot, "Triage (n/a)")
            await pilot.press("up")
            await self.footer_has(app, pilot, "Triage", gone="Triage (n/a)")
            self.assertEqual(self.src.scans, scans, "no scan helped")

    async def test_harvest_needs_no_agent(self):
        canned = {"aitask_sitrep_harvest.sh": (0, ""), "aitask_sitrep_refresh.sh": (0, "")}
        for code in ("harvest", "refresh"):
            for where in ("tab-key", "key", "next"):
                with self.subTest(code=code, where=where):
                    runner = tr.ta.Runner(self.root, canned)
                    s = agent(next_=(code, ""), harvest=F("unharvested"))
                    app = self.frozen_app(s, runner=runner, probe=ABSENT)
                    async with app.run_test(size=SIZE) as pilot:
                        if where == "tab-key":
                            await self.on_tab(app, pilot, "absent")
                        else:
                            await self.on_agent(app, pilot, "absent")
                            self.assertNotIn("(", self.next_row(app))
                        await pilot.press("enter" if where == "next" else "r")
                        await self.until(
                            pilot, lambda: isinstance(app.screen, actions.ResultDialog), "ran")
                    self.assertEqual(len(runner.calls), 3)

    async def test_a_second_harvest_says_it_is_running(self):
        gate = tr.asyncio.Event()

        async def held(_argv):
            await gate.wait()
            return (0, "")
        runner = tr.ta.Runner(self.root, {"aitask_sitrep_harvest.sh": held,
                                          "aitask_sitrep_refresh.sh": (0, "")})
        app = self.frozen_app(agent(next_=("harvest", "")), runner=runner)
        async with app.run_test(size=SIZE) as pilot:
            await self.on_agent(app, pilot)
            await pilot.press("r")
            await self.footer_has(app, pilot, "Refresh (running)")
            self.assertIn("(running)", self.next_row(app))
            for key in ("r", "enter"):
                self.toasts.clear()
                await pilot.press(key)
                await pilot.pause()
                self.assertTrue(self.toast_with("already running"), key)
            self.assertEqual(len(runner.calls), 1)
            gate.set()
            await self.until(pilot, lambda: isinstance(app.screen, actions.ResultDialog), "ran")

    async def test_decide_and_inspect_open_the_item(self):
        for code in ("decide", "inspect"):
            app = self.frozen_app(agent(next_=(code, self.cid("question"))))
            async with app.run_test(size=SIZE) as pilot:
                screen = await self.on_agent(app, pilot)
                await pilot.press("enter")
                await self.until(pilot, lambda: isinstance(app.screen, appmod.ItemDetailScreen),
                                 "item")
                self.assertEqual(app.screen.item_num, self.ids["question"])
                await self.footer_has(app, pilot, "Ask agent", gone="Review frozen")
                await pilot.press("escape")
                await self.until(pilot, lambda: app.screen is screen, "back")
                await self.fresh(app, pilot)
                self.assertEqual(screen.status.record.id, A)
            self.assertEqual(self.deliver.lines, [])

    async def test_an_action_with_nothing_to_start_explains_itself(self):
        for code in ("wait", "none"):
            self.toasts.clear()
            app = self.frozen_app(agent(next_=(code, "")))
            async with app.run_test(size=SIZE) as pilot:
                screen = await self.on_agent(app, pilot)
                await pilot.press("enter")
                await pilot.pause()
                self.assertIs(app.screen, screen)
                self.assertTrue(self.toast_with("because of the test"))
            self.assertEqual(self.deliver.lines, [])

    async def test_an_agent_written_review_title_is_never_triaged(self):
        out = self.writer("add", "--kind", "question", "--title",
                          "Analyze unparsed agent output of t42", "--group", "now",
                          "--derived", "agent")
        cid = out.split("ADDED:")[1].split()[0]
        app = self.frozen_app(agent(next_=("inspect", cid),
                                    links=(("review", cid, "open"),)))
        async with app.run_test(size=SIZE) as pilot:
            screen = await self.on_agent(app, pilot)
            await self.to_row(app, pilot, f"link:{cid}")
            await self.footer_has(app, pilot, "Triage (n/a)")
            await pilot.press("t")
            await pilot.pause()
            self.assertTrue(self.toast_with(f"{cid} cannot be triaged"))
            await pilot.press("enter")
            await self.until(pilot, lambda: isinstance(app.screen, appmod.ItemDetailScreen),
                             "item")
            how = app.screen._step.how
            self.assertIn(">q", how)
            self.assertIn("press  x", how)
            self.assertNotIn(">t", how)
            await pilot.press("t")
            await pilot.pause()
            await pilot.press("escape")
            await self.until(pilot, lambda: app.screen is screen, "back")
        self.assertEqual(self.deliver.lines, [])

    async def test_an_item_linked_twice(self):
        cid = self.cid("triage")
        s = self.triage_agent(extra=(("review", cid, "open"),))
        app = self.frozen_app(s)
        async with app.run_test(size=SIZE) as pilot:
            screen = await self.on_agent(app, pilot)
            self.assertEqual([r for r, _t in self.rows(app, "#fa-links")],
                             ["next", "hdr:link", f"link:{cid}"])
            await self.to_row(app, pilot, f"link:{cid}")
            self.src.set(dataclasses.replace(s, tracked=(
                fp.ItemRef("c1", "task", "open", "T"),)))
            app._frozen_facts_moved()
            await self.fresh(app, pilot)
            self.assertEqual(screen.highlighted_row(), f"link:{cid}")
            await pilot.press("t")
            await self.settled(app, pilot)
        self.assertEqual(self.deliver.submitted, [f">t {cid}"])

    async def test_an_agent_that_is_gone_shows_no_old_facts(self):
        app = self.frozen_app(self.triage_agent())
        async with app.run_test(size=SIZE) as pilot:
            screen = await self.on_agent(app, pilot)
            self.src.set()
            app._frozen_facts_moved()
            await self.fresh(app, pilot)
            self.assertIn("this agent is no longer frozen", screen.body_text())
            self.assertEqual([r for r, _t in self.rows(app, "#fa-links")], ["next"])
            await self.footer_has(app, pilot, "Review frozen (n/a)")

    async def test_the_decide_text_names_remapped_keys(self):
        import keybinding_registry
        self.writer("set-state", self.cid("question"), "open")
        with mock.patch.object(keybinding_registry, "load_user_overrides", return_value={
                "sitrep_tui": {"dismiss_item": "X", "request_ask": "Q"}}):
            app = self.frozen_app(agent(next_=("decide", self.cid("question"))))
            async with app.run_test(size=SIZE) as pilot:
                await self.on_agent(app, pilot)
                await pilot.press("enter")
                await self.until(pilot, lambda: isinstance(app.screen, appmod.ItemDetailScreen),
                                 "item")
                how = app.screen._step.how
        self.assertIn("Press  Q  to ask", how)
        self.assertIn("press  X  and give the decision as the reason", how)


class DropTests(_FrozenCase):
    DROP = "aitask_frozen.sh"

    def ready(self, rid=A, **kw):
        base = dict(next_=("drop_ready", ""), finished=fp.YES, pending=(),
                    review=fp.Review("done"))
        return agent(rid, **{**base, **kw})

    def drop_app(self, *agents, line=f"DROPPED:{A}", **kw):
        self.runner = tr.ta.Runner(self.root, {self.DROP: (0 if "DROPPED" in line else 1,
                                                            line + "\n")})
        return self.frozen_app(*agents, runner=self.runner, **kw)

    def calls(self) -> list:
        """The arguments of each run of the drop script."""
        return [[str(a) for a in c][1:] for c in self.runner.calls]

    #: What the drop is bound to: the freeze and the bytes that were shown.
    BOUND = ["drop", A, "--expect-instance", "0" * 16, "--expect-digest", "d" * 64]

    async def dialog(self, app, pilot, key="k"):
        await pilot.press(key)
        await self.until(pilot, lambda: isinstance(app.screen, actions.ConfirmDialog), "dialog")
        await pilot.pause()
        return app.screen

    async def test_drop_from_the_tab_the_details_and_next(self):
        """With no sitrep agent: a drop types nothing."""
        for where, key in (("tab", "k"), ("details", "k"), ("details", "enter")):
            with self.subTest(where=where, key=key):
                app = self.drop_app(self.ready(), agent(B, "agent-b"), probe=ABSENT)
                self.src.tasks = {A: "t42 fix the login (Done)"}
                async with app.run_test(size=SIZE) as pilot:
                    if where == "tab":
                        await self.on_tab(app, pilot, "absent")
                        self.assertIn("Next: Ready to drop (k)", self.rows(app)[0][1])
                    else:
                        await self.on_agent(app, pilot, "absent")
                    dialog = await self.dialog(app, pilot, key)
                    text = dialog._question
                    for part in ("agent-pick-7", A, "t42 fix the login", "Drop: eligible",
                                 "Processing: finished", "cannot be undone"):
                        self.assertIn(part, text)
                    self.assertEqual(app.focused.id, "cd-cancel")
                    self.assertEqual(self.runner.calls, [])
                    self.src.set(self.ready())      # the check after the dialog
                    await pilot.click("#cd-confirm")
                    await self.until(pilot, lambda: self.toast_with("agent-pick-7 dropped"),
                                     "dropped")
                    self.src.set(agent(B, "agent-b"))
                    app._frozen_facts_moved()
                    await self.fresh(app, pilot)
                    self.assertIsInstance(app.screen, appmod._SitrepScreen)
                    self.assertEqual([r for r, _t in self.rows(app)], [f"frz:{B}"])
                self.assertEqual(self.calls(), [self.BOUND])
                self.assertEqual(self.src.fresh_calls, [A])
                self.toasts.clear()

    async def test_cancel_drops_nothing(self):
        app = self.drop_app(self.ready())
        async with app.run_test(size=SIZE) as pilot:
            await self.on_agent(app, pilot)
            for key in ("enter", "escape"):         # Cancel has the focus
                await self.dialog(app, pilot)
                await pilot.press(key)
                await self.until(pilot, lambda: isinstance(
                    app.screen, appmod.FrozenAgentScreen), "back")
        self.assertEqual(self.runner.calls, [])

    async def test_the_warning_is_seen_before_drop_on_a_small_screen(self):
        app = self.drop_app(self.ready())
        self.src.tasks = {A: "t42 carry the stats history over a renamed model id (Done)"}
        async with app.run_test(size=(80, 16)) as pilot:
            await self.on_tab(app, pilot)
            await self.dialog(app, pilot)
            screen = "\n".join("".join(s.text for s in line)
                               for line in app.screen._compositor.render_strips())
            for part in ("saved output is deleted", "cannot be undone", "agent-pick-7",
                         "Cancel"):
                self.assertIn(part, screen)

    async def test_one_that_is_not_ready_says_why(self):
        """Eligible is not enough: this is the guided drop."""
        for s, suffix, why in (
                (agent(drop=F(fp.HARVEST_FIRST)), "harvest first", "harvest it first with r"),
                (agent(drop=F(fp.UNKNOWN, "in_flight")), "n/a", "may be dropped is not known"),
                (agent(), "not finished", "still needs review"),
                (agent(finished=fp.UNKNOWN, reasons=("capture_missing",), pending=(),
                       capture=F("missing"), next_=("none", "")),
                 "n/a", "finished is not known")):
            app = self.drop_app(s)
            async with app.run_test(size=SIZE) as pilot:
                await self.on_tab(app, pilot)
                await self.footer_has(app, pilot, f"Drop agent ({suffix})")
                await pilot.press("k")
                await pilot.pause()
                self.assertTrue(self.toast_with(why), self.toasts)
                self.assertIsInstance(app.screen, appmod._SitrepScreen)
            self.assertEqual(self.runner.calls, [])

    async def test_an_agent_that_changed_under_the_dialog_is_kept(self):
        s = self.ready()
        for name, after in (
                ("frozen again", [self.ready(instance="i2")]), ("gone", []),
                ("other bytes, all else the same", [self.ready(digest="e" * 64)]),
                ("new work", [agent()]),
                ("not eligible", [dataclasses.replace(s, drop=F(fp.UNKNOWN, "in_flight"))])):
            with self.subTest(name):
                self.toasts.clear()
                app = self.drop_app(s)
                async with app.run_test(size=SIZE) as pilot:
                    await self.on_agent(app, pilot)
                    await self.dialog(app, pilot)
                    self.src.set(*after)
                    await pilot.click("#cd-confirm")
                    await self.until(pilot, lambda: self.toast_with("not dropped"), "refused")
                self.assertEqual(self.runner.calls, [])

    async def test_a_drop_that_did_not_happen_is_never_reported_as_done(self):
        for line, want in ((f"DROP_REFUSED:{A}|digest_changed", "changed since you looked"),
                           (f"DROP_REFUSED:{A}|not_frozen", "it was restored"),
                           (f"DROP_REFUSED:{A}|unverified:x", "could not be confirmed"),
                           (f"DROP_REFUSED:{A}|in_flight", "drop or harvest of it is running"),
                           (f"DROP_REFUSED:{A}|harvest:failed", "could not be harvested"),
                           (f"DROP_FAILED:{A}|kill:unverified", "before deleting"),
                           ("", "did not report a result")):
            self.toasts.clear()
            app = self.drop_app(self.ready(), line=line)
            async with app.run_test(size=SIZE) as pilot:
                await self.on_agent(app, pilot)
                await self.dialog(app, pilot)
                await pilot.click("#cd-confirm")
                await self.until(pilot, lambda: isinstance(app.screen, actions.ResultDialog),
                                 "result")
                self.assertIn(want, app.screen.body_text())
                self.assertFalse(self.toast_with(" dropped"), self.toasts)
                await pilot.press("escape")
                await self.fresh(app, pilot)
                self.assertIsInstance(app.screen, appmod.FrozenAgentScreen)

    async def test_the_key_exists_only_in_a_frozen_view(self):
        app = self.drop_app(self.ready())
        async with app.run_test(size=SIZE) as pilot:
            await self.started(app, pilot)
            self.assertFalse(self.shown(app, "drop_frozen"))
            await self.open_details(app, pilot, self.ids["question"])
            self.assertFalse(self.shown(app, "drop_frozen"))
            await pilot.press("k")
            await pilot.pause()
            self.assertIsInstance(app.screen, appmod.ItemDetailScreen)

    async def test_a_saved_shortcut_on_k_never_moves_drop(self):
        import keybinding_registry
        for saved in ({"sitrep_tui": {"dismiss_item": "k"}},
                      {"sitrep_tui.frozen": {"close": "k"}}):
            with self.subTest(saved), mock.patch.object(
                    keybinding_registry, "load_user_overrides", return_value=saved):
                app = self.drop_app(self.ready())
                self.assertEqual(app._displaced.get("drop_frozen"), "")
                self.assertTrue(any("Drop agent" in n for n in app._displaced_notices))
                bound = [k for k, bs in app._bindings.key_to_bindings.items()
                         for b in bs if b.action == "drop_frozen"]
                self.assertEqual(bound, [])

    async def test_the_next_row_names_the_key_that_works(self):
        import keybinding_registry
        for saved, want, gone in (
                ({}, "press k or Enter to drop it", ""),
                ({"sitrep_tui": {"drop_frozen": "K"}}, "press K or Enter to drop it", ""),
                ({"sitrep_tui": {"dismiss_item": "k"}}, "press Enter to drop it", "press k"),
                ({"sitrep_tui.frozen": {"close": "k"}}, "press Enter to drop it", "press k")):
            with self.subTest(saved), mock.patch.object(
                    keybinding_registry, "load_user_overrides", return_value=saved):
                app = self.drop_app(self.ready())
                async with app.run_test(size=SIZE) as pilot:
                    await self.on_agent(app, pilot)
                    self.assertIn(want, self.next_row(app))
                    if gone:
                        self.assertNotIn(gone, self.next_row(app))
                    await self.dialog(app, pilot, "enter")

    def test_the_command_is_one_the_drop_script_takes(self):
        import agent_freeze
        self.assertEqual(agent_freeze._split_capture_expectation(self.BOUND[1:]),
                         ([A], "0" * 16, "d" * 64))
        self.assertTrue(actions.FROZEN_SH.is_file())


# -- unavailable, checking, stale --------------------------------------------------------

class AvailabilityTests(_FrozenCase):
    async def refused(self, app, pilot, key: str, why: str, lines: int = 0):
        self.toasts.clear()
        await pilot.press(key)
        await pilot.pause()
        self.assertTrue(self.toast_with(why), (key, self.toasts))
        self.assertEqual(len(self.deliver.lines), lines, key)

    async def test_the_agent_is_absent(self):
        cid = self.cid("triage")
        for s, label in ((agent(), "Start the review"), (self.triage_agent(), f"Triage {cid}")):
            app = self.frozen_app(s, probe=ABSENT)
            async with app.run_test(size=SIZE) as pilot:
                await self.on_tab(app, pilot, "absent")
                await self.footer_has(app, pilot, "Review frozen (offline)")
                await self.footer_has(app, pilot, "Triage (offline)")
                self.assertIn("offline)", self.rows(app)[0][1])
                for key in "vt":
                    await self.refused(app, pilot, key, "not running — press A")
                await self.on_agent(app, pilot, "absent")
                self.assertIn(f"▶ Next: {label} (offline)", self.next_row(app))
                for key in ("v", "t", "enter"):
                    await self.refused(app, pilot, key, "not running — go back and press A")
                app.agent_state = "running"
                app.refresh_bindings()
                await self.footer_has(app, pilot, "Review frozen", gone="(offline)")
                self.assertNotIn("offline", self.next_row(app))

    async def test_a_request_is_in_flight(self):
        for s in (agent(), self.triage_agent()):
            app = self.frozen_app(s, deliver=tr.FakeDeliver(hold=True))
            async with app.run_test(size=SIZE) as pilot:
                await self.on_agent(app, pilot)
                await pilot.press("enter")
                await self.until(pilot, lambda: self.deliver.lines, "sent")
                await self.footer_has(app, pilot, "Review frozen (busy)")
                await self.footer_has(app, pilot, "Triage (busy)")
                self.assertIn("(busy)", self.next_row(app))
                self.assertEqual(app.screen.highlighted_row(), "next", "the row stayed")
                for key in ("v", "t", "enter"):
                    await self.refused(app, pilot, key, "already being delivered", 1)
                await pilot.press("escape")
                await self.fresh(app, pilot)
                for key in "vt":
                    await self.refused(app, pilot, key, "already being delivered", 1)
                self.deliver.release.set()
                await self.settled(app, pilot)
                await self.footer_has(app, pilot, "Review frozen", gone="(busy)")

    async def test_the_item_details_still_hide_the_keys(self):
        app = self.frozen_app(agent(), probe=ABSENT)
        async with app.run_test(size=SIZE) as pilot:
            await self.until(pilot, lambda: app.agent_state == "absent", "absent")
            await self.open_details(app, pilot, self.ids["triage"])
            for action in ("request_triage", "request_frozen_review"):
                self.assertFalse(self.shown(app, action), action)

    async def test_nothing_is_offered_while_checking(self):
        app = self.frozen_app(agent())
        async with app.run_test(size=SIZE) as pilot:
            await self.on_agent(app, pilot)
            await pilot.press("escape")
            await self.fresh(app, pilot)
            self.src.gate.clear()
            self.src.set(self.triage_agent())
            await pilot.press("enter")
            await self.until(pilot, lambda: isinstance(app.screen, appmod.FrozenAgentScreen),
                             "details")
            await pilot.pause()
            self.assertIn("not started", app.screen.body_text(), "the last facts stay")
            self.assertIn("checking…", self.next_row(app))
            await self.footer_has(app, pilot, "Review frozen (checking)")
            for key in ("v", "t", "enter"):
                await self.refused(app, pilot, key, "being checked again")
            self.src.gate.set()
            await self.fresh(app, pilot)
            self.assertIn("Triage c", self.next_row(app))
            await self.footer_has(app, pilot, "Review frozen", gone="(checking)")


class StaleTests(_FrozenCase):
    async def test_a_late_scan_with_an_old_rev(self):
        """The scan starts, the item is rewritten and reloaded, the scan lands."""
        cid = self.cid("triage")
        app = self.frozen_app(self.triage_agent())
        async with app.run_test(size=SIZE) as pilot:
            await self.on_agent(app, pilot)
            self.src.gate.clear()
            n = self.src.scans
            app._frozen_facts_moved()
            await self.until(pilot, lambda: self.src.scans == n + 1, "the held scan")
            self.writer("update", cid, "--title", "Triage wrap-up of t10 again")
            await app._poll_store()
            app._agent_scan_dirty = False      # only the late result, for now
            self.src.gate.set()
            await self.fresh(app, pilot)
            self.assertNotEqual(app.screen.status.triage_ready, (self.pair("triage"),))
            self.src.set(self.triage_agent())
            await pilot.press("t")
            await self.until(pilot, lambda: self.toast_with("nothing sent"), "refused")
            self.assertEqual(self.deliver.lines, [])
            await self.until(pilot, lambda: app.screen.status.triage_ready
                             == (self.pair("triage"),), "checked again")
            await self.fresh(app, pilot)
            await pilot.press("t")
            await self.settled(app, pilot)
        self.assertEqual(self.deliver.submitted, [f">t {cid}"])

    async def test_a_target_that_changed_is_not_typed_or_not_submitted(self):
        s = self.triage_agent()
        cid, rev = self.pair("triage")
        rec = s.record
        cases = {
            "rev moved": ("t", [dataclasses.replace(s, triage_ready=((cid, rev + 1),))]),
            "link gone": ("t", [dataclasses.replace(s, links=(), triage_ready=())]),
            "re-frozen, triage": ("t", [dataclasses.replace(
                s, record=dataclasses.replace(rec, instance="i2"))]),
            "re-frozen, review": ("v", [dataclasses.replace(
                s, record=dataclasses.replace(rec, instance="i2"))]),
            "gone": ("v", []),
            "output lost": ("v", [dataclasses.replace(
                s, review=fp.Review("unavailable", "capture_missing"))]),
        }
        for name, (key, after) in cases.items():
            for when in ("during_readiness", "during_submit"):
                with self.subTest(name, when=when):
                    app = self.frozen_app(s)

                    async def change():
                        self.src.set(*after)
                    setattr(self.deliver, when, change)
                    async with app.run_test(size=SIZE) as pilot:
                        await self.on_agent(app, pilot)
                        n = self.src.scans
                        await pilot.press(key)
                        await self.settled(app, pilot)
                        await self.until(pilot, lambda: isinstance(
                            app.screen, actions.ResultDialog), "result panel")
                        self.assertFalse(self.toast_with("re-checking"))
                        await pilot.press("escape")
                        await self.fresh(app, pilot)
                        self.assertGreater(self.src.scans, n)
                    self.assertEqual(self.deliver.submitted, [])
                    self.assertEqual(len(self.deliver.typed), when == "during_submit")

    async def test_an_item_gone_from_the_store(self):
        cid, rev = self.pair("triage")
        app = self.frozen_app(dataclasses.replace(
            self.triage_agent(), next=fp.NextAction("triage", "c999", "x"),
            triage_ready=(("c999", rev),)))
        async with app.run_test(size=SIZE) as pilot:
            await self.on_agent(app, pilot)
            await pilot.press("enter")
            await self.until(pilot, lambda: self.toast_with("nothing sent"), "refused")
        self.assertEqual(self.deliver.lines, [])


# -- the whole loop ------------------------------------------------------------------------

class FrozenWorkflowE2E(tfp.Case):
    """Real records, receipts, store and status source; the sitrep agent is
    played by ``play``, which runs the real review commands."""

    def test_one_agent_from_listed_to_ready_to_drop(self):
        rid = self.make_record(tfp.TEXT)
        other = self.make_record(tfp.TEXT, window="agent-pick-2", task="43")
        self.certify(rid, "links=1")
        self.add("task", "Unrelated work")
        env = {agent_sessions.SESSIONS_ENV: self.env[agent_sessions.SESSIONS_ENV],
               "AIT_SKIP_TERMINAL_CHECK": "1"}
        with mock.patch.dict(os.environ, env), \
                mock.patch.object(actions, "FROZEN_STATUS_INTERVAL", 3600.0):
            os.environ.pop("AITASK_SITREP_DIR", None)
            tr.asyncio.run(self.walk(rid, other))

    def play_part(self, rid):
        b = self.bind(rid)
        self.ifocus("read", rid, *b, "--max-lines", "2")
        self.note_ok(rid, b, "none", "L2:0", ["L1-L1 something"])

    def play_rest(self, rid):
        pointer = self.retain(rid, "1-1")
        self.decision = self.add("question", "Keep the old name?", agent="agent-pick-1",
                                 task="t42", sources=(pointer,))
        self.complete(rid, self.decision)

    async def walk(self, rid, other):
        case = tr._ReqCase()
        deliver = tr.FakeDeliver()
        turns = [self.play_part, self.play_rest]
        toasts = []

        async def play():
            turns.pop(0)(rid)
        deliver.during_submit = None
        app = appmod.SitrepTuiApp(
            str(self.repo), str(self.store()), reload_interval=3600.0,
            roles_probe=lambda: tr.RUNNING, deliver=deliver,
            frozen_status=frozen.StatusSource())
        notify = app.notify
        app.notify = lambda m, *a, **k: (toasts.append(str(m)), notify(m, *a, **k))[1]
        until = lambda cond, what: case.until(pilot, cond, what)  # noqa: E731

        async def checked():
            await until(lambda: app.frozen_fresh() and not app._agent_scan_busy, "checked")
            await pilot.pause()

        def next_():
            return str(app.screen.query_one("#fa-links").get_option_at_index(0).prompt)

        async with app.run_test(size=SIZE) as pilot:
            await until(lambda: app.agent_state == "running", "agent")
            app._select_tab("frozen")
            await checked()
            app._list().highlighted = app._list().get_option_index(f"frz:{rid}")
            await pilot.press("enter")
            await until(lambda: isinstance(app.screen, appmod.FrozenAgentScreen), "agent")
            await checked()
            screen = app.screen
            self.assertIn("Start the review", next_())
            self.assertIn("Drop", screen.body_text())
            self.assertIn("not finished", screen.body_text())

            await pilot.press("v")
            await until(lambda: len(deliver.submitted) == 1 and not app._request_inflight, "v")
            await checked()
            self.assertIn("Start the review", next_(), "asked is not done")
            await play()
            app._frozen_facts_moved()
            await checked()
            self.assertIn("Resume the review", next_())
            self.assertIn("2 of 3 lines read", screen.body_text())

            await pilot.press("enter")
            await until(lambda: len(deliver.submitted) == 2 and not app._request_inflight, "2")
            await play()
            await app._poll_store()
            app._frozen_facts_moved()
            await checked()
            self.assertIn(f"Decide {self.decision}", next_())

            await pilot.press("enter")
            await until(lambda: isinstance(app.screen, appmod.ItemDetailScreen), "item")
            await pilot.press("x")
            await until(lambda: isinstance(app.screen, actions.DismissDialog), "dialog")
            before = (self.store() / "todo.md").read_bytes()
            await pilot.press("escape")
            await until(lambda: isinstance(app.screen, appmod.ItemDetailScreen), "cancelled")
            self.assertEqual((self.store() / "todo.md").read_bytes(), before)
            await pilot.press("escape")
            await until(lambda: app.screen is screen, "the same agent")
            await checked()
            self.assertIn(f"Decide {self.decision}", next_())

            await pilot.press("enter")
            await until(lambda: isinstance(app.screen, appmod.ItemDetailScreen), "item")
            await pilot.press("x")
            await until(lambda: isinstance(app.screen, actions.DismissDialog), "dialog")
            app.screen.query_one("#dd-reason").value = "keep it"
            await pilot.press("enter")
            await until(lambda: app.screen is screen, "back on the same agent")
            await checked()
            self.assertIn("Ready to drop", next_())
            self.assertIn("finished", screen.body_text())
            self.assertNotIn("not finished", screen.body_text())
            self.assertEqual(screen.status.record.id, rid)
        self.assertEqual(deliver.lines, [f">a {rid}", f">a {rid}"])
        item = st.load_todo(str(self.store())).items[int(self.decision[1:])]
        self.assertEqual((item.state, item.outcome), ("dismissed", "user: keep it"))
        self.assertIsNotNone(self.record(rid), "nothing was dropped")
        self.assertIsNotNone(self.record(other))


if __name__ == "__main__":
    unittest.main(verbosity=1)
