#!/usr/bin/env bash
# aitask_merge_task.sh - the Step 9 merge broker: one process owns the shared
# repo root for the whole merge critical section (t1560_1).
#
# Step 9's merge runs in the SHARED repo root, so concurrent tasks drive one
# HEAD, one index and one working tree. This script is the only sanctioned way
# to perform that merge: it holds lib/merge_lock.sh across checkout + merge, and
# RETAINS the reservation through conflict resolution, verification and cleanup,
# releasing only on an explicit `finish` / `abort`.
#
# EXIT STATUS IS DISJOINT FROM THE VERDICT (the `ait gates run` contract):
#   exit 0  a verdict was produced - INCLUDING BUSY and MERGE_CONFLICT
#   exit 1  infrastructure failure only (never a verdict)
#   exit 2  usage error
# Exactly one verdict line on STDOUT; progress (WAITING:...) goes to STDERR, so
# a caller can parse stdout as data. Run `--list-verdicts` for the full
# vocabulary - t1560_2's rendered Step 9 must define a branch for every one.
#
# THE MERGE DIRECTORY. By default `begin` merges in the caller's checkout (the
# main one). `begin --in-worktree <path>` merges in a linked worktree that
# already has the output branch checked out - a parent's integration worktree -
# under the SAME mutex. Every reservation records its checkout (merge_mode and
# merge_dir, see merge_lock_tree); a record that does not prove it is refused.
# abort, handoff-repair, cleanup and force-release read it from there, so no later
# call names it and a recovery can never reach the main checkout by mistake. The
# directory is proven before every use (_enter_merge_dir), never trusted.
#
# LANDING ONE EXACT COMMIT. `begin <N> <target> <branch> --expect-source <sha>
# --expect-target <sha> --child-lock <token>` is the last merge of a parent's
# integration branch (aitask_integration.sh final-land). The three options are
# preconditions of that one merge, all or none, from the main checkout only:
#   - it lands nothing unless both branches are still at the named commits, and
#     then fast-forwards <target> to exactly <sha>, whatever merge.ff says;
#   - <token> is the owner of the parent's child-creation lock (child_<N>). It is
#     compared right AFTER the mutex is taken, and the mutex is kept once the
#     merge has started. `aitask_integration.sh reconcile` owns that lock BEFORE it
#     looks at the mutex. So a landing whose caller died either is seen by
#     reconcile, or finds a new owner here and does nothing (CHILD_LOCK_LOST);
#   - it never joins a reservation the parent already holds (exit 2).
#
# FILES GIT DOES NOT TRACK. git silently replaces an ignored file when a merge
# starts tracking its path; --no-overwrite-ignore stops that for a fast-forward
# only. A landing and every --in-worktree merge therefore look first
# (_would_overwrite) and refuse with WOULD_OVERWRITE. A plain `begin` keeps
# git's default.
#
# TEST-ONLY SEAMS are gated on a MARKER FILE, never on AITASKS_LOCK_DIR:
# stale_lock.sh documents AITASKS_LOCK_DIR as a DEPLOYMENT seam ("point it at an
# admin-created shared base") for multi-user shared checkouts - precisely where
# serialization matters most. An env var alone must never be able to disable the
# mutex. The seams are honoured only when <lock_base>/.ait_merge_test_seams
# exists; NEVER create that file in a real lock base. They are
# AIT_MERGE_LOCK_DISABLED, AIT_MERGE_LOCK_POLL_MS (waiter poll base, in ms),
# AIT_MERGE_BROKER_HOOK and the AIT_MERGE_FORCE_HOOK_* rendezvous points.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/terminal_compat.sh
source "$SCRIPT_DIR/lib/terminal_compat.sh"
# shellcheck source=lib/merge_lock.sh
source "$SCRIPT_DIR/lib/merge_lock.sh"
# The merge may run in another directory, so a relative TMPDIR is pinned, to the
# same root ait_lock_dir resolves a relative lock base against. With no root the
# lock lookup fails closed on its own.
[[ -z "${TMPDIR:-}" || "$TMPDIR" == /* || -z "$_AIT_STALE_LOCK_ROOT" ]] ||
    export TMPDIR="$_AIT_STALE_LOCK_ROOT/$TMPDIR"
# shellcheck source=lib/python_resolve.sh
source "$SCRIPT_DIR/lib/python_resolve.sh"   # resolve_python (sync-target's bounded fetch)

verdict()  { printf '%s\n' "$*"; }            # stdout: the data channel
progress() { printf '%s\n' "$*" >&2; }        # stderr: human progress
infra()    { warn "aitask_merge_task: $*"; exit 1; }
usage_err(){ warn "aitask_merge_task: $*"; exit 2; }

BRANCH_RE='^[A-Za-z0-9._/-]+$'
OID_RE='^([0-9a-f]{40}|[0-9a-f]{64})$'

# --- test-only seams -------------------------------------------------------
_test_seams_enabled() {
    local base
    base="$(dirname "$(merge_lock_dir)")" || return 1
    [[ -f "$base/.ait_merge_test_seams" ]]
}
_seam_lock_disabled() {
    [[ "${AIT_MERGE_LOCK_DISABLED:-}" == "1" ]] || return 1
    _test_seams_enabled || return 1
    warn "aitask_merge_task: TEST SEAM ACTIVE - mutex acquisition skipped"
    return 0
}
# Base waiter poll interval in ms: AIT_MERGE_LOCK_POLL_MS under the marker,
# otherwise the production cadence. Tests shorten it here; the default is never
# shortened to make a test pass. The digits are length-bounded before any
# arithmetic (a 20-digit value would wrap) and forced to base 10: bash reads a
# leading 0 as octal, so "08" would abort and "0500" would mean 320 ms.
_seam_poll_ms() {
    local v="${AIT_MERGE_LOCK_POLL_MS:-}"
    if [[ "$v" =~ ^[0-9]{1,7}$ ]] && _test_seams_enabled; then
        v=$(( 10#$v ))
        warn "aitask_merge_task: TEST SEAM ACTIVE - merge lock poll interval ${v} ms"
        printf '%s' "$v"
        return 0
    fi
    printf '%s' "$(( _MERGE_LOCK_POLL_SECS * 1000 ))"
}
_seam_run_hook() {
    [[ -n "${AIT_MERGE_BROKER_HOOK:-}" ]] || return 0
    _test_seams_enabled || return 0
    warn "aitask_merge_task: TEST SEAM ACTIVE - running broker hook"
    eval "$AIT_MERGE_BROKER_HOOK" || true
}
# force-release rendezvous points, so the two windows that must be proven
# atomic can be driven deterministically instead of with a sleep:
#   PREGUARD  between Read 1 and the guard acquisition (case 12)
#   INGUARD   inside the guarded section, before the repair (case 13)
_seam_force_hook() {
    local var="$1" cmd
    cmd="$(eval "printf '%s' \"\${$var:-}\"")"
    [[ -n "$cmd" ]] || return 0
    _test_seams_enabled || return 0
    warn "aitask_merge_task: TEST SEAM ACTIVE - running $var"
    eval "$cmd" || true
}

# --- shared helpers --------------------------------------------------------
_anchor_or_refuse() {
    local pid
    pid="$(get_session_anchor_pid)"
    if [[ "$pid" == "$AIT_PID_ANCHOR_UNKNOWN" || "$pid" == "0" || -z "$pid" ]]; then
        return 1
    fi
    printf '%s' "$pid"
}

_merge_head_present() { [[ -f "$(git rev-parse --git-dir)/MERGE_HEAD" ]]; }
_unmerged_paths()     { git diff --name-only --diff-filter=U 2>/dev/null || true; }
_tree_dirty_tracked() { git status --porcelain -uno 2>/dev/null | grep -c . || true; }
# Full ref, never --short: --short abbreviates by ambiguity, so a tag named like
# the branch turns the answer into "heads/<b>", which never equals the output
# branch (t2132). Empty on a detached HEAD.
_head_branch() {
    local ref
    ref="$(git symbolic-ref --quiet HEAD 2>/dev/null || true)"
    case "$ref" in
        refs/heads/?*) printf '%s' "${ref#refs/heads/}" ;;
    esac
}

_branch_tip() { git rev-parse --verify --quiet "refs/heads/$1^{commit}" 2>/dev/null || true; }

# _proven_worktree <output_branch> — print the directory of the registered linked
# worktree that really has <output_branch> checked out, or return 1. The proof is
# the canonical classifier's (admin dir, backlink, HEAD).
_proven_worktree() {
    local out
    out="$("$SCRIPT_DIR/aitask_task_worktree.sh" resolve merge --branch "$1" 2>/dev/null)" || return 1
    [[ "$out" == "USABLE "* ]] || return 1
    printf '%s' "${out#USABLE }"
}

# _enter_merge_dir <merge_dir> <output_branch> — make <merge_dir> the current
# directory, but only when it is still this repository's worktree of
# <output_branch>. An empty <merge_dir> means "the caller's directory": nothing
# moves. Returns 0 entered, 1 the directory is gone, 2 it is something else now
# (another branch, detached, moved, or another repository); on 1 and 2 the
# current directory is unchanged and no git command has written anywhere.
#
# It enters FIRST and proves the directory it stands in afterwards, from the
# original one: checking the path before entering it would leave a gap in which
# the path can be swapped.
_enter_merge_dir() {
    local want="$1" branch="$2" orig="$PWD" p c_here c_orig
    [[ -n "$want" ]] || return 0
    [[ -d "$want" ]] || return 1
    cd "$want" 2>/dev/null || return 2
    if p="$(cd "$orig" && _proven_worktree "$branch")" && [[ "$p" -ef . ]] &&
       c_here="$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" &&
       c_orig="$(cd "$orig" && git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" &&
       [[ "$c_here" -ef "$c_orig" ]]; then
        return 0
    fi
    cd "$orig" || infra "could not return to $orig"
    return 2
}
# _enter_main_checkout <dir> — the same for a merge that ran in the main checkout:
# enter <dir>, and prove from inside that it is this repository's main checkout.
# Its branch is not compared: a merge or a sync there may have left another one.
_enter_main_checkout() {
    local orig="$PWD" c_here c_orig
    [[ -d "$1" ]] || return 1
    cd "$1" 2>/dev/null || return 2
    if merge_lock_is_main . &&
       c_here="$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" &&
       c_orig="$(cd "$orig" && git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" &&
       [[ "$c_here" -ef "$c_orig" ]]; then
        return 0
    fi
    cd "$orig" || infra "could not return to $orig"
    return 2
}

# _recorded_tree <lock_dir> — does the reservation say which checkout its merge
# runs in? Sets _MERGE_LOCK_MODE / _MERGE_LOCK_TREE. Returns 0 yes, 3 it is
# damaged or proves nothing here, 4 it names no merge at all (an acquisition that
# never completed).
#
# A record with neither field is accepted as an old one, of a merge in the main
# checkout, only when the caller IS the main checkout and is on the recorded
# output branch, as every such merge leaves it. That evidence does not come from
# the lock directory: git keeps a branch that a linked worktree has checked out
# from being checked out in the main checkout as well. In a linked checkout the
# same comparison would prove nothing.
_recorded_tree() {
    local out
    merge_lock_tree "$1" || return 3
    [[ "$_MERGE_LOCK_MODE" == "legacy" ]] || return 0
    out="$(merge_lock_read "$1" output_branch)"
    [[ -n "$out" ]] || return 4
    merge_lock_is_main . && [[ "$(_head_branch)" == "$out" ]] || return 3
}
# _enter_recorded_dir <lock_dir> — _recorded_tree, then enter and prove that
# checkout, from wherever the verb was called. Returns as those two do.
_enter_recorded_dir() {
    local rc=0
    _recorded_tree "$1" || rc=$?
    [[ "$rc" -eq 0 ]] || return "$rc"
    case "$_MERGE_LOCK_MODE" in
        legacy) return 0 ;;
        root)   _enter_main_checkout "$_MERGE_LOCK_TREE" ;;
        linked) _enter_merge_dir "$_MERGE_LOCK_TREE" "$(merge_lock_read "$1" output_branch)" ;;
        *)      return 3 ;;
    esac
}

# _would_overwrite <tree-ish> — list, one per line, the untracked and ignored
# files in this checkout that switching from HEAD to <tree-ish> would replace: a
# file where a new path goes, files inside a directory that a new path replaces,
# and a file or symbolic link where a new path needs a parent directory. Returns
# 1 when git cannot answer; then nothing printed counts.
#
# Paths come from the two trees, so the user's own files are never enumerated.
# Whether something at such a path is untracked is git's answer, not a -e test: on
# a case-insensitive file system a renamed README also "exists" as Readme.
_would_overwrite() {
    local top list p d rest hit absent rc=0
    local -A checked=()
    top="$(git rev-parse --show-toplevel)" || return 1
    list="$(mktemp "${TMPDIR:-/tmp}/aitask_merge_paths.XXXXXX")" || return 1
    if ! git diff-tree -r --no-renames --diff-filter=A --name-only -z 'HEAD^{tree}' "$1" \
            >"$list" 2>/dev/null; then
        rm -f -- "$list"
        return 1
    fi
    while IFS= read -r -d '' p; do
        # The parents, outermost first: the first thing that is not a real
        # directory decides, because nothing below it is reachable as a path. When
        # that is nothing at all, no file is in the way. Every string is a possible
        # file name, so this is a flag of its own.
        hit="" absent=0 d="" rest="$p"
        while [[ "$rest" == */* ]]; do
            d="${d:+$d/}${rest%%/*}"
            rest="${rest#*/}"
            [[ -z "${checked[$d]:-}" ]] || continue
            if [[ -L "$top/$d" || ( -e "$top/$d" && ! -d "$top/$d" ) ]]; then hit="$d"; break; fi
            if [[ ! -e "$top/$d" ]]; then absent=1; break; fi
            checked[$d]=1
        done
        [[ "$absent" -eq 0 ]] || continue
        if [[ -z "$hit" ]]; then
            [[ -e "$top/$p" || -L "$top/$p" ]] || continue
            hit="$p"
        fi
        # The loop runs in the pipeline's subshell: leaving that with an error is
        # what makes the whole pipeline, and so this function, fail.
        git -C "$top" ls-files -o -z -- ":(top,literal)$hit" 2>/dev/null | tr '\n\0' '?\n' || exit 1
    done <"$list" | LC_ALL=C sort -u || rc=1
    rm -f -- "$list"
    return "$rc"
}

# _refuse_moved <lock_dir> <source branch> <source sha> <target branch> <target sha>
# — release and answer when a landing's branches are not where the caller verified them.
_refuse_moved() {
    [[ "$(_branch_tip "$2")" == "$3" ]] || _release_and_verdict "$1" "SOURCE_CHANGED"
    [[ "$(_branch_tip "$4")" == "$5" ]] || _release_and_verdict "$1" "TARGET_ADVANCED"
}

# _refuse_other_head <lock_dir> <output_branch> — release and answer when this checkout
# is not on the branch the merge is meant to move. Equal commits do not show that.
_refuse_other_head() {
    local now; now="$(_head_branch)"
    [[ "$now" == "$2" ]] || _release_and_verdict "$1" "PREFLIGHT_HEAD_MISMATCH:$2:${now:-DETACHED}"
}

# _unlanded_commits <branch> <target> — how many commits of <branch> the target does
# not contain. 0 when the branch is gone, "unknown" when git cannot say.
_unlanded_commits() {
    [[ -n "$(_branch_tip "$1")" ]] || { printf '0'; return 0; }
    git rev-list --count "refs/heads/$1" "^refs/heads/$2" 2>/dev/null || printf 'unknown'
}

# _refuse_overwrite <lock_dir> <tree-ish> — release and answer WOULD_OVERWRITE when
# the merge would replace a local file, or when that cannot be found out.
_refuse_overwrite() {
    local d="$1" lost n
    if ! lost="$(_would_overwrite "$2")"; then
        _release_and_verdict "$d" "WOULD_OVERWRITE:(not checked - git could not compare the merge result with this checkout)"
    fi
    [[ -n "$lost" ]] || return 0
    n="$(grep -c . <<<"$lost")"
    progress "These files are not tracked by git, and the merge would replace them:"
    progress "$lost"
    lost="$(head -n 20 <<<"$lost" | paste -sd, -)"
    [[ "$n" -le 20 ]] || lost="$lost,(+$((n - 20)) more)"
    _release_and_verdict "$d" "WOULD_OVERWRITE:$lost"
}

# _cleanup_lock_and_report <lock_dir> <verdict> — release then emit. Used on
# every PRE-MERGE refusal: the reservation is only retained once a merge was
# actually attempted.
# _release_and_verdict <lock_dir> <verdict> — release, then report.
#
# If the release FAILS (typically a leaked .gc guard; the merge lock deliberately
# opts out of markerless guard reclaim, since this file runs `git reset --hard`
# under the guard, so a recordless one here is never auto-
# stolen), the reservation is still held. Reporting the ordinary refusal
# verdict would tell the caller the lock is NOT held, so it would call neither
# finish nor abort and the lock would wedge with no machine-readable state.
# Report RETAINED:<original_verdict> instead - the caller learns both that the
# lock is held and what the underlying situation was.
_release_and_verdict() {
    local d="$1"; shift
    if merge_lock_release "$d"; then
        verdict "$@"
    else
        warn "merge lock '$d' could not be released - the reservation is STILL HELD"
        warn "recovery: aitask_merge_task.sh status, then force-release (rmdir '${d}.gc'/h.* '${d}.gc' first if a guard leaked)"
        verdict "RETAINED:$*"
    fi
    exit 0
}

# _acquire_with_wait <lock_dir> <wait_secs> <attempt_fn> [args...] — the long,
# jittered poll (merge_lock.sh delta 4) shared by `begin` and `sync-target`.
# <attempt_fn> is called as `<attempt_fn> <lock_dir> [args...]` and returns 0
# once it holds what it wants. The first attempt is immediate, each sleep is
# clamped to the remaining budget so the last attempt lands at the deadline, and
# one WAITING line marks each poll. Returns 0 on success, 1 when the budget ran
# out; sets _ACQ_WAITED (seconds) either way.
_ACQ_WAITED=0
_acquire_with_wait() {
    local d="$1" wait_secs="$2" fn="$3"; shift 3
    local poll_ms start deadline now remaining delay_ms holder
    poll_ms="$(_seam_poll_ms)"
    start=$(date +%s)
    deadline=$(( start + wait_secs ))
    _ACQ_WAITED=0
    if "$fn" "$d" "$@"; then return 0; fi
    while :; do
        now=$(date +%s)
        remaining=$(( deadline - now ))
        [[ "$remaining" -gt 0 ]] || break
        holder="$(merge_lock_read "$d" task_id)"
        [[ -n "$holder" ]] || holder="unknown"
        progress "WAITING:$holder:$(( now - start ))"
        merge_lock_poll_delay_ms "$poll_ms"
        delay_ms="$_MERGE_LOCK_POLL_DELAY_MS"
        [[ "$delay_ms" -le $(( remaining * 1000 )) ]] || delay_ms=$(( remaining * 1000 ))
        sleep "$(( delay_ms / 1000 )).$(printf '%03d' $(( delay_ms % 1000 )))"
        if "$fn" "$d" "$@"; then
            _ACQ_WAITED=$(( $(date +%s) - start ))
            return 0
        fi
    done
    _ACQ_WAITED=$(( $(date +%s) - start ))
    return 1
}

# _begin_attempt <lock_dir> <task_id> <out_branch> <task_branch> <merge_dir> — one
# acquire attempt, then the same-owner re-entry: a reservation this task and session
# already hold (a repeated begin after a lost response) is ours to resume, not
# a holder to wait on. A different session on the same task id still fails
# merge_lock_authorize and stays busy. _BEGIN_REENTERED tells the two apart: a
# re-entered reservation may cover an earlier merge, so it is never released on
# a refusal that this attempt caused.
_BEGIN_REENTERED=0
# shellcheck disable=SC2329  # invoked indirectly (attempt fn / EXIT trap)
_begin_attempt() {
    local d="$1" task_id="$2"
    merge_lock_acquire "$task_id" "$3" "$4" "merge lock" "${5:-}" && return 0
    merge_lock_authorize "$d" "$task_id" >/dev/null 2>&1 || return 1
    _BEGIN_REENTERED=1
}

# ============================ begin ========================================
cmd_begin() {
    local task_id="${1:-}" out_branch="${2:-}" task_branch="${3:-}"
    shift 3 || usage_err "begin needs <task_id> <output_branch> <task_branch>"
    local wait_secs=0 approval="" in_wt="" in_wt_set=0 merge_dir=""
    local want_src="" want_tgt="" child_token="" n_landing=0 landing=0
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --wait-secs) wait_secs="${2:-0}"; shift 2 ;;
            --approval) approval="${2:-}"; shift 2 ;;
            --expect-source|--expect-target|--child-lock)
                [[ $# -ge 2 && -n "$2" ]] || usage_err "$1 needs a value"
                case "$1" in
                    --expect-source) want_src="$2" ;;
                    --expect-target) want_tgt="$2" ;;
                    *)               child_token="$2" ;;
                esac
                n_landing=$((n_landing + 1)); shift 2 ;;
            --in-worktree)
                [[ $# -ge 2 ]] || usage_err "--in-worktree needs a path"
                in_wt="$2"; in_wt_set=1; shift 2 ;;
            *) usage_err "unknown begin flag: $1" ;;
        esac
    done
    [[ -n "$task_id" && -n "$out_branch" && -n "$task_branch" ]] ||
        usage_err "begin needs <task_id> <output_branch> <task_branch>"
    [[ "$wait_secs" =~ ^[0-9]+$ ]] || usage_err "--wait-secs must be an integer"
    if [[ "$n_landing" -gt 0 ]]; then
        [[ "$n_landing" -eq 3 && -n "$want_src" && -n "$want_tgt" && -n "$child_token" ]] ||
            usage_err "--expect-source, --expect-target and --child-lock go together: all three or none"
        [[ "$in_wt_set" -eq 0 ]] || usage_err "--expect-source cannot be combined with --in-worktree"
        [[ "$want_src" =~ $OID_RE && "$want_tgt" =~ $OID_RE ]] ||
            usage_err "--expect-source and --expect-target need full commit ids"
        [[ "$task_id" =~ ^[0-9]+$ ]] || usage_err "--child-lock needs a parent task id, not '$task_id'"
        merge_lock_is_main . || usage_err "a landing runs in the main checkout"
        landing=1
    fi

    # User-authored refs never reach a command line as literals.
    local b
    for b in "$out_branch" "$task_branch"; do
        if ! [[ "$b" =~ $BRANCH_RE ]] || ! git check-ref-format --branch "$b" >/dev/null 2>&1; then
            verdict "UNSAFE_OUTPUT_BRANCH:$b"; exit 0
        fi
    done

    # Attended Codex only (t2281): merge exactly the revision the user's merge
    # approval bound, into the branch it bound - never whatever the branch name
    # resolves to by the time the merge runs. Asked before the mutex, so a
    # refusal takes no reservation. Outside a Codex tool shell nothing here
    # runs; a refusal is not a verdict (the vocabulary is unchanged for every
    # other agent): it is exit 2 with APPROVAL_REFUSED:<reason> on stderr.
    local approved_rev=""
    if [[ -n "${CODEX_THREAD_ID:-}" ]]; then
        local guard guard_rc=0
        guard="$("$SCRIPT_DIR/aitask_gate.sh" merge-guard "$task_id" "$out_branch" \
            "$task_branch" ${approval:+"$approval"} 2>/dev/null)" || guard_rc=$?
        case "$guard_rc:$guard" in
            0:MERGE:unguarded) ;;
            0:MERGE:approved\|*)
                approved_rev="${guard#MERGE:approved|}"; approved_rev="${approved_rev%%|*}"
                [[ "$approved_rev" =~ ^[0-9a-f]{40,64}$ ]] ||
                    usage_err "APPROVAL_REFUSED:unreadable_guard_answer" ;;
            *)  guard="${guard#MERGE_REFUSED:}"
                usage_err "APPROVAL_REFUSED:${guard:-merge_guard_failed} - the merge was not approved as asked; ask for the merge approval again (aidocs/codeagents/codex_questions.md)" ;;
        esac
        [[ "$landing" -eq 0 || -z "$approved_rev" || "$approved_rev" == "$want_src" ]] ||
            usage_err "APPROVAL_REFUSED:approved_revision_differs - the approval names $approved_rev, the landing $want_src"
    fi

    # Merge in a linked worktree: name it relative to the main checkout, and
    # prove it before the mutex, so a wrong path never takes a reservation.
    if [[ "$in_wt_set" -eq 1 ]]; then
        [[ "$in_wt" =~ $BRANCH_RE && "$in_wt" != /* && "/$in_wt/" != */../* ]] ||
            usage_err "--in-worktree: unsafe path '$in_wt' (repo-relative, no '..')"
        merge_dir="$(_proven_worktree "$out_branch")" && [[ "$merge_dir" -ef "$in_wt" ]] ||
            usage_err "--in-worktree: '$in_wt' is not a usable worktree of '$out_branch'"
    fi

    # The release capability must exist at ACQUIRE time, or we hand out a
    # reservation whose owner can never be proven.
    _anchor_or_refuse >/dev/null || { verdict "NO_SESSION_ANCHOR"; exit 0; }

    local dir waited=0
    dir="$(merge_lock_dir)" || infra "could not resolve the merge lock dir"

    if _seam_lock_disabled; then
        :
    else
        local holder
        if ! _acquire_with_wait "$dir" "$wait_secs" _begin_attempt \
                "$task_id" "$out_branch" "$task_branch" "$merge_dir"; then
            waited="$_ACQ_WAITED"
            holder="$(merge_lock_read "$dir" task_id)"
            [[ -n "$holder" ]] || holder="unknown"
            verdict "BUSY:$holder:$waited"; exit 0
        fi
    fi

    if [[ "$landing" -eq 1 ]]; then
        # A landing takes a reservation of its own. One this parent already holds
        # may belong to a newer run, so it is neither used nor released.
        [[ "$_BEGIN_REENTERED" -eq 0 ]] ||
            usage_err "t$task_id already holds the merge reservation - it is STILL HELD; finish or abort it before landing"
        # Whose landing is this? Asked first, before anything is read or touched.
        local child_dir
        if ! child_dir="$(ait_lock_dir "child_$task_id")" ||
           [[ "$(merge_lock_read "$child_dir" owner)" != "$child_token" ]]; then
            _release_and_verdict "$dir" "CHILD_LOCK_LOST"
        fi
    fi
    if [[ "$_BEGIN_REENTERED" -eq 1 ]]; then
        # Recovery acts on what the reservation RECORDS, so a re-entry may not
        # merge anywhere else. A merge in a linked worktree, and an old record
        # that does not name its checkout, must also repeat the recorded branches:
        # cleanup deletes the recorded source only.
        # Proven in a subshell: where this begin merges is decided below.
        { _recorded_tree "$dir" && ( _enter_recorded_dir "$dir" ); } ||
            usage_err "the reservation record in $dir does not prove which checkout its merge ran in (merge_mode / merge_dir) - nothing was merged, and it is STILL HELD"
        local want="$merge_dir" rec_out rec_src
        [[ -n "$want" ]] || want="$(merge_lock_own_tree)"
        rec_out="$(merge_lock_read "$dir" output_branch)"
        rec_src="$(merge_lock_read "$dir" task_branch)"
        if [[ "$_MERGE_LOCK_MODE" == "legacy" ]]; then
            [[ -z "$merge_dir" ]] ||
                usage_err "this task already holds the reservation for a merge in the main checkout - it is STILL HELD; finish or abort it first"
        elif [[ "$_MERGE_LOCK_TREE" != "$want" ]]; then
            usage_err "this task already holds the reservation for a merge in '$_MERGE_LOCK_TREE' - it is STILL HELD; finish or abort it first"
        fi
        if [[ "$_MERGE_LOCK_MODE" != "root" && ( "$rec_out" != "$out_branch" || "$rec_src" != "$task_branch" ) ]]; then
            usage_err "this task already holds the reservation for merging '${rec_src:-an unrecorded branch}' into '$rec_out', not '$task_branch' into '$out_branch' - it is STILL HELD; finish or abort it first"
        fi
        # The reservation decides how to merge, not this call's flags: a repeat
        # without --in-worktree continues the same linked merge.
        if [[ "$_MERGE_LOCK_MODE" == "linked" ]]; then merge_dir="$_MERGE_LOCK_TREE"; fi
    fi
    # The wait above can last minutes: prove the worktree again, now that nobody
    # else can start a merge.
    if ! _enter_merge_dir "$merge_dir" "$out_branch"; then
        if [[ "$_BEGIN_REENTERED" -eq 1 ]]; then
            usage_err "the merge worktree '${in_wt:-$merge_dir}' changed - nothing was merged, and the reservation is STILL HELD"
        fi
        _release_and_verdict "$dir" "PREFLIGHT_CHECKOUT_FAILED:merge worktree changed while waiting: $in_wt"
    fi

    # ---- critical section, in order ----
    if _merge_head_present; then
        _release_and_verdict "$dir" "STALE_MERGE_RESIDUE"
    fi
    local dirty; dirty="$(_tree_dirty_tracked)"
    if [[ "$dirty" -gt 0 ]]; then
        _release_and_verdict "$dir" "DIRTY_TREE:$dirty"
    fi
    if ! git rev-parse --verify --quiet "refs/heads/$out_branch" >/dev/null; then
        _release_and_verdict "$dir" "PREFLIGHT_MISSING:$out_branch"
    fi
    # Foreign-worktree check: the repo root is itself listed, so reject ONLY
    # when the holding path differs from the tree we operate in.
    local here foreign
    here="$(git rev-parse --show-toplevel)"
    foreign="$(git worktree list --porcelain | awk -v br="refs/heads/$out_branch" '
        /^worktree /  { p=substr($0,10) }
        /^branch /    { if (substr($0,8)==br) print p }' | head -n1)"
    if [[ -n "$foreign" && "$foreign" != "$here" ]]; then
        _release_and_verdict "$dir" "PREFLIGHT_FOREIGN_WORKTREE:$foreign"
    fi

    if [[ "$landing" -eq 1 ]]; then
        _refuse_moved "$dir" "$task_branch" "$want_src" "$out_branch" "$want_tgt"
        git merge-base --is-ancestor "$want_tgt" "$want_src" 2>/dev/null ||
            _release_and_verdict "$dir" "NOT_FAST_FORWARD"
    fi

    # These are PRE-MERGE refusals, so they RELEASE - and must therefore not be
    # reported as MERGE_FAILED, whose contract is that the reservation is
    # RETAINED. A caller told MERGE_FAILED runs the held-lock recovery path
    # (abort / force-release) against a lock that is already free.
    # A linked worktree is never switched: its HEAD is checked below instead.
    local co_out="" co_rc=0
    if [[ "$landing" -eq 1 ]]; then
        co_out="$(git checkout --no-overwrite-ignore "$out_branch" -- 2>&1)" || co_rc=$?
    elif [[ -z "$merge_dir" ]]; then
        co_out="$(git checkout "$out_branch" -- 2>&1)" || co_rc=$?
    fi
    if [[ "$co_rc" -ne 0 ]]; then
        _release_and_verdict "$dir" \
            "PREFLIGHT_CHECKOUT_FAILED:$(printf '%s' "$co_out" | tr '\n' ' ' | cut -c1-200)"
    fi
    _refuse_other_head "$dir" "$out_branch"

    _seam_run_hook

    # The last look before the merge, for the two kinds that check local files.
    local in_rev=""
    if [[ "$landing" -eq 1 ]]; then
        # Nothing keeps other sessions from committing to either branch or from
        # switching this checkout, and the steps above took time. All of it is compared
        # before the files, whose answer is about this HEAD, and again after them.
        _refuse_moved "$dir" "$task_branch" "$want_src" "$out_branch" "$want_tgt"
        _refuse_other_head "$dir" "$out_branch"
        _refuse_overwrite "$dir" "$want_src"
        _refuse_moved "$dir" "$task_branch" "$want_src" "$out_branch" "$want_tgt"
        _refuse_other_head "$dir" "$out_branch"
    elif [[ -n "$merge_dir" ]]; then
        # What is checked here must be what git merges below, although other sessions
        # can commit in between. The incoming commit is resolved once and used for both;
        # the next sync brings what came later. The merge itself starts from HEAD, so a
        # HEAD that moved during the check is refused.
        local base_rev; base_rev="$(git rev-parse --verify --quiet 'HEAD^{commit}' || true)"
        in_rev="${approved_rev:-$(_branch_tip "$task_branch")}"
        # The result of a real merge, conflicts included: exit 1 still names a tree. Both
        # sides are named as in the merge below, because a file that is in the way of a
        # directory is written as <path>~<that name>.
        local merged_tree merged_rc=0
        merged_tree="$(git merge-tree --write-tree HEAD "$in_rev" 2>/dev/null)" ||
            merged_rc=$?
        merged_tree="${merged_tree%%$'\n'*}"
        [[ "$merged_rc" -le 1 && "$merged_tree" =~ $OID_RE ]] || merged_tree=""
        _refuse_overwrite "$dir" "$merged_tree"
        _refuse_other_head "$dir" "$out_branch"
        [[ "$(_branch_tip "$out_branch")" == "$base_rev" ]] ||
            _release_and_verdict "$dir" "WOULD_OVERWRITE:(not checked - $out_branch got a new commit during the check)"
    fi

    # From here the lock is RETAINED on every outcome - that retention is what
    # keeps a conflict-parked tree reserved.
    local merge_out merge_rc=0
    if [[ "$landing" -eq 1 ]]; then
        merge_out="$(git merge --ff-only --no-overwrite-ignore "$want_src" 2>&1)" || merge_rc=$?
        if [[ "$merge_rc" -eq 0 && "$(_branch_tip "$out_branch")" != "$want_src" ]]; then
            merge_rc=1
            merge_out="$out_branch is not at $want_src after the merge: $merge_out"
        fi
    elif [[ -n "${in_rev:-$approved_rev}" ]]; then
        merge_out="$(git merge -m "Merge branch '$task_branch' into $out_branch" \
            "${in_rev:-$approved_rev}" 2>&1)" || merge_rc=$?
    elif ! merge_lock_is_main .; then
        # A linked worktree that --in-worktree did not name. The full ref: git prefers
        # a tag over a branch of the same short name.
        merge_out="$(git merge -m "Merge branch '$task_branch' into $out_branch" \
            "refs/heads/$task_branch" 2>&1)" || merge_rc=$?
    else
        merge_out="$(git merge "$task_branch" 2>&1)" || merge_rc=$?
    fi
    if [[ "$merge_rc" -eq 0 ]]; then
        verdict "MERGE_OK:$(git rev-parse HEAD)"; exit 0
    fi
    local unmerged; unmerged="$(_unmerged_paths | paste -sd, - || true)"
    if [[ -n "$unmerged" ]]; then
        verdict "MERGE_CONFLICT:$unmerged"; exit 0
    fi
    verdict "MERGE_FAILED:$(printf '%s' "$merge_out" | tr '\n' ' ' | cut -c1-200)"
    exit 0
}

# ============================ sync-target ==================================
# sync-target <task_id> <output_branch> [--wait-secs N] - fast-forward the local
# merge target to its remote tip UNDER the merge mutex, for the POSTIMPL
# "Sync now" branch of merge-target-sync.md. Never checks anything out.
#
# The remote tip is fetched BEFORE the mutex, into a run-private ref, and every
# later comparison and the update itself use that bound commit:
#   - never the shared refs/remotes/origin/<b>: a narrowed remote.origin.fetch
#     mapping leaves it stale after a successful fetch, and a concurrent fetch
#     can move it between two commands;
#   - --refmap= disables git's opportunistic remote-tracking update and
#     --no-write-fetch-head (git >= 2.29) leaves FETCH_HEAD alone, so the fetch
#     writes ONLY the private ref. An older git rejects the flag and the verb
#     fails closed as SYNC_FETCH_FAILED - unavailable, never unscoped.
# A non-checked-out branch is moved by a local fetch from ".", which is
# fast-forward-only (no "+") and keeps git's own branch-in-use check: a linked
# worktree paused mid-rebase of <b> shows as detached in `git worktree list`, so
# PREFLIGHT_FOREIGN_WORKTREE misses it, but git still refuses. Never update-ref.
#
# The verb ALWAYS releases its reservation (RETAINED:<v> only when the release
# itself fails), and never re-enters one: a reservation this task and session
# already hold belongs to a `begin`, and releasing it would free a held merge.
_SYNC_SELF=0
# shellcheck disable=SC2329  # invoked indirectly (attempt fn / EXIT trap)
_sync_attempt() {
    local d="$1" task_id="$2" out_branch="$3"
    if [[ -e "$d" ]] && merge_lock_authorize "$d" "$task_id" >/dev/null 2>&1; then
        _SYNC_SELF=1
        return 0
    fi
    merge_lock_acquire "$task_id" "$out_branch" "" "merge lock (sync-target)"
}

_SYNC_RUN_REF=""
# shellcheck disable=SC2329  # invoked indirectly (attempt fn / EXIT trap)
_sync_drop_run_ref() {
    [[ -n "$_SYNC_RUN_REF" ]] || return 0
    git update-ref -d "$_SYNC_RUN_REF" >/dev/null 2>&1 || true
}

_one_line() { printf '%s' "$1" | tr '\n' ' ' | cut -c1-200; }

cmd_sync_target() {
    local task_id="${1:-}" out_branch="${2:-}"
    shift 2 || usage_err "sync-target needs <task_id> <output_branch>"
    local wait_secs=0
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --wait-secs) wait_secs="${2:-0}"; shift 2 ;;
            *) usage_err "unknown sync-target flag: $1" ;;
        esac
    done
    [[ -n "$task_id" && -n "$out_branch" ]] ||
        usage_err "sync-target needs <task_id> <output_branch>"
    [[ "$wait_secs" =~ ^[0-9]+$ ]] || usage_err "--wait-secs must be an integer"
    [[ "$task_id" =~ ^[A-Za-z0-9_]+$ ]] || usage_err "sync-target: bad task id: $task_id"

    if ! [[ "$out_branch" =~ $BRANCH_RE ]] ||
            ! git check-ref-format --branch "$out_branch" >/dev/null 2>&1; then
        verdict "UNSAFE_OUTPUT_BRANCH:$out_branch"; exit 0
    fi
    _anchor_or_refuse >/dev/null || { verdict "NO_SESSION_ANCHOR"; exit 0; }

    local dir
    dir="$(merge_lock_dir)" || infra "could not resolve the merge lock dir"
    # Cheap early answer; _sync_attempt re-checks on every poll.
    if [[ -e "$dir" ]] && merge_lock_authorize "$dir" "$task_id" >/dev/null 2>&1; then
        verdict "SYNC_HELD_BY_SELF"; exit 0
    fi

    # ---- pre-lock fetch into a run-private ref ----
    local py
    py="$(resolve_python)"
    if [[ -z "$py" ]] ||
            ! "$py" -c 'import sys; sys.exit(sys.version_info < (3, 8))' >/dev/null 2>&1; then
        verdict "SYNC_FETCH_FAILED:no_python"; exit 0
    fi
    _SYNC_RUN_REF="refs/aitask-sync/${task_id}-$$-$(date +%s)-$RANDOM"
    trap _sync_drop_run_ref EXIT
    local fetch_rc=0
    "$py" "$SCRIPT_DIR/lib/bounded_run.py" --timeout 10 --noninteractive -- \
        git fetch --quiet --no-tags --refmap= --no-write-fetch-head \
            origin "refs/heads/$out_branch:$_SYNC_RUN_REF" >&2 || fetch_rc=$?
    if [[ "$fetch_rc" -ne 0 ]]; then
        # Includes a remote with no such branch: git exits 128 ("couldn't find
        # remote ref"), so that case never reaches the private ref.
        verdict "SYNC_FETCH_FAILED:$fetch_rc"; exit 0
    fi
    local target
    target="$(git rev-parse --verify --quiet "${_SYNC_RUN_REF}^{commit}" 2>/dev/null || true)"
    if [[ -z "$target" ]]; then
        # Defensive: a fetch that reported success yet left no usable commit.
        # No known git path produces it; fail closed rather than read any
        # shared ref in its place.
        verdict "SYNC_NO_REMOTE_REF:$out_branch"; exit 0
    fi

    # ---- the mutex: plain acquire, no same-owner re-entry ----
    if ! _seam_lock_disabled; then
        local holder
        if ! _acquire_with_wait "$dir" "$wait_secs" _sync_attempt "$task_id" "$out_branch"; then
            holder="$(merge_lock_read "$dir" task_id)"
            [[ -n "$holder" ]] || holder="unknown"
            verdict "BUSY:$holder:$_ACQ_WAITED"; exit 0
        fi
        if [[ "$_SYNC_SELF" -eq 1 ]]; then
            verdict "SYNC_HELD_BY_SELF"; exit 0
        fi
    fi

    # ---- critical section ----
    if _merge_head_present; then
        _release_and_verdict "$dir" "STALE_MERGE_RESIDUE"
    fi
    if ! git rev-parse --verify --quiet "refs/heads/$out_branch" >/dev/null; then
        _release_and_verdict "$dir" "PREFLIGHT_MISSING:$out_branch"
    fi
    local here foreign
    here="$(git rev-parse --show-toplevel)"
    foreign="$(git worktree list --porcelain | awk -v br="refs/heads/$out_branch" '
        /^worktree /  { p=substr($0,10) }
        /^branch /    { if (substr($0,8)==br) print p }' | head -n1)"
    if [[ -n "$foreign" && "$foreign" != "$here" ]]; then
        _release_and_verdict "$dir" "PREFLIGHT_FOREIGN_WORKTREE:$foreign"
    fi

    local old
    old="$(git rev-parse --verify --quiet "refs/heads/$out_branch^{commit}")"
    if [[ "$old" == "$target" ]] || git merge-base --is-ancestor "$target" "$old"; then
        _release_and_verdict "$dir" "SYNC_UP_TO_DATE:$old"
    fi
    if ! git merge-base --is-ancestor "$old" "$target"; then
        _release_and_verdict "$dir" "SYNC_DIVERGED:$old:$target"
    fi

    local out rc=0
    if [[ "$(_head_branch)" == "$out_branch" ]]; then
        local dirty; dirty="$(_tree_dirty_tracked)"
        if [[ "$dirty" -gt 0 ]]; then
            _release_and_verdict "$dir" "DIRTY_TREE:$dirty"
        fi
        out="$(git merge --ff-only --quiet "$target" 2>&1)" || rc=$?
    else
        out="$(git fetch --quiet --no-tags --refmap= --no-write-fetch-head \
            . "$_SYNC_RUN_REF:refs/heads/$out_branch" 2>&1)" || rc=$?
    fi
    if [[ "$rc" -ne 0 ]]; then
        _release_and_verdict "$dir" "SYNC_FAILED:$(_one_line "$out")"
    fi
    local now_at
    now_at="$(git rev-parse --verify --quiet "refs/heads/$out_branch^{commit}" || true)"
    if [[ "$now_at" != "$target" ]]; then
        _release_and_verdict "$dir" "SYNC_FAILED:ref not at target (${now_at:-missing})"
    fi
    _release_and_verdict "$dir" "SYNCED:$old:$target"
}

# ============================ finish =======================================
cmd_finish() {
    local task_id="${1:-}"
    [[ -n "$task_id" ]] || usage_err "finish needs <task_id>"
    local dir; dir="$(merge_lock_dir)" || infra "could not resolve the merge lock dir"
    [[ -e "$dir" ]] || { verdict "NOT_HELD"; exit 0; }
    local why
    if ! why="$(merge_lock_authorize "$dir" "$task_id")"; then
        verdict "$why"; exit 0
    fi
    if merge_lock_release "$dir"; then verdict "RELEASED"; else verdict "RETAINED:release_failed"; fi
    exit 0
}

# ============================ abort ========================================
cmd_abort() {
    local task_id="${1:-}"
    [[ -n "$task_id" ]] || usage_err "abort needs <task_id>"
    local dir; dir="$(merge_lock_dir)" || infra "could not resolve the merge lock dir"
    [[ -e "$dir" ]] || { verdict "NOT_HELD"; exit 0; }
    local why
    if ! why="$(merge_lock_authorize "$dir" "$task_id")"; then
        verdict "$why"; exit 0
    fi

    local out_branch; out_branch="$(merge_lock_read "$dir" output_branch)"
    if ! _enter_recorded_dir "$dir"; then
        verdict "ABORT_FAILED:merge worktree unusable: $(merge_lock_read "$dir" merge_dir)"; exit 0
    fi
    # Branch on the OBSERVED state: `git merge` fails BEFORE creating MERGE_HEAD
    # for a whole class of errors, and `git merge --abort` on that state exits
    # non-zero - on a path whose only job is to release, that would strand the
    # reservation permanently.
    if _merge_head_present; then
        git merge --abort >/dev/null 2>&1 || true
        # Verify AFTER the action; never infer state from an exit status.
        if _merge_head_present || [[ "$(_tree_dirty_tracked)" -gt 0 ]] ||
           { [[ -n "$out_branch" ]] && [[ "$(_head_branch)" != "$out_branch" ]]; }; then
            verdict "ABORT_FAILED:merge --abort did not reach a clean state"; exit 0
        fi
        _release_and_verdict "$dir" "ABORTED"
    fi
    if [[ -n "$(_unmerged_paths)" ]]; then
        verdict "ABORT_UNSAFE:unmerged_index_no_merge_head:--reset-hard"; exit 0
    fi
    if [[ "$(_tree_dirty_tracked)" -gt 0 ]]; then
        verdict "ABORT_UNSAFE:dirty_tree:--reset-hard"; exit 0
    fi
    if [[ -z "$(_head_branch)" ]]; then
        verdict "ABORT_UNSAFE:detached_head:--reset-hard"; exit 0
    fi
    _release_and_verdict "$dir" "RELEASED_NO_MERGE"
}

# ============================ cleanup ======================================
cmd_cleanup() {
    local task_id="${1:-}" task_name="${2:-}"
    shift 2 2>/dev/null || usage_err "cleanup needs <task_id> <task_name>"
    local complete=0 ref=""
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --task-complete) complete=1; shift ;;
            --branch)
                # A merged branch that is not aitask/<task_name> (a parent's
                # integration branch, after its final merge).
                ref="${2:-}"
                if ! [[ "$ref" =~ $BRANCH_RE ]] || ! git check-ref-format --branch "$ref" >/dev/null 2>&1; then
                    usage_err "cleanup: invalid --branch '$ref'"
                fi
                shift 2 ;;
            *) shift ;;                      # legacy positional path: ignored
        esac
    done
    [[ -n "$task_id" && -n "$task_name" ]] || usage_err "cleanup needs <task_id> <task_name>"

    local dir; dir="$(merge_lock_dir)" || infra "could not resolve the merge lock dir"
    [[ -e "$dir" ]] || { verdict "NOT_HELD"; exit 0; }
    local why
    if ! why="$(merge_lock_authorize "$dir" "$task_id")"; then
        verdict "$why"; exit 0
    fi
    # Completion is REQUIRED, not assumed: deleting aitask/<task_name> on a path
    # that leaves the task in-flight destroys the branch its resume must merge.
    if [[ "$complete" -ne 1 ]]; then
        verdict "CLEANUP_REQUIRES_COMPLETION"; exit 0
    fi
    local recorded; recorded="$(merge_lock_read "$dir" task_branch)"
    if [[ -n "$ref" ]]; then
        # An explicit branch must be exactly the recorded one; an absent record
        # proves nothing.
        if [[ "$recorded" != "$ref" ]]; then
            verdict "TARGET_MISMATCH:${recorded:-none}"; exit 0
        fi
    elif [[ -n "$recorded" && "$recorded" != "aitask/$task_name" ]]; then
        verdict "TARGET_MISMATCH:$recorded"; exit 0
    fi
    # Which tree was merged into decides what is checked before the delete, so a
    # record that does not say it removes nothing.
    # The checkout is proven in a subshell: the removal itself starts from here.
    if ! _recorded_tree "$dir" || ! ( _enter_recorded_dir "$dir" ); then
        warn "aitask_merge_task: cleanup: the reservation record in $dir does not prove which checkout the merge ran in - nothing was removed"
        verdict "CLEANED_PARTIAL:cleanup_did_not_run"; exit 0
    fi
    local -a rm_args=(--strict)
    [[ -z "$ref" ]] || rm_args+=(--branch "$ref")
    # Merged in a linked worktree: the main checkout's HEAD does not contain the
    # work, so the delete is checked against the branch it was merged into.
    # The source is always named too: then only the worktree git has registered for
    # that branch is removed, never whatever else sits at aiwork/<task_name>.
    if [[ "$_MERGE_LOCK_MODE" == "linked" ]]; then
        [[ -n "$recorded" ]] || { verdict "TARGET_MISMATCH:none"; exit 0; }
        [[ -n "$ref" ]] || rm_args+=(--branch "$recorded")
        rm_args+=(--merged-into "$(merge_lock_read "$dir" output_branch)")
    fi

    # A parent's integration branch can get a commit after its landing. The worktree
    # it was made in stays until somebody has decided where that work belongs.
    if [[ -n "$ref" ]]; then
        local left; left="$(_unlanded_commits "$ref" "$(merge_lock_read "$dir" output_branch)")"
        [[ "$left" == 0 ]] || { verdict "CLEANUP_UNLANDED_COMMITS:$left"; exit 0; }
    fi

    verdict "$(_teardown "$task_name" "${rm_args[@]}")"; exit 0
}

# _teardown <task_name> <remove options...> — remove the worktree and its branch,
# and print CLEANED or CLEANED_PARTIAL:<what is left>.
#
# Delegates to the canonical classifier/teardown (t1548). It resolves the
# worktree from its own git record, so a MOVED worktree is torn down rather
# than silently missed - which is why no worktree path is accepted here.
# It never runs `git worktree prune` and never uses `git branch -D`.
_teardown() {
    local out rc=0 n last remains
    out="$("$SCRIPT_DIR/aitask_task_worktree.sh" remove "$@" 2>/dev/null)" || rc=$?
    n="$(printf '%s' "$out" | grep -c . || true)"
    if [[ "$rc" -gt 1 || "$n" -ne 3 ]]; then
        # exit 2/3 print NOTHING to stdout: the cleanup did not run. Never
        # report that as success.
        printf 'CLEANED_PARTIAL:cleanup_did_not_run'; return 0
    fi
    last="$(printf '%s\n' "$out" | tail -n1)"
    if [[ "$rc" -eq 0 && "$last" == "CLEAN" ]]; then
        printf 'CLEANED'; return 0
    fi
    remains="$(printf '%s\n' "$out" | grep -E '^(WORKTREE_KEPT|BRANCH_KEPT)' | awk '{print $1"="$2}' | paste -sd, - || true)"
    [[ -n "$remains" ]] || remains="$last"
    printf 'CLEANED_PARTIAL:%s' "$remains"
}

# ============================ recover-cleanup ==============================
# recover-cleanup <parent_id> <parent_name> --branch <ref> --landed <sha>
#                 --target <branch> [--wait-secs N]
#
# Remove a parent's integration worktree and branch after its work has landed,
# from ANY session: `cleanup` needs the reservation of the landing itself, and that
# died with its session. It takes a reservation of its own (never one that is
# held), removes nothing unless <target> contains <sha> and everything on <ref>,
# and ALWAYS releases. A worktree or branch that is already gone is fine.
# shellcheck disable=SC2329  # invoked indirectly (attempt fn)
_recover_attempt() { merge_lock_acquire "$2" "$3" "$4" "merge lock (recover-cleanup)"; }

cmd_recover_cleanup() {
    local task_id="${1:-}" task_name="${2:-}"
    shift 2 2>/dev/null || usage_err "recover-cleanup needs <parent_id> <parent_name>"
    local ref="" landed="" target="" wait_secs=0 b
    while [[ $# -gt 0 ]]; do
        [[ $# -ge 2 ]] || usage_err "recover-cleanup: $1 needs a value"
        case "$1" in
            --branch)    ref="$2" ;;
            --landed)    landed="$2" ;;
            --target)    target="$2" ;;
            --wait-secs) wait_secs="$2" ;;
            *) usage_err "unknown recover-cleanup flag: $1" ;;
        esac
        shift 2
    done
    [[ "$task_id" =~ ^[0-9]+$ ]] || usage_err "recover-cleanup: '$task_id' is not a parent task id"
    [[ "$task_name" =~ ^[A-Za-z0-9_.-]+$ ]] || usage_err "recover-cleanup: bad task name '$task_name'"
    [[ "$landed" =~ $OID_RE ]] || usage_err "recover-cleanup: --landed needs a full commit id"
    [[ "$wait_secs" =~ ^[0-9]+$ ]] || usage_err "--wait-secs must be an integer"
    for b in "$ref" "$target"; do
        if ! [[ "$b" =~ $BRANCH_RE ]] || ! git check-ref-format --branch "$b" >/dev/null 2>&1; then
            usage_err "recover-cleanup: --branch and --target need valid branch names"
        fi
    done
    merge_lock_is_main . || usage_err "recover-cleanup runs in the main checkout"
    _anchor_or_refuse >/dev/null || { verdict "NO_SESSION_ANCHOR"; exit 0; }

    local dir holder
    dir="$(merge_lock_dir)" || infra "could not resolve the merge lock dir"
    if ! _acquire_with_wait "$dir" "$wait_secs" _recover_attempt "$task_id" "$target" "$ref"; then
        holder="$(merge_lock_read "$dir" task_id)"
        verdict "BUSY:${holder:-unknown}:$_ACQ_WAITED"; exit 0
    fi

    local left; left="$(_unlanded_commits "$ref" "$target")"
    if ! git merge-base --is-ancestor "$landed" "refs/heads/$target" 2>/dev/null; then
        [[ "$left" != 0 ]] || left="unknown"
        _release_and_verdict "$dir" "CLEANUP_UNLANDED_COMMITS:$left"
    fi
    [[ "$left" == 0 ]] || _release_and_verdict "$dir" "CLEANUP_UNLANDED_COMMITS:$left"
    _release_and_verdict "$dir" "$(_teardown "$task_name" --strict --branch "$ref" --merged-into "$target")"
}

# ============================ status =======================================
cmd_status() {
    local dir; dir="$(merge_lock_dir)" || infra "could not resolve the merge lock dir"
    if [[ ! -e "$dir" ]]; then
        if [[ -e "${dir}.gc" ]]; then
            verdict "FREE_GUARD_PRESENT:${dir}.gc"
        else
            verdict "FREE"
        fi
        exit 0
    fi
    local holder pid live
    holder="$(merge_lock_read "$dir" task_id)"
    pid="$(merge_lock_read "$dir" pid)"; [[ -n "$pid" ]] || pid="-"
    live="$(merge_lock_liveness "$dir")"
    if [[ -z "$holder" ]]; then
        # Never matchable by finish and never auto-reclaimed: its own state.
        verdict "HOLDER_INCOMPLETE:$pid|$live"
    else
        verdict "HELD:$holder|$pid|$live|$(merge_lock_read "$dir" output_branch)|$(merge_lock_read "$dir" acquired_at)"
    fi
    [[ -e "${dir}.gc" ]] && progress "guard present: ${dir}.gc (if no reclaim is running: rmdir '${dir}.gc'/h.* '${dir}.gc')"
    exit 0
}

# ========================= force-release ===================================
_FR_VERDICT=""
_FR_READ1=""
_FR_REMEDY=""
_FR_EXPECT=""

# Snapshot of exactly the fields the dry-run prints.
_fr_snapshot() {
    local d="$1"
    printf '%s|%s|%s|%s|%s|%s|%s|%s' \
        "$(merge_lock_read "$d" task_id)" \
        "$(merge_lock_read "$d" pid)" \
        "$(merge_lock_read "$d" anchor_token)" \
        "$(merge_lock_read "$d" anchor_kind)" \
        "$(merge_lock_read "$d" acquired_at)" \
        "$(merge_lock_read "$d" merge_mode)" \
        "$(merge_lock_read "$d" merge_dir)" \
        "$(merge_lock_liveness "$d")"
}

# shellcheck disable=SC2329  # invoked indirectly via stale_lock_guard_critical
# _digest <string> — a short, opaque, shell-safe holder token. Hex only, so the
# documented --expect command needs no quoting decisions from the human.
_digest() {
    local out
    if command -v sha256sum >/dev/null 2>&1; then
        out="$(printf '%s' "$1" | sha256sum | cut -c1-16)"
    elif command -v shasum >/dev/null 2>&1; then
        out="$(printf '%s' "$1" | shasum -a 256 | cut -c1-16)"
    else
        out="$(printf '%s' "$1" | cksum | tr -cd '0-9')"
    fi
    printf '%s' "$out"
}

# shellcheck disable=SC2329  # invoked indirectly via stale_lock_guard_critical
_fr_delete() { _stale_lock_rm_verified "$1"; }

# Runs UNDER the .gc guard: revalidate -> repair -> verify -> delete. Nothing
# here may assume the dry-run's observation is still true.
# shellcheck disable=SC2329  # invoked indirectly via stale_lock_guarded_section
_fr_guarded() {
    local d="$1" read2 live holder
    _seam_force_hook AIT_MERGE_FORCE_HOOK_INGUARD
    if [[ ! -e "$d" ]]; then _FR_VERDICT="NOT_HELD"; return 0; fi
    read2="$(_fr_snapshot "$d")"
    holder="$(merge_lock_read "$d" task_id)"; [[ -n "$holder" ]] || holder="-"
    live="$(merge_lock_liveness "$d")"

    if [[ "$read2" != "$_FR_READ1" ]]; then
        _FR_VERDICT="HOLDER_CHANGED:$holder"; return 0
    fi
    if [[ -n "$_FR_EXPECT" && "$_FR_EXPECT" != "$(_digest "$read2")" ]]; then
        _FR_VERDICT="HOLDER_CHANGED:$holder"; return 0
    fi
    if [[ "$live" == "alive" ]]; then
        _FR_VERDICT="REFUSED_LIVE_HOLDER:$holder:$(merge_lock_read "$d" pid)"; return 0
    fi

    # Repair only the tree the merge ran in, proven again under the guard. A
    # directory that is gone leaves nothing to repair; one that is something
    # else now holds somebody's work, so nothing there is reset.
    local enter_rc=0
    _enter_recorded_dir "$d" || enter_rc=$?
    if [[ "$enter_rc" -eq 2 ]]; then
        _FR_VERDICT="RECOVERY_FAILED:merge worktree is not the recorded one: $(merge_lock_read "$d" merge_dir)"
        return 0
    elif [[ "$enter_rc" -eq 3 ]]; then
        _FR_VERDICT="RECOVERY_FAILED:the reservation record does not prove which tree the merge ran in: $d"
        return 0
    fi

    # Two distinct remedies; a mismatched flag is REFUSED, never attempted.
    if [[ "$enter_rc" -eq 4 ]]; then
        warn "force-release: the reservation records no merge - no tree is touched"
    elif [[ "$enter_rc" -eq 1 ]]; then
        warn "force-release: the merge worktree $(merge_lock_read "$d" merge_dir) no longer exists - no tree is touched"
    elif _merge_head_present; then
        if [[ "$_FR_REMEDY" != "--abort-merge" ]]; then
            _FR_VERDICT="RESIDUE_PRESENT:merge_head:--abort-merge"; return 0
        fi
        git merge --abort >/dev/null 2>&1 || true
        if _merge_head_present || [[ "$(_tree_dirty_tracked)" -gt 0 ]] || [[ -z "$(_head_branch)" ]]; then
            _FR_VERDICT="RECOVERY_FAILED:tree not clean after merge --abort"; return 0
        fi
    elif [[ -n "$(_unmerged_paths)" ]] || [[ "$(_tree_dirty_tracked)" -gt 0 ]]; then
        if [[ "$_FR_REMEDY" == "--abort-merge" ]]; then
            _FR_VERDICT="WRONG_REMEDY:no_merge_head"; return 0
        fi
        if [[ "$_FR_REMEDY" != "--reset-hard" ]]; then
            _FR_VERDICT="RESIDUE_PRESENT:unmerged_index_no_merge_head:--reset-hard"; return 0
        fi
        warn "force-release: discarding the following working-tree state:"
        git status --porcelain >&2 || true
        git reset --hard HEAD >/dev/null 2>&1 || true
        if [[ "$(_tree_dirty_tracked)" -gt 0 ]] || [[ -z "$(_head_branch)" ]]; then
            _FR_VERDICT="RECOVERY_FAILED:tree not clean after reset --hard"; return 0
        fi
    elif [[ "$_FR_REMEDY" == "--abort-merge" ]]; then
        _FR_VERDICT="WRONG_REMEDY:no_merge_head"; return 0
    fi

    # Destroy LAST, and masked: an interrupt between "lock removed" and "guard
    # released" is the one ordering that strands a guard over no lock.
    if stale_lock_guard_critical _fr_delete "$d"; then
        _FR_VERDICT="FORCE_RELEASED:$holder"
    else
        _FR_VERDICT="RECOVERY_FAILED:could not remove $d"
    fi
    return 0
}

cmd_force_release() {
    local yes=0
    _FR_REMEDY=""; _FR_EXPECT=""
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --abort-merge|--reset-hard) _FR_REMEDY="$1"; shift ;;
            --yes)    yes=1; shift ;;
            --expect) _FR_EXPECT="${2:-}"; shift 2 ;;
            *) usage_err "unknown force-release flag: $1" ;;
        esac
    done
    local dir; dir="$(merge_lock_dir)" || infra "could not resolve the merge lock dir"
    if [[ ! -e "$dir" ]]; then verdict "NOT_HELD"; exit 0; fi

    # Read 1: the inspected snapshot, taken BEFORE the guard - exactly what the
    # dry-run prints, and what the guarded re-read is compared against.
    _FR_READ1="$(_fr_snapshot "$dir")"

    if [[ "$yes" -ne 1 ]]; then
        # Destructive-step preflight: resolved target + blast radius, first.
        progress "force-release DRY RUN (nothing will be touched)"
        progress "  lock dir : $dir"
        progress "  holder   : $(merge_lock_read "$dir" task_id)"
        progress "  anchor   : pid=$(merge_lock_read "$dir" pid) liveness=$(merge_lock_liveness "$dir")"
        progress "  acquired : $(merge_lock_read "$dir" acquired_at)"
        local here enter_rc=0
        here="$(pwd)"
        _enter_recorded_dir "$dir" || enter_rc=$?
        case "$enter_rc" in
            3) progress "  merge dir: UNKNOWN - the record is damaged, or is an old one that proves nothing from this checkout" ;;
            4) progress "  merge dir: none recorded" ;;
            *) progress "  merge dir: ${_MERGE_LOCK_TREE:-$here} ($([[ "$_MERGE_LOCK_MODE" == linked ]] && echo "a linked worktree" || echo "the main checkout"))" ;;
        esac
        if [[ "$enter_rc" -eq 3 ]]; then
            progress "  residue  : UNKNOWN - nothing will be reset on this record. Look at the worktree of $(merge_lock_read "$dir" output_branch) yourself."
            progress "  To repair the record in $dir: merge_dir is the absolute path of the checkout the merge ran in,"
            progress "  and merge_mode is 'root' for the main checkout or 'linked' for a linked worktree. A holder that is provably gone needs no repair: the next merge reclaims it."
            verdict "DRY_RUN:$(_digest "$_FR_READ1")"
            exit 0
        elif [[ "$enter_rc" -eq 2 ]]; then
            progress "  residue  : UNKNOWN - that directory is no longer the recorded checkout, on $(merge_lock_read "$dir" output_branch)."
            progress "  Recovery refuses until it is again (check the branch out there, or move the directory away)."
            verdict "DRY_RUN:$(_digest "$_FR_READ1")"
            exit 0
        elif [[ "$enter_rc" -eq 1 ]]; then
            progress "  residue  : none - the merge worktree no longer exists; no tree will be touched"
        elif [[ "$enter_rc" -eq 4 ]]; then
            progress "  residue  : not checked - no merge is recorded; no tree will be touched"
        elif _merge_head_present; then
            progress "  residue  : MERGE_HEAD present -> remedy --abort-merge"
        elif [[ -n "$(_unmerged_paths)" ]] || [[ "$(_tree_dirty_tracked)" -gt 0 ]]; then
            progress "  residue  : unmerged index / dirty tree, no MERGE_HEAD -> remedy --reset-hard"
            git status --porcelain >&2 || true
        else
            progress "  residue  : none -> no remedy flag needed"
        fi
        progress "  If a leaked .gc guard blocks recovery: rmdir '${dir}.gc'/h.* '${dir}.gc' (never rm -rf)"
        local tok remedy_hint
        tok="$(_digest "$_FR_READ1")"
        if [[ "$enter_rc" -eq 1 || "$enter_rc" -eq 4 ]]; then remedy_hint=""
        elif _merge_head_present; then remedy_hint=" --abort-merge"
        elif [[ -n "$(_unmerged_paths)" ]] || [[ "$(_tree_dirty_tracked)" -gt 0 ]]; then remedy_hint=" --reset-hard"
        else remedy_hint=""; fi
        progress "  holder token: $tok"
        progress "  To act on EXACTLY this holder, copy this line verbatim:"
        progress "    ./.aitask-scripts/aitask_merge_task.sh force-release${remedy_hint} --yes --expect $tok"
        verdict "DRY_RUN:$tok"
        exit 0
    fi

    _FR_VERDICT=""
    # Read 1 is taken above; anything that replaces the holder from here until
    # the guard is held must be caught by the guarded re-read, not acted on.
    _seam_force_hook AIT_MERGE_FORCE_HOOK_PREGUARD
    if ! stale_lock_guarded_section "$dir" _fr_guarded; then
        [[ -n "$_FR_VERDICT" ]] || { verdict "LOCK_UNAVAILABLE:guard_busy"; exit 0; }
    fi
    [[ -n "$_FR_VERDICT" ]] || _FR_VERDICT="LOCK_UNAVAILABLE:guard_busy"
    verdict "$_FR_VERDICT"
    exit 0
}

# ======================= verdict vocabulary ================================
# BEGIN_VERDICT_VOCABULARY  (t1560_2 parses this block - keep the markers)
_VERDICTS_BEGIN="MERGE_OK MERGE_CONFLICT MERGE_FAILED BUSY PREFLIGHT_MISSING UNSAFE_OUTPUT_BRANCH PREFLIGHT_FOREIGN_WORKTREE PREFLIGHT_CHECKOUT_FAILED PREFLIGHT_HEAD_MISMATCH DIRTY_TREE STALE_MERGE_RESIDUE NO_SESSION_ANCHOR LOCK_UNAVAILABLE RETAINED WOULD_OVERWRITE CHILD_LOCK_LOST SOURCE_CHANGED TARGET_ADVANCED NOT_FAST_FORWARD"
_VERDICTS_FINISH="RELEASED NOT_HELD NOT_HOLDER NOT_OWNER_SESSION RETAINED HOLDER_INCOMPLETE"
_VERDICTS_ABORT="ABORTED ABORT_FAILED ABORT_UNSAFE RELEASED_NO_MERGE NOT_HELD NOT_HOLDER NOT_OWNER_SESSION HOLDER_INCOMPLETE RETAINED"
_VERDICTS_CLEANUP="CLEANED CLEANED_PARTIAL CLEANUP_UNLANDED_COMMITS CLEANUP_REQUIRES_COMPLETION TARGET_MISMATCH NOT_HELD NOT_HOLDER NOT_OWNER_SESSION HOLDER_INCOMPLETE"
_VERDICTS_RECOVER_CLEANUP="CLEANED CLEANED_PARTIAL CLEANUP_UNLANDED_COMMITS BUSY NO_SESSION_ANCHOR RETAINED"
_VERDICTS_STATUS="FREE FREE_GUARD_PRESENT HELD HOLDER_INCOMPLETE"
_VERDICTS_SYNC_TARGET="SYNCED SYNC_UP_TO_DATE SYNC_DIVERGED BUSY SYNC_FETCH_FAILED SYNC_NO_REMOTE_REF DIRTY_TREE STALE_MERGE_RESIDUE PREFLIGHT_MISSING PREFLIGHT_FOREIGN_WORKTREE SYNC_FAILED UNSAFE_OUTPUT_BRANCH NO_SESSION_ANCHOR SYNC_HELD_BY_SELF RETAINED"
_VERDICTS_HANDOFF_REPAIR="HANDED_OFF NOTHING_TO_HAND_OFF REPAIR_STAGED REPAIR_UNNAMED_DIRTY REPAIR_PATH_INVALID REPAIR_PATH_SYMLINK REPAIR_PATH_UNREADABLE REPAIR_PATH_UNCHANGED REPAIR_NO_WORKTREE REPAIR_WORKTREE_DIRTY REPAIR_PATCH_FAILED REPAIR_APPLY_FAILED REPAIR_VERIFY_FAILED REPAIR_INTERNAL_ERROR STALE_MERGE_RESIDUE TARGET_MISMATCH NOT_HELD NOT_HOLDER NOT_OWNER_SESSION HOLDER_INCOMPLETE"
_VERDICTS_FORCE_RELEASE="DRY_RUN FORCE_RELEASED REFUSED_LIVE_HOLDER HOLDER_CHANGED RESIDUE_PRESENT WRONG_REMEDY RECOVERY_FAILED NOT_HELD LOCK_UNAVAILABLE"
# END_VERDICT_VOCABULARY
cmd_list_verdicts() {
    local v
    for v in begin finish abort cleanup recover-cleanup status force-release sync-target handoff-repair; do
        case "$v" in
            begin)         printf 'begin: %s\n'         "$_VERDICTS_BEGIN" ;;
            finish)        printf 'finish: %s\n'        "$_VERDICTS_FINISH" ;;
            abort)         printf 'abort: %s\n'         "$_VERDICTS_ABORT" ;;
            cleanup)       printf 'cleanup: %s\n'       "$_VERDICTS_CLEANUP" ;;
            recover-cleanup) printf 'recover-cleanup: %s\n' "$_VERDICTS_RECOVER_CLEANUP" ;;
            status)        printf 'status: %s\n'        "$_VERDICTS_STATUS" ;;
            force-release) printf 'force-release: %s\n' "$_VERDICTS_FORCE_RELEASE" ;;
            sync-target)   printf 'sync-target: %s\n'   "$_VERDICTS_SYNC_TARGET" ;;
            handoff-repair) printf 'handoff-repair: %s\n' "$_VERDICTS_HANDOFF_REPAIR" ;;
        esac
    done
    exit 0
}

# ============================ handoff-repair ===============================
# handoff-repair <task_id> <task_name> [--] <path>...
#
# Step 9's verification fixes failures IN THE SHARED ROOT, after the merge and
# under the held reservation. An in-flight exit (the fix bound reached, a
# `blocked:` gate, ...) must not release with those edits still there: the next
# `begin` would refuse with DIRTY_TREE. This verb moves exactly the named paths
# into the task's own worktree (aitask/<task_name>) and restores them in the
# root, verifying both ends. It NEVER releases: the caller runs `finish` only
# after HANDED_OFF or NOTHING_TO_HAND_OFF. Every refusal leaves the reservation
# held and names where the edits are.
#
# Order: validate -> durable patch (under the git common dir) -> apply in the
# worktree (3-way) -> verify the worktree -> restore the root -> verify the
# root. The root is touched only after the worktree holds the edits, so no
# failure can lose them: before the restore they are in the root (and, past the
# apply, in the worktree too); after it, in the worktree and the patch.
#
# Refused before anything is written: any STAGED change in the root (the patch
# is built from working files, so staged content would be lost, and a staged
# change alone keeps `begin` refusing); a directory, which would bring along
# files nobody named; a symbolic link, at either end. Every git pathspec here is
# literal (GIT_LITERAL_PATHSPECS), so `fix[1].txt` never matches `fix1.txt`.
# An unexpected failure still ends in one verdict, REPAIR_INTERNAL_ERROR, naming
# the patch when one was written; the reservation is never released here.
_ho_in_head() { git -C "$1" cat-file -e "HEAD:$2" 2>/dev/null; }
_ho_hash() {   # <dir> <path> -> blob hash of the regular file, "-" if absent, "?" if unreadable
    if [[ -L "$1/$2" ]]; then printf '?'
    elif [[ -e "$1/$2" ]]; then git -C "$1" hash-object --no-filters -- "$2" 2>/dev/null || printf '?'
    else printf -- '-'; fi
}
_ho_head_mode() {   # <dir> <ref> <path> -> the tree entry's mode, or "" when absent
    git -C "$1" ls-tree "$2" -- "$3" 2>/dev/null | awk 'NR == 1 { print $1 }'
}
cmd_handoff_repair() {
    local task_id="${1:-}" task_name="${2:-}"
    shift 2 2>/dev/null || usage_err "handoff-repair needs <task_id> <task_name> [--] <path>..."
    [[ "${1:-}" == "--" ]] && shift
    local -a paths=("$@")
    [[ "$task_id" =~ ^[A-Za-z0-9_]+$ ]] || usage_err "handoff-repair: bad task_id"
    [[ "$task_name" =~ ^[A-Za-z0-9_.-]+$ ]] || usage_err "handoff-repair: bad task_name"
    local -x GIT_LITERAL_PATHSPECS=1
    local patch="" tidx=""
    # shellcheck disable=SC2154  # $patch / $tidx are this function's locals
    trap '[[ -n "$tidx" ]] && rm -rf -- "$tidx"
          verdict "REPAIR_INTERNAL_ERROR:line ${LINENO}:${patch:-none}"; exit 0' ERR

    local dir; dir="$(merge_lock_dir)" || infra "could not resolve the merge lock dir"
    [[ -e "$dir" ]] || { verdict "NOT_HELD"; exit 0; }
    local why
    if ! why="$(merge_lock_authorize "$dir" "$task_id")"; then
        verdict "$why"; exit 0
    fi
    local recorded; recorded="$(merge_lock_read "$dir" task_branch)"
    if [[ -n "$recorded" && "$recorded" != "aitask/$task_name" ]]; then
        verdict "TARGET_MISMATCH:$recorded"; exit 0
    fi
    if ! _enter_recorded_dir "$dir"; then
        verdict "REPAIR_INTERNAL_ERROR:merge worktree unusable:none"; exit 0
    fi
    if _merge_head_present || [[ -n "$(_unmerged_paths)" ]]; then
        verdict "STALE_MERGE_RESIDUE"; exit 0
    fi
    local root; root="$(git rev-parse --show-toplevel)"
    local n_staged
    n_staged="$(git diff --cached --name-only -z HEAD | tr -cd '\0' | wc -c | tr -d ' ')"
    if [[ "$n_staged" -gt 0 ]]; then
        verdict "REPAIR_STAGED:$n_staged"; exit 0
    fi

    # Every named path: repo-relative, no traversal, a file (never a directory
    # or a symbolic link, at HEAD or in the tree), and actually changed.
    local p hm
    for p in "${paths[@]}"; do
        case "$p" in
            ""|/*|..|../*|*/..|*/../*|.|./*|*/|*$'\n'*)
                verdict "REPAIR_PATH_INVALID:$(_one_line "$p")"; exit 0 ;;
        esac
        hm="$(_ho_head_mode "$root" HEAD "$p")"
        if [[ -L "$p" || "$hm" == 120000 ]]; then
            verdict "REPAIR_PATH_SYMLINK:$(_one_line "$p")"; exit 0
        fi
        if [[ -d "$p" || "$hm" == 040000 || "$hm" == 160000 ]]; then
            verdict "REPAIR_PATH_INVALID:$(_one_line "$p")"; exit 0
        fi
        if [[ "$(_ho_hash "$root" "$p")" == "?" ]]; then
            verdict "REPAIR_PATH_UNREADABLE:$(_one_line "$p")"; exit 0
        fi
        if _ho_in_head "$root" "$p"; then
            git diff --quiet HEAD -- "$p" 2>/dev/null &&
                { verdict "REPAIR_PATH_UNCHANGED:$(_one_line "$p")"; exit 0; }
        elif [[ ! -e "$p" && ! -L "$p" ]]; then
            verdict "REPAIR_PATH_UNCHANGED:$(_one_line "$p")"; exit 0
        fi
    done

    # Every tracked change in the root must be named: an unnamed one would keep
    # the root dirty after the hand-off (begin checks tracked files only).
    local -a dirty=(); local d named n_unnamed=0
    mapfile -d '' -t dirty < <(git diff --name-only -z --no-renames HEAD 2>/dev/null)
    for d in "${dirty[@]}"; do
        named=0
        for p in "${paths[@]}"; do [[ "$p" == "$d" ]] && { named=1; break; }; done
        [[ "$named" -eq 1 ]] || n_unnamed=$((n_unnamed + 1))
    done
    if [[ "$n_unnamed" -gt 0 ]]; then
        verdict "REPAIR_UNNAMED_DIRTY:$n_unnamed"; exit 0
    fi
    if [[ ${#paths[@]} -eq 0 ]]; then
        verdict "NOTHING_TO_HAND_OFF"; exit 0
    fi

    # The task's own worktree, from git's record (a moved worktree is found).
    local wt
    wt="$(git worktree list --porcelain | awk -v br="refs/heads/aitask/$task_name" '
        /^worktree / { w = substr($0, 10) }
        $0 == "branch " br { print w; exit }')"
    if [[ -z "$wt" || ! -d "$wt" ]] ||
       [[ "$(cd "$wt" && pwd -P)" == "$(cd "$root" && pwd -P)" ]]; then
        verdict "REPAIR_NO_WORKTREE:aitask/$task_name"; exit 0
    fi
    # The destination must be pristine for every named path: no change to a
    # tracked file, and NOTHING on disk where the task branch has no file --
    # an ignored file there is invisible to a plain status, and is somebody's
    # data. Both git's view (--ignored) and the filesystem are checked.
    local wt_dirty
    wt_dirty="$(git -C "$wt" status --porcelain --untracked-files=all --ignored -- "${paths[@]}" 2>/dev/null | grep -c . || true)"
    for p in "${paths[@]}"; do
        if ! _ho_in_head "$wt" "$p" && [[ -e "$wt/$p" || -L "$wt/$p" ]] &&
           [[ -z "$(git -C "$wt" status --porcelain --untracked-files=all --ignored -- "$p" 2>/dev/null)" ]]; then
            wt_dirty=$((wt_dirty + 1))
        fi
    done
    if [[ "$wt_dirty" -gt 0 ]]; then
        verdict "REPAIR_WORKTREE_DIRTY:$wt_dirty"; exit 0
    fi
    for p in "${paths[@]}"; do
        hm="$(_ho_head_mode "$wt" HEAD "$p")"
        if [[ -L "$wt/$p" || "$hm" == 120000 ]]; then
            verdict "REPAIR_PATH_SYMLINK:$(_one_line "$p")"; exit 0
        fi
        if [[ -d "$wt/$p" || "$hm" == 040000 || "$hm" == 160000 ]]; then
            verdict "REPAIR_PATH_INVALID:$(_one_line "$p")"; exit 0
        fi
    done

    # The durable copy first: a binary patch of exactly the named paths, built
    # in a private index so the root's real index is never touched.
    local store; store="$(cd "$(git rev-parse --git-common-dir)" && pwd -P)/aitask-repair"
    mkdir -p "$store" || { verdict "REPAIR_PATCH_FAILED:store"; exit 0; }
    local stamp; stamp="$(date +%Y%m%dT%H%M%S)"
    patch="$store/t${task_id}-${stamp}-$$.patch"
    tidx="$(mktemp -d "${TMPDIR:-/tmp}/ait_handoff_XXXXXX")" ||
        { verdict "REPAIR_PATCH_FAILED:tmp"; exit 0; }
    if ! { GIT_INDEX_FILE="$tidx/index" git read-tree HEAD &&
           GIT_INDEX_FILE="$tidx/index" git add -A -- "${paths[@]}" &&
           GIT_INDEX_FILE="$tidx/index" git diff --cached --binary --no-renames HEAD > "$patch"; } \
           >/dev/null 2>&1 || [[ ! -s "$patch" ]]; then
        rm -rf -- "${tidx:?}"; tidx=""
        verdict "REPAIR_PATCH_FAILED:$patch"; exit 0
    fi
    rm -rf -- "${tidx:?}"; tidx=""

    # What the root holds now, and which paths must arrive byte-exact: those
    # the task branch and the root's HEAD agree on (a plain apply). Where they
    # differ, the 3-way result legitimately differs from the root's bytes.
    local -a want=() exact=()
    local tb hb
    for p in "${paths[@]}"; do
        want+=("$(_ho_hash "$root" "$p")")
        tb="$(git rev-parse -q --verify "refs/heads/aitask/$task_name:$p" 2>/dev/null || printf -- '-')"
        hb="$(git rev-parse -q --verify "HEAD:$p" 2>/dev/null || printf -- '-')"
        if [[ "$tb" == "$hb" ]]; then exact+=(1); else exact+=(0); fi
    done

    # A failed apply is NOT rolled back: whatever it left (nothing, or 3-way
    # conflict markers) is reported, never deleted -- a rollback is one more
    # write into a tree this verb does not own. The count is how many named
    # paths the apply changed; 0 means the worktree is as it was.
    if ! git -C "$wt" apply --3way --whitespace=nowarn "$patch" >/dev/null 2>&1; then
        local touched
        touched="$(git -C "$wt" status --porcelain --untracked-files=all -- "${paths[@]}" 2>/dev/null | grep -c . || true)"
        verdict "REPAIR_APPLY_FAILED:$touched:$patch"; exit 0
    fi
    git -C "$wt" reset -q -- "${paths[@]}" >/dev/null 2>&1 || true

    local i
    for i in "${!paths[@]}"; do
        p="${paths[$i]}"
        if [[ "${exact[$i]}" -eq 1 ]]; then
            [[ "$(_ho_hash "$wt" "$p")" == "${want[$i]}" && "${want[$i]}" != "?" ]] && continue
        else
            [[ -n "$(git -C "$wt" status --porcelain --untracked-files=all -- "$p" 2>/dev/null)" ]] &&
                ! grep -qE '^(<<<<<<<|>>>>>>>) ' "$wt/$p" 2>/dev/null && continue
        fi
        verdict "REPAIR_VERIFY_FAILED:worktree:$(_one_line "$p"):$patch"; exit 0
    done

    # Only now restore the root.
    for p in "${paths[@]}"; do
        if _ho_in_head "$root" "$p"; then
            git checkout -q HEAD -- "$p" >/dev/null 2>&1 || true
        else
            git rm -q --cached --ignore-unmatch -- "$p" >/dev/null 2>&1 || true
            rm -f -- "${root:?}/$p"
        fi
    done
    local left=0
    for p in "${paths[@]}"; do
        if _ho_in_head "$root" "$p"; then
            git diff --quiet HEAD -- "$p" 2>/dev/null || left=$((left + 1))
        elif [[ -e "$p" || -L "$p" ]]; then
            left=$((left + 1))
        fi
    done
    if [[ "$left" -gt 0 || "$(_tree_dirty_tracked)" -gt 0 ]]; then
        verdict "REPAIR_VERIFY_FAILED:root:$patch"; exit 0
    fi
    verdict "HANDED_OFF:$wt:$patch"
    exit 0
}

# ============================ dispatch =====================================
[[ $# -gt 0 ]] || usage_err "usage: aitask_merge_task.sh <begin|finish|abort|cleanup|recover-cleanup|status|force-release|sync-target|handoff-repair|--list-verdicts> ..."
cmd="$1"; shift
case "$cmd" in
    begin)           cmd_begin "$@" ;;
    finish)          cmd_finish "$@" ;;
    abort)           cmd_abort "$@" ;;
    cleanup)         cmd_cleanup "$@" ;;
    recover-cleanup) cmd_recover_cleanup "$@" ;;
    status)          cmd_status "$@" ;;
    force-release)   cmd_force_release "$@" ;;
    sync-target)     cmd_sync_target "$@" ;;
    handoff-repair)  cmd_handoff_repair "$@" ;;
    --list-verdicts) cmd_list_verdicts ;;
    *) usage_err "unknown verb: $cmd" ;;
esac
