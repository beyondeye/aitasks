"""Render-level guard for the sibling picker's follow-up marker (t1468_5).

`_SiblingRow` and `NextSiblingDialog` are the monitor / minimonitor surfaces
where a user chooses the next task to work on, so "this candidate is an
auto-spawned follow-up" has to be visible there. Neither widget had any test
coverage before this file.

Asserts on the rich-markup string the widgets actually build, and pins the
three-way rule the shared boundary owns:

- a recognised kind  -> its glyph, carrying its severity-family colour;
- an absent kind     -> no marker at all (an ordinary task must not be
                        decorated — that would make the marker meaningless);
- an unrecognised kind -> the `·` fallback with no colour, because a bad value
                        that silently vanishes is indistinguishable from a task
                        that was never a follow-up.

It also pins the two-cell prefix width: the minimonitor variant renders at
~40 columns, so a marker that widened every row would push the title off.

This file deliberately does NOT prove the value reaches the widget from a task
file — that is `tests/test_task_info_cache_followup_kind.py`, which drives the
real cache. Constructing the widget directly here would pass just as happily
against a broken frontmatter lookup.

Run: python3 tests/test_monitor_sibling_row_render.py
  or: bash tests/run_all_python_tests.sh
"""

from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / ".aitask-scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
sys.path.insert(0, str(SCRIPTS_DIR / "lib"))

from textual.app import App  # noqa: E402
from textual.widgets import Checkbox  # noqa: E402

from followup_kinds import FOLLOWUP_KINDS, UNKNOWN_GLYPH  # noqa: E402
from monitor.monitor_shared import (  # noqa: E402
    NextSiblingDialog,
    _followup_prefix,
    _SiblingRow,
)

RISK_GLYPH, RISK_COLOUR, _ = FOLLOWUP_KINDS["risk_mitigation"]
DOCS_GLYPH, DOCS_COLOUR, _ = FOLLOWUP_KINDS["docs_gap"]


class FollowupPrefixTests(unittest.TestCase):
    def test_recognised_kind_renders_glyph_with_its_colour(self) -> None:
        prefix = _followup_prefix("risk_mitigation")
        self.assertIn(RISK_GLYPH, prefix)
        self.assertIn(RISK_COLOUR, prefix)

    def test_hex_colour_kind_renders_its_literal_hex(self) -> None:
        """`docs_gap`'s colour is a hex, not a name (t1468_3): Textual cannot
        parse `bright_black`, and an unparseable style falls back to the default
        foreground — i.e. no colour signal at all."""
        prefix = _followup_prefix("docs_gap")
        self.assertIn(DOCS_GLYPH, prefix)
        self.assertIn(DOCS_COLOUR, prefix)
        self.assertTrue(DOCS_COLOUR.startswith("#"))

    def test_absent_kind_renders_no_marker(self) -> None:
        for absent in ("", None, [], 0):
            with self.subTest(value=absent):
                self.assertEqual(_followup_prefix(absent), "  ")

    def test_unrecognised_kind_renders_the_fallback_without_colour(self) -> None:
        prefix = _followup_prefix("not_a_real_kind")
        self.assertIn(UNKNOWN_GLYPH, prefix)
        self.assertNotIn("[", prefix, "the fallback carries no colour tag")

    def test_prefix_is_always_two_cells(self) -> None:
        """Marked and unmarked rows must stay column-aligned, and the narrow
        (~40 col) minimonitor variant must lose no width to the marker."""
        for kind in ("", "risk_mitigation", "docs_gap", "not_a_real_kind"):
            with self.subTest(kind=kind):
                visible = _strip_markup(_followup_prefix(kind))
                self.assertEqual(len(visible), 2, repr(visible))


class SiblingRowRenderTests(unittest.TestCase):
    def test_row_shows_the_marker_before_the_task_id(self) -> None:
        rendered = _SiblingRow("42_3", "Do the thing", [],
                               "risk_mitigation").render()
        self.assertIn(RISK_GLYPH, rendered)
        self.assertLess(rendered.index(RISK_GLYPH), rendered.index("t42_3"))
        self.assertIn("Do the thing", rendered)

    def test_ordinary_row_is_undecorated(self) -> None:
        rendered = _SiblingRow("42_3", "Do the thing", [], "").render()
        for glyph, _colour, _label in FOLLOWUP_KINDS.values():
            self.assertNotIn(glyph, rendered)
        self.assertNotIn(UNKNOWN_GLYPH, rendered)

    def test_default_kind_keeps_the_pre_t1468_row_shape(self) -> None:
        """The parameter is optional, so a caller that has not been updated
        still renders an ordinary row rather than crashing."""
        self.assertEqual(_SiblingRow("42_3", "Do the thing", []).render(),
                         _SiblingRow("42_3", "Do the thing", [], "").render())

    def test_marker_and_blocked_by_coexist(self) -> None:
        rendered = _SiblingRow("42_3", "Do the thing", ["42_2"],
                               "upstream_defect").render()
        self.assertIn(FOLLOWUP_KINDS["upstream_defect"][0], rendered)
        self.assertIn("blocked by t42_2", rendered)


class _DialogHost(App):
    """Host that pushes the real dialog, so the assertion reads the composited
    screen rather than a widget's own render string — the latter cannot reveal
    that Rich ellipsised or wrapped the line on its way to the terminal."""

    def __init__(self, kind: str, narrow: bool) -> None:
        super().__init__()
        self._kind = kind
        self._narrow = narrow

    def on_mount(self) -> None:
        self.push_screen(NextSiblingDialog(
            "42_1", "Current title", "Implementing",
            "42_3", "Suggested title", "42",
            narrow=self._narrow, suggested_followup_kind=self._kind,
        ))


class NextSiblingDialogRenderTests(unittest.TestCase):
    """The `Suggested:` line is a second surface over the same value; if only
    the picker were marked, the two would disagree about the same task."""

    #: The minimonitor companion pane is ~40 columns; the marker must not push
    #: the suggested title out of the composited line there.
    NARROW_WIDTH = 40

    def _screen(self, kind: str, narrow: bool = False) -> list[str]:
        async def run():
            width = self.NARROW_WIDTH if narrow else 100
            host = _DialogHost(kind, narrow)
            async with host.run_test(size=(width, 24)):
                await host.workers.wait_for_complete()
                return [strip.text.rstrip()
                        for strip in host.screen._compositor.render_strips()]

        return asyncio.run(run())

    def _suggested_line(self, kind: str, narrow: bool = False) -> str:
        rows = [r for r in self._screen(kind, narrow) if "Suggested:" in r]
        self.assertEqual(len(rows), 1, rows)
        return rows[0]

    def test_suggested_line_shows_the_marker(self) -> None:
        line = self._suggested_line("risk_mitigation")
        self.assertIn(RISK_GLYPH, line)
        self.assertLess(line.index(RISK_GLYPH), line.index("t42_3"))

    def test_suggested_line_undecorated_when_absent(self) -> None:
        line = self._suggested_line("")
        for glyph, _colour, _label in FOLLOWUP_KINDS.values():
            self.assertNotIn(glyph, line)
        self.assertNotIn(UNKNOWN_GLYPH, line)

    def test_narrow_variant_keeps_marker_and_title(self) -> None:
        line = self._suggested_line("risk_mitigation", narrow=True)
        self.assertIn(RISK_GLYPH, line)
        self.assertIn("t42_3", line)
        self.assertNotIn("…", line, f"line was ellipsised: {line!r}")


class _StatusDialogHost(App):
    def __init__(self, cur_id: str, status: str) -> None:
        super().__init__()
        self._cur_id = cur_id
        self._status = status

    def on_mount(self) -> None:
        self.push_screen(NextSiblingDialog(
            self._cur_id, "Current title", self._status,
            "42_3", "Suggested title", "42"))


class NextSiblingDialogKillWarningTests(unittest.TestCase):
    """The warning is the launch paths' own rule (``closes_current_pane``): an
    Unreadable current task is never announced as closing, even for a parent
    id, which the old warning announced whatever the status (t2426)."""

    def _text(self, cur_id: str, status: str) -> str:
        async def run():
            host = _StatusDialogHost(cur_id, status)
            async with host.run_test(size=(120, 24)):
                await host.workers.wait_for_complete()
                return "\n".join(strip.text.rstrip()
                                 for strip in host.screen._compositor.render_strips())

        return asyncio.run(run())

    def test_unreadable_parent_and_child_are_kept(self) -> None:
        for cur_id in ("42", "42_1"):
            with self.subTest(cur_id=cur_id):
                text = self._text(cur_id, "Unreadable")
                self.assertNotIn("will be killed", text)
                self.assertIn("will be kept (its task file is unreadable)", text)

    def test_readable_rules_unchanged(self) -> None:
        self.assertIn("Parent agent pane will be killed", self._text("42", "Implementing"))
        self.assertIn("Current agent pane will be killed", self._text("42_1", "Done"))
        text = self._text("42_1", "Implementing")
        self.assertNotIn("will be killed", text)
        self.assertNotIn("will be kept", text)


class _NarrowSiblingHost(App):
    """Pushes the narrow (minimonitor) dialog, optionally with a frozen
    current agent — the variant whose docked controls are tallest."""

    def __init__(self, frozen: bool) -> None:
        super().__init__()
        self._frozen = frozen

    def on_mount(self) -> None:
        self.push_screen(NextSiblingDialog(
            "42_1", "Current title", "Done",
            "42_3", "Suggested title", "42", narrow=True,
            current_frozen_label=("t42_1 · agent-pick-42_1"
                                  if self._frozen else None),
            frozen_badge="drop ok" if self._frozen else "",
        ))


class NarrowSiblingDialogHeightTests(unittest.TestCase):
    """The narrow dialog sizes to its content, capped by the pane.

    A dialog pinned at 90% of the pane was mostly blank on a tall minimonitor
    pane (54 rows at 40x61 for two lines of content), and the cap must still
    keep every control inside the dialog on a short pane, where the body
    scroll gives up rows first.

    The buttons sit one blank row below the dock content above them. That row
    is paid for by the dialog's height cap: under a smaller cap the spacer made
    the body overlap the dock on panes shorter than 16 rows, which the short
    sizes below reproduce."""

    #: Generous: plain content measures 14 rows and frozen content 20 at 40x61.
    TALL_PANE_MAX_ROWS = 25

    #: Short and narrow panes, including the ones where a too-small height
    #: budget made the body overlap the dock (40x14, 36x15, 32x15).
    SHORT_SIZES = ((40, 14), (36, 15), (32, 15), (36, 16), (40, 15),
                   (40, 16), (40, 20), (36, 20), (32, 20))

    #: (frozen, drop ticked): plain, frozen, and frozen with the drop ticked
    #: (its detail line changes text).
    VARIANTS = ((False, False), (True, False), (True, True))

    def _regions(self, size: tuple[int, int], frozen: bool,
                 tick: bool = False) -> dict:
        async def run():
            host = _NarrowSiblingHost(frozen)
            async with host.run_test(size=size) as pilot:
                await pilot.pause()
                screen = host.screen
                if tick:
                    screen.query_one("#next-sib-drop", Checkbox).value = True
                    await pilot.pause()
                body = screen.query_one("#next-sib-body").region
                # The widget directly above the buttons in the dock, or the
                # body when the dock holds nothing else.
                above = body
                for selector in ("#next-sib-drop-detail", "#next-sib-status"):
                    found = screen.query(selector)
                    if found:
                        above = found.first().region
                        break
                return {
                    "dialog": screen.query_one("#next-sib-dialog").region,
                    "body": body,
                    "dock": screen.query_one("#next-sib-bottom-dock").region,
                    "controls": [(repr(w), w.region)
                                 for w in screen.query("Button, Checkbox")],
                    "pick": screen.query_one("#btn-pick-suggested").region,
                    "above": above,
                }

        return asyncio.run(run())

    def test_tall_pane_dialog_fits_its_content(self) -> None:
        for frozen in (False, True):
            with self.subTest(frozen=frozen):
                dialog = self._regions((40, 61), frozen)["dialog"]
                self.assertLess(dialog.height, self.TALL_PANE_MAX_ROWS,
                                f"dialog is {dialog.height} rows on a 61-row pane")

    def test_short_pane_keeps_every_control_inside(self) -> None:
        for size in self.SHORT_SIZES:
            for frozen, tick in self.VARIANTS:
                with self.subTest(size=size, frozen=frozen, tick=tick):
                    r = self._regions(size, frozen, tick)
                    dialog = r["dialog"]
                    self.assertEqual(len(r["controls"]), 4 if frozen else 3)
                    for name, c in r["controls"]:
                        self.assertTrue(
                            dialog.x <= c.x and c.right <= dialog.right
                            and dialog.y <= c.y and c.bottom <= dialog.bottom,
                            f"{name} {c} outside {dialog}")
                    self.assertFalse(r["body"].overlaps(r["dock"]),
                                     f"body {r['body']} overlaps dock {r['dock']}")

    def test_blank_row_separates_buttons_from_content(self) -> None:
        for size in ((40, 16), (40, 20), (40, 61)):
            for frozen, tick in self.VARIANTS:
                with self.subTest(size=size, frozen=frozen, tick=tick):
                    r = self._regions(size, frozen, tick)
                    # `bottom` is exclusive: the first button starting one
                    # row past it leaves exactly one blank row between them.
                    self.assertEqual(
                        r["pick"].y, r["above"].bottom + 1,
                        f"first button {r['pick']} vs content above {r['above']}")
                    self.assertGreaterEqual(r["pick"].y, r["body"].bottom,
                                            "buttons start inside the body")

    def test_tight_frozen_pane_keeps_the_body_floor(self) -> None:
        # 40x16 with a frozen agent is where the spacer's row is tightest: the
        # height cap must leave the body its 3-row floor beside the 8-row dock.
        for tick in (False, True):
            with self.subTest(tick=tick):
                body = self._regions((40, 16), True, tick)["body"]
                self.assertGreaterEqual(body.height, 3, f"body {body}")


def _strip_markup(text: str) -> str:
    """Drop rich `[...]` tags, leaving the cells that actually paint."""
    out, depth = [], 0
    for char in text:
        if char == "[":
            depth += 1
        elif char == "]":
            depth = max(0, depth - 1)
        elif depth == 0:
            out.append(char)
    return "".join(out)


if __name__ == "__main__":
    unittest.main()
