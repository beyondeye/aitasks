"""Tests for launch_in_tmux pane_pid capture (t675)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
LIB_DIR = REPO_ROOT / ".aitask-scripts" / "lib"

sys.path.insert(0, str(LIB_DIR))
import agent_launch_utils  # noqa: E402
from agent_launch_utils import (  # noqa: E402
    TmuxLaunchConfig,
    _parse_pane_pid,
    launch_in_tmux,
    launch_in_tmux_identified,
    launch_window_pane,
    tmux_session_target,
    tmux_window_target,
)


class TestParsePanePid(unittest.TestCase):
    def test_single_line(self):
        self.assertEqual(_parse_pane_pid("12345\n"), 12345)

    def test_no_trailing_newline(self):
        self.assertEqual(_parse_pane_pid("12345"), 12345)

    def test_empty(self):
        self.assertIsNone(_parse_pane_pid(""))

    def test_whitespace_only(self):
        self.assertIsNone(_parse_pane_pid("   \n"))

    def test_non_numeric(self):
        self.assertIsNone(_parse_pane_pid("not-a-pid\n"))

    def test_first_line_only(self):
        # tmux -P -F outputs one line per pane; we always take the first.
        self.assertEqual(_parse_pane_pid("99\n100\n"), 99)


class _FakeRunResult:
    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = ""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class TestLaunchInTmuxNewWindow(unittest.TestCase):
    def setUp(self):
        self.config = TmuxLaunchConfig(
            session="testsess", window="testwin",
            new_session=False, new_window=True,
        )

    def test_success_returns_pane_pid(self):
        with patch.object(subprocess, "run",
                          return_value=_FakeRunResult(0, "54321\n", "")):
            pid, err = launch_in_tmux("echo hi", self.config)
        self.assertEqual(pid, 54321)
        self.assertIsNone(err)

    def test_success_empty_stdout_returns_none_pid(self):
        # Launch succeeded but pid was uncapturable; runner should warn
        # and write 0.
        with patch.object(subprocess, "run",
                          return_value=_FakeRunResult(0, "", "")):
            pid, err = launch_in_tmux("echo hi", self.config)
        self.assertIsNone(pid)
        self.assertIsNone(err)

    def test_failure_returns_error(self):
        with patch.object(subprocess, "run",
                          return_value=_FakeRunResult(
                              1, "", "no server running\n")):
            pid, err = launch_in_tmux("echo hi", self.config)
        self.assertIsNone(pid)
        self.assertIsNotNone(err)
        self.assertIn("tmux new-window failed", err or "")

    def test_pid_format_in_argv(self):
        # The new-window command must include -P -F "#{pane_pid}".
        captured = {}

        def fake_run(argv, **kwargs):
            captured["argv"] = argv
            return _FakeRunResult(0, "1\n", "")

        with patch.object(subprocess, "run", side_effect=fake_run):
            launch_in_tmux("echo hi", self.config)
        argv = captured["argv"]
        self.assertIn("-P", argv)
        idx = argv.index("-F")
        self.assertEqual(argv[idx + 1], "#{pane_pid}")


class TestLaunchWindowPane(unittest.TestCase):
    """`launch_window_pane` (t2087): the new-window launch that also returns
    the pane id, so the shadow's separate-window branch never looks it up."""

    def _config(self, select_window=True):
        return TmuxLaunchConfig(
            session="testsess", window="agent-shadow-42",
            new_session=False, new_window=True, cwd="/p1",
            select_window=select_window,
        )

    def _run(self, out="%9\t999\n", rc=0, select_window=True,
             launcher=launch_window_pane):
        captured = {}

        def fake_run(argv, **kwargs):
            captured["argv"] = argv
            return _FakeRunResult(rc, out, "")

        with patch.object(subprocess, "run", side_effect=fake_run):
            res = launcher("echo hi", self._config(select_window))
        return res, captured["argv"]

    def test_parsing_validates_each_field(self):
        cases = (("%9\t999\n", ("%9", 999)), ("x\t999", (None, 999)),
                 ("%9\tabc", ("%9", None)), ("", (None, None)),
                 ("%9\t0", ("%9", None)), ("\t999\n", (None, 999)))
        for out, want in cases:
            with self.subTest(out=out):
                (pane, pid, err), _argv = self._run(out)
                self.assertEqual((pane, pid), want)
                self.assertIsNone(err)

    def test_failure_returns_error(self):
        (pane, pid, err), _argv = self._run("", rc=1)
        self.assertEqual((pane, pid), (None, None))
        self.assertIn("tmux new-window failed (rc=1)", err or "")

    def test_argv_matches_launch_in_tmux_but_for_the_format(self):
        for select_window in (True, False):
            with self.subTest(select_window=select_window):
                _res, argv = self._run(select_window=select_window)
                _res, legacy = self._run("999\n", select_window=select_window,
                                         launcher=launch_in_tmux)
                fmt = argv.index("-F") + 1
                self.assertEqual(argv[fmt], "#{pane_id}\t#{pane_pid}")
                self.assertEqual(legacy[fmt], "#{pane_pid}")
                self.assertEqual(argv[:fmt] + argv[fmt + 1:],
                                 legacy[:fmt] + legacy[fmt + 1:])
                self.assertIn("new-window", argv)
                self.assertIs("-d" in argv, not select_window)


class TestLaunchInTmuxIdentified(unittest.TestCase):
    """`launch_in_tmux_identified` (t2528): `launch_in_tmux` that also returns
    the pane id, for the pick flows' opt-in frozen drop."""

    def _config(self, **kw):
        base = dict(session="testsess", window="testwin", new_session=False,
                    new_window=True, cwd="/p1")
        base.update(kw)
        return TmuxLaunchConfig(**base)

    def _run(self, config, out, rc=0, launcher=launch_in_tmux_identified):
        calls = []

        def fake_run(argv, **kwargs):
            calls.append(argv)
            return _FakeRunResult(rc, out, "")

        with patch.object(subprocess, "run", side_effect=fake_run), \
             patch.object(subprocess, "Popen"):
            res = launcher("echo hi", config)
        return res, calls

    def test_window_and_split_argv_match_launch_in_tmux_but_for_the_format(self):
        for config in (self._config(),
                       self._config(new_window=False),
                       self._config(new_window=False, split_before=True,
                                    split_size=12)):
            with self.subTest(new_window=config.new_window):
                (pane, pid, err), calls = self._run(config, "%9\t999\n")
                self.assertEqual(("%9", 999, None), (pane, pid, err))
                _res, legacy_calls = self._run(config, "999\n",
                                               launcher=launch_in_tmux)
                argv, legacy = calls[0], legacy_calls[0]
                fmt = argv.index("-F") + 1
                self.assertEqual("#{pane_id}\t#{pane_pid}", argv[fmt])
                self.assertEqual("#{pane_pid}", legacy[fmt])
                self.assertEqual(argv[:fmt] + argv[fmt + 1:],
                                 legacy[:fmt] + legacy[fmt + 1:])
                # Same side effects after the launch (the split's select).
                self.assertEqual(calls[1:], legacy_calls[1:])

    def test_fields_are_validated_on_their_own(self):
        for out, want in (("%9\t999\n", ("%9", 999)), ("x\t999", (None, 999)),
                          ("%9\tabc", ("%9", None)), ("", (None, None)),
                          ("%9\t0", ("%9", None))):
            with self.subTest(out=out):
                (pane, pid, err), _ = self._run(self._config(), out)
                self.assertEqual(want, (pane, pid))
                self.assertIsNone(err)

    def test_failure_returns_error(self):
        for config, verb in ((self._config(), "new-window"),
                             (self._config(new_window=False), "split-window")):
            with self.subTest(verb=verb):
                (pane, pid, err), _ = self._run(config, "", rc=1)
                self.assertEqual((None, None), (pane, pid))
                self.assertIn(f"tmux {verb} failed (rc=1)", err or "")

    def _new_session(self, *, server_running, reply="%7\t777\n",
                     new_session_rc=0):
        """Drive a new-session launch; ``(result, run argvs, Popen argvs)``."""
        class _FakePopen:
            returncode = 0
            stderr = None

            def wait(self):
                pass

        runs = []

        def fake_run(argv, **kwargs):
            runs.append([a.decode() if isinstance(a, bytes) else a
                         for a in argv])
            if "list-sessions" in runs[-1]:
                return _FakeRunResult(0 if server_running else 1,
                                      "main\n" if server_running else "", "")
            if "new-session" in runs[-1]:
                return _FakeRunResult(new_session_rc, reply, "")
            # Anything else (a pane listing) would answer with a hook pane.
            return _FakeRunResult(0, "%5\t42424\n", "")

        with patch.object(subprocess, "Popen",
                          return_value=_FakePopen()) as popen, \
             patch.object(subprocess, "run", side_effect=fake_run), \
             patch.dict(os.environ, {}, clear=False):
            os.environ.pop("TMUX", None)
            res = launch_in_tmux_identified(
                "echo hi", self._config(new_session=True))
        popens = [[a.decode() if isinstance(a, bytes) else a
                   for a in c.args[0]] for c in popen.call_args_list]
        return res, runs, popens

    def test_new_session_on_a_running_server_is_identified_by_its_reply(self):
        """The id comes from `new-session -P`'s own reply, never a listing:
        a hook-split pane would head a listing and outlive the agent (t2528
        review). The launch is the gateway's attach rung plus `-P -F`."""
        res, runs, popens = self._new_session(server_running=True)
        self.assertEqual(("%7", 777, None), res)
        self.assertFalse(any("list-panes" in a for a in runs), runs)
        (launch,) = [a for a in runs if "new-session" in a]
        verb = launch.index("new-session")
        self.assertEqual(
            ["new-session", "-d", "-P", "-F", "#{pane_id}\t#{pane_pid}",
             "-s", "testsess", "-n", "testwin", "-c", "/p1", "echo hi"],
            launch[verb:])
        self.assertEqual([], popens, "not the persistent first-server rungs")

    def test_new_session_without_a_server_is_launched_unidentified(self):
        """No server: the gateway's persistent rungs, whose reply never
        reaches us — launched, but ``(None, None, None)``, so a drop is
        withheld; still no pane listing."""
        res, runs, popens = self._new_session(server_running=False)
        self.assertEqual((None, None, None), res)
        self.assertFalse(any("list-panes" in a for a in runs), runs)
        self.assertFalse(any("new-session" in a for a in runs), runs)
        self.assertTrue(any("new-session" in a for a in popens), popens)
        self.assertFalse(any("-P" in a for a in popens), popens)

    def test_new_session_unparseable_reply_withholds_the_identity(self):
        for reply, want in (("", (None, None)), ("%7\tx", ("%7", None))):
            with self.subTest(reply=reply):
                (pane, pid, err), _r, _p = self._new_session(
                    server_running=True, reply=reply)
                self.assertEqual(want, (pane, pid))
                self.assertIsNone(err)

    def test_new_session_refused_on_a_running_server_is_an_error(self):
        (pane, pid, err), _r, _p = self._new_session(
            server_running=True, new_session_rc=1, reply="")
        self.assertEqual((None, None), (pane, pid))
        self.assertIn("tmux new-session failed (rc=1)", err or "")

    def test_new_session_failure_is_still_an_error(self):
        class _FailPopen:
            returncode = 1
            stderr = None

            def wait(self):
                pass

        with patch.object(subprocess, "Popen", return_value=_FailPopen()), \
             patch.object(subprocess, "run"):
            pane, pid, err = launch_in_tmux_identified(
                "echo hi", self._config(new_session=True))
        self.assertEqual((None, None), (pane, pid))
        self.assertIn("tmux new-session failed", err or "")


class TestLaunchInTmuxSplitWindow(unittest.TestCase):
    def setUp(self):
        self.config = TmuxLaunchConfig(
            session="testsess", window="testwin",
            new_session=False, new_window=False,
        )

    def test_success_returns_pane_pid(self):
        # split-window also issues a follow-up Popen for select-window.
        # We patch subprocess.run for the split-window call and
        # subprocess.Popen for the select-window call.
        with patch.object(subprocess, "run",
                          return_value=_FakeRunResult(0, "77777\n", "")), \
             patch.object(subprocess, "Popen") as fake_popen:
            pid, err = launch_in_tmux("echo hi", self.config)
        self.assertEqual(pid, 77777)
        self.assertIsNone(err)
        fake_popen.assert_called_once()

    def test_failure_returns_error(self):
        with patch.object(subprocess, "run",
                          return_value=_FakeRunResult(
                              1, "", "boom\n")), \
             patch.object(subprocess, "Popen"):
            pid, err = launch_in_tmux("echo hi", self.config)
        self.assertIsNone(pid)
        self.assertIn("tmux split-window failed", err or "")

    def test_pid_format_in_argv(self):
        captured = {}

        def fake_run(argv, **kwargs):
            captured["argv"] = argv
            return _FakeRunResult(0, "1\n", "")

        with patch.object(subprocess, "run", side_effect=fake_run), \
             patch.object(subprocess, "Popen"):
            launch_in_tmux("echo hi", self.config)
        argv = captured["argv"]
        self.assertIn("-P", argv)
        idx = argv.index("-F")
        self.assertEqual(argv[idx + 1], "#{pane_pid}")

    def _capture_split_argv(self, config) -> list:
        captured = {}

        def fake_run(argv, **kwargs):
            captured["argv"] = argv
            return _FakeRunResult(0, "1\n", "")

        with patch.object(subprocess, "run", side_effect=fake_run), \
             patch.object(subprocess, "Popen"):
            launch_in_tmux("echo hi", config)
        return captured["argv"]

    def test_default_split_has_no_before_or_size(self):
        # Without the new fields, neither -b nor -l should appear (existing
        # callers stay byte-for-byte unchanged).
        argv = self._capture_split_argv(self.config)
        self.assertIn("-h", argv)
        self.assertNotIn("-b", argv)
        self.assertNotIn("-l", argv)

    def test_split_before_adds_b_flag(self):
        config = TmuxLaunchConfig(
            session="testsess", window="testwin",
            new_session=False, new_window=False,
            split_before=True,
        )
        argv = self._capture_split_argv(config)
        self.assertIn("-b", argv)

    def test_split_size_adds_l_flag_with_value(self):
        config = TmuxLaunchConfig(
            session="testsess", window="testwin",
            new_session=False, new_window=False,
            split_before=True, split_size=80,
        )
        argv = self._capture_split_argv(config)
        self.assertIn("-b", argv)
        idx = argv.index("-l")
        self.assertEqual(argv[idx + 1], "80")

    def test_default_target_is_window(self):
        # Without split_target_pane, -t targets the window.
        argv = self._capture_split_argv(self.config)
        idx = argv.index("-t")
        self.assertEqual(argv[idx + 1],
                         tmux_window_target("testsess", "testwin"))

    def test_split_target_pane_overrides_window_target(self):
        # With split_target_pane, -t targets that pane so the size is applied
        # against it, not the window's active pane.
        config = TmuxLaunchConfig(
            session="testsess", window="testwin",
            new_session=False, new_window=False,
            split_before=True, split_size=80,
            split_target_pane="%28",
        )
        argv = self._capture_split_argv(config)
        idx = argv.index("-t")
        self.assertEqual(argv[idx + 1], "%28")


class TestLaunchInTmuxNewSession(unittest.TestCase):
    def setUp(self):
        self.config = TmuxLaunchConfig(
            session="testsess", window="testwin",
            new_session=True, new_window=True,
        )

    def test_success_queries_pane_pid(self):
        # new-session uses Popen + wait; pane pid is queried via a
        # follow-up subprocess.run("tmux list-panes …").
        class _FakePopen:
            returncode = 0
            stderr = None

            def wait(self):
                pass

        # Patch list-panes to return a known pid.
        # Also patch the optional switch-client Popen call (no-op).
        with patch.object(subprocess, "Popen", return_value=_FakePopen()), \
             patch.object(subprocess, "run",
                          return_value=_FakeRunResult(0, "42424\n", "")):
            # Drop TMUX env so switch-client branch is skipped (irrelevant
            # to pid capture but keeps the assertion simple).
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("TMUX", None)
                pid, err = launch_in_tmux("echo hi", self.config)
        self.assertEqual(pid, 42424)
        self.assertIsNone(err)

    def test_failure_returns_error(self):
        class _FakePopenErr:
            returncode = 1

            class _Stderr:
                def read(self):
                    return b"create-session failed"

            stderr = _Stderr()

            def wait(self):
                pass

        # A server is "running" → plain attach path, so the only subprocess is
        # the (failing) Popen below. Patch the gateway's server-existence probe
        # so new_session_argv takes the attach path without a real list-sessions
        # (t952: the probe now routes through TmuxClient._server_running).
        with patch.object(agent_launch_utils._TMUX, "_server_running",
                          return_value=True), \
             patch.object(subprocess, "Popen", return_value=_FakePopenErr()):
            pid, err = launch_in_tmux("echo hi", self.config)
        self.assertIsNone(pid)
        self.assertIn("tmux new-session failed", err or "")


class TestLaunchCommandIsUnwrapped(unittest.TestCase):
    """The agent command must reach tmux as its own, verbatim argv element.

    This pins the contract task locks depend on (t1465): because nothing wraps
    the command, tmux's ``sh -c`` execs into the agent binary and the pane's
    pid IS the agent process, which is what
    ``lib/pid_anchor.sh::get_session_anchor_pid`` anchors a lock to. A wrapper
    that outlives the agent (a supervising shell, a ``; read`` tail) would keep
    a dead agent's lock reading as "alive" — a crash silently never detected.

    A wrapped launch would necessarily pass a DIFFERENT string (e.g.
    ``sh -c 'claude …; read'``), so exact-element membership is what catches it.
    """

    COMMAND = "claude --model opus '/aitask-pick 42'"

    def _assert_verbatim(self, argv):
        self.assertIn(
            self.COMMAND, argv,
            f"agent command was not passed verbatim to tmux; argv={argv!r}",
        )

    def test_new_window_passes_command_verbatim(self):
        captured = {}

        def fake_run(argv, **kwargs):
            captured["argv"] = argv
            return _FakeRunResult(0, "1\n", "")

        config = TmuxLaunchConfig(
            session="s", window="w", new_session=False, new_window=True,
        )
        with patch.object(subprocess, "run", side_effect=fake_run):
            launch_in_tmux(self.COMMAND, config)
        self._assert_verbatim(captured["argv"])
        # tmux takes the shell-command as the trailing operand.
        self.assertEqual(captured["argv"][-1], self.COMMAND)

    def test_split_window_passes_command_verbatim(self):
        captured = {}

        def fake_run(argv, **kwargs):
            captured["argv"] = argv
            return _FakeRunResult(0, "1\n", "")

        config = TmuxLaunchConfig(
            session="s", window="w", new_session=False, new_window=False,
        )
        with patch.object(subprocess, "run", side_effect=fake_run), \
             patch.object(subprocess, "Popen"):
            launch_in_tmux(self.COMMAND, config)
        self._assert_verbatim(captured["argv"])
        self.assertEqual(captured["argv"][-1], self.COMMAND)

    def test_new_session_passes_command_verbatim(self):
        captured = {}

        class _FakePopen:
            returncode = 0
            stderr = None

            def __init__(self, argv, **kwargs):
                captured["argv"] = argv

            def wait(self):
                pass

        config = TmuxLaunchConfig(
            session="s", window="w", new_session=True, new_window=True,
        )
        with patch.object(subprocess, "Popen", _FakePopen), \
             patch.object(subprocess, "run",
                          return_value=_FakeRunResult(0, "1\n", "")):
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("TMUX", None)
                launch_in_tmux(self.COMMAND, config)
        self._assert_verbatim(captured["argv"])


# NOTE: the new-session persistence ladder (systemd-run → setsid → plain) and
# `_systemd_user_available` now live in `lib/tmux_exec.py` (t952_1) and are
# covered by `tests/test_tmux_exec.py::TestNewSessionArgv` + the socket tests.
# `launch_in_tmux`'s new-session branch routes through `TmuxClient.new_session_argv`
# (t952_2), so the argv-shape unit tests that used to live here were removed to
# avoid duplicating that coverage.


@unittest.skipIf(shutil.which("tmux") is None, "tmux not installed")
class TestLaunchInTmuxIntegration(unittest.TestCase):
    """Live tmux integration: spawn sleep, verify pid alive.

    Isolated (t953): a private TMUX_TMPDIR + test socket so the launch can
    never touch the user's real servers (default OR the dedicated `ait`
    socket the gateway now targets when AITASKS_TMUX_SOCKET is unset).
    `agent_launch_utils._TMUX` caches its socket args at import, so the
    module-level singleton is rebuilt inside the patched env and restored
    in tearDown — mirroring test_tmux_exec.py::TestGatewayIntegration.
    """

    SESSION = "_t675_pid_integration"
    SOCK = "ait_t675_test"

    def setUp(self):
        import tempfile
        self._tmpdir = tempfile.mkdtemp(prefix="ait_t675_tmux_")
        # AIT_NO_SYSTEMD_RUN forces the setsid/plain rung: a systemd-run
        # transient unit would not inherit this test's TMUX_TMPDIR and would
        # land the server on a different socket than the isolated one.
        self._env = patch.dict(
            os.environ,
            {"TMUX_TMPDIR": self._tmpdir,
             "AITASKS_TMUX_SOCKET": self.SOCK,
             "AIT_NO_SYSTEMD_RUN": "1"},
            clear=False,
        )
        self._env.start()
        os.environ.pop("TMUX", None)  # not nested under the user's server
        self._saved_tmux = agent_launch_utils._TMUX
        agent_launch_utils._TMUX = agent_launch_utils.TmuxClient()
        self._client = agent_launch_utils._TMUX
        self._client.run(["kill-session", "-t", tmux_session_target(self.SESSION)])

    def tearDown(self):
        self._client.run(["kill-server"])
        agent_launch_utils._TMUX = self._saved_tmux
        self._env.stop()
        shutil.rmtree(self._tmpdir, ignore_errors=True)

    def test_new_session_pane_pid_alive(self):
        config = TmuxLaunchConfig(
            session=self.SESSION, window="w0",
            new_session=True, new_window=True,
        )
        pid, err = launch_in_tmux("sleep 30", config)
        self.assertIsNone(err)
        self.assertIsNotNone(pid)
        # Give tmux a moment to fork-exec.
        time.sleep(0.2)
        try:
            os.kill(int(pid), 0)
        except ProcessLookupError:
            self.fail(f"pane pid {pid} not alive immediately after launch")

    def test_new_window_pane_pid_alive(self):
        # First create the session.
        cfg_session = TmuxLaunchConfig(
            session=self.SESSION, window="w0",
            new_session=True, new_window=True,
        )
        _, err = launch_in_tmux("sleep 30", cfg_session)
        self.assertIsNone(err)
        # Now add a window.
        cfg_window = TmuxLaunchConfig(
            session=self.SESSION, window="w1",
            new_session=False, new_window=True,
        )
        pid, err = launch_in_tmux("sleep 30", cfg_window)
        self.assertIsNone(err)
        self.assertIsNotNone(pid)
        time.sleep(0.2)
        try:
            os.kill(int(pid), 0)
        except ProcessLookupError:
            self.fail(f"pane pid {pid} not alive immediately after launch")


if __name__ == "__main__":
    unittest.main()
