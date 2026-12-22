"""Tests for the minimonitor `p` pick-a-task-by-number command (t1310).

`n` can only ever launch the followed pane's next *Ready sibling*, so acting on
the task numbers an agent reports at the end of a run meant detouring through
`ait board`. `p` prompts for a number, shows that task's details with an opt-in
"kill followed agent" checkbox, and launches through the same `_launch_pick`
that `n` uses.

Covers, in the order the flow runs:

- the binding, with `n` as a negative control, and the key-hints budget;
- the entry-level `Monitor not ready` guard — without it the user completes both
  dialogs and `_launch_pick`'s silent guard makes confirmation appear to do
  nothing;
- id normalization/validation *before* any lookup (the id is interpolated into
  a `Path.glob` pattern and passed to the pick command);
- eligibility warnings (`not Ready` / `blocked by`) and the `Launch anyway`
  relabel, with a Ready-and-unblocked negative control;
- `blocking_dependencies` against a REAL `TaskInfoCache` over real files,
  including the staleness regression and a `refresh=False` negative control;
- the session-scoped already-running scan (the cross-project false positive);
- checkbox → kill wiring, including the non-launch dismissals that must not
  kill;
- narrow rendering at 40 cols, asserted on composited screen text (a region-fit
  check passes on an ellipsised checkbox label) with a `.narrow`-removal
  negative control.

Reference: tests/test_minimonitor_own_task_info.py (app-stub style),
tests/test_agent_command_dialog_narrow.py (narrow render harness),
tests/test_concern_picker_modal.py (`_screen_text`).

Run: python3 tests/test_minimonitor_pick_by_number.py
  or: bash tests/run_all_python_tests.sh
"""
from __future__ import annotations

import asyncio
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

from textual.app import App, ComposeResult  # noqa: E402
from textual.widgets import Button, Checkbox, Input, Label  # noqa: E402

import agent_command_screen as acs  # noqa: E402
from monitor import minimonitor_app as mm  # noqa: E402
from monitor.monitor_core import (  # noqa: E402
    PaneCategory, TaskInfo, TaskInfoCache,
)
from monitor import monitor_shared as ms  # noqa: E402
import dep_resolution  # noqa: E402


def _blk(*ids, verdict=dep_resolution.BLOCKING):
    """DepVerdicts shaped exactly as `blocking_dependencies` really returns them.

    The dialog renders through `DepVerdict.display()`, so a fixture that passed
    bare id strings would exercise a shape production never produces (t1527).
    """
    return [dep_resolution.DepVerdict(raw=str(i), canonical=str(i),
                                      verdict=verdict) for i in ids]
from monitor.monitor_shared import (  # noqa: E402
    TaskNumberInputModal, TaskPickConfirmDialog, ColumnPickerModal, _ColumnRow,
    NewColumnTitleModal, _NewColumnRow,
)

_HINT_WIDTH_BUDGET = 38
_ROOT = Path("/proj/alpha")


def _task_info(task_id: str, status: str = "Ready", depends=None,
               plan_content: str | None = None) -> TaskInfo:
    return TaskInfo(
        task_id=task_id,
        task_file=f"aitasks/t{task_id}_x.md",
        title=f"task {task_id}",
        priority="medium",
        effort="low",
        issue_type="feature",
        status=status,
        body="body",
        plan_content=plan_content,
        depends=list(depends or []),
    )


def _snap(pane_id: str, window_index: str = "1", session: str = "s1",
          window_name: str | None = None, frozen: bool = False):
    record = "7f3a2c1d" if frozen else ""
    return SimpleNamespace(
        pane=SimpleNamespace(
            pane_id=pane_id,
            session_name=session,
            window_index=window_index,
            window_name=window_name or f"agent-pick-{window_index}",
            category=PaneCategory.AGENT,
            frozen_record=record,
            # The stand-in's pid for a frozen pane (t2528's drop target).
            pane_pid=4242,
        ),
        # Completed rather than defaulted (t1705_7): `_is_frozen` reads
        # `snap.frozen` strictly, so an incomplete double RAISES here — which is
        # how this module was found. A `getattr` default would also have masked
        # a real snapshot missing the field.
        frozen=frozen,
        frozen_record_id=record, frozen_sitrep="",
    )


class _FakeTaskCache:
    """Resolves ids from a dict; records lookups so tests can prove a rejected
    id never reached resolution."""

    def __init__(self, infos: dict[str, TaskInfo], pane_to_task=None) -> None:
        self._infos = infos
        self._pane_to_task = pane_to_task or {}
        self.lookups: list[str] = []
        self.invalidated: list[str] = []
        self.blocking: list = []   # DepVerdicts, per blocking_dependencies

    def get_task_id_for_pane(self, pane):
        return self._pane_to_task.get(pane.pane_id)

    def get_task_info(self, task_id, session_name=""):
        self.lookups.append(task_id)
        return self._infos.get(task_id)

    def invalidate(self, task_id, session_name=""):
        self.invalidated.append(task_id)

    def blocking_dependencies(self, info, session_name="", *, refresh=True):
        return list(self.blocking)


class _FakeMonitor:
    def __init__(self) -> None:
        self.killed: list[str] = []
        # Recorded so a test can prove `p` never dispatched a frozen
        # coordinator (`run-shell -b … restore`) — t2054.
        self.tmux_calls: list[list[str]] = []
        self.pane_option = {}
        self.option_reads: list[tuple[str, str]] = []
        #: Discovery-cache rows `get_pane` answers, per pane (t2065). Absent ⇒
        #: unknown to the cache, so no cached frozen record.
        self.cached: dict = {}
        #: What the smart kill reports (t2078). The default is a kill that
        #: succeeded.
        self.kill_ok = True
        #: Scripted `get_pane_window_name_sync` answers, per pane (t2426).
        self.window_names: dict = {}
        self.window_name_reads: list[str] = []
        #: Set by `_mk_app`, so the window-name read can default to the
        #: app's snapshot.
        self.app = None

    def get_session_to_project_mapping(self):
        return {"s1": _ROOT}

    def kill_agent_pane_smart(self, pane_id):
        self.killed.append(pane_id)
        return (self.kill_ok, False)

    def tmux_run(self, args, timeout=5.0):
        self.tmux_calls.append(list(args))
        return (0, "")

    #: What the kill-time live `@aitask_frozen` read answers, per pane
    #: (t2057). Absent ⇒ a VERIFIED unset option: a live agent. The real
    #: reader's contract is pinned separately, against both a scripted gateway
    #: (test_shadow_seam.py) and a private tmux server
    #: (test_monitor_pane_option_live.py) — this stub only scripts answers.
    pane_option: dict

    def get_pane_option_sync(self, pane_id, option, timeout=2.0):
        self.option_reads.append((pane_id, option))
        return self.pane_option.get(pane_id, (True, ""))

    def get_pane(self, pane_id):
        return self.cached.get(pane_id)

    def get_pane_window_name_sync(self, pane_id, timeout=2.0):
        """`n`'s kill-time identity read (t2426). Unless a test scripts
        `window_names`, tmux agrees with the app's snapshot of the pane."""
        self.window_name_reads.append(pane_id)
        if pane_id in self.window_names:
            return self.window_names[pane_id]
        snap = self.app._snapshots.get(pane_id) if self.app else None
        return (True, snap.pane.window_name) if snap else (False, "")


def _mk_app(infos, snapshots=(), pane_to_task=None, monitor=True):
    app = mm.MiniMonitorApp.__new__(mm.MiniMonitorApp)
    app._snapshots = {s.pane.pane_id: s for s in snapshots}
    app._task_cache = _FakeTaskCache(infos, pane_to_task)
    app._session = "s1"
    app._own_window_index = "1"
    # The followed agent is `%own`: identity is pane-id membership confirmed
    # this tick (t2227), not the window index above (kept for display only).
    app._own_window_pane_ids = frozenset({"%own"})
    app._own_identity_confirmed = True
    app._project_root = Path("/proj/fallback")
    app._focused_pane_id = None
    app._monitor = _FakeMonitor() if monitor else None
    if monitor:
        app._monitor.app = app
    # Publish this 'tick's' session→root map the way `_refresh_data` does
    # (t1598): `_root_for_snap` reads the published map instead of making a
    # sync tmux round-trip from the render path.
    if monitor:
        app._set_session_root_map(app._monitor.get_session_to_project_mapping())
    app.spy_notify = []
    app.spy_pushed = []
    app.spy_launch = []
    app.spy_notify_kwargs = []

    def _notify(msg, **kw):
        app.spy_notify.append((msg, kw.get("severity", "information")))
        app.spy_notify_kwargs.append(kw)

    app.notify = _notify
    app.push_screen = lambda screen, callback=None: app.spy_pushed.append(
        (screen, callback)
    )
    app.spy_drop = []

    def _launch_pick(tid, root, kill, *, drop_target=None):
        app.spy_launch.append((tid, root, kill))
        # Kept apart so the many 3-tuple assertions above stay exact (t2528).
        app.spy_drop.append(drop_target)

    app._launch_pick = _launch_pick

    # Board-column seam (t1377_2). `_run_board_column_cmd` is the injectable
    # subprocess boundary; `column_cmd_results` is a queue of (rc, out) pairs
    # consumed in call order, so a test can script `list-columns` then
    # `current-column` then `move` independently.
    app.spy_column_cmds = []
    app.column_cmd_results = []

    async def _fake_column_cmd(args):
        app.spy_column_cmds.append(list(args))
        if app.column_cmd_results:
            return app.column_cmd_results.pop(0)
        return (0, "")

    app._run_board_column_cmd = _fake_column_cmd

    # The app is built with `__new__`, so there is no Textual event loop to host
    # a worker. Drive the coroutine to completion instead — the calls are
    # sequential in this flow (the picker's callback is invoked by the test,
    # not from inside the first worker), so no `asyncio.run` ever nests.
    app.spy_workers = []

    def _run_worker(coro, **kwargs):
        app.spy_workers.append(kwargs.get("group"))
        return asyncio.run(coro)

    app.run_worker = _run_worker
    return app


def _enter(app, value):
    """Run the action, then feed `value` into the number modal's callback."""
    app.action_pick_task_by_number()
    if not app.spy_pushed:
        return None
    _screen, callback = app.spy_pushed[0]
    callback(value)
    if len(app.spy_pushed) < 2:
        return None
    return app.spy_pushed[1]


# -- Binding / hints ---------------------------------------------------------

class BindingTests(unittest.TestCase):
    def test_p_bound_to_pick_task_by_number(self):
        pairs = {(b.key, b.action) for b in mm.MiniMonitorApp.BINDINGS}
        self.assertIn(("p", "pick_task_by_number"), pairs)

    def test_n_binding_untouched(self):
        """Negative control: the sibling-pick shortcut keeps its own action."""
        pairs = {(b.key, b.action) for b in mm.MiniMonitorApp.BINDINGS}
        self.assertIn(("n", "pick_next_for_own"), pairs)

    def test_key_hints_advertise_p_within_budget(self):
        app = mm.MiniMonitorApp.__new__(mm.MiniMonitorApp)
        hints = None
        for widget in mm.MiniMonitorApp.compose(app):
            if getattr(widget, "id", None) == "mini-key-hints":
                hints = widget.render().plain
        self.assertIsNotNone(hints)
        self.assertIn("p:pick", hints)
        too_wide = [ln for ln in hints.split("\n") if len(ln) > _HINT_WIDTH_BUDGET]
        self.assertEqual(too_wide, [], f"hint lines exceed {_HINT_WIDTH_BUDGET} cols")


# -- Entry guard -------------------------------------------------------------

class MonitorReadyGuardTests(unittest.TestCase):
    def test_monitor_not_ready_warns_and_pushes_nothing(self):
        """Guarding only inside _launch_pick would let the user complete both
        dialogs and then silently do nothing."""
        app = _mk_app({"1310": _task_info("1310")}, monitor=False)
        app.action_pick_task_by_number()
        self.assertEqual(app.spy_pushed, [])
        self.assertEqual(app.spy_notify, [("Monitor not ready", "warning")])

    def test_with_monitor_the_input_modal_is_pushed(self):
        """Negative control for the guard above."""
        app = _mk_app({"1310": _task_info("1310")})
        app.action_pick_task_by_number()
        self.assertEqual(len(app.spy_pushed), 1)
        self.assertIsInstance(app.spy_pushed[0][0], TaskNumberInputModal)
        self.assertEqual(app.spy_notify, [])


# -- Validation --------------------------------------------------------------

class ValidationTests(unittest.TestCase):
    def _run(self, raw):
        app = _mk_app({"1310": _task_info("1310"), "1310_2": _task_info("1310_2")})
        pushed = _enter(app, raw)
        return app, pushed

    def test_accepted_forms_resolve(self):
        for raw, expected in [
            ("1310", "1310"),
            ("t1310", "1310"),
            ("  1310  ", "1310"),
            ("1310_2", "1310_2"),
        ]:
            with self.subTest(raw=raw):
                app, pushed = self._run(raw)
                self.assertIsNotNone(pushed, f"{raw!r} should have resolved")
                self.assertEqual(pushed[0]._info.task_id, expected)

    def test_rejected_forms_warn_without_touching_resolution(self):
        """Rejection must happen before `get_task_info`: the id is interpolated
        into a glob pattern and into the launched pick command."""
        for raw in ["", "   ", "abc", "12*", "1[0-9]", "13-10", "1;id", "1_2_3"]:
            with self.subTest(raw=raw):
                app, pushed = self._run(raw)
                self.assertIsNone(pushed, f"{raw!r} should not have resolved")
                self.assertEqual(app._task_cache.lookups, [])
                self.assertEqual(app.spy_launch, [])
                if raw.strip():
                    self.assertEqual(len(app.spy_notify), 1)
                    self.assertEqual(app.spy_notify[0][1], "warning")

    def test_unknown_task_warns_and_opens_no_confirm_dialog(self):
        app = _mk_app({"1310": _task_info("1310")})
        pushed = _enter(app, "9999")
        self.assertIsNone(pushed)
        self.assertEqual(app.spy_notify, [("Task t9999 not found", "warning")])

    def test_target_is_invalidated_before_resolution(self):
        app = _mk_app({"1310": _task_info("1310")})
        _enter(app, "1310")
        self.assertEqual(app._task_cache.invalidated, ["1310"])


# -- Eligibility -------------------------------------------------------------

class EligibilityTests(unittest.TestCase):
    def _dialog(self, status="Ready", blocking=()):
        app = _mk_app({"1310": _task_info("1310", status=status)})
        app._task_cache.blocking = list(blocking)
        pushed = _enter(app, "1310")
        self.assertIsNotNone(pushed)
        return pushed[0]

    def test_ready_and_unblocked_has_no_warning(self):
        """Negative control: proves the warnings below are conditional."""
        dialog = self._dialog()
        self.assertFalse(dialog.has_eligibility_warning)
        self.assertEqual(dialog._eligibility_lines(), [])

    def test_non_ready_status_warns(self):
        dialog = self._dialog(status="Done")
        self.assertTrue(dialog.has_eligibility_warning)
        self.assertIn("not Ready to pick", dialog._eligibility_lines()[0])

    def test_blocked_dependencies_warn(self):
        dialog = self._dialog(blocking=_blk("1200", "900"))
        self.assertTrue(dialog.has_eligibility_warning)
        self.assertIn("⛔ blocked by t1200 t900", dialog._eligibility_lines())

    def test_both_conditions_produce_both_lines(self):
        dialog = self._dialog(status="Postponed", blocking=_blk("1200"))
        self.assertEqual(len(dialog._eligibility_lines()), 2)


# -- blocking_dependencies (real cache, real files) --------------------------

def _write_task(tasks_dir: Path, task_id: str, status: str, depends=()) -> None:
    if "_" in task_id:
        parent, child = task_id.split("_", 1)
        d = tasks_dir / f"t{parent}"
        name = f"t{parent}_{child}_x.md"
    else:
        d = tasks_dir
        name = f"t{task_id}_x.md"
    d.mkdir(parents=True, exist_ok=True)
    dep_line = "[" + ", ".join(str(x) for x in depends) + "]"
    (d / name).write_text(
        f"---\nstatus: {status}\ndepends: {dep_line}\n---\n\n# task {task_id}\n",
        encoding="utf-8",
    )


def _ids(verdicts) -> list[str]:
    """Blocking dep ids from the DepVerdict list `blocking_dependencies` returns.

    The return became which-items rather than which-ids in t1527, because
    UNRESOLVABLE is a third outcome the pick dialog must render differently.
    Tests that only care about *which deps* block reduce through here; the ones
    that care about the verdict assert on it directly.
    """
    return [v.raw for v in verdicts]


class BlockingDependenciesTests(unittest.TestCase):
    """Exercises the real TaskInfoCache — a stub cannot show the staleness bug."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.tasks = self.root / "aitasks"
        self.tasks.mkdir(parents=True)
        self.cache = TaskInfoCache(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def _info(self, task_id):
        info = self.cache.get_task_info(task_id)
        self.assertIsNotNone(info, f"t{task_id} should resolve")
        return info

    def test_no_dependencies(self):
        _write_task(self.tasks, "1310", "Ready")
        self.assertEqual(_ids(self.cache.blocking_dependencies(self._info("1310"))), [])

    def test_done_dependency_is_not_blocking(self):
        _write_task(self.tasks, "1200", "Done")
        _write_task(self.tasks, "1310", "Ready", depends=[1200])
        self.assertEqual(_ids(self.cache.blocking_dependencies(self._info("1310"))), [])

    def test_ready_dependency_is_blocking(self):
        _write_task(self.tasks, "1200", "Ready")
        _write_task(self.tasks, "1310", "Ready", depends=[1200])
        [v] = self.cache.blocking_dependencies(self._info("1310"))
        self.assertEqual((v.raw, v.verdict), ("1200", dep_resolution.BLOCKING))

    def test_unresolvable_dependency_is_blocking(self):
        """Fail-closed: a dangling id must be visible, not silently satisfied.

        And *distinguishably* so (t1527): the verdict is UNRESOLVABLE, not plain
        BLOCKING, so the dialog can render it as the data error it is instead of
        as ordinary upstream work.
        """
        _write_task(self.tasks, "1310", "Ready", depends=[4242])
        [v] = self.cache.blocking_dependencies(self._info("1310"))
        self.assertEqual((v.raw, v.verdict), ("4242", dep_resolution.UNRESOLVABLE))
        self.assertEqual(v.display(prefix="t"), "t4242 (UNRESOLVED)")

    def test_depends_normalized_from_t_prefixed_entries(self):
        _write_task(self.tasks, "1200", "Done")
        _write_task(self.tasks, "1310", "Ready", depends=["t1200"])
        self.assertEqual(self._info("1310").depends, ["1200"])
        self.assertEqual(_ids(self.cache.blocking_dependencies(self._info("1310"))), [])

    def test_stale_cached_dependency_is_refreshed(self):
        """The regression: this cache is process-lifetime in the minimonitor, so
        a dependency completing while the TUI is open must not keep reporting
        the target as blocked."""
        _write_task(self.tasks, "1200", "Ready")
        _write_task(self.tasks, "1310", "Ready", depends=[1200])
        info = self._info("1310")
        self.assertEqual(_ids(self.cache.blocking_dependencies(info)), ["1200"])

        _write_task(self.tasks, "1200", "Done")  # sibling agent finished
        self.assertEqual(_ids(self.cache.blocking_dependencies(info)), [])

    def test_negative_control_refresh_forces_reresolve(self):
        """Proves the test above actually exercises the cache.

        Rewritten twice. For t1322: the cache became identity-keyed, so a
        dependency rewritten on disk is picked up even with ``refresh=False`` —
        the old mechanism (rewrite the file, assert the stale answer persists) no
        longer discriminates. For t1527: the dependency verdict no longer goes
        through ``TaskInfoCache._resolve`` at all, so counting *that* would now
        count zero either way and pass vacuously. The instrument is the shared
        resolver's own file read.

        The distinction ``refresh`` still makes is whether the cached answers are
        force-dropped and a new gate-evaluator cycle begins, so measure that over
        an **unchanged** file: ``refresh=False`` reuses the cycle (no re-read),
        ``refresh=True`` re-reads. Equal counts would mean nothing was cached.
        """
        _write_task(self.tasks, "1200", "Ready")
        _write_task(self.tasks, "1310", "Ready", depends=[1200])
        info = self._info("1310")

        reads = {"n": 0}
        orig = dep_resolution.LocalDepResolver._read_facts

        def counting(inner_self, *a, **k):
            reads["n"] += 1
            return orig(inner_self, *a, **k)

        dep_resolution.LocalDepResolver._read_facts = counting
        self.addCleanup(setattr, dep_resolution.LocalDepResolver,
                        "_read_facts", orig)

        # Populate the dependency's entry.
        self.assertEqual(_ids(self.cache.blocking_dependencies(info)), ["1200"])
        after_first = reads["n"]
        self.assertGreater(after_first, 0, "resolver was never exercised")

        # Unchanged file + refresh=False => served from cache, no re-read.
        self.assertEqual(
            _ids(self.cache.blocking_dependencies(info, refresh=False)), ["1200"]
        )
        self.assertEqual(reads["n"], after_first)

        # refresh=True => cycle restarts, so a re-read happens.
        self.assertEqual(_ids(self.cache.blocking_dependencies(info)), ["1200"])
        self.assertGreater(reads["n"], after_first)


class TaskInfoDefaultTests(unittest.TestCase):
    def test_depends_defaults_to_empty(self):
        """The keyword set used by the pre-existing test stubs must still
        construct a TaskInfo."""
        info = TaskInfo(
            task_id="1", task_file="f", title="t", priority="p", effort="e",
            issue_type="bug", status="Implementing", body="b", plan_content=None,
        )
        self.assertEqual(info.depends, [])


# -- Already-running scan ----------------------------------------------------

class AlreadyRunningScanTests(unittest.TestCase):
    def test_warns_for_agent_in_the_same_session(self):
        running = _snap("%run", window_index="3", session="s1",
                        window_name="agent-pick-1310")
        app = _mk_app({"1310": _task_info("1310")}, snapshots=[running],
                      pane_to_task={"%run": "1310"})
        pushed = _enter(app, "1310")
        self.assertIsNotNone(pushed)
        self.assertIn("already running", pushed[0]._already_running)
        self.assertIn("window 3:agent-pick-1310", pushed[0]._already_running)

    def test_ignores_same_id_in_another_session(self):
        """The cross-project false positive: task ids come from the window name
        alone, so t1310 in another project would otherwise match."""
        other = _snap("%other", window_index="3", session="s2",
                      window_name="agent-pick-1310")
        app = _mk_app({"1310": _task_info("1310")}, snapshots=[other],
                      pane_to_task={"%other": "1310"})
        pushed = _enter(app, "1310")
        self.assertIsNotNone(pushed)
        self.assertIsNone(pushed[0]._already_running)

    def test_ignores_non_agent_panes(self):
        helper = _snap("%tui", window_index="3", session="s1",
                       window_name="agent-pick-1310")
        helper.pane.category = PaneCategory.TUI
        app = _mk_app({"1310": _task_info("1310")}, snapshots=[helper],
                      pane_to_task={"%tui": "1310"})
        pushed = _enter(app, "1310")
        self.assertIsNone(pushed[0]._already_running)

    def test_frozen_agent_is_not_already_running_but_gets_its_own_note(self):
        """t2057: a frozen stand-in keeps `category == AGENT` but runs
        nothing. The `_snap` repro: follow a frozen t77, `p`, enter 77."""
        own = _snap("%own", window_index="1", session="s1",
                    window_name="agent-pick-77", frozen=True)
        app = _mk_app({"77": _task_info("77")}, snapshots=[own],
                      pane_to_task={"%own": "77"})
        pushed = _enter(app, "77")
        line = pushed[0]._already_running
        self.assertNotIn("already running", line)
        self.assertIn("t77 frozen", line)
        self.assertIn("window 1:agent-pick-77", line)
        self.assertIn("restore/re-pick", line)

    def test_live_agent_of_the_same_task_still_warns(self):
        """The control for the test above: same task, same window, live."""
        own = _snap("%own", window_index="1", session="s1",
                    window_name="agent-pick-77")
        app = _mk_app({"77": _task_info("77")}, snapshots=[own],
                      pane_to_task={"%own": "77"})
        pushed = _enter(app, "77")
        self.assertIn("already running", pushed[0]._already_running)
        self.assertIn("window 1:agent-pick-77", pushed[0]._already_running)

    def test_live_match_outranks_a_frozen_one(self):
        """Frozen pane listed FIRST, so a scan that returned on the first
        match would surface the weaker note."""
        frozen = _snap("%frz", window_index="2", session="s1",
                       window_name="agent-pick-77", frozen=True)
        live = _snap("%run", window_index="3", session="s1",
                     window_name="agent-pick-77")
        app = _mk_app({"77": _task_info("77")}, snapshots=[frozen, live],
                      pane_to_task={"%frz": "77", "%run": "77"})
        pushed = _enter(app, "77")
        self.assertIn("already running", pushed[0]._already_running)
        self.assertIn("window 3:agent-pick-77", pushed[0]._already_running)

    def test_frozen_agent_in_another_session_is_ignored(self):
        other = _snap("%frz", window_index="2", session="s2",
                      window_name="agent-pick-77", frozen=True)
        app = _mk_app({"77": _task_info("77")}, snapshots=[other],
                      pane_to_task={"%frz": "77"})
        pushed = _enter(app, "77")
        self.assertIsNone(pushed[0]._already_running)


# -- Confirm → launch --------------------------------------------------------

class ConfirmAndLaunchTests(unittest.TestCase):
    def _app_with_followed(self, target_status="Ready"):
        own = _snap("%own", window_index="1", session="s1",
                    window_name="agent-pick-77")
        app = _mk_app(
            {"1310": _task_info("1310", status=target_status),
             "77": _task_info("77", status="Done")},
            snapshots=[own],
            pane_to_task={"%own": "77"},
        )
        return app

    def test_ok_unchecked_does_not_kill_even_when_followed_task_is_done(self):
        """The checkbox decides, not n's task-status heuristic."""
        app = self._app_with_followed()
        _screen, callback = _enter(app, "1310")
        callback(("pick", False))
        self.assertEqual(app.spy_launch, [("1310", _ROOT, None)])

    def test_ok_checked_kills_the_followed_pane(self):
        app = self._app_with_followed()
        _screen, callback = _enter(app, "1310")
        callback(("pick", True))
        self.assertEqual(app.spy_launch, [("1310", _ROOT, "%own")])

    def test_cancel_launches_nothing(self):
        app = self._app_with_followed()
        _screen, callback = _enter(app, "1310")
        callback(None)
        self.assertEqual(app.spy_launch, [])

    def test_checkbox_omitted_when_no_followed_agent(self):
        app = _mk_app({"1310": _task_info("1310")})
        screen, callback = _enter(app, "1310")
        self.assertIsNone(screen._kill_target_label)
        callback(("pick", True))
        self.assertEqual(app.spy_launch, [("1310", app._project_root, None)])

    def test_followed_agent_gone_before_confirm_launches_without_kill(self):
        app = self._app_with_followed()
        _screen, callback = _enter(app, "1310")
        app._snapshots.clear()  # agent exited while the dialog was open
        callback(("pick", True))
        self.assertEqual(app.spy_launch, [("1310", _ROOT, None)])
        self.assertEqual(
            app.spy_notify,
            [("Followed agent no longer exists — launching without kill",
              "warning")],
        )

    def test_kill_label_names_the_followed_task_and_window(self):
        app = self._app_with_followed()
        screen, _cb = _enter(app, "1310")
        self.assertEqual(screen._kill_target_label, "t77 · Done · agent-pick-77")

    def test_followed_task_status_is_refreshed_before_being_shown(self):
        """The label is what the user reads before arming the kill; a stale
        `Done` would encourage killing an agent that is still working."""
        app = self._app_with_followed()
        _enter(app, "1310")
        self.assertIn("77", app._task_cache.invalidated)

    def _app_with_frozen_followed(self):
        own = _snap("%own", window_index="1", session="s1",
                    window_name="agent-pick-77", frozen=True)
        app = _mk_app(
            {"1310": _task_info("1310"), "77": _task_info("77", status="Done")},
            snapshots=[own],
            pane_to_task={"%own": "77"},
        )
        # The pre-t2054 branch polled the store after dispatching; stub it so
        # a regression fails on the assertions below, not on a missing timer.
        app._poll_frozen_outcome = lambda *a, **k: None
        return app

    def test_frozen_followed_agent_still_gets_the_number_prompt(self):
        """t2054: `p` is pick-by-number on a frozen agent too — it never
        re-picks the frozen task in its place."""
        app = self._app_with_frozen_followed()
        app.action_pick_task_by_number()
        self.assertEqual(len(app.spy_pushed), 1, app.spy_pushed)
        self.assertIsInstance(app.spy_pushed[0][0], TaskNumberInputModal)
        self.assertEqual(app._monitor.tmux_calls, [])

    def test_frozen_followed_agent_is_offered_no_kill(self):
        """The stand-in is retired by `k` (leased drop); the checkbox would
        route it through `kill_agent_pane_smart`'s unleased frozen path."""
        app = self._app_with_frozen_followed()
        screen, callback = _enter(app, "1310")
        self.assertIsInstance(screen, TaskPickConfirmDialog)
        self.assertIsNone(screen._kill_target_label)
        # Even a payload claiming a kill reaches no kill target.
        callback(("pick", True))
        self.assertEqual(app.spy_launch, [("1310", _ROOT, None)])
        self.assertEqual(app._monitor.killed, [])
        self.assertEqual(app._monitor.tmux_calls, [])

    def test_unresolvable_followed_task_reports_unknown_status(self):
        own = _snap("%own", window_index="1", session="s1",
                    window_name="agent-pick-77")
        app = _mk_app({"1310": _task_info("1310")}, snapshots=[own],
                      pane_to_task={"%own": "77"})  # t77 not in the infos dict
        screen, _cb = _enter(app, "1310")
        self.assertEqual(screen._kill_target_label, "t77 · unknown · agent-pick-77")


class OwnKillConfirmRecheckTests(unittest.TestCase):
    """`k` on the followed agent re-checks frozen state when the confirm
    dialog closes, not only when it opened (t2065).

    Drives the REAL `action_kill_own_agent` → dialog callback →
    `_on_own_kill_confirmed` → `_kill_target_state`; only the dialog class is
    stubbed.
    """

    _FROZEN = ("agent-pick-77 is frozen — not killed; press k again to drop "
               "it", "warning")

    def setUp(self):
        stub = patch.object(mm, "KillConfirmDialog",
                            lambda snap, info, show_preview=True: "dialog")
        stub.start()
        self.addCleanup(stub.stop)

    def _open(self):
        own = _snap("%own", window_index="1", session="s1",
                    window_name="agent-pick-77")
        app = _mk_app({"77": _task_info("77")}, snapshots=[own],
                      pane_to_task={"%own": "77"})
        app.call_later = lambda fn, *a: None
        app._refresh_data = lambda: None
        app.action_kill_own_agent()
        (screen, callback), = app.spy_pushed
        self.assertEqual(screen, "dialog")
        return app, callback

    def test_live_control_is_killed(self):
        app, callback = self._open()
        callback(True)
        self.assertEqual(app._monitor.killed, ["%own"])
        self.assertEqual(app._monitor.option_reads,
                         [("%own", "@aitask_frozen")])

    def test_frozen_meanwhile_snapshot_is_not_killed(self):
        app, callback = self._open()
        app._snapshots["%own"].frozen = True
        callback(True)
        self.assertEqual(app._monitor.killed, [])
        self.assertIn(self._FROZEN, app.spy_notify)

    def test_frozen_meanwhile_on_the_live_read_is_not_killed(self):
        app, callback = self._open()
        app._monitor.pane_option["%own"] = (True, "7f3a2c1d")
        callback(True)
        self.assertEqual(app._monitor.killed, [])
        self.assertIn(self._FROZEN, app.spy_notify)

    def test_cached_record_with_a_cleared_live_stamp_is_not_killed(self):
        app, callback = self._open()
        app._monitor.cached["%own"] = SimpleNamespace(frozen_record="7f3a2c1d")
        callback(True)
        self.assertEqual(app._monitor.killed, [])
        self.assertIn(self._FROZEN, app.spy_notify)

    def test_unverified_read_fails_closed(self):
        app, callback = self._open()
        app._monitor.pane_option["%own"] = (False, "")
        callback(True)
        self.assertEqual(app._monitor.killed, [])
        self.assertIn(("Could not confirm agent-pick-77 is still live — not "
                       "killed", "warning"), app.spy_notify)


class KillTimeFrozenRecheckTests(unittest.TestCase):
    """The outgoing agent is re-checked at KILL time, not when the dialogs
    opened (t2059), on both routes into `_launch_pick` — `p` and `n` (t2058).

    Drives the REAL `_launch_pick` and `_kill_target_state`; only the dialog
    construction, `launch_in_tmux` and the companion spawn are faked.
    """

    def _app(self, followed_status="Done", frozen=False):
        own = _snap("%own", window_index="1", session="s1",
                    window_name="agent-pick-77", frozen=frozen)
        app = _mk_app(
            {"1310": _task_info("1310"),
             "77": _task_info("77", status=followed_status)},
            snapshots=[own], pane_to_task={"%own": "77"},
        )
        del app._launch_pick  # the real implementation, not the spy
        app.call_later = lambda fn, *a: None
        app._refresh_data = lambda: None
        self.launched: list[str] = []
        return app

    def _patched(self):
        class _FakeScreen:
            def __init__(self, *a, **k):
                self.full_command = a[1]

        def _launch(command, config):
            self.launched.append(command)
            return (1234, None)

        stack = [
            patch.object(acs, "pick_launch_argv",
                         lambda root, task_id, agent_string=None: (
                             "cmd --go", f"agent-pick-{task_id}")),
            patch.object(acs, "resolve_agent_string",
                         return_value="claudecode/x"),
            patch.object(acs, "resolve_skill_profile", return_value="fast"),
            patch.object(acs, "AgentCommandScreen", _FakeScreen),
            patch.object(mm, "launch_in_tmux", _launch),
            patch.object(mm, "maybe_spawn_minimonitor", lambda s, w: None),
        ]
        for p in stack:
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def _cfg():
        return mm.TmuxLaunchConfig(session="s1", window="agent-pick-1310",
                                   new_session=False, new_window=True)

    def _p_with_kill_ticked(self, app, between=lambda app: None):
        """`p` → 1310 → tick kill → OK; `between` runs after the confirm
        dialog closed and before the launch dialog returns."""
        self._patched()
        _screen, confirm = _enter(app, "1310")
        confirm(("pick", True))
        launch_screen, on_result = app.spy_pushed[-1]
        between(app)
        on_result(self._cfg())

    # -- t2059: the race on `p` ------------------------------------------

    def test_live_followed_agent_with_kill_ticked_is_killed(self):
        """Control: stays live → still killed, after the launch."""
        app = self._app()
        app._focused_pane_id = "%own"
        self._p_with_kill_ticked(app)
        self.assertEqual(self.launched, ["cmd --go"])
        self.assertEqual(app._monitor.killed, ["%own"])
        self.assertEqual(app._monitor.option_reads,
                         [("%own", "@aitask_frozen")])
        self.assertIsNone(app._focused_pane_id)

    def test_p_kill_is_the_ticked_box_not_ns_task_recheck(self):
        """`p` passes no close check (t2426): the box the user ticked decides,
        so a window tmux now names another task is still killed, and the
        window name is never read."""
        app = self._app(followed_status="Implementing")
        app._monitor.window_names["%own"] = (True, "agent-pick-9")
        self._p_with_kill_ticked(app)
        self.assertEqual(app._monitor.killed, ["%own"])
        self.assertEqual(app._monitor.window_name_reads, [])

    # -- t2078: a kill that fails ------------------------------------------

    def _assert_failed_kill_reported(self, app):
        self.assertEqual(self.launched, ["cmd --go"])
        self.assertEqual(app._monitor.killed, ["%own"])
        failed = [i for i, n in enumerate(app.spy_notify)
                  if n == ("Failed to kill agent-pick-77", "error")]
        self.assertEqual(len(failed), 1, app.spy_notify)
        self.assertIs(app.spy_notify_kwargs[failed[0]].get("markup"), False)
        self.assertEqual(app._focused_pane_id, "%own")

    def test_failed_kill_after_launch_is_reported_and_keeps_focus(self):
        app = self._app()
        app._focused_pane_id = "%own"
        app._monitor.kill_ok = False
        self._p_with_kill_ticked(app)
        self._assert_failed_kill_reported(app)

    def test_n_failed_kill_is_reported_and_keeps_focus(self):
        app = self._app(followed_status="Done")
        app._focused_pane_id = "%own"
        app._monitor.kill_ok = False
        self._n(app)
        self._assert_failed_kill_reported(app)

    def test_frozen_meanwhile_snapshot_is_not_killed(self):
        app = self._app()

        def freeze(app):
            app._snapshots["%own"].frozen = True
            app._snapshots["%own"].frozen_record_id = "7f3a2c1d"

        self._p_with_kill_ticked(app, between=freeze)
        self.assertEqual(self.launched, ["cmd --go"])
        self.assertEqual(app._monitor.killed, [])
        self.assertIn(("Followed agent is frozen — launched without kill; "
                       "drop it with k", "warning"), app.spy_notify)

    def test_frozen_meanwhile_on_the_live_read_is_not_killed(self):
        """The snapshot is a tick stale: it still says live, the pane option
        already carries the record id."""
        app = self._app()

        def freeze_on_server(app):
            app._monitor.pane_option["%own"] = (True, "7f3a2c1d")

        self._p_with_kill_ticked(app, between=freeze_on_server)
        self.assertEqual(app._monitor.killed, [])
        self.assertIn(("Followed agent is frozen — launched without kill; "
                       "drop it with k", "warning"), app.spy_notify)

    def test_unverified_read_fails_closed(self):
        app = self._app()

        def unreadable(app):
            app._monitor.pane_option["%own"] = (False, "")

        self._p_with_kill_ticked(app, between=unreadable)
        self.assertEqual(self.launched, ["cmd --go"])
        self.assertEqual(app._monitor.killed, [])
        self.assertIn(("Could not confirm the followed agent is still live — "
                       "launched without kill", "warning"), app.spy_notify)

    # -- t2058: `n` on a frozen followed agent -----------------------------

    def _n(self, app):
        self._patched()
        app._launch_pick_for_own("1310", "%own", "77", "s1")
        _screen, on_result = app.spy_pushed[-1]
        on_result(self._cfg())

    def test_n_on_frozen_done_followed_agent_launches_without_kill(self):
        """The typical "froze it once it finished" case: a Done task, so
        `should_kill` is True — yet the stand-in must survive."""
        app = self._app(followed_status="Done", frozen=True)
        self._n(app)
        self.assertEqual(self.launched, ["cmd --go"])
        self.assertEqual(app._monitor.killed, [])
        self.assertIn(("Followed agent is frozen — launched without kill; "
                       "drop it with k", "warning"), app.spy_notify)

    def test_n_on_live_done_followed_agent_still_kills(self):
        app = self._app(followed_status="Done", frozen=False)
        self._n(app)
        self.assertEqual(self.launched, ["cmd --go"])
        self.assertEqual(app._monitor.killed, ["%own"])


class SharedLaunchImplementationTests(unittest.TestCase):
    """`p` must not grow its own copy of the launch path.

    Asserted behaviourally — drive both keys at the same target and compare the
    resulting `AgentCommandScreen` construction. An earlier version of this test
    scanned the module source with `inspect.getsource` and counting; that is
    brittle (it silently reads the wrong slice if the file changes after import)
    and it proves a textual property rather than the one that matters.
    """

    def _capture_launch_args(self, drive):
        constructed: list[tuple] = []

        class _FakeScreen:
            def __init__(self, *a, **k):
                constructed.append((a, k))
                self.full_command = a[1]

        own = _snap("%own", window_index="1", session="s1",
                    window_name="agent-pick-77")
        app = _mk_app(
            {"1310": _task_info("1310"), "77": _task_info("77", status="Done")},
            snapshots=[own], pane_to_task={"%own": "77"},
        )
        del app._launch_pick  # exercise the real implementation, not the spy
        # Construction seams live in `agent_command_screen` since t1946 (shared
        # `build_pick_screen`).
        # Seam re-pointed in t1705_5 (see the note in
        # test_minimonitor_pick_next_characterization.py): the pick argv and
        # window name come from the shared `pick_launch_argv`. The stub computes
        # the real window-name convention so assertions on it keep their teeth.
        with patch.object(acs, "pick_launch_argv",
                          lambda root, task_id, agent_string=None: (
                              "cmd --go", f"agent-pick-{task_id}")), \
             patch.object(acs, "resolve_agent_string", return_value="claudecode/x"), \
             patch.object(acs, "resolve_skill_profile", return_value="fast"), \
             patch.object(acs, "AgentCommandScreen", _FakeScreen):
            drive(app)
        self.assertEqual(len(constructed), 1)
        return constructed[0]

    def test_n_and_p_build_the_same_launch_dialog(self):
        def drive_n(app):
            app._launch_pick_for_own("1310", "%own", "77", "s1")

        def drive_p(app):
            _screen, callback = _enter(app, "1310")
            callback(("pick", False))

        self.assertEqual(
            self._capture_launch_args(drive_n),
            self._capture_launch_args(drive_p),
        )

    def test_launch_dialog_args_are_the_expected_ones(self):
        """Pins what that shared construction actually is, so the equality
        above cannot be satisfied by two identically-wrong paths."""
        args, kwargs = self._capture_launch_args(
            lambda app: app._launch_pick_for_own("1310", "%own", "77", "s1")
        )
        self.assertEqual(
            args, ("Pick Task t1310", "cmd --go", "/aitask-pick 1310")
        )
        self.assertEqual(kwargs["default_window_name"], "agent-pick-1310")
        self.assertEqual(kwargs["operation_args"], ["1310"])
        self.assertEqual(kwargs["project_root"], _ROOT)
        self.assertTrue(kwargs["narrow"])


# -- Narrow rendering --------------------------------------------------------

def _screen_text(app: App) -> str:
    """The COMPOSITED screen — a widget's render string would not reveal that
    Rich ellipsised the checkbox label on the way to the terminal."""
    return "\n".join(strip.text for strip in app.screen._compositor.render_strips())


def _flat(app: App) -> str:
    """`_screen_text` with the dialog's box-drawing chrome dropped and runs of
    whitespace collapsed, so an assertion is not defeated by a phrase wrapping
    across two 40-column lines (the borders would otherwise land mid-phrase).
    """
    text = "".join(
        " " if "▀" <= ch <= "▟" else ch for ch in _screen_text(app)
    )
    return " ".join(text.split())


class _ConfirmHost(App):
    def __init__(self, narrow: bool, status: str = "Done",
                 blocking=None, already_running: str | None = None,
                 plan_content: str | None = None) -> None:
        super().__init__()
        self._narrow = narrow
        self._status = status
        # `None` means the default one-blocker fixture; `()` means none.
        self._blocking = _blk("1200") if blocking is None else list(blocking)
        self._already_running = already_running
        # Defaults to None so every pre-existing test renders the short footer
        # unchanged; the t1563 guard is the only caller that sets it.
        self._plan_content = plan_content

    def compose(self) -> ComposeResult:
        yield Label("host")

    def on_mount(self) -> None:
        self.push_screen(
            TaskPickConfirmDialog(
                _task_info("1310", status=self._status,
                           plan_content=self._plan_content),
                kill_target_label="t77 · Done · agent-pick-77",
                already_running=self._already_running,
                blocking=self._blocking,
                narrow=self._narrow,
            )
        )


class _InputHost(App):
    def __init__(self, narrow: bool) -> None:
        super().__init__()
        self._narrow = narrow

    def compose(self) -> ComposeResult:
        yield Label("host")

    def on_mount(self) -> None:
        self.push_screen(TaskNumberInputModal(narrow=self._narrow))


def _drop_narrow_rules(css: str) -> str:
    """Remove whole `.narrow` rule blocks, leaving valid CSS behind.

    Dropping only the lines that mention `narrow` would orphan the declaration
    bodies and make Textual raise a TokenError — which would satisfy a naive
    `assertRaises` without ever proving anything about the layout.
    """
    out: list[str] = []
    skipping = False
    for line in css.splitlines():
        if skipping:
            if line.strip().endswith("}"):
                skipping = False
            continue
        if "narrow" in line:
            if not line.strip().endswith("}"):
                skipping = True
            continue
        out.append(line)
    return "\n".join(out)


def _assert_controls_inside(testcase, app, dialog_id):
    """Every control fits the dialog on BOTH axes.

    Checking only x is not enough: the minimonitor pane is as short as the tmux
    window, and a flow-laid confirm row overflows *downward* at ~20 rows — the
    buttons then sit below the dialog and never reach the screen at all.
    """
    dialog = app.screen.query_one(dialog_id)
    left, right = dialog.region.x, dialog.region.x + dialog.region.width
    top, bottom = dialog.region.y, dialog.region.y + dialog.region.height
    controls = [
        w for w in app.screen.query("Button, Checkbox, Input")
        if isinstance(w, (Button, Checkbox, Input))
    ]
    testcase.assertGreater(len(controls), 0)
    for widget in controls:
        if widget.region.width == 0 and widget.region.height == 0:
            continue
        testcase.assertGreaterEqual(
            widget.region.x, left,
            f"{widget!r} left {widget.region.x} < dialog left {left}")
        testcase.assertLessEqual(
            widget.region.x + widget.region.width, right,
            f"{widget!r} right overflows dialog right {right}")
        testcase.assertGreaterEqual(
            widget.region.y, top,
            f"{widget!r} top {widget.region.y} above dialog top {top}")
        testcase.assertLessEqual(
            widget.region.y + widget.region.height, bottom,
            f"{widget!r} bottom {widget.region.y + widget.region.height} "
            f"overflows dialog bottom {bottom}")


class NarrowRenderTests(unittest.TestCase):
    def _run(self, coro):
        return asyncio.run(coro)

    def test_narrow_class_applied_to_both_dialogs(self):
        async def runner():
            for host, cls in ((_ConfirmHost(True), TaskPickConfirmDialog),
                              (_InputHost(True), TaskNumberInputModal)):
                async with host.run_test(size=(40, 50)) as pilot:
                    await pilot.pause()
                    await pilot.pause()
                    self.assertIsInstance(host.screen, cls)
                    self.assertIn("narrow", host.screen.classes)
        self._run(runner())

    def test_confirm_controls_fit_at_40_cols(self):
        """40x16 is included on purpose: the minimonitor pane is only as tall as
        the tmux window, which on a laptop is routinely under 25 rows."""
        async def runner():
            for size in ((40, 50), (40, 20), (40, 16)):
                app = _ConfirmHost(narrow=True)
                async with app.run_test(size=size) as pilot:
                    await pilot.pause()
                    await pilot.pause()
                    _assert_controls_inside(self, app, "#task-detail-dialog")
        self._run(runner())

    def test_confirm_labels_visible_on_a_short_pane(self):
        """Region containment alone would not notice a control rendered
        off-screen; assert the composited text at the tightest size too."""
        async def runner():
            app = _ConfirmHost(narrow=True)
            async with app.run_test(size=(40, 20)) as pilot:
                await pilot.pause()
                await pilot.pause()
                text = _screen_text(app)
                for label in ("kill followed agent", "Launch anyway", "Cancel"):
                    self.assertIn(label, text)
        self._run(runner())

    def test_input_controls_fit_at_40_cols(self):
        async def runner():
            app = _InputHost(narrow=True)
            async with app.run_test(size=(40, 20)) as pilot:
                await pilot.pause()
                await pilot.pause()
                _assert_controls_inside(self, app, "#task-num-dialog")
        self._run(runner())

    def test_checkbox_and_button_labels_are_not_ellipsised(self):
        """The assertion a region-fit check cannot make: `ToggleButton` is
        `text-overflow: ellipsis`, so a clipped label still sits *inside* the
        dialog."""
        async def runner():
            app = _ConfirmHost(narrow=True)
            async with app.run_test(size=(40, 50)) as pilot:
                await pilot.pause()
                await pilot.pause()
                text = _screen_text(app)
                self.assertIn("kill followed agent", text)
                self.assertIn("Launch anyway", text)
                self.assertIn("Cancel", text)
                self.assertNotIn("…", text)
        self._run(runner())

    def test_warnings_reach_the_screen(self):
        """Each warning Static is its own widget — asserting one renders says
        nothing about the others."""
        async def runner():
            app = _ConfirmHost(
                narrow=True, status="Done", blocking=_blk("1200"),
                already_running="⚠ t1310 is already running in this session, "
                                "window 3:agent-pick-1310",
            )
            async with app.run_test(size=(40, 50)) as pilot:
                await pilot.pause()
                await pilot.pause()
                text = _flat(app)
                self.assertIn("not Ready to pick", text)
                self.assertIn("blocked by t1200", text)
                self.assertIn("already running", text)
                self.assertIn("t77", text)  # kill-target detail line
        self._run(runner())

    def test_frozen_note_stays_readable_on_a_short_pane(self):
        """t2057: the docked area does not scroll, so a note that wraps to more
        lines than the live one pushes its own first lines off the top at
        40x20 — hiding the word "frozen". Rendered from the REAL scan, not a
        copied literal, so a later rewording is held to the same budget."""
        frozen = _snap("%frz", window_index="1", session="s1",
                       window_name="agent-pick-1310", frozen=True)
        scan = _mk_app({}, snapshots=[frozen], pane_to_task={"%frz": "1310"})
        note = scan._find_running_agent_line("1310", "s1")

        async def flat_at(already_running):
            app = _ConfirmHost(narrow=True, status="Ready", blocking=(),
                               already_running=already_running)
            async with app.run_test(size=(40, 20)) as pilot:
                await pilot.pause()
                await pilot.pause()
                return _flat(app)

        async def runner():
            text = await flat_at(note)
            for needle in ("t1310 frozen", "1:agent-pick-1310",
                           "restore/re-pick", "kill followed agent", "OK",
                           "Cancel"):
                self.assertIn(needle, text)
            # The first, longer wording overflowed the DOCK upward at 40x20
            # (t2057). Since t2528 the narrow dialog keeps every decision line
            # at the top of the body scroll, outside the dock, so even that
            # wording now renders in full instead of being clipped.
            long_note = ("⚠ t1310 has a frozen agent in this session, window "
                         "1:agent-pick-1310 — restore or re-pick it from its "
                         "viewer (R / P)")
            self.assertIn("has a frozen agent", await flat_at(long_note))
        self._run(runner())

    def test_kill_detail_states_the_checkbox_effect_in_words(self):
        """Textual draws the same `X` glyph ticked or not — only the colour
        changes. For a control that closes down an agent, the state must be
        legible without colour."""
        async def runner():
            app = _ConfirmHost(narrow=True)
            async with app.run_test(size=(40, 50)) as pilot:
                await pilot.pause()
                await pilot.pause()
                self.assertIn("keeps t77", _flat(app))
                self.assertNotIn("KILLS", _flat(app))

                app.screen.query_one("#pick-kill", Checkbox).value = True
                await pilot.pause()
                self.assertIn("KILLS t77", _flat(app))
                self.assertNotIn("keeps t77", _flat(app))
        self._run(runner())

    def test_ok_button_label_plain_when_eligible(self):
        """Negative control for the `Launch anyway` relabel."""
        async def runner():
            app = _ConfirmHost(narrow=True, status="Ready", blocking=())
            async with app.run_test(size=(40, 50)) as pilot:
                await pilot.pause()
                await pilot.pause()
                text = _screen_text(app)
                self.assertNotIn("Launch anyway", text)
                self.assertNotIn("not Ready to pick", text)
                self.assertNotIn("blocked by", text)
        self._run(runner())

    def test_negative_control_without_narrow_css(self):
        """Removing the `.narrow` rules must break the fit — otherwise the
        tests above would pass no matter what the CSS said."""
        stripped = _drop_narrow_rules(TaskPickConfirmDialog.DEFAULT_CSS)
        self.assertNotIn("narrow", stripped)
        self.assertIn("#pick-buttons", stripped)  # non-narrow rules survive

        async def runner():
            app = _ConfirmHost(narrow=True)
            async with app.run_test(size=(40, 50)) as pilot:
                await pilot.pause()
                await pilot.pause()
                _assert_controls_inside(self, app, "#task-detail-dialog")

        with patch.object(TaskPickConfirmDialog, "DEFAULT_CSS", stripped):
            with self.assertRaises(AssertionError):
                self._run(runner())


class BottomDockGeometryTests(unittest.TestCase):
    """`#pick-confirm-row` and `#task-detail-footer` must not share the dialog's
    bottom edge (t1563).

    Textual 8.2.7 does not stack same-edge docked siblings — it hands them
    overlapping regions and the later-in-DOM widget wins. Both used to carry
    `dock: bottom`, so the footer painted over the confirm row's last row on
    every frame: the buttons' `tall` bottom border in the wide variant, a dead
    trailing margin in the narrow one. Same bug class as t1499 (minimonitor top
    chrome) and t1278 (board #filter_area).

    Everything here asserts **rendered geometry** or the composited frame.
    `display`, `visible` and a lone `.region` all stay green under this fault —
    which is exactly how it shipped. And the assertions are on the widget that
    LOSES the overlap (the confirm row, earlier in DOM), never on the footer,
    which survives the fault intact and would make a green test out of a broken
    dialog.
    """

    NARROW_SIZES = ((40, 16), (40, 20), (40, 24), (40, 30), (40, 50))
    WIDE_SIZES = ((80, 24), (80, 30), (120, 40))
    PLANS = (None, "# plan\n\nplan body")

    def _run(self, coro):
        return asyncio.run(coro)

    def _cases(self):
        for plan in self.PLANS:
            for size in self.NARROW_SIZES:
                yield size, True, plan
            for size in self.WIDE_SIZES:
                yield size, False, plan

    async def _check_no_overlap(self, size, narrow, plan):
        """The probed assertion, callable WITHOUT `subTest`.

        `subTest` swallows an AssertionError into the result object instead of
        raising, so a negative control wrapped around a subTest-using test can
        never observe the failure it injected. The mutation has to reach this
        function directly.
        """
        app = _ConfirmHost(narrow=narrow, plan_content=plan)
        async with app.run_test(size=size) as pilot:
            await pilot.pause()
            await pilot.pause()
            screen = app.screen
            row = screen.query_one("#pick-confirm-row").region
            footer = screen.query_one("#task-detail-footer").region
            self.assertLessEqual(
                row.y + row.height, footer.y,
                f"#pick-confirm-row {row} overlaps #task-detail-footer "
                f"{footer} at {size} narrow={narrow} — same-edge docked "
                "siblings again (t1563)")

    def test_confirm_row_and_footer_do_not_overlap(self):
        async def runner():
            for size, narrow, plan in self._cases():
                with self.subTest(size=size, narrow=narrow, plan=bool(plan)):
                    await self._check_no_overlap(size, narrow, plan)
        self._run(runner())

    def test_both_bottom_widgets_live_in_the_single_docked_wrapper(self):
        """The structural half of the fix: one docked wrapper, two flowed
        children. Geometry can be momentarily fine for other reasons; this pins
        the arrangement that keeps it fine."""
        async def runner():
            for size, narrow, plan in self._cases():
                with self.subTest(size=size, narrow=narrow, plan=bool(plan)):
                    app = _ConfirmHost(narrow=narrow, plan_content=plan)
                    async with app.run_test(size=size) as pilot:
                        await pilot.pause()
                        await pilot.pause()
                        wrapper = app.screen.query_one("#pick-bottom-dock")
                        for selector in ("#pick-confirm-row",
                                         "#task-detail-footer"):
                            self.assertEqual(
                                len(wrapper.query(selector)), 1,
                                f"{selector} is not inside #pick-bottom-dock")
        self._run(runner())

    def test_footer_is_contained_and_visible_at_the_tightest_size(self):
        """Non-overlap alone is satisfied by a footer pushed BELOW the viewport,
        which would lose the cancel hint entirely. Assert the three things the
        inequality cannot: containment on both axes, an on-screen row index, and
        the hint on that exact row (a frame-wide `assertIn` would be satisfied
        by a match anywhere)."""
        async def runner():
            for plan in self.PLANS:
                with self.subTest(plan=bool(plan)):
                    app = _ConfirmHost(narrow=True, plan_content=plan)
                    async with app.run_test(size=(40, 16)) as pilot:
                        await pilot.pause()
                        await pilot.pause()
                        screen = app.screen
                        footer = screen.query_one("#task-detail-footer").region
                        dialog = screen.query_one("#task-detail-dialog").region
                        self.assertGreaterEqual(
                            footer.y, dialog.y,
                            f"footer {footer} above dialog {dialog}")
                        self.assertLessEqual(
                            footer.y + footer.height, dialog.y + dialog.height,
                            f"footer {footer} below dialog {dialog}")
                        self.assertGreaterEqual(
                            footer.x, dialog.x,
                            f"footer {footer} left of dialog {dialog}")
                        self.assertLessEqual(
                            footer.x + footer.width, dialog.x + dialog.width,
                            f"footer {footer} right of dialog {dialog}")
                        rows = _screen_text(app).split("\n")
                        self.assertTrue(
                            0 <= footer.y < len(rows),
                            f"footer row {footer.y} is off-screen "
                            f"({len(rows)} rows composited)")
                        self.assertIn(
                            "q/Esc: cancel", rows[footer.y],
                            f"cancel hint missing from row {footer.y}: "
                            f"{rows[footer.y]!r}")
        self._run(runner())

    def test_footer_does_not_paint_the_confirm_rows_last_row(self):
        """The render-level counterpart to the region check: the row the footer
        used to steal now belongs to the confirm row."""
        async def runner():
            for size, narrow, plan in self._cases():
                with self.subTest(size=size, narrow=narrow, plan=bool(plan)):
                    app = _ConfirmHost(narrow=narrow, plan_content=plan)
                    async with app.run_test(size=size) as pilot:
                        await pilot.pause()
                        await pilot.pause()
                        row = app.screen.query_one("#pick-confirm-row").region
                        rows = _screen_text(app).split("\n")
                        last = row.y + row.height - 1
                        if not 0 <= last < len(rows):
                            continue
                        self.assertNotIn(
                            "q/Esc: cancel", rows[last],
                            f"footer painted the confirm row's last row "
                            f"({last}): {rows[last]!r}")
        self._run(runner())

    def test_button_bottom_border_survives_in_the_wide_variant(self):
        """The row the fault actually destroyed. In the wide variant the
        buttons keep their default `tall` border, so the overlapped row carried
        the bottom border glyphs — the narrow variant only lost a margin row,
        which is why the fault was invisible in production."""
        async def runner():
            app = _ConfirmHost(narrow=False)
            async with app.run_test(size=(80, 24)) as pilot:
                await pilot.pause()
                await pilot.pause()
                buttons = app.screen.query_one("#pick-buttons").region
                rows = _screen_text(app).split("\n")
                bottom = buttons.y + buttons.height - 1
                self.assertIn(
                    "\u2581", rows[bottom],
                    f"buttons' bottom border missing from row {bottom}: "
                    f"{rows[bottom]!r}")
                self.assertNotIn(
                    "q/Esc: cancel", rows[bottom],
                    f"footer painted the buttons' bottom border row {bottom}: "
                    f"{rows[bottom]!r}")
        self._run(runner())

    def test_narrow_content_visibility_matches_baseline(self):
        """Undocking the footer costs a row the overlap used to steal; the
        `.narrow` `Button:last-of-type { margin: 0 }` reclaim repays it. Without
        that reclaim the eligibility warning silently drops off at 40x20, so
        this is what pins the reclaim as load-bearing rather than cosmetic."""
        probes = ("t1310 is Done", "blocked by t1200", "kill followed agent",
                  "keeps t77", "Launch anyway", "Move to column", "Cancel",
                  "q/Esc: cancel")

        async def runner():
            for size in ((40, 20), (40, 24)):
                with self.subTest(size=size):
                    app = _ConfirmHost(narrow=True)
                    async with app.run_test(size=size) as pilot:
                        await pilot.pause()
                        await pilot.pause()
                        flat = _flat(app)
                        for probe in probes:
                            self.assertIn(
                                probe, flat,
                                f"{probe!r} never reached the screen at {size}: "
                                f"{flat!r}")
        self._run(runner())

    def test_narrow_footer_hint_is_complete_with_plan_content(self):
        """The case no test covered: `_task_info` hard-coded
        `plan_content=None`, so the long footer never rendered.

        With a plan the base wording is 34 columns; the narrow footer is 30 wide
        and `height: 1`, so it clipped to "p: switch" and the `p` affordance was
        unreadable in every minimonitor pane (t1563).

        The `assertNotIn("p: switch", …)` half is load-bearing — "p: switch" is
        a prefix of the string that ships broken, so a test asserting only the
        cancel hint passes on the truncated row."""
        plan = "# plan\n\nplan body"

        def footer_row(app):
            footer = app.screen.query_one("#task-detail-footer").region
            return _screen_text(app).split("\n")[footer.y]

        async def runner():
            for size in ((40, 16), (40, 20), (40, 50)):
                with self.subTest(size=size, narrow=True):
                    app = _ConfirmHost(narrow=True, plan_content=plan)
                    async with app.run_test(size=size) as pilot:
                        await pilot.pause()
                        await pilot.pause()
                        row = footer_row(app)
                        self.assertIn("q/Esc: cancel", row, repr(row))
                        self.assertIn("p: plan/task", row, repr(row))
                        self.assertNotIn("p: switch", row, repr(row))
                        self.assertNotIn("\u2026", row, repr(row))
            # The wide variant has the columns to spare and keeps the base
            # wording — the shortening is narrow-only, not a global rename.
            with self.subTest(size=(80, 24), narrow=False):
                app = _ConfirmHost(narrow=False, plan_content=plan)
                async with app.run_test(size=(80, 24)) as pilot:
                    await pilot.pause()
                    await pilot.pause()
                    row = footer_row(app)
                    self.assertIn("q/Esc: cancel", row, repr(row))
                    self.assertIn("p: switch plan/task", row, repr(row))
                    self.assertNotIn("\u2026", row, repr(row))
        self._run(runner())

    def _redock_both_children_css(self):
        """The pre-fix arrangement: both wrapper children docked to one edge.

        Re-docking only the footer is deliberately NOT the mutation. Inside the
        wrapper it would be the single docked child and the confirm row would
        flow above it — no overlap, because the fix's real invariant is "one
        docked widget per edge", not "the footer is undocked". Measured: that
        weaker mutation leaves the geometry clean at both 40x20 and 80x24, so a
        control built on it would pass and prove nothing.
        """
        css = TaskPickConfirmDialog.DEFAULT_CSS
        patched = css.replace(
            "TaskPickConfirmDialog #task-detail-footer { dock: none; }",
            "TaskPickConfirmDialog #task-detail-footer { dock: bottom; }",
        ).replace(
            "    TaskPickConfirmDialog #pick-confirm-row {\n        width: 100%;",
            "    TaskPickConfirmDialog #pick-confirm-row {\n"
            "        dock: bottom;\n        width: 100%;",
        )
        self.assertNotIn(
            "#task-detail-footer { dock: none; }", patched,
            "the footer rule was not rewritten — the mutation never reached "
            "the CSS, so this control proves nothing")
        self.assertIn(
            "dock: bottom;\n        width: 100%;", patched,
            "the confirm-row rule was not rewritten — the mutation never "
            "reached the CSS, so this control proves nothing")
        return patched

    def test_negative_control_both_children_redocked(self):
        """Restore the pre-fix same-edge docked pair and `_check_no_overlap`
        must fail — otherwise the geometry assertions above would pass no matter
        what the CSS said.

        Named failing assertion: `_check_no_overlap`'s
        `#pick-confirm-row … overlaps #task-detail-footer` message."""
        patched = self._redock_both_children_css()
        with patch.object(TaskPickConfirmDialog, "DEFAULT_CSS", patched):
            for size, narrow in (((40, 20), True), ((80, 24), False)):
                with self.subTest(size=size, narrow=narrow):
                    with self.assertRaises(AssertionError):
                        self._run(self._check_no_overlap(size, narrow, None))

    def test_negative_control_reaches_the_rendered_row_assertion_too(self):
        """The same mutation must also break the composited-frame check, not
        only the region arithmetic — the two assertions are independent claims
        and a control that only trips one leaves the other unpinned."""
        patched = self._redock_both_children_css()
        with patch.object(TaskPickConfirmDialog, "DEFAULT_CSS", patched):
            with self.assertRaises(AssertionError):
                self.test_button_bottom_border_survives_in_the_wide_variant()


class ModalKeyGatingTests(unittest.TestCase):
    """`p` is app-level and `TaskDetailDialog` binds its own `p` (plan toggle).

    Textual truncates the binding chain at the first modal screen, so no
    `check_action` is needed — but that is a framework guarantee this feature
    now depends on, so pin it. The host stands in for `MiniMonitorApp` only as
    the carrier of an app-level `p`; that the real app binds it is asserted in
    `BindingTests`. Everything else here is the real dialog.
    """

    def test_app_level_p_does_not_fire_inside_the_detail_dialog(self):
        from monitor.monitor_shared import TaskDetailDialog

        fired: list[str] = []

        class _Host(App):
            BINDINGS = [("p", "app_p", "App p")]

            def compose(self) -> ComposeResult:
                yield Label("host")

            def action_app_p(self) -> None:
                fired.append("app")

            def on_mount(self) -> None:
                info = _task_info("1310")
                info.plan_content = "# the plan"
                self.push_screen(TaskDetailDialog(info))

        async def runner():
            app = _Host()
            async with app.run_test(size=(60, 24)) as pilot:
                await pilot.pause()
                await pilot.pause()
                await pilot.press("p")
                await pilot.pause()
                return app.screen._showing_plan

        # Asserted on `_showing_plan` rather than the header's "[Plan]" badge:
        # `action_toggle_plan` writes it unescaped, so Rich parses `[Plan]` as
        # markup and it never reaches the screen. Pre-existing, out of scope
        # here — recorded as an upstream defect.
        showing_plan = asyncio.run(runner())
        self.assertEqual(fired, [], "app-level p leaked into the modal")
        self.assertTrue(showing_plan, "the dialog's own p did not toggle")


class ConfirmDialogDismissalTests(unittest.TestCase):
    def _run(self, coro):
        return asyncio.run(coro)

    def test_escape_cancels_rather_than_confirming(self):
        """The inherited q/Esc must never produce a truthy result."""
        results = []

        class _Host(App):
            def compose(self) -> ComposeResult:
                yield Label("host")

            def on_mount(self) -> None:
                self.push_screen(
                    TaskPickConfirmDialog(
                        _task_info("1310"),
                        kill_target_label="t77 · Done · w",
                        narrow=True,
                    ),
                    results.append,
                )

        async def runner():
            app = _Host()
            async with app.run_test(size=(40, 50)) as pilot:
                await pilot.pause()
                await pilot.press("escape")
                await pilot.pause()

        self._run(runner())
        self.assertEqual(results, [None])

    def test_focus_starts_on_ok_and_reaches_the_checkbox(self):
        """Enter confirms straight away on the safe default (unchecked), and the
        destructive option is one Shift+Tab away. Both are DOM-order artifacts
        that a compose reorder would silently change."""
        class _Host(App):
            def compose(self) -> ComposeResult:
                yield Label("host")

            def on_mount(self) -> None:
                self.push_screen(
                    TaskPickConfirmDialog(
                        _task_info("1310"),
                        kill_target_label="t77 · Done · w",
                        narrow=True,
                    )
                )

        async def runner():
            app = _Host()
            async with app.run_test(size=(40, 50)) as pilot:
                await pilot.pause()
                await pilot.pause()
                first = app.focused.id
                await pilot.press("shift+tab")
                await pilot.pause()
                return first, app.focused.id

        first, back = self._run(runner())
        self.assertEqual(first, "btn-pick-ok")
        self.assertEqual(back, "pick-kill")

    def test_ok_returns_checkbox_state(self):
        results = []

        class _Host(App):
            def compose(self) -> ComposeResult:
                yield Label("host")

            def on_mount(self) -> None:
                self.push_screen(
                    TaskPickConfirmDialog(
                        _task_info("1310"),
                        kill_target_label="t77 · Done · w",
                        narrow=True,
                    ),
                    results.append,
                )

        async def runner():
            app = _Host()
            async with app.run_test(size=(40, 50)) as pilot:
                await pilot.pause()
                app.screen.query_one("#pick-kill", Checkbox).value = True
                await pilot.pause()
                app.screen.query_one("#btn-pick-ok", Button).press()
                await pilot.pause()

        self._run(runner())
        self.assertEqual(results, [("pick", True)])


# -- Move to board column (t1377_2) ------------------------------------------

_COLS_OUT = (
    "COLUMN:unordered|gray|Unsorted / Inbox\n"
    "COLUMN:now|#FF5555|Now\n"
    "COLUMN:next|#50FA7B|Next Week"
)


class ColumnActionTests(unittest.TestCase):
    """The `("column", None)` arm of the confirm dialog."""

    def _app(self, snapshots=None):
        own = _snap("%own", window_index="1", session="s1",
                    window_name="agent-pick-77")
        return _mk_app(
            {"1310": _task_info("1310"), "77": _task_info("77", status="Done")},
            snapshots=[own] if snapshots is None else snapshots,
            pane_to_task={"%own": "77"},
        )

    def _drive(self, app, results, target="1310"):
        app.column_cmd_results = list(results)
        _screen, callback = _enter(app, target)
        callback(("column", None))
        return callback

    def _happy(self):
        return [(0, _COLS_OUT), (0, "CURRENT:1310|now")]

    def test_column_action_launches_no_agent(self):
        """AC1's other half: choosing the column action must not start a pick."""
        app = self._app()
        self._drive(app, self._happy())
        self.assertEqual(app.spy_launch, [])
        self.assertEqual(app.spy_column_cmds[0][0], "list-columns")
        self.assertIsInstance(app.spy_pushed[-1][0], ColumnPickerModal)

    def test_picker_gets_the_columns_and_the_current_one(self):
        app = self._app()
        self._drive(app, self._happy())
        picker = app.spy_pushed[-1][0]
        self.assertEqual(
            picker._columns,
            [("unordered", "gray", "Unsorted / Inbox"),
             ("now", "#FF5555", "Now"),
             ("next", "#50FA7B", "Next Week")],
        )
        self.assertEqual(picker._current, "now")
        self.assertTrue(picker._narrow)

    def test_seam_is_rooted_at_the_followed_panes_project(self):
        """The followed pane's session maps to /proj/alpha, while this app's own
        `_project_root` is /proj/fallback — so a `--root` of alpha proves the
        per-pane resolution, not a coincidence."""
        app = self._app()
        self._drive(app, self._happy())
        for argv in app.spy_column_cmds:
            self.assertIn("--root", argv)
            self.assertEqual(argv[argv.index("--root") + 1], str(_ROOT))

    def test_without_a_followed_pane_the_seam_falls_back_to_own_root(self):
        """Negative control for the row above: same code path, different root."""
        app = self._app(snapshots=[])
        self._drive(app, self._happy())
        argv = app.spy_column_cmds[0]
        self.assertEqual(argv[argv.index("--root") + 1], "/proj/fallback")

    def test_include_unordered_is_requested(self):
        """`current-column` reports `unordered` for a task with no boardcol, so
        without this flag the picker could not mark the current column."""
        app = self._app()
        self._drive(app, self._happy())
        self.assertIn("--include-unordered", app.spy_column_cmds[0])

    def test_list_columns_error_warns_and_opens_nothing(self):
        app = self._app()
        before = len(app.spy_pushed)
        self._drive(app, [(1, "ERROR:unsupported_layout")])
        self.assertEqual(len(app.spy_column_cmds), 1)
        self.assertEqual(len(app.spy_pushed), before + 2)  # number + confirm only
        msg, severity = app.spy_notify[-1]
        self.assertIn("unsupported_layout", msg)
        self.assertEqual(severity, "warning")

    def test_timeout_result_warns_and_writes_nothing(self):
        app = self._app()
        self._drive(app, [(1, "ERROR:board column command timed out after 20.0s")])
        msg, severity = app.spy_notify[-1]
        self.assertIn("timed out", msg)
        self.assertEqual(severity, "warning")
        self.assertEqual([c[0] for c in app.spy_column_cmds], ["list-columns"])

    def test_no_columns_configured_warns(self):
        app = self._app()
        self._drive(app, [(0, "")])
        msg, severity = app.spy_notify[-1]
        self.assertIn("No board columns", msg)
        self.assertEqual(severity, "warning")

    def test_current_column_refusal_surfaces_the_reason_token(self):
        """Defensive backstop: the button is omitted for child ids, so this is
        unreachable from the UI — but the seam's refusal must still be legible."""
        app = self._app()
        self._drive(app, [(0, _COLS_OUT), (1, "ERROR:not_a_parent_task")])
        msg, severity = app.spy_notify[-1]
        self.assertIn("not_a_parent_task", msg)
        self.assertEqual(severity, "warning")
        self.assertEqual([c[0] for c in app.spy_column_cmds],
                         ["list-columns", "current-column"])

    def test_choosing_a_column_moves_and_invalidates_the_cache(self):
        app = self._app()
        self._drive(app, self._happy())
        picker_cb = app.spy_pushed[-1][1]
        app.column_cmd_results = [(0, "MOVED:t1310_x.md|next|2048")]
        picker_cb(("existing", "next"))
        self.assertEqual(
            app.spy_column_cmds[-1],
            ["move", "--root", str(_ROOT), "--task", "1310", "--column", "next"],
        )
        self.assertEqual(app.spy_notify[-1], ("Moved t1310 → Next Week",
                                              "information"))
        self.assertEqual(app._task_cache.invalidated.count("1310"), 2)

    def test_move_failure_warns_and_does_not_invalidate(self):
        app = self._app()
        self._drive(app, self._happy())
        picker_cb = app.spy_pushed[-1][1]
        before = app._task_cache.invalidated.count("1310")
        app.column_cmd_results = [(1, "ERROR:unknown_column")]
        picker_cb(("existing", "next"))
        msg, severity = app.spy_notify[-1]
        self.assertIn("unknown_column", msg)
        self.assertEqual(severity, "warning")
        self.assertEqual(app._task_cache.invalidated.count("1310"), before)

    def test_cancelling_the_picker_issues_no_move(self):
        app = self._app()
        self._drive(app, self._happy())
        app.spy_pushed[-1][1](None)
        self.assertNotIn("move", [c[0] for c in app.spy_column_cmds])

    def test_choosing_the_current_column_issues_no_move(self):
        app = self._app()
        self._drive(app, self._happy())
        app.spy_pushed[-1][1](("existing", "now"))
        self.assertNotIn("move", [c[0] for c in app.spy_column_cmds])
        self.assertEqual(app.spy_notify[-1],
                         ("t1310 is already in Now", "information"))


class ColumnNotificationMarkupTests(unittest.TestCase):
    """A toast is a SECOND markup sink, separate from the picker's renderables.

    `App.notify` parses its message as markup by default, so a column titled
    `Backlog [/]` raises MarkupError and `a[b]c` is silently swallowed to `ac` —
    even though the picker itself renders both safely. Escaping the dialog was
    not enough; every sink the title reaches needs its own decision.
    """

    _BRACKET_COLS = (
        "COLUMN:now|#FF5555|Backlog [/]\n"
        "COLUMN:next|#50FA7B|a[b]c"
    )

    def _app(self):
        own = _snap("%own", window_index="1", session="s1",
                    window_name="agent-pick-77")
        return _mk_app(
            {"1310": _task_info("1310"), "77": _task_info("77", status="Done")},
            snapshots=[own], pane_to_task={"%own": "77"},
        )

    def _drive(self, app, results):
        app.column_cmd_results = list(results)
        _screen, callback = _enter(app, "1310")
        callback(("column", None))

    def test_move_toast_carries_a_bracket_title_verbatim_without_markup(self):
        app = self._app()
        self._drive(app, [(0, self._BRACKET_COLS), (0, "CURRENT:1310|now")])
        app.column_cmd_results = [(0, "MOVED:t1310_x.md|next|2048")]
        app.spy_pushed[-1][1](("existing", "next"))
        msg, _sev = app.spy_notify[-1]
        self.assertEqual(msg, "Moved t1310 → a[b]c")
        self.assertIs(app.spy_notify_kwargs[-1].get("markup"), False)

    def test_already_in_toast_is_also_markup_free(self):
        app = self._app()
        self._drive(app, [(0, self._BRACKET_COLS), (0, "CURRENT:1310|now")])
        app.spy_pushed[-1][1](("existing", "now"))
        msg, _sev = app.spy_notify[-1]
        self.assertEqual(msg, "t1310 is already in Backlog [/]")
        self.assertIs(app.spy_notify_kwargs[-1].get("markup"), False)

    def test_seam_error_toasts_are_markup_free_too(self):
        """Subprocess output reaches a toast as well — an OSError message can
        carry brackets (`[Errno 2] ...`), so it gets the same treatment."""
        app = self._app()
        self._drive(app, [(1, "ERROR:cannot run aitask_board_column.sh: [/]")])
        self.assertIs(app.spy_notify_kwargs[-1].get("markup"), False)

    def test_markup_true_would_raise_or_corrupt_these_messages(self):
        """The negative control, asserted at Textual's actual parse boundary.

        This is what makes `markup=False` load-bearing rather than decorative:
        the same strings, parsed as markup, fail in two DIFFERENT ways — one
        raises, the other silently loses text — so a single control could not
        represent both.
        """
        from textual.content import Content
        with self.assertRaises(Exception) as ctx:
            Content.from_markup("Moved t1310 → Backlog [/]")
        self.assertIn("Markup", type(ctx.exception).__name__)
        self.assertEqual(Content.from_markup("Moved t1310 → a[b]c").plain,
                         "Moved t1310 → ac")
        # With markup disabled both survive intact — the fix, at the boundary.
        self.assertEqual(Content("Moved t1310 → Backlog [/]").plain,
                         "Moved t1310 → Backlog [/]")
        self.assertEqual(Content("Moved t1310 → a[b]c").plain,
                         "Moved t1310 → a[b]c")


class ColumnLineParsingTests(unittest.TestCase):
    def test_title_may_contain_a_pipe(self):
        """The wrapper puts the title last precisely so it can carry a `|`;
        splitting greedily would truncate it."""
        rows = mm.MiniMonitorApp._parse_column_lines("COLUMN:c1|red|a|b")
        self.assertEqual(rows, [("c1", "red", "a|b")])

    def test_empty_colour_is_preserved_as_empty(self):
        rows = mm.MiniMonitorApp._parse_column_lines("COLUMN:c1||title")
        self.assertEqual(rows, [("c1", "", "title")])

    def test_non_column_and_short_lines_are_ignored(self):
        rows = mm.MiniMonitorApp._parse_column_lines(
            "noise\nCOLUMN:bad|only-two\nCOLUMN:c1|red|ok"
        )
        self.assertEqual(rows, [("c1", "red", "ok")])


class ColumnButtonVisibilityTests(unittest.TestCase):
    """Board columns hold parent cards only, and the seam refuses a child id —
    so the affordance is omitted rather than offered and then refused."""

    def _run(self, coro):
        return asyncio.run(coro)

    def _button_ids(self, task_id):
        class _Host(App):
            def compose(self) -> ComposeResult:
                yield Label("host")

            def on_mount(self) -> None:
                self.push_screen(
                    TaskPickConfirmDialog(_task_info(task_id), narrow=True)
                )

        async def runner():
            app = _Host()
            async with app.run_test(size=(40, 50)) as pilot:
                await pilot.pause()
                await pilot.pause()
                return {b.id for b in app.screen.query(Button)}

        return self._run(runner())

    def test_parent_task_offers_the_column_button(self):
        self.assertIn("btn-pick-column", self._button_ids("1310"))

    def test_child_task_does_not(self):
        """The discriminating control for the row above."""
        self.assertNotIn("btn-pick-column", self._button_ids("1377_2"))
        self.assertIn("btn-pick-ok", self._button_ids("1377_2"))


class _PickerHost(App):
    def __init__(self, columns, current=None, narrow=True, task_id="1310",
                 allow_new=False):
        super().__init__()
        self._columns = columns
        self._current = current
        self._narrow = narrow
        self._task_id = task_id
        self._allow_new = allow_new
        self.results = []

    def compose(self) -> ComposeResult:
        yield Label("host")

    def on_mount(self) -> None:
        self.push_screen(
            ColumnPickerModal(self._task_id, self._columns,
                              current=self._current, narrow=self._narrow,
                              allow_new=self._allow_new),
            self.results.append,
        )


_PICKER_COLS = [
    ("unordered", "gray", "Unsorted / Inbox"),
    ("now", "#FF5555", "Now"),
    ("next", "#50FA7B", "Next Week"),
]


class ColumnPickerRenderTests(unittest.TestCase):
    def _run(self, coro):
        return asyncio.run(coro)

    def _text_at(self, size, columns=None, current=None, narrow=True):
        async def runner():
            app = _PickerHost(columns or _PICKER_COLS, current=current,
                              narrow=narrow)
            async with app.run_test(size=size) as pilot:
                await pilot.pause()
                await pilot.pause()
                return _flat(app)
        return self._run(runner())

    def test_narrow_class_applied(self):
        async def runner():
            app = _PickerHost(_PICKER_COLS)
            async with app.run_test(size=(40, 50)) as pilot:
                await pilot.pause()
                await pilot.pause()
                self.assertIsInstance(app.screen, ColumnPickerModal)
                self.assertIn("narrow", app.screen.classes)
        self._run(runner())

    def test_controls_fit_on_short_panes(self):
        """40x16 and 40x20 matter more here than for the confirm row: this
        dialog carries header, context, list, help AND buttons."""
        async def runner():
            for size in ((40, 50), (40, 20), (40, 16)):
                app = _PickerHost(_PICKER_COLS)
                async with app.run_test(size=size) as pilot:
                    await pilot.pause()
                    await pilot.pause()
                    _assert_controls_inside(self, app, "#column-pick-dialog")
        self._run(runner())

    def test_negative_control_without_narrow_css(self):
        stripped = _drop_narrow_rules(ColumnPickerModal.DEFAULT_CSS)
        self.assertNotIn("narrow", stripped)
        self.assertIn("#column-pick-list", stripped)  # non-narrow rules survive

        async def runner():
            app = _PickerHost(_PICKER_COLS)
            async with app.run_test(size=(40, 16)) as pilot:
                await pilot.pause()
                await pilot.pause()
                _assert_controls_inside(self, app, "#column-pick-dialog")

        with patch.object(ColumnPickerModal, "DEFAULT_CSS", stripped):
            with self.assertRaises(AssertionError):
                self._run(runner())

    def test_labels_reach_the_screen_at_40_cols(self):
        text = self._text_at((40, 20), current="now")
        for label in ("Move to Column", "Next Week", "OK", "Cancel"):
            self.assertIn(label, text)

    def test_current_column_is_marked_and_focused(self):
        async def runner():
            app = _PickerHost(_PICKER_COLS, current="next")
            async with app.run_test(size=(40, 50)) as pilot:
                await pilot.pause()
                await pilot.pause()
                return app.focused.col_id, _flat(app)
        col_id, text = self._run(runner())
        self.assertEqual(col_id, "next")
        self.assertIn("now in: Next Week", text)

    def test_enter_dismisses_with_the_focused_column(self):
        async def runner():
            app = _PickerHost(_PICKER_COLS, current="unordered")
            async with app.run_test(size=(40, 50)) as pilot:
                await pilot.pause()
                await pilot.pause()
                await pilot.press("down")
                await pilot.pause()
                await pilot.press("enter")
                await pilot.pause()
                return app.results
        self.assertEqual(self._run(runner()), [("existing", "now")])

    def test_escape_cancels(self):
        async def runner():
            app = _PickerHost(_PICKER_COLS)
            async with app.run_test(size=(40, 50)) as pilot:
                await pilot.pause()
                await pilot.press("escape")
                await pilot.pause()
                return app.results
        self.assertEqual(self._run(runner()), [None])


class ColumnRowMarkupGuardTests(unittest.TestCase):
    """Column titles/ids/colours are hand-editable config reaching rich markup.

    Each guard gets its own one-mutation negative control asserting the specific
    failure it prevents — `[/]` raises, `[b]` is silently swallowed, and a bad
    colour raises. A single shared control could not tell those apart.
    """

    def _run(self, coro):
        return asyncio.run(coro)

    def _flat_for(self, columns, current=""):
        """`current` defaults to no match, so the assertions below are about the
        ROW's escaping — the context line is exercised separately."""
        async def runner():
            app = _PickerHost(columns, current=current)
            async with app.run_test(size=(60, 30)) as pilot:
                await pilot.pause()
                await pilot.pause()
                return _flat(app)
        return self._run(runner())

    def test_bracket_titles_render_intact(self):
        text = self._flat_for([
            ("c1", "#FF5555", "Backlog [/]"),
            ("c2", "#50FA7B", "a[b]c"),
        ])
        self.assertIn("Backlog [/]", text)
        self.assertIn("a[b]c", text)

    def test_context_line_escapes_the_current_title(self):
        """The row is not the only markup sink — the header context line
        interpolates the current column's title too."""
        text = self._flat_for([("c1", "#FF5555", "Backlog [/]")], current="c1")
        self.assertIn("now in: Backlog [/]", text)

    def test_bracket_id_renders_intact(self):
        text = self._flat_for([("we[i]rd", "#FF5555", "Title")])
        self.assertIn("we[i]rd", text)

    def test_invalid_colour_degrades_to_an_unstyled_swatch(self):
        text = self._flat_for([("c1", "notacolor", "Still Here")])
        self.assertIn("Still Here", text)
        self.assertEqual(_ColumnRow("c1", "t", "notacolor")._color, "")

    def test_valid_colours_are_kept(self):
        """Negative control for the row above: the guard must not blank
        everything, or it would be trivially 'safe' and useless."""
        self.assertEqual(_ColumnRow("c1", "t", "#FF5555")._color, "#FF5555")
        self.assertEqual(_ColumnRow("c1", "t", "red")._color, "red")

    def test_the_seams_unordered_default_is_not_a_valid_rich_colour(self):
        """Pinned because it is surprising and it is a STOCK value: rich has
        grey0..grey100 but no bare `gray`/`grey`, and `UNORDERED_COLOR` is
        `gray` — so the Unsorted row legitimately draws an unstyled swatch."""
        from board_columns import UNORDERED_COLOR
        self.assertEqual(UNORDERED_COLOR, "gray")
        self.assertEqual(_ColumnRow("unordered", "t", UNORDERED_COLOR)._color, "")

    def test_negative_control_unescaped_title_raises_or_corrupts(self):
        """Without `escape`, `[/]` raises MarkupError and `[b]` is swallowed."""
        def _unescaped(self):
            mark = "●" if self._current else " "
            swatch = f"[{self._color}]██[/]" if self._color else "██"
            return f" {mark} {swatch} {self._title} [dim]({self._col_id})[/]"

        with patch.object(_ColumnRow, "render", _unescaped):
            with self.assertRaises(Exception) as ctx:
                self._flat_for([("c1", "#FF5555", "Backlog [/]")])
            self.assertIn("Markup", type(ctx.exception).__name__)

            swallowed = self._flat_for([("c1", "#FF5555", "a[b]c")])
            self.assertNotIn("a[b]c", swallowed)
            self.assertIn("ac", swallowed)

    def test_colour_guard_discriminates_where_it_actually_matters(self):
        """The colour guard is defence in depth, and this test says so honestly.

        Textual's renderer TOLERATES an unknown style name — the swatch just
        draws unstyled — so an unguarded colour does not crash the modal, and a
        screen-level `assertRaises` here would be a lie that happens to pass for
        the wrong reason. What does discriminate is the parse itself: rich
        raises on the raw value while the guard turns it into "". That is the
        property worth pinning, plus the characterization that Textual currently
        swallows it (so the guard is not relying on renderer behaviour).
        """
        from rich.style import Style
        with self.assertRaises(Exception):
            Style.parse("notacolor")
        self.assertEqual(ms._safe_column_color("notacolor"), "")

        with patch.object(ms, "_safe_column_color", lambda raw: raw):
            unguarded = self._flat_for([("c1", "notacolor", "Boom")])
        self.assertIn("Boom", unguarded)  # characterization: no crash today


class BoardColumnCmdTests(unittest.TestCase):
    """The REAL `_run_board_column_cmd`, not the injected stub.

    Every other column test overrides this method, so they prove only that
    callers handle an error tuple. A body that killed a timed-out child without
    reaping it — or omitted the kill — would pass all of them while leaking a
    process, so the subprocess mechanics are pinned here directly.
    """

    def _app(self):
        return mm.MiniMonitorApp.__new__(mm.MiniMonitorApp)

    def test_timeout_kills_and_reaps_the_child(self):
        events = []

        class _HangingProc:
            returncode = None

            async def communicate(self):
                await asyncio.sleep(3600)

            def kill(self):
                events.append("kill")

            async def wait(self):
                events.append("wait")

        async def _fake_exec(*argv, **kw):
            return _HangingProc()

        with patch.object(asyncio, "create_subprocess_exec", _fake_exec), \
             patch.object(mm, "_BOARD_COLUMN_CMD_TIMEOUT", 0.01):
            rc, out = asyncio.run(self._app()._run_board_column_cmd(["x"]))

        self.assertEqual(rc, 1)
        self.assertIn("timed out", out)
        # Both, and in this order: asserting only `kill` cannot distinguish a
        # reaping implementation from a zombie-leaking one.
        self.assertEqual(events, ["kill", "wait"])

    def test_spawn_failure_is_normalised_not_raised(self):
        async def _boom(*a, **k):
            raise OSError("no such file")

        with patch.object(asyncio, "create_subprocess_exec", _boom):
            rc, out = asyncio.run(self._app()._run_board_column_cmd(["x"]))
        self.assertEqual(rc, 1)
        self.assertIn("cannot run aitask_board_column.sh", out)

    def test_success_returns_stripped_stdout_and_passes_args_through(self):
        recorded = {}

        class _OkProc:
            returncode = 0

            async def communicate(self):
                return (b"COLUMN:c1|red|t\n", b"")

        async def _fake_exec(*argv, **kw):
            recorded["argv"] = list(argv)
            return _OkProc()

        with patch.object(asyncio, "create_subprocess_exec", _fake_exec):
            rc, out = asyncio.run(
                self._app()._run_board_column_cmd(["list-columns", "--root", "/r"])
            )
        self.assertEqual((rc, out), (0, "COLUMN:c1|red|t"))
        self.assertEqual(recorded["argv"][0], str(mm._BOARD_COLUMN_SH))
        self.assertEqual(recorded["argv"][1:], ["list-columns", "--root", "/r"])


# --- "New column…" (t1377_3) -------------------------------------------------


class NewColumnRowVisibilityTests(unittest.TestCase):
    """`allow_new` is opt-in, and the row is last."""

    def _rows(self, allow_new):
        async def runner():
            app = _PickerHost(_PICKER_COLS, narrow=True, allow_new=allow_new)
            async with app.run_test(size=(40, 50)) as pilot:
                await pilot.pause()
                await pilot.pause()
                return [type(w).__name__ for w in app.screen.query(_ColumnRow)], _flat(app)
        return asyncio.run(runner())

    def test_new_row_is_appended_last_when_allowed(self):
        kinds, text = self._rows(True)
        self.assertEqual(kinds[-1], "_NewColumnRow")
        self.assertEqual(kinds.count("_NewColumnRow"), 1)
        self.assertIn("New column", text)

    def test_negative_control_absent_by_default(self):
        """The discriminating control: same dialog, flag off, row gone."""
        kinds, text = self._rows(False)
        self.assertNotIn("_NewColumnRow", kinds)
        self.assertNotIn("New column", text)

    def test_new_row_participates_in_navigation_and_dismisses_tagged(self):
        """Subclassing `_ColumnRow` is what keeps ↑/↓ and focus working."""
        async def runner():
            app = _PickerHost(_PICKER_COLS, current="next", narrow=True,
                              allow_new=True)
            async with app.run_test(size=(40, 50)) as pilot:
                await pilot.pause()
                await pilot.pause()
                await pilot.press("down")      # next -> the new-column row
                await pilot.pause()
                focused = type(app.focused).__name__
                await pilot.press("enter")
                await pilot.pause()
                return focused, app.results
        focused, results = asyncio.run(runner())
        self.assertEqual(focused, "_NewColumnRow")
        self.assertEqual(results, [("new", None)])

    def test_ok_button_also_yields_the_tagged_result(self):
        """Enter and OK must not disagree — both route through pick_result()."""
        self.assertEqual(_NewColumnRow().pick_result(), ("new", None))
        self.assertEqual(_ColumnRow("now", "Now", "").pick_result(),
                         ("existing", "now"))


class NewColumnFlowTests(unittest.TestCase):
    """The create-then-move gesture, driven through the real callbacks."""

    def _app(self):
        own = _snap("%own", window_index="1", session="s1",
                    window_name="agent-pick-77")
        return _mk_app(
            {"1310": _task_info("1310"), "77": _task_info("77", status="Done")},
            snapshots=[own],
            pane_to_task={"%own": "77"},
        )

    def _to_picker(self, app):
        """Drive p -> confirm -> "column" and return the picker's callback."""
        app.column_cmd_results = [(0, _COLS_OUT), (0, "CURRENT:1310|now")]
        _screen, callback = _enter(app, "1310")
        callback(("column", None))
        return app.spy_pushed[-1][1]

    def _to_title_modal(self, app):
        """…then choose "New column…" and return the title modal's callback."""
        self._to_picker(app)(("new", None))
        screen, callback = app.spy_pushed[-1]
        self.assertIsInstance(screen, NewColumnTitleModal)
        return callback

    def test_choosing_new_pushes_the_title_modal_and_calls_no_seam(self):
        app = self._app()
        picker_cb = self._to_picker(app)
        # Snapshot AFTER the picker is open: reaching it legitimately spends a
        # `list-columns` and a `current-column`. The claim is that *choosing*
        # "New column…" adds none of its own — the seam waits for a title.
        before = len(app.spy_column_cmds)
        picker_cb(("new", None))
        self.assertIsInstance(app.spy_pushed[-1][0], NewColumnTitleModal)
        self.assertEqual(len(app.spy_column_cmds), before)

    def test_title_modal_is_narrow(self):
        app = self._app()
        self._to_title_modal(app)
        self.assertTrue(app.spy_pushed[-1][0]._narrow)

    def test_create_then_move_in_one_gesture(self):
        app = self._app()
        cb = self._to_title_modal(app)
        app.column_cmd_results = [
            (0, "CREATED:spikes|#8BE9FD|Spikes"),
            (0, "MOVED:t1310_x.md|spikes|1024"),
        ]
        cb("Spikes")

        creates = [c for c in app.spy_column_cmds if c[0] == "create"]
        moves = [c for c in app.spy_column_cmds if c[0] == "move"]
        self.assertEqual(len(creates), 1)
        self.assertEqual(len(moves), 1)
        self.assertEqual(
            creates[0],
            ["create", "--root", str(_ROOT), "--title", "Spikes"])
        self.assertEqual(
            moves[0],
            ["move", "--root", str(_ROOT), "--task", "1310",
             "--column", "spikes"])
        self.assertEqual(app.spy_notify[-1], ("Moved t1310 → Spikes",
                                              "information"))

    def test_no_colour_is_passed_the_seam_auto_assigns(self):
        """The pane is too small for a palette; omission is the contract."""
        app = self._app()
        cb = self._to_title_modal(app)
        app.column_cmd_results = [(0, "CREATED:spikes|#8BE9FD|Spikes"),
                                  (0, "MOVED:t1310_x.md|spikes|1024")]
        cb("Spikes")
        self.assertNotIn("--color",
                         [a for c in app.spy_column_cmds for a in c])

    def test_title_is_stripped_before_reaching_the_seam(self):
        app = self._app()
        cb = self._to_title_modal(app)
        app.column_cmd_results = [(0, "CREATED:spikes|#8BE9FD|Spikes"),
                                  (0, "MOVED:t1310_x.md|spikes|1024")]
        cb("  Spikes  ")
        creates = [c for c in app.spy_column_cmds if c[0] == "create"]
        self.assertEqual(creates[0][-1], "Spikes")

    def test_blank_title_from_the_callback_creates_nothing(self):
        """Backstop: the modal rejects blanks in place, but a programmatic
        dismissal must not reach the seam with nothing to create."""
        app = self._app()
        cb = self._to_title_modal(app)
        for value in (None, "", "   "):
            cb(value)
        self.assertEqual([c for c in app.spy_column_cmds if c[0] == "create"], [])

    def test_create_failure_warns_and_issues_no_move(self):
        app = self._app()
        cb = self._to_title_modal(app)
        app.column_cmd_results = [(1, "ERROR:invalid_color")]
        cb("Spikes")
        msg, severity = app.spy_notify[-1]
        self.assertIn("invalid_color", msg)
        self.assertEqual(severity, "warning")
        self.assertEqual([c for c in app.spy_column_cmds if c[0] == "move"], [])

    def test_move_failure_after_create_tells_the_user_the_column_exists(self):
        """Otherwise the user re-runs and creates a duplicate column."""
        app = self._app()
        cb = self._to_title_modal(app)
        app.column_cmd_results = [
            (0, "CREATED:spikes|#8BE9FD|Spikes"),
            (1, "ERROR:not_a_parent_task"),
        ]
        cb("Spikes")
        messages = [m for m, _s in app.spy_notify[-2:]]
        self.assertTrue(any("Move failed" in m for m in messages), messages)
        self.assertTrue(any("was created but" in m for m in messages), messages)

    def test_created_title_with_a_pipe_survives(self):
        """Title is LAST in the record, so it absorbs its own separator."""
        app = self._app()
        cb = self._to_title_modal(app)
        app.column_cmd_results = [
            (0, "CREATED:ab|#8BE9FD|a|b"),
            (0, "MOVED:t1310_x.md|ab|1024"),
        ]
        cb("a|b")
        self.assertEqual(app.spy_notify[-1], ("Moved t1310 → a|b",
                                              "information"))

    def test_malformed_created_line_is_refused_not_split_wrongly(self):
        app = self._app()
        cb = self._to_title_modal(app)
        app.column_cmd_results = [(0, "CREATED:onlyone")]
        cb("Spikes")
        msg, severity = app.spy_notify[-1]
        self.assertIn("malformed", msg)
        self.assertEqual(severity, "warning")
        self.assertEqual([c for c in app.spy_column_cmds if c[0] == "move"], [])

    def test_every_create_toast_is_markup_free(self):
        """`App.notify` parses markup by default and titles are user-authored:
        `[/]` raises MarkupError, `a[b]c` is silently swallowed to `ac`."""
        app = self._app()
        cb = self._to_title_modal(app)
        app.column_cmd_results = [
            (0, "CREATED:bracket|#8BE9FD|Backlog [/]"),
            (0, "MOVED:t1310_x.md|bracket|1024"),
        ]
        cb("Backlog [/]")
        self.assertEqual(app.spy_notify[-1][0], "Moved t1310 → Backlog [/]")
        for kwargs in app.spy_notify_kwargs[-2:]:
            self.assertIs(kwargs.get("markup"), False)

    def test_create_failure_toast_is_markup_free(self):
        app = self._app()
        cb = self._to_title_modal(app)
        app.column_cmd_results = [(1, "ERROR:[Errno 2] no such file")]
        cb("Spikes")
        self.assertIs(app.spy_notify_kwargs[-1].get("markup"), False)


class _TitleModalHost(App):
    def __init__(self, narrow: bool) -> None:
        super().__init__()
        self._narrow = narrow
        self.results = []

    def compose(self) -> ComposeResult:
        yield Label("host")

    def on_mount(self) -> None:
        self.push_screen(NewColumnTitleModal(narrow=self._narrow),
                         self.results.append)


class NewColumnTitleModalTests(unittest.TestCase):
    def _run(self, coro):
        return asyncio.run(coro)

    def test_enter_dismisses_with_the_typed_title(self):
        async def runner():
            app = _TitleModalHost(True)
            async with app.run_test(size=(40, 20)) as pilot:
                await pilot.pause()
                await pilot.pause()
                app.screen.query_one("#new-col-input", Input).value = "Spikes"
                await pilot.press("enter")
                await pilot.pause()
                return app.results
        self.assertEqual(self._run(runner()), ["Spikes"])

    def test_escape_cancels(self):
        async def runner():
            app = _TitleModalHost(True)
            async with app.run_test(size=(40, 20)) as pilot:
                await pilot.pause()
                await pilot.press("escape")
                await pilot.pause()
                return app.results
        self.assertEqual(self._run(runner()), [None])

    def test_blank_title_keeps_the_modal_mounted_and_warns(self):
        """The in-place rejection, mirroring ColumnEditScreen.save.

        Driven on a real Pilot because "still mounted" is not observable on the
        no-Textual harness — the whole assertion is about NOT dismissing.
        """
        async def runner():
            app = _TitleModalHost(True)
            notes = []
            async with app.run_test(size=(40, 20)) as pilot:
                await pilot.pause()
                await pilot.pause()
                app.notify = lambda msg, **kw: notes.append((msg, kw))
                app.screen.query_one("#new-col-input", Input).value = "   "
                await pilot.press("enter")
                await pilot.pause()
                return type(app.screen).__name__, app.results, notes
        screen, results, notes = self._run(runner())
        self.assertEqual(screen, "NewColumnTitleModal")   # still mounted
        self.assertEqual(results, [])                     # dismissed nothing
        self.assertTrue(any("Title is required" in m for m, _ in notes), notes)

    def test_blank_title_via_the_create_button_is_rejected_too(self):
        """Both entry points route through the same guard."""
        async def runner():
            app = _TitleModalHost(True)
            notes = []
            async with app.run_test(size=(40, 20)) as pilot:
                await pilot.pause()
                await pilot.pause()
                app.notify = lambda msg, **kw: notes.append((msg, kw))
                await pilot.click("#btn-new-col-ok")
                await pilot.pause()
                return type(app.screen).__name__, app.results, notes
        screen, results, notes = self._run(runner())
        self.assertEqual(screen, "NewColumnTitleModal")
        self.assertEqual(results, [])
        self.assertTrue(any("Title is required" in m for m, _ in notes), notes)

    def test_controls_fit_on_short_panes(self):
        async def runner():
            for size in ((40, 50), (40, 20), (40, 16)):
                app = _TitleModalHost(True)
                async with app.run_test(size=size) as pilot:
                    await pilot.pause()
                    await pilot.pause()
                    _assert_controls_inside(self, app, "#new-col-dialog")
        self._run(runner())

    def test_labels_reach_the_screen_at_40_cols(self):
        async def runner():
            app = _TitleModalHost(True)
            async with app.run_test(size=(40, 20)) as pilot:
                await pilot.pause()
                await pilot.pause()
                return _flat(app)
        text = self._run(runner())
        for label in ("New Board Column", "Create", "Cancel"):
            self.assertIn(label, text)

    def test_negative_control_without_narrow_css(self):
        stripped = _drop_narrow_rules(NewColumnTitleModal.DEFAULT_CSS)
        self.assertNotIn("narrow", stripped)
        # The helper eats whole rule blocks; prove it left the ordinary rules —
        # and a balanced comment — behind, or the control would "fail" on a
        # CSS parse error instead of on the layout.
        self.assertIn("#new-col-dialog {", stripped)
        self.assertEqual(stripped.count("/*"), stripped.count("*/"))

        async def runner():
            app = _TitleModalHost(True)
            async with app.run_test(size=(40, 16)) as pilot:
                await pilot.pause()
                await pilot.pause()
                _assert_controls_inside(self, app, "#new-col-dialog")

        with patch.object(NewColumnTitleModal, "DEFAULT_CSS", stripped):
            with self.assertRaises(AssertionError):
                self._run(runner())


class PickerWithNewRowRenderTests(unittest.TestCase):
    """The picker still fits once the extra row is added."""

    def test_controls_fit_on_short_panes_with_the_new_row(self):
        async def runner():
            for size in ((40, 50), (40, 20), (40, 16)):
                app = _PickerHost(_PICKER_COLS, narrow=True, allow_new=True)
                async with app.run_test(size=size) as pilot:
                    await pilot.pause()
                    await pilot.pause()
                    _assert_controls_inside(self, app, "#column-pick-dialog")
        asyncio.run(runner())


# -- t1922: one wandering pane must not re-root the followed session ----------

class _WanderServer:
    """Fake tmux for real discovery: one session, an optional ownership stamp,
    and pane cwds listed in a chosen order."""

    def __init__(self, stamp: str, panes: list[str]) -> None:
        self.stamp = stamp
        self.panes = panes

    def run(self, args, timeout=5.0):
        if args[0] == "list-sessions":
            return (0, f"s1\t{self.stamp}\n")
        if args[0] == "list-panes":
            return (0, "".join(p + "\n" for p in self.panes))
        return (1, "")   # show-environment: no legacy global


class WanderingPaneRegressionTests(unittest.TestCase):
    """`p` resolved — and could launch — the OTHER repo's task (t1922).

    The followed pane's session belongs to repo A, one of its panes sits in
    repo B, and the typed id exists in both repos. Discovery used to take the
    first pane listed, so the session→root map pointed at B and both the dialog
    and the launch went to B. Driven end to end through REAL discovery (over a
    fake tmux) and a REAL TaskInfoCache over real task files.
    """

    def setUp(self):
        import agent_launch_utils as alu
        self.alu = alu
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.repo_a, self.repo_b = base / "repo_a", base / "repo_b"
        for repo, status in ((self.repo_a, "Ready"), (self.repo_b, "Postponed")):
            (repo / "aitasks" / "metadata").mkdir(parents=True)
            (repo / "aitasks" / "metadata" / "project_config.yaml").write_text("x: 1\n")
            _write_task(repo / "aitasks", "7", status)
        self.fallback = base / "fallback"
        self.fallback.mkdir()
        self._saved_tmux = alu._TMUX

    def tearDown(self):
        self.alu._TMUX = self._saved_tmux
        self._tmp.cleanup()

    def _pick_7(self, server):
        self.alu._TMUX = server
        mapping = {s.session: s.project_root
                   for s in self.alu.discover_aitasks_sessions()}
        own = _snap("%own", window_index="1", session="s1",
                    window_name="agent-pick-99")
        app = _mk_app({}, snapshots=[own])
        app._task_cache = TaskInfoCache(self.fallback, mapping)
        app._set_session_root_map(mapping)
        screen, callback = _enter(app, "7")
        callback(("pick", False))
        (tid, root, _kill), = app.spy_launch
        return screen._info, root

    def test_stamped_session_resolves_and_launches_in_a(self):
        server = _WanderServer(str(self.repo_a),
                               [str(self.repo_b), str(self.repo_a), str(self.repo_a)])
        info, root = self._pick_7(server)
        self.assertEqual(info.status, "Ready", "the dialog must describe A's t7")
        self.assertEqual(root.resolve(), self.repo_a.resolve())

    def test_unstamped_majority_resolves_and_launches_in_a(self):
        """Pre-stamp sessions: the wandering pane listed FIRST no longer wins."""
        server = _WanderServer("", [str(self.repo_b), str(self.repo_a), str(self.repo_a)])
        info, root = self._pick_7(server)
        self.assertEqual(info.status, "Ready")
        self.assertEqual(root.resolve(), self.repo_a.resolve())

    def test_control_the_fixture_can_see_repo_b(self):
        """Negative control: when B genuinely owns the panes, B is what `p`
        shows and launches — so the two cases above are not passing because
        the fixture cannot reach B at all."""
        server = _WanderServer("", [str(self.repo_b), str(self.repo_b), str(self.repo_a)])
        info, root = self._pick_7(server)
        self.assertEqual(info.status, "Postponed")
        self.assertEqual(root.resolve(), self.repo_b.resolve())


if __name__ == "__main__":
    unittest.main()
