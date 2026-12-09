---
priority: high
risk_code_health: high
risk_goal_achievement: medium
effort: medium
depends: []
issue_type: performance
status: Done
labels: [monitor, minimonitor, performance, sitrep]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
risk_mitigation_tasks: [2482, 2483]
assigned_to: dario-e@beyond-eye.com
anchor: 2034
implemented_with: claudecode/fable5_2
created_at: 2026-12-07 12:35
updated_at: 2026-12-09 18:17
completed_at: 2026-12-09 18:17
---

## Problem

Every `ait monitor` and `ait minimonitor` instance runs the full background maintenance pass on its own, every `_MARKS_PURGE_INTERVAL` (600 s), for every project root of every session on the tmux server. The work is identical whichever instance runs it, so its cost grows with the number of open monitors instead of the number of project roots.

The pass is `_maintenance()` in `AgentMarksMixin` (`.aitask-scripts/monitor/monitor_shared.py`): `_maybe_offer_concerns`, `_maybe_purge_marks`, `_maybe_purge_sessions`, `_maybe_harvest_sitrep`, `_maybe_detect_sitrep_crashes`, `_maybe_refresh_sitrep`. Each `_maybe_*` guards only against stacking within its own process (`*_inflight`, `*_due_at`). Nothing coordinates across processes; `lib/sitrep_refresh.py` states "There is no refresh mutex" (concurrent runs are safe, only wasteful).

## Measured evidence (2026-12-07, live host, 24 cores)

Host state: one tmux server (`-L ait`), 5 project sessions (aitasks, aitasks_go, animeless, thinking_app, thinking_backend, all with a sitrep store), 81 minimonitors + 5 monitors, 17 of 24 cores busy.

Method: for 300 s, poll `/proc` every 0.1 s, track each direct child of a monitor process and keep its last-seen `utime+stime+cutime+cstime` (so reaped descendants are counted), grouped by script, verb and `--root`. A minimonitor from one project was observed refreshing another project's root (`thinking_app/.aitask-scripts/lib/sitrep_refresh.py run --root /home/ddt/Work/aitasks`).

| Step | CPU-s per run | Runs in 300 s | Cores |
|---|---|---|---|
| `sitrep_refresh.py run`, root aitasks | 9.9 | 35 | 1.16 |
| `sitrep_refresh.py run`, root thinking_app | 4.7 | 35 | 0.55 |
| `sitrep_refresh.py run`, root aitasks_go | 4.4 | 35 | 0.51 |
| `sitrep_refresh.py run`, root thinking_backend | 3.3 | 35 | 0.39 |
| `sitrep_refresh.py run`, root animeless | 0.6 | 35 | 0.07 |
| `aitask_sitrep_harvest.sh all` | 9.2 | 39 | 1.19 |
| `agent_freeze.py reconcile` (sessions purge) | 5.2 | 37 | 0.64 |
| `aitask_sitrep_harvest.sh crashed` (5 roots) | 2.1 total | 43 each | 0.31 |
| marks purge, sessions purge wrapper, `desync_state.py snapshot` | < 0.1 | | ~0.01 |

About 39 CPU-s per monitor per 600 s, times 86 instances: roughly 5 cores in this window (7.7 in an earlier 120 s window; the passes come in bursts). Run once per host the same work is about 0.07 cores. For comparison the monitors' own processes used 1.4 cores (minimonitor, 1.7% each) and 0.2 cores (monitor, 4.1% each).

## Goal

Each maintenance step runs once per interval per host (per project root where it is root-scoped), however many monitors are open, and still runs when any single monitor is the only one open.

## Design questions to settle in the plan

- Where the single run lives. Candidates: (a) a cross-process claim per step (and per root), e.g. a due-stamp file claimed atomically before the run, so the first instance past the due time runs and the others skip; (b) the shared status server owns maintenance, since it is already one process per tmux server; (c) only the full `ait monitor` runs it. Option (c) fails when no full monitor is open; (b) must keep working in in-process fallback mode (`AITASKS_MONITOR_SERVER=0`) and with the Go backend.
- Scope of the claim: the tmux server, the host, or the project root. Sitrep stores are per root; marks and sessions stores are per user.
- A claimant that dies mid-run must not block the step for longer than one interval. A failed run must not count as done (today a failure retries after the same interval; keep that).
- Monitors on different framework versions (each project runs its own `.aitask-scripts/` copy against other projects' roots) must agree on the claim format, or degrade to today's behaviour.
- `_maybe_offer_concerns` is per-instance UI work; check which steps are truly instance-independent before moving them.
- Startup grace (`_MARKS_PURGE_STARTUP_GRACE`) and the "harvest and crash detection before refresh" ordering must survive.

## Coordination

- t2437 (Implementing) investigates what each minimonitor repeats on the status-server refresh path and will propose ranked follow-ups. This task is the follow-up for the maintenance pass, which that task's candidate list does not name. If t2437's plan chooses the status server as the owner of shared derived work, prefer the same owner here.
- t2352 (Implementing) moves the frozen sitrep badge derivation into the status server, the same "one derivation per producer" shape.
- t2224 notes the interval timer also drives maintenance; lengthening that timer must not change maintenance cadence.

## Verification

- A live test with several real monitor/minimonitor apps on an isolated tmux server (isolation as in `tests/test_monitor_status_server_live.py`), with stubbed maintenance scripts that log argv: over N intervals each step runs once per interval per root, independent of the number of apps; a control with one app shows the same count.
- Kill the claimant mid-run: another instance runs the step within one interval.
- Re-run the 300 s `/proc` measurement above on a comparable host load and record the before/after cores in the plan.

## Follow-ups in this chain

Ordered by dependency: t2444 (trail drift and helper-call cost inside the refresh), then t2445 (minimonitor tick beside frozen agents), then t2446 (idle Codex pane CPU). Each re-measures before implementing and cites the outputs below.

## Evidence appendix

Raw outputs of the 2026-12-07 measurement (host omg16, 24 cores, load average 24.6, tree at 622ec2c2d with uncommitted changes) and the two sampling scripts, kept here because the originals lived in a session scratch directory. Both scripts only read `/proc` and `tmux list-panes`.

### Output A: `sample.py 120` (whole host, 120 s)

"by program" is sampled every 0.15 s and misses short-lived processes (12.1 of 17.0 busy cores attributed). "by tmux pane tree" is exact: it sums `utime+stime+cutime+cstime` over each pane's process tree, so it includes exited children.

```
window 120s  system busy 17.0 cores (user 13.8, sys 2.9)  sampler 0.13 cores  forks 8398
attributed by sampling 12.1 cores

== by program (cores, new procs/min)
  2.45      136  ait:trail_gather drift
  1.89        3  java
  1.39        0  ait:minimonitor_app
  1.04        1  test runs
  0.95        0  codex
  0.76       43  ait:sitrep_refresh worker
  0.72       20  node
  0.61       87  tmux
  0.35       60  chromium
  0.30      295  ait:sitrep_harvest plan
  0.26        0  claude
  0.21        0  ait:monitor_app
  0.15       30  ait:sitrep_crash apply
  0.14      737  kernel/unknown
  0.11       31  ait:sitrep_crash plan
  0.10      209  ait:agent_sessions
  0.07        5  ait:trail_links export
  0.07       45  ait:sitrep_refresh run
  0.05        0  ait:status_server serve
  0.04      287  ait:aitask_artifact get
  0.04       20  ait:sitrep_refresh dworker
  0.03       36  ait:sitrep_todo set-state-batch
  0.02      182  ait:tmux_bootstrap
  0.02        0  ait:frozenagent_app
  0.02        6  ait:agent_freeze reconcile

== by tmux pane tree (exact, incl. exited children)
  9.06  n= 81  avg  11.2%  ait:minimonitor_app
  4.18  n= 36  avg  11.6%  claude
  0.96  n= 30  avg   3.2%  codex
  0.37  n=  5  avg   7.3%  ait:monitor_app
  0.12  n=  1  avg  11.8%  ait:sitrep_tui_app
  0.02  n= 45  avg   0.0%  ait:frozenagent_app [frozen]
pane trees total 14.70
```

The three busiest panes were Claude agents running tests / java (172%, 105%, 98%); the next 21 were all minimonitors at 19-51%, i.e. minimonitors caught mid-maintenance.

### Output B: `maint.py 300` (direct children of monitors, 300 s)

```
window 300s; monitors: {'minimonitor_app': 81, 'monitor_app': 5}
own CPU minimonitor_app: 1.42 cores total, 1.7% each
own CPU monitor_app: 0.20 cores total, 4.1% each

 cores  runs cpu-s/run wall/run maxwall  command  root
  1.19    39      9.18      9.7    12.9  aitask_sitrep_harvest.sh all
  1.16    35      9.94     17.0    23.9  sitrep_refresh.py run  aitasks
  0.64    37      5.17      5.4     7.5  agent_freeze.py reconcile
  0.55    35      4.73      4.7     7.1  sitrep_refresh.py run  thinking_app
  0.51    35      4.36      4.3     6.0  sitrep_refresh.py run  aitasks_go
  0.39    35      3.34      3.4     4.9  sitrep_refresh.py run  thinking_backend
  0.16    43      1.14      2.7    17.3  aitask_sitrep_harvest.sh crashed  aitasks
  0.07    35      0.61      0.6     1.0  sitrep_refresh.py run  animeless
  0.05     3      5.41      5.7     6.5  aitask_frozen.sh reconcile
  0.05    43      0.32      0.7     1.1  aitask_sitrep_harvest.sh crashed  thinking_app
  0.04    43      0.30      0.6     1.1  aitask_sitrep_harvest.sh crashed  thinking_backend
  0.03    43      0.20      0.3     0.5  aitask_sitrep_harvest.sh crashed  aitasks_go
  0.03    43      0.18      0.3     0.5  aitask_sitrep_harvest.sh crashed  animeless
  0.01    46      0.05      0.1     0.6  desync_state.py snapshot
  0.00    39      0.02      0.0     0.1  aitask_agent_sessions.sh purge
  0.00    33      0.01      0.0     0.0  aitask_agent_marks.sh purge
  0.00   539      0.00      0.0     0.1  aitask_shadow_capture.sh
  0.00   695      0.00      0.0     0.1  tmux
```

Known defect of `maint.py`, and one row omitted above for that reason: it counts a child from zero, so a child that already existed when sampling started is charged its whole lifetime. The run printed `36.01 cores` for the long-lived `status_server.py serve` (10806 CPU-s of lifetime); its real rate was 0.05 cores (output A). Subtract a first-sample baseline before reusing the script. Every other row is a process born inside the window. Sum of the rows above: about 4.9 cores.

### Output C: idle agent processes (own CPU, 30 s)

`utime+stime` delta of each `codex` and `claude` process over 30 s (children excluded).

```
codex  n=35 own-cpu% over 30s: min 0.0 median 3.1 max 3.5 total 0.95 cores
claude n=38 own-cpu% over 30s: min 0.0 median 0.3 max 10.0 total 0.32 cores
```

### Host shape at measurement time

`tmux -L ait list-panes -a`: 5 project sessions (aitasks 43 windows, thinking_back 17, thinkingapp 14, animeless 8, aitasks_go 5) plus `_ait_control`; `pgrep -fc monitor/minimonitor_app.py` gave 82, `monitor/monitor_app.py` 6 (one of each not under a tmux pane root at sampling time). All five roots had `.aitask-sitrep/store.init`. `_MARKS_PURGE_INTERVAL = 600.0`, `_MARKS_PURGE_STARTUP_GRACE = 60.0`, `_SITREP_REFRESH_BUDGET = 60.0`.

### Script: `sample.py <seconds>`

```python
import os, time, re, sys, subprocess, collections, json
HZ = os.sysconf('SC_CLK_TCK')
DUR = float(sys.argv[1]); IV = 0.15
def read(pid):
    try:
        s = open(f'/proc/{pid}/stat','rb').read().decode('latin1')
        r = s[s.rindex(')')+2:].split()
        return int(r[1]), int(r[11])+int(r[12]), int(r[13])+int(r[14]), r[19]
    except Exception: return None
def cmd(pid):
    try: return open(f'/proc/{pid}/cmdline','rb').read().replace(b'\0',b' ').decode('utf8','replace').strip()
    except Exception: return ''
def classify(c):
    if not c: return 'kernel/unknown'
    m = re.search(r'\.aitask-scripts/(?:\w+/)*([\w]+)\.(py|sh)(.*)', c)
    if m:
        n, rest = m.group(1), m.group(3).split()
        verb = rest[0] if rest and re.match(r'^[a-z][a-z_-]*$', rest[0]) else ''
        return 'ait:'+n+(' '+verb if verb else '')
    if '/tests/' in c or 'run_all_python' in c or 'pytest' in c or 'exec(eval(sys.stdin' in c: return 'test runs'
    b = os.path.basename(c.split()[0]).rstrip(':')
    return b
def scan():
    out = {}
    for d in os.listdir('/proc'):
        if d.isdigit():
            r = read(d)
            if r: out[int(d)] = r
    return out
def stat():
    v = list(map(int, open('/proc/stat').readline().split()[1:]))
    return sum(v)-v[3]-v[4], v
panes = {}
for l in subprocess.run(['tmux','-L','ait','list-panes','-a','-F','#{pane_pid}\t#{session_name}\t#{window_name}\t#{pane_id}\t#{@aitask_frozen}'],capture_output=True,text=True).stdout.splitlines():
    p = l.split('\t'); panes[int(p[0])] = p[1:]
def trees(s):
    kids = collections.defaultdict(list)
    for p,r in s.items(): kids[r[0]].append(p)
    res = {}
    for root in panes:
        if root not in s: continue
        tot=0; st=[root]
        while st:
            p=st.pop(); tot+=s[p][1]+s[p][2]; st+=kids[p]
        res[root]=tot
    return res
first = scan(); b0,v0 = stat(); t0=time.time(); tr0=trees(first)
seen = {p:[r[1], r[1], cmd(p), r[3], r[0]] for p,r in first.items()}
done=[]; spawned=collections.Counter(); me=os.getpid(); last=first
while time.time()-t0 < DUR:
    time.sleep(IV)
    s = scan(); last=s
    for p,r in s.items():
        e = seen.get(p)
        if e is None or e[3]!=r[3]:
            if e: done.append((p,e))
            c = cmd(p)
            if not c or (r[0] in seen and c==seen[r[0]][2]):  # pre-exec
                pass
            seen[p] = [0, r[1], c, r[3], r[0]]
        else:
            e[1]=r[1]
            if p in s and e[1]-e[0] < 3: e[2] = cmd(p) or e[2]
b1,v1 = stat(); el=time.time()-t0; tr1=trees(last)
allp = done+list(seen.items())
cat=collections.Counter(); cnt=collections.Counter()
for p,e in allp:
    if p==me: continue
    k=classify(e[2]); cat[k]+=(e[1]-e[0])/HZ
    if e[0]==0: cnt[k]+=1
print(f'window {el:.0f}s  system busy {(b1-b0)/HZ/el:.1f} cores (user {(v1[0]-v0[0]+v1[1]-v0[1])/HZ/el:.1f}, sys {(v1[2]-v0[2])/HZ/el:.1f})  sampler {(last[me][1]-first[me][1])/HZ/el:.2f} cores  forks {len([1 for p,e in allp if e[0]==0])}')
print(f'attributed by sampling {sum(cat.values())/el:.1f} cores\n')
print('== by program (cores, new procs/min)')
for k,v in cat.most_common(35): print(f'{v/el:6.2f} {cnt[k]*60/el:8.0f}  {k}')
print('\n== by tmux pane tree (exact, incl. exited children)')
kind=collections.Counter(); n=collections.Counter(); per=[]
for root in tr1:
    if root not in tr0: continue
    d=(tr1[root]-tr0[root])/HZ/el
    c=classify(first[root] and seen[root][2]); 
    if panes[root][3]: c+=' [frozen]'
    kind[c]+=d; n[c]+=1; per.append((d,c,panes[root][0],panes[root][1],panes[root][2]))
for k,v in kind.most_common(): print(f'{v:6.2f}  n={n[k]:3d}  avg {v/n[k]*100:5.1f}%  {k}')
print(f'pane trees total {sum(kind.values()):.2f}')
print('\n== top panes')
for x in sorted(per,reverse=True)[:25]: print(f'{x[0]*100:6.1f}%  {x[1]:32s} {x[2]} {x[3]} {x[4]}')
```

### Script: `maint.py <seconds>`

```python
import os, time, re, sys, collections
HZ=os.sysconf('SC_CLK_TCK'); DUR=float(sys.argv[1])
def stat(pid):
    try:
        s=open(f'/proc/{pid}/stat','rb').read().decode('latin1'); r=s[s.rindex(')')+2:].split()
        return int(r[1]), sum(map(int,r[11:15])), int(r[11])+int(r[12]), r[19]
    except Exception: return None
def cmd(pid):
    try: return open(f'/proc/{pid}/cmdline','rb').read().split(b'\0')
    except Exception: return []
mons={}
for d in os.listdir('/proc'):
    if d.isdigit():
        c=b' '.join(cmd(d))
        m=re.search(rb'/Work/(\w+)/\.aitask-scripts/monitor/(minimonitor_app|monitor_app)\.py',c)
        if m: mons[int(d)]=(m.group(2).decode(),m.group(1).decode(),stat(d)[2])
def key(argv):
    a=[x.decode('utf8','replace') for x in argv if x]
    s=next((os.path.basename(x) for x in a if '.aitask-scripts/' in x),None)
    if not s: return os.path.basename(a[0]) if a else '?', ''
    i=next(i for i,x in enumerate(a) if '.aitask-scripts/' in x)
    rest=a[i+1:]; verb=rest[0] if rest and not rest[0].startswith('-') else ''
    root=''
    if '--root' in rest: root=os.path.basename(rest[rest.index('--root')+1])
    return (s+' '+verb).strip(), root
kids={}  # (pid,starttime)->[key,root,cpu,first,last,montype]
t0=time.time()
while time.time()-t0<DUR:
    now=time.time()
    for d in os.listdir('/proc'):
        if not d.isdigit(): continue
        s=stat(d)
        if not s or s[0] not in mons: continue
        k=(int(d),s[3]); e=kids.get(k)
        if e is None:
            kk=key(cmd(d)); e=kids[k]=[kk[0],kk[1],0,now,now,mons[s[0]][0],s[0]]
        elif e[0] in('python','bash','?','env'):
            kk=key(cmd(d)); e[0],e[1]=kk
        e[2]=s[1]; e[4]=now
    time.sleep(0.1)
el=time.time()-t0
own=collections.Counter(); n=collections.Counter()
for p,(t,proj,c0) in mons.items():
    s=stat(p)
    if s: own[t]+=(s[2]-c0)/HZ; n[t]+=1
print(f'window {el:.0f}s; monitors: {dict(n)}')
for t in own: print(f'own CPU {t}: {own[t]/el:.2f} cores total, {own[t]/el/n[t]*100:.1f}% each')
agg=collections.defaultdict(lambda:[0,0.0,0.0,0.0])
for e in kids.values():
    a=agg[(e[0],e[1])]; a[0]+=1; a[1]+=e[2]/HZ; a[2]+=e[4]-e[3]; a[3]=max(a[3],e[4]-e[3])
print(f'\nchildren total {sum(a[1] for a in agg.values())/el:.2f} cores, {len(kids)} launches')
print(f'{"cores":>6} {"runs":>5} {"cpu-s/run":>9} {"wall/run":>8} {"maxwall":>7}  command  root')
for k,a in sorted(agg.items(),key=lambda x:-x[1][1])[:40]:
    print(f'{a[1]/el:6.2f} {a[0]:5d} {a[1]/a[0]:9.2f} {a[2]/a[0]:8.1f} {a[3]:7.1f}  {k[0]}  {k[1]}')
by=collections.Counter()
for k,a in agg.items(): by[k[0]]+=a[1]
print('\nby command:'); [print(f'{v/el:6.2f}  {k}') for k,v in by.most_common(12)]
permon=collections.Counter()
for e in kids.values(): permon[e[6]]+=e[2]/HZ
v=sorted(permon.values()); print(f'\nper-monitor child cpu-s in window: n={len(v)} min {v[0]:.0f} median {v[len(v)//2]:.0f} max {v[-1]:.0f}')
```

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2437** id=2026-12-07T16:01:39Z.33cd3162b5bdd0dbb00b8343 from=t2437 from_verified=yes at=2026-12-07T16:01:39Z base=759817547fd887c411d075d863d4b3270311b48e base_branch=main dirty=yes host=omg16
>
> | Findings from t2437 for this task: (1) Maintenance measured apart from the tick: in the startup burst each client spent roughly 1 CPU-second per pass in maintenance helpers on an empty scratch project (results section "Maintenance, measured apart from the tick"). It was kept out of every steady-state figure and is not ranked by t2437. (2) Owner recommendation you asked for (results section "Who should own shared derived work"): for per-tick derived data the measurements favour the status server, whose cost did not move between 1 and 8 subscribers and which already publishes what three of the five per-tick forks ask for. For periodic maintenance the data does not decide it: the server exits 30 s after its last subscriber and does not run in fallback mode. (3) A live read-only sample taken for calibration found 77-78 minimonitors at 1.47-1.75 percent own CPU each, consistent with your 1.7 percent.
> | 
> | Source: aidocs/benchmarks/monitor_cpu/results_t2437.md (commit bff3a03ef). Figures are percent of one core on a synthetic workload (12 fake agents, shared mode, Python status server, one Linux host) and are upper bounds from remove-the-work switches. Advisory context from the t2437 investigation, not an instruction. New tasks from it: t2449 (stop per-tick tmux forks in a subscribed minimonitor), t2450 (coarser idle badge).

> **👁 note:read** id=2026-12-08T08:14:13Z.93396fd09585c6e516339755 by=t2443 at=2026-12-08T08:14:14Z mode=explicit ids=2026-12-07T16:01:39Z.33cd3162b5bdd0dbb00b8343

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-09T09:22:55Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-09T16:17:23Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:d14e681b79bc33b5

> **✅ gate:risk_evaluated** run=2026-12-09T16:17:23Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2443/risk_evaluated_2026-12-09T16:17:23Z-risk_evaluated-a1.log`
