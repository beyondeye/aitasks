#!/usr/bin/env bash
# test_codex_edit_capture_setup.sh - `ait setup --with-codex-edit-capture`,
# `--no-codex-edit-capture` and `--codex-edit-capture-status`, through the real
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
assert_eq "the user's own Codex folder was never created" "" "$(find "$HOME" -name .codex)"

echo ""
echo "Results: $PASS passed, $FAIL failed (of $TOTAL)"
[[ "$FAIL" -eq 0 ]]
