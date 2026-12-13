#!/usr/bin/env python3
"""Run one arm of the monitor CPU benchmark (t2437) on an ISOLATED tmux server.

    bench.py snapshot  --base B                 build B/template from git HEAD
    bench.py arm       --base B --name NAME ... run one arm, write B/out/NAME.json
    bench.py selfcheck                          prove the isolation guards fire
    bench.py live      --seconds 120            read-only sample of the LIVE host

Isolation (never relaxed):
  * every tmux call goes through ``Tmux.run``, which refuses any socket name
    that is not ``ait_t2437_*`` and strips ``TMUX`` / ``TMUX_PANE``;
  * the tmux server, every pane and every helper get a scratch ``HOME``,
    ``XDG_*`` and ``TMPDIR`` and ``AITASKS_TMUX_SOCKET=<scratch socket>``, both
    in the server's environment and on each pane's command line;
  * panes run inside a generated scratch project (a ``git archive`` of HEAD
    plus fixture tasks), never this repository;
  * before sampling, each client's ``/proc/<pid>/environ`` and cwd are checked;
  * teardown signals only pids this run started, and ``kill-server`` goes to
    the guarded socket only.

``live`` touches nothing: it only reads ``/proc`` of processes it finds.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))
import procstat as ps  # noqa: E402

SOCKET_RE = re.compile(r"^ait_t2437_[A-Za-z0-9_]+$")
SESSION = "lumen"          # sample_project's tmux.default_session
STARTUP_GRACE = 60.0       # monitor.maintenance.STARTUP_GRACE
MAINT_INTERVAL = 600.0     # lib/maintenance_pass.INTERVAL
TICK = 3.0                 # tmux.monitor.refresh_seconds default
QUIET_FOR = 15.0
READY_CAP = 180.0


class Refuse(SystemExit):
    def __init__(self, msg: str):
        super().__init__(f"REFUSED: {msg}")


# --------------------------------------------------------------------------
# Isolated tmux
# --------------------------------------------------------------------------

class Tmux:
    def __init__(self, socket: str, env: dict[str, str]):
        self.socket = socket
        self.env = env
        self.guard()

    def guard(self) -> None:
        if not SOCKET_RE.fullmatch(self.socket or "") or self.socket == "ait":
            raise Refuse(f"tmux socket {self.socket!r} is not an ait_t2437_* scratch socket")

    def run(self, *args: str, check: bool = True, timeout: float = 15.0) -> str:
        self.guard()
        env = {k: v for k, v in self.env.items() if k not in ("TMUX", "TMUX_PANE")}
        proc = subprocess.run(["tmux", "-f", os.devnull, "-L", self.socket, *args],
                              env=env, stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=timeout)
        if check and proc.returncode != 0:
            raise RuntimeError(f"tmux {' '.join(args[:3])}… failed: {proc.stderr.strip()}")
        return proc.stdout

    def has_server(self) -> bool:
        self.guard()
        env = {k: v for k, v in self.env.items() if k not in ("TMUX", "TMUX_PANE")}
        return subprocess.run(["tmux", "-L", self.socket, "list-sessions"], env=env,
                              capture_output=True, stdin=subprocess.DEVNULL).returncode == 0

    def kill_server(self) -> None:
        self.guard()
        self.run("kill-server", check=False)


# --------------------------------------------------------------------------
# Scratch project
# --------------------------------------------------------------------------

#: Task states the agent windows cycle through, by position.
STATES = ("ready", "implementing", "done", "archived", "missing")
FIRST_ID = 101

LEDGER = """
## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-03-02T09:05:00Z status=pass attempt=1 type=human

> **❌ gate:build_verified** run=2026-03-02T09:40:00Z status=fail attempt=1 type=machine verifier=tests
> | 3 tests failed in tests/test_checkout.py

> **✅ gate:build_verified** run=2026-03-02T10:10:00Z status=pass attempt=2 type=machine verifier=tests

> **✅ gate:review_approved** run=2026-03-02T10:30:00Z status=pass attempt=1 type=human
"""


def task_ids(n: int) -> list[str]:
    return [str(FIRST_ID + i) for i in range(n)]


def state_of(task_id: str) -> str:
    return STATES[(int(task_id) - FIRST_ID) % len(STATES)]


def build_template(root: Path, max_agents: int = 24) -> dict:
    """The scratch project: framework code from git HEAD (immutable, so other
    sessions' uncommitted edits are not measured) plus fixture tasks."""
    sys.path.insert(0, str(REPO / "website"))
    from screenshots import sample_project as sp
    if root.exists():
        raise Refuse(f"{root} already exists")
    root.mkdir(parents=True)
    head = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], check=True,
                          capture_output=True, text=True).stdout.strip()
    arch = subprocess.Popen(["git", "-C", str(REPO), "archive", head, "ait", ".aitask-scripts"],
                            stdout=subprocess.PIPE)
    subprocess.run(["tar", "-x", "-C", str(root)], stdin=arch.stdout, check=True)
    if arch.wait() != 0:
        raise RuntimeError("git archive failed")
    tasks = []
    for tid in task_ids(max_agents):
        st = state_of(tid)
        if st in ("missing", "archived"):
            continue
        status = {"ready": "Ready", "implementing": "Implementing", "done": "Done"}[st]
        extra = {"gates": "[build_verified, review_approved]"} if st == "implementing" else {}
        tasks.append(sp._task(tid, f"bench_task_{tid}", "now", int(tid), priority="medium",
                              effort="medium", issue_type="feature", labels="[bench]",
                              status=status, **extra))
    sp.write_tasks(root, sp.BASE_COLUMNS, tasks)
    for tid in task_ids(max_agents):
        st = state_of(tid)
        path = root / "aitasks" / f"t{tid}_bench_task_{tid}.md"
        if st == "implementing":
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(LEDGER)
        if st == "archived":
            sp.ArchivedTask(tid, f"bench_task_{tid}", "feature", "[bench]",
                            completed="2026-03-01 10:00", created="2026-02-27 09:00",
                            plan="## Steps\n\n1. Done.\n").write(root)
        elif st != "missing":
            plan = root / "aiplans" / f"p{tid}_bench_task_{tid}.md"
            plan.parent.mkdir(parents=True, exist_ok=True)
            plan.write_text(f"---\nTask: t{tid}_bench_task_{tid}.md\n---\n\n# Plan\n\n"
                            + "\n".join(f"{i}. Step {i} of the plan for task {tid}."
                                        for i in range(1, 41)) + "\n", encoding="utf-8")
    sp.write_agent_metadata(root)
    sp.write_standin(root)
    sp._git_commit_all(root, "Benchmark project")
    sp.add_local_origin(root)
    info = {"head": head, "max_agents": max_agents,
            "states": {tid: state_of(tid) for tid in task_ids(max_agents)}}
    (root / ".bench_template.json").write_text(json.dumps(info, indent=1))
    return info


# --------------------------------------------------------------------------
# One arm
# --------------------------------------------------------------------------

def python_exe() -> str:
    return os.environ.get("AIT_PYTHON") or sys.executable


def pins(socket: str, home: Path, run: Path, tmp: Path, proj: Path) -> dict[str, str]:
    return {
        "AITASKS_TMUX_SOCKET": socket,
        "AIT_PYTHON": python_exe(),
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_RUNTIME_DIR": str(run),
        "TMPDIR": str(tmp),
        "TERM": "tmux-256color", "COLORTERM": "truecolor",
        "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "TZ": "UTC",
        "PATH": f"{proj}/.standin/bin:{os.environ.get('PATH', '/usr/bin:/bin')}",
    }


def env_prefix(pinned: dict[str, str], extra: dict[str, str]) -> str:
    return "exec env " + " ".join(f"{k}={shlex.quote(v)}" for k, v in {**pinned, **extra}.items())


def proc_environ(pid: int) -> dict[str, str]:
    try:
        raw = Path(f"/proc/{pid}/environ").read_bytes()
    except OSError:
        return {}
    out = {}
    for item in raw.split(b"\0"):
        k, _, v = item.partition(b"=")
        out[k.decode("utf-8", "replace")] = v.decode("utf-8", "replace")
    return out


def find_status_servers(run: Path) -> list[int]:
    """Status-server processes whose command line names OUR runtime dir."""
    out = []
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        cmd = ps.cmdline(int(name))
        if " serve " in cmd and str(run) in cmd and ("status_server.py" in cmd or "srv_probe.py" in cmd):
            out.append(int(name))
    return out


class PeerSampler(threading.Thread):
    """Once a second: which of our clients are connected to the status server
    socket (``ss -xp``). A subscribed client must be a peer at every sample."""

    def __init__(self, sock_dir: Path, pids: list[int]):
        super().__init__(daemon=True)
        self.sock_dir, self.pids = str(sock_dir), set(pids)
        self.samples: list[tuple[float, frozenset[int]]] = []
        self.errors = 0
        self._stop = threading.Event()

    def sample(self) -> frozenset[int] | None:
        try:
            out = subprocess.run(["ss", "-xpn"], capture_output=True, text=True, timeout=10).stdout
        except (OSError, subprocess.TimeoutExpired):
            return None
        server_side: set[str] = set()      # peer inodes of sockets bound to our path
        local: dict[str, set[int]] = {}
        for line in out.splitlines():
            f = line.split()
            if len(f) < 8 or not f[0].startswith("u_"):
                continue
            path, ino, peer_ino = f[4], f[5], f[7]
            pids = {int(m) for m in re.findall(r"pid=(\d+)", line)}
            if path.startswith(self.sock_dir) and ".sock" in path:
                server_side.add(peer_ino)
            local.setdefault(ino, set()).update(pids)
        peers: set[int] = set()
        for ino in server_side:
            peers |= local.get(ino, set()) & self.pids
        return frozenset(peers)

    def run(self) -> None:
        while not self._stop.is_set():
            got = self.sample()
            if got is None:
                self.errors += 1
            else:
                self.samples.append((time.time(), got))
            self._stop.wait(1.0)

    def stop(self) -> None:
        self._stop.set()
        self.join(timeout=15)


def run_arm(a: argparse.Namespace) -> int:
    base = Path(a.base).resolve()
    template = base / "template"
    if not (template / ".bench_template.json").is_file():
        raise Refuse(f"no template at {template}; run `bench.py snapshot --base {base}` first")
    tinfo = json.loads((template / ".bench_template.json").read_text())
    if a.agents > tinfo["max_agents"]:
        raise Refuse(f"template holds {tinfo['max_agents']} agents")
    if a.clients > a.agents:
        raise Refuse("each client sits beside an agent: clients must not exceed agents")
    name = a.name
    socket = f"ait_t2437_{os.getpid()}_{re.sub(r'[^A-Za-z0-9]', '_', name)}"[:60]
    arm = base / "arms" / name
    out_dir = base / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"{name}.json"
    probe_out = out_dir / f"{name}.probe"
    if arm.exists() or out_file.exists():
        raise Refuse(f"arm {name} already has files under {base}")
    uid = os.getuid()
    run = Path(f"/run/user/{uid}/ait_t2437_{os.getpid()}")   # short: unix socket path limit
    proj, home, tmp = arm / "proj", arm / "home", arm / "tmp"
    for d in (home / ".config", home / ".cache", tmp, probe_out):
        d.mkdir(parents=True)
    run.mkdir(mode=0o700)
    shutil.copytree(template, proj, symlinks=True)
    pinned = pins(socket, home, run, tmp, proj)
    env = {**{k: v for k, v in os.environ.items()
              if k not in ("TMUX", "TMUX_PANE", "AITASKS_MONITOR_SERVER", "AITASK_AGENT_STRING")},
           **pinned}
    tm = Tmux(socket, env)
    if tm.has_server():
        raise Refuse(f"a tmux server already exists on {socket}")

    result: dict = {
        "name": name, "socket": socket, "agents": a.agents, "clients": a.clients,
        "mode": a.mode, "panes": a.panes, "launch": a.launch, "ablations": a.abl,
        "frozen": a.frozen, "shadow": a.shadow, "head": tinfo["head"],
        "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "loadavg_before": Path("/proc/loadavg").read_text().split()[:3],
        "windows": [], "discarded": [], "checks": {},
    }
    started_pids: list[int] = []
    poller = peers = None
    status = 1
    try:
        ids = task_ids(a.agents)
        agent_cmd = f"{env_prefix(pinned, {})} {shlex.quote(str(HERE / 'fakeagent.sh'))} {a.panes}"
        tm.run("new-session", "-d", "-s", SESSION, "-x", "200", "-y", "50", "-c", str(proj),
               "-n", f"agent-pick-{ids[0]}", agent_cmd)
        for tid in ids[1:]:
            tm.run("new-window", "-d", "-t", f"{SESSION}:", "-c", str(proj),
                   "-n", f"agent-pick-{tid}", agent_cmd)
        # automatic-rename would rename the windows after their command.
        tm.run("set-option", "-g", "automatic-rename", "off")
        tm.run("set-option", "-g", "allow-rename", "off")
        time.sleep(1.5)
        tmux_pid = int(tm.run("display-message", "-p", "#{pid}").strip())
        agent_panes = {}
        for line in tm.run("list-panes", "-s", "-t", SESSION, "-F",
                           "#{window_name}\t#{pane_id}\t#{pane_pid}").splitlines():
            wname, pane_id, pane_pid = line.split("\t")
            agent_panes[wname] = (pane_id, int(pane_pid))
        if len(agent_panes) != a.agents:
            raise RuntimeError(f"expected {a.agents} agent windows, tmux lists {len(agent_panes)}")
        if a.frozen:
            # Half of the agents become frozen stand-ins: the pane option the
            # monitor family reads (monitor_core.FROZEN_OPTION).
            for i, tid in enumerate(ids):
                if i % 2 == 1:
                    tm.run("set-option", "-p", "-t", agent_panes[f"agent-pick-{tid}"][0],
                           "@aitask_frozen", f"bench-{tid}")

        # What the framework itself discovers on this socket, before clients.
        probe_code = (
            "import sys, json\n"
            f"sys.path[:0] = [{str(proj / '.aitask-scripts')!r}, {str(proj / '.aitask-scripts' / 'lib')!r}]\n"
            "from agent_launch_utils import discover_aitasks_sessions\n"
            "from tmux_exec import tmux_socket_args\n"
            "s = discover_aitasks_sessions()\n"
            "print(json.dumps({'sessions': [[x.session, str(x.project_root)] for x in s],"
            " 'socket_args': tmux_socket_args()}))\n")
        disc = json.loads(subprocess.run([python_exe(), "-c", probe_code], env=env, cwd=proj,
                                         capture_output=True, text=True, check=True).stdout)
        result["checks"]["discovery"] = disc
        if disc["sessions"] != [[SESSION, str(proj)]] or disc["socket_args"] != ["-L", socket]:
            raise RuntimeError(f"discovery preflight failed: {disc}")

        # Clients.
        extra = {}
        if a.mode == "inproc":
            extra["AITASKS_MONITOR_SERVER"] = "0"
        if a.launch == "plain":
            target = f"{shlex.quote(python_exe())} {shlex.quote(str(proj / '.aitask-scripts/monitor/minimonitor_app.py'))}"
            if a.abl:
                raise Refuse("ablations need the probe launcher")
            if a.ptracer:
                raise Refuse("--ptracer needs the probe launcher")
        else:
            extra.update({"MM_PROBE_PROJ": str(proj), "MM_PROBE_OUT": str(probe_out),
                          "MM_PROBE_COUNTERS": "1" if a.launch == "probe1" else "0",
                          "MM_ABL": a.abl})
            if a.ptracer:
                extra["MM_PROBE_PTRACER"] = "1"
            target = f"{shlex.quote(python_exe())} {shlex.quote(str(HERE / 'mm_probe.py'))}"
        client_cmd = f"{env_prefix(pinned, extra)} {target}"
        clients: list[dict] = []
        for j in range(a.clients):
            wname = f"agent-pick-{ids[j]}"
            got = tm.run("split-window", "-d", "-t", f"{SESSION}:{wname}", "-h", "-l", "40",
                         "-c", str(proj), "-P", "-F", "#{pane_id} #{pane_pid}", client_cmd).split()
            clients.append({"pane": got[0], "pid": int(got[1]), "window": wname,
                            "beside_frozen": bool(a.frozen and j % 2 == 1), "started": time.time()})
            started_pids.append(int(got[1]))
            time.sleep(0.4)
        # Which client sits beside a frozen stand-in (t2445): summarize.py groups by it.
        result["client_meta"] = [{k: c[k] for k in ("pid", "pane", "window", "beside_frozen")}
                                 for c in clients]
        last_start = max((c["started"] for c in clients), default=time.time())
        if a.shadow and clients:
            # A shadow pane bound to the first client's agent.
            agent_pane = agent_panes[clients[0]["window"]][0]
            got = tm.run("split-window", "-d", "-t", agent_pane, "-v", "-l", "8", "-c", str(proj),
                         "-P", "-F", "#{pane_id}",
                         f"{env_prefix(pinned, {})} {shlex.quote(str(HERE / 'fakeagent.sh'))} quiet").strip()
            tm.run("set-option", "-p", "-t", got, "@aitask_shadow_target", agent_pane)
            result["shadow_pane"] = got
        cpids = [c["pid"] for c in clients]

        time.sleep(4.0)
        # Preflight: environment, cwd, liveness of every client.
        pre = []
        for c in clients:
            e = proc_environ(c["pid"])
            try:
                cwd = os.readlink(f"/proc/{c['pid']}/cwd")
            except OSError:
                cwd = ""
            ok = (e.get("AITASKS_TMUX_SOCKET") == socket and e.get("HOME") == str(home)
                  and e.get("XDG_RUNTIME_DIR") == str(run) and cwd == str(proj)
                  and ("minimonitor_app.py" in ps.cmdline(c["pid"]) or "mm_probe.py" in ps.cmdline(c["pid"])))
            pre.append({"pid": c["pid"], "ok": ok, "cwd": cwd, "socket": e.get("AITASKS_TMUX_SOCKET")})
        result["checks"]["client_preflight"] = pre
        if not all(p["ok"] for p in pre):
            raise RuntimeError(f"client preflight failed: {pre}")

        poller = ps.Poller(cpids)
        poller.start()
        server_pid = None
        if a.mode == "shared" and clients:
            deadline = time.time() + 20
            while time.time() < deadline:
                found = find_status_servers(run)
                if len(found) == 1:
                    server_pid = found[0]
                    break
                time.sleep(0.5)
            if server_pid is None:
                raise RuntimeError(f"expected exactly one status server, found {find_status_servers(run)}")
            e = proc_environ(server_pid)
            if e.get("AITASKS_TMUX_SOCKET") != socket or e.get("HOME") != str(home):
                raise RuntimeError("status server environment is not the scratch one")
            started_pids.append(server_pid)
            peers = PeerSampler(run / "aitasks", cpids)
            peers.start()
        result["tmux_pid"], result["server_pid"] = tmux_pid, server_pid

        # ---- startup-maintenance window (burst), then readiness -----------
        burst_b0 = {p: ps.boundary_read(p) for p in cpids}
        burst_s0 = {p: ps.read_stat(p) for p in (tmux_pid, server_pid) if p}
        ready_at = None
        reason = ""
        while True:
            now = time.time()
            if not all(ps.read_stat(p) for p in cpids):
                reason = "a client died before readiness"
                break
            last_m = poller.last_maintenance()
            if (now >= last_start + STARTUP_GRACE + 2 * TICK
                    and (last_m is None or now - last_m >= QUIET_FOR)
                    and now >= last_start + STARTUP_GRACE + 2 * TICK + (0 if last_m else QUIET_FOR)):
                ready_at = now
                break
            if now > last_start + READY_CAP:
                reason = f"not ready within {READY_CAP:.0f}s of the last start"
                break
            time.sleep(0.5)
        if not clients:
            ready_at, reason = time.time(), ""
        maint_classes: dict[str, int] = {}
        for log in poller.logs.values():
            for s in log.seen.values():
                if s.cls == "maintenance":
                    key = next((p for p in ps.MAINTENANCE_PATTERNS if p in s.cmd), "?")
                    verb = " ".join(s.cmd.split(key, 1)[-1].split()[:1])
                    maint_classes[f"{key} {verb}".strip()] = maint_classes.get(f"{key} {verb}".strip(), 0) + 1
        result["readiness"] = {"ready_after_last_start_s": None if ready_at is None else round(ready_at - last_start, 1),
                               "maintenance_children_seen": maint_classes,
                               "last_maintenance_after_last_start_s":
                                   None if poller.last_maintenance() is None
                                   else round(poller.last_maintenance() - last_start, 1)}
        if ready_at is None:
            result["discarded"].append({"window": "arm", "reason": reason})
            raise RuntimeError(reason)
        burst = {}
        for p in cpids:
            b1 = ps.boundary_read(p)
            if burst_b0[p] and b1:
                w = ps.window(burst_b0[p], b1)
                by = poller.logs[p].ticks_by_class(burst_b0[p].at, b1.at)
                burst[p] = {"seconds": round(w.seconds, 1), "own_s": w.own_ticks / ps.HZ,
                            "child_s": w.child_ticks / ps.HZ,
                            "polled_maintenance_s": by.get("maintenance", 0) / ps.HZ,
                            "contaminated": w.contaminated}
        result["startup_burst"] = {
            "clients": burst,
            "others": {str(p): (ps.read_stat(p).own - s.own) / ps.HZ for p, s in burst_s0.items() if ps.read_stat(p)}}

        # ---- steady-state windows -----------------------------------------
        next_due = min(c["started"] for c in clients) + STARTUP_GRACE + MAINT_INTERVAL if clients else float("inf")
        for wi in range(a.windows):
            if time.time() + a.window_s + 60 > next_due:
                result["discarded"].append({"window": wi, "reason": "would run into the next maintenance due time"})
                break
            t_load0 = Path("/proc/loadavg").read_text().split()[:3]
            b0 = {p: ps.boundary_read(p) for p in cpids}
            s0 = {p: ps.read_stat(p) for p in (tmux_pid, server_pid) if p}
            k0 = ps._read_children(server_pid) if server_pid else {}
            w_t0 = time.time()
            killed = False
            end = w_t0 + a.window_s
            while time.time() < end:
                if a.kill_server_at and not killed and server_pid and wi == 0 \
                        and time.time() - w_t0 >= a.kill_server_at:
                    os.kill(server_pid, signal.SIGTERM)
                    killed = True
                if a.poke_at and wi == 0 and not getattr(a, "_poked", False) \
                        and time.time() - w_t0 >= a.poke_at:
                    # one real change on an otherwise quiet view
                    target = agent_panes[f"agent-pick-{ids[-1]}"][1]
                    os.kill(target, signal.SIGUSR1)
                    a._poked = True
                    result["poke"] = {"at": time.time(), "window": f"agent-pick-{ids[-1]}"}
                if a.swap_at and wi == 0 and "swap" not in result \
                        and time.time() - w_t0 >= a.swap_at:
                    # the first client's followed agent pane is exchanged for
                    # another agent's pane (the a5a pane-change check)
                    src = agent_panes[clients[0]["window"]][0]
                    dst = agent_panes[f"agent-pick-{ids[-1]}"][0]
                    tm.run("swap-pane", "-d", "-s", src, "-t", dst)
                    result["swap"] = {"at": time.time(), "client": clients[0]["pid"],
                                      "old_pane": src, "new_pane": dst}
                time.sleep(0.2)
            b1 = {p: ps.boundary_read(p) for p in cpids}
            s1 = {p: ps.read_stat(p) for p in (tmux_pid, server_pid) if p}
            k1 = ps._read_children(server_pid) if server_pid else {}
            w_t1 = time.time()
            row: dict = {"index": wi, "t0": w_t0, "t1": w_t1, "seconds": round(w_t1 - w_t0, 2),
                         "loadavg": [t_load0, Path("/proc/loadavg").read_text().split()[:3]],
                         "clients": {}, "others": {}}
            reasons: list[str] = []
            for p in cpids:
                log = poller.logs[p]
                if b0[p] is None or b1[p] is None:
                    reasons.append(f"client {p}: boundary read raced or process gone")
                    continue
                w = ps.window(b0[p], b1[p])
                by = log.ticks_by_class(b0[p].at, b1[p].at)
                ctl = [n for t, n in log.control_samples if b0[p].at <= t <= b1[p].at]
                want_ctl = 1 if a.mode == "inproc" else 0
                mode_ok = bool(ctl) and all(n == want_ctl for n in ctl)
                if not mode_ok:
                    bad = sum(1 for n in ctl if n != want_ctl)
                    reasons.append(f"mode switch: client {p} control-child count != {want_ctl} "
                                   f"in {bad}/{len(ctl)} samples")
                if any(b0[p].at <= t <= b1[p].at for t in log.maintenance_alive):
                    reasons.append(f"maintenance child alive in window (client {p})")
                if w.contaminated:
                    reasons.append(f"client {p}: {w.contaminated}")
                if log.gone_at is not None:
                    reasons.append(f"client {p} died")
                row["clients"][str(p)] = {
                    "own_pct": round(w.pct(w.own_ticks), 4), "child_pct": round(w.pct(w.child_ticks), 4),
                    "persistent_pct": round(w.pct(w.persistent_ticks), 4),
                    "raw_reaped_ticks": w.raw_reaped_ticks, "minus_pre_window": w.minus_pre_window,
                    "plus_alive_at_end": w.plus_alive_at_end, "retries": list(w.retries),
                    "polled_ticks_by_class": by, "control_samples": len(ctl),
                    "control_child_counts": sorted(set(ctl)),
                }
            if peers is not None:
                samples = [s for t, s in peers.samples if w_t0 <= t <= w_t1]
                missing = sum(1 for s in samples if s != frozenset(cpids))
                row["peer_samples"] = len(samples)
                row["peer_samples_missing_a_client"] = missing
                if not samples or missing:
                    reasons.append(f"mode switch: {missing}/{len(samples)} socket-peer samples "
                                   "did not show every client connected")
                if find_status_servers(run) != [server_pid]:
                    reasons.append("mode switch: the status server exited or was replaced")
            elif a.mode == "inproc" and find_status_servers(run):
                reasons.append("mode switch: a status server exists in an in-process arm")
            for p in s0:
                if s1.get(p) is None:
                    reasons.append(f"process {p} gone")
                    continue
                label = "tmux" if p == tmux_pid else "status_server"
                row["others"][label] = round((s1[p].own - s0[p].own) / ps.HZ / (w_t1 - w_t0) * 100, 4)
            if server_pid:
                # the server's own children: its control client (persistent) and
                # anything it reaped inside the window
                kid = sum(st.total - (k0[i].total if i in (k0 or {}) else 0)
                          for i, st in (k1 or {}).items())
                reap = (s1[server_pid].reaped - s0[server_pid].reaped) if s1.get(server_pid) else 0
                row["others"]["status_server_children"] = round(
                    (kid + reap) / ps.HZ / (w_t1 - w_t0) * 100, 4)
            row["valid"] = not reasons
            row["reject_reasons"] = reasons
            result["windows"].append(row)
            if reasons:
                result["discarded"].append({"window": wi, "reason": "; ".join(reasons)})
        result["loadavg_after"] = Path("/proc/loadavg").read_text().split()[:3]
        status = 0
    except Exception as exc:  # noqa: BLE001 - always tear down
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        if poller is not None:
            poller.stop()
        if peers is not None:
            peers.stop()
        for p in started_pids:
            cmd = ps.cmdline(p)
            if "mm_probe.py" in cmd or "minimonitor_app.py" in cmd or str(run) in cmd:
                try:
                    os.kill(p, signal.SIGTERM)
                except OSError:
                    pass
        time.sleep(1.0)
        try:
            tm.kill_server()
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.5)
        for p in find_status_servers(run):
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass
        leftovers = [p for p in started_pids if ps.read_stat(p) and ps.read_stat(p).state != "Z"]
        for p in leftovers:
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass
        result["checks"]["teardown"] = {"tmux_server_gone": not tm.has_server(),
                                        "sigkilled": leftovers,
                                        "status_servers_left": find_status_servers(run)}
        # probe files -> one list
        probes = {}
        for f in sorted(probe_out.glob("*.jsonl")):
            probes[f.stem] = [json.loads(line) for line in f.read_text().splitlines() if line.strip()]
        result["probes"] = probes
        logs = {}
        if (run / "aitasks").is_dir():
            for f in (run / "aitasks").glob("*.log"):
                logs[f.name] = f.read_text(errors="replace")[-2000:]
        result["server_log_tail"] = logs
        out_file.write_text(json.dumps(result, indent=1, default=str))
        if not a.keep:
            shutil.rmtree(arm, ignore_errors=True)
            shutil.rmtree(probe_out, ignore_errors=True)
            shutil.rmtree(run, ignore_errors=True)
    valid = sum(1 for w in result["windows"] if w.get("valid"))
    print(f"ARM {name}: {'OK' if status == 0 else 'FAILED'} "
          f"windows={len(result['windows'])} valid={valid} "
          f"{'error=' + result['error'] if 'error' in result else ''} -> {out_file}")
    return status


# --------------------------------------------------------------------------
# selfcheck / live
# --------------------------------------------------------------------------

def selfcheck() -> int:
    rows = []

    def refused(label: str, fn) -> None:
        try:
            fn()
        except Refuse as exc:
            rows.append((True, f"{label}: refused ({exc})"))
        except Exception as exc:  # noqa: BLE001
            rows.append((False, f"{label}: wrong failure {exc!r}"))
        else:
            rows.append((False, f"{label}: NOT refused"))

    for bad in ("ait", "", "ait_t2034_1_scale", "ait_t2437_x; kill-server", "default"):
        refused(f"socket {bad!r}", lambda b=bad: Tmux(b, dict(os.environ)).run("list-sessions"))
    t = Tmux("ait_t2437_selfcheck", dict(os.environ))
    t.socket = "ait"
    refused("socket swapped to 'ait' after construction", lambda: t.run("kill-server"))
    refused("kill_server on a swapped socket", t.kill_server)
    ok = Tmux("ait_t2437_selfcheck", dict(os.environ))
    rows.append((not ok.has_server(), "scratch socket has no server before a run"))
    env = {"TMUX": "/tmp/tmux-1000/ait,1,0", "TMUX_PANE": "%1", "PATH": os.environ["PATH"]}
    rows.append(("TMUX" not in {k: v for k, v in Tmux("ait_t2437_selfcheck", env).env.items()
                                if k not in ("TMUX", "TMUX_PANE")},
                 "TMUX / TMUX_PANE are stripped from every tmux call"))
    for good, text in rows:
        print(f"  {'PASS' if good else 'FAIL'}  {text}")
    bad = sum(1 for g, _ in rows if not g)
    print(f"RESULT: {'FAIL' if bad else 'PASS'} ({len(rows)} checks, {bad} failed)")
    return 1 if bad else 0


def reap() -> int:
    """Kill scratch tmux servers left by a run that was itself killed. Only
    sockets named ait_t2437_<pid>_* whose <pid> is no longer a bench.py."""
    sock_dir = Path(os.environ.get("TMUX_TMPDIR", "/tmp")) / f"tmux-{os.getuid()}"
    n = 0
    for sock in sorted(sock_dir.glob("ait_t2437_*")):
        m = re.match(r"ait_t2437_(\d+)_", sock.name)
        if not m or not SOCKET_RE.fullmatch(sock.name):
            continue
        owner = int(m.group(1))
        if "bench.py" in ps.cmdline(owner):
            continue
        tm = Tmux(sock.name, dict(os.environ))
        if tm.has_server():
            tm.kill_server()
            n += 1
            print(f"reaped tmux server on {sock.name}")
        run = Path(f"/run/user/{os.getuid()}/ait_t2437_{owner}")
        for pid in find_status_servers(run):
            os.kill(pid, signal.SIGTERM)
            print(f"stopped status server {pid} of dead run {owner}")
        shutil.rmtree(run, ignore_errors=True)
    print(f"reap: {n} server(s)")
    return 0


def live(a: argparse.Namespace) -> int:
    """Own-process CPU of the LIVE minimonitors. Reads /proc only."""
    mine = os.getuid()
    pids = []
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            if os.stat(f"/proc/{name}").st_uid != mine:
                continue
        except OSError:
            continue
        cmd = ps.cmdline(int(name))
        if "minimonitor_app.py" in cmd and "mm_probe" not in cmd:
            e = proc_environ(int(name))
            if not SOCKET_RE.fullmatch(e.get("AITASKS_TMUX_SOCKET", "")):
                pids.append(int(name))
    b0 = {p: ps.boundary_read(p) for p in pids}
    load0 = Path("/proc/loadavg").read_text().split()[:3]
    time.sleep(a.seconds)
    rows = []
    for p in pids:
        b1 = ps.boundary_read(p)
        if b0[p] is None or b1 is None:
            continue
        w = ps.window(b0[p], b1)
        rows.append({"pid": p, "own_pct": round(w.pct(w.own_ticks), 3),
                     "child_pct": round(w.pct(w.child_ticks), 3),
                     "persistent_pct": round(w.pct(w.persistent_ticks), 3),
                     "control_child": any(c == "control" for c in b1.classes.values()),
                     "contaminated": w.contaminated})
    own = sorted(r["own_pct"] for r in rows)
    out = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "seconds": a.seconds, "instances": len(rows),
           "loadavg": [load0, Path("/proc/loadavg").read_text().split()[:3]],
           "own_pct_mean": round(sum(own) / len(own), 3) if own else None,
           "own_pct_median": own[len(own) // 2] if own else None,
           "own_pct_min_max": [own[0], own[-1]] if own else None,
           "own_pct_total": round(sum(own), 2),
           "child_pct_total": round(sum(r["child_pct"] for r in rows), 2),
           "with_control_child": sum(1 for r in rows if r["control_child"]),
           "rows": rows}
    text = json.dumps(out, indent=1)
    if a.out:
        Path(a.out).write_text(text)
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("snapshot"); s.add_argument("--base", required=True)
    s.add_argument("--max-agents", type=int, default=24)
    r = sub.add_parser("arm")
    r.add_argument("--base", required=True); r.add_argument("--name", required=True)
    r.add_argument("--agents", type=int, default=12); r.add_argument("--clients", type=int, default=4)
    r.add_argument("--mode", choices=("shared", "inproc"), default="shared")
    r.add_argument("--panes", choices=("quiet", "changing"), default="changing")
    r.add_argument("--launch", choices=("plain", "probe0", "probe1"), default="plain")
    r.add_argument("--abl", default="", help="comma-separated ablation switches (mm_probe.py)")
    r.add_argument("--ptracer", action="store_true",
                   help="probe launches only: let live_capture.py --bench read the clients' stacks")
    r.add_argument("--frozen", action="store_true"); r.add_argument("--shadow", action="store_true")
    r.add_argument("--windows", type=int, default=2); r.add_argument("--window-s", type=float, default=60.0)
    r.add_argument("--kill-server-at", type=float, default=0.0,
                   help="smoke only: SIGTERM the status server this many seconds into window 0")
    r.add_argument("--poke-at", type=float, default=0.0,
                   help="make one quiet agent print one line this many seconds into window 0")
    r.add_argument("--swap-at", type=float, default=0.0,
                   help="swap the first client's agent pane with the last agent's, in window 0")
    r.add_argument("--keep", action="store_true", help="keep the arm's scratch dirs")
    sub.add_parser("selfcheck")
    sub.add_parser("reap")
    lv = sub.add_parser("live"); lv.add_argument("--seconds", type=float, default=120.0)
    lv.add_argument("--out", default="")
    a = ap.parse_args()
    if a.cmd == "snapshot":
        info = build_template(Path(a.base).resolve() / "template", a.max_agents)
        print(json.dumps(info)[:300])
        return 0
    if a.cmd == "arm":
        return run_arm(a)
    if a.cmd == "selfcheck":
        return selfcheck()
    if a.cmd == "reap":
        return reap()
    return live(a)


if __name__ == "__main__":
    sys.exit(main())
