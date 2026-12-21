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

# ============================================================================
# Archive writers: checked reads, record identity, layer stack, atomic
# publication, and the writer lock
# ============================================================================
#
# aitask_zip_old.sh (archive and unpack) and aitask_migrate_archives.sh are the
# only bundle writers. They share these rules:
#   * Precedence is the read rule above: a loose archived file > the numbered
#     .tar.zst > its .tar.gz twin > old.tar.zst > old.tar.gz.
#   * A record is identified by its task/plan id, never by its file name (a
#     renamed task keeps its id under a new name). Merges classify by id first.
#   * A rebuilt bundle is a stack of layers: the highest layer is copied whole,
#     every lower layer contributes only the members no higher layer holds by
#     name or by id (_archive_stack_dirs).
#   * Every staging step and the publication are checked explicitly; nothing is
#     deleted until the new bundle is published and verified.
#   * An archive that fails to read is corrupt only on positive evidence
#     (_archive_classify_unreadable); any other read failure aborts the write.
#   * Every rename onto, and every removal of, a shared live path runs under the
#     writer lock's guard in a process that lives exactly as long as the change
#     (_archive_guarded_op), so a writer killed mid-change cannot have a stale
#     rename or deletion land after another writer reclaimed the lock.

# The directory holding this file, captured at source time: the guarded child
# re-sources the libs from here, whatever the caller did to SCRIPT_DIR.
_AIT_ARCHIVE_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# The awk definition of a record id, shared by every classifier below.
#   <p><N>/<p><N>_<M>_*.md  -> <p><N>_<M>   (a child in its parent dir)
#   <p><N>_<M>_*.md         -> <p><N>_<M>   (a stray child at the top level)
#   <p><N>_*.md             -> <p><N>       (a parent record)
#   anything else           -> ""            (a non-record member)
# <p> is t or p, so task and plan ids never collide. Keys have any leading
# "./" stripped first.
# shellcheck disable=SC2016  # awk program text
_AIT_ARCHIVE_ID_AWK='
function ait_norm(s) { while (sub(/^\.\//, "", s)); return s }
function ait_rec_id(k,   n, parts, d, f, rest, num) {
    n = split(k, parts, "/")
    if (n == 2) {
        d = parts[1]; f = parts[2]
        if (d !~ /^[tp][0-9]+$/) return ""
        if (substr(f, 1, length(d) + 1) != d "_") return ""
        rest = substr(f, length(d) + 2)
        if (rest !~ /^[0-9]+_.*\.md$/) return ""
        num = rest; sub(/_.*/, "", num)
        return d "_" num
    }
    if (n != 1) return ""
    if (k !~ /^[tp][0-9]+_.*\.md$/) return ""
    d = k; sub(/_.*/, "", d)
    rest = substr(k, length(d) + 2)
    if (rest ~ /^[0-9]+_.*\.md$/) { num = rest; sub(/_.*/, "", num); return d "_" num }
    return d
}
'

# A listing on stdin -> its member keys: leading "./" stripped, directory
# entries and empty lines dropped, sorted bytewise.
_archive_norm_listing() {
    awk '{ k = $0; while (sub(/^\.\//, "", k)); if (k == "" || k == "." || k ~ /\/$/) next; print k }' \
        | LC_ALL=C sort
}

# A listing on stdin -> "<id>\t<key>" per member, id "-" for a non-record (never
# an empty field: tab is IFS whitespace, so `read` would collapse it).
_archive_record_ids() {
    awk "$_AIT_ARCHIVE_ID_AWK"'
        { k = ait_norm($0); if (k == "" || k ~ /\/$/) next
          id = ait_rec_id(k); if (id == "") id = "-"; print id "\t" k }'
}

# The regular files under <dir>, as sorted relative keys. Non-zero when <dir>
# cannot be read.
_archive_dir_files() {
    local dir="$1" out
    out=$(cd "$dir" && find . -type f) || return 1
    [[ -n "$out" ]] || return 0
    printf '%s\n' "$out" | _archive_norm_listing
}

# _archive_list_checked <archive> -- the listing by the archive's real format,
# under pipefail, non-zero on any failure: a caller never trusts a partial one.
_archive_list_checked() {
    local archive="$1"
    [[ -f "$archive" && ! -L "$archive" ]] || return 1
    (
        set -o pipefail
        if [[ "$archive" == *.tar.zst ]]; then
            zstd -dc -- "$archive" 2>/dev/null | tar -tf - 2>/dev/null
        else
            tar -tzf "$archive" 2>/dev/null
        fi
    )
}

# _archive_extract_checked <archive> <dir> -- extract into <dir> (each archive
# into its own fresh dir) under pipefail, then account for every member: the
# listing's non-directory entries must equal the regular files extracted. A
# member that is not an extracted regular file (symlink, device, fifo, a
# duplicate name, or missing) is named and the call fails, so no writer rewrites
# or deletes an archive whose members it cannot all carry.
_archive_extract_checked() {
    local archive="$1" dir="$2" listing expected actual diff
    [[ -d "$dir" ]] || { warn "extraction dir missing: $dir"; return 1; }
    if ! listing=$(_archive_list_checked "$archive"); then
        warn "could not list archive: $archive"
        return 1
    fi
    if ! (
        set -o pipefail
        if [[ "$archive" == *.tar.zst ]]; then
            zstd -dc -- "$archive" 2>/dev/null | tar -xf - -C "$dir"
        else
            tar -xzf "$archive" -C "$dir"
        fi
    ); then
        warn "could not extract archive: $archive"
        return 1
    fi
    expected=$(printf '%s\n' "$listing" | _archive_norm_listing)
    actual=$(_archive_dir_files "$dir") || { warn "could not read extraction of: $archive"; return 1; }
    if [[ "$expected" != "$actual" ]]; then
        diff=$(comm -3 <(printf '%s\n' "$expected") <(printf '%s\n' "$actual") | tr -d '\t' | sed '/^$/d' | tr '\n' ' ')
        warn "archive $archive holds member(s) that do not extract as regular files: ${diff% }"
        return 1
    fi
    return 0
}

# zstd's stderr -> CORRUPT:zstd_frame only for an allowlisted corruption message
# with no resource-failure wording; anything else is inconclusive.
_archive_zstd_verdict() {
    local errf="$1" first
    if grep -qiF -e memory -e allocation -e 'write error' "$errf" 2>/dev/null; then
        first=$(head -n1 "$errf" 2>/dev/null)
        echo "UNREADABLE:decoder${first:+ ($first)}"
    elif grep -qF -e 'premature end' -e 'unexpected end of file' \
            -e "Restored data doesn't match checksum" -e 'Corrupted block detected' \
            -e 'Data corruption detected' -e 'Unknown frame descriptor' \
            -e 'unsupported format' "$errf" 2>/dev/null; then
        echo "CORRUPT:zstd_frame"
    else
        first=$(head -n1 "$errf" 2>/dev/null)
        echo "UNREADABLE:decoder${first:+ ($first)}"
    fi
}

# _archive_classify_unreadable <archive> <scratch_dir> -- called after a
# .tar.zst failed to extract. Prints one line: CORRUPT:<kind> only on positive
# evidence (the bytes are not a zstd file, or zstd/tar report a recognized
# corruption), else UNREADABLE:<reason>. zstd exits 1 for every error, a
# resource limit on a healthy bundle included, so a failing decoder alone is
# never evidence. Writes nothing outside <scratch_dir>.
_archive_classify_unreadable() {
    local archive="$1" scratch="$2" copy magic zrc trc verdict
    copy="$scratch/copy.tar.zst"
    if ! cp -p -- "$archive" "$copy" 2>/dev/null || ! cmp -s -- "$archive" "$copy"; then
        echo "UNREADABLE:io"
        return 0
    fi
    if [[ ! -s "$copy" ]]; then
        verdict="CORRUPT:not_zstd"
    else
        magic=$(head -c 4 -- "$copy" | od -An -tx1 | tr -d ' \n')
        case "$magic" in
            28b52ffd|5?2a4d18) verdict="" ;;   # a zstd frame, or a skippable one
            *) verdict="CORRUPT:not_zstd" ;;
        esac
    fi
    if [[ -z "$verdict" ]]; then
        zrc=0
        LC_ALL=C zstd -q -t -- "$copy" 2>"$scratch/zerr" || zrc=$?
        if (( zrc != 0 )); then
            verdict=$(_archive_zstd_verdict "$scratch/zerr")
        else
            # The trailing cat drains the stream, so an early tar exit cannot
            # SIGPIPE zstd and pass for a decoder failure.
            LC_ALL=C zstd -dc -- "$copy" 2>"$scratch/zerr" \
                | { LC_ALL=C tar -tf - >/dev/null 2>"$scratch/terr"; echo $? >"$scratch/trc"; cat >/dev/null; }
            zrc="${PIPESTATUS[0]}"
            trc=$(cat "$scratch/trc" 2>/dev/null || echo 1)
            if (( zrc != 0 )); then
                verdict=$(_archive_zstd_verdict "$scratch/zerr")
            elif (( trc != 0 )); then
                if grep -qF -e 'does not look like a tar archive' -e 'Unexpected EOF in archive' \
                        -e 'Skipping to next header' -e 'Unrecognized archive format' \
                        -e 'Truncated input' -e 'Damaged tar archive' "$scratch/terr" 2>/dev/null; then
                    verdict="CORRUPT:tar_stream"
                else
                    verdict="UNREADABLE:parser"
                fi
            else
                verdict="UNREADABLE:not_reproducible"
            fi
        fi
    fi
    # The verdict describes the copy; it holds for the live file only if the
    # live bytes did not change meanwhile.
    cmp -s -- "$archive" "$copy" || verdict="UNREADABLE:io"
    echo "$verdict"
}

# _archive_classify_lower <higher_listing> <lower_listing> -- the record-identity
# check every merge runs. Both listings are passed as variables and reach awk
# through process substitution (never argv: a listing can exceed 128 KiB).
# Prints one line per lower member: "<class>\t<member>\t<id>\t<higher key>",
# with "-" for an absent id or higher key (no empty field: see _archive_record_ids):
#   MERGE  no higher member has its key or its id: it merges or moves;
#   DUP    a higher member has the same key: the higher copy wins, and this one
#          is never read, so dropping it is safe;
#   AMBIG  a higher member has the same id under another name: it is never
#          merged or moved, and the archive holding it is never deleted.
_archive_classify_lower() {
    local higher="$1" lower="$2"
    awk "$_AIT_ARCHIVE_ID_AWK"'
        FILENAME == ARGV[1] {
            if ($0 == "") next
            k = ait_norm($0); if (k == "" || k ~ /\/$/) next
            hk[k] = 1
            id = ait_rec_id(k)
            if (id != "" && !(id in hid)) hid[id] = k
            next
        }
        {
            if ($0 == "") next
            k = ait_norm($0); if (k == "" || k ~ /\/$/) next
            id = ait_rec_id(k); sid = (id == "" ? "-" : id)
            if (k in hk) { print "DUP\t" $0 "\t" sid "\t" k; next }
            if (id != "" && (id in hid)) { print "AMBIG\t" $0 "\t" id "\t" hid[id]; next }
            print "MERGE\t" $0 "\t" sid "\t-"
        }' <(printf '%s\n' "$higher") <(printf '%s\n' "$lower")
}

# _archive_copy_file <src> <dest> -- the only way a writer copies a file into a
# stage or temp. cp (and mv) put the file INSIDE a directory that already sits
# at the destination and still return 0; BSD has no -T, so the check is
# explicit: refuse any non-regular destination, then verify the copy.
_archive_copy_file() {
    local src="$1" dest="$2" parent
    if [[ ! -f "$src" || -L "$src" ]]; then
        warn "not a regular file: $src"
        return 1
    fi
    if [[ -e "$dest" || -L "$dest" ]] && [[ -L "$dest" || ! -f "$dest" ]]; then
        warn "refusing to copy onto a path that is not a regular file: $dest"
        return 1
    fi
    parent=$(dirname -- "$dest")
    if ! mkdir -p -- "$parent" 2>/dev/null || [[ ! -d "$parent" || -L "$parent" ]]; then
        warn "cannot create directory for: $dest"
        return 1
    fi
    if ! cp -p -- "$src" "$dest" 2>/dev/null; then
        warn "copy failed: $src -> $dest"
        return 1
    fi
    if [[ ! -f "$dest" || -L "$dest" ]] || ! cmp -s -- "$src" "$dest"; then
        warn "copy did not land as a regular file: $dest"
        return 1
    fi
    return 0
}

# _archive_stack_dirs <stage_dir> <dir_highest> [<dir_lower> ...] -- the layer
# stack. Copies the highest layer whole, file by file; for each lower layer,
# classifies its files against the union of every higher layer and copies only
# the MERGE ones. Sets _AIT_STACK_AMBIG ("<layer>\t<path>\t<id>\t<higher path>"
# per AMBIG member) and _AIT_STACK_AMBIG_LAYERS (space-separated indices).
# It also sets _AIT_STACK_SAMEID ("<id>\t<key>, <key>..." per id the stage
# holds under two or more names). Those can only come from one source archive
# (a cross-layer pair is AMBIG and stays out), where a lookup returns whichever
# member that archive lists first; a repack does not keep member order, so it
# could change the winner. Writers refuse to publish such a stage.
# Call it directly, never inside $( ), so the variables survive. Returns 1 on
# any failure.
_archive_stack_dirs() {
    local stage="$1"; shift
    local -a layers=("$@")
    local i higher lower classified cls member id hpath key
    _AIT_STACK_AMBIG=""
    _AIT_STACK_AMBIG_LAYERS=""
    _AIT_STACK_SAMEID=""
    mkdir -p -- "$stage" || return 1
    higher=$(_archive_dir_files "${layers[0]}") || return 1
    while IFS= read -r key; do
        [[ -n "$key" ]] || continue
        _archive_copy_file "${layers[0]}/$key" "$stage/$key" || return 1
    done <<< "$higher"
    for (( i = 1; i < ${#layers[@]}; i++ )); do
        lower=$(_archive_dir_files "${layers[i]}") || return 1
        [[ -n "$lower" ]] || continue
        classified=$(_archive_classify_lower "$higher" "$lower") || return 1
        while IFS=$'\t' read -r cls member id hpath; do
            [[ -n "$cls" ]] || continue
            case "$cls" in
                MERGE) _archive_copy_file "${layers[i]}/$member" "$stage/$member" || return 1 ;;
                DUP) ;;
                AMBIG)
                    _AIT_STACK_AMBIG+="$i"$'\t'"$member"$'\t'"$id"$'\t'"$hpath"$'\n'
                    [[ " $_AIT_STACK_AMBIG_LAYERS " == *" $i "* ]] || _AIT_STACK_AMBIG_LAYERS+="${_AIT_STACK_AMBIG_LAYERS:+ }$i"
                    ;;
                *) return 1 ;;
            esac
        done <<< "$classified"
        higher=$(printf '%s\n%s\n' "$higher" "$lower" | sed '/^$/d' | LC_ALL=C sort -u)
    done
    local staged
    staged=$(_archive_dir_files "$stage") || return 1
    _AIT_STACK_SAMEID=$(printf '%s\n' "$staged" | _archive_sameid_listing)
    return 0
}

# Member keys on stdin -> "<id>\t<key>, <key>..." for each record id held under
# two or more names, sorted by id.
_archive_sameid_listing() {
    sed '/^$/d' | _archive_record_ids | awk -F'\t' '
        $1 != "-" { n[$1]++; names[$1] = names[$1] (names[$1] == "" ? "" : ", ") $2 }
        END { for (id in n) if (n[id] > 1) print id "\t" names[id] }' | LC_ALL=C sort
}

# _archive_stack_listing <highest keys> [<lower keys> ...] -- the keys
# _archive_stack_dirs would stage from layers holding these (normalized)
# listings, sorted. It reads listings only, so a preview can apply the same
# rule as the write.
_archive_stack_listing() {
    local higher="$1" out="$1" lower cls member id hpath
    shift
    for lower in "$@"; do
        [[ -n "$lower" ]] || continue
        while IFS=$'\t' read -r cls member id hpath; do
            [[ "$cls" == MERGE ]] && out+=$'\n'"$member"
        done < <(_archive_classify_lower "$higher" "$lower")
        higher=$(printf '%s\n%s\n' "$higher" "$lower" | sed '/^$/d' | LC_ALL=C sort -u)
    done
    printf '%s\n' "$out" | sed '/^$/d' | LC_ALL=C sort -u
}

# _archive_refuse_sameid <sameid lines> <what> [<ids>] -- warn once per id held
# under two or more names in one archive, and return 1 when there is any (0
# when there is none). <ids>, when given, limits the check to those ids
# (space-separated).
_archive_refuse_sameid() {
    local sameid="$1" what="$2" only="${3:-}" id names rc=0
    while IFS=$'\t' read -r id names; do
        [[ -n "$id" ]] || continue
        if [[ -n "$only" && " $only " != *" $id "* ]]; then continue; fi
        warn "record ${id} is held under two names in one archive (${names}); rewriting it could change which copy a lookup returns — ${what}"
        rc=1
    done <<< "$sameid"
    return "$rc"
}

# The same, for the last _archive_stack_dirs.
_archive_stack_refuse_sameid() {
    _archive_refuse_sameid "$_AIT_STACK_SAMEID" "$@"
}

# True when _AIT_STACK_AMBIG_LAYERS names layer <i>.
_archive_stack_layer_ambig() {
    [[ " $_AIT_STACK_AMBIG_LAYERS " == *" $1 "* ]]
}

# Warn once per AMBIG member of layer <i> of the last stack, naming the id and
# both filenames; <what> says what is kept ("the .tar.gz is kept").
_archive_warn_ambig() {
    local layer="$1" what="$2" l member id hpath
    while IFS=$'\t' read -r l member id hpath; do
        [[ -n "$l" && "$l" == "$layer" ]] || continue
        warn "ambiguous record ${id}: '${member}' and '${hpath}' hold the same id under different names — not merged, ${what}"
    done <<< "$_AIT_STACK_AMBIG"
}

# The first two cksum fields of <file> (the file-argument form, so a test's fake
# cksum can tell a destination from a temp).
_archive_cksum() {
    local out
    out=$(cksum -- "$1" 2>/dev/null) || return 1
    printf '%s\n' "$out" | awk '{ print $1, $2 }'
}

# _archive_place_file <tmp> <dest> replace|new -- move a verified temp onto a
# live path, under the writer lock's guard (_archive_guarded_op).
# Returns:
#   0  placed and verified (regular file, same checksum as the temp);
#   1  nothing replaced: a refusal (non-regular destination, an existing one
#      in "new" mode, the lock not ours) before the move. The caller removes
#      <tmp>;
#   2  replacement may have happened: the move failed after it was dispatched,
#      or verification failed after it. <dest> may hold the new bytes, the old
#      ones, or something unverified; nothing is removed.
_archive_place_file() {
    local tmp="$1" dest="$2" mode="$3" before after rc=0
    case "$mode" in replace|new) ;; *) warn "bad placement mode: $mode"; return 1 ;; esac
    if [[ "$mode" == new ]]; then
        if [[ -e "$dest" || -L "$dest" ]]; then
            warn "refusing to overwrite an existing path: $dest"
            return 1
        fi
    elif [[ -e "$dest" || -L "$dest" ]] && [[ -L "$dest" || ! -f "$dest" ]]; then
        warn "refusing to replace a path that is not a regular file: $dest"
        return 1
    fi
    if [[ ! -f "$tmp" || -L "$tmp" ]]; then
        warn "temp file missing: $tmp"
        return 1
    fi
    before=$(_archive_cksum "$tmp") || { warn "cannot checksum: $tmp"; return 1; }
    _archive_guarded_op "rename-$mode" "$tmp" "$dest" || rc=$?
    (( rc != 1 )) || return 1
    if (( rc == 0 )) && [[ ! -e "$tmp" && ! -L "$tmp" && -f "$dest" && ! -L "$dest" ]]; then
        after=$(_archive_cksum "$dest") || after=""
        [[ -n "$after" && "$after" == "$before" ]] && return 0
    fi
    warn "$dest may already have been replaced, unverified"
    return 2
}

# _archive_publish_dir <src_dir> <target.tar.zst> -- atomic publication: pack
# into a sibling temp (a rename, never a cross-filesystem copy), list the temp
# explicitly as zstd and compare its member set with the regular files of
# <src_dir>, then place it. The temp keeps the .tar.zst suffix (a suffix-
# dispatching reader would read ".tar.zst.tmp" as gzip) and starts with "." (out
# of every _b*/old*.tar.zst glob). Returns 0 / 1 (target byte-identical, temp
# removed) / 2 (replacement may have happened; see _archive_place_file).
_archive_publish_dir() {
    local src="$1" target="$2" dir base stem tmp expected actual rc=0
    dir=$(dirname -- "$target")
    base=$(basename -- "$target")
    stem="${base%.tar.zst}"
    if [[ "$base" != *.tar.zst || -z "$stem" ]]; then
        warn "not a .tar.zst target: $target"
        return 1
    fi
    if ! mkdir -p -- "$dir" 2>/dev/null || [[ ! -d "$dir" ]]; then
        warn "cannot create directory for: $target"
        return 1
    fi
    tmp="$dir/.${stem}.tmp.$$.tar.zst"
    rm -f -- "${tmp:?}"
    if ! ( set -o pipefail; tar -cf - -C "$src" . | zstd -q -f -o "$tmp" ); then
        warn "could not pack bundle: $target"
        rm -f -- "${tmp:?}"
        return 1
    fi
    if ! actual=$( set -o pipefail; zstd -dc -- "$tmp" 2>/dev/null | tar -tf - 2>/dev/null ); then
        warn "packed bundle does not read back: $target"
        rm -f -- "${tmp:?}"
        return 1
    fi
    actual=$(printf '%s\n' "$actual" | _archive_norm_listing)
    if ! expected=$(_archive_dir_files "$src") || [[ "$actual" != "$expected" ]]; then
        warn "packed bundle does not hold exactly the staged files: $target"
        rm -f -- "${tmp:?}"
        return 1
    fi
    if ! archive_writer_lock_owned; then
        warn "publish refused: this process does not hold the archive writer lock"
        rm -f -- "${tmp:?}"
        return 1
    fi
    _archive_place_file "$tmp" "$target" replace || rc=$?
    if (( rc == 1 )); then
        rm -f -- "${tmp:?}"
        return 1
    fi
    return "$rc"
}

# ----------------------------------------------------------------------------
# Writer lock
# ----------------------------------------------------------------------------
# One lock for every bundle writer, keyed on the canonical archive data store:
# the git admin dir of the repository holding the archived dirs. Every checkout
# that shares the store (aitask_init_data.sh --link-worktree) resolves the same
# path, as ait_pull_mutex_acquire's lock does. It reuses lib/stale_lock.sh: a
# live holder is never displaced, a dead one is reclaimed. AITASKS_LOCK_DIR does
# not apply: the lock lives with the data it protects.
# A writer from a version that predates this lock takes no lock at all.
_AIT_ARCHIVE_LOCK_DIR=""
_AIT_ARCHIVE_LOCK_TOKEN=""
_AIT_ARCHIVE_LOCK_SIMULATED_DEATH=""

# The canonical physical path of <dir>, resolved through its nearest existing
# ancestor when <dir> does not exist yet.
_archive_canon_dir() {
    local d="$1" tail="" base
    while [[ ! -d "$d" ]]; do
        base=$(basename -- "$d")
        tail="/$base$tail"
        d=$(dirname -- "$d")
    done
    d=$(cd "$d" && pwd -P) || return 1
    printf '%s%s\n' "$d" "$tail"
}

# archive_writer_lock_dir <archived_dir> [<archived_dir> ...] -- the lock path.
# Every given dir must resolve to the same store, else return 1: a lock split in
# two serializes nothing.
archive_writer_lock_dir() {
    local d canon existing admin first="" anchor=""
    for d in "$@"; do
        canon=$(_archive_canon_dir "$d") || return 1
        existing="$canon"
        while [[ ! -d "$existing" ]]; do existing=$(dirname -- "$existing"); done
        if admin=$(git -C "$existing" rev-parse --absolute-git-dir 2>/dev/null) && [[ -n "$admin" ]]; then
            admin=$(cd "$admin" && pwd -P) || return 1
        else
            # No git repository, so no admin dir and no linked-worktree layout.
            # The lock lives in the store itself, beside the first (task)
            # archived dir: every writer of the store passes that dir, so they
            # all meet there whatever their TMPDIR. The path is the lexical
            # parent of the dir, whether or not it exists yet, so creating the
            # dir later never moves the lock (acquire creates the parent).
            admin="@nogit"
            [[ -n "$anchor" ]] || anchor=$(dirname -- "$canon")
        fi
        if [[ -z "$first" ]]; then
            first="$admin"
        elif [[ "$admin" != "$first" ]]; then
            return 1
        fi
    done
    [[ -n "$first" ]] || return 1
    if [[ "$first" == @nogit ]]; then
        printf '%s\n' "${anchor%/}/.aitask-archive-writers.lock"
    else
        printf '%s\n' "$first/aitask-archive-writers.lock"
    fi
}

# archive_writer_lock_acquire <label> <archived_dir>... -- take the writer lock
# in the main script process (never inside $( ): stale_lock records $$ as the
# holder). Returns 0 held; 1 held by another writer (the path is left in
# _AIT_ARCHIVE_LOCK_BUSY for archive_writer_lock_busy_message); 2 the archived
# dirs live in different repositories, or stale_lock.sh is not loaded.
_AIT_ARCHIVE_LOCK_BUSY=""
archive_writer_lock_acquire() {
    local label="$1"; shift
    local dir
    _AIT_ARCHIVE_LOCK_BUSY=""
    if ! declare -F stale_lock_acquire >/dev/null; then
        warn "archive writer lock: lib/stale_lock.sh is not loaded"
        return 2
    fi
    dir=$(archive_writer_lock_dir "$@") || return 2
    mkdir -p -- "$(dirname -- "$dir")" 2>/dev/null || true
    if stale_lock_acquire "$dir" 5 0.2 "archive writer lock ($label)" "${_STALE_LOCK_GC_WINDOW_DEFAULT:-600}"; then
        _AIT_ARCHIVE_LOCK_DIR="$dir"
        _AIT_ARCHIVE_LOCK_TOKEN="$STALE_LOCK_TOKEN"
        return 0
    fi
    _AIT_ARCHIVE_LOCK_BUSY="$dir"
    return 1
}

# The die text for a busy lock.
archive_writer_lock_busy_message() {
    printf 'another archive writer (zip-old, zip-old unpack or migrate-archives) is running — retry when it finishes%s' \
        "$(stale_lock_describe "$_AIT_ARCHIVE_LOCK_BUSY")"
}

# archive_writer_lock_release -- idempotent; a no-op outside the holder process
# and after a simulated death (the test hook), which leaves the lock to the
# dead-pid reclaim exactly as a killed writer would.
archive_writer_lock_release() {
    [[ -n "$_AIT_ARCHIVE_LOCK_DIR" ]] || return 0
    [[ "${BASHPID:-$$}" == "$$" ]] || return 0
    [[ -z "$_AIT_ARCHIVE_LOCK_SIMULATED_DEATH" ]] || return 0
    stale_lock_release "$_AIT_ARCHIVE_LOCK_DIR" "$_AIT_ARCHIVE_LOCK_TOKEN" \
        || warn "archive writer lock: '$_AIT_ARCHIVE_LOCK_DIR' not fully released"
    _AIT_ARCHIVE_LOCK_DIR=""
    _AIT_ARCHIVE_LOCK_TOKEN=""
    return 0
}

# archive_writer_lock_owned -- 0 only in the main script process (whose pid the
# lock records; a subshell survives the main shell's death, so it must never
# publish) and while the lock still carries this process's token.
archive_writer_lock_owned() {
    [[ "${BASHPID:-$$}" == "$$" ]] || return 1
    [[ -n "$_AIT_ARCHIVE_LOCK_DIR" && -n "$_AIT_ARCHIVE_LOCK_TOKEN" ]] || return 1
    [[ "$(cat "$_AIT_ARCHIVE_LOCK_DIR/owner" 2>/dev/null)" == "$_AIT_ARCHIVE_LOCK_TOKEN" ]]
}

# _archive_writer_hook <phase> -- test-only seam (AIT_ARCHIVE_WRITER_HOOK, unset
# = no-op), called as `<cmd> <phase>` at after_read, after_publish, before_commit (zip-old)
# and after_commit. A non-zero status makes the writer exit 99 at once and leaves
# the lock to the dead-pid reclaim, simulating an interruption at that point.
_archive_writer_hook() {
    [[ -n "${AIT_ARCHIVE_WRITER_HOOK:-}" ]] || return 0
    if ! "$AIT_ARCHIVE_WRITER_HOOK" "$1"; then
        _AIT_ARCHIVE_LOCK_SIMULATED_DEATH=1
        _archive_workdirs_cleanup
        exit 99
    fi
}

# Writer work dirs: each is registered when made, so an early exit (a die, the
# hook's exit 99) can remove every one still present.
_AIT_ARCHIVE_WORKDIRS=()
_AIT_WORKDIR=""
# _archive_workdir_new <name> -- sets _AIT_WORKDIR to a fresh temp dir.
_archive_workdir_new() {
    _AIT_WORKDIR=$(mktemp -d "${TMPDIR:-/tmp}/$1.XXXXXX") || { _AIT_WORKDIR=""; return 1; }
    _AIT_ARCHIVE_WORKDIRS+=("$_AIT_WORKDIR")
}
_archive_workdirs_cleanup() {
    local d
    for d in ${_AIT_ARCHIVE_WORKDIRS[@]+"${_AIT_ARCHIVE_WORKDIRS[@]}"}; do
        [[ -n "$d" && -d "$d" ]] && rm -rf -- "${d:?}"
    done
    _AIT_ARCHIVE_WORKDIRS=()
    return 0
}

# ----------------------------------------------------------------------------
# Guarded live-path changes
# ----------------------------------------------------------------------------
# _archive_guarded_op <op> <args...> -- run one rename or removal of a shared
# live path under the writer lock's .gc guard, in a process that lives exactly
# as long as the change. stale_lock.sh decides and acts on every stale reclaim
# only while holding that guard (invariant 1), the guard records its taker's
# BASHPID, and a guard whose recorded pid is alive is never reclaimed
# (invariant 3). So the change runs in a child that takes the guard, re-checks
# the lock token under it, and then execs the change: the guard's recorded pid
# is the change itself. If the main shell dies after dispatch, no other writer
# can reclaim the lock until the change has finished; a child that takes the
# guard after a reclaim finds a foreign token and refuses.
#
# The child is a FRESH bash process, never a ( ) subshell: in a subshell $$ is
# the parent's pid, so the guard's signal handler (which releases the guard and
# re-raises with `kill $$`) would kill the main shell and let the child go on
# into the change with the guard released. In a fresh process the re-raise ends
# the child itself, before any dispatch.
#
# Ops (a closed set): rename-replace <tmp> <dest> (mv -f), rename-new <tmp>
# <dest> (mv -n), remove <path>... (rm -f).
# Returns 0 the change ran and returned 0 (the caller verifies the result);
# 1 nothing changed (refused, guard busy, or the child died before dispatch);
# 2 the change was dispatched and failed: it may have happened in part or whole.
_archive_guarded_op() {
    local op="$1"; shift
    local scratch mark rc=0 dispatched=false
    if [[ "${BASHPID:-$$}" != "$$" ]]; then
        warn "archive writer: change refused, not the lock holder process"
        return 1
    fi
    if ! archive_writer_lock_owned; then
        warn "archive writer: change refused, this process does not hold the archive writer lock"
        return 1
    fi
    scratch=$(mktemp -d "${TMPDIR:-/tmp}/ait_archive_op.XXXXXX") || { warn "archive writer: no temp dir"; return 1; }
    # shellcheck disable=SC2016  # expanded by the child
    "${BASH:-bash}" -c '
        lib="$1"; shift
        source "$lib/terminal_compat.sh" || exit 70
        source "$lib/stale_lock.sh" || exit 70
        source "$lib/archive_utils.sh" || exit 70
        _archive_guarded_op_child "$@"
        exit 70' _ "$_AIT_ARCHIVE_LIB_DIR" "$_AIT_ARCHIVE_LOCK_DIR" "$_AIT_ARCHIVE_LOCK_TOKEN" \
        "$scratch/mark" "$scratch/dispatched" "$op" "$@" || rc=$?
    if [[ -s "$scratch/mark" ]]; then
        mark=$(head -n1 "$scratch/mark")
        # The exec'd change never returns to bash, so it cannot drop the guard
        # itself. A guard left with a dead record is reclaimable anyway.
        if [[ -n "$mark" && -d "${_AIT_ARCHIVE_LOCK_DIR}.gc/$mark" ]]; then
            _stale_lock_gc_release "${_AIT_ARCHIVE_LOCK_DIR}.gc" "$mark" \
                || warn "archive writer: guard ${_AIT_ARCHIVE_LOCK_DIR}.gc not released; it is reclaimable once its holder is gone"
        fi
    fi
    [[ -e "$scratch/dispatched" ]] && dispatched=true
    rm -rf -- "${scratch:?}"
    (( rc == 0 )) && $dispatched && return 0
    $dispatched && return 2
    return 1
}

# The child half of _archive_guarded_op (runs in the fresh bash process).
_archive_guarded_op_child() {
    _AGO_LOCK="$1" _AGO_TOKEN="$2" _AGO_MARK_FILE="$3" _AGO_DISPATCH="$4" _AGO_OP="$5"
    shift 5
    _AGO_ARGS=("$@")
    case "$_AGO_OP" in
        rename-replace|rename-new) (( ${#_AGO_ARGS[@]} == 2 )) || exit 64; _AGO_PHASE=before_rename ;;
        remove) (( ${#_AGO_ARGS[@]} >= 1 )) || exit 64; _AGO_PHASE=before_remove ;;
        *) exit 64 ;;
    esac
    local rc=0
    stale_lock_guarded_section "$_AGO_LOCK" _archive_op_under_guard || rc=$?
    # Reached only when nothing was dispatched.
    (( rc == 71 )) && exit 71
    exit 70
}

# Runs holding the guard; returns 71 to refuse, or execs the change.
_archive_op_under_guard() {
    local owner
    owner=$(cat "$_AGO_LOCK/owner" 2>/dev/null || true)
    [[ -n "$_AGO_TOKEN" && "$owner" == "$_AGO_TOKEN" ]] || return 71
    if [[ -n "${AIT_ARCHIVE_WRITER_HOOK:-}" ]]; then
        "$AIT_ARCHIVE_WRITER_HOOK" "$_AGO_PHASE" || return 71
    fi
    # Still ours right before the dispatch: a signal handled before this point
    # has already ended the process; this covers any other path that cleared it.
    [[ -n "${_STALE_LOCK_GUARD_ACTIVE:-}" && -n "${_STALE_LOCK_GUARD_MARK:-}" \
        && -d "$_STALE_LOCK_GUARD_ACTIVE/$_STALE_LOCK_GUARD_MARK" ]] || return 71
    printf '%s\n' "$_STALE_LOCK_GUARD_MARK" > "$_AGO_MARK_FILE" || return 71
    : > "$_AGO_DISPATCH" || return 71
    case "$_AGO_OP" in
        rename-replace) exec mv -f -- "${_AGO_ARGS[0]}" "${_AGO_ARGS[1]}" ;;
        rename-new)     exec mv -n -- "${_AGO_ARGS[0]}" "${_AGO_ARGS[1]}" ;;
        remove)         exec rm -f -- "${_AGO_ARGS[@]}" ;;
    esac
    return 71
}

# _archive_guarded_remove <path>... -- remove live paths through the guard.
# Sets _AIT_REMOVED to the paths verifiably absent afterwards (one per line).
# Returns 0 all gone; 1 nothing removed; 2 some may remain.
_archive_guarded_remove() {
    local rc=0 p
    _AIT_REMOVED=""
    (( $# )) || return 0
    _archive_guarded_op remove "$@" || rc=$?
    if (( rc != 1 )); then
        for p in "$@"; do
            [[ -e "$p" || -L "$p" ]] || _AIT_REMOVED+="$p"$'\n'
        done
    fi
    (( rc == 1 )) && return 1
    for p in "$@"; do
        [[ -e "$p" || -L "$p" ]] && return 2
    done
    (( rc == 0 )) && return 0
    return 2
}

# ----------------------------------------------------------------------------
# Member patterns
# ----------------------------------------------------------------------------
# archive_parent_member_regex <prefix> <id> -- an ERE matching only a parent
# record at an archive's top level: never <p><id>/<p><id>_<M>_*.md, nor a
# top-level child name <p><id>_<M>_*.md; t150_3d_render.md and t150_12.md do
# match.
archive_parent_member_regex() {
    printf '^(\\./)*%s%s_([^0-9/][^/]*|[0-9]+([^0-9_/][^/]*)?)\\.md$' "$1" "$2"
}

# archive_child_member_regex <prefix> <parent> <child> -- an ERE matching the
# child record <p><parent>_<child> in its parent's directory.
archive_child_member_regex() {
    printf '(^|/)%s%s/%s%s_%s_[^/]*\\.md$' "$1" "$2" "$1" "$2" "$3"
}
