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

echo "=== Case 25: a checkout at aiwork/<n> that is not the task's is never removed ==="
# Without --branch, `remove` also cleans up a leftover aiwork/<n> directory. It
# must not take somebody else's checkout for one. Labels: [data] = the checkout
# survives; [report] = the reason, the verdict and the exit status. The two are
# separate because a plain remove already spared some of these directories and
# only named the wrong reason.

# assert_kept <label> <reason> - the three exact lines for a kept fallback of a
# task that has no branch, and exit 1.
assert_kept() {
    assert_eq "25 $1 [report]: kept, nothing claimed removed" "WORKTREE_KEPT $2 $REPO/aiwork/tA
BRANCH_NONE
RESIDUE" "$OUT"
    assert_eq "25 $1 [report]: exits 1" "1" "$RC"
}
# head_of <dir> - the branch checked out there, `detached`, or `none`.
head_of() {
    [[ -e "$1/.git" ]] || { echo none; return 0; }
    git -C "$1" symbolic-ref --short -q HEAD || echo detached
}
text_of() { cat "$1" 2>/dev/null || echo gone; }
subject_of() { [[ -e "$1/.git" ]] && git -C "$1" log -1 --format=%s 2>/dev/null || echo gone; }
# feat_repo [<path>] - a repository with a worktree on feat/x at <path>, relative
# to the new repository.
feat_repo() {
    fresh_repo
    printf '*.ign\naiwork\n' > .gitignore
    git add .gitignore; git commit -qm ignore
    git worktree add -q -b feat/x "${1:-aiwork/tA}" "$PRIMARY"
}

# -- in git's listing --
for force in "" --force; do
    feat_repo; echo keep > aiwork/tA/data.ign
    run_helper remove tA $force
    assert_kept "clean ${force:-plain}" other_worktree
    assert_eq "25 clean ${force:-plain} [data]: its ignored file survives" "keep" "$(text_of aiwork/tA/data.ign)"
    assert_eq "25 clean ${force:-plain} [data]: still on its own branch" "feat/x" "$(head_of aiwork/tA)"
done

feat_repo; echo edit > aiwork/tA/edit.txt
run_helper remove tA --force
assert_kept "edits --force" other_worktree
assert_eq "25 edits --force [data]: the uncommitted edit survives" "edit" "$(text_of aiwork/tA/edit.txt)"

feat_repo; git worktree lock aiwork/tA
run_helper remove tA --force
assert_kept "locked --force" other_worktree
assert_eq "25 locked --force [data]: the checkout survives" "feat/x" "$(head_of aiwork/tA)"
assert_contains "25 locked --force [data]: the lock survives" "locked" "$(git worktree list --porcelain)"
git worktree unlock aiwork/tA

fresh_repo
git worktree add -q --detach aiwork/tA "$PRIMARY"
git -C aiwork/tA commit -q --allow-empty -m "only here"
run_helper remove tA
assert_kept "detached plain" other_worktree
assert_eq "25 detached plain [data]: its own commit is still checked out" "only here" "$(subject_of aiwork/tA)"

# -- not in git's listing --
for force in --force ""; do
    feat_repo ../elsewhere; echo edit > "$OUTSIDE/elsewhere/edit.txt"
    mkdir -p aiwork; mv "$OUTSIDE/elsewhere" aiwork/tA
    assert_not_contains "25 moved ${force:-plain}: fixture: not listed at aiwork/tA" \
        "aiwork/tA" "$(git worktree list --porcelain)"
    run_helper remove tA $force
    assert_kept "moved ${force:-plain}" unregistered_checkout
    assert_eq "25 moved ${force:-plain} [data]: the uncommitted edit survives" "edit" "$(text_of aiwork/tA/edit.txt)"
    # The documented remedy: link it again, and then it can be moved away.
    git worktree repair aiwork/tA >/dev/null 2>&1 || true
    git worktree move aiwork/tA "$OUTSIDE/back" 2>/dev/null || true
    assert_eq "25 moved ${force:-plain} [data]: repair, then move, keeps the edit" "edit" "$(text_of "$OUTSIDE/back/edit.txt")"
done

fresh_repo; mine="$REPO"
fresh_repo; git worktree add -q -b other/work "$mine/aiwork/tA" "$PRIMARY"
echo edit > "$mine/aiwork/tA/edit.txt"
cd "$mine" || exit 1; REPO="$mine"
run_helper remove tA --force
assert_kept "second repository --force" unregistered_checkout
assert_eq "25 second repository --force [data]: the edit survives" "edit" "$(text_of aiwork/tA/edit.txt)"

fresh_repo; git clone -q "$REPO" aiwork/tA
git -C aiwork/tA -c user.email=t@t -c user.name=t commit -q --allow-empty -m "only here"
run_helper remove tA --force
assert_kept "clone --force" unregistered_checkout
assert_eq "25 clone --force [data]: its own commit survives" "only here" "$(subject_of aiwork/tA)"

# -- registered after the listing was read --
# A `git` wrapper registers feat/late there right after the listing.
REAL_GIT="$(command -v git)"
for force in --force ""; do
    fresh_repo; mkdir -p "$OUTSIDE/bin"
    cat > "$OUTSIDE/bin/git" <<SHIM
#!/usr/bin/env bash
"$REAL_GIT" "\$@"; rc=\$?
if [[ "\${1:-} \${2:-}" == "worktree list" && ! -e aiwork/tA ]]; then
    "$REAL_GIT" worktree add -q -b feat/late aiwork/tA && echo ran > "$OUTSIDE/late"
fi
exit \$rc
SHIM
    chmod +x "$OUTSIDE/bin/git"
    saved_path="$PATH"; PATH="$OUTSIDE/bin:$PATH"
    run_helper remove tA $force
    PATH="$saved_path"
    assert_eq "25 late ${force:-plain}: fixture: registered during the run" "ran" "$(text_of "$OUTSIDE/late")"
    assert_kept "late ${force:-plain}" unregistered_checkout
    assert_eq "25 late ${force:-plain} [data]: the new worktree survives" "feat/late" "$(head_of aiwork/tA)"
done

# -- the path is only a symlink --
feat_repo ../elsewhere; echo edit > "$OUTSIDE/elsewhere/edit.txt"
mkdir -p aiwork; ln -s "$OUTSIDE/elsewhere" aiwork/tA
run_helper remove tA --force
assert_kept "symlink --force" symlink_to_checkout
assert_eq "25 symlink --force [data]: the destination survives" "edit" "$(text_of "$OUTSIDE/elsewhere/edit.txt")"
# The documented remedy: remove the link only, then retry.
rm aiwork/tA 2>/dev/null || true
run_helper remove tA --force
assert_eq "25 symlink --force: a retry without the link is clean" "WORKTREE_NONE
BRANCH_NONE
CLEAN" "$OUT"
assert_eq "25 symlink --force [data]: the destination survives the remedy" "edit" "$(text_of "$OUTSIDE/elsewhere/edit.txt")"

# -- a real directory inside a protected place --
fresh_repo; mkdir .aitask-crews; ln -s .aitask-crews aiwork
git worktree add -q -b crew-tA .aitask-crews/tA "$PRIMARY"
run_helper remove tA --force
assert_kept "protected --force" unsafe_path
assert_eq "25 protected --force [data]: the crew workspace survives" "crew-tA" "$(head_of .aitask-crews/tA)"

# -- next to the task's own worktree --
has_task_branch() { git show-ref --verify --quiet refs/heads/aitask/tA && echo yes || echo no; }
feat_repo; git worktree add -q -b aitask/tA "$OUTSIDE/own" "$PRIMARY"
run_helper remove tA
assert_eq "25 own elsewhere [report]: the other worktree is reported" "WORKTREE_KEPT other_worktree $REPO/aiwork/tA
BRANCH_KEPT skipped aitask/tA
RESIDUE" "$OUT"
assert_eq "25 own elsewhere [data]: the other worktree survives" "feat/x" "$(head_of aiwork/tA)"
assert_eq "25 own elsewhere [data]: the task branch stays while the result is not clean" "yes" "$(has_task_branch)"
assert_eq "25 own elsewhere: the task's own worktree is removed" "none" "$(head_of "$OUTSIDE/own")"
git worktree move aiwork/tA "$OUTSIDE/away" 2>/dev/null || true
run_helper remove tA
assert_eq "25 own elsewhere [report]: clean once the other one is moved away" "WORKTREE_NONE
BRANCH_DELETED aitask/tA
CLEAN" "$OUT"

feat_repo; git worktree add -q -b aitask/tA "$OUTSIDE/own" "$PRIMARY"; echo mine > "$OUTSIDE/own/mine.txt"
run_helper remove tA
assert_eq "25 own dirty [report]: the user's own work is what is reported" "WORKTREE_KEPT dirty $OUTSIDE/own
BRANCH_KEPT skipped aitask/tA
RESIDUE" "$OUT"
assert_eq "25 own dirty [data]: the other worktree survives" "feat/x" "$(head_of aiwork/tA)"

# -- what the fallback is for is still removed --
for kind in directory symlink; do
    fresh_repo
    git worktree add -q -b aitask/tA "$OUTSIDE/own" "$PRIMARY"
    mkdir -p aiwork
    if [[ "$kind" == symlink ]]; then
        ln -s "$OUTSIDE/own" aiwork/tA
    else
        mkdir aiwork/tA; echo leftover > aiwork/tA/stale.txt
    fi
    run_helper remove tA --force
    assert_eq "25 leftover $kind: removed with the task's own worktree" "WORKTREE_REMOVED $OUTSIDE/own
BRANCH_DELETED aitask/tA
CLEAN" "$OUT"
    assert_eq "25 leftover $kind: nothing is left at aiwork/tA" "gone" \
        "$([[ -e aiwork/tA || -L aiwork/tA ]] && echo present || echo gone)"
done

# -- inside the task's own worktree --
# Removing the task's worktree would take a checkout inside it along. `tA/` is
# ignored there, so a plain remove sees a clean worktree too.
# clone_at <dir> - an independent clone with a commit of its own.
clone_at() {
    git clone -q "$REPO" "$1"
    git -C "$1" -c user.email=t@t -c user.name=t commit -q --allow-empty -m "only here"
}
for args in "--force" "" "--branch aitask/tA --force"; do
    fresh_repo; echo 'tA/' > .gitignore; git add .gitignore; git commit -qm ignore
    git worktree add -q -b aitask/tA aiwork "$PRIMARY"; clone_at aiwork/tA
    # shellcheck disable=SC2086  # several options in one word
    run_helper remove tA $args
    assert_eq "25 enclosed ${args:-plain} [report]: names the inner checkout" "WORKTREE_KEPT unregistered_checkout $REPO/aiwork/tA
BRANCH_KEPT skipped aitask/tA
RESIDUE" "$OUT"
    assert_eq "25 enclosed ${args:-plain} [data]: the inner checkout survives" "only here" "$(subject_of aiwork/tA)"
    # The documented remedy: move it out, then the task's worktree can go.
    mv aiwork/tA "$OUTSIDE/away" 2>/dev/null || true
    # shellcheck disable=SC2086
    run_helper remove tA $args
    assert_eq "25 enclosed ${args:-plain} [report]: clean once it is moved out" "WORKTREE_REMOVED $REPO/aiwork
BRANCH_DELETED aitask/tA
CLEAN" "$OUT"
    assert_eq "25 enclosed ${args:-plain} [data]: the moved checkout is still there" "only here" "$(subject_of "$OUTSIDE/away")"
done

# A registered one keeps the existing answer, which names the outer worktree.
fresh_repo; git worktree add -q -b aitask/tA aiwork "$PRIMARY"
git worktree add -q -b feat/x aiwork/tA "$PRIMARY"
run_helper remove tA --force
assert_eq "25 enclosed registered --force: still nested_worktree" "WORKTREE_KEPT nested_worktree $REPO/aiwork
BRANCH_KEPT skipped aitask/tA
RESIDUE" "$OUT"
assert_eq "25 enclosed registered --force: it survives" "feat/x" "$(head_of aiwork/tA)"

# The same through a symlink. Clearing only the link would not protect the
# checkout from the next run, so the checkout itself is what is named.
fresh_repo; git worktree add -q -b aitask/tA "$OUTSIDE/own" "$PRIMARY"
clone_at "$OUTSIDE/own/sub"; mkdir aiwork; ln -s "$OUTSIDE/own/sub" aiwork/tA
run_helper remove tA --force
assert_eq "25 enclosed symlink --force [report]: names the checkout, not the link" "WORKTREE_KEPT unregistered_checkout $OUTSIDE/own/sub
BRANCH_KEPT skipped aitask/tA
RESIDUE" "$OUT"
assert_eq "25 enclosed symlink --force [data]: the checkout survives" "only here" "$(subject_of "$OUTSIDE/own/sub")"

# A path with a control character is printed encoded, or the answer would not be
# three lines. A trailing newline is part of the name too.
for args in "--force" ""; do
    for name in $'su\nb' $'sub\n' $'sub\n\n' $'su\tb'; do
        encoded="${name//$'\n'/%0A}"; encoded="${encoded//$'\t'/%09}"
        fresh_repo; printf 'su*\n' > .gitignore; git add .gitignore; git commit -qm ignore
        git worktree add -q -b aitask/tA "$OUTSIDE/own" HEAD
        clone_at "$OUTSIDE/own/$name"; mkdir aiwork; ln -s "$OUTSIDE/own/$name" aiwork/tA
        # shellcheck disable=SC2086
        run_helper remove tA $args
        assert_eq "25 enclosed $encoded ${args:-plain} [report]: three lines, exact path encoded" \
            "WORKTREE_KEPT unsafe_path $OUTSIDE/own/$encoded
BRANCH_KEPT skipped aitask/tA
RESIDUE" "$OUT"
        assert_eq "25 enclosed $encoded ${args:-plain} [data]: the checkout survives" "only here" \
            "$(subject_of "$OUTSIDE/own/$name")"
    done
done

# The same when the control character is in the repository's own path.
fresh_repo; mv "$REPO" "$OUTSIDE/"$'re\npo'; cd "$OUTSIDE/"$'re\npo' || exit 1
mkdir aiwork; git clone -q . aiwork/tA
run_helper remove tA --force
assert_eq "25 newline in the repository path [report]: three lines, encoded" \
    "WORKTREE_KEPT unsafe_path $OUTSIDE/re%0Apo/aiwork/tA
BRANCH_NONE
RESIDUE" "$OUT"

# A symlink that only sits inside the task's worktree goes with it. What it
# points to is elsewhere, so nothing is lost.
fresh_repo; git worktree add -q -b aitask/tA aiwork "$PRIMARY"
clone_at "$OUTSIDE/away"; ln -s "$OUTSIDE/away" aiwork/tA
run_helper remove tA --force
assert_eq "25 enclosed link only --force: the task's worktree is removed" "WORKTREE_REMOVED $REPO/aiwork
BRANCH_DELETED aitask/tA
CLEAN" "$OUT"
assert_eq "25 enclosed link only --force [data]: the destination survives" "only here" "$(subject_of "$OUTSIDE/away")"

fresh_repo; git worktree add -q -b aitask/tA aiwork "$PRIMARY"
mkdir aiwork/tA; echo leftover > aiwork/tA/stale.txt
run_helper remove tA --force
assert_eq "25 enclosed leftover --force: an ordinary directory does not block it" "WORKTREE_REMOVED $REPO/aiwork
BRANCH_DELETED aitask/tA
CLEAN" "$OUT"

# -- the reason does not depend on --force or on what else is in there --
for force in --force ""; do
    # A symlink to a clone that contains a registered worktree.
    fresh_repo; clone_at "$OUTSIDE/away"; git worktree add -q -b feat/in "$OUTSIDE/away/inner" "$PRIMARY"
    mkdir aiwork; ln -s "$OUTSIDE/away" aiwork/tA
    run_helper remove tA $force
    assert_kept "symlink over nested ${force:-plain}" symlink_to_checkout
    assert_eq "25 symlink over nested ${force:-plain} [data]: both checkouts survive" "only here feat/in" \
        "$(subject_of "$OUTSIDE/away") $(head_of "$OUTSIDE/away/inner")"

    # A clone in the protected crew area, reached through `aiwork` or directly.
    fresh_repo; mkdir .aitask-crews; ln -s .aitask-crews aiwork; clone_at .aitask-crews/tA
    run_helper remove tA $force
    assert_kept "protected clone ${force:-plain}" unsafe_path
    assert_eq "25 protected clone ${force:-plain} [data]: it survives" "only here" "$(subject_of .aitask-crews/tA)"

    fresh_repo; mkdir .aitask-crews aiwork; clone_at .aitask-crews/other; ln -s ../.aitask-crews/other aiwork/tA
    run_helper remove tA $force
    assert_kept "symlink to a protected clone ${force:-plain}" symlink_to_checkout
    assert_eq "25 symlink to a protected clone ${force:-plain} [data]: it survives" "only here" "$(subject_of .aitask-crews/other)"
done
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
