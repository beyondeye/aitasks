#!/usr/bin/env bash
# test_integration_final_merge.sh - the last merge of a parent's integration branch:
# what an approval covers, landing it once, recording it, recovering an interrupted
# landing, and completing the parent only afterwards.
#
# Covers aitask_integration.sh (final-status, landing-check, final-land, reconcile,
# release-sync), the landing form of aitask_merge_task.sh `begin` and its
# recover-cleanup, the guards in aitask_archive.sh, aitask_update.sh and
# aitask_create.sh, and the text of task-workflow/integration-final-merge.md.
#
# Each group builds its own repository and lock directory, so the groups run side by
# side. Races are ordered with files and signals, never with a fixed sleep.
#
# Run: bash tests/test_integration_final_merge.sh [<group>...]

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
. "$PROJECT_DIR/tests/lib/asserts.sh"
. "$PROJECT_DIR/tests/lib/framework_copy.sh"
. "$PROJECT_DIR/tests/lib/git_config_isolation.sh"
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"
. "$PROJECT_DIR/tests/lib/integration_fixture.sh"

sync_isolate_git_config
unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_INDEX_FILE CODEX_THREAD_ID
unset AIT_TEST_BEFORE_BROKER AIT_TEST_BEFORE_UPDATE AIT_MERGE_BROKER_HOOK AIT_INTEGRATION_LAND_HOOK
enter_scratch_cwd
run_tmpdir_init int_final
trap run_tmpdir_cleanup EXIT
assert_counters_init
export AIT_INTEGRATION_PREVIEW=1

# --- helpers of this file --------------------------------------------------------------

# setup <group> - repository R with the call wrappers, lock directory, two sessions.
setup() {
    G="$RUN_TMPDIR/$1"
    mkdir -p "$G/tmp" "$G/locks"
    export TMPDIR="$G/tmp" AITASKS_LOCK_DIR="$G/locks"
    : > "$AITASKS_LOCK_DIR/.ait_merge_test_seams"
    MUTEX="$AITASKS_LOCK_DIR/merge"
    ERRF="$G/stderr"
    R="$G/repo"
    mk_repo "$R"
    R="$(cd "$R" && pwd -P)"
    printf 'bug\nfeature\ntest\nmanual_verification\n' > "$R/aitasks/metadata/task_types.txt"
    # The ignore rules `ait setup` writes; a gate run leaves such files behind.
    printf '__pycache__/\n.aitask-gates/\n' >> "$R/.gitignore"
    git -C "$R" commit -qam "ignore rules"
    int_wrap "$R"
    trap int_stop_anchors EXIT
    int_anchor S1
    int_anchor S2
    export AIT_AGENT_PID="$S1"
}

on_main() { git -C "$R" commit -q --allow-empty -m "${1:-other work}"; }
held_by() { [[ "$(mutex "$R")" == "HELD:$1|"* ]]; }
child_lock_free() { [[ ! -e "$AITASKS_LOCK_DIR/child_$1" ]]; }
no_record() {   # <label> <N> - nothing recorded, in the file and in the last commit
    assert_eq "$1: no landing record in the file" "" "$(landing_line "$R" "$2")"
    assert_eq "$1: none committed" "" "$(landing_line "$R" "$2" HEAD)"
}
both_free() {   # <label> <N>
    assert_eq "$1: the merge mutex is free" "FREE" "$(mutex "$R")"
    check "$1: the child lock is free" child_lock_free "$2"
}
finish() { brk "$R" finish "$1"; }
rel() { run_int "$R" release-sync "$@"; }
# sync_ok <N> - merge the target in cleanly, release, and read the new state.
sync_ok() {
    sync_int "$R" "$1"
    assert_contains "sync of t$1" "MERGE_OK:" "$OUT"
    rel "$1"
    assert_eq "sync of t$1: released" "RELEASED" "$OUT"
    status_of "$R" "$1" "$A_SHA"
}
# mk_child <N> <name> - batch creation of a committed child.
mk_child() {
    RC=0
    OUT="$(cd "${3:-$R}" && ./.aitask-scripts/aitask_create.sh --batch --commit --parent "$1" \
        --name "$2" --desc body --type feature 2>"$ERRF")" || RC=$?
    ERR="$(cat "$ERRF")"
}
ait() {         # <script> <args...> - OUT / ERR / RC, in the main checkout
    local s="$1"; shift
    RC=0
    OUT="$(cd "$R" && "./.aitask-scripts/aitask_$s.sh" "$@" 2>"$ERRF")" || RC=$?
    ERR="$(cat "$ERRF")"
}
data_head() { git -C "$R/.aitask-data" rev-parse HEAD; }

# --- what an approval covers ------------------------------------------------------------

t_coverage() {
    local m0 appr
    ready_family "$R" 10
    approve "$R" 10
    assert_eq "ready to land" "READY" "$S_NEXT"
    appr="$A_SHA"

    on_main "target moves"
    status_of "$R" 10 "$A_SHA"
    assert_eq "target moved: nothing new on the branch" "none" "$S_SINCE"
    assert_contains "target moved: not merged in yet" "TARGET_IN_INTEGRATION:no" "$OUT"
    m0="$(tip "$R" main)"
    land "$R" 10
    assert_eq "without the sync: refused by the broker" "NOT_LANDED:NOT_FAST_FORWARD" "$OUT"
    no_record "without the sync" 10; both_free "without the sync" 10
    sync_ok 10
    check "the sync made a new commit" test "$S_SRC" != "$A_SHA"
    assert_eq "a clean merge of the target needs no new approval" "none" "$S_SINCE"
    land "$R" 10
    assert_eq "lands under the first approval" "LANDED:$S_SRC" "$OUT"
    assert_eq "the target is exactly the verified commit" "$S_SRC" "$(tip "$R" main)"
    assert_contains "the approved commit landed with it" "$appr" "$(git -C "$R" rev-list main)"
    assert_contains "recorded and committed" "landed $S_SRC @ " "$(landing_line "$R" 10 HEAD)"
    assert_contains "the record names branch and target" " on feat/i10 into main" "$(landing_line "$R" 10)"
    check "the mutex stays held for the cleanup" held_by 10
    check "the child lock is free after landing" child_lock_free 10
    run_int "$R" landing-check 10
    assert_eq "landing-check" "LANDED:feat/i10|main" "$OUT"
    status_of "$R" 10
    assert_eq "NEXT after landing" "LANDED" "$S_NEXT"
    finish 10

    # New content of every kind is listed, and refused until it is approved.
    refused_until_approved() {   # <label> <expected SINCE_APPROVAL>
        m0="$(tip "$R" main)"
        status_of "$R" 11 "$A_SHA"
        assert_eq "$1: listed" "$2" "$S_SINCE"
        land "$R" 11
        assert_eq "$1: refused" "SOURCE_CHANGED" "$OUT"
        assert_eq "$1: target unmoved" "$m0" "$(tip "$R" main)"
        no_record "$1" 11; both_free "$1" 11
        approve "$R" 11
    }
    ready_family "$R" 11
    commit_file "$W" c.txt branch
    approve "$R" 11
    commit_file "$W" fix.txt fix
    refused_until_approved "a fix" "$(tip "$R" "$B")"

    commit_file "$R" c.txt main
    sync_int "$R" 11
    assert_eq "both sides changed c.txt" "MERGE_CONFLICT:c.txt" "$OUT"
    echo both > "$W/c.txt"; git -C "$W" add c.txt; git -C "$W" commit -qm "merge by hand"
    rel 11
    refused_until_approved "a conflict resolved by hand" "$(tip "$R" "$B")"

    commit_file "$R" z.txt z
    git -C "$W" merge -q --no-ff --no-commit main >/dev/null 2>&1
    echo extra > "$W/extra.txt"; git -C "$W" add extra.txt; git -C "$W" commit -qm "Merge branch 'main'"
    refused_until_approved "a clean-looking merge with an extra edit" "$(tip "$R" "$B")"

    git -C "$W" merge -q --no-edit dev
    refused_until_approved "a merge of another branch" "$(tip "$R" dev),$(tip "$R" "$B")"

    git -C "$W" commit -q --amend -m "rewritten"
    refused_until_approved "a rewritten branch" "rewritten"

    status_of "$R" 11 "$A_SHA"
    land "$R" 11
    assert_eq "approved again: lands" "LANDED:$S_SRC" "$OUT"
    finish 11

    # merge.ff=false in the user's configuration changes nothing about a landing.
    ready_family "$R" 12
    git -C "$R" config merge.ff false
    approve "$R" 12
    land "$R" 12
    assert_eq "merge.ff=false: lands" "LANDED:$S_SRC" "$OUT"
    assert_eq "merge.ff=false: exactly the verified commit" "$S_SRC" "$(tip "$R" main)"
    git -C "$R" config --unset merge.ff
    finish 12
}

# --- the declaration ----------------------------------------------------------------------

t_declaration() {
    local key to f m0 i0 o0
    ready_family "$R" 20
    git -C "$R" branch other main
    git -C "$R" branch feat/alt feat/i20
    f="$R/aitasks/t20_p20.md"
    approve "$R" 20
    m0="$(tip "$R" main)"; i0="$(tip "$R" feat/i20)"; o0="$(tip "$R" other)"
    unmoved() {
        assert_eq "$1: main unmoved" "$m0" "$(tip "$R" main)"
        assert_eq "$1: the other target unmoved" "$o0" "$(tip "$R" other)"
        assert_eq "$1: the branch unmoved" "$i0" "$(tip "$R" feat/i20)"
    }
    restore() {
        sed -i.bak "s#^integration_branch: .*#integration_branch: feat/i20#; s#^integration_base: .*#integration_base: main#; s#^integration_target: .*#integration_target: main#" "$f"
        rm -f "$f.bak"
        data_commit "$R" >/dev/null || true
    }
    for key in "integration_target other" "integration_branch feat/alt" "integration_base dev"; do
        to="${key#* }"; key="${key% *}"
        sed -i.bak "s#^$key: .*#$key: $to#" "$f"; rm -f "$f.bak"; data_commit "$R"
        land "$R" 20
        assert_eq "$key changed, same commits" "DECLARATION_CHANGED" "$OUT"
        no_record "$key changed" 20; both_free "$key changed" 20; unmoved "$key changed"
        restore

        # The same edit, after final-land compared it and before it wrote its record.
        rm -f "$G/once"
        export AIT_TEST_BEFORE_UPDATE="[[ -e '$G/once' ]] || { : > '$G/once'; sed -i.bak 's#^$key: .*#$key: $to#' '$f'; rm -f '$f.bak'; }"
        land "$R" 20
        unset AIT_TEST_BEFORE_UPDATE
        check "$key changed late: the edit was made" test -e "$G/once"
        assert_eq "$key changed late" "DECLARATION_CHANGED" "$OUT"
        no_record "$key changed late" 20; both_free "$key changed late" 20; unmoved "$key changed late"
        restore
    done
    land "$R" 20
    assert_eq "declaration restored: the same approval lands" "LANDED:$S_SRC" "$OUT"
    assert_eq "the target moved" "$S_SRC" "$(tip "$R" main)"
    finish 20
}

# --- something moves between the record and the merge -----------------------------------------

t_late() {
    local m0 late
    ready_family "$R" 30
    approve "$R" 30
    land_with_late() {  # <N> <commands run when `begin` is called>
        export AIT_TEST_BEFORE_BROKER="if [[ \"\$1\" == begin ]]; then $2; fi"
        land "$R" "$1"
        unset AIT_TEST_BEFORE_BROKER
    }
    land_with_late 30 "git -C '$R' show 'aitask-data:aitasks/t30_p30.md' > '$G/at_begin'; git -C '$R' commit -q --allow-empty -m late"
    assert_contains "the intent was committed before the merge" \
        "integration_landing: intent $S_SRC @ " "$(cat "$G/at_begin")"
    assert_eq "target moved late: the early answer's name" "TARGET_ADVANCED" "$OUT"
    assert_eq "target moved late: exit 0" "0" "$RC"
    assert_eq "target moved late: only the other commit is there" "late" "$(git -C "$R" log -1 --format=%s main)"
    no_record "target moved late" 30; both_free "target moved late" 30
    sync_ok 30
    assert_eq "target moved late: still nothing new to approve" "none" "$S_SINCE"
    land "$R" 30
    assert_eq "after a new sync the same approval lands" "LANDED:$S_SRC" "$OUT"
    finish 30

    ready_family "$R" 31
    approve "$R" 31
    m0="$(tip "$R" main)"
    land_with_late 31 "git -C '$W' commit -q --allow-empty -m sibling"
    assert_eq "branch moved late" "SOURCE_CHANGED" "$OUT"
    assert_eq "branch moved late: target unmoved" "$m0" "$(tip "$R" main)"
    no_record "branch moved late" 31; both_free "branch moved late" 31
    late="$(tip "$R" feat/i31)"
    status_of "$R" 31 "$A_SHA"
    assert_eq "branch moved late: exactly that commit is new" "$late" "$S_SINCE"

    # Later still: the broker has compared both tips and checked the target out.
    ready_family "$R" 34
    approve "$R" 34
    m0="$(tip "$R" main)"
    export AIT_MERGE_BROKER_HOOK="git -C '$W' commit -q --allow-empty -m 'after the checkout'"
    land "$R" 34
    unset AIT_MERGE_BROKER_HOOK
    assert_eq "branch moved after the checkout" "SOURCE_CHANGED" "$OUT"
    assert_eq "branch moved after the checkout: target unmoved" "$m0" "$(tip "$R" main)"
    no_record "branch moved after the checkout" 34; both_free "branch moved after the checkout" 34
    status_of "$R" 34 "$A_SHA"
    assert_eq "branch moved after the checkout: exactly that commit is new" "$(tip "$R" feat/i34)" "$S_SINCE"
    mk_child 34 "late child"
    assert_eq "branch moved after the checkout: not landed, so a child is admitted" "0" "$RC"

    # Another branch is checked out there meanwhile, at the very same commit: every
    # commit still compares equal, but the merge would move that branch.
    ready_family "$R" 36
    approve "$R" 36
    m0="$(tip "$R" main)"
    export AIT_MERGE_BROKER_HOOK="git switch -q -c other36"
    land "$R" 36
    unset AIT_MERGE_BROKER_HOOK
    assert_eq "another branch checked out" "NOT_LANDED:PREFLIGHT_HEAD_MISMATCH:main:other36" "$OUT"
    assert_eq "another branch checked out: it did not move" "$m0" "$(tip "$R" other36)"
    assert_eq "another branch checked out: nor did the target" "$m0" "$(tip "$R" main)"
    no_record "another branch checked out" 36; both_free "another branch checked out" 36
    export AIT_MERGE_BROKER_HOOK="git checkout -q --detach"
    land "$R" 36
    unset AIT_MERGE_BROKER_HOOK
    assert_eq "detached meanwhile" "NOT_LANDED:PREFLIGHT_HEAD_MISMATCH:main:DETACHED" "$OUT"
    assert_eq "detached meanwhile: target unmoved" "$m0" "$(tip "$R" main)"
    no_record "detached meanwhile" 36; both_free "detached meanwhile" 36
    land "$R" 36
    assert_eq "the same approval then lands on the target" "LANDED:$S_SRC $S_SRC" "$OUT $(tip "$R" main)"
    finish 36
    git -C "$R" branch -q -D other36

    # The sync has the same window, in the integration worktree.
    ready_family "$R" 37
    commit_file "$R" later37.txt main
    export AIT_MERGE_BROKER_HOOK="git switch -q -c other37"
    sync_int "$R" 37
    unset AIT_MERGE_BROKER_HOOK
    assert_eq "sync: another branch checked out" "PREFLIGHT_HEAD_MISMATCH:feat/i37:other37" "$OUT"
    assert_eq "sync: it did not move" "$(tip "$R" feat/i37)" "$(tip "$R" other37)"
    assert_eq "sync: the mutex is free" "FREE" "$(mutex "$R")"
    git -C "$W" switch -q feat/i37

    # A commit that arrives after the landing: the cleanup leaves it where it is.
    ready_family "$R" 35
    approve "$R" 35
    land "$R" 35
    assert_eq "landed before the extra commit" "LANDED:$S_SRC" "$OUT"
    git -C "$W" commit -q --allow-empty -m "after the landing"
    brk "$R" cleanup 35 t35_p35 --task-complete --branch feat/i35
    assert_eq "extra commit: nothing is removed" "CLEANUP_UNLANDED_COMMITS:1" "$OUT"
    check "extra commit: the worktree is there" test -f "$W/w35.txt"
    check "extra commit: the branch is there" ref_exists "$R" feat/i35
    check "extra commit: the reservation is kept for the caller" held_by 35
    finish 35
    assert_eq "extra commit: finish releases" "RELEASED" "$OUT"

    # The target moved late, and the broker cannot let the mutex go.
    ready_family "$R" 32
    approve "$R" 32
    export AIT_MERGE_BROKER_HOOK="git commit -q --allow-empty -m late; mkdir '$MUTEX.gc'"
    land "$R" 32
    unset AIT_MERGE_BROKER_HOOK
    assert_eq "release blocked: said so" "NOT_LANDED:RETAINED:TARGET_ADVANCED" "$OUT"
    check "release blocked: the mutex is held" held_by 32
    no_record "release blocked" 32
    rmdir "$MUTEX.gc"
    finish 32
    assert_eq "guard cleared: one finish releases" "RELEASED" "$OUT"
    others_can_merge "after the blocked release" "$R"

    # A record that cannot be removed again would refuse every retry.
    ready_family "$R" 33
    approve "$R" 33
    export AIT_TEST_BEFORE_UPDATE='case " $* " in *" --integration-landing  "*) exit 1 ;; esac'
    land_with_late 33 "git -C '$R' commit -q --allow-empty -m late"
    assert_eq "record not removable: no retry is offered" "REFUSED RECORD_NOT_CLEARED" "$OUT"
    assert_eq "record not removable: exit 1" "1" "$RC"
    assert_contains "record not removable: names the way out" "aitask_integration.sh reconcile 33" "$ERR"
    assert_contains "record not removable: the intent is still there" "intent $S_SRC" "$(landing_line "$R" 33 HEAD)"
    both_free "record not removable" 33
    unset AIT_TEST_BEFORE_UPDATE
    status_of "$R" 33
    assert_eq "NEXT with an open intent" "UNRECONCILED" "$S_NEXT"
    land "$R" 33
    assert_eq "an existing record is refused" "REFUSED LANDING_RECORD intent" "$OUT"
    run_int "$R" reconcile 33
    assert_eq "reconcile clears it" "RECONCILED:cleared" "$OUT"
    no_record "reconciled" 33

    # With a failed merge the mutex is held, and that answer is never replaced.
    status_of "$R" 33
    sync_ok 33
    export AIT_TEST_BEFORE_UPDATE='case " $* " in *" --integration-landing  "*) exit 1 ;; esac'
    export AIT_MERGE_BROKER_HOOK=': > .git/index.lock'
    land "$R" 33
    unset AIT_TEST_BEFORE_UPDATE AIT_MERGE_BROKER_HOOK
    assert_contains "failed merge, record not removable" "NOT_LANDED:MERGE_FAILED:" "$OUT"
    check "failed merge: the mutex is held" held_by 33
    rm -f "$R/.git/index.lock"
    brk "$R" abort 33
    assert_eq "failed before touching anything: abort releases" "RELEASED_NO_MERGE" "$OUT"
    run_int "$R" reconcile 33
    assert_eq "then the record can be settled" "RECONCILED:cleared" "$OUT"
}

# --- giving the sync's reservation back --------------------------------------------------------

t_release() {
    local gd bytes h stop
    ready_family "$R" 40
    commit_file "$W" c.txt branch
    commit_file "$R" c.txt main
    approve "$R" 40
    gd="$(git -C "$W" rev-parse --path-format=absolute --git-dir)"
    h="$(tip "$R" "$B")"

    for stop in "" --stop; do
        rel 40 $stop
        assert_eq "free: NOT_HELD $stop" "NOT_HELD 0" "$OUT $RC"
    done

    sync_int "$R" 40
    assert_eq "conflict" "MERGE_CONFLICT:c.txt" "$OUT"
    rel 40
    assert_eq "unfinished merge: not released" "UNRESOLVED:merge 1" "$OUT $RC"
    check "unfinished merge: still held" held_by 40
    rel 40 --stop
    assert_eq "stop: the merge is aborted and released" "RELEASED 0" "$OUT $RC"
    assert_eq "stop: the worktree is clean at its last commit" "$h" \
        "$(git -C "$W" rev-parse HEAD)$(git -C "$W" status --porcelain)"
    others_can_merge "after an aborted sync" "$R"
    sync_int "$R" 40
    assert_eq "a later sync is allowed, with the same conflict" "MERGE_CONFLICT:c.txt" "$OUT"

    : > "$gd/index.lock"
    bytes="$(cat "$W/c.txt")"
    rel 40 --stop
    assert_eq "the abort fails: released, merge left" "RELEASED:merge_left 0" "$OUT $RC"
    assert_eq "merge left: the conflicted file is unchanged" "$bytes" "$(cat "$W/c.txt")"
    check "merge left: the merge is still unfinished" test -f "$gd/MERGE_HEAD"
    rm -f "$gd/index.lock"
    others_can_merge "with a merge left behind" "$R"
    sync_int "$R" 40
    assert_eq "merge left: the next sync refuses" "STALE_MERGE_RESIDUE" "$OUT"
    status_of "$R" 40
    assert_contains "merge left: not READY" "WORKTREE_DIRTY:" "$S_NEXT"
    git -C "$W" merge --abort
    commit_file "$W" c.txt main
    sync_int "$R" 40
    assert_contains "conflict gone: the sync works" "MERGE_OK:" "$OUT"

    echo edit >> "$W/w40.txt"
    bytes="$(cat "$W/w40.txt")"
    rel 40
    assert_eq "edits: not released" "UNRESOLVED:edits 1" "$OUT $RC"
    rel 40 --stop
    assert_eq "edits, stop: released, edits left" "RELEASED:edits_left 0" "$OUT $RC"
    assert_eq "edits left: byte for byte" "$bytes" "$(cat "$W/w40.txt")"
    others_can_merge "with edits left behind" "$R"
    sync_int "$R" 40
    assert_eq "edits left: the next sync refuses" "DIRTY_TREE:1" "$OUT"
    git -C "$W" commit -qm "keep the edit" -- w40.txt

    # Another task has the mutex: none of our business, whatever we are doing.
    git -C "$R" branch aitask/busy main
    brk "$R" begin 9998 main aitask/busy
    for stop in "" --stop; do
        rel 40 $stop
        assert_eq "another task's: NOT_HELD $stop" "NOT_HELD 0" "$OUT $RC"
        check "another task's: untouched $stop" held_by 9998
    done
    finish 9998
    assert_eq "its owner can still finish" "RELEASED" "$OUT"

    # ... also when it takes it between the look and the finish.
    sync_int "$R" 40
    export AIT_TEST_BEFORE_BROKER="if [[ \"\$1\" == finish && ! -e '$G/taken' ]]; then : > '$G/taken'
        ./.aitask-scripts/aitask_merge_task.real.sh finish 40
        ./.aitask-scripts/aitask_merge_task.real.sh begin 9997 main aitask/busy; fi"
    rel 40
    unset AIT_TEST_BEFORE_BROKER
    check "the other task really came in between" test -e "$G/taken"
    assert_eq "taken in between: NOT_HELD" "NOT_HELD 0" "$OUT $RC"
    check "taken in between: the other keeps it" held_by 9997
    finish 9997

    # Answers that are not a release.
    sync_int "$R" 40
    for stop in "" --stop; do
        AIT_AGENT_PID="$S2" rel 40 $stop
        assert_contains "another session of this parent $stop" "UNKNOWN:NOT_OWNER_SESSION:40:" "$OUT"
        assert_eq "another session of this parent $stop: exit 1" "1" "$RC"
        export AIT_TEST_BEFORE_BROKER='[[ "$1" != status ]] || exit 1'
        rel 40 $stop
        unset AIT_TEST_BEFORE_BROKER
        assert_eq "status unreadable $stop" "UNKNOWN:status_failed 1" "$OUT $RC"
        mv "$MUTEX/task_id" "$G/task_id"
        rel 40 $stop
        assert_contains "incomplete record $stop" "UNKNOWN:HOLDER_INCOMPLETE" "$OUT"
        assert_eq "incomplete record $stop: exit 1" "1" "$RC"
        mv "$G/task_id" "$MUTEX/task_id"
        cp "$MUTEX/merge_mode" "$G/mode"; echo damaged > "$MUTEX/merge_mode"
        rel 40 $stop
        assert_eq "damaged record $stop" "UNKNOWN:record_damaged 1" "$OUT $RC"
        cp "$G/mode" "$MUTEX/merge_mode"
        mkdir "$MUTEX.gc"
        rel 40 $stop
        assert_eq "release blocked $stop" "STILL_HELD:RETAINED:release_failed 1" "$OUT $RC"
        rmdir "$MUTEX.gc"
        check "none of these released it $stop" held_by 40
    done
    rel 40
    assert_eq "guard cleared: released" "RELEASED 0" "$OUT $RC"
    others_can_merge "after the guard is cleared" "$R"

    # What landed meanwhile is synced in, and an earlier verification does not cover it.
    status_of "$R" 40
    approve "$R" 40
    local old_key="$S_KEY"
    land "$R" 40
    assert_eq "the target moved while the user was asked" "NOT_LANDED:NOT_FAST_FORWARD" "$OUT"
    sync_ok 40
    check "the new candidate has a new VERIFY_KEY" test "$S_KEY" != "$old_key"
    land "$R" 40
    assert_eq "it lands" "LANDED:$S_SRC" "$OUT"
    for stop in "" --stop; do
        rel 40 $stop
        assert_eq "the landing's reservation is never released here $stop" "LANDING_HELD 1" "$OUT $RC"
        check "the landing's reservation is still held $stop" held_by 40
    done
    finish 40
}

# --- what an attempt verified ---------------------------------------------------------------------

t_verify() {
    local k1 k2 first repair runs="$G/runs"
    attempt() { ( cd "$W" && ./.aitask-scripts/aitask_run_gates.sh run "$1" --fresh-attempt 2>/dev/null ) | tail -n 1; }
    verifier() { printf '#!/usr/bin/env bash\necho run >> "%s"\n%s\n' "$runs" "$1" > "$G/verify.sh"; chmod +x "$G/verify.sh"; }
    : > "$runs"
    verifier 'test ! -e broken'
    printf 'gates:\n  g_t:\n    type: machine\n    verifier: %s\n    max_retries: 9\n    unlocks: []\n' \
        "$G/verify.sh" > "$R/aitasks/metadata/gates.yaml"
    ready_family "$R" 50
    sed -i.bak 's/^labels: .*/&\ngates: [g_t]/' "$R/aitasks/t50_p50.md"; rm -f "$R/aitasks/t50_p50.md.bak"
    data_commit "$R"
    commit_file "$W" broken x
    approve "$R" 50
    first="$A_SHA"; k1="$S_KEY"
    assert_contains "the first attempt fails" "|verdict=fail|" "$(attempt 50)"
    git -C "$W" rm -q broken; git -C "$W" commit -qm repair
    repair="$(tip "$R" "$B")"
    status_of "$R" 50 "$A_SHA"
    assert_eq "the reading before the second attempt names the repair" "$repair" "$S_SRC"
    k2="$S_KEY"
    check "... with a new VERIFY_KEY" test "$k2" != "$k1"
    assert_contains "the second attempt passes" "|verdict=pass|" "$(attempt 50)"
    status_of "$R" 50 "$A_SHA"
    assert_eq "the reading after it is identical" "$k2" "$S_KEY"
    assert_eq "exactly the repair is new" "$repair" "$S_SINCE"
    land "$R" 50
    assert_eq "the first approval does not cover the repair" "SOURCE_CHANGED" "$OUT"
    run_int "$R" final-land 50 --declaration "$A_DECL" --children "$A_KIDS" --approved "$first" \
        --source "$first" --target-tip "$S_TGT"
    assert_eq "the old commit cannot be landed either" "SOURCE_CHANGED" "$OUT"

    # A commit made while a passing attempt runs.
    verifier 'git commit -q --allow-empty -m "while it runs"'
    assert_contains "the attempt itself passes" "|verdict=pass|" "$(attempt 50)"
    status_of "$R" 50 "$A_SHA"
    check "a commit during the attempt changes the key" test "$S_KEY" != "$k2"
    git -C "$W" reset -q --hard "$repair"
    verifier true

    # A child added and finished without a commit.
    approve "$R" 50
    k1="$S_KEY"
    local before; before="$(wc -l < "$runs" | tr -d ' ')"
    assert_contains "verified for these children" "|verdict=pass|" "$(attempt 50)"
    mk_child 50 "late child"
    assert_eq "before the landing a child is still admitted" "0" "$RC"
    land "$R" 50
    assert_eq "a pending child" "CHILDREN_CHANGED" "$OUT"
    status_of "$R" 50
    assert_eq "NEXT with a pending child" "CHILDREN_PENDING" "$S_NEXT"
    ait archive 50_2
    assert_eq "the late child is archived" "0" "$RC"
    status_of "$R" 50 "$A_SHA"
    assert_eq "ready again, same commit" "READY none" "$S_NEXT $S_SINCE"
    check "other children: a different VERIFY_KEY" test "$S_KEY" != "$k1"
    land "$R" 50
    assert_eq "the approval was for the other set of children" "CHILDREN_CHANGED" "$OUT"
    no_record "children changed" 50; both_free "children changed" 50
    approve "$R" 50
    assert_eq "the new approval names both" "50_1,50_2" "$A_KIDS"
    assert_contains "verified again" "|verdict=pass|" "$(attempt 50)"
    assert_eq "that was a second full run" "$((before + 2))" "$(wc -l < "$runs" | tr -d ' ')"
    status_of "$R" 50 "$A_SHA"
    land "$R" 50
    assert_eq "now it lands" "LANDED:$repair" "$OUT"
    assert_eq "exactly the repaired commit" "$repair" "$(tip "$R" main)"
    finish 50
}

# --- final-status: the state and the key --------------------------------------------------------------

t_state() {
    local k f
    next() { status_of "$R" "$1"; echo "$S_NEXT"; }
    pdecl "$R" 60 p60 feat/i60 main main
    assert_eq "no child, active or archived" "NOT_SPLIT" "$(next 60)"
    child "$R" 60 1 Ready
    assert_eq "a file the parent does not list" "CHILDREN_DISAGREE:60_1" "$(next 60)"
    sed -i.bak 's/^labels: .*/&\nchildren_to_implement: [t60_1]/' "$R/aitasks/t60_p60.md"; rm -f "$R/aitasks/t60_p60.md.bak"
    assert_eq "both name it" "CHILDREN_PENDING" "$(next 60)"
    rm "$R/aitasks/t60/t60_1_c1.md"
    assert_eq "listed, with no file" "CHILDREN_DISAGREE:60_1" "$(next 60)"

    ready_family "$R" 61
    status_of "$R" 61
    k="$S_KEY"
    assert_eq "ready" "READY" "$S_NEXT"
    child "$R" 61 2 Done
    assert_eq "Done but not archived" "CHILDREN_DISAGREE:61_2" "$(next 61)"
    approve "$R" 61
    land "$R" 61
    assert_eq "... and final-land refuses" "CHILDREN_CHANGED" "$OUT"
    child "$R" 61 2 Folded "folded_into: 61_1"
    assert_eq "a folded child does not count" "READY" "$(next 61)"
    rm -r "$R/aitasks/t61"
    status_of "$R" 61
    assert_eq "VERIFY_KEY: same commit, declaration and children, same key" "$k" "$S_KEY"
    on_main; echo x > "$W/untracked"; echo y >> "$R/README.md"
    status_of "$R" 61
    assert_eq "VERIFY_KEY: nothing else changes it" "$k" "$S_KEY"
    assert_eq "an untracked file counts" "WORKTREE_DIRTY:1" "$S_NEXT"
    assert_contains "edits in the main checkout are counted" "ROOT_DIRTY:1" "$OUT"
    git -C "$R" checkout -q -- README.md
    rm "$W/untracked"
    git -C "$W" commit -q --allow-empty -m more
    status_of "$R" 61
    check "VERIFY_KEY changes with the commit" test "$S_KEY" != "$k"
    k="$S_KEY"
    printf -- '---\nstatus: Done\n---\nx\n' > "$R/aitasks/archived/t61/t61_10_c10.md"
    status_of "$R" 61
    assert_eq "children in number order" "61_1,61_10" "$S_KIDS"
    check "VERIFY_KEY changes with the children" test "$S_KEY" != "$k"

    # In a bundle, as `ait zip-old` leaves them in another clone.
    if command -v zstd >/dev/null 2>&1; then
        k="$S_KEY"
        mkdir -p "$R/aitasks/archived/_b0"
        f="$R/aitasks/archived/_b0/old0.tar.zst"
        ( cd "$R/aitasks/archived" && tar -cf - t61/t61_10_c10.md | zstd -q -o _b0/old0.tar.zst )
        rm "$R/aitasks/archived/t61/t61_10_c10.md"
        status_of "$R" 61
        assert_eq "loose and bundled together" "61_1,61_10 $k" "$S_KIDS $S_KEY"
        echo garbage > "$f"
        status_of "$R" 61
        assert_eq "an unreadable bundle: exit 1" "1" "$RC"
        assert_eq "an unreadable bundle: nothing printed" "" "$OUT"
        rm "$f"
    else
        echo "SKIP: bundles (no zstd)"
    fi

    # The branch and its worktree.
    git -C "$R" worktree remove --force "$W"
    assert_eq "a branch without a worktree" "WORKTREE:BRANCH_EXISTS" "$(next 61)"
    git -C "$R" branch -q -D feat/i61
    assert_eq "never cut" "NOT_CUT" "$(next 61)"
    sed -i.bak 's/^integration_target: .*/integration_target: nowhere/' "$R/aitasks/t61_p61.md"
    assert_eq "no such target" "TARGET_MISSING" "$(next 61)"
}

# --- files git does not track -----------------------------------------------------------------------------

t_untracked() {
    echo '*.local' >> "$R/.gitignore"
    git -C "$R" commit -qam "ignore *.local"
    ready_family "$R" 70
    commit_file "$W" keep.local branch
    approve "$R" 70
    echo mine > "$R/keep.local"
    land "$R" 70
    assert_eq "landing: an ignored file in the way" "NOT_LANDED:WOULD_OVERWRITE:keep.local" "$OUT"
    assert_eq "landing: its bytes are unchanged" "mine" "$(cat "$R/keep.local")"
    no_record "landing, file in the way" 70; both_free "landing, file in the way" 70
    mv "$R/keep.local" "$G/keep"
    land "$R" 70
    assert_eq "moved away: it lands" "LANDED:$S_SRC" "$OUT"
    finish 70

    # The sync, as a real merge.
    ready_family "$R" 71
    commit_file "$R" sync.local main
    echo mine > "$W/sync.local"
    sync_int "$R" 71
    assert_eq "sync: an ignored file in the way" "WOULD_OVERWRITE:sync.local" "$OUT"
    assert_eq "sync: its bytes are unchanged" "mine" "$(cat "$W/sync.local")"
    assert_eq "sync refused: the mutex is free" "FREE" "$(mutex "$R")"
    git -C "$W" merge -q --no-edit --no-overwrite-ignore main
    assert_eq "control: --no-overwrite-ignore alone loses it in a real merge" "main" "$(cat "$W/sync.local")"

    ready_family "$R" 72
    commit_file "$R" data file
    mkdir "$W/data"; echo mine > "$W/data/x.local"
    sync_int "$R" 72
    assert_eq "sync: a directory with an ignored file becomes a file" "WOULD_OVERWRITE:data/x.local" "$OUT"
    assert_eq "sync: that file is unchanged" "mine" "$(cat "$W/data/x.local")"
    rm "$W/data/x.local"; rmdir "$W/data"
    commit_file "$R" cfg.local/a.txt file
    echo mine > "$W/cfg.local"
    sync_int "$R" 72
    assert_eq "sync: an ignored file where a directory is needed" "WOULD_OVERWRITE:cfg.local" "$OUT"
    assert_eq "sync: that file too is unchanged" "mine" "$(cat "$W/cfg.local")"
    mv "$W/cfg.local" "$G/cfg"
    sync_int "$R" 72
    assert_contains "moved away: the sync works" "MERGE_OK:" "$OUT"
    rel 72

    # Names that mean something to a shell or to git are ordinary file names.
    printf '/-\n/@\n' >> "$R/.gitignore"; git -C "$R" commit -qam "ignore odd names"
    ready_family "$R" 73
    printf 'main\n' > "$R/-"; git -C "$R" add -f -- ./-; git -C "$R" commit -qm "a file named -"
    echo mine > "$W/-"
    sync_int "$R" 73
    assert_eq "sync: an ignored file named -" "WOULD_OVERWRITE:-" "$OUT"
    assert_eq "sync: its bytes are unchanged" "mine" "$(cat "$W/-")"
    rel 73
    git -C "$R" rm -q -- ./-
    mkdir "$R/-" "$R/@"; echo main > "$R/-/a"; echo main > "$R/@/b"
    git -C "$R" add -f -- ./- ./@; git -C "$R" commit -qm "directories named - and @"
    sync_int "$R" 73
    assert_eq "sync: an ignored file named - where a directory is needed" "WOULD_OVERWRITE:-" "$OUT"
    assert_eq "sync: that file is unchanged" "mine" "$(cat "$W/-")"
    mv "$W/-" "$G/dash"; echo mine > "$W/@"
    sync_int "$R" 73
    assert_eq "sync: the same for @" "WOULD_OVERWRITE:@" "$OUT"
    assert_eq "sync: and that one is unchanged" "mine" "$(cat "$W/@")"
    rel 73

    # The check computes the merge first, then git merges. Both must be about the same
    # two commits, whatever other sessions commit in between: a git that runs $G/late
    # once, right after the subcommand named in $G/after.
    local h real_git; real_git="$(command -v git)"
    mkdir -p "$G/shim"
    printf '%s\n' '#!/usr/bin/env bash' "\"$real_git\" \"\$@\"; rc=\$?" \
        "if [[ \" \$* \" == *\" \$(cat '$G/after') \"* && -f '$G/late' ]]; then" \
        "    mv '$G/late' '$G/late.ran'; PATH=\"\${PATH#*:}\" bash '$G/late.ran' >/dev/null 2>&1" \
        "fi; exit \$rc" > "$G/shim/git"
    chmod +x "$G/shim/git"
    sync_with_late() {  # <N> <git subcommand>; $G/late holds the commands
        echo "$2" > "$G/after"
        export AIT_TEST_BEFORE_BROKER="PATH='$G/shim':\$PATH"
        sync_int "$R" "$1"
        unset AIT_TEST_BEFORE_BROKER
        check "t$1: the late commands ran" test -f "$G/late.ran"
        rm -f "$G/late.ran"
    }
    ready_family "$R" 74
    commit_file "$R" first74.txt main
    echo mine > "$W/late74.local"
    echo "cd '$R' && echo main > late74.local && git add -f late74.local && git commit -qm late" > "$G/late"
    sync_with_late 74 merge-tree
    assert_contains "target moved during the check: the checked commit is merged" "MERGE_OK:" "$OUT"
    assert_eq "target moved during the check: the local file is unchanged" "mine" "$(cat "$W/late74.local")"
    assert_eq "target moved during the check: exactly that commit came in" \
        "$(tip "$R" main~1)" "$(git -C "$R" rev-parse 'feat/i74^2')"
    rel 74
    status_of "$R" 74
    assert_contains "target moved during the check: another round is due" "TARGET_IN_INTEGRATION:no" "$OUT"
    sync_int "$R" 74
    assert_eq "the next sync sees the file" "WOULD_OVERWRITE:late74.local" "$OUT"
    assert_eq "... and leaves it" "mine" "$(cat "$W/late74.local")"

    # The other side: the integration branch stops tracking a file that the target
    # changed, and it stays there as a local one.
    commit_file "$R" own75.local base
    ready_family "$R" 75
    commit_file "$R" own75.local main
    echo "cd '$W' && git rm -q --cached own75.local && git commit -qm untrack && echo mine > own75.local" > "$G/late"
    sync_with_late 75 diff-tree
    assert_contains "branch moved during the check: refused" "WOULD_OVERWRITE:(not checked" "$OUT"
    assert_eq "branch moved during the check: the local file is unchanged" "mine" "$(cat "$W/own75.local")"
    assert_eq "branch moved during the check: the mutex is free" "FREE" "$(mutex "$R")"
    sync_int "$R" 75
    assert_eq "the next sync sees that file too" "WOULD_OVERWRITE:own75.local" "$OUT"
    assert_eq "... and leaves it too" "mine" "$(cat "$W/own75.local")"

    # A file and a directory of one name: git writes the file under a new name, made
    # from the name of its side.
    printf '%s\n' '*~*' >> "$R/.gitignore"; git -C "$R" commit -qam "ignore names with ~"
    ready_family "$R" 76
    commit_file "$W" both76 branch
    commit_file "$R" both76/a.txt main
    echo mine > "$W/both76~HEAD"
    sync_int "$R" 76
    assert_eq "sync: an ignored file where git puts our side" "WOULD_OVERWRITE:both76~HEAD" "$OUT"
    assert_eq "sync: that one is unchanged" "mine" "$(cat "$W/both76~HEAD")"
    ready_family "$R" 77
    commit_file "$W" both77/a.txt branch
    commit_file "$R" both77 main
    h="$(tip "$R" main)"
    echo mine > "$W/both77~$h"
    sync_int "$R" 77
    assert_eq "sync: an ignored file where git puts the other side" "WOULD_OVERWRITE:both77~$h" "$OUT"
    assert_eq "sync: that one is unchanged too" "mine" "$(cat "$W/both77~$h")"
    mv "$W/both77~$h" "$G/both77"
    sync_int "$R" 77
    assert_contains "control: git does put it there" "both77~$h" "$OUT"
    brk "$R" abort 77
}

# --- the mutex after a failed or unrecorded landing ----------------------------------------------------------

t_mutex() {
    local cmd
    ready_family "$R" 80
    approve "$R" 80
    # The merge writes the files, then cannot move the branch.
    export AIT_MERGE_BROKER_HOOK=': > .git/refs/heads/main.lock'
    land "$R" 80
    unset AIT_MERGE_BROKER_HOOK
    assert_contains "failed after the checkout" "NOT_LANDED:MERGE_FAILED:" "$OUT"
    check "failed after the checkout: held" held_by 80
    no_record "failed after the checkout" 80
    rm -f "$R/.git/refs/heads/main.lock"
    brk "$R" abort 80
    assert_contains "abort does not guess" "ABORT_UNSAFE:" "$OUT"
    check "still held after that abort" held_by 80
    # The documented ladder: a dry run, then the command it prints, once the session is gone.
    int_stop_anchor "$S1"
    export AIT_AGENT_PID="$S2"
    brk "$R" force-release
    cmd="$(printf '%s\n%s\n' "$OUT" "$ERR" | sed -n 's/^.*\(\.\/\.aitask-scripts\/aitask_merge_task\.sh force-release .*--expect .*\)$/\1/p' | head -n 1)"
    check "the dry run prints a command" test -n "$cmd"
    ( cd "$R" && eval "$cmd" ) >"$G/force" 2>&1
    assert_contains "that command releases" "FORCE_RELEASED" "$(cat "$G/force")"
    assert_eq "... and leaves a clean checkout" "" "$(git -C "$R" status --porcelain -uno)"
    others_can_merge "after the recovery" "$R"

    # Landed, but the record cannot be committed.
    ready_family "$R" 81
    approve "$R" 81
    export AIT_TEST_BEFORE_UPDATE='case " $* " in *" landed "*) exit 1 ;; esac'
    land "$R" 81
    unset AIT_TEST_BEFORE_UPDATE
    assert_eq "landed, unrecorded" "LANDED_UNRECORDED:$S_SRC" "$OUT"
    check "landed, unrecorded: held" held_by 81
    assert_eq "landed, unrecorded: it is on the target" "$S_SRC" "$(tip "$R" main)"
    run_int "$R" landing-check 81
    assert_eq "an intent is not a landing" "NOT_LANDED:feat/i81|main|intent" "$OUT"
    run_int "$R" reconcile 81
    assert_eq "reconcile promotes it, mutex held or not" "RECONCILED:promoted" "$OUT"
    check "... and does not release" held_by 81
    assert_contains "now recorded" "landed $S_SRC" "$(landing_line "$R" 81 HEAD)"
    run_int "$R" reconcile 81
    assert_eq "settling it twice is fine" "RECONCILED:landed" "$OUT"
    finish 81
    others_can_merge "after the promoted landing" "$R"

    # The record reached the file, but not its commit.
    ready_family "$R" 83
    approve "$R" 83
    export AIT_TEST_BEFORE_UPDATE='case " $* " in *" landed "*) "$(dirname "$0")/aitask_update.real.sh" "${@/#--commit/--silent}"; exit 1 ;; esac'
    land "$R" 83
    assert_eq "record written, not committed" "LANDED_UNRECORDED:$S_SRC" "$OUT"
    assert_contains "... the file says landed" "landed $S_SRC" "$(landing_line "$R" 83)"
    assert_contains "... the last commit still says intent" "intent $S_SRC" "$(landing_line "$R" 83 HEAD)"
    run_int "$R" reconcile 83
    assert_eq "it still cannot be committed: said so" "REFUSED RECORD_NOT_COMMITTED 1" "$OUT $RC"
    unset AIT_TEST_BEFORE_UPDATE
    status_of "$R" 83
    assert_eq "the next pick reads" "LANDED" "$S_NEXT"
    run_int "$R" reconcile 83
    assert_eq "reconcile commits it" "RECONCILED:landed" "$OUT"
    assert_contains "... before anything is removed" "landed $S_SRC" "$(landing_line "$R" 83 HEAD)"
    check "... the worktree is still there" test -d "$W"
    echo "a note" >> "$R/aitasks/t83_p83.md"
    run_int "$R" reconcile 83
    assert_eq "a committed record needs no clean task file" "RECONCILED:landed" "$OUT"
    data_commit "$R"
    brk "$R" cleanup 83 t83_p83 --task-complete --branch feat/i83
    assert_eq "then the cleanup" "CLEANED" "$OUT"
    finish 83

    # Uncommitted edits: in the main checkout, and in the parent's own task file.
    ready_family "$R" 82
    approve "$R" 82
    echo edit >> "$R/README.md"
    land "$R" 82
    assert_eq "a dirty main checkout" "NOT_LANDED:DIRTY_TREE:1" "$OUT"
    no_record "a dirty main checkout" 82; both_free "a dirty main checkout" 82
    git -C "$R" checkout -q -- README.md
    echo "a note" >> "$R/aitasks/t82_p82.md"
    land "$R" 82
    assert_eq "edits in the task file are not swept along" "REFUSED TASK_FILE_EDITED aitasks/t82_p82.md" "$OUT"
    assert_eq "... they are untouched" "a note" "$(tail -n 1 "$R/aitasks/t82_p82.md")"
    data_commit "$R"
    # What the framework itself leaves for the next commit is no reason to refuse; an
    # edit beside it still is.
    ( cd "$R" && ./.aitask-scripts/aitask_gate.sh append 82 g_t pass type=machine ) >/dev/null
    check "a gate record is not committed yet" bash -c "[[ -n \"\$(git -C '$R/.aitask-data' status --porcelain)\" ]]"
    sed -i.bak 's/^a note$/a changed note/' "$R/aitasks/t82_p82.md"; rm -f "$R/aitasks/t82_p82.md.bak"
    land "$R" 82
    assert_eq "an edit above a new gate record" "REFUSED TASK_FILE_EDITED aitasks/t82_p82.md" "$OUT"
    sed -i.bak 's/^a changed note$/a note/' "$R/aitasks/t82_p82.md"; rm -f "$R/aitasks/t82_p82.md.bak"
    echo "written below the ledger" >> "$R/aitasks/t82_p82.md"
    land "$R" 82
    assert_eq "an edit inside the ledger section" "REFUSED TASK_FILE_EDITED aitasks/t82_p82.md" "$OUT"
    sed -i.bak '$d' "$R/aitasks/t82_p82.md"; rm -f "$R/aitasks/t82_p82.md.bak"
    # An earlier merge of this parent that nobody settled.
    sync_int "$R" 82
    land "$R" 82
    assert_eq "a reservation this parent holds" "REFUSED RESERVATION_HELD" "$OUT"
    check "... is neither used nor released" held_by 82
    rel 82
    land "$R" 82
    assert_eq "and then it lands, gate record and all" "LANDED:$S_SRC" "$OUT"
    assert_contains "the gate record was committed with it" "gate:g_t" \
        "$(git -C "$R/.aitask-data" show HEAD:aitasks/t82_p82.md)"
    finish 82
}

# --- children while a parent lands ------------------------------------------------------------------------------

# waits_for_lock <pid> - the process or one of its children sleeps in the lock's retry loop.
waits_for_lock() {
    local i p kids
    for (( i = 0; i < 160; i++ )); do
        kids="$1"
        while [[ -n "$kids" ]]; do
            kids="$(for p in $kids; do pgrep -P "$p"; done | tr '\n' ' ')"
            kids="${kids% }"
            for p in $kids; do
                [[ "$(ps -o args= -p "$p" 2>/dev/null)" != "sleep 0.5" ]] || return 0
            done
        done
        kill -0 "$1" 2>/dev/null || return 1
        sleep 0.05
    done
    return 1
}

t_children() {
    local draft p1 p2 p3 lp list
    ready_family "$R" 90
    approve "$R" 90
    printf -- '- [ ] look at it\n' > "$G/items"
    draft="$(cd "$W" && ./.aitask-scripts/aitask_create.sh --batch --silent --parent 90 --name draft --desc d --type feature)"
    list="$(ls "$R/aitasks/t90" 2>/dev/null)"
    export AIT_INTEGRATION_LAND_HOOK=": > '$G/landed'; for (( i = 0; i < 400; i++ )); do [[ -e '$G/go' ]] && break; sleep 0.05; done"
    ( cd "$R" && exec ./.aitask-scripts/aitask_integration.sh final-land 90 --declaration "$A_DECL" \
        --children "$A_KIDS" --approved "$A_SHA" --source "$S_SRC" --target-tip "$S_TGT" ) >"$G/land" 2>/dev/null &
    lp=$!
    unset AIT_INTEGRATION_LAND_HOOK
    check "the landing reached the pause" wait_file "$G/landed"
    ( cd "$W" && exec ./.aitask-scripts/aitask_create.sh --batch --commit --parent 90 --name late --desc d --type feature ) >"$G/c1" 2>&1 &
    p1=$!
    ( cd "$W" && exec ./.aitask-scripts/aitask_create.sh --batch --finalize "$(basename "$draft")" ) >"$G/c2" 2>&1 &
    p2=$!
    ( cd "$W" && exec ./.aitask-scripts/aitask_create_manual_verification.sh --name check --verifies 90_1 --items "$G/items" --parent 90 ) >"$G/c3" 2>&1 &
    p3=$!
    check "batch creation waits for the landing" waits_for_lock "$p1"
    check "finalizing a draft waits for the landing" waits_for_lock "$p2"
    check "the manual-verification seeder waits for the landing" waits_for_lock "$p3"
    : > "$G/go"
    wait "$lp"
    assert_eq "the landing finished" "LANDED:$S_SRC" "$(cat "$G/land")"
    for draft in "$p1 c1 batch creation" "$p2 c2 finalize" "$p3 c3 the seeder"; do
        RC=0; wait "${draft%% *}" || RC=$?
        draft="${draft#* }"
        check "${draft#* }: refused" test "$RC" -ne 0
        assert_contains "${draft#* }: says why" "has already landed. Create a standalone task" "$(cat "$G/${draft%% *}")"
    done
    assert_eq "no child file was written" "$list" "$(ls "$R/aitasks/t90" 2>/dev/null)"
    assert_not_contains "the parent lists none" "children_to_implement: [t" "$(cat "$R/aitasks/t90_p90.md")"
    check "the child lock is free" child_lock_free 90
    finish 90

    # An undeclared parent, and the preview off, are asked nothing.
    parent "$R" 91 plain; data_commit "$R"
    mk_child 91 "an ordinary child"
    assert_eq "an undeclared parent still takes children" "0" "$RC"
    ( unset AIT_INTEGRATION_PREVIEW; mk_child 90 "preview off"; assert_eq "preview off: as today" "0" "$RC" )
}

# --- a landing that outlives its final-land ------------------------------------------------------------------------

t_outlive() {
    local lp m0
    # start_land <N> - final-land in the background; LP is its own process.
    start_land() {
        ( cd "$R" && exec ./.aitask-scripts/aitask_integration.sh final-land "$1" --declaration "$A_DECL" \
            --children "$A_KIDS" --approved "$A_SHA" --source "$S_SRC" --target-tip "$S_TGT" ) >/dev/null 2>&1 &
        lp=$!
    }
    kill_land() { kill -KILL "$lp"; wait "$lp" 2>/dev/null; check "$1: final-land is dead" bash -c "! kill -0 $lp 2>/dev/null"; }
    # The wrapper runs the real `begin` itself: the answer's reader is dead by then.
    export AIT_TEST_BEFORE_BROKER="if [[ \"\$1\" == begin && \"\$*\" == *--child-lock* ]]; then
        : > '$G/before'
        if [[ -e '$G/hold_before' ]]; then until [[ -e '$G/go' ]]; do sleep 0.05; done; fi
        \"\$(dirname \"\${BASH_SOURCE[0]}\")/aitask_merge_task.real.sh\" \"\$@\" > '$G/answer.tmp' 2>'$G/broker_err'
        mv '$G/answer.tmp' '$G/answer'; exit 0; fi"
    reset_flags() { rm -f "$G/before" "$G/go" "$G/answer" "$G/hold_before" "$G/in_hook"; }

    # Reclaimed first: the broker starts after its caller died and a child came in.
    ready_family "$R" 100
    approve "$R" 100
    m0="$(tip "$R" main)"
    reset_flags; : > "$G/hold_before"
    start_land 100
    check "reclaimed first: the broker is about to start" wait_file "$G/before"
    kill_land "reclaimed first"
    mk_child 100 "late child"
    assert_eq "reclaimed first: the child is admitted" "0" "$RC"
    no_record "reclaimed first" 100
    : > "$G/go"
    check "reclaimed first: the broker answered" wait_file "$G/answer"
    assert_eq "reclaimed first: it lands nothing" "CHILD_LOCK_LOST" "$(cat "$G/answer")"
    assert_eq "reclaimed first: target unmoved" "$m0" "$(tip "$R" main)"
    assert_eq "reclaimed first: checkout unchanged" "" "$(git -C "$R" status --porcelain -uno)"
    assert_eq "reclaimed first: mutex free" "FREE" "$(mutex "$R")"

    # Broker first: it has checked the token and is about to merge.
    ready_family "$R" 101
    approve "$R" 101
    reset_flags
    export AIT_MERGE_BROKER_HOOK=": > '$G/in_hook'; until [[ -e '$G/go' ]]; do sleep 0.05; done"
    start_land 101
    check "broker first: it holds the mutex" wait_file "$G/in_hook"
    kill_land "broker first"
    mk_child 101 "late child"
    check "broker first: the child is refused" test "$RC" -ne 0
    assert_contains "broker first: says why" "may still be in progress (REFUSED MERGE_IN_PROGRESS HELD:101|" "$ERR"
    assert_contains "broker first: and what to do" "/aitask-pick 101" "$ERR"
    assert_contains "broker first: the intent is unchanged" "intent $S_SRC" "$(landing_line "$R" 101 HEAD)"
    check "broker first: the child lock is free again" child_lock_free 101
    : > "$G/go"
    check "broker first: the broker answered" wait_file "$G/answer"
    assert_eq "broker first: it lands" "MERGE_OK:$S_SRC" "$(cat "$G/answer")"
    mk_child 101 "late child"
    check "broker first: the next child is refused too" test "$RC" -ne 0
    assert_contains "broker first: as landed" "has already landed" "$ERR"
    assert_contains "broker first: the record was completed" "landed $S_SRC" "$(landing_line "$R" 101 HEAD)"
    finish 101

    # The same, but the merge fails.
    ready_family "$R" 102
    approve "$R" 102
    reset_flags
    export AIT_MERGE_BROKER_HOOK="$AIT_MERGE_BROKER_HOOK; : > .git/index.lock"
    start_land 102
    check "failing: the broker holds the mutex" wait_file "$G/in_hook"
    kill_land "failing"
    : > "$G/go"
    check "failing: the broker answered" wait_file "$G/answer"
    unset AIT_MERGE_BROKER_HOOK
    assert_contains "failing: the merge failed" "MERGE_FAILED:" "$(cat "$G/answer")"
    rm -f "$R/.git/index.lock"
    mk_child 102 "late child"
    assert_contains "failing: refused while the mutex is held" "MERGE_IN_PROGRESS" "$ERR"
    brk "$R" abort 102
    assert_eq "failing: abort releases" "RELEASED_NO_MERGE" "$OUT"
    mk_child 102 "late child"
    assert_eq "failing: then the child is admitted" "0" "$RC"
    no_record "failing" 102
    unset AIT_TEST_BEFORE_BROKER

    # The owner token, straight at the broker.
    ready_family "$R" 103
    status_of "$R" 103
    m0="$(tip "$R" main)"
    landing_begin() { brk "$R" begin 103 main feat/i103 --expect-source "$S_SRC" --expect-target "$S_TGT" --child-lock "$1"; }
    lost() {
        assert_eq "$1: nothing lands" "CHILD_LOCK_LOST $m0" "$OUT $(tip "$R" main)"
        assert_eq "$1: mutex free" "FREE" "$(mutex "$R")"
    }
    landing_begin tok; lost "no child lock"
    mkdir "$AITASKS_LOCK_DIR/child_103"
    landing_begin tok; lost "no owner file"
    echo other > "$AITASKS_LOCK_DIR/child_103/owner"
    landing_begin tok; lost "another owner"
    if [[ "$(id -u)" -ne 0 ]]; then
        echo tok > "$AITASKS_LOCK_DIR/child_103/owner"; chmod 000 "$AITASKS_LOCK_DIR/child_103/owner"
        landing_begin tok; lost "unreadable owner"
        chmod 644 "$AITASKS_LOCK_DIR/child_103/owner"
    fi
    echo tok > "$AITASKS_LOCK_DIR/child_103/owner"
    sync_int "$R" 103
    landing_begin tok
    assert_eq "a newer reservation of this parent: refused" "2" "$RC"
    assert_eq "... without a verdict" "" "$OUT"
    check "... and still held" held_by 103
    rel 103
    git -C "$R" branch aitask/nothing main
    brk "$R" begin 103 main aitask/nothing
    landing_begin tok
    assert_eq "a newer reservation in the main checkout: refused" "2 $m0" "$RC $(tip "$R" main)"
    check "... that one is still held too" held_by 103
    finish 103
    run_int "$R" reconcile 103 --child-lock wrong
    assert_eq "without a record nothing is compared" "RECONCILED:none" "$OUT"
    landing_begin tok
    assert_eq "control: with the right owner it lands" "MERGE_OK:$S_SRC" "$OUT"
    finish 103
    rm "$AITASKS_LOCK_DIR/child_103/owner"; rmdir "$AITASKS_LOCK_DIR/child_103"

    # Half a landing is a usage error, before the mutex.
    brk "$R" begin 103 main feat/i103 --expect-source "$S_SRC"
    assert_eq "one landing option alone: exit 2" "2 FREE" "$RC $(mutex "$R")"
}

# --- recovery from another session ------------------------------------------------------------------------------------

t_recovery() {
    local m1
    # The session dies between the landing and its record.
    ready_family "$R" 110
    approve "$R" 110
    export AIT_INTEGRATION_LAND_HOOK='kill -KILL $$'
    land "$R" 110
    unset AIT_INTEGRATION_LAND_HOOK
    assert_eq "killed: no answer" "" "$OUT"
    m1="$(tip "$R" main)"
    assert_eq "killed: it had landed" "$S_SRC" "$m1"
    int_stop_anchor "$S1"
    export AIT_AGENT_PID="$S2"
    ait archive 110
    assert_eq "an intent does not complete the parent" "2" "$RC"
    assert_contains "... and says so" "INTEGRATION_NOT_LANDED:feat/i110|main" "$OUT"
    run_int "$R" reconcile 110
    assert_eq "another session promotes it" "RECONCILED:promoted" "$OUT"
    assert_eq "without a second merge" "$m1" "$(tip "$R" main)"
    recover() { brk "$R" recover-cleanup "$1" "t$1_p$1" --branch "feat/i$1" --landed "$S_SRC" --target main; }
    recover 110
    assert_eq "cleaned up from another session" "CLEANED" "$OUT"
    check "the worktree is gone" test ! -e "$W"
    check "the branch is gone" bash -c "! git -C '$R' show-ref --verify --quiet refs/heads/feat/i110"
    recover 110
    assert_eq "nothing left to remove is fine" "CLEANED FREE" "$OUT $(mutex "$R")"
    ait archive 110
    assert_eq "the parent archives" "0" "$RC"
    check "... into the archive" test -f "$R/aitasks/archived/t110_p110.md"
    check "... and its empty child directory is gone" test ! -e "$R/aitasks/t110"

    # An intent whose merge never happened.
    ready_family "$R" 111
    approve "$R" 111
    m1="$(tip "$R" main)"
    export AIT_TEST_BEFORE_BROKER='[[ "$1" != begin ]] || exit 1'
    land "$R" 111
    unset AIT_TEST_BEFORE_BROKER
    assert_eq "no verdict: said so" "NOT_LANDED:NO_VERDICT:1" "$OUT"
    assert_contains "no verdict: the intent stays" "intent $S_SRC" "$(landing_line "$R" 111 HEAD)"
    mk_child 111 "late child"
    assert_eq "not landed: the child is admitted" "0" "$RC"
    no_record "not landed" 111
    assert_eq "not landed: target unmoved" "$m1" "$(tip "$R" main)"

    # recover-cleanup never removes unlanded work, nor waits behind a live holder.
    ready_family "$R" 112
    approve "$R" 112
    recover 112
    assert_eq "not landed: nothing is removed" "CLEANUP_UNLANDED_COMMITS:1 FREE" "$OUT $(mutex "$R")"
    check "not landed: the worktree is there" test -d "$W"
    land "$R" 112
    AIT_AGENT_PID="$S2" finish 112
    git -C "$W" commit -q --allow-empty -m "after the landing"
    recover 112
    assert_eq "a commit after the landing: nothing is removed" "CLEANUP_UNLANDED_COMMITS:1" "$OUT"
    git -C "$W" reset -q --hard HEAD~1
    int_anchor S3
    git -C "$R" branch aitask/busy main
    AIT_AGENT_PID="$S3" brk "$R" begin 9996 main aitask/busy
    recover 112
    assert_contains "a live holder" "BUSY:9996:" "$OUT"
    check "... keeps its reservation" held_by 9996
    AIT_AGENT_PID="$S3" finish 9996
    recover 112
    assert_eq "then it cleans up" "CLEANED" "$OUT"

    # The broker merges, but its answer is lost: the same session settles it.
    ready_family "$R" 114
    approve "$R" 114
    export AIT_TEST_BEFORE_BROKER='if [[ "$1" == begin ]]; then "$(dirname "$0")/aitask_merge_task.real.sh" "$@" >/dev/null 2>&1; exit 1; fi'
    land "$R" 114
    unset AIT_TEST_BEFORE_BROKER
    assert_eq "answer lost: said so" "NOT_LANDED:NO_VERDICT:1" "$OUT"
    rel 114 --stop
    assert_eq "answer lost: the landing's reservation is not let go by itself" "LANDING_HELD 1" "$OUT $RC"
    run_int "$R" reconcile 114
    assert_eq "answer lost: reconcile finds the landing" "RECONCILED:promoted" "$OUT"
    brk "$R" cleanup 114 t114_p114 --task-complete --branch feat/i114
    assert_eq "answer lost: cleaned up" "CLEANED" "$OUT"
    finish 114
    assert_eq "answer lost: and released" "RELEASED" "$OUT"

    # The record says landed, but the target of this clone is behind. The answer is the
    # same as for later commits, so the evidence has to tell them apart.
    ready_family "$R" 115
    approve "$R" 115
    m1="$(tip "$R" main)"
    land "$R" 115
    finish 115
    git -C "$R" reset -q --hard "$m1"
    run_int "$R" reconcile 115
    assert_eq "stale target: the record is settled" "RECONCILED:landed" "$OUT"
    recover 115
    assert_eq "stale target: nothing is removed" "CLEANUP_UNLANDED_COMMITS:1" "$OUT"
    assert_eq "stale target: the branch has nothing beyond the landing" "$S_SRC" "$(tip "$R" feat/i115)"
    run_int "$R" final-status 115
    assert_contains "stale target: the evidence says so" "LANDING_IN_TARGET:no" "$OUT"
    ait archive 115
    assert_eq "stale target: not archived" "2" "$RC"
    assert_contains "stale target: the archive names the way out" "ring 'main' up to date" "$OUT $ERR"
    git -C "$R" merge -q --ff-only "$S_SRC"
    git -C "$W" commit -q --allow-empty -m "after the landing"
    recover 115
    assert_eq "later commit: the same answer" "CLEANUP_UNLANDED_COMMITS:1" "$OUT"
    run_int "$R" final-status 115
    assert_contains "later commit: other evidence" "LANDING_IN_TARGET:yes" "$OUT"
    git -C "$W" reset -q --hard HEAD~1
    recover 115
    assert_eq "up to date, nothing extra: cleaned up" "CLEANED" "$OUT"

    # Landed in another clone: not decided here.
    ready_family "$R" 113
    approve "$R" 113
    export AIT_TEST_BEFORE_BROKER='[[ "$1" != begin ]] || exit 1'
    land "$R" 113
    unset AIT_TEST_BEFORE_BROKER
    git -C "$R" remote add origin "$G/nowhere"
    git -C "$R" update-ref refs/remotes/origin/main "$S_SRC"
    run_int "$R" reconcile 113
    assert_eq "on the remote target only" "REFUSED LANDED_ON_REMOTE origin/main 1" "$OUT $RC"
    assert_contains "... the record is unchanged" "intent $S_SRC" "$(landing_line "$R" 113 HEAD)"
    git -C "$R" merge -q --ff-only origin/main
    run_int "$R" reconcile 113
    assert_eq "brought up to date: promoted" "RECONCILED:promoted" "$OUT"
}

# --- completing the parent ----------------------------------------------------------------------------------------------

t_archival() {
    local before h args cmd W0
    pdecl "$R" 120 p120 topic/long-lived main main "children_to_implement: [t120_1, t120_2]"
    child "$R" 120 1 Implementing; child "$R" 120 2 Implementing
    data_commit "$R"
    run_int "$R" ensure 120
    W="$R/aiwork/t120_p120" B="topic/long-lived"
    commit_file "$W" a.txt a "feature: a (t120_1)"
    ait archive 120_1
    assert_eq "first child: exit 0" "0" "$RC"
    assert_not_contains "first child: nothing pending yet" "PARENT_INTEGRATION_PENDING" "$OUT"
    ait archive --dry-run 120_2
    assert_contains "last child, dry run" "PARENT_INTEGRATION_PENDING:120|topic/long-lived|main" "$OUT"
    ait archive 120_2
    assert_eq "last child: exit 0" "0" "$RC"
    assert_contains "last child: the parent is left to its final merge" \
        "PARENT_INTEGRATION_PENDING:120|topic/long-lived|main" "$OUT"
    assert_not_contains "last child: the parent is not archived" "PARENT_ARCHIVED" "$OUT"
    check "last child: the parent is still active" test -f "$R/aitasks/t120_p120.md"

    before="$(cat "$R/aitasks/t120_p120.md")"; h="$(data_head)"
    for args in "" --dry-run --validate-only --ignore-gates --superseded --obsolete; do
        ait archive $args 120
        assert_eq "archive $args before landing: exit 2" "2" "$RC"
        assert_contains "archive $args before landing: says so" "INTEGRATION_NOT_LANDED:topic/long-lived|main" "$OUT"
        assert_contains "archive $args before landing: names the way" "/aitask-pick 120" "$ERR"
    done
    ait update --batch 120 --status Done
    assert_eq "--status Done before landing: exit 2" "2" "$RC"
    assert_contains "--status Done before landing: says so" "INTEGRATION_NOT_LANDED:topic/long-lived|main" "$OUT"
    assert_eq "nothing was written" "$before" "$(cat "$R/aitasks/t120_p120.md")"
    assert_eq "nothing was committed" "$h" "$(data_head)"

    approve "$R" 120
    assert_eq "ready" "READY" "$S_NEXT"
    assert_eq "both children are named" "120_1,120_2" "$A_KIDS"
    land "$R" 120
    assert_eq "a branch with a name of its own lands" "LANDED:$S_SRC" "$OUT"
    brk "$R" cleanup 120 t120_p120 --task-complete --branch topic/long-lived
    assert_eq "cleaned up under the landing's reservation" "CLEANED" "$OUT"
    finish 120
    ait archive 120
    assert_eq "after the landing: archived" "0" "$RC"
    check "the parent is in the archive" test -f "$R/aitasks/archived/t120_p120.md"
    assert_eq "the work is on the target" "a" "$(cat "$R/a.txt")"

    # One call that declares and completes: what counts is the task it would leave.
    local decl=(--integration-branch feat/i126 --integration-base main --integration-target main)
    pdecl "$R" 126 p126 "" "" ""; sed -i.bak '/^integration_/d' "$R/aitasks/t126_p126.md"; rm -f "$R/aitasks/t126_p126.md.bak"
    data_commit "$R"
    before="$(cat "$R/aitasks/t126_p126.md")"; h="$(data_head)"
    ait update --batch 126 --status Done "${decl[@]}" --commit
    assert_eq "declare and complete in one call: exit 2" "2" "$RC"
    assert_contains "declare and complete in one call: says so" "INTEGRATION_NOT_LANDED:feat/i126|main" "$OUT"
    assert_eq "declare and complete in one call: nothing written" "$before" "$(cat "$R/aitasks/t126_p126.md")"
    assert_eq "declare and complete in one call: nothing committed" "$h" "$(data_head)"
    ait update --batch 126 --status Done --commit
    assert_eq "without a declaration it completes" "0" "$RC"
    ait update --batch 126 "${decl[@]}" --commit
    assert_eq "declaring a parent that is Done: exit 2" "2" "$RC"
    ready_family "$R" 127
    ait update --batch 127 --status Done --commit \
        --integration-landing "landed $(tip "$R" feat/i127) @ 2026-01-01 10:00 on feat/i127 into main"
    assert_eq "a landing record in the same call proves nothing: exit 2" "2" "$RC"
    assert_eq "... and is not written" "" "$(landing_line "$R" 127)"
    ait update --batch 127 --status Done --commit --integration-branch "" --integration-base "" --integration-target ""
    assert_eq "removing the declaration and completing in one call" "0" "$RC"

    # Abandoned work: the command the refusal prints.
    ready_family "$R" 121
    ait archive 121
    cmd="$(sed -n 's/^ *\(\.\/\.aitask-scripts\/aitask_update\.sh .*\)$/\1/p' <<<"$ERR")"
    check "the refusal prints a command" test -n "$cmd"
    ( cd "$R" && eval "$cmd" ) >/dev/null 2>&1
    ait archive --superseded 121
    assert_eq "the printed command lets the parent be closed" "0" "$RC"
    check "the branch is kept" ref_exists "$R" feat/i121

    # Recorded as landed, but not on this clone's target.
    ready_family "$R" 122
    approve "$R" 122; land "$R" 122; finish 122
    git -C "$R" reset -q --hard "$S_TGT"
    ait archive 122
    assert_eq "landed elsewhere: exit 2" "2" "$RC"
    assert_contains "landed elsewhere: says what to do" "Bring 'main' up to date" "$ERR"

    # The declaration cannot be read: refused before the first write.
    pdecl "$R" 123 p123 main main main "children_to_implement: [t123_1]"
    child "$R" 123 1 Implementing; data_commit "$R"
    h="$(data_head)"
    ait archive 123_1
    check "unusable declaration: refused" test "$RC" -ne 0
    assert_eq "unusable declaration: nothing written" "$h " "$(data_head) $(git -C "$R/.aitask-data" status --porcelain)"

    # A split parent has its risk levels only in the plan. Its own gate would block the
    # archive, so the procedure copies them; the command is taken from its text.
    printf 'gates:\n  risk_evaluated:\n    type: machine\n    verifier: aitask-gate-risk\n    max_retries: 0\n    unlocks: []\n' \
        > "$R/aitasks/metadata/gates.yaml"
    ready_family "$R" 125
    sed -i.bak 's/^labels: .*/&\ngates: [risk_evaluated]/' "$R/aitasks/t125_p125.md"; rm -f "$R/aitasks/t125_p125.md.bak"
    printf -- '# P\n\n## Risk\n\n### Code-health risk: low\n- None identified.\n\n### Goal-achievement risk: medium\n- Something\n' \
        > "$R/aiplans/p125_p125.md"
    data_commit "$R"
    gates125() { ( cd "$W" && ./.aitask-scripts/aitask_run_gates.sh run 125 --fresh-attempt 2>/dev/null ) | tail -n 1; }
    ready125() { ( cd "$R" && ./.aitask-scripts/aitask_gate.sh archive-ready 125 2>/dev/null ); }
    assert_contains "without the levels its gate fails" "|verdict=fail|" "$(gates125)"
    assert_eq "... and would block the archive" "BLOCKED:risk_evaluated" "$(ready125)"
    cmd="$(sed -n 's/^ *\(\.\/\.aitask-scripts\/aitask_update\.sh .*--risk-code-health .*\)$/\1/p' \
        "$PROJECT_DIR/.claude/skills/task-workflow/integration-final-merge.md")"
    cmd="${cmd/<parent_id>/125}"
    cmd="${cmd/--risk-code-health <level>/--risk-code-health low}"
    cmd="${cmd/--risk-goal-achievement <level>/--risk-goal-achievement medium}"
    ( cd "$R" && eval "$cmd" ) >/dev/null 2>&1
    assert_eq "the procedure's command writes and commits both levels" "low medium" \
        "$(git -C "$R/.aitask-data" show HEAD:aitasks/t125_p125.md | awk '/^risk_code_health:|^risk_goal_achievement:/ { print $2 }' | xargs)"
    approve "$R" 125
    assert_contains "with them it passes" "|verdict=pass|" "$(gates125)"
    status_of "$R" 125 "$A_SHA"; land "$R" 125; finish 125
    ait archive 125
    assert_eq "and the parent is archived" "0 yes" "$RC $([[ -f "$R/aitasks/archived/t125_p125.md" ]] && echo yes)"

    # Without the preview the same parent is an ordinary one.
    pdecl "$R" 124 p124 feat/i124 main main "children_to_implement: [t124_1]"
    child "$R" 124 1 Implementing; data_commit "$R"
    W0="$(env -u AIT_INTEGRATION_PREVIEW bash -c "cd '$R' && ./.aitask-scripts/aitask_archive.sh 124_1" 2>/dev/null)"
    assert_contains "preview off: the last child archives the parent" "PARENT_ARCHIVED:" "$W0"
    assert_not_contains "preview off: nothing pending" "PARENT_INTEGRATION_PENDING" "$W0"
}

# --- the text the agent follows ------------------------------------------------------------------

# Checks the rendered procedure, then repeats the checks on copies with one defect each.
t_procedure() {
    local py out prof
    py="$(cd "$PROJECT_DIR" && . .aitask-scripts/lib/python_resolve.sh && require_ait_python)"
    for prof in fast default remote; do
        ( cd "$PROJECT_DIR" && "$py" .aitask-scripts/lib/skill_template.py \
            .claude/skills/task-workflow/integration-final-merge.md \
            "aitasks/metadata/profiles/$prof.yaml" claude ) > "$G/$prof.md"
        check "$prof: rendered" test -s "$G/$prof.md"
    done
    ( cd "$PROJECT_DIR" && ./.aitask-scripts/aitask_merge_task.sh --list-verdicts ) > "$G/verdicts"
    cat > "$G/check.py" <<'PY'
import re, sys

LGF, NR = "`### Let go first`", "`### Next round`"
ASK = re.compile(r"AskUserQuestion|record and ask as|begin-procedure|\.sh final-land|as `CHILDREN_CHANGED` in item 7")
BACK = re.compile(r"back to item ([456])|[Tt]hen Step 1\b")
FENCE = re.compile(r"\s*(?:\d+\. +)?```")
OTHER_BACK = re.compile(r"→ (?:item|`### )[ ]?[456]\b")


def sections(text):
    out, name = {}, ""
    fence = False
    for line in text.split("\n"):
        if FENCE.match(line):
            fence = not fence
        if not fence and re.match(r"#{2,3} ", line):
            name = line.lstrip("# ").strip()
        out.setdefault(name, []).append(line)
    return out


def units(lines):
    """Table rows, list items and paragraphs; a code block belongs to what precedes it."""
    got, cur, fence, after_blank = [], [], False, True
    for line in lines:
        t = line.strip()
        if FENCE.match(line):
            if not fence and t[0].isdigit() and cur:
                got.append(" ".join(x.strip() for x in cur))
                cur = []
            fence = not fence
            cur.append(line)
            continue
        if fence:
            cur.append(line)
            continue
        if not t:
            after_blank = True
            continue
        starts = t.startswith("|") or re.match(r"(?:[-*]|\d+\.) ", t) or after_blank
        if starts and cur:
            got.append(" ".join(x.strip() for x in cur))
            cur = []
        cur.append(line)
        after_blank = False
    if cur:
        got.append(" ".join(x.strip() for x in cur))
    return got


def cells(row):
    return [c.strip() for c in row.strip().strip("|").split("|")]


def findings(text, vocab):
    bad = []
    sec = sections(text)
    need = ["Before the claim", "1. Settle what an earlier run left", "2. Is it ready?",
            "4. Approve", "5. Sync", "6. Verify", "7. Land", "8. Clean up and archive",
            "Let go first", "Next round", "Safe stop", "Landing left open", "Stop in flight"]
    for n in need:
        if n not in sec:
            bad.append("SECTION:" + n)
    if bad:
        return bad

    # Nobody is asked, no procedure gate runs and nothing lands before the mutex is let go.
    asked = 0
    for n in ("5. Sync", "6. Verify", "7. Land", "8. Clean up and archive", "Next round", "Safe stop",
              "Landing left open", "Stop in flight"):
        for u in units(sec[n]):
            for m in ASK.finditer(u):
                asked += 1
                if LGF not in u[:m.start()]:
                    bad.append("ASKS_WHILE_HELD:%s:%s" % (n, u[:60]))
    if not any(u.startswith(LGF) for u in units(sec["7. Land"])[:2]):
        bad.append("LAND_LETS_GO_FIRST")
    if asked < 8:
        bad.append("FEW_QUESTIONS:%d" % asked)

    # Every way back is counted, but for the two that repeat nothing.
    free = 0
    for n in ("5. Sync", "6. Verify", "7. Land", "8. Clean up and archive", "Safe stop",
              "Landing left open", "Stop in flight"):
        for u in units(sec[n]):
            if n != "5. Sync" and OTHER_BACK.search(u):
                bad.append("UNCOUNTED_ROUTE:%s:%s" % (n, u[:60]))
            for m in BACK.finditer(u):
                if NR in u[:m.start()]:
                    continue
                if u[m.end():].startswith(" without a new round"):
                    free += 1
                    continue
                bad.append("UNCOUNTED_ROUTE:%s:%s" % (n, u[:60]))
    land = "\n".join(sec["7. Land"])
    if free != 1 or land.count("the landing again") != 1:
        bad.append("FREE_ROUTES:%d" % free)

    # The landing's own reservation is finished only after a landing answer, or when the
    # work is known to have landed.
    settle = [u for u in units(sec["1. Settle what an earlier run left"]) if "`finish" in u]
    if len(settle) != 1 or not settle[0].startswith("- `REFUSED RECORD_NOT_COMMITTED` → the work **has landed**"):
        bad.append("FINISH:1")
    for n in ("5. Sync", "6. Verify", "Let go first",
              "Next round", "Safe stop", "Landing left open", "Stop in flight"):
        if "`finish" in "\n".join(sec[n]) or "merge_task.sh finish" in "\n".join(sec[n]):
            bad.append("FINISH:" + n)

    # Every answer of final-land has a row.
    rows = [cells(u) for u in units(sec["7. Land"]) if u.startswith("|")]
    named = {}
    for r in rows:
        for tok in re.findall(r"`([A-Z_:]+)", r[0]):
            named[tok.rstrip(":")] = r
    answers = ["LANDED", "LANDED_UNRECORDED", "CHILDREN_CHANGED", "DECLARATION_CHANGED",
               "REFUSED", "NO_VERDICT"]
    # Compared under the mutex too, and then given as the same bare name.
    answers += [v for v in vocab["begin"] if v != "MERGE_OK"]
    for a in answers:
        r = named.get(a) or named.get("NOT_LANDED:" + a)
        if r is None:
            bad.append("NO_ROW:" + a)
    for a in ("TARGET_ADVANCED", "SOURCE_CHANGED"):
        r = named.get(a)
        if r is None or "back to item 5" not in r[2]:
            bad.append("KEEPS_APPROVAL:" + a)
    held = {"LANDED", "LANDED_UNRECORDED", "NOT_LANDED:MERGE_FAILED", "NOT_LANDED:RETAINED"}
    for tok, r in named.items():
        if (r[1] == "held") != (tok in held) and tok != "NOT_LANDED":
            bad.append("MUTEX_COLUMN:" + tok)
        if "`finish" in r[2] and tok not in held:
            bad.append("FINISH_ROW:" + tok)

    # A lost or unknown landing answer: settled once, then the run ends. Neither the
    # rows nor the sections they reach may lead back here.
    unknown = [r for r in rows if r[1] == "unknown"]
    if len(unknown) != 2 or named.get("NOT_LANDED:NO_VERDICT") not in unknown:
        bad.append("UNKNOWN_ROWS:%d" % len(unknown))
    for r in rows:
        if (r[1] == "unknown") != r[2].startswith("`### Landing left open`"):
            bad.append("OPEN_LANDING_ROW:" + r[0][:40])
    held_stop = [u for u in units(sec["Safe stop"]) if u.startswith("- `LANDING_HELD`")]
    if len(held_stop) != 1 or not held_stop[0].endswith("→ `### Landing left open`."):
        bad.append("SAFE_STOP_LANDING_HELD")
    reach, todo = set(), ["Landing left open"]
    while todo:
        n = todo.pop()
        if n in reach:
            continue
        reach.add(n)
        todo += [t for t in re.findall(r"→ `### ([^`]+)`", " ".join(units(sec[n]))) if t in sec and t[0] != "8"]
    if reach != {"Landing left open", "Stop in flight"}:
        bad.append("OPEN_LANDING_CYCLE:%s" % sorted(reach))
    opened = " ".join(units(sec["Landing left open"]))
    if opened.count(".sh reconcile") != 1 or "item 7" in opened or "**release nothing**" not in opened:
        bad.append("OPEN_LANDING_SETTLES")

    # Commits the target lacks: the evidence decides what is repaired, and a target that
    # is behind never leads to a change of the integration branch.
    clean = units(sec["8. Clean up and archive"])
    at = [i for i, u in enumerate(clean) if u.startswith("- `CLEANUP_UNLANDED_COMMITS:<n>`")]
    three = clean[at[0]:at[0] + 3] if len(at) == 1 else ["", "", ""]
    if "read `LANDING_IN_TARGET:` in `final-status" not in three[0] or "set the integration branch back" in three[0]:
        bad.append("UNLANDED_EVIDENCE")
    if not three[1].startswith("- `yes` →") or "**has landed**" not in three[1] \
            or "set the integration branch back to the landed commit" not in three[1]:
        bad.append("UNLANDED_LATER_COMMITS")
    if not three[2].startswith("- `no`, `unknown`, or no such line →") \
            or "bring `<target>` up to date" not in three[2] \
            or not three[2].find("up to date") < three[2].find("/aitask-pick") \
            or "suggest no change to it" not in three[2] \
            or re.search(r"set the integration branch|branch of their own|\*\*has landed\*\*", three[2]):
        bad.append("UNLANDED_STALE_TARGET")
    if any("`### Stop in flight`" not in u for u in three[1:]):
        bad.append("UNLANDED_STOPS")

    # The way out asks nothing while the mutex may be held. Step 9b is a question too.
    stop = units(sec["Stop in flight"])
    if ".sh status" not in " ".join(stop[:2]):
        bad.append("STOP_LOOKS")
    free_stop = [u for u in stop if "Step 9b" in u]
    if len(free_stop) != 1 or not free_stop[0].startswith("- `FREE`, or `HELD:` by **another** task →"):
        bad.append("STOP_FEEDBACK")
    held = [u for u in stop if u.startswith("- `HELD:` by this parent, or anything else →")]
    if len(held) != 1 or "**ask nothing**" not in held[0] or "**only its Step 0**" not in held[0] \
            or not 0 <= held[0].find("still held") < held[0].find("Task-Data Push"):
        bad.append("STOP_HELD")

    # What lands is the candidate that was read again after the passing attempt.
    cmd = re.search(r"\.sh final-land (.*)", land)
    want = ("<parent_id> --declaration <approved.declaration> --children <approved.children> "
            "--approved <approved.commit> --source <candidate.source> --target-tip <candidate.target_tip>")
    if not cmd or cmd.group(1).strip() != want:
        bad.append("LAND_COMMAND")
    ver = units(sec["6. Verify"])
    again = [u for u in ver if "**once more**" in u]
    if len(again) != 1 or "**verified candidate**" not in again[0] or "`since` = `SINCE_APPROVAL`" not in again[0]:
        bad.append("CANDIDATE")
    fix = [u for u in ver if u.startswith("**Step 3")]
    if len(fix) != 1 or "Then Step 1, never Step 2" not in fix[0]:
        bad.append("REPAIR_ROUTE")

    # A leftover landing: nothing is let go by itself.
    left = [u for u in units(sec["1. Settle what an earlier run left"]) if "**Release nothing**" in u]
    if len(left) != 1 or "still held" not in left[0] or "release-sync" in left[0]:
        bad.append("LEFTOVER_LANDING")
    first = "\n".join(sec["1. Settle what an earlier run left"])
    if first.find(".sh reconcile") < 0 or first.find(".sh reconcile") > first.find(".sh release-sync"):
        bad.append("RECONCILE_FIRST")
    # Both kinds of record, and nothing is removed on the word of an unsettled one.
    both_kinds = [u for u in units(sec["1. Settle what an earlier run left"]) if "`LANDING:landed" in u]
    if len(both_kinds) != 1 or "`LANDING:intent" not in both_kinds[0] or ".sh reconcile" not in both_kinds[0]:
        bad.append("RECONCILE_LANDED")

    # Answers of the other verbs.
    both = "\n".join(sec["Let go first"]) + "\n".join(sec["Safe stop"])
    for a in ("NOT_HELD", "RELEASED", "UNRESOLVED", "LANDING_HELD", "STILL_HELD", "UNKNOWN",
              "RELEASED:merge_left", "RELEASED:edits_left"):
        if "`" + a not in both:
            bad.append("RELEASE_SYNC:" + a)
    for a in ("landed", "promoted", "cleared", "none"):
        if "RECONCILED:" + a not in first:
            bad.append("RECONCILE:" + a)
    before = "\n".join(sec["Before the claim"])
    for a in ("NOT_SPLIT", "CHILDREN_PENDING", "CHILDREN_DISAGREE", "UNRECONCILED", "LANDED",
              "TARGET_MISSING", "NOT_CUT", "WORKTREE", "WORKTREE_DIRTY", "READY"):
        if not re.search("`" + a + "[:`]", before):
            bad.append("NEXT:" + a)

    # Both approvals carry the text that the monitor recognises.
    sys.path.insert(0, ".aitask-scripts/lib")
    import workflow_phase as wp
    rx = next(q.regex for q in wp.WORKFLOW_PROMPTS if q.name == "merge_approval")
    for n in ("4. Approve", "7. Land"):
        if not any(rx.search(u) for u in units(sec[n])):
            bad.append("APPROVAL_TEXT:" + n)
        if "NON-SKIPPABLE" not in "\n".join(sec[n]):
            bad.append("SKIPPABLE:" + n)
    return bad


def main():
    vocab = {}
    for line in open(sys.argv[2], encoding="utf-8"):
        verb, _, rest = line.partition(":")
        vocab[verb.strip()] = rest.split()
    text = open(sys.argv[1], encoding="utf-8").read()
    for b in findings(text, vocab):
        print("BAD " + b)

    # One defect at a time; a copy that still passes is a check that proves nothing.
    lo, hi = text.index("\n### 5. Sync\n"), text.index("\n### Safe stop\n")
    n = 0

    def defect(label, t):
        nonlocal n
        n += 1
        if not findings(t, vocab):
            print("SURVIVED " + label)

    for m in re.finditer(re.escape(LGF), text):
        line = text[text.rfind("\n", 0, m.start()) + 1:text.find("\n", m.end())]
        if lo < m.start() < hi:
            defect("let go: " + line[:70], text[:m.start()] + "(nothing)" + text[m.end():])
    for m in re.finditer(re.escape(NR), text):
        if lo < m.start() < hi:
            defect("round @%d" % text.count("\n", 0, m.start()), text[:m.start()] + "(nothing)" + text[m.end():])
    for v in vocab["begin"]:
        if v != "MERGE_OK":
            a, b = text.index("| Answer |"), text.index("### 8. Clean")
            defect("row " + v, text[:a] + re.sub(r"\b%s\b" % v, "SOMETHING", text[a:b]) + text[b:])
    for old, new in (("--source <candidate.source>", "--source <approved.commit>"),
                     ("Then Step 1, never Step 2", "Then Step 2"),
                     ("**Release nothing**", "**Release it**"),
                     ("`### Safe stop`. It is another merge", "`finish`. It is another merge"),
                     ("**`LANDING:intent|…` or `LANDING:landed|…`:", "**`LANDING:intent|…`:"),
                     ("`### Landing left open`. The merge may", "`### Safe stop`. The merge may"),
                     ("`### Landing left open`, showing it", "`### Safe stop`, showing it"),
                     ("a landing's → `### Landing left open`.", "a landing's → its row in item 7."),
                     ("**release nothing** → `### Stop in flight`", "→ `### Safe stop`"),
                     ("**only its Step 0**", "**Step 9b**"),
                     ("so read `LANDING_IN_TARGET:` in `final-status <parent_id>` first:", "so look first:"),
                     ("- `no`, `unknown`, or no such line →", "- `no` →"),
                     ("bring `<target>` up to date (", "set the integration branch back ("),
                     ("- `FREE`, or `HELD:` by **another** task →", "- Always →"),
                     ("a new round.", "ado.")):
        if text.count(old) != 1:
            print("BAD ANCHOR " + old)
        defect(old, text.replace(old, new))
    print("DEFECTS %d" % n)


main()
PY
    for prof in fast default; do
        out="$(cd "$PROJECT_DIR" && "$py" "$G/check.py" "$G/$prof.md" "$G/verdicts" 2>&1)"
        assert_eq "$prof: the procedure keeps its rules" "" "$(grep -v '^DEFECTS\|^SURVIVED' <<<"$out")"
        assert_eq "$prof: every planted defect is found" "" "$(grep '^SURVIVED' <<<"$out")"
        check "$prof: enough defects were planted" test "$(sed -n 's/^DEFECTS //p' <<<"$out")" -ge 30
    done
    # What the stop leaves out is a question, and what it keeps is not.
    ( cd "$PROJECT_DIR" && "$py" .aitask-scripts/lib/skill_template.py \
        .claude/skills/task-workflow/satisfaction-feedback.md \
        aitasks/metadata/profiles/default.yaml claude ) > "$G/feedback.md"
    assert_not_contains "default: the usage step asks nothing" "Use \`AskUserQuestion\`" \
        "$(awk '/^## /{on=/^## Step 0 /} on' "$G/feedback.md")"
    assert_contains "default: the usage step records" "aitask_usage_update.sh" \
        "$(awk '/^## /{on=/^## Step 0 /} on' "$G/feedback.md")"
    assert_contains "default: the feedback step asks" "Use \`AskUserQuestion\`" \
        "$(awk '/^## /{on=/^## Step 1 /} on' "$G/feedback.md")"
    assert_contains "default: and lets this caller skip it" "A caller that asks for **Step 0 only**" \
        "$(cat "$G/feedback.md")"
    # The push that comes first asks nothing either.
    assert_not_contains "the task-data push asks nothing" "AskUserQuestion" \
        "$(cat "$PROJECT_DIR/.claude/skills/task-workflow/task-data-push.md")"
    # A run that cannot ask renders no way to land.
    assert_not_contains "remote: no question" "AskUserQuestion" "$(cat "$G/remote.md")"
    assert_eq "remote: only reads" "resolve final-status" \
        "$(grep -oE 'aitask_(integration|merge_task)\.sh [a-z-]+' "$G/remote.md" | awk '$2 != "ensure" { print $2 }' | xargs)"
}

# --- run the groups side by side ----------------------------------------------------------------------------------------------

GROUPS_ALL="coverage declaration late release verify state untracked mutex children outlive recovery archival procedure"
[[ $# -gt 0 ]] && GROUPS_ALL="$*"
running=0
for g in $GROUPS_ALL; do
    if [[ "$running" -ge 6 ]]; then wait -n 2>/dev/null || true; running=$((running - 1)); fi
    # done_<g> exists only when the group reached its end.
    ( setup "$g"; "t_$g"; : > "$RUN_TMPDIR/done_$g" ) >"$RUN_TMPDIR/log_$g" 2>&1 &
    running=$((running + 1))
done
wait
for g in $GROUPS_ALL; do
    cat "$RUN_TMPDIR/log_$g"
    check "group $g ran to its end" test -e "$RUN_TMPDIR/done_$g"
done

echo ""
assert_counters_load
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]] || exit 1
