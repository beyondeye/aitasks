"""The binding-guarded shadow phase stamp against a REAL tmux server (t2449).

`refresh_shadow_phase_stamp[_async]` writes the followed agent's advisory phase
onto its shadow's `@aitask_shadow_phase`. The shadow pane id may come from a
listing a tick old (the status stream), and a live pane can be re-bound to
another agent in between, so the write is an `if-shell -F` on the shadow's
`@aitask_shadow_target` still naming the followed pane. This file pins, on a
real server and through BOTH dispatch routes of `TmuxMonitor.tmux_run` (a
subprocess, and the persistent `tmux -C` control client, which quotes every
argument once more):

- a bound shadow receives the value byte-exact, for values carrying every
  character tmux's lexer treats specially (quotes, `$`, backslashes, `;`, `#`,
  `#{…}`, `~`, braces) and multibyte text;
- a re-bound shadow (its marker names another pane) keeps its old value;
- a binding is read the way the lookups read it (``str.strip()``): a marker
  padded with any whitespace they strip — ASCII, C1, no-break or other Unicode
  spaces — counts; a longer, prefixed, two-id or zero-width-padded value does not;
- a real `PhaseSignal` round-trips through `parse_signal`.

The unguarded `set-option` is the in-fixture negative control: it writes the
re-bound shadow, which is the defect the guard exists to prevent.

Each test gets its own tmux server (`-L ait_t2449_<pid>_<n>`, `-f /dev/null`,
short scratch `TMUX_TMPDIR`) and a scratch `HOME`. Skips only when `tmux` is
missing — checked without running any code under test.

Run:
  python3 tests/test_shadow_phase_stamp_guard_live.py
"""
from __future__ import annotations

import asyncio
import itertools
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = REPO_ROOT / ".aitask-scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "lib"))

import agent_launch_utils  # noqa: E402
import workflow_phase as wp  # noqa: E402
from monitor import monitor_core  # noqa: E402
from monitor.monitor_core import TmuxMonitor  # noqa: E402

_COUNTER = itertools.count()
SENTINEL = "SENTINEL-before"

#: Values chosen for tmux's command lexer, which re-parses the if-shell branch.
TRICKY = [
    "IMPLEMENT|WAITING|ledger|ledger|on|d",
    """a ' " $HOME \\ ; # #{pane_id} ~ , } | ü 日本 {x} %1 ##""",
    "trailing backslash \\",
    "semi;colon and #comment",
    "$(id -u) `x` ${HOME}",
    "-flag-looking",
    "~/starts-with-tilde $3 =€:",
    "",
]

SIGNAL = wp.PhaseSignal(phase="IMPLEMENT", waiting="WAITING", source="ledger",
                        consulted=["ledger"], recording="on", detail="d")


class GuardedStampLiveTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        if shutil.which("tmux") is None:
            raise unittest.SkipTest("tmux not installed")

    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="ait2449_", dir="/tmp"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.sock = f"ait_t2449_{os.getpid()}_{next(_COUNTER)}"
        for sub in ("tt", "home"):
            (self.base / sub).mkdir(mode=0o700)
        env = patch.dict(os.environ, {
            "AITASKS_TMUX_SOCKET": self.sock,
            "TMUX_TMPDIR": str(self.base / "tt"),
            "HOME": str(self.base / "home"),
        }, clear=False)
        env.start()
        self.addCleanup(env.stop)
        for name in ("TMUX", "TMUX_PANE", "XDG_CONFIG_HOME"):
            os.environ.pop(name, None)
        self.env = dict(os.environ)
        self.tmux_argv = ["tmux", "-L", self.sock, "-f", "/dev/null"]
        saved = agent_launch_utils._TMUX
        agent_launch_utils._TMUX = agent_launch_utils.TmuxClient()
        self.addCleanup(setattr, agent_launch_utils, "_TMUX", saved)
        self.addCleanup(lambda: subprocess.run(
            [*self.tmux_argv, "kill-server"], env=self.env, capture_output=True))

        self.tmux("new-session", "-d", "-s", "proj", "-x", "100", "-y", "30",
                  "sleep 3600")
        self.agent = self.tmux("display-message", "-p", "-t", "=proj:",
                               "#{pane_id}").strip()
        self.shadow = self.tmux("split-window", "-d", "-P", "-F", "#{pane_id}",
                                "-t", self.agent, "sleep 3600").strip()
        self.other = self.tmux("split-window", "-d", "-P", "-F", "#{pane_id}",
                               "-t", self.agent, "sleep 3600").strip()
        self.mon = TmuxMonitor(session="proj")
        # Containment proven statically: the monitor's gateway is on our socket.
        self.assertEqual(self.mon._tmux.socket_args, ["-L", self.sock])

    def tmux(self, *args) -> str:
        out = subprocess.run([*self.tmux_argv, *args], env=self.env,
                             capture_output=True, text=True)
        if out.returncode != 0:
            raise AssertionError(f"tmux {args} failed: {out.stderr}")
        return out.stdout

    def bind(self, target: str) -> None:
        self.tmux("set-option", "-p", "-t", self.shadow,
                  monitor_core.SHADOW_TARGET_OPTION, target)

    def reset(self) -> None:
        self.tmux("set-option", "-p", "-t", self.shadow,
                  monitor_core.SHADOW_PHASE_OPTION, SENTINEL)

    def stamp(self) -> str:
        out = self.tmux("show-options", "-pqv", "-t", self.shadow,
                        monitor_core.SHADOW_PHASE_OPTION)
        return out[:-1] if out.endswith("\n") else out

    def _start_control(self) -> None:
        self.assertTrue(asyncio.run(self.mon.start_control_client()),
                        "control client did not start")
        self.addCleanup(lambda: asyncio.run(self.mon.close_control_client()))
        self.assertIsNotNone(self.mon._backend)

    def _routes(self):
        yield "subprocess"
        self._start_control()
        yield "control"

    # -- the guard ----------------------------------------------------------

    def test_bound_shadow_gets_every_value_byte_exact_on_both_routes(self):
        for route in self._routes():
            for line in TRICKY:
                with self.subTest(route=route, line=line):
                    self.bind(self.agent)
                    self.reset()
                    args = monitor_core._shadow_phase_stamp_args(
                        self.shadow, self.agent, line)
                    rc, _ = self.mon.tmux_run(args)
                    self.assertEqual(rc, 0)
                    self.assertEqual(self.stamp(), line)

    def test_the_guard_accepts_exactly_what_discovery_accepts(self):
        """Discovery and the direct lookup strip the marker
        (`normalize_shadow_target`), so a padded binding is a binding here too;
        anything that does not normalize to the followed id is not."""
        for route in self._routes():
            for raw in (self.agent, f" {self.agent} ", f"\t{self.agent}\t",
                        f"{self.agent}\n", f"{self.agent}0", f"x{self.agent}",
                        f"{self.agent} {self.other}", "", self.other,
                        # Padding str.strip() removes (so the lookups bind it)
                        # but glibc's [[:space:]] does not hold: no-break, C1
                        # and separator controls, plus wider Unicode spaces.
                        f"\u00a0{self.agent}", f"{self.agent}\u202f",
                        f"\u2003{self.agent}\u2007", f"\u3000{self.agent}",
                        f"\x85{self.agent}\x1c", f"\x1f{self.agent}",
                        # Not whitespace for str.strip(): must NOT bind.
                        f"\u200b{self.agent}", f"{self.agent}\u00ad"):
                bound = monitor_core.normalize_shadow_target(raw) == self.agent
                with self.subTest(route=route, raw=raw, bound=bound):
                    self.bind(raw)
                    self.reset()
                    args = monitor_core._shadow_phase_stamp_args(
                        self.shadow, self.agent, "written")
                    rc, _ = self.mon.tmux_run(args)
                    self.assertEqual(rc, 0)
                    self.assertEqual(self.stamp(), "written" if bound else SENTINEL)
        # The table above must exercise both verdicts, or it proves nothing.
        self.assertTrue(monitor_core.normalize_shadow_target(f"\u00a0{self.agent}"))
        self.assertIsNone(monitor_core.normalize_shadow_target(f"\u200b{self.agent}"))

    def test_rebound_shadow_keeps_its_value_on_both_routes(self):
        for route in self._routes():
            with self.subTest(route=route):
                self.bind(self.other)          # re-bound to another agent
                self.reset()
                args = monitor_core._shadow_phase_stamp_args(
                    self.shadow, self.agent, TRICKY[1])
                rc, _ = self.mon.tmux_run(args)
                self.assertEqual(rc, 0, "if-shell answers 0 either way")
                self.assertEqual(self.stamp(), SENTINEL)

    def test_negative_control_unguarded_write_hits_the_rebound_shadow(self):
        self.bind(self.other)
        self.reset()
        rc, _ = self.mon.tmux_run(
            ["set-option", "-p", "-t", self.shadow,
             monitor_core.SHADOW_PHASE_OPTION, "leaked"])
        self.assertEqual(rc, 0)
        self.assertEqual(self.stamp(), "leaked",
                         "the fixture must be able to show the defect")

    # -- the public helpers --------------------------------------------------

    def test_sync_and_async_helpers_round_trip_a_real_signal(self):
        for route in self._routes():
            with self.subTest(route=route, sibling="sync"):
                self.bind(self.agent)
                self.reset()
                self.assertTrue(monitor_core.refresh_shadow_phase_stamp(
                    self.mon, self.shadow, self.agent, SIGNAL))
                self.assertEqual(wp.parse_signal(self.stamp()), SIGNAL)
            with self.subTest(route=route, sibling="async"):
                self.reset()
                self.assertTrue(asyncio.run(
                    monitor_core.refresh_shadow_phase_stamp_async(
                        self.mon, self.shadow, self.agent, SIGNAL)))
                self.assertEqual(wp.parse_signal(self.stamp()), SIGNAL)
            with self.subTest(route=route, sibling="async-rebound"):
                self.bind(self.other)
                self.reset()
                asyncio.run(monitor_core.refresh_shadow_phase_stamp_async(
                    self.mon, self.shadow, self.agent, SIGNAL))
                self.assertEqual(self.stamp(), SENTINEL)


if __name__ == "__main__":
    unittest.main()
