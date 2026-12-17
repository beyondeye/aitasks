"""A corrupt current-task file never crashes a refresh or closes a live pane (t2426).

The pane's own task file can exist yet be unusable: invalid UTF-8, malformed
YAML, or a truncated frontmatter block (an opening ``---`` with no closing one).
Before t2426 the first two raised out of ``TaskInfoCache.get_task_info``. That
crashed every refresh tick (``_compute_completion``) and the next-sibling
actions of both desktop monitors. The third returned ``None``, which the launch
paths read as "archived", so they closed the live agent's pane.

These tests run the **real** ``TaskInfoCache`` over a scratch tree and call the
real ``MonitorApp`` / ``MiniMonitorApp`` methods on a minimal host. For each
corrupt shape they check that:

* the refresh tick does not raise and does not count the pane as done;
* the next-sibling suggestion still opens, showing the ``Unreadable`` status;
* launching the sibling does not close the live pane, for a child id AND for a
  parent id (the parent rule used to close the pane whatever its status);
* a pane the dialog said is kept stays open when the file is repaired before
  the user picks, on the direct route and the chooser route;
* a task directory that cannot be listed is not proof the task is gone, and
  one under ``archived/`` is not proof it is finished;
* the choice acts on the pane the dialog was opened for, even after focus
  moved to another agent while the dialog was open;
* the minimonitor, which closes the pane only once its launch dialog is
  confirmed, checks again at that moment: a window renamed to another task, or
  a file damaged, while the launch dialog was open keeps the pane.

Falsey non-mapping blocks (``[]``, ``false``, ``null``, ``~``) are corrupt shapes too: a plain
parse turns them into an empty mapping, a task with a blank status.

A readable parent control shows the parent rule itself is unchanged.

Run: python3 tests/test_monitor_unreadable_current_task.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "board"))

os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

from monitor import minimonitor_app as mm  # noqa: E402
from monitor import monitor_app as ma  # noqa: E402
from monitor import monitor_core as mc  # noqa: E402
from monitor import status_client as sc  # noqa: E402
from monitor.monitor_core import (  # noqa: E402
    UNREADABLE_TASK_STATUS,
    PaneCategory,
    TaskInfoCache,
    COMPLETION_ARCHIVED,
    task_completion,
)

SHAPES = {
    "undecodable": b"---\nstatus: Implementing\n---\n# \xff\xfe\n",
    "malformed": b"---\nstatus: [unclosed\n---\n# Caller\n",
    "truncated": b"---\nstatus: Implementing\n",
    # Falsey non-mappings: a plain parse turns these into `{}`, a task with a
    # blank status that the parent rule would close.
    "falsey_list": b"---\n[]\n---\n# Caller\n",
    "false": b"---\nfalse\n---\n# Caller\n",
    # Explicit nulls load as None, like an empty block, but are scalars.
    "null": b"---\nnull\n---\n# Caller\n",
    "tilde": b"---\n~\n---\n# Caller\n",
}
READY = "---\nstatus: Ready\n---\n\n# Sibling two\n"
IMPLEMENTING = "---\nstatus: Implementing\n---\n\n# Parent\n"


def _tree(root: Path, current: str, shape: bytes | None) -> None:
    """Parent t7 with children t7_1 (current, maybe corrupt) and t7_2 (Ready)."""
    kids = root / "aitasks" / "t7"
    kids.mkdir(parents=True)
    (root / "aiplans").mkdir()
    (kids / "t7_2_two.md").write_text(READY, encoding="utf-8")
    if current == "7":
        target = root / "aitasks" / "t7_parent.md"
        (kids / "t7_1_one.md").write_text(READY.replace("two", "one"), encoding="utf-8")
    else:
        target = kids / "t7_1_one.md"
    if shape is None:
        target.write_text(IMPLEMENTING, encoding="utf-8")
    else:
        target.write_bytes(shape)


class _Host:
    """The attributes both apps' methods read, with every side effect logged."""

    def __init__(self, root: Path, current: str) -> None:
        self.log: list[tuple] = []
        self.close_checks: list = []
        self.pushed: list = []
        self.callbacks: list = []
        self._focused_pane_id = "%7"
        self._task_cache = TaskInfoCache(root)
        self._root = root
        self.snap = self.add_pane("%7", f"agent-pick-{current}")
        self._completed_pane_ids = frozenset()
        self._pane_completion = {}
        host = self

        class _Monitor:
            def kill_agent_pane_smart(self, pane_id):
                host.log.append(("kill", pane_id))
                return (True, "killed")

            def get_pane_window_name_sync(self, pane_id, timeout=2.0):
                # What tmux says NOW, kept apart from the snapshot so a test
                # can rename the window without the snapshot seeing it.
                name = host.live_names.get(pane_id)
                return (True, name) if name is not None else (False, "")

        self._monitor = _Monitor()

    def add_pane(self, pane_id: str, window_name: str, *,
                 awaiting: bool = False) -> SimpleNamespace:
        self.__dict__.setdefault("live_names", {})[pane_id] = window_name
        snap = SimpleNamespace(
            pane=SimpleNamespace(pane_id=pane_id, session_name="", window_index="1",
                                 window_name=window_name,
                                 category=PaneCategory.AGENT),
            parked=False, frozen=False, frozen_record_id="",
            is_idle=False, awaiting_input=awaiting, awaiting_input_kind="",
            idle_seconds=0.0)
        self.__dict__.setdefault("_snapshots", {})[pane_id] = snap
        return snap

    # -- seams the methods call ------------------------------------------
    def _get_focused_pane_id(self):
        return self._focused_pane_id

    def _find_own_agent_snapshot(self, **_):
        return self.snap

    def _root_for_snap(self, snap):
        return self._root

    def _kill_target_state(self, pane_id):
        return "live"           # prove the RULE, not the liveness check

    def _is_frozen(self, snap):
        return snap.frozen

    def _frozen_sitrep_state(self, snap):
        return None

    def _launch_pick(self, target_id, target_root, kill_pane_id, *,
                     close_check=None, drop_target=None):
        self.log.append(("launch_pick", target_id, kill_pane_id))
        self.close_checks.append(close_check)
        if drop_target is not None:
            self.log.append(("drop_target", drop_target))

    def _refresh_data(self):
        pass

    def notify(self, message, severity="information", **_):
        self.log.append(("notify", message))

    def push_screen(self, screen, callback=None):
        self.pushed.append(screen)
        self.callbacks.append(callback)

    def call_later(self, *a):
        pass


class _FakeScreen:
    full_command = "cmd"


def _bind_real_callbacks(h: _Host) -> None:
    """Route the dialog callbacks through the REAL app methods."""
    h._on_next_sibling_result = (
        lambda r, **kw: ma.MonitorApp._on_next_sibling_result(h, r, **kw))
    h._launch_pick_for_sibling = (
        lambda t, **kw: ma.MonitorApp._launch_pick_for_sibling(h, t, **kw))
    h._on_own_next_result = (
        lambda *a, **kw: mm.MiniMonitorApp._on_own_next_result(h, *a, **kw))
    h._launch_pick_for_own = (
        lambda *a, **kw: mm.MiniMonitorApp._launch_pick_for_own(h, *a, **kw))


class _Case(unittest.TestCase):
    def host(self, current: str, shape: bytes | None) -> _Host:
        tmp = tempfile.TemporaryDirectory(prefix="t2426_")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        _tree(root, current, shape)
        h = _Host(root, current)
        _bind_real_callbacks(h)
        return h

    @staticmethod
    def repair_parent(h: _Host) -> None:
        (h._root / "aitasks" / "t7_parent.md").write_text(IMPLEMENTING, encoding="utf-8")

    def unlistable(self, path: Path) -> None:
        """Searchable but not listable; restored before the tree is removed."""
        if os.geteuid() == 0:
            self.skipTest("root ignores directory permissions")
        path.chmod(0o311)
        self.addCleanup(path.chmod, 0o755)


class MonitorAppTests(_Case):
    def setUp(self) -> None:
        p = patch.object(ma, "build_pick_screen", lambda *a, **k: _FakeScreen())
        p.start()
        self.addCleanup(p.stop)

    def test_refresh_suggest_and_launch_on_a_corrupt_child(self) -> None:
        for name, shape in SHAPES.items():
            with self.subTest(shape=name):
                h = self.host("7_1", shape)
                self.assertEqual(ma.MonitorApp._compute_completion(h), {})
                ma.MonitorApp.action_pick_next_sibling(h)
                [dialog] = h.pushed
                self.assertIsInstance(dialog, ma.NextSiblingDialog)
                self.assertEqual(dialog._current_status, UNREADABLE_TASK_STATUS)
                self.assertEqual(dialog._suggested_id, "7_2")
                ma.MonitorApp._launch_pick_for_sibling(h, "7_2")
                self.assertNotIn(("kill", "%7"), h.log)
                self.assertEqual(h._focused_pane_id, "%7")
                self.assertEqual(len(h.pushed), 2)          # the pick screen opened

    def test_corrupt_parent_is_not_closed(self) -> None:
        for name, shape in SHAPES.items():
            with self.subTest(shape=name):
                h = self.host("7", shape)
                ma.MonitorApp._launch_pick_for_sibling(h, "7_1")
                self.assertNotIn(("kill", "%7"), h.log)

    def test_readable_parent_is_still_closed(self) -> None:
        h = self.host("7", None)
        ma.MonitorApp._launch_pick_for_sibling(h, "7_1")
        self.assertIn(("kill", "%7"), h.log)

    def test_kept_promise_survives_a_repair_on_both_routes(self) -> None:
        """The dialog said "kept"; repairing the file before the user picks
        must not turn that into a close, by the direct pick or the chooser."""
        for route in ("pick", "choose"):
            with self.subTest(route=route):
                h = self.host("7", SHAPES["truncated"])
                ma.MonitorApp.action_pick_next_sibling(h)
                self.assertEqual(h.pushed[0]._current_status, UNREADABLE_TASK_STATUS)
                self.repair_parent(h)
                if route == "pick":
                    h.callbacks[0](("pick", "7_1"))
                else:
                    h.callbacks[0](("choose", "7"))
                    self.assertIsInstance(h.pushed[1], ma.ChooseSiblingModal)
                    h.callbacks[1]("7_1")
                self.assertNotIn(("kill", "%7"), h.log)
                self.assertIsInstance(h.pushed[-1], _FakeScreen)   # still launched

    def test_close_promise_still_closes_through_the_dialog(self) -> None:
        h = self.host("7", None)
        ma.MonitorApp.action_pick_next_sibling(h)
        h.callbacks[0](("pick", "7_1"))
        self.assertIn(("kill", "%7"), h.log)

    def test_choice_belongs_to_the_dialogs_pane_after_a_focus_switch(self) -> None:
        """Auto-switch moves focus to another agent while the dialog is open;
        the choice still acts on the pane the dialog described, on both
        routes, and never closes the newly focused one."""
        for route in ("pick", "choose"):
            with self.subTest(route=route):
                h = self.host("7", None)          # readable parent: close promised
                h.add_pane("%8", "agent-pick-8", awaiting=True)
                ma.MonitorApp.action_pick_next_sibling(h)
                self.assertTrue(ma.MonitorApp._maybe_auto_switch(h))
                self.assertEqual(h._focused_pane_id, "%8")
                if route == "pick":
                    h.callbacks[0](("pick", "7_1"))
                else:
                    h.callbacks[0](("choose", "7"))
                    self.assertEqual([r[0] for r in h.pushed[1]._siblings],
                                     ["7_1", "7_2"])
                    h.callbacks[1]("7_1")
                self.assertNotIn(("kill", "%8"), h.log)
                self.assertIn(("kill", "%7"), h.log)
                self.assertEqual(h._focused_pane_id, "%8")   # focus untouched

    def test_bound_pane_holding_another_task_is_not_closed(self) -> None:
        h = self.host("7", None)
        ma.MonitorApp.action_pick_next_sibling(h)
        h.snap.pane.window_name = "agent-pick-9"   # the pane now runs t9
        h.callbacks[0](("pick", "7_1"))
        self.assertNotIn(("kill", "%7"), h.log)

    def test_unlistable_archived_directory_is_not_completion(self) -> None:
        """No task path was resolved, so nothing reads as archived; a file
        that IS resolved under archived/ still counts as finished."""
        h = self.host("7_1", None)
        (h._root / "aitasks" / "t7" / "t7_1_one.md").unlink()
        archived = h._root / "aitasks" / "archived" / "t7"
        archived.mkdir(parents=True)
        self.unlistable(archived)
        info = h._task_cache.get_task_info("7_1")
        self.assertEqual(info.status, UNREADABLE_TASK_STATUS)
        self.assertEqual(info.task_file_abs, "")
        self.assertIn("cannot list aitasks/archived/t7", info.unreadable_detail)
        self.assertEqual(task_completion(info), "")
        self.assertEqual(ma.MonitorApp._compute_completion(h), {})
        # Control: a resolved (corrupt) archived file is still finished.
        archived.chmod(0o755)
        (archived / "t7_1_one.md").write_bytes(SHAPES["truncated"])
        info = h._task_cache.get_task_info("7_1")
        self.assertEqual(info.status, UNREADABLE_TASK_STATUS)
        self.assertEqual(task_completion(info), COMPLETION_ARCHIVED)

    def test_unlistable_task_directory_is_not_absence(self) -> None:
        h = self.host("7", None)
        self.unlistable(h._root / "aitasks")
        info = h._task_cache.get_task_info("7")
        self.assertIsNotNone(info)
        self.assertEqual(info.status, UNREADABLE_TASK_STATUS)
        self.assertEqual(h._task_cache.find_next_sibling("7")[0], "7_1")
        ma.MonitorApp._launch_pick_for_sibling(h, "7_1")
        self.assertNotIn(("kill", "%7"), h.log)

    def test_unlistable_child_directory_is_not_absence(self) -> None:
        h = self.host("7_1", None)
        (h._root / "aitasks" / "t7" / "t7_1_one.md").write_text(
            IMPLEMENTING, encoding="utf-8")
        self.unlistable(h._root / "aitasks" / "t7")
        self.assertEqual(h._task_cache.get_task_info("7_1").status,
                         UNREADABLE_TASK_STATUS)


class MiniMonitorAppTests(_Case):
    def test_refresh_suggest_and_launch_on_a_corrupt_child(self) -> None:
        for name, shape in SHAPES.items():
            with self.subTest(shape=name):
                h = self.host("7_1", shape)
                self.assertEqual(mm.MiniMonitorApp._compute_completion(h), {})
                mm.MiniMonitorApp.action_pick_next_for_own(h)
                [dialog] = h.pushed
                self.assertIsInstance(dialog, mm.NextSiblingDialog)
                self.assertEqual(dialog._current_status, UNREADABLE_TASK_STATUS)
                self.assertEqual(dialog._suggested_id, "7_2")
                mm.MiniMonitorApp._launch_pick_for_own(h, "7_2", "%7", "7_1", "")
                self.assertIn(("launch_pick", "7_2", None), h.log)

    def test_corrupt_parent_is_not_closed(self) -> None:
        for name, shape in SHAPES.items():
            with self.subTest(shape=name):
                h = self.host("7", shape)
                mm.MiniMonitorApp._launch_pick_for_own(h, "7_1", "%7", "7", "")
                self.assertIn(("launch_pick", "7_1", None), h.log)

    def test_readable_parent_is_still_closed(self) -> None:
        h = self.host("7", None)
        mm.MiniMonitorApp._launch_pick_for_own(h, "7_1", "%7", "7", "")
        self.assertIn(("launch_pick", "7_1", "%7"), h.log)

    def test_kept_promise_survives_a_repair_on_both_routes(self) -> None:
        for route in ("pick", "choose"):
            with self.subTest(route=route):
                h = self.host("7", SHAPES["truncated"])
                mm.MiniMonitorApp.action_pick_next_for_own(h)
                self.assertEqual(h.pushed[0]._current_status, UNREADABLE_TASK_STATUS)
                self.repair_parent(h)
                if route == "pick":
                    h.callbacks[0](("pick", "7_1"))
                else:
                    h.callbacks[0](("choose", "7"))
                    self.assertIsInstance(h.pushed[1], mm.ChooseSiblingModal)
                    h.callbacks[1]("7_1")
                self.assertIn(("launch_pick", "7_1", None), h.log)

    def test_close_promise_still_closes_through_the_dialog(self) -> None:
        h = self.host("7", None)
        mm.MiniMonitorApp.action_pick_next_for_own(h)
        h.callbacks[0](("pick", "7_1"))
        self.assertIn(("launch_pick", "7_1", "%7"), h.log)

    def test_bound_pane_holding_another_task_is_not_closed(self) -> None:
        h = self.host("7", None)
        h.snap.pane.window_name = "agent-pick-9"
        mm.MiniMonitorApp._launch_pick_for_own(h, "7_1", "%7", "7", "")
        self.assertIn(("launch_pick", "7_1", None), h.log)

    def test_unlistable_task_directory_is_not_absence(self) -> None:
        h = self.host("7", None)
        self.unlistable(h._root / "aitasks")
        mm.MiniMonitorApp._launch_pick_for_own(h, "7_1", "%7", "7", "")
        self.assertIn(("launch_pick", "7_1", None), h.log)


class MiniMonitorKillTimeRecheckTests(_Case):
    """``n`` re-checks its close conditions when the launch dialog is confirmed.

    The minimonitor launches the next agent first and closes the outgoing pane
    after, so its close happens at confirmation, not at the choice. These drive
    the REAL ``_launch_pick`` and ``_sibling_close_veto``; only the dialog, the
    tmux launch and the kill are stubbed.
    """

    def setUp(self) -> None:
        self.launched: list = []
        for target, value in (
            ("build_pick_screen", lambda *a, **k: _FakeScreen()),
            ("launch_in_tmux", lambda cmd, cfg: (self.launched.append(cmd), (1, None))[1]),
            ("maybe_spawn_minimonitor", lambda *a: None),
        ):
            p = patch.object(mm, target, value)
            p.start()
            self.addCleanup(p.stop)

    def live_host(self, shape: bytes | None = None) -> _Host:
        h = self.host("7", shape)
        h._launch_pick = (
            lambda *a, **kw: mm.MiniMonitorApp._launch_pick(h, *a, **kw))
        h._sibling_close_veto = (
            lambda *a: mm.MiniMonitorApp._sibling_close_veto(h, *a))
        return h

    @staticmethod
    def open_launch_dialog(h: _Host, route: str):
        """Choose ``7_1`` on ``route``; return the launch dialog's callback."""
        mm.MiniMonitorApp.action_pick_next_for_own(h)
        if route == "pick":
            h.callbacks[0](("pick", "7_1"))
        else:
            h.callbacks[0](("choose", "7"))
            h.callbacks[1]("7_1")
        return h.callbacks[-1]

    @staticmethod
    def confirm(callback) -> None:
        callback(mm.TmuxLaunchConfig(session="", window="agent-pick-7_1",
                                     new_session=False, new_window=False))

    def kills(self, h: _Host) -> list:
        return [e for e in h.log if e[0] == "kill"]

    def test_control_an_unchanged_pane_is_closed(self) -> None:
        for route in ("pick", "choose"):
            with self.subTest(route=route):
                h = self.live_host()
                self.confirm(self.open_launch_dialog(h, route))
                self.assertEqual(self.kills(h), [("kill", "%7")])

    def test_window_renamed_while_the_launch_dialog_is_open(self) -> None:
        for route in ("pick", "choose"):
            with self.subTest(route=route):
                h = self.live_host()
                callback = self.open_launch_dialog(h, route)
                h.live_names["%7"] = "agent-pick-9"
                self.launched.clear()
                self.confirm(callback)
                self.assertEqual(self.launched, ["cmd"])
                self.assertEqual(self.kills(h), [])
                self.assertIn(("notify", "The followed pane no longer runs t7 "
                               "— launched without kill"), h.log)

    def test_file_damaged_while_the_launch_dialog_is_open(self) -> None:
        for route in ("pick", "choose"):
            for name, shape in SHAPES.items():
                with self.subTest(route=route, shape=name):
                    h = self.live_host()
                    callback = self.open_launch_dialog(h, route)
                    (h._root / "aitasks" / "t7_parent.md").write_bytes(shape)
                    self.confirm(callback)
                    self.assertEqual(self.kills(h), [])
                    self.assertIn(("notify", "t7's task file is unreadable "
                                   "— launched without kill"), h.log)

    def test_pane_gone_or_unreadable_name_keeps_it(self) -> None:
        h = self.live_host()
        callback = self.open_launch_dialog(h, "pick")
        del h.live_names["%7"]
        self.confirm(callback)
        self.assertEqual(self.kills(h), [])

    def test_through_a_server_mode_monitor_client(self) -> None:
        """The apps hold a ``MonitorClient``, which in SERVER mode delegates
        only ``GATEWAY_NAMES``: the read must be one, or the confirmation
        raises after the launch, with the close undecided."""
        for renamed in (False, True):
            with self.subTest(renamed=renamed):
                h = self.live_host()
                client = sc.MonitorClient(h._monitor, kind="minimonitor",
                                          enabled=False)
                client._mode = sc.ClientMode.SERVER
                h._monitor = client
                callback = self.open_launch_dialog(h, "pick")
                if renamed:
                    h.live_names["%7"] = "agent-pick-9"
                self.confirm(callback)
                self.assertEqual(self.kills(h), [] if renamed else [("kill", "%7")])

    def test_kept_promise_is_still_a_veto(self) -> None:
        """Repaired before confirming: kept at the choice, so kept at the end."""
        for route in ("pick", "choose"):
            with self.subTest(route=route):
                h = self.live_host(SHAPES["truncated"])
                mm.MiniMonitorApp.action_pick_next_for_own(h)
                self.repair_parent(h)
                if route == "pick":
                    h.callbacks[0](("pick", "7_1"))
                else:
                    h.callbacks[0](("choose", "7"))
                    h.callbacks[1]("7_1")
                self.confirm(h.callbacks[-1])
                self.assertEqual(self.kills(h), [])


class LiveWindowNameReadTests(unittest.TestCase):
    """The real ``TmuxMonitor.get_pane_window_name_sync`` over a scripted gateway."""

    @staticmethod
    def monitor(answer: tuple[int, str]):
        mon = mc.TmuxMonitor.__new__(mc.TmuxMonitor)
        mon.calls = []
        mon.tmux_run = lambda args, timeout=5.0: (mon.calls.append(args), answer)[1]
        return mon

    def test_reads_the_name_tmux_reports_now(self) -> None:
        mon = self.monitor((0, "%7\tagent-pick-9\n"))
        self.assertEqual(mon.get_pane_window_name_sync("%7"), (True, "agent-pick-9"))
        self.assertEqual(mon.calls, [["display-message", "-p", "-t", "%7",
                                      "#{pane_id}\t#{window_name}"]])

    def test_anything_but_an_echo_of_the_pane_is_unproven(self) -> None:
        # tmux 3.8 answers a pane that is gone with exit 0 and "\t\n".
        for answer in ((1, ""), (0, ""), (0, "\t\n"), (0, "%8\tagent-pick-7"),
                       (0, "%7")):
            with self.subTest(answer=answer):
                self.assertEqual(
                    self.monitor(answer).get_pane_window_name_sync("%7"), (False, ""))


if __name__ == "__main__":
    unittest.main()
