#!/usr/bin/env bash
# test_task_sync_recovery.sh - the pick-time task_sync recovers past other
# sessions' unsaved files when that is provably safe, and refuses otherwise
# (t1956).
#
# Run: bash tests/test_task_sync_recovery.sh
# SRC=<copy of .aitask-scripts> runs it against a mutated copy (the plan's
# mutants): the copy's task_utils.sh, guarded_merge.sh, task_automerge.sh and
# aitask_pick_own.sh replace the fixture's.
#
# The routes (lib/task_utils.sh, "Pick-time recovery"):
#   no incoming -> none;  behind only -> fast-forward;  diverged -> guarded merge,
#   or the existing task-file resolver on committed content in a temporary
#   checkout, published with a compare-and-swap push FIRST and then applied;
#   legacy diverged / pristine diverged -> today's pull.
# Every cell asserts the outcome globals AND, for every unsaved file, that its
# bytes and inode+ctime are unchanged, it is still dirty, not staged, and in no
# commit. Declines additionally assert nothing changed at all (HEAD, index,
# worktree) and name the refusing guard.

set -uo pipefail

TEST_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$TEST_SCRIPT_DIR/.." && pwd)"
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

PASS=0
FAIL=0
TOTAL=0

. "$PROJECT_DIR/tests/lib/asserts.sh"
. "$PROJECT_DIR/tests/lib/sync_fixture.sh"
declare -F sync_isolate_git_config >/dev/null && sync_isolate_git_config

SRC="${SRC:-$PROJECT_DIR/.aitask-scripts}"
# Private TMPDIR: the isolated resolver's temporary checkouts must all be gone.
RUN_TMP="$(mktemp -d -p "$_SYNC_FIXTURE_BASE")"

# --- helpers ----------------------------------------------------------------

mk() {
    local t
    t="$(setup_repo)"
    if [[ "$SRC" != "$PROJECT_DIR/.aitask-scripts" ]]; then
        cp "$SRC/lib/task_utils.sh" "$SRC/lib/guarded_merge.sh" "$SRC/lib/task_automerge.sh" \
            "$t/local/.aitask-scripts/lib/"
        cp "$SRC/aitask_pick_own.sh" "$t/local/.aitask-scripts/"
    fi
    git -C "$t/local/.aitask-data" config core.logAllRefUpdates true
    mkdir -p "$t/locks"
    echo "$t"
}
dgit() { local t="$1"; shift; git -C "$t/local/.aitask-data" "$@"; }
dhead() { dgit "$1" rev-parse HEAD 2>/dev/null; }
remote_sha() { git -C "$1/remote.git" rev-parse refs/heads/aitask-data 2>/dev/null; }
sha_of() { sha256sum "$1" 2>/dev/null | cut -d' ' -f1; }
ident_of() { stat -c '%i %Z' "$1" 2>/dev/null; }
snap() {   # HEAD + index + worktree, as one digest
    local t="$1"
    { dgit "$t" rev-parse HEAD; dgit "$t" diff; dgit "$t" diff --cached; dgit "$t" status --porcelain=v1; } \
        2>/dev/null | sha256sum | cut -d' ' -f1
}
wt_count() { git -C "$1/local" worktree list --porcelain | grep -c '^worktree '; }

# local_commit <t> <snippet> — commit exactly what <snippet> stages, in the
# data worktree.
local_commit() {
    local t="$1" snippet="$2"
    ( cd "$t/local/.aitask-data" || exit 1; eval "$snippet"; git commit -q -m "local: commit" ) >/dev/null 2>&1
}

# pc2 <t> <snippet> — another machine commits <snippet>'s changes and pushes.
pc2() {
    local t="$1" snippet="$2"
    rm -rf "$t/pc2"
    git clone -q --branch aitask-data "$t/remote.git" "$t/pc2" 2>/dev/null
    (
        cd "$t/pc2" || exit 1
        git config user.email pc2@test.com; git config user.name PC2; git config commit.gpgsign false
        mkdir -p aitasks aiplans
        eval "$snippet"
        git add -A && git commit -q -m "pc2: advance" && git push -q origin aitask-data
    ) >/dev/null 2>&1
}
# pc2_force <t> <rev> [snippet] — rewind (or rewrite) the remote to <rev>.
pc2_force() {
    local t="$1" rev="$2" snippet="${3:-}"
    rm -rf "$t/pc2"
    git clone -q --branch aitask-data "$t/remote.git" "$t/pc2" 2>/dev/null
    (
        cd "$t/pc2" || exit 1
        git config user.email pc2@test.com; git config user.name PC2; git config commit.gpgsign false
        git reset -q --hard "$rev"
        if [[ -n "$snippet" ]]; then eval "$snippet"; git add -A && git commit -q -m "pc2: rewrite"; fi
        git push -q -f origin aitask-data
    ) >/dev/null 2>&1
}
# The local checkout catches up with the remote as it is now (an earlier sync).
catch_up() { dgit "$1" fetch -q origin 2>/dev/null; dgit "$1" merge -q --ff-only origin/aitask-data 2>/dev/null; }

enable_seams() { touch "$1/locks/.ait_sync_test_seams"; }

# run_ts <t> [VAR=value ...] — task_sync in the fixture, results in $t/ts.out.
run_ts() {
    local t="$1"; shift
    (
        cd "$t/local" || exit 1
        export AITASKS_LOCK_DIR="$t/locks" PATH="$t/local/bin:$PATH" TMPDIR="$RUN_TMP"
        local kv
        for kv in "$@"; do export "${kv?}"; done
        SCRIPT_DIR="$t/local/.aitask-scripts"
        # shellcheck disable=SC1091
        source "$SCRIPT_DIR/lib/task_utils.sh"
        set +eu
        task_sync 2>"$t/ts.err"
        printf 'STATUS=%s\nREASON=%s\nROUTE=%s\nDECLINED=%s\nPUB=%s\nUNPULLED=%s\nUNPUSHED=%s\n' \
            "$TASK_SYNC_STATUS" "$TASK_SYNC_REASON" "$TASK_SYNC_ROUTE" "$TASK_SYNC_DECLINED" \
            "$TASK_SYNC_MERGE_PUBLISHED" "$TASK_SYNC_UNPULLED" "$TASK_SYNC_UNPUSHED"
    ) > "$t/ts.out" 2>>"$t/ts.err"
}
ts() { sed -n "s/^$2=//p" "$1/ts.out"; }

# Record a protected file's state, then assert it is preserved.
declare -A P_SHA=() P_ID=() P_LOG=()
protect() {   # protect <t> <rel> — make an unsaved edit and record it
    local t="$1" rel="$2" f="$1/local/.aitask-data/$2"
    printf 'unsaved edit\n' >> "$f"
    P_SHA["$t|$rel"]="$(sha_of "$f")"; P_ID["$t|$rel"]="$(ident_of "$f")"
    P_LOG["$t|$rel"]="$(dgit "$t" log --format=%H HEAD -- "$rel" | wc -l)"
}
expect_preserved() {   # expect_preserved <label> <t> <rel>
    local l="$1" t="$2" rel="$3" f="$2/local/.aitask-data/$3"
    assert_eq "$l: $rel bytes unchanged" "${P_SHA["$t|$rel"]}" "$(sha_of "$f")"
    assert_eq "$l: $rel never rewritten (inode+ctime)" "${P_ID["$t|$rel"]}" "$(ident_of "$f")"
    assert_eq "$l: $rel still dirty" "1" "$(dgit "$t" status --porcelain=v1 -- "$rel" | grep -c .)"
    assert_eq "$l: $rel not staged" "" "$(dgit "$t" diff --cached --name-only -- "$rel")"
    assert_eq "$l: $rel in no new commit" "${P_LOG["$t|$rel"]}" "$(dgit "$t" log --format=%H HEAD -- "$rel" | wc -l)"
}
expect_declined() {   # expect_declined <label> <t> <snap-before> <slug> [reason]
    local l="$1" t="$2" before="$3" slug="$4" reason="${5:-}"
    assert_eq "$l: failed" "failed" "$(ts "$t" STATUS)"
    assert_eq "$l: the refusing guard is named" "$slug" "$(ts "$t" DECLINED)"
    assert_contains "$l: stderr names the guard" "($slug)" "$(cat "$t/ts.err")"
    assert_eq "$l: nothing changed (HEAD, index, worktree)" "$before" "$(snap "$t")"
    [[ -z "$reason" ]] || assert_eq "$l: reason" "$reason" "$(ts "$t" REASON)"
}

# Supported frontmatter conflict (test_sync_branch_mode_automerge Test 1 shape):
# adjacent lines, so git cannot merge it textually and the driver must.
seed_fm_task() {
    local t="$1"
    cat > "$t/local/.aitask-data/aitasks/t5_fm.md" <<'EOF'
---
priority: high
status: Ready
boardcol: backlog
labels: [ui]
updated_at: 2026-01-01 10:00
---
Task body stays the same
EOF
    dgit "$t" add aitasks/t5_fm.md && dgit "$t" commit -q -m "seed t5" && dgit "$t" push -q 2>/dev/null
}
fm_conflict() {   # remote changes boardcol, local changes labels (adjacent)
    local t="$1"
    pc2 "$t" "sed -i 's/^boardcol: backlog/boardcol: now/' aitasks/t5_fm.md"
    local_commit "$t" "sed -i 's/^labels: \\[ui\\]/labels: [api, ui]/' aitasks/t5_fm.md && git add aitasks/t5_fm.md"
}
set_userconfig() {   # the ordinary, ignored per-user config
    printf 'email: me@test.com\n' > "$1/local/.aitask-data/aitasks/metadata/userconfig.yaml"
}

UC=aitasks/metadata/userconfig.yaml

# ============================================================================
echo "--- none: no incoming, another session's dirty file -> up-to-date ---"
T="$(mk)"
protect "$T" aitasks/t10_alpha.md
PRE="$(dhead "$T")"
run_ts "$T"
assert_eq "none: up-to-date" "up-to-date" "$(ts "$T" STATUS)"
assert_eq "none: route" "none" "$(ts "$T" ROUTE)"
assert_eq "none: HEAD unchanged" "$PRE" "$(dhead "$T")"
expect_preserved "none" "$T" aitasks/t10_alpha.md

echo "--- none, ahead only: a local commit, nothing incoming -> up-to-date ---"
T="$(mk)"
local_commit "$T" 'printf "x\n" >> aitasks/t20_beta.md && git add aitasks/t20_beta.md'
protect "$T" aitasks/t10_alpha.md
PRE="$(dhead "$T")"
run_ts "$T"
assert_eq "ahead-only: up-to-date" "up-to-date" "$(ts "$T" STATUS)"
assert_eq "ahead-only: route" "none" "$(ts "$T" ROUTE)"
assert_eq "ahead-only: HEAD unchanged" "$PRE" "$(dhead "$T")"

echo "--- ff: behind only, disjoint dirty file -> fast-forward ---"
T="$(mk)"
pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
protect "$T" aitasks/t10_alpha.md
run_ts "$T"
assert_eq "ff: synced" "synced" "$(ts "$T" STATUS)"
assert_eq "ff: route" "ff" "$(ts "$T" ROUTE)"
assert_eq "ff: HEAD is the remote tip" "$(remote_sha "$T")" "$(dhead "$T")"
expect_preserved "ff" "$T" aitasks/t10_alpha.md

echo "--- merge: diverged and disjoint, dirty tracked file -> merged and published ---"
T="$(mk)"
local_commit "$T" 'printf "local\n" >> aitasks/t20_beta.md && git add aitasks/t20_beta.md'
pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
protect "$T" aitasks/t10_alpha.md
run_ts "$T"
assert_eq "merge: synced" "synced" "$(ts "$T" STATUS)"
assert_eq "merge: route" "merge" "$(ts "$T" ROUTE)"
assert_eq "merge: published" "yes" "$(ts "$T" PUB)"
assert_eq "merge: a merge commit" "2" "$(dgit "$T" rev-list --parents -n1 HEAD | awk '{print NF-1}')"
assert_eq "merge: the remote holds it" "$(dhead "$T")" "$(remote_sha "$T")"
assert_eq "merge: 0 ahead" "0" "$(dgit "$T" rev-list --count '@{u}..HEAD')"
assert_eq "merge: 0 behind" "0" "$(dgit "$T" rev-list --count 'HEAD..@{u}')"
expect_preserved "merge" "$T" aitasks/t10_alpha.md

echo "--- merge with only the ignored userconfig present (not pristine) ---"
T="$(mk)"
set_userconfig "$T"
UC_SHA="$(sha_of "$T/local/.aitask-data/$UC")"; UC_ID="$(ident_of "$T/local/.aitask-data/$UC")"
local_commit "$T" 'printf "local\n" >> aitasks/t20_beta.md && git add aitasks/t20_beta.md'
pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
run_ts "$T"
assert_eq "merge+uc: route merge (never today's rebase)" "merge" "$(ts "$T" ROUTE)"
assert_eq "merge+uc: synced" "synced" "$(ts "$T" STATUS)"
assert_eq "merge+uc: userconfig bytes" "$UC_SHA" "$(sha_of "$T/local/.aitask-data/$UC")"
assert_eq "merge+uc: userconfig never rewritten" "$UC_ID" "$(ident_of "$T/local/.aitask-data/$UC")"

echo "--- pristine diverged -> today's pull (rebase) ---"
T="$(mk)"
local_commit "$T" 'printf "local\n" >> aitasks/t20_beta.md && git add aitasks/t20_beta.md'
pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
R_TIP="$(remote_sha "$T")"
run_ts "$T"
assert_eq "pristine: route rebase" "rebase" "$(ts "$T" ROUTE)"
assert_eq "pristine: synced" "synced" "$(ts "$T" STATUS)"
assert_eq "pristine: linear (local commit replayed on the remote tip)" "$R_TIP" "$(dhead "$T"~1 2>/dev/null || dgit "$T" rev-parse HEAD~1)"
assert_eq "pristine: no merge commit" "0" "$(dgit "$T" rev-list --merges --count "${R_TIP}..HEAD")"

echo "--- add-then-delete history with an unsaved ignored file -> merge keeps it ---"
T="$(mk)"
local_commit "$T" "printf 'tracked once\n' > $UC && git add -f $UC"
local_commit "$T" "git rm -q --cached $UC && rm -f $UC"
printf 'UNSAVED\n' > "$T/local/.aitask-data/$UC"
pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
run_ts "$T"
assert_eq "add-then-delete: route merge" "merge" "$(ts "$T" ROUTE)"
assert_eq "add-then-delete: synced" "synced" "$(ts "$T" STATUS)"
assert_eq "add-then-delete: the unsaved ignored file survives" "UNSAVED" "$(cat "$T/local/.aitask-data/$UC" 2>/dev/null)"
# Pre-fix control: the same shape under a plain rebase onto the pinned tip
# deletes the file (rc 0) — the hazard is real, so the cell is not vacuous.
T2="$(mk)"
local_commit "$T2" "printf 'tracked once\n' > $UC && git add -f $UC"
local_commit "$T2" "git rm -q --cached $UC && rm -f $UC"
printf 'UNSAVED\n' > "$T2/local/.aitask-data/$UC"
pc2 "$T2" 'printf "remote\n" >> aitasks/t30_gamma.md'
dgit "$T2" fetch -q origin 2>/dev/null
dgit "$T2" rebase -q --no-autostash origin/aitask-data >/dev/null 2>&1
assert_eq "add-then-delete control: a rebase deletes it" "MISSING" "$(cat "$T2/local/.aitask-data/$UC" 2>/dev/null || echo MISSING)"

echo "--- upstream rewrite: dirty -> boundary_unverified; pristine -> today's pull ---"
for variant in dirty pristine; do
    T="$(mk)"
    pc2 "$T" 'printf -- "---\nstatus: Ready\n---\nS\n" > aitasks/t40_s.md'
    S_PARENT="$(git -C "$T/remote.git" rev-parse 'refs/heads/aitask-data~1')"
    catch_up "$T"
    local_commit "$T" 'printf "local\n" >> aitasks/t20_beta.md && git add aitasks/t20_beta.md'
    pc2_force "$T" "$S_PARENT" 'printf "s2\n" >> aitasks/t30_gamma.md'
    REWRITTEN="$(remote_sha "$T")"
    [[ "$variant" == dirty ]] && protect "$T" aitasks/t10_alpha.md
    BEFORE="$(snap "$T")"
    run_ts "$T"
    if [[ "$variant" == dirty ]]; then
        expect_declined "rewrite/dirty" "$T" "$BEFORE" boundary_unverified history_unverified
        assert_eq "rewrite/dirty: the remote is untouched" "$REWRITTEN" "$(remote_sha "$T")"
    else
        assert_eq "rewrite/pristine: today's pull" "rebase" "$(ts "$T" ROUTE)"
        assert_eq "rewrite/pristine: synced" "synced" "$(ts "$T" STATUS)"
        assert_eq "rewrite/pristine: the dropped task is not resurrected" "absent" \
            "$([[ -e "$T/local/.aitask-data/aitasks/t40_s.md" ]] && echo present || echo absent)"
        assert_contains "rewrite/pristine: the local commit is kept" "local" "$(cat "$T/local/.aitask-data/aitasks/t20_beta.md")"
    fi
done

echo "--- remote rewind (behind = 0) with a dirty file -> never 'up to date' ---"
T="$(mk)"
pc2 "$T" 'printf -- "---\nstatus: Ready\n---\nS\n" > aitasks/t40_s.md'
S_PARENT="$(git -C "$T/remote.git" rev-parse 'refs/heads/aitask-data~1')"
catch_up "$T"
pc2_force "$T" "$S_PARENT"
protect "$T" aitasks/t10_alpha.md
BEFORE="$(snap "$T")"
run_ts "$T"
expect_declined "rewind" "$T" "$BEFORE" boundary_unverified history_unverified
assert_eq "rewind: not accepted as none" "" "$(ts "$T" ROUTE | grep -x none)"
assert_eq "rewind: nothing pushed (the remote stays rewound)" "$S_PARENT" "$(remote_sha "$T")"

echo "--- supported frontmatter conflict, userconfig present -> resolved ---"
for variant in plain with_dirty; do
    T="$(mk)"
    seed_fm_task "$T"
    set_userconfig "$T"
    UC_SHA="$(sha_of "$T/local/.aitask-data/$UC")"; UC_ID="$(ident_of "$T/local/.aitask-data/$UC")"
    fm_conflict "$T"
    [[ "$variant" == with_dirty ]] && protect "$T" aitasks/t20_beta.md
    WT_BEFORE="$(wt_count "$T")"
    run_ts "$T"
    assert_eq "resolve/$variant: route resolved" "resolved" "$(ts "$T" ROUTE)"
    assert_eq "resolve/$variant: synced" "synced" "$(ts "$T" STATUS)"
    assert_eq "resolve/$variant: published" "yes" "$(ts "$T" PUB)"
    assert_eq "resolve/$variant: 0 ahead / 0 behind" "0 0" \
        "$(dgit "$T" rev-list --count '@{u}..HEAD') $(dgit "$T" rev-list --count 'HEAD..@{u}')"
    # The driver's board policy keeps the LOCAL boardcol, exactly as today's
    # pull + auto-merge does (test_sync_branch_mode_automerge.sh Test 1).
    assert_contains "resolve/$variant: board placement as today's resolver" "boardcol: backlog" "$(cat "$T/local/.aitask-data/aitasks/t5_fm.md")"
    assert_contains "resolve/$variant: the local edit" "labels: [api, ui]" "$(cat "$T/local/.aitask-data/aitasks/t5_fm.md")"
    assert_eq "resolve/$variant: userconfig byte-identical" "$UC_SHA" "$(sha_of "$T/local/.aitask-data/$UC")"
    assert_eq "resolve/$variant: userconfig never rewritten" "$UC_ID" "$(ident_of "$T/local/.aitask-data/$UC")"
    assert_eq "resolve/$variant: no worktree left registered" "$WT_BEFORE" "$(wt_count "$T")"
    assert_eq "resolve/$variant: no temporary checkout left" "" "$(ls "$RUN_TMP" | grep '^ait_resolve' || true)"
    [[ "$variant" == with_dirty ]] && expect_preserved "resolve/with_dirty" "$T" aitasks/t20_beta.md
done

echo "--- the isolated resolution equals today's pull + auto-merge (same driver, same orientation) ---"
T="$(mk)"; seed_fm_task "$T"; set_userconfig "$T"; fm_conflict "$T"; run_ts "$T"
TA_ROUTE="$(ts "$T" ROUTE)"; TA_FILE="$(cat "$T/local/.aitask-data/aitasks/t5_fm.md")"
T2="$(mk)"; seed_fm_task "$T2"; fm_conflict "$T2"; run_ts "$T2"
assert_eq "resolve==today: the twin took today's pull" "rebase" "$(ts "$T2" ROUTE)"
assert_eq "resolve==today: the first took the isolated resolution" "resolved" "$TA_ROUTE"
assert_eq "resolve==today: identical task file" "$(cat "$T2/local/.aitask-data/aitasks/t5_fm.md")" "$TA_FILE"

echo "--- resolved, but the conflicting file is itself unsaved -> protected_written ---"
T="$(mk)"
seed_fm_task "$T"
fm_conflict "$T"
protect "$T" aitasks/t5_fm.md
WT_BEFORE="$(wt_count "$T")"; BEFORE="$(snap "$T")"; R_BEFORE="$(remote_sha "$T")"
run_ts "$T"
expect_declined "resolve/dirty-overlap" "$T" "$BEFORE" protected_written dirty_worktree
assert_eq "resolve/dirty-overlap: nothing published" "$R_BEFORE" "$(remote_sha "$T")"
assert_eq "resolve/dirty-overlap: worktree list unchanged" "$WT_BEFORE" "$(wt_count "$T")"

echo "--- unsupported (body) conflict -> unresolved_conflict ---"
T="$(mk)"
pc2 "$T" 'printf "theirs body\n" >> aitasks/t20_beta.md'
local_commit "$T" 'printf "ours body\n" >> aitasks/t20_beta.md && git add aitasks/t20_beta.md'
protect "$T" aitasks/t10_alpha.md
WT_BEFORE="$(wt_count "$T")"; BEFORE="$(snap "$T")"
run_ts "$T"
expect_declined "unresolved" "$T" "$BEFORE" unresolved_conflict dirty_worktree
assert_eq "unresolved: worktree list unchanged" "$WT_BEFORE" "$(wt_count "$T")"
assert_eq "unresolved: no MERGE_HEAD" "" "$(dgit "$T" rev-parse -q --verify MERGE_HEAD)"

echo "--- clean same-file overlap (different lines) -> resolved with no driver call ---"
T="$(mk)"
( cd "$T/local/.aitask-data" && printf 'l1\nl2\nl3\nl4\nl5\nl6\n' >> aitasks/t30_gamma.md && git add -A && git commit -q -m six && git push -q ) >/dev/null 2>&1
pc2 "$T" "sed -i 's/^l1$/L1-remote/' aitasks/t30_gamma.md"
local_commit "$T" "sed -i 's/^l6$/L6-local/' aitasks/t30_gamma.md && git add aitasks/t30_gamma.md"
protect "$T" aitasks/t20_beta.md
set_userconfig "$T"
run_ts "$T"
assert_eq "clean-overlap: route resolved" "resolved" "$(ts "$T" ROUTE)"
assert_contains "clean-overlap: remote line" "L1-remote" "$(cat "$T/local/.aitask-data/aitasks/t30_gamma.md")"
assert_contains "clean-overlap: local line" "L6-local" "$(cat "$T/local/.aitask-data/aitasks/t30_gamma.md")"
assert_not_contains "clean-overlap: no driver ran" "auto-merged" "$(dgit "$T" log -1 --format=%s)"
expect_preserved "clean-overlap" "$T" aitasks/t20_beta.md

echo "--- mixed candidate: a clean overlap plus a driver-resolved conflict ---"
T="$(mk)"
seed_fm_task "$T"
( cd "$T/local/.aitask-data" && printf 'l1\nl2\nl3\nl4\nl5\nl6\n' >> aitasks/t30_gamma.md && git add -A && git commit -q -m six && git push -q ) >/dev/null 2>&1
pc2 "$T" "sed -i 's/^boardcol: backlog/boardcol: now/' aitasks/t5_fm.md; sed -i 's/^l1$/L1-remote/' aitasks/t30_gamma.md"
local_commit "$T" "sed -i 's/^labels: \\[ui\\]/labels: [api, ui]/' aitasks/t5_fm.md; sed -i 's/^l6$/L6-local/' aitasks/t30_gamma.md; git add -A"
protect "$T" aitasks/t20_beta.md
run_ts "$T"
assert_eq "mixed: resolved" "resolved" "$(ts "$T" ROUTE)"
assert_contains "mixed: driver result" "labels: [api, ui]" "$(cat "$T/local/.aitask-data/aitasks/t5_fm.md")"
assert_contains "mixed: driver result (board placement as today)" "boardcol: backlog" "$(cat "$T/local/.aitask-data/aitasks/t5_fm.md")"
assert_contains "mixed: clean file merged by git" "L6-local" "$(cat "$T/local/.aitask-data/aitasks/t30_gamma.md")"
assert_contains "mixed: driver commit message" "auto-merged 1 task file" "$(dgit "$T" log -1 --format=%s)"

echo "--- result-consistency guard: a resolver result that drops the local edit ---"
T="$(mk)"
seed_fm_task "$T"
fm_conflict "$T"
local_commit "$T" 'printf "local-only\n" >> aitasks/t30_gamma.md && git add aitasks/t30_gamma.md'
protect "$T" aitasks/t20_beta.md
enable_seams "$T"
BEFORE="$(snap "$T")"; R_BEFORE="$(remote_sha "$T")"
# The hook replaces the candidate tree with U's own tree: what a driver that did
# nothing, over an untouched U index, would produce.
run_ts "$T" 'AIT_SYNC_SEAM_pre_resolved_check=tree="$(_ait_data_git rev-parse "$u^{tree}")"'
assert_eq "consistency: failed" "failed" "$(ts "$T" STATUS)"
assert_contains "consistency: named" "consistency" "$(cat "$T/ts.err")"
assert_eq "consistency: nothing published" "$R_BEFORE" "$(remote_sha "$T")"
assert_eq "consistency: nothing applied" "$BEFORE" "$(snap "$T")"

echo "--- resolver fails before MERGE_HEAD (merge.verifySignatures) -> fail closed ---"
T="$(mk)"
seed_fm_task "$T"
fm_conflict "$T"
protect "$T" aitasks/t20_beta.md
git -C "$T/local" config merge.verifySignatures true
WT_BEFORE="$(wt_count "$T")"; BEFORE="$(snap "$T")"; R_BEFORE="$(remote_sha "$T")"
run_ts "$T"
assert_eq "verifysig: failed" "failed" "$(ts "$T" STATUS)"
assert_contains "verifysig: merge rc named" "merge_rc=" "$(cat "$T/ts.err")"
assert_eq "verifysig: nothing published" "$R_BEFORE" "$(remote_sha "$T")"
assert_eq "verifysig: nothing applied" "$BEFORE" "$(snap "$T")"
assert_contains "verifysig: the local edit is still in HEAD" "labels: [api, ui]" "$(dgit "$T" show HEAD:aitasks/t5_fm.md)"
assert_eq "verifysig: the temporary checkout is gone" "$WT_BEFORE" "$(wt_count "$T")"

echo "--- cleanup scope: an unrelated unavailable worktree keeps its registration ---"
T="$(mk)"
seed_fm_task "$T"
set_userconfig "$T"
fm_conflict "$T"
git -C "$T/local" worktree add -q --detach "$T/other_wt" HEAD 2>/dev/null
mv "$T/other_wt" "$T/other_wt_moved"
git -C "$T/local" config gc.worktreePruneExpire now
CDIR="$(git -C "$T/local" rev-parse --path-format=absolute --git-common-dir)"
OTHER_ADMIN="$(ls "$CDIR/worktrees" | grep '^other_wt')"
assert_eq "cleanup-scope: fixture — the other registration exists" "1" "$(printf '%s\n' "$OTHER_ADMIN" | grep -c .)"
run_ts "$T"
assert_eq "cleanup-scope: resolved" "resolved" "$(ts "$T" ROUTE)"
assert_eq "cleanup-scope: the other registration survives" "1" \
    "$(ls "$CDIR/worktrees" | grep -cx "$OTHER_ADMIN")"
assert_eq "cleanup-scope: only it and the data worktree remain" "2" "$(ls "$CDIR/worktrees" | wc -l)"

echo "--- order-sensitive clean merge (merge=union): oracle order is U then H ---"
T="$(mk)"
( cd "$T/local/.aitask-data" && mkdir -p notes && printf 'notes/*.txt merge=union\n' > .gitattributes \
    && printf 'start\n' > notes/log.txt && git add -A && git commit -q -m union && git push -q ) >/dev/null 2>&1
pc2 "$T" 'echo REMOTE >> notes/log.txt'
local_commit "$T" 'echo LOCAL >> notes/log.txt && git add notes/log.txt'
protect "$T" aitasks/t10_alpha.md
run_ts "$T"
assert_eq "union: resolved" "resolved" "$(ts "$T" ROUTE)"
assert_eq "union: U's line before H's (the oracle's order)" "start,REMOTE,LOCAL," \
    "$(tr '\n' ',' < "$T/local/.aitask-data/notes/log.txt")"
# Control: the reverse oracle order really differs, so the cell is order-sensitive.
REV="$(dgit "$T" merge-tree --write-tree "HEAD^2" "HEAD^1" | head -n1)"
assert_eq "union control: the H-then-U order differs" "start,LOCAL,REMOTE," \
    "$(dgit "$T" show "$REV:notes/log.txt" | tr '\n' ',')"

echo "--- declines: incoming touches the dirty path ---"
T="$(mk)"
pc2 "$T" 'printf "remote\n" >> aitasks/t10_alpha.md'
protect "$T" aitasks/t10_alpha.md
BEFORE="$(snap "$T")"
run_ts "$T"
expect_declined "ff/touches-dirty" "$T" "$BEFORE" protected_written dirty_worktree
expect_preserved "ff/touches-dirty" "$T" aitasks/t10_alpha.md
T="$(mk)"
local_commit "$T" 'printf "local\n" >> aitasks/t20_beta.md && git add aitasks/t20_beta.md'
pc2 "$T" 'printf "remote\n" >> aitasks/t10_alpha.md'
protect "$T" aitasks/t10_alpha.md
BEFORE="$(snap "$T")"
run_ts "$T"
expect_declined "merge/touches-dirty" "$T" "$BEFORE" protected_written dirty_worktree

echo "--- declines: an ignored file would be written ---"
T="$(mk)"
set_userconfig "$T"
pc2 "$T" "printf 'theirs\n' > $UC && git add -f $UC"
BEFORE="$(snap "$T")"; UC_SHA="$(sha_of "$T/local/.aitask-data/$UC")"
run_ts "$T"
expect_declined "ff/ignored" "$T" "$BEFORE" ignored_written ff_ignored
assert_eq "ff/ignored: userconfig unchanged" "$UC_SHA" "$(sha_of "$T/local/.aitask-data/$UC")"
T="$(mk)"
set_userconfig "$T"
local_commit "$T" 'printf "local\n" >> aitasks/t20_beta.md && git add aitasks/t20_beta.md'
pc2 "$T" "printf 'theirs\n' > $UC && git add -f $UC"
BEFORE="$(snap "$T")"
run_ts "$T"
expect_declined "merge/ignored" "$T" "$BEFORE" ignored_written ff_ignored

echo "--- declines: criss-cross history (two merge bases) ---"
T="$(mk)"
local_commit "$T" 'printf "a1\n" >> aitasks/t20_beta.md && git add aitasks/t20_beta.md'
dgit "$T" push -q origin HEAD:refs/heads/side 2>/dev/null
pc2 "$T" 'printf "b1\n" >> aitasks/t30_gamma.md'
dgit "$T" fetch -q origin 2>/dev/null
dgit "$T" merge -q --no-edit origin/aitask-data >/dev/null 2>&1
rm -rf "$T/pc2"; git clone -q --branch aitask-data "$T/remote.git" "$T/pc2" 2>/dev/null
( cd "$T/pc2" && git config user.email pc2@test.com && git config user.name PC2 && git config commit.gpgsign false \
    && git fetch -q origin side && git merge -q --no-edit FETCH_HEAD && git push -q origin aitask-data ) >/dev/null 2>&1
dgit "$T" fetch -q origin 2>/dev/null
assert_eq "criss-cross: fixture — two merge bases" "2" \
    "$(dgit "$T" merge-base --all HEAD '@{u}' | wc -l | tr -d ' ')"
protect "$T" aitasks/t10_alpha.md
BEFORE="$(snap "$T")"
run_ts "$T"
assert_eq "criss-cross: failed" "failed" "$(ts "$T" STATUS)"
assert_eq "criss-cross: declined by a history guard" "1" \
    "$(ts "$T" DECLINED | grep -cxE 'multiple_merge_bases|boundary_unverified')"
assert_eq "criss-cross: nothing changed" "$BEFORE" "$(snap "$T")"

echo "--- declines: the worktree is mid-rebase -> today's outcome, state untouched ---"
T="$(mk)"
protect "$T" aitasks/t10_alpha.md
GD="$(dgit "$T" rev-parse --absolute-git-dir)"
mkdir -p "$GD/rebase-merge"
run_ts "$T"
assert_eq "mid-rebase: failed" "failed" "$(ts "$T" STATUS)"
assert_eq "mid-rebase: today's reason" "rebase_in_progress" "$(ts "$T" REASON)"
assert_eq "mid-rebase: the state is left in place" "yes" "$([[ -d "$GD/rebase-merge" ]] && echo yes || echo no)"
rmdir "$GD/rebase-merge"

echo "--- start binding (ff): moves before the pre-check / inside the window ---"
T="$(mk)"; enable_seams "$T"
pc2 "$T" 'printf "a\n" >> aitasks/t20_beta.md'; catch_up "$T"   # H~1 differs only in t20
pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
protect "$T" aitasks/t10_alpha.md
H0="$(dhead "$T")"
run_ts "$T" 'AIT_SYNC_SEAM_pre_pull_apply=git -C .aitask-data reset -q --keep HEAD~1'
assert_eq "bind/ff-before: declined" "head_moved" "$(ts "$T" DECLINED)"
assert_eq "bind/ff-before: nothing applied (HEAD is where the racer left it)" "$(dgit "$T" rev-parse "$H0~1")" "$(dhead "$T")"
T="$(mk)"; enable_seams "$T"
pc2 "$T" 'printf "a\n" >> aitasks/t20_beta.md'; catch_up "$T"   # H~1 differs only in t20
pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
protect "$T" aitasks/t10_alpha.md
run_ts "$T" 'AIT_SYNC_SEAM_pre_bound_apply=git -C .aitask-data reset -q --keep HEAD~1'
assert_eq "bind/ff-window: failed" "failed" "$(ts "$T" STATUS)"
assert_eq "bind/ff-window: never 'nothing changed' (unknown)" "unknown" "$(ts "$T" REASON)"
assert_contains "bind/ff-window: names the move" "moved" "$(cat "$T/ts.err")"
expect_preserved "bind/ff-window" "$T" aitasks/t10_alpha.md
T="$(mk)"; enable_seams "$T"
pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
H0="$(dhead "$T")"
run_ts "$T" 'AIT_SYNC_SEAM_pre_bound_apply=git -C .aitask-data switch -q -c other'
assert_eq "bind/ff-switch: failed" "failed" "$(ts "$T" STATUS)"
assert_contains "bind/ff-switch: names the branch it ran on" "refs/heads/other" "$(cat "$T/ts.err")"
assert_eq "bind/ff-switch: the synced branch is untouched" "$H0" "$(dgit "$T" rev-parse refs/heads/aitask-data)"
dgit "$T" switch -q aitask-data 2>/dev/null
# A same-SHA switch BEFORE the pre-check: only the branch half of the pre-check
# can see it (the commit is unchanged), so it must decline with nothing written
# rather than fast-forward the other branch and be caught afterwards.
T="$(mk)"; enable_seams "$T"
pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
H0="$(dhead "$T")"
run_ts "$T" 'AIT_SYNC_SEAM_pre_pull_apply=git -C .aitask-data switch -q -c other'
assert_eq "bind/ff-switch-before: declined" "head_moved" "$(ts "$T" DECLINED)"
assert_eq "bind/ff-switch-before: the other branch was not advanced" "$H0" "$(dgit "$T" rev-parse refs/heads/other)"
assert_eq "bind/ff-switch-before: the synced branch is untouched" "$H0" "$(dgit "$T" rev-parse refs/heads/aitask-data)"
dgit "$T" switch -q aitask-data 2>/dev/null
T="$(mk)"; enable_seams "$T"
pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
run_ts "$T" 'AIT_SYNC_SEAM_pre_pull_apply=git -C .aitask-data commit -q --allow-empty -m racer'
assert_eq "bind/ff-descendant: declined" "head_moved" "$(ts "$T" DECLINED)"
assert_eq "bind/ff-descendant: HEAD is the racer's commit" "racer" "$(dgit "$T" log -1 --format=%s)"

echo "--- start binding (merge): a move inside the window after publication ---"
T="$(mk)"; enable_seams "$T"
local_commit "$T" 'printf "local\n" >> aitasks/t20_beta.md && git add aitasks/t20_beta.md'
pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
protect "$T" aitasks/t10_alpha.md
run_ts "$T" 'AIT_SYNC_SEAM_pre_bound_apply=git -C .aitask-data reset -q --keep HEAD~1'
assert_eq "bind/merge-window: failed" "failed" "$(ts "$T" STATUS)"
assert_eq "bind/merge-window: published first" "yes" "$(ts "$T" PUB)"
assert_contains "bind/merge-window: names the move" "moved" "$(cat "$T/ts.err")"
expect_preserved "bind/merge-window" "$T" aitasks/t10_alpha.md

echo "--- publish: rejected by the remote -> nothing applied ---"
T="$(mk)"
local_commit "$T" 'printf "local\n" >> aitasks/t20_beta.md && git add aitasks/t20_beta.md'
pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
protect "$T" aitasks/t10_alpha.md
printf '#!/bin/sh\necho "rejected by test hook" >&2\nexit 1\n' > "$T/remote.git/hooks/pre-receive"
chmod +x "$T/remote.git/hooks/pre-receive"
H0="$(dhead "$T")"; R_BEFORE="$(remote_sha "$T")"
run_ts "$T"
assert_eq "publish/rejected: failed" "failed" "$(ts "$T" STATUS)"
assert_eq "publish/rejected: not published" "no" "$(ts "$T" PUB)"
assert_eq "publish/rejected: nothing applied" "$H0" "$(dhead "$T")"
assert_eq "publish/rejected: remote unchanged" "$R_BEFORE" "$(remote_sha "$T")"
rm -f "$T/remote.git/hooks/pre-receive"

echo "--- publish: exactly the merge, nothing else ---"
T="$(mk)"; enable_seams "$T"
local_commit "$T" 'printf "local\n" >> aitasks/t20_beta.md && git add aitasks/t20_beta.md'
pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
set_userconfig "$T"
dgit "$T" config push.default matching
dgit "$T" branch zzz-local 2>/dev/null
# push.followTags would add an annotated tag reachable from the merge.
dgit "$T" config push.followTags true
dgit "$T" tag -a -m "local tag" zzz-tag HEAD 2>/dev/null
run_ts "$T" 'AIT_SYNC_SEAM_pre_publish=git -C .aitask-data commit -q --allow-empty -m extra'
REMOTE_NOW="$(remote_sha "$T")"
assert_eq "publish/exact: the remote holds a merge" "2" \
    "$(git -C "$T/remote.git" rev-list --parents -n1 "$REMOTE_NOW" | awk '{print NF-1}')"
assert_eq "publish/exact: the extra local commit is not on the remote" "1" \
    "$(dgit "$T" rev-list --count "$REMOTE_NOW..HEAD")"
assert_eq "publish/exact: no other branch was pushed" "" \
    "$(git -C "$T/remote.git" for-each-ref --format='%(refname)' refs/heads/zzz-local)"
assert_eq "publish/exact: the followTags control tag exists locally" "1" \
    "$(dgit "$T" tag -l zzz-tag | grep -c .)"
assert_eq "publish/exact: no tag rode along (push.followTags)" "" \
    "$(git -C "$T/remote.git" for-each-ref --format='%(refname)' refs/tags/)"
assert_eq "publish/exact: the apply declined (published, not applied)" "head_moved" "$(ts "$T" DECLINED)"
assert_contains "publish/exact: says it is published" "is published" "$(cat "$T/ts.err")"

echo "--- publish: the remote is rewound / advanced at pre_publish ---"
T="$(mk)"; enable_seams "$T"
pc2 "$T" 'printf -- "---\nstatus: Ready\n---\nS\n" > aitasks/t40_s.md'
BASE_BEFORE_S="$(git -C "$T/remote.git" rev-parse 'refs/heads/aitask-data~1')"
pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
local_commit "$T" 'printf "local\n" >> aitasks/t20_beta.md && git add aitasks/t20_beta.md'
protect "$T" aitasks/t10_alpha.md
H0="$(dhead "$T")"
REWIND_CMD="git clone -q --branch aitask-data '$T/remote.git' '$T/rw' && git -C '$T/rw' reset -q --hard $BASE_BEFORE_S && git -C '$T/rw' push -q -f origin aitask-data; rm -rf '$T/rw'"
run_ts "$T" "AIT_SYNC_SEAM_pre_publish=$REWIND_CMD"
assert_eq "publish/rewind: failed" "failed" "$(ts "$T" STATUS)"
assert_eq "publish/rewind: history_unverified" "history_unverified" "$(ts "$T" REASON)"
assert_eq "publish/rewind: the remote stays rewound" "$BASE_BEFORE_S" "$(remote_sha "$T")"
assert_eq "publish/rewind: nothing applied" "$H0" "$(dhead "$T")"
assert_eq "publish/rewind: the dropped task is not on the remote" "" \
    "$(git -C "$T/remote.git" ls-tree --name-only refs/heads/aitask-data aitasks/ | grep t40_s || true)"
expect_preserved "publish/rewind" "$T" aitasks/t10_alpha.md
T="$(mk)"; enable_seams "$T"
local_commit "$T" 'printf "local\n" >> aitasks/t20_beta.md && git add aitasks/t20_beta.md'
pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
protect "$T" aitasks/t10_alpha.md
H0="$(dhead "$T")"
ADV_CMD="git clone -q --branch aitask-data '$T/remote.git' '$T/adv' && git -C '$T/adv' -c user.email=a@t -c user.name=A commit -q --allow-empty -m advance && git -C '$T/adv' push -q origin aitask-data; rm -rf '$T/adv'"
run_ts "$T" "AIT_SYNC_SEAM_pre_publish=$ADV_CMD"
assert_eq "publish/advance: remote_moved" "remote_moved" "$(ts "$T" DECLINED)"
assert_eq "publish/advance: an ordinary race (local_diverged)" "local_diverged" "$(ts "$T" REASON)"
assert_eq "publish/advance: nothing applied" "$H0" "$(dhead "$T")"

echo "--- merge fetch race: ignored file present; the racer force-adds it after the fetch ---"
T="$(mk)"; enable_seams "$T"
set_userconfig "$T"
UC_SHA="$(sha_of "$T/local/.aitask-data/$UC")"
local_commit "$T" 'printf "local\n" >> aitasks/t20_beta.md && git add aitasks/t20_beta.md'
pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
H0="$(dhead "$T")"
RACE_CMD="git clone -q --branch aitask-data '$T/remote.git' '$T/race' && printf 'racer\n' > '$T/race/$UC' && git -C '$T/race' add -f '$UC' && git -C '$T/race' -c user.email=r@t -c user.name=R commit -q -m racer && git -C '$T/race' push -q origin aitask-data; rm -rf '$T/race'"
run_ts "$T" "AIT_SYNC_SEAM_post_fetch=$RACE_CMD"
assert_eq "race: the CAS publish refused it" "remote_moved" "$(ts "$T" DECLINED)"
assert_eq "race: nothing applied" "$H0" "$(dhead "$T")"
assert_eq "race: userconfig byte-identical" "$UC_SHA" "$(sha_of "$T/local/.aitask-data/$UC")"
run_ts "$T"
assert_eq "race: the next sync sees the racer and refuses it" "ignored_written" "$(ts "$T" DECLINED)"
assert_eq "race: userconfig still byte-identical" "$UC_SHA" "$(sha_of "$T/local/.aitask-data/$UC")"

echo "--- late staged entry after publication -> refreshed protections refuse ---"
T="$(mk)"; enable_seams "$T"
set_userconfig "$T"
local_commit "$T" 'printf "local\n" >> aitasks/t20_beta.md && git add aitasks/t20_beta.md'
pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
H0="$(dhead "$T")"
STAGE_CMD="git -C .aitask-data show origin/aitask-data:aitasks/t30_gamma.md > .aitask-data/aitasks/t30_gamma.md && git -C .aitask-data add aitasks/t30_gamma.md"
run_ts "$T" "AIT_SYNC_SEAM_post_publish=$STAGE_CMD"
STAGED_BLOB="$(dgit "$T" ls-files -s aitasks/t30_gamma.md | awk '{print $2}')"
assert_eq "late-staged: declined" "protected_written" "$(ts "$T" DECLINED)"
assert_eq "late-staged: published, not applied" "yes" "$(ts "$T" PUB)"
assert_contains "late-staged: says so" "is published" "$(cat "$T/ts.err")"
assert_eq "late-staged: the staged entry survives" "aitasks/t30_gamma.md" "$(dgit "$T" diff --cached --name-only)"
assert_eq "late-staged: same blob as the published merge" "$(git -C "$T/remote.git" rev-parse 'refs/heads/aitask-data:aitasks/t30_gamma.md')" "$STAGED_BLOB"
assert_eq "late-staged: HEAD unchanged" "$H0" "$(dhead "$T")"

echo "--- deleted upstream branch with an intact tracking ref ---"
T="$(mk)"
protect "$T" aitasks/t10_alpha.md
TR_BEFORE="$(dgit "$T" rev-parse refs/remotes/origin/aitask-data)"
git -C "$T/remote.git" update-ref -d refs/heads/aitask-data
BEFORE="$(snap "$T")"
run_ts "$T"
assert_eq "deleted-upstream: failed" "failed" "$(ts "$T" STATUS)"
assert_eq "deleted-upstream: unknown (git's own refusal, classified as today)" "unknown" "$(ts "$T" REASON)"
assert_eq "deleted-upstream: route not none" "" "$(ts "$T" ROUTE)"
assert_eq "deleted-upstream: nothing changed" "$BEFORE" "$(snap "$T")"
assert_eq "deleted-upstream: tracking ref untouched" "$TR_BEFORE" "$(dgit "$T" rev-parse refs/remotes/origin/aitask-data)"
dgit "$T" fetch --quiet origin >/dev/null 2>&1
assert_eq "deleted-upstream control: a no-argument fetch returns 0 here" "0" "$?"

echo "--- degrade: no guarded_merge.sh -> today's outcome ---"
T="$(mk)"
rm -f "$T/local/.aitask-scripts/lib/guarded_merge.sh"
pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
local_commit "$T" 'printf "local\n" >> aitasks/t20_beta.md && git add aitasks/t20_beta.md'
protect "$T" aitasks/t10_alpha.md
run_ts "$T"
assert_eq "degrade: today's failure" "dirty_worktree" "$(ts "$T" REASON)"
assert_eq "degrade: today's pull ran" "rebase" "$(ts "$T" ROUTE)"

# ============================================================================
# Through aitask_pick_own.sh in branch mode.
claim() {   # claim <t> <task> [flags...] [-- VAR=value...] -> OUT, RC
    local t="$1" task="$2"; shift 2
    local -a flags=() envs=()
    while (( $# )); do [[ "$1" == "--" ]] && { shift; envs=("$@"); break; }; flags+=("$1"); shift; done
    RC=0
    OUT="$(cd "$t/local" && env AITASKS_LOCK_DIR="$t/locks" PATH="$t/local/bin:$PATH" TMPDIR="$RUN_TMP" \
        TEST_HOSTNAME=testhost ${envs[@]+"${envs[@]}"} ./.aitask-scripts/aitask_pick_own.sh "$task" \
        --email me@test.com ${flags[@]+"${flags[@]}"} 2>"$t/claim.err")" || RC=$?
}
lock_state() { ( cd "$1/local" && PATH="$1/local/bin:$PATH" TEST_HOSTNAME=testhost \
    ./.aitask-scripts/aitask_lock.sh --check "$2" >/dev/null 2>&1 ) && echo locked || echo free; }
claim_commits() { dgit "$1" log --all --format=%s | grep -c "^ait: Start work on t$2" || true; }

echo "--- guarded claim through resolution: supported conflict, userconfig present ---"
T="$(mk)"
seed_fm_task "$T"
set_userconfig "$T"
fm_conflict "$T"
claim "$T" 10 --expect-status Ready
assert_eq "claim/resolved: OWNED" "1" "$(printf '%s\n' "$OUT" | grep -cx 'OWNED:10')"
assert_contains "claim/resolved: the merge is in history" "auto-merged" "$(dgit "$T" log --format=%s -5)"

for mode in guarded ordinary; do
    echo "--- 10i ($mode): the remote is rewound while the merge is published -> the pick stops ---"
    T="$(mk)"; enable_seams "$T"
    pc2 "$T" 'printf -- "---\nstatus: Ready\n---\nS\n" > aitasks/t40_s.md'
    BASE_BEFORE_S="$(git -C "$T/remote.git" rev-parse 'refs/heads/aitask-data~1')"
    pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
    local_commit "$T" 'printf "local\n" >> aitasks/t20_beta.md && git add aitasks/t20_beta.md'
    protect "$T" aitasks/t20_beta.md
    T10_BEFORE="$(cat "$T/local/.aitask-data/aitasks/t10_alpha.md")"
    REWIND_CMD="git clone -q --branch aitask-data '$T/remote.git' '$T/rw' && git -C '$T/rw' reset -q --hard $BASE_BEFORE_S && git -C '$T/rw' push -q -f origin aitask-data; rm -rf '$T/rw'"
    flags=(); [[ "$mode" == guarded ]] && flags=(--expect-status Ready)
    claim "$T" 10 ${flags[@]+"${flags[@]}"} -- "AIT_SYNC_SEAM_pre_publish=$REWIND_CMD"
    assert_eq "10i/$mode: exit 1" "1" "$RC"
    assert_eq "10i/$mode: history_unverified" "1" "$(printf '%s\n' "$OUT" | grep -cx 'STATUS_UNVERIFIED:history_unverified')"
    assert_eq "10i/$mode: never OWNED" "0" "$(printf '%s\n' "$OUT" | grep -c '^OWNED:')"
    assert_eq "10i/$mode: lock free" "free" "$(lock_state "$T" 10)"
    assert_eq "10i/$mode: no claim commit" "0" "$(claim_commits "$T" 10)"
    assert_eq "10i/$mode: task file unchanged" "$T10_BEFORE" "$(cat "$T/local/.aitask-data/aitasks/t10_alpha.md")"
    assert_eq "10i/$mode: the remote stays rewound" "$BASE_BEFORE_S" "$(remote_sha "$T")"
done

echo "--- ordinary pick after a pre-existing rewind -> stops before claiming or pushing ---"
T="$(mk)"
pc2 "$T" 'printf -- "---\nstatus: Ready\n---\nS\n" > aitasks/t40_s.md'
S_PARENT="$(git -C "$T/remote.git" rev-parse 'refs/heads/aitask-data~1')"
catch_up "$T"
pc2_force "$T" "$S_PARENT"
protect "$T" aitasks/t20_beta.md
claim "$T" 10
assert_eq "rewind/ordinary: exit 1" "1" "$RC"
assert_eq "rewind/ordinary: history_unverified" "1" "$(printf '%s\n' "$OUT" | grep -cx 'STATUS_UNVERIFIED:history_unverified')"
assert_eq "rewind/ordinary: lock free" "free" "$(lock_state "$T" 10)"
assert_eq "rewind/ordinary: no claim commit" "0" "$(claim_commits "$T" 10)"
assert_eq "rewind/ordinary: the remote stays rewound (t40 not republished)" "$S_PARENT" "$(remote_sha "$T")"

echo "--- ff: a tracked path named '--' staged to the incoming bytes -> declined, staged entry kept ---"
T="$(mk)"
pc2 "$T" 'printf "v1\n" > ./--'
catch_up "$T"
pc2 "$T" 'printf "v2\n" > ./--'
printf 'v2\n' > "$T/local/.aitask-data/--"
dgit "$T" add -- ./--
STAGED_BEFORE="$(dgit "$T" ls-files -s -- ./--)"
BEFORE="$(snap "$T")"; H0="$(dhead "$T")"
run_ts "$T"
expect_declined "dashdash" "$T" "$BEFORE" protected_written
assert_eq "dashdash: HEAD unchanged" "$H0" "$(dhead "$T")"
assert_eq "dashdash: the staged entry survives (same blob)" "$STAGED_BEFORE" "$(dgit "$T" ls-files -s -- ./--)"
assert_eq "dashdash: still staged" "--" "$(dgit "$T" diff --cached --name-only)"

echo "--- ordinary pick: incoming force-adds the ignored userconfig.yaml -> never overwritten ---"
T="$(mk)"
set_userconfig "$T"
UC_SHA="$(sha_of "$T/local/.aitask-data/$UC")"; UC_ID="$(ident_of "$T/local/.aitask-data/$UC")"
pc2 "$T" "mkdir -p aitasks/metadata && printf 'email: other@test.com\n' > $UC && git add -f $UC"
REMOTE_BEFORE="$(remote_sha "$T")"
claim "$T" 10
assert_eq "uc-pick: OWNED (the claim itself is best-effort-pushed)" "1" "$(printf '%s\n' "$OUT" | grep -cx 'OWNED:10')"
assert_contains "uc-pick: the sync declined the update" "(ignored_written)" "$(cat "$T/claim.err")"
assert_contains "uc-pick: the push was not retried through a plain pull" "not retried" "$(cat "$T/claim.err")"
assert_eq "uc-pick: userconfig.yaml bytes unchanged" "$UC_SHA" "$(sha_of "$T/local/.aitask-data/$UC")"
assert_eq "uc-pick: userconfig.yaml never rewritten (inode+ctime)" "$UC_ID" "$(ident_of "$T/local/.aitask-data/$UC")"
assert_eq "uc-pick: the incoming commit was not applied" "no" \
    "$(dgit "$T" merge-base --is-ancestor "$REMOTE_BEFORE" HEAD 2>/dev/null && echo yes || echo no)"
assert_eq "uc-pick: the remote is unchanged (the claim stays local)" "$REMOTE_BEFORE" "$(remote_sha "$T")"
assert_eq "uc-pick: no rebase or merge left in progress" "" \
    "$(ls "$(dgit "$T" rev-parse --absolute-git-dir)" | grep -E '^(rebase-merge|rebase-apply|MERGE_HEAD)$' || true)"

echo "--- guarded claim: the task is renamed between the two syncs -> the claim lands on the new path ---"
T="$(mk)"; enable_seams "$T"
protect "$T" aitasks/t20_beta.md
cat > "$T/rename.sh" <<RENAME
[ -e "$T/rename.done" ] && exit 0
touch "$T/rename.done"
rm -rf "$T/rn"
git clone -q --branch aitask-data "$T/remote.git" "$T/rn" && cd "$T/rn" &&
git -c user.email=r@t -c user.name=R mv aitasks/t10_alpha.md aitasks/t10_renamed.md &&
git -c user.email=r@t -c user.name=R commit -q -m "rename t10" && git push -q origin aitask-data
RENAME
claim "$T" 10 --expect-status Ready -- "AIT_SYNC_SEAM_post_fetch=bash $T/rename.sh"
assert_eq "rename: OWNED" "1" "$(printf '%s\n' "$OUT" | grep -cx 'OWNED:10')"
assert_eq "rename: the rename arrived between the syncs" "yes" "$([[ -e "$T/rename.done" ]] && echo yes || echo no)"
assert_eq "rename: exactly one claim commit" "1" "$(claim_commits "$T" 10)"
assert_eq "rename: HEAD's renamed task is Implementing" "status: Implementing" \
    "$(dgit "$T" show HEAD:aitasks/t10_renamed.md 2>/dev/null | grep '^status:')"
assert_eq "rename: the claim commit touches the renamed path" "aitasks/t10_renamed.md" \
    "$(dgit "$T" show --format= --name-only HEAD)"
assert_eq "rename: nothing left uncommitted on it" "" "$(dgit "$T" status --porcelain=v1 -- aitasks/t10_renamed.md)"
expect_preserved "rename" "$T" aitasks/t20_beta.md

for mode in guarded ordinary; do
    echo "--- refused publish + failed refetch ($mode) -> the pick stops before claiming or pushing ---"
    T="$(mk)"; enable_seams "$T"
    local_commit "$T" 'printf "local\n" >> aitasks/t20_beta.md && git add aitasks/t20_beta.md'
    pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
    protect "$T" aitasks/t20_beta.md
    H0="$(dhead "$T")"
    T10_BEFORE="$(cat "$T/local/.aitask-data/aitasks/t10_alpha.md")"
    # The remote advances (the lease refuses the push), and the refetch cannot
    # reach it: fetches use url, pushes keep the real pushurl.
    cat > "$T/advance_and_cut.sh" <<CUT
rm -rf "$T/adv"
git clone -q --branch aitask-data "$T/remote.git" "$T/adv" &&
git -C "$T/adv" -c user.email=a@t -c user.name=A commit -q --allow-empty -m advance &&
git -C "$T/adv" push -q origin aitask-data
git -C "$T/local/.aitask-data" config remote.origin.pushurl "$T/remote.git"
git -C "$T/local/.aitask-data" config remote.origin.url "$T/no-such-remote.git"
CUT
    flags=(); [[ "$mode" == guarded ]] && flags=(--expect-status Ready)
    claim "$T" 10 ${flags[@]+"${flags[@]}"} -- "AIT_SYNC_SEAM_pre_publish=bash $T/advance_and_cut.sh"
    ADV_TIP="$(remote_sha "$T")"
    assert_eq "refetch-fail/$mode: exit 1" "1" "$RC"
    assert_eq "refetch-fail/$mode: history_unverified" "1" "$(printf '%s\n' "$OUT" | grep -cx 'STATUS_UNVERIFIED:history_unverified')"
    assert_eq "refetch-fail/$mode: never OWNED" "0" "$(printf '%s\n' "$OUT" | grep -c '^OWNED:')"
    assert_eq "refetch-fail/$mode: lock free" "free" "$(lock_state "$T" 10)"
    assert_eq "refetch-fail/$mode: no claim commit" "0" "$(claim_commits "$T" 10)"
    assert_eq "refetch-fail/$mode: task file unchanged" "$T10_BEFORE" "$(cat "$T/local/.aitask-data/aitasks/t10_alpha.md")"
    assert_eq "refetch-fail/$mode: nothing applied locally" "$H0" "$(dhead "$T")"
    assert_eq "refetch-fail/$mode: the remote tip is the advance, not a merge" "advance" \
        "$(git -C "$T/remote.git" log -1 --format=%s "$ADV_TIP")"
    expect_preserved "refetch-fail/$mode" "$T" aitasks/t20_beta.md
done

echo "--- ordinary pick: the isolated resolution fails (verifySignatures) -> no unguarded retry ---"
T="$(mk)"
seed_fm_task "$T"
set_userconfig "$T"
UC_SHA="$(sha_of "$T/local/.aitask-data/$UC")"; UC_ID="$(ident_of "$T/local/.aitask-data/$UC")"
# The remote changes t5's boardcol AND force-adds userconfig.yaml; the local side
# changes t5's labels: the overlap sends it to the isolated resolver, whose merge
# then fails fatally (H is unsigned).
pc2 "$T" "sed -i 's/^boardcol: backlog/boardcol: now/' aitasks/t5_fm.md && mkdir -p aitasks/metadata && printf 'email: other@test.com\n' > $UC && git add -f $UC"
local_commit "$T" "sed -i 's/^labels: \\[ui\\]/labels: [api, ui]/' aitasks/t5_fm.md && git add aitasks/t5_fm.md"
git -C "$T/local" config merge.verifySignatures true
R_BEFORE="$(remote_sha "$T")"
claim "$T" 10
assert_eq "verifysig-pick: OWNED (the pick itself continues)" "1" "$(printf '%s\n' "$OUT" | grep -cx 'OWNED:10')"
assert_contains "verifysig-pick: the isolated resolution failed" "merge_rc=" "$(cat "$T/claim.err")"
assert_contains "verifysig-pick: the push was not retried through a plain pull" "not retried" "$(cat "$T/claim.err")"
assert_contains "verifysig-pick: the warning names the failure" "(resolve_failed)" "$(cat "$T/claim.err")"
assert_eq "verifysig-pick: userconfig.yaml bytes unchanged" "$UC_SHA" "$(sha_of "$T/local/.aitask-data/$UC")"
assert_eq "verifysig-pick: userconfig.yaml never rewritten (inode+ctime)" "$UC_ID" "$(ident_of "$T/local/.aitask-data/$UC")"
assert_eq "verifysig-pick: the incoming commit was not applied" "no" \
    "$(dgit "$T" merge-base --is-ancestor "$R_BEFORE" HEAD 2>/dev/null && echo yes || echo no)"
assert_eq "verifysig-pick: the remote is unchanged" "$R_BEFORE" "$(remote_sha "$T")"
assert_eq "verifysig-pick: no rebase or merge left in progress" "" \
    "$(ls "$(dgit "$T" rev-parse --absolute-git-dir)" | grep -E '^(rebase-merge|rebase-apply|MERGE_HEAD)$' || true)"

echo "--- ordinary pick: the remote rejects the candidate merge (add-then-delete history) -> no unguarded retry ---"
T="$(mk)"
local_commit "$T" "printf 'tracked once\n' > $UC && git add -f $UC"
local_commit "$T" "git rm -q --cached $UC && rm -f $UC"
printf 'UNSAVED\n' > "$T/local/.aitask-data/$UC"
pc2 "$T" 'printf "remote\n" >> aitasks/t30_gamma.md'
# A server hook that refuses any merge commit; it reports "[remote rejected]",
# not a moved remote, and the refetch then finds the remote unchanged.
cat > "$T/remote.git/hooks/pre-receive" <<'HOOK'
#!/bin/sh
while read old new ref; do
    for c in $(git rev-list "$old..$new"); do
        if [ "$(git rev-list --parents -n1 "$c" | wc -w)" -gt 2 ]; then
            echo "merge commits are rejected here (test hook)" >&2
            exit 1
        fi
    done
done
exit 0
HOOK
chmod +x "$T/remote.git/hooks/pre-receive"
R_BEFORE="$(remote_sha "$T")"
claim "$T" 10
assert_eq "hook-pick: OWNED (the pick itself continues)" "1" "$(printf '%s\n' "$OUT" | grep -cx 'OWNED:10')"
assert_contains "hook-pick: the publish was refused" "merge commits are rejected" "$(cat "$T/claim.err")"
assert_contains "hook-pick: the push was not retried through a plain pull" "not retried" "$(cat "$T/claim.err")"
assert_eq "hook-pick: the unsaved ignored file survives the whole pick" "UNSAVED" \
    "$(cat "$T/local/.aitask-data/$UC" 2>/dev/null || echo MISSING)"
assert_eq "hook-pick: the remote is unchanged" "$R_BEFORE" "$(remote_sha "$T")"
assert_eq "hook-pick: no rebase or merge left in progress" "" \
    "$(ls "$(dgit "$T" rev-parse --absolute-git-dir)" | grep -E '^(rebase-merge|rebase-apply|MERGE_HEAD)$' || true)"
rm -f "$T/remote.git/hooks/pre-receive"

echo ""
echo "==================================="
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
if [[ "$FAIL" -eq 0 ]]; then
    echo "ALL TESTS PASSED"
    exit 0
else
    echo "SOME TESTS FAILED"
    exit 1
fi
