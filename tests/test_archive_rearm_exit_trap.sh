#!/usr/bin/env bash
# test_archive_rearm_exit_trap.sh - EXIT-trap re-arm sites keep the archive
# sweep (t2032).
#
# lib/archive_utils.sh sweeps this shell's `ait-archive.<owner>.*` extraction
# dirs from the EXIT trap. A later `trap X EXIT` / `trap - EXIT` replaces that
# trap, so every bundled `$( resolve … )` made in the process leaked a dir.
# ait_archive_rearm_exit_trap, called right after such a `trap`, puts the sweep
# back. tests/test_archive_rearm_tripwire.py enforces that every site calls it;
# this file proves what the call does:
#
#   1-3   plain handler / cleared trap: swept, handler runs, status kept;
#         case 2 is the no-re-arm control that leaks
#   4-6   the ledger lock's three spellings: the bare and explicit-status forms
#         keep their status, the misuse form still trips the first-command
#         detector -- with a real lock dir, released in every case
#   7     idempotence
#   8a-d  a `( )` child that re-arms its own trap never deletes the parent's
#         live extraction (8a/8d: the inherited _AIT_ARCHIVE_TMPDIR case,
#         incl. the bash 3.2 path), but still cleans up its own (8c)
#   9-10  lib/registry_lock.sh: acquire/release with the archive lib loaded,
#         and the guard when it is not
#   M     caller EXIT-trap shapes x registry_lock (t2322), M-lit, M-bs
#   P     the script's positional parameters reach the caller's handler
#         through the sweep chain, alone, under registry_lock and behind a
#         txn prepend (t2332)
#   R-term re-arm stays a no-op (no recursion, caller runs once) for the
#         chain re-installed with a terminator / newline / prefix (t2332)
#   R1-R2 real entry points -- `aitask_gate.sh append` and `aitask_note.sh`:
#         a task that exists only inside an archive bundle is refused (its
#         extraction is swept at exit) and leaves nothing behind; a loose
#         archived task stays writable and the write survives the exit
#
# Each case is a child script run under its own probe TMPDIR; what matters is
# what the child's EXIT leaves behind. Assertions stay in this shell.
#
# Run: bash tests/test_archive_rearm_exit_trap.sh
#      SHELL_UNDER_TEST=/bin/bash bash tests/test_archive_rearm_exit_trap.sh

# SC2016: the single-quoted case bodies are child-script source, expanded there.
# SC2010: probe dirs hold only mktemp names, as in test_resolve_tar_zst.sh.
# shellcheck disable=SC2016,SC2010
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

LIB="$PROJECT_DIR/.aitask-scripts/lib"
SHELL_UNDER_TEST="${SHELL_UNDER_TEST:-${BASH:-bash}}"
WARN="ran behind another command"
# The sweep chain's installed trap text (_AIT_ARCHIVE_CHAIN_CMD, t2332).
CH='_ait_archive_exit_chain "$@"'

FIX="$(mktemp -d "${TMPDIR:-/tmp}/test_archive_rearm_XXXXXX")"
trap 'rm -rf "$FIX"' EXIT
export AITASKS_LOCK_DIR="$FIX/locks"
mkdir -p "$AITASKS_LOCK_DIR"

# A one-file bundle every case extracts from.
mkdir -p "$FIX/st"
echo "bundled content" > "$FIX/st/t91_j.md"
ARCHIVE="$FIX/old0.tar.zst"
tar -cf - -C "$FIX/st" t91_j.md | zstd -q -o "$ARCHIVE"

# run_case <body> [pre] [libs] -> RC, OUT, LEFT (ait-archive.* dirs left in the
# probe after the child exited), MARK (a file the body may append to).
# <pre> runs before any lib is sourced; <libs>=noarchive leaves archive_utils
# out (and makes no extraction).
run_case() {
    local body="$1" pre="${2:-}" libs="${3:-}"
    PROBE="$(mktemp -d "$FIX/probe.XXXXXX")"
    MARK="$PROBE.mark"
    : > "$MARK"
    {
        echo '#!/usr/bin/env bash'
        echo 'set -uo pipefail'
        printf '%s\n' "$pre"
        echo "export SCRIPT_DIR='$PROJECT_DIR/.aitask-scripts'"
        echo "A='$ARCHIVE' MARK='$MARK'"
        echo ". '$LIB/terminal_compat.sh'"
        echo ". '$LIB/stale_lock.sh'"
        echo ". '$LIB/ledger_block.sh'"
        echo ". '$LIB/registry_lock.sh'"
        if [[ "$libs" != noarchive ]]; then
            echo ". '$LIB/archive_utils.sh'"
            # A bundled extraction inside $( ): its dir outlives the
            # subshell, and only the owning shell's EXIT sweep removes it.
            cat <<'EOF'
xt() { _extract_from_archive "$A" t91_j.md && echo "$_AIT_EXTRACT_RESULT"; }
f="$(xt)"; [[ -s "$f" ]] || { echo "NO_EXTRACTION"; exit 99; }
EOF
        fi
        printf '%s\n' "$body"
    } > "$PROBE.sh"
    RC=0
    OUT="$(TMPDIR="$PROBE" "$SHELL_UNDER_TEST" "$PROBE.sh" 2>&1)" || RC=$?
    LEFT="$(ls -A "$PROBE" 2>/dev/null | grep -c '^ait-archive\.' || true)"
}

echo "=== test_archive_rearm_exit_trap.sh (bash $("$SHELL_UNDER_TEST" -c 'printf %s "$BASH_VERSION"')) ==="

# --- 1-3: plain handlers -------------------------------------------------------
echo "--- 1-3: plain handler and cleared trap ---"
run_case '
trap '\''echo ran >> "$MARK"'\'' EXIT
ait_archive_rearm_exit_trap
echo "TRAP:$(trap -p EXIT)"
exit 7'
assert_eq "1: the status survives the chain" "7" "$RC"
assert_eq "1: the bundled extraction was swept" "0" "$LEFT"
assert_eq "1: the script's handler ran once" "ran" "$(cat "$MARK")"
assert_contains "1: the re-armed trap is the chain" \
    "TRAP:trap -- '$CH' EXIT" "$OUT"

run_case '
trap '\''echo ran >> "$MARK"'\'' EXIT
exit 7'
assert_eq "2 (control): without the re-arm the extraction leaks" "1" "$LEFT"
assert_eq "2 (control): the handler still ran" "ran" "$(cat "$MARK")"

run_case '
trap '\''echo ran >> "$MARK"'\'' EXIT
trap - EXIT
ait_archive_rearm_exit_trap
echo "TRAP:$(trap -p EXIT)"
exit 3'
assert_eq "3: status kept after a cleared trap" "3" "$RC"
assert_eq "3: swept after a cleared trap" "0" "$LEFT"
assert_eq "3: the cleared handler did not run" "" "$(cat "$MARK")"
assert_contains "3: a cleared trap re-arms the bare cleanup" \
    "TRAP:trap -- '_ait_archive_cleanup' EXIT" "$OUT"

# --- 4-6: the ledger lock's spellings, with a real lock dir --------------------
echo "--- 4-6: ledger lock first-command contract ---"
ledger_case() {  # <key> <trap text> <rearm:yes|no>
    local rearm=""
    [[ "$3" == yes ]] && rearm="ait_archive_rearm_exit_trap"
    run_case "
c() { :; }
ait_ledger_lock_acquire t2032 '$1' 'test lock' 'test lock'
echo \"LOCK:\$_AIT_LEDGER_LOCK_DIR\"
trap '$2' EXIT
$rearm
exit 42"
    LOCKDIR="$(sed -n 's/^LOCK://p' <<<"$OUT" | head -n1)"
}

ledger_case k4 'ait_ledger_lock_exit_trap' yes
assert_contains "4: the lock was really held" "LOCK:$AITASKS_LOCK_DIR/" "$OUT"
assert_eq "4: bare spelling keeps exit 42 through the chain" "42" "$RC"
assert_not_contains "4: no first-command warning for the bare spelling" "$WARN" "$OUT"
assert_dir_not_exists "4: the lock was released" "$LOCKDIR"
assert_eq "4: swept" "0" "$LEFT"

ledger_case k5 'c; ait_ledger_lock_exit_trap' yes
assert_eq "5: the misuse spelling still reports failure" "1" "$RC"
assert_contains "5: the first-command detector still fires" "$WARN" "$OUT"
assert_dir_not_exists "5: the lock was released" "$LOCKDIR"
assert_eq "5: swept" "0" "$LEFT"

ledger_case k5c 'c; ait_ledger_lock_exit_trap' no
assert_eq "5 (control): same verdict without the chain" "1" "$RC"
assert_contains "5 (control): same warning without the chain" "$WARN" "$OUT"
assert_eq "5 (control): and the extraction leaks" "1" "$LEFT"

ledger_case k6 'rc=$?; c; ait_ledger_lock_exit_trap "$rc"' yes
assert_eq "6: the explicit-status spelling keeps exit 42" "42" "$RC"
assert_not_contains "6: no warning for the explicit-status spelling" "$WARN" "$OUT"
assert_dir_not_exists "6: the lock was released" "$LOCKDIR"
assert_eq "6: swept" "0" "$LEFT"

# --- 7: idempotence -------------------------------------------------------------
echo "--- 7: idempotence ---"
run_case '
trap '\''echo ran >> "$MARK"'\'' EXIT
ait_archive_rearm_exit_trap
ait_archive_rearm_exit_trap
echo "TRAP:$(trap -p EXIT)"'
assert_eq "7: a second re-arm does not run the handler twice" "ran" "$(cat "$MARK")"
assert_contains "7: still one chain" "TRAP:trap -- '$CH' EXIT" "$OUT"
assert_eq "7: swept" "0" "$LEFT"

# --- 8: a ( ) child that re-arms its own trap -----------------------------------
echo "--- 8: subshell re-arm and directory ownership ---"
CASE8A='
_extract_from_archive "$A" t91_j.md; pf="$_AIT_EXTRACT_RESULT"
[[ -s "$pf" ]] || exit 98
( trap '\''echo sub >> "$MARK"'\'' EXIT; ait_archive_rearm_exit_trap )
[[ -f "$pf" ]] && echo PARENT_KEPT || echo PARENT_DELETED'
run_case "$CASE8A"
assert_contains "8a: the child's re-armed trap ran" "sub" "$(cat "$MARK")"
assert_contains "8a: a direct parent extraction survives the child's exit" "PARENT_KEPT" "$OUT"
assert_eq "8a: and is removed when the parent exits" "0" "$LEFT"

run_case '
( trap : EXIT; ait_archive_rearm_exit_trap )
[[ -f "$f" ]] && echo PARENT_KEPT || echo PARENT_DELETED'
assert_contains "8b: a \$( ) parent extraction survives the child's exit" "PARENT_KEPT" "$OUT"
assert_eq "8b: and is swept when the parent exits" "0" "$LEFT"

run_case '
( _extract_from_archive "$A" t91_j.md; echo "$_AIT_EXTRACT_RESULT" > "$MARK"
  trap : EXIT; ait_archive_rearm_exit_trap )
cf="$(cat "$MARK")"
[[ -n "$cf" ]] || exit 97
[[ -e "$(dirname "$cf")" ]] && echo CHILD_KEPT || echo CHILD_GONE'
assert_contains "8c: the child's own direct extraction is removed at child exit" "CHILD_GONE" "$OUT"
assert_eq "8c: nothing left after the parent" "0" "$LEFT"

run_case "echo \"BASHPID=[\${BASHPID:-}]\"
$CASE8A" 'unset BASHPID'
assert_contains "8d: BASHPID really is unset (the bash 3.2 path)" "BASHPID=[]" "$OUT"
assert_contains "8d: bash 3.2 path keeps the parent's direct extraction" "PARENT_KEPT" "$OUT"
assert_eq "8d: and the parent still cleans it up" "0" "$LEFT"

# --- 9-10: lib/registry_lock.sh ------------------------------------------------
echo "--- 9-10: registry lock ---"
run_case "
registry_lock_acquire '$AITASKS_LOCK_DIR/reg9' 2 || exit 98
echo \"TRAP:\$(trap -p EXIT)\"
exit 5"
assert_contains "9: acquire re-arms through the chain" \
    "TRAP:trap -- '$CH' EXIT" "$OUT"
assert_eq "9: dying while held keeps the status" "5" "$RC"
assert_dir_not_exists "9: dying while held still releases the lock" "$AITASKS_LOCK_DIR/reg9"
assert_eq "9: dying while held still sweeps" "0" "$LEFT"

run_case "
registry_lock_acquire '$AITASKS_LOCK_DIR/reg9b' 2 || exit 98
registry_lock_release '$AITASKS_LOCK_DIR/reg9b'
echo \"TRAP:\$(trap -p EXIT)\""
assert_eq "9b: acquire + release exits 0" "0" "$RC"
assert_contains "9b: release re-arms the bare cleanup" \
    "TRAP:trap -- '_ait_archive_cleanup' EXIT" "$OUT"
assert_dir_not_exists "9b: the lock was released" "$AITASKS_LOCK_DIR/reg9b"
assert_eq "9b: swept" "0" "$LEFT"

run_case "
set -e
registry_lock_acquire '$AITASKS_LOCK_DIR/reg10' 2
registry_lock_release '$AITASKS_LOCK_DIR/reg10'
echo DONE" "" noarchive
assert_eq "10: registry_lock without archive_utils runs clean under set -e" "0" "$RC"
assert_contains "10: and reaches the end" "DONE" "$OUT"

# --- M: the caller's EXIT trap across registry_lock (t2322) ---------------------
# One row per pre-acquire EXIT-trap shape, each run two ways:
#   a  acquire -> release -> exit 3     (the release must RESTORE the shape)
#   b  acquire -> exit 3 while held     (the chain must release, then run it)
# Every handler appends one line to $MARK (H = caller, T = a txn prepend), so
# "ran exactly once" is a count. The ledger row holds a real ledger lock under
# the no-arg spelling, whose first-command check turns a misplaced trap into a
# generic exit 1 — so exit 3 there proves the chain kept its position.
echo "--- M: caller EXIT-trap shapes x registry_lock ---"
matrix_case() {  # <row> <flow:a|b> <libs> <setup>
    local lock="\$AITASKS_LOCK_DIR/m_$1$2" tail="exit 3"
    [[ "$2" == a ]] && tail="registry_lock_release \"$lock\"
echo \"TRAP:\$(trap -p EXIT)\"
exit 3"
    run_case "
PROJECT_DIR_T='$PROJECT_DIR'
h() { echo H >> \"\$MARK\"; }
t() { echo T >> \"\$MARK\"; }
$4
registry_lock_acquire \"$lock\" 2 || exit 98
$tail" "" "$3"
    LOCKDIR="$(sed -n 's/^LOCK://p' <<<"$OUT" | head -n1)"
}
m_count() { grep -c "^$1\$" "$MARK" || true; }

M_SETUP_none=''
M_SETUP_plain="trap 'h' EXIT"
M_SETUP_chain="trap 'h' EXIT
ait_archive_rearm_exit_trap"
M_SETUP_txn=". \"\$SCRIPT_DIR/lib/txn_snapshot.sh\"
trap 'h' EXIT
ait_archive_rearm_exit_trap
txn_chain_exit_trap 't'"
M_SETUP_tg="trap 'h' EXIT
ait_archive_rearm_exit_trap
. \"\$PROJECT_DIR_T/tests/lib/tmpdir_guard.sh\"
_tg_prepend_exit_trap 't'"
M_SETUP_ledger="ait_ledger_lock_acquire t2322 \"mx\$\$\" 'test lock' 'test lock'
echo \"LOCK:\$_AIT_LEDGER_LOCK_DIR\"
trap 'ait_ledger_lock_exit_trap' EXIT
ait_archive_rearm_exit_trap"

# row | libs | expected H | expected T | trap text after a release (flow a)
for spec in \
    "none||0|0|_ait_archive_cleanup" \
    "plain||1|0|$CH" \
    "chain||1|0|$CH" \
    "txn||1|1|$CH" \
    "tg||1|1|$CH" \
    "ledger||0|0|$CH" \
    "noarch|noarchive|1|0|h"; do
    IFS='|' read -r row libs want_h want_t want_trap <<<"$spec"
    setup_var="M_SETUP_$row"
    [[ "$row" == noarch ]] && setup_var=M_SETUP_plain
    for flow in a b; do
        matrix_case "$row" "$flow" "$libs" "${!setup_var}"
        tag="M[$row/$flow]"
        assert_eq "$tag: exit 3 survives (no generic 1, no 98)" "3" "$RC"
        assert_eq "$tag: caller handler ran $want_h time(s)" "$want_h" "$(m_count H)"
        assert_eq "$tag: txn prepend ran $want_t time(s)" "$want_t" "$(m_count T)"
        assert_not_contains "$tag: no first-command warning" "$WARN" "$OUT"
        assert_dir_not_exists "$tag: the registry lock was released" "$AITASKS_LOCK_DIR/m_$row$flow"
        if [[ "$row" == ledger ]]; then
            assert_contains "$tag: the ledger lock was really held" "LOCK:$AITASKS_LOCK_DIR/" "$OUT"
            assert_dir_not_exists "$tag: the ledger lock was released" "$LOCKDIR"
        fi
        if [[ "$libs" != noarchive ]]; then
            assert_eq "$tag: swept" "0" "$LEFT"
        fi
        if [[ "$flow" == a ]]; then
            assert_contains "$tag: release restores the pre-acquire shape" \
                "TRAP:trap -- '$want_trap' EXIT" "$OUT"
        fi
    done
done

# M-lit: the archive layer is peeled by whole COMMAND, not substring. A caller
# trap whose quoted data merely names the sweep's functions must come back
# verbatim and still reach its paths. (No sweep re-arm before the acquire:
# archive_utils.sh's own idempotence check is a substring match and would
# treat this text as already wrapped -- a known defect owned by t2362, which
# is also why LEFT is not asserted here. t2332 kept the substring rule because
# every whole-command spelling it misses recurses; see archive_utils.sh.)
for flow in a b; do
    D="$FIX/mlit$flow"
    mkdir -p "$D/_ait_archive_cleanup" "$D/_ait_archive_exit_chain"
    tail='exit 0'
    [[ "$flow" == a ]] && tail="registry_lock_release \"\$AITASKS_LOCK_DIR/mlit$flow\"
echo \"TRAP:\$(trap -p EXIT)\"
exit 0"
    run_case "
D='$D'
trap 'rmdir \"\$D/_ait_archive_cleanup\" \"\$D/_ait_archive_exit_chain\" && echo H >> \"\$MARK\"' EXIT
registry_lock_acquire \"\$AITASKS_LOCK_DIR/mlit$flow\" 2 || exit 98
$tail"
    assert_eq "M-lit[$flow]: exits 0" "0" "$RC"
    if [[ "$flow" == a ]]; then
        assert_contains "M-lit[$flow]: release restores the caller's text verbatim" \
            "TRAP:trap -- 'rmdir \"\$D/_ait_archive_cleanup\" \"\$D/_ait_archive_exit_chain\" && echo H >> \"\$MARK\"' EXIT" "$OUT"
    fi
    assert_eq "M-lit[$flow]: the caller's handler ran once" "1" "$(m_count H)"
    assert_dir_not_exists "M-lit[$flow]: it removed the first path it names" "$D/_ait_archive_cleanup"
    assert_dir_not_exists "M-lit[$flow]: it removed the second path it names" "$D/_ait_archive_exit_chain"
    assert_dir_not_exists "M-lit[$flow]: the registry lock was released" "$AITASKS_LOCK_DIR/mlit$flow"
done

# M-bs: backslashes before the "; " that separates the sweep's chain command.
# Differential: each variant runs with NO lock, release-then-exit (a) and
# die-while-held (b), and the lock must not change what runs. Even run (two
# backslashes): a literal backslash, then the chain command runs h. Odd run
# (one): the chain name is only printf's argument, so h never runs, with or
# without the lock.
for variant in even odd; do
    if [[ "$variant" == even ]]; then
        BS_TRAP='printf "%s\n" \\; _ait_archive_exit_chain'; want_h=1
    else
        BS_TRAP='printf "%s\n" \; _ait_archive_exit_chain'; want_h=0
    fi
    for flow in none a b; do
        BS_LOCK="\$AITASKS_LOCK_DIR/mbs$variant$flow"
        case "$flow" in
            none) lock_lines='' ;;
            a)    lock_lines="registry_lock_acquire \"$BS_LOCK\" 2 || exit 98
registry_lock_release \"$BS_LOCK\"" ;;
            b)    lock_lines="registry_lock_acquire \"$BS_LOCK\" 2 || exit 98" ;;
        esac
        run_case "
h() { echo H >> \"\$MARK\"; }
trap 'h' EXIT
ait_archive_rearm_exit_trap
trap -- '${BS_TRAP}' EXIT
$lock_lines
exit 0"
        tag="M-bs[$variant/$flow]"
        assert_eq "$tag: exits 0" "0" "$RC"
        assert_eq "$tag: h ran $want_h time(s), as without the lock" "$want_h" "$(m_count H)"
        if [[ "$variant" == even ]]; then
            assert_eq "$tag: the literal backslash was printed" '\' "$(head -n1 <<<"$OUT")"
        else
            assert_contains "$tag: the chain name was only an argument" "_ait_archive_exit_chain" "$OUT"
        fi
        assert_dir_not_exists "$tag: no lock left behind" "$AITASKS_LOCK_DIR/mbs$variant$flow"
    done
done

# --- P: positional parameters (t2332) -------------------------------------------
# The caller's handler is eval'd inside _ait_archive_exit_chain. It must still
# see the script's positional parameters, under `set -u` (run_case's child runs
# with -u): the chain is installed as `_ait_archive_exit_chain "$@"`. The
# handler also records the `trap -p` it sees, which must be its own text --
# the chain replaces its WHOLE installed command, leaving no stray "$@".
#   direct  the sweep wraps the caller (re-arm), exit
#   lock-a / lock-b    raw caller trap, then acquire; release-then-exit / held
#   wlock-a / wlock-b  the same with the sweep wrapping the caller BEFORE the
#                      acquire, so registry_lock's peel of the chain command runs
#   txn     sweep re-arm + a real txn_chain_exit_trap prepend
echo "--- P: positional parameters reach the caller's handler ---"
P_TRAP='echo "ARGS:$#:$1:$2" >> "$MARK"; trap -p EXIT >> "$MARK"'
P_WANT="trap -- '$P_TRAP' EXIT"
p_case() {  # <variant>
    local v="$1" lock="\$AITASKS_LOCK_DIR/p_$1" setup="" acq=""
    local rearm="ait_archive_rearm_exit_trap"
    local lock_a="registry_lock_acquire \"$lock\" 2 || exit 98
registry_lock_release \"$lock\""
    local lock_b="registry_lock_acquire \"$lock\" 2 || exit 98"
    case "$v" in
        direct)  setup="$rearm" ;;
        lock-a)  acq="$lock_a" ;;
        lock-b)  acq="$lock_b" ;;
        wlock-a) setup="$rearm"; acq="$lock_a" ;;
        wlock-b) setup="$rearm"; acq="$lock_b" ;;
        txn)     setup="$rearm
. \"\$SCRIPT_DIR/lib/txn_snapshot.sh\"
txn_chain_exit_trap t" ;;
    esac
    run_case "
t() { echo T >> \"\$MARK\"; }
set -- alpha 'b c'
trap -- $(printf '%q' "$P_TRAP") EXIT
$setup
$acq
exit 4"
}
for v in direct lock-a lock-b wlock-a wlock-b txn; do
    p_case "$v"
    tag="P[$v]"
    assert_eq "$tag: exit 4 survives" "4" "$RC"
    assert_not_contains "$tag: no unbound positional parameter" "unbound variable" "$OUT"
    assert_eq "$tag: the handler ran once" "1" "$(grep -c '^ARGS:' "$MARK" || true)"
    assert_eq "$tag: the handler saw the script's arguments" \
        "ARGS:2:alpha:b c" "$(grep '^ARGS:' "$MARK" | head -n1)"
    seen="$(grep '^trap -- ' "$MARK" | head -n1)"
    if [[ "$v" == txn ]]; then
        assert_eq "$tag: the txn prepend ran once" "1" "$(m_count T)"
        assert_contains "$tag: trap -p keeps the prepend head" "trap -- '__txn_chain_rc=" "$seen"
        assert_contains "$tag: trap -p ends in the caller's own text" "; $P_TRAP' EXIT" "$seen"
    else
        assert_eq "$tag: trap -p shows the caller's own text" "$P_WANT" "$seen"
    fi
    assert_not_contains "$tag: no stray \"\$@\" in trap -p" '"$@"' "$seen"
    assert_eq "$tag: swept" "0" "$LEFT"
    assert_dir_not_exists "$tag: no lock left behind" "$AITASKS_LOCK_DIR/p_$v"
done

# --- R-term: re-arm idempotence for re-installed chain spellings (t2332) -------
# The chain re-installed (from the trap text actually armed, so the fixture is
# the same against any version of the lib) with a trailing terminator, behind a
# newline-separated command, or behind a prefix and a terminator. A second
# re-arm must stay a no-op: the stored caller is untouched, nothing recurses,
# and the caller's handler runs exactly once.
echo "--- R-term: re-arm idempotence for re-installed chain spellings ---"
R_SEMI='trap -- "$now;" EXIT'
R_NL=$'trap -- "t\n$now" EXIT'
R_PFX='trap -- "t; $now;" EXIT'
for spec in semi:0:R_SEMI nl:1:R_NL pfx:1:R_PFX; do
    IFS=: read -r v want_t var <<<"$spec"
    run_case "
h() { echo H >> \"\$MARK\"; }
t() { echo T >> \"\$MARK\"; }
trap 'h' EXIT
ait_archive_rearm_exit_trap
cur=\"\$(trap -p EXIT)\"; cur=\"\${cur#trap -- }\"; cur=\"\${cur% EXIT}\"
eval \"now=\$cur\"
${!var}
ait_archive_rearm_exit_trap
echo \"STORED:\$_AIT_ARCHIVE_CALLER_EXIT_TRAP\"
exit 0"
    tag="R-term[$v]"
    assert_eq "$tag: exits 0 (no recursion crash)" "0" "$RC"
    assert_not_contains "$tag: no runaway nesting" "maximum function nesting" "$OUT"
    assert_eq "$tag: the stored caller is untouched" "h" "$(sed -n 's/^STORED://p' <<<"$OUT")"
    assert_eq "$tag: the caller's handler ran once" "1" "$(m_count H)"
    assert_eq "$tag: the separated command ran $want_t time(s)" "$want_t" "$(m_count T)"
    assert_eq "$tag: swept" "0" "$LEFT"
done

# --- R: real entry points ------------------------------------------------------
# t5 exists ONLY inside a bundle, so resolving it extracts to a temp dir; t7 is
# a loose archived file (a real repo path). Writes to a bundled task are refused
# before the lock (t2032): the extraction is swept at exit, so any write there
# would be reported and then vanish. The refusal paths still resolved through
# the archive tier, so they also prove the process's sweep survived its traps.
echo "--- R: real entry points ---"
PROJ="$FIX/proj"
mkdir -p "$PROJ/aitasks/metadata" "$PROJ/aitasks/archived/_b0" "$PROJ/aiplans/archived" "$FIX/st5"
cat > "$PROJ/aitasks/metadata/gates.yaml" <<'EOF'
gates:
  tests_pass:
    type: machine
    description: "x"
EOF
printf -- '---\nstatus: Done\ngates: [tests_pass]\n---\nBundled body.\n' > "$FIX/st5/t5_bundled.md"
tar -cf - -C "$FIX/st5" . | zstd -q -o "$PROJ/aitasks/archived/_b0/old0.tar.zst"
printf -- '---\nstatus: Done\ngates: [tests_pass]\n---\nLoose body.\n' > "$PROJ/aitasks/archived/t7_loose.md"
printf -- '---\nstatus: Implementing\n---\nActive.\n' > "$PROJ/aitasks/t300_active.md"
( cd "$PROJ" && git init -q && git add -A \
    && git -c user.email=t@t -c user.name=t commit -qm init )
BUNDLE_SUM="$(cksum < "$PROJ/aitasks/archived/_b0/old0.tar.zst")"

run_real() {  # <script> <args...> -> RC, OUT, LEFT
    local script="$1"; shift
    PROBE="$(mktemp -d "$FIX/probe.XXXXXX")"
    RC=0
    OUT="$(cd "$PROJ" && TMPDIR="$PROBE" TASK_DIR=aitasks \
        GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t \
        "$SHELL_UNDER_TEST" "$PROJECT_DIR/.aitask-scripts/$script" "$@" 2>&1)" || RC=$?
    LEFT="$(ls -A "$PROBE" 2>/dev/null | grep -c '^ait-archive\.' || true)"
}

# R1: gate append on the bundled task is refused, naming the bundle.
run_real aitask_gate.sh append 5 tests_pass pass
assert_exit_nonzero_rc "R1: gate append on a bundled task is refused" "$RC"
assert_contains "R1: the refusal names the bundle" "packed into an archive bundle" "$OUT"
assert_not_contains "R1: no block is reported written" "gate:tests_pass" "$OUT"
assert_eq "R1: the bundle is untouched" "$BUNDLE_SUM" "$(cksum < "$PROJ/aitasks/archived/_b0/old0.tar.zst")"
assert_eq "R1: the extraction made by the resolve was swept" "0" "$LEFT"

# R1b (control): a loose archived task stays writable, and the block is still
# in the file after the process exited.
run_real aitask_gate.sh append 7 tests_pass pass
assert_eq "R1b: gate append on a loose archived task succeeds" "0" "$RC"
assert_contains "R1b: the block persisted in the loose file" "gate:tests_pass" \
    "$(cat "$PROJ/aitasks/archived/t7_loose.md")"

# R2: note on the bundled task -- refused with the id-less error, nothing
# written. note.sh arms `trap note_cleanup EXIT` at top level, which used to drop
# the sweep for every run (pre-fix: 1 leaked dir here).
run_real aitask_note.sh 5 --from 300 --text bundled-probe
assert_eq "R2: note to a bundled task exits 1" "1" "$RC"
assert_contains "R2: refused with NOTE_ERROR:target-bundled" "NOTE_ERROR:target-bundled" "$OUT"
assert_not_contains "R2: no id-bearing outcome is reported" "NOTE_APPENDED" "$OUT"
assert_eq "R2: the bundle is untouched" "$BUNDLE_SUM" "$(cksum < "$PROJ/aitasks/archived/_b0/old0.tar.zst")"
assert_eq "R2: note's top-level trap keeps the sweep" "0" "$LEFT"

run_real aitask_note.sh read 5 --by t5 --ids x --mode explicit
assert_contains "R2b: a receipt on a bundled task is refused too" "READ_ERROR:target-bundled" "$OUT"
assert_eq "R2b: swept" "0" "$LEFT"

# R2c (control): a note to a loose archived task lands, and the file the
# outcome names still holds it after the process exited.
run_real aitask_note.sh 7 --from 300 --text loose-probe
assert_contains "R2c: note to a loose archived task is appended" "NOTE_APPENDED" "$OUT"
R2C_PATH="$(sed -n 's/^NOTE_APPENDED[A-Z_]*:[^|]*|\([^|]*\).*/\1/p' <<<"$OUT" | head -n1)"
assert_eq "R2c: the reported path is the loose file" "aitasks/archived/t7_loose.md" "$R2C_PATH"
assert_contains "R2c: the reported file still holds the note after exit" "loose-probe" \
    "$(cat "$PROJ/$R2C_PATH" 2>/dev/null)"

echo ""
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]] || exit 1
echo "ALL TESTS PASSED"
