#!/usr/bin/env bash
# tests/test_companion_geometry_live.sh — the companion minimonitor added beside
# a bound helper, against a real tmux server (t2461).
#
# `tests/test_helper_panes.py` (`CompanionGeometryTests`) pins the split argv,
# the layout guard and the target arithmetic through stubs. This file answers
# what only a live server can: where tmux actually puts the columns, over
# repeated fleet cycles (`kill-pane <companion>` then a fill-in spawn, the
# `ait minimonitor --despawn-all` / `--respawn-all` pair).
#
# Cell widths are read from `#{window_layout}`, never from `#{pane_width}`:
# with pane scrollbars the latter is the content width, and a pane too narrow
# for its scrollbar draws none. Every cycle asserts every column.
#
#   A  [agent | shadow 60], first companion and 4 cycles -> 58/60/40
#   B  the normal 58/60/40 start (companion spawned first) -> unchanged
#   C  a scratchpad stacked under the agent, no shadow -> companion right-most,
#      40, spanning the agent column's full extent
#   D  agent + stacked pad + shadow -> 58/60/40, companion full height
#   E  narrow windows: W=120 -> 20/58/40, W=100 -> 20/38/40
#   F  pane-border-status top -> 58/60/40, companion top 1 / height 34
#   H  shadow_pane_width 0 (a one-column shadow) -> 117/1/40; W=62 / W=63 with a
#      one-column shadow -> 19/1/40 / 20/1/40
#   S  a second, unmarked agent stacked under the agent + shadow -> no restore
#      resize, companion right-most, 40, full height
#   M  the shadow bound to an agent in another window (join-pane keeps the
#      binding) -> no restore resize, companion right-most, 40, full height
#   P  a whitespace-padded binding to the agent -> 58/60/40 (bindings are read
#      stripped, as by every other binding reader)
#   G  pane scrollbars (tmux >= 3.6 only; probed, skipped on older tmux):
#      right -> 58/60/40; left width=3,pad=1 -> 58/60/40; zero shadow ->
#      113/5/40; W=52 -> 5/5/40; W=51 -> no restore resize, companion 40;
#      mixed per-pane settings -> no restore resize, companion right-most and 40
#   X  pre-fix control: B with the restore patched to a no-op shrinks the agent
#      below 58 on the first cycle
#
# Seams, all in the driver: the companion command is a sleeper (no minimonitor
# boots), and `_companion_check_and_split` is called directly (no spawn lock,
# no project config). Everything else is real: the scan, the `-f` split, the
# geometry read and the resize, through the gateway (AITASKS_TMUX_SOCKET).
#
# Run: bash tests/test_companion_geometry_live.sh
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=lib/scratch_cwd.sh
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

command -v tmux >/dev/null 2>&1 || { echo "SKIP: tmux not available"; exit 0; }

# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
PASS=0
FAIL=0
TOTAL=0

# shellcheck source=lib/tmux_isolation.sh
. "$PROJECT_DIR/tests/lib/tmux_isolation.sh"
require_isolated_tmux

FIX="$(mktemp -d "${TMPDIR:-/tmp}/ait_companion_geo_XXXXXX")"
FIX="$(cd "$FIX" && pwd -P)"
# shellcheck source=lib/run_tmpdir.sh
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"
run_tmpdir_init test_companion_geometry_live "$FIX"
export TMUX_TMPDIR="$FIX"
SOCK_PREFIX="ait_t2461_$$"
cleanup() {
    local s
    for s in "$FIX"/tmux-*/"$SOCK_PREFIX"_*; do
        [ -S "$s" ] && tmux -S "$s" kill-server 2>/dev/null
    done
    rm -rf "$FIX"
}
trap cleanup EXIT

PYTHON_BIN="$(source "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh" && require_ait_python)"
PYPATH="$PROJECT_DIR/.aitask-scripts:$PROJECT_DIR/.aitask-scripts/lib"

DRIVER="$FIX/driver.py"
cat > "$DRIVER" <<'PYEOF'
"""Build one scenario on a private server, run fill-in cycles, print one line per cycle.

argv: <socket> <W> <H> <shadow -l | none> <cycles> <setup> [global tmux option=value ...]
setup: shadow | normal | pad | pad+shadow | stack+shadow (an unmarked pane under the agent)
       | foreign-shadow (the shadow is bound to an agent in another window)
       | padded-shadow (the binding is " <agent> ", whitespace-padded)
Each line: cells=<agent>/<shadow|->/<companion> resizes=<n> cy=<cell top> ch=<cell height>
           coly=<agent column top> colb=<agent column bottom> rightmost=<0|1>
           pt=<companion pane_top> ph=<companion pane_height> cw=<companion cell width>
"""
import json
import os
import re
import subprocess
import sys

import agent_launch_utils as alu

sock, W, H, sw_arg, cycles, setup = sys.argv[1:7]
opts = sys.argv[7:]
W, H, cycles = int(W), int(H), int(cycles)

SLEEPER = ("sleep", "9999")                 # the agent and its helpers
COMPANION = ("sleep", "8888")               # distinct: the scan reads a pane
alu._COMPANION_ARGV = COMPANION             # running this command line as a
alu._COMPANION_START_COMMAND = " ".join(COMPANION)  # booting companion
if os.environ.get("AIT_GEO_NOOP_RESTORE") == "1":
    alu._normalize_companion_row = lambda *a, **k: False

resizes = []
_real_run = alu._TMUX.run
def _recording_run(args, *a, **k):
    if args and args[0] == "resize-pane":
        resizes.append(list(args))
    return _real_run(args, *a, **k)
alu._TMUX.run = _recording_run


def t(*args):
    r = subprocess.run(["tmux", "-L", sock, *args], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"tmux {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout.strip()


def cells():
    """pane id -> (x, y, w, h) from #{window_layout}: 3.8 JSON or the classic grammar."""
    layout = t("display-message", "-p", "-t", "geo:", "#{window_layout}")
    out = {}
    if layout.startswith("{"):
        def walk(node):
            if node.get("t") == "p":
                out[node["I"]] = (node["x"], node["y"], node["w"], node["h"])
            for child in node.get("c", ()):
                walk(child)
        walk(json.loads(layout)["L"])
    else:
        for w, h, x, y, pid in re.findall(r"(\d+)x(\d+),(\d+),(\d+),(\d+)", layout):
            out["%" + pid] = (int(x), int(y), int(w), int(h))
    return out


t("-f", "/dev/null", "new-session", "-d", "-s", "geo", "-x", str(W), "-y", str(H),
  *SLEEPER)
for opt in opts:
    name, _, value = opt.partition("=")
    if name.startswith("pane:"):           # pane:<role>:<option>=<value>, set below
        continue
    t("set-option", "-g", name, value)
agent = t("display-message", "-p", "-t", "geo:", "#{pane_id}")
win = t("display-message", "-p", "-t", "geo:", "#{window_index}")
shadow_width = alu.shadow_pane_effective_width(
    {} if sw_arg == "none" else {"shadow_pane_width": sw_arg})


def spawn():
    ok, companion, _agent = alu._companion_check_and_split(
        "geo", win, agent, 40, None, shadow_width=shadow_width)
    if not ok or not companion:
        sys.exit("companion split failed")
    return companion


roles = {"agent": agent}
if setup == "normal":
    roles["first"] = spawn()                  # no helper yet: the plain split
if setup in ("shadow", "normal", "pad+shadow", "stack+shadow", "foreign-shadow",
             "padded-shadow"):
    roles["shadow"] = t("split-window", "-h", "-d", "-P", "-F", "#{pane_id}",
                        "-l", sw_arg, "-t", agent, *SLEEPER)
    bound = agent
    if setup == "foreign-shadow":     # what join-pane from another window leaves
        bound = t("new-window", "-d", "-P", "-F", "#{pane_id}", *SLEEPER)
    if setup == "padded-shadow":      # binds for every other reader (strip)
        bound = f" {agent} "
    t("set-option", "-p", "-t", roles["shadow"], "@aitask_shadow_target", bound)
if setup in ("pad", "pad+shadow", "stack+shadow"):
    roles["pad"] = t("split-window", "-v", "-d", "-P", "-F", "#{pane_id}",
                     "-l", "10", "-t", agent, *SLEEPER)
    if setup != "stack+shadow":
        t("set-option", "-p", "-t", roles["pad"], "@aitask_scratchpad_target", agent)
for opt in opts:
    name, _, value = opt.partition("=")
    if name.startswith("pane:"):
        _, role, option = name.split(":", 2)
        t("set-option", "-p", "-t", roles[role], option, value)

companion = roles.get("first")
for _ in range(cycles):
    if companion:
        t("kill-pane", "-t", companion)
    resizes.clear()
    companion = spawn()
    geo = cells()
    ax, ay, aw, ah = geo[agent]
    cx, cy, cw, ch = geo[companion]
    sw = str(geo[roles["shadow"]][2]) if "shadow" in roles else "-"
    column = [geo[p] for p in geo if p not in (companion, roles.get("shadow"))]
    coly = min(c[1] for c in column)
    colb = max(c[1] + c[3] for c in column)
    rightmost = int(cx + cw == W and all(c[0] < cx for p, c in geo.items() if p != companion))
    # The pane's own top/height (a title row sits inside the layout cell).
    pt, ph = t("display-message", "-p", "-t", companion,
               "#{pane_top} #{pane_height}").split()
    print(f"cells={aw}/{sw}/{cw} resizes={len(resizes)} cy={cy} ch={ch} "
          f"coly={coly} colb={colb} rightmost={rightmost} pt={pt} ph={ph} cw={cw}")
t("kill-server")
PYEOF

run() {   # run <W> <H> <shadow -l|none> <cycles> <setup> [opts...] -> one line per cycle
    # Called inside `$( )`, so a counter would never advance: the subshell's
    # own pid names a fresh private server per scenario.
    local sock="${SOCK_PREFIX}_${BASHPID}"
    AITASKS_TMUX_SOCKET="$sock" PYTHONPATH="$PYPATH" \
        "$PYTHON_BIN" "$DRIVER" "$sock" "$@" 2>>"$FIX/driver.err"
}
field() {   # field <key> <line> -> the value of the `key=value` token
    awk -v k="$1=" '{ for (i = 1; i <= NF; i++) if (index($i, k) == 1) print substr($i, length(k) + 1) }' <<<"$2"
}
# every_cycle <label> <expected cells> <output> [more key=value checks...]
every_cycle() {
    local label="$1" want="$2" out="$3"; shift 3
    local n=0 line kv
    while IFS= read -r line; do
        [ -n "$line" ] || continue
        n=$((n + 1))
        [ -z "$want" ] || assert_eq "$label cycle $n: cells" "$want" "$(field cells "$line")"
        assert_eq "$label cycle $n: companion right-most" "1" "$(field rightmost "$line")"
        for kv in "$@"; do
            assert_eq "$label cycle $n: ${kv%%=*}" "${kv#*=}" "$(field "${kv%%=*}" "$line")"
        done
    done <<<"$out"
    assert_eq "$label: cycles run" "4" "$n"
}
# full_height <label> <output>: the companion spans the agent column's extent
full_height() {
    local line n=0
    while IFS= read -r line; do
        [ -n "$line" ] || continue
        n=$((n + 1))
        assert_eq "$1 cycle $n: companion top = column top" \
            "$(field coly "$line")" "$(field cy "$line")"
        assert_eq "$1 cycle $n: companion bottom = column bottom" \
            "$(field colb "$line")" "$(( $(field cy "$line") + $(field ch "$line") ))"
    done <<<"$2"
}

echo "=== A: [agent | shadow 60], first companion + cycles ==="
out="$(run 160 50 60 4 shadow)"
every_cycle "A" "58/60/40" "$out"
full_height "A" "$out"

echo "=== B: normal 58/60/40 start ==="
out="$(run 160 50 60 4 normal)"
every_cycle "B" "58/60/40" "$out"

echo "=== C: scratchpad under the agent, no shadow ==="
out="$(run 160 50 none 4 pad)"
every_cycle "C" "119/-/40" "$out" resizes=0
full_height "C" "$out"

echo "=== D: stacked pad + shadow ==="
out="$(run 160 50 60 4 pad+shadow)"
every_cycle "D" "58/60/40" "$out"
full_height "D" "$out"

echo "=== S: a second agent stacked under the agent, beside a shadow ==="
# Not the ordinary row (only scratchpads bound to the agent may share its
# column): the split's own layout stands, no restore resize.
out="$(run 160 50 60 4 stack+shadow)"
every_cycle "S" "" "$out" resizes=0 cw=40
full_height "S" "$out"

echo "=== M: a shadow bound to an agent in another window ==="
# join-pane keeps the binding: the split is full height, the restore stays out.
out="$(run 160 50 60 4 foreign-shadow)"
every_cycle "M" "" "$out" resizes=0 cw=40
full_height "M" "$out"

echo "=== P: a whitespace-padded binding to the agent ==="
every_cycle "P" "58/60/40" "$(run 160 50 60 4 padded-shadow)"

echo "=== E: narrow windows ==="
every_cycle "E120" "20/58/40" "$(run 120 30 60 4 shadow)"
every_cycle "E100" "20/38/40" "$(run 100 30 60 4 shadow)"

echo "=== F: pane-border-status top ==="
out="$(run 160 35 60 4 shadow pane-border-status=top)"
every_cycle "F" "58/60/40" "$out" pt=1 ph=34
full_height "F" "$out"

echo "=== H: one-column shadows ==="
every_cycle "H0" "117/1/40" "$(run 160 30 0 4 shadow)"
every_cycle "H62" "19/1/40" "$(run 62 30 1 4 shadow)"
every_cycle "H63" "20/1/40" "$(run 63 30 1 4 shadow)"

echo "=== G: pane scrollbars ==="
probe="${SOCK_PREFIX}_probe"
tmux -L "$probe" -f /dev/null new-session -d -s probe sleep 60
if tmux -L "$probe" show-options -gv pane-scrollbars >/dev/null 2>&1 \
        && tmux -L "$probe" show-options -gv pane-scrollbars-style >/dev/null 2>&1; then
    tmux -L "$probe" kill-server 2>/dev/null
    SB=(pane-scrollbars=on pane-scrollbars-position=left "pane-scrollbars-style=width=3,pad=1")
    every_cycle "G1" "58/60/40" "$(run 160 30 60 4 shadow pane-scrollbars=on)"
    every_cycle "G2" "58/60/40" "$(run 160 30 60 4 shadow "${SB[@]}")"
    every_cycle "G3" "113/5/40" "$(run 160 30 0 4 shadow "${SB[@]}")"
    every_cycle "G4" "5/5/40" "$(run 52 30 1 4 shadow "${SB[@]}")"
    every_cycle "G5" "" "$(run 51 30 1 4 shadow "${SB[@]}")" resizes=0 cw=40
    out="$(run 50 30 6 4 shadow pane-scrollbars=on pane-scrollbars-position=left \
        "pane-scrollbars-style=width=1,pad=0" \
        "pane:agent:pane-scrollbars-style=width=5,pad=1" \
        "pane:shadow:pane-scrollbars-style=width=5,pad=1")"
    # Exact cells only on the first fill: later fills are tmux's own result for
    # an untouched mixed row (1/7/40 measured), which this code does not decide.
    assert_eq "G6 first fill: cells" "2/6/40" "$(field cells "$(head -n1 <<<"$out")")"
    every_cycle "G6" "" "$out" resizes=0 cw=40
else
    tmux -L "$probe" kill-server 2>/dev/null
    echo "SKIP: scrollbar scenarios ($(tmux -V) has no pane-scrollbars)"
fi

echo "=== X: pre-fix control (restore patched out) ==="
# B's normal 58/60/40 start: one kill + fill without the restore shrinks it.
out="$(AIT_GEO_NOOP_RESTORE=1 run 160 50 60 4 normal)"
first_agent="$(field cells "$(head -n1 <<<"$out")" | cut -d/ -f1)"
if [ -n "$first_agent" ] && [ "$first_agent" -lt 58 ]; then
    assert_eq "X: without the restore the agent drifts below 58" "drift" "drift"
else
    assert_eq "X: without the restore the agent drifts below 58" "drift" "agent=$first_agent"
fi

if [ -s "$FIX/driver.err" ]; then
    echo "--- driver stderr ---"
    cat "$FIX/driver.err"
fi
echo ""
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[ "$FAIL" -eq 0 ]
