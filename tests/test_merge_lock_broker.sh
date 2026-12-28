#!/usr/bin/env bash
# test_merge_lock_broker.sh - the Step 9 merge mutex + broker (t1560_1).
#
# Covers the enumerated concurrency cases mandated by
# aidocs/framework/testing_conventions.md:10,18 for a new concurrency primitive.
#
# Asserts run at TOP LEVEL (plain PASS/FAIL/TOTAL, the
# test_gate_lock_single_winner.sh shape) - only the broker INVOCATIONS are
# subshelled, so no counter increment is ever lost in a subshell.
#
# NOTE ON SESSIONS: lib/pid_anchor.sh memoizes this session's anchor triple
# process-wide, cached even when UNKNOWN. Flipping AIT_AGENT_PID and re-calling
# in the SAME shell changes nothing, so every "different session" case invokes
# the broker as a SEPARATE PROCESS with the differing anchor in its environment.
# spawn_anchor assigns its output variable with printf -v in this shell.
# shellcheck disable=SC2154
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd
. "$PROJECT_DIR/tests/lib/asserts.sh"

PASS=0
FAIL=0
TOTAL=0

BROKER="$PROJECT_DIR/.aitask-scripts/aitask_merge_task.sh"

AITASKS_LOCK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/test_mergelock_XXXXXX")"
export AITASKS_LOCK_DIR
LOCKD="$AITASKS_LOCK_DIR/merge"
TMP="$(mktemp -d "${TMPDIR:-/tmp}/test_mergefix_XXXXXX")"

# Only the owning shell may spawn/register children. Never call these helpers
# through a command substitution or pipeline.
ANCHORS=" "
BGPIDS=" "
forget_worker() {
    local owned=" $1 "
    BGPIDS="${BGPIDS/$owned/ }"
}
stop_worker() {
    local owned=" $1 "
    [[ "$BGPIDS" == *"$owned"* ]] || return 0
    # The worker and its FIFO/polling descendants share a private group.
    kill -KILL -- "-$1" 2>/dev/null || true
    wait "$1" 2>/dev/null || true
    forget_worker "$1"
}
stop_anchor() {
    local owned=" $1 "
    [[ "$ANCHORS" == *"$owned"* ]] || return 0
    # These are disposable sleeps. KILL also covers a signal arriving before
    # exec, when an asynchronous bash child can still inherit ignored TERM.
    kill -KILL "$1" 2>/dev/null || true
    wait "$1" 2>/dev/null || true
    ANCHORS="${ANCHORS/$owned/ }"
}
cleanup() {
    local p
    for p in $BGPIDS; do stop_worker "$p"; done
    for p in $ANCHORS; do stop_anchor "$p"; done
    rm -rf "$TMP" "$AITASKS_LOCK_DIR"
}
trap cleanup EXIT

spawn_anchor() {  # <output variable>, called directly in the owning shell
    sleep 600 >/dev/null 2>&1 &
    ANCHORS="$ANCHORS$! "
    printf -v "$1" '%s' "$!"
}

enable_seams()  { : > "$AITASKS_LOCK_DIR/.ait_merge_test_seams"; }
disable_seams() { rm -f "$AITASKS_LOCK_DIR/.ait_merge_test_seams"; }

# broker <repo> <anchor_pid> <args...> — one broker run, as its own process.
broker() {
    local repo="$1" anchor="$2"; shift 2
    ( cd "$repo" && AIT_AGENT_PID="$anchor" "$BROKER" "$@" ) 2>/dev/null
}
broker_err() {                      # same, but stderr merged in (progress lines)
    local repo="$1" anchor="$2"; shift 2
    ( cd "$repo" && AIT_AGENT_PID="$anchor" "$BROKER" "$@" ) 2>&1
}

free_lock() { rm -rf "$LOCKD" "$LOCKD.gc"; }

# new_repo <name> — a fixture repo with the three branch shapes the recovery
# assertions need: cleanly-mergeable, conflicting, unrelated-history.
new_repo() {
    local r="$TMP/$1"
    rm -rf "$r"; mkdir -p "$r"
    (
        cd "$r" || exit 1
        git init -q -b main .
        git config user.email t@t; git config user.name t
        printf 'base\n' > shared.txt
        git add -A; git commit -qm base
        # clean: touches only its own file
        git checkout -q -b aitask/tclean
        printf 'clean\n' > clean.txt; git add -A; git commit -qm clean
        # clean2: a SECOND cleanly-mergeable task, for "usable again" proofs
        git checkout -q main; git checkout -q -b aitask/tclean2
        printf 'clean2\n' > clean2.txt; git add -A; git commit -qm clean2
        # conflicting: rewrites shared.txt, and so does main
        git checkout -q main; git checkout -q -b aitask/tconf
        printf 'theirs\n' > shared.txt; git add -A; git commit -qm theirs
        git checkout -q main
        printf 'ours\n' > shared.txt; git add -A; git commit -qm ours
        # unrelated history: merge fails BEFORE MERGE_HEAD exists
        git checkout -q --orphan aitask/tunrel
        git rm -rqf . 2>/dev/null || true
        printf 'orphan\n' > orphan.txt; git add -A; git commit -qm orphan
        git checkout -q main
    ) >/dev/null 2>&1
    printf '%s' "$r"
}

echo "========================="
echo "Merge lock + broker (t1560_1)"
echo "========================="

# ---------------------------------------------------------------------------
echo "--- Case 0: cross-process hold (positive control) ---"
# The load-bearing property: the reservation OUTLIVES the acquiring process.
# Fails loudly if merge_lock.sh ever inherits registry_lock.sh's EXIT trap.
free_lock; enable_seams
R0="$(new_repo r0)"; spawn_anchor A0
out="$(broker "$R0" "$A0" begin tA main aitask/tclean)"
assert_contains "case0: first begin merges" "MERGE_OK:" "$out"
assert_dir_exists "case0: lock dir still present after begin's process exited" "$LOCKD"
out="$(broker "$R0" "$A0" status)"
assert_contains "case0: a SEPARATE process still sees the lock held" "HELD:tA|" "$out"
spawn_anchor B0
out="$(broker "$R0" "$B0" begin tB main aitask/tclean2 --wait-secs 1)"
assert_contains "case0: a second process is excluded and names the holder" "BUSY:tA:" "$out"
out="$(broker "$R0" "$A0" finish tA)"
assert_eq "case0: holder releases" "RELEASED" "$out"
out="$(broker "$R0" "$B0" status)"
assert_eq "case0: lock free again" "FREE" "$out"
# ---------------------------------------------------------------------------
echo "--- Case 11: the test seams are NOT production-reachable ---"
# AITASKS_LOCK_DIR is a DEPLOYMENT seam (stale_lock.sh:39-42 tells admins to
# point it at a shared base), so it must NOT be what enables the seams.
free_lock; disable_seams
R11="$(new_repo r11)"; spawn_anchor A11; spawn_anchor B11
out="$(broker "$R11" "$A11" begin tA main aitask/tclean)"
assert_contains "case11: holder merges" "MERGE_OK:" "$out"
out="$( cd "$R11" && AIT_AGENT_PID="$B11" AIT_MERGE_LOCK_DISABLED=1 "$BROKER" begin tB main aitask/tclean2 --wait-secs 1 2>/dev/null )"
assert_contains "case11: AIT_MERGE_LOCK_DISABLED is IGNORED without the marker file" "BUSY:tA:" "$out"
enable_seams
out="$( cd "$R11" && AIT_AGENT_PID="$B11" AIT_MERGE_LOCK_DISABLED=1 "$BROKER" begin tB main aitask/tclean2 2>/dev/null )"
assert_not_contains "case11: with the marker present the seam takes effect" "BUSY:" "$out"
# ---------------------------------------------------------------------------
echo "--- Case 3: conflict-parked reservation ---"
free_lock; enable_seams
R3="$(new_repo r3)"; spawn_anchor A3; spawn_anchor B3
out="$(broker "$R3" "$A3" begin tA main aitask/tconf)"
assert_contains "case3: conflicting branch reports MERGE_CONFLICT" "MERGE_CONFLICT:" "$out"
assert_contains "case3: the conflicting path is named" "shared.txt" "$out"
assert_dir_exists "case3: the reservation is RETAINED across a conflict" "$LOCKD"
out="$(broker "$R3" "$B3" begin tB main aitask/tclean2 --wait-secs 1)"
assert_contains "case3: B does not enter and names A's task id" "BUSY:tA:" "$out"
out="$(broker "$R3" "$A3" abort tA)"
assert_eq "case3: abort clears the merge and releases" "ABORTED" "$out"
out="$(broker "$R3" "$B3" begin tB main aitask/tclean2)"
assert_contains "case3: B proceeds after the abort (different, cleanly mergeable task)" "MERGE_OK:" "$out"
broker "$R3" "$B3" finish tB >/dev/null

# ---------------------------------------------------------------------------
echo "--- Case 8b: non-conflict merge failure ---"
free_lock
R8b="$(new_repo r8b)"; spawn_anchor A8b
out="$(broker "$R8b" "$A8b" begin tU main aitask/tunrel)"
assert_contains "case8b: unrelated history fails before MERGE_HEAD" "MERGE_FAILED:" "$out"
out="$(broker "$R8b" "$A8b" abort tU)"
assert_eq "case8b: abort reports RELEASED_NO_MERGE, not ABORT_FAILED" "RELEASED_NO_MERGE" "$out"
# The usable-again proof MUST come from a different, cleanly mergeable task -
# re-running tU would fail identically forever and prove nothing.
out="$(broker "$R8b" "$A8b" begin tV main aitask/tclean)"
assert_contains "case8b: a DIFFERENT cleanly-mergeable task proves the lock is usable" "MERGE_OK:" "$out"
broker "$R8b" "$A8b" finish tV >/dev/null

# ---------------------------------------------------------------------------
echo "--- Case 8: non-owner release refused ---"
free_lock
R8="$(new_repo r8)"; spawn_anchor A8; spawn_anchor C8
broker "$R8" "$A8" begin tA main aitask/tclean >/dev/null
out="$(broker "$R8" "$A8" finish tOTHER)"
assert_eq "case8a: another task id cannot release" "NOT_HOLDER:tA" "$out"
assert_dir_exists "case8a: A's lock is intact" "$LOCKD"
# (c) same task id, provably DIFFERENT live session - separate process, so the
# memoized self-anchor is that process's own.
out="$(broker "$R8" "$C8" finish tA)"
assert_contains "case8c: same task id, different session is refused" "NOT_OWNER_SESSION:tA" "$out"
assert_dir_exists "case8c: A's lock is still intact" "$LOCKD"
# (b) SAME task id, but a caller that cannot prove its own anchor. This is the
# hole a task-id-only check would leave: two unidentifiable sessions on one task
# id would both pass, and the second would free the first's live reservation.
out="$( cd "$R8" && env -u TMUX -u TMUX_PANE AIT_AGENT_PID=1 "$BROKER" finish tA 2>/dev/null )"
assert_contains "case8b: same task id with an unprovable anchor is refused" "NOT_OWNER_SESSION:tA" "$out"
assert_dir_exists "case8b: A's lock survived the unprovable-anchor release attempt" "$LOCKD"
out="$(broker "$R8" "$A8" finish tA)"
assert_eq "case8a: the real holder can still finish" "RELEASED" "$out"
# (e) no resolvable anchor -> nothing locked
out="$( cd "$R8" && env -u TMUX -u TMUX_PANE AIT_AGENT_PID=1 "$BROKER" begin tX main aitask/tclean2 2>/dev/null )"
assert_eq "case8e: begin refuses without a session anchor" "NO_SESSION_ANCHOR" "$out"
assert_dir_not_exists "case8e: nothing was locked" "$LOCKD"
# (d) planted lock dir with no task_id
mkdir -p "$LOCKD"; printf '%s\n' "$A8" > "$LOCKD/pid"; printf 'x\n' > "$LOCKD/owner"
out="$(broker "$R8" "$A8" status)"
assert_contains "case8d: an incomplete acquisition is its own state" "HOLDER_INCOMPLETE:" "$out"
out="$(broker "$R8" "$A8" force-release --yes)"
assert_contains "case8d: force-release clears it" "FORCE_RELEASED" "$out"
assert_dir_not_exists "case8d: the planted lock is gone" "$LOCKD"
# ---------------------------------------------------------------------------
echo "--- Case 4: stale-holder recovery ---"
free_lock
R4="$(new_repo r4)"; spawn_anchor A4; spawn_anchor B4
broker "$R4" "$A4" begin tA main aitask/tclean >/dev/null
assert_dir_exists "case4: holder acquired" "$LOCKD"
# live-anchored holder is NEVER displaced
out="$(broker "$R4" "$B4" begin tB main aitask/tclean2 --wait-secs 1)"
assert_contains "case4: a LIVE anchored holder is never displaced" "BUSY:tA:" "$out"
stop_anchor "$A4"
out="$(broker "$R4" "$B4" begin tB main aitask/tclean2 --wait-secs 5)"
assert_contains "case4: a DEAD anchor is reclaimed by the waiter" "MERGE_OK:" "$out"
broker "$R4" "$B4" finish tB >/dev/null
# an UNKNOWN anchor is never displaced
free_lock; mkdir -p "$LOCKD"
printf '0\n' > "$LOCKD/pid"; printf 'tZ\n' > "$LOCKD/task_id"; printf 'tok\n' > "$LOCKD/owner"
spawn_anchor C4
out="$(broker "$R4" "$C4" status)"
assert_contains "case4: an unresolvable anchor reads as unknown" "|unknown" "$out"
out="$(broker "$R4" "$C4" begin tC main aitask/tclean2 --wait-secs 1)"
assert_contains "case4: an UNKNOWN holder is never auto-reclaimed" "BUSY:tZ:" "$out"
# ---------------------------------------------------------------------------
echo "--- Case 7 / wedge_recovery_probe: recovery terminates ---"
# (continues from the wedged unknown-anchor lock above)
out="$(broker "$R4" "$C4" force-release)"
assert_contains "case7: dry-run reports without touching anything" "DRY_RUN:" "$out"
assert_dir_exists "case7: dry-run left the lock intact" "$LOCKD"
out="$(broker "$R4" "$C4" force-release --yes)"
assert_contains "case7: force-release clears a wedged unknown holder" "FORCE_RELEASED:tZ" "$out"
out="$(broker "$R4" "$C4" begin tD main aitask/tclean2)"
assert_contains "case7: usable again, proved by a cleanly mergeable task" "MERGE_OK:" "$out"
broker "$R4" "$C4" finish tD >/dev/null
# a LIVE holder is refused
free_lock
spawn_anchor D4
broker "$R4" "$D4" begin tL main aitask/tclean >/dev/null 2>&1 || true
out="$(broker "$R4" "$C4" force-release --yes)"
assert_contains "case7: force-release refuses a provably live holder" "REFUSED_LIVE_HOLDER:" "$out"
assert_dir_exists "case7: the live holder's lock is intact" "$LOCKD"
free_lock

# ---------------------------------------------------------------------------
echo "--- Case 7b: the two residue remedies are distinct ---"
free_lock
R7="$(new_repo r7)"; spawn_anchor A7
broker "$R7" "$A7" begin tA main aitask/tconf >/dev/null      # parks at MERGE_CONFLICT
stop_anchor "$A7"        # holder now dead
spawn_anchor E7
out="$(broker "$R7" "$E7" force-release --yes)"
assert_contains "case7b: MERGE_HEAD present, no flag -> refused with its remedy" "RESIDUE_PRESENT:merge_head:--abort-merge" "$out"
assert_dir_exists "case7b: lock kept" "$LOCKD"
out="$(broker "$R7" "$E7" force-release --reset-hard --yes)"
assert_contains "case7b: the WRONG remedy is refused, never attempted" "RESIDUE_PRESENT:merge_head:--abort-merge" "$out"
out="$(broker "$R7" "$E7" force-release --abort-merge --yes)"
assert_contains "case7b: the matching remedy verifies clean and releases" "FORCE_RELEASED:tA" "$out"
out="$(broker "$R7" "$E7" begin tV main aitask/tclean)"
assert_contains "case7b: usable again via a different, cleanly mergeable task" "MERGE_OK:" "$out"
broker "$R7" "$E7" finish tV >/dev/null

# planted unmerged-index-WITHOUT-MERGE_HEAD: the other residue state
free_lock
R7b="$(new_repo r7b)"; spawn_anchor A7b
broker "$R7b" "$A7b" begin tA main aitask/tconf >/dev/null
( cd "$R7b" && rm -f "$(git rev-parse --git-dir)/MERGE_HEAD" )
stop_anchor "$A7b"
spawn_anchor F7
out="$(broker "$R7b" "$F7" force-release --abort-merge --yes)"
assert_eq "case7b: --abort-merge on an unmerged index with no MERGE_HEAD is refused" "WRONG_REMEDY:no_merge_head" "$out"
assert_dir_exists "case7b: lock kept on the wrong-remedy refusal" "$LOCKD"
out="$(broker "$R7b" "$F7" force-release --reset-hard --yes)"
assert_contains "case7b: --reset-hard reaches a verified-clean tree and releases" "FORCE_RELEASED:tA" "$out"
out="$(broker "$R7b" "$F7" begin tV main aitask/tclean)"
assert_contains "case7b: usable again after the reset-hard rung" "MERGE_OK:" "$out"
broker "$R7b" "$F7" finish tV >/dev/null

# ---------------------------------------------------------------------------
echo "--- Case 8b(2) / abort on a planted unsafe state ---"
free_lock
R8u="$(new_repo r8u)"; spawn_anchor A8u
broker "$R8u" "$A8u" begin tA main aitask/tconf >/dev/null
( cd "$R8u" && rm -f "$(git rev-parse --git-dir)/MERGE_HEAD" )
out="$(broker "$R8u" "$A8u" abort tA)"
assert_contains "case8b: abort reports the state AND its remedy flag" "ABORT_UNSAFE:unmerged_index_no_merge_head:--reset-hard" "$out"
assert_dir_exists "case8b: the lock is KEPT on ABORT_UNSAFE" "$LOCKD"
broker "$R8u" "$A8u" force-release --reset-hard --yes >/dev/null

# ---------------------------------------------------------------------------
echo "--- Case 8c: the verification window does not strand the lock ---"
free_lock
R8c="$(new_repo r8c)"; spawn_anchor A8c
# A REAL task worktree, so a cleanup regression that removes the worktree while
# leaving the branch cannot pass this proof. (Merging a branch that is checked
# out in another worktree is fine - only checking it out twice is refused.)
WT8c="$R8c/aiwork/tclean"
( cd "$R8c" && git worktree add -q "$WT8c" aitask/tclean ) >/dev/null 2>&1
assert_dir_exists "case8c: the task worktree exists before the verification window" "$WT8c"
out="$(broker "$R8c" "$A8c" begin tA main aitask/tclean)"
assert_contains "case8c: merge lands" "MERGE_OK:" "$out"
sha_before="$( cd "$R8c" && git rev-parse HEAD )"
# a scripted Step-9 mimic takes the "release and stop" branch: finish WITHOUT
# cleanup, so the branch and its worktree survive for the resume.
out="$(broker "$R8c" "$A8c" finish tA)"
assert_eq "case8c: finish releases without cleanup" "RELEASED" "$out"
assert_dir_not_exists "case8c: the lock is free" "$LOCKD"
rc=0; ( cd "$R8c" && git rev-parse --verify --quiet refs/heads/aitask/tclean >/dev/null ) || rc=$?
assert_eq "case8c: the task branch still exists for the resume" "0" "$rc"
assert_dir_exists "case8c: the task WORKTREE also survives the release-and-stop exit" "$WT8c"
wt_listed="$( cd "$R8c" || exit 1 && git worktree list --porcelain | grep -c 'refs/heads/aitask/tclean' || true )"
assert_eq "case8c: the worktree record survives too (not just the directory)" "1" "$wt_listed"
out="$(broker "$R8c" "$A8c" begin tA main aitask/tclean)"
assert_contains "case8c: re-reservation is idempotent" "MERGE_OK:" "$out"
sha_after="$( cd "$R8c" && git rev-parse HEAD )"
assert_eq "case8c: the idempotent re-merge creates NO new commit" "$sha_before" "$sha_after"
broker "$R8c" "$A8c" finish tA >/dev/null

# ---------------------------------------------------------------------------
echo "--- Case 10: cleanup authorization, delegation and partial failure ---"
free_lock
R10="$(new_repo r10)"; spawn_anchor A10; spawn_anchor G10
broker "$R10" "$A10" begin tA main aitask/tclean >/dev/null
out="$(broker "$R10" "$G10" cleanup tA tclean --task-complete)"
assert_contains "case10: a non-owner session cannot clean up" "NOT_OWNER_SESSION" "$out"
out="$(broker "$R10" "$A10" cleanup tA tclean)"
assert_eq "case10: cleanup refuses without --task-complete" "CLEANUP_REQUIRES_COMPLETION" "$out"
rc=0; ( cd "$R10" && git rev-parse --verify --quiet refs/heads/aitask/tclean >/dev/null ) || rc=$?
assert_eq "case10: the branch is intact after the refusal" "0" "$rc"
out="$(broker "$R10" "$A10" cleanup tA tOTHERNAME --task-complete)"
assert_contains "case10: a task_name disagreeing with the record removes nothing" "TARGET_MISMATCH:aitask/tclean" "$out"
rc=0; ( cd "$R10" && git rev-parse --verify --quiet refs/heads/aitask/tclean >/dev/null ) || rc=$?
assert_eq "case10: still intact after TARGET_MISMATCH" "0" "$rc"
out="$(broker "$R10" "$A10" cleanup tA tclean --task-complete)"
assert_contains "case10: an authorized cleanup delegates and reports CLEANED" "CLEANED" "$out"
rc=0; ( cd "$R10" && git rev-parse --verify --quiet refs/heads/aitask/tclean >/dev/null ) || rc=$?
assert_eq "case10: the merged task branch is gone" "1" "$rc"
broker "$R10" "$A10" finish tA >/dev/null

# unmerged branch -> CLEANED_PARTIAL, reservation KEPT
free_lock
R10b="$(new_repo r10b)"; spawn_anchor A10b
broker "$R10b" "$A10b" begin tA main aitask/tclean >/dev/null
# Advance the task branch AFTER the merge, so it is no longer fully merged -
# the realistic "agent committed once more" shape. `git branch -d` then refuses,
# and a refusal must never be reported as a completed cleanup.
( cd "$R10b" || exit 1 && git checkout -q aitask/tclean &&
  printf 'later\n' > later.txt && git add -A && git commit -qm later &&
  git checkout -q main ) >/dev/null 2>&1
out="$(broker "$R10b" "$A10b" cleanup tA tclean --task-complete)"
assert_contains "case10: an unmerged branch is a PARTIAL cleanup, never CLEANED" "CLEANED_PARTIAL:" "$out"
assert_dir_exists "case10: CLEANED_PARTIAL keeps the reservation" "$LOCKD"
broker "$R10b" "$A10b" finish tA >/dev/null

# Another branch's checkout at aiwork/<task_name>, or a symlink to one, is not
# this task's to remove -> CLEANED_PARTIAL naming it, then CLEANED on the retry
# once the documented remedy is applied.
for kind in other_worktree symlink_to_checkout; do
    free_lock
    R10c="$(new_repo "r10c_$kind")"; spawn_anchor A10c
    broker "$R10c" "$A10c" begin tA main aitask/tclean >/dev/null
    away="$TMP/r10c_${kind}_away"
    if [[ "$kind" == other_worktree ]]; then
        git -C "$R10c" worktree add -q -b feat/x aiwork/tclean main
        printf 'edit\n' > "$R10c/aiwork/tclean/edit.txt"
    else
        git -C "$R10c" worktree add -q -b feat/x "$away" main
        printf 'edit\n' > "$away/edit.txt"
        mkdir -p "$R10c/aiwork"; ln -s "$away" "$R10c/aiwork/tclean"
    fi
    out="$(broker "$R10c" "$A10c" cleanup tA tclean --task-complete)"
    assert_eq "case10 $kind: partial, naming the reason" \
        "CLEANED_PARTIAL:WORKTREE_KEPT=$kind,BRANCH_KEPT=skipped" "$out"
    assert_eq "case10 $kind: the checkout is untouched" "edit" "$(cat "$R10c/aiwork/tclean/edit.txt" 2>/dev/null)"
    assert_dir_exists "case10 $kind: the reservation is kept for the retry" "$LOCKD"
    if [[ "$kind" == other_worktree ]]; then
        git -C "$R10c" worktree move aiwork/tclean "$away"
    else
        rm "$R10c/aiwork/tclean"
    fi
    assert_eq "case10 $kind: the retry after the remedy is clean" "CLEANED" \
        "$(broker "$R10c" "$A10c" cleanup tA tclean --task-complete)"
    assert_eq "case10 $kind: the checkout is still there" "edit" "$(cat "$away/edit.txt" 2>/dev/null)"
    broker "$R10c" "$A10c" finish tA >/dev/null
done

# ---------------------------------------------------------------------------
echo "--- Case 14: the guarded section preserves caller traps ---"
# stale_lock_guarded_section is a shared-library export and the file's first
# trap-installing function: `trap -` would strip a handler the caller installed.
tf="$TMP/trapcheck.sh"
cat > "$tf" <<'INNER'
set -u
PROJECT_DIR="$1"; LOCKBASE="$2"; MODE="$3"; SENT="$4"
export AITASKS_LOCK_DIR="$LOCKBASE"
. "$PROJECT_DIR/.aitask-scripts/lib/terminal_compat.sh"
. "$PROJECT_DIR/.aitask-scripts/lib/stale_lock.sh"
d="$LOCKBASE/tsec"; mkdir -p "$d"
caller_handler() { printf 'CALLER_HANDLER_RAN\n' > "$SENT"; }
case "$MODE" in
  prior)   trap caller_handler INT ;;
  # Write the marker to the SENTINEL FILE, not stdout: the trap fires while the
  # guarded-section call is redirected to /dev/null, so a printf would vanish.
  signal)  trap 'printf "CALLER_TERM_RAN\n" > "$SENT"; exit 0' TERM ;;
  none)    : ;;
esac
body_ok()   { return 0; }
body_fail() { return 7; }
body_signal() { kill -TERM $$; sleep 5; return 0; }
case "$MODE" in
  prior)  stale_lock_guarded_section "$d" body_ok     >/dev/null 2>&1 ;;
  none)   stale_lock_guarded_section "$d" body_ok     >/dev/null 2>&1 ;;
  signal) stale_lock_guarded_section "$d" body_signal >/dev/null 2>&1 ;;
esac
rc_section=$?
printf 'SECTION_RC=%s\n' "$rc_section"
printf 'TRAP_AFTER=%s\n' "$(trap -p INT | tr -d '\n')"
# the assertion that matters: does it still FIRE?
kill -INT $$ 2>/dev/null || true
sleep 0.2
[[ -f "$SENT" ]] && printf 'FIRED\n' || printf 'NOT_FIRED\n'
INNER
chmod +x "$tf"
sent="$TMP/sentinel_prior"; rm -f "$sent"
out="$(bash "$tf" "$PROJECT_DIR" "$AITASKS_LOCK_DIR" prior "$sent" 2>/dev/null || true)"
assert_contains "case14: the guarded section returns its fn's status" "SECTION_RC=0" "$out"
assert_contains "case14: the caller's INT handler is restored verbatim" "caller_handler" "$out"
assert_contains "case14: the restored handler actually FIRES (not just present)" "FIRED" "$out"
# The signal path: the section must release the guard, restore the caller's
# handler, and RE-RAISE so that handler actually runs.
sentS="$TMP/sentinel_signal"; rm -f "$sentS"
bash "$tf" "$PROJECT_DIR" "$AITASKS_LOCK_DIR" signal "$sentS" >/dev/null 2>&1 || true
assert_contains "case14: a signal inside the section re-raises into the caller's handler" "CALLER_TERM_RAN" "$(cat "$sentS" 2>/dev/null || true)"
assert_file_exists "case14: the caller's handler really ran on the signal path" "$sentS"
assert_dir_not_exists "case14: the guard was released on the signal path" "$AITASKS_LOCK_DIR/tsec.gc"
sent2="$TMP/sentinel_none"; rm -f "$sent2"
out="$(bash "$tf" "$PROJECT_DIR" "$AITASKS_LOCK_DIR" none "$sent2" 2>/dev/null || true)"
assert_contains "case14: negative control ran" "TRAP_AFTER=" "$out"
assert_not_contains "case14: a caller with NO prior handler ends with none installed, not ours" "_stale_lock_guard_on_signal" "$out"
# ---------------------------------------------------------------------------
echo "--- Case 9: publish is atomic with acquire ---"
free_lock
pf="$TMP/publishfail.sh"
cat > "$pf" <<'INNER'
set -u
PROJECT_DIR="$1"; LOCKBASE="$2"
export AITASKS_LOCK_DIR="$LOCKBASE"
. "$PROJECT_DIR/.aitask-scripts/lib/terminal_compat.sh"
. "$PROJECT_DIR/.aitask-scripts/lib/stale_lock.sh"
d="$LOCKBASE/pubfail"
failing_publish() { return 1; }
STALE_LOCK_PUBLISH_FN=failing_publish
if stale_lock_acquire "$d" 2 0.05 "pubfail"; then printf 'ACQUIRED\n'; else printf 'REFUSED\n'; fi
[[ -e "$d" ]] && printf 'LOCK_LEFT\n' || printf 'NO_LOCK_LEFT\n'
unset STALE_LOCK_PUBLISH_FN
if stale_lock_acquire "$d" 5 0.05 "pubfail"; then printf 'CONTENDER_OK\n'; else printf 'CONTENDER_FAILED\n'; fi
INNER
out="$(bash "$pf" "$PROJECT_DIR" "$AITASKS_LOCK_DIR" 2>/dev/null || true)"
assert_contains "case9: a failing publish fn makes acquire fail closed" "REFUSED" "$out"
assert_contains "case9: no lock dir is left behind" "NO_LOCK_LEFT" "$out"
assert_contains "case9: the next attempt succeeds" "CONTENDER_OK" "$out"

# ---------------------------------------------------------------------------
echo "--- Case 15: a released pre-merge failure never claims MERGE_FAILED ---"
# MERGE_FAILED's contract is that the reservation is RETAINED. A caller told
# MERGE_FAILED runs the held-lock recovery path; emitting it for a path that
# RELEASES sends that recovery at an already-free lock.
free_lock
R15="$(new_repo r15)"; spawn_anchor A15
# an untracked file that checking out `other` would overwrite
( cd "$R15" || exit 1 && git checkout -q -b other main && printf 'o\n' > collide.txt &&
  git add -A && git commit -qm o && git checkout -q main &&
  printf 'untracked\n' > collide.txt ) >/dev/null 2>&1
out="$(broker "$R15" "$A15" begin tA other aitask/tclean)"
assert_contains "case15: a failed checkout reports a PREFLIGHT verdict" "PREFLIGHT_CHECKOUT_FAILED:" "$out"
assert_not_contains "case15: and NOT MERGE_FAILED, whose contract is 'lock retained'" "MERGE_FAILED" "$out"
assert_dir_not_exists "case15: the lock really was released, matching the verdict" "$LOCKD"
out="$(broker "$R15" "$A15" status)"
assert_eq "case15: status agrees the lock is free" "FREE" "$out"
# every verdict the broker can emit must be exported for t1560_2
vocab="$("$BROKER" --list-verdicts)"
assert_contains "case15: PREFLIGHT_CHECKOUT_FAILED is exported" "PREFLIGHT_CHECKOUT_FAILED" "$vocab"
assert_contains "case15: PREFLIGHT_HEAD_MISMATCH is exported" "PREFLIGHT_HEAD_MISMATCH" "$vocab"
assert_contains "case15: RETAINED is exported for begin" "RETAINED" "$vocab"

# ---------------------------------------------------------------------------
echo "--- Case 16: a failed release is its own machine-readable state ---"
# A leaked .gc makes stale_lock_release fail. Reporting the ordinary refusal
# verdict would tell the caller the lock is NOT held, so it would call neither
# finish nor abort, and the reservation would wedge with no verdict naming it.
free_lock
R16="$(new_repo r16)"; spawn_anchor A16
broker "$R16" "$A16" begin tA main aitask/tclean >/dev/null      # holds the lock
broker "$R16" "$A16" finish tA >/dev/null
# Re-acquire, then dirty the tree so the NEXT begin takes a pre-merge refusal,
# and leak the guard so its release cannot succeed.
broker "$R16" "$A16" begin tA main aitask/tclean2 >/dev/null
# A path that genuinely RELEASES (clean tree, nothing to abort) - the leaked
# guard is what makes that release fail. A path like ABORT_UNSAFE deliberately
# KEEPS the lock and never reaches the release at all.
mkdir -p "$LOCKD.gc"                                             # the leaked guard
out="$(broker "$R16" "$A16" abort tA)"
assert_contains "case16: a release that failed reports RETAINED, not the bare verdict" "RETAINED:" "$out"
assert_contains "case16: and preserves the original context inside it" "RELEASED_NO_MERGE" "$out"
assert_dir_exists "case16: the reservation really is still held, matching the verdict" "$LOCKD"
rmdir "$LOCKD.gc"                                                # the documented cure
free_lock

# ---------------------------------------------------------------------------
echo "--- Case 17: the dry-run emits an opaque, copy-safe holder token ---"
free_lock
R17="$(new_repo r17)"; spawn_anchor A17; spawn_anchor C17
broker "$R17" "$A17" begin tA main aitask/tclean >/dev/null
stop_anchor "$A17"
out="$(broker "$R17" "$C17" force-release)"
tok="${out#DRY_RUN:}"
assert_contains "case17: the dry-run verdict carries a token" "DRY_RUN:" "$out"
assert_contains_re "case17: the token is opaque and shell-safe (hex only)" "^[0-9a-f]+$" "$tok"
err="$(broker_err "$R17" "$C17" force-release)"
assert_contains "case17: the exact copy-safe --expect command is printed" "--yes --expect $tok" "$err"
out="$(broker "$R17" "$C17" force-release --yes --expect "$tok")"
assert_contains "case17: the printed token is accepted verbatim" "FORCE_RELEASED:tA" "$out"
free_lock

# ---------------------------------------------------------------------------
echo "--- Case 18: a tag named like the output branch (t2132) ---"
# `symbolic-ref --short HEAD` abbreviates by ambiguity: with tag `main` beside
# branch `main` it answers `heads/main`, which never equals the output branch.
free_lock
R18="$(new_repo r18)"; spawn_anchor A18
( cd "$R18" && git tag main ) >/dev/null 2>&1
short18="$( cd "$R18" && git symbolic-ref --short HEAD )"
assert_eq "case18: fixture: --short is ambiguous here" "heads/main" "$short18"
out="$(broker "$R18" "$A18" begin tA main aitask/tclean)"
assert_contains "case18: the preflight sees HEAD on the output branch" "MERGE_OK:" "$out"
out="$(broker "$R18" "$A18" finish tA)"
assert_eq "case18: finish releases" "RELEASED" "$out"
# The abort path compares HEAD with the recorded output branch after --abort.
R18b="$(new_repo r18b)"
( cd "$R18b" && git tag main ) >/dev/null 2>&1
out="$(broker "$R18b" "$A18" begin tA main aitask/tconf)"
assert_contains "case18: the conflicting merge parks" "MERGE_CONFLICT:" "$out"
out="$(broker "$R18b" "$A18" abort tA)"
assert_eq "case18: abort reaches a clean state on the output branch" "ABORTED" "$out"
free_lock

# ---------------------------------------------------------------------------
# t2167: the waiter polls on a LONG jittered interval (merge_lock.sh delta 4)
# and never probes a live holder under the .gc guard (delta 6). Cases 19-21 run
# with the seams OFF, so the production 30 s cadence is what is under test.
# ---------------------------------------------------------------------------
echo "--- Case 19: the wait budget clamps the poll ---"
free_lock; disable_seams
R19="$(new_repo r19)"; spawn_anchor A19; spawn_anchor B19
broker "$R19" "$A19" begin tA main aitask/tclean >/dev/null
t0=$(date +%s)
out="$( cd "$R19" && AIT_AGENT_PID="$B19" "$BROKER" begin tB main aitask/tclean2 --wait-secs 3 2>"$TMP/err19" )"
el=$(( $(date +%s) - t0 ))
assert_contains "case19: a lock held past the budget is refused, naming the holder" "BUSY:tA:" "$out"
assert_eq "case19: BUSY within budget + 2 s, not budget + a 30 s interval" "yes" "$([[ "$el" -le 5 ]] && echo yes || echo "no(${el}s)")"
assert_eq "case19: one poll inside a 3 s budget = exactly one WAITING line" "1" "$(grep -c '^WAITING:tA:' "$TMP/err19" || true)"
t0=$(date +%s)
out="$( cd "$R19" && AIT_AGENT_PID="$B19" "$BROKER" begin tB main aitask/tclean2 --wait-secs 0 2>"$TMP/err19b" )"
el=$(( $(date +%s) - t0 ))
assert_contains "case19: --wait-secs 0 is still one attempt" "BUSY:tA:" "$out"
assert_eq "case19: --wait-secs 0 never waits (no WAITING line)" "0" "$(grep -c '^WAITING:' "$TMP/err19b" || true)"
assert_eq "case19: --wait-secs 0 returns at once" "yes" "$([[ "$el" -le 1 ]] && echo yes || echo "no(${el}s)")"
broker "$R19" "$A19" finish tA >/dev/null

echo "--- Case 20: a lock freed mid-sleep is taken by the final attempt ---"
free_lock; disable_seams
R20="$(new_repo r20)"; spawn_anchor A20; spawn_anchor B20
broker "$R20" "$A20" begin tA main aitask/tclean >/dev/null
t0=$(date +%s)
set -m
( cd "$R20" && AIT_AGENT_PID="$B20" "$BROKER" begin tB main aitask/tclean2 --wait-secs 5 \
    >"$TMP/out20" 2>"$TMP/err20" ) &
b20=$!; BGPIDS="$BGPIDS$b20 "
set +m
# Bounded wait for B to be asleep in its (clamped) poll, then free the lock.
for _ in $(seq 1 50); do grep -q '^WAITING:' "$TMP/err20" 2>/dev/null && break; sleep 0.1; done
assert_eq "case20: B reported it is waiting before the release" "1" "$(grep -c '^WAITING:' "$TMP/err20" || true)"
broker "$R20" "$A20" finish tA >/dev/null
wait "$b20" 2>/dev/null || true
forget_worker "$b20"
assert_eq "case20: completed worker deregistered" " " "$BGPIDS"
el=$(( $(date +%s) - t0 ))
assert_contains "case20: the attempt at the deadline acquires the freed lock" "MERGE_OK:" "$(cat "$TMP/out20")"
assert_eq "case20: and returns within budget + 2 s" "yes" "$([[ "$el" -le 7 ]] && echo yes || echo "no(${el}s)")"
broker "$R20" "$B20" finish tB >/dev/null

echo "--- Case 21: the poll seam is marker-gated ---"
free_lock; disable_seams
R21="$(new_repo r21)"; spawn_anchor A21; spawn_anchor B21
broker "$R21" "$A21" begin tA main aitask/tclean >/dev/null
( cd "$R21" && AIT_AGENT_PID="$B21" AIT_MERGE_LOCK_POLL_MS=200 "$BROKER" begin tB main aitask/tclean2 --wait-secs 2 \
    >/dev/null 2>"$TMP/err21a" )
assert_eq "case21: AIT_MERGE_LOCK_POLL_MS is IGNORED without the marker" "1" "$(grep -c '^WAITING:' "$TMP/err21a" || true)"
enable_seams
( cd "$R21" && AIT_AGENT_PID="$B21" AIT_MERGE_LOCK_POLL_MS=200 "$BROKER" begin tB main aitask/tclean2 --wait-secs 2 \
    >/dev/null 2>"$TMP/err21b" )
n21="$(grep -c '^WAITING:' "$TMP/err21b" || true)"
assert_eq "case21: with the marker the short poll takes effect (>=3 polls)" "yes" "$([[ "$n21" -ge 3 ]] && echo yes || echo "no($n21)")"
# Leading zeros are DECIMAL: bash arithmetic would read "08" as invalid octal
# (abort, exit 1, no verdict) and "0500" as 320.
for v21 in 08 0500; do
    rc21=0
    out="$( cd "$R21" && AIT_AGENT_PID="$B21" AIT_MERGE_LOCK_POLL_MS="$v21" "$BROKER" begin tB main aitask/tclean2 --wait-secs 1 \
            2>"$TMP/err21c" )" || rc21=$?
    assert_eq "case21: POLL_MS=$v21 still yields a verdict with exit 0" "0" "$rc21"
    assert_contains "case21: POLL_MS=$v21 still yields BUSY" "BUSY:tA:" "$out"
    assert_contains "case21: POLL_MS=$v21 is read as decimal $((10#$v21)) ms" "poll interval $((10#$v21)) ms" "$(cat "$TMP/err21c")"
done
# An over-long value is not a seam value at all: the production cadence applies.
out="$( cd "$R21" && AIT_AGENT_PID="$B21" AIT_MERGE_LOCK_POLL_MS=99999999999999999999 "$BROKER" begin tB main aitask/tclean2 --wait-secs 1 \
        2>"$TMP/err21d" )"
assert_contains "case21: an over-long POLL_MS still yields BUSY" "BUSY:tA:" "$out"
assert_not_contains "case21: an over-long POLL_MS is ignored, not wrapped" "poll interval" "$(cat "$TMP/err21d")"
broker "$R21" "$A21" finish tA >/dev/null
disable_seams

# --- Bounded rendezvous (Cases 22 / 22c) ------------------------------------
# Each FIFO is held open READ-WRITE by this shell on a fixed fd, so the other
# side's open() never blocks and no EOF ever arrives. Hence two rules: every
# test-side read is `read -t` (a missed rendezvous FAILS, never hangs), and
# every signal in both directions is ONE newline-terminated line - a bare byte
# would make the bounded read time out although the rendezvous was reached.
# Fixed fd numbers rather than `exec {fd}<>` (bash 4.1+; the floor is 4.0).
rdv_read() {                       # <fd> -> the token, or TIMEOUT
    local tok=""
    if IFS= read -t 20 -r tok <&"$1"; then printf '%s' "$tok"; else printf 'TIMEOUT'; fi
}
reap_bounded() {                   # <pid>
    local p="$1"
    for _ in $(seq 1 100); do kill -0 "$p" 2>/dev/null || break; sleep 0.1; done
    stop_worker "$p"
}
# The lib-level waiter. Reports on the result FIFO: `P` on entering a holder
# probe (and parks there until released through G), `D` once
# merge_lock_acquire returned. MODE=wrap additionally parks it ONCE between the
# unguarded pre-probe and the guarded core (R1/G1).
waiter="$TMP/waiter.sh"
cat > "$waiter" <<'INNER'
set -u
PROJECT_DIR="$1"; R="$2"; G="$3"; MODE="${4:-plain}"; R1="${5:-}"; G1="${6:-}"
. "$PROJECT_DIR/.aitask-scripts/lib/terminal_compat.sh"
. "$PROJECT_DIR/.aitask-scripts/lib/merge_lock.sh"
lock_holder_liveness() { printf 'P\n' > "$R"; read -r _ < "$G"; printf 'alive'; }
if [[ "$MODE" == "wrap" ]]; then
    eval "_orig_stale_lock_acquire() $(declare -f stale_lock_acquire | tail -n +2)"
    _parked=0
    stale_lock_acquire() {
        if [[ "$_parked" -eq 0 ]]; then
            _parked=1; printf 'x\n' > "$R1"; read -r _ < "$G1"
        fi
        _orig_stale_lock_acquire "$@"
    }
fi
merge_lock_acquire tW main aitask/tclean2 "merge lock" && rc=0 || rc=$?
printf 'D\n' > "$R"
exit "$rc"
INNER

echo "--- Case 22: a waiter mid-probe cannot starve the holder's release ---"
# t2156: waiters probed a live holder UNDER the .gc guard, and the holder's
# finish - which needs the same guard for a bounded ~2 s - gave up and leaked a
# live reservation. Red control (recorded in the t2167 plan): with BOTH the
# unguarded pre-probe and the seam's instance gating removed the token is still
# P, but 22b sees the guard held and finish answers RETAINED.
free_lock
R22="$(new_repo r22)"; spawn_anchor A22; spawn_anchor W22
out="$(broker "$R22" "$A22" begin tA main aitask/tclean)"
assert_contains "case22: fixture: a live holder holds the lock" "MERGE_OK:" "$out"
rm -f "$TMP/fifo22_r" "$TMP/fifo22_g"; mkfifo "$TMP/fifo22_r" "$TMP/fifo22_g"
exec 7<>"$TMP/fifo22_r" 8<>"$TMP/fifo22_g"
set -m
AIT_AGENT_PID="$W22" bash "$waiter" "$PROJECT_DIR" "$TMP/fifo22_r" "$TMP/fifo22_g" plain \
    >/dev/null 2>"$TMP/w22.err" &
w22=$!; BGPIDS="$BGPIDS$w22 "
set +m
tok="$(rdv_read 7)"
assert_eq "case22: precondition - the waiter is parked inside a holder probe (D = it never probed)" "P" "$tok"
if [[ -e "$LOCKD.gc" ]]; then g22=held; else g22=free; fi
assert_eq "case22b: ...and that probe holds NO guard" "free" "$g22"
out="$(broker "$R22" "$A22" finish tA)"
assert_eq "case22: the holder's release wins while the waiter is mid-probe" "RELEASED" "$out"
printf 'x\n' >&8
tok="$(rdv_read 7)"
assert_eq "case22: the unparked waiter returns" "D" "$tok"
reap_bounded "$w22"
assert_eq "case22: completed waiter deregistered" " " "$BGPIDS"
exec 7>&- 8>&-
free_lock

echo "--- Case 22c: a holder published AFTER the unguarded probe is not probed under the guard ---"
# The waiter sees the lock ABSENT, then another session acquires before the
# waiter reaches the core. The core's failed mkdir runs the seam under the
# guard; without the instance gating it would probe the new LIVE holder there.
# Red control (recorded in the t2167 plan): gating removed, pre-probe kept ->
# token P and finish RETAINED.
free_lock
R22c="$(new_repo r22c)"; spawn_anchor A22c; spawn_anchor W22c
rm -f "$TMP/fifo22c_r" "$TMP/fifo22c_g" "$TMP/fifo22c_r1" "$TMP/fifo22c_g1"
mkfifo "$TMP/fifo22c_r" "$TMP/fifo22c_g" "$TMP/fifo22c_r1" "$TMP/fifo22c_g1"
exec 7<>"$TMP/fifo22c_r" 8<>"$TMP/fifo22c_g" 5<>"$TMP/fifo22c_r1" 6<>"$TMP/fifo22c_g1"
set -m
AIT_AGENT_PID="$W22c" bash "$waiter" "$PROJECT_DIR" "$TMP/fifo22c_r" "$TMP/fifo22c_g" wrap "$TMP/fifo22c_r1" "$TMP/fifo22c_g1" \
    >/dev/null 2>"$TMP/w22c.err" &
w22c=$!; BGPIDS="$BGPIDS$w22c "
set +m
tok="$(rdv_read 5)"
assert_eq "case22c: precondition - the waiter passed the absent-lock probe and is parked before the core" "x" "$tok"
out="$(broker "$R22c" "$A22c" begin tA main aitask/tclean)"
assert_contains "case22c: another session publishes a live holder in that window" "MERGE_OK:" "$out"
printf 'x\n' >&6
tok="$(rdv_read 7)"
assert_eq "case22c: the waiter returns busy WITHOUT probing that holder (P = probed under the guard)" "D" "$tok"
out="$(broker "$R22c" "$A22c" finish tA)"
assert_eq "case22c: the holder's release is not starved" "RELEASED" "$out"
assert_dir_not_exists "case22c: the lock really was released" "$LOCKD"
# Only on the red path is the waiter still parked in a probe: free it.
[[ "$tok" == "P" ]] && { printf 'x\n' >&8; printf 'x\n' >&8; printf 'x\n' >&8; }
reap_bounded "$w22c"
assert_eq "case22c: completed waiter deregistered" " " "$BGPIDS"
exec 7>&- 8>&- 5>&- 6>&-
free_lock

echo "--- Case 23: a same-session begin re-enters its own reservation ---"
free_lock; disable_seams
R23="$(new_repo r23)"; spawn_anchor A23; spawn_anchor B23
out="$(broker "$R23" "$A23" begin tA main aitask/tclean --wait-secs 0)"
assert_contains "case23: first begin merges" "MERGE_OK:" "$out"
out="$(broker "$R23" "$A23" begin tA main aitask/tclean --wait-secs 0)"
assert_contains "case23: a repeat begin, no finish between, re-enters (not BUSY on itself)" "MERGE_OK:" "$out"
t0=$(date +%s)
out="$(broker "$R23" "$A23" begin tA main aitask/tclean --wait-secs 5)"
el=$(( $(date +%s) - t0 ))
assert_contains "case23: with a wait budget it re-enters too" "MERGE_OK:" "$out"
assert_eq "case23: ...at once, instead of waiting out the budget on itself" "yes" "$([[ "$el" -le 2 ]] && echo yes || echo "no(${el}s)")"
out="$(broker "$R23" "$B23" begin tA main aitask/tclean --wait-secs 1)"
assert_contains "case23: a DIFFERENT session on the same task id is still refused" "BUSY:tA:" "$out"
out="$(broker "$R23" "$A23" finish tA)"
assert_eq "case23: the owner finishes" "RELEASED" "$out"
free_lock

# ===========================================================================
# sync-target (t2465): fast-forward the merge target under the mutex, to the
# commit the verb's OWN pre-lock fetch produced - never the shared origin/<b>.
# ===========================================================================

# new_sync_repo <name> — <base>/l (the shared root, on main), <base>/o.git (its
# origin) and <base>/w (a writer clone that advances origin). Both main and
# release exist on origin; l has fetched once, so it holds origin/* refs and a
# FETCH_HEAD that the verb must leave alone.
new_sync_repo() {
    local base="$TMP/$1"
    rm -rf "$base"; mkdir -p "$base"
    (
        cd "$base" || exit 1
        git init -q --bare -b main o.git
        git init -q -b main l
        cd l || exit 1
        git config user.email t@t; git config user.name t
        printf 'base\n' > f.txt; git add -A; git commit -qm base
        git branch release
        git remote add origin ../o.git
        git push -q origin main release
        git fetch -q origin
        cd .. || exit 1
        git clone -q o.git w || exit 1
        cd w || exit 1
        git config user.email t@t; git config user.name t
        git checkout -q release; git checkout -q main
    ) >/dev/null 2>&1
    printf '%s' "$base"
}
# advance <base> <branch> <name> — one new commit on origin/<branch>, via w.
advance() {
    ( cd "$1/w" || exit 1; git checkout -q "$2" && git pull -q --ff-only origin "$2" &&
      printf '%s\n' "$3" > "$3.txt" && git add -A && git commit -qm "$3" &&
      git push -q origin "$2" ) >/dev/null 2>&1
}
rev()        { git -C "$1" rev-parse --verify --quiet "$2" 2>/dev/null; }
sync_refs()  { git -C "$1" for-each-ref refs/aitask-sync | grep -c . || true; }
holder_triple() {
    printf '%s|%s|%s' "$(cat "$LOCKD/task_id" 2>/dev/null)" \
        "$(cat "$LOCKD/pid" 2>/dev/null)" "$(cat "$LOCKD/owner" 2>/dev/null)"
}

echo "--- Case S1: non-checked-out branch, normal mapping, stale tracking refs ---"
free_lock; disable_seams
SB="$(new_sync_repo s1)"; L="$SB/l"; spawn_anchor AS1
advance "$SB" release r1; advance "$SB" main m1
tip="$(rev "$SB/o.git" refs/heads/release)"
old="$(rev "$L" refs/heads/release)"
tr_main="$(rev "$L" refs/remotes/origin/main)"; tr_rel="$(rev "$L" refs/remotes/origin/release)"
fh_before="$(cat "$L/.git/FETCH_HEAD")"; fh_mtime="$(stat -c %Y "$L/.git/FETCH_HEAD")"
head_before="$(rev "$L" HEAD)"
out="$(broker "$L" "$AS1" sync-target 901 release --wait-secs 5)"
assert_eq "S1: SYNCED to the remote's NEW tip (freshness control)" "SYNCED:$old:$tip" "$out"
assert_eq "S1: local release moved to the fetched commit" "$tip" "$(rev "$L" refs/heads/release)"
assert_eq "S1: stale origin/release untouched (no opportunistic update)" "$tr_rel" "$(rev "$L" refs/remotes/origin/release)"
assert_eq "S1: stale origin/main untouched" "$tr_main" "$(rev "$L" refs/remotes/origin/main)"
assert_eq "S1: FETCH_HEAD content unchanged" "$fh_before" "$(cat "$L/.git/FETCH_HEAD")"
assert_eq "S1: FETCH_HEAD mtime unchanged" "$fh_mtime" "$(stat -c %Y "$L/.git/FETCH_HEAD")"
assert_eq "S1: HEAD still on main, not checked out" "main" "$(git -C "$L" symbolic-ref --short HEAD)"
assert_eq "S1: HEAD commit unchanged" "$head_before" "$(rev "$L" HEAD)"
assert_eq "S1: tree clean" "0" "$(git -C "$L" status --porcelain | grep -c . || true)"
assert_dir_not_exists "S1: the reservation was released" "$LOCKD"
assert_eq "S1: no private ref left behind" "0" "$(sync_refs "$L")"

echo "--- Case S2: already up to date / local ahead ---"
out="$(broker "$L" "$AS1" sync-target 901 release)"
assert_eq "S2: a second run is SYNC_UP_TO_DATE" "SYNC_UP_TO_DATE:$tip" "$out"
( cd "$L" || exit 1; git checkout -q release && printf 'loc\n' > loc.txt && git add -A &&
  git commit -qm loc && git checkout -q main ) >/dev/null 2>&1
ahead="$(rev "$L" refs/heads/release)"
out="$(broker "$L" "$AS1" sync-target 901 release)"
assert_eq "S2: local ahead of remote is UP_TO_DATE, not moved back" "SYNC_UP_TO_DATE:$ahead" "$out"
assert_eq "S2: local release kept its own commit" "$ahead" "$(rev "$L" refs/heads/release)"
assert_dir_not_exists "S2: released" "$LOCKD"

echo "--- Case S3: diverged ---"
advance "$SB" release r2
out="$(broker "$L" "$AS1" sync-target 901 release)"
assert_contains "S3: divergence is refused" "SYNC_DIVERGED:$ahead:" "$out"
assert_eq "S3: local release unchanged" "$ahead" "$(rev "$L" refs/heads/release)"
assert_dir_not_exists "S3: released" "$LOCKD"
assert_eq "S3: no private ref left behind" "0" "$(sync_refs "$L")"

echo "--- Case S4: the checked-out branch, then a dirty tree ---"
tip="$(rev "$SB/o.git" refs/heads/main)"; old="$(rev "$L" refs/heads/main)"
out="$(broker "$L" "$AS1" sync-target 901 main)"
assert_eq "S4: checked-out main fast-forwards" "SYNCED:$old:$tip" "$out"
assert_eq "S4: HEAD follows main" "$tip" "$(rev "$L" HEAD)"
assert_file_exists "S4: the working tree was updated" "$L/m1.txt"
advance "$SB" main m2
printf 'dirty\n' >> "$L/f.txt"
old="$(rev "$L" refs/heads/main)"
out="$(broker "$L" "$AS1" sync-target 901 main)"
assert_eq "S4: a dirty tracked tree refuses" "DIRTY_TREE:1" "$out"
assert_eq "S4: main unchanged on DIRTY_TREE" "$old" "$(rev "$L" refs/heads/main)"
assert_dir_not_exists "S4: released after DIRTY_TREE" "$LOCKD"
git -C "$L" checkout -q -- f.txt

echo "--- Case S5: narrow fetch mapping ---"
SB5="$(new_sync_repo s5)"; L5="$SB5/l"
git -C "$L5" config remote.origin.fetch '+refs/heads/main:refs/remotes/origin/main'
advance "$SB5" release r1
tip="$(rev "$SB5/o.git" refs/heads/release)"
tr_rel="$(rev "$L5" refs/remotes/origin/release)"
out="$(broker "$L5" "$AS1" sync-target 905 release)"
assert_contains "S5: narrow mapping still syncs to the real remote tip" ":$tip" "$out"
assert_eq "S5: local release at the remote tip" "$tip" "$(rev "$L5" refs/heads/release)"
assert_eq "S5: the stale origin/release is left as it was" "$tr_rel" "$(rev "$L5" refs/remotes/origin/release)"

echo "--- Case S6: a branch paused mid-rebase in a linked worktree ---"
SB6="$(new_sync_repo s6)"; L6="$SB6/l"
(
    cd "$L6" || exit 1
    git checkout -q release; printf 'rel\n' > f.txt; git commit -qam rel
    git push -q origin release
    git checkout -q -b side main; printf 'side\n' > f.txt; git commit -qam side
    git checkout -q main
    git worktree add -q ../lw release
    cd ../lw || exit 1
    git rebase side
) >/dev/null 2>&1
advance "$SB6" release r2
before="$(rev "$L6" refs/heads/release)"
assert_eq "S6 (fixture): the rebasing worktree lists as detached" "" \
    "$(git -C "$L6" worktree list --porcelain | grep -c '^branch refs/heads/release' | grep -v '^0$' || true)"
rb_dir="$(git -C "$SB6/lw" rev-parse --git-path rebase-merge)"
assert_dir_exists "S6 (fixture): the rebase is paused" "$rb_dir"
out="$(broker "$L6" "$AS1" sync-target 906 release)"
assert_contains "S6: git's branch-in-use check refuses the update" "SYNC_FAILED:" "$out"
assert_contains "S6: ...naming the branch" "release" "$out"
assert_eq "S6: release unchanged" "$before" "$(rev "$L6" refs/heads/release)"
assert_dir_exists "S6: the rebase state is intact" "$rb_dir"
assert_dir_not_exists "S6: released" "$LOCKD"
assert_eq "S6: no private ref left behind" "0" "$(sync_refs "$L6")"
git -C "$SB6/lw" rebase --abort >/dev/null 2>&1
out="$(broker "$L6" "$AS1" sync-target 906 release)"
assert_contains "S6: an attached foreign worktree is the readable early refusal" "PREFLIGHT_FOREIGN_WORKTREE:" "$out"
assert_dir_not_exists "S6: released after PREFLIGHT_FOREIGN_WORKTREE" "$LOCKD"

echo "--- Case S7: pre-lock refusals take no reservation ---"
# A foreign holder keeps the mutex for the whole case. A refusal that tried to
# acquire would wait out --wait-secs and say BUSY; a pre-lock one answers at
# once and leaves the holder exactly as it was.
free_lock
RZ="$(new_repo s7z)"; spawn_anchor AZ
out="$(broker "$RZ" "$AZ" begin tZ main aitask/tclean)"
assert_contains "S7 (fixture): a foreign begin holds the mutex" "MERGE_OK:" "$out"
held="$(holder_triple)"
git -C "$L" branch localonly >/dev/null 2>&1
lo="$(rev "$L" refs/heads/localonly)"
t0=$(date +%s)
out="$(broker "$L" "$AS1" sync-target 907 localonly --wait-secs 4)"
el=$(( $(date +%s) - t0 ))
assert_eq "S7: a missing remote branch fails the fetch (git exits 128)" "SYNC_FETCH_FAILED:128" "$out"
assert_eq "S7: ...local branch unchanged" "$lo" "$(rev "$L" refs/heads/localonly)"
assert_eq "S7: ...without waiting on the mutex" "yes" "$([[ "$el" -le 2 ]] && echo yes || echo "no(${el}s)")"
assert_eq "S7: ...holder untouched" "$held" "$(holder_triple)"
assert_eq "S7: ...no private ref left behind" "0" "$(sync_refs "$L")"
git -C "$L" remote set-url origin "$SB/nope.git"
rel="$(rev "$L" refs/heads/release)"
out="$(broker "$L" "$AS1" sync-target 907 release --wait-secs 4)"
assert_contains "S7: an unreachable remote fails the fetch" "SYNC_FETCH_FAILED:" "$out"
assert_eq "S7: ...ref unchanged" "$rel" "$(rev "$L" refs/heads/release)"
assert_eq "S7: ...holder untouched" "$held" "$(holder_triple)"
git -C "$L" remote set-url origin "$SB/o.git"
out="$(broker "$L" "$AS1" sync-target 907 'bad..name')"
assert_eq "S7: unsafe branch name" "UNSAFE_OUTPUT_BRANCH:bad..name" "$out"
out="$( cd "$L" && env -u TMUX -u TMUX_PANE AIT_AGENT_PID=1 "$BROKER" sync-target 907 release 2>/dev/null )"
assert_eq "S7: no session anchor" "NO_SESSION_ANCHOR" "$out"
assert_eq "S7: holder untouched after every pre-lock refusal" "$held" "$(holder_triple)"

echo "--- Case S8: contention - BUSY leaves the other holder intact ---"
advance "$SB" release r3
rel="$(rev "$L" refs/heads/release)"
out="$(broker "$L" "$AS1" sync-target 908 release --wait-secs 1)"
assert_contains "S8: another task's reservation makes it BUSY" "BUSY:tZ:" "$out"
assert_eq "S8: holder task, pid and owner token unchanged" "$held" "$(holder_triple)"
assert_eq "S8: release not moved while busy" "$rel" "$(rev "$L" refs/heads/release)"
assert_eq "S8: no private ref left behind" "0" "$(sync_refs "$L")"
out="$(broker "$RZ" "$AZ" finish tZ)"
assert_eq "S8: the holder still finishes normally" "RELEASED" "$out"

echo "--- Case S9: this task's own begin holds it - SYNC_HELD_BY_SELF ---"
free_lock
RS="$(new_repo s9)"; spawn_anchor AS9
out="$(broker "$RS" "$AS9" begin tS main aitask/tclean)"
assert_contains "S9 (fixture): own begin holds the mutex" "MERGE_OK:" "$out"
held="$(holder_triple)"
out="$(broker "$L" "$AS9" sync-target tS release --wait-secs 3)"
assert_eq "S9: a same-session sync never re-enters or releases a begin's hold" "SYNC_HELD_BY_SELF" "$out"
assert_eq "S9: holder task, pid and owner token unchanged" "$held" "$(holder_triple)"
out="$(broker "$RS" "$AS9" finish tS)"
assert_eq "S9: finish still releases it normally" "RELEASED" "$out"

echo "--- Case S10: vocabulary ---"
out="$("$BROKER" --list-verdicts)"
assert_contains "S10: --list-verdicts names sync-target" "sync-target: SYNCED SYNC_UP_TO_DATE" "$out"
free_lock

# ---------------------------------------------------------------------------
# handoff-repair: an in-flight exit after a repair in the shared root.
# ---------------------------------------------------------------------------
# new_wt_repo <name> -> a new_repo fixture plus a real worktree for aitask/tclean
new_wt_repo() {
    local r; r="$(new_repo "$1")"
    ( cd "$r" && git worktree add -q "$r/aiwork/tclean" aitask/tclean ) >/dev/null 2>&1
    printf '%s' "$r"
}
root_dirty() { ( cd "$1" || exit 1; git status --porcelain -uno | grep -c . || true ); }

echo "--- Case H0: control - finish with a repair left in the root strands it ---"
free_lock
RH0="$(new_wt_repo rh0)"; spawn_anchor AH0; spawn_anchor BH0
assert_contains "H0: merge lands" "MERGE_OK:" "$(broker "$RH0" "$AH0" begin tA main aitask/tclean)"
printf 'repaired\n' > "$RH0/clean.txt"
assert_eq "H0: release-and-stop without a hand-off releases" "RELEASED" "$(broker "$RH0" "$AH0" finish tA)"
assert_contains "H0: ...and the next task's begin is refused (the reported failure)" \
    "DIRTY_TREE:1" "$(broker "$RH0" "$BH0" begin tB main aitask/tclean2)"
free_lock

echo "--- Case H1: the repair moves to the task worktree; another task can merge ---"
RH1="$(new_wt_repo rh1)"; spawn_anchor AH1; spawn_anchor BH1
WH1="$RH1/aiwork/tclean"
assert_contains "H1: merge lands" "MERGE_OK:" "$(broker "$RH1" "$AH1" begin tA main aitask/tclean)"
printf 'repaired\n' > "$RH1/clean.txt"            # tracked, same blob on both sides
printf 'new fix\n' > "$RH1/newfix.txt"            # a file the repair created
out="$(broker "$RH1" "$AH1" handoff-repair tA tclean -- clean.txt newfix.txt)"
assert_contains "H1: the hand-off succeeds" "HANDED_OFF:" "$out"
assert_contains "H1: ...and names the task worktree" "$WH1" "$out"
patch="${out##*:}"
assert_file_exists "H1: the durable patch exists" "$patch"
assert_eq "H1: the tracked repair arrived byte-exact" "repaired" "$(cat "$WH1/clean.txt")"
assert_eq "H1: the new file arrived" "new fix" "$(cat "$WH1/newfix.txt")"
assert_eq "H1: the worktree index is untouched (edits are pending, not staged)" "" \
    "$( cd "$WH1" && git diff --cached --name-only )"
assert_eq "H1: the root's tracked file is back at HEAD" "clean" "$(cat "$RH1/clean.txt")"
assert_eq "H1: the root no longer holds the new file" "no" "$([[ -e "$RH1/newfix.txt" ]] && echo yes || echo no)"
assert_eq "H1: the root's tracked tree is clean" "0" "$(root_dirty "$RH1")"
assert_dir_exists "H1: the hand-off never releases" "$LOCKD"
assert_eq "H1: finish then releases" "RELEASED" "$(broker "$RH1" "$AH1" finish tA)"
assert_contains "H1: another task can now merge" "MERGE_OK:" \
    "$(broker "$RH1" "$BH1" begin tB main aitask/tclean2)"
broker "$RH1" "$BH1" finish tB >/dev/null
assert_eq "H1: the repair is still pending in the task worktree afterwards" "repaired" "$(cat "$WH1/clean.txt")"
free_lock

echo "--- Case H2: an unnamed tracked change refuses and moves nothing ---"
RH2="$(new_wt_repo rh2)"; spawn_anchor AH2
broker "$RH2" "$AH2" begin tA main aitask/tclean >/dev/null
printf 'repaired\n' > "$RH2/clean.txt"; printf 'other\n' > "$RH2/shared.txt"
assert_eq "H2: refused, counting the unnamed path" "REPAIR_UNNAMED_DIRTY:1" \
    "$(broker "$RH2" "$AH2" handoff-repair tA tclean -- clean.txt)"
assert_eq "H2: the root keeps both edits" "repaired other" "$(cat "$RH2/clean.txt") $(cat "$RH2/shared.txt")"
assert_eq "H2: the worktree is untouched" "clean" "$(cat "$RH2/aiwork/tclean/clean.txt")"
assert_dir_exists "H2: the reservation stays held" "$LOCKD"
free_lock

echo "--- Case H3: a repair that cannot apply to the task branch keeps everything ---"
RH3="$(new_wt_repo rh3)"; spawn_anchor AH3
broker "$RH3" "$AH3" begin tA main aitask/tclean >/dev/null
# shared.txt is 'ours' on main and 'base' on the task branch: the repair's
# context does not exist there, so the 3-way apply conflicts.
printf 'repaired\n' > "$RH3/shared.txt"
out="$(broker "$RH3" "$AH3" handoff-repair tA tclean -- shared.txt)"
assert_contains "H3: refused as an apply failure" "REPAIR_APPLY_FAILED:" "$out"
assert_file_exists "H3: ...naming a patch that exists" "${out##*:}"
assert_eq "H3: the root keeps the repair" "repaired" "$(cat "$RH3/shared.txt")"
# never rolled back: the count reports what the failed apply left in the tree
h3_left="$( cd "$RH3/aiwork/tclean" || exit 1; git status --porcelain --untracked-files=all -- shared.txt | grep -c . || true )"
h3_n="${out#REPAIR_APPLY_FAILED:}"; h3_n="${h3_n%%:*}"
assert_eq "H3: the verdict's count matches the worktree state" "$h3_left" "$h3_n"
assert_eq "H3: the 3-way conflict is reported and left in place, not deleted" "1" "$h3_n"
assert_dir_exists "H3: the reservation stays held" "$LOCKD"
free_lock

echo "--- Case H4: refusals before anything moves ---"
RH4="$(new_repo rh4)"; spawn_anchor AH4; spawn_anchor GH4
broker "$RH4" "$AH4" begin tA main aitask/tclean >/dev/null
assert_eq "H4: a clean root with nothing named is nothing to hand off" "NOTHING_TO_HAND_OFF" \
    "$(broker "$RH4" "$AH4" handoff-repair tA tclean)"
printf 'repaired\n' > "$RH4/clean.txt"
assert_eq "H4: no task worktree" "REPAIR_NO_WORKTREE:aitask/tclean" \
    "$(broker "$RH4" "$AH4" handoff-repair tA tclean -- clean.txt)"
assert_eq "H4: a traversing path" "REPAIR_PATH_INVALID:../x" \
    "$(broker "$RH4" "$AH4" handoff-repair tA tclean -- ../x)"
assert_eq "H4: an unchanged path" "REPAIR_PATH_UNCHANGED:shared.txt" \
    "$(broker "$RH4" "$AH4" handoff-repair tA tclean -- shared.txt)"
assert_contains "H4: another session cannot hand off" "NOT_OWNER_SESSION" \
    "$(broker "$RH4" "$GH4" handoff-repair tA tclean -- clean.txt)"
assert_eq "H4: the root still holds the repair" "repaired" "$(cat "$RH4/clean.txt")"
assert_dir_exists "H4: the reservation stays held" "$LOCKD"
out="$("$BROKER" --list-verdicts)"
assert_contains "H4: --list-verdicts names handoff-repair" "handoff-repair: HANDED_OFF NOTHING_TO_HAND_OFF" "$out"
free_lock

# patches_in <repo> -> how many hand-off patches the repo's git dir holds
patches_in() { find "$1/.git/aitask-repair" -name '*.patch' 2>/dev/null | wc -l | tr -d ' '; }

echo "--- Case H5: staged changes in the root are refused, never dropped ---"
RH5="$(new_wt_repo rh5)"; spawn_anchor AH5
broker "$RH5" "$AH5" begin tA main aitask/tclean >/dev/null
# (a) distinct staged and working edits of one file
( cd "$RH5" && printf 'staged\n' > clean.txt && git add clean.txt && printf 'working\n' > clean.txt )
assert_eq "H5a: staged + working edits are refused" "REPAIR_STAGED:1" \
    "$(broker "$RH5" "$AH5" handoff-repair tA tclean -- clean.txt)"
assert_eq "H5a: the staged content is still staged" "staged" "$( cd "$RH5" && git show :clean.txt )"
assert_eq "H5a: the working content is still there" "working" "$(cat "$RH5/clean.txt")"
assert_eq "H5a: the worktree is untouched" "clean" "$(cat "$RH5/aiwork/tclean/clean.txt")"
assert_eq "H5a: no patch was written" "0" "$(patches_in "$RH5")"
# (b) the working file matches HEAD again, but the index does not
printf 'clean\n' > "$RH5/clean.txt"
assert_eq "H5b: a staged-only change is refused, not nothing-to-hand-off" "REPAIR_STAGED:1" \
    "$(broker "$RH5" "$AH5" handoff-repair tA tclean)"
assert_dir_exists "H5: the reservation stays held" "$LOCKD"
free_lock

echo "--- Case H6: named paths are literal; directories are refused ---"
RH6="$(new_wt_repo rh6)"; spawn_anchor AH6
WH6="$RH6/aiwork/tclean"
broker "$RH6" "$AH6" begin tA main aitask/tclean >/dev/null
printf 'named\n' > "$RH6/fix[1].txt"
printf 'unnamed\n' > "$RH6/fix1.txt"          # matches fix[1].txt as a glob
out="$(broker "$RH6" "$AH6" handoff-repair tA tclean -- 'fix[1].txt')"
assert_contains "H6: the literal name hands off" "HANDED_OFF:" "$out"
assert_eq "H6: the named file arrived" "named" "$(cat "$WH6/fix[1].txt" 2>/dev/null)"
assert_eq "H6: the unnamed glob match never entered the worktree" "no" \
    "$([[ -e "$WH6/fix1.txt" ]] && echo yes || echo no)"
assert_not_contains "H6: ...nor the patch" "fix1.txt" "$(cat "${out##*:}")"
assert_eq "H6: the unnamed file stays in the root" "unnamed" "$(cat "$RH6/fix1.txt")"
assert_eq "H6: the named one left the root" "no" "$([[ -e "$RH6/fix[1].txt" ]] && echo yes || echo no)"
mkdir -p "$RH6/newdir"; printf 'x\n' > "$RH6/newdir/a.txt"
assert_eq "H6: a directory argument is refused" "REPAIR_PATH_INVALID:newdir" \
    "$(broker "$RH6" "$AH6" handoff-repair tA tclean -- newdir)"
assert_eq "H6: ...and its file was not moved" "no" "$([[ -e "$WH6/newdir/a.txt" ]] && echo yes || echo no)"
free_lock

echo "--- Case H7: a symbolic link is refused before anything is written ---"
RH7="$(new_wt_repo rh7)"; spawn_anchor AH7
broker "$RH7" "$AH7" begin tA main aitask/tclean >/dev/null
ln -s nowhere "$RH7/link"                       # dangling
out="$(broker "$RH7" "$AH7" handoff-repair tA tclean -- link)"
assert_eq "H7: a dangling link is a structured refusal" "REPAIR_PATH_SYMLINK:link" "$out"
assert_eq "H7: no patch was written" "0" "$(patches_in "$RH7")"
assert_eq "H7: the root link survives" "nowhere" "$(readlink "$RH7/link")"
assert_eq "H7: nothing reached the worktree" "no" "$([[ -L "$RH7/aiwork/tclean/link" ]] && echo yes || echo no)"
assert_dir_exists "H7: the reservation stays held" "$LOCKD"
free_lock

echo "--- Case H9: an ignored file at the destination is never touched ---"
RH9="$(new_wt_repo rh9)"; spawn_anchor AH9
WH9="$RH9/aiwork/tclean"
broker "$RH9" "$AH9" begin tA main aitask/tclean >/dev/null
# The task branch ignores local.cfg (committed after the merge, so the root
# does not); the worktree holds someone's ignored local.cfg.
( cd "$WH9" && printf 'local.cfg\n' > .gitignore && git add .gitignore && git commit -qm ignore ) >/dev/null 2>&1
printf 'precious\n' > "$WH9/local.cfg"
printf 'repair\n' > "$RH9/local.cfg"           # the repair creates the same path
out="$(broker "$RH9" "$AH9" handoff-repair tA tclean -- local.cfg)"
assert_eq "H9: an occupied destination is refused" "REPAIR_WORKTREE_DIRTY:1" "$out"
assert_eq "H9: the existing destination bytes survive" "precious" "$(cat "$WH9/local.cfg" 2>/dev/null)"
assert_eq "H9: the root keeps the repair" "repair" "$(cat "$RH9/local.cfg")"
assert_eq "H9: no patch was written" "0" "$(patches_in "$RH9")"
assert_dir_exists "H9: the reservation stays held" "$LOCKD"
free_lock

echo "--- Case H8: an unreadable repair is a structured refusal ---"
RH8="$(new_wt_repo rh8)"; spawn_anchor AH8
broker "$RH8" "$AH8" begin tA main aitask/tclean >/dev/null
printf 'repaired\n' > "$RH8/clean.txt"; chmod 000 "$RH8/clean.txt"
if [[ -r "$RH8/clean.txt" ]]; then
    echo "SKIP: H8 (running as a user who can read mode-000 files)"
else
    assert_eq "H8: unreadable -> REPAIR_PATH_UNREADABLE" "REPAIR_PATH_UNREADABLE:clean.txt" \
        "$(broker "$RH8" "$AH8" handoff-repair tA tclean -- clean.txt)"
    assert_eq "H8: no patch was written" "0" "$(patches_in "$RH8")"
fi
chmod 644 "$RH8/clean.txt"
free_lock

# ---------------------------------------------------------------------------
# --in-worktree: the merge runs in a linked worktree (a parent's integration
# worktree) under the same mutex, and recovery acts on that directory only.
# ---------------------------------------------------------------------------
# new_int_repo <name> -> main with an uncommitted edit; aitask/tint checked out
# in aiwork/tint; aitask/town (clean, own worktree) and aitask/tic (conflicts),
# both cut from it.
new_int_repo() {
    local r="$TMP/$1"
    rm -rf "$r"; mkdir -p "$r"
    (
        cd "$r" || exit 1
        git init -q -b main .
        git config user.email t@t; git config user.name t
        printf 'aiwork/\n' > .gitignore; printf 'base\n' > shared.txt
        git add -A; git commit -qm base
        git worktree add -q -b aitask/tint aiwork/tint main
        git worktree add -q -b aitask/town aiwork/town aitask/tint
        ( cd aiwork/town && printf 'own\n' > own.txt && git add -A && git commit -qm own )
        git worktree add -q -b aitask/tic aiwork/tic aitask/tint
        ( cd aiwork/tic && printf 'theirs\n' > shared.txt && git commit -qam theirs )
        ( cd aiwork/tint && printf 'ours\n' > shared.txt && git commit -qam ours )
        printf 'root edit\n' >> shared.txt
    ) >/dev/null 2>&1
    ( cd "$r" && pwd -P )
}
# tree_state <dir> -> HEAD, its branch, the index and every tracked edit, or the
# path of a new `unreadable.*` file when any of them could not be read. The failure
# is in the value because callers capture it and drop the status. mktemp keeps each
# marker unique for the run, so two failed reads never compare equal. If mktemp
# itself fails, a random marker still keeps the value from being empty.
tree_state() {
    (
        cd "$1" || exit 1
        set -o pipefail
        head="$(git rev-parse HEAD)" || exit 1
        rc=0; branch="$(git symbolic-ref -q HEAD)" || rc=$?
        [[ "$rc" -le 1 ]] || exit 1  # 1 is a detached HEAD, anything else an error
        index="$(git ls-files -s | cksum)" || exit 1
        edits="$(git diff HEAD | cksum)" || exit 1
        printf '%s\n' "$head" ${branch:+"$branch"} "$index" "$edits"
    ) || mktemp "$TMP/unreadable.XXXXXX" || echo "unreadable.$RANDOM$RANDOM"
}
# tree_change <saved state> <dir> -> same | changed | unreadable. The negative
# controls use it: a state that could not be read is not evidence of damage.
tree_change() {
    local now
    now="$(tree_state "$2")"
    if [[ -z "$1" || -z "$now" || "$1$now" == *unreadable.* ]]; then echo unreadable
    elif [[ "$1" == "$now" ]]; then echo same
    else echo changed; fi
}
branch_at() { git -C "$1" rev-parse --verify --quiet "refs/heads/$2" || echo missing; }
IW=(--in-worktree aiwork/tint)
# mutant <name> <sed expression> -> MUT, a broker that differs only there. An
# expression that changes nothing would make its control vacuous, so that fails.
mutant() {
    local d="$TMP/mut_$1" f
    mkdir -p "$d"
    for f in "$PROJECT_DIR/.aitask-scripts/"*; do ln -s "$f" "$d/"; done
    rm -f "$d/aitask_merge_task.sh"
    sed "$2" "$BROKER" > "$d/aitask_merge_task.sh"; chmod +x "$d/aitask_merge_task.sh"
    assert_eq "mutant $1: the broker really differs" "differs" \
        "$(cmp -s "$BROKER" "$d/aitask_merge_task.sh" && echo same || echo differs)"
    MUT="$d/aitask_merge_task.sh"
}
spawn_anchor AW; spawn_anchor BW

echo "--- Case W1: merge in the worktree; the main checkout is untouched ---"
free_lock; disable_seams
RW="$(new_int_repo rw1)"; IT="$RW/aiwork/tint"; before="$(tree_state "$RW")"
assert_contains "W1: the merge lands" "MERGE_OK:" "$(broker "$RW" "$AW" begin tA aitask/tint aitask/town "${IW[@]}")"
assert_eq "W1: the integration branch has the work" "own" "$(git -C "$RW" show aitask/tint:own.txt 2>/dev/null)"
assert_eq "W1: HEAD, index and edits of the main checkout are unchanged" "$before" "$(tree_state "$RW")"
assert_eq "W1: the directory is recorded" "$IT" "$(cat "$LOCKD/merge_dir")"
assert_contains "W1: a merge in the main checkout is excluded" "BUSY:tA:" "$(broker "$RW" "$BW" begin tB main aitask/tic)"
( cd "$RW/aiwork/town" && printf 'more\n' > more.txt && git add -A && git commit -qm more ) >/dev/null 2>&1
assert_contains "W1: the owner merges a second commit" "MERGE_OK:" "$(broker "$RW" "$AW" begin tA aitask/tint aitask/town "${IW[@]}")"
assert_eq "W1: ...and it is there" "more" "$(git -C "$RW" show aitask/tint:more.txt 2>/dev/null)"
rc=0; out="$(broker "$RW" "$AW" begin tA aitask/tint aitask/town)" || rc=$?
assert_eq "W1: re-entry for another directory is a refusal, not a verdict" "2:" "$rc:$out"
assert_contains "W1: ...and the reservation stays" "HELD:tA|" "$(broker "$RW" "$AW" status)"
out="$(broker "$RW" "$AW" cleanup tA town --task-complete)"
assert_eq "W1: cleanup deletes the branch although main lacks the work" "CLEANED" "$out"
assert_eq "W1: the branch is gone" "missing" "$(branch_at "$RW" aitask/town)"
assert_dir_not_exists "W1: its worktree is gone" "$RW/aiwork/town"
assert_dir_exists "W1: the integration worktree stays" "$IT"
assert_eq "W1: still nothing changed in the main checkout" "$before" "$(tree_state "$RW")"
broker "$RW" "$AW" finish tA >/dev/null

echo "--- Case W2: a merge in the main checkout excludes one in the worktree ---"
free_lock
RW="$(new_int_repo rw2)"; git -C "$RW" checkout -q -- shared.txt
assert_contains "W2: root merge" "MERGE_OK:" "$(broker "$RW" "$AW" begin tA main aitask/town)"
assert_contains "W2: the worktree merge waits" "BUSY:tA:" "$(broker "$RW" "$BW" begin tB aitask/tint aitask/town "${IW[@]}")"
broker "$RW" "$AW" finish tA >/dev/null

echo "--- Case W3: an unmerged commit keeps the branch ---"
free_lock
RW="$(new_int_repo rw3)"
broker "$RW" "$AW" begin tA aitask/tint aitask/town "${IW[@]}" >/dev/null
( cd "$RW/aiwork/town" && printf 'late\n' > late.txt && git add -A && git commit -qm late ) >/dev/null 2>&1
tip="$(branch_at "$RW" aitask/town)"
assert_eq "W3: partial, naming the branch it is checked against" "CLEANED_PARTIAL:BRANCH_KEPT=unmerged_into:aitask/tint" \
    "$(broker "$RW" "$AW" cleanup tA town --task-complete)"
assert_eq "W3: the commit is still reachable" "$tip" "$(branch_at "$RW" aitask/town)"
broker "$RW" "$AW" finish tA >/dev/null

echo "--- Case W4: refusals before the mutex ---"
free_lock
RW="$(new_int_repo rw4)"; git -C "$RW" branch aitask/tspare main
for bad in "$RW/aiwork/tint" "aiwork/../aiwork/tint" "aiwork/town" "aiwork/nothing" "" "."; do
    rc=0; out="$(broker "$RW" "$AW" begin tA aitask/tint aitask/town --in-worktree "$bad")" || rc=$?
    assert_eq "W4: '$bad' -> exit 2, no verdict" "2:" "$rc:$out"
    assert_dir_not_exists "W4: '$bad' takes no reservation" "$LOCKD"
done
git -C "$RW/aiwork/tint" checkout -q aitask/tspare
rc=0; broker "$RW" "$AW" begin tA aitask/tint aitask/town "${IW[@]}" >/dev/null || rc=$?
assert_eq "W4: a worktree on another branch is refused" "2" "$rc"
assert_eq "W4: ...and never switched" "refs/heads/aitask/tspare" "$(git -C "$RW/aiwork/tint" symbolic-ref HEAD)"
assert_eq "W4: nothing was merged" "missing" "$(git -C "$RW" rev-parse -q --verify aitask/tint:own.txt || echo missing)"

echo "--- Case W5: a dirty worktree; a conflict aborted from the main checkout ---"
free_lock
RW="$(new_int_repo rw5)"; IT="$RW/aiwork/tint"; before="$(tree_state "$RW")"
printf 'sibling\n' >> "$IT/shared.txt"
assert_eq "W5: the worktree's own edits refuse the merge" "DIRTY_TREE:1" "$(broker "$RW" "$AW" begin tA aitask/tint aitask/town "${IW[@]}")"
assert_dir_not_exists "W5: ...and release" "$LOCKD"
git -C "$IT" checkout -q -- shared.txt; clean="$(tree_state "$IT")"
assert_eq "W5: a conflict parks" "MERGE_CONFLICT:shared.txt" "$(broker "$RW" "$AW" begin tA aitask/tint aitask/tic "${IW[@]}")"
assert_eq "W5: abort cleans the worktree" "ABORTED" "$(broker "$RW" "$AW" abort tA)"
assert_eq "W5: the worktree is as before" "$clean" "$(tree_state "$IT")"
assert_eq "W5: the main checkout kept its edit" "$before" "$(tree_state "$RW")"

# park_dead <repo> - a conflict parked in the worktree by a session that died.
park_dead() {
    local dead; free_lock; spawn_anchor dead
    broker "$1" "$dead" begin tA aitask/tint aitask/tic "${IW[@]}" >/dev/null
    stop_anchor "$dead"
}
echo "--- Case W6: recovery after a dead holder acts on the worktree only ---"
RW="$(new_int_repo rw6)"; IT="$RW/aiwork/tint"; before="$(tree_state "$RW")"; clean="$(tree_state "$IT")"
park_dead "$RW"
dry="$(broker_err "$RW" "$BW" force-release)"
assert_contains "W6: the dry run names the directory" "merge dir: $IT" "$dry"
assert_contains "W6: ...and the remedy for the state THERE" "force-release --abort-merge --yes" "$dry"
assert_eq "W6: abort-merge recovers" "FORCE_RELEASED:tA" "$(broker "$RW" "$BW" force-release --abort-merge --yes)"
assert_eq "W6: the worktree is clean again" "$clean" "$(tree_state "$IT")"
assert_eq "W6: the main checkout kept its edit" "$before" "$(tree_state "$RW")"
park_dead "$RW"; rm -f "$(git -C "$IT" rev-parse --absolute-git-dir)/MERGE_HEAD"
assert_eq "W6: reset-hard recovers" "FORCE_RELEASED:tA" "$(broker "$RW" "$BW" force-release --reset-hard --yes)"
assert_eq "W6: reset-hard resets the worktree" "$clean" "$(tree_state "$IT")"
assert_eq "W6: ...and not the main checkout" "$before" "$(tree_state "$RW")"
# A damaged record must never read as "the main checkout". Each damage is applied
# to a fresh parked merge; the main checkout's edit and the parked worktree stay.
damage() {  # <kind>
    case "$1" in
        dir_empty)    : > "$LOCKD/merge_dir" ;;
        dir_missing)  rm "$LOCKD/merge_dir" ;;
        dir_relative) printf 'aiwork/tint\n' > "$LOCKD/merge_dir" ;;
        mode_empty)   : > "$LOCKD/merge_mode" ;;
        mode_missing) rm "$LOCKD/merge_mode" ;;
        mode_linked)  printf 'linked\n' > "$LOCKD/merge_mode" ;;
        mode_root)    printf 'root\n' > "$LOCKD/merge_mode" ;;
        both_missing) rm "$LOCKD/merge_dir" "$LOCKD/merge_mode" ;;
    esac
}
DAMAGES="dir_empty dir_missing dir_relative mode_empty mode_missing mode_root both_missing"
for kind in $DAMAGES; do
    park_dead "$RW"; damage "$kind"; parked="$(tree_state "$IT")"
    dry="$(broker_err "$RW" "$BW" force-release)"
    assert_not_contains "W6 $kind: the dry run arms no command" "--yes --expect" "$dry"
    assert_contains "W6 $kind: recovery refuses" "RECOVERY_FAILED:" "$(broker "$RW" "$BW" force-release --reset-hard --yes)"
    assert_eq "W6 $kind: the main checkout kept its edit" "$before" "$(tree_state "$RW")"
    assert_eq "W6 $kind: the parked worktree is as it was" "$parked" "$(tree_state "$IT")"
    assert_dir_exists "W6 $kind: the reservation is kept" "$LOCKD"
    git -C "$IT" merge --abort
done
# A live owner's own verbs refuse as well.
for kind in $DAMAGES; do
    free_lock
    broker "$RW" "$AW" begin tA aitask/tint aitask/tic "${IW[@]}" >/dev/null; damage "$kind"
    assert_contains "W6 $kind: abort refuses" "ABORT_FAILED:" "$(broker "$RW" "$AW" abort tA)"
    assert_eq "W6 $kind: handoff-repair refuses" "REPAIR_INTERNAL_ERROR:merge worktree unusable:none" "$(broker "$RW" "$AW" handoff-repair tA tic)"
    rc=0; out="$(broker "$RW" "$AW" begin tA aitask/tint aitask/tic "${IW[@]}")" || rc=$?
    assert_eq "W6 $kind: a repeated begin refuses" "2:" "$rc:$out"
    assert_eq "W6 $kind: the main checkout is untouched" "$before" "$(tree_state "$RW")"
    git -C "$IT" merge --abort
done
park_dead "$RW"; : > "$LOCKD/merge_dir"
mutant trustempty 's/^    merge_lock_tree "$1" || return 3$/    merge_lock_tree "$1" || { _MERGE_LOCK_MODE=legacy; return 0; }/'
( cd "$RW" && AIT_AGENT_PID="$BW" "$MUT" force-release --reset-hard --yes ) >/dev/null 2>&1
assert_eq "W6 control: trusting the damaged record loses the main checkout's edit" "changed" \
    "$(tree_change "$before" "$RW")"
free_lock; git -C "$IT" merge --abort 2>/dev/null || true
# A reservation written before the mode was recorded: trusted only where the main
# checkout is on the recorded output branch.
RW="$(new_int_repo rw6l)"; git -C "$RW" checkout -q -- shared.txt
spawn_anchor OLD6
broker "$RW" "$OLD6" begin tA main aitask/tic >/dev/null; stop_anchor "$OLD6"
rm "$LOCKD/merge_dir" "$LOCKD/merge_mode"; printf 'edit\n' >> "$RW/shared.txt"
assert_eq "W6 legacy: recovery works on the recorded branch" "FORCE_RELEASED:tA" "$(broker "$RW" "$BW" force-release --reset-hard --yes)"
# From a linked checkout "neither field" proves nothing, even when that checkout
# has the recorded output branch.
RW="$(new_int_repo rw6m)"; IT="$RW/aiwork/tint"
for kind in $DAMAGES; do
    park_dead "$RW"; damage "$kind"; parked="$(tree_state "$IT")"; mine="$(tree_state "$RW")"
    assert_contains "W6 $kind, from the linked checkout: recovery refuses" "RECOVERY_FAILED:" "$(broker "$IT" "$BW" force-release --abort-merge --yes)"
    assert_eq "W6 $kind, from the linked checkout: the parked merge is kept" "$parked" "$(tree_state "$IT")"
    git -C "$IT" merge --abort
    # The owner, back in the main checkout and without --in-worktree.
    free_lock; git -C "$RW" checkout -q -- shared.txt
    broker "$RW" "$AW" begin tA aitask/tint aitask/town "${IW[@]}" >/dev/null; damage "$kind"
    main="$(branch_at "$RW" main)"
    for src in aitask/tic aitask/town; do
        rc=0; out="$(broker "$RW" "$AW" begin tA main "$src")" || rc=$?
        assert_eq "W6 $kind: a root-side repeat ($src) refuses" "2:" "$rc:$out"
    done
    assert_eq "W6 $kind: ...and merges nothing into main" "$main" "$(branch_at "$RW" main)"
    assert_contains "W6 $kind: ...still held" "HELD:tA|" "$(broker "$RW" "$AW" status)"
    git -C "$RW" checkout -q main -- . ; printf 'root edit\n' >> "$RW/shared.txt"
done
# A genuine old root reservation: its owner may repeat the same merge only.
free_lock; RW="$(new_int_repo rw6n)"; git -C "$RW" checkout -q -- shared.txt
broker "$RW" "$AW" begin tA main aitask/town >/dev/null; rm "$LOCKD/merge_dir" "$LOCKD/merge_mode"
assert_contains "W6 legacy: the same merge can be repeated" "MERGE_OK:" "$(broker "$RW" "$AW" begin tA main aitask/town)"
rc=0; out="$(broker "$RW" "$AW" begin tA main aitask/tic)" || rc=$?
assert_eq "W6 legacy: another source is refused" "2:" "$rc:$out"
free_lock

echo "--- Case W6b: a merge in the main checkout, recovered from a linked one ---"
RW="$(new_int_repo rw6b)"; IT="$RW/aiwork/tint"; git -C "$RW" checkout -q -- shared.txt
( cd "$RW" && printf 'main line\n' > shared.txt && git commit -qam mainline ) >/dev/null 2>&1
mainclean="$(tree_state "$RW")"
printf 'linked edit\n' >> "$IT/shared.txt"; linked="$(tree_state "$IT")"
# armed <dry-run stderr> -> the flags of the command it printed
armed() { grep -o 'force-release .*--yes.*' <<<"$1" | tail -n 1 | tr -d "'\"" ; }
for how in abort-merge reset-hard; do
    spawn_anchor GONE6; broker "$RW" "$GONE6" begin tA main aitask/tic >/dev/null; stop_anchor "$GONE6"
    [[ "$how" == abort-merge ]] || { git -C "$RW" merge --abort; printf 'main edit\n' >> "$RW/shared.txt"; }
    dry="$(broker_err "$RW" "$BW" force-release)"
    assert_contains "W6b $how: the dry run names the main checkout" "merge dir: $RW" "$dry"
    assert_contains "W6b $how: ...and its remedy" "--$how" "$(armed "$dry")"
    assert_contains "W6b $how: a dry run from the linked checkout names the same one" "merge dir: $RW" "$(broker_err "$IT" "$BW" force-release)"
    # shellcheck disable=SC2046  # the printed flags, word by word
    assert_eq "W6b $how: the armed command, run in the linked checkout" "FORCE_RELEASED:tA" "$(broker "$IT" "$BW" $(armed "$dry"))"
    assert_eq "W6b $how: the linked checkout kept its edit" "$linked" "$(tree_state "$IT")"
    assert_eq "W6b $how: the main checkout was the one repaired" "$mainclean" "$(tree_state "$RW")"
done
broker "$RW" "$AW" begin tA main aitask/tic >/dev/null
assert_eq "W6b: the owner's abort from the linked checkout" "ABORTED" "$(broker "$IT" "$AW" abort tA)"
assert_eq "W6b: ...repairs the main checkout" "$mainclean" "$(tree_state "$RW")"
assert_eq "W6b: ...and not the linked one" "$linked" "$(tree_state "$IT")"
for kind in dir_empty dir_missing mode_empty mode_missing mode_linked; do
    spawn_anchor GONE6; broker "$RW" "$GONE6" begin tA main aitask/tic >/dev/null; stop_anchor "$GONE6"; damage "$kind"
    for at in "$RW" "$IT"; do
        assert_contains "W6b $kind: refused from ${at##*/}" "RECOVERY_FAILED:" "$(broker "$at" "$BW" force-release --abort-merge --yes)"
    done
    assert_eq "W6b $kind: the linked checkout kept its edit" "$linked" "$(tree_state "$IT")"
    git -C "$RW" merge --abort; free_lock
done

echo "--- Case W7: the merge directory is gone, or is something else ---"
RW="$(new_int_repo rw7)"; IT="$RW/aiwork/tint"; before="$(tree_state "$RW")"
park_dead "$RW"; mv "$IT" "$TMP/rw7_moved"
assert_eq "W7: gone -> released" "FORCE_RELEASED:tA" "$(broker "$RW" "$BW" force-release --yes)"
assert_eq "W7: ...touching no tree" "$before" "$(tree_state "$RW")"
mv "$TMP/rw7_moved" "$IT"; git -C "$IT" merge --abort
park_dead "$RW"; mv "$IT" "$TMP/rw7_moved"
F="$(new_int_repo rw7_foreign)"; git -C "$F" checkout -q -- .; git -C "$F" worktree remove --force aiwork/tint
git -C "$F" checkout -q aitask/tint; printf 'foreign edit\n' >> "$F/shared.txt"; mv "$F" "$IT"
foreign="$(tree_state "$IT")"
assert_contains "W7: another repository there -> refused" "RECOVERY_FAILED:" "$(broker "$RW" "$BW" force-release --reset-hard --yes)"
assert_eq "W7: its edits are untouched" "$foreign" "$(tree_state "$IT")"
assert_dir_exists "W7: the reservation is kept" "$LOCKD"

echo "--- Case W8: the worktree was switched to another branch ---"
RW="$(new_int_repo rw8)"; IT="$RW/aiwork/tint"; git -C "$RW" branch aitask/tspare main
switch_away() { git -C "$IT" checkout -qf aitask/tspare && printf 'precious\n' >> "$IT/shared.txt"; }
free_lock
broker "$RW" "$AW" begin tA aitask/tint aitask/town "${IW[@]}" >/dev/null; switch_away
moved="$(tree_state "$IT")"
assert_contains "W8: abort refuses" "ABORT_FAILED:merge worktree unusable" "$(broker "$RW" "$AW" abort tA)"
assert_dir_exists "W8: ...and keeps the reservation" "$LOCKD"
assert_eq "W8: handoff-repair refuses" "REPAIR_INTERNAL_ERROR:merge worktree unusable:none" "$(broker "$RW" "$AW" handoff-repair tA town)"
rc=0; out="$(broker "$RW" "$AW" begin tA aitask/tint aitask/town "${IW[@]}")" || rc=$?
assert_eq "W8: a repeated begin refuses" "2:" "$rc:$out"
assert_eq "W8: finish still releases" "RELEASED" "$(broker "$RW" "$AW" finish tA)"
assert_eq "W8: the other branch's edits survive" "$moved" "$(tree_state "$IT")"
git -C "$IT" checkout -qf aitask/tint
park_dead "$RW"; switch_away
dry="$(broker_err "$RW" "$BW" force-release)"
assert_contains "W8: the dry run says the state is unknown" "residue  : UNKNOWN" "$dry"
assert_not_contains "W8: ...and arms no command" "--yes --expect" "$dry"
assert_contains "W8: switched before the dry run -> refused" "RECOVERY_FAILED:" "$(broker "$RW" "$BW" force-release --reset-hard --yes)"
assert_eq "W8: the edits survive" "$moved" "$(tree_state "$IT")"
git -C "$IT" checkout -qf aitask/tint
park_dead "$RW"; enable_seams
export IT; export -f switch_away
out="$( cd "$RW" && AIT_AGENT_PID="$BW" AIT_MERGE_FORCE_HOOK_INGUARD=switch_away "$BROKER" force-release --reset-hard --yes 2>/dev/null )"
assert_contains "W8: switched after the dry run -> refused" "RECOVERY_FAILED:" "$out"
assert_eq "W8: the edits survive that too" "$moved" "$(tree_state "$IT")"
assert_dir_exists "W8: the reservation is kept" "$LOCKD"
mutant nobranch 's/ && \[\[ "$p" -ef \. \]\] \&\&$/ \&\&/; s/^    if p=.*_proven_worktree.*&&$/    if :  \&\&/'
( cd "$RW" && AIT_AGENT_PID="$BW" "$MUT" force-release --reset-hard --yes ) >/dev/null 2>&1
assert_eq "W8 control: comparing only the repository loses the edits" "changed" \
    "$(tree_change "$moved" "$IT")"
disable_seams

echo "--- Case W9: a tag named like the task branch ---"
free_lock
tag_repo() {
    RW="$(new_int_repo "$1")"
    ( cd "$RW" && git worktree add -q --detach aiwork/tagwork aitask/tint && cd aiwork/tagwork && \
      printf 'tag\n' > tag.txt && git add -A && git commit -qm tag && git tag aitask/town ) >/dev/null 2>&1
}
tag_repo rw9
assert_contains "W9: merges" "MERGE_OK:" "$(broker "$RW" "$AW" begin tA aitask/tint aitask/town "${IW[@]}")"
assert_eq "W9: the branch's work is in" "own" "$(cat "$RW/aiwork/tint/own.txt" 2>/dev/null)"
assert_file_not_exists "W9: the tag's is not" "$RW/aiwork/tint/tag.txt"
assert_eq "W9: cleanup still works" "CLEANED" "$(broker "$RW" "$AW" cleanup tA town --task-complete)"
# A repeat from inside the integration checkout, without the flag, is still that
# reservation's merge: the branch, never the tag.
free_lock; tag_repo rw9r
broker "$RW" "$AW" begin tA aitask/tint aitask/town "${IW[@]}" >/dev/null
( cd "$RW/aiwork/town" && printf 'fix\n' > fix.txt && git add -A && git commit -qm fix ) >/dev/null 2>&1
assert_contains "W9 repeat without the flag: merges" "MERGE_OK:" "$(broker "$RW/aiwork/tint" "$AW" begin tA aitask/tint aitask/town)"
assert_eq "W9 repeat without the flag: the child's fix is in" "fix" "$(cat "$RW/aiwork/tint/fix.txt" 2>/dev/null)"
assert_file_not_exists "W9 repeat without the flag: the tag's content is not" "$RW/aiwork/tint/tag.txt"
# The same for a first merge started inside a linked checkout.
free_lock; tag_repo rw9s
assert_contains "W9 flagless in a linked checkout: merges" "MERGE_OK:" "$(broker "$RW/aiwork/tint" "$AW" begin tA aitask/tint aitask/town)"
assert_eq "W9 flagless in a linked checkout: the branch's work is in" "own" "$(cat "$RW/aiwork/tint/own.txt" 2>/dev/null)"
assert_file_not_exists "W9 flagless in a linked checkout: the tag's content is not" "$RW/aiwork/tint/tag.txt"
free_lock; tag_repo rw9b
mutant shortname 's#"refs/heads/$task_branch" 2>&1#"$task_branch" 2>\&1#'
( cd "$RW/aiwork/tint" && AIT_AGENT_PID="$AW" "$MUT" begin tA aitask/tint aitask/town ) >/dev/null 2>&1
assert_file_exists "W9 control: the short name merges the tag" "$RW/aiwork/tint/tag.txt"
# With the flag the branch is resolved to a commit first, so that is where a short name
# would pick the tag.
free_lock; tag_repo rw9c
mutant shortpin 's#:-$(_branch_tip "$task_branch")}#:-$(git rev-parse "$task_branch^{commit}")}#'
( cd "$RW" && AIT_AGENT_PID="$AW" "$MUT" begin tA aitask/tint aitask/town "${IW[@]}" ) >/dev/null 2>&1
assert_file_exists "W9 control: the short name resolves to the tag" "$RW/aiwork/tint/tag.txt"

echo "--- Case W10: the worktree is replaced while begin waits ---"
# swap_during_wait <name> <broker> - tH holds the mutex; tA's begin has printed
# WAITING; the worktree becomes another repository with the same branch names;
# then the mutex is freed. Sets OUT10 and the before states.
swap_during_wait() {
    local pid _
    free_lock; enable_seams
    RW="$(new_int_repo "$1")"; IT="$RW/aiwork/tint"
    git -C "$RW" checkout -q -- shared.txt
    F="$(new_int_repo "$1_f")"; git -C "$F" worktree remove --force aiwork/tint
    git -C "$F" checkout -q -- .; git -C "$F" checkout -q aitask/tint
    broker "$RW" "$BW" begin tH main aitask/tic >/dev/null
    set -m
    ( cd "$RW" && AIT_AGENT_PID="$AW" AIT_MERGE_LOCK_POLL_MS=300 "$2" begin tA aitask/tint aitask/town "${IW[@]}" \
        --wait-secs 30 >"$TMP/o10" 2>"$TMP/e10" ) &
    pid=$!; BGPIDS="$BGPIDS$pid "
    set +m
    for _ in $(seq 1 100); do grep -q '^WAITING:' "$TMP/e10" 2>/dev/null && break; sleep 0.1; done
    assert_eq "$1: begin was waiting before the swap" "yes" "$(grep -q '^WAITING:' "$TMP/e10" && echo yes || echo no)"
    mv "$IT" "$TMP/$1_moved"; mv "$F" "$IT"
    foreign="$(tree_state "$IT")"; mine="$(tree_state "$RW")"
    refs="$(git -C "$RW" for-each-ref; git -C "$IT" for-each-ref)"
    broker "$RW" "$BW" finish tH >/dev/null
    reap_bounded "$pid"
    OUT10="$(cat "$TMP/o10")"
    disable_seams
}
swap_during_wait rw10 "$BROKER"
assert_contains "W10: refused as a released pre-flight" "PREFLIGHT_CHECKOUT_FAILED:merge worktree changed while waiting" "$OUT10"
assert_eq "W10: the mutex is free" "FREE" "$(broker "$RW" "$AW" status)"
assert_eq "W10: the other repository is untouched" "$foreign" "$(tree_state "$IT")"
assert_eq "W10: the main checkout is untouched" "$mine" "$(tree_state "$RW")"
assert_eq "W10: no ref moved in either" "$refs" "$(git -C "$RW" for-each-ref; git -C "$IT" for-each-ref)"
mutant noprove 's/^    if ! _enter_merge_dir "$merge_dir" "$out_branch"; then$/    if [[ -n "$merge_dir" ]] \&\& ! cd "$merge_dir"; then/'
swap_during_wait rw10c "$MUT"
assert_eq "W10 control: without the second proof the other repository gets the merge" "changed" \
    "$(tree_change "$foreign" "$IT")"

echo "--- Case W11: cleanup --branch, and the foreign-worktree refusal ---"
free_lock
RW="$(new_int_repo rw11)"; git -C "$RW" checkout -q -- shared.txt
assert_eq "W11: without the flag the held branch is refused" "PREFLIGHT_FOREIGN_WORKTREE:$RW/aiwork/tint" \
    "$(broker "$RW" "$AW" begin tP aitask/tint aitask/town)"
assert_dir_not_exists "W11: ...and released" "$LOCKD"
broker "$RW" "$AW" begin tP main aitask/tint >/dev/null
assert_eq "W11: the default name does not match the record" "TARGET_MISMATCH:aitask/tint" "$(broker "$RW" "$AW" cleanup tP tparent --task-complete)"
assert_eq "W11: neither does another branch" "TARGET_MISMATCH:aitask/tint" "$(broker "$RW" "$AW" cleanup tP tparent --task-complete --branch aitask/town)"
rc=0; broker "$RW" "$AW" cleanup tP tparent --task-complete --branch 'a b' >/dev/null || rc=$?
assert_eq "W11: an invalid name is a usage error" "2" "$rc"
rec="$(cat "$LOCKD/task_branch")"; : > "$LOCKD/task_branch"
assert_eq "W11: nothing recorded proves nothing" "TARGET_MISMATCH:none" "$(broker "$RW" "$AW" cleanup tP tparent --task-complete --branch aitask/tint)"
printf '%s\n' "$rec" > "$LOCKD/task_branch"
assert_eq "W11: the recorded branch is torn down" "CLEANED" "$(broker "$RW" "$AW" cleanup tP tparent --task-complete --branch aitask/tint)"
assert_eq "W11: branch gone" "missing" "$(branch_at "$RW" aitask/tint)"
free_lock

echo "--- Case W12: cleanup removes only the worktree that holds the branch ---"
free_lock
RW="$(new_int_repo rw12)"
( cd "$RW" && git worktree move aiwork/town aiwork/elsewhere && git worktree add -q -b other aiwork/town main && \
  printf 'secret.env\n' >> "$(git rev-parse --git-common-dir)/info/exclude" && printf 'keep\n' > aiwork/town/secret.env ) >/dev/null 2>&1
broker "$RW" "$AW" begin tA aitask/tint aitask/town "${IW[@]}" >/dev/null
assert_eq "W12: cleaned" "CLEANED" "$(broker "$RW" "$AW" cleanup tA town --task-complete)"
assert_dir_not_exists "W12: the child's moved worktree is gone" "$RW/aiwork/elsewhere"
assert_eq "W12: ...and its branch" "missing" "$(branch_at "$RW" aitask/town)"
assert_eq "W12: an ignored file in the unrelated directory survives" "keep" "$(cat "$RW/aiwork/town/secret.env" 2>/dev/null)"
assert_contains "W12: its registration survives" "worktree $RW/aiwork/town" "$(git -C "$RW" worktree list --porcelain)"
broker "$RW" "$AW" finish tA >/dev/null
RW="$(new_int_repo rw12b)"
broker "$RW" "$AW" begin tA aitask/tint aitask/town "${IW[@]}" >/dev/null
: > "$LOCKD/task_branch"
assert_eq "W12: no recorded source -> nothing is removed" "TARGET_MISMATCH:none" "$(broker "$RW" "$AW" cleanup tA town --task-complete)"
assert_dir_exists "W12: ...the worktree stays" "$RW/aiwork/town"

for kind in $DAMAGES; do
    free_lock; RW="$(new_int_repo "rw12_$kind")"
    ( cd "$RW" && git worktree move aiwork/town aiwork/elsewhere && git worktree add -q -b other aiwork/town main && \
      printf 'secret.env\n' >> "$(git rev-parse --git-common-dir)/info/exclude" && printf 'keep\n' > aiwork/town/secret.env ) >/dev/null 2>&1
    broker "$RW" "$AW" begin tA aitask/tint aitask/town "${IW[@]}" >/dev/null; damage "$kind"
    assert_eq "W12 $kind: cleanup does not run" "CLEANED_PARTIAL:cleanup_did_not_run" "$(broker "$RW" "$AW" cleanup tA town --task-complete)"
    assert_eq "W12 $kind: the unrelated worktree survives" "keep" "$(cat "$RW/aiwork/town/secret.env" 2>/dev/null)"
    assert_dir_exists "W12 $kind: so does the child's" "$RW/aiwork/elsewhere"
    assert_eq "W12 $kind: nor from the integration checkout" "CLEANED_PARTIAL:cleanup_did_not_run" "$(broker "$RW/aiwork/tint" "$AW" cleanup tA town --task-complete)"
    assert_eq "W12 $kind: the unrelated worktree survives that too" "keep" "$(cat "$RW/aiwork/town/secret.env" 2>/dev/null)"
done

echo "--- Case W13: a repeated begin may not change the source ---"
free_lock
RW="$(new_int_repo rw13)"; git -C "$RW" branch aitask/tother "$(git -C "$RW" commit-tree -p aitask/tint -m other 'aitask/tint^{tree}')"
broker "$RW" "$AW" begin tA aitask/tint aitask/town "${IW[@]}" >/dev/null
tip="$(branch_at "$RW" aitask/tint)"
rc=0; out="$(broker "$RW" "$AW" begin tA aitask/tint aitask/tother "${IW[@]}")" || rc=$?
assert_eq "W13: another source is a refusal, not a verdict" "2:" "$rc:$out"
assert_eq "W13: nothing was merged" "$tip" "$(branch_at "$RW" aitask/tint)"
assert_contains "W13: the reservation stays" "HELD:tA|" "$(broker "$RW" "$AW" status)"
assert_eq "W13: ...and records the first source" "aitask/town" "$(cat "$LOCKD/task_branch")"
broker "$RW" "$AW" finish tA >/dev/null

echo "--- Case W14: a relative lock base is one mutex for every worktree ---"
# The base is resolved against the main checkout the SCRIPT belongs to, so these
# repositories need the framework installed: in the main checkout and, as in any
# real worktree, in the linked one.
install_fw() {  # <checkout>
    local f
    mkdir -p "$1/.aitask-scripts/lib"
    for f in "$PROJECT_DIR/.aitask-scripts/"*; do [[ -f "$f" ]] && ln -s "$f" "$1/.aitask-scripts/"; done
    for f in "$PROJECT_DIR/.aitask-scripts/lib/"*; do [[ -f "$f" ]] && ln -s "$f" "$1/.aitask-scripts/lib/"; done
}
# rel_broker <TMPDIR|AITASKS_LOCK_DIR> <checkout> <anchor> <args...>
rel_broker() {
    local var="$1" at="$2" pid="$3"; shift 3
    ( cd "$at" && unset AITASKS_LOCK_DIR && export "$var=reltmp" && \
      AIT_AGENT_PID="$pid" ./.aitask-scripts/aitask_merge_task.sh "$@" 2>/dev/null )
}
for var in TMPDIR AITASKS_LOCK_DIR; do
    RW="$(new_int_repo "rw14_$var")"; IT="$RW/aiwork/tint"; mkdir "$RW/reltmp"
    printf '.aitask-scripts/\nreltmp/\n' >> "$RW/.git/info/exclude"
    install_fw "$RW"; install_fw "$IT"; git -C "$RW" checkout -q -- shared.txt
    printf 'edit\n' >> "$IT/shared.txt"
    assert_eq "W14 $var: a dirty worktree refuses" "DIRTY_TREE:1" "$(rel_broker "$var" "$RW" "$AW" begin tA aitask/tint aitask/town "${IW[@]}")"
    assert_eq "W14 $var: ...and really releases" "FREE" "$(rel_broker "$var" "$RW" "$AW" status)"
    git -C "$IT" checkout -q -- shared.txt
    assert_contains "W14 $var: a conflict parks" "MERGE_CONFLICT:" "$(rel_broker "$var" "$RW" "$AW" begin tA aitask/tint aitask/tic "${IW[@]}")"
    assert_contains "W14 $var: held" "HELD:tA|" "$(rel_broker "$var" "$RW" "$AW" status)"
    assert_eq "W14 $var: abort" "ABORTED" "$(rel_broker "$var" "$RW" "$AW" abort tA)"
    assert_eq "W14 $var: ...and really releases" "FREE" "$(rel_broker "$var" "$RW" "$AW" status)"
    spawn_anchor GONE14
    rel_broker "$var" "$RW" "$GONE14" begin tA aitask/tint aitask/tic "${IW[@]}" >/dev/null
    stop_anchor "$GONE14"
    assert_eq "W14 $var: recovery after a dead holder" "FORCE_RELEASED:tA" "$(rel_broker "$var" "$RW" "$BW" force-release --abort-merge --yes)"
    assert_eq "W14 $var: ...and really releases" "FREE" "$(rel_broker "$var" "$RW" "$AW" status)"
    # The other session runs its own copy, from inside the linked checkout.
    assert_contains "W14 $var: a merge from the main checkout" "MERGE_OK:" "$(rel_broker "$var" "$RW" "$AW" begin tA main aitask/town)"
    assert_contains "W14 $var: the linked checkout sees it held" "HELD:tA|" "$(rel_broker "$var" "$IT" "$BW" status)"
    tip="$(branch_at "$RW" aitask/tint)"
    assert_contains "W14 $var: a competing begin there waits" "BUSY:tA:" "$(rel_broker "$var" "$IT" "$BW" begin tB aitask/tint aitask/town)"
    assert_eq "W14 $var: ...and merges nothing" "$tip" "$(branch_at "$RW" aitask/tint)"
    rel_broker "$var" "$RW" "$AW" finish tA >/dev/null
    assert_contains "W14 $var: once free it merges" "MERGE_OK:" "$(rel_broker "$var" "$IT" "$BW" begin tB aitask/tint aitask/town)"
    assert_contains "W14 $var: ...and excludes the main checkout" "BUSY:tB:" "$(rel_broker "$var" "$RW" "$AW" begin tA main aitask/tic)"
    rel_broker "$var" "$IT" "$BW" finish tB >/dev/null
    assert_dir_not_exists "W14 $var: no second lock base in the worktree" "$IT/reltmp"
done
free_lock

echo "========================="
echo "Results: $PASS/$TOTAL passed, $FAIL failed"
[[ "$FAIL" -gt 0 ]] && exit 1
echo "All tests PASSED"
