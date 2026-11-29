"""The monitor status server restart procedure (t2246): ``status_restart.py``.

The procedure stops the server of one socket through its VERIFIED process
(``serve --socket <sock>`` in its args, re-read before the signal), with
SIGTERM, a bounded wait and no SIGKILL. These tests run REAL child processes
(``tests/lib/fake_status_server.py``) so the real ``ps`` identifies them, plus
fake ``ps`` / ``kill`` seams for the cases a real process cannot stage
(ambiguity, zombies, an unavailable ps).

Safety is asserted in the negative direction too: a socket no verifiable
process owns is never signalled, and this test process is never a target.

Run:
  python3 tests/test_monitor_status_restart.py
"""
from __future__ import annotations

import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
MONITOR = REPO_ROOT / ".aitask-scripts" / "monitor"
sys.path.insert(0, str(MONITOR))

import status_paths as spaths  # noqa: E402
import status_restart as srst  # noqa: E402

FAKE = REPO_ROOT / "tests" / "lib" / "fake_status_server.py"
KEY = "0123456789abcdef"


def _short_tmp() -> str:
    for base in ("/tmp", None):
        try:
            return tempfile.mkdtemp(prefix="ait2246_", dir=base)
        except OSError:
            continue
    raise unittest.SkipTest("no writable temp directory")


class Case(unittest.TestCase):

    def setUp(self):
        if shutil.which("ps") is None:
            raise unittest.SkipTest("ps not installed")
        # realpath: the kernel reports a process's cwd physically.
        self.base = Path(os.path.realpath(_short_tmp()))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.procs: list = []
        self.addCleanup(self._reap)

    def _reap(self):
        for proc in self.procs:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)
            proc.stdout.close()

    def spawn(self, sock, mode="graceful", script=FAKE, cwd=None) -> subprocess.Popen:
        proc = subprocess.Popen(
            [sys.executable, str(script), "serve", "--socket", str(sock), "--mode", mode],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            cwd=None if cwd is None else str(cwd))
        self.procs.append(proc)
        self.assertEqual(proc.stdout.readline().strip(), "READY")
        return proc

    def sock(self, name="s.sock") -> Path:
        return self.base / name


def run_cli(*argv) -> tuple[int, str]:
    buf = StringIO()
    with redirect_stdout(buf):
        try:
            rc = srst.main(list(argv))
        except SystemExit as exc:          # argparse errors
            rc = exc.code
    return rc, buf.getvalue()


class RecordingKill:
    def __init__(self, real=False):
        self.calls: list = []
        self.real = real

    def __call__(self, pid, sig):
        self.calls.append((pid, sig))
        if self.real:
            os.kill(pid, sig)

    def signals(self):
        return [c for c in self.calls if c[1] != 0]


class RetireTests(Case):

    def test_graceful_server_is_retired_and_gone(self):
        sock = self.sock()
        proc = self.spawn(sock)
        line = srst.retire_one(sock, wait=5.0)
        self.assertEqual(line, f"RETIRED:{sock}|pid={proc.pid}")
        self.assertEqual(proc.wait(timeout=5), 0)
        self.assertFalse(sock.exists(), "the server did not unlink its socket")

    def test_hung_server_is_reported_not_forced(self):
        sock = self.sock()
        proc = self.spawn(sock, mode="hung")
        start = time.monotonic()
        line = srst.retire_one(sock, wait=0.6)
        self.assertEqual(line, f"RETIRE_FAILED:{sock}|pid={proc.pid}|still_running")
        self.assertLess(time.monotonic() - start, 5.0, "the wait was not bounded")
        self.assertIsNone(proc.poll(), "a hung server must not be force-killed")

    def test_unverified_listener_is_never_signalled(self):
        sock = self.sock()
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(str(sock))
        listener.listen(1)
        self.addCleanup(listener.close)
        kill = RecordingKill()
        line = srst.retire_one(sock, wait=0.5, kill=kill)
        self.assertEqual(line, f"RETIRE_FAILED:{sock}|unverified")
        self.assertEqual(kill.calls, [])
        # With an owner (the upgrade hook) it is not ours to report as a failure.
        self.assertEqual(srst.retire_one(sock, owner=str(FAKE), kill=kill),
                         f"SKIPPED:{sock}|unverified")
        self.assertEqual(kill.calls, [])

    def test_this_process_is_never_a_target(self):
        sock = self.sock()
        me = os.getpid()

        def ps(argv):
            if "-eo" in argv:
                return f"{me} python3 x.py serve --socket {sock}\n"
            return ""
        kill = RecordingKill()
        line = srst.retire_one(sock, ps=ps, kill=kill, connectable=lambda s: False)
        self.assertEqual(line, f"STALE:{sock}")
        self.assertEqual(kill.calls, [])

    def test_ambiguous_pids_signal_nothing(self):
        sock = self.sock()

        def ps(argv):
            return (f"4001 python3 a.py serve --socket {sock} --lock-fd 3\n"
                    f"4002 /bin/ait-monitord serve --socket {sock}\n")
        kill = RecordingKill()
        line = srst.retire_one(sock, ps=ps, kill=kill)
        self.assertEqual(line, f"RETIRE_FAILED:{sock}|ambiguous_pids:4001,4002")
        self.assertEqual(kill.calls, [])

    def test_owner_filter(self):
        sock = self.sock()
        proc = self.spawn(sock)
        other = self.base / "other" / "status_server.py"
        self.assertEqual(srst.retire_one(sock, owner=str(other)),
                         f"SKIPPED:{sock}|other_owner")
        self.assertIsNone(proc.poll(), "a server of another owner was stopped")
        self.assertEqual(srst.retire_one(sock, owner=str(FAKE), wait=5.0),
                         f"RETIRED:{sock}|pid={proc.pid}")

    def test_stale_socket_file(self):
        sock = self.sock()
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.bind(str(sock))
        s.close()                          # bound, never listened: nobody answers
        kill = RecordingKill()
        self.assertEqual(srst.retire_one(sock, kill=kill), f"STALE:{sock}")
        self.assertEqual(kill.calls, [])

    def test_ps_unavailable_is_a_failure_not_an_all_clear(self):
        sock = self.sock()
        kill = RecordingKill()
        line = srst.retire_one(sock, ps=lambda argv: None, kill=kill)
        self.assertEqual(line, f"RETIRE_FAILED:{sock}|ps_unavailable")
        self.assertEqual(kill.calls, [])

    def test_args_changed_before_the_signal_sends_nothing(self):
        sock = self.sock()

        def ps(argv):
            if "-eo" in argv:
                return f"4100 python3 a.py serve --socket {sock}\n"
            return "something else entirely\n"          # recycled before the signal
        kill = RecordingKill()
        self.assertEqual(srst.retire_one(sock, ps=ps, kill=kill), f"STALE:{sock}")
        self.assertEqual(kill.signals(), [])


#: The real-process tests below that rely on an alternate spelling need this
#: platform's process-evidence backend (Linux /proc, macOS sysctl + lsof).
requires_process_evidence = unittest.skipUnless(
    srst.process_evidence(os.getpid()) is not None,
    "no process-evidence backend on this platform: only the exact spelling is verifiable")


class RelativeArgvTests(Case):
    """A server started by the pre-t2387 code with a relative
    `XDG_RUNTIME_DIR` (from the project root, the one case that worked) has a
    RELATIVE `--socket` in its argv, while every caller now passes the
    absolute path. It is still the verified server of that socket, through
    its own working directory (t2387)."""

    def legacy_server(self, name="s.sock", cwd=None) -> tuple[Path, subprocess.Popen]:
        cwd = cwd or self.base
        proc = self.spawn(name, cwd=cwd)              # argv: serve --socket s.sock
        return cwd / name, proc

    @requires_process_evidence
    def test_status_names_the_legacy_server(self):
        sock, proc = self.legacy_server()
        self.assertEqual(srst.describe(sock)["pid"], str(proc.pid))
        self.assertEqual(srst.describe(sock)["script"], str(FAKE))

    @requires_process_evidence
    def test_restart_retires_the_legacy_server(self):
        sock, proc = self.legacy_server()
        self.assertEqual(srst.retire_one(sock, wait=5.0), f"RETIRED:{sock}|pid={proc.pid}")
        self.assertEqual(proc.wait(timeout=5), 0)
        self.assertFalse(sock.exists())

    @requires_process_evidence
    def test_owner_scoped_upgrade_retire_over_the_default_runtime_dir(self):
        # The hook's own path: no --runtime-dir, a relative XDG_RUNTIME_DIR,
        # run from the directory the legacy server was started in.
        (self.base / "run" / "aitasks").mkdir(parents=True)
        rel = f"run/aitasks/monitor-{KEY}-0.40.1.sock"
        proc = self.spawn(rel, cwd=self.base)
        old_cwd = os.getcwd()
        os.chdir(self.base)
        self.addCleanup(os.chdir, old_cwd)
        with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": "run"}):
            rc, out = run_cli("retire", "--all-keys", "--all-versions",
                              "--owner-path", str(FAKE))
        self.assertEqual(rc, 0, out)
        self.assertEqual(out.strip(), f"RETIRED:{self.base / rel}|pid={proc.pid}")
        self.assertEqual(proc.wait(timeout=5), 0)

    def test_same_relative_spelling_from_another_cwd_is_not_the_server(self):
        other = self.base / "other"
        other.mkdir()
        _, proc = self.legacy_server(cwd=other)       # binds other/s.sock
        kill = RecordingKill()
        target = self.base / "s.sock"
        self.assertEqual(srst.retire_one(target, kill=kill), f"STALE:{target}")
        self.assertEqual(kill.calls, [])
        self.assertIsNone(proc.poll())

    # -- faked process table: the exact-argv evidence is injected -----------

    def real_socket_file(self) -> tuple[str, str]:
        """``(<base>/r, <base>/r/s.sock)`` with the file present: an alternate
        spelling matches only on filesystem evidence."""
        r = self.base / "r"
        r.mkdir()
        (r / "s.sock").touch()
        return str(r), str(r / "s.sock")

    ARGV = ("python3", "a.py", "serve", "--socket", "s.sock")
    PS_ROW = "4300 python3 a.py serve --socket s.sock\n"

    def ps(self, argv):
        return self.PS_ROW if "-eo" in argv else self.PS_ROW.split(" ", 1)[1]

    def test_unreadable_cwd_matches_nothing(self):
        r, sock = self.real_socket_file()
        kill = RecordingKill()
        line = srst.retire_one(sock, ps=self.ps, kill=kill, connectable=lambda s: True,
                               inspect=lambda pid: (self.ARGV, None))
        self.assertEqual(line, f"RETIRE_FAILED:{sock}|unverified")
        self.assertEqual(kill.calls, [])

    def test_evidence_lost_before_the_signal_sends_nothing(self):
        r, sock = self.real_socket_file()
        evidence = iter([(self.ARGV, r), None])
        kill = RecordingKill()
        line = srst.retire_one(sock, ps=self.ps, kill=kill, inspect=lambda pid: next(evidence))
        self.assertEqual(line, f"RETIRE_FAILED:{sock}|evidence_unavailable")
        self.assertEqual(kill.signals(), [])

    def test_cwd_lost_before_the_signal_sends_nothing(self):
        # Separate from losing the whole argv: the same relative argv is still
        # readable, only its cwd is not. Never STALE, which the upgrade hook
        # would pass over in silence.
        r, sock = self.real_socket_file()
        evidence = iter([(self.ARGV, r), (self.ARGV, None)])
        kill = RecordingKill()
        line = srst.retire_one(sock, ps=self.ps, kill=kill, inspect=lambda pid: next(evidence))
        self.assertEqual(line, f"RETIRE_FAILED:{sock}|evidence_unavailable")
        self.assertEqual(kill.signals(), [])

    @requires_process_evidence
    def test_cwd_lost_before_the_signal_on_a_live_legacy_server(self):
        proc = self.spawn("s.sock", cwd=self.base)
        sock = self.base / "s.sock"
        real = srst.process_evidence
        seen = []          # reads of OUR server: discovery, then the re-check

        def inspect(pid):
            evidence = real(pid)
            if pid != proc.pid or evidence is None:
                return evidence          # every other process on the host as is
            seen.append(pid)
            return evidence if len(seen) == 1 else (evidence[0], None)
        kill = RecordingKill()
        line = srst.retire_one(sock, kill=kill, inspect=inspect)
        self.assertEqual(line, f"RETIRE_FAILED:{sock}|evidence_unavailable")
        self.assertEqual(kill.signals(), [])
        self.assertIsNone(proc.poll())
        self.assertTrue(srst.socket_connectable(sock), "the server must still be serving")

    def gone(self, sock, evidence, verified):
        return srst.pid_gone(7, sock, ps=lambda argv: None, kill=lambda p, s: None,
                             inspect=lambda pid: evidence, verified=verified)

    def test_a_live_relative_server_is_not_gone(self):
        r, sock = self.real_socket_file()
        # Evidence differs from the verified one (another cwd string for the
        # same directory would too) but still names the socket: alive.
        self.assertFalse(self.gone(sock, (self.ARGV, r), (self.ARGV, r + "/.")))

    def test_a_reused_pid_in_another_cwd_is_gone(self):
        r, sock = self.real_socket_file()
        (self.base / "q").mkdir()
        self.assertTrue(self.gone(sock, (self.ARGV, str(self.base / "q")), (self.ARGV, r)))

    def test_unreadable_evidence_after_the_signal_is_not_gone(self):
        r, sock = self.real_socket_file()
        self.assertFalse(self.gone(sock, None, (self.ARGV, r)))

    def test_a_zombie_with_no_argv_is_gone(self):
        r, sock = self.real_socket_file()
        self.assertTrue(self.gone(sock, ((), r), (self.ARGV, r)))

    def test_the_verified_process_is_not_gone_once_its_socket_is_unlinked(self):
        # A graceful server unlinks its socket before it exits: an alternate
        # spelling then has no file to compare, and only identity is left.
        sock = f"{self.base}/r/s.sock"                         # does not exist
        b = str(self.base / "b")
        argv = ("python3", "a.py", "serve", "--socket", "../r/s.sock")
        self.assertFalse(self.gone(sock, (argv, b), (argv, b)))
        self.assertTrue(self.gone(sock, (argv, b), (("python3", "other.py"), b)),
                        "different evidence: another process")

    def test_a_relative_argument_with_its_cwd_lost_is_not_gone(self):
        # argv still readable, cwd not: the argument cannot be resolved, so
        # the wait stays unknown rather than calling a live server gone.
        r, sock = self.real_socket_file()
        self.assertFalse(self.gone(sock, (self.ARGV, None), (self.ARGV, r)))

    def test_unreadable_argv_falls_back_to_ps_for_positive_absence(self):
        r, sock = self.real_socket_file()

        def gone_with_ps(text):
            return srst.pid_gone(7, sock, ps=lambda argv: text, kill=lambda p, s: None,
                                 inspect=lambda pid: None, verified=(self.ARGV, r))
        self.assertTrue(gone_with_ps("[python3] <defunct>\n"), "a zombie is gone")
        self.assertFalse(gone_with_ps("python3 a.py serve --socket s.sock\n"))
        self.assertFalse(gone_with_ps(None), "ps unreadable too: unknown")

    def test_an_untraversable_spelling_is_not_the_server(self):
        # `<base>/nope/../run/s.sock` collapses on the string to the live
        # socket, but the kernel cannot walk `nope`: no evidence, no match.
        (self.base / "run").mkdir()
        sock = self.base / "run" / "s.sock"
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(str(sock))
        listener.listen(1)
        self.addCleanup(listener.close)
        token = f"{self.base}/nope/../run/s.sock"
        row = f"4400 python3 a.py serve --socket {token}\n"
        inspect = lambda pid: (("python3", "a.py", "serve", "--socket", token), None)  # noqa: E731
        kill = RecordingKill()
        self.assertEqual(srst.retire_one(sock, ps=lambda argv: row, kill=kill, inspect=inspect),
                         f"RETIRE_FAILED:{sock}|unverified")
        self.assertEqual(kill.calls, [])
        self.assertEqual(srst.describe(sock, ps=lambda argv: row, inspect=inspect)["pid"], "-")

    def test_argv_spellings(self):
        # Real files: an alternate spelling matches only on filesystem evidence.
        b = self.base
        for d in ("r", "q", "a/c", "rr"):
            (b / d).mkdir(parents=True)
        for f in ("r/s.sock", "q/s.sock", "a/c/s.sock", "rr/s.sock"):
            (b / f).touch()
        m = srst.argv_match
        r, q = str(b / "r"), str(b / "q")
        serve = lambda arg: ("x", "serve", "--socket", arg, "--lock-fd", "3")  # noqa: E731
        self.assertTrue(m(serve("s.sock"), f"{r}/s.sock", cwd=r))
        self.assertTrue(m(serve("./s.sock"), f"{r}/s.sock", cwd=r))
        self.assertTrue(m(serve("../q/s.sock"), f"{r}/../q/s.sock", cwd=r))
        self.assertTrue(m(serve("../q/s.sock"), f"{q}/s.sock", cwd=r))
        self.assertFalse(m(serve(f"{b}/a/b/../c/s.sock"), f"{b}/a/c/s.sock"),
                         "a/b does not exist: not traversable, never the same")
        (b / "a" / "b").mkdir()
        self.assertTrue(m(serve(f"{b}/a/b/../c/s.sock"), f"{b}/a/c/s.sock"),
                        "an absolute argument needs no cwd")
        self.assertFalse(m(serve("s.sock"), f"{r}/s.sock"), "no cwd: exact only")
        self.assertFalse(m(serve("s.sock"), f"{r}/s.sock", cwd=q))
        self.assertFalse(m(serve("s.sock"), f"{b}/rr/s.sock", cwd=r))
        self.assertFalse(m(("x", "serve", "--lock-fd", "3", "--socket", f"{r}/s.sock"),
                           f"{r}/s.sock"), "`serve --socket` must be adjacent")
        self.assertTrue(m(serve("s.sock"), f"{r}/s.sock", owner="x", cwd=r))
        self.assertFalse(m(serve("s.sock"), f"{r}/s.sock", owner="/y/x", cwd=r))

    # -- real servers, real ps and /proc ------------------------------------

    @requires_process_evidence
    def test_legacy_server_under_a_runtime_dir_with_a_space(self):
        run = self.base / "my run"
        run.mkdir()
        name = f"monitor-{KEY}-0.40.1.sock"
        proc = self.spawn(f"my run/{name}", cwd=self.base)   # argv: --socket "my run/<name>"
        sock = run / name
        self.assertEqual(srst.describe(sock)["pid"], str(proc.pid))
        self.assertEqual(srst.describe(sock)["script"], str(FAKE))
        rc, out = run_cli("retire", "--all-keys", "--all-versions",
                          "--owner-path", str(FAKE), "--runtime-dir", str(run))
        self.assertEqual((rc, out.strip()), (0, f"RETIRED:{sock}|pid={proc.pid}"))
        self.assertEqual(proc.wait(timeout=5), 0)

    @requires_process_evidence
    def test_distinct_sockets_whose_joined_args_overlap(self):
        # `d/s.sock` and `d/s.sock x` are two sockets; ps joins the second's
        # args as `... --socket d/s.sock x`, whose first word is the first.
        (self.base / "d").mkdir()
        one = self.spawn("d/s.sock", cwd=self.base)
        two = self.spawn("d/s.sock x", cwd=self.base)
        self.assertEqual(srst.describe(self.base / "d" / "s.sock")["pid"], str(one.pid))
        self.assertEqual(srst.describe(self.base / "d" / "s.sock x")["pid"], str(two.pid))
        self.assertEqual(srst.retire_one(self.base / "d" / "s.sock", wait=5.0),
                         f"RETIRED:{self.base / 'd' / 's.sock'}|pid={one.pid}")
        self.assertIsNone(two.poll(), "the other socket's server was stopped")

    def _dotdot_server(self) -> tuple[Path, Path, subprocess.Popen]:
        """A server started from <base>/b with `--socket ../run/s.sock`: the
        socket is <base>/run/s.sock, reachable by two spellings."""
        (self.base / "b").mkdir()
        (self.base / "run").mkdir()
        proc = self.spawn("../run/s.sock", cwd=self.base / "b")
        return self.base / "run" / "s.sock", self.base / "b" / ".." / "run" / "s.sock", proc

    @requires_process_evidence
    def test_both_spellings_of_a_dotdot_token_name_the_server(self):
        direct, anchored, proc = self._dotdot_server()
        for sock in (direct, anchored):
            with self.subTest(sock=str(sock)):
                self.assertEqual(srst.describe(sock)["pid"], str(proc.pid))
        self.assertEqual(srst.retire_one(direct, owner=str(FAKE), wait=5.0),
                         f"RETIRED:{direct}|pid={proc.pid}")
        self.assertEqual(proc.wait(timeout=5), 0)

    @requires_process_evidence
    def test_owner_scoped_retire_lists_the_direct_spelling(self):
        (self.base / "b").mkdir()
        run = self.base / "run"
        run.mkdir()
        name = f"monitor-{KEY}-0.40.1.sock"
        proc = self.spawn(f"../run/{name}", cwd=self.base / "b")
        rc, out = run_cli("retire", "--all-keys", "--all-versions",
                          "--owner-path", str(FAKE), "--runtime-dir", str(run))
        self.assertEqual((rc, out.strip()), (0, f"RETIRED:{run / name}|pid={proc.pid}"))
        self.assertEqual(proc.wait(timeout=5), 0)

    def test_without_argv_evidence_only_the_exact_spelling_matches(self):
        # A platform with no /proc: ps's joined args are all there is, and an
        # alternate spelling is never guessed from them (fail closed).
        legacy, proc = self.legacy_server()                  # argv: --socket s.sock
        no_proc = lambda pid: None  # noqa: E731
        self.assertEqual(srst.describe(legacy, inspect=no_proc)["pid"], "-")
        kill = RecordingKill()
        self.assertEqual(srst.retire_one(legacy, inspect=no_proc, kill=kill),
                         f"RETIRE_FAILED:{legacy}|unverified")
        self.assertEqual(kill.calls, [])
        exact = self.sock("exact.sock")
        other = self.spawn(exact)                             # absolute argv
        self.assertEqual(srst.describe(exact, inspect=no_proc)["pid"], str(other.pid))
        self.assertIsNone(proc.poll())

    @requires_process_evidence
    def test_runtime_dir_with_leading_whitespace(self):
        run = self.base / " run"
        run.mkdir()
        proc = self.spawn(" run/s.sock", cwd=self.base)
        self.assertEqual(srst.describe(run / "s.sock")["pid"], str(proc.pid))
        self.assertEqual(srst.retire_one(run / "s.sock", wait=5.0),
                         f"RETIRED:{run / 's.sock'}|pid={proc.pid}")


class EvidenceBackendTests(unittest.TestCase):
    """Both platform paths of `process_evidence`, exercised on any host: the
    macOS buffer parser and backend plumbing with the syscall replaced, and
    the no-backend fallback (fail closed) with a real legacy server."""

    @staticmethod
    def procargs2(argc: int, exe: bytes, args: list, env: list) -> bytes:
        body = exe + b"\0" * 3 + b"".join(a + b"\0" for a in args + env)
        return argc.to_bytes(4, sys.byteorder, signed=True) + body

    def test_procargs2_keeps_every_argument_whole(self):
        raw = self.procargs2(5, b"/usr/bin/python3",
                             [b"python3", b"/t/status_server.py", b"serve", b"--socket",
                              b" my run/s.sock"], [b"HOME=/h", b"PATH=/bin"])
        self.assertEqual(srst.parse_procargs2(raw),
                         ("python3", "/t/status_server.py", "serve", "--socket", " my run/s.sock"))

    def test_procargs2_malformed_is_none(self):
        self.assertIsNone(srst.parse_procargs2(b"\x01"))
        self.assertIsNone(srst.parse_procargs2(self.procargs2(3, b"/x", [b"a"], [])[:-1]))
        self.assertIsNone(srst.parse_procargs2((-1).to_bytes(4, sys.byteorder, signed=True)))

    def test_darwin_backend_plumbing(self):
        argv = ("python3", "a.py", "serve", "--socket", "s.sock")
        calls = []

        def ps(cmd):
            calls.append(cmd)
            return "p42\nfcwd\nn/Users/u/proj\n"
        with mock.patch.object(srst, "_has_proc", return_value=False), \
                mock.patch.object(srst, "_platform", return_value="darwin"), \
                mock.patch.object(srst, "_darwin_argv", return_value=argv):
            self.assertEqual(srst.process_evidence(42, ps=ps), (argv, "/Users/u/proj"))
        self.assertEqual(calls, [["lsof", "-a", "-p", "42", "-d", "cwd", "-Fn"]])
        with mock.patch.object(srst, "_has_proc", return_value=False), \
                mock.patch.object(srst, "_platform", return_value="darwin"), \
                mock.patch.object(srst, "_darwin_argv", return_value=None):
            self.assertIsNone(srst.process_evidence(42, ps=ps))

    def test_no_backend_is_none(self):
        with mock.patch.object(srst, "_has_proc", return_value=False), \
                mock.patch.object(srst, "_platform", return_value="sunos5"):
            self.assertIsNone(srst.process_evidence(os.getpid()))


class NoBackendFallbackTests(Case):
    """A platform with no evidence backend, through the DEFAULT inspector: a
    legacy relative server is not verifiable there (fail closed, never
    signalled), while an exact spelling still is."""

    def setUp(self):
        super().setUp()
        for target, value in (("_has_proc", False), ("_platform", "sunos5")):
            patcher = mock.patch.object(srst, target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_legacy_relative_server_is_unverified_and_untouched(self):
        proc = self.spawn("s.sock", cwd=self.base)
        sock = self.base / "s.sock"
        self.assertEqual(srst.describe(sock)["pid"], "-")
        self.assertEqual(srst.retire_one(sock, owner=str(FAKE)), f"SKIPPED:{sock}|unverified")
        self.assertIsNone(proc.poll())

    def test_exact_spelling_is_still_retired(self):
        sock = self.sock("exact.sock")
        proc = self.spawn(sock)
        self.assertEqual(srst.describe(sock)["pid"], str(proc.pid))
        self.assertEqual(srst.retire_one(sock, owner=str(FAKE), wait=5.0),
                         f"RETIRED:{sock}|pid={proc.pid}")


class _Completed:
    def __init__(self, returncode, stdout=""):
        self.returncode, self.stdout, self.stderr = returncode, stdout, ""


class InspectionFailureTests(unittest.TestCase):
    """A failed `ps` is UNKNOWN, never absence — exercised through the real
    `run_ps`, with only `subprocess.run` replaced."""
    SOCK = "/run/x/monitor-0123456789abcdef-0.40.1.sock"
    ARGS = f"python3 /t/status_server.py serve --socket {SOCK}"

    def fake_run(self, recheck_rc=0, after_signal_rc=2):
        state = {"signalled": False}

        def run(argv, **kw):
            if "-eo" in argv:
                return _Completed(0, f"4200 {self.ARGS}\n")
            if "args=" in argv:
                if state["signalled"]:
                    return _Completed(after_signal_rc, "")     # ps itself failed
                return _Completed(recheck_rc, self.ARGS + "\n" if recheck_rc == 0 else "")
            return _Completed(0, "")
        return run, state

    def test_run_ps_nonzero_exit_is_unknown(self):
        from unittest import mock
        with mock.patch.object(srst.subprocess, "run", return_value=_Completed(2, "")):
            self.assertIsNone(srst.run_ps(["ps", "-o", "args=", "-p", "1"]))
            # the process exists (kill(0) succeeds), so the failed read is not "gone"
            self.assertFalse(srst.pid_gone(4200, self.SOCK, kill=lambda p, s: None))

    def test_failed_inspection_after_the_signal_is_never_reported_retired(self):
        from unittest import mock
        run, state = self.fake_run()
        kill = RecordingKill()

        def recording_kill(pid, sig):
            kill(pid, sig)
            if sig == signal.SIGTERM:
                state["signalled"] = True
        with mock.patch.object(srst.subprocess, "run", side_effect=run):
            # pid 4200 is faked: the real /proc must not describe it.
            line = srst.retire_one(self.SOCK, wait=0.3, kill=recording_kill,
                                   inspect=lambda pid: None)
        self.assertEqual(line, f"RETIRE_FAILED:{self.SOCK}|pid=4200|still_running")


class OwnerRecheckTests(unittest.TestCase):
    """The pre-signal re-read keeps the owner scope: a pid that now belongs to
    another installation's server on the same socket receives nothing."""
    SOCK = "/run/x/monitor-0123456789abcdef-0.40.1.sock"

    def test_changed_owner_before_the_signal_sends_nothing(self):
        mine = "/a/.aitask-scripts/monitor/status_server.py"
        theirs = "/b/.aitask-scripts/monitor/status_server.py"

        def ps(argv):
            if "-eo" in argv:
                return f"4300 python3 {mine} serve --socket {self.SOCK}\n"
            return f"python3 {theirs} serve --socket {self.SOCK}\n"   # exec'd since
        kill = RecordingKill()
        line = srst.retire_one(self.SOCK, owner=mine, ps=ps, kill=kill)
        self.assertEqual(line, f"SKIPPED:{self.SOCK}|other_owner")
        self.assertEqual(kill.signals(), [])


class PidGoneTests(unittest.TestCase):
    SOCK = "/run/x/monitor-k-v.sock"

    def test_zombie_counts_as_gone(self):
        self.assertTrue(srst.pid_gone(
            7, self.SOCK, ps=lambda argv: "[python3] <defunct>\n", kill=lambda p, s: None))

    def test_still_matching_is_not_gone(self):
        self.assertFalse(srst.pid_gone(
            7, self.SOCK, ps=lambda argv: f"python3 a.py serve --socket {self.SOCK}\n",
            kill=lambda p, s: None))

    def test_unreadable_ps_is_not_gone(self):
        self.assertFalse(srst.pid_gone(7, self.SOCK, ps=lambda argv: None,
                                       kill=lambda p, s: None))

    def test_no_such_process_is_gone(self):
        def kill(pid, sig):
            raise ProcessLookupError
        self.assertTrue(srst.pid_gone(7, self.SOCK, ps=lambda argv: None, kill=kill))


class ArgsMatchTests(unittest.TestCase):
    S = "/run/aitasks/monitor-0123456789abcdef-0.40.1.sock"

    def test_whole_tokens(self):
        m = srst.args_match
        self.assertTrue(m(f"python3 /t/status_server.py serve --socket {self.S} --lock-fd 4", self.S))
        self.assertTrue(m(f"/bin/ait-monitord serve --socket {self.S}", self.S))
        self.assertFalse(m(f"python3 x serve --socket {self.S}0", self.S))
        self.assertFalse(m(f"python3 xserve --socket {self.S}", self.S))
        self.assertFalse(m(f"python3 x serve --lock-fd 4 --socket {self.S}", self.S),
                         "the contract is `serve --socket <sock>` adjacent")
        self.assertFalse(m(f"grep serve-socket {self.S}", self.S))

    def test_owner_is_the_token_before_serve(self):
        m = srst.args_match
        args = f"python3 /t/.aitask-scripts/monitor/status_server.py serve --socket {self.S}"
        self.assertTrue(m(args, self.S, owner="/t/.aitask-scripts/monitor/status_server.py"))
        self.assertFalse(m(args, self.S, owner="/.aitask-scripts/monitor/status_server.py"))
        self.assertFalse(m(args, self.S, owner="/u/.aitask-scripts/monitor/status_server.py"))
        self.assertTrue(m(f"/e/ait-monitord serve --socket {self.S}", self.S,
                          owner="/e/ait-monitord"))


class ListSocketsTests(unittest.TestCase):

    def test_version_and_key_are_exact(self):
        d = Path(_short_tmp())
        self.addCleanup(shutil.rmtree, d, True)
        other = "fedcba9876543210"
        hashed = spaths.version_slug("weird version!")
        for name in (f"monitor-{KEY}-0.40.1.sock", f"monitor-{KEY}-0.40.10.sock",
                     f"monitor-{other}-0.40.1.sock", f"monitor-{KEY}-{hashed}.sock",
                     f"monitor-{KEY}-0.40.1.lock", "monitor-short-0.40.1.sock", "junk"):
            (d / name).touch()
        names = lambda **kw: [e.path.name for e in spaths.list_server_sockets(d, **kw)]  # noqa: E731
        self.assertEqual(names(version="0.40.1"),
                         [f"monitor-{KEY}-0.40.1.sock", f"monitor-{other}-0.40.1.sock"])
        self.assertEqual(names(key=KEY, version="0.40.1"), [f"monitor-{KEY}-0.40.1.sock"])
        self.assertEqual(names(key=KEY, version="weird version!"), [f"monitor-{KEY}-{hashed}.sock"])
        self.assertEqual(len(names()), 4)
        self.assertEqual(spaths.list_server_sockets(d / "missing"), [])


class CliTests(Case):

    def run_cli(self, *argv) -> tuple[int, str]:
        return run_cli(*argv)

    def test_scope_flags_are_mandatory(self):
        self.assertEqual(self.run_cli("retire", "--owner-path", str(FAKE))[0], 2)
        self.assertEqual(self.run_cli("retire", "--all-keys", "--owner-path", str(FAKE))[0], 2)
        self.assertEqual(self.run_cli("retire", "--all-keys", "--all-versions")[0], 2,
                         "--owner-path is required")

    def test_wait_must_be_finite(self):
        for bad in ("inf", "nan", "0", "-1"):
            self.assertEqual(self.run_cli("retire", "--all-keys", "--all-versions",
                                          "--owner-path", str(FAKE), "--wait", bad)[0], 2, bad)
        with self.assertRaises(ValueError):
            srst.retire_one(self.sock(), wait=float("inf"))

    def test_owner_scoped_retire_over_a_runtime_dir(self):
        run = self.base / "run"
        run.mkdir()
        mine = self.spawn(run / f"monitor-{KEY}-0.40.1.sock")
        theirs_script = self.base / "theirs" / "status_server.py"
        theirs_script.parent.mkdir()
        shutil.copy(FAKE, theirs_script)
        theirs = self.spawn(run / f"monitor-fedcba9876543210-0.40.1.sock", script=theirs_script)
        rc, out = self.run_cli("retire", "--all-keys", "--all-versions",
                               "--owner-path", str(FAKE), "--runtime-dir", str(run))
        self.assertEqual(rc, 0, out)
        self.assertIn(f"RETIRED:{run}/monitor-{KEY}-0.40.1.sock|pid={mine.pid}", out)
        self.assertIn("|other_owner", out)
        self.assertEqual(mine.wait(timeout=5), 0)
        self.assertIsNone(theirs.poll(), "a server started from another tree was stopped")

    def test_empty_runtime_dir(self):
        rc, out = self.run_cli("retire", "--all-keys", "--all-versions",
                               "--owner-path", str(FAKE), "--runtime-dir", str(self.base))
        self.assertEqual((rc, out.strip()), (0, "NO_SERVER"))


if __name__ == "__main__":
    unittest.main()
