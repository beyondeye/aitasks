"""Action-contract tests for the prioritized-agent mark (t1326).

Bindings and glyphs passing is not enough: a wrong-root write or a dead
notification path would sail through a render-only suite while silently filing
one repo's agent under another repo's root. This module pins the seam itself —
the exact argv handed to the locked writer, and each of the four outcomes.

Both apps are covered. They have independent root-resolution and refresh paths,
so covering one does not cover the other.

**Target resolution split (t1383).** The shared write path is
`AgentMarksMixin._cycle_mark_for`, and everything below the target — argv,
strict root, the four outcomes — is asserted against *it*, for both apps.
Above it the two diverge: the full monitor resolves through live focus
(`FocusResolutionTests` here), while the minimonitor overrides
`action_toggle_mark` to target the agent it follows
(`test_minimonitor_own_mark.py`). Driving `action_toggle_mark` for both apps
here would silently test two different things.
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "board"))

os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

import agent_marks  # noqa: E402
from monitor.minimonitor_app import MiniMonitorApp  # noqa: E402
from monitor.monitor_app import MonitorApp  # noqa: E402
from monitor.monitor_core import (  # noqa: E402
    PaneCategory, PaneSnapshot, TmuxPaneInfo,
)

SESSION = "demo"
OTHER_SESSION = "other"

BOTH_APPS = (MiniMonitorApp, MonitorApp)


def pane(window, *, session=SESSION, pane_id="%1",
         category=PaneCategory.AGENT) -> TmuxPaneInfo:
    return TmuxPaneInfo(
        window_index="1", window_name=window, pane_index="0", pane_id=pane_id,
        pane_pid=4242, current_command="node", width=80, height=24,
        category=category, session_name=session,
    )


def snapshot(window, **kw) -> PaneSnapshot:
    return PaneSnapshot(
        pane=pane(window, **kw), content="x", timestamp=0.0,
        idle_seconds=1.0, is_idle=False,
    )


class _FakeMonitor:
    """Publishes the discovery-derived liveness facts the purge reads.

    Deliberately independent of any snapshot set: the real monitor records these
    at DISCOVERY time, so a pane whose content capture failed is still present.
    """

    multi_session = True

    def __init__(self, mapping, *, sessions=None, agents=None):
        self._mapping = mapping
        self._sessions = frozenset(sessions or ())
        self._agents = frozenset(agents or ())

    def get_session_to_project_mapping(self): return self._mapping
    def last_enumerated_sessions(self): return self._sessions
    def last_discovered_agents(self): return self._agents


class _ActionFixture(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.store = self.tmp / "marks.json"
        self.here = self.tmp / "here"
        self.there = self.tmp / "there"
        self.here.mkdir()
        self.there.mkdir()

    def app(self, cls, *, focused="%1", snaps=None, mapping=None, reply=(0, ""),
            sessions=None, agents=None):
        app = cls.__new__(cls)
        app._project_root = self.here
        app._monitor = _FakeMonitor(
            mapping if mapping is not None
            else {SESSION: self.here, OTHER_SESSION: self.there},
            sessions=sessions, agents=agents,
        )
        app._snapshots = snaps if snaps is not None else {"%1": snapshot("agent-t1")}
        app._marks_view = agent_marks.MarksView(self.store)
        app._set_session_root_map(app._monitor.get_session_to_project_mapping())
        app._refresh_marks()

        app.calls: list[list[str]] = []
        app.notes: list[tuple[str, str]] = []
        app.later: list = []
        app._get_focused_pane_id = lambda: focused
        app.notify = lambda msg, **kw: app.notes.append(
            (msg, kw.get("severity", "information"))
        )
        app.call_later = lambda fn, *a: app.later.append(fn)
        app._refresh_data = lambda: None

        async def fake_cmd(args):
            app.calls.append(list(args))
            return reply

        app._run_marks_cmd = fake_cmd
        return app

    @staticmethod
    def run_toggle(app):
        """Drive the focus-resolved action.

        MonitorApp only since t1383: the minimonitor overrides
        `action_toggle_mark` to target the agent it follows, so driving it here
        would exercise a different resolution. Its version lives in
        `test_minimonitor_own_mark.py`.
        """
        asyncio.run(app.action_toggle_mark())

    @staticmethod
    def run_sink(app, snap):
        """Drive the shared write path with an explicit target.

        Everything below the target resolution — the argv shape, strict root
        resolution, and the four outcome branches — lives in
        `_cycle_mark_for`, which both apps reach. Asserting it here keeps the
        coverage genuinely shared instead of silently becoming
        monitor-only (t1383).
        """
        asyncio.run(app._cycle_mark_for(snap))


class ArgvContractTests(_ActionFixture):
    """The rendered command shape is the contract — assert it token by token,
    never by substring, so a quoting or ordering change cannot slip through."""

    def test_exact_argv_for_the_target_agent(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.app(cls, reply=(0, "MARKED:x|y"))
                self.run_sink(app, app._snapshots["%1"])
                self.assertEqual(len(app.calls), 1)
                self.assertEqual(
                    app.calls[0],
                    ["cycle", os.path.realpath(self.here), "agent-t1"],
                )

    def test_cross_session_card_resolves_its_OWN_root(self):
        """The bug this exists to catch: `_root_for_snap` would fall back to
        `self._project_root` and file the other repo's agent under this one."""
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                snaps = {"%9": snapshot("agent-far", session=OTHER_SESSION,
                                        pane_id="%9")}
                app = self.app(cls, focused="%9", snaps=snaps,
                               reply=(0, "MARKED:x|y"))
                self.run_sink(app, snaps["%9"])
                self.assertEqual(
                    app.calls[0],
                    ["cycle", os.path.realpath(self.there), "agent-far"],
                )
                self.assertNotEqual(app.calls[0][1], os.path.realpath(self.here))

    def test_root_is_canonicalized(self):
        link = self.tmp / "link_to_here"
        try:
            link.symlink_to(self.here)
        except (OSError, NotImplementedError):  # pragma: no cover
            self.skipTest("symlinks unavailable")
        app = self.app(MiniMonitorApp, mapping={SESSION: link},
                       reply=(0, "MARKED:x|y"))
        self.run_sink(app, app._snapshots["%1"])
        self.assertEqual(app.calls[0][1], os.path.realpath(self.here))


class FocusResolutionTests(_ActionFixture):
    """`action_toggle_mark`'s own resolution — the full monitor only.

    The minimonitor deliberately no longer consults focus (t1383); its
    resolution and *its* guards are pinned in `test_minimonitor_own_mark.py`.
    """

    def test_no_focused_card_is_a_silent_no_op(self):
        """Silent, not a warning: with a modal up this fires on every `space`,
        and a toast behind the dialog would be noise."""
        app = self.app(MonitorApp, focused=None)
        self.run_toggle(app)
        self.assertEqual(app.calls, [])
        self.assertEqual(app.notes, [])

    def test_focused_pane_absent_from_snapshots_is_a_no_op(self):
        app = self.app(MonitorApp, focused="%missing")
        self.run_toggle(app)
        self.assertEqual(app.calls, [])

    def test_focused_card_is_the_target(self):
        """Positive control: focus still selects the target in the monitor."""
        snaps = {"%1": snapshot("agent-t1"),
                 "%9": snapshot("agent-far", session=OTHER_SESSION, pane_id="%9")}
        app = self.app(MonitorApp, focused="%9", snaps=snaps,
                       reply=(0, "MARKED:x|y"))
        self.run_toggle(app)
        self.assertEqual(app.calls[0][2], "agent-far")


class GuardTests(_ActionFixture):
    def test_unresolvable_session_warns_and_never_invokes_the_writer(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.app(cls, mapping={})
                self.run_sink(app, app._snapshots["%1"])
                self.assertEqual(app.calls, [], "must not write under a guessed root")
                self.assertEqual(len(app.notes), 1)
                self.assertEqual(app.notes[0][1], "warning")
                self.assertIn("resolve", app.notes[0][0].lower())


class OutcomeTests(_ActionFixture):
    def test_marked_notifies_and_schedules_a_repaint(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.app(cls, reply=(0, "MARKED:/r|agent-t1"))
                self.run_sink(app, app._snapshots["%1"])
                self.assertEqual(app.notes[0][1], "information")
                self.assertIn("agent-t1", app.notes[0][0])
                self.assertEqual(len(app.later), 1, "must schedule a repaint")

    def test_unmarked_notifies_and_schedules_a_repaint(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.app(cls, reply=(0, "UNMARKED:/r|agent-t1"))
                self.run_sink(app, app._snapshots["%1"])
                self.assertIn("Unmarked", app.notes[0][0])
                self.assertEqual(len(app.later), 1)

    def test_parked_notifies_and_schedules_a_repaint(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.app(cls, reply=(0, "PARKED:/r|agent-t1"))
                self.run_sink(app, app._snapshots["%1"])
                self.assertEqual(app.notes[0][1], "information")
                self.assertIn("Parked", app.notes[0][0])
                self.assertIn("agent-t1", app.notes[0][0])
                self.assertEqual(len(app.later), 1)

    def test_parking_while_hidden_names_the_way_back(self):
        """With the filter on the row is about to vanish, and the only route to
        unparking it is `P` then `Space`. The toast is the one place the user is
        guaranteed to be looking when that happens (t1685). Full monitor only:
        see the minimonitor test below (t2418)."""
        app = self.app(MonitorApp, reply=(0, "PARKED:/r|agent-t1"))
        app._hide_inactive = True
        self.run_sink(app, app._snapshots["%1"])
        msg = app.notes[0][0]
        self.assertIn("P", msg)
        self.assertIn("Space", msg)
        self.assertIn("unpark", msg.lower())

    def test_minimonitor_park_toast_never_points_at_P(self):
        """The minimonitor has no `P` (t2418), and Space parks only the agent
        it follows, which stays in the docked panel under every filter — so
        its toast is the plain one even with the mixin's flag left set."""
        app = self.app(MiniMonitorApp, reply=(0, "PARKED:/r|agent-t1"))
        app._hide_inactive = True
        self.run_sink(app, app._snapshots["%1"])
        self.assertEqual(app.notes[0][0], "Parked agent-t1")

    def test_parking_while_shown_says_only_that(self):
        """Negative control for the test above: the longer message must be
        conditional on the filter, not always emitted."""
        app = self.app(MonitorApp, reply=(0, "PARKED:/r|agent-t1"))
        app._hide_inactive = False
        self.run_sink(app, app._snapshots["%1"])
        self.assertEqual(app.notes[0][0], "Parked agent-t1")

    def test_lock_busy_warns_and_changes_nothing(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.app(cls, reply=(3, "LOCK_BUSY"))
                self.run_sink(app, app._snapshots["%1"])
                self.assertEqual(app.notes[0][1], "warning")
                self.assertIn("busy", app.notes[0][0].lower())
                self.assertEqual(app.later, [], "must not repaint on a failed write")

    def test_error_reports_and_changes_nothing(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.app(cls, reply=(4, "ERROR:store is corrupt"))
                self.run_sink(app, app._snapshots["%1"])
                self.assertEqual(app.notes[0][1], "error")
                self.assertEqual(app.later, [])

    def test_unexpected_output_is_treated_as_a_failure(self):
        for cls in BOTH_APPS:
            with self.subTest(app=cls.__name__):
                app = self.app(cls, reply=(0, "surprise"))
                self.run_sink(app, app._snapshots["%1"])
                self.assertEqual(app.notes[0][1], "error")
                self.assertEqual(app.later, [])


class ObservationTests(_ActionFixture):
    """`_collect_marks_observation` is what makes the purge fail-closed.

    Its inputs come from DISCOVERY, never from the committed snapshots —
    `commit_snapshots` drops panes whose content capture failed, so a snapshot
    -derived agent set would read a transient capture failure as a departed
    agent and delete a live mark.
    """

    def test_enumerated_session_with_no_agents_is_sweepable_and_empty(self):
        """The case that must purge promptly: session up, every agent gone."""
        app = self.app(MiniMonitorApp, sessions={SESSION}, agents=())
        observed, sweepable, complete = app._collect_marks_observation()
        self.assertEqual(sweepable, {os.path.realpath(self.here)})
        self.assertEqual(observed, {os.path.realpath(self.here): set()})
        self.assertTrue(complete)

    def test_discovered_agents_are_recorded_per_root(self):
        app = self.app(
            MiniMonitorApp,
            sessions={SESSION, OTHER_SESSION},
            agents={(SESSION, "agent-a"), (SESSION, "agent-b"),
                    (OTHER_SESSION, "agent-c")},
        )
        observed, sweepable, complete = app._collect_marks_observation()
        self.assertEqual(
            observed[os.path.realpath(self.here)], {"agent-a", "agent-b"}
        )
        self.assertEqual(observed[os.path.realpath(self.there)], {"agent-c"})
        self.assertEqual(len(sweepable), 2)
        self.assertTrue(complete)

    def test_agent_whose_capture_failed_is_still_observed(self):
        """THE regression this rework exists for.

        `agent-flaky` produced no snapshot this tick because its content capture
        failed, but discovery still listed it. It must appear in `observed`, or
        its sibling would keep the root sweepable while it looked departed — and
        its live mark would be deleted.
        """
        app = self.app(
            MiniMonitorApp,
            sessions={SESSION},
            agents={(SESSION, "agent-ok"), (SESSION, "agent-flaky")},
            snaps={"%1": snapshot("agent-ok")},   # only one snapshot committed
        )
        observed, sweepable, _ = app._collect_marks_observation()
        self.assertEqual(
            observed[os.path.realpath(self.here)], {"agent-ok", "agent-flaky"},
            "an agent whose capture failed must not look departed",
        )
        self.assertEqual(sweepable, {os.path.realpath(self.here)})

    def test_unenumerated_session_is_not_sweepable(self):
        app = self.app(MiniMonitorApp, sessions=set(), agents=())
        observed, sweepable, complete = app._collect_marks_observation()
        self.assertEqual((observed, sweepable), ({}, set()))
        self.assertTrue(complete)

    def test_unattributable_agent_marks_the_tick_incomplete(self):
        app = self.app(
            MiniMonitorApp,
            sessions={SESSION},
            agents={(SESSION, "agent-a"), ("unmapped", "agent-lost")},
        )
        _, _, complete = app._collect_marks_observation()
        self.assertFalse(
            complete, "an unattributable agent must suppress the sweep"
        )

    def test_unattributable_SESSION_does_not_suppress_the_sweep(self):
        """An enumerated session with no project mapping carries no marks, so it
        is simply not sweepable — not a visibility gap."""
        app = self.app(
            MiniMonitorApp,
            sessions={SESSION, "unmapped"},
            agents={(SESSION, "agent-a")},
        )
        _, sweepable, complete = app._collect_marks_observation()
        self.assertTrue(complete)
        self.assertEqual(sweepable, {os.path.realpath(self.here)})

    def test_monitor_without_discovery_facts_fails_closed(self):
        """A monitor that cannot report discovery facts gives no basis for
        concluding anything departed."""
        app = self.app(MiniMonitorApp)
        app._monitor = type("Bare", (), {
            "get_session_to_project_mapping": lambda s: {}
        })()
        observed, sweepable, complete = app._collect_marks_observation()
        self.assertEqual((observed, sweepable), ({}, set()))
        self.assertFalse(complete)

    def test_observation_file_round_trips_through_the_reader(self):
        app = self.app(
            MiniMonitorApp, sessions={SESSION}, agents={(SESSION, "agent-a")}
        )
        observed, sweepable, complete = app._collect_marks_observation()
        path = app._write_observation_file(observed, sweepable, complete)
        self.addCleanup(lambda: os.path.exists(path) and os.unlink(path))
        r_observed, r_roots, r_complete = agent_marks._read_observed(path)
        self.assertEqual(r_observed, {k: v for k, v in observed.items() if v})
        self.assertEqual(r_roots, sweepable)
        self.assertEqual(r_complete, complete)


class PurgeSchedulingTests(_ActionFixture):
    """The purge is a step of the maintenance pass (t2443): when it runs, that
    it never stacks and that the observation file is consumed are pinned in
    `tests/test_maintenance_pass.py` / `tests/test_monitor_maintenance_driver.py`.
    Here: the app hands the pass the same observation the purge always got."""

    def test_the_app_hands_the_pass_its_marks_observation(self):
        app = self.app(MiniMonitorApp)
        observed, sweepable, complete = app._collect_marks_observation()
        got = app._maintenance_observation()
        self.assertEqual(got[:3], (observed, sweepable, complete))
        self.assertEqual(got[4], {str(self.here), str(self.there)})

    def test_no_marks_command_runs_on_a_tick_without_a_driver(self):
        """A host built by a test has no driver: maintenance starts nothing."""
        app = self.app(MiniMonitorApp)
        self.assertIsNone(app._maintenance_driver)
        asyncio.run(app._maybe_run_maintenance())
        self.assertEqual(app.calls, [])

    def test_the_observation_file_is_removed_by_whoever_reads_it(self):
        """The driver writes the file and the pass consumes it; a failed start
        removes it (`test_a_failed_spawn_removes_the_observation_file`)."""
        from monitor import maintenance
        app = self.app(MiniMonitorApp)
        observed, sweepable, complete, panes, _roots = app._maintenance_observation()
        path = maintenance.write_observation_file(observed, sweepable, complete, panes)
        self.addCleanup(lambda: os.path.exists(path) and os.unlink(path))
        self.assertTrue(os.path.exists(path))
        self.assertEqual(agent_marks._read_observed(path)[2], complete)


class MisMappedSessionMarksTests(_ActionFixture):
    """A session briefly mapped to the wrong root hides its marks, never purges
    them (t1922).

    Before t1922 one wandering pane could re-root a whole session. Marks are
    keyed by ``(canonical root, window)``, so while mis-mapped the session's
    starred / parked agents looked unmarked. The liveness purge only sweeps
    roots some enumerated session maps to, so the right root's marks must
    survive the mis-mapped tick and reappear once the mapping is corrected.
    """

    WINDOW = "agent-pick-1914"

    def test_marks_survive_a_mismapped_tick_and_reappear(self):
        mf = agent_marks.load_safe(self.store)
        agent_marks.cycle(mf, self.here, self.WINDOW)
        agent_marks.dump(mf, self.store)

        app = self.app(
            MiniMonitorApp, mapping={SESSION: self.here},
            snaps={"%1": snapshot(self.WINDOW)},
            sessions={SESSION}, agents={(SESSION, self.WINDOW)},
        )
        snap = app._snapshots["%1"]
        self.assertEqual(app._mark_kind(snap), agent_marks.KIND_PRIORITY)

        # A mis-mapped tick: the session's root now reads as `there`.
        app._set_session_root_map({SESSION: self.there})
        app._refresh_marks()
        self.assertEqual(app._mark_kind(snap), agent_marks.KIND_NONE,
                         "while mis-mapped the mark is hidden")
        observed, sweepable, complete = app._collect_marks_observation()
        self.assertNotIn(os.path.realpath(self.here), sweepable,
                         "the right root must not be sweepable while unmapped")
        mf = agent_marks.load(self.store)
        dropped = agent_marks.sweep_liveness(
            mf, observed, sweepable, complete=complete)
        self.assertEqual(dropped, [], "the mis-mapped tick must purge nothing")

        # Corrected mapping: the mark is found again.
        app._set_session_root_map({SESSION: self.here})
        app._refresh_marks()
        self.assertEqual(app._mark_kind(snap), agent_marks.KIND_PRIORITY)


if __name__ == "__main__":
    unittest.main(verbosity=1)
