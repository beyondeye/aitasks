#!/usr/bin/env bash
# test_python_runner_worker_crash.sh — a crashed xdist worker ends the parallel
# lane instead of hanging it (t2438).
#
# The defect: under `--dist loadfile` (and loadscope), pytest-xdist 3.8.0
# replaces a crashed worker by re-queueing the crashed worker's WHOLE workload,
# including files it had already finished. The replacement worker is handed one
# of those finished files — an EMPTY batch — and since a worker only asks for
# more work when a test completes, it never asks again. The crashed file stays
# queued forever, the run sits at ~96% with idle workers, and
# tests/run_all_python_tests.sh never reaches its serial carve-out (seen in
# t2426, where a sitrep test killed worker gw0 under load).
#
# The fix is one runner flag, `--max-worker-restart 0`: no replacement worker,
# so the faulty re-queue path is never reached. This file proves it against
# REAL pytest + xdist (tests/test_python_runner_exit_status.sh pins the argv
# with a stub and cannot).
#
# Main case (the guard): the runner over a fixture whose last file kills its
# worker with os._exit() must finish, exit non-zero, end with the FAILED
# verdict, name the crashed test, and still run its serial carve-out.
#
# Collection case (the guard's second half): a worker that dies while
# collecting has no test to blame, so xdist exits 0 with "no tests ran"; the
# lane's worker-crash guard (tests/lib/pytest_xdist_lane.py, decided on xdist's
# worker-down event) must still make the run FAILED, and the serial carve-out
# must still run.
#
# Display-text case: a PASSING test whose id reads like xdist's worker-down
# line must leave the run green — the guard never matches printed text.
#
# Pre-fix control (informational — never fails this file): the same pool run
# directly WITHOUT the flag. It reports, from evidence, whether the upstream
# hang still reproduces, so the workaround can be revisited when xdist fixes
# it. A setup failure is reported as INCONCLUSIVE, never as either result.
#
# Run: bash tests/test_python_runner_worker_crash.sh
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"

PASS=0
FAIL=0
TOTAL=0

RUNNER="$PROJECT_DIR/tests/run_all_python_tests.sh"

# --- skip gate: real pytest + xdist in the framework venv ------------------
# The probe imports only; it never runs the runner (the code under test).
# shellcheck source=../.aitask-scripts/lib/python_resolve.sh
if ! source "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh" 2>/dev/null; then
    echo "SKIP: .aitask-scripts/lib/python_resolve.sh not sourceable"
    exit 0
fi
if ! PY="$(require_ait_python 2>/dev/null)" || [[ -z "$PY" ]]; then
    echo "SKIP: no aitask python interpreter available"
    exit 0
fi
if ! "$PY" -c "import pytest, xdist" 2>/dev/null; then
    echo "SKIP: pytest + pytest-xdist not installed (ait setup --with-dev)"
    exit 0
fi

# Checked before anything uses it: under `set -u` without `-e`, a failed mktemp
# leaves TMP empty and every fixture path below would resolve to the root.
if ! TMP="$(mktemp -d)" || [[ -z "$TMP" || ! -d "$TMP" ]]; then
    echo "FAIL: could not create a temporary directory (mktemp -d); TMPDIR=${TMPDIR:-<unset>}"
    exit 1
fi
trap 'rm -rf "$TMP"' EXIT

# One environment for both invocations, so they cannot drift apart. Each of
# these, inherited, would mislead without the skip gate's import probe seeing
# it: PYTEST_ADDOPTS=--max-worker-restart=0 makes the control finish and read as
# "the upstream hang is gone"; PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 keeps both
# imports working but stops xdist loading, so pytest rejects -n and exits 4.
PIN_ENV=(env -u PYTEST_ADDOPTS -u PYTEST_PLUGINS -u PYTEST_DISABLE_PLUGIN_AUTOLOAD)

# --- fixture ---------------------------------------------------------------
FIX="$TMP/fix"
mkdir -p "$FIX"
MARKER="$TMP/carve_out_ran"

for i in 1 2 3 4; do
    cat > "$FIX/test_a$i.py" <<'PY'
import time
import unittest


class FastTests(unittest.TestCase):
    def test_one(self):
        time.sleep(0.2)

    def test_two(self):
        time.sleep(0.2)

    def test_three(self):
        time.sleep(0.2)
PY
done

# Sorted LAST, so the worker that runs it has already finished an earlier file:
# that finished file is what xdist re-queues as the replacement's empty batch.
# The unittest base class is load-bearing — it makes the node ids
# test_zz_crash.py::PrecheckTests::<method>, the form the witnesses below match.
cat > "$FIX/test_zz_crash.py" <<'PY'
import os
import time
import unittest


class PrecheckTests(unittest.TestCase):
    def test_a_first(self):
        time.sleep(0.5)

    def test_b_crash(self):
        os._exit(3)

    def test_c_after(self):
        pass
PY

# A serial carve-out basename (the runner matches on basename), so it runs in
# the second phase — which only happens if the parallel phase ended.
cat > "$FIX/test_board_header_row_live.py" <<'PY'
import os
import unittest


class CarveOutTests(unittest.TestCase):
    def test_marks_that_the_serial_phase_ran(self):
        with open(os.environ["CARVE_OUT_MARKER"], "w") as fh:
            fh.write("ran\n")
PY

POOL=("$FIX/test_a1.py" "$FIX/test_a2.py" "$FIX/test_a3.py" "$FIX/test_a4.py"
      "$FIX/test_zz_crash.py")

# --- main case: the runner ends the lane on a worker crash ------------------
test_runner_lane_ends_on_worker_crash() {
    local out rc
    # AIT_TEST_PARALLEL=1 is forced: an inherited 0 would take the serial path
    # and this case would pass without exercising the lane at all.
    out="$(cd "$TMP" && timeout 120 "${PIN_ENV[@]}" AIT_TEST_PARALLEL=1 \
        AIT_TEST_WORKERS=2 CARVE_OUT_MARKER="$MARKER" \
        bash "$RUNNER" --test-dir "$FIX" 2>&1)"
    rc=$?

    assert_contains "the parallel lane ran (not the serial path)" \
        "parallel lane: -n 2 --dist loadfile" "$out"
    if [[ "$rc" -eq 124 ]]; then
        assert_record_fail
        echo "FAIL: the lane hung after the worker crash (timed out at 120s)"
    else
        assert_record_pass
    fi
    assert_exit_nonzero_rc "a crashed worker fails the run" "$rc"
    # Also the proof that xdist loaded and the intended crash happened: a setup
    # failure (e.g. a usage error, exit 4) fails here rather than passing on a
    # non-zero exit alone.
    assert_contains "xdist reports the crash" "crashed while running" "$out"
    assert_contains_re "the crashed test is reported as FAILED" \
        'FAILED .*test_zz_crash\.py::PrecheckTests::test_b_crash( |$)' "$out"
    assert_contains_re "the verdict banner is the last line and says FAILED" \
        '^PYTHON SUITE: FAILED \(runner=pytest, exit=[1-9][0-9]*\)$' \
        "$(printf '%s\n' "$out" | tail -n 1)"
    assert_file_exists "the serial carve-out ran after the crash" "$MARKER"
}

# --- collection crash: no failed test, still a FAILED run -------------------
# A worker that dies while collecting has no test to blame. With restarts off,
# xdist then stops the lane, prints "no tests ran" and exits 0 — without the
# lane's worker-crash guard that run reads PASSED (verified at review, t2438).
# The module kills only gw1, after a pause that lets gw0 send its collection
# first; under heavy load gw0 may be slower, and the run is a FAILED either way.
FIX_COLLECT="$TMP/fix_collect"
mkdir -p "$FIX_COLLECT"
MARKER_COLLECT="$TMP/carve_out_ran_collect"
cat > "$FIX_COLLECT/test_a1.py" <<'PY'
import unittest


class FastTests(unittest.TestCase):
    def test_one(self):
        pass
PY
cat > "$FIX_COLLECT/test_b_collect_crash.py" <<'PY'
import os
import time
import unittest

if os.environ.get("PYTEST_XDIST_WORKER") == "gw1":
    time.sleep(1.5)
    os._exit(3)


class CollectedTests(unittest.TestCase):
    def test_one(self):
        pass
PY
cp "$FIX/test_board_header_row_live.py" "$FIX_COLLECT/"

test_runner_fails_a_collection_time_crash() {
    local out rc
    out="$(cd "$TMP" && timeout 120 "${PIN_ENV[@]}" AIT_TEST_PARALLEL=1 \
        AIT_TEST_WORKERS=2 CARVE_OUT_MARKER="$MARKER_COLLECT" \
        bash "$RUNNER" --test-dir "$FIX_COLLECT" 2>&1)"
    rc=$?

    assert_contains "collect: the parallel lane ran" \
        "parallel lane: -n 2 --dist loadfile" "$out"
    # Proof the intended crash happened (and that xdist loaded): without it a
    # FAILED below could come from anything.
    assert_contains_re "collect: xdist reports the worker down" \
        '\[gw1\] node down: ' "$out"
    assert_contains "collect: the worker-crash guard names the failure" \
        "worker-crash guard: worker(s) went down: gw1" "$out"
    if [[ "$rc" -eq 124 ]]; then
        assert_record_fail
        echo "FAIL: collect: the runner hung after a collection-time crash (timed out at 120s)"
    else
        assert_record_pass
    fi
    assert_exit_nonzero_rc "collect: a worker lost in collection fails the run" "$rc"
    assert_contains_re "collect: the verdict banner is the last line and says FAILED" \
        '^PYTHON SUITE: FAILED \(runner=pytest, exit=[1-9][0-9]*\)$' \
        "$(printf '%s\n' "$out" | tail -n 1)"
    assert_file_exists "collect: the serial carve-out still ran" "$MARKER_COLLECT"
}

# --- display text: a passing test that looks like a worker-down line ------
FIX_TEXT="$TMP/fix_text"
mkdir -p "$FIX_TEXT"
cat > "$FIX_TEXT/test_lookalike.py" <<'PY'
import pytest


@pytest.mark.parametrize("event", ["[gw1] node down: sample event"])
def test_lookalike(event):
    assert event
PY
cp "$FIX_COLLECT/test_a1.py" "$FIX_TEXT/"

test_runner_ignores_worker_down_lookalike_text() {
    local out rc
    out="$(cd "$TMP" && timeout 120 "${PIN_ENV[@]}" AIT_TEST_PARALLEL=1 \
        AIT_TEST_WORKERS=2 bash "$RUNNER" --test-dir "$FIX_TEXT" 2>&1)"
    rc=$?

    assert_contains "lookalike: the parallel lane ran" \
        "parallel lane: -n 2 --dist loadfile" "$out"
    # The lookalike text really reached the output, so a text matcher would
    # have tripped on it.
    assert_contains "lookalike: the test id carries the lookalike text" \
        "[gw1] node down: sample event" "$out"
    assert_exit_zero_rc "lookalike: a passing run stays green" "$rc"
    assert_not_contains "lookalike: the guard does not fire" \
        "worker-crash guard" "$out"
    assert_contains_re "lookalike: the verdict banner says PASSED" \
        '^PYTHON SUITE: PASSED \(runner=pytest, exit=0\)$' \
        "$(printf '%s\n' "$out" | tail -n 1)"
}

# --- pre-fix control: the same pool without the flag ------------------------
# Informational only. PYTHONUNBUFFERED=1 because the runner exports it and this
# direct call does not inherit it: a block-buffered pytest killed by timeout
# loses its unflushed stdout, witness line included. timeout runs WITHOUT
# --foreground, so its signal reaches the whole process group and the idle
# replacement worker dies with the controller.
control_unfixed_lane() {
    local out rc crashed=0 b_failed=0 c_passed=0
    out="$(cd "$TMP" && timeout -k 5 20 "${PIN_ENV[@]}" PYTHONUNBUFFERED=1 \
        "$PY" -m pytest "${POOL[@]}" -v -n 2 --dist loadfile -p no:cacheprovider 2>&1)"
    rc=$?

    # Only xdist prints this, and only on its restart path after the os._exit:
    # it proves xdist loaded AND the intended crash happened.
    grep -qF "replacing crashed worker" <<<"$out" && crashed=1
    grep -qE 'FAILED .*test_zz_crash\.py::PrecheckTests::test_b_crash( |$)' <<<"$out" && b_failed=1
    grep -qE 'PASSED .*test_zz_crash\.py::PrecheckTests::test_c_after( |$)' <<<"$out" && c_passed=1

    if [[ "$rc" -eq 124 && "$crashed" -eq 1 ]]; then
        echo "CONTROL: hang reproduced (xdist re-queue defect still present)"
    elif [[ "$rc" -ne 124 && "$crashed" -eq 1 && "$b_failed" -eq 1 && "$c_passed" -eq 1 ]]; then
        echo "NOTE: xdist no longer hangs on this fixture — the --max-worker-restart 0 workaround can be revisited"
    else
        echo "CONTROL INCONCLUSIVE: rc=$rc crash_witness=$crashed b_crash_failed=$b_failed c_after_passed=$c_passed"
    fi
}

test_runner_lane_ends_on_worker_crash
test_runner_fails_a_collection_time_crash
test_runner_ignores_worker_down_lookalike_text
control_unfixed_lane

echo ""
echo "========================="
echo "Results: $PASS/$TOTAL passed, $FAIL failed"
[[ "$FAIL" -gt 0 ]] && exit 1
echo "All tests PASSED"
