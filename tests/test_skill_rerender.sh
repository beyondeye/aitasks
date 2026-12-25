#!/usr/bin/env bash
# test_skill_rerender.sh - Automated tests for t777_20:
#   - .aitask-scripts/aitask_skill_rerender.sh
#
# Every fixture, render and moved agent root lives in a scratch copy of this
# checkout, and the copy's own helper runs there. The live skill trees and
# profiles are only read: suites and agent sessions beside this one use them, and
# a killed run must leave them intact.
#
# Run: bash tests/test_skill_rerender.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# Clear every inherited git repository selector before any git call; fails closed.
. "$PROJECT_DIR/tests/lib/git_selectors.sh"
clear_git_local_env_vars || exit 1
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd
. "$PROJECT_DIR/tests/lib/asserts.sh"
. "$PROJECT_DIR/tests/lib/headless_release_fixture.sh"

PASS=0
FAIL=0
TOTAL=0

# The user's global/system excludes must not decide what is copied.
export GIT_CONFIG_GLOBAL=/dev/null
export GIT_CONFIG_NOSYSTEM=1
# Either would point the renderer at profiles outside the scratch copy.
unset PROFILES_DIR LOCAL_PROFILES_DIR
# The resolver tests a relative AIT_PYTHON against the working directory, which
# is not the project root here. Links are kept: a venv's python is a symlink.
if [[ -n "${AIT_PYTHON:-}" && "$AIT_PYTHON" != /* ]]; then
    export AIT_PYTHON="$PROJECT_DIR/$AIT_PYTHON"
fi

TEST_PREFIX="_t777_20_test_"
TEST_PROFILE="t77720tfast"
TEST_OTHER_PROFILE="t77720tslow"
AGENTS=(claude codex opencode)

# --- Scratch checkout ---

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
ROOT="$TMP/checkout"

hr_build_release_checkout "$PROJECT_DIR" "$ROOT" || { echo "FATAL: scratch checkout"; exit 1; }
mkdir -p "$ROOT/aitasks/metadata/profiles"
cp "$ROOT/seed/profiles/fast.yaml" "$ROOT/aitasks/metadata/profiles/fast.yaml"

# agent_skill_root, agent_skill_dir
# shellcheck source=.aitask-scripts/lib/agent_skills_paths.sh
source "$ROOT/.aitask-scripts/lib/agent_skills_paths.sh"

# Checked before any fixture is written: a root the copy lacks would make the
# missing-root case pass without testing anything.
for agent in "${AGENTS[@]}"; do
    stub="$(agent_skill_dir "$agent" aitask-pick)/SKILL.md"
    [[ -f "$ROOT/$stub" ]] || { echo "FATAL: scratch checkout lacks $stub"; exit 1; }
done

# fixture_paths <root>: this suite's fixtures under <root>'s agent skill roots.
fixture_paths() {
    local agent p
    for agent in "${AGENTS[@]}"; do
        for p in "$1/$(agent_skill_root "$agent")/$TEST_PREFIX"*; do
            if [[ -e "$p" || -L "$p" ]]; then printf '%s\n' "${p#"$1"/}"; fi
        done
    done
}

# Remove this suite's fixtures from the scratch checkout, between test cases.
reset_fixtures() {
    local agent
    for agent in "${AGENTS[@]}"; do
        rm -rf -- "${ROOT:?}/$(agent_skill_root "$agent")/$TEST_PREFIX"*
    done
}

HELPER="$ROOT/.aitask-scripts/aitask_skill_rerender.sh"
RENDER="$ROOT/.aitask-scripts/aitask_skill_render.sh"
LIVE_BEFORE="$(fixture_paths "$PROJECT_DIR")"

# Every relative path below is inside the scratch checkout.
cd "$ROOT" || exit 1

seed_orphans_and_decoys() {
    # Orphan rendered dirs: their authoring template at
    # .claude/skills/<skill>/SKILL.md.j2 is never created. The helper must
    # see "no template" and skip them — rendering would fail otherwise.
    # Decoys verify that the profile glob does not match dirs of another profile.
    # Plain mkdir: seeding must never create a missing agent root.
    local profile="$1" other="$2" agent dir
    for agent in "${AGENTS[@]}"; do
        for dir in \
            "$(agent_skill_dir "$agent" "${TEST_PREFIX}orphan_a" "$profile")" \
            "$(agent_skill_dir "$agent" "${TEST_PREFIX}orphan_b" "$profile")" \
            "$(agent_skill_dir "$agent" "${TEST_PREFIX}orphan_a" "$other")"; do
            mkdir "$dir"
            touch "$dir/SKILL.md"
        done
    done
}

echo "Running aitask_skill_rerender.sh tests..."

# --- Test 1: Helper exists and is executable ---

TOTAL=$((TOTAL + 1))
if [[ -x "$HELPER" ]]; then
    PASS=$((PASS + 1))
else
    FAIL=$((FAIL + 1))
    echo "FAIL: helper not found or not executable: $HELPER"
fi

# --- Test 2: No-arg usage fails ---

set +e
output=$("$HELPER" 2>&1)
rc=$?
set -e
assert_exit_nonzero_rc "no-arg invocation exits non-zero" "$rc"
assert_contains "no-arg invocation prints usage" "usage:" "$output"

# --- Test 3: Empty state is a no-op ---

set +e
output=$("$HELPER" "$TEST_PROFILE" 2>&1)
rc=$?
set -e
assert_exit_zero_rc "empty-state invocation succeeds" "$rc"
assert_contains "empty-state reports RERENDERED:0" "RERENDERED:0" "$output"

# --- Test 4: Skips orphaned rendered dirs (no authoring template) ---
# All seeded dirs target prefixes that do NOT have a matching authoring
# template at .claude/skills/<prefix>/SKILL.md.j2, so every match should
# be skipped — RERENDERED:0 and no exit-fail.

seed_orphans_and_decoys "$TEST_PROFILE" "$TEST_OTHER_PROFILE"
set +e
output=$("$HELPER" "$TEST_PROFILE" 2>&1)
rc=$?
set -e
assert_exit_zero_rc "orphan-only invocation succeeds" "$rc"
assert_contains "orphan-only invocation reports RERENDERED:0" "RERENDERED:0" "$output"
# Orphaned rendered dirs are intentionally LEFT IN PLACE — the helper does
# not touch them (it neither re-renders nor deletes). They survive. The skip line
# proves that the helper found them under this agent's naming convention.
for agent in "${AGENTS[@]}"; do
    for name in a b; do
        dir="$(agent_skill_dir "$agent" "${TEST_PREFIX}orphan_$name" "$TEST_PROFILE")"
        assert_contains "orphaned rendered dir reported as skipped ($dir)" \
            "Skipping orphaned rendered dir (no template at .claude/skills/${TEST_PREFIX}orphan_$name/SKILL.md.j2): $dir" \
            "$output"
        assert_dir_exists "orphaned rendered dir untouched ($dir)" "$dir"
    done
    dir="$(agent_skill_dir "$agent" "${TEST_PREFIX}orphan_a" "$TEST_OTHER_PROFILE")"
    assert_not_contains "decoy other-profile dir not matched ($dir)" "$dir" "$output"
    assert_dir_exists "decoy other-profile dir untouched ($dir)" "$dir"
done
# Checked while the fixtures exist: after cleanup a suite that wrote them into the
# live trees would look the same. The first assertion proves the lister sees them.
assert_eq "the fixtures are in the scratch checkout, 3 per agent root" "9" \
    "$(fixture_paths "$ROOT" | wc -l | tr -d ' ')"
assert_eq "the live skill trees hold no fixture of this run" "$LIVE_BEFORE" \
    "$(fixture_paths "$PROJECT_DIR")"

# --- Test 5: Unknown profile name is a no-op ---

set +e
output=$("$HELPER" "no_such_profile_xyz_abc_123" 2>&1)
rc=$?
set -e
assert_exit_zero_rc "unknown-profile invocation succeeds" "$rc"
assert_contains "unknown-profile reports RERENDERED:0" "RERENDERED:0" "$output"

# --- Test 6: Skips missing agent roots gracefully ---

reset_fixtures
OPENCODE_ROOT="$(agent_skill_root opencode)"
mv "$OPENCODE_ROOT" "$TMP/opencode-skills"
assert_dir_not_exists "the scratch OpenCode root is away" "$OPENCODE_ROOT"
assert_dir_exists "... and the live one is still in place" "$PROJECT_DIR/$OPENCODE_ROOT"
set +e
output=$("$HELPER" "$TEST_PROFILE" 2>&1)
rc=$?
set -e
assert_exit_zero_rc "succeeds with one agent root missing" "$rc"
assert_contains "still reports RERENDERED summary" "RERENDERED:" "$output"
# Any entry counts, a plain file or a dangling link too.
assert_eq "the helper creates nothing at the missing root" "absent" \
    "$(if [[ -e "$OPENCODE_ROOT" || -L "$OPENCODE_ROOT" ]]; then echo present; else echo absent; fi)"
# Moving into a directory the helper created would nest the original inside it.
rm -rf -- "${ROOT:?}/$OPENCODE_ROOT"
mv "$TMP/opencode-skills" "$OPENCODE_ROOT"

# --- Test 7: End-to-end re-render of a real skill ---
# Renders the project's actual `aitask-pick` skill for every agent, damages each
# rendered SKILL.md, runs the helper, and requires the original bytes back — a
# helper that skips, truncates or misrenders a file cannot satisfy that.

# shellcheck source=.aitask-scripts/lib/python_resolve.sh
source "$ROOT/.aitask-scripts/lib/python_resolve.sh"
PYTHON="$(resolve_python)"
if [[ -n "$PYTHON" ]] && "$PYTHON" -c 'import minijinja' 2>/dev/null; then
    for agent in "${AGENTS[@]}"; do
        rendered="$(agent_skill_dir "$agent" aitask-pick fast)/SKILL.md"
        set +e
        output=$("$RENDER" aitask-pick --profile fast --agent "$agent" 2>&1)
        rc=$?
        set -e
        assert_exit_zero_rc "initial render succeeds ($agent)" "$rc"
        [[ -s "$rendered" ]] || { echo "FATAL: nothing rendered at $rendered: $output"; exit 1; }
        cp "$rendered" "$TMP/$agent.expected"
        echo "stale line" >> "$rendered"
        assert_exit_nonzero "the damage is real ($agent)" cmp -s "$TMP/$agent.expected" "$rendered"
    done

    set +e
    output=$("$HELPER" fast 2>&1)
    rc=$?
    set -e
    assert_exit_zero_rc "real-skill rerender exits zero" "$rc"
    assert_contains "real-skill rerender output mentions RERENDERED" "RERENDERED:" "$output"
    for agent in "${AGENTS[@]}"; do
        rendered="$(agent_skill_dir "$agent" aitask-pick fast)/SKILL.md"
        assert_exit_zero "rerender restores the rendered bytes ($agent)" \
            cmp "$TMP/$agent.expected" "$rendered"
    done
else
    echo "SKIP: minijinja not installed (${PYTHON:-no python}) — end-to-end test skipped. Run 'ait setup' first."
fi

# --- Test 8: shellcheck clean ---

TOTAL=$((TOTAL + 1))
if command -v shellcheck >/dev/null 2>&1; then
    if shellcheck -x "$HELPER" >/dev/null 2>&1; then
        PASS=$((PASS + 1))
    else
        FAIL=$((FAIL + 1))
        echo "FAIL: shellcheck -x reported issues for $HELPER"
        shellcheck -x "$HELPER" || true
    fi
else
    PASS=$((PASS + 1))
    echo "SKIP: shellcheck not installed — test 8 counted as PASS"
fi

# --- Summary ---

echo
echo "Results: $PASS passed, $FAIL failed out of $TOTAL total"
if [[ "$FAIL" -ne 0 ]]; then
    exit 1
fi
