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
#   O     handler identity, not trap text (t2362): the ledger guard's command
#         position (quoted copy, respaced call leading / not leading), save +
#         restore, comment / quoted-data callers, the R-term shapes x
#         registry_lock, re-source after a txn prepend, hold-time clear /
#         replace, registry_lock's display behind a prefix, a self-naming id,
#         line continuations, and byte-exact ownership under nocasematch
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
# The sweep chain's installed trap text for handler id <k> (t2332 forwards
# "$@"; t2362 gives every installed handler its own id).
ch() { printf '_ait_archive_exit_chain --ait-id=%s "$@"' "$1"; }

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
    "TRAP:trap -- '$(ch 0)' EXIT" "$OUT"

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
assert_contains "7: still one chain" "TRAP:trap -- '$(ch 0)' EXIT" "$OUT"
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
    "TRAP:trap -- '$(ch 0)' EXIT" "$OUT"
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
    "plain||1|0|$(ch 0)" \
    "chain||1|0|$(ch 0)" \
    "txn||1|1|$(ch 1)" \
    "tg||1|1|$(ch 1)" \
    "ledger||0|0|$(ch 0)" \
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

# M-lit: a caller trap whose quoted data merely NAMES the sweep's functions is
# a caller like any other (t2362). Ownership is byte-exact, so the acquire's
# re-arm gives it its own handler id: it is stored verbatim, it still reaches
# the paths it names, and the sweep still runs (LEFT 0). After a release the
# trap is the archive chain for that id.
for flow in a b; do
    D="$FIX/mlit$flow"
    mkdir -p "$D/_ait_archive_cleanup" "$D/_ait_archive_exit_chain"
    tail='exit 0'
    [[ "$flow" == a ]] && tail="registry_lock_release \"\$AITASKS_LOCK_DIR/mlit$flow\"
echo \"TRAP:\$(trap -p EXIT)\"
echo \"STORED:\$_AIT_ARCHIVE_CALLER_EXIT_TRAP\"
exit 0"
    run_case "
D='$D'
trap 'rmdir \"\$D/_ait_archive_cleanup\" \"\$D/_ait_archive_exit_chain\" && echo H >> \"\$MARK\"' EXIT
registry_lock_acquire \"\$AITASKS_LOCK_DIR/mlit$flow\" 2 || exit 98
$tail"
    assert_eq "M-lit[$flow]: exits 0" "0" "$RC"
    if [[ "$flow" == a ]]; then
        assert_contains "M-lit[$flow]: release restores the archive chain" \
            "TRAP:trap -- '$(ch 0)' EXIT" "$OUT"
        assert_contains "M-lit[$flow]: the stored caller is the caller's text, verbatim" \
            "STORED:rmdir \"\$D/_ait_archive_cleanup\" \"\$D/_ait_archive_exit_chain\" && echo H >> \"\$MARK\"" "$OUT"
    fi
    assert_eq "M-lit[$flow]: swept" "0" "$LEFT"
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

# --- O: handler identity, not trap text (t2362) --------------------------------
# Every installed handler has its own id (`_ait_archive_exit_chain --ait-id=<k>
# "$@"`), and a re-arm owns a trap only when its text is byte-exactly one of
# those install texts. Each fixture builds its shape from the trap text that is
# ACTUALLY installed (rb: read back with `trap -p EXIT`, or saved whole), so the
# same fixture runs against any version of the lib, and every expectation is a
# result, not a comparison with another implementation.
echo "--- O: handler identity and display position ---"
O_DEFS='
h() { echo H >> "$MARK"; }
t() { echo T >> "$MARK"; }
x() { echo X >> "$MARK"; }
rb() { cur="$(trap -p EXIT)"; cur="${cur#trap -- }"; cur="${cur% EXIT}"; eval "now=$cur"; }
SFX='\'' "$@"'\''
mkbs() { bs="${now%%[[:blank:]]*} \\
${now#*[[:blank:]]}"; }
'
o_common() {  # <tag> [lock dir name] -- the assertions every O run shares
    local tag="$1"
    assert_not_contains "$tag: no runaway nesting" "maximum function nesting" "$OUT"
    assert_eq "$tag: swept" "0" "$LEFT"
    if [[ -n "${2:-}" ]]; then
        assert_dir_not_exists "$tag: no lock left behind" "$AITASKS_LOCK_DIR/$2"
    fi
}

# O-status: the ledger's first-command guard reads the trap text the chain
# shows it. `quoted`: the call leads and a quoted copy of it follows -- the
# guard must see itself first (42). `nonlead`: a no-op leads and the call is
# respaced (`sp`), so it cannot be located as text -- the guard must still see
# itself behind the no-op and report the lost status (1, with its warning),
# never a silent success. `lead`: the respaced call leads -- first again (42).
# `cont` / `nonlead_cont`: the same two positions with a backslash-newline line
# continuation after the wrapper name (`bs`), which bash folds into the same
# command: leading is still first (42), behind a no-op it is still not (1).
for v in quoted nonlead lead cont nonlead_cont; do
    run_case "V='$v'
$O_DEFS
ait_ledger_lock_acquire t2362 \"os_\$V\" 'test lock' 'test lock'
echo \"LOCK:\$_AIT_LEDGER_LOCK_DIR\"
trap 'ait_ledger_lock_exit_trap' EXIT
ait_archive_rearm_exit_trap
rb
sp=\"\${now%\"\$SFX\"} \$SFX\"
case \"\$V\" in
    quoted)  trap -- \"\$now; : '\$now'\" EXIT ;;
    nonlead) trap -- \":; \$sp\" EXIT ;;
    lead)    trap -- \"\$sp\" EXIT ;;
    cont)    mkbs; trap -- \"\$bs\" EXIT ;;
    nonlead_cont) mkbs; trap -- \":; \$bs\" EXIT ;;
esac
ait_archive_rearm_exit_trap
exit 42"
    tag="O-status[$v]"
    LOCKDIR="$(sed -n 's/^LOCK://p' <<<"$OUT" | head -n1)"
    assert_contains "$tag: the ledger lock was really held" "LOCK:$AITASKS_LOCK_DIR/" "$OUT"
    if [[ "$v" == nonlead* ]]; then
        assert_eq "$tag: a no-op ahead of the guard loses the status: generic 1" "1" "$RC"
        assert_contains "$tag: the first-command guard fires" "$WARN" "$OUT"
    else
        assert_eq "$tag: the guard leads, so exit 42 survives" "42" "$RC"
        assert_not_contains "$tag: no first-command warning" "$WARN" "$OUT"
    fi
    assert_dir_not_exists "$tag: the ledger lock was released" "$LOCKDIR"
    o_common "$tag"
done

# O-saverestore: wrap h, save the trap, prepend t, re-arm, restore the saved
# text, re-arm. The restored text names h's handler, so only h runs.
for v in txn hand; do
    run_case "V='$v'
$O_DEFS
. \"\$SCRIPT_DIR/lib/txn_snapshot.sh\"
trap 'h' EXIT
ait_archive_rearm_exit_trap
saved=\"\$(trap -p EXIT)\"
if [[ \"\$V\" == txn ]]; then txn_chain_exit_trap t; else rb; trap -- \"t; \$now\" EXIT; fi
ait_archive_rearm_exit_trap
eval \"\$saved\"
ait_archive_rearm_exit_trap
exit 0"
    tag="O-saverestore[$v]"
    assert_eq "$tag: exits 0" "0" "$RC"
    assert_eq "$tag: the restored handler ran once" "1" "$(m_count H)"
    assert_eq "$tag: the dropped prepend did not run" "0" "$(m_count T)"
    o_common "$tag"
done

# O-comment / O-lit: a caller trap that only NAMES the sweep's functions (a
# comment, quoted data) is a caller: it is wrapped, stored verbatim, and swept.
run_case "$O_DEFS
rb
trap -- \"h # docs; \$now\" EXIT
ait_archive_rearm_exit_trap
echo \"STORED:\$_AIT_ARCHIVE_CALLER_EXIT_TRAP\"
echo \"TRAP:\$(trap -p EXIT)\"
exit 0"
assert_eq "O-comment: exits 0" "0" "$RC"
assert_eq "O-comment: the caller's handler ran once" "1" "$(m_count H)"
assert_contains "O-comment: stored verbatim" "STORED:h # docs; _ait_archive_cleanup" "$OUT"
assert_contains "O-comment: the trap is the chain" "TRAP:trap -- '$(ch 0)' EXIT" "$OUT"
o_common "O-comment"

D="$FIX/olit"
mkdir -p "$D/_ait_archive_cleanup" "$D/_ait_archive_exit_chain"
run_case "D='$D'
trap 'rmdir \"\$D/_ait_archive_cleanup\" \"\$D/_ait_archive_exit_chain\" && echo H >> \"\$MARK\"' EXIT
ait_archive_rearm_exit_trap
echo \"STORED:\$_AIT_ARCHIVE_CALLER_EXIT_TRAP\"
echo \"TRAP:\$(trap -p EXIT)\"
exit 0"
assert_eq "O-lit: exits 0" "0" "$RC"
assert_eq "O-lit: the caller's handler ran once" "1" "$(m_count H)"
assert_contains "O-lit: stored verbatim" \
    "STORED:rmdir \"\$D/_ait_archive_cleanup\" \"\$D/_ait_archive_exit_chain\" && echo H >> \"\$MARK\"" "$OUT"
assert_contains "O-lit: the trap is the chain" "TRAP:trap -- '$(ch 0)' EXIT" "$OUT"
assert_dir_not_exists "O-lit: it removed the first path it names" "$D/_ait_archive_cleanup"
assert_dir_not_exists "O-lit: it removed the second path it names" "$D/_ait_archive_exit_chain"
o_common "O-lit"

# O-shape: the chain re-installed with a terminator / behind a newline / behind
# a prefix and a terminator, re-armed or not, then a registry lock taken and
# released (a) or held at exit (b). h must run exactly once in every flow.
for shape in semi:0 nl:1 pfx:1; do
    IFS=: read -r s want_t <<<"$shape"
    for rearm in yes no; do
        for flow in a b; do
            lk="os_$s$rearm$flow"
            run_case "S='$s' REARM='$rearm' FLOW='$flow' L=\"\$AITASKS_LOCK_DIR/$lk\"
$O_DEFS
trap 'h' EXIT
ait_archive_rearm_exit_trap
rb
case \"\$S\" in
    semi) trap -- \"\$now;\" EXIT ;;
    nl)   trap -- \"t\"\$'\\n'\"\$now\" EXIT ;;
    pfx)  trap -- \"t; \$now;\" EXIT ;;
esac
if [[ \"\$REARM\" == yes ]]; then ait_archive_rearm_exit_trap; fi
registry_lock_acquire \"\$L\" 2 || exit 98
if [[ \"\$FLOW\" == a ]]; then registry_lock_release \"\$L\"; fi
exit 0"
            tag="O-shape[$s/rearm=$rearm/$flow]"
            assert_eq "$tag: exits 0" "0" "$RC"
            assert_eq "$tag: the caller's handler ran once" "1" "$(m_count H)"
            assert_eq "$tag: the separated command ran $want_t time(s)" "$want_t" "$(m_count T)"
            o_common "$tag" "$lk"
        done
    done
done

# O-resrc: a txn prepend, then a guard-reset re-source (which re-wraps), then a
# registry lock released (a) or held at exit (b).
for flow in a b; do
    run_case "FLOW='$flow' L=\"\$AITASKS_LOCK_DIR/ors$flow\"
$O_DEFS
. \"\$SCRIPT_DIR/lib/txn_snapshot.sh\"
trap 'h' EXIT
ait_archive_rearm_exit_trap
txn_chain_exit_trap t
unset _AIT_ARCHIVE_UTILS_LOADED
. \"\$SCRIPT_DIR/lib/archive_utils.sh\"
registry_lock_acquire \"\$L\" 2 || exit 98
if [[ \"\$FLOW\" == a ]]; then registry_lock_release \"\$L\"; fi
exit 0"
    tag="O-resrc[$flow]"
    assert_eq "$tag: exits 0" "0" "$RC"
    assert_eq "$tag: the caller's handler ran once" "1" "$(m_count H)"
    assert_eq "$tag: the txn prepend ran once" "1" "$(m_count T)"
    o_common "$tag" "ors$flow"
done

# O-hold: the trap is cleared, or replaced, during the hold. The release gives
# back the pre-acquire trap, and h runs once.
for v in clear replace; do
    run_case "V='$v' L=\"\$AITASKS_LOCK_DIR/oh$v\"
$O_DEFS
trap 'h' EXIT
ait_archive_rearm_exit_trap
registry_lock_acquire \"\$L\" 2 || exit 98
if [[ \"\$V\" == clear ]]; then trap - EXIT; else trap 'x' EXIT; fi
ait_archive_rearm_exit_trap
registry_lock_release \"\$L\"
echo \"TRAP:\$(trap -p EXIT)\"
exit 0"
    tag="O-hold[$v]"
    assert_eq "$tag: exits 0" "0" "$RC"
    assert_eq "$tag: the pre-acquire handler ran once" "1" "$(m_count H)"
    assert_eq "$tag: the hold-time handler ended with the hold" "0" "$(m_count X)"
    assert_contains "$tag: release restores the archive chain" "TRAP:trap -- '$(ch 0)' EXIT" "$OUT"
    o_common "$tag" "oh$v"
done

# O-rldisp: registry_lock's chain shows the caller the trap text with ITS
# command replaced -- here behind a prefix and with a terminator, while held.
# The prefix must survive into what the caller reads.
R_WANT='trap -- '\''t; echo H >> "$MARK"; trap -p EXIT >> "$MARK";'\'' EXIT'
for v in noarch arch; do
    libs=""; rearm=""
    if [[ "$v" == noarch ]]; then libs=noarchive; else rearm=ait_archive_rearm_exit_trap; fi
    run_case "L=\"\$AITASKS_LOCK_DIR/ord$v\"
$O_DEFS
trap -- 'echo H >> \"\$MARK\"; trap -p EXIT >> \"\$MARK\"' EXIT
$rearm
registry_lock_acquire \"\$L\" 2 || exit 98
rb
trap -- \"t; \$now;\" EXIT
$rearm
exit 0" "" "$libs"
    tag="O-rldisp[$v]"
    assert_eq "$tag: exits 0" "0" "$RC"
    assert_eq "$tag: the caller's handler ran once" "1" "$(m_count H)"
    assert_eq "$tag: the prefix ran once" "1" "$(m_count T)"
    assert_eq "$tag: the caller reads the trap with the prefix kept" \
        "$R_WANT" "$(grep '^trap -- ' "$MARK" | head -n1)"
    assert_not_contains "$tag: no runaway nesting" "maximum function nesting" "$OUT"
    assert_dir_not_exists "$tag: no lock left behind" "$AITASKS_LOCK_DIR/ord$v"
    [[ "$v" == arch ]] && assert_eq "$tag: swept" "0" "$LEFT"
done

# O-self: a hand-written chain call naming an id that does not exist yet. The
# re-arm stores it as that id, so it names itself; a nested call must carry a
# LOWER id than the one running, so it runs nothing and nothing recurses.
run_case "$O_DEFS
trap 'h' EXIT
ait_archive_rearm_exit_trap
trap -- '_ait_archive_exit_chain --ait-id=1 \"\$@\"' EXIT
ait_archive_rearm_exit_trap
exit 0"
assert_eq "O-self: exits 0" "0" "$RC"
assert_eq "O-self: h is unreachable from a self-naming text" "0" "$(m_count H)"
o_common "O-self"

# O-case: ownership is byte-exact even when the script set `shopt -s
# nocasematch`, which folds case in `[[ == ]]` and `case`. A caller's own
# `_AIT_ARCHIVE_CLEANUP` handler, or a call to its own `_AIT_ARCHIVE_EXIT_CHAIN
# --AIT-ID=0`, is a caller: wrapped, run once, and swept.
for v in cleanup chain; do
    run_case "V='$v'
$O_DEFS
shopt -s nocasematch
_AIT_ARCHIVE_CLEANUP() { echo H >> \"\$MARK\"; }
_AIT_ARCHIVE_EXIT_CHAIN() { echo X >> \"\$MARK\"; }
if [ \"\$V\" = cleanup ]; then
    trap _AIT_ARCHIVE_CLEANUP EXIT
else
    trap 'h' EXIT
    ait_archive_rearm_exit_trap
    trap -- '_AIT_ARCHIVE_EXIT_CHAIN --AIT-ID=0 \"\$@\"' EXIT
fi
ait_archive_rearm_exit_trap
echo \"TRAP:\$(trap -p EXIT)\"
exit 0"
    tag="O-case[$v]"
    assert_eq "$tag: exits 0" "0" "$RC"
    if [[ "$v" == cleanup ]]; then
        assert_eq "$tag: the caller's own cleanup ran once" "1" "$(m_count H)"
        assert_contains "$tag: it was wrapped, not taken for ours" "TRAP:trap -- '$(ch 0)' EXIT" "$OUT"
    else
        assert_eq "$tag: the caller's own function ran once" "1" "$(m_count X)"
        assert_eq "$tag: the earlier handler it replaced did not run" "0" "$(m_count H)"
        assert_contains "$tag: it was wrapped, not taken for ours" "TRAP:trap -- '$(ch 1)' EXIT" "$OUT"
    fi
    o_common "$tag"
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
