#!/usr/bin/env bash
# test_archive_parent_autoarchive.sh - what archiving a child does to its
# ORDINARY parent: the parent stays while another child is left, and is archived
# in the same run as its last child.
#
# A characterization: parents with an integration branch behave differently
# (tests/test_integration_final_merge.sh), and nothing about that may change the
# behaviour pinned here. The whole file runs twice, with the integration preview
# off and on, because an undeclared parent must not notice the difference.
#
# Run: bash tests/test_archive_parent_autoarchive.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
. "$PROJECT_DIR/tests/lib/asserts.sh"
. "$PROJECT_DIR/tests/lib/framework_copy.sh"
. "$PROJECT_DIR/tests/lib/git_config_isolation.sh"
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"
. "$PROJECT_DIR/tests/lib/integration_fixture.sh"

PASS=0
FAIL=0
TOTAL=0

sync_isolate_git_config
unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_INDEX_FILE AIT_INTEGRATION_PREVIEW CODEX_THREAD_ID
enter_scratch_cwd
run_tmpdir_init archive_autoarchive
trap run_tmpdir_cleanup EXIT
export AITASKS_LOCK_DIR="$RUN_TMPDIR/locks"
mkdir -p "$AITASKS_LOCK_DIR"
ERRF="$RUN_TMPDIR/stderr"

# archive <repo> <args...> - OUT / ERR / RC
archive() {
    local co="$1"; shift
    RC=0
    OUT="$(cd "$co" && ./.aitask-scripts/aitask_archive.sh "$@" 2>"$ERRF")" || RC=$?
    ERR="$(cat "$ERRF")"
}
data_status() { git -C "$1/.aitask-data" status --porcelain -- aitasks aiplans; }

run_case() {   # <label> <repo>
    local L="$1" R="$2"
    mk_repo "$R"
    R="$(cd "$R" && pwd -P)"
    parent "$R" 20 plain "children_to_implement: [t20_1, t20_2]"
    child "$R" 20 1 Implementing
    child "$R" 20 2 Implementing
    plan "$R" 20 1 ""
    plan "$R" 20 2 ""
    printf -- '---\nTask: t20_plain.md\n---\n\nparent plan\n' > "$R/aiplans/p20_plain.md"
    # A second parent whose only child is archived with --superseded.
    parent "$R" 21 gone "children_to_implement: [t21_1]"
    child "$R" 21 1 Implementing
    git -C "$R/.aitask-data" add -A
    git -C "$R/.aitask-data" commit -qm fixture

    # --- not the last child -------------------------------------------------
    archive "$R" 20_1
    assert_eq "$L: first child: exit 0" "0" "$RC"
    assert_contains "$L: first child: archived" "ARCHIVED_TASK:aitasks/archived/t20/t20_1_c1.md" "$OUT"
    assert_not_contains "$L: first child: parent not archived" "PARENT_ARCHIVED:" "$OUT"
    check "$L: first child: the parent file stays active" test -f "$R/aitasks/t20_plain.md"
    check "$L: first child: the parent plan stays active" test -f "$R/aiplans/p20_plain.md"
    assert_eq "$L: first child: removed from the parent's list" \
        "children_to_implement: [t20_2]" "$(grep '^children_to_implement' "$R/aitasks/t20_plain.md")"
    assert_contains "$L: first child: parent not Done" "status: Ready" "$(cat "$R/aitasks/t20_plain.md")"

    # --- the last child -------------------------------------------------------
    archive "$R" 20_2
    assert_eq "$L: last child: exit 0" "0" "$RC"
    assert_eq "$L: last child: the structured lines, in order" \
"ARCHIVED_TASK:aitasks/archived/t20/t20_2_c2.md
ARCHIVED_PLAN:aiplans/archived/p20/p20_2_c2.md
PARENT_ARCHIVED:aitasks/archived/t20_plain.md
ARCHIVED_PLAN:aiplans/archived/p20_plain.md
COMMITTED:<hash>" \
        "$(printf '%s\n' "$OUT" | grep -E '^[A-Z_]+:' | sed 's/^COMMITTED:.*/COMMITTED:<hash>/')"
    check "$L: last child: the parent left the active directory" test ! -e "$R/aitasks/t20_plain.md"
    check "$L: last child: the parent is archived" test -f "$R/aitasks/archived/t20_plain.md"
    check "$L: last child: the parent plan is archived" test -f "$R/aiplans/archived/p20_plain.md"
    check "$L: last child: the plan left the active directory" test ! -e "$R/aiplans/p20_plain.md"
    check "$L: last child: the empty child task directory is removed" test ! -e "$R/aitasks/t20"
    check "$L: last child: the empty child plan directory is removed" test ! -e "$R/aiplans/p20"
    assert_contains "$L: last child: the parent is Done" "status: Done" "$(cat "$R/aitasks/archived/t20_plain.md")"
    assert_not_contains "$L: last child: the parent has no reason" "archived_reason" "$(cat "$R/aitasks/archived/t20_plain.md")"
    assert_eq "$L: last child: one commit names both" \
        "ait: Archive completed t20_2 and parent t20 task and plan files" \
        "$(git -C "$R/.aitask-data" log -1 --format=%s)"

    # --- the only child, superseded: the parent takes the reason ----------------
    archive "$R" --superseded 21_1
    assert_eq "$L: superseded only child: exit 0" "0" "$RC"
    assert_contains "$L: superseded only child: parent archived" "PARENT_ARCHIVED:aitasks/archived/t21_gone.md" "$OUT"
    assert_contains "$L: superseded only child: the parent carries the reason" \
        "archived_reason: superseded" "$(cat "$R/aitasks/archived/t21_gone.md")"
    assert_eq "$L: nothing is left uncommitted" "" "$(data_status "$R")"
}

run_case "preview off" "$RUN_TMPDIR/off"
export AIT_INTEGRATION_PREVIEW=1
run_case "preview on" "$RUN_TMPDIR/on"

echo ""
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]] || exit 1
