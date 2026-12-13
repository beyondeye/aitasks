#!/usr/bin/env bash
# aitask_remote_drift_check.sh - Detect remote-branch drift after planning.
#
# Compares local <base-branch> against the remote's <base-branch> and reports
# whether any remote-only commits touch files referenced in the plan.
# Best-effort: never fails the workflow. Outputs structured lines on stdout
# that the calling skill (.claude/skills/task-workflow/remote-drift-check.md)
# parses.
#
# The remote tip is fetched into a RUN-PRIVATE ref and compared from there
# (the shape of aitask_merge_task.sh sync-target, t2465/t2486). It never reads
# or writes the shared refs/remotes/origin/<b>: a narrowed remote.origin.fetch
# mapping leaves that ref stale after a successful fetch (the fetch only moves
# FETCH_HEAD), and a concurrent fetch can move it between two commands -- both
# gave a false UP_TO_DATE. FETCH_HEAD is never read; it is left alone on
# git >= 2.29 (--no-write-fetch-head) and written on older git, as before.
#
# Output protocol (one line per item, in order):
#   LEGACY_MODE_SKIP            Task data is on the same branch as code; task_sync()
#                               already pulled it. No drift to detect.
#                               Suppressed by --unsynced.
#   LOCAL_BRANCH_MISSING        refs/heads/<branch> does not exist locally. Checked
#                               before any network access, so this never conflates
#                               with a fetch failure. For the Step 9 output branch
#                               this means the merge is guaranteed to fail.
#   NO_REMOTE                   No 'origin' remote configured.
#   FETCH_FAILED                git fetch failed (timeout, auth, network, etc.).
#                               Means only "could not reach the remote" — it is
#                               NOT evidence about the local branch.
#   UP_TO_DATE                  Remote has zero commits ahead of local.
#   AHEAD:<n>                   Remote is <n> commits ahead. Followed by, in order:
#     OVERLAP:<file>            (zero or more) a remote-changed file the plan
#                               references by its full path (strong).
#     WEAK_OVERLAP:<file>       (zero or more) a remote-changed file the plan
#                               references only weakly: an extensionless
#                               root-level name (`ait`, `Makefile` -- the same
#                               word is ordinary prose), or a module-relative
#                               trailing sub-path. Evidence, never a verdict.
#     NO_OVERLAP                emitted exactly once when there is no OVERLAP
#                               line (WEAK_OVERLAP lines do not suppress it, so a
#                               parser that ignores them sees the same verdict).
#   EXTRACT_FAILED              The plan reference scan could not run
#                               (lib/plan_paths.py unreachable, the plan file
#                               unreadable, or no usable Python for the scan and
#                               the bounded fetch -- checked BEFORE fetching, so
#                               it is never reported as FETCH_FAILED). Emitted INSTEAD of any
#                               OVERLAP/NO_OVERLAP verdict, with a non-zero exit,
#                               because "references nothing" and "could not scan"
#                               are the same shape -- an empty set -- and
#                               reporting the latter as NO_OVERLAP is a false
#                               all-clear on the pick hot path. A failure to LIST
#                               the remote-changed files (the `git diff`) is
#                               different: it keeps its best-effort meaning and
#                               reports NO_OVERLAP with exit 0.
#
# Exit code: 0 unless invalid CLI args (2) or scan failure (3).
#
# Used by:
#   .claude/skills/task-workflow/remote-drift-check.md (post-plan checkpoint)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/terminal_compat.sh
source "$SCRIPT_DIR/lib/terminal_compat.sh"
# shellcheck source=lib/task_utils.sh
source "$SCRIPT_DIR/lib/task_utils.sh"
# shellcheck source=lib/python_resolve.sh
source "$SCRIPT_DIR/lib/python_resolve.sh"     # resolve_python (bounded_run.py)
# shellcheck source=lib/plan_paths_sh.sh
source "$SCRIPT_DIR/lib/plan_paths_sh.sh"

# --- Defaults ---
NETWORK_TIMEOUT=10
DEBUG=false
BASE_BRANCH=""
PLAN_FILE=""
UNSYNCED=false

show_help() {
    cat <<'EOF'
Usage: aitask_remote_drift_check.sh [--debug] [--timeout <sec>] [--unsynced]
                                    <base-branch> <plan-file>

Detects whether the remote's <base-branch> has commits not yet on local
<base-branch>, with emphasis on commits that touch files referenced in
the supplied plan file. The remote tip is fetched into a run-private ref
(deleted on exit); refs/remotes/origin/<base-branch> is neither read nor
updated.

Arguments:
  <base-branch>     Code-branch name (e.g., main).
  <plan-file>       Path to the externalized plan markdown file.
  --unsynced        Skip the legacy-mode short-circuit. Pass this for a branch
                    the workflow has not pulled (the task-workflow Step 9 output
                    branch is never checked out during implementation), where
                    the shortcut's premise -- task_sync() already refreshed this
                    branch -- does not hold. In legacy mode task_sync() runs a
                    bare `git pull --rebase`, refreshing only the CURRENT branch.

Options:
  --timeout <sec>   Network operation timeout. Default: 10.
  --debug           Print debug info to stderr.
  --help, -h        Show this help.

Output (structured stdout; exit 0 except EXTRACT_FAILED, which exits 3):
  LEGACY_MODE_SKIP
  LOCAL_BRANCH_MISSING   refs/heads/<branch> absent; checked before any network
                         access, so it never conflates with a fetch failure
  NO_REMOTE
  FETCH_FAILED           could not reach the remote; NOT evidence about the
                         local branch
  UP_TO_DATE
  AHEAD:<n>
  OVERLAP:<file>       (zero or more, after AHEAD) full-path plan reference
  WEAK_OVERLAP:<file>  (zero or more, after OVERLAP) bare-name or
                       module-relative plan reference; evidence only
  NO_OVERLAP           (after AHEAD, when no OVERLAP lines)
  EXTRACT_FAILED       (exit 3) the plan reference scan could not run, or
                       no usable Python for it and the bounded fetch
EOF
}

debug() {
    if [[ "$DEBUG" == true ]]; then
        echo "[debug] $*" >&2
    fi
}

# --- Argument parsing ---
while [[ $# -gt 0 ]]; do
    case "$1" in
        --debug)    DEBUG=true; shift ;;
        --unsynced) UNSYNCED=true; shift ;;
        --timeout) NETWORK_TIMEOUT="${2:?--timeout requires a value}"; shift 2 ;;
        --help|-h) show_help; exit 0 ;;
        --*)       die "Unknown option: $1. Use --help for usage." ;;
        *)
            if [[ -z "$BASE_BRANCH" ]]; then
                BASE_BRANCH="$1"
            elif [[ -z "$PLAN_FILE" ]]; then
                PLAN_FILE="$1"
            else
                die "Unexpected positional arg: $1. Use --help for usage."
            fi
            shift
            ;;
    esac
done

[[ -z "$BASE_BRANCH" ]] && die "<base-branch> is required. Use --help for usage."
[[ -z "$PLAN_FILE" ]] && die "<plan-file> is required. Use --help for usage."

# --- Legacy-mode short-circuit ---
# Premise: in legacy mode task_sync() already pulled this branch. That holds for
# the branch being worked on, but NOT for a branch the workflow never checks out
# (task_sync() runs a bare `git pull --rebase`, i.e. the current branch only) --
# hence --unsynced.
_ait_detect_data_worktree
if [[ "$_AIT_DATA_WORKTREE" == "." && "$UNSYNCED" != true ]]; then
    debug "legacy mode: task data on same branch as code, task_sync() already pulled"
    echo "LEGACY_MODE_SKIP"
    exit 0
fi

# --- Local branch existence (network-independent) ---
# Deliberately BEFORE the origin/fetch checks: a repo with no remote and no local
# branch is still a guaranteed merge failure, and letting NO_REMOTE/FETCH_FAILED
# win there would return silently and lose the signal. Fully-qualified so a tag
# of the same name cannot satisfy it (gitrevisions ranks refs/tags above
# refs/heads).
if ! git rev-parse --verify --quiet "refs/heads/${BASE_BRANCH}" >/dev/null 2>&1; then
    debug "local branch refs/heads/$BASE_BRANCH does not exist"
    echo "LOCAL_BRANCH_MISSING"
    exit 0
fi

# --- Remote check ---
if ! git remote get-url origin &>/dev/null; then
    debug "no 'origin' remote configured"
    echo "NO_REMOTE"
    exit 0
fi

# --- Bounded git fetch into a run-private ref ---
# Runs the fetch through lib/bounded_run.py, the shape aitask_sync.sh's
# _git_with_timeout uses: no controlling terminal, its own process group, no
# prompt channel (--noninteractive -- this always runs inside an agent session,
# with no human at a tty), and on expiry the whole process group is killed, so
# a transport that ignores SIGTERM cannot outlive the check. Returns git's
# status, or 124 when NETWORK_TIMEOUT expired.
#
# The explicit refspec writes the remote tip to DRIFT_RUN_REF only:
#   --refmap=                disables git's opportunistic update of the shared
#                            refs/remotes/origin/<b> (git >= 2.1);
#   --no-recurse-submodules  this is a superproject-only comparison: an
#                            inherited fetch.recurseSubmodules with an
#                            unreachable submodule remote would exit non-zero
#                            AFTER the private ref was written, and report
#                            FETCH_FAILED over a real drift;
#   --no-write-fetch-head    only where git has it (>= 2.29, see
#                            _drift_fetch_head_flag). Older git -- Ubuntu
#                            Focal's stock 2.25.1 is a documented install path
#                            -- writes FETCH_HEAD, exactly as this helper
#                            always did; FETCH_HEAD is never read, so the
#                            comparison stays private on every version. An
#                            unconditional flag would make old git report
#                            FETCH_FAILED, which both callers suppress: a
#                            silently inert check.
#
# It runs as a DIRECT background child (FETCH_PID), waited on, never as a
# foreground command or a backgrounded function: a foreground child would keep
# running -- and write the private ref -- after a signal ended this shell and
# its EXIT trap had already deleted that ref, and `fn &` would make FETCH_PID a
# subshell that the forwarded signal never reaches. See _drift_on_signal.
#
# The launch itself is a window: between `&` and `FETCH_PID=$!` a child exists
# that the handler cannot name. DRIFT_LAUNCHING marks that window; a signal
# landing in it is only recorded (DRIFT_PENDING_SIG) and replayed once the PID
# is bound, so it still gets the full forward / wait / cleanup sequence.
DRIFT_RUN_REF=""
FETCH_PID=""
DRIFT_LAUNCHING=0
DRIFT_PENDING_SIG=""
_drift_start_fetch() {
    local -a flags=(--quiet --no-tags --no-recurse-submodules --refmap=)
    local fh
    fh="$(_drift_fetch_head_flag "$(_drift_git_version)")"
    if [[ -n "$fh" ]]; then flags+=("$fh"); fi
    DRIFT_LAUNCHING=1
    "$BOUNDED_PY" "$SCRIPT_DIR/lib/bounded_run.py" --timeout "$NETWORK_TIMEOUT" \
        --noninteractive -- git fetch "${flags[@]}" \
        origin "refs/heads/${BASE_BRANCH}:${DRIFT_RUN_REF}" 2>/dev/null &
    FETCH_PID=$!
    DRIFT_LAUNCHING=0
    if [[ -n "$DRIFT_PENDING_SIG" ]]; then
        # shellcheck disable=SC2086  # "<SIG> <number>", split on purpose
        _drift_on_signal $DRIFT_PENDING_SIG
    fi
}

# _drift_on_signal <SIG> <number> -- cancellation. Forward the signal to the
# fetch and WAIT until it is gone before deleting the private ref: bounded_run.py
# answers INT/TERM/HUP by killing its child's whole process group and exits only
# once that group is dead, so after the wait nothing can write the ref any more.
# Deleting first (the bare EXIT trap) lost that race and left the ref, and the
# fetched history it pins, behind. Further signals are ignored meanwhile so the
# reap cannot be cut short; bounded_run.py's own SIGKILL escalation bounds it.
# shellcheck disable=SC2329  # invoked indirectly (INT/TERM/HUP traps)
_drift_on_signal() {
    local sig="$1" num="$2"
    if [[ "$DRIFT_LAUNCHING" == 1 && -z "$FETCH_PID" ]]; then
        # Inside the launch window: a child may already exist but has no PID
        # here yet. Defer (first signal wins); _drift_start_fetch replays it.
        if [[ -z "$DRIFT_PENDING_SIG" ]]; then DRIFT_PENDING_SIG="$sig $num"; fi
        return 0
    fi
    trap '' INT TERM HUP
    if [[ -n "$FETCH_PID" ]]; then
        kill -s "$sig" "$FETCH_PID" 2>/dev/null || true
        # One `wait` suffices: INT/TERM/HUP are ignored from here on, so it
        # cannot be interrupted, and it only ever waits for this shell's own
        # child (a `kill -0` poll could spin on a recycled, unrelated PID).
        wait "$FETCH_PID" 2>/dev/null || true
        FETCH_PID=""
    fi
    _drift_cleanup
    exit $((128 + num))
}

# _drift_git_version -- `git --version`'s version field (e.g. 2.56.1), or "".
_drift_git_version() {
    git --version 2>/dev/null | sed -n 's/^git version \([0-9][0-9.]*\).*/\1/p' | head -n1
}

# _drift_fetch_head_flag <version> -- print --no-write-fetch-head when
# <version> is >= 2.29, else nothing. An unparseable version prints nothing:
# the fallback costs a FETCH_HEAD write, while a flag sent to a git that lacks
# it costs the whole check. Integer major.minor compare, as
# afx_git_supports_negative_refspec does (no `sort -V`: not portable).
_drift_fetch_head_flag() {
    local v="${1:-}" maj min
    maj="${v%%.*}"; min="${v#*.}"; min="${min%%.*}"
    [[ "$maj" =~ ^[0-9]+$ && "$min" =~ ^[0-9]+$ ]] || return 0
    if (( maj > 2 || (maj == 2 && min >= 29) )); then
        printf '%s\n' "--no-write-fetch-head"
    fi
    return 0
}

# One cleanup for every exit after the fetch: the run-private ref and the
# remote-file list. update-ref -d on a ref the fetch never wrote is a no-op.
remote_tmp=""
# shellcheck disable=SC2329  # invoked indirectly (EXIT trap)
_drift_cleanup() {
    if [[ -n "$DRIFT_RUN_REF" ]]; then
        git update-ref -d "$DRIFT_RUN_REF" >/dev/null 2>&1 || true
    fi
    if [[ -n "$remote_tmp" ]]; then
        rm -f "$remote_tmp"
    fi
    return 0
}

# The bounded fetch and the plan reference scan need the same interpreter. If it
# is unusable, nothing below can be trusted, so fail CLOSED with the infra error
# (exit 3) rather than letting the fetch fail first: FETCH_FAILED is the
# deliberately silent "network is flaky" outcome, and a broken install must not
# pass as one.
BOUNDED_PY="$(resolve_python)"
if [[ -z "$BOUNDED_PY" ]] \
    || ! "$BOUNDED_PY" -c 'import sys; sys.exit(sys.version_info < (3, 8))' >/dev/null 2>&1; then
    debug "no usable python for the bounded fetch (resolved: '${BOUNDED_PY}')"
    echo "EXTRACT_FAILED"
    exit 3
fi

DRIFT_RUN_REF="refs/aitask-drift/$$-$(date +%s)-$RANDOM"
trap _drift_cleanup EXIT
ait_archive_rearm_exit_trap
trap '_drift_on_signal TERM 15' TERM
trap '_drift_on_signal INT 2' INT
trap '_drift_on_signal HUP 1' HUP

debug "fetching origin $BASE_BRANCH into $DRIFT_RUN_REF (timeout ${NETWORK_TIMEOUT}s)"
fetch_exit=0
_drift_start_fetch
# A trapped signal interrupts this wait; its handler reaps the fetch and exits.
wait "$FETCH_PID" || fetch_exit=$?
FETCH_PID=""
if [[ $fetch_exit -ne 0 ]]; then
    # Includes a remote with no such branch: git exits 128 ("couldn't find
    # remote ref"), so that case never reaches the private ref.
    debug "fetch failed with exit code $fetch_exit"
    echo "FETCH_FAILED"
    exit 0
fi

# --- Bind both sides ONCE ---
# Every comparison below uses these two commits, never a ref name: re-resolving
# refs/heads/<b> per command would let a branch that moves between the count
# and the diff pair AHEAD:<n> with an empty file list -- a lost OVERLAP that
# strong-only would then suppress. Each `|| true` keeps a failed resolution
# away from errexit, which would end the script with no verdict at all.
remote_tip="$(git rev-parse --verify --quiet "${DRIFT_RUN_REF}^{commit}" 2>/dev/null || true)"
if [[ -z "$remote_tip" ]]; then
    # Defensive: a fetch that reported success yet left no usable commit. Fail
    # to FETCH_FAILED rather than read any shared ref in its place.
    debug "fetch exited 0 but $DRIFT_RUN_REF holds no commit"
    echo "FETCH_FAILED"
    exit 0
fi
local_tip="$(git rev-parse --verify --quiet "refs/heads/${BASE_BRANCH}^{commit}" 2>/dev/null || true)"
if [[ -z "$local_tip" ]]; then
    # Present at the pre-network check above, gone now: deleted mid-run.
    debug "refs/heads/$BASE_BRANCH disappeared during the check"
    echo "LOCAL_BRANCH_MISSING"
    exit 0
fi

# --- Compute remote-ahead count ---
ahead=""
ahead=$(git rev-list --count "${local_tip}..${remote_tip}" 2>/dev/null) || ahead=""

if [[ -z "$ahead" ]]; then
    # Both sides are bound commits, so this is the defensive case: rev-list
    # failed on objects it was just handed.
    debug "rev-list failed on ${local_tip}..${remote_tip}"
    echo "FETCH_FAILED"
    exit 0
fi

if [[ "$ahead" -eq 0 ]]; then
    debug "local $BASE_BRANCH is up to date with origin"
    echo "UP_TO_DATE"
    exit 0
fi

echo "AHEAD:$ahead"

# --- Files touched by remote-only commits ---
# THREE dots, deliberately. In `git diff` (unlike `git log`) `A..B` is plain
# `git diff A B` -- an endpoint-to-endpoint comparison that also reports files
# changed only by the user's OWN local commits. `A...B` diffs from the merge
# base, which is what "files the remote changed" actually means. Inflating
# OVERLAP -- the strong half of this check -- with the user's landed work is the
# cry-wolf failure that trains the user to click past a real hit (t1724).
# (The AHEAD count above uses `git rev-list`, where two dots ARE a commit range
# and are correct.)
#
# `-z` into a file: the list reaches the reference scan NUL-delimited, so a path
# containing a newline cannot split a record (bash cannot hold NUL in a
# variable). A failed diff keeps its best-effort meaning -- no remote file list,
# so NO_OVERLAP with exit 0 -- and is deliberately NOT the fail-closed
# EXTRACT_FAILED below, which is about the PLAN scan. `|| diff_rc=$?` keeps the
# failure away from errexit, which would otherwise end the script right after
# AHEAD with no verdict at all.
remote_tmp=$(mktemp "${TMPDIR:-/tmp}/aitask_drift_remote_XXXXXX") || {
    remote_tmp=""
    debug "mktemp failed: cannot list remote file changes"
    echo "NO_OVERLAP"
    exit 0
}
# (Removed by _drift_cleanup, the EXIT trap armed before the fetch.)
diff_rc=0
git diff --name-only -z "${local_tip}...${remote_tip}" > "$remote_tmp" 2>/dev/null || diff_rc=$?
if [[ $diff_rc -ne 0 ]]; then
    debug "git diff failed ($diff_rc): treating as no remote file changes"
    echo "NO_OVERLAP"
    exit 0
fi
if [[ ! -s "$remote_tmp" ]]; then
    debug "no remote-only file changes found"
    echo "NO_OVERLAP"
    exit 0
fi

# --- Plan references to the remote-changed files ---
# The inverted search (t1877): each remote-changed path, byte for byte as git
# named it, is tested for a reference in the plan -- plan_paths.reference_kinds()
# through the lazy bridge sourced above. There is no filename grammar and no
# extension list, so a Go/Rust/TS source or an extensionless `src/Makefile` is
# found, and `x/SKILL.md.j2` no longer yields a false `x/SKILL.md`. Delimiters,
# NFC normalization and undecodable bytes follow
# aidocs/framework/plan_path_reference_extraction_findings.md sections 3-5; the
# measured impact of switching is its section 7.
#
# Tiers: `full` -> OVERLAP (strong). `bare` (an extensionless root-level name)
# and `suffix` (a module-relative sub-path) -> WEAK_OVERLAP, evidence only: the
# measurement showed the bare word `ait` in prose alone would otherwise raise the
# strong-overlap rate by ~11 points in this repository.
refs=""
# `-e || -L` rather than `-r`: a plan that EXISTS but cannot be read (mode 000,
# a broken symlink, another user's file) must reach the scan and fail closed.
# A `-r` test would skip the block and print NO_OVERLAP with exit 0 -- the false
# all-clear this path exists to prevent. A plan file that is genuinely ABSENT
# keeps the pre-existing behaviour: no references, no overlap claim of its own.
if [[ -e "$PLAN_FILE" || -L "$PLAN_FILE" ]]; then
    scan_rc=0
    refs=$(plan_paths_references "$PLAN_FILE" < "$remote_tmp") || scan_rc=$?
    if [[ $scan_rc -ne 0 ]]; then
        # FAIL CLOSED. Falling through with an empty set would print NO_OVERLAP,
        # which is indistinguishable from a genuine all-clear.
        echo "EXTRACT_FAILED"
        exit 3
    fi
fi

debug "plan references (kind<TAB>path):"
debug "$refs"

# --- Verdict ---
strong=()
weak=()
while IFS=$'\t' read -r kind path; do
    [[ -z "$path" ]] && continue
    case "$kind" in
        full) strong+=("$path") ;;
        *)    weak+=("$path") ;;
    esac
done <<< "$refs"

for path in ${strong[@]+"${strong[@]}"}; do
    echo "OVERLAP:$path"
done
for path in ${weak[@]+"${weak[@]}"}; do
    echo "WEAK_OVERLAP:$path"
done
if [[ ${#strong[@]} -eq 0 ]]; then
    echo "NO_OVERLAP"
fi

exit 0
