#!/usr/bin/env bash
# test_archive_utils.sh - Tests for archive_utils.sh numbered archive library
# Run: bash tests/test_archive_utils.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# Start from an empty read-only dir, never the invoking one.
# shellcheck source=lib/scratch_cwd.sh disable=SC1091
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd
. "$PROJECT_DIR/tests/lib/asserts.sh"

PASS=0
FAIL=0
TOTAL=0

# --- Test helpers ---

# --- Setup helpers ---

setup_test_env() {
    local tmpdir
    tmpdir=$(mktemp -d)
    mkdir -p "$tmpdir/aitasks/archived"
    mkdir -p "$tmpdir/aiplans/archived"
    echo "$tmpdir"
}

# Create a tar.zst archive from a staging directory.
# Automatically creates parent dirs for the archive path.
# Args: $1=archive_path, $2=source_dir
create_test_archive() {
    local archive_path="$1"
    local source_dir="$2"
    mkdir -p "$(dirname "$archive_path")"
    tar -cf - -C "$source_dir" . | zstd -q -o "$archive_path"
}

# Create a tar.gz archive (for backward compatibility tests).
# Args: $1=archive_path, $2=source_dir
create_test_archive_gz() {
    local archive_path="$1"
    local source_dir="$2"
    mkdir -p "$(dirname "$archive_path")"
    tar -czf "$archive_path" -C "$source_dir" .
}

# Source archive_utils.sh, resetting guard to allow re-sourcing.
source_archive_utils() {
    export SCRIPT_DIR="$PROJECT_DIR/.aitask-scripts"
    unset _AIT_ARCHIVE_UTILS_LOADED
    if [[ -n "${_AIT_ARCHIVE_TMPDIR:-}" && -d "$_AIT_ARCHIVE_TMPDIR" ]]; then
        rm -rf "$_AIT_ARCHIVE_TMPDIR"
    fi
    _AIT_ARCHIVE_TMPDIR=""
    source "$PROJECT_DIR/.aitask-scripts/lib/archive_utils.sh"
}

# --- Tests ---

echo "=== test_archive_utils.sh ==="
echo ""

# --- Group A: archive_bundle() boundary cases ---
echo "--- Group A: archive_bundle() ---"
source_archive_utils

assert_eq "bundle(0)=0"     "0"  "$(archive_bundle 0)"
assert_eq "bundle(99)=0"    "0"  "$(archive_bundle 99)"
assert_eq "bundle(100)=1"   "1"  "$(archive_bundle 100)"
assert_eq "bundle(199)=1"   "1"  "$(archive_bundle 199)"
assert_eq "bundle(999)=9"   "9"  "$(archive_bundle 999)"
assert_eq "bundle(1000)=10" "10" "$(archive_bundle 1000)"
assert_eq "bundle(1099)=10" "10" "$(archive_bundle 1099)"
assert_eq "bundle(9999)=99" "99" "$(archive_bundle 9999)"

# --- Group B: archive_dir() boundary cases ---
echo "--- Group B: archive_dir() ---"
assert_eq "dir(0)=0"     "0"  "$(archive_dir 0)"
assert_eq "dir(9)=0"     "0"  "$(archive_dir 9)"
assert_eq "dir(10)=1"    "1"  "$(archive_dir 10)"
assert_eq "dir(19)=1"    "1"  "$(archive_dir 19)"
assert_eq "dir(99)=9"    "9"  "$(archive_dir 99)"
assert_eq "dir(100)=10"  "10" "$(archive_dir 100)"

# --- Group C: archive_path_for_id() full paths ---
echo "--- Group C: archive_path_for_id() ---"
assert_eq "path(0)"    "archived/_b0/old0.tar.zst"           "$(archive_path_for_id 0 "archived")"
assert_eq "path(99)"   "archived/_b0/old0.tar.zst"           "$(archive_path_for_id 99 "archived")"
assert_eq "path(100)"  "archived/_b0/old1.tar.zst"           "$(archive_path_for_id 100 "archived")"
assert_eq "path(999)"  "archived/_b0/old9.tar.zst"           "$(archive_path_for_id 999 "archived")"
assert_eq "path(1000)" "archived/_b1/old10.tar.zst"          "$(archive_path_for_id 1000 "archived")"
assert_eq "path(5432)" "aitasks/archived/_b5/old54.tar.zst"  "$(archive_path_for_id 5432 "aitasks/archived")"
assert_eq "path(non-numeric) -> empty (no arithmetic crash under set -u)" \
    "" "$(archive_path_for_id t1183 "archived")"

# --- Group D: _search_archive() ---
echo "--- Group D: _search_archive() ---"
TMPDIR_D=$(setup_test_env)
staging=$(mktemp -d)
echo "task 50 content" > "$staging/t50_test_feature.md"
create_test_archive "$TMPDIR_D/aitasks/archived/_b0/old0.tar.zst" "$staging"
rm -rf "$staging"
source_archive_utils

result=$(_search_archive "$TMPDIR_D/aitasks/archived/_b0/old0.tar.zst" "t50_.*\.md$")
assert_contains "search finds t50 in old0" "t50_test_feature.md" "$result"

result=$(_search_archive "$TMPDIR_D/aitasks/archived/_b0/old0.tar.zst" "t999_.*\.md$")
assert_eq "search for non-existent returns empty" "" "$result"

result=$(_search_archive "$TMPDIR_D/aitasks/archived/nonexistent.tar.zst" "t50_.*\.md$")
assert_eq "search on missing archive returns empty" "" "$result"
rm -rf "$TMPDIR_D"

# --- Group E: _extract_from_archive() ---
echo "--- Group E: _extract_from_archive() ---"
TMPDIR_E=$(setup_test_env)
staging=$(mktemp -d)
echo "extracted content here" > "$staging/t75_some_task.md"
create_test_archive "$TMPDIR_E/aitasks/archived/_b0/old0.tar.zst" "$staging"
rm -rf "$staging"
source_archive_utils

filename=$(_search_archive "$TMPDIR_E/aitasks/archived/_b0/old0.tar.zst" "t75_.*\.md$")
_extract_from_archive "$TMPDIR_E/aitasks/archived/_b0/old0.tar.zst" "$filename"
actual_content=$(cat "$_AIT_EXTRACT_RESULT")
assert_eq "extract content matches" "extracted content here" "$actual_content"
assert_contains "extract result path set" "t75_some_task.md" "$_AIT_EXTRACT_RESULT"
rm -rf "$TMPDIR_E"

# --- Group F: _find_archive_for_task() ---
echo "--- Group F: _find_archive_for_task() ---"
TMPDIR_F=$(setup_test_env)
staging=$(mktemp -d)
echo "task 150" > "$staging/t150_feature.md"
create_test_archive "$TMPDIR_F/aitasks/archived/_b0/old1.tar.zst" "$staging"
rm -rf "$staging"
source_archive_utils

result=$(_find_archive_for_task 150 "$TMPDIR_F/aitasks/archived")
assert_eq "find archive for task 150" "$TMPDIR_F/aitasks/archived/_b0/old1.tar.zst" "$result"

result=$(_find_archive_for_task 9999 "$TMPDIR_F/aitasks/archived")
assert_eq "find archive for nonexistent returns empty" "" "$result"

result=$(_find_archive_for_task t1183 "$TMPDIR_F/aitasks/archived")
assert_eq "find archive for non-numeric id returns empty" "" "$result"
rm -rf "$TMPDIR_F"

# --- Group G: _search_all_archives() ---
echo "--- Group G: _search_all_archives() ---"
TMPDIR_G=$(setup_test_env)

# Create two archives in different bundles
staging1=$(mktemp -d)
echo "task 50" > "$staging1/t50_alpha.md"
create_test_archive "$TMPDIR_G/aitasks/archived/_b0/old0.tar.zst" "$staging1"
rm -rf "$staging1"

staging2=$(mktemp -d)
echo "task 150" > "$staging2/t150_beta.md"
create_test_archive "$TMPDIR_G/aitasks/archived/_b0/old1.tar.zst" "$staging2"
rm -rf "$staging2"

source_archive_utils

# Search pattern that matches one archive
result=$(_search_all_archives "$TMPDIR_G/aitasks/archived" "t50_.*\.md$")
assert_contains "search_all finds t50" "t50_alpha.md" "$result"

# Search pattern that matches the other archive
result=$(_search_all_archives "$TMPDIR_G/aitasks/archived" "t150_.*\.md$")
assert_contains "search_all finds t150" "t150_beta.md" "$result"

# Search pattern that matches nothing
result=$(_search_all_archives "$TMPDIR_G/aitasks/archived" "t999_.*\.md$")
assert_eq "search_all no match returns empty" "" "$result"

# No archives at all
TMPDIR_G2=$(setup_test_env)
source_archive_utils
result=$(_search_all_archives "$TMPDIR_G2/aitasks/archived" "t50_.*\.md$")
assert_eq "search_all empty dir returns empty" "" "$result"
rm -rf "$TMPDIR_G" "$TMPDIR_G2"

# --- Group H: _search_numbered_then_legacy() ---
echo "--- Group H: _search_numbered_then_legacy() ---"

# H1: Only numbered .tar.zst archive exists
TMPDIR_H1=$(setup_test_env)
staging=$(mktemp -d)
echo "numbered task 200" > "$staging/t200_numonly.md"
create_test_archive "$TMPDIR_H1/aitasks/archived/_b0/old2.tar.zst" "$staging"
rm -rf "$staging"
source_archive_utils
result=$(_search_numbered_then_legacy 200 "$TMPDIR_H1/aitasks/archived" "t200_.*\.md$")
assert_contains "numbered: finds via numbered" "t200_numonly.md" "$result"
assert_contains "zst-only: correct archive path" "old2.tar.zst" "$result"
rm -rf "$TMPDIR_H1"

# H2: Only legacy old.tar.gz exists (backward compat)
TMPDIR_H2=$(setup_test_env)
staging=$(mktemp -d)
echo "legacy task 200" > "$staging/t200_legacy.md"
create_test_archive_gz "$TMPDIR_H2/aitasks/archived/old.tar.gz" "$staging"
rm -rf "$staging"
source_archive_utils
result=$(_search_numbered_then_legacy 200 "$TMPDIR_H2/aitasks/archived" "t200_.*\.md$")
assert_contains "legacy-only: finds via fallback" "t200_legacy.md" "$result"
assert_contains "legacy-only: legacy archive path" "old.tar.gz" "$result"
rm -rf "$TMPDIR_H2"

# H3: Both .tar.zst and legacy -- .tar.zst wins
TMPDIR_H3=$(setup_test_env)
staging_num=$(mktemp -d)
echo "numbered task 200" > "$staging_num/t200_num.md"
create_test_archive "$TMPDIR_H3/aitasks/archived/_b0/old2.tar.zst" "$staging_num"
rm -rf "$staging_num"
staging_leg=$(mktemp -d)
echo "legacy task 200" > "$staging_leg/t200_legacy.md"
create_test_archive_gz "$TMPDIR_H3/aitasks/archived/old.tar.gz" "$staging_leg"
rm -rf "$staging_leg"
source_archive_utils
result=$(_search_numbered_then_legacy 200 "$TMPDIR_H3/aitasks/archived" "t200_.*\.md$")
assert_contains "both: zst takes priority" "old2.tar.zst" "$result"
rm -rf "$TMPDIR_H3"

# H4: Neither exists
TMPDIR_H4=$(setup_test_env)
source_archive_utils
result=$(_search_numbered_then_legacy 200 "$TMPDIR_H4/aitasks/archived" "t200_.*\.md$")
assert_eq "neither: returns empty" "" "$result"
rm -rf "$TMPDIR_H4"

# --- Group I: Child task resolution through archive ---
echo "--- Group I: Child task resolution ---"
TMPDIR_I=$(setup_test_env)
staging=$(mktemp -d)
mkdir -p "$staging/t130"
echo "child 130_2 content" > "$staging/t130/t130_2_add_login.md"
# Task 130 -> bundle 1 -> dir 0 -> _b0/old1.tar.zst
create_test_archive "$TMPDIR_I/aitasks/archived/_b0/old1.tar.zst" "$staging"
rm -rf "$staging"
source_archive_utils

# Verify path computation for child's parent
assert_eq "child parent 130 bundle" "1" "$(archive_bundle 130)"
assert_eq "child parent 130 path" "$TMPDIR_I/aitasks/archived/_b0/old1.tar.zst" \
    "$(archive_path_for_id 130 "$TMPDIR_I/aitasks/archived")"

# Search for child pattern in correct archive
archive_path=$(archive_path_for_id 130 "$TMPDIR_I/aitasks/archived")
result=$(_search_archive "$archive_path" "(^|/)t130/t130_2_.*\.md$")
assert_contains "child search finds t130_2" "t130_2_add_login.md" "$result"

# Extract and verify content
_extract_from_archive "$archive_path" "$result"
actual_content=$(cat "$_AIT_EXTRACT_RESULT")
assert_eq "child extract content" "child 130_2 content" "$actual_content"
rm -rf "$TMPDIR_I"

# --- Group J: Temp dir cleanup ---
echo "--- Group J: Temp dir cleanup ---"
TMPDIR_J=$(setup_test_env)
staging=$(mktemp -d)
echo "cleanup test" > "$staging/t88_cleanup.md"
create_test_archive "$TMPDIR_J/aitasks/archived/_b0/old0.tar.zst" "$staging"
rm -rf "$staging"

marker_file=$(mktemp)
bash -c "
    export SCRIPT_DIR='$PROJECT_DIR/.aitask-scripts'
    source '$PROJECT_DIR/.aitask-scripts/lib/archive_utils.sh'
    filename=\$(_search_archive '$TMPDIR_J/aitasks/archived/_b0/old0.tar.zst' 't88_.*\.md$')
    _extract_from_archive '$TMPDIR_J/aitasks/archived/_b0/old0.tar.zst' \"\$filename\"
    echo \"\$_AIT_ARCHIVE_TMPDIR\" > '$marker_file'
"
tmpdir_path=$(cat "$marker_file")
rm -f "$marker_file"
TOTAL=$((TOTAL + 1))
if [[ -n "$tmpdir_path" && ! -d "$tmpdir_path" ]]; then
    PASS=$((PASS + 1))
else
    FAIL=$((FAIL + 1))
    echo "FAIL: v2 temp dir should be cleaned up after shell exit (dir: '$tmpdir_path', exists: $(test -d "$tmpdir_path" && echo yes || echo no))"
fi
rm -rf "$TMPDIR_J"

# --- Group K: Backward compat — .tar.gz reading ---
echo "--- Group K: Backward compat (.tar.gz) ---"
TMPDIR_K=$(setup_test_env)
staging=$(mktemp -d)
echo "gz compat content" > "$staging/t60_gz_compat.md"
create_test_archive_gz "$TMPDIR_K/aitasks/archived/_b0/old0.tar.gz" "$staging"
rm -rf "$staging"
source_archive_utils

# _search_archive reads .tar.gz
result=$(_search_archive "$TMPDIR_K/aitasks/archived/_b0/old0.tar.gz" "t60_.*\.md$")
assert_contains "gz compat: search finds t60" "t60_gz_compat.md" "$result"

# _extract_from_archive reads .tar.gz
_extract_from_archive "$TMPDIR_K/aitasks/archived/_b0/old0.tar.gz" "$result"
actual_content=$(cat "$_AIT_EXTRACT_RESULT")
assert_eq "gz compat: extract content" "gz compat content" "$actual_content"

# _find_archive_for_task falls back to .tar.gz when no .tar.zst
result=$(_find_archive_for_task 60 "$TMPDIR_K/aitasks/archived")
assert_eq "gz compat: find falls back to gz" "$TMPDIR_K/aitasks/archived/_b0/old0.tar.gz" "$result"

# _find_archive_for_task prefers .tar.zst when both exist
staging2=$(mktemp -d)
echo "zst content" > "$staging2/t60_zst.md"
create_test_archive "$TMPDIR_K/aitasks/archived/_b0/old0.tar.zst" "$staging2"
rm -rf "$staging2"
source_archive_utils
result=$(_find_archive_for_task 60 "$TMPDIR_K/aitasks/archived")
assert_eq "gz compat: find prefers zst" "$TMPDIR_K/aitasks/archived/_b0/old0.tar.zst" "$result"
rm -rf "$TMPDIR_K"

# --- Group L: coexisting .tar.zst / .tar.gz twins (t2506) ---
# One read rule: every archive that exists is read; a .tar.gz member that its
# .tar.zst twin also holds is skipped (compared without leading "./", printed in
# the .tar.gz's own spelling).
echo "--- Group L: coexisting twins ---"
TMPDIR_L=$(setup_test_env)
AL="$TMPDIR_L/aitasks/archived"
source_archive_utils
zstL=$(archive_path_for_id 150 "$AL")
gzL="${zstL%.tar.zst}.tar.gz"
staging=$(mktemp -d)
echo "zst" > "$staging/t150_a.md"
create_test_archive "$zstL" "$staging"
rm -rf "$staging"
staging=$(mktemp -d)
echo "gz" > "$staging/t150_a.md"
echo "gz" > "$staging/t199_gzonly.md"
create_test_archive_gz "$gzL" "$staging"
rm -rf "$staging"
staging=$(mktemp -d)
echo "l" > "$staging/t10_x.md"
create_test_archive "$AL/old.tar.zst" "$staging"
create_test_archive_gz "$AL/old.tar.gz" "$staging"
rm -rf "$staging"

# _all_archive_paths lists all four kinds, numbered .tar.zst first
result=$(_all_archive_paths "$AL" 2>/dev/null || true)
expected=$(printf '%s\n' "$zstL" "$gzL" "$AL/old.tar.zst" "$AL/old.tar.gz")
assert_eq "twin: _all_archive_paths lists all four archives in order" "$expected" "$result"

# _search_all_archives (numbered only) finds the .tar.gz-only member, once
result=$(_search_all_archives "$AL" "t199_.*\.md$")
assert_contains "twin: search_all finds a .tar.gz-only member" "old1.tar.gz:" "$result"
result=$(_search_all_archives "$AL" "t150_.*\.md$")
assert_eq "twin: search_all reports a shared member once, from the .tar.zst" "$zstL:./t150_a.md" "$result"

# _archive_members_unique drops the shared member of a .tar.gz twin
result=$(_archive_members_unique "$gzL" 2>/dev/null | grep '\.md$' || true)
assert_eq "twin: unique members of the .tar.gz twin" "./t199_gzonly.md" "$result"
result=$(_archive_members_unique "$zstL" 2>/dev/null | grep '\.md$' || true)
assert_eq "twin: a .tar.zst lists all its members" "./t150_a.md" "$result"
result=$(_archive_members_unique "$AL/old.tar.gz" 2>/dev/null | grep '\.md$' || true)
assert_eq "twin: legacy old.tar.gz shared member is dropped" "" "$result"

# Empty twin: a valid .tar.zst with ZERO records (not a tar of an empty dir,
# which lists "./"). The NR==FNR idiom drops every .tar.gz member here.
TMPDIR_L2=$(setup_test_env)
zstE="$TMPDIR_L2/aitasks/archived/_b0/old0.tar.zst"
mkdir -p "$(dirname "$zstE")"
tar -cf - -T /dev/null | zstd -q -o "$zstE"
assert_eq "empty twin: the .tar.zst lists no records" "" "$(_archive_list "$zstE")"
staging=$(mktemp -d)
echo "a" > "$staging/t1_a.md"
echo "b" > "$staging/t2_b.md"
create_test_archive_gz "${zstE%.tar.zst}.tar.gz" "$staging"
rm -rf "$staging"
result=$(_archive_members_unique "${zstE%.tar.zst}.tar.gz" 2>/dev/null | grep -c '\.md$' || true)
assert_eq "empty twin: every .tar.gz member is still listed" "2" "$result"
rm -rf "$TMPDIR_L2"

# Large twin: a .tar.zst listing over 128 KiB (MAX_ARG_STRLEN) must not break
# the filter (no listing may travel through argv or the environment).
TMPDIR_L3=$(setup_test_env)
zstB="$TMPDIR_L3/aitasks/archived/_b0/old2.tar.zst"
staging=$(mktemp -d)
long=$(printf 'x%.0s' $(seq 1 90))
for i in $(seq 1 1600); do : > "$staging/t2${i}_${long}.md"; done
echo "shared" > "$staging/t250_shared.md"
mkdir -p "$(dirname "$zstB")"
create_test_archive "$zstB" "$staging"
rm -rf "$staging"
listing_bytes=$(_archive_list "$zstB" | wc -c)
if [[ "$listing_bytes" -gt 131072 ]]; then PASS=$((PASS + 1)); else FAIL=$((FAIL + 1)); echo "FAIL: large twin: listing is only $listing_bytes bytes"; fi
TOTAL=$((TOTAL + 1))
staging=$(mktemp -d)
echo "shared" > "$staging/t250_shared.md"
echo "only" > "$staging/t251_gzonly.md"
create_test_archive_gz "${zstB%.tar.zst}.tar.gz" "$staging"
rm -rf "$staging"
result=$(_archive_members_unique "${zstB%.tar.zst}.tar.gz" 2>/dev/null | grep '\.md$' || true)
assert_eq "large twin: only the .tar.gz-only member is listed" "./t251_gzonly.md" "$result"
rm -rf "$TMPDIR_L3"

# Spelling: the .tar.zst lists "./t150_a.md", the .tar.gz lists "t150_a.md".
# The shared member is still dropped; the gzip-only member keeps its spelling
# and extracts under it.
TMPDIR_L4=$(setup_test_env)
zstS="$TMPDIR_L4/aitasks/archived/_b0/old1.tar.zst"
gzS="${zstS%.tar.zst}.tar.gz"
staging=$(mktemp -d)
echo "zst" > "$staging/t150_a.md"
create_test_archive "$zstS" "$staging"
echo "gz only" > "$staging/t151_gzonly.md"
tar -czf "$gzS" -C "$staging" t150_a.md t151_gzonly.md
rm -rf "$staging"
assert_contains "spelling: the .tar.zst member carries ./" "./t150_a.md" "$(_archive_list "$zstS")"
result=$(_archive_members_unique "$gzS" 2>/dev/null || true)
assert_eq "spelling: shared member dropped, own spelling kept" "t151_gzonly.md" "$result"
if [[ -n "$result" ]]; then
    _extract_from_archive "$gzS" "$result"
    assert_eq "spelling: the gzip-only member extracts" "gz only" "$(cat "$_AIT_EXTRACT_RESULT")"
else
    FAIL=$((FAIL + 1)); TOTAL=$((TOTAL + 1)); echo "FAIL: spelling: nothing to extract"
fi
rm -rf "$TMPDIR_L4" "$TMPDIR_L"

# --- Group J2: EXIT-trap composition survives a re-source (t2023) ---
# The tests here reset the double-source guard and re-source, so the per-shell
# state (owner tag, pinned base, the stored caller handler) must survive a
# re-source in the same shell. Each case is a child bash with its own probe
# TMPDIR; what matters is what the child's EXIT leaves behind.
echo "--- Group J2: re-source keeps the composed EXIT trap ---"
TMPDIR_J2=$(setup_test_env)
staging=$(mktemp -d)
echo "j2 content" > "$staging/t91_j2.md"
create_test_archive "$TMPDIR_J2/aitasks/archived/_b0/old0.tar.zst" "$staging"
rm -rf "$staging"
J2_WARN="ran behind another command"

# j2_child <probe> <body-file> -- run a child that defines src (guard-reset
# source) and xt (one extraction, printing the extracted path); sets J2_OUT/J2_RC.
j2_child() {
    local probe="$1" body="$2"
    {
        echo "export SCRIPT_DIR='$PROJECT_DIR/.aitask-scripts' TMPDIR='$probe'"
        echo "A='$TMPDIR_J2/aitasks/archived/_b0/old0.tar.zst'"
        cat <<'EOF'
src() { unset _AIT_ARCHIVE_UTILS_LOADED; source "$SCRIPT_DIR/lib/archive_utils.sh"; }
xt() { _extract_from_archive "$A" "$(_search_archive "$A" 't91_.*\.md$')" && echo "$_AIT_EXTRACT_RESULT"; }
EOF
        cat "$body"
    } > "$TMPDIR_J2/child.sh"
    J2_RC=0
    J2_OUT="$(bash "$TMPDIR_J2/child.sh" 2>&1)" || J2_RC=$?
}
j2_left() { ls -A "$1" 2>/dev/null | grep -E '^(ait-archive\.|tmp\.)' || true; }

# J2a: one source vs two -- the caller's handler must still RUN after the second.
for n in 1 2; do
    probe=$(mktemp -d); mark="$TMPDIR_J2/mark_j2a_$n"
    cat > "$TMPDIR_J2/body.sh" <<EOF
trap 'touch "$mark"' EXIT
src
f=\$(xt); [[ -s "\$f" ]] && echo "X_OK"
if [[ $n == 2 ]]; then src; fi
echo "TRAP:\$(trap -p EXIT)"
echo "STORED:\$_AIT_ARCHIVE_CALLER_EXIT_TRAP"
EOF
    j2_child "$probe" "$TMPDIR_J2/body.sh"
    assert_eq "J2a ($n source(s)): child exits 0" "0" "$J2_RC"
    assert_contains "J2a ($n source(s)): extraction made" "X_OK" "$J2_OUT"
    assert_file_exists "J2a ($n source(s)): the caller's EXIT handler ran" "$mark"
    assert_contains "J2a ($n source(s)): the trap is the chain, once" \
        "TRAP:trap -- '_ait_archive_exit_chain --ait-id=0 \"\$@\"' EXIT" "$J2_OUT"
    assert_contains "J2a ($n source(s)): the stored caller handler is intact" \
        "STORED:touch \"$mark\"" "$J2_OUT"
    assert_eq "J2a ($n source(s)): the extraction made before the re-source was swept" "" "$(j2_left "$probe")"
    rm -rf "$probe"
done

# J2b: a later prepend (the real txn_chain_exit_trap), then a re-source -- each
# handler runs exactly once (no recursion through the stored text, no dup).
probe=$(mktemp -d); count="$TMPDIR_J2/count_j2b"
cat > "$TMPDIR_J2/body.sh" <<EOF
source "\$SCRIPT_DIR/lib/terminal_compat.sh"
source "\$SCRIPT_DIR/lib/txn_snapshot.sh"
trap 'echo caller >> "$count"' EXIT
src
txn_h() { echo txn >> "$count"; }
txn_chain_exit_trap txn_h
src
f=\$(xt); [[ -s "\$f" ]] && echo "X_OK"
EOF
j2_child "$probe" "$TMPDIR_J2/body.sh"
assert_eq "J2b: child exits 0" "0" "$J2_RC"
assert_contains "J2b: extraction made" "X_OK" "$J2_OUT"
assert_eq "J2b: prepended and caller handlers each ran exactly once" "$(printf 'txn\ncaller')" "$(cat "$count" 2>/dev/null)"
assert_eq "J2b: nothing left in TMPDIR" "" "$(j2_left "$probe")"
rm -rf "$probe"

# J2b (ledger): the bare ledger trap + a real txn prepend + a re-source must
# NEVER report success for an exit 42 -- it ends 1 with the first-command
# warning, exactly as the unwrapped composition does.
probe=$(mktemp -d)
cat > "$TMPDIR_J2/body.sh" <<'EOF'
set -euo pipefail
source "$SCRIPT_DIR/lib/terminal_compat.sh"
source "$SCRIPT_DIR/lib/ledger_block.sh"
source "$SCRIPT_DIR/lib/txn_snapshot.sh"
trap 'ait_ledger_lock_exit_trap' EXIT
src
f=$(xt); [[ -s "$f" ]] || exit 99
txn_chain_exit_trap _txn_exit_trap
src
exit 42
EOF
j2_child "$probe" "$TMPDIR_J2/body.sh"
assert_eq "J2b ledger: a lost status is reported as failure, never success" "1" "$J2_RC"
assert_contains "J2b ledger: the first-command detector still fires" "$J2_WARN" "$J2_OUT"
assert_eq "J2b ledger: the archive cleanup ran" "" "$(j2_left "$probe")"
rm -rf "$probe"

# J2b (ledger, explicit): the explicit spelling behind the same prepend +
# re-source receives the dying status the txn prepend restores (t2071).
probe=$(mktemp -d)
cat > "$TMPDIR_J2/body.sh" <<'EOF'
set -euo pipefail
source "$SCRIPT_DIR/lib/terminal_compat.sh"
source "$SCRIPT_DIR/lib/ledger_block.sh"
source "$SCRIPT_DIR/lib/txn_snapshot.sh"
my_cleanup() { :; }
trap 'rc=$?; my_cleanup; ait_ledger_lock_exit_trap "$rc"' EXIT
src
f=$(xt); [[ -s "$f" ]] || exit 99
txn_chain_exit_trap _txn_exit_trap
src
exit 42
EOF
j2_child "$probe" "$TMPDIR_J2/body.sh"
assert_eq "J2b ledger (explicit): the dying status survives the prepend" "42" "$J2_RC"
assert_not_contains "J2b ledger (explicit): no first-command warning" "$J2_WARN" "$J2_OUT"
assert_eq "J2b ledger (explicit): the archive cleanup ran" "" "$(j2_left "$probe")"
rm -rf "$probe"

# J2c: no prior trap -- a re-source leaves exactly the bare cleanup, once.
probe=$(mktemp -d)
cat > "$TMPDIR_J2/body.sh" <<'EOF'
src
f=$(xt); [[ -s "$f" ]] && echo "X_OK"
src
echo "TRAP:$(trap -p EXIT)"
EOF
j2_child "$probe" "$TMPDIR_J2/body.sh"
assert_contains "J2c: extraction made" "X_OK" "$J2_OUT"
assert_contains "J2c: the trap is the bare cleanup, once" "TRAP:trap -- '_ait_archive_cleanup' EXIT" "$J2_OUT"
assert_eq "J2c: nothing left in TMPDIR" "" "$(j2_left "$probe")"
rm -rf "$probe"

# J2d: the bash 3.2 path (`unset BASHPID` drops its special meaning). A
# guard-reset re-source inside ( ) carries the PROCESS pid as its tag there, so
# its exit must not sweep the parent's still-held extraction.
probe=$(mktemp -d); mark="$TMPDIR_J2/mark_j2d"
cat > "$TMPDIR_J2/body.sh" <<EOF
unset BASHPID
echo "BASHPID=[\${BASHPID:-}]"
trap 'touch "$mark"' EXIT
src
pf=\$(xt)
( src; sf=\$(xt); [[ -s "\$sf" ]] && echo "SUB_OK" )
if [[ -s "\$pf" ]]; then echo "PARENT_FILE_KEPT"; else echo "PARENT_FILE_GONE"; fi
EOF
j2_child "$probe" "$TMPDIR_J2/body.sh"
assert_contains "J2d: BASHPID really is unset in the child" "BASHPID=[]" "$J2_OUT"
assert_contains "J2d: the subshell extracted" "SUB_OK" "$J2_OUT"
assert_contains "J2d: the subshell's exit kept the parent's extraction" "PARENT_FILE_KEPT" "$J2_OUT"
assert_file_exists "J2d: the caller's EXIT handler ran" "$mark"
assert_eq "J2d: both extraction dirs were swept at the parent's exit" "" "$(j2_left "$probe")"
rm -rf "$probe" "$TMPDIR_J2"

# --- Group M: writer helpers (publish, placement, classification, lock) ---
echo "--- Group M: writer helpers ---"

source_archive_utils
# shellcheck source=../.aitask-scripts/lib/stale_lock.sh
source "$PROJECT_DIR/.aitask-scripts/lib/stale_lock.sh"
M_REAL_ZSTD="$(command -v zstd)"
M_REAL_TAR="$(command -v tar)"
M_REAL_MV="$(command -v mv)"
M_ROOT="$(mktemp -d)"
M_REPO="$M_ROOT/repo"
mkdir -p "$M_REPO/aitasks/archived" "$M_REPO/aiplans/archived"
git -C "$M_REPO" init --quiet
M_ARCH="$M_REPO/aitasks/archived"

m_mkbundle() {  # m_mkbundle <archive> <name=content>...
    local archive="$1"; shift
    local d kv
    d=$(mktemp -d "$M_ROOT/st.XXXXXX")
    for kv in "$@"; do
        mkdir -p "$d/$(dirname "${kv%%=*}")"
        printf '%s\n' "${kv#*=}" > "$d/${kv%%=*}"
    done
    create_test_archive "$archive" "$d"
    rm -rf "$d"
}
m_sha() { sha256sum "$1" | cut -d' ' -f1; }
m_list() { zstd -dc "$1" 2>/dev/null | tar -tf - 2>/dev/null | _archive_norm_listing | tr '\n' ' '; }

# Every publish test holds the writer lock in this (the main) process.
m_rc=0
archive_writer_lock_acquire "group-m" "$M_ARCH" "$M_REPO/aiplans/archived" || m_rc=$?
assert_eq "M0: writer lock acquired" "0" "$m_rc"
assert_eq "M0: lock lives in the repo's git admin dir" \
    "$(cd "$M_REPO/.git" && pwd -P)/aitask-archive-writers.lock" "$_AIT_ARCHIVE_LOCK_DIR"
assert_exit_zero "M0: ownership check passes in the main process" archive_writer_lock_owned
M_OTHER="$M_ROOT/other"; mkdir -p "$M_OTHER/x"; git -C "$M_OTHER" init --quiet
m_rc=0; archive_writer_lock_dir "$M_ARCH" "$M_OTHER/x" >/dev/null 2>&1 || m_rc=$?
assert_eq "M0: archives in different repositories are refused" "1" "$m_rc"

# M1: publish success, through a .tar.zst-suffixed sibling temp.
M_SRC="$M_ROOT/src1"; mkdir -p "$M_SRC/t50"
echo a > "$M_SRC/t50_a.md"; echo b > "$M_SRC/t50/t50_1_b.md"; echo m > "$M_SRC/manifest.txt"
m_rc=0; _archive_publish_dir "$M_SRC" "$M_ARCH/_b0/old0.tar.zst" || m_rc=$?
assert_eq "M1: publish returns 0" "0" "$m_rc"
assert_eq "M1: published member set" "manifest.txt t50/t50_1_b.md t50_a.md " "$(m_list "$M_ARCH/_b0/old0.tar.zst")"
assert_eq "M1: no temp left" "" "$(find "$M_ARCH" -name '.*.tmp.*' | head -1)"
# Pre-fix shape: a ".tar.zst.tmp.N" name is read as gzip by the suffix dispatch.
cp "$M_ARCH/_b0/old0.tar.zst" "$M_ROOT/x.tar.zst.tmp.1"
assert_exit_nonzero "M1: a .tar.zst.tmp.N name would not verify (suffix-dispatch trap)" \
    _archive_list_checked "$M_ROOT/x.tar.zst.tmp.1"

# M2: publish refused from a subshell and with a foreign token.
M_SHA=$(m_sha "$M_ARCH/_b0/old0.tar.zst")
M_SRC2="$M_ROOT/src2"; mkdir -p "$M_SRC2"; echo z > "$M_SRC2/t51_z.md"
m_rc=0; ( _archive_publish_dir "$M_SRC2" "$M_ARCH/_b0/old0.tar.zst" ) 2>/dev/null || m_rc=$?
assert_eq "M2: publish from a subshell refused" "1" "$m_rc"
assert_eq "M2: target byte-identical after subshell refusal" "$M_SHA" "$(m_sha "$M_ARCH/_b0/old0.tar.zst")"
m_tok="$_AIT_ARCHIVE_LOCK_TOKEN"; _AIT_ARCHIVE_LOCK_TOKEN="foreign-token"
m_rc=0; _archive_publish_dir "$M_SRC2" "$M_ARCH/_b0/old0.tar.zst" 2>/dev/null || m_rc=$?
_AIT_ARCHIVE_LOCK_TOKEN="$m_tok"
assert_eq "M2: publish with a foreign token refused" "1" "$m_rc"
assert_eq "M2: target byte-identical after token refusal" "$M_SHA" "$(m_sha "$M_ARCH/_b0/old0.tar.zst")"
assert_eq "M2: no temp left after refusals" "" "$(find "$M_ARCH" -name '.*.tmp.*' | head -1)"

# M3: destination type checks.
mkdir -p "$M_ROOT/stage/t50_x.md"
echo src > "$M_ROOT/srcfile"
m_rc=0; _archive_copy_file "$M_ROOT/srcfile" "$M_ROOT/stage/t50_x.md" 2>/dev/null || m_rc=$?
assert_eq "M3: copy onto a directory refused" "1" "$m_rc"
assert_eq "M3: the directory stays empty" "" "$(ls -A "$M_ROOT/stage/t50_x.md")"
ln -s "$M_ROOT/elsewhere" "$M_ROOT/stage/link.md"
m_rc=0; _archive_copy_file "$M_ROOT/srcfile" "$M_ROOT/stage/link.md" 2>/dev/null || m_rc=$?
assert_eq "M3: copy onto a symlink refused" "1" "$m_rc"
assert_file_not_exists "M3: nothing written through the symlink" "$M_ROOT/elsewhere"
mkdir -p "$M_ARCH/_b9/old9.tar.zst"
echo t > "$M_ROOT/tmpA"
m_rc=0; _archive_place_file "$M_ROOT/tmpA" "$M_ARCH/_b9/old9.tar.zst" replace 2>/dev/null || m_rc=$?
assert_eq "M3: replace onto a directory refused (status 1)" "1" "$m_rc"
assert_eq "M3: nothing moved into the directory" "" "$(ls -A "$M_ARCH/_b9/old9.tar.zst")"
m_rc=0; _archive_publish_dir "$M_SRC2" "$M_ARCH/_b9/old9.tar.zst" 2>/dev/null || m_rc=$?
assert_eq "M3: publish onto a directory refused" "1" "$m_rc"
assert_eq "M3: no temp left beside the directory target" "" "$(find "$M_ARCH/_b9" -name '.*.tmp.*' | head -1)"
echo existing > "$M_ROOT/exists.md"; ln -s "$M_ROOT/nowhere" "$M_ROOT/dangling.md"; mkdir -p "$M_ROOT/adir.md"
for d in exists.md dangling.md adir.md; do
    echo t > "$M_ROOT/tmpB"
    m_rc=0; _archive_place_file "$M_ROOT/tmpB" "$M_ROOT/$d" new 2>/dev/null || m_rc=$?
    assert_eq "M3: place-new over an existing $d refused (status 1)" "1" "$m_rc"
done
assert_eq "M3: the existing file is unchanged" "existing" "$(cat "$M_ROOT/exists.md")"

# M4: post-rename uncertainty (a cksum that lies about the destination) -> 2.
M_FAKE="$M_ROOT/fakebin"; mkdir -p "$M_FAKE"
cat > "$M_FAKE/cksum" <<EOF
#!/usr/bin/env bash
case "\$(basename -- "\${@: -1}")" in tmp*|.*.tmp.*) exec $(command -v cksum) "\$@" ;; esac
echo "1 1 \${@: -1}"
EOF
chmod +x "$M_FAKE/cksum"
echo payload > "$M_ROOT/tmpC"; echo old > "$M_ROOT/destC.md"
m_rc=0; PATH="$M_FAKE:$PATH" _archive_place_file "$M_ROOT/tmpC" "$M_ROOT/destC.md" replace 2>/dev/null || m_rc=$?
assert_eq "M4: verification failure after the rename is status 2" "2" "$m_rc"
assert_eq "M4: the destination holds the moved bytes" "payload" "$(cat "$M_ROOT/destC.md")"
m_rc=0; PATH="$M_FAKE:$PATH" _archive_publish_dir "$M_SRC2" "$M_ARCH/_b0/old0.tar.zst" 2>/dev/null || m_rc=$?
assert_eq "M4: publish passes status 2 through" "2" "$m_rc"
assert_eq "M4: the new bundle sits at the live path" "t51_z.md " "$(m_list "$M_ARCH/_b0/old0.tar.zst")"
assert_eq "M4: the guard was released" "" "$(ls -A "$_AIT_ARCHIVE_LOCK_DIR.gc" 2>/dev/null)"

# M5: a pack failure keeps the original byte-identical and leaves no temp.
cat > "$M_FAKE/zstd" <<EOF
#!/usr/bin/env bash
for a in "\$@"; do case "\$a" in -d|-dc|-t|-l|--decompress|--test) exec "$M_REAL_ZSTD" "\$@" ;; esac; done
out=""; prev=""
for a in "\$@"; do [[ "\$prev" == -o ]] && out="\$a"; prev="\$a"; done
[[ -n "\$out" ]] && printf garbage > "\$out"
cat >/dev/null; exit 1
EOF
chmod +x "$M_FAKE/zstd"; rm -f "$M_FAKE/cksum"
M_SHA=$(m_sha "$M_ARCH/_b0/old0.tar.zst")
m_rc=0; PATH="$M_FAKE:$PATH" _archive_publish_dir "$M_SRC" "$M_ARCH/_b0/old0.tar.zst" 2>/dev/null || m_rc=$?
rm -f "$M_FAKE/zstd"
assert_eq "M5: pack failure returns 1" "1" "$m_rc"
assert_eq "M5: original byte-identical" "$M_SHA" "$(m_sha "$M_ARCH/_b0/old0.tar.zst")"
assert_eq "M5: no temp left" "" "$(find "$M_ARCH" -name '.*.tmp.*' | head -1)"

# M6: member regexes.
m_pre=$(archive_parent_member_regex t 150)
m_cre=$(archive_child_member_regex t 150 1)
for n in t150_x.md ./t150_x.md t150_3d_render.md t150_12.md; do
    assert_exit_zero "M6: parent regex matches $n" grep -qE "$m_pre" <<< "$n"
done
for n in t150/t150_1_x.md t150_1_x.md t1500_x.md t15_x.md; do
    assert_exit_nonzero "M6: parent regex rejects $n" grep -qE "$m_pre" <<< "$n"
done
assert_exit_zero "M6: child regex matches t150/t150_1_x.md" grep -qE "$m_cre" <<< "./t150/t150_1_x.md"
assert_exit_nonzero "M6: child regex rejects a top-level child" grep -qE "$m_cre" <<< "t150_1_x.md"
assert_exit_nonzero "M6: child regex rejects another child" grep -qE "$m_cre" <<< "t150/t150_10_x.md"

# M7: record-identity classification.
m_hi=$'t50_new.md\n./t60/t60_1_new.md\np50_plan.md\nmanifest.txt'
m_lo=$'./t50_new.md\nt50_old.md\nt60/t60_1_old.md\np50_old.md\nmanifest.txt\nnotes.txt\nt70_x.md\nt60_1_stray.md'
m_out=$(_archive_classify_lower "$m_hi" "$m_lo" | cut -f1,2,3 | tr '\t' ':' | tr '\n' ' ')
assert_eq "M7: MERGE/DUP/AMBIG by id" \
    "DUP:./t50_new.md:t50 AMBIG:t50_old.md:t50 AMBIG:t60/t60_1_old.md:t60_1 AMBIG:p50_old.md:p50 DUP:manifest.txt:- MERGE:notes.txt:- MERGE:t70_x.md:t70 AMBIG:t60_1_stray.md:t60_1 " "$m_out"
assert_eq "M7: an empty higher listing makes every member MERGE" "MERGE MERGE " \
    "$(_archive_classify_lower "" $'t1_a.md\nx.txt' | cut -f1 | tr '\n' ' ')"
m_big=$(for i in $(seq 1 6000); do printf 't%d_some_long_record_name_for_size.md\n' "$i"; done)
assert_eq "M7: a higher listing over 128 KiB still works" "AMBIG" \
    "$(_archive_classify_lower "$m_big" "t5999_other.md" | cut -f1)"

# M8: checked list/extract.
m_mkbundle "$M_ROOT/good.tar.zst" "t1_a.md=a" "manifest.txt=m"
head -c 40 "$M_ROOT/good.tar.zst" > "$M_ROOT/trunc.tar.zst"
assert_exit_nonzero "M8: listing a truncated archive fails" _archive_list_checked "$M_ROOT/trunc.tar.zst"
mkdir -p "$M_ROOT/ex1" "$M_ROOT/ex2" "$M_ROOT/ex3"
m_rc=0; _archive_extract_checked "$M_ROOT/trunc.tar.zst" "$M_ROOT/ex1" 2>/dev/null || m_rc=$?
assert_eq "M8: extracting a truncated archive fails" "1" "$m_rc"
m_rc=0; _archive_extract_checked "$M_ROOT/good.tar.zst" "$M_ROOT/ex2" || m_rc=$?
assert_eq "M8: a non-.md regular member extracts and is accounted" "0" "$m_rc"
m_d=$(mktemp -d "$M_ROOT/st.XXXXXX"); echo a > "$m_d/t1_a.md"; ln -s t1_a.md "$m_d/t1_link.md"
create_test_archive "$M_ROOT/sym.tar.zst" "$m_d"
m_out=$(_archive_extract_checked "$M_ROOT/sym.tar.zst" "$M_ROOT/ex3" 2>&1) && m_rc=0 || m_rc=$?
assert_eq "M8: a symlink member fails the extraction" "1" "$m_rc"
assert_contains "M8: the symlink member is named" "t1_link.md" "$m_out"

# M9: corruption classifier.
m_cls() { local s; s=$(mktemp -d "$M_ROOT/cls.XXXXXX"); _archive_classify_unreadable "$1" "$s"; }
printf 'garbage bytes' > "$M_ROOT/garbage.tar.zst"; : > "$M_ROOT/empty.tar.zst"
assert_eq "M9: garbage is not_zstd" "CORRUPT:not_zstd" "$(m_cls "$M_ROOT/garbage.tar.zst")"
assert_eq "M9: empty is not_zstd" "CORRUPT:not_zstd" "$(m_cls "$M_ROOT/empty.tar.zst")"
assert_eq "M9: truncated frame" "CORRUPT:zstd_frame" "$(m_cls "$M_ROOT/trunc.tar.zst")"
m_d=$(mktemp -d "$M_ROOT/st.XXXXXX"); head -c 20000 /dev/urandom | base64 > "$m_d/t1_big.md"
tar -cf - -C "$m_d" . | zstd -q --check -o "$M_ROOT/flip.tar.zst"
m_sz=$(stat -c %s "$M_ROOT/flip.tar.zst"); m_off=$(( m_sz / 2 ))
printf '\x00' | dd of="$M_ROOT/flip.tar.zst" bs=1 seek="$m_off" conv=notrunc 2>/dev/null
printf '\xff' | dd of="$M_ROOT/flip.tar.zst" bs=1 seek="$((m_off + 1))" conv=notrunc 2>/dev/null
assert_contains "M9: flipped payload bytes are corruption" "CORRUPT:" "$(m_cls "$M_ROOT/flip.tar.zst")"
tar -cf - -C "$m_d" . | head -c 3000 | zstd -q -o "$M_ROOT/badtar.tar.zst"
assert_eq "M9: valid frame, truncated tar" "CORRUPT:tar_stream" "$(m_cls "$M_ROOT/badtar.tar.zst")"
assert_eq "M9: a healthy bundle is not reproducible" "UNREADABLE:not_reproducible" "$(m_cls "$M_ROOT/good.tar.zst")"
if [[ "$(id -u)" != 0 ]]; then
    cp "$M_ROOT/good.tar.zst" "$M_ROOT/noperm.tar.zst"; chmod 000 "$M_ROOT/noperm.tar.zst"
    assert_eq "M9: an unreadable file is io" "UNREADABLE:io" "$(m_cls "$M_ROOT/noperm.tar.zst")"
    chmod 600 "$M_ROOT/noperm.tar.zst"
fi
tar -cf - -C "$m_d" . | zstd -q --long=27 -o "$M_ROOT/long.tar.zst"
cat > "$M_FAKE/zstd" <<EOF
#!/usr/bin/env bash
for a in "\$@"; do case "\$a" in -d|-dc|-t) exec "$M_REAL_ZSTD" --memory=1MB "\$@" ;; esac; done
exec "$M_REAL_ZSTD" "\$@"
EOF
chmod +x "$M_FAKE/zstd"
m_out=$(PATH="$M_FAKE:$PATH" m_cls "$M_ROOT/long.tar.zst")
assert_contains "M9: a decoder resource limit is inconclusive" "UNREADABLE:decoder" "$m_out"
cat > "$M_FAKE/zstd" <<'EOF'
#!/usr/bin/env bash
echo "zstd: something nobody has seen before" >&2; exit 1
EOF
assert_contains "M9: an unrecognized decoder message is inconclusive" "UNREADABLE:decoder" \
    "$(PATH="$M_FAKE:$PATH" m_cls "$M_ROOT/good.tar.zst")"
rm -f "$M_FAKE/zstd"

# M10: the layer stack.
m_l0="$M_ROOT/l0"; m_l1="$M_ROOT/l1"; m_l2="$M_ROOT/l2"; m_l3="$M_ROOT/l3"; mkdir -p "$m_l0" "$m_l1" "$m_l2" "$m_l3"
echo hi > "$m_l0/t10_a.md"
echo dup > "$m_l1/t10_a.md"; echo new > "$m_l1/t11_b.md"; echo amb > "$m_l1/t10_renamed.md"
echo low > "$m_l2/t11_b.md"; echo low2 > "$m_l2/t11_other.md"; echo only > "$m_l2/t12_c.md"
_archive_stack_dirs "$M_ROOT/stk" "$m_l0" "$m_l1" "$m_l2"
assert_eq "M10: stack member set" "t10_a.md t11_b.md t12_c.md " "$(_archive_dir_files "$M_ROOT/stk" | tr '\n' ' ')"
assert_eq "M10: the highest copy wins" "hi" "$(cat "$M_ROOT/stk/t10_a.md")"
assert_eq "M10: a middle MERGE wins over the lowest" "new" "$(cat "$M_ROOT/stk/t11_b.md")"
assert_eq "M10: AMBIG layers" "1 2" "$_AIT_STACK_AMBIG_LAYERS"
assert_contains "M10: AMBIG record names both files" $'1\tt10_renamed.md\tt10\tt10_a.md' "$_AIT_STACK_AMBIG"
assert_contains "M10: lowest layer classified against both higher layers" $'2\tt11_other.md\tt11\tt11_b.md' "$_AIT_STACK_AMBIG"
_archive_stack_dirs "$M_ROOT/stk2" "$m_l3" "$m_l2"
assert_eq "M10: an empty highest layer takes the lower whole" "t11_b.md t11_other.md t12_c.md " \
    "$(_archive_dir_files "$M_ROOT/stk2" | tr '\n' ' ')"

# M11: guarded operation statuses.
echo keep > "$M_ROOT/destD.md"; echo t > "$M_ROOT/tmpD"
# A child whose token is not the lock's refuses under the guard (run directly).
m_out=$("${BASH}" -c 'lib="$1"; shift; source "$lib/terminal_compat.sh"; source "$lib/stale_lock.sh"
    source "$lib/archive_utils.sh"; _archive_guarded_op_child "$@"' _ "$_AIT_ARCHIVE_LIB_DIR" \
    "$_AIT_ARCHIVE_LOCK_DIR" "foreign-token" "$M_ROOT/markD" "$M_ROOT/dispD" \
    rename-replace "$M_ROOT/tmpD" "$M_ROOT/destD.md" 2>/dev/null; echo "rc=$?")
assert_eq "M11: a foreign token under the guard refuses (exit 71)" "rc=71" "$m_out"
assert_file_not_exists "M11: refusal leaves no dispatch marker" "$M_ROOT/dispD"
assert_eq "M11: refusal leaves the destination byte-identical" "keep" "$(cat "$M_ROOT/destD.md")"
assert_eq "M11: refusal released the guard" "" "$(ls -A "$_AIT_ARCHIVE_LOCK_DIR.gc" 2>/dev/null)"
cat > "$M_FAKE/mv" <<'EOF'
#!/usr/bin/env bash
exit 1
EOF
chmod +x "$M_FAKE/mv"
m_rc=0; PATH="$M_FAKE:$PATH" _archive_guarded_op rename-replace "$M_ROOT/tmpD" "$M_ROOT/destD.md" 2>/dev/null || m_rc=$?
rm -f "$M_FAKE/mv"
assert_eq "M11: a dispatched mv that fails is status 2" "2" "$m_rc"
assert_eq "M11: the main process released the guard by its mark" "" "$(ls -A "$_AIT_ARCHIVE_LOCK_DIR.gc" 2>/dev/null)"
m_rc=0; _archive_guarded_op frobnicate "$M_ROOT/destD.md" 2>/dev/null || m_rc=$?
assert_eq "M11: an unknown op is refused with status 1" "1" "$m_rc"
assert_file_exists "M11: an unknown op touched nothing" "$M_ROOT/destD.md"
cat > "$M_FAKE/hook" <<'EOF'
#!/usr/bin/env bash
[[ "$1" == before_rename ]] && exit 1
exit 0
EOF
chmod +x "$M_FAKE/hook"
m_rc=0; AIT_ARCHIVE_WRITER_HOOK="$M_FAKE/hook" _archive_guarded_op rename-replace "$M_ROOT/tmpD" "$M_ROOT/destD.md" 2>/dev/null || m_rc=$?
assert_eq "M11: a child stopped before dispatch is status 1" "1" "$m_rc"
assert_eq "M11: nothing renamed" "keep" "$(cat "$M_ROOT/destD.md")"
echo r1 > "$M_ROOT/rm1.md"; mkdir -p "$M_ROOT/rm2.md/sub"; echo x > "$M_ROOT/rm2.md/sub/f"
m_rc=0; _archive_guarded_remove "$M_ROOT/rm1.md" "$M_ROOT/rm2.md" 2>/dev/null || m_rc=$?
assert_eq "M11: a removal that fails in part is status 2" "2" "$m_rc"
assert_eq "M11: only the verifiably absent path is recorded" "$M_ROOT/rm1.md" "$(printf '%s' "$_AIT_REMOVED" | sed '/^$/d')"
m_rc=0; ( _archive_guarded_op remove "$M_ROOT/destD.md" ) 2>/dev/null || m_rc=$?
assert_eq "M11: a guarded op from a subshell is refused" "1" "$m_rc"
assert_file_exists "M11: the subshell refusal removed nothing" "$M_ROOT/destD.md"

archive_writer_lock_release
assert_dir_not_exists "M12: release removes the lock" "$(cd "$M_REPO/.git" && pwd -P)/aitask-archive-writers.lock"
chmod -R u+rwX "$M_ROOT" 2>/dev/null || true
rm -rf "$M_ROOT"

echo "--- M13: no-git lock key; same-name records in the stack ---"
M_ROOT=$(mktemp -d)
mkdir -p "$M_ROOT/proj/aitasks/archived" "$M_ROOT/proj/aiplans/archived" "$M_ROOT/other/aitasks/archived" "$M_ROOT/ta" "$M_ROOT/tb"
m_store="$(cd "$M_ROOT/proj/aitasks" && pwd -P)/.aitask-archive-writers.lock"
m_a=""; m_rc=0
m_a=$(cd "$M_ROOT/proj" && GIT_CEILING_DIRECTORIES="$M_ROOT" TMPDIR="$M_ROOT/ta" archive_writer_lock_dir aitasks/archived aiplans/archived) || m_rc=$?
assert_eq "M13: task and plan dirs outside git share one lock" "0" "$m_rc"
assert_eq "M13: the lock lives in the store, beside the task archive" "$m_store" "$m_a"
m_b=$(cd "$M_ROOT/proj" && GIT_CEILING_DIRECTORIES="$M_ROOT" TMPDIR="$M_ROOT/tb" archive_writer_lock_dir aitasks/archived aiplans/archived)
assert_eq "M13: the path does not depend on TMPDIR" "$m_a" "$m_b"
m_c=$(cd "$M_ROOT/other" && GIT_CEILING_DIRECTORIES="$M_ROOT" archive_writer_lock_dir aitasks/archived)
assert_not_contains "M13: another project gets another lock" "$m_a" "$m_c"
# Two live writers of one standalone store, each with its own TMPDIR.
(cd "$M_ROOT/proj" && GIT_CEILING_DIRECTORIES="$M_ROOT" TMPDIR="$M_ROOT/ta" "${BASH}" -c '
    lib="$1"; root="$2"; source "$lib/terminal_compat.sh"; source "$lib/stale_lock.sh"; source "$lib/archive_utils.sh"
    archive_writer_lock_acquire holder aitasks/archived aiplans/archived || exit 3
    : > "$root/held"
    while [[ ! -e "$root/go" ]]; do sleep 0.05; done
    archive_writer_lock_release' _ "$_AIT_ARCHIVE_LIB_DIR" "$M_ROOT") &
m_holder=$!
m_i=0; while [[ ! -e "$M_ROOT/held" ]] && (( m_i < 200 )); do sleep 0.05; m_i=$((m_i + 1)); done
assert_file_exists "M13: the first writer holds the lock" "$M_ROOT/held"
m_rc=0
m_was="$PWD"; cd "$M_ROOT/proj" || exit 1
GIT_CEILING_DIRECTORIES="$M_ROOT" TMPDIR="$M_ROOT/tb" archive_writer_lock_acquire contender aitasks/archived aiplans/archived 2>/dev/null || m_rc=$?
cd "$m_was" || exit 1
assert_eq "M13: a second writer with another TMPDIR is refused" "1" "$m_rc"
: > "$M_ROOT/go"; wait "$m_holder" || true
assert_dir_not_exists "M13: the holder released the lock" "$m_store"
# A plan-only store: the task archive dir does not exist yet, and creating it
# must not move the lock.
mkdir -p "$M_ROOT/po/aiplans/archived"; rm -f "$M_ROOT/held" "$M_ROOT/go"
m_po=$(cd "$M_ROOT/po" && GIT_CEILING_DIRECTORIES="$M_ROOT" archive_writer_lock_dir aitasks/archived aiplans/archived)
assert_eq "M13: a missing task archive dir still anchors the lock" "$(cd "$M_ROOT/po" && pwd -P)/aitasks/.aitask-archive-writers.lock" "$m_po"
(cd "$M_ROOT/po" && GIT_CEILING_DIRECTORIES="$M_ROOT" "${BASH}" -c '
    lib="$1"; root="$2"; source "$lib/terminal_compat.sh"; source "$lib/stale_lock.sh"; source "$lib/archive_utils.sh"
    archive_writer_lock_acquire holder aitasks/archived aiplans/archived || exit 3
    : > "$root/held"
    while [[ ! -e "$root/go" ]]; do sleep 0.05; done
    archive_writer_lock_release' _ "$_AIT_ARCHIVE_LIB_DIR" "$M_ROOT") &
m_holder=$!
m_i=0; while [[ ! -e "$M_ROOT/held" ]] && (( m_i < 200 )); do sleep 0.05; m_i=$((m_i + 1)); done
assert_file_exists "M13: the plan-only writer holds the lock" "$M_ROOT/held"
mkdir -p "$M_ROOT/po/aitasks/archived"
assert_eq "M13: creating the task archive dir keeps the lock path" "$m_po" \
    "$(cd "$M_ROOT/po" && GIT_CEILING_DIRECTORIES="$M_ROOT" archive_writer_lock_dir aitasks/archived aiplans/archived)"
m_rc=0; m_was="$PWD"; cd "$M_ROOT/po" || exit 1
GIT_CEILING_DIRECTORIES="$M_ROOT" archive_writer_lock_acquire contender aitasks/archived aiplans/archived 2>/dev/null || m_rc=$?
cd "$m_was" || exit 1
assert_eq "M13: a writer after the dir appears is refused" "1" "$m_rc"
: > "$M_ROOT/go"; wait "$m_holder" || true
mkdir -p "$M_ROOT/l0" "$M_ROOT/l1/t20"
printf 'z\n' > "$M_ROOT/l0/t10_z.md"; printf 'a\n' > "$M_ROOT/l0/t10_a.md"; printf 'b\n' > "$M_ROOT/l0/t11_b.md"
printf 'c\n' > "$M_ROOT/l1/t20/t20_1_a.md"; printf 'd\n' > "$M_ROOT/l1/t20/t20_1_b.md"; printf 'e\n' > "$M_ROOT/l1/t10_e.md"
_archive_stack_dirs "$M_ROOT/st" "$M_ROOT/l0" "$M_ROOT/l1"
assert_eq "M13: ids held under two names in the stage" \
    "$(printf 't10\tt10_a.md, t10_z.md\nt20_1\tt20/t20_1_a.md, t20/t20_1_b.md')" "$_AIT_STACK_SAMEID"
m_rc=0; _archive_stack_refuse_sameid "test" 2>/dev/null || m_rc=$?
assert_eq "M13: refusal when any id is held twice" "1" "$m_rc"
m_rc=0; _archive_stack_refuse_sameid "test" "t11" 2>/dev/null || m_rc=$?
assert_eq "M13: an id filter limits the refusal" "0" "$m_rc"
mkdir -p "$M_ROOT/l2"; printf 'x\n' > "$M_ROOT/l2/t30_a.md"; printf 'y\n' > "$M_ROOT/l2/t31_a.md"
_archive_stack_dirs "$M_ROOT/st2" "$M_ROOT/l2"
assert_eq "M13: no same-id record, nothing reported" "" "$_AIT_STACK_SAMEID"
rm -rf "$M_ROOT"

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
