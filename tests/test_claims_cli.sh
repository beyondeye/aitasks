#!/usr/bin/env bash
#
# CLI contract for aitask_claims.sh (declared file claims).
#
# The Python tests (tests/test_file_claims.py) drive lib/file_claims.py
# in-process; this file drives the SHELL WRAPPER: main-checkout resolution,
# the output lines and exit statuses of every verb, a write from a linked
# worktree landing in the main checkout's store, restamp's approval-check
# handoff, and the snapshot round trip.
#
# Assertions run at top level in the parent shell, so the file-backed counters
# are not needed.

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=lib/asserts.sh
source "$SCRIPT_DIR/lib/asserts.sh"
# shellcheck source=lib/run_tmpdir.sh
source "$SCRIPT_DIR/lib/run_tmpdir.sh"

PASS=0; FAIL=0; TOTAL=0
run_tmpdir_init test_claims_cli
trap run_tmpdir_cleanup EXIT

CLAIMS="$REPO_ROOT/.aitask-scripts/aitask_claims.sh"

export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.invalid
export GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.invalid

REPO="$RUN_TMPDIR/repo"
mkdir -p "$REPO/aitasks" "$REPO/aiplans"
git -C "$REPO" init -q
printf '.aitask-gates/\naitasks/\naiplans/\n' > "$REPO/.gitignore"
git -C "$REPO" add .gitignore && git -C "$REPO" commit -qm init
printf -- '---\nstatus: Implementing\n---\n\n# t11\n' > "$REPO/aitasks/t11_x.md"
write_plan() {
    printf -- '---\nTask: t11_x.md\n---\n\n# Plan\n\n## Files to change\n\n%s\n\n## Steps\n\n- [ ] step\n' \
        "$1" > "$REPO/aiplans/p11_x.md"
}
write_plan '- `a.py` (new)'
git -C "$REPO" worktree add -q "$RUN_TMPDIR/wt" -b side

# run <dir> <script> args... -> sets OUT and RC
run() {
    local dir="$1"; shift
    OUT="$(cd "$dir" && "$@" 2>/dev/null)"
    RC=$?
}
digest() {
    python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("approved_plan_digest"))' \
        "$REPO/.aitask-gates/11/claims/declared.json"
}

echo "=== aitask_claims.sh CLI contract ==="

assert_eq "wrapper is executable" "0" "$(test -x "$CLAIMS" && echo 0 || echo 1)"

run "$RUN_TMPDIR" "$CLAIMS" scan
assert_eq "outside a repository: exit 1" "1" "$RC"
assert_eq "outside a repository: CLAIMS_ERROR" "CLAIMS_ERROR:no_main_root" "$OUT"

run "$REPO" "$CLAIMS" frobnicate
assert_eq "unknown verb exits 2" "2" "$RC"
run "$REPO" "$CLAIMS" add 11 ../escape.py
assert_eq "a traversal path exits 2" "2" "$RC"
run "$REPO" "$CLAIMS" declare t11
assert_eq "a malformed task id exits 2" "2" "$RC"
run "$REPO" "$CLAIMS" declare 99
assert_eq "a task without a plan exits 2" "2" "$RC"

run "$REPO" "$CLAIMS" declare 11
assert_eq "declare exits 0" "0" "$RC"
assert_eq "declare line" "DECLARED:11|declared|0|1" "$OUT"
run "$REPO" "$CLAIMS" declare 11 --approved
assert_eq "declare --approved line" "DECLARED:11|declared|1|0" "$OUT"

run "$RUN_TMPDIR/wt" "$CLAIMS" add 11 ./src/new.py
assert_eq "add from a linked worktree exits 0" "0" "$RC"
assert_eq "add prints the canonical path" "ADDED:11|src/new.py" "$OUT"
assert_dir_not_exists "the worktree has no store of its own" "$RUN_TMPDIR/wt/.aitask-gates"
assert_contains "the write landed in the main checkout" '"src/new.py"' \
    "$(cat "$REPO/.aitask-gates/11/claims/declared.json")"

run "$REPO" "$CLAIMS" show 11
assert_contains "show: claim line" "CLAIM:11|declared|runtime_proposed" "$OUT"
assert_contains "show: plan entry" "ENTRY:a.py|approved|plan|" "$OUT"
assert_contains "show: runtime entry" "ENTRY:src/new.py|proposed|runtime|" "$OUT"

run "$REPO" "$CLAIMS" path ./a.py
assert_contains "path: one declared row" "ROW:declared|11|a.py|approved|unknown|" "$OUT"
run "$REPO" "$CLAIMS" path nothing.py
assert_eq "path: nothing matched" "PATH_EMPTY:" "$OUT"
run "$REPO" "$CLAIMS" path /abs.py
assert_eq "path: a bad path exits 2" "2" "$RC"

run "$REPO" "$CLAIMS" scan
assert_eq "scan exits 0" "0" "$RC"
assert_contains "scan: one TASK line" "TASK:11|" "$OUT"
assert_contains_re "scan: final SCAN line" "SCAN:(ok|degraded)\|[0-9.]+\|" "$(printf '%s\n' "$OUT" | tail -n1)"

run "$REPO" "$CLAIMS" scan --max-age 60
first_gen="$(head -n1 "$REPO/.aitask-gates/.claims-scan" 2>/dev/null)"
assert_contains "scan --max-age publishes a snapshot" "GENERATED:" "$first_gen"
first_out="$OUT"
run "$REPO" "$CLAIMS" scan --max-age 60
assert_eq "a re-read prints the same snapshot" "$first_out" "$OUT"
assert_eq "a re-read keeps GENERATED" "$first_gen" "$(head -n1 "$REPO/.aitask-gates/.claims-scan")"

# --- restamp: the approval-check line is handed to Python ---------------------
# A symlink farm of the real scripts with a stub aitask_gate.sh, so the wrapper's
# own approval-check call is what the test controls.
FARM="$RUN_TMPDIR/scripts"
mkdir -p "$FARM"
for entry in "$REPO_ROOT"/.aitask-scripts/*; do
    name="$(basename "$entry")"
    [[ "$name" == "aitask_gate.sh" ]] && continue
    ln -s "$entry" "$FARM/$name"
done
stub_gate() {
    printf '#!/usr/bin/env bash\necho "%s"\n' "$1" > "$FARM/aitask_gate.sh"
    chmod +x "$FARM/aitask_gate.sh"
}

write_plan '- `a.py` (new)'
run "$REPO" "$CLAIMS" declare 11 --approved
approved_digest="$(digest)"
write_plan '- `a.py` (new)
- `b.py` (new)'

stub_gate 'APPROVAL:PROFILE|-|profile pre-answers the step'
run "$REPO" "$FARM/aitask_claims.sh" restamp 11
assert_eq "restamp PROFILE exits 0" "0" "$RC"
assert_eq "restamp PROFILE is unverified" "RESTAMPED:11|unverified|PROFILE" "$OUT"
assert_eq "restamp PROFILE keeps the old digest" "$approved_digest" "$(digest)"

stub_gate 'APPROVAL:FRESH|0123456789abcdef0123456789abcdef|ok'
mkdir -p "$RUN_TMPDIR/empty_state"
OUT="$(cd "$REPO" && AIT_QUESTIONS_STATE_DIR="$RUN_TMPDIR/empty_state" "$FARM/aitask_claims.sh" restamp 11 2>/dev/null)"
RC=$?
assert_eq "restamp FRESH without a state db exits 0" "0" "$RC"
assert_eq "restamp FRESH without a state db is unverified" "RESTAMPED:11|unverified|no_state_db" "$OUT"
assert_eq "restamp FRESH without a state db keeps the old digest" "$approved_digest" "$(digest)"
assert_eq "restamp created no state" "" "$(ls -A "$RUN_TMPDIR/empty_state")"
run "$REPO" "$CLAIMS" show 11
assert_contains "the declaration followed the new list" "ENTRY:b.py|proposed|plan|" "$OUT"
assert_contains "and reads unverified" "approval_unverified" "$OUT"

run "$REPO" "$FARM/aitask_claims.sh" restamp
assert_eq "restamp without an id exits 2" "2" "$RC"

run "$REPO" "$CLAIMS" clear 11
assert_eq "clear line" "CLEARED:11|removed" "$OUT"
run "$REPO" "$CLAIMS" clear 11
assert_eq "clear again" "CLEARED:11|absent" "$OUT"

echo ""
echo "Results: $PASS passed, $FAIL failed (of $TOTAL)"
[[ "$FAIL" -eq 0 ]]
