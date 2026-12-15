#!/usr/bin/env bash
# test_opencode_models_merge.sh - aitask_opencode_models.sh carries every field
# it does not regenerate across a refresh (t1919).
#
# Discovery owns name/cli_id/notes/status. Everything else on an existing row —
# verified, legacy verifiedstats / usagestats counters (present until the t1912_5
# migration strips them; the counter writers no longer write the registry since
# t1912_4), any future field — belongs to someone else and must survive,
# including a write that lands while discovery is still running.
#
# Runs the real script against a stub `opencode` on PATH that reports version
# 1.14.0 and prints canned OpenCode 1.x `opencode models --verbose` output. OPENCODE_MODELS_SCRIPT overrides the
# script under test (used to show these cases fail on the pre-fix merge), and
# REGISTRY_CAS_LIB the compare-and-swap lib (t1928 negative control). Tests 6-8
# drive the lib's AIT_CAS_BEFORE_SWAP_HOOK seam to land a write after the merge.
# Run: bash tests/test_opencode_models_merge.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# abs_path <path> — anchor a relative override at the invoking directory, so it
# still names the same file after enter_scratch_cwd moves the cwd.
abs_path() { case "$1" in /*) printf '%s\n' "$1" ;; *) printf '%s\n' "$PWD/$1" ;; esac; }
SCRIPT_UNDER_TEST="$(abs_path "${OPENCODE_MODELS_SCRIPT:-$PROJECT_DIR/.aitask-scripts/aitask_opencode_models.sh}")"
CAS_LIB_UNDER_TEST="$(abs_path "${REGISTRY_CAS_LIB:-$PROJECT_DIR/.aitask-scripts/lib/registry_cas.sh}")"

# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

PASS=0
FAIL=0
TOTAL=0

# Build a throwaway project: the script, its libs, a stub opencode that runs
# the optional hook in $2 (simulating a concurrent writer) and then emits the
# verbose listing in $1.
setup_fixture() {
    local listing="$1" hook="${2:-}"
    FIX="$(mktemp -d)"
    mkdir -p "$FIX/.aitask-scripts/lib" "$FIX/bin" "$FIX/aitasks/metadata" "$FIX/seed"
    cp "$SCRIPT_UNDER_TEST" "$FIX/.aitask-scripts/aitask_opencode_models.sh"
    cp "$PROJECT_DIR/.aitask-scripts/lib/terminal_compat.sh" "$FIX/.aitask-scripts/lib/"
    cp "$PROJECT_DIR/.aitask-scripts/lib/atomic_write.sh" "$FIX/.aitask-scripts/lib/"
    cp "$CAS_LIB_UNDER_TEST" "$FIX/.aitask-scripts/lib/registry_cas.sh"
    cp "$PROJECT_DIR/.aitask-scripts/lib/model_stats_strip.jq" "$FIX/.aitask-scripts/lib/"
    cp "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh" "$FIX/.aitask-scripts/lib/"
    cp "$PROJECT_DIR/.aitask-scripts/lib/artifact_utils.sh" "$FIX/.aitask-scripts/lib/"
    printf '%s\n' "$listing" > "$FIX/listing.txt"
    printf '%s\n' "$hook" > "$FIX/hook.sh"
    cat > "$FIX/bin/opencode" <<EOF
#!/usr/bin/env bash
[[ "\${1:-}" == --version ]] && { echo "1.14.0"; exit 0; }
bash "$FIX/hook.sh"
cat "$FIX/listing.txt"
EOF
    chmod +x "$FIX/bin/opencode"
}

# TASK_DIR is pinned: the script reads its registry from ${TASK_DIR:-aitasks},
# so an inherited TASK_DIR would point every refresh at a real registry.
run_refresh() {
    (cd "$FIX" && TASK_DIR=aitasks PATH="$FIX/bin:$PATH" bash ./.aitask-scripts/aitask_opencode_models.sh --sync-seed 2>&1)
}

# Isolation sentinel: an inherited TASK_DIR naming an outside registry must
# never be touched by any refresh below (checked at the end).
SENTINEL="$(mktemp -d)"
mkdir -p "$SENTINEL/metadata"
printf '%s\n' '{"models": [{"name": "opencode_sentinel", "cli_id": "opencode/sentinel", "notes": "s", "status": "active", "verified": {"pick": 1}}]}' \
    > "$SENTINEL/metadata/models_opencode.json"
cp "$SENTINEL/metadata/models_opencode.json" "$SENTINEL/snapshot.json"
export TASK_DIR="$SENTINEL"

REGISTRY="aitasks/metadata/models_opencode.json"

# The non-generated part of a row, canonicalised for comparison.
kept_fields() {
    jq -S --arg n "$2" '.models[] | select(.name == $n) | del(.name, .cli_id, .notes, .status)' "$1"
}

field() {
    jq -r --arg n "$2" ".models[] | select(.name == \$n) | $3" "$1"
}

LISTING_FOO='opencode/foo
{
  "name": "Foo New",
  "limit": {"context": 200000}
}'

# --- Test 1: every non-generated field survives; notes are regenerated ---
echo "=== Test 1: usagestats, verified, verifiedstats and extra fields are kept ==="
setup_fixture "$LISTING_FOO"
cat > "$FIX/$REGISTRY" <<'EOF'
{
  "models": [
    {
      "name": "opencode_foo",
      "cli_id": "opencode/foo",
      "notes": "Foo Old",
      "status": "active",
      "verified": {"pick": 90},
      "verifiedstats": {"pick": {"all_time": {"runs": 3, "score_sum": 270}}},
      "usagestats": {"pick": {"all_time": {"runs": 5}}},
      "extra_field": {"keep": true}
    }
  ]
}
EOF
before="$(kept_fields "$FIX/$REGISTRY" opencode_foo)"
rc=0
run_refresh > "$FIX/refresh.log" || rc=$?
assert_exit_zero_rc "refresh exits 0" "$rc"
assert_eq "non-generated fields unchanged" "$before" "$(kept_fields "$FIX/$REGISTRY" opencode_foo)"
assert_eq "usagestats kept" "5" "$(field "$FIX/$REGISTRY" opencode_foo '.usagestats.pick.all_time.runs')"
assert_eq "notes regenerated from discovery" "Foo New (200k context, opencode provider)" \
    "$(field "$FIX/$REGISTRY" opencode_foo '.notes')"
rc=0; jq -f "$PROJECT_DIR/.aitask-scripts/lib/model_stats_strip.jq" "$FIX/$REGISTRY" \
    | cmp -s - "$FIX/seed/models_opencode.json" || rc=$?
assert_exit_zero_rc "seed is the registry minus its stats counters, byte for byte" "$rc"
assert_eq "seed carries no usagestats (t1912_5)" "null" \
    "$(field "$FIX/seed/models_opencode.json" opencode_foo '.usagestats')"
assert_eq "seed keeps verified" "90" \
    "$(field "$FIX/seed/models_opencode.json" opencode_foo '.verified.pick')"
rm -rf "$FIX"

# --- Test 2: a row matched by cli_id under a new name keeps its counters ---
echo "=== Test 2: renamed row (matched by cli_id) keeps usagestats ==="
setup_fixture "$LISTING_FOO"
cat > "$FIX/$REGISTRY" <<'EOF'
{
  "models": [
    {
      "name": "legacy_foo_name",
      "cli_id": "opencode/foo",
      "notes": "Foo",
      "status": "active",
      "verified": {"pick": 70},
      "verifiedstats": {},
      "usagestats": {"pick": {"all_time": {"runs": 2}}}
    }
  ]
}
EOF
rc=0
run_refresh > "$FIX/refresh.log" || rc=$?
assert_exit_zero_rc "refresh exits 0" "$rc"
assert_eq "row takes the discovered name" "opencode/foo" "$(field "$FIX/$REGISTRY" opencode_foo '.cli_id')"
assert_eq "renamed row keeps usagestats" "2" "$(field "$FIX/$REGISTRY" opencode_foo '.usagestats.pick.all_time.runs')"
assert_eq "renamed row keeps verified" "70" "$(field "$FIX/$REGISTRY" opencode_foo '.verified.pick')"
assert_eq "old name is gone" "" "$(field "$FIX/$REGISTRY" legacy_foo_name '.name')"
rm -rf "$FIX"

# --- Test 3: a rediscovered unavailable row reactivates with its counters ---
echo "=== Test 3: unavailable row comes back active, counters kept ==="
setup_fixture "$LISTING_FOO"
cat > "$FIX/$REGISTRY" <<'EOF'
{
  "models": [
    {
      "name": "opencode_foo",
      "cli_id": "opencode/foo",
      "notes": "Foo",
      "status": "unavailable",
      "verified": {"pick": 60},
      "verifiedstats": {},
      "usagestats": {"pick": {"all_time": {"runs": 9}}}
    }
  ]
}
EOF
rc=0
run_refresh > "$FIX/refresh.log" || rc=$?
assert_exit_zero_rc "refresh exits 0" "$rc"
assert_eq "status regenerated to active" "active" "$(field "$FIX/$REGISTRY" opencode_foo '.status')"
assert_eq "usagestats kept on reactivation" "9" "$(field "$FIX/$REGISTRY" opencode_foo '.usagestats.pick.all_time.runs')"
rm -rf "$FIX"

# --- Test 4: a usage write landing during discovery is not erased ---
echo "=== Test 4: concurrent usage write during discovery survives ==="
# The hook runs inside `opencode models --verbose`, i.e. after any pre-run
# snapshot and before the merge reads the registry — the window a snapshot
# check cannot see.
setup_fixture "$LISTING_FOO" "cd \"\$(dirname \"\$0\")\" && jq '(.models[] | select(.name == \"opencode_foo\")).usagestats = {\"pick\": {\"all_time\": {\"runs\": 1}}}' $REGISTRY > reg.tmp && mv reg.tmp $REGISTRY"
cat > "$FIX/$REGISTRY" <<'EOF'
{
  "models": [
    {
      "name": "opencode_foo",
      "cli_id": "opencode/foo",
      "notes": "Foo",
      "status": "active",
      "verified": {"pick": 0},
      "verifiedstats": {}
    }
  ]
}
EOF
rc=0
run_refresh > "$FIX/refresh.log" || rc=$?
assert_exit_zero_rc "refresh exits 0" "$rc"
assert_eq "mid-discovery usage count kept in metadata" "1" \
    "$(field "$FIX/$REGISTRY" opencode_foo '.usagestats.pick.all_time.runs')"
assert_eq "seed never carries the counters (t1912_5)" "null" \
    "$(field "$FIX/seed/models_opencode.json" opencode_foo '.usagestats')"
rm -rf "$FIX"

# --- Test 5: a null existing field still falls back to the discovered default ---
echo "=== Test 5: verified: null falls back to the discovered default ==="
setup_fixture "$LISTING_FOO"
cat > "$FIX/$REGISTRY" <<'EOF'
{
  "models": [
    {
      "name": "opencode_foo",
      "cli_id": "opencode/foo",
      "notes": "Foo",
      "status": "active",
      "verified": null
    }
  ]
}
EOF
rc=0
run_refresh > "$FIX/refresh.log" || rc=$?
assert_exit_zero_rc "refresh exits 0" "$rc"
assert_eq "verified defaulted" "0" "$(field "$FIX/$REGISTRY" opencode_foo '.verified.pick')"
assert_eq "no verifiedstats added to a row without counters (t1912_5)" "null" \
    "$(field "$FIX/$REGISTRY" opencode_foo '.verifiedstats | tojson')"
rm -rf "$FIX"

# --- Tests 6-8: writes landing AFTER the merge read the registry (t1928) ---
# AIT_CAS_BEFORE_SWAP_HOOK (lib/registry_cas.sh) runs after the merge rendered
# its result and before the swap — the window Test 4's discovery hook cannot
# reach. Its cwd is the fixture root, and AIT_CAS_DEST names the registry.

REGISTRY_FOO_V0='{
  "models": [
    {
      "name": "opencode_foo",
      "cli_id": "opencode/foo",
      "notes": "Foo",
      "status": "active",
      "verified": {"pick": 0},
      "verifiedstats": {}
    }
  ]
}'

echo "=== Test 6: a usage write between merge and swap is re-merged, not erased ==="
setup_fixture "$LISTING_FOO"
printf '%s\n' "$REGISTRY_FOO_V0" > "$FIX/$REGISTRY"
cat > "$FIX/swap_hook.sh" <<'EOF'
if [[ "$AIT_CAS_ATTEMPT" == 1 ]]; then
    jq '(.models[] | select(.name == "opencode_foo")).usagestats = {"pick": {"all_time": {"runs": 7}}}' \
        "$AIT_CAS_DEST" > reg.tmp && mv reg.tmp "$AIT_CAS_DEST"
fi
EOF
rc=0
AIT_CAS_BEFORE_SWAP_HOOK="$FIX/swap_hook.sh" run_refresh > "$FIX/refresh.log" || rc=$?
assert_exit_zero_rc "refresh exits 0" "$rc"
assert_eq "post-merge usage count kept in metadata" "7" \
    "$(field "$FIX/$REGISTRY" opencode_foo '.usagestats.pick.all_time.runs')"
assert_eq "seed never carries the counters (t1912_5)" "null" \
    "$(field "$FIX/seed/models_opencode.json" opencode_foo '.usagestats')"
assert_eq "notes still regenerated" "Foo New (200k context, opencode provider)" \
    "$(field "$FIX/$REGISTRY" opencode_foo '.notes')"
assert_contains "re-merge reported" "re-merged" "$(cat "$FIX/refresh.log")"
rm -rf "$FIX"

echo "=== Test 7: a registry that never settles fails closed ==="
setup_fixture "$LISTING_FOO"
printf '%s\n' "$REGISTRY_FOO_V0" > "$FIX/$REGISTRY"
cat > "$FIX/swap_hook.sh" <<'EOF'
jq --argjson n "$AIT_CAS_ATTEMPT" \
    '(.models[] | select(.name == "opencode_foo")).usagestats = {"pick": {"all_time": {"runs": $n}}}' \
    "$AIT_CAS_DEST" > reg.tmp && mv reg.tmp "$AIT_CAS_DEST"
EOF
rc=0
AIT_CAS_BEFORE_SWAP_HOOK="$FIX/swap_hook.sh" run_refresh > "$FIX/refresh.log" || rc=$?
assert_eq "refresh exits non-zero" "1" "$([[ $rc -ne 0 ]] && echo 1 || echo 0)"
assert_contains "refusal says nothing was written" "Nothing was written" "$(cat "$FIX/refresh.log")"
assert_eq "registry notes not regenerated (refresh output never swapped in)" "Foo" \
    "$(field "$FIX/$REGISTRY" opencode_foo '.notes')"
assert_eq "registry keeps the concurrent writer's last value" "5" \
    "$(field "$FIX/$REGISTRY" opencode_foo '.usagestats.pick.all_time.runs')"
assert_file_not_exists "seed not synced" "$FIX/seed/models_opencode.json"
rm -rf "$FIX"

echo "=== Test 8: a registry created mid-run is merged, not overwritten ==="
setup_fixture "$LISTING_FOO"
cat > "$FIX/swap_hook.sh" <<'EOF'
if [[ "$AIT_CAS_ATTEMPT" == 1 ]]; then
    cat > "$AIT_CAS_DEST" <<'JSON'
{"models": [{"name": "opencode_foo", "cli_id": "opencode/foo", "notes": "Foo", "status": "active",
  "verified": {"pick": 0}, "verifiedstats": {}, "usagestats": {"pick": {"all_time": {"runs": 3}}}}]}
JSON
fi
EOF
rc=0
AIT_CAS_BEFORE_SWAP_HOOK="$FIX/swap_hook.sh" run_refresh > "$FIX/refresh.log" || rc=$?
assert_exit_zero_rc "refresh exits 0" "$rc"
assert_eq "usagestats from the mid-run registry kept" "3" \
    "$(field "$FIX/$REGISTRY" opencode_foo '.usagestats.pick.all_time.runs')"
assert_eq "notes regenerated" "Foo New (200k context, opencode provider)" \
    "$(field "$FIX/$REGISTRY" opencode_foo '.notes')"
rm -rf "$FIX"

echo "=== Isolation: the inherited TASK_DIR registry was never touched ==="
rc=0; cmp -s "$SENTINEL/snapshot.json" "$SENTINEL/metadata/models_opencode.json" || rc=$?
assert_exit_zero_rc "outside registry named by the inherited TASK_DIR is byte-identical" "$rc"
rm -rf "$SENTINEL"

echo ""
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]]
