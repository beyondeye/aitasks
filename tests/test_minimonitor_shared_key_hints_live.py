"""The shared minimonitor key-hint mode against a REAL tmux server (t2432).

`tests/test_minimonitor_shared_key_hints.py` drives the app against a stubbed
option table; this file runs the same paths through real tmux, via the gateway
call the app makes (`TmuxMonitor.tmux_run_async`):

* `@aitask_minimonitor_key_hints` semantics — an unset option reads rc 0 and
  empty (`-q`), which the app reads as "not set", never as a failed read; a
  write by one client is read back by another;
* two RUNNING minimonitors, each on its own client to the server: `x` in A,
  and once A's write has landed on the server, exactly ONE refresh of B
  changes B's rendered band — both ways;
* a minimonitor that starts while the server holds a mode shows its saved
  default until its first read, then the server's mode.

Runs on a throwaway server: `AITASKS_TMUX_SOCKET` names a private socket under
a short private `TMUX_TMPDIR`, and the monitors are built inside that
environment because a `TmuxClient` resolves its socket once, at construction.
`kill-server` runs on that private socket only. `x` really writes
userconfig.yaml, so every test runs in the scratch workspace of the unit file
(cwd + `TASK_DIR`). Skipped when tmux is not installed.

Run: ~/.aitasks/venv/bin/python -m pytest tests/test_minimonitor_shared_key_hints_live.py -q
"""

from __future__ import annotations

import asyncio
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))

import test_minimonitor_shared_key_hints as K  # noqa: E402  (also pops TMUX)

F, mm = K.F, K.mm
from monitor.monitor_core import TmuxMonitor  # noqa: E402

OPTION = mm.MINIMONITOR_KEY_HINTS_OPTION
SOCKET = "ait2432"
SESSION = "t2432probe"


@unittest.skipUnless(shutil.which("tmux"), "tmux not installed")
class LiveSharedKeyHintsTests(K._Workspace):
    def setUp(self):
        super().setUp()
        # Short on purpose: a unix socket path is capped near 108 bytes.
        self.tmpdir = tempfile.mkdtemp(prefix="ait2432_", dir="/tmp")
        self.addCleanup(shutil.rmtree, self.tmpdir, True)
        env = patch.dict(os.environ, {"TMUX_TMPDIR": self.tmpdir,
                                      "AITASKS_TMUX_SOCKET": SOCKET})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("TMUX", None)
        os.environ.pop("TMUX_PANE", None)
        self.a, self.b, self.c = (TmuxMonitor(session=SESSION)
                                  for _ in range(3))
        self.assertEqual(self.a._tmux.socket_args, ["-L", SOCKET])
        rc, _ = self.a._tmux.run(["-f", "/dev/null", "new-session", "-d",
                                  "-s", SESSION, "-x", "80", "-y", "24",
                                  "sleep 600"])
        self.assertEqual(rc, 0, "could not start the private tmux server")
        self.addCleanup(self.a._tmux.run, ["kill-server"])

    def _run(self, mon, args):
        return asyncio.run(mon.tmux_run_async(args, timeout=5))

    @staticmethod
    def _app(mon, *, collapsed=False):
        """The real app host, every tmux call through `mon`'s gateway."""
        app = F._Host(F.MIXED, F.MIXED_PHASES)
        app._monitor.tmux_run_async = mon.tmux_run_async
        app._multi_session = True
        app._key_hints_collapsed = collapsed
        return app

    # -- Option semantics ------------------------------------------------------

    def test_an_unset_option_is_a_verified_empty_read_as_not_set(self):
        rc, out = self._run(self.a, ["show-options", "-sqv", OPTION])
        self.assertEqual((rc, out), (0, ""))
        self.assertIsNone(mm._validate_shared_key_hints(out))

    def test_a_write_is_seen_by_another_client(self):
        self.assertEqual(self._run(self.a, ["set-option", "-s", OPTION,
                                            "collapsed"]), (0, ""))
        rc, out = self._run(self.b, ["show-options", "-sqv", OPTION])
        self.assertEqual(rc, 0)
        self.assertEqual(mm._validate_shared_key_hints(out), "collapsed")

    # -- Two running minimonitors ----------------------------------------------

    def test_x_in_one_running_pane_changes_the_other_after_one_refresh(self):
        verifier = self.c

        async def server_value():
            rc, out = await verifier.tmux_run_async(
                ["show-options", "-sqv", OPTION], timeout=5)
            return mm._validate_shared_key_hints(out) if rc == 0 else None

        async def press_x_and_land(app, pilot, mode):
            """Press `x`; wait until A's publish finished with the newest
            change accepted AND a third client reads `mode` on the server."""
            await pilot.press("x")
            on_server = None
            for _ in range(200):
                await pilot.pause()
                share = app._key_hints_share
                if not share.publishing and share.newest_shared():
                    on_server = await server_value()
                    if on_server == mode:
                        break
                await asyncio.sleep(0.01)
            await K._drain(app, pilot)
            return on_server

        A, B = 0, 1

        async def script(call):
            await call(A, K._tick)
            await call(B, K._tick)
            out = {"b_start": await call(B, lambda app, p: K._band(app))}
            out["on_server1"] = await call(
                A, lambda app, p: press_x_and_land(app, p, "collapsed"))
            await call(B, K._tick)                     # exactly one refresh
            out["b_after1"] = await call(B, lambda app, p: K._band(app))
            out["on_server2"] = await call(
                A, lambda app, p: press_x_and_land(app, p, "full"))
            await call(B, K._tick)
            out["b_after2"] = await call(B, lambda app, p: K._band(app))
            return out

        out = asyncio.run(K.drive_side_by_side(
            [self._app(self.a), self._app(self.b)], script))
        self.assertTrue(K._is_full_band(out["b_start"]), out["b_start"])
        self.assertEqual(out["on_server1"], "collapsed")
        self.assertTrue(K._is_collapsed_band(out["b_after1"]), out["b_after1"])
        self.assertEqual(out["on_server2"], "full")
        self.assertTrue(K._is_full_band(out["b_after2"]), out["b_after2"])
        self.assertEqual(self.saved, [True, False])
        self.assertEqual(self._saved_mode(), "full")

    def test_a_new_minimonitor_starts_in_the_shared_mode(self):
        self.assertEqual(self._run(self.c, ["set-option", "-s", OPTION,
                                            "collapsed"])[0], 0)

        async def scenario(app, pilot, notes):
            await F._settle(pilot)
            before = K._band(app)
            await K._tick(app, pilot)
            return before, K._band(app)

        before, after = self._boot(None, scenario, initial_tick=False,
                                   app=self._app(self.a))
        self.assertTrue(K._is_full_band(before), before)
        self.assertTrue(K._is_collapsed_band(after), after)
        self.assertEqual(self.saved, [], "startup adoption wrote userconfig")


if __name__ == "__main__":
    unittest.main(verbosity=2)
