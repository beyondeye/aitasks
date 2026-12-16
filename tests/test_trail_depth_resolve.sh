#!/usr/bin/env bash
# test_trail_depth_resolve.sh — the /aitask-trail Step 0 grammar, executably
# (t1505_4).
#
# Until this file existed the argument matrix lived only as prose in the skill
# template and as substring pins in test_trail_skill_contract.sh. Neither can
# tell you what `--refresh X --deep` actually RESOLVES to — they only prove the
# sentence describing it is still present. These drive the resolver and assert
# the decision.

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

PASS=0
FAIL=0
TOTAL=0

. "$PROJECT_DIR/tests/lib/asserts.sh"

cd "$PROJECT_DIR" || exit 1

RESOLVER="./.aitask-scripts/aitask_trail_depth.sh"

# assert_resolves <label> <expected-stdout> -- <args...>
assert_resolves() {
    local label="$1" expected="$2"
    shift 3  # label, expected, the literal --
    local actual status
    set +e
    actual="$("$RESOLVER" resolve -- "$@" 2>&1)"
    status=$?
    set -e
    TOTAL=$((TOTAL + 1))
    if [[ "$actual" == "$expected" && "$status" -eq 0 ]]; then
        PASS=$((PASS + 1))
    else
        FAIL=$((FAIL + 1))
        echo "FAIL: $label"
        echo "  args:     $*"
        echo "  expected: $(printf '%s' "$expected" | tr '\n' '|')  (exit 0)"
        echo "  actual:   $(printf '%s' "$actual" | tr '\n' '|')  (exit $status)"
    fi
}

# assert_error <label> <expected-ERROR-line> -- <args...>
# Pins BOTH the stdout line and exit 1. An earlier version of the resolver
# captured the operand via `$(...)`, which swallowed the ERROR line into a
# variable and exited 1 with EMPTY stdout — a status-only assertion would have
# passed on it.
assert_error() {
    local label="$1" expected="$2"
    shift 3
    local actual status
    set +e
    actual="$("$RESOLVER" resolve -- "$@" 2>/dev/null)"
    status=$?
    set -e
    TOTAL=$((TOTAL + 1))
    if [[ "$actual" == "$expected" && "$status" -eq 1 ]]; then
        PASS=$((PASS + 1))
    else
        FAIL=$((FAIL + 1))
        echo "FAIL: $label"
        echo "  args:     $*"
        echo "  expected: '$expected' (exit 1)"
        echo "  actual:   '$actual' (exit $status)"
    fi
}

echo "=== Test 1: the accepted grammar matrix ==="

assert_resolves "deep refresh, flag last" \
"MODE:refresh
DEPTH:deep
HANDLE:art:trail-x" -- --refresh art:trail-x --deep

assert_resolves "deep refresh, flag first (position-independent)" \
"MODE:refresh
DEPTH:deep
HANDLE:art:trail-x" -- --deep --refresh art:trail-x

assert_resolves "refresh with no flag is LITE" \
"MODE:refresh
DEPTH:lite
HANDLE:art:trail-x" -- --refresh art:trail-x

assert_resolves "task id + --deep" \
"MODE:create
DEPTH:deep
TARGET:42" -- 42 --deep

assert_resolves "--deep + task id (either order)" \
"MODE:create
DEPTH:deep
TARGET:42" -- --deep 42

assert_resolves "--topics + --deep" \
"MODE:create
DEPTH:deep
TOPICS:130,205" -- --topics 130,205 --deep

assert_resolves "--deep alone is a deep create" \
"MODE:create
DEPTH:deep" -- --deep

assert_resolves "no arguments is a LITE create" \
"MODE:create
DEPTH:lite" --

assert_resolves "--lite is the default, stated explicitly" \
"MODE:create
DEPTH:lite
TARGET:42" -- 42 --lite

echo "=== Test 2: --show does not take a depth, and says so ==="

# DEPTH is the AUTHORING depth. Show authors nothing, so it is n/a -- never
# the caller's flag echoed back. A run told "deep" here could print "deep" for
# a lite or entirely unmarked artifact, contradicting the show flow's contract
# to report the STORED depth.
assert_resolves "plain show reports no authoring depth" \
"MODE:show
DEPTH:n/a
HANDLE:art:trail-x" -- --show art:trail-x

assert_resolves "show + depth flag: still n/a, and the drop is announced" \
"MODE:show
DEPTH:n/a
HANDLE:art:trail-x
NOTE:depth_ignored_for_show" -- --show art:trail-x --deep

assert_resolves "show + --lite is equally n/a" \
"MODE:show
DEPTH:n/a
HANDLE:art:trail-x
NOTE:depth_ignored_for_show" -- --show art:trail-x --lite

echo "=== Test 3: handle normalization and auto-detect ==="

assert_resolves "bare handle without art: prefix is normalized" \
"MODE:refresh
DEPTH:lite
HANDLE:art:trail-x" -- --refresh trail-x

assert_resolves "a bare trail token is ambiguous (skill must ask show/refresh)" \
"MODE:ambiguous_handle
DEPTH:unresolved
HANDLE:art:trail-x" -- trail-x

# The ambiguous state must carry NO usable depth. Emitting "deep" here is how a
# supplied flag leaks into a show the user only chooses afterwards: the skill
# would already hold DEPTH:deep and never reach the show branch's n/a.
assert_resolves "an ambiguous handle withholds the depth even when one is given" \
"MODE:ambiguous_handle
DEPTH:unresolved
HANDLE:art:trail-x" -- trail-x --deep

assert_resolves "...and with --lite too" \
"MODE:ambiguous_handle
DEPTH:unresolved
HANDLE:art:trail-x" -- trail-x --lite

echo "=== Test 3b: re-resolving an ambiguous handle, both branches ==="

# After the show-or-refresh question the skill re-runs the resolver with the
# chosen selector inserted before the handle, keeping the original flags. Both
# outcomes are pinned, because the whole point is that they DIFFER: refresh
# honours the flag, show discards it and says so.
assert_resolves "re-resolved as refresh honours the original --deep" \
"MODE:refresh
DEPTH:deep
HANDLE:art:trail-x" -- --refresh trail-x --deep

assert_resolves "re-resolved as show discards it and announces the drop" \
"MODE:show
DEPTH:n/a
HANDLE:art:trail-x
NOTE:depth_ignored_for_show" -- --show trail-x --deep

assert_resolves "re-resolved as refresh with no flag is lite" \
"MODE:refresh
DEPTH:lite
HANDLE:art:trail-x" -- --refresh trail-x

assert_resolves "re-resolved as show with no flag has no NOTE" \
"MODE:show
DEPTH:n/a
HANDLE:art:trail-x" -- --show trail-x

# The rewrite REPLACES the bare handle token; it does not prepend a selector to
# the untouched list. Pinning the wrong transformation keeps the template's
# wording honest: an instruction to "keep every original argument" produces
# these, and they are hard errors rather than a working fallback.
assert_error "keeping the bare token as well is a mode conflict (show)" \
    "ERROR:conflicting_modes:--show,trail-x" -- --show trail-x trail-x --deep

assert_error "keeping the bare token as well is a mode conflict (refresh)" \
    "ERROR:conflicting_modes:--refresh,trail-x" -- --refresh trail-x trail-x --deep

echo "=== Test 4: conflicts fail closed, never guess ==="

assert_error "--deep with --lite is an error, not a preference" \
    "ERROR:conflicting_depth_flags" -- --deep --lite

assert_error "--lite with --deep (reverse order) is equally an error" \
    "ERROR:conflicting_depth_flags" -- --lite --deep

assert_error "two different mode selectors" \
    "ERROR:conflicting_modes:--refresh,--show" -- --refresh art:trail-a --show art:trail-b

assert_error "a repeated mode selector" \
    "ERROR:repeated_mode:--show" -- --show art:trail-a --show art:trail-b

assert_error "unknown flag" \
    "ERROR:unknown_flag:--bogus" -- --bogus

assert_error "a second bare task id" \
    "ERROR:unexpected_argument:43" -- 42 43

echo "=== Test 5: a depth flag is never eaten as a mode operand ==="

# The whole point: `--refresh --deep` must NOT resolve to a refresh of a handle
# named "--deep". Both of these also guard the silent-abort regression: they
# must print the ERROR line, not merely exit non-zero.
assert_error "--refresh consuming --deep is a missing operand" \
    "ERROR:missing_operand:--refresh" -- --refresh --deep

assert_error "--refresh with nothing after it" \
    "ERROR:missing_operand:--refresh" -- --refresh

assert_error "--show consuming --lite is a missing operand" \
    "ERROR:missing_operand:--show" -- --show --lite

assert_error "--topics consuming --deep is a missing operand" \
    "ERROR:missing_operand:--topics" -- --topics --deep

# ...and not only depth flags. Any dash-leading token in operand position is
# refused, or `--refresh --bogus` resolves "successfully" to the handle
# art:--bogus and a malformed request goes downstream instead of stopping.
assert_error "--refresh will not swallow the -- delimiter" \
    "ERROR:missing_operand:--refresh" -- --refresh --

assert_error "--refresh will not swallow an unknown flag as a handle" \
    "ERROR:missing_operand:--refresh" -- --refresh --bogus

assert_error "--show will not swallow the -- delimiter" \
    "ERROR:missing_operand:--show" -- --show --

assert_error "--show will not swallow a short flag" \
    "ERROR:missing_operand:--show" -- --show -x

assert_error "--topics will not swallow the -- delimiter" \
    "ERROR:missing_operand:--topics" -- --topics --

assert_error "--topics will not swallow an unknown flag" \
    "ERROR:missing_operand:--topics" -- --topics --bogus

# --- t2540: a bare token is a create target only when it is a task id -------
# `/aitask-trail show <handle>` (no dashes) once resolved to MODE:create
# TARGET:show and authored a trail for a task called "show".
assert_error "bare 'show' is not a task id" \
    "ERROR:not_a_task_id:show" -- show
assert_error "bare 'refresh' is not a task id" \
    "ERROR:not_a_task_id:refresh" -- refresh --deep
assert_error "a word is not a task id" \
    "ERROR:not_a_task_id:foo" -- foo
assert_error "a trailing word after a handle-less show is still refused" \
    "ERROR:not_a_task_id:show" -- show 42
assert_resolves "t-prefixed id is a create target" \
"MODE:create
DEPTH:lite
TARGET:t42" -- t42
assert_resolves "child id is a create target" \
"MODE:create
DEPTH:deep
TARGET:16_2" -- 16_2 --deep
assert_resolves "another project's id is a create target" \
"MODE:create
DEPTH:lite
TARGET:proj#42" -- proj#42
# The project grammar is the canonical cross-repo one (lib/cross_repo_notation.py),
# the same that `ait trail member-of` parses: the two must agree on every ref.
assert_resolves "a project name may start with an underscore" \
"MODE:create
DEPTH:lite
TARGET:_app#42" -- _app#42
assert_resolves "a qualified ref whose project starts with trail- is a task, not a handle" \
"MODE:create
DEPTH:lite
TARGET:trail-ui#42" -- trail-ui#42
assert_resolves "a qualified child ref with a t prefix" \
"MODE:create
DEPTH:lite
TARGET:trail-ui#t42_3" -- trail-ui#t42_3
assert_error "uppercase / dotted project names are not refs" \
    "ERROR:not_a_task_id:App.Dev#42" -- App.Dev#42
assert_error "a dotted lowercase project name is not a ref" \
    "ERROR:not_a_task_id:app.dev#42" -- app.dev#42
assert_resolves "a bare trail- handle is still a handle" \
"MODE:ambiguous_handle
DEPTH:unresolved
HANDLE:art:trail-ui" -- trail-ui

# Parity with the gatherer's parser, ref by ref: the resolver accepts exactly the
# refs `membership` accepts.
PARITY_PY="$(source "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh" && require_ait_python)"
for ref in 42 t42 42_3 proj#42 _app#42 trail-ui#t42_3 App.Dev#42 app.dev#42 'proj#' show trail-ui '#42'; do
    gather="$(cd "$PROJECT_DIR/.aitask-scripts/lib" && "$PARITY_PY" -c '
import sys, trail_gather
print("ok" if trail_gather.canonical_id(sys.argv[1], "local") else "bad")' "$ref")"
    if "$RESOLVER" resolve -- "$ref" 2>/dev/null | grep -q '^TARGET:'; then resolver=ok; else resolver=bad; fi
    assert_eq "parity with the gatherer for '$ref'" "$gather" "$resolver"
done

echo "=== Test 6: repeated identical depth flag is not a conflict ==="

assert_resolves "--deep twice agrees with itself" \
"MODE:create
DEPTH:deep" -- --deep --deep

echo "=== Test 6b: the validate verb (wrapper over lib/trail_schema.py) ==="

# The skill must never call lib/trail_schema.py directly: skills invoke .sh
# wrappers, a bare `python3` is not the framework's interpreter, and only
# wrapper paths are on the agents' permission allowlists (Codex/OpenCode carry
# no python allowance at all). These pin that the wrapper exists, resolves an
# interpreter, and passes the validator's protocol AND exit codes through.
VFIX_DIR="$(mktemp -d)"
trap 'rm -rf "$VFIX_DIR"' EXIT


python3 - "$VFIX_DIR" <<'PYFIX'
import json, sys, pathlib
d = pathlib.Path(sys.argv[1])
deep = json.load(open("aidocs/implementation_trail_examples/gate_framework.json"))
deep["rendering_hints"] = {"depth": "deep"}
json.dump(deep, open(d / "deep.json", "w"))
lite = json.loads(json.dumps(deep))
for k in ("observations", "relations", "exclusions"):
    lite.pop(k, None)
for w in lite["waves"]:
    for e in w["entries"]:
        e.pop("evidence_refs", None)
lite["evidence"] = lite["evidence"][:1]
lite["rendering_hints"] = {"depth": "lite"}
json.dump(lite, open(d / "lite.json", "w"))
PYFIX

# assert_validate <label> <expected-exit> <expected-first-token> <args...>
assert_validate() {
    local label="$1" want_exit="$2" want_tok="$3"; shift 3
    local out status
    set +e
    out="$("$RESOLVER" validate "$@" 2>/dev/null)"
    status=$?
    set -e
    local tok="${out%%:*}"
    TOTAL=$((TOTAL + 1))
    if [[ "$status" -eq "$want_exit" && "$tok" == "$want_tok" ]]; then
        PASS=$((PASS + 1))
    else
        FAIL=$((FAIL + 1))
        echo "FAIL: $label"
        echo "  expected: $want_tok (exit $want_exit)"
        echo "  actual:   $tok (exit $status)"
    fi
}

assert_validate "a conforming lite doc under --expect-depth lite" \
    0 "VALID" "$VFIX_DIR/lite.json" --expect-depth lite
assert_validate "a deep doc under --expect-depth lite is rejected" \
    1 "INVALID" "$VFIX_DIR/deep.json" --expect-depth lite
assert_validate "a deep doc under --expect-depth deep validates" \
    0 "VALID" "$VFIX_DIR/deep.json" --expect-depth deep
assert_validate "no assertion keeps the self-declared behaviour" \
    0 "VALID" "$VFIX_DIR/lite.json"
assert_validate "an unknown depth is a usage error, not a silent pass" \
    2 "" "$VFIX_DIR/lite.json" --expect-depth bogus

# `validate` with no file: a usage error (exit 2), not a pass and not a crash.
TOTAL=$((TOTAL + 1))
set +e
"$RESOLVER" validate >/dev/null 2>&1
vstatus=$?
set -e
if [[ "$vstatus" -eq 2 ]]; then
    PASS=$((PASS + 1))
else
    FAIL=$((FAIL + 1))
    echo "FAIL: bare validate should exit 2, got $vstatus"
fi

echo "=== Test 7: usage errors exit 2 ==="

TOTAL=$((TOTAL + 1))
set +e
"$RESOLVER" >/dev/null 2>&1
status=$?
set -e
if [[ "$status" -eq 2 ]]; then
    PASS=$((PASS + 1))
else
    FAIL=$((FAIL + 1))
    echo "FAIL: bare invocation should exit 2, got $status"
fi

TOTAL=$((TOTAL + 1))
set +e
"$RESOLVER" resolve >/dev/null 2>&1   # missing the -- sentinel
status=$?
set -e
if [[ "$status" -eq 2 ]]; then
    PASS=$((PASS + 1))
else
    FAIL=$((FAIL + 1))
    echo "FAIL: missing -- sentinel should exit 2, got $status"
fi

echo ""
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]] || exit 1
