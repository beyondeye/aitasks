#!/usr/bin/env python3
"""Unprivileged recorder, grouping, sizes and assignment for t2484.

Read-only on the live host: it reads ``/proc``, runs ``ss -x -p`` and one
``tmux list-panes`` per live tmux socket. It never signals a process and never
addresses a benchmark socket (``ait_t2437_*``).

Sub-commands::

    record --hours 12 [--detach]   every 5 s CPU per monitor and thread role,
                                   every 15 s subscription state, every 60 s
                                   the grouping; writes busy.flag
    groups                         one grouping + subscription snapshot (JSON)
    sizes                          per framework copy: groups, windows allowed,
                                   infeasible comparisons
    assign --project P --group G --label L --seed N
                                   the sampled and control monitors of a capture
    stop                           stop the recorder started by this user

Everything is kept under ``~/.cache/aitasks/t2484`` (``--dir`` overrides).
The pure functions (``parse_ss``, ``subscription_states``, ``classify_panes``,
``group_members``, ``plan_sizes``, ``make_assignment``) are tested by
``live_stacks.py --selftest``.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import signal
import subprocess
import sys
import time

APP_SUFFIX = "/.aitask-scripts/monitor/minimonitor_app.py"
BENCH_SOCKET_PREFIX = "ait_t2437_"
DEFAULT_DIR = os.path.expanduser("~/.cache/aitasks/t2484")
HZ = os.sysconf("SC_CLK_TCK")

MAX_SAMPLED = 8          # monitors per capture
MIN_GROUP = 10           # a group smaller than this is not sampled
MIN_SIDE = 5             # sampled and control monitors needed per group
ELIGIBLE_SNAPSHOTS = 4   # subscribed at this many latest snapshots
BUSY_RATE = 1.0          # % of a core, mean own CPU of the project's monitors
QUIET_RATE = 0.6

SUBSCRIBED = "subscribed"
IN_PROCESS = "in-process"
NOT_CONNECTED = "not connected"
UNVERIFIED = "unverified"


# --------------------------------------------------------------------------
# /proc readers
# --------------------------------------------------------------------------

def _read(path: str) -> str | None:
    try:
        with open(path, "rb") as fh:
            return fh.read().decode("utf-8", "replace")
    except OSError:
        return None


def cmdline(pid: int) -> list[str]:
    raw = _read(f"/proc/{pid}/cmdline")
    return [a for a in raw.split("\0") if a] if raw else []


def environ(pid: int) -> dict[str, str]:
    raw = _read(f"/proc/{pid}/environ")
    out: dict[str, str] = {}
    if raw:
        for item in raw.split("\0"):
            key, sep, val = item.partition("=")
            if sep:
                out[key] = val
    return out


def starttime(pid: int) -> int | None:
    raw = _read(f"/proc/{pid}/stat")
    if not raw:
        return None
    try:
        return int(raw[raw.rfind(")") + 2:].split()[19])
    except (IndexError, ValueError):
        return None


def boot_time() -> float:
    for line in (_read("/proc/stat") or "").splitlines():
        if line.startswith("btime "):
            return float(line.split()[1])
    return 0.0


def thread_cpu(pid: int) -> dict | None:
    """{"main": [run_ns, wait_ns], "threads": {tid: [run_ns, wait_ns]}, "n": threads}.

    ``threads`` holds the lifetime counters of every thread but the main one.
    """
    try:
        tids = os.listdir(f"/proc/{pid}/task")
    except OSError:
        return None
    out: dict = {"main": [0, 0], "threads": {}, "n": 0}
    for tid in tids:
        raw = _read(f"/proc/{pid}/task/{tid}/schedstat")
        if not raw:
            continue
        parts = raw.split()
        if len(parts) < 2:
            continue
        if tid == str(pid):
            out["main"] = [int(parts[0]), int(parts[1])]
        else:
            out["threads"][tid] = [int(parts[0]), int(parts[1])]
        out["n"] += 1
    return out if out["n"] else None


class WorkerLedger:
    """Monotonic CPU and wait of a monitor's non-main threads.

    A thread's ``schedstat`` holds lifetime counters and disappears with the
    thread, so the sum over the threads present drops when one exits. The
    ledger adds per-thread deltas instead: a thread seen in two samples adds
    its increase, a thread first seen adds its whole counter (it was born
    since the last sample). A thread that vanished took its CPU since the
    last sample with it: that cannot be recovered, so ``lost`` is counted up
    and a reader treats any interval across a change of ``lost`` as unresolved.
    """

    def __init__(self) -> None:
        self.run = 0
        self.wait = 0
        self.lost = 0
        self.last: dict[str, list[int]] = {}

    def update(self, threads: dict[str, list[int]]) -> list[int]:
        for tid, (run, wait) in threads.items():
            before = self.last.get(tid)
            if before is None:
                self.run += run
                self.wait += wait
            elif run < before[0] or wait < before[1]:
                self.lost += 1                   # the tid was reused by a new thread
                self.run += run
                self.wait += wait
            else:
                self.run += run - before[0]
                self.wait += wait - before[1]
        self.lost += sum(1 for tid in self.last if tid not in threads)
        self.last = {tid: list(v) for tid, v in threads.items()}
        return [self.run, self.wait, self.lost]


def matched_rate(first: dict, last: dict, seconds: float) -> float | None:
    """Mean own-CPU rate (% of a core) of the monitors present, as the same
    process and with no thread lost in between, in both samples.
    ``first`` / ``last``: {pid: (start, total ns, threads lost so far)}.

    Averaging the totals of each sample would jump whenever a monitor starts
    or exits, since a total is a lifetime counter.
    """
    deltas = [last[p][1] - v[1] for p, v in first.items()
              if p in last and last[p][0] == v[0] and last[p][1] >= v[1]
              and last[p][2:] == v[2:]]
    if not deltas or seconds <= 0:
        return None
    return 100.0 * sum(deltas) / len(deltas) / 1e9 / seconds


def list_monitors() -> dict[int, dict]:
    """Live minimonitors of this user: pid -> identity and static facts."""
    uid = os.getuid()
    out: dict[int, dict] = {}
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        pid = int(name)
        try:
            if os.stat(f"/proc/{pid}").st_uid != uid:
                continue
        except OSError:
            continue
        argv = cmdline(pid)
        if len(argv) < 2 or not argv[1].endswith(APP_SUFFIX):
            continue
        env = environ(pid)
        tmux = env.get("TMUX", "")
        out[pid] = {
            "pid": pid,
            "start": starttime(pid),
            "root": argv[1][: -len(APP_SUFFIX)],
            "project": os.path.basename(argv[1][: -len(APP_SUFFIX)]),
            "args": argv[2:],
            "socket": tmux.split(",")[0] if tmux else "",
            "pane": env.get("TMUX_PANE", ""),
            "server_switch": env.get("AITASKS_MONITOR_SERVER", ""),
        }
    return out


def list_status_servers() -> dict[int, str]:
    """pid -> socket path of this user's ``status_server.py serve`` processes."""
    uid = os.getuid()
    out: dict[int, str] = {}
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        pid = int(name)
        try:
            if os.stat(f"/proc/{pid}").st_uid != uid:
                continue
        except OSError:
            continue
        argv = cmdline(pid)
        if not any(a.endswith("status_server.py") for a in argv) or "serve" not in argv:
            continue
        if "--socket" in argv and argv.index("--socket") + 1 < len(argv):
            out[pid] = argv[argv.index("--socket") + 1]
    return out


# --------------------------------------------------------------------------
# Subscription state
# --------------------------------------------------------------------------

_PID_RE = re.compile(r"pid=(\d+)")


def parse_ss(text: str) -> list[dict]:
    """Rows of ``ss -x -p -H``: local address and inode, peer inode, pids."""
    rows = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 8 or not parts[0].startswith("u_"):
            continue
        try:
            rows.append({
                "local": parts[4], "inode": int(parts[5]), "peer": int(parts[7]),
                "pids": {int(p) for p in _PID_RE.findall(line)},
            })
        except ValueError:
            continue
    return rows


def run_ss() -> str | None:
    try:
        res = subprocess.run(["ss", "-x", "-p", "-H"], capture_output=True, text=True,
                             timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return res.stdout if res.returncode == 0 else None


def is_in_process(mon: dict) -> bool:
    args = mon.get("args", [])
    explicit = any(a in ("--interval", "--lines") or a.startswith(("--interval=", "--lines="))
                   for a in args)
    return explicit or mon.get("server_switch") == "0"


def subscription_states(monitors: dict[int, dict], servers: dict[int, str],
                        ss_text: str | None) -> dict[int, dict]:
    """pid -> {"state": ..., "inode": the socket inode paired with a server}.

    A monitor is subscribed when one of its socket inodes is the peer of a
    socket a status server holds on its ``--socket`` path, it was not started
    with an explicit interval or line count, and the server switch is not off.
    """
    out: dict[int, dict] = {}
    if ss_text is None or not servers:
        for pid, mon in monitors.items():
            state = IN_PROCESS if is_in_process(mon) else UNVERIFIED
            out[pid] = {"state": state, "inode": None}
        return out
    rows = parse_ss(ss_text)
    accepted: set[int] = set()          # peer inodes of sockets the servers accepted
    for row in rows:
        for spid, path in servers.items():
            if spid in row["pids"] and row["local"] == path:
                accepted.add(row["peer"])
    own: dict[int, set[int]] = {}
    for row in rows:
        for pid in row["pids"]:
            if pid in monitors:
                own.setdefault(pid, set()).add(row["inode"])
    for pid, mon in monitors.items():
        hit = sorted(own.get(pid, set()) & accepted)
        if is_in_process(mon):
            state = IN_PROCESS
        elif hit:
            state = SUBSCRIBED
        else:
            state = NOT_CONNECTED
        out[pid] = {"state": state, "inode": hit[0] if hit else None}
    return out


# --------------------------------------------------------------------------
# Grouping
# --------------------------------------------------------------------------

PANE_FORMAT = ("#{pane_id}|#{window_id}|#{session_name}|#{window_name}|"
               "#{pane_current_command}|#{@aitask_frozen}|#{@aitask_shadow_target}")


def list_panes(socket: str) -> list[dict] | None:
    """One read-only ``list-panes -a`` on a live socket; None on failure."""
    if not socket or os.path.basename(socket).startswith(BENCH_SOCKET_PREFIX):
        return None
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
    try:
        res = subprocess.run(["tmux", "-S", socket, "list-panes", "-a", "-F", PANE_FORMAT],
                             capture_output=True, text=True, timeout=10, check=False, env=env)
    except (OSError, subprocess.SubprocessError):
        return None
    if res.returncode != 0:
        return None
    panes = []
    for line in res.stdout.splitlines():
        parts = line.split("|")
        if len(parts) != 7:
            continue
        panes.append(dict(zip(("pane", "window", "session", "window_name", "command",
                               "frozen", "shadow_target"), parts)))
    return panes


def classify_panes(monitors: dict[int, dict], panes_by_socket: dict[str, list[dict] | None]
                   ) -> dict[int, dict]:
    """pid -> {"neighbour": frozen|live:<cmd>|none|unknown, "shadow": bool, ...}."""
    out: dict[int, dict] = {}
    for pid, mon in monitors.items():
        panes = panes_by_socket.get(mon["socket"])
        mine = None
        if panes is not None:
            mine = next((p for p in panes if p["pane"] == mon["pane"]), None)
        if mine is None:
            out[pid] = {"neighbour": "unknown", "shadow": False, "session": "", "window": ""}
            continue
        same = [p for p in panes if p["window"] == mine["window"] and p["pane"] != mine["pane"]]
        shadow = any(p["shadow_target"] for p in same)
        others = [p for p in same if not p["shadow_target"]]
        if any(p["frozen"] for p in others):
            neighbour = "frozen"
        elif others:
            neighbour = "live:" + others[0]["command"]
        else:
            neighbour = "none"
        out[pid] = {"neighbour": neighbour, "shadow": shadow, "session": mine["session"],
                    "window": mine["window"]}
    return out


def cell_of(info: dict) -> str:
    kind = info["neighbour"].split(":")[0]
    return f"{kind}/{'shadow' if info['shadow'] else 'noshadow'}"


GROUPS = {
    "frozen": lambda info: info["neighbour"] == "frozen",
    "live": lambda info: info["neighbour"].startswith("live:"),
    "shadow": lambda info: info["shadow"],
}


def group_members(grouping: dict[int, dict], eligible: set[int], group: str) -> list[int]:
    return sorted(p for p in eligible if p in grouping and GROUPS[group](grouping[p]))


CODE_ENTRY = os.path.join(".aitask-scripts", "monitor", "minimonitor_app.py")
CODE_MARGIN = 2.0       # s: start times and file times come from different clocks


def code_closure(root: str) -> list[str] | None:
    """The files a minimonitor of this checkout can import: the static import
    closure of ``minimonitor_app.py`` inside ``.aitask-scripts`` (every
    ``import`` statement, also those inside functions). None when a file of
    the closure cannot be parsed, or the entry script is missing.

    Not seen: imports made through ``importlib`` or ``__import__``.
    """
    import ast
    base = os.path.join(root, ".aitask-scripts")
    start = os.path.join(root, CODE_ENTRY)
    dirs = [os.path.join(base, "monitor"), base, os.path.join(base, "lib")]

    def resolve(name: str, only: str | None = None) -> list[str]:
        parts = name.split(".")
        for d in ([only] if only else dirs):
            out, p, ok = [], d, True
            for n, part in enumerate(parts):
                pk = os.path.join(p, part)
                if os.path.isfile(os.path.join(pk, "__init__.py")):
                    out.append(os.path.join(pk, "__init__.py"))
                    p = pk
                elif n == len(parts) - 1 and os.path.isfile(pk + ".py"):
                    out.append(pk + ".py")
                elif n < len(parts) - 1 and os.path.isdir(pk):
                    p = pk
                else:
                    ok = False
                    break
            if ok and out:
                return out
        return []

    seen: set[str] = set()
    todo = [start]
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        try:
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
        except (OSError, SyntaxError, ValueError):
            return None
        here = os.path.dirname(path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    todo += resolve(a.name)
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if node.level:
                    d = here
                    for _ in range(node.level - 1):
                        d = os.path.dirname(d)
                    if mod:
                        todo += resolve(mod, d)
                    for a in node.names:
                        todo += resolve((mod + "." if mod else "") + a.name, d)
                else:
                    todo += resolve(mod)
                    for a in node.names:
                        todo += resolve(mod + "." + a.name)
    return sorted(seen)


def code_version(root: str, cache: dict[str, dict]) -> dict:
    """The monitor code of a checkout as it is on disk right now.

    ``rev`` is a digest of the CONTENT of every file in the import closure
    (``code_closure``): two snapshots with one ``rev`` saw the same code, and
    a change of any kind (commit, checkout of an older revision, edit) gives
    another one. ``since`` is the latest modification or inode-change time
    among those files: no file of the closure has been written since. A
    process started after ``since`` (by CODE_MARGIN) loaded exactly ``rev``.
    For one started before, nothing read-only says which contents it loaded.

    ``cache`` lives for one snapshot only (several monitors share a root).
    """
    if root in cache:
        return cache[root]
    import hashlib
    files = code_closure(root)
    rev = since = None
    if files:
        digest = hashlib.sha256()
        since = 0.0
        try:
            for path in files:
                st = os.stat(path)
                since = max(since, st.st_mtime, st.st_ctime)
                with open(path, "rb") as fh:
                    body = fh.read()
                digest.update(os.path.relpath(path, root).encode() + b"\0"
                              + hashlib.sha256(body).digest())
            rev = digest.hexdigest()[:16]
        except OSError:
            rev = since = None
    try:
        res = subprocess.run(["git", "-C", root, "rev-parse", "HEAD"], capture_output=True,
                             text=True, timeout=20, check=False)
        head = res.stdout.strip() if res.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        head = ""
    cache[root] = {"head": head, "rev": rev, "since": since,
                   "files": len(files) if files else 0}
    return cache[root]


def code_ambiguous(started: float, ver: dict) -> bool:
    """True unless the process provably loaded ``ver["rev"]``: it started at
    least CODE_MARGIN after the last write to any file of the closure."""
    return ver["rev"] is None or ver["since"] is None or started < ver["since"] + CODE_MARGIN


def snapshot(with_groups: bool = True) -> dict:
    """Subscription state of every monitor, and its grouping when asked."""
    monitors = list_monitors()
    servers = list_status_servers()
    sub = subscription_states(monitors, servers, run_ss())
    snap: dict = {"t": time.time(), "sub": {str(p): [s["state"], s["inode"]]
                                             for p, s in sub.items()}}
    if not with_groups:
        return snap
    panes = {sock: list_panes(sock) for sock in {m["socket"] for m in monitors.values()}}
    grouping = classify_panes(monitors, panes)
    btime = boot_time()
    cache: dict[str, dict] = {}             # per snapshot: never carried over
    mons = {}
    for pid, mon in monitors.items():
        ver = code_version(mon["root"], cache)
        started = btime + (mon["start"] or 0) / HZ
        stale = code_ambiguous(started, ver)
        mons[str(pid)] = {
            "start": mon["start"], "project": mon["project"], "root": mon["root"],
            "args": mon["args"], **grouping[pid], "cell": cell_of(grouping[pid]),
            "code_rev": ver["rev"], "code_ambiguous": stale,
        }
    snap["monitors"] = mons
    snap["versions"] = {root: cache[root] for root in {m["root"] for m in monitors.values()}}
    snap["servers"] = {str(p): s for p, s in servers.items()}
    return snap


# --------------------------------------------------------------------------
# Sizes and assignment (pure)
# --------------------------------------------------------------------------

def eligible_pids(sub_snapshots: list[dict]) -> set[int]:
    """Monitors subscribed at each of the latest ELIGIBLE_SNAPSHOTS snapshots."""
    last = sub_snapshots[-ELIGIBLE_SNAPSHOTS:]
    if len(last) < ELIGIBLE_SNAPSHOTS:
        return set()
    pids = None
    for snap in last:
        here = {int(p) for p, (state, _inode) in snap["sub"].items() if state == SUBSCRIBED}
        pids = here if pids is None else pids & here
    return pids or set()


def window_plan(n: int) -> list[int]:
    """Sizes of the capture windows a group of n monitors allows."""
    if n < MIN_GROUP:
        return []
    first = min(MAX_SAMPLED, n // 2)
    left = n - first
    second = min(MAX_SAMPLED, left // 2) if left >= MIN_GROUP else 0
    # the second window draws from monitors not sampled before, and still
    # needs MIN_SIDE controls among the whole group outside its own sample
    return [first] + ([second] if second >= MIN_SIDE else [])


def plan_sizes(monitors: dict[str, dict], eligible: set[int], states: dict[int, str]) -> dict:
    """Per project: counts, cells, groups with their windows, infeasible list."""
    out: dict = {}
    for project in sorted({m["project"] for m in monitors.values()}):
        pids = [int(p) for p, m in monitors.items() if m["project"] == project]
        elig = [p for p in pids if p in eligible]
        grouping = {p: monitors[str(p)] for p in elig}
        cells: dict[str, int] = {}
        for p in elig:
            cells[monitors[str(p)]["cell"]] = cells.get(monitors[str(p)]["cell"], 0) + 1
        groups, infeasible = {}, []
        for name in GROUPS:
            members = group_members(grouping, set(elig), name)
            windows = window_plan(len(members))
            groups[name] = {"n": len(members), "windows": windows}
            if not windows and members:
                infeasible.append(f"{name} ({len(members)} monitors, needs {MIN_GROUP})")
        not_elig: dict[str, int] = {}
        for p in pids:
            if p not in eligible:
                state = states.get(p, UNVERIFIED)
                state = "subscribed, not yet at 4 snapshots" if state == SUBSCRIBED else state
                not_elig[state] = not_elig.get(state, 0) + 1
        out[project] = {"total": len(pids), "eligible": len(elig), "not_eligible": not_elig,
                        "cells": cells, "groups": groups, "infeasible": infeasible}
    return out


def make_assignment(monitors: dict[str, dict], eligible: set[int], project: str, group: str,
                    seed: int, already_sampled: set[int]) -> dict:
    """One capture's sampled set and each group's controls.

    The sampled monitors are drawn from ``group`` (stratified by cell, seeded),
    leaving out monitors sampled in an earlier window of that group. Controls
    of any group are its eligible members outside the whole sampled set.
    Raises ValueError naming the group when a side falls below MIN_SIDE.
    """
    in_project = {p for p in eligible
                  if str(p) in monitors and monitors[str(p)]["project"] == project}
    # A monitor started before the last write to its checkout's monitor code may
    # run other code than its group (which one cannot be told): neither sampled
    # nor a control. All others of one project share one revision by construction.
    older = sorted(p for p in in_project
                   if monitors[str(p)].get("code_ambiguous", True)
                   or not monitors[str(p)].get("code_rev"))
    proven = in_project - set(older)
    # One capture compares monitors of ONE code revision. A project can span
    # several checkouts (worktrees) with different revisions: the revision of
    # the requested group's largest set is taken, every other monitor is left
    # out, and the report holds each block to this revision.
    by_rev: dict[str, set[int]] = {}
    for p in proven:
        by_rev.setdefault(monitors[str(p)]["code_rev"], set()).add(p)
    if not by_rev:
        raise ValueError(f"group {group}: no monitor of project {project} has a proven "
                         f"code revision")
    sizes_ = {r: len(group_members({p: monitors[str(p)] for p in ps}, ps, group))
              for r, ps in by_rev.items()}
    revision = min(by_rev, key=lambda r: (-sizes_[r], r))
    elig = by_rev[revision]
    other_rev = sorted(proven - elig)
    grouping = {p: monitors[str(p)] for p in elig}
    members = group_members(grouping, elig, group)
    if len(members) < MIN_GROUP:
        raise ValueError(f"group {group}: {len(members)} eligible monitors, needs {MIN_GROUP}")
    pool = [p for p in members if p not in already_sampled]
    size = min(MAX_SAMPLED, len(members) // 2, len(pool))
    if size < MIN_SIDE:
        raise ValueError(f"group {group}: only {size} monitors left to sample, needs {MIN_SIDE}")
    rng = random.Random(seed)
    by_cell: dict[str, list[int]] = {}
    for p in pool:
        by_cell.setdefault(monitors[str(p)]["cell"], []).append(p)
    quota = {c: size * len(v) / len(pool) for c, v in by_cell.items()}
    take = {c: int(q) for c, q in quota.items()}
    for c in sorted(quota, key=lambda c: (-(quota[c] - take[c]), c))[: size - sum(take.values())]:
        take[c] += 1
    sampled: list[int] = []
    for c in sorted(by_cell):
        picks = sorted(by_cell[c])
        rng.shuffle(picks)
        sampled += picks[: take[c]]
    sampled.sort()
    counts = {}
    for name in GROUPS:
        gm = group_members(grouping, elig, name)
        s = [p for p in gm if p in sampled]
        c = [p for p in gm if p not in sampled]
        counts[name] = {"sampled": s, "controls": c,
                        "usable": len(s) >= MIN_SIDE and len(c) >= MIN_SIDE}
    if not counts[group]["usable"]:
        raise ValueError(f"group {group}: {len(counts[group]['sampled'])} sampled and "
                         f"{len(counts[group]['controls'])} controls, needs {MIN_SIDE} of each")
    return {"project": project, "group": group, "seed": seed, "sampled": sampled,
            "groups": counts, "older_code": older,
            "revision": revision, "other_revision": other_rev,
            "identity": {str(p): monitors[str(p)]["start"] for p in elig}}


# --------------------------------------------------------------------------
# Recorder
# --------------------------------------------------------------------------

def read_series(directory: str, kinds: tuple[str, ...] = ("cpu", "sub", "groups"),
                since: float = 0.0) -> list[dict]:
    path = os.path.join(directory, "series.jsonl")
    out = []
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue          # a line being written, or cut by a kill
                if rec.get("k") in kinds and rec.get("t", 0) >= since:
                    out.append(rec)
    except OSError:
        pass
    return out


def record(directory: str, hours: float, here_root: str) -> None:
    os.makedirs(directory, exist_ok=True)
    pid_path = os.path.join(directory, "recorder.pid")
    with open(pid_path, "w", encoding="utf-8") as fh:
        fh.write(f"{os.getpid()} {starttime(os.getpid())}\n")
    series = open(os.path.join(directory, "series.jsonl"), "a", encoding="utf-8")
    end = time.time() + hours * 3600
    tick = 0
    recent: list[tuple[float, dict]] = []       # (t, {pid: (start, own CPU ns)})
    ledgers: dict[tuple[int, int], WorkerLedger] = {}
    epoch = int(time.time())                    # counters restart with the recorder
    nxt = time.monotonic()
    try:
        while time.time() < end:
            now = time.time()
            monitors = list_monitors()
            cpu = {}
            for pid, mon in monitors.items():
                tc = thread_cpu(pid)
                if tc:
                    led = ledgers.setdefault((pid, mon["start"]), WorkerLedger())
                    w_run, w_wait, lost = led.update(tc["threads"])
                    # [start, main run, main wait, other threads run, wait, threads,
                    #  threads lost so far, recorder epoch]
                    cpu[str(pid)] = [mon["start"], *tc["main"], w_run, w_wait, tc["n"],
                                     lost, epoch]
            for key in [k for k in ledgers if k[0] not in monitors]:
                del ledgers[key]
            load = (_read("/proc/loadavg") or "0").split()[0]
            series.write(json.dumps({"k": "cpu", "t": now, "load": float(load), "m": cpu},
                                    separators=(",", ":")) + "\n")
            if tick % 3 == 0:
                snap = snapshot(with_groups=(tick % 12 == 0))
                snap["k"] = "groups" if "monitors" in snap else "sub"
                series.write(json.dumps(snap, separators=(",", ":")) + "\n")
            series.flush()
            mine = {p: (v[0], v[1] + v[3], v[6]) for p, v in cpu.items()
                    if monitors[int(p)]["root"] == here_root}
            if mine:
                recent.append((now, mine))
                recent = [r for r in recent if r[0] >= now - 65]
                if len(recent) >= 12 and recent[-1][0] - recent[0][0] >= 55:
                    rate = matched_rate(recent[0][1], recent[-1][1],
                                        recent[-1][0] - recent[0][0])
                    if rate is not None and rate >= BUSY_RATE:
                        with open(os.path.join(directory, "busy.flag"), "w",
                                  encoding="utf-8") as fh:
                            fh.write(f"{now} {rate:.3f}\n")
            tick += 1
            nxt += 5.0
            delay = nxt - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                nxt = time.monotonic()
    finally:
        series.close()
        try:
            os.unlink(pid_path)
        except OSError:
            pass


def recorder_pid(directory: str) -> int | None:
    raw = _read(os.path.join(directory, "recorder.pid"))
    if not raw:
        return None
    try:
        pid, start = (int(x) for x in raw.split())
    except ValueError:
        return None
    return pid if starttime(pid) == start else None


def detach() -> None:
    if os.fork():
        os._exit(0)
    os.setsid()
    if os.fork():
        os._exit(0)
    devnull = os.open(os.devnull, os.O_RDWR)
    for fd in (0, 1, 2):
        os.dup2(devnull, fd)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def latest(directory: str) -> tuple[dict | None, list[dict]]:
    recs = read_series(directory, ("sub", "groups"), since=time.time() - 600)
    groups = [r for r in recs if r["k"] == "groups"]
    return (groups[-1] if groups else None), recs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", default=DEFAULT_DIR)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("--hours", type=float, default=12.0)
    r.add_argument("--detach", action="store_true")
    sub.add_parser("groups")
    sub.add_parser("sizes")
    sub.add_parser("stop")
    a = sub.add_parser("assign")
    a.add_argument("--project", required=True)
    a.add_argument("--group", required=True, choices=sorted(GROUPS))
    a.add_argument("--label", required=True)
    a.add_argument("--seed", type=int, required=True)
    args = ap.parse_args(argv)

    if args.cmd == "record":
        if recorder_pid(args.dir):
            print(f"recorder already running (pid {recorder_pid(args.dir)})", file=sys.stderr)
            return 1
        root = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                             "..", "..", ".."))
        if args.detach:
            detach()
        record(args.dir, args.hours, root)
        return 0
    if args.cmd == "stop":
        pid = recorder_pid(args.dir)
        if not pid:
            print("no recorder running")
            return 0
        os.kill(pid, signal.SIGTERM)       # our own recorder, identified by pid + start time
        print(f"stopped recorder {pid}")
        return 0
    if args.cmd == "groups":
        json.dump(snapshot(), sys.stdout, indent=1)
        print()
        return 0

    groups, recs = latest(args.dir)
    if groups is None or len(recs) < ELIGIBLE_SNAPSHOTS:
        print("needs a running recorder with at least 4 recent snapshots "
              "(live_series.py record --detach)", file=sys.stderr)
        return 1
    fresh = snapshot()                      # the grouping as it is now
    monitors = fresh["monitors"]
    eligible = eligible_pids(recs + [fresh])
    states = {int(p): s[0] for p, s in fresh["sub"].items()}
    if args.cmd == "sizes":
        older = {int(p) for p, m in monitors.items() if m.get("code_ambiguous")}
        if older & eligible:
            print(f"not eligible, code revision ambiguous (started before the last write to "
                  f"the checkout's monitor code): {len(older & eligible)} monitors "
                  f"{sorted(older & eligible)}")
            for root, ver in fresh["versions"].items():
                when = (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ver["since"]))
                        if ver["since"] else "unknown")
                print(f"  {root}: revision {ver['rev']}, {ver['files']} files, last write {when}")
        eligible = eligible - older
        states = {p: ("code revision ambiguous" if p in older else st)
                  for p, st in states.items()}
        plan = plan_sizes(monitors, eligible, states)
        for project, info in plan.items():
            print(f"{project}: {info['total']} monitors, {info['eligible']} subscribed and "
                  f"eligible; not eligible: {info['not_eligible'] or 'none'}")
            print(f"  cells: {info['cells']}")
            for name, g in info["groups"].items():
                wins = ", ".join(str(w) for w in g["windows"]) or "none"
                print(f"  group {name}: {g['n']} monitors; windows of: {wins}")
            print(f"  infeasible for a cause split: {'; '.join(info['infeasible']) or 'none'}")
        return 0
    # assign
    already: set[int] = set()
    for name in sorted(os.listdir(args.dir)):
        if name.startswith("assign_") and name.endswith(".json"):
            with open(os.path.join(args.dir, name), encoding="utf-8") as fh:
                old = json.load(fh)
            if old["project"] == args.project and old["group"] == args.group:
                already |= {p for p in old["sampled"]
                            if str(p) in monitors and monitors[str(p)]["start"]
                            == old["identity"].get(str(p))}
    try:
        res = make_assignment(monitors, eligible, args.project, args.group, args.seed, already)
    except ValueError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    res.update({"label": args.label, "t": time.time(),
                "cells": {str(p): monitors[str(p)]["cell"] for p in res["sampled"]}})
    with open(os.path.join(args.dir, f"assign_{args.label}.json"), "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1)
    if res["older_code"]:
        print(f"left out, code revision ambiguous (started before the last write to the "
              f"checkout's monitor code): {res['older_code']}")
    print(f"code revision of this capture: {res['revision']} (sampled monitors and controls "
          f"alike)")
    if res["other_revision"]:
        print(f"left out, proven to run another code revision: {res['other_revision']}")
    for name, g in res["groups"].items():
        print(f"group {name}: {len(g['sampled'])} sampled, {len(g['controls'])} controls"
              f"{'' if g['usable'] else '  (not usable: fewer than 5 on a side)'}")
    # pid:start — the capture refuses a pid that is no longer this process
    print("--pids " + ",".join(f"{p}:{res['identity'][str(p)]}" for p in res["sampled"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
