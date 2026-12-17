#!/usr/bin/env bash
# test_lock_namespace_worktrees.sh - one ait_lock_dir namespace per repository
# (t2510_2).
#
# lib/stale_lock.sh derives the default lock base from the lib's own checkout
# root. Before t2510_2 a linked worktree carrying its own copy of the scripts
# resolved its OWN root, so a session in a task worktree took a different
# merge / child_<N> lock than the primary checkout. Every worktree of one
# repository must now resolve the main checkout's root, and a linked worktree
# whose topology cannot be established must FAIL lock resolution (unless
# AITASKS_LOCK_DIR is set) rather than silently fall back to a private base.
#
# Assertion classes (pre-fix control recorded in the t2510_2 plan):
#   [char]   characterization: identical before and after the change
#   [target] red on the pre-change lib, green after
#
# Run: bash tests/test_lock_namespace_worktrees.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
. "$PROJECT_DIR/tests/lib/asserts.sh"
. "$PROJECT_DIR/tests/lib/framework_copy.sh"
. "$PROJECT_DIR/tests/lib/git_config_isolation.sh"
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"

PASS=0
FAIL=0
TOTAL=0

sync_isolate_git_config
unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_INDEX_FILE
enter_scratch_cwd
run_tmpdir_init lock_ns
trap run_tmpdir_cleanup EXIT

REAL_GIT="$(command -v git)"
FX="$RUN_TMPDIR/fx"
mkdir -p "$FX"

# make_repo <dir> — a repository whose committed tree carries its own copy of
# .aitask-scripts/lib, so every linked worktree gets its own copy too.
make_repo() {
    local dir="$1"
    mkdir -p "$dir"
    git -C "$dir" init -q -b main
    git -C "$dir" config user.email t@example.invalid
    git -C "$dir" config user.name t
    copy_framework_tree "$PROJECT_DIR/.aitask-scripts/lib" "$dir/.aitask-scripts/lib" \
        || { echo "FAIL: copy_framework_tree"; exit 1; }
    git -C "$dir" add -A
    git -C "$dir" commit -qm init
}

# lockdir <checkout> <name> [VAR=value ...] — ait_lock_dir <name>, sourced
# from <checkout>'s own lib in a fresh bash. Prints stdout; stderr goes to
# $ERR_FILE; the exit status is the call's.
ERR_FILE="$RUN_TMPDIR/err"
lockdir() {
    local co="$1" name="$2"; shift 2
    env -u AITASKS_LOCK_DIR "$@" bash -c '
        source "$1/.aitask-scripts/lib/terminal_compat.sh"
        source "$1/.aitask-scripts/lib/stale_lock.sh"
        ait_lock_dir "$2"' _ "$co" "$name" 2>"$ERR_FILE"
}

# mergedir <checkout> [VAR=value ...] — merge_lock_dir from <checkout>'s lib.
mergedir() {
    local co="$1"; shift
    env -u AITASKS_LOCK_DIR "$@" bash -c '
        source "$1/.aitask-scripts/lib/terminal_compat.sh"
        source "$1/.aitask-scripts/lib/merge_lock.sh"
        merge_lock_dir' _ "$co" 2>"$ERR_FILE"
}

expected_base() {
    local root cks
    root="$(cd "$1" && pwd -P)"
    cks="$(printf '%s' "$root" | cksum | awk '{print $1}')"
    printf '%s/aitask-locks-%s-%s' "$TMPDIR" "$(id -u)" "$cks"
}

# --- fixture -----------------------------------------------------------------
MAIN="$FX/main"
make_repo "$MAIN"
git -C "$MAIN" worktree add -q "$FX/wt1" -b wt1
git -C "$MAIN" worktree add -q --detach "$FX/wt2"
OTHER="$FX/other"
make_repo "$OTHER"
NOREPO="$FX/norepo"
copy_framework_tree "$PROJECT_DIR/.aitask-scripts/lib" "$NOREPO/.aitask-scripts/lib"
SEP="$FX/sep"
git init -q -b main --separate-git-dir "$FX/sep.git" "$SEP"
copy_framework_tree "$PROJECT_DIR/.aitask-scripts/lib" "$SEP/.aitask-scripts/lib"

MAIN_BASE="$(expected_base "$MAIN")"

# --- characterization ----------------------------------------------------------
out="$(lockdir "$MAIN" foo)"; rc=$?
assert_eq "[char] primary ait_lock_dir rc" "0" "$rc"
assert_eq "[char] primary ait_lock_dir = cksum of its own root" "$MAIN_BASE/foo" "$out"

out="$(mergedir "$MAIN")"
assert_eq "[char] primary merge_lock_dir" "$MAIN_BASE/merge" "$out"

out="$(lockdir "$NOREPO" foo)"; rc=$?
assert_eq "[char] non-repository copy rc" "0" "$rc"
assert_eq "[char] non-repository copy keeps its own root" "$(expected_base "$NOREPO")/foo" "$out"

out="$(lockdir "$OTHER" foo)"
assert_eq "[char] unrelated repository resolves its own root" "$(expected_base "$OTHER")/foo" "$out"
if [[ "$out" != "$MAIN_BASE/foo" ]]; then assert_record_pass
else assert_record_fail; echo "FAIL: [char] unrelated repository must not share main's base"; fi

if [[ -f "$SEP/.git" ]]; then
    out="$(lockdir "$SEP" foo)"; rc=$?
    assert_eq "[char] --separate-git-dir checkout rc" "0" "$rc"
    assert_eq "[char] --separate-git-dir checkout keeps its own root" "$(expected_base "$SEP")/foo" "$out"
else
    assert_record_fail; echo "FAIL: fixture: $SEP/.git is not a file"
fi

for co in "$MAIN" "$FX/wt1"; do
    out="$(lockdir "$co" foo AITASKS_LOCK_DIR="$FX/override")"
    assert_eq "[char] AITASKS_LOCK_DIR wins ($(basename "$co"))" "$FX/override/foo" "$out"
done

# --- target: every worktree shares the main checkout's base ---------------------
for co in "$FX/wt1" "$FX/wt2"; do
    n="$(basename "$co")"
    out="$(lockdir "$co" foo)"; rc=$?
    assert_eq "[target] $n ait_lock_dir rc" "0" "$rc"
    assert_eq "[target] $n ait_lock_dir = main's" "$MAIN_BASE/foo" "$out"
    out="$(mergedir "$co")"
    assert_eq "[target] $n merge_lock_dir = main's" "$MAIN_BASE/merge" "$out"
    out="$(lockdir "$co" child_5)"
    assert_eq "[target] $n child_5 = main's" "$MAIN_BASE/child_5" "$out"
    out="$(lockdir "$co" foo GIT_DIR="$OTHER/.git")"
    assert_eq "[target] $n ignores an ambient GIT_DIR" "$MAIN_BASE/foo" "$out"
done

# --- target: a nested --separate-git-dir gitdir never selects the outer repo -----
# Repository X keeps its gitdir inside repository OTHER's working tree. The
# gitdir has no core.worktree, so dirname(gitdir) == OTHER's root, which is a
# valid toplevel of a DIFFERENT repository. A linked checkout of X must not take
# OTHER's locks; X's main root cannot be proven, so resolution fails closed.
NX="$FX/nestx"
git init -q -b main --separate-git-dir "$OTHER/nestx.git" "$NX"
copy_framework_tree "$PROJECT_DIR/.aitask-scripts/lib" "$NX/.aitask-scripts/lib"
git -C "$NX" add -A
git -C "$NX" -c user.email=t@example.invalid -c user.name=t commit -qm x
git -C "$NX" worktree add -q --detach "$FX/nestx_linked"
out="$(lockdir "$NX" foo)"
assert_eq "[char] separate-git-dir main checkout keeps its own root" "$(expected_base "$NX")/foo" "$out"
out="$(lockdir "$FX/nestx_linked" foo)"; rc=$?
err="$(cat "$ERR_FILE")"
if [[ "$rc" -ne 0 ]]; then assert_record_pass
else assert_record_fail; echo "FAIL: [target] nested gitdir linked checkout: ait_lock_dir must fail (out='$out')"; fi
assert_eq "[target] nested gitdir linked checkout: stdout empty" "" "$out"
assert_contains "[target] nested gitdir linked checkout: warning names the override" "AITASKS_LOCK_DIR" "$err"
out="$(lockdir "$FX/nestx_linked" foo AITASKS_LOCK_DIR="$FX/override")"
assert_eq "[char] nested gitdir linked checkout + override" "$FX/override/foo" "$out"

# --- target: injected topology failures fail closed -----------------------------
SHIM="$FX/shim"
mkdir -p "$SHIM"
cat >"$SHIM/git" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$SHIM_LOG"
for a in "$@"; do
    [[ "$a" == "$SHIM_FAIL" ]] && exit 1
done
exec "$REAL_GIT" "$@"
EOF
chmod +x "$SHIM/git"
SHIM_LOG="$FX/shim.log"

for probe in --git-dir --git-common-dir --show-toplevel; do
    shimenv=(PATH="$SHIM:$PATH" REAL_GIT="$REAL_GIT" SHIM_FAIL="$probe" SHIM_LOG="$SHIM_LOG")
    out="$(lockdir "$FX/wt1" foo "${shimenv[@]}")"; rc=$?
    err="$(cat "$ERR_FILE")"
    if [[ "$rc" -ne 0 ]]; then assert_record_pass
    else assert_record_fail; echo "FAIL: [target] $probe failing: ait_lock_dir must fail (rc=$rc out='$out')"; fi
    assert_eq "[target] $probe failing: ait_lock_dir stdout empty" "" "$out"
    assert_contains "[target] $probe failing: warning names the override" "AITASKS_LOCK_DIR" "$err"

    out="$(mergedir "$FX/wt1" "${shimenv[@]}")"; rc=$?
    if [[ "$rc" -ne 0 ]]; then assert_record_pass
    else assert_record_fail; echo "FAIL: [target] $probe failing: merge_lock_dir must fail (rc=$rc out='$out')"; fi
    assert_eq "[target] $probe failing: merge_lock_dir stdout empty" "" "$out"

    out="$(lockdir "$FX/wt1" foo "${shimenv[@]}" AITASKS_LOCK_DIR="$FX/override")"; rc=$?
    assert_eq "[char] $probe failing + override: ait_lock_dir" "$FX/override/foo" "$out"
    out="$(mergedir "$FX/wt1" "${shimenv[@]}" AITASKS_LOCK_DIR="$FX/override")"
    assert_eq "[char] $probe failing + override: merge_lock_dir" "$FX/override/merge" "$out"

    : >"$SHIM_LOG"
    out="$(lockdir "$MAIN" foo "${shimenv[@]}")"; rc=$?
    assert_eq "[char] $probe shim in primary: unchanged" "$MAIN_BASE/foo" "$out"
    assert_eq "[char] $probe shim in primary: no git spawned" "" "$(cat "$SHIM_LOG")"
done

echo ""
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]] || exit 1
