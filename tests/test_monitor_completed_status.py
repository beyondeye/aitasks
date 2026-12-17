"""Render-level tests for the COMPLETED agent status (t1322).

Adds the fourth state to the monitor/minimonitor status ladder:
``PROMPT > COMPLETED > IDLE > active``, as the four ``STATE_STYLE_*``
constants in ``monitor_shared``. Before t1322 a finished agent read
``IDLE 412s`` in yellow — indistinguishable from one that had hung.

Colour is asserted through those constants, never as a literal: the values
themselves are ratified once, in ``test_markup_colour_contract.py``, and that
they actually *paint* is proved by the composited tier in the same file. A
literal here would assert only that ``_state_color`` returns what
``_state_color`` returns (t1453).

Follows the conventions established by ``test_monitor_shadow_status.py``:
colour is asserted on the **raw markup** string (``.plain`` strips styles, so it
proves glyph presence and ordering only), and app instances are constructed
unmounted with duck-typed collaborators where the DOM is not needed.
"""

from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "board"))

# MonitorApp only renames its tmux window when constructed with
# rename_window=True, but scrub the ambient tmux env so on_mount takes the
# deterministic not-inside-tmux path regardless of where the suite runs.
os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

from rich.text import Text  # noqa: E402

from monitor.monitor_core import (  # noqa: E402
    PaneCategory, PaneSnapshot, TaskInfo, TmuxPaneInfo,
    task_id_from_window_name, task_ref_from_window_name,
)
from monitor.monitor_shared import (  # noqa: E402
    SHADOW_GLYPH, STATE_STYLE_ACTIVE, STATE_STYLE_DONE, STATE_STYLE_IDLE,
    STATE_STYLE_PROMPT, format_pane_status, format_shadow_glyph,
    format_state_dot, task_completion, COMPLETION_DONE, COMPLETION_ARCHIVED,
    PANE_STATUS_MAX_CELLS, STATE_STYLE_MAYBE, STATE_STYLE_ARCHIVED,
)
from monitor.monitor_core import QUESTION_UNASSOCIATED_KIND  # noqa: E402
from rich.console import Console  # noqa: E402
from monitor.monitor_app import MonitorApp  # noqa: E402
from monitor.minimonitor_app import MiniMonitorApp  # noqa: E402


def _pane(pane_id, window_name="agent-pick-42", category=PaneCategory.AGENT):
    idx = int(pane_id.lstrip("%"))
    return TmuxPaneInfo(
        window_index=str(idx), window_name=window_name, pane_index="0",
        pane_id=pane_id, pane_pid=1000 + idx, current_command="bash",
        width=80, height=24, category=category, session_name="demo",
    )


def _snapshot(pane, *, awaiting=False, idle=False) -> PaneSnapshot:
    return PaneSnapshot(
        pane=pane, content="x", timestamp=0.0,
        idle_seconds=412.0 if idle else 0.0, is_idle=idle,
        awaiting_input=awaiting,
        awaiting_input_kind="claude_proceed" if awaiting else "",
    )


def _info(status="Done", task_file_abs="/r/aitasks/t42_x.md", *,
          workflow_done=False, bundled=False) -> TaskInfo:
    return TaskInfo(
        task_id="42", task_file="aitasks/t42_x.md", title="Some task",
        priority="medium", effort="medium", issue_type="feature",
        status=status, body="", plan_content=None,
        task_file_abs=task_file_abs, workflow_done=workflow_done,
        bundled=bundled,
    )


def _set_completion(app, completed):
    """Publish a tick's completion the way `_refresh_data` does.

    ``completed`` is a ``{pane_id: completion}`` map, or a set of pane ids that
    all read DONE.
    """
    if not isinstance(completed, dict):
        completed = {pid: COMPLETION_DONE for pid in completed}
    app._pane_completion = dict(completed)
    app._completed_pane_ids = frozenset(completed)


class _FakeMonitor:
    """Duck-typed monitor: compare-mode + shadow lookup only."""

    multi_session = False

    def __init__(self, shadow_by_followed=None):
        self._shadow = shadow_by_followed or {}

    def get_compare_mode(self, pane_id):
        return "stripped"

    def is_compare_mode_overridden(self, pane_id):
        return False

    def get_shadow_snapshot(self, followed_pane_id):
        return self._shadow.get(followed_pane_id)

    def get_session_to_project_mapping(self):
        # Empty: these tests assert on the completed/idle badge, so every row
        # resolves no project root and renders the unmarked ☆ (t1326).
        return {}

    def control_state(self):
        from monitor.monitor_core import TmuxControlState
        return TmuxControlState.CONNECTED


class _FakeTaskCache:
    """Resolves every agent pane to one task id with a fixed TaskInfo."""

    def __init__(self, info, task_id="42"):
        self._info = info
        self._task_id = task_id

    def get_task_id_for_pane(self, pane):
        return self._task_id

    def get_task_info(self, task_id, session_name=""):
        return self._info

    def update_session_mapping(self, mapping):
        pass


class TaskCompletionTests(unittest.TestCase):
    """`task_completion` — archived vs done vs live, every signal."""

    def test_status_done_without_record_is_archived(self):
        self.assertEqual(task_completion(_info(status="Done")),
                         COMPLETION_ARCHIVED)

    def test_archived_path_before_status_flip(self):
        self.assertEqual(task_completion(_info(
            status="Implementing",
            task_file_abs="/r/aitasks/archived/t42_x.md")), COMPLETION_ARCHIVED)

    def test_bundled_is_archived(self):
        self.assertEqual(task_completion(_info(
            status="Implementing", task_file_abs="", bundled=True)),
            COMPLETION_ARCHIVED)

    def test_recorded_end_is_done(self):
        self.assertEqual(task_completion(_info(status="Done", workflow_done=True)),
                         COMPLETION_DONE)
        self.assertEqual(task_completion(_info(
            status="Done", task_file_abs="", bundled=True, workflow_done=True)),
            COMPLETION_DONE)

    def test_a_record_on_a_live_task_is_not_done(self):
        """The reader never says done for an active task; the predicate must
        not either, whatever the flag says."""
        self.assertEqual(task_completion(_info(status="Ready", workflow_done=True)),
                         "")

    def test_active_ready_is_not_completed(self):
        self.assertEqual(task_completion(_info(status="Ready")), "")

    def test_none_is_not_completed(self):
        self.assertEqual(task_completion(None), "")

    def test_implementing_in_active_dir_is_not_completed(self):
        self.assertEqual(task_completion(_info(status="Implementing")), "")


class WindowNameTaskIdTests(unittest.TestCase):
    """Every window name the framework's launch sites actually emit.

    ``agent-resume-<id>`` was added in t1322: the board launches resumed agents
    into those windows and they previously matched nothing, so a resumed agent
    had no task id at all — no title, no gate summary, and no way to ever reach
    COMPLETED.
    """

    def test_launcher_emitted_names_resolve(self):
        cases = {
            # monitor_app.py:2507,2587 / minimonitor_app.py:1016 / board:6989,7161
            "agent-pick-42": "42",
            "agent-pick-635_3": "635_3",
            # codebrowser/history_screen.py:430
            "agent-qa-42": "42",
            "agent-qa-100_1": "100_1",
            # board/aitask_board.py:7918 — the t1322 addition
            "agent-resume-1322": "1322",
            "agent-resume-1322_4": "1322_4",
        }
        for name, expected in cases.items():
            with self.subTest(window_name=name):
                self.assertEqual(task_id_from_window_name(name), expected)

    def test_the_ref_pairs_the_operation_with_the_same_task_id(self):
        """t1848: the freeze engine records both halves, like the hook."""
        cases = {
            "agent-pick-42": ("pick", "42"),
            "agent-qa-100_1": ("qa", "100_1"),
            "agent-resume-1322_4": ("resume", "1322_4"),
            "agent-explore-5": None,
            "agent-pick-42-2": None,
        }
        for name, expected in cases.items():
            with self.subTest(window_name=name):
                self.assertEqual(task_ref_from_window_name(name), expected)

    def test_taskless_agent_windows_stay_none(self):
        """Prefixes that carry no task id must not start resolving."""
        for name in (
            "agent-explore-5",       # lib/tui_switcher.py:1112
            "agent-raw-5",           # lib/tui_switcher.py:1257
            "agent-pick-42-2",       # unique_window_name() collision suffix
            "agent-pick-",
            "agent-pick-abc",
            "shadow-agent-pick-42",
            "bash",
        ):
            with self.subTest(window_name=name):
                self.assertIsNone(task_id_from_window_name(name))


class LadderTests(unittest.TestCase):
    """The four states, in precedence order, on the raw markup."""

    def test_active(self):
        s = _snapshot(_pane("%1"))
        self.assertEqual(format_state_dot(s, False), f"[{STATE_STYLE_ACTIVE}]●[/]")
        self.assertEqual(format_pane_status(s, False), f"[{STATE_STYLE_ACTIVE}]Active[/]")

    def test_idle(self):
        s = _snapshot(_pane("%1"), idle=True)
        self.assertEqual(format_state_dot(s, False), f"[{STATE_STYLE_IDLE}]●[/]")
        self.assertEqual(
            format_pane_status(s, False), f"[{STATE_STYLE_IDLE}]IDLE 6m[/]"
        )

    def test_completed(self):
        s = _snapshot(_pane("%1"), idle=True)
        self.assertEqual(format_state_dot(s, COMPLETION_DONE), f"[{STATE_STYLE_DONE}]●[/]")
        self.assertEqual(
            format_pane_status(s, COMPLETION_DONE), f"[{STATE_STYLE_DONE}]DONE 6m[/]"
        )

    def test_the_four_state_styles_are_pairwise_distinct(self):
        """The ladder is only readable if no two rungs share a colour.

        This is the property the old per-state literal assertions were reaching
        for and never actually expressed — each of them only restated what
        ``_state_color`` returns (t1453).
        """
        styles = {
            "PROMPT": STATE_STYLE_PROMPT,
            "DONE": STATE_STYLE_DONE,
            "IDLE": STATE_STYLE_IDLE,
            "ACTIVE": STATE_STYLE_ACTIVE,
        }
        colours = {name: style.split()[-1] for name, style in styles.items()}
        self.assertEqual(
            len(set(colours.values())), len(colours),
            f"two states share a colour: {colours}",
        )

    def test_prompt_outranks_completed(self):
        """A completed agent parked on its final prompt still reads PROMPT."""
        s = _snapshot(_pane("%1"), awaiting=True, idle=True)
        self.assertEqual(format_state_dot(s, COMPLETION_DONE), f"[{STATE_STYLE_PROMPT}]●[/]")
        self.assertEqual(
            format_pane_status(s, COMPLETION_DONE), f"[{STATE_STYLE_PROMPT}]PROMPT 6m[/]"
        )

    def test_archived_badge_is_not_blue(self):
        s = _snapshot(_pane("%1"), idle=True)
        self.assertEqual(format_state_dot(s, COMPLETION_ARCHIVED),
                         f"[{STATE_STYLE_ARCHIVED}]●[/]")
        self.assertEqual(format_pane_status(s, COMPLETION_ARCHIVED),
                         f"[{STATE_STYLE_ARCHIVED}]ARCH 6m[/]")
        self.assertNotEqual(STATE_STYLE_ARCHIVED, STATE_STYLE_DONE)

    def test_prompt_outranks_archived(self):
        s = _snapshot(_pane("%1"), awaiting=True, idle=True)
        self.assertEqual(format_pane_status(s, COMPLETION_ARCHIVED),
                         f"[{STATE_STYLE_PROMPT}]PROMPT 6m[/]")

    def test_the_archived_badge_fits_the_status_column(self):
        s = _snapshot(_pane("%1"), idle=True)
        s.idle_seconds = 999 * 3600.0
        plain = Text.from_markup(format_pane_status(s, COMPLETION_ARCHIVED)).plain
        self.assertLessEqual(len(plain), PANE_STATUS_MAX_CELLS)

    def test_completed_outranks_idle(self):
        s = _snapshot(_pane("%1"), idle=True)
        self.assertIn(STATE_STYLE_DONE, format_state_dot(s, COMPLETION_DONE))
        self.assertNotIn(STATE_STYLE_IDLE, format_state_dot(s, COMPLETION_DONE))

    def test_defaults_preserve_pre_t1322_output(self):
        """Byte-identity negative control for the un-completed path."""
        for kwargs in ({}, {"idle": True}, {"awaiting": True}):
            s = _snapshot(_pane("%1"), **kwargs)
            self.assertEqual(format_state_dot(s), format_state_dot(s, False))
            self.assertEqual(format_pane_status(s), format_pane_status(s, False))

    def test_shadow_glyph_never_renders_completed(self):
        """A shadow is advisory and has no task, so it can never be blue."""
        shadow = _snapshot(_pane("%9"), idle=True)
        self.assertEqual(
            format_shadow_glyph(shadow), f"[{STATE_STYLE_IDLE}]{SHADOW_GLYPH}[/]"
        )
        self.assertNotIn(STATE_STYLE_DONE, format_shadow_glyph(shadow))


class CardRenderTests(unittest.TestCase):
    """Both card builders, driven off the per-tick completed set."""

    def _monitor_app(self, completed_ids, info=None):
        app = MonitorApp(session="demo", project_root=REPO_ROOT)
        app._monitor = _FakeMonitor()
        app._task_cache = _FakeTaskCache(info if info is not None else _info())
        _set_completion(app, completed_ids)
        return app

    def _mini_app(self, completed_ids, info=None):
        app = MiniMonitorApp(session="demo", project_root=REPO_ROOT)
        app._monitor = _FakeMonitor()
        app._task_cache = _FakeTaskCache(info if info is not None else _info())
        _set_completion(app, completed_ids)
        return app

    def test_monitor_card_shows_completed(self):
        app = self._monitor_app({"%1"})
        row = app._format_agent_card_text(_snapshot(_pane("%1"), idle=True))
        self.assertIn(f"[{STATE_STYLE_DONE}]●[/]", row)
        self.assertIn(f"[{STATE_STYLE_DONE}]DONE 6m[/]", row)

    def test_monitor_card_idle_when_not_in_set(self):
        app = self._monitor_app(set())
        row = app._format_agent_card_text(_snapshot(_pane("%1"), idle=True))
        self.assertIn(f"[{STATE_STYLE_IDLE}]●[/]", row)
        self.assertIn(f"[{STATE_STYLE_IDLE}]IDLE 6m[/]", row)

    def test_mini_card_shows_completed(self):
        app = self._mini_app({"%1"})
        row = app._agent_card_text(_snapshot(_pane("%1"), idle=True))
        self.assertIn(f"[{STATE_STYLE_DONE}]●[/]", row)
        self.assertIn(f"[{STATE_STYLE_DONE}]DONE 6m[/]", row)

    def test_monitor_card_shows_archived(self):
        app = self._monitor_app({"%1": COMPLETION_ARCHIVED})
        row = app._format_agent_card_text(_snapshot(_pane("%1"), idle=True))
        self.assertIn(f"[{STATE_STYLE_ARCHIVED}]ARCH 6m[/]", row)
        self.assertNotIn(STATE_STYLE_DONE, row)

    def test_mini_card_shows_archived(self):
        app = self._mini_app({"%1": COMPLETION_ARCHIVED})
        row = app._agent_card_text(_snapshot(_pane("%1"), idle=True))
        self.assertIn(f"[{STATE_STYLE_ARCHIVED}]ARCH 6m[/]", row)
        self.assertNotIn(STATE_STYLE_DONE, row)

    def test_mini_card_idle_when_not_in_set(self):
        app = self._mini_app(set())
        row = app._agent_card_text(_snapshot(_pane("%1"), idle=True))
        self.assertIn(f"[{STATE_STYLE_IDLE}]●[/]", row)

    def test_set_is_sole_source_not_the_card_lookup(self):
        """The set wins over the builder's own get_task_info result.

        Guards the one-tick disagreement: an archive landing between
        _compute_completion and the card build would flip the identity gate
        and leave the badge contradicting the session bar and auto-switch.
        """
        # Task on disk says Done, but the set (this tick) says not completed.
        app = self._monitor_app(set(), info=_info(status="Done"))
        row = app._format_agent_card_text(_snapshot(_pane("%1"), idle=True))
        self.assertIn(f"[{STATE_STYLE_IDLE}]IDLE 6m[/]", row)
        self.assertNotIn(STATE_STYLE_DONE, row)

        # And the converse: set says completed, task on disk still Ready.
        app2 = self._monitor_app({"%1"}, info=_info(status="Ready"))
        row2 = app2._format_agent_card_text(_snapshot(_pane("%1"), idle=True))
        self.assertIn(f"[{STATE_STYLE_DONE}]DONE 6m[/]", row2)

    def test_mounted_card_renders_completed_dot(self):
        """The composited widget, not just the builder's return string."""
        async def runner():
            app = MonitorApp(session="demo", project_root=REPO_ROOT)
            async with app.run_test(size=(100, 30)) as pilot:
                app._monitor = _FakeMonitor()
                app._task_cache = _FakeTaskCache(_info())
                _set_completion(app, {"%1"})
                app._snapshots = {"%1": _snapshot(_pane("%1"), idle=True)}
                app._focused_pane_id = "%1"
                app._rebuild_pane_list()
                await pilot.pause()
                cards = list(app.query("#pane-list PaneCard"))
                self.assertEqual(len(cards), 1)
                rendered = cards[0].render()
                plain = getattr(
                    rendered, "plain", Text.from_markup(str(rendered)).plain
                )
                self.assertIn("●", plain)
                self.assertIn("DONE", plain)
                self.assertNotIn("IDLE", plain)

        asyncio.run(runner())

    def test_agents_header_carries_legend(self):
        app = self._monitor_app(set())
        header = app._agents_header_text(3)
        self.assertIn("CODE AGENTS (3)", header)
        for word in ("active", "prompt", "idle", "done", "archived"):
            self.assertIn(word, header)
        self.assertIn(f"[{STATE_STYLE_DONE}]●[/]", header)
        self.assertIn(f"[{STATE_STYLE_ARCHIVED}]●[/]", header)


class CounterPartitionTests(unittest.TestCase):
    """The bars must partition agents on the same ladder as the badges."""

    def _counts(self, app_cls, snapshots, completed_ids):
        """Drive the real bar builder and read the three counters back."""
        app = app_cls(session="demo", project_root=REPO_ROOT)
        app._monitor = _FakeMonitor()
        app._task_cache = _FakeTaskCache(_info())
        app._snapshots = {s.pane.pane_id: s for s in snapshots}
        _set_completion(app, completed_ids)

        captured = {}

        class _Bar:
            def update(self, text):
                captured["text"] = text

        app.query_one = lambda *a, **k: _Bar()
        if app_cls is MonitorApp:
            app._auto_switch = False
            app._rebuild_session_bar()
        else:
            app._session = "demo"
            app._rebuild_session_bar()
        return captured["text"]

    def test_completed_not_counted_as_idle(self):
        snaps = [_snapshot(_pane("%1"), idle=True), _snapshot(_pane("%2"), idle=True)]
        text = self._counts(MonitorApp, snaps, {"%1"})
        self.assertIn("1 done", text)
        self.assertIn("1 idle", text)

    def test_completed_and_awaiting_counts_once_as_awaiting(self):
        """The double-count bug: awaiting must exclude it from done."""
        snaps = [_snapshot(_pane("%1"), awaiting=True, idle=True)]
        text = self._counts(MonitorApp, snaps, {"%1"})
        self.assertIn("1 awaiting", text)
        self.assertNotIn("done", text)
        self.assertNotIn("idle", text)

    def test_archived_has_its_own_term(self):
        snaps = [_snapshot(_pane("%1"), idle=True),
                 _snapshot(_pane("%2"), idle=True),
                 _snapshot(_pane("%3"), idle=True)]
        text = self._counts(MonitorApp, snaps,
                            {"%1": COMPLETION_DONE, "%2": COMPLETION_ARCHIVED})
        self.assertIn("1 done", text)
        self.assertIn("1 archived", text)
        self.assertIn("1 idle", text)
        mini = self._counts(MiniMonitorApp, snaps,
                            {"%1": COMPLETION_DONE, "%2": COMPLETION_ARCHIVED})
        self.assertIn("1d", mini)
        self.assertIn("1a", mini)
        self.assertIn("1 idle", mini)

    def test_archived_and_awaiting_counts_once_as_awaiting(self):
        snaps = [_snapshot(_pane("%1"), awaiting=True, idle=True)]
        text = self._counts(MonitorApp, snaps, {"%1": COMPLETION_ARCHIVED})
        self.assertIn("1 awaiting", text)
        self.assertNotIn("archived", text)

    def test_mini_bar_partitions_identically(self):
        snaps = [
            _snapshot(_pane("%1"), idle=True),
            _snapshot(_pane("%2"), awaiting=True, idle=True),
            _snapshot(_pane("%3"), idle=True),
        ]
        text = self._counts(MiniMonitorApp, snaps, {"%1", "%2"})
        # %1 done, %2 awaiting (not done), %3 idle — one bucket each.
        self.assertIn("1 awaiting", text)
        self.assertIn("1d", text)
        self.assertIn("1 idle", text)


class AutoSwitchTests(unittest.TestCase):
    """A finished agent is idle forever and must never capture focus."""

    def _app(self, snapshots, completed_ids, focused):
        app = MonitorApp(session="demo", project_root=REPO_ROOT)
        app._monitor = _FakeMonitor()
        app._task_cache = _FakeTaskCache(_info())
        app._snapshots = {s.pane.pane_id: s for s in snapshots}
        _set_completion(app, completed_ids)
        app._focused_pane_id = focused
        return app

    def test_never_switches_to_a_completed_pane(self):
        active = _snapshot(_pane("%1"))
        done = _snapshot(_pane("%2"), idle=True)
        app = self._app([active, done], {"%2"}, "%1")
        self.assertFalse(app._maybe_auto_switch())
        self.assertEqual(app._focused_pane_id, "%1")

    def test_still_switches_to_a_genuinely_idle_pane(self):
        """Negative control: the filter must not disable auto-switch outright."""
        active = _snapshot(_pane("%1"))
        idle = _snapshot(_pane("%2"), idle=True)
        app = self._app([active, idle], set(), "%1")
        self.assertTrue(app._maybe_auto_switch())
        self.assertEqual(app._focused_pane_id, "%2")

    def test_never_switches_to_an_archived_idle_pane(self):
        active = _snapshot(_pane("%1"))
        arch = _snapshot(_pane("%2"), idle=True)
        app = self._app([active, arch], {"%2": COMPLETION_ARCHIVED}, "%1")
        self.assertFalse(app._maybe_auto_switch())
        self.assertEqual(app._focused_pane_id, "%1")

    def test_an_archived_or_done_pane_awaiting_input_is_still_surfaced(self):
        """Awaiting-input priority is kept: a prompt left after archival needs
        the user, whether or not the end was recorded."""
        for state in (COMPLETION_ARCHIVED, COMPLETION_DONE):
            with self.subTest(state=state):
                active = _snapshot(_pane("%1"))
                asking = _snapshot(_pane("%2"), awaiting=True, idle=True)
                app = self._app([active, asking], {"%2": state}, "%1")
                self.assertTrue(app._maybe_auto_switch())
                self.assertEqual(app._focused_pane_id, "%2")

    def test_does_not_keep_a_completed_focused_pane(self):
        """A completed current pane needs no attention — move on to the idle one."""
        done = _snapshot(_pane("%1"), idle=True)
        idle = _snapshot(_pane("%2"), idle=True)
        app = self._app([done, idle], {"%1"}, "%1")
        self.assertTrue(app._maybe_auto_switch())
        self.assertEqual(app._focused_pane_id, "%2")


class UnassociatedQuestionRenderTests(unittest.TestCase):
    """A daemon-hosted question marks every pane that COULD hold it (t2281).
    That is not a PROMPT verdict and must not look or count like one: asserted
    on what both monitors render, from snapshots a real TmuxMonitor produced."""

    def _snapshots(self):
        """One waiting question, two candidate panes, one pane that serves
        its own waiting question - classified by a real TmuxMonitor."""
        import dataclasses
        import time
        from monitor.monitor_core import TmuxMonitor

        class Watcher:
            def for_pane(self, pane_pid):
                if pane_pid in (1001, 1002):
                    return {"session_id": "s1", "association": "candidate"}
                if pane_pid == 1003:
                    return {"session_id": "s2", "association": "process"}
                return None

        mon = TmuxMonitor(session="demo", idle_threshold=0.05, question_watcher=Watcher())
        panes = [dataclasses.replace(_pane(f"%{n}", f"agent-pick-{40 + n}"),
                                     current_command="codex") for n in (1, 2, 3, 4)]
        screen = "› Ask Codex to do anything\n"
        for pane in panes:
            mon._finalize_capture(pane, screen)
        time.sleep(0.08)
        return [mon._finalize_capture(pane, screen) for pane in panes]

    def _app(self, app_cls, snapshots):
        app = app_cls(session="demo", project_root=REPO_ROOT)
        app._monitor = _FakeMonitor()
        app._task_cache = _FakeTaskCache(_info(status="Implementing"))
        app._snapshots = {s.pane.pane_id: s for s in snapshots}
        app._completed_pane_ids = frozenset()
        app._pane_completion = {}
        return app

    def _bar(self, app_cls, snapshots):
        app = self._app(app_cls, snapshots)
        captured = {}

        class _Bar:
            def update(self, text):
                captured["text"] = text

        app.query_one = lambda *a, **k: _Bar()
        if app_cls is MonitorApp:
            app._auto_switch = False
        else:
            app._session = "demo"
        app._rebuild_session_bar()
        return Text.from_markup(captured["text"]).plain

    def test_cards_show_candidates_differently_from_a_prompt(self):
        first, second, serving, idle = self._snapshots()
        self.assertTrue(first.awaiting_input and second.awaiting_input and serving.awaiting_input)
        for app_cls, card in ((MonitorApp, "_format_agent_card_text"),
                              (MiniMonitorApp, "_agent_card_text")):
            with self.subTest(app_cls.__name__):
                app = self._app(app_cls, [first, second, serving, idle])
                shown = {s.pane.pane_id: Text.from_markup(getattr(app, card)(s))
                         for s in (first, second, serving, idle)}
                for pane_id in ("%1", "%2"):
                    plain = shown[pane_id].plain
                    self.assertIn("ASKED? ", plain)
                    self.assertIn("○", plain)
                    self.assertNotIn("PROMPT", plain)
                    self.assertNotIn("●", plain)
                self.assertIn("PROMPT ", shown["%3"].plain)
                self.assertIn("●", shown["%3"].plain)
                self.assertNotIn("ASKED?", shown["%3"].plain)
                self.assertIn("IDLE ", shown["%4"].plain)
                # Not by wording alone: the badge and the dot are styled apart.
                style = lambda text, needle: str(text.get_style_at_offset(
                    Console(), text.plain.index(needle)))
                self.assertNotEqual(style(shown["%1"], "ASKED?"), style(shown["%3"], "PROMPT"))
                self.assertNotEqual(style(shown["%1"], "○"), style(shown["%3"], "●"))

    def test_bars_count_candidates_apart_from_awaiting(self):
        snapshots = self._snapshots()
        for app_cls in (MonitorApp, MiniMonitorApp):
            with self.subTest(app_cls.__name__):
                text = self._bar(app_cls, snapshots)
                self.assertIn("1 awaiting", text)
                self.assertIn("2 asked?", text)
                self.assertIn("1 idle", text)
                # Candidates alone: no "awaiting" term at all.
                text = self._bar(app_cls, snapshots[:2])
                self.assertNotIn("awaiting", text)
                self.assertIn("2 asked?", text)
                self.assertNotIn("idle", text)

    def test_badge_and_dot_markup(self):
        maybe = PaneSnapshot(pane=_pane("%1"), content="x", timestamp=0.0, idle_seconds=412.0,
                             is_idle=True, awaiting_input=True,
                             awaiting_input_kind=QUESTION_UNASSOCIATED_KIND)
        self.assertEqual(format_pane_status(maybe), f"[{STATE_STYLE_MAYBE}]ASKED? 6m[/]")
        self.assertEqual(format_state_dot(maybe), f"[{STATE_STYLE_MAYBE}]○[/]")
        # Also on a finished task: still not a PROMPT, and not DONE either.
        self.assertEqual(format_pane_status(maybe, COMPLETION_DONE), f"[{STATE_STYLE_MAYBE}]ASKED? 6m[/]")
        self.assertEqual(len({STATE_STYLE_MAYBE, STATE_STYLE_PROMPT, STATE_STYLE_DONE,
                              STATE_STYLE_IDLE, STATE_STYLE_ACTIVE}), 5)
        self.assertLessEqual(len("ASKED? 999h"), PANE_STATUS_MAX_CELLS)

    def test_candidate_is_withheld_as_evidence_about_the_pane(self):
        from monitor.monitor_shared import awaiting_evidence
        first, _second, serving, idle = self._snapshots()
        self.assertEqual(awaiting_evidence(first), (None, ""))
        self.assertEqual(awaiting_evidence(serving), (True, "codex_question_at_prompt"))
        self.assertEqual(awaiting_evidence(idle), (False, ""))
        self.assertEqual(awaiting_evidence(None), (None, ""))

    def test_auto_switch_prefers_a_pane_that_is_waiting(self):
        first, second, serving, idle = self._snapshots()
        first = PaneSnapshot(**{**first.__dict__, "idle_seconds": 9000.0})
        app = self._app(MonitorApp, [first, second, serving, idle])
        app._focused_pane_id = "%9"
        app._snapshots["%9"] = _snapshot(_pane("%9"))
        self.assertTrue(app._maybe_auto_switch())
        self.assertEqual(app._focused_pane_id, "%3")


if __name__ == "__main__":
    unittest.main(verbosity=1)
