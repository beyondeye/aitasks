#!/usr/bin/env bash
# test_priority_five_levels.sh - Five-level task priority end to end (t2523).
#
# Drives the REAL aitask_create.sh / aitask_update.sh / aitask_ls.sh in an
# isolated Git-backed project (bare remote + clone, configured test identity,
# the fixture's own claim-id counter -- the scaffolding of
# tests/test_create_silent_stdout.sh), never the real aitasks/:
#
#   - create --batch --commit accepts each of the five priorities and writes
#     the value verbatim into a NUMBERED task (no --commit would leave a draft
#     in aitasks/new/, which ait ls does not scan);
#   - update --batch --priority rewrites it to each of the five;
#   - an invalid priority is still refused by both;
#   - effort and the risk fields still refuse the two priority-only values;
#   - ait ls places a medium-low task between the medium and low fixtures and
#     displays it as Medium-Low.
#
# Run: bash tests/test_priority_five_levels.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
# shellcheck source=lib/test_scaffold.sh
. "$PROJECT_DIR/tests/lib/test_scaffold.sh"

PASS=0
FAIL=0
TOTAL=0
CLEANUP_DIRS=()
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"
run_tmpdir_init test_priority_five_levels
CLEANUP_DIRS+=("$RUN_TMPDIR")
trap run_tmpdir_cleanup EXIT

assert_rc() {
    local desc="$1" expected="$2" actual="$3"
    TOTAL=$((TOTAL + 1))
    if [[ "$expected" == "0" && "$actual" == "0" ]] \
        || [[ "$expected" == "nonzero" && "$actual" != "0" ]]; then
        PASS=$((PASS + 1))
    else
        FAIL=$((FAIL + 1))
        echo "FAIL: $desc (expected rc $expected, got $actual)"
    fi
}

write_task() {   # <file> <priority>
    cat > "aitasks/$1" <<EOF
---
priority: $2
effort: medium
depends: []
issue_type: feature
status: Ready
labels: []
created_at: 2026-01-01 10:00
updated_at: 2026-01-01 10:00
---

$2 fixture.
EOF
}

setup_project() {
    local tmpdir
    tmpdir="$(mktemp -d)"
    CLEANUP_DIRS+=("$tmpdir")
    git init --bare --quiet "$tmpdir/remote.git"
    git clone --quiet "$tmpdir/remote.git" "$tmpdir/local" 2>/dev/null
    pushd "$tmpdir/local" > /dev/null || exit 1
    git config user.email "test@test.com"
    git config user.name "Test"

    mkdir -p aitasks/archived aitasks/metadata aitasks/new
    setup_fake_aitask_repo "$PWD"
    local f
    for f in aitask_create.sh aitask_claim_id.sh aitask_update.sh aitask_ls.sh; do
        cp "$PROJECT_DIR/.aitask-scripts/$f" .aitask-scripts/
    done
    cp "$PROJECT_DIR/.aitask-scripts/lib/task_utils.sh" .aitask-scripts/lib/
    for f in archive_utils.sh archive_scan.sh agentcrew_utils.sh; do
        cp "$PROJECT_DIR/.aitask-scripts/lib/$f" .aitask-scripts/lib/ 2>/dev/null || true
    done
    chmod +x .aitask-scripts/*.sh
    printf 'bug\nchore\nfeature\n' > aitasks/metadata/task_types.txt
    echo "aitasks/new/" > .gitignore

    # Neighbours for the listing assertion: medium (t1) and low (t2).
    write_task t1_medium_neighbour.md medium
    write_task t2_low_neighbour.md low

    git add -A
    git commit -m "Initial setup" --quiet
    git push --quiet 2>/dev/null
    ./.aitask-scripts/aitask_claim_id.sh --init >/dev/null 2>&1
}

create_task() {   # <name> <priority> -> prints created file; rc of create
    ./.aitask-scripts/aitask_create.sh --batch --commit --silent \
        --name "$1" --desc "five-level priority test" --priority "$2" 2>/dev/null
}

prio_of() { sed -n 's/^priority: //p' "$1" | head -n1; }

# --- 1. create accepts each level, numbered + committed ----------------------
echo "=== Test 1: create --batch --commit with each of the five priorities ==="
setup_project
for p in high medium-high medium medium-low low; do
    set +e
    file=$(create_task "prio_${p//-/_}" "$p")
    rc=$?
    set -e
    assert_rc "create --priority $p exits 0" 0 "$rc"
    assert_contains "create --priority $p made a numbered task" "aitasks/t" "$file"
    assert_eq "create --priority $p wrote the value" "$p" "$(prio_of "$file")"
done
assert_eq "create left no draft behind" "" "$(ls aitasks/new)"

set +e
./.aitask-scripts/aitask_create.sh --batch --name bad --desc d --priority urgent \
    >/dev/null 2>&1
rc=$?
./.aitask-scripts/aitask_create.sh --batch --name bad --desc d --effort medium-high \
    >/dev/null 2>&1
rc_eff=$?
set -e
assert_rc "create refuses --priority urgent" nonzero "$rc"
assert_rc "create refuses --effort medium-high" nonzero "$rc_eff"

# --- 2. update rewrites to each level; refusals ------------------------------
echo "=== Test 2: update --batch --priority with each of the five ==="
target=$(create_task "update_target" medium)
target_id=$(basename "$target" | sed -E 's/^t([0-9]+)_.*/\1/')
for p in low medium-low medium medium-high high medium-low; do
    set +e
    ./.aitask-scripts/aitask_update.sh --batch "$target_id" --priority "$p" \
        --silent >/dev/null 2>&1
    rc=$?
    set -e
    assert_rc "update --priority $p exits 0" 0 "$rc"
    assert_eq "update --priority $p wrote the value" "$p" "$(prio_of "$target")"
done
set +e
./.aitask-scripts/aitask_update.sh --batch "$target_id" --priority urgent >/dev/null 2>&1
rc_p=$?
./.aitask-scripts/aitask_update.sh --batch "$target_id" --effort medium-low >/dev/null 2>&1
rc_e=$?
./.aitask-scripts/aitask_update.sh --batch "$target_id" --risk-code-health medium-low \
    >/dev/null 2>&1
rc_r1=$?
./.aitask-scripts/aitask_update.sh --batch "$target_id" --risk-goal-achievement medium-high \
    >/dev/null 2>&1
rc_r2=$?
set -e
assert_rc "update refuses --priority urgent" nonzero "$rc_p"
assert_rc "update refuses --effort medium-low" nonzero "$rc_e"
assert_rc "update refuses --risk-code-health medium-low" nonzero "$rc_r1"
assert_rc "update refuses --risk-goal-achievement medium-high" nonzero "$rc_r2"
assert_eq "refused updates left the priority alone" "medium-low" "$(prio_of "$target")"

# --- 3. ls: the medium-low task sits between medium and low -------------------
echo "=== Test 3: ls -v places medium-low between medium and low ==="
ls_out=$(./.aitask-scripts/aitask_ls.sh -v 99 2>/dev/null)
order=$(printf '%s\n' "$ls_out" | sed -n 's/^\(t[0-9]*\)_.*/\1/p' | tr '\n' ' ')
target_tag="t${target_id}"
pos_of() { tr ' ' '\n' <<<"$order" | grep -nx "$1" | cut -d: -f1; }
p_med=$(pos_of t1); p_tgt=$(pos_of "$target_tag"); p_low=$(pos_of t2)
TOTAL=$((TOTAL + 1))
if [[ -n "$p_med" && -n "$p_tgt" && -n "$p_low" ]] \
    && (( p_med < p_tgt && p_tgt < p_low )); then
    PASS=$((PASS + 1))
else
    FAIL=$((FAIL + 1))
    echo "FAIL: expected t1 (medium) < $target_tag (medium-low) < t2 (low); order: $order"
fi
assert_contains "the medium-low task displays as Medium-Low" \
    "Priority: Medium-Low" "$(printf '%s\n' "$ls_out" | grep "^${target_tag}_")"
popd > /dev/null

for dir in "${CLEANUP_DIRS[@]}"; do
    rm -rf "$dir"
done

echo ""
echo "========================="
echo "Results: $PASS/$TOTAL passed, $FAIL failed"
if [[ "$FAIL" -gt 0 ]]; then
    exit 1
else
    echo "All tests PASSED"
fi
