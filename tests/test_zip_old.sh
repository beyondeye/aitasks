#!/usr/bin/env bash
# test_zip_old.sh - Automated tests for aitask_zip_old.sh
# Run: bash tests/test_zip_old.sh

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

# --- Test helpers ---

# Shared assertion helpers (see tests/lib/asserts.sh)
. "$PROJECT_DIR/tests/lib/asserts.sh"
# Whole-archive state probes (member -> sha256 map, lookup winner)
. "$PROJECT_DIR/tests/lib/archive_state.sh"

# The scripts under test; a pre-fix control run points this at another tree.
UNDER_TEST="${AIT_TEST_SCRIPTS_DIR:-$PROJECT_DIR/.aitask-scripts}"







# Create a mock task file with frontmatter
create_task_file() {
    local path="$1"
    local depends="${2:-[]}"
    mkdir -p "$(dirname "$path")"
    cat > "$path" << EOF
---
priority: medium
effort: medium
depends: $depends
status: Ready
---
Task content for $(basename "$path")
EOF
}

# Create a minimal mock task file (for archived files)
create_archived_file() {
    local path="$1"
    mkdir -p "$(dirname "$path")"
    echo "Archived content for $(basename "$path")" > "$path"
}

# Setup a test environment with git repo
setup_test_env() {
    local tmpdir
    tmpdir="$(mktemp -d)"

    # Create a git repo so git operations work
    (
        cd "$tmpdir" || exit 1
        git init --quiet
        git config user.email "test@test.com"
        git config user.name "Test"

        # Create required directories
        mkdir -p aitasks/archived
        mkdir -p aiplans/archived

        # Copy the script and its dependencies
        setup_fake_aitask_repo "$PWD"
        cp "$UNDER_TEST/aitask_zip_old.sh" .aitask-scripts/
        cp "$PROJECT_DIR/.aitask-scripts/lib/task_utils.sh" .aitask-scripts/lib/
        cp "$UNDER_TEST/lib/archive_utils.sh" .aitask-scripts/lib/

        # Initial commit
        git add -A
        git commit -m "Initial setup" --quiet
    )

    echo "$tmpdir"
}

echo "=== Testing aitask_zip_old.sh ==="
echo ""

# --- Test 1: Syntax check ---
echo "--- Test 1: Syntax check ---"
assert_exit_zero "Syntax check passes" bash -n "$PROJECT_DIR/.aitask-scripts/aitask_zip_old.sh"

# --- Test 2: Empty archived dirs — nothing to do ---
echo "--- Test 2: Empty archived dirs ---"
TMPDIR_2="$(setup_test_env)"
output_2=$(cd "$TMPDIR_2" && bash .aitask-scripts/aitask_zip_old.sh --dry-run 2>&1)
assert_contains_ci "Empty dirs: reports no files" "no files to archive" "$output_2"
rm -rf "$TMPDIR_2"

# --- Test 3: All parent tasks archived, no active children — all get archived ---
echo "--- Test 3: All parents archived, no active children ---"
TMPDIR_3="$(setup_test_env)"
(
    cd "$TMPDIR_3" || exit 1
    create_archived_file aitasks/archived/t50_old_task.md
    create_archived_file aitasks/archived/t51_another_task.md
    create_archived_file aiplans/archived/p50_old_task.md
    create_archived_file aiplans/archived/p51_another_task.md
)
output_3=$(cd "$TMPDIR_3" && bash .aitask-scripts/aitask_zip_old.sh --dry-run 2>&1)
assert_contains_ci "Test 3: t50 listed" "t50_old_task.md" "$output_3"
assert_contains_ci "Test 3: t51 listed" "t51_another_task.md" "$output_3"
assert_contains_ci "Test 3: p50 listed" "p50_old_task.md" "$output_3"
assert_contains_ci "Test 3: p51 listed" "p51_another_task.md" "$output_3"
rm -rf "$TMPDIR_3"

# --- Test 4: Active parent skips its archived children ---
echo "--- Test 4: Active parent skips archived children ---"
TMPDIR_4="$(setup_test_env)"
(
    cd "$TMPDIR_4" || exit 1
    # Active parent with children
    create_task_file aitasks/t10_parent.md
    create_task_file aitasks/t10/t10_3_active_child.md
    # Archived children of active parent
    create_archived_file aitasks/archived/t10/t10_1_done_child.md
    create_archived_file aitasks/archived/t10/t10_2_done_child.md
    create_archived_file aiplans/archived/p10/p10_1_done_child.md
    create_archived_file aiplans/archived/p10/p10_2_done_child.md
    # Also add an unrelated archived file that SHOULD be archived
    create_archived_file aitasks/archived/t5_unrelated.md
)
output_4=$(cd "$TMPDIR_4" && bash .aitask-scripts/aitask_zip_old.sh --dry-run 2>&1)
assert_not_contains_ci "Test 4: t10_1 NOT listed" "t10_1_done_child" "$output_4"
assert_not_contains_ci "Test 4: t10_2 NOT listed" "t10_2_done_child" "$output_4"
assert_not_contains_ci "Test 4: p10_1 NOT listed" "p10_1_done_child" "$output_4"
assert_not_contains_ci "Test 4: p10_2 NOT listed" "p10_2_done_child" "$output_4"
assert_contains_ci "Test 4: t5 IS listed" "t5_unrelated" "$output_4"
rm -rf "$TMPDIR_4"

# --- Test 5: Archived parent with all children done gets archived ---
echo "--- Test 5: Archived parent, all children done ---"
TMPDIR_5="$(setup_test_env)"
(
    cd "$TMPDIR_5" || exit 1
    # Parent is archived (no aitasks/t20/ directory)
    create_archived_file aitasks/archived/t20_done_parent.md
    create_archived_file aitasks/archived/t20/t20_1_child.md
    create_archived_file aitasks/archived/t20/t20_2_child.md
)
output_5=$(cd "$TMPDIR_5" && bash .aitask-scripts/aitask_zip_old.sh --dry-run 2>&1)
assert_contains_ci "Test 5: parent listed" "t20_done_parent" "$output_5"
assert_contains_ci "Test 5: child 1 listed" "t20_1_child" "$output_5"
assert_contains_ci "Test 5: child 2 listed" "t20_2_child" "$output_5"
rm -rf "$TMPDIR_5"

# --- Test 6: Inactive parent's children get archived ---
echo "--- Test 6: Inactive parent's children archived ---"
TMPDIR_6="$(setup_test_env)"
(
    cd "$TMPDIR_6" || exit 1
    # No aitasks/t30/ directory (parent is done)
    create_archived_file aitasks/archived/t30/t30_1_child.md
    create_archived_file aitasks/archived/t30/t30_2_child.md
)
output_6=$(cd "$TMPDIR_6" && bash .aitask-scripts/aitask_zip_old.sh --dry-run 2>&1)
assert_contains_ci "Test 6: child 1 listed" "t30_1_child" "$output_6"
assert_contains_ci "Test 6: child 2 listed" "t30_2_child" "$output_6"
rm -rf "$TMPDIR_6"

# --- Test 7: Plan files follow same logic ---
echo "--- Test 7: Plan files follow same logic ---"
TMPDIR_7="$(setup_test_env)"
(
    cd "$TMPDIR_7" || exit 1
    # Active parent
    create_task_file aitasks/t15_parent.md
    create_task_file aitasks/t15/t15_2_active.md
    # Archived plan children of active parent
    create_archived_file aiplans/archived/p15/p15_1_done.md
    # Archived plan of inactive parent
    create_archived_file aiplans/archived/p40/p40_1_done.md
)
output_7=$(cd "$TMPDIR_7" && bash .aitask-scripts/aitask_zip_old.sh --dry-run 2>&1)
assert_not_contains_ci "Test 7: p15_1 NOT listed" "p15_1_done" "$output_7"
assert_contains_ci "Test 7: p40_1 IS listed" "p40_1_done" "$output_7"
rm -rf "$TMPDIR_7"

# --- Test 8: Mixed scenario ---
echo "--- Test 8: Mixed scenario ---"
TMPDIR_8="$(setup_test_env)"
(
    cd "$TMPDIR_8" || exit 1
    # Active parent with children
    create_task_file aitasks/t10_parent.md
    create_task_file aitasks/t10/t10_3_active.md
    # Archived children of active parent (should be KEPT)
    create_archived_file aitasks/archived/t10/t10_1_done.md
    create_archived_file aiplans/archived/p10/p10_1_done.md
    # Inactive parent's children (should be ARCHIVED)
    create_archived_file aitasks/archived/t20/t20_1_done.md
    create_archived_file aiplans/archived/p20/p20_1_done.md
    # Standalone archived files (should be ARCHIVED)
    create_archived_file aitasks/archived/t50_standalone.md
    create_archived_file aiplans/archived/p50_standalone.md
)
output_8=$(cd "$TMPDIR_8" && bash .aitask-scripts/aitask_zip_old.sh --dry-run 2>&1)
assert_not_contains_ci "Test 8: t10_1 NOT listed" "t10_1_done" "$output_8"
assert_not_contains_ci "Test 8: p10_1 NOT listed" "p10_1_done" "$output_8"
assert_contains_ci "Test 8: t20_1 IS listed" "t20_1_done" "$output_8"
assert_contains_ci "Test 8: p20_1 IS listed" "p20_1_done" "$output_8"
assert_contains_ci "Test 8: t50 IS listed" "t50_standalone" "$output_8"
assert_contains_ci "Test 8: p50 IS listed" "p50_standalone" "$output_8"
rm -rf "$TMPDIR_8"

# --- Test 9: Actual archive creation ---
echo "--- Test 9: Actual archive creation ---"
TMPDIR_9="$(setup_test_env)"
(
    cd "$TMPDIR_9" || exit 1
    create_archived_file aitasks/archived/t50_old.md
    create_archived_file aitasks/archived/t51_old.md
    create_archived_file aiplans/archived/p50_old.md
    git add -A && git commit -m "Add test files" --quiet
)
(cd "$TMPDIR_9" && bash .aitask-scripts/aitask_zip_old.sh --no-commit 2>&1 >/dev/null)
assert_file_exists "Test 9: task tar.zst created" "$TMPDIR_9/aitasks/archived/_b0/old0.tar.zst"
assert_file_exists "Test 9: plan tar.zst created" "$TMPDIR_9/aiplans/archived/_b0/old0.tar.zst"
assert_file_not_exists "Test 9: t50 removed" "$TMPDIR_9/aitasks/archived/t50_old.md"
assert_file_not_exists "Test 9: t51 removed" "$TMPDIR_9/aitasks/archived/t51_old.md"
assert_file_not_exists "Test 9: p50 removed" "$TMPDIR_9/aiplans/archived/p50_old.md"
# Verify tar.gz contents
tar_contents_9=$(zstd -dc "$TMPDIR_9/aitasks/archived/_b0/old0.tar.zst" 2>/dev/null | tar -tf -)
assert_contains_ci "Test 9: tar contains t50" "t50_old.md" "$tar_contents_9"
assert_contains_ci "Test 9: tar contains t51" "t51_old.md" "$tar_contents_9"
rm -rf "$TMPDIR_9"

# --- Test 10: Cumulative archiving ---
echo "--- Test 10: Cumulative archiving ---"
TMPDIR_10="$(setup_test_env)"
(
    cd "$TMPDIR_10" || exit 1
    create_archived_file aitasks/archived/t50_first.md
    git add -A && git commit -m "First batch" --quiet
)
(cd "$TMPDIR_10" && bash .aitask-scripts/aitask_zip_old.sh --no-commit 2>&1 >/dev/null)
(
    cd "$TMPDIR_10" || exit 1
    create_archived_file aitasks/archived/t51_second.md
)
(cd "$TMPDIR_10" && bash .aitask-scripts/aitask_zip_old.sh --no-commit 2>&1 >/dev/null)
tar_contents_10=$(zstd -dc "$TMPDIR_10/aitasks/archived/_b0/old0.tar.zst" 2>/dev/null | tar -tf -)
assert_contains_ci "Test 10: tar still has first batch" "t50_first.md" "$tar_contents_10"
assert_contains_ci "Test 10: tar has second batch" "t51_second.md" "$tar_contents_10"
rm -rf "$TMPDIR_10"

# --- Test 11: Git commit message ---
echo "--- Test 11: Git commit message ---"
TMPDIR_11="$(setup_test_env)"
(
    cd "$TMPDIR_11" || exit 1
    # Active parent
    create_task_file aitasks/t10_parent.md
    create_task_file aitasks/t10/t10_2_active.md
    # Archivable file
    create_archived_file aitasks/archived/t50_old.md
    create_archived_file aiplans/archived/p50_old.md
    git add -A && git commit -m "Setup" --quiet
)
(cd "$TMPDIR_11" && bash .aitask-scripts/aitask_zip_old.sh 2>&1 >/dev/null)
commit_msg_11=$(cd "$TMPDIR_11" && git log -1 --pretty=%B)
assert_contains_ci "Test 11: commit mentions archive" "ait: Archive old files" "$commit_msg_11"
rm -rf "$TMPDIR_11"

# --- Test 12: Empty child dirs cleaned up ---
echo "--- Test 12: Empty child dirs cleaned up ---"
TMPDIR_12="$(setup_test_env)"
(
    cd "$TMPDIR_12" || exit 1
    # Inactive parent with one child to archive
    create_archived_file aitasks/archived/t30/t30_1_child.md
    git add -A && git commit -m "Setup" --quiet
)
(cd "$TMPDIR_12" && bash .aitask-scripts/aitask_zip_old.sh --no-commit 2>&1 >/dev/null)
assert_dir_not_exists "Test 12: empty child dir removed" "$TMPDIR_12/aitasks/archived/t30"
rm -rf "$TMPDIR_12"

# --- Test 13: No-commit flag ---
echo "--- Test 13: No-commit flag ---"
TMPDIR_13="$(setup_test_env)"
(
    cd "$TMPDIR_13" || exit 1
    create_archived_file aitasks/archived/t50_old.md
    git add -A && git commit -m "Setup" --quiet
)
(cd "$TMPDIR_13" && bash .aitask-scripts/aitask_zip_old.sh --no-commit 2>&1 >/dev/null)
# Check that there's no new commit (HEAD should still be "Setup")
last_commit_13=$(cd "$TMPDIR_13" && git log -1 --pretty=%s)
assert_eq "Test 13: no git commit made" "Setup" "$last_commit_13"
assert_file_exists "Test 13: archive still created" "$TMPDIR_13/aitasks/archived/_b0/old0.tar.zst"
rm -rf "$TMPDIR_13"

# --- Test 14: Verbose output ---
echo "--- Test 14: Verbose output ---"
TMPDIR_14="$(setup_test_env)"
(
    cd "$TMPDIR_14" || exit 1
    create_task_file aitasks/t10_parent.md
    create_task_file aitasks/t10/t10_2_active.md
    create_archived_file aitasks/archived/t10/t10_1_done.md
    create_archived_file aitasks/archived/t50_old.md
)
output_14=$(cd "$TMPDIR_14" && bash .aitask-scripts/aitask_zip_old.sh --dry-run -v 2>&1)
assert_contains_ci "Test 14: shows active parents" "Active parents:" "$output_14"
assert_contains_ci "Test 14: shows skipping msg" "Skipping (active siblings)" "$output_14"
rm -rf "$TMPDIR_14"

# --- Test 15: Dependency keeps archived task ---
echo "--- Test 15: Dependency keeps archived task ---"
TMPDIR_15="$(setup_test_env)"
(
    cd "$TMPDIR_15" || exit 1
    # Active task depends on archived t30
    create_task_file aitasks/t50_needs_30.md "['30']"
    create_archived_file aitasks/archived/t30_depended_on.md
    create_archived_file aitasks/archived/t31_not_depended.md
)
output_15=$(cd "$TMPDIR_15" && bash .aitask-scripts/aitask_zip_old.sh --dry-run 2>&1)
assert_not_contains_ci "Test 15: t30 NOT listed (kept as dependency)" "t30_depended_on" "$output_15"
assert_contains_ci "Test 15: t31 IS listed" "t31_not_depended" "$output_15"
rm -rf "$TMPDIR_15"

# --- Test 16: Dependency keeps archived plan ---
echo "--- Test 16: Dependency keeps archived plan ---"
TMPDIR_16="$(setup_test_env)"
(
    cd "$TMPDIR_16" || exit 1
    create_task_file aitasks/t50_needs_30.md "[30]"
    create_archived_file aiplans/archived/p30_depended_on.md
    create_archived_file aiplans/archived/p31_not_depended.md
)
output_16=$(cd "$TMPDIR_16" && bash .aitask-scripts/aitask_zip_old.sh --dry-run 2>&1)
assert_not_contains_ci "Test 16: p30 NOT listed (kept as dependency)" "p30_depended_on" "$output_16"
assert_contains_ci "Test 16: p31 IS listed" "p31_not_depended" "$output_16"
rm -rf "$TMPDIR_16"

# --- Test 17: Dependency keeps archived child task ---
echo "--- Test 17: Dependency keeps archived child ---"
TMPDIR_17="$(setup_test_env)"
(
    cd "$TMPDIR_17" || exit 1
    # Active task depends on child 30_2
    create_task_file aitasks/t50_needs_child.md "[30_2]"
    # Parent 30 is inactive (no aitasks/t30/)
    create_archived_file aitasks/archived/t30/t30_1_not_dep.md
    create_archived_file aitasks/archived/t30/t30_2_is_dep.md
)
output_17=$(cd "$TMPDIR_17" && bash .aitask-scripts/aitask_zip_old.sh --dry-run 2>&1)
assert_not_contains_ci "Test 17: t30_2 NOT listed (kept as dep)" "t30_2_is_dep" "$output_17"
assert_contains_ci "Test 17: t30_1 IS listed" "t30_1_not_dep" "$output_17"
rm -rf "$TMPDIR_17"

# --- Test 18: No dependency — archived task gets archived ---
echo "--- Test 18: No dependency, task archived ---"
TMPDIR_18="$(setup_test_env)"
(
    cd "$TMPDIR_18" || exit 1
    create_task_file aitasks/t50_active.md "[]"
    create_archived_file aitasks/archived/t30_no_dep.md
)
output_18=$(cd "$TMPDIR_18" && bash .aitask-scripts/aitask_zip_old.sh --dry-run 2>&1)
assert_contains_ci "Test 18: t30 IS listed" "t30_no_dep" "$output_18"
rm -rf "$TMPDIR_18"

# --- Test 19: Multiple depends formats parsed correctly ---
echo "--- Test 19: Multiple depends formats ---"
TMPDIR_19="$(setup_test_env)"
(
    cd "$TMPDIR_19" || exit 1
    # Format 1: quoted number
    create_task_file aitasks/t50_fmt1.md "['30']"
    # Format 2: plain number
    create_task_file aitasks/t51_fmt2.md "[31]"
    # Format 3: t-prefixed
    create_task_file aitasks/t52_fmt3.md "[t32]"
    # Format 4: child reference
    create_task_file aitasks/t53_fmt4.md "[33_2]"
    # Format 5: mixed
    create_task_file aitasks/t54_fmt5.md "[t34_1, 35]"
    # Archived files for each dep
    create_archived_file aitasks/archived/t30_dep.md
    create_archived_file aitasks/archived/t31_dep.md
    create_archived_file aitasks/archived/t32_dep.md
    create_archived_file aitasks/archived/t33/t33_2_dep.md
    create_archived_file aitasks/archived/t34/t34_1_dep.md
    create_archived_file aitasks/archived/t35_dep.md
    # Not depended on
    create_archived_file aitasks/archived/t36_nodep.md
)
output_19=$(cd "$TMPDIR_19" && bash .aitask-scripts/aitask_zip_old.sh --dry-run 2>&1)
assert_not_contains_ci "Test 19: t30 kept (quoted)" "t30_dep" "$output_19"
assert_not_contains_ci "Test 19: t31 kept (plain)" "t31_dep" "$output_19"
assert_not_contains_ci "Test 19: t32 kept (t-prefix)" "t32_dep" "$output_19"
assert_not_contains_ci "Test 19: t33_2 kept (child ref)" "t33_2_dep" "$output_19"
assert_not_contains_ci "Test 19: t34_1 kept (mixed t-prefix)" "t34_1_dep" "$output_19"
assert_not_contains_ci "Test 19: t35 kept (mixed plain)" "t35_dep" "$output_19"
assert_contains_ci "Test 19: t36 IS listed (no dep)" "t36_nodep" "$output_19"
rm -rf "$TMPDIR_19"

# ============================================================
# Tests: unpack subcommand
# ============================================================

echo ""
echo "=== Testing unpack subcommand ==="
echo ""

# --- Test 20: Unpack parent task from tar.zst ---
echo "--- Test 20: Unpack parent task from tar.zst ---"
TMPDIR_20="$(setup_test_env)"
(
    cd "$TMPDIR_20" || exit 1
    # Create tar with a parent task
    staging=$(mktemp -d)
    echo "task 50 content" > "$staging/t50_old_feature.md"
    echo "task 51 content" > "$staging/t51_other.md"
    tar -cf - -C "$staging" . | zstd -q -o aitasks/archived/old.tar.zst
    rm -rf "$staging"
    git add -A && git commit -m "Setup" --quiet
)
output_20=$(cd "$TMPDIR_20" && bash .aitask-scripts/aitask_zip_old.sh unpack 50 2>&1)
assert_contains_ci "Test 20: reports unpacked task" "UNPACKED_TASK:" "$output_20"
assert_contains_ci "Test 20: correct filename" "t50_old_feature.md" "$output_20"
assert_file_exists "Test 20: file extracted to filesystem" "$TMPDIR_20/aitasks/archived/t50_old_feature.md"
# Verify tar.zst still has the other task
tar_contents_20=$(zstd -dc "$TMPDIR_20/aitasks/archived/old.tar.zst" 2>/dev/null | tar -tf -)
assert_contains_ci "Test 20: tar still has t51" "t51_other.md" "$tar_contents_20"
assert_not_contains_ci "Test 20: tar no longer has t50" "t50_old_feature" "$tar_contents_20"
rm -rf "$TMPDIR_20"

# --- Test 21: Unpack parent + children ---
echo "--- Test 21: Unpack parent + children ---"
TMPDIR_21="$(setup_test_env)"
(
    cd "$TMPDIR_21" || exit 1
    staging=$(mktemp -d)
    echo "parent task" > "$staging/t50_parent.md"
    mkdir -p "$staging/t50"
    echo "child 1" > "$staging/t50/t50_1_child.md"
    echo "child 2" > "$staging/t50/t50_2_child.md"
    tar -cf - -C "$staging" . | zstd -q -o aitasks/archived/old.tar.zst
    rm -rf "$staging"
    git add -A && git commit -m "Setup" --quiet
)
output_21=$(cd "$TMPDIR_21" && bash .aitask-scripts/aitask_zip_old.sh unpack 50 2>&1)
assert_file_exists "Test 21: parent extracted" "$TMPDIR_21/aitasks/archived/t50_parent.md"
assert_file_exists "Test 21: child 1 extracted" "$TMPDIR_21/aitasks/archived/t50/t50_1_child.md"
assert_file_exists "Test 21: child 2 extracted" "$TMPDIR_21/aitasks/archived/t50/t50_2_child.md"
rm -rf "$TMPDIR_21"

# --- Test 22: Unpack also extracts plan files ---
echo "--- Test 22: Unpack extracts plan files too ---"
TMPDIR_22="$(setup_test_env)"
(
    cd "$TMPDIR_22" || exit 1
    # Task archive
    staging_t=$(mktemp -d)
    echo "task 50" > "$staging_t/t50_feature.md"
    tar -cf - -C "$staging_t" . | zstd -q -o aitasks/archived/old.tar.zst
    rm -rf "$staging_t"
    # Plan archive
    staging_p=$(mktemp -d)
    echo "plan 50" > "$staging_p/p50_feature.md"
    tar -cf - -C "$staging_p" . | zstd -q -o aiplans/archived/old.tar.zst
    rm -rf "$staging_p"
    git add -A && git commit -m "Setup" --quiet
)
output_22=$(cd "$TMPDIR_22" && bash .aitask-scripts/aitask_zip_old.sh unpack 50 2>&1)
assert_contains_ci "Test 22: unpacked task" "UNPACKED_TASK:" "$output_22"
assert_contains_ci "Test 22: unpacked plan" "UNPACKED_PLAN:" "$output_22"
assert_file_exists "Test 22: task file extracted" "$TMPDIR_22/aitasks/archived/t50_feature.md"
assert_file_exists "Test 22: plan file extracted" "$TMPDIR_22/aiplans/archived/p50_feature.md"
rm -rf "$TMPDIR_22"

# --- Test 23: No-op when not in archive ---
echo "--- Test 23: No-op when not in archive ---"
TMPDIR_23="$(setup_test_env)"
(
    cd "$TMPDIR_23" || exit 1
    # Task exists on filesystem, not in tar
    create_archived_file aitasks/archived/t50_on_disk.md
    git add -A && git commit -m "Setup" --quiet
)
output_23=$(cd "$TMPDIR_23" && bash .aitask-scripts/aitask_zip_old.sh unpack 50 2>&1)
assert_eq "Test 23: reports not in archive" "NOT_IN_ARCHIVE" "$output_23"
assert_file_exists "Test 23: filesystem file untouched" "$TMPDIR_23/aitasks/archived/t50_on_disk.md"
rm -rf "$TMPDIR_23"

# --- Test 24: No-op when task doesn't exist anywhere ---
echo "--- Test 24: No-op when task doesn't exist ---"
TMPDIR_24="$(setup_test_env)"
output_24=$(cd "$TMPDIR_24" && bash .aitask-scripts/aitask_zip_old.sh unpack 99999 2>&1)
assert_eq "Test 24: reports not in archive" "NOT_IN_ARCHIVE" "$output_24"
rm -rf "$TMPDIR_24"

# --- Test 25: Archive deleted when emptied ---
echo "--- Test 25: Archive deleted when emptied ---"
TMPDIR_25="$(setup_test_env)"
(
    cd "$TMPDIR_25" || exit 1
    # Only one task in the archive
    staging=$(mktemp -d)
    echo "only task" > "$staging/t50_only.md"
    tar -cf - -C "$staging" . | zstd -q -o aitasks/archived/old.tar.zst
    rm -rf "$staging"
    git add -A && git commit -m "Setup" --quiet
)
(cd "$TMPDIR_25" && bash .aitask-scripts/aitask_zip_old.sh unpack 50 2>&1 >/dev/null)
assert_file_exists "Test 25: file extracted" "$TMPDIR_25/aitasks/archived/t50_only.md"
assert_file_not_exists "Test 25: archive deleted (was only entry)" "$TMPDIR_25/aitasks/archived/old.tar.zst"
rm -rf "$TMPDIR_25"

# --- Test 26: t prefix accepted ---
echo "--- Test 26: t prefix accepted ---"
TMPDIR_26="$(setup_test_env)"
(
    cd "$TMPDIR_26" || exit 1
    staging=$(mktemp -d)
    echo "task 50" > "$staging/t50_prefix_test.md"
    tar -cf - -C "$staging" . | zstd -q -o aitasks/archived/old.tar.zst
    rm -rf "$staging"
    git add -A && git commit -m "Setup" --quiet
)
output_26=$(cd "$TMPDIR_26" && bash .aitask-scripts/aitask_zip_old.sh unpack t50 2>&1)
assert_contains_ci "Test 26: t prefix works" "UNPACKED_TASK:" "$output_26"
assert_file_exists "Test 26: file extracted with t prefix" "$TMPDIR_26/aitasks/archived/t50_prefix_test.md"
rm -rf "$TMPDIR_26"

echo ""
echo "=== Writer correctness: twin merge, failures, commit, unpack ==="
echo ""

# --- Fixtures and probes for the writer tests ---
Z_REAL_GIT="$(command -v git)"
Z_REAL_TAR="$(command -v tar)"
Z_REAL_ZSTD="$(command -v zstd)"
Z_REAL_CKSUM="$(command -v cksum)"

_z_stage() {
    local d kv
    d=$(mktemp -d)
    for kv in "$@"; do
        mkdir -p "$d/$(dirname "${kv%%=*}")"
        printf '%s\n' "${kv#*=}" > "$d/${kv%%=*}"
    done
    echo "$d"
}
z_zst() { local a="$1" d; shift; d=$(_z_stage "$@"); mkdir -p "$(dirname "$a")"; tar -cf - -C "$d" . | zstd -q -f -o "$a"; rm -rf "$d"; }
z_gz()  { local a="$1" d; shift; d=$(_z_stage "$@"); mkdir -p "$(dirname "$a")"; tar -czf "$a" -C "$d" .; rm -rf "$d"; }
z_list() { zstd -dc "$1" 2>/dev/null | tar -tf - 2>/dev/null | sed 's|^\./||' | grep -v '/$' | grep -v '^$' | LC_ALL=C sort | tr '\n' ' '; }
z_member() { zstd -dc "$1" 2>/dev/null | tar -xOf - "./$2" 2>/dev/null; }
z_sha() { sha256sum "$1" | cut -d' ' -f1; }
z_commit() { (cd "$1" && git add -A && git commit -q -m "${2:-fixture}"); }
z_head() { git -C "$1" rev-parse HEAD; }
z_tmps() { find "$1" -name '.*.tmp.*' 2>/dev/null | head -1; }
# z_run <dir> <args...>: ZOUT = combined output, ZRC = status.
z_run() {
    local d="$1"; shift
    ZRC=0
    ZOUT=$(cd "$d" && bash .aitask-scripts/aitask_zip_old.sh "$@" 2>&1) || ZRC=$?
}
# Fake binaries, one dir per test, put first on PATH through Z_PATH.
z_fakes() {
    local f="$1/fakebin"
    mkdir -p "$f"
    # tar: with FAKE_TAR_X_FAIL=<ERE>, an extraction whose member list matches fails.
    cat > "$f/tar" <<EOF
#!/usr/bin/env bash
if [[ -n "\${FAKE_TAR_X_FAIL:-}" ]]; then
    for a in "\$@"; do
        case "\$a" in -x*|x*)
            buf=\$(mktemp); cat > "\$buf"
            if "$Z_REAL_TAR" -tf "\$buf" 2>/dev/null | grep -qE "\$FAKE_TAR_X_FAIL"; then rm -f "\$buf"; exit 1; fi
            "$Z_REAL_TAR" "\$@" < "\$buf"; rc=\$?; rm -f "\$buf"; exit \$rc ;;
        esac
    done
fi
exec "$Z_REAL_TAR" "\$@"
EOF
    # zstd: with FAKE_ZSTD_PACK_FAIL=1, compression writes garbage and fails.
    cat > "$f/zstd" <<EOF
#!/usr/bin/env bash
if [[ "\${FAKE_ZSTD_PACK_FAIL:-}" == 1 ]]; then
    dec=0; out=""; prev=""
    for a in "\$@"; do case "\$a" in -d|-dc|-t|-l) dec=1 ;; esac; [[ "\$prev" == -o ]] && out="\$a"; prev="\$a"; done
    if (( dec == 0 )); then [[ -n "\$out" ]] && printf garbage > "\$out"; cat >/dev/null; exit 1; fi
fi
exec "$Z_REAL_ZSTD" "\$@"
EOF
    # git: FAKE_GIT_FAIL=add_bundle fails an add naming a bundle; =commit fails commits.
    cat > "$f/git" <<EOF
#!/usr/bin/env bash
case "\${FAKE_GIT_FAIL:-}" in
    add_bundle) if [[ " \$* " == *" add "* && "\$*" == *_b*/old*.tar.zst* ]]; then echo "fake: add failed" >&2; exit 1; fi ;;
    commit) for a in "\$@"; do [[ "\$a" == commit ]] && { echo "fake: commit failed" >&2; exit 1; }; done ;;
esac
exec "$Z_REAL_GIT" "\$@"
EOF
    # cksum: with FAKE_CKSUM_LIE=1, lies about any file that is not a temp.
    cat > "$f/cksum" <<EOF
#!/usr/bin/env bash
if [[ "\${FAKE_CKSUM_LIE:-}" == 1 ]]; then
    case "\$(basename -- "\${@: -1}")" in .*.tmp.*) ;; *) echo "1 1 \${@: -1}"; exit 0 ;; esac
fi
exec "$Z_REAL_CKSUM" "\$@"
EOF
    chmod +x "$f"/*
    echo "$f"
}
# The ids a tree-ish holds, loose and bundled, one "<id>:<where>" per copy.
# The paths a failure message lists as changed by the run ("  <path>" lines).
z_listed() {
    printf '%s\n' "$1" | sed 's/\x1b\[[0-9;]*m//g' | sed -n 's/^  \(ai[a-z]*\/archived\/.*\)$/\1/p'
}
# Commit exactly the listed paths, as someone following the guidance would.
z_commit_listed() {
    local t="$1" out="$2" p
    local -a ps=()
    while IFS= read -r p; do [[ -n "$p" ]] && ps+=("$p"); done < <(z_listed "$out")
    cp "$PROJECT_DIR/.aitask-scripts/aitask_task_commit.sh" "$t/.aitask-scripts/" 2>/dev/null || true
    (cd "$t" && ./.aitask-scripts/aitask_task_commit.sh -m "ait: Archive old files to numbered bundles" "${ps[@]}" 2>&1) || true
}
GUIDANCE="Nothing was committed. Review ./ait git status -- aitasks/archived aiplans/archived before committing"

z_head_records() {
    local d="$1" p
    git -C "$d" ls-tree -r --name-only HEAD -- aitasks/archived | while IFS= read -r p; do
        case "$p" in
            *.tar.zst) git -C "$d" show "HEAD:$p" | zstd -dc 2>/dev/null | tar -tf - 2>/dev/null \
                         | sed 's|^\./||' | grep '\.md$' | sed -E 's|^(t[0-9]+)_.*|\1|' | sed "s|\$|:$p|" ;;
            *.md) basename "$p" | sed -E 's|^(t[0-9]+)_.*|\1|' | sed 's|$|:loose|' ;;
        esac
    done | LC_ALL=C sort
}

# --- W1: twin merge ---
echo "--- W1: Twin merge into the numbered bundle ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst "$A/_b0/old0.tar.zst" "t10_a.md=zst copy"
z_gz "$A/_b0/old0.tar.gz" "t10_a.md=stale gz" "t11_gzonly.md=gz only"
create_archived_file "$A/t12_new.md"; z_commit "$T"
z_run "$T"
assert_eq "W1: exit 0" "0" "$ZRC"
assert_eq "W1: all three records in the .tar.zst" "t10_a.md t11_gzonly.md t12_new.md " "$(z_list "$A/_b0/old0.tar.zst")"
assert_eq "W1: the .tar.zst copy of a shared record wins" "zst copy" "$(z_member "$A/_b0/old0.tar.zst" t10_a.md)"
assert_file_not_exists "W1: twin removed" "$A/_b0/old0.tar.gz"
assert_eq "W1: commit leaves the archive dir clean" "" "$(git -C "$T" status --porcelain -- aitasks/archived)"
assert_eq "W1: HEAD holds the published blob" "$(git -C "$T" hash-object "$A/_b0/old0.tar.zst")" "$(git -C "$T" rev-parse HEAD:aitasks/archived/_b0/old0.tar.zst)"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst "$A/_b0/old0.tar.zst" "t10_a.md=a"
printf 'not a gzip' > "$A/_b0/old0.tar.gz"; create_archived_file "$A/t12_new.md"; z_commit "$T"
gzsha=$(z_sha "$A/_b0/old0.tar.gz")
z_run "$T"
assert_eq "W1b: unreadable twin: exit 0" "0" "$ZRC"
assert_eq "W1b: unreadable twin left byte-identical" "$gzsha" "$(z_sha "$A/_b0/old0.tar.gz")"
assert_contains "W1b: warning names the twin" "old0.tar.gz" "$ZOUT"
rm -rf "$T"

# --- W2: injected pack failure ---
echo "--- W2: Pack failure keeps every source ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"; F=$(z_fakes "$T")
z_zst "$A/_b0/old0.tar.zst" "t10_a.md=a"; z_gz "$A/_b0/old0.tar.gz" "t11_b.md=b"
create_archived_file "$A/t12_new.md"; z_commit "$T"
map=$(archive_state_map "$A"); head0=$(z_head "$T")
ZRC=0; ZOUT=$(cd "$T" && FAKE_ZSTD_PACK_FAIL=1 PATH="$F:$PATH" bash .aitask-scripts/aitask_zip_old.sh 2>&1) || ZRC=$?
assert_eq "W2: non-zero exit" "1" "$ZRC"
assert_eq "W2: every archive and loose file unchanged" "$map" "$(archive_state_map "$A")"
assert_eq "W2: no commit" "$head0" "$(z_head "$T")"
assert_eq "W2: no temp left" "" "$(z_tmps "$A")"
assert_contains "W2: says nothing was changed" "Nothing was changed." "$ZOUT"
rm -rf "$T"

if [[ "$(id -u)" != 0 ]]; then
    T="$(setup_test_env)"; A="$T/aitasks/archived"
    z_zst "$A/_b0/old0.tar.zst" "t10_a.md=a"; create_archived_file "$A/t12_new.md"; z_commit "$T"
    chmod 000 "$A/t12_new.md"; bsha=$(z_sha "$A/_b0/old0.tar.zst"); head0=$(z_head "$T")
    z_run "$T"
    chmod 644 "$A/t12_new.md" 2>/dev/null || true
    assert_eq "W2b: staging failure: non-zero exit" "1" "$ZRC"
    assert_eq "W2b: bundle byte-identical" "$bsha" "$(z_sha "$A/_b0/old0.tar.zst")"
    assert_file_exists "W2b: loose source kept" "$A/t12_new.md"
    assert_eq "W2b: no commit" "$head0" "$(z_head "$T")"
    rm -rf "$T"
fi

# --- W3: corrupt target ---
echo "--- W3: Corrupt live bundle ---"
w3_setup() {
    T="$(setup_test_env)"; A="$T/aitasks/archived"
    mkdir -p "$A/_b0"; printf 'garbage' > "$A/_b0/old0.tar.zst"; echo prev > "$A/_b0/old0.tar.zst.bak"
    create_archived_file "$A/t12_new.md"; z_commit "$T"
    GSHA=$(z_sha "$A/_b0/old0.tar.zst"); BSHA=$(z_sha "$A/_b0/old0.tar.zst.bak")
}
w3_setup
z_run "$T"
assert_eq "W3i: exit 0" "0" "$ZRC"
assert_eq "W3i: live path holds the new bundle" "t12_new.md " "$(z_list "$A/_b0/old0.tar.zst")"
assert_eq "W3i: .bak.1 holds the corrupt bytes" "$GSHA" "$(z_sha "$A/_b0/old0.tar.zst.bak.1")"
assert_eq "W3i: existing .bak untouched" "$BSHA" "$(z_sha "$A/_b0/old0.tar.zst.bak")"
assert_contains "W3i: summary names the backup" "old0.tar.zst.bak.1" "$ZOUT"
rm -rf "$T"

w3_setup; F=$(z_fakes "$T")
ZRC=0; ZOUT=$(cd "$T" && FAKE_ZSTD_PACK_FAIL=1 PATH="$F:$PATH" bash .aitask-scripts/aitask_zip_old.sh 2>&1) || ZRC=$?
assert_eq "W3ii: publish failure: non-zero" "1" "$ZRC"
assert_eq "W3ii: live path still holds the corrupt bytes" "$GSHA" "$(z_sha "$A/_b0/old0.tar.zst")"
assert_eq "W3ii: existing .bak untouched" "$BSHA" "$(z_sha "$A/_b0/old0.tar.zst.bak")"
assert_file_not_exists "W3ii: no .bak.1 left" "$A/_b0/old0.tar.zst.bak.1"
assert_eq "W3ii: no temp left" "" "$(z_tmps "$A")"
assert_file_exists "W3ii: loose source kept" "$A/t12_new.md"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
d=$(_z_stage "t10_a.md=$(head -c 6000 /dev/zero | tr '\0' a)"); mkdir -p "$A/_b0"
tar -cf - -C "$d" . | head -c 2000 | zstd -q -o "$A/_b0/old0.tar.zst"; rm -rf "$d"
create_archived_file "$A/t12_new.md"; z_commit "$T"; GSHA=$(z_sha "$A/_b0/old0.tar.zst")
z_run "$T"
assert_eq "W3iii: truncated tar in a valid frame is recovered" "0" "$ZRC"
assert_eq "W3iii: backup holds the corrupt bytes" "$GSHA" "$(z_sha "$A/_b0/old0.tar.zst.bak")"
rm -rf "$T"

w3_setup; F=$(z_fakes "$T"); head0=$(z_head "$T")
ZRC=0; ZOUT=$(cd "$T" && FAKE_CKSUM_LIE=1 PATH="$F:$PATH" bash .aitask-scripts/aitask_zip_old.sh 2>&1) || ZRC=$?
assert_eq "W3iv: failure after the rename: non-zero" "1" "$ZRC"
assert_eq "W3iv: no commit" "$head0" "$(z_head "$T")"
copies=0; for f in "$A"/_b0/*; do [[ -f "$f" && "$(z_sha "$f")" == "$GSHA" ]] && copies=$((copies + 1)); done
assert_eq "W3iv: one file still holds the original bytes" "1" "$copies"
assert_eq "W3iv: it is the new backup" "$GSHA" "$(z_sha "$A/_b0/old0.tar.zst.bak.1")"
assert_eq "W3iv: existing .bak untouched" "$BSHA" "$(z_sha "$A/_b0/old0.tar.zst.bak")"
assert_file_exists "W3iv: loose source kept" "$A/t12_new.md"
assert_contains "W3iv: names the possibly replaced bundle" "old0.tar.zst may already hold an unverified new bundle" "$ZOUT"
assert_contains "W3iv: names the backup" "original bytes are kept in aitasks/archived/_b0/old0.tar.zst.bak.1" "$ZOUT"
assert_not_contains "W3iv: no commit command" "aitask_task_commit.sh" "$ZOUT"
assert_not_contains "W3iv: no 'Nothing was changed.'" "Nothing was changed." "$ZOUT"
rm -rf "$T"

# --- W4: a healthy bundle that fails to extract is never rewritten ---
echo "--- W4: Extraction failure without corruption evidence ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"; F=$(z_fakes "$T")
z_zst "$A/_b0/old0.tar.zst" "t10_a.md=a"; create_archived_file "$A/t12_new.md"; z_commit "$T"
bsha=$(z_sha "$A/_b0/old0.tar.zst"); head0=$(z_head "$T")
ZRC=0; ZOUT=$(cd "$T" && FAKE_TAR_X_FAIL=. PATH="$F:$PATH" bash .aitask-scripts/aitask_zip_old.sh 2>&1) || ZRC=$?
assert_eq "W4: non-zero exit" "1" "$ZRC"
assert_contains "W4: names the reason" "not_reproducible" "$ZOUT"
assert_eq "W4: bundle byte-identical" "$bsha" "$(z_sha "$A/_b0/old0.tar.zst")"
assert_eq "W4: no backup" "" "$(find "$A/_b0" -maxdepth 1 -name '*bak*')"
assert_eq "W4: no temp" "" "$(z_tmps "$A")"
assert_file_exists "W4: loose kept" "$A/t12_new.md"
assert_eq "W4: HEAD unchanged" "$head0" "$(z_head "$T")"
assert_eq "W4: worktree clean" "" "$(git -C "$T" status --porcelain -- aitasks/archived)"
if [[ "$(id -u)" != 0 ]]; then
    # git reports an unreadable file as modified, so the committing run's
    # preflight would refuse first; --no-commit reaches the bundle read.
    chmod 000 "$A/_b0/old0.tar.zst"
    z_run "$T" --no-commit
    chmod 644 "$A/_b0/old0.tar.zst" 2>/dev/null || true
    assert_contains "W4b: an unreadable bundle is io, not corruption" "(io)" "$ZOUT"
    assert_eq "W4b: bundle byte-identical" "$bsha" "$(z_sha "$A/_b0/old0.tar.zst")"
fi
rm -rf "$T"

# --- W5: commit failures and the printed recovery ---
for mode in add_bundle commit; do
    echo "--- W5: commit failure ($mode) ---"
    T="$(setup_test_env)"; A="$T/aitasks/archived"; F=$(z_fakes "$T")
    create_archived_file "$A/t12_new.md"; z_commit "$T"; head0=$(z_head "$T")
    ZRC=0; ZOUT=$(cd "$T" && FAKE_GIT_FAIL=$mode PATH="$F:$PATH" bash .aitask-scripts/aitask_zip_old.sh 2>&1) || ZRC=$?
    assert_eq "W5 $mode: non-zero exit" "1" "$ZRC"
    assert_contains "W5 $mode: review guidance printed" "$GUIDANCE" "$ZOUT"
    assert_not_contains "W5 $mode: no ready-made commit command" "aitask_task_commit.sh" "$ZOUT"
    assert_eq "W5 $mode: lists the bundle and the removed loose file" \
        "$(printf 'aitasks/archived/_b0/old0.tar.zst\naitasks/archived/t12_new.md')" "$(z_listed "$ZOUT")"
    assert_eq "W5 $mode: HEAD unchanged" "$head0" "$(z_head "$T")"
    assert_exit_zero "W5 $mode: nothing staged" git -C "$T" diff --cached --quiet
    assert_exit_zero "W5 $mode: the loose deletion is unstaged (still in the index)" git -C "$T" ls-files --error-unmatch aitasks/archived/t12_new.md
    assert_eq "W5 $mode: bundle on disk" "t12_new.md " "$(z_list "$A/_b0/old0.tar.zst")"
    rout=$(z_commit_listed "$T" "$ZOUT")
    assert_contains "W5 $mode: committing the listed files works" "COMMITTED" "$rout"
    assert_not_contains "W5 $mode: and skips nothing" "SKIPPED" "$rout"
    assert_eq "W5 $mode: HEAD holds the bundle blob" "$(git -C "$T" hash-object "$A/_b0/old0.tar.zst")" "$(git -C "$T" rev-parse HEAD:aitasks/archived/_b0/old0.tar.zst)"
    assert_exit_nonzero "W5 $mode: HEAD no longer holds the loose file" git -C "$T" cat-file -e HEAD:aitasks/archived/t12_new.md
    assert_eq "W5 $mode: clean afterwards" "" "$(git -C "$T" status --porcelain -- aitasks/archived)"
    rm -rf "$T"
done

# --- W6: a failed run's leftovers are not committed by the next run ---
echo "--- W6: Two runs ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"; F=$(z_fakes "$T")
create_archived_file "$A/t12_new.md"; create_task_file "$T/aitasks/t300_active.md" "[13]"
create_archived_file "$A/t13_kept.md"; z_commit "$T"
echo "modified" >> "$A/t13_kept.md"
ZRC=0; (cd "$T" && FAKE_GIT_FAIL=add_bundle PATH="$F:$PATH" bash .aitask-scripts/aitask_zip_old.sh >/dev/null 2>&1) || ZRC=$?
assert_eq "W6: run 1 fails" "1" "$ZRC"
create_archived_file "$A/t150_other.md"
z_run "$T"
assert_eq "W6: run 2 succeeds" "0" "$ZRC"
assert_exit_zero "W6: HEAD has old1" git -C "$T" cat-file -e HEAD:aitasks/archived/_b0/old1.tar.zst
assert_exit_nonzero "W6: HEAD lacks t150_other" git -C "$T" cat-file -e HEAD:aitasks/archived/t150_other.md
assert_exit_zero "W6: HEAD still has t12_new (run 1's deletion not committed)" git -C "$T" cat-file -e HEAD:aitasks/archived/t12_new.md
assert_exit_nonzero "W6: HEAD lacks old0 (run 1's bundle not committed)" git -C "$T" cat-file -e HEAD:aitasks/archived/_b0/old0.tar.zst
assert_not_contains "W6: HEAD keeps the skipped file's committed bytes" "modified" "$(git -C "$T" show HEAD:aitasks/archived/t13_kept.md)"
assert_contains "W6: worktree keeps the modification" "modified" "$(cat "$A/t13_kept.md")"
assert_exit_zero "W6: nothing staged" git -C "$T" diff --cached --quiet
rm -rf "$T"

# --- W7: unpack, then archive the same bundle ---
echo "--- W7: Pending-changes preflight ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst "$A/_b0/old0.tar.zst" "t12_a.md=a" "t13_b.md=b"; z_commit "$T"
(cd "$T" && bash .aitask-scripts/aitask_zip_old.sh unpack 12 >/dev/null 2>&1)
create_task_file "$T/aitasks/t300_active.md" "[12]"; (cd "$T" && git add aitasks/t300_active.md && git commit -q -m dep)
create_archived_file "$A/t14_c.md"
map=$(archive_state_map "$A"); head0=$(z_head "$T")
z_run "$T"
assert_eq "W7: refuses" "1" "$ZRC"
assert_contains "W7: names the dirty bundle" "aitasks/archived/_b0/old0.tar.zst" "$ZOUT"
assert_contains "W7: says why" "uncommitted changes" "$ZOUT"
assert_eq "W7: nothing changed" "$map" "$(archive_state_map "$A")"
assert_eq "W7: HEAD unchanged" "$head0" "$(z_head "$T")"
cp "$PROJECT_DIR/.aitask-scripts/aitask_task_commit.sh" "$T/.aitask-scripts/" 2>/dev/null || true
(cd "$T" && ./.aitask-scripts/aitask_task_commit.sh -m "unpack 12" aitasks/archived/_b0/old0.tar.zst aitasks/archived/t12_a.md >/dev/null 2>&1)
z_run "$T"
assert_eq "W7: rerun after committing succeeds" "0" "$ZRC"
assert_eq "W7: HEAD record set: 12 loose, 13 and 14 bundled, each once" \
    "$(printf 't12:loose\nt13:aitasks/archived/_b0/old0.tar.zst\nt14:aitasks/archived/_b0/old0.tar.zst\n' | LC_ALL=C sort)" "$(z_head_records "$T")"
rm -rf "$T"

# --- W8: a run that fails after publishing ---
echo "--- W8: Failure after a partial publication ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"; F=$(z_fakes "$T")
z_zst "$A/_b0/old1.tar.zst" "t152_x.md=x"; create_archived_file "$A/t12_x.md"; create_archived_file "$A/t150_y.md"; z_commit "$T"
o1=$(z_sha "$A/_b0/old1.tar.zst"); head0=$(z_head "$T")
ZRC=0; ZOUT=$(cd "$T" && FAKE_TAR_X_FAIL='t152_' PATH="$F:$PATH" bash .aitask-scripts/aitask_zip_old.sh 2>&1) || ZRC=$?
assert_eq "W8: non-zero exit" "1" "$ZRC"
assert_eq "W8: old0 published" "t12_x.md " "$(z_list "$A/_b0/old0.tar.zst")"
assert_file_not_exists "W8: its loose source removed" "$A/t12_x.md"
assert_eq "W8: old1 byte-identical" "$o1" "$(z_sha "$A/_b0/old1.tar.zst")"
assert_file_exists "W8: old1's loose source kept" "$A/t150_y.md"
assert_eq "W8: HEAD unchanged" "$head0" "$(z_head "$T")"
assert_contains "W8: lists the published bundle" "  aitasks/archived/_b0/old0.tar.zst" "$ZOUT"
assert_contains "W8: lists the removed loose file" "  aitasks/archived/t12_x.md" "$ZOUT"
assert_contains "W8: review guidance printed" "$GUIDANCE" "$ZOUT"
assert_not_contains "W8: no ready-made commit command" "aitask_task_commit.sh" "$ZOUT"
z_commit_listed "$T" "$ZOUT" >/dev/null
assert_eq "W8: committing the listed files records exactly those two" \
    "$(printf 'A\taitasks/archived/_b0/old0.tar.zst\nD\taitasks/archived/t12_x.md\n')" "$(git -C "$T" diff --name-status HEAD~1 HEAD)"
rm -rf "$T"

echo "--- W16g: A related change after the failure is left to the review ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"; F=$(z_fakes "$T")
z_zst "$A/_b0/old1.tar.zst" "t152_x.md=x"; create_archived_file "$A/t150_y.md"; z_commit "$T"
# Archived but never committed: no commit of the run's list names them.
create_archived_file "$A/t10_a.md"; create_archived_file "$A/t50_b.md"
head0=$(z_head "$T")
ZRC=0; ZOUT=$(cd "$T" && FAKE_TAR_X_FAIL='t152_' PATH="$F:$PATH" bash .aitask-scripts/aitask_zip_old.sh 2>&1) || ZRC=$?
assert_eq "W16g: the run fails" "1" "$ZRC"
assert_eq "W16g: old0 holds t10 and t50" "t10_a.md t50_b.md " "$(z_list "$A/_b0/old0.tar.zst")"
assert_contains "W16g: review guidance printed" "$GUIDANCE" "$ZOUT"
assert_not_contains "W16g: no ready-made commit command" "aitask_task_commit.sh" "$ZOUT"
z_run "$T" unpack 10
assert_contains "W16g: the later unpack restores t10" "UNPACKED_TASK:" "$ZOUT"
# What the guidance points at shows the change the run's own list cannot.
assert_contains "W16g: the reviewed status shows the restored record" "?? aitasks/archived/t10_a.md" \
    "$(git -C "$T" status --porcelain --untracked-files=all -- aitasks/archived)"
assert_eq "W16g: HEAD unchanged" "$head0" "$(z_head "$T")"
rm -rf "$T"

# --- W9: partial --no-commit run over a bundle an earlier unpack changed ---
echo "--- W9: No commit command over pending inputs ---"
w9() {  # w9 <with_unpack: 0|1>
    T="$(setup_test_env)"; A="$T/aitasks/archived"; F=$(z_fakes "$T")
    z_zst "$A/_b0/old0.tar.zst" "t12_a.md=a" "t13_b.md=b"; z_zst "$A/_b0/old1.tar.zst" "t152_x.md=x"
    create_task_file "$T/aitasks/t300_active.md" "[12]"; z_commit "$T"
    if [[ "$1" == 1 ]]; then (cd "$T" && bash .aitask-scripts/aitask_zip_old.sh unpack 12 >/dev/null 2>&1); fi
    create_archived_file "$A/t14_c.md"; create_archived_file "$A/t150_d.md"
    ZRC=0; ZOUT=$(cd "$T" && FAKE_TAR_X_FAIL='t152_' PATH="$F:$PATH" bash .aitask-scripts/aitask_zip_old.sh --no-commit 2>&1) || ZRC=$?
}
w9 1
assert_eq "W9: non-zero exit" "1" "$ZRC"
assert_eq "W9: old0 published" "t13_b.md t14_c.md " "$(z_list "$A/_b0/old0.tar.zst")"
assert_contains "W9: explains the pending changes" "already had uncommitted changes" "$ZOUT"
assert_contains "W9: shows the old0 status line" "aitasks/archived/_b0/old0.tar.zst" "$ZOUT"
assert_not_contains "W9: no commit command" "aitask_task_commit.sh" "$ZOUT"
# The guard's proof: the manifest-only commit the unsafe version would print loses id 12.
cp "$PROJECT_DIR/.aitask-scripts/aitask_task_commit.sh" "$T/.aitask-scripts/" 2>/dev/null || true
(cd "$T" && ./.aitask-scripts/aitask_task_commit.sh -m x aitasks/archived/_b0/old0.tar.zst aitasks/archived/t14_c.md >/dev/null 2>&1) || true
assert_eq "W9: that commit would drop id 12 from HEAD" "" "$(z_head_records "$T" | grep '^t12:' || true)"
rm -rf "$T"
w9 0
assert_contains "W9 control: clean inputs get the review guidance" "$GUIDANCE" "$ZOUT"
assert_not_contains "W9 control: without the pending list" "already had uncommitted changes" "$ZOUT"
z_commit_listed "$T" "$ZOUT" >/dev/null
assert_eq "W9 control: ids 12, 13, 14 each once in HEAD" \
    "$(printf 't12:aitasks/archived/_b0/old0.tar.zst\nt13:aitasks/archived/_b0/old0.tar.zst\nt14:aitasks/archived/_b0/old0.tar.zst\n')" \
    "$(z_head_records "$T" | grep -E '^t1[234]:')"
rm -rf "$T"

# --- W10: verification mismatch after a real commit ---
echo "--- W10: HEAD check after the commit ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
create_archived_file "$A/t12_new.md"; z_commit "$T"; head0=$(z_head "$T")
printf '#!/usr/bin/env bash\n[[ "$1" == after_commit ]] && printf x >> "%s"\nexit 0\n' "$A/_b0/old0.tar.zst" > "$T/hook.sh"; chmod +x "$T/hook.sh"
ZRC=0; ZOUT=$(cd "$T" && AIT_ARCHIVE_WRITER_HOOK="$T/hook.sh" bash .aitask-scripts/aitask_zip_old.sh 2>&1) || ZRC=$?
newhead=$(z_head "$T")
assert_eq "W10: non-zero exit" "1" "$ZRC"
assert_eq "W10: a new commit exists" "true" "$([[ "$newhead" != "$head0" ]] && echo true || echo false)"
assert_contains "W10: names the commit" "commit $newhead was made" "$ZOUT"
assert_not_contains "W10: no commit command" "aitask_task_commit.sh" "$ZOUT"
assert_not_contains "W10: no 'uncommitted'" "uncommitted" "$ZOUT"
assert_not_contains "W10: no 'Nothing was changed.'" "Nothing was changed." "$ZOUT"
assert_exit_zero "W10: the commit holds the bundle" git -C "$T" cat-file -e HEAD:aitasks/archived/_b0/old0.tar.zst
assert_exit_nonzero "W10: the commit dropped the loose file" git -C "$T" cat-file -e HEAD:aitasks/archived/t12_new.md
rm -rf "$T"

# --- W11: destinations that are directories ---
echo "--- W11: Directory at a destination ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst "$A/_b0/old0.tar.zst" "t50_x.md/nested.md=n"; create_archived_file "$A/t50_x.md"; z_commit "$T"
bsha=$(z_sha "$A/_b0/old0.tar.zst"); lsha=$(z_sha "$A/t50_x.md"); head0=$(z_head "$T")
z_run "$T"
assert_eq "W11a: stage collision fails" "1" "$ZRC"
assert_eq "W11a: loose source byte-identical" "$lsha" "$(z_sha "$A/t50_x.md")"
assert_eq "W11a: bundle byte-identical" "$bsha" "$(z_sha "$A/_b0/old0.tar.zst")"
assert_eq "W11a: no commit" "$head0" "$(z_head "$T")"
rm -rf "$T"
T="$(setup_test_env)"; A="$T/aitasks/archived"
mkdir -p "$A/_b0/old0.tar.zst"; create_archived_file "$A/t12_new.md"; z_commit "$T"; head0=$(z_head "$T")
z_run "$T"
assert_eq "W11b: target collision fails" "1" "$ZRC"
assert_file_exists "W11b: loose source kept" "$A/t12_new.md"
assert_eq "W11b: the directory stays empty" "" "$(ls -A "$A/_b0/old0.tar.zst")"
assert_eq "W11b: no temp" "" "$(z_tmps "$A")"
assert_eq "W11b: no commit" "$head0" "$(z_head "$T")"
rm -rf "$T"

# --- W12: misplaced loose child, archive then unpack ---
echo "--- W12: Misplaced loose child stays loose ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
create_archived_file "$A/t50_parent.md"; create_archived_file "$A/t50_1_child.md"; z_commit "$T"
csha=$(z_sha "$A/t50_1_child.md")
z_run "$T"
assert_eq "W12: exit 0" "0" "$ZRC"
assert_eq "W12: bundle holds the parent only" "t50_parent.md " "$(z_list "$A/_b0/old0.tar.zst")"
assert_eq "W12: stray child stays loose" "$csha" "$(z_sha "$A/t50_1_child.md")"
assert_contains "W12: warning names the canonical dir" "t50/t50_1_child.md" "$ZOUT"
z_run "$T" unpack 50
assert_eq "W12: unpack exits 0" "0" "$ZRC"
assert_contains "W12: parent restored" "UNPACKED_TASK:aitasks/archived/t50_parent.md" "$ZOUT"
assert_not_contains "W12: no conflict" "UNPACK_CONFLICT" "$ZOUT"
assert_eq "W12: stray child untouched" "$csha" "$(z_sha "$A/t50_1_child.md")"
rm -rf "$T"

# --- W13: duplicate ids in the loose batch ---
echo "--- W13: Duplicate loose ids stay loose ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
create_archived_file "$A/t50_a.md"; create_archived_file "$A/t50_b.md"; create_archived_file "$A/t51_c.md"
create_archived_file "$A/t60/t60_1_a.md"; create_archived_file "$A/t60/t60_1_b.md"; z_commit "$T"
z_run "$T"
assert_eq "W13: exit 0" "0" "$ZRC"
assert_eq "W13: bundle holds the unique id only" "t51_c.md " "$(z_list "$A/_b0/old0.tar.zst")"
for f in t50_a.md t50_b.md t60/t60_1_a.md t60/t60_1_b.md; do assert_file_exists "W13: $f stays loose" "$A/$f"; done
assert_contains "W13: warning names the id" "record t50 has 2 loose files" "$ZOUT"
assert_contains "W13: child variant warned" "record t60_1 has 2 loose files" "$ZOUT"
z_run "$T" unpack 50
assert_contains "W13: id 50 was never bundled" "NOT_IN_ARCHIVE" "$ZOUT"
rm -rf "$T"

# --- W14: renamed loose record over an existing bundle ---
echo "--- W14: Renamed loose record stays loose ---"
for variant in gz zst; do
    T="$(setup_test_env)"; A="$T/aitasks/archived"
    if [[ $variant == gz ]]; then z_gz "$A/_b0/old0.tar.gz" "t10_old.md=stale"; else z_zst "$A/_b0/old0.tar.zst" "t10_old.md=stale"; fi
    echo auth > "$A/t10_new.md"; create_archived_file "$A/t12_x.md"; z_commit "$T"
    w10=$(archive_lookup_winner "$A" t 10)
    z_run "$T"
    assert_eq "W14 $variant: exit 0" "0" "$ZRC"
    assert_eq "W14 $variant: winner unchanged" "$w10" "$(archive_lookup_winner "$A" t 10)"
    assert_eq "W14 $variant: renamed loose file kept" "auth" "$(cat "$A/t10_new.md")"
    assert_eq "W14 $variant: bundle holds the stale name and t12 only" "t10_old.md t12_x.md " "$(z_list "$A/_b0/old0.tar.zst")"
    assert_file_not_exists "W14 $variant: twin removed (accounted)" "$A/_b0/old0.tar.gz"
    assert_file_not_exists "W14 $variant: t12 archived" "$A/t12_x.md"
    assert_contains "W14 $variant: warning names both files" "t10_old.md" "$ZOUT"
    rm -rf "$T"
done
T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst "$A/_b0/old0.tar.zst" "t10_new.md=auth"; z_gz "$A/_b0/old0.tar.gz" "t10_old.md=stale"
create_archived_file "$A/t12_x.md"; z_commit "$T"
z_run "$T"
assert_eq "W14c: renamed twin record not merged" "t10_new.md t12_x.md " "$(z_list "$A/_b0/old0.tar.zst")"
assert_file_exists "W14c: twin kept" "$A/_b0/old0.tar.gz"
rm -rf "$T"

# --- W15: gz-only bundle ---
echo "--- W15: gz-only bundle ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
z_gz "$A/_b0/old0.tar.gz" "t11_gzonly.md=gz"; create_archived_file "$A/t12_new.md"; z_commit "$T"
z_run "$T"
assert_eq "W15: both records in the new .tar.zst" "t11_gzonly.md t12_new.md " "$(z_list "$A/_b0/old0.tar.zst")"
assert_eq "W15: gz record byte-identical" "gz" "$(z_member "$A/_b0/old0.tar.zst" t11_gzonly.md)"
assert_file_not_exists "W15: twin removed" "$A/_b0/old0.tar.gz"
assert_file_not_exists "W15: loose removed" "$A/t12_new.md"
rm -rf "$T"
T="$(setup_test_env)"; A="$T/aitasks/archived"; F=$(z_fakes "$T")
z_gz "$A/_b0/old0.tar.gz" "t11_gzonly.md=gz"; create_archived_file "$A/t12_new.md"; z_commit "$T"; gsha=$(z_sha "$A/_b0/old0.tar.gz")
ZRC=0; (cd "$T" && FAKE_ZSTD_PACK_FAIL=1 PATH="$F:$PATH" bash .aitask-scripts/aitask_zip_old.sh >/dev/null 2>&1) || ZRC=$?
assert_eq "W15b: publish failure keeps the twin" "$gsha" "$(z_sha "$A/_b0/old0.tar.gz")"
assert_file_not_exists "W15b: no .tar.zst" "$A/_b0/old0.tar.zst"
assert_file_exists "W15b: loose kept" "$A/t12_new.md"
rm -rf "$T"

# --- U: unpack ---
echo "--- U: unpack writer ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst "$A/old.tar.zst" "t60_x.md=60"; z_gz "$A/old.tar.gz" "t50_x.md=50" "t61_x.md=61"; z_commit "$T"
z_run "$T" unpack 50
assert_contains "Ua: restored from old.tar.gz" "UNPACKED_TASK:aitasks/archived/t50_x.md" "$ZOUT"
assert_eq "Ua: old.tar.zst keeps 60 and gains 61" "t60_x.md t61_x.md " "$(z_list "$A/old.tar.zst")"
assert_file_not_exists "Ua: old.tar.gz gone" "$A/old.tar.gz"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst "$A/_b0/old0.tar.zst" "t10_a.md=ten"; z_gz "$A/_b0/old0.tar.gz" "t50_x.md=fifty"; z_commit "$T"
before=$(cd "$A" && find . -name '*.md' -not -path './_b*' | sort)
z_run "$T" unpack 50
after=$(cd "$A" && find . -name '*.md' -not -path './_b*' | sort)
assert_eq "Ub: found in the numbered twin" "UNPACKED_TASK:aitasks/archived/t50_x.md" "$(printf '%s\n' "$ZOUT" | grep '^UNPACKED_')"
assert_eq "Ub: exactly t50 restored" "$(printf '%s\n./t50_x.md' "$before" | sed '/^$/d' | sort)" "$after"
assert_eq "Ub: t10 stays bundled, byte-identical" "ten" "$(z_member "$A/_b0/old0.tar.zst" t10_a.md)"
assert_file_not_exists "Ub: twin gone" "$A/_b0/old0.tar.gz"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst "$A/_b0/old0.tar.zst" "t50_x.md=p" "t50_1_child.md=c"; z_commit "$T"; map=$(archive_state_map "$A")
z_run "$T" unpack 50
assert_eq "Us1: exit 1" "1" "$ZRC"
assert_contains "Us1: stray child conflict" "UNPACK_CONFLICT:t50_1|stray_child|" "$ZOUT"
assert_contains "Us1: names the canonical dir" "canonical=aitasks/archived/t50/" "$ZOUT"
assert_eq "Us1: nothing changed (no restore of t50 either)" "$map" "$(archive_state_map "$A")"
mkdir -p "$A/t50"; echo mine > "$A/t50/t50_1_a.md"; map=$(archive_state_map "$A")
z_run "$T" unpack 50
assert_contains "Us2: same conflict with a canonical loose child" "UNPACK_CONFLICT:t50_1|stray_child|aitasks/archived/t50/t50_1_a.md" "$ZOUT"
assert_eq "Us2: nothing changed" "$map" "$(archive_state_map "$A")"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst "$A/_b0/old0.tar.zst" "t50_x.md=p" "t50/t50_1_a.md=c"; z_commit "$T"
z_run "$T" unpack 50
assert_eq "Us3: exit 0" "0" "$ZRC"
r1=$(cd "$T" && bash -c 'export SCRIPT_DIR="$PWD/.aitask-scripts"; source .aitask-scripts/lib/terminal_compat.sh; source .aitask-scripts/lib/task_utils.sh; resolve_task_file 50_1' 2>/dev/null || true)
assert_contains "Us3: the child resolves loose" "aitasks/archived/t50/t50_1_a.md" "$r1"
r2=$(cd "$T" && bash -c 'export SCRIPT_DIR="$PWD/.aitask-scripts"; source .aitask-scripts/lib/terminal_compat.sh; source .aitask-scripts/lib/task_utils.sh; resolve_task_file 50' 2>/dev/null || true)
assert_contains "Us3: the parent resolves loose" "aitasks/archived/t50_x.md" "$r2"
s1=$(z_sha "$A/t50_x.md"); s2=$(z_sha "$A/t50/t50_1_a.md")
z_run "$T" unpack 50
assert_eq "Us3: rerun exit 0" "0" "$ZRC"
assert_contains "Us3: rerun NOT_IN_ARCHIVE" "NOT_IN_ARCHIVE" "$ZOUT"
assert_eq "Us3: loose bytes unchanged" "$s1 $s2" "$(z_sha "$A/t50_x.md") $(z_sha "$A/t50/t50_1_a.md")"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst "$A/_b0/old0.tar.zst" "t50_x.md=p" "t50/t50_1_a.md=archived"; mkdir -p "$A/t50"; echo edited > "$A/t50/t50_1_a.md"; z_commit "$T"
z_run "$T" unpack 50
assert_contains "Us4: LOOSE_KEPT for the loose child" "LOOSE_KEPT:aitasks/archived/t50/t50_1_a.md" "$ZOUT"
assert_eq "Us4: edited bytes kept" "edited" "$(cat "$A/t50/t50_1_a.md")"
assert_file_exists "Us4: parent restored" "$A/t50_x.md"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst "$A/_b0/old0.tar.zst" "t50_x.md=p"; z_commit "$T"; mkdir -p "$A/t50_x.md"; bsha=$(z_sha "$A/_b0/old0.tar.zst")
z_run "$T" unpack 50
assert_eq "Us5: exit 1" "1" "$ZRC"
assert_contains "Us5: nonregular conflict" "UNPACK_CONFLICT:t50|nonregular|" "$ZOUT"
assert_eq "Us5: bundle byte-identical" "$bsha" "$(z_sha "$A/_b0/old0.tar.zst")"
assert_eq "Us5: directory still empty" "" "$(ls -A "$A/t50_x.md")"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst "$A/_b0/old0.tar.zst" "t11_c.md=c" "t50_x.md=x"; echo a > "$A/t11_a.md"; echo b > "$A/t11_b.md"; z_commit "$T"
z_run "$T" unpack 50
assert_eq "Ub2: exit 0" "0" "$ZRC"
assert_not_contains "Ub2: no conflict from a neighbour" "UNPACK_CONFLICT" "$ZOUT"
assert_eq "Ub2: neighbour loose files untouched" "a b" "$(cat "$A/t11_a.md") $(cat "$A/t11_b.md")"
assert_eq "Ub2: neighbour stays bundled" "t11_c.md " "$(z_list "$A/_b0/old0.tar.zst")"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst "$A/_b0/old0.tar.zst" "t50_x.md=zst"; z_gz "$A/_b0/old0.tar.gz" "t50_x.md=gz"; z_commit "$T"
z_run "$T" unpack 50
assert_eq "Uc: zst copy restored" "zst" "$(cat "$A/t50_x.md")"
assert_file_not_exists "Uc: emptied zst removed" "$A/_b0/old0.tar.zst"
assert_file_not_exists "Uc: twin removed" "$A/_b0/old0.tar.gz"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst "$A/_b0/old0.tar.zst" "t50_x.md=x"; head -c 30 "$A/_b0/old0.tar.zst" > "$A/_b0/t"; mv "$A/_b0/t" "$A/_b0/old0.tar.zst"
z_gz "$A/_b0/old0.tar.gz" "t51_x.md=y"; z_commit "$T"; map=$(archive_state_map "$A")
z_run "$T" unpack 50
assert_eq "Ud: corrupt member archive dies" "1" "$ZRC"
assert_eq "Ud: nothing changed" "$map" "$(archive_state_map "$A")"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"; F=$(z_fakes "$T")
z_zst "$A/_b0/old0.tar.zst" "t50_x.md=x" "t51_y.md=y"; z_commit "$T"; bsha=$(z_sha "$A/_b0/old0.tar.zst")
ZRC=0; (cd "$T" && FAKE_ZSTD_PACK_FAIL=1 PATH="$F:$PATH" bash .aitask-scripts/aitask_zip_old.sh unpack 50 >/dev/null 2>&1) || ZRC=$?
assert_eq "Ue: publish failure dies" "1" "$ZRC"
assert_eq "Ue: bundle byte-identical" "$bsha" "$(z_sha "$A/_b0/old0.tar.zst")"
assert_eq "Ue: no temp" "" "$(z_tmps "$A")"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
mkdir -p "$A/_b0"; printf 'garbage' > "$A/_b0/old0.tar.zst"; z_gz "$A/old.tar.gz" "t50_x.md=stale"; z_commit "$T"; map=$(archive_state_map "$A")
z_run "$T" unpack 50
assert_eq "Ug: unreadable higher location dies" "1" "$ZRC"
assert_contains "Ug: names it" "old0.tar.zst" "$ZOUT"
assert_eq "Ug: nothing changed" "$map" "$(archive_state_map "$A")"
assert_not_contains "Ug: nothing restored" "UNPACKED_" "$ZOUT"
z_zst "$A/_b0/old0.tar.zst" "t10_a.md=a"
z_run "$T" unpack 50
assert_contains "Ug control: a readable non-match falls through" "UNPACKED_TASK:aitasks/archived/t50_x.md" "$ZOUT"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst "$A/_b0/old0.tar.zst" "t10_new.md=n"; z_gz "$A/_b0/old0.tar.gz" "t10_old.md=o" "t50_x.md=v1"; z_commit "$T"
z_run "$T" unpack 50
assert_eq "Uh: first restore" "v1" "$(cat "$A/t50_x.md")"
assert_file_exists "Uh: twin kept (AMBIG neighbour)" "$A/_b0/old0.tar.gz"
echo edited > "$A/t50_x.md"; gsha=$(z_sha "$A/_b0/old0.tar.gz")
z_run "$T" unpack 50
assert_eq "Uh: second unpack keeps the edit" "edited" "$(cat "$A/t50_x.md")"
assert_eq "Uh: one loose record for 50" "1" "$(find "$A" -maxdepth 1 -name 't50_*' | wc -l | tr -d ' ')"
assert_contains "Uh: LOOSE_KEPT" "LOOSE_KEPT:aitasks/archived/t50_x.md" "$ZOUT"
assert_eq "Uh: twin byte-identical" "$gsha" "$(z_sha "$A/_b0/old0.tar.gz")"
assert_eq "Uh: zst holds t10_new, not t50" "t10_new.md " "$(z_list "$A/_b0/old0.tar.zst")"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst "$A/_b0/old0.tar.zst" "t10_a.md=a"; z_gz "$A/_b0/old0.tar.gz" "t50_x.md=v1" "t60_y.md=y"; z_commit "$T"
printf '#!/usr/bin/env bash\n[[ "$1" == after_publish ]] && exit 1\nexit 0\n' > "$T/hook.sh"; chmod +x "$T/hook.sh"
ZRC=0; (cd "$T" && AIT_ARCHIVE_WRITER_HOOK="$T/hook.sh" bash .aitask-scripts/aitask_zip_old.sh unpack 50 >/dev/null 2>&1) || ZRC=$?
assert_eq "Ui: interrupted after publish exits 99" "99" "$ZRC"
assert_file_exists "Ui: restored before the interruption" "$A/t50_x.md"
assert_file_exists "Ui: twin still present" "$A/_b0/old0.tar.gz"
echo edited > "$A/t50_x.md"
z_run "$T" unpack 50
assert_eq "Ui: rerun exit 0 (dead lock reclaimed)" "0" "$ZRC"
assert_eq "Ui: edit kept" "edited" "$(cat "$A/t50_x.md")"
assert_eq "Ui: zst holds t10 and t60" "t10_a.md t60_y.md " "$(z_list "$A/_b0/old0.tar.zst")"
assert_file_not_exists "Ui: twin removed" "$A/_b0/old0.tar.gz"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst "$A/_b0/old0.tar.zst" "t50_old.md=o" "t10_a.md=a"; z_gz "$A/_b0/old0.tar.gz" "t60_y.md=y"; echo n > "$A/t50_new.md"; z_commit "$T"; map=$(archive_state_map "$A")
z_run "$T" unpack 50
assert_eq "Uj: renamed loose: exit 1" "1" "$ZRC"
assert_contains "Uj: renamed conflict" "UNPACK_CONFLICT:t50|renamed|aitasks/archived/t50_new.md" "$ZOUT"
assert_eq "Uj: location untouched (t60 not merged either)" "$map" "$(archive_state_map "$A")"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst "$A/_b0/old0.tar.zst" "t50_c.md=c"; echo a > "$A/t50_a.md"; echo b > "$A/t50_b.md"; z_commit "$T"; map=$(archive_state_map "$A")
z_run "$T" unpack 50
assert_eq "Uk: two loose: exit 1" "1" "$ZRC"
assert_contains "Uk: loose conflict" "UNPACK_CONFLICT:t50|loose|" "$ZOUT"
assert_eq "Uk: nothing changed" "$map" "$(archive_state_map "$A")"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst "$A/_b0/old0.tar.zst" "t50_x.md=zst bytes"; z_gz "$A/_b0/old0.tar.gz" "t50_x.md=gz bytes" "t61_y.md=y"
echo a > "$A/t50_a.md"; echo b > "$A/t50_b.md"; z_commit "$T"; map=$(archive_state_map "$A")
z_run "$T" unpack 50
assert_contains "Ul: conflict names the zst copy" "aitasks/archived/_b0/old0.tar.zst:t50_x.md" "$ZOUT"
assert_contains "Ul: conflict names the gz copy" "aitasks/archived/_b0/old0.tar.gz:t50_x.md" "$ZOUT"
assert_eq "Ul: both archives and loose files unchanged" "$map" "$(archive_state_map "$A")"
assert_file_not_exists "Ul: no t50_x.md written" "$A/t50_x.md"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst "$A/_b0/old0.tar.zst" "t50_new.md=new" "t10_a.md=a"; z_gz "$A/_b0/old0.tar.gz" "t50_old.md=old"; z_commit "$T"
z_run "$T" unpack 50
assert_eq "Uf: only the winner restored" "t50_new.md" "$(cd "$A" && find . -maxdepth 1 -name 't50_*' | sed 's|^\./||')"
assert_file_exists "Uf: twin kept" "$A/_b0/old0.tar.gz"
assert_contains "Uf: warning names both files" "t50_old.md" "$ZOUT"
assert_eq "Uf: zst keeps the pinned winner and t10" "t10_a.md t50_new.md " "$(z_list "$A/_b0/old0.tar.zst")"
map=$(archive_state_map "$A")
z_run "$T" unpack 50
assert_eq "Uf: rerun exit 0" "0" "$ZRC"
assert_contains "Uf: rerun LOOSE_KEPT" "LOOSE_KEPT:aitasks/archived/t50_new.md" "$ZOUT"
assert_not_contains "Uf: rerun no conflict" "UNPACK_CONFLICT" "$ZOUT"
assert_eq "Uf: rerun changes nothing" "$map" "$(archive_state_map "$A")"
assert_eq "Uf: lookup winner is the loose file" "loose|t50_new.md|new" "$(archive_lookup_winner "$A" t 50)"
rm -rf "$T"

T="$(setup_test_env)"; A="$T/aitasks/archived"; P="$T/aiplans/archived"
z_zst "$A/_b0/old0.tar.zst" "t50_x.md=x"; z_zst "$P/_b0/old0.tar.zst" "p50_x.md=x"; echo n > "$P/p50_new.md"; z_commit "$T"
pmap=$(archive_state_map "$P")
z_run "$T" unpack 50
assert_eq "Um: plan conflict exits 1" "1" "$ZRC"
assert_contains "Um: task side restored" "UNPACKED_TASK:aitasks/archived/t50_x.md" "$ZOUT"
assert_contains "Um: plan side conflicted" "UNPACK_CONFLICT:p50|renamed|" "$ZOUT"
assert_eq "Um: plan pair untouched" "$pmap" "$(archive_state_map "$P")"
rm -rf "$T"

# --- W16: a staged deletion of a loose file that was recreated on disk ---
echo "--- W16: Loose file in HEAD but not in the index ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
echo old > "$A/t50_a.md"; z_commit "$T"
(cd "$T" && git rm -q aitasks/archived/t50_a.md) && mkdir -p "$A" && echo new > "$A/t50_a.md"
head16=$(z_head "$T"); map=$(archive_state_map "$A")
z_run "$T"
assert_eq "W16: refused" "1" "$ZRC"
assert_contains "W16: message names the staged deletion" "staged deletion" "$ZOUT"
assert_contains "W16: message names the file" "aitasks/archived/t50_a.md" "$ZOUT"
assert_eq "W16: HEAD unchanged" "$head16" "$(z_head "$T")"
assert_eq "W16: nothing written" "$map" "$(archive_state_map "$A")"
(cd "$T" && git restore --staged -- aitasks/archived/t50_a.md)
z_run "$T"
assert_eq "W16: rerun after unstaging exits 0" "0" "$ZRC"
assert_eq "W16: HEAD holds id 50 once, in the bundle, with the new bytes" \
    "t50:aitasks/archived/_b0/old0.tar.zst" "$(z_head_records "$T")"
assert_eq "W16: committed bundle has the new bytes" "new" \
    "$(git -C "$T" show HEAD:aitasks/archived/_b0/old0.tar.zst | zstd -dc | tar -xOf - ./t50_a.md)"
rm -rf "$T"

# --- W16b/W16c: staged deletions with a quoted name, and a staged rename ---
echo "--- W16b: Staged deletion of a non-ASCII file name ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
echo old > "$A/t50_é.md"; z_commit "$T"
(cd "$T" && git rm -q "aitasks/archived/t50_é.md") && mkdir -p "$A" && echo new > "$A/t50_é.md"
head16=$(z_head "$T"); map=$(archive_state_map "$A")
z_run "$T"
assert_eq "W16b: refused" "1" "$ZRC"
assert_contains "W16b: names the file" "aitasks/archived/t50_é.md" "$ZOUT"
assert_eq "W16b: HEAD unchanged" "$head16" "$(z_head "$T")"
assert_eq "W16b: nothing written" "$map" "$(archive_state_map "$A")"
rm -rf "$T"

echo "--- W16c: Staged rename whose source was recreated ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
echo a > "$A/t51_a.md"; z_commit "$T"
(cd "$T" && git mv aitasks/archived/t51_a.md aitasks/archived/t52_b.md) && echo again > "$A/t51_a.md"
head16=$(z_head "$T"); map=$(archive_state_map "$A")
z_run "$T"
assert_eq "W16c: refused" "1" "$ZRC"
assert_contains "W16c: names the rename source" "aitasks/archived/t51_a.md" "$ZOUT"
assert_eq "W16c: HEAD unchanged" "$head16" "$(z_head "$T")"
assert_eq "W16c: nothing written" "$map" "$(archive_state_map "$A")"
rm -rf "$T"

echo "--- W16d: Another session stages a deletion while the run works ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
echo old > "$A/t50_a.md"; z_commit "$T"
cat > "$T/hook.sh" <<'HOOK'
#!/usr/bin/env bash
[[ "$1" == after_read ]] && git rm -q --cached aitasks/archived/t50_a.md
exit 0
HOOK
chmod +x "$T/hook.sh"
head16=$(z_head "$T")
ZRC=0; ZOUT=$(cd "$T" && AIT_ARCHIVE_WRITER_HOOK="$T/hook.sh" bash .aitask-scripts/aitask_zip_old.sh 2>&1) || ZRC=$?
assert_eq "W16d: refused before committing" "1" "$ZRC"
assert_contains "W16d: says the index changed" "the git index changed during this run" "$ZOUT"
assert_contains "W16d: names the path" "D  aitasks/archived/t50_a.md" "$ZOUT"
assert_not_contains "W16d: offers no commit command" "aitask_task_commit.sh" "$ZOUT"
assert_eq "W16d: HEAD unchanged" "$head16" "$(z_head "$T")"
assert_eq "W16d: HEAD still holds the record loose" "t50:loose" "$(z_head_records "$T")"
assert_eq "W16d: the new bundle is in the working tree" "t50_a.md " "$(z_list "$A/_b0/old0.tar.zst")"
rm -rf "$T"

# --- W16e/W16f/W8b: the index changes after publication ---
# A hook whose actions per phase come from files: <phase>.sh runs once.
z_index_hook() {
    cat > "$1/hook.sh" <<'HOOK'
#!/usr/bin/env bash
f="$AIT_TEST_HOOK_DIR/$1.sh"
if [[ -f "$f" ]]; then bash "$f"; rm -f "$f"; fi
exit 0
HOOK
    chmod +x "$1/hook.sh"
}

echo "--- W16e: Deletion staged after publication, restored before the commit ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"; z_index_hook "$T"
echo old > "$A/t50_a.md"; z_commit "$T"
echo 'git rm -q --cached aitasks/archived/t50_a.md' > "$T/after_publish.sh"
echo 'git reset -q -- aitasks/archived/t50_a.md' > "$T/before_commit.sh"
head16=$(z_head "$T")
ZRC=0; ZOUT=$(cd "$T" && AIT_TEST_HOOK_DIR="$T" AIT_ARCHIVE_WRITER_HOOK="$T/hook.sh" bash .aitask-scripts/aitask_zip_old.sh 2>&1) || ZRC=$?
assert_eq "W16e: refused" "1" "$ZRC"
assert_contains "W16e: says the index changed" "the git index changed during this run" "$ZOUT"
assert_contains "W16e: names the path" "D  aitasks/archived/t50_a.md" "$ZOUT"
assert_not_contains "W16e: offers no commit command" "aitask_task_commit.sh" "$ZOUT"
assert_eq "W16e: HEAD unchanged" "$head16" "$(z_head "$T")"
assert_eq "W16e: HEAD still holds the record loose" "t50:loose" "$(z_head_records "$T")"
rm -rf "$T"

echo "--- W16f: Deletion staged after the classification ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"; z_index_hook "$T"
echo old > "$A/t50_a.md"; z_commit "$T"
echo 'git rm -q --cached aitasks/archived/t50_a.md' > "$T/before_commit.sh"
head16=$(z_head "$T")
ZRC=0; ZOUT=$(cd "$T" && AIT_TEST_HOOK_DIR="$T" AIT_ARCHIVE_WRITER_HOOK="$T/hook.sh" bash .aitask-scripts/aitask_zip_old.sh 2>&1) || ZRC=$?
assert_eq "W16f: the commit fails" "1" "$ZRC"
assert_contains "W16f: says the commit failed" "the bundle commit failed" "$ZOUT"
assert_eq "W16f: HEAD unchanged" "$head16" "$(z_head "$T")"
assert_eq "W16f: HEAD still holds the record loose" "t50:loose" "$(z_head_records "$T")"
assert_not_contains "W16f: no ready-made commit command" "aitask_task_commit.sh" "$ZOUT"
# The commit helper's cleanup resets the path it tried to add, which puts the
# index entry back, so the listed files commit together afterwards.
assert_contains "W16f: lists the removed path" "aitasks/archived/t50_a.md" "$(z_listed "$ZOUT")"
out16=$(z_commit_listed "$T" "$ZOUT")
assert_contains "W16f: committing the listed files works" "COMMITTED" "$out16"
assert_eq "W16f: HEAD then holds the record once, bundled" "t50:aitasks/archived/_b0/old0.tar.zst" "$(z_head_records "$T")"
rm -rf "$T"

echo "--- W8b: Deletion staged after the first publication, a later bundle fails ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"; F=$(z_fakes "$T"); z_index_hook "$T"
z_zst "$A/_b0/old1.tar.zst" "t152_x.md=x"; create_archived_file "$A/t12_x.md"; create_archived_file "$A/t150_y.md"; z_commit "$T"
echo 'git rm -q --cached aitasks/archived/t12_x.md' > "$T/after_publish.sh"
head0=$(z_head "$T")
ZRC=0; ZOUT=$(cd "$T" && AIT_TEST_HOOK_DIR="$T" AIT_ARCHIVE_WRITER_HOOK="$T/hook.sh" FAKE_TAR_X_FAIL='t152_' PATH="$F:$PATH" bash .aitask-scripts/aitask_zip_old.sh 2>&1) || ZRC=$?
assert_eq "W8b: non-zero exit" "1" "$ZRC"
assert_eq "W8b: old0 published" "t12_x.md " "$(z_list "$A/_b0/old0.tar.zst")"
assert_contains "W8b: names the index-deleted path" "D  aitasks/archived/t12_x.md" "$ZOUT"
assert_contains "W8b: says why no command" "deleted in the git index but still in HEAD" "$ZOUT"
assert_not_contains "W8b: offers no bundle-only command" "aitask_task_commit.sh" "$ZOUT"
assert_eq "W8b: HEAD unchanged" "$head0" "$(z_head "$T")"
rm -rf "$T"

# --- W17b: a copy the collector skips still counts ---
echo "--- W17b: Misplaced copy skipped as a dependency still counts ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
mkdir -p "$A/t50"; echo a > "$A/t50/t50_1_a.md"; echo b > "$A/t50_1_b.md"
create_task_file "$T/aitasks/t300_active.md" "[50]"; z_commit "$T"
map=$(archive_state_map "$A")
z_run "$T"
assert_eq "W17b: exit 0" "0" "$ZRC"
assert_contains "W17b: warning names both copies" "record t50_1 has 2 loose files" "$ZOUT"
assert_eq "W17b: nothing bundled, both copies loose" "$map" "$(archive_state_map "$A")"
z_run "$T" unpack 50
assert_not_contains "W17b: unpack reports no conflict" "UNPACK_CONFLICT" "$ZOUT"
rm -rf "$T"

echo "--- W17c: A dangling symlink or a directory is a loose copy too ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
mkdir -p "$A/t50"; echo a > "$A/t50/t50_1_a.md"; ln -s nowhere "$A/t50_1_b.md"
echo y > "$A/t51_y.md"; mkdir -p "$A/t51_x.md"; echo c > "$A/t52_c.md"; z_commit "$T"
z_run "$T"
assert_eq "W17c: exit 0" "0" "$ZRC"
assert_eq "W17c: only the unambiguous record is bundled" "t52_c.md " "$(z_list "$A/_b0/old0.tar.zst")"
assert_eq "W17c: canonical child still loose" "a" "$(cat "$A/t50/t50_1_a.md")"
assert_eq "W17c: t51_y still loose" "y" "$(cat "$A/t51_y.md")"
assert_contains "W17c: warns about t50_1" "record t50_1 has 2 loose files" "$ZOUT"
assert_contains "W17c: warns about t51" "record t51 has 2 loose files" "$ZOUT"
z_run "$T" unpack 50
assert_not_contains "W17c: unpack 50 reports no conflict" "UNPACK_CONFLICT" "$ZOUT"
rm -rf "$T"

# --- W17: a misplaced child copy counts toward its id's loose files ---
echo "--- W17: Canonical and misplaced loose copies of one child id ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
echo p > "$A/t50_p.md"; mkdir -p "$A/t50"; echo a > "$A/t50/t50_1_a.md"; echo b > "$A/t50_1_b.md"; z_commit "$T"
z_run "$T"
assert_eq "W17: exit 0" "0" "$ZRC"
assert_eq "W17: bundle holds only the parent" "t50_p.md " "$(z_list "$A/_b0/old0.tar.zst")"
assert_eq "W17: canonical copy still loose" "a" "$(cat "$A/t50/t50_1_a.md")"
assert_eq "W17: misplaced copy still loose" "b" "$(cat "$A/t50_1_b.md")"
assert_contains "W17: warning names the id and both files" "record t50_1 has 2 loose files" "$ZOUT"
z_run "$T" unpack 50
assert_eq "W17: unpack exits 0" "0" "$ZRC"
assert_not_contains "W17: unpack reports no conflict" "UNPACK_CONFLICT" "$ZOUT"
assert_contains "W17: unpack restores the parent" "UNPACKED_TASK:aitasks/archived/t50_p.md" "$ZOUT"
rm -rf "$T"

# --- W18: the dry run applies the same checks as a run ---
echo "--- W18: Dry-run preview matches the run ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"
echo a > "$A/t50_a.md"; echo b > "$A/t50_b.md"; echo c > "$A/t51_c.md"
z_zst "$A/_b0/old0.tar.zst" "t10_old.md=old"; echo new > "$A/t10_new.md"
mkdir -p "$A/t60"; echo x > "$A/t60_1_x.md"; z_commit "$T"
map=$(archive_state_map "$A")
z_run "$T" --dry-run
assert_eq "W18: dry run exit 0" "0" "$ZRC"
assert_contains "W18: lists t51_c" "    - t51_c.md" "$ZOUT"
assert_not_contains "W18: duplicate id not listed as archived (a)" "    - t50_a.md" "$ZOUT"
assert_not_contains "W18: duplicate id not listed as archived (b)" "    - t50_b.md" "$ZOUT"
assert_contains "W18: duplicate id warned" "record t50 has 2 loose files" "$ZOUT"
assert_contains "W18: renamed task shown as staying loose" "stays loose: t10_new.md (the bundle holds record t10 as 't10_old.md')" "$ZOUT"
assert_not_contains "W18: misplaced child not listed" "    - t60_1_x.md" "$ZOUT"
assert_eq "W18: dry run changes nothing" "$map" "$(archive_state_map "$A")"
z_run "$T" --no-commit
assert_eq "W18: run archives exactly the previewed file" "t10_old.md t51_c.md " "$(z_list "$A/_b0/old0.tar.zst")"
assert_file_exists "W18: renamed task still loose" "$A/t10_new.md"
rm -rf "$T"

# --- W19: a bundle holding one id under two names is not repacked ---
echo "--- W19: Same-archive duplicate id ---"
z_zst_ordered() { local a="$1" d; shift; d=$(_z_stage "$@"); mkdir -p "$(dirname "$a")"
    local -a names=(); local kv; for kv in "$@"; do names+=("./${kv%%=*}"); done
    tar -cf - -C "$d" "${names[@]}" | zstd -q -f -o "$a"; rm -rf "$d"; }
T="$(setup_test_env)"; A="$T/aitasks/archived"
z_zst_ordered "$A/_b0/old0.tar.zst" "t10_z.md=z first" "t10_a.md=a second" "t12_x.md=x"
create_archived_file "$A/t13_new.md"; z_commit "$T"
win19=$(archive_lookup_winner "$A" t 10); map=$(archive_state_map "$A"); head19=$(z_head "$T")
z_run "$T"
assert_eq "W19: run exits 0" "0" "$ZRC"
assert_contains "W19: warning names the id and both names" "record t10 is held under two names in one archive" "$ZOUT"
assert_eq "W19: bundle and loose files unchanged" "$map" "$(archive_state_map "$A")"
assert_eq "W19: lookup winner unchanged" "$win19" "$(archive_lookup_winner "$A" t 10)"
assert_eq "W19: no commit" "$head19" "$(z_head "$T")"
z_run "$T" --dry-run
assert_contains "W19: preview says not rewritten" "not rewritten: the bundle holds record t10 (t10_a.md, t10_z.md) under two names" "$ZOUT"
assert_contains "W19: preview keeps the loose file" "stays loose: t13_new.md" "$ZOUT"
z_run "$T" unpack 12
assert_eq "W19: unpack of a neighbour refused" "1" "$ZRC"
assert_eq "W19: unpack changed nothing" "$map" "$(archive_state_map "$A")"
z_run "$T" unpack 10
assert_contains "W19: unpack of the id itself is an archive conflict" "UNPACK_CONFLICT:t10|archive|" "$ZOUT"
assert_eq "W19: conflict changed nothing" "$map" "$(archive_state_map "$A")"
rm -rf "$T"

# --- W20: the listed paths stay whole ---
echo "--- W20: Listed paths with a space ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"; FB=$(z_fakes "$T")
echo s > "$A/t12_with space.md"; z_commit "$T"
ZRC=0; ZOUT=$(cd "$T" && FAKE_GIT_FAIL=commit PATH="$FB:$PATH" bash .aitask-scripts/aitask_zip_old.sh 2>&1) || ZRC=$?
assert_eq "W20: commit failure exits non-zero" "1" "$ZRC"
assert_contains "W20: the path is listed whole" "aitasks/archived/t12_with space.md" "$(z_listed "$ZOUT")"
out20=$(z_commit_listed "$T" "$ZOUT")
assert_contains "W20: committing the listed files works" "COMMITTED" "$out20"
assert_eq "W20: HEAD holds the record once, bundled" "t12:aitasks/archived/_b0/old0.tar.zst" "$(z_head_records "$T")"
rm -rf "$T"

# --- W21: task data outside git ---
echo "--- W21: No git repository ---"
T="$(setup_test_env)"; A="$T/aitasks/archived"; rm -rf "$T/.git"
create_archived_file "$A/t12_new.md"
map=$(archive_state_map "$A")
z_run "$T"
assert_eq "W21: a committing run is refused" "1" "$ZRC"
assert_contains "W21: refusal says to use --no-commit" "rerun with --no-commit" "$ZOUT"
assert_eq "W21: refusal changed nothing" "$map" "$(archive_state_map "$A")"
z_run "$T" --no-commit
assert_eq "W21: --no-commit run exits 0" "0" "$ZRC"
assert_eq "W21: bundle written" "t12_new.md " "$(z_list "$A/_b0/old0.tar.zst")"
assert_file_not_exists "W21: loose file removed" "$A/t12_new.md"
assert_dir_not_exists "W21: the lock beside the task archive is released" "$T/aitasks/.aitask-archive-writers.lock"
rm -rf "$T"

# --- Summary ---
echo ""
echo "======================================="
echo "Results: $PASS passed, $FAIL failed (out of $TOTAL)"
echo "======================================="

if [[ $FAIL -gt 0 ]]; then
    exit 1
fi
