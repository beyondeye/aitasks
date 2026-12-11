#!/usr/bin/env bash
# tests/test_minimonitor_fleet_live.sh — `ait minimonitor --despawn-all /
# --respawn-all` against a real tmux server and real shell process trees
# (t2489 + merged t2490).
#
# `tests/test_minimonitor_fleet.py` pins the decisions over a faked server and
# process table. This file answers what only real processes can: job groups as
# bash really sets them (job control on, `set +m`, a script host), a SIGTERMed
# foreground job handing the terminal back, tmux's own `#{P:}` loop order
# beside a floating pane, the guarded `if-shell` firing or refusing, and where
# `split-window -f` really puts the companion.
#
#   D1  sole foreground job -> pane_closed; the agent remains
#   D2  background job -> shell_kept:background; the job is stopped
#   D3  a second job -> shell_kept:other_jobs
#   D4  companion + hand-started only -> shell_kept:last_pane (dry-run agrees)
#   D5  two hand-started -> one pane_closed, one last_pane (both modes)
#   D6  the seam kills the sibling -> shell_kept:guard_refused
#   D7  SIGSTOPped monitor -> UNVERIFIED stop_unconfirmed, exit 1
#   D8  the seam starts `sleep 30 &` in the shell -> shell_kept:not_idle
#   D9  `set +m; sleep &` marked -> shell_kept:ambiguous_job (both modes)
#   D10 (tmux >= 3.8) tiled + floating + hand-started -> pane_closed; the seam
#       killing the floating sibling -> guard_refused
#   D11 a bound shadow running a hand-started minimonitor -> shell_kept:helper
#   R1  [fg codex | idle bash] -> companion at the right edge, full height
#   R2  stale-marked bash beside the agent -> right edge
#   R3  agent + 2 shells -> crowded, no pane
#   R4  background codex, R5 suspended codex -> no_agent
#   R6  idle bash only -> no_agent + IDLE_SHELL; R7 stale-marked bash -> no_agent
#   R8  idle bash + a companion -> no_agent (full + existing-only), pid kept
#   R9  the seam kills the shell-hosted codex before the spawn -> agent_gone
#   R10 the same before a restart -> no_agent, the companion is not respawned
#   R11 (tmux >= 3.8) a floating bash only -> no_agent
#   R12 stamps kept across respawn-pane into `bash --rcfile /dev/null -i`
#       -> no_agent
#   R13 `set +m; codex &` -> no_agent;  R14 `bash -c 'codex & wait'` -> no_agent
#   R15 the companion replaced by a shell before the fresh read -> target_changed,
#       the replacement untouched
#   R17 a plain restart: the guarded dispatch fires (new pid, token cleared)
#   R16 a shell added after selection, R16b one split in after the spawn lock's
#       window scan -> the companion still lands at the right edge, full height
#       (every fleet addition is -f)
#   R18 a dead companion (remain-on-exit, empty pid) -> restarted, alive again
#   R19 a lone agent -> the fleet's -f companion has the launch path's geometry
#
# Post-fix assertions only: the pre-fix control was run once against the
# pre-change module (see aiplans/archived/p2489_*.md), never committed here.
#
# Seams, all in the driver: the companion command is a sleeper (no minimonitor
# boots); the fake agent is `codex`, a symlink to `sleep`; a "hand-started
# minimonitor" is a foreground `sleep` carrying a live marker; the fleet's
# `_before_close_dispatch` / `_before_window_action` hooks; and the session's
# project. Everything else is real, through the gateway (AITASKS_TMUX_SOCKET).
#
# Run: bash tests/test_minimonitor_fleet_live.sh
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=lib/scratch_cwd.sh
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

command -v tmux >/dev/null 2>&1 || { echo "SKIP: tmux not available"; exit 0; }
[ -d /proc/self/task ] || { echo "SKIP: needs /proc"; exit 0; }

# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
PASS=0
FAIL=0
TOTAL=0

# shellcheck source=lib/tmux_isolation.sh
. "$PROJECT_DIR/tests/lib/tmux_isolation.sh"
require_isolated_tmux

FIX="$(mktemp -d "${TMPDIR:-/tmp}/ait_fleet_live_XXXXXX")"
FIX="$(cd "$FIX" && pwd -P)"
# shellcheck source=lib/run_tmpdir.sh
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"
run_tmpdir_init test_minimonitor_fleet_live "$FIX"
export TMUX_TMPDIR="$FIX"
SOCK_PREFIX="ait_t2489_$$"
cleanup() {
    local s
    for s in "$FIX"/tmux-*/"$SOCK_PREFIX"_*; do
        [ -S "$s" ] && tmux -S "$s" kill-server 2>/dev/null
    done
    rm -rf "$FIX"
}
trap cleanup EXIT

mkdir -p "$FIX/bin" "$FIX/proj"
ln -s "$(command -v sleep)" "$FIX/bin/codex"

PYTHON_BIN="$(source "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh" && require_ait_python)"
PYPATH="$PROJECT_DIR/.aitask-scripts:$PROJECT_DIR/.aitask-scripts/lib"

DRIVER="$FIX/driver.py"
cat > "$DRIVER" <<'PYEOF'
"""Build one scenario on a private server, run the fleet, print its lines.

argv: <socket> <scenario> <fixture dir>
Prints the fleet's own lines, then `EXIT:<status>` and scenario CHECK: lines.
"""
import contextlib
import io
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import agent_launch_utils as alu
import minimonitor_fleet as fleet

sock, scenario, fix = sys.argv[1:4]
PROJ = Path(fix, "proj")
COMPANION = ("sleep", "8888")
alu._COMPANION_ARGV = COMPANION
alu._COMPANION_START_COMMAND = " ".join(COMPANION)
alu.discover_aitasks_sessions = lambda: [
    SimpleNamespace(session="proj", project_root=str(PROJ))]
SHELL = ["bash", "--norc", "--noprofile", "-i"]
W, H = 200, 50


def t(*args, check=True):
    r = subprocess.run(["tmux", "-L", sock, *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        sys.exit(f"tmux {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout.strip()


def wait(pred, what, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        got = pred()
        if got:
            return got
        time.sleep(0.05)
    sys.exit(f"timeout waiting for {what}")


def children(pid):
    out = []
    for task in Path(f"/proc/{pid}/task").iterdir():
        out += [int(x) for x in (task / "children").read_text().split()]
    return out


def pane_pid(pane):
    return int(t("display-message", "-p", "-t", pane, "#{pane_pid}"))


def current(pane):
    return t("display-message", "-p", "-t", pane, "#{pane_current_command}")


def exists(pane):
    return t("display-message", "-p", "-t", pane, "#{pane_id}", check=False) == pane


def shell_pane(split_from=None, *, floating=False, argv=None):
    argv = argv or SHELL
    if split_from is None:
        t("-f", "/dev/null", "new-session", "-d", "-s", "proj", "-n", "agent-x",
          "-x", str(W), "-y", str(H), "-c", fix, *argv)
        pane = t("display-message", "-p", "-t", "proj:agent-x", "#{pane_id}")
    elif floating:
        pane = t("new-pane", "-d", "-P", "-F", "#{pane_id}", "-t", split_from, *argv)
    else:
        pane = t("split-window", "-h", "-d", "-P", "-F", "#{pane_id}",
                 "-t", split_from, *argv)
    if argv is SHELL:
        wait(lambda: current(pane) == "bash", f"{pane} shell")
        t("send-keys", "-t", pane, "PS1='$ '", "Enter")
    return pane


def check(name, value):
    print(f"CHECK:{name}={value}")


def type_in(pane, line):
    t("send-keys", "-t", pane, line, "Enter")


def run_job(pane, line, *, count=1):
    """Type a job line and wait until the shell has ``count`` children."""
    pid = pane_pid(pane)
    type_in(pane, line)
    return wait(lambda: (lambda c: c if len(c) >= count else None)(children(pid)),
                f"{pane} job")


def agent_fg(pane):
    """A shell-hosted foreground fake codex: rung 1 sees `codex`."""
    run_job(pane, "codex 600")
    wait(lambda: current(pane) == "codex", f"{pane} codex fg")
    return children(pane_pid(pane))[0]


def mark(pane, pid):
    t("set-option", "-p", "-t", pane, "@aitask_monitor_kind", f"minimonitor:{pid}")


def by_hand(pane, line="sleep 600", *, count=1):
    kids = run_job(pane, line, count=count)
    mon = kids[-1]
    mark(pane, mon)
    check("hb_id", pane)
    return mon


def companion(split_from, *, full=True):
    argv = ["split-window", "-h", "-d", "-P", "-F", "#{pane_id}", "-l", "40"]
    if full:
        argv.append("-f")
    return t(*argv, "-t", split_from, *COMPANION)


def stale(pane):
    p = subprocess.Popen(["true"])
    p.wait()
    mark(pane, p.pid)


def geometry(pane):
    left, top, w, h, ww, wh = t(
        "display-message", "-p", "-t", pane,
        "#{pane_left} #{pane_top} #{pane_width} #{pane_height} "
        "#{window_width} #{window_height}").split()
    return int(left) + int(w) == int(ww), int(top) == 0 and int(h) == int(wh)


def fleet_run(verb, *extra):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        status = fleet.main([verb, "--stagger", "0", "--wait", "0", *extra]
                            if verb == "--respawn-all" else [verb, *extra])
    print(out.getvalue(), end="")
    print(f"EXIT:{status}")


def new_panes():
    return t("list-panes", "-a", "-F", "#{pane_id}").split()


def kill_codex(pane, pid):
    os.kill(pid, signal.SIGKILL)
    wait(lambda: current(pane) == "bash" and not children(pane_pid(pane)),
         f"{pane} back at prompt")


s = scenario
if s == "D1":
    agent = shell_pane()
    agent_fg(agent)
    hb = shell_pane(agent)
    by_hand(hb)
    fleet_run("--despawn-all", "--dry-run")
    fleet_run("--despawn-all")
    check("hb_exists", int(exists(hb)))
    check("agent_exists", int(exists(agent)))
elif s == "D2":
    agent = shell_pane()
    agent_fg(agent)
    hb = shell_pane(agent)
    mon = by_hand(hb, "sleep 600 &")
    fleet_run("--despawn-all")
    check("hb_exists", int(exists(hb)))
    time.sleep(0.3)
    check("mon_alive", int(Path(f"/proc/{mon}").exists()))
elif s == "D3":
    agent = shell_pane()
    agent_fg(agent)
    hb = shell_pane(agent)
    run_job(hb, "sleep 700 &")
    by_hand(hb, "sleep 600", count=2)
    fleet_run("--despawn-all")
    check("hb_exists", int(exists(hb)))
elif s == "D4":
    hb = shell_pane()
    companion(hb)
    by_hand(hb)
    fleet_run("--despawn-all", "--dry-run")
    fleet_run("--despawn-all")
    check("hb_exists", int(exists(hb)))
elif s == "D5":
    a = shell_pane()
    b = shell_pane(a)
    by_hand(a)
    by_hand(b)
    fleet_run("--despawn-all", "--dry-run")
    fleet_run("--despawn-all")
    check("left", len(new_panes()))
elif s == "D6":
    agent = shell_pane()
    agent_fg(agent)
    sib = shell_pane(agent)
    hb = shell_pane(agent)
    by_hand(hb)
    fleet._before_close_dispatch = lambda pane: t("kill-pane", "-t", sib)
    fleet_run("--despawn-all")
    check("hb_exists", int(exists(hb)))
elif s == "D7":
    agent = shell_pane()
    agent_fg(agent)
    hb = shell_pane(agent)
    mon = by_hand(hb)
    os.kill(mon, signal.SIGSTOP)
    fleet_run("--despawn-all")
    check("hb_exists", int(exists(hb)))
    os.kill(mon, signal.SIGKILL)
elif s == "D8":
    agent = shell_pane()
    agent_fg(agent)
    hb = shell_pane(agent)
    by_hand(hb)

    def start_job(pane):
        run_job(pane, "sleep 30 &")
    fleet._before_close_dispatch = start_job
    fleet_run("--despawn-all")
    check("hb_exists", int(exists(hb)))
    check("job_alive", int(bool(children(pane_pid(hb)))))
elif s == "D9":
    agent = shell_pane()
    agent_fg(agent)
    hb = shell_pane(agent)
    type_in(hb, "set +m")
    by_hand(hb, "sleep 600 &")
    fleet_run("--despawn-all", "--dry-run")
    fleet_run("--despawn-all")
    check("hb_exists", int(exists(hb)))
elif s in ("D10", "D10g"):
    agent = shell_pane()
    agent_fg(agent)
    flo = shell_pane(agent, floating=True)
    hb = shell_pane(agent)
    by_hand(hb)
    listing = "/".join(t("list-panes", "-t", hb, "-F", "#{pane_id}").split()) + "/"
    loop = t("display-message", "-p", "-t", hb, fleet.LIVE_LOOP)
    check("orders_differ", int(listing != loop))
    if s == "D10g":
        fleet._before_close_dispatch = lambda pane: t("kill-pane", "-t", flo)
    fleet_run("--despawn-all")
    check("hb_exists", int(exists(hb)))
elif s == "D11":
    agent = shell_pane()
    agent_fg(agent)
    hb = shell_pane(agent)
    t("set-option", "-p", "-t", hb, "@aitask_shadow_target", agent)
    by_hand(hb)
    fleet_run("--despawn-all", "--dry-run")
    fleet_run("--despawn-all")
    check("hb_exists", int(exists(hb)))
elif s == "R15":
    agent = shell_pane()
    agent_fg(agent)
    comp = companion(agent)

    def replace(window):
        t("respawn-pane", "-k", "-t", comp, *SHELL)
        wait(lambda: current(comp) == "bash", "replacement shell")
    fleet._before_window_action = replace
    fleet_run("--respawn-all", "--existing-only")
    check("comp_id", comp)
    check("comp_cmd", current(comp))
    check("token_left", t("display-message", "-p", "-t", comp,
                          "#{@aitask_fleet_restart}") or "none")
elif s == "R17":
    agent = shell_pane()
    agent_fg(agent)
    comp = companion(agent)
    pid = pane_pid(comp)
    fleet_run("--respawn-all", "--existing-only")
    check("comp_id", comp)
    check("pid_changed", int(pane_pid(comp) != pid))
    check("token_left", t("display-message", "-p", "-t", comp,
                          "#{@aitask_fleet_restart}") or "none")
elif s in ("R16", "R16b"):
    agent = shell_pane()
    agent_fg(agent)

    def add_shell(*_):
        shell_pane(agent)
    if s == "R16":
        fleet._before_window_action = add_shell      # before maybe_spawn
    else:
        # Inside agent_check: AFTER the spawn lock's window scan, and a manual
        # split takes no spawn lock.
        real_check = fleet._agent_check

        def check_then_split(pane):
            add_shell()
            return real_check(pane)
        fleet._agent_check = check_then_split
    before = set(new_panes())
    fleet_run("--respawn-all")
    added = [x for x in new_panes() if x not in before]
    comp = [x for x in added
            if t("display-message", "-p", "-t", x, "#{pane_start_command}")
            == " ".join(COMPANION)]
    check("companions", len(comp))
    if comp:
        right, full = geometry(comp[0])
        check("right_edge", int(right))
        check("full_height", int(full))
elif s == "R18":
    agent = shell_pane()
    agent_fg(agent)
    comp = companion(agent)
    t("set-option", "-p", "-t", comp, "remain-on-exit", "on")
    os.kill(pane_pid(comp), signal.SIGKILL)
    wait(lambda: t("display-message", "-p", "-t", comp, "#{pane_dead}") == "1",
         f"{comp} dead")
    check("dead_pid", t("display-message", "-p", "-t", comp, "#{pane_pid}") or "empty")
    fleet_run("--respawn-all", "--existing-only", "--dry-run")
    fleet_run("--respawn-all", "--existing-only")
    check("comp_id", comp)
    check("dead_after", t("display-message", "-p", "-t", comp, "#{pane_dead}"))
    check("cmd_after", current(comp))
    check("token_left", t("display-message", "-p", "-t", comp,
                          "#{@aitask_fleet_restart}") or "none")
elif s == "R19":
    def lone_agent(name):
        if name == "agent-x":
            pane = shell_pane()
        else:
            t("new-window", "-d", "-t", "proj:", "-n", name, "-c", fix, *SHELL)
            pane = t("display-message", "-p", "-t", f"proj:{name}", "#{pane_id}")
            wait(lambda: current(pane) == "bash", f"{pane} shell")
        agent_fg(pane)
        return pane

    def comp_geometry(window):
        rows = t("list-panes", "-t", f"proj:{window}", "-F",
                 "#{pane_start_command} #{pane_left} #{pane_top} "
                 "#{pane_width} #{pane_height}").splitlines()
        return [r.split()[-4:] for r in rows if r.startswith(" ".join(COMPANION))]
    lone_agent("agent-x")
    fleet_run("--respawn-all")                       # the fleet: always -f
    agent_y = lone_agent("agent-y")
    idx = t("display-message", "-p", "-t", agent_y, "#{window_index}")
    alu.maybe_spawn_minimonitor("proj", "agent-y", window_index=idx,
                                project_root=Path(fix), agent_pane=agent_y,
                                full_height=False, detached=True)  # launch path
    fx, fy = comp_geometry("agent-x"), comp_geometry("agent-y")
    check("fleet_geometry", fx)
    check("launch_geometry", fy)
    check("same_geometry", int(len(fx) == 1 and fx == fy))
elif s == "R1":
    agent = shell_pane()
    agent_fg(agent)
    shell_pane(agent)
    before = set(new_panes())
    fleet_run("--respawn-all")
    added = [p for p in new_panes() if p not in before]
    check("added", len(added))
    if added:
        right, full = geometry(added[0])
        check("right_edge", int(right))
        check("full_height", int(full))
elif s == "R2":
    agent = shell_pane()
    agent_fg(agent)
    st = shell_pane(agent)
    stale(st)
    before = set(new_panes())
    fleet_run("--respawn-all")
    added = [p for p in new_panes() if p not in before]
    check("added", len(added))
    if added:
        check("right_edge", int(geometry(added[0])[0]))
elif s == "R3":
    agent = shell_pane()
    agent_fg(agent)
    shell_pane(agent)
    shell_pane(agent)
    before = set(new_panes())
    fleet_run("--respawn-all")
    check("added", len(set(new_panes()) - before))
elif s in ("R4", "R5", "R13", "R14"):
    if s == "R14":
        agent = shell_pane(argv=["bash", "-c", "codex 600 & wait"])
        wait(lambda: children(pane_pid(agent)), "script child")
    else:
        agent = shell_pane()
        if s == "R4":
            run_job(agent, "codex 600 &")
        elif s == "R13":
            type_in(agent, "set +m")
            run_job(agent, "codex 600 &")
        else:
            agent_fg(agent)
            t("send-keys", "-t", agent, "C-z")
            wait(lambda: current(agent) == "bash", "suspended to prompt")
    before = set(new_panes())
    fleet_run("--respawn-all")
    check("added", len(set(new_panes()) - before))
elif s in ("R6", "R7"):
    sh = shell_pane()
    if s == "R7":
        stale(sh)
    before = set(new_panes())
    fleet_run("--respawn-all", "--dry-run")
    fleet_run("--respawn-all")
    check("added", len(set(new_panes()) - before))
elif s == "R8":
    sh = shell_pane()
    comp = companion(sh)
    pid = pane_pid(comp)
    fleet_run("--respawn-all")
    fleet_run("--respawn-all", "--existing-only")
    check("pid_same", int(pane_pid(comp) == pid))
elif s in ("R9", "R10"):
    agent = shell_pane()
    codex = agent_fg(agent)
    comp = companion(agent) if s == "R10" else None
    pid = pane_pid(comp) if comp else 0
    fleet._before_window_action = lambda window: kill_codex(agent, codex)
    before = set(new_panes())
    fleet_run("--respawn-all")
    check("added", len(set(new_panes()) - before))
    if comp:
        check("pid_same", int(pane_pid(comp) == pid))
elif s == "R11":
    base = shell_pane()
    flo = shell_pane(base, floating=True)
    t("kill-pane", "-t", base)
    before = set(new_panes())
    fleet_run("--respawn-all")
    check("added", len(set(new_panes()) - before))
elif s == "R12":
    agent = shell_pane()
    t("set-option", "-p", "-t", agent, "@aitask_record", "7e77cc75")
    t("set-option", "-p", "-t", agent, "@aitask_agent_session", "6e2c")
    t("respawn-pane", "-k", "-t", agent, "bash", "--rcfile", "/dev/null", "-i")
    wait(lambda: current(agent) == "bash", "respawned shell")
    check("stamp_kept", int(t("display-message", "-p", "-t", agent,
                              "#{@aitask_record}") == "7e77cc75"))
    before = set(new_panes())
    fleet_run("--respawn-all")
    check("added", len(set(new_panes()) - before))
else:
    sys.exit(f"unknown scenario {s}")
t("kill-server", check=False)
PYEOF

run() {   # run <scenario> -> the driver's lines
    local sock="${SOCK_PREFIX}_${BASHPID}_$1"
    PATH="$FIX/bin:$PATH" AITASKS_TMUX_SOCKET="$sock" PYTHONPATH="$PYPATH" \
        "$PYTHON_BIN" "$DRIVER" "$sock" "$1" "$FIX" 2>>"$FIX/driver.err"
}
hb_of() { sed -n 's/^CHECK:hb_id=//p' <<<"$1" | head -n1; }
has() {   # has <label> <needle> <output>
    if grep -qxF -- "$2" <<<"$3"; then
        assert_eq "$1" "present" "present"
    else
        assert_eq "$1" "$2" "$(printf '%s' "$3" | tr '\n' ' ')"
    fi
}
has_re() {   # has_re <label> <ERE> <output>
    if grep -qE -- "$2" <<<"$3"; then
        assert_eq "$1" "present" "present"
    else
        assert_eq "$1" "$2" "$(printf '%s' "$3" | tr '\n' ' ')"
    fi
}

TMUX_38=0
probe="${SOCK_PREFIX}_probe"
tmux -L "$probe" -f /dev/null new-session -d -s probe sleep 60
if tmux -L "$probe" new-pane -d -t probe: sleep 60 >/dev/null 2>&1; then
    TMUX_38=1
fi
tmux -L "$probe" kill-server 2>/dev/null

echo "=== D1: sole foreground job -> pane_closed ==="
out="$(run D1)"
hb="$(hb_of "$out")"
has "D1 dry" "WOULD_DESPAWN:$hb|proj:agent-x|close_pane" "$out"
has "D1 closed" "DESPAWNED:$hb|proj:agent-x|pane_closed" "$out"
has "D1 pane gone" "CHECK:hb_exists=0" "$out"
has "D1 agent stays" "CHECK:agent_exists=1" "$out"

echo "=== D2: background job -> kept ==="
out="$(run D2)"
hb="$(hb_of "$out")"
has "D2" "DESPAWNED:$hb|proj:agent-x|shell_kept:background" "$out"
has "D2 pane kept" "CHECK:hb_exists=1" "$out"
has "D2 job stopped" "CHECK:mon_alive=0" "$out"

echo "=== D3: a second job -> kept ==="
out="$(run D3)"
hb="$(hb_of "$out")"
has "D3" "DESPAWNED:$hb|proj:agent-x|shell_kept:other_jobs" "$out"
has "D3 pane kept" "CHECK:hb_exists=1" "$out"

echo "=== D4: companion + hand-started -> last_pane ==="
out="$(run D4)"
hb="$(hb_of "$out")"
has "D4 dry" "WOULD_DESPAWN:$hb|proj:agent-x|shell_kept:last_pane" "$out"
has "D4" "DESPAWNED:$hb|proj:agent-x|shell_kept:last_pane" "$out"
has "D4 pane kept" "CHECK:hb_exists=1" "$out"

echo "=== D5: two hand-started -> one closed, one last_pane ==="
out="$(run D5)"
hb="$(hb_of "$out")"
has_re "D5 dry close" '^WOULD_DESPAWN:%[01]\|proj:agent-x\|close_pane$' "$out"
has_re "D5 dry kept" '^WOULD_DESPAWN:%[01]\|proj:agent-x\|shell_kept:last_pane$' "$out"
has_re "D5 closed" '^DESPAWNED:%[01]\|proj:agent-x\|pane_closed$' "$out"
has_re "D5 kept" '^DESPAWNED:%[01]\|proj:agent-x\|shell_kept:last_pane$' "$out"
has "D5 one pane left" "CHECK:left=1" "$out"

echo "=== D6: the seam kills the sibling -> guard_refused ==="
out="$(run D6)"
hb="$(hb_of "$out")"
has "D6" "DESPAWNED:$hb|proj:agent-x|shell_kept:guard_refused" "$out"
has "D6 pane kept" "CHECK:hb_exists=1" "$out"

echo "=== D7: SIGSTOPped monitor -> stop_unconfirmed ==="
out="$(run D7)"
hb="$(hb_of "$out")"
has "D7" "UNVERIFIED:$hb|proj:agent-x|stop_unconfirmed" "$out"
has "D7 exit 1" "EXIT:1" "$out"
has "D7 pane kept" "CHECK:hb_exists=1" "$out"

echo "=== D8: a job started before the close -> not_idle ==="
out="$(run D8)"
hb="$(hb_of "$out")"
has "D8" "DESPAWNED:$hb|proj:agent-x|shell_kept:not_idle" "$out"
has "D8 pane kept" "CHECK:hb_exists=1" "$out"
has "D8 job kept" "CHECK:job_alive=1" "$out"

echo "=== D9: job control off -> ambiguous_job ==="
out="$(run D9)"
hb="$(hb_of "$out")"
has "D9 dry" "WOULD_DESPAWN:$hb|proj:agent-x|shell_kept:ambiguous_job" "$out"
has "D9" "DESPAWNED:$hb|proj:agent-x|shell_kept:ambiguous_job" "$out"
has "D9 pane kept" "CHECK:hb_exists=1" "$out"

if [ "$TMUX_38" = 1 ]; then
    echo "=== D10: tiled + floating window ==="
    out="$(run D10)"
    hb="$(hb_of "$out")"
    has "D10 orders differ" "CHECK:orders_differ=1" "$out"
    has "D10" "DESPAWNED:$hb|proj:agent-x|pane_closed" "$out"
    has "D10 pane gone" "CHECK:hb_exists=0" "$out"
    out="$(run D10g)"
    hb="$(hb_of "$out")"
    has "D10g" "DESPAWNED:$hb|proj:agent-x|shell_kept:guard_refused" "$out"
    has "D10g pane kept" "CHECK:hb_exists=1" "$out"
else
    echo "SKIP: D10 ($(tmux -V) has no floating panes)"
fi

echo "=== D11: a bound shadow running a hand-started minimonitor ==="
out="$(run D11)"
hb="$(hb_of "$out")"
has "D11 dry" "WOULD_DESPAWN:$hb|proj:agent-x|shell_kept:helper" "$out"
has "D11" "DESPAWNED:$hb|proj:agent-x|shell_kept:helper" "$out"
has "D11 pane kept" "CHECK:hb_exists=1" "$out"

echo "=== R15: the companion replaced before the fresh read ==="
out="$(run R15)"
comp="$(sed -n 's/^CHECK:comp_id=//p' <<<"$out")"
has "R15" "SKIPPED:$comp|proj:agent-x|target_changed" "$out"
has "R15 replacement untouched" "CHECK:comp_cmd=bash" "$out"
has "R15 no token left" "CHECK:token_left=none" "$out"

echo "=== R17: the guarded restart fires on a real server ==="
out="$(run R17)"
comp="$(sed -n 's/^CHECK:comp_id=//p' <<<"$out")"
# A sleeper never writes a marker, so the restart is UNVERIFIED by design.
has "R17 dispatched" "UNVERIFIED:$comp|proj:agent-x" "$out"
has "R17 new process" "CHECK:pid_changed=1" "$out"
has "R17 no token left" "CHECK:token_left=none" "$out"

for sc in R16 R16b; do
  if [[ "$sc" == R16 ]]; then
    echo "=== R16: a shell added after selection, before the spawn ==="
  else
    echo "=== R16b: a shell split in after the spawn lock's window scan ==="
  fi
  out="$(run "$sc")"
  has_re "$sc spawned" '^SPAWNED:%[0-9]+\|proj:agent-x$' "$out"
  has "$sc one companion" "CHECK:companions=1" "$out"
  has "$sc right edge" "CHECK:right_edge=1" "$out"
  has "$sc full height" "CHECK:full_height=1" "$out"
done

echo "=== R18: a dead companion (remain-on-exit) is restarted ==="
out="$(run R18)"
comp="$(sed -n 's/^CHECK:comp_id=//p' <<<"$out")"
has "R18 dead pid empty" "CHECK:dead_pid=empty" "$out"
has "R18 dry" "WOULD_RESTART:$comp|proj:agent-x" "$out"
has "R18 dispatched" "UNVERIFIED:$comp|proj:agent-x" "$out"
has "R18 alive again" "CHECK:dead_after=0" "$out"
has "R18 runs the companion" "CHECK:cmd_after=sleep" "$out"
has "R18 no token left" "CHECK:token_left=none" "$out"

echo "=== R19: lone agent -> the fleet's -f split equals the launch path's ==="
out="$(run R19)"
has "R19 same geometry" "CHECK:same_geometry=1" "$out"

echo "=== R1: [fg codex | idle bash] -> right edge, full height ==="
out="$(run R1)"
has_re "R1 spawned" '^SPAWNED:%[0-9]+\|proj:agent-x$' "$out"
has "R1 one pane" "CHECK:added=1" "$out"
has "R1 right edge" "CHECK:right_edge=1" "$out"
has "R1 full height" "CHECK:full_height=1" "$out"
has "R1 idle shell" "IDLE_SHELL:%1|proj:agent-x" "$out"

echo "=== R2: stale-marked shell beside the agent ==="
out="$(run R2)"
has "R2 one pane" "CHECK:added=1" "$out"
has "R2 right edge" "CHECK:right_edge=1" "$out"

echo "=== R3: crowded ==="
out="$(run R3)"
has "R3" "SKIPPED:%0|proj:agent-x|crowded" "$out"
has "R3 no pane" "CHECK:added=0" "$out"

for s in R4 R5 R13 R14; do
    echo "=== $s: no foreground agent ==="
    out="$(run "$s")"
    has "$s" "SKIPPED:%0|proj:agent-x|no_agent" "$out"
    has "$s no pane" "CHECK:added=0" "$out"
done

echo "=== R6 / R7: shell only ==="
out="$(run R6)"
has "R6" "SKIPPED:%0|proj:agent-x|no_agent" "$out"
has "R6 idle" "IDLE_SHELL:%0|proj:agent-x" "$out"
has "R6 no pane" "CHECK:added=0" "$out"
assert_eq "R6 dry-run agrees" "2" \
    "$(grep -c '^SKIPPED:%0|proj:agent-x|no_agent$' <<<"$out")"
out="$(run R7)"
has "R7" "SKIPPED:%0|proj:agent-x|no_agent" "$out"
has "R7 no pane" "CHECK:added=0" "$out"

echo "=== R8: orphan companion beside an idle shell ==="
out="$(run R8)"
assert_eq "R8 both runs no_agent" "2" \
    "$(grep -c '^SKIPPED:%1|proj:agent-x|no_agent$' <<<"$out")"
has "R8 companion untouched" "CHECK:pid_same=1" "$out"

echo "=== R9 / R10: the agent exits mid-fleet ==="
out="$(run R9)"
has "R9" "SKIPPED:%0|proj:agent-x|agent_gone" "$out"
has "R9 no pane" "CHECK:added=0" "$out"
out="$(run R10)"
has "R10" "SKIPPED:%1|proj:agent-x|no_agent" "$out"
has "R10 not respawned" "CHECK:pid_same=1" "$out"

if [ "$TMUX_38" = 1 ]; then
    echo "=== R11: floating shell only ==="
    out="$(run R11)"
    has "R11" "SKIPPED:%1|proj:agent-x|no_agent" "$out"
    has "R11 no pane" "CHECK:added=0" "$out"
else
    echo "SKIP: R11 ($(tmux -V) has no floating panes)"
fi

echo "=== R12: stamps kept across respawn-pane ==="
out="$(run R12)"
has "R12 stamp kept" "CHECK:stamp_kept=1" "$out"
has "R12" "SKIPPED:%0|proj:agent-x|no_agent" "$out"
has "R12 no pane" "CHECK:added=0" "$out"

if [ -s "$FIX/driver.err" ]; then
    echo "--- driver stderr ---"
    cat "$FIX/driver.err"
fi

echo
echo "Results: $PASS passed, $FAIL failed (of $TOTAL)"
[[ "$FAIL" -eq 0 ]]
