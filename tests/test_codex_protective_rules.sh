#!/usr/bin/env bash
# test_codex_protective_rules.sh - Codex's protective prompt rules (t2406).
#
# Codex ignores a `rules` table in .codex/config.toml, so the three
# [[rules.prefix_rules]] tables older seeds shipped (recursive rm, git push
# --force, git reset --hard) never did anything. The rules now live in the
# Starlark .codex/rules/default.rules. This file pins:
#   - the seeds (rules in default.rules, no `rules` table in config.toml);
#   - that Codex itself applies them (`codex execpolicy check`, when installed);
#   - merge_codex_rules: only the variants no active user rule decides are
#     added, through lib/codex_shipped_rules.py (comments do not count, a
#     multi-line rule does, an allow rule is never overridden and is reported);
#   - merge_codex_settings / apply_codex_config: the old tables are dropped from
#     configs and stale seeds, never on the remove-only path, and announced only
#     after the result is published;
#   - the real upgrade sequence with stale seed copies (install.sh refreshes
#     them, then setup merges).
#
# Assertions run in THIS shell (no `( … )` groups around them), so the
# in-process PASS/FAIL counters stay authoritative.
#
# Run: bash tests/test_codex_protective_rules.sh

# Globals and function stubs below are read by the sourced setup functions.
# shellcheck disable=SC2034,SC2329

set -uo pipefail

PASS=0
FAIL=0
# shellcheck disable=SC2034  # TOTAL is mutated by the sourced asserts.sh helpers.
TOTAL=0

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"

CFG_SEED="$PROJECT_DIR/seed/codex_config.seed.toml"
RULES_SEED="$PROJECT_DIR/seed/codex_rules.default.rules"
MATCHER="$PROJECT_DIR/.aitask-scripts/lib/codex_shipped_rules.py"
TESTROOT="$(mktemp -d)"
trap 'rm -rf "$TESTROOT"' EXIT

# The three tables older seeds shipped, verbatim.
LEGACY_RULES_TOML='
[[rules.prefix_rules]]
pattern = [{ token = "rm" }, { any_of = ["-rf", "-r", "-fr"] }]
decision = "prompt"
justification = "Recursive deletion requires approval"

[[rules.prefix_rules]]
pattern = [{ token = "git" }, { token = "push" }, { token = "--force" }]
decision = "prompt"
justification = "Force push requires approval"

[[rules.prefix_rules]]
pattern = [{ token = "git" }, { token = "reset" }, { token = "--hard" }]
decision = "prompt"
justification = "Hard reset requires approval"
'
USER_RULE_TOML='
[[rules.prefix_rules]]
pattern = [{ token = "gh" }, { token = "pr" }]
decision = "prompt"
'

# Stale seed copies, built from the current seeds.
OLD_CFG_SEED="$TESTROOT/old_codex_config.seed.toml"
{ cat "$CFG_SEED"; printf '%s' "$LEGACY_RULES_TOML"; } > "$OLD_CFG_SEED"
OLD_RULES_SEED="$TESTROOT/old_codex_rules.default.rules"
grep -v 'decision = "prompt"' "$RULES_SEED" > "$OLD_RULES_SEED"
HELPERS_ONLY="$TESTROOT/helpers_only.rules"
grep '^prefix_rule(pattern = \["\./\.aitask-scripts/' "$RULES_SEED" > "$HELPERS_ONLY"

HAVE_CODEX=0
command -v codex >/dev/null 2>&1 && HAVE_CODEX=1

# toml_has_rules <file> -> yes|no|INVALID
toml_has_rules() {
    python3 - "$1" <<'PY'
import sys, tomllib
try:
    d = tomllib.load(open(sys.argv[1], "rb"))
except Exception as e:
    print("INVALID: %s" % e); raise SystemExit(0)
print("yes" if "rules" in d else "no")
PY
}

# decision <rules file> <argv...> -> Codex's effective decision, or "none".
decision() {
    local rules="$1"; shift
    codex execpolicy check --rules "$rules" "$@" 2>/dev/null | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    print("ERROR"); raise SystemExit(0)
print(d.get("decision", "none"))'
}

# active_count <rules file> <pattern json> -> active rules with exactly this
# pattern, as "<n>:<decisions>" (via the shared Starlark reader).
active_count() {
    python3 - "$PROJECT_DIR/.aitask-scripts/lib" "$1" "$2" <<'PY'
import json, sys
sys.path.insert(0, sys.argv[1])
from allowlist_effective import codex_rules
want = json.loads(sys.argv[3])
hits = [d for p, d in codex_rules(open(sys.argv[2]).read()) if p == want]
print("%d:%s" % (len(hits), ",".join(hits)))
PY
}

# rules_fixture <name> <content> -> path of a rules file holding the helpers
# plus <content>.
rules_fixture() {
    local f="$TESTROOT/rules_$1.rules"
    { cat "$HELPERS_ONLY"; printf '%s\n' "$2"; } > "$f"
    echo "$f"
}

echo "=== Codex protective prompt rules (t2406) ==="

echo ""
echo "--- Group 0: seeds, the repo's own files, and the matcher's list ---"
for f in "$RULES_SEED" "$PROJECT_DIR/.codex/rules/default.rules"; do
    n="$(grep -c 'decision = "prompt"' "$f")"
    assert_eq "0: three prompt rules in ${f#"$PROJECT_DIR"/}" "3" "$n"
done
assert_eq "0: config seed has no rules table" "no" "$(toml_has_rules "$CFG_SEED")"
assert_eq "0: repo .codex/config.toml has no rules table" "no" \
    "$(toml_has_rules "$PROJECT_DIR/.codex/config.toml")"
assert_eq "0: repo rules file is byte-identical to the seed" "same" \
    "$(cmp -s "$RULES_SEED" "$PROJECT_DIR/.codex/rules/default.rules" && echo same || echo differ)"
assert_eq "0: SHIPPED equals the seed's prompt rules" "equal" "$(python3 - "$PROJECT_DIR/.aitask-scripts/lib" "$RULES_SEED" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from allowlist_effective import codex_rules
from codex_shipped_rules import SHIPPED, _norm
seed = sorted(str(_norm(p)) for p, d in codex_rules(open(sys.argv[2]).read()) if d == "prompt")
mine = sorted(str(_norm(p)) for p, _ in SHIPPED)
print("equal" if seed == mine else "differ: %r vs %r" % (seed, mine))
PY
)"
for f in "$RULES_SEED" "$PROJECT_DIR/.codex/rules/default.rules"; do
    out="$(python3 "$MATCHER" check "$f")"; rc=$?
    assert_eq "0: check on ${f#"$PROJECT_DIR"/} is verified (exit 0)" "0" "$rc"
    assert_eq "0: check on ${f#"$PROJECT_DIR"/} reports nothing" "" "$out"
done

# shellcheck source=/dev/null
source "$PROJECT_DIR/.aitask-scripts/aitask_setup.sh" --source-only
set +eu

# The removal list matches what the old seed actually shipped.
f="$TESTROOT/g0_legacy.toml"; printf '%s' "$LEGACY_RULES_TOML" > "$f"
merge_codex_settings "$CFG_SEED" "$f" >/dev/null 2>&1
assert_eq "0: every legacy table is recognised as retired" "3" "$CODEX_MERGE_RULES_DROPPED"

echo ""
echo "--- Group 1: Codex applies the shipped rules ---"
if (( HAVE_CODEX )); then
    for c in "rm -rf x" "rm -r x" "rm -fr x" "git push --force origin main" "git reset --hard HEAD"; do
        # shellcheck disable=SC2086  # word splitting is the point
        assert_eq "1: '$c' prompts" "prompt" "$(decision "$RULES_SEED" $c)"
    done
    for c in "rm x" "git push origin main" "git reset --soft HEAD"; do
        # shellcheck disable=SC2086
        assert_eq "1: '$c' is not matched" "none" "$(decision "$RULES_SEED" $c)"
    done
    assert_eq "1: a helper is still allowed" "allow" \
        "$(decision "$RULES_SEED" ./.aitask-scripts/aitask_ls.sh -v 15)"
else
    echo "SKIP: codex not installed — Group 1 and the execpolicy checks below are skipped"
fi

echo ""
echo "--- Group 2: merge_codex_rules adds the rules once, never over a user's ---"
f="$TESTROOT/g2_helpers.rules"; cp "$HELPERS_ONLY" "$f"
out="$(merge_codex_rules "$RULES_SEED" "$f" 2>&1)"
assert_contains "2: reports the added rules" "Added 3 protective prompt rule(s)" "$out"
for p in '["rm", ["-rf", "-r", "-fr"]]' '["git", "push", "--force"]' '["git", "reset", "--hard"]'; do
    assert_eq "2: $p active once" "1:prompt" "$(active_count "$f" "$p")"
done
out="$(merge_codex_rules "$RULES_SEED" "$f" 2>&1)"
assert_not_contains "2: a second merge adds nothing" "Added" "$out"
assert_eq "2: still active once after a second merge" "1:prompt" \
    "$(active_count "$f" '["git", "push", "--force"]')"

f="$(rules_fixture g2_forbid 'prefix_rule(pattern = ["git", "push", "--force"], decision = "forbidden", justification = "never")
prefix_rule(pattern = ["gh", "pr", "view"], decision = "prompt", justification = "Custom user rule")')"
out="$(merge_codex_rules "$RULES_SEED" "$f" 2>&1)"
assert_eq "2: a user's forbidden rule is kept, no prompt copy" "1:forbidden" \
    "$(active_count "$f" '["git", "push", "--force"]')"
assert_contains "2: the user's gh rule survives" "Custom user rule" "$(cat "$f")"
assert_not_contains "2: a forbidden rule is not reported as skipped" "No prompt for" "$out"

f="$(rules_fixture g2_def $'def f():\n    pass')"
out="$(merge_codex_rules "$RULES_SEED" "$f" 2>&1)"
assert_contains "2: an unverifiable file is reported" "Could not verify the shipped prompt rules" "$out"
assert_eq "2: nothing is appended to an unverifiable file" "0" "$(grep -c 'decision = "prompt"' "$f")"
f2="$TESTROOT/g2_def_missing_helper.rules"
grep -v 'aitask_ls.sh' "$f" > "$f2"
merge_codex_rules "$RULES_SEED" "$f2" >/dev/null 2>&1
assert_eq "2: helper rules still merge into an unverifiable file" "1" "$(grep -c 'aitask_ls.sh' "$f2")"

echo ""
echo "--- Group 3: merge_codex_settings drops the old tables ---"
f="$TESTROOT/g3.toml"; { printf 'model = "gpt-x"\n'; printf '%s' "$LEGACY_RULES_TOML"; } > "$f"
err="$(merge_codex_settings "$CFG_SEED" "$f" 2>&1 >/dev/null)"
assert_eq "3: rules table gone" "no" "$(toml_has_rules "$f")"
assert_contains "3: user key kept" 'model = "gpt-x"' "$(cat "$f")"
assert_eq "3: dropped count" "3" "$CODEX_MERGE_RULES_DROPPED"
assert_eq "3: nothing remaining" "0" "$CODEX_MERGE_RULES_REMAINING"
assert_not_contains "3: the merge itself announces nothing" "Dropped" "$err"
assert_not_contains "3: no marker line written" "#AIT_RULES" "$(cat "$f")"

f="$TESTROOT/g3_stale.toml"; { printf 'model = "gpt-x"\n'; printf '%s' "$LEGACY_RULES_TOML"; } > "$f"
merge_codex_settings "$OLD_CFG_SEED" "$f" >/dev/null 2>&1
assert_eq "3: a stale seed copy cannot add them back" "no" "$(toml_has_rules "$f")"
merge_codex_settings "$OLD_CFG_SEED" "$f" >/dev/null 2>&1
assert_eq "3: nor on a second merge" "no" "$(toml_has_rules "$f")"

f="$TESTROOT/g3_user.toml"; { printf '%s' "$LEGACY_RULES_TOML"; printf '%s' "$USER_RULE_TOML"; } > "$f"
merge_codex_settings "$CFG_SEED" "$f" >/dev/null 2>&1
assert_eq "3: a user's own entry is kept" "1" "$(grep -c 'token = "gh"' "$f")"
assert_eq "3: and counted as remaining" "1" "$CODEX_MERGE_RULES_REMAINING"
assert_eq "3: only the framework's were dropped" "3" "$CODEX_MERGE_RULES_DROPPED"
cp "$f" "$TESTROOT/g3_user.before"
merge_codex_settings "$CFG_SEED" "$f" >/dev/null 2>&1
assert_eq "3: a second merge changes nothing more" "same" \
    "$(cmp -s "$TESTROOT/g3_user.before" "$f" && echo same || echo differ)"

echo ""
echo "--- Group 4: the remove-only path touches nothing but the question server ---"
f="$TESTROOT/g4.toml"
{ printf 'model = "gpt-x"\nmcp_servers.aitask_questions.command = "q"\n'; printf '%s' "$LEGACY_RULES_TOML"; } > "$f"
cp "$f" "$TESTROOT/g4.orig"
out="$(apply_codex_config /dev/null "$f" remove 2>&1)"; rc=$?
assert_eq "4: dotted registration removed via the merge fallback" "0" "$rc"
assert_eq "4: registration gone" "no" "$(python3 -c "
import sys, tomllib
d = tomllib.load(open(sys.argv[1], 'rb'))
print('yes' if 'aitask_questions' in d.get('mcp_servers', {}) else 'no')" "$f")"
assert_eq "4: old rules entries kept by the remove-only rewrite" "yes" "$(toml_has_rules "$f")"
assert_eq "4: parsed equal to the original minus the server" "equal" "$(python3 - "$TESTROOT/g4.orig" "$f" <<'PY'
import sys, tomllib
o = tomllib.load(open(sys.argv[1], "rb")); c = tomllib.load(open(sys.argv[2], "rb"))
o["mcp_servers"].pop("aitask_questions", None)
if not o["mcp_servers"]:
    del o["mcp_servers"]
print("equal" if o == c else "differ: %r vs %r" % (o, c))
PY
)"
assert_not_contains "4: no cleanup announced" "Dropped" "$out"

# Through the Codex-not-installed opt-out (as test_setup_questions_server 13a).
d="$TESTROOT/g4_cli"; mkdir -p "$d/.aitask-scripts" "$d/aitasks/metadata" "$d/.codex"
printf 'codeagent_coauthor_domain: aitasks.io\n' > "$d/aitasks/metadata/project_config.yaml"
cp "$TESTROOT/g4.orig" "$d/.codex/config.toml"
state="$(
    SCRIPT_DIR="$d/.aitask-scripts"
    CODEX_QUESTIONS_FLAG=0; CODEX_QUESTIONS_ACTION=""; CODEX_QUESTIONS_OPTOUT_FAILED=0
    codex_questions_without_codex_setup "skipped (Codex CLI not installed)" >/dev/null 2>&1
    echo "${CODEX_QUESTIONS_ACTION}|${CODEX_QUESTIONS_OPTOUT_FAILED}"
)"
assert_eq "4: opt-out without Codex setup is not a failure" "unregister|0" "$state"
assert_eq "4: and the old rules entries are untouched there" "yes" "$(toml_has_rules "$d/.codex/config.toml")"

# --- setup_codex_cli fixtures -------------------------------------------------
# make_proj <name> <config seed> <rules seed> -> dir (a project Codex setup can run in)
make_proj() {
    local dir="$TESTROOT/proj_$1"
    rm -rf "$dir"
    mkdir -p "$dir/.aitask-scripts" "$dir/seed" "$dir/aitasks/metadata/codex_skills/aitask-pick"
    cp "$2" "$dir/aitasks/metadata/codex_config.seed.toml"
    cp "$3" "$dir/aitasks/metadata/codex_rules.default.rules"
    cp "$PROJECT_DIR/seed/codex_instructions.seed.md" "$PROJECT_DIR/seed/aitasks_agent_instructions.seed.md" "$dir/seed/"
    echo "# Pick skill" > "$dir/aitasks/metadata/codex_skills/aitask-pick/SKILL.md"
    printf 'codeagent_coauthor_domain: aitasks.io\n' > "$dir/aitasks/metadata/project_config.yaml"
    echo "$dir"
}
# run_setup <dir> <flag:1|0|""> -> combined output of setup_codex_cli (no TTY)
run_setup() {
    (
        SCRIPT_DIR="$1/.aitask-scripts"
        CODEX_QUESTIONS_FLAG="$2"; CODEX_QUESTIONS_ACTION=""; CODEX_QUESTIONS_OPTOUT_FAILED=0
        _setup_stdin_is_tty() { return 1; }
        setup_codex_cli < /dev/null
    ) 2>&1
}

echo ""
echo "--- Group 5: the real upgrade sequence with both seed copies stale ---"
d="$(make_proj g5 "$OLD_CFG_SEED" "$OLD_RULES_SEED")"
mkdir -p "$d/.codex/rules"
{ printf 'model = "gpt-x"\n'; printf '%s' "$LEGACY_RULES_TOML"; } > "$d/.codex/config.toml"
cp "$HELPERS_ONLY" "$d/.codex/rules/default.rules"
cp "$d/.codex/rules/default.rules" "$TESTROOT/g5_rules.before"

out="$(run_setup "$d" 0)"
assert_eq "5a: config tables dropped even from a stale seed" "no" "$(toml_has_rules "$d/.codex/config.toml")"
assert_eq "5a: a stale rules seed copy is not refreshed by setup" "same" \
    "$(cmp -s "$TESTROOT/g5_rules.before" "$d/.codex/rules/default.rules" && echo same || echo differ)"
assert_contains "5a: the cleanup is reported" "Dropped the framework's [[rules.prefix_rules]]" "$out"
assert_contains "5a: the stale rules seed is reported" "lacks 5 shipped prompt rule(s)" "$out"
assert_contains "5a: with the upgrade remedy" "'ait upgrade' refreshes it" "$out"
assert_not_contains "5a: never claims prompts were added" "protective prompt rule(s) to" "$out"
assert_not_contains "5a: never claims the rules live in default.rules" "live in .codex/rules/default.rules" "$out"

# The upgrade: the release tarball lands the new seed/ in the project, and
# install.sh's install_seed_codex_config overwrites both metadata copies.
cp "$CFG_SEED" "$RULES_SEED" "$d/seed/"
bash -c 'source "$1/install.sh" --source-only >/dev/null 2>&1; set +eu; INSTALL_DIR="$2"; install_seed_codex_config' \
    _ "$PROJECT_DIR" "$d" >/dev/null 2>&1
assert_eq "5b: install.sh refreshed the config seed copy" "same" \
    "$(cmp -s "$CFG_SEED" "$d/aitasks/metadata/codex_config.seed.toml" && echo same || echo differ)"
assert_eq "5b: install.sh refreshed the rules seed copy" "same" \
    "$(cmp -s "$RULES_SEED" "$d/aitasks/metadata/codex_rules.default.rules" && echo same || echo differ)"
out="$(run_setup "$d" 0)"
assert_contains "5b: setup then adds the prompt rules" "Added 3 protective prompt rule(s)" "$out"
assert_not_contains "5b: no stale-seed reminder" "lacks" "$out"
for p in '["rm", ["-rf", "-r", "-fr"]]' '["git", "push", "--force"]' '["git", "reset", "--hard"]'; do
    assert_eq "5b: $p active once" "1:prompt" "$(active_count "$d/.codex/rules/default.rules" "$p")"
done
assert_eq "5b: config still has no rules table" "no" "$(toml_has_rules "$d/.codex/config.toml")"

echo ""
echo "--- Group 6: a new config.toml from a stale or clean seed ---"
f="$TESTROOT/g6a/.codex/config.toml"; mkdir -p "$(dirname "$f")"
apply_codex_config "$OLD_CFG_SEED" "$f" keep >/dev/null 2>&1; rc=$?
assert_eq "6a: fresh keep from a stale seed succeeds" "0" "$rc"
assert_eq "6a: and drops the old tables" "no" "$(toml_has_rules "$f")"
assert_contains "6a: the SessionStart hook is kept" "aitask_session_hook.sh" "$(cat "$f")"
assert_contains "6a: the question server is kept" "aitask_questions" "$(cat "$f")"
d="$(make_proj g6a_cli "$OLD_CFG_SEED" "$RULES_SEED")"
out="$(run_setup "$d" "")"
assert_eq "6a: through setup_codex_cli, no rules table" "no" "$(toml_has_rules "$d/.codex/config.toml")"
assert_contains "6a: through setup_codex_cli, server registered" "aitask_questions" "$(cat "$d/.codex/config.toml")"

f="$TESTROOT/g6b/.codex/config.toml"; mkdir -p "$(dirname "$f")"
apply_codex_config "$CFG_SEED" "$f" keep >/dev/null 2>&1
assert_eq "6b: a clean seed is still copied verbatim" "same" \
    "$(cmp -s "$CFG_SEED" "$f" && echo same || echo differ)"
d="$(make_proj g6b_cli "$CFG_SEED" "$RULES_SEED")"
run_setup "$d" "" >/dev/null
assert_eq "6b: verbatim through setup_codex_cli too" "same" \
    "$(cmp -s "$CFG_SEED" "$d/.codex/config.toml" && echo same || echo differ)"

f="$TESTROOT/g6c/.codex/config.toml"; mkdir -p "$(dirname "$f")"
(
    _codex_toml_python() { :; }
    apply_codex_config "$OLD_CFG_SEED" "$f" keep >/dev/null 2>&1
)
assert_eq "6c: without a TOML parser the fresh copy stays verbatim" "same" \
    "$(cmp -s "$OLD_CFG_SEED" "$f" && echo same || echo differ)"

echo ""
echo "--- Group 7: a new rules file ---"
f="$TESTROOT/g7a.rules"
out="$(merge_codex_rules "$RULES_SEED" "$f" 2>&1)"
assert_eq "7: created from a current seed with the prompts" "3" "$(grep -c 'decision = "prompt"' "$f")"
assert_not_contains "7: no reminder for a current seed" "lacks" "$out"
f="$TESTROOT/g7b.rules"
out="$(merge_codex_rules "$OLD_RULES_SEED" "$f" 2>&1)"
assert_contains "7: created from a stale seed: all five variants reported" "lacks 5 shipped prompt rule(s)" "$out"

echo ""
echo "--- Group 8: the reminder is keyed on the shipped patterns ---"
seed8="$TESTROOT/g8_seed.rules"
{ cat "$HELPERS_ONLY"
  echo 'prefix_rule(pattern = ["gh", "pr", "view"], decision = "prompt", justification = "Custom")'
  echo 'prefix_rule(pattern = ["git", "reset", "--hard"], decision = "prompt", justification = "Hard reset requires approval")'
} > "$seed8"
f="$TESTROOT/g8.rules"; cp "$HELPERS_ONLY" "$f"
out="$(merge_codex_rules "$seed8" "$f" 2>&1)"
assert_contains "8: names the missing variants" "lacks 4 shipped prompt rule(s) ('rm -rf', 'rm -r', 'rm -fr', 'git push --force')" "$out"
assert_not_contains "8: not the one the seed carries" "'git reset --hard')" "$out"
f="$(rules_fixture g8_forbid 'prefix_rule(pattern = ["git", "push", "--force"], decision = "forbidden")')"
out="$(merge_codex_rules "$seed8" "$f" 2>&1)"
assert_not_contains "8: a forbidden user rule counts as present" "'git push --force'" "$out"

echo ""
echo "--- Group 9: the cleanup is announced only after the config is published ---"
f="$TESTROOT/g9a.toml"; { printf 'model = "gpt-x"\n'; printf '%s' "$LEGACY_RULES_TOML"; } > "$f"
cp "$f" "$TESTROOT/g9a.before"
out="$(
    _codex_config_check() { return 1; }
    apply_codex_config "$CFG_SEED" "$f" keep 2>&1; echo "RC:$?"
)"
assert_contains "9a: a rejected candidate fails" "RC:1" "$out"
assert_contains "9a: and says so" "Rejected" "$out"
assert_not_contains "9a: with no cleanup announced" "Dropped" "$out"
assert_eq "9a: the config is byte-identical" "same" \
    "$(cmp -s "$TESTROOT/g9a.before" "$f" && echo same || echo differ)"
out="$(apply_codex_config "$CFG_SEED" "$f" keep 2>&1)"; rc=$?
assert_eq "9b: the real path succeeds" "0" "$rc"
assert_contains "9b: and announces the cleanup" "Dropped the framework's [[rules.prefix_rules]]" "$out"
assert_eq "9b: the published file has no rules table" "no" "$(toml_has_rules "$f")"
f="$TESTROOT/g9b_user.toml"; { printf '%s' "$LEGACY_RULES_TOML"; printf '%s' "$USER_RULE_TOML"; } > "$f"
out="$(apply_codex_config "$CFG_SEED" "$f" keep 2>&1)"
assert_contains "9b: a user's leftover entry is warned about" "1 [[rules.prefix_rules]] table(s) remain" "$out"

echo ""
echo "--- Group 10: active rules decide; an allow is never overridden ---"
# (a) a commented-out copy does not count
f="$(rules_fixture g10a '# prefix_rule(pattern = ["git", "push", "--force"], decision = "prompt", justification = "Force push requires approval")')"
merge_codex_rules "$RULES_SEED" "$f" >/dev/null 2>&1
assert_eq "10a: exactly one active git push prompt" "1:prompt" "$(active_count "$f" '["git", "push", "--force"]')"
assert_contains "10a: the commented line is untouched" '# prefix_rule(pattern = ["git", "push", "--force"]' "$(cat "$f")"
if (( HAVE_CODEX )); then
    assert_eq "10a: codex prompts" "prompt" "$(decision "$f" git push --force x)"
    assert_eq "10a: codex matches one rule" "1" "$(codex execpolicy check --rules "$f" git push --force x | python3 -c 'import json,sys; print(len(json.load(sys.stdin)["matchedRules"]))')"
fi

# (b) a multi-line allow override keeps its decision, with no duplicate
ML=$'prefix_rule(\n    pattern = ["git", "push", "--force"],\n    decision = "allow",\n)'
f="$(rules_fixture g10b "$ML")"
out="$(merge_codex_rules "$RULES_SEED" "$f" 2>&1)"
assert_eq "10b: no second git push rule" "1:allow" "$(active_count "$f" '["git", "push", "--force"]')"
assert_eq "10b: the other shipped rules are added" "1:prompt" "$(active_count "$f" '["git", "reset", "--hard"]')"
assert_contains "10b: the skip is reported" "No prompt for 'git push --force'" "$out"
assert_contains "10b: as the same pattern" "is the same pattern" "$out"
if (( HAVE_CODEX )); then
    assert_eq "10b: codex keeps the user's allow" "allow" "$(decision "$f" git push --force x)"
    assert_eq "10b: codex prompts for reset" "prompt" "$(decision "$f" git reset --hard x)"
fi

# (c) pre-fix control: the old fixed-string check would append over the allow
f="$(rules_fixture g10c "$ML")"
while IFS= read -r line; do
    key="${line#*pattern = }"; key="${key%%, decision =*}"
    grep -qF "pattern = $key, decision =" "$f" || printf '%s\n' "$line" >> "$f"
done < <(grep 'decision = "prompt"' "$RULES_SEED")
assert_eq "10c: control: the fixed-string check duplicates" "2:allow,prompt" \
    "$(active_count "$f" '["git", "push", "--force"]')"
if (( HAVE_CODEX )); then
    assert_eq "10c: control: and codex then overrides the allow" "prompt" "$(decision "$f" git push --force x)"
fi

# (d) grouped rm rule, partial user allow
f="$(rules_fixture g10d 'prefix_rule(pattern = ["rm", "-rf"], decision = "allow")')"
out="$(merge_codex_rules "$RULES_SEED" "$f" 2>&1)"
assert_contains "10d: only the uncovered rm variants are added" \
    'prefix_rule(pattern = ["rm", ["-r", "-fr"]], decision = "prompt", justification = "Recursive deletion requires approval")' "$(cat "$f")"
assert_eq "10d: the grouped seed line is not added" "0" "$(active_count "$f" '["rm", ["-rf", "-r", "-fr"]]' | cut -d: -f1)"
assert_contains "10d: the skip is reported" "No prompt for 'rm -rf'" "$out"
assert_eq "10d: check: rm -rf skipped as same" "SKIPPED:rm -rf|same|[\"rm\", \"-rf\"]" \
    "$(python3 "$MATCHER" check "$f" | grep '^SKIPPED:rm')"
assert_not_contains "10d: check: no rm variant missing" "MISSING:rm" "$(python3 "$MATCHER" check "$f")"
cp "$f" "$TESTROOT/g10d.before"
merge_codex_rules "$RULES_SEED" "$f" >/dev/null 2>&1
assert_eq "10d: a second merge adds nothing" "same" \
    "$(cmp -s "$TESTROOT/g10d.before" "$f" && echo same || echo differ)"
if (( HAVE_CODEX )); then
    assert_eq "10d: codex: rm -rf stays allow" "allow" "$(decision "$f" rm -rf x)"
    assert_eq "10d: codex: rm -r prompts" "prompt" "$(decision "$f" rm -r x)"
    assert_eq "10d: codex: rm -fr prompts" "prompt" "$(decision "$f" rm -fr x)"
fi

# (e) a longer, more specific allow
f="$(rules_fixture g10e 'prefix_rule(pattern = ["rm", "-rf", "/tmp/scratch"], decision = "allow")')"
out="$(merge_codex_rules "$RULES_SEED" "$f" 2>&1)"
assert_contains "10e: check: skipped as narrower" "SKIPPED:rm -rf|narrower|" "$(python3 "$MATCHER" check "$f")"
assert_contains "10e: the skip is reported" "No prompt for 'rm -rf'" "$out"
assert_contains "10e: as an overlap" "overlaps it" "$out"
if (( HAVE_CODEX )); then
    assert_eq "10e: codex: the user's allow stands" "allow" "$(decision "$f" rm -rf /tmp/scratch)"
    assert_eq "10e: codex: rm -r prompts" "prompt" "$(decision "$f" rm -r x)"
fi

# (f) a broader allow
f="$(rules_fixture g10f 'prefix_rule(pattern = ["git"], decision = "allow")')"
out="$(merge_codex_rules "$RULES_SEED" "$f" 2>&1)"
chk="$(python3 "$MATCHER" check "$f")"
assert_contains "10f: check: push skipped as broader" 'SKIPPED:git push --force|broader|["git"]' "$chk"
assert_contains "10f: check: reset skipped as broader" 'SKIPPED:git reset --hard|broader|["git"]' "$chk"
assert_contains "10f: reported for push" "No prompt for 'git push --force'" "$out"
assert_contains "10f: reported for reset" "No prompt for 'git reset --hard'" "$out"
assert_contains "10f: as covering it" "covers it" "$out"
assert_eq "10f: the rm rule is added in full" "1:prompt" "$(active_count "$f" '["rm", ["-rf", "-r", "-fr"]]')"
assert_eq "10f: no git prompt added" "0" "$(grep -c '"git", "push"' "$f")"
out="$(merge_codex_rules "$RULES_SEED" "$f" 2>&1)"
assert_contains "10f: reported again on the next run (push)" "No prompt for 'git push --force'" "$out"
assert_contains "10f: reported again on the next run (reset)" "No prompt for 'git reset --hard'" "$out"
if (( HAVE_CODEX )); then
    assert_eq "10f: codex: push stays allow" "allow" "$(decision "$f" git push --force x)"
    assert_eq "10f: codex: reset stays allow" "allow" "$(decision "$f" git reset --hard x)"
fi

# (g) a grouped rule covering every variant, alternatives reordered
f="$(rules_fixture g10g 'prefix_rule(pattern = ["rm", ["-fr", "-rf", "-r"]], decision = "forbidden")')"
out="$(merge_codex_rules "$RULES_SEED" "$f" 2>&1)"
assert_eq "10g: no rm rule added" "1" "$(grep -c '"rm"' "$f")"
assert_not_contains "10g: nothing reported for rm" "No prompt for 'rm" "$out"
if (( HAVE_CODEX )); then
    assert_eq "10g: codex: forbidden" "forbidden" "$(decision "$f" rm -r x)"
fi

echo ""
echo "--- Group 11: a prompt-only merge keeps a symlinked file's link and a file's mode ---"
# Every helper rule is already present, so the protective rules are the only
# reason the file is rewritten -- the path every upgraded project takes.
d="$TESTROOT/g11"; mkdir -p "$d/real" "$d/.codex/rules"
cp "$HELPERS_ONLY" "$d/real/default.rules"
ln -s ../../real/default.rules "$d/.codex/rules/default.rules"
out="$(merge_codex_rules "$RULES_SEED" "$d/.codex/rules/default.rules" 2>&1)"
assert_contains "11a: the prompts are added" "Added 3 protective prompt rule(s)" "$out"
assert_not_contains "11a: no helper rule was needed" "helper rule(s)" "$out"
assert_eq "11a: the link is still a link" "link" "$([[ -L "$d/.codex/rules/default.rules" ]] && echo link || echo replaced)"
assert_eq "11a: its target got the prompts" "1:prompt" \
    "$(active_count "$d/real/default.rules" '["git", "reset", "--hard"]')"
assert_eq "11a: no staging temp left beside the target" "default.rules" "$(ls "$d/real")"
f="$TESTROOT/g11_mode.rules"; cp "$HELPERS_ONLY" "$f"; chmod 0640 "$f"
merge_codex_rules "$RULES_SEED" "$f" >/dev/null 2>&1
assert_eq "11b: the prompts are added to a 0640 file" "1:prompt" "$(active_count "$f" '["git", "push", "--force"]')"
assert_eq "11b: and it keeps its mode" "640" "$(stat -c %a "$f" 2>/dev/null || stat -f %Lp "$f")"
cp "$f" "$TESTROOT/g11_mode.before"
merge_codex_rules "$RULES_SEED" "$f" >/dev/null 2>&1
assert_eq "11b: a no-op merge leaves it byte-identical" "same" \
    "$(cmp -s "$TESTROOT/g11_mode.before" "$f" && echo same || echo differ)"
assert_eq "11b: and leaves no staging temp" "0" "$(find "$TESTROOT" -maxdepth 1 -name 'g11_mode.rules.*' | wc -l | tr -d ' ')"

echo ""
echo "--- Group 12: a config that held nothing but the old tables ---"
seed12="$TESTROOT/g12_legacy_only.seed.toml"; printf '%s' "$LEGACY_RULES_TOML" > "$seed12"
f="$TESTROOT/g12a/.codex/config.toml"; mkdir -p "$(dirname "$f")"
out="$(apply_codex_config "$seed12" "$f" keep 2>&1)"; rc=$?
assert_eq "12a: fresh keep from a legacy-only seed succeeds" "0" "$rc"
assert_eq "12a: the config is created" "yes" "$([[ -f "$f" ]] && echo yes || echo no)"
assert_eq "12a: and has no rules table" "no" "$(toml_has_rules "$f")"
assert_not_contains "12a: no empty-output failure" "empty output" "$out"
f="$TESTROOT/g12b.toml"; printf '%s' "$LEGACY_RULES_TOML" > "$f"
out="$(apply_codex_config "$seed12" "$f" keep 2>&1)"; rc=$?
assert_eq "12b: an existing legacy-only config is cleaned" "0:no" "$rc:$(toml_has_rules "$f")"
assert_contains "12b: and the cleanup announced" "Dropped the framework's [[rules.prefix_rules]]" "$out"
f="$TESTROOT/g12c.toml"; : > "$f"
apply_codex_config "$seed12" "$f" keep >/dev/null 2>&1; rc=$?
assert_eq "12c: an empty config merged with a legacy-only seed stays empty and valid" "0:no" "$rc:$(toml_has_rules "$f")"
f="$TESTROOT/g12d.toml"; printf 'model = "gpt-x"\n' > "$f"; cp "$f" "$TESTROOT/g12d.before"
mkdir -p "$TESTROOT/g12d_venv/bin"
printf '#!/bin/sh\nexit 0\n' > "$TESTROOT/g12d_venv/bin/python"; chmod +x "$TESTROOT/g12d_venv/bin/python"
(
    # An interpreter that exits 0 printing nothing (no marker line): still a failure.
    VENV_DIR="$TESTROOT/g12d_venv"
    merge_codex_settings "$CFG_SEED" "$f" >/dev/null 2>&1; echo "RC:$?"
) > "$TESTROOT/g12d.out"
assert_contains "12d: the silent merge is refused" "RC:1" "$(cat "$TESTROOT/g12d.out")"
assert_eq "12d: an empty result without the marker is still refused" "same" \
    "$(cmp -s "$TESTROOT/g12d.before" "$f" && echo same || echo differ)"

echo ""
echo "--- Group 13: a failed rules write reports no success, keeps the file, lets setup go on ---"
# setup_codex_cli calls `merge_codex_rules … || true`, which turns errexit off
# inside it, so every write there must be checked explicitly. Failures are
# injected at the cp/mv level (merge_codex_rules re-sources the atomic writer,
# so its functions cannot be stubbed), scoped to the rules file's staging temp
# (.default.rules.XXXXXX) or the rules file itself.
# INJECT=copy      -> copying into the rules temp fails
# INJECT="readonly"  -> the rules temp is made read-only right after it is filled
# INJECT=publish   -> the rename onto default.rules fails
cp() {
    local last="${*: -1}"
    if [[ "$last" == */.default.rules.* ]]; then
        case "${INJECT:-}" in
            copy) return 1 ;;
            readonly) command cp "$@" && chmod 0444 "$last"; return ;;
        esac
    fi
    command cp "$@"
}
mv() {
    if [[ "${INJECT:-}" == publish && "${*: -1}" == */default.rules ]]; then
        return 1
    fi
    command mv "$@"
}
leftovers() { find "$1" -name '.default.rules.*' | wc -l | tr -d ' '; }
# run_setup_errexit <dir> -> setup_codex_cli under `set -e` (as setup's main
# runs it), then a marker proving setup carried on past the rules step.
run_setup_errexit() {
    (
        SCRIPT_DIR="$1/.aitask-scripts"
        CODEX_QUESTIONS_FLAG=0; CODEX_QUESTIONS_ACTION=""; CODEX_QUESTIONS_OPTOUT_FAILED=0
        _setup_stdin_is_tty() { return 1; }
        set -e
        setup_codex_cli < /dev/null
        echo "SETUP_CONTINUED"
    ) 2>&1
}

d="$(make_proj g13a "$CFG_SEED" "$RULES_SEED")"
out="$(INJECT=copy run_setup_errexit "$d")"
assert_not_contains "13a: a failed fresh copy claims no creation" "Created .codex/rules/default.rules" "$out"
assert_contains "13a: it is reported" "Could not update .codex/rules/default.rules (could not copy the seed)" "$out"
assert_eq "13a: no rules file is left" "absent" "$([[ -e "$d/.codex/rules/default.rules" ]] && echo present || echo absent)"
assert_eq "13a: no staging temp is left" "0" "$(leftovers "$d/.codex")"
assert_contains "13a: setup carries on" "SETUP_CONTINUED" "$out"
assert_eq "13a: the config step still ran" "no" "$(toml_has_rules "$d/.codex/config.toml")"

if [[ "$(id -u)" != 0 ]]; then
    d="$(make_proj g13b "$CFG_SEED" "$RULES_SEED")"
    mkdir -p "$d/.codex/rules"; cp "$HELPERS_ONLY" "$d/.codex/rules/default.rules"
    cp "$HELPERS_ONLY" "$TESTROOT/g13b.before"
    out="$(INJECT="readonly" run_setup_errexit "$d")"
    assert_not_contains "13b: a failed prompt append claims nothing added" "protective prompt rule(s) to" "$out"
    assert_contains "13b: it is reported" "(could not append a protective prompt rule)" "$out"
    assert_eq "13b: the rules file is unchanged" "same" \
        "$(cmp -s "$TESTROOT/g13b.before" "$d/.codex/rules/default.rules" && echo same || echo differ)"
    assert_eq "13b: no staging temp is left" "0" "$(leftovers "$d/.codex")"
    assert_contains "13b: setup carries on" "SETUP_CONTINUED" "$out"

    f="$TESTROOT/g13c/default.rules"; mkdir -p "$(dirname "$f")"
    grep -v 'aitask_ls.sh' "$HELPERS_ONLY" > "$f"; cp "$f" "$TESTROOT/g13c.before"
    out="$( { INJECT="readonly" merge_codex_rules "$RULES_SEED" "$f" || true; echo "CALLER_CONTINUED"; } 2>&1 )"
    assert_not_contains "13c: a failed helper append claims no merge" "Merged" "$out"
    assert_contains "13c: it is reported" "(could not append a helper rule)" "$out"
    assert_eq "13c: the rules file is unchanged" "same" \
        "$(cmp -s "$TESTROOT/g13c.before" "$f" && echo same || echo differ)"
    assert_eq "13c: no staging temp is left" "0" "$(leftovers "$(dirname "$f")")"
    assert_contains "13c: the caller carries on" "CALLER_CONTINUED" "$out"
else
    echo "SKIP: running as root — read-only injection (13b, 13c) cannot fail a write"
fi

f="$TESTROOT/g13d/default.rules"; mkdir -p "$(dirname "$f")"
cp "$HELPERS_ONLY" "$f"; cp "$f" "$TESTROOT/g13d.before"
out="$( { INJECT=publish merge_codex_rules "$RULES_SEED" "$f"; echo "RC:$?"; } 2>&1 )"
assert_contains "13d: a failed publish returns failure" "RC:1" "$out"
assert_not_contains "13d: and claims nothing added" "protective prompt rule(s) to" "$out"
assert_contains "13d: it is reported" "(could not write the file)" "$out"
assert_eq "13d: the rules file is unchanged" "same" \
    "$(cmp -s "$TESTROOT/g13d.before" "$f" && echo same || echo differ)"
assert_eq "13d: no staging temp is left" "0" "$(leftovers "$(dirname "$f")")"
f="$TESTROOT/g13e/default.rules"; mkdir -p "$(dirname "$f")"
out="$( { INJECT=publish merge_codex_rules "$RULES_SEED" "$f"; echo "RC:$?"; } 2>&1 )"
assert_contains "13e: a failed fresh publish returns failure" "RC:1" "$out"
assert_not_contains "13e: and claims no creation" "Created" "$out"
assert_eq "13e: no rules file, no temp" "absent:0" \
    "$([[ -e "$f" ]] && echo present || echo absent):$(leftovers "$(dirname "$f")")"
unset -f cp mv

echo ""
echo "========================================="
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
echo "========================================="
[[ "$FAIL" -eq 0 ]] || exit 1
echo "ALL TESTS PASSED"
