#!/usr/bin/env python3
"""Tables from the arm files of the monitor CPU benchmark (t2437).

    summarize.py --out B/out            markdown tables on stdout
    summarize.py --selftest             check the arithmetic and the verdict rule

All CPU figures are percent of one core. An arm's figure is the mean of its
VALID windows; an arm with none is listed as discarded and used nowhere.

Verdict rule (fixed before any data, plan step 5), per workload:
  recommended            saving > 2 x A/A spread AND saving >= 10% of baseline
  not worth it           saving > 2 x A/A spread, below 10%
  insufficient evidence  saving inside 2 x spread, or the two bracketing
                         baselines differ by more than the spread, or the
                         switch was barely active (< 20% of ticks)
A switch run in two replicates is "recommended" only if both replicates say so.
"""
from __future__ import annotations

import argparse
import json
import statistics as st
import sys
from pathlib import Path

PARTS = ("clients_own", "clients_child", "control_clients", "status_server", "tmux")


def arm_cpu(r: dict) -> dict | None:
    """Mean over valid windows of each bucket, plus 'total' and 'windows'."""
    rows = []
    for w in r.get("windows", []):
        if not w.get("valid"):
            continue
        cl = w["clients"].values()
        inproc = r["mode"] == "inproc"
        rows.append({
            "clients_own": sum(c["own_pct"] for c in cl),
            "clients_child": sum(c["child_pct"] for c in cl),
            # shared: a client's persistent child is the status server itself,
            # which is counted from its own stat below, not here
            "control_clients": sum(c["persistent_pct"] for c in cl) if inproc else 0.0,
            "status_server": w["others"].get("status_server", 0.0)
                             + w["others"].get("status_server_children", 0.0),
            "tmux": w["others"].get("tmux", 0.0),
        })
    if not rows:
        return None
    out = {k: st.fmean(x[k] for x in rows) for k in PARTS}
    out["total"] = sum(out.values())
    out["windows"] = len(rows)
    return out


GROUPS = ("frozen", "live")


def _client_figure(c: dict, inproc: bool) -> float:
    """One client's CPU with the same accounting as `arm_cpu`: in shared mode
    the persistent child IS the status server (counted once, at arm level)."""
    return c["own_pct"] + c["child_pct"] + (c["persistent_pct"] if inproc else 0.0)


def group_cpu(r: dict) -> dict | None:
    """Per-client means over valid windows, split by `beside_frozen` (t2445).

    Returns {group: {"n", "own", "client", "own_sum", "client_sum"}} where
    `own`/`client` are per-client means and the `*_sum` values are the group's
    share of the arm's client total (they add up to `arm_cpu`'s client part).
    None when the arm has no valid window or no client metadata.
    """
    meta = {str(c["pid"]): bool(c["beside_frozen"]) for c in r.get("client_meta", [])}
    if not meta:
        return None
    inproc = r["mode"] == "inproc"
    acc = {g: {"own": [], "client": [], "n": set()} for g in GROUPS}
    windows = 0
    for w in r.get("windows", []):
        if not w.get("valid"):
            continue
        windows += 1
        per = {g: [0.0, 0.0] for g in GROUPS}
        for pid, c in w["clients"].items():
            if pid not in meta:
                return None          # a client without metadata: never guess its group
            g = "frozen" if meta[pid] else "live"
            per[g][0] += c["own_pct"]
            per[g][1] += _client_figure(c, inproc)
            acc[g]["n"].add(pid)
        for g in GROUPS:
            acc[g]["own"].append(per[g][0])
            acc[g]["client"].append(per[g][1])
    if not windows:
        return None
    out = {}
    for g in GROUPS:
        n = len(acc[g]["n"])
        own_sum = st.fmean(acc[g]["own"])
        client_sum = st.fmean(acc[g]["client"])
        out[g] = {"n": n, "own_sum": own_sum, "client_sum": client_sum,
                  "own": own_sum / n if n else None, "client": client_sum / n if n else None}
    return out


def window_pairs(ra: dict, rb: dict, min_overlap: float = 0.75) -> list[dict]:
    """Matched windows of two concurrent arms: same index, both valid, and
    overlapping by at least `min_overlap` of the longer window. Each entry
    carries a − b for the whole-arm total and for each group's per-client mean."""
    def per_window(r: dict) -> dict[int, dict]:
        meta = {str(c["pid"]): bool(c["beside_frozen"]) for c in r.get("client_meta", [])}
        inproc = r["mode"] == "inproc"
        out = {}
        for w in r.get("windows", []):
            if not w.get("valid"):
                continue
            one = arm_cpu({"mode": r["mode"], "windows": [w]})
            grp = {g: [] for g in GROUPS}
            for pid, c in w["clients"].items():
                if pid in meta:
                    grp["frozen" if meta[pid] else "live"].append((c["own_pct"], _client_figure(c, inproc)))
            out[w["index"]] = {"t0": w["t0"], "t1": w["t1"], "total": one["total"],
                               **{f"{g}_{k}": (st.fmean(x[i] for x in grp[g]) if grp[g] else None)
                                  for g in GROUPS for i, k in ((0, "own"), (1, "client"))}}
        return out
    wa, wb = per_window(ra), per_window(rb)
    pairs = []
    for i in sorted(set(wa) & set(wb)):
        a, b = wa[i], wb[i]
        overlap = max(0.0, min(a["t1"], b["t1"]) - max(a["t0"], b["t0"]))
        ratio = overlap / max(a["t1"] - a["t0"], b["t1"] - b["t0"])
        entry = {"index": i, "overlap": ratio, "ok": ratio >= min_overlap}
        for k in a:
            if k in ("t0", "t1"):
                continue
            entry[k] = (a[k] - b[k]) if a[k] is not None and b[k] is not None else None
        pairs.append(entry)
    return pairs


def a11_activation(r: dict, gap_limit: float = 15.0) -> dict:
    """Counter deltas over the steady window, per group (t2445 verification).

    Per client: Δticks_timer, Δticks_eligible_frozen, Δticks_skipped_frozen,
    Δticks_skipped_whole between the first and last flushed records inside the
    span of valid windows, and the largest gap between flushes (window edges
    included). Clients without a probe file are reported as missing."""
    ws = [w for w in r.get("windows", []) if w.get("valid")]
    meta = {str(c["pid"]): bool(c["beside_frozen"]) for c in r.get("client_meta", [])}
    out = {g: {"clients": 0, "missing": 0, "timer": 0, "eligible": 0, "skipped": 0, "whole": 0,
               "reduced": 0, "max_gap": 0.0} for g in GROUPS}
    if not ws:
        return out
    t0, t1 = ws[0]["t0"], ws[-1]["t1"]
    keys = (("timer", "ticks_timer"), ("eligible", "ticks_eligible_frozen"),
            ("skipped", "ticks_skipped_frozen"), ("whole", "ticks_skipped_whole"),
            ("reduced", "ticks_reduced"))
    for pid, frozen in meta.items():
        g = out["frozen" if frozen else "live"]
        g["clients"] += 1
        recs = [x for x in r.get("probes", {}).get(pid, []) if t0 <= x["t"] <= t1]
        if len(recs) < 2:
            g["missing"] += 1
            continue
        first, last = recs[0]["counts"], recs[-1]["counts"]
        for name, key in keys:
            g[name] += last.get(key, 0) - first.get(key, 0)
        stamps = [t0] + [x["t"] for x in recs] + [t1]
        g["max_gap"] = max(g["max_gap"], max(b - a for a, b in zip(stamps, stamps[1:])))
    for g in out.values():
        g["gap_ok"] = g["max_gap"] <= gap_limit
    return out


def site_profile(r: dict) -> dict:
    """Per-site timer deltas over the steady window, per neighbour group, as
    (calls, thread-CPU ms) per client per minute, plus each group's whole-process
    CPU from the same records (t2445 diagnostic; probe1 arms only).

    The thread-CPU of an async site includes whatever ran while it awaited, so
    sites nest and overlap: they never add up to the process figure."""
    ws = [w for w in r.get("windows", []) if w.get("valid")]
    meta = {str(c["pid"]): bool(c["beside_frozen"]) for c in r.get("client_meta", [])}
    out = {g: {"clients": 0, "minutes": 0.0, "proc_ms": 0.0, "sites": {}, "forks": {}} for g in GROUPS}
    if not ws:
        return out
    t0, t1 = ws[0]["t0"], ws[-1]["t1"]
    for pid, frozen in meta.items():
        recs = [x for x in r.get("probes", {}).get(pid, []) if t0 <= x["t"] <= t1]
        if len(recs) < 2:
            continue
        a, b = recs[0], recs[-1]
        g = out["frozen" if frozen else "live"]
        g["clients"] += 1
        g["minutes"] += (b["t"] - a["t"]) / 60.0
        g["proc_ms"] += (b["proc_cpu_s"] - a["proc_cpu_s"]) * 1000
        for k, v in b["timers"].items():
            v0 = a["timers"].get(k, [0, 0.0, 0.0])
            s = g["sites"].setdefault(k, [0.0, 0.0])
            s[0] += v[0] - v0[0]
            s[1] += (v[2] - v0[2]) * 1000
        for k, v in b.get("forks", {}).items():
            g["forks"][k] = g["forks"].get(k, 0) + v - a.get("forks", {}).get(k, 0)
    return out


def profile_report(r: dict) -> str:
    prof = site_profile(r)
    md = ["### Per-site profile by neighbour group (per client-minute; inclusive, overlapping)\n"]
    sites = sorted({k for g in prof.values() for k in g["sites"]},
                   key=lambda k: -max((g["sites"].get(k, [0, 0])[1] / g["minutes"]) if g["minutes"] else 0
                                      for g in prof.values()))
    rows = [[f"process CPU, {g} ({prof[g]['clients']} clients)", "–",
             f2(prof[g]["proc_ms"] / prof[g]["minutes"]) if prof[g]["minutes"] else "–"] for g in GROUPS]
    body = []
    for k in sites:
        row = [k]
        for g in GROUPS:
            p = prof[g]
            s = p["sites"].get(k)
            if not p["minutes"] or s is None:
                row += ["–", "–"]
            else:
                row += [f"{s[0] / p['minutes']:.1f}", f2(s[1] / p["minutes"])]
        body.append(row)
    md.append(table(["", "", "ms / client-min"], rows))
    md.append(table(["site", "frozen calls", "frozen CPU ms", "live calls", "live CPU ms"], body))
    forks = sorted({k for g in prof.values() for k in g["forks"]})
    if forks:
        md.append(table(["subprocess", "frozen / client-min", "live / client-min"],
                        [[k] + [f"{prof[g]['forks'].get(k, 0) / prof[g]['minutes']:.2f}" if prof[g]["minutes"] else "–"
                                for g in GROUPS] for k in forks]))
    return "\n".join(md)


def groups_report(out_dir: Path, pairs: list[tuple[str, str]]) -> str:
    """The t2445 tables: per-arm groups and totals, then matched-window pairs."""
    arms = load(out_dir)
    md = ["### Arms by neighbour group (per-client means, % of one core)\n"]
    rows = []
    for n, r in sorted(arms.items()):
        c, g = arm_cpu(r), group_cpu(r)
        if c is None or g is None:
            rows.append([n, r.get("mode"), r.get("panes"), r.get("ablations") or "–", "discarded or no metadata"]
                        + [""] * 8)
            continue
        act = a11_activation(r)
        rows.append([n, r["mode"], r["panes"], r.get("ablations") or "–", f2(c["total"]),
                     f2(c["status_server"]), f2(c["tmux"]),
                     f"{g['frozen']['n']}: {f2(g['frozen']['own'])} / {f2(g['frozen']['client'])}",
                     f"{g['live']['n']}: {f2(g['live']['own'])} / {f2(g['live']['client'])}",
                     f"{act['frozen']['skipped']:.0f}+{act['frozen']['reduced']:.0f}/{act['frozen']['eligible']:.0f}",
                     f"{act['live']['skipped']:.0f}+{act['live']['reduced']:.0f}/{act['live']['eligible']:.0f}",
                     f"{max(x['max_gap'] for x in act.values()):.1f}",
                     c["windows"]])
    md.append(table(["arm", "mode", "panes", "abl", "total", "server", "tmux",
                     "frozen n: own / client", "live n: own / client",
                     "frozen a11 skipped + a12 reduced / eligible", "live a11 skipped + a12 reduced / eligible",
                     "max flush gap s", "windows"], rows))
    for a_name, b_name in pairs:
        if a_name not in arms or b_name not in arms:
            md.append(f"Pair {a_name} − {b_name}: arm missing.\n")
            continue
        ps_ = window_pairs(arms[a_name], arms[b_name])
        md.append(f"### {a_name} − {b_name} (matched windows)\n")
        md.append(table(["window", "overlap", "comparable", "total", "frozen own", "frozen client",
                         "live own", "live client"],
                        [[p["index"], f"{p['overlap']:.0%}", "yes" if p["ok"] else "no", f2(p["total"]),
                          f2(p["frozen_own"]), f2(p["frozen_client"]), f2(p["live_own"]), f2(p["live_client"])]
                         for p in ps_]))
        ok = [p for p in ps_ if p["ok"]]
        if ok:
            md.append("Mean over comparable windows: " + ", ".join(
                f"{k} {f2(st.fmean(p[k] for p in ok if p[k] is not None))}"
                for k in ("total", "frozen_own", "frozen_client", "live_own", "live_client")
                if any(p[k] is not None for p in ok)) + "\n")
    return "\n".join(md)


def verdict(saving: float, base: float, spread: float, base_gap: float,
            active_share: float | None = None) -> str:
    if active_share is not None and active_share < 0.20:
        return "insufficient evidence (switch barely active)"
    if base_gap > spread:
        return "insufficient evidence (baselines disagree)"
    if saving <= 2 * spread:
        return "insufficient evidence (inside noise)"
    if saving >= 0.10 * base:
        return "recommended"
    return "not worth it"


def combine(verdicts: list[str]) -> str:
    if not verdicts:
        return "unmeasured"
    if all(v == "recommended" for v in verdicts):
        return "recommended"
    if all(v == "not worth it" for v in verdicts):
        return "not worth it"
    if "recommended" in verdicts:
        return "insufficient evidence (replicates disagree)"
    return sorted(verdicts, key=lambda v: v.startswith("not"))[0]


def load(out: Path) -> dict[str, dict]:
    arms = {}
    for f in sorted(out.glob("*.json")):
        if f.name.startswith("_") or ".partial-round" in f.name:
            continue
        arms[f.stem] = json.loads(f.read_text())
    return arms


def f2(x: float | None) -> str:
    return "–" if x is None else f"{x:.2f}"


def table(head: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out) + "\n"


def probe_last(r: dict, server: bool = False) -> list[dict]:
    return [v[-1] for k, v in r.get("probes", {}).items() if v and k.startswith("server") == server]


def probe_window(r: dict, server: bool = False) -> list[tuple[dict, dict]]:
    """(first, last) cumulative records inside the arm's steady windows."""
    ws = [w for w in r.get("windows", []) if w.get("valid")]
    if not ws:
        return []
    t0, t1 = ws[0]["t0"], ws[-1]["t1"]
    out = []
    for k, v in r.get("probes", {}).items():
        if k.startswith("server") != server:
            continue
        inside = [x for x in v if t0 <= x["t"] <= t1]
        if len(inside) >= 2:
            out.append((inside[0], inside[-1]))
    return out


def report(out_dir: Path) -> str:
    arms = load(out_dir)
    cpu = {n: arm_cpu(r) for n, r in arms.items()}
    md: list[str] = []
    env = out_dir / "_environment.json"
    if env.exists():
        md.append("Environment: `" + json.dumps(json.loads(env.read_text())) + "`\n")

    def row(n: str) -> list:
        c = cpu.get(n)
        if c is None:
            return [n] + ["discarded"] + [""] * (len(PARTS) + 1)
        return [n, f2(c["total"])] + [f2(c[p]) for p in PARTS] + [c["windows"]]
    head = ["arm", "total"] + list(PARTS) + ["valid windows"]

    # ---- controls ---------------------------------------------------------
    spread: dict[str, float] = {}
    pooled: dict[str, float] = {}
    base_mean: dict[str, float] = {}
    for w, wl in (("q", "quiet"), ("c", "changing")):
        names = sorted(n for n in arms if n.startswith(f"ctl_{w}_"))
        if not names:
            continue
        md.append(f"### Controls, K=8 N=12 shared, {wl}\n")
        md.append(table(head, [row(n) for n in names]))
        groups = {k: [cpu[n]["total"] for n in names if f"_{k}_" in n and cpu[n]] for k in ("plain", "probe0", "probe1")}
        p0 = groups["probe0"]
        tot = lambda k, ids: [cpu[n]["total"] for i in ids for n in [f"ctl_{w}_{k}_{i}"] if cpu.get(n)]
        r1, r2 = tot("probe0", (1, 2, 3)), tot("probe0", (4, 5, 6))
        pl, p1 = tot("plain", (1, 2, 3)), tot("probe1", (1, 2, 3))
        same = [max(v) - min(v) for v in (r1, r2, pl, p1) if len(v) >= 2]
        pair_gaps = [abs(cpu[n]["total"] - cpu[n[:-1] + "B"]["total"]) for n in arms
                     if n.startswith(f"abl_{w}_") and n.endswith("_baseA") and cpu.get(n) and cpu.get(n[:-1] + "B")]
        pair_gaps = sorted(pair_gaps)
        if same:
            spread[w] = max(same + pair_gaps)
            pooled[w] = max(p0) - min(p0) if len(p0) >= 2 else spread[w]
            base_mean[w] = st.fmean(p0)
        rows = []
        for k, v in groups.items():
            if v:
                rows.append([k, len(v), f2(st.fmean(v)), f2(min(v)), f2(max(v)), f2(max(v) - min(v)),
                             f2(st.stdev(v)) if len(v) > 1 else "–"])
        md.append(table(["launch", "arms", "mean total", "min", "max", "max − min", "stdev"], rows))
        if w in spread:
            md.append(f"Same-round A/A spread ({wl}) = **{spread[w]:.2f}**: the largest max − min among identical "
                      f"arms that ran side by side ({', '.join(f2(x) for x in same)} in the control rounds; "
                      f"{len(pair_gaps)} baseline pairs in the ablation rounds, largest {f2(max(pair_gaps)) if pair_gaps else '–'}). "
                      f"Across the two control rounds the counters-off arms span {pooled[w]:.2f} "
                      f"(round means {f2(st.fmean(r1)) if r1 else '–'} and {f2(st.fmean(r2)) if r2 else '–'}): "
                      "ambient load moves every arm of a round together, so only same-round comparisons are used.\n")
            md.append(f"Wrapper cost (counters off − plain, same round) = {f2(st.fmean(r1) - st.fmean(pl)) if r1 and pl else '–'}; "
                      f"enabled counters cost (counters on − off, same round) = {f2(st.fmean(p1) - st.fmean(r2)) if p1 and r2 else '–'}.\n")
        for part in PARTS:
            vals = {k: [cpu[n][part] for n in names if f"_{k}_" in n and cpu[n]] for k in groups}
            md.append(f"- {part}: " + ", ".join(f"{k} {f2(st.fmean(v))}" for k, v in vals.items() if v))
        md.append("")

    # ---- ablations --------------------------------------------------------
    def ablation_tables(prefix: str, title: str, w: str, noise: float | None) -> None:
        rounds = sorted({n.rsplit("_", 1)[0] for n in arms if n.startswith(prefix)})
        if not rounds:
            return
        bases = {rd: [cpu[n] for n in sorted(arms) if n.startswith(rd + "_base") and cpu.get(n)] for rd in rounds}
        gaps = [max(x["total"] for x in v) - min(x["total"] for x in v) for v in bases.values() if len(v) >= 2]
        if noise is None:           # a series with its own controls: its baselines
            if not gaps:
                return
            noise = max(gaps)
        md.append(f"### {title} (same-round A/A spread {noise:.2f})\n")
        rows, per_switch = [], {}
        for rd in rounds:
            bs = bases[rd]
            if len(bs) < 2:
                rows.append([rd, "baselines discarded"] + [""] * 8)
                continue
            base = st.fmean(x["total"] for x in bs)
            gap = max(x["total"] for x in bs) - min(x["total"] for x in bs)
            for n in sorted(arms):
                if not n.startswith(rd + "_") or "_base" in n[len(rd):]:
                    continue
                sw = n.rsplit("_", 1)[1]
                c = cpu[n]
                if c is None:
                    rows.append([sw, rd, "discarded: " + str(arms[n].get("error", "no valid window"))[:60]] + [""] * 7)
                    continue
                saving = base - c["total"]
                act = activity(arms[n], sw)
                v = verdict(saving, base, noise, gap, act[0])
                per_switch.setdefault(sw, []).append((saving, base, v))
                parts = ", ".join(f"{lab} {(st.fmean(x[p] for x in bs) - c[p]):+.2f}" for p, lab in
                                  (("clients_own", "own"), ("clients_child", "child"),
                                   ("status_server", "server"), ("tmux", "tmux")))
                rows.append([sw, rd, " / ".join(f2(x["total"]) for x in bs), f2(gap), f2(c["total"]),
                             f"{saving:+.2f}", f"{saving / base * 100:+.0f}%", parts, act[1], v])
        md.append(table(["switch", "round", "baselines", "baseline max − min", "ablated", "saving",
                         "% of baseline", "saving by bucket", "activation", "verdict"], rows))
        md.append(table(["switch", "replicates", "mean saving", "mean % of baseline", "combined verdict"],
                        [[sw, len(v), f"{st.fmean(x[0] for x in v):+.2f}",
                          f"{st.fmean(x[0] / x[1] for x in v) * 100:+.0f}%", combine([x[2] for x in v])]
                         for sw, v in sorted(per_switch.items())]))

    for w, wl in (("q", "quiet"), ("c", "changing")):
        if w in spread:
            ablation_tables(f"abl_{w}_", f"Ablations, K=8 N=12 shared, {wl}", w, spread[w])
        ablation_tables(f"g4_{w}_", f"Ablations at K=4 (growth check), N=12 shared, {wl}", w, None)

    # ---- scaling ----------------------------------------------------------
    for w, wl in (("q", "quiet"), ("c", "changing")):
        names = sorted(n for n in arms if n.startswith(f"scale_{w}_"))
        if not names:
            continue
        md.append(f"### Client scaling, N=12, plain launches, {wl}\n")
        md.append(table(head, [row(n) for n in names]))
        rows = []
        for mode in ("shared", "inproc"):
            by_k = {}
            for k in (1, 4, 8):
                v = [cpu[n] for n in names if f"_{mode}_k{k}_" in n and cpu[n]]
                if v:
                    by_k[k] = {p: st.fmean(x[p] for x in v) for p in PARTS + ("total",)}
            k0 = [cpu[n]["total"] for n in names if "_k0_" in n and cpu[n]]
            if 1 in by_k and 8 in by_k:
                for p in ("total",) + PARTS:
                    rows.append([mode, p, f2(st.fmean(k0)) if k0 and p in ("total", "tmux") else "–"]
                                + [f2(by_k[k][p]) if k in by_k else "–" for k in (1, 4, 8)]
                                + [f"{(by_k[8][p] - by_k[1][p]) / 7:.3f}"])
        md.append(table(["mode", "bucket", "K=0", "K=1", "K=4", "K=8", "per added client (K8−K1)/7"], rows))

    # ---- other series -----------------------------------------------------
    names = sorted(n for n in arms if n.startswith(("agents_", "shadow_", "noshadow_", "frozen_", "a5chk_")))
    if names:
        md.append("### Agent scaling, shadow, frozen, checks\n")
        md.append(table(head, [row(n) for n in names]))

    # ---- probe counters ---------------------------------------------------
    for n in sorted(arms):
        r = arms[n]
        if r.get("launch") != "probe1" or not cpu.get(n):
            continue
        pw = probe_window(r)
        if not pw:
            continue
        md.append(f"### Counters: {n} (K={r['clients']}, N={r['agents']}, {r['panes']}"
                  f"{', shadow' if r.get('shadow') else ''}{', ' + r['ablations'] if r.get('ablations') else ''})\n")
        ticks = sum(b["timers"]["_refresh_data"][0] - a["timers"]["_refresh_data"][0] for a, b in pw)
        secs = sum(b["t"] - a["t"] for a, b in pw)
        labels = sorted(pw[0][1]["timers"], key=lambda k: -sum(b["timers"][k][2] - a["timers"].get(k, [0, 0, 0])[2] for a, b in pw))
        rows = []
        for k in labels:
            calls = sum(b["timers"][k][0] - a["timers"].get(k, [0, 0, 0])[0] for a, b in pw)
            cpu_s = sum(b["timers"][k][2] - a["timers"].get(k, [0, 0, 0])[2] for a, b in pw)
            if calls:
                rows.append([k, f"{calls / max(1, ticks):.2f}", f"{cpu_s / max(1, ticks) * 1000:.3f}",
                             f"{cpu_s / secs * 100:.4f}"])
        md.append(f"{len(pw)} clients, {ticks} ticks in {secs:.0f} client-seconds "
                  f"(one tick per {secs / max(1, ticks):.2f} s).\n")
        md.append(table(["site", "calls per tick", "thread CPU ms per tick", "% of a core per client"], rows))
        forks: dict[str, int] = {}
        counts: dict[str, float] = {}
        for a, b in pw:
            for k, v in b["forks"].items():
                forks[k] = forks.get(k, 0) + v - a["forks"].get(k, 0)
            for k, v in b["counts"].items():
                counts[k] = counts.get(k, 0) + v - a["counts"].get(k, 0)
        md.append("Forks per tick per client: " + ", ".join(
            f"`{k}` {v / max(1, ticks):.2f}" for k, v in sorted(forks.items(), key=lambda x: -x[1]) if v) + "\n")
        md.append("Counts per tick per client: " + ", ".join(
            f"{k} {v / max(1, ticks):.3g}" for k, v in sorted(counts.items())) + "\n")
        last = probe_last(r)
        ks: dict[str, int] = {}
        for x in last:
            for k, v in x["delta_keysets"].items():
                ks[k] = ks.get(k, 0) + v
        md.append("Delta key-sets (whole run, all clients): " + ", ".join(f"`{k}` {v}" for k, v in sorted(ks.items(), key=lambda x: -x[1])) + "\n")
        la = [x["lat_apply"] for x in last if x["lat_apply"]["n"]]
        lr = [x["lat_render"] for x in last if x["lat_render"]["n"]]
        if la:
            md.append(f"Latency, emission → delta applied: mean {st.fmean(x['mean'] for x in la):.2f} s, max {max(x['max'] for x in la):.2f} s; "
                      f"emission → end of the tick that shows it: mean {st.fmean(x['mean'] for x in lr):.2f} s, "
                      f"max {max(x['max'] for x in lr):.2f} s.\n")
        modes: dict[str, int] = {}
        for x in last:
            for k, v in x["modes"].items():
                modes[k] = modes.get(k, 0) + v
        md.append(f"Client mode at each tick (whole run): {modes}\n")
        sw = probe_window(r, server=True)
        if sw:
            a, b = sw[0]
            commits = b["timers"]["_commit"][0] - a["timers"]["_commit"][0]
            rows = [[k, f"{(b['timers'][k][0] - a['timers'].get(k, [0, 0, 0])[0]) / max(1, commits):.2f}",
                     f"{(b['timers'][k][2] - a['timers'].get(k, [0, 0, 0])[2]) / max(1, commits) * 1000:.3f}"]
                    for k in b["timers"]]
            md.append(table(["server site", "calls per commit", "thread CPU ms per commit"], rows))
            md.append("Server counts per commit: " + ", ".join(
                f"{k} {(v - a['counts'].get(k, 0)) / max(1, commits):.4g}" for k, v in sorted(b["counts"].items())
                if k not in ("subscribers", "full_view_subscribers")) +
                f"; subscribers {b['counts'].get('subscribers')}, full-view {b['counts'].get('full_view_subscribers')}\n")

    # ---- startup burst ----------------------------------------------------
    rows = []
    for n in sorted(arms):
        sb = arms[n].get("startup_burst", {}).get("clients") or {}
        if not n.startswith("ctl_") or not sb:
            continue
        v = list(sb.values())
        rows.append([n, len(v), f2(st.fmean(x["seconds"] for x in v)), f2(sum(x["own_s"] for x in v)),
                     f2(sum(x["child_s"] for x in v)), f2(sum(x["polled_maintenance_s"] for x in v)),
                     json.dumps(arms[n]["readiness"]["maintenance_children_seen"])])
    if rows:
        md.append("### Startup window (launch → ready), control arms: CPU seconds, all clients\n")
        md.append(table(["arm", "clients", "seconds", "own CPU s", "child CPU s", "of which polled maintenance s",
                         "maintenance children seen"], rows))

    # ---- discarded --------------------------------------------------------
    rows = []
    for n, r in sorted(arms.items()):
        if r.get("error"):
            rows.append([n, "arm", r["error"]])
        for d in r.get("discarded", []):
            rows.append([n, d["window"], d["reason"]])
    md.append("### Discarded windows and arms\n")
    md.append(table(["arm", "window", "reason"], rows) if rows else "None.\n")
    retr = [x for r in arms.values() for w in r.get("windows", []) for c in w["clients"].values() for x in c["retries"]]
    if retr:
        md.append(f"Boundary reads: {len(retr)}, retried {sum(1 for x in retr if x)} "
                  f"(max {max(retr)} retries for one read).\n")
    corr = [(c["minus_pre_window"], c["plus_alive_at_end"]) for r in arms.values() for w in r.get("windows", [])
            if w.get("valid") for c in w["clients"].values()]
    if corr:
        md.append(f"Boundary corrections in valid windows (clock ticks, per client-window): "
                  f"pre-window subtracted mean {st.fmean(x[0] for x in corr):.2f}, max {max(x[0] for x in corr)}; "
                  f"alive-at-end added (incl. persistent children) mean {st.fmean(x[1] for x in corr):.2f}.\n")
    return "\n".join(md)


def activity(r: dict, sw: str) -> tuple[float | None, str]:
    """(share of ticks on which the switch acted or None, text)."""
    last = probe_last(r)
    if not last:
        return None, "no probe file"
    tot: dict[str, float] = {}
    for x in last:
        for k, v in x["counts"].items():
            tot[k] = tot.get(k, 0) + v
    ticks = tot.get("ticks_timer") or tot.get("ticks") or 0
    keys = {"a5a": "ticks_skipped_redraw", "a5b": "ticks_skipped_whole", "a1": "a1_server_set_used",
            "a2": "a2_clear_skipped", "a3f": "a3f_skipped", "a3k": "a3k_skipped", "a3w": "a3w_skipped",
            "a3c": "a3c_skipped", "a3s": "a3s_skipped", "a3": "a3w_skipped",
            "a11": "ticks_skipped_frozen", "a12": "ticks_reduced"}
    if sw == "a4":
        run, skip = tot.get("a4_seed_run", 0), tot.get("a4_seed_skipped", 0)
        share = skip / (run + skip) if run + skip else 0.0
        return share, f"{skip:.0f} of {run + skip:.0f} reseeds skipped"
    if sw in keys and ticks:
        n = tot.get(keys[sw], 0)
        text = f"{n:.0f} of {ticks:.0f} ticks"
        if sw in ("a5a", "a5b"):
            text += f" ({tot.get('ticks_eligible', 0):.0f} eligible)"
        return n / ticks, text
    return None, "always on" if sw in ("a8", "a9", "a10") else "?"


def selftest() -> int:
    def arm(mode, own, child, pers, srv, tmux, valid=(True, True)):
        return {"mode": mode, "windows": [{"valid": v, "clients": {
            "1": {"own_pct": own, "child_pct": child, "persistent_pct": pers},
            "2": {"own_pct": own, "child_pct": child, "persistent_pct": pers}},
            "others": {"status_server": srv, "status_server_children": 0.1, "tmux": tmux}} for v in valid]}
    checks = []
    c = arm_cpu(arm("shared", 0.3, 0.4, 0.5, 0.6, 0.7))
    checks.append(("shared total ignores the client's persistent child (the server itself)",
                   abs(c["total"] - (0.6 + 0.8 + 0.7 + 0.7)) < 1e-9))
    c = arm_cpu(arm("inproc", 0.3, 0.4, 0.5, 0.0, 0.7))
    checks.append(("in-process total counts each control client", abs(c["control_clients"] - 1.0) < 1e-9))
    checks.append(("an arm with no valid window has no figure", arm_cpu(arm("shared", 1, 1, 1, 1, 1, (False,))) is None))
    c = arm_cpu({"mode": "shared", "windows": arm("shared", 1, 0, 0, 0, 0, (True,))["windows"]
                 + arm("shared", 9, 0, 0, 0, 0, (False,))["windows"]})
    checks.append(("invalid windows are not averaged in", abs(c["clients_own"] - 2.0) < 1e-9 and c["windows"] == 1))
    checks.append(("recommended", verdict(1.0, 8.0, 0.3, 0.1) == "recommended"))
    checks.append(("below 10% is not worth it", verdict(0.7, 8.0, 0.3, 0.1) == "not worth it"))
    checks.append(("inside 2x spread", verdict(0.5, 8.0, 0.3, 0.1).startswith("insufficient")))
    checks.append(("baselines disagree", "baselines" in verdict(3.0, 8.0, 0.3, 0.4)))
    checks.append(("barely active", "barely" in verdict(3.0, 8.0, 0.3, 0.1, 0.1)))
    checks.append(("replicates must agree", combine(["recommended", "not worth it"]).startswith("insufficient")))
    checks.append(("both recommended", combine(["recommended", "recommended"]) == "recommended"))

    # t2445: groups by beside_frozen keep arm_cpu's accounting.
    def garm(mode, t0=0.0, valid=True):
        return {"mode": mode, "client_meta": [{"pid": 1, "beside_frozen": True}, {"pid": 2, "beside_frozen": False}],
                "windows": [{"index": 0, "t0": t0, "t1": t0 + 60, "valid": valid, "clients": {
                    "1": {"own_pct": 0.5, "child_pct": 0.25, "persistent_pct": 0.125},
                    "2": {"own_pct": 1.0, "child_pct": 0.5, "persistent_pct": 0.25}},
                    "others": {"status_server": 2.0, "status_server_children": 0.0, "tmux": 1.0}}]}
    for mode in ("shared", "inproc"):
        c, g = arm_cpu(garm(mode)), group_cpu(garm(mode))
        clients = c["clients_own"] + c["clients_child"] + c["control_clients"]
        checks.append((f"{mode}: groups add up to the arm's client total",
                       abs(g["frozen"]["client_sum"] + g["live"]["client_sum"] - clients) < 1e-9))
    g = group_cpu(garm("shared"))
    checks.append(("shared: a client's persistent child (the server) is not in its figure",
                   abs(g["frozen"]["client"] - 0.75) < 1e-9))
    checks.append(("own is reported apart", abs(g["live"]["own"] - 1.0) < 1e-9))
    checks.append(("no metadata, no groups", group_cpu({"mode": "shared", "windows": garm("shared")["windows"]}) is None))
    p = window_pairs(garm("shared"), garm("shared", t0=20.0))
    checks.append(("67% overlap is not comparable", len(p) == 1 and not p[0]["ok"]))
    p = window_pairs(garm("shared"), garm("shared", t0=5.0))
    checks.append(("92% overlap is comparable, identical arms differ by 0",
                   p[0]["ok"] and abs(p[0]["total"]) < 1e-9 and abs(p[0]["frozen_client"]) < 1e-9))
    r = garm("shared")
    r["probes"] = {"1": [{"t": 2.0, "counts": {"ticks_timer": 1, "ticks_eligible_frozen": 0}},
                         {"t": 14.0, "counts": {"ticks_timer": 5, "ticks_eligible_frozen": 4, "ticks_skipped_frozen": 4}},
                         {"t": 50.0, "counts": {"ticks_timer": 17, "ticks_eligible_frozen": 16,
                                                "ticks_skipped_frozen": 16}}],
                   "2": [{"t": 1.0, "counts": {"ticks_timer": 1}}, {"t": 59.0, "counts": {"ticks_timer": 20}}]}
    act = a11_activation(r)
    checks.append(("a11: deltas over the steady window, first record not subtracted again",
                   act["frozen"]["skipped"] == 16 and act["frozen"]["eligible"] == 16))
    checks.append(("a11: a 36 s flush gap fails the 15 s limit", not act["frozen"]["gap_ok"]))
    checks.append(("a11: live client counts nothing", act["live"]["skipped"] == 0 and act["live"]["eligible"] == 0))
    for name, ok in checks:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    bad = sum(1 for _, ok in checks if not ok)
    print(f"RESULT: {'FAIL' if bad else 'PASS'} ({len(checks)} checks, {bad} failed)")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", help="directory of arm files")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--groups", action="store_true",
                    help="t2445 tables: arms split by beside_frozen, and --pair comparisons")
    ap.add_argument("--pair", action="append", default=[], metavar="A:B",
                    help="with --groups: matched-window A − B (repeatable)")
    ap.add_argument("--profile", metavar="ARM",
                    help="t2445: per-site profile of one probe1 arm, by neighbour group")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if not a.out:
        ap.error("--out or --selftest")
    if a.profile:
        print(profile_report(load(Path(a.out))[a.profile]))
        return 0
    if a.groups:
        pairs = [tuple(p.split(":", 1)) for p in a.pair]
        print(groups_report(Path(a.out), pairs))
        return 0
    print(report(Path(a.out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
