#!/usr/bin/env bash
# tests/test_frozen_close_live.sh — `aitask_frozen.sh close`, the exited-viewer
# respawn and the census (t2462_1) against a real tmux server and the real store.
#
# `tests/test_agent_freeze.py` (CloseVerbTests, CloseKeepaliveTests,
# ReconcileRequireDeadTests), `tests/test_agent_frozen_ops.py` and
# `tests/test_agent_reopen.py` own the branching with fakes. This file owns
# what only a real server answers: that the guarded kills really fire and
# really decline, that a window really goes with its last pane, that a moved
# pane keeps its id and options, that a gone pane really answers rc 0 with an
# empty pane field, and that a close of the server's LAST panes, run as the
# detached `run-shell -b` job `q` sends, still verifies its kill and saves the
# record (the keepalive, round 12) — with a control run that reproduces the
# report without it.
#
# ISOLATED, NOT REFUSING. The project sets `tmux.minimonitor.auto_spawn: false`,
# so no `pane-died` cleanup hook (whose script runs raw `tmux`) is ever armed,
# and every tmux call of the code under test goes through the gateway. The
# viewer's managed minimonitor is placed by the FIXTURE instead: a split running
# `ait minimonitor`, where `ait` is a stub on the server's PATH that stamps
# `@aitask_monitor_kind minimonitor:$$` on its own pane, exactly as the real
# companion does. `remain-on-exit on` is set on the viewer by the fixture, as
# the auto-spawn path's hook arming would. `require_isolated_tmux` is then a
# sufficient guarantee and the suite runs alongside a live user server.
#
# Cases
#   1  open: reopen gives a stamped viewer; the fixture companion sits beside it
#   2  close: viewer, companion and window gone; record frozen, location cleared,
#      no lease; reconcile does not respawn it; the census says `gone`
#   3  reopen brings it back
#   4  viewer + live agent + companion: only the viewer goes
#   4b two managed companions in the window
#   4c `q` in the record's own REAL stand-in (t2462_2): viewer, companion and
#      window gone; record frozen with no location; reconcile leaves it closed
#   5  a pane split in at the minimonitor dispatch: the gate fails, nothing is
#      killed; the retry keeps the window for the new pane
#   6  a companion moved to its own window: `minimonitor:none`, untouched
#   6b the viewer joined into another window at `close_pre_kill`:
#      `kill:viewer_moved`; the retry closes the NEW window's companion too
#   7  crash recovery: an exited viewer is `exited` in the census, respawned in
#      place by reopen and by reconcile; a stale reconcile against a viewer
#      restarted meanwhile is `KEEP|pane_live`; across a close + reopen it is
#      `KEEP|moved`, and the new location stays recorded; a dead viewer closes
#   8  a close SIGKILLed between its removals, and after the viewer kill: the
#      retry (past the stale-lease grace) finishes the job
#   9  `q` in the server's last window, through the exact `run-shell -b`
#      command: closed and saved, then the server exits; control without the
#      keepalive leaves the location set
#   9b the last panes are the viewer and a bound helper in another window;
#      the same, with its control
#   9c a close SIGKILLed while holding its keepalive, under inherited
#      `remain-on-exit on` + `destroy-unattached on`: the keepalive still expires;
#      control: a keepalive without the local `remain-on-exit off` lingers
#
# Run: bash tests/test_frozen_close_live.sh
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

command -v tmux >/dev/null 2>&1 || { echo "SKIP: tmux not available"; exit 0; }

# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
assert_counters_init

# shellcheck source=lib/tmux_isolation.sh
. "$PROJECT_DIR/tests/lib/tmux_isolation.sh"
require_isolated_tmux

# REAL_PATH / REAL_TMUX / SESSIONS_SH / FAKE_AGENT are the CONTRACT of the
# sourced `frozen_fixtures.sh` (read there at call time).
# shellcheck disable=SC2034
REAL_PATH="$PATH"
# shellcheck disable=SC2034
REAL_TMUX="$(command -v tmux)"
FIXTURE_DIR="$(mktemp -d "${TMPDIR:-/tmp}/ait_close_live_XXXXXX")"
FIXTURE_DIR="$(cd "$FIXTURE_DIR" && pwd -P)"
export TMUX_TMPDIR="$FIXTURE_DIR"
export AITASKS_AGENT_SESSIONS_FILE="$FIXTURE_DIR/agent_sessions.json"
export AITASKS_FROZEN_DIR="$FIXTURE_DIR/frozen"
export AITASKS_REPICK_CONTEXT_DIR="$FIXTURE_DIR/repick_context"
export AITASKS_FROZEN_STANDIN_CMD="$PROJECT_DIR/tests/lib/fake_standin.sh"
# R6: a SIGKILLed close's lease is taken over once its owner is dead AND this
# grace (seconds, test mode only) has elapsed.
export AITASKS_TEST_MODE=1
export AITASKS_STALE_OP_GRACE=1
unset AITASKS_CLOSE_FAIL_AT AITASKS_FROZEN_PAUSE_AT AITASKS_CLOSE_NO_KEEPALIVE \
    AITASKS_CLOSE_KEEPALIVE_SECS

# shellcheck disable=SC2034
SESSIONS_SH="$PROJECT_DIR/.aitask-scripts/aitask_agent_sessions.sh"
FROZEN_SH="$PROJECT_DIR/.aitask-scripts/aitask_frozen.sh"
# shellcheck disable=SC2034
FAKE_AGENT="$PROJECT_DIR/tests/lib/fake_agent.sh"
chmod +x "$AITASKS_FROZEN_STANDIN_CMD" 2>/dev/null || true

# shellcheck source=lib/frozen_fixtures.sh
. "$PROJECT_DIR/tests/lib/frozen_fixtures.sh"
trap cleanup EXIT

PROJ="$FIXTURE_DIR/proj"
mkdir -p "$PROJ/aitasks/metadata"
printf 'tmux:\n  default_session: A\n  minimonitor:\n    auto_spawn: false\n' \
    > "$PROJ/aitasks/metadata/project_config.yaml"
# Session discovery (reconcile's enumeration) recognises a project by its
# framework checkout, as in `test_frozen_reopen_live.sh`.
ln -s "$PROJECT_DIR/.aitask-scripts" "$PROJ/.aitask-scripts"

# The fixture `ait`: `ait minimonitor` stamps its own pane as a live companion
# and stays in the foreground (exec keeps `$$` == `#{pane_pid}`). On PATH
# BEFORE the server starts: panes run in the SERVER's environment.
mkdir -p "$FIXTURE_DIR/bin"
cat > "$FIXTURE_DIR/bin/ait" <<'STUB'
#!/usr/bin/env bash
if [ "${1:-}" = minimonitor ]; then
    tmux set-option -p -t "$TMUX_PANE" @aitask_monitor_kind "minimonitor:$$"
    exec sleep 1000
fi
exit 0
STUB
chmod +x "$FIXTURE_DIR/bin/ait"
export PATH="$FIXTURE_DIR/bin:$PATH"

# --- helpers -------------------------------------------------------------------

start_server() {
    tm new-session -d -s A -c "$PROJ" -n home
}

# seed <window> — a `frozen` record of $PROJ whose pane is gone. Prints its id.
seed() {
    local window="$1" out id nonce
    store upsert --root "$PROJ" --window "$window" --pane "%99999" \
        --pane-pid 999999 --session-id "sess-$window" --agent-kind claudecode \
        --task-id 12 >/dev/null
    id="$(store list --root "$PROJ" | grep "|$window|" | tail -1 | cut -d: -f2 | cut -d'|' -f1)"
    mkdir -p "$AITASKS_FROZEN_DIR/$id"
    printf 'captured\n' > "$AITASKS_FROZEN_DIR/$id/c.ansi"
    printf 'captured\n' > "$AITASKS_FROZEN_DIR/$id/c.txt"
    out="$(store freeze-begin "$id" --owner-pid $$ \
        --capture-ansi "$AITASKS_FROZEN_DIR/$id/c.ansi" \
        --capture-txt "$AITASKS_FROZEN_DIR/$id/c.txt" --lines 1)"
    nonce="${out##*|}"
    store freeze-commit "$id" --nonce "$nonce" --pane "" --pane-pid 0 >/dev/null
    echo "$id"
}

# open_viewer <id> — reopen it and wait for the stand-in to mount; echoes the
# viewer pane. `remain-on-exit on`, as the companion-hook arming would set it.
open_viewer() {
    local out pane
    out="$("$FROZEN_SH" reopen "$1" --session A 2>&1)"
    case "$out" in REOPENED:*) ;; *) echo "open_viewer: $out" >&2; return 1 ;; esac
    pane="$(record_field "$1" pane_id)"
    wait_for_ready "$pane" "$1" || { echo "open_viewer: never ready" >&2; return 1; }
    tm set-option -p -t "$pane" remain-on-exit on
    echo "$pane"
}

# add_companion <pane> — the managed minimonitor, split into <pane>'s window.
add_companion() {
    local mm i=0
    mm="$(tm split-window -d -t "$1" -P -F '#{pane_id}' ait minimonitor)"
    while [ -z "$(pane_fmt "$mm" '#{@aitask_monitor_kind}')" ] && [ "$i" -lt 50 ]; do
        sleep 0.1; i=$((i + 1))
    done
    echo "$mm"
}

gone() { pane_exists "$1" && echo present || echo gone; }
win_of() { pane_fmt "$1" '#{window_id}'; }
window_alive() { tm list-windows -a -F '#{window_id}' 2>/dev/null | grep -qxF "$1" && echo alive || echo gone; }
close() { "$FROZEN_SH" close "$@" 2>&1; }
standin_pid() { pane_fmt "$1" '#{pane_pid}'; }

# kill_viewer_process <pane> — the viewer dies; with remain-on-exit the pane stays.
kill_viewer_process() {
    local pid i=0
    pid="$(standin_pid "$1")"
    kill -KILL "$pid" 2>/dev/null
    while [ "$(pane_fmt "$1" '#{pane_dead}')" != "1" ] && [ "$i" -lt 50 ]; do
        sleep 0.1; i=$((i + 1))
    done
}

# paused <stage> <cmd...> — run in the background, paused at <stage>; sets PAUSED_PID.
paused() {
    local stage="$1"; shift
    AITASKS_FROZEN_PAUSE_AT="$stage" "$@" >"$FIXTURE_DIR/paused.out" 2>&1 &
    PAUSED_PID=$!
    wait_stopped "$PAUSED_PID"
}

census_kind() {
    "$FROZEN_SH" census --root "$PROJ" 2>/dev/null \
        | grep "^CENSUS:$1|" | cut -d'|' -f2
}

assert_record() {   # <label> <id> <pane_id> — frozen, location, no lease
    assert_eq "$1: still frozen" "frozen" "$(record_field "$2" state)"
    assert_eq "$1: pane_id is '$3'" "$3" "$(record_field "$2" pane_id)"
    assert_eq "$1: no lease left" "" "$(record_field "$2" op_nonce)"
}

start_server

# --- 1 ----------------------------------------------------------------------------
section "1: open"
id="$(seed agent-one)"
viewer="$(open_viewer "$id")"
mm="$(add_companion "$viewer")"
W="$(win_of "$viewer")"
assert_eq "1: viewer stamped" "$id" "$(pane_fmt "$viewer" '#{@aitask_frozen}')"
assert_eq "1: the companion's start command is the managed one" "ait minimonitor" \
    "$(pane_fmt "$mm" '#{pane_start_command}')"
assert_eq "1: viewer and companion share a window" "$W" "$(win_of "$mm")"
assert_eq "1: census says open" "open" "$(census_kind "$id")"

# --- 2 ----------------------------------------------------------------------------
section "2: close"
out="$(close "$id" --expect-pane "$viewer")"
assert_eq "2: closed, companion first" "CLOSED:$id|$viewer|minimonitor:closed" "$out"
assert_eq "2: viewer gone" "gone" "$(gone "$viewer")"
assert_eq "2: companion gone" "gone" "$(gone "$mm")"
assert_eq "2: window gone with its last pane" "gone" "$(window_alive "$W")"
assert_record "2" "$id" ""
assert_eq "2: the capture is kept" "captured" "$(cat "$AITASKS_FROZEN_DIR/$id/c.txt")"
out="$("$FROZEN_SH" reconcile 2>&1)"
assert_not_contains "2: reconcile does not respawn a closed viewer" "STANDIN:$id" "$out"
assert_eq "2: census says gone" "gone" "$(census_kind "$id")"
out="$(close "$id")"
assert_eq "2: a second close is a skip" "CLOSE_SKIPPED:$id|already_closed" "$out"

# --- 3 ----------------------------------------------------------------------------
section "3: reopen"
viewer="$(open_viewer "$id")"
assert_eq "3: back, stamped" "$id" "$(pane_fmt "$viewer" '#{@aitask_frozen}')"
assert_eq "3: census says open" "open" "$(census_kind "$id")"

# --- 4 ----------------------------------------------------------------------------
section "4: a live agent keeps the window"
mm="$(add_companion "$viewer")"
agent="$(tm split-window -d -t "$viewer" -P -F '#{pane_id}' "sleep 1000")"
out="$(close "$id" --expect-pane "$viewer")"
assert_eq "4: closed, window kept" "CLOSED:$id|$viewer|minimonitor:kept:other_agents" "$out"
assert_eq "4: viewer gone" "gone" "$(gone "$viewer")"
assert_eq "4: agent kept" "present" "$(gone "$agent")"
assert_eq "4: companion kept" "present" "$(gone "$mm")"
tm kill-pane -t "$agent"; tm kill-pane -t "$mm" 2>/dev/null

section "4b: two managed companions in the window"
viewer="$(open_viewer "$id")"
mm="$(add_companion "$viewer")"
mm2="$(add_companion "$viewer")"
W="$(win_of "$viewer")"
out="$(close "$id" --expect-pane "$viewer")"
assert_eq "4b: both companions, then the viewer" "CLOSED:$id|$viewer|minimonitor:closed" "$out"
assert_eq "4b: first companion gone" "gone" "$(gone "$mm")"
assert_eq "4b: second companion gone" "gone" "$(gone "$mm2")"
assert_eq "4b: window gone" "gone" "$(window_alive "$W")"
assert_record "4b" "$id" ""

# --- 4c ---------------------------------------------------------------------------
# t2462_2: the REAL viewer (`ait frozenagent --record`), not the fake stand-in,
# so the key press goes through the app's own `q` route and its detached
# `run-shell -b … close <id> --expect-pane <pane>` dispatch. Before that change
# `q` only exited: the pane stayed dead (remain-on-exit) with the location set,
# which is what reconcile resurrected.
section "4c: q in the record's own real stand-in"
qid="$(seed agent-q)"
# The seam is a shell command line: quote the launcher so a checkout path with
# spaces stays one word.
viewer="$(AITASKS_FROZEN_STANDIN_CMD="$(printf '%q' "$PROJECT_DIR/ait") frozenagent --record $qid" \
    open_viewer "$qid")"
mm="$(add_companion "$viewer")"
W="$(win_of "$viewer")"
tm send-keys -t "$viewer" q
i=0
while [ -n "$(record_field "$qid" pane_id)" ] && [ "$i" -lt 150 ]; do
    sleep 0.1; i=$((i + 1))
done
assert_eq "4c: viewer gone" "gone" "$(gone "$viewer")"
assert_eq "4c: companion gone" "gone" "$(gone "$mm")"
assert_eq "4c: window gone with its last pane" "gone" "$(window_alive "$W")"
assert_record "4c" "$qid" ""
assert_eq "4c: the capture is kept" "captured" "$(cat "$AITASKS_FROZEN_DIR/$qid/c.txt")"
out="$("$FROZEN_SH" reconcile 2>&1)"
# Positive evidence first: reconcile reached the frozen-record branch for THIS
# record and kept it with no location. A RECONCILE_FAILED line (which reconcile
# can print with exit 0) would also lack STANDIN:, so absence alone proves nothing.
assert_contains "4c: reconcile keeps it closed" "KEEP:$qid|pane_gone" "$out"
assert_not_contains "4c: reconcile does not respawn it" "STANDIN:$qid" "$out"
assert_eq "4c: census says gone" "gone" "$(census_kind "$qid")"
viewer="$(open_viewer "$qid")"
assert_eq "4c: reopen brings it back" "open" "$(census_kind "$qid")"
out="$(close "$qid" --expect-pane "$viewer")"
assert_eq "4c: cleanup close" "CLOSED:$qid|$viewer|minimonitor:none" "$out"

# --- 5 ----------------------------------------------------------------------------
section "5: the window changes at the minimonitor dispatch"
viewer="$(open_viewer "$id")"
mm="$(add_companion "$viewer")"
paused minimonitor_dispatch "$FROZEN_SH" close "$id" --expect-pane "$viewer"
joined="$(tm split-window -d -t "$viewer" -P -F '#{pane_id}' "sleep 1000")"
kill -CONT "$PAUSED_PID"; wait "$PAUSED_PID"; rc=$?
out="$(cat "$FIXTURE_DIR/paused.out")"
assert_eq "5: the gate fails" "CLOSE_FAILED:$id|minimonitor:present:window_changed" "$out"
assert_eq "5: exit 1" "1" "$rc"
assert_eq "5: companion kept" "present" "$(gone "$mm")"
assert_eq "5: viewer kept" "present" "$(gone "$viewer")"
assert_record "5" "$id" "$viewer"
out="$(close "$id" --expect-pane "$viewer")"
assert_eq "5: retry keeps the window for the new pane" \
    "CLOSED:$id|$viewer|minimonitor:kept:other_agents" "$out"
assert_eq "5: the split pane stays" "present" "$(gone "$joined")"
tm kill-pane -t "$joined"; tm kill-pane -t "$mm" 2>/dev/null

# --- 6 ----------------------------------------------------------------------------
section "6: a companion moved to its own window"
viewer="$(open_viewer "$id")"
mm="$(add_companion "$viewer")"
tm break-pane -d -s "$mm"
W="$(win_of "$viewer")"
out="$(close "$id" --expect-pane "$viewer")"
assert_eq "6: nothing to close beside the viewer" "CLOSED:$id|$viewer|minimonitor:none" "$out"
assert_eq "6: the moved companion is untouched" "present" "$(gone "$mm")"
assert_eq "6: the viewer's window closed" "gone" "$(window_alive "$W")"
tm kill-pane -t "$mm"

# --- 6b ---------------------------------------------------------------------------
section "6b: the viewer joined into another window mid-close (R7, K3)"
viewer="$(open_viewer "$id")"
mm="$(add_companion "$viewer")"
W="$(win_of "$viewer")"
holder="$(tm new-window -d -t "=A:" -P -F '#{pane_id}' "sleep 1000")"
W2="$(win_of "$holder")"
mm2="$(add_companion "$holder")"
tm kill-pane -t "$holder"
paused close_pre_kill "$FROZEN_SH" close "$id" --expect-pane "$viewer"
tm join-pane -d -s "$viewer" -t "$mm2"
moved_to="$(win_of "$viewer")"
if [ "$moved_to" = "$W2" ] && [ "$moved_to" != "$W" ]; then
    assert_eq "6b: the fixture moved the viewer" "$W2" "$moved_to"
else
    assert_eq "6b: fixture did not move the viewer" "$W2 (≠ $W)" "$moved_to"
fi
kill -CONT "$PAUSED_PID"; wait "$PAUSED_PID"
out="$(cat "$FIXTURE_DIR/paused.out")"
assert_eq "6b: not killed in its new window" \
    "CLOSE_FAILED:$id|kill:viewer_moved|minimonitor:closed" "$out"
assert_eq "6b: viewer alive" "present" "$(gone "$viewer")"
assert_eq "6b: still stamped" "$id" "$(pane_fmt "$viewer" '#{@aitask_frozen}')"
assert_eq "6b: the new window's companion alive" "present" "$(gone "$mm2")"
assert_record "6b" "$id" "$viewer"
out="$(close "$id" --expect-pane "$viewer")"
assert_eq "6b: the retry closes the new window" "CLOSED:$id|$viewer|minimonitor:closed" "$out"
assert_eq "6b: the new window's companion gone" "gone" "$(gone "$mm2")"
assert_eq "6b: the new window gone" "gone" "$(window_alive "$W2")"
assert_record "6b" "$id" ""

# --- 7 ----------------------------------------------------------------------------
section "7: crash recovery"
viewer="$(open_viewer "$id")"
mm="$(add_companion "$viewer")"
kill_viewer_process "$viewer"
assert_eq "7: the viewer pane is dead" "1" "$(pane_fmt "$viewer" '#{pane_dead}')"
assert_eq "7: census says exited before any reconcile" "exited" "$(census_kind "$id")"
out="$("$FROZEN_SH" reopen "$id" --session A 2>&1)"
assert_contains "7: reopen respawns it in place" "REOPENED:$id|respawned|" "$out"
assert_contains "7: … in the same pane" "|$viewer" "$out"
wait_for_ready "$viewer" "$id"
assert_eq "7: alive again" "0" "$(pane_fmt "$viewer" '#{pane_dead}')"
assert_eq "7: census says open" "open" "$(census_kind "$id")"
assert_eq "7: exactly one companion" "1" \
    "$(tm list-panes -t "$viewer" -F '#{pane_start_command}' | grep -c '^ait minimonitor$')"
kill_viewer_process "$viewer"
out="$("$FROZEN_SH" reconcile 2>&1)"
assert_contains "7: reconcile respawns an exited viewer" "STANDIN:$id" "$out"
wait_for_ready "$viewer" "$id"

# The stale reconcile: paused after observing the dead pane, the viewer is
# restarted by reopen meanwhile.
kill_viewer_process "$viewer"
paused reconcile_pre_lease "$FROZEN_SH" reconcile
out="$("$FROZEN_SH" reopen "$id" --session A 2>&1)"
assert_contains "7: reopen restarts it while reconcile is paused" "REOPENED:$id|respawned|" "$out"
wait_for_ready "$viewer" "$id"
pid_before="$(standin_pid "$viewer")"
kill -CONT "$PAUSED_PID"; wait "$PAUSED_PID"
out="$(cat "$FIXTURE_DIR/paused.out")"
assert_contains "7: the stale reconcile keeps the live viewer" "KEEP:$id|pane_live" "$out"
assert_eq "7: its pid unchanged" "$pid_before" "$(standin_pid "$viewer")"
assert_eq "7: the ready mark kept" "$id" "$(pane_fmt "$viewer" '#{@aitask_standin_ready}')"
assert_record "7" "$id" "$viewer"

# R1: across a close and a reopen into a NEW pane.
kill_viewer_process "$viewer"
old="$viewer"
paused reconcile_pre_lease "$FROZEN_SH" reconcile
out="$(close "$id" --expect-pane "$old")"
assert_contains "7/R1: the dead viewer closes" "CLOSED:$id|$old|" "$out"
viewer="$(open_viewer "$id")"
mm="$(add_companion "$viewer")"
pid_before="$(standin_pid "$viewer")"
kill -CONT "$PAUSED_PID"; wait "$PAUSED_PID"
out="$(cat "$FIXTURE_DIR/paused.out")"
assert_contains "7/R1: the stale reconcile sees the record moved" "KEEP:$id|moved" "$out"
assert_record "7/R1" "$id" "$viewer"
assert_eq "7/R1: the new viewer untouched" "$pid_before" "$(standin_pid "$viewer")"
assert_eq "7/R1: its ready mark kept" "$id" "$(pane_fmt "$viewer" '#{@aitask_standin_ready}')"
assert_eq "7/R1: its companion kept" "present" "$(gone "$mm")"

kill_viewer_process "$viewer"
out="$(close "$id" --expect-pane "$viewer")"
assert_eq "7: a dead viewer closes with its companion" \
    "CLOSED:$id|$viewer|minimonitor:closed" "$out"
assert_eq "7: companion gone" "gone" "$(gone "$mm")"
assert_record "7" "$id" ""

# --- 8 ----------------------------------------------------------------------------
section "8: a close killed between its removals (R2, R6)"
viewer="$(open_viewer "$id")"
mm="$(add_companion "$viewer")"
W="$(win_of "$viewer")"
paused close_pre_kill "$FROZEN_SH" close "$id" --expect-pane "$viewer"
killed="$PAUSED_PID"
kill -KILL "$killed"; kill -CONT "$killed" 2>/dev/null; wait "$killed" 2>/dev/null
assert_eq "8: the record names the killed owner" "$killed" "$(record_field "$id" op_owner_pid)"
assert_eq "8: companion already gone" "gone" "$(gone "$mm")"
assert_eq "8: viewer present" "present" "$(gone "$viewer")"
assert_eq "8: location kept" "$viewer" "$(record_field "$id" pane_id)"
sleep 2
out="$(close "$id" --expect-pane "$viewer")"
assert_eq "8: the retry finishes" "CLOSED:$id|$viewer|minimonitor:none" "$out"
assert_eq "8: window gone" "gone" "$(window_alive "$W")"
assert_record "8" "$id" ""

viewer="$(open_viewer "$id")"
mm="$(add_companion "$viewer")"
paused close_pre_store "$FROZEN_SH" close "$id" --expect-pane "$viewer"
killed="$PAUSED_PID"
kill -KILL "$killed"; kill -CONT "$killed" 2>/dev/null; wait "$killed" 2>/dev/null
assert_eq "8b: viewer already gone" "gone" "$(gone "$viewer")"
assert_eq "8b: the record still names it" "$viewer" "$(record_field "$id" pane_id)"
sleep 2
out="$(close "$id" --expect-pane "$viewer")"
assert_eq "8b: the retry is already_gone" "CLOSED:$id|already_gone" "$out"
assert_record "8b" "$id" ""
assert_eq "8b: no orphan companion anywhere" "0" \
    "$(tm list-panes -a -F '#{pane_start_command}' | grep -c '^ait minimonitor$')"

# --- 8c ---------------------------------------------------------------------------
section "8c: an agent that died before its freeze stamped it"
# A real dead, UNSTAMPED row: tmux renders its `#{pane_pid}` empty. Reconcile
# must still read it as gone and commit the abandoned freeze with the
# gone-pane pair, never wait on it forever.
dead_agent="$(tm new-window -d -t "=A:" -c "$PROJ" -n agent-dead -P -F '#{pane_id}' "sleep 1000")"
tm set-option -p -t "$dead_agent" remain-on-exit on
store upsert --root "$PROJ" --window agent-dead --pane "$dead_agent" \
    --pane-pid "$(standin_pid "$dead_agent")" --session-id sess-dead \
    --agent-kind claudecode --task-id 13 >/dev/null
rid2="$(store list --root "$PROJ" | grep '|agent-dead|' | tail -1 | cut -d: -f2 | cut -d'|' -f1)"
gone_owner="$(sh -c 'echo $$')"
store freeze-begin "$rid2" --owner-pid "$gone_owner" --capture-ansi /dev/null \
    --capture-txt /dev/null --lines 0 >/dev/null
kill_viewer_process "$dead_agent"
assert_eq "8c: the agent pane is dead" "1" "$(pane_fmt "$dead_agent" '#{pane_dead}')"
assert_eq "8c: its pid renders empty" "" "$(pane_fmt "$dead_agent" '#{pane_pid}')"
sleep 2
out="$("$FROZEN_SH" reconcile 2>&1)"
assert_contains "8c: the abandoned freeze commits the gone pair" "FROZEN:$rid2|pane_gone" "$out"
assert_eq "8c: frozen with no location" "frozen" "$(record_field "$rid2" state)"
assert_eq "8c: … no location" "" "$(record_field "$rid2" pane_id)"
assert_eq "8c: the dead pane is not killed" "present" "$(gone "$dead_agent")"
tm kill-pane -t "$dead_agent"
store drop "$rid2" --skip-harvest >/dev/null 2>&1 || true

# --- 9 ----------------------------------------------------------------------------
# The server's LAST window. Each run gets a fresh server whose ONLY session is
# the viewer's; `q`'s exact detached command is sent to it.

# last_window_server <id> — kill the server, start one with only the viewer.
last_window_server() {
    tm kill-server 2>/dev/null
    local i=0
    while tm has-session 2>/dev/null && [ "$i" -lt 50 ]; do sleep 0.1; i=$((i + 1)); done
    store show "$1" >/dev/null 2>&1 || return 1
    # The record's pane died with the old server: a gone location.
    start_server
    VIEWER="$(open_viewer "$1")"
    MM="$(add_companion "$VIEWER")"
    tm kill-window -t "=A:home"
}

# q_close <id> <pane> [env…] — the detached job `q` sends, then wait for the
# server to exit (it does once the keepalive is gone, or at once without it).
q_close() {
    local rid="$1" pane="$2"; shift 2
    local envs="" i=0 kv
    for kv in "$@"; do envs="$envs $kv"; done
    tm run-shell -b "env$envs $FROZEN_SH close $rid --expect-pane $pane >$FIXTURE_DIR/q.out 2>&1"
    while tm has-session 2>/dev/null && [ "$i" -lt 200 ]; do sleep 0.1; i=$((i + 1)); done
    i=0
    while [ "$(record_field "$rid" op_nonce)" != "" ] && [ "$i" -lt 50 ]; do sleep 0.1; i=$((i + 1)); done
}

section "9: q in the server's last window"
last_window_server "$id"
assert_eq "9: one session, one window" "1" "$(tm list-windows -a | wc -l | tr -d ' ')"
assert_eq "9: the companion shares the viewer's window" "$(win_of "$VIEWER")" "$(win_of "$MM")"
q_close "$id" "$VIEWER"
assert_eq "9: the server exited" "gone" "$(tm has-session 2>/dev/null && echo alive || echo gone)"
assert_record "9" "$id" ""
assert_eq "9: no stub companion left running" "" \
    "$(pgrep -f "$FIXTURE_DIR/bin/ait" 2>/dev/null || true)"

section "9 control: without the keepalive"
last_window_server "$id"
q_close "$id" "$VIEWER" AITASKS_CLOSE_NO_KEEPALIVE=1
if [ "$(record_field "$id" pane_id)" = "$VIEWER" ]; then
    assert_eq "9 control: the location is left set (the reported bug)" \
        "$VIEWER" "$(record_field "$id" pane_id)"
else
    assert_eq "9 control: the control did not reproduce the report" \
        "$VIEWER" "$(record_field "$id" pane_id)"
fi
# The control's lease died with its job: wait out the grace, then repair.
sleep 2
start_server
out="$(close "$id")"
assert_eq "9 control: a later close repairs it" "CLOSED:$id|already_gone" "$out"

section "9b: the last panes are the viewer and a bound helper"
last_window_server "$id"
helper="$(tm new-window -d -t "=A:" -P -F '#{pane_id}' "sleep 1000")"
tm set-option -p -t "$helper" @aitask_shadow_target "$VIEWER"
q_close "$id" "$VIEWER"
assert_eq "9b: the server exited" "gone" "$(tm has-session 2>/dev/null && echo alive || echo gone)"
assert_record "9b" "$id" ""

section "9b control: without the keepalive"
last_window_server "$id"
helper="$(tm new-window -d -t "=A:" -P -F '#{pane_id}' "sleep 1000")"
tm set-option -p -t "$helper" @aitask_shadow_target "$VIEWER"
q_close "$id" "$VIEWER" AITASKS_CLOSE_NO_KEEPALIVE=1
# NOT asserted, unlike case 9's control: here the server exits at the HELPER
# kill, after the viewer kill was already verified, and the store write that
# follows needs no tmux — whether the orphaned job lives long enough to commit
# is a race with the server's teardown. Reported, never a verdict.
if [ "$(record_field "$id" pane_id)" = "$VIEWER" ]; then
    echo "NOTE: 9b control reproduced the report (location left set)"
else
    echo "NOTE: 9b control: the orphaned job outlived the server this run (a race)"
fi
assert_eq "9b control: the server is gone either way" "gone" \
    "$(tm has-session 2>/dev/null && echo alive || echo gone)"
sleep 2

section "9c: a keepalive outlives no interrupted close"
tm kill-server 2>/dev/null; sleep 0.2
start_server
# The fixture session keeps a LOCAL destroy-unattached off before the globals
# go on, or the inherited `on` reaps it (round 15).
tm set-option -t "=A:" destroy-unattached off
out="$(close "$id")"     # repair the control's stale location
viewer="$(open_viewer "$id")"
tm kill-window -t "=A:home"
tm set-option -g remain-on-exit on
tm set-option -g destroy-unattached on
AITASKS_CLOSE_KEEPALIVE_SECS=2 paused close_keepalive_held \
    "$FROZEN_SH" close "$id" --expect-pane "$viewer"
killed="$PAUSED_PID"
assert_eq "9c: the keepalive exists while the close holds it" "1" \
    "$(tm list-sessions -F '#{session_name}' | grep -c '^_ait_close_')"
kill -KILL "$killed"; kill -CONT "$killed" 2>/dev/null; wait "$killed" 2>/dev/null
sleep 4
assert_eq "9c: the keepalive expired on its own" "0" \
    "$(tm list-sessions -F '#{session_name}' 2>/dev/null | grep -c '^_ait_close_')"
assert_eq "9c: the viewer's session is still there" "present" "$(gone "$viewer")"

section "9c control: a keepalive without the local remain-on-exit off"
tm new-session -d -s _ait_ctl -c / "sleep 2" \; \
    set-option -t "=_ait_ctl:" destroy-unattached off
sleep 4
assert_eq "9c control: it lingers as a dead-pane session" "1" \
    "$(tm list-sessions -F '#{session_name}' | grep -c '^_ait_ctl$')"

assert_counters_load
echo
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
if [[ "$FAIL" -eq 0 ]]; then
    echo "ALL TESTS PASSED"
else
    echo "SOME TESTS FAILED"
    exit 1
fi
