#!/usr/bin/env bash
# test_review_hold_pick_sequence.sh - The review cycle through the real verbs.
#
# Drives the shipped CLI — aitask_gate.sh (archive-ready, review-hold,
# review-requested, resume-point, recorded-pass, status, append),
# aitask_gate_record.sh, and aitask_query_files.sh inflight — through the
# sequences task-workflow writes, one fresh task per case:
#
#   (a) crash at Step 8            (b) re-open + repeated interruptions
#   (c) plan re-approved           (d) abort
#   (e) normal completion          (f) full second cycle after an abort
#   (g) second cycle, no abort     (h1-h3) malformed ledger, self-heal outcomes
#   (i) never requested            (j) attended Codex: no new approval path
#   (k) append failure at Step 8 entry, then in the request itself
#   (m) failed request append with a prior request and a re-approved plan
#   (n) failed request append after a completed earlier review
#   (o) missing plan approval      (p) no usable Python
#   (q) the request line before a `pending` re-open
#
# Fault injection: an in-progress rebase in the project's git-dir. That is a
# real production failure (a wedged data sync) — `assert_task_data_writable`
# refuses every append while every READ verb keeps working, which is exactly
# the "recorder exits 0 but nothing landed" state the skill must detect. The
# control for every injected case is the same write without the injection.
#
# Landed confirmation: `landed_verdict` implements the skill's Step 8 rule
# over two `aitask_gate.sh status` outputs — the append landed iff the
# `review_requested:` line now reads `pass` with an attempt greater than the
# one before (0 when the line was absent or carried no attempt).
#
# Run: bash tests/test_review_hold_pick_sequence.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
. "$PROJECT_DIR/tests/lib/asserts.sh"
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

PASS=0
FAIL=0
TOTAL=0

GATE="$PROJECT_DIR/.aitask-scripts/aitask_gate.sh"
RECORD="$PROJECT_DIR/.aitask-scripts/aitask_gate_record.sh"
QUERY="$PROJECT_DIR/.aitask-scripts/aitask_query_files.sh"
PY="$( . "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh" 2>/dev/null; resolve_python 2>/dev/null || true)"
if [[ -z "$PY" ]]; then
    echo "SKIP: no python interpreter (review-hold / review-requested are Python-only)"
    exit 0
fi

TMP="$(mktemp -d "${TMPDIR:-/tmp}/test_review_hold_XXXXXX")"
trap 'rm -rf "$TMP"' EXIT
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"
run_tmpdir_init test_review_hold_pick_sequence "$TMP"

PROJ="$(cd "$TMP" && pwd -P)/proj"
mkdir -p "$PROJ/aitasks/metadata" "$PROJ/aiplans" "$PROJ/.codex"
cp "$PROJECT_DIR/.aitask-scripts/gates_reference.yaml" "$PROJ/aitasks/metadata/gates.yaml"
export TASK_DIR="$PROJ/aitasks" PLAN_DIR="$PROJ/aiplans"
export AIT_QUESTIONS_STATE_DIR="$TMP/state"
unset CODEX_THREAD_ID AIT_GIT_SKIP_STATE_CHECK
git -C "$PROJ" init -q -b main
git -C "$PROJ" config user.name t
git -C "$PROJ" config user.email t@example.invalid
git -C "$PROJ" config commit.gpgsign false
git -C "$PROJ" config core.hooksPath .git/hooks
printf 'fixture\n' > "$PROJ/README"
git -C "$PROJ" add README
git -C "$PROJ" commit -q -m fixture

# --- helpers -----------------------------------------------------------------

# Every verb runs from the project root, as `ait` runs it.
G()   { ( cd "$PROJ" && "$GATE" "$@" ); }
REC() { ( cd "$PROJ" && "$RECORD" "$@" ); }
rc_of() { "$@" >/dev/null 2>&1; echo $?; }
hold()    { rc_of G review-hold "$1"; }
fresh()   { rc_of G review-requested "$1"; }
rpass()   { rc_of G recorded-pass "$1" "$2"; }
resume()  { G resume-point "$1" 2>/dev/null; }
archive() { G archive-ready "$1" 2>/dev/null | head -1; }
req_line() { G status "$1" 2>/dev/null | grep '^review_requested:' || true; }
blocks()  { grep -c "gate:$2\*\*" "$TASK_DIR/t$1_demo.md" 2>/dev/null || true; }
inflight_line() { ( cd "$PROJ" && "$QUERY" inflight 2>/dev/null ) | grep "^INFLIGHT:$1|" || true; }

# new_task <id> [gates-csv]
new_task() {
    local gates="${2:-}"
    {
        printf -- '---\npriority: high\nstatus: Implementing\n'
        [[ -n "$gates" ]] && printf 'gates: [%s]\n' "$gates"
        printf -- '---\n\nBody for t%s.\n' "$1"
    } > "$TASK_DIR/t$1_demo.md"
    printf 'Plan for t%s.\n' "$1" > "$PLAN_DIR/p$1_demo.md"
}
# put <id> <gate> <status> — a fixture block, not a workflow write.
put() { G append "$1" "$2" "$3" type=human >/dev/null 2>&1; }

# inject <cmd...> — run one command while the data git-dir is mid-rebase.
inject() {
    mkdir -p "$PROJ/.git/rebase-merge"
    "$@"
    local rc=$?
    rmdir "$PROJ/.git/rebase-merge"
    return "$rc"
}

# _attempt <status-line> — the attempt of a terminal line, else 0.
_attempt() {
    local line="$1"
    if [[ "$line" =~ ^review_requested:\ (pass|fail|skip|error)\ \(attempt\ ([0-9]+) ]]; then
        echo "${BASH_REMATCH[2]}"
    else
        echo 0
    fi
}
# landed_verdict <before-line> <after-line> — the skill's Step 8 rule.
landed_verdict() {
    local a0 a1
    a0="$(_attempt "$1")"
    if [[ "$2" =~ ^review_requested:\ pass\ \(attempt\ ([0-9]+) ]]; then
        a1="${BASH_REMATCH[1]}"
        (( a1 > a0 )) && { echo landed; return; }
    fi
    echo "not landed"
}

# The skill's Step 8 writes, verbatim in shape.
step8_invalidate() {   # top of Step 8 (every profile)
    if [[ "$(rpass "$1" review_approved)" == 0 ]]; then
        REC "$1" review_approved pending type=human note=new-review-cycle >/dev/null 2>&1
    fi
}
step8_request() {      # immediately before the question (record_gates)
    REC "$1" review_requested pass type=human 2>/dev/null
}

# --- cases -------------------------------------------------------------------

echo "--- (a) crash at Step 8 ---"
new_task 101 tests_pass
put 101 plan_approved pass; put 101 tests_pass pass
step8_invalidate 101; step8_request 101 >/dev/null
assert_eq "(a) archive-ready still ALL_PASS" "ALL_PASS" "$(archive 101)"
assert_eq "(a) hold active" "0" "$(hold 101)"
assert_eq "(a) resume IMPLEMENT" "IMPLEMENT" "$(resume 101)"
assert_eq "(a) display fresh" "0" "$(fresh 101)"
assert_contains "(a) inflight line unchanged in shape" "|IMPLEMENT|ALL_PASS" "$(inflight_line 101)"

echo "--- (b) re-open, then second and third interruptions ---"
new_task 102 tests_pass
put 102 plan_approved pass; put 102 tests_pass pass; put 102 review_requested pass
# Re-entry IMPLEMENT, first time: fresh -> display re-open.
if [[ "$(fresh 102)" == 0 ]]; then
    REC 102 review_requested pending type=human note=reentered-implementation >/dev/null 2>&1
fi
assert_eq "(b) re-open stops the display" "1" "$(fresh 102)"
for n in 2 3; do
    [[ "$(fresh 102)" == 0 ]] && REC 102 review_requested pending type=human >/dev/null 2>&1
    assert_eq "(b) interruption $n: hold kept" "0" "$(hold 102)"
    assert_eq "(b) interruption $n: ALL_PASS" "ALL_PASS" "$(archive 102)"
    assert_eq "(b) interruption $n: IMPLEMENT" "IMPLEMENT" "$(resume 102)"
done
assert_eq "(b) exactly one re-open was written" "1" \
    "$(grep -c 'status=pending' "$TASK_DIR/t102_demo.md")"

echo "--- (c) plan re-approved after the request ---"
new_task 103
put 103 plan_approved pass; put 103 review_requested pass; put 103 plan_approved pass
assert_eq "(c) hold kept" "0" "$(hold 103)"
assert_eq "(c) IMPLEMENT" "IMPLEMENT" "$(resume 103)"
assert_eq "(c) not display-fresh" "1" "$(fresh 103)"

echo "--- (d) abort ---"
new_task 104
put 104 plan_approved pass; put 104 review_requested pass
# task-abort.md: plan_approved fail; review_approved re-open only if it passed.
REC 104 plan_approved fail type=human note=aborted >/dev/null 2>&1
[[ "$(rpass 104 review_approved)" == 0 ]] && \
    REC 104 review_approved pending type=human note=aborted >/dev/null 2>&1
assert_eq "(d) hold kept" "0" "$(hold 104)"
assert_eq "(d) PLAN" "PLAN" "$(resume 104)"
assert_eq "(d) no review_approved block written (none had passed)" "0" "$(blocks 104 review_approved)"

echo "--- (e) normal completion ---"
new_task 105
put 105 plan_approved pass; step8_invalidate 105; step8_request 105 >/dev/null
put 105 review_approved pass
assert_eq "(e) hold released" "1" "$(hold 105)"
assert_eq "(e) POSTIMPL" "POSTIMPL" "$(resume 105)"
assert_eq "(e) archival route preserved (ungated -> NO_GATES)" "NO_GATES" "$(archive 105)"

echo "--- (f) full second cycle after an abort ---"
new_task 106 tests_pass
put 106 plan_approved pass; put 106 tests_pass pass; put 106 review_requested pass
put 106 review_approved pass
REC 106 plan_approved fail type=human note=aborted >/dev/null 2>&1
[[ "$(rpass 106 review_approved)" == 0 ]] && \
    REC 106 review_approved pending type=human note=aborted >/dev/null 2>&1
assert_eq "(f) abort re-opened the approval" "1" "$(rpass 106 review_approved)"
# The re-opened approval no longer stands: the hold is back on before any new
# request, so Check 4 withholds archival though every active gate passes.
assert_eq "(f) after abort: ALL_PASS" "ALL_PASS" "$(archive 106)"
assert_eq "(f) after abort: hold" "0" "$(hold 106)"
assert_eq "(f) after abort: PLAN" "PLAN" "$(resume 106)"
put 106 plan_approved pass
assert_eq "(f) re-planned: ALL_PASS" "ALL_PASS" "$(archive 106)"
assert_eq "(f) re-planned: hold" "0" "$(hold 106)"
assert_eq "(f) re-planned: IMPLEMENT" "IMPLEMENT" "$(resume 106)"
n_before="$(blocks 106 review_approved)"
step8_invalidate 106
assert_eq "(f) Step 8 invalidation is a no-op (already pending)" "$n_before" "$(blocks 106 review_approved)"
step8_request 106 >/dev/null
assert_eq "(f) new cycle: hold" "0" "$(hold 106)"
assert_eq "(f) new cycle: IMPLEMENT" "IMPLEMENT" "$(resume 106)"
assert_eq "(f) new cycle: ALL_PASS yet archival withheld by the hold" "ALL_PASS" "$(archive 106)"
put 106 review_approved pass
assert_eq "(f) approved: hold released" "1" "$(hold 106)"
assert_eq "(f) approved: POSTIMPL" "POSTIMPL" "$(resume 106)"

echo "--- (g) second cycle without an abort ---"
new_task 107 tests_pass
put 107 plan_approved pass; put 107 tests_pass pass; put 107 review_requested pass
put 107 review_approved pass
put 107 plan_approved pass
assert_eq "(g) previous approval still recorded" "0" "$(rpass 107 review_approved)"
# A manual reset leaves the earlier approval standing: nothing has re-opened
# it yet, so it still releases the hold (the documented limit of a reset made
# without an abort).
assert_eq "(g) before Step 8: the standing approval releases the hold" "1" "$(hold 107)"
step8_invalidate 107
assert_eq "(g) invalidation landed" "1" "$(rpass 107 review_approved)"
# Between the invalidation and the new request (a crash here): the hold is on.
assert_eq "(g) invalidated, no request yet: ALL_PASS" "ALL_PASS" "$(archive 107)"
assert_eq "(g) invalidated, no request yet: hold" "0" "$(hold 107)"
assert_eq "(g) invalidated, no request yet: IMPLEMENT" "IMPLEMENT" "$(resume 107)"
step8_request 107 >/dev/null
assert_eq "(g) IMPLEMENT" "IMPLEMENT" "$(resume 107)"
assert_eq "(g) hold" "0" "$(hold 107)"

echo "--- (h) malformed ledger: the POSTIMPL self-heal ---"
malformed() {   # plan, request, approval, plan, request — no invalidation
    new_task "$1"
    put "$1" plan_approved pass; put "$1" review_requested pass
    put "$1" review_approved pass; put "$1" plan_approved pass
    put "$1" review_requested pass
}
self_heal() { REC "$1" review_approved pending type=human note=superseded-by-review-request; }

malformed 108
assert_eq "(h) before: hold" "0" "$(hold 108)"
assert_eq "(h) before: POSTIMPL" "POSTIMPL" "$(resume 108)"
self_heal 108 >/dev/null 2>&1
assert_eq "(h1) write landed: resume-point IMPLEMENT" "IMPLEMENT" "$(resume 108)"

malformed 109
register() { printf '[mcp_servers.aitask_questions]\ncommand = "x"\n' > "$PROJ/.codex/config.toml"; }
unregister() { : > "$PROJ/.codex/config.toml"; }
codex() { CODEX_THREAD_ID=thread-1 "$@"; }
register
( cd "$PROJ" && codex "$RECORD" 109 review_approved pending type=human \
    note=superseded-by-review-request ) >/dev/null 2>&1
# The fixture's plan pass carries no receipt (UNBOUND), so attended Codex
# demotes IMPLEMENT: the route must follow the value actually returned.
assert_eq "(h2) write landed, attended Codex: resume-point PLAN" "PLAN" \
    "$( cd "$PROJ" && codex "$GATE" resume-point 109 2>/dev/null )"
assert_eq "(h2) other agents: IMPLEMENT" "IMPLEMENT" "$(resume 109)"
unregister

malformed 110
rc="$(rc_of inject self_heal 110)"
assert_eq "(h3) failed write: recorder still exits 0" "0" "$rc"
assert_eq "(h3) failed write: approval still recorded" "0" "$(rpass 110 review_approved)"
assert_eq "(h3) failed write: hold still active" "0" "$(hold 110)"
assert_eq "(h3) failed write: resume-point still POSTIMPL (skill stops in-flight)" \
    "POSTIMPL" "$(resume 110)"

echo "--- (i) never requested ---"
new_task 111 tests_pass
put 111 plan_approved pass; put 111 tests_pass pass
assert_eq "(i) no hold" "1" "$(hold 111)"
assert_eq "(i) not fresh" "1" "$(fresh 111)"
assert_eq "(i) ALL_PASS" "ALL_PASS" "$(archive 111)"
assert_eq "(i) IMPLEMENT" "IMPLEMENT" "$(resume 111)"
assert_eq "(i) inflight unchanged" \
    "INFLIGHT:111|$TASK_DIR/t111_demo.md|IMPLEMENT|ALL_PASS" "$(inflight_line 111)"

echo "--- (j) attended Codex: every new write accepted, no new approval path ---"
register
new_task 112
put 112 plan_approved pass
for args in "review_requested pass" "review_approved pending note=new-review-cycle" \
            "review_requested pending note=reentered-implementation" \
            "review_approved pending note=superseded-by-review-request" \
            "review_approved pending note=aborted"; do
    # shellcheck disable=SC2086
    rc="$( cd "$PROJ" || exit 1; codex "$GATE" append 112 $args type=human >/dev/null 2>&1; echo $? )"
    assert_eq "(j) accepted without evidence: $args" "0" "$rc"
done
n_app="$(blocks 112 review_approved)"
rc="$( cd "$PROJ" || exit 1; codex "$GATE" append 112 review_approved pass type=human >/dev/null 2>&1; echo $? )"
assert_eq "(j) evidence-less review_approved pass still refused" "3" "$rc"
assert_eq "(j) refused approval wrote nothing" "$n_app" "$(blocks 112 review_approved)"
unregister

echo "--- (k) append failure at Step 8 entry ---"
new_task 113
put 113 plan_approved pass; put 113 review_requested pass; put 113 review_approved pass
put 113 plan_approved pass
n_before="$(blocks 113 review_approved)"; hold_before="$(hold 113)"
rc="$(rc_of inject REC 113 review_approved pending type=human note=new-review-cycle)"
assert_eq "(k) invalidation: recorder exits 0" "0" "$rc"
assert_eq "(k) invalidation: no block appended" "$n_before" "$(blocks 113 review_approved)"
assert_eq "(k) invalidation: approval still recorded (request precondition false)" \
    "0" "$(rpass 113 review_approved)"
assert_eq "(k) invalidation: hold unchanged" "$hold_before" "$(hold 113)"
# Control: the same write without the injection lands.
REC 113 review_approved pending type=human note=new-review-cycle >/dev/null 2>&1
assert_eq "(k) control: invalidation lands" "1" "$(rpass 113 review_approved)"
before="$(req_line 113)"
rc="$(rc_of inject step8_request 113)"
assert_eq "(k) request: recorder exits 0" "0" "$rc"
assert_eq "(k) request: verdict not landed" "not landed" "$(landed_verdict "$before" "$(req_line 113)")"
# The control above re-opened the old approval, so it no longer stands and the
# hold is on even though this cycle's request never landed.
assert_eq "(k) request: hold on (the re-opened approval no longer stands)" \
    "0" "$(hold 113)"

echo "--- (m) failed request append: prior request + re-approved plan ---"
new_task 114
put 114 plan_approved pass; put 114 review_requested pass; put 114 plan_approved pass
before="$(req_line 114)"
rc="$(rc_of inject step8_request 114)"
assert_eq "(m) recorder exits 0" "0" "$rc"
assert_eq "(m) recorded-pass review_requested exits 0 — why it is not the check" \
    "0" "$(rpass 114 review_requested)"
assert_eq "(m) verdict not landed (attempt still 1)" "not landed" \
    "$(landed_verdict "$before" "$(req_line 114)")"
before="$(req_line 114)"
step8_request 114 >/dev/null
assert_eq "(m) retry: landed" "landed" "$(landed_verdict "$before" "$(req_line 114)")"
assert_contains "(m) retry: attempt 2" "attempt 2" "$(req_line 114)"
assert_eq "(m) retry: display fresh" "0" "$(fresh 114)"
assert_eq "(m) retry: hold" "0" "$(hold 114)"

echo "--- (n) failed request append after a completed earlier review ---"
new_task 115
put 115 plan_approved pass; put 115 review_requested pass; put 115 review_approved pass
put 115 plan_approved fail; put 115 review_approved pending; put 115 plan_approved pass
before="$(req_line 115)"
inject step8_request 115 >/dev/null 2>&1
assert_eq "(n) not landed" "not landed" "$(landed_verdict "$before" "$(req_line 115)")"
assert_eq "(n) hold kept by the re-opened approval" "0" "$(hold 115)"
before="$(req_line 115)"
step8_request 115 >/dev/null
assert_eq "(n) retry: landed" "landed" "$(landed_verdict "$before" "$(req_line 115)")"
assert_eq "(n) retry: hold" "0" "$(hold 115)"

echo "--- (o) missing plan approval ---"
new_task 116
assert_eq "(o) no request line before" "" "$(req_line 116)"
flag=0
for round in 1 2; do
    # The skill's precondition: flag unset AND no review approval recorded.
    if [[ "$flag" != 1 && "$(rpass 116 review_approved)" == 1 ]]; then
        before="$(req_line 116)"
        step8_request 116 >/dev/null
        verdict="$(landed_verdict "$before" "$(req_line 116)")"
        [[ "$round" == 1 ]] && assert_eq "(o) landed (attempt 1 > 0)" "landed" "$verdict"
        [[ "$verdict" == landed ]] && flag=1
    fi
done
assert_eq "(o) not display-eligible — why freshness is not the check" "1" "$(fresh 116)"
assert_eq "(o) hold ignores plan_approved" "0" "$(hold 116)"
assert_eq "(o) exactly one request block after two rounds" "1" "$(blocks 116 review_requested)"

echo "--- (p) no usable Python ---"
STUBS="$TMP/stubs"
mkdir -p "$STUBS/path" "$TMP/nohome"
printf '#!/bin/sh\nexit 1\n' > "$STUBS/exit1"
printf '#!/bin/sh\necho "Traceback (most recent call last):" >&2\nexit 1\n' > "$STUBS/path/python3"
chmod +x "$STUBS/exit1" "$STUBS/path/python3"
no_python() { AIT_PYTHON="$STUBS/exit1" HOME="$TMP/nohome" PATH="$STUBS/path:$PATH" "$@"; }
new_task 117
put 117 plan_approved pass
flag=0
for round in 1 2; do
    if [[ "$flag" != 1 ]]; then
        before="$(no_python G status 117 2>/dev/null | grep '^review_requested:' || true)"
        no_python REC 117 review_requested pass type=human >/dev/null 2>&1
        after="$(no_python G status 117 2>/dev/null | grep '^review_requested:' || true)"
        [[ "$(landed_verdict "$before" "$after")" == landed ]] && flag=1
    fi
    assert_eq "(p) round $round: landed via the bash status path" "1" "$flag"
done
assert_eq "(p) exactly one request block after two rounds" "1" "$(blocks 117 review_requested)"
assert_eq "(p) review-requested degrades to exit 1" "1" "$(rc_of no_python G review-requested 117)"
assert_eq "(p) review-hold degrades to exit 1" "1" "$(rc_of no_python G review-hold 117)"
before="$(no_python G status 117 2>/dev/null | grep '^review_requested:' || true)"
no_python inject REC 117 review_requested pass type=human >/dev/null 2>&1
after="$(no_python G status 117 2>/dev/null | grep '^review_requested:' || true)"
assert_eq "(p) failed append without Python: not landed" "not landed" \
    "$(landed_verdict "$before" "$after")"

echo "--- (q) the request line before a pending re-open ---"
new_task 118
put 118 plan_approved pass; put 118 review_requested pass; put 118 review_requested pending
before="$(req_line 118)"
assert_contains "(q) the re-opened line carries no attempt" "review_requested: pending" "$before"
assert_eq "(q) A0 is 0" "0" "$(_attempt "$before")"
inject step8_request 118 >/dev/null 2>&1
assert_eq "(q) failed append: not landed (line still pending)" "not landed" \
    "$(landed_verdict "$before" "$(req_line 118)")"
step8_request 118 >/dev/null
assert_eq "(q) real append: landed" "landed" "$(landed_verdict "$before" "$(req_line 118)")"
assert_contains "(q) real append: attempt 2" "attempt 2" "$(req_line 118)"

echo "--- landed_verdict self-check ---"
assert_eq "verdict: absent -> pass 1" "landed" "$(landed_verdict "" "review_requested: pass (attempt 1, run x)")"
assert_eq "verdict: pass 1 -> pass 1" "not landed" \
    "$(landed_verdict "review_requested: pass (attempt 1, run x)" "review_requested: pass (attempt 1, run x)")"
assert_eq "verdict: absent -> absent" "not landed" "$(landed_verdict "" "")"
assert_eq "verdict: pass 1 -> pending" "not landed" \
    "$(landed_verdict "review_requested: pass (attempt 1, run x)" "review_requested: pending (run y)")"

echo ""
echo "========================="
echo "Results: $PASS/$TOTAL passed, $FAIL failed"
if [[ "$FAIL" -gt 0 ]]; then
    exit 1
else
    echo "All tests PASSED"
fi
