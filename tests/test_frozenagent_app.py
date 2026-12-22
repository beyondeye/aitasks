#!/usr/bin/env python3
"""Behavioural pins for the `ait frozenagent` viewer TUI (t1705_6).

Everything here runs headless under ``App.run_test`` against a temporary store
(``AITASKS_AGENT_SESSIONS_FILE`` / ``AITASKS_FROZEN_DIR``) and a fake
``TmuxClient`` that records argv. Nothing touches a real tmux server; the live
half — that a respawned stand-in stamps its own pane — belongs to
``tests/test_frozenagent_standin_stamp.sh``.

Three groups are worth naming, because each pins a defect the plan's
re-verification found rather than a feature:

``CaptureLogSelectionTests``
    ``RichLog`` does **not** implement ``get_selection`` in Textual 8.2.7, so a
    stock ``RichLog`` extracts nothing from a mouse drag and paints no
    highlight. ``CaptureLog`` adds the three overrides ``Log`` has; these tests
    pin both the behaviour and the Textual internals it reaches into, so an
    upgrade fails by name instead of silently breaking selection.

``RestoreOutcomeTests``
    ``run-shell -b`` returns no nonce, and ``restore-begin`` is what clears
    ``last_error`` — so a poll firing before the coordinator starts reads the
    *previous* attempt's error. The pin is that a stale error must NOT be
    reported as this restore failing.

``DropOutcomeTests``
    ``drop`` never enters ``restoring`` or ``live``; the record disappears. The
    pin is that it has its own terminal path and never enters the restore
    interpreter, plus the per-record single-flight guard that stops a ``drop``
    racing a restore the user just started.

Run: python3 tests/run_all_python_tests.sh (or this file directly)
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import shlex
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR / ".aitask-scripts"))
sys.path.insert(0, str(PROJECT_DIR / ".aitask-scripts" / "lib"))

FIXTURE_DIR = Path(__file__).resolve().parent / "data" / "frozen_capture"


class FakeTmux:
    """Records argv; never spawns anything."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.rc = 0

    def run(self, args, timeout=None):
        self.calls.append(list(args))
        return (self.rc, "")

    def run_shell_argvs(self) -> list[list[str]]:
        return [c for c in self.calls if c[:2] == ["run-shell", "-b"]]


class _StoreFixture:
    """A temp store plus capture files, driven through the module API."""

    def __init__(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="ait_fa_"))
        self.store = self.dir / "agent_sessions.json"
        self.frozen = self.dir / "frozen"
        os.environ["AITASKS_AGENT_SESSIONS_FILE"] = str(self.store)
        os.environ["AITASKS_FROZEN_DIR"] = str(self.frozen)

    def cleanup(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)
        os.environ.pop("AITASKS_AGENT_SESSIONS_FILE", None)
        os.environ.pop("AITASKS_FROZEN_DIR", None)

    def write(self, records: list[dict]) -> None:
        self.store.write_text(json.dumps({"version": 1, "sessions": records}))

    def read(self) -> list[dict]:
        return json.loads(self.store.read_text())["sessions"]

    def capture(self, record_id: str, *, present: bool = True) -> tuple[str, str]:
        if not present:
            return (str(self.frozen / record_id / "capture.ansi"),
                    str(self.frozen / record_id / "capture.txt"))
        d = self.frozen / record_id
        d.mkdir(parents=True, exist_ok=True)
        ansi = d / "capture.ansi"
        txt = d / "capture.txt"
        shutil.copy(FIXTURE_DIR / "sample.ansi", ansi)
        shutil.copy(FIXTURE_DIR / "sample.txt", txt)
        return str(ansi), str(txt)


def agent_sessions_kind(agent_string: str) -> str:
    """The `agent_kind` the store derives, so a fixture record stays coherent."""
    import agent_sessions
    return agent_sessions.agent_kind_of(agent_string)


def _header_plain(app) -> str:
    """The header's RENDERED text, with markup already resolved."""
    rendered = app.query_one("#fa-header").render()
    return rendered.plain if hasattr(rendered, "plain") else str(rendered)


def _record(rid: str, **over) -> dict:
    """A schema-v1 record with every field the parser requires."""
    base = {
        "id": rid, "root": "/tmp/proj", "window": "agent-pick-1705",
        "window_slot": 0, "pane_id": "%9", "pane_pid": 4242,
        "session": "aitasks", "operation": "pick", "task_id": "1705",
        "agent_string": "claudecode/opus5", "agent_kind": "claudecode",
        # A restorable session: the viewer preflights a restore (t2109) and
        # refuses a record with none before anything is dispatched.
        "codeagent_session_id": "sess-abc", "transcript_path": "",
        "started_at": "2026-09-04T09:12:03Z", "state": "frozen",
        "state_at": "2026-09-04T09:20:00Z",
        "op_nonce": "", "op_owner_pid": 0, "op_started_at": "",
        "frozen_at": "2026-09-04T09:20:00Z",
        "capture_ansi": "", "capture_txt": "", "capture_lines": 6,
        "last_phase": "", "standin_pid": 0, "launch_pid": 0,
        "restore_attempts": 0, "restore_mode": "", "ack": "", "last_error": "",
    }
    base.update(over)
    # The store REFUSES an incoherent lease (`op_nonce` / `op_owner_pid` /
    # `op_started_at` must be all set or all empty), so a fixture that sets only
    # the nonce is unparseable and `by_id` silently returns None — which looks
    # like an app bug and is not one. Fill the triple in.
    if base["op_nonce"]:
        base.setdefault("op_owner_pid", 0)
        base["op_owner_pid"] = base["op_owner_pid"] or 999999
        base["op_started_at"] = base["op_started_at"] or "2026-09-04T09:21:00Z"
    return base


class _AppCase(unittest.IsolatedAsyncioTestCase):
    """Shared fixture: a temp store, a fake tmux, one frozen record."""

    RECORD_ID = "7f3a2c1d"

    def setUp(self) -> None:
        self.fx = _StoreFixture()
        self.addCleanup(self.fx.cleanup)
        ansi, txt = self.fx.capture(self.RECORD_ID)
        self.fx.write([_record(self.RECORD_ID, capture_ansi=ansi, capture_txt=txt)])

        import frozenagent.frozenagent_app as app_mod
        self.app_mod = app_mod
        self.tmux = FakeTmux()
        self._real_tmux = app_mod._TMUX
        app_mod._TMUX = self.tmux
        self.addCleanup(lambda: setattr(app_mod, "_TMUX", self._real_tmux))
        # A stand-in only stamps when it is really inside a pane; the tests that
        # care set TMUX_PANE explicitly.
        self._old_pane = os.environ.pop("TMUX_PANE", None)
        self.addCleanup(
            lambda: os.environ.__setitem__("TMUX_PANE", self._old_pane)
            if self._old_pane is not None else None
        )

    def make_app(self, record_id: str | None = RECORD_ID):
        return self.app_mod.FrozenAgentApp(record_id)


# ───────────────────────── CaptureLog ─────────────────────────────────────


class CaptureLogSelectionTests(unittest.IsolatedAsyncioTestCase):
    """`RichLog` has no native selection; `CaptureLog` adds it."""

    async def test_stock_richlog_still_lacks_get_selection(self):
        """The premise `CaptureLog` exists for.

        If a Textual release ever implements this, `CaptureLog` becomes
        redundant and should be deleted rather than left shadowing the stock
        behaviour — so the premise is asserted, not assumed.
        """
        from textual.widgets import RichLog
        self.assertNotIn("get_selection", RichLog.__dict__)

    async def test_textual_internals_capture_log_depends_on_still_exist(self):
        """Upgrade guard for the un-promised internals `CaptureLog` reaches into.

        Without this a Textual upgrade breaks mouse selection SILENTLY — the
        drag still runs, it just copies nothing.
        """
        from textual.selection import Selection
        from textual.strip import Strip
        from textual.widgets import RichLog
        for name in ("apply_offsets", "divide", "join", "apply_style"):
            self.assertTrue(hasattr(Strip, name), f"Strip.{name} vanished")
        self.assertTrue(hasattr(Selection, "get_span"))
        self.assertTrue(hasattr(Selection, "extract"))
        probe = RichLog()
        for name in ("_line_cache", "_start_line", "_widest_line_width", "lines"):
            self.assertTrue(hasattr(probe, name), f"RichLog.{name} vanished")

    async def test_extraction_and_painting_match_stock_log(self):
        """Parity with the one stock widget that does support selection.

        What `Log` is an oracle FOR: the extracted text and the span's cut
        positions. It is NOT an oracle for colours — stock `Log` paints its
        selection with `get_component_rich_style`, whose foreground equals its
        background, so its selected text is unreadable too (measured, t2003).
        Readability is pinned by `SelectionPaintTests` instead.
        """
        from textual.app import App, ComposeResult
        from textual.geometry import Offset
        from textual.selection import Selection
        from textual.widgets import Log
        from rich.text import Text
        from frozenagent.capture_log import CaptureLog

        lines = ["alpha", "bravo", "charlie"]

        class Harness(App):
            def compose(self) -> ComposeResult:
                yield CaptureLog(highlight=False, markup=False, wrap=False, id="cl")
                yield Log(id="lg")

        app = Harness()
        async with app.run_test(size=(40, 12)) as pilot:
            cl = app.query_one("#cl", CaptureLog)
            lg = app.query_one("#lg", Log)
            cl.write(Text.from_ansi("\n".join(lines) + "\n"))
            cl.set_plain(lines)
            for line in lines:
                lg.write_line(line)
            await pilot.pause()

            selection = Selection(Offset(1, 0), Offset(3, 0))
            app.screen.selections[cl] = selection
            app.screen.selections[lg] = selection
            cl.selection_updated(selection)
            lg.selection_updated(selection)
            await pilot.pause()

            self.assertEqual(cl.get_selection(selection),
                             lg.get_selection(selection))

            def spans(strip):
                out, pos = [], 0
                for seg in strip:
                    out.append((pos, len(seg.text),
                                str(seg.style.bgcolor if seg.style else None)))
                    pos += len(seg.text)
                return out

            cl_spans = spans(cl.render_line(0))
            lg_spans = spans(lg.render_line(0))
            # Same cut positions as the stock widget…
            self.assertEqual([(p, n) for p, n, _ in cl_spans][:3],
                             [(p, n) for p, n, _ in lg_spans][:3])
            # …and the selected run's background differs from the unselected run.
            self.assertNotEqual(cl_spans[1][2], cl_spans[0][2])

    async def test_render_line_applies_offsets(self):
        """No offsets => the compositor cannot map a click to a text position."""
        from textual.app import App, ComposeResult
        from rich.text import Text
        from frozenagent.capture_log import CaptureLog

        class Harness(App):
            def compose(self) -> ComposeResult:
                yield CaptureLog(highlight=False, markup=False, wrap=False, id="cl")

        app = Harness()
        async with app.run_test(size=(40, 8)) as pilot:
            cl = app.query_one("#cl", CaptureLog)
            cl.write(Text.from_ansi("alpha\nbravo\n"))
            cl.set_plain(["alpha", "bravo"])
            await pilot.pause()
            strip = cl.render_line(0)
            self.assertTrue(
                any(seg.style and "offset" in (seg.style.meta or {})
                    for seg in strip),
                "render_line produced no offset meta",
            )


def _cells(strip, n: int) -> list[tuple[str, object, object]]:
    """The first `n` cells of `strip` as `(char, color, bgcolor)` (ASCII only)."""
    out = []
    for seg in strip:
        style = seg.style
        for ch in seg.text:
            out.append((ch, style.color if style else None,
                        style.bgcolor if style else None))
    return out[:n]


class SelectionPaintTests(unittest.IsolatedAsyncioTestCase):
    """A mouse selection must be READABLE, not merely present (t2003).

    The shipped defect: the selection style came from
    `get_component_rich_style`, which blends the theme's transparent selection
    foreground over the background, so every selected cell was painted
    `color == bgcolor` — in every theme. A bgcolor-only assertion (the old
    oracle) passes on exactly that output, so these pin the foreground.
    """

    PLAIN = "plain red"
    ANSI = "plain \x1b[31mred\x1b[0m"

    async def _paint(self, ansi: str, plain: str, *, theme: str = "textual-dark",
                     register=None, ansi_for_bg=None):
        """Render one line, select all of it, return (before, after, sel_bg).

        `ansi_for_bg`, when given, builds the line from the theme's selection
        background — so a captured colour can be made to equal it exactly.
        """
        from textual.app import App, ComposeResult
        from textual.geometry import Offset
        from textual.selection import Selection
        from rich.text import Text
        from frozenagent.capture_log import CaptureLog

        class Harness(App):
            def compose(self) -> ComposeResult:
                yield CaptureLog(highlight=False, markup=False, wrap=False, id="cl")

        app = Harness()
        async with app.run_test(size=(40, 6)) as pilot:
            if register is not None:
                app.register_theme(register)
            app.theme = theme
            await pilot.pause()
            sel_bg = app.screen.get_component_rich_style("screen--selection").bgcolor
            if ansi_for_bg is not None:
                ansi = ansi_for_bg(sel_bg.get_truecolor())
            cl = app.query_one("#cl", CaptureLog)
            cl.write(Text.from_ansi(ansi))
            cl.set_plain([plain])
            await pilot.pause()
            before = _cells(cl.render_line(0), len(plain))
            app.screen.selections = {cl: Selection(Offset(0, 0),
                                                   Offset(len(plain), 0))}
            await pilot.pause()
            after = _cells(cl.render_line(0), len(plain))
        return before, after, sel_bg

    async def test_selected_cells_keep_their_foreground_and_stay_readable(self):
        for theme in ("textual-dark", "textual-light"):
            with self.subTest(theme=theme):
                before, after, sel_bg = await self._paint(
                    self.ANSI, self.PLAIN, theme=theme)
                self.assertEqual([c[0] for c in after], list(self.PLAIN))
                for (ch, fg0, _bg0), (_ch, fg, bg) in zip(before, after):
                    self.assertEqual(bg, sel_bg, f"{ch!r}: not the theme's selection bg")
                    self.assertNotEqual(fg, bg, f"{ch!r}: unreadable (fg == bg)")
                    # The captured colour (red) and the widget's own foreground
                    # (the unstyled cells) both survive the selection.
                    self.assertEqual(fg, fg0, f"{ch!r}: captured foreground lost")

    async def test_a_captured_colour_equal_to_the_selection_is_still_readable(self):
        import math
        before, after, sel_bg = await self._paint(
            "", "same", ansi_for_bg=lambda rgb:
                "\x1b[38;2;{};{};{}msame\x1b[0m".format(*rgb))
        for (ch, fg0, _), (_c, fg, bg) in zip(before, after):
            # The precondition: the capture really carried the selection colour.
            self.assertEqual(fg0.get_truecolor(), sel_bg.get_truecolor())
            self.assertEqual(bg, sel_bg)
            self.assertGreater(
                math.dist(fg.get_truecolor(), bg.get_truecolor()), 48,
                f"{ch!r}: the contrast fallback did not fire")

    async def test_an_explicit_theme_foreground_is_honoured_even_when_close(self):
        """The contrast fallback is for CAPTURED colours, never the theme's.

        `#204060` on `#214161` is 1.7 RGB units apart — well inside the
        fallback's distance — and must still be painted exactly as chosen.
        """
        from textual.theme import Theme
        theme = Theme(
            name="t2003-close-selection", primary="#0178D4", dark=True,
            variables={"screen-selection-foreground": "#204060",
                       "screen-selection-background": "#214161"},
        )
        _before, after, _sel_bg = await self._paint(
            self.ANSI, self.PLAIN, theme=theme.name, register=theme)
        for ch, fg, bg in after:
            self.assertEqual(tuple(fg.get_truecolor()), (0x20, 0x40, 0x60),
                             f"{ch!r}: the theme's foreground was replaced")
            self.assertEqual(tuple(bg.get_truecolor()), (0x21, 0x41, 0x61))


# ───────────────────────── viewer ─────────────────────────────────────────


class ViewerRenderTests(_AppCase):

    async def test_ansi_and_plain_render_and_startup_focus(self):
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            from frozenagent.capture_log import CaptureLog
            log = app.query_one("#fa-log", CaptureLog)
            self.assertIs(app.focused, log, "startup focus must be the log")
            rendered = "\n".join(str(s.text) for s in log.lines)
            self.assertIn("boot: ok", rendered)
            self.assertIn("step one [a]", rendered)

            await pilot.press("r")
            await pilot.pause()
            # The RENDERED text must show a literal `[plain]`. The source is
            # escaped (`\\[plain]`); if that escape were dropped Textual would
            # eat it as an unknown tag and the indicator would vanish (t1486).
            self.assertIn("[plain]", _header_plain(app))

    async def test_startup_focus_on_the_missing_capture_path(self):
        """The early return must NOT skip the focus call (t1486)."""
        self.fx.write([_record(self.RECORD_ID, capture_ansi="", capture_txt="")])
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            from frozenagent.capture_log import CaptureLog
            log = app.query_one("#fa-log", CaptureLog)
            self.assertIs(app.focused, log)
            rendered = "\n".join(str(s.text) for s in log.lines)
            self.assertIn("capture file missing", rendered)
            await pilot.pause()

    async def test_header_escapes_brackets_in_a_window_name(self):
        """A `[x]` in a window name is an unknown tag and vanishes (t1486)."""
        self.fx.write([_record(
            self.RECORD_ID, window="agent-[weird]-1705",
            capture_ansi=str(self.fx.frozen / self.RECORD_ID / "capture.ansi"),
            capture_txt=str(self.fx.frozen / self.RECORD_ID / "capture.txt"),
        )])
        app = self.make_app()
        async with app.run_test(size=(120, 20)) as pilot:
            await pilot.pause()
            self.assertIn("agent-[weird]-1705", _header_plain(app))


class SearchTests(_AppCase):

    async def test_hit_wrap_and_not_found(self):
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            app._search_term = "step"
            app.action_search_next()
            await pilot.pause()
            self.assertEqual(app._match_line, 2)      # "  - step one [a]"
            app.action_search_next()
            await pilot.pause()
            self.assertEqual(app._match_line, 3)      # "  - step two"
            app.action_search_next()                  # wraps back to line 2
            await pilot.pause()
            self.assertEqual(app._match_line, 2)

            app._search_term = "nowhere-at-all"
            app._match_line = None
            app.action_search_next()
            await pilot.pause()
            self.assertIsNone(app._match_line)


class MarkVisibilityTests(_AppCase):
    """A mark the user cannot SEE is not a mark.

    Every other selection test asserts the copied text, which is identical
    whether or not the range is painted — so an invisible highlight passed them
    all. It shipped once: `Text(line, style="reverse").render()` yields
    `Segment(text, None)`, because a Text's BASE style is applied by the Console
    at print time and never baked into the segments. Only `stylize()` writes a
    span that survives into the Strip.
    """

    def _styles(self, log, idx):
        return [seg.style for seg in log.lines[idx]]

    async def test_a_keyboard_range_is_actually_painted(self):
        from frozenagent.capture_log import CaptureLog
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            log = app.query_one("#fa-log", CaptureLog)
            plain_before = self._styles(log, 1)
            await pilot.press("g")
            await pilot.press("shift+down")
            await pilot.pause()
            styles = self._styles(log, 1)
            self.assertTrue(
                any(st is not None and st.reverse for st in styles),
                f"the selected line carries no visible style: {styles}",
            )
            self.assertNotEqual(styles, plain_before)

    async def test_a_search_hit_is_actually_painted_and_differs_from_a_selection(self):
        from frozenagent.capture_log import CaptureLog
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            log = app.query_one("#fa-log", CaptureLog)
            app._search_term = "charlie"
            app.action_search_next()
            await pilot.pause()
            hit = app._match_line
            styles = self._styles(log, hit)
            self.assertTrue(
                any(st is not None and st.reverse and st.bold for st in styles),
                f"the search hit carries no visible style: {styles}",
            )


class StartupCursorTests(_AppCase):

    async def test_the_cursor_starts_where_the_viewport_does(self):
        """Mount scrolls to the tail; the selection cursor must follow it.

        Otherwise the first `shift+up` after opening a frozen session grows a
        range from line 0 — text the user is not looking at and, on a real
        capture, thousands of lines away.
        """
        copied: list[str] = []
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            self.app_mod.copy_to_system_clipboard = (
                lambda _a, text: copied.append(text)
            )
            await pilot.pause()
            self.assertEqual(app._cursor, len(app._lines) - 1)
            await pilot.press("shift+up")
            await pilot.press("y")
            await pilot.pause()
        self.assertEqual(copied, ["alpha bravo charlie\ndone"])


class SelectionAndCopyTests(_AppCase):

    async def test_keyboard_range_copies_exactly_those_lines(self):
        copied: list[str] = []
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            self.app_mod.copy_to_system_clipboard = (
                lambda _app, text: copied.append(text)
            )
            # `g` FIRST: the viewer mounts scrolled to the tail (it is a
            # session transcript — the newest output is what you want), so the
            # cursor starts there. A range that means "from the top" has to say
            # so, which is the whole navigation/selection contract.
            await pilot.press("g")
            await pilot.press("shift+down")
            await pilot.press("shift+down")
            await pilot.press("y")
            await pilot.pause()
        self.assertEqual(copied, ["boot: ok\nPLAN for t1705_6\n  - step one [a]"])

    async def test_native_selection_is_copied_when_no_keyboard_range(self):
        from textual.geometry import Offset
        from textual.selection import Selection
        from frozenagent.capture_log import CaptureLog

        copied: list[str] = []
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            self.app_mod.copy_to_system_clipboard = (
                lambda _app, text: copied.append(text)
            )
            log = app.query_one("#fa-log", CaptureLog)
            app.screen.selections[log] = Selection(Offset(0, 1), Offset(4, 1))
            await pilot.press("y")
            await pilot.pause()
        self.assertEqual(copied, ["PLAN"])

    async def test_nothing_selected_copies_nothing(self):
        copied: list[str] = []
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            self.app_mod.copy_to_system_clipboard = (
                lambda _app, text: copied.append(text)
            )
            await pilot.press("y")
            await pilot.pause()
        self.assertEqual(copied, [])

    async def test_markdown_modal_renders_the_selected_range(self):
        app = self.make_app()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("g")
            await pilot.press("shift+down")
            await pilot.press("m")
            await pilot.pause()
            screen = app.screen
            self.assertIsInstance(screen, self.app_mod.MarkdownScreen)
            self.assertEqual(screen._text, "boot: ok\nPLAN for t1705_6")
            await pilot.press("escape")
            await pilot.pause()


def _screen_text(app) -> str:
    """Everything currently drawn, as plain text (SVG tags stripped)."""
    import html
    import re
    svg = app.export_screenshot()
    return html.unescape(re.sub(r"<[^>]+>", "", svg)).replace("\xa0", " ")


class SearchBoxTests(_AppCase):
    """`/` must open a box whose text is DRAWN, not merely received (t2003).

    The shipped CSS gave the stock `Input` `height: 1`, which its 2-row `tall`
    border filled entirely: a 0-row content area. Keys still reached
    `Input.value`, so a test that set `_search_term` (as `SearchTests` does)
    or read `box.value` passed while the user saw nothing.
    """

    async def test_slash_opens_a_box_whose_placeholder_and_text_are_drawn(self):
        from frozenagent.capture_log import CaptureLog
        from textual.widgets import Input
        app = self.make_app()
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.press("slash")
            await pilot.pause()
            box = app.query_one("#fa-search", Input)
            self.assertIs(app.focused, box)
            self.assertGreaterEqual(box.content_region.height, 1)
            self.assertIn("Search (Enter to confirm", _screen_text(app))

            # A term the capture does not contain, so only the box can draw it.
            for ch in "qzx":
                await pilot.press(ch)
            await pilot.pause()
            self.assertIn("qzx", _screen_text(app))

            header = app.query_one("#fa-header")
            log = app.query_one("#fa-log", CaptureLog)
            self.assertGreaterEqual(box.region.y, header.region.bottom)
            self.assertGreaterEqual(log.region.y, box.region.bottom)
            self.assertGreaterEqual(log.region.height, 1)

            box.value = ""
            for ch in "charlie":
                await pilot.press(ch)
            await pilot.press("enter")
            await pilot.pause()
            self.assertEqual(app._match_line, 4)    # "alpha bravo charlie"

    async def test_escape_closes_the_box_and_a_mouse_selection_but_keeps_a_range(self):
        """What the reference's `Escape` row states (Textual's Screen clears a
        mouse selection on every Escape; the viewer's own range waits)."""
        from frozenagent.capture_log import CaptureLog
        from textual.geometry import Offset
        from textual.selection import Selection
        app = self.make_app()
        async with app.run_test(size=(100, 20)) as pilot:
            log = app.query_one("#fa-log", CaptureLog)
            await pilot.press("g")
            await pilot.press("shift+down")
            app.screen.selections = {log: Selection(Offset(0, 1), Offset(4, 1))}
            await pilot.press("slash")
            await pilot.pause()
            self.assertTrue(app.query_one("#fa-search").has_class("visible"))
            await pilot.press("escape")
            await pilot.pause()
            self.assertFalse(app.query_one("#fa-search").has_class("visible"))
            self.assertIsNone(log.text_selection)
            self.assertEqual(app._selection_bounds(), (0, 1))
            await pilot.press("escape")
            await pilot.pause()
            self.assertEqual(app._selection_bounds(), (None, None))


class _CopyCase(_AppCase):
    """Seam patched, notifications and any BARE clipboard copy recorded."""

    def instrument(self, app) -> None:
        self.copied: list[str] = []
        self.notes: list[str] = []
        self.bare: list[str] = []
        seam = patch.object(self.app_mod, "copy_to_system_clipboard",
                            lambda _app, text: self.copied.append(text))
        seam.start()
        self.addCleanup(seam.stop)
        original = app.notify

        def spy(message, **kwargs):
            self.notes.append(str(message))
            return original(message, **kwargs)

        app.notify = spy
        # Textual's own copy path (Screen `copy_text`, `Input.action_copy`).
        # With the seam patched, anything landing here bypassed the seam.
        app.copy_to_clipboard = lambda text: self.bare.append(text)

    def quit_hints(self) -> list[str]:
        return [n for n in self.notes if "to quit the app" in n]

    @staticmethod
    def select_plan(app) -> None:
        """A native mouse selection of "PLAN" — assigned, so watchers fire."""
        from textual.geometry import Offset
        from textual.selection import Selection
        from frozenagent.capture_log import CaptureLog
        log = app.query_one("#fa-log", CaptureLog)
        app.screen.selections = {log: Selection(Offset(0, 1), Offset(4, 1))}


class CopyKeyTests(_CopyCase):
    """`ctrl+c` is the same copy as `y`, through the seam, with a toast (t2003)."""

    async def test_ctrl_c_copies_a_keyboard_range(self):
        app = self.make_app()
        self.instrument(app)
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.press("g")
            await pilot.press("shift+down")
            await pilot.press("ctrl+c")
            await pilot.pause()
        self.assertEqual(self.copied, ["boot: ok\nPLAN for t1705_6"])
        self.assertIn("Copied 2 line(s)", self.notes)
        self.assertEqual(self.bare, [])

    async def test_ctrl_c_copies_a_mouse_selection_through_the_seam(self):
        app = self.make_app()
        self.instrument(app)
        async with app.run_test(size=(80, 20)) as pilot:
            self.select_plan(app)
            await pilot.pause()
            await pilot.press("ctrl+c")
            await pilot.pause()
        self.assertEqual(self.copied, ["PLAN"])
        self.assertIn("Copied 1 line(s)", self.notes)
        # Textual's Screen `copy_text` must not ALSO have run.
        self.assertEqual(self.bare, [])

    async def test_with_nothing_selected_neither_key_is_dead(self):
        app = self.make_app()
        self.instrument(app)
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.press("y")
            await pilot.pause()
            self.assertIn("Nothing selected", self.notes)
            self.assertEqual(self.quit_hints(), [])
            await pilot.press("ctrl+c")
            await pilot.pause()
            self.assertEqual(len(self.quit_hints()), 1)
        self.assertEqual(self.copied, [])
        self.assertEqual(self.bare, [])

    async def test_ctrl_c_in_the_search_box_never_copies_the_log(self):
        from textual.widgets import Input
        app = self.make_app()
        self.instrument(app)
        async with app.run_test(size=(80, 20)) as pilot:
            self.select_plan(app)
            await pilot.pause()
            await pilot.press("slash")
            await pilot.pause()
            box = app.query_one("#fa-search", Input)
            self.assertIs(app.focused, box)
            self.assertIsNotNone(app.query_one("#fa-log").text_selection,
                                 "precondition: the log still has a selection")
            await pilot.press("ctrl+c")      # nothing selected IN the box
            await pilot.pause()
            self.assertEqual(self.copied, [])
            self.assertEqual(self.bare, [])
            self.assertEqual(len(self.quit_hints()), 1)

            for ch in "step":
                await pilot.press(ch)
            box.select_all()
            await pilot.pause()
            await pilot.press("ctrl+c")      # the box's own copy
            await pilot.pause()
        self.assertEqual(self.bare, ["step"])
        self.assertEqual(self.copied, [])

    async def test_ctrl_c_under_a_modal_is_left_to_the_modal(self):
        app = self.make_app()
        self.instrument(app)
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("g")
            await pilot.press("shift+down")
            await pilot.press("m")
            await pilot.pause()
            self.assertIsInstance(app.screen, self.app_mod.MarkdownScreen)
            await pilot.press("ctrl+c")
            await pilot.pause()
            self.assertIsInstance(app.screen, self.app_mod.MarkdownScreen)
            await pilot.press("escape")
            await pilot.pause()
        self.assertEqual(self.copied, [])

    async def test_super_c_is_routed_like_ctrl_c(self):
        """Textual binds `super+c` beside `ctrl+c` on every screen."""
        app = self.make_app()
        self.instrument(app)
        async with app.run_test(size=(80, 20)) as pilot:
            self.select_plan(app)
            await pilot.pause()
            await pilot.press("super+c")
            await pilot.pause()
            self.assertEqual(self.copied, ["PLAN"])
            app.screen.selections = {}
            await pilot.pause()
            await pilot.press("super+c")
            await pilot.pause()
            self.assertEqual(len(self.quit_hints()), 1)
        self.assertEqual(self.copied, ["PLAN"])
        self.assertEqual(self.bare, [])


class CopyRebindTests(_CopyCase):
    """Rebinding the `ctrl+c` copy elsewhere must not revive the defect (t2003).

    Declaring the viewer's `ctrl+c` removed App's `help_quit` at class-merge
    time, and `ShortcutsMixin` then moves the binding to the override key — so
    without `_ViewerScreen` the OLD key falls through to Textual's Screen
    `copy_text` (a silent, bare copy) or to nothing at all. Both keys are
    exercised, with a mouse selection, a keyboard range and nothing selected.
    """

    def setUp(self) -> None:
        super().setUp()
        import keybinding_registry
        overrides = patch.object(
            keybinding_registry, "load_user_overrides",
            return_value={"frozenagent": {"copy_or_quit_hint": "ctrl+y"}})
        overrides.start()
        self.addCleanup(overrides.stop)

    async def _matrix(self, key: str) -> None:
        app = self.make_app()
        self.instrument(app)
        async with app.run_test(size=(80, 20)) as pilot:
            self.select_plan(app)
            await pilot.pause()
            await pilot.press(key)
            await pilot.pause()
            self.assertEqual(self.copied, ["PLAN"], f"{key}: mouse selection")
            await pilot.press("escape")
            await pilot.press("g")
            await pilot.press("shift+down")
            await pilot.press(key)
            await pilot.pause()
            self.assertEqual(self.copied[-1], "boot: ok\nPLAN for t1705_6",
                             f"{key}: keyboard range")
            await pilot.press("escape")
            await pilot.pause()
            await pilot.press(key)
            await pilot.pause()
            self.assertEqual(len(self.copied), 2, f"{key}: copied with nothing selected")
            self.assertEqual(len(self.quit_hints()), 1, f"{key}: dead key")
        self.assertEqual(self.notes.count("Copied 1 line(s)"), 1)
        self.assertEqual(self.notes.count("Copied 2 line(s)"), 1)
        self.assertEqual(self.bare, [], f"{key}: bypassed the clipboard seam")

    async def test_the_new_key_copies_or_hints(self):
        await self._matrix("ctrl+y")

    async def test_the_old_key_still_copies_or_hints(self):
        await self._matrix("ctrl+c")

    async def test_the_footer_lists_the_rebound_key(self):
        app = self.make_app()
        async with app.run_test(size=(120, 20)) as pilot:
            self.select_plan(app)
            await pilot.pause()
            active = app.screen.active_bindings
            self.assertEqual(active["ctrl+y"].binding.action, "copy_or_quit_hint")
            self.assertTrue(active["ctrl+y"].binding.show)

    async def test_negative_control_a_stock_screen_revives_the_bare_copy(self):
        """Proves the matrix can fail: the same press without `_ViewerScreen`."""
        from textual.screen import Screen
        with patch.object(self.app_mod.FrozenAgentApp, "get_default_screen",
                          lambda _self: Screen()):
            app = self.make_app()
            self.instrument(app)
            async with app.run_test(size=(80, 20)) as pilot:
                self.select_plan(app)
                await pilot.pause()
                await pilot.press("ctrl+c")
                await pilot.pause()
        self.assertEqual(self.bare, ["PLAN"])
        self.assertEqual(self.copied, [])


class FooterCopyKeysTests(_AppCase):
    """The copy keys are listed only while something is selected (t2003).

    Every transition asserts the state before it, so a footer that never
    refreshed — or never hid — fails here rather than passing on a stale frame.
    """

    COPY = {"copy", "copy_or_quit_hint"}

    def listed(self, app) -> set[str]:
        from textual.widgets._footer import FooterKey
        return {k.action for k in app.query(FooterKey)} & self.COPY

    def shown(self, app) -> dict[str, bool]:
        return {a.binding.action: a.binding.show
                for a in app.screen.active_bindings.values()
                if a.binding.action in self.COPY}

    async def settle(self, pilot) -> None:
        # The Footer recomposes after a refresh, one hop after the signal; a
        # MultiRowFooter that changes height reflows once more on its resize.
        for _ in range(3):
            await pilot.pause()

    async def test_every_key_stays_visible_and_clickable_at_split_pane_widths(self):
        """The copy keys make the footer WIDER; nothing may fall off it.

        With the stock single-row `Footer`, a selection at 95 columns pushed
        Re-pick's centre onto the command-palette button and Drop off-screen
        (measured, t2003). A `FooterKey` existing is not the same as it being
        visible, so each key's centre is hit-tested — with the selection
        active, the widest the footer gets. The row cap is pinned to the
        shipped default so a developer's `footer_max_rows` cannot change it.
        """
        import multirow_footer
        from frozenagent.capture_log import CaptureLog
        from multirow_footer import OverflowHint
        from textual.errors import NoWidget
        from textual.geometry import Offset
        from textual.selection import Selection
        from textual.widgets._footer import FooterKey
        must_show = self.COPY | {"restore", "repick", "repick_context", "drop", "quit"}
        with patch.object(multirow_footer, "_resolve_max_rows",
                          return_value=multirow_footer.DEFAULT_MAX_ROWS):
            for width in (80, 95):
                with self.subTest(width=width):
                    app = self.make_app()
                    async with app.run_test(size=(width, 20)) as pilot:
                        log = app.query_one("#fa-log", CaptureLog)
                        app.screen.selections = {
                            log: Selection(Offset(0, 1), Offset(4, 1))}
                        await self.settle(pilot)
                        keys = list(app.query(FooterKey))
                        self.assertLessEqual(must_show, {k.action for k in keys})
                        self.assertEqual(len(app.query(OverflowHint)), 0,
                                         "keys were dropped behind '+N more'")
                        for key in keys:
                            r = key.region
                            self.assertTrue(r.width > 0 and r.right <= width,
                                            f"{key.action} clipped: {r}")
                            try:
                                hit, _ = app.screen.get_widget_at(
                                    r.x + r.width // 2, r.y)
                            except NoWidget:
                                self.fail(f"{key.action}: nothing under its centre")
                            self.assertEqual(getattr(hit, "action", None),
                                             key.action,
                                             f"{key.action}'s centre hits {hit!r}")

    async def test_a_keyboard_range_shows_and_escape_hides(self):
        app = self.make_app()
        async with app.run_test(size=(140, 20)) as pilot:
            await self.settle(pilot)
            self.assertEqual(self.listed(app), set())
            self.assertEqual(self.shown(app), dict.fromkeys(self.COPY, False))
            await pilot.press("shift+up")
            await self.settle(pilot)
            self.assertEqual(self.listed(app), self.COPY)
            self.assertEqual(self.shown(app), dict.fromkeys(self.COPY, True))
            await pilot.press("escape")
            await self.settle(pilot)
            self.assertEqual(self.listed(app), set())

    async def test_a_mouse_selection_shows_and_a_click_or_escape_hides(self):
        from frozenagent.capture_log import CaptureLog
        from textual.geometry import Offset
        from textual.selection import Selection
        app = self.make_app()
        async with app.run_test(size=(140, 20)) as pilot:
            log = app.query_one("#fa-log", CaptureLog)
            await self.settle(pilot)
            self.assertEqual(self.listed(app), set())
            app.screen.selections = {log: Selection(Offset(0, 1), Offset(4, 1))}
            await self.settle(pilot)
            self.assertEqual(self.listed(app), self.COPY)
            await pilot.click("#fa-log")             # a click clears it
            await self.settle(pilot)
            self.assertIsNone(log.text_selection)
            self.assertEqual(self.listed(app), set())
            app.screen.selections = {log: Selection(Offset(0, 2), Offset(4, 2))}
            await self.settle(pilot)
            self.assertEqual(self.listed(app), self.COPY)
            await pilot.press("escape")
            await self.settle(pilot)
            self.assertIsNone(log.text_selection)
            self.assertEqual(self.listed(app), set())

    async def test_the_flag_never_leaks_into_another_instance(self):
        """`BindingsMap.copy()` is shallow: an in-place edit would leak."""
        app = self.make_app()
        async with app.run_test(size=(140, 20)) as pilot:
            await pilot.press("shift+up")
            await self.settle(pilot)
            self.assertEqual(self.listed(app), self.COPY)
            merged = self.app_mod.FrozenAgentApp._merged_bindings
            self.assertTrue(all(
                b.show for bucket in merged.key_to_bindings.values()
                for b in bucket if b.action in self.COPY))
        second = self.make_app()
        async with second.run_test(size=(140, 20)) as pilot:
            await self.settle(pilot)
            self.assertEqual(self.listed(second), set())


class CopyKeyRegistrationTests(_AppCase):

    async def test_the_shortcut_editor_lists_the_ctrl_c_copy(self):
        import keybinding_registry
        import shortcut_scopes
        shortcut_scopes.register_scope_bindings("frozenagent")
        self.assertIn(("frozenagent", "copy_or_quit_hint", "ctrl+c", "Copy"),
                      keybinding_registry.iter_scope_bindings("frozenagent"))

    async def test_textual_internals_the_copy_keys_depend_on(self):
        """Upgrade guard: each of these is a reason for a design choice above."""
        from textual.app import App
        from textual.screen import Screen
        from textual.widgets import Input
        # The quit hint the copy action falls back to.
        self.assertTrue(callable(getattr(App, "action_help_quit", None)))
        # The Screen binding `_ViewerScreen` routes (and why priority is needed).
        screen_copy = [b for b in Screen.BINDINGS
                       if getattr(b, "action", None) == "screen.copy_text"]
        self.assertEqual(len(screen_copy), 1)
        self.assertEqual(set(screen_copy[0].key.split(",")), {"ctrl+c", "super+c"})
        # The merge clobber: the viewer's `ctrl+c` REPLACES App's `help_quit`.
        merged = self.app_mod.FrozenAgentApp._merged_bindings
        self.assertEqual([b.action for b in merged.key_to_bindings["ctrl+c"]],
                         ["copy_or_quit_hint"])
        # What the search-box rule reads.
        self.assertTrue(hasattr(Input, "selected_text"))
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.pause()
            self.assertIs(type(app.screen), self.app_mod._ViewerScreen)


# ───────────────────────── actions ────────────────────────────────────────


class LargeCaptureTests(unittest.IsolatedAsyncioTestCase):
    """Selection and search must not re-render the capture (t1705_6).

    `CaptureLog` was chosen over a `Static` precisely because it renders
    O(visible rows) at the 50000-line capture cap. Routing every mark move
    through `_render_log()` gave that back: one `shift+down` re-parsed the whole
    ANSI buffer, seconds of blocked event loop per keystroke.
    """

    LINES = 20000

    def setUp(self) -> None:
        self.fx = _StoreFixture()
        self.addCleanup(self.fx.cleanup)
        rid = "beefcafe"
        d = self.fx.frozen / rid
        d.mkdir(parents=True)
        body = "\n".join(f"line {i} alpha bravo" for i in range(self.LINES))
        (d / "capture.ansi").write_text(body + "\n")
        (d / "capture.txt").write_text(body + "\n")
        self.fx.write([_record(rid, capture_ansi=str(d / "capture.ansi"),
                               capture_txt=str(d / "capture.txt"),
                               capture_lines=self.LINES)])
        import frozenagent.frozenagent_app as app_mod
        self.app_mod = app_mod
        self._real_tmux = app_mod._TMUX
        app_mod._TMUX = FakeTmux()
        self.addCleanup(lambda: setattr(app_mod, "_TMUX", self._real_tmux))
        os.environ.pop("TMUX_PANE", None)
        self.rid = rid

    # ── helpers ────────────────────────────────────────────────────────────
    #
    # The capture mounts SCROLLED TO THE BOTTOM, and a fresh `shift+arrow`
    # range starts from the cursor snapped into view — line 19999. From there
    # `shift+down` clamps, so every press after the first leaves the marked set
    # unchanged and `_repaint_marks` returns early: a test that presses from the
    # bottom exercises one repaint, and a match "inside the selection" at lines
    # 2 or 4 is not inside it at all. Every test here that grows a range calls
    # `_to_top` first, outside anything it times (t2270).

    async def _to_top(self, app, pilot) -> None:
        await pilot.pause()
        app.action_scroll_top()
        await pilot.pause()

    @staticmethod
    def _count_renders(app) -> dict:
        """Count full re-renders: wraps the instance's `_render_log`."""
        renders = {"n": 0}
        real_render = app._render_log

        def counting_render():
            renders["n"] += 1
            return real_render()

        app._render_log = counting_render
        return renders

    @staticmethod
    def _send_key(app, key: str) -> None:
        """Send ``key`` the way ``App._press_keys`` does, minus the idle waits.

        Not ``pilot.press``: after sending the key it awaits Textual's
        ``wait_for_idle`` twice, and each call keeps sleeping in 20 ms windows
        until the process's CPU time advances less than 1 ms in one, capped at
        1 s. A busy process holds every press for up to ~2 s whatever the app
        does, so ten presses against a 2 s budget measured the harness — under
        ``textual._wait.SLEEP_IDLE = -1`` ("never idle") the old form took
        21.1 s while the property cost 0.2 s. ``driver.send_message`` is the
        exact call ``_press_keys`` makes; the technique is t1660's
        (``tests/test_minimonitor_startup_input_latency.py``) and t2267's
        (``key_latency`` in ``tests/test_scratchpad_app.py``).
        """
        from textual import events
        event = events.Key(key, key if len(key) == 1 else None)
        event.set_sender(app)
        app._driver.send_message(event)

    async def _await_painted(self, app, done, what: str,
                             timeout: float = 10.0) -> None:
        """Wait until ``done()`` holds AND the log has painted since.

        `_repaint_marks` clears `CaptureLog._line_cache` in the same synchronous
        handler that makes ``done()`` true, and only a compositor paint fills it
        again — so a non-empty cache after ``done()`` means the visible rows
        were re-rendered. That keeps the paint inside a timed span, as
        ``pilot.press`` did, without its idle sampling. ``timeout`` is liveness
        only, never a budget.
        """
        import time
        from frozenagent.capture_log import CaptureLog
        log = app.query_one("#fa-log", CaptureLog)
        deadline = time.monotonic() + timeout
        while not (done() and log._line_cache):
            if time.monotonic() > deadline:
                self.fail(f"timed out waiting: {what}")
            await asyncio.sleep(0.005)

    async def _move_marks(self, app, moves: int) -> None:
        """``moves`` × ``shift+down`` from line 0, each awaited until painted."""
        for i in range(1, moves + 1):
            self._send_key(app, "shift+down")
            await self._await_painted(
                app,
                lambda i=i: (app._sel_end == i
                             and app._marked == set(range(0, i + 1))),
                f"mark move {i} painted")

    # ── tests ──────────────────────────────────────────────────────────────

    async def test_selection_and_search_do_not_re_render(self):
        import time
        app = self.app_mod.FrozenAgentApp(self.rid)
        async with app.run_test(size=(100, 24)) as pilot:
            await self._to_top(app, pilot)
            renders = self._count_renders(app)

            t0 = time.perf_counter()
            await self._move_marks(app, 10)
            app._search_term = "line 19000"
            app.action_search_next()
            await self._await_painted(
                app,
                lambda: app._match_line == 19000 and 19000 in app._marked,
                "search hit painted")
            elapsed = time.perf_counter() - t0

            self.assertEqual(renders["n"], 0,
                             "mark movement must not re-render the capture")
            # Generous: the point is orders of magnitude, not a tight budget.
            # Measured (t2270): ~0.2 s incremental, idle or under the never-idle
            # injection; >= 6 s with a full re-render per mark move.
            self.assertLess(elapsed, 2.0,
                            f"10 mark moves and a search over {self.LINES} "
                            f"lines took {elapsed:.1f}s — the incremental "
                            f"repaint is gone")

    async def test_control_re_render_per_move_is_counted(self):
        """Mutation control: the render count sees the t1705_6 regression.

        Routes every mark move through a full `_render_log()` — what the class
        docstring describes — and requires the counter to report each one, so
        the timing-free `renders["n"] == 0` above is known to have teeth. Two
        moves, because each full re-render of the capture costs ~0.7 s.
        """
        app = self.app_mod.FrozenAgentApp(self.rid)
        async with app.run_test(size=(100, 24)) as pilot:
            await self._to_top(app, pilot)
            renders = self._count_renders(app)
            real_extend = app._extend_selection

            def regressed(direction):
                real_extend(direction)
                app._render_log()

            app._extend_selection = regressed
            await self._move_marks(app, 2)
            self.assertEqual(renders["n"], 2)

    async def test_a_match_moving_inside_the_selection_still_repaints(self):
        """The set is unchanged; the painting must not be.

        A match line is styled differently from a plain selected line, so a
        short-circuit keyed on the marked SET alone would leave the old match
        highlighted and the new one plain.
        """
        from frozenagent.capture_log import CaptureLog
        app = self.app_mod.FrozenAgentApp(self.rid)
        async with app.run_test(size=(100, 24)) as pilot:
            await self._to_top(app, pilot)
            log = app.query_one("#fa-log", CaptureLog)
            for _ in range(6):
                await pilot.press("shift+down")
            app._search_term = "line 2 "
            app.action_search_next()
            await pilot.pause()
            def style_of(idx):
                # Strip.__repr__ omits styles, so compare the styles directly.
                return [str(seg.style) for seg in log.lines[idx]]

            first = app._match_line
            first_as_match = style_of(first)
            marked_with_first = frozenset(app._marked)
            app._search_term = "line 4 "
            app._match_line = None
            app.action_search_next()
            await pilot.pause()
            second = app._match_line
            self.assertNotEqual(first, second)
            # Precondition: both hits lie INSIDE the range, so the marked SET is
            # identical across the move — the case a set-only short-circuit
            # gets wrong. Without it this test passes against that very mutant.
            lo, hi = app._selection_bounds()
            self.assertTrue(lo <= first <= hi and lo <= second <= hi,
                            f"matches {first}, {second} not inside {lo}..{hi}")
            self.assertEqual(frozenset(app._marked), marked_with_first)
            self.assertNotEqual(
                style_of(first), first_as_match,
                "the old match must lose its match styling")
            self.assertEqual(
                style_of(second), first_as_match,
                "the new match must gain it")

    async def test_marks_are_lifted_cleanly(self):
        """A repaint must restore what it overwrote, not leave a trail."""
        from frozenagent.capture_log import CaptureLog
        app = self.app_mod.FrozenAgentApp(self.rid)
        async with app.run_test(size=(100, 24)) as pilot:
            await self._to_top(app, pilot)
            log = app.query_one("#fa-log", CaptureLog)

            def rows():
                # Text AND style per segment: a mark changes the style, never
                # the text, so a text-only comparison cannot see a trail.
                return [[(seg.text, str(seg.style)) for seg in log.lines[i]]
                        for i in range(6)]

            before = rows()
            for _ in range(3):
                await pilot.press("shift+down")
            # Precondition: the range (lines 0..3) is inside the compared rows
            # and visibly painted, so the comparison below can fail.
            self.assertEqual(app._marked, {0, 1, 2, 3})
            self.assertNotEqual(rows()[:4], before[:4])
            await pilot.press("escape")
            await pilot.pause()
            after = rows()
            self.assertEqual(before, after)
            self.assertEqual(app._pristine, {},
                             "every saved strip must be handed back")


class NavigationCursorTests(_AppCase):

    async def test_G_then_shift_down_selects_at_the_BOTTOM(self):
        """`_cursor` must follow navigation, not only selection.

        Before this, `G` moved the viewport while the cursor stayed at 0, so the
        next `shift+down` grew a range from the opening lines and `y` copied
        text the user had navigated away from.
        """
        copied: list[str] = []
        app = self.make_app()
        async with app.run_test(size=(80, 12)) as pilot:
            self.app_mod.copy_to_system_clipboard = (
                lambda _a, text: copied.append(text)
            )
            await pilot.press("G")
            await pilot.press("shift+down")
            await pilot.press("y")
            await pilot.pause()
        self.assertEqual(copied, ["done"])          # the LAST line, not the first

    async def test_search_then_shift_down_selects_at_the_HIT(self):
        copied: list[str] = []
        app = self.make_app()
        async with app.run_test(size=(80, 12)) as pilot:
            self.app_mod.copy_to_system_clipboard = (
                lambda _a, text: copied.append(text)
            )
            app._search_term = "bravo"              # line 4: "alpha bravo charlie"
            app.action_search_next()
            await pilot.press("shift+down")
            await pilot.press("y")
            await pilot.pause()
        self.assertEqual(copied, ["alpha bravo charlie\ndone"])


class DegradedCaptureTests(_AppCase):

    async def test_an_unreadable_ANSI_falls_back_to_the_surviving_text(self):
        """The two files fail independently; text alone is still a capture."""
        ansi = self.fx.frozen / self.RECORD_ID / "capture.ansi"
        ansi.unlink()
        app = self.make_app()
        async with app.run_test(size=(140, 20)) as pilot:
            await pilot.pause()
            from frozenagent.capture_log import CaptureLog
            log = app.query_one("#fa-log", CaptureLog)
            rendered = "\n".join(str(s.text) for s in log.lines)
            self.assertIn("alpha bravo charlie", rendered)
            self.assertNotIn("capture file missing", rendered)
            self.assertIn("colour unavailable", _header_plain(app))

    async def test_the_header_names_a_missing_capture(self):
        """The body says so; the header is what a user reads first.

        And it must read as "missing", not "broken" — restore / re-pick / drop
        are all still available on the record.
        """
        for name in ("capture.ansi", "capture.txt"):
            (self.fx.frozen / self.RECORD_ID / name).unlink()
        app = self.make_app()
        async with app.run_test(size=(150, 20)) as pilot:
            await pilot.pause()
            self.assertIn("capture missing", _header_plain(app))
            self.assertTrue(app.check_action("restore", ()))
            self.assertTrue(app.check_action("drop", ()))

    async def test_the_header_flags_missing_colour_data(self):
        (self.fx.frozen / self.RECORD_ID / "capture.ansi").unlink()
        app = self.make_app()
        async with app.run_test(size=(150, 20)) as pilot:
            await pilot.pause()
            self.assertIn("colour data missing", _header_plain(app))
            self.assertNotIn("capture missing", _header_plain(app))

    async def test_the_plain_toggle_cannot_blank_a_text_only_capture(self):
        ansi = self.fx.frozen / self.RECORD_ID / "capture.ansi"
        ansi.unlink()
        app = self.make_app()
        async with app.run_test(size=(140, 20)) as pilot:
            await pilot.pause()
            await pilot.press("r")
            await pilot.pause()
            from frozenagent.capture_log import CaptureLog
            log = app.query_one("#fa-log", CaptureLog)
            rendered = "\n".join(str(s.text) for s in log.lines)
            self.assertIn("alpha bravo charlie", rendered)


class ScrollCursorTests(unittest.IsolatedAsyncioTestCase):
    """Selection must follow ORDINARY scrolling, not just our own navigations.

    `pagedown`, the mouse wheel and a scrollbar drag go straight through
    `RichLog` and never reach the app, so binding a fixed list of keys cannot
    cover them. The contract is derived from the viewport instead. Needs content
    LONGER than the viewport — a six-line fixture cannot scroll and so cannot
    see this at all.
    """

    LINES = 400

    def setUp(self) -> None:
        self.fx = _StoreFixture()
        self.addCleanup(self.fx.cleanup)
        rid = "5ca11ab1"
        d = self.fx.frozen / rid
        d.mkdir(parents=True)
        body = "\n".join(f"row {i:04d}" for i in range(self.LINES))
        (d / "capture.ansi").write_text(body + "\n")
        (d / "capture.txt").write_text(body + "\n")
        self.fx.write([_record(rid, capture_ansi=str(d / "capture.ansi"),
                               capture_txt=str(d / "capture.txt"),
                               capture_lines=self.LINES)])
        import frozenagent.frozenagent_app as app_mod
        self.app_mod = app_mod
        self._real_tmux = app_mod._TMUX
        app_mod._TMUX = FakeTmux()
        self.addCleanup(lambda: setattr(app_mod, "_TMUX", self._real_tmux))
        os.environ.pop("TMUX_PANE", None)
        self.rid = rid

    async def test_selection_follows_a_plain_scroll(self):
        from frozenagent.capture_log import CaptureLog
        copied: list[str] = []
        app = self.app_mod.FrozenAgentApp(self.rid)
        async with app.run_test(size=(60, 12)) as pilot:
            self.app_mod.copy_to_system_clipboard = (
                lambda _a, text: copied.append(text)
            )
            await pilot.press("g")                 # top
            await pilot.pause()
            log = app.query_one("#fa-log", CaptureLog)
            # Scroll the WIDGET directly — the path no key binding of ours sees.
            log.scroll_to(y=100, animate=False)
            await pilot.pause()
            self.assertGreater(int(log.scroll_offset.y), 50,
                               "fixture must actually scroll")
            await pilot.press("shift+down")
            await pilot.press("y")
            await pilot.pause()
        self.assertTrue(copied, "nothing was copied")
        first = copied[0].splitlines()[0]
        self.assertNotEqual(first, "row 0000",
                            "the range must not start at the top after a scroll")
        self.assertIn("row 01", first)


class TransitionalMountTests(_AppCase):
    """A replacement viewer routinely mounts on a record that is still moving.

    `agent_restore._rollback` respawns the stand-in BEFORE it calls
    `standin-respawned`, so the new viewer arrives while the record is
    `aborting`. It dispatched nothing itself, so without a settle watch its
    header would show `aborting` forever and never surface the failure that
    lands milliseconds later.
    """

    async def test_the_header_follows_a_settlement_it_did_not_start(self):
        ansi = str(self.fx.frozen / self.RECORD_ID / "capture.ansi")
        txt = str(self.fx.frozen / self.RECORD_ID / "capture.txt")
        self.fx.write([_record(
            self.RECORD_ID, capture_ansi=ansi, capture_txt=txt,
            state="aborting", restore_attempts=1, op_nonce="bbbbbbbb",
        )])
        app = self.make_app()
        async with app.run_test(size=(150, 20)) as pilot:
            await pilot.pause()
            self.assertIn("aborting", _header_plain(app))
            # Recovery completes, exactly as `standin_respawned` leaves it:
            # back to `frozen`, lease CLEARED, error retained.
            self.fx.write([_record(
                self.RECORD_ID, capture_ansi=ansi, capture_txt=txt,
                state="frozen", restore_attempts=1, op_nonce="",
                last_error="bbbbbbbb:agent_exited",
            )])
            await pilot.pause(self.app_mod.POLL_INTERVAL * 1.5)
            header = _header_plain(app)
            self.assertNotIn("aborting", header)
            self.assertIn("last restore failed: agent_exited", header)


class PersistedFailureTests(_AppCase):
    """The failure the replacement viewer shows must be one the engine WRITES."""

    def test_restore_abort_persists_the_reason_for_every_outcome(self):
        """Driven through the real store verb, not a hand-inserted value.

        `agent_exited` — the ordinary "the resumed agent died immediately" case
        — was never persisted: only the hook's `session_mismatch` ever reached
        `last_error`. So the persisted-failure note was dead on the main path,
        and a test that inserted the value by hand could not tell.
        """
        import agent_sessions as A

        for reason in ("agent_exited", "respawn", "launch_refused"):
            with self.subTest(reason=reason):
                sf = A.SessionsFile()
                sf, line = A.upsert(sf, root="/tmp/proj", window="w",
                                    pane="%1", pane_pid=1,
                                    pane_alive=lambda pid: True)
                rid = line.split(":")[1].split("|")[0]
                sf, fl = A.freeze_begin(sf, rid, capture_ansi="/a",
                                        capture_txt="/b", lines=1,
                                        owner_pid=os.getpid())
                sf, _ = A.freeze_commit(sf, rid, nonce=fl.split("|")[1],
                                        pane="%1", pane_pid=1)
                sf, rl = A.restore_begin(sf, rid, mode="resume",
                                         owner_pid=os.getpid())
                nonce = rl.split("|")[1]
                sf, _ = A.restore_abort(sf, rid, nonce=nonce, error=reason)
                self.assertEqual(sf.by_id(rid).last_error, f"{nonce}:{reason}")
                # …and it SURVIVES the recovery that clears the lease.
                sf, _ = A.standin_respawned(sf, rid, nonce=nonce, pane="%1",
                                            pane_pid=2)
                rec = sf.by_id(rid)
                self.assertEqual(rec.op_nonce, "")
                self.assertEqual(rec.last_error, f"{nonce}:{reason}")
                self.assertEqual(
                    self.app_mod.FrozenAgentApp._persisted_note(rec),
                    f"last restore failed: {reason} — capture kept",
                )


class ActionArgvTests(_AppCase):

    async def test_restore_repick_and_drop_argv(self):
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.press("R")
            await pilot.pause()
        argvs = self.tmux.run_shell_argvs()
        self.assertEqual(len(argvs), 1)
        self.assertIn(f"aitask_frozen.sh restore {self.RECORD_ID}", argvs[0][2])

    async def _dispatch_notes(self, agent_string: str,
                              agent_kind: str | None = None) -> list[str]:
        self.fx.write([_record(
            self.RECORD_ID, agent_string=agent_string,
            agent_kind=(agent_sessions_kind(agent_string)
                        if agent_kind is None else agent_kind),
            capture_ansi=str(self.fx.frozen / self.RECORD_ID / "capture.ansi"),
            capture_txt=str(self.fx.frozen / self.RECORD_ID / "capture.txt"),
        )])
        app = self.make_app()
        seen: list[str] = []
        original = app.notify

        def spy(message, **kwargs):
            seen.append(str(message))
            return original(message, **kwargs)

        app.notify = spy
        # The preflight resolves a string-less record's `raw` default (t2109);
        # pin it to the same CLI so the restore goes ahead.
        with patch.object(self.app_mod.agent_restore, "_raw_agent_string",
                          return_value="claudecode/sonnet5_5"):
            async with app.run_test(size=(80, 20)) as pilot:
                await pilot.press("R")
                await pilot.pause()
        self.assertEqual(len(self.tmux.run_shell_argvs()), 1,
                         "the warning must not stop the restore")
        return seen

    async def test_restoring_a_record_with_no_agent_string_says_so_at_dispatch(self):
        """t1850: the default model is used, and the viewer is replaced on
        success, so dispatch is the only moment the user can be told. The
        record names its CLI (t2109), or the preflight would refuse it."""
        import agent_sessions
        seen = await self._dispatch_notes("", agent_kind="claudecode")
        self.assertIn(agent_sessions.UNKNOWN_MODEL_NOTE, seen)

    async def test_a_known_agent_string_restores_without_the_warning(self):
        import agent_sessions
        seen = await self._dispatch_notes("claudecode/opus5")
        self.assertNotIn(agent_sessions.UNKNOWN_MODEL_NOTE, seen)

    async def test_repick_is_refused_without_a_task_id(self):
        self.fx.write([_record(
            self.RECORD_ID, task_id="",
            capture_ansi=str(self.fx.frozen / self.RECORD_ID / "capture.ansi"),
            capture_txt=str(self.fx.frozen / self.RECORD_ID / "capture.txt"),
        )])
        app = self.make_app()
        seen: list[str] = []
        original = app.notify

        def spy(message, **kwargs):
            seen.append(str(message))
            return original(message, **kwargs)

        app.notify = spy
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.press("P")
            await pilot.pause()
        self.assertEqual(self.tmux.run_shell_argvs(), [],
                         "re-pick must issue no coordinator call without a task id")
        # The refusal itself, so an unbound key cannot pass this vacuously.
        self.assertTrue(any("no task id" in m for m in seen), seen)

    async def test_shift_p_repicks_with_the_task_id(self):
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.press("P")
            await pilot.pause()
        argvs = self.tmux.run_shell_argvs()
        self.assertEqual(len(argvs), 1)
        self.assertIn(f"aitask_frozen.sh restore {self.RECORD_ID} --repick",
                      argvs[0][2])

    async def test_plain_p_no_longer_repicks(self):
        """t2049: re-pick moved to `P`; the default record HAS a task id, so a
        still-bound `p` would dispatch here."""
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.press("p")
            await pilot.pause()
        self.assertEqual(self.tmux.run_shell_argvs(), [],
                         "plain p must no longer re-pick")

    async def test_drop_argv_after_confirmation(self):
        app = self.make_app()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("k")
            await pilot.pause()
            self.assertIsInstance(app.screen, self.app_mod.ConfirmDialog)
            await pilot.press("y")
            await pilot.pause()
        argvs = self.tmux.run_shell_argvs()
        self.assertEqual(len(argvs), 1)
        self.assertIn(f"aitask_frozen.sh drop {self.RECORD_ID}", argvs[0][2])

    async def test_cancelling_the_confirm_dispatches_nothing(self):
        app = self.make_app()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("k")
            await pilot.pause()
            await pilot.press("escape")
            await pilot.pause()
        self.assertEqual(self.tmux.run_shell_argvs(), [])


class RestoreOutcomeTests(_AppCase):
    """The correlation rules a detached coordinator forces on the viewer."""

    async def test_a_stale_last_error_is_not_reported_as_this_restore_failing(self):
        """The pin for the pre-begin gate.

        The record carries an error from an EARLIER attempt. `restore-begin`
        would have cleared it, but the coordinator has not run yet — so a poll
        firing now must say "dispatching…", never "restore failed".
        """
        ansi = str(self.fx.frozen / self.RECORD_ID / "capture.ansi")
        txt = str(self.fx.frozen / self.RECORD_ID / "capture.txt")
        # The realistic shape of a record whose PREVIOUS restore failed: back at
        # `frozen`, lease cleared by `standin-respawned`, but `last_error` still
        # naming that older attempt's nonce.
        self.fx.write([_record(
            self.RECORD_ID, capture_ansi=ansi, capture_txt=txt,
            restore_attempts=1, op_nonce="",
            last_error="aaaaaaaa:session_mismatch",
        )])
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.press("R")
            await pilot.pause()
            self.assertEqual(app._header_note, "dispatching…")
            # Tick the poll with the store UNCHANGED — the coordinator has not
            # reached `restore-begin`, so nothing may be concluded.
            app._poll_restore(self.RECORD_ID, (1, ""), {"t": 0.0})
            await pilot.pause()
            self.assertEqual(app._header_note, "dispatching…")
            self.assertIn(self.RECORD_ID, app._pending)

            # Now the coordinator starts: attempts bumps, a NEW nonce, and the
            # store has cleared the old error. Only now may an error count.
            self.fx.write([_record(
                self.RECORD_ID, capture_ansi=ansi, capture_txt=txt,
                state="frozen", restore_attempts=2, op_nonce="bbbbbbbb",
                last_error="bbbbbbbb:agent_exited",
            )])
            app._poll_restore(self.RECORD_ID, (1, ""), {"t": 1.0})
            await pilot.pause()
            self.assertIn("agent_exited", app._header_note)
            self.assertIn("capture kept", app._header_note)
            self.assertNotIn(self.RECORD_ID, app._pending)

    async def test_a_failure_survives_the_REAL_recovery_transitions(self):
        """Driven through the store's own verbs, not a hand-built record.

        The recovery a failed restore actually performs is
        `restore-abort` -> `standin-respawned`, and `standin_respawned` CLEARS
        the lease while PRESERVING `last_error`. A poll that re-read `op_nonce`
        and prefix-matched the error against it therefore matched nothing once
        recovery had run, fell through, and reported the failure as a timeout.
        A fixture that keeps a nonce cannot see that — real recovery clears it.
        """
        import agent_sessions as A

        ansi = str(self.fx.frozen / self.RECORD_ID / "capture.ansi")
        txt = str(self.fx.frozen / self.RECORD_ID / "capture.txt")

        # Build the post-recovery record by running the real transitions.
        sf = A.SessionsFile()
        sf, line = A.upsert(sf, root="/tmp/proj", window="agent-pick-1705",
                            pane="%9", pane_pid=4242,
                            pane_alive=lambda pid: True)
        rid = line.split(":")[1].split("|")[0]
        rec = sf.by_id(rid)
        rec.capture_ansi, rec.capture_txt = ansi, txt
        sf, fline = A.freeze_begin(sf, rid, capture_ansi=ansi, capture_txt=txt,
                                   lines=6, owner_pid=os.getpid())
        sf, _ = A.freeze_commit(sf, rid, nonce=fline.split("|")[1],
                                pane="%9", pane_pid=4242)
        sf, rline = A.restore_begin(sf, rid, mode="resume",
                                    owner_pid=os.getpid())
        nonce = rline.split("|")[1]
        sf.by_id(rid).last_error = f"{nonce}:session_mismatch"
        sf, _ = A.restore_abort(sf, rid, nonce=nonce)
        sf, _ = A.standin_respawned(sf, rid, nonce=nonce, pane="%9",
                                    pane_pid=8888)

        settled = sf.by_id(rid)
        self.assertEqual(settled.state, "frozen")
        self.assertEqual(settled.op_nonce, "",
                         "real recovery clears the lease — that is the point")
        self.assertTrue(settled.last_error, "…while keeping the error")

        self.fx.write([{k: v for k, v in vars(settled).items()}])
        app = self.app_mod.FrozenAgentApp(rid)
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.press("R")
            await pilot.pause()
            app._poll_restore(rid, (0, ""), {"t": 1.0})
            await pilot.pause()
            self.assertIn("session_mismatch", app._header_note)
            self.assertIn("capture kept", app._header_note)

    async def test_a_replacement_viewer_shows_the_persisted_failure(self):
        """The dispatching viewer is gone by the time the outcome lands.

        A failed restore respawns the stand-in, so a NEW viewer mounts on a
        `frozen` record carrying `last_error`. Without surfacing it the user
        sees a plain `frozen` header and no sign their restore was attempted.
        """
        ansi = str(self.fx.frozen / self.RECORD_ID / "capture.ansi")
        txt = str(self.fx.frozen / self.RECORD_ID / "capture.txt")
        self.fx.write([_record(
            self.RECORD_ID, capture_ansi=ansi, capture_txt=txt,
            state="frozen", restore_attempts=1, op_nonce="",
            last_error="aaaaaaaa:agent_exited",
        )])
        app = self.make_app()
        async with app.run_test(size=(140, 20)) as pilot:
            await pilot.pause()
            self.assertIn("last restore failed: agent_exited",
                          _header_plain(app))

    async def test_a_timeout_never_reads_as_success(self):
        """Still transitional at the grace = unknown, not restored."""
        ansi = str(self.fx.frozen / self.RECORD_ID / "capture.ansi")
        txt = str(self.fx.frozen / self.RECORD_ID / "capture.txt")
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.press("R")
            await pilot.pause()
            self.fx.write([_record(
                self.RECORD_ID, capture_ansi=ansi, capture_txt=txt,
                state="restoring", restore_attempts=1, op_nonce="bbbbbbbb",
            )])
            app._poll_restore(self.RECORD_ID, (0, ""),
                              {"t": self.app_mod.DISPATCH_GRACE + 31.0})
            await pilot.pause()
            self.assertIn("reconcile", app._header_note)
            self.assertNotIn("restored", app._header_note)

    async def test_liveness_ack_reads_as_success(self):
        """`liveness`: nothing proved the session within the grace. Still a
        success (amendment B4)."""
        ansi = str(self.fx.frozen / self.RECORD_ID / "capture.ansi")
        txt = str(self.fx.frozen / self.RECORD_ID / "capture.txt")
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.press("R")
            await pilot.pause()
            self.fx.write([_record(
                self.RECORD_ID, capture_ansi=ansi, capture_txt=txt,
                state="live", restore_attempts=1, op_nonce="",
                ack="liveness",
            )])
            app._poll_restore(self.RECORD_ID, (0, ""), {"t": 1.0})
            await pilot.pause()
            self.assertIn("restored, unverified", app._header_note)
            self.assertNotIn("fail", app._header_note.lower())

    async def test_dispatch_grace_expiry(self):
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.press("R")
            await pilot.pause()
            app._poll_restore(self.RECORD_ID, (0, ""),
                              {"t": self.app_mod.DISPATCH_GRACE})
            await pilot.pause()
            self.assertIn("did not start", app._header_note)
            self.assertNotIn(self.RECORD_ID, app._pending)


class _FakeTimer:
    def stop(self): pass


class RestorePollDeadlineTests(_AppCase):
    """How long the viewer watches a dispatched restore before crying stall.

    The deadline belongs to the COORDINATOR, not to the watcher: `agent_restore`
    gives a `restoring` record up to the project's `frozen.restore_ack_grace` to
    be acknowledged by its replacement agent's SessionStart hook before it may be
    liveness-confirmed instead. The viewer shipped a fixed 40s, which is right at
    the default grace and wrong at every other one — a project that raised the
    grace saw a spurious stall on every SUCCESSFUL restore, and never the
    success. Twin of `test_monitor_frozen_filter.RestorePollDeadlineTests`.
    """

    def _project(self, grace: int | None) -> str:
        """A temp project root, optionally configuring `frozen.restore_ack_grace`."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        if grace is not None:
            meta = root / "aitasks" / "metadata"
            meta.mkdir(parents=True)
            (meta / "project_config.yaml").write_text(
                f"frozen:\n  restore_ack_grace: {grace}\n")
        return str(root)

    def _mount_on(self, root: str, **over):
        """Rewrite the fixture record under `root` and return an unmounted app."""
        ansi, txt = self.fx.capture(self.RECORD_ID)
        self.fx.write([_record(self.RECORD_ID, root=root,
                               capture_ansi=ansi, capture_txt=txt, **over)])
        return self.make_app()

    async def _timeouts(self, root: str) -> list[float]:
        """Every `settle_timeout` the REAL dispatch → tick path hands the verdict.

        Driving the production path (press `R`, capture the timer callback, run
        it) is the point: asserting on the helper alone would not catch a
        dispatch that forgot to pass what it computed.
        """
        seen: list[float] = []

        def spy(rec, prev, elapsed, *, dispatch_grace, settle_timeout):
            seen.append(settle_timeout)
            return False, "", False

        app = self._mount_on(root)
        async with app.run_test(size=(80, 20)) as pilot:
            ticks: list = []
            app.set_interval = lambda interval, fn: ticks.append(fn) or _FakeTimer()
            await pilot.press("R")
            await pilot.pause()
            # `agent_sessions` is the shared module object, so this must be a
            # SCOPED patch — a raw assignment leaks into every other module in
            # the same suite process.
            with patch.object(self.app_mod.agent_sessions, "restore_verdict", spy):
                self.assertTrue(ticks, "the restore dispatched no poll timer")
                ticks[0]()
        return seen

    async def test_the_deadline_follows_the_projects_configured_grace(self):
        """THE defect: a 40s watcher on a 60s grace calls every successful
        restore a stall."""
        seen = await self._timeouts(self._project(60))
        self.assertTrue(seen)
        self.assertGreater(seen[0], 60.0,
                           "the viewer gives up before the coordinator does")

    async def test_the_default_grace_keeps_the_value_the_viewer_shipped(self):
        """Negative control and compatibility pin: at the default grace this is
        still 10 dispatch + 20 ack + 10 slack. The old constant was right for the
        default and wrong as a constant — which is also why the t1705_7
        characterization control stays green across this change, unedited."""
        self.assertEqual((await self._timeouts(self._project(None)))[0], 40.0)

    async def test_the_grace_is_read_from_the_records_root_not_the_cwd(self):
        """A stand-in's cwd is wherever the frozen agent's pane started, which
        need not be the project the record belongs to."""
        seen = await self._timeouts(self._project(90))
        self.assertGreater(seen[0], 90.0)

    async def test_the_three_argument_fallback_is_root_aware_too(self):
        """The `settle_timeout=None` path, which nothing else reaches at a
        non-default grace.

        Every test above enters through `_start_restore`, which injects the
        deadline it computed — so a change that left this fallback hardcoded at
        40.0 (or reading the cwd instead of the record) would keep them all
        green. Three positional arguments only: the pre-fix signature, and the
        one the characterization control uses.
        """
        app = self._mount_on(self._project(60))
        async with app.run_test(size=(80, 20)) as pilot:
            app.set_interval = lambda interval, fn: _FakeTimer()
            await pilot.press("R")
            await pilot.pause()
            ansi, txt = self.fx.capture(self.RECORD_ID)
            self.fx.write([_record(
                self.RECORD_ID, root=app._view.by_id(self.RECORD_ID).root,
                capture_ansi=ansi, capture_txt=txt,
                state="restoring", restore_attempts=1, op_nonce="bbbbbbbb",
            )])

            # 41s: past the old constant, inside the derived 80s.
            app._poll_restore(self.RECORD_ID, (0, ""), {"t": 40.0})
            await pilot.pause()
            self.assertEqual(app._header_note, "dispatching…")
            self.assertIn(self.RECORD_ID, app._pending)

            # 81s: past the DERIVED deadline — so the fallback is pinned to a
            # real deadline, not to "no deadline".
            app._poll_restore(self.RECORD_ID, (0, ""), {"t": 80.0})
            await pilot.pause()
            self.assertIn("reconcile", app._header_note)
            self.assertNotIn(self.RECORD_ID, app._pending)

    async def test_a_restore_inside_the_configured_grace_is_not_reported_as_a_stall(self):
        """The end-to-end behavioural pin: real verdict, real timer callback, no
        spy. This is what the user sees — a restore still legitimately in flight
        must not be reported as a stall, and must still be reported as one once
        the derived deadline really passes."""
        app = self._mount_on(self._project(60))
        async with app.run_test(size=(80, 20)) as pilot:
            ticks: list = []
            app.set_interval = lambda interval, fn: ticks.append(fn) or _FakeTimer()
            await pilot.press("R")
            await pilot.pause()
            ansi, txt = self.fx.capture(self.RECORD_ID)
            self.fx.write([_record(
                self.RECORD_ID, root=app._view.by_id(self.RECORD_ID).root,
                capture_ansi=ansi, capture_txt=txt,
                state="restoring", restore_attempts=1, op_nonce="bbbbbbbb",
            )])
            tick = ticks[0]

            for _ in range(41):        # 41s elapsed — past the old 40s constant
                tick()
            await pilot.pause()
            self.assertEqual(app._header_note, "dispatching…")
            self.assertIn(self.RECORD_ID, app._pending)

            for _ in range(40):        # 81s — past the derived 80s deadline
                tick()
            await pilot.pause()
            self.assertIn("reconcile", app._header_note)
            self.assertNotIn(self.RECORD_ID, app._pending)


class PlainKeysContractTests(_AppCase):
    """`R` / `P` stay exactly as they were (t2392_2 pre-phase
    `pin_plain_repick_contract`): argv, dispatch grace and settle timeout.

    Written before `C` ("re-pick with context") existed and required to pass
    unchanged after it — the context build only ever widens a `C` dispatch.
    """

    # Borrowed, not inherited: inheriting would re-run that class's tests.
    _project = RestorePollDeadlineTests._project
    _mount_on = RestorePollDeadlineTests._mount_on

    async def _dispatch(self, key: str) -> tuple[list[list[str]], list[float]]:
        seen: list[float] = []

        def spy(rec, prev, elapsed, *, dispatch_grace, settle_timeout):
            seen.append(settle_timeout)
            return False, "", False

        app = self._mount_on(self._project(None))
        async with app.run_test(size=(80, 20)) as pilot:
            ticks: list = []
            app.set_interval = lambda interval, fn: ticks.append(fn) or _FakeTimer()
            await pilot.press(key)
            await pilot.pause()
            with patch.object(self.app_mod.agent_sessions, "restore_verdict", spy):
                self.assertTrue(ticks, "no poll timer was started")
                ticks[0]()
        return self.tmux.run_shell_argvs(), seen

    def test_the_dispatch_grace_is_unchanged(self):
        self.assertEqual(10.0, self.app_mod.DISPATCH_GRACE)

    async def test_plain_repick_argv_and_settle_timeout(self):
        import agent_frozen_ops
        argvs, seen = await self._dispatch("P")
        self.assertEqual(1, len(argvs))
        self.assertTrue(argvs[0][2].endswith(
            f"aitask_frozen.sh restore {self.RECORD_ID} --repick"), argvs[0][2])
        self.assertEqual(agent_frozen_ops.restore_settle_timeout(
            None, dispatch_grace=self.app_mod.DISPATCH_GRACE), seen[0])

    async def test_plain_restore_argv_and_settle_timeout(self):
        import agent_frozen_ops
        argvs, seen = await self._dispatch("R")
        self.assertEqual(1, len(argvs))
        self.assertTrue(argvs[0][2].endswith(
            f"aitask_frozen.sh restore {self.RECORD_ID}"), argvs[0][2])
        self.assertEqual(agent_frozen_ops.restore_settle_timeout(
            None, dispatch_grace=self.app_mod.DISPATCH_GRACE), seen[0])


class RepickContextKeyTests(_AppCase):
    """`C`: re-pick with context (t2392_2) — off-thread preflight, then dispatch."""

    CMD = "env AITASK_AGENT_STRING=claudecode/opus5 claude '/aitask-pick 1705'"

    def _patch_gate(self, *, launch=None, blocker=None):
        ar = self.app_mod.agent_restore
        p1 = patch.object(ar, "repick_launch",
                          launch or (lambda rec: (self.CMD, "claudecode/opus5")))
        p2 = patch.object(ar, "context_blocker", blocker or (lambda rec, cmd, agent: ""))
        p1.start(), p2.start()
        self.addCleanup(p1.stop)
        self.addCleanup(p2.stop)

    def _spy_notes(self, app) -> list[str]:
        seen: list[str] = []
        original = app.notify

        def spy(message, **kwargs):
            seen.append(str(message))
            return original(message, **kwargs)
        app.notify = spy
        return seen

    async def _settle(self, app, pilot):
        await app.workers.wait_for_complete()
        await pilot.pause()

    async def test_C_drives_the_real_worker_path_and_dispatches_with_context(self):
        self._patch_gate()
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.press("C")
            await self._settle(app, pilot)
            self.assertEqual({}, app._ctx_tokens)
            self.assertEqual("re-pick+ctx", app._pending.get(self.RECORD_ID))
        argvs = self.tmux.run_shell_argvs()
        self.assertEqual(1, len(argvs))
        self.assertTrue(argvs[0][2].endswith(
            f"aitask_frozen.sh restore {self.RECORD_ID} --repick --with-context"),
            argvs[0][2])

    async def test_C_is_refused_without_a_task_id(self):
        self._patch_gate()
        self.fx.write([_record(
            self.RECORD_ID, task_id="",
            capture_ansi=str(self.fx.frozen / self.RECORD_ID / "capture.ansi"),
            capture_txt=str(self.fx.frozen / self.RECORD_ID / "capture.txt"))])
        app = self.make_app()
        seen = self._spy_notes(app)
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.press("C")
            await self._settle(app, pilot)
        self.assertEqual([], self.tmux.run_shell_argvs())
        self.assertTrue(any("no task id" in m for m in seen), seen)

    async def test_keys_are_greyed_while_the_preflight_runs(self):
        import threading
        gate = threading.Event()
        self.addCleanup(gate.set)

        def held(rec):
            gate.wait(10)
            return self.CMD, "claudecode/opus5"
        self._patch_gate(launch=held)
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.press("C")
            await pilot.pause()
            for action in ("restore", "repick", "repick_context", "drop"):
                self.assertFalse(app.check_action(action, ()), action)
            await pilot.press("C")
            await pilot.press("P")
            await pilot.pause()
            self.assertEqual([], self.tmux.run_shell_argvs())
            gate.set()
            await self._settle(app, pilot)
        self.assertEqual(1, len(self.tmux.run_shell_argvs()))

    async def test_the_rendered_footer_follows_a_held_then_refused_preflight(self):
        """The footer re-reads `check_action` only on a refresh: the four keys
        render enabled, then visible-but-DISABLED while the preflight is held,
        then enabled again after the refusal."""
        import threading
        from textual.widgets._footer import FooterKey
        gate = threading.Event()
        self.addCleanup(gate.set)

        def held(rec):
            gate.wait(10)
            return self.CMD, "claudecode/opus5"
        self._patch_gate(launch=held,
                         blocker=lambda *a: "context_unsupported:destination")
        actions = ("restore", "repick", "repick_context", "drop")

        def rendered(app) -> dict:
            keys = {k.action: k for k in app.query(FooterKey)}
            self.assertLessEqual(set(actions), set(keys), "a key vanished")
            # `FooterKey` renders a disabled binding through its `-disabled`
            # class; its `disabled` attribute stays False.
            return {a: keys[a].has_class("-disabled") for a in actions}
        app = self.make_app()
        async with app.run_test(size=(120, 20)) as pilot:
            await pilot.pause()
            self.assertEqual(dict.fromkeys(actions, False), rendered(app))
            await pilot.press("C")
            await pilot.pause()
            await pilot.pause()
            self.assertEqual(dict.fromkeys(actions, True), rendered(app))
            gate.set()
            await self._settle(app, pilot)
            await pilot.pause()
            self.assertEqual(dict.fromkeys(actions, False), rendered(app))
        self.assertEqual([], self.tmux.run_shell_argvs())

    async def test_refusals_notify_and_dispatch_nothing(self):
        """The REAL gate: a record that would relaunch as OpenCode, and a project
        (the fixture's /tmp/proj) that ships no consumer."""
        cases = (
            ("env AITASK_AGENT_STRING=opencode/glm opencode '/aitask-pick 1705'",
             "would relaunch as opencode — use P"),
            (self.CMD, "this project has no consumer — use P"),
        )
        for cmd, text in cases:
            with self.subTest(text=text):
                self.tmux.calls.clear()
                ar = self.app_mod.agent_restore
                with patch.object(ar, "pick_launch_argv", return_value=(cmd, "w")):
                    app = self.make_app()
                    seen = self._spy_notes(app)
                    async with app.run_test(size=(80, 20)) as pilot:
                        await pilot.press("C")
                        await self._settle(app, pilot)
                        self.assertNotIn(self.RECORD_ID, app._pending)
                self.assertEqual([], self.tmux.run_shell_argvs())
                self.assertTrue(any(text in m for m in seen), seen)

    async def test_a_raising_preflight_clears_pending_and_notifies(self):
        def boom(rec):
            raise RuntimeError("dry-run exploded")
        self._patch_gate(launch=boom)
        app = self.make_app()
        seen = self._spy_notes(app)
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.press("C")
            await self._settle(app, pilot)
            self.assertNotIn(self.RECORD_ID, app._pending)
            self.assertEqual({}, app._ctx_tokens)
        self.assertEqual([], self.tmux.run_shell_argvs())
        self.assertTrue(any("preflight:RuntimeError" in m for m in seen), seen)

    async def test_a_stale_completion_touches_nothing(self):
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            app._pending[self.RECORD_ID] = "re-pick+ctx"
            app._ctx_tokens[self.RECORD_ID] = "current"
            app._ctx_preflight_done(self.RECORD_ID, "superseded", "")
            await pilot.pause()
            self.assertEqual("re-pick+ctx", app._pending[self.RECORD_ID])
            self.assertEqual("current", app._ctx_tokens[self.RECORD_ID])
        self.assertEqual([], self.tmux.run_shell_argvs())

    async def test_the_settle_timeout_is_widened_by_the_build_budget_only(self):
        import agent_frozen_ops
        self._patch_gate()
        seen: list[float] = []

        def spy(rec, prev, elapsed, *, dispatch_grace, settle_timeout):
            seen.append(settle_timeout)
            return False, "", False
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            ticks: list = []
            app.set_interval = lambda interval, fn: ticks.append(fn) or _FakeTimer()
            await pilot.press("C")
            await self._settle(app, pilot)
            with patch.object(self.app_mod.agent_sessions, "restore_verdict", spy):
                ticks[0]()
        plain = agent_frozen_ops.restore_settle_timeout(
            "/tmp/proj", dispatch_grace=self.app_mod.DISPATCH_GRACE)
        self.assertEqual(plain + agent_frozen_ops.CONTEXT_BUILD_BUDGET, seen[0])

    def test_a_restoring_record_inside_the_widened_window_is_not_done(self):
        import agent_frozen_ops
        import agent_sessions
        plain = agent_frozen_ops.restore_settle_timeout(
            None, dispatch_grace=self.app_mod.DISPATCH_GRACE)
        widened = plain + agent_frozen_ops.CONTEXT_BUILD_BUDGET
        rec = agent_sessions.SessionRecord(**_record(
            self.RECORD_ID, state="restoring", restore_attempts=1, op_nonce="bbbbbbbb"))
        done, _, _ = agent_sessions.restore_verdict(
            rec, 0, plain + 1.0, dispatch_grace=self.app_mod.DISPATCH_GRACE,
            settle_timeout=widened)
        self.assertFalse(done)

    def test_the_app_does_not_import_repick_context(self):
        code = ("import sys; sys.path[:0]=[%r,%r]; import frozenagent.frozenagent_app; "
                "print('repick_context' in sys.modules)") % (
            str(PROJECT_DIR / ".aitask-scripts"), str(PROJECT_DIR / ".aitask-scripts" / "lib"))
        import subprocess
        out = subprocess.run([sys.executable, "-c", code], capture_output=True,
                             text=True, timeout=60)
        self.assertEqual("False", out.stdout.strip(), out.stderr)


class RepickContextTwoRowTests(_AppCase):
    """Two rows, the first preflight held: nothing is cancelled or misrouted."""

    OTHER = "aaaaaaaa"

    def setUp(self) -> None:
        super().setUp()
        self.ansi, self.txt = self.fx.capture(self.OTHER)
        self.mine = (str(self.fx.frozen / self.RECORD_ID / "capture.ansi"),
                     str(self.fx.frozen / self.RECORD_ID / "capture.txt"))
        self.fx.write(self._records())

    def _records(self, **over) -> list[dict]:
        return [
            _record(self.RECORD_ID, capture_ansi=self.mine[0], capture_txt=self.mine[1],
                    **over),
            _record(self.OTHER, window="agent-qa-99", task_id="99", pane_id="%11",
                    capture_ansi=self.ansi, capture_txt=self.txt, **over),
        ]

    async def test_a_held_first_lookup_does_not_block_or_misroute_the_second(self):
        import threading
        from textual.widgets import DataTable
        held = threading.Event()
        self.addCleanup(held.set)
        cmd = "env AITASK_AGENT_STRING=claudecode/opus5 claude x"

        def launch(rec):
            if rec["id"] == self.RECORD_ID:
                held.wait(10)
            return cmd, "claudecode/opus5"
        ar = self.app_mod.agent_restore
        with patch.object(ar, "repick_launch", launch), \
             patch.object(ar, "context_blocker", lambda *a: ""):
            app = self.make_app(None)
            async with app.run_test(size=(120, 20)) as pilot:
                ticks: dict = {}
                real_set_interval = app.set_interval

                def capture(interval, fn):
                    ticks[len(ticks)] = fn
                    return _FakeTimer()
                await pilot.pause()
                app.set_interval = capture
                started: list = []
                real_run_worker = app.run_worker

                def run_worker(*a, **k):
                    worker = real_run_worker(*a, **k)
                    started.append(worker)
                    return worker
                app.run_worker = run_worker
                table = app.query_one("#fa-list", DataTable)
                ids = [r.id for r in app._rows]
                from textual.widgets._footer import FooterKey
                actions = ("restore", "repick", "repick_context", "drop")

                async def dimmed() -> dict:
                    await pilot.pause()
                    await pilot.pause()
                    keys = {k.action: k for k in app.query(FooterKey)}
                    return {a: keys[a].has_class("-disabled") for a in actions}
                table.move_cursor(row=ids.index(self.RECORD_ID))
                await pilot.press("C")
                await pilot.pause()
                self.assertEqual(dict.fromkeys(actions, True), await dimmed(),
                                 "A's held preflight dims A's keys")
                table.move_cursor(row=ids.index(self.OTHER))
                self.assertEqual(dict.fromkeys(actions, False), await dimmed(),
                                 "idle B's keys render enabled while A is held")
                table.move_cursor(row=ids.index(self.RECORD_ID))
                self.assertEqual(dict.fromkeys(actions, True), await dimmed(),
                                 "back on A: dimmed again")
                table.move_cursor(row=ids.index(self.OTHER))
                await pilot.pause()
                await pilot.press("C")
                for _ in range(50):
                    await pilot.pause(0.05)
                    if len(self.tmux.run_shell_argvs()) == 1:
                        break
                argvs = self.tmux.run_shell_argvs()
                self.assertEqual(1, len(argvs), "B dispatches while A is held")
                self.assertIn(f"restore {self.OTHER} --repick --with-context", argvs[0][2])
                self.assertIn(self.RECORD_ID, app._pending, "A stays greyed")

                held.set()
                await app.workers.wait_for_complete()
                await pilot.pause()
                argvs = self.tmux.run_shell_argvs()
                self.assertEqual(2, len(argvs))
                self.assertIn(f"restore {self.RECORD_ID} --repick --with-context",
                              argvs[1][2], "A's dispatch is for A, though B is selected")
                self.assertEqual({}, app._ctx_tokens)
                self.assertEqual({self.RECORD_ID: "re-pick+ctx", self.OTHER: "re-pick+ctx"},
                                 app._pending)
                self.assertEqual(["SUCCESS", "SUCCESS"],
                                 [w.state.name for w in started], "no worker was cancelled")

                # Drive both verdicts to a terminal outcome.
                self.fx.write(self._records(state="frozen", restore_attempts=1,
                                            op_nonce="bbbbbbbb",
                                            last_error="bbbbbbbb:agent_exited"))
                for fn in list(ticks.values()):
                    fn()
                await pilot.pause()
                self.assertEqual({}, app._pending)
                app.set_interval = real_set_interval


class DropOutcomeTests(_AppCase):

    async def test_drop_completes_on_record_disappearance(self):
        """`drop` never reaches `restoring`/`live`; it needs its own terminal."""
        app = self.make_app()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("k")
            await pilot.pause()
            await pilot.press("y")
            await pilot.pause()
            self.assertEqual(app._header_note, "dropping…")
            self.fx.write([])                        # the coordinator removed it
            app._poll_drop(self.RECORD_ID, {"t": 1.0})
            await pilot.pause()
            self.assertIn("dropped", app._header_note)
            self.assertNotIn(self.RECORD_ID, app._pending)
            self.assertNotIn(self.RECORD_ID, app._op_timers)

    async def test_drop_grace_expiry_reports_failure(self):
        app = self.make_app()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("k")
            await pilot.pause()
            await pilot.press("y")
            await pilot.pause()
            app._poll_drop(self.RECORD_ID, {"t": self.app_mod.DROP_GRACE})
            await pilot.pause()
            self.assertIn("drop failed", app._header_note)


class RestorePreflightTests(_AppCase):
    """t2109: a resume the coordinator would refuse is refused HERE, by name.

    The coordinator runs detached and reports only through the store, and a
    refusal writes nothing there, so without the preflight the viewer reported
    "restore did not start" after the dispatch grace. Nothing goes pending on a
    refusal, so re-pick stays available.
    """

    RAW = "claudecode/sonnet5_5"

    def setUp(self) -> None:
        super().setUp()
        raw = patch.object(self.app_mod.agent_restore, "_raw_agent_string",
                           side_effect=lambda root: self.RAW)
        raw.start()
        self.addCleanup(raw.stop)

    def _write(self, **over) -> None:
        self.fx.write([_record(
            self.RECORD_ID,
            capture_ansi=str(self.fx.frozen / self.RECORD_ID / "capture.ansi"),
            capture_txt=str(self.fx.frozen / self.RECORD_ID / "capture.txt"),
            **over,
        )])

    async def _press_restore(self) -> tuple[object, list[str]]:
        """Press R; return the app (still running) and every notification."""
        app = self.make_app()
        seen: list[str] = []
        original = app.notify

        def spy(message, **kwargs):
            seen.append(str(message))
            return original(message, **kwargs)

        app.notify = spy
        return app, seen

    async def _refused(self, needle: str, *, task_id: bool = True, repick_key: str = "P"):
        app, seen = await self._press_restore()
        async with app.run_test(size=(100, 20)) as pilot:
            await pilot.press("R")
            await pilot.pause()
            self.assertEqual(self.tmux.run_shell_argvs(), [],
                             "a refused resume must dispatch nothing")
            self.assertNotIn(self.RECORD_ID, app._pending)
            self.assertIn(needle, app._header_note)
            self.assertTrue(any(needle in m for m in seen), seen)
            if task_id:
                self.assertIn(f"re-pick it instead ({repick_key})", app._header_note)
                # Re-pick stays available, and works — on the key the note names.
                self.assertTrue(app.check_action("repick", ()))
                await pilot.press(repick_key)
                await pilot.pause()
                argvs = self.tmux.run_shell_argvs()
                self.assertEqual(len(argvs), 1)
                self.assertIn(f"aitask_frozen.sh restore {self.RECORD_ID} --repick",
                              argvs[0][2])
            else:
                self.assertIn("no task id to re-pick", app._header_note)

    async def test_an_unknown_agent_is_refused_and_re_pick_stays_available(self):
        self._write(agent_string="", agent_kind="")
        await self._refused("the agent CLI that ran this session is unknown")

    async def test_an_explicit_string_against_another_kind_is_refused(self):
        self._write(agent_string="claudecode/opus5", agent_kind="codex")
        await self._refused("this is a codex session but the restore would launch claudecode")

    async def test_a_kind_only_record_of_another_cli_than_the_raw_default_is_refused(self):
        self._write(agent_string="", agent_kind="codex")
        await self._refused("this is a codex session but the restore would launch claudecode")

    async def test_a_refusal_without_a_task_id_says_there_is_nothing_to_re_pick(self):
        self._write(agent_string="", agent_kind="", task_id="")
        await self._refused("the agent CLI that ran this session is unknown", task_id=False)

    async def test_no_session_is_reported_at_once_not_as_a_dispatch_timeout(self):
        self._write(codeagent_session_id="")
        await self._refused("no session was recorded for this agent")

    async def test_a_kind_only_record_of_the_raw_defaults_cli_is_dispatched(self):
        import agent_sessions
        self._write(agent_string="", agent_kind="claudecode")
        app, seen = await self._press_restore()
        async with app.run_test(size=(100, 20)) as pilot:
            await pilot.press("R")
            await pilot.pause()
        argvs = self.tmux.run_shell_argvs()
        self.assertEqual(len(argvs), 1)
        self.assertIn(f"aitask_frozen.sh restore {self.RECORD_ID}", argvs[0][2])
        self.assertIn(agent_sessions.UNKNOWN_MODEL_NOTE, seen)

    async def test_a_rebound_repick_key_is_the_one_the_note_names(self):
        """The recovery instruction must name the key re-pick answers to now."""
        import keybinding_registry
        overrides = patch.object(
            keybinding_registry, "load_user_overrides",
            return_value={"frozenagent": {"repick": "z"}})
        overrides.start()
        self.addCleanup(overrides.stop)
        self._write(agent_string="", agent_kind="")
        await self._refused("the agent CLI that ran this session is unknown",
                            repick_key="z")

    async def test_a_rebind_saved_after_startup_is_not_advertised(self):
        """The shortcut editor saves to the registry but applies new keys only
        at the next launch. Until then the note must name the key that WORKS in
        this viewer, never the saved-but-inactive one."""
        import keybinding_registry
        self._write(agent_string="", agent_kind="")
        app, seen = await self._press_restore()
        async with app.run_test(size=(100, 20)) as pilot:
            # Saved while the viewer runs: the registry now says `z`.
            with patch.object(keybinding_registry, "load_user_overrides",
                              return_value={"frozenagent": {"repick": "z"}}):
                self.assertEqual(keybinding_registry.resolve_key("frozenagent", "repick"), "z")
                await pilot.press("R")
                await pilot.pause()
                self.assertIn("re-pick it instead (P)", app._header_note)
                self.assertNotIn("(z)", app._header_note)
                await pilot.press("z")
                await pilot.pause()
                self.assertEqual(self.tmux.run_shell_argvs(), [],
                                 "the saved key is not live yet")
                await pilot.press("P")
                await pilot.pause()
        argvs = self.tmux.run_shell_argvs()
        self.assertEqual(len(argvs), 1)
        self.assertIn(f"aitask_frozen.sh restore {self.RECORD_ID} --repick", argvs[0][2])

    async def test_the_key_comes_from_the_live_keymap_or_not_at_all(self):
        app = self.make_app()
        async with app.run_test(size=(100, 20)):
            self.assertEqual(app._active_key("repick"), "P")
            self.assertEqual(app._active_key("copy_or_quit_hint"), "Ctrl+C")
            self.assertEqual(app._active_key("no_such_action"), "",
                             "an action with no installed binding names no key")
            # `quit` also answers Textual's hidden priority ctrl+q; the
            # footer's key is the one a message names (t2462_2).
            self.assertEqual(app._active_key("quit"), "q")

    async def test_a_markup_shaped_kind_is_shown_verbatim(self):
        """The kind comes off the record as stored; it must never be parsed."""
        self._write(agent_string="claudecode/opus5", agent_kind="[bold]x")
        await self._refused("this is a [bold]x session")


class SingleFlightTests(_AppCase):
    """`drop` is legal from ANY state and takes no nonce, so it can race."""

    async def test_drop_is_refused_while_a_restore_is_pending(self):
        app = self.make_app()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("R")
            await pilot.pause()
            self.assertEqual(len(self.tmux.run_shell_argvs()), 1)
            self.assertFalse(app.check_action("drop", ()))
            await pilot.press("k")
            await pilot.pause()
            # No confirm dialog, and no second coordinator dispatched.
            self.assertNotIsInstance(app.screen, self.app_mod.ConfirmDialog)
            self.assertEqual(len(self.tmux.run_shell_argvs()), 1)

    async def test_a_repeated_restore_dispatches_once(self):
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.press("R")
            await pilot.press("R")
            await pilot.press("R")
            await pilot.pause()
            self.assertEqual(len(self.tmux.run_shell_argvs()), 1)

    async def test_bindings_come_back_after_a_terminal_outcome(self):
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.press("R")
            await pilot.pause()
            self.assertFalse(app.check_action("drop", ()))
            app._finish(self.RECORD_ID, "restored")
            await pilot.pause()
            self.assertTrue(app.check_action("drop", ()))


# ───────────────────────── list mode ──────────────────────────────────────


class ListModeTests(_AppCase):

    def setUp(self) -> None:
        super().setUp()
        ansi, txt = self.fx.capture("aaaaaaaa")
        self.fx.write([
            _record(self.RECORD_ID,
                    capture_ansi=str(self.fx.frozen / self.RECORD_ID / "capture.ansi"),
                    capture_txt=str(self.fx.frozen / self.RECORD_ID / "capture.txt")),
            _record("aaaaaaaa", window="agent-qa-99", task_id="99",
                    pane_id="%11", capture_ansi=ansi, capture_txt=txt),
            _record("bbbbbbbb", state="live", pane_id="%12"),
        ])

    async def test_only_frozen_records_are_listed(self):
        from textual.widgets import DataTable
        app = self.make_app(None)
        async with app.run_test(size=(100, 20)) as pilot:
            await pilot.pause()
            table = app.query_one("#fa-list", DataTable)
            self.assertEqual(table.row_count, 2)
            self.assertEqual({r.id for r in app._rows},
                             {self.RECORD_ID, "aaaaaaaa"})

    async def test_enter_opens_the_highlighted_record_in_place(self):
        from frozenagent.capture_log import CaptureLog
        app = self.make_app(None)
        async with app.run_test(size=(100, 20)) as pilot:
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            self.assertFalse(app._list_mode)
            self.assertIn(app._record_id, {self.RECORD_ID, "aaaaaaaa"})
            log = app.query_one("#fa-log", CaptureLog)
            self.assertFalse(log.has_class("hidden"))
            self.assertIs(app.focused, log)

    async def test_opening_a_row_that_went_transitional_still_settles(self):
        """The list-entry path needs the settle watch too.

        A row is listed while `frozen`, then another coordinator moves it — the
        viewer opens onto `aborting` and, without the watch, never learns how it
        ended.
        """
        ansi = str(self.fx.frozen / self.RECORD_ID / "capture.ansi")
        txt = str(self.fx.frozen / self.RECORD_ID / "capture.txt")
        app = self.make_app(None)
        async with app.run_test(size=(150, 20)) as pilot:
            await pilot.pause()
            # It moved between the listing and the keypress.
            self.fx.write([_record(
                self.RECORD_ID, capture_ansi=ansi, capture_txt=txt,
                state="aborting", restore_attempts=1, op_nonce="bbbbbbbb",
            )])
            app._open_selected(self.RECORD_ID)
            await pilot.pause()
            self.assertIn("aborting", _header_plain(app))
            self.fx.write([_record(
                self.RECORD_ID, capture_ansi=ansi, capture_txt=txt,
                state="frozen", restore_attempts=1, op_nonce="",
                last_error="bbbbbbbb:agent_exited",
            )])
            await pilot.pause(self.app_mod.POLL_INTERVAL * 1.5)
            header = _header_plain(app)
            self.assertNotIn("aborting", header)
            self.assertIn("last restore failed: agent_exited", header)
        # …and opening from a list still stamps nothing.
        self.assertEqual(
            [c for c in self.tmux.calls if c and c[0] == "set-option"], []
        )

    async def test_list_mode_stamps_nothing(self):
        """A list is not a stand-in — stamping would mark an unrelated pane."""
        os.environ["TMUX_PANE"] = "%77"
        self.addCleanup(lambda: os.environ.pop("TMUX_PANE", None))
        app = self.make_app(None)
        async with app.run_test(size=(100, 20)) as pilot:
            await pilot.pause()
        self.assertEqual(
            [c for c in self.tmux.calls if c and c[0] == "set-option"], []
        )


class StampTests(_AppCase):

    async def test_the_viewer_stamps_its_own_pane_after_mount(self):
        os.environ["TMUX_PANE"] = "%42"
        self.addCleanup(lambda: os.environ.pop("TMUX_PANE", None))
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.pause()
        from monitor.monitor_core import STANDIN_READY_OPTION
        self.assertIn(
            ["set-option", "-p", "-t", "%42", STANDIN_READY_OPTION,
             self.RECORD_ID],
            self.tmux.calls,
        )

    async def test_no_stamp_outside_tmux(self):
        """`TMUX_PANE` unset => there is no pane of ours to mark."""
        app = self.make_app()
        async with app.run_test(size=(80, 20)) as pilot:
            await pilot.pause()
        self.assertEqual(
            [c for c in self.tmux.calls if c and c[0] == "set-option"], []
        )


class StampTmux(FakeTmux):
    """`display-message` answers ``(stamp_rc, stamp)``; everything else (0, "")."""

    def __init__(self, stamp: str = "", stamp_rc: int = 0) -> None:
        super().__init__()
        self.stamp = stamp
        self.stamp_rc = stamp_rc

    def run(self, args, timeout=None):
        self.calls.append(list(args))
        if args and args[0] == "display-message":
            return (self.stamp_rc, self.stamp + "\n" if self.stamp_rc == 0 else "")
        return (0, "")


class QuitClosesStandinTests(_AppCase):
    """`q` in the record's own stand-in closes it; elsewhere it quits (t2462_2).

    The `q` decision is evaluated at press time from three pieces of evidence:
    the launch mode, the pane's `@aitask_frozen` stamp, and a STRICT store read.
    A confirmed stand-in never takes a plain quit, which would leave a dead pane
    for reconcile to resurrect.
    """

    PANE = "%9"   # the fixture record's pane_id

    def setUp(self) -> None:
        super().setUp()
        self.tmux = StampTmux(stamp=self.RECORD_ID)
        self.app_mod._TMUX = self.tmux
        os.environ["TMUX_PANE"] = self.PANE
        self.addCleanup(lambda: os.environ.pop("TMUX_PANE", None))
        self.probe_calls: list[str] = []
        self.probe_answer = "present"

        def probe(pane):
            self.probe_calls.append(pane)
            return (self.probe_answer, None)

        import agent_frozen_ops
        p = patch.object(agent_frozen_ops, "probe_pane_strict", probe)
        p.start()
        self.addCleanup(p.stop)

    def instrument(self, app) -> None:
        self.notes: list[str] = []
        self.exits: list[int] = []
        original_notify = app.notify
        original_exit = app.exit

        def notify(message, **kwargs):
            self.notes.append(str(message))
            return original_notify(message, **kwargs)

        def exit_(*a, **k):
            self.exits.append(1)
            return original_exit(*a, **k)

        app.notify = notify
        app.exit = exit_

    def closes(self) -> list[list[str]]:
        """Each dispatched close as the argv the shell will run (parsed, so a
        checkout path with spaces still compares equal)."""
        out = []
        for c in self.tmux.run_shell_argvs():
            self.assertEqual(c[:2], ["run-shell", "-b"])
            argv = shlex.split(c[2])
            if argv[1:2] == ["close"]:
                out.append(argv)
        return out

    def expected_close(self) -> list[str]:
        return [str(self.app_mod.FROZEN_SH), "close", self.RECORD_ID,
                "--expect-pane", self.PANE]

    def rewrite(self, **over) -> None:
        ansi = str(self.fx.frozen / self.RECORD_ID / "capture.ansi")
        txt = str(self.fx.frozen / self.RECORD_ID / "capture.txt")
        self.fx.write([_record(self.RECORD_ID, capture_ansi=ansi,
                               capture_txt=txt, **over)])

    def bad_json(self) -> None:
        self.fx.store.write_text("{not json")

    def bad_bytes(self) -> None:
        self.fx.store.write_bytes(b"\xff\xfe{")

    # ── routes ───────────────────────────────────────────────────────────

    async def test_q_in_a_tracked_standin_dispatches_close_and_stays(self):
        app = self.make_app()
        self.instrument(app)
        async with app.run_test(size=(120, 20)) as pilot:
            await pilot.press("q")
            await pilot.pause()
            self.assertEqual(self.closes(), [self.expected_close()])
            self.assertEqual(self.exits, [])
            self.assertEqual(app._pending.get(self.RECORD_ID), "close")
            self.assertIn("Closing viewer — record kept…", _header_plain(app))

    async def test_list_mode_q_quits_without_dispatch(self):
        app = self.make_app(None)
        self.instrument(app)
        async with app.run_test(size=(100, 20)) as pilot:
            await pilot.press("q")
            await pilot.pause()
        self.assertEqual(self.exits, [1])
        self.assertEqual(self.closes(), [])

    async def test_a_list_opened_record_q_quits_without_dispatch(self):
        """Even with a matching stamp: a list open is not that record's stand-in."""
        app = self.make_app(None)
        self.instrument(app)
        async with app.run_test(size=(100, 20)) as pilot:
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            self.assertEqual(app._record_id, self.RECORD_ID)
            await pilot.press("q")
            await pilot.pause()
        self.assertEqual(self.exits, [1])
        self.assertEqual(self.closes(), [])

    async def test_a_stamp_for_another_record_quits(self):
        self.tmux.stamp = "deadbeef"
        app = self.make_app()
        self.instrument(app)
        async with app.run_test(size=(100, 20)) as pilot:
            await pilot.press("q")
            await pilot.pause()
        self.assertEqual(self.exits, [1])
        self.assertEqual(self.closes(), [])

    async def test_a_stamped_pane_the_record_does_not_track_quits(self):
        """A stranded or stale viewer: stamp matches, `pane_id` is another pane."""
        self.rewrite(pane_id="%77")
        app = self.make_app()
        self.instrument(app)
        async with app.run_test(size=(100, 20)) as pilot:
            await pilot.press("q")
            await pilot.pause()
        self.assertEqual(self.exits, [1])
        self.assertEqual(self.closes(), [])

    async def test_an_unreadable_store_keeps_the_viewer_open(self):
        for corrupt in (self.bad_json, self.bad_bytes):
            with self.subTest(corrupt=corrupt.__name__):
                self.rewrite()
                self.tmux.calls.clear()
                app = self.make_app()
                self.instrument(app)
                async with app.run_test(size=(140, 20)) as pilot:
                    await pilot.pause()
                    corrupt()
                    await pilot.press("q")
                    await pilot.pause()
                    self.assertEqual(self.exits, [])
                    self.assertEqual(self.closes(), [])
                    self.assertTrue(any("could not read the session store" in n
                                        for n in self.notes), self.notes)
                    header = _header_plain(app)
                    self.assertIn("session store unreadable", header)
                    self.assertIn("could not read the session store", header)
                    self.assertNotIn("not found", header)
                    # Repaired: the next q closes.
                    self.rewrite()
                    await pilot.press("q")
                    await pilot.pause()
                    self.assertEqual(self.closes(), [self.expected_close()])
                    self.assertEqual(self.exits, [])

    async def test_a_rebound_quit_key_is_the_one_the_messages_name(self):
        """Both "press it again" messages name the key Quit answers to in THIS
        viewer — a hardcoded `q` would point at a key that does nothing."""
        import keybinding_registry
        overrides = patch.object(keybinding_registry, "load_user_overrides",
                                 return_value={"frozenagent": {"quit": "z"}})
        overrides.start()
        self.addCleanup(overrides.stop)
        self.probe_answer = "present"
        app = self.make_app()
        self.instrument(app)
        async with app.run_test(size=(160, 20)) as pilot:
            self.assertEqual(app._active_key("quit"), "z")
            self.bad_json()
            await pilot.press("z")
            await pilot.pause()
            self.assertIn("could not read the session store — not closing; "
                          "try z again", self.notes)
            self.rewrite()
            await pilot.press("q")
            await pilot.pause()
            self.assertEqual(self.closes(), [], "q is no longer Quit here")
            await pilot.press("z")
            await pilot.pause()
            self.assertEqual(self.closes(), [self.expected_close()])
            self.rewrite(pane_id="", pane_pid=0)
            app._poll_close(self.RECORD_ID, self.PANE, {"t": 0.0})
            await pilot.pause()
            self.assertIn("left open — z now quits it", app._header_note)
            self.assertNotIn(" q ", app._header_note)

    async def test_an_unreachable_tmux_keeps_the_viewer_open(self):
        self.tmux.stamp_rc = -1
        app = self.make_app()
        self.instrument(app)
        async with app.run_test(size=(140, 20)) as pilot:
            await pilot.press("q")
            await pilot.pause()
            self.assertEqual(self.exits, [])
            self.assertEqual(self.closes(), [])
            self.assertIn("tmux could not be read — not closing", self.notes)

    async def test_a_restore_in_progress_keeps_the_viewer_open(self):
        self.rewrite(state="restoring", op_nonce="0a0b0c0d", op_owner_pid=os.getpid())
        app = self.make_app()
        self.instrument(app)
        async with app.run_test(size=(140, 20)) as pilot:
            await pilot.press("q")
            await pilot.pause()
            self.assertEqual(self.exits, [])
            self.assertEqual(self.closes(), [])
            self.assertIn("record is restoring — a restore is in progress", self.notes)

    async def test_a_second_q_while_pending_names_no_exit_key(self):
        app = self.make_app()
        self.instrument(app)
        async with app.run_test(size=(120, 20)) as pilot:
            await pilot.press("q")
            await pilot.pause()
            await pilot.press("q")
            await pilot.pause()
            self.assertEqual(len(self.closes()), 1)
            self.assertEqual(self.exits, [])
            self.assertIn("close in flight — wait for it to finish", self.notes)
            for text in (*self.notes, app._header_note):
                self.assertNotIn("ctrl", text.lower())

    async def test_pending_close_dims_the_record_actions_but_not_quit(self):
        app = self.make_app()
        self.instrument(app)
        async with app.run_test(size=(120, 20)) as pilot:
            await pilot.press("q")
            await pilot.pause()
            for action in ("restore", "repick", "repick_context", "drop"):
                self.assertIsNone(app.check_action(action, ()), action)
            self.assertTrue(app.check_action("quit", ()))

    # ── the outcome poll ─────────────────────────────────────────────────

    async def test_not_tracked_pane_is_reported_and_the_next_q_quits(self):
        app = self.make_app()
        self.instrument(app)
        async with app.run_test(size=(140, 20)) as pilot:
            await pilot.press("q")
            await pilot.pause()
            self.rewrite(pane_id="%77")          # the record moved after dispatch
            app._poll_close(self.RECORD_ID, self.PANE, {"t": 0.0})
            await pilot.pause()
            self.assertIn("record now tracks another viewer (%77)", app._header_note)
            self.assertNotIn(self.RECORD_ID, app._pending)
            self.assertNotIn(self.RECORD_ID, app._op_timers)
            await pilot.press("q")
            await pilot.pause()
        self.assertEqual(len(self.closes()), 1)
        self.assertEqual(self.exits, [1])

    async def test_a_refused_close_settles_through_the_scheduled_timer(self):
        """The real `set_interval` callback, not a hand-fed poll: it must carry
        its own state, settle, release the guard and allow a retry."""
        self.probe_answer = "present"
        with patch.object(self.app_mod, "POLL_INTERVAL", 0.05), \
                patch.object(self.app_mod, "CLOSE_GRACE", 0.2):
            app = self.make_app()
            self.instrument(app)
            async with app.run_test(size=(140, 20)) as pilot:
                await pilot.press("q")
                await pilot.pause()
                for _ in range(60):
                    if self.RECORD_ID not in app._pending:
                        break
                    await pilot.pause(0.05)
                self.assertNotIn(self.RECORD_ID, app._pending)
                self.assertNotIn(self.RECORD_ID, app._op_timers)
                self.assertIn("close did not complete", app._header_note)
                self.assertTrue(app.is_running)
                await pilot.press("q")
                await pilot.pause()
                self.assertEqual(len(self.closes()), 2)
                self.assertEqual(self.exits, [])

    async def test_no_poll_runs_once_shutdown_has_removed_the_widgets(self):
        """Textual removes the screens, then dispatches `Unmount`. A tick between
        the two has no header to write to, so it must do nothing.

        The callbacks run in exactly that interval, not after the app has
        exited: a guard set by `on_unmount` would look sufficient by then.
        """
        settle_key = f"__settle__{self.RECORD_ID}"
        aborting = dict(state="aborting", restore_attempts=1, op_nonce="bbbbbbbb")
        for name, record, keys, timer_key in (
                ("settle", aborting, (), settle_key),
                ("restore", {}, ("R",), self.RECORD_ID),
                ("drop", {}, ("k", "y"), self.RECORD_ID),
                ("close", {}, ("q",), self.RECORD_ID)):
            with self.subTest(poll=name):
                self.rewrite(**record)
                app = self.make_app()
                self.instrument(app)
                started, polls, live_timers, errors, notes = [], [], [], [], []
                real_set_interval = app.set_interval
                real_close_all = app._close_all

                def capture(interval, callback=None, **kwargs):
                    timer = real_set_interval(interval, callback, **kwargs)
                    started.append((timer, callback))
                    return timer

                async def close_all_then_tick():
                    await real_close_all()
                    live_timers.extend(app._op_timers)
                    # Only the app's own polls: Textual starts intervals too.
                    polls.extend(callback for timer, callback in started
                                 if timer in app._op_timers.values())
                    notes.append(app._header_note)
                    try:
                        for _ in range(60):     # past every grace
                            for poll in polls:
                                poll()
                    except Exception as exc:    # noqa: BLE001 - reported below
                        errors.append(exc)
                    notes.append(app._header_note)

                app.set_interval = capture
                app._close_all = close_all_then_tick
                async with app.run_test(size=(140, 20)) as pilot:
                    await pilot.pause()
                    for key in keys:
                        await pilot.press(key)
                        await pilot.pause()
                # Asserted here, not in the hook: raising there would leave
                # the app half shut down.
                self.assertEqual(len(polls), 1)
                self.assertEqual(live_timers, [timer_key],
                                 "the ticks must land before `on_unmount`")
                self.assertEqual(errors, [])
                self.assertEqual(notes[0], notes[1])

    async def test_a_store_unreadable_mid_poll_is_never_a_missing_record(self):
        grace = self.app_mod.CLOSE_GRACE
        step = self.app_mod.POLL_INTERVAL
        for corrupt in (self.bad_json, self.bad_bytes):
            with self.subTest(corrupt=corrupt.__name__):
                self.rewrite()
                self.tmux.calls.clear()
                self.probe_calls.clear()
                app = self.make_app()
                self.instrument(app)
                async with app.run_test(size=(160, 20)) as pilot:
                    await pilot.press("q")
                    await pilot.pause()
                    corrupt()
                    app._poll_close(self.RECORD_ID, self.PANE, {"t": 0.0})
                    self.assertIn(self.RECORD_ID, app._pending)
                    self.assertNotIn("no longer exists", app._header_note)
                    app._poll_close(self.RECORD_ID, self.PANE, {"t": grace - step})
                    await pilot.pause()
                    self.assertNotIn(self.RECORD_ID, app._pending)
                    self.assertIn("outcome unknown", app._header_note)
                    header = _header_plain(app)
                    self.assertIn(
                        "session store unreadable · could not read the session "
                        "store — outcome unknown", header)
                    self.assertNotIn("not found", header)
                    self.assertEqual(self.probe_calls, [])

    async def test_a_concurrent_restore_took_over(self):
        app = self.make_app()
        self.instrument(app)
        async with app.run_test(size=(140, 20)) as pilot:
            await pilot.press("q")
            await pilot.pause()
            self.rewrite(state="restoring", pane_id="", pane_pid=0)
            app._poll_close(self.RECORD_ID, self.PANE, {"t": 0.0})
            await pilot.pause()
            self.assertIn("restore took over", app._header_note)
            self.assertEqual(self.probe_calls, [])

    async def _cleared(self, answer: str):
        self.probe_answer = answer
        app = self.make_app()
        self.instrument(app)
        async with app.run_test(size=(160, 20)) as pilot:
            await pilot.press("q")
            await pilot.pause()
            self.rewrite(pane_id="", pane_pid=0)
            app._poll_close(self.RECORD_ID, self.PANE, {"t": 0.0})
            await pilot.pause()
            note = app._header_note
            self.assertNotIn(self.RECORD_ID, app._pending)
            if answer == "present":
                await pilot.press("q")
                await pilot.pause()
        return note

    async def test_location_cleared_and_pane_gone_is_a_closure(self):
        note = await self._cleared("gone")
        self.assertEqual(note, "viewer closed — record kept")

    async def test_location_cleared_but_this_pane_left_open(self):
        """The engine's stale-location path: it cleared the location without
        killing a pane that lacked the stamp. Never claim a closure then."""
        note = await self._cleared("present")
        self.assertIn("record location cleared, but this viewer was left open", note)
        self.assertEqual(len(self.closes()), 1)
        self.assertEqual(self.exits, [1])    # the next q plain-quits

    async def test_location_cleared_with_unknown_pane_state(self):
        note = await self._cleared("unknown")
        self.assertIn("whether this viewer closed is unknown", note)

    async def test_ctrl_c_in_a_confirmed_standin_never_closes(self):
        app = self.make_app()
        self.instrument(app)
        async with app.run_test(size=(120, 20)) as pilot:
            await pilot.press("ctrl+c")
            await pilot.pause()
            self.assertTrue(any("to quit the app" in n for n in self.notes),
                            self.notes)
            self.assertEqual(self.closes(), [])
            self.assertEqual(self.exits, [])

    async def test_header_uses_the_strict_record_after_a_cached_miss(self):
        app = self.make_app()
        async with app.run_test(size=(160, 20)) as pilot:
            await pilot.pause()
            with patch.object(app._view, "by_id", return_value=None):
                text = app._header_text()
            self.assertNotIn("not found", text)
            self.assertIn("agent-pick-1705", text)
            self.assertFalse(app._view._loaded)

    async def test_a_busy_record_at_the_ceiling_is_unconfirmed(self):
        import agent_sessions
        app = self.make_app()
        self.instrument(app)
        async with app.run_test(size=(160, 20)) as pilot:
            await pilot.press("q")
            await pilot.pause()
            self.rewrite(op_nonce="0e0f0a0b", op_owner_pid=os.getpid())
            app._poll_close(self.RECORD_ID, self.PANE,
                            {"t": agent_sessions.CLOSE_OBSERVE_CEILING})
            await pilot.pause()
            self.assertEqual(app._header_note,
                             "record still busy — this close is unconfirmed; viewer kept")
            self.assertNotIn(self.RECORD_ID, app._pending)
            self.assertEqual(self.probe_calls, [])


class CliTests(unittest.TestCase):

    def test_unknown_record_exits_2(self):
        fx = _StoreFixture()
        self.addCleanup(fx.cleanup)
        fx.write([])
        import frozenagent.frozenagent_app as app_mod
        self.assertEqual(app_mod.main(["--record", "7f3a2c1d"]), 2)

    def test_malformed_record_id_exits_2(self):
        fx = _StoreFixture()
        self.addCleanup(fx.cleanup)
        fx.write([])
        import frozenagent.frozenagent_app as app_mod
        self.assertEqual(app_mod.main(["--record", "../../etc"]), 2)

    def test_bad_usage_exits_2(self):
        import frozenagent.frozenagent_app as app_mod
        self.assertEqual(app_mod.main(["--nope"]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
