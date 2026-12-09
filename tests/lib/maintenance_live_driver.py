"""Driver of tests/test_monitor_maintenance_live.sh (t2443). Not a test module.

Boots the REAL `ait monitor` / `ait minimonitor` entry points and the real
status server on throwaway tmux servers, with scratch HOME and stores and stub
helper scripts that log START/END, and checks who runs the maintenance pass
and when.

Arms (select with ARMS="A D", default all):

  A  a lone minimonitor in fallback runs everything (runner=client)
  B  several monitors, one server: the server runs it once (runner=server)
  C  control, claims off: the same monitors in fallback overlap and duplicate
  D  takeover and handback with a pass in flight
  E  the pass is killed with its runner; its helper ends at its own deadline
  F  two tmux servers on one sessions store

Isolation: every arm has its own tmux server on a private `-L` socket under a
short private TMUX_TMPDIR; only that socket gets `kill-server`, and only pids
this run recorded (stub log, server probe) whose command line names the
scratch directory are signalled.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TESTS = Path(__file__).resolve().parent.parent
REPO = TESTS.parent
SCRIPTS = REPO / ".aitask-scripts"
sys.path[:0] = [str(SCRIPTS), str(SCRIPTS / "lib")]

import maintenance_pass as mp  # noqa: E402
from monitor import status_paths  # noqa: E402

PY = sys.executable
TIMING = "margin=2,slack=1,floor=1,refresh_overhead=1,refresh_floor=1,step_gap=0.5"
GRACE = 3.0
APP_TICK = 3.0          # the apps' refresh interval (this repo's project config)
SERVER_TICK = 1.0       # status_server: watchdog_interval * 2
ORDER = ["sessions_purge", "reconcile", "harvest"]

STUB = r"""#!/usr/bin/env bash
name="$(basename "$0")"; name="${name#aitask_}"; name="${name%.sh}"
wrapper=$PPID
pass="$(cut -d' ' -f4 "/proc/$wrapper/stat" 2>/dev/null)"
parent="$(cut -d' ' -f4 "/proc/$pass/stat" 2>/dev/null)"
cmd="$(tr '\0' ' ' < "/proc/$pass/cmdline" 2>/dev/null)"
runner="$(sed -n 's/.*--runner \([a-z]*\).*/\1/p' <<<"$cmd")"
key="$(sed -n 's/.*--tmux-key \([0-9a-f][0-9a-f]*\).*/\1/p' <<<"$cmd")"
target="-"
case "$name ${1:-}" in
    "agent_marks purge") step=marks_purge ;;
    "agent_sessions purge") step=sessions_purge ;;
    "frozen reconcile") step=reconcile ;;
    "sitrep_harvest all") step=harvest ;;
    "sitrep_harvest crashed") step=crashed; target="$3" ;;
    "sitrep_refresh --root") step=refresh; target="$2" ;;
    *) step="unknown:$name" ;;
esac
printf 'START\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$(date +%s.%N)" "$step" "$target" \
    "$$" "${pass:-0}" "${parent:-0}" "${runner:-?}" "${key:-?}" >> "$STUB_LOG"
while [[ -e "$STUB_DIR/hold.$step" ]]; do sleep 0.05; done
sleep "${STUB_SLEEP:-0.2}"
printf 'END\t%s\t%s\t%s\t%s\n' "$(date +%s.%N)" "$step" "$target" "$$" >> "$STUB_LOG"
"""

NAMES = ("aitask_agent_marks.sh", "aitask_agent_sessions.sh", "aitask_frozen.sh",
         "aitask_sitrep_harvest.sh", "aitask_sitrep_refresh.sh")

RESULTS = {"pass": 0, "fail": 0}


def check(ok: bool, what: str, detail: str = "") -> bool:
    RESULTS["pass" if ok else "fail"] += 1
    print(("PASS: " if ok else "FAIL: ") + what + (f"  [{detail}]" if detail and not ok else ""),
          flush=True)
    return ok


def alive(pid: int) -> bool:
    try:
        with open(f"/proc/{pid}/stat") as fh:
            return fh.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def cmdline(pid: int) -> str:
    try:
        return Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode()
    except OSError:
        return ""


class Span:
    __slots__ = ("step", "target", "pid", "start", "end", "pass_pid", "parent",
                 "runner", "key")

    def __repr__(self):
        end = f"{self.end - self.start:.2f}s" if self.end else "open"
        return f"<{self.step} {os.path.basename(self.target)} {self.runner} @{self.start:.2f} {end}>"


class World:
    """One arm: scratch stores and projects, stub helpers, 1+ tmux servers."""

    def __init__(self, name: str, *, interval: float = 12.0, server: bool = True,
                 claims: bool = True, stub_sleep: float = 0.2):
        self.name = name
        self.interval = interval
        self.base = Path(tempfile.mkdtemp(prefix="aitm_", dir="/tmp"))
        self.socks: list = []
        self.pids: set = set()
        for sub in ("tt", "run", "home", "cfg", "stubs"):
            (self.base / sub).mkdir(mode=0o700)
        for stub in NAMES:
            path = self.base / "stubs" / stub
            path.write_text(STUB)
            path.chmod(0o755)
        self.log = self.base / "stub.log"
        self.log.touch()
        self.hold_server = self.base / "server.hold"
        self.sessions_file = self.base / "cfg" / "agent_sessions.json"
        self.marks_file = self.base / "cfg" / "agent_marks.json"
        env = {k: v for k, v in os.environ.items()
               if k not in ("TMUX", "TMUX_PANE") and not k.startswith("AITASKS_MAINTENANCE")
               and k != "AITASK_MAINTENANCE_LOCK_FDS"}
        env.update({
            "TMUX_TMPDIR": str(self.base / "tt"),
            "XDG_RUNTIME_DIR": str(self.base / "run"),
            "HOME": str(self.base / "home"),
            "AITASKS_AGENT_MARKS_FILE": str(self.marks_file),
            "AITASKS_AGENT_SESSIONS_FILE": str(self.sessions_file),
            "AITASKS_FROZEN_DIR": str(self.base / "cfg" / "frozen"),
            "AITASKS_TEST_MODE": "1",
            "AITASKS_MAINTENANCE_SCRIPTS_DIR": str(self.base / "stubs"),
            "AITASKS_MAINTENANCE_INTERVAL": f"{interval:g}",
            "AITASKS_MAINTENANCE_TIMING": TIMING,
            "AITASKS_MAINTENANCE_STARTUP_GRACE": f"{GRACE:g}",
            "AITASKS_MONITOR_SERVER_HOLD_FILE": str(self.hold_server),
            "STUB_LOG": str(self.log),
            "STUB_DIR": str(self.base),
            "STUB_SLEEP": f"{stub_sleep:g}",
        })
        env.pop("AITASKS_MONITOR_SERVER", None)
        env.pop("AITASKS_MAINTENANCE_CLAIM", None)
        if not server:
            env["AITASKS_MONITOR_SERVER"] = "0"
        if not claims:
            env["AITASKS_MAINTENANCE_CLAIM"] = "0"
        self.env = env
        self.new_tmux()

    # -- tmux ------------------------------------------------------------------

    def new_tmux(self) -> str:
        sock = f"aitm_{os.getpid()}_{self.name}_{len(self.socks)}"
        self.socks.append(sock)
        return sock

    def sock_env(self, sock: str) -> dict:
        return dict(self.env, AITASKS_TMUX_SOCKET=sock)

    def tmux(self, *args, sock=None, check=True) -> str:
        sock = sock or self.socks[0]
        out = subprocess.run(["tmux", "-L", sock, *args], env=self.sock_env(sock),
                             capture_output=True, text=True)
        if check and out.returncode != 0:
            raise RuntimeError(f"tmux {args} failed: {out.stderr}")
        return out.stdout

    def project(self, name: str) -> str:
        root = self.base / name
        (root / "aitasks" / "metadata").mkdir(parents=True)
        (root / "aitasks" / "metadata" / "project_config.yaml").write_text(
            "tmux:\n  monitor:\n    refresh_seconds: 1\n")
        (root / ".aitask-sitrep").mkdir()
        (root / ".aitask-sitrep" / "store.init").write_text("format=1")
        return os.path.realpath(root)

    def agent(self, session: str, root: str, sock=None) -> None:
        self.tmux("new-session", "-d", "-s", session, "-x", "160", "-y", "40",
                  "-n", "agent-t1", "-c", root, "sleep 3600", sock=sock)

    def minimonitor(self, session: str, root: str, sock=None) -> None:
        self.tmux("split-window", "-d", "-h", "-l", "40", "-t", f"={session}:agent-t1",
                  "-c", root,
                  f"{PY} {SCRIPTS}/monitor/minimonitor_app.py --session {session}",
                  sock=sock)

    def monitor(self, session: str, root: str, sock=None) -> None:
        self.tmux("new-window", "-d", "-t", f"={session}:", "-n", "monitor", "-c", root,
                  f"{PY} {SCRIPTS}/monitor/monitor_app.py --session {session}", sock=sock)

    def tmux_key(self, sock=None) -> str:
        path = self.tmux("list-sessions", "-F", "#{socket_path}", sock=sock).split("\n")[0]
        return status_paths.tmux_key(path.strip())

    # -- the status server -------------------------------------------------------

    def welcome(self, sock=None) -> dict | None:
        """The running status server's welcome, or None. Starts nothing."""
        sock = sock or self.socks[0]
        code = ("import json,sys; sys.path[:0]=[sys.argv[1], sys.argv[1]+'/lib']\n"
                "from monitor import status_server as ss\n"
                "t = ss.tmux_socket_path()\n"
                "v = ss.framework_version()\n"
                "w = ss.probe(ss.server_paths(t, v).socket, v) if t else None\n"
                "print(json.dumps(w))")
        out = subprocess.run([PY, "-c", code, str(SCRIPTS)], env=self.sock_env(sock),
                             capture_output=True, text=True, timeout=30)
        try:
            got = json.loads(out.stdout.strip() or "null")
        except ValueError:
            return None
        if got and isinstance(got.get("server"), dict):
            pid = got["server"].get("pid")
            if isinstance(pid, int):
                self.pids.add(pid)
        return got

    def wait_server(self, sock=None, timeout=30.0) -> dict | None:
        end = time.time() + timeout
        while time.time() < end:
            got = self.welcome(sock)
            if got:
                return got
            time.sleep(0.3)
        return None

    # -- the stub log ------------------------------------------------------------

    def spans(self) -> list:
        spans, by_pid = [], {}
        for line in self.log.read_text().splitlines():
            parts = line.split("\t")
            if parts[0] == "START" and len(parts) == 9:
                s = Span()
                s.start, s.step, s.target = float(parts[1]), parts[2], parts[3]
                s.pid, s.pass_pid, s.parent = int(parts[4]), int(parts[5]), int(parts[6])
                s.runner, s.key, s.end = parts[7], parts[8], None
                spans.append(s)
                by_pid[s.pid] = s
                self.pids.update((s.pid, s.pass_pid))
            elif parts[0] == "END" and len(parts) == 5 and int(parts[4]) in by_pid:
                by_pid[int(parts[4])].end = float(parts[1])
        return spans

    def of(self, step: str, **kw) -> list:
        return [s for s in self.spans() if s.step == step
                and all(getattr(s, k) == v for k, v in kw.items())]

    def wait(self, pred, timeout: float, what: str):
        end = time.time() + timeout
        while time.time() < end:
            got = pred()
            if got:
                return got
            time.sleep(0.05)
        check(False, f"{self.name}: timed out waiting for {what}")
        return None

    def record(self, unit: str, key: str) -> dict | None:
        target = mp.store_target(str(self.marks_file if unit == "marks"
                                     else self.sessions_file))
        return mp.read_record(mp.unit_base(unit, target, key))

    def unit_lock_held(self, key: str):
        return mp.lock_held(mp.unit_base("sessions",
                                         mp.store_target(str(self.sessions_file)), key))

    def claim_files(self) -> list:
        found = []
        for top in (self.base,):
            for dirpath, dirnames, _f in os.walk(top):
                if "maintenance-claims" in dirnames:
                    found.append(os.path.join(dirpath, "maintenance-claims"))
        return found

    def status(self, *roots) -> str:
        argv = [PY, str(SCRIPTS / "lib" / "maintenance_pass.py"), "status"]
        for root in roots:
            argv += ["--root", root]
        return subprocess.run(argv, env=self.env, capture_output=True, text=True,
                              cwd=str(self.base)).stdout

    # -- teardown ----------------------------------------------------------------

    def close(self) -> None:
        self.spans()
        for sock in self.socks:
            subprocess.run(["tmux", "-L", sock, "kill-server"], env=self.sock_env(sock),
                           capture_output=True)
        for sig in (signal.SIGTERM, signal.SIGKILL):
            for pid in list(self.pids):
                if pid > 1 and alive(pid) and str(self.base) in cmdline(pid):
                    try:
                        os.kill(pid, sig)
                    except OSError:
                        pass
            time.sleep(0.5)
        shutil.rmtree(self.base, ignore_errors=True)


# -- checks ------------------------------------------------------------------------


def passes(spans: list) -> dict:
    out: dict = {}
    for s in spans:
        out.setdefault(s.pass_pid, []).append(s)
    return out


def check_order(w: World, label: str) -> None:
    """Always: within one pass the order is purge, reconcile, harvest, then for
    each root its crash check and its refresh."""
    bad = []
    n = 0
    for pid, items in passes(w.spans()).items():
        seq = [s for s in items if s.step != "marks_purge"]
        if not seq:
            continue
        n += 1
        steps = [s.step for s in seq]
        head = [x for x in steps if x in ORDER]
        if head != [x for x in ORDER if x in head] or steps[:len(head)] != head:
            bad.append((pid, steps))
            continue
        tail = seq[len(head):]
        for a, b in zip(tail[0::2], tail[1::2]):
            if (a.step, b.step) != ("crashed", "refresh") or a.target != b.target:
                bad.append((pid, steps))
                break
        marks = [s for s in items if s.step == "marks_purge"]
        if marks and seq and marks[0].start > seq[0].start:
            bad.append((pid, "marks after sessions"))
    check(n > 0 and not bad, f"{label}: every pass keeps the step order ({n} passes)",
          str(bad[:2]))


def overlaps(spans: list) -> list:
    """Pairs of spans for the same (step, target) that overlap in time."""
    found = []
    groups: dict = {}
    for s in spans:
        # The purges and the reconcile work per tmux server; the rest per
        # store or per root, whoever reaches it.
        own = s.key if s.step in ("marks_purge", "sessions_purge", "reconcile") else ""
        groups.setdefault((s.step, s.target, own), []).append(s)
    for items in groups.values():
        items.sort(key=lambda s: s.start)
        for a, b in zip(items, items[1:]):
            if a.end is None or b.start < a.end:
                found.append((a, b))
    return found


def check_claimed(w: World, label: str, *, runner, keys: list, rounds: int = 3,
                  roots=(), ignore_open=(), covered_ok: bool = False,
                  per_target_once: bool = True) -> None:
    spans = [s for s in w.spans() if s.pid not in ignore_open]
    bad = overlaps(spans)
    check(not bad, f"{label}: no two spans for the same target overlap", str(bad[:2]))
    for key in keys:
        starts = sorted(s.start for s in spans if s.step == "sessions_purge" and s.key == key)
        check(len(starts) >= rounds, f"{label}: at least {rounds} rounds for unit {key[:6]}",
              f"{len(starts)} starts")
        gaps = [b - a for a, b in zip(starts, starts[1:])]
        tol = (2 * SERVER_TICK + 1.5) if runner == "server" else \
            (2 * APP_TICK + w.interval / 8.0 + 1.5)
        ok = all(w.interval - 0.5 <= g <= w.interval + tol for g in gaps)
        check(bool(gaps) and ok,
              f"{label}: consecutive unit starts are one interval apart "
              f"(-0.5 s, +{tol:g} s)", " ".join(f"{g:.2f}" for g in gaps))
        for unit in ("sessions", "marks"):
            rec = w.record(unit, key) or {}
            skipped = rec.get("skipped") or []
            if covered_ok:
                skipped = [x for x in skipped
                           if not x.startswith(("harvest:covered", "root_covered:",
                                                "root_busy:"))]
            check(rec.get("runner") == runner and skipped == [],
                  f"{label}: the {unit} record names runner={runner} and skipped nothing",
                  json.dumps({k: rec.get(k) for k in ("runner", "skipped", "ok")}))
    if runner is not None:
        wrong = [s for s in spans if s.runner != runner]
        check(not wrong, f"{label}: every helper was started by a {runner} pass",
              str(wrong[:2]))
    if per_target_once and roots:
        # Per round and target: exactly one crash check and one refresh.
        n_rounds = min(len([s for s in spans if s.step == "sessions_purge" and s.key == k])
                       for k in keys)
        for root in roots:
            for step in ("crashed", "refresh"):
                done = [s for s in spans if s.step == step and s.target == root and s.end]
                check(n_rounds - 1 <= len(done) <= n_rounds,
                      f"{label}: {step} for {os.path.basename(root)} once per round",
                      f"{len(done)} in {n_rounds} rounds")


def wait_rounds(w: World, n: int, *, key=None, extra: float = 30.0) -> None:
    def done():
        spans = w.spans()
        starts = [s for s in spans if s.step == "sessions_purge"
                  and (key is None or s.key == key)]
        if len(starts) < n:
            return False
        last = sorted(starts, key=lambda s: s.start)[n - 1].pass_pid
        return not alive(last)
    w.wait(done, GRACE + n * w.interval + extra, f"{n} complete rounds")


def preflight() -> None:
    """The live settings must admit the first step and one whole pair."""
    values = dict(p.split("=") for p in TIMING.split(","))
    for interval in (12.0, 20.0):
        t = mp.Timing(interval, **{k: float(v) for k, v in values.items()})
        end = t.end(0.0)
        first = t.step(mp.NOMINAL["sessions_purge"], end, 0.0, t.pair_reserve)
        ok = first >= t.floor and t.crash(end, 1.0) >= t.floor \
            and t.refresh(end, 2.0) >= t.refresh_floor
        if not check(ok, f"preflight: interval {interval:g} s admits the first step "
                         f"and one pair (first step {first:g} s)"):
            raise SystemExit(2)


# -- arms --------------------------------------------------------------------------


def arm_a() -> None:
    w = World("A", server=False)
    try:
        root = w.project("pa")
        w.agent("sa", root)
        w.minimonitor("sa", root)
        key = w.tmux_key()
        wait_rounds(w, 3)
        check_order(w, "A")
        check_claimed(w, "A (lone minimonitor, fallback)", runner="client", keys=[key],
                      roots=[root])
        check(w.welcome() is None, "A: no status server was started")
        steps = {s.step for s in w.spans()}
        check(steps == {"marks_purge", "sessions_purge", "reconcile", "harvest",
                        "crashed", "refresh"}, "A: every step ran", str(sorted(steps)))
    finally:
        w.close()


def _several(w: World) -> tuple:
    ra, rb = w.project("pa"), w.project("pb")
    for session, root in (("s1", ra), ("s2", ra), ("s3", rb)):
        w.agent(session, root)
        w.minimonitor(session, root)
    w.monitor("s1", ra)
    return ra, rb


def arm_b() -> int:
    w = World("B")
    try:
        ra, rb = _several(w)
        key = w.tmux_key()
        got = w.wait_server()
        server = (got or {}).get("server", {})
        check(server.get("impl") == "python", "B: welcome says impl=python", str(server))
        jobs = server.get("jobs") or []
        identity = subprocess.run([PY, str(SCRIPTS / "lib" / "maintenance_pass.py"),
                                   "identity"], env=w.env, capture_output=True,
                                  text=True).stdout.strip()
        check(jobs == [{"name": "maintenance", "identity": identity}],
              "B: welcome lists the maintenance job with the stores' identity", str(jobs))
        wait_rounds(w, 3)
        check_order(w, "B")
        check_claimed(w, "B (several monitors, one server)", runner="server", keys=[key],
                      roots=[ra, rb])
        parents = {s.parent for s in w.spans()}
        check(parents == {server.get("pid")},
              "B: every pass is a child of that server", f"{parents} vs {server.get('pid')}")
        out = w.status(ra, rb)
        print("--- B: maintenance_pass.py status ---\n" + out.rstrip(), flush=True)
        check(out.count("CLAIM:") >= 5 and "CLAIM_UNREADABLE" not in out,
              "B: the status verb lists both units and the guards")
        spans = w.spans()
        starts = [s.start for s in spans if s.step == "sessions_purge"]
        return max(1, round(len(starts) / max(1.0, (max(starts) - min(starts)) / w.interval + 1)))
    finally:
        w.close()


def arm_c(b_per_interval: int) -> None:
    """Control: none of the claimed-path checks applies. The arm REQUIRES the
    overlap and the duplicates the claims prevent."""
    w = World("C", server=False, claims=False, stub_sleep=0.6)
    try:
        _several(w)
        w.wait(lambda: len(w.of("sessions_purge")) >= 8, GRACE + 2 * w.interval + 40,
               "two rounds of unclaimed passes")
        time.sleep(6)
        check_order(w, "C (control)")
        spans = w.spans()
        # A pass's work on the sessions store, first start to last end.
        work = []
        for items in passes(spans).values():
            seq = [s for s in items if s.step != "marks_purge"]
            if seq and all(s.end for s in seq):
                work.append((min(s.start for s in seq), max(s.end for s in seq)))
        work.sort()
        both = [(a, b) for a, b in zip(work, work[1:]) if b[0] < a[1]]
        check(bool(both), "C: without claims, passes for the same sessions store overlap",
              f"{len(work)} passes")
        starts = sorted(s.start for s in spans if s.step == "sessions_purge")
        per_interval = max(
            len([x for x in starts if t <= x < t + w.interval]) for t in starts)
        check(per_interval > b_per_interval,
              f"C: more starts per interval than with the server "
              f"({per_interval} > {b_per_interval})")
        check(w.claim_files() == [], "C: no claim file was created", str(w.claim_files()))
    finally:
        w.close()


def _handback(w: World, label: str, key: str, c0: float, helper_end) -> None:
    """Common tail of D and E: the client takes over on schedule, then the
    server takes the job back on the client's schedule."""
    interval = w.interval
    tol = 2 * APP_TICK + interval / 8.0 + 2.5
    client = w.wait(lambda: w.of("sessions_purge", runner="client"),
                    interval + tol + 10, "a pass started by a monitor")
    if not check(bool(client), f"{label}: a monitor starts the pass after the server is gone"):
        return
    c1 = client[0].start
    claimed1 = (w.record("sessions", key) or {}).get("claimed_at", c1)
    check(c0 + interval - 0.5 <= c1 <= c0 + interval + tol,
          f"{label}: ... at the server's claimed_at + interval, not earlier",
          f"{c1 - c0:.2f} s after the claim")
    if helper_end is not None:
        check(c1 >= helper_end, f"{label}: ... and after the orphaned helper ended",
              f"{c1 - helper_end:.2f}")
    early = [s for s in w.spans() if s.runner == "client" and s.start < c0 + interval - 0.5]
    check(not early, f"{label}: no monitor started anything before that", str(early[:2]))
    n_client = len({s.pass_pid for s in w.of("sessions_purge", runner="client")})
    check(n_client == 1, f"{label}: exactly one monitor ran the unit", f"{n_client}")
    # Handback: the server may start again.
    w.hold_server.unlink()
    back = w.wait(lambda: [s for s in w.of("sessions_purge", runner="server")
                           if s.start > c1],
                  interval + 45, "the server to run the pass again")
    if not check(bool(back), f"{label}: after handback the next pass is the server's"):
        return
    c2 = back[0].start
    check(claimed1 + interval - 0.5 <= c2 <= claimed1 + interval + 2 * SERVER_TICK + 2.5,
          f"{label}: ... at the client's claimed_at + interval",
          f"{c2 - claimed1:.2f} s after the client's claim")
    time.sleep(2.5)
    later = [s for s in w.of("sessions_purge") if s.start > c1 + 1.0]
    check(len(later) == 1 and later[0].runner == "server",
          f"{label}: ... once, and by no monitor", str(later))
    rec = w.record("sessions", key) or {}
    check(rec.get("runner") == "server", f"{label}: the record names the server again",
          str(rec.get("runner")))


def _held_server_pass(w: World, label: str):
    root = w.project("pa")
    for session in ("s1", "s2"):
        w.agent(session, root)
        w.minimonitor(session, root)
    key = w.tmux_key()
    got = w.wait_server()
    server_pid = (got or {}).get("server", {}).get("pid")
    hold = w.base / "hold.harvest"
    hold.touch()
    held = w.wait(lambda: w.of("harvest", runner="server"), GRACE + 30,
                  "the server's pass to reach its harvest")
    if not held or not server_pid:
        check(False, f"{label}: the server's pass reached its harvest")
        return None
    c0 = (w.record("sessions", key) or {}).get("claimed_at")
    check(c0 is not None and w.unit_lock_held(key) is True,
          f"{label}: the server's pass holds the unit claim")
    return root, key, server_pid, hold, held[0], c0


def arm_d() -> None:
    w = World("D", interval=20.0)
    try:
        got = _held_server_pass(w, "D")
        if not got:
            return
        root, key, server_pid, hold, harvest, c0 = got
        w.hold_server.touch()
        os.kill(server_pid, signal.SIGTERM)
        w.wait(lambda: not alive(server_pid), 15, "the server to exit")
        check(alive(harvest.pass_pid), "D: the pass outlives its server")
        time.sleep(0.5)
        hold.unlink()
        w.wait(lambda: not alive(harvest.pass_pid), 20, "the released pass to finish")
        time.sleep(0.5)
        mine = [s for s in w.spans() if s.pass_pid == harvest.pass_pid and s.step != "marks_purge"]
        check([s.step for s in mine] == ORDER + ["crashed", "refresh"]
              and all(s.end for s in mine),
              "D: once released, it finishes every step in order", str(mine))
        _handback(w, "D", key, c0, None)
        check_order(w, "D")
        bad = overlaps(w.spans())
        check(not bad, "D: no two spans for the same target overlap", str(bad[:2]))
    finally:
        w.close()


def arm_e() -> None:
    w = World("E", interval=20.0)
    try:
        got = _held_server_pass(w, "E")
        if not got:
            return
        root, key, server_pid, hold, harvest, c0 = got
        w.hold_server.touch()
        os.kill(server_pid, signal.SIGKILL)
        os.kill(harvest.pass_pid, signal.SIGKILL)
        w.wait(lambda: not alive(server_pid) and not alive(harvest.pass_pid), 10,
               "server and pass to die")
        check(alive(harvest.pid), "E: the helper outlives the killed pass")
        check(w.unit_lock_held(key) is True, "E: ... and its wrapper still holds the claim")
        w.wait(lambda: not alive(harvest.pid), w.interval + 5, "the helper's own deadline")
        helper_end = time.time()
        check(helper_end < c0 + w.interval,
              "E: the helper ends at its wrapper's deadline, before the unit is next due",
              f"{helper_end - c0:.2f} s after the claim")
        hold.unlink()
        w.wait(lambda: w.unit_lock_held(key) is False, 5, "the claim to be free")
        check(w.unit_lock_held(key) is False, "E: the claim is free after that")
        check(not [s for s in w.spans() if s.pass_pid == harvest.pass_pid
                   and s.step in ("crashed", "refresh")],
              "E: the killed pass started nothing further")
        _handback(w, "E", key, c0, helper_end)
        ignore = {harvest.pid}
        bad = overlaps([s for s in w.spans() if s.pid not in ignore])
        check(not bad, "E: no two later spans for the same target overlap", str(bad[:2]))
        check_order(w, "E")
    finally:
        w.close()


def arm_f() -> None:
    w = World("F")
    try:
        root = w.project("pa")
        second = w.new_tmux()
        for sock, session in ((w.socks[0], "s1"), (second, "s2")):
            w.agent(session, root, sock=sock)
            w.minimonitor(session, root, sock=sock)
        keys = [w.tmux_key(w.socks[0]), w.tmux_key(second)]
        check(keys[0] != keys[1], "F: two tmux servers, two unit keys")
        for sock in w.socks:
            w.wait_server(sock)
        for key in keys:
            wait_rounds(w, 3, key=key)
        time.sleep(2)
        check_order(w, "F")
        check_claimed(w, "F (two tmux servers, one store)", runner="server", keys=keys,
                      covered_ok=True, per_target_once=False)
        spans = w.spans()
        rounds = min(len([s for s in spans if s.step == "sessions_purge" and s.key == k])
                     for k in keys)
        for step in ("sessions_purge", "reconcile"):
            for key in keys:
                n = len([s for s in spans if s.step == step and s.key == key])
                check(rounds <= n <= rounds + 1,
                      f"F: {step} once per interval for server {key[:6]}", f"{n}/{rounds}")
        for step in ("harvest", "crashed", "refresh"):
            n = len([s for s in spans if s.step == step])
            check(rounds - 1 <= n <= rounds + 1,
                  f"F: {step} once per interval for the shared target, not twice",
                  f"{n} in {rounds} rounds")
    finally:
        w.close()


def main() -> int:
    if shutil.which("tmux") is None:
        print("SKIP: tmux not installed")
        return 0
    arms = (os.environ.get("ARMS") or "A B C D E F").split()
    preflight()
    b_rate = 1
    for arm in arms:
        print(f"=== arm {arm} ===", flush=True)
        if arm == "A":
            arm_a()
        elif arm == "B":
            b_rate = arm_b()
        elif arm == "C":
            arm_c(b_rate)
        elif arm == "D":
            arm_d()
        elif arm == "E":
            arm_e()
        elif arm == "F":
            arm_f()
    total = RESULTS["pass"] + RESULTS["fail"]
    print(f"\nResults: {RESULTS['pass']} passed, {RESULTS['fail']} failed, {total} total")
    if RESULTS["fail"] == 0:
        print("ALL TESTS PASSED")
    return 0 if RESULTS["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
