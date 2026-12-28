#!/usr/bin/env bash
# test_task_worktree_helper.sh - Tests for aitask_task_worktree.sh (t1548).
# Run: bash tests/test_task_worktree_helper.sh
#
# The helper is the single canonical classifier for "where does this task's
# worktree actually live", and it is destructive. These tests therefore cover
# three families:
#
#   * the t1548 regression itself (cases 3, 5): a worktree moved out of
#     aiwork/<task_name> must be found and removed. Case 5 fails against the old
#     hardcoded trio, which removed nothing;
#   * every refusal that stands between the helper and someone's data (6-9, 13,
#     17, 19) - each one is load-bearing, not defensive garnish;
#   * the transport and verdict contracts the callers rely on (10, 11, 16, 20).

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd
. "$PROJECT_DIR/tests/lib/asserts.sh"
HELPER="$PROJECT_DIR/.aitask-scripts/aitask_task_worktree.sh"

PASS=0
FAIL=0
TOTAL=0

ROOTS=()
cleanup() {
    cd "$PROJECT_DIR" || true  # cd-guard: cleanup only removes absolute paths below
    local r
    for r in "${ROOTS[@]:-}"; do
        [[ -n "$r" && -d "$r" ]] && chmod -R u+w "$r" 2>/dev/null
        [[ -n "$r" ]] && rm -rf "$r"
    done
    return 0
}
trap cleanup EXIT

# fresh_repo -> creates a temp repo, cds into it, sets REPO / PRIMARY / OUTSIDE.
fresh_repo() {
    local root
    root="$(mktemp -d "${TMPDIR:-/tmp}/t1548test.XXXXXX")"
    # Physical spelling: git records worktree paths canonicalized, and macOS
    # TMPDIR is a /var -> /private/var symlink with a trailing slash.
    root="$(cd "$root" && pwd -P)"
    ROOTS+=("$root")
    OUTSIDE="$root"
    REPO="$root/repo"
    mkdir -p "$REPO"
    git -C "$REPO" init -q
    git -C "$REPO" config user.email t@t
    git -C "$REPO" config user.name t
    git -C "$REPO" commit -q --allow-empty -m init
    cd "$REPO" || exit 1
    PRIMARY="$(git symbolic-ref --short HEAD)"
}

# run_helper <args...> -> stdout in OUT, stderr in ERR, exit status in RC.
run_helper() {
    local errfile
    errfile="$(mktemp "${TMPDIR:-/tmp}/t1548err.XXXXXX")"
    RC=0
    OUT="$("$HELPER" "$@" 2>"$errfile")" || RC=$?
    ERR="$(cat "$errfile")"
    rm -f "$errfile"
}

echo "=== Case 1: resolve, nothing exists ==="
fresh_repo
run_helper resolve tA
assert_eq "1: resolve prints NONE" "NONE" "$OUT"
assert_eq "1: resolve exits 0" "0" "$RC"

echo "=== Case 2: resolve, conventional worktree ==="
fresh_repo
git worktree add -q -b aitask/tA aiwork/tA "$PRIMARY"
run_helper resolve tA
assert_eq "2: USABLE at the conventional path" "USABLE $(cd aiwork/tA && pwd -P)" "$OUT"

echo "=== Case 3: resolve after 'git worktree move' (t1548 core) ==="
fresh_repo
git worktree add -q -b aitask/tA aiwork/tA "$PRIMARY"
git worktree move aiwork/tA "$OUTSIDE/moved"
run_helper resolve tA
assert_eq "3: USABLE at the NEW path" "USABLE $OUTSIDE/moved" "$OUT"
assert_not_contains "3: never reports the conventional path" "aiwork/tA" "$OUT"

echo "=== Case 4: resolve after a manual mv (stale record) ==="
fresh_repo
git worktree add -q -b aitask/tA aiwork/tA "$PRIMARY"
mv aiwork/tA "$OUTSIDE/mv1"
run_helper resolve tA
assert_contains "4: reports STALE, not USABLE/NONE" "STALE " "$OUT"
assert_contains "4: names the recorded (old) path" "aiwork/tA" "$OUT"

echo "=== Case 5: remove --force on a moved worktree (THE t1548 REGRESSION) ==="
# Against the old hardcoded trio this case fails: nothing is removed and the
# procedure still reports a clean abort.
fresh_repo
git worktree add -q -b aitask/tA aiwork/tA "$PRIMARY"
git worktree move aiwork/tA "$OUTSIDE/moved"
run_helper remove tA --force
assert_contains "5: worktree reported removed" "WORKTREE_REMOVED $OUTSIDE/moved" "$OUT"
assert_contains "5: branch reported deleted" "BRANCH_DELETED aitask/tA" "$OUT"
assert_contains "5: verdict CLEAN" "CLEAN" "$OUT"
assert_eq "5: exits 0" "0" "$RC"
assert_eq "5: moved directory is gone on disk" "gone" "$([ -e "$OUTSIDE/moved" ] && echo present || echo gone)"
assert_eq "5: branch is gone" "" "$(git branch --list aitask/tA)"

echo "=== Case 6: remove --force after a manual mv (must NOT prune or delete) ==="
fresh_repo
git worktree add -q -b aitask/tA aiwork/tA "$PRIMARY"
ADMIN="$(git rev-parse --path-format=absolute --git-common-dir)/worktrees/tA"
mv aiwork/tA "$OUTSIDE/mv1"
run_helper remove tA --force
assert_contains "6: refuses with stale_record" "WORKTREE_KEPT stale_record" "$OUT"
assert_contains "6: branch delete skipped" "BRANCH_KEPT skipped aitask/tA" "$OUT"
assert_contains "6: verdict RESIDUE" "RESIDUE" "$OUT"
assert_eq "6: exits 1" "1" "$RC"
assert_eq "6: moved directory survives" "present" "$([ -d "$OUTSIDE/mv1" ] && echo present || echo gone)"
assert_eq "6: branch survives" "1" "$(git branch --list aitask/tA | wc -l | tr -d ' ')"
assert_eq "6: admin metadata intact (not pruned)" "present" "$([ -d "$ADMIN" ] && echo present || echo gone)"

echo "=== Case 7: an UNRELATED stale worktree survives (no repo-global prune) ==="
fresh_repo
git worktree add -q -b aitask/tA aiwork/tA "$PRIMARY"
git worktree add -q -b other/tZ aiwork/tZ "$PRIMARY"
mv aiwork/tZ "$OUTSIDE/unrelated"
OTHER_ADMIN="$(git rev-parse --path-format=absolute --git-common-dir)/worktrees/tZ"
run_helper remove tA --force
assert_contains "7: our own worktree was removed" "WORKTREE_REMOVED" "$OUT"
assert_eq "7: unrelated admin metadata survives" "present" "$([ -d "$OTHER_ADMIN" ] && echo present || echo gone)"
assert_contains "7: unrelated stale record still listed" "aiwork/tZ" "$(git worktree list --porcelain)"
assert_eq "7: unrelated branch survives" "1" "$(git branch --list other/tZ | wc -l | tr -d ' ')"

echo "=== Case 8: remove --force on a LOCKED worktree ==="
fresh_repo
git worktree add -q -b aitask/tA aiwork/tA "$PRIMARY"
git worktree lock aiwork/tA --reason "user lock"
run_helper remove tA --force
assert_contains "8: refuses with locked" "WORKTREE_KEPT locked" "$OUT"
assert_contains "8: verdict RESIDUE" "RESIDUE" "$OUT"
assert_eq "8: exits 1" "1" "$RC"
assert_eq "8: directory survives" "present" "$([ -d aiwork/tA ] && echo present || echo gone)"
assert_eq "8: branch survives" "1" "$(git branch --list aitask/tA | wc -l | tr -d ' ')"
assert_contains "8: lock survives" "locked" "$(git worktree list --porcelain)"
git worktree unlock aiwork/tA

echo "=== Case 9: worktree path containing a TAB ==="
fresh_repo
TABPATH="$(printf '%s/tab\there' "$OUTSIDE")"
git worktree add -q -b aitask/tA "$TABPATH" "$PRIMARY"
run_helper resolve tA
assert_contains "9: resolve reports UNSAFE" "UNSAFE " "$OUT"
assert_not_contains "9: the raw tab never reaches stdout" "$(printf '\t')" "$OUT"
run_helper remove tA --force
assert_contains "9: remove refuses with unsafe_path" "WORKTREE_KEPT unsafe_path" "$OUT"
assert_eq "9: exits 1" "1" "$RC"
assert_eq "9: directory untouched" "present" "$([ -d "$TABPATH" ] && echo present || echo gone)"
assert_eq "9: branch untouched" "1" "$(git branch --list aitask/tA | wc -l | tr -d ' ')"

echo "=== Case 10: remove when nothing exists (pre-fork abort stays quiet) ==="
# Five abort call sites are reached BEFORE any fork; this no-op must stay silent.
fresh_repo
run_helper remove tA --force
assert_eq "10: three exact lines" "WORKTREE_NONE
BRANCH_NONE
CLEAN" "$OUT"
assert_eq "10: exits 0" "0" "$RC"
assert_eq "10: stderr is empty" "" "$ERR"

echo "=== Case 11: remove --force with an unmerged branch -> PRESERVED ==="
fresh_repo
git worktree add -q -b aitask/tA aiwork/tA "$PRIMARY"
git -C aiwork/tA commit -q --allow-empty -m "work"
run_helper remove tA --force
assert_contains "11: worktree removed" "WORKTREE_REMOVED" "$OUT"
assert_contains "11: branch kept, reason names the compared ref" "BRANCH_KEPT unmerged_into:$PRIMARY aitask/tA" "$OUT"
assert_contains "11: verdict PRESERVED" "PRESERVED" "$OUT"
assert_eq "11: exits 0 without --strict" "0" "$RC"
assert_eq "11: the commits are still reachable" "1" "$(git branch --list aitask/tA | wc -l | tr -d ' ')"

echo "=== Case 11b: a tag named like the checked-out branch (t2132) ==="
# `symbolic-ref --short` answers `heads/<b>` when a tag shares the branch's name.
fresh_repo
git worktree add -q -b aitask/tA aiwork/tA "$PRIMARY"
git -C aiwork/tA commit -q --allow-empty -m "work"
git tag "$PRIMARY"
assert_eq "11b: fixture: --short is ambiguous here" "heads/$PRIMARY" "$(git symbolic-ref --short HEAD)"
run_helper remove tA --force
assert_contains "11b: the reason names the branch, not heads/<b>" \
    "BRANCH_KEPT unmerged_into:$PRIMARY aitask/tA" "$OUT"

echo "=== Case 12: remove WITHOUT --force on a dirty worktree ==="
fresh_repo
git worktree add -q -b aitask/tA aiwork/tA "$PRIMARY"
echo "uncommitted" > aiwork/tA/dirty.txt
run_helper remove tA
assert_contains "12: refuses with dirty" "WORKTREE_KEPT dirty" "$OUT"
assert_contains "12: verdict RESIDUE" "RESIDUE" "$OUT"
assert_eq "12: exits 1" "1" "$RC"
assert_eq "12: the uncommitted file survives" "uncommitted" "$(cat aiwork/tA/dirty.txt)"

echo "=== Case 13: aitask/<n> checked out at the MAIN root ==="
fresh_repo
git checkout -q -b aitask/tA
run_helper resolve tA
assert_contains "13: resolve reports MAIN" "MAIN " "$OUT"
run_helper remove tA --force
assert_contains "13: refuses with main_worktree" "WORKTREE_KEPT main_worktree" "$OUT"
assert_eq "13: exits 1" "1" "$RC"
assert_eq "13: the repository is intact" "present" "$([ -d "$REPO/.git" ] && echo present || echo gone)"
assert_eq "13: git still works" "aitask/tA" "$(git symbolic-ref --short HEAD)"

echo "=== Case 14: remove --force with cwd INSIDE the worktree ==="
fresh_repo
git worktree add -q -b aitask/tA aiwork/tA "$PRIMARY"
cd aiwork/tA || exit 1
run_helper remove tA --force
cd "$REPO" || exit 1
assert_contains "14: worktree removed from inside itself" "WORKTREE_REMOVED" "$OUT"
assert_contains "14: verdict CLEAN" "CLEAN" "$OUT"
assert_eq "14: exits 0" "0" "$RC"
assert_eq "14: directory gone" "gone" "$([ -e "$REPO/aiwork/tA" ] && echo present || echo gone)"

echo "=== Case 15: leftover aiwork/<n> directory with NO record ==="
# The superset property: the old 'rm -rf aiwork/<task_name>' caught this, so the
# record-aware replacement must too.
fresh_repo
mkdir -p aiwork/tA
echo leftover > aiwork/tA/stale.txt
run_helper remove tA --force
assert_contains "15: leftover reported removed" "WORKTREE_REMOVED" "$OUT"
assert_contains "15: verdict CLEAN" "CLEAN" "$OUT"
assert_eq "15: leftover directory gone" "gone" "$([ -e "$REPO/aiwork/tA" ] && echo present || echo gone)"

echo "=== Case 16: Step 9 shape (--strict, no --force) with an unmerged branch ==="
# Step 9 calls the helper bare; a surviving branch must block archival.
fresh_repo
git worktree add -q -b aitask/tA aiwork/tA "$PRIMARY"
git -C aiwork/tA commit -q --allow-empty -m "work"
run_helper remove tA --strict
assert_contains "16: verdict PRESERVED on stdout" "PRESERVED" "$OUT"
assert_contains "16: the surviving branch is named" "BRANCH_KEPT unmerged_into:$PRIMARY aitask/tA" "$OUT"
assert_eq "16: --strict exits non-zero on PRESERVED" "1" "$RC"

echo "=== Case 17: hostile 'gitdir:' pointer in an unregistered directory ==="
# The unregistered fallback must never follow a pointer stored inside the
# directory it is about to delete.
fresh_repo
mkdir -p aiwork/tA
printf 'gitdir: %s/.git\n' "$REPO" > aiwork/tA/.git
run_helper remove tA --force
assert_eq "17: the leftover directory is gone" "gone" "$([ -e "$REPO/aiwork/tA" ] && echo present || echo gone)"
assert_eq "17: the repository .git SURVIVES" "present" "$([ -d "$REPO/.git" ] && echo present || echo gone)"
assert_eq "17: git still works" "$PRIMARY" "$(git symbolic-ref --short HEAD)"

echo "=== Case 18: admin cleanup touches only the target's own entry ==="
# The forced rm -rf fallback is defensive: `git worktree remove --force` on a
# registered, unlocked, present worktree does not fail in practice, so only the
# success path is deterministically reachable here. What is asserted is the
# property that matters either way - no OTHER worktree's metadata is disturbed.
fresh_repo
git worktree add -q -b aitask/tA aiwork/tA "$PRIMARY"
git worktree add -q -b other/tZ aiwork/tZ "$PRIMARY"
COMMON="$(git rev-parse --path-format=absolute --git-common-dir)"
run_helper remove tA --force
assert_eq "18: the target's admin entry is gone" "gone" "$([ -d "$COMMON/worktrees/tA" ] && echo present || echo gone)"
assert_eq "18: the unrelated admin entry survives" "present" "$([ -d "$COMMON/worktrees/tZ" ] && echo present || echo gone)"
assert_eq "18: the unrelated worktree still works" "other/tZ" "$(git -C aiwork/tZ symbolic-ref --short HEAD)"

echo "=== Case 19: newline path whose PREFIX directory exists ==="
# A line-based porcelain parser captures the prefix here; if that prefix exists
# it is unrelated data the helper would otherwise delete.
fresh_repo
mkdir -p "$OUTSIDE/nl/foo"
echo "unrelated data" > "$OUTSIDE/nl/foo/keepme.txt"
NLPATH="$(printf '%s/nl/foo\nbar' "$OUTSIDE")"
git worktree add -q -b aitask/tA "$NLPATH" "$PRIMARY"
run_helper resolve tA
assert_contains "19: resolve reports UNSAFE" "UNSAFE " "$OUT"
assert_not_contains "19: never resolves to the bare prefix" "USABLE" "$OUT"
assert_eq_trim "19: single line of output (no split record)" "1" "$(printf '%s\n' "$OUT" | wc -l)"
run_helper remove tA --force
assert_contains "19: remove refuses with unsafe_path" "WORKTREE_KEPT unsafe_path" "$OUT"
assert_eq "19: exits 1" "1" "$RC"
assert_eq "19: the unrelated PREFIX directory survives" "unrelated data" "$(cat "$OUTSIDE/nl/foo/keepme.txt")"

echo "=== Case 20: a producer error is its own state, never a negative result ==="
fresh_repo
NOREPO="$(mktemp -d "${TMPDIR:-/tmp}/t1548norepo.XXXXXX")"
ROOTS+=("$NOREPO")
cd "$NOREPO" || exit 1
run_helper resolve tA
assert_eq "20: resolve outside a repo exits non-zero" "3" "$RC"
assert_eq "20: resolve prints no state" "" "$OUT"
assert_contains "20: resolve explains itself on stderr" "not inside a git repository" "$ERR"
run_helper remove tA --force
assert_eq "20: remove outside a repo exits non-zero" "3" "$RC"
assert_not_contains "20: remove never claims CLEAN" "CLEAN" "$OUT"
assert_not_contains "20: remove never claims NONE" "NONE" "$OUT"
cd "$PROJECT_DIR" || exit 1

echo "=== Case 21: a failed run produces NO stdout (the callers' fail-closed premise) ==="
# Both call sites parse stdout. `read -r state path <<<"$(helper resolve X)"`
# succeeds with an empty state when the helper never ran, so the prose guards in
# SKILL.md / task-abort.md key on the exit status instead. That is only sound if
# a failed run is guaranteed to print nothing a caller could mistake for a
# result - which is what this case pins.
fresh_repo
run_helper resolve            # missing <task_name>
assert_eq "21: missing argument exits 2" "2" "$RC"
assert_eq "21: missing argument prints no stdout" "" "$OUT"
run_helper frobnicate tA
assert_eq "21: unknown subcommand exits 2" "2" "$RC"
assert_eq "21: unknown subcommand prints no stdout" "" "$OUT"
run_helper resolve tA --force
assert_eq "21: --force on resolve exits 2" "2" "$RC"
assert_eq "21: --force on resolve prints no stdout" "" "$OUT"
run_helper remove tA --bogus
assert_eq "21: unknown option exits 2" "2" "$RC"
assert_eq "21: unknown option prints no stdout" "" "$OUT"
assert_contains "21: usage goes to stderr" "Usage:" "$ERR"

echo "=== Case 22: teardown of a LINKED worktree never reaches the primary's data (t1616) ==="
#
# t1616 gives a task worktree the primary's data layout, including a
# .aitask-data symlink INTO the primary's data-branch worktree. That is new
# topology on a destructive path: if either removal route descended the symlink
# instead of unlinking it, removing a task worktree would destroy the shared
# data branch and every task and plan file in it.
#
# Both routes are exercised — `git worktree remove --force` and this helper's
# forced `rm -rf "$target"` fallback — and the assertion is on the fixture's
# CONTENT, not the directory's existence: a descend-and-delete leaves the
# directory and empties it.
#
# Positive control: the fixture is asserted readable BEFORE each teardown, so a
# pass caused by "nothing was ever there" is impossible.

# lw_fixture <primary_root> -> a branch-mode data worktree with a fixture file.
lw_fixture() {
    local root="$1"
    git -C "$root" checkout -q --orphan aitask-data
    git -C "$root" rm -q -rf . >/dev/null 2>&1 || true
    mkdir -p "$root/aitasks/metadata"
    echo 'FIXTURE-CONTENT' > "$root/aitasks/metadata/fx.json"
    git -C "$root" add -A >/dev/null 2>&1
    git -C "$root" commit -qm data >/dev/null 2>&1
    git -C "$root" checkout -q "$PRIMARY"
    git -C "$root" worktree add -q "$root/.aitask-data" aitask-data
    ln -s .aitask-data/aitasks "$root/aitasks"
    ln -s .aitask-data/aiplans "$root/aiplans"
}

# assert_primary_data_intact <label>
assert_primary_data_intact() {
    local label="$1"
    assert_eq "22: $label — primary data worktree still present" "present" \
        "$([[ -d "$REPO/.aitask-data/aitasks" ]] && echo present || echo gone)"
    assert_eq "22: $label — fixture CONTENT survives" "FIXTURE-CONTENT" \
        "$(cat "$REPO/.aitask-data/aitasks/metadata/fx.json" 2>/dev/null)"
}

for route in git-worktree-remove helper-force-rm; do
    fresh_repo
    lw_fixture "$REPO"
    git worktree add -q -b aitask/tA aiwork/tA "$PRIMARY"
    "$PROJECT_DIR/.aitask-scripts/aitask_init_data.sh" --link-worktree aiwork/tA >/dev/null 2>&1

    # Positive control: the link really reaches the fixture before we tear down.
    # Without this, a pass caused by "nothing was ever linked" is indistinguishable
    # from a pass caused by a correct teardown.
    assert_eq "22: $route — fixture reachable THROUGH the worktree before teardown" \
        "FIXTURE-CONTENT" "$(cat aiwork/tA/aitasks/metadata/fx.json 2>/dev/null)"
    assert_eq "22: $route — .aitask-data really is a symlink before teardown" "link" \
        "$([[ -L aiwork/tA/.aitask-data ]] && echo link || echo notlink)"

    case "$route" in
        git-worktree-remove)
            git worktree remove aiwork/tA --force >/dev/null 2>&1 || true
            ;;
        helper-force-rm)
            # Reach the helper's forced `rm -rf "$target"` fallback — the branch
            # that would actually descend. `git worktree remove --force` succeeds
            # on a healthy record and short-circuits before it, so unregister the
            # worktree first: the directory then survives as an unregistered
            # leftover at the conventional path (Case 15's shape), which is the
            # one candidate the helper deletes itself.
            rm -rf "$REPO/.git/worktrees/tA"
            rm -f aiwork/tA/.git
            run_helper resolve tA
            assert_eq "22: $route — precondition: unregistered leftover" "NONE" "$OUT"
            run_helper remove tA --force
            assert_contains "22: $route — helper reports it removed the leftover" \
                "WORKTREE_REMOVED" "$OUT"
            ;;
    esac

    assert_eq "22: $route — worktree directory is gone" "gone" \
        "$([[ -d aiwork/tA ]] && echo present || echo gone)"
    assert_primary_data_intact "$route"
done

echo "=== Case 23: a linked worktree is clean, so a plain remove succeeds (t1711) ==="
# Case 22 tears down with --force and its fixture has no .gitignore, so it never
# saw the defect: with the directory-only `.aitask-data/` pattern, the linked
# worktree's .aitask-data SYMLINK is untracked, `git worktree remove` refuses,
# and cleanup reports WORKTREE_KEPT dirty -> CLEANED_PARTIAL, blocking archival.
# 23a runs the repo's real .gitignore through the seam; 23b is the pre-fix block,
# proving the case can tell the two apart.
for variant in fixed prefix; do
    fresh_repo
    lw_fixture "$REPO"
    if [[ "$variant" == fixed ]]; then
        cp "$PROJECT_DIR/.gitignore" .gitignore
    else
        printf '.aitask-data/\naitasks\naiplans\naiwork/\n' > .gitignore
    fi
    git add .gitignore
    git commit -qm "gitignore ($variant)"
    git worktree add -q -b aitask/tA aiwork/tA "$PRIMARY"
    "$PROJECT_DIR/.aitask-scripts/aitask_init_data.sh" --link-worktree aiwork/tA >/dev/null 2>&1

    # Positive control: the worktree really has the symlink shape under test.
    assert_eq "23 $variant: .aitask-data is a symlink in the worktree" "link" \
        "$([[ -L aiwork/tA/.aitask-data ]] && echo link || echo notlink)"

    wt_status="$(git -C aiwork/tA status --porcelain)"
    run_helper remove tA     # no --force: exactly what task cleanup runs
    if [[ "$variant" == fixed ]]; then
        assert_eq "23 fixed: linked worktree status is clean" "" "$wt_status"
        assert_contains "23 fixed: plain remove succeeds" "WORKTREE_REMOVED" "$OUT"
        assert_eq "23 fixed: worktree directory is gone" "gone" \
            "$([[ -d aiwork/tA ]] && echo present || echo gone)"
    else
        assert_contains "23 prefix: '.aitask-data/' leaves the symlink untracked" \
            "?? .aitask-data" "$wt_status"
        assert_contains "23 prefix: remove refuses with dirty" "WORKTREE_KEPT dirty" "$OUT"
    fi
done

echo "=== Case 24: --merged-into deletes against another worktree's branch ==="
# mi_repo - $PRIMARY in the main checkout; `integ` in aiwork/integ has tA's commit.
mi_repo() {
    fresh_repo
    git worktree add -q -b integ aiwork/integ "$PRIMARY"
    git worktree add -q -b aitask/tA aiwork/tA integ
    git -C aiwork/tA commit -q --allow-empty -m work
    [[ "${1:-}" == unmerged ]] || git -C aiwork/integ merge -q --ff-only aitask/tA
}
has_tA() { git show-ref --verify --quiet refs/heads/aitask/tA && echo yes || echo no; }
mi_repo; run_helper remove tA --strict
assert_contains "24 control: without the option the main checkout decides" "BRANCH_KEPT unmerged_into:$PRIMARY" "$OUT"
mi_repo; run_helper remove tA --strict --merged-into integ
assert_eq "24: merged -> clean" "WORKTREE_REMOVED $REPO/aiwork/tA
BRANCH_DELETED aitask/tA
CLEAN" "$OUT"
assert_eq "24: exit 0" "0" "$RC"; assert_eq "24: branch gone" "no" "$(has_tA)"
mi_repo unmerged; run_helper remove tA --strict --merged-into integ
assert_contains "24: unmerged is kept" "BRANCH_KEPT unmerged_into:integ aitask/tA
PRESERVED" "$OUT"
assert_eq "24: ...exit 1, branch there" "1:yes" "$RC:$(has_tA)"
mi_repo; git worktree remove aiwork/integ; run_helper remove tA --strict --merged-into integ
assert_contains "24: target checked out nowhere" "BRANCH_KEPT target_not_checked_out:integ aitask/tA" "$OUT"
assert_eq "24: ...exit 1, branch there" "1:yes" "$RC:$(has_tA)"
mi_repo; git branch up "$PRIMARY"; git branch -q --set-upstream-to=up aitask/tA
run_helper remove tA --strict --merged-into integ
assert_contains "24: an upstream without the commits: git's refusal stands" "BRANCH_KEPT unknown aitask/tA" "$OUT"
assert_eq "24: ...branch there" "yes" "$(has_tA)"
mi_repo unmerged; git branch up aitask/tA; git branch -q --set-upstream-to=up aitask/tA
run_helper remove tA --strict --merged-into integ
assert_contains "24: merged only into its upstream is not merged into the target" "BRANCH_KEPT unmerged_into:integ" "$OUT"
mi_repo; git merge -q --ff-only aitask/tA; run_helper remove tA --strict --merged-into "$PRIMARY"
assert_contains "24: the main checkout can be the target" "BRANCH_DELETED aitask/tA" "$OUT"
for bad in 'a b' '-x' '' aitask-data; do
    mi_repo; run_helper remove tA --merged-into "$bad"
    assert_eq "24: '$bad' is a usage error that changes nothing" "2::yes" "$RC:$OUT:$(has_tA)"
done
run_helper resolve tA --merged-into integ
assert_eq "24: not valid for resolve" "2:" "$RC:$OUT"
cd "$PROJECT_DIR" || exit 1

echo
echo "=== Results ==="
echo "Total:  $TOTAL"
echo "Pass:   $PASS"
echo "Fail:   $FAIL"

if [[ $FAIL -eq 0 ]]; then
    echo "PASS"
    exit 0
else
    echo "FAIL"
    exit 1
fi
