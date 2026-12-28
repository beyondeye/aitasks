#!/usr/bin/env bash
# test_codex_edit_capture_setup.sh - `ait setup --with-codex-edit-capture`,
# `--no-codex-edit-capture` and `--codex-edit-capture-status`, and the full
# setup's edit capture questions for Claude Code and Codex, through the real
# script in a scratch project.
#
# The rules under test: only an entry equal to the shipped one is ours, and the
# config is edited as text, so everything else in it stays byte for byte.
#
# Run: bash tests/test_codex_edit_capture_setup.sh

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

PY=""
for cand in "$HOME/.aitask/venv/bin/python" "$(command -v python3)"; do
    if "$cand" -c 'import tomllib' 2>/dev/null; then PY="$(readlink -f "$cand")"; break; fi
done
if [[ -z "$PY" ]]; then
    echo "SKIP: no Python with a TOML parser"
    exit 0
fi

run_tmpdir_init test_codex_edit_capture_setup
trap run_tmpdir_cleanup EXIT
export HOME="$RUN_TMPDIR/home" GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
unset AITASKS_HOME CODEX_HOME
mkdir -p "$HOME"
export AIT_PYTHON="$PY"
# The framework's python3 wrapper needs the venv of the real HOME.
mkdir -p "$RUN_TMPDIR/bin"
ln -s "$PY" "$RUN_TMPDIR/bin/python3"
export PATH="$RUN_TMPDIR/bin:$PATH"

P="$RUN_TMPDIR/my proj"
LIB="$P/.aitask-scripts/lib"
C="$P/.codex/config.toml"
mkdir -p "$P/.aitask-scripts" "$P/.codex"
copy_framework_tree "$PROJECT_DIR/.aitask-scripts" "$P/.aitask-scripts"
git -C "$P" init -q

setup() {
    RC=0
    OUT="$(cd "$P" && bash .aitask-scripts/aitask_setup.sh "$@" </dev/null 2>&1)" || RC=$?
}
status() { setup --codex-edit-capture-status; printf '%s' "$OUT"; }
toml() { "$PY" -c 'import json,sys,tomllib; d=tomllib.load(open(sys.argv[1],"rb")); print(json.dumps(eval(sys.argv[2])))' "$C" "$1"; }
sum() { cksum <"$C"; }
block() { "$PY" -c 'import sys; sys.path.insert(0, sys.argv[1]); import codex_edit_hook as h; sys.stdout.write(h.BLOCK)' "$LIB"; }

echo "=== no Codex config ==="
assert_eq "status" "missing" "$(status)"
setup --with-codex-edit-capture
assert_eq "install is refused" "1" "$RC"
assert_contains "and says what to do" "run 'ait setup' for Codex first" "$OUT"
setup --no-codex-edit-capture
assert_eq "remove has nothing to do" "0" "$RC"
assert_file_not_exists "nothing was created" "$C"

echo "=== install and remove restore the bytes ==="
# round <label> - the current config survives install + remove
round() {
    local before; before="$(sum)"
    cp "$C" "$RUN_TMPDIR/before"
    setup --with-codex-edit-capture
    assert_eq "$1: installed" "0 installed" "$RC $(status)"
    assert_eq "$1: the old text is still its start" "same" \
        "$(cmp -s "$RUN_TMPDIR/before" <(head -c "$(wc -c <"$RUN_TMPDIR/before")" "$C") && echo same)"
    setup --no-codex-edit-capture
    assert_eq "$1: removed" "0 missing" "$RC $(status)"
    assert_eq "$1: same bytes" "$before" "$(sum)"
}
cp "$PROJECT_DIR/seed/codex_config.seed.toml" "$C"
round "the shipped config"
: >"$C"
setup --with-codex-edit-capture; setup --no-codex-edit-capture
assert_eq "an empty file: a newline is left" "0 missing 1" "$RC $(status) $(wc -c <"$C" | tr -d ' ')"
printf 'model = "é"\n\n\n' >"$C"; round "blank lines at the end"
printf 'model = "x"\r\n[tui]\r\nwhimsy = false\r\n' >"$C"; round "CRLF"
printf '[features]\nhooks = true\n\n[[hooks.PostToolUse]]\nmatcher = "Bash"\n\n[[hooks.PostToolUse.hooks]]\ntype = "command"\ncommand = "mine"\n' >"$C"
round "another hook for the same event"
printf 'a = "x"' >"$C"
setup --with-codex-edit-capture; setup --no-codex-edit-capture
assert_eq "no final newline: only that is added" 'a = "x"' "$(cat "$C")"

cp "$PROJECT_DIR/seed/codex_config.seed.toml" "$C"
setup --with-codex-edit-capture
assert_contains "says that Codex wants a review" "until you accept the hook" "$OUT"
assert_contains "says who is affected" "applies to everyone" "$OUT"
assert_eq "the session hook and the question server are still there" '[1, true]' \
    "$(toml '[len(d["hooks"]["SessionStart"]), "aitask_questions" in d["mcp_servers"]]')"
before="$(sum)"
setup --with-codex-edit-capture
assert_eq "a second install changes nothing" "0 $before" "$RC $(sum)"
assert_contains "and says so" "already installed" "$OUT"

echo "=== after a full setup rewrote the file ==="
printf '\n# note about mine\n[mcp_servers.mine]\ncommand = "x"\n' >>"$C"
merge() {
    ( cd "$P" && source .aitask-scripts/aitask_setup.sh --source-only && \
        merge_codex_settings "$PROJECT_DIR/seed/codex_config.seed.toml" "$C" ) >"$RUN_TMPDIR/merge.log" 2>&1
}
merge; assert_eq "the merge ran" "0" "$?"
assert_eq "still installed" "installed" "$(status)"
want="$(toml '{**d, "hooks": {k: v for k, v in d["hooks"].items() if k != "PostToolUse"}}')"
setup --no-codex-edit-capture
assert_eq "remove still works" "0 missing" "$RC $(status)"
assert_eq "and changes nothing else" "$want" "$(toml d)"

echo "=== entries in the middle of a file ==="
{ printf '# top\nmodel = "x"\n\n'; block; printf '\n# about tui\n[tui]\nwhimsy = false\n'; } >"$C"
setup --no-codex-edit-capture
assert_eq "the comment before the next table stays" \
    $'# top\nmodel = "x"\n\n# about tui\n[tui]\nwhimsy = false' "$(cat "$C")"
{ block; printf '\n[[hooks.PostToolUse.hooks]]\ntype = "command"\ncommand = "mine"\n'; } >"$C"
assert_eq "a second handler in our group" "installed" "$(status)"
setup --no-codex-edit-capture
assert_eq "only ours goes" '[{"matcher": "apply_patch", "hooks": [{"type": "command", "command": "mine"}]}]' \
    "$(toml 'd["hooks"]["PostToolUse"]')"

echo "=== refused, byte for byte ==="
# refused <label> <status pattern> - for the config on disk, both directions
refused() {
    local before; before="$(sum)"
    assert_contains_re "$1: status" "$2" "$(status)"
    for flag in --with-codex-edit-capture --no-codex-edit-capture; do
        setup "$flag"
        assert_eq "$1: $flag" "1 $before" "$RC $(sum)"
    done
}
block | sed 's/timeout = 5/timeout = 60/' >"$C"; refused "another timeout" '^ambiguous:config.toml hooks.PostToolUse\[0\]'
block | sed 's/timeout = 5/timeout = 5\nasync = true/' >"$C"; refused "async" '^ambiguous:'
block | sed 's/"apply_patch"/"apply_patch|Bash"/' >"$C"; refused "another matcher" '^ambiguous:'
{ block; block; } >"$C"; refused "twice" '^ambiguous:config.toml hooks.PostToolUse\[1\]'
printf 'a = \n' >"$C"; refused "broken TOML" '^invalid:config.toml'
printf 'hooks = 3\n' >"$C"; refused "hooks is a number" '^invalid:'
printf 'model = "x"\n' >"$C"
printf '{"hooks": {"PostToolUse": [{"hooks": [{"type": "command", "command": "/x/aitask_edit_hook.sh codex"}]}]}}' >"$P/.codex/hooks.json"
refused "the script in hooks.json" '^ambiguous:hooks.json'
printf '{' >"$P/.codex/hooks.json"; refused "broken hooks.json" '^invalid:hooks.json'
printf '{"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "mine"}]}]}}' >"$P/.codex/hooks.json"
round "an unrelated hooks.json"
rm "$P/.codex/hooks.json"
printf 'hooks.PostToolUse = [{matcher = "Bash", hooks = []}]\n' >"$C"
before="$(sum)"; setup --with-codex-edit-capture
assert_eq "an inline list cannot be extended as text" "1 $before" "$RC $(sum)"
assert_contains "and says so" "cannot change safely" "$OUT"
printf 'model = "x"\n' >"$C"; chmod 444 "$C"; before="$(sum)"
if [[ ! -w "$C" ]]; then
    setup --with-codex-edit-capture
    assert_eq "a read-only file" "1 $before" "$RC $(sum)"
fi
chmod 644 "$C"

echo "=== links that lead out of the project ==="
# The target stands for the user's own Codex folder. Nothing may read or change it.
OWN="$RUN_TMPDIR/own codex"
# outside <label> - for the link on disk: status, install and remove
outside() {
    local before; before="$(cd "$OWN" && cksum -- *)"
    for what in "" "the hook is in it already"; do
        assert_contains_re "$1: status" '^invalid:.*a link to a place outside the project' "$(status)"
        for flag in --with-codex-edit-capture --no-codex-edit-capture; do
            setup "$flag"
            assert_eq "$1: $flag is refused${what:+, $what}" "1" "$RC"
            assert_contains "$1: and says why" "outside the project" "$OUT"
        done
        assert_eq "$1: the target is unchanged" "$before" "$(cd "$OWN" && cksum -- *)"
        [[ -n "$what" ]] || { block >>"$OWN/config.toml"; before="$(cd "$OWN" && cksum -- *)"; }
    done
}
fresh() { rm -rf "$P/.codex" "$OWN"; mkdir -p "$P/.codex" "$OWN"; printf 'model = "mine"\n' >"$OWN/config.toml"; }
fresh; ln -s "$OWN/config.toml" "$C"; outside "a linked config"
fresh; rmdir "$P/.codex"; ln -s "$OWN" "$P/.codex"; outside "a linked folder"
fresh; ln -s "../../own codex/config.toml" "$C"; outside "a relative link"
fresh; ln -s "$OWN/config.toml" "$P/hop"; ln -s ../hop "$C"; outside "a link through the project"
rm "$P/hop"
fresh; ln -s "$OWN/none.toml" "$C"
assert_contains "a dangling link: status" "outside the project" "$(status)"
setup --with-codex-edit-capture
assert_eq "a dangling link: refused, nothing created" "1 config.toml" "$RC $(ls "$OWN")"
fresh; printf 'model = "x"\n' >"$C"; echo '{}' >"$OWN/hooks.json"; ln -s "$OWN/hooks.json" "$P/.codex/hooks.json"
before="$(sum)"; setup --with-codex-edit-capture
assert_eq "a linked hooks.json: refused" "1 $before" "$RC $(sum)"
# The link can appear after the first question: the text is built from a copy.
fresh; ln -s "$OWN/config.toml" "$C"; printf 'model = "x"\n' >"$RUN_TMPDIR/copy.toml"
"$PY" "$LIB/codex_edit_hook.py" install "$P" "$RUN_TMPDIR/copy.toml" >"$RUN_TMPDIR/new" 2>/dev/null
assert_eq "a link behind a copy: refused, no text" "2 0" "$? $(wc -c <"$RUN_TMPDIR/new" | tr -d ' ')"
fresh; mkdir "$P/conf"; printf 'model = "x"\n' >"$P/conf/c.toml"; ln -s ../conf/c.toml "$C"
round "a link inside the project"
assert_eq "and it is still a link" "../conf/c.toml" "$(readlink "$C")"
rm -rf "$P/conf" "$OWN" "$P/.codex"; mkdir "$P/.codex"

echo "=== installed is not active ==="
printf '[features]\nhooks = false\n' >"$C"
setup --with-codex-edit-capture
assert_contains "says that hooks are off" "Nothing is recorded yet" "$OUT"
assert_eq "status" "disabled" "$(status)"

echo "=== a file that changes while setup runs ==="
# shellcheck disable=SC2016  # expands in the hook
printf '[[ "$MODE" == always || "$AIT_CAS_ATTEMPT" == 1 ]] || exit 0\necho "$MODE$AIT_CAS_ATTEMPT = 1" | cat - "$AIT_CAS_DEST" >"$AIT_CAS_DEST.x"\nmv "$AIT_CAS_DEST.x" "$AIT_CAS_DEST"\n' >"$RUN_TMPDIR/meanwhile.sh"
racing() {
    export MODE="$1" AIT_CAS_BEFORE_SWAP_HOOK="$RUN_TMPDIR/meanwhile.sh"
    setup "$2"
    unset MODE AIT_CAS_BEFORE_SWAP_HOOK
}
printf 'model = "x"\n' >"$C"
racing once --with-codex-edit-capture
assert_eq "succeeds on the new text" "0 installed 1" "$RC $(status) $(toml 'd["once1"]')"
racing always --no-codex-edit-capture
assert_eq "gives up when it never settles" "1 installed" "$RC $(status)"
assert_contains "and names the file" ".codex/config.toml keeps changing" "$OUT"

echo "=== both agents ==="
rm -rf "$P/.claude"; printf 'model = "x"\n' >"$C"
setup --with-edit-capture
assert_contains "Claude Code's install mentions Codex" "--with-codex-edit-capture" "$OUT"
setup --with-codex-edit-capture
assert_not_contains "but not the other way round" "--with-codex-edit-capture" "$OUT"
claude() { setup --edit-capture-status; printf '%s' "$OUT"; }
assert_eq "both installed" "installed installed" "$(claude) $(status)"
setup --no-edit-capture
assert_eq "Claude Code removed, Codex stays" "missing installed" "$(claude) $(status)"
setup --with-edit-capture; setup --no-codex-edit-capture
assert_eq "Codex removed, Claude Code stays" "installed missing" "$(claude) $(status)"
for extra in --with-edit-capture --hooks-only --yes; do
    setup --with-codex-edit-capture "$extra"
    assert_eq "runs alone, not with $extra" "1 missing" "$RC $(status)"
done
echo "=== the questions in the full setup ==="
# The whole agent step of the full setup. AGENTS are the agent programs found on
# this machine; with COMMIT=1 also setup's snapshot before and commit after it.
cat >"$RUN_TMPDIR/full.sh" <<'SH'
. "$1/.aitask-scripts/aitask_setup.sh" --source-only
set -euo pipefail
_is_agent_installed() { [[ " $AGENTS " == *" $1 "* ]]; }
[[ -z "$COMMIT" ]] || snapshot_pre_setup_dirty
setup_code_agents
[[ -z "$COMMIT" ]] || commit_framework_files
echo "setup goes on"
SH
export AGENTS="codex" COMMIT=""
META="$P/aitasks/metadata"
S="$P/.claude/settings.json"
CLAUDE_Q="Enable edit capture for Claude Code? [y/N]"
CODEX_Q="Enable edit capture for Codex? [y/N]"
# full <answer>... - at a terminal; without answers: without one. FLAT is OUT on one line.
full() {
    local -a args=()
    RC=0
    if [[ $# -gt 0 ]]; then
        for answer in "$@"; do args+=(--answer "$answer"); done
        # Answers wait in the terminal in order, so a short pause is safe.
        OUT="$("$PY" "$PROJECT_DIR/tests/lib/pty_drive.py" --settle 0.1 --timeout 40 "${args[@]}" -- \
            bash "$RUN_TMPDIR/full.sh" "$P" 2>&1)" || RC=$?
    else
        OUT="$(bash "$RUN_TMPDIR/full.sh" "$P" </dev/null 2>&1)" || RC=$?
    fi
    FLAT="$(tr -d '\r' <<<"$OUT" | tr '\n' ' ')"
}
both() { echo "$(claude) $(status)"; }
# others - both files without setup's own edit capture entry. Any other handler for
# the same event stays in, so a lost or changed one shows up as a difference.
others() {
    "$PY" - "$S" "$C" <<'PY'
import json, sys, tomllib
out = []
for d in (json.load(open(sys.argv[1])), tomllib.load(open(sys.argv[2], "rb"))):
    d["hooks"]["PostToolUse"] = [
        g for g in d["hooks"]["PostToolUse"]
        if [h["command"] for h in g["hooks"]] not in (
            ['"$CLAUDE_PROJECT_DIR"/.aitask-scripts/aitask_edit_hook.sh'],
            ['"$(git rev-parse --show-toplevel)/.aitask-scripts/aitask_edit_hook.sh" codex'])]
    out.append(d)
print(json.dumps(out, sort_keys=True))
PY
}

rm -rf "$P/.claude" "$P/.codex"
mkdir -p "$META/codex_skills/aitask-pick" "$P/seed"
echo "# Pick" >"$META/codex_skills/aitask-pick/SKILL.md"
cp "$PROJECT_DIR/seed/codex_config.seed.toml" "$PROJECT_DIR/seed/codex_rules.default.rules" \
    "$PROJECT_DIR/seed/claude_settings.hooks.json" "$META/"
cp "$PROJECT_DIR/seed/aitasks_agent_instructions.seed.md" "$PROJECT_DIR/seed/codex_instructions.seed.md" "$P/seed/"
echo "codeagent_coauthor_domain: aitasks.io" >"$META/project_config.yaml"
git -C "$P" config user.email t@example.com
git -C "$P" config user.name t
git -C "$P" add -A && git -C "$P" commit -qm start

# A fresh project: neither settings file exists. Answers: session hook, Codex setup,
# question server, Claude Code, Codex, commit.
COMMIT=1
full y y y y y y
COMMIT=""
assert_eq "fresh project: both installed" "0 installed installed" "$RC $(both)"
assert_contains_re "the questions come in order, the review warning before the Codex one" \
    'Install the session hook\?.*Install Codex CLI skills and config\?.*Register the aitask_questions question server\?.*Enable edit capture for Claude Code\?.*"Hooks need.*review".*also when the framework starts it.*Enable edit capture for Codex\?' "$FLAT"
assert_not_contains_re "no Codex warning before the Claude Code question" \
    'Hooks need.*Enable edit capture for Claude Code\?' "$FLAT"
assert_contains_re "what is recorded and who is affected comes before both" \
    'No file content\..*stay on this machine.*applies to everyone.*Enable edit capture for Claude Code\?' "$FLAT"
assert_eq "and is said once" "1" "$(grep -c 'Optional: edit capture' <<<"$OUT")"
assert_contains "Codex: nothing is recorded before the hook is accepted" "until you accept the hook. Its next start" "$OUT"
assert_not_contains "no second command is needed" "--with-codex-edit-capture" "$OUT"
assert_not_contains "no promise that the change stays uncommitted" "The change is not" "$OUT"
assert_contains_re "both files are in setup's commit question" \
    'READY TO COMMIT.*\.claude/settings\.json.*\.codex/config\.toml.*Commit framework files to git\?' "$FLAT"
assert_eq "and in its commit" ".claude/settings.json .codex/config.toml" \
    "$(git -C "$P" show --name-only --format= HEAD | grep -E 'settings.json|config.toml' | tr '\n' ' ' | sed 's/ $//')"

# From here on the session hook and the question server are set up, so a run asks
# only about the Codex setup and edit capture.
full y
assert_eq "rerun: nothing is asked again" "0 installed installed" "$RC $(both)"
assert_not_contains "rerun: no question" "Enable edit capture" "$OUT"
assert_contains "rerun: says that Codex users must have accepted it" "users who accepted the hook in Codex" "$OUT"
setup --no-edit-capture; setup --no-codex-edit-capture
# The user's own handler for the same event, in both files.
"$PY" - "$S" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
d["hooks"]["PostToolUse"] = [{"matcher": "Bash", "hooks": [{"type": "command", "command": "mine"}]}]
json.dump(d, open(sys.argv[1], "w"), indent=2)
PY
printf '\n[[hooks.PostToolUse]]\nmatcher = "Bash"\n\n[[hooks.PostToolUse.hooks]]\ntype = "command"\ncommand = "mine"\n' >>"$C"
mkdir "$RUN_TMPDIR/ready"; cp "$S" "$C" "$RUN_TMPDIR/ready/"
ready() { cp "$RUN_TMPDIR/ready/settings.json" "$S"; cp "$RUN_TMPDIR/ready/config.toml" "$C"; }
rest="$(others)"
assert_eq "the comparison covers the user's own handlers" "2" "$(grep -o '"command": "mine"' <<<"$rest" | wc -l | tr -d ' ')"

# answers <claude> <codex> <expected status> <label>
answers() {
    ready
    full y "$1" "$2"
    assert_eq "$4" "0 $3" "$RC $(both)"
    assert_eq "$4: nothing else changed" "$rest" "$(others)"
    assert_contains "$4: both were asked" "$CLAUDE_Q" "$OUT"
    assert_contains "$4: setup goes on" "setup goes on" "$OUT"
}
answers n n "missing missing" "No, No"
answers n y "missing installed" "No, Yes"
full y y
assert_not_contains "with Codex installed, it is not asked again" "$CODEX_Q" "$OUT"
assert_eq "and Claude Code still is" "0 installed installed" "$RC $(both)"
answers y n "installed missing" "Yes, No"
assert_contains "a No names the flag" "Add it later with 'ait setup --with-codex-edit-capture'" "$OUT"
answers y y "installed installed" "Yes, Yes"
answers y "" "installed missing" "Yes, then Enter"
assert_contains "Yes, then Enter: Codex was asked" "$CODEX_Q" "$OUT"

echo "=== no terminal ==="
ready
full
assert_eq "nothing is installed" "0 missing missing" "$RC $(both)"
assert_not_contains "nothing is asked" "Enable edit capture" "$OUT"
for flag in --with-edit-capture --with-codex-edit-capture; do
    assert_contains "names $flag" "'ait setup $flag'" "$OUT"
done

echo "=== the Codex setup did not run ==="
# skipped <label> <answer>... - Claude Code gets a Yes, and so would Codex
skipped() {
    local label="$1"; shift
    ready
    before="$(sum)"
    full "$@"
    assert_eq "$label: only Claude Code is installed" "0 installed missing" "$RC $(both)"
    assert_not_contains "$label: Codex is not asked about" "$CODEX_Q" "$OUT"
    assert_eq "$label: its config is unchanged" "$before" "$(sum)"
}
skipped "declined" n y y
mv "$META/codex_skills" "$RUN_TMPDIR/"
skipped "no staging files" y y
mv "$RUN_TMPDIR/codex_skills" "$META/"
AGENTS=""
skipped "Codex is not installed" y y
AGENTS="codex"
ready; rm "$C"; mv "$META/codex_config.seed.toml" "$RUN_TMPDIR/"
full y y y
assert_eq "no config was created: Claude Code only" "0 installed missing" "$RC $(both)"
assert_contains "and says why" "Codex not offered (there is no .codex/config.toml)" "$OUT"
assert_file_not_exists "and creates none" "$C"
mv "$RUN_TMPDIR/codex_config.seed.toml" "$META/"

echo "=== one agent's problem leaves the other alone ==="
ready
"$PY" - "$S" "$LIB/claude_edit_hook.json" <<'PY'
import json, sys
d, hooks = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))["hooks"]
hooks["PostToolUse"][0]["hooks"][0]["timeout"] = 60
d["hooks"]["PostToolUse"] += hooks["PostToolUse"]
json.dump(d, open(sys.argv[1], "w"))
PY
before="$(cksum <"$S")"
full y y
assert_contains "a changed Claude Code entry is named" "Claude Code not offered (ambiguous:settings.json hooks." "$OUT"
assert_not_contains "and not asked about" "$CLAUDE_Q" "$OUT"
assert_eq "it stays, and Codex is installed" "0 $before installed" "$RC $(cksum <"$S") $(status)"
ready; chmod a-w "$S"
if [[ ! -w "$S" ]]; then
    full y y y
    assert_contains "a read-only Claude Code file is refused" "settings.json is not writable" "$OUT"
    assert_eq "and Codex is still installed" "0 missing installed" "$RC $(both)"
fi
chmod u+w "$S"
ready; block | sed 's/timeout = 5/timeout = 60/' >>"$C"
full y y
assert_contains "a changed Codex entry is named" "Codex not offered (ambiguous:config.toml hooks." "$OUT"
assert_eq "and Claude Code is installed" "0 installed" "$RC $(claude)"
assert_eq "the changed entry stays" "60" "$(toml 'd["hooks"]["PostToolUse"][1]["hooks"][0]["timeout"]')"
# The question server is not registered in this file, so it is asked about too.
ready; echo 'broken = ' >"$C"; before="$(sum)"
full y y y
assert_contains "a broken Codex config is named" "Codex not offered (invalid:config.toml" "$OUT"
assert_eq "and Claude Code is installed" "0 installed $before" "$RC $(claude) $(sum)"

echo "=== a write of the Codex setup fails ==="
# codex_fails <what> <status> - only Claude Code is offered, then setup stops
codex_fails() {
    full y y y
    assert_eq "$1: Claude Code is still offered and installed" "installed missing" "$(both)"
    assert_eq "$1: and asked about once" "1" "$(grep -cF "$CLAUDE_Q" <<<"$OUT")"
    assert_not_contains "$1: Codex is not asked about" "$CODEX_Q" "$OUT"
    assert_eq "$1: the other settings stay" "$rest" "$(others)"
    assert_eq "$1: setup ends with the status of the failed command" "$2" "$RC"
    assert_not_contains "$1: and does not go on" "setup goes on" "$OUT"
    assert_contains_re "$1: the last message names it" "Enable edit capture.*Setup stops here: .*$1.* could not be written" "$FLAT"
}
instructions="$P/.codex/instructions.md"
# The rewrite of a file that has setup's block fails halfway.
ready
mkdir "$RUN_TMPDIR/failing_awk"
printf '#!/bin/sh\n[ -z "${_awk_block+x}" ] || exit 3\nexec %s "$@"\n' "$(command -v awk)" >"$RUN_TMPDIR/failing_awk/awk"
chmod +x "$RUN_TMPDIR/failing_awk/awk"
before="$(cksum <"$instructions")"
assert_contains "the instructions have setup's block" ">>>aitasks" "$(cat "$instructions")"
PATH="$RUN_TMPDIR/failing_awk:$PATH" codex_fails ".codex/instructions.md" 3
assert_eq "a failed rewrite leaves the instructions as they were" "$before" "$(cksum <"$instructions")"
for file in .agents/skills/aitask-pick/SKILL.md .codex/instructions.md; do
    ready
    echo "Project notes." >"$P/$file"
    chmod a-w "$P/$file"
    if [[ ! -w "$P/$file" ]]; then
        case "$file" in
            .agents/*) codex_fails "the Codex skill wrappers" 1 ;;
            *) codex_fails "$file" 1 ;;
        esac
        assert_eq "$file stays as it was" "Project notes." "$(cat "$P/$file")"
    fi
    chmod u+w "$P/$file"
done
ready
rm -r "$P/.codex/rules"; echo "a file" >"$P/.codex/rules"
codex_fails ".codex/rules/" 1
rm "$P/.codex/rules"

echo "=== the project's instruction files cannot be written ==="
for file in AGENTS.md CLAUDE.md; do
    ready
    echo "Project notes." >"$P/$file"
    chmod a-w "$P/$file"
    if [[ ! -w "$P/$file" ]]; then
        full y y y
        assert_eq "$file: both agents are still offered and installed" "installed installed" "$(both)"
        assert_contains_re "$file: the write fails after both questions" \
            "Enable edit capture for Claude Code\\?.*Enable edit capture for Codex\\?.*$file: " "$FLAT"
        assert_eq "$file: and ends the setup" "1" "$RC"
        assert_eq "$file: it stays as it was" "Project notes." "$(cat "$P/$file")"
    fi
    chmod u+w "$P/$file"
done

echo "=== OpenCode's setup comes afterwards ==="
ready
AGENTS="codex opencode"
mkdir -p "$META/opencode_skills/aitask-pick"
echo "# Pick" >"$META/opencode_skills/aitask-pick/SKILL.md"
echo '{}' >"$META/opencode_config.seed.json"
echo '{' >"$P/opencode.json"
full y y y y
AGENTS="codex"
assert_contains_re "both questions come before OpenCode's" \
    'Enable edit capture for Claude Code\?.*Enable edit capture for Codex\?.*Install OpenCode skills and config\?' "$FLAT"
assert_eq "a broken opencode.json does not cost them" "installed installed" "$(both)"
assert_eq "nor does it end the setup" "0" "$RC"
assert_contains "what comes after OpenCode's setup still runs" "setup goes on" "$OUT"
assert_contains "the broken file is named, with the reason" \
    "cannot read opencode.json: Expecting property name" "$OUT"
assert_contains "and said to be unchanged" "file left unchanged" "$OUT"
assert_not_contains "without a traceback" "Traceback" "$OUT"
assert_eq "it is unchanged" "{" "$(cat "$P/opencode.json")"
rm -r "$META/opencode_skills" "$META/opencode_config.seed.json" "$P/opencode.json"

echo "=== Codex hooks are switched off ==="
# needs_both <label> - the last output names both requirements
needs_both() {
    assert_contains "$1: names the setting" "hooks = false is set under [features]" "$OUT"
    assert_contains_re "$1: names both requirements" 'two things: that setting removed, and then the hook accepted.*by each user' "$FLAT"
    assert_not_contains "$1: does not call the setting enough" "once that setting is removed" "$OUT"
}
ready; { sed '/^\[features\]/,/^$/d' "$C"; printf '\n[features]\nhooks = false\n'; } >"$RUN_TMPDIR/off"
cp "$RUN_TMPDIR/off" "$C"
full y n y
assert_eq "installed, and the setting stays" "0 missing disabled false" "$RC $(both) $(toml 'd["features"]["hooks"]')"
needs_both "full setup"
full y n
needs_both "rerun"
assert_not_contains "rerun: not asked again" "$CODEX_Q" "$OUT"
cp "$RUN_TMPDIR/off" "$C"
for times in first second; do
    setup --with-codex-edit-capture
    FLAT="$(tr '\n' ' ' <<<"$OUT")"
    needs_both "the flag, $times time"
done

assert_eq "the user's own Codex folder was never created" "" "$(find "$HOME" -name .codex)"

echo ""
echo "Results: $PASS passed, $FAIL failed (of $TOTAL)"
[[ "$FAIL" -eq 0 ]]
