#!/usr/bin/env bash
# test_codeagent.sh - Tests for aitask_codeagent.sh
#
# Default-resolution expectations are DERIVED from seed/codeagent_config.json —
# the file the fixture installs as the project config — and checked against an
# injected sentinel DEFAULT_AGENT_STRING (the t1318 idiom, adopted here by
# t1865). They are never pinned to a literal model name, which is what would
# leave this file red after every promotion of the shipped defaults.
#
# Negative control — prove the derived assertions are not vacuous:
#     AIT_CODEAGENT_FIXTURE_OMIT_OPS=pick bash tests/test_codeagent.sh   # MUST fail
#
# Run: bash tests/test_codeagent.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

# shellcheck source=lib/test_scaffold.sh
. "$PROJECT_DIR/tests/lib/test_scaffold.sh"

PASS=0
FAIL=0
TOTAL=0

# --- Test helpers ---

# Shared assertion helpers (see tests/lib/asserts.sh)
. "$PROJECT_DIR/tests/lib/asserts.sh"
# Derived-default helpers (see tests/lib/codeagent_defaults.sh) — MUST be
# sourced after asserts.sh.
. "$PROJECT_DIR/tests/lib/codeagent_defaults.sh"





# --- Test environment setup ---

setup_test_env() {
    local tmpdir
    tmpdir="$(mktemp -d)"

    # Create minimal project structure
    mkdir -p "$tmpdir/aitasks/metadata"
    setup_fake_aitask_repo "$tmpdir"

    # Copy required scripts
    cp "$PROJECT_DIR/.aitask-scripts/aitask_codeagent.sh" "$tmpdir/.aitask-scripts/"
    cp "$PROJECT_DIR/.aitask-scripts/lib/task_utils.sh" "$tmpdir/.aitask-scripts/lib/"
    cp "$PROJECT_DIR/.aitask-scripts/lib/archive_utils.sh" "$tmpdir/.aitask-scripts/lib/"
    cp "$PROJECT_DIR/.aitask-scripts/lib/agent_string.sh" "$tmpdir/.aitask-scripts/lib/"
    # Lazily sourced by a real (non-dry-run) invoke just before exec (t1689).
    cp "$PROJECT_DIR/.aitask-scripts/lib/spawn_path.sh" "$tmpdir/.aitask-scripts/lib/"
    chmod +x "$tmpdir/.aitask-scripts/aitask_codeagent.sh"

    # Metadata fixture via the shared helper. It copies every models_*.json plus
    # project_config.yaml from the live metadata dir and installs the SEED
    # config as codeagent_config.json — the identical file set this used to copy
    # by hand. Going through the helper additionally brings the
    # AIT_CODEAGENT_FIXTURE_OMIT_OPS seam, which is the negative control for the
    # derived default assertions (see the header).
    codeagent_fixture_metadata "$tmpdir/aitasks/metadata" \
        "$PROJECT_DIR/seed/codeagent_config.json"

    # Initialize git repo (task_utils.sh needs it)
    (cd "$tmpdir" && git init --quiet && git config user.email "test@test.com" && git config user.name "Test")

    echo "$tmpdir"
}

cleanup_test_env() {
    [[ -n "${1:-}" && -d "$1" ]] && rm -rf "$1"
}

# --- Check prerequisites ---

if ! command -v jq &>/dev/null; then
    echo "SKIP: jq is required for these tests"
    exit 0
fi

# --- Tests ---

echo "=== test_codeagent.sh ==="
echo ""

# Test 1: Syntax check
echo "--- Test 1: Syntax check ---"
assert_exit_zero "bash -n syntax check" bash -n "$PROJECT_DIR/.aitask-scripts/aitask_codeagent.sh"

# Setup test environment
TMPDIR_TEST="$(setup_test_env)"
CODEAGENT="$TMPDIR_TEST/.aitask-scripts/aitask_codeagent.sh"

# Test 2: list-agents outputs all 3 agents
echo "--- Test 2: list-agents ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" list-agents 2>&1)
assert_contains_ci "list-agents shows claudecode" "AGENT:claudecode" "$output"
assert_contains_ci "list-agents shows codex" "AGENT:codex" "$output"
assert_contains_ci "list-agents shows opencode" "AGENT:opencode" "$output"

# Test 3: list-models claudecode shows expected models
echo "--- Test 3: list-models claudecode ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" list-models claudecode 2>&1)
assert_contains_ci "list-models shows opus4_6" "MODEL:opus4_6" "$output"
assert_contains_ci "list-models shows sonnet4_6" "MODEL:sonnet4_6" "$output"
assert_contains_ci "list-models shows haiku4_5" "MODEL:haiku4_5" "$output"
assert_contains_ci "list-models shows opus4_7" "MODEL:opus4_7" "$output"
assert_contains_ci "list-models shows opus4_7_1m" "MODEL:opus4_7_1m" "$output"
assert_contains_ci "list-models shows cli_id" "CLI_ID:claude-opus-4-6" "$output"
assert_contains_ci "list-models shows notes" "NOTES:" "$output"
assert_contains_ci "list-models shows verified" "VERIFIED:" "$output"

# Test 3b: list-models codex shows GPT-5.6 models
echo "--- Test 3b: list-models codex GPT-5.6 ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" list-models codex 2>&1)
assert_contains_ci "list-models codex shows gpt5_6_sol" "MODEL:gpt5_6_sol" "$output"
assert_contains_ci "list-models codex shows gpt-5.6-sol cli_id" "CLI_ID:gpt-5.6-sol" "$output"

# Test 4: list-models with invalid agent
echo "--- Test 4: list-models invalid agent ---"
assert_exit_nonzero "list-models with invalid agent" bash -c "cd '$TMPDIR_TEST' && bash '$CODEAGENT' list-models notanagent"

# Test 4b: list-models STATS reads the bucketed all_time stats (t2200).
# Synthetic fixture: the month bucket differs from all_time on purpose, so the
# line pins WHICH bucket is read, not only that one is. The flat model keeps the
# pre-bucket {runs, score_sum} shape, still accepted as a fallback.
echo "--- Test 4b: list-models STATS from bucketed verifiedstats ---"
STATS_ENV="$(setup_test_env)"
cat > "$STATS_ENV/aitasks/metadata/models_claudecode.json" <<'EOF'
{
  "models": [
    {"name": "bucketed", "cli_id": "b-1", "notes": "n", "verified": {"pick": 95},
     "verifiedstats": {"pick": {"all_time": {"runs": 4, "score_sum": 380},
                                "month": {"period": "2026-11", "runs": 1, "score_sum": 100}}}},
    {"name": "flat", "cli_id": "f-1", "notes": "n", "verified": {"pick": 75},
     "verifiedstats": {"pick": {"runs": 2, "score_sum": 150}}},
    {"name": "mixed", "cli_id": "m-1", "notes": "n", "verified": {},
     "verifiedstats": {"pick": {"all_time": {"runs": 4, "score_sum": 380}},
                       "wrap": {"runs": 1, "score_sum": 80}}},
    {"name": "nostats", "cli_id": "n-1", "notes": "n", "verified": {}}
  ]
}
EOF
output=$(cd "$STATS_ENV" && bash "$STATS_ENV/.aitask-scripts/aitask_codeagent.sh" list-models claudecode 2>&1)
stats_after() { printf '%s\n' "$output" | grep -A1 "^MODEL:$1 " | sed -n 2p; }
assert_eq "bucketed model reads all_time, not month" \
    "STATS:pick(runs 4, avg 95)" "$(stats_after bucketed)"
assert_eq "flat (pre-bucket) model still reads runs/score_sum" \
    "STATS:pick(runs 2, avg 75)" "$(stats_after flat)"
assert_eq "bucketed and flat ops on one model" \
    "STATS:pick(runs 4, avg 95),wrap(runs 1, avg 80)" "$(stats_after mixed)"
assert_not_contains "no model with stats reports zero runs" "runs 0" "$output"
assert_eq "model without verifiedstats prints no STATS line" \
    "" "$(stats_after nostats | grep '^STATS:' || true)"
# VERIFIED is the effective score (t1912_2): a skill with runs shows its
# all_time average even when the registry prior lacks it. Writers never produce
# such a row; this pins the deliberate change from the old raw-prior headline.
assert_contains "effective VERIFIED fills skills the prior lacks" \
    "MODEL:mixed CLI_ID:m-1 STATUS:active NOTES:n VERIFIED:pick=95,wrap=80" "$output"
unset -f stats_after
cleanup_test_env "$STATS_ENV"

# Test 4c: list-models reads the effective counters through the stats store
# overlay (t1912_2): the file's counters plus the local aitask-stats branch's,
# or the branch's alone once the agent is migrated. The registry prior
# (verified.pick = 95) differs from the effective average, so the headline must
# follow verifiedstats, not the frozen prior.
echo "--- Test 4c: list-models effective stats from the aitask-stats branch ---"
BR_ENV="$(setup_test_env)"
cp "$PROJECT_DIR/.aitask-scripts/aitask_model_stats.py" "$BR_ENV/.aitask-scripts/"
copy_lib_py_closure "$BR_ENV" model_stats_store
BR_PY="$(command -v python3)"
assert_exit_zero "stats CLI imports in the scaffold (closure complete)" \
    "$BR_PY" "$BR_ENV/.aitask-scripts/aitask_model_stats.py" overlay --help
cat > "$BR_ENV/aitasks/metadata/models_claudecode.json" <<'EOF'
{
  "models": [
    {"name": "bucketed", "cli_id": "b-1", "notes": "n", "verified": {"pick": 95, "explore": 70},
     "verifiedstats": {"pick": {"all_time": {"runs": 4, "score_sum": 380}}}},
    {"name": "flat", "cli_id": "f-1", "notes": "n", "verified": {"pick": 75},
     "verifiedstats": {"pick": {"runs": 2, "score_sum": 150}}}
  ]
}
EOF
for _ in 1 2; do   # two runs at score 2 (40 each): (380 + 80) / 6 = 76.67 -> 77
    "$BR_PY" "$BR_ENV/.aitask-scripts/aitask_model_stats.py" record-verified --root "$BR_ENV" \
        --agent claudecode --model bucketed --skill pick --score 2 --date 2026-11-04 >/dev/null
done
br_line() { printf '%s\n' "$br_out" | grep -A1 "^MODEL:$1 " | sed -n "$2p"; }
br_out=$(cd "$BR_ENV" && bash "$BR_ENV/.aitask-scripts/aitask_codeagent.sh" list-models claudecode 2>&1)
assert_eq "STATS sums the file and the branch" "STATS:pick(runs 6, avg 77)" "$(br_line bucketed 2)"
assert_eq "VERIFIED headline is the effective average; a prior without runs keeps its place" \
    "MODEL:bucketed CLI_ID:b-1 STATUS:active NOTES:n VERIFIED:pick=77,explore=70" "$(br_line bucketed 1)"
assert_eq "a row the branch does not know is unchanged" "STATS:pick(runs 2, avg 75)" "$(br_line flat 2)"
assert_not_contains "no overlay warning on a healthy store" "overlay failed" "$br_out"
# Migration marker => the branch alone.
br_tip=$(git -C "$BR_ENV" rev-parse refs/heads/aitask-stats)
br_blob=$(printf '{}\n' | git -C "$BR_ENV" hash-object -w --stdin)
br_idx="$BR_ENV/.git/mark.index"
GIT_INDEX_FILE="$br_idx" git -C "$BR_ENV" read-tree "$br_tip^{tree}"
GIT_INDEX_FILE="$br_idx" git -C "$BR_ENV" update-index --add \
    --cacheinfo "100644,$br_blob,migrations/claudecode.json"
br_tree=$(GIT_INDEX_FILE="$br_idx" git -C "$BR_ENV" write-tree)
rm -f "$br_idx"
br_commit=$(git -C "$BR_ENV" commit-tree "$br_tree" -p "$br_tip" -m marker)
git -C "$BR_ENV" update-ref refs/heads/aitask-stats "$br_commit" "$br_tip"
br_out=$(cd "$BR_ENV" && bash "$BR_ENV/.aitask-scripts/aitask_codeagent.sh" list-models claudecode 2>&1)
assert_eq "marker: STATS is the branch alone" "STATS:pick(runs 2, avg 40)" "$(br_line bucketed 2)"
assert_eq "marker: VERIFIED follows the branch average" \
    "MODEL:bucketed CLI_ID:b-1 STATUS:active NOTES:n VERIFIED:pick=40,explore=70" "$(br_line bucketed 1)"
assert_eq "marker: a row without branch counters falls back to its prior" \
    "MODEL:flat CLI_ID:f-1 STATUS:active NOTES:n VERIFIED:pick=75" \
    "$(printf '%s\n' "$br_out" | grep '^MODEL:flat ')"
assert_eq "marker: that row prints no STATS line" "" "$(br_line flat 2 | grep '^STATS:' || true)"
# A broken CLI falls back to the raw file, with a warning.
printf '#!/usr/bin/env python3\nimport sys; print("STATS_ERROR:boom"); sys.exit(1)\n' \
    > "$BR_ENV/.aitask-scripts/aitask_model_stats.py"
br_out=$(cd "$BR_ENV" && bash "$BR_ENV/.aitask-scripts/aitask_codeagent.sh" list-models claudecode 2>&1)
assert_contains "a failing overlay warns" "model-stats overlay failed for 'claudecode'" "$br_out"
assert_eq "a failing overlay shows the file's counters" "STATS:pick(runs 4, avg 95)" "$(br_line bucketed 2)"
unset -f br_line
cleanup_test_env "$BR_ENV"

# Test 5: resolve pick returns the SEEDED default — derived, never pinned.
# The fixture installs seed/codeagent_config.json as the project config, so that
# file is what these resolutions read.
echo "--- Test 5: resolve pick ---"
seed_cfg="$PROJECT_DIR/seed/codeagent_config.json"
seeded_pick=$(codeagent_config_default pick "$seed_cfg")
assert_exit_zero "seed config declares a pick default" test -n "$seeded_pick"
# Registered but not the seeded value: injecting it as DEFAULT_AGENT_STRING is
# what distinguishes "read the config" from "fell through to the hardcoded
# default", which are otherwise indistinguishable whenever the two agree.
sentinel=$(codeagent_sentinel_excluding "$TMPDIR_TEST/aitasks/metadata" "$seeded_pick")
assert_exit_zero "a sentinel agent string is available" test -n "$sentinel"

output=$(cd "$TMPDIR_TEST" && DEFAULT_AGENT_STRING="$sentinel" bash "$CODEAGENT" resolve pick 2>&1)
# assert_eq on an exactly-extracted field, never assert_contains_ci: substring
# matching lets a prefix (opus5) match a longer registered name (opus5_1m,
# opus5_5), which is precisely the confusion this suite must not have.
assert_eq "resolve pick matches the seeded default" \
    "$seeded_pick" "$(codeagent_resolve_field AGENT_STRING "$output")"
assert_eq "resolve pick reports the agent" \
    "${seeded_pick%%/*}" "$(codeagent_resolve_field AGENT "$output")"
assert_eq "resolve pick reports the model" \
    "${seeded_pick#*/}" "$(codeagent_resolve_field MODEL "$output")"
# Reused by Tests 11 / 11a below, so the composed command line is cross-checked
# against the resolver rather than against a literal cli_id.
seeded_cli_id=$(codeagent_resolve_field CLI_ID "$output")
assert_exit_zero "resolve pick reports a cli_id" test -n "$seeded_cli_id"

# Test 6: resolve with --agent-string override
echo "--- Test 6: resolve with --agent-string override ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string codex/gpt5_4 resolve pick 2>&1)
assert_contains_ci "override agent string" "AGENT_STRING:codex/gpt5_4" "$output"
assert_contains_ci "override resolves codex" "AGENT:codex" "$output"

# Test 7: resolve with local config overrides project config
echo "--- Test 7: resolve with local config ---"
cat > "$TMPDIR_TEST/aitasks/metadata/codeagent_config.local.json" << 'LOCALEOF'
{
  "defaults": {
    "pick": "codex/gpt5_4"
  }
}
LOCALEOF
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" resolve pick 2>&1)
assert_contains_ci "local config overrides project config" "AGENT_STRING:codex/gpt5_4" "$output"
# Clean up local config
rm "$TMPDIR_TEST/aitasks/metadata/codeagent_config.local.json"

# Test 8: check valid agent string (claude should be in PATH on dev machines)
echo "--- Test 8: check valid agent string ---"
if command -v claude &>/dev/null; then
    output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" check "claudecode/sonnet4_6" 2>&1)
    assert_contains_ci "check shows OK" "OK" "$output"
else
    # claude not in PATH - check should fail with binary-not-found, not format error
    output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" check "claudecode/sonnet4_6" 2>&1) || true
    assert_contains_ci "check reports binary not found" "not found" "$output"
    TOTAL=$((TOTAL + 1))
    PASS=$((PASS + 1))  # This is expected behavior
fi

# Test 9: check with invalid format
echo "--- Test 9: check invalid format ---"
assert_exit_nonzero "check rejects invalid format" bash -c "cd '$TMPDIR_TEST' && bash '$CODEAGENT' check 'not-valid-format'"
assert_exit_nonzero "check rejects dots in model" bash -c "cd '$TMPDIR_TEST' && bash '$CODEAGENT' check 'claudecode/sonnet4.6'"

# Test 10: check with unknown model
echo "--- Test 10: check unknown model ---"
assert_exit_nonzero "check rejects unknown model" bash -c "cd '$TMPDIR_TEST' && bash '$CODEAGENT' check 'claudecode/nonexistent_model'"

# Test 11: --dry-run invoke
echo "--- Test 11: --dry-run invoke ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --dry-run invoke pick 42 2>&1)
assert_contains_ci "dry-run starts with DRY_RUN:" "DRY_RUN:" "$output"
assert_contains_ci "dry-run contains claude" "claude" "$output"
assert_contains "dry-run uses the resolved default model" "$seeded_cli_id" "$output"
assert_contains_ci "dry-run contains aitask-pick" "aitask-pick" "$output"
assert_contains_ci "dry-run contains task number" "42" "$output"
assert_not_contains_ci "plain dry-run carries no agent env" "AITASK_AGENT_STRING" "$output"

# Test 11a: --with-agent-env prefixes the export a real invoke performs (t1850)
echo "--- Test 11a: --with-agent-env dry-run ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --with-agent-env --dry-run invoke pick 42 2>&1)
assert_contains "agent-env dry-run prefixes env export" \
    "DRY_RUN: env AITASK_AGENT_STRING=$seeded_pick claude --model $seeded_cli_id" "$output"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --with-agent-env --agent-string codex/gpt5_4 --dry-run invoke pick 42 2>&1)
assert_contains "agent-env dry-run honors --agent-string" "DRY_RUN: env AITASK_AGENT_STRING=codex/gpt5_4 codex" "$output"

# Test 11a-2: the exported agent string is the one the command was BUILT from.
# A jq shim makes the per-user config answer opus5 on the first read and
# sonnet5 on every later one, i.e. the config "changes" mid-invocation. A second
# resolution for the env prefix would then pair `AITASK_AGENT_STRING=…sonnet5`
# with `claude --model claude-opus-5`, and the hook would record the wrong model.
echo "--- Test 11a-2: agent-env value cannot drift from the built command ---"
shim_dir="$TMPDIR_TEST/.jq_shim"
mkdir -p "$shim_dir"
real_jq="$(command -v jq)"
cat > "$shim_dir/jq" <<EOF
#!/usr/bin/env bash
for a in "\$@"; do
    if [[ "\$a" == *codeagent_config.local.json ]]; then
        n=\$(cat "$shim_dir/count" 2>/dev/null || echo 0)
        echo \$((n + 1)) > "$shim_dir/count"
        if [[ "\$n" -eq 0 ]]; then echo claudecode/opus5; else echo claudecode/sonnet5; fi
        exit 0
    fi
done
exec "$real_jq" "\$@"
EOF
chmod +x "$shim_dir/jq"
echo '{"defaults":{"pick":"claudecode/opus5"}}' > "$TMPDIR_TEST/aitasks/metadata/codeagent_config.local.json"
output=$(cd "$TMPDIR_TEST" && PATH="$shim_dir:$PATH" bash "$CODEAGENT" --with-agent-env --dry-run invoke pick 42 2>&1)
# Control: the shim really does answer differently on a later read, so the
# assertions below would catch a second resolution.
control=$(cd "$TMPDIR_TEST" && PATH="$shim_dir:$PATH" bash "$CODEAGENT" resolve pick 2>&1)
rm -f "$TMPDIR_TEST/aitasks/metadata/codeagent_config.local.json"
assert_contains "shim switches its answer on a later read (control)" "AGENT_STRING:claudecode/sonnet5" "$control"
assert_contains "env value matches the launched model" "DRY_RUN: env AITASK_AGENT_STRING=claudecode/opus5 claude --model claude-opus-5" "$output"
assert_not_contains "no second resolution leaks into the env" "sonnet5" "$output"

# Test 11b: Codex pick launches directly in Codex default mode
echo "--- Test 11b: Codex pick dry-run stays direct ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string codex/gpt5_4 --dry-run invoke pick 42 2>&1)
assert_not_contains_ci "codex pick bypasses plan helper" "aitask_codex_plan_invoke" "$output"
assert_contains_ci "codex pick dry-run contains aitask-pick" "aitask-pick" "$output"
assert_contains_ci "codex pick dry-run contains task number" "42" "$output"
assert_contains_ci "codex pick dry-run contains codex binary" "codex" "$output"
assert_contains_ci "codex pick dry-run contains codex model" "gpt-5.4" "$output"

# Test 11c: Codex explore also launches directly in Codex default mode
echo "--- Test 11c: Codex explore dry-run stays direct ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string codex/gpt5_4 --dry-run invoke explore 2>&1)
assert_not_contains_ci "codex explore bypasses plan helper" "aitask_codex_plan_invoke" "$output"
assert_contains_ci "codex explore dry-run contains aitask-explore" "aitask-explore" "$output"

# Test 11c2: Codex analysis skills (qa, explain) launch directly in default mode
echo "--- Test 11c2: Codex qa/explain dry-runs stay direct ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string codex/gpt5_4 --dry-run invoke explain src/main.py 2>&1)
assert_not_contains_ci "codex explain bypasses plan helper" "aitask_codex_plan_invoke" "$output"
assert_contains_ci "codex explain dry-run contains aitask-explain" "aitask-explain" "$output"
assert_contains_ci "codex explain dry-run contains path" "src/main.py" "$output"
assert_contains_ci "codex explain dry-run contains codex binary" "codex" "$output"

output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string codex/gpt5_4 --dry-run invoke qa 42 2>&1)
assert_not_contains_ci "codex qa bypasses plan helper" "aitask_codex_plan_invoke" "$output"
assert_contains_ci "codex qa dry-run contains aitask-qa" "aitask-qa" "$output"
assert_contains_ci "codex qa dry-run contains task number" "42" "$output"
assert_contains_ci "codex qa dry-run contains codex binary" "codex" "$output"

# Test 11d: Codex passthrough operations stay direct
echo "--- Test 11d: Codex passthrough dry-runs stay direct ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string codex/gpt5_4 --dry-run invoke raw hello 2>&1)
assert_not_contains_ci "codex raw bypasses plan helper" "aitask_codex_plan_invoke" "$output"
assert_contains_ci "codex raw stays direct" "codex" "$output"
assert_contains_ci "codex raw keeps raw argument" "hello" "$output"

output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string codex/gpt5_4 --dry-run invoke batch-review review-me 2>&1)
assert_not_contains_ci "codex batch-review bypasses plan helper" "aitask_codex_plan_invoke" "$output"
assert_contains_ci "codex batch-review stays direct" "codex" "$output"
assert_contains_ci "codex batch-review keeps argument" "review-me" "$output"

# Test 11d2: text-composed skill launches reject argv elements that cannot be
# represented after flattening. Passthrough operations continue to preserve
# whitespace-bearing and empty argv elements.
echo "--- Test 11d2: skill composer argument validation ---"
skill_operations=(pick explain qa shadow learn work-report trail discuss)
for operation in "${skill_operations[@]}"; do
    assert_exit_nonzero "$operation rejects whitespace-bearing argv" \
        bash -c "cd '$TMPDIR_TEST' && bash '$CODEAGENT' --dry-run invoke '$operation' 'two words'"
    output=$(cd "$TMPDIR_TEST" || exit 1 && bash "$CODEAGENT" --dry-run invoke "$operation" "two words" 2>&1 || true)
    assert_contains_ci "$operation whitespace refusal names cause" "argument contains whitespace" "$output"
    assert_not_contains_ci "$operation whitespace refusal emits no dry-run" "DRY_RUN:" "$output"

    assert_exit_nonzero "$operation rejects empty argv" \
        bash -c "cd '$TMPDIR_TEST' && bash '$CODEAGENT' --dry-run invoke '$operation' ''"
    output=$(cd "$TMPDIR_TEST" || exit 1 && bash "$CODEAGENT" --dry-run invoke "$operation" "" 2>&1 || true)
    assert_contains_ci "$operation empty refusal names cause" "argument is empty" "$output"
    assert_not_contains_ci "$operation empty refusal emits no dry-run" "DRY_RUN:" "$output"
done

assert_exit_zero "whitespace-free skill argv still composes" \
    bash -c "cd '$TMPDIR_TEST' && bash '$CODEAGENT' --dry-run invoke pick 42"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string codex/gpt5_4 --dry-run invoke raw "two words" "" 2>&1)
assert_contains_ci "raw preserves whitespace-bearing argv" 'two\ words' "$output"
assert_contains_ci "raw preserves empty argv" "''" "$output"

# Test 11d3: every existing Codex skill-composer arm emits its expected prompt.
echo "--- Test 11d3: Codex skill composer matrix ---"
codex_operations=(pick explain qa shadow learn work-report trail discuss)
codex_skills=(aitask-pick aitask-explain aitask-qa aitask-shadow aitask-learn-skill aitask-work-report aitask-trail aitask-brainstorm-discuss)
for index in "${!codex_operations[@]}"; do
    operation="${codex_operations[$index]}"
    expected_skill="${codex_skills[$index]}"
    output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string codex/gpt5_4 --dry-run invoke "$operation" probe 2>&1)
    assert_contains_ci "codex $operation emits expected skill prompt" "\$$expected_skill" "$output"
    assert_contains_ci "codex $operation keeps representative argv" "probe" "$output"
done

# Test 11d5: sitrep composes the argument-less /aitask-sitrep prompt on every
# agent (t2175_4 Claude Code, t2199 Codex and OpenCode). It takes no arguments,
# so a stray argv element is never carried into the prompt.
echo "--- Test 11d5: sitrep composes the argument-less prompt on every agent ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string claudecode/opus5 --dry-run invoke sitrep 2>&1)
assert_contains_ci "claudecode sitrep composes the skill prompt" "/aitask-sitrep" "$output"
assert_contains_ci "claudecode sitrep is a dry run" "DRY_RUN:" "$output"

assert_exit_zero "codex sitrep composes" \
    bash -c "cd '$TMPDIR_TEST' && bash '$CODEAGENT' --agent-string codex/gpt5_4 --dry-run invoke sitrep probe"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string codex/gpt5_4 --dry-run invoke sitrep probe 2>&1)
assert_contains_ci "codex sitrep is a dry run" "DRY_RUN:" "$output"
assert_contains_ci "codex sitrep emits the composer prompt" "\$aitask-sitrep" "$output"
assert_not_contains_ci "codex sitrep carries no argument" "probe" "$output"
assert_not_contains_ci "codex sitrep is no longer refused" "not yet supported" "$output"

assert_exit_zero "opencode sitrep composes" \
    bash -c "cd '$TMPDIR_TEST' && bash '$CODEAGENT' --agent-string opencode/openai_gpt_5_4 --dry-run invoke sitrep probe"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string opencode/openai_gpt_5_4 --dry-run invoke sitrep probe 2>&1)
assert_contains_ci "opencode sitrep is a dry run" "DRY_RUN:" "$output"
assert_contains_ci "opencode sitrep passes the slash prompt" "--prompt /aitask-sitrep" "$output"
assert_not_contains_ci "opencode sitrep carries no argument" "probe" "$output"

# Test 11e: every Codex launch carries the shared TUI overrides — no composer
# starfield (t1797) with animations otherwise ON so the Working timer ticks
# (t1944), and inline rather than alternate-screen mode (t1900, t1902) — for skill composers, explore, and the batch-review/raw passthroughs,
# placed right after the binary, with the composer prompt still the LAST argv
# element. Negative control: the other agents never receive them.
echo "--- Test 11e: Codex launches carry the shared TUI overrides ---"
CODEX_OVERRIDE_PREFIX="codex -c tui.animations=true -c tui.whimsy=false -c tui.effects.starfield=false -c tui.alternate_screen=never -m gpt-5.4"
dry_run_last_arg() {
    printf '%s\n' "$1" | python3 -c "
import shlex, sys
for line in sys.stdin:
    if line.startswith('DRY_RUN:'):
        print(shlex.split(line[len('DRY_RUN:'):])[-1])"
}
for operation in pick explain qa shadow learn work-report trail discuss explore batch-review raw; do
    if [[ "$operation" == "explore" ]]; then
        output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string codex/gpt5_4 --dry-run invoke "$operation" 2>&1)
    else
        output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string codex/gpt5_4 --dry-run invoke "$operation" probe 2>&1)
    fi
    assert_contains "codex $operation carries the overrides before the model flag" \
        "$CODEX_OVERRIDE_PREFIX" "$output"
    last_arg="$(dry_run_last_arg "$output")"
    case "$operation" in
        batch-review|raw)
            assert_eq "codex $operation keeps its passthrough argv last" "probe" "$last_arg" ;;
        *)
            assert_contains "codex $operation keeps the composer prompt last" "\$aitask-" "$last_arg" ;;
    esac
done
# The opencode model is derived from the fixture registry, never pinned: a
# refresh that marks a pinned entry unavailable made the launcher refuse it and
# aborted this whole file here (t1871). `|| true` keeps a refusal a recorded
# FAIL on the DRY_RUN: assertion instead of an abort under `set -e`.
opencode_active="$(codeagent_active_model "$TMPDIR_TEST/aitasks/metadata/models_opencode.json" || true)"
assert_exit_zero "fixture opencode registry has an active model" test -n "$opencode_active"
negative_agents=(claudecode/opus5)
[[ -n "$opencode_active" ]] && negative_agents+=("opencode/$opencode_active")
for agent_string in "${negative_agents[@]}"; do
    output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string "$agent_string" --dry-run invoke pick 42 2>&1) || true
    assert_contains "$agent_string pick still dry-runs" "DRY_RUN:" "$output"
    assert_not_contains "$agent_string pick carries no Codex TUI override" "tui.animations" "$output"
    assert_not_contains "$agent_string pick carries no Codex starfield override" "tui.whimsy" "$output"
    assert_not_contains "$agent_string pick carries no Codex effects override" "tui.effects" "$output"
done

# Test 11f: EVERY Codex launch runs inline (t1902; t1900 covered shadows only):
# each skill operation, explore, batch-review, raw and the frozen-agent restore
# form (`raw --resume-session`) carry -c tui.alternate_screen=never, while the
# composer prompt / passthrough argv stays last and `resume <sid>` stays the
# leading positional. No other agent's launch carries a Codex `tui.` override.
echo "--- Test 11f: every Codex launch carries -c tui.alternate_screen=never ---"
for operation in pick explain qa shadow learn work-report trail discuss explore batch-review raw; do
    if [[ "$operation" == "explore" ]]; then
        output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string codex/gpt5_4 --dry-run invoke "$operation" 2>&1)
    else
        output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string codex/gpt5_4 --dry-run invoke "$operation" probe 2>&1)
    fi
    assert_contains "codex $operation carries the inline override" \
        "-c tui.alternate_screen=never" "$output"
    last_arg="$(dry_run_last_arg "$output")"
    case "$operation" in
        batch-review|raw)
            assert_eq "codex $operation still ends with its passthrough argv" "probe" "$last_arg" ;;
        shadow)
            assert_contains "codex shadow still ends with its composer prompt" "\$aitask-shadow" "$last_arg" ;;
        *)
            assert_contains "codex $operation still ends with its composer prompt" "\$aitask-" "$last_arg" ;;
    esac
done
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string codex/gpt5_4 \
    --resume-session 0199a213-81c0-7800-8aa1-bbab2a035a53 --dry-run invoke raw 2>&1)
assert_contains "codex raw resume keeps resume <sid> leading, then the overrides" \
    "codex resume 0199a213-81c0-7800-8aa1-bbab2a035a53 -c tui.animations=true -c tui.whimsy=false -c tui.effects.starfield=false -c tui.alternate_screen=never -m gpt-5.4" "$output"
for agent_string in "${negative_agents[@]}"; do
    for operation in pick shadow; do
        output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string "$agent_string" --dry-run invoke "$operation" probe 2>&1) || true
        assert_contains "$agent_string $operation still dry-runs" "DRY_RUN:" "$output"
        assert_not_contains "$agent_string $operation carries no animation override" \
            "tui.animations" "$output"
        assert_not_contains "$agent_string $operation carries no starfield override" \
            "tui.effects.starfield" "$output"
        assert_not_contains "$agent_string $operation carries no alternate-screen override" \
            "tui.alternate_screen" "$output"
    done
done

# Test 11d4: a supported operation missing from the nested Codex composer case
# fails closed. Mutate only a separately copied fixture, validate that the
# symbol-anchored transform matched exactly once, then remove the probe copy.
echo "--- Test 11d4: Codex unwired operation fails closed ---"
CODEAGENT_UNWIRED="$TMPDIR_TEST/.aitask-scripts/aitask_codeagent_unwired.sh"
awk '
    /^SUPPORTED_OPERATIONS=\(/ {
        sub(/\(/, "(codex-unwired-probe ")
        matches++
    }
    { print }
    END { if (matches != 1) exit 1 }
' "$CODEAGENT" > "$CODEAGENT_UNWIRED"
chmod +x "$CODEAGENT_UNWIRED"
assert_exit_nonzero "codex refuses supported but unwired operation" \
    bash -c "cd '$TMPDIR_TEST' && bash '$CODEAGENT_UNWIRED' --agent-string codex/gpt5_4 --dry-run invoke codex-unwired-probe"
output=$(cd "$TMPDIR_TEST" || exit 1 && bash "$CODEAGENT_UNWIRED" --agent-string codex/gpt5_4 --dry-run invoke codex-unwired-probe 2>&1 || true)
assert_contains_ci "codex unwired refusal names operation" \
    "operation not wired into the codex composer: codex-unwired-probe" "$output"
assert_not_contains_ci "codex unwired refusal emits no dry-run" "DRY_RUN:" "$output"
rm -f "$CODEAGENT_UNWIRED"

# Test 11e: claudecode batch-review is interactive by default; --headless opts
# into headless --print (Claude Code bills print mode at a higher rate).
echo "--- Test 11e: claudecode batch-review --headless gating ---"
# Needles use the literal "--print" flag; the assert helpers guard grep with
# `--`, so a dash-prefixed needle is matched correctly (regression test for t920).
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string claudecode/opus4_8 --dry-run invoke batch-review review-me 2>&1)
assert_not_contains_ci "claudecode batch-review interactive by default (no --print)" "--print" "$output"
assert_contains_ci "claudecode batch-review keeps argument" "review-me" "$output"

output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string claudecode/opus4_8 --headless --dry-run invoke batch-review review-me 2>&1)
assert_contains_ci "claudecode --headless batch-review adds --print" "--print review-me" "$output"

# Test 12: coauthor-domain reads configured domain
echo "--- Test 12: coauthor-domain configured ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" coauthor-domain 2>&1)
assert_contains_ci "coauthor-domain returns configured domain" "COAUTHOR_DOMAIN:aitasks.io" "$output"

# Test 13: coauthor-domain falls back when field is missing
echo "--- Test 13: coauthor-domain fallback on missing field ---"
cat > "$TMPDIR_TEST/aitasks/metadata/project_config.yaml" << 'YAMLEOF'
verify_build:
YAMLEOF
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" coauthor-domain 2>&1)
assert_contains_ci "coauthor-domain falls back to default" "COAUTHOR_DOMAIN:aitasks.io" "$output"

# Test 14: coauthor-domain falls back on empty field
echo "--- Test 14: coauthor-domain fallback on empty field ---"
cat > "$TMPDIR_TEST/aitasks/metadata/project_config.yaml" << 'YAMLEOF'
codeagent_coauthor_domain:
verify_build:
YAMLEOF
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" coauthor-domain 2>&1)
assert_contains_ci "coauthor-domain empty field falls back" "COAUTHOR_DOMAIN:aitasks.io" "$output"

# Restore project config for remaining tests
cp "$PROJECT_DIR/aitasks/metadata/project_config.yaml" "$TMPDIR_TEST/aitasks/metadata/project_config.yaml"

# Test 15: coauthor returns Codex metadata
echo "--- Test 15: coauthor Codex metadata ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" coauthor codex/gpt5_4 2>&1)
assert_contains_ci "coauthor returns agent string" "AGENT_STRING:codex/gpt5_4" "$output"
assert_contains_ci "coauthor returns name" "AGENT_COAUTHOR_NAME:Codex/GPT5.4" "$output"
assert_contains_ci "coauthor returns email" "AGENT_COAUTHOR_EMAIL:codex@aitasks.io" "$output"
assert_contains_ci "coauthor returns trailer" "AGENT_COAUTHOR_TRAILER:Co-Authored-By: Codex/GPT5.4 <codex@aitasks.io>" "$output"

# Test 15b: coauthor returns Codex GPT-5.6 metadata
echo "--- Test 15b: coauthor Codex GPT-5.6 metadata ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" coauthor codex/gpt5_6_sol 2>&1)
assert_contains_ci "coauthor returns GPT-5.6 Sol name" "AGENT_COAUTHOR_NAME:Codex/GPT5.6-Sol" "$output"

# Test 16: coauthor uses configured custom domain
echo "--- Test 16: coauthor custom domain ---"
cat > "$TMPDIR_TEST/aitasks/metadata/project_config.yaml" << 'YAMLEOF'
codeagent_coauthor_domain: codex.example
verify_build:
YAMLEOF
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" coauthor codex/gpt5_3codex 2>&1)
assert_contains_ci "coauthor uses custom domain for email" "AGENT_COAUTHOR_EMAIL:codex@codex.example" "$output"
assert_contains_ci "coauthor uses model-aware trailer" "AGENT_COAUTHOR_TRAILER:Co-Authored-By: Codex/GPT5.3-Codex <codex@codex.example>" "$output"

# Test 17: coauthor falls back to raw model token when model is unknown
echo "--- Test 17: coauthor unknown model fallback ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" coauthor codex/custom_model 2>&1)
assert_contains_ci "coauthor falls back to raw model token" "AGENT_COAUTHOR_NAME:Codex/custom_model" "$output"

# Restore project config before Claude coauthor tests
cp "$PROJECT_DIR/aitasks/metadata/project_config.yaml" "$TMPDIR_TEST/aitasks/metadata/project_config.yaml"

# Test 18: coauthor returns Claude Code metadata
echo "--- Test 18: coauthor Claude Code metadata ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" coauthor claudecode/opus4_6 2>&1)
assert_contains_ci "coauthor returns agent string" "AGENT_STRING:claudecode/opus4_6" "$output"
assert_contains_ci "coauthor returns name" "AGENT_COAUTHOR_NAME:Claude Code/Opus 4.6" "$output"
assert_contains_ci "coauthor returns email" "AGENT_COAUTHOR_EMAIL:claudecode@aitasks.io" "$output"
assert_contains_ci "coauthor returns trailer" "AGENT_COAUTHOR_TRAILER:Co-Authored-By: Claude Code/Opus 4.6 <claudecode@aitasks.io>" "$output"

# Test 19: coauthor Claude Code uses configured custom domain
echo "--- Test 19: coauthor Claude Code custom domain ---"
cat > "$TMPDIR_TEST/aitasks/metadata/project_config.yaml" << 'YAMLEOF'
codeagent_coauthor_domain: claude.example
verify_build:
YAMLEOF
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" coauthor claudecode/sonnet4_6 2>&1)
assert_contains_ci "coauthor uses custom domain for email" "AGENT_COAUTHOR_EMAIL:claudecode@claude.example" "$output"
assert_contains_ci "coauthor uses model-aware trailer" "AGENT_COAUTHOR_TRAILER:Co-Authored-By: Claude Code/Sonnet 4.6 <claudecode@claude.example>" "$output"

# Test 20: coauthor Claude Code falls back to raw model token when unknown
echo "--- Test 20: coauthor Claude Code unknown model fallback ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" coauthor claudecode/unknown_model 2>&1)
assert_contains_ci "coauthor falls back to raw model token" "AGENT_COAUTHOR_NAME:Claude Code/unknown_model" "$output"

# Test 21: coauthor Claude Code handles haiku model with date suffix in cli_id
echo "--- Test 21: coauthor Claude Code haiku model ---"
cp "$PROJECT_DIR/aitasks/metadata/project_config.yaml" "$TMPDIR_TEST/aitasks/metadata/project_config.yaml"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" coauthor claudecode/haiku4_5 2>&1)
assert_contains_ci "coauthor strips date suffix from haiku" "AGENT_COAUTHOR_NAME:Claude Code/Haiku 4.5" "$output"

# Test 21b: coauthor Claude Code labels [1m] and major-only cli_ids (t1918).
# Exact-line asserts: a substring match would accept "Opus 5.5" for "Opus 5".
echo "--- Test 21b: coauthor Claude Code [1m] and major-only ids ---"
coauthor_name_line() {
    (cd "$TMPDIR_TEST" && bash "$CODEAGENT" coauthor "$1" 2>&1) \
        | grep '^AGENT_COAUTHOR_NAME:'
}
# No registry entry is a dated major-only id, so add two to the temp copy: they
# exercise the rule that tells an 8-digit date apart from a 1-2 digit minor.
claude_models="$TMPDIR_TEST/aitasks/metadata/models_claudecode.json"
cp "$claude_models" "$claude_models.bak"
jq '.models += [
      {"name": "t1918_opus5_dated", "cli_id": "claude-opus-5-20251001"},
      {"name": "t1918_opus5_dated_1m", "cli_id": "claude-opus-5-20251001[1m]"}
    ]' "$claude_models.bak" > "$claude_models"
assert_eq "coauthor drops [1m] from opus5_5_1m" "AGENT_COAUTHOR_NAME:Claude Code/Opus 5.5" "$(coauthor_name_line claudecode/opus5_5_1m)"
assert_eq "coauthor drops [1m] from sonnet5_5_1m" "AGENT_COAUTHOR_NAME:Claude Code/Sonnet 5.5" "$(coauthor_name_line claudecode/sonnet5_5_1m)"
assert_eq "coauthor drops [1m] from opus5_6_1m" "AGENT_COAUTHOR_NAME:Claude Code/Opus 5.6" "$(coauthor_name_line claudecode/opus5_6_1m)"
assert_eq "coauthor drops [1m] from sonnet5_6_1m" "AGENT_COAUTHOR_NAME:Claude Code/Sonnet 5.6" "$(coauthor_name_line claudecode/sonnet5_6_1m)"
assert_eq "coauthor labels major-only opus5" "AGENT_COAUTHOR_NAME:Claude Code/Opus 5" "$(coauthor_name_line claudecode/opus5)"
assert_eq "coauthor labels major-only opus5_1m" "AGENT_COAUTHOR_NAME:Claude Code/Opus 5" "$(coauthor_name_line claudecode/opus5_1m)"
assert_eq "coauthor reads 8 digits after a major as a date" "AGENT_COAUTHOR_NAME:Claude Code/Opus 5" "$(coauthor_name_line claudecode/t1918_opus5_dated)"
assert_eq "coauthor reads dated major-only [1m] id" "AGENT_COAUTHOR_NAME:Claude Code/Opus 5" "$(coauthor_name_line claudecode/t1918_opus5_dated_1m)"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" coauthor claudecode/opus5_5_1m 2>&1)
assert_eq "coauthor [1m] trailer" "AGENT_COAUTHOR_TRAILER:Co-Authored-By: Claude Code/Opus 5.5 <claudecode@aitasks.io>" "$(grep '^AGENT_COAUTHOR_TRAILER:' <<< "$output")"
mv "$claude_models.bak" "$claude_models"

# Test 22: coauthor returns OpenCode metadata (Claude model via opencode)
echo "--- Test 22: coauthor OpenCode metadata ---"
cp "$PROJECT_DIR/aitasks/metadata/project_config.yaml" "$TMPDIR_TEST/aitasks/metadata/project_config.yaml"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" coauthor opencode/opencode_claude_opus_4_6 2>&1)
assert_contains_ci "coauthor returns agent string" "AGENT_STRING:opencode/opencode_claude_opus_4_6" "$output"
assert_contains_ci "coauthor returns name" "AGENT_COAUTHOR_NAME:OpenCode/Claude Opus 4.6" "$output"
assert_contains_ci "coauthor returns email" "AGENT_COAUTHOR_EMAIL:opencode@aitasks.io" "$output"
assert_contains_ci "coauthor returns trailer" "AGENT_COAUTHOR_TRAILER:Co-Authored-By: OpenCode/Claude Opus 4.6 <opencode@aitasks.io>" "$output"

# Test 23: coauthor OpenCode uses configured custom domain
echo "--- Test 23: coauthor OpenCode custom domain ---"
cat > "$TMPDIR_TEST/aitasks/metadata/project_config.yaml" << 'YAMLEOF'
codeagent_coauthor_domain: opencode.example
verify_build:
YAMLEOF
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" coauthor opencode/opencode_gpt_5_4 2>&1)
assert_contains_ci "coauthor uses custom domain for email" "AGENT_COAUTHOR_EMAIL:opencode@opencode.example" "$output"
assert_contains_ci "coauthor uses model-aware trailer" "AGENT_COAUTHOR_TRAILER:Co-Authored-By: OpenCode/GPT 5.4 <opencode@opencode.example>" "$output"

# Test 24: coauthor OpenCode falls back to raw model token when unknown
echo "--- Test 24: coauthor OpenCode unknown model fallback ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" coauthor opencode/custom_model 2>&1)
assert_contains_ci "coauthor falls back to raw model token" "AGENT_COAUTHOR_NAME:OpenCode/custom_model" "$output"

# Test 25: coauthor OpenCode with GPT-style model (openai provider prefix)
echo "--- Test 25: coauthor OpenCode GPT model ---"
cp "$PROJECT_DIR/aitasks/metadata/project_config.yaml" "$TMPDIR_TEST/aitasks/metadata/project_config.yaml"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" coauthor opencode/openai_gpt_5_1_codex 2>&1)
assert_contains_ci "coauthor returns GPT name" "AGENT_COAUTHOR_NAME:OpenCode/GPT 5.1 Codex" "$output"

# Test 25b: coauthor OpenCode with GPT 5.4 openai provider entry
echo "--- Test 25b: coauthor OpenCode GPT 5.4 openai provider ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" coauthor opencode/openai_gpt_5_4 2>&1)
assert_contains_ci "coauthor returns GPT 5.4 name" "AGENT_COAUTHOR_NAME:OpenCode/GPT 5.4" "$output"

# Test 25c: coauthor OpenCode with GPT 5.6 openai provider
echo "--- Test 25c: coauthor OpenCode GPT 5.6 openai provider ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" coauthor opencode/openai_gpt_5_6_sol 2>&1)
assert_contains_ci "coauthor returns GPT 5.6 Sol name" "AGENT_COAUTHOR_NAME:OpenCode/GPT 5.6 Sol" "$output"

# Restore project config before help and remaining tests
cp "$PROJECT_DIR/aitasks/metadata/project_config.yaml" "$TMPDIR_TEST/aitasks/metadata/project_config.yaml"

# Test 27: --help shows usage
echo "--- Test 27: --help ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --help 2>&1)
assert_contains_ci "help shows Usage" "Usage:" "$output"
assert_contains_ci "help shows list-agents" "list-agents" "$output"
assert_contains_ci "help shows list-models" "list-models" "$output"
assert_contains_ci "help shows coauthor" "coauthor <agent-string>" "$output"
assert_contains_ci "help shows coauthor-domain" "coauthor-domain" "$output"
assert_contains_ci "help shows resolution chain" "Resolution chain" "$output"

# Test 28: resolve explain returns the SEEDED explain default — derived, never
# pinned, with the same sentinel idiom as Test 5 (a literal here went red on
# every promotion of the explain default).
echo "--- Test 28: resolve explain ---"
seeded_explain=$(codeagent_config_default explain "$seed_cfg")
assert_exit_zero "seed config declares an explain default" test -n "$seeded_explain"
sentinel=$(codeagent_sentinel_excluding "$TMPDIR_TEST/aitasks/metadata" "$seeded_explain")
assert_exit_zero "a sentinel agent string is available for explain" test -n "$sentinel"
output=$(cd "$TMPDIR_TEST" && DEFAULT_AGENT_STRING="$sentinel" bash "$CODEAGENT" resolve explain 2>&1)
assert_eq "resolve explain matches the seeded default" \
    "$seeded_explain" "$(codeagent_resolve_field AGENT_STRING "$output")"

# Test 29: resolve with unknown operation
echo "--- Test 29: resolve unknown operation ---"
assert_exit_nonzero "resolve rejects unknown operation" bash -c "cd '$TMPDIR_TEST' && bash '$CODEAGENT' resolve unknown-op"

# Test 30: no command shows help
echo "--- Test 30: no command shows help ---"
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" 2>&1)
assert_contains_ci "no command shows usage" "Usage:" "$output"

# Test 31: unknown command fails
echo "--- Test 31: unknown command ---"
assert_exit_nonzero "unknown command fails" bash -c "cd '$TMPDIR_TEST' && bash '$CODEAGENT' nonexistent-command"

# Test 32: a real (non-dry-run) invoke execs the agent under the normalized
# spawn PATH (t1689). Every other invoke test is --dry-run, which returns before
# that code. Two harmless fakes named after the agent binary: the one in mise's
# shims dir is the "real" agent; the one in ~/.local/bin stands in for a
# `mise x` wrapper that would loop, and exits 1.
echo "--- Test 32: real invoke under a mise PATH order ---"
spawn_home="$(mktemp -d)"
spawn_marks="$spawn_home/marks"
mkdir -p "$spawn_home/.local/bin" "$spawn_home/.local/share/mise/shims" "$spawn_marks"
# Derive the binary from the command the wrapper builds; never pin a name.
output=$(cd "$TMPDIR_TEST" && bash "$CODEAGENT" --agent-string "$seeded_pick" \
    --dry-run invoke raw probe-arg 2>&1)
agent_bin=$(printf '%s\n' "$output" | awk '/^DRY_RUN:/ { print $2; exit }')
assert_contains_re "dry-run names an agent binary" '^DRY_RUN: [A-Za-z0-9_.-]+ ' "$output"
cat >"$spawn_home/.local/share/mise/shims/$agent_bin" <<EOF
#!/bin/sh
echo REAL > "$spawn_marks/run"
for a in "\$@"; do printf '%s\n' "\$a" >> "$spawn_marks/run"; done
EOF
cat >"$spawn_home/.local/bin/$agent_bin" <<EOF
#!/bin/sh
echo SHIM > "$spawn_marks/run"
exit 1
EOF
chmod +x "$spawn_home/.local/share/mise/shims/$agent_bin" "$spawn_home/.local/bin/$agent_bin"
# Only scratch dirs plus the tools the wrapper needs: no real agent install is
# reachable ahead of the two fakes.
spawn_tools="$(dirname "$(command -v jq)"):$(dirname "$(command -v git)"):/usr/bin:/bin"
bad_path="$spawn_home/.local/bin:$spawn_home/.local/share/mise/shims:$spawn_tools"
healthy_path="$spawn_home/.local/bin:$spawn_tools"
run_real_invoke() {  # <PATH> -> marker contents (the run's own exit is ignored)
    rm -f "$spawn_marks/run"
    (cd "$TMPDIR_TEST" && env -u MISE_DATA_DIR -u XDG_DATA_HOME -u AITASKS_HOME \
        HOME="$spawn_home" PATH="$1" "$BASH" "$CODEAGENT" \
        --agent-string "$seeded_pick" invoke raw probe-arg >/dev/null 2>&1) || true
    cat "$spawn_marks/run" 2>/dev/null || echo NO_MARKER
}
assert_eq "hazard present: the bad order resolves the wrapper first" \
    "$spawn_home/.local/bin/$agent_bin" "$(PATH="$bad_path" command -v "$agent_bin")"
output=$(run_real_invoke "$bad_path")
assert_eq "real invoke runs the mise-managed binary" "REAL" "$(printf '%s\n' "$output" | head -n1)"
assert_not_contains "real invoke never runs the looping wrapper" "SHIM" "$output"
assert_contains "the agent receives the model flag value" "$seeded_cli_id" "$output"
assert_contains "the agent receives the caller's argument" "probe-arg" "$output"
output=$(run_real_invoke "$healthy_path")
assert_eq "no mise entry: PATH is left alone (the first match still runs)" "SHIM" "$output"
rm -rf "$spawn_home"

# --- Cleanup ---

set +e
cleanup_test_env "$TMPDIR_TEST"

# --- Summary ---

echo ""
echo "=== Results ==="
echo "PASS: $PASS / $TOTAL"
if [[ $FAIL -gt 0 ]]; then
    echo "FAIL: $FAIL"
    exit 1
else
    echo "All tests passed."
    exit 0
fi
