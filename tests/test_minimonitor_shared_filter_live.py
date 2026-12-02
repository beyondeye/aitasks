"""The shared minimonitor filter's tmux option against a REAL server (t2418).

`tests/test_minimonitor_shared_filter.py` drives the app against a stubbed
option store; this file pins the tmux behaviour that store assumes, through the
same gateway call the app makes (`TmuxMonitor.tmux_run_async`):

* `set-option -s @aitask_minimonitor_filter <v>` succeeds, and a SECOND client
  on the same server reads the value back — the sharing itself;
* an unset option reads rc 0 with empty output (`-q`), which the app reads as
  `all`, never as a failed read;
* tmux stores any string verbatim (a tab included), so validation on the app
  side is load-bearing;
* the server table is distinct from the global session table (`-g`), so a
  session-scope option of the same name can never shadow it on this read.

Runs on a throwaway server: `AITASKS_TMUX_SOCKET` names a private socket under
a short private `TMUX_TMPDIR`, and the monitors are built inside that
environment because a `TmuxClient` resolves its socket once, at construction.
`kill-server` runs on that private socket only. Skipped when tmux is not
installed.

Run: ~/.aitask/venv/bin/python -m pytest tests/test_minimonitor_shared_filter_live.py -q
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

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))

from monitor.minimonitor_app import (  # noqa: E402
    MINIMONITOR_FILTER_OPTION as OPTION,
    _validate_shared_filter,
)
from monitor.monitor_core import TmuxMonitor  # noqa: E402

SOCKET = "ait2418"
SESSION = "t2418probe"


@unittest.skipUnless(shutil.which("tmux"), "tmux not installed")
class LiveSharedFilterOptionTests(unittest.TestCase):
    def setUp(self):
        # Short on purpose: a unix socket path is capped near 108 bytes.
        self.tmpdir = tempfile.mkdtemp(prefix="ait2418_", dir="/tmp")
        self.addCleanup(shutil.rmtree, self.tmpdir, True)
        env = patch.dict(os.environ, {"TMUX_TMPDIR": self.tmpdir,
                                      "AITASKS_TMUX_SOCKET": SOCKET})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("TMUX", None)
        os.environ.pop("TMUX_PANE", None)
        self.a = TmuxMonitor(session=SESSION)
        self.b = TmuxMonitor(session=SESSION)
        self.assertEqual(self.a._tmux.socket_args, ["-L", SOCKET])
        rc, _ = self.a._tmux.run(["-f", "/dev/null", "new-session", "-d",
                                  "-s", SESSION, "-x", "80", "-y", "24",
                                  "sleep 600"])
        self.assertEqual(rc, 0, "could not start the private tmux server")
        self.addCleanup(self.a._tmux.run, ["kill-server"])

    def _run(self, mon, args):
        return asyncio.run(mon.tmux_run_async(args, timeout=5))

    def _show(self, mon):
        return self._run(mon, ["show-options", "-sqv", OPTION])

    def test_an_unset_option_is_a_verified_empty_read_as_all(self):
        rc, out = self._show(self.a)
        self.assertEqual((rc, out), (0, ""))
        self.assertEqual(_validate_shared_filter(out), "all")

    def test_a_write_is_seen_by_another_client(self):
        self.assertEqual(self._run(self.a, ["set-option", "-s", OPTION,
                                            "PLAN"]), (0, ""))
        rc, out = self._show(self.b)
        self.assertEqual(rc, 0)
        self.assertEqual(_validate_shared_filter(out), "PLAN")

    def test_tmux_stores_garbage_verbatim_so_the_app_validates(self):
        self.assertEqual(self._run(self.a, ["set-option", "-s", OPTION,
                                            "a\tb"])[0], 0)
        rc, out = self._show(self.b)
        self.assertEqual((rc, out), (0, "a\tb\n"))
        self.assertEqual(_validate_shared_filter(out), "all")

    def test_the_server_table_is_not_the_global_session_table(self):
        self.assertEqual(self._run(self.a, ["set-option", "-s", OPTION,
                                            "inactive"])[0], 0)
        self.assertEqual(self._run(self.a, ["show-options", "-gqv", OPTION]),
                         (0, ""))
        self.assertEqual(self._run(self.a, ["set-option", "-g", OPTION,
                                            "PLAN"])[0], 0)
        self.assertEqual(_validate_shared_filter(self._show(self.b)[1]),
                         "inactive")


if __name__ == "__main__":
    unittest.main(verbosity=2)
