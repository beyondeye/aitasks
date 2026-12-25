#!/usr/bin/env bash
# test_skill_verify.sh - Automated tests for t777_4:
#   - .aitask-scripts/aitask_skill_verify.sh
#   - helper whitelist touchpoints for aitask_skill_verify.sh
#
# Every fixture is written into, and removed from, a scratch copy of this
# checkout, and the copy's own verifier runs there. The live skill trees are only
# read: suites running beside this one walk them, and a killed run must leave
# nothing behind in them.
#
# Run: bash tests/test_skill_verify.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# Clear every inherited git repository selector before any git call; fails closed.
. "$PROJECT_DIR/tests/lib/git_selectors.sh"
clear_git_local_env_vars || exit 1
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

PASS=0
FAIL=0
TOTAL=0

# Shared assertion helpers (see tests/lib/asserts.sh)
. "$PROJECT_DIR/tests/lib/asserts.sh"
. "$PROJECT_DIR/tests/lib/skill_checkout.sh"
clear_skill_env_overrides

# The user's global/system excludes must not decide what is ignored here.
export GIT_CONFIG_GLOBAL=/dev/null
export GIT_CONFIG_NOSYSTEM=1

# --- Resolve Python interpreter ---

# The resolver tests a relative AIT_PYTHON against the working directory, which
# is not the project root here.
if [[ -n "${AIT_PYTHON:-}" ]]; then
    AIT_PYTHON="$(project_path "$AIT_PYTHON")"
    export AIT_PYTHON
fi
# shellcheck source=.aitask-scripts/lib/python_resolve.sh
source "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh"
PYTHON="$(require_ait_python)"
if ! "$PYTHON" -c 'import minijinja' 2>/dev/null; then
    echo "SKIP: minijinja not installed in framework venv ($PYTHON). Run 'ait setup' first."
    exit 0
fi

export AIT_PYTHON="$PYTHON"

# --- Scratch checkout ---

TEST_SKILL_PREFIX="_t777_4_test_"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
ROOT="$TMP/checkout"

skill_checkout_full "$PROJECT_DIR" "$ROOT" || { echo "FATAL: scratch checkout"; exit 1; }

VERIFY="$ROOT/.aitask-scripts/aitask_skill_verify.sh"
LIVE_BEFORE="$(fixture_state "$PROJECT_DIR" "$TEST_SKILL_PREFIX")" || { echo "FATAL: live fixture state"; exit 1; }

# Every relative path below is inside the scratch checkout.
cd "$ROOT" || exit 1

# Remove this suite's fixtures from the scratch checkout, between test cases.
reset_fixtures() {
    local surface
    for surface in "${SKILL_SURFACE_ROOTS[@]}"; do
        rm -rf -- "${ROOT:?}/$surface/$TEST_SKILL_PREFIX"*
    done
}

# Helper: write the canonical 4 stub surfaces for a given skill name.
# Caller can override individual stub bodies by writing them AFTER calling this.
_write_canonical_stubs() {
    local skill="$1"

    mkdir -p ".claude/skills/$skill" ".agents/skills/$skill"
    cat > ".claude/skills/$skill/SKILL.md" <<EOF
---
name: $skill
description: stub for test
---
1. ./.aitask-scripts/aitask_skill_resolve_profile.sh $skill
2. ./.aitask-scripts/aitask_skill_render.sh $skill --profile <profile> --agent claude
3. Read .claude/skills/$skill-<profile>-/SKILL.md
EOF
    cat > ".agents/skills/$skill/SKILL.md" <<EOF
---
name: $skill
description: stub for test
---
1. ./.aitask-scripts/aitask_skill_resolve_profile.sh $skill
2. ./.aitask-scripts/aitask_skill_render.sh $skill --profile <profile> --agent codex
3. Read .agents/skills/$skill-<profile>-codex-/SKILL.md
EOF
    mkdir -p ".opencode/commands"
    cat > ".opencode/commands/$skill.md" <<EOF
---
description: stub for test
---
1. ./.aitask-scripts/aitask_skill_resolve_profile.sh $skill
2. ./.aitask-scripts/aitask_skill_render.sh $skill --profile <profile> --agent opencode
3. Read .opencode/skills/$skill-<profile>-/SKILL.md
EOF
    # 4th surface: the OpenCode skill-dir stub. Carries the same body as the
    # command wrapper and dispatches to the same rendered variant — §3g note
    # ("Both are required surfaces"). Omitting it here is what let the verifier's
    # missing 4th surface stay invisible to its own test (t1325).
    mkdir -p ".opencode/skills/$skill"
    cat > ".opencode/skills/$skill/SKILL.md" <<EOF
---
name: $skill
description: stub for test
---
1. ./.aitask-scripts/aitask_skill_resolve_profile.sh $skill
2. ./.aitask-scripts/aitask_skill_render.sh $skill --profile <profile> --agent opencode
3. Read .opencode/skills/$skill-<profile>-/SKILL.md
EOF
}

# Helper: write a well-formed .j2 referencing only fields that exist in default.yaml.
# default.yaml has just `name:` and `description:` — keep templates minimal.
_write_clean_j2() {
    local skill="$1"
    mkdir -p ".claude/skills/$skill"
    cat > ".claude/skills/$skill/SKILL.md.j2" <<'EOF'
# Smoke template for {{ profile.name }} ({{ agent }})
EOF
}

# --- Test 0: the symlink copy — carries prerender-dir links, refuses the rest ---

# _link_repo <name>: an empty git repository for one symlink case.
_link_repo() {
    git init -q "$TMP/$1"
    git init -q "$TMP/$1-out"
    mkdir -p "$TMP/$1/.claude/skills" "$TMP/$1/.agents/skills" "$TMP/$1/.opencode"
}

PRE_DIR=".claude/skills/task-workflow-remote-"
_link_repo carried
mkdir -p "$TMP/carried/$PRE_DIR"
ln -s ../no-such-target.md "$TMP/carried/$PRE_DIR/dangling.md"
echo regular > "$TMP/carried/$PRE_DIR/regular.md"
# Tracked, but matched by an ignore rule in both trees.
mkdir -p "$TMP/carried/$PRE_DIR/__pycache__"
ln -s nowhere "$TMP/carried/$PRE_DIR/__pycache__/ignored.md"
echo '__pycache__/' | tee "$TMP/carried/.gitignore" > "$TMP/carried-out/.gitignore"
git -C "$TMP/carried" add -f -- "$PRE_DIR/__pycache__/ignored.md"
RC=0; carry_symlinks "$TMP/carried" "$TMP/carried-out" || RC=$?
assert_exit_zero_rc "test 0: prerender-dir link → copied" "$RC"
assert_eq "test 0: ... with its target text unchanged" "../no-such-target.md" \
    "$(readlink "$TMP/carried-out/$PRE_DIR/dangling.md" || true)"
assert_file_not_exists "test 0: ... and regular files are left to the builder" \
    "$TMP/carried-out/$PRE_DIR/regular.md"
assert_eq "test 0: ... and the verifier's listing sees both links, the ignored one too" \
    "$PRE_DIR/__pycache__/ignored.md $PRE_DIR/dangling.md" \
    "$(git -C "$TMP/carried-out" ls-files -co --exclude-standard -- "$PRE_DIR" | LC_ALL=C sort | tr '\n' ' ' | sed 's/ $//')"

# An ancestor that is a link or a plain file in the destination is refused.
_link_repo ancestor
mkdir -p "$TMP/ancestor/$PRE_DIR/sub" "$TMP/ancestor-out/$PRE_DIR" "$TMP/ancestor-external"
ln -s nowhere "$TMP/ancestor/$PRE_DIR/sub/link.md"
ln -s "$TMP/ancestor-external" "$TMP/ancestor-out/$PRE_DIR/sub"
RC=0; OUT="$(carry_symlinks "$TMP/ancestor" "$TMP/ancestor-out" 2>&1)" || RC=$?
assert_exit_nonzero_rc "test 0: linked destination ancestor → refused" "$RC"
assert_contains "test 0: ... naming the reason" "linked-ancestor" "$OUT"
assert_eq "test 0: ... and nothing written through it" "" "$(ls -A "$TMP/ancestor-external")"
rm "$TMP/ancestor-out/$PRE_DIR/sub"
echo file > "$TMP/ancestor-out/$PRE_DIR/sub"
RC=0; OUT="$(carry_symlinks "$TMP/ancestor" "$TMP/ancestor-out" 2>&1)" || RC=$?
assert_exit_nonzero_rc "test 0: plain-file destination ancestor → refused" "$RC"
assert_contains "test 0: ... naming the reason" "non-dir-ancestor" "$OUT"

assert_eq "test 0: a relative interpreter override is taken from the project root" \
    "$PROJECT_DIR/.venv/bin/python" "$(project_path .venv/bin/python)"
assert_eq "test 0: ... and an absolute one is kept" "/opt/py/bin/python" "$(project_path /opt/py/bin/python)"

# A linked directory would send fixture writes and cleanup to its target.
for LINKED in .opencode/commands .claude/skills/some-skill "$PRE_DIR"; do
    CASE="linked-$(basename "$LINKED")"
    _link_repo "$CASE"
    mkdir -p "$TMP/$CASE-external"
    echo sentinel > "$TMP/$CASE-external/${TEST_SKILL_PREFIX}sentinel.md"
    ln -s "$TMP/$CASE-external" "$TMP/$CASE/$LINKED"
    RC=0; OUT="$(carry_symlinks "$TMP/$CASE" "$TMP/$CASE-out" 2>&1)" || RC=$?
    assert_exit_nonzero_rc "test 0: linked $LINKED → refused" "$RC"
    assert_contains "test 0: ... naming it" "FATAL: unsupported symlink: $LINKED" "$OUT"
    assert_eq "test 0: ... with nothing recreated" "no" \
        "$(if [[ -e "$TMP/$CASE-out/$LINKED" || -L "$TMP/$CASE-out/$LINKED" ]]; then echo yes; else echo no; fi)"
    assert_eq "test 0: ... and its target untouched" "${TEST_SKILL_PREFIX}sentinel.md:sentinel" \
        "$(ls -A "$TMP/$CASE-external"):$(cat "$TMP/$CASE-external/${TEST_SKILL_PREFIX}sentinel.md")"
done

# Fixtures that a killed run of an older suite left in the live trees: not copied
# as skills, and not touched where they are.
_link_repo stale
STALE="$TMP/stale"
for SK in real-skill _t1317_ctrl _t777_2_test_x; do
    mkdir -p "$STALE/.claude/skills/$SK"
    echo "# $SK" > "$STALE/.claude/skills/$SK/SKILL.md.j2"
done
mkdir -p "$STALE/aitasks/metadata/profiles"
echo 'name: real' > "$STALE/aitasks/metadata/profiles/real.yaml"
echo 'name: stale' > "$STALE/aitasks/metadata/profiles/_t777_2_test_testprofile.yaml"
: > "$STALE/.gitignore"
STALE_BEFORE="$(fixture_state "$STALE" "")" || { echo "FATAL: stale fixture state"; exit 1; }
RC=0; skill_checkout_full "$STALE" "$TMP/stale-out" || RC=$?
assert_exit_zero_rc "test 0: a source with stale fixtures → copied" "$RC"
assert_eq "test 0: ... only the real skill is in the copy" ".claude/skills/real-skill" \
    "$(fixture_paths "$TMP/stale-out" "")"
assert_eq "test 0: ... and only the real profile" "real.yaml" \
    "$(ls "$TMP/stale-out/aitasks/metadata/profiles")"
assert_eq "test 0: ... and the source keeps its stale skills" "$STALE_BEFORE" "$(fixture_state "$STALE" "")"
assert_file_exists "test 0: ... and its stale profile" \
    "$STALE/aitasks/metadata/profiles/_t777_2_test_testprofile.yaml"

# The filter must not depend on the sourcing suite: an empty prefix would match
# every skill. Run it from a shell that sets none of this suite's variables.
# _drop_in_fresh_shell <root> [<extra prefix>]
_drop_in_fresh_shell() {
    env -u TEST_SKILL_PREFIX PROJECT_DIR="$PROJECT_DIR" bash -c '
        . "$PROJECT_DIR/tests/lib/skill_checkout.sh"
        root="$1"; shift
        FOREIGN_FIXTURE_PREFIXES+=("$@")
        drop_foreign_fixtures "$root"' _ "$@"
}
DROP="$TMP/drop"
mkdir -p "$DROP/.claude/skills/real-skill" "$DROP/.claude/skills/${TEST_SKILL_PREFIX}x" \
    "$DROP/.opencode/commands" "$DROP/aitasks/metadata/profiles"
: > "$DROP/.opencode/commands/real-skill.md"
: > "$DROP/aitasks/metadata/profiles/real.yaml"
DROP_LISTING="$(cd "$DROP" && find . | LC_ALL=C sort)"
RC=0; OUT="$(_drop_in_fresh_shell "$DROP" "" 2>&1)" || RC=$?
assert_exit_nonzero_rc "test 0: an empty fixture prefix → refused" "$RC"
assert_contains "test 0: ... naming the reason" "unsafe fixture prefix" "$OUT"
assert_eq "test 0: ... before anything is deleted" "$DROP_LISTING" "$(cd "$DROP" && find . | LC_ALL=C sort)"
RC=0; _drop_in_fresh_shell "$DROP" || RC=$?
assert_exit_zero_rc "test 0: the filter runs without this suite's variables" "$RC"
assert_eq "test 0: ... real skill and command stay, the fixture goes" \
    ".claude/skills/real-skill .opencode/commands/real-skill.md" \
    "$(fixture_paths "$DROP" "" | tr '\n' ' ' | sed 's/ $//')"
assert_file_exists "test 0: ... and the real profile stays" "$DROP/aitasks/metadata/profiles/real.yaml"

# fixture_state must see every change and never pass off a failed read as a state.
_compare() { if [[ "$1" == "$2" ]]; then echo same; else echo different; fi; }
STATE="$TMP/state"
STATE_FILE="$STATE/.claude/skills/x/two"$'\n'"lines"
mkdir -p "$STATE/.claude/skills/x"
echo one > "$STATE_FILE"
ln -s a "$STATE/.claude/skills/x/link"
STATE_ONE="$(fixture_state "$STATE" x)" || { echo "FATAL: fixture_state"; exit 1; }
echo two > "$STATE_FILE"
STATE_TWO="$(fixture_state "$STATE" x)" || { echo "FATAL: fixture_state"; exit 1; }
assert_eq "test 0: fixture_state sees an overwrite of a file with a newline in its name" \
    different "$(_compare "$STATE_ONE" "$STATE_TWO")"
ln -sfn b "$STATE/.claude/skills/x/link"
assert_eq "test 0: ... and a link's new target" different \
    "$(_compare "$STATE_TWO" "$(fixture_state "$STATE" x)")"
RC=0; OUT="$(cksum() { return 1; }; fixture_state "$STATE" x 2>/dev/null)" || RC=$?
assert_exit_nonzero_rc "test 0: ... a file that cannot be read → failure" "$RC"
assert_not_contains "test 0: ... and no complete state" "complete" "$OUT"
# No fixture before, and a surface that cannot be listed after: both list nothing.
STATE_NONE="$(fixture_state "$STATE" absent)" || { echo "FATAL: fixture_state"; exit 1; }
: > "$STATE/.agents"
RC=0; OUT="$(fixture_state "$STATE" absent 2>/dev/null)" || RC=$?
assert_exit_nonzero_rc "test 0: ... a surface that cannot be listed → failure" "$RC"
assert_eq "test 0: ... which does not equal the state without fixtures" different \
    "$(_compare "$STATE_NONE" "$OUT")"

# --- Test 1: baseline repository templates verify cleanly ---

set +e
OUT="$("$VERIFY" 2>&1)"
RC=$?
set -e
assert_exit_zero_rc "test 1: baseline templates → exit 0" "$RC"
assert_contains_ci "test 1: stdout reports verifier OK" "aitask_skill_verify.sh: OK" "$OUT"

# --- Test 2: broken .j2 (strict-undefined) → exit non-zero, stderr contains VERIFY_FAIL ---

SK_BROKEN="${TEST_SKILL_PREFIX}broken"
mkdir -p ".claude/skills/$SK_BROKEN"
cat > ".claude/skills/$SK_BROKEN/SKILL.md.j2" <<'EOF'
{{ profile.this_field_does_not_exist_anywhere }}
EOF
# Give it canonical stubs so STUB_FAIL noise doesn't drown VERIFY_FAIL.
_write_canonical_stubs "$SK_BROKEN"

set +e
OUT="$("$VERIFY" 2>&1)"
RC=$?
set -e
assert_exit_nonzero_rc "test 2: broken .j2 → exit non-zero" "$RC"
assert_contains_ci "test 2: stderr contains VERIFY_FAIL" "VERIFY_FAIL" "$OUT"
assert_contains_ci "test 2: failure names the broken skill" "$SK_BROKEN" "$OUT"

# Clean up scratch from test 2 before the next case.
reset_fixtures

# --- Test 3: well-formed .j2 with no stubs → exit non-zero, 4 STUB_FAILs ---

# First the fixture filter, sharing this case's verifier run: listed prefixes go,
# a skill that merely looks like a fixture name stays under verification.
for prefix in "${FOREIGN_FIXTURE_PREFIXES[@]}"; do
    mkdir -p ".claude/skills/${prefix}probe"
    : > ".opencode/commands/${prefix}probe.md"
done
KEPT_DIR="$(mktemp -d "$ROOT/.claude/skills/_t42_XXXXXX")"
SK_KEPT="$(basename "$KEPT_DIR")"
for p in ".agents/skills/$SK_KEPT" ".opencode/skills/$SK_KEPT" ".opencode/commands/$SK_KEPT.md"; do
    [[ ! -e "$p" ]] || { echo "FATAL: probe name is taken: $p"; exit 1; }
done
_write_clean_j2 "$SK_KEPT"
drop_foreign_fixtures "$ROOT"
for prefix in "${FOREIGN_FIXTURE_PREFIXES[@]}"; do
    assert_dir_not_exists "test 3: ${prefix}* skill dir is filtered out" ".claude/skills/${prefix}probe"
    assert_file_not_exists "test 3: ${prefix}* command is filtered out" ".opencode/commands/${prefix}probe.md"
done

SK_NOSTUB="${TEST_SKILL_PREFIX}nostub"
_write_clean_j2 "$SK_NOSTUB"

set +e
OUT="$("$VERIFY" 2>&1)"
RC=$?
set -e
assert_exit_nonzero_rc "test 3: no stubs → exit non-zero" "$RC"
assert_contains_ci "test 3: missing claude stub" ".claude/skills/$SK_NOSTUB/SKILL.md: missing stub for claude" "$OUT"
assert_contains_ci "test 3: missing codex stub"  ".agents/skills/$SK_NOSTUB/SKILL.md: missing stub for codex" "$OUT"
assert_contains_ci "test 3: missing opencode command stub" ".opencode/commands/$SK_NOSTUB.md: missing stub for opencode-cmd" "$OUT"
assert_contains_ci "test 3: missing opencode skill-dir stub" ".opencode/skills/$SK_NOSTUB/SKILL.md: missing stub for opencode-skill" "$OUT"
assert_contains "test 3: a similarly named skill is still verified" \
    ".claude/skills/$SK_KEPT/SKILL.md: missing stub for claude" "$OUT"
rm -rf -- "$KEPT_DIR"

reset_fixtures

# --- Test 4: well-formed .j2 + valid stubs in all 4 surfaces → exit 0 ---

SK_GOOD="${TEST_SKILL_PREFIX}good"
_write_clean_j2 "$SK_GOOD"
_write_canonical_stubs "$SK_GOOD"

set +e
OUT="$("$VERIFY" 2>&1)"
RC=$?
set -e
assert_exit_zero_rc "test 4: happy path → exit 0" "$RC"
assert_contains_ci "test 4: stdout reports 'OK'" "aitask_skill_verify.sh: OK" "$OUT"
# Checked while the fixture exists: after cleanup a suite that wrote it into the
# live trees would look the same. The first assertion proves the lister sees it.
assert_eq "test 4: the fixture is in the scratch checkout, on 4 surfaces" "4" \
    "$(fixture_paths "$ROOT" "$TEST_SKILL_PREFIX" | wc -l | tr -d ' ')"
assert_eq "test 4: the live skill trees hold no fixture of this run" "$LIVE_BEFORE" \
    "$(fixture_state "$PROJECT_DIR" "$TEST_SKILL_PREFIX")"

# --- Test 4b (t1325): the OpenCode skill-dir surface is load-bearing ---
# Negative control for Test 4: starting from the passing 4-surface fixture,
# remove ONLY .opencode/skills/<skill>/SKILL.md — the exact shape of the
# aitask-trail gap (t1317) — and require the verifier to fail naming it. Without
# this, "all 4 surfaces" could regress to 3 and Test 4 would still be green.
# Restore is a re-write of just that stub, never a git checkout.
rm -f ".opencode/skills/$SK_GOOD/SKILL.md"
assert_file_not_exists "test 4b: mutation is real (skill-dir stub removed)" \
    ".opencode/skills/$SK_GOOD/SKILL.md"

set +e
OUT="$("$VERIFY" 2>&1)"
RC=$?
set -e
assert_exit_nonzero_rc "test 4b: missing opencode skill-dir stub → exit non-zero" "$RC"
assert_contains_ci "test 4b: STUB_FAIL names the opencode-skill surface" \
    ".opencode/skills/$SK_GOOD/SKILL.md: missing stub for opencode-skill" "$OUT"

# Restore only the mutated stub, then re-assert the fixture is clean again — a
# failing control must not be explainable by a fixture broken some other way.
_write_canonical_stubs "$SK_GOOD"
set +e
OUT="$("$VERIFY" 2>&1)"
RC=$?
set -e
assert_exit_zero_rc "test 4b: post-restore → exit 0 again" "$RC"

reset_fixtures

# --- Test 5: stub missing resolver call → STUB_FAIL: missing resolver call ---

SK_NORES="${TEST_SKILL_PREFIX}nores"
_write_clean_j2 "$SK_NORES"
_write_canonical_stubs "$SK_NORES"
# Strip the resolver call from the Claude stub.
cat > ".claude/skills/$SK_NORES/SKILL.md" <<EOF
---
name: $SK_NORES
description: stub for test (no resolver)
---
2. ./.aitask-scripts/aitask_skill_render.sh $SK_NORES --profile <profile> --agent claude
3. Read .claude/skills/$SK_NORES-<profile>-/SKILL.md
EOF

set +e
OUT="$("$VERIFY" 2>&1)"
RC=$?
set -e
assert_exit_nonzero_rc "test 5: missing resolver call → exit non-zero" "$RC"
assert_contains_ci "test 5: STUB_FAIL names missing resolver call" "missing resolver call" "$OUT"

reset_fixtures

# --- Test 6: stub missing render call → STUB_FAIL: missing render call ---

SK_NOREN="${TEST_SKILL_PREFIX}noren"
_write_clean_j2 "$SK_NOREN"
_write_canonical_stubs "$SK_NOREN"
cat > ".claude/skills/$SK_NOREN/SKILL.md" <<EOF
---
name: $SK_NOREN
description: stub for test (no render)
---
1. ./.aitask-scripts/aitask_skill_resolve_profile.sh $SK_NOREN
3. Read .claude/skills/$SK_NOREN-<profile>-/SKILL.md
EOF

set +e
OUT="$("$VERIFY" 2>&1)"
RC=$?
set -e
assert_exit_nonzero_rc "test 6: missing render call → exit non-zero" "$RC"
assert_contains_ci "test 6: STUB_FAIL names missing render call" "missing render call" "$OUT"

reset_fixtures

# --- Test 7: stub missing trailing-hyphen Read path → STUB_FAIL: missing trailing-hyphen Read path ---

SK_NOREAD="${TEST_SKILL_PREFIX}noread"
_write_clean_j2 "$SK_NOREAD"
_write_canonical_stubs "$SK_NOREAD"
cat > ".claude/skills/$SK_NOREAD/SKILL.md" <<EOF
---
name: $SK_NOREAD
description: stub for test (no trailing-hyphen Read path)
---
1. ./.aitask-scripts/aitask_skill_resolve_profile.sh $SK_NOREAD
2. ./.aitask-scripts/aitask_skill_render.sh $SK_NOREAD --profile <profile> --agent claude
3. Read .claude/skills/$SK_NOREAD/SKILL.md
EOF

set +e
OUT="$("$VERIFY" 2>&1)"
RC=$?
set -e
assert_exit_nonzero_rc "test 7: missing Read path → exit non-zero" "$RC"
assert_contains_ci "test 7: STUB_FAIL names missing trailing-hyphen Read path" "missing trailing-hyphen Read path" "$OUT"

reset_fixtures

# --- Test 8 (t894): prerender_for_headless skill with no committed prerender
#     → PRERENDER_FAIL. Exercises the generalized headless-prerender check:
#     the `headless: true` profile (real `remote`) × the `prerender_for_headless`
#     j2-frontmatter marker discover a (skill, profile, agent) triple whose
#     committed prerender is absent. ---

SK_PRERENDER="${TEST_SKILL_PREFIX}prerender"
mkdir -p ".claude/skills/$SK_PRERENDER"
cat > ".claude/skills/$SK_PRERENDER/SKILL.md.j2" <<'EOF'
---
name: scratch-prerender
description: scratch headless prerender skill for t894 test
prerender_for_headless: true
---
# Smoke template for {{ profile.name }} ({{ agent }})
EOF
# Canonical stubs so STUB_FAIL noise doesn't drown the PRERENDER_FAIL we assert.
_write_canonical_stubs "$SK_PRERENDER"

set +e
OUT="$("$VERIFY" 2>&1)"
RC=$?
set -e
assert_exit_nonzero_rc "test 8: prerender marker + missing committed prerender → exit non-zero" "$RC"
assert_contains_ci "test 8: PRERENDER_FAIL names the scratch skill" "PRERENDER_FAIL: .claude/skills/$SK_PRERENDER-remote-" "$OUT"
# t2430: a missing committed entry point is a freshness failure, never a reason
# to call the real committed prerenders orphans.
assert_not_contains "test 8: no PRERENDER_ORPHAN alongside a missing entry point" "PRERENDER_ORPHAN" "$OUT"

reset_fixtures

# --- Test 9 (t2430): skill_template.py walk-targets — read-only closure target
#     list, repo-relative, the input of the verifier's orphan guard. ---

TPL_PY="$ROOT/.aitask-scripts/lib/skill_template.py"
set +e
OUT="$("$PYTHON" "$TPL_PY" walk-targets .claude/skills/aitask-pickrem/SKILL.md.j2 \
    aitasks/metadata/profiles/remote.yaml claude "$ROOT" 2>&1)"
RC=$?
set -e
assert_exit_zero_rc "test 9: walk-targets on the real pickrem closure → exit 0" "$RC"
assert_contains "test 9: lists the entry target" ".claude/skills/aitask-pickrem-remote-/SKILL.md" "$OUT"
assert_contains "test 9: lists a transitive closure target" ".claude/skills/task-workflow-remote-/SKILL.md" "$OUT"
assert_not_contains_re "test 9: paths are repo-relative" "^/" "$OUT"
set +e
"$PYTHON" "$TPL_PY" walk-targets .claude/skills/aitask-pickrem/SKILL.md.j2 \
    aitasks/metadata/profiles/remote.yaml no_such_agent "$ROOT" >/dev/null 2>&1
RC=$?
set -e
assert_eq "test 9: unknown agent → exit 2" "2" "$RC"

# --- Test 10: helper whitelist touchpoints — exactly one entry per file ---
# Read from the live checkout: the scratch copy does not carry all of them.

declare -a WHITELIST_FILES=(
    ".claude/settings.local.json"
    ".codex/rules/default.rules"
    "seed/claude_settings.local.json"
    "seed/codex_rules.default.rules"
    "seed/opencode_config.seed.json"
)
for f in "${WHITELIST_FILES[@]}"; do
    count=$(grep -c "aitask_skill_verify" "$PROJECT_DIR/$f" 2>/dev/null || echo 0)
    assert_eq "test 10: $f has exactly 1 aitask_skill_verify entry" "1" "$count"
done

# --- Summary ---

echo
echo "PASS: $PASS, FAIL: $FAIL, TOTAL: $TOTAL"
[[ $FAIL -eq 0 ]]
