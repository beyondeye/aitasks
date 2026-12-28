#!/usr/bin/env bash
# tests/test_frozen_fleet_batch_live.sh — the F dialog's batched detached job
# (t2462_3) against a real tmux server.
#
# `tests/test_frozen_fleet_dialog.py` pins the argv the mixin builds. This file
# owns what only a real server answers: that tmux runs that argv — one
# `run-shell -b -t =<session>: '<cmd> ; <cmd>'` — with every argument arriving
# exactly as built. tmux FORMAT-EXPANDS a run-shell command before the shell
# sees it, so a `#I` in a session name or a script path would arrive as a
# window index unless the builder escapes `#` as `##`; the control row runs the
# same payload unescaped and must see the corruption, so the assertion is
# falsifiable.
#
# The coordinator is a STUB in a directory whose path holds a space and a `#`:
# it logs one argument per line, then its working directory, then a separator.
# The builder is the real `monitor_shared.frozen_detached_batch_args` (what
# both the drop and the batch dispatch), with `_FROZEN_SH` pointed at the stub.
#
# ISOLATED, NOT REFUSING: every tmux call below names the fixture's own socket.
#
# Cases
#   1  session `trial-#I`, two commands with `--session trial-#I`, a spaced
#      argument and a `%5` pane: both commands run, in order, with exact
#      arguments
#   1b the `-t =trial-#I:` target the builder passes unescaped resolves to that
#      session. `run-shell`'s target is optional in tmux — a missing one is
#      accepted and the job runs anyway, and a command-line client's job runs in
#      the CLIENT's cwd — so neither rc nor `$PWD` can show it. The job's own
#      format context does: `#{session_name}` expands against the target.
#      Control: a target naming no session does not expand to `trial-#I`
#   2  the single-command form (`drop <id>`) runs with exact arguments
#   3  control: the same payload WITHOUT the escape delivers `trial-<n>`
#
# Run: bash tests/test_frozen_fleet_batch_live.sh
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# Start from an empty read-only dir, never the invoking one.
# shellcheck source=lib/scratch_cwd.sh disable=SC1091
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

PY="$HOME/.aitask/venv/bin/python"
[[ -x "$PY" ]] || PY="$(command -v python3)"

FIXTURE_DIR="$(mktemp -d "${TMPDIR:-/tmp}/ait_fleet_live_XXXXXX")"
FIXTURE_DIR="$(cd "$FIXTURE_DIR" && pwd -P)"
SOCK="ait_fleet_live_$$"
SESSION='trial-#I'
STUB_DIR="$FIXTURE_DIR/stub dir #1"
LOG="$FIXTURE_DIR/calls.log"
mkdir -p "$STUB_DIR"

cleanup() {
    tmux -L "$SOCK" kill-server >/dev/null 2>&1 || true
    rm -rf "$FIXTURE_DIR"
}
trap cleanup EXIT

cat > "$STUB_DIR/aitask_frozen.sh" <<'EOF'
#!/usr/bin/env bash
{
    for a in "$@"; do printf 'ARG:%s\n' "$a"; done
    printf -- '--END--\n'
} >> "$FLEET_LIVE_LOG"
EOF
chmod +x "$STUB_DIR/aitask_frozen.sh"

# `new-session -s` format-expands the NAME too: `-s trial-#I` would create a
# session called `trial-`. `##` gives a session really named `trial-#I`.
tmux -L "$SOCK" -f /dev/null new-session -d -s "${SESSION//#/##}" \
    -c "$FIXTURE_DIR" -x 80 -y 24 "sleep 600"
assert_eq "0: the fixture session is really named trial-#I" "$SESSION" \
    "$(tmux -L "$SOCK" list-sessions -F '#{session_name}')"
tmux -L "$SOCK" set-environment -g FLEET_LIVE_LOG "$LOG"

# build_argv <escape:1|0> <argv-json> [session] — the run-shell argv,
# NUL-separated.
build_argv() {
    "$PY" - "$1" "$2" "$STUB_DIR/aitask_frozen.sh" "${3:-$SESSION}" <<'PYEOF'
import json, shlex, sys
from pathlib import Path
sys.path.insert(0, ".aitask-scripts")
sys.path.insert(0, ".aitask-scripts/lib")
from monitor import monitor_shared
escape, argvs, stub, session = sys.argv[1], json.loads(sys.argv[2]), sys.argv[3], sys.argv[4]
monitor_shared._FROZEN_SH = Path(stub)
argv = monitor_shared.frozen_detached_batch_args(session, argvs)
if escape == "0":   # the control: the same job, unescaped
    argv[4] = argv[4].replace("##", "#")
sys.stdout.write("\0".join(argv))
PYEOF
}

# run_job <escape> <argv-json> <expected commands> [session] — dispatch, then
# wait for the log. JOB_RC is tmux's own exit status for the dispatch.
JOB_RC=0
run_job() {
    local escape="$1" json="$2" want="$3" session="${4:-}" argv=() i
    : > "$LOG"
    mapfile -d '' argv < <(cd "$PROJECT_DIR" && build_argv "$escape" "$json" "$session")
    tmux -L "$SOCK" "${argv[@]}" 2>/dev/null
    JOB_RC=$?
    [[ "$JOB_RC" -eq 0 ]] || return 1
    for ((i = 0; i < 100; i++)); do
        [[ "$(grep -c -- '^--END--$' "$LOG" 2>/dev/null)" -ge "$want" ]] && return 0
        sleep 0.05
    done
    return 1
}

# --- 1: the batch, escaped -----------------------------------------------------
run_job 1 '[["reopen","aa11","--session","trial-#I"],["close","bb22","--expect-pane","%5","two words"]]' 2
assert_eq "1: tmux accepted the job" "0" "$JOB_RC"
expected="ARG:reopen
ARG:aa11
ARG:--session
ARG:trial-#I
--END--
ARG:close
ARG:bb22
ARG:--expect-pane
ARG:%5
ARG:two words
--END--"
assert_eq "1: both commands ran in order with exact arguments" "$expected" "$(cat "$LOG")"

# --- 1b: the target resolves to the session (format context), with a control ------
# target_session <target> — what `#{session_name}` expands to in a run-shell
# job aimed at <target>.
target_session() {
    local out="$FIXTURE_DIR/target.out" i
    rm -f "$out"
    tmux -L "$SOCK" run-shell -b -t "$1" \
        "printf '%s\\n' '#{session_name}' > '$out'" 2>/dev/null
    for ((i = 0; i < 100; i++)); do
        [[ -s "$out" ]] && break
        sleep 0.05
    done
    cat "$out" 2>/dev/null
}
assert_eq "1b: =trial-#I: resolves to the session" "$SESSION" \
    "$(target_session "=$SESSION:")"
other="$(target_session '=trial-#J:')"
if [[ "$other" == "$SESSION" ]]; then
    assert_eq "1b: control — a missing session must not resolve" "unresolved" "$other"
else
    assert_eq "1b: control — a missing session does not resolve" "ok" "ok"
fi

# --- 2: the single drop form -------------------------------------------------------
run_job 1 '[["drop","7f3a2c1d"]]' 1
assert_eq "2: single form" "ARG:drop
ARG:7f3a2c1d
--END--" "$(cat "$LOG")"

# --- 3: control — unescaped, tmux rewrites `#I` --------------------------------------
run_job 0 '[["reopen","aa11","--session","trial-#I"]]' 1
session_arg="$(sed -n '4p' "$LOG")"
assert_contains "3: control reached the stub" "ARG:trial-" "$session_arg"
if [[ "$session_arg" == "ARG:trial-#I" ]]; then
    assert_eq "3: control must corrupt #I (else the escape proves nothing)" \
        "corrupted" "intact"
else
    assert_eq "3: control corrupted #I as expected" "corrupted" "corrupted"
fi

echo ""
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]]
