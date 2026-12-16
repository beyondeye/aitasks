#!/usr/bin/env python3
"""Launch minimonitor with counters and ablation switches (t2437).

Started by ``bench.py`` in place of ``minimonitor_app.py``. It imports the
scratch project's own copy of the app, wraps named functions from outside (no
file under ``.aitask-scripts/`` is edited) and calls ``main()``.

Environment:
  MM_PROBE_PROJ      scratch project root (required)
  MM_PROBE_OUT       directory for ``<pid>.jsonl`` (cumulative counters, one
                     line per ~10 s and one at exit)
  MM_PROBE_COUNTERS  "1" = count and time; "0" = wrap nothing but ablations
  MM_ABL             comma-separated ablation switches, see ``ABLATIONS``
  MM_PROBE_CHECK     "1" = resolve every patch site, print OK and exit

Every patch site is resolved at start, in every mode. A missing one is a hard
failure (exit 3): a rename can never produce silent zeros.
"""
from __future__ import annotations

import atexit
import inspect
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent

ABLATIONS = {
    "a1": "completed set read from the server's published set, not re-derived",
    "a2": "no per-tick GateSummaryCache.clear()",
    "a3f": "no per-tick shared-filter read (tmux show-options fork)",
    "a3k": "no per-tick shared key-hint read (tmux show-options fork)",
    "a3w": "own-window list-panes only until it first succeeds",
    "a3c": "no auto-close list-panes check",
    "a3s": "no per-tick shadow lookup (list-panes -a in the maintenance worker)",
    "a3": "a3f + a3k + a3w + a3c + a3s",
    "a4": "no pane-cache reseed after a delta that changed nothing but idle time",
    "a5a": "redraw-only skip: display-only results reused on an eligible tick",
    "a5b": "whole refresh skipped on an eligible tick (broad upper bound)",
    "a8": "server side (srv_probe.py): no worst-case snapshot build + encode per commit",
    "a9": "client tick interval 6 s instead of 3 s",
    "a10": "status badge elapsed time in whole minutes from 60 s (not every second up to 999 s)",
    "a11": "timer tick skipped while the followed agent is frozen, after the first full refresh "
           "(upper bound for frozen-window dormancy: no visibility check, no upkeep)",
    "a12": "reduced tick proxy beside a frozen agent: 9 of every 10 eligible ticks run only the "
           "two shared-option read kicks and the own-window listing (t2445 small D1)",
    "r1": "server side (srv_probe.py): no per-tick shared-option reads and no `options` "
          "member, so the client polls on its timer (the matched pre-t2522 producer + client)",
    "r1c": "client side: the stream's `options` sample is ignored (always unknown), so the "
           "client polls on its timer while the server still reads and sends it (t2522)",
}

#: Pane-record members that change without anything on screen changing.
IDLE_ONLY = frozenset({"idle_seconds", "last_change"})

#: MiniMonitorApp methods timed with counters on. (name, is_async)
APP_SITES = (
    ("_refresh_data", True), ("_kick_shared_filter_read", False),
    ("_update_own_window_info", True), ("_check_auto_close", True),
    ("_publish_parked_agents", False), ("_refresh_marks", False),
    ("_project_snapshots", False), ("_kick_frozen_sitrep", False),
    ("_compute_completed_panes", False), ("_maybe_build_own_agent_panel", True),
    ("_refresh_own_live_state", False), ("_build_list_entries", False),
    ("_plan_in_place_list_update", False), ("_apply_list_updates", False),
    ("_rebuild_pane_list", True), ("_dispatch_refresh_maintenance", False),
    ("_agent_card_text", False), ("_find_own_agent_snapshot", False),
    ("_rebuild_session_bar", False),
)


def die(msg: str) -> None:
    sys.stderr.write(f"mm_probe: {msg}\n")
    sys.exit(3)


class Probe:
    def __init__(self) -> None:
        self.c: dict[str, list] = {}          # label -> [calls, wall_s, cpu_s]
        self.n: dict[str, float] = {}         # plain counters
        self.hist: dict[str, int] = {}        # delta patch key-sets
        self.forks: dict[str, int] = {}
        self.lat_apply: list[float] = []
        self.lat_render: list[float] = []
        self.pending: list[float] = []        # emission epochs awaiting a render
        self.pending_idle_only = True         # all deltas since last render idle-only?
        self.deltas_since_render = 0
        self.last_delta_idle_only = False
        self.modes: dict[str, int] = {}
        self.mode_changes: list = []
        self.last_mode = None
        self.own_lookups: list = []
        self.out = None
        self.last_flush = time.monotonic()

    def bump(self, key: str, by: float = 1) -> None:
        self.n[key] = self.n.get(key, 0) + by

    def flush(self, final: bool = False) -> None:
        if self.out is None:
            return
        t = os.times()
        rec = {"t": time.time(), "pid": os.getpid(), "final": final,
               "proc_cpu_s": t.user + t.system, "child_cpu_s": t.children_user + t.children_system,
               "timers": {k: [v[0], round(v[1], 5), round(v[2], 5)] for k, v in self.c.items()},
               "counts": self.n, "delta_keysets": self.hist, "forks": self.forks,
               "modes": self.modes, "mode_changes": self.mode_changes,
               "lat_apply": _summ(self.lat_apply), "lat_render": _summ(self.lat_render),
               "own_lookups": self.own_lookups[-40:]}
        with open(self.out, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
        self.last_flush = time.monotonic()


def _summ(xs: list[float]) -> dict:
    if not xs:
        return {"n": 0}
    s = sorted(xs)
    return {"n": len(s), "mean": round(sum(s) / len(s), 3), "p50": round(s[len(s) // 2], 3),
            "max": round(s[-1], 3), "last": round(xs[-1], 3)}


P = Probe()


def resolve(owner, name: str):
    try:
        static = inspect.getattr_static(owner, name)
    except AttributeError:
        die(f"patch site missing: {getattr(owner, '__name__', owner)}.{name}")
    return static, getattr(owner, name)


def timed(owner, name: str, is_async: bool, label: str | None = None) -> None:
    static, orig = resolve(owner, name)
    label = label or name
    slot = P.c.setdefault(label, [0, 0.0, 0.0])
    if is_async:
        async def wrapper(*a, **k):
            w0, c0 = time.perf_counter(), time.thread_time()
            try:
                return await orig(*a, **k)
            finally:
                slot[0] += 1
                slot[1] += time.perf_counter() - w0
                slot[2] += time.thread_time() - c0   # includes interleaved tasks
    else:
        def wrapper(*a, **k):
            w0, c0 = time.perf_counter(), time.thread_time()
            try:
                return orig(*a, **k)
            finally:
                slot[0] += 1
                slot[1] += time.perf_counter() - w0
                slot[2] += time.thread_time() - c0
    wrapper.__name__ = name
    setattr(owner, name, staticmethod(wrapper) if isinstance(static, staticmethod) else wrapper)


def fork_label(argv) -> str:
    try:
        args = [os.fsdecode(a) for a in (argv if isinstance(argv, (list, tuple)) else [argv])]
    except Exception:  # noqa: BLE001
        return "?"
    if not args:
        return "?"
    base = os.path.basename(args[0])
    if base == "tmux":
        i = 1
        while i < len(args) and args[i].startswith("-"):
            i += 2 if args[i] in ("-L", "-S", "-f", "-T") else 1
        return "tmux " + (args[i] if i < len(args) else "?")
    for a in args[:4]:
        b = os.path.basename(a)
        if b.endswith((".sh", ".py")):
            verb = next((x for x in args[args.index(a) + 1:] if not x.startswith("-")), "")
            return f"{b} {verb}".strip()
    return base


def main() -> None:
    proj = os.environ.get("MM_PROBE_PROJ") or die("MM_PROBE_PROJ is not set")
    scripts = Path(proj) / ".aitask-scripts"
    app_py = scripts / "monitor" / "minimonitor_app.py"
    if not app_py.is_file():
        die(f"no minimonitor at {app_py}")
    counters = os.environ.get("MM_PROBE_COUNTERS", "0") == "1"
    abl = {a for a in os.environ.get("MM_ABL", "").split(",") if a}
    unknown = abl - set(ABLATIONS) - set(os.environ.get("MM_PROBE_EXTRA_SITE", "").split(","))
    if unknown:
        die(f"unknown ablation(s): {sorted(unknown)}")
    if "a3" in abl:
        abl |= {"a3f", "a3k", "a3w", "a3c", "a3s"}
    check_only = os.environ.get("MM_PROBE_CHECK") == "1"
    if os.environ.get("MM_PROBE_PTRACER") == "1":
        # Opt-in (t2484): let an unprivileged sampler of the same user read this
        # benchmark process's stacks under yama ptrace_scope=1.
        # prctl(PR_SET_PTRACER, PR_SET_PTRACER_ANY)
        import ctypes
        ctypes.CDLL(None, use_errno=True).prctl(0x59616D61, ctypes.c_ulong(-1), 0, 0, 0)

    sys.path[:0] = [str(scripts), str(scripts / "lib")]
    sys.argv = [str(app_py)] + sys.argv[1:]
    import monitor.minimonitor_app as mm
    from monitor import monitor_core as mc
    from monitor import status_client as sc
    from monitor import status_protocol as sp
    from monitor import status_server as ss
    from monitor import monitor_shared as msh
    from monitor.shared_server_option import SharedServerOption
    if Path(mm.__file__).resolve() != app_py.resolve():
        die(f"imported {mm.__file__}, expected {app_py}")
    App = mm.MiniMonitorApp

    # ---- every site, resolved before anything is patched -----------------
    sites = [(App, n) for n, _ in APP_SITES] + [
        (mc.GateSummaryCache, "clear"), (mc.GateSummaryCache, "_entry_for"),
        (mc.TaskInfoCache, "get_task_info"), (mc.TaskInfoCache, "_resolve"),
        (sc.MonitorClient, "_seed_cache"), (sc.MonitorClient, "_on_applied"),
        (sc.MonitorClient, "capture_all_async"), (sc.MonitorClient, "mode"),
        (sp.StreamState, "apply"), (sp.StreamState, "completed"), (sp, "decode"),
        (ss, "SERVER_SCRIPT"), (SharedServerOption, "kick_read"), (App, "__init__"),
        (subprocess, "Popen"), (App, "_maybe_offer_concerns"),
        (msh, "format_elapsed_compact"), (msh, "format_pane_status"),
        (sc.MonitorClient, "shared_server_option"),
        (SharedServerOption, "kick_read_if_stale"), (App, "_kick_shared_key_hints_read"),
    ]
    extra = os.environ.get("MM_PROBE_EXTRA_SITE")      # self-check hook
    if extra:
        sites.append((App, extra))
    for owner, name in sites:
        resolve(owner, name)
    if check_only:
        print(f"OK {len(sites)} patch sites resolved in {app_py}")
        return

    # The server a client auto-starts is the wrapped one, with the same switches.
    ss.SERVER_SCRIPT = HERE / "srv_probe.py"

    out_dir = os.environ.get("MM_PROBE_OUT")
    if out_dir and (counters or abl):
        # ablation runs with counters off still record their activation counts
        P.out = os.path.join(out_dir, f"{os.getpid()}.jsonl")
        atexit.register(lambda: P.flush(final=True))

    # ---- delta classification (always: the a4/a5 switches need it) --------
    orig_apply = sp.StreamState.apply

    def apply(self, msg):
        idle_only = False
        if msg.get("type") == "delta":
            panes = msg.get("panes") or {}
            keys = set()
            for patch in panes.values():
                keys |= set(patch)
            top = sorted(k for k in msg if k not in ("type", "gen", "ts", "panes"))
            idle_only = keys <= IDLE_ONLY and not top
            P.last_delta_idle_only = idle_only
            P.deltas_since_render += 1
            if not idle_only:
                P.pending_idle_only = False
            if counters:
                P.bump("deltas")
                P.bump("deltas_idle_only" if idle_only else "deltas_display_relevant")
                sig = ",".join(sorted(keys)) + ("|" + ",".join(top) if top else "")
                P.hist[sig] = P.hist.get(sig, 0) + 1
                now = time.time()
                for patch in panes.values():
                    for v in patch.values():
                        if isinstance(v, str) and "E=" in v:
                            m = re.findall(r"E=(\d{9,}\.\d+)", v)
                            if m:
                                e = float(m[-1])
                                P.lat_apply.append(now - e)
                                P.pending.append(e)
        else:
            P.last_delta_idle_only = False
            P.pending_idle_only = False
        return orig_apply(self, msg)

    sp.StreamState.apply = apply

    # ---- ablations --------------------------------------------------------
    if "a1" in abl:
        orig_cc = App._compute_completed_panes

        def completed(self):
            state = getattr(self._monitor, "_state", None)
            try:
                if state is not None and state.subscribed:
                    done = state.completed
                    P.bump("a1_server_set_used")
                    return done
            except Exception as exc:  # noqa: BLE001 - e.g. nothing held yet
                P.n["a1_error"] = repr(exc)[:200]
            P.bump("a1_fallback_local")
            return orig_cc(self)
        App._compute_completed_panes = completed
    if "a2" in abl:
        mc.GateSummaryCache.clear = lambda self: P.bump("a2_clear_skipped")
    if "a3f" in abl:
        # *a/**k: the stream listener calls it with only_if_known=True (t2522).
        App._kick_shared_filter_read = lambda self, *a, **k: P.bump("a3f_skipped")
    if "a3k" in abl:
        orig_kick = SharedServerOption.kick_read
        if "a3f" in abl:
            SharedServerOption.kick_read = lambda self: P.bump("a3k_skipped")
        else:
            # the filter share uses the same class: skip only the key-hint one
            def kick(self):
                app = getattr(mm, "_probe_app", None)
                if app is not None and self is getattr(app, "_key_hints_share", None):
                    P.bump("a3k_skipped")
                    return None
                return orig_kick(self)
            SharedServerOption.kick_read = kick
    if "r1c" in abl:
        def no_sample(self, name):
            P.bump("r1c_sample_ignored")
            return (False, "")
        sc.MonitorClient.shared_server_option = no_sample
    if "a3w" in abl:
        orig_own = App._update_own_window_info

        async def own(self):
            if getattr(self, "_probe_own_ok", False):
                P.bump("a3w_skipped")
                return True
            ok = await orig_own(self)
            self._probe_own_ok = bool(ok)
            return ok
        App._update_own_window_info = own
    if "a3c" in abl:
        async def no_close(self):
            P.bump("a3c_skipped")
        App._check_auto_close = no_close
    if "a3s" in abl:
        async def no_concerns(self):
            P.bump("a3s_skipped")
        App._maybe_offer_concerns = no_concerns
    if "a4" in abl:
        orig_seed = sc.MonitorClient._seed_cache

        def seed(self):
            if P.last_delta_idle_only:
                P.bump("a4_seed_skipped")
                return None
            P.bump("a4_seed_run")
            return orig_seed(self)
        sc.MonitorClient._seed_cache = seed
    if "a10" in abl:
        orig_fmt = msh.format_elapsed_compact

        # format_pane_status looks the helper up in its own module at call time
        msh.format_elapsed_compact = lambda seconds: (
            f"{int(max(0.0, seconds))}s" if seconds < 60 else
            (f"{int(seconds) // 60}m" if seconds <= 999 else orig_fmt(seconds)))
    if "a9" in abl:
        orig_init = App.__init__

        def init(self, *a, **k):
            k["refresh_seconds"] = 6
            orig_init(self, *a, **k)
        App.__init__ = init

    def eligible(self) -> bool:
        """Nothing this view displays changed since the last rendered tick:
        at least one delta arrived, all were idle-only, and a first render
        happened. (Local inputs — marks, filter, task files — do not change in
        the benchmark workload, so they are not part of the test here.)"""
        return (getattr(self, "_probe_rendered", 0) >= 2 and P.deltas_since_render > 0
                and P.pending_idle_only)

    if "a5a" in abl:
        for name, is_async in (("_compute_completed_panes", False), ("_build_list_entries", False),
                               ("_refresh_own_live_state", False)):
            def make(orig, name):
                def reuse(self):
                    if getattr(self, "_probe_skip_tick", False) and name in self._probe_prev:
                        P.bump(f"a5a_reused{name}")
                        return self._probe_prev[name]
                    val = orig(self)
                    self._probe_prev[name] = val
                    return val
                return reuse
            setattr(App, name, make(getattr(App, name), name))

    # ---- counters ---------------------------------------------------------
    if counters:
        for name, is_async in APP_SITES:
            if name != "_refresh_data":
                timed(App, name, is_async)
        timed(mc.GateSummaryCache, "_entry_for", False, "gate._entry_for")
        timed(mc.TaskInfoCache, "get_task_info", False, "task.get_task_info")
        timed(mc.TaskInfoCache, "_resolve", False, "task._resolve")
        timed(sc.MonitorClient, "_seed_cache", False, "client._seed_cache")
        timed(sc.MonitorClient, "_on_applied", False, "client._on_applied")
        timed(sc.MonitorClient, "capture_all_async", True, "client.capture_all_async")
        timed(sp.StreamState, "apply", False, "state.apply")
        orig_decode = sp.decode

        def decode(line, **k):
            P.bump("decoded_bytes", len(line))
            P.bump("decoded_msgs")
            c0 = time.thread_time()
            try:
                return orig_decode(line, **k)
            finally:
                P.bump("decode_cpu_s", time.thread_time() - c0)
        sp.decode = decode

        class CountingPopen(subprocess.Popen):
            def __init__(self, args, *a, **k):
                label = fork_label(args)
                P.forks[label] = P.forks.get(label, 0) + 1
                super().__init__(args, *a, **k)
        subprocess.Popen = CountingPopen

    # ---- the tick ---------------------------------------------------------
    orig_refresh = App._refresh_data
    tick_slot = P.c.setdefault("_refresh_data", [0, 0.0, 0.0])

    def flush_if_due() -> None:
        # The same 10 s check the wrapper's `finally` runs, for the early
        # returns below: without it a run of skipped ticks persists no record.
        if P.out and time.monotonic() - P.last_flush >= 10.0:
            P.flush()

    async def refresh(self, *a, **k):
        mm._probe_app = self
        if not hasattr(self, "_probe_prev"):
            self._probe_prev = {}
        timer_tick = k.get("scan") is False and not k.get("_request_scan")
        can_skip = timer_tick and eligible(self)
        # a11 (t2445): exactly the conditions its skip uses, counted whatever
        # the switches, so activation is visible apart from the CPU it saves.
        frozen_eligible = (timer_tick
                           and getattr(self, "_own_frozen_state", None) is not None
                           and getattr(self, "_probe_rendered", 0) >= 1)
        if counters or abl:
            P.bump("ticks")
            if timer_tick:
                P.bump("ticks_timer")
            if can_skip:
                P.bump("ticks_eligible")
            if frozen_eligible:
                P.bump("ticks_eligible_frozen")
        # a12 (t2445): what a reduced tick would still do, on 9 of every 10
        # eligible ticks: both shared-option read kicks and the own-window
        # listing with its withdraw-then-confirm. The 10th falls through to the
        # full refresh. Checked before a11 and a5b (one switch per tick).
        if frozen_eligible and "a12" in abl:
            self._probe_a12 = getattr(self, "_probe_a12", 0) + 1
            if self._probe_a12 % 10:
                P.bump("ticks_reduced")
                self._own_identity_confirmed = False
                self._kick_shared_filter_read()
                self._key_hints_share.kick_read()
                self._own_identity_confirmed = await self._update_own_window_info()
                flush_if_due()
                return None
        # a11 before a5b, so a combined arm attributes each skipped tick to one switch.
        if frozen_eligible and "a11" in abl:
            P.bump("ticks_skipped_frozen")
            flush_if_due()
            return None
        if can_skip and "a5b" in abl:
            P.bump("ticks_skipped_whole")
            P.deltas_since_render = 0
            flush_if_due()
            return None
        self._probe_skip_tick = bool(can_skip and "a5a" in abl)
        if self._probe_skip_tick:
            P.bump("ticks_skipped_redraw")
        w0, c0 = time.perf_counter(), time.thread_time()
        try:
            return await orig_refresh(self, *a, **k)
        finally:
            self._probe_skip_tick = False
            self._probe_rendered = getattr(self, "_probe_rendered", 0) + 1
            P.deltas_since_render = 0
            P.pending_idle_only = True
            if counters:
                tick_slot[0] += 1
                tick_slot[1] += time.perf_counter() - w0
                tick_slot[2] += time.thread_time() - c0
                now = time.time()
                for e in P.pending:
                    P.lat_render.append(now - e)
                P.pending.clear()
                mon = getattr(self, "_monitor", None)
                mode = getattr(getattr(mon, "mode", None), "value", "none")
                P.modes[mode] = P.modes.get(mode, 0) + 1
                if mode != P.last_mode:
                    P.mode_changes.append([round(now, 2), mode])
                    P.last_mode = mode
            flush_if_due()

    App._refresh_data = refresh

    if counters:
        # Which pane the background lookup inspects (the a5a pane-change check).
        orig_find = App._find_own_agent_snapshot

        def find(self, *a, **k):
            snap = orig_find(self, *a, **k)
            pid = getattr(getattr(snap, "pane", None), "pane_id", None)
            if not P.own_lookups or P.own_lookups[-1][1] != pid:
                P.own_lookups.append([round(time.time(), 2), pid])
            return snap
        App._find_own_agent_snapshot = find

    mm.main()


if __name__ == "__main__":
    main()
