"""In-process tests for the monitor status server (t2037_1).

`StatusServer` on a scratch Unix socket, driven by real protocol clients. Most
tests use `FakeProducer` (the `TmuxMonitor` slice the server calls, with an
ordered call log). The two race tests — pins vs a partial refresh, and a
compare-mode change vs an in-flight tick — drive a REAL `TmuxMonitor` whose tmux
calls are stubbed (`_tmux_async`), because the bug they guard lives in the
producer's own state.

No tmux server is reached. `tests/test_monitor_status_server_live.py` covers the
process lifecycle against an isolated real tmux server.

Run:
  python3 tests/test_monitor_status_server.py
"""
from __future__ import annotations

import asyncio
import contextlib
import errno
import io
import os
import shutil
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / ".aitask-scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "lib"))

os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

import frozen_sitrep  # noqa: E402
from frozen_sitrep_pass import FrozenSitrepPass  # noqa: E402
from monitor import status_protocol as sp  # noqa: E402
from monitor import status_recording as sr  # noqa: E402
from monitor import status_server as ss  # noqa: E402
from monitor.monitor_core import (  # noqa: E402
    SESSION_CONFIG_KEYS, ClassifyResult, PaneCategory, PaneSnapshot, TmuxMonitor,
    TmuxPaneInfo,
)

VERSION = sr.framework_version()
SESSION = "s1"


def pane(pane_id: str, window: str = "agent-pick-1", *, session: str = SESSION,
         category: PaneCategory = PaneCategory.AGENT, shadow_target: str = "") -> TmuxPaneInfo:
    return TmuxPaneInfo(
        window_index="1", window_name=window, pane_index="0", pane_id=pane_id,
        pane_pid=999991, current_command="node", width=80, height=24,
        category=category, session_name=session, shadow_target=shadow_target,
    )


def snap(p: TmuxPaneInfo, content: str = "live", **kw) -> PaneSnapshot:
    return PaneSnapshot(pane=p, content=content, timestamp=0.0, idle_seconds=1.0,
                        is_idle=False, **kw)


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------

class FakeProducer:
    """The `TmuxMonitor` slice `StatusServer` calls. `snaps` / `shadows` are what
    the next commit returns; `calls` logs the order of skip-set publishes and
    captures."""

    def __init__(self, root: Path):
        self.session = SESSION
        self.mapping = {SESSION: root}
        self.snaps: dict = {}
        self.shadows: dict = {}
        self.calls: list = []
        self.skip = frozenset()
        self.session_configs: list = []
        self.overrides: dict = {}
        self.exit_seen = False
        self.control_started = 0
        self.control_closed = 0
        self.started_sessions: list = []
        #: What the producer's TTL-cached session discovery would still return
        #: until `invalidate_sessions_cache` (None: no stale cache).
        self.stale_mapping = None
        self.contents: dict = {}
        self._gen = 0

    async def get_session_to_project_mapping_async(self):
        if self.stale_mapping is not None:
            return dict(self.stale_mapping)
        return dict(self.mapping)

    def invalidate_sessions_cache(self):
        self.stale_mapping = None

    def set_session_configs(self, configs):
        self.session_configs.append(configs)

    def set_parked_agents(self, pairs):
        self.skip = frozenset(pairs)
        self.calls.append(("skip", self.skip))

    async def capture_all_classified_async(self):
        self.calls.append("capture")
        self._gen += 1
        return self._gen, []

    def commit_snapshots(self, gen, classified):
        return dict(self.snaps)

    @property
    def capture_generation(self):
        return self._gen

    async def capture_pane_classified_async(self, pane_id, capture_lines=None):
        self.calls.append(("capture_one", pane_id))
        self._gen += 1
        s = self.snaps.get(pane_id)
        if s is None:
            return self._gen, None, None, None
        return self._gen, s.pane, s.content, ClassifyResult(compare_value=s.content)

    def commit_snapshot(self, gen, p, content, result):
        return self.snaps.get(p.pane_id)

    async def refresh_shadow_snapshot(self, followed):
        self.calls.append(("refresh_shadow", followed))
        return self.shadows.get(followed)

    async def capture_pane_content_async(self, pane_id, capture_lines=None, pane=None):
        if pane_id not in self.contents:
            return None
        return pane, self.contents[pane_id]

    def shadow_snapshots(self):
        return dict(self.shadows)

    def get_compare_mode(self, pane_id):
        return self.overrides.get(pane_id, "stripped")

    def is_compare_mode_overridden(self, pane_id):
        return pane_id in self.overrides

    def set_compare_mode(self, pane_id, mode):
        if mode is None:
            self.overrides.pop(pane_id, None)
        else:
            self.overrides[pane_id] = mode
        return self.get_compare_mode(pane_id)

    def cycle_compare_mode(self, pane_id):
        cur = self.overrides.get(pane_id)
        new = "raw" if cur is None else ("stripped" if cur == "raw" else None)
        return self.set_compare_mode(pane_id, new), new is None

    def get_last_change_wall(self, pane_id):
        return None

    def last_enumerated_sessions(self):
        return frozenset(self.mapping)

    def last_discovered_agents(self):
        return frozenset((s.pane.session_name, s.pane.window_name) for s in self.snaps.values())

    def last_discovered_panes(self):
        return {}

    def last_shadow_evidence(self):
        # t2449: None = the producer offers no shadow-binding evidence.
        return getattr(self, "shadow_evidence", None)

    def control_state(self):
        return SimpleNamespace(value="connected")

    def control_exit_seen(self):
        return self.exit_seen

    # The frozen-agent badge pass: this producer derives none.
    def pause_frozen_sitrep(self):
        pass

    def resume_frozen_sitrep(self, snapshots=()):
        pass

    async def close_frozen_sitrep(self):
        pass

    async def close_control_client(self):
        self.control_closed += 1
        self.exit_seen = False

    async def start_control_client(self):
        self.control_started += 1
        self.started_sessions.append(self.session)
        return True


class FakeMarks:
    def __init__(self):
        self.parked: set = set()

    def refresh(self):
        return False

    def parked_windows(self):
        return set(self.parked)


class FakeTaskCache:
    """window name -> task id; ids in `done` resolve to a Done task."""

    def __init__(self):
        self.ids: dict = {}
        self.done: set = set()
        # Done ids whose run recorded its end; the rest of `done` reads ARCH.
        # None: every done id recorded it.
        self.ended: set | None = None

    def update_session_mapping(self, mapping):
        pass

    def get_task_id_for_pane(self, p):
        return self.ids.get(p.window_name)

    def get_task_info(self, task_id, session_name=""):
        ended = self.done if self.ended is None else self.ended
        return SimpleNamespace(status="Done" if task_id in self.done else "Implementing",
                               task_file_abs=f"/x/aitasks/t{task_id}.md",
                               workflow_done=task_id in ended)


class Client:
    def __init__(self, reader, writer):
        self.reader = reader
        self.writer = writer

    @classmethod
    async def open(cls, path) -> "Client":
        reader, writer = await asyncio.open_unix_connection(
            str(path), limit=sp.MAX_SERVER_LINE_BYTES)
        return cls(reader, writer)

    async def send(self, msg: dict) -> None:
        self.writer.write(sp.encode(msg, direction=sp.CLIENT))
        await self.writer.drain()

    async def recv(self, timeout: float = 3.0):
        line = await asyncio.wait_for(sp.read_line(self.reader), timeout)
        return None if line is None else sp.decode(line, direction=sp.SERVER)

    async def hello(self, *, version: str = VERSION, proto: int = sp.PROTO):
        await self.send({"type": "hello", "proto": proto, "version": version,
                         "client": {"kind": "test"}})
        return await self.recv()

    async def close(self):
        self.writer.close()
        try:
            await self.writer.wait_closed()
        except Exception:  # noqa: BLE001
            pass


async def wait_until(predicate, timeout: float = 3.0, step: float = 0.01):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while not predicate():
        if loop.time() > end:
            raise AssertionError("condition not reached in time")
        await asyncio.sleep(step)


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------

class ServerCase(unittest.IsolatedAsyncioTestCase):
    """A started `StatusServer` over `FakeProducer` on a scratch socket.

    `interval_override` is huge, so ticks happen only on a stale subscribe and
    on `refresh` — the tests drive every generation explicitly."""

    grace = 60.0

    def make_monitor(self, root: Path):
        return FakeProducer(root)

    async def asyncSetUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.sock = self.root / "s.sock"
        self.fake = self.make_monitor(self.root)
        self.marks = FakeMarks()
        self.tasks = FakeTaskCache()
        self.server = ss.StatusServer(
            self.fake, socket_path=self.sock, version=VERSION, project_root=self.root,
            grace=self.grace, marks_view=self.marks, task_cache=self.tasks,
            watchdog_interval=0.02, interval_override=1000.0,
            start_control_client=False, hello_timeout=5.0,
        )
        await self.server.start()
        self.clients: list = []

    async def asyncTearDown(self):
        for c in self.clients:
            await c.close()
        await self.server.close()
        self._tmp.cleanup()

    async def client(self, *, hello: bool = True) -> Client:
        c = await Client.open(self.sock)
        self.clients.append(c)
        if hello:
            welcome = await c.hello()
            self.assertEqual(welcome["type"], "welcome")
        return c

    async def subscribed(self, **sub) -> tuple:
        c = await self.client()
        await c.send({"type": "subscribe", **sub})
        snapshot = await c.recv()
        self.assertEqual(snapshot["type"], "snapshot")
        state = sp.StreamState()
        state.apply(snapshot)
        return c, state, snapshot

    @property
    def realroot(self) -> str:
        return os.path.realpath(str(self.root))


# ---------------------------------------------------------------------------
# Handshake
# ---------------------------------------------------------------------------

class HandshakeTests(ServerCase):

    async def test_welcome(self):
        c = await self.client(hello=False)
        welcome = await c.hello()
        self.assertEqual(welcome["type"], "welcome")
        self.assertEqual(welcome["server"]["impl"], "python")
        self.assertEqual(welcome["server"]["pid"], os.getpid())
        self.assertEqual(welcome["version"], VERSION)
        self.assertEqual(welcome["proto"], sp.PROTO)

    async def test_version_mismatch_closes(self):
        c = await self.client(hello=False)
        err = await c.hello(version=VERSION + "-other")
        self.assertEqual(err["code"], "version_mismatch")
        self.assertEqual(err["server_version"], VERSION)
        self.assertIsNone(await c.recv())

    async def test_proto_mismatch_closes(self):
        c = await self.client(hello=False)
        err = await c.hello(proto=sp.PROTO + 98)
        self.assertEqual(err["code"], "proto_mismatch")
        self.assertEqual(err["server_proto"], sp.PROTO)
        self.assertIsNone(await c.recv())

    async def test_request_before_hello_closes(self):
        c = await self.client(hello=False)
        await c.send({"type": "subscribe", "id": 7})
        err = await c.recv()
        self.assertEqual((err["code"], err.get("id")), ("bad_message", 7))
        self.assertIsNone(await c.recv())

    async def test_hello_timeout_closes(self):
        self.server.hello_timeout = 0.2
        c = await self.client(hello=False)
        err = await c.recv()
        self.assertEqual(err["code"], "bad_message")
        self.assertIsNone(await c.recv())

    async def test_unknown_type_keeps_connection(self):
        c = await self.client()
        c.writer.write(b'{"type":"frobnicate","id":"q"}\n')
        await c.writer.drain()
        err = await c.recv()
        self.assertEqual((err["code"], err.get("id")), ("unknown_type", "q"))
        await c.send({"type": "set_pins", "id": 1, "pins": []})
        self.assertEqual((await c.recv())["type"], "result")


# ---------------------------------------------------------------------------
# Generations and ordering
# ---------------------------------------------------------------------------

class OrderingTests(ServerCase):

    def setUp(self):
        self.p1, self.p2 = pane("%1", "agent-a"), pane("%2", "agent-b")

    async def test_contiguous_deltas_resync_and_result_order(self):
        self.fake.snaps = {"%1": snap(self.p1, "one"), "%2": snap(self.p2, "two")}
        a, sa, snap_a = await self.subscribed(id="a1")
        self.assertEqual((snap_a["gen"], snap_a.get("id")), (1, "a1"))
        b, sb, snap_b = await self.subscribed()
        self.assertEqual(snap_b["gen"], 1, "a fresh state is not re-ticked")

        self.fake.snaps["%1"] = snap(self.p1, "one-b")
        await a.send({"type": "refresh", "id": "r1"})
        delta = await a.recv()
        result = await a.recv()
        self.assertEqual((delta["type"], delta["gen"]), ("delta", 2))
        self.assertEqual((result["type"], result["request"], result["gen"], result["id"]),
                         ("result", "refresh", 2, "r1"),
                         "the refresh result follows the delta carrying its gen")
        sa.apply(delta)
        self.assertEqual(sa.records()["%1"]["content"], "one-b")
        db = await b.recv()
        self.assertEqual(db["gen"], 2)
        sb.apply(db)

        # Resync mid-stream: the reply snapshot's gen equals the last delta.
        self.fake.snaps["%2"] = snap(self.p2, "two-b")
        await a.send({"type": "refresh"})
        self.assertEqual((await b.recv())["gen"], 3)
        await b.send({"type": "subscribe", "id": "b2"})
        resync = await b.recv()
        self.assertEqual((resync["type"], resync["gen"], resync["id"]), ("snapshot", 3, "b2"))
        sb.apply(resync)
        await a.send({"type": "refresh"})
        nxt = await b.recv()
        self.assertEqual((nxt["type"], nxt["gen"]), ("delta", 4))
        self.assertIsNotNone(sb.apply(nxt))

    async def test_set_content_reply_and_filtered_deltas(self):
        self.fake.snaps = {"%1": snap(self.p1, "one"), "%2": snap(self.p2, "two")}
        a, sa, _ = await self.subscribed()
        await a.send({"type": "set_content", "id": 5, "content": ["%2"]})
        reply = await a.recv()
        self.assertEqual((reply["type"], reply["id"], reply["gen"]), ("snapshot", 5, 1))
        self.assertNotIn("content", reply["panes"]["%1"])
        self.assertEqual(reply["panes"]["%2"]["content"], "two")
        self.fake.snaps["%1"] = snap(self.p1, "one-changed")
        await a.send({"type": "refresh"})
        delta = await a.recv()
        self.assertEqual(delta["gen"], 2)
        self.assertNotIn("%1", delta.get("panes", {}),
                         "a content-only patch of an unselected pane is not sent")

    async def test_set_content_requires_subscribe(self):
        c = await self.client()
        await c.send({"type": "set_content", "content": "none"})
        self.assertEqual((await c.recv())["code"], "not_subscribed")

    async def test_failed_capture_is_removed_then_returns_full(self):
        self.fake.snaps = {"%1": snap(self.p1, "one"), "%2": snap(self.p2, "two")}
        a, sa, _ = await self.subscribed()
        del self.fake.snaps["%2"]
        await a.send({"type": "refresh"})
        delta = await a.recv()
        self.assertEqual(delta["removed"], ["%2"])
        sa.apply(delta)
        self.fake.snaps["%2"] = snap(self.p2, "two")
        await a.recv()  # the refresh result
        await a.send({"type": "refresh"})
        delta = await a.recv()
        self.assertIn("content", delta["panes"]["%2"], "a returning pane is a full record")
        sa.apply(delta)


# ---------------------------------------------------------------------------
# Pins and the skip set
# ---------------------------------------------------------------------------

class SkipSetTests(ServerCase):

    def last_skip_before_last_capture(self):
        last_capture = max(i for i, c in enumerate(self.fake.calls) if c == "capture")
        skips = [c for c in self.fake.calls[:last_capture] if isinstance(c, tuple) and c[0] == "skip"]
        self.assertTrue(skips, "no skip set was published before the capture")
        return skips[-1][1]

    async def test_skip_set_is_global_minus_union_of_pins(self):
        self.marks.parked = {(self.realroot, "agent-p7"), (self.realroot, "agent-p8")}
        a, _, _ = await self.subscribed(pins=[[SESSION, "agent-p7"]])
        self.assertEqual(self.last_skip_before_last_capture(),
                         {(SESSION, "agent-p8")})

        b, _, _ = await self.subscribed(pins=[[SESSION, "agent-p8"]])
        self.assertEqual(self.fake.skip, frozenset(), "both parked agents are pinned")

        await b.send({"type": "set_pins", "id": 2, "pins": "all"})
        self.assertEqual((await b.recv())["request"], "set_pins")
        await a.send({"type": "refresh"})
        self.assertEqual((await a.recv())["type"], "delta")
        self.assertEqual((await a.recv())["request"], "refresh")
        self.assertEqual(self.last_skip_before_last_capture(), frozenset())

        await b.close()
        self.clients.remove(b)
        await wait_until(lambda: self.fake.skip == {(SESSION, "agent-p8")})

        await a.send({"type": "set_pins", "pins": []})
        self.assertEqual((await a.recv())["request"], "set_pins")
        self.assertEqual(self.fake.skip, {(SESSION, "agent-p7"), (SESSION, "agent-p8")})

    async def test_pins_before_subscribe_do_not_count(self):
        self.marks.parked = {(self.realroot, "agent-p7")}
        c = await self.client()
        await c.send({"type": "set_pins", "pins": "all"})
        await c.recv()
        a, _, _ = await self.subscribed()
        self.assertEqual(self.last_skip_before_last_capture(), {(SESSION, "agent-p7")})


# ---------------------------------------------------------------------------
# completed, compare mode, capture, refresh interval
# ---------------------------------------------------------------------------

class MembersTests(ServerCase):

    async def test_completed_excludes_parked_and_globally_parked(self):
        p1, p2, p3, p4 = (pane("%1", "agent-pick-11"), pane("%2", "agent-pick-12"),
                          pane("%3", "agent-pick-13"), pane("%4", "agent-pick-14"))
        self.tasks.ids = {"agent-pick-11": "11", "agent-pick-12": "12",
                          "agent-pick-13": "13", "agent-pick-14": "14"}
        self.tasks.done = {"11", "12", "13"}
        self.marks.parked = {(self.realroot, "agent-pick-12"), (self.realroot, "agent-pick-13")}
        self.fake.snaps = {
            "%1": snap(p1),
            "%2": snap(p2),                          # pinned live by someone, globally parked
            "%3": snap(p3, "", parked=True),         # parked placeholder
            "%4": snap(p4),                          # not done
        }
        _, state, snapshot = await self.subscribed(pins=[[SESSION, "agent-pick-12"]])
        self.assertEqual(snapshot["completed"], ["%1"])
        self.assertEqual(sorted(map(tuple, snapshot["parked"])),
                         [(SESSION, "agent-pick-12"), (SESSION, "agent-pick-13")])

    async def test_completed_is_done_only_not_archived(self):
        """`completed` is the blue DONE: an archived task whose run has not
        recorded its end (ARCH) is not in it."""
        p1, p2 = pane("%1", "agent-pick-11"), pane("%2", "agent-pick-12")
        self.tasks.ids = {"agent-pick-11": "11", "agent-pick-12": "12"}
        self.tasks.done = {"11", "12"}
        self.tasks.ended = {"11"}
        self.fake.snaps = {"%1": snap(p1), "%2": snap(p2)}
        _, _, snapshot = await self.subscribed()
        self.assertEqual(snapshot["completed"], ["%1"])

    async def test_compare_mode_is_shared(self):
        self.fake.snaps = {"%1": snap(pane("%1"))}
        a, _, _ = await self.subscribed()
        b, sb, _ = await self.subscribed()
        await a.send({"type": "set_compare_mode", "id": 1, "pane": "%1", "mode": "raw"})
        res = await a.recv()
        self.assertEqual((res["mode"], res["following_default"]), ("raw", False))
        await a.send({"type": "refresh"})
        delta = await b.recv()
        self.assertEqual(delta["panes"]["%1"]["compare_mode"], "raw")
        self.assertTrue(delta["panes"]["%1"]["compare_override"])
        await a.recv(); await a.recv()  # a's delta and refresh result
        await a.send({"type": "cycle_compare_mode", "pane": "%1"})
        res = await a.recv()
        self.assertEqual((res["request"], res["mode"]), ("cycle_compare_mode", "stripped"))
        await a.send({"type": "set_compare_mode", "pane": "%9", "mode": None})
        self.assertEqual((await a.recv())["code"], "not_found")

    async def test_capture_tail_and_not_found(self):
        self.fake.snaps = {"%1": snap(pane("%1"))}
        self.fake.contents = {"%1": "l1\nl2\nl3\n"}
        a, _, _ = await self.subscribed()
        await a.send({"type": "capture", "id": "c", "pane": "%1", "lines": 2})
        res = await a.recv()
        self.assertEqual((res["pane"], res["content"], res["id"]), ("%1", "l2\nl3\n", "c"))
        await a.send({"type": "capture", "pane": "%55", "lines": 2})
        self.assertEqual((await a.recv())["code"], "not_found")

    async def test_capture_of_a_shadow_pane(self):
        self.fake.snaps = {"%1": snap(pane("%1"))}
        self.fake.shadows = {"%1": snap(pane("%12", "agent-pick-1", shadow_target="%1"), "sh")}
        self.fake.contents = {"%12": "shadow text\n"}
        a, _, snapshot = await self.subscribed()
        self.assertIn("%1", snapshot["shadows"])
        await a.send({"type": "capture", "pane": "%12", "lines": 5})
        self.assertEqual((await a.recv())["content"], "shadow text\n")

    async def test_only_session_config_keys_reach_the_producer(self):
        cfg = self.root / "aitasks" / "metadata"
        cfg.mkdir(parents=True)
        (cfg / "project_config.yaml").write_text(
            "tmux:\n  monitor:\n    refresh_seconds: 2\n    idle_threshold_seconds: 9\n")
        await self.subscribed()
        published = self.fake.session_configs[-1][SESSION]
        self.assertLessEqual(set(published), set(SESSION_CONFIG_KEYS))
        self.assertEqual(published["idle_threshold"], 9.0)
        # The row freshness tolerance is per project, so its interval is too.
        self.assertEqual(published["refresh_seconds"], 2.0)


class IntervalTests(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.cache = ss.ProjectConfigCache()

    def tearDown(self):
        self._tmp.cleanup()

    def project(self, name: str, refresh=None, *, file: bool = True) -> Path:
        root = self.base / name
        meta = root / "aitasks" / "metadata"
        meta.mkdir(parents=True)
        if file:
            body = "tmux:\n  monitor:\n"
            body += f"    refresh_seconds: {refresh}\n" if refresh is not None else "    capture_lines: 100\n"
            (meta / "project_config.yaml").write_text(body)
        return root

    def interval(self, *roots) -> float:
        return ss.tick_interval([self.cache.get(r) for r in roots])

    def test_minimum_over_projects(self):
        self.assertEqual(self.interval(self.project("a", 7), self.project("b", 2)), 2.0)

    def test_default_is_resolved_per_project_before_the_minimum(self):
        self.assertEqual(self.interval(self.project("a", 7), self.project("b")), 3.0)
        self.assertEqual(self.interval(self.project("c", 7), self.project("d", file=False)), 3.0)

    def test_clamp(self):
        self.assertEqual(self.interval(self.project("a", 0.2)), 1.0)
        self.assertEqual(self.interval(self.project("b", 500)), 60.0)

    def test_invalid_values_resolve_to_the_default(self):
        for i, bad in enumerate(['"fast"', "true", "0", "-1", ".nan"]):
            with self.subTest(value=bad):
                self.assertEqual(self.interval(self.project(f"x{i}", 7),
                                               self.project(f"y{i}", bad)), 3.0)

    def test_nothing_mapped(self):
        self.assertEqual(ss.tick_interval([]), 3.0)

    def test_an_oversized_integer_clamps_instead_of_overflowing(self):
        self.assertEqual(ss.refresh_seconds_of({"monitor": {"refresh_seconds": 10 ** 400}}), 60.0)
        root = self.project("huge", "1" + "0" * 400)
        self.assertEqual(self.interval(root), 60.0)
        self.assertEqual(self.interval(root, self.project("small", 2)), 2.0)

    def test_cache_rereads_on_change(self):
        root = self.project("a", 7)
        self.assertEqual(self.cache.get(root).refresh_seconds, 7.0)
        (root / "aitasks" / "metadata" / "project_config.yaml").write_text(
            "tmux:\n  monitor:\n    refresh_seconds: 4.5\n")
        self.assertEqual(self.cache.get(root).refresh_seconds, 4.5)


class SchedulingTests(ServerCase):
    """Review findings: full-scan cadence, resync selection order, retry pacing."""

    def fast_ticks(self, interval: float) -> None:
        self.server._interval_override = interval
        self.server.interval = interval

    def captures(self) -> int:
        return sum(1 for c in self.fake.calls if c == "capture")

    async def drain(self, client: Client, seconds: float) -> list:
        msgs = []
        loop = asyncio.get_running_loop()
        end = loop.time() + seconds
        while loop.time() < end:
            try:
                msgs.append(await client.recv(timeout=max(0.01, end - loop.time())))
            except asyncio.TimeoutError:
                break
        return msgs

    async def test_partial_refreshes_do_not_postpone_full_scans(self):
        self.fake.snaps = {"%1": snap(pane("%1"))}
        self.fast_ticks(0.1)
        a, _, _ = await self.subscribed()
        before = self.captures()
        for _ in range(12):
            await a.send({"type": "refresh", "panes": ["%1"]})
            await asyncio.sleep(0.04)
        await self.drain(a, 0.05)
        self.assertGreaterEqual(self.captures() - before, 3,
                                "sustained partial refreshes starved full discovery")

    async def test_resync_tick_delta_uses_the_old_selection(self):
        self.fake.snaps = {"%1": snap(pane("%1"))}
        shadow_pane = pane("%12", shadow_target="%1")
        self.fake.shadows = {"%1": snap(shadow_pane, "sh-1")}
        b, state, first = await self.subscribed(include_shadows=False)
        self.assertEqual(first["shadows"], {})
        self.fake.shadows = {"%1": snap(shadow_pane, "sh-2")}
        self.server._last_full_tick = self.server._clock() - 10_000   # force a stale resync
        await b.send({"type": "subscribe", "id": "re", "include_shadows": True})
        delta = await b.recv()
        reply = await b.recv()
        self.assertEqual(delta["type"], "delta")
        self.assertNotIn("shadows", delta,
                         "the prerequisite tick's delta used the NEW selection")
        state.apply(delta)
        self.assertEqual((reply["type"], reply["id"]), ("snapshot", "re"))
        self.assertEqual(reply["shadows"]["%1"]["content"], "sh-2")
        state.apply(reply)

    async def test_failed_ticks_are_paced_and_the_loop_stays_responsive(self):
        attempts = []

        async def broken():
            attempts.append(self.server._clock())
            # Yield once, so an unpaced retry loop shows up as a burst of
            # counted attempts rather than starving the test itself.
            await asyncio.sleep(0)
            raise RuntimeError("bad config")
        self.fake.get_session_to_project_mapping_async = broken
        self.fast_ticks(0.05)
        a, _, snapshot = await self.subscribed()
        self.assertEqual(snapshot["gen"], 0, "a failed tick pretended a generation")
        loop = asyncio.get_running_loop()
        started = loop.time()
        await asyncio.sleep(0.5)
        elapsed = loop.time() - started
        self.assertLessEqual(len(attempts), elapsed / 0.05 + 3,
                             f"{len(attempts)} attempts in {elapsed:.2f}s: retries are not paced")
        self.assertGreaterEqual(len(attempts), 3, "a failed tick is never retried")
        t0 = loop.time()
        await a.send({"type": "set_pins", "pins": []})
        self.assertEqual((await a.recv(timeout=1.0))["request"], "set_pins")
        self.assertLess(loop.time() - t0, 0.5, "the loop is starved by retries")
        self.assertEqual(self.server._encoder.gen, 0)


# ---------------------------------------------------------------------------
# Lifecycle: idle, %exit, socket replaced, slow client
# ---------------------------------------------------------------------------

class LifecycleTests(ServerCase):
    grace = 0.3

    async def test_idle_exit_with_no_subscriber(self):
        reason = await asyncio.wait_for(self.server.serve_until_exit(), 5)
        self.assertEqual(reason, "idle")
        self.assertFalse(self.sock.exists())
        self.assertNotIn("capture", self.fake.calls, "ticks run only with subscribers")

    async def test_idle_grace_restarts_when_the_last_subscriber_leaves(self):
        a, _, _ = await self.subscribed()
        await asyncio.sleep(0.5)
        self.assertIsNone(self.server.exit_reason, "a subscriber holds the server")
        await a.close()
        self.clients.remove(a)
        reason = await asyncio.wait_for(self.server.serve_until_exit(), 5)
        self.assertEqual(reason, "idle")

    async def test_exit_seen_with_tmux_gone_exits(self):
        self.server.grace = 60
        self.server._probe_tmux = lambda: None
        self.fake.exit_seen = True
        reason = await asyncio.wait_for(self.server.serve_until_exit(), 5)
        self.assertEqual(reason, "exit_seen")

    async def test_exit_seen_from_a_session_detach_restarts_the_control_client(self):
        self.server.grace = 60
        self.server._probe_tmux = lambda: "/tmp/tmux-x/default"
        self.server._expected_tmux_socket = "/tmp/tmux-x/default"
        self.fake.exit_seen = True
        await wait_until(lambda: self.fake.control_started >= 1)
        self.assertGreaterEqual(self.fake.control_closed, 1)
        self.assertIsNone(self.server.exit_reason)
        c = await self.client()   # still serving
        await c.send({"type": "set_pins", "pins": []})
        self.assertEqual((await c.recv())["type"], "result")

    async def test_restart_after_exit_skips_the_session_that_went_away(self):
        # The last tick's mapping still lists the destroyed session; the
        # restart must pick from the live sessions instead (t2245).
        self.server.grace = 60
        self.server._probe_tmux = lambda: "/tmp/tmux-x/default"
        self.server._expected_tmux_socket = "/tmp/tmux-x/default"
        self.server._mapping = {SESSION: self.root, "s2": self.root}
        self.fake.stale_mapping = {SESSION: self.root, "s2": self.root}
        self.fake.mapping = {"s2": self.root}
        self.fake.exit_seen = True
        await wait_until(lambda: self.fake.control_started >= 1)
        self.assertEqual(self.fake.started_sessions, ["s2"])

    async def test_socket_replaced_exits_and_leaves_the_stranger(self):
        self.server.grace = 60
        os.unlink(self.sock)
        stranger = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        stranger.bind(str(self.sock))
        try:
            ino = os.lstat(self.sock).st_ino
            reason = await asyncio.wait_for(self.server.serve_until_exit(), 5)
            self.assertEqual(reason, "socket_replaced")
            self.assertEqual(os.lstat(self.sock).st_ino, ino, "the stranger's socket was removed")
        finally:
            stranger.close()

    async def test_slow_subscriber_is_dropped_alone(self):
        self.server.grace = 60
        self.server.outbound_limit = 3
        self.server.writer_close_timeout = 0.1
        self.fake.snaps = {"%1": snap(pane("%1"))}
        slow, _, _ = await self.subscribed()
        (conn,) = list(self.server._connections)

        async def never():
            await asyncio.Event().wait()
        conn.writer.drain = never
        fast, sf, _ = await self.subscribed()
        for i in range(8):
            self.fake.snaps["%1"] = snap(pane("%1"), f"v{i}")
            await self.server.run_tick()
            delta = await fast.recv()
            self.assertIsNotNone(sf.apply(delta))
        await wait_until(lambda: conn not in self.server._connections)
        self.assertEqual(len(self.server._connections), 1)


# ---------------------------------------------------------------------------
# Recorder against the server
# ---------------------------------------------------------------------------

class RecordTests(ServerCase):

    async def test_record_connect_then_check(self):
        p1 = pane("%1")
        self.fake.snaps = {"%1": snap(p1, "a")}
        out = self.root / "rec.jsonl"
        recording = asyncio.create_task(sr.record_connect(self.sock, out, max_deltas=3))
        await wait_until(lambda: self.server._subscriber_count() == 1)
        driver = await self.client()
        for i in range(3):
            self.fake.snaps = {"%1": snap(p1, f"a{i}")}
            if i == 1:
                self.fake.snaps["%2"] = snap(pane("%2", "agent-b"), "b")
            await driver.send({"type": "refresh"})
            await driver.recv()
        result = await asyncio.wait_for(recording, 5)
        self.assertTrue(result.published, result.reason)
        summary = sr.check_recording(out)
        self.assertEqual(summary["deltas"], 3)


# ---------------------------------------------------------------------------
# Races against a REAL TmuxMonitor (tmux stubbed)
# ---------------------------------------------------------------------------

def list_panes_line(pane_id: str, window: str, win_idx: str, *,
                    frozen: str = "", pid: int = 999991) -> str:
    # The 16-field `_LIST_PANES_FORMAT` record; pid 999991 is no companion.
    return "\t".join([win_idx, window, "0", pane_id, str(pid), "node", "80", "24",
                      "", "10", "", frozen, "", "", "0", ""])


class StubTmux:
    def __init__(self, windows: dict, contents: dict):
        self.windows = windows          # pane id -> (window, index)
        self.contents = contents        # pane id -> capture text
        self.frozen: dict = {}          # pane id -> (record id, stand-in pid)
        self.captured: list = []

    async def __call__(self, args, timeout=5.0):
        if args and args[0] == "list-panes":
            lines = []
            for pane_id, (window, index) in self.windows.items():
                record, pid = self.frozen.get(pane_id, ("", 999991))
                lines.append(list_panes_line(pane_id, window, index,
                                             frozen=record, pid=pid))
            return 0, "\n".join(lines) + "\n"
        if args and args[0] == "capture-pane":
            pane_id = args[args.index("-t") + 1]
            self.captured.append(pane_id)
            if pane_id not in self.contents:
                return 1, ""
            return 0, self.contents[pane_id]
        return 1, ""


class RealProducerCase(ServerCase):

    def make_monitor(self, root: Path):
        mon = TmuxMonitor(session=SESSION)
        self.stub = StubTmux({}, {})
        mon._tmux_async = self.stub
        # The tick's shared-option reads (t2522) are subprocesses, outside
        # `_tmux_async`: stub them too, so no tmux server is reached.
        mon.tmux_run_subprocess_async = self.stub

        async def sessions():
            return [SESSION]

        async def mapping():
            return {SESSION: root}

        mon._target_sessions_async = sessions
        mon.get_session_to_project_mapping_async = mapping
        return mon


class PinsThenPartialRefreshTests(RealProducerCase):

    async def test_set_pins_takes_effect_on_the_next_partial_refresh(self):
        self.stub.windows = {"%7": ("agent-p7", "1")}
        self.stub.contents = {"%7": "live seven\n"}
        self.marks.parked = {(self.realroot, "agent-p7")}
        a, state, snapshot = await self.subscribed()
        self.assertTrue(snapshot["panes"]["%7"]["parked"], "parked placeholder first")
        self.assertNotIn("%7", self.stub.captured)

        await a.send({"type": "set_pins", "pins": [[SESSION, "agent-p7"]]})
        await a.recv()
        await a.send({"type": "refresh", "panes": ["%7"]})
        delta = await a.recv()
        state.apply(delta)
        rec = state.records()["%7"]
        self.assertFalse(rec["parked"], "the pin was ignored by the single-pane capture")
        self.assertEqual(rec["content"], "live seven\n")
        await a.recv()  # refresh result

        await a.send({"type": "set_pins", "pins": []})
        await a.recv()
        await a.send({"type": "refresh", "panes": ["%7"]})
        delta = await a.recv()
        state.apply(delta)
        self.assertTrue(state.records()["%7"]["parked"], "the removed pin still applied")

    async def test_set_pins_republishes_before_any_capture(self):
        """The `set_pins` guard alone: the producer's skip set changes with the
        `result`, before any capture route could republish it."""
        mon = self.server.monitor
        self.stub.windows = {"%7": ("agent-p7", "1")}
        self.stub.contents = {"%7": "live seven\n"}
        self.marks.parked = {(self.realroot, "agent-p7")}
        a, _, _ = await self.subscribed()
        self.assertEqual(mon._parked_agents, {(SESSION, "agent-p7")})
        await a.send({"type": "set_pins", "pins": [[SESSION, "agent-p7"]]})
        await a.recv()
        self.assertEqual(mon._parked_agents, frozenset())

    async def test_partial_refresh_republishes_a_marks_change(self):
        """The partial-refresh guard alone: the agent is unparked in the marks
        store after the last tick, with no `set_pins` in between."""
        self.stub.windows = {"%7": ("agent-p7", "1")}
        self.stub.contents = {"%7": "live seven\n"}
        self.marks.parked = {(self.realroot, "agent-p7")}
        a, state, snapshot = await self.subscribed()
        self.assertTrue(snapshot["panes"]["%7"]["parked"])
        self.marks.parked = set()
        await a.send({"type": "refresh", "panes": ["%7"]})
        delta = await a.recv()
        state.apply(delta)
        self.assertFalse(state.records()["%7"]["parked"],
                         "the partial refresh captured under a stale skip set")


class CompareModeRaceTests(RealProducerCase):
    """A compare-mode change sent while a tick is blocked inside its offloaded
    classify. Serialized, the old tick's commit lands first and the setter then
    drops the baseline; unserialized (control), the old tick writes a
    stripped-form baseline AFTER the setter."""

    CONTENT = "\x1b[31mhello\x1b[0m\n"

    def install_barrier(self):
        self.block = False
        self.entered = asyncio.Event()
        self.gate = asyncio.Event()
        mon = self.server.monitor

        async def offload(fn):
            if self.block:
                self.entered.set()
                await self.gate.wait()
            return fn()
        mon._run_offloaded = offload

    async def start_blocked_tick(self, a: Client):
        self.block = True
        await a.send({"type": "refresh", "id": "tick"})
        await asyncio.wait_for(self.entered.wait(), 3)

    async def test_serialized_mode_change_leaves_no_stale_baseline(self):
        mon = self.server.monitor
        self.stub.windows = {"%1": ("agent-a", "1")}
        self.stub.contents = {"%1": self.CONTENT}
        self.install_barrier()
        a, state, _ = await self.subscribed()
        await self.start_blocked_tick(a)
        await a.send({"type": "set_compare_mode", "id": "mode", "pane": "%1", "mode": "raw"})
        await asyncio.sleep(0.05)
        self.block = False
        self.gate.set()
        order = [await a.recv() for _ in range(3)]
        kinds = [(m["type"], m.get("id")) for m in order]
        self.assertLess(kinds.index(("delta", None)), kinds.index(("result", "mode")),
                        f"the mode result overtook the in-flight tick: {kinds}")
        self.assertNotIn("%1", mon._last_content,                                 # (b)
                         "a stale baseline was written after the setter dropped it")
        await a.send({"type": "refresh"})
        await a.recv(); await a.recv()
        self.assertEqual(mon._last_content["%1"], self.CONTENT)                    # (c)
        changed_at = mon._last_change_time["%1"]
        await a.send({"type": "refresh"})
        await a.recv(); await a.recv()
        self.assertEqual(mon._last_change_time["%1"], changed_at,                  # (d)
                         "an unchanged capture reset the idle clock")

    async def test_control_unserialized_setter_leaves_a_stale_baseline(self):
        mon = self.server.monitor
        self.stub.windows = {"%1": ("agent-a", "1")}
        self.stub.contents = {"%1": self.CONTENT}
        self.install_barrier()
        a, _, _ = await self.subscribed()
        await self.start_blocked_tick(a)
        mon.set_compare_mode("%1", "raw")      # bypasses the producer lock
        self.block = False
        self.gate.set()
        await a.recv(); await a.recv()
        self.assertIn("%1", mon._last_content,
                      "the race did not manifest, so the serialized test proves nothing")
        self.assertEqual(mon._last_content["%1"], "hello\n", "a stripped-form baseline")


# ---------------------------------------------------------------------------
# The frozen-agent sitrep badge (a REAL TmuxMonitor, a scripted tracker)
# ---------------------------------------------------------------------------

class BadgeTracker:
    """`FrozenSitrepTracker.states` over one scripted answer: `state` is what
    the stores say now. Clear `gate` to hold a read."""

    def __init__(self):
        self.state = frozen_sitrep.NOTHING
        self.calls = 0
        self.gate = threading.Event()
        self.gate.set()

    def states(self, ids):
        self.calls += 1
        state = self.state
        self.gate.wait(10)
        return {rid: frozen_sitrep.FrozenSitrepState(state, instance=(rid, "%3", 100))
                for rid in ids}


class FrozenSitrepTests(RealProducerCase):
    """The producer derives the badge once, off the tick, and no verdict from
    before a pause (no subscriber) reaches a later subscriber."""

    RID = "0123abcd"

    def make_monitor(self, root: Path):
        mon = super().make_monitor(root)
        self.stub.windows = {"%3": ("agent-f3", "1")}
        self.stub.frozen = {"%3": (self.RID, 100)}
        self.tracker = BadgeTracker()
        self.addCleanup(self.tracker.gate.set)
        mon._frozen_pass = FrozenSitrepPass(self.tracker)
        return mon

    async def derived(self) -> None:
        await asyncio.wait_for(self.fake._frozen_pass._task, 5)

    async def refresh(self, client: Client) -> dict:
        """The delta of a full refresh (its result consumed)."""
        await client.send({"type": "refresh", "id": "r"})
        delta = await client.recv()
        self.assertEqual(delta["type"], "delta", delta)
        self.assertEqual((await client.recv())["type"], "result")
        return delta

    @staticmethod
    def badge(state: sp.StreamState) -> str:
        return state.records()["%3"]["frozen_sitrep"]

    def published(self) -> str:
        return self.server._encoder.frame().panes["%3"]["frozen_sitrep"]

    async def badged(self, **sub) -> tuple:
        """A subscriber that was shown the safe badge."""
        client, state, snapshot = await self.subscribed(**sub)
        self.assertEqual(self.badge(state), "", "a badge before any pass ran")
        await self.derived()
        state.apply(await self.refresh(client))
        self.assertEqual(self.badge(state), frozen_sitrep.NOTHING)
        return client, state

    async def leave(self, client: Client) -> None:
        await client.close()
        self.clients.remove(client)
        await wait_until(lambda: self.server._subscriber_count() == 0)

    async def assert_clean_reconnect(self) -> None:
        """A new subscriber sees no old verdict; the next delta is contiguous
        and brings the current one."""
        client, state, _ = await self.subscribed()
        self.assertEqual(self.badge(state), "", "a verdict from before the pause")
        await self.derived()
        state.apply(await self.refresh(client))       # raises on a gap
        self.assertEqual(self.badge(state), frozen_sitrep.UNHARVESTED)

    async def test_a_verdict_arrives_in_a_later_generation(self):
        await self.badged()

    async def test_a_verdict_that_ends_is_sent_as_empty(self):
        """A patch cannot remove a member: a re-freeze must still encode."""
        client, state = await self.badged()
        self.stub.frozen["%3"] = (self.RID, 200)
        state.apply(await self.refresh(client))
        self.assertEqual(self.badge(state), "")

    async def test_a_held_pass_delays_no_tick(self):
        self.tracker.gate.clear()
        client, state, _ = await self.subscribed()
        await wait_until(lambda: self.tracker.calls == 1)
        for _ in range(3):
            state.apply(await asyncio.wait_for(self.refresh(client), 2))
        self.assertEqual(self.tracker.calls, 1)
        self.assertEqual(self.badge(state), "")

    async def test_nothing_is_derived_without_a_subscriber(self):
        await self.server.run_tick()
        self.assertIsNone(self.fake._frozen_pass._task)

    async def test_another_subscriber_and_a_resync_keep_the_badge(self):
        a, state = await self.badged()
        _, second, snapshot = await self.subscribed()
        self.assertEqual(self.badge(second), frozen_sitrep.NOTHING)
        self.assertEqual(snapshot["gen"], state.gen, "nothing was scrubbed")
        await a.send({"type": "subscribe"})
        state.apply(await a.recv())
        self.assertEqual(self.badge(state), frozen_sitrep.NOTHING)

    async def test_a_quick_reconnect_never_sees_the_old_verdict(self):
        client, _ = await self.badged()
        await self.leave(client)
        self.tracker.state = frozen_sitrep.UNHARVESTED
        self.assertEqual(self.published(), frozen_sitrep.NOTHING,
                         "nothing to scrub, so this proves nothing")
        with mock.patch.object(self.server, "_tick_locked",
                               side_effect=AssertionError("the state was stale")):
            c, state, _ = await self.subscribed()
        self.assertEqual(self.badge(state), "")
        await self.derived()
        state.apply(await self.refresh(c))
        self.assertEqual(self.badge(state), frozen_sitrep.UNHARVESTED)

    async def test_the_last_subscriber_leaves_during_a_tick(self):
        for route in ("_tmux_async", "tmux_run_subprocess_async"):
            with self.subTest(held=route):
                self.tracker.state = frozen_sitrep.NOTHING
                client, _ = await self.badged()
                calls = self.tracker.calls
                entered, gate = asyncio.Event(), asyncio.Event()

                async def held(args, timeout=5.0):
                    entered.set()
                    await gate.wait()
                    return await self.stub(args, timeout)

                with mock.patch.object(self.fake, route, held), \
                        mock.patch.object(ss, "OPTION_READ_TIMEOUT", 5.0):
                    tick = asyncio.create_task(self.server.run_tick())
                    await asyncio.wait_for(entered.wait(), 3)
                    await self.leave(client)
                    self.tracker.state = frozen_sitrep.UNHARVESTED
                    gate.set()
                    self.assertIsNotNone(await asyncio.wait_for(tick, 3))
                await asyncio.sleep(0.05)
                # Held in capture, the tick commits after the pause: it stamps
                # nothing. Held in the option reads, it had already stamped.
                self.assertEqual(self.published(), "" if route == "_tmux_async"
                                 else frozen_sitrep.NOTHING)
                self.assertLessEqual(self.tracker.calls, calls + (
                    0 if route == "_tmux_async" else 1))
                await self.assert_clean_reconnect()
                await self.leave(self.clients[-1])

    async def test_the_last_subscriber_leaves_before_the_pass_first_runs(self):
        """The commit has scheduled a pass that has not had an event-loop turn.
        It must not read during the pause and then show that verdict to the next
        subscriber while the fresh read is still running."""
        client, _ = await self.badged()
        await self.derived()
        calls = self.tracker.calls
        conn, = self.server._connections
        real_commit = self.fake.commit_snapshots

        def commit_then_drop(gen, classified):
            snaps = real_commit(gen, classified)
            self.assertFalse(self.fake._frozen_pass._task.done(), "no pass scheduled")
            self.server._drop(conn)
            return snaps

        with mock.patch.object(self.fake, "commit_snapshots", commit_then_drop):
            await self.server.run_tick()
        await self.derived()
        await self.leave(client)
        self.assertEqual(self.tracker.calls, calls, "a read during the pause")

        self.tracker.state = frozen_sitrep.UNHARVESTED
        self.tracker.gate.clear()
        c, state, _ = await self.subscribed()
        self.assertEqual(self.badge(state), "")
        await wait_until(lambda: self.tracker.calls == calls + 1)
        state.apply(await self.refresh(c))
        self.assertEqual(self.badge(state), "", "the old verdict came back")
        self.tracker.gate.set()
        await self.derived()
        state.apply(await self.refresh(c))
        self.assertEqual(self.badge(state), frozen_sitrep.UNHARVESTED)

    async def test_a_reconnect_without_a_fresh_tick(self):
        async def broken():
            raise RuntimeError("no capture")

        def refused(*_a, **_k):
            raise sp.FramingError("too long")

        cases = {
            "the capture fails": lambda: mock.patch.object(
                self.fake, "capture_all_classified_async", broken),
            "the commit fails": lambda: mock.patch.object(
                self.server, "_commit", refused),
            "inside the retry window": lambda: mock.patch.object(
                self.server, "_retry_at", self.server._clock() + 100),
        }
        for name, broken_tick in cases.items():
            with self.subTest(name):
                self.tracker.state = frozen_sitrep.NOTHING
                self.server._retry_at = -float("inf")
                client, _ = await self.badged()
                await self.leave(client)
                self.tracker.state = frozen_sitrep.UNHARVESTED
                self.assertEqual(self.published(), frozen_sitrep.NOTHING)
                last, self.server._last_full_tick = self.server._last_full_tick, None
                with broken_tick():
                    c, state, _ = await self.subscribed()
                    self.assertEqual(self.badge(state), "")
                self.server._last_full_tick = last
                await self.derived()
                state.apply(await self.refresh(c))
                self.assertEqual(self.badge(state), frozen_sitrep.UNHARVESTED)
                await self.leave(c)

    async def test_a_failed_scrub_refuses_and_its_pins_do_not_count(self):
        self.stub.windows["%7"] = ("agent-p7", "2")
        self.stub.contents["%7"] = "live seven\n"
        self.marks.parked = {(self.realroot, "agent-p7")}
        parked = frozenset({(SESSION, "agent-p7")})
        client, _ = await self.badged()
        await self.leave(client)

        refused = await self.client()
        with mock.patch.object(self.server, "_encode_generation",
                               side_effect=sp.FramingError("too long")):
            await refused.send({"type": "subscribe", "id": "s", "pins": "all",
                                "content": "none"})
            err = await refused.recv()
        self.assertEqual((err["type"], err["code"], err["id"], err["request"]),
                         ("error", "internal", "s", "subscribe"))
        self.assertEqual(self.server._subscriber_count(), 0)
        self.assertEqual(self.fake._parked_agents, parked)

        # The refused connection stays open while another client subscribes.
        self.server._last_full_tick = None
        _, state, _ = await self.subscribed()
        self.assertNotIn("%7", self.stub.captured, "a refused client's pins counted")
        self.assertTrue(state.records()["%7"]["parked"])
        self.assertEqual(self.badge(state), "")

        # Control: its retry succeeds, and the same stored pins count now.
        await refused.send({"type": "subscribe", "id": "s2"})
        reply = await refused.recv()
        self.assertEqual((reply["type"], reply["id"]), ("snapshot", "s2"))
        self.assertIn("content", reply["panes"]["%7"], "the refused selection stuck")
        self.assertEqual(self.fake._parked_agents, frozenset())
        await self.refresh(refused)
        self.assertIn("%7", self.stub.captured)

    async def test_close_ends_the_pass(self):
        self.tracker.gate.clear()
        await self.subscribed()
        await wait_until(lambda: self.tracker.calls == 1)
        await asyncio.wait_for(self.server.close(), 5)
        self.tracker.gate.set()
        self.fake.resume_frozen_sitrep([])
        self.fake._frozen_pass.kick([self.RID])
        await asyncio.sleep(0.05)
        self.assertEqual(self.tracker.calls, 1)


class RestartVerbTests(unittest.TestCase):
    """`status_server.py restart` (t2262): a version other than this checkout's
    `VERSION` is retire-only. `ensure_server` would spawn THIS tree's
    `SERVER_SCRIPT` under the other version's socket key, and that version's
    clients would accept it (the handshake compares only the version string)."""

    FOREIGN = "0.0.0-foreign"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="ait2262_")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.ensure_calls: list = []
        self.retire_line = None  # None → no socket on disk (NO_SERVER branch)

        def fake_ensure(**kw):
            self.ensure_calls.append(kw)
            return ss.EnsureResult("STARTED", str(self.dir / "new.sock"), 4242)

        def fake_paths(tmux_socket, version, directory=None):
            return ss.RuntimePaths(self.dir, self.dir / f"m-{version}.sock",
                                   self.dir / f"m-{version}.lock", self.dir / f"m-{version}.log")

        def fake_retire(target, wait):
            return self.retire_line.format(sock=target)

        patches = [
            mock.patch.object(ss, "tmux_socket_path", return_value="/scratch/tmux-0/default"),
            mock.patch.object(ss, "server_paths", side_effect=fake_paths),
            mock.patch.object(ss, "ensure_server", side_effect=fake_ensure),
            mock.patch.object(ss.srst, "retire_one", side_effect=fake_retire),
            mock.patch.object(ss, "probe", return_value={"version": VERSION,
                                                         "server": {"pid": 4242}}),
            mock.patch.object(ss, "_welcome_pid", return_value=(True, 4242)),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def run_restart(self, version, *, existing=False):
        if existing:
            sock = self.dir / f"m-{version or VERSION}.sock"
            sock.write_text("")
        args = SimpleNamespace(version=version, session="", deadline=1.0, wait=1.0)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = ss._cmd_restart(args)
        return rc, out.getvalue().splitlines(), err.getvalue()

    def test_foreign_version_without_server_spawns_nothing(self):
        rc, lines, err = self.run_restart(self.FOREIGN)
        self.assertEqual(rc, 0, lines)
        self.assertEqual(self.ensure_calls, [], "a foreign version reached ensure_server")
        sock = self.dir / f"m-{self.FOREIGN}.sock"
        self.assertEqual(lines, [f"NO_SERVER:{sock}",
                                 f"RETIRE_ONLY:{sock}|version={self.FOREIGN}|installed={VERSION}"])
        self.assertIn(f"from a project on {self.FOREIGN}", err)

    def test_foreign_version_retires_then_spawns_nothing(self):
        self.retire_line = "RETIRED:{sock}|pid=777"
        rc, lines, _ = self.run_restart(self.FOREIGN, existing=True)
        self.assertEqual(rc, 0, lines)
        self.assertEqual(self.ensure_calls, [])
        sock = self.dir / f"m-{self.FOREIGN}.sock"
        self.assertEqual(lines, [f"RETIRED:{sock}|pid=777",
                                 f"RETIRE_ONLY:{sock}|version={self.FOREIGN}|installed={VERSION}"])

    def test_foreign_version_retire_failure_still_fails(self):
        self.retire_line = "RETIRE_FAILED:{sock}|pid=777|still_running"
        rc, lines, _ = self.run_restart(self.FOREIGN, existing=True)
        self.assertEqual(rc, 1, lines)
        self.assertEqual(self.ensure_calls, [])
        self.assertFalse(any(line.startswith("RETIRE_ONLY:") for line in lines), lines)

    def test_installed_version_still_restarts(self):
        for version in (None, VERSION):
            with self.subTest(version=version):
                self.ensure_calls.clear()
                self.retire_line = "RETIRED:{sock}|pid=777"
                rc, lines, _ = self.run_restart(version, existing=True)
                self.assertEqual(rc, 0, lines)
                self.assertEqual([c["version"] for c in self.ensure_calls], [VERSION])
                self.assertFalse(any(line.startswith("RETIRE_ONLY:") for line in lines), lines)
                self.assertTrue(lines[-1].startswith("REPLACEMENT:"), lines)


# ---------------------------------------------------------------------------
# ensure_server contract: absolute paths, total over flock errors (t2387)
# ---------------------------------------------------------------------------

def _short_tmp() -> str:
    """A short scratch dir: the socket path must fit AF_UNIX's ~104 bytes."""
    for base in ("/tmp", None):
        try:
            return tempfile.mkdtemp(prefix="ait2387_", dir=base)
        except OSError:
            continue
    raise unittest.SkipTest("no writable temp directory")


class EnsureContractTests(unittest.TestCase):
    """`ensure_server` with the tmux probe, the hello probe and the spawn
    stubbed. The real `runtime_dir` is never stubbed: it is where the
    absolutization under test lives."""

    def setUp(self):
        self.tmp = Path(os.path.realpath(_short_tmp()))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        old_cwd = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(os.chdir, old_cwd)       # runs before the rmtree
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("XDG_RUNTIME_DIR", None)
        self.spawns: list = []

    def use_xdg(self, value: str) -> None:
        os.environ["XDG_RUNTIME_DIR"] = value

    def absolute_xdg(self) -> None:
        xdg = self.tmp / "xdg"
        xdg.mkdir(mode=0o700, exist_ok=True)
        self.use_xdg(str(xdg))

    def run_ensure(self, **kw) -> ss.EnsureResult:
        def fake_spawn(paths, lock_fd, *, version, tmux_socket, session,
                       project_root, grace, python):
            self.spawns.append((paths, project_root))
            return SimpleNamespace(poll=lambda: 1)    # exits at once
        with mock.patch.object(ss, "tmux_socket_path", return_value="/tmp/ait2387-tmux/default"), \
                mock.patch.object(ss, "probe", return_value=None), \
                mock.patch.object(ss, "_spawn_server", side_effect=fake_spawn):
            return ss.ensure_server(version="t", deadline=1.0, **kw)

    def test_runtime_dir_is_absolute_for_relative_xdg_and_home(self):
        (self.tmp / "rel").mkdir()
        self.assertEqual(ss.runtime_dir({"XDG_RUNTIME_DIR": "rel"}),
                         self.tmp / "rel" / "aitasks")
        os.environ["HOME"] = "relhome"
        self.assertEqual(ss.runtime_dir({}), self.tmp / "relhome" / ".aitask" / "run")

    def _dotdot_fixture(self) -> None:
        (self.tmp / "real" / "sub").mkdir(parents=True)
        os.symlink(self.tmp / "real" / "sub", self.tmp / "link")

    def _assert_names_real(self, got: Path) -> None:
        self.assertTrue(got.is_absolute(), got)
        self.assertEqual(os.path.realpath(got.parent), str(self.tmp / "real"),
                         "the directory used is not the one isdir() checked")
        self.assertNotEqual(got, self.tmp / "aitasks", "`..` was collapsed lexically")

    def test_runtime_dir_keeps_dotdot_meaning_for_an_absolute_input(self):
        # Positive control: the old code already passes; it guards against an
        # os.path.abspath rewrite, which would collapse link/.. to the tmp dir.
        self._dotdot_fixture()
        self._assert_names_real(ss.runtime_dir({"XDG_RUNTIME_DIR": f"{self.tmp}/link/.."}))

    def test_runtime_dir_keeps_dotdot_meaning_for_a_relative_input(self):
        self._dotdot_fixture()
        self._assert_names_real(ss.runtime_dir({"XDG_RUNTIME_DIR": "link/.."}))

    def test_spawn_gets_absolute_socket_and_project_root(self):
        (self.tmp / "xdg").mkdir(mode=0o700)
        self.use_xdg("xdg")
        result = self.run_ensure(project_root="relproj")
        self.assertEqual(len(self.spawns), 1, result.line())
        paths, root = self.spawns[0]
        self.assertEqual(paths.directory, self.tmp / "xdg" / "aitasks")
        self.assertTrue(paths.socket.is_absolute(), paths.socket)
        self.assertEqual(root, self.tmp / "relproj")

    def test_relative_project_root_in_deleted_cwd_is_unavailable(self):
        self.absolute_xdg()
        gone = self.tmp / "gone"
        gone.mkdir()
        os.chdir(gone)
        gone.rmdir()
        result = self.run_ensure(project_root="rel")
        self.assertEqual(result.line(), "UNAVAILABLE:spawn_failed:No such file or directory")
        self.assertEqual(self.spawns, [])

    def test_non_contention_flock_error_is_unavailable(self):
        self.absolute_xdg()
        with mock.patch.object(ss.fcntl, "flock",
                               side_effect=OSError(errno.ENOLCK, "No locks available")):
            result = self.run_ensure()
        self.assertEqual(result.line(), "UNAVAILABLE:lock_failed:No locks available")
        self.assertEqual(self.spawns, [])


# ---------------------------------------------------------------------------
# _commit adopts only an encodable generation (t2387)
# ---------------------------------------------------------------------------

class EncoderCopyTests(unittest.TestCase):

    def test_frame_is_detached_from_the_shared_state(self):
        enc = sp.StreamEncoder()
        enc.update(sp.StreamFrame(discovery={"enumerated": ["s1"], "agents": [], "windows": []}),
                   ts=1.0)
        twin = enc.copy()
        enc.frame().discovery["enumerated"].append("edited")
        self.assertEqual(twin.snapshot()["discovery"]["enumerated"], ["s1"])
        self.assertEqual(enc.snapshot()["discovery"]["enumerated"], ["s1"])


class CommitEncodingTests(ServerCase):
    """A generation whose delta, or whose largest legal snapshot reply, would
    exceed the server line limit is a failed tick: nothing is adopted, so no
    subscriber sees a gap."""

    #: `,"id":` + two quotes + MAX_ID_CHARS six-byte `\\u0000` escapes.
    ID_OVERHEAD = 6 + 2 + 6 * sp.MAX_ID_CHARS
    WORST_ID = "\x00" * sp.MAX_ID_CHARS

    def setUp(self):
        self.p1, self.p2 = pane("%1", "agent-a"), pane("%2", "agent-b")

    def limit(self, nbytes: int):
        return mock.patch.object(sp, "MAX_SERVER_LINE_BYTES", nbytes)

    async def refresh(self, client: Client) -> list:
        """Every message up to and including the refresh's result or error."""
        await client.send({"type": "refresh", "id": "r"})
        msgs = []
        while True:
            msg = await client.recv()
            msgs.append(msg)
            if msg.get("id") == "r" and msg["type"] in ("result", "error"):
                return msgs

    def assert_refused(self, msgs: list, gen: int) -> None:
        self.assertEqual([m["type"] for m in msgs], ["error"], msgs)
        self.assertEqual(msgs[-1]["request"], "refresh")
        self.assertEqual(self.server._encoder.gen, gen, "a refused generation was adopted")

    async def test_oversized_delta_commits_nothing_and_leaves_no_gap(self):
        self.fake.snaps = {"%1": snap(self.p1, "small")}
        a, state, first = await self.subscribed()
        self.assertEqual(first["gen"], 1)
        self.fake.snaps["%1"] = snap(self.p1, "x" * 50_000)
        with self.limit(20_000):
            self.assert_refused(await self.refresh(a), 1)
        self.fake.snaps["%1"] = snap(self.p1, "small-2")
        msgs = await self.refresh(a)
        self.assertEqual([(m["type"], m.get("gen")) for m in msgs],
                         [("delta", 2), ("result", 2)])
        state.apply(msgs[0])                       # contiguous: no StreamGap
        self.assertEqual(state.records()["%1"]["content"], "small-2")

    async def test_unsnapshottable_state_is_not_adopted(self):
        size = 15_000
        self.fake.snaps = {"%1": snap(self.p1, "a" * size)}
        a, _, _ = await self.subscribed()
        self.fake.snaps["%2"] = snap(self.p2, "b" * size)
        with self.limit(24_000):               # the %2 delta fits; both panes do not
            self.assert_refused(await self.refresh(a), 1)
            await a.send({"type": "subscribe", "id": "re"})
            reply = await a.recv()
        self.assertEqual((reply["type"], reply["gen"], reply["id"]), ("snapshot", 1, "re"))

    async def _long_id_state(self) -> tuple:
        """gen 1 holding `%1` = "b"*N, its id-less snapshot size, and the
        subscriber. Toggling the content to "a"*N keeps the snapshot size
        within a few bytes (only gen/ts digits can differ)."""
        n = 20_000
        self.fake.snaps = {"%1": snap(self.p1, "b" * n)}
        a, _, _ = await self.subscribed()
        size = len(sp.encode(self.server._encoder.snapshot(), direction=sp.SERVER))
        self.fake.snaps["%1"] = snap(self.p1, "a" * n)
        return a, size

    async def test_long_id_reply_boundary_refuses_below(self):
        a, size = await self._long_id_state()
        # The delta and an id-less snapshot fit; a reply carrying the longest
        # legal id would not, so the generation must not be adopted.
        with self.limit(size + self.ID_OVERHEAD - 50):
            self.assert_refused(await self.refresh(a), 1)

    async def test_long_id_reply_boundary_serves_above(self):
        # Positive control (passes on the old code too): the reserve is exactly
        # the longest legal id, not more, and that reply really is served.
        a, size = await self._long_id_state()
        with self.limit(size + self.ID_OVERHEAD + 50):
            msgs = await self.refresh(a)
            self.assertEqual([(m["type"], m.get("gen")) for m in msgs],
                             [("delta", 2), ("result", 2)])
            b = await self.client()
            await b.send({"type": "subscribe", "id": self.WORST_ID})
            reply = await b.recv()
        self.assertEqual((reply["type"], reply["gen"]), ("snapshot", 2), reply.get("message"))
        self.assertEqual(reply["id"], self.WORST_ID)


# ---------------------------------------------------------------------------
# Shared-option samples (t2522)
# ---------------------------------------------------------------------------

FILTER_OPT = "@aitask_minimonitor_filter"
HINTS_OPT = "@aitask_minimonitor_key_hints"


class OptionsProducer(FakeProducer):
    """`FakeProducer` with the subprocess option read the server samples
    through. `options` maps name -> (rc, out) or an exception to raise;
    `read_delay` stalls every read. The control path (`tmux_run_async`) is
    logged so a test can prove the reads never take it."""

    def __init__(self, root: Path):
        super().__init__(root)
        self.options: dict = {FILTER_OPT: (0, "all\n"), HINTS_OPT: (0, "full\n")}
        self.subprocess_reads: list = []
        self.control_calls: list = []
        self.read_delay = 0.0
        self.client = None      # a real TmuxClient: reads go through its run_async

    async def tmux_run_subprocess_async(self, args, timeout=5.0):
        self.subprocess_reads.append((tuple(args), timeout))
        if self.client is not None:
            return await self.client.run_async(args, timeout=timeout)
        if self.read_delay:
            await asyncio.sleep(self.read_delay)
        answer = self.options.get(args[-1], (1, ""))
        if isinstance(answer, BaseException):
            raise answer
        return answer

    async def tmux_run_async(self, args, timeout=5.0):
        self.control_calls.append(tuple(args))
        return (1, "")


class FakeClock:
    def __init__(self, now: float = 1000.0):
        self.now = now

    def __call__(self) -> float:
        return self.now


class OptionsCase(ServerCase):
    """`StatusServer` over `OptionsProducer`, on an injected clock. The
    interval stays huge, so only a stale subscribe and `refresh` tick."""

    def make_monitor(self, root: Path):
        return OptionsProducer(root)

    async def asyncSetUp(self):
        self.clock = FakeClock()
        real_init = ss.StatusServer.__init__
        clock = self.clock

        def init(server, *a, **kw):
            kw.setdefault("clock", clock)
            real_init(server, *a, **kw)

        with mock.patch.object(ss.StatusServer, "__init__", init):
            await super().asyncSetUp()

    async def refresh(self, client: Client, **extra) -> list:
        """Every message up to and including the refresh's result or error."""
        await client.send({"type": "refresh", "id": "r", **extra})
        msgs = []
        while True:
            msg = await client.recv()
            msgs.append(msg)
            if msg.get("id") == "r" and msg["type"] in ("result", "error"):
                return msgs

    def conn(self):
        return SimpleNamespace(content=sp.CONTENT_ALL, include_shadows=True)


class OptionsSampleTests(OptionsCase):

    async def test_tick_samples_both_options_through_subprocesses_only(self):
        _, state, snapshot = await self.subscribed()
        opts = snapshot["options"]
        self.assertEqual(opts["values"], {FILTER_OPT: "all\n", HINTS_OPT: "full\n"})
        self.assertEqual(opts["ttl"], 2 * 1000.0 + ss.OPTION_READ_TIMEOUT)
        self.assertEqual(state.options, opts)
        self.assertEqual(sorted(a for a, _ in self.fake.subprocess_reads),
                         [("show-options", "-sqv", FILTER_OPT),
                          ("show-options", "-sqv", HINTS_OPT)])
        # The deadline is the server's own; the gateway gets a later backstop.
        self.assertTrue(all(t == ss.OPTION_GATEWAY_BACKSTOP > ss.OPTION_READ_TIMEOUT
                            for _, t in self.fake.subprocess_reads))
        self.assertEqual(self.fake.control_calls, [], "an option read took the control path")

    async def test_a_failed_read_omits_its_key_and_the_tick_commits(self):
        self.fake.options[HINTS_OPT] = (1, "")
        self.fake.options[FILTER_OPT] = RuntimeError("tmux went away")
        _, _, snapshot = await self.subscribed()
        self.assertEqual(snapshot["gen"], 1)
        self.assertEqual(snapshot["options"]["values"], {})

    async def test_garbage_values_are_omitted_without_failing_the_tick(self):
        self.fake.options[FILTER_OPT] = (0, "\t" * 10 + "x" * (sp.MAX_TEXT_CHARS + 1))
        self.fake.options[HINTS_OPT] = (0, "bad\ud800")
        a, state, snapshot = await self.subscribed()
        self.assertEqual(snapshot["options"]["values"], {})
        self.fake.options[HINTS_OPT] = (0, "collapsed\n")
        msgs = await self.refresh(a)
        self.assertEqual([(m["type"], m.get("gen")) for m in msgs], [("delta", 2), ("result", 2)])
        self.assertEqual(msgs[0]["options"]["values"], {HINTS_OPT: "collapsed\n"})
        state.apply(msgs[0])

    async def test_every_full_tick_sends_a_new_sample_partial_refreshes_none(self):
        self.fake.snaps = {"%1": snap(pane("%1"))}
        a, _, first = await self.subscribed()
        self.clock.now += 3.0
        msgs = await self.refresh(a)
        self.assertIn("options", msgs[0])
        self.assertNotEqual(msgs[0]["options"]["ts"], first["options"]["ts"])
        msgs = await self.refresh(a, panes=["%1"])
        self.assertEqual(msgs[-1]["type"], "result")
        self.assertNotIn("options", msgs[0], "a partial refresh renewed the sample")

    async def test_a_stalled_read_delays_the_commit_by_at_most_the_timeout(self):
        # Through the REAL gateway: each read is a `sleep 30` child that
        # TmuxClient.run_async must kill at the server's 0.5 s timeout.
        from tmux_exec import TmuxClient
        client = TmuxClient(socket_args=[])
        client._launch = lambda args, base=None, cwd=None: (["sleep", "30"], {})
        self.fake.client = client
        self.fake.snaps = {"%1": snap(pane("%1"), "first")}
        loop = asyncio.get_running_loop()
        start = loop.time()
        _, _, snapshot = await self.subscribed()
        elapsed = loop.time() - start
        self.assertLess(elapsed, ss.OPTION_READ_TIMEOUT + 1.5)
        self.assertEqual(snapshot["panes"]["%1"]["content"], "first")
        self.assertEqual(snapshot["options"]["values"], {})

    async def test_a_failed_commit_keeps_the_previous_sample_with_the_encoder(self):
        p1 = pane("%1")
        self.fake.snaps = {"%1": snap(p1, "small")}
        a, _, first = await self.subscribed()
        published = self.server._published_options
        published_at = self.server._published_options_at
        self.assertEqual(first["options"], published)
        # The next full tick reads a new value but its delta will not encode.
        self.fake.options[FILTER_OPT] = (0, "active\n")
        self.fake.snaps["%1"] = snap(p1, "x" * 50_000)
        self.clock.now += 2.0
        with mock.patch.object(sp, "MAX_SERVER_LINE_BYTES", 20_000):
            msgs = await self.refresh(a)
        self.assertEqual([m["type"] for m in msgs], ["error"])
        self.assertEqual(self.server._encoder.gen, 1)
        self.assertIs(self.server._published_options, published)
        self.assertEqual(self.server._published_options_at, published_at)
        # A partial refresh re-commits with the published sample: no options.
        self.fake.snaps["%1"] = snap(p1, "small-2")
        msgs = await self.refresh(a, panes=["%1"])
        self.assertEqual([(m["type"], m.get("gen")) for m in msgs], [("delta", 2), ("result", 2)])
        self.assertNotIn("options", msgs[0])
        # A resync snapshot (not stale: the clock is frozen inside the
        # interval) carries the previous sample, aged from ITS read.
        await a.send({"type": "subscribe", "id": "re"})
        reply = await a.recv()
        self.assertEqual(reply["type"], "snapshot")
        self.assertEqual(reply["options"]["values"], {FILTER_OPT: "all\n", HINTS_OPT: "full\n"})
        self.assertEqual(reply["options"]["age"], 2.0)

    async def test_snapshot_reply_reages_the_sample_and_omits_it_once_expired(self):
        await self.subscribed()
        ts = self.server._encoder.snapshot()["ts"]
        ttl = self.server._published_options["ttl"]
        self.clock.now += 5.0
        reply = self.server._snapshot_for(self.conn())
        self.assertEqual(reply["options"]["age"], 5.0)
        self.assertEqual(self.server._encoder.snapshot()["options"]["age"], 0.0,
                         "re-aging mutated the encoder state")
        self.clock.now += ttl
        reply = self.server._snapshot_for(self.conn())
        self.assertNotIn("options", reply)
        self.assertEqual(reply["ts"], ts)

    async def test_without_a_subprocess_read_no_sample_is_published(self):
        # A producer without the read (an older fake) keeps the pre-t2522 wire.
        with mock.patch.object(OptionsProducer, "tmux_run_subprocess_async", None):
            _, _, snapshot = await self.subscribed()
        self.assertNotIn("options", snapshot)
        self.assertIsNone(self.server._published_options)


class OptionsSizeBoundTests(OptionsCase):
    """The commit's worst-case reply check must cover a reply re-aged at send
    time: same sample, widest age, no expiry."""

    WORST_ID = "\x00" * sp.MAX_ID_CHARS

    async def test_size_check_reserves_the_widest_age_and_keeps_the_member(self):
        self.fake.snaps = {"%1": snap(pane("%1"), "b" * 2000)}
        a, _, _ = await self.subscribed()
        encoded = []
        real_encode = sp.encode

        def spy(msg, *, direction):
            encoded.append(msg)
            return real_encode(msg, direction=direction)

        self.clock.now += 0.1
        with mock.patch.object(sp, "encode", spy):
            msgs = await self.refresh(a)
        self.assertEqual(msgs[-1]["type"], "result")
        checked = [m for m in encoded
                   if m.get("type") == "snapshot" and m.get("id") == self.WORST_ID]
        self.assertEqual(len(checked), 1)
        check = checked[0]
        self.assertIn("options", check, "the size check dropped the options member")
        self.assertEqual(check["options"]["age"], sp.WORST_CASE_OPTIONS_AGE)

        ttl = self.server._published_options["ttl"]
        self.clock.now += ttl - 0.001          # just under expiry: the widest real age
        aged = self.server._snapshot_for(self.conn(), id=self.WORST_ID)
        self.assertIn("options", aged)
        limit = len(real_encode(check, direction=sp.SERVER))
        aged_len = len(real_encode(aged, direction=sp.SERVER))
        self.assertGreaterEqual(limit, aged_len)
        with mock.patch.object(sp, "MAX_SERVER_LINE_BYTES", limit):
            sp.encode(aged, direction=sp.SERVER)     # served at the proven size

        # Controls: reserving only the commit-time age, or applying expiry to
        # the check, would each prove a line shorter than this reply.
        worst = self.server._encoder.snapshot(id=self.WORST_ID)
        commit_age = self.server._published_options["age"]
        at_commit = sp.snapshot_options(worst, commit_age, expire=False)
        self.assertLess(len(real_encode(at_commit, direction=sp.SERVER)), aged_len)
        expired = sp.snapshot_options(worst, sp.WORST_CASE_OPTIONS_AGE, expire=True)
        self.assertNotIn("options", expired)
        self.assertLess(len(real_encode(expired, direction=sp.SERVER)), aged_len)


    async def test_a_sample_that_alone_overflows_is_dropped_not_the_generation(self):
        # The pane update fits the line on its own; only the options sample
        # pushes the delta / worst-case reply over it. The generation must
        # commit without the sample, and the sample must stop vouching.
        p1 = pane("%1")
        self.fake.snaps = {"%1": snap(p1, "a" * 2000)}
        a, state, first = await self.subscribed()
        self.assertIn("options", first)
        bare = dict(self.server._encoder.snapshot(id=self.WORST_ID))
        bare.pop("options")
        limit = len(sp.encode(bare, direction=sp.SERVER)) + 400
        self.fake.options[FILTER_OPT] = (0, "f" * (sp.MAX_TEXT_CHARS - 1))
        self.fake.snaps["%1"] = snap(p1, "b" * 2000)       # same size, new content
        self.clock.now += 3.0
        with mock.patch.object(sp, "MAX_SERVER_LINE_BYTES", limit):
            # Control: this frame WITH its fresh sample does not fit the limit.
            candidate, _ = await self.server._read_server_options()
            self.assertIn(FILTER_OPT, candidate["values"])
            frame = self.server._build_frame()
            frame.options = candidate
            with self.assertRaises(sp.FramingError):
                self.server._encode_generation(frame)
            msgs = await self.refresh(a)
        self.assertEqual([(m["type"], m.get("gen")) for m in msgs], [("delta", 2), ("result", 2)])
        delta = msgs[0]
        self.assertEqual(delta["panes"]["%1"]["content"], "b" * 2000)
        self.assertNotIn("options", delta)
        self.assertIsNone(self.server._published_options)
        self.assertIsNone(self.server._published_options_at)
        reply = self.server._snapshot_for(self.conn())
        self.assertNotIn("options", reply)
        # With a sample that fits, the next full tick publishes again.
        self.fake.options[FILTER_OPT] = (0, "active\n")
        self.clock.now += 3.0
        with mock.patch.object(sp, "MAX_SERVER_LINE_BYTES", limit):
            msgs = await self.refresh(a)
        self.assertEqual(msgs[0]["options"]["values"][FILTER_OPT], "active\n")
        self.assertIsNotNone(self.server._published_options)


class OptionsDeadlineTests(OptionsCase):
    """The tick waits at most OPTION_READ_TIMEOUT for the option reads, however
    slow a read is to launch or to be killed and reaped; the cleanup finishes
    in the background and ``close()`` awaits it."""

    async def test_slow_launch_and_slow_reap_do_not_extend_the_wait(self):
        from tmux_exec import TmuxClient
        import tmux_exec
        client = TmuxClient(socket_args=[])
        client._launch = lambda args, base=None, cwd=None: (["sleep", "30"], {})
        self.fake.client = client
        procs = []
        real_exec = asyncio.create_subprocess_exec

        async def slow_spawn(*argv, **kw):
            await asyncio.sleep(0.28)                     # slow launch
            proc = await real_exec(*argv, **kw)
            real_wait = proc.wait

            async def slow_wait():
                await asyncio.sleep(0.3)                  # slow reap
                return await real_wait()

            proc.wait = slow_wait
            procs.append(proc)
            return proc

        loop = asyncio.get_running_loop()
        with mock.patch.object(tmux_exec.asyncio, "create_subprocess_exec", slow_spawn):
            start = loop.time()
            candidate, _ = await self.server._read_server_options()
            elapsed = loop.time() - start
            # The gateway alone would take launch + timeout + reap = 1.08 s.
            self.assertLess(elapsed, ss.OPTION_READ_TIMEOUT + 0.25)
            self.assertEqual(candidate["values"], {})
            self.assertEqual(len(self.server._option_stragglers), 2)
            await self.server.close()
        self.assertEqual(self.server._option_stragglers, set())
        self.assertEqual(len(procs), 2)
        for proc in procs:
            self.assertIsNotNone(proc.returncode, "an abandoned read left its child running")
            with self.assertRaises(ProcessLookupError):
                os.kill(proc.pid, 0)


    async def test_close_during_the_reap_waits_for_it(self):
        # A started server, a real subscriber, the real gateway and production
        # timeouts: the tick abandons both stalled reads at its deadline, and
        # close() arrives while their killed children are being reaped. It must
        # wait for that reap, not cut it short with a second cancel.
        from tmux_exec import TmuxClient
        import tmux_exec
        client = TmuxClient(socket_args=[])
        client._launch = lambda args, base=None, cwd=None: (["sleep", "30"], {})
        self.fake.client = client
        procs, reaping, reaped = [], [], []
        real_exec = asyncio.create_subprocess_exec

        async def spawn(*argv, **kw):
            proc = await real_exec(*argv, **kw)
            real_wait = proc.wait

            async def observed_wait():
                reaping.append(proc)
                await asyncio.sleep(0.3)
                rc = await real_wait()
                reaped.append(proc)
                return rc

            proc.wait = observed_wait
            procs.append(proc)
            return proc

        with mock.patch.object(tmux_exec.asyncio, "create_subprocess_exec", spawn):
            await self.subscribed()
            await wait_until(lambda: len(reaping) == 2)
            await self.server.close()
        self.assertEqual(len(procs), 2)
        self.assertEqual(sorted(map(id, reaped)), sorted(map(id, procs)),
                         "close() returned with a reap cut short")
        for proc in procs:
            self.assertIsNotNone(proc.returncode)
            with self.assertRaises(ProcessLookupError):
                os.kill(proc.pid, 0)


class OptionsCloseTests(OptionsCase):

    async def test_close_mid_read_leaves_no_child_behind(self):
        from tmux_exec import TmuxClient
        import tmux_exec
        client = TmuxClient(socket_args=[])
        client._launch = lambda args, base=None, cwd=None: (["sleep", "30"], {})
        self.fake.client = client
        procs = []
        real_exec = asyncio.create_subprocess_exec

        async def spawn(*argv, **kw):
            proc = await real_exec(*argv, **kw)
            procs.append(proc)
            return proc

        a = await self.client()
        with mock.patch.object(tmux_exec.asyncio, "create_subprocess_exec", spawn), \
                mock.patch.object(ss, "OPTION_READ_TIMEOUT", 30.0), \
                mock.patch.object(ss, "OPTION_GATEWAY_BACKSTOP", 60.0):
            await a.send({"type": "subscribe"})
            await wait_until(lambda: len(procs) == 2)
            await self.server.close()
        for proc in procs:
            self.assertIsNotNone(proc.returncode, "a cancelled read left its child running")
            with self.assertRaises(ProcessLookupError):
                os.kill(proc.pid, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
