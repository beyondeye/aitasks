#!/usr/bin/env bash
# test_pick_own_expect_status.sh - aitask_pick_own.sh --expect-status (t1663_4).
# Run: bash tests/test_pick_own_expect_status.sh
#
# The task-workflow premise prompt (Step 3 Check 7) decides about a task BEFORE
# it is claimed, from a status read before any lock existed. A claim made on
# that decision must therefore re-validate the status UNDER the lock, from task
# data re-synced UNDER the lock, before it writes anything: otherwise a status
# changed meanwhile by a session that has since released the lock (Postponed,
# Done) is silently overwritten with Implementing.
#
# WINDOW CONTROL, without a production hook. The interesting change lands AFTER
# the claim's initial sync_remote (which would already import it) and BEFORE the
# under-lock refresh. The fixture's .aitask-scripts/aitask_lock.sh is a wrapper
# that execs the real script (aitask_lock.real.sh) and, on `--lock` only, first
# runs a one-shot per-case action file. A fixture-only override appended to the
# copied lib/task_utils.sh makes _task_pull_rebase fail while a marker file
# exists, so only the under-lock sync can fail. Both live in the throwaway
# fixture; nothing outside it is touched.
#
# Every refusal case asserts the four things a refused claim must not change:
# the task file bytes, the contributor list bytes, the absence of a claim
# commit, and a free lock afterwards. The no-flag control shows the gate -- not
# the fixture -- is what refuses.
#
# SRC (default: this checkout's .aitask-scripts) lets a scratch mirror run the
# suite against a mutated copy (the red proofs in the t1663_4 plan).

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

# shellcheck source=lib/test_scaffold.sh
. "$PROJECT_DIR/tests/lib/test_scaffold.sh"
# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
# One registered temp root: factories run as `$(new_fixture)`, so a
# CLEANUP_DIRS append inside them would die with the subshell (t2055).
# shellcheck source=lib/fixture_root.sh
. "$PROJECT_DIR/tests/lib/fixture_root.sh"

SRC="${SRC:-$PROJECT_DIR/.aitask-scripts}"

PASS=0
FAIL=0
TOTAL=0
CLEANUP_DIRS=()
# This run's $TMPDIR writes (lock bases, logs, mktemps) land under one root
# that cleanup removes (t2302). The trap owns it on early exits; a later suite
# trap that drains CLEANUP_DIRS takes over from it.
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"
run_tmpdir_init test_pick_own_expect_status
CLEANUP_DIRS+=("$RUN_TMPDIR")
trap run_tmpdir_cleanup EXIT

# Live "other session" processes started by case 9; killed on exit.
HOLDER_PIDS=()
cleanup() {
    local d p
    for p in "${HOLDER_PIDS[@]+"${HOLDER_PIDS[@]}"}"; do kill "$p" 2>/dev/null || true; done
    for d in "${CLEANUP_DIRS[@]+"${CLEANUP_DIRS[@]}"}"; do rm -rf "$d"; done
}
trap cleanup EXIT

check() {
    local desc="$1" expected="$2" actual="$3"
    TOTAL=$((TOTAL + 1))
    if [[ "$expected" == "$actual" ]]; then
        PASS=$((PASS + 1))
    else
        FAIL=$((FAIL + 1))
        echo "FAIL: $desc (expected '$expected', got '$actual')"
    fi
}

TASK_REL="aitasks/t1_claim_me.md"
OTHER_REL="aitasks/t2_other.md"
EMAILS_REL="aitasks/metadata/emails.txt"

# --- Fixture ---------------------------------------------------------------

# new_fixture -> echoes <tmp>; <tmp>/a and <tmp>/b are clones of <tmp>/remote.git.
new_fixture() {
    local tmp
    tmp="$(fixture_mktemp_d test_expect_status)" || return 1
    git init --bare --quiet "$tmp/remote.git"
    git clone --quiet "$tmp/remote.git" "$tmp/a" 2>/dev/null
    (
        cd "$tmp/a" || exit 1
        git config user.email "a@test.com"
        git config user.name "A"
        git config commit.gpgsign false
        mkdir -p aitasks/archived aitasks/metadata aiplans
        cat > "$TASK_REL" <<'TASK'
---
priority: medium
effort: medium
depends: []
issue_type: feature
status: Ready
labels: []
created_at: 2026-01-01 00:00
updated_at: 2026-01-01 00:00
---

Task under claim.
TASK
        echo "seed@test.com" > "$EMAILS_REL"
        # A second task, for the shared-checkout case (9): another session's
        # uncommitted edit to it is what blocks the guarded claim of t1.
        printf -- '---\nstatus: Implementing\n---\n\nOther session.\n' > "$OTHER_REL"
        setup_fake_aitask_repo "$PWD"
        cp "$SRC/aitask_lock.sh" .aitask-scripts/aitask_lock.real.sh
        cp "$SRC/aitask_pick_own.sh" "$SRC/aitask_update.sh" "$SRC/aitask_task_commit.sh" .aitask-scripts/
        cp "$SRC/lib/task_utils.sh" "$SRC/lib/pid_anchor.sh" "$SRC/lib/archive_utils.sh" \
            "$SRC/lib/task_yaml.py" "$SRC/lib/guarded_merge.sh" .aitask-scripts/lib/
        cp "$PROJECT_DIR/ait" . 2>/dev/null || true

        # The window wrapper (see the header).
        cat > .aitask-scripts/aitask_lock.sh <<'WRAP'
#!/usr/bin/env bash
if [[ "${1:-}" == "--lock" && -n "${EXPECT_TEST_ACTION:-}" && -f "$EXPECT_TEST_ACTION" ]]; then
    bash "$EXPECT_TEST_ACTION" >/dev/null 2>&1 || true
    rm -f "$EXPECT_TEST_ACTION"
fi
# Case 9g: a listing that starts LOCKS_OK and then degrades to LOCKS_UNAVAILABLE.
if [[ "${1:-}" == "--list" && -n "${EXPECT_TEST_LIST_DEGRADED:-}" ]]; then
    "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/aitask_lock.real.sh" "$@"
    echo "LOCKS_UNAVAILABLE"
    exit 0
fi
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/aitask_lock.real.sh" "$@"
WRAP
        # The fixture-only pull failure (see the header).
        cat >> .aitask-scripts/lib/task_utils.sh <<'OVERRIDE'

# --- test fixture override (tests/test_pick_own_expect_status.sh) ---
eval "_fixture_orig_task_pull_rebase() $(declare -f _task_pull_rebase | tail -n +2)"
_task_pull_rebase() {
    if [[ -n "${EXPECT_TEST_FAIL_MARK:-}" && -f "$EXPECT_TEST_FAIL_MARK" ]]; then
        echo "error: simulated pull failure (fixture)" >&2
        return 1
    fi
    _fixture_orig_task_pull_rebase "$@"
}
# t1956: the recovery path fetches explicitly before deciding; the same mark
# fails that fetch, so the under-lock sync still fails whichever route it takes.
eval "_fixture_orig_task_sync_fetch() $(declare -f _task_sync_fetch | tail -n +2)"
_task_sync_fetch() {
    if [[ -n "${EXPECT_TEST_FAIL_MARK:-}" && -f "$EXPECT_TEST_FAIL_MARK" ]]; then
        echo "error: simulated fetch failure (fixture)"
        return 1
    fi
    _fixture_orig_task_sync_fetch "$@"
}
# Case 10h: a one-shot action right after a task_sync returns, armed by the lock
# wrapper's action (so it fires after the UNDER-LOCK sync only).
eval "_fixture_orig_task_sync() $(declare -f task_sync | tail -n +2)"
task_sync() {
    _fixture_orig_task_sync "$@"
    if [[ -n "${EXPECT_TEST_AFTER_SYNC:-}" && -f "${EXPECT_TEST_AFTER_SYNC}.armed" ]]; then
        rm -f "${EXPECT_TEST_AFTER_SYNC}.armed"
        bash "$EXPECT_TEST_AFTER_SYNC" >/dev/null 2>&1 || true
    fi
    return 0
}
OVERRIDE
        chmod +x .aitask-scripts/*.sh ait 2>/dev/null || true
        git add -A
        git commit -q -m "Initial setup"
        git push -q 2>/dev/null
        ./.aitask-scripts/aitask_lock.sh --init >/dev/null 2>&1
    ) || return 1
    git clone --quiet "$tmp/remote.git" "$tmp/b" 2>/dev/null
    git -C "$tmp/b" config user.email "b@test.com"
    git -C "$tmp/b" config user.name "B"
    git -C "$tmp/b" config commit.gpgsign false
    printf '%s' "$tmp"
}

# write_b_status_script <tmp> <status> <action-file> [mark-file]
# The action clone B performs: set the status, commit, push -- holding no lock.
write_b_status_script() {
    local tmp="$1" status="$2" action="$3" mark="${4:-}"
    cat > "$action" <<EOF
set -e
cd "$tmp/b"
git pull -q
awk '{ if (!done && \$0 ~ /^status: /) { print "status: $status"; done=1 } else print }' \
    "$TASK_REL" > "$TASK_REL.new"
mv "$TASK_REL.new" "$TASK_REL"
git commit -q -am "ait: set t1 to $status (another session)"
git push -q
EOF
    if [[ -n "$mark" ]]; then
        printf 'touch "%s"\n' "$mark" >> "$action"
    fi
}

# incoming_touch <tmp> <path> — B commits a change to <path> and pushes it. Since
# t1956 the claim's sync recovers past OTHER sessions' dirty files whenever that
# is provably safe; an incoming commit that touches the blocking path is what
# keeps a case's refusal premise ("the re-sync is blocked") true.
incoming_touch() {
    local tmp="$1" path="$2"
    (
        cd "$tmp/b" || exit 1
        git pull -q 2>/dev/null
        mkdir -p "$(dirname "$path")"
        printf 'incoming change from another machine\n' >> "$path"
        git add -- "$path" && git commit -q -m "test: incoming touch" && git push -q 2>/dev/null
    ) >/dev/null 2>&1
}

status_of() { awk '/^status:/ {sub(/^status:[ \t]*/, ""); print; exit}' "$1"; }
claim_commits() { git -C "$1" log --format=%s | grep -c '^ait: Start work on t1' || true; }
lock_free() {
    # aitask_lock.sh --check: exit 0 = locked, 1 = free.
    ( cd "$1" && ./.aitask-scripts/aitask_lock.sh --check 1 >/dev/null 2>&1 ) && echo locked || echo free
}

# run_claim <tmp> <action-or-empty> <mark-or-empty> <flags...> -> sets OUT, RC.
OUT=""
RC=0
run_claim() {
    local tmp="$1" action="$2" mark="$3"
    shift 3
    RC=0
    OUT=$(cd "$tmp/a" && EXPECT_TEST_ACTION="$action" EXPECT_TEST_FAIL_MARK="$mark" \
        ./.aitask-scripts/aitask_pick_own.sh 1 --email a@test.com "$@" 2>/dev/null) || RC=$?
}

# assert_refused <label> <tmp> <emails-before> <expected-line-prefix>
assert_refused() {
    local label="$1" tmp="$2" emails_before="$3" want="$4"
    check "$label: exit 1" "1" "$RC"
    check "$label: refusal line" "1" "$(printf '%s\n' "$OUT" | grep -c "^${want}")"
    check "$label: never OWNED" "0" "$(printf '%s\n' "$OUT" | grep -c '^OWNED:')"
    check "$label: contributor list unchanged" "$emails_before" "$(cat "$tmp/a/$EMAILS_REL")"
    check "$label: no claim commit" "0" "$(claim_commits "$tmp/a")"
    check "$label: lock released" "free" "$(lock_free "$tmp/a")"
}

# --- Cases -----------------------------------------------------------------

fixture_root_init
assert_fixture_registered "new_fixture dirs land under the registered FIXTURE_ROOT" \
    "$(new_fixture)"

echo "=== 1: status changed INSIDE the window (after the initial sync) ==="
for target in Postponed Done; do
    T=$(new_fixture)
    before_emails=$(cat "$T/a/$EMAILS_REL")
    check "1/$target: A starts out Ready (stale once B acts)" "Ready" "$(status_of "$T/a/$TASK_REL")"
    write_b_status_script "$T" "$target" "$T/action"
    run_claim "$T" "$T/action" "" --expect-status Ready
    check "1/$target: the action really ran (B pushed)" "$target" \
        "$(git -C "$T/b" show "HEAD:$TASK_REL" | status_of /dev/stdin)"
    assert_refused "1/$target" "$T" "$before_emails" "STATUS_CHANGED:${target}|Ready"
    check "1/$target: A holds B's status after the under-lock pull" "$target" \
        "$(status_of "$T/a/$TASK_REL")"
    check "1/$target: A's HEAD is B's commit (nothing of A's on top)" \
        "$(git -C "$T/b" rev-parse HEAD)" "$(git -C "$T/a" rev-parse HEAD)"
done

echo "=== 2: in-window change + FAILED under-lock sync => STATUS_UNVERIFIED ==="
T=$(new_fixture)
before_emails=$(cat "$T/a/$EMAILS_REL")
before_task=$(cat "$T/a/$TASK_REL")
before_head=$(git -C "$T/a" rev-parse HEAD)
write_b_status_script "$T" Postponed "$T/action" "$T/fail.mark"
run_claim "$T" "$T/action" "$T/fail.mark" --expect-status Ready
check "2: the marker was armed by the action" "yes" "$([[ -f "$T/fail.mark" ]] && echo yes || echo no)"
check "2: the remote really holds Postponed" "Postponed" \
    "$(git -C "$T/b" show "HEAD:$TASK_REL" | status_of /dev/stdin)"
assert_refused "2" "$T" "$before_emails" "STATUS_UNVERIFIED:"
check "2: A's task file byte-identical (stale Ready, never claimed)" "$before_task" \
    "$(cat "$T/a/$TASK_REL")"
check "2: A's HEAD unchanged" "$before_head" "$(git -C "$T/a" rev-parse HEAD)"

echo "=== 3: status changed BEFORE the claim (ordinary case: the initial sync sees it) ==="
T=$(new_fixture)
before_emails=$(cat "$T/a/$EMAILS_REL")
write_b_status_script "$T" Postponed "$T/pre"
bash "$T/pre" >/dev/null 2>&1
run_claim "$T" "" "" --expect-status Ready
assert_refused "3" "$T" "$before_emails" "STATUS_CHANGED:Postponed|Ready"

echo "=== 4: controls ==="
T=$(new_fixture)
run_claim "$T" "" "" --expect-status Ready
check "4a: unchanged Ready claims (exit 0)" "0" "$RC"
check "4a: OWNED" "1" "$(printf '%s\n' "$OUT" | grep -c '^OWNED:1$')"
check "4a: status Implementing" "Implementing" "$(status_of "$T/a/$TASK_REL")"
check "4a: one claim commit" "1" "$(claim_commits "$T/a")"

T=$(new_fixture)
write_b_status_script "$T" Postponed "$T/action"
run_claim "$T" "$T/action" ""
check "4b: WITHOUT the flag the same in-window change is overwritten (exit 0)" "0" "$RC"
check "4b: OWNED" "1" "$(printf '%s\n' "$OUT" | grep -c '^OWNED:1$')"
check "4b: B's Postponed was silently replaced" "Implementing" "$(status_of "$T/a/$TASK_REL")"

echo "=== 5: CLI ==="
T=$(new_fixture)
run_claim "$T" "" "" --expect-status Bogus
check "5: an unknown status is refused" "1" "$([[ $RC -ne 0 ]] && echo 1 || echo 0)"
check "5: ...before anything is claimed" "Ready" "$(status_of "$T/a/$TASK_REL")"
check "5: ...and the lock is untouched" "free" "$(lock_free "$T/a")"

echo "=== 6: no email resolves -> no lock could be taken -> refused ==="
T=$(new_fixture)
( cd "$T/a" && ./.aitask-scripts/aitask_lock.sh --lock 1 --email other@test.com >/dev/null 2>&1 )
check "6: the other owner really holds the lock" "1" \
    "$( (cd "$T/a" && ./.aitask-scripts/aitask_lock.sh --check 1 2>/dev/null) | grep -c 'other@test.com')"
before_emails=$(cat "$T/a/$EMAILS_REL")
RC=0
OUT=$(cd "$T/a" && ./.aitask-scripts/aitask_pick_own.sh 1 --expect-status Ready 2>/dev/null) || RC=$?
check "6: exit 1" "1" "$RC"
check "6: LOCK_REQUIRED:no_email" "1" "$(printf '%s\n' "$OUT" | grep -c '^LOCK_REQUIRED:no_email$')"
check "6: never OWNED" "0" "$(printf '%s\n' "$OUT" | grep -c '^OWNED:')"
check "6: status still Ready" "Ready" "$(status_of "$T/a/$TASK_REL")"
check "6: no claim commit" "0" "$(claim_commits "$T/a")"
check "6: contributor list unchanged" "$before_emails" "$(cat "$T/a/$EMAILS_REL")"
check "6: the other owner's lock is untouched" "1" \
    "$( (cd "$T/a" && ./.aitask-scripts/aitask_lock.sh --check 1 2>/dev/null) | grep -c 'other@test.com')"

echo "=== 6b: the only recovery from LOCK_REQUIRED (email + the SAME guard) cannot claim ==="
# ...another owner's task: the refusal, then the prescribed guarded retry.
T=$(new_fixture)
( cd "$T/a" && ./.aitask-scripts/aitask_lock.sh --lock 1 --email other@test.com >/dev/null 2>&1 )
RC=0; OUT=$(cd "$T/a" && ./.aitask-scripts/aitask_pick_own.sh 1 --expect-status Ready 2>/dev/null) || RC=$?
check "6b/holder: first refused with LOCK_REQUIRED" "1" "$(printf '%s\n' "$OUT" | grep -c '^LOCK_REQUIRED:no_email$')"
run_claim "$T" "" "" --expect-status Ready
check "6b/holder: the guarded retry refuses (exit 1)" "1" "$RC"
check "6b/holder: ...as LOCK_FAILED naming the holder" "1" "$(printf '%s\n' "$OUT" | grep -c '^LOCK_FAILED:other@test.com')"
check "6b/holder: ...status still Ready" "Ready" "$(status_of "$T/a/$TASK_REL")"
check "6b/holder: ...no claim commit" "0" "$(claim_commits "$T/a")"
check "6b/holder: ...the holder's lock is untouched" "1" \
    "$( (cd "$T/a" && ./.aitask-scripts/aitask_lock.sh --check 1 2>/dev/null) | grep -c 'other@test.com')"
# ...a task postponed between the refusal and the retry.
T=$(new_fixture)
RC=0; OUT=$(cd "$T/a" && ./.aitask-scripts/aitask_pick_own.sh 1 --expect-status Ready 2>/dev/null) || RC=$?
check "6b/postponed: first refused with LOCK_REQUIRED" "1" "$(printf '%s\n' "$OUT" | grep -c '^LOCK_REQUIRED:no_email$')"
write_b_status_script "$T" Postponed "$T/action"
run_claim "$T" "$T/action" "" --expect-status Ready
check "6b/postponed: the guarded retry refuses with STATUS_CHANGED" "1" \
    "$(printf '%s\n' "$OUT" | grep -c '^STATUS_CHANGED:Postponed|Ready$')"
check "6b/postponed: ...the task stays Postponed" "Postponed" "$(status_of "$T/a/$TASK_REL")"
check "6b/postponed: ...no claim commit" "0" "$(claim_commits "$T/a")"
check "6b/postponed: ...lock released" "free" "$(lock_free "$T/a")"

# set_status_line <tmp> <raw line> -- rewrite A's status line, commit, push.
set_status_line() {
    local tmp="$1" line="$2"
    awk -v l="$line" '{ if (!done && $0 ~ /^status:/) { print l; done=1 } else print }' \
        "$tmp/a/$TASK_REL" > "$tmp/a/$TASK_REL.new"
    mv "$tmp/a/$TASK_REL.new" "$tmp/a/$TASK_REL"
    git -C "$tmp/a" commit -q -am "test: status spelling"
    git -C "$tmp/a" push -q 2>/dev/null
}

echo "=== 7: the status is read as YAML -- spelling variants of Ready claim ==="
for spelling in 'status: "Ready"' "status: 'Ready'" 'status: Ready   # waiting' 'status: Ready   '; do
    T=$(new_fixture)
    set_status_line "$T" "$spelling"
    run_claim "$T" "" "" --expect-status Ready
    check "7 [$spelling]: claims (exit 0)" "0" "$RC"
    check "7 [$spelling]: OWNED" "1" "$(printf '%s\n' "$OUT" | grep -c '^OWNED:1$')"
done

echo "=== 8: unreadable metadata is UNVERIFIED, never a state change ==="
for case in nostatus badyaml numeric; do
    T=$(new_fixture)
    case "$case" in
        nostatus)
            grep -v '^status:' "$T/a/$TASK_REL" > "$T/a/$TASK_REL.new" && mv "$T/a/$TASK_REL.new" "$T/a/$TASK_REL"
            git -C "$T/a" commit -q -am "test: drop status"; git -C "$T/a" push -q 2>/dev/null ;;
        badyaml) set_status_line "$T" 'status: [Ready' ;;
        numeric) set_status_line "$T" 'status: 7' ;;
    esac
    before_emails=$(cat "$T/a/$EMAILS_REL")
    before_task=$(cat "$T/a/$TASK_REL")
    run_claim "$T" "" "" --expect-status Ready
    assert_refused "8/$case" "$T" "$before_emails" "STATUS_UNVERIFIED:unreadable_status"
    check "8/$case: never reported as STATUS_CHANGED" "0" "$(printf '%s\n' "$OUT" | grep -c '^STATUS_CHANGED:')"
    check "8/$case: task file byte-identical" "$before_task" "$(cat "$T/a/$TASK_REL")"
done

echo "=== 9: two sessions, one shared task-data checkout (t2378) ==="
# Session 2 holds t2 (a live process owns its lock) and has an unstaged edit to
# it in the shared checkout. Session 1's guarded claim of t1 is still refused --
# the refusal is unchanged -- but it now names the blocking file, its verified
# holder and the recovery that applies, and prints the sync warning once.
T=$(new_fixture)
printf 'email: a@test.com\n' > "$T/a/aitasks/metadata/userconfig.yaml"
sleep 600 &
HOLDER=$!
HOLDER_PIDS+=("$HOLDER")
( cd "$T/a" && AIT_AGENT_PID="$HOLDER" ./.aitask-scripts/aitask_lock.sh --lock 2 --email a@test.com ) >/dev/null 2>&1
check "9: precondition: session 2's lock names its live pid" "1" \
    "$(cd "$T/a" && ./.aitask-scripts/aitask_lock.sh --check 2 2>/dev/null | grep -c "^pid: ${HOLDER}$")"
echo "session 2: unsaved work" >> "$T/a/$OTHER_REL"
other_before=$(cat "$T/a/$OTHER_REL")
before_emails=$(cat "$T/a/$EMAILS_REL")
incoming_touch "$T" "$OTHER_REL"   # keeps the re-sync blocked (t1956)
RC=0
OUT=$(cd "$T/a" && ./.aitask-scripts/aitask_pick_own.sh 1 --email a@test.com \
    --expect-status Ready 2>"$T/stderr") || RC=$?
assert_refused "9" "$T" "$before_emails" "STATUS_UNVERIFIED:dirty_worktree"
check "9: exactly one BLOCKING_FILE line" "1" "$(printf '%s\n' "$OUT" | grep -c '^BLOCKING_FILE:')"
check "9: it names t2, its live holder (self) and the commit-on-behalf command" \
    "BLOCKING_FILE:2|.M|${OTHER_REL}||self|${HOLDER}|./ait sync --commit-for-task 2" \
    "$(printf '%s\n' "$OUT" | grep '^BLOCKING_FILE:')"
# With the incoming commit (t1956) the counts are non-zero, so the summary is
# the "not reconciled" form; it must still print once and name ./ait sync.
check "9: the sync warning is printed once per attempt" "1" \
    "$(grep -c 'task data not reconciled' "$T/stderr")"
check "9: the warning names ./ait sync" "1" "$(grep 'task data not reconciled' "$T/stderr" | grep -c "'./ait sync'")"
check "9: the refusing guard is named once" "1" \
    "$(grep -c 'guarded fast-forward not possible (protected_written)' "$T/stderr")"
check "9: the warning no longer points at ait syncer" "0" "$(grep -c "ait syncer" "$T/stderr")"
check "9: session 2's file is byte-identical" "$other_before" "$(cat "$T/a/$OTHER_REL")"
check "9: ...still unstaged" "" "$(git -C "$T/a" diff --cached --name-only)"
check "9: ...in no commit" "1" "$(git -C "$T/a" log --format=%h -- "$OTHER_REL" | grep -c .)"
check "9: session 2 still holds t2's lock" "1" \
    "$(cd "$T/a" && ./.aitask-scripts/aitask_lock.sh --check 2 2>/dev/null | grep -c "^pid: ${HOLDER}$")"

echo "=== 9c: a staged rename between two tasks keeps both ends ==="
# The sync sweep skips a rename whose ends belong to different tasks, so the
# report must not attribute it to the destination alone or offer ./ait sync.
T=$(new_fixture)
MOVED_REL="aitasks/t3_moved.md"
git -C "$T/a" mv -- "$OTHER_REL" "$MOVED_REL"
before_emails=$(cat "$T/a/$EMAILS_REL")
incoming_touch "$T" "$OTHER_REL"   # keeps the re-sync blocked (t1956)
RC=0
OUT=$(cd "$T/a" && ./.aitask-scripts/aitask_pick_own.sh 1 --email a@test.com \
    --expect-status Ready 2>"$T/stderr") || RC=$?
assert_refused "9c" "$T" "$before_emails" "STATUS_UNVERIFIED:dirty_worktree"
line=$(printf '%s\n' "$OUT" | grep '^BLOCKING_FILE:')
IFS='|' read -r f_task f_state f_path f_from f_holder f_pid f_action <<<"${line#BLOCKING_FILE:}"
check "9c: one line for the rename" "1" "$(printf '%s\n' "$OUT" | grep -c '^BLOCKING_FILE:')"
check "9c: no single owning task" "-" "$f_task"
check "9c: state is a staged rename" "R." "$f_state"
check "9c: destination kept" "$MOVED_REL" "$f_path"
check "9c: source kept" "$OTHER_REL" "$f_from"
check "9c: holder names the cross-task rename" "cross_task_rename" "$f_holder"
check "9c: ./ait sync is not offered as the fix" "0" "$(printf '%s' "$f_action" | grep -c '^\./ait sync')"
check "9c: stderr names the source" "1" "$(grep -c "renamed from ${OTHER_REL}" "$T/stderr")"
# A rename has no safe one-shot command (a path-scoped commit takes
# working-tree bytes): both paths are named for a manual review instead.
check "9c: manual review naming both ends" "1" \
    "$(printf '%s' "$f_action" | grep '^review manually:' | grep -F "$OTHER_REL" | grep -cF "$MOVED_REL")"
check "9c: no commit command" "0" "$(printf '%s' "$f_action" | grep -c 'git commit')"

echo "=== 9e: a rename to an ownerless path is advised as a pair ==="
# Single-file ownerless advice for the destination would commit it and leave
# the source's deletion staged; the pair must be committed (or undone) together.
T=$(new_fixture)
UNSORTED_REL="aitasks/unsorted.md"
git -C "$T/a" mv -- "$OTHER_REL" "$UNSORTED_REL"
incoming_touch "$T" "$OTHER_REL"   # keeps the re-sync blocked (t1956)
RC=0
OUT=$(cd "$T/a" && ./.aitask-scripts/aitask_pick_own.sh 1 --email a@test.com \
    --expect-status Ready 2>"$T/stderr") || RC=$?
check "9e: refused as before" "1" "$(printf '%s\n' "$OUT" | grep -c '^STATUS_UNVERIFIED:dirty_worktree$')"
line=$(printf '%s\n' "$OUT" | grep '^BLOCKING_FILE:')
IFS='|' read -r f_task f_state f_path f_from f_holder f_pid f_action <<<"${line#BLOCKING_FILE:}"
check "9e: both ends reported" "${UNSORTED_REL} <- ${OTHER_REL}" "${f_path} <- ${f_from}"
check "9e: judged as a pair, not as one ownerless file" "cross_task_rename" "$f_holder"
check "9e: manual review naming both ends, no one-file ownerless commit" "1" \
    "$(printf '%s' "$f_action" | grep '^review manually:' | grep -F "$OTHER_REL" | grep -cF "$UNSORTED_REL")"
check "9e: no commit command" "0" "$(printf '%s' "$f_action" | grep -c 'git commit')"

echo "=== 9f: a staged copy is never advised as a pair (status.renames=copies) ==="
# With copy detection configured, a copy arrives paired with its source. Pair
# advice would then commit the source's own unrelated edits as well.
T=$(new_fixture)
git -C "$T/a" config status.renames copies
COPY_REL="aitasks/t3_copy.md"
for i in $(seq 1 40); do echo "line $i" >> "$T/a/$OTHER_REL"; done
git -C "$T/a" commit -q -am "test: grow t2" && git -C "$T/a" push -q 2>/dev/null
cp "$T/a/$OTHER_REL" "$T/a/$COPY_REL"
echo "staged edit" >> "$T/a/$OTHER_REL"
git -C "$T/a" add -- "$OTHER_REL" "$COPY_REL"
echo "unstaged edit" >> "$T/a/$OTHER_REL"
check "9f: precondition: plain status reports a copy record" "1" \
    "$(git -C "$T/a" status --porcelain=v1 --untracked-files=no | grep -c '^C ')"
incoming_touch "$T" "$OTHER_REL"   # keeps the re-sync blocked (t1956)
RC=0
OUT=$(cd "$T/a" && ./.aitask-scripts/aitask_pick_own.sh 1 --email a@test.com \
    --expect-status Ready 2>"$T/stderr") || RC=$?
check "9f: refused as before" "1" "$(printf '%s\n' "$OUT" | grep -c '^STATUS_UNVERIFIED:dirty_worktree$')"
check "9f: one line per file (copy and source reported separately)" "2" \
    "$(printf '%s\n' "$OUT" | grep -c '^BLOCKING_FILE:')"
check "9f: no line carries a source path" "0" \
    "$(printf '%s\n' "$OUT" | grep '^BLOCKING_FILE:' | awk -F'|' '$4 != ""' | grep -c .)"
check "9f: no pair advice" "0" "$(printf '%s\n' "$OUT" | grep -c 'commit both ends together')"
# ./ait sync can skip a copy under status.renames=copies, and no command is
# verified for a staged addition or a staged+unstaged edit: both lines say so.
check "9f: the copy (a staged addition) is left to a manual review" "1" \
    "$(printf '%s\n' "$OUT" | grep -F "BLOCKING_FILE:3|A.|${COPY_REL}||" | grep -c '|review manually:')"
check "9f: ...and so is the source's staged+unstaged edit" "1" \
    "$(printf '%s\n' "$OUT" | grep -F "BLOCKING_FILE:2|MM|${OTHER_REL}||" | grep -c '|review manually:')"
check "9f: ./ait sync is never offered" "0" \
    "$(printf '%s\n' "$OUT" | grep '^BLOCKING_FILE:' | grep -c '|\./ait sync')"

echo "=== 9g: a lock listing that degrades to LOCKS_UNAVAILABLE is unverified ==="
# The listing opens with LOCKS_OK and ends with LOCKS_UNAVAILABLE: the snapshot
# is unreadable, so even a live holder of the user's own email is unverified,
# and no commit-on-behalf command is offered.
T=$(new_fixture)
printf 'email: a@test.com\n' > "$T/a/aitasks/metadata/userconfig.yaml"
sleep 600 &
HOLDER=$!
HOLDER_PIDS+=("$HOLDER")
( cd "$T/a" && AIT_AGENT_PID="$HOLDER" ./.aitask-scripts/aitask_lock.sh --lock 2 --email a@test.com ) >/dev/null 2>&1
echo "session 2: unsaved work" >> "$T/a/$OTHER_REL"
check "9g: precondition: the degraded listing starts LOCKS_OK and ends LOCKS_UNAVAILABLE" "LOCKS_OK LOCKS_UNAVAILABLE" \
    "$(cd "$T/a" && EXPECT_TEST_LIST_DEGRADED=1 ./.aitask-scripts/aitask_lock.sh --list --batch 2>/dev/null \
        | grep -E '^LOCKS_(OK|UNAVAILABLE|UNINITIALIZED)$' | tr '\n' ' ' | sed 's/ $//')"
incoming_touch "$T" "$OTHER_REL"   # keeps the re-sync blocked (t1956)
RC=0
OUT=$(cd "$T/a" && EXPECT_TEST_LIST_DEGRADED=1 ./.aitask-scripts/aitask_pick_own.sh 1 --email a@test.com \
    --expect-status Ready 2>"$T/stderr") || RC=$?
check "9g: refused as before" "1" "$(printf '%s\n' "$OUT" | grep -c '^STATUS_UNVERIFIED:dirty_worktree$')"
check "9g: the live holder is reported unverified, not self" \
    "BLOCKING_FILE:2|.M|${OTHER_REL}||unverified|-|the lock listing could not be read, so who holds this file is unknown; retry the claim (./.aitask-scripts/aitask_lock_diag.sh if it keeps failing)" \
    "$(printf '%s\n' "$OUT" | grep '^BLOCKING_FILE:')"
check "9g: ...never told to wait for a session that was not established" "0" \
    "$(printf '%s\n' "$OUT" | grep '^BLOCKING_FILE:' | grep -c 'wait for')"

echo "=== 9j: a staged rename whose source was recreated is a manual review too ==="
# The status probe hides untracked files, so a file recreated at the old path
# still reads R.; `commit -- <from> <path>` would commit those bytes instead of
# the deletion.
T=$(new_fixture)
MOVED_REL="aitasks/t3_moved.md"
git -C "$T/a" mv -- "$OTHER_REL" "$MOVED_REL"
printf 'unrelated new bytes\n' > "$T/a/$OTHER_REL"
check "9j: precondition: the probe still reads R." "1" \
    "$(git -C "$T/a" status --renames --porcelain=v1 --untracked-files=no | grep -c '^R  ')"
incoming_touch "$T" "$OTHER_REL"   # keeps the re-sync blocked (t1956)
RC=0
OUT=$(cd "$T/a" && ./.aitask-scripts/aitask_pick_own.sh 1 --email a@test.com \
    --expect-status Ready 2>"$T/stderr") || RC=$?
line=$(printf '%s\n' "$OUT" | grep '^BLOCKING_FILE:')
IFS='|' read -r f_task f_state f_path f_from f_holder f_pid f_action <<<"${line#BLOCKING_FILE:}"
check "9j: state R., both ends" "R. ${MOVED_REL} <- ${OTHER_REL}" "${f_state} ${f_path} <- ${f_from}"
check "9j: manual review naming both ends" "1" "$(printf '%s' "$f_action" | grep -c '^review manually:')"
check "9j: no commit command at all" "0" "$(printf '%s' "$f_action" | grep -c 'git commit')"

echo "=== 9h: a worktree rename (second status column) keeps both paths ==="
T=$(new_fixture)
MOVED_REL="aitasks/t3_moved.md"
mv "$T/a/$OTHER_REL" "$T/a/$MOVED_REL"
git -C "$T/a" add -N -- "$MOVED_REL"
check "9h: precondition: git reports a worktree rename" "1" \
    "$(git -C "$T/a" status --renames --porcelain=v1 --untracked-files=no | grep -c '^ R ')"
incoming_touch "$T" "$OTHER_REL"   # keeps the re-sync blocked (t1956)
RC=0
OUT=$(cd "$T/a" && ./.aitask-scripts/aitask_pick_own.sh 1 --email a@test.com \
    --expect-status Ready 2>"$T/stderr") || RC=$?
check "9h: refused as before" "1" "$(printf '%s\n' "$OUT" | grep -c '^STATUS_UNVERIFIED:dirty_worktree$')"
check "9h: one line, the source never read as a file of its own" "1" "$(printf '%s\n' "$OUT" | grep -c '^BLOCKING_FILE:')"
line=$(printf '%s\n' "$OUT" | grep '^BLOCKING_FILE:')
IFS='|' read -r f_task f_state f_path f_from f_holder f_pid f_action <<<"${line#BLOCKING_FILE:}"
check "9h: state names the worktree rename" ".R" "$f_state"
check "9h: both ends kept together" "${MOVED_REL} <- ${OTHER_REL}" "${f_path} <- ${f_from}"
check "9h: no verified command, so a manual review naming both paths" "1" \
    "$(printf '%s' "$f_action" | grep '^review manually:' | grep -F "$OTHER_REL" | grep -cF "$MOVED_REL")"

echo "=== 9i: a staged deletion gets no command the helpers would refuse ==="
T=$(new_fixture)
git -C "$T/a" rm -q --cached -- "$OTHER_REL"
incoming_touch "$T" "$OTHER_REL"   # keeps the re-sync blocked (t1956)
RC=0
OUT=$(cd "$T/a" && ./.aitask-scripts/aitask_pick_own.sh 1 --email a@test.com \
    --expect-status Ready 2>"$T/stderr") || RC=$?
check "9i: refused as before" "1" "$(printf '%s\n' "$OUT" | grep -c '^STATUS_UNVERIFIED:dirty_worktree$')"
line=$(printf '%s\n' "$OUT" | grep '^BLOCKING_FILE:')
IFS='|' read -r f_task f_state f_path f_from f_holder f_pid f_action <<<"${line#BLOCKING_FILE:}"
check "9i: state is a staged deletion" "D." "$f_state"
check "9i: manual review, no command" "1" "$(printf '%s' "$f_action" | grep -c '^review manually:')"
check "9i: ./ait sync is not offered" "0" "$(printf '%s' "$f_action" | grep -c 'ait sync')"

echo "=== 9d: a literal backslash in a path is reported literally ==="
T=$(new_fixture)
BS_REL='aitasks/t4_a\nb.md'
printf 'x\n' > "$T/a/$BS_REL"
git -C "$T/a" add -- "$BS_REL" && git -C "$T/a" commit -q -m "test: backslash name" && git -C "$T/a" push -q 2>/dev/null
printf 'y\n' >> "$T/a/$BS_REL"
incoming_touch "$T" "$BS_REL"   # keeps the re-sync blocked (t1956)
RC=0
OUT=$(cd "$T/a" && ./.aitask-scripts/aitask_pick_own.sh 1 --email a@test.com \
    --expect-status Ready 2>"$T/stderr") || RC=$?
check "9d: refused as before" "1" "$(printf '%s\n' "$OUT" | grep -c '^STATUS_UNVERIFIED:dirty_worktree$')"
check "9d: the record carries the literal path" "1" \
    "$(printf '%s\n' "$OUT" | grep -cF "BLOCKING_FILE:4|.M|${BS_REL}||none|-|./ait sync")"
check "9d: the stderr line keeps the backslash (no escape processing)" "1" \
    "$(grep -cF "blocking: ${BS_REL} [.M] (task 4" "$T/stderr")"

echo "=== 9b: ownerless recovery advice is path-scoped and literal ==="
T=$(new_fixture)
hint_for() {
    ( cd "$T/a" && bash -c 'SCRIPT_DIR=.aitask-scripts; set +u; source .aitask-scripts/lib/task_utils.sh; ait_ownerless_recovery_hint "$1"' _ "$1" )
}
ODD='aitasks/odd *x.md'
SIB='aitasks/odd yx.md'
for p in "aitasks/metadata/stray.json" "$ODD" "outside/file.txt"; do
    h=$(hint_for "$p")
    cmd=${h#Clear it with: }
    cmd=${cmd%%   (or re-run*}
    # Without this the two count checks below would pass on an empty hint.
    check "9b [$p]: a recovery command is produced" "Clear it with: " "${h:0:15}"
    check "9b [$p]: every command runs with literal pathspecs" "0" \
        "$(printf '%s' "$cmd" | sed 's/ && /\n/g' | grep -vc '^GIT_LITERAL_PATHSPECS=1 ')"
    # The last word of the (last) command, re-split by the shell, is the path
    # itself. Split on " && " first: eval-ing the whole chain would RUN the
    # second command.
    last=${cmd##* && }
    eval "set -- $last"
    check "9b [$p]: the path survives quoting as one argument" "$p" "${!#}"
    check "9b [$p]: no bulk alternative (one file only)" "0" \
        "$(printf '%s' "$h" | grep -c 'commit-unowned')"
    check "9b [$p]: no pathspec-less commit" "0" \
        "$(printf '%s' "$cmd" | grep -c 'git commit -m [^ ]*$')"
done
printf 'a\n' > "$T/a/$ODD"; printf 'a\n' > "$T/a/$SIB"
git -C "$T/a" add -- "$ODD" "$SIB" && git -C "$T/a" commit -q -m "test: odd names"
printf 'b\n' >> "$T/a/$ODD"; printf 'b\n' >> "$T/a/$SIB"
h=$(hint_for "$ODD"); cmd=${h#Clear it with: }; cmd=${cmd%%   (or re-run*}
( cd "$T/a" && eval "$cmd" ) >/dev/null 2>&1
check "9b: running the advice commits exactly the named file" "$ODD" \
    "$(git -C "$T/a" show --name-only --format= HEAD)"
check "9b: ...the glob-matching sibling stays dirty" "1" \
    "$(git -C "$T/a" diff --name-only -- "$SIB" | grep -c .)"
# The advice is offered only for an unstaged edit (state .M); run the other two
# command forms on exactly that state, each beside an unrelated dirty file.
for p in "aitasks/metadata/stray.json" "outside/file.txt"; do
    mkdir -p "$T/a/$(dirname "$p")"
    printf 'a\n' > "$T/a/$p"
    git -C "$T/a" add -- "$p" && git -C "$T/a" commit -q -m "test: track $p"
    printf 'b\n' >> "$T/a/$p"
    h=$(hint_for "$p"); cmd=${h#Clear it with: }; cmd=${cmd%%   (or re-run*}
    ( cd "$T/a" && eval "$cmd" ) >/dev/null 2>&1
    check "9b [$p]: running the advice on an unstaged edit commits exactly it" "$p" \
        "$(git -C "$T/a" show --name-only --format= HEAD)"
    check "9b [$p]: ...and the unrelated dirty file stays out" "1" \
        "$(git -C "$T/a" diff --name-only -- "$SIB" | grep -c .)"
done

# --- t1956: the claim's sync recovers past other sessions' unsaved files -----
default_branch() { git -C "$1/a" symbolic-ref --short HEAD; }

echo "=== 10a: another session's dirty file, no incoming -> the guarded claim succeeds ==="
T=$(new_fixture)
echo "session 2: unsaved work" >> "$T/a/$OTHER_REL"
other_before=$(cat "$T/a/$OTHER_REL")
run_claim "$T" "" "" --expect-status Ready
check "10a: exit 0" "0" "$RC"
check "10a: OWNED" "1" "$(printf '%s\n' "$OUT" | grep -cx 'OWNED:1')"
check "10a: session 2's file byte-identical" "$other_before" "$(cat "$T/a/$OTHER_REL")"
check "10a: ...still unstaged" "" "$(git -C "$T/a" diff --cached --name-only)"
check "10a: ...not in the claim commit" "0" "$(git -C "$T/a" show --name-only --format= HEAD | grep -cxF "$OTHER_REL")"
check "10a: ...still dirty" "1" "$(git -C "$T/a" status --porcelain -- "$OTHER_REL" | grep -c .)"

echo "=== 10b: behind only, the target's status changes upstream -> read after the fast-forward ==="
T=$(new_fixture)
echo "session 2: unsaved work" >> "$T/a/$OTHER_REL"
before_emails=$(cat "$T/a/$EMAILS_REL")
write_b_status_script "$T" Postponed "$T/pre"
bash "$T/pre" >/dev/null 2>&1
run_claim "$T" "" "" --expect-status Ready
assert_refused "10b" "$T" "$before_emails" "STATUS_CHANGED:Postponed|Ready"
check "10b: the fast-forward brought the new status; it is left intact" "Postponed" "$(status_of "$T/a/$TASK_REL")"
check "10b: session 2's file still dirty" "1" "$(git -C "$T/a" status --porcelain -- "$OTHER_REL" | grep -c .)"
T=$(new_fixture)
echo "session 2: unsaved work" >> "$T/a/$OTHER_REL"
( cd "$T/b" && git pull -q && printf -- '---\nstatus: Ready\n---\nT3\n' > aitasks/t3_x.md \
    && git add -A && git commit -q -m "b: add t3" && git push -q ) >/dev/null 2>&1
b_head=$(git -C "$T/b" rev-parse HEAD)
run_claim "$T" "" "" --expect-status Ready
check "10b control: OWNED" "1" "$(printf '%s\n' "$OUT" | grep -cx 'OWNED:1')"
check "10b control: the claim sits on the fast-forwarded tip" "yes" \
    "$(git -C "$T/a" merge-base --is-ancestor "$b_head" HEAD && echo yes || echo no)"
check "10b control: no merge commit (a fast-forward)" "0" "$(git -C "$T/a" rev-list --merges --count "${b_head}..HEAD")"

echo "=== 10c: refusals — the fetch fails / the target itself is dirty ==="
T=$(new_fixture)
before_emails=$(cat "$T/a/$EMAILS_REL")
printf 'touch "%s"\n' "$T/fail.mark" > "$T/action"
run_claim "$T" "$T/action" "$T/fail.mark" --expect-status Ready
assert_refused "10c/fetch" "$T" "$before_emails" "STATUS_UNVERIFIED:"
T=$(new_fixture)
before_emails=$(cat "$T/a/$EMAILS_REL")
echo "an unsaved edit to the target itself" >> "$T/a/$TASK_REL"
task_before=$(cat "$T/a/$TASK_REL")
run_claim "$T" "" "" --expect-status Ready
assert_refused "10c/target" "$T" "$before_emails" "STATUS_UNVERIFIED:dirty_worktree"
check "10c/target: the report names the target" "1" "$(printf '%s\n' "$OUT" | grep -c "^BLOCKING_FILE:1|.M|${TASK_REL}|")"
check "10c/target: its bytes are untouched" "$task_before" "$(cat "$T/a/$TASK_REL")"

echo "=== 10d: the upstream branch was deleted, the tracking ref is intact ==="
T=$(new_fixture)
before_emails=$(cat "$T/a/$EMAILS_REL")
br=$(default_branch "$T")
tr_before=$(git -C "$T/a" rev-parse "refs/remotes/origin/$br")
head_before=$(git -C "$T/a" rev-parse HEAD)
git -C "$T/remote.git" update-ref -d "refs/heads/$br"
run_claim "$T" "" "" --expect-status Ready
assert_refused "10d" "$T" "$before_emails" "STATUS_UNVERIFIED:unknown"
check "10d: HEAD unchanged" "$head_before" "$(git -C "$T/a" rev-parse HEAD)"
check "10d: tracking ref unchanged" "$tr_before" "$(git -C "$T/a" rev-parse "refs/remotes/origin/$br")"

for flag in assume-unchanged skip-worktree; do
    echo "=== 10e ($flag): a hidden edit to the target ==="
    T=$(new_fixture)
    before_emails=$(cat "$T/a/$EMAILS_REL")
    echo "hidden unsaved edit" >> "$T/a/$TASK_REL"
    git -C "$T/a" update-index "--$flag" -- "$TASK_REL"
    check "10e/$flag: precondition — git status cannot see it" "" "$(git -C "$T/a" status --porcelain -- "$TASK_REL")"
    task_before=$(cat "$T/a/$TASK_REL"); tag_before=$(git -C "$T/a" ls-files -v -- "$TASK_REL" | cut -c1)
    run_claim "$T" "" "" --expect-status Ready
    assert_refused "10e/$flag" "$T" "$before_emails" "STATUS_UNVERIFIED:dirty_worktree"
    line=$(printf '%s\n' "$OUT" | grep "^BLOCKING_FILE:1|")
    check "10e/$flag: the hidden edit is named" "1" "$(printf '%s\n' "$line" | grep -c "^BLOCKING_FILE:1|.M|${TASK_REL}|")"
    check "10e/$flag: a manual review naming the flag" "1" "$(printf '%s\n' "$line" | grep -c "review manually:.*${flag}")"
    check "10e/$flag: the hidden bytes are preserved" "$task_before" "$(cat "$T/a/$TASK_REL")"
    check "10e/$flag: the flag is left set" "$tag_before" "$(git -C "$T/a" ls-files -v -- "$TASK_REL" | cut -c1)"
done
T=$(new_fixture)
echo "plain unsaved edit" >> "$T/a/$TASK_REL"
check "10e control: without a flag git status sees the edit" "1" "$(git -C "$T/a" status --porcelain -- "$TASK_REL" | grep -c .)"

for flag in skip-worktree assume-unchanged; do
    echo "=== 10f ($flag): a CLEAN target that carries the flag ==="
    T=$(new_fixture)
    before_emails=$(cat "$T/a/$EMAILS_REL")
    git -C "$T/a" update-index "--$flag" -- "$TASK_REL"
    task_before=$(cat "$T/a/$TASK_REL"); tag_before=$(git -C "$T/a" ls-files -v -- "$TASK_REL" | cut -c1)
    run_claim "$T" "" "" --expect-status Ready
    assert_refused "10f/$flag" "$T" "$before_emails" "STATUS_UNVERIFIED:dirty_worktree"
    check "10f/$flag: named with an unchanged-content state" "1" "$(printf '%s\n' "$OUT" | grep -c "^BLOCKING_FILE:1|\.\.|${TASK_REL}|.*review manually:.*${flag}")"
    check "10f/$flag: bytes identical" "$task_before" "$(cat "$T/a/$TASK_REL")"
    check "10f/$flag: HEAD still says Ready" "Ready" "$(git -C "$T/a" show "HEAD:$TASK_REL" | status_of /dev/stdin)"
    check "10f/$flag: the flag is left set" "$tag_before" "$(git -C "$T/a" ls-files -v -- "$TASK_REL" | cut -c1)"
    check "10f/$flag: nothing staged" "" "$(git -C "$T/a" diff --cached --name-only)"
done

for variant in dirty pristine; do
    echo "=== 10g ($variant): the remote was rewound after this checkout synced ==="
    T=$(new_fixture)
    ( cd "$T/b" && git pull -q && printf -- '---\nstatus: Ready\n---\nS\n' > aitasks/t5_s.md \
        && git add -A && git commit -q -m "b: S adds t5" && git push -q ) >/dev/null 2>&1
    s_parent=$(git -C "$T/b" rev-parse HEAD~1)
    ( cd "$T/a" && ./.aitask-scripts/aitask_pick_own.sh --sync >/dev/null 2>&1 )
    check "10g/$variant: fixture — A has S" "1" "$(ls "$T/a/aitasks" | grep -c t5_s)"
    ( cd "$T/b" && git reset -q --hard "$s_parent" && git push -q -f ) >/dev/null 2>&1
    [[ "$variant" == dirty ]] && echo "session 2: unsaved work" >> "$T/a/$OTHER_REL"
    before_emails=$(cat "$T/a/$EMAILS_REL")
    RC=0
    OUT=$(cd "$T/a" && ./.aitask-scripts/aitask_pick_own.sh 5 --email a@test.com --expect-status Ready 2>/dev/null) || RC=$?
    check "10g/$variant: exit 1" "1" "$RC"
    check "10g/$variant: never OWNED" "0" "$(printf '%s\n' "$OUT" | grep -c '^OWNED:')"
    check "10g/$variant: no claim commit" "0" "$(git -C "$T/a" log --all --format=%s | grep -c '^ait: Start work on t5')"
    check "10g/$variant: contributor list unchanged" "$before_emails" "$(cat "$T/a/$EMAILS_REL")"
    check "10g/$variant: nothing republished (remote stays rewound)" "$s_parent" "$(git -C "$T/remote.git" rev-parse "refs/heads/$(default_branch "$T")")"
    if [[ "$variant" == dirty ]]; then
        check "10g/dirty: history_unverified" "1" "$(printf '%s\n' "$OUT" | grep -cx 'STATUS_UNVERIFIED:history_unverified')"
        RC=0
        OUT=$(cd "$T/a" && ./.aitask-scripts/aitask_pick_own.sh 5 --email a@test.com 2>/dev/null) || RC=$?
        check "10g/dirty ordinary: stops too" "1" "$(printf '%s\n' "$OUT" | grep -cx 'STATUS_UNVERIFIED:history_unverified')"
        check "10g/dirty ordinary: nothing republished" "$s_parent" "$(git -C "$T/remote.git" rev-parse "refs/heads/$(default_branch "$T")")"
    else
        check "10g/pristine: today's pull dropped S, so t5 is gone" "1" "$(printf '%s\n' "$OUT" | grep -cx 'STATUS_CHANGED:missing|Ready')"
    fi
done

echo "=== 10h: the checkout is switched after it was synced ==="
for when in after_fetch after_sync; do
    T=$(new_fixture)
    br=$(default_branch "$T")
    ( cd "$T/a" && git switch -q -c other && sed -i 's/^status: Ready/status: Postponed/' "$TASK_REL" \
        && git commit -q -am "other: t1 Postponed" && git switch -q "$br" ) >/dev/null 2>&1
    main_t1=$(git -C "$T/a" show "$br:$TASK_REL"); other_t1=$(git -C "$T/a" show "other:$TASK_REL")
    before_emails=$(cat "$T/a/$EMAILS_REL")
    mkdir -p "$T/locks"; touch "$T/locks/.ait_sync_test_seams"
    RC=0
    if [[ "$when" == after_fetch ]]; then
        printf 'touch "%s"\n' "$T/arm" > "$T/action"
        OUT=$(cd "$T/a" && AITASKS_LOCK_DIR="$T/locks" EXPECT_TEST_ACTION="$T/action" \
            AIT_SYNC_SEAM_post_fetch="[[ -f '$T/arm' ]] && rm -f '$T/arm' && git switch -q other" \
            ./.aitask-scripts/aitask_pick_own.sh 1 --email a@test.com --expect-status Ready 2>/dev/null) || RC=$?
    else
        printf 'git -C "%s" switch -q other\n' "$T/a" > "$T/after"
        printf 'touch "%s"\n' "$T/after.armed" > "$T/action"
        OUT=$(cd "$T/a" && EXPECT_TEST_ACTION="$T/action" EXPECT_TEST_AFTER_SYNC="$T/after" \
            ./.aitask-scripts/aitask_pick_own.sh 1 --email a@test.com --expect-status Ready 2>/dev/null) || RC=$?
    fi
    check "10h/$when: exit 1" "1" "$RC"
    check "10h/$when: unverified" "1" "$(printf '%s\n' "$OUT" | grep -cx 'STATUS_UNVERIFIED:unknown')"
    check "10h/$when: never OWNED" "0" "$(printf '%s\n' "$OUT" | grep -c '^OWNED:')"
    check "10h/$when: lock released" "free" "$(lock_free "$T/a")"
    check "10h/$when: contributor list unchanged" "$before_emails" "$(cat "$T/a/$EMAILS_REL")"
    check "10h/$when: t1 unchanged on $br" "$main_t1" "$(git -C "$T/a" show "$br:$TASK_REL")"
    check "10h/$when: t1 unchanged on other" "$other_t1" "$(git -C "$T/a" show "other:$TASK_REL")"
    check "10h/$when: no claim commit on either branch" "0" "$(git -C "$T/a" log --all --format=%s | grep -c '^ait: Start work on t1')"
done

echo "=== 11: a task the writer refuses is refused BEFORE the lock ==="
# A quoted key the writer's line parser cannot see: the status write would drop
# it, so the writer refuses. The claim must stop before acquire_lock, not exit
# under set -e with the lock held.
if python3 -c 'import yaml' >/dev/null 2>&1 \
   || "${HOME}/.aitask/venv/bin/python" -c 'import yaml' >/dev/null 2>&1; then
    T="$(new_fixture)"
    sed -i '1a "contributor": someone' "$T/a/$TASK_REL"
    git -C "$T/a" add -A >/dev/null && git -C "$T/a" commit -qm "quoted key" >/dev/null
    before_task="$(cat "$T/a/$TASK_REL")"
    before_emails="$(cat "$T/a/$EMAILS_REL")"
    RC=0
    ERR=$(cd "$T/a" && ./.aitask-scripts/aitask_pick_own.sh 1 --email a@test.com 2>&1 >/dev/null) || RC=$?
    check "11: exit 1" "1" "$RC"
    check "11: the writer's refusal is shown" "1" "$(printf '%s\n' "$ERR" | grep -c 'frontmatter keys')"
    check "11: lock never taken" "free" "$(lock_free "$T/a")"
    check "11: no claim commit" "0" "$(claim_commits "$T/a")"
    check "11: task unchanged" "$before_task" "$(cat "$T/a/$TASK_REL")"
    check "11: contributor list unchanged" "$before_emails" "$(cat "$T/a/$EMAILS_REL")"

    echo "=== 11b: ...and a refusal the under-lock sync brings in releases the lock ==="
    # Clone B gives t1 a quoted key INSIDE the window (after A's pre-lock
    # validation), keeping status Ready: the status guard passes, then the
    # status write is refused. The claim must release the lock it took.
    T="$(new_fixture)"
    cat > "$T/action" <<EOF
set -e
cd "$T/b"
git pull -q
sed -i '1a "contributor": someone' "$TASK_REL"
git commit -q -am "ait: quoted key (another session)"
git push -q
EOF
    before_emails="$(cat "$T/a/$EMAILS_REL")"
    RC=0
    ERR=$(cd "$T/a" && EXPECT_TEST_ACTION="$T/action" \
        ./.aitask-scripts/aitask_pick_own.sh 1 --email a@test.com --expect-status Ready 2>&1 >/dev/null) || RC=$?
    check "11b: the action really ran (A synced B's quoted key)" "1" \
        "$(grep -c '^"contributor": someone$' "$T/a/$TASK_REL")"
    check "11b: exit 1" "1" "$RC"
    check "11b: the writer's refusal is shown" "1" "$(printf '%s\n' "$ERR" | grep -c 'frontmatter keys')"
    check "11b: status still Ready" "Ready" "$(status_of "$T/a/$TASK_REL")"
    check "11b: lock released" "free" "$(lock_free "$T/a")"
    check "11b: no claim commit" "0" "$(claim_commits "$T/a")"
    check "11b: contributor list unchanged" "$before_emails" "$(cat "$T/a/$EMAILS_REL")"
else
    echo "SKIP 11: needs python3 with PyYAML"
fi

echo ""
echo "=== Results ==="
echo "Total:  $TOTAL"
echo "Pass:   $PASS"
echo "Fail:   $FAIL"
[[ "$FAIL" -eq 0 ]] && echo "ALL TESTS PASSED"
[[ "$FAIL" -eq 0 ]]
