#!/usr/bin/env bash
# aitask_integration.sh - integration-branch mode for a parent task and its
# children (t2510_2).
#
# A parent task can declare an integration branch (integration_branch /
# integration_base / integration_target, plus the framework-written
# integration_landing record — see lib/integration_fields.sh). Its children are
# then implemented against that branch, in one shared worktree at
# aiwork/<parent_task_name>, and the branch lands on the target once.
#
# This helper is the ONLY place the mode is derived. Every reader asks it.
#
# Rollout gate: until the feature is enabled, every verb answers as for an
# undeclared task unless AIT_INTEGRATION_PREVIEW=1. No declaration is read with
# the gate closed, so a malformed one cannot change today's behaviour. (The plan
# header and the repair marker still are: they exist only where the mode ran.)
# Legacy mode (task data on the code branch) always answers NONE.
#
# Local refs only: no verb fetches.
#
# Usage:
#   aitask_integration.sh resolve <task_id>
#   aitask_integration.sh ensure <parent_id>
#   aitask_integration.sh active-children <parent_id> [--exclude <child_id>]
#   aitask_integration.sh final-status <parent_id>
#   aitask_integration.sh child-plan <child_id> [--approved]
#   aitask_integration.sh child-edits <child_id>
#   aitask_integration.sh repair-open <child_id>
#   aitask_integration.sh repair-paths <child_id> -- <path>...
#   aitask_integration.sh repair-close <child_id> (--commit <sha> | --no-change) [-- <path>...]
#   aitask_integration.sh repair-state <child_id>
#
# Task ids are N (parent) or N_M (child); a leading `t` is accepted.
#
# resolve - one line:
#   NONE
#   INTEGRATION:<branch>|<base>|<target>|parent=<N>|worktree=<path>|cut=<yes|no>|wt=<STATE>|landing=<none|intent|landed>|found=<path>
#     worktree=  always aiwork/<parent_task_name>, relative to the MAIN checkout
#                root (the form of a plan header's `Worktree:`). Never the path
#                of someone else's record.
#     cut=       yes iff refs/heads/<branch> exists.
#     wt=        the ownership verdict. ONLY `USABLE` licenses working in
#                worktree=; every other value is non-usable:
#                  NONE           nothing there yet (ensure would create it)
#                  USABLE         <branch> is checked out exactly at worktree=
#                  ELSEWHERE      <branch> is checked out at another path (found=)
#                  BRANCH_EXISTS  <branch> exists with no worktree
#                  BRANCH_MISSING worktree= is registered for <branch> but the
#                                 branch ref is gone (found= set)
#                  PATH_EXISTS    worktree= is occupied (another branch's
#                                 worktree, a leftover, or a symlink)
#                  STALE|LOCKED|MAIN|UNSAFE  the classifier's record states
#                                 (aitask_task_worktree.sh), found= set. STALE
#                                 includes a directory that is not the record's
#                                 checkout of <branch> (moved or swapped by hand)
#     found=     the registered record's path when wt= is not USABLE, else
#                empty; percent-encoded when it holds `|` or a control char.
#
# ensure <parent_id> - create or confirm the integration worktree. Serialized
# on the parent's child-creation lock (child_<N>, the lock aitask_create.sh's
# child creation and the landing writer hold), and re-reads the declaration
# under it. Never repairs, prunes or adopts. Output:
#   CREATED <path> | EXISTS <path>     then   DATA <LINKED|ALREADY_LINKED|NOT_INITIALIZED|LEGACY_MODE>
#   NOT_INTEGRATION
#   REFUSED CHANGED <mode|branch|base|target|landing>
#   REFUSED LANDING <path>
#   REFUSED ELSEWHERE|STALE|LOCKED|MAIN|UNSAFE <found path>
#   REFUSED UNSAFE <worktree= path>   (the destination itself is protected:
#                                     aiwork/ resolves into the git dir, the data
#                                     worktree or an AgentCrew area)
#   REFUSED BRANCH_EXISTS <branch>
#   REFUSED BRANCH_MISSING <path>
#   REFUSED PATH_EXISTS <path>
#   REFUSED BASE_MISSING <base>
# Every REFUSED line exits 1 with the manual recovery on stderr; recovery
# commands carry absolute, shell-quoted paths.
#
# active-children <parent_id> [--exclude <child_id>] - evidence only:
#   ACTIVE:<child_id>|<shared|own|none|unknown>|<plan path>   (status Implementing)
#   NONE                                                       (no such child)
#   then always one of:
#   DIRTY:<n>  |  DIRTY:no_worktree  |  DIRTY:unknown:<wt state>  |  DIRTY:unknown:git_failed
#     The mode is the child plan header's `Worktree:` (shared = the integration
#     worktree, own = another path, none = empty, unknown = no plan). DIRTY
#     counts staged + unstaged + untracked entries, only for wt=USABLE.
#
# final-status <parent_id> - evidence lines, no verdict:
#   CHILD:<child_id>|<status>                (each active child file)
#   PENDING:<n>                              (those not Done / Folded)
#   INTEGRATION_TIP:<sha|missing>
#   TARGET_TIP:<sha|missing>
#   TARGET_IN_INTEGRATION:<yes|no|unknown>
#   AHEAD_BEHIND:<ahead>|<behind>  or  AHEAD_BEHIND:unknown   (integration vs target)
#   LANDING:<none|intent|landed>|<sha>|<ts>
#   LANDING_IN_TARGET:<yes|no|n/a|unknown>
#
# Both evidence verbs read every child (and, for active-children, the first plan
# header of each Implementing child) through the shared YAML parser in one scan.
# A child directory, task file or plan that cannot be read or parsed -- a
# dangling link included -- is exit 1 with NOTHING printed, never NONE or
# PENDING:0. A missing child directory is zero children; a missing plan is
# `unknown`. --exclude skips that child before anything of it is read.
#
# child-plan <child_id> [--approved] - the resolver's answer compared with the
# child's plan header. Reads the header even with the rollout gate closed:
#   NONE            no declaration and no `Integration parent:` line
#   INTEGRATION:<FRESH|AGREE>|mode=<shared|own|->|branch=|base=|target=|parent=|worktree=|cut=|wt=|landing=|own=<ok|collision>|drift_base=<ref>|drift_output=<ref|->
#     FRESH   declared; no plan yet, or an unapproved plan without the line
#             (unapproved = no plan_approved_at, and no --approved)
#     AGREE   the header names this parent, and base = output = the branch.
#             mode= comes from the header: shared (Worktree: is worktree=,
#             Branch: is the branch) or own (aiwork/<child>, aitask/<child>)
#     own=collision  the integration branch IS aitask/<child>, so the child
#             cannot have a branch of its own
#     drift_base= / drift_output=  the refs the remote drift check uses. While
#             cut=no the integration branch does not exist, so they are the
#             base, and the target when it differs; with cut=yes the branch
#   DISAGREE:<declaration_removed|declaration_added_after_approval|parent_changed|branch_changed|mode_unrecognised|branch_collision>|header=<parent>,<base>,<output>,<worktree>,<branch>|resolver=<NONE|parent,base,output,worktree>
#
# child-edits <child_id> - has this shared-mode child started editing?
#   NONE | CHILD_EDITS:<none|started|unknown>|uncommitted=<n|unknown>|commits=<n|unknown>|repair=<none|open|closed|ambiguous>
#     uncommitted= counts every entry in the integration worktree, siblings'
#     included; commits= counts subjects ending in (t<child_id>) anywhere in the
#     branch's history, so the base catching up with it hides nothing.
#
# Repair marker: .aitask-gates/<child_id>/integration_repair in the main
# checkout (local, gitignored) brackets a verification repair made in the
# shared worktree, so an interrupted one is never archived, aborted or
# re-planned over.
#   repair-open <child_id>     needs AGREE, mode=shared, wt=USABLE, no landing
#                              and no open / ambiguous marker
#   repair-paths <child_id> -- <path>...
#                              which of the files a repair wrote are to be
#                              committed. Needs an open marker and reads the
#                              worktree it names, wherever it is called from;
#                              refused unless that is still the registered one.
#                              Paths are relative to that worktree. One line each:
#                              KEEP:<path> | DROP:<bookkeeping|ignored|unchanged>|<path>
#                              A path that is outside the worktree, a directory or
#                              not known there, and a failed git call, exit 1 with
#                              nothing printed: they are never reported as a DROP.
#   repair-close <child_id> (--commit <sha> | --no-change) [-- <path>...]
#                              only from open; <sha> must be on the branch the
#                              marker names. With paths, refused while any of them
#                              would still be a KEEP.
#   repair-state <child_id>    whatever the resolver answers, gate included
# All three print the resulting state:
#   REPAIR:none | REPAIR:open|<ts>|<nonce>|<branch>|<worktree> | REPAIR:closed|<ts>|<sha|no-change> | REPAIR:ambiguous|<reason>
#     ambiguous = something is there that is not exactly one well-formed line,
#     or it cannot be read. Never reported as none.
#
# Exit codes: 0 result; 1 refusal or error (reason on stderr); 2 usage.
#
# Verbs still to come: followup-route (t2510_6), final-land and reconcile
# (t2510_5).

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/terminal_compat.sh
source "$SCRIPT_DIR/lib/terminal_compat.sh"
# shellcheck source=lib/task_utils.sh
source "$SCRIPT_DIR/lib/task_utils.sh"
# shellcheck source=lib/integration_fields.sh
source "$SCRIPT_DIR/lib/integration_fields.sh"
# shellcheck source=lib/atomic_write.sh
source "$SCRIPT_DIR/lib/atomic_write.sh"

usage() {
    sed -n '/^# Usage:/,/^# Task ids are/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' >&2
    echo "Run with --help for the output grammar." >&2
    exit 2
}
err() { echo "aitask_integration: $*" >&2; exit 1; }

# --- cleanup --------------------------------------------------------------------

_INT_SNAP_ROOT=""
_INT_LOCK_DIR=""
_INT_LOCK_TOKEN=""
_int_exit_trap() {
    if [[ -n "$_INT_LOCK_DIR" ]]; then
        stale_lock_release "$_INT_LOCK_DIR" "$_INT_LOCK_TOKEN" || true
        _INT_LOCK_DIR=""
    fi
    if [[ -n "$_INT_SNAP_ROOT" ]]; then
        rm -rf -- "$_INT_SNAP_ROOT" 2>/dev/null || true
    fi
    return 0
}
trap '_int_exit_trap' EXIT
ait_archive_rearm_exit_trap

# --- helpers --------------------------------------------------------------------

# Percent-encode a byte string (same alphabet as aitask_task_worktree.sh).
pct_encode() (
    LC_ALL=C
    s="$1" out=""
    for (( i = 0; i < ${#s}; i++ )); do
        c="${s:i:1}"
        case "$c" in
            [A-Za-z0-9._/~:@+-]) out+="$c" ;;
            *) out+="$(printf '%%%02X' "'$c")" ;;
        esac
    done
    printf '%s' "$out"
)

# found= field value: encoded only when it would break the line's grammar.
field_path() {
    local p="$1"
    if [[ "$p" == *'|'* || "$p" == *$'\n'* || "$p" == *$'\t'* || "$p" == *$'\r'* ]]; then
        pct_encode "$p"
    else
        printf '%s' "$p"
    fi
}

# normalize_id <raw> -> N or N_M on stdout; 1 on a malformed id.
normalize_id() {
    local id="${1#t}"
    [[ "$id" =~ ^[0-9]+(_[0-9]+)?$ ]] || return 1
    printf '%s' "$id"
}

# snap_root_init - create the snapshot root in the MAIN shell (snapshot runs
# inside $( ), where a global would be lost and the EXIT trap could not clean).
snap_root_init() {
    [[ -z "$_INT_SNAP_ROOT" ]] || return 0
    _INT_SNAP_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/aitask_integration.XXXXXX")" \
        || err "cannot create a temporary directory"
}

# snapshot <file> -> path of a private copy keeping the basename. The copy is
# the ONLY thing read afterwards: a read failure is an error, never "absent".
snapshot() {
    local file="$1" d
    d="$(mktemp -d "$_INT_SNAP_ROOT/s.XXXXXX")" || err "cannot create a temporary directory"
    if [[ -d "$file" ]] || ! cp -- "$file" "$d/$(basename -- "$file")" 2>/dev/null; then
        err "cannot read $file"
    fi
    printf '%s' "$d/$(basename -- "$file")"
}

# --- mode derivation ----------------------------------------------------------------

# mode_for <task_id> - sets MODE (NONE | INTEGRATION) and, for INTEGRATION:
#   I_BRANCH I_BASE I_TARGET I_PARENT I_PARENT_NAME
#   I_LANDING (none|intent|landed) I_LANDING_SHA I_LANDING_TS
#   E_REL E_ABS (the expected worktree path; E_ABS from the validated main root)
# Errors exit 1; never a silent NONE for something it could not read.
MODE=""
mode_for() {
    local id="$1" parent child_file parent_file snap st rest rc
    MODE=NONE
    I_BRANCH="" I_BASE="" I_TARGET="" I_PARENT="" I_PARENT_NAME="" I_MAIN_ROOT=""
    I_LANDING=none I_LANDING_SHA="" I_LANDING_TS=""
    E_REL="" E_ABS=""

    # 1. The rollout gate reads nothing.
    [[ "${AIT_INTEGRATION_PREVIEW:-}" == "1" ]] || return 0

    # The main root, proven to belong to THIS repository, comes before any other
    # answer: the legacy probe below inspects the (unchecked) main root's
    # aitasks/, and a --separate-git-dir gitdir nested in another project would
    # point it at that project. A same-repo success means the unchecked lookup
    # yields this same root, so the legacy answer is about this repository.
    rc=0
    AIT_WT_MAIN_ROOT=""
    ait_main_worktree_root "." --same-repo || rc=$?
    [[ "$rc" -eq 0 && -n "$AIT_WT_MAIN_ROOT" ]] \
        || err "cannot establish this repository's main checkout root (worktree layout not supported)"
    local main_root="$AIT_WT_MAIN_ROOT"

    # 2. Legacy mode never has integration branches.
    rc=0
    ait_task_data_is_legacy "$main_root" || rc=$?
    case "$rc" in
        0) return 0 ;;
        1) ;;
        *) err "cannot determine whether task data lives on the code branch (legacy or branch mode)" ;;
    esac

    parent="${id%%_*}"
    snap_root_init

    # 3-5. A child's own file must not carry a declaration.
    if [[ "$id" == *_* ]]; then
        child_file="$(resolve_task_file "$id")" || err "no task file for t$id"
        snap="$(snapshot "$child_file")" || exit 1
        if ! integration_frontmatter_unmentioned "$snap"; then
            st="$(integration_state "$snap")"
            [[ "$st" == "NONE" ]] \
                || err "t$id: integration metadata on a child task ($st); integration fields belong on the parent t$parent"
        fi
    fi

    parent_file="$(resolve_task_file "$parent")" || err "no task file for t$parent"
    snap="$(snapshot "$parent_file")" || exit 1

    # 6. Fast path: no integration key in either reader's sense.
    integration_frontmatter_unmentioned "$snap" && return 0

    # 7. The classifier, on the same bytes.
    st="$(integration_state "$snap")"
    case "$st" in
        NONE) return 0 ;;
        DECLARED:*)
            rest="${st#DECLARED:}"
            IFS='|' read -r I_BRANCH I_BASE I_TARGET <<<"$rest"
            ;;
        LANDING:*)
            rest="${st#LANDING:}"
            IFS='|' read -r I_LANDING I_LANDING_SHA I_LANDING_TS I_BRANCH I_BASE I_TARGET <<<"$rest"
            ;;
        INCONSISTENT:*|UNREADABLE:*)
            err "t$parent: integration metadata cannot be used ($st); fix it with ait update --integration-branch/--integration-base/--integration-target"
            ;;
        *) err "t$parent: unexpected classifier answer '$st'" ;;
    esac
    [[ -n "$I_BRANCH" && -n "$I_BASE" && -n "$I_TARGET" ]] \
        || err "t$parent: incomplete classifier answer '$st'"

    # 8. A branch equal to its base or target would bypass the isolation.
    [[ "$I_BRANCH" != "$I_BASE" ]] \
        || err "t$parent: integration_branch '$I_BRANCH' equals integration_base (alias:branch_is_base)"
    [[ "$I_BRANCH" != "$I_TARGET" ]] \
        || err "t$parent: integration_branch '$I_BRANCH' equals integration_target (alias:branch_is_target)"
    # The task-data branch is never an integration branch, base or target.
    local f
    for f in "$I_BRANCH" "$I_BASE" "$I_TARGET"; do
        [[ "$f" != "$AIT_DATA_BRANCH_NAME" ]] \
            || err "t$parent: '$f' is the task-data branch and cannot be used for integration (reserved:data_branch)"
    done

    I_PARENT="$parent"
    I_PARENT_NAME="$(basename -- "$parent_file" .md)"
    E_REL="aiwork/$I_PARENT_NAME"
    E_ABS="$main_root/$E_REL"
    I_MAIN_ROOT="$main_root"
    MODE=INTEGRATION
}

branch_exists() { git show-ref --verify --quiet "refs/heads/$1"; }

# owned_worktree_state - sets WT_STATE and WT_FOUND for I_PARENT_NAME / I_BRANCH
# against E_ABS. Shared by resolve, ensure and active-children so a reader is
# never told USABLE where ensure would refuse.
WT_STATE=""
WT_FOUND=""
WT_DEST_PROTECTED=false
owned_worktree_state() {
    local out rc=0 st path rec_canon e_canon
    out="$("$SCRIPT_DIR/aitask_task_worktree.sh" resolve "$I_PARENT_NAME" --branch "$I_BRANCH")" || rc=$?
    [[ "$rc" -eq 0 ]] || err "worktree classifier failed (exit $rc)"
    st="${out%% *}"
    path=""
    [[ "$out" == *" "* ]] && path="${out#* }"
    case "$st" in
        NONE|USABLE|STALE|LOCKED|MAIN|UNSAFE) ;;
        *) err "worktree classifier gave an unknown state '$out'" ;;
    esac
    WT_FOUND="$path"

    # A symlink at the expected leaf is never ours: canonicalization would
    # resolve it to whatever it points at.
    if [[ -L "$E_ABS" ]]; then
        WT_STATE=PATH_EXISTS
        return 0
    fi
    # The destination itself must be a place a worktree may live: aiwork/ (or
    # a parent) symlinked into the git dir, the data worktree or the crew area
    # is UNSAFE before anything is created -- the same verdict the classifier
    # would give the record afterwards. A symlinked external parent is fine.
    # Checked for EVERY state, a worktree registered elsewhere included: no
    # verdict -- and no recovery command such as `git worktree move` -- may ever
    # point into a protected destination. found= keeps the record as evidence.
    WT_DEST_PROTECTED=false
    if ait_worktree_path_protected "$E_ABS" "$I_MAIN_ROOT" "$(git rev-parse --path-format=absolute --git-common-dir)"; then
        WT_STATE=UNSAFE
        WT_DEST_PROTECTED=true
        [[ "$st" == NONE ]] && WT_FOUND=""
        return 0
    fi
    case "$st" in
        USABLE)
            rec_canon="$(ait_canon_path "$path" 2>/dev/null || true)"
            e_canon="$(ait_canon_path "$E_ABS" 2>/dev/null || true)"
            if [[ -n "$rec_canon" && "$rec_canon" == "$e_canon" ]]; then
                if branch_exists "$I_BRANCH"; then
                    WT_STATE=USABLE
                    WT_FOUND=""
                else
                    # Registered and checked out, but the ref is gone (deleted
                    # by hand): an inconsistent state, never recreated here.
                    WT_STATE=BRANCH_MISSING
                fi
            else
                WT_STATE=ELSEWHERE
            fi
            ;;
        STALE|LOCKED|MAIN|UNSAFE) WT_STATE="$st" ;;
        NONE)
            if branch_exists "$I_BRANCH"; then
                WT_STATE=BRANCH_EXISTS
            elif [[ -e "$E_ABS" || -L "$E_ABS" ]]; then
                WT_STATE=PATH_EXISTS
            else
                WT_STATE=NONE
            fi
            ;;
    esac
}

need_parent_id() {
    local raw="${1:-}" id
    id="$(normalize_id "$raw")" || { echo "aitask_integration: invalid task id '$raw'" >&2; usage; }
    [[ "$id" != *_* ]] || { echo "aitask_integration: '$raw' is a child id; this verb takes a parent id" >&2; usage; }
    printf '%s' "$id"
}

# --- resolve --------------------------------------------------------------------------

cmd_resolve() {
    [[ $# -eq 1 ]] || usage
    local id cut
    id="$(normalize_id "$1")" || { echo "aitask_integration: invalid task id '$1'" >&2; usage; }
    mode_for "$id"
    if [[ "$MODE" == NONE ]]; then
        echo NONE
        return 0
    fi
    cut=no
    branch_exists "$I_BRANCH" && cut=yes
    owned_worktree_state
    printf 'INTEGRATION:%s|%s|%s|parent=%s|worktree=%s|cut=%s|wt=%s|landing=%s|found=%s\n' \
        "$I_BRANCH" "$I_BASE" "$I_TARGET" "$I_PARENT" "$E_REL" "$cut" \
        "$WT_STATE" "$I_LANDING" "$(field_path "$WT_FOUND")"
}

# --- ensure ---------------------------------------------------------------------------

refuse() {
    # refuse <line> <recovery text...>
    local line="$1"; shift
    echo "REFUSED $line"
    [[ $# -eq 0 ]] || printf '%s\n' "$@" >&2
    exit 1
}

cmd_ensure() {
    [[ $# -eq 1 ]] || usage
    local id lock_dir t_branch t_base t_target t_landing out rc q_e q_b q_f
    id="$(need_parent_id "$1")"
    mode_for "$id"
    if [[ "$MODE" == NONE ]]; then
        echo NOT_INTEGRATION
        exit 1
    fi
    t_branch="$I_BRANCH" t_base="$I_BASE" t_target="$I_TARGET"
    t_landing="$I_LANDING|$I_LANDING_SHA|$I_LANDING_TS"

    # The parent's child-creation lock: child creation and the landing writer
    # hold it too, so the declaration and landing read under it are current.
    # Same retries and gc window as aitask_create.sh's acquire_child_lock.
    lock_dir="$(ait_lock_dir "child_${id}")" \
        || err "cannot resolve the child lock base for parent $id"
    if ! stale_lock_acquire "$lock_dir" 20 0.5 "child lock for parent $id (integration ensure)" \
            "$_STALE_LOCK_GC_WINDOW_DEFAULT"; then
        err "could not acquire the child creation lock for parent $id$(stale_lock_describe "$lock_dir")"
    fi
    _INT_LOCK_DIR="$lock_dir"
    _INT_LOCK_TOKEN="$STALE_LOCK_TOKEN"

    # Re-read under the lock; refuse rather than act on a stale tuple.
    mode_for "$id"
    [[ "$MODE" == INTEGRATION ]] || refuse "CHANGED mode" \
        "t$id is no longer in integration mode; re-run to act on the current settings"
    [[ "$I_BRANCH" == "$t_branch" ]] || refuse "CHANGED branch" "integration_branch changed while waiting; re-run"
    [[ "$I_BASE" == "$t_base" ]] || refuse "CHANGED base" "integration_base changed while waiting; re-run"
    [[ "$I_TARGET" == "$t_target" ]] || refuse "CHANGED target" "integration_target changed while waiting; re-run"
    [[ "$I_LANDING|$I_LANDING_SHA|$I_LANDING_TS" == "$t_landing" ]] \
        || refuse "CHANGED landing" "integration_landing changed while waiting; re-run"

    [[ "$I_LANDING" == none ]] || refuse "LANDING $E_REL" \
        "t$id already has an integration_landing record ($I_LANDING); the worktree is not (re)created after a landing — reconcile the landing first"

    q_e="$(printf '%q' "$E_ABS")"
    q_b="$(printf '%q' "$I_BRANCH")"
    owned_worktree_state
    q_f="$(printf '%q' "$WT_FOUND")"
    case "$WT_STATE" in
        USABLE)
            echo "EXISTS $E_REL" ;;
        ELSEWHERE)
            refuse "ELSEWHERE $WT_FOUND" \
                "branch '$I_BRANCH' is checked out at $WT_FOUND, not at $E_ABS." \
                "If that worktree is this parent's, move it back: git worktree move $q_f $q_e" \
                "Otherwise declare a different integration_branch."
            ;;
        STALE)
            refuse "STALE $WT_FOUND" \
                "the worktree record for '$I_BRANCH' points at a missing or prunable path, or at a directory that is no longer its checkout of that branch ($WT_FOUND)." \
                "If the directory was moved, re-link it: git worktree repair <new path>. Nothing was pruned."
            ;;
        LOCKED)
            refuse "LOCKED $WT_FOUND" \
                "the worktree holding '$I_BRANCH' is locked ($WT_FOUND)." \
                "Unlock it if that is intended: git worktree unlock $q_f"
            ;;
        MAIN)
            refuse "MAIN $WT_FOUND" \
                "branch '$I_BRANCH' is checked out in the main checkout; switch the main checkout to another branch first."
            ;;
        UNSAFE)
            local unsafe_at="${WT_FOUND:-$E_REL}"
            $WT_DEST_PROTECTED && unsafe_at="$E_REL"
            refuse "UNSAFE $unsafe_at" \
                "the worktree for '$I_BRANCH' is, or would be, at a path the helper never touches (control characters, the repository's git dir, the task-data worktree or the AgentCrew area; check where aiwork/ points). Nothing was created or changed; inspect 'git worktree list' by hand."
            ;;
        BRANCH_EXISTS)
            refuse "BRANCH_EXISTS $I_BRANCH" \
                "branch '$I_BRANCH' already exists with no worktree; it is never adopted automatically." \
                "Inspect the branch. If it is this parent's integration branch, run:" \
                "  git worktree add $q_e $q_b" \
                "and re-run. Otherwise declare a different integration_branch."
            ;;
        BRANCH_MISSING)
            refuse "BRANCH_MISSING $E_REL" \
                "$E_ABS is registered for '$I_BRANCH', but that branch no longer exists." \
                "Restore the branch (for example from 'git reflog') or remove the worktree by hand, then re-run. Nothing was changed."
            ;;
        PATH_EXISTS)
            refuse "PATH_EXISTS $E_REL" \
                "$E_ABS is occupied (another branch's worktree, a leftover directory, or a symlink)." \
                "Inspect it and move it away; nothing there was changed."
            ;;
        NONE)
            branch_exists "$I_BASE" || refuse "BASE_MISSING $I_BASE" \
                "integration_base '$I_BASE' is not a local branch; create or fetch it, then re-run."
            mkdir -p "$(dirname -- "$E_ABS")" || err "cannot create $(dirname -- "$E_ABS")"
            git worktree add -q -b "$I_BRANCH" "$E_ABS" "refs/heads/$I_BASE" >&2 \
                || err "git worktree add failed for $E_ABS"
            echo "CREATED $E_REL"
            ;;
        *) err "unexpected worktree state '$WT_STATE'" ;;
    esac

    rc=0
    out="$("$SCRIPT_DIR/aitask_init_data.sh" --link-worktree "$E_ABS")" || rc=$?
    if [[ "$rc" -ne 0 ]]; then
        err "linking the data layout into $E_ABS failed (the worktree is kept; re-run ensure to retry)${out:+: $out}"
    fi
    echo "DATA $out"

    if ! stale_lock_release "$_INT_LOCK_DIR" "$_INT_LOCK_TOKEN"; then
        _INT_LOCK_DIR=""
        err "child creation lock for parent $id not released — the parent key stays wedged (see warning above)"
    fi
    _INT_LOCK_DIR=""
}

# --- active-children --------------------------------------------------------------------

# count_dirty <dir> - staged + unstaged + untracked records; 1 on git failure.
count_dirty() {
    local dir="$1" tmp n=0 rec skip=false
    tmp="$(mktemp "${TMPDIR:-/tmp}/aitask_integration_st.XXXXXX")" || return 1
    if ! git -C "$dir" status --porcelain=v1 -z --untracked-files=all >"$tmp" 2>/dev/null; then
        rm -f "$tmp"
        return 1
    fi
    while IFS= read -r -d '' rec; do
        if $skip; then skip=false; continue; fi
        [[ -n "$rec" ]] || continue
        n=$((n + 1))
        case "${rec:0:2}" in
            R*|C*|?R|?C) skip=true ;;
        esac
    done <"$tmp"
    rm -f "$tmp"
    printf '%s' "$n"
}

# The child evidence scan (shared by active-children and final-status). ONE
# Python pass reads the child directory and every child's frontmatter -- and,
# with want_plans=1, the first plan header of each Implementing child -- through
# the shared YAML parser (task_yaml.parse_frontmatter), so quoted values read
# as their value. argv: <lib_dir> <task_dir> <plan_dir> <parent> <want_plans>
# <exclude child id|"">; the excluded child is skipped before anything is read.
# Output, one line per child file in child-number order, fields separated by
# \x1f (never a whitespace IFS character, which would collapse empty fields):
#   <child_id> <status> <plan path|""> <Worktree|""> <present|absent>
# A missing child directory is zero children and a missing plan is `absent`;
# anything that cannot be read or parsed (an inaccessible directory, an
# unreadable or frontmatter-less file, a non-scalar value) exits non-zero and
# prints nothing, so no partial evidence is ever published.
_INT_SCAN_PY='
import os, re, sys
sys.path = [p for p in sys.path if p not in ("", ".")]
sys.path.append(sys.argv[1])
try:
    import task_yaml
except Exception as exc:
    sys.stderr.write("the task YAML parser is unavailable (%s)\n" % exc)
    sys.exit(3)
task_dir, plan_dir, parent, want_plans = sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5] == "1"
exclude = sys.argv[6]

def listing(d):
    # Absent only when nothing at all is there (not even a dangling link) AND
    # the parent is a real, reachable directory; anything else is an error.
    try:
        return sorted(os.listdir(d))
    except FileNotFoundError:
        if os.path.lexists(d) or not os.path.isdir(os.path.dirname(d)):
            raise OSError("%s is unreachable (dangling link or missing parent)" % d)
        return []

def header(path):
    with open(path, encoding="utf-8") as f:
        raw = f.read()
    parsed = task_yaml.parse_frontmatter(raw, require_mapping=True)
    if parsed is None:
        raise ValueError("%s has no frontmatter" % path)
    return parsed[0]

def scalar(meta, key, path):
    v = meta.get(key)
    if v is None:
        return ""
    if isinstance(v, (dict, list)) or isinstance(v, bool):
        raise ValueError("%s: %s is not a plain value" % (path, key))
    v = str(v)
    if any(c in v for c in "\t\n\r\x1f"):
        raise ValueError("%s: %s holds a control character" % (path, key))
    return v

try:
    cdir = os.path.join(task_dir, "t" + parent)
    crx = re.compile(r"^t%s_([0-9]+)_.+\.md$" % re.escape(parent))
    children = []
    for name in listing(cdir):
        m = crx.match(name)
        if m:
            children.append((int(m.group(1)), m.group(1), name))
    children.sort()
    pdir = os.path.join(plan_dir, "p" + parent)
    plans = listing(pdir) if want_plans else []
    out = []
    for _, num, name in children:
        if parent + "_" + num == exclude:
            continue
        path = os.path.join(cdir, name)
        status = scalar(header(path), "status", path)
        plan, wt, state = "", "", "absent"
        if want_plans and status == "Implementing":
            prx = re.compile(r"^p%s_%s_.+\.md$" % (re.escape(parent), re.escape(num)))
            hits = [p for p in plans if prx.match(p)]
            if hits:
                plan = os.path.join(pdir, hits[0])
                wt = scalar(header(plan), "Worktree", plan)
                state = "present"
        out.append("\x1f".join((parent + "_" + num, status, plan, wt, state)))
except Exception as exc:
    sys.stderr.write("%s\n" % exc)
    sys.exit(1)
for line in out:
    print(line)
'

# scan_children <want_plans 0|1> [<exclude>] - sets SCAN_OUT for I_PARENT; errors exit 1.
SCAN_OUT=""
scan_children() {
    local py rc=0 errf
    py="$(resolve_python 2>/dev/null)" || err "the child scan needs python3 with PyYAML (ait setup repairs it)"
    errf="$_INT_SNAP_ROOT/scan.err"
    SCAN_OUT="$("$py" -B -c "$_INT_SCAN_PY" "$SCRIPT_DIR/lib" "$TASK_DIR" "$PLAN_DIR" \
        "$I_PARENT" "$1" "${2:-}" 2>"$errf")" || rc=$?
    [[ "$rc" -eq 0 ]] || err "cannot read the children of t$I_PARENT: $(cat "$errf" 2>/dev/null)"
}

cmd_active_children() {
    [[ $# -ge 1 ]] || usage
    local id exclude="" cid status plan mode wt pstate n=0 dirty evidence=""
    id="$(need_parent_id "$1")"; shift
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --exclude)
                [[ $# -ge 2 ]] || usage
                exclude="$(normalize_id "$2")" || usage
                shift 2 ;;
            *) usage ;;
        esac
    done
    mode_for "$id"
    if [[ "$MODE" == NONE ]]; then
        echo NOT_INTEGRATION
        exit 1
    fi
    scan_children 1 "$exclude"
    while IFS=$'\x1f' read -r cid status plan wt pstate; do
        [[ -n "$cid" ]] || continue
        [[ "$cid" != "$exclude" ]] || continue
        [[ "$status" == Implementing ]] || continue
        if [[ "$pstate" != present ]]; then mode=unknown
        elif [[ -z "$wt" ]]; then mode=none
        elif [[ "$wt" == "$E_REL" ]]; then mode=shared
        else mode=own
        fi
        evidence+="ACTIVE:$cid|$mode|$plan"$'\n'
        n=$((n + 1))
    done <<<"$SCAN_OUT"
    if [[ "$n" -gt 0 ]]; then printf '%s' "$evidence"; else echo NONE; fi

    owned_worktree_state
    case "$WT_STATE" in
        USABLE)
            if dirty="$(count_dirty "$E_ABS")"; then
                echo "DIRTY:$dirty"
            else
                echo "DIRTY:unknown:git_failed"
            fi
            ;;
        NONE) echo "DIRTY:no_worktree" ;;
        *)    echo "DIRTY:unknown:$WT_STATE" ;;
    esac
}

# --- final-status ------------------------------------------------------------------------

tip_of() {
    git rev-parse --verify --quiet "refs/heads/$1^{commit}" 2>/dev/null || echo missing
}

ancestry() {
    # ancestry <ancestor> <descendant> -> yes | no | unknown
    local rc=0
    git merge-base --is-ancestor "$1" "$2" >/dev/null 2>&1 || rc=$?
    case "$rc" in
        0) echo yes ;;
        1) echo no ;;
        *) echo unknown ;;
    esac
}

cmd_final_status() {
    [[ $# -eq 1 ]] || usage
    local id cid status rest pending=0 itip ttip counts ahead behind evidence=""
    id="$(need_parent_id "$1")"
    mode_for "$id"
    if [[ "$MODE" == NONE ]]; then
        echo NOT_INTEGRATION
        exit 1
    fi
    scan_children 0
    while IFS=$'\x1f' read -r cid status rest; do
        [[ -n "$cid" ]] || continue
        evidence+="CHILD:$cid|$status"$'\n'
        case "$status" in
            Done|Folded) ;;
            *) pending=$((pending + 1)) ;;
        esac
    done <<<"$SCAN_OUT"
    printf '%s' "$evidence"
    echo "PENDING:$pending"

    itip="$(tip_of "$I_BRANCH")"
    ttip="$(tip_of "$I_TARGET")"
    echo "INTEGRATION_TIP:$itip"
    echo "TARGET_TIP:$ttip"
    if [[ "$itip" != missing && "$ttip" != missing ]]; then
        echo "TARGET_IN_INTEGRATION:$(ancestry "$ttip" "$itip")"
        if counts="$(git rev-list --left-right --count "$itip...$ttip" 2>/dev/null)"; then
            read -r ahead behind <<<"$counts"
            echo "AHEAD_BEHIND:$ahead|$behind"
        else
            echo "AHEAD_BEHIND:unknown"
        fi
    else
        echo "TARGET_IN_INTEGRATION:unknown"
        echo "AHEAD_BEHIND:unknown"
    fi

    echo "LANDING:$I_LANDING|$I_LANDING_SHA|$I_LANDING_TS"
    if [[ "$I_LANDING" == none ]]; then
        echo "LANDING_IN_TARGET:n/a"
    elif [[ "$ttip" == missing ]] || ! integration_commit_exists "$I_LANDING_SHA"; then
        echo "LANDING_IN_TARGET:unknown"
    else
        echo "LANDING_IN_TARGET:$(ancestry "$I_LANDING_SHA" "$ttip")"
    fi
}

# --- child-plan ---------------------------------------------------------------------------

need_child_id() {
    local raw="${1:-}" id
    id="$(normalize_id "$raw")" || { echo "aitask_integration: invalid task id '$raw'" >&2; usage; }
    [[ "$id" == *_* ]] || { echo "aitask_integration: '$raw' is a parent id; this verb takes a child id" >&2; usage; }
    printf '%s' "$id"
}

# child_plan_header <child_id> - sets PLAN_FOUND and the H_* fields from the
# first frontmatter block of the child's plan. Read as literal `Key: value`
# lines, first occurrence wins, exactly as the workflow's own `sed | head -n1`
# readers do: the YAML parser would refuse a header those readers accept, and
# this runs for every child task with the gate closed. A plan that is there but
# cannot be read is an error, never "absent".
PLAN_FOUND=false
H_PARENT="" H_BASE="" H_OUTPUT="" H_WORKTREE="" H_BRANCH=""
child_plan_header() {
    local id="$1" dir f line first=true closed=false
    PLAN_FOUND=false
    H_PARENT="" H_BASE="" H_OUTPUT="" H_WORKTREE="" H_BRANCH=""
    dir="$PLAN_DIR/p${id%%_*}"
    [[ -e "$PLAN_DIR" || -L "$PLAN_DIR" ]] || return 0
    if [[ ! -e "$dir" ]]; then
        [[ ! -L "$dir" && -x "$PLAN_DIR" ]] || err "cannot read $dir"
        return 0
    fi
    [[ -d "$dir" && -r "$dir" && -x "$dir" ]] || err "cannot read $dir"
    for f in "$dir/p${id}_"*.md; do
        [[ -e "$f" || -L "$f" ]] || continue
        [[ -f "$f" && -r "$f" ]] || err "cannot read $f"
        PLAN_FOUND=true
        while IFS= read -r line || [[ -n "$line" ]]; do
            # A CRLF plan, or one with trailing blanks, is still an integration
            # plan: reading it as an ordinary one would allow a teardown.
            line="${line%"${line##*[![:space:]]}"}"
            if $first; then
                line="${line#$'\xef\xbb\xbf'}"
                [[ "$line" == "---" ]] || break
                first=false
                continue
            fi
            if [[ "$line" == "---" ]]; then closed=true; break; fi
            case "$line" in
                "Integration parent: "*) [[ -n "$H_PARENT" ]]   || H_PARENT="${line#Integration parent: }" ;;
                "Base branch: "*)        [[ -n "$H_BASE" ]]     || H_BASE="${line#Base branch: }" ;;
                "Output branch: "*)      [[ -n "$H_OUTPUT" ]]   || H_OUTPUT="${line#Output branch: }" ;;
                "Worktree: "*)           [[ -n "$H_WORKTREE" ]] || H_WORKTREE="${line#Worktree: }" ;;
                "Branch: "*)             [[ -n "$H_BRANCH" ]]   || H_BRANCH="${line#Branch: }" ;;
            esac
        done <"$f" || err "cannot read $f"
        # Everything after an unclosed opener would count as header.
        $first || $closed || err "the header of $f opens with '---' but is never closed"
        return 0
    done
}

# child_plan_state <child_id> <approved 0|1> - sets CP_ANSWER (NONE | FRESH |
# AGREE | DISAGREE), CP_REASON, CP_MODE, CP_OWN; after an INTEGRATION answer
# also CP_CUT and the worktree state.
CP_ANSWER="" CP_REASON="" CP_MODE="-" CP_OWN=ok CP_CUT=no
child_plan_state() {
    local id="$1" approved="$2" child_file snap stem marker
    CP_ANSWER="" CP_REASON="" CP_MODE="-" CP_OWN=ok CP_CUT=no
    mode_for "$id"
    child_plan_header "$id"
    if [[ "$MODE" == NONE ]]; then
        if [[ -z "$H_PARENT" ]]; then
            CP_ANSWER=NONE
        else
            CP_ANSWER=DISAGREE CP_REASON=declaration_removed
        fi
        return 0
    fi

    child_file="$(resolve_task_file "$id")" || err "no task file for t$id"
    stem="$(basename -- "$child_file" .md)"
    [[ "$I_BRANCH" != "aitask/$stem" ]] || CP_OWN=collision
    ! branch_exists "$I_BRANCH" || CP_CUT=yes
    owned_worktree_state

    if [[ -z "$H_PARENT" ]]; then
        if $PLAN_FOUND && [[ "$approved" != 1 ]]; then
            snap="$(snapshot "$child_file")" || exit 1
            marker="$(read_yaml_field "$snap" plan_approved_at)" || err "cannot read $child_file"
            [[ -z "$marker" ]] || approved=1
        fi
        if $PLAN_FOUND && [[ "$approved" == 1 ]]; then
            CP_ANSWER=DISAGREE CP_REASON=declaration_added_after_approval
        else
            CP_ANSWER=FRESH
        fi
        return 0
    fi

    CP_ANSWER=DISAGREE
    if [[ "$H_PARENT" != "t$I_PARENT" ]]; then
        CP_REASON=parent_changed
    elif [[ "$H_BASE" != "$I_BRANCH" || "$H_OUTPUT" != "$I_BRANCH" ]]; then
        CP_REASON=branch_changed
    elif [[ "$H_WORKTREE" == "$E_REL" && "$H_BRANCH" == "$I_BRANCH" ]]; then
        CP_ANSWER=AGREE CP_MODE=shared
    elif [[ "$H_WORKTREE" == "aiwork/$stem" && "$H_BRANCH" == "aitask/$stem" ]]; then
        if [[ "$CP_OWN" == collision ]]; then
            CP_REASON=branch_collision
        else
            CP_ANSWER=AGREE CP_MODE=own
        fi
    else
        CP_REASON=mode_unrecognised
    fi
}

cmd_child_plan() {
    [[ $# -ge 1 && $# -le 2 ]] || usage
    local id approved=0 header resolver drift_base drift_output
    id="$(need_child_id "$1")"
    if [[ $# -eq 2 ]]; then
        [[ "$2" == --approved ]] || usage
        approved=1
    fi
    child_plan_state "$id" "$approved"
    case "$CP_ANSWER" in
        NONE) echo NONE ;;
        DISAGREE)
            header="$(field_path "${H_PARENT:-none},$H_BASE,$H_OUTPUT,$H_WORKTREE,$H_BRANCH")"
            resolver=NONE
            [[ "$MODE" == NONE ]] || resolver="t$I_PARENT,$I_BRANCH,$I_BRANCH,$E_REL"
            printf 'DISAGREE:%s|header=%s|resolver=%s\n' "$CP_REASON" "$header" "$(field_path "$resolver")"
            ;;
        *)
            drift_base="$I_BRANCH" drift_output="-"
            if [[ "$CP_CUT" == no ]]; then
                drift_base="$I_BASE"
                [[ "$I_TARGET" == "$I_BASE" ]] || drift_output="$I_TARGET"
            fi
            printf 'INTEGRATION:%s|mode=%s|branch=%s|base=%s|target=%s|parent=%s|worktree=%s|cut=%s|wt=%s|landing=%s|own=%s|drift_base=%s|drift_output=%s\n' \
                "$CP_ANSWER" "$CP_MODE" "$I_BRANCH" "$I_BASE" "$I_TARGET" "$I_PARENT" "$E_REL" \
                "$CP_CUT" "$WT_STATE" "$I_LANDING" "$CP_OWN" "$drift_base" "$drift_output"
            ;;
    esac
}

# --- repair marker ------------------------------------------------------------------------

_RE_ISO='[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z'
_RE_NAME='[A-Za-z0-9._/-]+'

# repair_marker_path <child_id> - sets REPAIR_FILE under the main checkout.
# In a layout whose main root cannot be proven no integration worktree -- and
# so no marker -- can exist; this checkout's own root is used there, so an
# ordinary task in such a repository is answered `none`, not refused.
REPAIR_FILE=""
repair_marker_path() {
    local root rc=0
    AIT_WT_MAIN_ROOT=""
    ait_main_worktree_root "." --same-repo || rc=$?
    if [[ "$rc" -eq 0 && -n "$AIT_WT_MAIN_ROOT" ]]; then
        root="$AIT_WT_MAIN_ROOT"
    else
        root="$(git rev-parse --show-toplevel 2>/dev/null)" || root="$(pwd -P)"
    fi
    REPAIR_FILE="$root/.aitask-gates/$1/integration_repair"
}

# repair_read <child_id> - sets RP_STATE (none|open|closed|ambiguous) and RP_*.
# `none` needs proof: every directory on the way is absent or searchable, and
# nothing at all is at the path. The size comparison rejects a missing newline,
# a second line and an embedded NUL in one test.
RP_STATE="" RP_REASON="" RP_TS="" RP_NONCE="" RP_BRANCH="" RP_WT="" RP_RESULT=""
repair_read() {
    local dir size line=""
    local LC_ALL=C
    RP_STATE=ambiguous RP_REASON="" RP_TS="" RP_NONCE="" RP_BRANCH="" RP_WT="" RP_RESULT=""
    repair_marker_path "$1"
    for dir in "${REPAIR_FILE%/*/*}" "${REPAIR_FILE%/*}"; do
        if [[ ! -e "$dir" && ! -L "$dir" ]]; then
            RP_STATE=none
            return 0
        fi
        if [[ ! -d "$dir" || ! -x "$dir" ]]; then
            RP_REASON=unreadable_directory
            return 0
        fi
    done
    if [[ ! -e "$REPAIR_FILE" && ! -L "$REPAIR_FILE" ]]; then
        RP_STATE=none
        return 0
    fi
    if [[ -L "$REPAIR_FILE" || ! -f "$REPAIR_FILE" ]]; then
        RP_REASON=not_a_file
        return 0
    fi
    if ! size="$(wc -c 2>/dev/null <"$REPAIR_FILE")"; then
        RP_REASON=unreadable
        return 0
    fi
    IFS= read -r line 2>/dev/null <"$REPAIR_FILE" || true
    if [[ "$size" -ne $(( ${#line} + 1 )) ]]; then
        RP_REASON=malformed
        return 0
    fi
    if [[ "$line" =~ ^open\ ($_RE_ISO)\ ([0-9a-f]{12})\ ($_RE_NAME)\ ($_RE_NAME)$ ]]; then
        RP_STATE=open RP_TS="${BASH_REMATCH[1]}" RP_NONCE="${BASH_REMATCH[2]}"
        RP_BRANCH="${BASH_REMATCH[3]}" RP_WT="${BASH_REMATCH[4]}"
    elif [[ "$line" =~ ^closed\ ($_RE_ISO)\ ([0-9a-f]{40}|[0-9a-f]{64}|no-change)$ ]]; then
        RP_STATE=closed RP_TS="${BASH_REMATCH[1]}" RP_RESULT="${BASH_REMATCH[2]}"
    else
        RP_REASON=malformed
    fi
}

repair_print() {
    case "$RP_STATE" in
        none)      echo "REPAIR:none" ;;
        open)      echo "REPAIR:open|$RP_TS|$RP_NONCE|$RP_BRANCH|$RP_WT" ;;
        closed)    echo "REPAIR:closed|$RP_TS|$RP_RESULT" ;;
        ambiguous) echo "REPAIR:ambiguous|$RP_REASON" ;;
    esac
}

cmd_repair_state() {
    [[ $# -eq 1 ]] || usage
    local id
    id="$(need_child_id "$1")"
    repair_read "$id"
    repair_print
}

cmd_repair_open() {
    [[ $# -eq 1 ]] || usage
    local id nonce
    id="$(need_child_id "$1")"
    repair_read "$id"
    case "$RP_STATE" in
        none|closed) ;;
        *) err "t$id: a repair is already recorded as $RP_STATE ($REPAIR_FILE); resolve it first" ;;
    esac
    child_plan_state "$id" 0
    [[ "$CP_ANSWER" == AGREE && "$CP_MODE" == shared ]] \
        || err "t$id: a repair needs a plan that agrees with the parent in shared mode (got $CP_ANSWER${CP_REASON:+:$CP_REASON} mode=$CP_MODE)"
    [[ "$WT_STATE" == USABLE ]] || err "t$id: the integration worktree is not usable (wt=$WT_STATE)"
    [[ "$I_LANDING" == none ]] || err "t$id: the integration branch has a landing record ($I_LANDING)"
    [[ "$I_BRANCH" =~ ^$_RE_NAME$ && "$E_REL" =~ ^$_RE_NAME$ ]] \
        || err "t$id: branch '$I_BRANCH' or worktree '$E_REL' cannot be recorded (allowed: A-Z a-z 0-9 . _ / -)"
    nonce="$(od -An -N6 -tx1 /dev/urandom | tr -d ' \n')"
    [[ "$nonce" =~ ^[0-9a-f]{12}$ ]] || err "cannot generate a repair id"
    # The first record of a task in this checkout: its directory may not exist.
    mkdir -p "${REPAIR_FILE%/*}" || err "cannot create ${REPAIR_FILE%/*}"
    ait_atomic_write_text_nofollow "$REPAIR_FILE" \
        "open $(date -u +%Y-%m-%dT%H:%M:%SZ) $nonce $I_BRANCH $E_REL" \
        || err "cannot write $REPAIR_FILE"
    repair_read "$id"
    [[ "$RP_STATE" == open && "$RP_NONCE" == "$nonce" ]] || err "t$id: the repair marker did not read back as open"
    repair_print
}

# repair_filter <child_id> <path>... - sets RF_KEEP and RF_OUT from the worktree
# the open marker names. Every doubt is an error, never a DROP: a dropped path is
# one the workflow leaves uncommitted.
RF_KEEP=() RF_OUT=()
repair_filter() {
    local id="$1" root p rc st; shift
    RF_KEEP=() RF_OUT=()
    # The resolver's own identity check, fed from the marker because the
    # declaration may have changed since. Path and branch name alone would accept
    # an unrelated clone put where the registered worktree used to be.
    I_MAIN_ROOT="${REPAIR_FILE%/.aitask-gates/*}"
    I_BRANCH="$RP_BRANCH" I_PARENT_NAME="${RP_WT##*/}" E_REL="$RP_WT" E_ABS="$I_MAIN_ROOT/$RP_WT"
    owned_worktree_state
    [[ "$WT_STATE" == USABLE ]] \
        || err "t$id: '$E_ABS' is not the registered worktree of '$RP_BRANCH' (wt=$WT_STATE${WT_FOUND:+, found=$WT_FOUND})"
    root="$E_ABS"
    for p in "$@"; do
        case "/$p/" in
            //*|*/../*|*/./*) err "t$id: '$p' is not a path relative to the integration worktree" ;;
            "/$RP_WT/"*)      err "t$id: '$p': give the path relative to $RP_WT" ;;
        esac
        [[ "$p" != *$'\n'* ]] || err "t$id: a path with a newline cannot be handled"
        case "$p" in
            .aitask-gates/*|aitasks/*|aiplans/*|.aitask-data/*) RF_OUT+=("DROP:bookkeeping|$p"); continue ;;
        esac
        [[ ! -d "$root/$p" || -L "$root/$p" ]] || err "t$id: '$p' is a directory; name the files"
        # Status before the ignore rules: a tracked file can match one too, and
        # once `git rm` took it out of the index check-ignore calls it ignored.
        st="$(git -C "$root" status --porcelain=v1 --untracked-files=all -- ":(literal)$p" 2>/dev/null)" \
            || err "t$id: git status failed for '$p'"
        if [[ -n "$st" ]]; then
            RF_KEEP+=("$p"); RF_OUT+=("KEEP:$p")
            continue
        fi
        rc=0
        git -C "$root" check-ignore -q -- "$p" 2>/dev/null || rc=$?
        case "$rc" in
            0) RF_OUT+=("DROP:ignored|$p"); continue ;;
            1) ;;
            *) err "t$id: git check-ignore failed for '$p'" ;;
        esac
        if [[ -n "$(git -C "$root" ls-files -- ":(literal)$p" 2>/dev/null)" ]] \
            || git -C "$root" cat-file -e "HEAD:$p" 2>/dev/null \
            || committed_away "$root" "$p"; then
            RF_OUT+=("DROP:unchanged|$p")
        else
            err "t$id: '$p' does not exist in $RP_WT; correct the path, or leave it out if the repair removed it again"
        fi
    done
}
# committed_away <worktree> <path> - a deletion that has been committed.
committed_away() {
    [[ -n "$(git -C "$1" log -1 --format=%H HEAD -- ":(literal)$2" 2>/dev/null)" ]]
}

cmd_repair_paths() {
    [[ $# -ge 3 && "$2" == -- ]] || usage
    local id
    id="$(need_child_id "$1")"
    shift 2
    repair_read "$id"
    [[ "$RP_STATE" == open ]] || err "t$id: no open repair (state: $RP_STATE)"
    repair_filter "$id" "$@"
    printf '%s\n' "${RF_OUT[@]}"
}

cmd_repair_close() {
    [[ $# -ge 2 ]] || usage
    local id result sha
    id="$(need_child_id "$1")"
    case "$2" in
        --no-change) result=no-change; shift 2 ;;
        --commit)    [[ $# -ge 3 && -n "$3" ]] || usage; result="$3"; shift 3 ;;
        *) usage ;;
    esac
    if [[ $# -gt 0 ]]; then
        [[ "$1" == -- && $# -ge 2 ]] || usage
        shift
    fi
    repair_read "$id"
    [[ "$RP_STATE" == open ]] || err "t$id: no open repair to close (state: $RP_STATE)"
    # The marker's own branch, not the resolver's: the close must work after the
    # declaration changed.
    if [[ "$result" != no-change ]]; then
        sha="$(git rev-parse --verify --quiet --end-of-options "$result^{commit}")" \
            || err "t$id: '$result' is not a commit"
        [[ "$(ancestry "$sha" "refs/heads/$RP_BRANCH")" == yes ]] \
            || err "t$id: commit $sha is not on '$RP_BRANCH'"
        result="$sha"
    fi
    if [[ $# -gt 0 ]]; then
        repair_filter "$id" "$@"
        [[ ${#RF_KEEP[@]} -eq 0 ]] || err "t$id: the repair of '${RF_KEEP[0]}' is not committed yet"
    fi
    ait_atomic_write_text_nofollow "$REPAIR_FILE" \
        "closed $(date -u +%Y-%m-%dT%H:%M:%SZ) $result" \
        || err "cannot write $REPAIR_FILE"
    repair_read "$id"
    [[ "$RP_STATE" == closed && "$RP_RESULT" == "$result" ]] \
        || err "t$id: the repair marker did not read back as closed"
    repair_print
}

# --- child-edits --------------------------------------------------------------------------

cmd_child_edits() {
    [[ $# -eq 1 ]] || usage
    local id uncommitted=unknown commits=unknown verdict subjects
    id="$(need_child_id "$1")"
    repair_read "$id"
    mode_for "$id"
    if [[ "$MODE" == NONE ]]; then
        case "$RP_STATE" in
            none|closed) echo NONE; return 0 ;;
        esac
    else
        owned_worktree_state
        case "$WT_STATE" in
            USABLE) uncommitted="$(count_dirty "$E_ABS")" || uncommitted=unknown ;;
            NONE)   uncommitted=0 ;;
        esac
        if ! branch_exists "$I_BRANCH"; then
            [[ "$WT_STATE" == BRANCH_MISSING ]] || commits=0
        elif subjects="$(git log --fixed-strings --grep="(t$id)" --format=%s "refs/heads/$I_BRANCH" 2>/dev/null)"; then
            commits="$(awk -v s="(t$id)" \
                'length($0) >= length(s) && substr($0, length($0) - length(s) + 1) == s { n++ } END { print n + 0 }' \
                <<<"$subjects")"
        fi
    fi
    if [[ "$RP_STATE" == open || "$RP_STATE" == ambiguous ]]; then verdict=started
    elif [[ "$uncommitted" != unknown && "$uncommitted" -gt 0 ]]; then verdict=started
    elif [[ "$commits" != unknown && "$commits" -gt 0 ]]; then verdict=started
    elif [[ "$uncommitted" == unknown || "$commits" == unknown ]]; then verdict=unknown
    else verdict=none
    fi
    echo "CHILD_EDITS:$verdict|uncommitted=$uncommitted|commits=$commits|repair=$RP_STATE"
}

# --- dispatch ----------------------------------------------------------------------------

[[ $# -ge 1 ]] || usage
cmd="$1"; shift
case "$cmd" in
    resolve)          cmd_resolve "$@" ;;
    ensure)           cmd_ensure "$@" ;;
    active-children)  cmd_active_children "$@" ;;
    final-status)     cmd_final_status "$@" ;;
    child-plan)       cmd_child_plan "$@" ;;
    child-edits)      cmd_child_edits "$@" ;;
    repair-open)      cmd_repair_open "$@" ;;
    repair-paths)     cmd_repair_paths "$@" ;;
    repair-close)     cmd_repair_close "$@" ;;
    repair-state)     cmd_repair_state "$@" ;;
    -h|--help|help)   sed -n '2,/^set -euo pipefail/p' "${BASH_SOURCE[0]}" | sed '$d' | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "aitask_integration: unknown verb '$cmd'" >&2; usage ;;
esac
