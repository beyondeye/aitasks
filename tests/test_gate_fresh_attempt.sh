#!/usr/bin/env bash
# test_gate_fresh_attempt.sh - `ait gates run <id> --fresh-attempt` end to end.
#
# A fresh attempt runs every machine gate exactly once (ignoring cached passes,
# retry budgets and the stuck heuristic), never runs human or procedure gates,
# and ends with one ATTEMPT: line that the integration-child workflow binds:
#   ATTEMPT:<id>|set=…|verdict=…|ran=…|not_run=…|kept=…
#
# Every case checks the exact ATTEMPT fields, exact verifier invocation counts
# (each stub appends one line to an invocation log) and the full archive-ready
# answer. The plain run is exercised alongside it as the control: it loops
# within one call and stops on a spent budget, which is why a fresh attempt
# exists. Fixtures run in a NON-git dir, so the code digest is None and the
# stuck heuristic is inert.
#
# Run: bash tests/test_gate_fresh_attempt.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd
. "$PROJECT_DIR/tests/lib/asserts.sh"
. "$PROJECT_DIR/tests/lib/fixture_root.sh"

PASS=0
FAIL=0
TOTAL=0
CLEANUP_DIRS=()
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"
run_tmpdir_init test_gate_fresh_attempt
CLEANUP_DIRS+=("$RUN_TMPDIR")
trap run_tmpdir_cleanup EXIT

ORCH="$PROJECT_DIR/.aitask-scripts/lib/gate_orchestrator.py"
GATE="$PROJECT_DIR/.aitask-scripts/aitask_gate.sh"
WRAPPER="$PROJECT_DIR/.aitask-scripts/aitask_run_gates.sh"
LIB="$PROJECT_DIR/.aitask-scripts/lib"
PY="$( . "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh" 2>/dev/null; resolve_python 2>/dev/null || echo python3)"

# --- fixture helpers -------------------------------------------------------

new_fixture() {
    local tmp
    tmp="$(fixture_mktemp_d test_fresh)" || return 1
    mkdir -p "$tmp/aitasks/metadata"
    echo "$tmp"
}

# stub <dir> <gate> <mode>  -> prints the stub's path
#   pass | fail                exit 0 / 1
#   selfreport_fail            self-appends `fail` under its own gate + run id, exits 0
#   foreign                    appends `pass` under gate g_test with ITS run id, exits 0
#   own_foreign                appends `pass` under its own gate AND under g_test
#                              with the same run id, exits 0
# Every call appends one line to <dir>/inv_<gate>.log first.
stub() {
    local dir="$1" gate="$2" mode="$3" f="$1/stub_$2.sh"
    {
        echo '#!/usr/bin/env bash'
        echo "echo \"\$*\" >> \"$dir/inv_$gate.log\""
        case "$mode" in
            pass) echo 'exit 0' ;;
            fail) echo 'exit 1' ;;
            selfreport_fail)
                echo "\"$GATE\" append \"\$1\" $gate fail run=\"\$3\" attempt=\"\$2\" type=machine >/dev/null 2>&1 || true"
                echo 'exit 0' ;;
            foreign)
                echo "\"$GATE\" append \"\$1\" g_test pass run=\"\$3\" attempt=\"\$2\" type=machine >/dev/null 2>&1 || true"
                echo 'exit 0' ;;
            own_foreign)
                echo "\"$GATE\" append \"\$1\" $gate pass run=\"\$3\" attempt=\"\$2\" type=machine >/dev/null 2>&1 || true"
                echo "\"$GATE\" append \"\$1\" g_test pass run=\"\$3\" attempt=\"\$2\" type=machine >/dev/null 2>&1 || true"
                echo 'exit 0' ;;
        esac
    } > "$f"
    chmod +x "$f"
    echo "$f"
}

write_task() {  # <dir> <id> <gates-csv>
    printf -- '---\nstatus: Implementing\ngates: [%s]\n---\nBody.\n' "$3" > "$1/aitasks/t${2}_x.md"
}

# chain_registry <dir> <build-verifier> <test-verifier> <build-retries> [g_ok-unlocks]
# g_build -> g_test, plus a human g_ok (independent unless g_ok-unlocks given).
chain_registry() {
    local dir="$1" bv="$2" tv="$3" mr="$4" okun="${5:-[]}"
    cat > "$dir/aitasks/metadata/gates.yaml" <<EOF
gates:
  g_ok:
    type: human
    unlocks: $okun
  g_build:
    type: machine
    verifier: $bv
    max_retries: $mr
    unlocks: [g_test]
  g_test:
    type: machine
    verifier: $tv
    max_retries: 0
    unlocks: []
EOF
}

orch() {  # <dir> <id> [flags...]  (stdout+stderr)
    local dir="$1" id="$2"; shift 2
    ( cd "$dir" && TASK_DIR="$dir/aitasks" "$PY" "$ORCH" run "$dir/aitasks/t${id}_x.md" \
        --task-id "$id" --registry "$dir/aitasks/metadata/gates.yaml" "$@" 2>&1 )
}

seed() {  # <dir> <id> <gate> <status> [k=v ...]
    local dir="$1" id="$2"; shift 2
    TASK_DIR="$dir/aitasks" "$GATE" append "$id" "$@" >/dev/null 2>&1
}

archive_ready() { TASK_DIR="$1/aitasks" "$GATE" archive-ready "$2" 2>/dev/null; }

inv() {  # <dir> <gate> -> invocation count so far
    local f="$1/inv_$2.log"
    [[ -f "$f" ]] && wc -l < "$f" | tr -d ' ' || echo 0
}

last_line() { printf '%s\n' "$1" | tail -n 1; }
attempt_count() { printf '%s\n' "$1" | grep -c '^ATTEMPT:'; }
field() {  # <attempt-line> <name>
    printf '%s\n' "$1" | tr '|' '\n' | sed -n "s/^$2=//p"
}
attempt_id_of() { printf '%s\n' "$1" | sed -n 's/^ATTEMPT:\([^|]*\)|.*/\1/p'; }

# assert_attempt <desc> <line> <set> <verdict> <ran> <not_run> <kept>
assert_attempt() {
    local d="$1" l="$2"
    assert_eq "$d: set" "$3" "$(field "$l" set)"
    assert_eq "$d: verdict" "$4" "$(field "$l" verdict)"
    assert_eq "$d: ran" "$5" "$(field "$l" ran)"
    assert_eq "$d: not_run" "$6" "$(field "$l" not_run)"
    assert_eq "$d: kept" "$7" "$(field "$l" kept)"
}

gate_blocks() {  # <dir> <id> <gate> -> that gate's marker lines, verbatim
    grep -F "gate:$3**" "$1/aitasks/t${2}_x.md" || true
}

full_blocks() {  # <dir> <id> <gate> -> that gate's whole blocks (marker + body), verbatim
    awk -v m="gate:$3**" '
        index($0, m) && /^> \*\*/ { inb = 1; print; next }
        inb && /^>/ { print; next }
        { inb = 0 }
    ' "$1/aitasks/t${2}_x.md"
}

run_id_groups_ok() {  # <dir> <id> -> "ok" when every run id has one gate, <=1 running, <=1 terminal
    "$PY" - "$1/aitasks/t${2}_x.md" "$LIB" <<'PYEOF'
import sys
sys.path.insert(0, sys.argv[2])
import gate_ledger as gl
g = {}
for r in gl.parse_gate_run_blocks(open(sys.argv[1], encoding="utf-8").read()):
    g.setdefault(r.run_id, []).append(r)
bad = [rid for rid, bl in g.items()
       if len({b.name for b in bl}) != 1
       or sum(b.status == "running" for b in bl) > 1
       or sum(b.status != "running" for b in bl) > 1]
print("ok" if not bad else "bad: " + ", ".join(bad))
PYEOF
}

# ============================================================
# Test 1: max_retries 0 and 1 controls
# ============================================================
test_budget_controls() {
    local mr
    for mr in 0 1; do
        echo "=== Test 1: budget control, max_retries $mr ==="
        local d; d="$(new_fixture)"
        chain_registry "$d" "$(stub "$d" g_build fail)" "$(stub "$d" g_test pass)" "$mr"
        # No human gate here: an unlocked pending human gate would keep the plain
        # run from printing its blocked: lines.
        write_task "$d" 10 "g_build, g_test"
        local out
        orch "$d" 10 >/dev/null
        assert_eq "mr=$mr plain run loops internally: g_build Δ$((mr + 1))" "$((mr + 1))" "$(inv "$d" g_build)"
        assert_eq "mr=$mr plain run never reaches g_test" "0" "$(inv "$d" g_test)"
        out="$(orch "$d" 10)"
        assert_eq "mr=$mr second plain run: Δ0" "$((mr + 1))" "$(inv "$d" g_build)"
        assert_contains "mr=$mr second plain run: exhausted" \
            "g_build: blocked: exhausted (retry budget spent)" "$out"
        assert_contains "mr=$mr second plain run: dependent blocked upstream" \
            "g_test: blocked: upstream g_build not satisfied" "$out"
        out="$(orch "$d" 10 --fresh-attempt)"
        assert_eq "mr=$mr fresh attempt still runs g_build once (Δ1)" "$((mr + 2))" "$(inv "$d" g_build)"
        assert_eq "mr=$mr fresh attempt does not run g_test" "0" "$(inv "$d" g_test)"
        assert_attempt "mr=$mr fresh" "$(last_line "$out")" machine fail g_build "g_test:upstream_failed" ""
        assert_eq "mr=$mr archive-ready" "BLOCKED:g_build,g_test" "$(archive_ready "$d" 10)"
    done
}

# ============================================================
# Test 2: a stale downstream pass is re-run; human approval kept
# ============================================================
test_stale_downstream_pass() {
    echo "=== Test 2: stale downstream pass re-run, human kept ==="
    local d; d="$(new_fixture)"
    chain_registry "$d" "$(stub "$d" g_build pass)" "$(stub "$d" g_test pass)" 0
    write_task "$d" 20 "g_build, g_test, g_ok"
    seed "$d" 20 g_build pass type=machine
    seed "$d" 20 g_test pass type=machine
    seed "$d" 20 g_ok pass type=human note=approved-by-reviewer
    local ok_before; ok_before="$(full_blocks "$d" 20 g_ok)"
    local out; out="$(orch "$d" 20 --fresh-attempt)"
    assert_eq "g_build re-run (Δ1)" "1" "$(inv "$d" g_build)"
    assert_eq "g_test re-run despite its recorded pass (Δ1)" "1" "$(inv "$d" g_test)"
    assert_attempt "stale pass" "$(last_line "$out")" machine pass "g_build,g_test" "" g_ok
    assert_eq "human gate's blocks untouched, body included" "$ok_before" "$(full_blocks "$d" 20 g_ok)"
    assert_eq "archive-ready" "ALL_PASS" "$(archive_ready "$d" 20)"
    assert_eq "ATTEMPT is the single last line" "1" "$(attempt_count "$out")"
}

# ============================================================
# Test 3: a predecessor broken by a repair blocks its stale dependent
# ============================================================
test_predecessor_broken() {
    echo "=== Test 3: predecessor broken by a repair ==="
    local d; d="$(new_fixture)"
    chain_registry "$d" "$(stub "$d" g_build fail)" "$(stub "$d" g_test pass)" 0
    write_task "$d" 30 "g_build, g_test, g_ok"
    seed "$d" 30 g_build pass type=machine
    seed "$d" 30 g_test pass type=machine
    seed "$d" 30 g_ok pass type=human
    local out; out="$(orch "$d" 30 --fresh-attempt)"
    assert_eq "g_build ran (Δ1)" "1" "$(inv "$d" g_build)"
    assert_eq "g_test not run (Δ0)" "0" "$(inv "$d" g_test)"
    assert_attempt "broken predecessor" "$(last_line "$out")" machine fail g_build "g_test:upstream_failed" g_ok
    assert_eq "stale g_test pass no longer satisfies archive-ready" \
        "BLOCKED:g_build,g_test" "$(archive_ready "$d" 30)"
    assert_contains "not-run record written for g_test" "not_run:upstream_failed" \
        "$(cat "$d/aitasks/t30_x.md")"
}

# ============================================================
# Test 4: interrupted re-entry
# ============================================================
test_interrupted_reentry() {
    echo "=== Test 4: interrupted re-entry ==="
    local d; d="$(new_fixture)"
    chain_registry "$d" "$(stub "$d" g_build pass)" "$(stub "$d" g_test pass)" 0
    write_task "$d" 40 "g_build, g_test, g_ok"
    local old_b="2026-01-01T00:00:00Z-g_build-a1-fa-aaaaaaaaaaaa"
    local old_t="2026-01-01T00:00:01Z-g_test-a1-fa-aaaaaaaaaaaa"
    seed "$d" 40 g_build running run="$old_b" attempt=1 type=machine
    seed "$d" 40 g_build pass run="$old_b" attempt=1 type=machine
    seed "$d" 40 g_test running run="$old_t" attempt=1 type=machine
    seed "$d" 40 g_ok pass type=human
    local out; out="$(orch "$d" 40 --fresh-attempt)"
    local line; line="$(last_line "$out")"
    assert_eq "re-entry runs g_build (Δ1)" "1" "$(inv "$d" g_build)"
    assert_eq "re-entry runs g_test (Δ1)" "1" "$(inv "$d" g_test)"
    assert_attempt "re-entry" "$line" machine pass "g_build,g_test" "" g_ok
    assert_not_contains "a new attempt id" "aaaaaaaaaaaa" "$(attempt_id_of "$line")"
    assert_eq "the interrupted run id is left as it was (no terminal)" "1" \
        "$(grep -c "run=$old_t " "$d/aitasks/t40_x.md")"
    assert_eq "archive-ready" "ALL_PASS" "$(archive_ready "$d" 40)"
}

# ============================================================
# Test 6: error vs fail
# ============================================================
test_error_vs_fail() {
    echo "=== Test 6: error vs fail ==="
    local d; d="$(new_fixture)"
    chain_registry "$d" "$d/does/not/exist.sh" "$(stub "$d" g_test pass)" 0
    write_task "$d" 60 "g_build, g_test"
    local out; out="$(orch "$d" 60 --fresh-attempt)"
    assert_attempt "unresolvable verifier" "$(last_line "$out")" machine error g_build "g_test:upstream_error" ""
    assert_contains "ledger records error for g_build" "status=error" "$(gate_blocks "$d" 60 g_build)"
    assert_eq "g_test not run" "0" "$(inv "$d" g_test)"

    d="$(new_fixture)"
    cat > "$d/aitasks/metadata/gates.yaml" <<EOF
gates:
  g_build:
    type: machine
    unlocks: [g_test]
  g_test:
    type: machine
    verifier: $(stub "$d" g_test pass)
    unlocks: []
EOF
    write_task "$d" 61 "g_build, g_test"
    out="$(orch "$d" 61 --fresh-attempt)"
    assert_attempt "empty verifier" "$(last_line "$out")" machine error g_build "g_test:upstream_error" ""
    assert_contains "empty verifier: explicit ledger error" "status=error" "$(gate_blocks "$d" 61 g_build)"
    assert_contains "empty verifier: says why" "no runnable verifier" "$(cat "$d/aitasks/t61_x.md")"
    assert_eq "empty verifier: the run is closed" "None" "$(live_run "$d" 61 g_build)"
}

live_run() {  # <dir> <id> <gate> -> gl.live_run(...) as text
    "$PY" - "$1/aitasks/t${2}_x.md" "$3" "$LIB" <<'EOF'
import sys
sys.path.insert(0, sys.argv[3])
import gate_ledger as gl
print(gl.live_run(open(sys.argv[1], encoding="utf-8").read(), sys.argv[2]))
EOF
}

# ============================================================
# Test 7: upstream pending (unsigned human predecessor)
# ============================================================
test_upstream_pending() {
    echo "=== Test 7: upstream pending ==="
    local d; d="$(new_fixture)"
    chain_registry "$d" "$(stub "$d" g_build pass)" "$(stub "$d" g_test pass)" 0 "[g_build]"
    write_task "$d" 70 "g_ok, g_build, g_test"
    local out; out="$(orch "$d" 70 --fresh-attempt)"
    assert_attempt "upstream pending" "$(last_line "$out")" machine pending "" \
        "g_build:upstream_pending,g_test:upstream_pending" ""
    assert_eq "g_build not run" "0" "$(inv "$d" g_build)"
    assert_eq "g_test not run" "0" "$(inv "$d" g_test)"
    assert_eq "human gate never written" "" "$(gate_blocks "$d" 70 g_ok)"
}

# ============================================================
# Test 8: set classification
# ============================================================
test_set_classification() {
    echo "=== Test 8: set classification ==="
    local d; d="$(new_fixture)"
    echo "gates: {}" > "$d/aitasks/metadata/gates.yaml"
    printf -- '---\nstatus: Implementing\n---\nBody.\n' > "$d/aitasks/t80_x.md"
    local out; out="$(orch "$d" 80 --fresh-attempt)"
    assert_contains "empty: sentinel line kept" "No gates declared; nothing to do." "$out"
    assert_attempt "empty" "$(last_line "$out")" empty none "" "" ""
    assert_eq "empty: one ATTEMPT line" "1" "$(attempt_count "$out")"

    d="$(new_fixture)"
    chain_registry "$d" x x 0
    write_task "$d" 81 "g_ok"
    seed "$d" 81 g_ok pass type=human
    local before after
    before="$(cksum < "$d/aitasks/t81_x.md")"
    out="$(orch "$d" 81 --fresh-attempt)"
    after="$(cksum < "$d/aitasks/t81_x.md")"
    assert_attempt "nonmachine" "$(last_line "$out")" nonmachine pass "" "" g_ok
    assert_eq "nonmachine: nothing written" "$before" "$after"
    assert_eq "nonmachine: one ATTEMPT line" "1" "$(attempt_count "$out")"
}

# ============================================================
# Test 9 + 11: run-id uniqueness (fixed clock), corrections, the guard race
# ============================================================
test_ids_and_reconcile() {
    echo "=== Test 9/11: run ids, corrections, guarded-append race ==="
    local d; d="$(new_fixture)"
    chain_registry "$d" "$(stub "$d" g_build selfreport_fail)" "$(stub "$d" g_test pass)" 0
    write_task "$d" 90 "g_build, g_test"
    local out
    out="$( cd "$d" && TASK_DIR="$d/aitasks" "$PY" - "$LIB" "$d" <<'EOF'
import os, re, sys
sys.path.insert(0, sys.argv[1])
import gate_ledger as gl
import gate_orchestrator as go

d = sys.argv[2]
task = os.path.join(d, "aitasks", "t90_x.md")
reg = os.path.join(d, "aitasks", "metadata", "gates.yaml")
gl.iso_now = lambda: "2026-01-01T00:00:00Z"  # every id built in this process shares one second

def attempt(tid="90", f=task):
    reports = []
    go.Engine(f, tid, reg, 2, reports).fresh_attempt()
    return reports

def groups(path):
    out = {}
    for r in gl.parse_gate_run_blocks(open(path, encoding="utf-8").read()):
        out.setdefault(r.run_id, []).append(r)
    return out

def check(name, ok):
    print(("OK " if ok else "BAD ") + name)

r1, r2 = attempt(), attempt()
a1, a2 = [l for l in r1 if l.startswith("ATTEMPT:")], [l for l in r2 if l.startswith("ATTEMPT:")]
ids = [l.split("|", 1)[0][len("ATTEMPT:"):] for l in a1 + a2]
check("two attempts, two distinct ids under a fixed clock", len(set(ids)) == 2)
tags = ["fa-" + i.rsplit("-fa-", 1)[1] for i in ids]
g = groups(task)
check("every run id belongs to one gate",
      all(len({b.name for b in bl}) == 1 for bl in g.values()))
check("at most one running and one terminal per run id",
      all(sum(b.status == "running" for b in bl) <= 1
          and sum(b.status != "running" for b in bl) <= 1 for bl in g.values()))
check("every block ends with one of the attempts' tags",
      all(any(rid.endswith(t) for t in tags) for rid in g))
mc = [rid for rid in g if "-mc-" in rid]
check("one correction per attempt, inside the suffix contract",
      len(mc) == 2 and all(any(rid.endswith("-mc-" + t) for t in tags) for rid in mc))
check("a self-report contradicting the exit code gives verdict=error",
      all("|verdict=error|" in l for l in a1 + a2))
check("dependent of the error is not run, with a not-run record",
      all("not_run=g_test:upstream_error" in l for l in a1 + a2)
      and sum("-nr-" in rid for rid in g) == 2)

# --- 11(b): the race on reconcile_terminal itself -----------------------
R = "2026-01-01T00:00:00Z-g_build-a9-fa-bbbbbbbbbbbb"
os.system(f'"{go.GATE_SH}" append 90 g_build running run={R} attempt=9 type=machine >/dev/null 2>&1')
os.system(f'"{go.GATE_SH}" append 90 g_build fail run={R} attempt=9 type=machine >/dev/null 2>&1')
real_status, real_append = go._current_run_status, go._gate_append
fired, calls = [], []
def fake_status(file, run_id, gate=None):
    if run_id == R and gate == "g_build" and not fired:
        fired.append(1)
        return "running"
    return real_status(file, run_id, gate)
def spy(task_id, gate, status, *, only_if_running=None, **fields):
    calls.append((gate, status, only_if_running, fields.get("run")))
    return real_append(task_id, gate, status, only_if_running=only_if_running, **fields)
go._current_run_status, go._gate_append = fake_status, spy
reports = []
res = go.reconcile_terminal("90", task, "g_build", R, "pass", 9, reports, run_tag="fa-bbbbbbbbbbbb")
go._current_run_status, go._gate_append = real_status, real_append
check("race: the guarded append was reached", any(c[2] == R for c in calls))
check("race: the guarded write did nothing (own run still fail)",
      real_status(task, R, "g_build") == "fail")
mc_calls = [c for c in calls if c[3] and c[3].endswith("-mc-fa-bbbbbbbbbbbb")]
check("race: exactly one correction, suffixed", len(mc_calls) == 1)
check("race: correction recorded as error",
      bool(mc_calls) and real_status(task, mc_calls[0][3], "g_build") == "error")
check("race: returns error", res == "error")
# control: same state, no fake -> direct mismatch branch, no guarded append
calls.clear()
go._gate_append = spy
res = go.reconcile_terminal("90", task, "g_build", R, "pass", 9, [], run_tag="fa-bbbbbbbbbbbb")
go._gate_append = real_append
check("control: no guarded append on an already-terminal run",
      not any(c[2] for c in calls))
check("control: still returns error", res == "error")
EOF
)"
    local n_ok n_bad
    n_ok="$(printf '%s\n' "$out" | grep -c '^OK ')"
    n_bad="$(printf '%s\n' "$out" | grep -c '^BAD ')"
    printf '%s\n' "$out" | grep '^BAD ' || true
    assert_eq "ids/reconcile: all 14 checks ran" "14" "$((n_ok + n_bad))"
    assert_eq "ids/reconcile: no check failed" "0" "$n_bad"
}

# ============================================================
# Test 11 (c)(d): writes that do not land
# ============================================================
test_unconfirmed_writes() {
    echo "=== Test 11c/d: unconfirmed writes ==="
    local d; d="$(new_fixture)"
    chain_registry "$d" "$(stub "$d" g_build pass)" "$(stub "$d" g_test pass)" 0
    write_task "$d" 95 "g_build, g_test"
    local mode out
    for mode in drop_all drop_pending; do
        [[ "$mode" == drop_pending ]] && chain_registry "$d" "$(stub "$d" g_build fail)" "$(stub "$d" g_test pass)" 0
        out="$( cd "$d" && TASK_DIR="$d/aitasks" "$PY" - "$LIB" "$d" "$mode" <<'EOF'
import os, sys
sys.path.insert(0, sys.argv[1])
import gate_orchestrator as go
d, mode = sys.argv[2], sys.argv[3]
real = go._gate_append
def drop(task_id, gate, status, **kw):
    if mode == "drop_all" or status == "pending":
        return None
    return real(task_id, gate, status, **kw)
go._gate_append = drop
reports = []
go.Engine(os.path.join(d, "aitasks", "t95_x.md"), "95",
          os.path.join(d, "aitasks", "metadata", "gates.yaml"), 2, reports).fresh_attempt()
print("\n".join(reports))
EOF
)"
        if [[ "$mode" == drop_all ]]; then
            assert_eq "drop_all: verifier not started (Δ0)" "0" "$(inv "$d" g_build)"
            assert_attempt "drop_all" "$(last_line "$out")" machine error g_build "g_test:upstream_error" ""
            assert_contains "drop_all: says why" "running marker could not be recorded" "$out"
        else
            assert_attempt "drop_pending keeps the not_run cause" "$(last_line "$out")" \
                machine error g_build "g_test:upstream_failed" ""
            assert_contains "drop_pending: says why" "not-run record could not be written" "$out"
        fi
    done
}

# ============================================================
# Test 10: usage errors write nothing
# ============================================================
test_usage() {
    echo "=== Test 10: usage ==="
    local d; d="$(new_fixture)"
    chain_registry "$d" "$(stub "$d" g_build pass)" "$(stub "$d" g_test pass)" 0
    write_task "$d" 100 "g_build, g_test"
    local f="$d/aitasks/t100_x.md" reg="$d/aitasks/metadata/gates.yaml"
    local before rc out args
    before="$(cksum < "$f")"
    local -a cases=(
        "run $f --bogus"
        "run $f --gate --bogus"
        "run $f --fresh-attempt --gate"
        "run $f --gate g_build --fresh-attempt"
        "run $f --fresh-attempt --dry-run"
        "run $f --fresh-attempt --registry"
        "run $f --max-parallel x"
        "run $f --gate a --gate b"
        "run $f $f"
        "unlocked $f --bogus"
    )
    for args in "${cases[@]}"; do
        rc=0
        # shellcheck disable=SC2086  # word splitting of the case is the point
        out="$( cd "$d" && TASK_DIR="$d/aitasks" "$PY" "$ORCH" $args 2>&1 )" || rc=$?
        assert_eq "usage '${args#run "$f" }': exit 2" "2" "$rc"
        assert_contains "usage '${args#run "$f" }': says Usage error" "Usage error" "$out"
    done
    assert_eq "usage errors left the task file byte-identical" "$before" "$(cksum < "$f")"
    assert_eq "usage errors ran no verifier" "0" "$(( $(inv "$d" g_build) + $(inv "$d" g_test) ))"

    for args in "--max-parallel 0" "--max-parallel -1" "--max-parallel +2" "--max-parallel 1_0"; do
        rc=0
        # shellcheck disable=SC2086
        out="$( cd "$d" && TASK_DIR="$d/aitasks" "$PY" "$ORCH" run "$f" --registry "$reg" $args --dry-run 2>&1 )" || rc=$?
        assert_eq "'$args' is still accepted (clamped)" "0" "$rc"
    done

    # int() rejects a decimal string longer than the interpreter's digit limit.
    # The limit is pinned here, so the case does not depend on the caller's
    # PYTHONINTMAXSTRDIGITS; interpreters without one have nothing to test.
    if "$PY" -c 'import sys; sys.get_int_max_str_digits' 2>/dev/null; then
        rc=0
        out="$( cd "$d" && PYTHONINTMAXSTRDIGITS=4300 TASK_DIR="$d/aitasks" "$PY" "$ORCH" run "$f" \
            --registry "$reg" --max-parallel "$(printf '9%.0s' $(seq 1 4301))" --dry-run 2>&1 )" || rc=$?
        assert_eq "an over-long --max-parallel is a usage error, not a crash" "2" "$rc"
        assert_contains "over-long --max-parallel: says Usage error" "Usage error" "$out"
    else
        echo "SKIP: over-long --max-parallel (this Python has no int digit limit)"
    fi

    rc=0
    out="$( cd "$d" && TASK_DIR="$d/aitasks" "$PY" "$ORCH" run "$d/aitasks/t999_missing.md" \
        --task-id 999 --registry "$reg" --fresh-attempt 2>&1 )" || rc=$?
    assert_eq "missing task file: exit 1" "1" "$rc"
    assert_not_contains "missing task file: no ATTEMPT line" "ATTEMPT:" "$out"

    rc=0
    out="$( cd "$d" && TASK_DIR="$d/aitasks" "$WRAPPER" run 100 --fresh-attempt 2>&1 )" || rc=$?
    assert_eq "wrapper passes --fresh-attempt through: exit 0" "0" "$rc"
    assert_attempt "wrapper" "$(last_line "$out")" machine pass "g_build,g_test" "" ""
    rc=0
    out="$( cd "$d" && TASK_DIR="$d/aitasks" "$WRAPPER" run 100 --bogus 2>&1 )" || rc=$?
    assert_eq "wrapper: unknown option exits 2" "2" "$rc"
    # Wrapper boundary on a fixture nothing has run on yet.
    d="$(new_fixture)"
    chain_registry "$d" "$(stub "$d" g_build pass)" "$(stub "$d" g_test pass)" 0
    write_task "$d" 100 "g_build, g_test"
    f="$d/aitasks/t100_x.md"
    before="$(cksum < "$f")"
    rc=0
    out="$( cd "$d" && TASK_DIR="$d/aitasks" "$WRAPPER" run 999 --bogus 2>&1 )" || rc=$?
    assert_eq "wrapper: unknown option on a missing task still exits 2" "2" "$rc"
    assert_contains "wrapper: missing task + bad option says Usage error" "Usage error" "$out"
    rc=0
    out="$( cd "$d" && TASK_DIR="$d/aitasks" "$WRAPPER" run 999 --fresh-attempt 2>&1 )" || rc=$?
    assert_eq "wrapper: valid options on a missing task exit 1" "1" "$rc"
    rc=0
    out="$( cd "$d" && TASK_DIR="$d/aitasks" "$WRAPPER" unlocked 100 --bogus 2>&1 )" || rc=$?
    assert_eq "wrapper: unlocked with an unknown option exits 2" "2" "$rc"
    rc=0
    out="$( cd "$d" && TASK_DIR="$d/aitasks" "$WRAPPER" unlocked 999 --bogus 2>&1 )" || rc=$?
    assert_eq "wrapper: unlocked, missing task + bad option exits 2" "2" "$rc"
    rc=0
    out="$( cd "$d" && TASK_DIR="$d/aitasks" "$WRAPPER" unlocked 100 2>&1 )" || rc=$?
    assert_eq "wrapper: plain unlocked still works" "0:g_build" "$rc:$out"
    assert_eq "wrapper boundary checks left the task file byte-identical" "$before" "$(cksum < "$f")"
    assert_eq "wrapper boundary checks ran no verifier" "0" "$(( $(inv "$d" g_build) + $(inv "$d" g_test) ))"
}

# ============================================================
# Test 12: procedure-backed predecessor
# ============================================================
proc_registry() {  # <dir>
    cat > "$1/aitasks/metadata/gates.yaml" <<EOF
gates:
  g_doc:
    type: machine
    kind: procedure
    verifier: $(stub "$1" g_doc pass)
    unlocks: [g_build]
  g_build:
    type: machine
    verifier: $(stub "$1" g_build pass)
    unlocks: [g_test]
  g_test:
    type: machine
    verifier: $(stub "$1" g_test pass)
    unlocks: []
EOF
}

test_procedure_predecessor() {
    echo "=== Test 12: procedure-backed predecessor ==="
    local d; d="$(new_fixture)"
    proc_registry "$d"
    write_task "$d" 120 "g_doc, g_build, g_test"
    seed "$d" 120 g_doc pass type=machine
    local out; out="$(orch "$d" 120 --fresh-attempt)"
    assert_attempt "procedure satisfied" "$(last_line "$out")" machine pass "g_build,g_test" "" g_doc
    assert_eq "procedure satisfied: g_doc never dispatched" "0" "$(inv "$d" g_doc)"

    d="$(new_fixture)"
    proc_registry "$d"
    write_task "$d" 121 "g_doc, g_build, g_test"
    out="$(orch "$d" 121 --fresh-attempt)"
    assert_attempt "procedure pending" "$(last_line "$out")" machine pending "" \
        "g_build:upstream_pending,g_test:upstream_pending" ""
    assert_eq "procedure pending: nothing dispatched" "0" \
        "$(( $(inv "$d" g_doc) + $(inv "$d" g_build) + $(inv "$d" g_test) ))"
    assert_eq "procedure pending: g_doc never written" "" "$(gate_blocks "$d" 121 g_doc)"

    d="$(new_fixture)"
    proc_registry "$d"
    write_task "$d" 122 "g_doc"
    local before; before="$(cksum < "$d/aitasks/t122_x.md")"
    out="$(orch "$d" 122 --fresh-attempt)"
    assert_attempt "procedure only" "$(last_line "$out")" nonmachine pass "" "" ""
    assert_eq "procedure only: nothing written" "$before" "$(cksum < "$d/aitasks/t122_x.md")"
    assert_eq "procedure only: g_doc never dispatched" "0" "$(inv "$d" g_doc)"
}

# ============================================================
# Test 13: unclassifiable gates leave the ledger untouched
# ============================================================
test_unclassifiable() {
    echo "=== Test 13: unclassifiable gates ==="
    local d; d="$(new_fixture)"
    cat > "$d/aitasks/metadata/gates.yaml" <<EOF
gates:
  g_build:
    type: machine
    verifier: $(stub "$d" g_build pass)
    unlocks: [g_test]
  g_test:
    type: machine
    verifier: $(stub "$d" g_test pass)
    unlocks: []
EOF
    write_task "$d" 130 "g_build, g_test, g_ok"
    seed "$d" 130 g_ok pass type=human note=approved-by-reviewer
    local ok_before; ok_before="$(full_blocks "$d" 130 g_ok)"
    assert_contains "fixture: the approval has a body" "Note: approved-by-reviewer" "$ok_before"
    local out; out="$(orch "$d" 130 --fresh-attempt)"
    assert_attempt "registry entry missing" "$(last_line "$out")" machine error "g_build,g_test" "" ""
    assert_eq "registry entry missing: approval byte-identical, body included" "$ok_before" "$(full_blocks "$d" 130 g_ok)"
    assert_contains "registry entry missing: says why" "no usable registry entry" "$out"
    assert_eq "registry entry missing: archive-ready still sees the approval" "ALL_PASS" "$(archive_ready "$d" 130)"

    d="$(new_fixture)"
    stub "$d" g_build pass >/dev/null
    write_task "$d" 131 "g_build, g_test"
    local before; before="$(cksum < "$d/aitasks/t131_x.md")"
    out="$( cd "$d" && TASK_DIR="$d/aitasks" "$PY" "$ORCH" run "$d/aitasks/t131_x.md" \
        --task-id 131 --registry "$d/aitasks/metadata/no_such.yaml" --fresh-attempt 2>&1 )"
    assert_attempt "registry missing" "$(last_line "$out")" machine error "" "" ""
    assert_eq "registry missing: nothing written" "$before" "$(cksum < "$d/aitasks/t131_x.md")"
    assert_eq "registry missing: nothing dispatched" "0" "$(inv "$d" g_build)"
}

# ============================================================
# Test 14: a run id written by another gate
# ============================================================
test_foreign_run_id() {
    local mode
    for mode in foreign own_foreign; do
        echo "=== Test 14: $mode ==="
        local d; d="$(new_fixture)"
        chain_registry "$d" "$(stub "$d" g_build "$mode")" "$(stub "$d" g_test pass)" 0
        write_task "$d" 140 "g_build, g_test"
        local out; out="$(orch "$d" 140 --fresh-attempt)"
        assert_attempt "$mode" "$(last_line "$out")" machine error g_build "g_test:upstream_error" ""
        assert_contains "$mode: reports the conflict" "conflicting ownership" "$out"
        assert_eq "$mode: g_build's run is closed" "None" "$(live_run "$d" 140 g_build)"
        assert_eq "$mode: exactly one engine error for g_build" "1" \
            "$(gate_blocks "$d" 140 g_build | grep -c 'status=error')"
        assert_eq "$mode: archive-ready" "BLOCKED:g_build,g_test" "$(archive_ready "$d" 140)"
        if [[ "$mode" == foreign ]]; then
            assert_eq "foreign: closed under its own run id, no -mc correction" "0" \
                "$(gate_blocks "$d" 140 g_build | grep -c -- '-mc-')"
        else
            assert_eq "own_foreign: one -mc correction" "1" \
                "$(gate_blocks "$d" 140 g_build | grep -c -- '-mc-fa-')"
        fi
    done
}

# ============================================================
# Test 15: the plain run is unchanged for a foreign run id
# ============================================================
# Pins the plain run's PRE-EXISTING behaviour, recorded before this change:
# the foreign block leaves g_build's run open, so the plain run re-dispatches it
# until the loop backstop (budget 2 + 2 gates + 2 = 6). That is a pre-existing
# defect of the plain run, outside this test's scope: it only proves the
# fresh-attempt work did not change the plain run. A fix to the plain run
# changes these expectations on purpose.
test_plain_unchanged() {
    echo "=== Test 15: plain run unchanged (foreign run id) ==="
    local d; d="$(new_fixture)"
    chain_registry "$d" "$(stub "$d" g_build foreign)" /bin/true 0
    write_task "$d" 150 "g_build, g_test"
    local out; out="$(orch "$d" 150)"
    assert_eq "plain: dispatched until the backstop" "6" "$(inv "$d" g_build)"
    assert_eq "plain: report lines unchanged" "6" "$(printf '%s\n' "$out" | grep -c '^  g_build: pass (attempt 1)$')"
    assert_eq "plain: no correction written" "0" "$(gate_blocks "$d" 150 g_build | grep -c 'status=error')"
    assert_eq "plain: run left open, as before" "6" "$(gate_blocks "$d" 150 g_build | grep -c 'status=running')"
}

# ============================================================
# Test 16: a gate declared twice is one gate
# ============================================================
test_duplicate_gate() {
    local okun
    for okun in explicit linear; do
        echo "=== Test 16: duplicate gate ($okun dependencies) ==="
        local d; d="$(new_fixture)"
        local v; v="$(stub "$d" g pass)"
        if [[ "$okun" == explicit ]]; then
            printf 'gates:\n  g:\n    type: machine\n    verifier: %s\n    unlocks: []\n' "$v" \
                > "$d/aitasks/metadata/gates.yaml"
        else
            printf 'gates:\n  g:\n    type: machine\n    verifier: %s\n' "$v" \
                > "$d/aitasks/metadata/gates.yaml"
        fi
        write_task "$d" 160 "g, g"
        local out; out="$(orch "$d" 160 --fresh-attempt)"
        assert_eq "$okun: the verifier runs once" "1" "$(inv "$d" g)"
        assert_attempt "$okun" "$(last_line "$out")" machine pass g "" ""
        assert_eq "$okun: one running and one terminal per run id" "ok" "$(run_id_groups_ok "$d" 160)"
        assert_eq "$okun: no not-run record" "0" "$(gate_blocks "$d" 160 g | grep -c -- '-nr-')"
    done
}

# ============================================================
# Test 17: verifier output that is not UTF-8
# ============================================================
test_non_utf8_output() {
    local code verdict
    for code in 0 1; do
        verdict=pass; [[ "$code" == 1 ]] && verdict=fail
        echo "=== Test 17: non-UTF-8 stdout and stderr, exit $code ==="
        local d; d="$(new_fixture)"
        local v="$d/stub_bytes.sh"
        printf '#!/usr/bin/env bash\necho x >> "%s/inv_g_build.log"\nprintf "\\xff\\xfe\\n"\nprintf "\\xff\\n" >&2\nexit %s\n' \
            "$d" "$code" > "$v"
        chmod +x "$v"
        chain_registry "$d" "$v" "$(stub "$d" g_test pass)" 0
        write_task "$d" 170 "g_build, g_test"
        local out rc=0
        out="$(orch "$d" 170 --fresh-attempt)" || rc=$?
        assert_eq "exit $code: engine exits 0" "0" "$rc"
        assert_eq "exit $code: verifier ran once" "1" "$(inv "$d" g_build)"
        if [[ "$code" == 0 ]]; then
            assert_attempt "exit 0" "$(last_line "$out")" machine pass "g_build,g_test" "" ""
        else
            assert_attempt "exit 1" "$(last_line "$out")" machine fail g_build "g_test:upstream_failed" ""
        fi
        assert_eq "exit $code: g_build's run is closed" "None" "$(live_run "$d" 170 g_build)"
        assert_contains "exit $code: terminal recorded" "status=$verdict" "$(gate_blocks "$d" 170 g_build)"
    done
}

# ============================================================
# Test 18: the append helper cannot be launched
# ============================================================
test_helper_launch_failure() {
    local when
    for when in initial terminal plain; do
        echo "=== Test 18: append helper unavailable ($when) ==="
        local d; d="$(new_fixture)"
        chain_registry "$d" "$(stub "$d" g_build pass)" "$(stub "$d" g_test pass)" 0
        write_task "$d" 180 "g_build, g_test"
        : > "$d/not_executable.sh"
        local before; before="$(cksum < "$d/aitasks/t180_x.md")"
        local out
        out="$( cd "$d" && TASK_DIR="$d/aitasks" "$PY" - "$LIB" "$d" "$when" <<'EOF2'
import os, sys
sys.path.insert(0, sys.argv[1])
import gate_orchestrator as go
d, when = sys.argv[2], sys.argv[3]
task = os.path.join(d, "aitasks", "t180_x.md")
reg = os.path.join(d, "aitasks", "metadata", "gates.yaml")
if when in ("initial", "plain"):
    go.GATE_SH = os.path.join(d, "no_such_helper.sh")        # FileNotFoundError
else:
    real_spawn = go._spawn_verifier
    def spawn_then_break(*a, **kw):
        code = real_spawn(*a, **kw)
        go.GATE_SH = os.path.join(d, "not_executable.sh")    # PermissionError
        return code
    go._spawn_verifier = spawn_then_break
reports = []
eng = go.Engine(task, "180", reg, 2, reports)
try:
    rc = eng.run() if when == "plain" else eng.fresh_attempt()
    print(f"RC:{rc}")
except OSError as exc:
    print(f"RAISED:{type(exc).__name__}")
print("\n".join(reports))
EOF2
)"
        case "$when" in
            initial)
                assert_contains "initial: completes" "RC:0" "$out"
                assert_attempt "initial" "$(last_line "$out")" machine error g_build "g_test:upstream_error" ""
                assert_contains "initial: verifier not started" "running marker could not be recorded" "$out"
                assert_eq "initial: verifier never ran" "0" "$(inv "$d" g_build)"
                assert_eq "initial: task file untouched" "$before" "$(cksum < "$d/aitasks/t180_x.md")" ;;
            terminal)
                assert_contains "terminal: completes" "RC:0" "$out"
                assert_attempt "terminal" "$(last_line "$out")" machine error g_build "g_test:upstream_error" ""
                assert_contains "terminal: says the terminal and its close failed" \
                    "terminal status could not be recorded (closing write failed)" "$out"
                assert_eq "terminal: verifier ran once" "1" "$(inv "$d" g_build)"
                assert_contains "terminal: the running marker had landed" "status=running" \
                    "$(gate_blocks "$d" 180 g_build)" ;;
            plain)
                # The plain run keeps calling the helper directly: unchanged.
                assert_contains "plain: still raises, as before" "RAISED:FileNotFoundError" "$out" ;;
        esac
    done
}

fixture_root_init
assert_fixture_registered "new_fixture dirs land under the registered FIXTURE_ROOT" "$(new_fixture)"

test_budget_controls
test_stale_downstream_pass
test_predecessor_broken
test_interrupted_reentry
test_error_vs_fail
test_upstream_pending
test_set_classification
test_ids_and_reconcile
test_unconfirmed_writes
test_usage
test_procedure_predecessor
test_unclassifiable
test_foreign_run_id
test_plain_unchanged
test_duplicate_gate
test_non_utf8_output
test_helper_launch_failure

for dir in "${CLEANUP_DIRS[@]}"; do rm -rf "$dir"; done

echo ""
echo "========================="
echo "Results: $PASS/$TOTAL passed, $FAIL failed"
[[ "$FAIL" -gt 0 ]] && exit 1
echo "All tests PASSED"
