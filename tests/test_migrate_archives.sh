#!/usr/bin/env bash
# test_migrate_archives.sh - Automated tests for aitask_migrate_archives.sh
# Run: bash tests/test_migrate_archives.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

# shellcheck source=lib/test_scaffold.sh
. "$PROJECT_DIR/tests/lib/test_scaffold.sh"

PASS=0
FAIL=0
TOTAL=0

# Shared assertion helpers (see tests/lib/asserts.sh)
. "$PROJECT_DIR/tests/lib/asserts.sh"
# Whole-archive state probes (member -> sha256 map, lookup winner)
. "$PROJECT_DIR/tests/lib/archive_state.sh"

# The scripts under test; a pre-fix control run points this at another tree.
UNDER_TEST="${AIT_TEST_SCRIPTS_DIR:-$PROJECT_DIR/.aitask-scripts}"





setup_test_env() {
    local tmpdir
    tmpdir="$(mktemp -d)"

    (
        cd "$tmpdir" || exit 1
        git init --quiet
        git config user.email "test@test.com"
        git config user.name "Test"

        mkdir -p aitasks/archived aiplans/archived tests
        setup_fake_aitask_repo "$PWD"

        cp "$PROJECT_DIR/ait" .
        cp "$PROJECT_DIR/.aitask-scripts/VERSION" .aitask-scripts/
        cp "$UNDER_TEST/aitask_migrate_archives.sh" .aitask-scripts/
        cp "$UNDER_TEST/lib/archive_utils.sh" .aitask-scripts/lib/
        # aitask_migrate_archives.sh sources task_utils.sh at startup since
        # t1725_2 (for assert_task_data_writable), so the fixture needs it or the
        # script dies before main(). Its own dependencies (stale_lock.sh,
        # data_symlinks.sh, ...) come from setup_fake_aitask_repo above.
        cp "$PROJECT_DIR/.aitask-scripts/lib/task_utils.sh" .aitask-scripts/lib/

        chmod +x ait .aitask-scripts/aitask_migrate_archives.sh
    )

    echo "$tmpdir"
}

create_tar_gz_from_dir() {
    local archive_path="$1"
    local content_dir="$2"
    mkdir -p "$(dirname "$archive_path")"
    tar -czf "$archive_path" -C "$content_dir" .
}

list_tar_zst() {
    local archive_path="$1"
    zstd -dc "$archive_path" 2>/dev/null | tar -tf -
}

make_staging_dir() {
    mktemp -d
}

echo "=== Testing aitask_migrate_archives.sh ==="
echo ""

# --- Test 1: Syntax check ---
echo "--- Test 1: Syntax check ---"
assert_exit_zero "Syntax check passes" bash -n "$PROJECT_DIR/.aitask-scripts/aitask_migrate_archives.sh"

# --- Test 2: Help output ---
echo "--- Test 2: Help output ---"
output_2=$("$PROJECT_DIR/.aitask-scripts/aitask_migrate_archives.sh" --help 2>&1)
assert_contains_ci "Help shows command purpose" "Convert numbered old*.tar.gz archives" "$output_2"

# --- Test 3: Dry-run numbered archives ---
echo "--- Test 3: Dry-run numbered archives ---"
TMPDIR_3="$(setup_test_env)"
(
    cd "$TMPDIR_3" || exit 1
    stage_task=$(make_staging_dir)
    echo "task 50" > "$stage_task/t50_old.md"
    create_tar_gz_from_dir aitasks/archived/_b0/old0.tar.gz "$stage_task"
    rm -rf "$stage_task"

    stage_plan=$(make_staging_dir)
    echo "plan 50" > "$stage_plan/p50_old.md"
    create_tar_gz_from_dir aiplans/archived/_b0/old0.tar.gz "$stage_plan"
    rm -rf "$stage_plan"
)
output_3=$(cd "$TMPDIR_3" && bash ./.aitask-scripts/aitask_migrate_archives.sh --dry-run 2>&1)
assert_contains_ci "Dry-run shows task numbered conversion" "Would convert numbered archive: aitasks/archived/_b0/old0.tar.gz -> aitasks/archived/_b0/old0.tar.zst" "$output_3"
assert_contains_ci "Dry-run shows plan numbered conversion" "Would convert numbered archive: aiplans/archived/_b0/old0.tar.gz -> aiplans/archived/_b0/old0.tar.zst" "$output_3"
rm -rf "$TMPDIR_3"

# --- Test 4: Numbered archive conversion ---
echo "--- Test 4: Numbered archive conversion ---"
TMPDIR_4="$(setup_test_env)"
(
    cd "$TMPDIR_4" || exit 1
    stage=$(make_staging_dir)
    echo "task 50" > "$stage/t50_old.md"
    echo "task 51" > "$stage/t51_old.md"
    create_tar_gz_from_dir aitasks/archived/_b0/old0.tar.gz "$stage"
    rm -rf "$stage"
)
(cd "$TMPDIR_4" && bash ./.aitask-scripts/aitask_migrate_archives.sh >/dev/null 2>&1)
assert_file_exists "Numbered conversion creates tar.zst" "$TMPDIR_4/aitasks/archived/_b0/old0.tar.zst"
assert_file_exists "Numbered conversion preserves source by default" "$TMPDIR_4/aitasks/archived/_b0/old0.tar.gz"
contents_4=$(list_tar_zst "$TMPDIR_4/aitasks/archived/_b0/old0.tar.zst")
assert_contains_ci "Converted numbered archive keeps first file" "t50_old.md" "$contents_4"
assert_contains_ci "Converted numbered archive keeps second file" "t51_old.md" "$contents_4"
rm -rf "$TMPDIR_4"

# --- Test 5: Delete-old removes converted numbered source ---
echo "--- Test 5: Delete-old removes converted numbered source ---"
TMPDIR_5="$(setup_test_env)"
(
    cd "$TMPDIR_5" || exit 1
    stage=$(make_staging_dir)
    echo "task 50" > "$stage/t50_old.md"
    create_tar_gz_from_dir aitasks/archived/_b0/old0.tar.gz "$stage"
    rm -rf "$stage"
)
(cd "$TMPDIR_5" && bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old >/dev/null 2>&1)
assert_file_exists "Delete-old still creates tar.zst" "$TMPDIR_5/aitasks/archived/_b0/old0.tar.zst"
assert_file_not_exists "Delete-old removes numbered tar.gz" "$TMPDIR_5/aitasks/archived/_b0/old0.tar.gz"
rm -rf "$TMPDIR_5"

# --- Test 6: Legacy task archive rebucketing ---
echo "--- Test 6: Legacy task archive rebucketing ---"
TMPDIR_6="$(setup_test_env)"
(
    cd "$TMPDIR_6" || exit 1
    stage=$(make_staging_dir)
    echo "task 50" > "$stage/t50_parent.md"
    echo "task 150" > "$stage/t150_parent.md"
    mkdir -p "$stage/t150"
    echo "child 150_2" > "$stage/t150/t150_2_child.md"
    create_tar_gz_from_dir aitasks/archived/old.tar.gz "$stage"
    rm -rf "$stage"
)
(cd "$TMPDIR_6" && bash ./.aitask-scripts/aitask_migrate_archives.sh >/dev/null 2>&1)
assert_file_exists "Legacy rebucketing creates bundle 0" "$TMPDIR_6/aitasks/archived/_b0/old0.tar.zst"
assert_file_exists "Legacy rebucketing creates bundle 1" "$TMPDIR_6/aitasks/archived/_b0/old1.tar.zst"
assert_file_exists "Legacy source preserved by default" "$TMPDIR_6/aitasks/archived/old.tar.gz"
assert_file_not_exists "Legacy rebucketing does not create root tar.zst" "$TMPDIR_6/aitasks/archived/old.tar.zst"
contents_6a=$(list_tar_zst "$TMPDIR_6/aitasks/archived/_b0/old0.tar.zst")
contents_6b=$(list_tar_zst "$TMPDIR_6/aitasks/archived/_b0/old1.tar.zst")
assert_contains_ci "Legacy task 50 moved to bundle 0" "t50_parent.md" "$contents_6a"
assert_contains_ci "Legacy task 150 moved to bundle 1" "t150_parent.md" "$contents_6b"
assert_contains_ci "Legacy child preserved under parent dir" "t150/t150_2_child.md" "$contents_6b"
rm -rf "$TMPDIR_6"

# --- Test 7: Legacy plan archive rebucketing ---
echo "--- Test 7: Legacy plan archive rebucketing ---"
TMPDIR_7="$(setup_test_env)"
(
    cd "$TMPDIR_7" || exit 1
    stage=$(make_staging_dir)
    echo "plan 50" > "$stage/p50_parent.md"
    mkdir -p "$stage/p150"
    echo "plan child 150_1" > "$stage/p150/p150_1_child.md"
    create_tar_gz_from_dir aiplans/archived/old.tar.gz "$stage"
    rm -rf "$stage"
)
(cd "$TMPDIR_7" && bash ./.aitask-scripts/aitask_migrate_archives.sh >/dev/null 2>&1)
assert_file_exists "Legacy plan rebucketing creates bundle 0" "$TMPDIR_7/aiplans/archived/_b0/old0.tar.zst"
assert_file_exists "Legacy plan rebucketing creates bundle 1" "$TMPDIR_7/aiplans/archived/_b0/old1.tar.zst"
contents_7a=$(list_tar_zst "$TMPDIR_7/aiplans/archived/_b0/old0.tar.zst")
contents_7b=$(list_tar_zst "$TMPDIR_7/aiplans/archived/_b0/old1.tar.zst")
assert_contains_ci "Legacy plan 50 moved to bundle 0" "p50_parent.md" "$contents_7a"
assert_contains_ci "Legacy plan child preserved under parent dir" "p150/p150_1_child.md" "$contents_7b"
rm -rf "$TMPDIR_7"

# --- Test 8: Rebucketing merges into existing tar.zst bundle ---
echo "--- Test 8: Rebucketing merges into existing tar.zst bundle ---"
TMPDIR_8="$(setup_test_env)"
(
    cd "$TMPDIR_8" || exit 1
    existing=$(make_staging_dir)
    echo "existing 150" > "$existing/t150_existing.md"
    mkdir -p aitasks/archived/_b0
    tar -cf - -C "$existing" . | zstd -q -f -o aitasks/archived/_b0/old1.tar.zst
    rm -rf "$existing"

    legacy=$(make_staging_dir)
    echo "new 151" > "$legacy/t151_new.md"
    create_tar_gz_from_dir aitasks/archived/old.tar.gz "$legacy"
    rm -rf "$legacy"
)
(cd "$TMPDIR_8" && bash ./.aitask-scripts/aitask_migrate_archives.sh >/dev/null 2>&1)
contents_8=$(list_tar_zst "$TMPDIR_8/aitasks/archived/_b0/old1.tar.zst")
assert_contains_ci "Merge keeps existing bundle content" "t150_existing.md" "$contents_8"
assert_contains_ci "Merge adds rebucketed legacy content" "t151_new.md" "$contents_8"
rm -rf "$TMPDIR_8"

# --- Test 9: Delete-old removes rebucketed legacy source ---
echo "--- Test 9: Delete-old removes rebucketed legacy source ---"
TMPDIR_9="$(setup_test_env)"
(
    cd "$TMPDIR_9" || exit 1
    legacy=$(make_staging_dir)
    echo "task 50" > "$legacy/t50_parent.md"
    create_tar_gz_from_dir aitasks/archived/old.tar.gz "$legacy"
    rm -rf "$legacy"
)
(cd "$TMPDIR_9" && bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old >/dev/null 2>&1)
assert_file_exists "Delete-old creates rebucketed target" "$TMPDIR_9/aitasks/archived/_b0/old0.tar.zst"
assert_file_not_exists "Delete-old removes legacy source" "$TMPDIR_9/aitasks/archived/old.tar.gz"
rm -rf "$TMPDIR_9"

# Fixture builders: <archive path> then name=content pairs (a name may hold a dir).
_mk_stage() {
    local d kv
    d=$(make_staging_dir)
    for kv in "$@"; do
        mkdir -p "$d/$(dirname "${kv%%=*}")"
        printf '%s\n' "${kv#*=}" > "$d/${kv%%=*}"
    done
    echo "$d"
}
mk_zst() {
    local a="$1" d; shift
    d=$(_mk_stage "$@"); mkdir -p "$(dirname "$a")"
    tar -cf - -C "$d" . | zstd -q -f -o "$a"; rm -rf "$d"
}
mk_gz() {
    local a="$1" d; shift
    d=$(_mk_stage "$@"); create_tar_gz_from_dir "$a" "$d"; rm -rf "$d"
}
zst_member() { zstd -dc "$1" 2>/dev/null | tar -xOf - "./$2" 2>/dev/null || zstd -dc "$1" 2>/dev/null | tar -xOf - "$2"; }
sha_of() { sha256sum "$1" | cut -d' ' -f1; }

# --- Test 10: An existing .tar.zst target is merged, never skipped ---
echo "--- Test 10: Existing target is merged with delete-old ---"
TMPDIR_10="$(setup_test_env)"
(
    cd "$TMPDIR_10" || exit 1
    mk_gz aitasks/archived/_b0/old0.tar.gz "t50_done.md=gz copy" "t51_gzonly.md=gz only"
    mk_zst aitasks/archived/_b0/old0.tar.zst "t50_done.md=zst copy"
)
before_10=$(archive_lookup_winner "$TMPDIR_10/aitasks/archived" t 50)
output_10=$(cd "$TMPDIR_10" && bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old 2>&1)
assert_contains_ci "Merged message emitted when tar.zst exists" "Merged numbered archive into existing target" "$output_10"
assert_eq "Merge keeps the .tar.zst copy of a shared record" "zst copy" "$(zst_member "$TMPDIR_10/aitasks/archived/_b0/old0.tar.zst" t50_done.md)"
assert_eq "Merge carries the gz-only record" "gz only" "$(zst_member "$TMPDIR_10/aitasks/archived/_b0/old0.tar.zst" t51_gzonly.md)"
assert_file_not_exists "Delete-old removes the merged tar.gz" "$TMPDIR_10/aitasks/archived/_b0/old0.tar.gz"
assert_eq "Lookup winner of 50 unchanged by the merge" "$before_10" "$(archive_lookup_winner "$TMPDIR_10/aitasks/archived" t 50)"
rm -rf "$TMPDIR_10"

# --- Test 10b: dry-run and no-delete-old variants of the merge ---
echo "--- Test 10b: Merge dry-run and keep-source variants ---"
TMPDIR_10b="$(setup_test_env)"
(
    cd "$TMPDIR_10b" || exit 1
    mk_gz aitasks/archived/_b0/old0.tar.gz "t50_done.md=gz copy" "t51_gzonly.md=gz only"
    mk_zst aitasks/archived/_b0/old0.tar.zst "t50_done.md=zst copy"
)
map_10b=$(archive_state_map "$TMPDIR_10b/aitasks/archived")
output_10b=$(cd "$TMPDIR_10b" && bash ./.aitask-scripts/aitask_migrate_archives.sh --dry-run 2>&1)
assert_contains_ci "Dry run announces a merge" "Would merge numbered archive into existing target" "$output_10b"
assert_eq "Dry run changes nothing" "$map_10b" "$(archive_state_map "$TMPDIR_10b/aitasks/archived")"
(cd "$TMPDIR_10b" && bash ./.aitask-scripts/aitask_migrate_archives.sh >/dev/null 2>&1)
assert_file_exists "Without --delete-old the tar.gz is kept" "$TMPDIR_10b/aitasks/archived/_b0/old0.tar.gz"
assert_eq "Without --delete-old the merge still happens" "gz only" "$(zst_member "$TMPDIR_10b/aitasks/archived/_b0/old0.tar.zst" t51_gzonly.md)"
rm -rf "$TMPDIR_10b"

# --- Test 11: Dispatcher path ---
echo "--- Test 11: Dispatcher path ---"
TMPDIR_11="$(setup_test_env)"
(
    cd "$TMPDIR_11" || exit 1
    stage=$(make_staging_dir)
    echo "task 50" > "$stage/t50_old.md"
    create_tar_gz_from_dir aitasks/archived/_b0/old0.tar.gz "$stage"
    rm -rf "$stage"
)
output_11=$(cd "$TMPDIR_11" && bash ./ait migrate-archives --dry-run 2>&1)
assert_contains_ci "Dispatcher routes to migrate-archives command" "Would convert numbered archive: aitasks/archived/_b0/old0.tar.gz -> aitasks/archived/_b0/old0.tar.zst" "$output_11"
rm -rf "$TMPDIR_11"

# --- Test 12: Rebucket never replaces a numbered copy with a stale legacy one ---
echo "--- Test 12: Rebucket precedence ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
(
    cd "$T" || exit 1
    mk_gz aitasks/archived/old.tar.gz "t150_example.md=legacy stale" "t160_legacyonly.md=legacy only"
    mk_zst aitasks/archived/_b0/old1.tar.zst "t150_example.md=numbered"
)
w150=$(archive_lookup_winner "$A" t 150)
(cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old >/dev/null 2>&1)
assert_eq "T12: numbered copy kept" "numbered" "$(zst_member "$A/_b0/old1.tar.zst" t150_example.md)"
assert_eq "T12: legacy-only record moved" "legacy only" "$(zst_member "$A/_b0/old1.tar.zst" t160_legacyonly.md)"
assert_file_not_exists "T12: legacy source deleted" "$A/old.tar.gz"
assert_eq "T12: lookup winner of 150 unchanged" "$w150" "$(archive_lookup_winner "$A" t 150)"
rm -rf "$T"

# --- Test 13: Every legacy member is accounted for ---
echo "--- Test 13: Mixed-content legacy archive ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
(cd "$T" && mk_gz aitasks/archived/old.tar.gz "t150_example.md=rec" "manifest.txt=notes")
sha13=$(sha_of "$A/old.tar.gz")
out13d=$(cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --dry-run 2>&1)
assert_contains "T13: dry run names the member that keeps the source" "keeps source: manifest.txt" "$out13d"
out13=$(cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old 2>&1) && rc13=0 || rc13=$?
assert_eq "T13: exit 0" "0" "$rc13"
assert_eq "T13: record rebucketed" "rec" "$(zst_member "$A/_b0/old1.tar.zst" t150_example.md)"
assert_file_exists "T13: legacy source kept" "$A/old.tar.gz"
assert_eq "T13: legacy source byte-identical" "$sha13" "$(sha_of "$A/old.tar.gz")"
assert_contains "T13: warning names the unplaceable member" "manifest.txt" "$out13"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
(
    cd "$T" || exit 1
    mk_gz aitasks/archived/old.tar.gz "t150_example.md=rec" "manifest.txt=notes"
    mk_zst aitasks/archived/old.tar.zst "manifest.txt=notes"
)
(cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old >/dev/null 2>&1)
assert_file_not_exists "T13b: a member old.tar.zst also holds is accounted (source deleted)" "$A/old.tar.gz"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
(
    cd "$T" || exit 1
    d=$(make_staging_dir); echo rec > "$d/t150_example.md"; ln -s t150_example.md "$d/t151_link.md"
    create_tar_gz_from_dir aitasks/archived/old.tar.gz "$d"; rm -rf "$d"
    mk_zst aitasks/archived/_b0/old1.tar.zst "t152_x.md=x"
)
map13c=$(archive_state_map "$A")
rc13c=0; (cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old >/dev/null 2>&1) || rc13c=$?
assert_eq "T13c: a symlink member fails the run" "1" "$rc13c"
assert_eq "T13c: every archive byte-identical" "$map13c" "$(archive_state_map "$A")"
assert_eq "T13c: legacy archive still present" "true" "$([[ -f "$A/old.tar.gz" ]] && echo true || echo false)"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
(
    cd "$T" || exit 1
    mk_gz aitasks/archived/_b0/old0.tar.gz "t50_done.md=d" "notes.txt=n"
    mk_zst aitasks/archived/_b0/old0.tar.zst "t50_done.md=d"
)
(cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old >/dev/null 2>&1)
assert_eq "T13d: convert carries a non-record member" "n" "$(zst_member "$A/_b0/old0.tar.zst" notes.txt)"
assert_file_not_exists "T13d: convert source deleted" "$A/_b0/old0.tar.gz"
rm -rf "$T"

# --- Test 14: old.tar.zst outranks old.tar.gz during the rebucket ---
echo "--- Test 14: Legacy twin precedence ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
(
    cd "$T" || exit 1
    mk_zst aitasks/archived/old.tar.zst "t170_x.md=legacy zst"
    mk_gz aitasks/archived/old.tar.gz "t170_x.md=legacy gz stale" "t180_gzonly.md=gz only"
)
w170=$(archive_lookup_winner "$A" t 170)
w180=$(archive_lookup_winner "$A" t 180)
assert_eq "T14: fixture 170 resolves to old.tar.zst" "old.tar.zst|t170_x.md|legacy zst" "$w170"
(cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old >/dev/null 2>&1)
assert_eq "T14: 170 still resolves to the old.tar.zst copy" "$w170" "$(archive_lookup_winner "$A" t 170)"
assert_eq "T14: 180 moved with the same content" "_b0/old1.tar.zst|t180_gzonly.md|gz only" "$(archive_lookup_winner "$A" t 180)"
assert_eq "T14: no numbered bundle holds t170_x.md" "" "$(archive_state_map "$A" | grep '^_b.*t170_x.md' || true)"
assert_file_not_exists "T14: legacy gz deleted" "$A/old.tar.gz"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
(
    cd "$T" || exit 1
    mk_zst aitasks/archived/old.tar.zst "t170_x.md=legacy zst"
    mk_gz aitasks/archived/old.tar.gz "t170_x.md=legacy gz stale"
)
out14b=$(cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old 2>&1) && rc14b=0 || rc14b=$?
assert_eq "T14b: all-shadowed exits 0" "0" "$rc14b"
assert_contains "T14b: counted as converted" "converted: 1" "$out14b"
assert_eq "T14b: no numbered bundle created" "" "$(ls -d "$A"/_b* 2>/dev/null || true)"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
(
    cd "$T" || exit 1
    printf 'garbage' > aitasks/archived/old.tar.zst
    mk_gz aitasks/archived/old.tar.gz "t180_gzonly.md=gz only"
)
map14c=$(archive_state_map "$A")
rc14c=0; (cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old >/dev/null 2>&1) || rc14c=$?
assert_eq "T14c: an unreadable old.tar.zst fails the run" "1" "$rc14c"
assert_eq "T14c: both legacy archives byte-identical" "$map14c" "$(archive_state_map "$A")"
rm -rf "$T"

# --- Test 15: renamed records (same id, different file name) ---
echo "--- Test 15: Renamed records are never merged or moved ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
(
    cd "$T" || exit 1
    mk_zst aitasks/archived/old.tar.zst "t170_new_title.md=auth"
    mk_gz aitasks/archived/old.tar.gz "t170_old_title.md=stale" "t180_gzonly.md=gz only"
)
w170=$(archive_lookup_winner "$A" t 170)
out15=$(cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old 2>&1)
assert_eq "T15a: fixture 170 is the auth copy" "old.tar.zst|t170_new_title.md|auth" "$w170"
assert_eq "T15a: lookup 170 unchanged" "$w170" "$(archive_lookup_winner "$A" t 170)"
assert_eq "T15a: no numbered bundle holds t170_old_title.md" "" "$(archive_state_map "$A" | grep '^_b.*t170_old_title' || true)"
assert_eq "T15a: t180 rebucketed" "_b0/old1.tar.zst|t180_gzonly.md|gz only" "$(archive_lookup_winner "$A" t 180)"
assert_file_exists "T15a: legacy gz kept" "$A/old.tar.gz"
assert_contains "T15a: warning names the id" "t170" "$out15"
assert_contains "T15a: warning names the stale file" "t170_old_title.md" "$out15"
assert_contains "T15a: warning names the winning file" "t170_new_title.md" "$out15"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
(
    cd "$T" || exit 1
    mk_zst aitasks/archived/_b0/old1.tar.zst "t150_new.md=auth"
    mk_gz aitasks/archived/old.tar.gz "t150_old.md=stale"
)
w150=$(archive_lookup_winner "$A" t 150)
(cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old >/dev/null 2>&1)
assert_eq "T15b: lookup 150 unchanged" "$w150" "$(archive_lookup_winner "$A" t 150)"
assert_eq "T15b: numbered bundle does not gain the stale name" "" "$(archive_state_map "$A" | grep '^_b.*t150_old' || true)"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
(
    cd "$T" || exit 1
    mk_gz aitasks/archived/_b0/old0.tar.gz "t50_old_title.md=stale" "t51_x.md=x"
    mk_zst aitasks/archived/_b0/old0.tar.zst "t50_new_title.md=auth"
)
w50=$(archive_lookup_winner "$A" t 50)
out15c=$(cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old 2>&1)
assert_eq "T15c: fixture 50 is the auth copy" "_b0/old0.tar.zst|t50_new_title.md|auth" "$w50"
assert_eq "T15c: lookup 50 unchanged" "$w50" "$(archive_lookup_winner "$A" t 50)"
assert_eq "T15c: zst member set" "t50_new_title.md t51_x.md " "$(list_tar_zst "$A/_b0/old0.tar.zst" | sed 's|^\./||' | grep -v '^$' | sort | tr '\n' ' ')"
assert_file_exists "T15c: gz kept" "$A/_b0/old0.tar.gz"
assert_contains "T15c: warning names the id" "t50" "$out15c"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"; P="$T/aiplans/archived"
(
    cd "$T" || exit 1
    mk_gz aitasks/archived/_b0/old0.tar.gz "t60/t60_1_old.md=stale"
    mk_zst aitasks/archived/_b0/old0.tar.zst "t60/t60_1_new.md=auth"
    mk_gz aiplans/archived/_b0/old0.tar.gz "p60/p60_1_old.md=stale"
    mk_zst aiplans/archived/_b0/old0.tar.zst "p60/p60_1_new.md=auth"
)
(cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old >/dev/null 2>&1)
assert_file_exists "T15d: child id is ambiguous (task gz kept)" "$A/_b0/old0.tar.gz"
assert_file_exists "T15d: child id is ambiguous (plan gz kept)" "$P/_b0/old0.tar.gz"
assert_eq "T15d: task zst does not gain the stale child" "" "$(archive_state_map "$A" | grep '^_b0/old0.tar.zst:.*t60_1_old' || true)"
assert_eq "T15d: plan zst does not gain the stale child" "" "$(archive_state_map "$P" | grep '^_b0/old0.tar.zst:.*p60_1_old' || true)"
assert_eq "T15d: child lookup unchanged" "_b0/old0.tar.zst|t60/t60_1_new.md|auth" "$(archive_lookup_winner "$A" t 60_1)"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
(
    cd "$T" || exit 1
    mk_zst aitasks/archived/_b0/old1.tar.zst "t150_new.md=auth"
    mk_gz aitasks/archived/_b0/old1.tar.gz "t150_old.md=stale"
    mk_gz aitasks/archived/old.tar.gz "t160_legacyonly.md=legacy"
)
w150=$(archive_lookup_winner "$A" t 150)
(cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old >/dev/null 2>&1)
assert_eq "T15e: zst holds the winner and the moved record, not the stale name" "t150_new.md t160_legacyonly.md " \
    "$(list_tar_zst "$A/_b0/old1.tar.zst" | sed 's|^\./||' | grep -v '^$' | sort | tr '\n' ' ')"
assert_eq "T15e: lookup 150 unchanged" "$w150" "$(archive_lookup_winner "$A" t 150)"
assert_file_exists "T15e: numbered gz kept (convert-phase AMBIG)" "$A/_b0/old1.tar.gz"
assert_file_not_exists "T15e: legacy gz deleted (its only record moved)" "$A/old.tar.gz"
rm -rf "$T"

# --- Test 16: Interrupted before publish -> nothing changes; rerun converges ---
echo "--- Test 16: Interruption after reading ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
(
    cd "$T" || exit 1
    mk_gz aitasks/archived/_b0/old0.tar.gz "t51_gzonly.md=gz only"
    mk_zst aitasks/archived/_b0/old0.tar.zst "t50_done.md=zst"
    printf '#!/usr/bin/env bash\n[[ "$1" == after_read ]] && exit 1\nexit 0\n' > hook.sh; chmod +x hook.sh
)
map16=$(archive_state_map "$A")
rc16=0; (cd "$T" && AIT_ARCHIVE_WRITER_HOOK="$T/hook.sh" bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old >/dev/null 2>&1) || rc16=$?
assert_eq "T16: interrupted run exits 99" "99" "$rc16"
assert_eq "T16: nothing changed" "$map16" "$(archive_state_map "$A")"
rc16=0; (cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old >/dev/null 2>&1) || rc16=$?
assert_eq "T16: rerun reclaims the dead writer's lock and succeeds" "0" "$rc16"
assert_eq "T16: rerun merged" "gz only" "$(zst_member "$A/_b0/old0.tar.zst" t51_gzonly.md)"
rm -rf "$T"

# --- Test 17: one record held under two names in one archive is not repacked ---
echo "--- Test 17: Same-archive duplicate id ---"
mk_gz_ordered() { local a="$1" d; shift; d=$(_mk_stage "$@"); mkdir -p "$(dirname "$a")"
    local -a names=(); local kv; for kv in "$@"; do names+=("./${kv%%=*}"); done
    tar -czf "$a" -C "$d" "${names[@]}"; rm -rf "$d"; }
T="$(setup_test_env)"; A="$T/aitasks/archived"
mk_gz_ordered "$A/_b0/old0.tar.gz" "t10_z.md=z first" "t10_a.md=a second" "t11_b.md=b"
w17=$(archive_lookup_winner "$A" t 10); map17=$(archive_state_map "$A")
rc17=0; out17=$(cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old 2>&1) || rc17=$?
assert_eq "T17: convert counts as failed" "1" "$rc17"
assert_contains "T17: warning names the id and both names" "record t10 is held under two names in one archive (t10_a.md, t10_z.md)" "$out17"
assert_eq "T17: nothing changed" "$map17" "$(archive_state_map "$A")"
assert_eq "T17: lookup winner unchanged" "$w17" "$(archive_lookup_winner "$A" t 10)"
rc17=0; out17=$(cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --dry-run --delete-old 2>&1) || rc17=$?
assert_eq "T17: the dry run reports the same failure" "1" "$rc17"
assert_contains "T17: the dry run names the id" "record t10 is held under two names in one archive (t10_a.md, t10_z.md)" "$out17"
assert_not_contains "T17: the dry run does not promise a conversion" "Would convert" "$out17"
assert_eq "T17: the dry run changed nothing" "$map17" "$(archive_state_map "$A")"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
mk_gz_ordered "$A/old.tar.gz" "t150_z.md=z first" "t150_a.md=a second" "t160_b.md=b"
w17=$(archive_lookup_winner "$A" t 150); map17=$(archive_state_map "$A")
rc17=0; out17=$(cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old 2>&1) || rc17=$?
assert_eq "T17b: rebucket counts as failed" "1" "$rc17"
assert_contains "T17b: warning names the id" "record t150 is held under two names in one archive" "$out17"
assert_eq "T17b: nothing changed" "$map17" "$(archive_state_map "$A")"
assert_eq "T17b: lookup winner unchanged" "$w17" "$(archive_lookup_winner "$A" t 150)"
rc17=0; out17=$(cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --dry-run --delete-old 2>&1) || rc17=$?
assert_eq "T17b: the dry run reports the same failure" "1" "$rc17"
assert_contains "T17b: the dry run names the id" "record t150 is held under two names in one archive" "$out17"
assert_not_contains "T17b: the dry run does not promise a rebucket" "Would rebucket" "$out17"
rm -rf "$T"

# A clean twin pair still previews as a merge (the dry-run read is not a refusal).
T="$(setup_test_env)"; A="$T/aitasks/archived"
mk_zst "$A/_b0/old0.tar.zst" "t10_a.md=zst"; mk_gz "$A/_b0/old0.tar.gz" "t10_a.md=gz" "t11_b.md=b"
rc17=0; out17=$(cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --dry-run --delete-old 2>&1) || rc17=$?
assert_eq "T17c: a clean pair previews with exit 0" "0" "$rc17"
assert_contains "T17c: preview says merge" "Would merge numbered archive into existing target" "$out17"
rm -rf "$T"

# --- Test 18: task data outside git ---
echo "--- Test 18: No git repository ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"; rm -rf "$T/.git"
mk_gz "$A/_b0/old0.tar.gz" "t10_a.md=a"
rc18=0; out18=$(cd "$T" && bash ./.aitask-scripts/aitask_migrate_archives.sh --delete-old 2>&1) || rc18=$?
assert_eq "T18: migrate runs outside git" "0" "$rc18"
assert_eq "T18: converted" "a" "$(zst_member "$A/_b0/old0.tar.zst" t10_a.md)"
assert_file_not_exists "T18: source deleted" "$A/_b0/old0.tar.gz"
assert_dir_not_exists "T18: the lock beside the task archive is released" "$T/aitasks/.aitask-archive-writers.lock"
rm -rf "$T"

echo ""
echo "Passed: $PASS / $TOTAL"

if [[ "$FAIL" -gt 0 ]]; then
    exit 1
fi
