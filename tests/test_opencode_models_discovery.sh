#!/usr/bin/env bash
# test_opencode_models_discovery.sh - aitask_opencode_models.sh discovers the
# models through the command of the installed OpenCode major version, fails
# closed on an empty or malformed discovery, and publishes a reviewed refresh
# only when the receipt still matches (t2502).
#
# OpenCode 2.x removed `opencode models --verbose`; the script reads the
# server's model list (`opencode api model.list`, scoped to the project with
# location[directory]) on 2.x and keeps the --verbose parser for 1.x. The stub
# `opencode` below logs its argv and acts as v2.5.1 by default: --version prints
# `opencode v2.5.1`, `api model.list` prints $FIX/api.json (exit status from
# $FIX/api_rc.txt), and `models --verbose` is rejected unless $FIX/verbose.txt
# exists (the 1.x cases write it together with a 1.x version).
#
# The canned API entries (REAL_ENTRIES) are a sanitized capture of a real
# opencode v2.5.1 model.list response (headers / settings / variants removed),
# plus one planted account header that must never reach a written file.
#
# OPENCODE_MODELS_SCRIPT overrides the script under test. Negative control: run
# this file with it pointing at the pre-t2502 script — T1 then fails (that
# script calls `opencode models --verbose`, which the 2.x stub rejects).
# Run: bash tests/test_opencode_models_discovery.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
abs_path() { case "$1" in /*) printf '%s\n' "$1" ;; *) printf '%s\n' "$PWD/$1" ;; esac; }
SCRIPT_UNDER_TEST="$(abs_path "${OPENCODE_MODELS_SCRIPT:-$PROJECT_DIR/.aitask-scripts/aitask_opencode_models.sh}")"

# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

PASS=0
FAIL=0
TOTAL=0

T="$(mktemp -d "${TMPDIR:-/tmp}/ait_ocdisc_XXXXXX")"
T="$(cd "$T" && pwd -P)"
trap 'rm -rf "$T"' EXIT

# Isolation sentinel: an inherited TASK_DIR naming an outside registry must
# never be touched by any refresh below (checked at the end).
SENTINEL="$T/sentinel"
mkdir -p "$SENTINEL/metadata"
printf '%s\n' '{"models": [{"name": "opencode_sentinel", "cli_id": "opencode/sentinel", "notes": "s", "status": "active", "verified": {"pick": 1}}]}' \
    > "$SENTINEL/metadata/models_opencode.json"
cp "$SENTINEL/metadata/models_opencode.json" "$SENTINEL/snapshot.json"
export TASK_DIR="$SENTINEL"

REGISTRY="aitasks/metadata/models_opencode.json"
SEED="seed/models_opencode.json"
STRIP_JQ="$PROJECT_DIR/.aitask-scripts/lib/model_stats_strip.jq"
REAL_JQ="$(command -v jq)"
REAL_MV="$(command -v mv)"
REAL_MKTEMP="$(command -v mktemp)"

# Sanitized capture of opencode v2.5.1 `api model.list` entries (the GPT-6.3
# Astra variants), with a planted account header on the first.
REAL_ENTRIES='[
  {"id":"gpt-6.3-astra","modelID":"gpt-6.3-astra","providerID":"opencode","name":"GPT-6.3 Astra","family":"gpt-astra","status":"active","limit":{"context":1050000,"input":922000,"output":128000},"headers":{"chatgpt-account-id":"SECRET-ACCOUNT"}},
  {"id":"gpt-6.3-astra","modelID":"gpt-6.3-astra","providerID":"openai","name":"GPT-6.3 Astra","family":"gpt-astra","status":"active","limit":{"context":400000,"input":272000,"output":128000}},
  {"id":"gpt-6.3-astra-fast","modelID":"gpt-6.3-astra","providerID":"openai","name":"GPT-6.3 Astra Fast","family":"gpt-astra","status":"active","limit":{"context":400000,"input":272000,"output":128000}}
]'
# One entry without a limit (the "(<provider> provider)" notes form).
PLAIN_ENTRY='{"id":"plain-model","modelID":"plain-model","providerID":"openai","name":"Plain"}'

N=0
# setup_fixture — a throwaway project in $FIX: the script, its libs and the
# stub opencode (v2.5.1). No registry or seed yet.
setup_fixture() {
    local lib
    N=$((N + 1))
    FIX="$T/f$N"
    mkdir -p "$FIX/.aitask-scripts/lib" "$FIX/bin" "$FIX/aitasks/metadata" "$FIX/seed"
    cp "$SCRIPT_UNDER_TEST" "$FIX/.aitask-scripts/aitask_opencode_models.sh"
    for lib in terminal_compat.sh atomic_write.sh registry_cas.sh model_stats_strip.jq \
               python_resolve.sh artifact_utils.sh; do
        cp "$PROJECT_DIR/.aitask-scripts/lib/$lib" "$FIX/.aitask-scripts/lib/"
    done
    echo "opencode v2.5.1" > "$FIX/version.txt"
    cat > "$FIX/bin/opencode" <<'EOF'
#!/usr/bin/env bash
FIX="$(cd "$(dirname "$0")/.." && pwd)"
printf '%s\n' "$*" >> "$FIX/argv.log"
case "${1:-}" in
    --version) cat "$FIX/version.txt"; exit 0 ;;
    api)
        [[ "${2:-}" == model.list ]] || { echo "unknown operation" >&2; exit 1; }
        if [[ -f "$FIX/api_hook.sh" && ! -e "$FIX/api_hook.done" ]]; then
            : > "$FIX/api_hook.done"; bash "$FIX/api_hook.sh" >&2
        fi
        [[ -f "$FIX/api.json" ]] && cat "$FIX/api.json"
        exit "$(cat "$FIX/api_rc.txt" 2>/dev/null || echo 0)" ;;
    models)
        if [[ "${2:-}" == --verbose && -f "$FIX/verbose.txt" ]]; then
            cat "$FIX/verbose.txt"; exit 0
        fi
        echo "Unrecognized flag: --verbose" >&2; exit 1 ;;
esac
exit 1
EOF
    # jq wrapper: runs $FIX/jq_hook.sh once when the seed strip starts (the
    # preview renders the seed with --sync-seed), i.e. while a preview runs.
    cat > "$FIX/bin/jq" <<EOF
#!/usr/bin/env bash
if [[ -f "$FIX/jq_hook.sh" && ! -e "$FIX/jq_hook.done" ]]; then
    for arg in "\$@"; do
        if [[ "\$arg" == */model_stats_strip.jq ]]; then
            : > "$FIX/jq_hook.done"; bash "$FIX/jq_hook.sh" >&2; break
        fi
    done
fi
exec "$REAL_JQ" "\$@"
EOF
    # mv / mktemp wrappers: one-shot hooks inside the atomic output writer —
    # $FIX/mv_hook.sh at its rename-mode probe (`mv --help`, its first act,
    # before it resolves the destination) and $FIX/mktemp_hook.sh right after
    # it creates the staging temp for a models_opencode.json destination
    # (after it resolved the destination, before its last-moment check).
    cat > "$FIX/bin/mv" <<EOF
#!/usr/bin/env bash
if [[ "\${1:-}" == --help && -f "$FIX/mv_hook.sh" && ! -e "$FIX/mv_hook.done" ]]; then
    : > "$FIX/mv_hook.done"; bash "$FIX/mv_hook.sh" >&2
fi
exec "$REAL_MV" "\$@"
EOF
    cat > "$FIX/bin/mktemp" <<EOF
#!/usr/bin/env bash
out="\$("$REAL_MKTEMP" "\$@")" || exit \$?
case "\$*" in
    */.models_opencode.json.*)
        if [[ -f "$FIX/mktemp_hook.sh" && ! -e "$FIX/mktemp_hook.done" ]]; then
            : > "$FIX/mktemp_hook.done"; bash "$FIX/mktemp_hook.sh" >&2
        fi ;;
esac
printf '%s\n' "\$out"
EOF
    chmod +x "$FIX/bin/opencode" "$FIX/bin/jq" "$FIX/bin/mv" "$FIX/bin/mktemp"
    : > "$FIX/argv.log"
}

# api_data <json array> — the stub's model.list response with these entries.
api_data() {
    jq -n --argjson d "$1" --arg dir "$FIX" '{location: {directory: $dir}, data: $d}' > "$FIX/api.json"
}

# baseline — a registry with one listed and one unlisted row, its seed, and
# copies of both for the byte-identity checks.
baseline() {
    cat > "$FIX/$REGISTRY" <<'EOF'
{
  "models": [
    {
      "name": "openai_gone",
      "cli_id": "openai/gone",
      "notes": "Gone (openai provider)",
      "status": "active",
      "verified": {"pick": 0, "explain": 0, "batch-review": 0, "work-report": 0, "trail": 0}
    },
    {
      "name": "opencode_gpt_6_3_astra",
      "cli_id": "opencode/gpt-6.3-astra",
      "notes": "Old notes",
      "status": "active",
      "verified": {"pick": 0, "explain": 0, "batch-review": 0, "work-report": 0, "trail": 0}
    }
  ]
}
EOF
    jq -f "$STRIP_JQ" "$FIX/$REGISTRY" > "$FIX/$SEED"
    snapshot_baseline
}

snapshot_baseline() {
    cp "$FIX/$REGISTRY" "$FIX/registry.orig"
    cp "$FIX/$SEED" "$FIX/seed.orig"
}

# assert_untouched <label> — registry and seed are byte-identical to the copies.
assert_untouched() {
    local rc=0
    cmp -s "$FIX/$REGISTRY" "$FIX/registry.orig" || rc=1
    assert_exit_zero_rc "$1: registry byte-identical" "$rc"
    rc=0
    cmp -s "$FIX/$SEED" "$FIX/seed.orig" || rc=1
    assert_exit_zero_rc "$1: seed byte-identical" "$rc"
}

# TASK_DIR is pinned: the script reads its registry from ${TASK_DIR:-aitasks}.
run_refresh() {
    (cd "$FIX" && TASK_DIR=aitasks PATH="$FIX/bin:$PATH" bash ./.aitask-scripts/aitask_opencode_models.sh "$@" 2>&1)
}

field() {
    jq -r --arg n "$2" ".models[] | select(.name == \$n) | $3" "$1"
}
sha() { printf 'sha256:%s\n' "$(sha256sum "$1" | cut -d' ' -f1)"; }
rcpt() { sed -n "s/^$2=//p" "$1"; }

# review <discovery> <receipt> [--sync-seed] — the reviewed preview; output in $out.
review() {
    local disc="$1" receipt="$2"; shift 2
    out="$(run_refresh --from-discovery "$disc" --dry-run --write-receipt "$receipt" "$@")"
}

# ------------------------------------------------------------------ T1
echo "=== T1: OpenCode 2.x discovers through api model.list ==="
setup_fixture
api_data "$(jq -c --argjson p "$PLAIN_ENTRY" '. + [$p]' <<< "$REAL_ENTRIES")"
rc=0; out="$(run_refresh --sync-seed)" || rc=$?
assert_exit_zero_rc "T1 refresh exits 0" "$rc"
assert_eq "T1 openai 6.3 Astra row (cli_id from id)" "openai/gpt-6.3-astra" \
    "$(field "$FIX/$REGISTRY" openai_gpt_6_3_astra .cli_id)"
assert_eq "T1 fast variant keeps its own id, not modelID" "openai/gpt-6.3-astra-fast" \
    "$(field "$FIX/$REGISTRY" openai_gpt_6_3_astra_fast .cli_id)"
assert_eq "T1 opencode row notes" "GPT-6.3 Astra (1050k context, opencode provider)" \
    "$(field "$FIX/$REGISTRY" opencode_gpt_6_3_astra .notes)"
assert_eq "T1 fast row notes" "GPT-6.3 Astra Fast (400k context, openai provider)" \
    "$(field "$FIX/$REGISTRY" openai_gpt_6_3_astra_fast .notes)"
assert_eq "T1 no-limit notes form" "Plain (openai provider)" \
    "$(field "$FIX/$REGISTRY" openai_plain_model .notes)"
assert_eq "T1 rows active" "active" "$(field "$FIX/$REGISTRY" openai_gpt_6_3_astra .status)"
assert_eq "T1 verified defaults" "0" "$(field "$FIX/$REGISTRY" openai_gpt_6_3_astra '.verified.pick')"
assert_eq "T1 seed has the four rows" "4" "$(jq '.models | length' "$FIX/$SEED" 2>/dev/null)"
assert_contains "T1 model.list scoped to the project directory" \
    "api model.list --param location[directory]=$FIX" "$(cat "$FIX/argv.log")"
assert_not_contains "T1 --verbose never called" "--verbose" "$(cat "$FIX/argv.log")"
assert_not_contains "T1 account header not in the registry" "SECRET-ACCOUNT" "$(cat "$FIX/$REGISTRY")"
assert_not_contains "T1 account header not in the seed" "SECRET-ACCOUNT" "$(cat "$FIX/$SEED" 2>/dev/null)"
assert_not_contains "T1 account header not in the output" "SECRET-ACCOUNT" "$out"

# ------------------------------------------------------------------ T2
echo "=== T2: the t1919 contract holds on the API path ==="
setup_fixture
api_data "$REAL_ENTRIES"
cat > "$FIX/$REGISTRY" <<'EOF'
{
  "models": [
    {
      "name": "opencode_gpt_6_3_astra", "cli_id": "opencode/gpt-6.3-astra", "notes": "x", "status": "active",
      "verified": {"pick": 90},
      "verifiedstats": {"pick": {"all_time": {"runs": 3}}},
      "usagestats": {"pick": {"all_time": {"runs": 5}}}
    },
    {
      "name": "opencode_vanished", "cli_id": "opencode/vanished", "notes": "v", "status": "active",
      "verified": {"pick": 70},
      "usagestats": {"pick": {"all_time": {"runs": 2}}}
    }
  ]
}
EOF
rc=0; out="$(run_refresh)" || rc=$?
assert_exit_zero_rc "T2 refresh exits 0" "$rc"
assert_eq "T2 listed row keeps verified" "90" "$(field "$FIX/$REGISTRY" opencode_gpt_6_3_astra .verified.pick)"
assert_eq "T2 listed row keeps usagestats" "5" \
    "$(field "$FIX/$REGISTRY" opencode_gpt_6_3_astra .usagestats.pick.all_time.runs)"
assert_eq "T2 listed row keeps verifiedstats" "3" \
    "$(field "$FIX/$REGISTRY" opencode_gpt_6_3_astra .verifiedstats.pick.all_time.runs)"
assert_eq "T2 vanished row unavailable" "unavailable" "$(field "$FIX/$REGISTRY" opencode_vanished .status)"
assert_eq "T2 vanished row keeps its counters" "2" \
    "$(field "$FIX/$REGISTRY" opencode_vanished .usagestats.pick.all_time.runs)"

# ------------------------------------------------------------------ T3..T11
# expect_refusal <label> <message part> [args...] — a refresh against the
# current fixture fails and writes nothing.
expect_refusal() {
    local label="$1" msg="$2"; shift 2
    local rc=0
    out="$(run_refresh "$@")" || rc=$?
    assert_exit_nonzero_rc "$label exits non-zero" "$rc"
    [[ -z "$msg" ]] || assert_contains "$label message" "$msg" "$out"
    assert_untouched "$label"
}

echo "=== T3: a failing opencode api call writes nothing ==="
setup_fixture; baseline; api_data "$REAL_ENTRIES"; echo 1 > "$FIX/api_rc.txt"
expect_refusal "T3" "opencode api model.list" --sync-seed
assert_not_contains "T3 --verbose never tried" "--verbose" "$(cat "$FIX/argv.log")"

echo "=== T4: a response without a data array writes nothing ==="
setup_fixture; baseline; echo '{"_tag":"InvalidRequestError"}' > "$FIX/api.json"
expect_refusal "T4" "Unexpected 'opencode api model.list' output" --sync-seed

echo "=== T5: an entry without an id writes nothing ==="
setup_fixture; baseline; api_data "$(jq -c '. + [{"providerID":"openai","name":"No Id"}]' <<< "$REAL_ENTRIES")"
expect_refusal "T5" "Unexpected 'opencode api model.list' output" --sync-seed

echo "=== T5b: two JSON documents write nothing ==="
setup_fixture; baseline; api_data "$REAL_ENTRIES"; cp "$FIX/api.json" "$FIX/one.json"
cat "$FIX/one.json" "$FIX/one.json" > "$FIX/api.json"
expect_refusal "T5b" "Unexpected 'opencode api model.list' output" --sync-seed

echo "=== T9: blank output writes nothing ==="
setup_fixture; baseline; : > "$FIX/api.json"
expect_refusal "T9" "printed nothing" --sync-seed

echo "=== T10: an empty data array is refused, not published as all-unavailable ==="
setup_fixture; baseline; echo '{"data":[]}' > "$FIX/api.json"
expect_refusal "T10" "OpenCode reported no models" --sync-seed

echo "=== T11: an empty legacy --verbose listing is refused too ==="
setup_fixture; baseline; echo "1.14.0" > "$FIX/version.txt"; : > "$FIX/verbose.txt"
expect_refusal "T11" "OpenCode reported no models" --sync-seed

# ------------------------------------------------------------------ T12
echo "=== T12: names and contexts survive exactly ==="
setup_fixture
api_data '[{"id":"noname","providerID":"openai","limit":{"context":200000}},
           {"id":"weird","providerID":"openai","name":"A\tB\\C\nD"}]'
rc=0; out="$(run_refresh)" || rc=$?
assert_exit_zero_rc "T12 refresh exits 0" "$rc"
assert_eq "T12 no name keeps the context in place" " (200k context, openai provider)" \
    "$(field "$FIX/$REGISTRY" openai_noname .notes)"
rc=0; jq -e '.models[] | select(.name == "openai_weird") | .notes == "A\tB\\C\nD (openai provider)"' \
    "$FIX/$REGISTRY" >/dev/null || rc=$?
assert_exit_zero_rc "T12 tab, backslash and newline in the name preserved" "$rc"
API_NONAME="$(field "$FIX/$REGISTRY" openai_noname .notes)"
setup_fixture; echo "1.14.0" > "$FIX/version.txt"
printf 'openai/noname\n{\n  "limit": {"context": 200000}\n}\n' > "$FIX/verbose.txt"
rc=0; out="$(run_refresh)" || rc=$?
assert_exit_zero_rc "T12 legacy refresh exits 0" "$rc"
assert_eq "T12 legacy path gives the same notes" "$API_NONAME" "$(field "$FIX/$REGISTRY" openai_noname .notes)"

# ------------------------------------------------------------------ T6..T8
echo "=== T6: OpenCode 1.x uses models --verbose ==="
setup_fixture; echo "1.14.0" > "$FIX/version.txt"
printf 'opencode/foo\n{\n  "name": "Foo",\n  "limit": {"context": 200000}\n}\n' > "$FIX/verbose.txt"
rc=0; out="$(run_refresh)" || rc=$?
assert_exit_zero_rc "T6 refresh exits 0" "$rc"
assert_eq "T6 row written" "Foo (200k context, opencode provider)" "$(field "$FIX/$REGISTRY" opencode_foo .notes)"
assert_contains "T6 --verbose called" "models --verbose" "$(cat "$FIX/argv.log")"
assert_not_contains "T6 api never called" "api model.list" "$(cat "$FIX/argv.log")"

echo "=== T7: an unreadable version writes nothing and runs no discovery ==="
setup_fixture; baseline; api_data "$REAL_ENTRIES"; echo "dev" > "$FIX/version.txt"
expect_refusal "T7" "Could not read the OpenCode version" --sync-seed
assert_eq "T7 only the version probe ran" "--version" "$(cat "$FIX/argv.log")"

echo "=== T8: --list on the API path prints sorted names, writes nothing ==="
setup_fixture; baseline; api_data "$REAL_ENTRIES"
rc=0; out="$(run_refresh --list)" || rc=$?
assert_exit_zero_rc "T8 exits 0" "$rc"
assert_contains "T8 names listed in order" "$(printf 'openai_gpt_6_3_astra\nopenai_gpt_6_3_astra_fast\nopencode_gpt_6_3_astra')" "$out"
assert_untouched "T8"

# ------------------------------------------------------------------ T13
echo "=== T13: dump, review with a receipt, publish exactly that ==="
setup_fixture; baseline; api_data "$REAL_ENTRIES"
# A seed-only row: the seed is regenerated from the registry, so it goes.
jq '.models += [{"name": "seedonly_x", "cli_id": "seed/only-x", "notes": "s", "status": "active", "verified": {}}]' \
    "$FIX/seed.orig" > "$FIX/$SEED"
snapshot_baseline
DISC="$FIX/disc.json"; RC1="$FIX/receipt.txt"
rc=0; out="$(run_refresh --dump-discovery "$DISC")" || rc=$?
assert_exit_zero_rc "T13 dump exits 0" "$rc"
assert_untouched "T13 dump"
ARGV_AFTER_DUMP="$(wc -l < "$FIX/argv.log")"
assert_not_contains "T13 dump holds no account header" "SECRET-ACCOUNT" "$(cat "$DISC")"
rc=0; review "$DISC" "$RC1" --sync-seed || rc=$?
assert_exit_zero_rc "T13 preview exits 0" "$rc"
assert_untouched "T13 preview"
assert_contains "T13 report: added row" "[ADD] openai_gpt_6_3_astra (openai/gpt-6.3-astra)" "$out"
assert_contains "T13 report: notes change" \
    '[NOTES] opencode_gpt_6_3_astra: "Old notes" -> "GPT-6.3 Astra (1050k context, opencode provider)"' "$out"
assert_contains "T13 report: status change" "[STATUS] openai_gone: active -> unavailable" "$out"
assert_contains "T13 report: seed section" "Seed (seed/models_opencode.json):" "$out"
assert_contains "T13 report: seed-only row removed" "[REMOVE] seedonly_x (seed/only-x)" "$out"
assert_contains "T13 report shows the receipt" "registry_after=sha256:" "$out"
assert_eq "T13 receipt binds the discovery file" "$(sha "$DISC")" "$(rcpt "$RC1" discovery)"
assert_eq "T13 receipt binds the registry" "$(sha "$FIX/registry.orig")" "$(rcpt "$RC1" registry_before)"
assert_eq "T13 receipt binds the seed" "$(sha "$FIX/seed.orig")" "$(rcpt "$RC1" seed_before)"
rc=0; out="$(run_refresh --from-discovery "$DISC" --receipt "$RC1" --sync-seed)" || rc=$?
assert_exit_zero_rc "T13 publish exits 0" "$rc"
assert_eq "T13 registry is the previewed bytes" "$(rcpt "$RC1" registry_after)" "$(sha "$FIX/$REGISTRY")"
assert_eq "T13 seed is the previewed bytes" "$(rcpt "$RC1" seed_after)" "$(sha "$FIX/$SEED")"
assert_eq "T13 seed-only row gone" "" "$(field "$FIX/$SEED" seedonly_x .name)"
assert_eq "T13 preview and publish never ran opencode" "$ARGV_AFTER_DUMP" "$(wc -l < "$FIX/argv.log")"

echo "=== T13b: a preview with no change says so ==="
rc=0; review "$DISC" "$FIX/receipt2.txt" --sync-seed || rc=$?
assert_exit_zero_rc "T13b preview exits 0" "$rc"
assert_contains "T13b no registry change" "no registry change" "$out"
assert_contains "T13b no seed change" "no seed change" "$out"

# ------------------------------------------------------------------ T14
echo "=== T14: a different valid discovery file is refused ==="
setup_fixture; baseline; api_data "$REAL_ENTRIES"
DISC="$FIX/disc.json"
run_refresh --dump-discovery "$DISC" >/dev/null
review "$DISC" "$FIX/receipt.txt" --sync-seed
cp "$DISC" "$FIX/disc.orig"
jq '.[1:]' "$FIX/disc.orig" > "$DISC"
expect_refusal "T14a fewer rows" "not the one previewed" --from-discovery "$DISC" --receipt "$FIX/receipt.txt" --sync-seed
jq '.[0].notes = "Edited notes"' "$FIX/disc.orig" > "$DISC"
expect_refusal "T14b edited notes" "not the one previewed" --from-discovery "$DISC" --receipt "$FIX/receipt.txt" --sync-seed

# ------------------------------------------------------------------ T15
echo "=== T15: a malformed discovery file is refused ==="
setup_fixture; baseline
echo '[]' > "$FIX/d_empty.json"
expect_refusal "T15 empty array" "not a non-empty array" --from-discovery "$FIX/d_empty.json"
echo '[{"name":"openai_wrong","cli_id":"openai/right","notes":"n","status":"active","verified":{}}]' > "$FIX/d_name.json"
expect_refusal "T15 mis-derived name" "each name derived from its cli_id" --from-discovery "$FIX/d_name.json"
echo 'not json' > "$FIX/d_bad.json"
expect_refusal "T15 not JSON" "not a non-empty array" --from-discovery "$FIX/d_bad.json"
expect_refusal "T15 missing file" "is not a file" --from-discovery "$FIX/nope.json"

# ------------------------------------------------------------------ T16
echo "=== T16: receipt misuse is refused ==="
setup_fixture; baseline; api_data "$REAL_ENTRIES"
DISC="$FIX/disc.json"
run_refresh --dump-discovery "$DISC" >/dev/null
review "$DISC" "$FIX/receipt.txt" --sync-seed
{ cat "$FIX/receipt.txt"; echo "extra=1"; } > "$FIX/r_unknown.txt"
expect_refusal "T16 unknown key" "unknown key 'extra'" --from-discovery "$DISC" --receipt "$FIX/r_unknown.txt" --sync-seed
{ cat "$FIX/receipt.txt"; grep '^discovery=' "$FIX/receipt.txt"; } > "$FIX/r_dup.txt"
expect_refusal "T16 duplicate key" "duplicate key 'discovery'" --from-discovery "$DISC" --receipt "$FIX/r_dup.txt" --sync-seed
grep -v '^registry_after=' "$FIX/receipt.txt" > "$FIX/r_missing.txt"
expect_refusal "T16 missing key" "lacks" --from-discovery "$DISC" --receipt "$FIX/r_missing.txt" --sync-seed
expect_refusal "T16 sync_seed mismatch" "sync_seed=yes but this run has sync_seed=no" \
    --from-discovery "$DISC" --receipt "$FIX/receipt.txt"
expect_refusal "T16 dump with dry-run" "cannot be combined" --dump-discovery "$FIX/x.json" --dry-run
expect_refusal "T16 write-receipt without dry-run" "needs --dry-run" --from-discovery "$DISC" --write-receipt "$FIX/r.txt"
expect_refusal "T16 receipt with dry-run" "cannot be combined with --dry-run" \
    --from-discovery "$DISC" --receipt "$FIX/receipt.txt" --dry-run --sync-seed
expect_refusal "T16 receipt without from-discovery" "need --from-discovery" --receipt "$FIX/receipt.txt" --sync-seed
assert_file_not_exists "T16 refused dump wrote nothing" "$FIX/x.json"

# ------------------------------------------------------------------ T17
echo "=== T17: a seed edited after the preview is not replaced ==="
setup_fixture; baseline; api_data "$REAL_ENTRIES"
DISC="$FIX/disc.json"
run_refresh --dump-discovery "$DISC" >/dev/null
review "$DISC" "$FIX/receipt.txt" --sync-seed
jq '.models += [{"name": "hand_added", "cli_id": "hand/added", "notes": "h", "status": "active", "verified": {}}]' \
    "$FIX/$SEED" > "$FIX/seed.edit" && cp "$FIX/seed.edit" "$FIX/$SEED"
rc=0; out="$(run_refresh --from-discovery "$DISC" --receipt "$FIX/receipt.txt" --sync-seed)" || rc=$?
assert_exit_nonzero_rc "T17 publish reports the held seed" "$rc"
assert_eq "T17 registry published" "$(rcpt "$FIX/receipt.txt" registry_after)" "$(sha "$FIX/$REGISTRY")"
rc=0; cmp -s "$FIX/seed.edit" "$FIX/$SEED" || rc=1
assert_exit_zero_rc "T17 seed keeps the edit" "$rc"
assert_contains "T17 warning names the seed change" "changed since the preview — not replaced" "$out"
rc=0; review "$DISC" "$FIX/receipt2.txt" --sync-seed || rc=$?
assert_exit_zero_rc "T17 re-preview exits 0" "$rc"
assert_contains "T17 re-preview: no registry change" "no registry change" "$out"
assert_contains "T17 re-preview shows the seed diff" "[REMOVE] hand_added (hand/added)" "$out"
rc=0; out="$(run_refresh --from-discovery "$DISC" --receipt "$FIX/receipt2.txt" --sync-seed)" || rc=$?
assert_exit_zero_rc "T17 seed-only publish exits 0" "$rc"
assert_eq "T17 seed published" "$(rcpt "$FIX/receipt2.txt" seed_after)" "$(sha "$FIX/$SEED")"

# ------------------------------------------------------------------ T19
echo "=== T19: receipt and dump outputs never alias the registry, seed or discovery ==="
setup_fixture; baseline; api_data "$REAL_ENTRIES"
DISC="$FIX/disc.json"
run_refresh --dump-discovery "$DISC" >/dev/null
cp "$DISC" "$FIX/disc.orig"
ln -s "$FIX/$REGISTRY" "$FIX/reg_link.txt"
ln "$FIX/$SEED" "$FIX/seed_hard.txt"
ln -s "$FIX/$SEED" "$FIX/seed_link.json"
mkdir -p "$FIX/linkdir_target"
ln -s "$FIX/aitasks/metadata" "$FIX/meta_dir_link"
# receipt_alias <label> <path> <message part> — the preview refuses that receipt path.
receipt_alias() {
    expect_refusal "T19 receipt $1" "$3" --from-discovery "$DISC" --dry-run --write-receipt "$2"
    local rc=0; cmp -s "$FIX/disc.orig" "$DISC" || rc=1
    assert_exit_zero_rc "T19 receipt $1: discovery file byte-identical" "$rc"
}
receipt_alias "-> registry (direct)" "$FIX/$REGISTRY" "same file as"
receipt_alias "-> registry (relative ..)" "aitasks/metadata/../metadata/models_opencode.json" "same file as"
receipt_alias "-> registry (symlink)" "$FIX/reg_link.txt" "symbolic link"
receipt_alias "-> registry (symlinked dir)" "$FIX/meta_dir_link/models_opencode.json" "same file as"
receipt_alias "-> seed (hard link)" "$FIX/seed_hard.txt" "same file as"
receipt_alias "-> discovery file" "$DISC" "same file as"
receipt_alias "-> a directory" "$FIX/linkdir_target" "is a directory"
expect_refusal "T19 dump -> registry" "same file as" --dump-discovery "$FIX/$REGISTRY"
expect_refusal "T19 dump -> seed (symlink)" "symbolic link" --dump-discovery "$FIX/seed_link.json"
expect_refusal "T19 dump -> seed (hard link)" "same file as" --dump-discovery "$FIX/seed_hard.txt"
expect_refusal "T19 dump -> missing directory" "does not exist" --dump-discovery "$FIX/nodir/d.json"
rm -f "$FIX/$SEED" "$FIX/seed_hard.txt"; cp "$FIX/registry.orig" "$FIX/$REGISTRY"
rc=0; out="$(run_refresh --dump-discovery seed/models_opencode.json)" || rc=$?
assert_exit_nonzero_rc "T19 dump -> absent seed path refused" "$rc"
assert_file_not_exists "T19 dump -> absent seed path: no seed created" "$FIX/$SEED"

# ------------------------------------------------------------------ T20
echo "=== T20: a reviewed seed write without seed/ is refused before any write ==="
setup_fixture; baseline; api_data "$REAL_ENTRIES"
DISC="$FIX/disc.json"
run_refresh --dump-discovery "$DISC" >/dev/null
review "$DISC" "$FIX/receipt.txt" --sync-seed
rm -rf "$FIX/seed"
rc=0; out="$(run_refresh --from-discovery "$DISC" --dry-run --sync-seed --write-receipt "$FIX/r2.txt")" || rc=$?
assert_exit_nonzero_rc "T20 preview refuses a seed receipt" "$rc"
assert_contains "T20 preview names seed/" "seed/ directory does not exist" "$out"
assert_file_not_exists "T20 no receipt written" "$FIX/r2.txt"
rc=0; out="$(run_refresh --from-discovery "$DISC" --receipt "$FIX/receipt.txt" --sync-seed)" || rc=$?
assert_exit_nonzero_rc "T20 publish refuses" "$rc"
assert_contains "T20 publish names seed/" "seed/ directory does not exist" "$out"
rc=0; cmp -s "$FIX/registry.orig" "$FIX/$REGISTRY" || rc=1
assert_exit_zero_rc "T20 registry byte-identical" "$rc"
rc=0; out="$(run_refresh --sync-seed)" || rc=$?
assert_exit_zero_rc "T20 an unreviewed --sync-seed run still only warns" "$rc"
assert_contains "T20 the unreviewed warning" "seed/ directory not found" "$out"

# ------------------------------------------------------------------ T21
echo "=== T21: the preview tells an absent key from an explicit null ==="
setup_fixture; api_data "$REAL_ENTRIES"
run_refresh >/dev/null
jq '(.models[] | select(.name == "openai_gpt_6_3_astra")) += {"extra_null": null}' "$FIX/$REGISTRY" > "$FIX/r.tmp" \
    && mv "$FIX/r.tmp" "$FIX/$REGISTRY"
DISC="$FIX/disc.json"
run_refresh --dump-discovery "$DISC" >/dev/null
rc=0; review "$DISC" "$FIX/receipt.txt" || rc=$?
assert_exit_zero_rc "T21 preview exits 0" "$rc"
assert_contains "T21 the dropped null field is reported" "[FIELD] openai_gpt_6_3_astra.extra_null: null -> (absent)" "$out"
assert_not_contains "T21 not reported as unchanged" "no registry change" "$out"

# ------------------------------------------------------------------ T22
echo "=== T22: an output path replaced after the initial check is still refused ==="
# The paths pass the check at startup and are swapped for aliases while the
# run works (during discovery, or while the preview renders the seed).
setup_fixture; baseline; api_data "$REAL_ENTRIES"
printf 'ln -s "%s" "%s"\n' "$FIX/$REGISTRY" "$FIX/dump_late.json" > "$FIX/api_hook.sh"
expect_refusal "T22 dump -> symlink to the registry after the check" "symbolic link" \
    --dump-discovery "$FIX/dump_late.json"

setup_fixture; baseline; api_data "$REAL_ENTRIES"
mkdir -p "$FIX/out"
printf 'rm -rf "%s" && ln -s "%s" "%s"\n' "$FIX/out" "$FIX/aitasks/metadata" "$FIX/out" > "$FIX/api_hook.sh"
expect_refusal "T22 dump -> directory swapped for the metadata dir" "same" \
    --dump-discovery "$FIX/out/models_opencode.json"

setup_fixture; baseline; api_data "$REAL_ENTRIES"
DISC="$FIX/disc.json"
run_refresh --dump-discovery "$DISC" >/dev/null
printf 'ln -s "%s" "%s"\n' "$FIX/$REGISTRY" "$FIX/receipt_late.txt" > "$FIX/jq_hook.sh"
expect_refusal "T22 receipt -> symlink to the registry after the check" "symbolic link" \
    --from-discovery "$DISC" --dry-run --sync-seed --write-receipt "$FIX/receipt_late.txt"
rm -f "$FIX/jq_hook.done"
printf 'ln "%s" "%s"\n' "$FIX/$SEED" "$FIX/receipt_hard.txt" > "$FIX/jq_hook.sh"
expect_refusal "T22 receipt -> hard link to the seed after the check" "same file as" \
    --from-discovery "$DISC" --dry-run --sync-seed --write-receipt "$FIX/receipt_hard.txt"

# ------------------------------------------------------------------ T23
echo "=== T23: the output check validates the path the writer renames to ==="
# A link (or a directory) on the output path points at the metadata dir while
# the writer resolves and stages, and is restored before its last-moment check.
# The write lands at the destination resolved once up front, or is refused —
# never at the registry.
setup_fixture; baseline; api_data "$REAL_ENTRIES"
mkdir -p "$FIX/scratchdir"; ln -s "$FIX/scratchdir" "$FIX/lnk"
printf 'ln -sfn "%s" "%s"\n' "$FIX/aitasks/metadata" "$FIX/lnk" > "$FIX/mv_hook.sh"
printf 'ln -sfn "%s" "%s"\n' "$FIX/scratchdir" "$FIX/lnk" > "$FIX/mktemp_hook.sh"
rc=0; out="$(run_refresh --dump-discovery "$FIX/lnk/models_opencode.json")" || rc=$?
assert_file_exists "T23a the link was swapped during the write" "$FIX/mktemp_hook.done"
assert_untouched "T23a linked output directory"
assert_exit_zero_rc "T23a dump written" "$rc"
assert_file_exists "T23a dump at the destination resolved up front" "$FIX/scratchdir/models_opencode.json"

setup_fixture; baseline; api_data "$REAL_ENTRIES"
mkdir -p "$FIX/scratchdir"
printf 'mv "%s" "%s.real" && ln -s "%s" "%s"\n' "$FIX/scratchdir" "$FIX/scratchdir" "$FIX/aitasks/metadata" "$FIX/scratchdir" > "$FIX/mv_hook.sh"
printf 'rm "%s" && mv "%s.real" "%s"\n' "$FIX/scratchdir" "$FIX/scratchdir" "$FIX/scratchdir" > "$FIX/mktemp_hook.sh"
expect_refusal "T23b directory swapped for a link while staging" "changed while this run was working" \
    --dump-discovery "$FIX/scratchdir/models_opencode.json"
assert_file_exists "T23b the directory was swapped during the write" "$FIX/mktemp_hook.done"
assert_eq "T23b no staging temp left in the metadata dir" "" \
    "$(find "$FIX/aitasks/metadata" -name '.models_opencode.json.*' -print)"

echo "=== Isolation: the inherited TASK_DIR registry was never touched ==="
rc=0; cmp -s "$SENTINEL/snapshot.json" "$SENTINEL/metadata/models_opencode.json" || rc=$?
assert_exit_zero_rc "outside registry named by the inherited TASK_DIR is byte-identical" "$rc"

echo ""
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]]
