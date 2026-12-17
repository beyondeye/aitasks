#!/usr/bin/env bash
# data_symlinks.sh - Canonical creation of the branch-mode data layout.
#
#   <root>/.aitask-data        the data-branch worktree (or a symlink to it)
#   <root>/aitasks  -> .aitask-data/aitasks
#   <root>/aiplans  -> .aitask-data/aiplans
#
# The RELATIVE link form above is load-bearing: install.sh's ensure_data_root()
# recognizes ONLY `.aitask-data/<name>` and die()s on anything else. Do not
# change the target spelling here without changing that check in the same
# commit. tests/test_init_data.sh pins the emitted target for that reason.
#
# Two functions, two different postures:
#
#   ait_ensure_data_symlinks   the PRIMARY checkout path (ait setup,
#                              aitask_init_data.sh). Creates what is absent and
#                              leaves an existing, resolving link alone —
#                              semantics unchanged from the two inline copies it
#                              replaced, so the install flow gains no new
#                              behaviour.
#   ait_link_worktree_data     the LINKED WORKTREE path. Validates existing
#                              entries and repairs mismatches, because inside a
#                              task worktree all three names are framework-owned
#                              and gitignored — a stale link to another
#                              checkout's data branch is drift to fix, not user
#                              state to preserve.
#
# Neither function ever replaces an entry that is not a symlink.
#
# The aitask-data branch helpers at the end (ait_fetch_data_branch,
# ait_ensure_local_data_branch, ait_reconcile_data_branch_upstream,
# ait_report_data_branch_upstream) are shared by the same two bootstrap paths,
# so a --single-branch clone gets a working upstream from either (t2127).

[[ -n "${_AIT_DATA_SYMLINKS_LOADED:-}" ]] && return 0
_AIT_DATA_SYMLINKS_LOADED=1

# warn() comes from terminal_compat.sh. Source it here rather than relying on
# the caller having done so — this lib is sourced by two scripts and must not
# depend on their ordering.
# Startup sources — contract: aidocs/framework/shell_conventions.md (source-on-startup); scanner: tests/lib/shell_startup_closure.py
# shellcheck source=terminal_compat.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/terminal_compat.sh"

AIT_DATA_DIR_NAME=".aitask-data"
AIT_DATA_LINKS=(aitasks aiplans)
# The branch the .aitask-data worktree checks out. AIT_DATA_BRANCH_SPEC below
# and ait_data_dir_for_checkout both read it.
AIT_DATA_BRANCH_NAME="aitask-data"

# ait_data_link_target <name> -> the required raw target for <root>/<name>.
# One definition so the writer and every validator agree by construction.
ait_data_link_target() {
    printf '%s/%s' "$AIT_DATA_DIR_NAME" "$1"
}

# ait_canon_path <path> -> the physical, symlink-resolved absolute path, or
# empty (status 1) when <path> is not an existing directory. Both sides of every
# identity comparison below go through this, so a symlinked checkout cannot make
# two spellings of the same directory compare unequal.
ait_canon_path() {
    [[ -d "$1" ]] || return 1
    ( cd "$1" 2>/dev/null && pwd -P ) || return 1
}

# ait_main_worktree_root <dir>
#   Sets AIT_WT_MAIN_ROOT to the canonical root of <dir>'s repository MAIN
#   worktree. Returns 0 on success, 1 when <dir> is not inside a git repository,
#   2 when it is but the root could not be resolved.
#
#   Resolution goes through the git-common-dir, and is deliberately
#   PARSE-FREE: every value flows through a variable, so a repository path
#   containing a newline (or any other separator) resolves like any other.
#   `git worktree list --porcelain` cannot be used for this -- it emits such a
#   path raw and unquoted, so splitting its first record truncates it, and its
#   `-z` form needs git 2.36 AND cannot survive `$(...)`, which strips NUL.
#
#   Two candidates, in order, because neither alone covers every layout:
#
#     1. `rev-parse --show-toplevel` run FROM the common dir. A submodule's
#        gitdir (<super>/.git/modules/<name>) carries core.worktree, so this
#        maps it onto the real checkout. It must be `-C <common>`, never
#        `--git-dir=<common>`: the latter makes git treat the CALLER's cwd as
#        the work tree and cheerfully returns the caller's own repository root.
#     2. Otherwise `dirname <common>` -- git's own definition of the main
#        worktree for an ordinary repository, where the gitdir has no
#        core.worktree and candidate 1 exits non-zero.
#
#   The winner is then VALIDATED: it must be a working tree that is its own
#   toplevel. Without that, a deinitialized submodule would fall through to
#   candidate 2 and yield <super>/.git/modules -- an existing directory, which
#   is exactly the silent-wrong-answer class this helper exists to remove. A
#   failed validation is state 2, never a guess.
#
#   KNOWN LAYOUT BOUNDARY -- `git init --separate-git-dir` answers state 2.
#   That linkage is one-way: the checkout's .git FILE points at the gitdir, but
#   the gitdir gets no core.worktree, so nothing in it names the checkout. Git
#   itself cannot resolve it either -- `git worktree list` reports that repo's
#   main worktree as the gitdir. Refusing is deliberate and is an improvement on
#   the dirname() form, which returned the gitdir's PARENT and let every probe
#   run against an unrelated directory.
#
#   Derives everything FROM <dir>, so no ambient cwd can select a different
#   repository and the same-repo property every caller relies on is free.
#
#   --same-repo (opt-in second argument, t2510_2): additionally require the
#   chosen root's own canonical git-common-dir to equal <dir>'s. Candidate 2
#   validates only that the root is SOME repository's toplevel; when a
#   --separate-git-dir gitdir sits inside another repository's working tree,
#   its dirname is that OTHER repository's root and passes. A mismatch, or a
#   probe that fails, is state 2. Callers that act on the root (locks,
#   worktree removal) pass it.
ait_main_worktree_root() {
    local dir="${1:-.}" check="${2:-}" common root verify canon root_common
    common="$(cd "$dir" 2>/dev/null && git rev-parse --git-common-dir 2>/dev/null)" || return 1
    [[ -n "$common" ]] || return 1
    common="$(cd "$dir" 2>/dev/null && ait_canon_path "$common")" || return 2
    root="$(git -C "$common" rev-parse --show-toplevel 2>/dev/null)" || root=""
    [[ -n "$root" ]] || root="$(dirname "$common")"
    canon="$(ait_canon_path "$root")" || return 2
    verify="$(git -C "$canon" rev-parse --show-toplevel 2>/dev/null)" || return 2
    verify="$(ait_canon_path "$verify")" || return 2
    [[ "$verify" == "$canon" ]] || return 2
    if [[ "$check" == "--same-repo" ]]; then
        root_common="$(cd "$canon" 2>/dev/null && git rev-parse --git-common-dir 2>/dev/null)" || return 2
        [[ -n "$root_common" ]] || return 2
        root_common="$(cd "$canon" 2>/dev/null && ait_canon_path "$root_common")" || return 2
        [[ "$root_common" == "$common" ]] || return 2
    fi
    AIT_WT_MAIN_ROOT="$canon"
    return 0
}

# ait_worktree_path_protected <path> <main_root> <git_common_dir>
#
#   Returns 0 when <path> must never be created, reused or removed as a task or
#   integration worktree (t2510_2): the git common dir or anything inside it;
#   an ancestor of (or equal to) the common dir or the main root; the
#   `.aitask-data` worktree or anything inside it; the AgentCrew area
#   (lib/agentcrew_utils.sh) or anything inside it -- `ait crew init` creates
#   `.aitask-crews/crew-<id>` in whichever checkout it runs from, so ANY path
#   with a `.aitask-crews` component is protected (the path layout, never the
#   branch name, is what identifies a crew).
#
#   <path> need not exist: its nearest existing ancestor is canonicalized and
#   the rest appended, so a destination reached through a symlinked parent is
#   judged by where it really lands. A path whose anchors cannot be
#   canonicalized is protected (fail closed). Returns 1 otherwise.
ait_worktree_path_protected() {
    local p main common rest="" head c area
    head="$1"
    until p="$(ait_canon_path "$head" 2>/dev/null)"; do
        [[ "$head" == / || "$head" == . || -z "$head" ]] && return 0
        rest="/$(basename -- "$head")$rest"
        head="$(dirname -- "$head")"
    done
    p="${p%/}$rest"
    [[ "$1/" == */.aitask-crews/* || "$p/" == */.aitask-crews/* ]] && return 0
    main="$(ait_canon_path "$2" 2>/dev/null)" || return 0
    common="$(ait_canon_path "$3" 2>/dev/null)" || return 0
    [[ "$p" == "$common" || "$p" == "$common"/* ]] && return 0
    for c in "$common" "$main"; do
        [[ "$c" == "$p" || "$c" == "${p%/}"/* ]] && return 0
    done
    for area in .aitask-data .aitask-crews; do
        c="$main/$area"
        if [[ -e "$c" || -L "$c" ]]; then
            c="$(ait_canon_path "$c" 2>/dev/null)" || return 0
        fi
        [[ "$p" == "$c" || "$p" == "$c"/* ]] && return 0
    done
    return 1
}

# ait_linked_worktree_roots <dir>
#   Classifies <dir> against its repository's worktree topology. On success sets
#   BOTH AIT_WT_TOPLEVEL (this checkout's root) and AIT_WT_MAIN_ROOT (the
#   primary's). Three states, because "cannot classify" is its own answer and
#   must never be read as a negative:
#
#     0  <dir> is inside a LINKED worktree            -> act on it
#     1  definitively NOT linked: the primary checkout (a submodule's included),
#        a plain subdirectory of one, or not a repository at all
#     2  indeterminate: inside a repository, but the topology did not resolve
#        -> callers must refuse conservatively, never fall through
#
#   The predicate is `--git-dir != --git-common-dir`. They are equal exactly
#   when the checkout owns its repository -- an ordinary primary, a submodule's
#   primary (whose pair is <super>/.git/modules/<name> on both sides), and a
#   `--separate-git-dir` checkout -- and differ only for a linked worktree,
#   whose git-dir is <common>/worktrees/<name>. Comparing roots instead (the
#   toplevel against dirname(git-common-dir)) misreads every submodule primary
#   as linked.
#
#   Deliberately NOT using `--path-format=absolute` (git 2.31+): it would make
#   every older git indeterminate, and callers refuse on indeterminate. Both
#   options used here predate that by years, and each side is canonicalized
#   against <dir> so a relative answer resolves correctly.
ait_linked_worktree_roots() {
    local dir="${1:-.}" gitdir common toplevel
    gitdir="$(cd "$dir" 2>/dev/null && git rev-parse --git-dir 2>/dev/null)" || return 1
    [[ -n "$gitdir" ]] || return 1
    common="$(cd "$dir" 2>/dev/null && git rev-parse --git-common-dir 2>/dev/null)" || return 2
    [[ -n "$common" ]] || return 2
    gitdir="$(cd "$dir" 2>/dev/null && ait_canon_path "$gitdir")" || return 2
    common="$(cd "$dir" 2>/dev/null && ait_canon_path "$common")" || return 2
    # Equal => this checkout owns its repository: not a linked worktree.
    [[ "$gitdir" != "$common" ]] || return 1
    toplevel="$(ait_canon_path \
        "$(git -C "$dir" rev-parse --show-toplevel 2>/dev/null)" 2>/dev/null)" || return 2
    [[ -n "$toplevel" ]] || return 2
    ait_main_worktree_root "$dir" || return 2
    [[ "$toplevel" != "$AIT_WT_MAIN_ROOT" ]] || return 2
    # shellcheck disable=SC2034  # out-param: read by callers alongside AIT_WT_MAIN_ROOT
    AIT_WT_TOPLEVEL="$toplevel"
    return 0
}

# ait_expected_data_dir <main_root>
#   The canonical path of the primary's data worktree, <main_root>/.aitask-data.
#   One definition of "the data dir a checkout must point at", shared by
#   ait_link_worktree_data (which writes a linked worktree's .aitask-data link)
#   and ait_data_dir_for_checkout (which validates one), so they cannot drift.
ait_expected_data_dir() {
    ait_canon_path "$1/$AIT_DATA_DIR_NAME"
}

# ait_data_dir_for_checkout <dir>
#   Set AIT_DATA_DIR to the canonical path of the data worktree that the checkout
#   at <dir> (its toplevel) uses, after proving it is the framework's own, and
#   print it. Returns 1, with AIT_DATA_DIR_ERR naming the failed check, otherwise.
#   Read-only. Call it directly, not inside $(...), when the error matters: a
#   command substitution's subshell drops both variables.
#
#   The accepted layouts are exactly the ones the framework writes:
#     - the primary checkout: .aitask-data is a real directory (git worktree add);
#     - a linked task checkout given the layout by ait_link_worktree_data
#       (`aitask_init_data.sh --link-worktree`): .aitask-data is a symlink whose
#       canonical target is ait_expected_data_dir of the primary.
#   The directory must then BE the primary's data worktree, which
#   `rev-parse --is-inside-work-tree` cannot show (it is true for any directory
#   inside the primary): its own worktree toplevel, in the primary's repository,
#   not the primary itself, with the data branch checked out.
ait_data_dir_for_checkout() {
    local dir="$1" proj rc=0 data common_main common_data top branch
    AIT_DATA_DIR=""
    AIT_DATA_DIR_ERR=""
    proj="$(ait_canon_path "$dir")" || { AIT_DATA_DIR_ERR="checkout-unreadable"; return 1; }
    ait_linked_worktree_roots "$proj" || rc=$?
    case "$rc" in
        0)
            if [[ ! -L "$proj/$AIT_DATA_DIR_NAME" ]]; then
                AIT_DATA_DIR_ERR="linked-checkout-data-not-link"; return 1
            fi
            data="$(ait_expected_data_dir "$AIT_WT_MAIN_ROOT")" \
                || { AIT_DATA_DIR_ERR="primary-has-no-data-dir"; return 1; }
            [[ "$(ait_canon_path "$proj/$AIT_DATA_DIR_NAME" 2>/dev/null)" == "$data" ]] \
                || { AIT_DATA_DIR_ERR="foreign-data-link"; return 1; }
            ;;
        1)
            if ! ait_main_worktree_root "$proj" || [[ "$AIT_WT_MAIN_ROOT" != "$proj" ]]; then
                AIT_DATA_DIR_ERR="not-a-checkout-root"; return 1
            fi
            if [[ -L "$proj/$AIT_DATA_DIR_NAME" || ! -d "$proj/$AIT_DATA_DIR_NAME" ]]; then
                AIT_DATA_DIR_ERR="primary-data-not-dir"; return 1
            fi
            data="$(ait_expected_data_dir "$proj")" \
                || { AIT_DATA_DIR_ERR="primary-data-not-dir"; return 1; }
            ;;
        *)
            AIT_DATA_DIR_ERR="topology-indeterminate"; return 1 ;;
    esac
    top="$(git -C "$data" rev-parse --show-toplevel 2>/dev/null)" \
        && top="$(ait_canon_path "$top")" && [[ "$top" == "$data" ]] \
        || { AIT_DATA_DIR_ERR="data-not-worktree-root"; return 1; }
    [[ "$data" != "$AIT_WT_MAIN_ROOT" ]] || { AIT_DATA_DIR_ERR="data-is-primary"; return 1; }
    common_main="$(cd "$AIT_WT_MAIN_ROOT" 2>/dev/null && git rev-parse --git-common-dir 2>/dev/null)" \
        && common_main="$(cd "$AIT_WT_MAIN_ROOT" && ait_canon_path "$common_main")" \
        || { AIT_DATA_DIR_ERR="primary-common-dir"; return 1; }
    common_data="$(cd "$data" 2>/dev/null && git rev-parse --git-common-dir 2>/dev/null)" \
        && common_data="$(cd "$data" && ait_canon_path "$common_data")" \
        || { AIT_DATA_DIR_ERR="data-common-dir"; return 1; }
    [[ "$common_data" == "$common_main" ]] || { AIT_DATA_DIR_ERR="data-other-repository"; return 1; }
    branch="$(git -C "$data" symbolic-ref --short -q HEAD 2>/dev/null)" || branch=""
    [[ "$branch" == "$AIT_DATA_BRANCH_NAME" ]] || { AIT_DATA_DIR_ERR="data-wrong-branch"; return 1; }
    AIT_DATA_DIR="$data"
    printf '%s\n' "$data"
}

# ait_resolve_data_root <project_dir>
#   Set AIT_DATA_ROOT to the canonical directory that <project_dir>/aitasks
#   stands for, and print it; or return 1 with AIT_DATA_DIR_ERR set. Read-only.
#   Same subshell caveat as ait_data_dir_for_checkout.
#     - aitasks is a real directory  -> legacy layout, that directory;
#     - aitasks is the framework's link (exactly ait_data_link_target aitasks) ->
#       <data worktree>/aitasks, the data worktree proven by
#       ait_data_dir_for_checkout, and that aitasks a real directory.
#   Anything else (another or dangling link, a foreign data dir) fails. Callers
#   that must refuse links apply their no-link check BENEATH the returned root:
#   the aitasks link itself is accepted here, by the layout rule, not there.
ait_resolve_data_root() {
    local proj target data
    AIT_DATA_ROOT=""
    AIT_DATA_DIR_ERR=""
    proj="$(ait_canon_path "$1")" || { AIT_DATA_DIR_ERR="checkout-unreadable"; return 1; }
    if [[ ! -L "$proj/aitasks" ]]; then
        if [[ -d "$proj/aitasks" ]]; then
            AIT_DATA_ROOT="$(ait_canon_path "$proj/aitasks")" \
                || { AIT_DATA_DIR_ERR="aitasks-unreadable"; return 1; }
            printf '%s\n' "$AIT_DATA_ROOT"
            return 0
        fi
        AIT_DATA_DIR_ERR="no-aitasks"; return 1
    fi
    target="$(readlink "$proj/aitasks")" || { AIT_DATA_DIR_ERR="aitasks-link-unreadable"; return 1; }
    [[ "$target" == "$(ait_data_link_target aitasks)" ]] \
        || { AIT_DATA_DIR_ERR="aitasks-link-target"; return 1; }
    # Called directly: its error and result travel in globals.
    ait_data_dir_for_checkout "$proj" >/dev/null || return 1
    data="$AIT_DATA_DIR"
    if [[ -L "$data/aitasks" || ! -d "$data/aitasks" ]]; then
        AIT_DATA_DIR_ERR="data-aitasks-not-dir"; return 1
    fi
    AIT_DATA_ROOT="$data/aitasks"
    printf '%s\n' "$AIT_DATA_ROOT"
}

# ait_ensure_data_symlinks <root>
#   Create the two data symlinks under <root> if absent; drop a dangling link
#   first. An existing, resolving link is left alone whatever its target — see
#   the posture note above. Idempotent.
#   Returns 1 if <root> is not a directory.
ait_ensure_data_symlinks() {
    local root="$1" name
    [[ -d "$root" ]] || return 1
    for name in "${AIT_DATA_LINKS[@]}"; do
        # Remove a broken symlink so the create below can repair it.
        if [[ -L "$root/$name" && ! -e "$root/$name" ]]; then
            rm -f "$root/$name"
        fi
        [[ -L "$root/$name" ]] || ln -sf "$(ait_data_link_target "$name")" "$root/$name"
    done
    return 0
}

# ait_link_worktree_data <worktree_root> <main_root>
#   Give a linked git worktree the primary's data layout. Runs in two phases so
#   the refusal contract is structural rather than remembered:
#
#     1. preflight (read-only) classifies ALL THREE entries and reports every
#        non-symlink conflict, having written nothing;
#     2. apply executes only the operations preflight collected.
#
#   A sequential per-entry loop could repair .aitask-data, then hit a real
#   `aitasks` directory and fail, leaving a partially rewritten worktree while
#   claiming it refused. There is deliberately no path from a conflict to a
#   write.
#
#   Sets AIT_LINK_WORKTREE_CHANGED=1 when anything was created or repaired, 0
#   when every entry was already exactly correct.
#   Returns 1 on an unusable argument, 2 when an entry blocks the link.
ait_link_worktree_data() {
    local wt="$1" main="$2"
    local wt_canon main_canon data_canon name target actual i
    # Parallel arrays rather than a delimited encoding: a readlink target may
    # legitimately contain any character except NUL, and a packed record would
    # truncate it.
    local -a op_name=() op_target=() op_old=() conflicts=()

    # shellcheck disable=SC2034  # read by callers to pick LINKED vs ALREADY_LINKED
    AIT_LINK_WORKTREE_CHANGED=0

    wt_canon="$(ait_canon_path "$wt")" || return 1
    main_canon="$(ait_canon_path "$main")" || return 1
    data_canon="$(ait_expected_data_dir "$main_canon")" || return 1

    # --- Phase 1: preflight (read-only) ---

    # The .aitask-data entry is validated by CANONICAL TARGET: a link into
    # another checkout's data branch resolves perfectly well and would silently
    # point ./ait and the whole suite at the wrong repo's task data.
    if [[ -L "$wt_canon/$AIT_DATA_DIR_NAME" ]]; then
        actual="$(ait_canon_path "$wt_canon/$AIT_DATA_DIR_NAME" || true)"
        if [[ "$actual" != "$data_canon" ]]; then
            op_name+=("$AIT_DATA_DIR_NAME")
            op_target+=("$data_canon")
            op_old+=("${actual:-$(readlink "$wt_canon/$AIT_DATA_DIR_NAME")}")
        fi
    elif [[ -e "$wt_canon/$AIT_DATA_DIR_NAME" ]]; then
        conflicts+=("$wt_canon/$AIT_DATA_DIR_NAME")
    else
        op_name+=("$AIT_DATA_DIR_NAME"); op_target+=("$data_canon"); op_old+=("")
    fi

    # The two data links are validated by RAW target against the one literal
    # install.sh also recognizes, so the two checks drift together or not at all.
    for name in "${AIT_DATA_LINKS[@]}"; do
        target="$(ait_data_link_target "$name")"
        if [[ -L "$wt_canon/$name" ]]; then
            actual="$(readlink "$wt_canon/$name")"
            if [[ "$actual" != "$target" ]]; then
                op_name+=("$name"); op_target+=("$target"); op_old+=("$actual")
            fi
        elif [[ -e "$wt_canon/$name" ]]; then
            conflicts+=("$wt_canon/$name")
        else
            op_name+=("$name"); op_target+=("$target"); op_old+=("")
        fi
    done

    # Report EVERY conflict, not just the first — the caller is about to be told
    # to resolve them by hand.
    if (( ${#conflicts[@]} > 0 )); then
        warn "refusing to link worktree data: these paths exist and are not symlinks:" >&2
        printf '  %s\n' "${conflicts[@]}" >&2
        warn "remove or move them yourself; this helper never replaces a real file or directory" >&2
        return 2
    fi

    # --- Phase 2: apply ---
    for (( i = 0; i < ${#op_name[@]}; i++ )); do
        [[ -z "${op_old[i]}" ]] \
            || warn "repointing $wt_canon/${op_name[i]} (was: ${op_old[i]})" >&2
        rm -f "$wt_canon/${op_name[i]}"
        ln -s "${op_target[i]}" "$wt_canon/${op_name[i]}"
        # shellcheck disable=SC2034  # read by callers to pick LINKED vs ALREADY_LINKED
        AIT_LINK_WORKTREE_CHANGED=1
    done
    return 0
}

# --- The aitask-data branch and its origin upstream (t2127) ------------------
# A --single-branch clone maps only its one branch in remote.origin.fetch, which
# breaks the data branch twice over: a bare `git fetch origin aitask-data` lands
# in FETCH_HEAD alone (no tracking ref, so the `git worktree add` DWIM finds
# nothing), and git resolves aitask-data@{u} by mapping branch.aitask-data.merge
# through those refspecs, so @{u} -- which `ait sync` pins -- stays unresolvable
# even once branch config and tracking ref both exist. Download and
# normalization are separate on purpose: the fetch is network-only, the
# reconcile is config-only and runs on every route (fetch, create, a local
# branch, setup's re-run).

AIT_DATA_BRANCH_SPEC="+refs/heads/${AIT_DATA_BRANCH_NAME}:refs/remotes/origin/${AIT_DATA_BRANCH_NAME}"

# ait_fetch_data_branch <repo_dir>
#   Download origin's aitask-data into refs/remotes/origin/aitask-data with an
#   explicit refspec. Writes no config. On failure git's message is left in
#   AIT_DATA_FETCH_ERR.
ait_fetch_data_branch() {
    AIT_DATA_FETCH_ERR=""
    # shellcheck disable=SC2034  # out-param: read by the two callers' warnings
    AIT_DATA_FETCH_ERR="$(git -C "$1" fetch origin "$AIT_DATA_BRANCH_SPEC" 2>&1 >/dev/null)"
}

# ait_ensure_local_data_branch <repo_dir>
#   Create a local aitask-data from origin/aitask-data when only the tracking ref
#   exists. Replaces the worktree-add DWIM, which needs origin's fetch config to
#   map the branch; the upstream is set by ait_reconcile_data_branch_upstream.
ait_ensure_local_data_branch() {
    git -C "$1" show-ref --verify -q refs/heads/aitask-data && return 0
    git -C "$1" show-ref --verify -q refs/remotes/origin/aitask-data || return 0
    git -C "$1" branch -q --no-track aitask-data refs/remotes/origin/aitask-data
}

# _ait_data_branch_mapped <repo_dir> -- origin's fetch config maps aitask-data.
_ait_data_branch_mapped() {
    local v
    while IFS= read -r v; do
        case "${v#+}" in
            "refs/heads/*:refs/remotes/origin/*"|"${AIT_DATA_BRANCH_SPEC#+}") return 0 ;;
        esac
    done < <(git -C "$1" config --get-all remote.origin.fetch 2>/dev/null)
    return 1
}

# ait_reconcile_data_branch_upstream <repo_dir>
#   Network-free: make aitask-data@{u} resolve to origin/aitask-data. Leaves
#   alone a repo with no origin or no local aitask-data, an upstream configured
#   to anything else (a half-written one is reported, not rewritten), and a
#   branch never fetched or published -- the mapping is
#   written only once origin demonstrably carries the branch, because an exact
#   refspec whose source is missing makes every later `git fetch origin` fail.
#   Returns 0 resolved or nothing to do; 1 a write failed or @{u} still does not
#   resolve (message in AIT_DATA_UPSTREAM_ERR); 2 the upstream is
#   origin/aitask-data but its tracking ref has not been fetched yet.
ait_reconcile_data_branch_upstream() {
    local dir="$1" remote merge
    AIT_DATA_UPSTREAM_ERR=""
    git -C "$dir" remote get-url origin >/dev/null 2>&1 || return 0
    git -C "$dir" show-ref --verify -q refs/heads/aitask-data || return 0
    remote="$(git -C "$dir" config --get branch.aitask-data.remote 2>/dev/null)" || remote=""
    merge="$(git -C "$dir" config --get branch.aitask-data.merge 2>/dev/null)" || merge=""
    if [[ -n "$remote" && -n "$merge" ]]; then
        [[ "$remote" == origin && "$merge" == refs/heads/aitask-data ]] || return 0
    elif [[ -n "$remote$merge" ]]; then
        # Half an upstream: no @{u} at all. The half that is set names
        # origin's aitask-data -> complete it below; anything else is a
        # half-written upstream elsewhere -> report it, never rewrite it.
        if [[ "${remote:-origin}" != origin || "${merge:-refs/heads/aitask-data}" != refs/heads/aitask-data ]]; then
            AIT_DATA_UPSTREAM_ERR="branch.aitask-data has an incomplete upstream (remote='$remote', merge='$merge'); left as is"
            return 1
        fi
        if ! git -C "$dir" show-ref --verify -q refs/remotes/origin/aitask-data; then
            AIT_DATA_UPSTREAM_ERR="branch.aitask-data has an incomplete upstream (remote='$remote', merge='$merge') and origin/aitask-data is not fetched; run 'git fetch origin $AIT_DATA_BRANCH_SPEC', then 'ait setup'"
            return 1
        fi
        merge=""
    elif ! git -C "$dir" show-ref --verify -q refs/remotes/origin/aitask-data; then
        return 0
    fi
    if ! _ait_data_branch_mapped "$dir"; then
        if ! AIT_DATA_UPSTREAM_ERR="$(git -C "$dir" config --add remote.origin.fetch "$AIT_DATA_BRANCH_SPEC" 2>&1)"; then
            AIT_DATA_UPSTREAM_ERR="could not add $AIT_DATA_BRANCH_SPEC to remote.origin.fetch: ${AIT_DATA_UPSTREAM_ERR:-<no output>}"
            return 1
        fi
    fi
    git -C "$dir" show-ref --verify -q refs/remotes/origin/aitask-data || return 2
    if [[ -z "$merge" ]]; then
        AIT_DATA_UPSTREAM_ERR="$(git -C "$dir" branch -q --set-upstream-to=origin/aitask-data aitask-data 2>&1)" || return 1
    fi
    if ! git -C "$dir" rev-parse --verify -q 'aitask-data@{u}' >/dev/null; then
        AIT_DATA_UPSTREAM_ERR="aitask-data@{u} still does not resolve"
        return 1
    fi
    return 0
}

# ait_report_data_branch_upstream <repo_dir>
#   Run the reconcile and report on stderr. Never fails the caller: the layout
#   is usable without an upstream, only `ait sync` needs it.
ait_report_data_branch_upstream() {
    local rc=0
    ait_reconcile_data_branch_upstream "$1" || rc=$?
    case "$rc" in
        1) warn "Could not make origin/aitask-data the aitask-data branch's upstream ('ait sync' needs it): ${AIT_DATA_UPSTREAM_ERR:-<no output>}" ;;
        2) info "  The aitask-data branch's upstream origin/aitask-data is not fetched yet; the next 'ait sync' fetches it." >&2 ;;
    esac
    return 0
}
