#!/usr/bin/env bash
# test_archive_writer_lock.sh - the archive writer lock serializes every bundle
# writer (zip-old, zip-old unpack, migrate-archives) on one data store, across
# linked checkouts, and a writer killed mid-change cannot land a stale rename or
# deletion after another writer reclaimed the lock.
# Run: bash tests/test_archive_writer_lock.sh
#
# Writers are paused deterministically through the test-only hook
# AIT_ARCHIVE_WRITER_HOOK (file handshakes, bounded polling). AITASKS_LOCK_DIR is
# unset for every run: a shared override would hide the defect under test.
# AIT_TEST_SCRIPTS_DIR overlays another archive_utils.sh / aitask_zip_old.sh /
# aitask_migrate_archives.sh onto both checkouts (mutant controls).

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd
. "$PROJECT_DIR/tests/lib/asserts.sh"
. "$PROJECT_DIR/tests/lib/framework_copy.sh"

PASS=0
FAIL=0
TOTAL=0
unset AITASKS_LOCK_DIR

ROOT="$(mktemp -d)"
cleanup() { chmod -R u+rwX "$ROOT" 2>/dev/null || true; rm -rf "$ROOT"; }
trap cleanup EXIT

# --- Fixture: one data store, two checkouts (main + a --link-worktree'd one) ---
build_fixture() {
    local base="$1"
    git init --bare --quiet "$base/remote.git"
    git clone --quiet "$base/remote.git" "$base/local" 2>/dev/null
    (
        cd "$base/local" || exit 1
        git config user.email "test@test.com"
        git config user.name "Test"
        copy_framework_tree "$PROJECT_DIR/.aitask-scripts" .aitask-scripts
        cp "$PROJECT_DIR/ait" .
        if [[ -n "${AIT_TEST_SCRIPTS_DIR:-}" ]]; then
            cp "$AIT_TEST_SCRIPTS_DIR/lib/archive_utils.sh" .aitask-scripts/lib/
            cp "$AIT_TEST_SCRIPTS_DIR/aitask_zip_old.sh" "$AIT_TEST_SCRIPTS_DIR/aitask_migrate_archives.sh" .aitask-scripts/
        fi
        git add -A && git commit -q -m init && git push -q 2>/dev/null || true
        (
            export SCRIPT_DIR="$PWD/.aitask-scripts"
            source .aitask-scripts/lib/task_utils.sh
            source .aitask-scripts/aitask_setup.sh --source-only
            SCRIPT_DIR="$PWD/.aitask-scripts"
            setup_data_branch </dev/null >/dev/null 2>&1
        )
        git worktree add -q -b aitask/tL "$base/local/aiwork/tL" HEAD
        bash .aitask-scripts/aitask_init_data.sh --link-worktree "$base/local/aiwork/tL" >/dev/null 2>&1
        mkdir -p aitasks/archived aiplans/archived
    )
    MAIN="$base/local"
    LINKED="$base/local/aiwork/tL"
    ARCH="$MAIN/aitasks/archived"
    mkdir -p "$base/tmp_main" "$base/tmp_linked"
    TMP_MAIN="$base/tmp_main"
    TMP_LINKED="$base/tmp_linked"
}

# Run a helper function in a checkout's own copy of the libs.
in_checkout() {
    local c="$1"; shift
    (cd "$c" && SCRIPT_DIR="$c/.aitask-scripts" bash -c '
        source "$SCRIPT_DIR/lib/terminal_compat.sh"
        source "$SCRIPT_DIR/lib/task_utils.sh"
        source "$SCRIPT_DIR/lib/archive_utils.sh"
        "$@"' _ "$@")
}

mk_zst() { local a="$1" d kv; shift; d=$(mktemp -d "$ROOT/st.XXXXXX")
    for kv in "$@"; do printf '%s\n' "${kv#*=}" > "$d/${kv%%=*}"; done
    mkdir -p "$(dirname "$a")"; tar -cf - -C "$d" . | zstd -q -f -o "$a"; rm -rf "$d"; }
mk_gz() { local a="$1" d kv; shift; d=$(mktemp -d "$ROOT/st.XXXXXX")
    for kv in "$@"; do printf '%s\n' "${kv#*=}" > "$d/${kv%%=*}"; done
    mkdir -p "$(dirname "$a")"; tar -czf "$a" -C "$d" .; rm -rf "$d"; }
zlist() { zstd -dc "$1" 2>/dev/null | tar -tf - 2>/dev/null | sed 's|^\./||' | grep -v '^$' | grep -v '/$' | LC_ALL=C sort | tr '\n' ' '; }
sha() { sha256sum "$1" 2>/dev/null | cut -d' ' -f1; }

# The pausing hook: at phase $HOOK_PHASE (first time only) it records
# "<its pid> <its parent pid>", creates <dir>/reached and waits for <dir>/go.
HOOK="$ROOT/hook.sh"
cat > "$HOOK" <<'EOF'
#!/usr/bin/env bash
[[ "$1" == "$HOOK_PHASE" ]] || exit 0
[[ -e "$HOOK_DIR/reached" ]] && exit 0
echo "$$ $PPID" > "$HOOK_DIR/pids"
touch "$HOOK_DIR/reached"
for _ in $(seq 1 600); do [[ -e "$HOOK_DIR/go" ]] && exit 0; sleep 0.05; done
exit 0
EOF
chmod +x "$HOOK"

# wait_for_file <path> <label>: bounded; a timeout fails the assertion.
wait_for_file() {
    for _ in $(seq 1 300); do [[ -e "$1" ]] && return 0; sleep 0.05; done
    echo "FAIL: timed out waiting for $2"; FAIL=$((FAIL + 1)); TOTAL=$((TOTAL + 1))
    return 1
}
# wait_pids_gone <pid>...: bounded; a timeout fails the assertion.
wait_pids_gone() {
    local p alive
    for _ in $(seq 1 300); do
        alive=0
        for p in "$@"; do kill -0 "$p" 2>/dev/null && alive=1; done
        (( alive == 0 )) && return 0
        sleep 0.05
    done
    echo "FAIL: timed out waiting for pids $* to exit"; FAIL=$((FAIL + 1)); TOTAL=$((TOTAL + 1))
    return 1
}

# start_writer <checkout> <tmpdir> <hookdir> <phase> <script> <args...>: runs the
# writer in the background; WPID is the writer's main shell, output in <hookdir>/out.
start_writer() {
    local c="$1" t="$2" hd="$3" ph="$4" script="$5"; shift 5
    mkdir -p "$hd"
    ( cd "$c" && TMPDIR="$t" HOOK_PHASE="$ph" HOOK_DIR="$hd" AIT_ARCHIVE_WRITER_HOOK="$HOOK" \
        exec bash ".aitask-scripts/$script" "$@" > "$hd/out" 2>&1 ) &
    WPID=$!
}
# run_writer <checkout> <tmpdir> <script> <args...>: WOUT / WRC.
run_writer() {
    local c="$1" t="$2" script="$3"; shift 3
    WRC=0
    WOUT=$(cd "$c" && TMPDIR="$t" bash ".aitask-scripts/$script" "$@" 2>&1) || WRC=$?
}

echo "=== test_archive_writer_lock.sh ==="

# --- 1: preconditions ---
echo "--- 1: the lock is keyed on the data store, not on TMPDIR or the checkout ---"
F="$ROOT/f1"; mkdir -p "$F"; build_fixture "$F"
fb_main=$(cd "$MAIN" && TMPDIR="$TMP_MAIN" in_checkout "$MAIN" ait_lock_dir archive_writers)
fb_linked=$(cd "$LINKED" && TMPDIR="$TMP_LINKED" in_checkout "$LINKED" ait_lock_dir archive_writers)
assert_eq "1: the TMPDIR-keyed fallback paths differ between the checkouts" "differ" \
    "$([[ "$fb_main" != "$fb_linked" ]] && echo differ || echo same)"
lk_main=$(TMPDIR="$TMP_MAIN" in_checkout "$MAIN" archive_writer_lock_dir aitasks/archived aiplans/archived)
lk_linked=$(TMPDIR="$TMP_LINKED" in_checkout "$LINKED" archive_writer_lock_dir aitasks/archived aiplans/archived)
lk_main_other=$(TMPDIR="$TMP_LINKED" in_checkout "$MAIN" archive_writer_lock_dir aitasks/archived aiplans/archived)
assert_eq "1: both checkouts resolve one lock path" "$lk_main" "$lk_linked"
assert_eq "1: the lock path does not depend on TMPDIR" "$lk_main" "$lk_main_other"
assert_contains "1: it lives in a git admin dir" "aitask-archive-writers.lock" "$lk_main"
LOCK="$lk_main"

# --- 2: interleaving across checkouts ---
interleave() {  # interleave <writer-B checkout> <writer-B tmp> <label>
    local bc="$1" bt="$2" label="$3" hd
    mk_zst "$ARCH/_b0/old0.tar.zst" "t10_a.md=a"
    mk_gz "$ARCH/_b0/old0.tar.gz" "t11_gzonly.md=g"
    echo new > "$ARCH/t12_new.md"
    local s0 s1; s0=$(sha "$ARCH/_b0/old0.tar.zst"); s1=$(sha "$ARCH/_b0/old0.tar.gz")
    hd="$ROOT/h_$label"
    start_writer "$MAIN" "$TMP_MAIN" "$hd" after_read aitask_migrate_archives.sh --delete-old
    local apid=$WPID
    wait_for_file "$hd/reached" "$label: migration paused after reading" || true
    run_writer "$bc" "$bt" aitask_zip_old.sh --no-commit
    assert_eq "$label: zip-old refused while migration holds the lock" "1" "$WRC"
    assert_contains "$label: refusal names the other writer" "another archive writer" "$WOUT"
    assert_eq "$label: bundle unchanged" "$s0" "$(sha "$ARCH/_b0/old0.tar.zst")"
    assert_eq "$label: twin unchanged" "$s1" "$(sha "$ARCH/_b0/old0.tar.gz")"
    assert_file_exists "$label: loose file kept" "$ARCH/t12_new.md"
    run_writer "$MAIN" "$TMP_MAIN" aitask_zip_old.sh unpack 10
    assert_eq "$label: unpack refused too" "1" "$WRC"
    assert_contains "$label: unpack refusal names the other writer" "another archive writer" "$WOUT"
    run_writer "$bc" "$bt" aitask_zip_old.sh --dry-run
    assert_eq "$label: a dry run takes no lock" "0" "$WRC"
    run_writer "$bc" "$bt" aitask_migrate_archives.sh --dry-run
    assert_eq "$label: a migrate dry run takes no lock" "0" "$WRC"
    touch "$hd/go"
    local arc=0; wait "$apid" || arc=$?
    assert_eq "$label: migration finished" "0" "$arc"
    run_writer "$bc" "$bt" aitask_zip_old.sh --no-commit
    assert_eq "$label: zip-old reruns after the lock is free" "0" "$WRC"
    assert_eq "$label: final bundle holds every record" "t10_a.md t11_gzonly.md t12_new.md " "$(zlist "$ARCH/_b0/old0.tar.zst")"
    assert_file_not_exists "$label: twin gone" "$ARCH/_b0/old0.tar.gz"
    assert_file_not_exists "$label: loose file gone" "$ARCH/t12_new.md"
    rm -rf "${ARCH:?}/_b0"
}
echo "--- 2: migration cannot publish a stale bundle over zip-old ---"
interleave "$LINKED" "$TMP_LINKED" "2-linked"
interleave "$MAIN" "$TMP_MAIN" "2-same"

# --- 3: a writer interrupted after reading leaves a reclaimable lock ---
echo "--- 3: dead holder ---"
mk_zst "$ARCH/_b0/old0.tar.zst" "t10_a.md=a"; echo n > "$ARCH/t12_new.md"
printf '#!/usr/bin/env bash\n[[ "$1" == after_read ]] && exit 1\nexit 0\n' > "$ROOT/die.sh"; chmod +x "$ROOT/die.sh"
WRC=0; (cd "$MAIN" && TMPDIR="$TMP_MAIN" AIT_ARCHIVE_WRITER_HOOK="$ROOT/die.sh" bash .aitask-scripts/aitask_zip_old.sh --no-commit >/dev/null 2>&1) || WRC=$?
assert_eq "3: interrupted writer exits 99" "99" "$WRC"
assert_dir_exists "3: its lock is left behind" "$LOCK"
run_writer "$LINKED" "$TMP_LINKED" aitask_zip_old.sh --no-commit
assert_eq "3: the next writer reclaims it" "0" "$WRC"
assert_eq "3: and publishes" "t10_a.md t12_new.md " "$(zlist "$ARCH/_b0/old0.tar.zst")"
rm -rf "${ARCH:?}/_b0"

# --- 4: kill only the main shell while it is paused after reading ---
echo "--- 4: killed after reading, a stale read never publishes ---"
mk_zst "$ARCH/_b0/old0.tar.zst" "t10_a.md=a"; echo n > "$ARCH/t12_new.md"
hd="$ROOT/h4"; start_writer "$MAIN" "$TMP_MAIN" "$hd" after_read aitask_zip_old.sh --no-commit
wait_for_file "$hd/reached" "4: writer A paused" || true
hpid=""; hppid=""; read -r hpid hppid < "$hd/pids" || true
kill -9 "$WPID" 2>/dev/null || true
echo late > "$ARCH/t15_late.md"
run_writer "$LINKED" "$TMP_LINKED" aitask_zip_old.sh --no-commit
assert_eq "4: writer B reclaims the dead lock and publishes" "0" "$WRC"
assert_eq "4: B's bundle" "t10_a.md t12_new.md t15_late.md " "$(zlist "$ARCH/_b0/old0.tar.zst")"
bsha=$(sha "$ARCH/_b0/old0.tar.zst")
touch "$hd/go"; wait_pids_gone "$hpid" "$hppid" || true
assert_eq "4: B's bundle survives A's leftovers" "$bsha" "$(sha "$ARCH/_b0/old0.tar.zst")"
assert_eq "4: no temp left" "" "$(find "$ARCH" -name '.*.tmp.*' | head -1)"
rm -rf "${ARCH:?}/_b0"

# --- 5: kill only the main shell after the rename was dispatched ---
echo "--- 5: killed after dispatch, the guard holds until the rename ends ---"
mk_zst "$ARCH/_b0/old0.tar.zst" "t10_a.md=a"; echo n > "$ARCH/t12_new.md"
s0=$(sha "$ARCH/_b0/old0.tar.zst")
hd="$ROOT/h5"; start_writer "$MAIN" "$TMP_MAIN" "$hd" before_rename aitask_zip_old.sh --no-commit
wait_for_file "$hd/reached" "5: writer A paused in its rename child" || true
hpid=""; hppid=""; read -r hpid hppid < "$hd/pids" || true
kill -9 "$WPID" 2>/dev/null || true
echo late > "$ARCH/t15_late.md"
run_writer "$LINKED" "$TMP_LINKED" aitask_zip_old.sh --no-commit
assert_eq "5: B is refused while A's rename child holds the guard" "1" "$WRC"
assert_contains "5: refusal names the other writer" "another archive writer" "$WOUT"
assert_eq "5: bundle still the fixture" "$s0" "$(sha "$ARCH/_b0/old0.tar.zst")"
assert_file_exists "5: t15_late still loose" "$ARCH/t15_late.md"
touch "$hd/go"; wait_pids_gone "$hpid" "$hppid" || true
assert_eq "5: A's rename landed" "t10_a.md t12_new.md " "$(zlist "$ARCH/_b0/old0.tar.zst")"
run_writer "$LINKED" "$TMP_LINKED" aitask_zip_old.sh --no-commit
assert_eq "5: B reruns after A's child is gone" "0" "$WRC"
assert_eq "5: B's bundle" "t10_a.md t12_new.md t15_late.md " "$(zlist "$ARCH/_b0/old0.tar.zst")"
assert_eq "5: no temp left" "" "$(find "$ARCH" -name '.*.tmp.*' | head -1)"
assert_eq "5: no guard record left" "" "$(ls -A "$LOCK.gc" 2>/dev/null)"
rm -rf "${ARCH:?}/_b0"

# --- 6: TERM to the guarded child after token validation ---
echo "--- 6: TERM ends the guarded child, never the main shell ---"
mk_zst "$ARCH/_b0/old0.tar.zst" "t10_a.md=a"; echo n > "$ARCH/t12_new.md"
s0=$(sha "$ARCH/_b0/old0.tar.zst")
hd="$ROOT/h6"; start_writer "$MAIN" "$TMP_MAIN" "$hd" before_rename aitask_zip_old.sh --no-commit
apid=$WPID
wait_for_file "$hd/reached" "6: writer A paused in its rename child" || true
hpid=""; hppid=""; read -r hpid hppid < "$hd/pids" || true
kill -TERM "$hppid" 2>/dev/null || true
touch "$hd/go"
wait_pids_gone "$hppid" || true
arc6=0; wait "$apid" || arc6=$?
assert_eq "6: A's main shell was not killed by the child's re-raise; it failed by itself" "1" "$arc6"
assert_contains "6: A reported the refused change" "zip-old: bundle write failed" "$(cat "$hd/out")"
assert_eq "6: bundle byte-identical (no rename)" "$s0" "$(sha "$ARCH/_b0/old0.tar.zst")"
assert_file_exists "6: loose file kept" "$ARCH/t12_new.md"
assert_eq "6: guard released" "" "$(ls -A "$LOCK.gc" 2>/dev/null)"

echo "--- 6b: TERM with a competing writer ---"
hd="$ROOT/h6b"; start_writer "$MAIN" "$TMP_MAIN" "$hd" before_rename aitask_zip_old.sh --no-commit
wait_for_file "$hd/reached" "6b: writer A paused" || true
hpid=""; hppid=""; read -r hpid hppid < "$hd/pids" || true
kill -9 "$WPID" 2>/dev/null || true
kill -TERM "$hppid" 2>/dev/null || true
touch "$hd/go"; wait_pids_gone "$hpid" "$hppid" || true
echo late > "$ARCH/t15_late.md"
run_writer "$LINKED" "$TMP_LINKED" aitask_zip_old.sh --no-commit
assert_eq "6b: B publishes" "0" "$WRC"
assert_eq "6b: B's bundle" "t10_a.md t12_new.md t15_late.md " "$(zlist "$ARCH/_b0/old0.tar.zst")"
rm -rf "${ARCH:?}/_b0"

# --- 7: unpack's delayed empty-bundle deletion vs a competing writer ---
echo "--- 7: a removal child outliving its writer cannot delete a later bundle ---"
mk_zst "$ARCH/_b0/old0.tar.zst" "t10_a.md=a"
printf -- '---\npriority: medium\neffort: low\ndepends: [10]\nstatus: Ready\n---\nx\n' > "$MAIN/aitasks/t900_dep.md"
hd="$ROOT/h7"; start_writer "$MAIN" "$TMP_MAIN" "$hd" before_remove aitask_zip_old.sh unpack 10
wait_for_file "$hd/reached" "7: unpack paused before its cleanup" || true
hpid=""; hppid=""; read -r hpid hppid < "$hd/pids" || true
assert_file_exists "7: t10 restored before the cleanup" "$ARCH/t10_a.md"
kill -9 "$WPID" 2>/dev/null || true
echo b > "$ARCH/t11_b.md"
run_writer "$LINKED" "$TMP_LINKED" aitask_zip_old.sh --no-commit
assert_eq "7: B refused while A's removal child holds the guard" "1" "$WRC"
assert_file_exists "7: t11_b still loose" "$ARCH/t11_b.md"
touch "$hd/go"; wait_pids_gone "$hpid" "$hppid" || true
assert_file_not_exists "7: A's cleanup completed" "$ARCH/_b0/old0.tar.zst"
run_writer "$LINKED" "$TMP_LINKED" aitask_zip_old.sh --no-commit
assert_eq "7: B reruns" "0" "$WRC"
assert_eq "7: B's bundle holds exactly t11_b" "t11_b.md " "$(zlist "$ARCH/_b0/old0.tar.zst")"
assert_file_exists "7: restored t10_a untouched" "$ARCH/t10_a.md"
rm -rf "${ARCH:?}/_b0" "$ARCH/t10_a.md" "$MAIN/aitasks/t900_dep.md"

# --- 8: every removal site holds the guard while paused ---
echo "--- 8: removal sites hold the guard ---"
removal_site() {  # removal_site <label> <script> <args...>
    local label="$1"; shift
    hd="$ROOT/h8_$label"; start_writer "$MAIN" "$TMP_MAIN" "$hd" before_remove "$@"
    local apid=$WPID
    wait_for_file "$hd/reached" "8 $label: paused before removing" || true
    echo x > "$ARCH/t13_x.md"
    run_writer "$LINKED" "$TMP_LINKED" aitask_zip_old.sh --no-commit
    assert_eq "8 $label: a contender is refused while the removal is paused" "1" "$WRC"
    rm -f "$ARCH/t13_x.md"
    touch "$hd/go"; wait "$apid" || true
}
mk_zst "$ARCH/_b0/old0.tar.zst" "t10_a.md=a"; mk_gz "$ARCH/_b0/old0.tar.gz" "t11_g.md=g"; echo n > "$ARCH/t12_new.md"
removal_site zip-old aitask_zip_old.sh --no-commit
assert_file_not_exists "8 zip-old: the twin and loose source were removed afterwards" "$ARCH/t12_new.md"
rm -rf "${ARCH:?}/_b0"
mk_zst "$ARCH/_b0/old0.tar.zst" "t10_a.md=a"; mk_gz "$ARCH/_b0/old0.tar.gz" "t11_g.md=g"
removal_site migrate aitask_migrate_archives.sh --delete-old
assert_file_not_exists "8 migrate: the source was deleted afterwards" "$ARCH/_b0/old0.tar.gz"
rm -rf "${ARCH:?}/_b0"

echo ""
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
if [[ $FAIL -eq 0 ]]; then
    echo "ALL TESTS PASSED"
else
    echo "SOME TESTS FAILED"
    exit 1
fi
