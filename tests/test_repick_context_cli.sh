#!/usr/bin/env bash
# test_repick_context_cli.sh - the agent-side helper aitask_repick_context.sh
# (t2392_1): the builtins-only not-requested short-circuit, the requested
# round trip, the refusal of internal verbs, and that status/release return
# while the detached sweep they spawn is still running.
#
# Run: bash tests/test_repick_context_cli.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd
. "$PROJECT_DIR/tests/lib/asserts.sh"

PASS=0
FAIL=0
TOTAL=0
SWEEP_PIDS=()
WORK_DIRS=()
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"
run_tmpdir_init test_repick_context_cli
cleanup() {
    local pid dir
    for pid in "${SWEEP_PIDS[@]}"; do kill "$pid" 2>/dev/null || true; done
    for dir in "${WORK_DIRS[@]}"; do rm -rf "$dir"; done
    run_tmpdir_cleanup
}
trap cleanup EXIT

HELPER="$PROJECT_DIR/.aitask-scripts/aitask_repick_context.sh"
LIB="$PROJECT_DIR/.aitask-scripts/lib/repick_context.py"
DATA="$PROJECT_DIR/tests/data/repick_context"
BASH_BIN="$(command -v bash)"
PY="$(command -v python3)"

REC=aaaaaaaa
NONCE=11111111
TOKEN=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa

# The store must live outside any checkout (the module refuses otherwise), so
# pick a scratch location with no `.git` in itself or an ancestor. A `.git`
# marker above the default temp dir must not turn this suite into a wall of
# false failures — and when no location qualifies, fail visibly.
has_git_ancestor() {
    local p
    p="$(cd "$1" 2>/dev/null && pwd -P)" || return 0
    while :; do
        [[ -e "$p/.git" || -L "$p/.git" ]] && return 0
        [[ "$p" == "/" ]] && return 1
        p="$(dirname "$p")"
    done
}
# The temp dirs come last: Codex's sandbox creates `/tmp/.git` while it runs a
# command, which can happen at any moment after this check.
BASE=""
for cand in /dev/shm /var/tmp "${TMPDIR:-}" /tmp; do
    [[ -n "$cand" && -d "$cand" && -w "$cand" ]] || continue
    if ! has_git_ancestor "$cand"; then BASE="$cand"; break; fi
done
if [[ -z "$BASE" ]]; then
    echo "FAIL: no scratch location outside a git checkout (/dev/shm, /var/tmp, TMPDIR, /tmp)"
    exit 1
fi
W="$(mktemp -d "$BASE/repick_cli.XXXXXX")"
WORK_DIRS+=("$W")
STORE="$W/store"
PROJ="$W/proj"
mkdir -p "$PROJ"
git -C "$PROJ" init -q
cp "$DATA/claude_basic.jsonl" "$W/t.jsonl"
cp "$DATA/capture_basic.txt" "$W/c.txt"
export AITASKS_REPICK_CONTEXT_DIR="$STORE"
export AITASKS_TEST_MODE=1
unset AITASK_RESTORE_CONTEXT AITASK_RESTORE_RECORD AITASK_RESTORE_NONCE

# Publish one handoff through the coordinator entry point.
"$PY" - "$LIB" "$REC" "$NONCE" "$TOKEN" "$PROJ" "$W" <<'EOF'
import importlib.util, json, sys
lib, rec, nonce, token, proj, w = sys.argv[1:]
spec = importlib.util.spec_from_file_location("repick_context", lib)
rc = importlib.util.module_from_spec(spec); spec.loader.exec_module(rc)
record = {"id": rec, "root": proj, "task_id": "42", "agent_kind": "claudecode",
          "codeagent_session_id": "s", "transcript_path": w + "/t.jsonl",
          "capture_txt": w + "/c.txt"}
ok, reason, _ = rc.prepare_context(record, rec, nonce, budget=5.0, token=token)
print("PREP", ok, reason)
EOF

# Wait for the detached discard to remove the staging dir.
for _ in $(seq 1 60); do
    [[ -e "$STORE/$REC/.staging-$NONCE-$TOKEN" ]] || break
    sleep 0.1
done
snapshot() { (cd "$STORE" && find . -type f -print0 | sort -z | xargs -0 sha256sum); }

echo "=== Test 1: unrequested status short-circuits in shell ==="
out="$(env -i PATH=/nonexistent HOME="$W" AITASKS_REPICK_CONTEXT_DIR=/dev/null/x \
        "$BASH_BIN" "$HELPER" status 5 2>&1)"; rc=$?
assert_eq "unrequested status exit 0" "0" "$rc"
assert_eq "unrequested status line" "NO_PRIOR_CONTEXT:not_requested" "$out"
out="$(env -i PATH=/nonexistent HOME="$W" "$BASH_BIN" "$HELPER" show 5 2>&1)"; rc=$?
assert_eq "unrequested show exit 1" "1" "$rc"
assert_eq "unrequested show line" "NO_PRIOR_CONTEXT:not_requested" "$out"
out="$(env -i PATH=/nonexistent HOME="$W" "$BASH_BIN" "$HELPER" release 5 2>&1)"; rc=$?
assert_eq "unrequested release line" "NOOP:not_requested" "$out"
# Control: the same environment really blocks the interpreter once requested.
env -i PATH=/nonexistent HOME="$W" AITASK_RESTORE_CONTEXT=1 \
    "$BASH_BIN" "$HELPER" status 5 >/dev/null 2>&1; rc=$?
assert_eq "control: requested status cannot start Python here" "1" "$([[ $rc -ne 0 ]] && echo 1 || echo 0)"

echo "=== Test 2: internal verbs are refused before Python ==="
before="$(snapshot)"
for verb in build publish discard "" bogus; do
    out="$(env -i PATH=/nonexistent HOME="$W" AITASK_RESTORE_CONTEXT=1 \
            "$BASH_BIN" "$HELPER" $verb "$REC" "$NONCE" --token "$TOKEN" 2>&1)"; rc=$?
    assert_eq "verb '${verb:-<empty>}' exits 2" "2" "$rc"
    assert_contains "verb '${verb:-<empty>}' prints usage" "usage: aitask_repick_context.sh" "$out"
    AITASK_RESTORE_CONTEXT=1 "$HELPER" $verb "$REC" "$NONCE" --token "$TOKEN" --published-too \
        >/dev/null 2>&1; rc=$?
    assert_eq "verb '${verb:-<empty>}' exits 2 with a real PATH" "2" "$rc"
done
assert_eq "store unchanged after refused verbs" "$before" "$(snapshot)"

echo "=== Test 3: requested round trip ==="
export AITASK_RESTORE_CONTEXT=1 AITASK_RESTORE_RECORD="$REC" AITASK_RESTORE_NONCE="$NONCE"
out="$(cd "$PROJ" && "$HELPER" status 42)"
assert_contains "status reports the handoff" "PRIOR_CONTEXT:$REC|$NONCE|transcript:claudecode,capture|" "$out"
out="$(cd "$PROJ" && "$HELPER" status 43)"
assert_eq "status for another task" "NO_PRIOR_CONTEXT:task_mismatch" "$out"
out="$(cd "$PROJ" && "$HELPER" show 42)"; rc=$?
assert_eq "show exit 0" "0" "$rc"
assert_contains "show prints the header" "UNTRUSTED HISTORICAL EVIDENCE" "$out"
line="$(printf '%s\n' "$out" | grep '^> | ' | awk 'length($0) > 52' | head -n1)"
line="${line#> | }"
out="$(cd "$PROJ" && printf 'safe\n%s\n' "$line" | "$HELPER" leak-check 42 --stdin)"
assert_eq "leak-check flags a verbatim excerpt" "LEAK:-|2" "$out"
out="$(cd "$PROJ" && printf 'a paraphrase only\n' | "$HELPER" leak-check 42 --stdin)"
assert_eq "leak-check passes a paraphrase" "CLEAN" "$out"

echo "=== Test 4: status and release return while their sweep still runs ==="
mark="$W/sweep.mark"
rm -f "$mark"
start=$SECONDS
out="$(cd "$PROJ" && AITASKS_REPICK_CONTEXT_SWEEP_DELAY=5 AITASKS_REPICK_CONTEXT_SWEEP_MARK="$mark" \
        "$HELPER" status 42)"
elapsed=$((SECONDS - start))
assert_contains "status line printed" "PRIOR_CONTEXT:" "$out"
assert_eq "status returned well under the sweep delay" "1" "$([[ $elapsed -lt 4 ]] && echo 1 || echo 0)"
for _ in $(seq 1 30); do [[ -s "$mark" ]] && break; sleep 0.1; done
pid="$(cat "$mark" 2>/dev/null || true)"
[[ -n "$pid" ]] && SWEEP_PIDS+=("$pid")
assert_eq "the status sweep started" "1" "$([[ -n "$pid" ]] && echo 1 || echo 0)"
assert_eq "the status sweep is still running" "0" "$(kill -0 "$pid" 2>/dev/null; echo $?)"
kill "$pid" 2>/dev/null || true

rm -f "$mark"
start=$SECONDS
out="$(cd "$PROJ" && AITASKS_REPICK_CONTEXT_SWEEP_DELAY=5 AITASKS_REPICK_CONTEXT_SWEEP_MARK="$mark" \
        "$HELPER" release 42)"
elapsed=$((SECONDS - start))
assert_eq "release line" "RELEASED:$REC|$NONCE" "$out"
assert_eq "release returned well under the sweep delay" "1" "$([[ $elapsed -lt 4 ]] && echo 1 || echo 0)"
for _ in $(seq 1 30); do [[ -s "$mark" ]] && break; sleep 0.1; done
pid="$(cat "$mark" 2>/dev/null || true)"
[[ -n "$pid" ]] && SWEEP_PIDS+=("$pid")
assert_eq "the release sweep is still running" "0" "$(kill -0 "$pid" 2>/dev/null; echo $?)"
kill "$pid" 2>/dev/null || true
out="$(cd "$PROJ" && "$HELPER" status 42)"
assert_eq "released handoff is gone" "NO_PRIOR_CONTEXT:missing" "$out"

echo ""
echo "========================="
echo "Results: $PASS/$TOTAL passed, $FAIL failed"
[[ "$FAIL" -gt 0 ]] && exit 1
echo "All tests PASSED"
