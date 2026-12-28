#!/usr/bin/env bash
# test_edit_capture_setup.sh - `ait setup --with-edit-capture`, `--no-edit-capture`
# and `--edit-capture-status`, through the real script in a scratch project.
#
# The rule under test: only an entry equal to the shipped one is ours. Anything
# else that names the script is refused with its position, byte for byte. The full
# setup's question is tested here without Codex;
# test_codex_edit_capture_setup.sh covers both agents together.
#
# Run: bash tests/test_edit_capture_setup.sh

set -uo pipefail

PASS=0; FAIL=0
# shellcheck disable=SC2034  # mutated by the sourced asserts.sh helpers
TOTAL=0
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
# shellcheck source=lib/framework_copy.sh
. "$PROJECT_DIR/tests/lib/framework_copy.sh"
# shellcheck source=lib/run_tmpdir.sh
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"
run_tmpdir_init test_edit_capture_setup
trap run_tmpdir_cleanup EXIT

export HOME="$RUN_TMPDIR/home" GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
unset AITASKS_HOME   # setup must not see the caller's framework root either
mkdir -p "$HOME"
# Without the framework's python3 wrapper: it needs the venv of the real HOME.
CLEAN_PATH=""
IFS=':' read -r -a _dirs <<<"$PATH"
for _d in "${_dirs[@]}"; do
    case "$_d" in */.aitask/*|*/.aitasks/*) continue ;; esac
    CLEAN_PATH="${CLEAN_PATH:+$CLEAN_PATH:}$_d"
done
export PATH="$CLEAN_PATH"
PY="$(command -v python3)"
export AIT_PYTHON="$PY"

P="$RUN_TMPDIR/my proj"
LIB="$P/.aitask-scripts/lib"
S="$P/.claude/settings.json"
mkdir -p "$P/.aitask-scripts" "$P/.claude" "$P/aitasks/metadata"
copy_framework_tree "$PROJECT_DIR/.aitask-scripts" "$P/.aitask-scripts"
cp "$PROJECT_DIR/seed/claude_settings.hooks.json" "$P/aitasks/metadata/"
git -C "$P" init -q

# setup <args...> — sets OUT and RC
setup() {
    RC=0
    OUT="$(cd "$P" && bash .aitask-scripts/aitask_setup.sh "$@" </dev/null 2>&1)" || RC=$?
}
status() { setup --edit-capture-status; printf '%s' "$OUT"; }
json() { "$PY" -c 'import json,sys; d=json.load(open(sys.argv[1])); print(json.dumps(eval(sys.argv[2])))' "$S" "$1"; }
sum() { cksum <"$S"; }

echo "=== install, status, remove ==="
assert_eq "status without a settings file" "missing" "$(status)"
assert_file_not_exists "status creates nothing" "$S"
setup --no-edit-capture
assert_eq "remove without a settings file" "0" "$RC"
assert_file_not_exists "remove creates nothing" "$S"
setup --with-edit-capture
assert_eq "install into no file" "0" "$RC"
assert_eq "installed" "installed" "$(status)"
assert_contains "says who is affected" "applies to everyone" "$OUT$(setup --no-edit-capture; echo "$OUT")"
assert_eq "remove leaves an empty object" "{}" "$(json d)"

cat >"$S" <<'J'
{
  "permissions": {"allow": ["Bash(ls é)"]},
  "hooks": {
    "SessionStart": [{"matcher": "startup", "hooks": [{"type": "command", "command": "mine.sh"}]}],
    "PostToolUse": [{"matcher": "Edit|Write", "hooks": [{"type": "command", "command": "format.sh"}]}]
  }
}
J
original="$(json d)"
setup --with-edit-capture
assert_eq "beside other hooks" "installed" "$(status)"
assert_eq "everything else is kept" "$original" \
    "$(json 'd["hooks"]["PostToolUse"].pop() and d')"
before="$(sum)"
setup --with-edit-capture
assert_contains "second install is a no-op" "already installed" "$OUT"
assert_eq "second install writes nothing" "$before" "$(sum)"
setup --no-edit-capture
assert_eq "remove restores the settings" "$original" "$(json d)"
before="$(sum)"
setup --no-edit-capture
assert_eq "second remove writes nothing" "0 $before" "$RC $(sum)"

# Our entry inside somebody's group of the same matcher: only it is removed.
"$PY" - "$S" "$LIB/claude_edit_hook.json" <<'PY'
import json, sys
d, f = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))
d["hooks"]["PostToolUse"][0]["hooks"].append(f["hooks"]["PostToolUse"][0]["hooks"][0])
json.dump(d, open(sys.argv[1], "w"))
PY
assert_eq "shared group counts as installed" "installed" "$(status)"
setup --no-edit-capture
assert_eq "the group and its other hook stay" "$original" "$(json d)"

echo "=== entries that are not ours ==="
FOREIGN="$RUN_TMPDIR/other/.aitask-scripts/aitask_edit_hook.sh"
# entry <python expression changing group g / entry e / event ev>
entry() {
    "$PY" - "$S" "$LIB/claude_edit_hook.json" "$1" <<'PY'
import json, sys
f = json.load(open(sys.argv[2]))["hooks"]["PostToolUse"][0]
ns = {"g": f, "e": f["hooks"][0], "ev": "PostToolUse", "n": 1}
exec(sys.argv[3], ns)
json.dump({"hooks": {ns["ev"]: [ns["g"]] * ns["n"]}}, open(sys.argv[1], "w"))
PY
}
refused() {
    local desc="$1" before
    entry "$2"
    before="$(sum)"
    assert_contains "$desc: status names it" "ambiguous:settings.json hooks." "$(status)"
    setup --with-edit-capture
    assert_eq "$desc: install refused" "1" "$RC"
    assert_contains "$desc: install names it" "settings.json hooks." "$OUT"
    setup --no-edit-capture
    assert_eq "$desc: remove refused" "1" "$RC"
    assert_eq "$desc: bytes unchanged" "$before" "$(sum)"
}
refused "async added" 'e["async"] = True'
refused "another timeout" 'e["timeout"] = 60'
refused "another matcher" 'g["matcher"] = "Edit"'
refused "another event" 'ev = "PreToolUse"'
refused "environment prefix" 'e["command"] = "FOO=1 " + e["command"]'
refused "wrapper" 'e["command"] = "wrap.sh " + e["command"]'
# shellcheck disable=SC2016  # Claude Code expands it, not this shell
refused "unquoted spelling" 'e["command"] = "$CLAUDE_PROJECT_DIR/.aitask-scripts/aitask_edit_hook.sh"'
refused "absolute path to this project" "e['command'] = \"'$P/.aitask-scripts/aitask_edit_hook.sh'\""
refused "present twice" 'n = 2'

entry "e['command'] = '$FOREIGN'"
foreign="$(json 'd["hooks"]["PostToolUse"][0]')"
assert_eq "another project's script is ignored" "missing" "$(status)"
setup --with-edit-capture
assert_eq "installs beside it" "installed" "$(status)"
setup --no-edit-capture
assert_eq "and keeps it on removal" "[$foreign]" "$(json 'd["hooks"]["PostToolUse"]')"

echo "=== files that must not be changed ==="
for bad in '{' '[]' '{"hooks": []}' '{"hooks": {"PostToolUse": {}}}' '{"a": 1, "a": 2}'; do
    printf '%s' "$bad" >"$S"
    before="$(sum)"
    assert_contains "invalid: $bad" "invalid:" "$(status)"
    setup --with-edit-capture
    assert_eq "invalid, install refused: $bad" "1 $before" "$RC $(sum)"
    setup --no-edit-capture
    assert_eq "invalid, remove refused: $bad" "1 $before" "$RC $(sum)"
done
if [[ "$(id -u)" -ne 0 ]]; then
    echo '{}' >"$S"; chmod a-w "$S"; before="$(sum)"
    setup --with-edit-capture
    assert_eq "read-only file refused" "1 $before" "$RC $(sum)"
    chmod u+w "$S"
fi

echo '{}' >"$S"
setup --with-edit-capture
echo '{"disableAllHooks": true}' >"$P/.claude/settings.local.json"
assert_eq "hooks switched off locally" "disabled" "$(status)"
cp "$LIB/claude_edit_hook.json" "$P/.claude/settings.local.json"
assert_contains "a second copy in the local file" "ambiguous:settings.local.json" "$(status)"
rm "$P/.claude/settings.local.json"

echo '{}' >"$S"
echo '{"disableAllHooks": true}' >"$P/.claude/settings.local.json"
policy="$(cksum <"$P/.claude/settings.local.json")"
setup --with-edit-capture
assert_eq "installed while hooks are off" "0 disabled" "$RC $(status)"
assert_contains "says that nothing is recorded" "disableAllHooks is set" "$OUT"
assert_not_contains "and promises nothing else" "started from now on record" "$OUT"
setup --with-edit-capture
assert_contains "a second install says so too" "disableAllHooks is set" "$OUT"
assert_eq "the hook policy is untouched" "$policy" "$(cksum <"$P/.claude/settings.local.json")"
rm "$P/.claude/settings.local.json"
echo '{}' >"$S"
setup --with-edit-capture
assert_contains "with hooks on, recording is announced" "started from now on record" "$OUT"

for extra in --yes --hooks-only --with-dev --no-edit-capture; do
    before="$(sum)"
    setup --with-edit-capture "$extra"
    assert_eq "runs alone, not with $extra" "1 $before" "$RC $(sum)"
done

echo "=== the installed command runs in a path with a space ==="
echo '{}' >"$S"
setup --with-edit-capture
echo one >"$P/note.txt"
"$PY" - "$P/note.txt" >"$RUN_TMPDIR/event" <<'PY'
import json, sys
print(json.dumps({"hook_event_name": "PostToolUse", "tool_name": "Edit", "session_id": "s-1",
                  "tool_input": {"file_path": sys.argv[1]}}))
PY
# run_hook <command> - the way Claude Code runs it: through a shell
run_hook() {
    RC=0
    OUT="$(cd "$RUN_TMPDIR" && CLAUDE_PROJECT_DIR="$P" sh -c "$1" <"$RUN_TMPDIR/event" 2>&1)" || RC=$?
}
records() { find "$P/.aitask-gates" -name 'observed-*.json' 2>/dev/null | wc -l | tr -d ' '; }
# shellcheck disable=SC2016  # Python code, not an expansion
command="$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))["hooks"]["PostToolUse"][0]["hooks"][0]["command"])' "$S")"
run_hook "${command//\"/}"
assert_eq "control: unquoted, the path is split and nothing runs" "127 0" "$RC $(records)"
run_hook "$command"
assert_eq "the installed command runs silently" "0 " "$RC $OUT"
assert_eq "and records the edit" "1" "$(records)"

echo "=== the question in the full setup ==="
QUESTION="Enable edit capture for Claude Code? [y/N]"
CODEX_QUESTION="Enable edit capture for Codex?"
# The whole agent step of the full setup, on a machine without Codex and OpenCode.
cat >"$RUN_TMPDIR/hooks.sh" <<'SH'
. "$1/.aitask-scripts/aitask_setup.sh" --source-only
set -euo pipefail
_is_agent_installed() { return 1; }
setup_code_agents
echo "setup goes on"
SH
# ask <answers> - at a terminal; ask "" - without one
ask() {
    RC=0
    if [[ -n "$1" ]]; then
        OUT="$("$PY" "$PROJECT_DIR/tests/lib/pty_drive.py" --answers "$1" -- \
            bash "$RUN_TMPDIR/hooks.sh" "$P" 2>&1)" || RC=$?
    else
        OUT="$(bash "$RUN_TMPDIR/hooks.sh" "$P" </dev/null 2>&1)" || RC=$?
    fi
}
echo '{}' >"$S"
ask ""
assert_not_contains "no terminal: not asked" "$QUESTION" "$OUT"
assert_contains "no terminal: says how to add it" "ait setup --with-edit-capture" "$OUT"
assert_eq "no terminal: session hook yes, edit capture no" "0 missing true" \
    "$RC $(status) $(json '"SessionStart" in d["hooks"]')"
echo '{}' >"$S"
ask "n,y"
assert_contains_re "asked after the session hook" \
    'Install the session hook.*Enable edit capture' "$(tr '\n' ' ' <<<"$OUT")"
assert_not_contains "without Codex: not asked about Codex" "$CODEX_QUESTION" "$OUT"
assert_eq "a No to the session hook and a Yes here are separate" "0 installed false" \
    "$RC $(status) $(json '"SessionStart" in d["hooks"]')"
for text in "No file content" "0.2 seconds" "everyone who uses this project" "setup goes on"; do
    assert_contains "explains: $text" "$text" "$OUT"
done
assert_not_contains "no promise about the commit" "The change is not" "$OUT"
before="$(sum)"
ask "n"
assert_not_contains "installed: not asked again" "$QUESTION" "$OUT"
assert_eq "installed: nothing changes" "0 $before" "$RC $(sum)"
for answer in n '' maybe; do
    echo '{}' >"$S"
    ask "n,$answer"
    assert_contains "asked before '$answer'" "$QUESTION" "$OUT"
    assert_eq "answer '$answer' means No" "0 {}" "$RC $(json d)"
done
echo '{}' >"$S"
echo '{"disableAllHooks": true}' >"$P/.claude/settings.local.json"
ask "n,y"
assert_eq "accepted while hooks are off" "0 disabled" "$RC $(status)"
assert_contains "the question's route says so" "disableAllHooks is set" "$OUT"
assert_not_contains "and promises no recording" "started from now on record" "$OUT"
ask "n"
assert_contains "a rerun says so too" "disableAllHooks is set" "$OUT"
rm "$P/.claude/settings.local.json"
entry 'e["timeout"] = 60'
before="$(sum)"
ask "n"
assert_not_contains "a changed entry: not asked" "$QUESTION" "$OUT"
assert_contains "a changed entry is named" "ambiguous:settings.json hooks." "$OUT"
assert_eq "a changed entry stays" "0 $before" "$RC $(sum)"
# A project that somebody else set up for Codex.
mkdir -p "$P/.codex"
echo 'model = "x"' >"$P/.codex/config.toml"
echo '{}' >"$S"
ask "n,y,y"
assert_eq "Codex not installed, but configured: Claude Code works as before" "0 installed" "$RC $(status)"
assert_not_contains "and Codex is not asked about" "$CODEX_QUESTION" "$OUT"
assert_not_contains "nor pointed to" "--with-codex-edit-capture" "$OUT"
assert_eq "and its config stays" 'model = "x"' "$(cat "$P/.codex/config.toml")"
rm -r "$P/.codex"

echo "=== settings that change while setup runs ==="
# The hook runs between building the new text and swapping it in.
cat >"$RUN_TMPDIR/meanwhile.sh" <<'SH'
[[ "$MODE" == always || "$AIT_CAS_ATTEMPT" == 1 ]] || exit 0
"$AIT_PYTHON" - "$AIT_CAS_DEST" "$MODE$AIT_CAS_ATTEMPT" "$FRAGMENT" <<'PY'
import json, os, sys
dest, tag, fragment = sys.argv[1:]
d = json.load(open(dest)) if os.path.exists(dest) else {}
d["other"] = tag
if tag.startswith("same"):
    d["hooks"] = json.load(open(fragment))["hooks"]
json.dump(d, open(dest, "w"))
PY
SH
# racing <mode> <setup flag>
racing() {
    export MODE="$1" FRAGMENT="$LIB/claude_edit_hook.json" AIT_CAS_BEFORE_SWAP_HOOK="$RUN_TMPDIR/meanwhile.sh"
    setup "$2"
    unset MODE FRAGMENT AIT_CAS_BEFORE_SWAP_HOOK
}
echo '{"keep": 1}' >"$S"
racing once --with-edit-capture
assert_eq "install: succeeds on the new text" "0 installed" "$RC $(status)"
assert_eq "install: the other change is kept" '[1, "once1"]' "$(json '[d["keep"], d["other"]]')"
racing once --no-edit-capture
assert_eq "remove: succeeds on the new text" "0 missing" "$RC $(status)"
assert_eq "remove: the other change is kept" '{"keep": 1, "other": "once1"}' "$(json d)"
rm "$S"
racing once --with-edit-capture
assert_eq "a file that appears meanwhile is kept" '0 installed "once1"' "$RC $(status) $(json 'd["other"]')"
racing always --no-edit-capture
assert_eq "remove: gives up when it never settles" "1 installed" "$RC $(status)"
assert_contains "and says so" "keeps changing" "$OUT"
echo '{}' >"$S"
racing always --with-edit-capture
assert_eq "install: gives up, the last change stays" '1 {"other": "always3"}' "$RC $(json d)"
echo '{}' >"$S"
racing same --with-edit-capture
assert_contains "installed by somebody else meanwhile" "already installed" "$OUT"
assert_eq "it is there once" "0 installed" "$RC $(status)"
assert_eq "no staged file is left" "" "$(find "$P/.claude" -name '.settings.json.*')"

echo "=== the session hook is unaffected ==="
MERGE="$LIB/claude_hooks_merge.py"
SEED="$P/aitasks/metadata/claude_settings.hooks.json"
check() { "$PY" "$MERGE" check "$S" "$SEED"; echo $?; }
echo '{}' >"$S"
"$PY" "$MERGE" merge "$S" "$SEED" >"$S.alone"
setup --with-edit-capture
assert_eq "session hook still reads as missing" "1" "$(check)"
setup --hooks-only --yes
assert_eq "session hook installs beside edit capture" "0 0" "$RC $(check)"
assert_eq "edit capture survives it" "installed" "$(status)"
setup --no-edit-capture
assert_eq "session hook survives removal" "0" "$(check)"
assert_eq "same settings as without edit capture" \
    "$("$PY" -c 'import json,sys; print(json.dumps(json.load(open(sys.argv[1]))))' "$S.alone")" "$(json d)"

echo ""
echo "Results: $PASS passed, $FAIL failed (of $TOTAL)"
[[ "$FAIL" -eq 0 ]]
