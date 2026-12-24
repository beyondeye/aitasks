#!/usr/bin/env bash
# test_priority_fields_roundtrip.sh - the priority group in aitask_update.sh.
#
# Four optional fields stand beside `priority:`: priority_changed_at (the change
# stamp, always the next line), priority_reasons, priority_explanation and
# priority_verified_at. These tests prove:
#   - every write path of the updater keeps them (unrelated update, the parent
#     rewrite of a completing child, the interactive save),
#   - the consistency rule: a changed group clears the date unless the call sets
#     one, a changed level also drops the old reasons and explanation,
#   - every change and every confirmation gets a new millisecond stamp, on Bash 4
#     too, and the write is refused when no such stamp can be made,
#   - a refused value leaves the file byte-identical.
#
# Run: bash tests/test_priority_fields_roundtrip.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# Start from an empty read-only dir, never the invoking one.
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd
# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"

PASS=0
FAIL=0
TOTAL=0

UPD="$PROJECT_DIR/.aitask-scripts/aitask_update.sh"
STATE_PY="$PROJECT_DIR/.aitask-scripts/lib/priority_state.py"
TMP="$(mktemp -d "${TMPDIR:-/tmp}/test_priority_fields_XXXXXX")"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/aitasks/metadata" "$TMP/aitasks/t60"
: > "$TMP/aitasks/metadata/labels.txt"
printf 'feature\nbug\n' > "$TMP/aitasks/metadata/task_types.txt"

field() { # field <file> <name>
    awk -v f="$2" '$0=="---"{n++; next} n==1 && index($0, f":")==1{sub("^"f":[[:space:]]*",""); print; exit}' "$1"
}
upd() { ( cd "$TMP" && TASK_DIR=aitasks "$UPD" --batch "$@" --silent ); }
digest() { cksum < "$1"; }
line_after_priority() { grep -A1 '^priority:' "$1" | tail -1; }
# The whole group, stamp included, as it stands in the file.
group() { grep '^priority' "$1"; }
is_stamp() { [[ "$1" =~ ^[0-9]{13}-[0-9a-f]{8}$ ]] && echo yes || echo "no: '$1'"; }
is_date() { [[ "$1" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}\ [0-9]{2}:[0-9]{2}$ ]] && echo yes || echo "no: '$1'"; }

seed_task() { # seed_task <path> <priority lines> [extra lines]
    {
        echo "---"
        printf '%s\n' "$2"
        printf 'effort: medium\ndepends: []\nissue_type: feature\nstatus: Ready\nlabels: []\n'
        [[ -n "${3:-}" ]] && printf '%s\n' "$3"
        printf 'created_at: 2026-08-10 09:00\nupdated_at: 2026-08-10 09:00\n---\n\nBody.\n'
    } > "$1"
}

STAMP="1766561460123-9f3a1c02"
FULL="priority: medium
priority_changed_at: $STAMP
priority_reasons: [edge_case, cleanup]
priority_explanation: \"say \\\"hi\\\" \\\\ # not a comment: naïve ✓\"
priority_verified_at: 2026-08-20 09:15"
T="$TMP/aitasks/t50_demo.md"

echo "--- A: writes that do not touch the group keep it byte for byte ---"
seed_task "$T" "$FULL"
upd 50 --status Editing >/dev/null 2>&1
assert_eq "the update itself landed" "Editing" "$(field "$T" status)"
assert_eq "an unrelated update keeps the group" "$FULL" "$(group "$T")"
upd 50 --priority medium >/dev/null 2>&1
assert_eq "naming the current level changes nothing" "$FULL" "$(group "$T")"

seed_task "$TMP/aitasks/t60_parent.md" "$FULL" "children_to_implement: [t60_1, t60_2]"
seed_task "$TMP/aitasks/t60/t60_1_child.md" "priority: low"
seed_task "$TMP/aitasks/t60/t60_2_child.md" "priority: low"
upd 60_1 --status Done >/dev/null 2>&1
assert_eq "the parent was rewritten" "[t60_2]" "$(field "$TMP/aitasks/t60_parent.md" children_to_implement)"
assert_eq "a completing child keeps the parent's group" "$FULL" "$(group "$TMP/aitasks/t60_parent.md")"
assert_not_contains "the child does not inherit the parent's group" "priority_" "$(cat "$TMP/aitasks/t60/t60_1_child.md")"

echo "--- B: the consistency rule in batch mode ---"
seed_task "$T" "$FULL"
upd 50 --priority low >/dev/null 2>&1
assert_eq "a changed level leaves only the level and a stamp" "2" "$(group "$T" | wc -l | tr -d ' ')"
assert_eq "the level changed" "low" "$(field "$T" priority)"
s1="$(field "$T" priority_changed_at)"
assert_eq "it has a well-formed stamp" "yes" "$(is_stamp "$s1")"
assert_contains "the stamp is the line after priority" "priority_changed_at:" "$(line_after_priority "$T")"

upd 50 --priority high --priority-reasons "user_facing,edge_case" \
    --priority-explanation "It's \"so\": naïve # ✓" --priority-verified-at now >/dev/null 2>&1
assert_eq "one call sets the reasons" "[edge_case, user_facing]" "$(field "$T" priority_reasons)"
assert_eq "and the explanation, quoted" '"It'"'"'s \"so\": naïve # ✓"' "$(field "$T" priority_explanation)"
assert_eq "and the date" "yes" "$(is_date "$(field "$T" priority_verified_at)")"

upd 50 --priority-reasons cleanup >/dev/null 2>&1
assert_eq "a changed reason alone clears the date" "" "$(field "$T" priority_verified_at)"
assert_contains "and keeps the explanation" "naïve" "$(field "$T" priority_explanation)"

upd 50 --priority-verified-at "2026-08-20 09:15" >/dev/null 2>&1
s1="$(field "$T" priority_changed_at)"
upd 50 --priority-verified-at "2026-08-20 09:15" >/dev/null 2>&1
s2="$(field "$T" priority_changed_at)"
assert_eq "confirming twice in one minute gives a new stamp" "yes" "$([[ "$s1" != "$s2" ]] && is_stamp "$s2")"
assert_eq "a confirmation keeps the reasons" "[cleanup]" "$(field "$T" priority_reasons)"

upd 50 --priority-reasons "" --priority-explanation "" --priority-verified-at "" >/dev/null 2>&1
assert_eq "clearing removes the keys, not only the values" "2" "$(group "$T" | wc -l | tr -d ' ')"
s1="$(field "$T" priority_changed_at)"
upd 50 --priority-verified-at "" >/dev/null 2>&1
assert_eq "clearing an absent date is not a change" "$s1" "$(field "$T" priority_changed_at)"

# The board's YAML writer drops the quotes that plain text does not need. Setting
# the same text again must then change nothing: not the date, not the stamp.
seed_task "$T" "$FULL"
upd 50 --priority-explanation "Blocks UI" --priority-verified-at "2026-08-20 09:15" >/dev/null 2>&1
PY="$( cd "$TMP" && . "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh" && resolve_python )"
PYTHONPATH="$PROJECT_DIR/.aitask-scripts/lib" "$PY" - "$T" <<'PYEOF'
import sys
from pathlib import Path
from task_yaml import parse_frontmatter, serialize_frontmatter
path = Path(sys.argv[1])
path.write_text(serialize_frontmatter(*parse_frontmatter(path.read_text())))
PYEOF
assert_eq "the board's writer dropped the quotes" "Blocks UI" "$(field "$T" priority_explanation)"
before="$(group "$T")"
upd 50 --priority-explanation "Blocks UI" >/dev/null 2>&1
assert_eq "the same explanation again keeps the date and the stamp" "$before" "$(group "$T")"
upd 50 --priority-explanation "Blocks the UI" >/dev/null 2>&1
assert_eq "a different one still clears the date" "" "$(field "$T" priority_verified_at)"

echo "--- C: refusals leave the file byte-identical ---"
seed_task "$T" "$FULL"
before="$(digest "$T")"
refused() { # refused <label> <message part> <args...>
    local label="$1" want="$2" out rc=0
    shift 2
    out="$(upd 50 "$@" 2>&1)" || rc=$?
    assert_exit_nonzero_rc "$label is refused" "$rc"
    assert_contains "$label says why" "$want" "$out"
    assert_eq "$label writes nothing" "$before" "$(digest "$T")"
}
refused "an unknown reason" "unknown reason kind: nope" --priority low --priority-reasons cleanup,nope
refused "a two-line explanation" "one line" --priority low --priority-explanation $'a\nb'
refused "a long explanation" "longer than 500" --priority-explanation "$(printf 'x%.0s' {1..501})"
for bad in yesterday 2026-08-20 2026-08-20T09:15Z "2026-13-20 09:15" "2026-08-20 09:15 x" \
        "2026-02-30 09:00" "2026-02-29 09:00"; do
    refused "the date '$bad'" "Invalid --priority-verified-at" --priority-verified-at "$bad"
done
rc=0; out="$(upd 50 --priority low --validate-only 2>&1)" || rc=$?
assert_eq "--validate-only accepts a good change" "0" "$rc"
assert_eq "--validate-only writes nothing" "$before" "$(digest "$T")"

echo "--- D: the interactive save, and a machine without EPOCHREALTIME ---"
# in_updater <commands> -- run them with the updater sourced, on task 50.
in_updater() {
    ( cd "$TMP" || exit 1
      export TASK_DIR=aitasks
      # shellcheck disable=SC1090
      source "$UPD"
      set +u
      eval "$1" )
}
# shellcheck disable=SC2016  # expanded by in_updater's eval
SAVE='f="$(resolve_task_file 50)"; parse_yaml_frontmatter "$f"
IS_TASK_NUM=50; IS_BASE_PATH="$f"; IS_DESC_EDITED=false; IS_BASE_EDITABLE=""
IS_NEW_NAME=""; IS_LABELS_EDITED=false; IS_BASE_DESC="$CURRENT_DESCRIPTION"; IS_MINE_DESC="$IS_BASE_DESC"
IS_BASE_PRIORITY="$CURRENT_PRIORITY"; IS_BASE_EFFORT="$CURRENT_EFFORT"; IS_BASE_STATUS="$CURRENT_STATUS"
IS_BASE_TYPE="$CURRENT_TYPE"; IS_BASE_DEPS="$CURRENT_DEPS"; IS_BASE_LABELS="$CURRENT_LABELS"
IS_BASE_RISK_CH=""; IS_BASE_RISK_GA=""; IS_MINE_RISK_CH=""; IS_MINE_RISK_GA=""
IS_MINE_PRIORITY="${MINE_PRIORITY:-$IS_BASE_PRIORITY}"; IS_MINE_EFFORT="${MINE_EFFORT:-$IS_BASE_EFFORT}"
IS_MINE_STATUS="$IS_BASE_STATUS"; IS_MINE_TYPE="$IS_BASE_TYPE"; IS_MINE_DEPS="$IS_BASE_DEPS"; IS_MINE_LABELS="$IS_BASE_LABELS"
interactive_save_locked'
MINE_EFFORT=high in_updater "$SAVE" >/dev/null 2>&1
assert_eq "the interactive save landed" "high" "$(field "$T" effort)"
assert_eq "it keeps the group" "$FULL" "$(group "$T")"
MINE_PRIORITY=low in_updater "$SAVE" >/dev/null 2>&1
assert_eq "an interactive level change drops the old reasoning and date" "2" "$(group "$T" | wc -l | tr -d ' ')"
assert_eq "and never claims a confirmation" "" "$(field "$T" priority_verified_at)"
assert_eq "and is stamped" "yes" "$(is_stamp "$(field "$T" priority_changed_at)")"

ms() { echo "${1%%-*}"; }
for mode in "" "unset EPOCHREALTIME;"; do
    t0="$("$PY" "$STATE_PY" --stamp)"
    seed_task "$T" "$FULL"
    MINE_PRIORITY=low in_updater "$mode $SAVE" >/dev/null 2>&1
    now="$(field "$T" priority_changed_at)"
    t1="$("$PY" "$STATE_PY" --stamp)"
    label="${mode:-with EPOCHREALTIME}"
    assert_eq "[$label] the stamp is well-formed" "yes" "$(is_stamp "$now")"
    assert_eq "[$label] it lies between two Python stamps" "yes" \
        "$([[ "$(ms "$t0")" -le "$(ms "$now")" && "$(ms "$now")" -le "$(ms "$t1")" ]] && echo yes || echo "no: $t0 $now $t1")"
done
# Real milliseconds: five fallback stamps cannot all end in 000.
stamps="$(in_updater 'unset EPOCHREALTIME; for _ in 1 2 3 4 5; do new_priority_stamp; done')"
assert_eq "the fallback is not whole seconds" "yes" \
    "$(grep -vq '^[0-9]*000-' <<<"$stamps" && echo yes || echo "no: $stamps")"
# A comma as decimal separator, as some locales print it.
assert_eq "a comma in EPOCHREALTIME is read the same" "1766561460123" \
    "$(ms "$(in_updater 'unset EPOCHREALTIME; EPOCHREALTIME=1766561460,123456; new_priority_stamp')")"

seed_task "$T" "$FULL"
before="$(digest "$T")"
rc=0
out="$(MINE_PRIORITY=low in_updater "unset EPOCHREALTIME; resolve_python() { return 0; }; $SAVE" 2>&1)" || rc=$?
assert_exit_nonzero_rc "no clock and no Python refuses the change" "$rc"
assert_contains "and names the repair" "ait setup" "$out"
assert_eq "and writes nothing" "$before" "$(digest "$T")"

echo "--- E: every write_task_file call site forwards the group ---"
calls="$(grep -cE '^[[:space:]]*write_task_file "' "$UPD")"
passed="$(grep -cE '"\$(PG|CURRENT_PRIORITY)_EXPLANATION" "\$(PG|CURRENT_PRIORITY)_VERIFIED_AT"$' "$UPD")"
assert_eq "call sites are still found" "3" "$calls"
assert_eq "all of them forward the group" "$calls" "$passed"

echo ""
echo "Passed: $PASS / $TOTAL"
[[ "$FAIL" -eq 0 ]] || { echo "Failed: $FAIL"; exit 1; }
