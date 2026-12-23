#!/usr/bin/env python3
"""Report and self-test for the live burst capture of t2484.

    python live_stacks.py report --capture w1.capture.json --assign assign_w1.json
    python live_stacks.py report --capture bench.capture.json          # bench / fixture
    python live_stacks.py --selftest [--quick]

Unprivileged. The capture itself is made by ``live_capture.py``; the recorder
lines and the sampled/control assignment come from ``live_series.py``.

Levels of evidence, kept apart in every table (results_t2484.md explains them):

* **measured**: CPU per thread role (``schedstat``) and the body, gap and wait
  of every observed burst;
* **estimated**: the CPU of a class = burst body x the share of the burst's
  stack reads in that class, with sensitivity bounds. Resting on two
  assumptions: read instants do not depend on the target, and a read reports
  the class active at that instant;
* **sample mix**: how the reads of a class divide among cause rows. Never CPU.
"""
from __future__ import annotations

import argparse
import asyncio
import ctypes
import json
import math
import os
import random
import statistics
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import live_series as ls  # noqa: E402

CAPTURE = os.path.join(HERE, "live_capture.py")
SYSTEM_PYTHON = "/usr/bin/python3"

# thresholds fixed by the plan
MIN_READS_CLASS = 200
MIN_READS_ROW = 50
MIN_MONITORS = 5
MIN_BLOCKS = 3
MIN_CYCLES = 3
SPARSE_SLOTS = 3.0
EFFECT_LIMIT = 10.0          # % of the control OFF rate
RESOLUTION_LIMIT = 5.0       # %
MIN_REPLAYS = 6
REPLAY_WINDOW = 6 * 3600.0
WAIT_MARGIN = 0.03
MIN_D = 50
RS_RATE = 0.70
RS_INTERVAL = 0.95
RS_CROWD = 0.80
HIST_RATE, HIST_LOAD, HIST_MONITORS = 1.3, (14.0, 36.0), 70

AMBIGUOUS = "(ambiguous bursts)"
LOOP_CLASS = "event loop, callbacks, Textual internals"


# ===========================================================================
# Stack classification
# ===========================================================================

# What a read holds (live_capture.py), and why classes are decided this way:
#
# * the unwinder returns only the innermost run of Python frames: the chain is
#   cut wherever C code called back into Python (``map``, ``sorted(key=)``,
#   a class call reaching ``__init__``, a generator resumed from C, an asyncio
#   callback). So a stack often lacks the frame that started the work;
# * for the main thread the capture also reads the asyncio task that is
#   running and its coroutine chain, which is not cut and names the timer,
#   worker or message pump the work belongs to.
#
# A read whose class cannot be decided from either is counted as "class
# unknown": it is added to every class's upper bound, like an unread stack.

TASK_UNREAD, TASK_NONE = -1, -2
UNKNOWN_CUT = "stack cut, no task"
UNKNOWN_TASKFAIL = "task unread, stack cut"
UNKNOWN_UNREAD = "unread"

#: no framework frame and no task: roots that are the event loop or Textual
#: itself. Anything else is a cut stack of unknown class.
LOOP_ROOTS = {
    ("app.py", "App.run.<locals>.run_app"), ("screen.py", "Screen._on_timer_update"),
    ("message_pump.py", "MessagePump._process_messages"),
    ("message_pump.py", "MessagePump._process_messages_loop"),
    ("worker.py", "Worker._run"), ("timer.py", "Timer._run_timer"),
}


def _short(frame) -> str:
    return frame[0].rsplit("/", 1)[-1] + ":" + frame[1]


def fw_frames(frames, is_framework):
    """(trigger, nearest): outermost and innermost framework frame of a
    leaf-first frame list, or (None, None). Module-level frames never count."""
    hits = [f for f in frames if is_framework(f[0]) and f[1] != "<module>"]
    return (hits[-1], hits[0]) if hits else (None, None)


def leaf_kind(frames, is_framework) -> str:
    filename = frames[0][0] if frames else ""
    if not frames:
        return "leaf unread"
    if is_framework(filename):
        return "framework"
    for needle, kind in (("/json/", "json"), ("/textual/", "textual"), ("/rich/", "rich"),
                         ("/asyncio/", "asyncio"), ("/subprocess.py", "subprocess / os"),
                         ("/selectors.py", "subprocess / os"), ("/os.py", "subprocess / os"),
                         ("posixpath", "subprocess / os")):
        if needle in filename:
            return kind
    return "other stdlib"


def live_is_framework(filename: str) -> bool:
    return "/.aitask-scripts/" in filename


#: trigger function (suffix of the qualified name) -> class. First match wins.
#: Frozen against real stacks from the isolated benchmark (results_t2484.md).
TICK = "refresh tick (timer)"
LIVE_CLASSES: list[tuple[str, str]] = [
    ("_tick_refresh", TICK),
    ("_refresh_data", "refresh outside the timer (call_later)"),
    ("_reader_loop", "stream update from the status server"),
    ("_on_applied", "stream update from the status server"),
    ("_resync", "stream update from the status server"),
    ("_ping_loop", "status client: ping"),
    ("_reconnect_loop", "status client: reconnect"),
    ("SharedServerOption._read", "shared filter read (worker task)"),
    ("_maintenance", "refresh maintenance (worker task)"),
    ("FrozenSitrepPass._run", "frozen-sitrep pass (worker task)"),
    ("_refresh_short_mode", "short-mode refresh (message handler)"),
    ("_set_shadow_stale_banner", "shadow stale banner (worker task)"),
    ("run_async", "tmux query (worker task)"),
    ("run_async_via_control", "tmux query (worker task)"),
    ("main", LOOP_CLASS),
]

#: task name prefix -> class, for a running task with no framework frame.
LIVE_TASKS: list[tuple[str, str]] = [
    ("screen_update", "layout and painting (screen update task)"),
    ("message pump", "Textual message handling, no framework frame"),
    ("set_interval", "timer task, no framework frame"),
    ("set_timer", "timer task, no framework frame"),
    ("Task-N", "worker or other task, no framework frame"),
]

#: nearest framework function -> cause row. First match wins.
LIVE_ROWS: list[tuple[str, str]] = [
    ("decode", "stream decode and apply"), ("StreamState.apply", "stream decode and apply"),
    ("_on_applied", "stream decode and apply"), ("_reader_loop", "stream decode and apply"),
    ("_seed_cache", "pane-cache reseed"),
    ("_project_snapshots", "session and project mapping"),
    ("get_task_info", "task and gate lookups"), ("_resolve", "task and gate lookups"),
    ("_entry_for", "task and gate lookups"), ("_file_identity", "task and gate lookups"),
    ("_ledger_content_identity", "task and gate lookups"),
    ("read_task_gate_state", "task and gate lookups"), ("parse_blocks", "task and gate lookups"),
    ("_read_frontmatter_scalar_from_text", "task and gate lookups"),
    ("_read_frontmatter_list_from_text", "task and gate lookups"),
    ("_frontmatter_text", "task and gate lookups"),
    ("compact_gate_summary", "task and gate lookups"),
    ("_format_gate_run_status_line", "task and gate lookups"),
    ("compose", "workflow phase"), ("_ledger", "workflow phase"),
    ("default_profiles_dir", "workflow phase"), ("_phase_for_snap", "workflow phase"),
    ("format_gate_phase_markup", "workflow phase"),
    ("_refresh_marks", "marks"), ("mark_key", "marks"), ("_mark_kind", "marks"),
    ("_stat_stamp", "marks"), ("MarksView.refresh", "marks"),
    ("_strict_root_for_snap", "marks"),
    ("_compute_completed_panes", "completed set"),
    ("_build_list_entries", "list entries and card text"),
    ("append_group", "list entries and card text"),
    ("_agent_card_text", "list entries and card text"),
    ("_fits_width", "list entries and card text"), ("_name_room", "list entries and card text"),
    ("_row_name", "list entries and card text"), ("_display_name", "list entries and card text"),
    ("format_elapsed_compact", "list entries and card text"),
    ("format_pane_status", "list entries and card text"),
    ("_plan_in_place_list_update", "list diff and widget update"),
    ("_apply_list_updates", "list diff and widget update"),
    ("_rebuild_pane_list", "list diff and widget update"),
    ("_maybe_build_own_agent_panel", "own-agent panel"),
    ("_refresh_own_live_state", "own-agent panel"),
    ("_find_own_agent_snapshot", "own-agent panel"),
    ("_update_own_window_info", "own-agent panel"),
    ("parse_own_window_listing", "own-agent panel"),
    ("_rebuild_session_bar", "session bar"),
    ("_refresh_short_mode", "key hints and short mode"),
    ("_sync_key_hints_text", "key hints and short mode"),
    ("render_hints", "key hints and short mode"), ("key_display", "key hints and short mode"),
    ("_render_seg", "key hints and short mode"), ("join_keys", "key hints and short mode"),
    ("_kick_shared_filter_read", "shared filter read"),
    ("kick_read", "shared filter read"), ("SharedServerOption._read", "shared filter read"),
    ("_maybe_offer_concerns", "shadow lookup, capture and concerns"),
    ("_set_shadow_stale_banner", "shadow lookup, capture and concerns"),
    ("_dispatch_refresh_maintenance", "maintenance dispatch"),
    ("_maintenance", "maintenance dispatch"),
    ("_check_auto_close", "auto-close check"),
    ("run_async", "tmux queries made by the client"),
    ("run_async_via_control", "tmux queries made by the client"),
    ("_tick_refresh", "refresh: own body"), ("_refresh_data", "refresh: own body"),
]


#: file -> cause row, for a nearest framework function LIVE_ROWS does not list.
LIVE_ROW_FILES: list[tuple[str, str]] = [
    ("gate_ledger.py", "task and gate lookups"), ("ledger_block.py", "task and gate lookups"),
    ("workflow_phase.py", "workflow phase"), ("agent_marks.py", "marks"),
    ("minimonitor_keys.py", "key hints and short mode"),
    ("tmux_exec.py", "tmux queries made by the client"),
    ("status_protocol.py", "stream decode and apply"),
    ("status_client.py", "status client, other"),
    ("shared_server_option.py", "shared filter read"),
    ("frozen_sitrep_pass.py", "frozen-sitrep kick"),
    ("frozen_sitrep.py", "frozen-sitrep kick"), ("sitrep_harvest.py", "frozen-sitrep kick"),
]

#: sites the benchmark wrapper times: (label, function suffix, spans an await)
COUNTER_SITES = [
    ("_refresh_data", "_refresh_data", True),
    ("_kick_shared_filter_read", "_kick_shared_filter_read", False),
    ("_update_own_window_info", "_update_own_window_info", True),
    ("_check_auto_close", "_check_auto_close", True),
    ("_publish_parked_agents", "_publish_parked_agents", False),
    ("_refresh_marks", "_refresh_marks", False),
    ("_project_snapshots", "_project_snapshots", False),
    ("_compute_completed_panes", "_compute_completed_panes", False),
    ("_maybe_build_own_agent_panel", "_maybe_build_own_agent_panel", True),
    ("_refresh_own_live_state", "_refresh_own_live_state", False),
    ("_build_list_entries", "_build_list_entries", False),
    ("_plan_in_place_list_update", "_plan_in_place_list_update", False),
    ("_apply_list_updates", "_apply_list_updates", False),
    ("_rebuild_pane_list", "_rebuild_pane_list", True),
    ("_dispatch_refresh_maintenance", "_dispatch_refresh_maintenance", False),
    ("_agent_card_text", "_agent_card_text", False),
    ("_find_own_agent_snapshot", "_find_own_agent_snapshot", False),
    ("_rebuild_session_bar", "_rebuild_session_bar", False),
    ("gate._entry_for", "GateSummaryCache._entry_for", False),
    ("task.get_task_info", "TaskInfoCache.get_task_info", False),
    ("task._resolve", "TaskInfoCache._resolve", False),
    ("client._seed_cache", "MonitorClient._seed_cache", False),
    ("client._on_applied", "MonitorClient._on_applied", False),
    ("state.apply", "StreamState.apply", False),
]


def _match(table, func: str, default: str) -> str:
    for suffix, name in table:
        if (func == suffix or func.endswith("." + suffix)
                or ("." + suffix + ".") in ("." + func + ".")):
            return name
    return default


def make_classifier(cap: dict, is_framework, classes, rows, tasks=(), row_files=()):
    """(burst, read) -> (class or None, row or reason, leaf kind).

    Class None means "class unknown"; the second item then says why.
    """
    stacks, task_tab = cap["stacks"], cap.get("tasks", [])
    cache: dict = {}

    def trigger_class(frames):
        trigger, _ = fw_frames(frames, is_framework)
        if trigger is None:
            return None
        return _match(classes, trigger[1], "unmapped: " + _short(trigger))

    # A timer task keeps its name for the life of the process, so a read of
    # that task with no framework frame takes the class of the task's other
    # reads when those all agree.
    by_name: dict = {}
    for burst in cap["bursts"]:
        for r in burst["reads"]:
            t = r[4] if len(r) > 4 else TASK_NONE
            if t >= 0 and task_tab[t][0].startswith("set_"):
                cls = trigger_class(task_tab[t][1])
                if cls is None and r[3] >= 0:
                    cls = trigger_class(stacks[r[3]])
                if cls is not None:
                    by_name.setdefault((burst["pid"], task_tab[t][0]), set()).add(cls)

    def classify(burst, r):
        sid = r[3]
        t = r[4] if len(r) > 4 else TASK_NONE
        key = (burst["pid"], burst["role"], sid, t)
        hit = cache.get(key)
        if hit is not None:
            return hit
        sync = stacks[sid] if sid >= 0 else []
        coro = task_tab[t][1] if t >= 0 else []
        kind = leaf_kind(sync or coro, is_framework)
        _, nearest = fw_frames(sync, is_framework)
        if nearest is None:
            _, nearest = fw_frames(coro, is_framework)
        if nearest is not None:
            row = _match(rows, nearest[1], "")
            if not row:
                base = nearest[0].rsplit("/", 1)[-1]
                row = next((v for k, v in row_files if k == base),
                           "unmapped: " + _short(nearest))
        elif kind in ("textual", "rich"):
            row = "layout and painting"
        else:
            row = "no framework frame"
        cls = trigger_class(coro) or trigger_class(sync)
        if cls is None:
            if burst["role"] != "main":
                cls = ("thread: " + _short(sync[-1])) if sync else None
                row = row if sync else UNKNOWN_UNREAD
            elif t >= 0:
                name = task_tab[t][0]
                same = by_name.get((burst["pid"], name), set())
                if len(same) == 1:
                    cls = next(iter(same))
                else:
                    cls = next((v for k, v in tasks if name.startswith(k)), "task: " + name)
            elif not sync:
                row = UNKNOWN_UNREAD
            elif t == TASK_UNREAD:
                row = UNKNOWN_TASKFAIL
            else:
                root = sync[-1]
                if (root[1] == "<module>" or "/asyncio/" in root[0]
                        or "/selectors.py" in sync[0][0]
                        or (root[0].rsplit("/", 1)[-1], root[1]) in LOOP_ROOTS):
                    cls = LOOP_CLASS
                else:
                    row = UNKNOWN_CUT
        hit = cache[key] = (cls, row, kind)
        return hit
    return classify


# ===========================================================================
# Burst accounting (measured) and class estimate
# ===========================================================================

def on_blocks(cap: dict) -> list[int]:
    return [i for i, b in enumerate(cap["blocks"]) if b["kind"] == "on"]


def thread_measured(cap: dict, block: int) -> dict:
    """(pid, tid) -> {"run": ns, "wait": ns} over one block, or None if a
    boundary reading is missing."""
    b0, b1 = cap["boundaries"][block], cap["boundaries"][block + 1]
    out = {}
    for pid, t0 in b0["targets"].items():
        t1 = b1["targets"].get(pid, {"threads": {}})
        for tid in set(t0["threads"]) | set(t1["threads"]):
            s0, s1 = t0["threads"].get(tid), t1["threads"].get(tid)
            out[(int(pid), int(tid))] = (None if not s0 or not s1 else
                                         {"run": s1[0] - s0[0], "wait": s1[1] - s0[1]})
    return out


def burst_parts(burst: dict, classify, slot: float) -> dict:
    """Body, wait and per-class shares of one observed burst.

    A **hole** is the part of an interval between two reads beyond one slot,
    when that interval is longer than SPARSE_SLOTS slots (a stack read that
    took milliseconds, or reads crowded out). Nothing is known about a hole:
    its share ``h`` of the burst goes to every class's upper bound and to no
    lower bound, and the estimate covers the rest. A burst that is half hole
    or more is ambiguous as a whole.
    """
    reads = burst["reads"]
    body = (burst["run1"] - burst["run0"]) if burst.get("run1") is not None else 0
    wait = (burst["wait1"] - burst["wait0"]) if burst.get("wait1") is not None else 0
    done = [(r, classify(burst, r)) for r in reads]
    ok = [(r, c) for r, c in done if c[0] is not None]
    gaps = [reads[i + 1][0] - reads[i][0] for i in range(len(reads) - 1)]
    span = (reads[-1][0] - reads[0][0] + slot) if reads else slot
    hole = min(1.0, sum(g - slot for g in gaps if g > SPARSE_SLOTS * slot) / span)
    sparse = hole >= 0.5
    out = {"body": body, "wait": wait, "n": len(reads), "ok": len(ok), "classes": {},
           "rows": {}, "ambiguous": None, "unknown": {}, "hole": 0.0,
           "retried": sum(1 for r in reads if len(r) > 5 and r[5] > 1)}
    for r, c in done:
        if c[0] is None:
            out["unknown"][c[1]] = out["unknown"].get(c[1], 0) + 1
    if burst.get("run1") is None:
        out["ambiguous"] = "no end reading"
    elif not ok:
        out["ambiguous"] = "unread"
    elif sparse:
        out["ambiguous"] = "sparse"
    counts: dict[str, int] = {}
    for r, (cls, row, kind) in ok:
        counts[cls] = counts.get(cls, 0) + 1
        key = (cls, row, kind)
        out["rows"][key] = out["rows"].get(key, 0) + 1
    n = len(reads)
    u = (n - len(ok)) / n if n else 0.0
    seen = 1.0 - hole
    # CPU of this burst that no read assigns: unread or unknown-class reads and
    # read holes. It may belong to ANY class of the table, also to one that
    # no read of this burst shows, so it is kept per burst and added to the
    # upper bound of every class that is absent from the burst (pooled()).
    out["spare"] = 0.0
    if not out["ambiguous"]:
        out["hole"] = body * hole
        out["spare"] = min(float(body), (u * seen + hole) * (body + wait))
    for cls, k in counts.items():
        f = k / n
        out["classes"][cls] = {
            "reads": k,
            "est": body * seen * k / len(ok),
            "lo": max(0.0, f * seen * (body + wait) - wait),
            "hi": min(float(body), ((f + u) * seen + hole) * (body + wait)),
        }
    return out


def unit_tables(cap: dict, classify) -> dict:
    """units[(pid, block)][role] -> measured CPU, gap, ambiguous CPU, classes.

    All CPU in ns. ``missing`` is True when a boundary reading is missing for a
    thread of that role. ``gap`` is measured CPU outside every burst body.
    """
    slot = cap["burst_slot"]
    units: dict = {}
    by_key: dict = {}
    for burst in cap["bursts"]:
        by_key.setdefault((burst["pid"], burst["block"], burst["role"]), []).append(burst)
    for block in on_blocks(cap):
        dur = cap["boundaries"][block + 1]["mono"] - cap["boundaries"][block]["mono"]
        measured = thread_measured(cap, block)
        for pid_s in cap["targets"]:
            pid = int(pid_s)
            unit = units[(pid, block)] = {"dur": dur}
            for role in ("main", "worker"):
                tids = [k for k in measured if k[0] == pid and
                        ((k[1] == pid) == (role == "main"))]
                missing = any(measured[k] is None for k in tids)
                run = sum(measured[k]["run"] for k in tids if measured[k])
                wait = sum(measured[k]["wait"] for k in tids if measured[k])
                tab = {"measured": run, "wait": wait, "missing": missing, "body": 0,
                       "ambiguous": 0, "classes": {}, "rows": {}, "bursts": 0,
                       "burst_wait": 0, "reads": 0, "unread": 0, "retried": 0, "unknown": {},
                       "hole": 0.0, "spare": 0.0}
                for burst in by_key.get((pid, block, role), []):
                    parts = burst_parts(burst, classify, slot)
                    tab["bursts"] += 1
                    tab["body"] += parts["body"]
                    tab["burst_wait"] += parts["wait"]
                    tab["reads"] += parts["n"]
                    tab["unread"] += parts["n"] - parts["ok"]
                    tab["retried"] += parts["retried"]
                    tab["hole"] += parts["hole"]
                    tab["spare"] += parts["spare"]
                    for why, k in parts["unknown"].items():
                        tab["unknown"][why] = tab["unknown"].get(why, 0) + k
                    if parts["ambiguous"]:
                        tab["ambiguous"] += parts["body"]
                        continue
                    for cls, c in parts["classes"].items():
                        t = tab["classes"].setdefault(cls, {"reads": 0, "est": 0.0, "lo": 0.0,
                                                            "hi": 0.0, "body": 0, "wait": 0,
                                                            "spare_in": 0.0})
                        for k in ("reads", "est", "lo", "hi"):
                            t[k] += c[k]
                        t["spare_in"] += parts["spare"]
                        t["body"] += parts["body"]
                        t["wait"] += parts["wait"]
                    for key, k in parts["rows"].items():
                        tab["rows"][key] = tab["rows"].get(key, 0) + k
                tab["gap"] = tab["measured"] - tab["body"]
                unit[role] = tab
    return units


# ===========================================================================
# Rates, bounds and ordering (pure)
# ===========================================================================

def monitor_rate(blocks: list[tuple[float, float, bool]]) -> float | None:
    """% of a core over the valid blocks of one monitor; None under 3 valid.

    ``blocks`` is [(cpu seconds, duration seconds, valid), ...].
    """
    valid = [(c, d) for c, d, ok in blocks if ok and d > 0]
    if len(valid) < MIN_BLOCKS:
        return None
    return 100.0 * sum(c for c, _ in valid) / sum(d for _, d in valid)


def class_rates(units: dict, role: str, keep, min_blocks: int | None = None) -> dict:
    """Per monitor: rates (% core) of every class, with bounds.

    ``keep(pid, block)`` says whether the unit is valid. Returns
    {pid: {"measured", "gap", "ambiguous", "classes": {c: {est, lo, hi, reads,
    blocks}}}} for monitors with at least MIN_BLOCKS valid blocks.
    """
    per: dict = {}
    for (pid, block), unit in units.items():
        if keep(pid, block):
            per.setdefault(pid, []).append((block, unit))
    out = {}
    need = MIN_BLOCKS if min_blocks is None else min_blocks
    for pid, items in per.items():
        if len(items) < need:
            continue
        dur = sum(u["dur"] for _, u in items) * 1e9
        tab = {"measured": 0.0, "gap": 0.0, "ambiguous": 0.0, "hole": 0.0, "spare": 0.0,
               "classes": {}, "blocks": sorted(b for b, _ in items)}
        for block, unit in items:
            r = unit[role]
            tab["measured"] += r["measured"]
            tab["gap"] += r["gap"]
            tab["ambiguous"] += r["ambiguous"]
            tab["hole"] += r["hole"]
            tab["spare"] += r["spare"]
            for cls, c in r["classes"].items():
                t = tab["classes"].setdefault(cls, {"est": 0.0, "lo": 0.0, "hi": 0.0,
                                                    "reads": 0, "blocks": set(),
                                                    "spare_in": 0.0})
                for k in ("est", "lo", "hi", "reads", "spare_in"):
                    t[k] += c[k]
                t["blocks"].add(block)
        for k in ("measured", "gap", "ambiguous", "hole", "spare"):
            tab[k] = 100.0 * tab[k] / dur
        for t in tab["classes"].values():
            for k in ("est", "lo", "hi", "spare_in"):
                t[k] = 100.0 * t[k] / dur
        out[pid] = tab
    return out


def pooled(rates: dict) -> dict:
    """Mean over monitors: measured, gap, ambiguous and each class's bounds.

    A class's upper bound includes all gap and ambiguous CPU of the thread,
    and the unassigned CPU (unread and unknown-class reads, read holes) of
    every burst, also of bursts and monitors in which no read shows the class.
    """
    n = len(rates)
    if not n:
        return {"n": 0, "classes": {}}
    out = {"n": n}
    for k in ("measured", "gap", "ambiguous", "hole", "spare"):
        out[k] = sum(r[k] for r in rates.values()) / n
    anyc = out["gap"] + out["ambiguous"]
    classes: dict = {}
    for pid, r in rates.items():
        for cls, c in r["classes"].items():
            t = classes.setdefault(cls, {"est": 0.0, "lo": 0.0, "hi": 0.0, "reads": 0,
                                         "monitors": 0, "blocks": set()})
            for k in ("est", "lo"):
                t[k] += c[k] / n
            t["reads"] += c["reads"]
            t["monitors"] += 1 if c["reads"] else 0
            t["blocks"] |= c["blocks"]
    for cls, t in classes.items():
        for r in rates.values():
            c = r["classes"].get(cls)
            # bursts showing the class carry their own allowance in c["hi"];
            # every other burst of this monitor contributes its unassigned CPU
            t["hi"] += ((c["hi"] + r["spare"] - c["spare_in"]) if c else r["spare"]) / n
        t["hi"] += anyc
    out["classes"] = classes
    return out


def _without_block(units: dict, block: int) -> dict:
    return {k: v for k, v in units.items() if k[1] != block}


def order_classes(units: dict, role: str, keep, min_reads: int = MIN_READS_CLASS) -> dict:
    """Estimated CPU ordering of the classes of one role over one block set.

    A is placed above B only when A's lower bound exceeds B's upper bound on
    the pooled units, in every leave-one-monitor-out and leave-one-block-out
    recomputation, and A rests on enough reads, monitors and blocks.
    """
    base = pooled(class_rates(units, role, keep))
    classes = sorted(base["classes"], key=lambda c: -base["classes"][c]["est"])
    pids = sorted({p for (p, b) in units if keep(p, b)})
    blocks = sorted({b for (p, b) in units if keep(p, b)})
    variants = []
    for drop in pids:
        variants.append(pooled(class_rates(units, role, lambda p, b, d=drop: keep(p, b)
                                           and p != d)))
    for drop in blocks:
        # one block fewer per monitor, so one block fewer is required
        variants.append(pooled(class_rates(_without_block(units, drop), role, keep,
                                           max(1, MIN_BLOCKS - 1))))
    ordered, unordered = [], []
    for i, a in enumerate(classes):
        for b in classes[i + 1:]:
            ca, cb = base["classes"][a], base["classes"][b]
            reason = None
            if ca["lo"] <= cb["hi"]:
                reason = "bounds overlap"
            elif ca["reads"] < min_reads or ca["monitors"] < MIN_MONITORS \
                    or len(ca["blocks"]) < MIN_BLOCKS:
                reason = (f"too little data for {a} ({ca['reads']} reads, "
                          f"{ca['monitors']} monitors, {len(ca['blocks'])} blocks)")
            else:
                for v in variants:
                    va, vb = v["classes"].get(a), v["classes"].get(b)
                    lo = va["lo"] if va else 0.0
                    hi = vb["hi"] if vb else (v.get("gap", 0.0) + v.get("ambiguous", 0.0)
                                              + v.get("spare", 0.0))
                    if not v["n"] or lo <= hi:
                        reason = "not stable when one monitor or one block is left out"
                        break
            if reason:
                unordered.append((a, b, reason))
            else:
                flip = (ca["est"] - cb["est"]) / (2 * ca["est"]) if ca["est"] > 0 else 0.0
                ordered.append((a, b, flip))
    return {"pooled": base, "classes": classes, "ordered": ordered, "unordered": unordered}


def mix_bounds(n_r: int, unknown: int, total: int, q: float):
    """Sensitivity bounds on a row's share of a class's reads, or None.

    ``total`` = all reads of the class (rows + unknown); ``q`` = wait share of
    the bursts those reads came from. None when D = N - W is under MIN_D.
    """
    w = math.ceil((q + WAIT_MARGIN) * total)
    d = total - w
    if d < MIN_D:
        return None
    return max(0.0, (n_r - w) / total), min(1.0, (n_r + unknown) / d)


# ===========================================================================
# Realized sampling (per target, on the reads as they happened)
# ===========================================================================

def realized_sampling(bursts: list[dict], pid: int, slot: float) -> dict:
    """The four realized-sampling figures of one target over ``bursts``
    (the bursts of the block set, all targets)."""
    # every observed burst counts, also one in which no read was taken
    mine = [b for b in bursts if b["pid"] == pid]
    others = sorted((b["t0"], b["t1"]) for b in bursts if b["pid"] != pid)
    wall = sum(max(b["t1"] - b["t0"], slot) for b in mine)
    reads = sum(len(b["reads"]) for b in mine)
    rate = reads / (wall / slot) if wall else 0.0
    gaps = [b["reads"][i + 1][0] - b["reads"][i][0] for b in mine
            for i in range(len(b["reads"]) - 1)]
    within = sum(1 for g in gaps if g <= 2 * slot) / len(gaps) if gaps else 1.0

    def overlaps(b) -> bool:
        return any(o0 < b["t1"] and o1 > b["t0"] for o0, o1 in others)
    crowd = [0, 0.0, 0, 0.0]
    for b in mine:
        k = 0 if overlaps(b) else 2
        crowd[k] += len(b["reads"])
        crowd[k + 1] += max(b["t1"] - b["t0"], slot)
    if crowd[0] >= 20 and crowd[2] >= 20:
        ratio = (crowd[0] / crowd[1]) / (crowd[2] / crowd[3])
    else:
        ratio = None                         # too few reads on one side to compare
    first, last = [], []
    for b in mine:
        n = len(b["reads"])
        if n >= 6:
            first += [r[2] for r in b["reads"][: n // 3]]
            last += [r[2] for r in b["reads"][-(n // 3):]]
    trend = (statistics.median(last) - statistics.median(first)) if first else 0.0
    ok = (rate >= RS_RATE and within >= RS_INTERVAL and (ratio is None or ratio >= RS_CROWD)
          and abs(trend) < slot / 2)
    return {"rate": rate, "within": within, "crowd": ratio, "trend": trend, "reads": reads,
            "ok": ok}


# ===========================================================================
# Host state, exposure, sampler effects (pure)
# ===========================================================================

def cycle_state(off_before: float | None, off_after: float | None) -> str:
    """Host state of a cycle from the two OFF blocks beside its ON block."""
    if off_before is None or off_after is None:
        return "unknown"
    if off_before >= ls.BUSY_RATE and off_after >= ls.BUSY_RATE:
        return "busy"
    if off_before <= ls.QUIET_RATE and off_after <= ls.QUIET_RATE:
        return "quiet"
    return "between"


def window_name(states: list[str]) -> str:
    eligible = [s for s in states if s != "unknown"]
    if not eligible:
        return "unknown"
    for name in ("busy", "quiet"):
        if sum(1 for s in eligible if s == name) >= 0.8 * len(eligible):
            return f"{name} window"
    return "mixed"


def threshold_crossing(state: str, on_rate: float | None) -> bool:
    if on_rate is None:
        return False
    return (state == "busy" and on_rate < ls.BUSY_RATE) or \
           (state == "quiet" and on_rate > ls.QUIET_RATE)


def historical(busy_rate: float | None, load: float, monitors: int) -> tuple[str, str]:
    """The two separate statements about the busy state."""
    if busy_rate is None:
        return ("did not cross the busy threshold", "historical state not reproduced")
    crossed = f"crossed the busy threshold (busy cycles at {busy_rate:.2f}% of a core)"
    same = (busy_rate >= HIST_RATE and HIST_LOAD[0] <= load <= HIST_LOAD[1]
            and monitors >= HIST_MONITORS)
    return crossed, ("comparable to the 2026-12-07/09 state" if same
                     else "historical state not reproduced")


def off_rate(flanks: list[tuple[float, float]]) -> float | None:
    """Exposure-weighted rate (% core) over the two OFF flanks of a cycle.

    ``flanks`` = [(cpu seconds, valid duration seconds)] for the OFF block
    before and after; a flank with no valid time makes the cycle unusable.
    """
    if len(flanks) != 2 or any(d <= 0 for _, d in flanks):
        return None
    return 100.0 * sum(c for c, _ in flanks) / sum(d for _, d in flanks)


def effects(cycles: list[dict], zero_baseline_ok: bool = False) -> dict | None:
    """Differential and shared sampler effect, mean over cycles, in % of the
    control OFF rate, and in absolute terms (pp of a core).

    Each cycle: {"sampled": {pid: (on, off)}, "control": {pid: (on, off)}} with
    rates in % of a core. The caller passes one cohort, complete in every
    cycle. Nothing is dropped here: a cycle with a missing rate or with fewer
    than MIN_SIDE monitors on a side makes the whole result None, so that an
    effect is never reported for fewer cycles or monitors than the table it
    gates.

    A control OFF rate of zero in any cycle leaves no baseline for a relative
    effect. With ``zero_baseline_ok`` (run-queue wait, which can be zero) the
    result then carries the absolute effects only, "diff" and "shared" None
    and "zero_baseline" True; without it the result is None.
    """
    diffs, shareds, abs_d, abs_s = [], [], [], []
    zero = False
    for cyc in cycles:
        s = list(cyc["sampled"].values())
        c = list(cyc["control"].values())
        if any(None in v for v in s + c):
            return None
        if len(s) < ls.MIN_SIDE or len(c) < ls.MIN_SIDE:
            return None
        s_on, s_off = (sum(v[i] for v in s) / len(s) for i in (0, 1))
        c_on, c_off = (sum(v[i] for v in c) / len(c) for i in (0, 1))
        abs_d.append((s_on - s_off) - (c_on - c_off))
        abs_s.append(c_on - c_off)
        if c_off <= 0:
            if not zero_baseline_ok:
                return None
            zero = True
            continue
        diffs.append(100.0 * abs_d[-1] / c_off)
        shareds.append(100.0 * abs_s[-1] / c_off)
    if len(abs_d) < MIN_CYCLES:
        return None
    k = len(abs_d)
    return {"diff": None if zero else sum(diffs) / k,
            "shared": None if zero else sum(shareds) / k,
            "abs_diff": sum(abs_d) / k, "abs_shared": sum(abs_s) / k,
            "zero_baseline": zero, "k": k,
            "per_cycle": [] if zero else list(zip(diffs, shareds))}


def wait_effect_text(eff: dict | None, replays: list[dict]) -> tuple[str, dict]:
    """The run-queue wait effect of one role as text, with its resolution.

    Reported, never gating. The relative figures need a non-zero control OFF
    wait in every cycle of the table and of every replay; otherwise only the
    absolute ones (pp of a core) are given.
    """
    if eff is None:
        return "not available", {"effect": None, "resolution": None}
    reps = [r for r in replays if r]
    res = None
    if len(reps) >= MIN_REPLAYS:
        res = {"abs_diff": 2 * statistics.pstdev([r["abs_diff"] for r in reps]),
               "abs_shared": 2 * statistics.pstdev([r["abs_shared"] for r in reps]),
               "n": len(reps)}
        if not eff["zero_baseline"] and not any(r["zero_baseline"] for r in reps):
            res["diff"] = 2 * statistics.pstdev([r["diff"] for r in reps])
            res["shared"] = 2 * statistics.pstdev([r["shared"] for r in reps])
    text = (f"differential {eff['abs_diff']:+.4f}, shared {eff['abs_shared']:+.4f} pp of a "
            f"core over {eff['k']} cycles")
    if eff["zero_baseline"]:
        text += "; the control OFF wait is zero in a cycle, so no relative effect"
    else:
        text += (f" ({eff['diff']:+.1f}% / {eff['shared']:+.1f}% of the control OFF wait)")
    if res is None:
        text += f"; resolution unresolved ({len(reps)} matched replays, 6 needed)"
    else:
        text += (f"; resolution {res['abs_diff']:.4f} / {res['abs_shared']:.4f} pp"
                 + (f" ({res['diff']:.1f}% / {res['shared']:.1f}%)" if "diff" in res else "")
                 + f" from {res['n']} replays")
    return text, {"effect": eff, "resolution": res}


def resolution(replays: list[dict]) -> dict | None:
    """2 x standard deviation of both effects over the reference replays."""
    if len(replays) < MIN_REPLAYS:
        return None
    return {"diff": 2 * statistics.pstdev([r["diff"] for r in replays]),
            "shared": 2 * statistics.pstdev([r["shared"] for r in replays]),
            "n": len(replays)}


def effect_outcome(eff: dict | None, res: dict | None) -> str:
    """passed / exceeded / unresolved for one role."""
    if eff is None or res is None:
        return "unresolved"
    if max(res["diff"], res["shared"]) > RESOLUTION_LIMIT:
        return "unresolved"
    if abs(eff["diff"]) > EFFECT_LIMIT or abs(eff["shared"]) > EFFECT_LIMIT:
        return "exceeded"
    return "passed"


def subscribed_over(snaps: list[tuple[float, str, int | None]], t0: float, t1: float,
                    inode0: list[int] | None, inode1: list[int] | None) -> bool:
    """Subscribed at every snapshot inside [t0, t1] and at the ones just
    outside, with the same server-paired socket inode at both boundaries.

    ``snaps`` = [(time, state, paired inode)] of one monitor, sorted.
    """
    inside = [s for s in snaps if t0 <= s[0] <= t1]
    before = [s for s in snaps if s[0] < t0][-1:]
    after = [s for s in snaps if s[0] > t1][:1]
    use = before + inside + after
    if not before or not after or not inside:
        return False
    if any(s[1] != ls.SUBSCRIBED for s in use):
        return False
    inodes = {s[2] for s in use}
    if len(inodes) != 1 or None in inodes:
        return False
    inode = next(iter(inodes))
    return inode0 is not None and inode1 is not None and inode in inode0 and inode in inode1


# ===========================================================================
# Recorder series access
# ===========================================================================

class Series:
    """The recorder's lines, indexed for rate lookups."""

    def __init__(self, recs: list[dict]):
        self.cpu = [r for r in recs if r["k"] == "cpu"]
        self.snaps = [r for r in recs if r["k"] in ("sub", "groups")]
        self.groups = [r for r in recs if r["k"] == "groups"]
        self.times = [r["t"] for r in self.cpu]
        self._sub = None
        self._cells: dict = {}

    def _span(self, t0: float, t1: float):
        import bisect
        i = bisect.bisect_left(self.times, t0)
        j = bisect.bisect_right(self.times, t1) - 1
        return (i, j) if j > i else None

    def cpu_over(self, pid: int, start, t0: float, t1: float, role: str):
        """(cpu seconds, wait seconds, duration) of one monitor between the
        recorder lines lying wholly inside [t0, t1]; None when it has under
        half the block or the process changed."""
        span = self._span(t0, t1)
        if not span:
            return None
        a, b = self.cpu[span[0]], self.cpu[span[1]]
        ra, rb = a["m"].get(str(pid)), b["m"].get(str(pid))
        if not ra or not rb or ra[0] != start or rb[0] != start:
            return None
        dur = b["t"] - a["t"]
        if dur < 0.5 * (t1 - t0):
            return None
        others = role in ("workers", "all")
        if len(ra) >= 8 and len(rb) >= 8:
            if ra[7] != rb[7]:
                return None                 # the recorder restarted in between
            if others and ra[6] != rb[6]:
                return None                 # a thread exited: its CPU is not recoverable
        elif others and (len(ra) != len(rb) or ra[5] != rb[5]):
            # One line of each recorder format: the two worker counters are of
            # different kinds (sum over the threads present / per-thread sum).
            # Two old lines: sums over the threads present, usable only while
            # the thread count is unchanged.
            return None
        idx = {"main": (1, 2), "workers": (3, 4)}
        if role == "all":
            run = (rb[1] + rb[3]) - (ra[1] + ra[3])
            wait = (rb[2] + rb[4]) - (ra[2] + ra[4])
        else:
            i, j = idx[role]
            run, wait = rb[i] - ra[i], rb[j] - ra[j]
        if run < 0 or wait < 0:
            return None
        return run / 1e9, wait / 1e9, dur

    def rate(self, pid: int, start, t0: float, t1: float, role: str):
        got = self.cpu_over(pid, start, t0, t1, role)
        return 100.0 * got[0] / got[2] if got else None

    def sub_snaps(self, pid: int) -> list[tuple[float, str, int | None]]:
        if self._sub is None:
            self._sub, self._cells = {}, {}
            for snap in self.snaps:
                for p, got in snap["sub"].items():
                    self._sub.setdefault(int(p), []).append((snap["t"], got[0], got[1]))
            for g in self.groups:
                for p, m in g["monitors"].items():
                    # code_rev None: a snapshot from before revisions were tracked
                    self._cells.setdefault(int(p), []).append(
                        (g["t"], m.get("cell"),
                         None if m.get("code_ambiguous", True) else m.get("code_rev")))
        return self._sub.get(pid, [])

    def valid_over(self, pid: int, t0: float, t1: float, capture_sockets=None,
                   revision: str | None = None) -> bool:
        """The eligibility rule of every table and every reference replay:
        subscribed over [t0, t1] (``subscribed_over``), in one group, and
        running the checkout's current monitor code.

        ``capture_sockets`` = (inodes at the block's first boundary, inodes at
        its second), as a capture recorded them, for a monitor the capture
        sampled. A missing reading there (None) leaves the block unverified:
        recorder evidence never stands in for it. Without ``capture_sockets``
        (controls, recorder-only stretches) the paired inode of the first
        snapshot inside the block stands in for both.

        Code revision: every grouping snapshot around the block must show
        the process as provably running ``revision``, the one revision of the
        capture's assignment, shared by sampled monitors and controls
        (``live_series.code_version``). A snapshot that flags it ambiguous,
        one from before revisions were tracked, or any other revision leave
        the block out. Without ``revision`` no block is valid.
        """
        import bisect
        snaps = self.sub_snaps(pid)
        times = [x[0] for x in snaps]
        i, j = bisect.bisect_left(times, t0), bisect.bisect_right(times, t1)
        window = snaps[max(0, i - 1): j + 1]
        if capture_sockets is not None:
            sockets0, sockets1 = capture_sockets
            if sockets0 is None or sockets1 is None:
                return False
        else:
            inode = snaps[i][2] if i < len(snaps) else None
            sockets0 = sockets1 = [inode] if inode is not None else None
        if not subscribed_over(window, t0, t1, sockets0, sockets1):
            return False
        near = [(c, rev) for t, c, rev in self._cells.get(pid, []) if t0 - 61 <= t <= t1 + 61]
        cells = {c for c, _ in near}
        revs = {rev for _, rev in near}
        return (len(cells) == 1 and None not in cells
                and revision is not None and revs == {revision})

    def older_code(self, pid: int, t0: float, t1: float, revision: str | None) -> bool:
        """Not provably on ``revision`` in every snapshot over [t0, t1]."""
        self.sub_snaps(pid)
        revs = {rev for t, _c, rev in self._cells.get(pid, []) if t0 - 61 <= t <= t1 + 61}
        return revision is None or revs != {revision}

    def load_at(self, t: float) -> float:
        import bisect
        i = min(max(bisect.bisect_left(self.times, t), 0), len(self.cpu) - 1)
        return self.cpu[i]["load"] if self.cpu else 0.0

    def grouping_at(self, t: float) -> dict | None:
        prior = [g for g in self.groups if g["t"] <= t]
        return prior[-1] if prior else (self.groups[0] if self.groups else None)


# ===========================================================================
# Live report
# ===========================================================================

def fmt(x: float | None, digits: int = 3) -> str:
    return "n/a" if x is None else f"{x:.{digits}f}"


def print_class_table(order: dict, out) -> None:
    base = order["pooled"]
    if not base["n"]:
        out("    no monitor with enough valid blocks")
        return
    out(f"    measured CPU {fmt(base['measured'])}% of a core per monitor "
        f"({base['n']} monitors) = classes {fmt(sum(c['est'] for c in base['classes'].values()))}"
        f" + gap {fmt(base['gap'])} + ambiguous bursts {fmt(base['ambiguous'])} + read holes "
        f"{fmt(base['hole'])} (+ reads of unknown class, inside the upper bounds)")
    out(f"    {'class':44} {'estimate':>9} {'lower':>8} {'upper':>8} {'reads':>7} mon blk")
    for cls in order["classes"]:
        c = base["classes"][cls]
        out(f"    {cls[:44]:44} {c['est']:9.3f} {c['lo']:8.3f} {c['hi']:8.3f} {c['reads']:7d} "
            f"{c['monitors']:3d} {len(c['blocks']):3d}")
    if order["ordered"]:
        out("    estimated CPU ordering (not measured; see the two assumptions):")
        for a, b, flip in order["ordered"]:
            out(f"      {a}  above  {b}   [conditional sensitivity: the order flips only if "
                f"{100 * flip:.0f}% of the first one's estimate were the second's work, "
                f"missed or misread by every read]")
    for a, b, why in order["unordered"]:
        out(f"      not ordered: {a} / {b} ({why})")


def print_read_quality(units: dict, role: str, keep, out) -> dict:
    """Reads, repeated reads and reads of unknown class over the kept units."""
    reads = retried = 0
    unknown: dict[str, int] = {}
    for (pid, block), unit in units.items():
        if keep(pid, block):
            reads += unit[role]["reads"]
            retried += unit[role]["retried"]
            for why, k in unit[role]["unknown"].items():
                unknown[why] = unknown.get(why, 0) + k
    if reads:
        parts = ", ".join(f"{why} {k} ({100 * k / reads:.1f}%)"
                          for why, k in sorted(unknown.items(), key=lambda kv: -kv[1]))
        out(f"    reads {reads}: repeated at once after a torn read {retried} "
            f"({100 * retried / reads:.1f}%); class unknown {sum(unknown.values())} "
            f"({100 * sum(unknown.values()) / reads:.1f}%){': ' + parts if parts else ''}")
    return {"reads": reads, "retried": retried, "unknown": unknown}


def print_rows(units: dict, role: str, keep, out, pooled_lo: dict) -> list:
    """Level 2: sample mix of rows inside each class."""
    rows: dict = {}
    waits: dict = {}
    per_mon: dict = {}
    for (pid, block), unit in units.items():
        if not keep(pid, block):
            continue
        for (cls, row, kind), k in unit[role]["rows"].items():
            rows.setdefault(cls, {}).setdefault((row, kind), 0)
            rows[cls][(row, kind)] += k
            per_mon.setdefault((cls, row), set()).add(pid)
        for cls, c in unit[role]["classes"].items():
            w = waits.setdefault(cls, [0, 0])
            w[0] += c["wait"]
            w[1] += c["body"] + c["wait"]
    result = []
    for cls in sorted(rows, key=lambda c: -sum(rows[c].values())):
        total = sum(rows[cls].values())
        q = waits.get(cls, [0, 0])
        q = q[0] / q[1] if q[1] else 0.0
        unknown = sum(k for (row, _), k in rows[cls].items() if row.startswith("unmapped"))
        out(f"    inside '{cls}' ({total} reads, wait share {100 * q:.1f}%): sample-mix share "
            f"| implied CPU, if sampling is even across rows")
        merged: dict = {}
        for (row, kind), k in rows[cls].items():
            merged.setdefault(row, {})[kind] = merged.get(row, {}).get(kind, 0) + k
        small = [r for r in merged if r.startswith("unmapped")
                 and sum(merged[r].values()) < 0.01 * total]
        if len(small) > 1:
            rest: dict = {}
            for r in small:
                for kind, k in merged.pop(r).items():
                    rest[kind] = rest.get(kind, 0) + k
                per_mon.setdefault((cls, "unmapped"), set()).update(per_mon[(cls, r)])
            name = f"unmapped: {len(small)} functions under 1% each"
            merged[name] = rest
            per_mon[(cls, name)] = per_mon[(cls, "unmapped")]
        for row in sorted(merged, key=lambda r: -sum(merged[r].values())):
            n_r = sum(merged[row].values())
            b = mix_bounds(n_r, 0 if row.startswith("unmapped") else unknown, total, q)
            kinds = ", ".join(f"{k} {v}" for k, v in sorted(merged[row].items(),
                                                           key=lambda kv: -kv[1]))
            if b is None:
                out(f"      {row[:44]:44} {n_r:6d} reads  no share (too few reads after the "
                    f"waiting allowance)   [{kinds}]")
            else:
                implied = (n_r / total) * pooled_lo.get(cls, 0.0)
                out(f"      {row[:44]:44} {100 * n_r / total:5.1f}% [{100 * b[0]:.1f}-"
                    f"{100 * b[1]:.1f}]  implied {implied:.3f}%  ({n_r} reads, "
                    f"{len(per_mon[(cls, row)])} monitors)   [{kinds}]")
            result.append((cls, row, n_r, total, b))
    return result


def compare_counters(cap: dict, probe_dir: str, out=print) -> list:
    """Synchronous counted sites of the benchmark wrapper against the reads.

    Both sides are inclusive of callees, in the same processes and seconds
    (the ON blocks): the wrapper's thread-CPU counter, against burst body x
    the share of the burst's reads that show the site's frame, in the sync
    stack or in the running task's coroutine chain. A read whose stack was cut
    below the site does not show it, so the reads can only understate.
    """
    stacks, tasks = cap["stacks"], cap.get("tasks", [])
    slot = cap["burst_slot"]
    spans = [(cap["boundaries"][b]["wall"], cap["boundaries"][b + 1]["wall"])
             for b in on_blocks(cap)]
    blocks = on_blocks(cap)
    counter = {label: 0.0 for label, _, _ in COUNTER_SITES}
    main_cpu = 0.0
    for pid_s in cap["targets"]:
        recs = []
        with open(os.path.join(probe_dir, f"{pid_s}.jsonl"), encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    recs.append(json.loads(line))

        def at(label, t):
            pts = [(r["t"], r["timers"].get(label, [0, 0, 0])[2]) for r in recs]
            for (t0, c0), (t1, c1) in zip(pts, pts[1:]):
                if t0 <= t <= t1:
                    return c0 + (c1 - c0) * (t - t0) / (t1 - t0)
            raise SystemExit(f"compare: probe file of {pid_s} does not cover the capture")
        for label in counter:
            counter[label] += sum(at(label, b) - at(label, a) for a, b in spans)
        for b in blocks:
            got = thread_measured(cap, b).get((int(pid_s), int(pid_s)))
            main_cpu += got["run"] / 1e9 if got else 0.0
    sampled = {label: 0.0 for label in counter}
    shown: dict = {}
    for burst in cap["bursts"]:
        if burst["role"] != "main" or burst.get("run1") is None or not burst["reads"]:
            continue
        reads = burst["reads"]
        gaps = [reads[i + 1][0] - reads[i][0] for i in range(len(reads) - 1)]
        span = reads[-1][0] - reads[0][0] + slot
        hole = min(1.0, sum(g - slot for g in gaps if g > SPARSE_SLOTS * slot) / span)
        readable = 0
        hits = {label: 0 for label in counter}
        for r in reads:
            t = r[4] if len(r) > 4 else TASK_NONE
            if r[3] < 0 and t < 0:
                continue
            readable += 1
            key = (r[3], t)
            funcs = shown.get(key)
            if funcs is None:
                names = {f[1] for f in (stacks[r[3]] if r[3] >= 0 else [])}
                names |= {f[1] for f in (tasks[t][1] if t >= 0 else [])}
                funcs = shown[key] = {label for label, suffix, _ in COUNTER_SITES
                                      if any(n == suffix or n.endswith("." + suffix)
                                             for n in names)}
            for label in funcs:
                hits[label] += 1
        if readable:
            body = (burst["run1"] - burst["run0"]) / 1e9 * (1.0 - hole)
            for label, k in hits.items():
                sampled[label] += body * k / readable
    out(f"  main-thread measured CPU in the ON blocks, {len(cap['targets'])} processes: "
        f"{1e3 * main_cpu:.0f} ms")
    out(f"  {'site':32} {'counter ms':>10} {'reads ms':>9} {'difference, pp of main CPU':>28}")
    rows = []
    for label, _, is_async in COUNTER_SITES:
        c, r = 1e3 * counter[label], 1e3 * sampled[label]
        diff = 100.0 * (sampled[label] - counter[label]) / main_cpu if main_cpu else 0.0
        note = "  not comparable (spans an await)" if is_async else ""
        out(f"  {label:32} {c:10.1f} {r:9.1f} {diff:+28.1f}{note}")
        rows.append({"site": label, "counter_ms": c, "reads_ms": r, "diff_pp": diff,
                     "async": is_async})
    worst = max((abs(x["diff_pp"]) for x in rows if not x["async"]), default=0.0)
    out(f"  largest difference among the synchronous sites: {worst:.1f} pp of main-thread CPU")
    return rows


CAPTURE_FORMAT = 5      # reads carry their sweep's slot number; pid-cursor guard


def load_capture(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def capture_hash_ok(cap: dict) -> tuple[bool, str]:
    import hashlib
    with open(CAPTURE, "rb") as fh:
        want = hashlib.sha256(fh.read()).hexdigest()
    return cap.get("sha256") == want, want


def report_plain(cap: dict, classify, out=print) -> dict:
    """Report for a benchmark or fixture capture: no recorder, every block valid."""
    units = unit_tables(cap, classify)
    keep = lambda pid, block: True                      # noqa: E731
    result = {"roles": {}}
    slot = cap["burst_slot"]
    blocks = on_blocks(cap)
    global MIN_BLOCKS
    saved = MIN_BLOCKS
    if len(blocks) < MIN_BLOCKS:
        MIN_BLOCKS = 1                                  # single-block bench capture
    try:
        for role in ("main", "worker"):
            out(f"  role {role}: classes, estimated CPU (% of a core per monitor)")
            order = order_classes(units, role, keep)
            print_class_table(order, out)
            print_read_quality(units, role, keep, out)
            lo = {c: v["lo"] for c, v in order["pooled"]["classes"].items()}
            rows = print_rows(units, role, keep, out, lo)
            result["roles"][role] = {"order": order, "rows": rows}
    finally:
        MIN_BLOCKS = saved
    out("  realized sampling per target (rate vs nominal, intervals within 2 slots, "
        "crowding ratio, lateness trend ms):")
    result["sampling"] = {}
    for pid_s in cap["targets"]:
        rs = realized_sampling(cap["bursts"], int(pid_s), slot)
        result["sampling"][int(pid_s)] = rs
        out(f"    {pid_s}: {rs['rate']:.2f}  {100 * rs['within']:.1f}%  {fmt(rs['crowd'], 2)}  "
            f"{1e3 * rs['trend']:+.3f}  reads {rs['reads']}  {'ok' if rs['ok'] else 'FAILED'}")
    result["units"] = units
    return result


def report_live(cap: dict, assign: dict, series: Series, classify, out=print,
                validated: dict | None = None) -> dict:
    """The live report: exposure, host state, sampler effects per block set,
    classes with the estimated ordering, sample mix. See results_t2484.md."""
    res: dict = {"label": cap["label"], "tables": []}
    ok_hash, want = capture_hash_ok(cap)
    out(f"capture {cap['label']}: profile {cap['profile']}, {cap['cycles']} cycles of "
        f"{cap['on']:.0f}s on / {cap['off']:.0f}s off, script sha256 {cap['sha256'][:16]}… "
        f"({'matches the checkout' if ok_hash else 'DOES NOT MATCH ' + want[:16]})")
    if cap.get("guard_skips"):
        out(f"reads withheld by the pid-cursor guard: {cap['guard_skips']} (recorded as unread)")
    bounds = cap["boundaries"]
    blocks = cap["blocks"]
    ons = on_blocks(cap)
    project = assign["project"]
    grouping = series.grouping_at(bounds[0]["wall"]) or {"monitors": {}}
    project_pids = {int(p): m["start"] for p, m in grouping["monitors"].items()
                    if m["project"] == project}

    def wall(i: int) -> tuple[float, float]:
        return bounds[i]["wall"], bounds[i + 1]["wall"]

    # ---- subscription and exposure per (monitor, block) ----------------------
    sampled = [int(p) for p in cap["targets"]]
    starts = dict(project_pids)
    starts.update({int(p): t["start"] for p, t in cap["targets"].items()})

    def is_valid(pid: int, i: int) -> bool:
        if pid in sampled:
            return series.valid_over(
                pid, *wall(i), (bounds[i]["targets"].get(str(pid), {}).get("sockets"),
                                bounds[i + 1]["targets"].get(str(pid), {}).get("sockets")),
                revision=revision)
        return series.valid_over(pid, *wall(i), revision=revision)

    # One revision for the whole capture, fixed by the assignment: sampled
    # monitors, controls and reference replays are all held to it.
    revision = assign.get("revision")
    res["revision"] = revision
    if revision is None:
        out("code revision: the assignment names no code revision; no block is valid")
    else:
        out(f"code revision of this capture (from the assignment): {revision}")
    valid = {(pid, i): is_valid(pid, i) for pid in starts for i in range(len(blocks))}
    older = sorted(p for p in starts
                   if series.older_code(p, bounds[0]["wall"], bounds[-1]["wall"], revision))
    res["older_code"] = older
    if older:
        out(f"code revision: {len(older)} monitors are not provably on that revision over "
            f"the whole capture (ambiguous, another revision, or it changed meanwhile); "
            f"they enter no table and are no controls: {older}")
    unverified = sorted({p for p in sampled for i in range(len(blocks))
                         if bounds[i]["targets"].get(str(p), {}).get("sockets") is None})
    if unverified:
        out(f"capture boundary socket readings missing for {unverified}: the affected blocks "
            f"are unverified for those targets")

    # ---- host state per cycle (from the OFF flanks only) ---------------------
    def project_rate(i: int) -> float | None:
        t0, t1 = wall(i)
        rates = [series.rate(pid, start, t0, t1, "all") for pid, start in project_pids.items()
                 if valid.get((pid, i))]
        rates = [r for r in rates if r is not None]
        return sum(rates) / len(rates) if rates else None

    cycles = []
    for i in ons:
        before, after = project_rate(i - 1), project_rate(i + 1)
        state = cycle_state(before, after)
        t0, t1 = wall(i)

        def set_rate(pids):
            r = [series.rate(p, starts[p], t0, t1, "all") for p in pids if valid.get((p, i))]
            r = [x for x in r if x is not None]
            return sum(r) / len(r) if r else None
        controls_all = [p for p in project_pids if p not in sampled]
        on_s, on_c = set_rate(sampled), set_rate(controls_all)
        live_agents = sum(1 for m in (series.grouping_at(t0) or {"monitors": {}})
                          ["monitors"].values()
                          if m["project"] == project and m["neighbour"].startswith("live:"))
        cycles.append({"block": i, "state": state, "off_before": before, "off_after": after,
                       "on_sampled": on_s, "on_controls": on_c, "load": bounds[i]["load"],
                       "live_agents": live_agents,
                       "cross_sampled": threshold_crossing(state, on_s),
                       "cross_controls": threshold_crossing(state, on_c)})
    states = [c["state"] for c in cycles]
    out(f"host state per cycle (project {project}; from the OFF blocks beside each ON block): "
        f"{window_name(states)}")
    for c in cycles:
        flag = ""
        if c["cross_sampled"] or c["cross_controls"]:
            flag = ("  ON rate crossed the threshold: possible sampler effect (sampled only)"
                    if not c["cross_controls"] else
                    "  ON rate crossed the threshold: workload change (controls too)")
        out(f"  cycle at block {c['block']}: {c['state']:8} OFF {fmt(c['off_before'])} / "
            f"{fmt(c['off_after'])}%  ON sampled {fmt(c['on_sampled'])}% controls "
            f"{fmt(c['on_controls'])}%  load {c['load']:.2f}  live agents {c['live_agents']}{flag}")
    busy = [c for c in cycles if c["state"] == "busy"]
    busy_rate = (sum((c["off_before"] + c["off_after"]) / 2 for c in busy) / len(busy)
                 if busy else None)
    crossed, same = historical(busy_rate, max((c["load"] for c in busy), default=0.0),
                               len(grouping["monitors"]))
    out(f"busy state: {crossed}; {same}")
    res.update({"cycles": cycles, "window": window_name(states), "busy": [crossed, same]})

    # ---- not subscribed / not verified --------------------------------------
    dropped = sorted({pid for (pid, i), ok in valid.items() if not ok and i in ons})
    if dropped:
        out(f"not subscribed or not verified in at least one ON block: {len(dropped)} monitors "
            f"(their blocks are left out of every subscribed table): {dropped}")

    units = unit_tables(cap, classify)
    slot = cap["burst_slot"]
    missing_boundary = {(pid, b) for (pid, b), u in units.items()
                        if u["main"]["missing"] or u["worker"]["missing"]}

    # ---- one table per group and host state ---------------------------------
    for group, members in assign["groups"].items():
        g_sampled = [p for p in members["sampled"] if p in sampled]
        g_controls = list(members["controls"])
        if not g_sampled:
            out("")
            out(f"group {group}: no monitor sampled in this capture "
                f"({len(g_controls)} unsampled; CPU totals come from the recorder)")
            continue
        for state in ("busy", "quiet"):
            cyc = [c for c in cycles if c["state"] == state
                   and valid_flanks_exist(c["block"], len(blocks))]
            if not cyc:
                continue
            tab = {"group": group, "state": state, "cycles": [c["block"] for c in cyc]}
            out("")
            out(f"=== group {group}, {state} cycles {tab['cycles']} ===")
            set_blocks = set(tab["cycles"])
            refusals = []
            if not ok_hash:
                refusals.append("the capture's hash is not the validated one")
            if len(cyc) < MIN_CYCLES:
                refusals.append(f"fewer than {MIN_CYCLES} cycles")

            # ---- one cohort and one cycle set for every check and the tables ----
            def rates_of(p, i):
                """{role: (ON rate, OFF rate)} of cycle i, or None unless the monitor
                is valid in the ON block and both OFF blocks and every rate exists."""
                if not all(valid.get((p, k)) for k in (i - 1, i, i + 1)):
                    return None
                return cycle_rates(series, p, starts[p], [wall(i - 1), wall(i), wall(i + 1)])

            cohort = {}
            for p in g_sampled + g_controls:
                per = {c["block"]: rates_of(p, c["block"]) for c in cyc}
                if all(per.values()):
                    cohort[p] = per
            complete = [p for p in g_sampled if p in cohort
                        and not any((p, b) in missing_boundary for b in set_blocks)]
            vc = [p for p in g_controls if p in cohort]
            out(f"  after the exposure filter: {len(complete)} sampled, {len(vc)} control "
                f"monitors complete in all {len(cyc)} cycles (ON block and both OFF blocks "
                f"valid, every recorder rate present); left out: "
                f"{len(g_sampled) - len(complete)} sampled, {len(g_controls) - len(vc)} control")
            if len(complete) < ls.MIN_SIDE or len(vc) < ls.MIN_SIDE:
                refusals.append("fewer than 5 sampled or 5 control monitors after the filter")
            if any((p, b) in missing_boundary and valid.get((p, b))
                   for p in g_sampled for b in set_blocks):
                refusals.append("a schedstat boundary reading is missing")

            # realized sampling on exactly these blocks
            set_bursts = [b for b in cap["bursts"] if b["block"] in set_blocks]
            rs_ok = []
            out("  realized sampling per target (rate vs nominal, intervals within 2 slots, "
                "crowding ratio, lateness trend ms):")
            tab["sampling"] = {}
            for p in complete:
                rs = realized_sampling(set_bursts, p, slot)
                tab["sampling"][p] = rs
                out(f"    {p}: {rs['rate']:.2f}  {100 * rs['within']:.1f}%  "
                    f"{fmt(rs['crowd'], 2)}  {1e3 * rs['trend']:+.3f}  "
                    f"{'ok' if rs['ok'] else 'FAILED'}")
                if rs["ok"]:
                    rs_ok.append(p)
            if len(rs_ok) < ls.MIN_SIDE:
                refusals.append("fewer than 5 sampled targets pass the realized-sampling check")
            # The sampled cohort is the monitors that passed everything above. The
            # sampler effects, their resolution and the class tables all use this
            # cohort, these controls and these cycles, and nothing else.
            vs = rs_ok
            tab["cohort"] = {"sampled": vs, "controls": vc}
            out(f"  cohort used by the effect check, its resolution and the tables: "
                f"{len(vs)} sampled, {len(vc)} controls, cycles {tab['cycles']}")

            def keep(pid, block, _s=set_blocks, _v=frozenset(vs)):
                return block in _s and pid in _v

            # measured own CPU per role, from the recorder, ON blocks of this set
            tab["measured"] = {}
            for side, pids in (("sampled", vs), ("controls", vc)):
                for role in ("main", "workers"):
                    got = [series.cpu_over(p, starts[p], *wall(b), role)
                           for p in pids for b in set_blocks]
                    got = [g for g in got if g]
                    rate = (100.0 * sum(g[0] for g in got) / sum(g[2] for g in got)
                            if got else None)
                    tab["measured"][f"{side} {role}"] = rate
            m = tab["measured"]
            out(f"  measured own CPU in the ON blocks, % of a core per monitor: sampled main "
                f"{fmt(m['sampled main'])} + other threads {fmt(m['sampled workers'])}; "
                f"controls main {fmt(m['controls main'])} + other threads "
                f"{fmt(m['controls workers'])}")

            # sampler effects: every cycle of the set, the whole cohort
            eff = {}
            for role in ("main", "workers"):
                rows = [{"sampled": {p: cohort[p][c["block"]][role] for p in vs},
                         "control": {p: cohort[p][c["block"]][role] for p in vc}}
                        for c in cyc]
                eff[role] = effects(rows)
                eff[role + " wait"] = effects(
                    [{"sampled": {p: cohort[p][c["block"]][role + " wait"] for p in vs},
                      "control": {p: cohort[p][c["block"]][role + " wait"] for p in vc}}
                     for c in cyc], zero_baseline_ok=True)
            reps = reference_replays(series, cap, vs, vc, starts, state, len(cyc), project_pids,
                                    revision)
            tab["effects"] = {}
            outcome = "passed"
            for role in ("main", "workers"):
                r = resolution([x[role] for x in reps if x.get(role)])
                oc = effect_outcome(eff[role], r)
                tab["effects"][role] = {"effect": eff[role], "resolution": r, "outcome": oc}
                e = eff[role]
                out(f"  sampler effect, {role}: differential "
                    f"{fmt(e['diff'] if e else None, 1)}%, shared "
                    f"{fmt(e['shared'] if e else None, 1)}% of the control OFF rate over "
                    f"{e['k'] if e else 0} of {len(cyc)} cycles; resolution "
                    f"{fmt(r['diff'] if r else None, 1)}% / {fmt(r['shared'] if r else None, 1)}% "
                    f"from {len(reps)} matched replays "
                    f"({len(reps) * replay_minutes(cap):.0f} min of matched recorder-only "
                    f"data, 6 replays needed) -> {oc}")
                if oc != "passed":
                    outcome = oc if outcome == "passed" or oc == "exceeded" else outcome
                text, rec = wait_effect_text(eff[role + " wait"],
                                             [x.get(role + " wait") for x in reps])
                tab["effects"][role]["wait"] = rec
                out(f"  sampler effect on run-queue wait, {role} (reported, not a gate): {text}")
            if outcome != "passed":
                refusals.append(f"sampler effect {outcome}")

            # wait share against the validated range
            wait = sum(units[(p, b)]["main"]["wait"] for p in vs for b in set_blocks
                       if (p, b) in units and keep(p, b))
            run = sum(units[(p, b)]["main"]["measured"] for p in vs for b in set_blocks
                      if (p, b) in units and keep(p, b))
            q = wait / (run + wait) if run + wait else 0.0
            limit = (validated or {}).get(cap["profile"])
            out(f"  main-thread wait share {100 * q:.1f}% (validated range of profile "
                f"{cap['profile']}: up to {fmt(100 * limit if limit is not None else None, 1)}%)")
            if limit is None or q > limit:
                refusals.append("wait share above the validated range of this profile")

            keep_ok = lambda pid, block, _k=keep, _ok=set(rs_ok): _k(pid, block) and pid in _ok  # noqa: E731
            exploratory = bool(refusals)
            tab["refusals"] = refusals
            if exploratory:
                out("  EXPLORATORY (measured CPU per role only is reported as a result): "
                    + "; ".join(refusals))
            tab["roles"] = {}
            for role in ("main", "worker"):
                out(f"  role {role}: classes, estimated CPU (% of a core per monitor)"
                    f"{' — exploratory' if exploratory else ''}")
                order = order_classes(units, role, keep_ok)
                if exploratory:
                    order["unordered"] += [(a, b, "table is exploratory")
                                           for a, b, _ in order["ordered"]]
                    order["ordered"] = []
                print_class_table(order, out)
                print_read_quality(units, role, keep_ok, out)
                lo = {c: v["lo"] for c, v in order["pooled"]["classes"].items()}
                rows = print_rows(units, role, keep_ok, out, lo)
                tab["roles"][role] = {"order": order, "rows": rows}
            res["tables"].append(tab)
    return res


def cycle_rates(series: Series, pid: int, start, spans: list, valid_fn=None) -> dict | None:
    """{role: (ON rate, OFF rate), role + " wait": (ON, OFF)} of one cycle, in
    % of a core, for ``spans`` = [OFF before, ON, OFF after]; None when a
    recorder reading is missing. The OFF rate is the exposure-weighted mean of
    both flanks."""
    got = {}
    for role in ("main", "workers"):
        on = series.cpu_over(pid, start, *spans[1], role)
        fl = [series.cpu_over(pid, start, *spans[i], role) for i in (0, 2)]
        if not on or not all(fl):
            return None
        for name, m in ((role, 0), (role + " wait", 1)):
            got[name] = (100.0 * on[m] / on[2], off_rate([(f[m], f[2]) for f in fl]))
            if None in got[name]:
                return None
    return got


def valid_flanks_exist(block: int, n_blocks: int) -> bool:
    return 0 < block < n_blocks - 1


def replay_minutes(cap: dict) -> float:
    return (cap["cycles"] * (cap["on"] + cap["off"]) + cap["off"]) / 60.0


def capture_intervals(directory: str) -> list[tuple[float, float]]:
    out = []
    try:
        names = os.listdir(directory)
    except OSError:
        return out
    # stretches in which the self-test loaded the host are not reference data
    try:
        with open(os.path.join(directory, "selftest_intervals.jsonl"), encoding="utf-8") as fh:
            spans = {}
            for line in fh:                 # a closing record replaces its opening one
                rec = json.loads(line)
                spans[rec["t0"]] = rec.get("t1", rec["t0"] + 1800.0)
            out.extend(spans.items())
    except (OSError, ValueError, KeyError):
        pass
    for name in names:
        if name.endswith(".capture.json"):
            try:
                cap = load_capture(os.path.join(directory, name))
                out.append((cap["boundaries"][0]["wall"], cap["boundaries"][-1]["wall"]))
            except (OSError, ValueError, KeyError, IndexError):
                continue
    return out


CAPTURE_DIR = ls.DEFAULT_DIR


def reference_replays(series: Series, cap: dict, sampled: list[int], controls: list[int],
                      starts: dict, state: str, k: int, project_pids: dict,
                      revision: str | None = None) -> list[dict]:
    """Effects of the capture's block schedule laid over recorder-only
    stretches of the same host state (non-overlapping, within 6 hours).

    A replay follows the rules of a live table: a monitor counts in a block
    only when it was subscribed over it and kept its group
    (``Series.valid_over``); the host state of a would-be cycle comes from the
    valid monitors of the project in its two OFF blocks; the replay's cohort
    is the table's own: every sampled and every control monitor of the table
    must be complete in all k of the replay's cycles, or the replay does not
    count. ``effects`` then drops nothing.
    """
    if not series.cpu or not sampled or not controls:
        return []
    t_cap0, t_cap1 = cap["boundaries"][0]["wall"], cap["boundaries"][-1]["wall"]
    busy_spans = capture_intervals(CAPTURE_DIR) + [(t_cap0, t_cap1)]
    length = replay_minutes(cap) * 60.0
    on, off = cap["on"], cap["off"]
    t = max(series.times[0], t_cap0 - REPLAY_WINDOW)
    end = min(series.times[-1], t_cap1 + REPLAY_WINDOW)
    out = []

    def project_rate(x0, x1):
        r = [series.rate(p, s, x0, x1, "all") for p, s in project_pids.items()
             if series.valid_over(p, x0, x1, revision=revision)]
        r = [x for x in r if x is not None]
        return sum(r) / len(r) if r else None

    def rates_of(p, spans):
        if not all(series.valid_over(p, x0, x1, revision=revision) for x0, x1 in spans):
            return None
        return cycle_rates(series, p, starts[p], spans)

    while t + length <= end:
        if any(a < t + length and b > t for a, b in busy_spans):
            t = max(b for a, b in busy_spans if a < t + length and b > t) + 1.0
            continue
        chosen = []
        for c in range(cap["cycles"]):
            o0 = t + c * (on + off)
            spans = [(o0, o0 + off), (o0 + off, o0 + off + on),
                     (o0 + off + on, o0 + 2 * off + on)]       # OFF, ON, OFF
            if cycle_state(project_rate(*spans[0]), project_rate(*spans[2])) == state:
                chosen.append(spans)
            if len(chosen) == k:
                break
        if len(chosen) == k:
            per = {p: [rates_of(p, spans) for spans in chosen] for p in sampled + controls}
            # The replay must hold the table's own monitor sets, all of them: a
            # resolution from fewer monitors is noisier than, and says nothing
            # about, the comparison it is meant to bound.
            if all(all(per[p]) for p in sampled + controls):
                entry = {}
                for role in ("main", "workers"):
                    e = effects([{"sampled": {p: per[p][n][role] for p in sampled},
                                  "control": {p: per[p][n][role] for p in controls}}
                                 for n in range(k)])
                    if e:
                        entry[role] = e
                    entry[role + " wait"] = effects(
                        [{"sampled": {p: per[p][n][role + " wait"] for p in sampled},
                          "control": {p: per[p][n][role + " wait"] for p in controls}}
                         for n in range(k)], zero_baseline_ok=True)
                if "main" in entry and "workers" in entry:
                    out.append(entry)
        t += length
    return out


# ===========================================================================
# Self-test fixture (child process)
# ===========================================================================

FIXTURE_CLASSES = [("tick_loop", "tick"), ("fx_tick_piece", "tick"), ("fx_stream", "stream"),
                   ("_stream_again", "stream"), ("fx_stream_piece", "stream"),
                   ("fx_short", "short"), ("worker_loop", "worker")]


def fixture_is_framework(filename: str) -> bool:
    return filename == os.path.abspath(__file__)


def _burn(n: int) -> int:
    x = 0
    for _ in range(n):
        x += 1
    return x


class _Fx:
    """State of one fixture process."""
    log: list = []           # main thread: [class, mono0, mono1, cpu seconds]
    wlog: list = []          # worker thread
    marks: list = []         # main thread: [mono, thread_time]
    wmarks: list = []
    per_ms = 0
    loop = None
    stop = False


def _piece(cls: str, ms: float, log=None) -> None:
    log = _Fx.log if log is None else log
    m0 = time.monotonic()
    c0 = time.thread_time()
    _burn(int(_Fx.per_ms * ms))
    c1 = time.thread_time()
    log.append([cls, m0, time.monotonic(), c1 - c0])


def _until(cls: str, deadline: float) -> None:
    m0 = time.monotonic()
    c0 = time.thread_time()
    while time.monotonic() < deadline:
        pass
    c1 = time.thread_time()
    _Fx.log.append([cls, m0, time.monotonic(), c1 - c0])


def fx_stream() -> None:
    _piece("stream", 1.5)


def fx_short() -> None:
    _piece("short", 0.3)


async def tick_loop(variant: str) -> None:
    while not _Fx.stop:
        _piece("tick", 6.0)
        if variant == "short":
            _Fx.loop.call_soon(fx_short)
        await asyncio.sleep(0)
        _piece("tick", 3.0)
        if random.random() < 0.25:
            _Fx.loop.call_soon(fx_stream)
        await asyncio.sleep(0.5)


def worker_loop() -> None:
    while not _Fx.stop:
        _Fx.wmarks.append([time.monotonic(), time.thread_time()])
        _piece("worker", 3.0, _Fx.wlog)
        time.sleep(0.4)


def fx_tick_piece(k: int, grid: float | None, cell: float) -> None:
    if grid is None:
        _piece("tick", 0.1)
    else:
        _until("tick", grid + k * cell + 0.0001)
    _Fx.loop.call_soon(fx_stream_piece, k, grid, cell)


def fx_stream_piece(k: int, grid: float | None, cell: float) -> None:
    if grid is None:
        _piece("stream", 0.9)
    else:
        _until("stream", grid + (k + 1) * cell)
    if k + 1 < 10:
        _Fx.loop.call_soon(fx_tick_piece, k + 1, grid, cell)


def _hidden_burst(instep: bool, cell: float) -> None:
    grid = math.ceil((time.monotonic() + 0.0005) / cell) * cell if instep else None
    _Fx.loop.call_soon(fx_tick_piece, 0, grid, cell)
    if not _Fx.stop:
        _Fx.loop.call_later(0.25, _hidden_burst, instep, cell)


def _mark() -> None:
    _Fx.marks.append([time.monotonic(), time.thread_time()])
    if not _Fx.stop:
        _Fx.loop.call_later(0.05, _mark)


def _stream_again() -> None:
    fx_stream()
    if not _Fx.stop:
        _Fx.loop.call_later(random.expovariate(1 / 0.7), _stream_again)


async def _fixture(variant: str, seconds: float, cell: float) -> None:
    _Fx.loop = asyncio.get_running_loop()
    _mark()
    if variant in ("base", "short"):
        threading.Thread(target=worker_loop, daemon=True).start()
        _Fx.loop.call_later(0.3, _stream_again)
        task = asyncio.ensure_future(tick_loop(variant))
    else:
        _Fx.loop.call_later(0.1, _hidden_burst, variant == "instep", cell)
        task = None
    await asyncio.sleep(seconds)
    _Fx.stop = True
    if task:
        task.cancel()
    await asyncio.sleep(0.6)


def fixture_child(variant: str, seconds: float, cpu: int, truth_path: str, cell: float) -> int:
    """A self-test target: known classes, logged schedule and true CPU."""
    ctypes.CDLL(None).prctl(0x59616D61, ctypes.c_ulong(-1), 0, 0, 0)   # PR_SET_PTRACER any
    if cpu >= 0:
        os.sched_setaffinity(0, {cpu})
    c0 = time.thread_time()
    _burn(2_000_000)
    _Fx.per_ms = int(2_000_000 / ((time.thread_time() - c0) * 1000.0))
    print("ready", flush=True)
    asyncio.run(_fixture(variant, seconds, cell))
    with open(truth_path, "w", encoding="utf-8") as fh:
        json.dump({"pid": os.getpid(), "variant": variant, "log": _Fx.log, "wlog": _Fx.wlog,
                   "marks": _Fx.marks, "wmarks": _Fx.wmarks}, fh)
    return 0


# ===========================================================================
# Self-test: process fixtures
# ===========================================================================

BURNER = "import os,sys\nos.sched_setaffinity(0,{int(sys.argv[1])})\nx=0\nwhile True: x+=1\n"


def _interp(marks: list, t: float) -> float | None:
    """Thread CPU (s) at monotonic time t from [(mono, cpu)] marks."""
    import bisect
    times = [m[0] for m in marks]
    i = bisect.bisect_left(times, t)
    if i == 0 or i >= len(marks):
        return None
    (t0, c0), (t1, c1) = marks[i - 1], marks[i]
    return c0 + (c1 - c0) * (t - t0) / (t1 - t0) if t1 > t0 else c0


def truth_cpu(log: list, t0: float, t1: float) -> dict[str, float]:
    """True CPU seconds per class of the logged pieces inside [t0, t1]."""
    out: dict[str, float] = {}
    for cls, m0, m1, cpu in log:
        lo, hi = max(m0, t0), min(m1, t1)
        if hi <= lo:
            continue
        out[cls] = out.get(cls, 0.0) + cpu * ((hi - lo) / (m1 - m0) if m1 > m0 else 1.0)
    return out


def misread_rate(cap: dict, truth: dict, classify) -> tuple[int, int]:
    """(misreads, checked) for the main thread of one fixture process.

    A read is checked when the logged schedule shows one class over the whole
    read; it is a misread when the read's class differs.
    """
    import bisect
    log = sorted(truth["log"], key=lambda p: p[1])
    starts = [p[1] for p in log]
    bad = checked = 0
    for burst in cap["bursts"]:
        if burst["pid"] != truth["pid"] or burst["role"] != "main":
            continue
        for t_a, t_b, _late, sid, *_rest in burst["reads"]:
            i = bisect.bisect_right(starts, t_a) - 1
            if i < 0 or not (log[i][1] <= t_a and t_b <= log[i][2]):
                continue                    # between pieces or across an edge
            got = classify(burst, [t_a, t_b, _late, sid] + list(_rest))[0]
            if got is None:
                continue                    # unread: counted in the bounds, not here
            checked += 1
            if got != log[i][0]:
                bad += 1
    return bad, checked


def run_fixture(variant: str, burners: int, n_procs: int, seconds: float, profile: str,
                workdir: str, jitter: bool = True, cell: float = 0.001) -> list[dict]:
    """Start ``n_procs`` fixture processes, each on its own CPU beside
    ``burners`` busy loops, capture them together, return per-process results."""
    cpus = sorted(os.sched_getaffinity(0))
    if n_procs + 4 > len(cpus):
        raise SystemExit("selftest: needs more CPUs than this host allows")
    use = cpus[-n_procs:]
    procs, others, truths = [], [], []
    env = dict(os.environ, T2484_FIXTURE="1")
    try:
        for k, cpu in enumerate(use):
            truth = os.path.join(workdir, f"truth_{variant}_{burners}_{profile}_{k}.json")
            truths.append(truth)
            p = subprocess.Popen([SYSTEM_PYTHON, os.path.abspath(__file__), "fixture-child",
                                  variant, str(seconds + 6), str(cpu), truth, str(cell)],
                                 stdout=subprocess.PIPE, text=True, env=env)
            procs.append(p)
            for _ in range(burners):
                others.append(subprocess.Popen([SYSTEM_PYTHON, "-I", "-S", "-c", BURNER,
                                                str(cpu)]))
        for p in procs:
            p.stdout.readline()
        cmd = [SYSTEM_PYTHON, "-I", "-S", CAPTURE, "--fixture", "--on", str(seconds),
               "--off", "1", "--cycles", "1", "--profile", profile, "--label",
               f"{variant}-{burners}", "--pids", ",".join(str(p.pid) for p in procs)]
        if not jitter:
            cmd.append("--no-jitter")
        prev = os.sched_getaffinity(0)
        res = subprocess.run(cmd, capture_output=True, text=True, check=False,
                             preexec_fn=lambda: os.sched_setaffinity(0, set(cpus[:-n_procs])))
        del prev
        if res.returncode != 0:
            raise SystemExit(f"selftest: capture failed: {res.stderr.strip()}")
        cap = json.loads(res.stdout)
        for p in procs:
            p.wait(timeout=30)
    finally:
        for o in others:
            o.kill()
            o.wait()
        for p in procs:
            if p.poll() is None:
                p.kill()
    classify = make_classifier(cap, fixture_is_framework, FIXTURE_CLASSES, [])
    units = unit_tables(cap, classify)
    block = on_blocks(cap)[0]
    t0, t1 = cap["boundaries"][block]["mono"], cap["boundaries"][block + 1]["mono"]
    slot = cap["burst_slot"]
    out = []
    for truth_path in truths:
        with open(truth_path, encoding="utf-8") as fh:
            truth = json.load(fh)
        pid = truth["pid"]
        unit = units[(pid, block)]
        res = {"pid": pid, "roles": {}, "cap": cap, "truth": truth}
        for role, log, marks in (("main", truth["log"], truth["marks"]),
                                 ("worker", truth["wlog"], truth["wmarks"])):
            tab = unit[role]
            true = truth_cpu(log, t0, t1)
            total = None
            if marks:
                a, b = _interp(marks, t0), _interp(marks, t1)
                total = (b - a) if a is not None and b is not None else None
            anyc = tab["gap"] + tab["ambiguous"]
            classes = {}
            for cls, true_s in true.items():
                c = tab["classes"].get(cls, {"est": 0.0, "lo": 0.0, "hi": 0.0, "reads": 0,
                                             "spare_in": 0.0})
                classes[cls] = {"true": true_s * 1e3, "est": c["est"] / 1e6,
                                "lo": c["lo"] / 1e6,
                                "hi": (c["hi"] + anyc + tab["spare"] - c["spare_in"]) / 1e6,
                                "reads": c["reads"]}
            res["roles"][role] = {
                "measured_ms": tab["measured"] / 1e6, "truth_total_ms":
                    total * 1e3 if total is not None else None,
                "gap_ms": tab["gap"] / 1e6, "ambiguous_ms": tab["ambiguous"] / 1e6,
                "wait_share": tab["wait"] / (tab["measured"] + tab["wait"])
                if tab["measured"] + tab["wait"] else 0.0,
                "classes": classes, "bursts": tab["bursts"],
            }
        res["misread"] = misread_rate(cap, truth, classify)
        res["sampling"] = realized_sampling(cap["bursts"], pid, slot)
        # Lateness is per read. Reads of several targets in one sweep carry
        # the sweep's slot number (r[6], written by the loop, independent of
        # the lateness) and must each have their own lateness, in sweep order.
        sweeps: dict = {}
        for b in cap["bursts"]:
            for r in b["reads"]:
                sweeps.setdefault((b["block"], r[6]), {}).setdefault(b["pid"], (r[0], r[2]))
        mine = [v for v in sweeps.values() if pid in v and len(v) > 1]
        bad = 0
        for v in mine:
            order = sorted(v.values())               # by start instant
            if any(b2[1] <= a2[1] for a2, b2 in zip(order, order[1:])):
                bad += 1
        res["late"] = {"min": min((v[pid][1] for v in sweeps.values() if pid in v), default=0.0),
                       "sweeps": len(mine), "shared": bad}
        out.append(res)
    return out


def inside(c: dict) -> bool:
    """True CPU inside a class's bounds, with a sampling allowance.

    The bounds are sensitivity bounds, not confidence intervals: with no wait
    and no unread stack the lower bound equals the estimate, so sampling noise
    alone puts the truth below it half the time. The check therefore allows
    3 x estimate / sqrt(reads) on each side (three Poisson standard errors).
    """
    tol = 3.0 * c["est"] / math.sqrt(c["reads"]) if c["reads"] else 0.0
    return c["lo"] - tol - 1e-6 <= c["true"] <= c["hi"] + tol + 1e-6


def check_level(results: list[dict], contention: int, say) -> tuple[bool, float]:
    """The pre-phase criteria on one contention level; returns (ok, max wait share)."""
    ok = True
    worst_wait = 0.0
    for r in results:
        m = r["roles"]["main"]
        worst_wait = max(worst_wait, m["wait_share"])
        problems = []
        for role in ("main", "worker"):
            t = r["roles"][role]
            if t["truth_total_ms"]:
                dev = abs(t["measured_ms"] - t["truth_total_ms"]) / t["truth_total_ms"]
                # 1%, or 3 ms: the fixture's clock is interpolated at the block edges
                if dev > 0.01 and abs(t["measured_ms"] - t["truth_total_ms"]) > 3.0:
                    problems.append(f"{role} schedstat {t['measured_ms']:.1f} ms vs fixture "
                                    f"clock {t['truth_total_ms']:.1f} ms ({100 * dev:.1f}%)")
            for cls, c in t["classes"].items():
                if not inside(c):
                    problems.append(f"{role}/{cls}: true {c['true']:.1f} ms outside "
                                    f"[{c['lo']:.1f}, {c['hi']:.1f}]")
        bad, checked = r["misread"]
        if checked and bad / checked >= 0.02:
            problems.append(f"misread rate {100 * bad / checked:.1f}% ({bad}/{checked})")
        if r["sampling"]["within"] < RS_INTERVAL:
            problems.append(f"only {100 * r['sampling']['within']:.1f}% of read intervals "
                            f"within 2 slots")
        if r["late"]["min"] < 0 or r["late"]["shared"]:
            problems.append(f"read lateness is not per read (min {r['late']['min']:.6f} s, "
                            f"not rising in sweep order in {r['late']['shared']} of "
                            f"{r['late']['sweeps']} shared sweeps)")
        tick = m["classes"].get("tick")
        if contention == 0 and tick and tick["lo"] < 0.7 * tick["true"]:
            problems.append(f"tick lower bound {tick['lo']:.1f} ms under 70% of true "
                            f"{tick['true']:.1f} ms")
        tk = m["classes"].get("tick", {"true": 0, "est": 0, "lo": 0, "hi": 0})
        say(f"    pid {r['pid']}: main {m['measured_ms']:.0f} ms (gap {m['gap_ms']:.0f}, "
            f"ambiguous {m['ambiguous_ms']:.0f}), wait share {100 * m['wait_share']:.0f}%, "
            f"tick true {tk['true']:.0f} est {tk['est']:.0f} [{tk['lo']:.0f}, {tk['hi']:.0f}], "
            f"misread {bad}/{checked}, intervals ok {100 * r['sampling']['within']:.1f}%"
            + ("" if not problems else "  FAIL: " + "; ".join(problems)))
        ok = ok and not problems
    return ok, worst_wait


def bracket_negative_control(say) -> bool:
    """The rejected per-sample test: on-CPU advance across one stack read.

    A child that runs without pause must still be classified as running in
    under 10% of the brackets, which is why single samples are never classified.
    """
    import _remote_debugging
    code = ("import ctypes\nctypes.CDLL(None).prctl(0x59616D61, ctypes.c_ulong(-1),0,0,0)\n"
            "print('ready', flush=True)\nx=0\nwhile True: x+=1\n")
    p = subprocess.Popen([SYSTEM_PYTHON, "-I", "-S", "-c", code], stdout=subprocess.PIPE,
                         text=True)
    try:
        p.stdout.readline()
        unw = _remote_debugging.RemoteUnwinder(p.pid, all_threads=True)
        path = f"/proc/{p.pid}/task/{p.pid}/schedstat"
        adv = 0
        for _ in range(400):
            with open(path) as fh:
                a = int(fh.read().split()[0])
            unw.get_stack_trace()
            with open(path) as fh:
                b = int(fh.read().split()[0])
            adv += b > a
            time.sleep(0.002)
    finally:
        p.kill()
        p.wait()
    say(f"  bracket test on a continuously running child: {adv}/400 brackets show an "
        f"on-CPU advance ({100 * adv / 400:.1f}%)")
    return adv / 400 < 0.10


# ===========================================================================
# Self-test: synthetic cases
# ===========================================================================

def _unit(dur: float, classes: dict, gap: float = 0.0, amb: float = 0.0) -> dict:
    """A synthetic unit; ``classes`` = {name: (lo, est, hi, reads)} in ms."""
    def role(cl):
        tab = {"measured": 0, "wait": 0, "missing": False, "body": 0, "ambiguous": amb * 1e6,
               "classes": {}, "rows": {}, "bursts": 1, "burst_wait": 0, "reads": 0,
               "unread": 0, "gap": gap * 1e6, "retried": 0, "unknown": {},
               "hole": 0.0, "spare": 0.0}
        for name, (lo, est, hi, reads) in cl.items():
            tab["classes"][name] = {"lo": lo * 1e6, "est": est * 1e6, "hi": hi * 1e6,
                                    "reads": reads, "body": est * 1e6, "wait": 0,
                                    "spare_in": 0.0}
            tab["measured"] += est * 1e6
        tab["measured"] += (gap + amb) * 1e6
        return tab
    return {"dur": dur, "main": role(classes), "worker": role({})}


def synthetic_cases(say) -> bool:
    ok = True

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal ok
        ok = ok and cond
        say(f"  {'ok  ' if cond else 'FAIL'} {name}{(' — ' + detail) if detail else ''}")

    every = lambda p, b: True                           # noqa: E731

    # --- ordering ---------------------------------------------------------
    units = {(p, b): _unit(60, {"A": (10, 10, 10, 100), "B": (4, 4, 4, 100)})
             for p in range(6) for b in range(3)}
    o = order_classes(units, "main", every)
    check("clear lead is ordered", [(a, b) for a, b, _ in o["ordered"]] == [("A", "B")])
    units_g = {k: _unit(60, {"A": (10, 10, 10, 100), "B": (4, 4, 4, 100)}, gap=7)
               for k in units}
    o = order_classes(units_g, "main", every)
    check("ambiguous CPU given to the runner-up reverses the order -> not ordered",
          not o["ordered"] and o["unordered"][0][2] == "bounds overlap")
    units_m = {(p, b): _unit(60, {"A": (30, 30, 30, 100) if p == 0 else (3, 3, 3, 100),
                                  "B": (4, 4, 4, 100)}) for p in range(6) for b in range(3)}
    o = order_classes(units_m, "main", every)
    check("one monitor supplies all of A's lead -> not ordered",
          not o["ordered"] and "left out" in o["unordered"][0][2], o["unordered"][0][2])
    units_b = {(p, b): _unit(60, {"A": (30, 30, 30, 100) if b == 0 else (3, 3, 3, 100),
                                  "B": (4, 4, 4, 100)}) for p in range(6) for b in range(4)}
    o = order_classes(units_b, "main", every)
    check("one ON block supplies all of A's lead -> not ordered",
          not o["ordered"] and "left out" in o["unordered"][0][2])
    units_f = {(p, b): _unit(60, {"A": (10, 10, 10, 10), "B": (4, 4, 4, 100)})
               for p in range(6) for b in range(3)}
    o = order_classes(units_f, "main", every)
    check("under 200 reads -> not ordered", not o["ordered"])
    o = order_classes(units, "main", every)
    check("conditional sensitivity is printed as a share, and decides nothing",
          abs(o["ordered"][0][2] - 0.3) < 1e-9)

    # --- waiting term (negative control) ---------------------------------
    burst = {"run0": 0, "run1": 2_000_000, "wait0": 0, "wait1": 8_000_000,
             "reads": [[i * 0.00025, i * 0.00025, 0.0, 0 if i < 32 else 1] for i in range(40)]}
    cl = lambda b, r: ("A" if r[3] == 0 else "B", "", "")      # noqa: E731
    parts = burst_parts(burst, cl, 0.00025)
    check("a class read only while the thread waited gets a lower bound of zero",
          parts["classes"]["A"]["lo"] == 0.0 and parts["classes"]["B"]["hi"] == 2_000_000,
          "all 8 ms of waiting may have fallen on A, whose reads are 80% of the burst")
    check("negative control: without the waiting term A's lower bound would be 1.6 ms "
          "although it may have used no CPU", 0.8 * parts["body"] == 1_600_000)

    # --- read holes ------------------------------------------------------
    def hb(times):
        return {"pid": 1, "role": "main", "run0": 0, "run1": 10_000_000, "wait0": 0,
                "wait1": 0, "reads": [[t, t, 0.0, 0] for t in times]}
    cl1 = lambda b, r: ("A", "", "")                                   # noqa: E731
    full = burst_parts(hb([i * 0.00025 for i in range(40)]), cl1, 0.00025)
    holed = burst_parts(hb([i * 0.00025 for i in range(20)]
                           + [0.008 + i * 0.00025 for i in range(20)]), cl1, 0.00025)
    check("a burst read without holes gives its whole body to the class",
          full["classes"]["A"]["lo"] == 10_000_000 and full["hole"] == 0)
    check("a 3 ms hole in a 13 ms burst leaves the lower bound without the hole's share",
          6_500_000 < holed["classes"]["A"]["lo"] < 8_000_000
          and holed["classes"]["A"]["hi"] == 10_000_000 and not holed["ambiguous"],
          f"lower {holed['classes']['A']['lo'] / 1e6:.2f} ms, hole "
          f"{holed['hole'] / 1e6:.2f} ms of 10")
    check("a burst that is mostly hole is ambiguous as a whole",
          burst_parts(hb([0.0, 0.00025, 0.01]), cl1, 0.00025)["ambiguous"] == "sparse")

    # --- unread CPU reaches classes absent from the burst (end to end) -----
    def e2e(unread_in_a: int):
        """6 monitors x 3 ON blocks. Per unit: 10 bursts of 4 ms showing A in
        20 reads (``unread_in_a`` of them unread), 2 bursts of 1 ms showing B."""
        cap = {"burst_slot": 0.0005, "blocks": [{"kind": "off"}] + [
                   {"kind": k} for _ in range(3) for k in ("on", "off")],
               "boundaries": [], "bursts": [], "targets": {str(p): {} for p in range(1, 7)},
               "stacks": [[["/x/.aitask-scripts/a.py", "fa"]], [["/x/.aitask-scripts/b.py", "fb"]]],
               "tasks": []}
        per_block = 10 * 4_000_000 + 2 * 1_000_000
        for i in range(8):
            cap["boundaries"].append({"mono": 60.0 * i, "wall": 60.0 * i, "targets": {
                str(p): {"threads": {str(p): [per_block * (i // 2), 0]}}
                for p in range(1, 7)}})
        for block in (1, 3, 5):
            for p in range(1, 7):
                run = per_block * (block // 2)
                for k in range(12):
                    body, sid = (4_000_000, 0) if k < 10 else (1_000_000, 1)
                    ts = 60.0 * block + 1 + k
                    reads = [[ts + j * 0.0005, ts + j * 0.0005, 0.0,
                              -1 if (sid == 0 and j < unread_in_a) else sid, TASK_NONE, 1]
                             for j in range(20)]
                    cap["bursts"].append({"pid": p, "tid": p, "role": "main", "block": block,
                                          "t0": ts, "t1": ts + 0.01, "run0": run,
                                          "run1": run + body, "wait0": 0, "wait1": 0,
                                          "reads": reads})
                    run += body
        cl2 = make_classifier(cap, lambda f: "/.aitask-scripts/" in f,
                              [("fa", "A"), ("fb", "B")], [])
        return order_classes(unit_tables(cap, cl2), "main", every)
    o = e2e(0)
    check("end to end: A (40 ms per block) is ordered above B (2 ms) when every read is read",
          [(a, b) for a, b, _ in o["ordered"]] == [("A", "B")])
    o = e2e(12)
    cb = o["pooled"]["classes"]["B"]
    check("end to end: with 60% of the reads in A's bursts unread, that CPU reaches B's "
          "upper bound although no read of those bursts shows B, and A is not ordered above B",
          not o["ordered"] and cb["hi"] > o["pooled"]["classes"]["A"]["lo"]
          and abs(cb["hi"] - 100.0 * (2 + 24) / 60000.0) < 1e-6,
          f"B upper {cb['hi']:.4f}% of a core, A lower {o['pooled']['classes']['A']['lo']:.4f}%")

    # --- per-monitor rates and exposure ----------------------------------
    r5 = monitor_rate([(0.6, 60, True)] * 5)
    r3 = monitor_rate([(0.6, 60, True)] * 3 + [(9.9, 60, False)] * 2)
    check("same steady rate with 5 and with 3 valid blocks", abs(r5 - 1.0) < 1e-9 and abs(r3 - 1.0) < 1e-9, f"{r5} {r3}")
    check("a monitor valid in 2 blocks is dropped",
          monitor_rate([(0.6, 60, True)] * 2 + [(0.6, 60, False)] * 3) is None)
    big = {(p, b): _unit(60, {"A": (5, 5, 5, 100)}) for p in range(15) for b in range(3)}
    small = {(p, b): _unit(60, {"A": (5, 5, 5, 100)}) for p in range(5) for b in range(3)}
    pa, pb = pooled(class_rates(big, "main", every)), pooled(class_rates(small, "main", every))
    check("groups of 15 and 5 with identical per-monitor data are not separated",
          abs(pa["classes"]["A"]["lo"] - pb["classes"]["A"]["lo"]) < 1e-9
          and not (pa["classes"]["A"]["lo"] > pb["classes"]["A"]["hi"]))

    # --- sample mix -------------------------------------------------------
    check("mix: D = 100 gives shares", mix_bounds(60, 0, 200, 0.47) is not None)
    check("mix: D just under 50 gives no shares", mix_bounds(60, 0, 200, 0.725) is None)
    check("mix: D = 0 gives no shares", mix_bounds(60, 0, 200, 0.97) is None)
    check("mix: D negative gives no shares", mix_bounds(60, 0, 200, 1.2) is None)
    lines: list[str] = []
    mixu = {(p, b): _unit(60, {"A": (10, 10, 10, 1000)}) for p in range(6) for b in range(3)}
    for u in mixu.values():
        u["main"]["rows"] = {("A", "row A", "framework"): 390, ("A", "row B", "framework"): 610}
    print_rows(mixu, "main", every, lines.append, {"A": 1.0})
    text = "\n".join(lines)
    check("offsetting error cannot be detected, so level 2 never says CPU ordering",
          "sample-mix share" in text and "implied CPU, if sampling is even" in text
          and "CPU ordering" not in text and "CPU ranking" not in text)

    # --- host state -------------------------------------------------------
    check("5 cycles, 4 busy -> busy window", window_name(["busy"] * 4 + ["quiet"]) == "busy window")
    check("10 cycles, 4 busy -> mixed", window_name(["busy"] * 4 + ["quiet"] * 6) == "mixed")
    check("10 cycles, 8 busy -> busy window",
          window_name(["busy"] * 8 + ["quiet"] * 2) == "busy window")
    check("both OFF flanks quiet, ON busy -> quiet with a crossing flag",
          cycle_state(0.5, 0.5) == "quiet" and threshold_crossing("quiet", 1.2))
    check("one flank busy, one quiet -> between", cycle_state(1.1, 0.5) == "between")
    crossed, same = historical(1.1, 3.0, 75)
    check("busy at 1.1% and load 3: crossed, historical state not reproduced",
          crossed.startswith("crossed the busy threshold") and same.endswith("not reproduced"))
    check("OFF rate is exposure-weighted over both flanks",
          abs(off_rate([(0.6, 60.0), (0.12, 30.0)]) - 0.8) < 1e-9)
    check("a cycle with an invalid flank is left out", off_rate([(0.6, 60.0), (0.0, 0.0)]) is None)

    # --- sampler effects --------------------------------------------------
    def cyc(s_on, s_off, c_on, c_off, ns=8, nc=30):
        return {"sampled": {p: (s_on, s_off) for p in range(ns)},
                "control": {100 + p: (c_on, c_off) for p in range(nc)}}
    e = effects([cyc(0.82, 1.02, 1.02, 1.02)] * 3)
    check("threshold-crossing case: differential effect is -19.6% and is refused",
          abs(e["diff"] + 19.6) < 0.1 and cycle_state(1.02, 1.02) == "busy"
          and threshold_crossing("busy", 0.82)
          and effect_outcome(e, {"diff": 1.0, "shared": 1.0, "n": 6}) == "exceeded",
          f"{e['diff']:.1f}%")
    busy3 = [cyc(1.25, 1.1, 1.1, 1.1)] * 3
    quiet2 = [cyc(0.35, 0.5, 0.5, 0.5)] * 2
    allc = effects(busy3 + quiet2)
    only = effects(busy3)
    check("same-blocks case: the pooled effect would pass, the busy set alone is +13.6% and "
          "refused",
          abs(allc["diff"]) < EFFECT_LIMIT and abs(only["diff"] - 13.6) < 0.1
          and effect_outcome(only, {"diff": 1, "shared": 1, "n": 6}) == "exceeded",
          f"pooled {allc['diff']:.1f}% busy {only['diff']:.1f}%")
    check("the quiet set of 2 cycles is exploratory", effects(quiet2) is None)
    check("a control group reduced to 4 gives no effect verdict",
          effect_outcome(effects([cyc(1, 1, 1, 1, nc=4)] * 3), {"diff": 1, "shared": 1, "n": 6})
          == "unresolved")
    good = {"diff": 1.0, "shared": 0.5, "k": 3}
    check("matched noise: fewer than six matched replays is unresolved",
          effect_outcome(good, resolution([good] * 2)) == "unresolved")
    check("matched noise: six matched replays resolve",
          effect_outcome(good, resolution([{"diff": d, "shared": 0.2} for d in
                                           (0.5, -0.5, 1.0, -1.0, 0.3, -0.3)])) == "passed")
    check("resolution worse than 5% is unresolved",
          effect_outcome(good, resolution([{"diff": d, "shared": 0.2} for d in
                                           (5, -5, 4, -4, 6, -6)])) == "unresolved")
    check("a replay schedule is 11 minutes by default and 21 for the retry",
          replay_minutes({"cycles": 5, "on": 60, "off": 60}) == 11
          and replay_minutes({"cycles": 10, "on": 60, "off": 60}) == 21)

    # --- realized sampling ------------------------------------------------
    slot = 0.00025

    def mk(pid, t0, n, step, late0=0.0, late1=0.0):
        reads = [[t0 + i * step, t0 + i * step + 1e-5, late0 + (late1 - late0) * i / max(n - 1, 1),
                  0] for i in range(n)]
        return {"pid": pid, "t0": t0, "t1": t0 + n * step, "reads": reads}
    good_b = [mk(1, i * 0.1, 40, slot) for i in range(20)]
    check("realized sampling: nominal reads pass", realized_sampling(good_b, 1, slot)["ok"])
    thin = [mk(1, i * 0.1, 24, slot / 0.6) for i in range(20)]
    check("realized sampling: 60% of the nominal read rate fails",
          not realized_sampling(thin, 1, slot)["ok"])
    crowd = ([mk(1, i * 0.1, 40, slot) for i in range(20)]
             + [mk(1, 5 + i * 0.1, 20, 2 * slot) for i in range(20)]
             + [mk(2, 5 + i * 0.1, 40, slot) for i in range(20)])
    rs = realized_sampling(crowd, 1, slot)
    check("realized sampling: reads thinning to 50% while another target is busy fails",
          not rs["ok"] and rs["crowd"] is not None and rs["crowd"] < RS_CROWD,
          f"crowding ratio {rs['crowd']:.2f}")
    rising = [mk(1, i * 0.1, 40, slot, 0.0, 0.0004) for i in range(20)]
    check("realized sampling: rising lateness inside bursts fails",
          not realized_sampling(rising, 1, slot)["ok"])

    empty = [mk(1, 0.0, 20, 0.001), {"pid": 1, "t0": 0.5, "t1": 0.68, "reads": []}]
    rs = realized_sampling(empty, 1, 0.001)
    check("realized sampling: a 180 ms burst without a read counts in the duration "
          "(20 reads in 200 ms at a 1 ms slot fail)", not rs["ok"] and rs["rate"] < 0.15,
          f"rate {rs['rate']:.2f}")

    # --- effects drop nothing --------------------------------------------
    full = [cyc(1.0, 1.0, 1.0, 1.0)] * 4
    holed = cyc(1.0, 1.0, 1.0, 1.0)
    holed["sampled"][0] = (1.0, None)
    check("effects: a cycle with one missing rate gives no result for the whole set "
          "(never four checked cycles for five ranked ones)",
          effects(full + [holed]) is None and effects(full)["k"] == 4)

    z = effects([{"sampled": {i: (0.0, 0.0) for i in range(5)},
                  "control": {i: (0.0, 0.0) for i in range(5)}}] * 3)
    zw = effects([{"sampled": {i: (0.02, 0.0) for i in range(5)},
                   "control": {i: (0.0, 0.0) for i in range(5)}}] * 3, zero_baseline_ok=True)
    check("effects: a zero control OFF rate gives no result for CPU; for wait it gives the "
          "absolute effect and no relative one",
          z is None and zw["diff"] is None and zw["zero_baseline"]
          and abs(zw["abs_diff"] - 0.02) < 1e-12)

    # --- recorder: worker threads by identity -----------------------------
    led = ls.WorkerLedger()
    a = led.update({"11": [5_000, 10], "12": [9_000, 20]})
    b = led.update({"11": [6_000, 10]})                        # thread 12 exited
    c = led.update({"11": [6_500, 10], "13": [300, 0]})        # thread 13 born
    check("recorder: a worker that exits does not lower the monitor's CPU, and is counted "
          "as lost", a == [14_000, 30, 0] and b == [15_000, 30, 1] and c == [15_800, 30, 1],
          f"{a} {b} {c} (the sum over the threads present would have gone 14000 -> 6000)")

    def line(t, lost, wk):
        return {"k": "cpu", "t": t, "load": 1.0, "m": {"5": [1, int(t * 1e6), 0, wk, 0, 4, lost, 9]}}
    ser = Series([line(0.0, 0, 1000), line(30.0, 0, 2000), line(60.0, 1, 2500)])
    check("recorder data: an interval across a lost thread is unresolved for the other "
          "threads and for the total, and still gives the main thread",
          ser.cpu_over(5, 1, 0.0, 60.0, "workers") is None
          and ser.cpu_over(5, 1, 0.0, 60.0, "all") is None
          and ser.cpu_over(5, 1, 0.0, 60.0, "main") is not None
          and ser.cpu_over(5, 1, 0.0, 30.0, "workers") is not None)
    old = {"k": "cpu", "t": 0.0, "load": 1.0, "m": {"5": [1, 0, 0, 9_000_000_000, 0, 4]}}
    new = {"k": "cpu", "t": 60.0, "load": 1.0,
           "m": {"5": [1, 60_000_000, 0, 11_400_000_000, 0, 4, 0, 9]}}
    mixed = Series([old, new])
    check("recorder data: across the change of line format (same thread count, a worker "
          "lost in between) there is no worker rate and no total, only the main thread",
          mixed.cpu_over(5, 1, 0.0, 60.0, "workers") is None
          and mixed.cpu_over(5, 1, 0.0, 60.0, "all") is None
          and mixed.cpu_over(5, 1, 0.0, 60.0, "main") is not None,
          "the subtraction would have given 4.0% of a core")
    check("busy trigger: the rate comes from monitors present in both samples; one that "
          "started in between (large lifetime total) does not move it",
          abs(ls.matched_rate({"1": (1, 0, 0), "2": (1, 5e9, 0)},
                              {"1": (1, 6e8, 0), "2": (1, 5.6e9, 0), "3": (1, 9e10, 0)},
                              60.0) - 1.0) < 1e-9
          and ls.matched_rate({"1": (1, 0, 0)}, {"1": (2, 6e8, 0)}, 60.0) is None)

    # --- subscription -----------------------------------------------------
    servers = {900: "/run/x/monitor-a.sock"}
    mons = {1: {"args": [], "server_switch": ""}, 2: {"args": ["--interval", "2"],
                                                       "server_switch": ""},
            3: {"args": [], "server_switch": ""}}
    ss = ("u_str ESTAB 0 0 /run/x/monitor-a.sock 500 * 101 users:((\"python\",pid=900,fd=5))\n"
          "u_str ESTAB 0 0 /run/x/monitor-a.sock 501 * 102 users:((\"python\",pid=900,fd=6))\n"
          "u_str ESTAB 0 0 * 101 * 500 users:((\"python\",pid=1,fd=4))\n"
          "u_str ESTAB 0 0 * 102 * 501 users:((\"python\",pid=2,fd=4))\n"
          "u_str ESTAB 0 0 * 103 * 777 users:((\"python\",pid=3,fd=4))\n")
    st = ls.subscription_states(mons, servers, ss)
    check("subscription: paired with the server -> subscribed",
          st[1] == {"state": ls.SUBSCRIBED, "inode": 101})
    check("subscription: --interval is in-process although connected",
          st[2]["state"] == ls.IN_PROCESS)
    check("subscription: no peer at the server -> not connected",
          st[3]["state"] == ls.NOT_CONNECTED)
    check("subscription: a failed ss gives unverified",
          ls.subscription_states(mons, servers, None)[1]["state"] == ls.UNVERIFIED)
    snaps = [(t, ls.SUBSCRIBED, 101) for t in (0, 15, 30, 45, 60, 75)]
    check("subscribed over a block with the same inode at both boundaries",
          subscribed_over(snaps, 10, 70, [101, 9], [101]))
    check("a socket inode that changed between the boundaries drops the block",
          not subscribed_over(snaps, 10, 70, [101], [202]))
    check("a not-connected snapshot inside the block drops it",
          not subscribed_over(snaps[:2] + [(30, ls.NOT_CONNECTED, None)] + snaps[3:], 10, 70,
                              [101], [101]))

    # --- sizes and assignment --------------------------------------------
    def mon(n, cell, project="p", base=0):
        kind, shadow = cell.split("/")
        return {str(base + i): {"project": project, "cell": cell, "start": 1,
                                "neighbour": "frozen" if kind == "frozen" else "live:claude",
                                "code_rev": "r1", "code_ambiguous": False,
                                "shadow": shadow == "shadow"} for i in range(n)}
    check("sizes: a group of 15 gives one window of 7", ls.window_plan(15) == [7])
    check("sizes: a group of 31 gives two windows of 8", ls.window_plan(31) == [8, 8])
    check("sizes: groups of 6, 4 and 3 are infeasible",
          ls.window_plan(6) == ls.window_plan(4) == ls.window_plan(3) == [])
    m15 = mon(15, "frozen/noshadow")
    a = ls.make_assignment(m15, set(range(15)), "p", "frozen", 1, set())
    check("assign: 15 -> 7 sampled, 8 controls",
          len(a["sampled"]) == 7 and len(a["groups"]["frozen"]["controls"]) == 8)
    m31 = mon(31, "frozen/noshadow")
    a1 = ls.make_assignment(m31, set(range(31)), "p", "frozen", 1, set())
    a2 = ls.make_assignment(m31, set(range(31)), "p", "frozen", 2, set(a1["sampled"]))
    check("assign: the second window of 31 is disjoint from the first",
          len(a1["sampled"]) == len(a2["sampled"]) == 8
          and not set(a1["sampled"]) & set(a2["sampled"]))
    mixed = {**mon(12, "live/shadow"), **mon(8, "live/noshadow", base=100)}
    a = ls.make_assignment(mixed, {int(p) for p in mixed}, "p", "live", 3, set())
    leak = any(set(g["controls"]) & set(a["sampled"]) for g in a["groups"].values())
    check("assign: no sampled pid is among any group's controls", not leak)
    check("assign: an overlapping group left under 5 on a side is marked not usable",
          a["groups"]["shadow"]["usable"] == (len(a["groups"]["shadow"]["sampled"]) >= 5
                                              and len(a["groups"]["shadow"]["controls"]) >= 5))
    try:
        ls.make_assignment(mon(12, "frozen/noshadow"), set(range(12)), "p", "frozen", 1,
                           set(range(4, 12)))
        refused = False
    except ValueError:
        refused = True
    check("assign: refuses when fewer than 5 monitors are left to sample", refused)
    flagged = mon(15, "frozen/noshadow")
    for i in range(3):
        flagged[str(i)]["code_ambiguous"] = True
    a = ls.make_assignment(flagged, set(range(15)), "p", "frozen", 1, set())
    used = set(a["sampled"]) | set(a["groups"]["frozen"]["controls"])
    check("assign: three monitors with an ambiguous code revision are neither "
          "sampled nor controls (12 left: 6 and 6)",
          not used & {0, 1, 2} and a["older_code"] == [0, 1, 2] and len(a["sampled"]) == 6
          and len(a["groups"]["frozen"]["controls"]) == 6)
    split = mon(20, "frozen/noshadow")
    for i in range(8):
        split[str(i)]["code_rev"] = "r2"
    a = ls.make_assignment(split, set(range(20)), "p", "frozen", 1, set())
    used = set(a["sampled"]) | set(a["groups"]["frozen"]["controls"])
    check("assign: 12 monitors proven on one code revision and 8 on another: the capture "
          "takes the 12 only (6 sampled, 6 controls), names its revision and lists the 8",
          a["revision"] == "r1" and used == set(range(8, 20)) and len(a["sampled"]) == 6
          and a["other_revision"] == list(range(8)))
    for i in range(8, 12):
        split[str(i)]["code_rev"] = "r3"
    try:
        ls.make_assignment(split, set(range(20)), "p", "frozen", 1, set())
        refused = False
    except ValueError:
        refused = True
    check("assign: 20 monitors on three revisions (8, 4, 8): refused, no revision has 10",
          refused)
    untracked = mon(15, "frozen/noshadow")
    for v in untracked.values():
        del v["code_rev"], v["code_ambiguous"]
    try:
        ls.make_assignment(untracked, set(range(15)), "p", "frozen", 1, set())
        refused = False
    except ValueError:
        refused = True
    check("assign: monitors without a tracked code revision: refused", refused)
    for v in flagged.values():
        v["code_ambiguous"] = True
    try:
        ls.make_assignment(flagged, set(range(15)), "p", "frozen", 1, set())
        refused = False
    except ValueError:
        refused = True
    check("assign: a group made entirely of such monitors is refused", refused)
    import tempfile
    with tempfile.TemporaryDirectory() as repo:
        mdir = os.path.join(repo, ".aitask-scripts", "monitor")
        ldir = os.path.join(repo, ".aitask-scripts", "lib")
        os.makedirs(mdir)
        os.makedirs(ldir)

        def put(path, text, when):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            os.utime(path, (when, when))
        base_t = time.time() - 10_000
        put(os.path.join(mdir, "minimonitor_app.py"),
            "import helper\n\ndef f():\n    from deep import x\n", base_t)
        put(os.path.join(ldir, "helper.py"), "a = 1\n", base_t)
        put(os.path.join(ldir, "deep.py"), "x = 1\n", base_t)
        put(os.path.join(ldir, "unrelated.py"), "u = 1\n", base_t)
        genv = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)

        def git(*cmd):
            subprocess.run(["git", "-C", repo, "-c", "user.name=t",
                            "-c", "user.email=t@example.invalid", *cmd],
                           check=True, env=genv, capture_output=True)
        git("init", "-q")
        git("add", "-A")
        git("commit", "-q", "-m", "one")
        v1 = ls.code_version(repo, {})
        t_old = v1["since"]
        check("code revision: the import closure holds the entry script, its import and an "
              "import made inside a function, not an unrelated file",
              v1["files"] == 3 and v1["rev"] is not None)
        put(os.path.join(ldir, "unrelated.py"), "u = 2\n", time.time())
        check("code revision: an edit of a file outside the closure changes nothing",
              ls.code_version(repo, {})["rev"] == v1["rev"]
              and ls.code_version(repo, {})["since"] == t_old)
        put(os.path.join(ldir, "deep.py"), "x = 22222\n", time.time())
        git("add", "-A")
        git("commit", "-q", "-m", "two")
        v2 = ls.code_version(repo, {})
        t_started = time.time() + 5         # a monitor launched now, under revision two
        check("code revision: a commit that changes a closure file gives another revision",
              v2["rev"] != v1["rev"])
        time.sleep(1.1)
        git("checkout", "-q", "HEAD~1", "--", ".")                 # roll the checkout back
        v3 = ls.code_version(repo, {})
        check("code revision: after a rollback to the first commit the revision is the first "
              "one again (content, not time), and a monitor launched under the second one "
              "is ambiguous although the commit timestamp moved backward",
              v3["rev"] == v1["rev"] and v3["since"] > v2["since"] - 1e-6
              and ls.code_ambiguous(time.time() - 0.5, v3)
              and not ls.code_ambiguous(v3["since"] + 10, v3),
              f"rev {v1['rev'][:6]} -> {v2['rev'][:6]} -> {v3['rev'][:6]}")
        del t_started
    plan = ls.plan_sizes({**mon(15, "frozen/noshadow"), **mon(4, "live/shadow", base=50)},
                         set(range(15)) | set(range(50, 54)), {})
    check("sizes: the small group is listed as infeasible",
          any("live (4" in s for s in plan["p"]["infeasible"]), str(plan["p"]["infeasible"]))
    return ok


def _scenario(before_min: float = 80.0, n_sampled: int = 8, n_controls: int = 12,
              on_delta: float = 0.0, hash_ok: bool = True, drop_boundary: bool = False,
              wait_factor: float = 0.02, thin: int = 0, unsubscribed: int = 0,
              live_group: bool = False, drop_last_off: int = 0,
              ref_disconnected: bool = False, worker_exit: bool = False,
              no_boundary_sockets: bool = False, ref_drop_sampled: int = 0,
              stale: tuple = (), wait_on_delta: float = 0.0, legacy_until_on: bool = False,
              rev_change_in_on: int = 0, untracked_rev: bool = False,
              control_rev: str = "r1", assign_rev: str | None = "r1",
              ref_rev: str = ""):
    """A synthetic live window: recorder lines, a capture and its assignment.

    Every monitor uses 0.3% of a core on its main thread and 0.1% on the
    others, with 1% noise per 5 s. Sampled main-thread CPU is 90% in bursts
    whose reads are 70% refresh tick and 30% stream update.
    """
    rng = random.Random(11)
    t0 = 1_000_000.0
    tc = t0 + before_min * 60.0
    end = tc + 12 * 60.0
    sampled = list(range(1000, 1000 + n_sampled))
    controls = list(range(2000, 2000 + n_controls))
    live_s = list(range(3000, 3005)) if live_group else []
    live_c = list(range(4000, 4004)) if live_group else []
    pids = sampled + controls + live_s + live_c
    on_spans = [(tc + 60.0 * i, tc + 60.0 * (i + 1)) for i in range(1, 11, 2)]

    def in_on(t):
        return any(a <= t < b for a, b in on_spans)

    recs, cum, at = [], {p: [0.0, 0.0, 0.0] for p in pids}, {}
    t = t0
    step = 0
    while t <= end:
        if step:
            for p in pids:
                k = (1.0 + on_delta) if (p in sampled and in_on(t - 5.0)) else 1.0
                cum[p][0] += 5.0 * 3e6 * k * (1 + rng.gauss(0, 0.01))
                cum[p][1] += 5.0 * 1e6 * (1 + rng.gauss(0, 0.01))
                kw = (1.0 + wait_on_delta) if (p in sampled and in_on(t - 5.0)) else 1.0
                cum[p][2] += 5.0 * 3e6 * wait_factor * kw
        at[round(t - t0)] = {p: tuple(v) for p, v in cum.items()}
        last_off = tc + 600.0 <= t <= tc + 660.0
        # a worker thread of each control exits in the middle of ON block 3
        lost = lambda p: 1 if (worker_exit and p in controls and t > tc + 210.0) else 0  # noqa: E731
        ref_gap = t < tc - 60.0
        # legacy recorder lines (6 fields) up to the middle of ON block 3
        fields = 6 if (legacy_until_on and t <= tc + 210.0) else 8
        recs.append({"k": "cpu", "t": t, "load": 1.0,
                     "m": {str(p): [1, int(cum[p][0]), int(cum[p][2]),
                                    int(cum[p][1]), 0, 4, lost(p), 7][:fields] for p in pids
                           if not (last_off and p in sampled[:drop_last_off])
                           and not (ref_gap and p in sampled[:ref_drop_sampled])}})
        if step % 3 == 0:
            sub = {}
            for p in pids:
                off = ((p in sampled[:unsubscribed] and tc + 180 <= t <= tc + 540)
                       or (ref_disconnected and t < tc - 60))
                sub[str(p)] = [ls.NOT_CONNECTED, None] if off else [ls.SUBSCRIBED, p + 7]
            snap = {"k": "sub", "t": t, "sub": sub}
            if step % 12 == 0:
                snap["k"] = "groups"
                snap["monitors"] = {
                    str(p): {"project": "p", "start": 1, "shadow": False,
                             "cell": "live/noshadow" if p >= 3000 else "frozen/noshadow",
                             "code_ambiguous": p in stale,
                             # the checkout's code changes inside ON block
                             # ``rev_change_in_on`` (1-based) and changes back
                             # two minutes later
                             "code_rev": ("r2" if rev_change_in_on and 0 <= t - (
                                 tc + 120.0 * rev_change_in_on - 30.0) < 120.0
                                 else ref_rev if ref_rev and t < tc - 60
                                 else control_rev if p not in sampled else "r1"),
                             "neighbour": "live:x" if p >= 3000 else "frozen"} for p in pids}
                if untracked_rev:               # a snapshot of the earlier recorder
                    for m in snap["monitors"].values():
                        del m["code_ambiguous"], m["code_rev"]
            recs.append(snap)
        t += 5.0
        step += 1
    stacks = [[["/x/.aitask-scripts/monitor/minimonitor_app.py", "MiniMonitorApp._tick_refresh"]],
              [["/x/.aitask-scripts/monitor/status_client.py", "MonitorClient._reader_loop"]]]
    with open(CAPTURE, "rb") as fh:
        import hashlib
        digest = hashlib.sha256(fh.read()).hexdigest()
    targets = sampled + live_s
    cap = {"label": "synthetic", "profile": "mid", "cycles": 5, "on": 60.0, "off": 60.0,
           "mode": "live", "sha256": digest if hash_ok else "0" * 64, "burst_slot": 0.0005,
           "blocks": [{"kind": "on" if i % 2 else "off"} for i in range(11)],
           "boundaries": [], "bursts": [], "stacks": stacks, "tasks": [],
           "targets": {str(p): {"start": 1} for p in targets}}
    for i in range(12):
        snap = at[round(tc + 60.0 * i - t0)]
        cap["boundaries"].append({
            "wall": tc + 60.0 * i, "mono": tc + 60.0 * i, "load": 1.0,
            "targets": {str(p): {"threads": {str(p): [int(snap[p][0]),
                                                      int(snap[p][0] * wait_factor)],
                                             str(p + 100000): [int(snap[p][1]), 0]},
                                 "sockets": None if no_boundary_sockets else [p + 7],
                                 "start": 1} for p in targets}})
    for block, (a, _b) in zip(range(1, 11, 2), on_spans):
        for n, p in enumerate(targets):
            run0 = cap["boundaries"][block]["targets"][str(p)]["threads"].get(str(p), [0, 0])[0]
            run1 = cap["boundaries"][block + 1]["targets"][str(p)]["threads"][str(p)][0]
            body = int((run1 - run0) * 0.9 / 25)
            gap = int((run1 - run0) * 0.1 / 25)
            spacing = 0.001 if n < thin else 0.0005
            run = run0
            for k in range(25):
                ts = a + 1.0 + k * 2.0
                run += gap
                reads = [[ts + j * spacing, ts + j * spacing + 1e-5, 0.0, 0 if j < 14 else 1,
                          TASK_NONE, 1] for j in range(20)]
                cap["bursts"].append({
                    "pid": p, "tid": p, "role": "main", "block": block, "t0": ts,
                    "t1": ts + 20 * spacing, "run0": run, "run1": run + body,
                    "wait0": 0, "wait1": int(body * wait_factor), "reads": reads})
                run += body
    if drop_boundary:
        del cap["boundaries"][4]["targets"][str(sampled[0])]["threads"][str(sampled[0])]
    groups = {"frozen": {"sampled": sampled, "controls": controls, "usable": True}}
    if live_group:
        groups["live"] = {"sampled": live_s, "controls": live_c, "usable": False}
    assign = {"project": "p", "group": "frozen", "sampled": targets, "groups": groups}
    if assign_rev:
        assign["revision"] = assign_rev
    return cap, assign, Series(recs)


def live_report_cases(say) -> bool:
    """The gates of the live report, on synthetic windows."""
    global CAPTURE_DIR
    ok = True
    saved = CAPTURE_DIR
    CAPTURE_DIR = os.path.join(HERE, "no-such-directory")

    def run(**kw):
        cap, assign, series = _scenario(**kw)
        classify = make_classifier(cap, live_is_framework, LIVE_CLASSES, LIVE_ROWS,
                                   LIVE_TASKS, LIVE_ROW_FILES)
        lines: list[str] = []
        report_live(cap, assign, series, classify, out=lines.append, validated={"mid": 0.3})
        return "\n".join(lines)

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal ok
        ok = ok and cond
        say(f"  {'ok  ' if cond else 'FAIL'} {name}{(' — ' + detail) if detail else ''}")

    try:
        text = run()
        check("a clean window: passed, and refresh tick is ordered above stream update",
              "EXPLORATORY" not in text and "-> passed" in text
              and "refresh tick (timer)  above  stream update from the status server" in text)
        check("it prints 66 minutes of matched data from 6 replays (the stretch at the very "
              "start of the recording has no subscription snapshot before it and does "
              "not count)",
              "from 6 matched replays (66 min" in text)
        text = run(hash_ok=False)
        check("refusal: a foreign hash",
              "EXPLORATORY" in text and "hash is not the validated one" in text
              and "  above  " not in text)
        text = run(drop_boundary=True)
        check("refusal: a missing schedstat boundary reading",
              "EXPLORATORY" in text and "boundary reading is missing" in text)
        text = run(wait_factor=1.0)
        check("refusal: a wait share above the validated range",
              "EXPLORATORY" in text and "wait share above the validated range" in text)
        text = run(before_min=25.0)
        check("matched noise: one replay leaves the block set unresolved",
              "from 1 matched replays (11 min" in text and "sampler effect unresolved" in text
              and "  above  " not in text)
        text = run(on_delta=0.15)
        check("a differential effect of +15% is exceeded and refused",
              "-> exceeded" in text and "sampler effect exceeded" in text)
        text = run(thin=4)
        check("four of eight targets read at half the nominal rate: the group is not ordered",
              text.count("FAILED") == 4
              and "fewer than 5 sampled targets pass the realized-sampling check" in text
              and "  above  " not in text)
        text = run(unsubscribed=1)
        check("a monitor not connected during three ON blocks is dropped and listed apart",
              "after the exposure filter: 7 sampled" in text
              and "not subscribed or not verified in at least one ON block: 1 monitors" in text
              and "EXPLORATORY" not in text)
        text = run(unsubscribed=4)
        check("four sampled monitors left after the filter: no ordering",
              "after the exposure filter: 4 sampled" in text
              and "fewer than 5 sampled or 5 control monitors after the filter" in text)
        text = run(drop_last_off=4)
        check("four sampled monitors without a rate in the last OFF block: they leave the "
              "cohort, no five-cycle ordering rests on four checked cycles",
              "after the exposure filter: 4 sampled" in text and "  above  " not in text
              and "EXPLORATORY" in text)
        text = run(drop_last_off=2)
        check("two such monitors: the other six carry the effect check, its resolution and "
              "the ordering, over all five cycles",
              "cohort used by the effect check, its resolution and the tables: 6 sampled, "
              "12 controls, cycles [1, 3, 5, 7, 9]" in text and "over 5 of 5 cycles" in text
              and "(6 monitors)" in text and "  above  " in text)
        text = run(ref_disconnected=True)
        check("reference periods in which no monitor was subscribed give no replay",
              "from 0 matched replays" in text and "sampler effect unresolved" in text
              and "  above  " not in text)
        text = run(ref_rev="r0")
        check("reference periods in which every monitor ran another (proven) code revision "
              "than the capture's give no replay",
              "from 0 matched replays" in text and "sampler effect unresolved" in text
              and "  above  " not in text)
        text = run(worker_exit=True)
        check("a worker thread that exited inside a block makes that monitor's rate "
              "unresolved, not smaller: the controls leave the cohort",
              "12 control" in text.split("left out:")[1].split("\n")[0]
              and "fewer than 5 sampled or 5 control monitors after the filter" in text)
        text = run(no_boundary_sockets=True)
        check("capture boundary socket readings missing for all eight targets: the recorder "
              "does not stand in, the blocks are unverified and nothing is ranked",
              "after the exposure filter: 0 sampled" in text and "  above  " not in text
              and "EXPLORATORY" in text and "socket readings missing" in text)
        text = run(ref_drop_sampled=3)
        check("reference periods holding only five of the table's eight sampled monitors "
              "give no replay: the resolution is unresolved, nothing is ranked",
              "from 0 matched replays" in text and "sampler effect unresolved" in text
              and "  above  " not in text)
        text = run(legacy_until_on=True)
        check("an interval with one recorder line of each format gives no worker rate: the "
              "cycle around the change leaves every monitor out",
              "after the exposure filter: 0 sampled, 0 control" in text
              and "  above  " not in text)
        text = run(stale=tuple(range(2000, 2008)))
        check("eight of twelve controls have an ambiguous code revision: they are named, are "
              "no controls, and four controls leave the set exploratory",
              "code revision: 8 monitors" in text and "8 sampled, 4 control" in text
              and "  above  " not in text)
        text = run(stale=(1000, 1001))
        text2 = run(rev_change_in_on=2)
        check("the checkout's code changes inside the second ON block and changes back: every "
              "block within a minute of the change is out for every monitor; one cycle is "
              "left, which is exploratory",
              "=== group frozen, quiet cycles [9] ===" in text2
              and f"fewer than {MIN_CYCLES} cycles" in text2 and "  above  " not in text2
              and "code revision: 20 monitors" in text2)
        text2 = run(untracked_rev=True)
        check("snapshots without a tracked code revision validate no block: no table at all",
              "=== group" not in text2 and "code revision: 20 monitors" in text2
              and "names no code revision" not in text2 and "  above  " not in text2)
        text2 = run(control_rev="r9")
        check("eight sampled monitors proven on one code revision and twelve controls proven "
              "on another, over all five cycles: no control is valid; exploratory, nothing ordered",
              "8 sampled, 0 control monitors complete" in text2 and "EXPLORATORY" in text2
              and "code revision: 12 monitors" in text2
              and "  above  " not in text2)
        text2 = run(control_rev="r9", assign_rev="r9")
        check("the same with the assignment naming the controls' revision: no sampled "
              "monitor is valid; nothing ordered",
              "code revision: 8 monitors" in text2 and "PASSED" not in text2
              and "  above  " not in text2)
        text2 = run(assign_rev=None)
        check("an assignment that names no code revision validates no block",
              "=== group" not in text2 and "names no code revision" in text2
              and "  above  " not in text2)
        check("two sampled monitors with an ambiguous revision enter no table",
              "cohort used by the effect check, its resolution and the tables: 6 sampled, "
              "12 controls" in text and "(6 monitors)" in text)
        text = run(wait_on_delta=0.5)
        check("run-queue wait effects are reported per role with their resolution: +50% "
              "differential on the main thread; the other threads have a zero baseline and "
              "get absolute figures only",
              "sampler effect on run-queue wait, main (reported, not a gate): differential "
              "+0.0030" in text and "(+50." in text
              and "sampler effect on run-queue wait, workers" in text
              and "the control OFF wait is zero in a cycle, so no relative effect" in text
              and text.count("pp from 6 replays") + text.count("%) from 6 replays") == 2,
              next((l for l in text.splitlines() if "run-queue wait, main" in l), "")[:200])
        text = run(live_group=True)
        frozen, _, live = text.partition("=== group live")
        check("mixed window: the passed group is ordered, the group with 4 controls is not",
              "  above  " in frozen and "EXPLORATORY" not in frozen
              and "EXPLORATORY" in live and "  above  " not in live)
    finally:
        CAPTURE_DIR = saved
    return ok


def admission_cases(say, workdir: str) -> bool:
    """Admission on real disposable processes."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("live_capture", CAPTURE)
    lc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lc)
    ok = True

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal ok
        ok = ok and cond
        say(f"  {'ok  ' if cond else 'FAIL'} {name}{(' — ' + detail) if detail else ''}")

    uid = os.getuid()
    probe = os.path.join(HERE, "mm_probe.py")
    fake_app = os.path.join(workdir, "proj", ".aitask-scripts", "monitor", "minimonitor_app.py")
    os.makedirs(os.path.dirname(fake_app), exist_ok=True)
    sleeper = "import time\ntime.sleep(60)\n"
    with open(fake_app, "w", encoding="utf-8") as fh:
        fh.write(sleeper)
    fake_probe_dir = os.path.join(workdir, "other")
    os.makedirs(fake_probe_dir, exist_ok=True)
    with open(os.path.join(fake_probe_dir, "mm_probe.py"), "w", encoding="utf-8") as fh:
        fh.write(sleeper)
    procs = []

    def spawn(argv, env_extra):
        env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
        env.update(env_extra)
        p = subprocess.Popen(argv, env=env)
        procs.append(p)
        return p.pid
    try:
        live_sock = {"TMUX": "/tmp/tmux-1/ait,1,0"}
        bench_sock = {"TMUX": f"/tmp/x/{ls.BENCH_SOCKET_PREFIX}selftest,1,0"}
        plain = spawn([SYSTEM_PYTHON, fake_app], live_sock)
        plain_bench = spawn([SYSTEM_PYTHON, fake_app], bench_sock)
        interval = spawn([SYSTEM_PYTHON, fake_app, "--interval", "2"], live_sock)
        other_probe = spawn([SYSTEM_PYTHON, os.path.join(fake_probe_dir, "mm_probe.py")],
                            dict(bench_sock, MM_PROBE_PROJ="x"))
        other = spawn(["sleep", "60"], {})
        fixture = spawn([SYSTEM_PYTHON, "-c", sleeper], {"T2484_FIXTURE": "1"})
        time.sleep(0.3)
        def A(pid, *a, **k):                  # noqa: N802
            return lc.admit(lc.Proc(pid), *a, **k)
        check("live mode as a non-root user refuses", not A(plain, uid, "live", uid)[0])
        check("live mode as root admits a plain minimonitor", A(plain, 0, "live", uid)[0])
        check("live mode as root refuses a monitor on a benchmark socket",
              not A(plain_bench, 0, "live", uid)[0], A(plain_bench, 0, "live", uid)[1])
        check("live mode as root refuses --interval without --allow-unsubscribed",
              not A(interval, 0, "live", uid)[0]
              and A(interval, 0, "live", uid, allow_unsubscribed=True)[0])
        check("live mode as root refuses a process of another kind",
              not A(other, 0, "live", uid)[0])
        check("live mode as root refuses a process of another user's uid",
              not A(plain, 0, "live", uid + 1)[0])
        check("live mode as root refuses a benchmark wrapper",
              not A(other_probe, 0, "live", uid)[0], A(other_probe, 0, "live", uid)[1])
        check("--bench as root refuses", not A(other_probe, 0, "bench", uid, False, probe)[0])
        check("--bench refuses a wrapper that is not the checkout's mm_probe.py",
              not A(other_probe, uid, "bench", uid, False, probe)[0])
        check("--bench admits the wrapper it is pointed at, on a benchmark socket",
              A(other_probe, uid, "bench", uid, False,
                os.path.join(fake_probe_dir, "mm_probe.py"))[0])
        check("--bench refuses a plain minimonitor command line",
              not A(plain_bench, uid, "bench", uid, False, probe)[0])
        check("--bench refuses a process of another kind",
              not A(other, uid, "bench", uid, False, probe)[0])
        check("--fixture admits a fixture and refuses anything else",
              A(fixture, uid, "fixture", uid)[0] and not A(plain, uid, "fixture", uid)[0])
        res = subprocess.run([SYSTEM_PYTHON, "-I", "-S", CAPTURE, "--fixture", "--pids",
                              ",".join(str(1000 + i) for i in range(9))],
                             capture_output=True, text=True, check=False)
        check("a ninth pid is refused", res.returncode != 0 and "at most 8" in res.stderr)
        res = subprocess.run([SYSTEM_PYTHON, "-I", "-S", CAPTURE, "--pids", str(plain)],
                             capture_output=True, text=True, check=False)
        # While live mode is on hold the script exits before its root check, so
        # either refusal is right here. capture_unit_cases pins the hold itself.
        check("the script itself refuses live mode without root",
              res.returncode != 0
              and res.stderr.startswith(("live_capture: live mode is on hold",
                                         "live_capture: live mode runs only as root")),
              res.stderr.strip())
    finally:
        for p in procs:
            p.kill()
            p.wait()
    return ok


IDENTITY_DRIVER = r'''
"""Run inside a private user + pid namespace (see identity_cases).

Target A is sampled; 1.5 s into the block it is killed and reaped, and
process B is started on the SAME pid number (ns_last_pid). B burns CPU on its
main thread and on a worker thread. Prints one JSON line of what the capture
did. Works with the capture file's handle API and with the earlier pid API
(the pre-fix control).
"""
import importlib.util, json, os, subprocess, sys, threading, time
import _remote_debugging
spec = importlib.util.spec_from_file_location("live_capture", sys.argv[1])
lc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lc)
BURN = (
    "import threading,time\n"
    "def w():\n"
    "    while True:\n"
    "        t=time.monotonic()\n"
    "        while time.monotonic()-t<0.004: pass\n"
    "        time.sleep(0.004)\n"
    "if %d: threading.Thread(target=time.sleep,args=(60,),daemon=True).start()\n"
    "threading.Thread(target=w,daemon=True).start()\n"
    "w()\n")


def spawn(extra_thread=0):
    # With extra_thread the busy worker gets a thread id the first process
    # never had (thread ids are handed out in sequence in this namespace).
    return subprocess.Popen([sys.executable, "-c", BURN % extra_thread],
                            env={"T2484_FIXTURE": "1"})


new_api = hasattr(lc, "Proc")
out = {"new_api": new_api}
a = spawn()
time.sleep(0.5)
if new_api:
    proc = lc.Proc(a.pid)
    start_a = proc.start
    out["admitted"] = lc.admit(proc, 1000, "fixture", os.getuid())[0]
    calls = []

    class Counting(object):
        """The real unwinder, with the start time of every call noted."""

        def __init__(self, pid, **kw):
            self.inner = _remote_debugging.RemoteUnwinder(pid, **kw)

        def get_stack_trace(self):
            calls.append(time.monotonic())
            return self.inner.get_stack_trace()

        def get_async_stack_trace(self):
            calls.append(time.monotonic())
            return self.inner.get_async_stack_trace()

    tgt = lc.Target(proc, Counting, lc.make_clear(4194304, lc.PID_GUARD))
else:
    start_a = lc.proc_starttime(a.pid)
    tgt = lc.Target(a.pid, _remote_debugging.RemoteUnwinder)
cap = lc.Capture([tgt], 0.001, 0.0005, True)
if new_api:
    cap.clear = lc.make_clear(4194304, lc.PID_GUARD)
state = {}


def swap():
    time.sleep(1.5)
    a.kill()
    a.wait()
    state["reaped"] = time.monotonic()
    with open("/proc/sys/kernel/ns_last_pid", "w") as fh:
        fh.write(str(a.pid - 1))
    state["b"] = spawn(1)


th = threading.Thread(target=swap)
th.start()
cap.run_block(1, 9.0)              # the thread set is listed again every 5 s
th.join()
b = state["b"]
reaped = state["reaped"]
out["same_pid"] = b.pid == a.pid
out["bursts_before"] = sum(1 for x in cap.bursts if x["t0"] < reaped)
out["bursts_after"] = sum(1 for x in cap.bursts if x["t1"] > reaped + 0.01)
out["tids_after"] = sorted({x["tid"] - a.pid for x in cap.bursts if x["t1"] > reaped + 0.01})
out["reads_after"] = sum(1 for x in cap.bursts for r in x["reads"] if r[1] > reaped)
out["events"] = sorted({e[2] for e in cap.thread_events})
if new_api:
    out["calls_before"] = sum(1 for t in calls if t < reaped)
    out["calls_after"] = sum(1 for t in calls if t > reaped)
    out["target_alive"] = tgt.alive
    out["handle_alive"] = proc.alive()
    out["boundary_gone"] = bool(tgt.boundary().get("gone"))
    out["handle_reads"] = [proc.uid(), proc.tids(), proc.socket_inodes(), proc.cmdline(),
                           proc.cpu_ticks()]
    out["admit_after"] = lc.admit(proc, 1000, "fixture", os.getuid())[0]
    out["new_start_differs"] = lc.Proc(b.pid).start != start_a
    res = subprocess.run([sys.executable, "-I", "-S", sys.argv[1], "--fixture", "--pids",
                          "%d:%d" % (b.pid, start_a)], capture_output=True, text=True)
    out["stale_refused"] = res.returncode != 0 and "not the process that was assigned" in res.stderr
b.kill()
b.wait()
print(json.dumps(out))
'''


class _FakeTime:
    """A clock the capture's loop runs on in the unit cases: only ``sleep``
    and a fake unwinder call move it."""

    def __init__(self):
        self.now = 100.0

    def monotonic(self):
        return self.now

    def sleep(self, dt):
        self.now += max(dt, 0.0)

    def time(self):
        return self.now


class _FakeProc:
    def __init__(self, pid):
        self.pid = pid
        self.live = True
        self.checks = 0

    def alive(self):
        self.checks += 1
        return self.live


class _FakeUnwinder:
    """Each call takes ``cost`` seconds of the fake clock. ``die_in`` names the
    call (1-based, both kinds counted) during which the process ends."""

    def __init__(self, proc, clock, cost=0.0003, die_in=0, fail=False):
        self.proc, self.clock, self.cost, self.die_in, self.fail = proc, clock, cost, die_in, fail
        self.calls = []

    def _call(self, kind):
        self.calls.append((kind, self.proc.live))
        self.clock.now += self.cost
        if len(self.calls) == self.die_in:
            self.proc.live = False
        if self.fail:
            raise RuntimeError("torn read")

    def get_stack_trace(self):
        self._call("stack")
        frame = type("F", (), {"filename": "/x/a.py", "funcname": "f"})()
        return [type("T", (), {"thread_id": self.proc.pid, "frame_info": [frame]})()]

    def get_async_stack_trace(self):
        self._call("async")
        return []


class _FakeThread:
    def __init__(self, pid, clock):
        self.pid = self.tid = pid
        self.role = "main"
        self.clock = clock
        self.burst = None
        self.last_end_run = self.last_idle = None
        self.born_in_block = self.ended = False

    def state(self):
        return b"R"

    def sched(self):
        return int(self.clock.now * 1e9), 0


class _FakeTarget:
    def __init__(self, pid, clock, **kw):
        self.pid = pid
        self.proc = _FakeProc(pid)
        self.unwinder = _FakeUnwinder(self.proc, clock, **kw)
        self.threads = {pid: _FakeThread(pid, clock)}
        self.alive = True
        self.gone_at = None

    def relist(self, in_block):
        pass

    def gone(self, now):
        self.alive = False
        self.gone_at = now


def capture_unit_cases(say, capture_path: str = CAPTURE) -> bool:
    """Deterministic cases on the capture file's own loop, with a fake clock,
    fake processes and a fake unwinder: no process is read."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("live_capture_unit", capture_path)
    lc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lc)
    ok = True

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal ok
        ok = ok and cond
        say(f"  {'ok  ' if cond else 'FAIL'} {name}{(' — ' + detail) if detail else ''}")

    def block(targets, seconds=0.05):
        clock = targets[0].unwinder.clock
        lc.time = clock
        cap = lc.Capture(targets, 0.001, 0.0005, False)
        cap.run_block(1, seconds)
        return cap

    # --- every unwinder call sits between two checks of the process handle ---
    for die_in, kw, want_calls, name in (
            (1, {}, 1, "the process ends during the first stack call"),
            (2, {}, 2, "the process ends during the running-task call"),
            (3, {"fail": True}, 3, "the process ends during a call that is being repeated "
                                   "after torn reads")):
        clock = _FakeTime()
        tgt = _FakeTarget(7, clock, die_in=die_in, **kw)
        cap = block([tgt])
        calls = tgt.unwinder.calls
        check(f"{name}: no further call is made, nothing of that read is recorded, the "
              f"target is dropped",
              len(calls) == want_calls and all(live for _k, live in calls)
              and not tgt.alive and not any(b["reads"] for b in cap.bursts)
              and ["target-gone"] == [e[2] for e in cap.thread_events],
              f"{len(calls)} calls, {sum(len(b['reads']) for b in cap.bursts)} reads recorded")
    clock = _FakeTime()
    tgt = _FakeTarget(7, clock)
    tgt.proc.live = False
    block([tgt])
    check("the process is already gone when its read is due: no call at all",
          tgt.unwinder.calls == [] and not tgt.alive)
    clock = _FakeTime()
    tgt = _FakeTarget(7, clock)
    cap = block([tgt])
    n_calls = len(tgt.unwinder.calls)
    check("a live process: two handle checks per unwinder call, and its reads are recorded",
          n_calls > 20 and tgt.proc.checks == 2 * n_calls
          and sum(len(b["reads"]) for b in cap.bursts) == n_calls // 2,
          f"{n_calls} calls, {tgt.proc.checks} checks")

    # --- the unwinder's construction is guarded like every read ------------
    built = []

    class _Ctor:
        def __init__(self, pid, **kw):
            built.append(pid)

    dead = _FakeProc(9)
    dead.live = False
    t_dead = lc.Target.__new__(lc.Target)
    for name, proc, clear, want_built, want_alive in (
            ("the admitted process is already gone", dead, None, 0, False),
            ("the pid cursor is not clear of it", _FakeProc(9), lambda pid: False, 0, False),
            ("it is alive and the cursor is clear", _FakeProc(9), lambda pid: True, 1, True)):
        built.clear()
        proc.cmdline = lambda: []
        proc.environ = lambda: {}
        proc.start = 1
        tgt = lc.Target(proc, _Ctor, clear)
        check(f"constructing the unwinder when {name}: "
              f"{'built' if want_built else 'not built, the target is not alive'}",
              len(built) == want_built and tgt.alive == want_alive
              and (tgt.unwinder is not None) == want_alive)
    del t_dead

    class _Dies:
        def __init__(self, pid, **kw):
            dying.live = False

    dying = _FakeProc(9)
    dying.cmdline = lambda: []
    dying.environ = lambda: {}
    dying.start = 1
    tgt = lc.Target(dying, _Dies, None)
    check("the process ends while the unwinder is being constructed: the unwinder is dropped",
          not tgt.alive and tgt.unwinder is None)

    # --- live mode is on hold -----------------------------------------------
    try:
        lc.main(["--pids", "1:1"])
        held_msg = ""
    except SystemExit as exc:
        held_msg = str(exc.code)
    check("live mode (no --bench, no --fixture) is refused outright: on hold",
          "on hold" in held_msg)

    # --- the pid-cursor guard --------------------------------------------
    pm = 4194304
    check("pid cursor arithmetic: the next number, a far one, and across the wrap",
          lc.pid_ahead(101, 100, pm) == 0 and lc.pid_ahead(100, 100, pm) == pm - 1
          and lc.pid_ahead(50, pm - 10, pm) == 59 and lc.pid_ahead(5, None, pm) is None)
    clock = _FakeTime()
    tgt = _FakeTarget(7, clock)
    lc.time = clock
    cap = lc.Capture([tgt], 0.001, 0.0005, False)
    cursor = {"v": 7 - 1000}                 # 999 numbers before the target: inside the guard
    real_cursor = lc.pid_cursor
    lc.pid_cursor = lambda: cursor["v"] % pm
    try:
        cap.clear = lc.make_clear(pm, lc.PID_GUARD)
        cap.run_block(1, 0.03)
        held = (len(tgt.unwinder.calls), cap.guard_skips,
                {r[3] for b in cap.bursts for r in b["reads"]})
        cursor["v"] = 7 + 10                 # the cycle has passed the target
        cap.run_block(3, 0.03)
        after = len(tgt.unwinder.calls)
    finally:
        lc.pid_cursor = real_cursor
    check("pid cursor within the guard before the target: no unwinder call at all, the reads "
          "are recorded as unread and counted; once the cursor has passed, reads resume",
          held[0] == 0 and held[1] > 10 and held[2] == {-1} and tgt.alive and after > 10,
          f"{held[1]} reads withheld, then {after} calls")

    # --- lateness is per read, against the schedule the loop itself used -----
    clock = _FakeTime()
    first, second = _FakeTarget(7, clock), _FakeTarget(8, clock)
    cap = block([first, second])
    by_slot: dict = {}
    for b in cap.bursts:
        for r in b["reads"]:
            by_slot.setdefault(r[6], {})[b["pid"]] = r
    both = [v for v in by_slot.values() if len(v) == 2]
    # the second target of a sweep starts when the first one's read (two calls
    # of 0.3 ms) is over: its lateness is larger by exactly that
    worst = max((abs((v[8][2] - v[7][2]) - 0.0006) for v in both), default=1.0)
    check("two targets in one sweep (slot number recorded by the loop): the second one's "
          "lateness is the first one's plus the 0.6 ms the first read took",
          len(both) > 10 and worst < 1e-9 and all(v[7][2] >= 0 for v in both),
          f"{len(both)} shared sweeps, largest deviation {worst:.2e} s")
    return ok


def run_identity_driver(capture_path: str, workdir: str) -> dict | None:
    """Result of IDENTITY_DRIVER for one capture file, or None when this host
    cannot force a pid number to be reused without privileges."""
    ns = ["unshare", "--user", "--map-root-user", "--pid", "--fork", "--mount-proc"]
    # the gate uses `sleep` only, nothing of the code under test
    probe = ("import subprocess\n"
             "a=subprocess.Popen(['sleep','9']); a.kill(); a.wait()\n"
             "open('/proc/sys/kernel/ns_last_pid','w').write(str(a.pid-1))\n"
             "b=subprocess.Popen(['sleep','9']); print(int(a.pid==b.pid)); b.kill(); b.wait()\n")
    try:
        got = subprocess.run(ns + [SYSTEM_PYTHON, "-c", probe], capture_output=True, text=True,
                             check=False, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if got.returncode != 0 or got.stdout.strip() != "1":
        return None
    driver = os.path.join(workdir, "identity_driver.py")
    with open(driver, "w", encoding="utf-8") as fh:
        fh.write(IDENTITY_DRIVER)
    res = subprocess.run(ns + [SYSTEM_PYTHON, driver, capture_path], capture_output=True,
                         text=True, check=False, timeout=120)
    try:
        return json.loads(res.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"error": (res.stderr or res.stdout)[-600:]}


def identity_cases(say, workdir: str) -> bool:
    """A target that exits while it is sampled, its pid number reused at once
    by another busy process: the capture must stop reading. Unprivileged."""
    ok = True

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal ok
        ok = ok and cond
        say(f"  {'ok  ' if cond else 'FAIL'} {name}{(' — ' + detail) if detail else ''}")

    got = run_identity_driver(CAPTURE, workdir)
    if got is None:
        say("  NOT RUN: this host does not let an unprivileged user namespace reuse a pid "
            "number; the identity cases are unverified here")
        return False
    if "error" in got:
        check("the identity driver ran", False, got["error"])
        return False
    check("the pid number of the sampled process was reused by another process",
          got["same_pid"] and got["new_start_differs"])
    check("the sampled process was read while it lived", got["admitted"]
          and got["bursts_before"] > 20, f"{got['bursts_before']} bursts")
    check("nothing was recorded after it was reaped: no read, no burst, although the new "
          "process on that pid number is busy on two threads for 7 s and the thread list "
          "was due again", got["reads_after"] == 0 and got["bursts_after"] == 0,
          f"{got['reads_after']} reads, {got['bursts_after']} bursts")
    check("no memory read was issued after it was reaped (every unwinder call is timed)",
          got["calls_after"] == 0 and got["calls_before"] > 100,
          f"{got['calls_before']} calls before, {got['calls_after']} after")
    check("the target is marked gone, the event is recorded and its boundary says so",
          not got["target_alive"] and not got["handle_alive"] and got["boundary_gone"]
          and "target-gone" in got["events"], str(got["events"]))
    check("every read through the old handle fails (uid, threads, sockets, command line, "
          "CPU) and admission refuses it", got["handle_reads"] == [None, None, None, [], None]
          and not got["admit_after"], str(got["handle_reads"]))
    check("the capture refuses the pid number when given the old start time",
          got["stale_refused"])
    return ok


# ===========================================================================
# Self-test driver
# ===========================================================================

def selftest(quick: bool, out_path: str | None) -> int:
    lines: list[str] = []

    def say(msg: str) -> None:
        print(msg, flush=True)
        lines.append(msg)

    import tempfile
    ok = True
    t_start = time.time()
    marks = os.path.join(ls.DEFAULT_DIR, "selftest_intervals.jsonl")
    if os.path.isdir(ls.DEFAULT_DIR):
        with open(marks, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"t0": t_start}) + "\n")
    say("== synthetic cases ==")
    ok = synthetic_cases(say) and ok
    say("== live report cases (synthetic windows) ==")
    ok = live_report_cases(say) and ok
    with tempfile.TemporaryDirectory(prefix="t2484_selftest_") as work:
        say("== admission cases ==")
        ok = admission_cases(say, work) and ok
        say("capture loop, deterministic (fake clock, fake processes)")
        ok = capture_unit_cases(say) and ok
        say("identity (a process that exits and whose pid number is reused)")
        ok = identity_cases(say, work) and ok
        say("== rejected mechanism (negative control) ==")
        ok = bracket_negative_control(say) and ok
        seconds = 15.0 if quick else 60.0
        levels = (0, 1) if quick else (0, 1, 3, 7)
        validated: dict[str, float | None] = {}
        for profile in ("fast", "mid", "slow"):
            say(f"== asyncio fixture, profile {profile}, 8 processes sampled together, "
                f"{seconds:.0f} s per level ==")
            top = None
            failed = False
            for burners in levels:
                res = run_fixture("base", burners, 8, seconds, profile, work)
                say(f"  beside {burners} busy loops per CPU:")
                good, wait = check_level(res, burners, say)
                say(f"  level {burners}: {'pass' if good else 'FAIL'} (highest main-thread "
                    f"wait share {100 * wait:.0f}%)")
                if good and not failed:
                    top = wait if top is None else max(top, wait)
                else:
                    failed = True
            validated[profile] = top
            say(f"  validated range of profile {profile}: wait share up to "
                f"{'none' if top is None else f'{100 * top:.0f}%'}")
            if profile == "mid" and top is None:
                ok = False                  # the working profile must validate
        var_s = 10.0 if quick else 30.0
        def shares(r):
            c = r["roles"]["main"]["classes"]
            tot = c["tick"]["est"] + c["stream"]["est"]
            true_tot = c["stream"]["true"] + c["tick"]["true"]
            return c, (c["stream"]["est"] / tot if tot else 0.0), c["stream"]["true"] / true_tot

        say("== hidden-work variant (1 ms of tick in ten pieces, 9 ms of stream between) ==")
        res = run_fixture("hidden", 0, 2, var_s, "mid", work)
        for r in res:
            c, share, true = shares(r)
            good = (abs(share - true) <= 0.05 and c["stream"]["est"] > c["tick"]["est"]
                    and inside(c["stream"]) and inside(c["tick"]))
            ok = ok and good
            say(f"  {'ok  ' if good else 'FAIL'} pid {r['pid']}: stream estimated at "
                f"{100 * share:.1f}% of the two (true {100 * true:.1f}%), tick is not above "
                f"it, both true values inside their bounds")
        say("== in-step variant (pieces locked to the 0.5 ms read slot of profile mid) ==")
        res = run_fixture("instep", 0, 4, var_s, "mid", work, jitter=False, cell=0.0005)
        outside = 0
        for r in res:
            c, share, true = shares(r)
            out = not (inside(c["stream"]) and inside(c["tick"]))
            outside += out
            say(f"  negative control, jitter off, pid {r['pid']}: stream {100 * share:.1f}% "
                f"(true {100 * true:.1f}%); true values "
                f"{'OUTSIDE' if out else 'inside'} the bounds")
        good = outside >= 1
        ok = ok and good
        say(f"  {'ok  ' if good else 'FAIL'} without jitter the true CPU falls outside the "
            f"bounds in {outside} of {len(res)} processes (the failure the jitter prevents)")
        res = run_fixture("instep", 0, 4, var_s, "mid", work, jitter=True, cell=0.0005)
        for r in res:
            c, share, true = shares(r)
            good = inside(c["stream"]) and inside(c["tick"])
            ok = ok and good
            say(f"  {'ok  ' if good else 'FAIL'} jitter on, pid {r['pid']}: stream "
                f"{100 * share:.1f}% (true {100 * true:.1f}%); stream true "
                f"{c['stream']['true']:.1f} ms in [{c['stream']['lo']:.1f}, "
                f"{c['stream']['hi']:.1f}], tick true {c['tick']['true']:.1f} ms in "
                f"[{c['tick']['lo']:.1f}, {c['tick']['hi']:.1f}]")
        say("== short-callback variant (0.3 ms callback at the tick's await) ==")
        res = run_fixture("short", 0, 8, var_s, "mid", work)
        nogap = 0
        for r in res:
            m = r["roles"]["main"]
            c = m["classes"].get("short")
            good = c is not None and inside(c)
            ok = ok and good
            say(f"  {'ok  ' if good else 'FAIL'} pid {r['pid']}: short callback true "
                f"{c['true']:.1f} ms, estimate {c['est']:.1f} from {c['reads']} reads, bounds "
                f"[{c['lo']:.1f}, {c['hi']:.1f}]")
            t = m["classes"]["tick"]
            nogap += t["true"] > t["hi"] - m["gap_ms"] - m["ambiguous_ms"]
        good = nogap >= 6
        ok = ok and good
        say(f"  {'ok  ' if good else 'FAIL'} negative control: with the gap and ambiguous CPU "
            f"left out of the upper bound, the tick class's true CPU exceeds it in {nogap} of "
            f"{len(res)} processes (the burst head is never read)")
    if os.path.isdir(ls.DEFAULT_DIR):
        with open(marks, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"t0": t_start, "t1": time.time()}) + "\n")
    say(f"validated wait-share ranges: {json.dumps(validated)}")
    say("SELFTEST " + ("PASSED" if ok else "FAILED"))
    if out_path:
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump({"ok": ok, "quick": quick, "validated": validated, "lines": lines,
                       "sha256": capture_hash_ok({"sha256": ""})[1],
                       "kernel": os.uname().release, "t": time.time()}, fh, indent=1)
    return 0 if ok else 1


# ===========================================================================
# CLI
# ===========================================================================

def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "fixture-child":
        return fixture_child(argv[1], float(argv[2]), int(argv[3]), argv[4], float(argv[5]))
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--quick", action="store_true", help="shorter fixture runs (not a pass "
                    "for the pre-phase; for development)")
    ap.add_argument("--out", help="selftest: write the result record here")
    sub = ap.add_subparsers(dest="cmd")
    r = sub.add_parser("report")
    r.add_argument("--capture", required=True)
    r.add_argument("--assign", help="assignment file of live_series.py (live captures)")
    r.add_argument("--dir", default=ls.DEFAULT_DIR, help="recorder directory")
    r.add_argument("--validated", help="selftest record with the validated wait-share ranges")
    r.add_argument("--json", help="write the derived tables here")
    c = sub.add_parser("compare", help="benchmark capture against the wrapper's counters")
    c.add_argument("--capture", required=True)
    c.add_argument("--probe-dir", required=True)
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest(args.quick, args.out)
    if args.cmd == "compare":
        compare_counters(load_capture(args.capture), args.probe_dir)
        return 0
    if args.cmd != "report":
        ap.print_help()
        return 2
    cap = load_capture(args.capture)
    classify = make_classifier(cap, live_is_framework, LIVE_CLASSES, LIVE_ROWS, LIVE_TASKS,
                               LIVE_ROW_FILES)
    if cap["mode"] != "live":
        res = report_plain(cap, classify)
        res.pop("units", None)
    else:
        if not args.assign:
            print("a live capture needs --assign", file=sys.stderr)
            return 2
        global CAPTURE_DIR
        CAPTURE_DIR = args.dir
        with open(args.assign, encoding="utf-8") as fh:
            assign = json.load(fh)
        t0, t1 = cap["boundaries"][0]["wall"], cap["boundaries"][-1]["wall"]
        series = Series(ls.read_series(args.dir, since=t0 - REPLAY_WINDOW - 900))
        validated = None
        if args.validated:
            with open(args.validated, encoding="utf-8") as fh:
                rec = json.load(fh)
            if rec.get("ok") and not rec.get("quick") and rec.get("sha256") == cap["sha256"]:
                validated = rec["validated"]
        del t1
        res = report_live(cap, assign, series, classify, validated=validated)
    if args.json:
        def default(o):
            if isinstance(o, set):
                return sorted(o)
            return str(o)
        def keys(o):
            if isinstance(o, dict):
                return {str(k): keys(v) for k, v in o.items()}
            if isinstance(o, (list, tuple)):
                return [keys(v) for v in o]
            return o
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(keys(res), fh, default=default, separators=(",", ":"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
