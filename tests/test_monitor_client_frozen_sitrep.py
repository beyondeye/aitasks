"""`MonitorClient` and the frozen-agent sitrep badge.

* the local producer derives badges only in fallback: paused on entering a
  subscribed mode, resumed in fallback, any number of times, and closed for
  good with the client;
* a server's badges are shown only when it advertises the maintenance job for
  this client's own stores; a replay shows what was recorded.

No tmux server is reached: the harness is `tests/test_monitor_status_client.py`
(module alias only, so none of its tests is collected here).

Run: python3 tests/test_monitor_client_frozen_sitrep.py
"""
from __future__ import annotations

import asyncio
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

import test_monitor_status_client as cfx  # noqa: E402  (module alias only)

import frozen_sitrep  # noqa: E402
from frozen_sitrep_pass import FrozenSitrepPass  # noqa: E402

fx, sc, sp = cfx.fx, cfx.sc, cfx.sp
FALLBACK, SERVER = sc.ClientMode.FALLBACK, sc.ClientMode.SERVER
MINE = "0123456789abcdef"
wait_until = fx.wait_until


def frozen_record(state: str) -> dict:
    snap = fx.snap(fx.pane("%3", "agent-f3"), "", frozen=True,
                   frozen_record_id="0123abcd", frozen_sitrep=state)
    return sp.pane_record(snap)


def welcome(*jobs) -> dict:
    msg = cfx.welcome()
    if jobs:
        msg["server"]["jobs"] = [{"name": n, "identity": i} for n, i in jobs]
    return msg


class TrustTests(cfx.ClientCase):

    async def shown(self, hello: dict, identity=lambda: MINE) -> str:
        srv = await self.scripted()
        srv.hello_reply = hello
        client = self.client()
        with mock.patch.object(sc.maintenance_pass, "identity", identity):
            await self.started_scripted(client, srv, {"%3": frozen_record("nothing")})
        badge = (await client.capture_all_async())["%3"].frozen_sitrep
        self.assertEqual(client.status_snapshot("%3").frozen_sitrep, badge)
        # A later delta goes through the same rule.
        srv.write(cfx.delta(2, panes={"%3": {"frozen_sitrep": "triaged"}}))
        await wait_until(lambda: client._state.gen == 2)
        later = (await client.capture_all_async())["%3"].frozen_sitrep
        self.assertEqual(later, "triaged" if badge else "")
        await client.close()
        await srv.close()
        return badge

    async def test_the_same_stores_show_the_badge(self):
        self.assertEqual(await self.shown(welcome(("maintenance", MINE))), "nothing")

    async def test_other_or_unproven_stores_hide_it(self):
        def broken():
            raise OSError("no home")

        for name, hello, identity in (
            ("another identity", welcome(("maintenance", "f" * 16)), lambda: MINE),
            ("no jobs", welcome(), lambda: MINE),
            ("another job", welcome(("other", MINE)), lambda: MINE),
            ("own identity unreadable", welcome(("maintenance", MINE)), broken),
        ):
            with self.subTest(name):
                self.assertEqual(await self.shown(hello, identity), "")

    async def test_a_replay_shows_what_was_recorded(self):
        client = self.client(None, replay=cfx.FIXTURE, replay_speed=0)
        await client.start()
        final = cfx.ReplayTests.final_state()
        await wait_until(lambda: client._state is not None
                         and client._state.gen == final.gen)
        self.assertEqual((await client.capture_all_async())["%9"].frozen_sitrep,
                         "triaged")

    async def test_fallback_shows_the_local_badge(self):
        local = cfx.FakeLocal()
        local.snaps["%3"] = sp.pane_snapshot(frozen_record("nothing"))
        client = self.client(local, enabled=False)
        await client.start()
        self.assertIs(client.mode, FALLBACK)
        self.assertEqual((await client.capture_all_async())["%3"].frozen_sitrep,
                         "nothing")


class Local(cfx.FakeLocal):
    """`FakeLocal` with a real badge pass over a tracker that can be held."""

    def __init__(self):
        super().__init__()
        self.reads = 0
        self.gate = threading.Event()
        self.gate.set()
        self._frozen_pass = FrozenSitrepPass(self)

    def states(self, ids):
        self.reads += 1
        self.gate.wait(10)
        return {rid: frozen_sitrep.FrozenSitrepState("nothing", instance=(rid, "%3", 1))
                for rid in ids}

    def badge(self) -> str:
        return self._frozen_pass.state_for("r", "%3", 1)

    def pause_frozen_sitrep(self):
        self._frozen_pass.pause()

    def resume_frozen_sitrep(self, snapshots=()):
        self._frozen_pass.resume()

    async def close_frozen_sitrep(self):
        await self._frozen_pass.close()


class LocalPassTests(cfx.ClientCase):

    async def derive(self, local) -> None:
        local._frozen_pass.kick(["r"])
        await asyncio.wait_for(local._frozen_pass._task, 5)

    async def test_the_local_pass_follows_the_mode(self):
        srv = await self.scripted()
        local = Local()
        client = self.client(local, backoff=(0.05,))
        await self.started_scripted(client, srv)
        for _ in range(2):
            local._frozen_pass.kick(["r"])
            reads = local.reads
            await asyncio.sleep(0.02)
            self.assertEqual(local.reads, reads, "derived while subscribed")
            srv.drop()
            await wait_until(lambda: client.mode is FALLBACK)
            await self.derive(local)
            self.assertEqual(local.badge(), "nothing", "fallback derives locally")
            sub = await srv.expect("subscribe")
            srv.write(cfx.snapshot(1, {"%1": cfx.rec("%1")}, id=sub["id"]))
            await wait_until(lambda: client.mode is SERVER)
            self.assertEqual(local.badge(), "", "a verdict survived the fallback")

    async def test_close_ends_the_local_pass_with_work_pending(self):
        local = Local()
        self.addCleanup(local.gate.set)
        client = self.client(local, enabled=False)
        await client.start()
        local.gate.clear()
        local._frozen_pass.kick(["r"])
        await wait_until(lambda: local.reads == 1)
        local._frozen_pass.kick(["r", "queued"])
        await asyncio.wait_for(client.close(), 5)
        local.gate.set()
        local._frozen_pass.kick(["r"])
        local.resume_frozen_sitrep()
        await asyncio.sleep(0.05)
        self.assertEqual(local.reads, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
