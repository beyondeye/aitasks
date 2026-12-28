#!/usr/bin/env bash
# test_integration_fields_sync.sh - The integration fields through a REAL
# branch-mode `ait sync` (t2510_1).
#
# The four integration_* keys are one unit: a landing record names the branch
# and target it was recorded against. Two concurrent edits can still pair a
# landing with a different declaration, by two routes:
#   * a CLEAN Git merge (edits on non-adjacent lines) never reaches the merge
#     helper, so it is caught at READ time: the classifier reports
#     INCONSISTENT and every consumer fails closed (scenarios 1-2);
#   * an overlapping hunk reaches board/aitask_merge.py, which resolves the four
#     keys as one base-aware group and reports a both-sides change unresolved,
#     so sync reports a conflict and never writes a mixed group (scenario 3).
#
# Everything here is asserted ONLY through the public `ait sync --batch` output
# and the resulting checkout: batch sync aborts the rebase before it prints
# CONFLICT, and the automerge wrapper discards the driver's own stdout, so
# neither an unmerged path nor a PARTIAL line is observable from here. The
# driver itself is exercised directly in
# tests/test_integration_fields_board_roundtrip.py (MergeDriverTests).
#
# Run: bash tests/test_integration_fields_sync.sh

set -uo pipefail

TEST_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$TEST_SCRIPT_DIR/.." && pwd)"
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

PASS=0
FAIL=0
TOTAL=0

. "$PROJECT_DIR/tests/lib/asserts.sh"
. "$PROJECT_DIR/tests/lib/framework_copy.sh"
. "$PROJECT_DIR/tests/lib/git_config_isolation.sh"
sync_isolate_git_config
assert_git_config_isolated

export AIT_INTEGRATION_PREVIEW=1
BASE_DIR="$(mktemp -d)"
trap 'rm -rf "$BASE_DIR"' EXIT

SHA_A="0123456789abcdef0123456789abcdef01234567"
TS="2026-11-01 09:00"
TASK="aitasks/t1_p.md"

# doc <group lines> -- the task file, the integration group in the middle.
doc() {
    printf -- '---\npriority: high\nstatus: Ready\nlabels: [ui]\n%s\nupdated_at: 2026-01-01 10:00\n---\nBody\n' "$1"
}
DECL="integration_branch: aitask/t1_p
integration_base: main
integration_target: main"
LANDING_OLD="integration_landing: landed $SHA_A @ $TS on aitask/t1_p into main"

# setup <remote group> <local group> -- bare remote + BRANCH-MODE local clone
# + pc2. Both start from DECL; pc2 pushes <remote group>, local commits <local
# group> without pulling. Echoes the fixture dir.
setup() {
    local d remote_group="$1" local_group="$2"
    d="$(mktemp -d -p "$BASE_DIR")"
    git init -q --bare "$d/remote.git"
    git clone -q "$d/remote.git" "$d/local" 2>/dev/null
    (
        cd "$d/local" || exit 1
        git config user.email test@test.com; git config user.name Test
        git config commit.gpgsign false
        echo "# p" > README.md; git add -A; git commit -q -m init
        git branch -M main; git push -q -u origin main 2>/dev/null
        local et bc
        et=$(git mktree < /dev/null)
        bc=$(echo "ait: data" | git commit-tree "$et")
        git update-ref refs/heads/aitask-data "$bc"
        git worktree add -q .aitask-data aitask-data
        mkdir -p .aitask-data/aitasks .aitask-data/aiplans
        doc "$DECL" > ".aitask-data/$TASK"
        ln -s .aitask-data/aitasks aitasks; ln -s .aitask-data/aiplans aiplans
        git -C .aitask-data add -A
        git -C .aitask-data -c user.email=t@t -c user.name=T commit -q -m "data init"
        git -C .aitask-data push -q -u origin aitask-data 2>/dev/null
        cp "$PROJECT_DIR/ait" ./ait; chmod +x ./ait
        copy_framework_tree "$PROJECT_DIR/.aitask-scripts" ./.aitask-scripts
        git add -A 2>/dev/null; git commit -q -m framework 2>/dev/null; git push -q 2>/dev/null
    ) >/dev/null 2>&1
    git clone -q "$d/remote.git" "$d/pc2" 2>/dev/null
    (
        cd "$d/pc2" || exit 1
        git config user.email t2@t; git config user.name T2; git config commit.gpgsign false
        git checkout -q aitask-data
        doc "$remote_group" > "$TASK"
        git add -A; git commit -q -m "pc2 edit"; git push -q 2>/dev/null
    ) >/dev/null 2>&1
    (
        cd "$d/local" || exit 1
        doc "$local_group" > ".aitask-data/$TASK"
        git -C .aitask-data add -A
        git -C .aitask-data -c user.email=t@t -c user.name=T commit -q -m "local edit"
    ) >/dev/null 2>&1
    echo "$d"
}

state() { # state <fixture> -- the classifier on the local task file
    # shellcheck disable=SC2034  # SCRIPT_DIR is read by the sourced task_utils.sh
    ( cd "$1/local" && SCRIPT_DIR="$PWD/.aitask-scripts" \
        && . ./.aitask-scripts/lib/task_utils.sh \
        && . ./.aitask-scripts/lib/integration_fields.sh \
        && integration_state "$TASK" )
}
data_head() { git -C "$1/local/.aitask-data" rev-parse HEAD; }
rebase_in_progress() {
    local rm ra
    rm="$(git -C "$1/local/.aitask-data" rev-parse --git-path rebase-merge)"
    ra="$(git -C "$1/local/.aitask-data" rev-parse --git-path rebase-apply)"
    ( cd "$1/local/.aitask-data" || exit 1
      if [[ -e "$rm" || -e "$ra" ]]; then echo yes; else echo no; fi )
}
sync_out() { ( cd "$1/local" && ./ait sync --batch 2>/dev/null ); }

# assert_restored <desc> <fixture> <pre head> <pre bytes> <sync output>
assert_restored() {
    local desc="$1" d="$2" head="$3" bytes="$4" out="$5"
    assert_contains "$desc: CONFLICT names the task file" "CONFLICT:" "$out"
    assert_contains "$desc: CONFLICT names the task file" "$TASK" "$out"
    assert_eq "$desc: no rebase left in progress" "no" "$(rebase_in_progress "$d")"
    assert_eq "$desc: no unmerged path" "" \
        "$(git -C "$d/local/.aitask-data" diff --name-only --diff-filter=U 2>/dev/null)"
    assert_eq "$desc: data HEAD is the pre-sync local HEAD" "$head" "$(data_head "$d")"
    assert_eq "$desc: the task file is byte-identical to its pre-sync bytes" \
        "$bytes" "$(cksum < "$d/local/.aitask-data/$TASK")"
}

echo "=== integration fields through ait sync ==="

echo "--- 1: clean merge - branch changed vs landing written ---"
D1="$(setup "$DECL
$LANDING_OLD" "integration_branch: aitask/t1_new
integration_base: main
integration_target: main")"
out1="$(sync_out "$D1")"
assert_not_contains "1: no CONFLICT token" "CONFLICT:" "$out1"
assert_not_contains "1: no ERROR token" "ERROR:" "$out1"
assert_contains "1: sync reports success" "SYNCED" "$out1"
merged1="$(cat "$D1/local/.aitask-data/$TASK")"
assert_contains "1: the merge kept the new branch" "integration_branch: aitask/t1_new" "$merged1"
assert_contains "1: ...and the old-branch landing" "on aitask/t1_p into main" "$merged1"
assert_eq "1: the classifier flags the mixed pair" \
    "INCONSISTENT:landing_branch_mismatch" "$(state "$D1")"

echo "--- 2: declaration cleared vs landing written ---"
D2="$(setup "$DECL
$LANDING_OLD" "")"
head2="$(data_head "$D2")"; bytes2="$(cksum < "$D2/local/.aitask-data/$TASK")"
out2="$(sync_out "$D2")"
if [[ "$out2" == *CONFLICT:* ]]; then
    echo "  (2 took the conflict path)"
    assert_restored "2" "$D2" "$head2" "$bytes2" "$out2"
else
    assert_not_contains "2: no ERROR token" "ERROR:" "$out2"
    assert_eq "2: the classifier flags the orphan landing" \
        "INCONSISTENT:landing_without_declaration" "$(state "$D2")"
fi

echo "--- 3: conflict path - target changed vs landing written ---"
D3="$(setup "$DECL
$LANDING_OLD" "integration_branch: aitask/t1_p
integration_base: main
integration_target: dev")"
head3="$(data_head "$D3")"; bytes3="$(cksum < "$D3/local/.aitask-data/$TASK")"
# Precondition: the fixture really produces an overlapping hunk.
( cd "$D3/local" || exit 1
  git -C .aitask-data fetch -q origin 2>/dev/null
  git -C .aitask-data rebase origin/aitask-data >/dev/null 2>&1 || true )
assert_contains "3: precondition - the rebase conflicts on the task file" "$TASK" \
    "$(git -C "$D3/local/.aitask-data" diff --name-only --diff-filter=U 2>/dev/null)"
git -C "$D3/local/.aitask-data" rebase --abort >/dev/null 2>&1 || true
assert_eq "3: precondition - the probe left HEAD where it was" "$head3" "$(data_head "$D3")"
out3="$(sync_out "$D3")"
assert_restored "3" "$D3" "$head3" "$bytes3" "$out3"

echo "--- 4: control - both sides write the identical landing ---"
D4="$(setup "$DECL
$LANDING_OLD" "$DECL
$LANDING_OLD")"
out4="$(sync_out "$D4")"
assert_not_contains "4: no CONFLICT token" "CONFLICT:" "$out4"
assert_not_contains "4: no ERROR token" "ERROR:" "$out4"
assert_eq "4: the classifier reads the landing" \
    "LANDING:landed|$SHA_A|$TS|aitask/t1_p|main|main" "$(state "$D4")"

echo ""
echo "==============================="
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]] || exit 1
echo "ALL TESTS PASSED"
