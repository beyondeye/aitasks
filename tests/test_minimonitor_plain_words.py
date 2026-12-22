"""Minimonitor `w`: the followed task's saved plain-words description.

Records are written with the store's own cores (`_inputs_lines` / `_save_lines`)
against real task files, so every verdict is the production one. The app is the
real `MiniMonitorApp` under `run_test` with TMUX unset (no tmux I/O, no refresh
timer); each test states what the last tick would have published: the snapshots,
the window membership and the session→root map.

* **Lookup** — fresh / stale / nothing saved / unreadable, and "no longer an
  active task", which only a definite `missing` establishes.
* **Whose task** — the id is the pane's CURRENT window name, never the
  pane-keyed cache, for `w` and for the shadow keys its refresh hint sends the
  user to; the root is the session's own mapping, never the fallback to this
  minimonitor's project (bare ids collide across projects).
* **Screen** — literal text, the bound keys, the footer at 24 columns, and the
  hint band's row budget.

Run: python3 -m pytest tests/test_minimonitor_plain_words.py -v
"""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))

import keybinding_registry  # noqa: E402
import plain_words_store as pws  # noqa: E402
import shortcut_persist  # noqa: E402
import shortcuts_mixin  # noqa: E402
import workflow_phase  # noqa: E402
from agent_launch_utils import TmuxLaunchConfig  # noqa: E402
from guarded_dismiss import GuardedModalScreen  # noqa: E402
from monitor import minimonitor_app as mm  # noqa: E402
from monitor import minimonitor_keys as mk  # noqa: E402
from monitor import plain_words_dialog as pwd  # noqa: E402
from monitor.monitor_core import PaneCategory  # noqa: E402

CREATED = "2026-01-01 10:00"
TEXT = "Goal: make the widget faster.\n"
SESSION = "s1"


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _task(root: Path, tid: str, body: str = "## Goal\n\nShip it.\n") -> Path:
    return _write(root / "aitasks" / f"t{tid}_x.md",
                  f"---\nstatus: Ready\ncreated_at: {CREATED}\n---\n\n{body}")


def _save(root: Path, tid: str, text: str = TEXT) -> None:
    lines = pws._inputs_lines(str(root), tid)
    basis = next(ln[len("BASIS:"):] for ln in lines if ln.startswith("BASIS:"))
    out = pws._save_lines(str(root), tid, basis, "shadow", None, text)
    assert out and out[0].startswith("SAVED:"), out


def _snap(window: str = "agent-pick-42"):
    return SimpleNamespace(
        pane=SimpleNamespace(
            pane_id="%1", session_name=SESSION, window_index="1",
            window_name=window, category=PaneCategory.AGENT,
            current_command="claude"),
        content="", awaiting_input=False, awaiting_input_kind="",
        agent_key="claude")


class _Base(unittest.TestCase):

    def setUp(self) -> None:
        self._env = {k: os.environ.pop(k, None)
                     for k in ("TMUX", "TMUX_PANE", "TASK_DIR")}
        self._cwd = os.getcwd()
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "local"
        self.other = self.tmp / "other"
        _write(self.root / "aitasks" / "metadata" / "userconfig.yaml",
               "email: tester@example.com\n")
        (self.other / "aitasks").mkdir(parents=True)
        os.chdir(self.root)
        os.environ["TASK_DIR"] = str(self.root / "aitasks")
        self._reset_registry()

    def tearDown(self) -> None:
        os.chdir(self._cwd)
        for key, value in self._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(self.tmp, ignore_errors=True)
        self._reset_registry()

    @staticmethod
    def _reset_registry() -> None:
        keybinding_registry._reset_for_tests()
        shortcuts_mixin.register_shared_bindings()
        shortcuts_mixin.refresh_label_case()

    def _override(self, action: str, key: str) -> None:
        shortcut_persist.save_override("minimonitor", action, key)
        keybinding_registry.refresh_all()

    def _run(self, after, *, window="agent-pick-42", mapping=None, size=(40, 20),
             followed=True):
        """Boot the real app, publish one tick's state, run `after(app, pilot)`."""

        async def runner():
            app = mm.MiniMonitorApp(session=SESSION, project_root=self.root,
                                    refresh_seconds=999, target_width=size[0])
            async with app.run_test(size=size) as pilot:
                await pilot.pause()
                app._snapshots = {"%1": _snap(window)} if followed else {}
                app._own_window_pane_ids = frozenset({"%1"})
                app._own_identity_confirmed = True
                app._session_root_map = (
                    {SESSION: self.root} if mapping is None else mapping)
                app.notes = []
                app.notify = lambda msg, **kw: app.notes.append((msg, kw))
                await after(app, pilot)

        asyncio.run(runner())

    @staticmethod
    async def _until(pilot, cond, what: str) -> None:
        for _ in range(200):
            if cond():
                return
            await pilot.pause(0.02)
        raise AssertionError(f"timed out waiting for {what}")

    async def _press(self, app, pilot, key="w"):
        """Press and wait for the outcome: a dialog, or a notification."""
        seen = len(app.notes)
        await pilot.press(key)
        await self._until(
            pilot,
            lambda: isinstance(app.screen, pwd.PlainWordsDialog)
            or len(app.notes) > seen, "the dialog or a notification")
        await pilot.pause()

    def _shown(self, app) -> str:
        self.assertIsInstance(app.screen, pwd.PlainWordsDialog, app.notes)
        return "\n".join(
            str(getattr(w.content, "plain", w.content))
            for w in app.screen.query("Static"))

    def _refused(self, app, needle: str) -> None:
        self.assertNotIsInstance(app.screen, pwd.PlainWordsDialog)
        self.assertEqual(len(app.notes), 1, app.notes)
        msg, kw = app.notes[0]
        self.assertIn(needle, msg)
        self.assertIs(kw.get("markup"), False)


class LookupTests(_Base):

    def look(self, tid="42"):
        return pwd.lookup_plain_words(str(self.root), tid, "e")

    def test_fresh_then_stale(self):
        _task(self.root, "42")
        _save(self.root, "42")
        got = self.look()
        self.assertTrue(got.active)
        self.assertEqual((got.display.state, got.display.mark), ("fresh", None))
        _task(self.root, "42", body="## Goal\n\nSomething else.\n")
        self.assertEqual(self.look().display.state, "stale")

    def test_nothing_saved_is_still_active(self):
        _task(self.root, "42")
        self.assertEqual(self.look(), (None, True, None))

    def test_archived_with_a_leftover_record_is_inactive(self):
        path = _task(self.root, "42")
        _save(self.root, "42")
        dest = self.root / "aitasks" / "archived" / path.name
        dest.parent.mkdir()
        path.rename(dest)
        self.assertFalse(self.look().active)

    def test_a_failed_lookup_is_not_an_absence(self):
        _task(self.root, "42")
        _save(self.root, "42")
        with mock.patch.object(pws, "find_task", return_value=("error", "denied")):
            got = self.look()
        self.assertTrue(got.active)
        self.assertEqual(got.display.state, "unknown")
        self.assertTrue(got.display.mark.endswith(pws.READ_ERROR_HINT))

    def test_a_failed_lookup_without_a_record_keeps_its_reason(self):
        _task(self.root, "42")
        _write(self.root / "aitasks" / "t42_y.md", "---\nstatus: Ready\n---\n")
        self.assertEqual(self.look(), (None, True, "several task files for t42"))
        with mock.patch.object(pws, "find_task", side_effect=OSError("denied")):
            self.assertEqual(self.look(), (None, True, "denied"))


class DialogTests(_Base):

    def setUp(self) -> None:
        super().setUp()
        _task(self.root, "42")

    def test_fresh_text_without_a_mark(self):
        _save(self.root, "42")

        async def after(app, pilot):
            await self._press(app, pilot)
            shown = self._shown(app)
            self.assertIn("make the widget faster", shown)
            self.assertNotIn("out of date", shown)
            self.assertFalse(app.screen.query("#plain-words-mark"))

        self._run(after)

    def test_stale_names_the_reason_and_the_refresh(self):
        _save(self.root, "42")
        _task(self.root, "42", body="## Goal\n\nSomething else.\n")

        async def after(app, pilot):
            await self._press(app, pilot)
            shown = self._shown(app)
            self.assertIn("t42 in plain words — out of date", shown)
            self.assertIn(pws.describe_reason("task_changed"), shown)
            self.assertIn("(e) and type >tr", shown)
            self.assertIn("make the widget faster", shown)

        self._run(after)

    def test_brackets_render_literally_on_screen(self):
        _save(self.root, "42", "Goal: keep [bold]x[/bold] and [red]y.\n")

        async def after(app, pilot):
            await self._press(app, pilot)
            rows = "\n".join(s.text for s in app.screen._compositor.render_strips(
                app.screen.size))
            self.assertIn("[bold]x[/bold]", rows)
            self.assertIn("[red]y", rows)

        self._run(after, size=(60, 20))

    def test_unreadable_record_shows_the_mark_alone(self):
        _save(self.root, "42")
        pws_path = Path(pws.record_path(str(self.root), "42"))
        pws_path.write_text("{", encoding="utf-8")

        async def after(app, pilot):
            await self._press(app, pilot)
            self.assertIn("cannot be checked", self._shown(app))
            self.assertFalse(app.screen.query("#plain-words-text"))

        self._run(after)

    def test_close_keys(self):
        _save(self.root, "42")
        self._override("show_plain_words", "alt+y")

        async def after(app, pilot):
            for key in ("escape", "q", "alt+y"):
                with self.subTest(key=key):
                    await self._press(app, pilot, "alt+y")
                    self.assertIn("Esc/alt+y close", self._shown(app))
                    await pilot.press(key)
                    await pilot.pause()
                    self.assertNotIsInstance(app.screen, pwd.PlainWordsDialog)

        self._run(after)

    def test_footer_visible_and_end_reachable(self):
        _save(self.root, "42", "\n".join(f"line {i} of it" for i in range(80)) + "\nTHE END\n")

        for size in ((40, 20), (24, 20)):
            async def after(app, pilot):
                await self._press(app, pilot)
                footer = app.screen.query_one("#plain-words-footer").region
                self.assertGreater(footer.height, 0)
                self.assertLessEqual(footer.bottom, size[1])
                await pilot.press("end")
                await pilot.pause(0.5)
                rows = [s.text for s in app.screen._compositor.render_strips(
                    app.screen.size)]
                self.assertTrue(any("THE END" in r for r in rows), rows)
                self.assertTrue(any("scroll" in r for r in rows), rows)

            with self.subTest(size=size):
                self._run(after, size=size)


class RefusalTests(_Base):

    def test_nothing_saved(self):
        _task(self.root, "42")

        async def after(app, pilot):
            await self._press(app, pilot)
            self._refused(app, "No saved description for t42 — open a shadow (e) "
                               "and type >t")

        self._run(after)

    def test_a_task_that_cannot_be_looked_up_is_not_sent_to_the_shadow(self):
        """Two active files with one id: the shadow's `>t` stops on it too."""
        _task(self.root, "42")
        _write(self.root / "aitasks" / "t42_y.md", "---\nstatus: Ready\n---\n")

        async def after(app, pilot):
            await self._press(app, pilot)
            self._refused(app, "Cannot check t42: several task files for t42. "
                               "Fix that, then press w again")
            self.assertNotIn(">t", app.notes[0][0])

        self._run(after)

    def test_task_no_longer_active(self):
        async def after(app, pilot):
            await self._press(app, pilot)
            self._refused(app, "t42 is no longer an active task")

        self._run(after)

    def test_no_task(self):
        async def after(app, pilot):
            await self._press(app, pilot)
            self._refused(app, "has no task")

        self._run(after, window="agent-raw-1")

    def test_no_followed_agent(self):
        async def after(app, pilot):
            await self._press(app, pilot)
            self._refused(app, "No followed agent")

        self._run(after, followed=False)


class ProjectTests(_Base):
    """Both projects have a t42 with its own description."""

    def setUp(self) -> None:
        super().setUp()
        for root, text in ((self.root, "LOCAL text\n"), (self.other, "OTHER text\n")):
            _task(root, "42")
            _save(root, "42", text)

    def test_the_sessions_project_wins(self):
        async def after(app, pilot):
            await self._press(app, pilot)
            shown = self._shown(app)
            self.assertIn("OTHER text", shown)
            self.assertNotIn("LOCAL text", shown)

        self._run(after, mapping={SESSION: self.other})

    def test_an_unmapped_session_is_declined_and_nothing_is_read(self):
        async def after(app, pilot):
            # The fallback this guards against really would answer.
            self.assertEqual(app._root_for_snap(_snap()), self.root)
            with mock.patch.object(mm, "lookup_plain_words") as look:
                await self._press(app, pilot)
            look.assert_not_called()
            self._refused(app, "which project")

        self._run(after, mapping={})

    def test_a_mapped_local_session_opens(self):
        async def after(app, pilot):
            await self._press(app, pilot)
            self.assertIn("LOCAL text", self._shown(app))

        self._run(after)


class RenamedPaneTests(_Base):
    """The pane-keyed cache still answers 41 after the window is renamed."""

    def setUp(self) -> None:
        super().setUp()
        for tid in ("41", "42"):
            _task(self.root, tid)
            _save(self.root, tid, f"text of {tid}\n")

    def _renamed(self, app, window):
        app._task_cache.get_task_id_for_pane(_snap("agent-pick-41").pane)
        snap = _snap(window)
        app._snapshots = {"%1": snap}
        self.assertEqual(app._task_cache.get_task_id_for_pane(snap.pane), "41",
                         "premise: the cache does not see the rename")

    def test_w_follows_the_rename(self):
        async def after(app, pilot):
            self._renamed(app, "agent-pick-42")
            await self._press(app, pilot)
            shown = self._shown(app)
            self.assertIn("text of 42", shown)
            self.assertNotIn("text of 41", shown)

        self._run(after)

    def test_w_after_a_rename_to_a_raw_agent(self):
        async def after(app, pilot):
            self._renamed(app, "agent-raw-1")
            await self._press(app, pilot)
            self._refused(app, "has no task")

        self._run(after)

    @staticmethod
    def _name_the_phase_source(app):
        """Every phase says which task's info it was computed from."""
        app._gate_cache.phase_for = lambda info, **kw: workflow_phase.PhaseSignal(
            phase="PLAN", source="ledger", detail=info.task_id)

    def _phase_source(self, spawn):
        signal = spawn.call_args.kwargs["phase_signal"]
        return signal and signal.detail

    def test_the_restamp_and_the_stale_check_follow_the_rename(self):
        for window, tid in (("agent-pick-42", "42"), ("agent-raw-1", None)):
            async def after(app, pilot):
                self._renamed(app, window)
                self._name_the_phase_source(app)
                snap = app._snapshots["%1"]
                with mock.patch.object(mm, "refresh_shadow_phase_stamp_async",
                                       new=mock.AsyncMock()) as stamp:
                    await app._restamp_shadow_phase("%9", snap)
                self.assertEqual([c.args[3].detail for c in stamp.call_args_list],
                                 [tid] if tid else [])
                signal, _ledger = app._phase_evidence_for_pane(snap)
                self.assertEqual(signal and signal.detail, tid)

            with self.subTest(window=window):
                self._run(after)

    def _launch(self, action, window, check):
        async def after(app, pilot):
            self._renamed(app, window)
            app._monitor = SimpleNamespace()
            self._name_the_phase_source(app)
            pushed = []
            app.push_screen = lambda screen, cb=None: pushed.append((screen, cb))
            with mock.patch.object(mm, "find_shadow_pane", return_value=None), \
                 mock.patch.object(mm, "resolve_agent_string", return_value="a/m"), \
                 mock.patch.object(mm, "resolve_dry_run_command",
                                   return_value="cmd") as resolve, \
                 mock.patch.object(mm, "spawn_shadow") as spawn:
                getattr(app, action)()
                check(resolve, spawn, pushed)
            app._monitor = None

        self._run(after)

    def test_e_launches_the_shadow_for_the_current_task(self):
        for window, args, tid in (("agent-pick-42", ("%1", "42"), "42"),
                                  ("agent-raw-1", ("%1",), None)):
            def check(resolve, spawn, _pushed):
                self.assertEqual(resolve.call_args.args[2:], args)
                self.assertEqual(spawn.call_args.kwargs["task_id"], tid)
                self.assertEqual(self._phase_source(spawn), tid)

            with self.subTest(window=window):
                self._launch("action_launch_shadow", window, check)

    def test_E_launches_the_shadow_for_the_current_task(self):
        for window, args, tid in (("agent-pick-42", ["%1", "42"], "42"),
                                  ("agent-raw-1", ["%1"], None)):
            def check(_resolve, spawn, pushed):
                (screen, confirm), = pushed
                self.assertEqual(screen.operation_args, args)
                self.assertEqual(screen.prompt_str,
                                 "/aitask-shadow " + " ".join(args))
                confirm(TmuxLaunchConfig("s1", "w", new_session=False,
                                         new_window=False))
                self.assertEqual(spawn.call_args.kwargs["task_id"], tid)
                self.assertEqual(self._phase_source(spawn), tid)

            with self.subTest(window=window):
                self._launch("action_launch_shadow_pick", window, check)


class ReboundShadowKeyTests(_Base):

    def setUp(self) -> None:
        super().setUp()
        _task(self.root, "42")
        self._override("launch_shadow", "ctrl+y")

    def test_stale_mark_names_the_bound_key(self):
        _save(self.root, "42")
        _task(self.root, "42", body="## Goal\n\nSomething else.\n")

        async def after(app, pilot):
            await self._press(app, pilot)
            shown = self._shown(app)
            self.assertIn("(^y) and type >tr", shown)
            self.assertNotIn("(e)", shown)

        self._run(after)

    def test_nothing_saved_names_the_bound_key(self):
        async def after(app, pilot):
            await self._press(app, pilot)
            self._refused(app, "open a shadow (^y) and type >t")

        self._run(after)

    def test_the_default_wording_is_unchanged(self):
        stale = pws.Entry("stale", ("task_changed",), "T", None, None, None)
        self.assertTrue(pws.display_entry(stale).mark.endswith(pws.REFRESH_HINT))
        self.assertIn("(e)", pws.REFRESH_HINT)


class RaceTests(_Base):

    def setUp(self) -> None:
        super().setUp()
        _task(self.root, "42")
        _save(self.root, "42")

    def _held(self):
        """The real lookup, held until released; counts entries and exits."""
        gate, state = threading.Event(), SimpleNamespace(entered=0, left=0)
        real = pwd.lookup_plain_words

        def slow(*args):
            state.entered += 1
            gate.wait(10)
            try:
                return real(*args)
            finally:
                state.left += 1

        return gate, state, mock.patch.object(mm, "lookup_plain_words", slow)

    def test_a_dialog_opened_during_the_read_is_not_covered(self):
        async def after(app, pilot):
            gate, state, patched = self._held()
            with patched:
                await pilot.press("w")
                await self._until(pilot, lambda: state.entered == 1, "the read")
                other = GuardedModalScreen()
                app.push_screen(other)
                await pilot.pause()
                gate.set()
                await self._until(
                    pilot, lambda: state.left == 1 and not [
                        w for w in app.workers if w.group == "mini-plain-words"],
                    "the worker to end")
                await pilot.pause()
            self.assertIs(app.screen, other)
            self.assertEqual(app.notes, [])

        self._run(after)

    def test_two_quick_presses_open_one_dialog(self):
        async def after(app, pilot):
            gate, state, patched = self._held()
            with patched:
                app.action_show_plain_words()
                await self._until(pilot, lambda: state.entered == 1, "read 1")
                app.action_show_plain_words()
                await self._until(pilot, lambda: state.entered == 2, "read 2")
                gate.set()
                await self._until(pilot, lambda: state.left == 2, "both reads")
                await self._until(
                    pilot, lambda: isinstance(app.screen, pwd.PlainWordsDialog),
                    "the dialog")
                await pilot.pause()
            dialogs = [s for s in app.screen_stack
                       if isinstance(s, pwd.PlainWordsDialog)]
            self.assertEqual(len(dialogs), 1)

        self._run(after)


    def test_two_quick_presses_give_one_message(self):
        """The first read is cancelled, not merely late: with nothing to open,
        no dialog is there to stop a second message."""
        shutil.rmtree(pws.store_dir(str(self.root)))

        async def after(app, pilot):
            gate, state, patched = self._held()
            with patched:
                app.action_show_plain_words()
                await self._until(pilot, lambda: state.entered == 1, "read 1")
                app.action_show_plain_words()
                await self._until(pilot, lambda: state.entered == 2, "read 2")
                gate.set()
                await self._until(
                    pilot, lambda: state.left == 2 and not [
                        w for w in app.workers if w.group == "mini-plain-words"],
                    "both reads")
                await pilot.pause()
            self._refused(app, "No saved description")

        self._run(after)


class BandBudgetTests(_Base):

    def _height(self, width: int, label: "str | None" = None) -> int:
        out = {}

        async def after(app, pilot):
            band = app.query_one("#mini-key-hints")
            if label is not None:
                text = mk.render_hints(mk.FULL_HINT_LINES, app._active_keymap())
                band.update(re.sub(r"w:gist", f"w:{label}", text))
            await pilot.pause()
            app.remove_class("short")
            await pilot.pause()
            app.remove_class("short")
            await pilot.pause()
            out["h"] = band.region.height

        self._run(after, size=(width, 30))
        return out["h"]

    def test_band_stays_in_budget(self):
        self.assertLessEqual(self._height(15), 29)
        self.assertEqual(self._height(40), 10)

    def test_control_a_longer_label_breaks_the_budget(self):
        self.assertGreater(self._height(15, "words"), 29)


if __name__ == "__main__":
    unittest.main()
