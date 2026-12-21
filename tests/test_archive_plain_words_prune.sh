#!/usr/bin/env bash
# test_archive_plain_words_prune.sh - Archive-time pruning of the plain-words
# description store (aitask_plain_words.sh).
#
# aitask_archive.sh calls prune_plain_words() next to every prune_scratchpad()
# call: plain parent archival, child archival, the automatic parent archival
# that fires when the last child completes, and both folded-task branches (the
# real deletion and --dry-run). The call is best-effort (`>/dev/null 2>&1 ||
# true`), so a hook missing from one site, or passing the wrong id, is invisible
# to every other archive suite. Hence per-site coverage, one case each.
#
# Every case seeds BOTH the store for the id under archival and a decoy store
# for an unrelated id, so a hook wired to the wrong id fails rather than
# passes. Stores are seeded through the real helper (`inputs` + `save`).
#
# The failure cases pin "best-effort": archival still moves and commits the task
# and its plan when the prune fails (a store root replaced by a regular file, so
# prune exits 4; a helper that exits 1), and a later prune on a healthy root
# still works. Their pre-fix control runs the same fixture against a copy of
# aitask_archive.sh with the `|| true` removed, which must fail.
#
# Run: bash tests/test_archive_plain_words_prune.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# Start from an empty read-only dir, never the invoking one.
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd
# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
# shellcheck source=lib/test_scaffold.sh
. "$PROJECT_DIR/tests/lib/test_scaffold.sh"

unset TASK_DIR

PASS=0
FAIL=0
TOTAL=0
CLEANUP_DIRS=()

STORE=.aitask-plainwords
HELPER=.aitask-scripts/aitask_plain_words.sh

# --- Setup a test project wired for archival + plain-words pruning ---
setup_archive_project() {
    local tmpdir
    tmpdir="$(mktemp -d)"
    CLEANUP_DIRS+=("$tmpdir")

    local remote_dir="$tmpdir/remote.git"
    git init --bare --quiet "$remote_dir"

    local local_dir="$tmpdir/local"
    git clone --quiet "$remote_dir" "$local_dir" 2>/dev/null

    pushd "$local_dir" > /dev/null || exit 1
    git config user.email "test@test.com"
    git config user.name "Test"

    mkdir -p aitasks/archived aitasks/metadata aiplans/archived
    setup_fake_aitask_repo "$PWD"

    cp "$PROJECT_DIR/.aitask-scripts/aitask_archive.sh" .aitask-scripts/
    cp "$PROJECT_DIR/.aitask-scripts/aitask_update.sh" .aitask-scripts/
    cp "$PROJECT_DIR/.aitask-scripts/aitask_lock.sh" .aitask-scripts/ 2>/dev/null || true
    cp "$PROJECT_DIR/.aitask-scripts/lib/task_utils.sh" .aitask-scripts/lib/
    cp "$PROJECT_DIR/.aitask-scripts/lib/pid_anchor.sh" .aitask-scripts/lib/
    cp "$PROJECT_DIR/.aitask-scripts/lib/archive_utils.sh" .aitask-scripts/lib/
    cp "$PROJECT_DIR/.aitask-scripts/lib/agentcrew_utils.sh" .aitask-scripts/lib/
    # The scratchpad helper runs at the same sites; ship it so its own prune
    # is a real no-op rather than a missing file.
    cp "$PROJECT_DIR/.aitask-scripts/aitask_scratchpad_store.sh" .aitask-scripts/
    # The archive's approval guard calls aitask_gate.sh whenever CODEX_THREAD_ID
    # is set (an attended Codex shell), and a missing gate script reads as a
    # blocked approval. Ship the real one so the suite runs the real check.
    cp "$PROJECT_DIR/.aitask-scripts/aitask_gate.sh" .aitask-scripts/

    # The subject under test and its Python closure (task_yaml is imported
    # lazily, so it is named explicitly).
    cp "$PROJECT_DIR/$HELPER" .aitask-scripts/
    copy_lib_py_closure "$PWD" plain_words_store task_yaml
    chmod +x .aitask-scripts/*.sh

    printf 'bug\nchore\ndocumentation\nenhancement\nfeature\nperformance\nrefactor\nstyle\ntest\n' \
        > aitasks/metadata/task_types.txt

    git add -A
    git commit -m "Initial setup" --quiet
    git push --quiet 2>/dev/null || true

    # FIXTURE PRE-CHECK. The prune call is `|| true`, so a helper that failed to
    # copy would make every "pruned" assertion below pass for the wrong reason.
    assert_file_exists "fixture: helper copied into the fake repo" "$HELPER"
    assert_eq "fixture: helper is executable and runnable" "PRUNED:absent" \
        "$(bash "$HELPER" prune 999999 2>&1)"
}

teardown() {
    popd > /dev/null 2>&1 || true
}

final_cleanup() {
    local d
    for d in "${CLEANUP_DIRS[@]:-}"; do
        [[ -n "$d" ]] && rm -rf "$d"
    done
}
trap final_cleanup EXIT

# Seed a description for <id> via the real helper (the task must be active).
seed_store() {
    local basis
    basis="$(bash "$HELPER" inputs "$1" | sed -n 's/^BASIS://p')"
    printf 'Goal: the goal of t%s.\n' "$1" \
        | bash "$HELPER" save "$1" --basis "$basis" --producer shadow >/dev/null
    # Every "pruned" assertion is an absence check: it would pass vacuously if
    # the seed had not been written.
    assert_file_exists "fixture: seeded record for t$1" "$STORE/$1/record.json"
}

write_task() {   # <path> <status> <body> [extra frontmatter line]
    mkdir -p "$(dirname "$1")"
    cat > "$1" << TASK
---
priority: high
effort: medium
depends: []
issue_type: feature
status: $2
labels: []
${4:-}
created_at: 2026-01-01 10:00
updated_at: 2026-01-01 10:00
---

$3
TASK
}

write_parent()     { write_task "aitasks/t$1_parent_task.md" Implementing "Parent task t$1" "children_to_implement: [$2]"; }
write_child()      { write_task "aitasks/t$1/t$1_$2_child_task.md" Implementing "Child task t$1_$2"; }
write_standalone() {
    local folded=""
    [[ -n "${2:-}" ]] && folded="folded_tasks: [$2]"
    write_task "aitasks/t$1_standalone_task.md" Implementing "Standalone task t$1" "$folded"
}
write_folded()     { write_task "aitasks/t$1_folded_task.md" Folded "Folded into t$2" "folded_into: $2"; }

# The decoy: an active, never-archived task with its own store.
seed_decoy() {
    write_standalone 41
    git add -A && git commit -m "decoy" --quiet
    seed_store 41
}

# --- Case 1: plain parent archival prunes the parent's store ---
test_parent_archival() {
    echo "=== Case 1: parent archival prunes $STORE/<parent>/ ==="
    setup_archive_project
    seed_decoy

    write_standalone 30
    git add -A && git commit -m "Setup case 1" --quiet
    seed_store 30
    assert_file_exists "seeded parent record" "$STORE/30/record.json"

    local output
    output=$(bash .aitask-scripts/aitask_archive.sh 30 2>&1)
    assert_contains "task was archived" "ARCHIVED_TASK:" "$output"

    assert_dir_not_exists "parent store pruned" "$STORE/30"
    assert_file_exists "unrelated store untouched" "$STORE/41/record.json"
    teardown
}

# --- Case 2: child archival prunes the CHILD store, not the parent's ---
test_child_archival() {
    echo "=== Case 2: child archival prunes the child store only ==="
    setup_archive_project
    seed_decoy

    write_parent 10 "t10_1, t10_2"
    write_child 10 1
    write_child 10 2
    git add -A && git commit -m "Setup case 2" --quiet
    seed_store 10_1
    seed_store 10

    local output
    output=$(bash .aitask-scripts/aitask_archive.sh 10_1 2>&1)
    assert_contains "child was archived" "ARCHIVED_TASK:" "$output"
    assert_not_contains "parent did NOT auto-archive" "PARENT_ARCHIVED:" "$output"

    assert_dir_not_exists "child store pruned" "$STORE/10_1"
    assert_dir_exists "parent store survives while the parent is still active" "$STORE/10"
    assert_file_exists "unrelated store untouched" "$STORE/41/record.json"
    teardown
}

# --- Case 3: last child triggers auto-parent archival; BOTH stores pruned ---
test_auto_parent_archival() {
    echo "=== Case 3: final child auto-archives the parent; both stores pruned ==="
    setup_archive_project
    seed_decoy

    write_parent 20 "t20_1"
    write_child 20 1
    git add -A && git commit -m "Setup case 3" --quiet
    seed_store 20_1
    seed_store 20

    local output
    output=$(bash .aitask-scripts/aitask_archive.sh 20_1 2>&1)
    assert_contains "parent auto-archived after final child" "PARENT_ARCHIVED:" "$output"

    assert_dir_not_exists "child store pruned" "$STORE/20_1"
    assert_dir_not_exists "auto-archived parent store pruned" "$STORE/20"
    assert_file_exists "unrelated store untouched" "$STORE/41/record.json"
    teardown
}

# --- Case 4: a folded task's store goes with its deleted task file ---
test_folded_archival() {
    echo "=== Case 4: archiving the primary prunes the folded task's store ==="
    setup_archive_project
    seed_decoy

    write_standalone 50 "51"
    write_folded 51 50
    git add -A && git commit -m "Setup case 4" --quiet
    seed_store 50
    seed_store 51

    local output
    output=$(bash .aitask-scripts/aitask_archive.sh 50 2>&1)
    assert_contains "folded task deleted" "FOLDED_DELETED:51:" "$output"

    assert_dir_not_exists "primary store pruned" "$STORE/50"
    assert_dir_not_exists "folded task store pruned" "$STORE/51"
    assert_file_exists "unrelated store untouched" "$STORE/41/record.json"
    teardown
}

# --- Case 5: --dry-run prunes nothing, at the parent and folded sites ---
test_dry_run_preserves_store() {
    echo "=== Case 5: --dry-run leaves the stores intact ==="
    setup_archive_project

    write_standalone 30 "31"
    write_folded 31 30
    git add -A && git commit -m "Setup case 5" --quiet
    seed_store 30
    seed_store 31
    local before
    before="$(cat "$STORE/30/record.json" "$STORE/31/record.json")"

    local output
    output=$(bash .aitask-scripts/aitask_archive.sh --dry-run 30 2>&1)
    assert_contains "dry-run announces the parent prune" \
        "[dry-run] Would prune plain-words description for t30" "$output"
    assert_contains "dry-run announces the folded prune" \
        "[dry-run] Would prune plain-words description for t31" "$output"

    assert_eq "dry-run left the records byte-identical" \
        "$before" "$(cat "$STORE/30/record.json" "$STORE/31/record.json")"
    teardown
}

# Archive t<id> with a plan and assert that the task and the plan were moved
# and committed. Prints the archive exit status as "RC:<n>".
archive_with_plan() {   # <id> [archive script]
    local id="$1" script="${2:-.aitask-scripts/aitask_archive.sh}" rc=0
    bash "$script" "$id" >/dev/null 2>&1 || rc=$?
    echo "RC:$rc"
}

setup_failure_fixture() {   # <id>
    write_standalone "$1"
    printf -- '---\nTask: t%s_standalone_task.md\n---\n\n# Plan\n\n1. step\n' "$1" \
        > "aiplans/p$1_standalone_task.md"
    git add -A && git commit -m "Setup failure case" --quiet
}

assert_archived_and_committed() {   # <label> <id>
    local committed
    committed="$(git show --name-only --format= HEAD)"
    assert_file_exists "$1: task moved to the archive" "aitasks/archived/t$2_standalone_task.md"
    assert_file_exists "$1: plan moved to the archive" "aiplans/archived/p$2_standalone_task.md"
    assert_contains "$1: archived task committed" "aitasks/archived/t$2_standalone_task.md" "$committed"
    assert_contains "$1: archived plan committed" "aiplans/archived/p$2_standalone_task.md" "$committed"
}

# --- Case 6 (archive_prune_failure_test): a broken store root (prune exits 4) ---
test_prune_fails_store_root_is_a_file() {
    echo "=== Case 6: store root replaced by a regular file; archival completes ==="
    setup_archive_project
    setup_failure_fixture 70
    printf 'not a directory\n' > "$STORE"

    local rc=0
    bash "$HELPER" prune 70 >/dev/null 2>&1 || rc=$?
    assert_eq "fixture: prune exits 4 on the broken root" "4" "$rc"

    assert_eq "archival exits 0 although the prune failed" "RC:0" "$(archive_with_plan 70)"
    assert_archived_and_committed "broken root" 70

    rm -f "$STORE"
    assert_eq "a later prune on a healthy root works" "PRUNED:absent" \
        "$(bash "$HELPER" prune 70 2>&1)"
    teardown
}

# --- Case 7 (archive_prune_failure_test): the helper itself exits 1 ---
test_prune_fails_helper_exits_1() {
    echo "=== Case 7: a stub helper that exits 1; archival completes ==="
    setup_archive_project
    setup_failure_fixture 71
    seed_store 71
    cp "$HELPER" "$HELPER.real"
    printf '#!/usr/bin/env bash\nexit 1\n' > "$HELPER"

    assert_eq "archival exits 0 although the helper failed" "RC:0" "$(archive_with_plan 71)"
    assert_archived_and_committed "failing helper" 71

    mv "$HELPER.real" "$HELPER"
    assert_eq "a later prune on a healthy root removes the leftover" "PRUNED:71" \
        "$(bash "$HELPER" prune 71 2>&1)"
    teardown
}

# --- Case 8: pre-fix control — without `|| true` the same fixture fails ---
test_prefix_control_without_or_true() {
    echo "=== Case 8: pre-fix control: removing '|| true' makes archival fail ==="
    setup_archive_project
    setup_failure_fixture 72
    printf '#!/usr/bin/env bash\nexit 1\n' > "$HELPER"

    local mutant=.aitask-scripts/aitask_archive_mutant.sh
    sed '/^prune_plain_words() {/,/^}/ s#"\$SCRIPT_DIR/aitask_plain_words.sh" prune "\$task_id" >/dev/null 2>&1 || true#"$SCRIPT_DIR/aitask_plain_words.sh" prune "$task_id" >/dev/null 2>\&1#' \
        .aitask-scripts/aitask_archive.sh > "$mutant"
    assert_not_contains "fixture: the mutant has no '|| true' on the prune" \
        'aitask_plain_words.sh" prune "$task_id" >/dev/null 2>&1 || true' "$(cat "$mutant")"
    assert_contains "fixture: the mutant still calls the prune" \
        'aitask_plain_words.sh" prune "$task_id"' "$(cat "$mutant")"

    assert_not_contains "mutant archival fails on the failing prune" "RC:0" \
        "$(archive_with_plan 72 "$mutant")"
    teardown
}

test_parent_archival
test_child_archival
test_auto_parent_archival
test_folded_archival
test_dry_run_preserves_store
test_prune_fails_store_root_is_a_file
test_prune_fails_helper_exits_1
test_prefix_control_without_or_true

echo ""
echo "==============================="
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
if [[ "$FAIL" -eq 0 ]]; then
    echo "ALL TESTS PASSED"
else
    echo "SOME TESTS FAILED"
    exit 1
fi
