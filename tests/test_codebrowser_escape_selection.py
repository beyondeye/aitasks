"""Escape clears the code viewer's line selection (t2451).

The codebrowser binds ``escape`` at the app level with ``priority=True``, so
``action_handle_escape_key`` always takes the key first. On the main screen it
used to do nothing with the code viewer focused, and the viewer's own
``escape`` -> ``clear_selection`` binding never ran: a click was the only way
to clear a selection.

What this module pins:

* the app handler clears a focused viewer's selection, and the info bar drops
  its ``Sel a-b`` part — ``clear_selection()`` posts ``CursorMoved``, the only
  message the info bar and detail pane refresh from;
* the order of the handler's steps: a focused search box with text is cleared
  first, and a selection is cleared only while the viewer has focus;
* the viewer's own binding is a live fallback: with ``handle_escape_key``
  remapped (``ShortcutsMixin`` re-keys the priority binding), physical Escape
  reaches the viewer and still clears the selection. With nothing selected it
  must not paint ``Line 1/0`` over an open empty file;
* a detail-pane lookup started for the old range cannot repopulate the pane
  after Escape cleared it (the ``_detail_gen`` guard), plus a positive control
  that the stub and the pane read work at all.

``ExplainManager``'s cache, run-info and detail methods are stubbed at class
level, so no explain script runs and the annotations are exactly the fixture's.

Run: python3 -m pytest tests/test_codebrowser_escape_selection.py -v
"""
from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "codebrowser"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))

from textual.widgets import Input, Static  # noqa: E402

import keybinding_registry  # noqa: E402
from annotation_data import (  # noqa: E402
    AnnotationRange,
    FileExplainData,
    TaskDetailContent,
)
from code_viewer import CodeViewer  # noqa: E402
from codebrowser_app import CodeBrowserApp, CodeBrowserScreen  # noqa: E402
from detail_pane import DetailPane  # noqa: E402
from explain_manager import ExplainManager  # noqa: E402

APP_SIZE = (160, 48)

ALPHA_SOURCE = "".join(f"line_{n} = {n}\n" for n in range(1, 9))

#: `_apply_focus` defers the cursor/selection write by a real 0.15s timer,
#: which `pilot.pause()` cannot advance.
FOCUS_RANGE_TIMER_S = 0.15

#: Bound for every "pump until" loop, in pilot.pause() cycles.
MAX_PUMPS = 200

DETAIL_MARKER = "DETAIL-MARKER-t9"


def _build_tree(root: Path) -> Path:
    root.mkdir(parents=True)
    (root / "src").mkdir()
    (root / "src" / "alpha.py").write_text(ALPHA_SOURCE, encoding="utf-8")
    (root / "src" / "empty.py").write_bytes(b"")
    for args in (["init", "-q"],
                 ["config", "user.email", "t2451@example.invalid"],
                 ["config", "user.name", "t2451"],
                 ["add", "-A"],
                 ["commit", "-qm", "fixture"]):
        subprocess.run(["git", "-C", str(root), *args],
                       check=True, capture_output=True)
    return root


class _DetailStub:
    """Stands in for `ExplainManager.get_task_detail`.

    Sets `started` when called and, while `blocking`, waits on `release` before
    returning a real `TaskDetailContent` (the pane reads its fields)."""

    def __init__(self, blocking: bool):
        self.blocking = blocking
        self.started = threading.Event()
        self.release = threading.Event()
        self.calls: list[str] = []

    def __call__(self, file_path, task_id):
        self.calls.append(task_id)
        self.started.set()
        if self.blocking:
            self.release.wait(timeout=10)
        return TaskDetailContent(task_id=task_id, task_content=DETAIL_MARKER,
                                 has_task=True)


class CodeBrowserEscapeSelectionTest(unittest.IsolatedAsyncioTestCase):

    tree: Path

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        tmp = tempfile.TemporaryDirectory(prefix="aitask_t2451_cb_")
        cls.addClassCleanup(tmp.cleanup)
        cls.tree = _build_tree(Path(tmp.name).resolve() / "proj")

    def setUp(self):
        # Keep the app off any real tmux session. Inside tmux it would detect
        # the session and its focus poller could consume (and unset) a real
        # `AITASK_CODEBROWSER_FOCUS` request meant for a live codebrowser.
        env = patch.dict(os.environ, {k: v for k, v in os.environ.items()
                                      if k not in ("TMUX", "TMUX_PANE")},
                         clear=True)
        env.start()
        self.addCleanup(env.stop)
        no_session = patch.object(CodeBrowserApp, "_detect_tmux_session",
                                  staticmethod(lambda: None))
        no_session.start()
        self.addCleanup(no_session.stop)

        # alpha.py carries these annotations (default: lines 4-5, task 9);
        # empty.py none. A test may replace the list before booting.
        self.alpha_annotations = [
            AnnotationRange(start_line=4, end_line=5, task_ids=["9"])]

        def cached(manager, file_path):
            rel = str(Path(file_path).relative_to(self.tree))
            anns = (list(self.alpha_annotations)
                    if rel == "src/alpha.py" else [])
            return FileExplainData(file_path=rel, annotations=anns)

        self.detail_stub = _DetailStub(blocking=False)

        # A plain function, so it binds as a method on the class (a callable
        # instance would not receive `self`).
        def task_detail(manager, file_path, task_id):
            return self.detail_stub(file_path, task_id)

        for name, fake in (("get_cached_data", cached),
                           ("get_run_info", lambda manager, file_path: None),
                           ("get_task_detail", task_detail)):
            p = patch.object(ExplainManager, name, fake)
            p.start()
            self.addCleanup(p.stop)
        # Never leave a stub thread parked, even when an assertion fails.
        self.addCleanup(self.detail_stub.release.set)

    # --- helpers ------------------------------------------------------------

    @contextlib.asynccontextmanager
    async def _booted(self, focus: str, overrides: dict | None = None):
        old = os.getcwd()
        os.chdir(self.tree)
        try:
            with contextlib.ExitStack() as stack:
                # Always an explicit shortcut map, `{}` for the default keys:
                # a registry cache left by another test could otherwise remap
                # `handle_escape_key` and route a "default" Escape through the
                # viewer's fallback. ShortcutsMixin.__init__ resolves the
                # overrides, so the app is constructed inside the patch.
                shortcut_map = {} if overrides is None else overrides
                stack.enter_context(patch.object(
                    keybinding_registry, "load_user_overrides",
                    lambda: shortcut_map))
                stack.callback(keybinding_registry.refresh)
                app = CodeBrowserApp(initial_focus=focus)
                self.assertIsNone(app._tmux_session)
                async with app.run_test(size=APP_SIZE) as pilot:
                    for _ in range(4):
                        await pilot.pause()
                    time.sleep(FOCUS_RANGE_TIMER_S + 0.1)
                    await self._pump_until(
                        pilot, lambda: app._current_explain_data is not None
                        and not app._generating, "explain data loaded")
                    viewer = app.query_one("#code_viewer", CodeViewer)
                    viewer.focus()
                    await pilot.pause()
                    yield app, pilot, viewer
        finally:
            os.chdir(old)

    async def _pump_until(self, pilot, cond, what: str):
        for _ in range(MAX_PUMPS):
            if cond():
                return
            await pilot.pause()
        self.fail(f"timed out waiting for: {what}")

    async def _drain_detail_workers(self, pilot, app):
        """Wait for every `detail_load` worker to finish.

        Not `app.workers.wait_for_complete()`: that also waits on the app's
        long-lived workers, which never finish while it runs."""
        await self._pump_until(
            pilot, lambda: all(w.is_finished for w in app.workers
                               if w.group == "detail_load"),
            "detail_load workers finished")

    @staticmethod
    def _bar(app) -> str:
        return str(app.query_one("#file_info_bar", Static).content)

    # --- the default route: the app's priority handler ----------------------

    async def test_escape_clears_a_focused_viewers_selection(self):
        async with self._booted("src/alpha.py:2-5") as (app, pilot, viewer):
            # Escape is the app's priority handler here, not the remapped
            # fallback, so this case exercises the default route.
            self.assertEqual(
                [b.action for b in app._bindings.key_to_bindings["escape"]],
                ["handle_escape_key"])
            self.assertEqual(viewer.get_selected_range(), (2, 5))
            self.assertIn("Sel 2", self._bar(app))  # positive control
            cursor = viewer._cursor_line
            await pilot.press("escape")
            await pilot.pause()
            self.assertIsNone(viewer.get_selected_range())
            self.assertEqual(viewer._cursor_line, cursor)
            self.assertNotIn("Sel", app._cursor_info)
            self.assertNotIn("Sel", self._bar(app))
            self.assertIn("Line 5/8", self._bar(app))

    async def test_escape_without_a_selection_is_harmless(self):
        async with self._booted("src/alpha.py:3") as (app, pilot, viewer):
            self.assertIsNone(viewer.get_selected_range())
            before = self._bar(app)
            await pilot.press("escape")
            await pilot.pause()
            self.assertIsInstance(app.screen, CodeBrowserScreen)
            self.assertEqual(self._bar(app), before)

    async def test_a_search_box_with_text_is_cleared_first(self):
        async with self._booted("src/alpha.py:2-5") as (app, pilot, viewer):
            box = app.query_one("#file_search_input", Input)
            box.focus()
            await pilot.pause()
            await pilot.press("a", "l")
            await pilot.pause()
            self.assertEqual(box.value, "al")
            await pilot.press("escape")
            await pilot.pause()
            self.assertEqual(box.value, "")
            self.assertEqual(viewer.get_selected_range(), (2, 5))

    async def test_the_selection_is_kept_when_the_viewer_lacks_focus(self):
        async with self._booted("src/alpha.py:2-5") as (app, pilot, viewer):
            app.query_one("#file_tree").focus()
            await pilot.pause()
            await pilot.press("escape")
            await pilot.pause()
            self.assertEqual(viewer.get_selected_range(), (2, 5))
            self.assertIn("Sel 2", self._bar(app))

    # --- the fallback route: handle_escape_key remapped ---------------------

    REMAP = {"codebrowser": {"handle_escape_key": "f8"}}

    async def test_remapped_physical_escape_reaches_the_viewer_fallback(self):
        async with self._booted("src/alpha.py:2-5", self.REMAP) as (
                app, pilot, viewer):
            self.assertIn("Sel 2", self._bar(app))
            await pilot.press("escape")
            await pilot.pause()
            self.assertIsNone(viewer.get_selected_range())
            self.assertNotIn("Sel", self._bar(app))

    async def test_remapped_key_clears_through_the_app_handler(self):
        async with self._booted("src/alpha.py:2-5", self.REMAP) as (
                app, pilot, viewer):
            await pilot.press("f8")
            await pilot.pause()
            self.assertIsNone(viewer.get_selected_range())
            self.assertNotIn("Sel", self._bar(app))

    async def test_remapped_escape_with_nothing_selected_paints_nothing(self):
        # A file must be open: with none, `_update_info_bar` returns before
        # painting and this would pass vacuously.
        async with self._booted("src/empty.py", self.REMAP) as (
                app, pilot, viewer):
            self.assertEqual(viewer._total_lines, 0)
            before = self._bar(app)
            self.assertIn("empty.py", before)
            await pilot.press("escape")
            await pilot.pause()
            self.assertEqual(self._bar(app), before)
            self.assertNotIn("Line 1/0", self._bar(app))

    # --- the detail pane follows, and a stale lookup cannot land ------------

    async def test_detail_lookup_lands_positive_control(self):
        async with self._booted("src/alpha.py:5") as (app, pilot, viewer):
            app.action_toggle_detail()
            await self._drain_detail_workers(pilot, app)
            await pilot.pause()
            pane = app.query_one("#detail_pane", DetailPane)
            self.assertEqual(self.detail_stub.calls, ["9"])
            self.assertEqual(pane._current_task_id, "9")
            self.assertIn("t9", str(pane.query_one("#detail_header",
                                                   Static).content))

    async def test_a_stale_detail_lookup_cannot_repopulate_a_cleared_pane(self):
        self.detail_stub.blocking = True
        async with self._booted("src/alpha.py:5") as (app, pilot, viewer):
            pane = app.query_one("#detail_pane", DetailPane)
            try:
                app.action_toggle_detail()       # lookup for t9, cursor on 5
                await pilot.pause()
                for _ in range(3):
                    await pilot.press("shift+up")
                    await pilot.pause()
                # The last step leaves the cursor on unannotated line 1 with
                # the selection 1-5 still overlapping the annotation: the
                # newest lookup is for t9. Wait until it is in flight.
                self.detail_stub.started.clear()
                await pilot.press("shift+up")
                await self._pump_until(
                    pilot, self.detail_stub.started.is_set,
                    "the newest detail lookup started")
                self.assertEqual(viewer.get_selected_range(), (1, 5))
                self.assertEqual(viewer._cursor_line, 0)

                await pilot.press("escape")
                await pilot.pause()
                self.assertIsNone(viewer.get_selected_range())
                self.assertIsNone(pane._current_task_id)
            finally:
                self.detail_stub.release.set()
            await self._drain_detail_workers(pilot, app)
            for _ in range(4):
                await pilot.pause()
            self.assertIsNone(pane._current_task_id)
            self.assertTrue(pane.query_one("#detail_placeholder").display)
            self.assertNotIn("t9", str(pane.query_one("#detail_header",
                                                      Static).content))

    async def _lookup_pending_then_open_another_file(self, open_file):
        """Escape turns a two-task selection into a one-task cursor line,
        which starts a lookup; `open_file` then switches files while it runs.
        The late result must not land in the new file's pane."""
        self.alpha_annotations = [
            AnnotationRange(start_line=2, end_line=3, task_ids=["7"]),
            AnnotationRange(start_line=4, end_line=5, task_ids=["9"]),
        ]
        self.detail_stub.blocking = True
        async with self._booted("src/alpha.py:2-5") as (app, pilot, viewer):
            pane = app.query_one("#detail_pane", DetailPane)
            try:
                app.action_toggle_detail()      # selection 2-5: tasks 7 and 9
                await pilot.pause()
                self.assertEqual(self.detail_stub.calls, [])
                await pilot.press("escape")     # cursor line 5: task 9 only
                await self._pump_until(
                    pilot, self.detail_stub.started.is_set,
                    "the detail lookup for t9 started")
                self.assertEqual(self.detail_stub.calls, ["9"])
                open_file(app)
                await pilot.pause()
                self.assertEqual(app._current_file_path.name, "empty.py")
            finally:
                self.detail_stub.release.set()
            await self._drain_detail_workers(pilot, app)
            for _ in range(4):
                await pilot.pause()
            self.assertIsNone(pane._current_task_id)
            self.assertTrue(pane.query_one("#detail_placeholder").display)
            self.assertNotIn("t9", str(pane.query_one("#detail_header",
                                                      Static).content))

    async def test_a_pending_lookup_cannot_land_after_open_by_path(self):
        await self._lookup_pending_then_open_another_file(
            lambda app: app._open_file_by_path("src/empty.py"))

    async def test_a_pending_lookup_cannot_land_after_a_tree_selection(self):
        await self._lookup_pending_then_open_another_file(
            lambda app: app.on_directory_tree_file_selected(
                SimpleNamespace(path=self.tree / "src" / "empty.py")))


if __name__ == "__main__":
    unittest.main()
