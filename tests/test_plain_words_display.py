"""The saved plain-words description on the board and trails task details.

The store (`lib/plain_words_store.py`, contract
`aidocs/framework/plain_words_store.md`) decides whether an entry is current;
these tests cover what the two displays make of it:

* **The display helper** — `display_entry` (state label, mark, refresh hint),
  `task_id_for_file` (identity from the file's LOCATION: the board's filename
  parser reads `t42_2026_release.md` as child 42_2026, the store as task 42),
  and `display_for_task_file`, which binds an entry to the task the surface
  SHOWS: absent first (no record → nothing read, nothing shown), the active
  file the store resolves (archived copies and aliases), and the displayed
  object's incarnation (a task object from before a delete-and-recreate).
* **The board's Task Detail** — the section lives inside `#md_view`, above the
  body, expanded, so it scrolls with the body instead of taking rows from a
  dialog with none to spare; the geometry test pins that at 120x40 with a
  long description. Hidden in the Plan view.
* **The trail detail modal** — a plain `Text` block after the task header; the
  host resolves the entry (C2) for a live task only.

Records are written with the store's own cores (`_inputs_lines` / `_save_lines`)
against real task files, so every verdict is the production one.

Run: python3 -m pytest tests/test_plain_words_display.py -v
"""

from __future__ import annotations

import asyncio
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tests" / "lib"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "board"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))

import board_fixture as bf  # noqa: E402
import plain_words_store as pws  # noqa: E402
import task_yaml  # noqa: E402

CREATED = "2026-01-01 10:00"
TEXT = "Goal: make the widget faster.\n\nWhat changes: it opens at once.\n"
BRACKETS = "Goal: keep [bold]x[/bold] and [red]y literal.\n"
PLAN = "---\nTask: x\n---\n\n# Plan\n\n1. Do it.\n"


def task_raw(created=CREATED, body="## Goal\n\nShip it.\n"):
    return f"---\nstatus: Ready\ncreated_at: {created}\n---\n\n{body}"


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def save(root, tid, text=TEXT, **inputs):
    """Save a record through the store's own cores; returns the store answer."""
    lines = pws._inputs_lines(str(root), tid, **inputs)
    basis = next(line[len("BASIS:"):] for line in lines if line.startswith("BASIS:"))
    out = pws._save_lines(str(root), tid, basis, "shadow", None, text)
    assert out and out[0].startswith("SAVED:"), out
    return out[0]


def entry(state, reasons=(), text="T"):
    return pws.Entry(state, tuple(reasons), text, None, None, None)


# --- the helper ------------------------------------------------------------------

class TaskIdForFileTests(unittest.TestCase):

    def test_location_decides_the_id(self):
        cases = {
            "aitasks/t42/t42_1_login.md": "42_1",
            "aitasks/t42_2026_release.md": "42",   # parent, not child 42_2026
            "aitasks/t42_1_misplaced.md": "42",    # child-shaped name, parent dir
            "aitasks/archived/t43_x.md": "43",
            "aitasks/archived/t9/t9_1_x.md": "9_1",
            "aitasks/t42/t43_x.md": None,          # inside another parent's dir
            "aitasks/README.md": None,
            "aitasks/t42/notes.txt": None,
        }
        for path, expected in cases.items():
            with self.subTest(path=path):
                self.assertEqual(pws.task_id_for_file(path), expected)

    def test_the_board_parser_disagrees_on_a_numeric_prefix_parent(self):
        """The reason identity comes from the location: the filename parser the
        board's cards use reads this parent as a child."""
        from topic_semantics import parse_task_filename
        self.assertEqual(parse_task_filename("t42_2026_release.md")[0], "t42_2026")
        self.assertEqual(pws.task_id_for_file("aitasks/t42_2026_release.md"), "42")


class DisplayEntryTests(unittest.TestCase):

    def test_absent_shows_nothing(self):
        self.assertIsNone(pws.display_entry(None))
        self.assertIsNone(pws.display_entry(entry("absent", text=None)))
        self.assertIsNone(pws.display_entry(
            entry("absent", ["other_incarnation"], text=None)))

    def test_fresh_has_no_mark(self):
        d = pws.display_entry(entry("fresh"))
        self.assertEqual((d.state, d.label, d.mark, d.text),
                         ("fresh", "up to date", None, "T"))

    def test_fresh_partial_is_advisory_without_a_refresh_hint(self):
        d = pws.display_entry(entry("fresh", ["plan_partial"]))
        self.assertIn("partly visible plan", d.mark)
        self.assertNotIn(">tr", d.mark)

    def test_stale_names_the_reason_and_the_refresh_route(self):
        d = pws.display_entry(entry("stale", ["plan_appeared", "task_changed"]))
        self.assertEqual(d.label, "out of date")
        self.assertIn(pws.describe_reason("plan_appeared"), d.mark)
        self.assertIn(pws.describe_reason("task_changed"), d.mark)
        self.assertTrue(d.mark.endswith(pws.REFRESH_HINT))

    def test_read_error_says_a_refresh_will_not_help(self):
        d = pws.display_entry(entry("unknown", ["read_error", "task_changed"]))
        self.assertEqual(d.label, "cannot be checked")
        self.assertTrue(d.mark.endswith(pws.READ_ERROR_HINT))
        self.assertNotIn(">tr", d.mark)

    def test_unknown_without_text_shows_the_mark_alone(self):
        d = pws.display_entry(entry("unknown", ["record_unreadable"], text=None))
        self.assertIsNone(d.text)
        self.assertIn(pws.describe_reason("record_unreadable"), d.mark)
        self.assertTrue(d.mark.endswith(pws.REFRESH_HINT))

    def test_every_reason_has_plain_wording(self):
        for reason in pws.UNKNOWN_REASONS + pws.STALE_REASONS + ("plan_partial",):
            with self.subTest(reason=reason):
                self.assertIn(reason, pws.REASON_TEXT)


class CreatedAtConventionTests(unittest.TestCase):

    def test_created_at_of_matches_the_store_on_the_same_text(self):
        for value in ("2026-01-01 10:00", "2026-01-01 10:00:00", "'quoted'"):
            with self.subTest(value=value):
                raw = task_raw(created=value)
                meta = task_yaml.parse_frontmatter(raw)[0]
                self.assertEqual(pws.created_at_of(meta), pws._created_at(raw))

    def test_missing_created_at_is_empty(self):
        self.assertEqual(pws.created_at_of({}), "")
        self.assertEqual(pws.created_at_of(None), "")


class DisplayForTaskFileTests(unittest.TestCase):

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="pw_display_"))
        (self.root / "aitasks").mkdir()
        (self.root / "aiplans").mkdir()

    def tearDown(self):
        for dirpath, dirnames, _ in os.walk(self.root):
            for d in dirnames:
                try:
                    os.chmod(os.path.join(dirpath, d), 0o755)
                except OSError:
                    pass
        shutil.rmtree(self.root, ignore_errors=True)

    def show(self, path, created=CREATED):
        return pws.display_for_task_file(self.root, path, created)

    def test_fresh_record_is_shown(self):
        path = write(self.root / "aitasks/t7_x.md", task_raw())
        save(self.root, "7")
        d = self.show(path)
        self.assertEqual((d.state, d.mark, d.text), ("fresh", None, TEXT))

    def test_no_record_shows_nothing(self):
        path = write(self.root / "aitasks/t7_x.md", task_raw())
        self.assertIsNone(self.show(path))

    def test_stale_after_a_plan_appears(self):
        path = write(self.root / "aitasks/t7_x.md", task_raw())
        save(self.root, "7")
        write(self.root / "aiplans/p7_x.md", PLAN)
        d = self.show(path)
        self.assertEqual(d.label, "out of date")
        self.assertIn(pws.describe_reason("plan_appeared"), d.mark)
        self.assertIn(">tr", d.mark)

    def test_partial_capture_is_fresh_with_an_advisory_mark(self):
        path = write(self.root / "aitasks/t7_x.md", task_raw())
        save(self.root, "7", capture=True, capture_text="1. Do it.\n", partial=True)
        d = self.show(path)
        self.assertEqual(d.state, "fresh")
        self.assertIn("partly visible", d.mark)

    def test_unreadable_record_shows_the_mark_alone(self):
        path = write(self.root / "aitasks/t7_x.md", task_raw())
        write(self.root / ".aitask-plainwords/7/record.json", "{not json")
        d = self.show(path)
        self.assertEqual(d.state, "unknown")
        self.assertIsNone(d.text)
        self.assertIn(pws.describe_reason("record_unreadable"), d.mark)

    def test_numeric_prefix_parent_reads_its_own_record(self):
        path = write(self.root / "aitasks/t42_2026_release.md", task_raw())
        save(self.root, "42")
        self.assertEqual(self.show(path).text, TEXT)

    def test_archived_copy_with_a_leftover_record_shows_nothing(self):
        """Archival may succeed while the prune fails; the leftover must not
        surface for the archived file."""
        active = write(self.root / "aitasks/t43_x.md", task_raw())
        save(self.root, "43")
        archived = self.root / "aitasks/archived/t43_x.md"
        archived.parent.mkdir(parents=True)
        active.rename(archived)
        self.assertTrue((self.root / ".aitask-plainwords/43/record.json").exists())
        self.assertIsNone(self.show(archived))

    def test_archived_child_shows_nothing(self):
        active = write(self.root / "aitasks/t9/t9_1_x.md", task_raw())
        save(self.root, "9_1")
        archived = self.root / "aitasks/archived/t9/t9_1_x.md"
        archived.parent.mkdir(parents=True)
        active.rename(archived)
        self.assertIsNone(self.show(archived))

    def test_a_task_dir_alias_reads_the_same_record(self):
        write(self.root / "aitasks/t42_2026_release.md", task_raw())
        save(self.root, "42")
        (self.root / "alias").mkdir()
        (self.root / "alias/aitasks").symlink_to(self.root / "aitasks")
        d = self.show(self.root / "alias/aitasks/t42_2026_release.md")
        self.assertEqual(d.text, TEXT)

    def test_a_foreign_file_with_the_same_id_shows_nothing(self):
        write(self.root / "aitasks/t7_x.md", task_raw())
        save(self.root, "7")
        foreign = write(self.root / "elsewhere/t7_x.md", task_raw())
        self.assertIsNone(self.show(foreign))

    def test_a_stale_task_object_after_recreation_shows_nothing(self):
        path = write(self.root / "aitasks/t9/t9_1_x.md", task_raw(created="X1"))
        save(self.root, "9_1", text="Goal: the first child.\n")
        self.assertEqual(self.show(path, "X1").text, "Goal: the first child.\n")
        # Deleted and recreated at the same path, with a new record.
        path.unlink()
        write(path, task_raw(created="Y2", body="## Goal\n\nAnother.\n"))
        save(self.root, "9_1", text="Goal: the second child.\n")
        self.assertIsNone(self.show(path, "X1"),
                          "the old object must not show the new child's text")
        self.assertEqual(self.show(path, "Y2").text, "Goal: the second child.\n")

    def test_recreated_task_with_only_the_old_record_shows_nothing(self):
        path = write(self.root / "aitasks/t9/t9_1_x.md", task_raw(created="X1"))
        save(self.root, "9_1")
        path.unlink()
        write(path, task_raw(created="Y2"))
        self.assertIsNone(self.show(path, "X1"))   # object ≠ live file
        self.assertIsNone(self.show(path, "Y2"))   # record is other_incarnation

    def test_absent_first_reads_no_task_lookup(self):
        path = write(self.root / "aitasks/t7_x.md", task_raw())
        with mock.patch.object(pws, "find_task", wraps=pws.find_task) as spy:
            self.assertIsNone(self.show(path))
        spy.assert_not_called()

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0,
                     "root ignores directory permissions")
    def test_lookup_error_without_a_record_shows_nothing(self):
        path = write(self.root / "aitasks/t9/t9_1_x.md", task_raw())
        os.chmod(self.root / "aitasks/t9", 0)
        self.assertIsNone(self.show(path))

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0,
                     "root ignores directory permissions")
    def test_lookup_error_with_a_record_is_unknown(self):
        path = write(self.root / "aitasks/t9/t9_1_x.md", task_raw())
        save(self.root, "9_1")
        os.chmod(self.root / "aitasks/t9", 0)
        d = self.show(path)
        self.assertEqual(d.state, "unknown")
        self.assertTrue(d.mark.endswith(pws.READ_ERROR_HINT))

    def test_never_raises(self):
        path = write(self.root / "aitasks/t7_x.md", task_raw())
        save(self.root, "7")
        with mock.patch.object(pws, "record_verdict", side_effect=RuntimeError("x")):
            d = self.show(path)
        self.assertEqual((d.state, d.text), ("unknown", None))


# --- the board's Task Detail -------------------------------------------------------

LONG_TEXT = "\n\n".join(
    f"{part}: " + " ".join(["a plain sentence about the task"] * 25)
    for part in ("Goal", "What changes", "Approach"))


class BoardTestBase(bf.FixtureBoardTestBase, unittest.TestCase):

    def setUp(self):
        super().setUp()
        self.addCleanup(shutil.rmtree, self.tree / ".aitask-plainwords",
                        ignore_errors=True)

    def _run(self, coro):
        return asyncio.run(coro)

    def _task(self, name="t9700_pw_detail.md", created=CREATED, record=None,
              body="## Goal\n\nBODY-MARKER of the task.\n"):
        """A real task file in the fixture tree (and optionally its record),
        parsed by the production parser."""
        path = write(self.tree / "aitasks" / name, task_raw(created, body))
        self.addCleanup(path.unlink, missing_ok=True)
        if record is not None:
            save(self.tree, pws.task_id_for_file(path), text=record)
        return self.ab.Task.from_text(path, path.read_text(encoding="utf-8"))

    def _plan_for(self, name):
        path = write(self.tree / "aiplans" / name, PLAN)
        self.addCleanup(path.unlink, missing_ok=True)
        return path

    async def _open(self, app, pilot, task):
        app.push_screen(self.ab.make_task_detail_screen(task, app.manager))
        await pilot.pause()
        await pilot.pause()
        return app.screen

    @staticmethod
    def _frame(app) -> str:
        return "\n".join(strip.text for strip
                         in app.screen._compositor.render_strips(app.screen.size))


class BoardSectionTests(BoardTestBase):

    def test_no_record_mounts_no_section(self):
        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                screen = await self._open(app, pilot, self._task())
                self.assertFalse(screen.query("#sec_plain_words"))
        self._run(go())

    def test_fresh_section_is_expanded_above_the_body(self):
        from textual.widgets import Collapsible, Markdown

        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                screen = await self._open(app, pilot, self._task(record=TEXT))
                section = screen.query_one("#sec_plain_words", Collapsible)
                self.assertFalse(section.collapsed)
                self.assertEqual(section.title, "Plain words")
                md_view = screen.query_one("#md_view")
                children = list(md_view.children)
                self.assertIs(children[0], section)
                self.assertIsInstance(children[1], Markdown)
                self.assertFalse(screen.query(".plain-words-mark"))
                self.assertIn("What changes: it opens at once.", self._frame(app))
        self._run(go())

    def test_stale_section_carries_the_mark(self):
        from textual.widgets import Collapsible

        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                task = self._task(name="t9701_pw_stale.md", record=TEXT)
                self._plan_for("p9701_pw_stale.md")   # plan_appeared
                screen = await self._open(app, pilot, task)
                section = screen.query_one("#sec_plain_words", Collapsible)
                self.assertEqual(section.title, "Plain words — out of date")
                self.assertTrue(screen.query(".plain-words-mark"))
                frame = self._frame(app)
                self.assertIn("It is out of date", frame)
                self.assertIn(">tr", frame)
        self._run(go())

    def test_brackets_render_literally(self):
        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                await self._open(app, pilot, self._task(record=BRACKETS))
                self.assertIn("keep [bold]x[/bold] and [red]y literal",
                              self._frame(app))
        self._run(go())

    def test_numeric_prefix_parent_shows_its_own_record(self):
        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                task = self._task(name="t9742_2026_release.md",
                                  record="Goal: ship the 2026 release.\n")
                await self._open(app, pilot, task)
                self.assertIn("Goal: ship the 2026 release.", self._frame(app))
        self._run(go())

    def test_archived_task_object_shows_no_section(self):
        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                live = self._task(record=TEXT)   # leaves a record for 9700
                archived = self.ab.Task.from_text(
                    live.filepath, live.filepath.read_text(encoding="utf-8"),
                    archived=True)
                screen = await self._open(app, pilot, archived)
                self.assertFalse(screen.query("#sec_plain_words"))
        self._run(go())

    def test_stale_task_object_after_recreation_shows_no_section(self):
        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                old = self._task(created="2026-01-01 10:00", record=TEXT)
                # Recreated at the same path with a new incarnation and record.
                write(old.filepath, task_raw("2026-02-02 11:00"))
                save(self.tree, "9700", text="Goal: the new task.\n")
                screen = await self._open(app, pilot, old)
                self.assertFalse(screen.query("#sec_plain_words"))
        self._run(go())

    def test_hidden_in_the_plan_view(self):
        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                task = self._task(name="t9702_pw_plan.md", record=TEXT)
                self._plan_for("p9702_pw_plan.md")
                screen = await self._open(app, pilot, task)
                section = screen.query_one("#sec_plain_words")
                screen.toggle_view()
                await pilot.pause()
                self.assertFalse(section.display)
                screen.toggle_view()
                await pilot.pause()
                self.assertTrue(section.display)
        self._run(go())

    def test_no_manager_still_reads_through_the_provider(self):
        """The provider is bound by the board factory, not derived from the
        manager, so a manager-less (read-only) screen shows it too."""
        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                app.push_screen(self.ab.make_task_detail_screen(
                    self._task(record=TEXT), None, read_only=True))
                await pilot.pause()
                self.assertTrue(app.screen.query("#sec_plain_words"))
        self._run(go())


class BoardGeometryTests(BoardTestBase):
    """The section takes no fixed rows: a dialog at 120x40 keeps the scroll
    container's geometry, and the body stays reachable by scrolling."""

    async def _measure(self, task):
        from textual.widgets import Markdown
        app = self.ab.KanbanApp()
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            screen = await self._open(app, pilot, task)
            md_view = screen.query_one("#md_view")
            buttons = screen.query_one("#detail_buttons_area")
            region, buttons_top = md_view.region, buttons.region.y
            md_view.scroll_to_widget(screen.query_one("#md_view Markdown", Markdown),
                                     animate=False, top=True)
            await pilot.pause()
            body = screen.query_one("#md_view Markdown", Markdown).region
            return region, buttons_top, md_view.region.overlaps(body)

    def test_long_description_keeps_the_body_reachable(self):
        async def go():
            base = await self._measure(self._task(name="t9710_pw_base.md"))
            with_pw = await self._measure(
                self._task(name="t9711_pw_long.md", record=LONG_TEXT))
            self.assertEqual(with_pw[0], base[0],
                             "the section must not change #md_view's region")
            self.assertLessEqual(with_pw[0].bottom, with_pw[1],
                                 "#md_view must end above the buttons")
            self.assertTrue(with_pw[2], "the body must be reachable by scrolling")
        self._run(go())


# --- the trail detail modal ----------------------------------------------------------

def _wave_doc(ref):
    return {
        "title": "PW trail", "trail_id": "trail-pw",
        "narrative": {"problem_statement": "ps", "recommendation_summary": "rs"},
        "waves": [{
            "wave_id": "w1", "ordinal": 1, "title": "Wave 1", "purpose": "p",
            "entries": [{
                "entry_id": "e1", "task": f"aitasks#{ref}", "topic": f"aitasks#{ref}",
                "position": 1, "classification": "core", "confidence": "high",
                "rationale": "r", "snapshot": {"status": "Ready"},
            }],
        }],
    }


class TrailDetailBlockTests(bf.FixtureBoardTestBase, unittest.TestCase):

    BODY = "DESC-MARKER: the full task body.\n"

    def _screen(self, plain_words):
        task = self.ab.Task.from_text(
            Path("t42_add_login_flow.md"),
            "---\nstatus: Implementing\npriority: high\n---\n" + self.BODY)
        doc = _wave_doc("42")
        return self.ab.TrailDetailScreen(
            doc, [], entry=doc["waves"][0]["entries"][0], wave=doc["waves"][0],
            entry_task=task, plain_words=plain_words)

    def test_block_follows_the_task_header(self):
        text = self._screen(pws.display_entry(entry("fresh", text=TEXT)))._sections().plain
        self.assertIn("Plain words\n", text)
        self.assertLess(text.index("Task t42"), text.index("Plain words"))
        self.assertLess(text.index("Plain words"), text.index("Entry aitasks#42"))
        self.assertIn("What changes: it opens at once.\n", text)
        self.assertNotIn("DESC-MARKER", text, "the body is still not inlined")

    def test_stale_block_carries_the_mark(self):
        pw = pws.display_entry(entry("stale", ["plan_appeared"], text=TEXT))
        text = self._screen(pw)._sections().plain
        self.assertIn("Plain words — out of date\n", text)
        self.assertIn("It is out of date: a plan has appeared since.", text)
        self.assertIn(">tr", text)

    def test_no_display_no_block(self):
        self.assertNotIn("Plain words", self._screen(None)._sections().plain)

    def test_brackets_stay_literal(self):
        pw = pws.display_entry(entry("fresh", text=BRACKETS))
        self.assertIn("keep [bold]x[/bold] and [red]y literal",
                      self._screen(pw)._sections().plain)


class TrailHostWiringTests(BoardTestBase):
    """`_open_trail_entry_detail` resolves the entry for a LIVE task only."""

    async def _open_card(self, app, pilot, view):
        app.active_trail_handle = "art:trail-pw"   # opens the trail session
        app._trail_doc = _wave_doc("9720")
        app._trail_drift = None
        card = SimpleNamespace(trail_entry=app._trail_doc["waves"][0]["entries"][0],
                               trail_view=view, trail_wave=None)
        self.assertTrue(app._open_trail_entry_detail(card))
        await pilot.pause()
        self.assertEqual(type(app.screen).__name__, "TrailDetailScreen")
        return app.screen

    def test_live_task_wires_its_record(self):
        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                task = self._task(name="t9720_pw_trail.md", record=TEXT)
                screen = await self._open_card(app, pilot, SimpleNamespace(
                    task=task, archived_task=None, ghost_kind=""))
                self.assertEqual(screen.plain_words.text, TEXT)
                self.assertIn("Plain words", screen._sections().plain)
        self._run(go())

    def test_numeric_prefix_parent_wires_its_own_record(self):
        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                task = self._task(name="t9721_2026_release.md",
                                  record="Goal: the release.\n")
                screen = await self._open_card(app, pilot, SimpleNamespace(
                    task=task, archived_task=None, ghost_kind=""))
                self.assertEqual(screen.plain_words.text, "Goal: the release.\n")
        self._run(go())

    def test_archived_ghost_gets_none(self):
        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                live = self._task(name="t9722_pw_arch.md", record=TEXT)
                archived = self.ab.Task.from_text(
                    live.filepath, live.filepath.read_text(encoding="utf-8"),
                    archived=True)
                screen = await self._open_card(app, pilot, SimpleNamespace(
                    task=None, archived_task=archived, ghost_kind="archived"))
                self.assertIsNone(screen.plain_words)
                self.assertNotIn("Plain words", screen._sections().plain)
        self._run(go())

    def test_missing_ghost_gets_none(self):
        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                screen = await self._open_card(app, pilot, SimpleNamespace(
                    task=None, archived_task=None, ghost_kind="missing"))
                self.assertIsNone(screen.plain_words)
        self._run(go())

    def test_enter_on_a_real_trail_card_wires_the_record(self):
        """End to end through the By-Trail view: Enter on the card of a live
        fixture task opens the modal with that task's record."""
        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                task = next(t for t in app.manager.task_datas.values()
                            if t.filename.startswith("t9000_"))
                save(self.tree, "9000", text="Goal: the fixture parent.\n")
                app.active_trail_handle = "art:trail-pw"
                app._trail_infos = []
                app._trail_doc = _wave_doc("9000")
                app._trail_error = ""
                app._start_trail_drift = lambda: None
                app._set_base_filter("bytrail")
                for _ in range(4):
                    await pilot.pause()
                app.action_focus_board()
                for _ in range(4):
                    await pilot.pause()
                await pilot.wait_for_scheduled_animations()
                self.assertIs(app._focused_card().task_data, task)
                await pilot.press("enter")
                for _ in range(3):
                    await pilot.pause()
                self.assertEqual(type(app.screen).__name__, "TrailDetailScreen")
                self.assertEqual(app.screen.plain_words.text,
                                 "Goal: the fixture parent.\n")
        self._run(go())



class TaskLocationIdTests(unittest.TestCase):
    """The id trail surfaces use for a task object: its file's location."""

    def test_location_wins_over_the_filename_parser(self):
        from topic_semantics import task_location_id
        cases = {
            "aitasks/t42_2026_release.md": "42",
            "aitasks/t42_1_release.md": "42",       # a parent, not child 42_1
            "aitasks/t42/t42_1_login.md": "42_1",
        }
        for path, expected in cases.items():
            with self.subTest(path=path):
                task = SimpleNamespace(filepath=Path(path),
                                       filename=Path(path).name, metadata={})
                self.assertEqual(task_location_id(task), expected)

    def test_without_a_usable_location_it_keeps_the_filename_parser(self):
        from topic_semantics import task_location_id
        no_path = SimpleNamespace(filename="t42_1_x.md", metadata={})
        self.assertEqual(task_location_id(no_path), "42_1")
        foreign_dir = SimpleNamespace(filepath=Path("aitasks/t9/t42_x.md"),
                                      filename="t42_x.md", metadata={})
        self.assertEqual(task_location_id(foreign_dir), "42")

    def test_trails_app_launches_for_the_location_id(self):
        """`p` / `T` in `ait trails` launch for the focused card's own id."""
        import trails_app
        card = trails_app.TrailTaskCard.__new__(trails_app.TrailTaskCard)
        card.task_data = SimpleNamespace(
            filepath=Path("aitasks/t42_2026_release.md"),
            filename="t42_2026_release.md", metadata={})
        card.is_ghost = False
        host = SimpleNamespace(_focused_card=lambda: card)
        self.assertEqual(trails_app.TrailsApp._live_member_id(host), "42")


class TrailLiveMappingTests(BoardTestBase):
    """Trail references resolve to the task whose FILE has that id, through the
    real By-Trail projection and a real trail card."""

    PARENT = "t9731_2026_release.md"         # task 9731, not child 9731_2026
    ODD_PARENT = "t9732_1_release.md"        # task 9732, not child 9732_1
    CHILD = "t9732/t9732_1_login.md"         # task 9732_1

    def _files(self):
        for name in (self.PARENT, self.ODD_PARENT, self.CHILD):
            path = write(self.tree / "aitasks" / name, task_raw())
            self.addCleanup(path.unlink, missing_ok=True)
        self.addCleanup(shutil.rmtree, self.tree / "aitasks" / "t9732",
                        ignore_errors=True)

    async def _enter_trail(self, app, pilot, ref):
        app.active_trail_handle = "art:trail-pw"
        app._trail_infos = []
        app._trail_doc = _wave_doc(ref)
        app._trail_error = ""
        app._start_trail_drift = lambda: None
        app._set_base_filter("bytrail")
        for _ in range(4):
            await pilot.pause()
        app.action_focus_board()
        for _ in range(4):
            await pilot.pause()
        await pilot.wait_for_scheduled_animations()
        return app._focused_card()

    def test_ids_come_from_the_file_location(self):
        self._files()

        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                ids = {k: v.filename for k, v in app._live_tasks_by_id().items()}
                self.assertEqual(ids.get("9731"), self.PARENT)
                self.assertNotIn("9731_2026", ids)
                self.assertEqual(ids.get("9732"), self.ODD_PARENT)
                self.assertEqual(ids.get("9732_1"), "t9732_1_login.md")
        self._run(go())

    def test_child_reference_reaches_the_child_card(self):
        self._files()

        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                card = await self._enter_trail(app, pilot, "9732_1")
                self.assertEqual(card.task_data.filename, "t9732_1_login.md")
                self.assertTrue(card.is_child)
        self._run(go())

    def test_numeric_prefix_parent_card_shows_its_stale_record(self):
        """Real card, real record, real verdict: the plan appears after the
        description was saved, so the modal says it is out of date and why."""
        self._files()
        save(self.tree, "9731", text="Goal: the release.\n")
        self._plan_for("p9731_2026_release.md")            # plan_appeared

        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(160, 48)) as pilot:
                await pilot.pause()
                card = await self._enter_trail(app, pilot, "9731")
                self.assertIsNotNone(card, "the reference must not be a ghost")
                self.assertFalse(card.is_ghost)
                self.assertEqual(card.task_data.filename, self.PARENT)
                self.assertFalse(card.is_child)
                title = str(card.query_one(".task-title").render())
                self.assertIn("t9731 2026 release", title)
                self.assertNotIn("t9731_2026", title)
                await pilot.press("enter")
                for _ in range(3):
                    await pilot.pause()
                self.assertEqual(type(app.screen).__name__, "TrailDetailScreen")
                pw = app.screen.plain_words
                self.assertEqual((pw.state, pw.text),
                                 ("stale", "Goal: the release.\n"))
                self.assertEqual(app.screen._task_title(), "t9731 2026 release")
                text = app.screen._sections().plain
                self.assertIn("Plain words — out of date\n", text)
                self.assertIn(pws.describe_reason("plan_appeared"), text)
                self.assertIn(">tr", text)
        self._run(go())



class BoardLaunchTargetTests(bf.FixtureBoardTestBase, unittest.TestCase):
    """Pick and Brainstorm, from the focused card and from the detail dialog,
    target the id of the task's FILE. A `MagicMock` app: nothing launches."""

    FILE = "t42_1_release.md"                 # task 42, not child 42_1

    def _task(self):
        return SimpleNamespace(filepath=Path("aitasks") / self.FILE,
                               filename=self.FILE, metadata={})

    def _app(self):
        app = mock.MagicMock()
        app._modal_is_active.return_value = False
        app._focus_existing_agent_window.return_value = False
        app.manager.lock_map = {}
        app._focused_card.return_value = SimpleNamespace(task_data=self._task())
        built = []
        seam = mock.patch.object(self.ab, "build_pick_screen",
                                 lambda root, num: built.append(num))
        seam.start()
        self.addCleanup(seam.stop)
        return app, built

    def test_pick_from_the_card(self):
        app, built = self._app()
        self.ab.KanbanApp.action_pick_task(app)
        self.assertEqual(built, ["42"])
        app._focus_existing_agent_window.assert_called_once_with("42")
        app.run_aitask_pick.assert_called_once_with(self.FILE, "42")

    def test_pick_from_the_detail_dialog(self):
        app, built = self._app()
        self.ab.KanbanApp._on_detail_result(app, self._task(), "pick")
        self.assertEqual(built, ["42"])
        app.run_aitask_pick.assert_called_once_with(self.FILE, "42")

    def test_brainstorm_from_the_card_and_the_detail_dialog(self):
        app, _ = self._app()
        self.ab.KanbanApp.action_brainstorm_task(app)
        self.ab.KanbanApp._on_detail_result(app, self._task(), "brainstorm")
        self.assertEqual(app._launch_brainstorm.call_args_list,
                         [mock.call("42", self.FILE)] * 2)

    def test_the_pick_worker_launches_the_id_it_is_given(self):
        """`run_aitask_pick` runs the resolved id; without one it parses the
        filename, as before."""
        calls = []
        app = mock.MagicMock()
        worker = self.ab.KanbanApp.run_aitask_pick
        worker = getattr(worker, "__wrapped__", worker)
        with mock.patch.object(self.ab, "find_terminal", return_value="term"), \
                mock.patch.object(self.ab, "spawn_in_terminal",
                                  lambda term, argv: calls.append(argv[-1])):
            asyncio.run(worker(app, self.FILE, "42"))
            asyncio.run(worker(app, self.FILE))
        self.assertEqual(calls, ["42", "42_1"])


if __name__ == "__main__":
    unittest.main()
