#!/usr/bin/env bash
# test_integration_undeclared_paths.sh - the commands every task uses, run on a
# parent WITHOUT an integration declaration: batch child creation, finalizing a
# child draft, archiving the parent directly, completing it with `ait update`,
# and a plain merge `begin`.
#
# A characterization: those commands also serve parents that declare an
# integration branch, and nothing about that may change what is pinned here. The
# whole file runs twice, with the integration preview off and on, and both runs
# must give the same masked transcript.
#
# Run: bash tests/test_integration_undeclared_paths.sh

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
run_tmpdir_init int_undeclared
ANCHOR=""
cleanup() {
    [[ -n "$ANCHOR" ]] && { kill -KILL "$ANCHOR" 2>/dev/null; wait "$ANCHOR" 2>/dev/null; }
    run_tmpdir_cleanup
}
trap cleanup EXIT
export AITASKS_LOCK_DIR="$RUN_TMPDIR/locks"
mkdir -p "$AITASKS_LOCK_DIR"
ERRF="$RUN_TMPDIR/stderr"
sleep 900 >/dev/null 2>&1 &
ANCHOR="$!"

# ait_run <repo> <script> <args...> - OUT / ERR / RC; also appended, masked, to
# the transcript both runs are compared by.
TRANSCRIPT=""
mask() {
    sed -E -e 's/\x1b\[[0-9;]*m//g' \
           -e "s#$RUN_TMPDIR/(off|on)#<repo>#g" \
           -e 's/\b[0-9a-f]{40}\b/<sha>/g' \
           -e 's/^(COMMITTED:)[0-9a-f]+$/\1<hash>/' \
           -e 's/draft_[0-9]{8}_[0-9]{4}/draft_<stamp>/g' \
           -e 's/[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}/<time>/g'
}
ait_run() {
    local co="$1" script="$2"; shift 2
    RC=0
    OUT="$(cd "$co" && AIT_AGENT_PID="$ANCHOR" "./.aitask-scripts/$script" "$@" 2>"$ERRF")" || RC=$?
    ERR="$(cat "$ERRF")"
    TRANSCRIPT+="\$ $(printf '%s' "$script $*" | mask)
$(printf '%s\n' "$OUT" | mask)
[$(printf '%s' "$ERR" | mask)]
rc=$RC
"
}
plist() { grep '^children_to_implement' "$1" || true; }

run_case() {   # <label> <repo>
    local L="$1" R="$2" f p1 p2 before draft
    TRANSCRIPT=""
    mk_repo "$R"
    R="$(cd "$R" && pwd -P)"
    printf 'bug\nfeature\ntest\n' > "$R/aitasks/metadata/task_types.txt"
    parent "$R" 30 plain "children_to_implement: [t30_1]"
    child "$R" 30 1 Ready
    parent "$R" 31 direct
    parent "$R" 32 done
    parent "$R" 33 busy "children_to_implement: [t33_1]"
    child "$R" 33 1 Ready
    git -C "$R/.aitask-data" add -A
    git -C "$R/.aitask-data" commit -qm fixture

    # --- batch child creation ----------------------------------------------------
    ait_run "$R" aitask_create.sh --batch --commit --parent 30 --name "second child" --desc body --type feature
    assert_eq "$L: child creation: exit 0" "0" "$RC"
    assert_eq "$L: child creation: stdout" "Created: aitasks/t30/t30_2_second_child.md" "$OUT"
    check "$L: child creation: file written" test -f "$R/aitasks/t30/t30_2_second_child.md"
    assert_eq "$L: child creation: added to the parent" \
        "children_to_implement: [t30_1, t30_2]" "$(plist "$R/aitasks/t30_plain.md")"
    assert_eq "$L: child creation: committed" "ait: Add child task t30_2: second child" \
        "$(git -C "$R/.aitask-data" log -1 --format=%s)"
    assert_eq "$L: child creation: the child lock is free again" "" \
        "$(ls -d "$AITASKS_LOCK_DIR"/child_30 2>/dev/null)"

    # --- a child draft, finalized --------------------------------------------------
    ait_run "$R" aitask_create.sh --batch --silent --parent 30 --name "third child" --desc body --type feature
    assert_eq "$L: child draft: exit 0" "0" "$RC"
    draft="$(basename "$OUT")"
    assert_eq "$L: child draft: the parent is unchanged" \
        "children_to_implement: [t30_1, t30_2]" "$(plist "$R/aitasks/t30_plain.md")"
    ait_run "$R" aitask_create.sh --batch --finalize "$draft"
    assert_eq "$L: finalize: exit 0" "0" "$RC"
    assert_contains "$L: finalize: names the task" "aitasks/t30/t30_3_third_child.md (ID: t30_3)" "$OUT"
    check "$L: finalize: the draft is gone" test ! -e "$R/aitasks/new/$draft"
    assert_eq "$L: finalize: added to the parent" \
        "children_to_implement: [t30_1, t30_2, t30_3]" "$(plist "$R/aitasks/t30_plain.md")"

    # --- the parent, archived directly ------------------------------------------------
    ait_run "$R" aitask_archive.sh --dry-run 31
    assert_eq "$L: parent archive, dry run: exit 0" "0" "$RC"
    ait_run "$R" aitask_archive.sh --validate-only 31
    assert_contains "$L: parent archive, validate only" "VALIDATED:31" "$OUT"
    check "$L: parent archive: nothing moved yet" test -f "$R/aitasks/t31_direct.md"
    ait_run "$R" aitask_archive.sh 31
    assert_eq "$L: parent archive: exit 0" "0" "$RC"
    assert_contains "$L: parent archive: archived" "ARCHIVED_TASK:aitasks/archived/t31_direct.md" "$OUT"
    assert_contains "$L: parent archive: committed" "COMMITTED:" "$OUT"
    check "$L: parent archive: moved" test -f "$R/aitasks/archived/t31_direct.md"

    # --- completed with `ait update` -----------------------------------------------------
    ait_run "$R" aitask_update.sh --batch 32 --status Done
    assert_eq "$L: --status Done: exit 0" "0" "$RC"
    assert_contains "$L: --status Done: written" "status: Done" "$(cat "$R/aitasks/t32_done.md")"
    before="$(cat "$R/aitasks/t33_busy.md")"
    ait_run "$R" aitask_update.sh --batch 33 --status Done
    assert_eq "$L: --status Done with a pending child: exit 1" "1" "$RC"
    assert_contains "$L: --status Done with a pending child: says why" \
        "Cannot complete parent task: children_to_implement still contains: t33_1" "$ERR"
    assert_eq "$L: --status Done with a pending child: nothing written" "$before" "$(cat "$R/aitasks/t33_busy.md")"

    # --- a plain merge, with the user's own merge.ff=false ----------------------------------
    git -C "$R" config merge.ff false
    git -C "$R" switch -q -c aitask/t34_work main
    echo work > "$R/work.txt"
    git -C "$R" add work.txt
    git -C "$R" commit -qm "feature: work (t34)"
    git -C "$R" switch -q main
    p1="$(tip "$R" main)"
    p2="$(tip "$R" aitask/t34_work)"
    ait_run "$R" aitask_merge_task.sh begin 34 main aitask/t34_work
    assert_eq "$L: plain begin: merged" "MERGE_OK:$(tip "$R" main)" "$OUT"
    assert_eq "$L: plain begin: merge.ff=false still makes a merge commit" \
        "$p1 $p2" "$(git -C "$R" log -1 --format=%P main)"
    ait_run "$R" aitask_merge_task.sh finish 34
    assert_eq "$L: plain begin: released" "RELEASED" "$OUT"
}

run_case "preview off" "$RUN_TMPDIR/off"
OFF="$TRANSCRIPT"
export AIT_INTEGRATION_PREVIEW=1
run_case "preview on" "$RUN_TMPDIR/on"
assert_eq "an undeclared parent gives the same transcript with the preview on" "$OFF" "$TRANSCRIPT"
[[ "${AIT_SHOW_TRANSCRIPT:-0}" == 1 ]] && printf '%s\n' "$OFF"

echo ""
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]] || exit 1
