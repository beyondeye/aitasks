#!/usr/bin/env bash
# test_multi_session_primitives.sh - Verify the discovery and cross-session
# focus primitives added in t634_1 for multi-session aitasks support.
#
# Covers:
#   * AitasksSession dataclass shape
#   * discover_aitasks_sessions() pane-cwd heuristic
#   * discover_aitasks_sessions() registry fallback (AITASKS_PROJECT_<sess>)
#   * discover_aitasks_sessions() excludes non-aitasks sessions
#   * switch_to_pane_anywhere() call ordering (mock-based)
#   * switch_to_pane_anywhere() returns False cleanly on tmux error
#   * switch_client_to_pane() — the guarded jump's argv and outcome grammar (t2349)
#
# Run: bash tests/test_multi_session_primitives.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

# Shared assertion helpers (see tests/lib/asserts.sh).
# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
LIB_DIR="$PROJECT_DIR/.aitask-scripts/lib"

# Resolve the framework interpreter (prefers the aitask venv, which has the
# yaml dependency agent_launch_utils pulls in) instead of bare python3 (t935).
# shellcheck source=../.aitask-scripts/lib/python_resolve.sh
source "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh"
PY="$(require_ait_python)"

# shellcheck source=lib/tmux_isolation.sh
. "$SCRIPT_DIR/lib/tmux_isolation.sh"
require_isolated_tmux

PASS=0
FAIL=0
TOTAL=0

# --- Tier 1: Python helpers (always run) ---

out=$(PYTHONPATH="$LIB_DIR" "$PY" -c "
import inspect
import agent_launch_utils as u
from dataclasses import fields

f = {fld.name for fld in fields(u.AitasksSession)}
print('FIELDS:' + ','.join(sorted(f)))
print('FROZEN:' + str(u.AitasksSession.__dataclass_params__.frozen))
print('DISCOVER_CALLABLE:' + str(callable(u.discover_aitasks_sessions)))
print('SWITCH_CALLABLE:' + str(callable(u.switch_to_pane_anywhere)))
# Signature sanity: one positional pane id, plus the optional keyword-only
# client to move (t2338).
print('SWITCH_PARAMS:' + ','.join(inspect.signature(u.switch_to_pane_anywhere).parameters))
")
mapfile -t lines <<<"$out"
assert_eq "AitasksSession fields" "FIELDS:default_session_problem,is_live,is_stale,project_group,project_name,project_root,session" "${lines[0]:-}"
assert_eq "AitasksSession is frozen" "FROZEN:True" "${lines[1]:-}"
assert_eq "discover_aitasks_sessions callable" "DISCOVER_CALLABLE:True" "${lines[2]:-}"
assert_eq "switch_to_pane_anywhere callable" "SWITCH_CALLABLE:True" "${lines[3]:-}"
assert_eq "switch_to_pane_anywhere signature" "SWITCH_PARAMS:pane_id,client" "${lines[4]:-}"

# --- Tier 1b: switch_to_pane_anywhere call ordering (mock-based, no tmux) ---

out=$(PYTHONPATH="$LIB_DIR" "$PY" <<'PY'
import subprocess
from unittest.mock import patch, MagicMock
import agent_launch_utils as u

calls = []

def fake_run(cmd, *args, **kwargs):
    calls.append(cmd)
    result = MagicMock()
    result.returncode = 0
    # display-message calls read the format string from position 4.
    if len(cmd) >= 4 and cmd[1:3] == ["-u", "display-message"]:
        fmt = cmd[-1]
        if fmt == "#{session_name}":
            result.stdout = "mysess\n"
        elif fmt == "#{window_index}":
            result.stdout = "2\n"
        else:
            result.stdout = ""
    else:
        result.stdout = ""
    return result

with patch.object(subprocess, "run", side_effect=fake_run):
    ok = u.switch_to_pane_anywhere("%42")

print("OK:" + str(ok))
print("NCALLS:" + str(len(calls)))
print("CMD0:" + " ".join(calls[0][1:]) if calls else "CMD0:")
print("CMD1:" + " ".join(calls[1][1:]) if len(calls) > 1 else "CMD1:")
print("CMD2:" + " ".join(calls[2][1:]) if len(calls) > 2 else "CMD2:")
print("CMD3:" + " ".join(calls[3][1:]) if len(calls) > 3 else "CMD3:")
print("CMD4:" + " ".join(calls[4][1:]) if len(calls) > 4 else "CMD4:")
PY
)
mapfile -t lines <<<"$out"
assert_eq "switch_to_pane_anywhere returns True on happy path" "OK:True" "${lines[0]:-}"
assert_eq "issues 5 tmux calls"                                 "NCALLS:5" "${lines[1]:-}"
assert_contains "call 0 is display-message session"  "display-message -p -t %42 #{session_name}" "${lines[2]:-}"
assert_contains "call 1 is display-message window"   "display-message -p -t %42 #{window_index}" "${lines[3]:-}"
assert_contains "call 2 is switch-client"            "switch-client -t =mysess" "${lines[4]:-}"
assert_contains "call 3 is select-window"            "select-window -t =mysess:2" "${lines[5]:-}"
assert_contains "call 4 is select-pane"              "select-pane -t %42" "${lines[6]:-}"

# With a client, switch-client names it (-c) and the rest is unchanged (t2338).
out=$(PYTHONPATH="$LIB_DIR" "$PY" <<'PY'
import subprocess
from unittest.mock import patch, MagicMock
import agent_launch_utils as u

calls = []

def fake_run(cmd, *args, **kwargs):
    calls.append(cmd)
    result = MagicMock()
    result.returncode = 0
    fmt = cmd[-1] if cmd[1:3] == ["-u", "display-message"] else ""
    result.stdout = {"#{session_name}": "mysess\n", "#{window_index}": "2\n"}.get(fmt, "")
    return result

with patch.object(subprocess, "run", side_effect=fake_run):
    ok = u.switch_to_pane_anywhere("%42", client="/dev/pts/7")
print("OK:" + str(ok))
print("CMD2:" + " ".join(calls[2][1:]))
print("CMD3:" + " ".join(calls[3][1:]))
PY
)
mapfile -t lines <<<"$out"
assert_eq "switch_to_pane_anywhere(client=) returns True" "OK:True" "${lines[0]:-}"
assert_contains "call 2 names the client" "switch-client -c /dev/pts/7 -t =mysess" "${lines[1]:-}"
assert_contains "call 3 is still select-window" "select-window -t =mysess:2" "${lines[2]:-}"

# switch_to_pane_anywhere returns False cleanly when tmux is unavailable.
out=$(PYTHONPATH="$LIB_DIR" "$PY" <<'PY'
import subprocess
from unittest.mock import patch
import agent_launch_utils as u

with patch.object(subprocess, "run", side_effect=FileNotFoundError("tmux")):
    print("OK:" + str(u.switch_to_pane_anywhere("%0")))
PY
)
assert_eq "switch_to_pane_anywhere returns False when tmux missing" "OK:False" "$out"

# --- Tier 1c: switch_client_to_pane — the guarded jump (t2349, mock-based) ---
# One id read, then ONE if-shell per stage: the client loop (an EXACT match —
# a 3.3a tmux expands the unknown L: to a truthy literal), then, only after an
# empty ABSENT: probe, the resolved-client check. Each branch switches with one
# full-target switch-client. The exit status decides failure first.

out=$(PYTHONPATH="$LIB_DIR" "$PY" <<'PY'
import subprocess
from unittest.mock import patch, MagicMock
import agent_launch_utils as u

VERBS = ("display-message", "if-shell", "switch-client", "select-window",
         "select-pane")


def run(answers, pane="%42", client="/dev/pts/7", pid="5150"):
    """Drive the helper with canned (rc, stdout) answers; -> (result, calls)."""
    calls, queue = [], list(answers)

    def fake(cmd, *a, **k):
        i = next(n for n, w in enumerate(cmd) if w in VERBS)
        calls.append(cmd[i:])
        rc, out = queue.pop(0) if queue else (1, "")
        res = MagicMock()
        res.returncode, res.stdout = rc, out
        return res
    with patch.object(subprocess, "run", side_effect=fake):
        return u.switch_client_to_pane(pane, client=client, client_pid=pid), calls


IDS = (0, "$3\t@5\n")
res, calls = run([IDS, (0, "MOVED\n")])
print("A_MOVED:" + res)
print("A_NCALLS:" + str(len(calls)))
print("A_IDREAD:" + " ".join(calls[0]))
a = calls[1]
print("A_HEAD:" + " ".join(a[:4]))
print("A_COND_EXACT:" + str(a[4].startswith("#{==:#{L:") and a[4].endswith(",1}")))
print("A_COND_IDENT:" + str("#{==:#{client_name},/dev/pts/7}" in a[4]
                            and "#{==:#{client_pid},5150}" in a[4]))
print("A_THEN:" + a[5])
print("A_ELSE:" + a[6])

res, calls = run([IDS, (0, "ABSENT:1\n")])
print("A_ABSENT:" + res + ":" + str(len(calls)))
# The 3.3a literal can never reach the else branch as truthy, but if it did,
# it is still not a move.
res, calls = run([IDS, (0, "ABSENT:L:1\n")])
print("A_LITERAL:" + res)
res, calls = run([IDS, (0, "ABSENT:\n"), (0, "MOVED\n")])
print("B_MOVED:" + res + ":" + str(len(calls)))
b = calls[2]
print("B_HEAD:" + " ".join(b[:4]))
print("B_COND:" + str(b[4] == u._client_identity_condition("/dev/pts/7", "5150")))
print("B_THEN_SAME:" + str(b[5] == a[5]))
print("B_ELSE:" + b[6])
res, _ = run([IDS, (0, "ABSENT:\n"), (0, "SKIPPED:/dev/pts/9\n")])
print("B_SKIPPED:" + res)
res, _ = run([IDS, (0, "ABSENT:\n"), (0, "SKIPPED:\n")])
print("B_NOCLIENT:" + res)

# The exit status first: MOVED printed by a failing dispatch is a failure.
res, _ = run([IDS, (1, "MOVED\n")])
print("A_RC_FIRST:" + res)
res, _ = run([IDS, (0, "ABSENT:\n"), (1, "MOVED\n")])
print("B_RC_FIRST:" + res)
for label, answer in (("A_EMPTY", (0, "")), ("A_GARBAGE", (0, "huh\n")),
                      ("A_TWO", (0, "ABSENT:1\nMOVED\n"))):
    print(label + ":" + run([IDS, answer])[0])
res, _ = run([IDS, (0, "ABSENT:\n"), (0, "")])
print("B_EMPTY:" + res)
for label, ids in (("IDS_RC", (1, "")), ("IDS_BAD", (0, "x\t@5\n")),
                   ("IDS_SHORT", (0, "$3\n"))):
    res, calls = run([ids])
    print(label + ":" + res + ":" + str(len(calls)))

# Unsafe values are never spliced: skipped (name/pid) or failed (pane), and
# no tmux call at all.
for name, pid in (("/dev/pts/1,x", "5150"), ("a'b", "5150"), ("#{x}", "5150"),
                  ("/dev/pts/7", "1a"), ("", "5150"), ("/dev/pts/7", "")):
    res, calls = run([IDS, (0, "MOVED\n")], client=name, pid=pid)
    print("UNSAFE:" + res + ":" + str(len(calls)))
res, calls = run([IDS, (0, "MOVED\n")], pane="=s:1")
print("BADPANE:" + res + ":" + str(len(calls)))
PY
)
mapfile -t lines <<<"$out"
assert_eq "jump: stage A move" "A_MOVED:moved" "${lines[0]:-}"
assert_eq "jump: id read + one dispatch" "A_NCALLS:2" "${lines[1]:-}"
assert_contains "jump: reads the destination ids" \
    "display-message -p -t %42 #{session_id}	#{window_id}" "${lines[2]:-}"
assert_eq "jump: stage A is one if-shell -F on the pane" "A_HEAD:if-shell -F -t %42" "${lines[3]:-}"
assert_eq "jump: stage A condition is an exact match" "A_COND_EXACT:True" "${lines[4]:-}"
assert_eq "jump: the condition names client and pid" "A_COND_IDENT:True" "${lines[5]:-}"
assert_eq "jump: one full-target switch, then MOVED" \
    "A_THEN:switch-client -c '/dev/pts/7' -t '\$3:@5.%42' ; display-message -p MOVED" "${lines[6]:-}"
assert_eq "jump: stage A else is the L: probe" "A_ELSE:display-message -p 'ABSENT:#{L:1}'" "${lines[7]:-}"
assert_eq "jump: absent stops at stage A" "A_ABSENT:absent:2" "${lines[8]:-}"
assert_eq "jump: a literal L: answer is never a move" "A_LITERAL:absent" "${lines[9]:-}"
assert_eq "jump: empty probe -> stage B, moved" "B_MOVED:moved:3" "${lines[10]:-}"
assert_eq "jump: stage B is one if-shell -F on the pane" "B_HEAD:if-shell -F -t %42" "${lines[11]:-}"
assert_eq "jump: stage B tests the resolved client's identity" "B_COND:True" "${lines[12]:-}"
assert_eq "jump: stage B switches the same way" "B_THEN_SAME:True" "${lines[13]:-}"
assert_eq "jump: stage B else names the resolved client" \
    "B_ELSE:display-message -p 'SKIPPED:#{client_name}'" "${lines[14]:-}"
assert_eq "jump: another resolved client -> skipped" "B_SKIPPED:skipped" "${lines[15]:-}"
assert_eq "jump: no resolved client -> absent" "B_NOCLIENT:absent" "${lines[16]:-}"
assert_eq "jump: stage A nonzero exit fails even with MOVED" "A_RC_FIRST:failed" "${lines[17]:-}"
assert_eq "jump: stage B nonzero exit fails even with MOVED" "B_RC_FIRST:failed" "${lines[18]:-}"
assert_eq "jump: empty stage A answer fails" "A_EMPTY:failed" "${lines[19]:-}"
assert_eq "jump: garbage stage A answer fails" "A_GARBAGE:failed" "${lines[20]:-}"
assert_eq "jump: a two-line answer fails" "A_TWO:failed" "${lines[21]:-}"
assert_eq "jump: empty stage B answer fails" "B_EMPTY:failed" "${lines[22]:-}"
assert_eq "jump: unreadable ids fail before any dispatch" "IDS_RC:failed:1" "${lines[23]:-}"
assert_eq "jump: malformed session id fails" "IDS_BAD:failed:1" "${lines[24]:-}"
assert_eq "jump: a short id answer fails" "IDS_SHORT:failed:1" "${lines[25]:-}"
for i in 26 27 28 29 30 31; do
    assert_eq "jump: unsafe name/pid #$((i - 25)) is skipped, no call" "UNSAFE:skipped:0" "${lines[$i]:-}"
done
assert_eq "jump: malformed pane fails, no call" "BADPANE:failed:0" "${lines[32]:-}"

# --- Tier 2: Real tmux behavior (skip cleanly if tmux missing or unusable) ---

if ! command -v tmux >/dev/null 2>&1; then
    echo "SKIP: tmux not installed — skipping runtime assertions"
else
    TEST_TMUX_DIR=$(mktemp -d "${TMPDIR:-/tmp}/ait_multisess_test_XXXXXX")
    export TMUX_TMPDIR="$TEST_TMUX_DIR"
    # Unset TMUX so nested invocations don't refuse.
    unset TMUX

    FAKE_PROJ=$(mktemp -d "${TMPDIR:-/tmp}/ait_fake_proj_XXXXXX")
    # Canonicalize: macOS TMPDIR has a trailing slash (so mktemp leaves
    # a `//`) and tmux's pane_current_path resolves /var/folders to
    # /private/var/folders. `cd && pwd -P` collapses both so the expected
    # value matches what discover_aitasks_sessions() returns.
    FAKE_PROJ=$(cd "$FAKE_PROJ" && pwd -P)
    mkdir -p "$FAKE_PROJ/aitasks/metadata"
    : > "$FAKE_PROJ/aitasks/metadata/project_config.yaml"

    PFX_A="aittest_${$}_a"
    PFX_B="aittest_${$}_b"

    # shellcheck disable=SC2329  # invoked via trap
    cleanup() {
        tmux kill-server 2>/dev/null || true
        rm -rf "$TEST_TMUX_DIR" "$FAKE_PROJ"
    }
    trap cleanup EXIT

    if ! tmux new-session -d -s "$PFX_A" -c "$FAKE_PROJ" -n stub 'sleep 300' 2>/dev/null; then
        echo "SKIP: could not start test tmux session — skipping runtime assertions"
    else
        # Start a non-aitasks session rooted in /tmp (no aitasks metadata).
        tmux new-session -d -s "$PFX_B" -c /tmp -n stub 'sleep 300'

        # Case 1: Pane-cwd walk-up detects PFX_A; PFX_B is excluded.
        out=$(TMUX_TMPDIR="$TEST_TMUX_DIR" PYTHONPATH="$LIB_DIR" "$PY" -c "
import agent_launch_utils as u
sessions = u.discover_aitasks_sessions()
for s in sessions:
    print('SESSION:' + s.session + ':' + str(s.project_root) + ':' + s.project_name)
print('COUNT:' + str(len(sessions)))
")
        assert_contains "discover_aitasks_sessions finds PFX_A via pane cwd" \
            "SESSION:${PFX_A}:${FAKE_PROJ}:$(basename "$FAKE_PROJ")" \
            "$out"
        assert_contains "non-aitasks session PFX_B is excluded" \
            "COUNT:1" \
            "$out"
        # Defensively ensure PFX_B is NOT in the output.
        if [[ "$out" == *"SESSION:${PFX_B}"* ]]; then
            FAIL=$((FAIL + 1))
            TOTAL=$((TOTAL + 1))
            echo "FAIL: non-aitasks session PFX_B leaked into discovery output"
        else
            PASS=$((PASS + 1))
            TOTAL=$((TOTAL + 1))
        fi

        # Case 2: Registry fallback — register PFX_B as aitasks-like.
        tmux set-environment -g "AITASKS_PROJECT_${PFX_B}" "$FAKE_PROJ"

        out=$(TMUX_TMPDIR="$TEST_TMUX_DIR" PYTHONPATH="$LIB_DIR" "$PY" -c "
import agent_launch_utils as u
sessions = u.discover_aitasks_sessions()
for s in sessions:
    print('SESSION:' + s.session + ':' + str(s.project_root))
print('COUNT:' + str(len(sessions)))
")
        assert_contains "registry fallback discovers PFX_B" \
            "SESSION:${PFX_B}:${FAKE_PROJ}" \
            "$out"
        assert_contains "both sessions now discovered" "COUNT:2" "$out"

        # Case 3: Sorted by session name (PFX_A < PFX_B lexicographically).
        first_line=$(TMUX_TMPDIR="$TEST_TMUX_DIR" PYTHONPATH="$LIB_DIR" "$PY" -c "
import agent_launch_utils as u
print(u.discover_aitasks_sessions()[0].session)
")
        assert_eq "discovery result sorted by session name" "$PFX_A" "$first_line"

        # Case 4: Registry entry pointing at a non-aitasks path is ignored.
        tmux set-environment -g -u "AITASKS_PROJECT_${PFX_B}"
        BOGUS_DIR=$(mktemp -d "${TMPDIR:-/tmp}/ait_bogus_XXXXXX")
        tmux set-environment -g "AITASKS_PROJECT_${PFX_B}" "$BOGUS_DIR"

        out=$(TMUX_TMPDIR="$TEST_TMUX_DIR" PYTHONPATH="$LIB_DIR" "$PY" -c "
import agent_launch_utils as u
sessions = u.discover_aitasks_sessions()
print('COUNT:' + str(len(sessions)))
")
        assert_contains "bogus registry value doesn't resurrect non-aitasks session" \
            "COUNT:1" "$out"
        rm -rf "$BOGUS_DIR"
    fi
fi

echo
echo "Results: $PASS/$TOTAL passed, $FAIL failed"
if [[ $FAIL -eq 0 ]]; then
    exit 0
else
    exit 1
fi
