"""status_restart - stop a monitor status server through its VERIFIED process (stdlib only).

The restart procedure shared by ``status_server.py restart`` (the operator verb
behind ``ait monitor --restart-server``) and the ``ait upgrade`` hook
(``aitask_setup.sh:report_monitor_server_restart``). Specification:
``aidocs/framework/monitor_status_protocol.md`` ("Restart").

It is a PROCESS contract, not Python internals, so it applies to whichever
implementation serves the socket (the Python server today, ``ait-monitord``
later). A server process must:

- run with ``serve --socket <sock>`` adjacent in its argv. Where the
  process's exact argv can be read (:func:`process_evidence`: ``/proc`` on
  Linux, ``sysctl(KERN_PROCARGS2)`` on macOS, both keeping every argument
  whole), that argv is the evidence: the socket argument matches when it is
  ``<sock>`` exactly or reaches the same file (both paths ``stat`` to one
  device and inode). A relative argument (a server started with a relative
  ``XDG_RUNTIME_DIR`` or ``HOME``) is resolved against the process's own
  working directory, and matches nothing when that cannot be read. Where the
  argv cannot be read, only the exact spelling in ``ps``'s joined args
  matches;
- exit gracefully on SIGTERM (close its connections and control client, unlink
  its own socket); exit releases its flock.

For one socket the procedure is:

1. find the ONE process whose args contain ``serve --socket <sock>`` (``ps``);
   none and nothing accepts on the socket → ``STALE``; none but something
   accepts → ``RETIRE_FAILED|unverified``; several → ``RETIRE_FAILED|ambiguous_pids``;
2. with ``owner``, skip unless the args name that script/binary right before
   ``serve`` (``SKIPPED``);
3. re-read that pid's args, then send SIGTERM;
4. wait (default 5 s) until the pid is gone — no such process, or its args no
   longer match (a zombie, a recycled pid);
5. report ``RETIRED:<sock>|pid=<p>`` or ``RETIRE_FAILED:<sock>|pid=<p>|still_running``.

Evidence is always the process. Socket silence and the lock are never used: a
reconnecting client may legitimately take the lock for a fresh server while this
runs. There is deliberately no SIGKILL escalation: a server that ignores SIGTERM
is reported and recovered by hand.

Stdlib only (with ``status_paths``): the upgrade hook may run it before the
framework venv can import ``status_server``.

CLI (the upgrade hook's entry point; every scope flag is mandatory, so this
entry point never performs an unscoped retire)::

    python3 .aitask-scripts/monitor/status_restart.py retire --all-keys --all-versions --owner-path P [--runtime-dir D] [--wait S]
"""
from __future__ import annotations

import argparse
import math
import os
import signal
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

try:  # imported as part of the `monitor` package
    from .status_paths import list_server_sockets, runtime_dir
except ImportError:  # run as a script, or imported top-level
    from status_paths import list_server_sockets, runtime_dir  # noqa: E402

#: Seconds a ``ps`` call may take.
PS_TIMEOUT = 5.0
#: Seconds to wait for a signalled server to be gone.
DEFAULT_WAIT = 5.0
#: Seconds a connect attempt may take when classifying an unmatched socket.
CONNECT_TIMEOUT = 1.0
_POLL = 0.1


@dataclass(frozen=True)
class Proc:
    pid: int
    args: str
    #: The exact argv and working directory read from the process itself
    #: (:func:`process_evidence`), when it was matched through them; ``None``
    #: when it was matched on ``ps``'s joined args.
    argv: tuple[str, ...] | None = None
    cwd: str | None = None


def process_evidence(pid: int, *, ps=None):
    """``(argv, cwd)`` of ``pid`` read from the process itself, or ``None``
    when its argv cannot be read (no backend on this platform, not
    permitted, gone).

    ``argv`` keeps every argument whole, unlike ``ps``'s space-joined args;
    it is empty for a process with no argv, such as a zombie on Linux. ``cwd``
    is ``None`` when it cannot be read. Backends:

    - Linux: ``/proc/<pid>/cmdline`` (NUL-separated) and ``/proc/<pid>/cwd``;
    - macOS: ``sysctl(KERN_PROCARGS2)`` (argc, then NUL-separated argv) and
      ``lsof -Fn``'s machine-readable ``cwd`` line.
    """
    if _has_proc():
        return _proc_evidence(pid)
    if _platform() == "darwin":
        argv = _darwin_argv(pid)
        if argv is None:
            return None
        return argv, _lsof_cwd(pid, ps or run_ps)
    return None


def _has_proc() -> bool:
    return os.path.isdir("/proc/self")


def _platform() -> str:
    return sys.platform


def _proc_evidence(pid: int):
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except (OSError, ValueError):
        return None
    parts = raw.split(b"\0")
    if parts and parts[-1] == b"":
        parts = parts[:-1]
    try:
        cwd = os.readlink(f"/proc/{pid}/cwd")
    except OSError:
        cwd = None
    return tuple(os.fsdecode(a) for a in parts), cwd


def parse_procargs2(raw: bytes):
    """argv from a ``KERN_PROCARGS2`` buffer, or ``None`` when it is
    malformed: a native ``int`` argc, the executable path, NUL padding, then
    argc NUL-terminated arguments (the environment follows)."""
    if len(raw) < 4:
        return None
    argc = int.from_bytes(raw[:4], sys.byteorder, signed=True)
    rest = raw[4:]
    i = rest.find(b"\0")
    if argc < 0 or i < 0:
        return None
    while i < len(rest) and rest[i] == 0:
        i += 1
    argv = []
    for _ in range(argc):
        j = rest.find(b"\0", i)
        if j < 0:
            return None
        argv.append(os.fsdecode(rest[i:j]))
        i = j + 1
    return tuple(argv)


def _darwin_argv(pid: int):
    """The exact argv of ``pid`` through ``sysctl(KERN_PROCARGS2)``, or
    ``None`` (not permitted, gone, a zombie, or no libc)."""
    try:
        import ctypes
        import ctypes.util
        libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.dylib", use_errno=True)
        sysctl = libc.sysctl
        sysctl.argtypes = [ctypes.POINTER(ctypes.c_int), ctypes.c_uint, ctypes.c_void_p,
                           ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p, ctypes.c_size_t]
        sysctl.restype = ctypes.c_int
        CTL_KERN, KERN_ARGMAX, KERN_PROCARGS2 = 1, 8, 49
        argmax = ctypes.c_int(0)
        size = ctypes.c_size_t(ctypes.sizeof(argmax))
        mib = (ctypes.c_int * 2)(CTL_KERN, KERN_ARGMAX)
        if sysctl(mib, 2, ctypes.byref(argmax), ctypes.byref(size), None, 0) != 0 \
                or argmax.value <= 0:
            return None
        buf = ctypes.create_string_buffer(argmax.value)
        size = ctypes.c_size_t(argmax.value)
        mib3 = (ctypes.c_int * 3)(CTL_KERN, KERN_PROCARGS2, int(pid))
        if sysctl(mib3, 3, buf, ctypes.byref(size), None, 0) != 0:
            return None
        return parse_procargs2(buf.raw[:size.value])
    except (OSError, AttributeError, ValueError):
        return None


def _lsof_cwd(pid: int, ps):
    """``pid``'s working directory from ``lsof -a -p <pid> -d cwd -Fn``
    (one ``n<path>`` field line), or ``None``."""
    out = ps(["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"])
    for line in (out or "").splitlines():
        if line.startswith("n/"):
            return line[1:]
    return None


def _no_evidence(pid: int):
    return None


def _inspector(inspect, ps):
    """The evidence source: the caller's, else the real one — unless the
    caller fakes the process table (``ps``), whose pids the real process
    evidence does not describe."""
    if inspect is not None:
        return inspect
    return process_evidence if ps is run_ps else _no_evidence


def run_ps(argv) -> str | None:
    """``ps`` stdout on a zero exit, else ``None`` (unknown).

    A nonzero exit is never read as "no such process": ``ps -p`` exits nonzero
    both for a missing pid and for its own failure, and only ``kill(pid, 0)``
    (``ProcessLookupError``) tells the two apart. Absence is proven there."""
    try:
        out = subprocess.run(argv, capture_output=True, text=True, errors="replace",
                             timeout=PS_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout if out.returncode == 0 else None


def server_processes(ps=run_ps) -> list[Proc] | None:
    """Every process with its full args (``ps -ww``: never truncated), or
    ``None`` when ``ps`` is unavailable."""
    out = ps(["ps", "-ww", "-eo", "pid=,args="])
    if out is None:
        return None
    procs = []
    for line in out.splitlines():
        head, _, args = line.strip().partition(" ")
        if head.isdigit():
            procs.append(Proc(int(head), args.strip()))
    return procs


def process_args(pid: int, ps=run_ps) -> str | None:
    """The current args of ``pid``, or ``None`` when ``ps`` could not tell
    (failed, or the pid is gone — the caller proves absence with ``kill``)."""
    out = ps(["ps", "-ww", "-o", "args=", "-p", str(pid)])
    if out is None:
        return None
    lines = out.strip().splitlines()
    return lines[0].strip() if lines else ""


def _ends_token(args: str, end: int) -> bool:
    return end == len(args) or args[end].isspace()


def args_match(args: str, sock, owner=None) -> bool:
    """``args`` (``ps``'s space-joined args) belong to the server of ``sock``:
    they contain ``serve --socket <sock>`` ending a token. With ``owner``, the
    token right before ``serve`` must be exactly that script or binary path.
    The fallback when the exact argv cannot be read (:func:`argv_match`)."""
    needle = f"serve --socket {sock}"
    start = 0
    while True:
        i = args.find(needle, start)
        if i < 0:
            return False
        start = i + 1
        if (i > 0 and not args[i - 1].isspace()) or not _ends_token(args, i + len(needle)):
            continue
        if owner is None:
            return True
        prefix = args[:i].rstrip()
        if prefix == str(owner) or prefix.endswith(f" {owner}"):
            return True


def _same_file(a: str, b: str) -> bool:
    """Positive filesystem evidence that ``a`` and ``b`` reach the same file:
    both ``stat`` (the kernel's own traversal — symlinks followed, every
    directory on the way must exist) to one device and inode. A path that
    cannot be traversed is never "the same"."""
    try:
        sa, sb = os.stat(a), os.stat(b)
    except (OSError, ValueError):
        return False
    return (sa.st_dev, sa.st_ino) == (sb.st_dev, sb.st_ino)


def argv_index(argv, sock, owner=None, cwd: str | None = None) -> int:
    """The index of ``serve`` in ``argv`` when ``argv`` (exact, as the process
    holds it) belongs to the server of ``sock``, else -1.

    ``serve --socket <arg>`` adjacent, where ``<arg>`` is ``sock`` exactly or
    reaches the same file (:func:`_same_file`). A relative ``<arg>`` is
    resolved against ``cwd``, the process's own working directory, and
    matches nothing without it. With ``owner``, the argument right before
    ``serve`` must be exactly that script or binary path."""
    sock = str(sock)
    for i in range(len(argv) - 2):
        if argv[i] != "serve" or argv[i + 1] != "--socket":
            continue
        if owner is not None and (i == 0 or argv[i - 1] != str(owner)):
            continue
        arg = argv[i + 2]
        if arg == sock:
            return i
        if os.path.isabs(arg):
            target = arg
        elif cwd:
            target = os.path.join(cwd, arg)
        else:
            continue
        if _same_file(target, sock):
            return i
    return -1


def argv_match(argv, sock, owner=None, cwd: str | None = None) -> bool:
    return argv_index(argv, sock, owner, cwd) >= 0


def _has_relative_socket_arg(argv) -> bool:
    return any(argv[i] == "serve" and argv[i + 1] == "--socket"
               and not os.path.isabs(argv[i + 2]) for i in range(len(argv) - 2))


def socket_connectable(sock, timeout: float = CONNECT_TIMEOUT) -> bool:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(str(sock))
    except OSError:
        return False
    finally:
        s.close()
    return True


def pid_gone(pid: int, sock, *, ps=run_ps, kill=os.kill, inspect=None,
             verified=None) -> bool:
    """True only on positive evidence: no such process, or a process that no
    longer matches ``sock`` (a zombie has no argv, ``[name] <defunct>`` in
    ``ps``; a recycled pid runs something else). An unreadable ``ps`` or argv
    is never "gone".

    ``verified`` is the ``(argv, cwd)`` evidence the process was identified
    by before the signal, or ``None`` when it was identified on ``ps``'s
    joined args. Evidence identical to it is the same process still alive:
    that holds even once a graceful server has unlinked its socket, when an
    alternate spelling has no file left to compare. Partial evidence stays
    unknown: a relative socket argument read without a cwd is not "gone",
    and with no argv at all only ``ps`` showing no ``serve --socket`` is."""
    try:
        kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        pass
    if verified is not None:
        evidence = _inspector(inspect, ps)(pid)
        if evidence is None:
            # argv unreadable while the pid exists. Only ps's view can still
            # prove it is something else now (a zombie, a recycled pid).
            args = process_args(pid, ps)
            return args is not None and "serve --socket" not in args
        if evidence == verified:
            return False      # the very process identified before the signal
        argv, cwd = evidence
        if argv_match(argv, sock, cwd=cwd):
            return False
        if cwd is None and _has_relative_socket_arg(argv):
            return False      # what its relative argument names is unknown
        return True
    args = process_args(pid, ps)
    if args is None:
        return False          # inspection failed while the pid exists: unknown
    return not args_match(args, sock)


def find_server(sock, *, ps=run_ps, inspect=None) -> tuple[str, list[Proc]]:
    """``("ok"|"ps_unavailable", matches)`` — the processes serving ``sock``,
    never this process itself. ``ps`` lists the candidates; each one's exact
    argv (and cwd) decides when it can be read, ``ps``'s joined args only when
    it cannot."""
    inspect = _inspector(inspect, ps)
    procs = server_processes(ps)
    if procs is None:
        return "ps_unavailable", []
    me = os.getpid()
    out = []
    for p in procs:
        if p.pid == me or "serve --socket" not in p.args:
            continue
        evidence = inspect(p.pid)
        if evidence is not None:
            argv, cwd = evidence
            if argv_match(argv, sock, cwd=cwd):
                out.append(Proc(p.pid, p.args, argv, cwd))
        elif args_match(p.args, sock):
            out.append(p)
    return "ok", out


def _owned_by(proc: Proc, sock, owner) -> bool:
    if proc.argv is not None:
        return argv_match(proc.argv, sock, owner=owner, cwd=proc.cwd)
    return args_match(proc.args, sock, owner=owner)


def retire_one(sock, *, owner=None, wait: float = DEFAULT_WAIT, ps=run_ps,
               kill=os.kill, clock=time.monotonic, sleep=time.sleep,
               connectable=socket_connectable, inspect=None) -> str:
    """Stop the server of ``sock`` (see the module docstring). One status line."""
    if not math.isfinite(wait) or wait <= 0:
        raise ValueError(f"wait must be a finite number > 0, got {wait!r}")
    sock = str(sock)
    owner = os.path.realpath(owner) if owner is not None else None
    inspect = _inspector(inspect, ps)
    state, matches = find_server(sock, ps=ps, inspect=inspect)
    if state != "ok":
        return f"RETIRE_FAILED:{sock}|{state}"
    if len(matches) > 1:
        pids = ",".join(str(p.pid) for p in matches)
        return f"RETIRE_FAILED:{sock}|ambiguous_pids:{pids}"
    if not matches:
        if not connectable(sock):
            return f"STALE:{sock}"
        # Something answers that no verifiable server process owns: never signalled.
        return f"SKIPPED:{sock}|unverified" if owner else f"RETIRE_FAILED:{sock}|unverified"
    proc = matches[0]
    if owner is not None and not _owned_by(proc, sock, owner):
        return f"SKIPPED:{sock}|other_owner"
    # Re-verify right before the signal, with the SAME owner scope and the
    # SAME kind of evidence: the listing may be a moment old, and an exec or a
    # recycled pid can now be another installation's server on the same socket.
    verified = None
    if proc.argv is not None:
        evidence = inspect(proc.pid)
        # Partial evidence is no evidence: a relative socket argument read
        # without a cwd cannot be resolved, exactly as in the exit wait.
        partial = (evidence is not None and evidence[1] is None
                   and not argv_match(evidence[0], sock)
                   and _has_relative_socket_arg(evidence[0]))
        if evidence is None or partial:
            try:
                kill(proc.pid, 0)
            except ProcessLookupError:
                return f"STALE:{sock}"
            except PermissionError:
                pass
            return f"RETIRE_FAILED:{sock}|evidence_unavailable"
        current = Proc(proc.pid, proc.args, evidence[0], evidence[1])
        if not argv_match(current.argv, sock, cwd=current.cwd):
            return f"STALE:{sock}"
        if owner is not None and not _owned_by(current, sock, owner):
            return f"SKIPPED:{sock}|other_owner"
        verified = evidence
    else:
        args = process_args(proc.pid, ps)
        if args is None:
            try:
                kill(proc.pid, 0)
            except ProcessLookupError:
                return f"STALE:{sock}"
            except PermissionError:
                pass
            return f"RETIRE_FAILED:{sock}|ps_unavailable"
        if not args_match(args, sock):
            return f"STALE:{sock}"
        if owner is not None and not args_match(args, sock, owner=owner):
            return f"SKIPPED:{sock}|other_owner"
    try:
        kill(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return f"STALE:{sock}"
    except PermissionError:
        return f"RETIRE_FAILED:{sock}|pid={proc.pid}|not_permitted"
    end = clock() + wait
    while True:
        if pid_gone(proc.pid, sock, ps=ps, kill=kill, inspect=inspect, verified=verified):
            return f"RETIRED:{sock}|pid={proc.pid}"
        if clock() >= end:
            return f"RETIRE_FAILED:{sock}|pid={proc.pid}|still_running"
        sleep(_POLL)


def describe(sock, *, ps=run_ps, inspect=None) -> dict:
    """``{pid, started, script}`` for the ``status`` verb; ``-`` where unknown."""
    state, matches = find_server(sock, ps=ps, inspect=inspect)
    info = {"pid": "-", "started": "-", "script": "-"}
    if state != "ok" or len(matches) != 1:
        if len(matches) > 1:
            info["pid"] = ",".join(str(p.pid) for p in matches)
        return info
    proc = matches[0]
    info["pid"] = str(proc.pid)
    if proc.argv is not None:
        i = argv_index(proc.argv, sock, cwd=proc.cwd)
        if i > 0:
            info["script"] = proc.argv[i - 1]
    else:
        before = proc.args[:proc.args.find(f"serve --socket {sock}")].split()
        if before:
            info["script"] = before[-1]
    out = ps(["ps", "-o", "lstart=", "-p", str(proc.pid)])
    if out and out.strip():
        info["started"] = " ".join(out.split())
    return info


def failed(lines) -> bool:
    return any(line.startswith("RETIRE_FAILED:") for line in lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _positive(text: str) -> float:
    value = float(text)
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError(f"must be a finite number > 0, got {text!r}")
    return value


def _cmd_retire(args) -> int:
    if not (args.all_keys and args.all_versions):
        print("retire: --all-keys and --all-versions are both required "
              "(this entry point is owner-scoped only)", file=sys.stderr)
        return 2
    directory = Path(args.runtime_dir) if args.runtime_dir else runtime_dir()
    sockets = list_server_sockets(directory)
    if not sockets:
        print("NO_SERVER", flush=True)
        return 0
    lines = []
    for entry in sockets:
        line = retire_one(entry.path, owner=args.owner_path, wait=args.wait)
        lines.append(line)
        print(line, flush=True)
    return 1 if failed(lines) else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="status_restart.py",
                                description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("retire", help="SIGTERM the verified servers started from one path")
    r.add_argument("--all-keys", action="store_true",
                   help="consider every tmux server's sockets (required)")
    r.add_argument("--all-versions", action="store_true",
                   help="consider every VERSION's sockets (required)")
    r.add_argument("--owner-path", required=True,
                   help="only servers whose argv names this script/binary before 'serve'")
    r.add_argument("--runtime-dir", default=None)
    r.add_argument("--wait", type=_positive, default=DEFAULT_WAIT)
    r.set_defaults(func=_cmd_retire)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
