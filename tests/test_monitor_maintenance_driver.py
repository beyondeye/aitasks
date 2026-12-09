#!/usr/bin/env python3
"""Who starts the maintenance pass (t2443).

Three layers, each with its own tests:

* `MonitorClient.job_runner` -- the ownership decision, for every client mode;
* `MaintenanceDriver` -- when a runner starts a pass, from the claim records;
* `AgentMarksMixin._maybe_run_maintenance` -- an app starts one only when the
  decision is ``local``; a replay never does.

No real pass is started here: the driver's spawn is recorded.

Run: python3 tests/test_monitor_maintenance_driver.py
"""

from __future__ import annotations

import asyncio
import inspect
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
REPO_ROOT = TESTS.parent
SCRIPTS = REPO_ROOT / ".aitask-scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "lib"))
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

import maintenance_pass as mp  # noqa: E402
import test_monitor_status_client as cx  # noqa: E402
from monitor import maintenance  # noqa: E402
from monitor import monitor_shared  # noqa: E402
from monitor import status_client as sc  # noqa: E402
from monitor import status_protocol as sp  # noqa: E402
from monitor import status_server as ss  # noqa: E402
from monitor.monitor_shared import AgentMarksMixin  # noqa: E402

JOB = maintenance.JOB


def welcome(jobs=None) -> dict:
    msg = cx.welcome()
    if jobs is not None:
        msg["server"] = dict(msg["server"], jobs=jobs)
    return msg


class JobRunnerTests(cx.ClientCase):
    async def connected(self, jobs):
        srv = await self.scripted()
        srv.hello_reply = welcome(jobs)
        client = self.client()
        await self.started_scripted(client, srv)
        return client, srv

    async def test_server_when_the_job_is_advertised_with_our_identity(self):
        client, _ = await self.connected([{"name": JOB, "identity": "me"}])
        self.assertEqual(client.job_runner(JOB, "me"), "server")

    async def test_local_when_the_identity_differs(self):
        client, _ = await self.connected([{"name": JOB, "identity": "theirs"}])
        self.assertEqual(client.job_runner(JOB, "me"), "local")

    async def test_local_when_the_job_is_not_advertised(self):
        for jobs in (None, [], [{"name": "other", "identity": "me"}]):
            with self.subTest(jobs=jobs):
                await self.asyncTearDown()
                await self.asyncSetUp()
                self._clients, self._servers = [], []
                client, _ = await self.connected(jobs)
                self.assertEqual(client.job_runner(JOB, "me"), "local")

    async def test_none_while_the_first_attempt_is_pending(self):
        client = self.client()
        self.assertIs(client.mode, sc.ClientMode.CONNECTING)
        self.assertEqual(client.job_runner(JOB, "me"), "none")

    async def test_local_when_the_server_is_disabled(self):
        client = self.client(enabled=False)
        await client.start()
        self.assertIs(client.mode, sc.ClientMode.FALLBACK)
        self.assertEqual(client.job_runner(JOB, "me"), "local")

    async def test_local_when_the_server_is_unavailable(self):
        self.ensure.results = [ss.EnsureResult("UNAVAILABLE", reason="no_tmux_server")]
        client = self.client()
        await client.start()
        self.assertEqual(client.job_runner(JOB, "me"), "local")

    async def test_local_after_the_connection_is_lost(self):
        client, srv = await self.connected([{"name": JOB, "identity": "me"}])
        self.assertEqual(client.job_runner(JOB, "me"), "server")
        for writer in srv.writers:
            writer.close()
        await cx.wait_until(lambda: client.mode is sc.ClientMode.FALLBACK)
        self.assertEqual(client.job_runner(JOB, "me"), "local")

    async def test_none_in_replay(self):
        client = self.client(None, replay=cx.FIXTURE, replay_speed=0)
        self.assertEqual(client.job_runner(JOB, "me"), "none")
        await client.start()
        self.assertIs(client.mode, sc.ClientMode.REPLAY)
        self.assertEqual(client.job_runner(JOB, "me"), "none")

    async def test_the_codec_accepts_and_checks_the_jobs_member(self):
        good = welcome([{"name": JOB, "identity": "me"}])
        got = sp.decode(sp.encode(good, direction=sp.SERVER), direction=sp.SERVER)
        self.assertEqual(got["server"]["jobs"], [{"name": JOB, "identity": "me"}])
        for bad in ([{"name": JOB}], [{"name": "", "identity": "x"}], "maintenance"):
            with self.subTest(bad=bad):
                with self.assertRaises(sp.ProtocolError):
                    sp.decode(sp.encode(welcome(bad), direction=sp.SERVER),
                              direction=sp.SERVER)


class ServerAdvertisesTests(cx.ClientCase):
    async def test_a_real_server_advertises_the_job_only_when_it_runs_it(self):
        stores = {"AITASKS_AGENT_SESSIONS_FILE": str(self.root / "c" / "s.json"),
                  "AITASKS_AGENT_MARKS_FILE": str(self.root / "c" / "m.json"),
                  "AITASKS_FROZEN_DIR": str(self.root / "c" / "frozen")}
        with mock.patch.dict(os.environ, stores):
            identity = mp.identity()
            server, _fake, _marks = await self.real_server()
            self.assertNotIn("jobs", server.server_info())
            client = self.client()
            await client.start()
            self.assertIs(client.mode, sc.ClientMode.SERVER)
            self.assertEqual(client.job_runner(JOB, identity), "local")
            await client.close()
            await server.close()

            fake = cx.fx.FakeProducer(self.root)
            server = ss.StatusServer(
                fake, socket_path=self.sock, version=cx.VERSION,
                project_root=self.root, grace=60.0, marks_view=cx.fx.FakeMarks(),
                task_cache=cx.fx.FakeTaskCache(), watchdog_interval=0.02,
                interval_override=1000.0, start_control_client=False,
                hello_timeout=5.0, maintenance_job=True)
            await server.start()
            self._servers.append(server)
            self.assertEqual(server.server_info()["jobs"],
                             [{"name": JOB, "identity": identity}])
            client = self.client()
            await client.start()
            self.assertEqual(client.job_runner(JOB, identity), "server")
            # A subscriber configured for other stores never defers.
            self.assertEqual(client.job_runner(JOB, "0" * 16), "local")
            # The server's driver is inside its startup grace: nothing started.
            self.assertEqual(server._maintenance_driver.started, 0)
            self.assertFalse((self.root / "c").exists())


class FakeProc:
    def __init__(self):
        self.returncode = None


class DriverCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.now = 1000.0
        self.spawned: list = []
        self.sched = {"due_at": None,
                      "sweep_pending": {"marks": False, "sessions": False}}
        self.sched_calls = 0
        self.obs = ({"/r": {"w"}}, {"/r"}, True, {("/r", "w"): [("%1", 7, False)]},
                    {"/r", "/q"})
        self.slept: list = []

    def clock(self):
        return self.now

    def spawn(self, argv):
        self.spawned.append(list(argv))
        self.proc = FakeProc()
        # A pass consumes its observation file.
        path = argv[argv.index("--observed") + 1]
        self.assertTrue(os.path.exists(path))
        os.unlink(path)
        return self.proc

    def schedule(self, key):
        self.sched_calls += 1
        self.keys = getattr(self, "keys", []) + [key]
        if isinstance(self.sched, Exception):
            raise self.sched
        return self.sched

    async def sleep(self, seconds):
        self.slept.append(seconds)

    def driver(self, **kw):
        kw.setdefault("runner", "client")
        kw.setdefault("jitter", 0.0)
        kw.setdefault("grace", 0.0)
        return maintenance.MaintenanceDriver(
            observe=lambda: self.obs, tmux_key=lambda: "k" * 16,
            clock=self.clock, launch=self.spawn, schedule=self.schedule,
            sleep=self.sleep, **kw)


class DriverTests(DriverCase):
    async def test_nothing_inside_the_startup_grace(self):
        d = self.driver(grace=60.0)
        self.assertEqual(await d.tick(), "wait")
        self.now += 59.9
        self.assertEqual(await d.tick(), "wait")
        self.assertEqual(self.sched_calls, 0)
        self.now += 0.2
        self.assertEqual(await d.tick(), "started")

    async def test_default_grace_is_the_startup_grace(self):
        self.assertEqual(maintenance.startup_grace(), 60.0)
        d = maintenance.MaintenanceDriver(
            runner="client", observe=lambda: self.obs, tmux_key=lambda: "k",
            clock=self.clock, launch=self.spawn, schedule=self.schedule)
        self.assertEqual(await d.tick(), "wait")
        self.assertEqual(self.spawned, [])

    async def test_a_due_pass_is_started_with_the_observation(self):
        d = self.driver()
        self.assertEqual(await d.tick(), "started")
        (argv,) = self.spawned
        self.assertEqual(argv[1:3], [str(maintenance.PASS_PY), "run"])
        self.assertEqual(argv[argv.index("--tmux-key") + 1], "k" * 16)
        self.assertEqual(argv[argv.index("--runner") + 1], "client")
        self.assertNotIn("--no-panes", argv)
        self.assertNotIn("--sweep-only", argv)
        roots = [argv[i + 1] for i, a in enumerate(argv) if a == "--root"]
        self.assertEqual(roots, ["/q", "/r"])

    async def test_no_pane_rows_are_declared(self):
        self.obs = self.obs[:3] + (None,) + self.obs[4:]
        d = self.driver(runner="server")
        await d.tick()
        self.assertIn("--no-panes", self.spawned[0])
        self.assertEqual(self.spawned[0][self.spawned[0].index("--runner") + 1], "server")

    async def test_a_pass_in_flight_is_never_stacked(self):
        d = self.driver()
        await d.tick()
        self.now += 30
        self.assertEqual(await d.tick(), "in_flight")
        self.now += 3000
        self.assertEqual(await d.tick(), "in_flight")
        self.assertEqual(len(self.spawned), 1)

    async def test_the_next_pass_waits_for_the_recorded_schedule(self):
        d = self.driver()
        await d.tick()
        self.proc.returncode = 0
        self.sched = dict(self.sched, due_at=self.now + 600.0)
        self.now += 10
        self.assertEqual(await d.tick(), "wait")
        calls = self.sched_calls
        self.now += 580
        self.assertEqual(await d.tick(), "wait")
        self.assertEqual(self.sched_calls, calls)        # armed: no polling
        self.now += 11
        self.assertEqual(await d.tick(), "started")
        self.assertEqual(len(self.spawned), 2)

    async def test_a_runner_that_takes_over_mid_interval_starts_nothing_early(self):
        # Another runner claimed 300 s ago; this driver only now becomes the owner.
        self.sched = dict(self.sched, due_at=self.now + 300.0)
        d = self.driver()
        self.assertEqual(await d.tick(), "wait")
        self.now += 299
        self.assertEqual(await d.tick(), "wait")
        self.assertEqual(self.spawned, [])
        self.now += 1
        self.assertEqual(await d.tick(), "started")

    async def test_without_records_it_falls_back_to_its_own_timer(self):
        # Claims off or unusable: the schedule never reports a due time.
        d = self.driver()
        await d.tick()
        self.proc.returncode = 0
        for step in (10, 300, 289):
            self.now += step
            self.assertEqual(await d.tick(), "wait")
        self.now += 2
        self.assertEqual(await d.tick(), "started")
        self.assertEqual(len(self.spawned), 2)

    async def test_jitter_rechecks_before_starting(self):
        d = self.driver(jitter=5.0)

        async def sleep(seconds):
            self.slept.append(seconds)
            # Another monitor started the pass while this one waited.
            self.sched = dict(self.sched, due_at=self.now + 600.0)
        d._sleep = sleep
        self.assertEqual(await d.tick(), "wait")
        self.assertEqual(len(self.slept), 1)
        self.assertLessEqual(self.slept[0], 5.0)
        self.assertEqual(self.spawned, [])

    async def test_clients_jitter_and_the_server_does_not(self):
        self.assertEqual(self.driver(jitter=None, runner="client")._jitter,
                         maintenance.CLIENT_JITTER)
        self.assertEqual(self.driver(jitter=None, runner="server")._jitter, 0.0)

    async def test_a_schedule_error_never_raises(self):
        self.sched = RuntimeError("boom")
        d = self.driver()
        self.assertEqual(await d.tick(), "error")
        self.assertEqual(self.spawned, [])

    async def test_a_failed_spawn_removes_the_observation_file(self):
        made = []

        def spawn(argv):
            made.append(argv[argv.index("--observed") + 1])
            raise OSError("no python")
        d = self.driver()
        d._launch = spawn
        self.assertEqual(await d.tick(), "error")
        self.assertFalse(os.path.exists(made[0]))


class CancelledLaunchTests(unittest.TestCase):
    """The launch runs in a worker thread that a cancelled tick cannot stop.
    The observation file belongs to that thread until a pass exists, then to
    the pass: nobody else may delete it."""

    def setUp(self):
        self.entered = threading.Event()
        self.release = threading.Event()
        self.paths: list = []
        self.seen: list = []
        self.fail = False

    def launch(self, argv):
        path = argv[argv.index("--observed") + 1]
        self.paths.append(path)
        self.entered.set()
        self.assertTrue(self.release.wait(10))
        # What the pass would find when it opens its input.
        self.seen.append(os.path.exists(path))
        if self.fail:
            raise OSError("no python")
        return FakeProc()

    def driver(self):
        obs = ({"/r": {"w"}}, {"/r"}, True, {("/r", "w"): [("%1", 7, False)]}, {"/r"})
        return maintenance.MaintenanceDriver(
            runner="server", observe=lambda: obs, tmux_key=lambda: "k" * 16,
            launch=self.launch, schedule=lambda key: {"due_at": None},
            jitter=0.0, grace=0.0)

    def _wait(self, cond):
        import time
        end = time.monotonic() + 10
        while not cond() and time.monotonic() < end:
            time.sleep(0.01)
        self.assertTrue(cond())

    def _cleanup_paths(self):
        for path in self.paths:
            try:
                os.unlink(path)
            except OSError:
                pass

    def _cancel_mid_launch(self, d):
        async def go():
            task = asyncio.ensure_future(d.tick())
            await asyncio.to_thread(self.entered.wait, 10)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            # The tick is gone; the launch thread is still paused.
            self.assertTrue(os.path.exists(self.paths[0]))
            self.assertTrue(d.in_flight(), "a paused launch must count as in flight")
            self.assertEqual(await d.tick(), "in_flight")
            self.release.set()
            await asyncio.to_thread(self._wait, lambda: not d._launching)
        asyncio.run(go())

    def test_a_cancelled_tick_leaves_the_file_to_the_pass(self):
        self.addCleanup(self._cleanup_paths)
        d = self.driver()
        self._cancel_mid_launch(d)
        self.assertEqual(self.seen, [True])
        self.assertTrue(os.path.exists(self.paths[0]), "the pass lost its input")
        self.assertEqual(d.started, 1)
        self.assertTrue(d.in_flight())             # the started pass is tracked

    def test_a_cancelled_tick_whose_launch_then_fails_removes_the_file(self):
        self.fail = True
        d = self.driver()
        self._cancel_mid_launch(d)
        self.assertEqual(self.seen, [True])
        self.assertFalse(os.path.exists(self.paths[0]))
        self.assertEqual(d.started, 0)
        self.assertFalse(d.in_flight())

    def test_the_file_is_created_by_the_thread_that_owns_it(self):
        self.addCleanup(self._cleanup_paths)
        self.release.set()
        writers = []
        real = maintenance.write_observation_file

        def write(*a, **kw):
            writers.append(threading.current_thread())
            return real(*a, **kw)
        d = self.driver()
        with mock.patch.object(maintenance, "write_observation_file", write):
            self.assertEqual(asyncio.run(d.tick()), "started")
        self.assertEqual(len(writers), 1)
        self.assertIsNot(writers[0], threading.main_thread())

    def test_work_cancelled_before_its_thread_starts_leaves_no_file(self):
        """Loop shutdown can cancel the queued launch before any thread runs
        it. Nothing was created, so nothing is left without an owner, and the
        driver is not stuck "in flight"."""
        written = []
        d = self.driver()

        async def never_runs(func, *args):
            if getattr(func, "__name__", "") != "_launch_owned":
                return func(*args)
            await asyncio.Event().wait()           # queued, never picked up

        async def go():
            task = asyncio.ensure_future(d.tick())
            for _ in range(5):
                await asyncio.sleep(0)
            self.assertTrue(d.in_flight())
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            # asyncio.run now cancels what is left: the queued launch.
        with mock.patch.object(maintenance.asyncio, "to_thread", never_runs), \
                mock.patch.object(maintenance, "write_observation_file",
                                  lambda *a, **kw: written.append(a) or "/nope"):
            asyncio.run(go())
        self.assertEqual(written, [])
        self.assertEqual(self.paths, [])           # no launch
        self.assertFalse(d._launching)
        self.assertFalse(d.in_flight())
        self.assertEqual(d.started, 0)

    def test_a_loop_closed_before_the_launch_returns(self):
        """Shutdown: the loop is closed while the thread is still inside the
        launch. The thread finishes by itself and the file is still there."""
        self.addCleanup(self._cleanup_paths)
        d = self.driver()
        loop = asyncio.new_event_loop()
        task = loop.create_task(d.tick())
        loop.run_until_complete(asyncio.to_thread(self.entered.wait, 10))
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            loop.run_until_complete(task)
        loop.close()                               # does not wait for the thread
        self.assertTrue(os.path.exists(self.paths[0]))
        self.release.set()
        self._wait(lambda: not d._launching)
        self.assertEqual(self.seen, [True])
        self.assertTrue(os.path.exists(self.paths[0]))
        self.assertEqual(d.started, 1)


class RealSpawnTests(unittest.TestCase):
    def test_a_started_pass_outlives_the_event_loop_that_started_it(self):
        """An asyncio subprocess transport kills its child when the loop
        closes; a runner that stops normally must not take the pass with it."""
        import gc
        import time
        async def start():
            return await asyncio.to_thread(
                maintenance._launch_pass,
                [sys.executable, "-c", "import time; time.sleep(60)"])
        proc = asyncio.run(start())
        try:
            gc.collect()
            time.sleep(0.3)
            self.assertIsNone(proc.poll(), "the pass died with its event loop")
            self.assertEqual(os.getsid(proc.pid), proc.pid)   # its own session
        finally:
            proc.kill()
            proc.wait()

    def test_control_an_asyncio_subprocess_dies_with_its_owner(self):
        """Why `_launch_pass` is a plain Popen: an asyncio child is killed when
        its transport is finalized (loop gone, runner exiting)."""
        import gc
        import time
        import warnings

        async def start():
            proc = await asyncio.create_subprocess_exec(
                sys.executable, "-c", "import time; time.sleep(60)",
                start_new_session=True)
            return proc.pid
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", ResourceWarning)
            pid = asyncio.run(start())
            gc.collect()
        end = time.monotonic() + 5
        dead = False
        while time.monotonic() < end and not dead:
            try:
                with open(f"/proc/{pid}/stat") as fh:
                    dead = fh.read().rsplit(")", 1)[1].split()[0] == "Z"
            except OSError:
                dead = True
            time.sleep(0.05)
        try:
            os.kill(pid, 9)
            os.waitpid(pid, 0)
        except OSError:
            pass
        self.assertTrue(dead, "the asyncio child survived: the control no "
                              "longer shows the hazard")


class SweepTests(DriverCase):
    async def _after_an_incomplete_pass(self):
        d = self.driver()
        self.obs = self.obs[:2] + (False,) + self.obs[3:]
        await d.tick()
        self.proc.returncode = 0
        self.sched = {"due_at": self.now + 600.0,
                      "sweep_pending": {"marks": True, "sessions": True}}
        return d

    async def test_incomplete_then_complete_starts_exactly_one_sweep(self):
        d = await self._after_an_incomplete_pass()
        self.now += 10
        self.assertEqual(await d.tick(), "wait")          # still incomplete
        self.assertEqual(len(self.spawned), 1)
        self.obs = self.obs[:2] + (True,) + self.obs[3:]
        self.now += 31
        self.assertEqual(await d.tick(), "sweep")
        self.assertIn("--sweep-only", self.spawned[1])
        self.proc.returncode = 0
        self.sched = dict(self.sched,
                          sweep_pending={"marks": False, "sessions": False})
        self.now += 31
        self.assertEqual(await d.tick(), "wait")
        self.assertEqual(len(self.spawned), 2)
        # The schedule is untouched: the next full pass is still at due_at.
        self.now = self.sched["due_at"] + 0.1
        self.assertEqual(await d.tick(), "started")
        self.assertNotIn("--sweep-only", self.spawned[2])

    async def test_a_sessions_sweep_needs_pane_rows(self):
        d = await self._after_an_incomplete_pass()
        self.sched["sweep_pending"] = {"marks": False, "sessions": True}
        self.obs = self.obs[:2] + (True, None) + self.obs[4:]
        self.now += 31
        self.assertEqual(await d.tick(), "wait")
        self.assertEqual(len(self.spawned), 1)


class _Monitor:
    def __init__(self, answer):
        self.answer = answer
        self.asked: list = []

    def job_runner(self, job, identity):
        self.asked.append((job, identity))
        return self.answer


class _Driver:
    def __init__(self):
        self.ticks = 0

    async def tick(self):
        self.ticks += 1
        return "wait"


class _Host(AgentMarksMixin):
    def __init__(self, monitor):
        self._monitor = monitor
        self._session_root_map = {}
        self._maintenance_identity_value = "me"


class MixinTests(unittest.IsolatedAsyncioTestCase):
    async def test_no_driver_means_no_maintenance(self):
        # The class floor: a host built by a test never starts a pass.
        host = _Host(None)
        self.assertIsNone(AgentMarksMixin._maintenance_driver)
        await host._maybe_run_maintenance()

    async def test_the_app_ticks_only_when_it_owns_the_job(self):
        for answer, ticks in (("local", 1), ("server", 0), ("none", 0)):
            with self.subTest(answer=answer):
                monitor = _Monitor(answer)
                host = _Host(monitor)
                host._maintenance_driver = _Driver()
                await host._maybe_run_maintenance()
                self.assertEqual(host._maintenance_driver.ticks, ticks)
                self.assertEqual(monitor.asked, [(maintenance.JOB, "me")])

    async def test_a_plain_tmux_monitor_is_local(self):
        host = _Host(object())      # no job_runner: no status server at all
        host._maintenance_driver = _Driver()
        await host._maybe_run_maintenance()
        self.assertEqual(host._maintenance_driver.ticks, 1)

    async def test_an_unknown_identity_never_defers(self):
        monitor = _Monitor("server")
        host = _Host(monitor)
        host._maintenance_identity_value = ""
        host._maintenance_driver = _Driver()
        await host._maybe_run_maintenance()
        self.assertEqual(host._maintenance_driver.ticks, 1)
        self.assertEqual(monitor.asked, [])

    async def test_a_raising_driver_never_breaks_the_tick(self):
        class Boom:
            async def tick(self):
                raise RuntimeError("boom")
        host = _Host(_Monitor("local"))
        host._maintenance_driver = Boom()
        await host._maybe_run_maintenance()

    def test_the_maintenance_worker_runs_concerns_then_the_pass(self):
        src = inspect.getsource(AgentMarksMixin._dispatch_refresh_maintenance)
        self.assertLess(src.index("_maybe_offer_concerns()"),
                        src.index("_maybe_run_maintenance()"))
        # The step methods are gone: the pass is the one implementation.
        for name in ("_maybe_purge_marks", "_maybe_purge_sessions",
                     "_maybe_harvest_sitrep", "_maybe_detect_sitrep_crashes",
                     "_maybe_refresh_sitrep"):
            self.assertFalse(hasattr(AgentMarksMixin, name), name)

    def test_only_the_app_mains_install_a_driver(self):
        for name in ("monitor_app.py", "minimonitor_app.py"):
            text = (SCRIPTS / "monitor" / name).read_text(encoding="utf-8")
            self.assertEqual(text.count("install_maintenance_driver()"), 1, name)
            import re
            sites = [m.start() for m in
                     re.finditer(r"^\s+run_maintenance=True,", text, re.M)]
            self.assertEqual(len(sites), 1, name)      # the one call site
            self.assertLess(text.index("def main()"), sites[0], name)

    def test_the_constructor_flag_installs_it_and_the_default_does_not(self):
        import tempfile
        from monitor.minimonitor_app import MiniMonitorApp
        from monitor.monitor_app import MonitorApp
        with tempfile.TemporaryDirectory() as tmp:
            for cls in (MiniMonitorApp, MonitorApp):
                with self.subTest(app=cls.__name__):
                    plain = cls(session="s", project_root=Path(tmp))
                    self.assertIsNone(plain._maintenance_driver)
                    live = cls(session="s", project_root=Path(tmp), run_maintenance=True)
                    self.assertIsInstance(live._maintenance_driver,
                                          maintenance.MaintenanceDriver)
                    self.assertEqual(live._maintenance_driver.runner, "client")
                    self.assertEqual(live._maintenance_driver.started, 0)
        self.assertNotIn(
            "install_maintenance_driver",
            inspect.getsource(AgentMarksMixin._init_agent_marks))


class ReplayNeverRunsTests(cx.ClientCase):
    """A replay shows historical data through a read-only client; the helpers
    write live stores. Playback must start no pass and create no claim."""

    async def test_replay_starts_nothing_and_fallback_does(self):
        stores = {"AITASKS_AGENT_SESSIONS_FILE": str(self.root / "c" / "s.json"),
                  "AITASKS_AGENT_MARKS_FILE": str(self.root / "c" / "m.json"),
                  "AITASKS_FROZEN_DIR": str(self.root / "c" / "frozen")}
        spawned: list = []

        def spawn(argv):
            spawned.append(argv)
            os.unlink(argv[argv.index("--observed") + 1])
            return FakeProc()

        def host_for(monitor):
            host = _Host(monitor)
            host._maintenance_identity_value = None      # the real identity
            host._maintenance_driver = maintenance.MaintenanceDriver(
                runner="client", observe=host._maintenance_observation,
                tmux_key=lambda: "k" * 16, launch=spawn, jitter=0.0, grace=0.0)
            return host

        with mock.patch.dict(os.environ, stores):
            replay = self.client(None, replay=cx.FIXTURE, replay_speed=0)
            await replay.start()
            host = host_for(replay)
            for _ in range(3):
                await host._maybe_run_maintenance()
            self.assertEqual(spawned, [])
            self.assertEqual(host._maintenance_driver.started, 0)
            self.assertFalse((self.root / "c").exists())

            # Control: the same host object, in fallback, does start one.
            fallback = self.client(enabled=False)
            await fallback.start()
            host._monitor = fallback
            await host._maybe_run_maintenance()
            self.assertEqual(len(spawned), 1)


if __name__ == "__main__":
    unittest.main()
