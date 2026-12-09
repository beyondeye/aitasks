"""By-Trail board view tests (t1210_4).

Covers the pure trail-projection model (build_trail_lanes, overlaps,
fold-aware discovery dedup, glyph pin against the schema enum), render-level
card assertions, Pilot behavior (view switch, footer gating, ghost
navigation, subtitle restore), the keyboard-vs-timer refresh split, the
worker supersession guard, launch-argument construction spies, and the
read-only negative control (only drift/get/versions verbs are ever spawned).

Trail example docs under aidocs/implementation_trail_examples/ are never
mutated — tests operate on deep copies.

Harness: every app boot runs against a **fixture** task tree via
``tests/lib/board_fixture.py`` (t1354_1). These tests used to boot against the
live ``aitasks/`` tree at 2.44s per boot; the fixture costs 0.19s, which took
this file from 227s to under 30s. Two consequences worth knowing before adding
a test here: the fixture deliberately carries no ``artifacts:`` frontmatter (so
``discover_trails`` returns [] by construction) and it DOES carry a
``project_config.yaml``, without which every ``aitasks#<id>`` trail ref would
silently render as a cross-repo ghost — see ``TrailRefResolutionTests``.
"""
from __future__ import annotations

import ast
import asyncio
import contextlib
import copy
import json
import os
import re
import subprocess
import sys
import textwrap
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from rich.cells import cell_len

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tests" / "lib"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "board"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))

import agent_command_screen as acs  # noqa: E402
import board_fixture as bf  # noqa: E402
import task_yaml  # noqa: E402
from trail_select_dialog_checks import TrailSelectDialogChecks  # noqa: E402
from trail_model_checks import (  # noqa: E402
    FIXTURE_PATH, TrailModelChecks, ghost_doc as _ghost_doc, load_fixture as _load_fixture,
)

class FakeClock:
    """Monotonic-clock stand-in so the t1279 debounce tests never sleep."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _wave_doc(refs, *, ordinal=1) -> dict:
    """One wave over `refs`, in the given order, as local `aitasks#<id>` members.

    Position is the list index, so the caller's order IS the wave order — which
    is what the t1210_5 move commands must preserve.
    """
    return {
        "title": "Move trail", "trail_id": "trail-move",
        "narrative": {"problem_statement": "ps",
                      "recommendation_summary": "rs"},
        "waves": [{
            "wave_id": f"w{ordinal}", "ordinal": ordinal,
            "title": f"Wave {ordinal}", "purpose": "p",
            "entries": [{
                "entry_id": f"e{i}", "task": f"aitasks#{ref}",
                "topic": f"aitasks#{ref}", "position": i,
                "classification": "core", "confidence": "high",
                "rationale": "r", "snapshot": {"status": "Ready"},
            } for i, ref in enumerate(refs, start=1)],
        }],
    }


class ByTrailTestBase(bf.FixtureBoardTestBase, unittest.TestCase):
    """Boots the real KanbanApp against a fixture task tree (t1354_1).

    Before t1354_1 this chdir'd to REPO_ROOT and imported `aitask_board`
    canonically, so all ~57 app boots in this file loaded the **live** aitasks/
    tree — 2.44s per boot against 0.19s on the fixture. The harness owns the
    tree, the chdir and its restore; see tests/lib/board_fixture.py.

    The fixture carries no `artifacts:` frontmatter, so `discover_trails`
    returns [] by construction — the live repo's incidental emptiness used to be
    the implicit "no-trails fixture", and it is now explicit. It DOES carry a
    `project_config.yaml` naming the project `aitasks`, without which every
    `aitasks#<id>` trail ref would silently resolve as a cross-repo ghost.
    """

    def _run(self, coro):
        return asyncio.run(coro)

    @staticmethod
    def _screen_rows(app) -> list[str]:
        """Composited frame text, row by row.

        Deliberately NOT app.sub_title / widget.region / widget.display: an
        occluded widget reports display=True with a correct region and still
        appears in the compositor's visible_widgets, which is exactly how the
        freshness banner shipped invisible behind the docked filter row
        (t1273 item #3 -> t1278). Only the composited frame proves a row
        reaches the screen."""
        return [strip.text for strip
                in app.screen._compositor.render_strips(app.screen.size)]

    @staticmethod
    def _dialog_text(app, widget) -> str:
        """Composited frame sliced to `widget`'s columns, chrome stripped.

        Whole-screen flattening cannot be used for a *centred modal*: every
        screen row also carries the board rendered to the left and right of the
        dialog, so a phrase that wraps inside the dialog comes out with board
        text spliced into the middle of it ("Enter open · t9000 parent Esc
        cancel") and no assertion can match it. Slicing to the widget's own
        column range first, then collapsing the block-drawing border glyphs, is
        what makes a wrapped dialog phrase assertable (t1366)."""
        region = widget.region
        rows = [strip.text for strip
                in app.screen._compositor.render_strips(app.screen.size)]
        raw = " ".join(row[region.x:region.right]
                       for row in rows[region.y:region.bottom])
        return " ".join(
            "".join(" " if "▀" <= ch <= "▟" else ch
                    for ch in raw).split())

    @staticmethod
    async def _settle(pilot, times=5):
        """Drain deferred work AND scheduled animations.

        Scroll-into-view on focus is both deferred (`Screen.set_focus` ->
        `call_later`) and animated, so a render assertion that runs too early
        observes the pre-scroll frame."""
        for _ in range(times):
            await pilot.pause()
        await pilot.wait_for_scheduled_animations()
        await pilot.pause()

    def _mk_trail_info(self, handle: str, title: str) -> object:
        """A minimal discovered-trail row for the selection modal."""
        return self.ab.TrailInfo(
            handle=handle, owner_id="9000", owner_archived=False,
            owner_folded=False, name=title,
            doc={"title": title, "scope": {"kind": "repo"},
                 "generation": {"generated_at": "2026-08-01"},
                 "freshness": {"state": "current"}})

    @staticmethod
    def _footer_actions(app) -> set[str]:
        return {
            active.binding.action
            for active in app.screen.active_bindings.values()
        }

    def _mk_task(self, filename: str, status: str = "Ready") -> object:
        return self.ab.Task.from_text(
            Path(filename),
            f"---\nstatus: {status}\npriority: medium\n---\nbody\n")

    async def _enter_synthetic_bytrail(self, app, pilot, doc,
                                       handle="art:trail-test"):
        """Drive the app into By-Trail with a pre-loaded synthetic trail
        (drift worker stubbed out — no subprocess)."""
        app.active_trail_handle = handle
        app._trail_infos = []
        app._trail_doc = doc
        app._trail_error = ""
        app._start_trail_drift = lambda: None
        app._set_base_filter("bytrail")
        await pilot.pause()
        await pilot.pause()


class TrailModelTests(TrailModelChecks, ByTrailTestBase):
    """Pure-function projection tests (no widgets).

    The model checks live in tests/lib/trail_model_checks.py and run here
    through the board's re-exports (`tv` = the fixture-loaded board); the
    two `trail_discovery` tests below stay local. `HeadlessTrailModelTests`
    runs the same checks with no board loaded.
    """

    @property
    def tv(self):
        return self.ab

    def test_compute_trail_overlaps(self):
        ab = self.ab
        doc_a = copy.deepcopy(_load_fixture())
        shared_ref = sorted(ab.trail_entry_refs(doc_a))[0]
        doc_b = _ghost_doc()
        doc_b["title"] = "Other trail"
        doc_b["waves"][0]["entries"][0]["task"] = shared_ref
        info_a = ab.TrailInfo(handle="art:trail-a", owner_id="1",
                              owner_archived=False, owner_folded=False,
                              doc=doc_a)
        info_b = ab.TrailInfo(handle="art:trail-b", owner_id="2",
                              owner_archived=False, owner_folded=False,
                              doc=doc_b)
        overlaps = ab.compute_trail_overlaps([info_a, info_b])
        self.assertIn((shared_ref, "Other trail"), overlaps["art:trail-a"])
        self.assertIn((shared_ref, doc_a["title"]), overlaps["art:trail-b"])

    def test_fold_dedup_precedence(self):
        ab = self.ab

        def rec(owner, archived=False, folded=False, handle="art:trail-x"):
            return ab.TrailInfo(handle=handle, owner_id=owner,
                                owner_archived=archived, owner_folded=folded)

        # Active primary vs active folded owner (post-fold, pre-archival):
        # exactly one row, the non-folded primary wins — in both input orders.
        for records in ([rec("9"), rec("3", folded=True)],
                        [rec("3", folded=True), rec("9")]):
            deduped = ab.dedupe_trail_records(records)
            self.assertEqual(len(deduped), 1)
            self.assertEqual(deduped[0].owner_id, "9")
            self.assertFalse(deduped[0].owner_folded)

        # Active (even folded) beats archived.
        deduped = ab.dedupe_trail_records(
            [rec("5", archived=True), rec("7", folded=True)])
        self.assertEqual(deduped[0].owner_id, "7")

        # Same state → lowest owner id.
        deduped = ab.dedupe_trail_records([rec("12"), rec("4")])
        self.assertEqual(deduped[0].owner_id, "4")

        # Distinct handles both survive, first-seen order preserved.
        deduped = ab.dedupe_trail_records(
            [rec("1", handle="art:trail-b"), rec("2", handle="art:trail-a")])
        self.assertEqual([d.handle for d in deduped],
                         ["art:trail-b", "art:trail-a"])


class HeadlessTrailModelTests(unittest.TestCase):
    """The trail-model checks, run with no board loaded (t1794_3).

    `TrailModelChecks` (tests/lib/trail_model_checks.py) runs in a fresh
    interpreter against `board_trail_view` imported directly, with a plain
    namespace standing in for `Task`. Only a subprocess can show that the pure
    core does not need the board: this process has usually imported
    `aitask_board` already, and pytest workers share `sys.modules` across
    modules. The import sits inside the script string, so the tier-1
    canonical-import sweep does not flag it — the shape of
    `HeadlessImportTests` in test_board_package_contract.py.
    """

    SCRIPT = textwrap.dedent("""\
        import json, sys, types, unittest
        @PREAMBLE@
        import board_trail_view
        import trail_model_checks


        class Headless(trail_model_checks.TrailModelChecks, unittest.TestCase):
            tv = board_trail_view

            def _mk_task(self, filename, status="Ready"):
                return types.SimpleNamespace(filename=filename,
                                             metadata={"status": status})


        suite = unittest.defaultTestLoader.loadTestsFromTestCase(Headless)
        result = unittest.TextTestRunner(stream=sys.stderr, verbosity=2).run(suite)
        print(json.dumps({
            "run": result.testsRun,
            "ok": result.wasSuccessful(),
            "loaded": sorted(m for m in ("aitask_board", "board_fixture")
                             if m in sys.modules),
        }))
        """)

    def _probe(self, preamble: str = "") -> dict:
        env = {k: v for k, v in os.environ.items()
               if k not in ("PYTHONPATH", "TASK_DIR")}
        env["PYTHONPATH"] = os.pathsep.join(
            str(REPO_ROOT / sub) for sub in
            ("tests/lib", ".aitask-scripts/board", ".aitask-scripts/lib"))
        proc = subprocess.run(
            [sys.executable, "-c", self.SCRIPT.replace("@PREAMBLE@", preamble)],
            cwd=str(REPO_ROOT), env=env, capture_output=True, text=True,
            timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr[-3000:])
        report = json.loads(proc.stdout.strip().splitlines()[-1])
        report["stderr"] = proc.stderr
        return report

    def test_the_model_checks_pass_with_no_board_loaded(self):
        expected = sorted(n for n in dir(TrailModelChecks)
                          if n.startswith("test_"))
        # Anti-vacuity: the shared checks are the seven the move exercises.
        self.assertEqual(len(expected), 7, expected)
        report = self._probe()
        self.assertTrue(report["ok"], report["stderr"][-3000:])
        self.assertEqual(report["run"], len(expected))
        self.assertEqual(report["loaded"], [],
                         "running the trail model loaded the board — "
                         "board_trail_view must not depend on the Kanban app (C1)")

    def test_the_probe_can_see_the_board_loaded(self):
        """Negative control: the flag is observable, so `[]` above means
        something."""
        self.assertIn("aitask_board",
                      self._probe("import aitask_board")["loaded"])


class TrailCardRenderTests(ByTrailTestBase):
    """Render-level assertions on the trail card widgets."""

    def _render_card(self, card, queries: dict) -> dict:
        from textual.app import App
        from textual.widgets import Label

        results = {}

        class CardApp(App):
            def compose(self):
                yield card

        async def go():
            app = CardApp()
            async with app.run_test(size=(90, 24)):
                for key, selector in queries.items():
                    label = card.query_one(selector, Label)
                    results[key] = label.render()

        self._run(go())
        return results

    def test_trail_task_card_badges_and_strike(self):
        ab = self.ab
        task = self._mk_task("t42_demo.md", status="Done")
        entry = {"task": "aitasks#42", "position": 1,
                 "classification": "hard_prerequisite", "confidence": "high"}
        view = ab.TrailEntryView(entry, task, "", landed=True)
        card = ab.TrailTaskCard(view, {"ordinal": 1}, None, "trail-w1")
        rendered = self._render_card(card, {
            "title": ".task-title",
            "badges": ".trail-badges",
            "ops": ".trail-ops",
        })
        self.assertIn("✔", rendered["title"].plain)
        self.assertIn("t42", rendered["title"].plain)
        self.assertTrue(any("strike" in str(span.style)
                            for span in rendered["title"].spans))
        self.assertEqual(rendered["badges"].plain if hasattr(
            rendered["badges"], "plain") else str(rendered["badges"]),
            "◆ hard_prerequisite · conf: high")
        # markup=False negative control: literal bracketed hints survive.
        ops = rendered["ops"]
        ops_text = ops.plain if hasattr(ops, "plain") else str(ops)
        self.assertIn("[enter details]", ops_text)

    def test_hint_line_names_only_card_scoped_keys(self):
        """t1268 AC6: the per-card hint must not contradict the footer.

        `r` and `s` are view-scoped and now carry truthful By-Trail labels in
        the footer; `s` in particular used to read "select" on the card while
        the footer said "Sync"."""
        ab = self.ab
        task = self._mk_task("t42_demo.md")
        entry = {"task": "aitasks#42", "position": 1,
                 "classification": "core", "confidence": "high"}
        view = ab.TrailEntryView(entry, task, "", landed=False)
        card = ab.TrailTaskCard(view, {"ordinal": 1}, None, "trail-w1")
        rendered = self._render_card(card, {"ops": ".trail-ops"})
        ops = rendered["ops"]
        ops_text = ops.plain if hasattr(ops, "plain") else str(ops)
        self.assertIn("[enter details]", ops_text)
        self.assertNotIn("refresh", ops_text)
        self.assertNotIn("select", ops_text)

    def test_drift_marker_renders_code_and_detail(self):
        """t1268 AC3: the owning card shows the reason, detail included."""
        ab = self.ab
        task = self._mk_task("t42_demo.md")
        entry = {"task": "aitasks#42", "position": 1,
                 "classification": "core", "confidence": "high"}
        reasons = [("status_changed", "aitasks#42",
                    "status 'Ready' -> 'Implementing'")]
        view = ab.TrailEntryView(entry, task, "", False, reasons)
        card = ab.TrailTaskCard(view, {"ordinal": 1}, None, "trail-w1")
        rendered = self._render_card(card, {"drift": ".trail-drift"})
        drift = rendered["drift"]
        text = drift.plain if hasattr(drift, "plain") else str(drift)
        self.assertIn("status_changed", text)
        # The detail is what makes the marker actionable — not codes alone.
        self.assertIn("Implementing", text)

    def test_ghost_card_renders_its_own_drift_marker(self):
        """t1268 AC3: a drift reason may name an archived / cross-repo member."""
        ab = self.ab
        entry = {"task": "otherproj#7", "position": 1,
                 "classification": "optional", "confidence": "low"}
        reasons = [("task_completed", "otherproj#7",
                    "otherproj#7 completed and archived")]
        view = ab.TrailEntryView(entry, None, "cross_repo", False, reasons)
        card = ab.TrailGhostCard(view, {"ordinal": 1}, "trail-w1")
        rendered = self._render_card(card, {"drift": ".trail-drift"})
        drift = rendered["drift"]
        text = drift.plain if hasattr(drift, "plain") else str(drift)
        self.assertIn("task_completed", text)

    def test_no_drift_marker_when_entry_is_clean(self):
        ab = self.ab
        task = self._mk_task("t42_demo.md")
        entry = {"task": "aitasks#42", "position": 1,
                 "classification": "core", "confidence": "high"}
        view = ab.TrailEntryView(entry, task, "", landed=False)
        card = ab.TrailTaskCard(view, {"ordinal": 1}, None, "trail-w1")
        from textual.app import App

        found = {}

        class CardApp(App):
            def compose(self):
                yield card

        async def go():
            app = CardApp()
            async with app.run_test(size=(90, 24)):
                found["n"] = len(card.query(".trail-drift"))

        self._run(go())
        self.assertEqual(found["n"], 0)

    def test_ghost_card_kind_and_badges(self):
        ab = self.ab
        entry = {"task": "otherproj#7", "position": 1,
                 "classification": "optional", "confidence": "low"}
        view = ab.TrailEntryView(entry, None, "cross_repo", landed=False)
        card = ab.TrailGhostCard(view, {"ordinal": 1}, "trail-w1")
        rendered = self._render_card(card, {
            "title": ".task-title",
            "info": ".task-info",
        })
        self.assertIn("otherproj#7", rendered["title"].plain)
        info = rendered["info"]
        info_text = info.plain if hasattr(info, "plain") else str(info)
        self.assertIn("cross-repo member", info_text)
        self.assertIn("read-only", info_text)
        self.assertTrue(card.is_ghost)
        # Stable refocus key + defensively complete stub.
        self.assertTrue(card.task_data.filename.startswith("trail-ghost-"))
        self.assertEqual(card.task_data.metadata, {})
        self.assertIsInstance(card.task_data.filepath, Path)


class ByTrailPilotTests(ByTrailTestBase):
    """Live-tree Pilot tests for view switch, gating, and navigation."""

    def test_z_enters_bytrail_empty_state(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                # The live repo has no artifacts: frontmatter — that IS the
                # no-trails fixture. Stub discovery so the worker is instant.
                with patch.object(ab.board_trail_screen, "discover_trails",
                                  lambda: ([], [])):
                    await pilot.press("z")
                    await pilot.pause()
                    await pilot.pause()
                    self.assertEqual(app.base_filter, "bytrail")
                    # Give the thread worker time to land its callback.
                    for _ in range(20):
                        if app._trail_infos is not None:
                            break
                        await asyncio.sleep(0.05)
                        await pilot.pause()
                    self.assertEqual(app._trail_infos, [])
                # The discovery busy overlay must not linger once the scan
                # callback has landed.
                self.assertNotIsInstance(app.screen, ab.LoadingOverlay)
                empties = list(app.query(".trail-empty"))
                self.assertTrue(empties)

        self._run(go())

    def test_archived_owner_noted_on_banner(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                archived_info = ab.TrailInfo(
                    handle="art:trail-arch", owner_id="99",
                    owner_archived=True, owner_folded=False,
                    doc=_ghost_doc())
                active_info = ab.TrailInfo(
                    handle="art:trail-test", owner_id="7",
                    owner_archived=False, owner_folded=False,
                    doc=_ghost_doc())
                app._trail_infos = [archived_info, active_info]
                # §9.2: selecting an archived-owned trail notes it on the
                # banner; a live-owned trail does not.
                app._activate_trail("art:trail-arch")
                await pilot.pause()
                self.assertIn("owner t99 archived", str(app.sub_title))
                app._activate_trail("art:trail-test")
                await pilot.pause()
                self.assertNotIn("archived", str(app.sub_title))

        self._run(go())

    def test_footer_gating_in_bytrail(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                hidden = ("move_task_right", "move_task_left", "move_task_up",
                          "move_task_down", "move_col_right", "move_col_left",
                          "toggle_column_collapsed", "toggle_children",
                          "work_report", "sort_topic", "trail_task",
                          # t1268: `C` is repo-wide, and the generic `r`/`s`
                          # yield their keys to the By-Trail actions.
                          "commit_all", "refresh_board", "sync_remote")
                actions = self._footer_actions(app)
                for action in hidden:
                    self.assertIs(app.check_action(action, None), False,
                                  f"{action} must be hidden in bytrail")
                    self.assertNotIn(action, actions)

        self._run(go())

    def test_trail_task_gate_per_view(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                cards = list(app.query(ab.TaskCard))
                self.assertTrue(cards, "fixture tree rendered no task cards")
                cards[0].focus()
                await pilot.pause()
                self.assertTrue(app.check_action("trail_task", None))
                self.assertIn("trail_task", self._footer_actions(app))
                app.base_filter = "inflight"
                self.assertIs(app.check_action("trail_task", None), False)
                app.base_filter = "bytrail"
                self.assertIs(app.check_action("trail_task", None), False)

        self._run(go())

    def test_double_click_runs_only_the_trail_card_handler(self):
        """t2089: Textual dispatches `on_click` to every class in the MRO, so
        the trail cards must `prevent_default()` or the base `TaskCard.on_click`
        runs too — here it fell through to a second `action_view_details`.
        Covers a live parent (with children), a live leaf and a ghost."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            base_calls = []
            with patch.object(ab.board_widgets.TaskCard, "on_click",
                              lambda card, event: base_calls.append(card)):
                async with app.run_test(size=(220, 60)) as pilot:
                    await pilot.pause()
                    await self._enter_synthetic_bytrail(
                        app, pilot, _wave_doc(["9000", "9001", "99999"]))
                    cards = list(app.query(ab.TaskCard))
                    self.assertEqual(
                        [type(c).__name__ for c in cards],
                        ["TrailTaskCard", "TrailTaskCard", "TrailGhostCard"])
                    self.assertTrue(
                        app.manager.get_child_tasks_for_parent("t9000"),
                        "fixture parent must have children")
                    views = []
                    app.action_view_details = lambda: views.append(1)
                    for i, card in enumerate(cards, start=1):
                        await pilot.click(card, times=2)
                        await pilot.pause()
                        self.assertEqual(len(views), i, type(card).__name__)
                    self.assertEqual(base_calls, [])

        self._run(go())

    def test_ghost_navigation_and_detail(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(220, 60)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                cols = list(app.query(ab.TrailColumn))
                self.assertEqual(len(cols), 2)
                self.assertEqual(app._get_visible_col_ids(),
                                 ["trail-w1", "trail-w2"])
                # Keyboard reaches the ghost-only column.
                app.action_focus_board()
                await pilot.pause()
                focused = app._focused_card()
                self.assertIsNotNone(focused)
                self.assertTrue(getattr(focused, "is_ghost", False))
                self.assertEqual(focused.column_id, "trail-w1")
                # Lateral nav crosses into the second ghost-only wave.
                await pilot.press("right")
                await pilot.pause()
                focused = app._focused_card()
                self.assertEqual(focused.column_id, "trail-w2")
                # Enter on a focused ghost opens the trail detail modal.
                await pilot.press("enter")
                await pilot.pause()
                self.assertIsInstance(app.screen, ab.TrailDetailScreen)
                await pilot.press("escape")
                await pilot.pause()

        self._run(go())

    def test_focused_ghost_footer_regression(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(220, 60)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                app.action_focus_board()
                await pilot.pause()
                focused = app._focused_card()
                self.assertTrue(getattr(focused, "is_ghost", False))
                # Footer evaluation drives check_action across ALL bindings —
                # must not raise with a ghost focused.
                actions = self._footer_actions(app)
                for action in ("commit_selected", "pick_task",
                               "brainstorm_task", "open_cross_repo",
                               "toggle_children", "trail_task"):
                    self.assertIs(app.check_action(action, None), False)
                    self.assertNotIn(action, actions)
                self.assertIn("view_details", actions)

        self._run(go())

    def test_subtitle_restore_on_view_exit(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                baseline = app.sub_title
                self.assertTrue(str(baseline).startswith("Auto-refresh:"))
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                self.assertIn("By-Trail:", str(app.sub_title))
                self.assertIn("Ghost trail", str(app.sub_title))
                await pilot.press("a")
                await pilot.pause()
                self.assertEqual(str(app.sub_title), str(baseline))

        self._run(go())

    def test_gate_choice_focus_is_visible_in_frame(self):
        """The fix landed at the shared sink, not on the trail path (t1366).

        `GateChoiceScreen` is a sibling picker built on the same
        `#dep_picker_dialog` container and the same `dep-item-focused` class;
        it was equally unstyled before the fix.
        """
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(100, 30)) as pilot:
                await pilot.pause()
                app.push_screen(ab.GateChoiceScreen(
                    "t9001", ["plan_approved", "review_approved"], "sign off"))
                await self._settle(pilot)
                items = list(app.screen.query(ab.GateChoiceItem))
                self.assertEqual(len(items), 2)

                before = self._screen_rows(app)
                await pilot.press("down")
                await self._settle(pilot)
                self.assertTrue(items[1].has_focus)
                self.assertNotEqual(
                    before, self._screen_rows(app),
                    "sibling picker still has an invisible focus highlight")

        self._run(go())


class BoardTrailSelectDialogTests(TrailSelectDialogChecks, ByTrailTestBase):
    """`TrailSelectDialogChecks` under the board (`KanbanApp`)."""

    def _dlg_app(self):
        return self.ab.KanbanApp()

    def _dlg_patches(self):
        return []

    async def _dlg_boot(self, app, pilot):
        await pilot.pause()


class RefreshSplitAndSupersessionTests(ByTrailTestBase):
    """Keyboard-vs-timer refresh split and worker supersession guards."""

    def test_auto_refresh_tick_never_launches_in_bytrail(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                app.manager.settings = dict(app.manager.settings,
                                            sync_on_refresh=False)
                calls = {"data": 0, "local": 0}
                launches = []
                app._refresh_board_data = (
                    lambda: calls.__setitem__("data", calls["data"] + 1))
                real_local = app.action_trail_refresh_local
                app.action_trail_refresh_local = (
                    lambda: calls.__setitem__("local", calls["local"] + 1))
                app._launch_trail = (
                    lambda args, suffix, watch_handle="", **_kw:
                        launches.append(list(args)))
                # Timer tick → passive data refresh, no dialog.
                app._auto_refresh_tick()
                self.assertEqual(calls["data"], 1)
                self.assertEqual(launches, [])
                # `r` in By-Trail is the LOCAL recompute (t1268) — it must not
                # launch an agent, and it no longer routes through
                # _refresh_board_data (which spawns git/lock subprocesses).
                app.action_trail_refresh_local()
                self.assertEqual(calls["local"], 1)
                self.assertEqual(calls["data"], 1)
                self.assertEqual(launches, [])
                app.action_trail_refresh_local = real_local
                # Only the dedicated agent key launches.
                app.action_trail_refresh_agent()
                self.assertEqual(calls["data"], 1)
                self.assertEqual(launches,
                                 [["--refresh", "art:trail-test"]])

        self._run(go())

    def test_stale_drift_result_discarded(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                subtitle = str(app.sub_title)
                # Stale generation token → discarded.
                app._on_trail_drift(app._trail_gen - 1, "art:trail-test",
                                    "STALE", [("status_changed", "-", "d")])
                self.assertIsNone(app._trail_drift)
                self.assertEqual(str(app.sub_title), subtitle)
                # Different handle (trail switched mid-check) → discarded.
                app._on_trail_drift(app._trail_gen, "art:trail-other",
                                    "STALE", [])
                self.assertIsNone(app._trail_drift)
                # Fresh token + matching handle → applied.
                app._on_trail_drift(app._trail_gen, "art:trail-test",
                                    "STALE", [("status_changed", "-", "d")])
                self.assertEqual(app._trail_drift[0], "STALE")
                self.assertIn("⚠ stale: 1", str(app.sub_title))
                # After leaving the view, a late result must not mutate state.
                app._set_base_filter("all")
                await pilot.pause()
                drift_before = app._trail_drift
                app._on_trail_drift(app._trail_gen, "art:trail-test",
                                    "CURRENT", [])
                self.assertEqual(app._trail_drift, drift_before)

        self._run(go())


class BoardSingleSessionTests(ByTrailTestBase):
    """t1895 made `ait trails` tabbed; the board's `z` view must stay a
    single-trail view. Pinned here: `s` still re-scans, there is no tab strip
    and no tab key, activating a second trail REPLACES the session (and stops
    its watch), and the split supersession stamps — opening the selector no
    longer retires an in-flight drift, and a reload no longer retires an
    in-flight scan."""

    def test_s_always_rescans_and_there_are_no_tabs(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                asked = []
                app._open_trail_select = lambda rescan=False: asked.append(rescan)
                app.action_trail_select()
                app._trail_infos = [self._mk_trail_info("art:trail-b", "B")]
                app.action_trail_select()
                self.assertEqual(asked, [True, True])
                self.assertFalse(app._TRAIL_TABBED)
                self.assertEqual(len(app.query("#trail_tabs")), 0)
                self.assertFalse([b for b in ab.KanbanApp.BINDINGS
                                  if b.action.startswith("trail_tab_")])

        self._run(go())

    def test_activating_another_trail_replaces_the_session(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                app._install_trail_watch("art:trail-test", ["v1"])
                app._trail_infos = [self._mk_trail_info("art:trail-b", "B")]
                app._activate_trail("art:trail-b")
                await pilot.pause()
                self.assertEqual(list(app._trail_sessions), ["art:trail-b"])
                self.assertEqual(app.active_trail_handle, "art:trail-b")
                self.assertIsNone(app._trail_watch_timer)
                # Re-activating the same trail builds a fresh session too.
                old = app._trail_active
                app._activate_trail("art:trail-b")
                await pilot.pause()
                self.assertIsNot(app._trail_active, old)
                self.assertEqual(len(app._trail_sessions), 1)

        self._run(go())

    def test_opening_the_selector_keeps_an_in_flight_drift(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                stamps = []
                app._trail_drift_worker = lambda gen, handle: stamps.append(gen)
                app._start_session_drift(app._trail_active)
                app._trail_discovery_worker = lambda gen, overlay, then=None: None
                app._open_trail_select(rescan=True)   # pushes the overlay
                await pilot.pause()
                app.pop_screen()
                await pilot.pause()
                app._on_trail_drift(stamps[0], "art:trail-test", "STALE",
                                    [("status_changed", "-", "d")])
                self.assertEqual(app._trail_drift[0], "STALE")

        self._run(go())

    def test_a_reload_keeps_an_in_flight_scan(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                app._trail_discovery_worker = lambda gen, overlay, then=None: None
                app._open_trail_select(rescan=True)
                await pilot.pause()
                scan = app._trail_discovery_gen
                app.pop_screen()                      # the overlay
                await pilot.pause()
                app._trail_reload_worker = lambda gen, handle: None
                app._reload_active_trail()
                info = self._mk_trail_info("art:trail-b", "B")
                app._on_trail_discovery(scan, [info], [], None)
                await pilot.pause()
                self.assertEqual([i.handle for i in app._trail_infos],
                                 ["art:trail-b"])

        self._run(go())


class TrailLaunchConstructionTests(ByTrailTestBase):
    """Construction spies on the agent-launch seam (no real screens/agents)."""

    def _spy_launch(self, app):
        ab = self.ab
        calls = []

        class FakeScreen:
            def __init__(self, title, full_command, prompt_str, **kwargs):
                calls.append({"title": title, "full_command": full_command,
                              "prompt_str": prompt_str, **kwargs})
                self.full_command = full_command

        patches = [
            patch.object(ab.board_trail_screen, "AgentCommandScreen", FakeScreen),
            patch.object(ab.board_trail_screen, "resolve_dry_run_command",
                         lambda root, op, *args, **kw: f"CMD {op}"),
            patch.object(ab.board_trail_screen, "resolve_agent_string",
                         lambda root, op: "claudecode/test"),
            patch.object(app, "push_screen", lambda screen, cb=None: None),
        ]
        return calls, patches

    def test_trail_task_launch_args(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                cards = list(app.query(ab.TaskCard))
                self.assertTrue(cards, "fixture tree rendered no task cards")
                cards[0].focus()
                await pilot.pause()
                task_num, _ = ab.TaskCard._parse_filename(
                    cards[0].task_data.filename)
                num = task_num.lstrip("t")
                calls, patches = self._spy_launch(app)
                with patches[0], patches[1], patches[2], patches[3]:
                    app.action_trail_task()
                self.assertEqual(len(calls), 1)
                call = calls[0]
                self.assertEqual(call["operation"], "trail")
                self.assertEqual(call["operation_args"], [num])
                self.assertEqual(call["skill_name"], "trail")
                self.assertEqual(call["default_window_name"],
                                 f"agent-trail-{num}")
                self.assertEqual(call["prompt_str"], f"/aitask-trail {num}")

        self._run(go())

    def test_refresh_launch_args(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(
                    app, pilot, _ghost_doc(), handle="art:trail-demo")
                calls, patches = self._spy_launch(app)
                with patches[0], patches[1], patches[2], patches[3]:
                    # The agent refresh lives on its own key (t1268).
                    app.action_trail_refresh_agent()
                self.assertEqual(len(calls), 1)
                call = calls[0]
                self.assertEqual(call["operation"], "trail")
                self.assertEqual(call["operation_args"],
                                 ["--refresh", "art:trail-demo"])
                self.assertEqual(call["default_window_name"],
                                 "agent-trail-trail-demo")
                self.assertEqual(call["prompt_str"],
                                 "/aitask-trail --refresh art:trail-demo")
                # The local refresh key launches nothing.
                with patches[0], patches[1], patches[2], patches[3]:
                    app.action_trail_refresh_local()
                self.assertEqual(len(calls), 1)

        self._run(go())


class ReadOnlyNegativeControlTests(ByTrailTestBase):
    """The board's trail plumbing only ever spawns read verbs and never
    modifies the artifact bytes (RFC §8.2 passive observation)."""

    def test_load_and_drift_spawn_only_read_verbs(self):
        ab = self.ab
        fixture_bytes = FIXTURE_PATH.read_bytes()
        seen: list[list[str]] = []

        def fake_run(argv, **kwargs):
            argv = [str(a) for a in argv]
            seen.append(argv)
            if argv[0].endswith("aitask_artifact.sh") and argv[1] == "get":
                out = argv[argv.index("--out") + 1]
                Path(out).write_bytes(fixture_bytes)
                return subprocess.CompletedProcess(argv, 0, "", "")
            if argv[0].endswith("aitask_trail_gather.sh"):
                return subprocess.CompletedProcess(
                    argv, 0, "CURRENT\nDIGEST:abcdef0123456789\n", "")
            return subprocess.CompletedProcess(argv, 0, "", "")

        with patch("subprocess.run", side_effect=fake_run):
            doc, error, versions = ab.load_trail_blob("art:trail-x")
            verdict, reasons = ab.run_trail_drift("art:trail-x")

        self.assertEqual(error, "")
        self.assertIsNotNone(doc)
        self.assertEqual(verdict, "CURRENT")
        self.assertEqual(reasons, [])
        self.assertTrue(seen)
        for argv in seen:
            script = Path(argv[0]).name
            verb = argv[1] if len(argv) > 1 else ""
            self.assertIn(
                (script, verb),
                {("aitask_artifact.sh", "get"),
                 ("aitask_artifact.sh", "versions"),
                 ("aitask_trail_gather.sh", "drift")},
                f"unexpected subprocess: {argv}")
        # The fixture on disk is untouched.
        self.assertEqual(FIXTURE_PATH.read_bytes(), fixture_bytes)

    def test_load_failure_is_fail_closed_with_versions_fallback(self):
        ab = self.ab

        def fake_run(argv, **kwargs):
            argv = [str(a) for a in argv]
            if argv[0].endswith("aitask_artifact.sh") and argv[1] == "get":
                return subprocess.CompletedProcess(
                    argv, 1, "", "Error: no manifest for art:trail-x\n")
            if argv[0].endswith("aitask_artifact.sh") and argv[1] == "versions":
                return subprocess.CompletedProcess(
                    argv, 0, "* sha256:abc 2026-07-01\n", "")
            return subprocess.CompletedProcess(argv, 0, "", "")

        with patch("subprocess.run", side_effect=fake_run):
            doc, error, versions = ab.load_trail_blob("art:trail-x")
        self.assertIsNone(doc)
        self.assertIn("artifact unresolved", error)
        self.assertEqual(versions, ["* sha256:abc 2026-07-01"])

    def test_invalid_document_is_fail_closed(self):
        ab = self.ab

        def fake_run(argv, **kwargs):
            argv = [str(a) for a in argv]
            if argv[0].endswith("aitask_artifact.sh") and argv[1] == "get":
                out = argv[argv.index("--out") + 1]
                Path(out).write_text('{"schema_version": "0.0.1"}')
                return subprocess.CompletedProcess(argv, 0, "", "")
            return subprocess.CompletedProcess(argv, 0, "", "")

        with patch("subprocess.run", side_effect=fake_run):
            doc, error, versions = ab.load_trail_blob("art:trail-x")
        self.assertIsNone(doc)
        self.assertIn("invalid trail document", error)

    def test_error_state_renders_error_card_with_fallback(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                app.active_trail_handle = "art:trail-broken"
                app._trail_infos = []
                app._trail_doc = None
                app._trail_error = "artifact unresolved: no manifest"
                app._trail_versions_fallback = ["* sha256:abc 2026-07-01"]
                app._start_trail_drift = lambda: None
                app._set_base_filter("bytrail")
                await pilot.pause()
                await pilot.pause()
                errors = list(app.query(".trail-error"))
                self.assertTrue(errors)
                text = str(errors[0].render())
                self.assertIn("fail-closed", text)
                self.assertIn("artifact unresolved", text)
                self.assertIn("sha256:abc", text)
                self.assertIn("trail unavailable", str(app.sub_title))

        self._run(go())


def _xdep_doc(local_ids, ghost_refs=()) -> dict:
    """`_wave_doc` over local members, plus foreign `proj#id` ghost entries."""
    doc = _wave_doc(local_ids)
    entries = doc["waves"][0]["entries"]
    for ref in ghost_refs:
        pos = len(entries) + 1
        entries.append({"entry_id": f"e{pos}", "task": ref, "topic": ref,
                        "position": pos, "classification": "core",
                        "confidence": "high", "rationale": "r",
                        "snapshot": {"status": "Ready"}})
    return doc


def _first_parent(app):
    """The fixture's first live parent task and its bare local id."""
    task = sorted(app.manager.task_datas.values(),
                  key=lambda t: t.filename)[0]
    return task, re.match(r"t(\d+)_", task.filename).group(1)


class ByTrailNoProbeInComposeTests(ByTrailTestBase):
    """t1957_1 pre-phase (pin_bytrail_no_probe_in_compose): rendering a trail
    whose members carry cross-repo deps never probes them on the UI thread.

    `_rerender_trail` relies on trail cards reading none of the state that
    `refresh_board()` refreshes (t1268). A card that called
    `TaskManager.get_xdep_status` — or any subprocess — from `compose` would
    break that precondition and freeze the UI for up to 10s per ref."""

    def test_render_with_xdeps_and_cross_repo_ghost_spawns_nothing(self):
        ab = self.ab

        def boom(*_a, **_k):
            raise AssertionError("probed during a trail render")

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                member, local_id = _first_parent(app)
                member.metadata["xdeprepo"] = "otherrepo"
                member.metadata["xdeps"] = [7, "t8"]
                await self._enter_synthetic_bytrail(
                    app, pilot, _xdep_doc([local_id], ["otherproj#3"]))
                with patch("subprocess.run", side_effect=boom), \
                        patch.object(ab.TaskManager, "get_xdep_status", boom):
                    app._rerender_trail()
                    await pilot.pause()
                    await pilot.pause()
                self.assertEqual(len(app.query(ab.TrailTaskCard)), 1)
                self.assertEqual(len(app.query(ab.TrailGhostCard)), 1)

        self._run(go())


def _label_texts(widget, selector) -> list[str]:
    out = []
    for label in widget.query(selector):
        rendered = label.render()
        out.append(rendered.plain if hasattr(rendered, "plain")
                   else str(rendered))
    return out


class XdepModelTests(ByTrailTestBase):
    """t1957_1: the pure cross-repo status projection."""

    def _xdep_task(self, filename, xdeps, repo="otherrepo", status="Ready"):
        return self.ab.Task.from_text(
            Path(filename),
            f"---\nstatus: {status}\npriority: medium\nxdeprepo: {repo}\n"
            f"xdeps: {xdeps}\n---\nbody\n")

    def test_classify_strings_fail_closed(self):
        import cross_repo_deps as cd
        self.assertEqual(cd.classify_xdep_status("r#1", "Done"), ("r#1", False))
        self.assertEqual(cd.classify_xdep_status("r#1", "Implementing"),
                         ("r#1 [Implementing]", True))
        for failed in ("", "NOT_FOUND"):
            self.assertEqual(cd.classify_xdep_status("r#1", failed),
                             ("r#1 (UNREACHABLE)", True))

    def test_ref_pairs_need_both_fields_and_strip_t(self):
        import cross_repo_deps as cd
        self.assertEqual(cd.xdep_ref_pairs("repo", [7, "t8", "9_2"]),
                         [("repo", "7"), ("repo", "8"), ("repo", "9_2")])
        self.assertEqual(cd.xdep_ref_pairs("repo", []), [])
        self.assertEqual(cd.xdep_ref_pairs("", [7]), [])

    def test_trail_xdep_refs_collects_members_and_foreign_ghosts(self):
        tv = self.ab.board_trail_view
        doc = _xdep_doc(["42", "43"],
                        ["otherproj#3", "otherproj#t3", "not a ref"])
        tasks = {"42": self._xdep_task("t42_a.md", "[7, t8]"),
                 "43": self._mk_task("t43_b.md")}
        refs = tv.trail_xdep_refs(doc, tasks, "aitasks")
        self.assertEqual(refs, {"otherrepo#7": ("otherrepo", "7"),
                                "otherrepo#8": ("otherrepo", "8"),
                                "otherproj#3": ("otherproj", "3")})
        # A member whose own id is not live contributes nothing.
        self.assertEqual(tv.trail_xdep_refs(_xdep_doc(["44"]), tasks,
                                            "aitasks"), {})

    def test_trail_xdep_refs_adds_saved_prerequisites_only_for_advice(self):
        """A foreign task a member's saved dependencies name has no card:
        an ordinary view does not probe it, a tab with an overlay does."""
        tv = self.ab.board_trail_view
        doc = _xdep_doc(["43"], ["otherproj#3"])
        doc["waves"][0]["entries"][-1]["snapshot"] = {"depends": ["farproj#9"]}
        tasks = {"43": self._mk_task("t43_b.md")}
        self.assertEqual(tv.trail_xdep_refs(doc, tasks, "aitasks"),
                         {"otherproj#3": ("otherproj", "3")})
        self.assertEqual(
            tv.trail_xdep_refs(doc, tasks, "aitasks", advice=True),
            {"otherproj#3": ("otherproj", "3"), "farproj#9": ("farproj", "9")})

    def test_ref_state_resolved_checking_unchecked(self):
        tv = self.ab.board_trail_view
        status = {"r#1": "", "r#2": "Done"}
        self.assertEqual(tv.xdep_ref_state("r#1", status, ()), tv.XDEP_RESOLVED)
        self.assertEqual(tv.xdep_ref_state("r#3", status, {"r#3"}),
                         tv.XDEP_CHECKING)
        self.assertEqual(tv.xdep_ref_state("r#3", status, ()),
                         tv.XDEP_UNCHECKED)

    def _member_view(self, xdeps, status_map, inflight=()):
        lanes = self.ab.build_trail_lanes(
            _xdep_doc(["42"]), {"42": self._xdep_task("t42_a.md", xdeps)},
            "aitasks", lambda _id: None, {},
            xdep_status=status_map, xdep_inflight=inflight)
        return lanes[0].entries[0]

    def test_member_resolved_refs_block_and_unprobed_refs_do_not(self):
        view = self._member_view("[7, 8]", {"otherrepo#7": "Implementing",
                                            "otherrepo#8": "Done"})
        self.assertEqual(view.xdeps,
                         ["otherrepo#7 [Implementing]", "otherrepo#8"])
        self.assertTrue(view.xdep_blocked)
        # A completed failed probe IS a failure…
        view = self._member_view("[7]", {"otherrepo#7": ""})
        self.assertEqual(view.xdeps, ["otherrepo#7 (UNREACHABLE)"])
        self.assertTrue(view.xdep_blocked)
        # …an unprobed ref never is, whether or not a probe covers it.
        view = self._member_view("[7, 8]", {"otherrepo#7": "Done"})
        self.assertEqual(view.xdeps,
                         ["otherrepo#7", "otherrepo#8 (not checked)"])
        self.assertFalse(view.xdep_blocked)
        view = self._member_view("[7, 8]", {"otherrepo#7": "Done"},
                                 {"otherrepo#8"})
        self.assertEqual(view.xdeps,
                         ["otherrepo#7", "otherrepo#8 (checking…)"])
        self.assertFalse(view.xdep_blocked)
        # No xdeps: nothing to show.
        lanes = self.ab.build_trail_lanes(
            _xdep_doc(["42"]), {"42": self._mk_task("t42_a.md")}, "aitasks",
            lambda _id: None)
        self.assertEqual(lanes[0].entries[0].xdeps, [])

    def test_cross_repo_ghost_lands_only_on_resolved_done(self):
        tv = self.ab.board_trail_view

        def ghost(status_map, inflight=()):
            lanes = self.ab.build_trail_lanes(
                _xdep_doc([], ["otherproj#t3"]), {}, "aitasks",
                lambda _id: None, xdep_status=status_map,
                xdep_inflight=inflight)
            return lanes[0].entries[0]

        done = ghost({"otherproj#3": "Done"})
        self.assertTrue(done.landed)
        self.assertEqual((done.remote_state, done.remote_status),
                         (tv.XDEP_RESOLVED, "Done"))
        self.assertFalse(ghost({"otherproj#3": "Implementing"}).landed)
        self.assertFalse(ghost({"otherproj#3": ""}).landed)
        pending = ghost({}, {"otherproj#3"})
        self.assertEqual(pending.remote_state, tv.XDEP_CHECKING)
        self.assertFalse(pending.landed)
        self.assertEqual(ghost({}).remote_state, tv.XDEP_UNCHECKED)


class XdepCardRenderTests(ByTrailTestBase):
    """t1957_1: the trail cards render the projected xdep state."""

    def _texts(self, card, selectors):
        from textual.app import App
        found = {}

        class CardApp(App):
            def compose(self):
                yield card

        async def go():
            async with CardApp().run_test(size=(120, 24)):
                for sel in selectors:
                    found[sel] = _label_texts(card, sel)

        self._run(go())
        return found

    def _entry(self, ref):
        return {"task": ref, "position": 1, "classification": "core",
                "confidence": "high"}

    def test_member_card_shows_chip_and_refs(self):
        ab = self.ab
        task = self._mk_task("t42_demo.md")
        view = ab.TrailEntryView(
            self._entry("aitasks#42"), task, "", False,
            xdeps=["otherrepo#7 [Implementing]", "otherrepo#8"],
            xdep_blocked=True)
        card = ab.TrailTaskCard(view, {"ordinal": 1}, None, "trail-w1")
        found = self._texts(card, (".trail-xdep-blocked", ".trail-xdeps"))
        self.assertEqual(found[".trail-xdep-blocked"],
                         ["🌐 blocked (cross-repo)"])
        self.assertEqual(found[".trail-xdeps"],
                         ["↗ otherrepo#7 [Implementing], otherrepo#8"])

    def test_member_card_unprobed_refs_have_no_chip(self):
        ab = self.ab
        task = self._mk_task("t42_demo.md")
        view = ab.TrailEntryView(
            self._entry("aitasks#42"), task, "", False,
            xdeps=["otherrepo#7 (checking…)", "otherrepo#8 (not checked)"])
        card = ab.TrailTaskCard(view, {"ordinal": 1}, None, "trail-w1")
        found = self._texts(card, (".trail-xdep-blocked", ".trail-xdeps"))
        self.assertEqual(found[".trail-xdep-blocked"], [])
        self.assertEqual(found[".trail-xdeps"], [
            "↗ otherrepo#7 (checking…), otherrepo#8 (not checked)"])

    def test_member_card_without_xdeps_has_no_xdep_lines(self):
        ab = self.ab
        view = ab.TrailEntryView(self._entry("aitasks#42"),
                                 self._mk_task("t42_demo.md"), "", False)
        card = ab.TrailTaskCard(view, {"ordinal": 1}, None, "trail-w1")
        found = self._texts(card, (".trail-xdep-blocked", ".trail-xdeps"))
        self.assertEqual(found, {".trail-xdep-blocked": [], ".trail-xdeps": []})

    def test_cross_repo_ghost_status_line(self):
        ab = self.ab
        tv = ab.board_trail_view
        cases = [
            ((tv.XDEP_RESOLVED, "Implementing"), "📋 Implementing"),
            ((tv.XDEP_RESOLVED, ""), "🌐 (UNREACHABLE)"),
            ((tv.XDEP_RESOLVED, "NOT_FOUND"), "🌐 (UNREACHABLE)"),
            ((tv.XDEP_CHECKING, ""), "🌐 (checking…)"),
            ((tv.XDEP_UNCHECKED, ""), "🌐 (not checked)"),
        ]
        for (state, status), expected in cases:
            with self.subTest(state=state, status=status):
                view = ab.TrailEntryView(
                    self._entry("otherproj#3"), None, "cross_repo", False,
                    remote_state=state, remote_status=status)
                card = ab.TrailGhostCard(view, {"ordinal": 1}, "trail-w1")
                found = self._texts(card, (".trail-remote-status",))
                self.assertEqual(found[".trail-remote-status"], [expected])

    def test_non_cross_repo_ghost_has_no_status_line(self):
        ab = self.ab
        view = ab.TrailEntryView(self._entry("aitasks#99"), None, "missing",
                                 False)
        card = ab.TrailGhostCard(view, {"ordinal": 1}, "trail-w1")
        self.assertEqual(self._texts(card, (".trail-remote-status",)),
                         {".trail-remote-status": []})


class XdepCacheReconciliationTests(ByTrailTestBase):
    """t1957_1 (review finding): a dependency added after the session's probe
    results were populated is shown as unprobed — never as a failure — and
    `r` stays zero-subprocess. Own class: it rewrites a fixture task file."""

    @staticmethod
    def _write_xdeps(task, xdeps: str) -> None:
        text = Path(task.filepath).read_text(encoding="utf-8")
        head, sep, rest = text.partition("\n---\n")
        head = "\n".join(line for line in head.splitlines()
                         if not line.startswith(("xdeprepo:", "xdeps:")))
        Path(task.filepath).write_text(
            f"{head}\nxdeprepo: otherrepo\nxdeps: {xdeps}{sep}{rest}",
            encoding="utf-8")

    def test_dependency_added_by_local_refresh_reads_not_checked(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                member, local_id = _first_parent(app)
                self._write_xdeps(member, "[7]")
                await self._enter_synthetic_bytrail(
                    app, pilot, _xdep_doc([local_id]))
                app.action_trail_refresh_local()       # picks up xdeps: [7]
                app._trail_xdep = {"otherrepo#7": "Done"}
                app._rerender_trail()
                await pilot.pause()
                await pilot.pause()
                self.assertEqual(_label_texts(app, ".trail-xdeps"),
                                 ["↗ otherrepo#7"])

                member, _ = _first_parent(app)
                self._write_xdeps(member, "[7, 8]")
                seen = []

                def fake_run(argv, **kwargs):
                    seen.append([str(a) for a in argv])
                    return subprocess.CompletedProcess(argv, 0, "", "")

                with patch("subprocess.run", side_effect=fake_run):
                    app.action_trail_refresh_local()
                    await pilot.pause()
                    await pilot.pause()
                self.assertEqual(seen, [], f"`r` spawned: {seen}")
                self.assertEqual(_label_texts(app, ".trail-xdeps"),
                                 ["↗ otherrepo#7, otherrepo#8 (not checked)"])
                self.assertEqual(_label_texts(app, ".trail-xdep-blocked"), [])

        self._run(go())


class SyncStartsTrailBeforeRenderTests(ByTrailTestBase):
    """t1957_1: a completed board sync reloads the tasks, starts the trail's
    drift + xdep probe, and only THEN re-renders. The trail cards read the
    probe's in-flight coverage, so rendering first would paint a new member's
    refs "not checked" while their probe runs."""

    def _order(self, base_filter: str) -> list[str]:
        from types import SimpleNamespace
        from sync_action_runner import STATUS_SYNCED, SyncResult
        ab = self.ab
        calls: list[str] = []

        class Host:
            _stray_sync_session = None
            _sync_edit_lock = contextlib.nullcontext()
            active_trail_handle = "art:trail-x"

            def _stray_sync_blocks(self):
                return False

            def notify(self, *a, **k):
                pass

            def refresh_board(self, **kwargs):
                calls.append("refresh_board")

            def _start_trail_drift(self):
                calls.append("start_trail_drift")

        host = Host()
        host.base_filter = base_filter
        host.manager = SimpleNamespace(
            load_tasks=lambda: calls.append("load_tasks"))
        host.app = SimpleNamespace(
            call_from_thread=lambda fn, *a, **k: fn(*a, **k))
        with patch.object(ab, "run_sync_batch",
                          lambda *a, **k: SyncResult(status=STATUS_SYNCED)):
            ab.KanbanApp._run_sync.__wrapped__(host, show_notification=False)
        return calls

    def test_bytrail_sync_starts_the_probe_before_rendering(self):
        self.assertEqual(self._order("bytrail"),
                         ["load_tasks", "start_trail_drift", "refresh_board"])

    def test_other_views_do_not_start_a_trail_probe(self):
        self.assertEqual(self._order("all"), ["load_tasks", "refresh_board"])


class LocalRefreshTests(ByTrailTestBase):
    """t1268: `r` in By-Trail is a zero-subprocess local recompute."""

    def test_local_refresh_spawns_no_subprocess(self):
        """Negative control — the REAL action, nothing stubbed.

        Discrimination: routing this action through _refresh_board_data (the
        generic refresh_board path) makes `git status` and aitask_lock.sh
        appear in `seen` and fails this test.
        """
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                launches = []
                app._launch_trail = (
                    lambda args, suffix, watch_handle="", **_kw:
                        launches.append(list(args)))
                seen = []

                def fake_run(argv, **kwargs):
                    seen.append([str(a) for a in argv])
                    return subprocess.CompletedProcess(argv, 0, "", "")

                # Patch AFTER mount/view-entry so only the action is measured.
                with patch("subprocess.run", side_effect=fake_run):
                    app.action_trail_refresh_local()
                    await pilot.pause()
                    await pilot.pause()
                self.assertEqual(seen, [], f"unexpected subprocess: {seen}")
                self.assertEqual(launches, [])

        self._run(go())

    def test_drift_callback_spawns_no_subprocess(self):
        """The async drift callback must not re-enter the git/lock path."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                seen = []

                def fake_run(argv, **kwargs):
                    seen.append([str(a) for a in argv])
                    return subprocess.CompletedProcess(argv, 0, "", "")

                reasons = [("task_completed", "otherproj#1",
                            "otherproj#1 completed and archived")]
                with patch("subprocess.run", side_effect=fake_run):
                    app._on_trail_drift(app._trail_gen, "art:trail-test",
                                        "STALE", reasons)
                    await pilot.pause()
                    await pilot.pause()
                self.assertEqual(seen, [], f"unexpected subprocess: {seen}")
                # The marker reached the owning ghost card.
                markers = [str(w.render()) for w in app.query(".trail-drift")]
                self.assertTrue(any("task_completed" in m for m in markers),
                                f"no drift marker rendered: {markers}")

        self._run(go())


class OnDiskRefreshTests(unittest.TestCase):
    """t1268 AC1: `r` picks up a frontmatter status changed ON DISK.

    Uses the TASK_DIR seam (config_utils.task_dir) so the board resolves its
    module-load constants against a temp tree — the same idiom as
    tests/test_board_archived_relation_lookup.py.
    """

    #: Its own single-task tree: this test MUTATES the task file mid-run, so it
    #: cannot share the class-level fixture other classes reuse.
    TASKS = (bf.FixtureTask(task_id="42", col="c0", idx=10, slug="demo",
                            extra={"issue_type": "bug"}),)

    def setUp(self):
        self.tree, self._board = bf.enter_fixture_tree(
            self.addCleanup, tasks_spec=self.TASKS, tag="ondisk")
        self.task_dir = self.tree / "aitasks"

    def _write_task(self, status: str):
        (self.task_dir / "t42_demo.md").write_text(
            f"---\npriority: medium\neffort: low\nstatus: {status}\n"
            "issue_type: bug\n---\n\n## Demo\n\nbody\n",
            encoding="utf-8")

    def _load_board(self):
        return self._board

    def _doc(self):
        return {
            "title": "Disk trail", "trail_id": "trail-disk",
            "narrative": {"problem_statement": "p",
                          "recommendation_summary": "r"},
            "waves": [{
                "wave_id": "w1", "ordinal": 1, "title": "Wave 1",
                "purpose": "p", "entries": [{
                    "entry_id": "e1", "task": "aitasks#42", "topic": "aitasks#42",
                    "position": 1, "classification": "core",
                    "confidence": "high", "rationale": "r",
                    "snapshot": {"status": "Ready"},
                }],
            }],
        }

    def test_local_refresh_picks_up_on_disk_status_change(self):
        """Discrimination: dropping manager.load_tasks() from the action
        makes this fail — the in-memory Task would still say Ready."""
        self._write_task("Ready")
        ab = self._load_board()

        def statuses(app):
            return [str(w.render()) for w in app.query(".task-info")]

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                app.active_trail_handle = "art:trail-disk"
                app._trail_infos = []
                app._trail_doc = self._doc()
                app._trail_error = ""
                app._start_trail_drift = lambda: None
                app._set_base_filter("bytrail")
                await pilot.pause()
                await pilot.pause()
                cards = list(app.query(ab.TrailTaskCard))
                self.assertEqual(len(cards), 1,
                                 "trail member did not resolve to a live card")
                self.assertTrue(any("📋 Ready" in s for s in statuses(app)),
                                statuses(app))

                # Change the status ON DISK, exactly as another agent would.
                self._write_task("Implementing")

                app.action_trail_refresh_local()
                await pilot.pause()
                await pilot.pause()
                after = statuses(app)
                self.assertTrue(any("📋 Implementing" in s for s in after),
                                after)
                self.assertFalse(any("📋 Ready" in s for s in after), after)

        asyncio.run(go())


class BindingContractTests(ByTrailTestBase):
    """t1268 AC6: per-view footer labels via duplicate-key bindings."""

    @staticmethod
    def _labels(app) -> dict:
        return {
            active.binding.action: active.binding.description
            for active in app.screen.active_bindings.values()
        }

    def test_bytrail_footer_labels(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                # Default view: the generic pair owns r/s.
                labels = self._labels(app)
                self.assertEqual(labels.get("refresh_board"), "Refresh")
                self.assertEqual(labels.get("sync_remote"), "Sync")
                for action in ("trail_refresh_local", "trail_refresh_drift",
                               "trail_refresh_agent", "trail_select",
                               "trail_sync"):
                    self.assertNotIn(action, labels)

                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                labels = self._labels(app)
                # The By-Trail half takes over, each with a truthful label.
                self.assertEqual(labels.get("trail_refresh_local"), "Refresh")
                self.assertEqual(labels.get("trail_refresh_drift"), "Freshness")
                self.assertEqual(labels.get("trail_refresh_agent"),
                                 "Agent Refresh")
                self.assertEqual(labels.get("trail_select"), "Select Trail")
                self.assertEqual(labels.get("trail_sync"), "Sync")
                for action in ("refresh_board", "sync_remote", "commit_all"):
                    self.assertNotIn(action, labels)

        self._run(go())

    def test_duplicate_key_dispatch_falls_through(self):
        """The one Textual-internal behaviour this design depends on.

        A repeated key must dispatch to whichever binding check_action leaves
        enabled. If a future Textual changes duplicate-key resolution, this
        test finds out — not a user pressing `r` and launching an agent.
        """
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                fired = []
                for name in ("action_refresh_board", "action_sync_remote",
                             "action_trail_refresh_local",
                             "action_trail_select"):
                    setattr(app, name,
                            (lambda n=name: fired.append(n)))

                # Default view → the generic actions.
                await pilot.press("r")
                await pilot.pause()
                self.assertEqual(fired, ["action_refresh_board"])
                fired.clear()
                await pilot.press("s")
                await pilot.pause()
                self.assertEqual(fired, ["action_sync_remote"])
                fired.clear()

                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                # By-Trail → the trail actions, same keys.
                await pilot.press("r")
                await pilot.pause()
                self.assertEqual(fired, ["action_trail_refresh_local"])
                fired.clear()
                await pilot.press("s")
                await pilot.pause()
                self.assertEqual(fired, ["action_trail_select"])

        self._run(go())

    def test_commit_all_hidden_in_bytrail_even_when_modified(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                # Force a non-empty modified set so the generic guard passes.
                app.manager.get_modified_tasks = lambda: [object()]
                self.assertIsNot(app.check_action("commit_all", None), False)
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                self.assertIs(app.check_action("commit_all", None), False)

        self._run(go())


class TrailWatchTests(ByTrailTestBase):
    """t1268 AC5: the artifact-version watch that picks up an agent refresh
    which finished long after its launch dialog closed."""

    def _capture_launch(self, app):
        """Capture _launch_trail's result callback without creating a screen."""
        ab = self.ab
        box = {}

        class FakeScreen:
            def __init__(self, title, full_command, prompt_str, **kwargs):
                self.full_command = full_command

        patches = [
            patch.object(ab.board_trail_screen, "AgentCommandScreen", FakeScreen),
            patch.object(ab.board_trail_screen, "resolve_dry_run_command",
                         lambda root, op, *a, **k: f"CMD {op}"),
            patch.object(ab.board_trail_screen, "resolve_agent_string",
                         lambda root, op: "claudecode/test"),
            patch.object(app, "push_screen",
                         lambda screen, cb=None: box.__setitem__("cb", cb)),
        ]
        return box, patches

    def _launch_env(self, app, versions, tmux_result=(123, None)):
        """Patch every outward call the result callback can make."""
        ab = self.ab
        events = []

        class FakeTmux:
            new_window = True
            session = "s"
            window = "w"

        patches = [
            patch.object(ab.board_trail_screen, "_trail_versions",
                         lambda h: (events.append("versions"), versions)[1]),
            patch.object(app, "run_dialog_command",
                         lambda cmd: events.append("run")),
            # The baseline read is normally a thread worker; run it inline so
            # the launch sequence is deterministic. The REAL worker boundary
            # is exercised by ThreadWorkerTests.
            patch.object(ab.board_trail_screen, "launch_in_tmux",
                         lambda cmd, cfg: (events.append("tmux"),
                                           tmux_result)[1]),
            patch.object(ab.board_trail_screen, "maybe_spawn_minimonitor",
                         lambda s, w: None),
            patch.object(ab.board_trail_screen, "TmuxLaunchConfig", FakeTmux),
            patch.object(app, "_reload_active_trail",
                         lambda: events.append("reload")),
            patch.object(app, "notify", lambda *a, **k: events.append("notify")),
            patch.object(app, "_trail_baseline_worker",
                         lambda handle, then: then(ab.board_trail_screen
                                                   ._trail_versions(handle))),
        ]
        return events, patches, FakeTmux

    async def _get_callback(self, app, pilot):
        box, patches = self._capture_launch(app)
        with patches[0], patches[1], patches[2], patches[3]:
            app.action_trail_refresh_agent()
        await pilot.pause()
        return box["cb"]

    def _watch_state(self, app):
        return (app._trail_watch_handle, app._trail_watch_baseline,
                app._trail_watch_timer)

    # --- launch lifecycle -------------------------------------------------

    def test_opening_dialog_installs_no_watch(self):
        """Baseline is NOT captured while the confirmation dialog is open."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                seen = []
                with patch.object(ab.board_trail_screen, "_trail_versions",
                                  lambda h: (seen.append(h), ["v1"])[1]):
                    await self._get_callback(app, pilot)
                self.assertEqual(seen, [])
                self.assertIsNone(app._trail_watch_timer)

        self._run(go())

    def test_run_result_captures_baseline_before_launch(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                cb = await self._get_callback(app, pilot)
                events, patches, _ = self._launch_env(app, ["v1"])
                with patches[0], patches[1], patches[2], patches[3], \
                        patches[4], patches[5], patches[6], patches[7]:
                    cb("run")
                # Baseline read BEFORE the agent could possibly write.
                self.assertEqual(events[:2], ["versions", "run"])
                self.assertEqual(app._trail_watch_handle, "art:trail-test")
                self.assertEqual(app._trail_watch_baseline, ["v1"])
                self.assertIsNotNone(app._trail_watch_timer)
                app._stop_trail_watch()

        self._run(go())

    def test_tmux_success_installs_watch(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                cb = await self._get_callback(app, pilot)
                events, patches, FakeTmux = self._launch_env(app, ["v1"])
                with patches[0], patches[1], patches[2], patches[3], \
                        patches[4], patches[5], patches[6], patches[7]:
                    cb(FakeTmux())
                self.assertEqual(events[:2], ["versions", "tmux"])
                self.assertEqual(app._trail_watch_baseline, ["v1"])
                self.assertIsNotNone(app._trail_watch_timer)
                app._stop_trail_watch()

        self._run(go())

    def test_tmux_failure_installs_no_watch_and_does_not_reload(self):
        """A failed launch must not leave an orphan poller, nor re-fetch."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                # An earlier refresh is already being watched.
                app._install_trail_watch("art:trail-test", ["old"])
                before = self._watch_state(app)
                cb = await self._get_callback(app, pilot)
                events, patches, FakeTmux = self._launch_env(
                    app, ["new"], tmux_result=(None, "boom"))
                with patches[0], patches[1], patches[2], patches[3], \
                        patches[4], patches[5], patches[6], patches[7]:
                    cb(FakeTmux())
                self.assertIn("notify", events)
                self.assertNotIn("reload", events)
                self.assertEqual(self._watch_state(app), before)
                app._stop_trail_watch()

        self._run(go())

    def test_cancel_preserves_existing_watch_and_skips_reload(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                app._install_trail_watch("art:trail-test", ["old"])
                before = self._watch_state(app)
                cb = await self._get_callback(app, pilot)
                events, patches, _ = self._launch_env(app, ["new"])
                with patches[0], patches[1], patches[2], patches[3], \
                        patches[4], patches[5], patches[6], patches[7]:
                    cb(None)
                self.assertNotIn("reload", events)
                self.assertEqual(self._watch_state(app), before,
                                 "cancelling a dialog killed an unrelated "
                                 "in-flight agent's watch")
                app._stop_trail_watch()

        self._run(go())

    def test_failed_baseline_preserves_active_watcher(self):
        """Negative control for teardown-before-validate ordering."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                app._install_trail_watch("art:trail-test", ["old"])
                before = self._watch_state(app)
                stops = []
                real_stop = app._stop_trail_watch
                app._stop_trail_watch = lambda: stops.append(1)
                # A SUCCESSFUL launch whose baseline read fails ([]).
                app._install_trail_watch("art:trail-test", [])
                app._stop_trail_watch = real_stop
                self.assertEqual(stops, [],
                                 "an unreadable baseline tore down a valid "
                                 "watch and installed nothing")
                self.assertEqual(self._watch_state(app), before)
                app._stop_trail_watch()

        self._run(go())

    def test_install_twice_leaves_one_timer(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                app._install_trail_watch("art:trail-test", ["a"])
                first = app._trail_watch_timer
                app._install_trail_watch("art:trail-test", ["b"])
                second = app._trail_watch_timer
                self.assertIsNot(first, second)
                self.assertEqual(app._trail_watch_baseline, ["b"])
                app._stop_trail_watch()

        self._run(go())

    # --- supersession -----------------------------------------------------

    def test_stale_worker_callback_discarded_on_same_handle_restart(self):
        """The hazard a handle/view guard alone cannot catch.

        Re-arming for the SAME handle leaves handle and base_filter identical,
        so only a dedicated watch token retires the earlier worker.
        """
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                spawned = []
                app._trail_watch_worker = (
                    lambda gen, handle: spawned.append((gen, handle)))
                reloads = []
                app._reload_active_trail = lambda: reloads.append(1)

                app._install_trail_watch("art:trail-test", ["v1"])
                app._trail_watch_tick()
                self.assertEqual(len(spawned), 1)
                stale_gen = spawned[0][0]
                self.assertTrue(app._trail_watch_busy)

                # Re-arm for the same handle while that worker is in flight.
                app._install_trail_watch("art:trail-test", ["v2"])
                self.assertFalse(app._trail_watch_busy)

                # The first worker now reports — with a listing that DIFFERS
                # from the new baseline, so a missing guard would reload.
                app._on_trail_watch(stale_gen, "art:trail-test", ["v9"])
                self.assertEqual(reloads, [])
                self.assertFalse(app._trail_watch_busy,
                                 "stale callback cleared the new watch's "
                                 "busy flag")
                self.assertEqual(app._trail_watch_baseline, ["v2"])
                app._stop_trail_watch()

        self._run(go())

    def test_callback_after_stop_is_discarded(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                reloads = []
                app._reload_active_trail = lambda: reloads.append(1)
                app._install_trail_watch("art:trail-test", ["v1"])
                gen = app._trail_watch_gen
                app._stop_trail_watch()
                app._on_trail_watch(gen, "art:trail-test", ["v2"])
                self.assertEqual(reloads, [])

        self._run(go())

    def test_reload_active_trail_does_not_disarm_watch(self):
        """Negative control: the watch must not key off _trail_gen.

        The post-launch reload bumps _trail_gen while the agent is still
        running; keying the watch off it would silently stop the poller.
        """
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                app._install_trail_watch("art:trail-test", ["v1"])
                before = self._watch_state(app)
                app._trail_reload_worker = lambda gen, handle: None
                app._reload_active_trail()
                self.assertEqual(self._watch_state(app), before)
                app._stop_trail_watch()

        self._run(go())

    def test_busy_tick_spawns_no_second_worker(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                spawned = []
                app._trail_watch_worker = (
                    lambda gen, handle: spawned.append(gen))
                app._install_trail_watch("art:trail-test", ["v1"])
                app._trail_watch_tick()
                app._trail_watch_tick()
                app._trail_watch_tick()
                self.assertEqual(len(spawned), 1)
                app._stop_trail_watch()

        self._run(go())

    # --- polling semantics ------------------------------------------------

    def test_transient_versions_failure_is_a_retry_not_a_change(self):
        """_trail_versions returns [] for EVERY failure — never a 'change'."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                reloads = []
                app._reload_active_trail = lambda: reloads.append(1)
                app._install_trail_watch("art:trail-test", ["v1"])
                gen = app._trail_watch_gen
                app._on_trail_watch(gen, "art:trail-test", [])
                self.assertEqual(reloads, [])
                self.assertIsNotNone(app._trail_watch_timer)
                self.assertEqual(app._trail_watch_gen, gen,
                                 "a transient failure stopped the watch")
                app._stop_trail_watch()

        self._run(go())

    def test_unchanged_versions_keep_watching_changed_reloads(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                reloads = []
                notes = []
                app._reload_active_trail = lambda: reloads.append(1)
                app.notify = lambda *a, **k: notes.append(a)
                app._install_trail_watch("art:trail-test", ["v1"])

                app._on_trail_watch(app._trail_watch_gen, "art:trail-test",
                                    ["v1"])
                self.assertEqual(reloads, [])
                self.assertIsNotNone(app._trail_watch_timer)

                app._on_trail_watch(app._trail_watch_gen, "art:trail-test",
                                    ["v2", "v1"])
                self.assertEqual(len(reloads), 1)
                self.assertIsNone(app._trail_watch_timer,
                                  "watch kept polling after the reload")
                self.assertTrue(notes)

        self._run(go())

    def test_foreign_handle_and_view_change_stop_the_watch(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                reloads = []
                app._reload_active_trail = lambda: reloads.append(1)

                app._install_trail_watch("art:trail-test", ["v1"])
                app._on_trail_watch(app._trail_watch_gen, "art:other", ["v2"])
                self.assertEqual(reloads, [])
                self.assertIsNone(app._trail_watch_timer)

                # Leaving By-Trail stops it.
                app._install_trail_watch("art:trail-test", ["v1"])
                self.assertIsNotNone(app._trail_watch_timer)
                app._set_base_filter("all")
                await pilot.pause()
                self.assertIsNone(app._trail_watch_timer)

        self._run(go())

    def test_activating_another_trail_stops_the_watch(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                app._install_trail_watch("art:trail-test", ["v1"])
                app._activate_trail("art:trail-other")
                await pilot.pause()
                self.assertIsNone(app._trail_watch_timer)
                self.assertEqual(app._trail_watch_handle, "")

        self._run(go())

    def test_tick_ceiling_stops_the_watch(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                app._trail_watch_worker = lambda gen, handle: None
                app._install_trail_watch("art:trail-test", ["v1"])
                for _ in range(ab.TRAIL_WATCH_MAX_TICKS):
                    app._trail_watch_busy = False
                    app._trail_watch_tick()
                self.assertIsNotNone(app._trail_watch_timer)
                app._trail_watch_busy = False
                app._trail_watch_tick()          # one past the ceiling
                self.assertIsNone(app._trail_watch_timer)

        self._run(go())


class ThreadWorkerTests(ByTrailTestBase):
    """The REAL @work(thread=True) boundary for the t1268 workers.

    Every other watch test stubs the worker to stay deterministic; these drive
    the actual thread hop. Walks the axes of
    aidocs/framework/testing_conventions.md that apply to a Textual thread
    worker + set_interval timer:

      1. Lifecycle      — start idempotency, start-after-stop, stop
                          idempotency, stop with pending work.
      2. Concurrency    — 50 concurrent real workers; exactly one reload wins.
      4. Failure recov. — the versions read fails; next poll is clean, no raise.
      5. Resource bound.— artifact script absent → clean [] fallback, watch
                          survives.
      6. Cleanup        — bounded thread use: repeated runs do not grow the
                          thread set. NOTE the guarantee is deliberately
                          weaker than "threads are joined / enumerate()
                          returns to the pre-run baseline": Textual dispatches
                          thread workers onto a pool, so the first run adds a
                          thread that legitimately persists. What is asserted
                          is no growth across subsequent runs, measured from a
                          warmed baseline.

    Not applicable, deliberately: axis 3 (mixed contexts / sync caller inside a
    running loop on another thread) — no asyncio bridge is introduced here;
    Textual owns the loop and `call_from_thread` is its sanctioned hop. Axis 7
    (behaviour parity old vs new) — these are new code paths with no
    predecessor to compare against.
    """

    async def _wait(self, pilot, pred, tries=100, delay=0.05):
        for _ in range(tries):
            if pred():
                return True
            await asyncio.sleep(delay)
            await pilot.pause()
        return pred()

    def test_real_watch_worker_delivers_on_the_main_thread(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                seen = {}
                app._reload_active_trail = (
                    lambda: seen.update(thread=threading.current_thread()))
                with patch.object(ab.board_trail_screen, "_trail_versions",
                                  lambda h: ["v2"]):
                    app._install_trail_watch("art:trail-test", ["v1"])
                    app._trail_watch_tick()          # REAL thread worker
                    ok = await self._wait(pilot, lambda: "thread" in seen)
                self.assertTrue(ok, "real worker never delivered its callback")
                self.assertIs(seen["thread"], threading.main_thread(),
                              "callback did not hop back to the UI thread")
                self.assertIsNone(app._trail_watch_timer)

        self._run(go())

    def test_an_exclusive_default_group_worker_cannot_strand_the_watch(self):
        """An exclusive default-group worker (`_run_sync`, which the
        auto-refresh timer starts) in the SAME tick as a poll must not cancel
        the poll before it starts: `_trail_watch_busy` would stay set and
        every later tick skip, so the refresh is never picked up (t1988)."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                reloads = []
                app._reload_active_trail = lambda: reloads.append(1)
                app.notify = lambda *a, **k: None
                with patch.object(ab.board_trail_screen, "_trail_versions",
                                  lambda h: ["v2"]):
                    app._install_trail_watch("art:trail-test", ["v1"])
                    app._trail_watch_tick()          # REAL thread worker
                    app.run_worker(lambda: None, thread=True, exclusive=True)
                    ok = await self._wait(pilot, lambda: reloads)
                self.assertTrue(ok, "the poll never reported")
                self.assertEqual(reloads, [1])
                self.assertFalse(app._trail_watch_busy)
                app._stop_trail_watch()

        self._run(go())

    def test_an_exclusive_default_group_worker_cannot_strand_the_launch(self):
        """Same race for the baseline read behind a confirmed `R`: cancelled
        before it starts, the agent is never launched and
        `_trail_launch_pending` keeps `R` disabled until restart (t1988)."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                launches = []
                app._reload_active_trail = lambda: None
                with patch.object(ab.board_trail_screen, "_trail_versions",
                                  lambda h: ["v1"]):
                    app._with_trail_baseline(
                        "art:trail-test",
                        lambda b: app._finish_trail_launch(
                            b, "art:trail-test", lambda: launches.append(b)))
                    app.run_worker(lambda: None, thread=True, exclusive=True)
                    ok = await self._wait(pilot, lambda: launches)
                self.assertTrue(ok, "the confirmed launch never ran")
                self.assertEqual(launches, [["v1"]])
                self.assertFalse(app._trail_launch_pending)
                app._stop_trail_watch()

        self._run(go())

    def test_real_reload_worker_replaces_the_document(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                # A cached copy of the same trail, as a scan would leave it.
                app._trail_infos = [ab.TrailInfo(
                    handle="art:trail-test", owner_id="9000",
                    owner_archived=False, owner_folded=False,
                    doc=_ghost_doc())]
                fresh = _ghost_doc()
                fresh["title"] = "Reloaded trail"
                with patch.object(ab.board_trail_screen, "load_trail_blob",
                                  lambda h: (fresh, "", [])):
                    app._reload_active_trail()       # REAL thread worker
                    ok = await self._wait(
                        pilot,
                        lambda: (app._trail_doc or {}).get("title")
                        == "Reloaded trail")
                self.assertTrue(ok, "reload worker never applied the document")
                # The cached entry was updated in place (t1895), so a later
                # `s` cannot resurrect the superseded document.
                self.assertEqual([i.doc.get("title") for i in app._trail_infos],
                                 ["Reloaded trail"])
                self.assertEqual(app._trail_infos[0].owner_id, "9000")

        self._run(go())

    def test_fifty_concurrent_real_workers_produce_one_reload(self):
        """Axis 2. The token must hold under genuine thread concurrency."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                reloads = []
                threads = []
                app._reload_active_trail = lambda: reloads.append(1)
                app.notify = lambda *a, **k: None

                def versions(_handle):
                    threads.append(threading.current_thread())
                    return ["v2"]                   # always "changed"

                with patch.object(ab.board_trail_screen, "_trail_versions", versions):
                    app._install_trail_watch("art:trail-test", ["v1"])
                    gen = app._trail_watch_gen
                    for _ in range(50):
                        app._trail_watch_worker(gen, "art:trail-test")
                    await self._wait(pilot, lambda: len(threads) >= 50)
                    await self._wait(pilot, lambda: reloads, tries=20)
                self.assertEqual(
                    len(reloads), 1,
                    f"expected exactly one reload, got {len(reloads)}")
                self.assertIsNone(app._trail_watch_timer)
                # They really did run off the UI thread.
                self.assertTrue(
                    any(t is not threading.main_thread() for t in threads))

        self._run(go())

    def test_missing_artifact_script_is_a_clean_retry(self):
        """Axes 4 + 5: the binary is absent — no raise, watch survives."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                reloads = []
                app._reload_active_trail = lambda: reloads.append(1)
                landed = []
                real_cb = app._on_trail_watch

                def spy(gen, handle, versions):
                    landed.append(versions)
                    return real_cb(gen, handle, versions)

                app._on_trail_watch = spy
                missing = Path("/nonexistent/aitask_artifact.sh")
                # Patched on trail_discovery, not the board: _trail_versions
                # lives there and reads ARTIFACT_SCRIPT from its own module
                # namespace, so rebinding the board's re-export is not seen
                # and the REAL binary would run (t1647_1).
                with patch.object(ab.trail_discovery, "ARTIFACT_SCRIPT", missing):
                    app._install_trail_watch("art:trail-test", ["v1"])
                    app._trail_watch_tick()          # REAL worker + real subprocess call
                    ok = await self._wait(pilot, lambda: landed)
                self.assertTrue(ok, "worker never reported")
                # _trail_versions swallows FileNotFoundError → [] → retry.
                self.assertEqual(landed[0], [])
                self.assertEqual(reloads, [])
                self.assertIsNotNone(app._trail_watch_timer,
                                     "a missing binary stopped the watch")
                app._stop_trail_watch()

        self._run(go())

    def test_worker_threads_do_not_leak_per_invocation(self):
        """Axis 6: repeated real worker runs must not grow the thread set.

        Textual runs thread workers on a pooled thread, so the FIRST run
        legitimately adds one and keeps it. The leak signal is therefore
        growth across subsequent runs, measured from a warmed baseline — an
        absolute count taken before any worker ran would flag pool reuse as a
        leak.
        """
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                app._reload_active_trail = lambda: None
                done = []
                with patch.object(
                        ab.board_trail_screen, "_trail_versions",
                        lambda h: (done.append(1), ["v1"])[1]):
                    app._install_trail_watch("art:trail-test", ["v1"])
                    # Warm the pool with one run, THEN take the baseline.
                    app._trail_watch_tick()
                    await self._wait(pilot, lambda: len(done) >= 1)
                    baseline = threading.active_count()
                    for i in range(12):
                        app._trail_watch_busy = False
                        app._trail_watch_tick()
                        await self._wait(pilot, lambda n=i: len(done) > n + 1)
                    settled = await self._wait(
                        pilot,
                        lambda: threading.active_count() <= baseline,
                        tries=60)
                self.assertEqual(len(done), 13)
                self.assertTrue(
                    settled,
                    f"threads grew across runs: warmed baseline={baseline} "
                    f"now={threading.active_count()}")
                app._stop_trail_watch()

        self._run(go())

    def test_stop_idempotent_and_start_after_stop(self):
        """Axis 1: stop twice is safe, and a watch can be re-armed after."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                app._stop_trail_watch()
                app._stop_trail_watch()              # idempotent
                self.assertIsNone(app._trail_watch_timer)

                app._install_trail_watch("art:trail-test", ["v1"])
                self.assertIsNotNone(app._trail_watch_timer)
                app._stop_trail_watch()
                self.assertIsNone(app._trail_watch_timer)

                # start-after-stop works and gets a fresh token.
                gen_before = app._trail_watch_gen
                app._install_trail_watch("art:trail-test", ["v2"])
                self.assertIsNotNone(app._trail_watch_timer)
                self.assertGreater(app._trail_watch_gen, gen_before)
                self.assertEqual(app._trail_watch_baseline, ["v2"])
                app._stop_trail_watch()

        self._run(go())


class TrailWorkerGroupTests(unittest.TestCase):
    """Every non-exclusive worker of the trail mixin names its own group.

    `exclusive` workers in Textual's default group (`_run_sync`,
    `run_dialog_command`) cancel every worker in it, and a worker cancelled
    before it starts never runs its body — state its callback would reset
    stays stuck (t1979, t1988). The jump, watch and launch workers are pinned
    behaviourally; this covers the rest and any worker added later."""

    SOURCE = REPO_ROOT / ".aitask-scripts" / "board" / "board_trail_screen.py"
    KNOWN = {"_trail_link_worker", "_trail_jump_prepare_worker",
             "_trail_jump_finish_worker", "_trail_discovery_worker",
             "_trail_xdep_worker", "_trail_drift_worker",
             "_trail_reload_worker", "_trail_watch_worker",
             "_trail_baseline_worker"}

    @staticmethod
    def _workers(tree):
        """(name, keywords) of each function decorated with `work`."""
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in node.decorator_list:
                if isinstance(dec, ast.Name) and dec.id == "work":
                    yield node.name, {}
                elif (isinstance(dec, ast.Call)
                      and isinstance(dec.func, ast.Name)
                      and dec.func.id == "work"):
                    yield node.name, {k.arg: k.value for k in dec.keywords}

    def test_non_exclusive_workers_run_outside_the_default_group(self):
        tree = ast.parse(self.SOURCE.read_text(encoding="utf-8"))
        scanned, offenders = set(), []
        for name, kw in self._workers(tree):
            exclusive = kw.get("exclusive")
            if isinstance(exclusive, ast.Constant) and exclusive.value is True:
                continue                  # a canceller: its group is deliberate
            scanned.add(name)
            group = kw.get("group")
            if not (isinstance(group, ast.Constant)
                    and isinstance(group.value, str)
                    and group.value not in ("", "default")):
                offenders.append(name)
        # Vacuity guard: a decorator spelled differently would hide workers.
        self.assertLessEqual(self.KNOWN, scanned,
                             f"scan missed workers: {self.KNOWN - scanned}")
        self.assertEqual(offenders, [],
                         "non-exclusive workers in the default group")


class LaunchFallbackTests(ByTrailTestBase):
    """t1268: the direct-launch fallback honours the same AC5 contract."""

    def test_direct_launch_fallback_installs_watch_and_reloads(self):
        """resolve_dry_run_command returning nothing must not opt the
        fallback out of the version watch / post-launch pickup."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                events = []
                patches = [
                    patch.object(ab.board_trail_screen, "resolve_dry_run_command",
                                 lambda root, op, *a, **k: ""),
                    patch.object(ab.board_trail_screen, "_trail_versions",
                                 lambda h: (events.append("versions"),
                                            ["v1"])[1]),
                    patch.object(app, "run_dialog_command",
                                 lambda cmd: events.append("run")),
                    patch.object(app, "_reload_active_trail",
                                 lambda: events.append("reload")),
                    patch.object(app, "notify", lambda *a, **k: None),
                    patch.object(app, "_trail_baseline_worker",
                                 lambda handle, then:
                                     then(ab.board_trail_screen
                                          ._trail_versions(handle))),
                ]
                with patches[0], patches[1], patches[2], patches[3], \
                        patches[4], patches[5]:
                    app.action_trail_refresh_agent()
                # Baseline before launch, watch installed, pickup requested.
                self.assertEqual(events, ["versions", "run", "reload"])
                self.assertEqual(app._trail_watch_handle, "art:trail-test")
                self.assertEqual(app._trail_watch_baseline, ["v1"])
                self.assertIsNotNone(app._trail_watch_timer)
                app._stop_trail_watch()

        self._run(go())

    def test_baseline_read_is_off_the_ui_thread(self):
        """The read shells out with a 15s timeout; it must not run inline on
        the screen-result callback."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                where = {}
                got = []
                with patch.object(
                        ab.board_trail_screen, "_trail_versions",
                        lambda h: (where.update(
                            thread=threading.current_thread()), ["v1"])[1]):
                    app._with_trail_baseline(
                        "art:trail-test", lambda b: got.append(b))
                    ok = await self._wait(pilot, lambda: got)
                self.assertTrue(ok, "baseline callback never arrived")
                self.assertEqual(got, [["v1"]])
                self.assertIsNot(where["thread"], threading.main_thread(),
                                 "baseline read ran on the UI thread")

        self._run(go())

    async def _wait(self, pilot, pred, tries=100, delay=0.05):
        for _ in range(tries):
            if pred():
                return True
            await asyncio.sleep(delay)
            await pilot.pause()
        return pred()

    def test_repeated_R_during_an_in_flight_baseline_launches_once(self):
        """The baseline read can take up to 15s with the dialog already
        closed; a second confirmed `R` in that window must not spawn a second
        refresh agent."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                pending = []
                launches = []
                reloads = []
                # Hold the baseline in flight: capture `then`, never call it.
                app._trail_baseline_worker = (
                    lambda handle, then: pending.append(then))
                app._launch_trail = (
                    lambda args, suffix, watch_handle="", **_kw:
                        (launches.append(list(args)),
                         app._with_trail_baseline(
                             watch_handle, lambda b: None))[0])
                # The post-launch pickup is REQUESTED, not performed: the real
                # _reload_active_trail starts a @work(thread=True) reload worker
                # that outlives these assertions and fails this test from
                # run_test's teardown instead (t1487). Same idiom as the sibling
                # test_direct_launch_fallback_installs_watch_and_reloads above.
                app._reload_active_trail = lambda: reloads.append("reload")
                started = bf.block_app_worker_starts(app)

                app.action_trail_refresh_agent()
                await pilot.pause()
                self.assertEqual(len(launches), 1)
                self.assertTrue(app._trail_launch_pending)
                # Footer stops advertising it while the launch is pending.
                self.assertIs(
                    app.check_action("trail_refresh_agent", None), False)
                self.assertNotIn("trail_refresh_agent",
                                 self._footer_actions(app))

                # A second press during the window is a no-op.
                app.action_trail_refresh_agent()
                app.action_trail_refresh_agent()
                self.assertEqual(len(launches), 1,
                                 "a second agent was launched while the "
                                 "first baseline was still in flight")

                # Once the baseline lands the guard clears and `R` works again.
                app._finish_trail_launch(["v1"], "", lambda: True)
                self.assertEqual(reloads, ["reload"],
                                 "the post-launch pickup was not requested")
                self.assertFalse(app._trail_launch_pending)
                self.assertIsNot(
                    app.check_action("trail_refresh_agent", None), False)
                app.action_trail_refresh_agent()
                self.assertEqual(len(launches), 2)

                # Drain the residue this test deliberately created: the last `R`
                # re-armed the guard and captured a baseline callback that is
                # never invoked, so nothing may be left in flight at block exit.
                self.assertEqual(len(pending), 2,
                                 "both baselines captured, neither invoked")
                app._trail_launch_pending = False
                pending.clear()
                self.assertNoLiveWorkers(app, started)

        self._run(go())

    def test_pending_guard_updates_the_rendered_footer(self):
        """AC6 at the RENDERED level, not just active_bindings.

        Textual's mounted Footer recomposes only on the bindings_updated
        signal, so a check_action change without refresh_bindings() leaves the
        FooterKey widget on screen advertising a key that has become a no-op.
        Asserting on active_bindings alone cannot see that.
        """
        ab = self.ab
        from textual.widgets import Footer
        from textual.widgets._footer import FooterKey

        def footer_keys(app) -> dict:
            return {k.key: k.description
                    for k in app.query_one(Footer).query(FooterKey)}

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(200, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                await pilot.pause()

                # BEFORE: the key is rendered in the footer.
                before = footer_keys(app)
                self.assertEqual(before.get("R"), "Agent Refresh", before)

                pending = []
                reloads = []
                app._trail_baseline_worker = (
                    lambda handle, then: pending.append(then))
                app._launch_trail = (
                    lambda args, suffix, watch_handle="", **_kw:
                        app._with_trail_baseline(watch_handle, lambda b: None))
                # Requested, not performed — see t1487 on the sibling test.
                app._reload_active_trail = lambda: reloads.append("reload")
                started = bf.block_app_worker_starts(app)
                app.action_trail_refresh_agent()
                await pilot.pause()
                await pilot.pause()

                # DURING: it must be gone from the rendered footer too.
                during = footer_keys(app)
                self.assertNotIn(
                    "R", during,
                    "R Agent Refresh stayed rendered while it was a no-op")
                # The rendered text no longer mentions it either.
                rendered = " ".join(
                    str(k.render()) for k in
                    app.query_one(Footer).query(FooterKey))
                self.assertNotIn("Agent Refresh", rendered)

                # AFTER: clearing the guard restores it on screen.
                app._finish_trail_launch(["v1"], "", lambda: True)
                await pilot.pause()
                await pilot.pause()
                after = footer_keys(app)
                self.assertEqual(after.get("R"), "Agent Refresh", after)
                self.assertEqual(reloads, ["reload"])
                self.assertEqual(len(pending), 1)
                pending.clear()
                self.assertNoLiveWorkers(app, started)

        self._run(go())

    def test_failed_launch_clears_the_pending_guard(self):
        """A launch that never started must not wedge `R` permanently."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                app._reload_active_trail = lambda: None
                app._trail_launch_pending = True
                app._finish_trail_launch(["v1"], "art:trail-test",
                                         lambda: False)
                self.assertFalse(app._trail_launch_pending)
                self.assertIsNone(app._trail_watch_timer)

        self._run(go())

    def test_no_watch_requested_stays_synchronous(self):
        """The create-trail path (no watch_handle) is unchanged."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                got = []
                called = []
                with patch.object(ab.board_trail_screen, "_trail_versions",
                                  lambda h: called.append(h)):
                    app._with_trail_baseline("", lambda b: got.append(b))
                # Resolved inline, no worker, no versions read.
                self.assertEqual(got, [None])
                self.assertEqual(called, [])

        self._run(go())


class FreshnessGatingTests(ByTrailTestBase):
    """t1268: no refresh key may advertise itself without a trail to act on."""

    def test_refresh_keys_hidden_until_a_trail_is_active(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                # Enter By-Trail with NO active trail (selector cancelled).
                app._trail_infos = []
                app._open_trail_select = lambda rescan=False: None
                app._set_base_filter("bytrail")
                await pilot.pause()
                await pilot.pause()
                self.assertIsNone(app.active_trail_handle)
                actions = self._footer_actions(app)
                for action in ("trail_refresh_local", "trail_refresh_drift",
                               "trail_refresh_agent"):
                    self.assertIs(app.check_action(action, None), False,
                                  f"{action} advertised with no active trail")
                    self.assertNotIn(action, actions)
                # Selecting and syncing remain available and meaningful.
                self.assertIsNot(app.check_action("trail_select", None), False)
                self.assertIsNot(app.check_action("trail_sync", None), False)
                self.assertIn("trail_select", actions)

                # With a trail active they all come back.
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                actions = self._footer_actions(app)
                for action in ("trail_refresh_local", "trail_refresh_drift",
                               "trail_refresh_agent"):
                    self.assertIn(action, actions)

        self._run(go())


# A trail title long enough to swallow the header row on its own. The clipping
# this pins is a function of title length, so it must not be a short fixture.
_LONG_TRAIL_TITLE = ("Cross-repo gate framework landing order and verifier "
                     "registry consolidation")


class BannerRenderTests(ByTrailTestBase):
    """t1278: the freshness banner must reach the SCREEN, not just sub_title.

    Every pre-existing banner assertion in this file reads `app.sub_title`,
    which was correct the whole time the banner was invisible. These tests
    assert on the composited frame instead, and each one was confirmed to fail
    against the pre-fix source (docked #filter_area / unbudgeted banner).
    """

    @staticmethod
    def _doc(title: str) -> dict:
        doc = copy.deepcopy(_load_fixture())
        doc["title"] = title
        return doc

    async def _enter_live_bytrail(self, app, pilot, doc):
        """Enter By-Trail WITHOUT stubbing _start_trail_drift.

        _enter_synthetic_bytrail no-ops the drift kick, which is right for
        tests about other things but would sever the very chain these tests
        exist to exercise."""
        app.active_trail_handle = "art:trail-test"
        app._trail_infos = []
        app._trail_doc = doc
        app._trail_error = ""
        app._set_base_filter("bytrail")
        await pilot.pause()
        await pilot.pause()

    def test_d_key_drives_checking_then_stale_onto_the_header_row(self):
        """The reported flow, end to end, through the real key and workers.

        Only the two module-level subprocess seams are replaced. The key
        press, action dispatch, worker launch, thread hop and callback
        ordering are all the production ones, so a regression in any of them
        fails here — which a test that injected _trail_drift and called
        _refresh_subtitle() directly could not detect.
        """
        ab = self.ab

        async def go():
            # Gate the reload worker so the intermediate "checking" frame is
            # observed deterministically instead of raced for.
            gate = threading.Event()

            def fake_load(handle):
                gate.wait(timeout=5)
                return (self._doc("Gate framework landing order"), "", ["v1"])

            def fake_drift(handle):
                return ("STALE", [("stale_status", "aitasks#1", "d1"),
                                  ("stale_status", "aitasks#2", "d2")])

            with patch.object(ab.board_trail_screen, "load_trail_blob", fake_load), \
                    patch.object(ab.board_trail_screen, "run_trail_drift", fake_drift):
                app = ab.KanbanApp()
                async with app.run_test(size=(160, 40)) as pilot:
                    await pilot.pause()
                    await self._enter_live_bytrail(
                        app, pilot, self._doc("Gate framework landing order"))
                    await app.workers.wait_for_complete()
                    await pilot.pause()
                    self.assertIn("⚠ stale: 2", self._screen_rows(app)[0])

                    await pilot.press("d")
                    # Two beats, not one: _reload_active_trail writes the
                    # subtitle synchronously but the frame still has to
                    # composite. Safe to over-wait — the reload worker is
                    # gated, so the "checking" state cannot elapse.
                    await pilot.pause()
                    await pilot.pause()
                    try:
                        self.assertIn("⟳ checking freshness…",
                                      self._screen_rows(app)[0])
                    finally:
                        # Release the worker even when the assertion above
                        # fails: an unreleased gate parks the thread until its
                        # 5s timeout, making a failing test a slow noisy one.
                        gate.set()
                        await app.workers.wait_for_complete()
                    await pilot.pause()
                    await app.workers.wait_for_complete()
                    await pilot.pause()
                    self.assertIn("⚠ stale: 2", self._screen_rows(app)[0])

        self._run(go())

    def test_marker_survives_narrow_terminals_and_long_titles(self):
        """The marker is the TAIL, so it is what HeaderTitle clips first.

        Asserts the presence of each COMPLETE status substring. That is both
        necessary and sufficient: clipping destroys the substring being
        matched ("(⚠ s…" does not contain "⚠ stale: 3"). Deliberately no
        generic "row 0 has no ellipsis" rule — the checking marker ends in one
        by design, and the elided-title rungs render one inside the quotes.
        """
        ab = self.ab

        async def check(width, verdict, expected):
            def fake_drift(handle):
                return (verdict, [("stale_status", f"aitasks#{i}", "d")
                                  for i in range(3)])

            with patch.object(ab.board_trail_screen, "run_trail_drift", fake_drift):
                app = ab.KanbanApp()
                async with app.run_test(size=(width, 30)) as pilot:
                    await pilot.pause()
                    await self._enter_live_bytrail(
                        app, pilot, self._doc(_LONG_TRAIL_TITLE))
                    await app.workers.wait_for_complete()
                    await pilot.pause()
                    row0 = self._screen_rows(app)[0]
                    self.assertIn(expected, row0,
                                  f"width={width}: {expected!r} clipped off "
                                  f"the header row: {row0.strip()!r}")

        async def go():
            # 80 is an ordinary terminal and is where the unbudgeted banner
            # clipped even a SHORT title; 60 forces the title off entirely.
            for width in (160, 120, 100, 80, 60):
                await check(width, "STALE", "⚠ stale: 3")

        self._run(go())

    def test_checking_marker_survives_down_to_its_declared_floor(self):
        """Pins the bound rather than claiming the ladder is width-proof.

        The shed can drop the trail title but not the app title, which
        HeaderTitle owns — so each marker has a hard floor. Measured:
        "⟳ checking freshness…" needs >=55 columns, "⚠ stale: N" needs >=44.
        Tested AT the bound; below it the banner degrades by clipping, which
        is the documented behaviour, not a crash.
        """
        ab = self.ab

        async def go():
            gate = threading.Event()

            def fake_drift(handle):
                gate.wait(timeout=5)
                return ("STALE", [("stale_status", "aitasks#1", "d")])

            with patch.object(ab.board_trail_screen, "run_trail_drift", fake_drift):
                app = ab.KanbanApp()
                async with app.run_test(size=(60, 30)) as pilot:
                    await pilot.pause()
                    await self._enter_live_bytrail(
                        app, pilot, self._doc(_LONG_TRAIL_TITLE))
                    # Gated drift worker: the "checking" frame cannot elapse,
                    # so an extra beat is free insurance under load.
                    await pilot.pause()
                    try:
                        self.assertIn("⟳ checking freshness…",
                                      self._screen_rows(app)[0])
                    finally:
                        gate.set()
                        await app.workers.wait_for_complete()

        self._run(go())

        async def stale_floor():
            def fake_drift(handle):
                return ("STALE", [("stale_status", "aitasks#1", "d")] * 3)

            with patch.object(ab.board_trail_screen, "run_trail_drift", fake_drift):
                app = ab.KanbanApp()
                async with app.run_test(size=(44, 30)) as pilot:
                    await pilot.pause()
                    await self._enter_live_bytrail(
                        app, pilot, self._doc(_LONG_TRAIL_TITLE))
                    await app.workers.wait_for_complete()
                    await pilot.pause()
                    self.assertIn("⚠ stale: 3", self._screen_rows(app)[0])

        self._run(stale_floor())

    def test_autorefresh_status_renders_without_a_trail(self):
        """The board-wide half: sub_title was invisible outside By-Trail too.

        Pins that the fix is not By-Trail-specific — the same occluded header
        hid the auto-refresh state for every user in every view.
        """
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(120, 30)) as pilot:
                await pilot.pause()
                self.assertIn("Auto-refresh", self._screen_rows(app)[0])

        self._run(go())

    def test_header_row_costs_no_board_height_and_keeps_a_separator(self):
        """Undocking bought the header row from the redundant bottom margin.

        Pins both halves of that trade so a later CSS edit cannot silently
        take a row from the lanes, nor collapse the filter/lane boundary.
        """
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(120, 20)) as pilot:
                await pilot.pause()
                board = app.query_one("#board_container")
                self.assertEqual((board.region.x, board.region.y), (0, 4),
                                 "lanes moved: the header row was paid for "
                                 "out of board height, not the old margin")
                rows = self._screen_rows(app)
                # Row 3 separates the filter row from the lanes. The search
                # Input's bottom border sits on its right; the left must stay
                # clear so the boundary reads as a boundary.
                self.assertEqual(rows[3][:40].strip(), "",
                                 f"filter/lane separator lost: {rows[3]!r}")

        self._run(go())


class RefreshDoubleTapTests(ByTrailTestBase):
    """t1279: a double-tapped `R` must not confirm the launch dialog.

    `R` opens AgentCommandScreen, which binds `R -> run`, so the second press
    was consumed by the modal and confirmed it — launching a real agent the
    user never reviewed (t1273 item #5).

    These tests drive the REAL dialog through real key dispatch. The existing
    TrailWatchTests / LaunchFallbackTests call action_trail_refresh_agent()
    directly against a FakeScreen and therefore cannot see this bug.
    """

    def _env(self, app, clock, *, tmux: bool):
        """Patch the launch surface, the dialog's tmux shape, and the clock.

        Returns `(launches, reloads, patches)`."""
        ab = self.ab
        launches = []
        reloads = []

        return launches, reloads, [
            patch.object(acs, "_monotonic", clock),
            patch.object(acs, "is_tmux_available", lambda: tmux),
            patch.object(acs, "get_tmux_sessions", lambda: ["work"]),
            patch.object(acs, "get_tmux_windows", lambda s: [("0", "main")]),
            patch.object(acs, "load_tmux_defaults", lambda root: {
                "default_split": "vertical",
                "default_session": "work",
                "prefer_tmux": tmux,
            }),
            patch.object(ab.board_trail_screen, "resolve_dry_run_command",
                         lambda root, op, *a, **k: f"CMD {op}"),
            patch.object(ab.board_trail_screen, "resolve_agent_string",
                         lambda root, op: "claudecode/test"),
            patch.object(ab.board_trail_screen, "_trail_versions", lambda h: ["v1"]),
            patch.object(app, "_trail_baseline_worker",
                         lambda handle, then: then(["v1"])),
            patch.object(ab.board_trail_screen, "maybe_spawn_minimonitor",
                         lambda s, w: None),
            # The two ways a confirmed dialog reaches a real agent.
            patch.object(app, "run_dialog_command",
                         lambda cmd: launches.append(("terminal", cmd))),
            patch.object(ab.board_trail_screen, "launch_in_tmux",
                         lambda cmd, cfg: (launches.append(("tmux", cmd)),
                                           (123, None))[1]),
            # A confirmed launch reaches _after_trail_launch() -> the real
            # _reload_active_trail, whose @work reload worker would still be
            # running at run_test teardown and fail this test from there
            # (t1487). Record the request instead of performing it.
            patch.object(app, "_reload_active_trail",
                         lambda: reloads.append("reload")),
        ]

    def _double_tap(self, tmux: bool):
        ab = self.ab
        clock = FakeClock()

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                launches, reloads, patches = self._env(app, clock, tmux=tmux)
                for ctx in patches:
                    ctx.start()
                started = bf.block_app_worker_starts(app)
                try:
                    # _press_keys interleaves wait_for_idle between keys, so
                    # this is a genuine double-tap, not two isolated presses.
                    await pilot.press("R", "R")
                    await pilot.pause()
                    self.assertIsInstance(app.screen, ab.AgentCommandScreen,
                                          "the dialog was dismissed by the "
                                          "second R")
                    self.assertEqual(launches, [],
                                     "an agent was launched without review")
                    self.assertEqual(reloads, [],
                                     "a refused double-tap requested a reload")

                    # ...and the dialog is not left crippled: past the window
                    # the same key runs normally.
                    clock.advance(acs.OPENING_DEBOUNCE_SECONDS + 0.05)
                    await pilot.press("R")
                    await pilot.pause()
                    self.assertEqual(len(launches), 1, launches)
                    self.assertEqual(launches[0][0],
                                     "tmux" if tmux else "terminal")
                    self.assertEqual(reloads, ["reload"],
                                     "the confirmed launch requested no pickup")
                finally:
                    # The confirmed launch installed a version watch; leaving its
                    # timer armed is residue this block must not outlive (t1487).
                    app._stop_trail_watch()
                    for ctx in reversed(patches):
                        ctx.stop()
                self.assertNoLiveWorkers(app, started)

        self._run(go())

    def test_double_tap_does_not_launch_in_terminal_mode(self):
        self._double_tap(tmux=False)

    def test_double_tap_does_not_launch_in_tmux_mode(self):
        """The realistic case: inside tmux the dialog opens on the tmux tab,
        so an unreviewed confirm spawns a background agent window."""
        self._double_tap(tmux=True)

    def test_board_threads_the_resolved_key_through_normalisation(self):
        """A remapped launch key must still reach the guard.

        resolve_key() returns the literal from the shortcut editor ("#");
        event.key and BindingsMap use Textual's normalised name.
        """
        ab = self.ab
        clock = FakeClock()

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                _launches, _reloads, patches = self._env(app, clock, tmux=False)
                patches.append(patch.object(
                    ab.board_trail_screen, "resolve_key",
                    lambda scope, action, default=None: "#"))
                for ctx in patches:
                    ctx.start()
                try:
                    await pilot.press("R")
                    await pilot.pause()
                    self.assertIsInstance(app.screen, ab.AgentCommandScreen)
                    self.assertEqual(app.screen._debounce_key, "number_sign")
                finally:
                    for ctx in reversed(patches):
                        ctx.stop()

        self._run(go())


class TrailRefResolutionTests(ByTrailTestBase):
    """t1354_1: fixture trail refs must resolve to REAL cards, not ghosts.

    `load_local_project_name` returns "" when the fixture has no
    `project_config.yaml`, `trail_ref_to_local_id` then returns None, and every
    `aitasks#<id>` member renders as an unresolvable cross-repo ghost. Nothing
    raises — the whole By-Trail suite would simply assert against ghosts and
    pass vacuously. This pins the resolution for a parent AND a child ref, and
    the negative control below proves the assertion discriminates.
    """

    @staticmethod
    def _resolving_doc():
        refs = ["aitasks#9000", "aitasks#9000_1"]   # parent + child
        return {
            "title": "Resolving trail", "trail_id": "trail-resolve",
            "narrative": {"problem_statement": "p",
                          "recommendation_summary": "r"},
            "waves": [{
                "wave_id": "w1", "ordinal": 1, "title": "Wave 1", "purpose": "p",
                "entries": [{
                    "entry_id": f"e{i}", "task": ref, "topic": ref,
                    "position": i + 1, "classification": "core",
                    "confidence": "high", "rationale": "r",
                    "snapshot": {"status": "Ready"},
                } for i, ref in enumerate(refs)],
            }],
        }

    async def _counts(self, ab, pilot, app):
        await self._enter_synthetic_bytrail(app, pilot, self._resolving_doc(),
                                            handle="art:trail-resolve")
        return (len(app.query(ab.TrailTaskCard)),
                len(app.query(ab.TrailGhostCard)))

    def test_parent_and_child_refs_render_as_real_cards(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                self.assertEqual(ab.load_local_project_name(ab.TASKS_DIR), "aitasks")
                real, ghosts = await self._counts(ab, pilot, app)
                self.assertEqual((real, ghosts), (2, 0),
                                 "both the parent and the child trail ref must "
                                 "resolve to live TrailTaskCards")

        self._run(go())

    def test_without_project_config_the_same_refs_become_ghosts(self):
        """Negative control: proves the assertion above is not vacuous."""
        _tree, ab = bf.enter_fixture_tree(
            self.addCleanup, tag="noproject", project_name=None)

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                self.assertEqual(ab.load_local_project_name(ab.TASKS_DIR), "")
                real, ghosts = await self._counts(ab, pilot, app)
                self.assertEqual((real, ghosts), (0, 2),
                                 "without project_config.yaml every ref must "
                                 "degrade to a cross-repo ghost")

        self._run(go())


class FixtureCwdDependencyTests(ByTrailTestBase):
    """t1354_1: pin which cwd-relative helpers a By-Trail boot actually spawns.

    Under `cwd=<fixture tree>` every `./.aitask-scripts/...` helper is absent,
    and each call site swallows `FileNotFoundError`. That silence is the hazard:
    a future change that routes this path through a new helper would degrade
    invisibly and a test could pass through the fallback instead of the branch
    it names. Pinning the spawn set turns that into a visible failure here.
    """

    @staticmethod
    def _names(spawns) -> set[str]:
        return {Path(argv[0]).name for argv in spawns}

    def _assert_git_probe_only(self, spawns, phase: str):
        for argv in spawns:
            if Path(argv[0]).name != "git":
                continue
            # Branch mode routes through `git -C .aitask-data`, which is exactly
            # the production topology the fixture reproduces.
            self.assertIn("status", argv, f"unexpected git use in {phase}: {argv}")
            self.assertIn("--porcelain", argv, f"unexpected git use in {phase}: {argv}")

    def test_boot_and_bytrail_phases_spawn_only_expected_helpers(self):
        """Both phases are pinned, and the boot set is asserted before it is reset.

        `KanbanApp.on_mount` calls `refresh_board(refresh_locks=True)` during the
        very first `pilot.pause()`, so anything the boot shells out to is already
        spent by the time the By-Trail phase starts. Clearing the spy before
        asserting would leave the boot path — the one every test in this file
        runs — completely unguarded.
        """
        ab = self.ab
        boot: list[list[str]] = []
        later: list[list[str]] = []
        phase = {"sink": boot}
        real_run = subprocess.run

        def spy(argv, **kwargs):
            try:
                phase["sink"].append([str(a) for a in argv])
            except TypeError:                      # shell=True string form
                phase["sink"].append([str(argv)])
            return real_run(argv, **kwargs)

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()

                # --- boot phase, asserted BEFORE the sink is switched ---
                self.assertEqual(
                    self._names(boot), {"git", "aitask_lock.sh"},
                    f"unexpected cwd-relative helper spawned during boot: {boot}")
                self._assert_git_probe_only(boot, "boot")
                # `./.aitask-scripts/aitask_lock.sh` does NOT exist under the
                # fixture cwd. It is *meant* to degrade here — the harness
                # deliberately does not symlink .aitask-scripts into the tree,
                # because re-enabling that subprocess costs ~0.43s per boot. Pin
                # the consequence, so a test that ever needs real lock state
                # fails loudly instead of quietly asserting against an empty map.
                self.assertEqual(app.manager.lock_map, {},
                                 "the absent lock helper must degrade to an "
                                 "empty lock map, not raise or half-populate")

                phase["sink"] = later
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                app.action_trail_refresh_local()
                await pilot.pause()

        with patch("subprocess.run", side_effect=spy):
            self._run(go())

        # --- By-Trail entry + local refresh: the git probe and nothing else ---
        self.assertEqual(
            self._names(later), {"git"},
            f"unexpected cwd-relative helper spawned after boot: {later}")
        self._assert_git_probe_only(later, "bytrail+local-refresh")


class TrailDiscoveryFreshnessTests(unittest.TestCase):
    """t1365: discovery reads task frontmatter from DISK.

    The bug: `_iter_trail_frontmatter_records` took active tasks from
    `TaskManager.task_datas`, a board-STARTUP snapshot, so a trail whose owning
    task gained its `artifacts:` frontmatter while the board was running was
    invisible until a restart. Archived owners were already read from disk;
    only the active half was stale.

    Its own per-test tree (not the class-level fixture): every case MUTATES
    task files mid-run. It goes through `board_fixture` rather than patching
    `TASKS_DIR` because `TaskManager.__init__` resolves `METADATA_FILE` at
    import time — a bare `TASKS_DIR` patch would read and *write* the live
    repo's `aitasks/metadata/board_config.json`.
    """

    TASKS = (
        bf.FixtureTask(task_id="42", col="c0", idx=10, slug="alpha"),
        bf.FixtureTask(task_id="43", col="c0", idx=20, slug="beta"),
        bf.FixtureTask(task_id="42_1", col="c0", idx=30, slug="child"),
    )

    def setUp(self):
        self.tree, self.ab = bf.enter_fixture_tree(
            self.addCleanup, tasks_spec=self.TASKS, tag="trailfresh")
        self.tasks_dir = self.tree / "aitasks"

    # --- helpers ---------------------------------------------------------

    @staticmethod
    def _trail(handle: str, name: str = "Trail") -> dict:
        return {"handle": handle, "kind": "implementation_trail", "name": name}

    def _write_task(self, relpath: str, *, artifacts=None, status="Ready",
                    root=None):
        meta = {"priority": "medium", "effort": "low", "issue_type": "chore",
                "status": status}
        if artifacts is not None:
            meta["artifacts"] = artifacts
        meta["boardcol"] = "c0"
        meta["boardidx"] = 10
        path = (root or self.tasks_dir) / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            task_yaml.serialize_frontmatter(
                meta, "\n## Context\n\nbody\n",
                ["priority", "effort", "issue_type", "status"]),
            encoding="utf-8")
        return path

    @staticmethod
    def _owns(tasks, handle: str) -> list:
        """Tasks whose in-memory metadata carries `handle` — the exact
        expression the pre-fix discovery consumed, read off live objects."""
        return [t for t in tasks
                if any(isinstance(r, dict) and r.get("handle") == handle
                       for r in (t.metadata.get("artifacts") or []))]

    @staticmethod
    def _snapshot(manager) -> list:
        return (list(manager.task_datas.values())
                + list(manager.child_task_datas.values()))

    def _discover(self):
        """Run real discovery with only the blob subprocess stubbed.

        Patched on trail_discovery, not the board: discover_trails calls
        load_trail_blob through its OWN module namespace, so rebinding the
        board's re-export would leave the real subprocess running and the
        load_error assertions below would fail (t1647_1)."""
        with patch.object(self.ab.trail_discovery, "load_trail_blob",
                          lambda handle: ({"trail_id": handle}, "", [])):
            return self.ab.discover_trails()

    # --- the acceptance case ---------------------------------------------

    def test_discovery_sees_frontmatter_written_after_the_manager_was_built(self):
        """The reported symptom, at the discovery layer."""
        ab = self.ab
        # Built BEFORE the mutation: this real object IS the pre-fix source.
        manager = ab.make_task_manager()

        self._write_task("t43_beta.md", artifacts=[self._trail("art:trail-x")])

        infos, unreadable = self._discover()

        self.assertEqual(unreadable, [])
        found = [i for i in infos if i.handle == "art:trail-x"]
        self.assertEqual(len(found), 1, [i.handle for i in infos])
        # A missing ARTIFACT_SCRIPT would still yield a record carrying the
        # handle, only with load_error set — that must not fake the pass.
        self.assertEqual(found[0].load_error, "")
        self.assertEqual(found[0].owner_id, "43")
        self.assertFalse(found[0].owner_archived)

        # Negative control: the manager snapshot still knows nothing about it,
        # so the handle provably did not come from there.
        self.assertEqual(self._owns(self._snapshot(manager), "art:trail-x"), [],
                         "manager snapshot already carried the handle — this "
                         "test cannot discriminate")

        # Recovery control: kills the vacuous pass where the frontmatter was
        # written wrong and NOBODY could have seen it.
        manager.load_tasks()
        self.assertTrue(self._owns(self._snapshot(manager), "art:trail-x"))

    def test_child_and_archived_owners_are_discovered(self):
        """The `t*/t*_*.md` glob, and the merged active/archived emit block."""
        self._write_task("t42/t42_1_child.md",
                         artifacts=[self._trail("art:trail-kid")])
        self._write_task("t9100_old.md",
                         artifacts=[self._trail("art:trail-old")],
                         root=self.tasks_dir / "archived")

        infos, unreadable = self._discover()

        self.assertEqual(unreadable, [])
        by_handle = {i.handle: i for i in infos}
        self.assertIn("art:trail-kid", by_handle)
        self.assertEqual(by_handle["art:trail-kid"].owner_id, "42_1")
        self.assertFalse(by_handle["art:trail-kid"].owner_archived)
        self.assertIn("art:trail-old", by_handle)
        self.assertEqual(by_handle["art:trail-old"].owner_id, "9100")
        self.assertTrue(by_handle["art:trail-old"].owner_archived)

    # --- torn reads ------------------------------------------------------

    def test_malformed_frontmatter_skips_only_that_file(self):
        """`parse_frontmatter` RAISES on malformed YAML and the consumer is a
        thread worker with exit_on_error=True — an escaped exception would kill
        the board rather than lose one file."""
        self._write_task("t42_alpha.md", artifacts=[self._trail("art:trail-a")])
        self._write_task("t43_beta.md", artifacts=[self._trail("art:trail-b")])
        (self.tasks_dir / "t44_broken.md").write_text(
            "---\npriority: medium\nartifacts: [{handle: art:trail-torn\n"
            "---\n\nbody\n", encoding="utf-8")

        infos, unreadable = self._discover()   # must not raise

        self.assertEqual(unreadable, ["t44_broken.md"])
        self.assertEqual(sorted(i.handle for i in infos),
                         ["art:trail-a", "art:trail-b"])

    def test_truncated_rewrite_windows_are_reported_not_silently_dropped(self):
        """`open(path, "w")` truncates BEFORE writing, so the likeliest instant
        to catch a task file in is empty or cut at the delimiter — and
        `parse_frontmatter` returns None for both rather than raising. Reported
        as unreadable, or a torn read announces "no trails"."""
        self._write_task("t42_alpha.md", artifacts=[self._trail("art:trail-a")])
        # Truncated to zero bytes — the first instant of every rewrite.
        (self.tasks_dir / "t45_empty.md").write_text("", encoding="utf-8")
        # Opening delimiter written, closing one not yet.
        (self.tasks_dir / "t46_partial.md").write_text(
            "---\npriority: medium\nstatus: Ready\n", encoding="utf-8")

        infos, unreadable = self._discover()

        self.assertEqual(sorted(unreadable), ["t45_empty.md", "t46_partial.md"])
        self.assertEqual([i.handle for i in infos], ["art:trail-a"])

    def test_a_non_task_document_is_not_reported_as_unreadable(self):
        """Discrimination for the case above: without the task-named qualifier
        an ordinary document under the task dir would warn on every scan."""
        self._write_task("t42_alpha.md", artifacts=[self._trail("art:trail-a")])
        (self.tasks_dir / "README.md").write_text(
            "# Notes\n\nNo frontmatter here.\n", encoding="utf-8")
        (self.tasks_dir / "t_unparseable.md").write_text(
            "# Not a task id\n", encoding="utf-8")

        infos, unreadable = self._discover()

        self.assertEqual(unreadable, [])
        self.assertEqual([i.handle for i in infos], ["art:trail-a"])

    def test_unreadable_file_skips_only_that_file(self):
        if os.geteuid() == 0:
            self.skipTest("root bypasses the permission bit")
        self._write_task("t42_alpha.md", artifacts=[self._trail("art:trail-a")])
        bad = self._write_task("t43_beta.md",
                               artifacts=[self._trail("art:trail-b")])
        bad.chmod(0o000)
        self.addCleanup(bad.chmod, 0o644)

        infos, unreadable = self._discover()

        self.assertEqual(unreadable, ["t43_beta.md"])
        self.assertEqual([i.handle for i in infos], ["art:trail-a"])


class TrailDiscoveryErrorReportingTests(ByTrailTestBase):
    """t1365: an unreadable file must not masquerade as "no trails"."""

    @staticmethod
    def _warnings(app, records):
        original = app.notify

        def spy(message, **kwargs):
            records.append((message, kwargs.get("severity")))
            return original(message, **kwargs)

        return spy

    def _info(self, handle="art:trail-stale"):
        return self.ab.TrailInfo(handle=handle, owner_id="1", owner_archived=False,
                                 owner_folded=False, name="Stale")

    async def _settle(self, app, pilot, tries=20):
        for _ in range(tries):
            if app._trail_infos is not None:
                return
            await asyncio.sleep(0.05)
            await pilot.pause()

    def test_clean_empty_scan_stays_authoritative(self):
        """Control for the two tests below: with nothing unreadable, an empty
        result IS the answer and keeps its definitive hint."""
        ab = self.ab
        notes = []

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                app.notify = self._warnings(app, notes)
                with patch.object(ab.board_trail_screen, "discover_trails",
                                  lambda: ([], [])):
                    app._set_base_filter("bytrail")
                    await pilot.pause()
                    await self._settle(app, pilot)
                self.assertEqual(app._trail_infos, [])
                rows = "\n".join(self._screen_rows(app))
                self.assertIn("No implementation trails found", rows)
                self.assertFalse([m for m, sev in notes if sev == "warning"],
                                 notes)

        self._run(go())

    def test_errored_empty_scan_is_not_authoritative(self):
        ab = self.ab
        notes = []

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                with patch.object(ab.board_trail_screen, "discover_trails",
                                  lambda: ([], [])):
                    app._set_base_filter("bytrail")
                    await pilot.pause()
                    await self._settle(app, pilot)
                app.notify = self._warnings(app, notes)

                app._on_trail_discovery(app._trail_gen, [], ["t44_broken.md"],
                                        None)
                await pilot.pause()
                await pilot.pause()

                self.assertIsNone(app._trail_infos,
                                  "an errored scan must leave the cache unset "
                                  "so the next open re-scans")
                warned = [m for m, sev in notes if sev == "warning"]
                self.assertTrue(warned, notes)
                self.assertIn("t44_broken.md", warned[0])
                rows = "\n".join(self._screen_rows(app))
                self.assertNotIn("No implementation trails found", rows)
                self.assertIn("No trail selected", rows)

        self._run(go())

    def test_errored_empty_scan_drops_previously_cached_handles(self):
        """The case that separates `_trail_infos = None` from a bare `return`:
        `_open_trail_select` does not clear the cache before a rescan, so a
        retryable read failure would otherwise leave stale handles live."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                with patch.object(ab.board_trail_screen, "discover_trails",
                                  lambda: ([], [])):
                    app._set_base_filter("bytrail")
                    await pilot.pause()
                    await self._settle(app, pilot)

                # A prior successful scan's result.
                app._trail_infos = [self._info()]
                app.notify = lambda *a, **k: None

                app._on_trail_discovery(app._trail_gen, [], ["t44_broken.md"],
                                        None)
                await pilot.pause()

                self.assertIsNone(app._trail_infos)

        self._run(go())


class TrailSelectorLifecycleTests(unittest.TestCase):
    """t1365: view re-entry rescans; cancelling the selector disturbs nothing;
    activating a trail refreshes the projection."""

    TASKS = (
        bf.FixtureTask(task_id="42", col="c0", idx=10, slug="alpha"),
    )

    def setUp(self):
        self.tree, self.ab = bf.enter_fixture_tree(
            self.addCleanup, tasks_spec=self.TASKS, tag="traillife")
        self.tasks_dir = self.tree / "aitasks"

    def _doc(self, task_ref="aitasks#42", trail_id="trail-life"):
        return {
            "title": "Life trail", "trail_id": trail_id,
            "narrative": {"problem_statement": "p",
                          "recommendation_summary": "r"},
            "waves": [{
                "wave_id": "w1", "ordinal": 1, "title": "Wave 1",
                "purpose": "p", "entries": [{
                    "entry_id": "e1", "task": task_ref, "topic": task_ref,
                    "position": 1, "classification": "core",
                    "confidence": "high", "rationale": "r",
                    "snapshot": {"status": "Ready"},
                }],
            }],
        }

    def _info(self, handle, doc=None):
        return self.ab.TrailInfo(handle=handle, owner_id="42",
                                 owner_archived=False, owner_folded=False,
                                 name="Life", doc=doc or self._doc())

    def test_reentering_the_view_invalidates_the_discovery_cache(self):
        """The t1365 symptom reached WITHOUT pressing `s`: open the selector,
        cancel, leave and come back — the auto-open passes rescan=False."""
        ab = self.ab
        calls = []

        def fake_discover():
            calls.append(1)
            return [self._info("art:trail-fresh")], []

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                app._start_trail_drift = lambda: None
                with patch.object(ab.board_trail_screen, "discover_trails",
                                  fake_discover):
                    app._set_base_filter("bytrail")
                    await pilot.pause()
                    await pilot.pause()
                    for _ in range(20):
                        if calls:
                            break
                        await asyncio.sleep(0.05)
                        await pilot.pause()
                    self.assertEqual(len(calls), 1)
                    # Cancel the selector, then leave and re-enter.
                    if isinstance(app.screen, ab.TrailSelectScreen):
                        app.screen.dismiss(None)
                        await pilot.pause()
                    app._trail_infos = [self._info("art:trail-stale")]
                    app._set_base_filter("all")
                    await pilot.pause()
                    app._set_base_filter("bytrail")
                    await pilot.pause()
                    await pilot.pause()
                    for _ in range(20):
                        if len(calls) > 1:
                            break
                        await asyncio.sleep(0.05)
                        await pilot.pause()

                self.assertEqual(len(calls), 2,
                                 "re-entry served the stale cache instead of "
                                 "re-scanning")
                self.assertEqual([i.handle for i in (app._trail_infos or [])],
                                 ["art:trail-fresh"])

        asyncio.run(go())

    def test_cancelling_the_selector_leaves_the_board_untouched(self):
        """Pins why manager.load_tasks() lives in _activate_trail and NOT in
        the discovery callback: replacing Task objects while the modal is open
        would strand the rendered cards, and `_focused_card()` is empty behind
        a modal so no refocus target could be recovered."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                app.active_trail_handle = "art:trail-life"
                app._trail_doc = self._doc()
                app._trail_error = ""
                app._start_trail_drift = lambda: None
                app._set_base_filter("bytrail")
                await pilot.pause()
                await pilot.pause()

                card = next(iter(app.query(ab.TrailTaskCard)), None)
                self.assertIsNotNone(card, "no trail member card rendered")
                card.focus()
                await pilot.pause()
                before = app.manager.task_datas["t42_alpha.md"]

                with patch.object(ab.board_trail_screen, "discover_trails",
                                  lambda: ([self._info("art:trail-life")], [])):
                    await pilot.press("s")
                    await pilot.pause()
                    for _ in range(20):
                        if isinstance(app.screen, ab.TrailSelectScreen):
                            break
                        await asyncio.sleep(0.05)
                        await pilot.pause()
                    self.assertIsInstance(app.screen, ab.TrailSelectScreen)
                    app.screen.dismiss(None)
                    await pilot.pause()
                    await pilot.pause()

                self.assertIs(app.manager.task_datas["t42_alpha.md"], before,
                              "cancelling a scan reloaded the manager and "
                              "replaced the Task objects the cards hold")
                self.assertIs(app.focused, card,
                              "cancelling the selector dropped card focus")

        asyncio.run(go())

    def test_activating_a_trail_refreshes_the_projection(self):
        """Listing the trail is not enough: its members are created after the
        board started too, so without the reload they render as ghosts."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                app._start_trail_drift = lambda: None
                with patch.object(ab.board_trail_screen, "discover_trails",
                                  lambda: ([], [])):
                    app._set_base_filter("bytrail")
                    await pilot.pause()
                    await pilot.pause()

                # A member that did not exist when the manager was built.
                (self.tasks_dir / "t77_late.md").write_text(
                    "---\npriority: medium\neffort: low\nissue_type: chore\n"
                    "status: Ready\nboardcol: c0\nboardidx: 10\n---\n\nbody\n",
                    encoding="utf-8")
                self.assertNotIn("t77_late.md", app.manager.task_datas)

                info = self._info("art:trail-late",
                                  doc=self._doc(task_ref="aitasks#77"))
                app._trail_infos = [info]
                app._activate_trail("art:trail-late")
                await pilot.pause()
                await pilot.pause()

                self.assertIn("t77_late.md", app.manager.task_datas)
                self.assertEqual(len(list(app.query(ab.TrailTaskCard))), 1,
                                 "member rendered as a ghost — the projection "
                                 "still used the startup snapshot")
                self.assertEqual(len(list(app.query(ab.TrailGhostCard))), 0)

        asyncio.run(go())


class TrailDiscoveryPilotTests(unittest.TestCase):
    """t1365 AC1 is a RUNNING-board claim — drive the real key."""

    TASKS = (
        bf.FixtureTask(task_id="42", col="c0", idx=10, slug="alpha"),
        bf.FixtureTask(task_id="43", col="c0", idx=20, slug="beta"),
    )

    def setUp(self):
        self.tree, self.ab = bf.enter_fixture_tree(
            self.addCleanup, tasks_spec=self.TASKS, tag="trailpilot")
        self.tasks_dir = self.tree / "aitasks"

    def test_s_lists_a_trail_created_while_the_board_was_running(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                app._start_trail_drift = lambda: None
                # Enter the view with nothing to find — the state the user is
                # in when the trail gets created elsewhere.
                with patch.object(ab.board_trail_screen, "discover_trails",
                                  lambda: ([], [])):
                    app._set_base_filter("bytrail")
                    await pilot.pause()
                    for _ in range(20):
                        if app._trail_infos is not None:
                            break
                        await asyncio.sleep(0.05)
                        await pilot.pause()
                    self.assertEqual(app._trail_infos, [])

                # /aitask-trail patches the owning task's frontmatter on disk.
                (self.tasks_dir / "t43_beta.md").write_text(
                    "---\npriority: medium\neffort: low\nissue_type: chore\n"
                    "status: Ready\n"
                    "artifacts: [{handle: 'art:trail-live', "
                    "kind: implementation_trail, name: Live}]\n"
                    "boardcol: c0\nboardidx: 20\n---\n\nbody\n",
                    encoding="utf-8")

                # Real discovery this time; only the blob subprocess is stubbed.
                # Patched on trail_discovery, not the board — discover_trails
                # resolves load_trail_blob in its own namespace (t1647_1).
                with patch.object(ab.trail_discovery, "load_trail_blob",
                                  lambda h: ({"trail_id": h}, "", [])):
                    await pilot.press("s")
                    await pilot.pause()
                    for _ in range(40):
                        if isinstance(app.screen, ab.TrailSelectScreen):
                            break
                        await asyncio.sleep(0.05)
                        await pilot.pause()

                    self.assertIsInstance(app.screen, ab.TrailSelectScreen)
                    self.assertIn("art:trail-live",
                                  [i.handle for i in app.screen.infos])
                    # Control: the listing came from the disk read, not from
                    # something having reloaded the manager behind our back.
                    self.assertIsNone(
                        app.manager.task_datas["t43_beta.md"]
                        .metadata.get("artifacts"))

        asyncio.run(go())


class ComposeLayoutCharacterizationTests(ByTrailTestBase):
    """t1505_1 pre-phase: pin the composited BOTTOM of the By-Trail screen.

    Characterization, written and confirmed green against the board *before*
    the summary pane was added, so that mounting a new flow child into
    ``KanbanApp.compose`` fails loudly here rather than silently.

    The failure being guarded is t1278's, recorded in the board's own CSS at
    ``aitask_board.py`` (#filter_area): Textual places two same-edge docked
    siblings at the SAME offset, so one paints over the other while BOTH still
    report ``display=True``, ``visible=True`` and a correct region. Textual's
    ``Footer`` sets ``dock: bottom`` and ``MultiRowFooter`` overrides only
    ``layout``/``height`` — it never unsets the dock — so a summary pane that
    docked bottom too would land on the footer and erase it. No
    ``display``/``visible``/``region`` assertion can see that; only the
    composited frame can, which is why every assertion here goes through
    ``_screen_rows``.
    """

    def _bytrail_frame(self, size):
        """Boot the board into By-Trail at `size`; return (rows, board, footer)."""
        ab = self.ab
        captured = {}

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=size) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(
                    app, pilot, copy.deepcopy(_load_fixture()))
                captured["rows"] = self._screen_rows(app)
                captured["board"] = app.query_one("#board_container").region
                captured["footer"] = app.query_one(ab.MultiRowFooter).region

        self._run(go())
        return captured["rows"], captured["board"], captured["footer"]

    def test_footer_rows_are_composited_in_bytrail(self):
        """The footer's own rows carry its key labels on the real frame.

        This is the assertion a docked sibling breaks: the footer would still
        report a correct region while rendering nothing to those rows.
        """
        rows, _board, footer = self._bytrail_frame((120, 20))

        self.assertGreater(footer.height, 0, "footer collapsed to zero height")
        self.assertLessEqual(footer.bottom, len(rows),
                             "footer region falls outside the frame")

        footer_text = " ".join(rows[footer.y:footer.bottom])
        self.assertNotEqual(
            footer_text.strip(), "",
            f"footer rows composited blank — painted over? {rows[footer.y:footer.bottom]!r}")
        # A real binding label, not just "some ink": proves these rows belong
        # to the footer rather than to whatever overlapped it.
        self.assertIn("Quit", footer_text,
                      f"footer key labels missing from the frame: {footer_text!r}")

    def test_board_container_does_not_overlap_the_footer(self):
        """The lanes stop above the footer — the two never share a row."""
        rows, board, footer = self._bytrail_frame((120, 20))

        self.assertEqual((board.x, board.y), (0, 4),
                         "lanes moved: something took height from the board")
        self.assertLessEqual(
            board.bottom, footer.y,
            f"board container overlaps the footer: board={board} footer={footer}")
        self.assertLessEqual(footer.bottom, len(rows))

    def test_footer_survives_a_narrow_terminal(self):
        """Same guarantee at a width where the footer must reflow to survive."""
        rows, board, footer = self._bytrail_frame((80, 24))

        footer_text = " ".join(rows[footer.y:footer.bottom])
        self.assertNotEqual(footer_text.strip(), "",
                            "footer composited blank at 80 columns")
        self.assertLessEqual(board.bottom, footer.y)


class TrailSummaryResolverTests(ByTrailTestBase):
    """t1505_1: the pure resolver behind the By-Trail summary pane."""

    def test_overview_is_preferred_over_recommendation_summary(self):
        self.assertEqual(
            self.ab.trail_summary_text(
                {"narrative": {"overview": "the overview",
                               "recommendation_summary": "the fallback"}}),
            "the overview")

    def test_falls_back_to_recommendation_summary(self):
        """`overview` is optional (t1505_3 added it without making it
        required), so a trail that omits it must still show something."""
        self.assertEqual(
            self.ab.trail_summary_text(
                {"narrative": {"recommendation_summary": "the fallback"}}),
            "the fallback")

    def test_surrounding_whitespace_is_not_significant(self):
        """The schema calls `overview` advisory prose whose *content* is
        displayed, not a verbatim byte string (t1505_3). The resolver strips,
        so pin that rather than leaving the contract as prose."""
        self.assertEqual(
            self.ab.trail_summary_text(
                {"narrative": {"overview": "  padded  "}}),
            "padded")

    def test_blank_overview_falls_through_rather_than_winning(self):
        """Whitespace-only is empty at EVERY level — a doc carrying a blank
        `overview` must still show its recommendation_summary, not nothing.

        t1505_3's `pattern: "\\S"` now rejects such a document at the schema
        boundary, so this is defence-in-depth: the resolver is also fed
        unvalidated dicts in tests and by any future caller."""
        self.assertEqual(
            self.ab.trail_summary_text(
                {"narrative": {"overview": "   \n  ",
                               "recommendation_summary": "the fallback"}}),
            "the fallback")

    def test_empty_when_neither_field_carries_text(self):
        for doc in ({}, {"narrative": {}},
                    {"narrative": {"recommendation_summary": "  "}},
                    {"narrative": None}, None,
                    {"narrative": {"recommendation_summary": 123}}):
            with self.subTest(doc=doc):
                self.assertEqual(self.ab.trail_summary_text(doc), "")

    def test_result_is_stripped(self):
        self.assertEqual(
            self.ab.trail_summary_text(
                {"narrative": {"recommendation_summary": "  padded  "}}),
            "padded")


class TrailSummaryPaneTests(ByTrailTestBase):
    """t1505_1: the By-Trail summary pane on the composited frame."""

    SUMMARY_A = "ALPHAMARK first trail summary prose."
    SUMMARY_B = "BETAMARK second trail summary prose."

    @staticmethod
    def _doc(summary: str, *, field: str = "recommendation_summary",
             title: str = "T", hints: dict | None = None) -> dict:
        doc = copy.deepcopy(_load_fixture())
        doc["title"] = title
        doc["narrative"]["recommendation_summary"] = "unused fallback"
        doc["narrative"].pop("overview", None)
        doc["narrative"][field] = summary
        if hints is not None:
            doc["rendering_hints"] = hints
        return doc

    def _pane_rows(self, app, rows) -> str:
        region = app.query_one("#trail_summary").region
        return " ".join(rows[region.y:region.bottom])

    def test_pane_is_visible_in_bytrail_and_shows_the_summary(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(120, 24)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(
                    app, pilot, self._doc(self.SUMMARY_A))
                self.assertTrue(app.query_one("#trail_summary").display)
                self.assertIn("ALPHAMARK",
                              self._pane_rows(app, self._screen_rows(app)))

        self._run(go())

    def test_pane_does_not_overlap_the_footer(self):
        """The docked-sibling guard, on the surface that actually loses.

        Confirmed falsifiable: adding `dock: bottom` to #trail_summary makes
        this fail. Note WHICH widget is the victim — the footer is docked and
        wins the paint, so a docked pane does not eat the footer, it silently
        loses its own last rows to it while still reporting a correct region
        and display=True (t1278). Asserting only that the footer survives
        therefore passes under the very fault this guards.
        """
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(120, 20)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(
                    app, pilot, self._doc(self.SUMMARY_A))
                pane = app.query_one("#trail_summary").region
                footer = app.query_one(ab.MultiRowFooter).region
                self.assertLessEqual(
                    pane.bottom, footer.y,
                    f"summary pane overlaps the footer: pane={pane} "
                    f"footer={footer} — is it docked?")
                # Render-level half: no footer key label may appear on a row
                # the pane owns.
                self.assertNotIn(
                    "Quit", self._pane_rows(app, self._screen_rows(app)),
                    "footer keys composited inside the pane's own rows")

        self._run(go())

    def test_pane_is_absent_outside_bytrail_and_restores_board_height(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(120, 24)) as pilot:
                await pilot.pause()
                tall = app.query_one("#board_container").region.height
                await self._enter_synthetic_bytrail(
                    app, pilot, self._doc(self.SUMMARY_A))
                self.assertTrue(app.query_one("#trail_summary").display)
                shrunk = app.query_one("#board_container").region.height
                self.assertLess(shrunk, tall, "pane took no height from lanes")

                for view in ("all", "bytopic"):
                    app._set_base_filter(view)
                    await pilot.pause()
                    await pilot.pause()
                    self.assertFalse(
                        app.query_one("#trail_summary").display,
                        f"pane still displayed in the {view} view")
                    self.assertNotIn(
                        "ALPHAMARK",
                        "\n".join(self._screen_rows(app)),
                        f"summary text still composited in the {view} view")

                # Back to the view the baseline was measured in — the other
                # views carry different filter-row chrome, so only `all` is a
                # like-for-like comparison.
                app._set_base_filter("all")
                await pilot.pause()
                await pilot.pause()
                self.assertEqual(
                    app.query_one("#board_container").region.height, tall,
                    "leaving By-Trail did not restore the full column height")

        self._run(go())

    def test_pane_hidden_when_the_trail_has_no_summary(self):
        """An empty summary hides the pane rather than mounting a blank frame."""
        ab = self.ab

        async def go():
            doc = copy.deepcopy(_load_fixture())
            doc["narrative"]["recommendation_summary"] = "   "
            doc["narrative"].pop("overview", None)
            app = ab.KanbanApp()
            async with app.run_test(size=(120, 24)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, doc)
                self.assertFalse(app.query_one("#trail_summary").display)

        self._run(go())

    def test_bracketed_prose_is_rendered_literally_not_as_markup(self):
        """Trail prose is FREE-FORM: brackets in it are text, not Rich markup.

        Textual's Static defaults to markup=True, and its Content parser
        silently *deletes* an unrecognised tag — `[blocked]` and
        `[risk_mitigation]` (a real followup_kind in this repo) vanish from the
        rendered prose, losing content with no error anywhere. Rendering the
        body through a Text() instead is what keeps it literal.
        """
        ab = self.ab
        summary = ("MARKMARK [blocked] and [risk_mitigation] must survive "
                   "verbatim.")

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(140, 24)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(
                    app, pilot, self._doc(summary))
                pane_text = self._pane_rows(app, self._screen_rows(app))
                self.assertIn("MARKMARK", pane_text)
                self.assertIn("[blocked]", pane_text,
                              "bracketed text eaten as Rich markup")
                self.assertIn("[risk_mitigation]", pane_text,
                              "bracketed text eaten as Rich markup")

        self._run(go())

    def test_markup_like_prose_does_not_raise_on_trail_selection(self):
        """A bracketed URL raises MarkupError in Textual's Content parser.

        The pane body is written from `_refresh_trail_summary`, which
        `_refresh_subtitle` drives — so an unlucky artifact would take down the
        banner and the whole By-Trail refresh, not just the pane, at the moment
        the user selects that trail.
        """
        ab = self.ab
        summary = "See [link=https://example.dev]the docs[/link] for context."

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(140, 24)) as pilot:
                await pilot.pause()
                # Must not raise.
                await self._enter_synthetic_bytrail(
                    app, pilot, self._doc(summary))
                pane_text = self._pane_rows(app, self._screen_rows(app))
                self.assertIn("example.dev", pane_text)
                # The banner still refreshed — the exception did not escape
                # into _refresh_subtitle.
                self.assertIn("By-Trail", app.sub_title)

        self._run(go())

    def _mk_info(self, handle: str, doc: dict) -> object:
        return self.ab.TrailInfo(handle=handle, owner_id="9000",
                                 owner_archived=False, owner_folded=False,
                                 name=doc.get("title", ""), doc=doc)

    def test_switching_trails_replaces_the_summary(self):
        """A→B through `_activate_trail`, the `s` selection seam.

        The assertion that matters is that A's text is GONE: a pane that
        appended, or never repainted, still contains B's text and would pass a
        presence-only check.
        """
        ab = self.ab

        async def go():
            doc_a = self._doc(self.SUMMARY_A, title="Trail A")
            doc_b = self._doc(self.SUMMARY_B, title="Trail B")
            app = ab.KanbanApp()
            async with app.run_test(size=(120, 24)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, doc_a)
                self.assertIn("ALPHAMARK",
                              self._pane_rows(app, self._screen_rows(app)))

                app._trail_infos = [self._mk_info("art:trail-b", doc_b)]
                app._activate_trail("art:trail-b")
                await pilot.pause()
                await pilot.pause()

                pane_text = self._pane_rows(app, self._screen_rows(app))
                self.assertIn("BETAMARK", pane_text)
                self.assertNotIn("ALPHAMARK", pane_text,
                                 "pane still shows the previous trail")

        self._run(go())

    def test_reloading_the_trail_replaces_the_summary(self):
        """The other doc-rewrite seam: `_on_trail_reload` (the `d`/watch path)."""
        ab = self.ab

        async def go():
            doc_a = self._doc(self.SUMMARY_A)
            doc_b = self._doc(self.SUMMARY_B)
            app = ab.KanbanApp()
            async with app.run_test(size=(120, 24)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(
                    app, pilot, doc_a, handle="art:trail-test")
                app._on_trail_reload(app._trail_gen, "art:trail-test",
                                     doc_b, "", ["v2"])
                await pilot.pause()
                await pilot.pause()

                pane_text = self._pane_rows(app, self._screen_rows(app))
                self.assertIn("BETAMARK", pane_text)
                self.assertNotIn("ALPHAMARK", pane_text,
                                 "pane kept the pre-reload summary")

        self._run(go())

    def test_switch_observes_the_overview_preference_end_to_end(self):
        """A carries only recommendation_summary; B carries an overview."""
        ab = self.ab

        async def go():
            doc_a = self._doc(self.SUMMARY_A, title="Trail A")
            doc_b = self._doc(self.SUMMARY_B, field="overview", title="Trail B")
            app = ab.KanbanApp()
            async with app.run_test(size=(120, 24)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, doc_a)
                app._trail_infos = [self._mk_info("art:trail-b", doc_b)]
                app._activate_trail("art:trail-b")
                await pilot.pause()
                await pilot.pause()

                pane_text = self._pane_rows(app, self._screen_rows(app))
                self.assertIn("BETAMARK", pane_text)
                self.assertNotIn("unused fallback", pane_text,
                                 "fell back despite an overview being present")

        self._run(go())


class TrailSummaryExpandTests(ByTrailTestBase):
    """t1505_1: the `v` expand key, its gate and its action guard."""

    @staticmethod
    def _doc(summary="EXPANDMARK the whole summary prose."):
        doc = copy.deepcopy(_load_fixture())
        doc["narrative"]["recommendation_summary"] = summary
        doc["narrative"].pop("overview", None)
        return doc

    def test_v_opens_the_summary_modal_in_bytrail(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(120, 30)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, self._doc())
                app.action_focus_board()
                await pilot.pause()
                await pilot.press("v")
                await pilot.pause()
                self.assertIsInstance(app.screen, ab.TrailSummaryScreen)
                self.assertIn(
                    "EXPANDMARK",
                    self._dialog_text(app,
                                      app.screen.query_one("#trail_summary_dialog")))
                await pilot.press("escape")
                await pilot.pause()
                self.assertNotIsInstance(app.screen, ab.TrailSummaryScreen)

        self._run(go())

    def test_modal_shows_the_same_trail_as_the_pane_after_a_switch(self):
        """The modal is built from the resolver's single resolved value, so it
        cannot disagree with the pane about which trail is on screen."""
        ab = self.ab

        async def go():
            doc_b = self._doc("BETAMARK second trail prose.")
            app = ab.KanbanApp()
            async with app.run_test(size=(120, 30)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(
                    app, pilot, self._doc("ALPHAMARK first trail prose."))
                app._trail_infos = [ab.TrailInfo(
                    handle="art:trail-b", owner_id="9000", owner_archived=False,
                    owner_folded=False, name="B", doc=doc_b)]
                app._activate_trail("art:trail-b")
                await pilot.pause()

                app.action_trail_summary_expand()
                await pilot.pause()
                body = self._dialog_text(
                    app, app.screen.query_one("#trail_summary_dialog"))
                self.assertIn("BETAMARK", body)
                self.assertNotIn("ALPHAMARK", body)

        self._run(go())

    def test_modal_renders_bracketed_prose_literally(self):
        """The modal's half of the free-form-prose contract (see the pane test
        of the same name): brackets are content, not Rich markup."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(140, 30)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(
                    app, pilot,
                    self._doc("MARKMARK [blocked] stays verbatim here."))
                app.action_trail_summary_expand()
                await pilot.pause()
                body = self._dialog_text(
                    app, app.screen.query_one("#trail_summary_dialog"))
                self.assertIn("MARKMARK", body)
                self.assertIn("[blocked]", body,
                              "modal ate bracketed text as Rich markup")

        self._run(go())

    def test_v_is_gated_and_the_action_guards_itself_outside_bytrail(self):
        """Negative control, both halves.

        `check_action` hides the key; the ACTION must refuse independently,
        because it stays reachable via the command palette, a remap, or a race
        with a view switch — a binding gate is not an action guard.
        """
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(120, 30)) as pilot:
                await pilot.pause()
                # `all` view: not gated in, and the action is inert.
                self.assertIs(app.check_action("trail_summary_expand", None),
                              False)
                self.assertNotIn("trail_summary_expand",
                                 self._footer_actions(app))
                await pilot.press("v")
                await pilot.pause()
                self.assertNotIsInstance(app.screen, ab.TrailSummaryScreen)

                app.action_trail_summary_expand()
                await pilot.pause()
                self.assertNotIsInstance(
                    app.screen, ab.TrailSummaryScreen,
                    "action fired outside By-Trail despite the guard")

        self._run(go())

    def test_v_is_gated_out_when_the_trail_has_no_summary(self):
        ab = self.ab

        async def go():
            doc = self._doc("   ")
            app = ab.KanbanApp()
            async with app.run_test(size=(120, 30)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, doc)
                self.assertIs(app.check_action("trail_summary_expand", None),
                              False)
                app.action_trail_summary_expand()
                await pilot.pause()
                self.assertNotIsInstance(app.screen, ab.TrailSummaryScreen)

        self._run(go())


class TrailDepthLabelTests(ByTrailTestBase):
    """t1505_1 label_trail_depth: the banner's advisory depth marker."""

    @staticmethod
    def _doc(depth=None):
        doc = copy.deepcopy(_load_fixture())
        doc["title"] = "Depth trail"
        # The fixture carries a generated_at; these tests isolate the depth
        # note, and the depth/generation interaction is pinned in
        # TrailGeneratedBannerTests (t2112).
        doc.pop("generation", None)
        if depth is not None:
            doc["rendering_hints"] = {"depth": depth}
        else:
            doc.pop("rendering_hints", None)
        return doc

    def _banner(self, doc, size=(160, 30)):
        ab = self.ab
        captured = {}

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=size) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, doc)
                captured["sub"] = app.sub_title
                captured["row0"] = self._screen_rows(app)[0]

        self._run(go())
        return captured

    def test_lite_depth_is_labelled(self):
        got = self._banner(self._doc("lite"))
        self.assertIn("· lite", got["sub"])
        self.assertIn("· lite", got["row0"], "depth never reached the screen")

    def test_deep_depth_is_labelled(self):
        self.assertIn("· deep", self._banner(self._doc("deep"))["sub"])

    def test_absent_hint_renders_nothing_and_never_deep(self):
        """The load-bearing case: every trail written before t1505_4 has no
        hint, so defaulting to "deep" would state a falsehood about all of
        them. Assert the ABSENCE explicitly — "no crash" is not the claim."""
        sub = self._banner(self._doc(None))["sub"]
        self.assertNotIn("deep", sub)
        self.assertNotIn("lite", sub)
        self.assertNotIn(" · ", sub.replace(" · owner", ""))

    def test_unrecognised_depth_is_ignored_not_echoed(self):
        sub = self._banner(self._doc("gigantic-unknown-value"))["sub"]
        self.assertNotIn("gigantic-unknown-value", sub)

    def test_depth_is_dropped_before_the_freshness_marker(self):
        """Narrow-width shed order: depth goes, the volatile marker stays."""
        ab = self.ab
        captured = {}

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(60, 24)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot,
                                                    self._doc("lite"))
                app._trail_drift = ("STALE", [("stale_status", "aitasks#1", "d")])
                app._refresh_subtitle()
                await pilot.pause()
                captured["sub"] = app.sub_title

        self._run(go())
        self.assertIn("⚠ stale", captured["sub"],
                      "freshness marker lost — it must outlive the depth note")
        self.assertNotIn("· lite", captured["sub"],
                         "depth note survived past its budget")

    def test_banner_is_unchanged_when_no_hint_is_present(self):
        """No-regression control: with no depth hint the banner text must be
        byte-identical to what the pre-t1505_1 ladder produced, at every width.
        This is what proves the change cannot regress the trails that carry no
        hint — which today is all of them."""
        ab = self.ab
        for width in (160, 120, 100, 80, 60, 44):
            with self.subTest(width=width):
                captured = {}

                async def go():
                    app = ab.KanbanApp()
                    async with app.run_test(size=(width, 24)) as pilot:
                        await pilot.pause()
                        await self._enter_synthetic_bytrail(
                            app, pilot, self._doc(None))
                        app._trail_drift = ("STALE",
                                            [("stale_status", "aitasks#1", "d")])
                        # The reference: the exact ladder, called with no depth.
                        captured["ref"] = app._trail_banner(
                            "Depth trail", " (⚠ stale: 1)", "")
                        app._refresh_subtitle()
                        await pilot.pause()
                        captured["live"] = app.sub_title

                self._run(go())
                self.assertEqual(captured["live"], captured["ref"])


@contextlib.contextmanager
def _forced_local_tz(spec: str):
    """Run with the process-local zone set to POSIX ``spec`` ("UTC-3" is
    three hours EAST of UTC), restoring the previous zone afterwards."""
    try:
        with patch.dict(os.environ, {"TZ": spec}):
            time.tzset()
            yield
    finally:
        time.tzset()


class TrailGeneratedLabelTests(ByTrailTestBase):
    """t2112: the local-time label for ``generation.generated_at``.

    Pure helper, explicit zone and clock — no app boot."""

    UTC3 = timezone(timedelta(hours=3))
    NOW = datetime(2026, 10, 21, 12, 0, tzinfo=timezone.utc)

    def _label(self, value):
        return self.ab.trail_generated_label(value, tz=self.UTC3, now=self.NOW)

    def test_second_precision_converts_to_local_time(self):
        self.assertEqual(self._label("2026-07-10T14:00:00Z"), "07-10 17:00")

    def test_minute_precision_is_schema_valid_and_converts(self):
        self.assertEqual(self._label("2026-07-10T14:00Z"), "07-10 17:00")

    def test_conversion_rolls_the_date_over(self):
        self.assertEqual(self._label("2026-07-10T23:30Z"), "07-11 02:30")

    def test_other_year_shows_the_year_not_a_recent_looking_time(self):
        self.assertEqual(self._label("2025-07-10T14:00:00Z"), "2025-07-10")

    def test_now_uses_the_current_offset_not_the_generation_offset(self):
        """Summer generation, New Year's Eve now, system zone with DST: local
        now is 12-31 23:30 (+01:00), but in July's +02:00 it would be 2027 and
        flip a same-year trail to the dated form. POSIX rule string (Berlin's)
        so no tzdata is needed."""
        now = datetime(2026, 12, 31, 22, 30, tzinfo=timezone.utc)
        with _forced_local_tz("CET-1CEST,M3.5.0,M10.5.0/3"):
            got = self.ab.trail_generated_label("2026-07-10T14:00:00Z", now=now)
        self.assertEqual(got, "07-10 16:00")

    def test_conversion_overflow_renders_nothing(self):
        """Schema-valid, parses, and overflows only on conversion east of UTC
        — it must return "" rather than raise out of banner rendering."""
        self.assertEqual(self._label("9999-12-31T23:59:59Z"), "")

    def test_invalid_values_render_nothing(self):
        for value in (None, 42, "", "?", "2026-08-01",
                      "2026-07-10T14:00:00",          # naive
                      "2026-07-10T14:00:00+02:00",    # offset: not schema-valid
                      "2026-13-40T99:00:00Z",         # out of range
                      "2026-07-10T14:00:00Z\n",       # `$` would accept this
                      "[bold]x[/]", ["2026-07-10T14:00:00Z"]):
            with self.subTest(value=value):
                self.assertEqual(self._label(value), "")

    def test_pattern_is_the_schema_timestamp_pattern(self):
        """One grammar: the helper accepts exactly what the schema calls a
        timestamp, so a schema-valid value can never render nothing."""
        schema = json.loads(
            (REPO_ROOT / ".aitask-scripts" / "lib"
             / "implementation_trail.schema.json").read_text())
        self.assertEqual(self.ab._GENERATED_AT_RE.pattern,
                         schema["$defs"]["timestamp"]["pattern"])


class TrailGeneratedBannerTests(ByTrailTestBase):
    """t2112: the banner's generation-time note, in local time.

    Expected strings are written out literally — never produced by a second
    `_trail_banner` call (the weakness t1514 records for the depth-note test).
    The zone is forced to UTC+3 so the conversion is visible; the generation
    year tracks the clock so the same-year form is not a time bomb."""

    TITLE = "Gen trail"
    WITH_GEN = 'By-Trail: "Gen trail" · gen 07-10 17:00 (⚠ stale: 1)'
    PLAIN = 'By-Trail: "Gen trail" (⚠ stale: 1)'
    RUNG2 = 'By-Trail: "Gen tra…" (⚠ stale: 1)'
    RUNG3 = "By-Trail: (⚠ stale: 1)"
    RUNG4 = "⚠ stale: 1"

    def _doc(self, generated_at=..., depth=None):
        doc = copy.deepcopy(_load_fixture())
        doc["title"] = self.TITLE
        doc.pop("rendering_hints", None)
        if depth is not None:
            doc["rendering_hints"] = {"depth": depth}
        if generated_at is ...:
            generated_at = f"{datetime.now().year}-07-10T14:00:00Z"
        if generated_at is None:
            doc.pop("generation", None)
        else:
            doc["generation"] = {"generated_at": generated_at}
        return doc

    def _banners(self, doc, budgets, size=(160, 30)):
        """sub_title at each patched budget (0 = unbudgeted), plus the real
        wide-terminal sub_title and header row."""
        ab = self.ab
        got = {}

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=size) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, doc)
                app._trail_drift = ("STALE", [("stale_status", "aitasks#1", "d")])
                app._refresh_subtitle()
                await pilot.pause()
                got["live"] = str(app.sub_title)
                got["row0"] = self._screen_rows(app)[0]
                for budget in budgets:
                    with patch.object(app, "_banner_budget",
                                      return_value=budget):
                        app._refresh_subtitle()
                        got[budget] = str(app.sub_title)

        with _forced_local_tz("UTC-3"):
            self._run(go())
        return got

    def test_note_present_at_a_wide_terminal(self):
        got = self._banners(self._doc(), [0])
        self.assertEqual(got["live"], self.WITH_GEN)
        self.assertEqual(got[0], self.WITH_GEN)
        self.assertIn("gen 07-10 17:00", got["row0"],
                      "the note never reached the screen")

    def test_note_shed_before_every_rung_and_marker_kept(self):
        widths = {
            "with_gen": cell_len(self.WITH_GEN),
            "plain": cell_len(self.WITH_GEN) - 1,
            "rung2": cell_len(self.PLAIN) - 1,
            "rung3": cell_len(self.RUNG3),
            "rung4": cell_len(self.RUNG3) - 1,
        }
        got = self._banners(self._doc(), list(widths.values()))
        self.assertEqual(got[widths["with_gen"]], self.WITH_GEN)
        # Gen dropped whole; the title is still intact.
        self.assertEqual(got[widths["plain"]], self.PLAIN)
        self.assertEqual(got[widths["rung2"]], self.RUNG2)
        self.assertEqual(got[widths["rung3"]], self.RUNG3)
        self.assertEqual(got[widths["rung4"]], self.RUNG4)

    def test_generation_has_priority_over_depth(self):
        both = self.WITH_GEN + " · lite"
        depth_only = self.PLAIN + " · lite"
        budgets = [0, cell_len(self.WITH_GEN), cell_len(depth_only)]
        got = self._banners(self._doc(depth="lite"), budgets)
        self.assertEqual(got[0], both)
        # Room for gen but not gen + depth: gen kept, depth dropped.
        self.assertEqual(got[cell_len(self.WITH_GEN)], self.WITH_GEN)
        # Room for depth but not gen: depth alone, still additive.
        self.assertEqual(got[cell_len(depth_only)], depth_only)

    def test_absent_or_malformed_value_leaves_the_banner_unchanged(self):
        rung2 = cell_len(self.PLAIN) - 1
        for value in (None, "?", "2026-08-01", "2026-07-10T14:00:00+02:00"):
            with self.subTest(value=value):
                got = self._banners(self._doc(value), [0, rung2])
                self.assertEqual(got["live"], self.PLAIN)
                self.assertEqual(got[0], self.PLAIN)
                self.assertEqual(got[rung2], self.RUNG2)

    def test_reload_seam_shows_the_new_generation_time(self):
        """An agent refresh rewrites generated_at; the real reload path (the
        `d` key → worker → `_on_trail_reload`) must reach the banner with no
        extra wiring."""
        ab = self.ab
        year = datetime.now().year
        fresh = self._doc(f"{year}-08-01T09:30Z")
        got = {}

        def fake_load(handle):
            return (copy.deepcopy(fresh), "", ["v2"])

        def fake_drift(handle):
            return ("CURRENT", [])

        async def go():
            with patch.object(ab.board_trail_screen, "load_trail_blob",
                              fake_load), \
                    patch.object(ab.board_trail_screen, "run_trail_drift",
                                 fake_drift):
                app = ab.KanbanApp()
                async with app.run_test(size=(160, 30)) as pilot:
                    await pilot.pause()
                    app.active_trail_handle = "art:trail-test"
                    app._trail_infos = []
                    app._trail_doc = self._doc()
                    app._trail_error = ""
                    app._set_base_filter("bytrail")
                    await pilot.pause()
                    await app.workers.wait_for_complete()
                    await pilot.pause()
                    got["before"] = str(app.sub_title)
                    await pilot.press("d")
                    await pilot.pause()
                    await app.workers.wait_for_complete()
                    await pilot.pause()
                    await app.workers.wait_for_complete()
                    await pilot.pause()
                    got["after"] = str(app.sub_title)

        with _forced_local_tz("UTC-3"):
            self._run(go())
        self.assertEqual(got["before"], 'By-Trail: "Gen trail" · gen 07-10 17:00')
        self.assertEqual(got["after"], 'By-Trail: "Gen trail" · gen 08-01 12:30')

    def test_selection_modal_uses_the_same_local_label(self):
        ab = self.ab
        rows = {}
        year = datetime.now().year

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 30)) as pilot:
                await pilot.pause()
                good = self._mk_trail_info("art:good", "Good trail")
                good.doc["generation"] = {
                    "generated_at": f"{year}-07-10T14:00:00Z"}
                legacy = self._mk_trail_info("art:legacy", "Legacy trail")
                app.push_screen(ab.TrailSelectScreen([good, legacy], {}))
                await self._settle(pilot)
                # The label lives in the detail pane (t2173_2), which shows
                # the highlighted trail: read it for each in turn.
                rows["good"] = "\n".join(self._screen_rows(app))
                await pilot.press("down")
                await self._settle(pilot)
                rows["legacy"] = "\n".join(self._screen_rows(app))

        with _forced_local_tz("UTC-3"):
            self._run(go())
        self.assertIn("Generated  07-10 17:00", rows["good"])
        self.assertNotIn("T14:00:00Z", rows["good"])
        # Unparseable values keep the pre-t2112 raw rendering.
        self.assertIn("Generated  2026-08-01", rows["legacy"])


class TrailDetailSectionTests(ByTrailTestBase):
    """t1505_2: the detail modal's entry-first projection.

    `_sections()` needs no App — the screen is constructed directly and its
    `Text` asserted on, which is exact and costs no pilot boot. Before this
    task the modal rendered the WHOLE document on every card, and the file
    carried no assertion on its content at all.
    """

    # Fixture facts these tests lean on (gate_framework.json):
    #   obs-red-suite       affects aitasks#635_29 only, cites ev-red-suite
    #   obs-stale-premise   affects aitasks#635_29 only, cites ev-premise-check
    #   obs-skill-collision affects aitasks#635_30 only
    #   obs-missing-model-defaults  affects []  -> UNOWNED, shows on every card
    RED_SUITE = "The Python test suite is red"
    COLLISION = "Two UI children and one non-topic board feature"
    UNOWNED_OBS = "codeagent per-operation defaults config lacks entries"

    def _screen(self, task_ref, reasons=(), doc=None, show_all=False):
        doc = copy.deepcopy(doc if doc is not None else _load_fixture())
        entry = wave = None
        for candidate in doc.get("waves") or []:
            for item in candidate.get("entries") or []:
                if item.get("task") == task_ref:
                    entry, wave = item, candidate
        self.assertIsNotNone(entry, f"{task_ref} is not a fixture member")
        screen = self.ab.TrailDetailScreen(doc, list(reasons), entry=entry,
                                           wave=wave)
        screen.show_all = show_all
        return screen

    def _text(self, *args, **kwargs) -> str:
        return self._screen(*args, **kwargs)._sections().plain

    @staticmethod
    def _lite_doc() -> dict:
        """The t1505_4 lite shape: no observations, relations or exclusions,
        NO per-entry `evidence_refs`, and exactly one gatherer record."""
        return {
            "title": "Lite trail", "trail_id": "trail-lite",
            "narrative": {"problem_statement": "ps",
                          "recommendation_summary": "rs"},
            "waves": [{"wave_id": "w1", "ordinal": 1, "title": "W1",
                       "purpose": "p", "entries": [{
                           "entry_id": "e1", "task": "aitasks#42",
                           "topic": "aitasks#42", "position": 1,
                           "classification": "core", "confidence": "high",
                           "rationale": "r", "snapshot": {"status": "Ready"},
                       }]}],
            "evidence": [{"evidence_id": "ev-snapshot",
                          "source_type": "board_state",
                          "summary": "gatherer snapshot"}],
        }

    def test_entry_leads_the_projection(self):
        text = self._text("aitasks#635_29")
        entry_at = text.index("Entry aitasks#635_29")
        for later in ("Trail: ", "Observation: ", "Evidence"):
            with self.subTest(section=later):
                self.assertLess(entry_at, text.index(later))

    def test_only_observations_affecting_this_entry_are_shown(self):
        text = self._text("aitasks#635_29")
        self.assertIn(self.RED_SUITE, text)
        self.assertNotIn(self.COLLISION, text)
        self.assertIn("… 1 more observation not affecting this entry", text)

    def test_only_the_evidence_this_entry_needs_is_shown(self):
        text = self._text("aitasks#635_29")
        # Its own citation, plus what the displayed observations cite.
        for shown in ("ev-premise-check", "ev-red-suite", "ev-model-defaults"):
            with self.subTest(evidence=shown):
                self.assertIn(shown, text)
        for withheld in ("ev-dirty-worktree", "ev-dag-635-33", "ev-risk-gate",
                         "ev-shared-board-surface"):
            with self.subTest(evidence=withheld):
                self.assertNotIn(withheld, text)
        self.assertIn("… 4 more evidence records", text)

    def test_observation_evidence_is_not_orphaned_from_its_claim(self):
        """The provenance path, end to end: `obs-red-suite` affects this entry
        and cites `ev-red-suite`, which the ENTRY does not cite. Scoping
        evidence to `entry.evidence_refs` alone would render the claim and
        withhold its support — an unsupported claim in an evidence-backed
        artifact."""
        text = self._text("aitasks#635_29")
        self.assertIn(self.RED_SUITE, text)
        self.assertIn("ev-red-suite", text)
        self.assertIn("cited by obs-red-suite", text)
        # The entry's own citation carries no provenance suffix.
        own = next(ln for ln in text.splitlines()
                   if ln.startswith("• ev-premise-check"))
        self.assertNotIn(" — cited by", own)

    def test_unresolvable_evidence_ref_is_shown_not_dropped(self):
        doc = copy.deepcopy(_load_fixture())
        for wave in doc["waves"]:
            for entry in wave.get("entries") or []:
                if entry["task"] == "aitasks#635_29":
                    entry["evidence_refs"] = ["ev-premise-check", "ev-gone"]
        text = self._text("aitasks#635_29", doc=doc)
        self.assertIn("• ev-gone (unresolved)", text)

    def test_unresolvable_ref_of_ANOTHER_entry_is_counted_and_revealed(self):
        """An unresolved ref exists ONLY in a citation, never in `evidence`, so
        a withheld projection built from the records alone drops it from both
        the count and the reveal — content silently lost behind a key whose
        whole promise is "show everything". The focused entry's own unresolved
        ref (above) is rendered by a different path and cannot catch this."""
        doc = copy.deepcopy(_load_fixture())
        for wave in doc["waves"]:
            for entry in wave.get("entries") or []:
                if entry["task"] == "aitasks#635_33":
                    entry["evidence_refs"] = ["ev-dag-635-33",
                                              "ev-missing-other"]
        scoped = self._screen("aitasks#635_29", doc=doc)
        text = scoped._sections().plain
        self.assertNotIn("ev-missing-other", text)
        # Counted: 4 withheld records + the unresolved ref.
        self.assertIn("… 5 more evidence records", text)
        self.assertEqual(scoped._scope()["withheld"], 6)
        revealed = self._text("aitasks#635_29", doc=doc, show_all=True)
        self.assertIn("• ev-missing-other (unresolved)", revealed)

    def test_refs_are_compared_canonically_not_literally(self):
        """A trail may spell a member `aitasks#t42` while drift reasons and
        `affects` use `aitasks#42`. Raw string comparison drops the match
        silently, which is exactly what this test fails on."""
        doc = self._lite_doc()
        doc["waves"][0]["entries"][0]["task"] = "aitasks#t42"
        doc["observations"] = [{"observation_id": "obs-x", "kind": "risk",
                                "statement": "SPELLINGMARK statement",
                                "affects": ["aitasks#42"],
                                "evidence_refs": ["ev-snapshot"]}]
        text = self._text("aitasks#t42", doc=doc,
                          reasons=[("status_changed", "aitasks#42", "d")])
        self.assertIn("SPELLINGMARK statement", text)
        self.assertNotIn("[trail-level]", text,
                         "canonical match failed: the entry's own material "
                         "was misfiled as unowned")
        self.assertIn("• status_changed aitasks#42: d", text)

    def test_both_categories_of_unowned_drift_survive_scoping(self):
        """`trail_drift_by_ref` drops TWO kinds of unowned reason — the
        trail-level `-` ref AND a ref naming a task that is not a member. Both
        are globally relevant; filing either under "for other entries" would
        make it reachable from no card at all. A test covering only the `-`
        case passes while the non-member reason is silently withheld."""
        text = self._text("aitasks#635_29", reasons=[
            ("input_missing", "-", "board scan unavailable"),
            ("new_related_task", "aitasks#9999", "created after generation"),
            ("task_completed", "aitasks#1147", "archived"),
            ("status_changed", "aitasks#t635_29", "Ready -> Implementing"),
        ])
        self.assertIn("• input_missing: board scan unavailable  "
                      "[trail-level]", text)
        self.assertIn("• new_related_task aitasks#9999: created after "
                      "generation  [trail-level]", text)
        self.assertIn("• status_changed aitasks#t635_29: Ready -> "
                      "Implementing", text)
        # Owned by another member -> the only withheld drift.
        self.assertNotIn("task_completed", text)
        self.assertIn("… 1 more reason for other entries", text)

    def test_unowned_observation_shows_on_a_card_it_does_not_name(self):
        """`obs-missing-model-defaults` carries `affects: []` — no owning
        card. Withholding it would hide it on EVERY card."""
        for ref in ("aitasks#635_29", "aitasks#635_30"):
            with self.subTest(entry=ref):
                text = self._text(ref)
                self.assertIn(self.UNOWNED_OBS, text)
                self.assertIn("Observation: environment [trail-level]", text)

    def test_lite_trail_reads_as_complete_and_is_genuinely_unscoped(self):
        """After t1505_4 the common trail has no observations, no exclusions
        and one UNCITED evidence record (the lite writer omits per-entry
        `evidence_refs`). A cited-only ownership rule would withhold the
        document's only evidence and offer a reveal on a document with
        nothing to reveal."""
        screen = self._screen("aitasks#42", doc=self._lite_doc())
        text = screen._sections().plain
        self.assertNotIn("Observation", text)
        self.assertNotIn("Exclusions", text)
        self.assertIn("• ev-snapshot (board_state): gatherer snapshot — "
                      "trail-level (uncited)", text)
        self.assertIn("Trail totals: 0 observations · 0 exclusions · "
                      "1 evidence · 0 drift reasons", text)
        self.assertIn("Showing the full trail.", text)
        self.assertNotIn("more evidence record", text)
        self.assertNotIn("press a", text)
        # Assert the STATE, not just the wording: a wrong bucket assignment
        # would still be caught if the hint prose were ever reworded.
        self.assertEqual(screen._scope()["withheld"], 0)
        self.assertFalse(screen.check_action("toggle_all", ()))

    def test_uncited_and_withheld_evidence_are_independent_rules(self):
        """A single-record fixture cannot tell the two apart: one record cited
        by nobody must show, one cited only by another entry must not."""
        doc = self._lite_doc()
        doc["waves"][0]["entries"].append({
            "entry_id": "e2", "task": "aitasks#43", "topic": "aitasks#42",
            "position": 2, "classification": "core", "confidence": "high",
            "rationale": "r", "snapshot": {"status": "Ready"},
            "evidence_refs": ["ev-other"]})
        doc["evidence"].append({"evidence_id": "ev-other",
                                "source_type": "task_file",
                                "summary": "another entry's support"})
        screen = self._screen("aitasks#42", doc=doc)
        text = screen._sections().plain
        self.assertIn("ev-snapshot", text)
        self.assertNotIn("ev-other", text)
        self.assertIn("… 1 more evidence record", text)
        self.assertEqual(screen._scope()["withheld"], 1)

    def test_absent_narrative_overview_prints_no_empty_label(self):
        """`narrative.overview` lands with t1505_3; until then the field is
        absent and must render nothing rather than an empty heading."""
        self.assertNotIn("overview:", self._text("aitasks#635_29"))

    def test_overview_is_rendered_alongside_recommendation_not_instead(self):
        """Deliberate divergence from `trail_summary_text`: that resolver
        picks ONE field for the single-slot pane, and reusing it here would
        hide the required `recommendation_summary` whenever an overview
        exists."""
        doc = copy.deepcopy(_load_fixture())
        doc["narrative"]["overview"] = "OVERVIEWMARK prose"
        text = self._text("aitasks#635_29", doc=doc)
        self.assertIn("overview: OVERVIEWMARK prose", text)
        self.assertIn("recommendation: ", text)

    def test_show_all_reveals_everything_and_offers_scoping_back(self):
        text = self._text("aitasks#635_29", show_all=True, reasons=[
            ("task_completed", "aitasks#1147", "archived")])
        self.assertIn(self.COLLISION, text)
        self.assertIn("task_completed", text)
        for evidence_id in ("ev-dirty-worktree", "ev-dag-635-33",
                            "ev-risk-gate", "ev-shared-board-surface"):
            with self.subTest(evidence=evidence_id):
                self.assertIn(evidence_id, text)
        self.assertNotIn("… ", text)
        self.assertIn("Showing the full document — press a to scope back to "
                      "this entry.", text)

    def test_no_focused_entry_renders_the_whole_document(self):
        """Defensive: with no entry there is nothing to scope against.

        "The whole document" includes a cited ref that resolves to no record —
        it lives only in the citation, so a projection built from the
        `evidence` array alone drops it while the mode line still claims
        "Showing the full trail." The no-anchor path and the scoped path must
        agree on what "everything" is, which is why the evidence universe is
        computed once, above the branch."""
        doc = copy.deepcopy(_load_fixture())
        for wave in doc["waves"]:
            for entry in wave.get("entries") or []:
                if entry["task"] == "aitasks#635_33":
                    entry["evidence_refs"] = ["ev-dag-635-33", "ev-missing"]
        screen = self.ab.TrailDetailScreen(doc, [])
        text = screen._sections().plain
        self.assertIn(self.RED_SUITE, text)
        self.assertIn(self.COLLISION, text)
        self.assertIn("• ev-missing (unresolved)", text)
        self.assertIn("Showing the full trail.", text)
        self.assertEqual(screen._scope()["withheld"], 0)
        self.assertEqual(len(screen._scope()["shown_evidence"]), 8)

    def test_document_bulk_is_not_duplicated_across_cards(self):
        """[modal_assertion_tripwire] Fails if the trail-global sections
        regress to rendering on every card.

        Anchored on genuinely OWNED material: `obs-red-suite` names only
        aitasks#635_29 and `obs-skill-collision` only aitasks#635_30. Do not
        re-anchor this on `obs-missing-model-defaults` / `ev-model-defaults` —
        those are unowned and SHOULD appear on both cards, so an assertion
        against them would fail the correct implementation.

        Asserting the ABSENCE is the point: a test that only checks "the entry
        appears first" stays green after the regression this guards."""
        a = self._text("aitasks#635_29")
        b = self._text("aitasks#635_30")
        self.assertIn(self.RED_SUITE, a)
        self.assertNotIn(self.RED_SUITE, b)
        self.assertIn(self.COLLISION, b)
        self.assertNotIn(self.COLLISION, a)
        self.assertIn("ev-red-suite", a)
        self.assertNotIn("ev-red-suite", b)
        # And the unowned material is on both, by design.
        self.assertIn(self.UNOWNED_OBS, a)
        self.assertIn(self.UNOWNED_OBS, b)


class TrailDetailTaskHeaderTests(ByTrailTestBase):
    """t2111: the detail modal names the entry's task and opens its body.

    The header comes from the task FILE handed over by the host; the body is
    never rendered into the modal (it is long already) — it opens in its own
    `SectionViewerScreen`."""

    BODY = "DESC-MARKER: the full task body.\n"

    def _task(self, body=None):
        return self.ab.Task.from_text(
            Path("t42_add_login_flow.md"),
            "---\nstatus: Implementing\npriority: high\neffort: low\n"
            "issue_type: feature\nlabels: [ui, backend]\n---\n"
            + (self.BODY if body is None else body))

    def _screen(self, ref="aitasks#42", task=None, ghost_kind=""):
        doc = _wave_doc(["42"])
        entry = doc["waves"][0]["entries"][0]
        entry["task"] = ref
        return self.ab.TrailDetailScreen(
            doc, [], entry=entry, wave=doc["waves"][0], entry_task=task,
            ghost_kind=ghost_kind)

    def test_live_task_header_leads_without_the_body(self):
        screen = self._screen(task=self._task())
        text = screen._sections().plain
        self.assertIn("Task t42 add login flow\n", text)
        self.assertIn("Implementing · high · low · type: feature · "
                      "labels: ui, backend", text)
        self.assertIn("Description: press o", text)
        self.assertLess(text.index("Task t42"), text.index("Entry aitasks#42"))
        self.assertNotIn("DESC-MARKER", text,
                         "the body must open in its own viewer, not the modal")
        self.assertTrue(screen.check_action("view_description", ()))

    def test_archived_ghost_keeps_its_task_on_the_view(self):
        task = self._task()
        lanes = self.ab.build_trail_lanes(
            _wave_doc(["42"]), {}, "aitasks",
            lambda local_id: task if local_id == "42" else None)
        view = lanes[0].entries[0]
        self.assertEqual(view.ghost_kind, "archived")
        self.assertIsNone(view.task, "`task` keeps meaning 'live'")
        self.assertIs(view.archived_task, task)
        screen = self._screen(task=view.archived_task, ghost_kind="archived")
        self.assertIn("Task t42 add login flow (archived)",
                      screen._sections().plain)
        self.assertTrue(screen.check_action("view_description", ()))

    def test_missing_and_cross_repo_ghosts_offer_no_description(self):
        cases = (("aitasks#42", "missing", "No task file found"),
                 ("otherproj#7", "cross_repo", "another repository"))
        for ref, kind, reason in cases:
            with self.subTest(kind=kind):
                screen = self._screen(ref=ref, ghost_kind=kind)
                text = screen._sections().plain
                self.assertIn(f"Task {ref}\n", text)
                self.assertIn(reason, text)
                self.assertFalse(screen.check_action("view_description", ()))
                # Unmounted: reaching `self.app` would raise, so a guard that
                # let the action through fails this test.
                screen.action_view_description()

    def test_empty_body_says_so_and_offers_no_description(self):
        screen = self._screen(task=self._task(body="\n  \n"))
        self.assertIn("Description: the task file has no description",
                      screen._sections().plain)
        self.assertFalse(screen.check_action("view_description", ()))
        screen.action_view_description()

    def test_no_entry_renders_no_task_header(self):
        screen = self.ab.TrailDetailScreen(_wave_doc(["42"]), [],
                                           entry_task=self._task())
        text = screen._sections().plain
        self.assertNotIn("Task ", text)
        self.assertIn("Showing the full trail.", text)

    def test_board_wires_the_live_task_and_opens_its_description(self):
        ab = self.ab
        captured = {}

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                task = next(t for t in app.manager.task_datas.values()
                            if t.content.strip()
                            and re.match(r"t\d+_", t.filename))
                await self._enter_synthetic_bytrail(
                    app, pilot, _wave_doc([task.filename.split("_")[0][1:]]))
                app.action_focus_board()
                await self._settle(pilot)
                focused = app._focused_card()
                captured["card"] = type(focused).__name__
                await pilot.press("enter")
                await self._settle(pilot)
                screen = app.screen
                captured["detail"] = type(screen).__name__
                captured["wired"] = screen.entry_task is focused.task_data
                captured["button"] = len(
                    screen.query("#btn_trail_detail_desc"))
                await pilot.press("o")
                await self._settle(pilot)
                captured["viewer"] = type(app.screen).__name__
                captured["content"] = getattr(app.screen, "_content", None)
                captured["body"] = task.content
                await pilot.press("escape")
                await self._settle(pilot)
                captured["back"] = type(app.screen).__name__

        self._run(go())
        self.assertEqual(captured["card"], "TrailTaskCard")
        self.assertEqual(captured["detail"], "TrailDetailScreen")
        self.assertTrue(captured["wired"])
        self.assertEqual(captured["button"], 1)
        self.assertEqual(captured["viewer"], "SectionViewerScreen")
        self.assertEqual(captured["content"], captured["body"])
        self.assertEqual(captured["back"], "TrailDetailScreen")


class TrailDetailRevealKeyTests(ByTrailTestBase):
    """t1505_2: the `a` reveal key on the detail modal."""

    def _open_modal(self, app, pilot):
        app.action_focus_board()
        return pilot.press("enter")

    def test_a_reveals_the_withheld_sections_without_leaving_the_modal(self):
        ab = self.ab
        captured = {}

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(
                    app, pilot, copy.deepcopy(_load_fixture()))
                app.action_focus_board()
                await pilot.pause()
                await pilot.press("enter")
                await self._settle(pilot)
                self.assertIsInstance(app.screen, ab.TrailDetailScreen)
                dialog = app.screen.query_one("#trail_detail_dialog")
                # Proves the modal actually reaches the composited frame; the
                # body SCROLLS, so its tail is asserted on the renderable
                # below rather than on the visible slice.
                captured["composited"] = self._dialog_text(app, dialog)

                def body():
                    return app.screen.query_one(
                        "#trail_detail_text").render().plain

                captured["before"] = body()
                captured["filter_before"] = app.base_filter
                await pilot.press("a")
                await self._settle(pilot)
                captured["kind"] = type(app.screen).__name__
                captured["after"] = body()
                captured["filter_after"] = app.base_filter
                await pilot.press("escape")
                await pilot.pause()

        self._run(go())
        self.assertEqual(captured["kind"], "TrailDetailScreen",
                         "the reveal key must not dismiss the modal")
        self.assertIn("Entry aitasks#1147", captured["composited"])
        self.assertIn("press a for the full document", captured["before"])
        self.assertIn("scope back", captured["after"])
        self.assertIn(TrailDetailSectionTests.COLLISION, captured["after"])
        self.assertNotIn(TrailDetailSectionTests.COLLISION,
                         captured["before"])
        # Negative control: `a` is bound at App level to `view_all` WITHOUT
        # priority. The screen binding must shadow it — otherwise pressing `a`
        # silently switches the board behind the open modal.
        self.assertEqual(captured["filter_before"], "bytrail")
        self.assertEqual(captured["filter_after"], "bytrail")

    def test_reveal_is_gated_and_re_guarded_when_nothing_is_withheld(self):
        """A binding gate is not an action guard: the action stays reachable
        via the command palette and a remap, so both must refuse."""
        doc = {"title": "Nothing withheld", "trail_id": "t",
               "narrative": {"problem_statement": "p",
                             "recommendation_summary": "r"},
               "waves": [{"wave_id": "w1", "ordinal": 1, "title": "W1",
                          "purpose": "p", "entries": [{
                              "entry_id": "e1", "task": "aitasks#42",
                              "topic": "aitasks#42", "position": 1,
                              "classification": "core", "confidence": "high",
                              "rationale": "r",
                              "snapshot": {"status": "Ready"}}]}],
               "evidence": [{"evidence_id": "ev-1", "source_type": "task_file",
                             "summary": "s"}]}
        screen = self.ab.TrailDetailScreen(
            doc, [], entry=doc["waves"][0]["entries"][0],
            wave=doc["waves"][0])
        self.assertFalse(screen.check_action("toggle_all", ()))
        screen.action_toggle_all()
        self.assertFalse(screen.show_all)
        self.assertNotIn("press a", screen._sections().plain)

    def test_reveal_stays_available_while_revealed(self):
        """Otherwise the user could reveal but never scope back."""
        doc = copy.deepcopy(_load_fixture())
        screen = self.ab.TrailDetailScreen(
            doc, [], entry=doc["waves"][0]["entries"][0],
            wave=doc["waves"][0])
        self.assertTrue(screen.check_action("toggle_all", ()))
        screen.show_all = True
        self.assertTrue(screen.check_action("toggle_all", ()))
        self.assertTrue(screen.check_action("cancel", ()))


class MoveToColumnTests(ByTrailTestBase):
    """t1210_5: `m` / `M`, the passive t1162 report bridge (RFC par.9.4/10).

    The unit-level gating and skip/dedup reporting live in
    `tests/test_board_move_command.py`. This module owns the half only a live
    board can prove: that the keys reach the footer, that a ghost withdraws
    them, and that a wave move lands in the real columns in wave order.
    """

    ALPHA = "t9001_alpha.md"    # c1
    GAMMA = "t9003_gamma.md"    # c3
    DELTA = "t9004_delta.md"    # c4

    def test_move_keys_are_offered_on_a_live_card(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(
                    app, pilot, _wave_doc(["9001", "9003"]))
                card = app.query(ab.TrailTaskCard).first()
                card.focus()
                await pilot.pause()
                actions = self._footer_actions(app)
                for action in ("move_to_column", "trail_move_wave"):
                    self.assertIs(app.check_action(action, None), True,
                                  f"{action} must be live in bytrail")
                    self.assertIn(action, actions)

        self._run(go())

    def test_a_focused_ghost_withdraws_both_move_keys(self):
        """The binding half of the read-only ghost contract (RFC par.9.1). The
        action half — palette dispatch — is pinned in test_board_move_command."""
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                ghost = app.query(ab.TrailGhostCard).first()
                ghost.focus()
                await pilot.pause()
                actions = self._footer_actions(app)
                for action in ("move_to_column", "trail_move_wave"):
                    self.assertIs(app.check_action(action, None), False,
                                  f"{action} must be hidden on a ghost")
                    self.assertNotIn(action, actions)

        self._run(go())

    def test_M_lands_the_wave_in_the_target_column_in_WAVE_order(self):
        """The end-to-end check from the task file: `M`, then switch to the
        normal view and read the destination column.

        The wave order (delta, alpha, gamma) is deliberately NOT board order
        (alpha c1, gamma c3, delta c4). A move that silently sorted by column
        would produce alpha/gamma/delta and pass a weaker assertion — this is
        the discriminating case for "wave order, not board order".
        """
        ab = self.ab
        seen = {}

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(
                    app, pilot, _wave_doc(["9004", "9001", "9003"]))
                pushed = []
                app.push_screen = lambda screen, cb=None: pushed.append((screen, cb))
                app.query(ab.TrailTaskCard).first().focus()
                await pilot.pause()

                app.action_trail_move_wave()
                review, on_tasks = pushed[0]
                seen["rows"] = [row[0] for row in review.rows]
                on_tasks(seen["rows"])
                _, on_col = pushed[1]
                on_col("c0")
                await pilot.pause()

                # Leave By-Trail: the moves must be visible in the real columns
                # without any explicit reload (the manager's Task objects were
                # mutated in place).
                app._set_base_filter("all")
                await pilot.pause()
                seen["column"] = [t.filename
                                  for t in app.manager.get_column_tasks("c0")]

        self._run(go())
        self.assertEqual(seen["rows"], [self.DELTA, self.ALPHA, self.GAMMA],
                         "the review must present the wave in position order")
        # c0 already holds the fixture's parent + numberless file; the wave is
        # appended past the maximum, so it is the TAIL that must match.
        self.assertEqual(seen["column"][-3:],
                         [self.DELTA, self.ALPHA, self.GAMMA])


class RunSummaryBoardPointerTests(ByTrailTestBase):
    """t1644: the trail skill's board pointer must name the LIVE bindings.

    The `/aitask-trail` run summary ends with a line telling the user the trail
    is also viewable on the board, naming four keys. Those four letters are
    owned by this module's App-level BINDINGS, so the prose is a second copy
    that would go stale silently the moment a key is rebound -- the user would
    be told to press a key that does something else, or nothing.

    This reads the keys out of BINDINGS by ACTION name (the stable identity;
    the key is the thing that moves) and asserts the rendered skill golden
    names exactly those. It deliberately reads the golden rather than the
    template: the golden is what every profile actually ships.
    """

    # action -> how the pointer labels it. The label is asserted too, because a
    # correct key with a wrong description is just as misleading.
    POINTER_ACTIONS = {
        "view_bytrail": "By-Trail",
        "trail_select": "choose trail",
        "trail_summary_expand": "full summary",
        "view_details": "member detail",
    }

    def _app_binding_key(self, action):
        """The key bound to `action` in the board App's own BINDINGS list."""
        for binding in self.ab.KanbanApp.BINDINGS:
            if getattr(binding, "action", None) == action:
                return binding.key
        self.fail("no App-level binding for action %r -- it was renamed or "
                  "removed, so the trail skill's board pointer is now wrong"
                  % action)

    def test_pointer_names_the_live_bindings(self):
        golden = (REPO_ROOT / "tests" / "golden" / "skills" / "aitask-trail"
                  / "SKILL-default-claude.md").read_text()
        pointer = [line for line in golden.splitlines()
                   if line.startswith("Also viewable in ")]
        self.assertEqual(
            len(pointer), 1,
            "the run summary's board pointer must appear exactly once in the "
            "rendered skill; found %d candidate line(s)" % len(pointer))
        line = pointer[0]

        for action, label in self.POINTER_ACTIONS.items():
            key = self._app_binding_key(action)
            # A single-character binding is case-SIGNIFICANT: this board binds
            # `s` (trail_select) and `S` (trail_sync) to different actions, so
            # folding case would let the pointer name the wrong one. A named
            # key ("enter") is a lowercase Textual identifier that user-facing
            # prose conventionally capitalizes, so only there is case free.
            expected = "%s (%s)" % (key, label)
            haystack, needle = ((line, expected) if len(key) == 1
                                else (line.lower(), expected.lower()))
            self.assertIn(
                needle, haystack,
                "the board pointer must name %r as %r (%s), but reads: %s"
                % (action, key, label, line))


class DetachedFocusRescueTests(ByTrailTestBase):
    """t1839: a By-Trail re-render must not leave focus on a detached card.

    The organic trigger was never reproduced on the board (t1794_6 saw it in
    TrailsApp under load). The one mechanism Textual allows — a deferred
    `set_focus` for a card the re-render pruned, landing after the refocus —
    is therefore CONSTRUCTED here, the same way t1794_6's own test does, and
    each rescue test carries a negative control proving the precondition bites.
    """

    GHOST_A = "trail-ghost-otherproj#1.md"
    GHOST_B = "trail-ghost-otherproj#2.md"
    GHOST_C = "trail-ghost-otherproj#3.md"

    @staticmethod
    def _three_ghost_doc() -> dict:
        """`_ghost_doc()` plus a second member in wave 2, so a card can vanish
        while its column survives — and that column's first card (B) is NOT
        the board's leftmost target (A), which is what tells the column
        fallback apart from the last-resort one."""
        doc = _ghost_doc()
        extra = copy.deepcopy(doc["waves"][1]["entries"][0])
        extra.update(entry_id="e3", task="otherproj#3", position=2)
        doc["waves"][1]["entries"].append(extra)
        return doc

    def _card(self, app, filename):
        return next(c for c in app.query(self.ab.TaskCard)
                    if c.task_data.filename == filename)

    async def _focus(self, app, pilot, filename):
        self._card(app, filename).focus()
        await pilot.pause()
        self.assertEqual(app._focused_card().task_data.filename, filename)

    @staticmethod
    def _land_stale_focus_late(app, dead):
        """Queue `set_focus(dead)` two refresh hops out — after the
        re-render's own refocus has run."""
        app.call_after_refresh(lambda: app.call_after_refresh(
            lambda: app.screen.set_focus(dead)))

    def _drift(self, app):
        app._on_trail_drift(app._trail_gen, "art:trail-test", "CURRENT", [])

    def test_focused_card_ignores_a_detached_card(self):
        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(220, 60)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                await self._focus(app, pilot, self.GHOST_A)
                card = app._focused_card()
                await card.remove()
                await pilot.pause()
                app.screen.set_focus(card)
                await pilot.pause()
                self.assertIs(app.screen.focused, card)
                self.assertFalse(card.is_attached)
                self.assertIsNone(app._focused_card())
                self.assertIsNone(app._focused_unit())
                self.assertIsNone(app._get_focused_col_id())

        self._run(go())

    def test_drift_rerender_rescues_a_late_stale_focus_to_the_same_card(self):
        ab = self.ab

        async def scenario(disable_watch: bool):
            app = ab.KanbanApp()
            async with app.run_test(size=(220, 60)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                # B, not A: A is the board's leftmost target, so restoring B
                # is what tells "same card" apart from the last resort.
                await self._focus(app, pilot, self.GHOST_B)
                dead = self._card(app, self.GHOST_A)
                if disable_watch:
                    app._watch_detached_focus = lambda *a, **k: None
                self._drift(app)
                self._land_stale_focus_late(app, dead)
                for _ in range(8):
                    await pilot.pause()
                focused = app.screen.focused
                if disable_watch:
                    # Negative control: the constructed precondition really
                    # leaves the removed card holding focus.
                    self.assertIs(focused, dead)
                    self.assertFalse(dead.is_attached)
                    return
                self.assertIsInstance(focused, ab.TaskCard)
                self.assertTrue(focused.is_attached)
                self.assertIsNot(focused, dead)
                # Restore contract: the card the re-render was restoring, not
                # the leftmost target.
                self.assertEqual(focused.task_data.filename, self.GHOST_B)
                self.assertIn("v", app.screen.active_bindings)

        self._run(scenario(disable_watch=True))
        self._run(scenario(disable_watch=False))

    def test_rescue_survives_a_modal_open_over_the_rerender(self):
        """The drift callback re-renders UNDER a modal (it never checks for
        one), and the stale focus lands on the board screen beneath it. The
        dead reference must be gone while the modal is still up, and the
        restore must land once the modal closes."""
        ab = self.ab

        async def scenario(disable_watch: bool):
            app = ab.KanbanApp()
            async with app.run_test(size=(220, 60)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                await self._focus(app, pilot, self.GHOST_B)
                board = app.screen
                dead = self._card(app, self.GHOST_A)
                if disable_watch:
                    app._watch_detached_focus = lambda *a, **k: None
                app.action_trail_summary_expand()
                await pilot.pause()
                self.assertIsInstance(app.screen, ab.TrailSummaryScreen)
                self._drift(app)
                app.call_after_refresh(lambda: app.call_after_refresh(
                    lambda: board.set_focus(dead)))
                for _ in range(8):
                    await pilot.pause()
                self.assertIsInstance(app.screen, ab.TrailSummaryScreen)
                if disable_watch:
                    # Negative control: the precondition bites under a modal.
                    self.assertIs(board.focused, dead)
                    self.assertFalse(dead.is_attached)
                    return
                self.assertIsNot(board.focused, dead)
                app.pop_screen()
                for _ in range(4):
                    await pilot.pause()
                focused = app.screen.focused
                self.assertIs(app.screen, board)
                self.assertIsInstance(focused, ab.TaskCard)
                self.assertTrue(focused.is_attached)
                self.assertEqual(focused.task_data.filename, self.GHOST_B)
                self.assertIn("v", app.screen.active_bindings)

        self._run(scenario(disable_watch=True))
        self._run(scenario(disable_watch=False))

    def test_restore_falls_back_when_the_card_is_gone(self):
        ab = self.ab

        async def scenario(drop_wave: bool):
            app = ab.KanbanApp()
            async with app.run_test(size=(220, 60)) as pilot:
                await pilot.pause()
                await self._enter_synthetic_bytrail(
                    app, pilot, self._three_ghost_doc())
                await self._focus(app, pilot, self.GHOST_C)
                dead = self._card(app, self.GHOST_C)
                if drop_wave:        # card AND its column trail-w2 disappear
                    del app._trail_doc["waves"][1]
                else:                # card disappears, column trail-w2 survives
                    del app._trail_doc["waves"][1]["entries"][1]
                self._drift(app)
                self._land_stale_focus_late(app, dead)
                for _ in range(8):
                    await pilot.pause()
                focused = app.screen.focused
                self.assertIsInstance(focused, ab.TaskCard)
                self.assertTrue(focused.is_attached)
                if drop_wave:        # last resort: the board's first target
                    self.assertEqual(focused.task_data.filename, self.GHOST_A)
                    self.assertIs(focused, app._first_board_focus_target())
                else:                # the captured column, not the leftmost
                    self.assertEqual(focused.column_id, "trail-w2")
                    self.assertEqual(focused.task_data.filename, self.GHOST_B)

        self._run(scenario(drop_wave=False))
        self._run(scenario(drop_wave=True))

    def test_watch_is_scoped_and_bounded(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            calls = []
            original = ab.KanbanApp._watch_detached_focus

            def spy(self_, *args):
                calls.append(args)
                return original(self_, *args)

            with patch.object(ab.KanbanApp, "_watch_detached_focus", spy):
                async with app.run_test(size=(220, 60)) as pilot:
                    await pilot.pause()
                    # (a) Other views never arm the watch.
                    app.refresh_board()
                    app.refresh_column(app._get_visible_col_ids()[0])
                    for _ in range(8):
                        await pilot.pause()
                    self.assertEqual(calls, [])
                    # (b) In By-Trail: one live chain; superseded ones stop.
                    await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                    for _ in range(8):   # let the entry render's chain run out
                        await pilot.pause()
                    calls.clear()
                    for _ in range(10):
                        app._rerender_trail()
                    for _ in range(12):
                        await pilot.pause()
                    hops = ab.KanbanApp._DETACHED_FOCUS_HOPS
                    self.assertLessEqual(len(calls), 10 + hops + 1, calls)
                    # Only the newest generation re-armed, and it ran out.
                    latest = app._detached_focus_gen
                    self.assertEqual(
                        [a[3] for a in calls if a[0] == latest],
                        list(range(hops, -1, -1)))
                    self.assertTrue(all(a[3] == hops for a in calls
                                        if a[0] != latest))

        self._run(go())


# --- Linked trails (t1957_4) ------------------------------------------------------


class GatedCalls:
    """A thread-safe stand-in whose N-th call blocks on the N-th gate, then
    returns that gate's result (or raises it). `scan_linked_trails`,
    `prepare_linked_trail_jump` and `discover_trails` run on thread workers,
    so a test opens a gate only after making its move — the result then lands
    in exactly the order the test chooses.

    Every gate must be released before the `run_test` block exits: a worker
    still in flight fails the enclosing test
    (aidocs/framework/testing_conventions.md)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._gates: list[list] = []
        self.calls: list[tuple] = []

    def add(self, result) -> threading.Event:
        event = threading.Event()
        self._gates.append([event, result])
        return event

    def release_all(self):
        for event, _ in self._gates:
            event.set()

    def __call__(self, *args):
        with self._lock:
            index = len(self.calls)
            self.calls.append(args)
        event, result = self._gates[index]
        event.wait(10)
        if isinstance(result, BaseException):
            raise result
        return result


def linked_scan(links=(), errors=(), complete=None):
    import trail_links
    errors = list(errors)
    return trail_links.LinkScan(
        links=list(links), errors=errors,
        complete=(not errors) if complete is None else complete)


def linked_trail(project="proj_y", handle="art:trail-y", name="Y trail",
                 reasons=("rev-member: aitasks#9000",)):
    import trail_links
    return trail_links.LinkedTrail(project=project, root=f"/r/{project}",
                                   handle=handle, name=name,
                                   reasons=tuple(reasons))


class NoteRecorder:
    """Records `app.notify` calls (installed as an instance attribute)."""

    def __init__(self, app):
        self.notes: list[tuple[str, dict]] = []
        app.notify = lambda message, **kw: self.notes.append((str(message), kw))

    def texts(self) -> list[str]:
        return [m for m, _ in self.notes]

    def has(self, fragment: str) -> bool:
        return any(fragment in m for m in self.texts())


class LinkedTrailsTests(ByTrailTestBase):
    """`L` on the board's By-Trail view: gating, the modal, supersession and
    the jump flow (t1957_4). The scan and the jump phases are stubbed on
    `board_trail_screen`; the trails-app twin (tabs, source revision) is
    `LinkedTrailsTabTests` in tests/test_trails_app.py."""

    def setUp(self):
        self.ts = self.ab.board_trail_screen

    async def _drain(self, app, pilot, gated=()):
        # Repeated: a coalesced search starts its pending scan from the UI
        # callback of the one that landed, i.e. after a single wait returned.
        for g in gated:
            g.release_all()
        for _ in range(3):
            await app.workers.wait_for_complete()
            await pilot.pause()
        for _ in range(3):
            await pilot.pause()

    async def _wait_calls(self, pilot, gated, n, tries=40):
        for _ in range(tries):
            if len(gated.calls) >= n:
                return
            await pilot.pause()
        self.fail(f"expected {n} scan call(s), saw {len(gated.calls)}")

    async def _search(self, app, pilot, scan_result):
        """Enter By-Trail, press `L`, let the (ungated) scan land."""
        await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
        app.action_focus_board()
        await pilot.pause()
        await pilot.press("L")
        await app.workers.wait_for_complete()
        for _ in range(3):
            await pilot.pause()

    def test_L_is_shown_only_in_bytrail_with_a_loaded_trail(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(200, 48)) as pilot:
                await pilot.pause()
                self.assertNotIn("trail_linked", self._footer_actions(app))
                self.assertIs(app.check_action("trail_linked", None), False)
                await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                self.assertIn("trail_linked", self._footer_actions(app))
                app._trail_error = "schema invalid"
                self.assertIs(app.check_action("trail_linked", None), False)
                app._trail_error = ""
                app._trail_doc = None
                self.assertIs(app.check_action("trail_linked", None), False)

        self._run(go())

    def test_the_action_refuses_outside_bytrail_and_without_a_trail(self):
        """The action's own guard holds when called directly, past `check_action`.

        No current route skips the binding gate; this pins the defensive
        re-check so a future one (a palette entry, say) cannot search
        outside By-Trail or without a loaded trail."""
        ab = self.ab

        async def go():
            calls = []
            with patch.object(self.ts, "scan_linked_trails",
                              lambda doc: calls.append(doc)):
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 48)) as pilot:
                    await pilot.pause()
                    notes = NoteRecorder(app)
                    app.action_trail_linked()          # not By-Trail
                    await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                    app._trail_doc = None              # not loaded
                    app.action_trail_linked()
                    await self._drain(app, pilot)
                    self.assertEqual(calls, [])
                    self.assertTrue(notes.has("Trail not loaded"))

        self._run(go())

    def test_the_modal_lists_links_and_every_error_kind(self):
        ab = self.ab
        import trail_links as tl
        kinds = (tl.STALE, tl.NOT_FOUND, tl.EXPORT_FAILED, tl.TIMEOUT,
                 tl.PARTIAL, tl.REGISTRY_UNREADABLE, tl.LOCAL_UNREADABLE)
        errors = [tl.ProjectScanError(f"p_{k}", k, f"d_{k}") for k in kinds]
        links = [linked_trail(),
                 linked_trail("proj_w", "art:trail-w", "W trail",
                              [f"fwd-member: proj_w#{i}" for i in range(5)])]
        expected_errors = [
            "p_stale: could not search — stale path (d_stale)",
            "p_not_found: could not search — not registered (d_not_found)",
            "p_export_failed: could not search — export failed (d_export_failed)",
            "p_timeout: could not search — timed out (d_timeout)",
            "p_partial: searched in part (d_partial)",
            "project registry p_registry_unreadable could not be read "
            "(d_registry_unreadable)",
            "this trail (p_local_unreadable): member(s) could not be read "
            "(d_local_unreadable)",
        ]

        async def go():
            with patch.object(self.ts, "scan_linked_trails",
                              lambda doc: linked_scan(links, errors)):
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 60)) as pilot:
                    await pilot.pause()
                    await self._search(app, pilot, None)
                    self.assertIsInstance(app.screen, ab.LinkedTrailsScreen)
                    self.assertEqual(
                        _label_texts(app.screen, ".linked-trail-error"),
                        expected_errors)
                    rows = _label_texts(app.screen, "LinkedTrailItem")
                    self.assertEqual(len(rows), 2)
                    self.assertIn("proj_y · art:trail-y · Y trail", rows[0])
                    self.assertIn("└ rev-member: aitasks#9000", rows[0])
                    self.assertIn("(+2 more)", rows[1])
                    note = _label_texts(app.screen, ".linked-trail-note")
                    self.assertEqual(note, ["Some projects could not be fully "
                                            "searched — the list may be "
                                            "incomplete:"])
                    await pilot.press("escape")
                    await pilot.pause()
                    self.assertNotIsInstance(app.screen, ab.LinkedTrailsScreen)

        self._run(go())

    def test_a_long_error_detail_is_cut(self):
        import trail_links as tl
        text = self.ab.linked_scan_error_text(
            tl.ProjectScanError("p", tl.PARTIAL, "x" * 500))
        self.assertTrue(text.endswith("…)"), text)
        self.assertLess(len(text), 240)

    def test_an_empty_incomplete_search_never_claims_there_are_none(self):
        ab = self.ab
        import trail_links as tl
        stale = tl.ProjectScanError("proj_s", tl.STALE, "/gone")

        async def go():
            with patch.object(self.ts, "scan_linked_trails",
                              lambda doc: linked_scan([], [stale])):
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 48)) as pilot:
                    await pilot.pause()
                    notes = NoteRecorder(app)
                    await self._search(app, pilot, None)
                    self.assertIsInstance(app.screen, ab.LinkedTrailsScreen)
                    self.assertEqual(
                        _label_texts(app.screen, ".linked-trail-note"),
                        ["No linked trails found — the search was incomplete:"])
                    self.assertEqual(app.screen.query("LinkedTrailItem").nodes, [])
                    self.assertFalse(notes.has("No linked trails in other"))

        self._run(go())

    def test_an_empty_complete_search_notifies_without_a_modal(self):
        ab = self.ab

        async def go():
            with patch.object(self.ts, "scan_linked_trails",
                              lambda doc: linked_scan([], [])):
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 48)) as pilot:
                    await pilot.pause()
                    notes = NoteRecorder(app)
                    await self._search(app, pilot, None)
                    self.assertNotIsInstance(app.screen, ab.LinkedTrailsScreen)
                    self.assertTrue(notes.has("No linked trails in other projects"))

        self._run(go())

    def test_a_failed_search_is_reported(self):
        ab = self.ab

        def boom(doc):
            raise RuntimeError("registry exploded")

        async def go():
            with patch.object(self.ts, "scan_linked_trails", boom):
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 48)) as pilot:
                    await pilot.pause()
                    notes = NoteRecorder(app)
                    await self._search(app, pilot, None)
                    self.assertNotIsInstance(app.screen, ab.LinkedTrailsScreen)
                    self.assertTrue(notes.has(
                        "Linked-trail search failed: registry exploded"))

        self._run(go())

    def test_the_search_reads_a_snapshot_not_the_live_document(self):
        ab = self.ab
        seen = []

        async def go():
            with patch.object(self.ts, "scan_linked_trails",
                              lambda doc: seen.append(doc) or linked_scan()):
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 48)) as pilot:
                    await pilot.pause()
                    await self._search(app, pilot, None)
                    self.assertEqual(seen, [app._trail_doc])
                    self.assertIsNot(seen[0], app._trail_doc)

        self._run(go())

    def test_leaving_bytrail_drops_the_result(self):
        ab = self.ab

        async def go():
            gated = GatedCalls()
            gated.add(linked_scan([linked_trail()]))
            with patch.object(self.ts, "scan_linked_trails", gated):
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 48)) as pilot:
                    await pilot.pause()
                    await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                    app.action_trail_linked()
                    await pilot.pause()
                    notes = NoteRecorder(app)
                    app.action_view_all()
                    await pilot.pause()
                    await self._drain(app, pilot, [gated])
                    self.assertEqual(len(gated.calls), 1)
                    self.assertNotIsInstance(app.screen, ab.LinkedTrailsScreen)
                    self.assertEqual(notes.texts(), [])

        self._run(go())

    def test_a_result_under_another_modal_is_not_stacked(self):
        ab = self.ab

        async def go():
            gated = GatedCalls()
            gated.add(linked_scan([linked_trail()]))
            with patch.object(self.ts, "scan_linked_trails", gated):
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 48)) as pilot:
                    await pilot.pause()
                    await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                    app.action_trail_linked()
                    await pilot.pause()
                    notes = NoteRecorder(app)
                    summary = ab.TrailSummaryScreen("text", "title")
                    app.push_screen(summary)
                    await pilot.pause()
                    await self._drain(app, pilot, [gated])
                    self.assertIs(app.screen, summary)
                    self.assertTrue(notes.has("press L again"))

        self._run(go())

    # -- coalescing (t1979): one scan in flight, at most one pending ---------------

    @staticmethod
    def _revision(title):
        doc = _ghost_doc()
        doc["title"] = title
        return doc

    def test_presses_during_a_scan_coalesce_into_one_pending_scan(self):
        ab = self.ab

        async def go():
            gated = GatedCalls()
            old = gated.add(linked_scan([linked_trail(name="OLD trail")]))
            gated.add(linked_scan([linked_trail(name="NEW trail")]))
            with patch.object(self.ts, "scan_linked_trails", gated):
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 48)) as pilot:
                    await pilot.pause()
                    await self._enter_synthetic_bytrail(
                        app, pilot, self._revision("v1"))
                    notes = NoteRecorder(app)
                    app.action_trail_linked()
                    await pilot.pause()
                    app._trail_doc = self._revision("v2")
                    app.action_trail_linked()
                    app._trail_doc = self._revision("v3")
                    app.action_trail_linked()
                    for _ in range(3):
                        await pilot.pause()
                    self.assertEqual(len(gated.calls), 1)
                    old.set()
                    await self._wait_calls(pilot, gated, 2)
                    # The pending scan reads the LATEST press's snapshot.
                    self.assertEqual(gated.calls[1][0], self._revision("v3"))
                    self.assertIsNot(gated.calls[1][0], app._trail_doc)
                    await self._drain(app, pilot, [gated])
                    self.assertEqual(len(gated.calls), 2)
                    self.assertIsInstance(app.screen, ab.LinkedTrailsScreen)
                    self.assertEqual([l.name for l in app.screen.links],
                                     ["NEW trail"])
                    self.assertFalse(notes.has("changed during"))
                    self.assertFalse(app._trail_link_running)

        self._run(go())

    def test_leaving_bytrail_drops_the_pending_scan(self):
        ab = self.ab

        async def go():
            gated = GatedCalls()
            gated.add(linked_scan([linked_trail(name="OLD trail")]))
            gated.add(linked_scan([linked_trail(name="NEW trail")]))
            with patch.object(self.ts, "scan_linked_trails", gated):
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 48)) as pilot:
                    await pilot.pause()
                    await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                    app.action_trail_linked()
                    await pilot.pause()
                    app.action_trail_linked()
                    await pilot.pause()
                    notes = NoteRecorder(app)
                    app.action_view_all()
                    await pilot.pause()
                    await self._drain(app, pilot, [gated])
                    self.assertEqual(len(gated.calls), 1)
                    self.assertNotIsInstance(app.screen, ab.LinkedTrailsScreen)
                    self.assertEqual(notes.texts(), [])
                    self.assertFalse(app._trail_link_running)

        self._run(go())

    def test_an_exclusive_default_group_worker_cannot_strand_the_scan(self):
        """`_run_sync` and `run_dialog_command` are `exclusive` in Textual's
        default group: they cancel every worker in it, including a scan that
        has not started yet — whose `finally` then never runs, leaving the scan
        slot taken and every later `L` merely queued. The exclusive worker is
        started in the SAME tick as the press, i.e. before the scan's task
        ran."""
        ab = self.ab

        async def go():
            gated = GatedCalls()
            gated.add(linked_scan([linked_trail(name="NEW trail")]))
            with patch.object(self.ts, "scan_linked_trails", gated):
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 48)) as pilot:
                    await pilot.pause()
                    await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                    app.action_trail_linked()
                    app.run_worker(lambda: None, thread=True, exclusive=True)
                    gated.release_all()
                    await self._wait_calls(pilot, gated, 1)
                    await self._drain(app, pilot)
                    self.assertEqual(len(gated.calls), 1)
                    self.assertFalse(app._trail_link_running)
                    self.assertIsInstance(app.screen, ab.LinkedTrailsScreen)
                    self.assertEqual([l.name for l in app.screen.links],
                                     ["NEW trail"])

        self._run(go())

    def test_a_failed_scan_still_runs_the_pending_one(self):
        """The slot is released on the error path too — otherwise every later
        `L` would only queue and never scan."""
        ab = self.ab

        async def go():
            gated = GatedCalls()
            gated.add(RuntimeError("registry exploded"))
            gated.add(linked_scan([linked_trail(name="NEW trail")]))
            with patch.object(self.ts, "scan_linked_trails", gated):
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 48)) as pilot:
                    await pilot.pause()
                    await self._enter_synthetic_bytrail(app, pilot, _ghost_doc())
                    notes = NoteRecorder(app)
                    app.action_trail_linked()
                    await pilot.pause()
                    app.action_trail_linked()
                    for _ in range(3):
                        await pilot.pause()
                    self.assertEqual(len(gated.calls), 1)
                    await self._drain(app, pilot, [gated])
                    self.assertEqual(len(gated.calls), 2)
                    self.assertIsInstance(app.screen, ab.LinkedTrailsScreen)
                    self.assertEqual([l.name for l in app.screen.links],
                                     ["NEW trail"])
                    self.assertFalse(notes.has("search failed"))
                    self.assertFalse(app._trail_link_running)

        self._run(go())

    # -- the jump ----------------------------------------------------------------

    def _jump_patches(self, prepare, finish):
        return (patch.object(self.ts, "prepare_linked_trail_jump", prepare),
                patch.object(self.ts, "finish_linked_trail_jump", finish))

    async def _open_modal(self, app, pilot, link):
        with patch.object(self.ts, "scan_linked_trails",
                          lambda doc: linked_scan([link])):
            await self._search(app, pilot, None)
        self.assertIsInstance(app.screen, self.ab.LinkedTrailsScreen)

    def test_a_warning_free_jump_finishes_without_a_dialog(self):
        ab = self.ab
        link = linked_trail()
        finished = []

        async def go():
            jump = self.ts.TrailJump(link, session="ysess", launch=True)
            p1, p2 = self._jump_patches(lambda l: jump,
                                        lambda j: finished.append(j) or [])
            with p1, p2:
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 48)) as pilot:
                    await pilot.pause()
                    notes = NoteRecorder(app)
                    await self._open_modal(app, pilot, link)
                    await pilot.press("enter")
                    await self._drain(app, pilot)
                    self.assertEqual(finished, [jump])
                    self.assertNotIsInstance(app.screen, ab.TrailJumpConfirmScreen)
                    self.assertFalse(app._trail_jump_busy)
                    # A successful finish says nothing: the client has moved on.
                    self.assertEqual(notes.texts(), [
                        "Searching for linked trails in other projects…"])

        self._run(go())

    def test_warnings_are_confirmed_before_finish_runs(self):
        ab = self.ab
        link = linked_trail()
        finished = []

        async def go():
            jump = self.ts.TrailJump(link, session="ysess", launch=False,
                                     warnings=("proj_y runs an older aitasks",))
            p1, p2 = self._jump_patches(lambda l: jump,
                                        lambda j: finished.append(j) or [])
            with p1, p2:
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 48)) as pilot:
                    await pilot.pause()
                    await self._open_modal(app, pilot, link)
                    await pilot.press("enter")
                    await self._drain(app, pilot)
                    self.assertIsInstance(app.screen, ab.TrailJumpConfirmScreen)
                    self.assertIn(
                        "proj_y runs an older aitasks",
                        self._dialog_text(app, app.screen.query_one(
                            "#trail_jump_dialog")))
                    self.assertEqual(finished, [], "finish ran before confirm")
                    self.assertTrue(app._trail_jump_busy)
                    await pilot.press("enter")          # Switch is focused
                    await self._drain(app, pilot)
                    self.assertEqual(finished, [jump])
                    self.assertFalse(app._trail_jump_busy)

        self._run(go())

    def test_stay_here_runs_nothing_and_clears_busy(self):
        ab = self.ab
        link = linked_trail()
        finished = []

        async def go():
            jump = self.ts.TrailJump(link, session="ysess", warnings=("w",))
            p1, p2 = self._jump_patches(lambda l: jump,
                                        lambda j: finished.append(j) or [])
            with p1, p2:
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 48)) as pilot:
                    await pilot.pause()
                    await self._open_modal(app, pilot, link)
                    await pilot.press("enter")
                    await self._drain(app, pilot)
                    self.assertIsInstance(app.screen, ab.TrailJumpConfirmScreen)
                    await pilot.press("escape")
                    await self._drain(app, pilot)
                    self.assertEqual(finished, [])
                    self.assertFalse(app._trail_jump_busy)

        self._run(go())

    def test_a_prepare_error_is_shown_and_nothing_finishes(self):
        ab = self.ab
        link = linked_trail()
        finished = []

        async def go():
            jump = self.ts.TrailJump(link, error="Not in an aitasks tmux session")
            p1, p2 = self._jump_patches(lambda l: jump,
                                        lambda j: finished.append(j) or [])
            with p1, p2:
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 48)) as pilot:
                    await pilot.pause()
                    notes = NoteRecorder(app)
                    await self._open_modal(app, pilot, link)
                    await pilot.press("enter")
                    await self._drain(app, pilot)
                    self.assertEqual(finished, [])
                    self.assertTrue(notes.has("Not in an aitasks tmux session"))
                    self.assertFalse(app._trail_jump_busy)

        self._run(go())

    def test_a_second_pick_while_busy_is_refused(self):
        ab = self.ab
        prepared = []

        async def go():
            p1, p2 = self._jump_patches(lambda l: prepared.append(l),
                                        lambda j: [])
            with p1, p2:
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 48)) as pilot:
                    await pilot.pause()
                    notes = NoteRecorder(app)
                    app._trail_jump_busy = True
                    app._on_linked_trail_chosen(linked_trail())
                    await self._drain(app, pilot)
                    self.assertEqual(prepared, [])
                    self.assertTrue(notes.has("A jump is already in progress"))

        self._run(go())

    def test_busy_clears_when_either_phase_raises(self):
        ab = self.ab
        link = linked_trail()

        def boom(*_):
            raise RuntimeError("kaboom")

        async def go():
            for phase in ("prepare", "finish"):
                with self.subTest(phase=phase):
                    jump = self.ts.TrailJump(link, session="ysess")
                    prepare = boom if phase == "prepare" else (lambda l: jump)
                    p1, p2 = self._jump_patches(prepare, boom)
                    with p1, p2:
                        app = ab.KanbanApp()
                        async with app.run_test(size=(200, 48)) as pilot:
                            await pilot.pause()
                            notes = NoteRecorder(app)
                            app._on_linked_trail_chosen(link)
                            await self._drain(app, pilot)
                            self.assertFalse(app._trail_jump_busy)
                            self.assertTrue(notes.has(
                                f"Jump to {link.handle} failed: kaboom"))

        self._run(go())

    def test_an_exclusive_default_group_worker_cannot_strand_the_jump(self):
        """The jump twin of the scan test above (t1988): each phase's worker
        is started in the SAME tick as an exclusive default-group worker. A
        phase cancelled before it starts never reaches its UI callback, so
        `_trail_jump_busy` would stay set and every later pick be refused."""
        ab = self.ab
        link = linked_trail()

        async def go():
            for phase in ("prepare", "finish"):
                with self.subTest(phase=phase):
                    finished = []
                    jump = self.ts.TrailJump(link, session="ysess", launch=True)
                    p1, p2 = self._jump_patches(
                        lambda l: jump, lambda j: finished.append(j) or [])
                    with p1, p2:
                        app = ab.KanbanApp()
                        async with app.run_test(size=(200, 48)) as pilot:
                            await pilot.pause()
                            notes = NoteRecorder(app)
                            if phase == "prepare":
                                app._on_linked_trail_chosen(link)
                            else:
                                # Nothing to confirm: starts finish at once.
                                app._trail_jump_busy = True
                                app._on_trail_jump_prepared(jump)
                            app.run_worker(lambda: None, thread=True,
                                           exclusive=True)
                            await self._drain(app, pilot)
                            self.assertEqual(finished, [jump])
                            self.assertFalse(app._trail_jump_busy)
                            self.assertFalse(notes.has("already in progress"))

        self._run(go())

    def test_warnings_never_stack_on_a_modal_opened_meanwhile(self):
        """Pick a link, then `s` while prepare runs: discovery's LoadingOverlay
        is on top when the warnings land. A dialog pushed over it would strand
        it (it pops itself only while it is on top)."""
        ab = self.ab
        link = linked_trail()
        finished = []

        async def go():
            jump = self.ts.TrailJump(link, session="ysess", warnings=("w",))
            prepare = GatedCalls()
            prepare.add(jump)
            prepare.add(jump)                     # the retry, released at once
            discover = GatedCalls()
            discover.add(([], []))
            p1, p2 = self._jump_patches(prepare,
                                        lambda j: finished.append(j) or [])
            with p1, p2, patch.object(self.ts, "discover_trails", discover):
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 48)) as pilot:
                    await pilot.pause()
                    notes = NoteRecorder(app)
                    await self._open_modal(app, pilot, link)
                    await pilot.press("enter")              # pick → prepare waits
                    await pilot.pause()
                    app.action_trail_select()               # LoadingOverlay up
                    await pilot.pause()
                    self.assertIsInstance(app.screen, ab.LoadingOverlay)
                    prepare._gates[0][0].set()              # warnings land
                    for _ in range(5):
                        await pilot.pause()
                    self.assertIsInstance(app.screen, ab.LoadingOverlay)
                    self.assertTrue(notes.has("paused — a dialog was open"))
                    self.assertFalse(app._trail_jump_busy)
                    self.assertEqual(finished, [])
                    discover.release_all()                  # overlay pops itself
                    await self._drain(app, pilot)
                    self.assertEqual(len(app.screen_stack), 1)
                    # Busy recovered: a new pick reaches the dialog.
                    app._on_linked_trail_chosen(link)
                    await self._drain(app, pilot, [prepare])
                    self.assertIsInstance(app.screen, ab.TrailJumpConfirmScreen)
                    await pilot.press("escape")
                    await self._drain(app, pilot)

        self._run(go())

    def test_a_paused_warning_is_shown_on_the_retry(self):
        """The fallback-session warning exists only on the prepare that STARTED
        the session; the retry finds it live and has no warning of its own. A
        warning paused under a dialog must still be read before the switch."""
        ab = self.ab
        link = linked_trail()
        finished = []
        warning = ("proj_y: tmux.default_session is unusable (block_scalar); "
                   "started session 'aitasks'")

        async def go():
            prepare = GatedCalls()
            prepare.add(self.ts.TrailJump(link, session="aitasks", launch=True,
                                          notices=(warning,)))
            prepare.add(self.ts.TrailJump(link, session="aitasks", launch=True))
            discover = GatedCalls()
            discover.add(([], []))
            p1, p2 = self._jump_patches(prepare,
                                        lambda j: finished.append(j) or [])
            with p1, p2, patch.object(self.ts, "discover_trails", discover):
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 48)) as pilot:
                    await pilot.pause()
                    await self._open_modal(app, pilot, link)
                    await pilot.press("enter")              # pick → prepare waits
                    await pilot.pause()
                    app.action_trail_select()               # LoadingOverlay up
                    await pilot.pause()
                    prepare._gates[0][0].set()              # paused under it
                    for _ in range(5):
                        await pilot.pause()
                    self.assertIsInstance(app.screen, ab.LoadingOverlay)
                    discover.release_all()
                    await self._drain(app, pilot)
                    self.assertEqual(finished, [])
                    # The retry's own prepare is warning-free.
                    app._on_linked_trail_chosen(link)
                    await self._drain(app, pilot, [prepare])
                    self.assertEqual(finished, [], "switched past an unread warning")
                    self.assertIsInstance(app.screen, ab.TrailJumpConfirmScreen)
                    self.assertIn(
                        "block_scalar",
                        self._dialog_text(app, app.screen.query_one(
                            "#trail_jump_dialog")))
                    await pilot.press("enter")              # Switch
                    await self._drain(app, pilot)
                    self.assertEqual([j.session for j in finished], ["aitasks"])
                    self.assertEqual(app._trail_jump_unread, {})

        self._run(go())

    def test_a_retry_rederives_compatibility_and_keeps_only_notices(self):
        """Paused: a one-time notice AND an "older framework" warning. Before
        the retry the target is upgraded, so the retry's own prepare says
        launch=True with no warnings. The retry must show the notice, must NOT
        replay the stale compatibility warning, and must launch."""
        ab = self.ab
        link = linked_trail()
        finished = []
        notice = ("proj_y: tmux.default_session is unusable (block_scalar); "
                  "started session 'aitasks'")
        stale = "proj_y runs an older aitasks without trail jumps — OLDMARK"

        async def go():
            prepare = GatedCalls()
            prepare.add(self.ts.TrailJump(link, session="aitasks", launch=False,
                                          warnings=(stale,), notices=(notice,)))
            prepare.add(self.ts.TrailJump(link, session="aitasks", launch=True))
            discover = GatedCalls()
            discover.add(([], []))
            p1, p2 = self._jump_patches(prepare,
                                        lambda j: finished.append(j) or [])
            with p1, p2, patch.object(self.ts, "discover_trails", discover):
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 48)) as pilot:
                    await pilot.pause()
                    await self._open_modal(app, pilot, link)
                    await pilot.press("enter")
                    await pilot.pause()
                    app.action_trail_select()
                    await pilot.pause()
                    prepare._gates[0][0].set()              # paused under it
                    for _ in range(5):
                        await pilot.pause()
                    discover.release_all()
                    await self._drain(app, pilot)
                    app._on_linked_trail_chosen(link)       # target upgraded
                    await self._drain(app, pilot, [prepare])
                    self.assertIsInstance(app.screen, ab.TrailJumpConfirmScreen)
                    shown = self._dialog_text(
                        app, app.screen.query_one("#trail_jump_dialog"))
                    self.assertIn("block_scalar", shown)
                    self.assertNotIn("OLDMARK", shown)
                    await pilot.press("enter")              # Switch
                    await self._drain(app, pilot)
                    self.assertEqual([j.launch for j in finished], [True])

        self._run(go())

    def test_a_paused_compatibility_warning_alone_is_not_replayed(self):
        """With no one-time notice there is nothing to carry: an upgraded
        target's retry goes straight to finish, launching."""
        ab = self.ab
        link = linked_trail()
        finished = []

        async def go():
            prepare = GatedCalls()
            prepare.add(self.ts.TrailJump(link, session="ysess", launch=False,
                                          warnings=("OLDMARK",)))
            prepare.add(self.ts.TrailJump(link, session="ysess", launch=True))
            discover = GatedCalls()
            discover.add(([], []))
            p1, p2 = self._jump_patches(prepare,
                                        lambda j: finished.append(j) or [])
            with p1, p2, patch.object(self.ts, "discover_trails", discover):
                app = ab.KanbanApp()
                async with app.run_test(size=(200, 48)) as pilot:
                    await pilot.pause()
                    await self._open_modal(app, pilot, link)
                    await pilot.press("enter")
                    await pilot.pause()
                    app.action_trail_select()
                    await pilot.pause()
                    prepare._gates[0][0].set()
                    for _ in range(5):
                        await pilot.pause()
                    discover.release_all()
                    await self._drain(app, pilot)
                    self.assertEqual(app._trail_jump_unread, {})
                    app._on_linked_trail_chosen(link)
                    await self._drain(app, pilot, [prepare])
                    self.assertNotIsInstance(app.screen, ab.TrailJumpConfirmScreen)
                    self.assertEqual([(j.launch, j.to_confirm) for j in finished],
                                     [(True, ())])

        self._run(go())


class ByTrailNoOverlayTests(ByTrailTestBase):
    """t2335_3 post-phase (board_render_parity_test): the highlight overlay
    lives in the renderer and the cards this view shares with `ait trails`,
    and the board has no entry point for it. Without a highlight every card
    is label-for-label and border-for-border what it was, through every
    refresh; and the comparison is shown to be able to fail."""

    @staticmethod
    def _card_snapshot(app, ab) -> list:
        """`(member ref, every label text, border style)` per trail card."""
        rows = []
        for card in app.query(ab.TaskCard):
            if getattr(card, "trail_entry", None) is None:
                continue
            rows.append((card.trail_entry.get("task"),
                         tuple(_label_texts(card, "Label")),
                         card.styles.border_top[0]))
        return rows

    def _assert_no_overlay(self, app, ab):
        self.assertEqual(len(app.query(".trail-overlay")), 0)
        for card in app.query(ab.TaskCard):
            view = getattr(card, "trail_view", None)
            if view is None:
                continue
            self.assertIsNone(view.overlay)
            self.assertNotEqual(card.styles.border_top[0], "heavy")
            for text in _label_texts(card, "Label"):
                for glyph in ("★", "»", "›"):
                    self.assertNotIn(glyph, text)
        for session in app._trail_sessions.values():
            self.assertEqual(session.highlight, ())
            self.assertIsNone(session.overlay)
            self.assertIsNone(session.overlay_states)

    def test_the_board_has_no_overlay_entry_point(self):
        ab = self.ab
        actions = {b.action for b in ab.KanbanApp.BINDINGS}
        self.assertNotIn("trail_overlay_clear", actions)
        self.assertFalse(hasattr(ab.KanbanApp, "action_trail_overlay_clear"))
        self.assertFalse(hasattr(ab.KanbanApp, "_consume_pending_overlay"))
        board_src = (Path(ab.__file__)).read_text(encoding="utf-8")
        for needle in ("--highlight", "initial_highlight", "_pending_overlay",
                       "_invalidate_overlay", "trail_overlay_clear",
                       "TRAIL_OVERLAY_BINDINGS", "launch_or_focus_trails("):
            self.assertNotIn(needle, board_src, needle)

    def test_cards_are_unchanged_without_a_highlight(self):
        ab = self.ab

        async def go():
            app = ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                member, local_id = _first_parent(app)
                doc = _xdep_doc([local_id, "9001", "99999"],
                                ["otherproj#3"])
                await self._enter_synthetic_bytrail(app, pilot, doc)
                await self._settle(pilot)
                self._assert_no_overlay(app, ab)
                baseline = self._card_snapshot(app, ab)
                self.assertEqual(len(baseline), 4)
                # every in-memory refresh path keeps the cards as they were
                await pilot.press("r")
                await self._settle(pilot)
                self._assert_no_overlay(app, ab)
                self.assertEqual(self._card_snapshot(app, ab), baseline)
                app._rerender_trail()
                await self._settle(pilot)
                self.assertEqual(self._card_snapshot(app, ab), baseline)
                # the in-place path is a no-op here too
                cards = [id(c) for c in app.query(ab.TaskCard)]
                app._refresh_trail_overlay()
                await self._settle(pilot)
                self._assert_no_overlay(app, ab)
                self.assertEqual(self._card_snapshot(app, ab), baseline)
                self.assertEqual([id(c) for c in app.query(ab.TaskCard)],
                                 cards)

                # Positive control: the same renderer DOES change a card once
                # a session carries a highlight, so the equality above can
                # fail. (Nothing on the board sets one; this assigns it.)
                import trail_critical_path as tcp
                session = app._trail_active
                # 9001 is not the focused card, so its idle border shows.
                session.highlight = ("9001",)
                session.overlay_states = {
                    "aitasks#9001": tcp.TaskState(
                        tcp.OPEN, "", "Ready", (), ())}
                app._rerender_trail()
                await self._settle(pilot)
                marked = self._card_snapshot(app, ab)
                self.assertNotEqual(marked, baseline)
                first = next(row for row in marked
                             if row[0] == "aitasks#9001")
                # (freshness is still being checked in this synthetic entry)
                self.assertIn("★ highlighted · next? (checking…)", first[1])
                self.assertEqual(first[2], "heavy")
                session.highlight = ()
                session.overlay_states = None
                session.overlay = None
                app._rerender_trail()
                await self._settle(pilot)
                self.assertEqual(self._card_snapshot(app, ab), baseline)
                self._assert_no_overlay(app, ab)

        self._run(go())


if __name__ == "__main__":
    unittest.main()
