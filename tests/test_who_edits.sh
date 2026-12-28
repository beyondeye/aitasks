#!/usr/bin/env bash
# test_who_edits.sh - edit capture and `ait who-edits` through the real commands.
#
# The real hook script, dispatcher and lock script, a local bare remote, and an
# agent that is a copy of bash named `claude`. Covers what the in-process tests
# (tests/test_edit_observations.py) cannot: hook exit status and output, that a
# lookup writes nothing and stays offline, --fetch against a stale tracking ref,
# and a partial clone.
#
# Run: bash tests/test_who_edits.sh

set -uo pipefail

PASS=0; FAIL=0
# shellcheck disable=SC2034  # mutated by the sourced asserts.sh helpers
TOTAL=0
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Start from an empty read-only dir, never the invoking one.
# shellcheck source=lib/scratch_cwd.sh disable=SC1091
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd
# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
# shellcheck source=lib/framework_copy.sh
. "$PROJECT_DIR/tests/lib/framework_copy.sh"
# shellcheck source=lib/run_tmpdir.sh
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"
if [[ ! -r /proc/self/stat ]]; then
    echo "SKIP: a task name needs process identity from /proc"
    exit 0
fi
run_tmpdir_init test_who_edits
trap run_tmpdir_cleanup EXIT
# The lock script works on the repository of the current directory, and pushes.
# Leave the real one now, so that a missing `cd` below can only fail.
cd "$RUN_TMPDIR" || exit 1
export GIT_CEILING_DIRECTORIES="$RUN_TMPDIR"

PY="$(python3 -c 'import sys; print(sys.executable)')"
export AIT_PYTHON="$PY" HOME="$RUN_TMPDIR/home" PYTHONDONTWRITEBYTECODE=1
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.invalid
export GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.invalid
export AITASKS_AGENT_SESSIONS_FILE="$RUN_TMPDIR/sessions.json"
unset AIT_EDIT_CAPTURE AIT_INTEGRATION_PREVIEW TMUX TMUX_PANE
# A real update check would show up as this file and as a curl call.
mkdir -p "$HOME/.aitask" "$RUN_TMPDIR/bin"
printf '#!/bin/sh\necho curl >>"%s/net.log"\n' "$RUN_TMPDIR" >"$RUN_TMPDIR/bin/curl"
chmod +x "$RUN_TMPDIR/bin/curl"
export PATH="$RUN_TMPDIR/bin:$PATH"

R="$RUN_TMPDIR/proj"
O="$RUN_TMPDIR/origin.git"
git init -q --bare -b main "$O"
git -C "$O" config uploadpack.allowFilter true
git -C "$O" config uploadpack.allowAnySHA1InWant true
mkdir -p "$R/src" "$R/.claude"
git -C "$R" init -q -b main
git -C "$R" remote add origin "$O"
copy_framework_tree "$PROJECT_DIR/.aitask-scripts" "$R/.aitask-scripts"
cp "$PROJECT_DIR/ait" "$R/ait"
cp "$R/.aitask-scripts/lib/claude_edit_hook.json" "$R/.claude/settings.json"
printf '/aitasks/\n/aiplans/\naiwork/\n.aitask-gates/\n' >"$R/.gitignore"
echo seed >"$R/src/a.py"
git -C "$R" add -A
git -C "$R" commit -qm init
git -C "$R" push -q origin main
mkdir -p "$R/aitasks/metadata" "$R/aiplans"
locks() { (cd "$1" && shift && ./.aitask-scripts/aitask_lock.sh "$@") >/dev/null 2>&1; }
locks "$R" --init

# --- an agent that waits for orders -------------------------------------------
cp "$(command -v bash)" "$RUN_TMPDIR/claude"
mkfifo "$RUN_TMPDIR/orders"
# shellcheck disable=SC2016  # expands in the agent
"$RUN_TMPDIR/claude" -c 'while read -r cmd; do bash "$cmd"; done; :' <"$RUN_TMPDIR/orders" &
AGENT=$!
exec 7>"$RUN_TMPDIR/orders"

# as_agent <command...> - run it as a child of the agent; sets RC, OUT, ERR
as_agent() {
    local t="$RUN_TMPDIR/order"
    rm -f "$t.rc"
    { printf 'cd %q\n' "$R"
      printf '%q ' "$@"
      printf '<%q >%q 2>%q\necho $? >%q; mv %q %q\n' \
          "$t.in" "$t.out" "$t.err" "$t.tmp" "$t.tmp" "$t.rc"; } >"$t"
    echo "$t" >&7
    local i
    for ((i = 0; i < 400; i++)); do [[ -e "$t.rc" ]] && break; sleep 0.05; done
    RC="$(cat "$t.rc" 2>/dev/null)"; OUT="$(cat "$t.out")"; ERR="$(cat "$t.err")"
}
payload() {
    printf '{"hook_event_name":"PostToolUse","tool_name":"Edit","session_id":"%s","tool_input":{"file_path":"%s"}}' \
        "${2:-session-one}" "$1" >"$RUN_TMPDIR/order.in"
}
# edit <absolute path> [session] - change the file, then run the real hook
edit() { echo "line $RANDOM" >>"$1"; payload "$@"; as_agent "$R/.aitask-scripts/aitask_edit_hook.sh"; }
lock() { locks "$R" --lock "$1" --email t@example.invalid; }
unlock() { locks "$R" --unlock "$1"; }
session() {
    printf '{"version":1,"sessions":[{"id":"0000000a","root":"%s","window":"w","task_id":"%s","codeagent_session_id":"session-one"}]}' \
        "$R" "$1" >"$AITASKS_AGENT_SESSIONS_FILE"
}
who() { OUT="$(cd "$R/src" && ../ait who-edits "$@" 2>&1)"; RC=$?; }
export AIT_AGENT_PID="$AGENT"

echo "=== a real edit ==="
lock 42; session 42
sleep 1.1   # an answer needs the lock and the edit in different seconds
edit "$R/src/a.py"
assert_eq "hook: exit 0, silent" "0||" "$RC|$OUT|$ERR"
sleep 1.1
who -- a.py
assert_contains_re "offline: probable" 't42 +probably +Claude Code, session session-, .*still running' "$OUT"
assert_contains "offline: says why" "reason: remote locks not checked (use --fetch)" "$OUT"
assert_contains "git state is separate" "Git now:  modified, not staged" "$OUT"
who --fetch -- a.py
assert_contains_re "with --fetch: confirmed" 't42 +confirmed +Claude Code' "$OUT"
git -C "$R" commit -qam all
who --fetch -- a.py
assert_contains_re "still there after a full commit" 't42 +confirmed' "$OUT"
assert_contains "and the file is clean" "Git now:  no uncommitted change" "$OUT"

echo "=== task switch in one session ==="
unlock 42; lock 43; session 43
sleep 1.1
edit "$R/src/b.py"
sleep 1.1
who --fetch -- b.py
assert_contains_re "the new task" 't43 +confirmed' "$OUT"
who --fetch -- a.py
assert_contains_re "the old edit keeps the old task" 't42 +confirmed' "$OUT"

echo "=== damaged records beside a good one ==="
"$PY" - "$R" "$PROJECT_DIR/.aitask-scripts/lib" <<'PY'
import copy, json, pathlib, sys
sys.path.insert(0, sys.argv[2])
import edit_observations as eo
folder = pathlib.Path(sys.argv[1], ".aitask-gates/42/claims")
(good,) = folder.glob("observed-*.json")
good = json.loads(good.read_text())
def add(name, session, agent="claudecode", **entry):
    d = copy.deepcopy(good)
    d.update(session=session, agent=agent)
    for e in d["paths"].values():
        e.update(entry)
    (folder / (name or eo.record_name(agent, session, d["checkout"]))).write_text(json.dumps(d))
add("observed-%s-%s.json" % ("a" * 12, "b" * 12), "\ud800")
add(None, "bad-start", start="5\0")
add(None, "bad-agent", agent="codex")
add(None, "bad-tool", tool="Bash")
PY
for flag in "" --fetch; do
    # shellcheck disable=SC2086  # an empty flag is no argument
    who $flag -- a.py
    assert_eq "answers${flag:+ with $flag}" "0" "$RC"
    assert_eq "only the good edit is shown${flag:+ with $flag}" "1" "$(grep -c 'Claude Code, session' <<<"$OUT")"
    assert_eq "the four others are named${flag:+ with $flag}" "4" "$(grep -c '42/observed-.*invalid_record:' <<<"$OUT")"
done
assert_contains_re "and it is still confirmed" 't42 +confirmed' "$OUT"
"$PY" - "$R" <<'PY'
import json, pathlib, sys
for p in pathlib.Path(sys.argv[1], ".aitask-gates/42/claims").glob("observed-*.json"):
    if json.loads(p.read_text())["session"] != "session-one":
        p.unlink()
PY

echo "=== hook failures never reach the agent ==="
HOOK="$R/.aitask-scripts/aitask_edit_hook.sh"
count() { find "$R/.aitask-gates" -name 'observed-*.json' -exec cat {} + | cksum; }
before="$(count)"
echo '{' >"$RUN_TMPDIR/order.in"; as_agent "$HOOK"
assert_eq "bad JSON: exit 0, no stdout" "0|" "$RC|$OUT"
assert_contains "bad JSON: one line on stderr" "was not recorded" "$ERR"
payload "$R/src/b.py"; as_agent env AIT_EDIT_CAPTURE=0 "$HOOK"
assert_eq "switched off: silent" "0||" "$RC|$OUT|$ERR"
rec="$(find "$R/.aitask-gates/43/claims" -name 'observed-*.json')"
payload "$R/src/b.py"
as_agent flock "$(dirname "$rec")/.$(basename "$rec").lock" "$HOOK"
assert_eq "busy store: exit 0, no stdout" "0|" "$RC|$OUT"
assert_contains "busy store: said so" "ClaimStoreBusy" "$ERR"
assert_eq "none of them changed a record" "$before" "$(count)"
cp "$rec" "$RUN_TMPDIR/good"; echo 'null' >"$rec"
payload "$R/src/b.py"; as_agent "$HOOK"
assert_eq "damaged record: exit 0, kept" "0||null" "$RC|$OUT|$(cat "$rec")"
who -- b.py
assert_contains "damaged record: reported" "Could not be read" "$OUT"
cp "$RUN_TMPDIR/good" "$rec"

echo "=== a lookup writes nothing and stays offline ==="
state() {
    { (cd "$R" && find .git .aitask-gates -type f -not -name '*.lock' -print0 | sort -z | xargs -0 cksum)
      ls -A "$HOME/.aitask"; cat "$RUN_TMPDIR/net.log" 2>/dev/null; } | cksum
}
git -C "$R" config core.logAllRefUpdates true
touch "$R/src/a.py"   # stale stat data that a plain status would write back
before="$(state)"
who -- a.py; who -- b.py; who -- missing.py
sleep 0.3
assert_eq "offline lookup changes no file" "$before" "$(state)"

echo "=== --fetch against a stale tracking ref ==="
git clone -q "$O" "$RUN_TMPDIR/two" 2>/dev/null
copy_framework_tree "$PROJECT_DIR/.aitask-scripts" "$RUN_TMPDIR/two/.aitask-scripts"
locks "$RUN_TMPDIR/two" --unlock 43
sleep 1.1
edit "$R/src/c.py"
sleep 1.1
who -- c.py
assert_contains_re "offline: at most probable" 't43 +probably' "$OUT"
refs="$(git -C "$R" for-each-ref; cksum "$R/.git/index"; ls "$R/.git"; count)"
who --fetch -- c.py
assert_not_contains "released elsewhere: never named" "t43" "$OUT"
assert_contains "it is an edit without a task" "no task" "$OUT"
assert_eq "--fetch moves no ref, index or record" "$refs" \
    "$(git -C "$R" for-each-ref; cksum "$R/.git/index"; ls "$R/.git"; count)"
git -C "$R" remote set-url origin "$RUN_TMPDIR/gone.git"
who --fetch -- a.py
assert_contains_re "remote unreachable: at most probable" 't42 +probably' "$OUT"
assert_contains "and it says so" "the remote could not be read" "$OUT"
git -C "$R" remote set-url origin "$O"

echo "=== the update check ==="
assert_file_not_exists "no lookup asked the network" "$RUN_TMPDIR/net.log"

echo "=== usage ==="
who; assert_eq "no path: exit 2" "2" "$RC"
who -- a.py b.py; assert_eq "two paths: exit 2" "2" "$RC"
who -- .; assert_eq "a directory: exit 2" "2" "$RC"
who -- /etc/hosts; assert_eq "outside the repository: exit 2" "2" "$RC"
who --nope a.py; assert_eq "unknown option: exit 2" "2" "$RC"

echo "=== a partial clone ==="
exec 7>&-
wait "$AGENT" 2>/dev/null
git clone -q --no-checkout --filter=blob:none "file://$O" "$RUN_TMPDIR/part" 2>/dev/null
P="$RUN_TMPDIR/part"
git -C "$P" checkout -q main
printf '#!/bin/sh\necho contact >>"%s/up.log"\nexec git-upload-pack "$@"\n' "$RUN_TMPDIR" >"$RUN_TMPDIR/up.sh"
chmod +x "$RUN_TMPDIR/up.sh"
git -C "$P" config remote.origin.uploadpack "$RUN_TMPDIR/up.sh"
cp -R "$R/.aitask-gates" "$P/.aitask-gates"
mkdir -p "$P/aitasks/metadata" "$P/aiplans"
"$PY" - "$P" "$R" <<'PY'
import json, os, pathlib, sys
sys.path.insert(0, sys.argv[1] + "/.aitask-scripts/lib")
import edit_observations as eo
for p in list(pathlib.Path(sys.argv[1], ".aitask-gates").rglob("observed-*.json")):
    d = json.loads(p.read_text()); d["checkout"] = sys.argv[1]
    p.unlink()
    p.with_name(eo.record_name(d["agent"], d["session"], d["checkout"])).write_text(json.dumps(d))
PY
git -C "$P" worktree add -q -b aitask/t60_x "$P/aiwork/t60_x" 2>/dev/null
rm -f "$RUN_TMPDIR/up.log"
objects() { find "$P/.git/objects" -type f | sort | cksum; }
partial() {
    local desc="$1"
    OUT="$(cd "$P" && ./ait who-edits -- src/a.py 2>&1)"
    assert_contains_re "$desc: the stored lock is the fallback" 't42 +probably' "$OUT"
    assert_contains "$desc: missing history is said" "the lock history could not be read" "$OUT"
    payload "$P/src/a.py"
    "$P/.aitask-scripts/aitask_edit_hook.sh" <"$RUN_TMPDIR/order.in" 2>/dev/null
    payload "$P/aiwork/t60_x/src/a.py"   # reaches the worktree and integration helpers
    "$P/.aitask-scripts/aitask_edit_hook.sh" <"$RUN_TMPDIR/order.in" 2>/dev/null
    assert_eq "$desc: no object is added" "$before" "$(objects)"
    assert_file_not_exists "$desc: the remote is not contacted" "$RUN_TMPDIR/up.log"
}
before="$(objects)"
partial "partial clone"
# An older Git knows only the protocol list.
sed -i.bak 's/"GIT_NO_LAZY_FETCH": "1", //' "$P/.aitask-scripts/lib/edit_observations.py"
assert_not_contains "control: the newer switch is gone" '"GIT_NO_LAZY_FETCH"' \
    "$(cat "$P/.aitask-scripts/lib/edit_observations.py")"
partial "partial clone, older Git"
mv "$P/.aitask-scripts/lib/edit_observations.py.bak" "$P/.aitask-scripts/lib/edit_observations.py"
OUT="$(cd "$P" && ./ait who-edits --fetch -- src/a.py 2>&1)"
assert_contains_re "--fetch may read the missing locks" 't42 +confirmed' "$OUT"
assert_file_exists "control: the log sees contact" "$RUN_TMPDIR/up.log"

echo "=== a Codex patch through the installed command ==="
cp "$(command -v bash)" "$RUN_TMPDIR/codex"
mkfifo "$RUN_TMPDIR/codex_orders"
# shellcheck disable=SC2016  # expands in the agent
"$RUN_TMPDIR/codex" -c 'while read -r cmd; do bash "$cmd"; done; :' <"$RUN_TMPDIR/codex_orders" &
exec 7>&-
AGENT=$!
exec 7>"$RUN_TMPDIR/codex_orders"
export AIT_AGENT_PID="$AGENT"
if ! "$PY" -c 'import tomllib' 2>/dev/null; then
    echo "SKIP: no Python with a TOML parser"
else
    mkdir -p "$R/.codex"; : >"$R/.codex/config.toml"
    "$PY" "$R/.aitask-scripts/lib/codex_edit_hook.py" install "$R" >"$RUN_TMPDIR/config"
    cp "$RUN_TMPDIR/config" "$R/.codex/config.toml"
    CMD="$("$PY" -c 'import sys,tomllib; print(tomllib.load(open(sys.argv[1],"rb"))["hooks"]["PostToolUse"][0]["hooks"][0]["command"])' "$R/.codex/config.toml")"
    # codex <file...> - one event from src/, run as Codex runs it: sh -c in the session's directory
    codex() {
        "$PY" - "$R/src" "$@" >"$RUN_TMPDIR/order.in" <<'PY'
import json, sys
body = "".join("*** Update File: %s\n@@\n-a\n+b\n" % f for f in sys.argv[2:])
print(json.dumps({"hook_event_name": "PostToolUse", "tool_name": "apply_patch",
    "session_id": "019a0000-0000-7000-8000-0000c0dec0de", "cwd": sys.argv[1],
    "tool_target_is_remote": False,
    "tool_input": {"command": "*** Begin Patch\n" + body + "*** End Patch"},
    "tool_response": "Exit code: 0\nOutput:\nSuccess. Updated the following files:\nM x\n"}))
PY
        as_agent env -C "$R/src" "${SWITCH[@]}" sh -c "$CMD"
    }
    SWITCH=(AIT_X=1)
    lock 77
    codex cx1.py "$R/src/cx2.py"
    assert_eq "exit 0 and silent" "0||" "$RC|$OUT|$ERR"
    for f in cx1.py cx2.py; do
        who -- "$f"
        assert_contains_re "$f names the task" 't77 +probably +Codex, session …c0dec0de' "$OUT"
    done
    SWITCH=(AIT_EDIT_CAPTURE=0); codex off.py
    assert_eq "switched off: silent" "0||" "$RC|$OUT|$ERR"
    SWITCH=(AIT_X=1)
    chmod 555 "$R/.aitask-gates/77/claims"
    codex full.py
    chmod 755 "$R/.aitask-gates/77/claims"
    assert_eq "a store that cannot be written: exit 0, no stdout" "0|" "$RC|$OUT"
    assert_contains "and one line on stderr" "was not recorded" "$ERR"
    mv "$R/.aitask-scripts/lib/codex_edit_hook.py" "$RUN_TMPDIR/away"
    codex gone.py
    assert_eq "a missing component: exit 0, no stdout" "0|" "$RC|$OUT"
    assert_contains "and one line on stderr" "was not recorded" "$ERR"
    who -- cx1.py
    assert_contains_re "lookups work without it" 't77 +probably +Codex, session …c0dec0de' "$OUT"
    payload "$R/src/claude_alone.py"; as_agent "$HOOK"
    assert_eq "Claude Code capture works without it" "0||" "$RC|$OUT|$ERR"
    who -- claude_alone.py
    assert_contains "and is listed" "Claude Code, session" "$OUT"
    mv "$RUN_TMPDIR/away" "$R/.aitask-scripts/lib/codex_edit_hook.py"
    for f in off.py full.py gone.py; do
        who -- "$f"; assert_contains "$f is not recorded" "none recorded" "$OUT"
    done
    as_agent "$HOOK" someone
    assert_eq "an unknown agent: exit 0, no stdout" "0|" "$RC|$OUT"
    assert_contains "and says so" "unknown agent" "$ERR"
fi

echo ""
echo "Results: $PASS passed, $FAIL failed (of $TOTAL)"
[[ "$FAIL" -eq 0 ]]
