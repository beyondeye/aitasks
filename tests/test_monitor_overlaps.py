"""File overlaps on the wire: the status server's job, the client's reads and its
local fallback, and the time a restart takes while a scan hangs.

The rules and the scheduler have their own tests (tests/test_claims_overlap.py),
as do the wire members (tests/test_monitor_status_protocol.py). Here:

- a real `StatusServer` over the server tests' fakes (module alias `fx`), its two
  worker functions replaced by `Scans`;
- a `MonitorClient` against the client tests' `ScriptedServer` (alias `ct`), or
  on its own;
- `HangTests` and `LiveTests`: the real worker functions, real repositories, and
  in `LiveTests` a real server process on an isolated tmux server (alias `live`),
  with stub `bash` and `git` programs that hang on demand.

Only module aliases are imported, so no foreign TestCase is collected.

Run:
  python3 tests/test_monitor_overlaps.py
"""
from __future__ import annotations

import asyncio
import contextlib
import fcntl
import functools
import importlib.util
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
REPO_ROOT = TESTS.parent
SCRIPTS = REPO_ROOT / ".aitask-scripts"
for _p in (SCRIPTS, SCRIPTS / "lib", TESTS):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_file_claims as tfc  # noqa: E402  (module aliases only)
import test_monitor_status_client as ct  # noqa: E402
import test_monitor_status_server as fx  # noqa: E402
import test_monitor_status_server_live as live  # noqa: E402
import bounded_run  # noqa: E402
import claims_overlap as co  # noqa: E402
import file_claims as fc  # noqa: E402
from monitor import status_client as sc  # noqa: E402
from monitor import status_protocol as sp  # noqa: E402
from monitor import status_server as ss  # noqa: E402
from monitor.monitor_core import PaneCategory  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "monitor_status_scenarios", TESTS / "lib" / "monitor_status_scenarios.py")
scenarios = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scenarios)

wait_until = fx.wait_until
JOB = {"name": "overlap", "identity": "claims-1"}


def shared(a="1", b="2", *paths):
    """The body of a scan in which `a` and `b` share `paths` (default: one file)."""
    return [f"TASK:{t}|overlap|IMPLEMENT|declared|live|-|-" for t in (a, b)] + [
        f"PAIR:{a}|{b}|approved|{p}" for p in paths or ("x.py",)]


class Scans:
    """Stands in for the two worker functions. Every root is its own checkout."""

    def __init__(self, case, wall=time.time):
        self.wall = wall
        self.scans: list = []       # checkouts, in the order their scans started
        self.lookups: list = []
        self.bodies: dict = {}      # checkout -> body; read when the scan STARTS
        self.end = "SCAN:ok|%.3f|-"
        self.scan_gate: threading.Event | None = None
        self.lookup_gate: threading.Event | None = None
        self.fail = False
        self._gates: list = []
        for name, fn in (("lookup_checkout", self._lookup), ("scan_checkout", self._scan)):
            patch = mock.patch.object(co, name, fn)
            patch.start()
            case.addCleanup(patch.stop)
        case.addCleanup(lambda: [g.set() for g in self._gates])

    def hold(self, what: str) -> threading.Event:
        """Hold every later scan (or lookup) until the returned event is set."""
        gate = threading.Event()
        self._gates.append(gate)
        setattr(self, what + "_gate", gate)
        return gate

    @staticmethod
    def _wait(gate, cancelled):
        while gate is not None and not gate.wait(0.005) and not cancelled():
            pass

    def _lookup(self, root, cancelled, may_start):
        gate = self.lookup_gate
        self.lookups.append(root)
        self._wait(gate, cancelled)
        return root

    def _scan(self, checkout, cancelled, may_start):
        gate, fail = self.scan_gate, self.fail
        body = self.bodies.get(checkout, shared())
        self.scans.append(checkout)
        self._wait(gate, cancelled)
        if fail:
            raise RuntimeError("scan failed")
        return [*body, self.end % self.wall()]


def low(peer="2", more=0):
    return co.Overlap("low", peer, more)


# ---------------------------------------------------------------------------
# The server
# ---------------------------------------------------------------------------

class OverlapServerCase(fx.ServerCase):
    """A server with the overlap job on. Its tick interval is 1000 s, so every
    generation below is one that a test or the overlap job asked for."""

    async def asyncSetUp(self):
        self.scans = Scans(self)
        patch = mock.patch.object(ss, "OVERLAP_POLL", 0.01)
        patch.start()
        self.addCleanup(patch.stop)
        with mock.patch.object(ss, "StatusServer",
                               functools.partial(ss.StatusServer, overlap_job=True)):
            await super().asyncSetUp()
        self.fake.snaps = {"%1": self.agent("%1")}
        self.home = str(self.root)

    def agent(self, pane_id, window="agent-pick-1", session=fx.SESSION, **kw):
        return fx.snap(fx.pane(pane_id, window, session=session), **kw)

    def projects(self, n):
        """`n` sessions, each a project of its own with one agent."""
        roots = []
        self.fake.mapping, self.fake.snaps = {}, {}
        for i in range(n):
            root = self.root / f"p{i}"
            root.mkdir()
            roots.append(str(root))
            self.fake.mapping[f"s{i}"] = root
            self.fake.snaps[f"%{i}"] = self.agent(f"%{i}", session=f"s{i}")
        return roots

    async def until(self, client, state, predicate):
        """Apply deltas until one makes `predicate(state)` true; returns it."""
        while True:
            msg = await client.recv()
            if msg["type"] == "delta":
                state.apply(msg)
                if predicate(state):
                    return msg

    async def results(self, client, state, roots):
        return await self.until(client, state,
                                lambda s: set(s.overlaps or {}) == set(roots))

    async def request(self, client, state, msg):
        """Send a request; apply deltas up to its reply, and return that."""
        await client.send({**msg, "id": "q"})
        while True:
            got = await client.recv()
            if got.get("id") == "q":
                return got
            state.apply(got)


class ServerDemandTests(OverlapServerCase):

    async def test_the_job_is_listed_only_when_it_runs(self):
        c = await self.client(hello=False)
        self.assertEqual((await c.hello())["server"]["jobs"], [JOB])
        off = ss.StatusServer(self.fake, socket_path="x", version="v",
                              marks_view=self.marks, task_cache=self.tasks)
        self.assertNotIn("jobs", off.server_info())

    async def test_only_an_interested_subscriber_causes_a_scan_and_all_receive_it(self):
        plain, plain_state, first = await self.subscribed()
        self.assertEqual(first["overlaps"], {}, "present from the start, so it can be replaced")
        await asyncio.sleep(0.1)
        self.assertEqual((self.scans.lookups, self.scans.scans), ([], []))
        asked, state, _ = await self.subscribed(overlaps=True)
        for c, s in ((asked, state), (plain, plain_state)):
            await self.results(c, s, [self.home])
            self.assertEqual(co.from_wire(s.overlaps[self.home], "1", time.time()), low())
        self.assertEqual((self.scans.lookups, self.scans.scans), ([self.home], [self.home]))

    async def test_lost_demand_starts_nothing_more_and_returned_demand_finishes(self):
        roots = self.projects(5)
        gate = self.scans.hold("scan")
        plain, plain_state, _ = await self.subscribed()   # keeps the server ticking
        asked, _, _ = await self.subscribed(overlaps=True)
        await wait_until(lambda: len(self.scans.scans) == 2)
        await asked.close()
        await wait_until(lambda: len(self.server._connections) == 1)
        gate.set()
        await asyncio.sleep(0.2)
        self.assertEqual(len(self.scans.scans), 2, "work was queued behind the two workers")
        again, state, _ = await self.subscribed(overlaps=True)
        await self.results(again, state, roots)
        self.assertEqual(sorted(self.scans.scans), sorted(roots), "each project exactly once")

    async def test_a_withdrawn_request_ends_the_demand_and_an_omitted_member_keeps_it(self):
        gate = self.scans.hold("lookup")
        c, state, _ = await self.subscribed(overlaps=True)
        await wait_until(lambda: self.scans.lookups)
        await self.request(c, state, {"type": "subscribe"})
        self.assertTrue(self.server._overlap_demand())
        await self.request(c, state, {"type": "subscribe", "overlaps": False})
        self.assertFalse(self.server._overlap_demand())
        gate.set()
        await asyncio.sleep(0.1)
        self.assertEqual(self.scans.scans, [], "a scan followed the lookup without demand")
        await self.request(c, state, {"type": "subscribe", "overlaps": True})
        await self.results(c, state, [self.home])

    async def test_which_windows_make_a_project_active(self):
        roots = self.projects(6)
        agent = self.agent
        self.fake.snaps = {
            "%0": agent("%0", session="s0"),
            "%1": agent("%1", session="s1", parked=True),
            "%2": agent("%2", session="s2", frozen=True),
            "%3": agent("%3", "agent-explore-1", session="s3"),
            "%4": fx.snap(fx.pane("%4", "agent-pick-1", session="s4",
                                  category=PaneCategory.TUI)),
            "%5": agent("%5", session="s5"),
        }
        self.server._encoder.update(sp.StreamFrame(
            panes={p: sp.pane_record(s) for p, s in self.fake.snaps.items()},
            sessions=sp.sessions_member(self.fake.mapping),
            parked=frozenset({("s5", "agent-pick-1")})), ts=1.0)
        self.assertEqual(self.server._overlap_roots(), {roots[0]})


class ServerPublishTests(OverlapServerCase):

    async def test_a_finished_scan_does_not_wait_for_a_slow_tick(self):
        c, state, _ = await self.subscribed(overlaps=True)
        full_tick = self.server._last_full_tick
        t0 = time.monotonic()
        msg = await self.results(c, state, [self.home])
        self.assertLess(time.monotonic() - t0, 2.0)
        self.assertEqual(set(msg), {"type", "ts", "gen", "overlaps"})
        self.assertEqual(self.server._last_full_tick, full_tick, "the full tick was postponed")
        gen = self.server._encoder.gen
        await asyncio.sleep(0.1)
        self.assertEqual(self.server._encoder.gen, gen, "an unchanged result was sent again")

    async def test_with_fast_ticks_it_travels_with_the_next_one(self):
        self.server.interval = self.server._interval_override = 3.0
        c, state, first = await self.subscribed(overlaps=True)
        await wait_until(lambda: self.server._overlap_service.results())
        await asyncio.sleep(0.1)
        self.assertEqual(self.server._encoder.gen, first["gen"], "an extra generation")
        await self.request(c, state, {"type": "refresh"})
        self.assertEqual(set(state.overlaps), {self.home})

    async def _tick_that_fails(self, capture):
        """A subscribed client, one held scan, and a full tick whose session map
        was read but whose capture gave nothing."""
        gate = self.scans.hold("scan")
        c, state, _ = await self.subscribed(overlaps=True)
        await wait_until(lambda: self.scans.scans)
        sessions = state.sessions
        other = self.root / "other"
        other.mkdir()
        self.fake.mapping = {fx.SESSION: other}
        with capture:
            reply = await self.request(c, state, {"type": "refresh"})
        self.assertEqual(reply["type"], "error")
        self.assertEqual(self.server._mapping, {fx.SESSION: other}, "the premise")
        gate.set()
        msg = await self.results(c, state, [self.home])
        self.assertEqual(set(msg), {"type", "ts", "gen", "overlaps"})
        self.assertEqual(state.sessions, sessions)
        self.assertEqual(set(state.records()), {"%1"})
        await asyncio.sleep(0.05)
        self.assertEqual(self.scans.scans, [self.home], "a project never adopted was scanned")

    async def test_after_a_failed_capture_only_the_results_change(self):
        await self._tick_that_fails(mock.patch.object(
            self.fake, "capture_all_classified_async", side_effect=OSError("tmux")))

    async def test_after_a_superseded_capture_only_the_results_change(self):
        await self._tick_that_fails(mock.patch.object(
            self.fake, "commit_snapshots", return_value=None))

    async def test_nothing_is_published_before_the_first_adopted_tick(self):
        service = self.server._overlap_service
        with mock.patch.object(service, "results",
                               return_value={"/p": co.wire_entry(1.0, {})}):
            await self.server._publish_overlaps()
            self.assertEqual(self.server._encoder.gen, 0)

    async def test_a_session_that_moves_to_another_project_starts_unknown(self):
        c, state, _ = await self.subscribed(overlaps=True)
        await self.results(c, state, [self.home])
        other = self.root / "other"
        other.mkdir()
        self.scans.bodies[str(other)] = shared("1", "7")
        gate = self.scans.hold("scan")
        self.fake.mapping = {fx.SESSION: other}
        await self.request(c, state, {"type": "refresh"})
        root = state.sessions[fx.SESSION]["project_root"]
        self.assertEqual(root, str(other))
        self.assertIsNone(co.from_wire(state.overlaps.get(root), "1", time.time()))
        gate.set()
        await self.results(c, state, [root])
        self.assertEqual(co.from_wire(state.overlaps[root], "1", time.time()), low("7"))

    def _limit(self, extra):
        """A line limit `extra` bytes above the current state without overlaps."""
        frame = self.server._encoder.frame()
        frame.overlaps = {}
        encoder = self.server._encoder.copy()
        encoder.update(frame, ts=time.time())
        worst = encoder.snapshot(id=ss._WORST_CASE_REPLY_ID)
        return mock.patch.object(sp, "MAX_SERVER_LINE_BYTES",
                                 len(sp.encode(worst, direction=sp.SERVER)) + extra)

    def _big(self):
        body = []
        for i in range(10, 200, 2):
            body += shared(str(i), str(i + 1))
        return body

    async def test_results_that_do_not_fit_become_unknown_and_come_back(self):
        # Both routes: a scan published on its own, and one that a tick carries.
        for interval in (1000.0, 3.0):
            with self.subTest(interval=interval):
                self.server.interval = self.server._interval_override = interval
                service = self.server._overlap_service
                service.reset()
                self.scans.bodies = {}
                c, state, _ = await self.subscribed(overlaps=True)

                async def settle(want):
                    if interval < ss.OVERLAP_PUBLISH_ABOVE:
                        await wait_until(lambda: (service.results().get(self.home) or {}).get(
                            "tasks", {}).keys() >= want)
                        reply = await self.request(c, state, {"type": "refresh"})
                        self.assertEqual(reply["type"], "result")

                await settle({"1"})
                if not state.overlaps:
                    await self.results(c, state, [self.home])
                self.assertEqual(state.overlaps[self.home]["tasks"]["1"]["level"], "low")
                # The next scan is too large: the old "low" must not stay.
                self.scans.bodies[self.home] = self._big()
                service._checkouts[self.home].due_at = 0
                with self._limit(2_000):
                    await settle({"10"})
                    if state.overlaps:
                        await self.until(c, state, lambda s: s.overlaps == {})
                    self.assertEqual(state.overlaps, {})
                # Room again: with the next frame, the full map returns.
                await self.request(c, state, {"type": "refresh"})
                self.assertIn("10", state.overlaps[self.home]["tasks"])
                await c.close()

    async def test_results_that_do_not_fit_are_not_tried_every_second(self):
        self.scans.bodies[self.home] = self._big()
        c, state, _ = await self.subscribed(overlaps=True)
        with self._limit(2_000), mock.patch.object(
                self.server, "_encode_generation",
                wraps=self.server._encode_generation) as encode:
            await wait_until(lambda: self.server._overlap_service.results())
            await asyncio.sleep(0.15)
            self.assertLessEqual(encode.call_count, 2)


class ServerDetailTests(OverlapServerCase):

    async def ask(self, client, state, root, task):
        return await self.request(client, state,
                                  {"type": "overlap_detail", "root": root, "task": task})

    async def test_answers_from_memory(self):
        self.scans.bodies[self.home] = shared("1", "2", "a.py", "b/")
        c, state, _ = await self.subscribed(overlaps=True)
        await self.results(c, state, [self.home])
        got = await self.ask(c, state, self.home, "1")
        self.assertEqual((got["type"], got["root"], got["task"], got["verdict"]),
                         ("result", self.home, "1", "overlap"))
        self.assertEqual(got["generated"], state.overlaps[self.home]["generated"])
        self.assertEqual(got["peers"], [{"task": "2", "state": "approved", "phase": "IMPLEMENT",
                                         "paths": ["a.py", "b/"], "total": 2}])
        got = await self.ask(c, state, self.home, "99")
        self.assertEqual((got["verdict"], got["reason"]), ("unknown", "not_listed"))
        before = (list(self.scans.lookups), list(self.scans.scans))
        got = await self.ask(c, state, str(self.root / "elsewhere"), "1")
        self.assertEqual((got["type"], got["code"]), ("error", "not_found"))
        self.assertEqual((self.scans.lookups, self.scans.scans), before,
                         "a path from a client was opened")

    async def test_a_server_without_the_job_says_so(self):
        self.server._overlap_service.cancel()
        self.server._overlap_service = None
        c, state, _ = await self.subscribed()
        got = await self.ask(c, state, self.home, "1")
        self.assertEqual(got["code"], "unavailable")


class ServerCloseTests(OverlapServerCase):

    async def test_the_service_is_cancelled_before_anything_else_is_awaited(self):
        self.scans.hold("scan")
        await self.subscribed(overlaps=True)
        await wait_until(lambda: self.scans.scans)
        seen = []

        async def slow_close():
            seen.append(self.server._overlap_service._closing.is_set())

        with mock.patch.object(self.fake, "close_control_client", slow_close):
            await self.server.close()
        self.assertEqual(seen, [True])
        self.assertTrue(all(job.done for job in self.server._overlap_service._jobs))


# ---------------------------------------------------------------------------
# The client
# ---------------------------------------------------------------------------

class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


class Ensure(ct.FakeEnsure):
    """`up = False`: no server can be reached or started."""
    up = True

    def __call__(self, **kw):
        if not self.up:
            self.calls += 1
            return ss.EnsureResult("UNAVAILABLE", reason="down")
        return super().__call__(**kw)


ROOT = "/r"   # the project of ct.snapshot()'s one session


class OverlapClientCase(ct.ClientCase):

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.wall = Clock(5_000_000.0)
        self.scans = Scans(self, wall=self.wall)
        # Every checkout "exists": the client's projects are names here.
        for target, name, value in (
                (sc, "OVERLAP_POLL", 0.01), (sc, "OVERLAP_LOST_DELAY", (0.0, 0.0)),
                (co.os.path, "isdir", lambda p: True)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.ensure = Ensure(self.sock)

    def client(self, *args, **kw):
        kw.setdefault("overlaps", True)
        kw.setdefault("wall_clock", self.wall)
        kw.setdefault("backoff", (0.02,))
        return super().client(*args, **kw)

    async def capable(self, jobs=(JOB,)):
        srv = await self.scripted()
        srv.hello_reply = {**ct.welcome(), "server": {"impl": "x", "jobs": list(jobs)}}
        return srv

    def entry(self, peer="2", age=0.0, **tasks):
        tasks = tasks or {"t1": {"level": "low", "peer": peer, "more": 0}}
        return {"generated": self.wall.now - age,
                "tasks": {k.lstrip("t"): v for k, v in tasks.items()}}

    async def reconnect(self, client, srv, **members):
        self.ensure.up = True
        sub = await srv.expect("subscribe")
        srv.write(ct.snapshot(1, {"%1": ct.rec("%1")}, id=sub["id"], **members))
        await wait_until(lambda: client.mode is sc.ClientMode.SERVER)

    async def lose(self, client, srv):
        self.ensure.up = False
        srv.drop()
        await wait_until(lambda: client.mode is sc.ClientMode.FALLBACK)

    async def fallback(self, **kw):
        self.ensure.up = False
        c = self.client(**kw)
        await c.start()
        self.assertIs(c.mode, sc.ClientMode.FALLBACK)
        return c

    def idle(self, client):
        """The client did no work of its own."""
        self.assertIsNone(client._overlap_service)
        self.assertIsNone(client._overlap_task)
        self.assertEqual((self.scans.lookups, self.scans.scans), ([], []))


class SharedModeTests(OverlapClientCase):

    async def test_off_by_default(self):
        srv = await self.capable()
        c = ct.ClientCase.client(self)   # as an app that knows nothing of overlaps
        sub = await self.started_scripted(c, srv, overlaps={ROOT: self.entry()})
        self.assertNotIn("overlaps", sub)
        self.assertIsNone(c.overlap_for(ROOT, "1"))
        self.assertEqual(await c.overlap_detail(ROOT, "1"), ("unavailable", None))
        await self.lose(c, srv)
        self.assertIsNone(c.overlap_for(ROOT, "1"))
        await asyncio.sleep(0.05)
        self.idle(c)

    async def test_a_capable_server_is_only_read(self):
        srv = await self.capable()
        c = self.client()
        with mock.patch.object(co, "parse", side_effect=AssertionError("parsed")):
            sub = await self.started_scripted(c, srv, overlaps={ROOT: self.entry("7")})
            self.assertIs(sub["overlaps"], True)
            self.assertEqual(c.overlap_for(ROOT, "1"), low("7"))
            self.assertEqual(c.overlap_for(Path(ROOT), "1"), low("7"))
            self.assertIsNone(c.overlap_for(ROOT, "3"), "not listed")
            self.assertIsNone(c.overlap_for("/other", "1"), "another project's task 1")
            self.assertIsNone(c.overlap_for(None, "1"))
            await asyncio.sleep(0.05)
        self.idle(c)

    async def test_a_result_expires_by_the_readers_clock(self):
        srv = await self.capable()
        c = self.client()
        await self.started_scripted(c, srv, overlaps={ROOT: self.entry(age=10)})
        start = self.wall.now
        for later, known in ((0, True), (19.9, True), (20.0, False), (3600, False),
                             (-10.5, False), (5, True)):
            self.wall.now = start + later
            self.assertIs(c.overlap_for(ROOT, "1") is not None, known, later)

    async def test_a_level_from_a_newer_server_is_unknown(self):
        srv = await self.capable()
        c = self.client()
        await self.started_scripted(c, srv, overlaps={ROOT: self.entry(
            t1={"level": "extreme", "peer": "2", "more": 0}, t2={"level": "clear"})})
        self.assertIsNone(c.overlap_for(ROOT, "1"))
        self.assertEqual(c.overlap_for(ROOT, "2"), co.Overlap("clear"))

    async def test_a_server_that_does_not_compute_these_overlaps_is_not_read(self):
        # Its stream may even hold results, by other rules.
        for jobs in ((), ({"name": "maintenance", "identity": "m"},),
                     ({"name": "overlap", "identity": "claims-2"},)):
            with self.subTest(jobs=jobs):
                self.scans.scans.clear()
                srv = await self.capable(jobs)
                c = self.client()
                await self.started_scripted(c, srv, overlaps={ROOT: self.entry("7")})
                self.assertIsNone(c.overlap_for(ROOT, "1"))
                await wait_until(lambda: c.overlap_for(ROOT, "1") == low("2"))
                self.assertEqual(self.scans.scans, [ROOT])
                await c.close()
                await srv.close()

    async def test_nothing_starts_while_the_first_connection_is_pending(self):
        srv = await self.capable()
        c = self.client()
        task = asyncio.create_task(c.start())
        await srv.expect("subscribe")
        self.assertIsNone(c.overlap_for(ROOT, "1"))
        self.assertEqual(await c.overlap_detail(ROOT, "1"), ("unavailable", None))
        await asyncio.sleep(0.05)
        self.idle(c)
        task.cancel()

    async def test_an_app_opts_in_through_the_builder(self):
        from monitor.monitor_shared import build_monitor_client
        args = dict(kind="test", own_pane="%1", session="s", project_root="/r",
                    pins=frozenset())
        self.assertFalse(build_monitor_client(ct.FakeLocal(), **args)._overlaps)
        self.assertTrue(build_monitor_client(ct.FakeLocal(), **args, overlaps=True)._overlaps)

    async def test_the_client_does_not_load_the_scan(self):
        code = ("import sys; sys.path[:0] = sys.argv[1:]\n"
                "from monitor import status_client\n"
                "print('file_claims' in sys.modules)")
        out = await asyncio.to_thread(
            subprocess.run, [sys.executable, "-c", code, str(SCRIPTS), str(SCRIPTS / "lib")],
            capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "False", out.stderr)


class LocalModeTests(OverlapClientCase):

    async def test_it_scans_the_projects_it_is_asked_about(self):
        clock = Clock(100.0)
        c = await self.fallback(clock=clock)
        await asyncio.sleep(0.05)
        self.assertEqual(self.scans.lookups, [], "nobody asked about a project yet")
        self.scans.bodies["/b"] = shared("1", "9")
        self.assertIsNone(c.overlap_for("/a", "1"))
        await wait_until(lambda: c.overlap_for("/a", "1") is not None)
        self.assertEqual(c.overlap_for("/a", "1"), low())
        await wait_until(lambda: c.overlap_for("/b", "1") is not None)
        self.assertEqual(c.overlap_for("/b", "1"), low("9"))
        self.assertEqual(sorted(self.scans.scans), ["/a", "/b"])
        clock.now += 60
        c.overlap_for("/a", "1")
        clock.now += sc.OVERLAP_ASKED_FOR - 59   # "/b" was not asked about for 91 s
        await wait_until(lambda: set(c._overlap_service._roots) == {"/a"})

    async def test_a_result_the_service_no_longer_has_disappears(self):
        self.scans.bodies["/a"] = ["TASK:1|clear|IMPLEMENT|declared|live|-|-"]
        c = await self.fallback()
        c.overlap_for("/a", "1")
        c.overlap_for("/b", "1")
        await wait_until(lambda: c.overlap_for("/a", "1") and c.overlap_for("/b", "1"))
        self.assertEqual(c.overlap_for("/a", "1"), co.Overlap("clear"))
        # The checkout is gone when it is next due, well before the 30 s are over.
        with mock.patch.object(co.os.path, "isdir", lambda p: p != "/a"):
            c._overlap_service._checkouts["/a"].due_at = 0
            await wait_until(lambda: "/a" not in c._overlap_service.results())
            await asyncio.sleep(0.05)
            self.assertIsNone(c.overlap_for("/a", "1"))
            self.assertEqual(c.overlap_for("/b", "1"), low())

    async def test_a_disabled_server_means_local(self):
        c = self.client(enabled=False)
        await c.start()
        c.overlap_for(ROOT, "1")
        await wait_until(lambda: c.overlap_for(ROOT, "1") is not None)
        self.assertEqual(self.ensure.calls, 0)

    async def test_the_refresh_age_is_spread(self):
        c = await self.fallback()
        await wait_until(lambda: c._overlap_service is not None)
        ages = {c._overlap_service._refresh_age() for _ in range(200)}
        self.assertGreater(len(ages), 100)
        self.assertTrue(15.0 <= min(ages) and max(ages) <= 25.0)

    async def test_detail(self):
        c = await self.fallback()
        self.assertEqual(await c.overlap_detail(ROOT, "1"), ("unavailable", None))
        c.overlap_for(ROOT, "1")
        await wait_until(lambda: c.overlap_for(ROOT, "1") is not None)
        status, detail = await c.overlap_detail(ROOT, "1")
        self.assertEqual((status, detail["verdict"], detail["peers"][0]["task"]),
                         ("ok", "overlap", "2"))
        self.assertEqual((await c.overlap_detail(ROOT, "77"))[1]["reason"], "not_listed")
        self.scans.hold("scan")
        self.wall.now += 30
        self.assertEqual(await c.overlap_detail(ROOT, "1"), ("unavailable", None))

    async def test_a_detail_the_wire_could_not_carry_is_unavailable_here_too(self):
        long_id, long_root = "9" * 65, "/" + "r" * 5000
        self.scans.bodies[ROOT] = shared("1", "2") + [
            f"TASK:{long_id}|clear|IMPLEMENT|declared|live|-|-"]
        c = await self.fallback()
        c.overlap_for(ROOT, "1")
        c.overlap_for(long_root, "1")
        await wait_until(lambda: set(c._overlap_service.results()) == {ROOT, long_root})
        self.assertEqual((await c.overlap_detail(ROOT, "1"))[0], "ok")
        self.assertIsNone(c.overlap_for(ROOT, long_id))
        for root, tid in ((ROOT, long_id), (long_root, "1")):
            with self.subTest(root=root[:9], tid=tid):
                self.assertEqual(await c.overlap_detail(root, tid), ("unavailable", None))

    async def test_a_message_from_a_worker_thread_is_logged_on_the_loop(self):
        seen = []
        c = await self.fallback(log=lambda m: seen.append((m, threading.current_thread())))
        await wait_until(lambda: c._overlap_service is not None)
        await asyncio.to_thread(c._overlap_service._log, "from a worker")
        await wait_until(lambda: any(m == "from a worker" for m, _ in seen))
        self.assertEqual({t for m, t in seen if m == "from a worker"}, {threading.main_thread()})

    async def test_close_cancels_the_scan_before_anything_else_is_awaited(self):
        self.scans.hold("scan")
        c = await self.fallback()
        c.overlap_for(ROOT, "1")
        await wait_until(lambda: self.scans.scans)
        seen = []

        async def slow_close():
            seen.append(c._overlap_service._closing.is_set())

        # The first thing close() awaits.
        with mock.patch.object(c._local, "close_frozen_sitrep", slow_close, create=True):
            await c.close()
        self.assertEqual(seen, [True])
        self.assertTrue(all(job.done for job in c._overlap_service._jobs))

    async def test_project_root_of(self):
        srv = await self.capable()
        c = self.client(project_root="/own")
        await self.started_scripted(c, srv)
        self.assertEqual((c.project_root_of(ct.SESSION), c.project_root_of("zz")), (ROOT, None))
        await self.lose(c, srv)
        self.assertEqual((c.project_root_of("local"), c.project_root_of("zz")), ("/local", None))


class SharedDetailTests(OverlapClientCase):

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.srv = await self.capable()
        self.c = self.client()
        await self.started_scripted(self.c, self.srv, overlaps={ROOT: self.entry()})

    def reply(self, **over):
        return {"root": ROOT, "task": "1", "generated": self.wall.now, "verdict": "overlap",
                "reason": "-", "phase": "", "peers": [], **over}

    async def ask(self, answer):
        task = asyncio.create_task(self.c.overlap_detail(ROOT, "1"))
        req = await self.srv.expect("overlap_detail")
        self.assertEqual((req["root"], req["task"]), (ROOT, "1"))
        if answer is None:
            self.srv.drop()
        elif "code" in answer:
            self.srv.write({"type": "error", "ts": 1.0, "id": req["id"], "message": "", **answer})
        else:
            self.srv.write({"type": "result", "ts": 1.0, "id": req["id"],
                            "request": "overlap_detail", **answer})
        return await asyncio.wait_for(task, 3.0)

    async def test_ok(self):
        status, detail = await self.ask(self.reply())
        self.assertEqual(status, "ok")
        self.assertEqual(set(detail), {"generated", "verdict", "reason", "phase", "peers"})

    async def test_unavailable(self):
        for answer in (self.reply(root="/other"), self.reply(task="11"),
                       self.reply(generated=self.wall.now - 30), {"code": "not_found"}, None):
            with self.subTest(answer=answer):
                self.assertEqual(await self.ask(answer), ("unavailable", None))

    async def test_a_request_the_wire_cannot_carry(self):
        for root, tid in ((ROOT, "9" * 65), (ROOT, "1_" + "9" * 63), ("/" + "r" * 5000, "1")):
            with self.subTest(root=root[:9], tid=tid):
                self.assertEqual(await self.c.overlap_detail(root, tid), ("unavailable", None))
        self.assertEqual((await self.ask(self.reply()))[0], "ok")   # the link is unharmed


class TransitionTests(OverlapClientCase):
    """Who supplies the results changes. No result of an earlier owner shows up
    after a later owner's."""

    async def test_a_lost_server_leaves_its_results_until_a_local_one_or_30_s(self):
        srv = await self.capable()
        c = self.client()
        await self.started_scripted(c, srv, overlaps={ROOT: self.entry("7", age=10),
                                                      "/b": self.entry("8")})
        c.overlap_for(ROOT, "1")
        with mock.patch.object(sc, "OVERLAP_LOST_DELAY", (0.3, 0.3)):
            await self.lose(c, srv)
        self.assertEqual(c.overlap_for(ROOT, "1"), low("7"))
        await asyncio.sleep(0.1)
        self.assertEqual(self.scans.lookups, [], "started before the delay was over")
        self.wall.now += 20
        self.assertIsNone(c.overlap_for(ROOT, "1"), "a lost server's result must expire")
        self.assertEqual(c.overlap_for("/b", "1"), low("8"))
        # An EMPTY local result replaces the held one too.
        self.scans.bodies["/b"] = []
        self.scans.end = "SCAN:degraded|%.3f|x"
        await wait_until(lambda: c.overlap_for("/b", "1") is None)
        self.assertEqual(sorted(self.scans.scans), ["/b", ROOT])

    async def test_the_delay_after_a_lost_server_is_random_and_5_to_10_s(self):
        delays = set()
        srv = await self.capable()
        c = self.client()
        await self.started_scripted(c, srv, overlaps={})
        with mock.patch.object(sc, "OVERLAP_LOST_DELAY", (5.0, 10.0)):
            for _ in range(50):
                c._hold_overlaps()
                delays.add(c._overlap_delay)
        self.assertGreater(len(delays), 25)
        self.assertTrue(5.0 <= min(delays) and max(delays) <= 10.0)

    async def test_a_server_that_answers_in_time_cancels_the_delayed_start(self):
        srv = await self.capable()
        c = self.client()
        await self.started_scripted(c, srv, overlaps={ROOT: self.entry("7")})
        c.overlap_for(ROOT, "1")
        with mock.patch.object(sc, "OVERLAP_LOST_DELAY", (0.2, 0.2)):
            await self.lose(c, srv)
        await self.reconnect(c, srv, overlaps={})
        self.assertIsNone(c.overlap_for(ROOT, "1"), "the stream is the only source now")
        await asyncio.sleep(0.3)
        self.idle(c)

    async def _late(self, gate_name, fail=False):
        """Local work is held; a capable server connects and sends another
        result; the work finishes; the server is lost again."""
        gate = self.scans.hold(gate_name)
        self.scans.fail = fail
        self.scans.bodies[ROOT] = shared("1", "66")
        c = await self.fallback()
        seen = []

        def look():
            got = c.overlap_for(ROOT, "1")
            peer = None if got is None else got.peer
            if not seen or seen[-1] != peer:
                seen.append(peer)
            return peer

        look()
        await wait_until(lambda: self.scans.scans or
                         (gate_name == "lookup" and self.scans.lookups))
        srv = await self.capable()
        await self.reconnect(c, srv, overlaps={ROOT: self.entry("77")})
        look()
        gate.set()
        service = c._overlap_service
        await wait_until(lambda: all(job.done for job in service._jobs))
        self.scans.scan_gate = self.scans.lookup_gate = None
        self.scans.fail = False
        self.scans.bodies[ROOT] = shared("1", "88")
        look()
        await self.lose(c, srv)
        look()
        await wait_until(lambda: look() == "88", timeout=2.0)
        self.assertEqual(seen, [None, "77", "88"])
        return service

    async def test_a_late_scan_never_shows(self):
        await self._late("scan")

    async def test_a_late_lookup_starts_no_scan_for_the_earlier_period(self):
        await self._late("lookup")
        self.assertEqual(len(self.scans.lookups), 2, "the late lookup was used")

    async def test_a_scan_that_fails_late_delays_nothing(self):
        # Its 10 s retry wait would keep "88" away for longer than _late waits.
        await self._late("scan", fail=True)


class ReplayTests(OverlapClientCase):
    HOME = scenarios.ROOTS["aitasks"]

    async def replaying(self, recording: bytes):
        path = self.root / "r.jsonl"
        path.write_bytes(recording)
        c = self.client(None, replay=path, replay_speed=0)
        await c.start()
        self.assertIs(c.mode, sc.ClientMode.REPLAY)
        await wait_until(lambda: c._state.gen == 6)
        return c

    async def check(self, client, want):
        with mock.patch.object(client, "_quiet_request",
                               side_effect=AssertionError("a live request")):
            for _ in range(2):   # while connected, and after the replay is gone
                self.assertEqual(client.overlap_for(self.HOME, "101"), want)
                for tid in ("101", "9" * 65):
                    self.assertEqual(await client.overlap_detail(self.HOME, tid),
                                     ("recording", None))
                await asyncio.sleep(0.05)
                self.idle(client)
                if client._link is not None:
                    await client._lost(client._link, "the replay ended")

    async def test_recorded_results_are_judged_by_the_recordings_time(self):
        c = await self.replaying(scenarios.render_basic())
        self.assertGreater(abs(self.wall.now - c._state.ts), 30, "the premise")
        await self.check(c, co.Overlap("high", "103", 0))

    async def test_a_recording_without_results_shows_unknown(self):
        frames = scenarios.basic_frames()
        for _ts, frame in frames:
            frame.overlaps = None
        await self.check(await self.replaying(scenarios.render_recording(frames)), None)


# ---------------------------------------------------------------------------
# Real processes that hang
# ---------------------------------------------------------------------------

HANG = """
import os, signal, sys, time
signal.signal(signal.SIGTERM, signal.SIG_IGN)
with open(sys.argv[1], "a") as fh:
    fh.write("%s %d %d\\n" % (sys.argv[2], os.getpid(), os.getpgid(0)))
time.sleep(120)
"""


class Stubs:
    """`bash` and `git` programs for the front of PATH. A checkout lookup of (or a
    scan's `git status` in) a repository that is told to hang starts a process
    that ignores TERM; every other call goes to the real program."""

    def __init__(self, case, base: Path):
        self.dir = base / "stubs"
        self.dir.mkdir()
        self.hung_file = self.dir / "hung"
        (self.dir / "hang.py").write_text(HANG)
        for name, kind, needle in (("bash", "lookup", "data_symlinks.sh"),
                                   ("git", "scan", "status --porcelain")):
            real = subprocess.run(["sh", "-c", f"command -v {name}"], capture_output=True,
                                  text=True, check=True).stdout.strip()
            (self.dir / name).write_text(
                "#!/bin/sh\n"
                f'case "$*" in *"{needle}"*)\n'
                f'  for f in "{self.dir}"/{kind}-*; do\n'
                '    [ -e "$f" ] || continue\n'
                '    root="$(cat "$f")"\n'
                f'    case "$*" in *"$root"*) exec "{sys.executable}" "{self.dir}/hang.py" '
                f'"{self.hung_file}" {kind};; esac\n'
                "  done;;\n"
                "esac\n"
                f'exec "{real}" "$@"\n')
            (self.dir / name).chmod(0o755)
        self.path = f"{self.dir}{os.pathsep}{os.environ['PATH']}"
        case.addCleanup(self._kill)

    def hang(self, kind: str, root: str) -> None:
        (self.dir / f"{kind}-{len(list(self.dir.iterdir()))}").write_text(root)

    def hung(self) -> list:
        """`(kind, pid, pgid)` of every process that is or was hanging."""
        try:
            lines = self.hung_file.read_text().splitlines()
        except FileNotFoundError:
            return []
        return [(k, int(p), int(g)) for k, p, g in (line.split() for line in lines)]

    def group_alive(self, kind: str) -> bool:
        return any(k == kind and not bounded_run.wait_group_gone(g, 0)
                   for k, _p, g in self.hung())

    def _kill(self):
        for _kind, pid, _pgid in self.hung():
            if str(self.dir) in live._cmdline(pid):
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, 9)


def checkout(case) -> tfc.Repo:
    """A repository whose real scan reads `SCAN:ok` with 11 and 12 sharing a file."""
    repo = tfc.Repo(case)
    tree = subprocess.run(["git", "-C", repo.root, "mktree"], input="", env=tfc._GIT_ENV,
                          capture_output=True, text=True, check=True).stdout.strip()
    commit = subprocess.run(["git", "-C", repo.root, "commit-tree", tree, "-m", "locks"],
                            env=tfc._GIT_ENV, capture_output=True, text=True,
                            check=True).stdout.strip()
    tfc._git(repo.root, "branch", "aitask-locks", commit)
    metadata = Path(repo.p("aitasks", "metadata"))
    metadata.mkdir()
    (metadata / "project_config.yaml").write_text("tmux:\n  monitor:\n    refresh_seconds: 60\n")
    now = time.strftime("%Y-%m-%d %H:%M")
    for tid in ("11", "12"):
        repo.task(tid, updated_at=now, plan=tfc.section("`a.py` (new)"))
        fc.declare(repo.root, tid, approved=True)
    return repo


class LockObserver:
    """Keeps trying a checkout's scan lock from a second open file, and notes
    whether it ever got it while `alive()`."""

    def __init__(self, root: str, alive):
        self.path = os.path.join(root, ".aitask-gates", ".claims-scan.lock")
        self.alive = alive
        self.taken_while_alive = False
        self.taken = False
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while not self._stop.is_set():
            fd = os.open(self.path, os.O_RDWR | os.O_CREAT)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.taken = True
                self.taken_while_alive |= self.alive()
            except BlockingIOError:
                pass
            finally:
                os.close(fd)
            time.sleep(0.001)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join()


class HangTests(unittest.IsolatedAsyncioTestCase):
    """A client or server service with the real worker functions."""

    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.stubs = Stubs(self, Path(tmp.name))
        env = mock.patch.dict(os.environ, {"PATH": self.stubs.path})
        env.start()
        self.addCleanup(env.stop)
        poll = mock.patch.object(sc, "OVERLAP_POLL", 0.01)
        poll.start()
        self.addCleanup(poll.stop)

    async def local_client(self, *roots):
        c = sc.MonitorClient(ct.FakeLocal(), kind="test", version="v", enabled=False,
                             overlaps=True)
        self.addAsyncCleanup(c.close)
        await c.start()
        for root in roots:
            c.overlap_for(root, "11")
        return c

    async def test_a_real_scan(self):
        repo = checkout(self)
        c = await self.local_client(repo.root)
        await wait_until(lambda: c.overlap_for(repo.root, "11") is not None, timeout=10.0)
        self.assertEqual(c.overlap_for(repo.root, "11"), low("12"))
        self.assertEqual(c.overlap_for(repo.root, "12"), low("11"))

    async def test_a_client_quits_in_time_with_both_hanging(self):
        a, b = checkout(self), checkout(self)
        self.stubs.hang("lookup", a.root)
        self.stubs.hang("scan", b.root)
        c = await self.local_client(a.root, b.root)
        await wait_until(lambda: {k for k, _, _ in self.stubs.hung()} == {"lookup", "scan"},
                         timeout=10.0)
        with LockObserver(b.root, lambda: self.stubs.group_alive("scan")) as observer:
            t0 = time.monotonic()
            await c.close()
            self.assertLess(time.monotonic() - t0, co.CLOSE_TIMEOUT)
            self.assertFalse(self.stubs.group_alive("lookup") or self.stubs.group_alive("scan"))
            await wait_until(lambda: observer.taken)
        self.assertFalse(observer.taken_while_alive)

    async def _kept_lock(self, repo, end_demand):
        """A scan times out and its group cannot be confirmed gone. The demand in
        this process ends for good; later the group does go away."""
        self.stubs.hang("scan", repo.root)
        gone = threading.Event()
        real = bounded_run.wait_group_gone
        held = mock.patch.object(bounded_run, "wait_group_gone",
                                 lambda pgid, timeout: gone.is_set() and real(pgid, timeout))
        self.addCleanup(gone.set)
        held.start()
        self.addCleanup(held.stop)
        patch = mock.patch.object(co, "SCAN_TIMEOUT", 0.5)
        patch.start()
        self.addCleanup(patch.stop)
        yield
        await wait_until(lambda: self.stubs.hung(), timeout=10.0)
        await end_demand()
        await wait_until(lambda: fc._kept, timeout=10.0)
        lock = os.path.join(repo.root, ".aitask-gates", ".claims-scan.lock")
        take = ("import fcntl, os, sys\n"
                "fcntl.flock(os.open(sys.argv[1], os.O_RDWR), fcntl.LOCK_EX | fcntl.LOCK_NB)")

        async def another_process():
            out = await asyncio.to_thread(subprocess.run, [sys.executable, "-c", take, lock],
                                          capture_output=True)
            return out.returncode == 0

        self.assertFalse(await another_process(), "the lock was free while the group existed")
        with mock.patch.object(fc, "cached_scan", side_effect=AssertionError("scanned again")):
            gone.set()
            for _ in range(20):
                if await another_process():
                    break
                await asyncio.sleep(0.1)
            else:
                self.fail("the lock was never released")
        self.assertEqual(fc._kept, [])

    async def test_a_kept_lock_is_released_after_a_server_took_over(self):
        repo = checkout(self)
        steps = self._kept_lock(repo, lambda: self._take_over())
        await steps.__anext__()
        self.c = await self.local_client(repo.root)
        with self.assertRaises(StopAsyncIteration):
            await steps.__anext__()

    async def _take_over(self):
        # What _set_mode does once a capable server's stream was adopted.
        with mock.patch.object(self.c, "_overlap_runner", return_value="server"):
            self.c._overlap_owner_changed()
        self.assertIsNone(self.c._overlap_task)

    async def test_a_kept_lock_is_released_after_the_last_subscriber_left(self):
        repo = checkout(self)
        steps = self._kept_lock(repo, lambda: self._leave())
        await steps.__anext__()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        fake = fx.FakeProducer(Path(repo.root))
        fake.snaps = {"%1": fx.snap(fx.pane("%1", "agent-pick-11"))}
        self.server = ss.StatusServer(
            fake, socket_path=Path(tmp.name) / "s", version=fx.VERSION, grace=60.0,
            marks_view=fx.FakeMarks(), task_cache=fx.FakeTaskCache(), interval_override=1000.0,
            start_control_client=False, overlap_job=True)
        await self.server.start()
        self.addAsyncCleanup(self.server.close)
        self.subscriber = await fx.Client.open(Path(tmp.name) / "s")
        await self.subscriber.hello()
        await self.subscriber.send({"type": "subscribe", "overlaps": True})
        with self.assertRaises(StopAsyncIteration):
            await steps.__anext__()

    async def _leave(self):
        await self.subscriber.close()
        await wait_until(lambda: not self.server._connections)


class LiveTests(live.LiveCase):
    """`ait monitor --restart-server` stops a server through `status_server.py
    restart`, which allows 5 s for its exit."""

    OWN = live.RestartTests.OWN

    def setUp(self):
        super().setUp()
        self.stubs = Stubs(self, self.base)
        self.env["PATH"] = self.stubs.path

    async def subscriber(self, sock):
        c = await live.Client.open(sock)
        await c.hello(self.OWN)
        await c.send({"type": "subscribe", "id": 1, "overlaps": True})
        state = sp.StreamState()
        state.apply(await c.until("snapshot"))
        return c, state

    def test_results_and_detail_from_a_real_server(self):
        repo = checkout(self)
        self.session("s1", repo.root, "agent-pick-11")
        _, sock, _ = self.ensure("--version", self.OWN, cwd=repo.root)

        async def run():
            c, state = await self.subscriber(sock)
            t0 = time.monotonic()
            while not state.overlaps:
                state.apply(await c.until("delta"))
            # refresh_seconds is 60, so this did not wait for a tick.
            self.assertLess(time.monotonic() - t0, 10.0)
            root = state.sessions["s1"]["project_root"]
            self.assertEqual(co.from_wire(state.overlaps[root], "11", time.time()), low("12"))
            await c.send({"type": "overlap_detail", "id": 9, "root": root, "task": "11"})
            got = await c.until("result", id=9)
            self.assertEqual([(p["task"], p["paths"]) for p in got["peers"]], [("12", ["a.py"])])
            await c.close()

        self.run_async(run())

    def _restart_while_hanging(self, *kinds):
        repos = []
        for i, kind in enumerate(kinds):
            repo = checkout(self)
            repos.append(repo)
            self.stubs.hang(kind, repo.root)
            self.session(f"s{i}", repo.root, "agent-pick-11")
        _, sock, pid = self.ensure("--version", self.OWN, cwd=repos[0].root)

        async def hang():
            c, _state = await self.subscriber(sock)
            await wait_until(lambda: {k for k, _, _ in self.stubs.hung()} >= set(kinds),
                             timeout=live.DEADLINE)
            return c

        async def run():
            client = await hang()
            watch = contextlib.nullcontext()
            if "scan" in kinds:
                watch = LockObserver(repos[kinds.index("scan")].root,
                                     lambda: self.stubs.group_alive("scan"))
            ended = []

            def exit_time():
                t0 = time.monotonic()
                while live._alive(pid) and time.monotonic() - t0 < 10:
                    time.sleep(0.02)
                ended.append(time.monotonic() - t0)

            timer = threading.Thread(target=exit_time)
            with watch as observer:
                timer.start()
                out = await asyncio.to_thread(
                    self.server_cli, "restart", "--version", self.OWN, "--deadline",
                    str(live.DEADLINE), cwd=repos[0].root)
                timer.join()
                if observer is not None:
                    await wait_until(lambda: observer.taken)
            lines = out.stdout.splitlines()
            self.assertEqual(lines[0], f"RETIRED:{sock}|pid={pid}", out.stdout + out.stderr)
            self.pids.add(int(lines[1].rpartition("|")[2]))
            self.assertLess(ended[0], 5.0)
            for kind in kinds:
                self.assertFalse(self.stubs.group_alive(kind), f"a {kind} was left behind")
            if observer is not None:
                self.assertFalse(observer.taken_while_alive)
            await client.close()

        self.run_async(run())

    def test_restart_while_a_lookup_hangs(self):
        self._restart_while_hanging("lookup")

    def test_restart_while_a_scan_hangs(self):
        self._restart_while_hanging("scan")

    def test_restart_while_both_hang(self):
        self._restart_while_hanging("lookup", "scan")


if __name__ == "__main__":
    unittest.main()
