#!/usr/bin/env bash
# test_trail_command.sh — `ait trail` (aitask_trail.sh, t2540).
#
# 1. Argument forms: the wrapper is copied beside a stub gatherer that prints
#    the argv it received, so what each verb delegates is pinned exactly.
# 2. Usage errors exit 2 with the usage on stderr and nothing on stdout.
# 3. `--help` is the ONE owner of the trail line protocol. The sitrep skill's
#    `>d` step stopped restating the line meanings and points here instead, so
#    the help must cover every line prefix and every meaning that step stated
#    before (the t2540 pre-phase inventory below), and every prefix the reader
#    verbs can emit.
# 4. The dispatcher route: `ait trail` is on the update-check skip list, so no
#    update notice can precede a protocol line on stdout.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
SCRIPTS="$PROJECT_DIR/.aitask-scripts"

PASS=0
FAIL=0
TOTAL=0
# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"

TMP="$(mktemp -d "${TMPDIR:-/tmp}/ait_trail_cmd_XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

# --- 1. argument forms -------------------------------------------------------

mkdir -p "$TMP/bin"
cp "$SCRIPTS/aitask_trail.sh" "$TMP/bin/aitask_trail.sh"
cat > "$TMP/bin/aitask_trail_gather.sh" <<'EOF'
#!/usr/bin/env bash
printf 'ARGV:'
printf '[%s]' "$@"
printf '\n'
EOF
chmod +x "$TMP/bin/aitask_trail.sh" "$TMP/bin/aitask_trail_gather.sh"
W="$TMP/bin/aitask_trail.sh"

echo "=== 1. delegation ==="
assert_eq "member-of: ids become one --tasks list" \
    "ARGV:[membership][--tasks][2523,t2540,2525_1,proj#4]" \
    "$("$W" member-of 2523 t2540 2525_1 'proj#4')"
assert_eq "member-of --format human (either position)" \
    "ARGV:[membership][--tasks][2523,7][--format][human]" \
    "$("$W" member-of --format human 2523 7)"
assert_eq "member-of --format=lines" \
    "ARGV:[membership][--tasks][9][--format][lines]" \
    "$("$W" member-of 9 --format=lines)"
assert_eq "next: art: handle passes through" \
    "ARGV:[critical-path][--trail][art:trail-x][--open-members]" \
    "$("$W" next art:trail-x)"
assert_eq "next: bare trail- handle is normalized" \
    "ARGV:[critical-path][--trail][art:trail-x][--open-members]" \
    "$("$W" next trail-x)"
assert_eq "drift: normalized handle" \
    "ARGV:[drift][--trail][art:trail-y]" "$("$W" drift trail-y)"
assert_contains "--help prints the usage, then the gatherer's protocol" \
    "ARGV:[protocol]" "$("$W" --help)"
# Captured whole, then cut: a `| head -1` would close the pipe before the
# wrapper finished writing and let a failing helper hide behind a good first line.
rc=0; stub_help="$("$W" --help)" || rc=$?
assert_eq "--help exits 0" "0" "$rc"
assert_eq "--help starts with the usage" "Usage:" "${stub_help%%$'\n'*}"

# --- 2. usage errors ---------------------------------------------------------

echo "=== 2. usage errors ==="
usage_case() {
    local label="$1"; shift
    local out err rc
    set +e
    out="$("$W" "$@" 2>"$TMP/err")"; rc=$?
    set -e
    err="$(cat "$TMP/err")"
    assert_eq "$label: exit 2" "2" "$rc"
    assert_eq "$label: nothing on stdout" "" "$out"
    assert_contains "$label: usage on stderr" "Usage:" "$err"
}
usage_case "no command"
usage_case "unknown command" frobnicate
usage_case "member-of without ids" member-of
usage_case "member-of unknown flag" member-of 1 --bogus
usage_case "member-of bad format" member-of 1 --format xml
usage_case "member-of comma list" member-of 1,2
usage_case "next without handle" next
usage_case "next with two handles" next trail-a trail-b
usage_case "next with a flag as handle" next --deep
usage_case "drift without handle" drift

# --- 3. the help owns the protocol -------------------------------------------

echo "=== 3. protocol coverage ==="
HELP="$(cd "$PROJECT_DIR" && "$SCRIPTS/aitask_trail.sh" --help)"

# Pre-phase inventory (t2540): every line prefix the sitrep skill's `>d` step 2
# explained before it became a pointer here.
for prefix in IN_TRAIL NO_TRAIL UNKNOWN MEMBERSHIP TRAIL FRESHNESS HIGHLIGHT \
              NOT_IN_TRAIL NEXT IN_PROGRESS ON_HOLD BLOCKER BLOCKED_BY PATH \
              ADVISORY LANDED RELEASED OUTSIDE XDEP SUPERSEDED SUMMARY ERROR; do
    assert_contains_re "help documents the $prefix: line" "(^|[^A-Z_])${prefix}:" "$HELP"
done
# ... plus the one prefix only `next` prints.
assert_contains "help documents TITLE:" "TITLE:<the trail's current title>" "$HELP"

# ... and every meaning that step stated.
while IFS= read -r phrase; do
    [[ -n "$phrase" ]] || continue
    assert_contains "help states: $phrase" "$phrase" "$HELP"
done <<'EOF'
Only trails owned by THIS project are searched
NO_TRAIL is printed ONLY after a complete scan
A ref of ANOTHER project is always UNKNOWN
scan=<complete|partial|failed>
NEXT is PICK ELIGIBILITY
Every NEXT carries the TRAIL's freshness
never derive one from the other
IN_PROGRESS (already Implementing) and ON_HOLD (any other status) are clear
of blockers and are NOT pick advice
| released | unresolved | blocked | unverified | in_progress | on_hold |
BLOCKER is transitive
an OUTSIDE ref is never pick
`...|depends|unresolved|bundled`
Never offer that dependent as a pick
PATH: a task that must land before a highlighted one
may lie outside the
ADVISORY: a task the trail only recommends landing first
never report it as a blocker
LANDED / RELEASED: prerequisites that are done, or cleared for their
SUPERSEDED:<from>|<to>: a dependency the trail saved that the task file no
NOT_IN_TRAIL: a highlighted task with no entry in this trail. It has no
TRAIL and FRESHNESS open the output and SUMMARY closes it
a lone ERROR:<kind>:<id> line (report it as it is)
Cross-repo prerequisites are checked one at a time, up to 10
`unknown` is neither current
EOF

# Every prefix the reader verbs can print appears in the protocol: scan the
# two line builders for the f-strings that open a protocol line.
cp_lines="$(sed -n '/^def critical_path_lines/,/^def cmd_critical_path/p;/^def membership_lines/,/^def membership_table/p' \
    "$SCRIPTS/lib/trail_gather.py" | grep -oE 'f"[A-Z][A-Z_]+:' | sed -E 's/^f"//; s/:$//' | sort -u)"
TOTAL=$((TOTAL + 1))
if [[ -n "$cp_lines" ]]; then PASS=$((PASS + 1)); else FAIL=$((FAIL + 1)); echo "FAIL: found no emitted prefixes (scan broken)"; fi
for prefix in $cp_lines; do
    assert_contains_re "protocol covers emitted $prefix:" "(^|[^A-Z_])${prefix}:" "$HELP"
done

# --- 4. the dispatcher -------------------------------------------------------

echo "=== 4. ait route ==="
# shellcheck disable=SC2016  # a literal $SCRIPTS_DIR in the pattern
assert_contains_re "ait routes trail to aitask_trail.sh" \
    'trail\)[[:space:]]+shift; exec "\$SCRIPTS_DIR/aitask_trail.sh"' "$(cat "$PROJECT_DIR/ait")"
# The skip list is the case arm above the check_for_updates fallback. Comment and
# blank lines are skipped, and only the text before the arm's `)` is matched, so a
# commented-out list never counts.
skip_line="$(awk '/^[[:space:]]*\*\)[[:space:]]+check_for_updates/ { print prev } !/^[[:space:]]*(#|$)/ { prev = $0 }' "$PROJECT_DIR/ait")"
assert_contains_re "trail is on the update-check skip list" '^[[:space:]]*([^)]*\|)?trail[|)]' "$skip_line"
rc=0; ait_help="$(cd "$PROJECT_DIR" && ./ait trail --help)" || rc=$?
assert_eq "./ait trail --help exits 0" "0" "$rc"
assert_eq "./ait trail --help: first stdout line is the usage" "Usage:" "${ait_help%%$'\n'*}"

echo ""
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]] || exit 1
