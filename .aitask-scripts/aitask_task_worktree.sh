#!/usr/bin/env bash
# aitask_task_worktree.sh - Record-aware resolution and teardown of a TASK worktree.
#
# Scope: task worktrees only - the `aitask/<task_name>` branch and whatever
# worktree currently holds it. NOT the `.aitask-data` worktree (see `ait git` /
# `ait git-health`) and NOT agentcrew worktrees (see aitask_crew_cleanup.sh).
#
# This is the single canonical classifier for "where does this task's worktree
# actually live". Step 7's deferred fork, the Re-entry Routing reuse check and
# the Task Abort / Step 9 teardown all read it, so a worktree that was moved out
# of aiwork/<task_name> can never be found by one and missed by another (t1548).
#
# Safety contract:
#   * NEVER runs `git worktree prune`. Prune is repo-global: it would discard
#     administrative metadata for unrelated stale worktrees that crash recovery
#     or another task depends on. Worse, pruning a *matching* stale record is
#     what lets the subsequent `git branch -d` succeed, stranding the user's
#     manually-moved directory with no branch pointing at its work.
#   * NEVER uses `git branch -D`. An abort must not silently destroy commits.
#   * NEVER follows a `gitdir:` pointer stored inside a directory it is about to
#     delete. Administrative metadata is resolved from git's own registry only.
#   * Refuses (rather than guesses) whenever git itself is refusing.
#   * NEVER knowingly removes a checkout at aiwork/<task_name> that is not the
#     worktree resolved for the task. That conventional path is a fallback for a
#     leftover directory only, and two guards protect it: git's worktree listing,
#     and, directly before the `rm -rf`, the directory's own `.git`. The same
#     `.git` check applies before a task worktree that encloses that path is
#     removed. It covers what the listing cannot: a worktree moved there by hand,
#     another repository's checkout, a registration made after the listing was
#     read. It narrows that last race and does not close it: a checkout created
#     between the check and the removal, or whose `.git` is not written yet, is
#     lost.
#
# Usage:
#   aitask_task_worktree.sh resolve <task_name> [--branch <name>]
#   aitask_task_worktree.sh remove  <task_name> [--force] [--strict] [--branch <name>]
#                                   [--merged-into <branch>]
#
#   --branch <name>  classify / remove the worktree holding branch <name>
#             (a branch name, not refs/heads/...) instead of aitask/<task_name>.
#             Used for a parent's integration branch (t2510_2). With --branch,
#             `remove` touches ONLY the registered worktree bound to <name>: the
#             conventional aiwork/<task_name> fallback is never added, not even
#             for a leftover directory, because only git's registry says which
#             directory belongs to <name>. An invalid name is a usage error
#             (exit 2).
#             The main worktree root is resolved with a same-repository check
#             (lib/data_symlinks.sh ait_main_worktree_root --same-repo); a root
#             that cannot be proven is an environment error (exit 3).
#   --merged-into <branch>   (remove only) the branch being deleted was merged
#             into <branch>, which another worktree has checked out, not into the
#             main checkout's HEAD. It must be an ancestor of <branch>, and
#             `git branch -d` then runs in that worktree, so git's own merged and
#             in-use checks still apply. Same name rules as --branch.
#
# resolve - prints exactly one line, state first and path last:
#   NONE
#   USABLE <path>    record matches, path is a directory
#   STALE  <path>    record matches but is prunable / its path is not a directory,
#                    or the directory there is not that registration's checkout
#                    of the branch (its git dir or HEAD disagree: moved/swapped)
#   LOCKED <path>    record carries a `locked` line
#   MAIN   <path>    the matching record IS the main worktree (git lists it first;
#                    a submodule's main record names its gitdir, not its checkout)
#   UNSAFE <pct-encoded-path>   path contains TAB / newline / CR, or is protected:
#                    the git common dir or inside it, an ancestor of it or of the
#                    main root, or the `.aitask-data` worktree
#
# remove - tears down, re-verifies, then prints three lines:
#   WORKTREE_NONE | WORKTREE_REMOVED <path> | WORKTREE_KEPT <reason> <path>
#   BRANCH_NONE   | BRANCH_DELETED <branch> | BRANCH_KEPT <reason> <branch>
#   CLEAN | PRESERVED | RESIDUE
#
#   worktree reasons: stale_record locked main_worktree dirty unsafe_path
#                     nested_worktree other_worktree unregistered_checkout
#                     symlink_to_checkout unknown
#     nested_worktree: another registered worktree (e.g. an AgentCrew worktree
#     created inside this one) lies beneath the named target, so THAT target
#     is kept. Other candidates in the same run (e.g. an unregistered
#     conventional leftover) are still processed.
#     unsafe_path: as UNSAFE above, and the path is percent-encoded here too.
#     The next three are about the conventional aiwork/<task_name> path only, and
#     what they name was not touched. A symlink there, or an unsafe_path, is
#     reported as such, whatever else would apply:
#     other_worktree: git has a worktree registered there that is not the one
#     resolved for this task (another branch's, or one with a detached HEAD).
#     unregistered_checkout: a directory whose own `.git` suggests a checkout,
#     with no registration there in the listing this run read. When it lies
#     inside the task's own worktree, that worktree is kept too, and the path
#     printed is the checkout's real one.
#     symlink_to_checkout: the path is a symlink to a checkout, or to a directory
#     with a registered worktree in it. That is elsewhere, where it belongs; only
#     the link is in the way.
#   branch   reasons: checked_out skipped unmerged_into:<ref> unknown
#                     target_not_checked_out:<branch> (--merged-into only)
#
#   --force   pass --force to `git worktree remove` (abort semantics: discard).
#             Omit it for Step 9, where uncommitted work must still block removal.
#   --strict  only CLEAN exits 0; PRESERVED and RESIDUE exit 1. Step 9 uses this
#             so a surviving branch blocks archival instead of being a line of
#             stdout the caller is merely asked to read.
#
# Exit codes:
#   0  resolve: any state.  remove: CLEAN, or PRESERVED without --strict.
#   1  remove: RESIDUE, or PRESERVED with --strict.
#   2  usage error.
#   3  environment error (not a git repository, bare repository, git failed).
#
# On exit 2 and 3 stdout is EMPTY and the diagnostic goes to stderr: a producer
# failure is its own state, never reported as NONE or CLEAN. Callers MUST keep
# the exit status - `read -r state path <<<"$(...)"` succeeds with an empty
# state on a failed run, so an empty parse is indistinguishable from a result
# unless the status is checked. Tests pin the empty-stdout property.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# shellcheck source=.aitask-scripts/lib/terminal_compat.sh
source "$SCRIPT_DIR/lib/terminal_compat.sh"
# shellcheck source=.aitask-scripts/lib/data_symlinks.sh
source "$SCRIPT_DIR/lib/data_symlinks.sh"

envdie() { echo "aitask_task_worktree: $1" >&2; exit 3; }
usage() {
    cat <<'EOF' >&2
Usage:
  aitask_task_worktree.sh resolve <task_name> [--branch <name>]
  aitask_task_worktree.sh remove  <task_name> [--force] [--strict] [--branch <name>]
                                  [--merged-into <branch>]

  --branch <name>  act on the worktree holding branch <name> instead of
                   aitask/<task_name>; remove never falls back to the
                   conventional aiwork/<task_name> path with this option.
  --merged-into <branch>
                   check and delete the branch against <branch>, in the worktree
                   that has it checked out, instead of the main checkout's HEAD.
EOF
    exit 2
}

# --- Argument parsing -------------------------------------------------------

[[ $# -ge 2 ]] || usage
CMD="$1"; shift
TASK_NAME="$1"; shift
[[ -n "$TASK_NAME" ]] || usage

FORCE=false
STRICT=false
BRANCH_OPT=""
BRANCH_OPT_SET=false
MERGED_INTO=""
MERGED_INTO_SET=false
while [[ $# -gt 0 ]]; do
    case "$1" in
        --force)  FORCE=true;  shift ;;
        --strict) STRICT=true; shift ;;
        --branch)
            [[ $# -ge 2 ]] || { echo "aitask_task_worktree: --branch needs a value" >&2; usage; }
            BRANCH_OPT="$2"; BRANCH_OPT_SET=true; shift 2 ;;
        --merged-into)
            [[ $# -ge 2 ]] || { echo "aitask_task_worktree: --merged-into needs a value" >&2; usage; }
            MERGED_INTO="$2"; MERGED_INTO_SET=true; shift 2 ;;
        *) echo "aitask_task_worktree: unknown option '$1'" >&2; usage ;;
    esac
done
case "$CMD" in
    resolve|remove) ;;
    *) echo "aitask_task_worktree: unknown subcommand '$CMD'" >&2; usage ;;
esac
if [[ "$CMD" == "resolve" ]] && { $FORCE || $STRICT || $MERGED_INTO_SET; }; then
    echo "aitask_task_worktree: --force / --strict / --merged-into are only valid for 'remove'" >&2
    usage
fi

# --- Environment ------------------------------------------------------------

git rev-parse --git-dir >/dev/null 2>&1 \
    || envdie "not inside a git repository - refusing to touch anything"
[[ "$(git rev-parse --is-bare-repository 2>/dev/null)" == "false" ]] \
    || envdie "bare repository - task worktrees are not supported here"

check_branch_opt() {   # <option> <value>
    if [[ ! "$2" =~ ^[A-Za-z0-9._/-]+$ ]] \
        || ! git check-ref-format --branch "$2" >/dev/null 2>&1; then
        echo "aitask_task_worktree: invalid $1 value '$2'" >&2
        usage
    fi
    if [[ "$2" == "$AIT_DATA_BRANCH_NAME" ]]; then
        echo "aitask_task_worktree: $1 $2 is the task-data branch, never a task worktree" >&2
        usage
    fi
}
if $BRANCH_OPT_SET; then check_branch_opt --branch "$BRANCH_OPT"; fi
if $MERGED_INTO_SET; then check_branch_opt --merged-into "$MERGED_INTO"; fi
BRANCH="${BRANCH_OPT:-aitask/$TASK_NAME}"
BRANCH_REF="refs/heads/$BRANCH"

GIT_COMMON_DIR="$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" \
    || envdie "could not resolve --git-common-dir"
MAIN_ROOT="$(dirname "$GIT_COMMON_DIR")"
if $BRANCH_OPT_SET || $MERGED_INTO_SET; then
    # An explicit branch is acted on only in a main root PROVEN to belong to
    # this repository (t2510_2). dirname(common-dir) is <super>/.git/modules in
    # a submodule -- cd'ing there runs every later git call against the
    # SUPERPROJECT -- and the gitdir's parent for a --separate-git-dir layout.
    main_rc=0
    ait_main_worktree_root "." --same-repo || main_rc=$?
    [[ "$main_rc" -eq 0 && -n "${AIT_WT_MAIN_ROOT:-}" ]] \
        || envdie "cannot establish this repository's main worktree root - refusing to act on an explicit branch"
    MAIN_ROOT="$AIT_WT_MAIN_ROOT"
fi
GIT_COMMON_DIR_CANON="$(ait_canon_path "$GIT_COMMON_DIR" 2>/dev/null)" \
    || envdie "could not canonicalize the git common dir"
ALL_REC_PATHS=()

# --- Helpers ----------------------------------------------------------------

# Percent-encode a byte string so a control-character path can be printed on one
# line without corrupting the caller's parse. Byte-wise (LC_ALL=C) on purpose.
pct_encode() (
    LC_ALL=C
    local s="$1" out="" i c
    for (( i = 0; i < ${#s}; i++ )); do
        c="${s:i:1}"
        case "$c" in
            [A-Za-z0-9._/~:@+-]) out+="$c" ;;
            *) out+="$(printf '%%%02X' "'$c")" ;;
        esac
    done
    printf '%s' "$out"
)

has_control_char() {
    case "$1" in
        *"$(printf '\t')"*|*"$(printf '\r')"*) return 0 ;;
    esac
    [[ "$1" == *$'\n'* ]] && return 0
    return 1
}

# Write `git worktree list` output to $1 in the safest transport available.
#
# NUL-delimited (--porcelain -z) is the correct parse: on a path containing a
# newline the line-based record splits, and a line parser captures the *prefix* -
# which, if it exists as a directory, is unrelated data this script would then
# try to delete. A temp file is the only transport that preserves NULs: bash
# strips them from command substitution, and process substitution would hide
# git's exit status so a failed listing would read as "no worktrees".
#
# Sets WT_LIST_ZERO=true when the -z form was used.
WT_LIST_ZERO=false
write_worktree_listing() {
    local dest="$1"
    if git worktree list --porcelain -z > "$dest" 2>/dev/null; then
        WT_LIST_ZERO=true
        return 0
    fi
    warn "git worktree list --porcelain -z unavailable (git < 2.36) - falling back to the line parser; records with unparseable lines are refused rather than resolved"
    git worktree list --porcelain > "$dest" \
        || envdie "git worktree list failed - refusing to touch anything"
    WT_LIST_ZERO=false
}

# Classify the record bound to $BRANCH_REF. Sets REC_STATE and REC_PATH.
#
# REC_STATE: NONE | USABLE | STALE | LOCKED | MAIN | UNSAFE
REC_STATE=""
REC_PATH=""
classify_record() {
    local listing field
    listing="$(mktemp "${TMPDIR:-/tmp}/aitask_task_worktree.XXXXXX")" \
        || envdie "could not create a temporary file"
    write_worktree_listing "$listing"

    # Attributes are evaluated at the RECORD boundary, not at the `branch` field:
    # git emits `locked` and `prunable` AFTER `branch`, so deciding on sight of
    # the branch would miss both - and missing `locked` would send a deliberately
    # locked worktree into the forced removal path.
    local cur_path="" cur_locked=false cur_prunable=false cur_hit=false
    local hit_path="" hit_locked=false hit_prunable=false found=false
    local unparseable=false rec_no=0 hit_no=-1

    # Records are counted, because git always lists the MAIN worktree first and
    # that is the only reliable way to recognize it: a submodule's main record
    # names its gitdir (<super>/.git/modules/<name>), never its checkout path.
    ALL_REC_PATHS=()
    _flush_record() {
        [[ -z "$cur_path" ]] || ALL_REC_PATHS+=("$cur_path")
        if $cur_hit && ! $found; then
            hit_path="$cur_path"; hit_locked=$cur_locked
            hit_prunable=$cur_prunable; found=true; hit_no=$rec_no
        fi
        [[ -z "$cur_path" ]] || rec_no=$((rec_no + 1))
        cur_path=""; cur_locked=false; cur_prunable=false; cur_hit=false
    }

    if $WT_LIST_ZERO; then
        while IFS= read -r -d '' field; do
            case "$field" in
                "")                   _flush_record ;;
                worktree\ *)          cur_path="${field#worktree }" ;;
                locked|locked\ *)     cur_locked=true ;;
                prunable|prunable\ *) cur_prunable=true ;;
                "$BRANCH_REF_FIELD")  cur_hit=true ;;
            esac
        done < "$listing"
    else
        # Fallback for git < 2.36 (no `-z`). Fail closed on any line that is not a
        # known key: on a newline-containing path the continuation line lands here
        # and the record must not be trusted.
        while IFS= read -r field; do
            case "$field" in
                "")                   _flush_record ;;
                worktree\ *)          cur_path="${field#worktree }" ;;
                HEAD\ *|detached|bare) ;;
                locked|locked\ *)     cur_locked=true ;;
                prunable|prunable\ *) cur_prunable=true ;;
                branch\ *)
                    [[ "$field" == "$BRANCH_REF_FIELD" ]] && cur_hit=true
                    ;;
                *) unparseable=true ;;
            esac
        done < "$listing"
    fi
    _flush_record
    unset -f _flush_record
    rm -f "$listing"

    if ! $found; then
        if $unparseable; then
            # An unknown line means a record we cannot trust; if it belongs to our
            # branch we would otherwise resolve a prefix path. Fail closed.
            REC_STATE="UNSAFE"; REC_PATH=""
            return 0
        fi
        REC_STATE="NONE"; REC_PATH=""
        return 0
    fi

    REC_PATH="$hit_path"
    if has_control_char "$hit_path"; then REC_STATE="UNSAFE"; return 0; fi
    if [[ "$hit_no" -eq 0 || "$hit_path" == "$MAIN_ROOT" ]]; then REC_STATE="MAIN"; return 0; fi
    if $hit_locked;                        then REC_STATE="LOCKED"; return 0; fi
    if $hit_prunable || [[ ! -d "$hit_path" ]]; then REC_STATE="STALE"; return 0; fi
    if is_protected_path "$hit_path";      then REC_STATE="UNSAFE"; return 0; fi
    # The registry says which directory SHOULD hold the branch; prove the
    # directory there really is that registration's checkout of it. A worktree
    # directory moved by hand, or two swapped, leaves a live-looking record whose
    # path now holds a different checkout -- acting on it would reuse or delete
    # someone else's work.
    record_identity_ok "$hit_path" || { REC_STATE="STALE"; return 0; }
    REC_STATE="USABLE"
}

# is_protected_path <path> - the shared policy (lib/data_symlinks.sh
# ait_worktree_path_protected): the git dir, its ancestors and the main root's,
# the `.aitask-data` worktree and the AgentCrew area are never task worktrees.
is_protected_path() {
    ait_worktree_path_protected "$1" "$MAIN_ROOT" "$GIT_COMMON_DIR"
}

# record_identity_ok <path> - the checkout at <path> uses the registered admin
# dir for <path> as its git dir AND has $BRANCH_REF as HEAD.
#
# Constant cost, whatever the number of registrations: the admin dir is located
# from the checkout itself and then validated against TRUSTED repository
# metadata, so a tampered or swapped `.git` file cannot pass:
#   - containment: it is a direct child of <common>/worktrees (never the
#     repository's own git dir);
#   - backlink: that admin dir's `gitdir` file (absolute, or relative to the
#     admin dir) names exactly this checkout;
#   - HEAD: git, asked through that validated admin dir, resolves HEAD to
#     $BRANCH_REF. Never the HEAD file itself: a reftable repository keeps the
#     real HEAD in the reftable and leaves `ref: refs/heads/.invalid` there.
record_identity_ok() {
    record_admin_dir "$1" >/dev/null || return 1
    local head=""
    head="$(git --git-dir="$_REC_ADMIN" symbolic-ref -q HEAD 2>/dev/null)" || return 1
    [[ "$head" == "$BRANCH_REF" ]]
}

# record_admin_dir <path> - print (and set _REC_ADMIN to) the validated,
# canonical admin dir of the registration at <path>; 1 when none validates.
_REC_ADMIN=""
record_admin_dir() {
    local path="$1" canon_t actual g="" wt
    _REC_ADMIN=""
    canon_t="$(ait_canon_path "$path" 2>/dev/null)" || return 1
    actual="$(git -C "$path" rev-parse --absolute-git-dir 2>/dev/null)" || return 1
    actual="$(ait_canon_path "$actual" 2>/dev/null)" || return 1
    [[ "$(dirname -- "$actual")" == "$GIT_COMMON_DIR_CANON/worktrees" ]] || return 1
    [[ -f "$actual/gitdir" ]] || return 1
    IFS= read -r g < "$actual/gitdir" || [[ -n "$g" ]] || return 1
    [[ "$g" == /* ]] || g="$actual/$g"
    wt="$(ait_canon_path "$(dirname -- "$g")" 2>/dev/null)" || return 1
    [[ "$wt" == "$canon_t" ]] || return 1
    _REC_ADMIN="$actual"
    printf '%s' "$actual"
}

# has_nested_registration <target> [<extra>] - 0 when another registered worktree
# lies strictly beneath <target> (from the NUL-safe listing classify_record read),
# or when <extra>, a checkout git has not registered, does. NESTED_HIT is then the
# path found; a registered one is found first. Removing <target> -- by git --force
# or the rm fallback -- would destroy it.
NESTED_HIT=""
has_nested_registration() {
    local t="${1%/}" extra="${2:-}" ct r cr
    NESTED_HIT=""
    ct="$(ait_canon_path "$t" 2>/dev/null)" || ct=""
    for r in "${ALL_REC_PATHS[@]}" ${extra:+"$extra"}; do
        [[ "$r" == "$t" ]] && continue
        if [[ "$r" == "$t"/* ]]; then NESTED_HIT="$r"; return 0; fi
        if [[ -n "$ct" && -d "$r" ]]; then
            cr="$(ait_canon_path "$r" 2>/dev/null)" || continue
            if [[ "$cr" != "$ct" && "$cr" == "$ct"/* ]]; then NESTED_HIT="$r"; return 0; fi
        fi
    done
    return 1
}

# exact_canon_path <dir> - set EXACT_CANON to the canonical path of <dir>, byte
# for byte. `$(ait_canon_path ...)` alone drops newlines at the end of the name.
EXACT_CANON=""
exact_canon_path() {
    EXACT_CANON="$(ait_canon_path "$1" 2>/dev/null && printf x)" || return 1
    EXACT_CANON="${EXACT_CANON%$'\nx'}"
}

# holds_other_worktree <dir> - 0 when git has a worktree registered at <dir> that
# is not the one resolved for this task ($REC_PATH), from the listing
# classify_record read. Compared canonically as well, so a symlink to such a
# worktree counts. A symlink to $REC_PATH does not.
holds_other_worktree() {
    local d="${1%/}" cdir r cr
    cdir="$(ait_canon_path "$d" 2>/dev/null)" || cdir=""
    for r in "${ALL_REC_PATHS[@]}"; do
        [[ "$r" == "$REC_PATH" ]] && continue
        [[ "$r" == "$d" ]] && return 0
        [[ -n "$cdir" && -d "$r" ]] || continue
        cr="$(ait_canon_path "$r" 2>/dev/null)" || continue
        [[ "$cr" == "$cdir" ]] && return 0
    done
    return 1
}

# suggests_checkout <dir> - 0 when <dir>/.git suggests that <dir> is a checkout.
# Only the text of a regular `.git` file is read; its pointer is never followed.
# One text is no checkout: a pointer to this repository's own git dir, which a
# linked worktree never has. Everything else counts as one, unreadable included.
suggests_checkout() {
    local dotgit="$1/.git" line=""
    [[ -e "$dotgit" || -L "$dotgit" ]] || return 1
    [[ -f "$dotgit" && ! -L "$dotgit" ]] || return 0
    { IFS= read -r line < "$dotgit"; } 2>/dev/null || [[ -n "$line" ]] || return 0
    [[ "$line" != "gitdir: $GIT_COMMON_DIR" && "$line" != "gitdir: $GIT_COMMON_DIR_CANON" ]]
}

# fallback_reason <dir> <reason> - print the reason for keeping a checkout at the
# conventional path: <reason>, unless the path is a symlink or really lies inside
# a protected place. Both need another remedy than moving the checkout.
fallback_reason() {
    if [[ -L "$1" ]]; then
        printf 'symlink_to_checkout'
    elif is_protected_path "$1"; then
        printf 'unsafe_path'
    else
        printf '%s' "$2"
    fi
}
BRANCH_REF_FIELD="branch $BRANCH_REF"

branch_exists() { git show-ref --verify --quiet "$BRANCH_REF"; }

# Administrative directory for a REGISTERED worktree, resolved from git's own
# registry. Never reads the target directory's own `.git` file: an unregistered
# or tampered one can name <repo_root>/.git, and following it would delete the
# user's repository.
#
# A registration may be RELATIVE (worktree.useRelativePaths / `git worktree add
# --relative-paths`): its gitdir file then holds a path relative to the admin
# dir. It is resolved against that dir and compared canonically; the literal
# absolute match is kept for a target that no longer exists.
admin_dir_for() {
    local target_gitfile="$1/.git" d g wt canon_t=""
    canon_t="$(ait_canon_path "$1" 2>/dev/null)" || canon_t=""
    for d in "$GIT_COMMON_DIR"/worktrees/*/; do
        [[ -f "${d}gitdir" ]] || continue
        g="$(cat "${d}gitdir")" || continue
        wt=""
        if [[ -n "$canon_t" ]]; then
            [[ "$g" == /* ]] || g="${d}$g"
            wt="$(ait_canon_path "$(dirname -- "$g")" 2>/dev/null)" || wt=""
        fi
        if [[ "$g" == "$target_gitfile" || ( -n "$wt" && "$wt" == "$canon_t" ) ]]; then
            local resolved="${d%/}"
            # Containment guard: must be a direct child of <common>/worktrees.
            [[ "$(dirname "$resolved")" == "$GIT_COMMON_DIR/worktrees" ]] || return 1
            printf '%s' "$resolved"
            return 0
        fi
    done
    return 1
}

# --- resolve ----------------------------------------------------------------

cmd_resolve() {
    classify_record
    case "$REC_STATE" in
        NONE)   printf 'NONE\n' ;;
        UNSAFE) printf 'UNSAFE %s\n' "$(pct_encode "$REC_PATH")" ;;
        *)      printf '%s %s\n' "$REC_STATE" "$REC_PATH" ;;
    esac
}

# --- remove -----------------------------------------------------------------

# target_worktree - print the directory that has $MERGED_INTO checked out, or
# return 1. The same classifier as for the task branch, run on the other ref; the
# locals keep its answer out of cmd_remove's own.
target_worktree() {
    local BRANCH_REF="refs/heads/$MERGED_INTO"
    local BRANCH_REF_FIELD="branch $BRANCH_REF" REC_STATE="" REC_PATH=""
    local -a ALL_REC_PATHS=()
    classify_record
    case "$REC_STATE" in
        USABLE) printf '%s' "$REC_PATH" ;;
        MAIN)   printf '%s' "$MAIN_ROOT" ;;
        *)      return 1 ;;
    esac
}

# delete_merged_into - delete $BRANCH after proving it is part of $MERGED_INTO.
# Prints nothing when it is gone, else the reason it was kept.
delete_merged_into() {
    local dir anc_rc=0
    dir="$(target_worktree)" || { printf 'target_not_checked_out:%s' "$MERGED_INTO"; return 0; }
    git merge-base --is-ancestor "$BRANCH_REF" "refs/heads/$MERGED_INTO" >/dev/null 2>&1 || anc_rc=$?
    case "$anc_rc" in
        0) ;;
        1) printf 'unmerged_into:%s' "$MERGED_INTO"; return 0 ;;
        *) printf 'unknown'; return 0 ;;
    esac
    git -C "$dir" branch -d "$BRANCH" >/dev/null 2>&1 && return 0
    classify_record
    if [[ "$REC_STATE" != "NONE" ]]; then printf 'checked_out'; else printf 'unknown'; fi
}

cmd_remove() {
    # Once the target directory is unlinked this process's cwd may no longer
    # exist and every later git call fails. Stand in the main worktree root.
    cd "$MAIN_ROOT" || envdie "could not enter the main worktree root '$MAIN_ROOT'"

    classify_record

    local wt_line="" br_line="" verdict="CLEAN"
    local skip_branch=false

    case "$REC_STATE" in
        STALE|LOCKED|MAIN|UNSAFE)
            # Refusals. Touch nothing, and do NOT attempt the branch delete: for
            # STALE it is the surviving record that makes `git branch -d` refuse,
            # so not pruning keeps the user's work reachable by construction.
            local reason display
            case "$REC_STATE" in
                STALE)  reason="stale_record";  display="$REC_PATH" ;;
                LOCKED) reason="locked";        display="$REC_PATH" ;;
                MAIN)   reason="main_worktree"; display="$REC_PATH" ;;
                UNSAFE) reason="unsafe_path";   display="$(pct_encode "$REC_PATH")" ;;
            esac
            wt_line="WORKTREE_KEPT $reason $display"
            skip_branch=true
            verdict="RESIDUE"
            ;;
        USABLE|NONE)
            local -a candidates=()
            [[ "$REC_STATE" == "USABLE" ]] && candidates+=("$REC_PATH")
            local conventional="$MAIN_ROOT/aiwork/$TASK_NAME"
            # Explicit --branch: only git's registry proves which worktree holds
            # that branch, so the conventional path is never a candidate.
            if ! $BRANCH_OPT_SET && [[ -d "$conventional" && "$conventional" != "${candidates[0]:-}" ]]; then
                candidates+=("$conventional")
            fi

            if [[ ${#candidates[@]} -eq 0 ]]; then
                wt_line="WORKTREE_NONE"
            else
                local removed_path="" kept_path="" kept_reason=""
                local target rc is_fallback inner
                # keep_fallback <reason> - keep $target. A reason already recorded
                # for the task's own worktree wins: that is the user's own work.
                keep_fallback() {
                    [[ -z "$kept_path" ]] || return 0
                    kept_path="$target"; kept_reason="$(fallback_reason "$target" "$1")"
                }
                for target in "${candidates[@]}"; do
                    is_fallback=true
                    [[ "$target" == "$REC_PATH" ]] && is_fallback=false
                    if $is_fallback && holds_other_worktree "$target"; then
                        keep_fallback other_worktree
                        continue
                    fi
                    # The task's own worktree can enclose the conventional path.
                    # An unregistered checkout there would go with it, and git's
                    # listing does not name it. Its real location is what counts:
                    # a symlink inside the worktree loses nothing.
                    inner=""
                    if ! $is_fallback && suggests_checkout "$conventional" \
                        && ! holds_other_worktree "$conventional"; then
                        inner="$conventional"
                        exact_canon_path "$conventional" && inner="$EXACT_CANON"
                    fi
                    if has_nested_registration "$target" "$inner"; then
                        if $is_fallback; then
                            keep_fallback nested_worktree
                        elif [[ -n "$inner" && "$NESTED_HIT" == "$inner" ]]; then
                            # Moving the inner checkout is the remedy, so name it.
                            kept_path="$inner"
                            kept_reason="$(fallback_reason "$inner" unregistered_checkout)"
                        else
                            kept_path="$target"; kept_reason="nested_worktree"
                        fi
                        continue
                    fi
                    rc=0
                    if $is_fallback; then
                        # Never handed to git: it is not in the listing, so the
                        # call could only succeed on a worktree registered since.
                        rc=1
                    elif $FORCE; then
                        git worktree remove "$target" --force >/dev/null 2>&1 || rc=$?
                    else
                        git worktree remove "$target" >/dev/null 2>&1 || rc=$?
                    fi
                    if [[ $rc -eq 0 && ! -e "$target" ]]; then
                        [[ -n "$removed_path" ]] || removed_path="$target"
                        continue
                    fi
                    # `git worktree remove` declined. Without --force that is the
                    # documented dirty-tree refusal and we honour it. A fallback
                    # directory is never removed without --force either.
                    if ! $FORCE && [[ -d "$target" ]]; then
                        if $is_fallback && suggests_checkout "$target"; then
                            keep_fallback unregistered_checkout
                            continue
                        fi
                        kept_path="$target"; kept_reason="dirty"
                        continue
                    fi
                    # Forced fallback. Only for a path that is not the main root
                    # and is control-character free.
                    if [[ -z "$target" || "$target" == "$MAIN_ROOT" ]] || has_control_char "$target" \
                        || is_protected_path "$target"; then
                        if $is_fallback && suggests_checkout "$target"; then
                            keep_fallback unregistered_checkout
                            continue
                        fi
                        kept_path="$target"; kept_reason="unknown"
                        continue
                    fi
                    if [[ "$target" == "$REC_PATH" ]]; then
                        # Registered: clean the directory, then its admin entry as
                        # named by git's registry (never by the target's own file).
                        local admin=""
                        admin="$(record_admin_dir "$target" || admin_dir_for "$target" || true)"
                        rm -rf "$target"
                        [[ -n "$admin" ]] && rm -rf "$admin"
                    elif [[ "$target" == "$conventional" ]]; then
                        # Unregistered leftover: remove that directory and nothing
                        # else. No metadata handling, no pointer following. Keep
                        # this guard directly before the removal.
                        if suggests_checkout "$target"; then
                            keep_fallback unregistered_checkout
                            continue
                        fi
                        rm -rf "$target"
                    else
                        kept_path="$target"; kept_reason="unknown"
                        continue
                    fi
                    if [[ -e "$target" ]]; then
                        kept_path="$target"; kept_reason="unknown"
                    else
                        [[ -n "$removed_path" ]] || removed_path="$target"
                    fi
                done

                if [[ -n "$kept_path" ]]; then
                    # Printed as resolve's UNSAFE is, so the answer stays one line.
                    has_control_char "$kept_path" && kept_reason="unsafe_path"
                    [[ "$kept_reason" != "unsafe_path" ]] || kept_path="$(pct_encode "$kept_path")"
                    wt_line="WORKTREE_KEPT $kept_reason $kept_path"
                    skip_branch=true
                    verdict="RESIDUE"
                elif [[ -n "$removed_path" ]]; then
                    wt_line="WORKTREE_REMOVED $removed_path"
                else
                    wt_line="WORKTREE_NONE"
                fi
            fi
            ;;
    esac

    # --- branch ---
    if ! branch_exists; then
        br_line="BRANCH_NONE"
    elif $skip_branch; then
        br_line="BRANCH_KEPT skipped $BRANCH"
        verdict="RESIDUE"
    elif $MERGED_INTO_SET; then
        local kept; kept="$(delete_merged_into)"
        if [[ -z "$kept" ]] && ! branch_exists; then
            br_line="BRANCH_DELETED $BRANCH"
        else
            br_line="BRANCH_KEPT ${kept:-unknown} $BRANCH"
            if [[ "$kept" == unmerged_into:* && "$verdict" == "CLEAN" ]]; then
                verdict="PRESERVED"
            else
                verdict="RESIDUE"
            fi
        fi
    else
        if git branch -d "$BRANCH" >/dev/null 2>&1; then
            br_line="BRANCH_DELETED $BRANCH"
        else
            classify_record
            local reason
            if [[ "$REC_STATE" != "NONE" ]]; then
                reason="checked_out"
            else
                local head_ref anc_rc=0
                # Full ref, never --short: a tag named like the branch turns
                # --short's answer into "heads/<b>" (t2132).
                head_ref="$(git symbolic-ref -q HEAD || true)"
                case "$head_ref" in
                    refs/heads/?*) head_ref="${head_ref#refs/heads/}" ;;
                    *)             head_ref="HEAD" ;;
                esac
                git merge-base --is-ancestor "$BRANCH_REF" HEAD >/dev/null 2>&1 || anc_rc=$?
                if [[ $anc_rc -eq 1 ]]; then
                    reason="unmerged_into:$head_ref"
                else
                    reason="unknown"
                fi
            fi
            br_line="BRANCH_KEPT $reason $BRANCH"
            if [[ "$reason" == unmerged_into:* && "$verdict" == "CLEAN" ]]; then
                verdict="PRESERVED"
            else
                verdict="RESIDUE"
            fi
        fi
    fi

    printf '%s\n%s\n%s\n' "$wt_line" "$br_line" "$verdict"

    case "$verdict" in
        CLEAN)     return 0 ;;
        PRESERVED) $STRICT && return 1; return 0 ;;
        *)         return 1 ;;
    esac
}

case "$CMD" in
    resolve) cmd_resolve ;;
    remove)  cmd_remove ;;
esac
