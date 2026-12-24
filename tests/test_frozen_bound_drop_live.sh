#!/usr/bin/env bash
# test_frozen_bound_drop_live.sh - the instance-bound drop's tmux half on a real
# tmux server (t2528).
#
# `agent_frozen_ops.kill_standin_acked` closes a frozen viewer pane and ONLY
# that pane, and proves it did with a server-scoped acknowledgement written by
# the matched branch's LAST command; `standin_identity` is the strict read that
# licenses it. The coordinator around them (`drop --expect-pane …`) is pinned on
# a stateful fake in tests/test_agent_freeze.py (`BoundDropTests`); this file
# pins the tmux facts those tests model:
#
#   A. a server-scoped `@` user option is accepted, survives the pane the
#      branch kills, and dies with a restarted server;
#   K. a stamped stand-in bound by stamp + pid + window is killed and acked; a
#      pane joined into its window first survives (pane-only, never
#      kill-window); a pane killed out of band, a pid or stamp mismatch, or a
#      viewer moved to another window yields no ack and kills nothing;
#   I. `standin_identity` answers match / mismatch on a live server.
#
# ISOLATION. `require_isolated_tmux` only: every call goes to this file's own
# per-run TMUX_TMPDIR socket, so the `kill-server` in Part A can never touch the
# user's server. Same harness as tests/test_frozen_respawn_atomic_live.sh.
#
# Run: bash tests/test_frozen_bound_drop_live.sh
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

command -v tmux >/dev/null 2>&1 || { echo "SKIP: tmux not available"; exit 0; }

# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
# Cases run inside ( … ) subshells: opt into the file-backed counters (t1207).
assert_counters_init

# shellcheck source=lib/tmux_isolation.sh
. "$PROJECT_DIR/tests/lib/tmux_isolation.sh"
require_isolated_tmux

# shellcheck source=../.aitask-scripts/lib/python_resolve.sh
. "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh"
PYTHON_BIN="$(require_ait_python)"

REAL_TMUX="$(command -v tmux)"
REAL_PATH="$PATH"
FIXTURE_DIR="$(cd "$(mktemp -d "${TMPDIR:-/tmp}/ait_bound_drop_XXXXXX")" && pwd -P)"
export TMUX_TMPDIR="$FIXTURE_DIR"

# shellcheck source=lib/frozen_fixtures.sh
. "$PROJECT_DIR/tests/lib/frozen_fixtures.sh"
trap cleanup EXIT

RID="7f3a2c1d"

DRIVER="$FIXTURE_DIR/driver.py"
cat > "$DRIVER" <<'PYEOF'
import sys
sys.path.insert(0, sys.argv[1] + "/.aitask-scripts")
sys.path.insert(0, sys.argv[1] + "/.aitask-scripts/lib")
import agent_frozen_ops as ops

verb = sys.argv[2]
if verb == "kill":
    pane, rid, pid, window = sys.argv[3], sys.argv[4], int(sys.argv[5]), sys.argv[6]
    verdict, why = ops.kill_standin_acked(pane, record_id=rid, pid=pid,
                                          window_id=window)
    print(f"{verdict}|{why}")
elif verb == "launch":
    import agent_launch_utils as alu
    session, window, command = sys.argv[3], sys.argv[4], sys.argv[5]
    pane, pid, err = alu.launch_in_tmux_identified(
        command, alu.TmuxLaunchConfig(session=session, window=window,
                                      new_session=True, new_window=False))
    print(f"{pane}|{pid}|{err}")
elif verb == "identity":
    pane, rid, pid = sys.argv[3], sys.argv[4], int(sys.argv[5])
    verdict, window = ops.standin_identity(pane, rid, pid)
    print(f"{verdict}|{window}")
PYEOF

drive() { "$PYTHON_BIN" "$DRIVER" "$PROJECT_DIR" "$@"; }

fresh_server() {   # a session whose window 0 keeps the server alive
    tm kill-server 2>/dev/null || true
    sleep 0.3
    tm new-session -d -s p "sleep 3000"
    sleep 0.3
}

# viewer_window -> prints "<viewer pane> <viewer pid> <window id> <companion pane>"
# A second window holding a stamped "viewer" and an unstamped companion.
viewer_window() {
    local viewer companion
    viewer="$(tm new-window -d -P -F '#{pane_id}' "sleep 3001")"
    sleep 0.3
    companion="$(tm split-window -d -P -F '#{pane_id}' -t "$viewer" "sleep 3002")"
    sleep 0.3
    tm set-option -p -t "$viewer" @aitask_frozen "$RID"
    printf '%s %s %s %s\n' "$viewer" "$(pane_fmt "$viewer" '#{pane_pid}')" \
        "$(pane_fmt "$viewer" '#{window_id}')" "$companion"
}

acks_left() { tm show-options -s 2>/dev/null | grep -c '^@aitask_kill_ack_' ; }

# args_once_running <pid> <want> -> the pid's command line, once it is <want>.
# tmux replies with the pane's pid as soon as it forks, so for some milliseconds
# that pid still shows tmux's own command line, then the shell's (`bash -c …`).
# On timeout the last command line seen is printed, so a wrong pid still fails
# the caller's assertion and names what it is. The budget (about 1 s) stays
# below the launched `sleep 2`, whose pane L5 still needs.
args_once_running() {
    local pid="$1" want="$2" i=0 got=""
    while [ "$i" -lt 20 ]; do
        got="$(ps -o args= -p "$pid" 2>/dev/null | sed 's/^ *//')"
        [ "$got" = "$want" ] && break
        sleep 0.05
        i=$((i + 1))
    done
    printf '%s\n' "$got"
}

# ===========================================================================
section "Part A — the tmux facts the acknowledgement rests on"
# ===========================================================================
(
    fresh_server
    read -r viewer _pid _win _comp < <(viewer_window)
    tm if-shell -F -t "$viewer" "#{==:#{@aitask_frozen},$RID}" \
        "kill-pane -t $viewer ; set-option -s @aitask_kill_ack_spike 1"
    assert_eq "A1: the branch's trailing server option is set after its own kill" \
        "1" "$(tm show-options -sqv @aitask_kill_ack_spike)"
    assert_eq "A1: and the pane is gone" "no" \
        "$(pane_exists "$viewer" && echo yes || echo no)"
    assert_eq "A2: an unset server option reads empty, rc 0" "|0" \
        "$(tm show-options -sqv @aitask_kill_ack_none; echo "|$?")"
    tm kill-server
    sleep 0.3
    tm new-session -d -s p "sleep 3000"
    sleep 0.3
    assert_eq "A3: a restarted server has no ack" "" \
        "$(tm show-options -sqv @aitask_kill_ack_spike)"
)

# ===========================================================================
section "Part K — kill_standin_acked"
# ===========================================================================
(
    fresh_server
    read -r viewer pid win comp < <(viewer_window)
    assert_eq "K1: a bound stand-in is killed and acked" "killed|" \
        "$(drive kill "$viewer" "$RID" "$pid" "$win")"
    assert_eq "K1: the viewer is gone" "no" \
        "$(pane_exists "$viewer" && echo yes || echo no)"
    assert_eq "K1: its window's other pane is untouched" "yes" \
        "$(pane_exists "$comp" && echo yes || echo no)"
    assert_eq "K1: the ack was removed after the read" "0" "$(acks_left)"
)
(
    fresh_server
    read -r viewer pid win comp < <(viewer_window)
    incoming="$(tm new-window -d -P -F '#{pane_id}' "sleep 3003")"
    sleep 0.3
    tm join-pane -d -s "$incoming" -t "$viewer"
    sleep 0.3
    assert_eq "K2: a pane joined into the window first" "$win" \
        "$(pane_fmt "$incoming" '#{window_id}')"
    assert_eq "K2: the viewer is still killed" "killed|" \
        "$(drive kill "$viewer" "$RID" "$pid" "$win")"
    assert_eq "K2: the joined pane survives (pane-only, never kill-window)" \
        "yes" "$(pane_exists "$incoming" && echo yes || echo no)"
    assert_eq "K2: so does the companion" "yes" \
        "$(pane_exists "$comp" && echo yes || echo no)"
)
(
    fresh_server
    read -r viewer pid win _comp < <(viewer_window)
    tm kill-pane -t "$viewer"
    sleep 0.2
    assert_eq "K3: a viewer killed out of band yields no ack" "not-fired|no ack" \
        "$(drive kill "$viewer" "$RID" "$pid" "$win")"
)
(
    fresh_server
    read -r viewer pid win _comp < <(viewer_window)
    assert_eq "K4: a pid mismatch fires nothing" "not-fired|no ack" \
        "$(drive kill "$viewer" "$RID" "$((pid + 100000))" "$win")"
    assert_eq "K4: the viewer is untouched" "yes" \
        "$(pane_exists "$viewer" && echo yes || echo no)"
    assert_eq "K5: a stamp mismatch fires nothing" "not-fired|no ack" \
        "$(drive kill "$viewer" "deadbeef" "$pid" "$win")"
    assert_eq "K5: the viewer is untouched" "yes" \
        "$(pane_exists "$viewer" && echo yes || echo no)"
)
(
    fresh_server
    read -r viewer pid win _comp < <(viewer_window)
    tm break-pane -d -s "$viewer"
    sleep 0.3
    assert_eq "K6: the viewer now sits in another window" "yes" \
        "$([ "$(pane_fmt "$viewer" '#{window_id}')" != "$win" ] && echo yes || echo no)"
    assert_eq "K6: a stale window id fires nothing" "not-fired|no ack" \
        "$(drive kill "$viewer" "$RID" "$pid" "$win")"
    assert_eq "K6: the moved viewer survives" "yes" \
        "$(pane_exists "$viewer" && echo yes || echo no)"
)

# ===========================================================================
section "Part I — standin_identity"
# ===========================================================================
(
    fresh_server
    read -r viewer pid win _comp < <(viewer_window)
    assert_eq "I1: the approved instance matches" "match|$win" \
        "$(drive identity "$viewer" "$RID" "$pid")"
    assert_eq "I2: another pid does not" "mismatch|" \
        "$(drive identity "$viewer" "$RID" "$((pid + 100000))")"
    tm set-option -pu -t "$viewer" @aitask_frozen
    assert_eq "I3: an unstamped pane does not" "mismatch|" \
        "$(drive identity "$viewer" "$RID" "$pid")"
    tm kill-pane -t "$viewer"
    sleep 0.2
    assert_eq "I4: a gone pane is a mismatch (strict gone)" "mismatch|" \
        "$(drive identity "$viewer" "$RID" "$pid")"
)

# ===========================================================================
section "Part L — a new-session launch is identified by its own reply"
# ===========================================================================
(
    fresh_server
    # A hook splits a long-running pane in FRONT of the launched one, so it
    # heads a pane listing; the launched agent then exits early. A listing
    # taken after the launch names the hook pane, which outlives the agent.
    # Both commands use `exec`: a shell whose startup sets an EXIT trap (e.g.
    # through BASH_ENV) otherwise keeps the pane's pid and runs them as children.
    tm set-hook -g after-new-session 'split-window -b -d "exec sleep 3005"'
    IFS='|' read -r pane pid err < <(drive launch lsess lwin "exec sleep 2")
    tm set-hook -gu after-new-session
    assert_eq "L1: the launch reports no error" "None" "$err"
    listed="$(tm list-panes -t lsess:lwin -F '#{pane_id}')"
    assert_eq "L2: the hook fired (two panes in the new window)" "2" \
        "$(printf '%s\n' "$listed" | grep -c .)"
    first="$(printf '%s\n' "$listed" | head -1)"
    assert_eq "L3: a listing would have named the hook pane, not ours" "yes" \
        "$([ "$first" != "$pane" ] && echo yes || echo no)"
    assert_eq "L4: the reported pid is the launched command" "sleep 2" \
        "$(args_once_running "$pid" "sleep 2")"
    assert_eq "L5: the reported pid is that pane's" "$pid" \
        "$(pane_fmt "$pane" '#{pane_pid}')"
    sleep 2.5
    assert_eq "L6: the agent's pane is gone after its early exit" "no" \
        "$(pane_exists "$pane" && echo yes || echo no)"
    assert_eq "L7: while the hook pane lives on" "yes" \
        "$(pane_exists "$first" && echo yes || echo no)"
)

# ===========================================================================
section "Summary"
# ===========================================================================
assert_counters_load
echo "Passed: $PASS / $TOTAL"
if [ "$FAIL" -eq 0 ]; then
    echo "ALL TESTS PASSED"
    exit 0
else
    echo "FAILED: $FAIL"
    exit 1
fi
