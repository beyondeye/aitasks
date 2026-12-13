#!/usr/bin/env bash
# archive_utils.sh - Numbered archive path computation and search/extract primitives
# Source this file from aitask scripts; do not execute directly.
#
# Numbering scheme (0-indexed):
#   bundle = task_id / 100
#   dir    = bundle / 10
#   path   = archived/_b{dir}/old{bundle}.tar.zst
#
# Examples:
#   Task 0..99   -> archived/_b0/old0.tar.zst
#   Task 100..199 -> archived/_b0/old1.tar.zst
#   Task 1000..1099 -> archived/_b1/old10.tar.zst

# --- Guard against double-sourcing ---
[[ -n "${_AIT_ARCHIVE_UTILS_LOADED:-}" ]] && return 0
_AIT_ARCHIVE_UTILS_LOADED=1

# Ensure terminal_compat.sh is loaded (for die/warn helpers)
SCRIPT_DIR="${SCRIPT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
# Startup sources — contract: aidocs/framework/shell_conventions.md (source-on-startup); scanner: tests/lib/shell_startup_closure.py
# shellcheck source=terminal_compat.sh
source "${SCRIPT_DIR}/lib/terminal_compat.sh"

# ============================================================================
# Path computation functions (pure arithmetic, no I/O)
# ============================================================================

# Compute which bundle (0-indexed) a task belongs to.
# Bundle N holds tasks N*100..(N*100+99).
# Args: $1=task_id (numeric)
# Output: bundle number (integer)
archive_bundle() {
    local task_id="$1"
    echo $(( task_id / 100 ))
}

# Compute which directory (0-indexed) a bundle belongs to.
# Directory D holds bundles D*10..(D*10+9), i.e., tasks D*1000..(D*1000+999).
# Args: $1=bundle (numeric)
# Output: directory number (integer)
archive_dir() {
    local bundle="$1"
    echo $(( bundle / 10 ))
}

# Compute the full archive path for a given task ID.
# Args: $1=task_id (numeric), $2=archived_dir (base path, e.g. "aitasks/archived")
# Output: path like "aitasks/archived/_b0/old1.tar.zst"
archive_path_for_id() {
    local task_id="$1"
    local archived_dir="$2"
    local bundle dir
    # Non-numeric ids (e.g. "t1183") cannot be bundled — return empty instead
    # of crashing on the arithmetic under set -u.
    [[ "$task_id" =~ ^[0-9]+$ ]] || return 0
    bundle=$(( task_id / 100 ))
    dir=$(( bundle / 10 ))
    echo "${archived_dir}/_b${dir}/old${bundle}.tar.zst"
}

# ============================================================================
# Format-aware archive helpers (auto-detect by extension)
# ============================================================================

_archive_list() {
    local archive="$1"
    if [[ "$archive" == *.tar.zst ]]; then
        zstd -dc "$archive" 2>/dev/null | tar -tf -
    else
        tar -tzf "$archive" 2>/dev/null
    fi
}

_archive_extract_file() {
    local archive="$1" filename="$2"
    if [[ "$archive" == *.tar.zst ]]; then
        zstd -dc "$archive" | tar -xf - -O "$filename"
    else
        tar -xzf "$archive" -O "$filename"
    fi
}

_archive_extract_all() {
    local archive="$1" target_dir="$2"
    if [[ "$archive" == *.tar.zst ]]; then
        zstd -dc "$archive" | tar -xf - -C "$target_dir"
    else
        tar -xzf "$archive" -C "$target_dir"
    fi
}

_archive_create() {
    local archive="$1" source_dir="$2"
    tar -cf - -C "$source_dir" . | zstd -q -o "$archive"
}

_archive_verify() {
    local archive="$1"
    if [[ "$archive" == *.tar.zst ]]; then
        zstd -dc "$archive" | tar -tf - > /dev/null
    else
        tar -tzf "$archive" > /dev/null 2>&1
    fi
}

# ============================================================================
# Temp directory management
# ============================================================================
#
# Every extraction lands in `ait-archive.<owner>.XXXXXX` under a base pinned
# when this file is first sourced in a shell. The TAG is what lets the owning
# shell find those dirs (t2023): resolve_task_file / resolve_plan_file are
# always called inside `$( )`, where anything _extract_from_archive sets --
# _AIT_ARCHIVE_TMPDIR included -- dies with the subshell, and bash runs no EXIT
# trap in a command substitution. The parent cannot learn a dir's NAME, but it
# knows its own tag, and _ait_archive_cleanup sweeps by it.
#
# The base is PINNED rather than read per extraction: a scoped
# `$(TMPDIR=/x resolve_task_file N)` or an export-and-restore around a resolve
# would otherwise create the dir somewhere the sweep never looks.
#
# The tag is `<pid>.<nonce>`, not the PID alone: a PID is unique only within
# one PID namespace, and sandboxed commands in separate namespaces that share a
# TMPDIR (and a uid, so -O passes too) can both be pid 1 -- one's exit sweep
# then deleted the other's live extraction. The nonce makes the tag this
# shell's alone: SRANDOM (bash >= 5.1) is kernel-random; RANDOM and the
# microsecond clock only widen it on older shells.
#
# This state survives a re-source in the SAME shell (tests reset the
# double-source guard): re-pinning would orphan dirs already made, a new nonce
# would orphan them too, and resetting the stored caller handler would
# silently drop the caller's EXIT cleanup. `${BASHPID:-$$}` (as in
# stale_lock.sh) re-initializes it in a new shell; on bash 3.2 it is the
# process PID in every subshell, hence _ait_archive_may_sweep.
if [[ "${_AIT_ARCHIVE_OWNER_PID:-}" != "${BASHPID:-$$}" ]]; then
    _AIT_ARCHIVE_OWNER_PID="${BASHPID:-$$}"
    _ait_archive_now="${EPOCHREALTIME:-}"      # unset before bash 5.0; set -u safe
    _AIT_ARCHIVE_OWNER="${_AIT_ARCHIVE_OWNER_PID}.${SRANDOM:-$RANDOM}${RANDOM}${_ait_archive_now//[!0-9]/}"
    unset _ait_archive_now
    _AIT_ARCHIVE_TMPBASE="${TMPDIR:-/tmp}"
    [[ "$_AIT_ARCHIVE_TMPBASE" == /* ]] || _AIT_ARCHIVE_TMPBASE="$PWD/$_AIT_ARCHIVE_TMPBASE"
fi
# --- EXIT-trap handler identity (t2362) ---------------------------------------
# Every wrap gives the trap text it found its OWN handler id <k>: the text is
# stored in _AIT_ARCHIVE_CALLERS[k] and the trap becomes
#     _ait_archive_exit_chain --ait-id=<k> "$@"
# The id travels as the EXECUTING call's own argument, so the chain never has
# to work out from trap text which handler it is running. Entries are never
# modified, reused or freed: a script may have saved a trap text that names an
# old id (`saved=$(trap -p EXIT)` ... `eval "$saved"`), and restoring it must
# run exactly that handler again, not whatever was wrapped since. `"$@"` stays
# literal and expands at EXIT time, in the exit context, so the caller's text
# -- eval'd inside the chain -- still sees the script's positional parameters
# ($1, $#, "$@") (t2332; the twin of _REGISTRY_LOCK_CHAIN_CMD).
# Like the tag above, this state survives a re-source in the SAME shell:
# resetting it would orphan every id already installed.
[[ -n "${_AIT_ARCHIVE_CALLERS+x}" ]] || _AIT_ARCHIVE_CALLERS=()
# The handler id the chain is running, and the shell running it
# ("<pid>:<subshell depth>"): a nested call is held to a LOWER id, and a ( )
# child that re-armed its own trap starts at its own handler.
: "${_AIT_ARCHIVE_EXIT_RUNNING:=}"
: "${_AIT_ARCHIVE_EXIT_RUNNING_SHELL:=}"
# Read-only mirror of _AIT_ARCHIVE_CALLERS[0], the first caller this shell's
# sweep wrapped, for tests and diagnostics. Written once, when id 0 is
# allocated; nothing decides ownership from it.
: "${_AIT_ARCHIVE_CALLER_EXIT_TRAP:=}"
# shellcheck disable=SC2016  # the "$@" is meant to stay unexpanded
_AIT_ARCHIVE_CHAIN_PFX='_ait_archive_exit_chain --ait-id='
# shellcheck disable=SC2016  # the "$@" is meant to stay unexpanded
_AIT_ARCHIVE_CHAIN_SFX=' "$@"'
_AIT_ARCHIVE_TMPDIR=""
# The shell that CREATED _AIT_ARCHIVE_TMPDIR (t2032). A `( )` child inherits
# the variable but not the dir: its cleanup must leave a parent's live direct
# extraction alone. `<pid>:<subshell depth>` -- the depth tells a `( )` child
# from its parent on bash 3.2, where `$$` is the same in both.
# Expanded inline, never via `$( )`: a command substitution is itself a
# subshell, so it would report its own pid and depth.
_AIT_ARCHIVE_TMPDIR_SHELL=""

# _ait_archive_may_sweep -- true iff this shell owns the tag. Always true where
# the trap fires on bash >= 4. On bash 3.2 (no BASHPID) a guard-reset re-source
# inside `( )` carries the PROCESS pid as its tag, so it must not sweep dirs
# the parent still holds; it removes only its own _AIT_ARCHIVE_TMPDIR.
_ait_archive_may_sweep() {
    if [[ -n "${BASHPID:-}" ]]; then
        [[ "$BASHPID" == "$_AIT_ARCHIVE_OWNER_PID" ]]
    else
        (( ${BASH_SUBSHELL:-0} == 0 ))
    fi
}

# _ait_archive_cleanup -- remove this shell's extraction dirs. ALWAYS returns 0
# and lets no failure escape: errexit is live inside an EXIT trap, where a
# failing command aborts the rest of the trap and turns `exit 0` into 1. An
# entry is removed only if it is a real directory (not a symlink), owned by us,
# and carries our tag -- never an untagged `tmp.*`, another owner's dir, or
# another user's.
_ait_archive_cleanup() {
    local base d bases=("$_AIT_ARCHIVE_TMPBASE")
    # Only the creating shell removes the direct-extraction dir: a `( )` child
    # that re-armed its own trap (ait_archive_rearm_exit_trap) inherits the
    # variable and would otherwise delete the parent's live file at child exit.
    if [[ -n "$_AIT_ARCHIVE_TMPDIR" && -d "$_AIT_ARCHIVE_TMPDIR" \
          && "$_AIT_ARCHIVE_TMPDIR_SHELL" == "${BASHPID:-$$}:${BASH_SUBSHELL:-0}" ]]; then
        rm -rf "$_AIT_ARCHIVE_TMPDIR" 2>/dev/null || true
    fi
    _ait_archive_may_sweep || return 0
    # The pinned base, plus -- only when it differs -- the exit-time TMPDIR
    # for _extract_from_archive's fallback (the pinned base was deleted after
    # sourcing).
    [[ "${TMPDIR:-/tmp}" == "$_AIT_ARCHIVE_TMPBASE" ]] || bases+=("${TMPDIR:-/tmp}")
    for base in "${bases[@]}"; do
        for d in "$base"/ait-archive."$_AIT_ARCHIVE_OWNER".*; do
            if [[ -d "$d" && ! -L "$d" && -O "$d" ]]; then
                rm -rf -- "$d" 2>/dev/null || true
            fi
        done
    done
    return 0
}

# _ait_archive_is_id <s> -- 0 iff <s> is a canonical decimal handler id: "0",
# or at most 9 digits with no leading zero (so it rebuilds byte-exactly and
# cannot overflow into a negative -- i.e. from-the-end -- array index). Globs,
# not =~, so bash 3.2's regex quoting rules do not matter.
_ait_archive_is_id() {
    case "$1" in
        0) return 0 ;;
        ""|0*|*[!0-9]*) return 1 ;;
    esac
    (( ${#1} <= 9 ))
}

# _ait_archive_owned_text <text> -- 0 iff <text> is BYTE-EXACTLY the install
# text of a handler id this shell allocated. This is the whole ownership rule:
# a caller trap that merely names our functions -- in quoted data, in a
# comment, re-spaced, behind a separator -- is somebody else's text and gets a
# handler of its own (t2362).
_ait_archive_owned_text() {
    local id
    id="${1#"$_AIT_ARCHIVE_CHAIN_PFX"}"
    [ "$id" != "$1" ] || return 1
    id="${id%"$_AIT_ARCHIVE_CHAIN_SFX"}"
    _ait_archive_is_id "$id" || return 1
    [ "$1" = "$_AIT_ARCHIVE_CHAIN_PFX$id$_AIT_ARCHIVE_CHAIN_SFX" ] || return 1
    (( id < ${#_AIT_ARCHIVE_CALLERS[@]} ))
}

# Case-exact matching, deliberately. With `shopt -s nocasematch` a script's
# `[[ == ]]`, `case` and `${x/pat/rep}` fold case, so a caller's own
# `_AIT_ARCHIVE_CLEANUP` handler would compare equal to ours. Every identity or
# position match below that involves letters therefore uses `[ = ]`,
# `${x#pat}` / `${x%pat}` or `${x:i:n}`, which nocasematch does not touch
# (t2362). `case` stays only where its patterns carry no letters.

# A backslash-newline: a line continuation, which bash removes before it splits
# words.
_AIT_ARCHIVE_BSNL=$'\\\n'

# _ait_archive_skip_seps <s> <space:0|1> -> _AIT_ARCHIVE_REST: <s> without its
# leading run of [:blank:] (with 1: [:space:]) and line continuations, and
# _AIT_ARCHIVE_SAW_BLANK=1 iff that run held a real blank. Only a blank
# separates two words: a continuation alone JOINS them (`a\<newline>b` is the
# one word `ab`).
_ait_archive_skip_seps() {
    local r="$1" n
    _AIT_ARCHIVE_SAW_BLANK=0
    while :; do
        if [ "$2" = 1 ]; then n="${r#[[:space:]]}"; else n="${r#[[:blank:]]}"; fi
        if [ "$n" != "$r" ]; then r="$n"; _AIT_ARCHIVE_SAW_BLANK=1; continue; fi
        n="${r#"$_AIT_ARCHIVE_BSNL"}"
        if [ "$n" != "$r" ]; then r="$n"; continue; fi
        break
    done
    _AIT_ARCHIVE_REST="$r"
}

# _ait_archive_at_boundary <rest> -- 0 iff the word just read ended where
# <rest> begins: nothing left, or (past any continuations, which join and so
# end nothing) a blank, a newline or one of `; & | )`.
_ait_archive_at_boundary() {
    local r="$1" n
    while :; do
        n="${r#"$_AIT_ARCHIVE_BSNL"}"
        [ "$n" != "$r" ] || break
        r="$n"
    done
    [ -n "$r" ] || return 0
    case "$r" in [[:space:]]*|";"*|"&"*|"|"*|")"*) return 0 ;; esac
    return 1
}

# _ait_archive_lead_span <text> <id|""> -- 0 iff the FIRST command of <text> is
# a chain call carrying handler <id> ("" = the hand-written bare name, no id),
# and sets _AIT_ARCHIVE_LEAD to the leading span that call occupies: leading
# whitespace, the name, `--ait-id=<id>`, an optional `"$@"`, up to a command
# boundary. Between words, any run of blanks and line continuations that holds
# at least one blank, which is what bash itself treats as a separator.
# Pure parameter expansion -- no regex, no fork. Display only.
_ait_archive_lead_span() {
    local t="$1" id="$2" r w r2
    _AIT_ARCHIVE_LEAD=""
    _ait_archive_skip_seps "$t" 1
    r="$_AIT_ARCHIVE_REST"
    w=_ait_archive_exit_chain
    [ "${r:0:${#w}}" = "$w" ] || return 1
    r="${r:${#w}}"
    if [ -n "$id" ]; then
        _ait_archive_skip_seps "$r" 0
        [ "$_AIT_ARCHIVE_SAW_BLANK" = 1 ] || return 1
        r="$_AIT_ARCHIVE_REST"
        w="--ait-id=$id"
        [ "${r:0:${#w}}" = "$w" ] || return 1
        r="${r:${#w}}"
    fi
    _ait_archive_skip_seps "$r" 0
    if [ "$_AIT_ARCHIVE_SAW_BLANK" = 1 ] && [ "${_AIT_ARCHIVE_REST:0:4}" = '"$@"' ]; then
        r2="${_AIT_ARCHIVE_REST:4}"
        if _ait_archive_at_boundary "$r2"; then r="$r2"; fi
    fi
    _ait_archive_at_boundary "$r" || return 1
    _AIT_ARCHIVE_LEAD="${t%"$r"}"
}

# _ait_archive_splice <text> <id|""> <repl> -> _AIT_ARCHIVE_SPLICED: the trap
# text <text> with the EXECUTING call (handler <id>) replaced by its caller's
# text <repl>, i.e. the trap as the caller wrote it. This is DISPLAY ONLY --
# it is what `trap -p` shows the caller's handler, and nothing here decides
# ownership or recursion. Its one safety property: it shows <repl> as the
# FIRST command only when the trap's first command provably IS the executing
# call (rule 1). Everywhere else a non-empty head stays in front, so a
# first-command detector (lib/ledger_block.sh's _ait_ledger_exit_trap_is_first)
# reports a lost status as a failure, never as a silent success:
#   1. the first command is the call (re-spacing and line continuations
#      between its words tolerated)
#                                     -> replace THAT leading span;
#   2. the exact canonical token appears elsewhere -> replace its LAST
#      occurrence (the shape every prepend produces; the head stays);
#   3. a non-blank text where the call cannot be located (a re-spaced
#      non-leading call, an indirect one) -> the text, a newline, then <repl>;
#   4. a blank text -> <repl>.
# Known imperfection: a non-leading call FOLLOWED by a quoted copy of its own
# canonical token has the copy replaced by rule 2. The head is still kept, so
# the first-command verdict is unaffected.
# Twin: _registry_lock_splice in lib/registry_lock.sh (this lib loads alone in
# 63 test scaffolds, so the two are not shared).
_ait_archive_splice() {
    local t="$1" id="$2" repl="$3" tok=_ait_archive_exit_chain head
    [ -z "$id" ] || tok="$_AIT_ARCHIVE_CHAIN_PFX$id$_AIT_ARCHIVE_CHAIN_SFX"
    head="${t%"$tok"*}"
    if _ait_archive_lead_span "$t" "$id"; then
        _AIT_ARCHIVE_SPLICED="$repl${t#"$_AIT_ARCHIVE_LEAD"}"
    elif [ "$head" != "$t" ]; then              # contains the token (case-exact)
        _AIT_ARCHIVE_SPLICED="$head$repl${t##*"$tok"}"
    elif [[ "$t" == *[![:space:]]* ]]; then
        _AIT_ARCHIVE_SPLICED="$t"$'\n'"$repl"
    else
        _AIT_ARCHIVE_SPLICED="$repl"
    fi
}

# _ait_archive_exit_chain [--ait-id=<k>] [args...] -- the EXIT handler
# installed when the sourcing shell already had one (t2023). Composing trap
# TEXT cannot work: an APPENDED command never runs after a handler that calls
# `exit` (ait_ledger_lock_exit_trap ends in one), and a PREPENDED one hands the
# caller our status instead of the dying one and trips ledger_block.sh's
# first-command detector. So this runs our cleanup first, then caller <k>'s
# handler exactly as the UNWRAPPED composition would run it:
#   * which handler: the id the executing call carries (t2362). A nested call
#     -- from inside a caller's text, or from lib/registry_lock.sh's chain
#     evaluating the text it saved -- runs the handler IT names. It must name
#     a LOWER id than the one running in this shell (a caller text was captured
#     before its own id existed, so it can only name older ones), and an
#     unallocated id runs nothing: no text, however hand-crafted, can recurse.
#     A hand-written bare `_ait_archive_exit_chain` (no id) runs the handler
#     below the running one, else the newest;
#   * `$?` is the status this function received -- the dying one, also when a
#     later txn_chain_exit_trap prepended a handler ahead of us (it restores
#     the status around that handler);
#   * `trap -p EXIT` shows the CURRENT trap text with the executing call
#     replaced by the caller's text (_ait_archive_splice), so the ledger
#     detector reads its real position;
#   * positional parameters are the script's: the trap passes "$@" in and the
#     id is shifted off, so a handler reading $1 / "$@" works, also under
#     `set -u` (t2332).
# Re-arming EXIT inside the running handler does not re-run it, and
# `(exit N) && :` sets `$?` without tripping errexit (a failing non-final
# command of an && list is exempt). The caller's own `exit N` still decides.
_ait_archive_exit_chain() {
    local __ait_rc=$? __ait_id="" __ait_disp="" __ait_here __ait_prev="" __ait_cur="" __ait_s __ait_a1="${1-}"   # `__ait_rc=$?` MUST stay first
    _ait_archive_cleanup
    __ait_here="${BASHPID:-$$}:${BASH_SUBSHELL:-0}"
    if [ "$_AIT_ARCHIVE_EXIT_RUNNING_SHELL" = "$__ait_here" ]; then
        __ait_prev="$_AIT_ARCHIVE_EXIT_RUNNING"
    fi
    if [ "${__ait_a1:0:9}" = --ait-id= ]; then
        __ait_id="${__ait_a1:9}"; __ait_disp="$__ait_id"; shift
    elif [ -n "$__ait_prev" ]; then     # a hand-written bare spelling (no id)
        __ait_id=$(( __ait_prev - 1 ))
    else
        __ait_id=$(( ${#_AIT_ARCHIVE_CALLERS[@]} - 1 ))
    fi
    _ait_archive_is_id "$__ait_id" || return 0
    (( __ait_id < ${#_AIT_ARCHIVE_CALLERS[@]} )) || return 0
    if [[ -n "$__ait_prev" ]]; then
        (( __ait_id < __ait_prev )) || return 0
    fi
    __ait_cur="$(trap -p EXIT)"
    if [[ -n "$__ait_cur" ]]; then
        __ait_cur="${__ait_cur#trap -- }"; __ait_cur="${__ait_cur% EXIT}"
        eval "__ait_cur=$__ait_cur"             # unquote bash's own rendering
    fi
    _ait_archive_splice "$__ait_cur" "$__ait_disp" "${_AIT_ARCHIVE_CALLERS[__ait_id]}"
    trap -- "$_AIT_ARCHIVE_SPLICED" EXIT
    _AIT_ARCHIVE_EXIT_RUNNING="$__ait_id"
    _AIT_ARCHIVE_EXIT_RUNNING_SHELL="$__ait_here"
    (exit "$__ait_rc") && :
    eval "${_AIT_ARCHIVE_CALLERS[__ait_id]}"
    __ait_s=$?
    _AIT_ARCHIVE_EXIT_RUNNING="$__ait_prev"
    return "$__ait_s"
}

# _ait_archive_arm_exit_trap -- install the cleanup WITHOUT dropping an EXIT
# trap the sourcing script armed first (the bare `trap ... EXIT` this replaces
# silently clobbered e.g. a test's `trap 'rm -rf "$TMP"' EXIT`; t2023).
# Composes only in the process's top-level shell: inside `( )`, `trap -p`
# shows the PARENT's handler, which is not active there -- composing would run
# the parent's cleanup when the subshell exits, and trusting the display for
# idempotence would leave the subshell with no trap at all. Idempotent: a
# re-source finds one of our own install texts and returns with every stored
# handler intact. A re-source after a prepend wraps the composition as a NEW
# handler; the composition names an older id, so it can never eval itself.
_ait_archive_arm_exit_trap() {
    if (( ${BASH_SUBSHELL:-0} > 0 )); then
        trap _ait_archive_cleanup EXIT
        return 0
    fi
    _ait_archive_wrap_exit_trap
}

# _ait_archive_wrap_exit_trap -- wrap the EXIT trap armed NOW so the sweep runs
# first: none -> the bare cleanup; byte-exactly one of our own install texts
# (the bare cleanup, or the chain for an allocated id) -> no-op; anything else
# -> store it as a NEW handler id and install the chain for that id. There is
# no text recognition beyond that byte-exact check (t2362): a miss can only
# allocate one more handler, never make the chain store itself.
_ait_archive_wrap_exit_trap() {
    local cur id
    cur="$(trap -p EXIT)"
    if [[ -z "$cur" ]]; then
        trap _ait_archive_cleanup EXIT
        return 0
    fi
    cur="${cur#trap -- }"; cur="${cur% EXIT}"
    eval "cur=$cur"                             # unquote bash's own rendering
    # `[ = ]`, not `[[ == ]]`: byte-exact even under the caller's nocasematch.
    if [ "$cur" = _ait_archive_cleanup ] || _ait_archive_owned_text "$cur"; then
        return 0
    fi
    id=${#_AIT_ARCHIVE_CALLERS[@]}
    _AIT_ARCHIVE_CALLERS[id]="$cur"
    if (( id == 0 )); then
        _AIT_ARCHIVE_CALLER_EXIT_TRAP="$cur"
    fi
    # shellcheck disable=SC2064  # the id expands now on purpose; the "$@" stays literal
    trap -- "$_AIT_ARCHIVE_CHAIN_PFX$id$_AIT_ARCHIVE_CHAIN_SFX" EXIT
}

# ait_archive_rearm_exit_trap -- put the sweep back after a script REPLACED or
# CLEARED the EXIT trap (t2032). bash keeps one EXIT trap, so a later
# `trap X EXIT` / `trap - EXIT` silently drops the sweep, and every bundled
# `$( resolve_task_file … )` made in that process leaks one dir. Call it on the
# line right after every such `trap` in a script with this file loaded:
#
#     trap 'ait_ledger_lock_exit_trap' EXIT
#     ait_archive_rearm_exit_trap
#
# A lib that may load without this file guards the call:
#     if declare -F ait_archive_rearm_exit_trap >/dev/null; then ait_archive_rearm_exit_trap; fi
# tests/test_archive_rearm_tripwire.py enforces the pairing.
#
# Unlike the source-time arm it composes inside `( )` as well: right after the
# subshell's OWN `trap`, `trap -p` shows the trap that is active there. The
# chain keeps the ledger lock's first-command contract: at exit it re-arms the
# caller's text in place of its own token before evaluating it, so
# ait_ledger_lock_exit_trap reads exactly the trap the script wrote.
ait_archive_rearm_exit_trap() {
    _ait_archive_wrap_exit_trap
    return 0
}

_ait_archive_arm_exit_trap

# ============================================================================
# Single-archive primitives (matching task_utils.sh API)
# ============================================================================

# Search for a file matching a pattern inside an archive (tar.zst or tar.gz).
# Args: $1=archive_path, $2=grep_pattern (extended regex)
# Output: matching filename inside the tar (first match), or empty
_search_archive() {
    local archive="$1"
    local pattern="$2"
    [[ -f "$archive" ]] || return 0
    _archive_list "$archive" | grep -E "$pattern" | head -1
}

# Extract a file from an archive (tar.zst or tar.gz) to a temp location.
# Args: $1=archive_path, $2=filename_inside_tar
# Sets: _AIT_EXTRACT_RESULT to the path of the extracted temp file ("" with
#       status 1 when no temp dir could be made)
# Callable inside `$( )` (resolve_task_file always is). A direct call keeps
# _AIT_ARCHIVE_TMPDIR in the caller's shell and reuses that dir; a call inside
# `$( )` makes its own, which the owning shell's EXIT trap finds by its tag
# (see "Temp directory management").
_extract_from_archive() {
    local archive="$1"
    local filename="$2"
    if [[ -z "$_AIT_ARCHIVE_TMPDIR" ]]; then
        # The extraction-time TMPDIR is a fallback for a pinned base deleted
        # after sourcing only; the sweep also scans it for exactly that case.
        _AIT_ARCHIVE_TMPDIR=$(mktemp -d "${_AIT_ARCHIVE_TMPBASE}/ait-archive.${_AIT_ARCHIVE_OWNER}.XXXXXX" 2>/dev/null) \
            || _AIT_ARCHIVE_TMPDIR=$(mktemp -d "${TMPDIR:-/tmp}/ait-archive.${_AIT_ARCHIVE_OWNER}.XXXXXX" 2>/dev/null) \
            || { _AIT_ARCHIVE_TMPDIR=""; _AIT_EXTRACT_RESULT=""; return 1; }
        _AIT_ARCHIVE_TMPDIR_SHELL="${BASHPID:-$$}:${BASH_SUBSHELL:-0}"
    fi
    _AIT_EXTRACT_RESULT="$_AIT_ARCHIVE_TMPDIR/$(basename "$filename")"
    _archive_extract_file "$archive" "$filename" > "$_AIT_EXTRACT_RESULT" 2>/dev/null
}

# ============================================================================
# Multi-archive operations
# ============================================================================

# ----------------------------------------------------------------------------
# The read rule (t2506) — every shell archive reader follows it:
#   1. the numbered bundle _bD/oldN.tar.zst, then its _bD/oldN.tar.gz twin;
#   2. the legacy old.tar.zst, then old.tar.gz.
# Every archive that exists is read. Lookups return the first match in that
# order, so a .tar.zst copy wins over its twin. Iterators visit both twins but
# skip a .tar.gz member that its .tar.zst twin also holds
# (_archive_members_unique), so each member is reported once.
# The twin of any .tar.gz (numbered or legacy) is "${archive%.tar.gz}.tar.zst".
# ----------------------------------------------------------------------------

# Every archive under an archived dir that exists, in read order: each numbered
# .tar.zst, each numbered .tar.gz, then old.tar.zst, then old.tar.gz.
# Args: $1=archived_dir
# Output: one archive path per line
_all_archive_paths() {
    local archived_dir="$1" archive
    for archive in "$archived_dir"/_b*/old*.tar.zst "$archived_dir"/_b*/old*.tar.gz \
                   "$archived_dir/old.tar.zst" "$archived_dir/old.tar.gz"; do
        [[ -f "$archive" ]] && echo "$archive"
    done
    return 0
}

# The members of an archive, minus — for a .tar.gz whose .tar.zst twin exists —
# the members the twin also holds. Names are compared without leading "./"
# (re-packing can add or drop it) and printed in this archive's own spelling,
# which is the name extraction needs. Both listings reach awk as streams, told
# apart by FILENAME: NR==FNR would read the .tar.gz listing as the first input
# whenever the twin lists no records, and an argv/environment copy of a listing
# fails past 128 KiB (MAX_ARG_STRLEN).
# Args: $1=archive_path
# Output: member names, one per line
_archive_members_unique() {
    local archive="$1" twin
    if [[ "$archive" == *.tar.gz ]]; then
        twin="${archive%.tar.gz}.tar.zst"
        if [[ -f "$twin" ]]; then
            awk 'FILENAME == ARGV[1] { k = $0; while (sub(/^\.\//, "", k)); seen[k] = 1; next }
                 { k = $0; while (sub(/^\.\//, "", k)); if (!(k in seen)) print }' \
                <(_archive_list "$twin") <(_archive_list "$archive")
            return 0
        fi
    fi
    _archive_list "$archive"
}

# The single bundle path that would hold a task: the numbered .tar.zst if it
# exists, else its .tar.gz. This names ONE file and is not a lookup — a task held
# only in the .tar.gz twin is not found through it. Lookups go through
# _search_numbered_then_legacy.
# Args: $1=task_id (numeric parent ID), $2=archived_dir
# Output: archive path or empty string
_find_archive_for_task() {
    local task_id="$1"
    local archived_dir="$2"
    local zst_path gz_path
    zst_path=$(archive_path_for_id "$task_id" "$archived_dir")
    [[ -z "$zst_path" ]] && return 0
    if [[ -f "$zst_path" ]]; then
        echo "$zst_path"
        return
    fi
    gz_path="${zst_path%.tar.zst}.tar.gz"
    if [[ -f "$gz_path" ]]; then
        echo "$gz_path"
    fi
}

# Iterate all NUMBERED archives (not the legacy ones) searching for a pattern,
# by the read rule above: a .tar.gz twin is searched too, over only the members
# its .tar.zst twin does not hold, so a shared member is reported once.
# Args: $1=archived_dir, $2=grep_pattern
# Output: "archive_path:matched_filename" for each match (one per line)
_search_all_archives() {
    local archived_dir="$1"
    local pattern="$2"
    local archive match
    for archive in "$archived_dir"/_b*/old*.tar.zst "$archived_dir"/_b*/old*.tar.gz; do
        [[ -f "$archive" ]] || continue
        match=$(_archive_members_unique "$archive" | grep -E "$pattern" | head -1) || true
        if [[ -n "$match" ]]; then
            echo "${archive}:${match}"
        fi
    done
    return 0
}

# Look a task up by the read rule above: the numbered bundle, its .tar.gz twin,
# then old.tar.zst and old.tar.gz; the first match wins.
# The archive path and the member name are returned as two separate values,
# never as one "path:member" string: a hand-named member can contain ":", so no
# split of a joined string recovers both.
# Args: $1=task_id (numeric parent ID), $2=archived_dir, $3=grep_pattern
# Sets: _AIT_LOOKUP_ARCHIVE, _AIT_LOOKUP_MEMBER (both "" when nothing matched)
# Returns: 0 on a match, 1 otherwise. Call it directly, not inside $( ), or the
# two values are lost with the subshell.
_lookup_numbered_then_legacy() {
    local task_id="$1"
    local archived_dir="$2"
    local pattern="$3"
    local zst_path candidate match
    _AIT_LOOKUP_ARCHIVE=""
    _AIT_LOOKUP_MEMBER=""

    # A non-numeric id has no numbered bundle (empty path): legacy only.
    zst_path=$(archive_path_for_id "$task_id" "$archived_dir")
    for candidate in ${zst_path:+"$zst_path" "${zst_path%.tar.zst}.tar.gz"} \
                     "$archived_dir/old.tar.zst" "$archived_dir/old.tar.gz"; do
        [[ -f "$candidate" ]] || continue
        match=$(_search_archive "$candidate" "$pattern") || true
        if [[ -n "$match" ]]; then
            _AIT_LOOKUP_ARCHIVE="$candidate"
            _AIT_LOOKUP_MEMBER="$match"
            return 0
        fi
    done
    return 1
}

# _lookup_numbered_then_legacy for callers that want one printed line.
# Output: "archive_path:matched_filename" or empty. A member name can contain
# ":", so a caller that needs the path or the member on its own must use
# _lookup_numbered_then_legacy instead of splitting this line.
_search_numbered_then_legacy() {
    if _lookup_numbered_then_legacy "$1" "$2" "$3"; then
        echo "${_AIT_LOOKUP_ARCHIVE}:${_AIT_LOOKUP_MEMBER}"
    fi
    return 0
}
