#!/usr/bin/env bash
# test_update_frontmatter_keys.sh - the writer's key-set agreement preflight
# (lib/frontmatter_keys.sh) for EVERY frontmatter field, not only the
# integration_* ones test_integration_fields_roundtrip.sh pins.
#
# aitask_update.sh reads frontmatter with a line regex and rebuilds the block
# from what it saw. A key YAML reads but the regex cannot see is dropped by any
# unrelated update -- and a modeled one is reset to its default (`"priority":
# low` became `priority: medium`). A column-0 `key:` line inside another value's
# multi-line quoted scalar is the reverse: only the regex sees it, and the
# rewrite would promote it into a real key. Each refusal case below first proves
# that YAML really reads the file the way the case claims (so it cannot pass
# vacuously), then proves the update writes nothing: task bytes, labels.txt.
#
# Run: bash tests/test_update_frontmatter_keys.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=lib/scratch_cwd.sh
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
# shellcheck source=lib/fixture_root.sh
. "$PROJECT_DIR/tests/lib/fixture_root.sh"

PASS=0
FAIL=0
TOTAL=0
CLEANUP_DIRS=()

cleanup() {
    local d
    for d in "${CLEANUP_DIRS[@]:-}"; do
        [[ -n "$d" && -d "$d" ]] && rm -rf "$d"
    done
}
trap cleanup EXIT

UPD="$PROJECT_DIR/.aitask-scripts/aitask_update.sh"
LIB="$PROJECT_DIR/.aitask-scripts/lib"

# The lib under test, for the fast-path and policy unit cases. python_resolve.sh
# supplies resolve_python (aitask_update.sh gets it through task_utils.sh).
# shellcheck source=../.aitask-scripts/lib/python_resolve.sh
. "$LIB/python_resolve.sh"
# shellcheck source=../.aitask-scripts/lib/frontmatter_keys.sh
. "$LIB/frontmatter_keys.sh"

PY="$(resolve_python 2>/dev/null || true)"
HAVE_PARSER=no
if [[ -n "$PY" ]] && "$PY" -c 'import yaml' >/dev/null 2>&1; then
    HAVE_PARSER=yes
fi

digest() { cksum < "$1"; }

# What YAML (task_yaml, universal newlines -- as every YAML consumer reads the
# file) sees for <key>: the value's repr, ABSENT, NOFM (no frontmatter) or ERROR.
yaml_reads() { # yaml_reads <file> <key>
    "$PY" -I -c '
import sys
sys.path.append(sys.argv[1])
import task_yaml
try:
    with open(sys.argv[2], encoding="utf-8") as fh:
        r = task_yaml.parse_frontmatter(fh.read())
except Exception:
    print("ERROR"); sys.exit(0)
if r is None:
    print("NOFM"); sys.exit(0)
m = r[0]
print(repr(m[sys.argv[3]]) if sys.argv[3] in m else "ABSENT")
' "$LIB" "$1" "$2"
}

route_of() { # route_of <file> -> fast | parser
    if frontmatter_keys_canonical "$1"; then echo fast; else echo parser; fi
}

fixture_root_init
REPO="$(fixture_mktemp_d test_update_frontmatter_keys)"
git init --quiet "$REPO"
git -C "$REPO" config user.email "test@test.com"
git -C "$REPO" config user.name "Test"
git -C "$REPO" config commit.gpgsign false
mkdir -p "$REPO/aitasks/metadata" "$REPO/aitasks/t80"
: > "$REPO/aitasks/metadata/labels.txt"
printf 'feature\nbug\nchore\ntest\nmanual_verification\n' > "$REPO/aitasks/metadata/task_types.txt"
git -C "$REPO" add -A
git -C "$REPO" commit -q -m "chore: seed (t1)"

upd() { ( cd "$REPO" && "$UPD" "$@" ); }

# The base frontmatter carries NO priority and NO boardcol line, so a case that
# hides one of them is the only place either reader can find it.
BASE_LINES='effort: medium
issue_type: feature
status: Ready
labels: []
created_at: 2026-12-01 08:00
updated_at: 2026-12-01 08:00'

n=100
# write_case <frontmatter bytes, printf-%b-escaped> -> sets CASE_FILE / CASE_ID.
# The case's own lines go FIRST, then the plain base lines.
write_case() {
    n=$((n + 1))
    CASE_ID=$n
    CASE_FILE="$REPO/aitasks/t${n}_case.md"
    printf -- '---\n%b\n%s\n---\n\nBody.\n' "$1" "$BASE_LINES" > "$CASE_FILE"
}

# refused <desc> -- the update must fail and write nothing.
refused() {
    local desc="$1" before out rc
    before="$(digest "$CASE_FILE")"
    out="$(upd --batch "$CASE_ID" --priority high --add-label brandnew --silent 2>&1 >/dev/null)"
    rc=$?
    assert_exit_nonzero_rc "$desc: refused" "$rc"
    assert_contains "$desc: the refusal names the key-set check" "frontmatter keys:" "$out"
    assert_eq "$desc: task file byte-unchanged" "$before" "$(digest "$CASE_FILE")"
    assert_eq "$desc: labels.txt untouched" "" "$(cat "$REPO/aitasks/metadata/labels.txt")"
}

# ============================================================
# Part A - hidden keys and promoted keys are refused
# ============================================================
echo "--- Part A: refusals ---"

if [[ "$HAVE_PARSER" != yes ]]; then
    echo "SKIP: Part A needs python3 with PyYAML (the preflight fails open without it)"
else
    # A key the line regex cannot see (YAML-only): YAML reads priority 'low'.
    hidden_priority_case() { # hidden_priority_case <desc> <lines>
        write_case "$2"
        assert_eq "precondition [$1]: YAML reads the hidden priority" "'low'" \
            "$(yaml_reads "$CASE_FILE" priority)"
        assert_eq "precondition [$1]: routed to the parser" "parser" "$(route_of "$CASE_FILE")"
        refused "$1"
    }
    hidden_priority_case "a quoted key" '"priority": low'
    hidden_priority_case "an escaped key" '"pri\\x6frity": low'
    hidden_priority_case "a space before the colon" 'priority : low'
    hidden_priority_case "an explicit ? key" '? priority\n: low'
    hidden_priority_case "a U+2028-joined key" 'boardidx: 5\xe2\x80\xa8priority: low'
    hidden_priority_case "a NEL-joined key" 'boardidx: 5\xc2\x85priority: low'
    hidden_priority_case "a lone-CR-joined key" 'boardidx: 5\rpriority: low'
    hidden_priority_case "a comment, U+2028, then a quoted key" '# note\xe2\x80\xa8"priority": low'
    hidden_priority_case "a comment, NEL, then a quoted key" '# note\xc2\x85"priority": low'
    hidden_priority_case "a comment, lone CR, then a quoted key" '# note\r"priority": low'

    # A uniformly indented mapping: YAML reads it, the column-0 regex sees nothing.
    n=$((n + 1)); CASE_ID=$n; CASE_FILE="$REPO/aitasks/t${n}_case.md"
    printf -- '---\n  "priority": low\n  effort: medium\n  issue_type: feature\n  status: Ready\n---\n\nBody.\n' > "$CASE_FILE"
    assert_eq "precondition [an indented mapping]: YAML reads priority" "'low'" \
        "$(yaml_reads "$CASE_FILE" priority)"
    refused "a uniformly indented mapping"

    # A key only the line regex sees (writer-only): a column-0 boardcol line
    # inside a double-quoted scalar. YAML folds it into the contributor value.
    promoted_case() { # promoted_case <desc> <lines>
        write_case "$2"
        assert_eq "precondition [$1]: YAML has no boardcol key" "ABSENT" \
            "$(yaml_reads "$CASE_FILE" boardcol)"
        assert_eq "precondition [$1]: routed to the parser" "parser" "$(route_of "$CASE_FILE")"
        refused "$1"
    }
    promoted_case "a quote opened on the same line" 'contributor: "x\nboardcol: now"'
    promoted_case "a quote opened after an anchor" 'contributor: &a "x\nboardcol: now"'
    promoted_case "a quote opened after a tag" 'contributor: !!str "x\nboardcol: now"'
    promoted_case "a quote opened on an indented continuation line" 'contributor:\n  "x\nboardcol: now"'

    # A fully CRLF file: the line parser sees no frontmatter (`---\r`), YAML
    # reads one through universal newlines.
    n=$((n + 1)); CASE_ID=$n; CASE_FILE="$REPO/aitasks/t${n}_case.md"
    printf -- '---\r\npriority: low\r\nstatus: Ready\r\n---\r\n\r\nBody.\r\n' > "$CASE_FILE"
    assert_eq "precondition [CRLF]: YAML reads priority" "'low'" "$(yaml_reads "$CASE_FILE" priority)"
    assert_eq "precondition [CRLF]: routed to the parser" "parser" "$(route_of "$CASE_FILE")"
    refused "a fully CRLF file"

    # Lone CR throughout: awk's first "line" is the whole file, so it must not
    # leave through the "first line is not ---" shortcut.
    n=$((n + 1)); CASE_ID=$n; CASE_FILE="$REPO/aitasks/t${n}_case.md"
    printf -- '---\rpriority: high\r"status": Done\r---\r\rBody\r' > "$CASE_FILE"
    assert_eq "precondition [lone CR]: YAML reads status" "'Done'" "$(yaml_reads "$CASE_FILE" status)"
    assert_eq "precondition [lone CR]: routed to the parser" "parser" "$(route_of "$CASE_FILE")"
    refused "a file using lone CR throughout"

    # The parent rewrite: completing a child rewrites its parent, so a parent
    # the writer cannot preserve refuses the CHILD's update before any write.
    printf -- '---\n"priority": low\neffort: medium\nissue_type: feature\nstatus: Implementing\nlabels: []\nchildren_to_implement: [t80_1]\ncreated_at: 2026-12-01 08:00\nupdated_at: 2026-12-01 08:00\n---\n\nParent.\n' \
        > "$REPO/aitasks/t80_parent.md"
    printf -- '---\npriority: medium\neffort: low\nissue_type: feature\nstatus: Implementing\nlabels: []\ncreated_at: 2026-12-01 08:00\nupdated_at: 2026-12-01 08:00\n---\n\nChild.\n' \
        > "$REPO/aitasks/t80/t80_1_kid.md"
    pbefore="$(digest "$REPO/aitasks/t80_parent.md")"
    cbefore="$(digest "$REPO/aitasks/t80/t80_1_kid.md")"
    out="$(upd --batch 80_1 --status Done --add-label brandnew --silent 2>&1 >/dev/null)"
    rc=$?
    assert_exit_nonzero_rc "child Done under a quoted-key parent: refused" "$rc"
    assert_contains "...the refusal names the parent's key-set check" "frontmatter keys:" "$out"
    assert_eq "...the child is byte-unchanged" "$cbefore" "$(digest "$REPO/aitasks/t80/t80_1_kid.md")"
    assert_eq "...the parent is byte-unchanged" "$pbefore" "$(digest "$REPO/aitasks/t80_parent.md")"
    assert_eq "...labels.txt untouched" "" "$(cat "$REPO/aitasks/metadata/labels.txt")"
fi

# ============================================================
# Part B - forms both readers agree on still update
# ============================================================
echo "--- Part B: agreeing forms update ---"

agrees() { # agrees <desc> <lines> <expected route>
    write_case "$2"
    assert_eq "[$1]: route" "$3" "$(route_of "$CASE_FILE")"
    upd --batch "$CASE_ID" --priority high --silent >/dev/null 2>&1
    rc=$?
    assert_exit_zero_rc "[$1]: updates" "$rc"
    if [[ "$HAVE_PARSER" == yes ]]; then
        assert_eq "[$1]: YAML reads the new priority" "'high'" "$(yaml_reads "$CASE_FILE" priority)"
    fi
}
agrees "a canonical file" 'boardcol: now' fast
agrees "an empty quoted assigned_to" "assigned_to: ''" parser
agrees "an artifacts block" 'artifacts:\n  - handle: art:x\n    path: y' parser
agrees "a non-ASCII contributor" 'contributor: \xc3\x85sa' parser
agrees "an apostrophe in a single-line flow list" "file_references: [docs/O'Brien.md]" parser
if [[ "$HAVE_PARSER" == yes ]]; then
    assert_eq "the artifacts block survives the rewrite" "[{'handle': 'art:x', 'path': 'y'}]" \
        "$(yaml_reads "$REPO/aitasks/t$((n - 2))_case.md" artifacts)"
fi

# ============================================================
# Part C - fast-path routing and the fail-open policy (unit)
# ============================================================
echo "--- Part C: routing and policy ---"

unit_file() { # unit_file <raw bytes, printf-%b> -> path
    n=$((n + 1))
    printf -- '%b' "$1" > "$REPO/u$n.md"
    printf '%s' "$REPO/u$n.md"
}
f="$(unit_file '---\npriority: high\n\t"status": Done\n---\n\nB\n')"
assert_eq "a tab-led line routes to the parser" "parser" "$(route_of "$f")"
f="$(unit_file '--- \npriority: high\n---\n\nB\n')"
assert_eq "a '--- ' first line takes the shortcut (no reader sees frontmatter)" "fast" "$(route_of "$f")"
if [[ "$HAVE_PARSER" == yes ]]; then
    assert_eq "...precondition: YAML sees no frontmatter there" "NOFM" "$(yaml_reads "$f" priority)"
fi
f="$(unit_file '\xef\xbb\xbf---\npriority: high\n---\n\nB\n')"
assert_eq "a BOM before --- takes the shortcut (no reader sees frontmatter)" "fast" "$(route_of "$f")"
if [[ "$HAVE_PARSER" == yes ]]; then
    assert_eq "...precondition: YAML sees no frontmatter there" "NOFM" "$(yaml_reads "$f" priority)"
fi
f="$(unit_file '---\npriority: high\nlabels: [a, b]\n# a comment\nboardcol:\n---\n\nB \xe2\x80\x94 non-ASCII body\n')"
assert_eq "canonical lines, a comment and a non-ASCII BODY take the fast path" "fast" "$(route_of "$f")"

# Fail-open on a frontmatter YAML cannot parse: there is no YAML view to lose.
if [[ "$HAVE_PARSER" == yes ]]; then
    f="$(unit_file '---\nlabels: [a\npriority: high\n---\n\nB\n')"
    assert_eq "an unclosed flow list routes to the parser" "parser" "$(route_of "$f")"
    assert_eq "...precondition: YAML cannot parse it" "ERROR" "$(yaml_reads "$f" priority)"
    frontmatter_keys_preflight "$f" "labels priority" >/dev/null 2>&1
    assert_exit_zero_rc "...and the preflight fails open (documented policy)" "$?"
fi

# ============================================================
# Part D - a validator failure is never an all-clear
# ============================================================
echo "--- Part D: validator failures ---"

if [[ "$HAVE_PARSER" == yes ]]; then
    # A non-ASCII key under an ASCII stdout: the disagreement must still print,
    # so the update is refused (it used to crash the glue and fail open).
    write_case '"priority": low\n"caf\xc3\xa9": x'
    assert_eq "precondition [ascii stdout]: YAML reads the hidden priority" "'low'" \
        "$(yaml_reads "$CASE_FILE" priority)"
    before="$(digest "$CASE_FILE")"
    out="$(PYTHONIOENCODING=ascii upd --batch "$CASE_ID" --effort high --silent 2>&1 >/dev/null)"
    rc=$?
    assert_exit_nonzero_rc "[ascii stdout] a non-ASCII hidden key is still refused" "$rc"
    assert_contains "[ascii stdout] ...naming the key ASCII-escaped" "caf\\xe9" "$out"
    assert_eq "[ascii stdout] ...and the file is byte-unchanged" "$before" "$(digest "$CASE_FILE")"
fi

# A validator that crashes (or prints off-protocol output) refuses, even on a
# file both readers would agree on.
STUB="$(fixture_mktemp_d test_update_frontmatter_keys_py)"
printf '#!/bin/sh\nexit 1\n' > "$STUB/crash"
printf '#!/bin/sh\necho hello\n' > "$STUB/garbage"
chmod +x "$STUB/crash" "$STUB/garbage"
f="$(unit_file "---\nassigned_to: ''\npriority: high\n---\n\nB\n")"
assert_eq "precondition: the file routes to the parser" "parser" "$(route_of "$f")"
for kind in crash garbage; do
    out="$(_AIT_RESOLVED_PYTHON="$STUB/$kind" frontmatter_keys_preflight "$f" "assigned_to priority")"
    rc=$?
    assert_exit_nonzero_rc "a validator failure ($kind) refuses" "$rc"
    assert_contains "...saying it could not check" "could not check" "$out"
done
# ...while a validator that explicitly reports "no parser" keeps the documented
# fail-open with a warning.
printf '#!/bin/sh\necho UNREADABLE:parser_unavailable\nexit 3\n' > "$STUB/noyaml"
chmod +x "$STUB/noyaml"
err="$(_AIT_RESOLVED_PYTHON="$STUB/noyaml" frontmatter_keys_preflight "$f" "assigned_to priority" 2>&1 >/dev/null)"
rc=$?
assert_exit_zero_rc "an explicit parser_unavailable fails open" "$rc"
assert_contains "...with a warning" "without python3 and PyYAML" "$err"

# ============================================================
# Part E - only a MISSING PyYAML is "no parser"
# ============================================================
echo "--- Part E: import failures ---"

if [[ "$HAVE_PARSER" == yes ]]; then
    PYSTUB="$(fixture_mktemp_d test_update_frontmatter_keys_pystub)"
    mkdir -p "$PYSTUB/shadow" "$PYSTUB/noyaml" "$PYSTUB/badyaml" "$PYSTUB/badlib"
    printf 'raise RuntimeError("shadow task_yaml")\n' > "$PYSTUB/shadow/task_yaml.py"
    printf 'raise ModuleNotFoundError("No module named %s", name="yaml")\n' "'yaml'" > "$PYSTUB/noyaml/yaml.py"
    printf 'raise RuntimeError("broken yaml install")\n' > "$PYSTUB/badyaml/yaml.py"
    # The framework lib dir with its task_yaml raising at import.
    cp "$LIB"/*.py "$PYSTUB/badlib/" 2>/dev/null
    printf 'raise RuntimeError("task_yaml init failure")\n' > "$PYSTUB/badlib/task_yaml.py"

    write_case '"priority": low'
    before="$(digest "$CASE_FILE")"

    # A task_yaml elsewhere on the path does not replace the framework's own.
    out="$(PYTHONPATH="$PYSTUB/shadow" upd --batch "$CASE_ID" --effort high --silent 2>&1 >/dev/null)"
    assert_exit_nonzero_rc "[shadow task_yaml] the framework module is used: still refused" "$?"
    assert_contains "[shadow task_yaml] ...by the key check" "frontmatter keys" "$out"
    assert_eq "[shadow task_yaml] ...file byte-unchanged" "$before" "$(digest "$CASE_FILE")"

    # The framework's task_yaml failing at import is a validator failure.
    out="$(_AIT_FRONTMATTER_KEYS_LIB_DIR="$PYSTUB/badlib" frontmatter_keys_preflight "$CASE_FILE" "effort")"
    assert_exit_nonzero_rc "[task_yaml import error] refused" "$?"
    assert_contains "[task_yaml import error] ...as could-not-check" "could not check" "$out"

    # A yaml module that is present but fails is not "no parser" either...
    out="$(PYTHONPATH="$PYSTUB/badyaml" frontmatter_keys_preflight "$CASE_FILE" "effort")"
    assert_exit_nonzero_rc "[broken PyYAML] refused" "$?"
    assert_contains "[broken PyYAML] ...as could-not-check" "could not check" "$out"
    # ...while a genuinely missing PyYAML keeps the documented fail-open.
    err="$(PYTHONPATH="$PYSTUB/noyaml" frontmatter_keys_preflight "$CASE_FILE" "effort" 2>&1 >/dev/null)"
    assert_exit_zero_rc "[missing PyYAML] fails open" "$?"
    assert_contains "[missing PyYAML] ...with the warning" "without python3 and PyYAML" "$err"

    # The integration glue applies the same rule.
    (
        # shellcheck source=../.aitask-scripts/lib/integration_fields.sh
        . "$LIB/integration_fields.sh"
        _AIT_INTEGRATION_LIB_DIR="$PYSTUB/badlib"
        _integration_glue agree "$CASE_FILE" "" "" "" ""
        echo "rc=$?"
    ) > "$PYSTUB/int.out" 2>/dev/null
    assert_not_contains "[integration glue, task_yaml import error] not reported as no-parser" \
        "parser_unavailable" "$(cat "$PYSTUB/int.out")"
    (
        # shellcheck source=../.aitask-scripts/lib/integration_fields.sh
        . "$LIB/integration_fields.sh"
        PYTHONPATH="$PYSTUB/noyaml" _integration_glue agree "$CASE_FILE" "" "" "" ""
        echo "rc=$?"
    ) > "$PYSTUB/int2.out" 2>/dev/null
    assert_contains "[integration glue, missing PyYAML] still no-parser" \
        "UNREADABLE:parser_unavailable" "$(cat "$PYSTUB/int2.out")"
else
    echo "SKIP: Part E needs python3 with PyYAML"
fi

echo ""
echo "===================="
echo "Passed: $PASS / $TOTAL"
if [[ "$FAIL" -ne 0 ]]; then
    echo "Failed: $FAIL"
    echo "===================="
    exit 1
fi
echo "===================="
