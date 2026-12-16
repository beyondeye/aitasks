"""The F frozen viewers dialog (t2462_3).

Four layers, each pinned on its own:

`CensusParseTests` / `DispatchPlanTests` / `SettleTests` / `ReportTextTests`
    The pure layer in `monitor/frozen_fleet_dialog.py`: the census wire, the
    eligibility rule, the dispatch planner, the outcome interpreter and the
    text. Absence from the census is NEVER deletion — the census lists only
    `frozen` records — which `SettleTests` pins from every side.

`ReadRecordsStrictTests`
    `agent_sessions.read_records_strict`: one store load for many ids, and an
    unreadable store is its own answer, never an empty one.

`FleetModalTests` / `CloseConfirmationFitTests`
    The real widgets under `App.run_test` at the 40-column minimonitor width
    and at 80: geometry, the two-line rows, focus, marking and the dismiss
    contract; and the close confirmation, mounted at 40×20 in all three
    own-window variants, with title, warning and both buttons on screen.

`FleetBatchTests` / `FleetPollTests`
    The mixin in both apps: the `#`-escaped detached job, the batch argv, the
    close confirmation, one batch at a time (owner-token release), and the
    deadline-bounded outcome poll under a controlled clock.

Run: python3 tests/test_frozen_fleet_dialog.py
"""
from __future__ import annotations

import asyncio
import os
import shlex
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "board"))

os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

import agent_sessions  # noqa: E402
from textual.app import App  # noqa: E402

from monitor import frozen_fleet_dialog as ffd  # noqa: E402
from monitor import monitor_shared  # noqa: E402
from monitor.minimonitor_app import MiniMonitorApp  # noqa: E402
from monitor.monitor_app import MonitorApp  # noqa: E402
from monitor.monitor_shared import FreezeConfirmDialog  # noqa: E402

BOTH_APPS = (MonitorApp, MiniMonitorApp)
SESSION = "demo"
ROOT_A = "/fleet/alpha"
ROOT_B = "/fleet/b|eta x"   # a `|` and a space inside the root field
TS = "2026-12-15T08:00:00Z"

WIRE = "\n".join([
    f"CENSUS_ROOT:ok|alpha|1|1|1|1|1|0|{ROOT_A}",
    f"CENSUS:aa11|open|%5|agent-t1|1|{TS}|{ROOT_A}",
    f"CENSUS:bb22|exited|%6|agent-t2|2|{TS}|{ROOT_A}",
    f"CENSUS:cc33|gone|-|agent-t3|3|{TS}|{ROOT_A}",
    f"CENSUS:dd44|stranded|-|agent-t4||{TS}|{ROOT_A}",
    f"CENSUS:ee55|survivor|-|agent-t5|5|{TS}|{ROOT_A}",
    f"CENSUS_ROOT:missing|beta|0|0|1|0|0|1|{ROOT_B}",
    f"CENSUS:ff66|gone|-|agent-x|9|{TS}|{ROOT_B}",
    f"CENSUS_ERROR:gg77|tmux_unreachable|{ROOT_B}",
    "CENSUS_ERROR:hh88|root_unprintable",
    "CENSUS_COUNT:6",
])


def census():
    c = ffd.parse_census(WIRE)
    assert c.ok, c.problem
    return c


def rec(rid):
    return next(r for r in census().records if r.id == rid)


def wire(*lines, count=None):
    """A census whose CENSUS_COUNT matches its CENSUS lines unless overridden."""
    n = sum(1 for ln in lines if ln.startswith("CENSUS:")) if count is None else count
    return "\n".join([*lines, f"CENSUS_COUNT:{n}"])


# --- the pure layer ----------------------------------------------------------


class CensusParseTests(unittest.TestCase):
    def test_the_wire_sample_parses_into_roots_records_and_errors(self):
        c = census()
        self.assertTrue(c.ok)
        self.assertEqual([r.name for r in c.roots], ["alpha", "beta"])
        self.assertEqual([r.id for r in c.roots[0].records],
                         ["aa11", "bb22", "cc33", "dd44", "ee55"])
        self.assertEqual(c.roots[0].counts, (1, 1, 1, 1, 1))
        self.assertEqual(c.roots[1].errors, (("gg77", "tmux_unreachable"),))
        self.assertEqual(c.unprintable, ("hh88",))
        self.assertEqual(c.frozen_count, 8)

    def test_a_root_with_a_pipe_and_spaces_survives(self):
        r = rec("ff66")
        self.assertEqual(r.root, ROOT_B)
        self.assertEqual((r.root_state, r.root_name), ("missing", "beta"))

    def test_an_empty_task_id_is_kept_empty(self):
        self.assertEqual(rec("dd44").task_id, "")

    def test_untrustworthy_output_is_not_ok(self):
        cases = {
            "store failure": "CENSUS_ERROR:*|store unreadable",
            "malformed line": wire(f"CENSUS_ROOT:ok|a|1|0|0|0|0|0|{ROOT_A}",
                                   f"CENSUS:aa11|open|%5|{ROOT_A}"),
            "unknown kind": wire(f"CENSUS_ROOT:ok|a|1|0|0|0|0|0|{ROOT_A}",
                                 f"CENSUS:aa11|zombie|%5|w|1|{TS}|{ROOT_A}"),
            "root mismatch": wire(f"CENSUS_ROOT:ok|a|1|0|0|0|0|0|{ROOT_A}",
                                  f"CENSUS:aa11|open|%5|w|1|{TS}|/other"),
            "no root group": wire(f"CENSUS:aa11|open|%5|w|1|{TS}|{ROOT_A}"),
            "missing count": f"CENSUS_ROOT:ok|a|0|0|0|0|0|0|{ROOT_A}",
            "wrong count": wire(f"CENSUS_ROOT:ok|a|1|0|0|0|0|0|{ROOT_A}",
                                f"CENSUS:aa11|open|%5|w|1|{TS}|{ROOT_A}",
                                count=2),
            "runner error": "ERROR:aitask_frozen.sh timed out after 20.0s",
            "empty": "",
        }
        for label, text in cases.items():
            with self.subTest(case=label):
                c = ffd.parse_census(text)
                self.assertFalse(c.ok)
                self.assertTrue(c.problem)
        self.assertEqual(
            ffd.parse_census("CENSUS_ERROR:*|store unreadable").problem,
            "store unreadable")

    def test_an_all_errors_census_is_a_good_census(self):
        """tmux unreachable: every record is a per-id error, rc 0, count 0.
        That is information about the records, not a broken read."""
        c = ffd.parse_census(wire(
            f"CENSUS_ROOT:ok|a|0|0|0|0|0|2|{ROOT_A}",
            f"CENSUS_ERROR:aa11|tmux_unreachable|{ROOT_A}",
            f"CENSUS_ERROR:bb22|tmux_unreachable|{ROOT_A}"))
        self.assertTrue(c.ok, c.problem)
        self.assertEqual(ffd.census_readings(c),
                         {"aa11": "error:tmux_unreachable",
                          "bb22": "error:tmux_unreachable"})

    def test_readings_name_kinds_errors_and_leave_absent_ids_out(self):
        readings = ffd.census_readings(census())
        self.assertEqual(readings["aa11"], "open")
        self.assertEqual(readings["cc33"], "gone")
        self.assertEqual(readings["gg77"], "error:tmux_unreachable")
        self.assertEqual(readings["hh88"], "error:root_unprintable")
        self.assertNotIn("zz99", readings)


class DispatchPlanTests(unittest.TestCase):
    def plan(self, ids, action, current_root=ROOT_A, session=SESSION):
        return ffd.plan_dispatch([rec(i) for i in ids], action,
                                 current_root=current_root, session=session)

    def test_open_in_the_current_root_passes_the_session(self):
        targets, skipped = self.plan(["bb22", "cc33", "dd44"], "open")
        self.assertEqual([t.argv for t in targets], [
            ("reopen", "bb22", "--session", SESSION),
            ("reopen", "cc33", "--session", SESSION),
            ("reopen", "dd44", "--session", SESSION)])
        self.assertEqual(skipped, [])

    def test_a_foreign_ok_root_opens_without_the_session(self):
        targets, _ = self.plan(["cc33"], "open", current_root="/somewhere/else")
        self.assertEqual(targets[0].argv, ("reopen", "cc33"))

    def test_an_unregistered_current_root_is_actionable(self):
        targets, skipped = self.plan(["ff66"], "open", current_root=ROOT_B)
        self.assertEqual(targets[0].argv,
                         ("reopen", "ff66", "--session", SESSION))
        self.assertEqual(skipped, [])

    def test_a_foreign_non_ok_root_and_a_survivor_are_never_targets(self):
        targets, skipped = self.plan(["ff66", "ee55"], "open")
        self.assertEqual(targets, [])
        self.assertEqual([why for _r, why in skipped],
                         ["root not actionable", "survivor"])
        self.assertFalse(ffd.record_selectable(rec("ff66"), ROOT_A))
        self.assertFalse(ffd.record_selectable(rec("ee55"), ROOT_A))
        self.assertTrue(ffd.record_selectable(rec("ff66"), ROOT_B))

    def test_close_uses_the_census_pane_as_the_expectation(self):
        targets, skipped = self.plan(["aa11", "bb22", "cc33", "dd44"], "close")
        self.assertEqual([t.argv for t in targets], [
            ("close", "aa11", "--expect-pane", "%5"),
            ("close", "bb22", "--expect-pane", "%6")])
        self.assertEqual([why for _r, why in skipped],
                         ["already closed", "stranded — open adopts it"])

    def test_an_open_viewer_is_skipped_by_open(self):
        targets, skipped = self.plan(["aa11"], "open")
        self.assertEqual((targets, [w for _r, w in skipped]),
                         ([], ["already open"]))

    def test_a_malformed_pane_is_never_dispatched(self):
        bad = rec("aa11")._replace(pane="%5; rm")
        targets, skipped = ffd.plan_dispatch([bad], "close",
                                             current_root=ROOT_A,
                                             session=SESSION)
        self.assertEqual(targets, [])
        self.assertEqual(skipped[0][1], "viewer pane unknown")


class SettleTests(unittest.TestCase):
    def test_moved_pending_and_census_errors(self):
        out = ffd.settle("open", ["a", "b", "c"],
                         {"a": "open", "b": "gone", "c": "error:tmux_unreachable"},
                         None)
        self.assertEqual(out, {"a": "moved", "b": "pending",
                               "c": "transient:tmux_unreachable"})
        self.assertFalse(ffd.is_terminal(out["c"]))

    def test_an_unreadable_census_is_transient_for_everyone(self):
        out = ffd.settle("close", ["a"], None, None,
                         census_problem="census timed out")
        self.assertEqual(out, {"a": "transient:census timed out"})

    def test_absence_is_resolved_only_by_the_strict_read(self):
        frozen = SimpleNamespace(state="frozen")
        restoring = SimpleNamespace(state="restoring")
        live = SimpleNamespace(state="live")
        out = ffd.settle("close", ["f", "r", "l", "d"], {},
                         ("ok", {"f": frozen, "r": restoring, "l": live,
                                 "d": None}))
        self.assertEqual(out, {"f": "absent_frozen", "r": "not_frozen:restoring",
                               "l": "not_frozen:live", "d": "deleted"})
        self.assertFalse(ffd.is_terminal(out["f"]))
        self.assertTrue(all(ffd.is_terminal(out[k]) for k in "rld"))

    def test_no_strict_answer_is_never_deletion(self):
        for status, why in (("unreadable", "store unreadable"),
                            ("timeout", "store read timed out"),
                            ("deadline", "no time left to check")):
            with self.subTest(status=status):
                out = ffd.settle("open", ["a"], {}, (status, {}))
                self.assertEqual(out, {"a": f"unknown:{why}"})
                self.assertFalse(ffd.is_terminal(out["a"]))

    def test_a_missing_or_blank_store_is_no_evidence(self):
        for status, why in (("missing", "sessions store missing"),
                            ("blank", "sessions store blank")):
            with self.subTest(status=status):
                out = ffd.settle("close", ["a"], {}, (status, {}))
                self.assertEqual(out, {"a": f"unknown:{why}"})
                self.assertFalse(ffd.is_terminal(out["a"]))

    def test_expected_kinds_and_grace(self):
        self.assertEqual(ffd.expected_kind("open"), "open")
        self.assertEqual(ffd.expected_kind("close"), "gone")
        self.assertEqual(ffd.fleet_grace(1), 12.0)
        self.assertEqual(ffd.fleet_grace(5), 20.0)
        self.assertEqual(ffd.fleet_grace(100), 60.0)


class ReportTextTests(unittest.TestCase):
    def targets(self, *ids, action="open"):
        targets, _ = ffd.plan_dispatch([rec(i) for i in ids], action,
                                       current_root=ROOT_A, session=SESSION)
        return targets

    def test_all_moved_is_not_a_warning(self):
        t = self.targets("bb22", "cc33")
        text, warn = ffd.summarize_outcome(
            "open", t, [], {"bb22": "moved", "cc33": "moved"},
            deadline_hit=False)
        self.assertFalse(warn)
        self.assertEqual(text.splitlines()[0], "Opened 2/2 viewer(s)")
        self.assertIn("alpha: 2 opened", text)

    def test_every_outcome_is_named(self):
        t = self.targets("bb22", "cc33", "dd44")
        verdicts = {"bb22": "pending", "cc33": "unknown:store unreadable",
                    "dd44": "not_frozen:restoring"}
        text, warn = ffd.summarize_outcome(
            "open", t, [(rec("aa11"), "already open")], verdicts,
            deadline_hit=True)
        self.assertTrue(warn)
        self.assertIn("Opened 0/3", text)
        self.assertIn("1 not yet moved", text)
        self.assertIn("1 outcome unknown (store unreadable)", text)
        self.assertIn("1 no longer frozen (restoring)", text)
        self.assertIn("skipped 1 already open", text)
        self.assertNotIn("no longer exists", text)

    def test_deletion_is_reported_only_from_a_deleted_verdict(self):
        t = self.targets("aa11", action="close")
        text, _ = ffd.summarize_outcome("close", t, [], {"aa11": "deleted"},
                                        deadline_hit=False)
        self.assertIn("1 record no longer exists", text)

    def test_two_roots_sharing_a_name_never_merge(self):
        c = ffd.parse_census(wire(
            "CENSUS_ROOT:ok|alpha|1|0|0|0|0|0|/work/alpha",
            f"CENSUS:aa11|open|%5|agent-t1|1|{TS}|/work/alpha",
            "CENSUS_ROOT:unregistered|alpha|1|0|0|0|0|0|/old/alpha",
            f"CENSUS:bb22|open|%6|agent-t2|2|{TS}|/old/alpha"))
        self.assertTrue(c.ok, c.problem)
        self.assertEqual([r.label for r in c.roots],
                         ["[work] alpha", "[old] alpha"])
        self.assertEqual([r.tag for r in c.roots], ["work", "old"])
        targets, _ = ffd.plan_dispatch(c.records, "close",
                                       current_root="/old/alpha",
                                       session=SESSION)
        self.assertEqual(len(targets), 2)
        text, _warn = ffd.summarize_outcome(
            "close", targets, [], {"aa11": "moved", "bb22": "pending"},
            deadline_hit=True)
        self.assertIn("[work] alpha: 1 closed", text)
        self.assertIn("[old] alpha: 1 not yet moved", text)

    def test_root_labels_and_short_ids(self):
        self.assertEqual(ffd.root_labels([("a", "/x/a"), ("b", "/y/b")]),
                         {"/x/a": "a", "/y/b": "b"})
        # The shared suffix is dropped: only the differing part is the tag.
        self.assertEqual(
            ffd.root_labels([("a", "/p/q/a"), ("a", "/r/q/a")]),
            {"/p/q/a": "[p] a", "/r/q/a": "[r] a"})
        self.assertEqual(
            ffd.root_tags([("n", "/production/customer-notifications"),
                           ("n", "/prototype/customer-notifications")]),
            {"/production/customer-notifications": "production",
             "/prototype/customer-notifications": "prototype"})
        self.assertEqual(ffd.root_tags([("x", "/a/x"), ("x", "/b/a/x")]),
                         {"/a/x": "/", "/b/a/x": "b"})

    def test_visible_root_headers_are_pairwise_distinct_at_every_width(self):
        """THE invariant, checked on the CLIPPED text at every width the row
        can have — including the cases a label chosen before clipping lost."""
        def root(name, path):
            return ffd.CensusRoot("ok", name, (0,) * 5, path, (), ())

        cases = {
            "shared name, core mid-path": [
                root("app", "/customer-prod-us-east-1/app"),
                root("app", "/customer-test-us-east-1/app")],
            "distinct long names": [
                root("customer-notifications-service-prod",
                     "/srv/customer-notifications-service-prod"),
                root("customer-notifications-service-test",
                     "/srv/customer-notifications-service-test")],
            "shared long name": [
                root("customer-notifications", "/production/customer-notifications"),
                root("customer-notifications", "/prototype/customer-notifications")],
            "three, two sharing a word": [
                root("app", "/x/alpha-one-a/app"),
                root("app", "/x/alpha-one-b/app"),
                root("app", "/x/beta/app")],
            "one path inside another": [
                root("x", "/a/x"), root("x", "/b/a/x")],
            "unique names stay plain": [
                root("alpha", "/w/alpha"), root("beta", "/w/beta")],
        }
        for label, roots in cases.items():
            for budget in range(3, 41):
                with self.subTest(case=label, budget=budget):
                    heads = ffd.visible_root_headers(roots, budget)
                    shown = [ffd._clip_cells(heads[r.root], budget)
                             for r in roots]
                    self.assertEqual(len(set(shown)), len(roots), shown)
        plain = ffd.visible_root_headers(cases["unique names stay plain"], 30)
        self.assertEqual(sorted(plain.values()), ["alpha", "beta"])
        self.assertEqual(
            ffd.short_ids(["1a2b3c4d", "1a2b9e8f", "5c6d7e8f"]),
            {"1a2b3c4d": "1a2b3", "1a2b9e8f": "1a2b9", "5c6d7e8f": "5c6d7"})
        self.assertEqual(ffd.short_ids(["1a2b3c4d", "5c6d7e8f"]),
                         {"1a2b3c4d": "1a2b", "5c6d7e8f": "5c6d"})

    def test_nothing_to_do_names_the_reasons(self):
        self.assertEqual(
            ffd.nothing_to_do_text("close", [(rec("cc33"), "already closed"),
                                             (rec("ff66"), "already closed")]),
            "Nothing to close: 2 already closed")

    def test_close_confirmation_never_promises_a_window_closes(self):
        for own in ("no", "yes", "unknown"):
            with self.subTest(own=own):
                title, body = ffd.close_confirmation(3, own)
                self.assertEqual(title, "Close 3 viewer(s)?")
                text = body.plain
                self.assertIn("Records are kept", text)
                self.assertIn("unless another agent shares its window", text)
                self.assertIn("Hand-started monitors stay", text)
                self.assertEqual("may close" in text, own == "yes")
                self.assertEqual("Could not check this window" in text,
                                 own == "unknown")

    def test_resolve_titles_degrades_to_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = rec("aa11")._replace(root=tmp)
            self.assertEqual(ffd.resolve_titles([r, rec("dd44")]),
                             {"aa11": "", "dd44": ""})


# --- read_records_strict -----------------------------------------------------


class ReadRecordsStrictTests(unittest.TestCase):
    def test_one_load_for_many_ids(self):
        sf = mock.Mock()
        sf.by_id.side_effect = lambda rid: (None if rid == "missing"
                                            else SimpleNamespace(id=rid))
        with mock.patch.object(agent_sessions, "load", return_value=sf) as load:
            status, recs = agent_sessions.read_records_strict(
                ["a", "b", "missing"])
        self.assertEqual(load.call_count, 1)
        self.assertEqual(status, "ok")
        self.assertEqual(recs["a"].id, "a")
        self.assertIsNone(recs["missing"])

    def test_an_unreadable_store_is_its_own_answer(self):
        for exc in (agent_sessions.MalformedSessionsError("bad"),
                    OSError("eio")):
            with self.subTest(exc=type(exc).__name__):
                with mock.patch.object(agent_sessions, "load",
                                       side_effect=exc):
                    self.assertEqual(
                        agent_sessions.read_records_strict(["a"]),
                        ("unreadable", {}))
                    self.assertEqual(agent_sessions.read_record_strict("a"),
                                     ("unreadable", None))

    def test_require_store_needs_a_parsed_store(self):
        """The F poll's read: a missing or blank file is not an empty store
        there. Only a file that parses — even as a valid EMPTY store — answers
        ``ok``, where absence really is deletion."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sessions.json"
            self.assertEqual(agent_sessions.read_records_strict(
                ["a"], path, require_store=True), ("missing", {}))
            path.write_text("  \n", encoding="utf-8")
            self.assertEqual(agent_sessions.read_records_strict(
                ["a"], path, require_store=True), ("blank", {}))
            path.write_text("{not json", encoding="utf-8")
            self.assertEqual(agent_sessions.read_records_strict(
                ["a"], path, require_store=True), ("unreadable", {}))
            path.unlink()
            agent_sessions.dump(agent_sessions._empty(), path)
            self.assertTrue(path.read_text(encoding="utf-8").strip())
            self.assertEqual(agent_sessions.read_records_strict(
                ["a"], path, require_store=True), ("ok", {"a": None}))

    def test_without_the_flag_missing_and_blank_stay_empty_stores(self):
        """The single-record contract (t2462_2's close poll) is unchanged."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sessions.json"
            self.assertEqual(agent_sessions.read_record_strict("a", path),
                             ("ok", None))
            self.assertEqual(agent_sessions.read_records_strict(["a"], path),
                             ("ok", {"a": None}))
            path.write_text("\n", encoding="utf-8")
            self.assertEqual(agent_sessions.read_record_strict("a", path),
                             ("ok", None))

    def test_the_single_form_keeps_its_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sessions.json"
            self.assertEqual(agent_sessions.read_record_strict("x", path),
                             ("ok", None))
            path.write_text("{not json", encoding="utf-8")
            self.assertEqual(agent_sessions.read_record_strict("x", path),
                             ("unreadable", None))


# --- the widgets ---------------------------------------------------------------


class _Host(App):
    def __init__(self, screen_factory):
        super().__init__()
        self._factory = screen_factory
        self.results: list = []

    def on_mount(self) -> None:
        self.push_screen(self._factory(), self.results.append)


def _inside(region, size) -> bool:
    return (region.x >= 0 and region.y >= 0
            and region.right <= size[0] and region.bottom <= size[1])


def _screen_text(app) -> str:
    return "\n".join(strip.text for strip in
                     app.screen._compositor.render_strips(app.screen.size))


class FleetModalTests(unittest.TestCase):
    def run_modal(self, size, steps, current_root=ROOT_A):
        out: dict = {}

        async def runner():
            app = _Host(lambda: ffd.FrozenFleetModal(
                census(), {"aa11": "Fix the parser"},
                current_root=current_root))
            async with app.run_test(size=size) as pilot:
                await pilot.pause()
                await pilot.pause()
                await steps(app, pilot, out)
            out["results"] = list(app.results)

        asyncio.run(runner())
        return out

    def test_geometry_rows_and_focus_at_both_widths(self):
        for size in ((40, 30), (80, 30)):
            with self.subTest(size=size):
                async def steps(app, pilot, out):
                    modal = app.screen
                    out["dialog"] = modal.query_one("#fleet-dialog").region
                    rows = list(modal.query(ffd._FleetRow))
                    out["heights"] = {r.region.height for r in rows
                                      if r.region.height}
                    out["focusable"] = [
                        (type(r).__name__, getattr(getattr(r, "record", None),
                                                   "id", None))
                        for r in rows if r.can_focus]
                    out["focused"] = app.focused
                    out["xnarrow"] = modal.has_class("xnarrow")
                    out["text"] = _screen_text(app)

                out = self.run_modal(size, steps)
                self.assertTrue(_inside(out["dialog"], size), out["dialog"])
                self.assertEqual(out["heights"], {2})
                self.assertEqual(out["focusable"], [
                    ("_FleetRootRow", None), ("_FleetRecordRow", "aa11"),
                    ("_FleetRecordRow", "bb22"), ("_FleetRecordRow", "cc33"),
                    ("_FleetRecordRow", "dd44")])
                self.assertIsInstance(out["focused"], ffd._FleetRootRow)
                self.assertEqual(out["xnarrow"], size[0] == 40)
                self.assertIn("Frozen agents (8)", out["text"])
                self.assertIn("t1 Fix the", out["text"])

    def test_space_on_a_root_marks_its_selectable_records_then_open(self):
        async def steps(app, pilot, out):
            await pilot.press("space")
            await pilot.press("o")
            await pilot.pause()

        out = self.run_modal((40, 30), steps)
        choice = out["results"][0]
        self.assertEqual(choice.action, "open")
        self.assertEqual([r.id for r in choice.records],
                         ["aa11", "bb22", "cc33", "dd44"])

    def test_space_on_a_record_and_close(self):
        async def steps(app, pilot, out):
            await pilot.press("down")     # aa11
            await pilot.press("down")     # bb22
            await pilot.press("space")
            await pilot.press("c")
            await pilot.pause()

        choice = self.run_modal((80, 30), steps)["results"][0]
        self.assertEqual((choice.action, [r.id for r in choice.records]),
                         ("close", ["bb22"]))

    def test_a_marks_all_then_none(self):
        async def steps(app, pilot, out):
            await pilot.press("a")
            out["first"] = set(app.screen._selected)
            await pilot.press("a")
            out["second"] = set(app.screen._selected)

        out = self.run_modal((40, 30), steps)
        self.assertEqual(out["first"], {"aa11", "bb22", "cc33", "dd44"})
        self.assertEqual(out["second"], set())

    def test_an_empty_selection_stays_open(self):
        async def steps(app, pilot, out):
            await pilot.press("o")
            await pilot.pause()
            out["still"] = isinstance(app.screen, ffd.FrozenFleetModal)

        out = self.run_modal((40, 30), steps)
        self.assertTrue(out["still"])
        self.assertEqual(out["results"], [])

    def test_reread_and_cancel(self):
        for key, expected in (("r", "reread"), ("q", None), ("escape", None)):
            with self.subTest(key=key):
                async def steps(app, pilot, out, key=key):
                    await pilot.press(key)
                    await pilot.pause()

                results = self.run_modal((40, 30), steps)["results"]
                got = results[0].action if results[0] is not None else None
                self.assertEqual(got, expected)

    def test_the_current_unregistered_root_is_selectable(self):
        async def steps(app, pilot, out):
            out["focusable"] = [getattr(getattr(r, "record", None), "id", None)
                                for r in app.screen.query(ffd._FleetRow)
                                if r.can_focus]

        out = self.run_modal((40, 30), steps, current_root=ROOT_B)
        self.assertIn("ff66", out["focusable"])


class FleetRowIdentityTests(unittest.TestCase):
    """Rows must stay distinguishable when clipped at the minimonitor's width."""

    def render(self, text, size, current_root=ROOT_A):
        out: dict = {}

        async def runner():
            app = _Host(lambda: ffd.FrozenFleetModal(
                ffd.parse_census(text), {}, current_root=current_root))
            async with app.run_test(size=size) as pilot:
                await pilot.pause()
                await pilot.pause()
                out["text"] = _screen_text(app)
                out["seconds"] = [
                    row.render().plain.split("\n")[1]
                    for row in app.screen.query(ffd._FleetRecordRow)]
                out["root_firsts"] = [
                    row.render().plain.split("\n")[0]
                    for row in app.screen.query(ffd._FleetRootRow)]

        asyncio.run(runner())
        return out

    def test_four_records_of_one_task_and_window_stay_distinct_at_40x20(self):
        ids = ["1a2b3c4d", "1a2b9e8f", "5c6d7e8f", "9f8e7d6c"]
        stamps = ["2026-12-12T08:00:00Z", "2026-12-13T09:15:00Z",
                  "2026-12-14T10:30:00Z", "2026-12-15T11:45:00Z"]
        lines = [f"CENSUS_ROOT:ok|alpha|0|0|4|0|0|0|{ROOT_A}"]
        lines += [f"CENSUS:{i}|gone|-|agent-pick-2462_3|2462_3|{t}|{ROOT_A}"
                  for i, t in zip(ids, stamps)]
        out = self.render(wire(*lines), (40, 20))
        self.assertEqual(len(set(out["seconds"])), 4, out["seconds"])
        short = ffd.short_ids(ids)
        for rid, stamp in zip(ids, stamps):
            token = f"{short[rid]} {ffd.short_frozen_stamp(stamp)}"
            self.assertIn(token, out["text"])

    def test_colliding_root_names_are_labelled_on_screen(self):
        out = self.render(wire(
            "CENSUS_ROOT:ok|alpha|1|0|0|0|0|0|/work/alpha",
            f"CENSUS:aa11|open|%5|w|1|{TS}|/work/alpha",
            "CENSUS_ROOT:ok|alpha|1|0|0|0|0|0|/old/alpha",
            f"CENSUS:bb22|open|%6|w|2|{TS}|/old/alpha"), (80, 30))
        self.assertIn("‹work› alpha", out["text"])
        self.assertIn("‹old› alpha", out["text"])

    def test_colliding_long_names_stay_distinct_at_40x20(self):
        """The review case: a long shared name, one unregistered current root
        and one registered root. Clipped at 40 columns, the headers must still
        name what differs, not the repeated project name."""
        prod = "/production/customer-notifications"
        proto = "/prototype/customer-notifications"
        out = self.render(wire(
            f"CENSUS_ROOT:ok|customer-notifications|1|0|0|0|0|0|{prod}",
            f"CENSUS:aa11|open|%5|agent-t1|1|{TS}|{prod}",
            f"CENSUS_ROOT:unregistered|customer-notifications|1|0|0|0|0|0|{proto}",
            f"CENSUS:bb22|open|%6|agent-t2|2|{TS}|{proto}"),
            (40, 20), current_root=proto)
        firsts = out["root_firsts"]
        self.assertEqual(len(firsts), 2)
        self.assertNotEqual(firsts[0], firsts[1])
        self.assertIn("‹production›", firsts[0])
        self.assertIn("‹prototype›", firsts[1])

    def test_a_core_mid_path_stays_distinct_at_40x20(self):
        """Review case: the difference sits between a shared prefix and a
        shared suffix of the path; the names are equal."""
        a = "/customer-prod-us-east-1/app"
        b = "/customer-test-us-east-1/app"
        out = self.render(wire(
            f"CENSUS_ROOT:ok|app|1|0|0|0|0|0|{a}",
            f"CENSUS:aa11|open|%5|w|1|{TS}|{a}",
            f"CENSUS_ROOT:unregistered|app|1|0|0|0|0|0|{b}",
            f"CENSUS:bb22|open|%6|w|2|{TS}|{b}"), (40, 20), current_root=b)
        firsts = out["root_firsts"]
        self.assertNotEqual(firsts[0], firsts[1])
        self.assertIn("prod", firsts[0])
        self.assertIn("test", firsts[1])

    def test_distinct_names_that_clip_alike_stay_distinct_at_40x20(self):
        """Review case: the NAMES differ, but only past the clip."""
        a = "/srv/customer-notifications-service-prod"
        b = "/srv/customer-notifications-service-test"
        out = self.render(wire(
            f"CENSUS_ROOT:ok|customer-notifications-service-prod|1|0|0|0|0|0|{a}",
            f"CENSUS:aa11|open|%5|w|1|{TS}|{a}",
            f"CENSUS_ROOT:ok|customer-notifications-service-test|1|0|0|0|0|0|{b}",
            f"CENSUS:bb22|open|%6|w|2|{TS}|{b}"), (40, 20))
        firsts = out["root_firsts"]
        self.assertNotEqual(firsts[0], firsts[1])
        self.assertIn("prod", firsts[0])
        self.assertIn("test", firsts[1])

    def test_a_long_tag_keeps_both_ends_at_40x20(self):
        one = "/srv/very-long-directory-name-number-one/app"
        two = "/srv/very-long-directory-name-number-two/app"
        out = self.render(wire(
            f"CENSUS_ROOT:ok|app|1|0|0|0|0|0|{one}",
            f"CENSUS:aa11|open|%5|w|1|{TS}|{one}",
            f"CENSUS_ROOT:ok|app|1|0|0|0|0|0|{two}",
            f"CENSUS:bb22|open|%6|w|2|{TS}|{two}"), (40, 20))
        firsts = out["root_firsts"]
        self.assertNotEqual(firsts[0], firsts[1])
        self.assertIn("one", firsts[0])
        self.assertIn("two", firsts[1])


class CloseConfirmationFitTests(unittest.TestCase):
    """The real `FreezeConfirmDialog` at the minimonitor's 40×20 — the review
    measured a longer draft at 23 rows, which pushed the title off-screen."""

    def test_every_variant_fits_40_by_20(self):
        size = (40, 20)
        for own in ("no", "yes", "unknown"):
            with self.subTest(own=own):
                out: dict = {}

                async def runner(own=own):
                    title, body = ffd.close_confirmation(12, own)
                    app = _Host(lambda: FreezeConfirmDialog(
                        title, body, confirm_label="Close"))
                    async with app.run_test(size=size) as pilot:
                        await pilot.pause()
                        await pilot.pause()
                        modal = app.screen
                        for wid in ("freeze-dialog", "freeze-header",
                                    "freeze-details", "btn-confirm",
                                    "btn-cancel"):
                            out[wid] = modal.query_one(f"#{wid}").region
                        out["text"] = _screen_text(app)

                asyncio.run(runner())
                for wid, region in out.items():
                    if wid == "text":
                        continue
                    self.assertTrue(region.height > 0, wid)
                    self.assertTrue(_inside(region, size), (wid, region))
                self.assertIn("Close 12 viewer(s)?", out["text"])
                self.assertIn("Close", out["text"])
                self.assertIn("Cancel", out["text"])
                if own == "yes":
                    self.assertIn("may close", out["text"])
                if own == "unknown":
                    self.assertIn("Could not check", out["text"])


# --- the mixin -----------------------------------------------------------------


class _FakeMonitor:
    def __init__(self, own_window=(0, "")):
        self.tmux_calls: list[list[str]] = []
        self.async_calls: list[list[str]] = []
        self.own_window = own_window
        self.rc = 0

    def tmux_run(self, args, timeout=5.0):
        self.tmux_calls.append(list(args))
        return (self.rc, "")

    async def tmux_run_async(self, args, timeout=5.0):
        self.async_calls.append(list(args))
        if isinstance(self.own_window, BaseException):
            raise self.own_window
        return self.own_window


class _MixinFixture(unittest.TestCase):
    def armed(self, cls, *, own_window=(0, ""), own_pane="%9",
              project_root=ROOT_A):
        app = cls.__new__(cls)
        app._monitor = _FakeMonitor(own_window)
        app._session = SESSION
        app._project_root = Path(project_root)
        app._own_pane_id = own_pane
        self.notes: list[tuple[str, str]] = []
        self.shown: list = []
        self.workers: list = []
        self.polls: list = []
        app.notify = lambda msg, severity="information", **kw: \
            self.notes.append((str(msg), severity))
        app.call_later = lambda fn, *a: None
        app._refresh_data = lambda: None
        app.push_screen = lambda screen, cb=None: self.shown.append((screen, cb))

        def run_worker(work, **kw):
            self.workers.append(kw.get("name"))
            work.close()

        app.run_worker = run_worker
        app._dispatch_fleet_poll = lambda action, targets, skipped, token: \
            self.polls.append((action, [t.record.id for t in targets], token))
        return app

    def handle(self, app, choice):
        """`_on_frozen_fleet_choice`, with the choice handled inline."""
        app._dispatch_fleet_choice = lambda c, token: asyncio.run(
            app._handle_fleet_choice(c, token))
        app._on_frozen_fleet_choice(choice)

    @staticmethod
    def commands(argv):
        """The detached job's payload, un-escaped and split per command."""
        payload = argv[4].replace("##", "#")
        return [shlex.split(cmd) for cmd in payload.split(" ; ")]


class FleetBatchTests(_MixinFixture):
    def test_the_single_drop_form_is_unchanged_and_hashes_are_escaped(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.armed(cls)
                argv = app._frozen_detached_args(["drop", "7f3a2c1d"])
                self.assertEqual(argv[:4], ["run-shell", "-b", "-t", "=demo:"])
                self.assertEqual(argv[4], shlex.join(
                    [str(monitor_shared._FROZEN_SH), "drop", "7f3a2c1d"]))
                with mock.patch.object(monitor_shared, "_FROZEN_SH",
                                       Path("/opt/a#b/aitask_frozen.sh")):
                    app._session = "trial-#I"
                    argv = app._frozen_detached_args(["drop", "x"])
                self.assertEqual(argv[3], "=trial-#I:")
                self.assertIn("##", argv[4])
                self.assertNotIn("#", argv[4].replace("##", ""))
                self.assertEqual(self.commands(argv),
                                 [["/opt/a#b/aitask_frozen.sh", "drop", "x"]])

    def test_open_dispatches_one_job_with_every_target(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.armed(cls)
                self.handle(app, ffd.FleetChoice(
                    "open", (rec("cc33"), rec("dd44"), rec("aa11"))))
                self.assertEqual(len(app._monitor.tmux_calls), 1)
                sh = str(monitor_shared._FROZEN_SH)
                self.assertEqual(self.commands(app._monitor.tmux_calls[0]), [
                    [sh, "reopen", "cc33", "--session", SESSION],
                    [sh, "reopen", "dd44", "--session", SESSION]])
                self.assertEqual(self.polls[0][:2], ("open", ["cc33", "dd44"]))
                self.assertIs(self.polls[0][2], app._fleet_token)
                self.assertEqual(self.shown, [])

    def test_close_asks_first_and_dispatches_on_confirm(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.armed(cls, own_window=(0, "%9\n%7\n"))
                self.handle(app, ffd.FleetChoice("close", (rec("aa11"),)))
                self.assertEqual(app._monitor.tmux_calls, [])
                screen, cb = self.shown[0]
                self.assertIsInstance(screen, FreezeConfirmDialog)
                self.assertEqual(screen._confirm_label, "Close")
                self.assertEqual(app._monitor.async_calls[0],
                                 ["list-panes", "-t", "%9", "-F", "#{pane_id}"])
                cb(True)
                self.assertEqual(
                    self.commands(app._monitor.tmux_calls[0]),
                    [[str(monitor_shared._FROZEN_SH), "close", "aa11",
                      "--expect-pane", "%5"]])
                self.assertEqual(len(self.polls), 1)

    def test_cancelling_the_close_releases_the_batch(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.armed(cls)
                self.handle(app, ffd.FleetChoice("close", (rec("aa11"),)))
                self.assertIsNotNone(app._fleet_token)
                self.shown[0][1](False)
                self.assertIsNone(app._fleet_token)
                self.assertEqual(app._monitor.tmux_calls, [])

    def test_the_own_window_warning_follows_the_window(self):
        cases = (
            # A target viewer shares this TUI's window.
            ((0, "%9\n%5\n"), "yes"),
            # Only a hand-started monitor and an unrelated pane share it.
            ((0, "%9\n%7\n"), "no"),
            ((1, ""), "unknown"),
        )
        for cls in BOTH_APPS:
            for own_window, expected in cases:
                with self.subTest(app=cls.__name__, expected=expected):
                    app = self.armed(cls, own_window=own_window)
                    self.handle(app, ffd.FleetChoice("close", (rec("aa11"),)))
                    body = self.shown[0][0]._body.plain
                    self.assertEqual("may close" in body, expected == "yes")
                    self.assertEqual("Could not check" in body,
                                     expected == "unknown")
                    self.assertNotIn("closes too.", body)

    def test_a_second_choice_is_refused_while_a_batch_is_held(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.armed(cls)
                self.handle(app, ffd.FleetChoice("close", (rec("aa11"),)))
                token_a = app._fleet_token
                self.handle(app, ffd.FleetChoice("open", (rec("cc33"),)))
                self.assertTrue(any("still running" in n for n, _s in self.notes))
                self.assertEqual(app._monitor.tmux_calls, [])
                self.assertEqual(len(self.shown), 1)
                self.shown[0][1](True)          # confirm A
                self.assertEqual(len(app._monitor.tmux_calls), 1)
                self.assertIs(self.polls[0][2], token_a)
                app._fleet_release(token_a)     # A's poll ends
                self.assertIsNone(app._fleet_token)

    def test_a_stale_release_never_frees_a_newer_batch(self):
        app = self.armed(MonitorApp)
        old = app._fleet_reserve()
        app._fleet_release(old)
        new = app._fleet_reserve()
        app._fleet_release(old)
        self.assertIs(app._fleet_token, new)
        self.assertIsNone(app._fleet_reserve())

    def test_a_cancelled_choice_releases_its_token(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.armed(cls, own_window=asyncio.CancelledError())
                token = app._fleet_reserve()
                with self.assertRaises(asyncio.CancelledError):
                    asyncio.run(app._handle_fleet_choice(
                        ffd.FleetChoice("close", (rec("aa11"),)), token))
                self.assertIsNone(app._fleet_token)

    def test_nothing_to_do_releases_and_says_why(self):
        app = self.armed(MonitorApp)
        self.handle(app, ffd.FleetChoice("close", (rec("cc33"),)))
        self.assertIsNone(app._fleet_token)
        self.assertIn(("Nothing to close: 1 already closed", "warning"),
                      self.notes)

    def test_a_failed_dispatch_releases(self):
        app = self.armed(MonitorApp)
        app._monitor.rc = 1
        self.handle(app, ffd.FleetChoice("open", (rec("cc33"),)))
        self.assertIsNone(app._fleet_token)
        self.assertEqual(self.polls, [])
        self.assertIn(("Could not dispatch the batch", "error"), self.notes)

    def test_a_second_f_is_refused_while_the_offer_is_open(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.armed(cls)
                offers = []
                app._dispatch_frozen_fleet_offer = lambda: offers.append(1)
                app.action_frozen_fleet()
                app.action_frozen_fleet()
                self.assertEqual(offers, [1])
                self.assertTrue(any("already open" in n for n, _s in self.notes))
                app._on_frozen_fleet_choice(None)
                self.assertFalse(app._fleet_offering)

    def test_the_offer_pushes_the_modal_or_reports_the_failure(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.armed(cls)

                async def good(args, *, timeout=None):
                    self.assertEqual(args, ["census", "--all-roots"])
                    return 0, WIRE

                app._run_frozen_cmd = good
                app._fleet_offering = True
                asyncio.run(app._offer_frozen_fleet())
                self.assertIsInstance(self.shown[0][0], ffd.FrozenFleetModal)
                self.assertTrue(app._fleet_offering)

                async def bad(args, *, timeout=None):
                    return 1, "CENSUS_ERROR:*|store unreadable"

                self.shown.clear()
                app._run_frozen_cmd = bad
                app._fleet_offering = True
                asyncio.run(app._offer_frozen_fleet())
                self.assertEqual(self.shown, [])
                self.assertFalse(app._fleet_offering)
                self.assertIn(("Could not list frozen agents: store unreadable",
                               "error"), self.notes)


class _Clock:
    def __init__(self):
        self.t = 0.0


class FleetPollTests(_MixinFixture):
    def armed_poll(self, cls, replies, *, stall=False):
        app = self.armed(cls)
        clock = _Clock()
        self.clock = clock
        self.census_calls: list[float] = []
        self.deadline = None

        async def sleep(d):
            clock.t += d

        app._fleet_clock = lambda: clock.t
        app._fleet_sleep = sleep
        replies = list(replies)

        async def run_cmd(args, *, timeout=None):
            self.census_calls.append(timeout)
            reply = replies.pop(0) if len(replies) > 1 else replies[0]
            if reply == "STALL":
                clock.t += timeout
                return 1, f"ERROR:aitask_frozen.sh timed out after {timeout}s"
            return 0, reply

        app._run_frozen_cmd = run_cmd
        return app

    def poll(self, app, action, ids):
        targets, skipped = ffd.plan_dispatch(
            [rec(i) for i in ids], action, current_root=ROOT_A,
            session=SESSION)
        token = app._fleet_reserve()
        asyncio.run(app._poll_census_outcome(action, targets, skipped, token))
        self.assertIsNone(app._fleet_token, "token not released")
        return self.notes[-1]

    def root(self, *lines):
        return wire(f"CENSUS_ROOT:ok|alpha|0|0|0|0|0|0|{ROOT_A}", *lines)

    def test_a_tmux_outage_round_is_transient_then_recovers(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.armed_poll(cls, [
                    self.root(f"CENSUS_ERROR:cc33|tmux_unreachable|{ROOT_A}"),
                    self.root(f"CENSUS:cc33|open|%8|agent-t3|3|{TS}|{ROOT_A}"),
                ])
                text, severity = self.poll(app, "open", ["cc33"])
                self.assertEqual(severity, "information")
                self.assertTrue(text.startswith("Opened 1/1"))
                self.assertNotIn("no longer exists", text)

    def test_a_record_leaving_frozen_is_not_reported_deleted(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.armed_poll(cls, [wire()])
                app._fleet_strict_read = lambda ids: (
                    "ok", {i: SimpleNamespace(state="restoring") for i in ids})
                text, severity = self.poll(app, "open", ["cc33"])
                self.assertEqual(severity, "warning")
                self.assertIn("no longer frozen (restoring)", text)
                self.assertNotIn("no longer exists", text)

    def test_a_stalled_census_ends_exactly_on_the_deadline(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.armed_poll(cls, ["STALL"])
                grace = ffd.fleet_grace(1)
                text, severity = self.poll(app, "close", ["aa11"])
                self.assertEqual(self.clock.t, grace)
                # The read's budget was the time left, never the full 20s.
                self.assertEqual(self.census_calls, [grace - 2.0])
                self.assertIn("outcome unknown", text)
                self.assertEqual(severity, "warning")

    def test_a_stalled_strict_read_is_bounded_by_the_time_left(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.armed_poll(cls, [wire()])
                waits: list[float] = []
                grace = ffd.fleet_grace(2)

                async def stalled(coro, timeout):
                    coro.close()
                    self.assertEqual(timeout, grace - self.clock.t)
                    waits.append(timeout)
                    self.clock.t += timeout
                    raise asyncio.TimeoutError

                app._fleet_wait = stalled
                text, _sev = self.poll(app, "open", ["cc33", "dd44"])
                self.assertEqual(len(waits), 1)
                self.assertLessEqual(self.clock.t, grace)
                self.assertIn("2 outcome unknown (store read timed out)", text)

    def test_absence_reads_deleted_only_from_a_parsed_store(self):
        """The real default strict read (`require_store=True`) against a real
        store file: missing and blank stores are unknown, a valid empty store
        is deletion."""
        for case in ("missing", "blank", "empty"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "sessions.json"
                if case == "blank":
                    path.write_text("\n", encoding="utf-8")
                elif case == "empty":
                    agent_sessions.dump(agent_sessions._empty(), path)
                with mock.patch.dict(os.environ,
                                     {"AITASKS_AGENT_SESSIONS_FILE": str(path)}):
                    app = self.armed_poll(MonitorApp, [wire()])
                    text, _sev = self.poll(app, "close", ["aa11"])
                if case == "empty":
                    self.assertIn("1 record no longer exists", text)
                else:
                    self.assertNotIn("no longer exists", text)
                    self.assertIn(f"outcome unknown (sessions store {case})",
                                  text)

    def test_absent_ids_share_one_strict_read_per_round(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.armed_poll(cls, [wire()])
                calls: list[list[str]] = []

                def strict(ids):
                    calls.append(list(ids))
                    return "ok", {i: (SimpleNamespace(state="frozen")
                                      if i == "dd44" else None) for i in ids}

                app._fleet_strict_read = strict
                text, _sev = self.poll(app, "open", ["bb22", "cc33", "dd44"])
                self.assertEqual(calls[0], ["bb22", "cc33", "dd44"])
                self.assertTrue(all(c == ["dd44"] for c in calls[1:]))
                self.assertEqual(len(calls), len(self.census_calls))
                self.assertIn("2 record no longer exists", text)
                self.assertIn("1 not yet moved", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
