#!/usr/bin/env bash
# test_task_levels.sh - Tests for the single-source-of-truth task level enum
# (t911). Covers the bash helpers in lib/task_utils.sh:
#   - is_valid_task_level accepts high/medium/low, rejects everything else
#     (including the empty string and wrong-case "High")
#   - task_levels_lines / task_levels_lines_asc emit the exact ordered lists
#   - the five-level priority enum (t2523): is_valid_task_priority,
#     task_priority_lines[_asc|_default_first], TASK_PRIORITY_LEVELS, and the shared
#     validator still refusing medium-high / medium-low for effort and risk
# Also verifies the Python mirror (lib/task_levels.py) agrees on the value set.
#
# Run: bash tests/test_task_levels.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.aitask-scripts" && pwd)"
# shellcheck source=../.aitask-scripts/lib/task_utils.sh
source "$SCRIPT_DIR/lib/task_utils.sh"

# Shared assertion helpers (see tests/lib/asserts.sh). SCRIPT_DIR points at
# .aitask-scripts here, so tests/lib is one level up from it.
# shellcheck source=lib/asserts.sh
. "$SCRIPT_DIR/../tests/lib/asserts.sh"

PASS=0
FAIL=0
TOTAL=0


assert_valid() {
    local val="$1"
    TOTAL=$((TOTAL + 1))
    if is_valid_task_level "$val"; then
        PASS=$((PASS + 1))
    else
        FAIL=$((FAIL + 1))
        echo "FAIL: is_valid_task_level should accept '$val'"
    fi
}

assert_invalid() {
    local val="$1"
    TOTAL=$((TOTAL + 1))
    if is_valid_task_level "$val"; then
        FAIL=$((FAIL + 1))
        echo "FAIL: is_valid_task_level should reject '$val'"
    else
        PASS=$((PASS + 1))
    fi
}

# --- Membership ---
assert_valid "high"
assert_valid "medium"
assert_valid "low"
assert_invalid ""
assert_invalid "med"
assert_invalid "urgent"
assert_invalid "High"
assert_invalid "high medium"

# --- Ordered emitters ---
assert_eq "task_levels_lines order" $'high\nmedium\nlow' "$(task_levels_lines)"
assert_eq "task_levels_lines_asc order" $'low\nmedium\nhigh' "$(task_levels_lines_asc)"

# --- Constant ---
assert_eq "TASK_LEVELS value" "high medium low" "$TASK_LEVELS"

# --- Python mirror agrees on the value set ---
py_levels="$(cd "$SCRIPT_DIR" && python3 -c \
    'import sys; sys.path.insert(0, "lib"); import task_levels; print(" ".join(sorted(task_levels.LEVELS)))')"
bash_levels="$(printf '%s\n' $TASK_LEVELS | sort | tr '\n' ' ' | sed 's/ $//')"
assert_eq "Python LEVELS mirrors bash TASK_LEVELS" "$bash_levels" "$py_levels"

# --- Priority: its own five-level enum (t2523) ---
assert_prio_valid() {
    TOTAL=$((TOTAL + 1))
    if is_valid_task_priority "$1"; then PASS=$((PASS + 1))
    else FAIL=$((FAIL + 1)); echo "FAIL: is_valid_task_priority should accept '$1'"; fi
}
assert_prio_invalid() {
    TOTAL=$((TOTAL + 1))
    if is_valid_task_priority "$1"; then
        FAIL=$((FAIL + 1)); echo "FAIL: is_valid_task_priority should reject '$1'"
    else PASS=$((PASS + 1)); fi
}
for v in high medium-high medium medium-low low; do assert_prio_valid "$v"; done
for v in "" med Medium-High medium_high mediumhigh urgent "medium high" " medium"; do
    assert_prio_invalid "$v"
done

# Effort / risk stay three-level: the shared validator must still refuse the
# two priority-only values.
assert_invalid "medium-high"
assert_invalid "medium-low"

assert_eq "task_priority_lines order" \
    $'high\nmedium-high\nmedium\nmedium-low\nlow' "$(task_priority_lines)"
assert_eq "task_priority_lines_asc order" \
    $'low\nmedium-low\nmedium\nmedium-high\nhigh' "$(task_priority_lines_asc)"
assert_eq "task_priority_lines_default_first: medium, then descending" \
    $'medium\nhigh\nmedium-high\nmedium-low\nlow' "$(task_priority_lines_default_first)"
# The pickers derive from the list: widening it widens every picker.
assert_eq "pickers follow a changed TASK_PRIORITY_LEVELS" \
    $'b\na\n--\nmedium\na\nb' \
    "$(TASK_PRIORITY_LEVELS="a medium b"; task_priority_lines_asc | grep -v medium; echo --; task_priority_lines_default_first)"
assert_eq "TASK_PRIORITY_LEVELS value" \
    "high medium-high medium medium-low low" "$TASK_PRIORITY_LEVELS"
assert_eq "task_priority_lines mirrors TASK_PRIORITY_LEVELS" \
    "$(printf '%s\n' $TASK_PRIORITY_LEVELS)" "$(task_priority_lines)"

# Python mirror: same values in the same order, and a strict rank.
py_prio="$(cd "$SCRIPT_DIR" && python3 -c \
    'import sys; sys.path.insert(0, "lib"); import task_levels as t; print(" ".join(t.PRIORITY_LEVELS))')"
assert_eq "Python PRIORITY_LEVELS mirrors bash (ordered)" "$TASK_PRIORITY_LEVELS" "$py_prio"
py_rank="$(cd "$SCRIPT_DIR" && python3 -c \
    'import sys; sys.path.insert(0, "lib"); import task_levels as t; print(" ".join(f"{k}={v}" for k, v in sorted(t.PRIORITY_RANK.items(), key=lambda kv: kv[1])))')"
assert_eq "Python PRIORITY_RANK low=0..high=4" \
    "low=0 medium-low=1 medium=2 medium-high=3 high=4" "$py_rank"
py_valid="$(cd "$SCRIPT_DIR" && python3 -c \
    'import sys; sys.path.insert(0, "lib"); import task_levels as t; print(t.is_valid_priority("medium-low"), t.is_valid_level("medium-low"))')"
assert_eq "Python validators split priority from effort/risk" "True False" "$py_valid"

echo ""
echo "=========================="
echo "Results: $PASS/$TOTAL passed, $FAIL failed"
echo "=========================="
[[ "$FAIL" -eq 0 ]] || exit 1
