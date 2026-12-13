#!/usr/bin/env python3
"""Run the t2437 measurement matrix in rounds (see README.md).

    run_matrix.py --base B [--max-rounds N] [--list]

A round is a set of arms started together, each on its own isolated tmux
server, so the arms of a round see the same ambient load. An ablation round is
[baseline, 4-5 switches, baseline]: a switch is compared with
the two baselines that ran beside it. Finished arms (B/out/<name>.json) are
skipped, so the script can be re-run until every round is done.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
K, N = 8, 12
SWITCHES = ["a1", "a2", "a3f", "a3k", "a3w", "a3c", "a3s", "a3", "a4", "a5a", "a5b", "a8", "a9"]
GROUPS = ((0, 5), (5, 9), (9, 13))


def arm(name, **kw):
    return {"name": name, **kw}


def rounds() -> list[tuple[str, list[dict]]]:
    out = []
    # 1. controls at the decision arm: A/A (probe0) and three-way overhead
    for wl in ("quiet", "changing"):
        w = wl[0]
        out.append((f"control_{w}_1", [arm(f"ctl_{w}_probe0_{i}", panes=wl, launch="probe0") for i in (1, 2, 3)]
                    + [arm(f"ctl_{w}_plain_{i}", panes=wl, launch="plain") for i in (1, 2, 3)]))
        out.append((f"control_{w}_2", [arm(f"ctl_{w}_probe0_{i}", panes=wl, launch="probe0") for i in (4, 5, 6)]
                    + [arm(f"ctl_{w}_probe1_{i}", panes=wl, launch="probe1") for i in (1, 2, 3)]))
    # 2. ablations, two replicates with different grouping
    for rep in (1, 2):
        order = SWITCHES if rep == 1 else SWITCHES[3:] + SWITCHES[:3]
        for wl in ("quiet", "changing"):
            w = wl[0]
            for g, (lo, hi) in enumerate(GROUPS):
                group = order[lo:hi]
                tag = f"abl_{w}_r{rep}g{g}"
                out.append((tag, [arm(f"{tag}_baseA", panes=wl, launch="probe0")]
                            + [arm(f"{tag}_{s}", panes=wl, launch="probe0", abl=s) for s in group]
                            + [arm(f"{tag}_baseB", panes=wl, launch="probe0")]))
    # 3. client scaling, plain launches
    for rep in (1, 2):
        for wl in ("quiet", "changing"):
            w = wl[0]
            out.append((f"scale_{w}_r{rep}", [arm(f"scale_{w}_k0_r{rep}", panes=wl, clients=0)]
                        + [arm(f"scale_{w}_{m}_k{k}_r{rep}", panes=wl, clients=k, mode=m)
                           for m in ("shared", "inproc") for k in (1, 4, 8)]))
    # 4. agent scaling, shadow, frozen
    for rep in (1, 2):
        out.append((f"misc_r{rep}", [
            arm(f"agents_n4_k4_r{rep}", agents=4, clients=4, panes="changing"),
            arm(f"agents_n24_k4_r{rep}", agents=24, clients=4, panes="changing"),
            arm(f"shadow_k4_r{rep}", clients=4, panes="changing", shadow=True, launch="probe1"),
            arm(f"noshadow_k4_r{rep}", clients=4, panes="changing", launch="probe1"),
            arm(f"frozen_k4_r{rep}", clients=4, panes="quiet", frozen=True),
            arm(f"frozen_k8_r{rep}", clients=8, panes="quiet", frozen=True),
        ]))
    # 5. a5 behaviour checks (counters on): one real change on a quiet view,
    #    and a pane change under the followed agent on the shadow arm
    out.append(("a5_checks", [
        arm("a5chk_base_poke", clients=4, panes="quiet", launch="probe1", poke_at=20),
        arm("a5chk_a5a_poke", clients=4, panes="quiet", launch="probe1", abl="a5a", poke_at=20),
        arm("a5chk_a5b_poke", clients=4, panes="quiet", launch="probe1", abl="a5b", poke_at=20),
        arm("a5chk_base_swap", clients=4, panes="quiet", launch="probe1", shadow=True, swap_at=20),
        arm("a5chk_a5a_swap", clients=4, panes="quiet", launch="probe1", abl="a5a", shadow=True, swap_at=20),
    ]))
    return out


def extra_rounds(path: Path) -> list[tuple[str, list[dict]]]:
    """Rounds added after the first results (the K=4 growth reruns): a JSON
    file of [[tag, [arm, …]], …] next to the results."""
    if not path.is_file():
        return []
    return [(tag, arms) for tag, arms in json.loads(path.read_text())]


def cmd_for(base: Path, a: dict) -> list[str]:
    c = [sys.executable, str(HERE / "bench.py"), "arm", "--base", str(base), "--name", a["name"],
         "--agents", str(a.get("agents", N)), "--clients", str(a.get("clients", K)),
         "--mode", a.get("mode", "shared"), "--panes", a["panes"], "--launch", a.get("launch", "plain")]
    if a.get("abl"):
        c += ["--abl", a["abl"]]
    for flag in ("frozen", "shadow"):
        if a.get(flag):
            c.append(f"--{flag}")
    for opt in ("poke_at", "swap_at"):
        if a.get(opt):
            c += [f"--{opt.replace('_', '-')}", str(a[opt])]
    return c


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--max-rounds", type=int, default=0)
    ap.add_argument("--extra", default="", help="JSON file with additional rounds")
    ap.add_argument("--only-extra", action="store_true",
                    help="run only the rounds of --extra, not the t2437 matrix (t2445)")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    base = Path(a.base).resolve()
    out = base / "out"
    out.mkdir(parents=True, exist_ok=True)
    if a.only_extra and not a.extra:
        ap.error("--only-extra needs --extra")
    plan = ([] if a.only_extra else rounds()) + (extra_rounds(Path(a.extra)) if a.extra else [])
    if a.list:
        for tag, arms in plan:
            done = sum((out / f"{x['name']}.json").exists() for x in arms)
            print(f"{tag}: {done}/{len(arms)}  " + " ".join(x["name"] for x in arms))
        return 0
    env_file = out / "_environment.json"
    if not env_file.exists():
        def sh(*c):
            return subprocess.run(c, capture_output=True, text=True).stdout.strip()
        env_file.write_text(json.dumps({
            "kernel": platform.release(), "python": sys.version.split()[0],
            "tmux": sh("tmux", "-V"), "cpus": os.cpu_count(),
            "head": json.loads((base / "template" / ".bench_template.json").read_text())["head"],
            "started": time.strftime("%Y-%m-%dT%H:%M:%S%z")}, indent=1))
    subprocess.run([sys.executable, str(HERE / "bench.py"), "reap"])
    ran = 0
    log = open(out / "_rounds.log", "a")
    for tag, arms in plan:
        todo = [x for x in arms if not (out / f"{x['name']}.json").exists()]
        if not todo:
            continue
        if len(todo) != len(arms):
            # a round is only meaningful whole: its arms must share the load
            for x in arms:
                f = out / f"{x['name']}.json"
                if f.exists():
                    f.rename(out / f"{x['name']}.partial-round.json")
            todo = arms
        if a.max_rounds and ran >= a.max_rounds:
            break
        t0 = time.time()
        load0 = Path("/proc/loadavg").read_text().split()[:3]
        procs = [subprocess.Popen(cmd_for(base, x), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                 for x in todo]
        lines = [p.communicate()[0].strip().splitlines()[-1:] for p in procs]
        rec = {"round": tag, "t0": t0, "seconds": round(time.time() - t0, 1), "loadavg_before": load0,
               "loadavg_after": Path("/proc/loadavg").read_text().split()[:3],
               "arms": [x["name"] for x in todo], "rc": [p.returncode for p in procs]}
        log.write(json.dumps(rec) + "\n"); log.flush()
        print(f"ROUND {tag}: {rec['seconds']}s load {load0[0]}->{rec['loadavg_after'][0]}")
        for ln in lines:
            print("  " + (ln[0] if ln else "(no output)"))
        ran += 1
    left = sum(1 for tag, arms in plan if any(not (out / f"{x['name']}.json").exists() for x in arms))
    print(f"REMAINING ROUNDS: {left}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
