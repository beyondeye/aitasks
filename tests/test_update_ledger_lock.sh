#!/usr/bin/env bash
# test_update_ledger_lock.sh - aitask_update.sh holds the task's note and gate
# ledger locks across its read-modify-write; materialize-active runs inside
# that writer; a replaced description keeps the live ledgers.
#
# Drives the REAL entry points (aitask_update.sh, aitask_gate.sh,
# aitask_note.sh) against throwaway git fixtures. Interleavings are made
# deterministic with the writer's test-only pause seam
# (AIT_UPDATE_TEST_PAUSE_DIR): the update stops inside its locked section and a
# competing writer is started there, never "at about the same time".
#
# Groups:
#   1  shared lock key mapping
#   2  owned lock set: acquire/extend/release, occupied slot, die releases
#   3  structural: the only set-acquire sites, each after the armed trap; the
#      parent-lock decision; the editor's editable-part wiring
#   4  materialize-active: success / failure / contention / failed contender /
#      completed child / parent termination / the caller-resolved target file
#   5  partial acquisition (batch): gate lock held; parent lock held, also with
#      the parent file absent; no unlocked parent rewrite
#   6  controlled interleavings: note only, gate only, each also with --desc-file
#   7  ledger splice and --validate-only parity (python hidden); parser-only
#      record forms; text after a terminal ledger; empty verbatim replacement
#   8  delayed stdin producer holds no lock
#   9  interactive save: re-read under the lock, three-way merge, recovery file
#      named on every refusal; editable-part edits; ledger text in an edit
#   10 refusal path leaves nothing behind
#   11 supplementary stress (update+note, update+gate, note+gate)
#   12 a committed rename (interactive menu and batch) leaves one file per id
#      in the committed tree, found by a fresh checkout
#   13 the append writers exclude each other: each waits on the other ledger's
#      lock, partial acquisition, the note locks name the writing process, and a
#      gate append during a slow receipt commit
#
# Overrides, for the pre-fix control only:
#   ULL_SCRIPTS=<dir>   the .aitask-scripts tree under test (default: this repo)
#   ULL_GROUPS="6 7p 8" run only these groups (7p = 7's preservation half)
#
# Run: bash tests/test_update_ledger_lock.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd
. "$PROJECT_DIR/tests/lib/asserts.sh"
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"
run_tmpdir_init test_update_ledger_lock
trap run_tmpdir_cleanup EXIT
# Group bodies run in ( ) subshells: keep the counters in a file (t1207).
assert_counters_init

SCRIPTS="${ULL_SCRIPTS:-$PROJECT_DIR/.aitask-scripts}"
GROUPS_SEL="${ULL_GROUPS:-all}"
UPDATE="$SCRIPTS/aitask_update.sh"
GATE="$SCRIPTS/aitask_gate.sh"
NOTE="$SCRIPTS/aitask_note.sh"

# Source the ledger substrate the way the scripts do. task_utils.sh finds its
# sibling libs through SCRIPT_DIR, which here would name tests/.
load_libs() {
    SCRIPT_DIR="$SCRIPTS"
    source "$SCRIPTS/lib/terminal_compat.sh"
    source "$SCRIPTS/lib/task_utils.sh"
    source "$SCRIPTS/lib/ledger_block.sh"
}

want() {  # <group-name>
    [[ "$GROUPS_SEL" == all ]] && return 0
    case " $GROUPS_SEL " in *" $1 "*) return 0 ;; esac
    return 1
}

TMP="$RUN_TMPDIR"
AITASKS_LOCK_DIR="$TMP/locks"
mkdir -p "$AITASKS_LOCK_DIR"
export AITASKS_LOCK_DIR
unset _AIT_RESOLVED_PYTHON

# --- fixture ---------------------------------------------------------------

# The code repo aitask_note.sh reads provenance from (AIT_DIR).
CODE="$TMP/code"
mkdir -p "$CODE"
git -C "$CODE" init -q -b main
git -C "$CODE" config user.email t@example.com
git -C "$CODE" config user.name Test
echo one > "$CODE/f.txt"
git -C "$CODE" add -A && git -C "$CODE" commit -qm first

FX_N=0
# new_fixture -> sets D (the task-data repo, a clone of a bare remote, legacy
# mode). Tasks: 60..69 single; 50 parent of 50_1, 50_2; 99 the note sender.
new_fixture() {
    FX_N=$((FX_N + 1))
    local root="$TMP/fx$FX_N"
    mkdir -p "$root"
    git init -q --bare -b main "$root/remote.git"
    git clone -q "$root/remote.git" "$root/data" 2>/dev/null
    D="$root/data"
    git -C "$D" config user.email t@example.com
    git -C "$D" config user.name Test
    mkdir -p "$D/aitasks/metadata/profiles" "$D/aitasks/t50" "$D/aiplans"
    printf 'name: fast\ndefault_gates: [risk_evaluated]\n' > "$D/aitasks/metadata/profiles/fast.yaml"
    printf 'name: default\n' > "$D/aitasks/metadata/profiles/default.yaml"
    cat > "$D/aitasks/metadata/gates.yaml" <<'EOF'
gates:
  risk_evaluated:
    type: machine
    verifier: aitask-gate-risk
    blocks_dependents: true
EOF
    local id
    for id in 60 61 62 63 64 65 66 67 68 69 99; do
        write_task "$D/aitasks/t${id}_x.md" "Ready" "[risk_evaluated]" "Body for t${id}."
    done
    write_task "$D/aitasks/t50_parent.md" "Implementing" "[]" "Parent body." \
        "children_to_implement: [t50_1, t50_2]"
    write_task "$D/aitasks/t50/t50_1_a.md" "Implementing" "[]" "Child one."
    write_task "$D/aitasks/t50/t50_2_b.md" "Implementing" "[]" "Child two."
    git -C "$D" add -A && git -C "$D" commit -qm tasks
    git -C "$D" push -q origin main 2>/dev/null || true
}

# write_task <path> <status> <gates> <body> [extra frontmatter lines...]
write_task() {
    local path="$1" status="$2" gates="$3" body="$4"
    shift 4
    {
        echo "---"
        echo "priority: medium"
        echo "effort: low"
        echo "depends: []"
        echo "issue_type: bug"
        echo "status: $status"
        echo "labels: []"
        echo "gates: $gates"
        local extra
        for extra in "$@"; do echo "$extra"; done
        echo "created_at: 2026-01-01 10:00"
        echo "updated_at: 2026-01-01 10:00"
        echo "---"
        echo ""
        echo "$body"
    } > "$path"
}

tf() {  # <id> -> the task file path
    case "$1" in
        50) echo "$D/aitasks/t50_parent.md" ;;
        50_1) echo "$D/aitasks/t50/t50_1_a.md" ;;
        50_2) echo "$D/aitasks/t50/t50_2_b.md" ;;
        *) echo "$D/aitasks/t${1}_x.md" ;;
    esac
}
lockd() { echo "$AITASKS_LOCK_DIR/${1}_${2}"; }   # <ns> <key>
no_locks_left() {  # <label>
    local left
    left="$(find "$AITASKS_LOCK_DIR" -mindepth 1 -maxdepth 1 \( -name 'note_*' -o -name 'gate_*' \) 2>/dev/null)"
    assert_eq "$1: no note/gate lock directory left" "" "$left"
}

run_update() { ( cd "$D" && TASK_DIR=aitasks "$UPDATE" "$@" ); }
run_gate()   { ( cd "$D" && TASK_DIR=aitasks "$GATE" "$@" ); }
run_note()   { ( cd "$D" && AIT_DIR="$CODE" "$NOTE" "$@" ); }

# A live holder of <ns>_<key>: a background process that owns the lock through
# the real substrate until $hold/release appears. Sets HOLD_PID / HOLD_DIR.
hold_lock() {  # <ns> <key>
    HOLD_DIR="$(mktemp -d "$TMP/hold.XXXXXX")"
    (
        cd "$D" || exit 1
        load_libs
        ait_ledger_lock_acquire "$1" "$2" "test hold" "test hold"
        : > "$HOLD_DIR/held"
        while [[ ! -e "$HOLD_DIR/release" ]]; do sleep 0.05; done
        ait_ledger_lock_release
    ) >/dev/null 2>&1 &
    HOLD_PID=$!
    synced "holder took $1_$2" "$HOLD_DIR/held"
}

# synced <label> <path> -- wait for a synchronization point and COUNT a miss as
# a failure: a missed pause turns an intended interleaving into a sequential
# run, which would pass for the wrong reason.
synced() {
    if wait_for "$2" 100; then
        assert_record_pass
    else
        assert_record_fail "sync: $1 (never reached $2)"
    fi
}
release_hold() { : > "$HOLD_DIR/release"; wait "$HOLD_PID" 2>/dev/null; }

# Milliseconds from a monotonic clock, portably (BSD date has no %N).
now_ms() {
    "${PYBIN_ANY:-python3}" -c 'import time; print(int(time.monotonic() * 1000))' 2>/dev/null \
        || echo $(( $(date +%s) * 1000 ))
}
PYBIN_ANY="$(command -v python3 2>/dev/null || echo "${HOME:-}/.aitask/venv/bin/python")"

wait_for() {  # <path> [tenths=100]
    local i=0 n="${2:-100}"
    while [[ ! -e "$1" ]]; do
        (( i >= n )) && return 1
        i=$((i + 1)); sleep 0.1
    done
    return 0
}

# Python hidden: scratch HOME, AIT_PYTHON unset, and a PATH that is a farm of
# every executable on the real PATH except python*.
NOPY_BIN="$TMP/nopy_bin"
NOPY_HOME="$TMP/nopy_home"
make_nopy() {
    [[ -d "$NOPY_BIN" ]] && return 0
    mkdir -p "$NOPY_BIN" "$NOPY_HOME"
    local d
    local IFS=:
    for d in $PATH; do
        [[ -d "$d" ]] || continue
        ln -s "$d"/* "$NOPY_BIN"/ 2>/dev/null || true
    done
    rm -f "$NOPY_BIN"/python*
}
nopy() {  # run "$@" with python hidden
    make_nopy
    env -u AIT_PYTHON -u _AIT_RESOLVED_PYTHON HOME="$NOPY_HOME" PATH="$NOPY_BIN" "$@"
}

marker_count() {  # <file> <pattern>
    local n
    n="$(grep -c -- "$2" "$1" 2>/dev/null)" || true
    echo "${n:-0}"
}

PY_OK=false
if command -v python3 >/dev/null 2>&1 || [[ -x "${HOME:-}/.aitask/venv/bin/python" ]]; then
    PY_OK=true
fi

echo "=== aitask_update.sh ledger locks (t2170) ==="

# ============================================================
if want 1; then
echo "--- 1. shared lock key ---"
(
    load_libs
    assert_eq "1a. t1854_14 -> 1854_14" "1854_14" "$(ait_ledger_task_key t1854_14)"
    assert_eq "1b. 1854_14 -> 1854_14" "1854_14" "$(ait_ledger_task_key 1854_14)"
    assert_eq "1c. 42 -> 42" "42" "$(ait_ledger_task_key 42)"
)
fi

# ============================================================
if want 2; then
echo "--- 2. owned lock set ---"
new_fixture
(
    cd "$D" || exit 1
    load_libs
    ait_ledger_lock_set_acquire note 60 "note lock" "note append lock" gate 60 "gate lock" "gate append lock"
    assert_dir_exists "2a. note_60 held" "$(lockd note 60)"
    assert_dir_exists "2a. gate_60 held" "$(lockd gate 60)"
    ait_ledger_lock_set_acquire note 50 "note lock" "note append lock" gate 50 "gate lock" "gate append lock"
    assert_eq "2b. extend: four held" "4" "${#_AIT_LEDGER_LOCK_SET[@]}"
    ait_ledger_lock_release
    assert_dir_not_exists "2b. release: note_60 gone" "$(lockd note 60)"
    assert_dir_not_exists "2b. release: gate_60 gone" "$(lockd gate 60)"
    assert_dir_not_exists "2b. release: note_50 gone" "$(lockd note 50)"
    assert_dir_not_exists "2b. release: gate_50 gone" "$(lockd gate 50)"
)
out="$( cd "$D" && bash -c '
    SCRIPT_DIR="$1"; source "$1/lib/terminal_compat.sh"; source "$1/lib/task_utils.sh"; source "$1/lib/ledger_block.sh"
    ait_ledger_lock_acquire note 61 "note lock" "note append lock"
    ait_ledger_lock_set_acquire gate 61 "gate lock" "gate append lock"
' _ "$SCRIPTS" 2>&1 )"; rc=$?
assert_exit_nonzero_rc "2c. an occupied single slot is refused" "$rc"
assert_contains "2c. ...naming the slot" "single ledger lock slot is in use" "$out"
rm -rf "$(lockd note 61)"
( cd "$D" && bash -c '
    set -e
    SCRIPT_DIR="$1"; source "$1/lib/terminal_compat.sh"; source "$1/lib/task_utils.sh"; source "$1/lib/ledger_block.sh"
    trap "ait_ledger_lock_exit_trap" EXIT
    ait_ledger_lock_set_acquire note 62 "note lock" "note append lock" gate 62 "gate lock" "gate append lock"
    exit 7
' _ "$SCRIPTS" ) >/dev/null 2>&1; rc=$?
assert_eq "2d. a death with the set held keeps its own status" "7" "$rc"
no_locks_left "2d"

# (e) a lock base whose path contains a tab, the separator of a set entry
tab_base="$TMP/locks"$'\t'"tab"; mkdir -p "$tab_base"
out="$( load_libs; AITASKS_LOCK_DIR="$tab_base"
    ait_ledger_lock_task 63
    for ns in note gate; do ait_ledger_lock_set_holds "$ns" 63 && echo "holds-$ns"; done
    ait_ledger_lock_release && echo released )"
assert_eq "2e. the set recognises and releases its locks under a tab path" \
    "holds-note,holds-gate,released" "$(printf '%s\n' "$out" | paste -sd, -)"
assert_eq "2e. ...nothing left behind" "" "$(ls -A "$tab_base")"
rm -rf "$tab_base"; mkdir -p "$tab_base"
new_fixture
( export AITASKS_LOCK_DIR="$tab_base"; run_gate append 60 risk_evaluated pass ) >/dev/null 2>&1; rc=$?
assert_exit_zero_rc "2e. a real gate append succeeds under a tab path" "$rc"
assert_eq "2e. ...and releases both locks" "" "$(ls -A "$tab_base")"
fi

# ============================================================
if want 3; then
echo "--- 3. structural: the only set-acquire sites ---"
sites="$(grep -rn --include='*.sh' 'ait_ledger_lock_set_acquire' "$SCRIPTS" \
    | grep -v '^[^:]*:[0-9]*:[[:space:]]*#' \
    | grep -v '/lib/ledger_block.sh:' || true)"
assert_eq "3a. the set-acquire is called only by ledger_block.sh" "" "$sites"
callers="$(awk '
    /^[a-z_]+\(\) \{/ { fn = $1; sub(/\(\)/, "", fn) }
    /ait_ledger_lock_task/ && $0 !~ /^[[:space:]]*#/ { print fn }
' "$UPDATE" "$GATE" "$NOTE" | LC_ALL=C sort | paste -sd, -)"
assert_eq "3b. update, note and gate take the pair through one helper" \
    "_note_append_inner,_note_read_inner,acquire_gate_lock,update_ledger_extend,update_ledger_lock" "$callers"
others="$(grep -rl --include='*.sh' 'ait_ledger_lock_task' "$SCRIPTS" \
    | grep -vE '/(ledger_block|aitask_update|aitask_gate|aitask_note)\.sh$' || true)"
assert_eq "3b. ...and no other script calls it" "" "$others"
single="$(grep -rnE --include='*.sh' 'ait_ledger_lock_acquire[[:space:]]+"?(note|gate|\$NOTE_NAMESPACE)' "$SCRIPTS" || true)"
assert_eq "3b. ...and none takes a note or gate lock on its own" "" "$single"
# aitask_gate.sh's three sections are pinned by test_gate_lock_characterization.sh.
for spec in "$UPDATE:update_ledger_lock" "$NOTE:_note_append_inner" "$NOTE:_note_read_inner"; do
    armed="$(awk -v fn="${spec##*:}" '
        index($0, fn "() {") == 1 { on = 1; next }
        on && /trap \047.*ait_ledger_lock_exit_trap.*\047 EXIT/ { trap_seen = 1 }
        on && /^[[:space:]]+ait_ledger_lock_task/ { print (trap_seen ? "armed" : "UNARMED"); exit }
    ' "${spec%:*}")"
    assert_eq "3c. ${spec##*:} arms the trap before acquiring" "armed" "$armed"
done
guard="$(awk '/^update_ledger_extend\(\) \{/ {on=1} on && /_AIT_LEDGER_LOCK_SET\[@\]\} > 0/ {print "guarded"; exit}' "$UPDATE")"
assert_eq "3d. update_ledger_extend refuses without a held set" "guarded" "$guard"
# The parent pair is decided from the child id and the resulting status, never
# from whether a parent file exists at that moment.
ext_conds="$(grep -n -B3 'update_ledger_extend "\${' "$UPDATE" | grep -c 'child_completion_due' || true)"
assert_eq "3e. both extend sites are decided by child_completion_due" "2" "$ext_conds"
# The fzf menu is not driven here: pin that its description branch hands the
# editor the editable part (no live ledgers) and records which part it gave.
menu="$(awk '
    /^            description\)$/ { on = 1 }
    on && /ledger_editable_part "\$IS_BASE_DESC"/ { e = 1 }
    on && /IS_BASE_EDITABLE="\$EDITABLE_DESCRIPTION"/ { b = 1 }
    on && /interactive_update_description_direct/ { print ((e && b) ? "editable-first" : "FULL-BODY"); exit }
' "$UPDATE")"
assert_eq "3f. the description editor is given the editable part" "editable-first" "$menu"
assert_contains "3f. ...and the save receives IS_DESC_EDITED" 'IS_DESC_EDITED="$desc_edited"' "$(cat "$UPDATE")"
fi

# ============================================================
if want 4 && [[ "$PY_OK" == true ]]; then
echo "--- 4. materialize-active through the writer ---"
new_fixture
P="aitasks/metadata/profiles"

# (a) success, NOOP, re-materialize
out="$(run_gate materialize-active 60 --profile "$P/fast.yaml" 2>/dev/null)"; rc=$?
assert_exit_zero_rc "4a. fast materializes" "$rc"
assert_eq "4a. one stdout line" "MATERIALIZED:risk_evaluated" "$out"
assert_contains "4a. tuple in the file" "active_gates: [risk_evaluated]" "$(cat "$(tf 60)")"
before="$(cat "$(tf 60)")"
out="$(run_gate materialize-active 60 --profile "$P/fast.yaml" 2>/dev/null)"; rc=$?
assert_eq "4a. re-run is NOOP" "NOOP:unchanged" "$out"
assert_eq "4a. NOOP leaves the file byte-identical" "$before" "$(cat "$(tf 60)")"
out="$(run_gate materialize-active 60 --profile "$P/default.yaml" 2>/dev/null)"; rc=$?
assert_exit_zero_rc "4a. default re-materializes" "$rc"
assert_contains_re "4a. ...one MATERIALIZED line" '^MATERIALIZED:[^[:space:]]+$' "$out"
assert_contains "4a. ...stamped default" "active_gates_profile: default" "$(cat "$(tf 60)")"
no_locks_left "4a"

# (b) failure paths
run_gate materialize-active 61 --profile "$P/fast.yaml" >/dev/null 2>&1
out="$(run_gate materialize-active 61 --profile "$P/missing.yaml" 2>&1 >/dev/null)"; rc=$?
assert_exit_nonzero_rc "4b. missing profile fails" "$rc"
assert_contains "4b. today's reason text" "profile not a readable file: $P/missing.yaml" "$out"
assert_contains "4b. stale tuple cleared" "stale tuple cleared; raw gates: fallback governs" "$out"
assert_not_contains "4b. tuple key removed" "active_gates:" "$(cat "$(tf 61)")"
out="$(run_gate materialize-active 62 --profile "$P/missing.yaml" 2>&1 >/dev/null)"; rc=$?
assert_contains "4b. no prior tuple" "no prior tuple present; raw gates: fallback governs" "$out"
out="$( cd "$D" && nopy env TASK_DIR=aitasks "$GATE" materialize-active 63 --profile "$P/fast.yaml" 2>&1 >/dev/null )"; rc=$?
assert_exit_nonzero_rc "4b. python hidden fails" "$rc"
assert_contains "4b. ...compute failed" "compute failed (python unavailable or invalid profile?)" "$out"
before="$(cat "$(tf 64)")"
out="$(run_gate materialize-active 64 2>&1 >/dev/null)"; rc=$?
assert_exit_nonzero_rc "4b. no --profile refused" "$rc"
assert_contains "4b. ...nothing written" "no profile given — nothing written" "$out"
assert_eq "4b. ...file unchanged" "$before" "$(cat "$(tf 64)")"
no_locks_left "4b"

# (c) contention on the gate lock
run_gate materialize-active 65 --profile "$P/default.yaml" >/dev/null 2>&1
before="$(cat "$(tf 65)")"
hold_lock gate 65
owner_before="$(cat "$(lockd gate 65)/owner" 2>/dev/null)"
out="$(run_gate materialize-active 65 --profile "$P/fast.yaml" 2>&1)"; rc=$?
assert_exit_nonzero_rc "4c. contended materialize fails" "$rc"
assert_contains "4c. lock diagnostic unchanged" "Failed to acquire gate append lock" "$out"
assert_contains "4c. state reported unconfirmed" "no stale-tuple clear was confirmed" "$out"
assert_not_contains "4c. never claims a clear" "stale tuple cleared" "$out"
assert_dir_not_exists "4c. note_65 released" "$(lockd note 65)"
assert_dir_exists "4c. holder's gate lock intact" "$(lockd gate 65)"
assert_eq "4c. holder's owner token intact" "$owner_before" "$(cat "$(lockd gate 65)/owner" 2>/dev/null)"
assert_eq "4c. file byte-identical (old tuple kept)" "$before" "$(cat "$(tf 65)")"
release_hold

# (e) failed contender, then a successful materialization. Writer invocations
# are recorded through a shim in a farm of the script tree.
FARM="$TMP/farm"
mkdir -p "$FARM"
ln -s "$SCRIPTS"/* "$FARM"/ 2>/dev/null
rm -f "$FARM/aitask_update.sh"
ln -s "$SCRIPTS/aitask_update.sh" "$FARM/aitask_update.real.sh"
SHIM_LOG="$TMP/shim.log"
: > "$SHIM_LOG"
cat > "$FARM/aitask_update.sh" <<'EOF'
#!/usr/bin/env bash
printf '%s %s\n' "${ULL_SHIM_TAG:-untagged}" "$*" >> "$ULL_SHIM_LOG"
exec "$(dirname "$0")/aitask_update.real.sh" "$@"
EOF
chmod +x "$FARM/aitask_update.sh"
run_gate materialize-active 66 --profile "$P/default.yaml" >/dev/null 2>&1   # B's prior state
run_update --batch 66 --active-gates risk_evaluated --active-gates-filtered "" \
    --active-gates-profile fast --active-gates-digest 000000000000.000000000000.000000000000 \
    --silent >/dev/null 2>&1                                                  # a stale tuple
PAUSE="$TMP/pause4e"; mkdir -p "$PAUSE"
( cd "$D" && TASK_DIR=aitasks AIT_UPDATE_TEST_PAUSE_DIR="$PAUSE" ULL_SHIM_TAG=B ULL_SHIM_LOG="$SHIM_LOG" \
    "$FARM/aitask_gate.sh" materialize-active 66 --profile "$P/default.yaml" ) >"$TMP/4e_b.out" 2>"$TMP/4e_b.err" &
B_PID=$!
synced "4e. B paused inside its transaction" "$PAUSE/paused"
out="$( cd "$D" && TASK_DIR=aitasks ULL_SHIM_TAG=A ULL_SHIM_LOG="$SHIM_LOG" \
    "$FARM/aitask_gate.sh" materialize-active 66 --profile "$P/fast.yaml" 2>&1 )"; rc=$?
assert_exit_nonzero_rc "4e. A exhausts while B holds the locks" "$rc"
: > "$PAUSE/resume"
wait "$B_PID"; b_rc=$?
assert_exit_zero_rc "4e. B materializes" "$b_rc"
assert_contains "4e. B's default tuple is present" "active_gates_profile: default" "$(cat "$(tf 66)")"
a_mat="$(grep -c '^A .*--materialize-active' "$SHIM_LOG" || true)"
a_clear="$(grep -c '^A .*--clear-active-gates' "$SHIM_LOG" || true)"
assert_eq "4e. A made exactly one materialization invocation" "1" "$a_mat"
assert_eq "4e. A made no recovery (clear) invocation" "0" "$a_clear"
assert_not_contains "4e. gate.sh never invokes --clear-active-gates" \
    "--clear-active-gates" "$(grep -v '^[[:space:]]*#' "$GATE")"
no_locks_left "4e"

# (f) a completed child with a parent
( load_libs; sed_inplace 's/^status: Implementing$/status: Done/' "$(tf 50_1)" )
out="$(run_gate materialize-active 50_1 --profile "$P/default.yaml" 2>"$TMP/4f.err")"; rc=$?
assert_exit_zero_rc "4f. completed child materializes" "$rc"
assert_eq "4f. exactly one stdout line" "1" "$(printf '%s\n' "$out" | grep -c .)"
assert_contains_re "4f. ...the MATERIALIZED line" '^MATERIALIZED:' "$out"
assert_contains "4f. child carries the tuple" "active_gates_profile: default" "$(cat "$(tf 50_1)")"
assert_contains "4f. parent dropped the completed child, as the tuple write always did" \
    "children_to_implement: [t50_2]" "$(cat "$(tf 50)")"
no_locks_left "4f"

# (d) the gate.sh process dies while the writer is inside its transaction
PAUSE="$TMP/pause4d"; mkdir -p "$PAUSE"
( cd "$D" && exec env TASK_DIR=aitasks AIT_UPDATE_TEST_PAUSE_DIR="$PAUSE" \
    "$GATE" materialize-active 67 --profile "$P/fast.yaml" ) >/dev/null 2>"$TMP/4d.err" &
G_PID=$!
synced "4d. the writer paused inside its transaction" "$PAUSE/paused"
upd_pid="$(cat "$PAUSE/paused")"
assert_eq "4d. the gate lock is owned by the writer process" "$upd_pid" "$(cat "$(lockd gate 67)/pid" 2>/dev/null)"
assert_eq "4d. ...and so is the note lock" "$upd_pid" "$(cat "$(lockd note 67)/pid" 2>/dev/null)"
[[ "$upd_pid" != "$G_PID" ]] && assert_record_pass || assert_record_fail "4d. writer pid differs from gate.sh's"
kill -9 "$G_PID" 2>/dev/null; wait "$G_PID" 2>/dev/null
run_note 67 --from 99 --text "during the window" >/dev/null 2>"$TMP/4d_note.err" &
N_PID=$!
sleep 1
assert_eq "4d. the note has not landed while the live writer holds the lock" \
    "0" "$(marker_count "$(tf 67)" 'during the window')"
: > "$PAUSE/resume"
wait "$N_PID"; n_rc=$?
for _ in 1 2 3 4 5 6 7 8 9 10; do kill -0 "$upd_pid" 2>/dev/null || break; sleep 0.2; done
assert_exit_zero_rc "4d. the note lands after the writer" "$n_rc"
assert_contains "4d. the writer's tuple landed" "active_gates: [risk_evaluated]" "$(cat "$(tf 67)")"
assert_eq "4d. the note is kept" "1" "$(marker_count "$(tf 67)" 'during the window')"
no_locks_left "4d"

# (g) the file gate.sh resolves is the file that is computed, written and kept:
# an alternate TASK_DIR with a same-id task in the default tree, and a loose
# archived task.
mkdir -p "$D/alt" "$D/aitasks/archived"
write_task "$D/alt/t70_x.md" "Ready" "[risk_evaluated]" "Alt body."
write_task "$D/aitasks/t70_x.md" "Ready" "[risk_evaluated]" "Default-tree body."
default_before="$(cat "$D/aitasks/t70_x.md")"
out="$( cd "$D" && TASK_DIR=alt "$GATE" materialize-active 70 --profile "$P/fast.yaml" 2>"$TMP/4g.err" )"; rc=$?
assert_exit_zero_rc "4g. alternate TASK_DIR materializes" "$rc"
assert_eq "4g. ...one MATERIALIZED line" "MATERIALIZED:risk_evaluated" "$out"
assert_contains "4g. the alternate-tree file carries the tuple" "active_gates: [risk_evaluated]" "$(cat "$D/alt/t70_x.md")"
assert_eq "4g. the default-tree task of the same id is untouched" "$default_before" "$(cat "$D/aitasks/t70_x.md")"
alt_before="$(cat "$D/alt/t70_x.md")"
out="$( cd "$D" && TASK_DIR=alt "$GATE" materialize-active 70 --profile "$P/fast.yaml" 2>/dev/null )"
assert_eq "4g. alternate TASK_DIR re-run is NOOP" "NOOP:unchanged" "$out"
assert_eq "4g. ...file byte-identical" "$alt_before" "$(cat "$D/alt/t70_x.md")"
write_task "$D/aitasks/archived/t71_x.md" "Done" "[risk_evaluated]" "Archived body."
out="$(run_gate materialize-active 71 --profile "$P/fast.yaml" 2>"$TMP/4g_arch.err")"; rc=$?
assert_exit_zero_rc "4g. a loose archived task materializes" "$rc"
arch_before="$(cat "$D/aitasks/archived/t71_x.md")"
out="$(run_gate materialize-active 71 --profile "$P/fast.yaml" 2>/dev/null)"; rc=$?
assert_eq "4g. an unchanged loose archived task is NOOP" "NOOP:unchanged" "$out"
assert_eq "4g. ...file byte-identical" "$arch_before" "$(cat "$D/aitasks/archived/t71_x.md")"
out="$(run_update --batch 60 --materialize-active "$P/fast.yaml" --materialize-file "$D/alt/t70_x.md" 2>&1)"; rc=$?
assert_exit_nonzero_rc "4g. a target file of another task id is refused" "$rc"
assert_contains "4g. ...naming the mismatch" "is not a file of task t60" "$out"
# A Done child in the alternate tree is materialized without consulting the
# default tree's parent of the same number, which here the writer could not
# preserve (a quoted key).
mkdir -p "$D/alt/t80"
write_task "$D/alt/t80/t80_1_x.md" "Done" "[risk_evaluated]" "Alt child."
write_task "$D/aitasks/t80_parent.md" "Implementing" "[]" "Unrelated parent." "children_to_implement: [t80_1]"
( load_libs; sed_inplace 's/^priority: medium$/"priority": medium/' "$D/aitasks/t80_parent.md" )
unrelated_before="$(cat "$D/aitasks/t80_parent.md")"
out="$( cd "$D" && TASK_DIR=alt "$GATE" materialize-active 80_1 --profile "$P/fast.yaml" 2>"$TMP/4g_child.err" )"; rc=$?
assert_exit_zero_rc "4g. an alternate-tree Done child materializes" "$rc"
assert_eq "4g. ...one MATERIALIZED line" "MATERIALIZED:risk_evaluated" "$out"
assert_eq "4g. ...the default tree's parent is not consulted or touched" "$unrelated_before" "$(cat "$D/aitasks/t80_parent.md")"
no_locks_left "4g"
elif want 4; then
    echo "SKIP: group 4 needs python"
fi

# ============================================================
if want 5; then
echo "--- 5. partial acquisition (batch) ---"
new_fixture
before="$(cat "$(tf 60)")"
hold_lock gate 60
out="$(run_update --batch 60 --priority low 2>&1)"; rc=$?
assert_exit_nonzero_rc "5a. update fails on the held gate lock" "$rc"
assert_contains "5a. ...with the gate diagnostic" "Failed to acquire gate append lock for 60" "$out"
assert_dir_not_exists "5a. its note lock was released" "$(lockd note 60)"
assert_dir_exists "5a. the holder's lock is intact" "$(lockd gate 60)"
assert_eq "5a. file byte-identical" "$before" "$(cat "$(tf 60)")"
release_hold

before_c="$(cat "$(tf 50_2)")"; before_p="$(cat "$(tf 50)")"
hold_lock gate 50
out="$(run_update --batch 50_2 --status Done 2>&1)"; rc=$?
assert_exit_nonzero_rc "5b. child completion fails on the parent's gate lock" "$rc"
assert_eq "5b. child byte-identical" "$before_c" "$(cat "$(tf 50_2)")"
assert_eq "5b. parent byte-identical" "$before_p" "$(cat "$(tf 50)")"
assert_dir_not_exists "5b. no child note lock left" "$(lockd note 50_2)"
assert_dir_not_exists "5b. no child gate lock left" "$(lockd gate 50_2)"
release_hold
out="$(run_update --batch 50_2 --status Done 2>&1)"; rc=$?
assert_exit_zero_rc "5b. retry succeeds" "$rc"
assert_contains "5b. child Done" "status: Done" "$(cat "$(tf 50_2)")"
assert_contains "5b. parent updated" "children_to_implement: [t50_1]" "$(cat "$(tf 50)")"

# (c) the parent pair is taken from the child id and the resulting status, not
# from whether a parent file exists at that moment: with the parent file away
# and its gate lock held, completing a child still waits for (and here fails
# on) the parent's lock, so a parent that reappears before the completion step
# can never be rewritten unlocked.
mv "$(tf 50)" "$TMP/t50_parent.away"
before_c="$(cat "$(tf 50_1)")"
hold_lock gate 50
out="$(run_update --batch 50_1 --status Done 2>&1)"; rc=$?
assert_exit_nonzero_rc "5c. absent parent: completion still needs the parent's lock" "$rc"
assert_contains "5c. ...the parent's gate diagnostic" "Failed to acquire gate append lock for 50" "$out"
assert_eq "5c. child byte-identical" "$before_c" "$(cat "$(tf 50_1)")"
release_hold
mv "$TMP/t50_parent.away" "$D/aitasks/t50_parent.md"

# (d) the completion step never rewrites a parent whose locks it does not hold
before_p="$(cat "$(tf 50)")"
out="$( cd "$D" && bash -c '
    export TASK_DIR=aitasks
    source "$1"; set +e
    parse_yaml_frontmatter "$2"
    handle_child_task_completion 50_1 Done
' _ "$UPDATE" "$(tf 50_1)" 2>&1 )"
assert_contains "5d. an unlocked parent is not rewritten" "was not locked by this update" "$out"
assert_eq "5d. ...parent byte-identical" "$before_p" "$(cat "$(tf 50)")"

# (e) the parent is preflighted under its lock, before any write: the parent
# changes while the child update waits for that lock into a file the writer
# cannot preserve (a quoted key), and the child must not be written.
before_c="$(cat "$(tf 50_1)")"
hold_lock gate 50
( cd "$D" && TASK_DIR=aitasks "$UPDATE" --batch 50_1 --status Done ) >/dev/null 2>"$TMP/5e.err" &
u_pid=$!
# Synchronize on the parent's NOTE lock: the update takes it when it extends
# its set, then waits on the held gate lock. Any parent check made before the
# extension has run by then.
synced "5e. the child update took the parent's note lock and waits for its gate lock" "$(lockd note 50)"
( load_libs; sed_inplace 's/^priority: medium$/"priority": medium/' "$(tf 50)" )
parent_changed="$(cat "$(tf 50)")"
release_hold
wait "$u_pid"; urc=$?
assert_exit_nonzero_rc "5e. the parent changed under the wait: refused" "$urc"
assert_eq "5e. child byte-identical (nothing written before the parent check)" "$before_c" "$(cat "$(tf 50_1)")"
assert_eq "5e. parent untouched by the update" "$parent_changed" "$(cat "$(tf 50)")"
( load_libs; sed_inplace 's/^"priority": medium$/priority: medium/' "$(tf 50)" )
no_locks_left "5"
fi

# ============================================================
body_of() {  # <id> -> the description part of the task file
    awk 'BEGIN{n=0} /^---$/ && n<2 {n++; next} n>=2' "$(tf "$1")" | sed '1{/^$/d}'
}
# Group 6 runs against ULL_SCRIPTS too (pre-fix control): it needs only the
# pause seam.
interleave() {  # <label> <id> <kind: note|gate> <mode: plain|descfile>
    local label="$1" id="$2" kind="$3" mode="$4"
    local pause="$TMP/pause_${label}"; mkdir -p "$pause"
    local snap="$TMP/snap_${label}.md"
    # The edit goes first: text after a ledger section belongs to that section.
    { printf 'Edited by the update.\n\n'; body_of "$id"; } > "$snap"
    local -a args=(--batch "$id" --priority high --silent)
    [[ "$mode" == descfile ]] && args+=(--desc-file "$snap")
    ( cd "$D" && TASK_DIR=aitasks AIT_UPDATE_TEST_PAUSE_DIR="$pause" "$UPDATE" "${args[@]}" ) \
        >/dev/null 2>"$TMP/${label}_upd.err" &
    local u_pid=$!
    synced "6 $label: the update paused inside its transaction" "$pause/paused"
    local w_pid
    if [[ "$kind" == note ]]; then
        run_note "$id" --from 99 --text "record-$label" >/dev/null 2>"$TMP/${label}_w.err" &
    else
        run_gate append "$id" risk_evaluated pass "note=record-$label" >/dev/null 2>"$TMP/${label}_w.err" &
    fi
    w_pid=$!
    sleep 1
    assert_eq "6 $label: the $kind record has not landed while the update is paused" \
        "0" "$(marker_count "$(tf "$id")" "record-$label")"
    : > "$pause/resume"
    wait "$u_pid"; local urc=$?
    wait "$w_pid"; local wrc=$?
    assert_exit_zero_rc "6 $label: update succeeds" "$urc"
    assert_exit_zero_rc "6 $label: $kind append succeeds" "$wrc"
    assert_contains "6 $label: the update landed" "priority: high" "$(cat "$(tf "$id")")"
    assert_eq "6 $label: the $kind record is kept" "1" "$(marker_count "$(tf "$id")" "record-$label")"
    if [[ "$mode" == descfile ]]; then
        assert_contains "6 $label: the new description landed" "Edited by the update." "$(cat "$(tf "$id")")"
    fi
}
if want 6; then
echo "--- 6. controlled interleavings ---"
new_fixture
interleave 6a 60 note plain
interleave 6b 61 gate plain
run_note 62 --from 99 --text "pre-existing" >/dev/null 2>&1
interleave 6c 62 note descfile
run_gate append 63 risk_evaluated pass "note=pre-existing" >/dev/null 2>&1
interleave 6d 63 gate descfile
no_locks_left "6"
fi

# ============================================================
if want 7 || want 7p; then
echo "--- 7. splice keeps the live ledgers ---"
new_fixture
stale="$(body_of 60)"
printf '%s\n' "$stale" > "$TMP/stale60.md"
run_note 60 --from 99 --text "kept-note-7a" >/dev/null 2>&1
run_gate append 60 risk_evaluated pass "note=kept-gate-7a" >/dev/null 2>&1
run_update --batch 60 --desc-file "$TMP/stale60.md" --silent >/dev/null 2>"$TMP/7a.err"; rc=$?
assert_exit_zero_rc "7a. stale --desc-file update succeeds" "$rc"
assert_eq "7a. the note survives a stale --desc-file" "1" "$(marker_count "$(tf 60)" kept-note-7a)"
assert_eq "7a. the gate run survives a stale --desc-file" "1" "$(marker_count "$(tf 60)" kept-gate-7a)"

stale="$(body_of 61)"
run_note 61 --from 99 --text "kept-note-7b" >/dev/null 2>&1
run_gate append 61 risk_evaluated pass "note=kept-gate-7b" >/dev/null 2>&1
run_update --batch 61 --description "$stale"$'\n\nRewritten.' --silent >/dev/null 2>"$TMP/7b.err"; rc=$?
assert_exit_zero_rc "7b. stale --description update succeeds" "$rc"
assert_eq "7b. the note survives --description" "1" "$(marker_count "$(tf 61)" kept-note-7b)"
assert_eq "7b. the gate run survives --description" "1" "$(marker_count "$(tf 61)" kept-gate-7b)"
assert_contains "7b. the new text landed" "Rewritten." "$(cat "$(tf 61)")"
fi
if want 7; then
stale="$(body_of 62)"
run_note 62 --from 99 --text "dropped-note-7c" >/dev/null 2>&1
run_update --batch 62 --description "$stale" --replace-ledgers --silent >/dev/null 2>&1; rc=$?
assert_exit_zero_rc "7c. --replace-ledgers update succeeds" "$rc"
assert_eq "7c. --replace-ledgers writes verbatim (note dropped)" "0" "$(marker_count "$(tf 62)" dropped-note-7c)"
out="$(run_update --batch 62 --replace-ledgers --priority low 2>&1)"; rc=$?
assert_exit_nonzero_rc "7c. --replace-ledgers alone is refused" "$rc"
assert_contains "7c. ...with its reason" "--replace-ledgers requires --description or --desc-file" "$out"

run_note 63 --from 99 --text "equal-7d" >/dev/null 2>&1
cur="$(body_of 63)"
run_update --batch 63 --description "$cur" --silent >/dev/null 2>&1
assert_eq "7d. equal live parts: description byte-identical" "$cur" "$(body_of 63)"

run_note 64 --from 99 --text "nopy-7e" >/dev/null 2>&1
before="$(cat "$(tf 64)")"
desc="$(body_of 64)"
for mode in validate real; do
    extra=()
    [[ "$mode" == validate ]] && extra=(--validate-only)
    out="$( cd "$D" && nopy env TASK_DIR=aitasks "$UPDATE" --batch 64 --description "$desc"$'\n\nMore.' "${extra[@]}" 2>&1 )"; rc=$?
    assert_exit_nonzero_rc "7e. python hidden, $mode: refused" "$rc"
    assert_contains "7e. python hidden, $mode: the splice's diagnostic" \
        "cannot keep the task's live ledgers" "$out"
done
assert_eq "7e. file unchanged" "$before" "$(cat "$(tf 64)")"

if [[ "$PY_OK" == true ]]; then
# (f) record forms the parser accepts but no line-anchored shell pattern sees:
# a loose gate record after a U+2028 line separator, and one whose blockquote
# '>' is followed by U+00A0. Counted by the parser itself, before and after.
PYBIN="$(command -v python3 || echo "$HOME/.aitask/venv/bin/python")"
gate_blocks() {  # <file> -> number of gate-run blocks the parser reads
    "$PYBIN" - "$SCRIPTS/lib" "$1" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import gate_ledger
with open(sys.argv[2], encoding="utf-8", newline="") as f:
    print(len(gate_ledger.parse_gate_run_blocks(f.read())))
PY
}
loose_record_task() {  # <id> <form: u2028|nbsp> -- rewrite the body as declared text + one loose record
    run_gate append "$1" risk_evaluated pass "note=loose-$2" >/dev/null 2>&1
    "$PYBIN" - "$(tf "$1")" "$2" <<'PY'
import sys
path, form = sys.argv[1], sys.argv[2]
text = open(path, encoding="utf-8", newline="").read()
head, body = text.split("\n---\n", 1)
block = [ln for ln in body.split("\n") if ln.startswith(">")]
if form == "u2028":
    new_body = "\nBody text. " + "\n".join(block) + "\n"
else:
    block[0] = "> " + block[0][1:].lstrip(" ")
    new_body = "\nBody text.\n\n" + "\n".join(block) + "\n"
open(path, "w", encoding="utf-8", newline="").write(head + "\n---\n" + new_body)
PY
}
for form in u2028 nbsp; do
    id=65; [[ "$form" == nbsp ]] && id=66
    loose_record_task "$id" "$form"
    assert_eq "7f. $form: the parser reads the loose record (precondition)" "1" "$(gate_blocks "$(tf "$id")")"
    run_update --batch "$id" --description "Replaced 7f." --silent >/dev/null 2>"$TMP/7f_$form.err"; rc=$?
    assert_exit_zero_rc "7f. $form: --description update succeeds" "$rc"
    assert_eq "7f. $form: the loose record is kept" "1" "$(gate_blocks "$(tf "$id")")"
    assert_contains "7f. $form: the new text landed" "Replaced 7f." "$(cat "$(tf "$id")")"
done

# (g) text after a terminal ledger section belongs to that section: a batch
# description carrying such text is refused instead of silently dropping it.
run_gate append 67 risk_evaluated pass "note=terminal-7g" >/dev/null 2>&1
before="$(cat "$(tf 67)")"
out="$(run_update --batch 67 --description "$(body_of 67)"$'\n\nProse after the ledger 7g.' 2>&1)"; rc=$?
assert_exit_nonzero_rc "7g. prose after a terminal ledger is refused" "$rc"
assert_contains "7g. ...saying why" "sections that the task file does not" "$out"
assert_contains "7g. ...quoting the text" "Prose after the ledger 7g." "$out"
assert_eq "7g. ...file unchanged" "$before" "$(cat "$(tf 67)")"
run_update --batch 67 --description "$(body_of 67)"$'\n\nProse after the ledger 7g.' --replace-ledgers --silent >/dev/null 2>&1; rc=$?
assert_exit_zero_rc "7g. --replace-ledgers writes it verbatim" "$rc"
assert_contains "7g. ...the prose is there" "Prose after the ledger 7g." "$(cat "$(tf 67)")"

# (i) a temp-file write that fails aborts before python reads a short file: a
# mktemp shim makes the second ledger temp file read-only.
SHIM_BIN="$TMP/mktemp_shim"; mkdir -p "$SHIM_BIN"
REAL_MKTEMP="$(command -v mktemp)"
{
    echo '#!/usr/bin/env bash'
    printf 'out="$(%q "$@")" || exit $?\n' "$REAL_MKTEMP"
    echo 'case "$*" in'
    echo '    *aitask_update_ledger*)'
    printf '        n=$(cat %q 2>/dev/null || echo 0); n=$((n + 1))\n' "$TMP/mktemp_shim.count"
    printf '        echo "$n" > %q\n' "$TMP/mktemp_shim.count"
    echo '        [[ $n -eq 2 ]] && chmod 444 "$out" ;;'
    echo 'esac'
    echo 'printf "%s\n" "$out"'
} > "$SHIM_BIN/mktemp"
chmod +x "$SHIM_BIN/mktemp"
rm -f "$TMP/mktemp_shim.count"
# A privileged runner can write a mode-444 file: the fixture cannot force the
# failure there, so the case is skipped (and says so) instead of failing.
probe="$TMP/ro_probe"; : > "$probe"; chmod 444 "$probe"
if ( printf x > "$probe" ) 2>/dev/null; then
    echo "SKIP: 7i needs a runner that cannot write a read-only file"
else
run_gate append 69 risk_evaluated pass "note=kept-7i" >/dev/null 2>&1
before="$(cat "$(tf 69)")"
out="$( cd "$D" && PATH="$SHIM_BIN:$PATH" TASK_DIR=aitasks "$UPDATE" --batch 69 --description "Replaced 7i." 2>&1 )"; rc=$?
assert_exit_nonzero_rc "7i. a failed temp write is refused" "$rc"
assert_contains "7i. ...saying why" "could not write a temp file" "$out"
assert_eq "7i. ...file unchanged (the gate record kept)" "$before" "$(cat "$(tf 69)")"
assert_eq "7i. ...the shim made the failing write (precondition)" "2" "$(cat "$TMP/mktemp_shim.count" 2>/dev/null)"
fi
fi

# (j) a description that looks like an echo option is text
for v in -n -e -E; do
    printf '%s' "$v" | ( cd "$D" && TASK_DIR=aitasks "$UPDATE" --batch 62 --desc-file - --replace-ledgers --silent ) >/dev/null 2>&1; rc=$?
    assert_exit_zero_rc "7j. description '$v' is accepted" "$rc"
    assert_eq "7j. description '$v' is written as text" "$v" "$(body_of 62)"
done

# (h) --replace-ledgers with an empty description is refused, not turned into
# "keep the current text"
before="$(cat "$(tf 68)")"
out="$( cd "$D" && printf '' | TASK_DIR=aitasks "$UPDATE" --batch 68 --desc-file - --replace-ledgers 2>&1 )"; rc=$?
assert_exit_nonzero_rc "7h. empty stdin with --replace-ledgers is refused" "$rc"
assert_contains "7h. ...saying why" "the description is empty" "$out"
assert_eq "7h. ...file unchanged" "$before" "$(cat "$(tf 68)")"
no_locks_left "7"
fi

# ============================================================
if want 8; then
echo "--- 8. a slow stdin producer holds no lock ---"
new_fixture
for kind in note gate; do
    id=60; [[ "$kind" == gate ]] && id=61
    printf '%s\n\nFrom stdin.\n' "$(body_of "$id")" > "$TMP/desc8_$kind.md"
    ( cd "$D" || exit 1; { sleep 3; cat "$TMP/desc8_$kind.md"; } | TASK_DIR=aitasks "$UPDATE" --batch "$id" --desc-file - --silent ) \
        >/dev/null 2>"$TMP/8_$kind.err" &
    u_pid=$!
    sleep 0.5
    t0=$(now_ms)
    if [[ "$kind" == note ]]; then
        run_note "$id" --from 99 --text "stdin-$kind" >/dev/null 2>&1; wrc=$?
    else
        run_gate append "$id" risk_evaluated pass "note=stdin-$kind" >/dev/null 2>&1; wrc=$?
    fi
    t1=$(now_ms)
    wait "$u_pid"; urc=$?
    ms=$(( t1 - t0 ))
    assert_exit_zero_rc "8 $kind: append succeeds" "$wrc"
    [[ $ms -lt 2000 ]] && assert_record_pass || assert_record_fail "8 $kind: append finished in ${ms}ms (want < 2000)"
    assert_exit_zero_rc "8 $kind: update succeeds" "$urc"
    assert_contains "8 $kind: the stdin description landed" "From stdin." "$(cat "$(tf "$id")")"
    assert_eq "8 $kind: the $kind record is kept" "1" "$(marker_count "$(tf "$id")" "stdin-$kind")"
done
no_locks_left "8"
fi

# ============================================================
# Interactive save, driven directly: source the script (main does not run),
# snapshot the base from a parse, change the disk, then save.
# save_session <id> <between-script> -- the session's edits come from the
# environment: MINE_PRIORITY, MINE_STATUS, MINE_DESC (unset = unchanged).
# The IS_* globals are read by the sourced interactive_save_locked.
# shellcheck disable=SC2034
save_session() {
    local id="$1" between="$2"
    ( cd "$D" || exit 1
      export TASK_DIR=aitasks
      # shellcheck disable=SC1090
      source "$UPDATE"
      # The script runs with `set -e` only; drop this file's `set -u` so the
      # sourced functions see the options they were written for.
      set +u
      local f; f="$(resolve_task_file "$id")"
      parse_yaml_frontmatter "$f"
      IS_TASK_NUM="$id"; IS_BASE_PATH="$f"
      IS_BASE_PRIORITY="$CURRENT_PRIORITY"; IS_BASE_EFFORT="$CURRENT_EFFORT"
      IS_BASE_STATUS="$CURRENT_STATUS"; IS_BASE_TYPE="$CURRENT_TYPE"
      IS_BASE_DEPS="$CURRENT_DEPS"; IS_BASE_LABELS="$CURRENT_LABELS"
      IS_BASE_RISK_CH="$CURRENT_RISK_CODE_HEALTH"; IS_BASE_RISK_GA="$CURRENT_RISK_GOAL_ACHIEVEMENT"
      IS_BASE_DESC="$CURRENT_DESCRIPTION"
      IS_MINE_PRIORITY="${MINE_PRIORITY:-$IS_BASE_PRIORITY}"; IS_MINE_EFFORT="$IS_BASE_EFFORT"
      IS_MINE_STATUS="${MINE_STATUS:-$IS_BASE_STATUS}"; IS_MINE_TYPE="$IS_BASE_TYPE"
      IS_MINE_DEPS="$IS_BASE_DEPS"; IS_MINE_LABELS="$IS_BASE_LABELS"
      IS_MINE_RISK_CH="$IS_BASE_RISK_CH"; IS_MINE_RISK_GA="$IS_BASE_RISK_GA"
      # A description edit starts, as the menu's does, from the editable part
      # (no live ledgers). MINE_DESC replaces it; MINE_DESC_APPEND adds a
      # paragraph at its end, i.e. at the end of what the editor shows.
      IS_DESC_EDITED=false; IS_BASE_EDITABLE=""
      if [[ -n "${MINE_DESC:-}${MINE_DESC_APPEND:-}" ]]; then
          ledger_editable_part "$IS_BASE_DESC"
          IS_BASE_EDITABLE="$EDITABLE_DESCRIPTION"; IS_DESC_EDITED=true
      fi
      IS_MINE_DESC="${MINE_DESC:-$IS_BASE_DESC}"
      [[ -n "${MINE_DESC_APPEND:-}" ]] && IS_MINE_DESC="$IS_BASE_EDITABLE"$'\n\n'"$MINE_DESC_APPEND"
      IS_NEW_NAME="${MINE_NAME:-}"; IS_LABELS_EDITED=false
      bash "$between"
      interactive_save_locked
    )
}
recovery_files() { find "$TMP" -maxdepth 1 -name "aitask_update_t${1}_edit.*.md" | sort; }
if want 9 && [[ "$PY_OK" == true ]]; then
echo "--- 9. interactive save ---"
new_fixture
P="aitasks/metadata/profiles"
B="$TMP/between9.sh"

# (a) a profile change while the session is open
run_gate materialize-active 60 --profile "$P/fast.yaml" >/dev/null 2>&1
printf 'cd %q && TASK_DIR=aitasks %q materialize-active 60 --profile %q >/dev/null 2>&1\n' "$D" "$GATE" "$P/default.yaml" > "$B"
MINE_PRIORITY=low save_session 60 "$B" >/dev/null 2>"$TMP/9a.err"; rc=$?
assert_exit_zero_rc "9a. save succeeds" "$rc"
assert_contains "9a. the fresh (default) tuple is kept" "active_gates_profile: default" "$(cat "$(tf 60)")"
assert_contains "9a. the session's priority landed" "priority: low" "$(cat "$(tf 60)")"

# (b) the first Inbox section / the first Gate Runs section arrive while open
printf 'cd %q && AIT_DIR=%q %q 61 --from 99 --text first-inbox-9b >/dev/null 2>&1\n' "$D" "$CODE" "$NOTE" > "$B"
MINE_DESC=$'Body for t61.\n\nEdited in the session.' save_session 61 "$B" >/dev/null 2>"$TMP/9b1.err"; rc=$?
assert_exit_zero_rc "9b. save with a new Inbox succeeds" "$rc"
assert_eq "9b. the first note is kept" "1" "$(marker_count "$(tf 61)" first-inbox-9b)"
assert_contains "9b. the edit landed" "Edited in the session." "$(cat "$(tf 61)")"
printf 'cd %q && TASK_DIR=aitasks %q append 62 risk_evaluated pass note=first-gate-9b >/dev/null 2>&1\n' "$D" "$GATE" > "$B"
MINE_DESC=$'Body for t62.\n\nEdited in the session.' save_session 62 "$B" >/dev/null 2>"$TMP/9b2.err"; rc=$?
assert_exit_zero_rc "9b. save with a new Gate Runs succeeds" "$rc"
assert_eq "9b. the first gate run is kept" "1" "$(marker_count "$(tf 62)" first-gate-9b)"
assert_contains "9b. the edit landed (gate)" "Edited in the session." "$(cat "$(tf 62)")"

# (c) the same field changed on disk and in the session
printf 'cd %q && TASK_DIR=aitasks %q --batch 63 --priority high --silent >/dev/null 2>&1\n' "$D" "$UPDATE" > "$B"
before=""
out="$(TMPDIR="$TMP" MINE_PRIORITY=low MINE_DESC=$'Body for t63.\n\nMy edit 9c.' save_session 63 "$B" 2>&1)"; rc=$?
assert_exit_nonzero_rc "9c. conflicting save refused" "$rc"
assert_contains "9c. names the field" "conflict: priority" "$out"
assert_contains "9c. on disk value kept" "priority: high" "$(cat "$(tf 63)")"
rec="$(recovery_files 63 | tail -1)"
assert_contains "9c. the refusal names the recovery file" "$rec" "$out"
assert_contains "9c. the recovery file holds the edit" "My edit 9c." "$(cat "$rec" 2>/dev/null)"
no_locks_left "9c"

# (d) a change on disk only (status) plus a session change (priority)
printf 'cd %q && TASK_DIR=aitasks %q --batch 64 --status Postponed --silent >/dev/null 2>&1\n' "$D" "$UPDATE" > "$B"
MINE_PRIORITY=low save_session 64 "$B" >/dev/null 2>"$TMP/9d.err"; rc=$?
assert_exit_zero_rc "9d. save succeeds" "$rc"
assert_contains "9d. disk change kept" "status: Postponed" "$(cat "$(tf 64)")"
assert_contains "9d. session change landed" "priority: low" "$(cat "$(tf 64)")"

# (e) a completed child with its parent's lock held
: > "$B"
before_c="$(cat "$(tf 50_1)")"; before_p="$(cat "$(tf 50)")"
hold_lock gate 50
printf 'cd %q && TASK_DIR=aitasks %q --batch 50_1 --priority high --silent >/dev/null 2>&1\n' "$D" "$UPDATE" > "$TMP/between9e.sh"
out="$(TMPDIR="$TMP" MINE_STATUS=Done MINE_PRIORITY=low MINE_DESC=$'Child one.\n\nEdit 9e-1.' save_session 50_1 "$TMP/between9e.sh" 2>&1)"; rc=$?
assert_exit_nonzero_rc "9e. conflicting child save refused" "$rc"
assert_contains "9e. ...as a conflict" "conflict: priority" "$out"
rec1="$(recovery_files 50_1 | tail -1)"
assert_contains "9e. conflict recovery file holds the edit" "Edit 9e-1." "$(cat "$rec1" 2>/dev/null)"
before_c="$(cat "$(tf 50_1)")"
out="$(TMPDIR="$TMP" MINE_STATUS=Done MINE_DESC=$'Child one.\n\nEdit 9e-2.' save_session 50_1 "$B" 2>&1)"; rc=$?
assert_exit_nonzero_rc "9e. non-conflicting save dies on the parent lock" "$rc"
assert_contains "9e. ...the parent's gate diagnostic" "Failed to acquire gate append lock for 50" "$out"
rec2="$(recovery_files 50_1 | grep -v -x -F "$rec1" | tail -1)"
assert_contains "9e. exhaustion recovery file holds the edit" "Edit 9e-2." "$(cat "$rec2" 2>/dev/null)"
assert_contains "9e. ...and the exhaustion refusal names it" "kept in: $rec2" "$out"
assert_eq "9e. child byte-identical" "$before_c" "$(cat "$(tf 50_1)")"
assert_eq "9e. parent byte-identical" "$before_p" "$(cat "$(tf 50)")"
assert_dir_not_exists "9e. no child note lock left" "$(lockd note 50_1)"
assert_dir_not_exists "9e. no child gate lock left" "$(lockd gate 50_1)"
release_hold
n_before="$(recovery_files 50_1 | wc -l)"
TMPDIR="$TMP" MINE_STATUS=Done MINE_DESC=$'Child one.\n\nEdit 9e-3.' save_session 50_1 "$B" >/dev/null 2>"$TMP/9e3.err"; rc=$?
assert_exit_zero_rc "9e. retry succeeds" "$rc"
[[ $rc -eq 0 ]] || { echo "DIAG: 9e retry stderr:"; cat "$TMP/9e3.err"; }
assert_contains "9e. child Done" "status: Done" "$(cat "$(tf 50_1)")"
assert_contains "9e. parent updated" "children_to_implement: [t50_2]" "$(cat "$(tf 50)")"
assert_eq "9e. the retry removed only its own recovery copy" "$n_before" "$(recovery_files 50_1 | wc -l)"
[[ -f "$rec1" && -f "$rec2" ]] && assert_record_pass || assert_record_fail "9e. earlier attempts' copies remain"

# (f) the editor is given the editable part only: a paragraph added at the end
# of what it shows lands as description text, before a terminal ledger section,
# and the ledger is kept.
run_gate append 65 risk_evaluated pass "note=terminal-9f" >/dev/null 2>&1
EMPTY="$TMP/empty9.sh"; : > "$EMPTY"
TMPDIR="$TMP" MINE_DESC_APPEND="New acceptance criterion 9f." save_session 65 "$EMPTY" >/dev/null 2>"$TMP/9f.err"; rc=$?
assert_exit_zero_rc "9f. save succeeds" "$rc"
assert_contains "9f. the new paragraph landed" "New acceptance criterion 9f." "$(cat "$(tf 65)")"
assert_eq "9f. the gate record is kept" "1" "$(marker_count "$(tf 65)" terminal-9f)"
crit_ln="$(grep -n 'New acceptance criterion 9f.' "$(tf 65)" | cut -d: -f1)"
runs_ln="$(grep -n '^## Gate Runs' "$(tf 65)" | cut -d: -f1)"
[[ -n "$crit_ln" && -n "$runs_ln" && "$crit_ln" -lt "$runs_ln" ]] && assert_record_pass \
    || assert_record_fail "9f. the paragraph sits above the ledger section (line $crit_ln vs $runs_ln)"
assert_eq "9f. no recovery copy left" "0" "$(recovery_files 65 | grep -c . || true)"

# (g) an edit that carries ledger-section text the file does not hold is
# refused, with the edit kept and named, never silently dropped
run_gate append 66 risk_evaluated pass "note=terminal-9g" >/dev/null 2>&1
before="$(cat "$(tf 66)")"
full="$(body_of 66)"
out="$(TMPDIR="$TMP" MINE_DESC="$full"$'\n\nProse after the ledger 9g.' save_session 66 "$EMPTY" 2>&1)"; rc=$?
assert_exit_nonzero_rc "9g. ledger-section prose in the edit is refused" "$rc"
assert_contains "9g. ...saying why" "sections that the task file does not" "$out"
assert_eq "9g. file byte-identical" "$before" "$(cat "$(tf 66)")"
rec="$(recovery_files 66 | tail -1)"
assert_contains "9g. the recovery file holds the edit" "Prose after the ledger 9g." "$(cat "$rec" 2>/dev/null)"
assert_contains "9g. ...and the refusal names it" "kept in: $rec" "$out"
no_locks_left "9g"

# (i) a task with Folded History and a terminal ledger: the editor gets the
# declared text only, so a requirement appended at its end is declared text
# (read back through the declared-text reader), and the history and the
# ledger are kept as they are.
write_task "$(tf 68)" "Ready" "[]" $'Primary body.\n\n## Folded History\n\n### Merged from t61\n\nFolded text 9i.'
run_gate append 68 risk_evaluated pass "note=terminal-9i" >/dev/null 2>&1
TMPDIR="$TMP" MINE_DESC_APPEND="New criterion touching src/another.py." save_session 68 "$EMPTY" >/dev/null 2>"$TMP/9i.err"; rc=$?
assert_exit_zero_rc "9i. save succeeds" "$rc"
declared="$("$PYBIN_ANY" -c 'import sys; sys.path.insert(0, sys.argv[1]); import plan_paths; print(plan_paths.task_body_text(open(sys.argv[2], encoding="utf-8").read()))' "$SCRIPTS/lib" "$(tf 68)")"
assert_contains "9i. the appended requirement is declared text" "New criterion touching src/another.py." "$declared"
assert_not_contains "9i. ...and the history stays out of it" "Folded text 9i." "$declared"
assert_eq "9i. the folded history is kept" "1" "$(marker_count "$(tf 68)" 'Folded text 9i.')"
assert_eq "9i. the gate record is kept" "1" "$(marker_count "$(tf 68)" terminal-9i)"

# (j) a blank line is declared content: another writer adding one inside a
# fenced example, in a task that has a gate record, conflicts with a session
# edit of the description instead of being reverted by it.
write_task "$(tf 69)" "Ready" "[]" $'Intro 9j.\n\n```\nline one\n\nline two\n```'
run_gate append 69 risk_evaluated pass "note=terminal-9j" >/dev/null 2>&1
other="$TMP/other9j.md"
"$PYBIN_ANY" -c 'import sys; t=open(sys.argv[1]).read(); b=t.split("\n---\n",1)[1].lstrip("\n"); open(sys.argv[2],"w").write(b.replace("line one\n\nline two","line one\n\n\nline two"))' "$(tf 69)" "$other"
printf 'cd %q && TASK_DIR=aitasks %q --batch 69 --desc-file %q --silent >/dev/null 2>&1\n' "$D" "$UPDATE" "$other" > "$TMP/between9j.sh"
out="$(TMPDIR="$TMP" MINE_DESC_APPEND="Unrelated requirement 9j." save_session 69 "$TMP/between9j.sh" 2>&1)"; rc=$?
assert_exit_nonzero_rc "9j. the session's save conflicts with the blank-line edit" "$rc"
assert_contains "9j. ...as a description conflict" "conflict: description" "$out"
after="$(cat "$(tf 69)")"
assert_contains "9j. the other writer's blank line is kept" $'line one\n\n\nline two' "$after"
assert_not_contains "9j. the session's edit was not written" "Unrelated requirement 9j." "$after"
assert_eq "9j. the gate record is kept" "1" "$(marker_count "$(tf 69)" terminal-9j)"
rec="$(recovery_files 69 | tail -1)"
assert_contains "9j. the recovery file holds the edit" "Unrelated requirement 9j." "$(cat "$rec" 2>/dev/null)"

# (k) an interactive rename keeps a child in its parent's directory, so the
# child's own lookup still finds it.
mkdir -p "$D/aitasks/t70"
write_task "$D/aitasks/t70/t70_1_old_name.md" "Ready" "[]" "Child 9k."
TMPDIR="$TMP" MINE_NAME="new_name" save_session 70_1 "$EMPTY" >/dev/null 2>"$TMP/9k.err"; rc=$?
assert_exit_zero_rc "9k. a child rename saves" "$rc"
assert_eq "9k. the child stays in its parent's directory" "yes" "$([[ -f "$D/aitasks/t70/t70_1_new_name.md" ]] && echo yes || echo no)"
assert_eq "9k. ...not moved to the top level" "no" "$([[ -e "$D/aitasks/t70_1_new_name.md" ]] && echo yes || echo no)"
assert_eq "9k. ...and the old name is gone" "no" "$([[ -e "$D/aitasks/t70/t70_1_old_name.md" ]] && echo yes || echo no)"
( cd "$D" && TASK_DIR=aitasks "$UPDATE" --batch 70_1 --priority low --silent ) >/dev/null 2>"$TMP/9k_after.err"; rc=$?
assert_exit_zero_rc "9k. a later update finds the renamed child" "$rc"
assert_contains "9k. ...and writes it" "priority: low" "$(cat "$D/aitasks/t70/t70_1_new_name.md")"

# (h) a refusal before any merge (no usable lock base) still names the copy
: > "$TMP/lockbase_is_a_file"
out="$(AITASKS_LOCK_DIR="$TMP/lockbase_is_a_file" TMPDIR="$TMP" MINE_DESC=$'Body for t67.\n\nEdit 9h.' save_session 67 "$EMPTY" 2>&1)"; rc=$?
assert_exit_nonzero_rc "9h. no usable lock base: save refused" "$rc"
rec="$(recovery_files 67 | tail -1)"
assert_contains "9h. the recovery file holds the edit" "Edit 9h." "$(cat "$rec" 2>/dev/null)"
assert_contains "9h. ...and the refusal names it" "kept in: $rec" "$out"
no_locks_left "9"
elif want 9; then
    echo "SKIP: group 9 needs python"
fi

# ============================================================
if want 10; then
echo "--- 10. refusal path ---"
new_fixture
before="$(cat "$(tf 60)")"
out="$(run_update --batch 60 --priority bogus 2>&1)"; rc=$?
assert_exit_nonzero_rc "10. invalid priority refused" "$rc"
assert_contains "10. ...with its reason" "Invalid priority: bogus" "$out"
assert_eq "10. file untouched" "$before" "$(cat "$(tf 60)")"
no_locks_left "10"
fi

# ============================================================
if want 11; then
echo "--- 11. supplementary stress (not the guarantee) ---"
new_fixture
for kind in note gate mixed; do
    id=65; [[ "$kind" == mixed ]] && id=67; [[ "$kind" == gate ]] && id=66
    pids=(); errs=()
    for i in 1 2 3; do
        if [[ "$kind" == mixed ]]; then
            run_gate append "$id" risk_evaluated pass "note=stress-gate-in-$kind-$i" >/dev/null 2>"$TMP/11_${kind}_u$i.err" &
        else
            run_update --batch "$id" --priority "$( [[ $((i % 2)) -eq 0 ]] && echo low || echo high )" --silent >/dev/null 2>"$TMP/11_${kind}_u$i.err" &
        fi
        pids+=($!); errs+=("$TMP/11_${kind}_u$i.err")
        if [[ "$kind" != gate ]]; then
            run_note "$id" --from 99 --text "stress-$kind-$i" >"$TMP/11_${kind}_w$i.out" 2>"$TMP/11_${kind}_w$i.err" &
        else
            run_gate append "$id" risk_evaluated pass "note=stress-$kind-$i" >/dev/null 2>"$TMP/11_${kind}_w$i.err" &
        fi
        pids+=($!); errs+=("$TMP/11_${kind}_w$i.err")
    done
    # Every writer must have succeeded: a failed update leaves every record in
    # place, so the presence checks below would pass without it. The one
    # accepted non-zero exit is the note writer's documented "recorded but
    # not committed" outcome: its git commit runs after its lock is released,
    # where three notes committing to one repository can meet git's own
    # index lock. The record is on disk (checked below); update and gate
    # writers never take that route and must exit 0.
    failed=0 uncommitted=0
    for k in "${!pids[@]}"; do
        if ! wait "${pids[$k]}"; then
            out_f="${errs[$k]%.err}.out"
            if [[ "${errs[$k]}" == *_w*.err && -f "$out_f" ]] \
                    && grep -qE '^NOTE_APPENDED_UNCOMMITTED:.*\|git-(add|commit)-failed$' "$out_f"; then
                uncommitted=$((uncommitted + 1))
                echo "  11 $kind: ${errs[$k]##*/}: recorded, commit lost to concurrent git ($(sed 's/.*|//' "$out_f"))"
                continue
            fi
            failed=$((failed + 1))
            echo "  11 $kind: writer ${errs[$k]##*/} failed:"; sed 's/^/    /' "${errs[$k]}"
        fi
    done
    assert_eq "11 $kind: every writer exited 0 (or recorded a note it could not commit)" "0" "$failed"
    for i in 1 2 3; do
        assert_eq "11 $kind: record $i present" "1" "$(marker_count "$(tf "$id")" "stress-$kind-$i")"
        [[ "$kind" == mixed ]] || continue
        assert_eq "11 $kind: gate record $i present" "1" "$(marker_count "$(tf "$id")" "stress-gate-in-$kind-$i")"
    done
done
no_locks_left "11"
fi

# ============================================================
if want 12; then
echo "--- 12. committed rename ---"
new_fixture
# fzf answers from a queue file, one line per call; stdin answers `read`.
FZF_BIN="$TMP/fzf_shim"; mkdir -p "$FZF_BIN"
cat > "$FZF_BIN/fzf" <<'SHIM'
#!/usr/bin/env bash
cat >/dev/null
q="$ULL_FZF_QUEUE"
[[ -s "$q" ]] || exit 1
head -n 1 "$q"
tail -n +2 "$q" > "$q.next" && mv "$q.next" "$q"
SHIM
chmod +x "$FZF_BIN/fzf"
tree_files() { git -C "$D" ls-tree -r --name-only HEAD | grep -F "$1"; }  # <path prefix>
fresh_update() {  # <id>: update <id> in a fresh clone of the committed tree
    local fresh="$TMP/fresh_$1"
    rm -rf "$fresh"; git clone -q "$D" "$fresh" 2>/dev/null || return 9
    ( cd "$fresh" && TASK_DIR=aitasks "$UPDATE" --batch "$1" --priority low --silent )
}

# (a) interactive menu: rename, Done, accept the commit prompt
printf 'rename\nDone - save changes\n' > "$TMP/fzf_queue"
out="$(printf 'renamed\ny\n' | ( cd "$D" && PATH="$FZF_BIN:$PATH" ULL_FZF_QUEUE="$TMP/fzf_queue" \
    TASK_DIR=aitasks "$UPDATE" 50_1 ) 2>&1)"; rc=$?
assert_exit_zero_rc "12a. an interactive child rename commits" "$rc"
assert_contains "12a. ...the session committed" "Committed:" "$out"
assert_eq "12a. the committed tree holds only the new name" "aitasks/t50/t50_1_renamed.md" "$(tree_files aitasks/t50/t50_1_)"
assert_eq "12a. ...and the worktree has nothing left to commit for t50_1" "" "$(git -C "$D" status --porcelain -- aitasks/t50/)"
fresh_update 50_1 >/dev/null 2>"$TMP/12a_fresh.err"; rc=$?
assert_exit_zero_rc "12a. a fresh checkout finds t50_1 once" "$rc"

# (b) batch --name --commit
out="$( cd "$D" && TASK_DIR=aitasks "$UPDATE" --batch 50_2 --name renamed_b --commit --silent 2>&1 )"; rc=$?
assert_exit_zero_rc "12b. a batch child rename commits" "$rc"
assert_eq "12b. the committed tree holds only the new name" "aitasks/t50/t50_2_renamed_b.md" "$(tree_files aitasks/t50/t50_2_)"
fresh_update 50_2 >/dev/null 2>"$TMP/12b_fresh.err"; rc=$?
assert_exit_zero_rc "12b. a fresh checkout finds t50_2 once" "$rc"

# (d)/(e) somebody stages the rename while the commit prompt is open: both
# paths (d), or only the old path's deletion (e). An unrelated staged change
# must stay staged and out of the commit.
mkdir -p "$D/aitasks/t52"
write_task "$D/aitasks/t52/t52_1_a.md" "Ready" "[]" "Child 12d."
write_task "$D/aitasks/t52/t52_2_b.md" "Ready" "[]" "Child 12e."
git -C "$D" add -A && git -C "$D" commit -qm "t52 children"
for case_ in "d:52_1:t52_1_a:both" "e:52_2:t52_2_b:deletion"; do
    IFS=: read -r L id oldbase what <<<"$case_"
    old="aitasks/t52/${oldbase}.md" new="aitasks/t52/t${id}_renamed_$L.md"
    printf 'unrelated %s\n' "$L" >> "$D/aitasks/t60_x.md"; git -C "$D" add -- aitasks/t60_x.md
    printf 'rename\nDone - save changes\n' > "$TMP/fzf_queue"
    # The producer runs inside the pipe, where its failures are invisible: it
    # records each step in $setup, and answers "n" to the commit prompt unless
    # every step held -- so a failed setup can never pass as a staged case.
    setup="$TMP/12${L}_setup"; rm -f "$setup"
    out="$( { printf 'renamed_%s\n' "$L"
              ok=no
              for _ in $(seq 1 100); do [[ -f "$D/$new" ]] && { ok=yes; break; }; sleep 0.1; done
              echo "renamed=$ok" >> "$setup"
              if [[ "$ok" == yes ]]; then
                  if [[ "$what" == both ]]; then git -C "$D" add -A -- "$old" "$new"; else git -C "$D" add -- "$old"; fi \
                      && echo "staged=yes" >> "$setup" || { echo "staged=no" >> "$setup"; ok=no; }
              fi
              if [[ "$ok" == yes ]]; then
                  echo "index=$(git -C "$D" diff --cached --no-renames --name-status -- aitasks/t52/ | tr '\t\n' ' ;')" >> "$setup"
              fi
              [[ "$ok" == yes ]] && printf 'y\n' || printf 'n\n'; } \
            | ( cd "$D" && PATH="$FZF_BIN:$PATH" ULL_FZF_QUEUE="$TMP/fzf_queue" TASK_DIR=aitasks "$UPDATE" "$id" ) 2>&1 )"; rc=$?
    want_index="D $old;"; [[ "$what" == both ]] && want_index="D $old;A $new;"
    assert_eq "12$L. setup: the rename appeared, was staged ($what), and the index holds it" \
        "renamed=yes;staged=yes;index=$want_index" "$(tr '\n' ';' < "$setup" 2>/dev/null | sed 's/;$//')"
    assert_exit_zero_rc "12$L. a rename staged ($what) while the prompt was open commits" "$rc"
    assert_contains "12$L. ...the session committed" "Committed:" "$out"
    assert_eq "12$L. ...the committed tree holds only the new name" "$new" "$(tree_files "aitasks/t52/t${id}_")"
    assert_eq "12$L. ...nothing of the rename is left staged or unstaged" "" "$(git -C "$D" status --porcelain -- aitasks/t52/)"
    assert_eq "12$L. ...the unrelated staged change stays staged" "M  aitasks/t60_x.md" "$(git -C "$D" status --porcelain -- aitasks/t60_x.md)"
    assert_not_contains "12$L. ...and out of the commit" "aitasks/t60_x.md" "$(git -C "$D" show --name-only --format= HEAD)"
    fresh_update "$id" >/dev/null 2>"$TMP/12${L}_fresh.err"; rc=$?
    assert_exit_zero_rc "12$L. a fresh checkout finds t$id once" "$rc"
done
git -C "$D" commit -qm "unrelated" -- aitasks/t60_x.md

# (c) a rename of a never-committed file commits the new file only
write_task "$D/aitasks/t71_draft.md" "Ready" "[]" "Draft 12c."
out="$( cd "$D" && TASK_DIR=aitasks "$UPDATE" --batch 71 --name final_c --commit --silent 2>&1 )"; rc=$?
assert_exit_zero_rc "12c. renaming an untracked task commits" "$rc"
assert_eq "12c. the committed tree holds the new name" "aitasks/t71_final_c.md" "$(tree_files aitasks/t71_)"
no_locks_left "12"
fi

# ============================================================
# Group 13 runs against ULL_SCRIPTS too (pre-fix control): it uses entry points
# and seams only.
#
# waits_on_lock <pid> <retry file> -- true once the writer sleeps in the lock
# retry loop; false as soon as it exits without having done so.
waits_on_lock() {
    local i=0
    while [[ ! -e "$2" ]]; do
        kill -0 "$1" 2>/dev/null || return 1
        (( i >= 100 )) && return 1
        i=$((i + 1)); sleep 0.1
    done
    return 0
}
# excluded <label> <held ns> <id> <file> <pattern> <run_note|run_gate> <args...>
# With <held ns> held by a live process, the writer must wait and write nothing;
# after the release its one record lands.
excluded() {
    local label="$1" ns="$2" id="$3" file="$4" pat="$5"; shift 5
    local w_pid wrc retry="$TMP/retry_$label"
    hold_lock "$ns" "$id"
    ( export PATH="$SHIM:$PATH" ULL_RETRY="$retry"; "$@" ) \
        >"$TMP/13_$label.out" 2>"$TMP/13_$label.err" &
    w_pid=$!
    if waits_on_lock "$w_pid" "$retry"; then assert_record_pass
    else assert_record_fail "13 $label: the writer did not wait for the held $ns lock"; fi
    assert_eq "13 $label: nothing lands while the $ns lock is held" "0" "$(marker_count "$file" "$pat")"
    release_hold
    wait "$w_pid"; wrc=$?
    assert_exit_zero_rc "13 $label: the writer succeeds after the release" "$wrc"
    assert_eq "13 $label: its record landed once" "1" "$(marker_count "$file" "$pat")"
}
note_id_in() {  # <file> -> the first note's id
    sed -n 's/^> \*\*.* note:.*\*\* id=\([^ ]*\).*/\1/p' "$1" | head -n 1
}
if want 13; then
echo "--- 13. the append writers exclude each other ---"
new_fixture
SHIM="$TMP/shim13"; mkdir -p "$SHIM"
# Only the lock retry loop sleeps 0.3s, so the file means "waiting on a lock".
cat > "$SHIM/sleep" <<EOF
#!/bin/sh
[ "\$1" = 0.3 ] && [ -n "\${ULL_RETRY:-}" ] && : > "\$ULL_RETRY"
exec "$(command -v sleep)" "\$@"
EOF
chmod +x "$SHIM/sleep"

excluded note gate 60 "$(tf 60)" "record-13a" run_note 60 --from 99 --text "record-13a"
excluded append note 61 "$(tf 61)" "record-13b" run_gate append 61 risk_evaluated pass "note=record-13b"
excluded begin note 62 "$(tf 62)" "status=running" run_gate begin-procedure 62 risk_evaluated
if $PY_OK; then
    AIT_GATES_BACKEND=python excluded pybackend note 63 "$(tf 63)" "record-13d" \
        run_gate append 63 risk_evaluated pass "note=record-13d"

    mkdir -p "$D/aitasks/archived"
    arch="$D/aitasks/archived/t72_x.md"
    write_task "$arch" "Done" "[]" "Archived body." "archival_id: arc_0123456789abcdef"
    git -C "$D" add -A && git -C "$D" commit -qm "archive t72"
    excluded guarded note 72 "$arch" "gate:workflow_done" \
        run_gate append --only-if-archived-by "$(git -C "$D" rev-parse HEAD)" 72 workflow_done pass

    run_note 64 --from 99 --text "to acknowledge" >/dev/null 2>&1
    excluded read gate 64 "$(tf 64)" "note:read" \
        run_note read 64 --by t64 --ids "$(note_id_in "$(tf 64)")" --mode explicit
fi

# Partial acquisition: the gate lock stays held past the retry budget. Both
# writers wait at once, on different tasks.
before_n="$(cat "$(tf 65)")"; before_g="$(cat "$(tf 66)")"
hold_lock gate 65; hold_n_dir="$HOLD_DIR" hold_n_pid="$HOLD_PID"
hold_lock gate 66
run_note 65 --from 99 --text "blocked" >"$TMP/13p_n.out" 2>"$TMP/13p_n.err" & n_pid=$!
run_gate append 66 risk_evaluated pass >"$TMP/13p_g.out" 2>&1 & g_pid=$!
wait "$n_pid"; n_rc=$?
wait "$g_pid"; g_rc=$?
assert_exit_nonzero_rc "13p. the note fails on the held gate lock" "$n_rc"
assert_eq "13p. ...with its typed outcome" "NOTE_ERROR:lock-unavailable:65" "$(cat "$TMP/13p_n.out")"
assert_contains "13p. ...and stderr names the gate lock" \
    "Failed to acquire gate append lock for 65" "$(cat "$TMP/13p_n.err")"
assert_exit_nonzero_rc "13p. the gate append fails on the held gate lock" "$g_rc"
assert_contains "13p. ...with the gate diagnostic" \
    "Failed to acquire gate append lock for 66" "$(cat "$TMP/13p_g.out")"
assert_eq "13p. the note's task file is unchanged" "$before_n" "$(cat "$(tf 65)")"
assert_eq "13p. the gate's task file is unchanged" "$before_g" "$(cat "$(tf 66)")"
for id in 65 66; do
    assert_dir_not_exists "13p. t$id: the writer's note lock was released" "$(lockd note "$id")"
    assert_dir_exists "13p. t$id: the holder's lock is intact" "$(lockd gate "$id")"
done
: > "$hold_n_dir/release"; wait "$hold_n_pid" 2>/dev/null
release_hold

# Both locks name the process that writes: a subshell of aitask_note.sh, not the
# script. AIT_NOTE_ID_CMD runs in a command substitution inside the locked
# section; `exec` replaces that shell, so the probe's parent is the writer.
cat > "$TMP/pid_probe.sh" <<'EOF'
#!/bin/sh
echo "$PPID" > "$ULL_PROBE/pid.tmp" && mv "$ULL_PROBE/pid.tmp" "$ULL_PROBE/paused"
i=0
while [ ! -e "$ULL_PROBE/resume" ] && [ "$i" -lt 100 ]; do i=$((i + 1)); sleep 0.05; done
printf '2026-01-01T00:00:00Z.%s' "$ULL_HEX"
EOF
chmod +x "$TMP/pid_probe.sh"
echo 'unset BASHPID' > "$TMP/no_bashpid.sh"
owner_case() {  # <label> <hex digit> <bash_env file or ""> <id> <note args...>
    local label="$1" hex="$2" benv="$3" id="$4"; shift 4
    local probe="$TMP/probe_$label" s_pid writer wrc
    mkdir -p "$probe"
    ( cd "$D" && exec env ${benv:+BASH_ENV="$benv"} AIT_DIR="$CODE" ULL_PROBE="$probe" \
        ULL_HEX="$(printf "%024d" 0 | tr 0 "$hex")" ULL_HELPER="$TMP/pid_probe.sh" AIT_NOTE_ID_CMD='exec "$ULL_HELPER"' \
        "$NOTE" "$@" ) >"$TMP/13o_$label.out" 2>&1 &
    s_pid=$!
    synced "13o $label: the writer paused inside its locked section" "$probe/paused"
    writer="$(cat "$probe/paused" 2>/dev/null)"
    [[ -n "$writer" && "$writer" != "$s_pid" ]] && assert_record_pass \
        || assert_record_fail "13o $label: the writer ($writer) is not a subshell of the script ($s_pid)"
    assert_eq "13o $label: the note lock names the writer" "$writer" "$(cat "$(lockd note "$id")/pid" 2>/dev/null)"
    assert_eq "13o $label: the gate lock names the writer" "$writer" "$(cat "$(lockd gate "$id")/pid" 2>/dev/null)"
    : > "$probe/resume"
    wait "$s_pid"; wrc=$?
    assert_exit_zero_rc "13o $label: the writer succeeds" "$wrc"
}
assert_eq "13o. the fallback cases really run without BASHPID" "[]" \
    "$(BASH_ENV="$TMP/no_bashpid.sh" bash -c 'echo "[${BASHPID:-}]"')"
owner_case append a "" 67 67 --from 99 --text "owner one"
owner_case append_nopid b "$TMP/no_bashpid.sh" 68 68 --from 99 --text "owner two"
if $PY_OK; then
    owner_case read c "" 67 read 67 --by t67 --ids "$(note_id_in "$(tf 67)")" --mode explicit
    owner_case read_nopid d "$TMP/no_bashpid.sh" 68 read 68 --by t68 --ids "$(note_id_in "$(tf 68)")" --mode explicit

    # A receipt whose commit is slow keeps both locks: a gate append started
    # during that commit waits, and both records survive.
    run_note 69 --from 99 --text "slow commit" >/dev/null 2>&1
    GSHIM="$TMP/gitshim13"; mkdir -p "$GSHIM"
    cat > "$GSHIM/git" <<EOF
#!/bin/sh
for a in "\$@"; do
    [ "\$a" = commit ] || continue
    : > "$TMP/commit_paused"
    i=0
    while [ ! -e "$TMP/commit_resume" ] && [ "\$i" -lt 200 ]; do i=\$((i + 1)); sleep 0.05; done
    break
done
exec "$(command -v git)" "\$@"
EOF
    chmod +x "$GSHIM/git"
    ids69="$(note_id_in "$(tf 69)")"
    ( export PATH="$GSHIM:$PATH"; run_note read 69 --by t69 --ids "$ids69" --mode explicit ) \
        >"$TMP/13s_r.out" 2>"$TMP/13s_r.err" &
    r_pid=$!
    synced "13s. the receipt commit started" "$TMP/commit_paused"
    assert_eq "13s. the receipt is written before its commit" "1" "$(marker_count "$(tf 69)" "note:read")"
    ( export PATH="$SHIM:$PATH" ULL_RETRY="$TMP/retry_slow"
      run_gate append 69 risk_evaluated pass "note=record-13s" ) >/dev/null 2>"$TMP/13s_g.err" &
    g_pid=$!
    if waits_on_lock "$g_pid" "$TMP/retry_slow"; then assert_record_pass
    else assert_record_fail "13s. the gate append did not wait for the receipt commit"; fi
    kill -0 "$g_pid" 2>/dev/null && assert_record_pass \
        || assert_record_fail "13s. the gate append is not alive during the commit"
    assert_eq "13s. its record is absent while the commit is paused" "0" "$(marker_count "$(tf 69)" "record-13s")"
    : > "$TMP/commit_resume"
    wait "$r_pid"; r_rc=$?
    wait "$g_pid"; g_rc=$?
    assert_exit_zero_rc "13s. the receipt is recorded" "$r_rc"
    assert_exit_zero_rc "13s. the gate append succeeds" "$g_rc"
    assert_eq "13s. the receipt is kept" "1" "$(marker_count "$(tf 69)" "note:read")"
    assert_eq "13s. the gate record is kept" "1" "$(marker_count "$(tf 69)" "record-13s")"
else
    echo "SKIP: group 13 read, guarded and python-backend cases need python"
fi
no_locks_left "13"
fi

assert_counters_load
echo ""
echo "========================="
echo "Results: $PASS/$TOTAL passed, $FAIL failed"
[[ "$FAIL" -eq 0 ]] && echo "All tests PASSED" || echo "Some tests FAILED"
[[ "$FAIL" -eq 0 ]]
