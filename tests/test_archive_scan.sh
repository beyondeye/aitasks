#!/usr/bin/env bash
# test_archive_scan.sh - Integration tests for archive scanner functions
# Run: bash tests/test_archive_scan.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

PASS=0
FAIL=0
TOTAL=0

# --- Test helpers ---
# Core helpers live in tests/lib/asserts.sh. This file's original assert_contains
# was regex (grep -q, case-sensitive — needles use '.' as a wildcard); its call
# sites are remapped to assert_contains_re (grep -qE; BRE and ERE agree for the
# needles here, which contain no ERE-only metacharacters).
. "$PROJECT_DIR/tests/lib/asserts.sh"

# --- Setup helpers ---

setup_test_env() {
    local tmpdir
    tmpdir=$(mktemp -d)
    mkdir -p "$tmpdir/aitasks/archived"
    mkdir -p "$tmpdir/aiplans/archived"
    echo "$tmpdir"
}

create_test_archive() {
    local archive_path="$1"
    local source_dir="$2"
    mkdir -p "$(dirname "$archive_path")"
    tar -cf - -C "$source_dir" . | zstd -q -o "$archive_path"
}

create_test_archive_gz() {
    local archive_path="$1"
    local source_dir="$2"
    mkdir -p "$(dirname "$archive_path")"
    tar -czf "$archive_path" -C "$source_dir" .
}

# Create a numbered archive at the correct path for a given task ID
create_numbered_archive() {
    local tmpdir="$1"
    local base="$2"
    local task_id="$3"
    local source_dir="$4"
    local bundle dir archive_path
    bundle=$(( task_id / 100 ))
    dir=$(( bundle / 10 ))
    archive_path="$tmpdir/$base/_b${dir}/old${bundle}.tar.zst"
    mkdir -p "$(dirname "$archive_path")"
    tar -cf - -C "$source_dir" . | zstd -q -o "$archive_path"
}

# Source archive_scan.sh
source_scan() {
    export SCRIPT_DIR="$PROJECT_DIR/.aitask-scripts"
    unset _AIT_ARCHIVE_SCAN_LOADED
    unset _AIT_ARCHIVE_UTILS_LOADED
    source "$PROJECT_DIR/.aitask-scripts/lib/archive_scan.sh"
}

# --- Tests ---

echo "=== test_archive_scan.sh ==="
echo ""

# --- Test 1: scan_max_task_id -- active only ---
echo "--- Test 1: scan_max -- active only ---"
TMPDIR_1=$(setup_test_env)
echo "task" > "$TMPDIR_1/aitasks/t200_test.md"
source_scan
result=$(scan_max_task_id "$TMPDIR_1/aitasks" "$TMPDIR_1/aitasks/archived")
assert_eq "Max ID from active only" "200" "$result"
rm -rf "$TMPDIR_1"

# --- Test 2: scan_max_task_id -- archived loose ---
echo "--- Test 2: scan_max -- archived loose ---"
TMPDIR_2=$(setup_test_env)
echo "task" > "$TMPDIR_2/aitasks/archived/t300_test.md"
source_scan
result=$(scan_max_task_id "$TMPDIR_2/aitasks" "$TMPDIR_2/aitasks/archived")
assert_eq "Max ID from archived loose" "300" "$result"
rm -rf "$TMPDIR_2"

# --- Test 3: scan_max_task_id -- single numbered archive ---
echo "--- Test 3: scan_max -- single numbered archive ---"
TMPDIR_3=$(setup_test_env)
staging=$(mktemp -d)
echo "task" > "$staging/t350_archived.md"
create_numbered_archive "$TMPDIR_3" "aitasks/archived" 350 "$staging"
rm -rf "$staging"
source_scan
result=$(scan_max_task_id "$TMPDIR_3/aitasks" "$TMPDIR_3/aitasks/archived")
assert_eq "Max ID from single numbered archive" "350" "$result"
rm -rf "$TMPDIR_3"

# --- Test 4: scan_max_task_id -- multiple numbered archives ---
echo "--- Test 4: scan_max -- multiple numbered archives ---"
TMPDIR_4=$(setup_test_env)
staging0=$(mktemp -d)
echo "task" > "$staging0/t90_first.md"
create_numbered_archive "$TMPDIR_4" "aitasks/archived" 90 "$staging0"
rm -rf "$staging0"
staging1=$(mktemp -d)
echo "task" > "$staging1/t180_second.md"
create_numbered_archive "$TMPDIR_4" "aitasks/archived" 180 "$staging1"
rm -rf "$staging1"
staging2=$(mktemp -d)
echo "task" > "$staging2/t250_third.md"
create_numbered_archive "$TMPDIR_4" "aitasks/archived" 250 "$staging2"
rm -rf "$staging2"
source_scan
result=$(scan_max_task_id "$TMPDIR_4/aitasks" "$TMPDIR_4/aitasks/archived")
assert_eq "Max ID from multiple archives" "250" "$result"
rm -rf "$TMPDIR_4"

# --- Test 5: scan_max_task_id -- legacy fallback ---
echo "--- Test 5: scan_max -- legacy fallback ---"
TMPDIR_5=$(setup_test_env)
staging=$(mktemp -d)
echo "task" > "$staging/t400_legacy.md"
create_test_archive_gz "$TMPDIR_5/aitasks/archived/old.tar.gz" "$staging"
rm -rf "$staging"
source_scan
result=$(scan_max_task_id "$TMPDIR_5/aitasks" "$TMPDIR_5/aitasks/archived")
assert_eq "Max ID from legacy archive" "400" "$result"
rm -rf "$TMPDIR_5"

# --- Test 6: scan_max_task_id -- mixed sources ---
echo "--- Test 6: scan_max -- mixed sources ---"
TMPDIR_6=$(setup_test_env)
# Active: t500
echo "task" > "$TMPDIR_6/aitasks/t500_active.md"
# Numbered: t350
staging_n=$(mktemp -d)
echo "task" > "$staging_n/t350_numbered.md"
create_numbered_archive "$TMPDIR_6" "aitasks/archived" 350 "$staging_n"
rm -rf "$staging_n"
# Legacy: t200
staging_l=$(mktemp -d)
echo "task" > "$staging_l/t200_legacy.md"
create_test_archive_gz "$TMPDIR_6/aitasks/archived/old.tar.gz" "$staging_l"
rm -rf "$staging_l"
source_scan
result=$(scan_max_task_id "$TMPDIR_6/aitasks" "$TMPDIR_6/aitasks/archived")
assert_eq "Max ID from mixed sources" "500" "$result"
rm -rf "$TMPDIR_6"

# --- Test 7: scan_max_task_id -- empty ---
echo "--- Test 7: scan_max -- empty ---"
TMPDIR_7=$(setup_test_env)
source_scan
result=$(scan_max_task_id "$TMPDIR_7/aitasks" "$TMPDIR_7/aitasks/archived")
assert_eq "Max ID from empty" "0" "$result"
rm -rf "$TMPDIR_7"

# --- Test 8: search_archived_task -- found in numbered archive ---
echo "--- Test 8: search -- found in numbered ---"
TMPDIR_8=$(setup_test_env)
staging=$(mktemp -d)
echo "task" > "$staging/t150_searchable.md"
create_numbered_archive "$TMPDIR_8" "aitasks/archived" 150 "$staging"
rm -rf "$staging"
source_scan
result=$(search_archived_task "150" "$TMPDIR_8/aitasks/archived")
assert_contains_re "Search found in numbered" "ARCHIVED_TASK_ARCHIVE:" "$result"
assert_contains_re "Search result has old1" "old1.tar.zst" "$result"
assert_contains_re "Search result has t150" "t150_searchable.md" "$result"
rm -rf "$TMPDIR_8"

# --- Test 9: search_archived_task -- found in legacy ---
echo "--- Test 9: search -- found in legacy ---"
TMPDIR_9=$(setup_test_env)
staging=$(mktemp -d)
echo "task" > "$staging/t150_legacy_search.md"
create_test_archive_gz "$TMPDIR_9/aitasks/archived/old.tar.gz" "$staging"
rm -rf "$staging"
source_scan
result=$(search_archived_task "150" "$TMPDIR_9/aitasks/archived")
assert_contains_re "Search found in legacy" "ARCHIVED_TASK_ARCHIVE:" "$result"
assert_contains_re "Search result has old.tar.gz" "old.tar.gz" "$result"
assert_contains_re "Search result has t150" "t150_legacy_search.md" "$result"
rm -rf "$TMPDIR_9"

# --- Test 10: search_archived_task -- not found ---
echo "--- Test 10: search -- not found ---"
TMPDIR_10=$(setup_test_env)
source_scan
result=$(search_archived_task "150" "$TMPDIR_10/aitasks/archived")
assert_eq "Search not found" "NOT_FOUND" "$result"

# Non-numeric id: NOT_FOUND with no arithmetic crash noise (set -u)
err_log=$(mktemp)
result=$(search_archived_task "t1183" "$TMPDIR_10/aitasks/archived" 2>"$err_log")
assert_eq "Search non-numeric id -> NOT_FOUND" "NOT_FOUND" "$result"
assert_not_contains "Search non-numeric id is noise-free" \
    "unbound variable" "$(cat "$err_log")"
rm -f "$err_log"
rm -rf "$TMPDIR_10"

# --- Test 11: search_archived_task -- O(1) lookup correctness ---
echo "--- Test 11: search -- O(1) correctness ---"
TMPDIR_11=$(setup_test_env)
# Only create old1 (for t100-199), NOT old0
staging=$(mktemp -d)
echo "task" > "$staging/t150_o1_test.md"
create_numbered_archive "$TMPDIR_11" "aitasks/archived" 150 "$staging"
rm -rf "$staging"
# Verify old0 does not exist
TOTAL=$((TOTAL + 1))
if [[ ! -f "$TMPDIR_11/aitasks/archived/_b0/old0.tar.zst" ]]; then
    PASS=$((PASS + 1))
else
    FAIL=$((FAIL + 1))
    echo "FAIL: Test 11 precondition: old0 should not exist"
fi
source_scan
# Search should succeed without old0 existing (O(1) direct lookup)
result=$(search_archived_task "150" "$TMPDIR_11/aitasks/archived")
assert_contains_re "O(1) lookup succeeds without old0" "ARCHIVED_TASK_ARCHIVE:" "$result"
assert_contains_re "O(1) lookup finds t150" "t150_o1_test.md" "$result"
rm -rf "$TMPDIR_11"

# --- Test 12: iter_all_archived_files -- collects from multiple archives ---
echo "--- Test 12: iter -- collects all ---"
TMPDIR_12=$(setup_test_env)
# 3 numbered archives
staging0=$(mktemp -d)
echo "task" > "$staging0/t50_iter1.md"
echo "task" > "$staging0/t51_iter2.md"
create_numbered_archive "$TMPDIR_12" "aitasks/archived" 50 "$staging0"
rm -rf "$staging0"
staging1=$(mktemp -d)
echo "task" > "$staging1/t150_iter3.md"
create_numbered_archive "$TMPDIR_12" "aitasks/archived" 150 "$staging1"
rm -rf "$staging1"
staging2=$(mktemp -d)
echo "task" > "$staging2/t250_iter4.md"
create_numbered_archive "$TMPDIR_12" "aitasks/archived" 250 "$staging2"
rm -rf "$staging2"
# Legacy archive (.tar.gz backward compat)
staging_l=$(mktemp -d)
echo "task" > "$staging_l/t400_iter5.md"
create_test_archive_gz "$TMPDIR_12/aitasks/archived/old.tar.gz" "$staging_l"
rm -rf "$staging_l"

source_scan
_test_iter_count=0
_test_iter_files=""
_test_iter_callback() {
    _test_iter_count=$((_test_iter_count + 1))
    _test_iter_files="${_test_iter_files} $(basename "$2")"
}
iter_all_archived_files "$TMPDIR_12/aitasks/archived" _test_iter_callback
# 5 files total across all archives
assert_eq "Iter collected correct count" "5" "$_test_iter_count"
assert_contains_re "Iter has t50" "t50_iter1.md" "$_test_iter_files"
assert_contains_re "Iter has t51" "t51_iter2.md" "$_test_iter_files"
assert_contains_re "Iter has t150" "t150_iter3.md" "$_test_iter_files"
assert_contains_re "Iter has t250" "t250_iter4.md" "$_test_iter_files"
assert_contains_re "Iter has t400" "t400_iter5.md" "$_test_iter_files"
rm -rf "$TMPDIR_12"

# --- Test 13: coexisting .tar.zst / .tar.gz twins and both legacy archives (t2506) ---
# Every reader follows one rule: numbered .tar.zst then its .tar.gz twin, then
# old.tar.zst then old.tar.gz. Iterators skip a .tar.gz member its .tar.zst twin
# also holds. Bundle paths come from archive_path_for_id (150/199 -> _b0/old1).
echo "--- Test 13: coexisting twins + both legacy archives ---"
TMPDIR_13=$(setup_test_env)
A13="$TMPDIR_13/aitasks/archived"
source_scan
zst13=$(archive_path_for_id 150 "$A13")
assert_eq "Twin fixture path is computed" "$A13/_b0/old1.tar.zst" "$zst13"
staging=$(mktemp -d)
echo "zst" > "$staging/t150_a.md"
create_numbered_archive "$TMPDIR_13" "aitasks/archived" 150 "$staging"
rm -rf "$staging"
staging=$(mktemp -d)
echo "gz" > "$staging/t150_a.md"
echo "gz" > "$staging/t199_gzonly.md"
create_test_archive_gz "${zst13%.tar.zst}.tar.gz" "$staging"
rm -rf "$staging"
# Before any legacy archive exists, the maximum can only come from the
# numbered .tar.gz twin.
source_scan
result=$(scan_max_task_id "$TMPDIR_13/aitasks" "$A13")
assert_eq "Twin: scan_max reads the numbered .tar.gz twin" "199" "$result"
staging=$(mktemp -d)
echo "legacy zst" > "$staging/t10_x.md"
create_test_archive "$A13/old.tar.zst" "$staging"
rm -rf "$staging"
staging=$(mktemp -d)
echo "legacy gz" > "$staging/t10_x.md"
echo "legacy gz" > "$staging/t5000_legacygz.md"
create_test_archive_gz "$A13/old.tar.gz" "$staging"
rm -rf "$staging"

source_scan
result=$(scan_max_task_id "$TMPDIR_13/aitasks" "$A13")
assert_eq "Twin: scan_max reads the second legacy archive" "5000" "$result"
result=$(search_archived_task "199" "$A13")
assert_contains_re "Twin: search finds a .tar.gz-only task" "old1.tar.gz:.*t199_gzonly.md" "$result"
result=$(search_archived_task "150" "$A13")
assert_contains_re "Twin: search prefers the .tar.zst copy" "old1.tar.zst:.*t150_a.md" "$result"
result=$(search_archived_task "5000" "$A13")
assert_contains_re "Twin: search finds a task only in old.tar.gz" "old.tar.gz:.*t5000_legacygz.md" "$result"

_twin_iter=""
_twin_iter_callback() { _twin_iter="${_twin_iter}$(basename "$1")|$(basename "$2")"$'\n'; }
iter_all_archived_files "$A13" _twin_iter_callback
assert_eq "Twin: iterator reports each member once" "4" "$(printf '%s' "$_twin_iter" | grep -c .)"
assert_eq "Twin: t150_a is reported from the .tar.zst" "old1.tar.zst|t150_a.md" "$(printf '%s' "$_twin_iter" | grep 't150_a')"
assert_eq "Twin: t10_x is reported from old.tar.zst" "old.tar.zst|t10_x.md" "$(printf '%s' "$_twin_iter" | grep 't10_x')"
assert_contains_re "Twin: iterator reaches the .tar.gz-only member" "old1.tar.gz.t199_gzonly.md" "$_twin_iter"
assert_contains_re "Twin: iterator reaches the old.tar.gz-only member" "old.tar.gz.t5000_legacygz.md" "$_twin_iter"
rm -rf "$TMPDIR_13"

# --- Results ---

echo ""
echo "==============================="
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
if [[ $FAIL -eq 0 ]]; then
    echo "ALL TESTS PASSED"
else
    echo "SOME TESTS FAILED"
    exit 1
fi
