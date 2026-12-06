#!/usr/bin/env bash
# test_sync_history_boundary.sh - `ait sync` never republishes commits a rewound
# or rewritten remote dropped, and converges / pushes only the commits it
# checked (t2407).
#
# Run: bash tests/test_sync_history_boundary.sh
# Pre-fix control: SRC=<dir holding the pre-change aitask_sync.sh and
# lib/guarded_merge.sh> bash tests/test_sync_history_boundary.sh — the defect
# cells must go red.
#
# WHAT IS PINNED.
#   history   after each fetch, local-only commits are checked against the
#             remote-tracking reflog before anything rebases, merges or pushes
#             them: a detected rewind/rewrite, and MISSING evidence (no reflog
#             or an empty one — a fresh clone, a deleted or expired reflog),
#             defer with DEFERRED:history_unverified, whose detail carries the
#             reason and the inspection command. A reflog rebuilt by a later
#             fetch is evidence again: legitimate divergence syncs.
#   binding   the converge consumes the checked pair (a moved HEAD is refused,
#             a rebase that started elsewhere is refused before publishing) and
#             the push sends exactly the checked/converged commit, leased to the
#             checked upstream, to the pinned destination ref. The retry
#             re-checks after every refetch.
#   routing   a candidate refusal is one status line and exit 0 (a rebase this
#             run already made locally is kept); an upstream not on origin is
#             refused before any push; a retry that only fast-forwards (the
#             remote already holds the local commits) has nothing to check.
#   ordinary  ahead / diverged / behind / normal race / conflict keep today's
#             verdicts, and git's push output never reaches stdout.
#
# M-rebuilt's local commit is made with a committer date in the past, so it
# predates the rebuilt reflog's entries — the shape a timestamp-based evidence
# rule would wrongly refuse.

set -uo pipefail

TEST_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$TEST_SCRIPT_DIR/.." && pwd)"
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

PASS=0
FAIL=0
TOTAL=0

. "$PROJECT_DIR/tests/lib/asserts.sh"
. "$PROJECT_DIR/tests/lib/sync_fixture.sh"

SRC="${SRC:-}"
TREF="refs/remotes/origin/aitask-data"
PAST="@$(( $(date +%s) - 120 )) +0000"

# --- Helpers ----------------------------------------------------------------

# mk — a branch-mode fixture; with SRC set, the scripts under test come from it.
mk() {
    local t
    t="$(setup_repo)"
    if [[ -n "$SRC" ]]; then
        cp "$SRC/aitask_sync.sh" "$t/local/.aitask-scripts/aitask_sync.sh"
        cp "$SRC/lib/guarded_merge.sh" "$t/local/.aitask-scripts/lib/guarded_merge.sh"
    fi
    mkdir -p "$t/locks"
    echo "$t"
}
dgit() { local t="$1"; shift; git -C "$t/local/.aitask-data" "$@"; }
dhead() { dgit "$1" rev-parse HEAD 2>/dev/null; }
remote_sha() { git -C "$1/remote.git" rev-parse "refs/heads/${2:-aitask-data}" 2>/dev/null; }
on_remote() {   # on_remote <t> <commit> -> yes|no: is <commit> reachable from the remote branch?
    if git -C "$1/remote.git" merge-base --is-ancestor "$2" refs/heads/aitask-data 2>/dev/null; then
        echo yes
    else
        echo no
    fi
}
first_line() { printf '%s\n' "$1" | head -n1; }
reflog_path() { dgit "$1" rev-parse --git-path "logs/$TREF" 2>/dev/null; }
reflog_count() { dgit "$1" reflog show --format=%H "$TREF" 2>/dev/null | wc -l | tr -d ' '; }

# local_commit <t> <file> <text> [date] — commit one appended line in the data
# worktree, optionally with a fixed committer date. Echoes the new sha.
local_commit() {
    local t="$1" f="$2" text="$3" date="${4:-}"
    (
        cd "$t/local/.aitask-data" || exit 1
        printf '%s\n' "$text" >> "aitasks/$f"
        git add "aitasks/$f"
        if [[ -n "$date" ]]; then
            GIT_COMMITTER_DATE="$date" GIT_AUTHOR_DATE="$date" git commit -q -m "local: $text" -- "aitasks/$f"
        else
            git commit -q -m "local: $text" -- "aitasks/$f"
        fi
    ) >/dev/null 2>&1
    dhead "$t"
}

# raw_push <t> <rev> — publish <rev> to the remote's aitask-data straight from
# the data worktree (the tracking ref and its reflog follow, as for any push).
raw_push() { dgit "$1" push -q -f origin "$2:refs/heads/aitask-data" >/dev/null 2>&1; }

# pc2_snippet <t> <snippet> — the shell text of "another machine commits and
# pushes <snippet>'s change"; usable directly or as a seam hook.
pc2_snippet() {
    local t="$1" snippet="$2"
    printf '%s' "rm -rf '$t/pc2' && git clone -q --branch aitask-data '$t/remote.git' '$t/pc2' >/dev/null 2>&1 && ( cd '$t/pc2' && git config user.email pc2@test.com && git config user.name PC2 && git config commit.gpgsign false && mkdir -p aitasks aiplans && $snippet && git add -A && git commit -q -m 'pc2: advance' && git push -q origin aitask-data ) >/dev/null 2>&1"
}
pc2() { eval "$(pc2_snippet "$1" "$2")"; }
# pc2_force_snippet <t> <rev> [snippet] — rewind (or rewrite) the remote to <rev>.
pc2_force_snippet() {
    local t="$1" rev="$2" snippet="${3:-}" extra=""
    [[ -n "$snippet" ]] && extra=" && $snippet && git add -A && git commit -q -m 'pc2: rewrite'"
    printf '%s' "rm -rf '$t/pc2' && git clone -q --branch aitask-data '$t/remote.git' '$t/pc2' >/dev/null 2>&1 && ( cd '$t/pc2' && git config user.email pc2@test.com && git config user.name PC2 && git config commit.gpgsign false && git reset -q --hard $rev$extra && git push -q -f origin aitask-data ) >/dev/null 2>&1"
}
pc2_force() { eval "$(pc2_force_snippet "$@")"; }

enable_seams() { mkdir -p "$1/locks" && touch "$1/locks/.ait_sync_test_seams"; }
# run_sync_seams <t> <point> <hook> [<point> <hook>…] — one sync with seam hooks.
run_sync_seams() {
    local t="$1"; shift
    local -a pts=()
    enable_seams "$t"
    while (( $# >= 2 )); do
        export "AIT_SYNC_SEAM_$1=$2"; pts+=("$1"); shift 2
    done
    run_sync "$t"
    local rc=$? p
    for p in "${pts[@]}"; do unset "AIT_SYNC_SEAM_$p"; done
    return $rc
}
seam_fired() {   # seam_fired <label> <t> <point>
    assert_contains "$1: seam $3 fired" "TEST SEAM ACTIVE - running $3 hook" "$(sync_err "$2")"
}

# The parser the board and syncer use, on this run's stdout.
parse_status() {
    printf '%s' "$1" | python3 -c '
import sys
sys.path.insert(0, sys.argv[1])
import sync_action_runner as s
r = s.parse_sync_output(sys.stdin.read())
print(r.status + ("/" + r.deferred_reason if r.deferred_reason else ""))
' "$PROJECT_DIR/.aitask-scripts/lib"
}
# parse_detail — the deferral detail the board and syncer display.
parse_detail() {
    printf '%s' "$1" | python3 -c '
import sys
sys.path.insert(0, sys.argv[1])
import sync_action_runner as s
print(s.parse_sync_output(sys.stdin.read()).deferred_detail or "")
' "$PROJECT_DIR/.aitask-scripts/lib"
}
status_lines() {
    printf '%s\n' "$1" | grep -cE '^(SYNCED|PUSHED|PULLED|NOTHING|AUTOMERGED|MERGED|NO_NETWORK|NO_REMOTE)$|^(CONFLICT|DEFERRED|ERROR):'
}

# expect_hist_defer <label> <t> <out> <rc> <want_head> <want_remote>
expect_hist_defer() {
    local label="$1" t="$2" out="$3" rc="$4" want_head="$5" want_remote="$6"
    assert_eq "$label: verdict is DEFERRED:history_unverified" "DEFERRED:history_unverified" \
        "$(first_line "$out" | cut -d: -f1-2)"
    assert_eq "$label: parser reads a history_unverified deferral" "DEFERRED/history_unverified" \
        "$(parse_status "$out")"
    assert_eq "$label: exactly one status line" "1" "$(status_lines "$out")"
    assert_eq "$label: exit 0" "0" "$rc"
    assert_eq "$label: HEAD is where it should be" "$want_head" "$(dhead "$t")"
    assert_eq "$label: the remote is unchanged" "$want_remote" "$(remote_sha "$t")"
    assert_contains "$label: stderr names the way out" "./ait git log @{u}..HEAD" "$(sync_err "$t")"
    local detail
    detail="$(parse_detail "$out")"
    assert_contains "$label: the displayed detail names the way out" "review ./ait git log @{u}..HEAD" "$detail"
    assert_contains "$label: the displayed detail gives a reason" "not verified as local: " "$detail"
}

# ait_git_push <t> — the deliberate re-push the deferral recommends.
ait_git_push() {
    (
        cd "$1/local" || exit 1
        sync_isolate_git_config
        export PATH="$PWD/bin:$PATH" TEST_HOSTNAME=testhost AITASKS_LOCK_DIR="$1/locks"
        ./ait git push >/dev/null 2>&1
    )
}

# ===========================================================================
# Ordinary sync — today's verdicts, git's output never on stdout
# ===========================================================================

echo "--- O1: ahead -> PUSHED, one status line, nothing from git on stdout ---"
T="$(mk)"
L="$(local_commit "$T" t20_beta.md "o1")"
OUT="$(run_sync "$T")"; RC=$?
assert_eq "O1: verdict" "PUSHED" "$OUT"
assert_eq "O1: parser status" "PUSHED" "$(parse_status "$OUT")"
assert_eq "O1: exit 0" "0" "$RC"
assert_eq "O1: the remote holds the local commit" "$L" "$(remote_sha "$T")"
assert_not_contains "O1: no push summary on stdout" "To " "$OUT"

echo "--- O2: diverged -> SYNCED, L rebased onto the fetched upstream ---"
T="$(mk)"
L="$(local_commit "$T" t20_beta.md "o2")"
pc2 "$T" 'printf "from pc2\n" >> aitasks/t30_gamma.md'
Y="$(remote_sha "$T")"
OUT="$(run_sync "$T")"; RC=$?
assert_eq "O2: verdict" "SYNCED" "$OUT"
assert_eq "O2: parser status" "SYNCED" "$(parse_status "$OUT")"
assert_eq "O2: the remote is our HEAD" "$(dhead "$T")" "$(remote_sha "$T")"
assert_eq "O2: pc2's commit is in it" "yes" "$(on_remote "$T" "$Y")"
assert_contains "O2: our change is in it" "o2" "$(git -C "$T/remote.git" show refs/heads/aitask-data:aitasks/t20_beta.md 2>/dev/null)"
assert_eq "O2: HEAD's parent is the fetched upstream" "$Y" "$(dgit "$T" rev-parse HEAD^)"

echo "--- O3: behind -> PULLED ---"
T="$(mk)"
pc2 "$T" 'printf "from pc2\n" >> aitasks/t30_gamma.md'
OUT="$(run_sync "$T")"; RC=$?
assert_eq "O3: verdict" "PULLED" "$OUT"
assert_eq "O3: HEAD is the remote tip" "$(remote_sha "$T")" "$(dhead "$T")"

echo "--- O4: normal race (pc2 pushes before our push) -> lease rejects, retry rebases, PUSHED ---"
T="$(mk)"
L="$(local_commit "$T" t20_beta.md "o4")"
OUT="$(run_sync_seams "$T" pre_push "$(pc2_snippet "$T" 'printf "race\n" >> aitasks/t30_gamma.md')")"; RC=$?
seam_fired "O4" "$T" pre_push
assert_eq "O4: verdict (a rebase inside do_push keeps today's PUSHED)" "PUSHED" "$OUT"
assert_eq "O4: exactly one status line" "1" "$(status_lines "$OUT")"
assert_contains "O4: the race commit is on the remote" "race" \
    "$(git -C "$T/remote.git" show refs/heads/aitask-data:aitasks/t30_gamma.md 2>/dev/null)"
assert_contains "O4: our change is on the remote" "o4" \
    "$(git -C "$T/remote.git" show refs/heads/aitask-data:aitasks/t20_beta.md 2>/dev/null)"

echo "--- O5: first push rejected, the remote already holds L -> the retry fast-forwards, PUSHED ---"
# Another process publishes L and builds on it before our push: the retry has no
# local-only commits, fast-forwards, and has nothing left to check or send.
T="$(mk)"
L="$(local_commit "$T" t20_beta.md "o5")"
D="$T/local/.aitask-data"
OUT="$(run_sync_seams "$T" pre_push "git -C '$D' push -q origin $L:refs/heads/aitask-data >/dev/null 2>&1 && $(pc2_snippet "$T" 'printf "on-l\n" >> aitasks/t30_gamma.md')")"; RC=$?
seam_fired "O5" "$T" pre_push
M="$(remote_sha "$T")"
assert_eq "O5: verdict" "PUSHED" "$OUT"
assert_eq "O5: exactly one status line" "1" "$(status_lines "$OUT")"
assert_eq "O5: exit 0" "0" "$RC"
assert_not_contains "O5: no history deferral" "history_unverified" "$OUT"
assert_eq "O5: HEAD fast-forwarded to the remote" "$M" "$(dhead "$T")"
assert_eq "O5: L is on the remote" "yes" "$(on_remote "$T" "$L")"

# ===========================================================================
# Conflict handling (pre-phase characterization: unchanged by t2407)
# ===========================================================================

echo "--- K1: conflicting body edits -> CONFLICT:<file>, rebase aborted, worktree clean ---"
T="$(mk)"
( cd "$T/local/.aitask-data" && printf -- '---\nstatus: Ready\n---\nLOCAL body\n' > aitasks/t20_beta.md \
    && git add aitasks/t20_beta.md && git commit -q -m 'local: body' -- aitasks/t20_beta.md ) >/dev/null 2>&1
L="$(dhead "$T")"
pc2 "$T" "printf -- '---\nstatus: Ready\n---\nREMOTE body\n' > aitasks/t20_beta.md"
R="$(remote_sha "$T")"
OUT="$(run_sync "$T")"; RC=$?
assert_contains_re "K1: verdict is CONFLICT" "^CONFLICT:" "$(first_line "$OUT")"
assert_contains "K1: it names the file" "t20_beta" "$OUT"
assert_eq "K1: HEAD is still the local commit" "$L" "$(dhead "$T")"
assert_eq "K1: the remote is unchanged" "$R" "$(remote_sha "$T")"
assert_eq "K1: no rebase left in progress" "absent" \
    "$( [[ -e "$(dgit "$T" rev-parse --git-path rebase-merge)" ]] && echo present || echo absent )"
assert_eq "K1: no unmerged paths" "" "$(dgit "$T" diff --name-only --diff-filter=U 2>/dev/null)"

echo "--- K2: frontmatter-only conflict -> AUTOMERGED, then published ---"
T="$(mk)"
( cd "$T/local/.aitask-data" && printf -- '---\nstatus: Ready\nboardcol: backlog\nlabels: [api, ui]\n---\nB\n' > aitasks/t20_beta.md \
    && git add aitasks/t20_beta.md && git commit -q -m 'local: labels' -- aitasks/t20_beta.md ) >/dev/null 2>&1
pc2 "$T" "printf -- '---\nstatus: Ready\nboardcol: now\nlabels: [ui]\n---\nB\n' > aitasks/t20_beta.md"
OUT="$(run_sync "$T")"; RC=$?
assert_eq "K2: verdict" "AUTOMERGED" "$(first_line "$OUT")"
assert_eq "K2: the remote is our HEAD" "$(dhead "$T")" "$(remote_sha "$T")"

# ===========================================================================
# Detected rewind / rewrite
# ===========================================================================

echo "--- R1: pure rewind (remote X -> X^, local at X) -> deferral, X not republished ---"
T="$(mk)"
X="$(local_commit "$T" t20_beta.md "r1-x")"
raw_push "$T" "$X"
assert_eq "R1: fixture — X is on the remote" "$X" "$(remote_sha "$T")"
pc2_force "$T" "$X^"
XP="$(remote_sha "$T")"
assert_eq "R1: fixture — the remote was rewound to X^" "$(dgit "$T" rev-parse "$X^")" "$XP"
OUT="$(run_sync "$T")"; RC=$?
expect_hist_defer "R1" "$T" "$OUT" "$RC" "$X" "$XP"
assert_eq "R1: X is not on the remote" "no" "$(on_remote "$T" "$X")"

echo "--- R2: pure rewind + a new local commit L -> deferral, neither X nor L published ---"
T="$(mk)"
X="$(local_commit "$T" t20_beta.md "r2-x")"
raw_push "$T" "$X"
pc2_force "$T" "$X^"
XP="$(remote_sha "$T")"
L="$(local_commit "$T" t30_gamma.md "r2-l")"
OUT="$(run_sync "$T")"; RC=$?
expect_hist_defer "R2" "$T" "$OUT" "$RC" "$L" "$XP"
assert_eq "R2: X is not on the remote" "no" "$(on_remote "$T" "$X")"
assert_eq "R2: L is not on the remote" "no" "$(on_remote "$T" "$L")"

echo "--- R3: rewrite (X dropped, Y added) + local L -> deferral, nothing rebased or merged ---"
T="$(mk)"
X="$(local_commit "$T" t20_beta.md "r3-x")"
raw_push "$T" "$X"
pc2_force "$T" "$X^" 'printf "rewrite\n" >> aitasks/t30_gamma.md'
Y="$(remote_sha "$T")"
L="$(local_commit "$T" t10_alpha.md "r3-l")"
OUT="$(run_sync "$T")"; RC=$?
expect_hist_defer "R3" "$T" "$OUT" "$RC" "$L" "$Y"
assert_eq "R3: X is not on the remote" "no" "$(on_remote "$T" "$X")"

echo "--- R4: rewrite, no new local commit, unrelated protected tracked edit -> deferral (stale-count fix) ---"
T="$(mk)"
X="$(local_commit "$T" t20_beta.md "r4-x")"
raw_push "$T" "$X"
pc2_force "$T" "$X^" 'printf "rewrite\n" >> aitasks/t30_gamma.md'
Y="$(remote_sha "$T")"
plant_lock "$T" 10 "$(lock_yaml_live 10)"
printf 'edit10\n' >> "$T/local/.aitask-data/aitasks/t10_alpha.md"
OUT="$(run_sync "$T")"; RC=$?
expect_hist_defer "R4" "$T" "$OUT" "$RC" "$X" "$Y"
assert_not_contains "R4: not the old misrouted error" "pull_rebase_failed" "$OUT"

echo "--- R5: rewrite + L + a protected file blocking the rebase -> deferral, no merge commit ---"
T="$(mk)"
X="$(local_commit "$T" t20_beta.md "r5-x")"
raw_push "$T" "$X"
L="$(local_commit "$T" t30_gamma.md "r5-l")"
pc2_force "$T" "$X^" 'printf "rewrite\n" >> aitasks/t20_beta.md'
Y="$(remote_sha "$T")"
plant_lock "$T" 10 "$(lock_yaml_live 10)"
printf 'edit10\n' >> "$T/local/.aitask-data/aitasks/t10_alpha.md"
OUT="$(run_sync "$T")"; RC=$?
expect_hist_defer "R5" "$T" "$OUT" "$RC" "$L" "$Y"
assert_eq "R5: HEAD is not a merge" "1" "$(dgit "$T" rev-list --parents -n1 HEAD | awk '{print NF - 1}')"

# ===========================================================================
# Missing evidence
# ===========================================================================

# The rewind is fetched FIRST (by another process), then the tracking history
# is lost, so this run's own fetch changes nothing and records nothing: with no
# usable entries `--fork-point` falls back to the current (rewound) tip and
# equals the merge base — the plausible fork point the explicit evidence rule
# exists for. (A fetch that DOES move the ref records the pre-move value as the
# entry's old side, which the fork-point check itself catches.)
for variant in deleted expired; do
    label="M-$variant"
    echo "--- $label: pure rewind already fetched, tracking reflog $variant -> deferral on each of 3 syncs ---"
    T="$(mk)"
    X="$(local_commit "$T" t20_beta.md "m-x" "$PAST")"
    raw_push "$T" "$X"
    pc2_force "$T" "$X^"
    dgit "$T" fetch -q origin 2>/dev/null
    XP="$(remote_sha "$T")"
    if [[ "$variant" == deleted ]]; then
        rm -f "$(reflog_path "$T")"
        assert_eq "$label: fixture — the reflog is gone" "no" \
            "$(dgit "$T" reflog exists "$TREF" && echo yes || echo no)"
    else
        dgit "$T" reflog expire --expire=now --expire-unreachable=now "$TREF" >/dev/null 2>&1
        assert_eq "$label: fixture — the reflog is empty" "0" "$(reflog_count "$T")"
    fi
    assert_eq "$label: fixture — the fork-point alone looks plausible (equals the merge-base)" \
        "$(dgit "$T" merge-base HEAD '@{u}')" "$(dgit "$T" merge-base --fork-point "$TREF" HEAD 2>/dev/null)"
    for i in 1 2 3; do
        OUT="$(run_sync "$T")"; RC=$?
        expect_hist_defer "$label #$i" "$T" "$OUT" "$RC" "$X" "$XP"
        assert_contains "$label #$i: the reason is missing history" "no upstream history" "$(sync_err "$T")"
        if [[ "$variant" == deleted ]]; then
            assert_contains "$label #$i: the detail says why" "no upstream history recorded" "$(parse_detail "$OUT")"
        else
            assert_contains "$label #$i: the detail says why" "upstream history is empty" "$(parse_detail "$OUT")"
        fi
    done
    assert_eq "$label: X is not on the remote" "no" "$(on_remote "$T" "$X")"
done

echo "--- M-rebuilt: reflog deleted, rebuilt by a later fetch, legitimate divergence -> SYNCED ---"
# A rebuilt reflog is evidence again: the fetch that recreated it recorded the
# pre-move value as the entry's old side, so the fork point is the true one.
# The local commit predates every entry (a timestamp rule would refuse it).
T="$(mk)"
L="$(local_commit "$T" t20_beta.md "mr-l" "$PAST")"
rm -f "$(reflog_path "$T")"
pc2 "$T" 'printf "advance\n" >> aitasks/t30_gamma.md'
dgit "$T" fetch -q origin 2>/dev/null
Y="$(remote_sha "$T")"
assert_eq "M-rebuilt: fixture — the reflog exists again" "yes" \
    "$(dgit "$T" reflog exists "$TREF" && echo yes || echo no)"
OUT="$(run_sync "$T")"; RC=$?
assert_eq "M-rebuilt: verdict" "SYNCED" "$OUT"
assert_eq "M-rebuilt: exit 0" "0" "$RC"
assert_eq "M-rebuilt: the remote is our HEAD" "$(dhead "$T")" "$(remote_sha "$T")"
assert_eq "M-rebuilt: HEAD's parent is the fetched upstream" "$Y" "$(dgit "$T" rev-parse HEAD^)"
assert_contains "M-rebuilt: our change is on the remote" "mr-l" \
    "$(git -C "$T/remote.git" show refs/heads/aitask-data:aitasks/t20_beta.md 2>/dev/null)"

echo "--- M-clone: a fresh git clone (no tracking reflog) with a local commit -> deferral; ./ait git push clears it ---"
T="$(mk)"
F="$T/fresh"
(
    git clone -q "$T/remote.git" "$F" 2>/dev/null
    cd "$F" || exit 1
    git config user.email test@test.com; git config user.name Test; git config commit.gpgsign false
    git worktree add -q .aitask-data aitask-data
    git -C .aitask-data config user.email test@test.com
    git -C .aitask-data config user.name Test
    git -C .aitask-data config commit.gpgsign false
    ln -s .aitask-data/aitasks aitasks
    ln -s .aitask-data/aiplans aiplans
    mkdir -p bin && cp "$T/local/bin/hostname" bin/
    # The framework is the fixture's own copy (which carries SRC when set).
    cp "$T/local/ait" ./ait
    rm -rf .aitask-scripts && cp -r "$T/local/.aitask-scripts" .aitask-scripts
) >/dev/null 2>&1
assert_eq "M-clone: fixture — the clone's tracking ref has no reflog" "no" \
    "$(git -C "$F/.aitask-data" reflog exists "$TREF" && echo yes || echo no)"
( cd "$F/.aitask-data" && printf 'fresh\n' >> aitasks/t20_beta.md && git add aitasks/t20_beta.md \
    && git commit -q -m 'fresh: commit' -- aitasks/t20_beta.md ) >/dev/null 2>&1
FL="$(git -C "$F/.aitask-data" rev-parse HEAD)"
R="$(remote_sha "$T")"
run_fresh() {
    (
        cd "$F" || exit 1
        sync_isolate_git_config
        export PATH="$PWD/bin:$PATH" TEST_HOSTNAME=testhost AITASKS_LOCK_DIR="$T/locks"
        export AITASKS_TMUX_SOCKET="ait_syncfx_nosrv_$$"
        ./.aitask-scripts/aitask_sync.sh --batch 2>"$T/sync_stderr"
    )
}
OUT="$(run_fresh)"; RC=$?
assert_eq "M-clone: verdict" "DEFERRED:history_unverified" "$(first_line "$OUT" | cut -d: -f1-2)"
assert_eq "M-clone: exit 0" "0" "$RC"
assert_eq "M-clone: the remote is unchanged" "$R" "$(remote_sha "$T")"
assert_contains "M-clone: the reason is missing history" "has no reflog" "$(sync_err "$T")"
(
    cd "$F" || exit 1
    sync_isolate_git_config
    export PATH="$PWD/bin:$PATH" TEST_HOSTNAME=testhost AITASKS_LOCK_DIR="$T/locks"
    ./ait git push >/dev/null 2>&1
)
assert_eq "M-clone: the deliberate ./ait git push published it" "$FL" "$(remote_sha "$T")"
OUT="$(run_fresh)"; RC=$?
assert_eq "M-clone: the next sync has nothing to do" "NOTHING" "$OUT"
( cd "$F/.aitask-data" && printf 'fresh2\n' >> aitasks/t30_gamma.md && git add aitasks/t30_gamma.md \
    && git commit -q -m 'fresh: second' -- aitasks/t30_gamma.md ) >/dev/null 2>&1
OUT="$(run_fresh)"; RC=$?
assert_eq "M-clone: a later local commit syncs normally" "PUSHED" "$OUT"

# ===========================================================================
# Binding: the checked inputs carry through to the push
# ===========================================================================

echo "--- B1: rewind (and its fetch, by another process) between the check and the push -> lease rejects, retry defers ---"
T="$(mk)"
X="$(local_commit "$T" t20_beta.md "b1-x")"
raw_push "$T" "$X"
L="$(local_commit "$T" t30_gamma.md "b1-l")"
D="$T/local/.aitask-data"
OUT="$(run_sync_seams "$T" pre_push "$(pc2_force_snippet "$T" "$X^") && git -C '$D' fetch -q origin")"; RC=$?
seam_fired "B1" "$T" pre_push
XP="$(dgit "$T" rev-parse "$X^")"
expect_hist_defer "B1" "$T" "$OUT" "$RC" "$L" "$XP"
assert_eq "B1: X is not on the remote" "no" "$(on_remote "$T" "$X")"

echo "--- B2: HEAD moved to a dropped commit between the check and the push -> the checked L is pushed, never X ---"
T="$(mk)"
X="$(local_commit "$T" t20_beta.md "b2-x")"
raw_push "$T" "$X"
pc2_force "$T" "$X^"
dgit "$T" fetch -q origin 2>/dev/null
dgit "$T" reset -q --hard "$X^"
L="$(local_commit "$T" t30_gamma.md "b2-l")"
OUT="$(run_sync_seams "$T" pre_push "git -C '$T/local/.aitask-data' reset -q --hard $X")"; RC=$?
seam_fired "B2" "$T" pre_push
assert_eq "B2: verdict" "PUSHED" "$(first_line "$OUT")"
assert_eq "B2: the remote holds the checked L" "$L" "$(remote_sha "$T")"
assert_eq "B2: X is not on the remote" "no" "$(on_remote "$T" "$X")"

echo "--- B2r: HEAD moved to X and the push races -> the retry re-pins and defers ---"
T="$(mk)"
X="$(local_commit "$T" t20_beta.md "b2r-x")"
raw_push "$T" "$X"
pc2_force "$T" "$X^"
dgit "$T" fetch -q origin 2>/dev/null
dgit "$T" reset -q --hard "$X^"
L="$(local_commit "$T" t30_gamma.md "b2r-l")"
OUT="$(run_sync_seams "$T" pre_push "git -C '$T/local/.aitask-data' reset -q --hard $X && $(pc2_snippet "$T" 'printf "race\n" >> aitasks/t10_alpha.md')")"; RC=$?
seam_fired "B2r" "$T" pre_push
assert_eq "B2r: verdict" "DEFERRED:history_unverified" "$(first_line "$OUT" | cut -d: -f1-2)"
assert_eq "B2r: exactly one status line" "1" "$(status_lines "$OUT")"
assert_eq "B2r: X is not on the remote" "no" "$(on_remote "$T" "$X")"

echo "--- B3: HEAD moved before the rebase -> ERROR:head_moved, nothing rebased ---"
T="$(mk)"
Z="$(local_commit "$T" t10_alpha.md "b3-z")"
dgit "$T" reset -q --hard HEAD^
L="$(local_commit "$T" t20_beta.md "b3-l")"
pc2 "$T" 'printf "from pc2\n" >> aitasks/t30_gamma.md'
R="$(remote_sha "$T")"
OUT="$(run_sync_seams "$T" pre_pull "git -C '$T/local/.aitask-data' reset -q --hard $Z")"; RC=$?
seam_fired "B3" "$T" pre_pull
assert_eq "B3: verdict" "ERROR:head_moved" "$(first_line "$OUT")"
assert_eq "B3: HEAD is the moved-to commit, not replayed" "$Z" "$(dhead "$T")"
assert_eq "B3: the remote is unchanged" "$R" "$(remote_sha "$T")"
assert_eq "B3: Z is not on the remote" "no" "$(on_remote "$T" "$Z")"

echo "--- B4: the rebase starts from another commit -> ERROR:rebase_unbound, nothing pushed ---"
T="$(mk)"
Z="$(local_commit "$T" t10_alpha.md "b4-z")"
dgit "$T" reset -q --hard HEAD^
L="$(local_commit "$T" t20_beta.md "b4-l")"
pc2 "$T" 'printf "from pc2\n" >> aitasks/t30_gamma.md'
R="$(remote_sha "$T")"
OUT="$(run_sync_seams "$T" pre_bound_rebase "git -C '$T/local/.aitask-data' reset -q --hard $Z")"; RC=$?
seam_fired "B4" "$T" pre_bound_rebase
assert_eq "B4: verdict" "ERROR:rebase_unbound" "$(first_line "$OUT")"
assert_eq "B4: the remote is unchanged" "$R" "$(remote_sha "$T")"
assert_not_contains "B4: Z's change is not on the remote" "b4-z" \
    "$(git -C "$T/remote.git" show refs/heads/aitask-data:aitasks/t10_alpha.md 2>/dev/null)"

echo "--- B5: the destination re-pointed after the check -> the push goes to the pinned ref only ---"
T="$(mk)"
git -C "$T/remote.git" update-ref refs/heads/other refs/heads/aitask-data
OTHER="$(remote_sha "$T" other)"
L="$(local_commit "$T" t20_beta.md "b5-l")"
OUT="$(run_sync_seams "$T" pre_push "git -C '$T/local/.aitask-data' config branch.aitask-data.merge refs/heads/other")"; RC=$?
seam_fired "B5" "$T" pre_push
assert_eq "B5: verdict" "PUSHED" "$(first_line "$OUT")"
assert_eq "B5: aitask-data got L" "$L" "$(remote_sha "$T")"
assert_eq "B5: the other branch is unchanged" "$OTHER" "$(remote_sha "$T" other)"

echo "--- B6: the candidate's own check refuses (reflog gone at push time) -> one DEFERRED line, exit 0 ---"
for attempt in 1 2; do
    label="B6-attempt$attempt"
    T="$(mk)"
    L="$(local_commit "$T" t20_beta.md "b6-l")"
    pc2 "$T" 'printf "from pc2\n" >> aitasks/t30_gamma.md'
    PC2="$(remote_sha "$T")"
    LOGF="$(reflog_path "$T")"
    CNT="$T/bound_calls"
    HOOK="n=\$(cat '$CNT' 2>/dev/null || echo 0); n=\$((n+1)); echo \$n > '$CNT'; [ \$n -eq $attempt ] && rm -f '$LOGF'; true"
    if [[ "$attempt" == 1 ]]; then
        OUT="$(run_sync_seams "$T" pre_push_bound "$HOOK")"; RC=$?
    else
        OUT="$(run_sync_seams "$T" pre_push "$(pc2_snippet "$T" 'printf "race\n" >> aitasks/t10_alpha.md')" pre_push_bound "$HOOK")"; RC=$?
    fi
    seam_fired "$label" "$T" pre_push_bound
    REMOTE_NOW="$(remote_sha "$T")"
    assert_eq "$label: verdict" "DEFERRED:history_unverified" "$(first_line "$OUT" | cut -d: -f1-2)"
    assert_eq "$label: exactly one status line" "1" "$(status_lines "$OUT")"
    assert_eq "$label: exit 0" "0" "$RC"
    assert_not_contains "$label: never ERROR:push_failed" "push_failed" "$OUT"
    assert_eq "$label: L is not on the remote" "no" "$(on_remote "$T" "$L")"
    assert_not_contains "$label: our change is not on the remote" "b6-l" \
        "$(git -C "$T/remote.git" show "$REMOTE_NOW:aitasks/t20_beta.md" 2>/dev/null)"
    assert_eq "$label: the local rebase this run made is kept" "yes" \
        "$(dgit "$T" merge-base --is-ancestor "$PC2" HEAD 2>/dev/null && echo yes || echo no)"
done

echo "--- B7: same pinned inputs, changed history on the retry -> the retry re-checks and defers ---"
T="$(mk)"
A="$(remote_sha "$T")"
X="$(local_commit "$T" t20_beta.md "b7-x")"
D="$T/local/.aitask-data"
ADVANCE="git -C '$D' push -q origin $X:refs/heads/aitask-data >/dev/null 2>&1 && $(pc2_snippet "$T" 'printf "on-x\n" >> aitasks/t30_gamma.md') && git -C '$D' fetch -q origin"
OUT="$(run_sync_seams "$T" pre_push "$ADVANCE" pre_retry_fetch "$(pc2_force_snippet "$T" "$A")")"; RC=$?
seam_fired "B7" "$T" pre_push
seam_fired "B7" "$T" pre_retry_fetch
expect_hist_defer "B7" "$T" "$OUT" "$RC" "$X" "$A"
assert_eq "B7: X is not on the remote" "no" "$(on_remote "$T" "$X")"

# ===========================================================================
# Routing
# ===========================================================================

echo "--- U1: upstream on another remote, origin rewound -> ERROR:upstream_not_origin, nothing pushed ---"
T="$(mk)"
X="$(local_commit "$T" t20_beta.md "u1-x")"
raw_push "$T" "$X"
pc2_force "$T" "$X^"
XP="$(remote_sha "$T")"
git clone -q --bare "$T/remote.git" "$T/other.git" 2>/dev/null
dgit "$T" remote add other "$T/other.git"
dgit "$T" fetch -q other 2>/dev/null
dgit "$T" branch -q -u other/aitask-data 2>/dev/null
OTHER="$(git -C "$T/other.git" rev-parse refs/heads/aitask-data)"
assert_eq "U1: fixture — the upstream is other/aitask-data" "refs/remotes/other/aitask-data" \
    "$(dgit "$T" rev-parse --symbolic-full-name '@{u}')"
OUT="$(run_sync "$T")"; RC=$?
assert_eq "U1: verdict" "ERROR:upstream_not_origin" "$(first_line "$OUT")"
assert_eq "U1: exit 1" "1" "$RC"
assert_eq "U1: origin is unchanged" "$XP" "$(remote_sha "$T")"
assert_eq "U1: other is unchanged" "$OTHER" "$(git -C "$T/other.git" rev-parse refs/heads/aitask-data)"
assert_eq "U1: X is not republished to origin" "no" "$(on_remote "$T" "$X")"

# ===========================================================================
# Post-phase [boundary_reflog_gap_cell]: quiet branch, fully expired reflog
# ===========================================================================

echo "--- Q1: quiet branch, tracking reflog fully expired, a new local commit -> deferral; ./ait git push clears it ---"
T="$(mk)"
L="$(local_commit "$T" t20_beta.md "q1-l")"
dgit "$T" reflog expire --expire=now --expire-unreachable=now "$TREF" >/dev/null 2>&1
assert_eq "Q1: fixture — the reflog is empty" "0" "$(reflog_count "$T")"
R="$(remote_sha "$T")"
OUT="$(run_sync "$T")"; RC=$?
expect_hist_defer "Q1" "$T" "$OUT" "$RC" "$L" "$R"
ait_git_push "$T"
assert_eq "Q1: the deliberate ./ait git push published L" "$L" "$(remote_sha "$T")"
OUT="$(run_sync "$T")"; RC=$?
assert_eq "Q1: no deferral afterwards" "NOTHING" "$OUT"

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
