"""Tests for the tmux command gateway (t952_1).

`tmux_exec.TmuxClient` is the single Python owner of raw ``tmux`` spawns. These
tests pin its three contracts: the socket-flag knob (``AITASKS_TMUX_SOCKET``,
cached once at construction), the mandatory ``=session`` target formatting, the
``(rc, stdout)`` / ``(-1, "")`` spawn contract, and the new-session persistence
ladder (systemd-run → setsid → plain). The live test runs under a private
``TMUX_TMPDIR`` + unique socket so it never touches the user's tmux server (the
Python analogue of ``tests/lib/tmux_isolation.sh``'s ``require_isolated_tmux``).
"""
from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import suppress
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / ".aitask-scripts"
LIB_DIR = SCRIPTS_DIR / "lib"

sys.path.insert(0, str(LIB_DIR))
sys.path.insert(0, str(SCRIPTS_DIR))  # for the `monitor` package import below
import tmux_exec  # noqa: E402
from tmux_exec import (  # noqa: E402
    TMUX_SOCKET_ENV,
    TmuxClient,
    session_scope_target,
    session_target,
    tmux_socket_args,
    window_target,
)
from monitor import monitor_core  # noqa: E402
from monitor.monitor_core import TmuxMonitor  # noqa: E402
from monitor.tmux_control import TmuxControlClient  # noqa: E402


class _FakeRunResult:
    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = ""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _clear_socket_env():
    """Context manager dropping AITASKS_TMUX_SOCKET from the environment."""
    env = patch.dict(os.environ, {}, clear=False)
    env.start()
    os.environ.pop(TMUX_SOCKET_ENV, None)
    return env


def _short_socket_tmpdir(prefix: str) -> str:
    """A TMUX_TMPDIR short enough for AF_UNIX's ~104-byte ``sun_path`` limit.

    tmux appends ``tmux-<uid>/<socket>`` to TMUX_TMPDIR, and on macOS $TMPDIR is
    ``/private/var/folders/<hash>/<hash>/T/`` — ~53 bytes before this fixture
    adds anything, which pushes the socket path to 106 and makes every connect
    fail with "File name too long" (t1729). ``/tmp`` is short and present on
    every platform this suite runs on; fall back to the platform default if it
    somehow is not.
    """
    base = "/tmp" if os.path.isdir("/tmp") else None
    return tempfile.mkdtemp(prefix=prefix, dir=base)


class TestSocketArgs(unittest.TestCase):
    def test_unset_is_dedicated_default(self):
        # Unset env → the dedicated ait socket (t953).
        env = _clear_socket_env()
        try:
            self.assertEqual(tmux_socket_args(), ["-L", "ait"])
        finally:
            env.stop()

    def test_set_is_dash_L(self):
        with patch.dict(os.environ, {TMUX_SOCKET_ENV: "aitsock"}, clear=False):
            self.assertEqual(tmux_socket_args(), ["-L", "aitsock"])

    def test_empty_string_is_no_flag(self):
        # Set-but-empty is the legacy escape hatch (no flag → tmux follows
        # $TMUX). Load-bearing for tests/lib/tmux_isolation.sh's pin.
        with patch.dict(os.environ, {TMUX_SOCKET_ENV: ""}, clear=False):
            self.assertEqual(tmux_socket_args(), [])

    def test_whitespace_is_no_flag(self):
        # Whitespace-only collapses to the same escape hatch as empty.
        with patch.dict(os.environ, {TMUX_SOCKET_ENV: "   "}, clear=False):
            self.assertEqual(tmux_socket_args(), [])

    def test_default_value_is_default_socket(self):
        # The explicit opt-out spelling: tmux's default socket is literally
        # named "default", so `-L default` targets the user's default server.
        with patch.dict(os.environ, {TMUX_SOCKET_ENV: "default"}, clear=False):
            self.assertEqual(tmux_socket_args(), ["-L", "default"])

    def test_cached_at_construction(self):
        # The client must read the env ONCE at construction — the monitor
        # fallback is a hot path that must not re-read os.environ per call.
        with patch.dict(os.environ, {TMUX_SOCKET_ENV: "frozen"}, clear=False):
            client = TmuxClient()
        # Mutate the env AFTER construction; the cached value must not change.
        with patch.dict(os.environ, {TMUX_SOCKET_ENV: "changed"}, clear=False):
            self.assertEqual(client.socket_args, ["-L", "frozen"])

    def test_explicit_socket_args_override(self):
        client = TmuxClient(socket_args=["-S", "/tmp/x"])
        self.assertEqual(client.socket_args, ["-S", "/tmp/x"])


class TestTargetFormatting(unittest.TestCase):
    def test_session_target_exact_match(self):
        self.assertEqual(session_target("aitasks"), "=aitasks")

    def test_session_scope_target_trailing_colon(self):
        # A window-typed ``-t`` (``list-panes -s``) needs the colon, or a
        # window named after the session can capture the lookup (t1874).
        self.assertEqual(session_scope_target("aitasks"), "=aitasks:")

    def test_window_target(self):
        self.assertEqual(window_target("aitasks", "monitor"), "=aitasks:monitor")

    def test_window_target_trailing_colon_idiom(self):
        # ``new-window -t =sess:`` means "create in this session".
        self.assertEqual(window_target("aitasks", ""), "=aitasks:")

    def test_window_target_index(self):
        self.assertEqual(window_target("aitasks", 0), "=aitasks:0")

    def test_client_static_reexports(self):
        self.assertEqual(TmuxClient.session_target("s"), "=s")
        self.assertEqual(TmuxClient.session_scope_target("s"), "=s:")
        self.assertEqual(TmuxClient.window_target("s", "w"), "=s:w")


class TestRunContract(unittest.TestCase):
    def test_prepends_tmux_and_socket(self):
        captured = {}

        def fake_run(argv, **kwargs):
            captured["argv"] = argv
            return _FakeRunResult(0, "out\n", "")

        client = TmuxClient(socket_args=["-L", "sock"])
        with patch.object(subprocess, "run", side_effect=fake_run):
            rc, out = client.run(["list-sessions", "-F", "#{session_name}"])
        self.assertEqual(rc, 0)
        self.assertEqual(out, "out\n")
        self.assertEqual(
            captured["argv"],
            ["tmux", "-u", "-L", "sock", "list-sessions", "-F", "#{session_name}"],
        )

    def test_no_socket_when_empty(self):
        captured = {}

        def fake_run(argv, **kwargs):
            captured["argv"] = argv
            return _FakeRunResult(0, "", "")

        client = TmuxClient(socket_args=[])
        with patch.object(subprocess, "run", side_effect=fake_run):
            client.run(["kill-server"])
        # `-u` (policy 5) is a client flag, not a socket flag: it stays when
        # the socket args are empty.
        self.assertEqual(captured["argv"], ["tmux", "-u", "kill-server"])

    def test_file_not_found_is_minus_one(self):
        client = TmuxClient(socket_args=[])
        with patch.object(subprocess, "run", side_effect=FileNotFoundError):
            self.assertEqual(client.run(["list-sessions"]), (-1, ""))

    def test_timeout_is_minus_one(self):
        client = TmuxClient(socket_args=[])
        with patch.object(subprocess, "run",
                          side_effect=subprocess.TimeoutExpired("tmux", 5)):
            self.assertEqual(client.run(["list-sessions"]), (-1, ""))

    def test_nonzero_returncode_passthrough(self):
        client = TmuxClient(socket_args=[])
        with patch.object(subprocess, "run",
                          return_value=_FakeRunResult(1, "", "no server")):
            self.assertEqual(client.run(["list-sessions"]), (1, ""))


class TestRunChecked(unittest.TestCase):
    """`run_checked` keeps stderr and classifies — the status-bearing sibling
    of `run` (t1869). "No server" must never be confused with "could not look".
    """

    def _with(self, **kw):
        client = TmuxClient(socket_args=[])
        with patch.object(subprocess, "run", **kw):
            return client.run_checked(["list-sessions"])

    def test_ok(self):
        r = self._with(return_value=_FakeRunResult(0, "a\nb\n", ""))
        self.assertEqual((r.outcome, r.rc, r.stdout), ("ok", 0, "a\nb\n"))

    def test_no_tmux_binary(self):
        self.assertEqual(self._with(side_effect=FileNotFoundError).outcome,
                         "no_tmux")

    def test_timeout_is_failed_not_empty(self):
        r = self._with(side_effect=subprocess.TimeoutExpired("tmux", 5))
        self.assertEqual(r.outcome, "failed")

    def test_oserror_is_failed(self):
        self.assertEqual(self._with(side_effect=OSError).outcome, "failed")

    def test_missing_socket_is_no_server(self):
        r = self._with(return_value=_FakeRunResult(
            1, "", "error connecting to /tmp/tmux-1000/x (No such file or directory)\n"))
        self.assertEqual(r.outcome, "no_server")

    def test_dead_socket_is_no_server(self):
        r = self._with(return_value=_FakeRunResult(
            1, "", "no server running on /tmp/tmux-1000/x\n"))
        self.assertEqual(r.outcome, "no_server")

    def test_connection_refused_is_failed(self):
        # Not in the measured table: an unknown refusal must fail closed.
        r = self._with(return_value=_FakeRunResult(
            1, "", "error connecting to /tmp/tmux-1000/x (Connection refused)\n"))
        self.assertEqual(r.outcome, "failed")

    def test_other_nonzero_is_failed_and_keeps_stderr(self):
        r = self._with(return_value=_FakeRunResult(1, "", "unknown variable: X\n"))
        self.assertEqual((r.outcome, r.stderr), ("failed", "unknown variable: X\n"))
        self.assertTrue(tmux_exec.tmux_stderr_is("unknown_variable", r.stderr))

    def test_run_contract_unchanged(self):
        # The additive sibling must not have altered `run`'s own contract.
        client = TmuxClient(socket_args=[])
        with patch.object(subprocess, "run",
                          return_value=_FakeRunResult(1, "", "no server running on x")):
            self.assertEqual(client.run(["list-sessions"]), (1, ""))

    def test_stderr_table(self):
        is_ = tmux_exec.tmux_stderr_is
        self.assertTrue(is_("no_such_session", "can't find session: gone\n"))
        self.assertTrue(is_("no_such_session", "can't find window: gone\n"))
        self.assertFalse(is_("no_such_session", "unknown variable: X"))
        self.assertFalse(is_("no_server", ""))

    @unittest.skipUnless(shutil.which("tmux"), "tmux not installed")
    def test_live_messages_match_table(self):
        # Pin the table against the INSTALLED tmux, not against a transcription:
        # if a tmux release rewords a message, this fails instead of the
        # resolver silently treating "no server" as a failure (or vice versa).
        tmpdir = _short_socket_tmpdir("ait_rc_")
        env = patch.dict(os.environ, {"TMUX_TMPDIR": tmpdir})
        env.start()
        try:
            client = TmuxClient(socket_args=["-L", f"ait_rc_{os.getpid()}"])
            self.assertEqual(client.run_checked(["list-sessions"]).outcome,
                             "no_server")
            rc, _ = client.run(["new-session", "-d", "-s", "rc1", "sleep 30"])
            self.assertEqual(rc, 0)
            try:
                r = client.run_checked(["list-panes", "-s", "-t",
                                        session_target("gone"), "-F", "x"])
                self.assertTrue(tmux_exec.tmux_stderr_is("no_such_session", r.stderr),
                                r.stderr)
                r = client.run_checked(["show-environment", "-g",
                                        "AITASKS_PROJECT_nope_zz"])
                self.assertTrue(tmux_exec.tmux_stderr_is("unknown_variable", r.stderr),
                                r.stderr)
            finally:
                client.run(["kill-server"])
        finally:
            env.stop()
            shutil.rmtree(tmpdir, ignore_errors=True)


class TestSetClipboard(unittest.TestCase):
    def test_argv_and_stdin(self):
        # `load-buffer -w -` with the text on stdin: sets a tmux buffer AND
        # forwards to attached clients via OSC 52 — the only path that reaches
        # the system clipboard from a non-visible pane.
        captured = {}

        def fake_run(argv, **kwargs):
            captured["argv"] = argv
            captured["input"] = kwargs.get("input")
            return _FakeRunResult(0, "", "")

        client = TmuxClient(socket_args=["-L", "sock"])
        with patch.object(subprocess, "run", side_effect=fake_run):
            ok = client.set_clipboard("payload text")
        self.assertTrue(ok)
        self.assertEqual(
            captured["argv"], ["tmux", "-u", "-L", "sock", "load-buffer", "-w", "-"]
        )
        self.assertEqual(captured["input"], "payload text")

    def test_nonzero_returncode_is_false(self):
        # e.g. tmux < 3.2 rejecting `-w`, or no server.
        client = TmuxClient(socket_args=[])
        with patch.object(subprocess, "run",
                          return_value=_FakeRunResult(1, "", "unknown flag")):
            self.assertFalse(client.set_clipboard("x"))

    def test_file_not_found_is_false(self):
        client = TmuxClient(socket_args=[])
        with patch.object(subprocess, "run", side_effect=FileNotFoundError):
            self.assertFalse(client.set_clipboard("x"))

    def test_timeout_is_false(self):
        client = TmuxClient(socket_args=[])
        with patch.object(subprocess, "run",
                          side_effect=subprocess.TimeoutExpired("tmux", 5)):
            self.assertFalse(client.set_clipboard("x"))


class TestRunAsyncContract(unittest.TestCase):
    def test_oserror_is_minus_one(self):
        client = TmuxClient(socket_args=[])
        with patch.object(asyncio, "create_subprocess_exec",
                          side_effect=OSError):
            rc, out = asyncio.run(client.run_async(["list-sessions"]))
        self.assertEqual((rc, out), (-1, ""))

    def _cancel_mid_command(self) -> list:
        """Start ``run_async`` on a real ``sleep 30`` child, cancel it once the
        child runs, and return the spawned processes (t2522)."""
        client = TmuxClient(socket_args=[])
        client._launch = lambda args, base=None, cwd=None: (["sleep", "30"], {})
        procs: list = []
        real_exec = asyncio.create_subprocess_exec

        async def spawn(*argv, **kw):
            proc = await real_exec(*argv, **kw)
            procs.append(proc)
            return proc

        async def scenario():
            with patch.object(asyncio, "create_subprocess_exec", spawn):
                task = asyncio.create_task(client.run_async(["x"], timeout=30))
                while not procs:
                    await asyncio.sleep(0.01)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task

        asyncio.run(scenario())
        return procs

    def test_cancellation_kills_and_reaps_the_child_then_propagates(self):
        # Pre-fix the child outlived the cancelled call (a server close() left
        # tmux clients running); the CancelledError must still propagate.
        procs = self._cancel_mid_command()
        self.assertEqual(len(procs), 1)
        self.assertIsNotNone(procs[0].returncode, "child not reaped")
        with self.assertRaises(ProcessLookupError):
            os.kill(procs[0].pid, 0)

    def _run_cleanup_scenario(self, scenario):
        # A stuck gateway can survive cancellation in both fixture teardown
        # and asyncio.run() shutdown. Bound the whole test from outside its loop.
        runner = (
            "import runpy, sys\n"
            "case = runpy.run_path(sys.argv[1])['TestRunAsyncContract']()\n"
            "getattr(case, sys.argv[2])()\n"
        )
        try:
            result = subprocess.run(
                [sys.executable, "-c", runner, str(Path(__file__).resolve()), scenario.__name__],
                capture_output=True, text=True, timeout=8,
            )
        except subprocess.TimeoutExpired as error:
            raise self.failureException(
                f"Cleanup scenario exceeded its {error.timeout}-second process timeout"
            ) from None
        self.assertEqual(result.returncode, 0, result.stderr)

    async def _check_cleanup(
        self, command, *, cancel_command=False, cancel_cleanup=False,
        prepare_stdout=None, pass_fds=(),
    ):
        client = TmuxClient(socket_args=[])
        client._launch = lambda args: (command, {})
        communicating = asyncio.Event()
        waiting = asyncio.Event()
        release_wait = asyncio.Event()
        reaped = asyncio.Event()
        if not cancel_cleanup:
            release_wait.set()
        proc = original_wait = stdout_transport = None
        real_exec = asyncio.create_subprocess_exec

        async def spawn(*argv, **kwargs):
            nonlocal proc, original_wait, stdout_transport
            proc = await real_exec(*argv, limit=1024, pass_fds=pass_fds, **kwargs)
            original_wait = proc.wait
            stdout_transport = proc._transport.get_pipe_transport(1)
            if prepare_stdout is not None:
                await prepare_stdout(proc)

            async def stalled_communicate():
                communicating.set()
                await asyncio.Future()

            async def observed_wait():
                waiting.set()
                await release_wait.wait()
                returncode = await original_wait()
                reaped.set()
                return returncode

            proc.communicate = stalled_communicate
            proc.wait = observed_wait
            return proc

        with patch.object(asyncio, "create_subprocess_exec", spawn):
            task = asyncio.create_task(
                client.run_async(["x"], timeout=30 if cancel_command else 0.05)
            )
            try:
                await asyncio.wait_for(communicating.wait(), timeout=2)
                if cancel_command:
                    task.cancel("command cancelled")
                if cancel_cleanup:
                    await asyncio.wait_for(waiting.wait(), timeout=2)
                    task.cancel("cleanup cancelled")
                    await asyncio.sleep(0)
                    self.assertFalse(task.done(), "gateway exited during the reap")
                    release_wait.set()
                done, _ = await asyncio.wait({task}, timeout=2)
                self.assertIn(task, done, "gateway hung waiting for the child")
                if cancel_cleanup:
                    message = "command cancelled" if cancel_command else "cleanup cancelled"
                    with self.assertRaisesRegex(asyncio.CancelledError, message):
                        task.result()
                else:
                    self.assertEqual(task.result(), (-1, ""))
                self.assertTrue(reaped.is_set(), "gateway returned before the reap")
                self.assertIsNotNone(proc.returncode)
                self.assertTrue(stdout_transport.is_closing())
            finally:
                release_wait.set()
                if proc is not None:
                    with suppress(ProcessLookupError):
                        proc.kill()
                    stdout_transport.close()
                    await asyncio.wait_for(original_wait(), timeout=2)
                if not task.done():
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    def test_second_cancellation_waits_for_reap(self):
        self._run_cleanup_scenario(self._second_cancellation)

    def _second_cancellation(self):
        asyncio.run(self._check_cleanup(
            ["sleep", "30"], cancel_command=True, cancel_cleanup=True,
        ))

    def test_cancellation_during_timeout_waits_for_reap(self):
        self._run_cleanup_scenario(self._cancellation_during_timeout)

    def _cancellation_during_timeout(self):
        asyncio.run(self._check_cleanup(["sleep", "30"], cancel_cleanup=True))

    def test_timeout_reaps_child_with_paused_stdout(self):
        self._run_cleanup_scenario(self._paused_stdout_timeout)

    def _paused_stdout_timeout(self):
        async def wait_for_pause(proc):
            while not proc.stdout._paused:
                await asyncio.sleep(0.001)

        writer = "import os; os.write(1, b'x' * (1024 * 1024))"
        asyncio.run(self._check_cleanup(
            [sys.executable, "-c", writer], prepare_stdout=wait_for_pause,
        ))

    def test_timeout_reaps_child_while_descendant_holds_stdout(self):
        self._run_cleanup_scenario(self._inherited_stdout_timeout)

    def _inherited_stdout_timeout(self):
        release_read, release_write = os.pipe()
        holder_pid = None

        async def read_holder_pid(proc):
            nonlocal holder_pid
            holder_pid = int(await proc.stdout.readline())

        launcher = """
import subprocess, sys, time
fd = int(sys.argv[1])
holder = subprocess.Popen(
    [sys.executable, "-c", "import os, sys; os.read(int(sys.argv[1]), 1)", str(fd)],
    pass_fds=(fd,),
)
print(holder.pid, flush=True)
time.sleep(30)
"""
        try:
            asyncio.run(self._check_cleanup(
                [sys.executable, "-c", launcher, str(release_read)],
                prepare_stdout=read_holder_pid, pass_fds=(release_read,),
            ))
            os.kill(holder_pid, 0)
        finally:
            os.close(release_read)
            os.close(release_write)


class TestMonitorSubprocessRun(unittest.TestCase):
    """``tmux_run_subprocess_async`` never touches the control backend (t2522):
    a timeout there tears down every command queued on the connection."""

    def test_dispatches_to_run_async_not_the_control_backend(self):
        monitor = TmuxMonitor(session="s")
        monitor._backend = _FakeBackend(alive=True, sync_result=(0, "ctrl"))
        calls = []

        async def fake_run_async(args, timeout=5.0):
            calls.append((tuple(args), timeout))
            return (0, "sub")

        with patch.object(monitor._tmux, "run_async", side_effect=fake_run_async), \
                patch.object(monitor._tmux, "run_async_via_control") as via:
            rc, out = asyncio.run(monitor.tmux_run_subprocess_async(
                ["show-options", "-sqv", "@o"], timeout=0.5))
        self.assertEqual((rc, out), (0, "sub"))
        self.assertEqual(calls, [(("show-options", "-sqv", "@o"), 0.5)])
        via.assert_not_called()


class TestSpawn(unittest.TestCase):
    def test_argv_shape(self):
        captured = {}

        def fake_popen(argv, **kwargs):
            captured["argv"] = argv
            captured["kwargs"] = kwargs
            return object()

        client = TmuxClient(socket_args=["-L", "sock"])
        with patch.object(subprocess, "Popen", side_effect=fake_popen):
            client.spawn(["switch-client", "-t", "=sess"],
                         stderr=subprocess.DEVNULL)
        self.assertEqual(
            captured["argv"],
            ["tmux", "-u", "-L", "sock", "switch-client", "-t", "=sess"],
        )
        self.assertIn("stderr", captured["kwargs"])


class TestNewSessionArgv(unittest.TestCase):
    """new_session_argv: persistence ladder + socket injection (t956/t943)."""

    def _build(self, socket_args=None, **patches):
        defaults = {
            "server_running": False,        # genuine creation by default
            "systemd_available": False,
            "setsid": None,                 # shutil.which("setsid")
        }
        defaults.update(patches)

        def fake_which(name):
            if name == "setsid":
                return defaults["setsid"]
            return f"/usr/bin/{name}"

        def fake_run(argv, **kwargs):
            if argv[:1] == ["systemd-escape"]:
                return _FakeRunResult(0, "testsess\n", "")
            return _FakeRunResult(0, "", "")

        client = TmuxClient(socket_args=socket_args if socket_args is not None else [])
        with patch.object(TmuxClient, "_server_running",
                          return_value=defaults["server_running"]), \
             patch.object(tmux_exec, "_systemd_user_available",
                          return_value=defaults["systemd_available"]), \
             patch.object(tmux_exec.shutil, "which", side_effect=fake_which), \
             patch.object(subprocess, "run", side_effect=fake_run):
            return client.new_session_argv("testsess", "win", "echo hi")

    def test_server_running_is_plain_attach(self):
        argv = self._build(server_running=True)
        self.assertEqual(
            argv,
            ["tmux", "-u", "new-session", "-d", "-s", "testsess", "-n", "win",
             "echo hi"],
        )

    def test_no_server_with_systemd_wraps_in_session_slice(self):
        argv = self._build(systemd_available=True)
        self.assertEqual(argv[0], "systemd-run")
        self.assertIn("--slice=session.slice", argv)
        self.assertIn("--property=Type=forking", argv)
        self.assertIn("--property=KillMode=none", argv)
        self.assertIn("--collect", argv)
        tail = argv[argv.index("--") + 1:]
        self.assertEqual(tail[:4], ["tmux", "-u", "new-session", "-d"])
        self.assertIn("-c", tail)

    def test_no_server_no_systemd_with_setsid(self):
        argv = self._build(setsid="/usr/bin/setsid")
        self.assertEqual(argv[0], "setsid")
        self.assertEqual(argv[1:5], ["tmux", "-u", "new-session", "-d"])
        self.assertIn("-c", argv)

    def test_no_server_no_systemd_no_setsid_is_plain_with_cwd(self):
        argv = self._build()
        self.assertEqual(argv[:4], ["tmux", "-u", "new-session", "-d"])
        self.assertNotIn("systemd-run", argv)
        self.assertNotIn("setsid", argv)
        self.assertIn("-c", argv)

    def test_socket_flag_injected_after_tmux_on_attach(self):
        argv = self._build(socket_args=["-L", "sock"], server_running=True)
        self.assertEqual(argv[:4], ["tmux", "-u", "-L", "sock"])
        self.assertIn("new-session", argv)

    def test_socket_flag_injected_in_wrapped_creation(self):
        argv = self._build(socket_args=["-L", "sock"], setsid="/usr/bin/setsid")
        tail = argv[argv.index("setsid") + 1:]
        self.assertEqual(tail[:4], ["tmux", "-u", "-L", "sock"])


class _FakeBackend:
    """Duck-typed control-mode backend for dispatcher tests (no real tmux)."""

    def __init__(self, alive: bool, sync_result=None, async_result=None):
        self.is_alive = alive
        self._sync_result = sync_result
        self._async_result = async_result
        self.sync_calls: list[list[str]] = []
        self.async_calls: list[list[str]] = []

    def request_sync(self, args, timeout=None):
        self.sync_calls.append(args)
        return self._sync_result

    async def request_async(self, args, timeout=None):
        self.async_calls.append(args)
        return self._async_result


class TestRunViaControl(unittest.TestCase):
    """The control-mode exec dispatcher (t952_3): control-client when alive,
    subprocess fallback on rc == -1. Behavior-preserving port of the former
    TmuxMonitor.tmux_run / _tmux_async dispatch."""

    def test_none_backend_uses_subprocess(self):
        client = TmuxClient(socket_args=[])
        with patch.object(client, "run", return_value=(0, "viasub")) as m:
            rc, out = client.run_via_control(None, ["list-sessions"])
        self.assertEqual((rc, out), (0, "viasub"))
        m.assert_called_once()

    def test_dead_backend_uses_subprocess(self):
        client = TmuxClient(socket_args=[])
        backend = _FakeBackend(alive=False)
        with patch.object(client, "run", return_value=(0, "viasub")) as m:
            rc, out = client.run_via_control(backend, ["list-sessions"])
        self.assertEqual((rc, out), (0, "viasub"))
        self.assertEqual(backend.sync_calls, [])  # backend never consulted
        m.assert_called_once()

    def test_alive_backend_short_circuits(self):
        client = TmuxClient(socket_args=[])
        backend = _FakeBackend(alive=True, sync_result=(0, "fromctrl"))
        with patch.object(client, "run") as m:
            rc, out = client.run_via_control(backend, ["display-message"])
        self.assertEqual((rc, out), (0, "fromctrl"))
        self.assertEqual(backend.sync_calls, [["display-message"]])
        m.assert_not_called()  # subprocess fallback NOT taken on success

    def test_transport_failure_falls_back(self):
        client = TmuxClient(socket_args=[])
        backend = _FakeBackend(alive=True, sync_result=(-1, ""))
        with patch.object(client, "run", return_value=(0, "fallback")) as m:
            rc, out = client.run_via_control(backend, ["display-message"])
        # rc == -1 from the backend → fall through to subprocess.
        self.assertEqual((rc, out), (0, "fallback"))
        m.assert_called_once()

    def test_tmux_error_rc1_does_not_fall_back(self):
        # rc == 1 is a real tmux command error (not transport) — return it,
        # do NOT retry via subprocess.
        client = TmuxClient(socket_args=[])
        backend = _FakeBackend(alive=True, sync_result=(1, "err-body"))
        with patch.object(client, "run") as m:
            rc, out = client.run_via_control(backend, ["has-session"])
        self.assertEqual((rc, out), (1, "err-body"))
        m.assert_not_called()

    def test_async_alive_short_circuits(self):
        async def go():
            client = TmuxClient(socket_args=[])
            backend = _FakeBackend(alive=True, async_result=(0, "actrl"))
            with patch.object(client, "run_async") as m:
                rc, out = await client.run_async_via_control(backend, ["x"])
            m.assert_not_called()
            return rc, out
        self.assertEqual(asyncio.run(go()), (0, "actrl"))

    def test_async_transport_failure_falls_back(self):
        async def go():
            client = TmuxClient(socket_args=[])
            backend = _FakeBackend(alive=True, async_result=(-1, ""))

            async def fake_run_async(args, timeout=5.0):
                return (0, "afallback")
            with patch.object(client, "run_async", side_effect=fake_run_async):
                return await client.run_async_via_control(backend, ["x"])
        self.assertEqual(asyncio.run(go()), (0, "afallback"))


class TestResizePane(unittest.TestCase):
    """resize_pane: arg construction + optional control-mode dispatch."""

    def test_x_only_argv(self):
        client = TmuxClient(socket_args=["-L", "sock"])
        with patch.object(client, "run", return_value=(0, "")) as m:
            client.resize_pane("%3", x=40)
        m.assert_called_once_with(["resize-pane", "-t", "%3", "-x", "40"], timeout=tmux_exec._DEFAULT_TIMEOUT)

    def test_x_and_y_argv(self):
        client = TmuxClient(socket_args=[])
        with patch.object(client, "run", return_value=(0, "")) as m:
            client.resize_pane("%5", x=40, y=20)
        m.assert_called_once_with(["resize-pane", "-t", "%5", "-x", "40", "-y", "20"], timeout=tmux_exec._DEFAULT_TIMEOUT)

    def test_no_dimensions_is_bare_target(self):
        client = TmuxClient(socket_args=[])
        with patch.object(client, "run", return_value=(0, "")) as m:
            client.resize_pane("%1")
        m.assert_called_once_with(["resize-pane", "-t", "%1"], timeout=tmux_exec._DEFAULT_TIMEOUT)

    def test_backend_dispatches_via_control(self):
        # Direct gateway callers can still opt into control-mode dispatch.
        client = TmuxClient(socket_args=[])
        backend = _FakeBackend(alive=True, sync_result=(0, ""))
        with patch.object(client, "run") as m:
            rc, _ = client.resize_pane("%2", x=40, backend=backend)
        self.assertEqual(rc, 0)
        self.assertEqual(backend.sync_calls, [["resize-pane", "-t", "%2", "-x", "40"]])
        m.assert_not_called()


class TestMonitorResizePane(unittest.TestCase):
    """TmuxMonitor resize uses subprocess to avoid tmux growth reflow races."""

    def test_monitor_resize_does_not_forward_control_backend(self):
        monitor = TmuxMonitor(session="s")
        monitor._backend = _FakeBackend(alive=True, sync_result=(0, "ctrl"))

        with patch.object(monitor._tmux, "resize_pane", return_value=(0, "")) as m:
            rc, out = monitor.resize_pane("%2", x=40, timeout=2.0)

        self.assertEqual((rc, out), (0, ""))
        m.assert_called_once_with("%2", x=40, y=None, timeout=2.0)
        self.assertEqual(monitor._backend.sync_calls, [])


# --- Client UTF-8 and the tmux text model (policy 5, t2236) ----------------

#: What `tmux -u` writes for a session name, a TAB, an accented path and a
#: path segment holding a byte that is not valid UTF-8 (format output passes
#: it through raw).
_TMUX_BYTES = b"w\xc3\xafn\tpr\xc3\xb3j/b\xffd\n"
#: The single str every decoding route must produce from it: readable Unicode,
#: the invalid byte as a lone surrogate that round-trips.
_TMUX_TEXT = "wïn\tprój/b\udcffd\n"
_REAL_RUN = subprocess.run
_REAL_EXEC = asyncio.create_subprocess_exec


def _emit_argv(data: bytes) -> list[str]:
    """A real child process that writes ``data`` verbatim to stdout and stderr."""
    code = ("import sys; d = bytes.fromhex(%r); "
            "sys.stdout.buffer.write(d); sys.stderr.buffer.write(d)" % data.hex())
    return [sys.executable, "-c", code]


class _Codec:
    """Emulate one filesystem codec for ``os.fsencode`` / ``os.fsdecode``.

    ``surrogateescape`` is what CPython pairs with every non-UTF-8 fs encoding
    on POSIX. Patching the codec, not the locale, keeps the table independent
    of the platform (macOS always reports UTF-8) and of installed locales.
    """

    def __init__(self, name: str):
        self.name = name

    def __enter__(self):
        enc = lambda s: os.fspath(s).encode(self.name, "surrogateescape")  # noqa: E731
        dec = lambda b: b.decode(self.name, "surrogateescape")  # noqa: E731
        self._patches = [patch.object(tmux_exec.os, "fsencode", side_effect=enc),
                         patch.object(tmux_exec.os, "fsdecode", side_effect=dec)]
        for p in self._patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._patches):
            p.stop()


class TestTextModelDecoding(unittest.TestCase):
    """Every subprocess route decodes tmux output as UTF-8 + surrogateescape.

    Real child processes write the bytes, so the decode is the one Python's
    subprocess machinery performs with the kwargs the gateway passes — not a
    fake that never decodes anything.
    """

    def _run_via(self, method: str):
        def fake_run(argv, **kwargs):
            self.assertNotIn("text", kwargs, "text=True decodes with the locale codec")
            self.assertEqual((kwargs.get("encoding"), kwargs.get("errors")),
                             ("utf-8", "surrogateescape"))
            return _REAL_RUN(_emit_argv(_TMUX_BYTES), **kwargs)

        with patch.object(subprocess, "run", side_effect=fake_run):
            return getattr(TmuxClient(socket_args=[]), method)(["list-sessions"])

    def test_run_decodes_utf8_with_surrogateescape(self):
        rc, out = self._run_via("run")
        self.assertEqual((rc, out), (0, _TMUX_TEXT))
        self.assertEqual(out.encode("utf-8", "surrogateescape"), _TMUX_BYTES)

    def test_run_checked_decodes_stdout_and_stderr(self):
        res = self._run_via("run_checked")
        self.assertEqual((res.outcome, res.stdout, res.stderr),
                         ("ok", _TMUX_TEXT, _TMUX_TEXT))

    def test_run_async_decodes_the_same_text(self):
        async def fake_exec(*argv, **kwargs):
            return await _REAL_EXEC(*_emit_argv(_TMUX_BYTES), **kwargs)

        with patch.object(asyncio, "create_subprocess_exec", side_effect=fake_exec):
            rc, out = asyncio.run(TmuxClient(socket_args=[]).run_async(["x"]))
        self.assertEqual((rc, out), (0, _TMUX_TEXT))

    def test_decode_helper(self):
        self.assertEqual(tmux_exec.decode_tmux_output(_TMUX_BYTES), _TMUX_TEXT)

    def test_set_clipboard_sends_utf8_stdin(self):
        seen = {}

        def fake_run(argv, **kwargs):
            seen.update(kwargs)
            return _FakeRunResult(0, "", "")

        with patch.object(subprocess, "run", side_effect=fake_run):
            TmuxClient(socket_args=[]).set_clipboard("prój")
        self.assertNotIn("text", seen)
        self.assertEqual((seen["encoding"], seen["errors"], seen["input"]),
                         ("utf-8", "surrogateescape", "prój"))

    def test_run_with_input_sends_utf8_stdin_and_decodes(self):
        seen = {}

        def fake_run(argv, **kwargs):
            seen.update(kwargs)
            return _REAL_RUN(_emit_argv(_TMUX_BYTES), **kwargs)

        with patch.object(subprocess, "run", side_effect=fake_run):
            rc, out = TmuxClient(socket_args=[]).run_with_input(
                ["load-buffer", "-b", "x", "-"], "prój a;")
        self.assertNotIn("text", seen)
        self.assertEqual((seen["encoding"], seen["errors"], seen["input"]),
                         ("utf-8", "surrogateescape", "prój a;"))
        self.assertEqual((rc, out), (0, _TMUX_TEXT))


class TestTextModelEncoding(unittest.TestCase):
    """``encode_tmux_wire`` / ``encode_tmux_argv`` per filesystem codec.

    Rule: an argument goes out in its native OS bytes (``os.fsencode``) unless
    the OS codec cannot represent it; only then UTF-8 + surrogateescape.
    """

    OS_PATH = b"/tmp/pr\xc3\xb3j"  # native bytes of a non-ASCII directory

    def test_utf8_codec_keeps_every_element_str(self):
        with _Codec("utf-8"):
            argv = ["tmux", "-u", "has-session", "-t", "=wïn",
                    os.fsdecode(self.OS_PATH), "€wn"]
            self.assertEqual(tmux_exec.encode_tmux_argv(argv), argv)

    def test_ascii_codec(self):
        with _Codec("ascii"):
            os_path = "/tmp/pr\udcc3\udcb3j"  # what os.getcwd() returns there
            self.assertEqual(tmux_exec.encode_tmux_wire(os_path), self.OS_PATH)
            self.assertEqual(tmux_exec.encode_tmux_wire("wïn"), b"w\xc3\xafn")
            # A mixed string: tmux text + an OS-path surrogate, both right.
            self.assertEqual(tmux_exec.encode_tmux_wire("wïn " + os_path),
                             b"w\xc3\xafn " + self.OS_PATH)
            out = tmux_exec.encode_tmux_argv(["-c", os_path, "-t", "=wïn"])
            self.assertEqual(out, ["-c", os_path, "-t", b"=w\xc3\xafn"])

    def test_latin1_codec_documented_limitation(self):
        # Pinned so a change in the policy-5 limitation is noticed: OS paths
        # stay native, in-repertoire tmux text goes out in the locale codec,
        # out-of-repertoire text falls back to UTF-8.
        with _Codec("latin-1"):
            os_path = self.OS_PATH.decode("latin-1")  # 'prÃ³j', as Python sees it
            self.assertEqual(tmux_exec.encode_tmux_wire(os_path), self.OS_PATH)
            self.assertEqual(tmux_exec.encode_tmux_wire("wïn"), b"w\xefn")
            self.assertEqual(tmux_exec.encode_tmux_wire("€wn"),
                             "€wn".encode("utf-8"))

    def test_bytes_elements_pass_through(self):
        self.assertEqual(tmux_exec.encode_tmux_argv([b"\xff", "x"]), [b"\xff", "x"])

    def test_tmux_os_path(self):
        text = "/tmp/prój"  # as decoded from tmux's UTF-8
        with _Codec("utf-8"):
            self.assertEqual(tmux_exec.tmux_os_path(text), text)
            self.assertEqual(tmux_exec.tmux_os_path("/b\udcffd"), "/b\udcffd")
        for codec in ("ascii", "latin-1"):
            with self.subTest(codec=codec), _Codec(codec):
                self.assertEqual(os.fsencode(tmux_exec.tmux_os_path(text)),
                                 self.OS_PATH)


class TestControlLineParity(unittest.TestCase):
    """The control route sends each argument as its subprocess wire bytes."""

    OS_PATH = b"/tmp/pr\xc3\xb3j"

    def _args(self, codec):
        return ["set-option", "-t", "=€:", "@aitask_project_root",
                self.OS_PATH.decode(codec, "surrogateescape")]

    def test_per_argument_bytes_match_argv(self):
        from monitor.monitor_core import _control_line, _quote_arg
        for codec in ("utf-8", "ascii", "latin-1"):
            with self.subTest(codec=codec), _Codec(codec):
                args = self._args(codec)
                line = _control_line(args)
                self.assertTrue(line.endswith(b"\n"))
                wire = [a if isinstance(a, bytes) else os.fsencode(a)
                        for a in tmux_exec.encode_tmux_argv(args)]
                expected = b" ".join(
                    b'"' + w.replace(b"\\", b"\\\\").replace(b'"', b'\\"') + b'"'
                    for w in wire) + b"\n"
                self.assertEqual(line, expected)
                self.assertIn(b'"' + self.OS_PATH + b'"', line)
                # quoting is ASCII-only, so it commutes with the encoding
                self.assertEqual(tmux_exec.encode_tmux_wire(_quote_arg(args[-1])),
                                 b'"' + self.OS_PATH + b'"')

    def test_control_whole_line_encoding_would_corrupt_the_path(self):
        # Negative control for the bug class the per-argument rule prevents:
        # one non-encodable argument (`=€:`) pushes a whole-line encode to
        # UTF-8 and re-encodes the native Latin-1-decoded path beside it.
        from monitor.monitor_core import _quote_arg
        with _Codec("latin-1"):
            args = self._args("latin-1")
            joined = " ".join(_quote_arg(a) for a in args) + "\n"
            whole = tmux_exec.encode_tmux_wire(joined)
        self.assertNotIn(b'"' + self.OS_PATH + b'"', whole)
        self.assertIn(b'"/tmp/pr\xc3\x83\xc2\xb3j"', whole)


class TestControlDollarParity(unittest.TestCase):
    """A ``$`` reaches tmux literally on the control route, as on the
    subprocess route (t2449): tmux expands ``$NAME`` inside double quotes."""

    def test_dollar_is_escaped(self):
        from monitor.monitor_core import _quote_arg
        self.assertEqual(_quote_arg("$HOME ${X} $3"), r'"\$HOME \${X} \$3"')

    def test_tilde_is_escaped(self):
        # tmux expands a word-initial `~` even inside double quotes.
        from monitor.monitor_core import _quote_arg
        self.assertEqual(_quote_arg("~/x a~b"), r'"\~/x a\~b"')
        self.assertEqual(tmux_exec.tmux_quote("~/x $H"), r'"\~/x \$H"')

    def test_escape_order_keeps_backslash_dollar_literal(self):
        # `\$` in the value must stay a backslash then a literal dollar:
        # backslashes are doubled BEFORE the dollar is escaped.
        from monitor.monitor_core import _quote_arg
        self.assertEqual(_quote_arg("\\$X"), r'"\\\$X"')


class TestClientFlag(unittest.TestCase):
    """``-u`` comes first, ahead of the socket flag, on every argv builder."""

    def test_flag_value(self):
        self.assertEqual(tmux_exec.TMUX_CLIENT_FLAGS, ("-u",))

    def test_client_argv(self):
        self.assertEqual(TmuxClient(socket_args=["-L", "s"])._argv(["x"])[:4],
                         ["tmux", "-u", "-L", "s"])

    def test_attach_argv(self):
        c = TmuxControlClient(session="s", socket_args=["-L", "s"])
        self.assertEqual(c._attach_argv()[:4], ["tmux", "-u", "-L", "s"])


class TestControlAttachArgv(unittest.TestCase):
    """The control client's `tmux -C` argv: the three shapes of t2051.

    create (also the shape before any start pass ran), join and legacy. Each
    threads the socket flag (t952_3) and names the project as an exact-match
    target (t2242).
    """

    HEAD = ["tmux", "-u", "-L", "sock", "-C"]
    GUARD = ["has-session", "-t", "=mysess", ";"]

    def client(self, mode="", socket_args=("-L", "sock")):
        c = TmuxControlClient(session="mysess", socket_args=list(socket_args))
        c.helper_mode = mode
        return c

    def test_create_argv(self):
        expected = self.HEAD + self.GUARD + [
            "new-session", "-s", "_ait_control", "-c", "/",
            "-f", "no-output,ignore-size", "exec sleep 2147483647", ";",
            "set-option", "@aitask_control_helper", "aitasks-control-v1", ";",
            "set-option", "destroy-unattached", "on", ";",
            "set-hook", "client-session-changed",
            tmux_exec.AIT_CONTROL_BOUNCE_HOOK,
        ]
        self.assertEqual(self.client(monitor_core.HELPER_MODE_CREATE)._attach_argv(),
                         expected)
        # Before any pass chose a mode the argv is the create shape.
        self.assertEqual(self.client("")._attach_argv(), expected)

    def test_create_writes_only_to_the_new_session(self):
        # The option and hook commands carry no -t: they act on the session
        # this client just created, whatever happens to the name meanwhile.
        argv = self.client(monitor_core.HELPER_MODE_CREATE)._attach_argv()
        after_new = argv[argv.index("new-session"):]
        self.assertNotIn("-t", after_new)
        self.assertNotIn("-A", argv)
        self.assertNotIn("-g", argv)

    def test_join_argv_names_the_inspected_id(self):
        c = self.client(monitor_core.HELPER_MODE_JOIN)
        c._helper_id = "$7"
        self.assertEqual(
            c._attach_argv(),
            self.HEAD + self.GUARD
            + ["attach-session", "-t", "$7", "-f", "no-output,ignore-size"],
        )
        # A join writes nothing to the helper.
        self.assertNotIn("set-option", c._attach_argv())
        self.assertNotIn("set-hook", c._attach_argv())
        self.assertNotIn("_ait_control", c._attach_argv())

    def test_legacy_argv_is_the_old_project_attach(self):
        self.assertEqual(
            self.client(monitor_core.HELPER_MODE_LEGACY)._attach_argv(),
            self.HEAD + ["attach", "-t", "=mysess", "-f", "no-output,ignore-size"],
        )

    def test_no_socket_flag_when_empty(self):
        c = self.client(monitor_core.HELPER_MODE_LEGACY, socket_args=())
        self.assertEqual(
            c._attach_argv(),
            ["tmux", "-u", "-C", "attach", "-t", "=mysess",
             "-f", "no-output,ignore-size"],
        )

    def test_socket_args_default_from_env(self):
        with patch.dict(os.environ, {TMUX_SOCKET_ENV: "envsock"}, clear=False):
            c = TmuxControlClient(session="s")
        self.assertEqual(c._attach_argv()[:4], ["tmux", "-u", "-L", "envsock"])

    def test_project_target_is_exact_match_in_every_shape(self):
        # t2242: a bare `-t <session>` prefix-matches, so a control client for an
        # absent `aitasks` would attach to a running `aitasks_mob`.
        for mode in (monitor_core.HELPER_MODE_CREATE, monitor_core.HELPER_MODE_JOIN,
                     monitor_core.HELPER_MODE_LEGACY):
            with self.subTest(mode=mode):
                c = self.client(mode)
                c._helper_id = "$7"
                argv = c._attach_argv()
                self.assertEqual(argv[argv.index("-t") + 1], session_target("mysess"))
                self.assertNotIn("mysess", argv)


_NO_SERVER = tmux_exec.TmuxResult(
    "no_server", 1, "", "no server running on /tmp/tmux-1000/ait\n")


def _ok_listing(*rows: tuple[str, str]) -> "tmux_exec.TmuxResult":
    return tmux_exec.TmuxResult(
        "ok", 0, "".join(f"{sid}\t{name}\n" for sid, name in rows), "")


class _QueuedListingGateway:
    """A start-listing gateway with ONE ordered reply queue (t2373).

    ``run_async`` and ``run_checked`` both pop from the same queue and append
    to the same call log, so the code under test meets the replies in the order
    tmux would give them, whichever method it lists through. ``run_async``
    returns the reply as ``(rc, stdout)``, dropping stderr exactly as the real
    method does, so a no-server reply reads as ``(1, "")`` there.
    """

    def __init__(self, *replies, raises: Exception | None = None):
        self.replies = list(replies)
        self.raises = raises
        self.calls: list[tuple[str, list[str]]] = []

    def _pop(self, method, args):
        self.calls.append((method, list(args)))
        if self.raises is not None:
            raise self.raises
        return self.replies.pop(0)

    def run_checked(self, args, timeout=5.0):
        return self._pop("run_checked", args)

    async def run_async(self, args, timeout=5.0):
        reply = self._pop("run_async", args)
        return reply.rc, reply.stdout


class TestControlStartListing(unittest.TestCase):
    """A start pass classifies the ONE listing that failed (t2373).

    A second no-server probe after a failed listing could meet a server that
    came back meanwhile, and the outage would be lost: ``lost_project`` empty,
    no ``exit_seen`` for the supervisor. Only tmux's own no-server answer counts;
    a timeout, a missing binary or an exception is "could not look".
    """

    PROJECT = ("$1", "p1")

    def run_pass(self, gateway, expected="$1"):
        client = TmuxControlClient(session="p1", socket_args=[],
                                   expected_project_id=expected)
        client._gateway = gateway
        outcome = asyncio.run(client._start_pass(final=True))
        return client, outcome

    def listings(self, gateway):
        return [m for m, args in gateway.calls if args[:1] == ["list-sessions"]]

    def test_no_server_then_server_back_keeps_the_outage(self):
        # The reviewer's seam: the listing says "no server", and a second
        # listing would find the server back with the project in it.
        gw = _QueuedListingGateway(_NO_SERVER, _ok_listing(self.PROJECT))
        client, outcome = self.run_pass(gw)
        # The loss reason first: that is the observable bug, not the count.
        self.assertEqual(client.lost_project, "server_gone")
        self.assertIs(outcome, False)
        self.assertEqual(self.listings(gw), ["run_checked"])
        self.assertEqual(len(gw.replies), 1, "the second reply must stay unread")

    def test_timed_out_listing_is_not_absence(self):
        gw = _QueuedListingGateway(tmux_exec.TmuxResult("failed", -1, "", ""))
        client, outcome = self.run_pass(gw)
        self.assertEqual(client.lost_project, "")
        self.assertIs(outcome, False)
        self.assertEqual(len(gw.calls), 1)

    def test_missing_tmux_binary_is_not_no_server(self):
        gw = _QueuedListingGateway(tmux_exec.TmuxResult("no_tmux", -1, "", ""))
        client, outcome = self.run_pass(gw)
        self.assertEqual(client.lost_project, "")
        self.assertIs(outcome, False)
        self.assertEqual(len(gw.calls), 1)

    def test_listing_exception_is_not_an_answer(self):
        gw = _QueuedListingGateway(raises=RuntimeError("boom"))
        client, outcome = self.run_pass(gw)
        self.assertEqual(client.lost_project, "")
        self.assertIs(outcome, False)

    def test_no_server_on_a_first_start_records_nothing(self):
        # No expected project: there was nothing to lose.
        gw = _QueuedListingGateway(_NO_SERVER)
        client, outcome = self.run_pass(gw, expected=None)
        self.assertEqual(client.lost_project, "")
        self.assertIs(outcome, False)

    def test_listing_without_the_project_reads_as_gone(self):
        gw = _QueuedListingGateway(_ok_listing(("$4", "keep")))
        client, outcome = self.run_pass(gw)
        self.assertEqual(client.lost_project, "gone")
        self.assertIs(outcome, False)
        self.assertEqual(len(gw.calls), 1)


class TestControlStartListingCancel(unittest.TestCase):
    """Cancelling a start while its threaded listing is in flight (t2373).

    Runs at client level on the test's own loop: a failed
    ``TmuxControlBackend.start()`` calls ``stop()`` before it returns, which
    stops the loop, so a release after it would see no spawn from teardown
    alone. ``stop()`` and the start timeout both end a start by cancelling the
    task running ``client.start()`` — which is what this does directly.
    """

    def harness(self):
        entered = threading.Event()
        release = threading.Event()
        finished = threading.Event()
        self.addCleanup(release.set)
        checked_calls = []

        class BlockingGateway:
            def run_checked(self, args, timeout=5.0):
                checked_calls.append(list(args))
                entered.set()
                release.wait(10)
                finished.set()
                # The project and no helper row: create mode, a spawn is next.
                return _ok_listing(("$1", "p1"))

        spawned = []

        async def recorder(*argv, **kwargs):
            spawned.append([os.fsdecode(a) if isinstance(a, bytes) else a
                            for a in argv])
            raise FileNotFoundError("recorder: nothing is ever spawned")

        client = TmuxControlClient(session="p1", socket_args=[])
        client._gateway = BlockingGateway()
        return client, entered, release, finished, checked_calls, spawned, recorder

    def drive(self, cancel: bool):
        client, entered, release, finished, checked, spawned, recorder = self.harness()

        async def run():
            task = asyncio.create_task(client.start())
            try:
                self.assertTrue(await asyncio.to_thread(entered.wait, 2),
                                "listing never started")
                if cancel:
                    task.cancel()
                # The loop keeps running from here on: a start that ignored the
                # cancel would reach the spawn once the listing answers.
                release.set()
                self.assertTrue(await asyncio.to_thread(finished.wait, 2),
                                "listing worker never finished")
                if cancel:
                    # Await the terminal state, with a deadline: a start that
                    # ignored the cancel would go on to the spawn and return
                    # False here instead of raising.
                    with self.assertRaises(asyncio.CancelledError):
                        await asyncio.wait_for(task, 2)
                    self.assertTrue(task.cancelled())
                    return None
                return await asyncio.wait_for(task, 2)
            finally:
                release.set()
                if not task.done():
                    task.cancel()

        with patch.object(monitor_core.asyncio, "create_subprocess_exec", recorder):
            outcome = asyncio.run(run())
        return client, outcome, checked, spawned

    def test_cancel_during_the_listing_spawns_nothing(self):
        client, _, checked, spawned = self.drive(cancel=True)
        self.assertEqual(len(checked), 1)
        self.assertEqual(spawned, [])
        self.assertIsNone(client._proc)

    def test_positive_control_without_cancel_reaches_the_spawn(self):
        # Proves the recorder sees the spawn the cancel case says never happened.
        client, outcome, checked, spawned = self.drive(cancel=False)
        self.assertIs(outcome, False)
        self.assertEqual(len(checked), 1)
        self.assertEqual(len(spawned), 1, spawned)
        self.assertIn("-C", spawned[0])
        self.assertIsNone(client._proc)


class TestControlHelperPrimitives(unittest.TestCase):
    """The helper-session primitives in the gateway (t2051)."""

    def test_reserved_name(self):
        self.assertTrue(tmux_exec.is_reserved_session_name("_ait_control"))
        self.assertFalse(tmux_exec.is_reserved_session_name("aitasks"))
        self.assertFalse(tmux_exec.is_reserved_session_name("_ait_control2"))

    def test_python_validators_refuse_the_reserved_name(self):
        # Twins of tmux_bootstrap.sh::_tmux_bootstrap_session_name_ok, whose
        # shell half is pinned in tests/test_ide_session_override.sh.
        import agent_launch_utils
        import agent_restore
        for ok in (agent_launch_utils._tmux_session_name_ok,
                   agent_restore.session_name_ok):
            with self.subTest(validator=ok.__module__):
                self.assertFalse(ok("_ait_control"))
                self.assertTrue(ok("_ait_control2"))
                self.assertTrue(ok("aitasks"))
                self.assertFalse(ok("a.b"))

    def test_get_tmux_sessions_drops_only_an_owned_helper(self):
        import agent_launch_utils

        class FakeTmux:
            def __init__(self, marker_reply):
                self.marker_reply = marker_reply
                self.calls = []

            def run(self, args, timeout=5.0):
                self.calls.append(args)
                if args[0] == "list-sessions":
                    return 0, "$0\ts\n$4\t_ait_control\n$2\tp2\n"
                return self.marker_reply

        cases = [
            ((0, "aitasks-control-v1\n"), ["s", "p2"]),             # ours
            ((0, "\n"), ["s", "_ait_control", "p2"]),                # unmarked / inherited
            ((0, "other-v1\n"), ["s", "_ait_control", "p2"]),        # someone else's
            ((1, ""), ["s", "_ait_control", "p2"]),                   # unreadable
            ((-1, ""), ["s", "_ait_control", "p2"]),
        ]
        for reply, expected in cases:
            with self.subTest(reply=reply):
                fake = FakeTmux(reply)
                with patch.object(agent_launch_utils, "_TMUX", fake):
                    self.assertEqual(agent_launch_utils.get_tmux_sessions(), expected)
                # The marker is read by session id, once, for that row only.
                self.assertEqual(
                    fake.calls[1:],
                    [["show-options", "-qv", "-t", "$4:", "@aitask_control_helper"]])

    def test_get_tmux_sessions_makes_one_call_without_a_helper_row(self):
        import agent_launch_utils

        class FakeTmux:
            calls = 0

            def run(self, args, timeout=5.0):
                FakeTmux.calls += 1
                return 0, "$0\ts\n$2\tp2\n"

        with patch.object(agent_launch_utils, "_TMUX", FakeTmux()):
            self.assertEqual(agent_launch_utils.get_tmux_sessions(), ["s", "p2"])
        self.assertEqual(FakeTmux.calls, 1)

    def test_parse_session_rows(self):
        out = "$1\t_ait_control\n$0\ts\n\nnot-a-row\n$x\tbad\n$12\ta\tb\n"
        self.assertEqual(tmux_exec.parse_session_rows(out),
                         [("$1", "_ait_control"), ("$0", "s"), ("$12", "a\tb")])

    def test_parse_session_rows_splits_on_newline_only(self):
        # U+2028 / U+0085 / form feed are line boundaries for str.splitlines()
        # and legal bytes of a session name; tmux frames rows with "\n" alone.
        for sep in ("\u2028", "\u0085", "\x0c", "\x1c", "\r"):
            with self.subTest(sep=repr(sep)):
                name = f"a{sep}b"
                rows = tmux_exec.parse_session_rows(f"$3\t{name}\n$4\tother\n")
                self.assertEqual(rows, [("$3", name), ("$4", "other")])
                self.assertEqual(tmux_exec.session_id_by_name(rows, name), "$3")

    def test_session_id_by_name_is_exact(self):
        rows = [("$1", "aitasks_mob"), ("$2", "aitasks")]
        self.assertEqual(tmux_exec.session_id_by_name(rows, "aitasks"), "$2")
        self.assertIsNone(tmux_exec.session_id_by_name(rows, "aitask"))

    def test_marker_args_read_the_sessions_own_value(self):
        # show-options without -A returns only the session-local value; a
        # format (`#{@aitask_control_helper}`) would follow inheritance.
        self.assertEqual(tmux_exec.control_helper_marker_args("$3"),
                         ["show-options", "-qv", "-t", "$3:", "@aitask_control_helper"])
        self.assertEqual(tmux_exec.control_helper_marker_args(),
                         ["show-options", "-qv", "@aitask_control_helper"])
        self.assertNotIn("-A", tmux_exec.control_helper_marker_args("$3"))

    def test_marker_owned_verdicts(self):
        owned = tmux_exec.control_helper_marker_owned
        self.assertIs(owned(0, "aitasks-control-v1\n"), True)
        self.assertIs(owned(0, ""), False)
        self.assertIs(owned(0, "aitasks-control-v2\n"), False)
        self.assertIs(owned(0, " aitasks-control-v1\n"), False)
        self.assertIsNone(owned(1, ""))
        self.assertIsNone(owned(-1, ""))

    def test_control_helper_owned_asks_by_id(self):
        calls = []

        def run(args):
            calls.append(args)
            return 0, "aitasks-control-v1\n"

        self.assertIs(tmux_exec.control_helper_owned(run, "$9"), True)
        self.assertEqual(calls, [tmux_exec.control_helper_marker_args("$9")])

    def test_bounce_hook_is_tmux_commands_only(self):
        hook = tmux_exec.AIT_CONTROL_BOUNCE_HOOK
        # No job, no shell, no file: the helper can outlive any checkout.
        for token in ("run-shell", "$", "/", "sh ", ".sh"):
            self.assertNotIn(token, hook)
        # Both guard conditions, evaluated when the hook runs.
        self.assertIn("#{==:#{client_control_mode},0}", hook)
        self.assertIn("#{==:#{client_session},_ait_control}", hook)
        self.assertIn("#{==:#{server_sessions},1}", hook)
        self.assertTrue(hook.startswith("if-shell -F '#{&&:"))


@unittest.skipIf(shutil.which("tmux") is None, "tmux not installed")
class TestGatewayIntegration(unittest.TestCase):
    """Live spawn through the gateway under a private socket + TMUX_TMPDIR.

    Fully isolated from the user's tmux server: a unique ``-L`` socket on a
    throwaway ``TMUX_TMPDIR`` (the Python analogue of ``require_isolated_tmux``).
    """

    SESSION = "_t952_1_gw_integration"
    SOCK = "ait_t952_1_test"

    def setUp(self):
        self._tmpdir = _short_socket_tmpdir("ait_t952_1_tmux_")
        # AIT_NO_SYSTEMD_RUN forces the setsid/plain rung of new_session_argv:
        # systemd-run --user spawns the server in a transient unit that does not
        # inherit this test's TMUX_TMPDIR, which would land the server on a
        # different socket than the isolated one we probe. setsid/plain inherit
        # the env, keeping the server on our private socket.
        self._env = patch.dict(
            os.environ,
            {"TMUX_TMPDIR": self._tmpdir, TMUX_SOCKET_ENV: self.SOCK,
             "AIT_NO_SYSTEMD_RUN": "1"},
            clear=False,
        )
        self._env.start()
        os.environ.pop("TMUX", None)  # not nested under the user's server
        self.client = TmuxClient()  # picks up the isolated socket

    def tearDown(self):
        self.client.run(["kill-server"])
        self._env.stop()
        shutil.rmtree(self._tmpdir, ignore_errors=True)

    def test_spawn_and_list_through_gateway(self):
        # No server yet → empty list.
        rc, out = self.client.run(["list-sessions", "-F", "#{session_name}"])
        self.assertFalse([s for s in out.splitlines() if s])
        # Create a detached session via the gateway argv builder, on the
        # isolated socket.
        argv = self.client.new_session_argv(self.SESSION, "w0", "sleep 30")
        proc = subprocess.Popen(tmux_exec.encode_tmux_argv(argv),
                                stderr=subprocess.PIPE)
        _, stderr = proc.communicate()  # drain pipe (closes the reader)
        self.assertEqual(proc.returncode, 0, (stderr or b"").decode())
        # The isolated server now lists exactly our session.
        rc, out = self.client.run(["list-sessions", "-F", "#{session_name}"])
        self.assertEqual(rc, 0)
        self.assertIn(self.SESSION, out.splitlines())

    def test_socket_isolation_keeps_default_server_untouched(self):
        # Sanity: the gateway argv carries our test socket, so nothing here can
        # reach the user's default server.
        argv = self.client.new_session_argv(self.SESSION, "w0", "sleep 1")
        # The tmux token is followed by `-u` then our -L socket in every rung.
        tmux_idx = argv.index("tmux")
        self.assertEqual(argv[tmux_idx + 1:tmux_idx + 4], ["-u", "-L", self.SOCK])


# --- Pane PATH (policy 4, t1689) ------------------------------------------

_H = "/h"
_SHIMS = "/h/.local/share/mise/shims"
_LOCAL = "/h/.local/bin"
_FW = "/h/.aitask/bin"
# The hazardous spawner order and what the gateway must turn it into.
_BAD_PATH = f"{_LOCAL}:{_SHIMS}:/usr/bin"
_GOOD_PATH = f"{_SHIMS}:{_LOCAL}:/usr/bin"

_CW = "/h/.local/share/mise/command-wrappers/bin"
_INST = "/h/.local/share/mise/installs"
_OMARCHY = "/usr/share/omarchy/bin"
_OPENCODE = "/h/.opencode/bin"

# (label, path, environ, expected). Every case runs through BOTH the Python
# function and the shell mirror (TestShellParity), so the table is the contract.
_NORMALIZE_CASES = [
    ("no mise entry is unchanged, even with ~/.local/bin first",
     f"{_LOCAL}:/usr/bin", {"HOME": _H}, f"{_LOCAL}:/usr/bin"),
    ("no mise entry: ~/.local/bin last is unchanged",
     f"/usr/bin:{_LOCAL}", {"HOME": _H}, f"/usr/bin:{_LOCAL}"),
    ("no mise entry: repeated ~/.local/bin is unchanged",
     f"{_LOCAL}:/usr/bin:{_LOCAL}", {"HOME": _H}, f"{_LOCAL}:/usr/bin:{_LOCAL}"),
    ("empty path is unchanged", "", {"HOME": _H}, ""),
    ("~/.local/bin moves behind the shims (the t1689 order)",
     _BAD_PATH, {"HOME": _H}, _GOOD_PATH),
    ("only ~/.local/bin moves (the t2143 bad env)",
     f"{_LOCAL}:{_OMARCHY}:{_SHIMS}:/usr/bin", {"HOME": _H},
     f"{_OMARCHY}:{_SHIMS}:{_LOCAL}:/usr/bin"),
    ("~/.local/bin goes behind the LAST mise entry",
     f"{_FW}:{_LOCAL}:{_OMARCHY}:{_SHIMS}:{_INST}/node/20/bin:/usr/bin",
     {"HOME": _H},
     f"{_FW}:{_OMARCHY}:{_SHIMS}:{_INST}/node/20/bin:{_LOCAL}:/usr/bin"),
    ("a fresh mise-activated shell is unchanged (t2144)",
     f"{_OPENCODE}:/h/flutter/bin:{_CW}:{_SHIMS}:{_CW}:{_FW}"
     f":{_INST}/java/21/bin:{_INST}/opencode/latest/node_modules/.bin"
     f":{_OPENCODE}:{_OMARCHY}:/usr/bin:{_LOCAL}:/usr/bin/core_perl",
     {"HOME": _H},
     f"{_OPENCODE}:/h/flutter/bin:{_CW}:{_SHIMS}:{_CW}:{_FW}"
     f":{_INST}/java/21/bin:{_INST}/opencode/latest/node_modules/.bin"
     f":{_OPENCODE}:{_OMARCHY}:/usr/bin:{_LOCAL}:/usr/bin/core_perl"),
    ("the t2143-finding activated order is unchanged",
     f"{_CW}:{_FW}:{_OPENCODE}:/h/flutter/bin:{_INST}/java/21/bin"
     f":/usr/bin:{_LOCAL}", {"HOME": _H},
     f"{_CW}:{_FW}:{_OPENCODE}:/h/flutter/bin:{_INST}/java/21/bin"
     f":/usr/bin:{_LOCAL}"),
    ("command-wrappers counts as a mise entry",
     f"{_LOCAL}:{_CW}:/usr/bin", {"HOME": _H}, f"{_CW}:{_LOCAL}:/usr/bin"),
    ("~/.local/bin between mise entries moves past the last one",
     f"{_CW}:{_LOCAL}:{_SHIMS}:/usr/bin", {"HOME": _H},
     f"{_CW}:{_SHIMS}:{_LOCAL}:/usr/bin"),
    ("other dirs ahead of mise keep their place",
     f"/usr/bin:{_FW}:{_SHIMS}", {"HOME": _H}, f"/usr/bin:{_FW}:{_SHIMS}"),
    ("duplicates move in order; one already behind stays",
     f"{_LOCAL}:{_SHIMS}:{_LOCAL}/", {"HOME": _H},
     f"{_SHIMS}:{_LOCAL}:{_LOCAL}/"),
    ("empty entries survive",
     f"{_LOCAL}::{_SHIMS}:", {"HOME": _H}, f":{_SHIMS}:{_LOCAL}:"),
    ("trailing slashes compare equal but are kept verbatim",
     f"{_LOCAL}/:{_SHIMS}/", {"HOME": _H}, f"{_SHIMS}/:{_LOCAL}/"),
    ("MISE_DATA_DIR replaces the default data dir",
     f"{_LOCAL}:/m/shims:{_SHIMS}", {"HOME": _H, "MISE_DATA_DIR": "/m/"},
     f"/m/shims:{_LOCAL}:{_SHIMS}"),
    ("XDG_DATA_HOME relocates the data dir",
     f"{_LOCAL}:/x/mise/shims", {"HOME": _H, "XDG_DATA_HOME": "/x"},
     f"/x/mise/shims:{_LOCAL}"),
    ("a sibling dir sharing the name prefix is not mise",
     f"{_LOCAL}:/h/.local/share/mise-old/bin", {"HOME": _H},
     f"{_LOCAL}:/h/.local/share/mise-old/bin"),
    ("an all-slash MISE_DATA_DIR is unchanged",
     f"{_LOCAL}:{_SHIMS}", {"HOME": _H, "MISE_DATA_DIR": "/"},
     f"{_LOCAL}:{_SHIMS}"),
    ("no HOME and no data dir override is unchanged",
     f"{_LOCAL}:{_SHIMS}", {}, f"{_LOCAL}:{_SHIMS}"),
    ("no HOME with MISE_DATA_DIR is unchanged (no hazard dir)",
     f"{_LOCAL}:/m/shims", {"MISE_DATA_DIR": "/m"}, f"{_LOCAL}:/m/shims"),
    ("overlapping roles: ~/.local/bin as the last mise entry is kept",
     f"{_LOCAL}:/h/.local/shims:{_LOCAL}/", {"HOME": _H,
                                             "MISE_DATA_DIR": "/h/.local"},
     f"/h/.local/shims:{_LOCAL}:{_LOCAL}/"),
]

_SPAWN_PATH_ENV_KEYS = ("HOME", "PATH", "MISE_DATA_DIR", "XDG_DATA_HOME",
                        "AITASKS_HOME")


def _spawn_path_env(path: str | None, home: str = _H):
    """Patch os.environ to exactly HOME/PATH for the normalizer's inputs."""
    env = patch.dict(os.environ, {}, clear=False)
    env.start()
    for key in _SPAWN_PATH_ENV_KEYS:
        os.environ.pop(key, None)
    os.environ["HOME"] = home
    if path is not None:
        os.environ["PATH"] = path
    return env


class TestNormalizeSpawnPath(unittest.TestCase):
    def test_table(self):
        for label, path, environ, expected in _NORMALIZE_CASES:
            with self.subTest(label):
                self.assertEqual(
                    tmux_exec.normalize_spawn_path(path, environ), expected)

    def test_idempotent(self):
        for label, path, environ, _ in _NORMALIZE_CASES:
            with self.subTest(label):
                once = tmux_exec.normalize_spawn_path(path, environ)
                self.assertEqual(
                    tmux_exec.normalize_spawn_path(once, environ), once)

    def test_preserves_entries(self):
        """Only a reorder: no entry dropped or duplicated."""
        for label, path, environ, _ in _NORMALIZE_CASES:
            with self.subTest(label):
                out = tmux_exec.normalize_spawn_path(path, environ)
                self.assertEqual(sorted(out.split(":")),
                                 sorted(path.split(":")))

    def test_reads_os_environ_by_default(self):
        env = _spawn_path_env(_BAD_PATH)
        try:
            self.assertEqual(tmux_exec.normalize_spawn_path(_BAD_PATH),
                             _GOOD_PATH)
        finally:
            env.stop()

    def test_creates_pane(self):
        for args in (["new-window", "-d"], ["split-window"],
                     ["new-session", "-d"], ["respawn-pane", "-k"],
                     ["respawn-window"],
                     ["display-message", ";", "split-window", "-h"]):
            with self.subTest(args):
                self.assertTrue(tmux_exec.creates_pane(args))
        for args in (["list-panes", "-a"], ["display-message", "-p"],
                     ["kill-pane", "-t", "%1"], []):
            with self.subTest(args):
                self.assertFalse(tmux_exec.creates_pane(args))


class TestShellParity(unittest.TestCase):
    """lib/spawn_path.sh must answer the table exactly like the Python rule."""

    BASH = shutil.which("bash")

    def _shell(self, path: str, environ: dict) -> str:
        script = ('source "$0"; ait_spawn_path_normalize "$1"; '
                  'printf %s "$AIT_SPAWN_PATH"')
        result = subprocess.run(
            [self.BASH, "-c", script, str(LIB_DIR / "spawn_path.sh"), path],
            capture_output=True, text=True, env=dict(environ), timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    @unittest.skipIf(shutil.which("bash") is None, "bash not installed")
    def test_table(self):
        for label, path, environ, expected in _NORMALIZE_CASES:
            with self.subTest(label):
                self.assertEqual(self._shell(path, environ), expected)
                self.assertEqual(self._shell(path, environ),
                                 tmux_exec.normalize_spawn_path(path, environ))

    @unittest.skipIf(shutil.which("bash") is None, "bash not installed")
    def test_idempotent_and_preserves_entries(self):
        for label, path, environ, _ in _NORMALIZE_CASES:
            with self.subTest(label):
                once = self._shell(path, environ)
                self.assertEqual(self._shell(once, environ), once)
                self.assertEqual(sorted(once.split(":")),
                                 sorted(path.split(":")))

    @unittest.skipIf(shutil.which("bash") is None, "bash not installed")
    def test_defaults_to_path(self):
        script = ('source "$0"; ait_spawn_path_normalize; '
                  'printf %s "$AIT_SPAWN_PATH"')
        result = subprocess.run(
            [self.BASH, "-c", script, str(LIB_DIR / "spawn_path.sh")],
            capture_output=True, text=True, timeout=10,
            env={"HOME": _H,
                 "PATH": f"{os.path.dirname(self.BASH)}:{_LOCAL}:{_SHIMS}"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout,
                         f"{os.path.dirname(self.BASH)}:{_SHIMS}:{_LOCAL}")


class TestResolveSpawnExe(unittest.TestCase):
    """Reordering PATH for the pane must never change which launcher runs.

    Fixture on a real filesystem: a working ``tmux`` in ``~/.local/bin`` (the
    one dir normalization moves) and a decoy in mise's shims dir, with the
    caller's PATH resolving the working one first.
    """

    BASH = shutil.which("bash")

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="ait_spawnexe_")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.home = os.path.join(self.root, "h")
        self.shims = os.path.join(self.home, ".local/share/mise/shims")
        self.sys = os.path.join(self.home, ".local/bin")
        self.only = os.path.join(self.root, "only")
        for d in (self.shims, self.sys, self.only):
            os.makedirs(d)
        for d, name in ((self.sys, "tmux"), (self.shims, "tmux"),
                        (self.only, "solo")):
            p = os.path.join(d, name)
            with open(p, "w") as f:
                f.write("#!/bin/sh\nexit 0\n")
            os.chmod(p, 0o755)
        self.environ = {"HOME": self.home}
        self.orig = f"{self.sys}:{self.shims}:/usr/bin"

    def _cases(self):
        spawn = tmux_exec.normalize_spawn_path(self.orig, self.environ)
        return [
            # (label, name, original_path, spawn_path, expected)
            ("decoy ahead after reorder -> caller's absolute path",
             "tmux", self.orig, spawn, f"{self.sys}/tmux"),
            ("same file either way -> bare name",
             "solo", f"{self.only}:{self.shims}", f"{self.shims}:{self.only}",
             "solo"),
            ("unchanged PATH -> bare name", "tmux", self.orig, self.orig, "tmux"),
            ("caller resolves nothing -> bare name (fails as before)",
             "nothere", self.orig, spawn, "nothere"),
            ("empty entry means the current dir",
             "tmux", f":{self.shims}", f"{self.shims}:", "./tmux"),
        ]

    def test_table(self):
        self.assertEqual(tmux_exec.normalize_spawn_path(self.orig, self.environ),
                         f"{self.shims}:{self.sys}:/usr/bin")
        cwd = os.getcwd()
        os.chdir(self.sys)  # for the empty-entry case
        self.addCleanup(os.chdir, cwd)
        for label, name, orig, spawn, expected in self._cases():
            with self.subTest(label):
                self.assertEqual(
                    tmux_exec.resolve_spawn_exe(name, orig, spawn), expected)

    @unittest.skipIf(shutil.which("bash") is None, "bash not installed")
    def test_shell_parity(self):
        script = ('source "$0"; ait_spawn_exe "$1" "$2" "$3"; '
                  'printf %s "$AIT_SPAWN_EXE"')
        for label, name, orig, spawn, expected in self._cases():
            with self.subTest(label):
                result = subprocess.run(
                    [self.BASH, "-c", script, str(LIB_DIR / "spawn_path.sh"),
                     name, orig, spawn],
                    capture_output=True, text=True, timeout=10, cwd=self.sys,
                    env={"HOME": self.home},
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, expected)

    def _captured_argv(self, method, *args):
        captured = {}

        def fake_run(argv, **kwargs):
            captured["argv"] = argv
            captured["env"] = kwargs.get("env")
            return _FakeRunResult(0, "", "")

        def fake_popen(argv, **kwargs):
            captured["argv"] = argv
            captured["env"] = kwargs.get("env")
            return object()

        env = _spawn_path_env(self.orig, home=self.home)
        try:
            with patch.object(subprocess, "run", side_effect=fake_run), \
                 patch.object(subprocess, "Popen", side_effect=fake_popen):
                getattr(TmuxClient(socket_args=[]), method)(*args)
        finally:
            env.stop()
        return captured

    def test_gateway_runs_the_callers_tmux_under_the_pane_path(self):
        for method, args in (("run", (["new-window"],)),
                             ("run_checked", (["new-window"],)),
                             ("set_clipboard", ("text",)),
                             ("spawn", (["new-window"],))):
            with self.subTest(method):
                got = self._captured_argv(method, *args)
                self.assertEqual(got["argv"][0], f"{self.sys}/tmux")
                self.assertEqual(got["env"]["PATH"],
                                 f"{self.shims}:{self.sys}:/usr/bin")

    def test_new_session_argv_spells_every_launcher(self):
        env = _spawn_path_env(self.orig, home=self.home)
        try:
            with patch.object(TmuxClient, "_server_running", return_value=False), \
                 patch.object(tmux_exec, "_systemd_user_available",
                              return_value=False), \
                 patch.object(tmux_exec.shutil, "which",
                              side_effect=lambda n: f"/usr/bin/{n}"):
                argv = TmuxClient(socket_args=[]).new_session_argv(
                    "s", "w", "cmd", cwd="/")
        finally:
            env.stop()
        # setsid is not in the fixture, so the caller resolves none -> bare.
        self.assertEqual(argv[0], "setsid")
        self.assertEqual(argv[1], f"{self.sys}/tmux")

    def test_symlink_dotdot_cwd_keeps_the_kernels_meaning(self):
        # parent/link -> elsewhere/nested, so chdir("link/..") enters
        # `elsewhere`, while a lexical abspath/normpath would collapse it to
        # `parent`. The working tmux lives in elsewhere/bin; parent has no bin.
        parent = os.path.join(self.root, "parent")
        elsewhere = os.path.join(self.root, "elsewhere")
        os.makedirs(parent)
        os.makedirs(os.path.join(elsewhere, "nested"))
        os.makedirs(os.path.join(elsewhere, "bin"))
        os.symlink(os.path.join(elsewhere, "nested"), os.path.join(parent, "link"))
        working = os.path.join(elsewhere, "bin", "tmux")
        with open(working, "w") as f:
            f.write("#!/bin/sh\nexit 0\n")
        os.chmod(working, 0o755)
        with open(os.path.join(self.shims, "tmux"), "w") as f:
            f.write("#!/bin/sh\nexit 23\n")
        orig = f"bin:{self.shims}:/usr/bin:/bin"
        # Given, not normalized — see test_relative_entry_resolves_from_the_childs_cwd.
        spawn = f"{self.shims}:bin:/usr/bin:/bin"
        # The gateway leg uses a PATH normalization really reorders.
        gw_orig = f"{self.sys}:bin:{self.shims}:/usr/bin:/bin"
        os.remove(os.path.join(self.sys, "tmux"))  # keep `bin` the resolver

        cwd = os.getcwd()
        os.chdir(parent)
        self.addCleanup(os.chdir, cwd)
        rel = os.path.join("link", "..")
        absolute = os.path.join(parent, "link", "..")
        env = _spawn_path_env(gw_orig, home=self.home)
        try:
            for c in (rel, rel.encode(), Path(rel), absolute, absolute.encode()):
                with self.subTest(cwd=c):
                    got = tmux_exec.resolve_spawn_exe("tmux", orig, spawn, cwd=c)
                    self.assertTrue(os.path.isabs(got), got)
                    self.assertEqual(os.path.realpath(got),
                                     os.path.realpath(working))
                    self.assertEqual(
                        subprocess.Popen(["tmux"], cwd=c).wait(), 0)  # control
                    proc = TmuxClient(socket_args=[]).spawn(["x"], cwd=c)
                    self.assertEqual(proc.wait(), 0)
        finally:
            env.stop()

    def test_relative_entry_resolves_from_the_childs_cwd(self):
        # subprocess searches PATH in the child AFTER chdir(cwd): a relative
        # `bin` entry names <cwd>/bin. Our parent dir has no bin/, the child's
        # holds the working tmux, and mise's shims hold a decoy that exits 23.
        # child is a SUBDIRECTORY of parent, so its relative spelling is plain
        # "child": a relative pin "child/bin/tmux" would then be re-resolved as
        # child/child/bin/tmux after the chdir. (A sibling spelled "../child"
        # would hide the bug: that pin happens to resolve again from inside.)
        parent = os.path.join(self.root, "parent")
        child = os.path.join(parent, "child")
        os.makedirs(os.path.join(child, "bin"))
        working = os.path.join(child, "bin", "tmux")
        with open(working, "w") as f:
            f.write("#!/bin/sh\nexit 0\n")
        os.chmod(working, 0o755)
        with open(os.path.join(self.shims, "tmux"), "w") as f:
            f.write("#!/bin/sh\nexit 23\n")
        # The spawn PATH is given, not normalized: normalization only ever
        # moves the absolute ~/.local/bin backwards, so it never puts a decoy
        # ahead of a relative entry. resolve_spawn_exe's contract still covers
        # any spawn PATH it is handed.
        orig = f"bin:{self.shims}:/usr/bin:/bin"
        spawn = f"{self.shims}:bin:/usr/bin:/bin"

        cwd = os.getcwd()
        os.chdir(parent)
        self.addCleanup(os.chdir, cwd)
        real_working = os.path.realpath(working)
        # A RELATIVE cwd (relative to ours, as Popen reads it) must pin an
        # ABSOLUTE path: the child resolves a relative pin from inside cwd.
        rel_child = os.path.relpath(child, parent)
        for c in (child, rel_child):
            with self.subTest(resolve_cwd=c):
                got = tmux_exec.resolve_spawn_exe("tmux", orig, spawn, cwd=c)
                self.assertTrue(os.path.isabs(got), got)
                self.assertEqual(os.path.realpath(got), real_working)
        # Without the child's cwd the lookup happens here, where bin/ is absent.
        self.assertEqual(tmux_exec.resolve_spawn_exe("tmux", orig, spawn), "tmux")

        # End to end, real processes: the caller's own Popen(cwd=…) runs the
        # working tmux, and so must the gateway's spawn — for absolute and
        # relative cwd, as str, bytes and PathLike. The gateway's PATH really
        # is reordered here (an empty ~/.local/bin moves behind the shims), so
        # the child gets env=PATH while the relative entry still leads.
        os.remove(os.path.join(self.sys, "tmux"))  # keep `bin` the resolver
        orig = f"{self.sys}:bin:{self.shims}:/usr/bin:/bin"
        self.assertEqual(tmux_exec.normalize_spawn_path(orig, self.environ),
                         f"bin:{self.shims}:{self.sys}:/usr/bin:/bin")
        env = _spawn_path_env(orig, home=self.home)
        try:
            for c in (child, child.encode(), Path(child),
                      rel_child, rel_child.encode(), Path(rel_child)):
                with self.subTest(cwd=c):
                    self.assertEqual(
                        subprocess.Popen(["tmux"], cwd=c).wait(), 0)  # control
                    proc = TmuxClient(socket_args=[]).spawn(["x"], cwd=c)
                    self.assertEqual(proc.wait(), 0)
        finally:
            env.stop()


class TestSpawnEnvPlumbing(unittest.TestCase):
    """Every gateway subprocess carries the normalized PATH — and only when it
    differs, so non-mise hosts get no ``env`` kwarg at all."""

    def setUp(self):
        self.client = TmuxClient(socket_args=[])

    def _run_kwargs(self, path, method, *args):
        captured = {}

        def fake_run(argv, **kwargs):
            captured.update(kwargs)
            return _FakeRunResult(0, "", "")

        env = _spawn_path_env(path)
        try:
            with patch.object(subprocess, "run", side_effect=fake_run):
                getattr(self.client, method)(*args)
        finally:
            env.stop()
        return captured

    def test_sync_methods_get_normalized_path(self):
        for method, args in (("run", (["new-window"],)),
                             ("run_checked", (["new-window"],)),
                             ("set_clipboard", ("text",)),
                             ("run_with_input", (["load-buffer", "-"], "text"))):
            with self.subTest(method):
                kwargs = self._run_kwargs(_BAD_PATH, method, *args)
                self.assertEqual(kwargs["env"]["PATH"], _GOOD_PATH)
                self.assertEqual(kwargs["env"]["HOME"], _H)

    def test_sync_methods_without_mise_pass_no_env(self):
        for method, args in (("run", (["new-window"],)),
                             ("run_checked", (["new-window"],)),
                             ("set_clipboard", ("text",)),
                             ("run_with_input", (["load-buffer", "-"], "text"))):
            with self.subTest(method):
                kwargs = self._run_kwargs("/usr/bin:/bin", method, *args)
                self.assertNotIn("env", kwargs)

    def test_run_async_gets_normalized_path(self):
        captured = {}

        async def fake_exec(*argv, **kwargs):
            captured.update(kwargs)
            raise OSError

        env = _spawn_path_env(_BAD_PATH)
        try:
            with patch.object(asyncio, "create_subprocess_exec",
                              side_effect=fake_exec):
                asyncio.run(self.client.run_async(["new-window"]))
        finally:
            env.stop()
        self.assertEqual(captured["env"]["PATH"], _GOOD_PATH)

    def _spawn_kwargs(self, path, **popen_kwargs):
        captured = {}

        def fake_popen(argv, **kwargs):
            captured.update(kwargs)
            return object()

        env = _spawn_path_env(path)
        try:
            with patch.object(subprocess, "Popen", side_effect=fake_popen):
                self.client.spawn(["new-window"], **popen_kwargs)
        finally:
            env.stop()
        return captured

    def test_spawn_inherited_env(self):
        self.assertEqual(self._spawn_kwargs(_BAD_PATH)["env"]["PATH"],
                         _GOOD_PATH)
        self.assertNotIn("env", self._spawn_kwargs("/usr/bin:/bin"))

    def test_spawn_caller_env_is_normalized_not_replaced(self):
        custom = {"HOME": _H, "PATH": _BAD_PATH, "MARK": "1"}
        kwargs = self._spawn_kwargs("/usr/bin:/bin", env=custom)
        self.assertEqual(kwargs["env"]["PATH"], _GOOD_PATH)
        self.assertEqual(kwargs["env"]["MARK"], "1")
        self.assertEqual(custom["PATH"], _BAD_PATH)  # caller's dict untouched

        plain = {"HOME": _H, "PATH": "/usr/bin"}
        self.assertIs(self._spawn_kwargs(_BAD_PATH, env=plain)["env"], plain)

    def test_spawn_env_none_without_path(self):
        self.assertIsNone(TmuxClient.spawn_env({"HOME": _H}))


class TestControlBypassForPaneCreation(unittest.TestCase):
    """A pane spawned via the attached control client gets the server's global
    PATH, so pane-creating verbs must take the subprocess route."""

    def test_new_window_skips_alive_backend(self):
        client = TmuxClient(socket_args=[])
        backend = _FakeBackend(alive=True, sync_result=(0, "ctrl"))
        with patch.object(client, "run", return_value=(0, "%9")) as m:
            rc, out = client.run_via_control(
                backend, ["new-window", "-t", "=s:", "cmd"])
        self.assertEqual((rc, out), (0, "%9"))
        self.assertEqual(backend.sync_calls, [])
        m.assert_called_once()

    def test_chained_split_skips_alive_backend(self):
        client = TmuxClient(socket_args=[])
        backend = _FakeBackend(alive=True, sync_result=(0, "ctrl"))
        with patch.object(client, "run", return_value=(0, "")):
            client.run_via_control(
                backend, ["select-window", "-t", "=s:1", ";", "split-window"])
        self.assertEqual(backend.sync_calls, [])

    def test_query_still_uses_backend(self):
        client = TmuxClient(socket_args=[])
        backend = _FakeBackend(alive=True, sync_result=(0, "ctrl"))
        with patch.object(client, "run") as m:
            client.run_via_control(backend, ["list-panes", "-a"])
        self.assertEqual(backend.sync_calls, [["list-panes", "-a"]])
        m.assert_not_called()

    def test_async_new_window_skips_alive_backend(self):
        async def go():
            client = TmuxClient(socket_args=[])
            backend = _FakeBackend(alive=True, async_result=(0, "ctrl"))

            async def fake_run_async(args, timeout=5.0):
                return (0, "sub")
            with patch.object(client, "run_async", side_effect=fake_run_async):
                out = await client.run_async_via_control(
                    backend, ["split-window", "-h"])
            return out, backend.async_calls
        out, calls = asyncio.run(go())
        self.assertEqual(out, (0, "sub"))
        self.assertEqual(calls, [])


class TestPersistentPrefixSetenv(unittest.TestCase):
    """The systemd-run rung hands the new server the normalized PATH."""

    def _setenv_flags(self, path):
        env = _spawn_path_env(path)
        try:
            # Borrow the ladder fixture without re-running its test methods.
            argv = TestNewSessionArgv._build(self, systemd_available=True)
        finally:
            env.stop()
        head = argv[:argv.index("--")]
        return [a for a in head if a.startswith("--setenv=")]

    def test_mise_path_is_normalized(self):
        self.assertEqual(self._setenv_flags(_BAD_PATH),
                         [f"--setenv=PATH={_GOOD_PATH}"])

    def test_plain_path_is_passed_through(self):
        self.assertEqual(self._setenv_flags("/usr/bin:/bin"),
                         ["--setenv=PATH=/usr/bin:/bin"])

    def test_no_path_no_setenv(self):
        self.assertEqual(self._setenv_flags(None), [])


if __name__ == "__main__":
    unittest.main()
