#!/usr/bin/env bash
# guarded_merge.sh - The guarded fast-forward / merge that converges the task
# data branch without touching anything another session has not committed.
# Source this file from aitask scripts; do not execute directly.
#
# ONE implementation, two callers (t1956):
#
#   ait sync        -> aitask_sync.sh (sources this at startup). Its protected
#                      set comes from the sweep (PROT_*), passed in as arguments.
#   every pick      -> lib/task_utils.sh::task_sync (sources this LAZILY). Its
#                      protected set is EVERY dirty or untracked path.
#
# Nothing here reads a caller's globals: the protected set, the "could not be
# classified" flag and the commits to work on are all arguments. Results come
# back in GM_* globals; diagnostics go to stderr only.
#
# Every git read goes through _ait_data_git, not task_git: task_git's wedge
# assertion die()s, and a die() here would exit with empty stdout. Only the
# fast-forward goes through task_git — inside $( ), where a die() is confined to
# a non-zero status and read as a refusal.
#
# The guarded merge (t1731). A DIVERGED branch (local_ahead > 0 AND
# remote_ahead > 0) whose rebase is blocked used to defer forever: `git pull
# --rebase` refuses on ANY unstaged tracked change, and with commits on both
# sides no fast-forward exists. With several agents sharing one checkout that is
# the steady state, not an incident. A merge refuses only when it would
# OVERWRITE a dirty file, so when the checks below prove the merge cannot touch
# a protected path, the branch converges by merge commit instead.
#
# Built so that nothing is written before everything is known:
#   1. pin HEAD and the upstream to SHAs once — a concurrent fetch or a holder's
#      commit can move either ref mid-run, and every later step must see one
#      world;
#   2. decide (_guarded_merge_prepare), writing nothing but loose objects;
#   3. build the commit from merge-tree's tree with commit-tree, so its tree is
#      exactly that tree and no worktree or index byte can enter it;
#   4. advance with `merge --ff-only --no-autostash --no-overwrite-ignore`, the
#      ONE command here that writes the worktree. It checks before writing,
#      refuses to overwrite a dirty, untracked or IGNORED file (git's default
#      overwrites ignored files silently, and a file created after step 2's scan
#      is stopped only here), leaves unrelated staged entries alone, refuses if
#      HEAD moved off the pinned SHA, and never leaves a MERGE_HEAD — so there is
#      never an --abort, and a refusal is a deferral, not an error.
#
# Every refusal names one slug from a closed set, on stderr only:
#   not_diverged  unknown_state  rev_unresolved  multiple_merge_bases
#   sides_overlap  merge_conflict  protected_written  ignored_written  ff_refused
# and, reachable only from task_sync (ait sync uses neither the start-bound
# apply, the history boundary, the isolated resolver nor the CAS publish):
#   head_moved  boundary_unverified  unresolved_conflict  resolver_unavailable
#   remote_moved
# One slug per guard is what lets the tests tell which guard refused apart from
# git's own backstops; tests/test_sync_guarded_merge.sh's completeness scan
# reads the `_gm_refuse <slug>` call sites in this file.

# shellcheck disable=SC2034  # GM_* globals are the return values, read by callers in other files
[[ -n "${_AIT_GUARDED_MERGE_LOADED:-}" ]] && return 0
_AIT_GUARDED_MERGE_LOADED=1

# --- test-only seams ----------------------------------------------------------
#
# Inert in production by construction: an env var alone can never enable them,
# only an env var (AIT_SYNC_SEAM_<point>) TOGETHER with a marker file in the
# lock base. NEVER create that file in a real lock base. The seam points and
# what each proves are listed beside their call sites (aitask_sync.sh's seam
# block, and task_sync in lib/task_utils.sh).
_sync_test_seams_enabled() {
    local base
    base="$(dirname "$(ait_lock_dir data_index)")" || return 1
    [[ -f "$base/.ait_sync_test_seams" ]]
}
_sync_test_seam() {
    local point="$1" var="AIT_SYNC_SEAM_${1}"
    [[ -n "${!var:-}" ]] || return 0
    _sync_test_seams_enabled || return 0
    warn "aitask_sync: TEST SEAM ACTIVE - running ${point} hook"
    eval "${!var}" || true
    return 0
}

# --- results ------------------------------------------------------------------
# shellcheck disable=SC2034  # these globals ARE the return values; read by callers in other files
GM_SLUG=""
GM_REFUSAL=""
GM_H=""
GM_U=""
GM_TREE=""
GM_MERGED=""        # the merge commit gm_merge_converge advanced to ("" = none)
GM_CANDIDATE=""     # the merge commit gm_merge_build made (not applied)
GM_RESOLVED=""      # the merge commit gm_resolve_isolated made (not applied)
GM_ERROR=""         # rc-2 failures: a closed code
GM_ERROR_DETAIL=""  # ... and its human text
GM_FF_ERR=""        # git's own text from a refused fast-forward
# Plain indexed arrays, never `declare -A`: this file is also sourced from inside
# a function (task_utils.sh lazy loader), where any declare makes a local, and
# `declare -g` needs Bash 4.2 while the supported floor is 4.0. A plain
# assignment is global wherever it runs. Membership tests build a local -A.
GM_LOCAL_SIDE=()
GM_REMOTE_SIDE=()
GM_WRITTEN=()
GM_IGNORED=()
GM_HIT_W=""         # _gm_ignored_hit: the written path ...
GM_HIT_P=""         # ... and the ignored file it touches

# _gm_refuse <slug> <detail> — record why the guarded path declined. Returns 0;
# the caller returns 1, so recording a refusal can never trip `set -e` itself.
_gm_refuse() {
    GM_SLUG="$1"
    GM_REFUSAL="$2"
}

# _gm_fail <code> <detail> — record an rc-2 failure (something unexpected, or a
# state that may already have changed). Returns 0; the caller returns 2.
_gm_fail() {
    GM_ERROR="$1"
    GM_ERROR_DETAIL="$2"
}

# _gm_report_refusal [<prefix>] — the one human line for a refusal.
_gm_report_refusal() {
    echo "${1:-sync}: Guarded merge not possible (${GM_SLUG:-unknown}): ${GM_REFUSAL}" >&2
}

# A path for a human line on stderr, shell-quoted so a newline in it cannot forge
# a second line.
_gm_show() { printf '%q' "$1"; }

# _gm_names_into <local|remote|written|ignored> <git args...> — run a NUL-emitting
# git listing and load it into the named set. Non-zero when git failed: an
# unknown set is not an empty one, and every caller refuses on it.
#
# The same exit-free mktemp -> read -> rm window as aitask_sync.sh's
# _load_incoming: nothing between mktemp and rm can exit (_ait_data_git never
# die()s, `|| rc=$?` absorbs the status, the read loop cannot fail), so no trap
# is needed.
_gm_names_into() {
    local set="$1" f p rc=0
    shift
    f="$(mktemp)" || return 1
    _ait_data_git "$@" > "$f" 2>/dev/null || rc=$?
    if [[ $rc -eq 0 ]]; then
        while IFS= read -r -d '' p; do
            case "$set" in
                local)   GM_LOCAL_SIDE+=("$p") ;;
                remote)  GM_REMOTE_SIDE+=("$p") ;;
                written) GM_WRITTEN+=("$p") ;;
                ignored) GM_IGNORED+=("$p") ;;
            esac
        done < "$f"
    fi
    rm -f "$f"
    return $rc
}

# _gm_collides <p> <w> — 0 when writing <w> would touch <p>: the same path, one
# under the other (a directory/file clash, either direction), or either of those
# after case-folding, because a case-insensitive filesystem (macOS) maps both
# names onto one file. The path is quoted inside each pattern so glob characters
# in it match literally.
_gm_collides() {
    local p="$1" w="$2" lp lw
    [[ "$p" == "$w" || "$w" == "$p/"* || "$p" == "$w/"* ]] && return 0
    lp="${p,,}"
    lw="${w,,}"
    [[ "$lp" == "$lw" || "$lw" == "$lp/"* || "$lp" == "$lw/"* ]] && return 0
    return 1
}

# _gm_ignored_hit — does writing any path in GM_WRITTEN touch an ignored file
# that exists now? 0 = yes (GM_HIT_W / GM_HIT_P name one pair), 1 = no, 2 = the
# ignored files could not be listed (an unknown set is not an empty one: every
# caller refuses on it). The ONE ignored-file check (t1792).
#
# The relation is exactly _gm_collides's — the same path, one under the other,
# either of those after case-folding — but INDEXED rather than pairwise: in
# legacy mode the ignored set is the whole project's (12k+ entries measured on
# this repository), and an ignored x written loop on every pull would cost
# seconds. Written paths and every ancestor of each are keyed case-folded; each
# ignored file is then a lookup plus a walk up its own ancestors.
_gm_ignored_hit() {
    GM_IGNORED=(); GM_HIT_W=""; GM_HIT_P=""
    (( ${#GM_WRITTEN[@]} )) || return 1
    _gm_names_into ignored ls-files -z -o -i --exclude-standard || return 2
    (( ${#GM_IGNORED[@]} )) || return 1
    local -A wpath=() wunder=()
    local w p k a
    for w in "${GM_WRITTEN[@]}"; do
        k="${w,,}"; wpath["$k"]="$w"; a="$k"
        while [[ "$a" == */* ]]; do
            a="${a%/*}"
            [[ -n "${wunder[$a]:-}" ]] && break   # this ancestor and all above it are in
            wunder["$a"]="$w"
        done
    done
    for p in "${GM_IGNORED[@]}"; do
        k="${p,,}"
        # p is written itself, or a written path lies under p ...
        w="${wpath[$k]:-${wunder[$k]:-}}"
        # ... or p lies under a written path.
        a="$k"
        while [[ -z "$w" && "$a" == */* ]]; do
            a="${a%/*}"
            w="${wpath[$a]:-}"
        done
        if [[ -n "$w" ]]; then
            GM_HIT_W="$w"; GM_HIT_P="$p"
            return 0
        fi
    done
    return 1
}

# _gm_protected_collision <protected…> — 0 (with GM_HIT_W/GM_HIT_P) when a path
# in GM_WRITTEN collides with a protected one, 1 otherwise. The written set comes
# from the global, never from the argument list: any in-band separator (such as
# `--`) can itself be a real path. Pairwise: the protected set is a handful of
# paths, never the whole project.
_gm_protected_collision() {
    local w p
    (( ${#GM_WRITTEN[@]} && $# )) || return 1
    for p in "$@"; do
        [[ -n "$p" ]] || continue
        for w in "${GM_WRITTEN[@]}"; do
            if _gm_collides "$p" "$w"; then
                GM_HIT_W="$w"; GM_HIT_P="$p"
                return 0
            fi
        done
    done
    return 1
}

# _gm_rev <rev> — the commit <rev> names, or "" (never fails).
_gm_rev() {
    local r
    r="$(_ait_data_git rev-parse --verify --quiet "$1^{commit}" 2>/dev/null)" || r=""
    [[ "$r" =~ ^[0-9a-f]{40,64}$ ]] && printf '%s' "$r"
    return 0
}

# _guarded_merge_prepare <la> <ra> <unknown 0|1> <head-rev> <upstream-rev> [protected…]
# 0 = provably safe (sets GM_H GM_U GM_TREE), 1 = not (sets GM_SLUG/GM_REFUSAL).
# Writes nothing but merge-tree's loose objects. ait sync passes HEAD '@{u}'
# (resolved here, exactly as before the extraction); task_sync passes the SHAs
# its route decision saw.
_guarded_merge_prepare() {
    local local_ahead="$1" remote_ahead="$2" unknown="$3" head_rev="$4" up_rev="$5"
    shift 5
    local p w base bases mt n
    GM_SLUG=""; GM_REFUSAL=""; GM_H=""; GM_U=""; GM_TREE=""
    GM_LOCAL_SIDE=(); GM_REMOTE_SIDE=(); GM_WRITTEN=(); GM_IGNORED=()

    # Diverged only. Behind-only belongs to the fast-forward: with nothing of
    # our own to merge, a merge commit would add nothing but a second parent.
    if [[ "$local_ahead" -le 0 || "$remote_ahead" -le 0 ]]; then
        _gm_refuse not_diverged "local_ahead=$local_ahead remote_ahead=$remote_ahead"
        return 1
    fi
    if [[ "$unknown" == "1" ]]; then
        _gm_refuse unknown_state "a protected entry could not be classified"
        return 1
    fi

    # Pin once. Every step below takes these SHAs, never a symbolic ref.
    GM_H="$(_gm_rev "$head_rev")"
    GM_U="$(_gm_rev "$up_rev")"
    if [[ -z "$GM_H" || -z "$GM_U" ]]; then
        _gm_refuse rev_unresolved "HEAD or @{u} did not resolve to a commit"
        return 1
    fi

    # Exactly one merge base. With criss-cross history ort merges against a
    # virtual base, and a side diff from any one real base is not what it does.
    bases="$(_ait_data_git merge-base --all "$GM_H" "$GM_U" 2>/dev/null)" || bases=""
    n=0
    [[ -n "$bases" ]] && n="$(printf '%s\n' "$bases" | wc -l | tr -d ' ')"
    if [[ "$n" != "1" ]]; then
        _gm_refuse multiple_merge_bases "expected exactly one merge base, found $n"
        return 1
    fi
    base="$bases"

    # POLICY: the two sides changed disjoint path sets, so no path is a conflict
    # candidate and no merge driver is ever consulted. --no-renames, because
    # rename detection lists only a rename's destination, and "local renamed
    # A->B, remote modified A" would then look disjoint.
    if ! _gm_names_into local diff --name-only -z --no-renames "$base" "$GM_H" \
       || ! _gm_names_into remote diff --name-only -z --no-renames "$base" "$GM_U"; then
        _gm_refuse unknown_state "could not list the paths each side changed"
        return 1
    fi
    if (( ${#GM_LOCAL_SIDE[@]} && ${#GM_REMOTE_SIDE[@]} )); then
        local -A rside=()
        for p in "${GM_REMOTE_SIDE[@]}"; do rside["$p"]=1; done
        for p in "${GM_LOCAL_SIDE[@]}"; do
            if [[ -n "${rside[$p]:-}" ]]; then
                _gm_refuse sides_overlap "local and remote both changed $(_gm_show "$p")"
                return 1
            fi
        done
    fi

    # PROOF: git's own merge of the pinned commits is clean. This catches what
    # path-disjointness cannot see, e.g. a file on one side where the other adds
    # a directory. The first line of the output is the merged tree.
    mt="$(_ait_data_git merge-tree --write-tree --no-messages "$GM_H" "$GM_U" 2>/dev/null)" || {
        _gm_refuse merge_conflict "git merge-tree did not produce a clean merge"
        return 1
    }
    GM_TREE="${mt%%$'\n'*}"
    if [[ ! "$GM_TREE" =~ ^[0-9a-f]{40,64}$ ]]; then
        _gm_refuse merge_conflict "git merge-tree produced no tree id"
        return 1
    fi

    # Protection is checked against exactly the paths the fast-forward writes.
    if ! _gm_names_into written diff --name-only -z --no-renames "$GM_H" "$GM_TREE"; then
        _gm_refuse unknown_state "could not list the paths the merge writes"
        return 1
    fi
    (( ${#GM_WRITTEN[@]} )) || return 0
    for p in "$@"; do
        [[ -n "$p" ]] || continue
        for w in "${GM_WRITTEN[@]}"; do
            if _gm_collides "$p" "$w"; then
                _gm_refuse protected_written \
                    "the merge writes $(_gm_show "$w"), which touches protected $(_gm_show "$p")"
                return 1
            fi
        done
    done

    # Ignored files present NOW. The sweep never protects them, and git's default
    # overwrites them silently. This is the early, specific refusal; a file that
    # appears after this scan is stopped by --no-overwrite-ignore instead.
    local ig_rc=0
    _gm_ignored_hit || ig_rc=$?
    case $ig_rc in
        0)  _gm_refuse ignored_written \
                "the merge writes $(_gm_show "$GM_HIT_W"), over ignored $(_gm_show "$GM_HIT_P")"
            return 1 ;;
        2)  _gm_refuse unknown_state "could not list ignored files"
            return 1 ;;
    esac
    return 0
}

# gm_merge_build <la> <ra> <msg> <unknown> <head-rev> <upstream-rev> [protected…]
# The decide-and-build half: prepare, then commit-tree (parents GM_H, GM_U).
#   0 GM_CANDIDATE=<c>; 1 declined (GM_SLUG/GM_REFUSAL); 2 failed (GM_ERROR).
# Writes nothing but objects.
gm_merge_build() {
    local la="$1" ra="$2" msg="$3" unknown="$4" head_rev="$5" up_rev="$6"
    shift 6
    GM_CANDIDATE=""; GM_ERROR=""; GM_ERROR_DETAIL=""
    _guarded_merge_prepare "$la" "$ra" "$unknown" "$head_rev" "$up_rev" "$@" || return 1
    # %U12% in the message is the pinned upstream, known only after the prepare.
    msg="${msg//%U12%/${GM_U:0:12}}"
    local c
    c="$(_ait_data_git commit-tree "$GM_TREE" -p "$GM_H" -p "$GM_U" -m "$msg" 2>/dev/null)" || c=""
    if [[ ! "$c" =~ ^[0-9a-f]{40,64}$ ]]; then
        _gm_fail guarded_merge_failed "could not create the merge commit; nothing was changed"
        return 2
    fi
    GM_CANDIDATE="$c"
    return 0
}

# gm_ff_apply <target> — the protective fast-forward, through task_git inside
# $( ) so a wedge die() is a refusal. 0 applied; 1 refused (GM_SLUG=ff_refused,
# GM_FF_ERR = git's text). --no-autostash: a user's merge.autoStash would stash
# and re-apply other sessions' files. --no-overwrite-ignore: git's default
# silently overwrites an ignored file an incoming commit writes; with it git
# refuses AT WRITE TIME, including a file created after our own check.
gm_ff_apply() {
    local target="$1" rc=0
    GM_FF_ERR=""
    GM_FF_ERR="$(task_git "${AIT_RECONCILE_GIT_OPTS[@]}" merge --ff-only --no-autostash \
        --no-overwrite-ignore --quiet "$target" 2>&1)" || rc=$?
    if [[ $rc -ne 0 ]]; then
        local one="${GM_FF_ERR//$'\n'/ }"
        _gm_refuse ff_refused "the fast-forward to ${target:0:12} was refused: ${one//[[:cntrl:]]/?}"
        return 1
    fi
    return 0
}

# gm_merge_converge <la> <ra> <msg> <unknown> <head-rev> <upstream-rev> [protected…]
# ait sync's converge, unchanged in behaviour by the extraction:
#   0 = HEAD advanced to a verified merge commit (GM_MERGED); the caller pushes.
#   1 = declined and nothing changed (GM_SLUG / GM_REFUSAL); the caller defers.
#   2 = an unexpected failure (GM_ERROR / GM_ERROR_DETAIL); never push.
gm_merge_converge() {
    local la="$1" ra="$2" msg="$3" unknown="$4" head_rev="$5" up_rev="$6"
    shift 6
    local -a prot=() ; local p now c
    for p in "$@"; do [[ -n "$p" ]] && prot+=("$p"); done
    GM_MERGED=""
    local brc=0
    gm_merge_build "$la" "$ra" "$msg" "$unknown" "$head_rev" "$up_rev" "$@" || brc=$?
    (( brc == 0 )) || return $brc
    c="$GM_CANDIDATE"

    _sync_test_seam pre_guarded_ff

    if ! gm_ff_apply "$c"; then
        # ait sync's wording, unchanged by the extraction.
        _gm_refuse ff_refused "the fast-forward to the merge was refused: ${GM_FF_ERR//$'\n'/ }"
        return 1
    fi

    # Deterministic checks only. A byte-hash of the protected files would be
    # racy — their holder is live and may write them at any moment — and would
    # prove nothing about the merge. What the merge guarantees is that its tree
    # leaves every protected path exactly as HEAD had it.
    now="$(_gm_rev HEAD)"
    if [[ "$now" != "$c" ]] || { (( ${#prot[@]} )) \
        && ! GIT_LITERAL_PATHSPECS=1 _ait_data_git diff --quiet "$GM_H" "$c" -- "${prot[@]}" 2>/dev/null; }; then
        _gm_fail guarded_merge_unverified \
            "HEAD is ${now:-unresolvable}, expected $c with every protected path unchanged; nothing will be pushed."
        return 2
    fi
    GM_MERGED="$c"
    return 0
}

# gm_ff_check <H> <U> <unknown> [protected…] — may the fast-forward H -> U (or
# the checkout of U from H) run? 0 clear; 1 refused (GM_SLUG/GM_REFUSAL). Reads
# only.
gm_ff_check() {
    local h="$1" u="$2" unknown="$3"
    shift 3
    GM_SLUG=""; GM_REFUSAL=""
    if [[ "$unknown" == "1" ]]; then
        _gm_refuse unknown_state "the uncommitted paths could not be listed"
        return 1
    fi
    # Protected paths against EVERY path the update changes, deletions included:
    # removing a path a session holds is as much a write as changing it.
    GM_WRITTEN=()
    if (( $# )); then
        if ! _gm_names_into written diff --name-only -z --no-renames "$h" "$u"; then
            _gm_refuse unknown_state "could not list the paths the fast-forward writes"
            return 1
        fi
        if (( ${#GM_WRITTEN[@]} )) && _gm_protected_collision "$@"; then
            _gm_refuse protected_written \
                "the update writes $(_gm_show "$GM_HIT_W"), which touches uncommitted $(_gm_show "$GM_HIT_P")"
            return 1
        fi
    fi
    # Ignored files: deletions excluded — removing a tracked path never touches
    # an untracked file.
    GM_WRITTEN=()
    if ! _gm_names_into written diff --name-only -z --no-renames --diff-filter=d "$h" "$u"; then
        _gm_refuse unknown_state "could not list the paths the fast-forward writes"
        return 1
    fi
    local rc=0
    _gm_ignored_hit || rc=$?
    case $rc in
        1)  return 0 ;;
        0)  _gm_refuse ignored_written \
                "it would write $(_gm_show "$GM_HIT_W") over the ignored local file $(_gm_show "$GM_HIT_P")" ;;
        *)  _gm_refuse unknown_state "could not list the ignored files in the data worktree" ;;
    esac
    return 1
}

# gm_bound_apply <branch-ref B> <expected-start H> <target T>
# The fast-forward H -> T, bound to the branch and commit the decision was made
# on. 0 applied from exactly B@H; 1 declined, nothing written (head_moved /
# ff_refused); 2 unbound (GM_ERROR=apply_unbound): the post-check found the
# apply did not start from B@H or did not land on B — something may have been
# written, and it is NOT undone.
#
# What this excludes and what it only detects: no porcelain takes an expected
# HEAD or branch, and git has no lock spanning two commands. The pre-check
# refuses a move that happened before it; a descendant move (a commit) inside
# the window is a non-fast-forward git refuses; an ancestor move or a same-SHA
# branch switch inside the window is caught by the post-check (ORIG_HEAD, which
# `merge` writes from the HEAD it really started at) and reported, never undone.
gm_bound_apply() {
    local b="$1" h="$2" t="$3" cur_b cur_h orig
    GM_ERROR=""; GM_ERROR_DETAIL=""
    cur_b="$(_ait_data_git symbolic-ref -q HEAD 2>/dev/null)" || cur_b=""
    cur_h="$(_gm_rev "$b")"
    if [[ "$cur_b" != "$b" || "$cur_h" != "$h" ]]; then
        _gm_refuse head_moved \
            "the checkout is on ${cur_b:-a detached HEAD} at ${cur_h:0:12}, expected $b at ${h:0:12}; nothing was applied"
        return 1
    fi

    _sync_test_seam pre_bound_apply

    gm_ff_apply "$t" || return 1

    cur_b="$(_ait_data_git symbolic-ref -q HEAD 2>/dev/null)" || cur_b=""
    cur_h="$(_gm_rev "$b")"
    orig="$(_gm_rev ORIG_HEAD)"
    if [[ "$cur_b" != "$b" || "$cur_h" != "$t" || "$orig" != "$h" ]]; then
        _gm_fail apply_unbound \
            "the data checkout was moved during recovery: the fast-forward to ${t:0:12} ran on ${cur_b:-a detached HEAD} from ${orig:0:12} (checked: $b at ${h:0:12}); $b is now at ${cur_h:0:12}. What git applied is not undone — inspect with ./ait git status and ./ait git log"
        return 2
    fi
    return 0
}

# gm_boundary_check <tracking-ref> <H> <U> — is the local side of H really
# local? 0 verified; 1 refused (boundary_unverified). Reads only.
#
# A merge (and an "ahead-only, nothing incoming" verdict) treats
# merge-base(H,U)..H as this checkout's own work. After the upstream was
# rewritten or rewound, that range can hold upstream commits the remote has
# since dropped: merging would resurrect them, and accepting "up to date" would
# keep them for the next push to republish. The tracking ref's reflog remembers
# every upstream value this checkout saw; the fork-point is where H left the
# newest of them. With no rewrite it equals merge-base(H,U).
gm_boundary_check() {
    local tref="$1" h="$2" u="$3" fp mb
    GM_SLUG=""; GM_REFUSAL=""
    fp="$(_ait_data_git merge-base --fork-point "$tref" "$h" 2>/dev/null)" || fp=""
    mb="$(_ait_data_git merge-base "$h" "$u" 2>/dev/null)" || mb=""
    if [[ -z "$fp" || -z "$mb" ]]; then
        _gm_refuse boundary_unverified \
            "the fork point of ${h:0:12} from $tref could not be established, so the remote's history cannot be verified"
        return 1
    fi
    if [[ "$fp" != "$mb" ]]; then
        _gm_refuse boundary_unverified \
            "the remote branch was rewound or rewritten: this checkout forked from ${fp:0:12}, which the remote no longer has (merge base ${mb:0:12})"
        return 1
    fi
    return 0
}

# gm_apply_check <H> <c> <unknown> [protected…] — may the fast-forward H -> c
# run? The read-only half of applying any merge commit built from committed
# content (the plain guarded merge's and the resolver's alike). 0 / 1.
gm_apply_check() {
    gm_ff_check "$@"
}

# gm_publish_cas <remote> <merge-ref> <expected-remote U> <candidate c>
# Publish exactly c, and only over exactly U. 0 published; 1 refused, nothing
# published (remote_moved: the remote ref is no longer U); 2 failed, nothing
# published (not a fast-forward from U, or a network/auth failure —
# GM_ERROR/GM_ERROR_DETAIL).
#
# The lease is a compare-and-swap: the remote ref is updated only if it is still
# exactly U. c descends from U (checked first), so the update is a fast-forward
# and the lease never forces anything — it only refuses a remote that moved,
# whether it advanced or was rewound.
gm_publish_cas() {
    local remote="$1" mref="$2" u="$3" c="$4" out rc=0
    GM_ERROR=""; GM_ERROR_DETAIL=""
    if ! _ait_data_git merge-base --is-ancestor "$u" "$c" 2>/dev/null; then
        _gm_fail publish_not_ff "${c:0:12} does not descend from ${u:0:12}; nothing was published"
        return 2
    fi
    # One ref only: no tag a push.followTags setting would add, and no
    # submodule push (the same exclusions as aitask_web_merge.sh's publish).
    out="$(_task_push_git push --porcelain --no-follow-tags --no-recurse-submodules \
        "--force-with-lease=${mref}:${u}" "$remote" "${c}:${mref}" 2>&1)" || rc=$?
    (( rc == 0 )) && return 0
    case "$out" in
        *"stale info"*|*"[rejected]"*|*"non-fast-forward"*|*"fetch first"*)
            _gm_refuse remote_moved \
                "the remote branch moved after ${u:0:12} was fetched; nothing was published"
            return 1 ;;
    esac
    local one="${out//$'\n'/ }"
    _gm_fail publish_failed "the push of ${c:0:12} failed (rc=$rc): ${one//[[:cntrl:]]/?}"
    return 2
}

# gm_resolve_isolated <H> <U> <message> — resolve a merge of H into U whose
# conflicts are the task-file conflicts the existing resolver handles
# (lib/task_automerge.sh → board/aitask_merge.py), on COMMITTED content only, in
# a temporary checkout of its own. The data worktree, its index and HEAD are
# never touched.
#   0 resolved (GM_RESOLVED=<c>, parents U then H);
#   1 declined (unresolved_conflict / resolver_unavailable / multiple_merge_bases);
#   2 failed (GM_ERROR=resolve_failed / resolve_cleanup_failed), nothing built.
#
# The orientation is the rebase's — ours = upstream U, theirs = local H — which
# is what the driver's --rebase mode expects. Every step is proven, never
# assumed (see the numbered checks below), and anything unexpected fails closed.
gm_resolve_isolated() {
    local h="$1" u="$2" msg="$3" n bases out line
    GM_RESOLVED=""; GM_ERROR=""; GM_ERROR_DETAIL=""; GM_SLUG=""; GM_REFUSAL=""
    if ! declare -F _ait_load_automerge >/dev/null 2>&1 || ! _ait_load_automerge; then
        _gm_refuse resolver_unavailable "the task-file conflict resolver is not installed"
        return 1
    fi
    bases="$(_ait_data_git merge-base --all "$h" "$u" 2>/dev/null)" || bases=""
    n=0
    [[ -n "$bases" ]] && n="$(printf '%s\n' "$bases" | wc -l | tr -d ' ')"
    if [[ "$n" != "1" ]]; then
        _gm_refuse multiple_merge_bases "expected exactly one merge base, found $n"
        return 1
    fi

    # The whole resolution runs in a subshell: _AIT_DATA_WORKTREE is re-pointed
    # at the temporary checkout there, so nothing leaks into the caller. Its one
    # result line is the only thing read back.
    _ait_detect_data_worktree
    out="$(_gm_resolve_isolated_child "$h" "$u" "$msg" "$_AIT_DATA_WORKTREE")" || true
    line="${out##*$'\n'}"
    case "$line" in
        "RESOLVED "*)
            GM_RESOLVED="${line#RESOLVED }"
            if [[ "$GM_RESOLVED" =~ ^[0-9a-f]{40,64}$ ]]; then return 0; fi
            GM_RESOLVED=""
            _gm_fail resolve_failed "the resolver returned no commit id"
            return 2 ;;
        "UNRESOLVED "*)
            _gm_refuse unresolved_conflict "the resolver could not merge: ${line#UNRESOLVED }"
            return 1 ;;
        "CLEANUP_FAILED "*)
            _gm_fail resolve_cleanup_failed "${line#CLEANUP_FAILED }"
            return 2 ;;
        "FAILED "*)
            _gm_fail resolve_failed "${line#FAILED }"
            return 2 ;;
    esac
    _gm_fail resolve_failed "the isolated resolution produced no result"
    return 2
}

# _gm_nul_list — read NUL-separated names from stdin into _GM_NUL (indexed).
# The caller copies them into its own set: a nameref (`local -n`) needs Bash 4.3,
# and the supported floor is 4.0.
_gm_nul_list() {
    local p
    _GM_NUL=()
    while IFS= read -r -d '' p; do [[ -n "$p" ]] && _GM_NUL+=("$p"); done
    return 0
}

# The child: stdout carries exactly one result line, last.
#   RESOLVED <c> | UNRESOLVED <files> | FAILED <why> | CLEANUP_FAILED <text>
_gm_resolve_isolated_child() (
    local h="$1" u="$2" msg="$3" main_wt="$4"
    local tmp wt result="" mrc=0 orc=0 ot mh hd scan_rc=0 tree c
    tmp="$(mktemp -d "${TMPDIR:-/tmp}/ait_resolve.XXXXXX")" || { echo "FAILED mktemp"; exit 0; }
    wt="$tmp/wt"

    _gm_child_finish() {
        # Cleanup of THIS invocation's checkout only — never a repo-wide
        # `git worktree prune`, which would also drop the registration of any
        # other linked checkout that happens to be unavailable right now.
        local cerr crc=0
        if [[ -d "$wt" ]]; then
            git -C "$wt" merge --abort >/dev/null 2>&1 || true
            cerr="$(LC_ALL=C git -C "$main_wt" worktree remove --force "$wt" 2>&1)" || crc=$?
        fi
        rm -rf "$tmp" 2>/dev/null || true
        if (( crc != 0 )) || [[ -e "$wt" ]]; then
            local one="${cerr//$'\n'/ }"
            warn "task data sync: could not remove the isolated checkout $wt: ${one:-still present} — remove it with './ait git worktree remove --force $wt'"
            echo "CLEANUP_FAILED could not remove the isolated checkout $wt"
            return
        fi
        echo "$result"
    }

    if ! LC_ALL=C git -C "$main_wt" -c core.hooksPath=/dev/null worktree add --detach --quiet "$wt" "$u" >/dev/null 2>&1; then
        rm -rf "$tmp" 2>/dev/null || true
        echo "FAILED could not create the isolated checkout"
        exit 0
    fi
    # Re-pointed only inside this subshell (printf -v keeps shellcheck from
    # flagging every reader of the variable elsewhere as a lost subshell write).
    printf -v _AIT_DATA_WORKTREE '%s' "$wt"

    # Oracle: the same merge, same order (U first, then H), same config and
    # attributes, computed without touching any worktree.
    # NUL-separated output goes through files: $( ) would drop the NULs.
    _ait_data_git "${AIT_RECONCILE_GIT_OPTS[@]}" -c core.hooksPath=/dev/null \
        merge-tree --write-tree -z --name-only --no-messages "$u" "$h" \
        > "$tmp/oracle" 2>/dev/null || orc=$?
    # Every "${…[@]}" over these sets below is guarded by a count: before Bash
    # 4.4, `set -u` treats an empty array's expansion as unbound.
    local p
    declare -A OC=() SCAN=() DR=()
    if (( orc != 0 && orc != 1 )); then
        result="FAILED oracle_unavailable (merge-tree rc=$orc)"; _gm_child_finish; exit 0
    fi
    ot=""
    IFS= read -r -d '' ot < "$tmp/oracle" || true
    if [[ ! "$ot" =~ ^[0-9a-f]{40,64}$ ]]; then
        result="FAILED oracle_unavailable (no tree id)"; _gm_child_finish; exit 0
    fi
    _gm_nul_list < <(tail -c +$(( ${#ot} + 2 )) "$tmp/oracle")
    for p in ${_GM_NUL[@]+"${_GM_NUL[@]}"}; do OC["$p"]=1; done
    if (( orc == 1 && ${#OC[@]} == 0 )) || (( orc == 0 && ${#OC[@]} != 0 )); then
        result="FAILED oracle_inconsistent (rc=$orc, ${#OC[@]} conflicted)"; _gm_child_finish; exit 0
    fi

    _ait_data_git "${AIT_RECONCILE_GIT_OPTS[@]}" -c core.hooksPath=/dev/null \
        merge --no-ff --no-commit --no-autostash --quiet "$h" >/dev/null 2>&1 || mrc=$?
    # Merge-state proof. The merge must agree with the oracle, and its state must
    # be exactly "U merging H" — a fatal merge (e.g. a signature refusal) leaves
    # no MERGE_HEAD and an untouched U index, which must never become a commit.
    if (( mrc != 0 && mrc != 1 )); then
        result="FAILED merge_rc=$mrc"; _gm_child_finish; exit 0
    fi
    if (( (mrc == 0) != (${#OC[@]} == 0) )); then
        result="FAILED merge_disagrees_with_oracle (merge rc=$mrc, oracle ${#OC[@]} conflicted)"; _gm_child_finish; exit 0
    fi
    mh="$(_gm_rev MERGE_HEAD)"; hd="$(_gm_rev HEAD)"
    if [[ "$mh" != "$h" || "$hd" != "$u" ]]; then
        result="FAILED merge_state (MERGE_HEAD=${mh:-none} HEAD=${hd:-none})"; _gm_child_finish; exit 0
    fi
    _ait_data_git diff --name-only -z --diff-filter=U > "$tmp/scan" 2>/dev/null || scan_rc=$?
    if (( scan_rc != 0 )); then
        result="FAILED conflict_scan (rc=$scan_rc)"; _gm_child_finish; exit 0
    fi
    _gm_nul_list < "$tmp/scan"
    for p in ${_GM_NUL[@]+"${_GM_NUL[@]}"}; do SCAN["$p"]=1; done
    if (( ${#SCAN[@]} != ${#OC[@]} )); then
        result="FAILED conflict_set_mismatch"; _gm_child_finish; exit 0
    fi
    if (( ${#OC[@]} )); then
        for p in "${!OC[@]}"; do
            [[ -n "${SCAN[$p]:-}" ]] || { result="FAILED conflict_set_mismatch"; _gm_child_finish; exit 0; }
        done
    fi

    # Resolve with the existing driver — only the conflicted files.
    if (( ${#OC[@]} )); then
        local list=""
        for p in "${!OC[@]}"; do list+="${p}"$'\n'; done
        if ! ait_automerge_files "${list%$'\n'}"; then
            local rem="${AIT_AUTOMERGE_REMAINING//$'\n'/ }"
            result="UNRESOLVED ${rem}"; _gm_child_finish; exit 0
        fi
        for p in "${!OC[@]}"; do DR["$p"]=1; done
    fi
    local unmerged urc=0
    unmerged="$(_ait_data_git ls-files -u -z 2>/dev/null | tr '\0' '\n')" || urc=$?
    if (( urc != 0 )); then
        result="FAILED unmerged_scan"; _gm_child_finish; exit 0
    fi
    if [[ -n "$unmerged" ]]; then
        result="UNRESOLVED $(printf '%s\n' "$unmerged" | awk '{print $NF}' | sort -u | tr '\n' ' ')"; _gm_child_finish; exit 0
    fi

    tree="$(_ait_data_git write-tree 2>/dev/null)" || tree=""
    if [[ ! "$tree" =~ ^[0-9a-f]{40,64}$ ]]; then
        result="FAILED write_tree"; _gm_child_finish; exit 0
    fi

    # Test-only seam: a hook may reassign `tree` here (bash's dynamic scope makes
    # the child's local visible to the eval) to simulate a resolver that did
    # nothing or rewrote a clean path; the proof below must then refuse it.
    _sync_test_seam pre_resolved_check

    # Result-consistency proof against the oracle: every path git merged by
    # itself must be byte-identical (mode and blob) to the oracle's; every path
    # it left conflicted must have been resolved by the driver, and must differ
    # from the oracle's marker version.
    local -a excl=()
    if (( ${#OC[@]} )); then
        for p in "${!OC[@]}"; do excl+=(":(exclude,literal)$p"); done
    fi
    if ! _ait_data_git diff --quiet "$ot" "$tree" -- . ${excl[@]+"${excl[@]}"} 2>/dev/null; then
        result="FAILED consistency (a path git merged cleanly differs from the oracle)"; _gm_child_finish; exit 0
    fi
    if (( ${#OC[@]} )); then
        for p in "${!OC[@]}"; do
            if [[ -z "${DR[$p]:-}" ]] \
               || GIT_LITERAL_PATHSPECS=1 _ait_data_git diff --quiet "$ot" "$tree" -- "$p" 2>/dev/null; then
                result="FAILED consistency (conflicted $(_gm_show "$p") was not resolved)"; _gm_child_finish; exit 0
            fi
        done
    fi

    local m="$msg"
    (( ${#DR[@]} )) && m="$msg (auto-merged ${#DR[@]} task file(s))"
    c="$(_ait_data_git commit-tree "$tree" -p "$u" -p "$h" -m "$m" 2>/dev/null)" || c=""
    if [[ ! "$c" =~ ^[0-9a-f]{40,64}$ ]]; then
        result="FAILED commit_tree"; _gm_child_finish; exit 0
    fi
    result="RESOLVED $c"
    _gm_child_finish
    exit 0
)
