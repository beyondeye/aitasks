"""t2528: the opt-in "drop frozen agent" choice in the pick flows.

Minimonitor `n` / `p` and full-monitor `n` may also retire a FROZEN outgoing
agent. These tests pin the app half:

* the dialogs never promise a kill of a frozen pane, offer an unticked drop
  box, and add a distinct ``DROP_FROZEN`` element only when it is ticked;
* every result consumer indexes the result (a 3-tuple never crashes a 2-tuple
  unpack) and forwards the instance captured when the dialog OPENED;
* the drop is dispatched only after a successful identified launch, only after
  the new pane is seen running for the whole dwell plus a final recheck, only
  past the live-stamp veto, and always with the expectation flags;
* the bare `_drop_frozen` (`k`, sitrep harvest-and-close) keeps its argv.

The coordinator half (`drop --expect-pane …`) is pinned in
tests/test_agent_freeze.py (`BoundDropTests`).

Run: python3 tests/test_pick_frozen_drop.py
"""
from __future__ import annotations

import ast
import asyncio
import inspect
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "board"))
# Appended, not prepended: a test helper must never shadow a production module.
sys.path.append(str(REPO_ROOT / "tests" / "lib"))

os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

from textual.app import App, ComposeResult  # noqa: E402
from textual.containers import VerticalScroll  # noqa: E402
from textual.widgets import Button, Checkbox, Label, Markdown, Static  # noqa: E402

from monitor import minimonitor_app as mm  # noqa: E402
from monitor import monitor_app as ma  # noqa: E402
from monitor import monitor_shared as ms  # noqa: E402
from monitor.monitor_core import PaneCategory, TaskInfo  # noqa: E402
from loop_heartbeat import heartbeat_lateness  # noqa: E402
from monitor.monitor_shared import (  # noqa: E402
    DROP_FROZEN, FrozenDropTarget, NextSiblingDialog, TaskDetailDialog,
    TaskPickConfirmDialog, frozen_drop_detail_text, frozen_drop_target,
    wants_frozen_drop,
)

_ROOT = Path("/proj/alpha")
RID = "7f3a2c1d"
STANDIN = 4242
TARGET = FrozenDropTarget(pane_id="%own", record_id=RID, standin_pid=STANDIN)


def _info(task_id, status="Ready", title=None, plan=None, body="body"):
    return TaskInfo(task_id=task_id, task_file=f"aitasks/t{task_id}_x.md",
                    title=title or f"task {task_id}", priority="medium",
                    effort="low", issue_type="bug", status=status, body=body,
                    plan_content=plan)


def _snap(pane_id="%own", *, frozen=True, record=RID, pid=STANDIN,
          window_name="agent-pick-41_2"):
    return SimpleNamespace(
        pane=SimpleNamespace(pane_id=pane_id, session_name="s1",
                             window_index="1", window_name=window_name,
                             category=PaneCategory.AGENT,
                             frozen_record=record if frozen else "",
                             pane_pid=pid),
        frozen=frozen, frozen_record_id=record if frozen else "")


class _Cache:
    def __init__(self, infos):
        self.infos = infos

    def get_task_id_for_pane(self, pane):
        return pane.window_name.rsplit("-", 1)[-1]

    def invalidate(self, *a):
        pass

    def get_task_info(self, task_id, sess):
        return self.infos.get(task_id)

    def find_next_sibling(self, task_id, sess):
        return ("41_3", "next one", "")

    def get_parent_id(self, task_id):
        return task_id.split("_")[0]

    def find_ready_siblings(self, task_id, sess):
        return [("41_3", "next one", "")]

    def blocking_dependencies(self, info, sess):
        return []


class _Monitor:
    def __init__(self):
        self.tmux_calls = []
        self.killed = []
        #: Scripted `display-message` answers for the startup samples, in order;
        #: the last one repeats.
        self.samples = [(0, f"%55\t555\t0\n")]
        self.option = {"%own": (True, RID)}
        #: `display-message` reads that went through the sync gateway.
        self.sync_samples = []

    def tmux_run(self, args, timeout=5.0):
        self.tmux_calls.append(list(args))
        if args and args[0] == "display-message":
            self.sync_samples.append(list(args))
        return (0, "")

    async def tmux_run_async(self, args, timeout=5.0):
        """The startup samples' gateway: they must never block the UI."""
        self.tmux_calls.append(list(args))
        if args and args[0] == "display-message":
            return self.samples.pop(0) if len(self.samples) > 1 else self.samples[0]
        return (0, "")

    def get_pane_option_sync(self, pane_id, option, timeout=2.0):
        return self.option.get(pane_id, (True, ""))

    def kill_agent_pane_smart(self, pane_id):
        self.killed.append(pane_id)
        return (True, "")

    def get_pane(self, pane_id):
        return None

    def get_pane_window_name_sync(self, pane_id, timeout=2.0):
        return (True, "agent-pick-41_2")

    def get_session_to_project_mapping(self):
        return {"s1": _ROOT}


def _wire(app, snaps, infos):
    app._snapshots = {s.pane.pane_id: s for s in snaps}
    app._task_cache = _Cache(infos)
    app._monitor = _Monitor()
    app._session = "s1"
    app._frozen_sitrep_results = {}
    app._focused_pane_id = "%own"
    app.notes = []
    app.pushed = []
    app.intervals = []
    app.drops = []
    app.notify = lambda msg, severity="information", **kw: app.notes.append(
        (msg, severity))
    app.push_screen = lambda screen, callback=None: app.pushed.append(
        (screen, callback))
    app.call_later = lambda *a, **k: None
    app._refresh_data = lambda *a, **k: None
    app._root_for_snap = lambda snap: _ROOT
    app._poll_frozen_outcome = lambda rid: None
    app.set_interval = lambda secs, fn: app.intervals.append((secs, fn)) or \
        SimpleNamespace(stop=lambda: None)
    return app


def _mini(snaps=None, infos=None):
    app = mm.MiniMonitorApp.__new__(mm.MiniMonitorApp)
    _wire(app, snaps if snaps is not None else [_snap()],
          infos or {"41_2": _info("41_2", "Done"), "1310": _info("1310")})
    app._own_window_pane_ids = frozenset({"%own"})
    app._own_identity_confirmed = True
    app._own_window_index = "1"
    app._project_root = _ROOT
    app._find_own_agent_snapshot = lambda **_: app._snapshots.get("%own")
    return app


def _full(snaps=None, infos=None):
    app = ma.MonitorApp.__new__(ma.MonitorApp)
    _wire(app, snaps if snaps is not None else [_snap()],
          infos or {"41_2": _info("41_2", "Done")})
    app._get_focused_pane_id = lambda: app._focused_pane_id
    return app


class _FakeScreen:
    full_command = "cmd --go"


def _launch_seams(test, module, *, identified=("%55", 555, None),
                  plain=(1234, None)):
    """Patch the pick-screen build and both launchers on ``module``."""
    calls = {"identified": [], "plain": []}

    def _ident(cmd, cfg):
        calls["identified"].append(cmd)
        return identified

    def _plain(cmd, cfg):
        calls["plain"].append(cmd)
        return plain

    for name, value in (("build_pick_screen", lambda *a, **k: _FakeScreen()),
                        ("launch_in_tmux_identified", _ident),
                        ("launch_in_tmux", _plain),
                        ("maybe_spawn_minimonitor", lambda *a: None)):
        p = patch.object(module, name, value)
        p.start()
        test.addCleanup(p.stop)
    return calls


def _cfg():
    return ms.TmuxLaunchConfig(session="s1", window="agent-pick-41_3",
                               new_session=False, new_window=True) \
        if hasattr(ms, "TmuxLaunchConfig") else \
        mm.TmuxLaunchConfig(session="s1", window="agent-pick-41_3",
                            new_session=False, new_window=True)


# -- pure helpers ------------------------------------------------------------


class HelperTests(unittest.TestCase):
    def test_target_from_a_frozen_snapshot(self):
        self.assertEqual(TARGET, frozen_drop_target(_snap()))

    def test_no_target_without_every_field(self):
        for snap in (None, _snap(frozen=False), _snap(record=""),
                     _snap(pid=0), _snap(pid=None), _snap(pane_id="")):
            with self.subTest(snap=snap):
                self.assertIsNone(frozen_drop_target(snap))

    def test_only_the_distinct_element_means_drop(self):
        self.assertTrue(wants_frozen_drop(("pick", False, DROP_FROZEN)))
        self.assertTrue(wants_frozen_drop(("choose", "41", DROP_FROZEN)))
        for result in (None, ("pick", True), ("pick", False),
                       ("pick", True, "kill"), ("column", None),
                       ["pick", False, DROP_FROZEN]):
            with self.subTest(result=result):
                self.assertFalse(wants_frozen_drop(result))

    def test_detail_text_fits_one_narrow_row(self):
        for value in (False, True):
            self.assertLessEqual(len(frozen_drop_detail_text(value)), 28)
        self.assertIn("DELETES", frozen_drop_detail_text(True))


# -- the bare drop keeps its argv --------------------------------------------


class BareDropArgvTests(unittest.TestCase):
    def test_k_and_sitrep_close_dispatch_the_bare_drop(self):
        app = _mini()
        workers = []

        def run_worker(work, **kw):
            workers.append(kw)
            asyncio.run(work)

        app.run_worker = run_worker
        app._drop_frozen(_snap())
        self.assertEqual([{"name": "frozen_drop", "group": "frozen-ops",
                           "exclusive": False, "exit_on_error": False}],
                         workers)
        (run_shell,) = [c for c in app._monitor.tmux_calls if c[0] == "run-shell"]
        self.assertTrue(run_shell[-1].endswith(f" drop {RID}"), run_shell)
        self.assertNotIn("--expect", run_shell[-1])

    def test_the_pick_flows_dispatch_the_bound_drop(self):
        app = _mini()
        self.assertTrue(asyncio.run(app._drop_frozen_record(RID, expect=TARGET)))
        (run_shell,) = [c for c in app._monitor.tmux_calls if c[0] == "run-shell"]
        self.assertTrue(run_shell[-1].endswith(
            f" drop {RID} --expect-pane %own --expect-standin-pid {STANDIN}"),
            run_shell)


# -- the drop dispatch stays off the event loop ---------------------------------


class _SlowMonitor(_Monitor):
    """`_Monitor` whose detached dispatch can be slow, gated, blocking or
    failing — and whose SYNC gateway is a trip-wire for a `run-shell`."""

    def __init__(self, *, delay=0.0, block=0.0, rc=0):
        super().__init__()
        self.delay, self.block, self.rc = delay, block, rc
        self.gate: "asyncio.Event | None" = None

    def tmux_run(self, args, timeout=5.0):
        if args and args[0] == "run-shell":
            raise AssertionError("drop dispatched through the sync gateway")
        return super().tmux_run(args, timeout)

    async def tmux_run_async(self, args, timeout=5.0):
        if not (args and args[0] == "run-shell"):
            return await super().tmux_run_async(args, timeout)
        self.tmux_calls.append(list(args))
        if self.block:
            time.sleep(self.block)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.gate is not None:
            await self.gate.wait()
        return (self.rc, "")


class DropDispatchOffLoopTests(unittest.TestCase):
    def _app(self, **monitor):
        app = _mini()
        app._monitor = _SlowMonitor(**monitor)
        app.events = []
        app.notify = lambda msg, severity="information", **kw: (
            app.notes.append((msg, severity)),
            app.events.append(("notify", msg)))
        app._poll_frozen_outcome = lambda rid: app.events.append(("poll", rid))
        return app

    def test_the_loop_stays_responsive_while_the_drop_is_dispatched(self):
        app = self._app(delay=0.25)
        late = heartbeat_lateness(
            lambda: app._drop_frozen_record(RID, expect=TARGET))
        self.assertLess(late, 0.1, "the drop's dispatch blocked the loop")
        self.assertIn(("poll", RID), app.events)

    def test_the_harness_detects_a_blocked_loop(self):
        """Control: the same dispatch blocking like a sync call is caught."""
        app = self._app(block=0.25)
        late = heartbeat_lateness(
            lambda: app._drop_frozen_record(RID, expect=None))
        self.assertGreaterEqual(late, 0.2)

    def test_dropping_and_the_poll_only_after_the_dispatch_succeeded(self):
        app = self._app()

        async def run():
            app._monitor.gate = asyncio.Event()
            task = asyncio.create_task(
                app._drop_frozen_record(RID, expect=None))
            await asyncio.sleep(0.01)
            self.assertEqual(1, len(app._monitor.tmux_calls), "in flight")
            self.assertEqual([], app.events, "toast or poll before the reply")
            app._monitor.gate.set()
            return await task

        self.assertTrue(asyncio.run(run()))
        self.assertEqual([("notify", "Dropping…"), ("poll", RID)], app.events)

    def test_a_refused_dispatch_reports_and_polls_nothing(self):
        app = self._app(rc=1)
        self.assertFalse(asyncio.run(app._drop_frozen_record(RID, expect=None)))
        self.assertEqual([("Could not dispatch the drop", "error")], app.notes)
        self.assertNotIn(("poll", RID), app.events)

    def test_k_hands_the_drop_to_a_worker_and_never_calls_sync_tmux(self):
        app = self._app()
        workers = []

        def run_worker(work, **kw):
            workers.append(kw["name"])
            asyncio.run(work)

        app.run_worker = run_worker
        app._drop_frozen(_snap())   # the sync gateway would raise
        self.assertEqual(["frozen_drop"], workers)
        self.assertEqual(1, len(app._monitor.tmux_calls))
        self.assertEqual([("notify", "Dropping…"), ("poll", RID)], app.events)

    def test_a_drop_whose_worker_cannot_be_scheduled_reports_it(self):
        app = self._app()
        captured = []

        def run_worker(work, **kw):
            captured.append(work)
            raise RuntimeError("worker could not be scheduled")

        app.run_worker = run_worker
        app._drop_frozen(_snap())   # must not raise into the UI handler
        self.assertEqual([("Could not dispatch the drop", "error")], app.notes)
        self.assertEqual([], app._monitor.tmux_calls)
        self.assertNotIn(("poll", RID), app.events)
        self.assertEqual(inspect.CORO_CLOSED,
                         inspect.getcoroutinestate(captured[0]))


# -- every call to a now-async dispatch is awaited -------------------------------

#: The dispatch/poll methods that are coroutines. A call that is neither awaited
#: nor handed to a scheduler gets a coroutine back, which is truthy: `if
#: self._drop_frozen_record(...)` would report "dispatched" and run nothing.
ASYNC_DISPATCH = frozenset({
    "_drop_frozen_record", "_run_frozen_detached", "_run_frozen_detached_batch",
    "_start_fleet_batch", "_poll_census_outcome",
})
_SCHEDULERS = frozenset({"_run_frozen_worker", "run_worker", "create_task"})


def _is_scheduler(func: ast.AST) -> bool:
    if isinstance(func, ast.Attribute):
        if func.attr in _SCHEDULERS:
            return True
        return (func.attr == "run" and isinstance(func.value, ast.Name)
                and func.value.id == "asyncio")
    return isinstance(func, ast.Name) and func.id in _SCHEDULERS


def scan_async_dispatch_calls(root: Path):
    """``(sites, unawaited)``: every call site per name, and the bad ones.

    Every file under ``root`` is searched, but only one whose text names an
    audited method is parsed: a call ``x.<name>(…)`` always contains the name's
    text, so the prefilter cannot skip a call site (it keeps the audit cheap —
    today one module of several hundred matches).
    """
    sites = {name: [] for name in ASYNC_DISPATCH}
    unawaited = []
    for path in sorted(root.rglob("*.py")):
        source = path.read_text()
        if not any(name in source for name in ASYNC_DISPATCH):
            continue
        tree = ast.parse(source, filename=str(path))
        parents = {child: node for node in ast.walk(tree)
                   for child in ast.iter_child_nodes(node)}
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr in ASYNC_DISPATCH):
                continue
            where = f"{path.relative_to(root)}:{node.lineno}"
            sites[node.func.attr].append(where)
            parent = parents.get(node)
            awaited = isinstance(parent, ast.Await)
            scheduled = (isinstance(parent, ast.Call) and parent.args
                         and parent.args[0] is node
                         and _is_scheduler(parent.func))
            if not (awaited or scheduled):
                unawaited.append(f"{where} {node.func.attr}")
    return sites, unawaited


class AwaitedCallSitesTests(unittest.TestCase):
    SCRIPTS = REPO_ROOT / ".aitask-scripts"

    def test_every_call_is_awaited_or_scheduled(self):
        sites, unawaited = scan_async_dispatch_calls(self.SCRIPTS)
        self.assertEqual([], unawaited)
        # Not vacuous: each name still has a call site the scan reached.
        for name, found in sorted(sites.items()):
            with self.subTest(name=name):
                self.assertTrue(found, f"no call site of {name} found")

    def test_the_worker_helper_hands_its_work_straight_to_run_worker(self):
        tree = ast.parse((self.SCRIPTS / "monitor" / "monitor_shared.py")
                         .read_text())
        (helper,) = [n for n in ast.walk(tree)
                     if isinstance(n, ast.FunctionDef)
                     and n.name == "_run_frozen_worker"]
        handed = [n for n in ast.walk(helper)
                  if isinstance(n, ast.Call)
                  and isinstance(n.func, ast.Attribute)
                  and n.func.attr == "run_worker"
                  and n.args and isinstance(n.args[0], ast.Name)
                  and n.args[0].id == "work"]
        self.assertEqual(1, len(handed))

    def test_the_scan_flags_an_unawaited_call(self):
        """Control: the shape this guards against is caught."""
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "bad.py").write_text(
                "class X:\n"
                "    def k(self):\n"
                "        if self._drop_frozen_record('id', expect=None):\n"
                "            return 'dispatched'\n"
                "    async def ok(self):\n"
                "        await self._drop_frozen_record('id', expect=None)\n"
                "        self.run_worker(self._start_fleet_batch(1, 2, 3, 4))\n"
                "        self.run_worker(name=self._start_fleet_batch(1))\n")
            sites, unawaited = scan_async_dispatch_calls(Path(tmp))
        self.assertEqual(["bad.py:3 _drop_frozen_record",
                          "bad.py:8 _start_fleet_batch"], unawaited)
        self.assertEqual(2, len(sites["_drop_frozen_record"]))


# -- startup evidence ----------------------------------------------------------


class DropOutcomePollTests(unittest.TestCase):
    """The monitors' detached-drop poll reads the store STRICTLY (t2495).

    Through `SessionsView` an unreadable store was an empty one, so the
    record read as gone and the toast said "dropped" for a drop that may never
    have happened. Driven over REAL store files, as the poll reads them.
    """

    def setUp(self):
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = Path(self._tmp.name) / "agent_sessions.json"
        env = ms.agent_sessions.SESSIONS_ENV
        prev = os.environ.get(env)
        os.environ[env] = str(self.store)
        self.addCleanup(lambda: os.environ.pop(env, None) if prev is None
                        else os.environ.__setitem__(env, prev))

    def _poll(self, ticks_n):
        app = ma.MonitorApp.__new__(ma.MonitorApp)
        toasts = []
        app.notify = lambda message, **kw: toasts.append(message)
        app.call_later = lambda *a, **k: None
        ticks = []
        app.set_interval = lambda interval, fn: (
            ticks.append(fn) or SimpleNamespace(stop=lambda: None))
        app._poll_frozen_outcome(RID)
        for _ in range(ticks_n):
            ticks[0]()
        return toasts

    def _ceiling_ticks(self):
        # Exactly the ticks that reach the ceiling: the fake timer cannot stop.
        return round(ms.agent_sessions.DROP_OBSERVE_CEILING
                     / ms._FROZEN_POLL_INTERVAL)

    def _assert_pending_then_unknown(self):
        self.assertEqual([], self._poll(5))
        toasts = self._poll(self._ceiling_ticks())
        self.assertEqual(1, len(toasts))
        self.assertIn("unknown", toasts[0])
        self.assertNotIn("dropped", toasts[0])

    def test_malformed_store_is_not_a_drop(self):
        self.store.write_text("{not json")
        self._assert_pending_then_unknown()

    def test_invalid_bytes_are_not_a_drop(self):
        self.store.write_bytes(b"\xff\xfe{")
        self._assert_pending_then_unknown()

    def test_a_missing_store_is_not_a_drop(self):
        self._assert_pending_then_unknown()

    def test_a_blank_store_is_not_a_drop(self):
        self.store.write_text("")
        self._assert_pending_then_unknown()

    def test_a_readable_empty_store_is_the_drop(self):
        self.store.write_text('{"version": 1, "sessions": []}')
        toasts = self._poll(1)
        self.assertEqual(1, len(toasts))
        self.assertIn("dropped", toasts[0])


class StartupEvidenceTests(unittest.TestCase):
    TICKS = int(ms._STARTUP_DWELL / ms._STARTUP_SAMPLE)

    def _start(self, launched=("%55", 555), samples=None):
        app = _mini()
        if samples is not None:
            app._monitor.samples = samples
        app._drop_after_startup(launched, "41_3", TARGET)
        return app

    def _drive(self, app):
        results = []
        (_secs, tick), = app.intervals
        for _ in range(self.TICKS + 2):
            results.append(asyncio.run(tick()))
        self.assertEqual([], app._monitor.sync_samples,
                         "startup samples go through the async gateway")
        return results

    def _dispatched(self, app):
        return [c for c in app._monitor.tmux_calls if c[0] == "run-shell"]

    def test_good_samples_through_the_dwell_then_the_bound_drop(self):
        app = self._start()
        self.assertEqual(ms._STARTUP_SAMPLE, app.intervals[0][0])
        results = self._drive(app)
        self.assertEqual(["wait"] * (self.TICKS - 1) + ["dispatched", "done",
                                                         "done"], results)
        samples = [c for c in app._monitor.tmux_calls
                   if c[0] == "display-message"]
        self.assertEqual(self.TICKS + 1, len(samples), "dwell + final recheck")
        self.assertEqual(["display-message", "-p", "-t", "%55",
                          "#{pane_id}\t#{pane_pid}\t#{pane_dead}"], samples[0])
        (run_shell,) = self._dispatched(app)
        self.assertIn(f"--expect-pane %own --expect-standin-pid {STANDIN}",
                      run_shell[-1])

    def _assert_not_running(self, samples):
        app = self._start(samples=samples)
        results = self._drive(app)
        self.assertIn("not_running", results)
        self.assertEqual([], self._dispatched(app))
        self.assertTrue(any("frozen agent kept" in n for n, _s in app.notes),
                        app.notes)

    def test_pane_gone_mid_dwell(self):
        self._assert_not_running([(0, "%55\t555\t0\n")] * 3 + [(1, "")])

    def test_pane_replaced_or_pid_changed(self):
        self._assert_not_running([(0, "%55\t555\t0\n"), (0, "%other\t555\t0\n")])
        self._assert_not_running([(0, "%55\t555\t0\n"), (0, "%55\t556\t0\n")])

    def test_pane_dead(self):
        self._assert_not_running([(0, "%55\t555\t1\n")])

    def test_malformed_sample(self):
        self._assert_not_running([(0, "%55\t555\n")])

    def test_failing_final_recheck(self):
        self._assert_not_running([(0, "%55\t555\t0\n")] * self.TICKS
                                 + [(1, "")])

    def test_real_timer_with_a_yielding_gateway_dispatches_the_drop(self):
        """The tick under a real Textual interval, with reads that yield.

        `Timer.stop()` cancels the task running the callback, so a tick that
        stopped the timer before awaiting its final read was cancelled at that
        await and never dispatched (t2528 review). The direct-call tests above
        cannot see it: their timer is a stub and their reads never yield."""

        class _YieldingMonitor:
            def __init__(self):
                self.reads = 0

            async def tmux_run_async(self, args, timeout=5.0):
                await asyncio.sleep(0.005)
                self.reads += 1
                return (0, "%55\t555\t0\n")

        class _Host(App):
            _drop_after_startup = ms.AgentMarksMixin._drop_after_startup
            _startup_tick = ms.AgentMarksMixin._startup_tick
            _startup_sample_ok = ms.AgentMarksMixin._startup_sample_ok

            def __init__(self):
                super().__init__()
                self._monitor = _YieldingMonitor()
                self.dispatched = []
                self.warnings = []

            def compose(self) -> ComposeResult:
                yield Label("host")

            def notify(self, message, **kw):
                self.warnings.append(message)

            def _frozen_drop_veto(self, target):
                return ""

            async def _drop_frozen_record(self, record_id, *, expect=None):
                # The dispatch is awaited now. Yield BEFORE recording: a tick
                # that stopped its timer before this await finished would be
                # cancelled here, and nothing would be recorded.
                await asyncio.sleep(0.05)
                self.dispatched.append((record_id, expect))
                return True

        async def runner():
            app = _Host()
            with patch.object(ms, "_STARTUP_SAMPLE", 0.02), \
                 patch.object(ms, "_STARTUP_DWELL", 0.1):
                async with app.run_test() as pilot:
                    app._drop_after_startup(("%55", 555), "41_3", TARGET)
                    for _ in range(100):
                        await pilot.pause(0.02)
                        if app.dispatched or app.warnings:
                            break
                    await pilot.pause(0.1)  # a stopped timer ticks no more
            return app

        app = _run(runner())
        self.assertEqual([(RID, TARGET)], app.dispatched, app.warnings)
        self.assertEqual([], app.warnings)
        self.assertEqual(6, app._monitor.reads, "5 dwell samples + 1 recheck")

    def test_unidentified_launch_drops_nothing(self):
        for launched in (None, (None, None), (None, 555), ("%55", None), ("new", 555),
                         ("%55", 0)):
            with self.subTest(launched=launched):
                app = self._start(launched=launched)
                self.assertEqual([], app.intervals)
                self.assertEqual([], self._dispatched(app))
                self.assertIn("frozen agent kept", app.notes[0][0])

    def test_veto_on_a_changed_or_unreadable_stamp(self):
        for option, words in (((True, ""), "no longer frozen"),
                              ((True, "deadbeef"), "no longer frozen"),
                              ((False, ""), "Could not confirm")):
            with self.subTest(option=option):
                app = self._start()
                app._monitor.option["%own"] = option
                self.assertIn("vetoed", self._drive(app))
                self.assertEqual([], self._dispatched(app))
                self.assertTrue(any(words in n for n, _s in app.notes))


# -- minimonitor `p` -------------------------------------------------------------


class PickByNumberDropTests(unittest.TestCase):
    def _open(self, app):
        app.action_pick_task_by_number()
        (_modal, number_cb), = app.pushed
        app.pushed.clear()
        number_cb("1310")
        (screen, cb), = app.pushed
        app.pushed.clear()
        return screen, cb

    def _spy(self, app):
        app.spy = []
        app._launch_pick = lambda tid, root, kill, *, drop_target=None: \
            app.spy.append((tid, kill, drop_target))

    def test_frozen_followed_agent_gets_the_drop_variant(self):
        app = _mini()
        self._spy(app)
        screen, cb = self._open(app)
        self.assertIsInstance(screen, TaskPickConfirmDialog)
        self.assertIsNone(screen._kill_target_label)
        self.assertEqual("t41_2 · Done · agent-pick-41_2",
                         screen._drop_target_label)
        cb(("pick", False, DROP_FROZEN))
        self.assertEqual([("1310", None, TARGET)], app.spy)

    def test_a_kill_payload_never_becomes_a_drop(self):
        for result in (("pick", True), ("pick", False)):
            with self.subTest(result=result):
                app = _mini()
                self._spy(app)
                _screen, cb = self._open(app)
                cb(result)
                self.assertEqual([("1310", None, None)], app.spy)
                self.assertEqual([], app._monitor.killed)

    def test_agent_gone_before_confirm_launches_without_drop(self):
        app = _mini()
        self._spy(app)
        _screen, cb = self._open(app)
        app._snapshots.clear()
        cb(("pick", False, DROP_FROZEN))
        self.assertEqual([("1310", None, None)], app.spy)
        self.assertIn(("Followed agent no longer exists — launching without "
                       "drop", "warning"), app.notes)

    def test_live_followed_agent_gets_no_drop(self):
        app = _mini([_snap(frozen=False)])
        self._spy(app)
        screen, cb = self._open(app)
        self.assertIsNone(screen._drop_target_label)
        cb(("pick", False, DROP_FROZEN))      # a forged result
        self.assertEqual([("1310", None, None)], app.spy)

    def test_unnameable_frozen_instance_gets_no_drop(self):
        app = _mini([_snap(pid=0)])
        self._spy(app)
        screen, cb = self._open(app)
        self.assertIsNone(screen._drop_target_label)
        self.assertIsNone(screen._kill_target_label)
        cb(("pick", False, DROP_FROZEN))
        self.assertEqual([("1310", None, None)], app.spy)


# -- `n`, both apps ------------------------------------------------------------


class NextFlowTests(unittest.TestCase):
    """`n` on a frozen agent, run on both apps with ``subTest``.

    One concrete class rather than a test-carrying base with two subclasses:
    checking the same flow on minimonitor and on monitor is the point, and
    `test_collection_structure` forbids inherited test methods.
    """

    FLOWS = (
        ("minimonitor", lambda: mm, lambda: _mini(), "action_pick_next_for_own"),
        ("monitor", lambda: ma, lambda: _full(), "action_pick_next_sibling"),
    )

    def _each(self):
        for name, module, make, action in self.FLOWS:
            with self.subTest(app=name):
                app = make()
                calls = _launch_seams(self, module())
                getattr(app, action)()
                (dialog, cb), = app.pushed
                app.pushed.clear()
                app._drop_after_startup = (
                    lambda launched, label, target, _a=app:
                    _a.drops.append((launched, label, target)))
                yield module(), app, calls, dialog, cb

    @staticmethod
    def _confirm_launch(app):
        (_screen, on_pick), = app.pushed
        app.pushed.clear()
        on_pick(_cfg())

    def test_frozen_done_child_is_never_promised_a_kill(self):
        for _m, _app, _calls, dialog, _cb in self._each():
            self.assertIsInstance(dialog, NextSiblingDialog)
            self.assertTrue(dialog.current_is_frozen)
            self.assertTrue(dialog.offers_frozen_drop)
            self.assertNotIn("killed", dialog._status_text())
            self.assertIn("kept unless dropped", dialog._status_text())

    def test_ticked_pick_drops_only_after_the_launch(self):
        for _m, app, calls, _dialog, cb in self._each():
            cb(("pick", "41_3", DROP_FROZEN))
            self.assertEqual([], app.drops, "nothing before the launch")
            self._confirm_launch(app)
            self.assertEqual(["cmd --go"], calls["identified"])
            self.assertEqual([], calls["plain"])
            self.assertEqual([(("%55", 555), "41_3", TARGET)], app.drops)
            self.assertEqual([], app._monitor.killed)

    def test_ticked_choose_route_forwards_the_drop(self):
        for _m, app, _calls, _dialog, cb in self._each():
            cb(("choose", "41", DROP_FROZEN))
            (_chooser, picked), = app.pushed
            app.pushed.clear()
            picked("41_3")
            self._confirm_launch(app)
            self.assertEqual([(("%55", 555), "41_3", TARGET)], app.drops)

    def test_unticked_neither_kills_nor_drops(self):
        for _m, app, calls, _dialog, cb in self._each():
            cb(("pick", "41_3"))
            self._confirm_launch(app)
            self.assertEqual([], app.drops)
            self.assertEqual([], app._monitor.killed)
            self.assertEqual(["cmd --go"], calls["plain"])

    def test_launch_error_drops_nothing(self):
        for module, app, _calls, _dialog, cb in self._each():
            cb(("pick", "41_3", DROP_FROZEN))
            with patch.object(module, "launch_in_tmux_identified",
                              lambda c, cfg: (None, None, "boom")):
                self._confirm_launch(app)
            self.assertEqual([], app.drops)
            self.assertTrue(any("Launch failed" in n for n, _s in app.notes))


# -- result consumers: every one indexes, none unpacks (result_unpack_audit) -----


class ResultUnpackAuditTests(unittest.TestCase):
    """Post-phase mitigation `result_unpack_audit`: a 2-tuple unpack of a
    dialog result would crash on a ticked drop. Static half: no consumer of a
    pick-dialog result in either app unpacks it. Dynamic half: the flow tests
    above feed every consumer both shapes."""

    def test_no_two_tuple_unpack_of_a_dialog_result(self):
        import re
        for path in (REPO_ROOT / ".aitask-scripts/monitor/monitor_app.py",
                     REPO_ROOT / ".aitask-scripts/monitor/minimonitor_app.py"):
            text = path.read_text(encoding="utf-8")
            hits = re.findall(r"^\s*action,\s*payload\s*=\s*result\s*$", text,
                              re.M)
            self.assertEqual([], hits, path.name)


# -- rendered dialogs ------------------------------------------------------------


def _flat(app):
    text = "".join(" " if "▀" <= ch <= "▟" else ch
                   for ch in "\n".join(s.text for s in
                                       app.screen._compositor.render_strips()))
    return " ".join(text.split())


def _rows(app, region):
    strips = app.screen._compositor.render_strips()
    out = []
    for y in range(region.y, region.y + region.height):
        if 0 <= y < len(strips):
            out.append(strips[y].text[region.x:region.x + region.width])
    # The scrollbar's block glyphs sit at the end of each row; dropped like
    # `_flat` drops the dialog's chrome, so a wrapped phrase stays one phrase.
    text = "".join(" " if "▀" <= ch <= "▟" else ch for ch in " ".join(out))
    return " ".join(text.split())


LONG = ("a very long task title that wraps over several rows in the narrow "
        "minimonitor companion pane, for the fit test")


class _PickHost(App):
    def __init__(self, *, drop=True, status="Done", plan=None, title=LONG,
                 narrow=True):
        super().__init__()
        self.kw = dict(drop=drop, status=status, plan=plan, title=title,
                       narrow=narrow)
        self.result = "unset"

    def compose(self) -> ComposeResult:
        yield Label("host")

    def on_mount(self):
        kw = self.kw
        extra = ({"drop_target_label": "t41_2 · Done · agent-pick-41_2",
                  "drop_badge": "drop ok, triage"} if kw["drop"]
                 else {"kill_target_label": "t41_2 · Done · agent-pick-41_2"})
        self.push_screen(
            TaskPickConfirmDialog(
                _info("1310", kw["status"], title=kw["title"], plan=kw["plan"]),
                already_running="⚠ t1310 is already running in this session, "
                                "window 3:agent-pick-1310",
                blocking=[], narrow=kw["narrow"], **extra),
            lambda r: setattr(self, "result", r))


class _SibHost(App):
    def __init__(self, *, frozen=True, offer=True, narrow=True, title=LONG):
        super().__init__()
        self.kw = dict(frozen=frozen, offer=offer, narrow=narrow, title=title)
        self.result = "unset"

    def compose(self) -> ComposeResult:
        yield Label("host")

    def on_mount(self):
        kw = self.kw
        self.push_screen(
            NextSiblingDialog(
                "41_2", kw["title"], "Done", "41_3", "suggested " + kw["title"],
                "41", narrow=kw["narrow"],
                current_frozen_label=("t41_2 · agent-pick-41_2"
                                      if kw["frozen"] else None),
                frozen_badge="drop ok" if kw["frozen"] else "",
                offer_drop=kw["offer"]),
            lambda r: setattr(self, "result", r))


def _run(coro):
    return asyncio.run(coro)


class DialogResultTests(unittest.TestCase):
    def test_pick_dialog_drop_box_is_unticked_and_adds_the_element(self):
        async def runner():
            for tick, want in ((False, ("pick", False)),
                               (True, ("pick", False, DROP_FROZEN))):
                app = _PickHost()
                async with app.run_test(size=(40, 50)) as pilot:
                    await pilot.pause()
                    box = app.screen.query_one("#pick-drop", Checkbox)
                    self.assertFalse(box.value)
                    self.assertIn("keeps its captured output", _flat(app))
                    if tick:
                        box.value = True
                        await pilot.pause()
                        self.assertIn("DELETES its capture", _flat(app))
                    app.screen.query_one("#btn-pick-ok", Button).press()
                    await pilot.pause()
                self.assertEqual(want, app.result)
        _run(runner())

    def test_kill_and_drop_are_exclusive(self):
        with self.assertRaises(ValueError):
            TaskPickConfirmDialog(_info("1"), kill_target_label="a",
                                  drop_target_label="b")

    def test_sibling_dialog_actions_carry_the_drop(self):
        async def runner():
            for button, tick, want in (
                    ("#btn-pick-suggested", False, ("pick", "41_3")),
                    ("#btn-pick-suggested", True, ("pick", "41_3", DROP_FROZEN)),
                    ("#btn-choose-sibling", True, ("choose", "41", DROP_FROZEN)),
                    ("#btn-choose-sibling", False, ("choose", "41"))):
                app = _SibHost()
                async with app.run_test(size=(40, 50)) as pilot:
                    await pilot.pause()
                    flat = _flat(app)
                    self.assertNotIn("will be killed", flat)
                    self.assertIn("kept unless dropped", flat)
                    box = app.screen.query_one("#next-sib-drop", Checkbox)
                    self.assertFalse(box.value)
                    box.value = tick
                    await pilot.pause()
                    app.screen.query_one(button, Button).press()
                    await pilot.pause()
                self.assertEqual(want, app.result)
        _run(runner())

    def test_unnameable_frozen_instance_is_kept_without_a_box(self):
        async def runner():
            app = _SibHost(offer=False)
            async with app.run_test(size=(40, 50)) as pilot:
                await pilot.pause()
                self.assertEqual([], list(app.screen.query("#next-sib-drop")))
                flat = _flat(app)
                self.assertIn("drop it with k", flat)
                self.assertNotIn("will be killed", flat)
        _run(runner())

    def test_wide_sibling_dialog_still_says_kill_for_a_live_done_pane(self):
        async def runner():
            app = _SibHost(frozen=False, narrow=False, title="short")
            async with app.run_test(size=(120, 40)) as pilot:
                await pilot.pause()
                self.assertIn("Current agent pane will be killed (task is Done)",
                              _flat(app))
                self.assertEqual([], list(app.screen.query("#next-sib-drop")))
        _run(runner())


class InitialFocusTests(unittest.TestCase):
    """Enter on an untouched dialog picks, never ticks the drop (t2528 review).

    The default AUTO_FOCUS would land on the first focusable widget: the narrow
    sibling body scroll (Enter did nothing) or the wide frozen dialog's drop
    checkbox (Enter ticked the destructive box)."""

    SIZES = {True: (40, 20), False: (120, 40)}

    def test_enter_from_the_initial_state_picks_the_suggested_sibling(self):
        async def runner():
            for narrow in (True, False):
                for frozen in (True, False):
                    with self.subTest(narrow=narrow, frozen=frozen):
                        app = _SibHost(frozen=frozen, narrow=narrow)
                        async with app.run_test(
                                size=self.SIZES[narrow]) as pilot:
                            await pilot.pause()
                            self.assertEqual("btn-pick-suggested",
                                             app.focused.id)
                            await pilot.press("enter")
                            await pilot.pause()
                        self.assertEqual(("pick", "41_3"), app.result)
        _run(runner())

    def test_tab_still_reaches_the_body_and_the_drop_box(self):
        async def runner():
            for narrow in (True, False):
                with self.subTest(narrow=narrow):
                    app = _SibHost(narrow=narrow)
                    async with app.run_test(size=self.SIZES[narrow]) as pilot:
                        await pilot.pause()
                        seen = set()
                        for _ in range(8):
                            await pilot.press("tab")
                            await pilot.pause()
                            seen.add(app.focused.id if app.focused else None)
                        self.assertIn("next-sib-drop", seen)
                        if narrow:
                            self.assertIn("next-sib-body", seen)
                        box = app.screen.query_one("#next-sib-drop", Checkbox)
                        self.assertFalse(box.value, "tabbing ticks nothing")
        _run(runner())

    def test_enter_on_the_pick_confirmation_never_drops(self):
        async def runner():
            app = _PickHost()
            async with app.run_test(size=(40, 20)) as pilot:
                await pilot.pause()
                self.assertEqual("btn-pick-ok", app.focused.id)
                await pilot.press("enter")
                await pilot.pause()
            self.assertEqual(("pick", False), app.result)
        _run(runner())


class PlanToggleTests(unittest.TestCase):
    def test_i_dialog_swaps_its_one_markdown(self):
        class _Host(App):
            def compose(self):
                yield Label("host")

            def on_mount(self):
                self.push_screen(TaskDetailDialog(
                    _info("7", plan="PLANTEXT", body="BODYTEXT")))

        async def runner():
            app = _Host()
            async with app.run_test(size=(100, 40)) as pilot:
                await pilot.pause()
                scroll = app.screen.query_one("#task-detail-scroll",
                                              VerticalScroll)
                for want in ("PLANTEXT", "BODYTEXT"):
                    await pilot.press("p")
                    await pilot.pause()
                    self.assertEqual(1, len(scroll.children))
                    self.assertIsInstance(scroll.children[0], Markdown)
                    self.assertIn(want, _flat(app))
        _run(runner())

    def test_pick_dialog_keeps_its_decision_lines_across_toggles(self):
        async def runner():
            app = _PickHost(plan="PLANTEXT", title="short")
            async with app.run_test(size=(40, 50)) as pilot:
                await pilot.pause()
                for want in ("PLANTEXT", "body"):
                    await pilot.press("p")
                    await pilot.pause()
                    decision = app.screen.query_one("#pick-decision")
                    ids = [w.id for w in decision.children]
                    self.assertEqual(["pick-eligibility", "pick-running",
                                      "pick-frozen"], ids)
                    self.assertIn(want, _flat(app))
                    self.assertIn("not Ready to pick", _flat(app))
        _run(runner())


# -- narrow fit (post-phase mitigation `nextsib_narrow_fit_test`) -----------------


class NarrowFitTests(unittest.TestCase):
    SIZES = ((40, 16), (40, 20), (40, 50))

    def _assert_inside(self, app, dialog_id):
        dialog = app.screen.query_one(dialog_id).region
        for w in app.screen.query("Button, Checkbox"):
            r = w.region
            self.assertTrue(dialog.x <= r.x and r.right <= dialog.right
                            and dialog.y <= r.y and r.bottom <= dialog.bottom,
                            f"{w!r} {r} outside {dialog}")

    def _assert_body_and_dock(self, app, dialog_id, scroll_id, dock_id):
        dialog = app.screen.query_one(dialog_id)
        self.assertEqual([scroll_id, dock_id],
                         ["#" + c.id for c in dialog.children])
        scroll = app.screen.query_one(scroll_id).region
        dock = app.screen.query_one(dock_id).region
        self.assertGreaterEqual(scroll.height, 3)
        self.assertFalse(scroll.overlaps(dock), f"{scroll} overlaps {dock}")

    async def _walk(self, app, pilot, scroll_id, lines):
        """Focus the body from the armed button, `home`, then reveal each
        decision line in turn IN THE SCROLL REGION'S OWN ROWS."""
        await pilot.press("shift+tab")
        await pilot.pause()
        focused = app.screen.focused
        while focused is not None and "#" + (focused.id or "") != scroll_id:
            await pilot.press("shift+tab")
            await pilot.pause()
            focused = app.screen.focused
        self.assertIsNotNone(focused, "body scroll reachable by keyboard")
        await pilot.press("home")
        await pilot.pause()
        region = app.screen.query_one(scroll_id).region
        for needle in lines:
            for _ in range(30):
                if needle in _rows(app, region):
                    break
                await pilot.press("down")
                await pilot.pause()
            self.assertIn(needle, _rows(app, region), f"{needle!r} never shown")

    def test_pick_dialog(self):
        async def runner():
            for size in self.SIZES:
                for plan_view in (False, True):
                    with self.subTest(size=size, plan=plan_view):
                        app = _PickHost(plan="PLANTEXT")
                        async with app.run_test(size=size) as pilot:
                            await pilot.pause()
                            if plan_view:
                                await pilot.press("p")
                                await pilot.pause()
                            self._assert_inside(app, "#task-detail-dialog")
                            self._assert_body_and_dock(
                                app, "#task-detail-dialog",
                                "#task-detail-scroll", "#pick-bottom-dock")
                            app.screen.query_one("#pick-drop", Checkbox).value = True
                            await pilot.pause()
                            flat = _flat(app)
                            for needle in ("drop frozen agent",
                                           "DELETES its capture",
                                           "Launch anyway"):
                                self.assertIn(needle, flat)
                            app.screen.query_one("#btn-pick-ok", Button).focus()
                            await self._walk(app, pilot, "#task-detail-scroll", (
                                "not Ready to pick", "already running",
                                "frozen: t41_2", "sitrep: drop ok",
                                "t1310: a very long"))
                            self.assertIn("Launch anyway", _flat(app))
        _run(runner())

    def test_sibling_dialog(self):
        async def runner():
            for size in self.SIZES:
                for frozen in (True, False):
                    with self.subTest(size=size, frozen=frozen):
                        app = _SibHost(frozen=frozen)
                        async with app.run_test(size=size) as pilot:
                            await pilot.pause()
                            self._assert_inside(app, "#next-sib-dialog")
                            self._assert_body_and_dock(
                                app, "#next-sib-dialog", "#next-sib-body",
                                "#next-sib-bottom-dock")
                            flat = _flat(app)
                            self.assertIn("Pick t41_3", flat)
                            if frozen:
                                app.screen.query_one(
                                    "#next-sib-drop", Checkbox).value = True
                                await pilot.pause()
                                flat = _flat(app)
                                self.assertIn("DELETES its capture", flat)
                                self.assertIn("drop frozen agent", flat)
                            app.screen.query_one(
                                "#btn-pick-suggested", Button).focus()
                            lines = ["Current:", "Suggested:"]
                            if frozen:
                                lines.append("Frozen: t41_2")
                            await self._walk(app, pilot, "#next-sib-body", lines)
                            self.assertIn("Pick t41_3", _flat(app))
        _run(runner())

    def test_wide_pick_dialog_keeps_its_order(self):
        async def runner():
            app = _PickHost(narrow=False, title="short")
            async with app.run_test(size=(120, 40)) as pilot:
                await pilot.pause()
                dialog = app.screen.query_one("#task-detail-dialog")
                self.assertEqual(
                    ["task-detail-header", "task-detail-meta",
                     "task-detail-scroll", "pick-bottom-dock"],
                    [c.id for c in dialog.children])
                self.assertIn("drop frozen agent", _flat(app))
        _run(runner())


if __name__ == "__main__":
    unittest.main(verbosity=2)
