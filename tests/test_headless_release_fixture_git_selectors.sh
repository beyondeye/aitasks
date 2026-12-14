#!/usr/bin/env bash
# test_headless_release_fixture_git_selectors.sh - t2511: the headless release
# fixture (tests/lib/headless_release_fixture.sh) must neither read nor write a
# caller's repository through inherited git selectors, and must fail closed.
#
#   G1 GIT_INDEX_FILE = another repo's index: that index is byte-identical and
#      keeps its staged-only entry; the output repo holds exactly the source's
#      shipped files. The source tracks a file that matches its own ignore rule
#      (tracked.gen): only the source's own index ships it, so a fix that
#      cleared selectors for the output writes alone would still fail here.
#   G2 absolute GIT_DIR = another repo: that repo is unchanged; output as in G1.
#   G3 the caller's own environment keeps its selector (clearing is confined).
#   G4 a readonly selector cannot be cleared -> refusal, before any write.
#   G5 a copy failure (unreadable source file) is not masked by the tar pipe;
#      the temporary file list is still removed.
#   G6 a valid source whose last listed entry is skipped (a tracked symlink)
#      plus a tracked-but-deleted file still builds.
#   G7 a failed output removal is refused instead of committing over the stale
#      tree (only the removal is made to fail; the output stays writable).
#   G8 paths git would quote in a newline listing (non-ASCII, a newline in the
#      name) ship like any other; a TMPDIR containing an apostrophe still gets
#      its temporary file list removed.
#
# Run: bash tests/test_headless_release_fixture_git_selectors.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# This file's own git calls must not inherit selectors either.
. "$PROJECT_DIR/tests/lib/git_selectors.sh"
clear_git_local_env_vars || exit 1
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

PASS=0
FAIL=0
TOTAL=0
. "$PROJECT_DIR/tests/lib/asserts.sh"
FIXTURE_LIB="$PROJECT_DIR/tests/lib/headless_release_fixture.sh"
# shellcheck source=tests/lib/headless_release_fixture.sh
. "$FIXTURE_LIB"

export GIT_CONFIG_GLOBAL=/dev/null
export GIT_CONFIG_NOSYSTEM=1

TMP="$(mktemp -d)" && [[ -n "$TMP" && -d "$TMP" ]] \
    || { echo "FATAL: cannot allocate a scratch directory"; exit 1; }
cleanup() { chmod -R u+rwX "$TMP" 2>/dev/null; rm -rf "$TMP"; }
trap cleanup EXIT

echo "=== headless release fixture vs inherited git selectors (t2511) ==="

g() { git -C "$1" -c user.email=t@t -c user.name=t -c commit.gpgsign=false "${@:2}"; }
yn() { if "$@"; then echo yes; else echo no; fi; }
words() { tr '\n' ' '; }

# make_src <dir>: tracked ait, .aitask-scripts/a.sh, an out-of-root file and a
# force-added .aitask-scripts/tracked.gen that matches the root `*.gen` rule;
# untracked seed/u.txt (shipped) and seed/x.gen (ignored).
make_src() {
    local d="$1"
    mkdir -p "$d/.aitask-scripts" "$d/seed" "$d/other"
    g "$d" init -q -b main
    printf '*.gen\n' > "$d/.gitignore"
    echo ait > "$d/ait"
    echo a > "$d/.aitask-scripts/a.sh"
    echo t > "$d/.aitask-scripts/tracked.gen"
    echo o > "$d/other/out.txt"
    g "$d" add .gitignore ait .aitask-scripts/a.sh other/out.txt
    g "$d" add -f .aitask-scripts/tracked.gen
    g "$d" commit -q -m src
    echo u > "$d/seed/u.txt"
    echo x > "$d/seed/x.gen"
}
SRC_EXPECTED=".aitask-scripts/a.sh .aitask-scripts/tracked.gen ait seed/u.txt "

# make_victim <dir>: a committed repo with a staged-only victim_only.txt.
make_victim() {
    local d="$1"
    mkdir -p "$d"
    g "$d" init -q -b main
    echo r > "$d/README.md"
    g "$d" add README.md
    g "$d" commit -q -m init
    echo v > "$d/victim_only.txt"
    g "$d" add victim_only.txt
}

# victim_state <dir>: HEAD, every ref, the index bytes and the config bytes.
victim_state() {
    local d="$1"
    git -C "$d" rev-parse HEAD
    git -C "$d" for-each-ref
    cksum < "$d/.git/index"
    cksum < "$d/.git/config"
}

# check_victim <label> <dir> <state-before>
check_victim() {
    local label="$1" d="$2" before="$3"
    assert_eq "$label victim repo unchanged (HEAD, refs, index, config)" "$before" "$(victim_state "$d")"
    assert_eq "$label victim keeps its staged-only entry" "victim_only.txt" \
        "$(git -C "$d" diff --cached --name-only)"
}

# check_out <label> <out> <expected words>
check_out() {
    local label="$1" out="$2" expected="$3"
    assert_eq "$label output has its own repository" "yes" "$(yn test -d "$out/.git")"
    assert_eq "$label output has exactly one commit" "1" \
        "$(git --git-dir="$out/.git" rev-list --count HEAD 2>/dev/null)"
    assert_eq "$label output ships exactly the source's files" "$expected" \
        "$(git --git-dir="$out/.git" ls-files | words)"
}

# ==============================================================================
echo ""
echo "--- G1: GIT_INDEX_FILE points at another repository's index ---"
make_src "$TMP/g1src"
make_victim "$TMP/g1victim"
before="$(victim_state "$TMP/g1victim")"
rc=0
GIT_INDEX_FILE="$TMP/g1victim/.git/index" \
    hr_build_release_checkout "$TMP/g1src" "$TMP/g1out" 2>"$TMP/g1.err" || rc=$?
assert_eq "G1 helper succeeds" "0" "$rc"
check_victim "G1" "$TMP/g1victim" "$before"
check_out "G1" "$TMP/g1out" "$SRC_EXPECTED"

# ==============================================================================
echo ""
echo "--- G2: absolute GIT_DIR points at another repository ---"
make_src "$TMP/g2src"
make_victim "$TMP/g2victim"
before="$(victim_state "$TMP/g2victim")"
rc=0
GIT_DIR="$TMP/g2victim/.git" \
    hr_build_release_checkout "$TMP/g2src" "$TMP/g2out" 2>"$TMP/g2.err" || rc=$?
assert_eq "G2 helper succeeds" "0" "$rc"
check_victim "G2" "$TMP/g2victim" "$before"
check_out "G2" "$TMP/g2out" "$SRC_EXPECTED"

# ==============================================================================
echo ""
echo "--- G3: the caller's own environment is left alone ---"
make_src "$TMP/g3src"
make_victim "$TMP/g3victim"
before="$(victim_state "$TMP/g3victim")"
export GIT_INDEX_FILE="$TMP/g3victim/.git/index"
rc=0
hr_build_release_checkout "$TMP/g3src" "$TMP/g3out" 2>"$TMP/g3.err" || rc=$?
after_env="${GIT_INDEX_FILE-<unset>}"
unset GIT_INDEX_FILE
assert_eq "G3 helper succeeds" "0" "$rc"
assert_eq "G3 caller's GIT_INDEX_FILE still set afterwards" "$TMP/g3victim/.git/index" "$after_env"
check_victim "G3" "$TMP/g3victim" "$before"

# ==============================================================================
echo ""
echo "--- G4: a readonly selector is refused before any write ---"
make_src "$TMP/g4src"
make_victim "$TMP/g4victim"
before="$(victim_state "$TMP/g4victim")"
rc=0
bash -c '. "$1"; export GIT_INDEX_FILE="$2"; readonly GIT_INDEX_FILE; hr_build_release_checkout "$3" "$4"' \
    _ "$FIXTURE_LIB" "$TMP/g4victim/.git/index" "$TMP/g4src" "$TMP/g4out" 2>"$TMP/g4.err" || rc=$?
assert_eq "G4 helper refuses" "yes" "$(yn test "$rc" -ne 0)"
assert_contains "G4 ... naming the selector" "GIT_INDEX_FILE" "$(cat "$TMP/g4.err")"
check_victim "G4" "$TMP/g4victim" "$before"
assert_eq "G4 ... before creating the output" "no" "$(yn test -e "$TMP/g4out")"

# ==============================================================================
echo ""
echo "--- G5: a copy failure is not masked by the archive pipe ---"
if [[ "$(id -u)" -eq 0 ]]; then
    echo "SKIP: G5 (root can read a mode-0000 file)"
else
    make_src "$TMP/g5src"
    chmod 000 "$TMP/g5src/.aitask-scripts/a.sh"
    mkdir -p "$TMP/g5tmp"
    rc=0
    TMPDIR="$TMP/g5tmp" hr_build_release_checkout "$TMP/g5src" "$TMP/g5out" 2>"$TMP/g5.err" || rc=$?
    chmod 644 "$TMP/g5src/.aitask-scripts/a.sh"
    assert_eq "G5 helper fails" "yes" "$(yn test "$rc" -ne 0)"
    assert_contains "G5 ... naming the copy step" "copying the release inputs" "$(cat "$TMP/g5.err")"
    assert_eq "G5 ... without creating a repository" "no" "$(yn test -e "$TMP/g5out/.git")"
    assert_eq "G5 ... and removes its temporary file list" "" "$(ls -A "$TMP/g5tmp")"
fi

# ==============================================================================
echo ""
echo "--- G6: a skipped last entry and a deleted tracked file are valid ---"
S6="$TMP/g6src"
mkdir -p "$S6/.aitask-scripts" "$S6/seed"
g "$S6" init -q -b main
echo ait > "$S6/ait"
echo a > "$S6/.aitask-scripts/a.sh"
echo gone > "$S6/.aitask-scripts/gone.sh"
echo u > "$S6/seed/u.txt"
ln -s u.txt "$S6/seed/zz_link"
g "$S6" add ait .aitask-scripts seed
g "$S6" commit -q -m src
rm "$S6/.aitask-scripts/gone.sh"
# Precondition: the listing's last entry is the symlink the filter skips.
assert_eq "G6 precondition: last listed entry is the skipped symlink" "seed/zz_link" \
    "$(git -C "$S6" ls-files -co --exclude-standard -- ait .aitask-scripts seed | tail -n1)"
rc=0
hr_build_release_checkout "$S6" "$TMP/g6out" 2>"$TMP/g6.err" || rc=$?
assert_eq "G6 helper succeeds" "0" "$rc"
check_out "G6" "$TMP/g6out" ".aitask-scripts/a.sh ait seed/u.txt "

# ==============================================================================
echo ""
echo "--- G7: a failed output removal is refused ---"
make_src "$TMP/g7src"
mkdir -p "$TMP/g7out"
echo stale > "$TMP/g7out/stale.txt"
rc=0
# Only `rm -rf <out>` fails; every other rm (the helper's trap) is the real one.
G7_OUT="$TMP/g7out" bash -c '
    . "$1"
    rm() { if [[ "$1" == -rf && "$2" == "$G7_OUT" ]]; then return 1; fi; command rm "$@"; }
    hr_build_release_checkout "$2" "$3"' \
    _ "$FIXTURE_LIB" "$TMP/g7src" "$TMP/g7out" 2>"$TMP/g7.err" || rc=$?
assert_eq "G7 helper refuses" "yes" "$(yn test "$rc" -ne 0)"
assert_contains "G7 ... naming the removal" "removing $TMP/g7out" "$(cat "$TMP/g7.err")"
assert_eq "G7 ... the stale file is untouched" "yes" "$(yn test -f "$TMP/g7out/stale.txt")"
assert_eq "G7 ... and no repository is created over it" "no" "$(yn test -e "$TMP/g7out/.git")"

# ==============================================================================
echo ""
echo "--- G8: quoted path spellings ship; an apostrophe TMPDIR is cleaned ---"
S8="$TMP/g8src"
mkdir -p "$S8/seed"
g "$S8" init -q -b main
echo ait > "$S8/ait"
echo c > "$S8/seed/café.txt"
echo n > "$S8/seed/new"$'\n'"line.txt"
g "$S8" add ait seed
g "$S8" commit -q -m src
echo u > "$S8/seed/untracked é.txt"
T8="$TMP/it's tmp"
mkdir -p "$T8"
rc=0
TMPDIR="$T8" hr_build_release_checkout "$S8" "$TMP/g8out" 2>"$TMP/g8.err" || rc=$?
assert_eq "G8 helper succeeds" "0" "$rc"
assert_eq "G8 tracked non-ASCII file shipped" "c" "$(cat "$TMP/g8out/seed/café.txt" 2>/dev/null)"
assert_eq "G8 tracked newline-named file shipped" "n" "$(cat "$TMP/g8out/seed/new"$'\n'"line.txt" 2>/dev/null)"
assert_eq "G8 untracked non-ASCII file shipped" "u" "$(cat "$TMP/g8out/seed/untracked é.txt" 2>/dev/null)"
assert_eq "G8 output commits all four files" "4" \
    "$(git --git-dir="$TMP/g8out/.git" ls-files -z | tr -cd '\0' | wc -c | tr -d ' ')"
assert_eq "G8 apostrophe TMPDIR left empty" "" "$(ls -A "$T8")"

echo ""
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]]
