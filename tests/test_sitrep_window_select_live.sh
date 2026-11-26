#!/usr/bin/env bash
# tests/test_sitrep_window_select_live.sh — a sitrep open WITH selection moves
# the attached client, also from another session (t2338).
#
# `tests/test_sitrep_window_live.sh` drives every spawn with select_window=False.
# This file covers the selecting call the TUIs make (`ait sitrep open` without
# `--no-select`: the switcher's Sitrep row and `S`, the monitor's `S`), against a
# real tmux server with a real terminal client attached:
#
#   1  a cold spawn for session B, made from a pane in session A: the attached
#      terminal client ends in session B, on the returned agent pane; a control
#      client (`-C`, the shape a monitor keeps on its helper session since t2051)
#      attached to a third session is not moved
#   2  the client back in A, a second call: `focused`, the client in B on the
#      same pane, and no new window
#   3  a cold spawn from a pane in B, the client in B, the user moving to another
#      window while the companion spawns (and the companion warns): the client
#      stays where the user went — `new-window` already gave it the window, and
#      nothing pulls it back; a mutant that focuses unconditionally turns it red
#   4  the same launch, but the user switches the client to ANOTHER SESSION
#      during startup: it stays there (the jump is decided by the session read
#      before the window is created, not after); the same mutant turns it red
#   X  mutant control: the cold jump (`switch_client_to_pane`) a no-op -> the
#      client stays in A, so case 1's assertion can fail
#   5  two terminal clients: the initiator (in A) detaches during the companion
#      spawn, a second terminal sits in D: the second terminal is not moved —
#      the jump names the initiating client; a mutant that lets tmux pick the
#      client moves the second terminal instead
#   6  the initiator CLOSES during startup and a new terminal attaches to D,
#      usually on the same freed /dev/pts name: the replacement is not moved —
#      the jump checks name AND pid; a mutant without the pid check moves it.
#      Pty reuse is the kernel's choice: when the name is not reused the run
#      says so, and the reuse logic is pinned by the unit tests instead.
#   7  the launch read sent THROUGH a control client (the route a control-routed
#      `monitor.tmux_run` takes, t2051): with `-t <caller pane>` it names the
#      terminal client viewing that pane's session (7a); with nobody viewing it,
#      tmux falls back to the control client itself, which
#      `_sitrep_launch_client` refuses, so nothing is moved (7b)
#   8  the initiator is replaced IN THE GAP — after the last identity read,
#      just before the switch (t2349). The fix checks and switches in one tmux
#      dispatch, so the replacement is not moved; 8X, the t2338 two-call jump
#      (a `list-clients` check, then a separate switch), moves it
#   9  the guarded jump itself, `switch_client_to_pane`: a wrong pid moves
#      nothing (9a); the right one moves the client (9b); two terminals, the
#      dispatch in the caller's context and in another session's (9c — without
#      the `#{L:}` client loop tmux checks only the client it resolves for that
#      context, so the jump is skipped there, never wrong); a destination
#      killed or moved after the id read fails with the client where it was
#      (9d), while the pre-fix three-call switch leaves it in the destination
#      session (9dX, the control)
#
# AIT_LIVE_TMUX_BIN=<path> runs every tmux of the file with that binary (e.g.
# a tmux 3.3a, which has no `#{L:}`); the run prints the version and whether the
# client loop was found, and cases 9a/9c expect the matching outcome. A relative
# path is resolved against the directory the test was started from; a path
# that is not an executable fails the run (an explicit request is never
# silently skipped).
#
# The driver runs with TMUX / TMUX_PANE of a pane in session A, the way the
# switcher's worker runs inside its host TUI pane, so `switch-client`'s
# current-client resolution follows the real call path. Seams, as in the other
# live file: the agent and TUI commands are `tail -f /dev/null`, the companion
# is a sleeper whose argv carries `minimonitor`, and the companion cleanup hook
# is stubbed. Every tmux call goes to a private server (`require_isolated_tmux`
# + its own socket).
#
# Needs `script` (util-linux) for the terminal client; skips without it.
#
# Run: bash tests/test_sitrep_window_select_live.sh
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# AIT_LIVE_TMUX_BIN is resolved against the INVOKING directory, before the
# test moves into its scratch one (a relative `./tmux` means the caller's).
if [[ -n "${AIT_LIVE_TMUX_BIN:-}" && "$AIT_LIVE_TMUX_BIN" != /* ]]; then
    AIT_LIVE_TMUX_BIN="$PWD/$AIT_LIVE_TMUX_BIN"
fi
# shellcheck source=lib/scratch_cwd.sh
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

# The default tmux is required only when no override names one (the override
# is checked, and fails loudly, once the fixture exists).
if [[ -z "${AIT_LIVE_TMUX_BIN:-}" ]]; then
    command -v tmux >/dev/null 2>&1 || { echo "SKIP: tmux not available"; exit 0; }
fi
if ! script -qfc true /dev/null >/dev/null 2>&1; then
    echo "SKIP: util-linux script not available (needed for a terminal client)"
    exit 0
fi

# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
PASS=0
FAIL=0
TOTAL=0

# shellcheck source=lib/tmux_isolation.sh
. "$PROJECT_DIR/tests/lib/tmux_isolation.sh"
require_isolated_tmux

FIX="$(mktemp -d "${TMPDIR:-/tmp}/ait_sitrep_sel_XXXXXX")"
FIX="$(cd "$FIX" && pwd -P)"
export TMUX_TMPDIR="$FIX"
# AIT_LIVE_TMUX_BIN=<path>: run every tmux of this file — the server, the
# `script` terminal clients and the Python gateway — with that binary (e.g. a
# tmux 3.3a), through a `tmux` shim first on PATH. Set only AFTER
# require_isolated_tmux: its refusal probe must ask the user's server with the
# user's own tmux.
if [[ -n "${AIT_LIVE_TMUX_BIN:-}" ]]; then
    if [[ ! -f "$AIT_LIVE_TMUX_BIN" || ! -x "$AIT_LIVE_TMUX_BIN" ]]; then
        echo "FAIL: setup — AIT_LIVE_TMUX_BIN is not an executable file: $AIT_LIVE_TMUX_BIN"
        rm -rf "$FIX"
        exit 1
    fi
    mkdir -p "$FIX/bin"
    ln -s "$AIT_LIVE_TMUX_BIN" "$FIX/bin/tmux"
    export PATH="$FIX/bin:$PATH"
fi
SOCK="ait_sitrep_sel_$$"
export AITASKS_TMUX_SOCKET="$SOCK"
T() { tmux -L "$SOCK" "$@"; }
BG_PIDS=()
cleanup() {
    exec 9>&- 8>&- 2>/dev/null
    T kill-server 2>/dev/null
    local p _
    for p in "${BG_PIDS[@]}"; do kill "$p" 2>/dev/null; done
    for p in "${BG_PIDS[@]}"; do   # bounded: never hang the run on a client
        for _ in $(seq 1 40); do kill -0 "$p" 2>/dev/null || break; sleep 0.05; done
        kill -9 "$p" 2>/dev/null
    done
    rm -rf "$FIX"
}
trap cleanup EXIT

PYTHON_BIN="$(source "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh" && require_ait_python)"

export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
mkrepo() { mkdir -p "$1" && git -C "$1" init -q && git -C "$1" commit -q --allow-empty -m init; }
ROOT="$FIX/repo"
ROOT_MUTANT="$FIX/repo_mutant"      # the mutant control's own repository
ROOT_SAME="$FIX/repo_same"          # case 3
ROOT_SAME_MUTANT="$FIX/repo_same_mutant"
ROOT_SWITCH="$FIX/repo_switch"      # case 4
ROOT_SWITCH_MUTANT="$FIX/repo_switch_mutant"
ROOT_DETACH="$FIX/repo_detach"      # case 5
ROOT_DETACH_MUTANT="$FIX/repo_detach_mutant"
ROOT_REUSE="$FIX/repo_reuse"        # case 6
ROOT_REUSE_MUTANT="$FIX/repo_reuse_mutant"
ROOT_GAP="$FIX/repo_gap"            # case 8
ROOT_GAP_MUTANT="$FIX/repo_gap_mutant"
mkrepo "$ROOT_GAP"
mkrepo "$ROOT_GAP_MUTANT"
mkrepo "$ROOT_REUSE"
mkrepo "$ROOT_REUSE_MUTANT"
mkrepo "$ROOT_DETACH"
mkrepo "$ROOT_DETACH_MUTANT"
mkrepo "$ROOT_SWITCH"
mkrepo "$ROOT_SWITCH_MUTANT"
mkrepo "$ROOT"
mkrepo "$ROOT_MUTANT"
mkrepo "$ROOT_SAME"
mkrepo "$ROOT_SAME_MUTANT"

DRIVER="$FIX/driver.py"
cat > "$DRIVER" <<'PYEOF'
"""spawn_sitrep WITH selection: prints status|pane|window|detail|tui."""
import os
import sys
from pathlib import Path

import agent_launch_utils as alu
from monitor import monitor_core as mc
from tmux_exec import TmuxClient

STANDIN = (sys.executable, "-c", "import time; time.sleep(3600)", "minimonitor")
alu._COMPANION_ARGV = STANDIN
alu._COMPANION_START_COMMAND = " ".join(STANDIN)
alu.attach_companion_cleanup_hook = lambda agent, companion: "installed"
mc.attach_companion_cleanup_hook = lambda agent, companion: "installed"
mc.resolve_dry_run_command = lambda *a, **k: "tail -f /dev/null"
mc.sitrep_tui_command = lambda root: "tail -f /dev/null"
if os.environ.get("AIT_LIVE_MUTANT_NO_FIRST_FOCUS") == "1":
    # The cold jump (the first one a spawn makes) reports a move it never made.
    _real_jump = mc.switch_client_to_pane
    _calls = []

    def _first_is_a_noop(pane, **kw):
        _calls.append(pane)
        return "moved" if len(_calls) == 1 else _real_jump(pane, **kw)
    mc.switch_client_to_pane = _first_is_a_noop
if os.environ.get("AIT_LIVE_MUTANT_ALWAYS_FOCUS") == "1":
    # The pre-gate behaviour: focus as if the client were always elsewhere.
    _real_client = mc._sitrep_launch_client

    def _always_elsewhere(monitor, caller_pane):
        found = _real_client(monitor, caller_pane)
        return found._replace(session="__elsewhere__") if found else None
    mc._sitrep_launch_client = _always_elsewhere
if os.environ.get("AIT_LIVE_MUTANT_NO_PID_CHECK") == "1":
    # The name-only identity: any client holding the name counts (both stages
    # build their condition from this one function).
    alu._client_identity_condition = (
        lambda name, pid: f"#{{==:#{{client_name}},{name}}}")
if os.environ.get("AIT_LIVE_MUTANT_IMPLICIT_CLIENT") == "1":
    # The jump before the client was named: tmux picks the client itself, and
    # nothing checks the initiator.
    mc.switch_client_to_pane = (
        lambda pane, **kw: "moved" if mc.switch_to_pane_anywhere(pane) else "failed")
if os.environ.get("AIT_LIVE_MUTANT_TWO_CALL") == "1":
    # The t2338 jump, verbatim in behaviour: a `list-clients` name+pid check,
    # then the named switch as a SEPARATE call. The gap seam sits between them.
    def _two_call(pane, *, client, client_pid):
        rc, out = TmuxClient().run(["list-clients", "-F", "#{client_name}\t#{client_pid}"])
        if rc != 0 or f"{client}\t{client_pid}" not in out.splitlines():
            return "absent"
        _in_gap()
        return "moved" if mc.switch_to_pane_anywhere(pane, client=client) else "failed"
    mc.switch_client_to_pane = _two_call
_navigate_to = os.environ.get("AIT_LIVE_NAVIGATE_TO", "")
_switch_client = os.environ.get("AIT_LIVE_SWITCH_CLIENT", "")   # "<tty>|<session>"
_detach_client = os.environ.get("AIT_LIVE_DETACH_CLIENT", "")   # "<tty>"
# "<tty>|<session>|<stdin fifo>|<out file>": close that terminal, then attach a
# new one to <session>; its tty and the script pid go to <out file>.
_replace_client = os.environ.get("AIT_LIVE_REPLACE_CLIENT", "")
# The same replacement, at the last moment after the last identity read and
# before the switch (t2349): immediately before the one guarded dispatch in the
# fix, between the check and the switch under AIT_LIVE_MUTANT_TWO_CALL.
_replace_in_gap = os.environ.get("AIT_LIVE_REPLACE_IN_GAP", "")


def _in_gap():
    if _replace_in_gap:
        _replace(_replace_in_gap)


def _replace(spec):
    import subprocess
    import time
    tty, target, fifo, out_file = spec.split("|", 3)
    TmuxClient().run(["detach-client", "-t", tty])
    for _ in range(100):                      # the pty is freed with its node
        if not os.path.exists(tty):
            break
        time.sleep(0.03)
    sock = os.environ["AITASKS_TMUX_SOCKET"]
    _, before = TmuxClient().run(["list-clients", "-F", "#{client_tty}"])
    proc = subprocess.Popen(
        ["script", "-qfc", f"tmux -L {sock} attach -t ={target}", "/dev/null"],
        stdin=open(fifo), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env={**os.environ, "TERM": "xterm-256color"}, start_new_session=True)
    new = ""
    for _ in range(100):
        _, now = TmuxClient().run(["list-clients", "-F", "#{client_tty}"])
        added = sorted(set(now.split()) - set(before.split()))
        if added:
            new = added[0]
            break
        time.sleep(0.05)
    with open(out_file, "w", encoding="utf-8") as fh:
        fh.write(f"{new}|{proc.pid}\n")


if _replace_in_gap and os.environ.get("AIT_LIVE_MUTANT_TWO_CALL") != "1":
    _real_guarded = mc.switch_client_to_pane

    def _gap_then_jump(pane, **kw):
        _in_gap()
        return _real_guarded(pane, **kw)
    mc.switch_client_to_pane = _gap_then_jump

if _navigate_to or _switch_client or _detach_client or _replace_client:
    # The user moves on while the companion spawns — to another window, or
    # the client to another session — and the companion spawn warns.
    _real_companion = mc.maybe_spawn_minimonitor

    def _companion_then_move(*a, **k):
        _real_companion(*a, **k)
        if _navigate_to:
            TmuxClient().run(["select-window", "-t", _navigate_to])
        if _switch_client:
            tty, target = _switch_client.split("|", 1)
            TmuxClient().run(["switch-client", "-c", tty, "-t", f"={target}"])
        if _detach_client:
            TmuxClient().run(["detach-client", "-t", _detach_client])
        if _replace_client:
            _replace(_replace_client)
        return None
    mc.maybe_spawn_minimonitor = _companion_then_move


class Gateway:
    def __init__(self):
        self.client = TmuxClient()

    def tmux_run(self, args, timeout=5.0):
        return self.client.run(args, timeout=timeout)


# The caller pane, named the way `sitrep_open` names it (TMUX_PANE).
res = mc.spawn_sitrep(Gateway(), target_root=Path(sys.argv[1]), session=sys.argv[2],
                      select_window=True,
                      caller_pane=os.environ.get("TMUX_PANE") or None)
print(f"{res.status}|{res.pane or ''}|{res.window}|{res.detail}|{res.tui or ''}")
PYEOF

JUMP="$FIX/jump.py"
cat > "$JUMP" <<'PYEOF'
"""switch_client_to_pane against the real server: prints its result (t2349).

AIT_LIVE_AFTER_IDS=kill|break kills the destination pane, or moves it to a
window of its own, right after the destination's ids were read — the window
between the lookup and the dispatch. AIT_LIVE_JUMP_MODE=pre_fix runs the
pre-fix three-call switch (`switch_to_pane_anywhere(client=)`) through the
same seam instead: the control that proves the seam can bite.
"""
import os
import sys

import agent_launch_utils as alu
from tmux_exec import TmuxClient

pane, name, pid = sys.argv[1:4]
pre_fix = os.environ.get("AIT_LIVE_JUMP_MODE") == "pre_fix"
after = os.environ.get("AIT_LIVE_AFTER_IDS", "")
if after:
    _real_run = alu._TMUX.run
    # The id read is the helper's first display-message; the three-call
    # switch reads the session name and then the window index.
    _reads_before_dispatch = 2 if pre_fix else 1
    _reads = []

    def _run(args, *a, **k):
        result = _real_run(args, *a, **k)
        if args and args[0] == "display-message":
            _reads.append(args)
            if len(_reads) == _reads_before_dispatch:
                verb = (["kill-pane", "-t", pane] if after == "kill"
                        else ["break-pane", "-d", "-s", pane])
                TmuxClient().run(verb)
        return result
    alu._TMUX.run = _run
if pre_fix:
    print("moved" if alu.switch_to_pane_anywhere(pane, client=name) else "failed")
else:
    print(alu.switch_client_to_pane(pane, client=name, client_pid=pid))
PYEOF

PYPATH="$PROJECT_DIR/.aitask-scripts:$PROJECT_DIR/.aitask-scripts/lib"
field() { local IFS='|'; local -a f; read -ra f <<<"$1"; printf '%s' "${f[$2]:-}"; }

# --- server: A (the caller's session), B (the target), C (the control client's)
T -f /dev/null new-session -d -s sel_a -x 160 -y 48 -n base -c "$ROOT" "tail -f /dev/null"
T new-session -d -s sel_b -x 160 -y 48 -n base -c "$ROOT" "tail -f /dev/null"
T new-session -d -s sel_c -x 160 -y 48 -n base -c "$ROOT" "tail -f /dev/null"
T new-session -d -s sel_d -x 160 -y 48 -n base -c "$ROOT" "tail -f /dev/null"
CALLER_PANE="$(T display-message -p -t '=sel_a:base' '#{pane_id}')"
SOCKET_PATH="$(T display-message -p '#{socket_path}')"
SERVER_PID="$(T display-message -p '#{pid}')"
SESSION_A_ID="$(T display-message -p -t '=sel_a' '#{session_id}')"
CALLER_TMUX="$SOCKET_PATH,$SERVER_PID,${SESSION_A_ID#\$}"
B_PANE="$(T display-message -p -t '=sel_b:base' '#{pane_id}')"
B_WINDOW="$(T display-message -p -t '=sel_b:base' '#{window_id}')"
SESSION_B_ID="$(T display-message -p -t '=sel_b' '#{session_id}')"
B_TMUX="$SOCKET_PATH,$SERVER_PID,${SESSION_B_ID#\$}"
D_PANE="$(T display-message -p -t '=sel_d:base' '#{pane_id}')"
SESSION_D_ID="$(T display-message -p -t '=sel_d' '#{session_id}')"
D_TMUX="$SOCKET_PATH,$SERVER_PID,${SESSION_D_ID#\$}"

# A real terminal client in A, and a control client in C. Each client's stdin
# is a FIFO this shell holds open on fd 9 (closed by cleanup), so neither sees
# EOF while the test runs and nothing outlives it.
mkfifo "$FIX/clients.in"
TERM=xterm-256color script -qfc "tmux -L $SOCK attach -t =sel_a" /dev/null \
    >/dev/null 2>&1 <"$FIX/clients.in" &
BG_PIDS+=($!)
exec 9>"$FIX/clients.in"
mkfifo "$FIX/control.in"
tmux -L "$SOCK" -C attach -t =sel_c >/dev/null 2>&1 <"$FIX/control.in" &
BG_PIDS+=($!)
exec 8>"$FIX/control.in"

tty_session() {   # tty_session <tty> -> that terminal client's session
    T list-clients -F '#{client_tty}|#{client_session}' 2>/dev/null \
        | awk -F'|' -v t="$1" '$1 == t {print $2; exit}'
}
attach_terminal() {   # attach_terminal <session>: sets NEW_TTY to the new client's tty
    local before
    before="$(T list-clients -F '#{client_tty}' 2>/dev/null | sort)"
    TERM=xterm-256color script -qfc "tmux -L $SOCK attach -t =$1" /dev/null \
        >/dev/null 2>&1 <"$FIX/clients.in" &
    BG_PIDS+=($!)
    NEW_TTY=""
    for _ in $(seq 1 100); do
        NEW_TTY="$(comm -13 <(printf '%s\n' "$before") \
            <(T list-clients -F '#{client_tty}' 2>/dev/null | sort) | head -n1)"
        [[ -n "$NEW_TTY" ]] && return 0
        sleep 0.05
    done
    return 1
}
client_row() {   # client_row <control 0|1> -> "<tty>|<session>"
    T list-clients -F '#{client_control_mode}|#{client_tty}|#{client_session}' 2>/dev/null \
        | awk -F'|' -v c="$1" '$1 == c {print $2 "|" $3; exit}'
}
for _ in $(seq 1 100); do
    [[ -n "$(client_row 0)" && -n "$(client_row 1)" ]] && break
    sleep 0.05
done
TTY="$(field "$(client_row 0)" 0)"
if [[ -z "$TTY" || -z "$(client_row 1)" ]]; then
    echo "FAIL: setup — clients did not attach: $(T list-clients 2>&1)"
    exit 1
fi
echo "SETUP:ok (terminal client $TTY in sel_a, control client in sel_c)"
# The client loop `#{L:}` (tmux >= 3.4) — measured, never read off `tmux -V`.
# Clients are attached here, so a tmux that has it expands this non-empty.
HAS_CLIENT_LOOP=0
[[ -n "$(T display-message -p '#{L:x}')" ]] && HAS_CLIENT_LOOP=1
echo "NOTE: $(tmux -V), client loop: $HAS_CLIENT_LOOP"

spawn() {   # spawn <root> [env...] -> "<status>|<pane>|<window>|<detail>|<tui>"
    # The caller is a pane in A unless CALLER_IN_B=1 is among the env words.
    local root="$1"; shift
    local tmux_env="$CALLER_TMUX" pane="$CALLER_PANE" w
    for w in "$@"; do
        [[ "$w" == CALLER_IN_B=1 ]] && { tmux_env="$B_TMUX"; pane="$B_PANE"; }
    done
    env "$@" TMUX="$tmux_env" TMUX_PANE="$pane" PYTHONPATH="$PYPATH" \
        "$PYTHON_BIN" "$DRIVER" "$root" sel_b 2>>"$FIX/spawn.err"
}
client_session() { tty_session "$TTY"; }
client_pane() { T display-message -p -c "$TTY" '#{pane_id}' 2>/dev/null; }
client_window() { T display-message -p -c "$TTY" '#{window_id}' 2>/dev/null; }
windows_in_b() { T list-windows -t '=sel_b' -F '#{window_id}' | wc -l | tr -d ' '; }

# --- 1: cold spawn for B, from a pane in A -------------------------------------
out="$(spawn "$ROOT")"
agent="$(field "$out" 1)"
assert_eq "1: cold spawn status" "spawned" "$(field "$out" 0)"
assert_eq "1: no warning" "" "$(field "$out" 3)"
assert_eq "1: terminal client moved to the target session" "sel_b" "$(client_session)"
assert_eq "1: terminal client on the agent pane" "$agent" "$(client_pane)"
assert_eq "1: control client not moved" "sel_c" "$(field "$(client_row 1)" 1)"
wins_after_cold="$(windows_in_b)"

# --- 2: back in A, a second call focuses the same pane ------------------------
T switch-client -c "$TTY" -t '=sel_a'
assert_eq "2: setup — client back in A" "sel_a" "$(client_session)"
out="$(spawn "$ROOT")"
assert_eq "2: repeat status" "focused" "$(field "$out" 0)"
assert_eq "2: same agent pane" "$agent" "$(field "$out" 1)"
assert_eq "2: terminal client in the target session" "sel_b" "$(client_session)"
assert_eq "2: terminal client on the agent pane" "$agent" "$(client_pane)"
assert_eq "2: no new window" "$wins_after_cold" "$(windows_in_b)"

# --- 3: same-session caller who moved on during the companion spawn ------------
assert_eq "3: setup — client in B" "sel_b" "$(client_session)"
out="$(spawn "$ROOT_SAME" CALLER_IN_B=1 AIT_LIVE_NAVIGATE_TO="$B_WINDOW")"
assert_eq "3: cold spawn status" "spawned" "$(field "$out" 0)"
assert_contains "3: the companion warned" "companion_not_spawned" "$(field "$out" 3)"
assert_eq "3: the client stays in B" "sel_b" "$(client_session)"
assert_eq "3: the client stays on the window the user chose" "$B_WINDOW" "$(client_window)"
out="$(spawn "$ROOT_SAME_MUTANT" CALLER_IN_B=1 AIT_LIVE_NAVIGATE_TO="$B_WINDOW" \
    AIT_LIVE_MUTANT_ALWAYS_FOCUS=1)"
assert_eq "3X: an unconditional focus pulls the client back (control)" \
    "$(field "$out" 1)" "$(client_pane)"

# --- 4: same-session caller who switched SESSIONS during the companion spawn ---
T switch-client -c "$TTY" -t '=sel_b'
assert_eq "4: setup — client in B" "sel_b" "$(client_session)"
out="$(spawn "$ROOT_SWITCH" CALLER_IN_B=1 AIT_LIVE_SWITCH_CLIENT="$TTY|sel_a")"
assert_eq "4: cold spawn status" "spawned" "$(field "$out" 0)"
assert_eq "4: the client stays in the session the user chose" "sel_a" "$(client_session)"
T switch-client -c "$TTY" -t '=sel_b'
out="$(spawn "$ROOT_SWITCH_MUTANT" CALLER_IN_B=1 AIT_LIVE_SWITCH_CLIENT="$TTY|sel_a" \
    AIT_LIVE_MUTANT_ALWAYS_FOCUS=1)"
assert_eq "4X: a jump decided after startup pulls the client back (control)" \
    "sel_b" "$(client_session)"

# --- X: mutant control — the cold-spawn assertion can fail --------------------
T switch-client -c "$TTY" -t '=sel_a'
out="$(spawn "$ROOT_MUTANT" AIT_LIVE_MUTANT_NO_FIRST_FOCUS=1)"
assert_eq "X: mutant cold spawn status" "spawned" "$(field "$out" 0)"
assert_eq "X: without the focus the client stays in A (control)" "sel_a" "$(client_session)"

# --- 7: the launch read through a control client --------------------------------
# (Before 5/6, while the initiating terminal client still views A; nobody views
# B at this point.) Control-mode command syntax: single-quoted arguments. The
# first %begin/%end block answers the attach itself and is empty, so take the
# first non-empty line of any block.
T switch-client -c "$TTY" -t '=sel_a'
ctl_fmt="$(printf '#{client_name}\t#{client_pid}\t#{client_control_mode}\t#{client_session}')"
via_control() {   # via_control <pane> -> the launch read sent through a control client
    printf "display-message -p -t '%s' '%s'\n" "$1" "$ctl_fmt" \
        | timeout 10 tmux -L "$SOCK" -C attach -t =sel_c 2>/dev/null \
        | awk '/^%begin/ {g=1; next} /^%end/ {g=0; next} g && NF {print; exit}'
}
launch_client_of() {   # launch_client_of <canned answer> -> parsed | None
    CTL_OUT="$1" PYTHONPATH="$PYPATH" "$PYTHON_BIN" - <<'PYEOF'
import os
from monitor import monitor_core as mc

class Canned:
    def tmux_run(self, args, timeout=5.0):
        return 0, os.environ["CTL_OUT"] + "\n"

found = mc._sitrep_launch_client(Canned(), "%0")
print(f"parsed:{found.name}" if found else "None")
PYEOF
}
viewed="$(via_control "$CALLER_PANE")"
assert_eq "7a: via a control client, -t <pane in A> names A's terminal client" \
    "$TTY|0|sel_a" "$(printf '%s' "$viewed" | awk -F'\t' '{print $1 "|" $3 "|" $4; exit}')"
assert_eq "7a: ... and it is accepted" "parsed:$TTY" "$(launch_client_of "$viewed")"
unviewed="$(via_control "$B_PANE")"
assert_eq "7b: with nobody viewing B, the read falls back to the control client" "1" \
    "$(printf '%s' "$unviewed" | awk -F'\t' '{print $3; exit}')"
assert_eq "7b: ... and it is refused (moves nothing)" "None" "$(launch_client_of "$unviewed")"
as_terminal="$(printf '%s' "$unviewed" | awk -F'\t' -v OFS='\t' '{$3 = "0"; print; exit}')"
assert_contains "7b: control — the same answer as a terminal client parses" "parsed:" \
    "$(launch_client_of "$as_terminal")"

# --- 9: the guarded jump itself, against the real server (t2349) --------------
# The destination is the second pane of a window in E, so a pane killed after
# the id read leaves its session and window alive.
T new-session -d -s sel_e -x 160 -y 48 -n base -c "$ROOT" "tail -f /dev/null"
dest_pane() { T split-window -d -P -F '#{pane_id}' -t '=sel_e:base' "tail -f /dev/null"; }
jump() {   # jump <pane> <client> <pid> [env...] -> result; the caller's context by default
    local pane="$1" name="$2" pid="$3"; shift 3
    env TMUX="$CALLER_TMUX" TMUX_PANE="$CALLER_PANE" "$@" PYTHONPATH="$PYPATH" \
        "$PYTHON_BIN" "$JUMP" "$pane" "$name" "$pid" 2>>"$FIX/spawn.err"
}
tty_pid() {
    T list-clients -F '#{client_tty}|#{client_pid}' | awk -F'|' -v t="$1" '$1 == t {print $2; exit}'
}
if [[ "$HAS_CLIENT_LOOP" == 1 ]]; then NOT_HIS="absent"; else NOT_HIS="skipped"; fi
T switch-client -c "$TTY" -t '=sel_a'
TTY_PID="$(tty_pid "$TTY")"
d="$(dest_pane)"
assert_eq "9a: right name, wrong pid -> $NOT_HIS" "$NOT_HIS" "$(jump "$d" "$TTY" 1)"
assert_eq "9a: ... and the client is not moved" "sel_a" "$(client_session)"
assert_eq "9b: right name and pid -> moved" "moved" "$(jump "$d" "$TTY" "$TTY_PID")"
assert_eq "9b: ... the client is in E" "sel_e" "$(client_session)"
assert_eq "9b: ... on the destination pane" "$d" "$(client_pane)"
T switch-client -c "$TTY" -t '=sel_a'

attach_terminal sel_d || { echo "FAIL: setup — 9c second terminal did not attach"; exit 1; }
SECOND="$NEW_TTY"
d="$(dest_pane)"
assert_eq "9c-i: two terminals, the caller's context -> moved" "moved" \
    "$(jump "$d" "$TTY" "$TTY_PID")"
assert_eq "9c-i: ... the initiator moved" "sel_e" "$(client_session)"
assert_eq "9c-i: ... the second terminal did not" "sel_d" "$(tty_session "$SECOND")"
T switch-client -c "$TTY" -t '=sel_a'
resolved_in_d="$(TMUX="$D_TMUX" TMUX_PANE="$D_PANE" tmux -L "$SOCK" \
    if-shell -F -t "$d" 1 "display-message -p '#{client_name}'")"
if [[ "$resolved_in_d" != "$SECOND" ]]; then
    echo "FAIL: setup — 9c-ii: D's context resolves '$resolved_in_d', not the second terminal $SECOND"
    exit 1
fi
if [[ "$HAS_CLIENT_LOOP" == 1 ]]; then
    assert_eq "9c-ii: D's context, client loop -> moved anyway" "moved" \
        "$(jump "$d" "$TTY" "$TTY_PID" TMUX="$D_TMUX" TMUX_PANE="$D_PANE")"
    assert_eq "9c-ii: ... the initiator moved" "sel_e" "$(client_session)"
else
    assert_eq "9c-ii: D's context, no client loop -> skipped" "skipped" \
        "$(jump "$d" "$TTY" "$TTY_PID" TMUX="$D_TMUX" TMUX_PANE="$D_PANE")"
    assert_eq "9c-ii: ... the initiator is not moved" "sel_a" "$(client_session)"
fi
assert_eq "9c-ii: ... the second terminal never moves" "sel_d" "$(tty_session "$SECOND")"
T switch-client -c "$TTY" -t '=sel_a'
jump "$d" "$TTY" 1 >/dev/null
jump "$d" "$TTY" 1 TMUX="$D_TMUX" TMUX_PANE="$D_PANE" >/dev/null
assert_eq "9c: a wrong pid in either context moves the initiator in neither" \
    "sel_a" "$(client_session)"
assert_eq "9c: ... nor the second terminal" "sel_d" "$(tty_session "$SECOND")"
T detach-client -t "$SECOND"

d="$(dest_pane)"
assert_eq "9d: the destination killed after the id read -> failed" "failed" \
    "$(jump "$d" "$TTY" "$TTY_PID" AIT_LIVE_AFTER_IDS=kill)"
assert_eq "9d: ... and the client is where it was" "sel_a" "$(client_session)"
d="$(dest_pane)"
assert_eq "9d: the destination moved to its own window after the id read -> failed" \
    "failed" "$(jump "$d" "$TTY" "$TTY_PID" AIT_LIVE_AFTER_IDS=break)"
assert_eq "9d: ... and the client is where it was" "sel_a" "$(client_session)"
d="$(dest_pane)"
assert_eq "9dX: the pre-fix three-call switch through the same seam fails too" "failed" \
    "$(jump "$d" "$TTY" "$TTY_PID" AIT_LIVE_AFTER_IDS=kill AIT_LIVE_JUMP_MODE=pre_fix)"
assert_eq "9dX: ... but leaves the client in the destination session (control)" \
    "sel_e" "$(client_session)"
T switch-client -c "$TTY" -t '=sel_a'

# --- 5: the initiator detaches; a second terminal must not be moved -----------
# (Last: it detaches the initiating clients.)
attach_terminal sel_d || { echo "FAIL: setup — second terminal did not attach"; exit 1; }
OTHER_TTY="$NEW_TTY"
T switch-client -c "$TTY" -t '=sel_a'
assert_eq "5: setup — initiator in A" "sel_a" "$(tty_session "$TTY")"
assert_eq "5: setup — second terminal in D" "sel_d" "$(tty_session "$OTHER_TTY")"
out="$(spawn "$ROOT_DETACH" AIT_LIVE_DETACH_CLIENT="$TTY")"
assert_eq "5: cold spawn status" "spawned" "$(field "$out" 0)"
assert_eq "5: the initiator is gone" "" "$(tty_session "$TTY")"
assert_eq "5: the second terminal is not moved" "sel_d" "$(tty_session "$OTHER_TTY")"
attach_terminal sel_a || { echo "FAIL: setup — replacement initiator did not attach"; exit 1; }
INIT2="$NEW_TTY"
out="$(spawn "$ROOT_DETACH_MUTANT" AIT_LIVE_DETACH_CLIENT="$INIT2" \
    AIT_LIVE_MUTANT_IMPLICIT_CLIENT=1)"
assert_eq "5X: an implicit client moves the second terminal (control)" \
    "sel_b" "$(tty_session "$OTHER_TTY")"

# --- 6: the initiator closes; a replacement may get its pty name ---------------
reuse_case() {   # reuse_case <root> <label> <seam env> [env...] -> sets REPL_TTY, REUSED
    local root="$1" label="$2" seam="$3"; shift 3
    attach_terminal sel_a || { echo "FAIL: setup — $label initiator did not attach"; exit 1; }
    local init="$NEW_TTY" out_file="$FIX/replace_$label.out"
    out="$(spawn "$root" "$seam=$init|sel_d|$FIX/clients.in|$out_file" "$@")"
    assert_eq "$label: cold spawn status" "spawned" "$(field "$out" 0)"
    local repl
    repl="$(cat "$out_file" 2>/dev/null)"
    REPL_TTY="$(field "$repl" 0)"
    [[ -n "$(field "$repl" 1)" ]] && BG_PIDS+=("$(field "$repl" 1)")
    REUSED=0
    [[ -n "$REPL_TTY" && "$REPL_TTY" == "$init" ]] && REUSED=1
    if [[ -z "$REPL_TTY" ]]; then
        echo "FAIL: setup — $label replacement terminal did not attach"; exit 1
    fi
    echo "NOTE: $label: initiator $init, replacement $REPL_TTY (pty reused: $REUSED)"
}
reuse_case "$ROOT_REUSE" 6 AIT_LIVE_REPLACE_CLIENT
assert_eq "6: the replacement terminal is not moved" "sel_d" "$(tty_session "$REPL_TTY")"
reuse_case "$ROOT_REUSE_MUTANT" 6X AIT_LIVE_REPLACE_CLIENT AIT_LIVE_MUTANT_NO_PID_CHECK=1
if [[ "$REUSED" == 1 ]]; then
    assert_eq "6X: a name-only identity moves the replacement (control)" \
        "sel_b" "$(tty_session "$REPL_TTY")"
else
    echo "NOTE: 6X: pty not reused this run — the control needs a reused name;" \
        "the reuse logic is pinned by tests/test_sitrep_window.py"
fi

# --- 8: the initiator is replaced in the gap between its check and the switch --
# (t2349) The last moment after the last identity read: in the fix that is just
# before the one guarded dispatch; under the t2338 two-call mutant it is
# between that mutant's `list-clients` check and its separate switch.
reuse_case "$ROOT_GAP" 8 AIT_LIVE_REPLACE_IN_GAP
assert_eq "8: the replacement terminal is not moved" "sel_d" "$(tty_session "$REPL_TTY")"
reuse_case "$ROOT_GAP_MUTANT" 8X AIT_LIVE_REPLACE_IN_GAP AIT_LIVE_MUTANT_TWO_CALL=1
if [[ "$REUSED" == 1 ]]; then
    assert_eq "8X: a check and a switch two calls apart move the replacement (control)" \
        "sel_b" "$(tty_session "$REPL_TTY")"
else
    echo "NOTE: 8X: pty not reused this run — the control needs a reused name"
fi

if [[ -s "$FIX/spawn.err" ]]; then
    echo "--- driver stderr ---"
    cat "$FIX/spawn.err"
fi

echo ""
echo "Results: $PASS passed, $FAIL failed (of $TOTAL)"
[[ "$FAIL" -eq 0 ]]
