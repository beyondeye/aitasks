"""Five-level priority in the board (t2523).

Priority widened from three values to five (`low`, `medium-low`, `medium`,
`medium-high`, `high`). The board's detail-screen row is one line high
(`CycleField { height: 1 }`), and the full five-option row is 73 cells -- wider
than the ~51 content cells of the dialog at 80 columns -- so without the
adaptive layout `medium-high` and `high` were clipped away even when selected.

What is load-bearing here, and why it is tested the way it is:

* **Only a composited strip is evidence of visibility.** `render().plain` stays
  fully populated when the parent clips the widget, so the screen tests read
  the compositor's strips (`tests/test_board_detail_followup_kind.py`).
* **Measured width == drawn width.** `_layout` returns one segment list that
  drives render, measurement and click mapping; the unit tests pin the sum of
  segment widths to `render()`'s plain length for every layout.
* **A mouse click never strands the row without controls.** At any width
  >= `max(len(opt)) + 4` (15 for priority) every value keeps both arrows, so
  consecutive clicks can walk through every value. The 44-column click test
  re-reads the arrow offsets from the live layout after every step.
* **Inert cells stay inert.** In a compact layout only the arrows act; a click
  on the label, the value, the counter or the padding changes nothing.
* **Non-adaptive fields are unchanged.** Effort / Status / Type keep the
  original full row and click mapping.
"""

from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tests" / "lib"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "board"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))

import board_fixture as bf  # noqa: E402
from task_levels import (  # noqa: E402
    LEVELS_ASCENDING, PRIORITY_LEVELS, PRIORITY_LEVELS_ASCENDING,
)

MED = "t9200_med.md"

PRIORITY_TOPOLOGY = (
    bf.FixtureTask(task_id="9200", col="c0", idx=10, slug="med",
                   extra={"priority": "medium"}),
    bf.FixtureTask(task_id="9201", col="c0", idx=20, slug="mhi",
                   extra={"priority": "medium-high"}),
    bf.FixtureTask(task_id="9202", col="c1", idx=10, slug="mlo",
                   extra={"priority": "medium-low"}),
)


def _priority_field(ab, current="medium"):
    """The board's CycleField, reached through the fixture's board module."""
    return ab.CycleField("Priority", list(PRIORITY_LEVELS_ASCENDING),
                         current, "priority", id="cf_priority", adaptive=True)


def _plain(segs) -> str:
    return "".join(s.text for s in segs)


class _BoardBase(bf.FixtureBoardTestBase):
    FIXTURE_TASKS = PRIORITY_TOPOLOGY

    def _run(self, coro):
        return asyncio.run(coro)

    @staticmethod
    async def _settle(pilot, times=5):
        for _ in range(times):
            await pilot.pause()
        await pilot.wait_for_scheduled_animations()
        await pilot.pause()

    @staticmethod
    def _row_text(app, field) -> str:
        """The composited text of the field's row, clipped as drawn."""
        region = field.content_region
        strips = app.screen._compositor.render_strips(app.screen.size)
        line = strips[region.y].text
        return line[region.x:region.x + region.width]

    async def _open(self, app, pilot, filename=MED):
        task = app.manager.task_datas.get(filename)
        self.assertIsNotNone(task)
        app.push_screen(self.ab.make_task_detail_screen(task, app.manager))
        await self._settle(pilot)
        return app.screen.query_one("#cf_priority")


# --- 1. pure layout ---------------------------------------------------------


class PriorityLayoutTests(_BoardBase, unittest.TestCase):
    """App-free: `_layout(width)` is a pure function of the options, the
    selection and the width."""

    FULL = 73

    def test_full_row_width_is_the_whole_drawn_row(self):
        field = _priority_field(self.ab)
        full = field._layout(0)
        self.assertEqual(len(_plain(full)), self.FULL,
                         "the full row includes label, separators and arrows, "
                         "not just the padded options")

    def test_measured_width_equals_rendered_width(self):
        """Every layout and selection: the segment sum IS what render() draws."""
        from rich.text import Text
        for value in PRIORITY_LEVELS:
            field = _priority_field(self.ab, value)
            for width in range(0, self.FULL + 5):
                segs = field._layout(width)
                markup = "".join(s.markup for s in segs)
                with self.subTest(value=value, width=width):
                    self.assertEqual(Text.from_markup(markup).plain,
                                     _plain(segs))
                    if width > 0:
                        self.assertLessEqual(len(_plain(segs)), width)

    def test_breakpoints(self):
        field = _priority_field(self.ab, "medium-high")
        self.assertEqual(len(_plain(field._layout(73))), 73, "full at 73")
        tiers = []
        prev = None
        for width in range(72, 0, -1):
            segs = field._layout(width)
            sig = tuple(s.target for s in segs), len(_plain(segs))
            if sig != prev:
                tiers.append((width, _plain(segs)))
                prev = sig
        widths = [w for w, _ in tiers]
        texts = [t for _, t in tiers]
        self.assertEqual(texts[0], "  Priority:  ◀ medium-high ▶  4/5")
        self.assertEqual(texts[1], "  Priority:  ◀ medium-high ▶")
        self.assertEqual(texts[2], "◀ medium-high ▶")
        self.assertEqual(texts[3], "medium-high")
        # Each tier switches exactly when it stops fitting.
        self.assertEqual(widths[1], len(texts[0]) - 1)
        self.assertEqual(widths[2], len(texts[1]) - 1)
        self.assertEqual(widths[3], len(texts[2]) - 1)
        self.assertEqual(widths[4], len(texts[3]) - 1)
        self.assertEqual(_plain(field._layout(3)), "me…")

    def test_selected_value_always_present(self):
        for value in PRIORITY_LEVELS:
            field = _priority_field(self.ab, value)
            for width in range(1, 90):
                text = _plain(field._layout(width))
                with self.subTest(value=value, width=width):
                    if width >= len(value):
                        self.assertIn(value, text)
                    else:
                        self.assertTrue(text.endswith("…"))
                        self.assertTrue(value.startswith(text[:-1]))

    def test_arrows_survive_at_every_width_from_15(self):
        """Stability property: a click can never strand the row."""
        floor = max(len(v) for v in PRIORITY_LEVELS) + 4
        self.assertEqual(floor, 15)
        for value in PRIORITY_LEVELS:
            field = _priority_field(self.ab, value)
            for width in range(floor, 81):
                targets = [s.target for s in field._layout(width)]
                with self.subTest(value=value, width=width):
                    self.assertIn("prev", targets)
                    self.assertIn("next", targets)

    def test_compact_value_label_counter_are_inert(self):
        field = _priority_field(self.ab, "medium-high")
        segs = field._layout(40)
        for seg in segs:
            if seg.target is not None:
                self.assertIn(seg.target, ("prev", "next"),
                              "compact layouts expose only the arrows")

    def test_click_mapping_follows_the_segments(self):
        field = _priority_field(self.ab, "medium-high")
        field._avail_width = lambda: 40   # instance override: compact tier 2
        text = _plain(field._layout(40))
        self.assertEqual(field._option_index_at(text.index("◀")), -1)
        self.assertEqual(field._option_index_at(text.index("▶")), -2)
        for label in ("Priority", "medium-high", "4/5"):
            self.assertIsNone(field._option_index_at(text.index(label)), label)
        self.assertIsNone(field._option_index_at(len(text) + 2))


class NonAdaptiveUnchangedTests(_BoardBase, unittest.TestCase):
    """Effort / Status / Type keep the original full row and click mapping."""

    def test_render_and_mapping_ignore_width(self):
        field = self.ab.CycleField("Effort", list(LEVELS_ASCENDING), "medium", "effort")
        field._avail_width = lambda: 10
        self.assertEqual(
            field.render(),
            "  Effort:  [dim]◀[/]  low  | [bold reverse] medium [/] |  high  "
            "[dim]▶[/]")
        prefix = len("  Effort:  ◀ ")
        self.assertEqual(field._option_index_at(prefix - 2), -1)
        self.assertEqual(field._option_index_at(prefix), 0)


# --- 2. board colours -------------------------------------------------------


class PriorityBorderColourTests(_BoardBase, unittest.TestCase):

    def test_five_distinct_colours_and_gray_fallback(self):
        TaskCard = self.ab.TaskCard

        class _Stub:
            _PRIORITY_BORDER_COLORS = TaskCard._PRIORITY_BORDER_COLORS

            def __init__(self, priority):
                self.task_data = type("T", (), {"metadata": (
                    {} if priority is None else {"priority": priority})})()

        colours = {p: TaskCard._priority_border_color(_Stub(p))
                   for p in PRIORITY_LEVELS}
        self.assertEqual(len(set(colours.values())), 5, colours)
        self.assertEqual(colours["high"], "red")
        self.assertEqual(colours["medium"], "yellow")
        self.assertEqual(colours["low"], "gray")
        self.assertEqual(TaskCard._priority_border_color(_Stub(None)), "gray")
        self.assertEqual(TaskCard._priority_border_color(_Stub("urgent")), "gray")


# --- 3. the real board, composited -------------------------------------------


class PriorityScreenTests(_BoardBase, bf.PristineTreeMixin, unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._snapshot_pristine()

    def _cycle_by_keys(self, width):
        out = {}

        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(width, 40)) as pilot:
                await self._settle(pilot)
                field = await self._open(app, pilot)
                app.set_focus(field)
                await self._settle(pilot)
                rows = []
                for _ in range(2):
                    await pilot.press("right")
                    await self._settle(pilot)
                    rows.append((field.current_value, self._row_text(app, field)))
                out["rows"] = rows
                app.screen.save_changes()
                await self._settle(pilot)

        self._run(go())
        return out["rows"]

    def test_save_records_the_users_confirmation(self):
        out = {}
        # On disk, because Save reloads the file before it applies the edit.
        path = next(p for p in self._pristine if p.name == MED)
        text = path.read_text(encoding="utf-8")
        seeded = text.replace("priority: medium\n",
                              "priority: medium\npriority_reasons: [cleanup]\n"
                              "priority_explanation: old words\n", 1)
        self.assertNotEqual(seeded, text)
        path.write_text(seeded, encoding="utf-8")

        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(80, 40)) as pilot:
                await self._settle(pilot)
                field = await self._open(app, pilot)
                task = app.screen.task_data
                self.assertEqual(task.metadata["priority_reasons"], ["cleanup"])
                app.set_focus(field)
                await pilot.press("right")
                await self._settle(pilot)
                app.screen.save_changes()
                await self._settle(pilot)
                out["text"] = task.filepath.read_text(encoding="utf-8")

        self._run(go())
        lines = out["text"].splitlines()
        at = next(i for i, l in enumerate(lines) if l.startswith("priority: "))
        self.assertEqual(lines[at], "priority: medium-high")
        self.assertRegex(lines[at + 1],
                         r"^priority_changed_at: \d{13}-[0-9a-f]{8}$")
        self.assertRegex(lines[at + 2],
                         r"^priority_verified_at: '?\d{4}-\d\d-\d\d \d\d:\d\d'?$")
        self.assertNotIn("priority_reasons", out["text"])
        self.assertNotIn("old words", out["text"])

    def test_save_leaves_the_file_uncommitted_and_revert_restores_it(self):
        out = {}

        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(80, 40)) as pilot:
                await self._settle(pilot)
                field = await self._open(app, pilot)
                task = app.screen.task_data
                committed = task.filepath.read_text(encoding="utf-8")
                app.set_focus(field)
                await pilot.press("right")
                await self._settle(pilot)
                app.screen.save_changes()
                await self._settle(pilot)
                saved = task.filepath.read_text(encoding="utf-8")
                await self._open(app, pilot)
                app.screen.revert_task()
                await self._settle(pilot)
                out.update(committed=committed, saved=saved, task=task,
                           reverted=task.filepath.read_text(encoding="utf-8"))

        self._run(go())
        self.assertIn("priority_verified_at", out["saved"])
        # Revert restores the committed version, so Save had not committed.
        self.assertEqual(out["reverted"], out["committed"])
        self.assertNotIn("priority_verified_at", out["reverted"])

    def test_saving_another_field_confirms_nothing(self):
        out = {}

        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(80, 40)) as pilot:
                await self._settle(pilot)
                await self._open(app, pilot)
                task = app.screen.task_data
                field = app.screen.query_one("#cf_effort")
                before = field.current_value
                app.set_focus(field)
                await pilot.press("right")
                await self._settle(pilot)
                self.assertNotEqual(field.current_value, before)
                app.screen.save_changes()
                await self._settle(pilot)
                out["text"] = task.filepath.read_text(encoding="utf-8")

        self._run(go())
        self.assertNotIn("priority_", out["text"])

    def test_selected_value_visible_at_80_and_44_columns(self):
        for width in (80, 44):
            with self.subTest(width=width):
                self.setUp()      # PristineTreeMixin: each width starts on medium
                rows = self._cycle_by_keys(width)
                self.assertEqual([v for v, _ in rows], ["medium-high", "high"])
                for value, row in rows:
                    self.assertIn(value, row,
                                  f"{value} clipped away at width {width}: {row!r}")
                    self.assertIn("◀", row)
                    self.assertIn("▶", row)
                text = (self.tasks_dir / MED).read_text()
                self.assertIn("priority: high", text)

    def test_full_row_at_a_wide_terminal(self):
        out = {}

        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(200, 50)) as pilot:
                await self._settle(pilot)
                field = await self._open(app, pilot)
                out["row"] = self._row_text(app, field)

        self._run(go())
        for value in PRIORITY_LEVELS:
            self.assertIn(f" {value} ", out["row"])

    def test_non_adaptive_rows_unchanged_at_44(self):
        out = {}

        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(44, 40)) as pilot:
                await self._settle(pilot)
                await self._open(app, pilot)
                for fid in ("#cf_effort", "#cf_status", "#cf_issue_type"):
                    field = app.screen.query_one(fid)
                    out[fid] = (field.adaptive, field._layout(
                        field._avail_width()) == field._full_segments())

        self._run(go())
        for fid, (adaptive, full) in out.items():
            with self.subTest(field=fid):
                self.assertFalse(adaptive)
                self.assertTrue(full)


class PriorityMouseTests(_BoardBase, bf.PristineTreeMixin, unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._snapshot_pristine()

    @staticmethod
    def _offset_of(field, target):
        pos = 0
        for seg in field._layout(field._avail_width()):
            if seg.target == target:
                return pos
            pos += len(seg.text)
        return None

    @staticmethod
    def _offsets_of_inert(field):
        pos, offsets = 0, []
        for seg in field._layout(field._avail_width()):
            if seg.target is None and seg.text.strip():
                offsets.append((seg.text.strip(), pos))
            pos += len(seg.text)
        return offsets

    async def _click(self, pilot, field, x):
        region = field.content_region
        await pilot.click(offset=(region.x + x, region.y))
        await self._settle(pilot)

    def test_consecutive_clicks_at_44_columns(self):
        out = {"steps": []}

        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(44, 40)) as pilot:
                await self._settle(pilot)
                field = await self._open(app, pilot)
                for target in ("next", "next", "prev", "prev", "prev"):
                    x = self._offset_of(field, target)
                    out["steps"].append((target, x, None, None))
                    if x is None:
                        return
                    await self._click(pilot, field, x)
                    out["steps"][-1] = (target, x, field.current_value,
                                        self._row_text(app, field))

        self._run(go())
        expected = ["medium-high", "high", "medium-high", "medium", "medium-low"]
        self.assertEqual(len(out["steps"]), 5, out["steps"])
        for (target, x, value, row), want in zip(out["steps"], expected):
            with self.subTest(target=target, want=want):
                self.assertIsNotNone(x, f"no {target} arrow in the layout")
                self.assertEqual(value, want)
                self.assertIn(want, row)
                self.assertIn("◀", row)
                self.assertIn("▶", row)

    def test_compact_arrows_act_and_other_cells_are_inert_at_80(self):
        out = {}

        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(80, 40)) as pilot:
                await self._settle(pilot)
                field = await self._open(app, pilot)
                changes = []
                orig = field.post_message

                def spy(msg):
                    if isinstance(msg, type(field).Changed):
                        changes.append(msg.value)
                    return orig(msg)

                field.post_message = spy
                out["compact"] = len(_plain(field._layout(
                    field._avail_width()))) < 73
                inert = self._offsets_of_inert(field)
                out["inert_names"] = [n for n, _ in inert]
                width = field._avail_width()
                used = len(_plain(field._layout(width)))
                points = [x for _, x in inert]
                if used < width:
                    points.append(used)            # trailing padding
                for x in points:
                    await self._click(pilot, field, x)
                out["after_inert"] = (field.current_value, list(changes))
                await self._click(pilot, field, self._offset_of(field, "prev"))
                out["after_prev"] = field.current_value
                await self._click(pilot, field, self._offset_of(field, "next"))
                out["after_next"] = field.current_value

        self._run(go())
        self.assertTrue(out["compact"], "80 columns must use a compact layout")
        self.assertIn("Priority:", out["inert_names"])
        self.assertIn("medium", out["inert_names"])
        self.assertEqual(out["after_inert"], ("medium", []))
        self.assertEqual(out["after_prev"], "medium-low")
        self.assertEqual(out["after_next"], "medium")


# --- 5. malformed priority values --------------------------------------------
#
# A hand-edited task can carry a non-string priority (`priority: [medium-high]`,
# a mapping, a number). The old border code compared with `==`, so any such
# value fell through to gray; the five-level colour table is a dict lookup, and
# an unhashable value (list, mapping) raised TypeError during card mount and
# took the whole board down. Every malformed value must draw gray, and the
# detail dialog must still open on such a task.

MALFORMED_TOPOLOGY = (
    bf.FixtureTask(task_id="9210", col="c0", idx=10, slug="listprio",
                   extra={"priority": ["medium-high"]}),
    bf.FixtureTask(task_id="9211", col="c0", idx=20, slug="mapprio",
                   extra={"priority": {"level": "high"}}),
    bf.FixtureTask(task_id="9212", col="c1", idx=10, slug="intprio",
                   extra={"priority": 3}),
    bf.FixtureTask(task_id="9213", col="c1", idx=20, slug="goodprio",
                   extra={"priority": "medium-high"}),
)


class MalformedPriorityTests(_BoardBase, bf.PristineTreeMixin, unittest.TestCase):
    FIXTURE_TASKS = MALFORMED_TOPOLOGY

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._snapshot_pristine()

    def test_board_boots_and_malformed_priorities_draw_gray(self):
        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(120, 40)) as pilot:
                await self._settle(pilot)
                cards = {c.task_data.filename: c
                         for c in app.query(self.ab.TaskCard)}
                for name in ("t9210_listprio.md", "t9211_mapprio.md",
                             "t9212_intprio.md"):
                    self.assertIn(name, cards)
                    self.assertEqual(cards[name]._priority_border_color(),
                                     "gray", name)
                # The control: a well-formed value still gets its colour.
                self.assertEqual(
                    cards["t9213_goodprio.md"]._priority_border_color(),
                    "darkorange")
        self._run(go())

    def test_detail_dialog_opens_on_a_list_priority(self):
        async def go():
            app = self.ab.KanbanApp()
            async with app.run_test(size=(80, 40)) as pilot:
                await self._settle(pilot)
                field = await self._open(app, pilot, "t9210_listprio.md")
                row = self._row_text(app, field)
                self.assertIn("◀", row)
                self.assertIn("▶", row)
        self._run(go())


if __name__ == "__main__":
    unittest.main()
