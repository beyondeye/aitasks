#!/usr/bin/env bash
# headless_prerenders.sh - the committed headless prerender set and its
# delivery to consumer projects (t2365).
#
# The framework commits pre-rendered `remote`-profile closures of the headless
# skills (aitask-pickrem / aitask-pickweb) so they load where `ait setup` never
# ran (Claude Code Web, a fresh clone). The release ships the exact file list as
# seed/headless_prerenders.txt (aitask_headless_manifest.sh writes it after the
# freshness check passed on the clean release checkout); install.sh and
# `ait setup` deliver the Codex part of that list into .agents/skills/.
#
# Manifest format, one line per file, sorted by path:
#     <sha256> <git-mode> <path>
# <git-mode> is 100644 or 100755 (regular files only); <path> is repo-relative.
#
# Delivery rules (aidocs/framework/skill_authoring_conventions.md):
#   - only the manifest's .agents/skills/ paths are written here; .claude/skills/
#     arrives through install.sh install_skills, .opencode/skills/ is staging-only;
#   - every path is classified BEFORE anything is written, independently of the
#     ignore rules (ait_manifest_changes). A protected path is never written and
#     callers union it into their dirty baseline, so the framework commit leaves
#     it alone;
#   - the staging source is verified against the manifest (hash, regular file, no
#     link beneath the resolved data root) before it is published.
#
# Sourceable, defines functions only. Bash 3.2 compatible (no associative arrays,
# no mapfile): install.sh may run under macOS's system bash.
[[ -n "${_AIT_HEADLESS_PRERENDERS_LOADED:-}" ]] && return 0
_AIT_HEADLESS_PRERENDERS_LOADED=1

_AIT_HEADLESS_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# warn/info come from terminal_compat.sh when the sourcer has not defined them
# (install.sh defines its own). A copy of this file sourced from a temp dir
# (install.sh's pre-extraction classification) has no siblings: then the
# caller's helpers are used, and the classifier needs none.
if ! declare -F warn >/dev/null && [[ -f "$_AIT_HEADLESS_LIB_DIR/terminal_compat.sh" ]]; then
    # shellcheck source=terminal_compat.sh
    source "$_AIT_HEADLESS_LIB_DIR/terminal_compat.sh"
fi

# ait_headless_prerender_dirs — the committed headless prerender dirs, one per
# line. The repo .gitignore re-includes exactly these (tests pin the parity) and
# `ait setup` writes the same negations into a consumer's .gitignore.
ait_headless_prerender_dirs() {
    printf '%s\n' \
        ".claude/skills/aitask-pickrem-remote-/" \
        ".agents/skills/aitask-pickrem-remote-codex-/" \
        ".opencode/skills/aitask-pickrem-remote-/" \
        ".claude/skills/aitask-pickweb-remote-/" \
        ".agents/skills/aitask-pickweb-remote-codex-/" \
        ".opencode/skills/aitask-pickweb-remote-/" \
        ".claude/skills/task-workflow-remote-/" \
        ".agents/skills/task-workflow-remote-codex-/" \
        ".opencode/skills/task-workflow-remote-/" \
        ".claude/skills/ait-git-remote-/" \
        ".agents/skills/ait-git-remote-codex-/" \
        ".opencode/skills/ait-git-remote-/"
}

# ait_headless_extra_files — tracked files outside those dirs that the headless
# entry points load: the Codex tool mapping every Codex SKILL.md points at.
ait_headless_extra_files() {
    printf '%s\n' ".agents/skills/codex_tool_mapping.md"
}

# ait_headless_sha256 <file> — the file's sha256 hex digest. Fed on stdin so the
# tool never sees the name (same method as lib/engine_install.sh engine_sha256).
ait_headless_sha256() {
    local out
    if command -v sha256sum >/dev/null 2>&1; then
        out="$(sha256sum 2>/dev/null < "$1")" || return 1
    elif command -v shasum >/dev/null 2>&1; then
        out="$(shasum -a 256 2>/dev/null < "$1")" || return 1
    else
        return 1
    fi
    out="${out%% *}"
    [[ "$out" =~ ^[0-9a-f]{64}$ ]] || return 1
    printf '%s\n' "$out"
}

# _ait_headless_mode_matches <file> <git-mode> — 0 when the file's executable
# bit is what <git-mode> records. The hash cannot see a `chmod +x`, but git
# stages it as 100755.
_ait_headless_mode_matches() {
    case "$2" in
        100755) [[ -x "$1" ]] ;;
        *)      [[ ! -x "$1" ]] ;;
    esac
}

# ait_headless_manifest_valid <manifest> — 0 when every line is well formed:
# 64-hex hash, mode 100644|100755, a relative path without `..` segments or
# leading/trailing slash. Any bad line rejects the whole manifest.
ait_headless_manifest_valid() {
    local m="$1" hash mode path extra n=0
    [[ -f "$m" ]] || return 1
    while IFS=' ' read -r hash mode path extra || [[ -n "$hash" ]]; do
        [[ -n "$hash$mode$path" ]] || continue
        [[ -z "$extra" ]] || return 1
        [[ "$hash" =~ ^[0-9a-f]{64}$ ]] || return 1
        [[ "$mode" == 100644 || "$mode" == 100755 ]] || return 1
        case "$path" in
            ""|/*|*/|*//*) return 1 ;;
        esac
        case "/$path/" in
            */../*|*/./*) return 1 ;;
        esac
        n=$((n + 1))
    done < "$m"
    (( n > 0 ))
}

# ait_headless_codex_lines <manifest> — the manifest lines whose path is a Codex
# delivery path (.agents/skills/…), unchanged.
ait_headless_codex_lines() {
    local hash mode path extra
    while IFS=' ' read -r hash mode path extra || [[ -n "$hash" ]]; do
        case "$path" in
            .agents/skills/?*) printf '%s %s %s\n' "$hash" "$mode" "$path" ;;
        esac
    done < "$1"
}

# ait_headless_ancestor_state <root> <relpath> — check every directory component
# of <relpath> below <root>, outermost first. For the first one that is a
# symlink or not a directory, prints `linked-ancestor<TAB><component>` or
# `non-dir-ancestor<TAB><component>` (<component> relative to <root>) and
# returns 1; returns 0 when all exist as real directories or the walk reaches
# one that is absent (its descendants are absent too). <root> itself is trusted.
ait_headless_ancestor_state() {
    local cur="$1" rest comp rel=""
    rest="${2%/*}"
    [[ "$rest" != "$2" ]] || return 0
    while [[ -n "$rest" ]]; do
        comp="${rest%%/*}"
        if [[ "$rest" == */* ]]; then rest="${rest#*/}"; else rest=""; fi
        cur="$cur/$comp"
        rel="${rel:+$rel/}$comp"
        if [[ -L "$cur" ]]; then printf 'linked-ancestor\t%s\n' "$rel"; return 1; fi
        [[ -e "$cur" ]] || return 0
        if [[ ! -d "$cur" ]]; then printf 'non-dir-ancestor\t%s\n' "$rel"; return 1; fi
    done
    return 0
}

# _ait_headless_git <project> <args...> — git in <project> with literal
# pathspecs (manifest paths are data, never pathspec magic).
_ait_headless_git() {
    local dir="$1"
    shift
    git --literal-pathspecs -C "$dir" "$@"
}

# _ait_headless_index_flagged <project> <path> — 0 when the index entry carries
# assume-unchanged (lowercase `git ls-files -v` tag) or skip-worktree (`S`), or
# when the flags cannot be read (fail safe).
_ait_headless_index_flagged() {
    local tag
    tag="$(_ait_headless_git "$1" ls-files -v -- "$2" 2>/dev/null)" || return 0
    tag="${tag%% *}"
    case "$tag" in
        H) return 1 ;;
        *) return 0 ;;
    esac
}

# _ait_headless_classify_untracked_bytes <file> <hash> <mode>
# Prints the protection reason for an untracked regular file judged by its bytes
# (bootstrap / no-git), or nothing when it is the release's own output.
_ait_headless_classify_untracked_bytes() {
    local h
    h="$(ait_headless_sha256 "$1")" || { echo "unverified"; return 0; }
    if [[ "$h" != "$2" ]]; then echo "divergent"; return 0; fi
    _ait_headless_mode_matches "$1" "$3" || echo "mode"
    return 0
}

# ait_manifest_changes <project_dir> <manifest> <mode>
#   Print `path<TAB>reason` for every Codex manifest path that this run must NOT
#   write or commit. Read-only. <mode>:
#     strict      framework tracked (.aitask-scripts/VERSION in the index): any
#                 path that is not clean is protected — no reconciliation;
#     bootstrap   framework not tracked yet (fresh install): an untracked,
#                 unstaged, unignored regular file whose bytes and executable
#                 bit equal the manifest is the installer's own output and is
#                 NOT protected; everything else that is not clean is;
#     nogit       no repository: judged by bytes alone, like bootstrap;
#     unverified  the caller's git probe failed: every path is protected.
#   Clean = all ancestors absent or real directories, and either tracked with
#   index == HEAD and worktree == index (a regular file), or not tracked and not
#   present at all. Reasons: modified staged deleted untracked ignored not-a-file
#   linked-ancestor non-dir-ancestor divergent mode index-flag unverified.
#   A linked or non-directory ancestor is listed too, under the same reason: it
#   is the user's own change, and a bootstrap commit-all would otherwise sweep
#   the link itself into the first framework commit.
ait_manifest_changes() {
    local project="$1" manifest="$2" cmode="$3"
    ait_headless_manifest_valid "$manifest" || return 0
    _ait_manifest_changes_raw "$project" "$manifest" "$cmode" | awk '!seen[$0]++'
    return 0
}

_ait_manifest_changes_raw() {
    local project="$1" manifest="$2" cmode="$3" hash mode path f reason rc anc
    while IFS=' ' read -r hash mode path; do
        [[ -n "$path" ]] || continue
        f="$project/$path"
        reason=""
        anc="$(ait_headless_ancestor_state "$project" "$path")" || true
        if [[ -n "$anc" ]]; then
            reason="${anc%%$'\t'*}"
            printf '%s\t%s\n' "${anc#*$'\t'}" "$reason"
        fi
        if [[ -z "$reason" ]]; then
            case "$cmode" in
                unverified) reason="unverified" ;;
                nogit)
                    if [[ -L "$f" ]] || { [[ -e "$f" ]] && [[ ! -f "$f" ]]; }; then
                        reason="not-a-file"
                    elif [[ -e "$f" ]]; then
                        reason="$(_ait_headless_classify_untracked_bytes "$f" "$hash" "$mode")"
                    fi
                    ;;
                strict|bootstrap)
                    rc=0
                    _ait_headless_git "$project" ls-files --error-unmatch -- "$path" >/dev/null 2>&1 || rc=$?
                    if (( rc == 0 )); then
                        if _ait_headless_index_flagged "$project" "$path"; then
                            # assume-unchanged / skip-worktree make `git diff`
                            # blind to the worktree (and the commit's change list
                            # with it): the bytes cannot be judged, so protect.
                            reason="index-flag"
                        elif [[ -L "$f" ]] || { [[ -e "$f" ]] && [[ ! -f "$f" ]]; }; then
                            reason="not-a-file"
                        elif [[ ! -e "$f" ]]; then
                            reason="deleted"
                        else
                            rc=0
                            _ait_headless_git "$project" diff --cached --quiet -- "$path" >/dev/null 2>&1 || rc=$?
                            case "$rc" in
                                0) rc=0
                                   _ait_headless_git "$project" diff --quiet -- "$path" >/dev/null 2>&1 || rc=$?
                                   case "$rc" in
                                       0) ;;
                                       1) reason="modified" ;;
                                       *) reason="unverified" ;;
                                   esac ;;
                                1) reason="staged" ;;
                                *) reason="unverified" ;;
                            esac
                        fi
                    elif (( rc == 1 )); then
                        if _ait_headless_git "$project" cat-file -e "HEAD:$path" 2>/dev/null; then
                            # In HEAD but not in the index: a staged deletion (the
                            # source of a staged `git mv`). Recreating it would
                            # undo the user's pending change on disk.
                            reason="staged"
                        elif [[ -L "$f" ]]; then
                            reason="not-a-file"
                        elif [[ ! -e "$f" ]]; then
                            :   # clean: not tracked, not present
                        elif [[ ! -f "$f" ]]; then
                            reason="not-a-file"
                        else
                            rc=0
                            # check-ignore takes plain pathnames, not pathspecs, and
                            # rejects --literal-pathspecs (exit 128).
                            git -C "$project" check-ignore -q -- "$path" >/dev/null 2>&1 || rc=$?
                            case "$rc" in
                                0) reason="ignored" ;;
                                1) if [[ "$cmode" == strict ]]; then
                                       reason="untracked"
                                   else
                                       reason="$(_ait_headless_classify_untracked_bytes "$f" "$hash" "$mode")"
                                   fi ;;
                                *) reason="unverified" ;;
                            esac
                        fi
                    else
                        reason="unverified"
                    fi
                    ;;
                *) reason="unverified" ;;
            esac
        fi
        [[ -z "$reason" ]] || printf '%s\t%s\n' "$path" "$reason"
    done < <(ait_headless_codex_lines "$manifest")
}

# ait_headless_stored_manifest <project_dir> — print the path of the manifest
# install.sh stored at aitasks/metadata/headless_prerenders.txt, read through
# the verified data root (ait_resolve_data_root) with no link beneath it.
#   0  found and trusted (path printed);
#   1  genuinely absent: the data root verified and nothing is at the path —
#      a project from before the manifest existed (legacy behaviour applies);
#   2  REJECTED: the data root could not be verified, or something other than a
#      regular file (or a valid manifest) is there. Callers must then not fall
#      back to legacy writes over the shipped files — whether the release ships
#      them is unknown, not "no".
# AIT_HEADLESS_MANIFEST_ERR names the reason for 2.
# shellcheck disable=SC2034  # AIT_HEADLESS_MANIFEST_ERR is an out-param (setup_codex_agent)
ait_headless_stored_manifest() {
    local rel="metadata/headless_prerenders.txt" m
    AIT_HEADLESS_MANIFEST_ERR=""
    if ! declare -F ait_resolve_data_root >/dev/null; then
        # shellcheck source=data_symlinks.sh
        source "$_AIT_HEADLESS_LIB_DIR/data_symlinks.sh" \
            || { AIT_HEADLESS_MANIFEST_ERR="no-data-lib"; return 2; }
    fi
    if ! ait_resolve_data_root "$1" >/dev/null; then
        AIT_HEADLESS_MANIFEST_ERR="data root: ${AIT_DATA_DIR_ERR:-unknown}"
        return 2
    fi
    if ! ait_headless_ancestor_state "$AIT_DATA_ROOT" "$rel" >/dev/null; then
        AIT_HEADLESS_MANIFEST_ERR="linked or non-directory ancestor"
        return 2
    fi
    m="$AIT_DATA_ROOT/$rel"
    if [[ ! -e "$m" && ! -L "$m" ]]; then
        return 1
    fi
    if [[ -L "$m" || ! -f "$m" ]]; then
        AIT_HEADLESS_MANIFEST_ERR="not a regular file"
        return 2
    fi
    if ! ait_headless_manifest_valid "$m"; then
        AIT_HEADLESS_MANIFEST_ERR="malformed"
        return 2
    fi
    printf '%s\n' "$m"
}

# ait_headless_store_manifest <project_dir> <src> — store the release manifest
# at <data root>/metadata/headless_prerenders.txt. The data root is verified
# first (ait_resolve_data_root) and every component beneath it must be a real
# directory; the file is staged beside the destination and renamed onto it
# without following a link there (mv -T): a link at the destination is
# replaced, its target never written. A directory there refuses. Returns 1,
# writing nothing, on any refusal (warned).
ait_headless_store_manifest() {
    local project="$1" src="$2" rel="metadata/headless_prerenders.txt" dest dir tmp
    if ! declare -F ait_resolve_data_root >/dev/null; then
        # shellcheck source=data_symlinks.sh
        source "$_AIT_HEADLESS_LIB_DIR/data_symlinks.sh" || return 1
    fi
    if ! ait_resolve_data_root "$project" >/dev/null; then
        warn "Headless prerender manifest not stored: the task-data root could not be verified (${AIT_DATA_DIR_ERR:-unknown})."
        return 1
    fi
    if ! ait_headless_ancestor_state "$AIT_DATA_ROOT" "$rel" >/dev/null \
        || ! _ait_headless_mkdirs "$AIT_DATA_ROOT" "$rel"; then
        warn "Headless prerender manifest not stored: a linked or non-directory component under the task-data root."
        return 1
    fi
    dest="$AIT_DATA_ROOT/$rel"
    if [[ -d "$dest" && ! -L "$dest" ]]; then
        warn "Headless prerender manifest not stored: $dest is a directory."
        return 1
    fi
    dir="${dest%/*}"
    tmp="$(mktemp "$dir/.headless_prerenders.txt.XXXXXX")" || return 1
    if ! cp -- "$src" "$tmp" 2>/dev/null || ! chmod 644 "$tmp"; then
        rm -f "$tmp"; return 1
    fi
    if ! _ait_headless_rename_nofollow "$tmp" "$dest"; then
        warn "Headless prerender manifest not stored: could not replace $dest."
        return 1
    fi
    return 0
}

# ait_headless_shipped_dirs <manifest> — the .agents/skills/<dir> names the
# manifest ships, one per line (for refresh_codex_rendered_entries).
ait_headless_shipped_dirs() {
    local hash mode path rest
    while IFS=' ' read -r hash mode path; do
        rest="${path#.agents/skills/}"
        [[ "$rest" == */* ]] || continue
        printf '%s\n' "${rest%%/*}"
    done < <(ait_headless_codex_lines "$1") | LC_ALL=C sort -u
}

# ait_headless_static_shipped_dirs — the .agents/skills/<dir> names of the
# committed set as this framework version defines it, for callers that could
# not read a trusted manifest but must still keep their hands off shipped files.
ait_headless_static_shipped_dirs() {
    local d
    while IFS= read -r d; do
        case "$d" in
            .agents/skills/*) d="${d#.agents/skills/}"; printf '%s\n' "${d%/}" ;;
        esac
    done < <(ait_headless_prerender_dirs)
}

# ait_headless_rejected_scope_filter — read candidate repo-relative paths on
# stdin (a committer's own change list) and print those inside the static Codex
# committed set: a path at or below a static .agents/skills/ prerender dir, an
# extra file, or an ANCESTOR of either (`.agents`, `.agents/skills` — a link
# planted there is a change too). Used when the stored manifest was rejected:
# with no trusted list nothing there may be judged pristine, and filtering the
# committer's own candidates also catches what no separate scan can — a linked
# ancestor, a staged removal absent from both the index and the worktree.
ait_headless_rejected_scope_filter() {
    local scope=() d c a hit
    while IFS= read -r d; do
        case "$d" in .agents/skills/*) scope+=("${d%/}") ;; esac
    done < <(ait_headless_prerender_dirs; ait_headless_extra_files)
    while IFS= read -r c; do
        [[ -n "$c" ]] || continue
        c="${c%/}"
        hit=0
        for a in "${scope[@]}"; do
            case "$c" in
                "$a"|"$a"/*) hit=1; break ;;
            esac
            case "$a" in
                "$c"/*) hit=1; break ;;
            esac
        done
        (( hit )) && printf '%s\n' "$c"
    done
    return 0
}

# ait_headless_protected_paths <protected_lines> — the path column, one per line.
ait_headless_protected_paths() {
    [[ -n "$1" ]] || return 0
    printf '%s\n' "$1" | cut -f1 | sed '/^$/d'
}

# _ait_headless_mkdirs <root> <relpath> — create the missing directory
# components of <relpath>'s parent below <root>, one at a time, never through a
# link: each existing or newly created component must be a real directory.
_ait_headless_mkdirs() {
    local cur="$1" rest comp
    rest="${2%/*}"
    [[ "$rest" != "$2" ]] || return 0
    while [[ -n "$rest" ]]; do
        comp="${rest%%/*}"
        if [[ "$rest" == */* ]]; then rest="${rest#*/}"; else rest=""; fi
        cur="$cur/$comp"
        if [[ ! -e "$cur" && ! -L "$cur" ]]; then
            mkdir -- "$cur" 2>/dev/null || [[ -d "$cur" && ! -L "$cur" ]] || return 1
        fi
        [[ -d "$cur" && ! -L "$cur" ]] || return 1
    done
    return 0
}

# _ait_headless_publish <src> <project> <relpath> <hash> <mode>
#   Stage a copy of <src> beside the destination, give it <mode>, prove its bytes
#   still hash to <hash>, re-check the destination's ancestors, then rename it
#   onto the destination without following a link there (mv -T; the portable
#   fallback detects a directory and fails). Returns 1, publishing nothing, on
#   any failure.
# _ait_headless_rename_nofollow <tmp> <dest> — rename <tmp> onto <dest> without
# following a link at <dest> (the link is replaced). mv -T where supported;
# otherwise a directory at <dest> is detected and refused. Removes <tmp> on
# failure.
_ait_headless_rename_nofollow() {
    local tmp="$1" dest="$2" native=0
    if declare -F ait_atomic_nofollow_native >/dev/null; then
        ait_atomic_nofollow_native && native=1
    elif [[ -z "${AIT_ATOMIC_PORTABLE_MV:-}" ]] && mv --help 2>&1 | grep -q -- '--no-target-directory'; then
        native=1
    fi
    if (( native )); then
        mv -fT -- "$tmp" "$dest" 2>/dev/null || { rm -f "$tmp"; return 1; }
        return 0
    fi
    # Portable mv has no single no-follow replace: removing a link first and then
    # failing the mv would lose it. Refuse a link (or directory) here instead —
    # the destination stays exactly as it was.
    if [[ -L "$dest" || -d "$dest" ]]; then rm -f "$tmp"; return 1; fi
    mv -f -- "$tmp" "$dest" 2>/dev/null || { rm -f "$tmp"; return 1; }
    if [[ -e "$dest/${tmp##*/}" ]]; then rm -f "$dest/${tmp##*/}"; return 1; fi
    return 0
}

_ait_headless_publish() {
    local src="$1" project="$2" rel="$3" hash="$4" mode="$5" dest dir base tmp h
    dest="$project/$rel"
    dir="${dest%/*}"
    base="${dest##*/}"
    tmp="$(mktemp "$dir/.$base.XXXXXX")" || return 1
    if ! cp -- "$src" "$tmp" 2>/dev/null; then rm -f "$tmp"; return 1; fi
    if [[ "$mode" == 100755 ]]; then chmod 755 "$tmp"; else chmod 644 "$tmp"; fi || { rm -f "$tmp"; return 1; }
    h="$(ait_headless_sha256 "$tmp")" || { rm -f "$tmp"; return 1; }
    [[ "$h" == "$hash" ]] || { rm -f "$tmp"; return 1; }
    ait_headless_ancestor_state "$project" "$rel" >/dev/null || { rm -f "$tmp"; return 1; }
    _ait_headless_rename_nofollow "$tmp" "$dest"
}

# _ait_headless_print_list <lines> — `path (reason)` per `path<TAB>reason` line,
# at most 20, plus an overflow count.
_ait_headless_print_list() {
    local n=0 p r
    while IFS=$'\t' read -r p r; do
        [[ -n "$p" ]] || continue
        n=$((n + 1))
        (( n <= 20 )) && printf '    %s (%s)\n' "$p" "$r"
    done <<< "$1"
    (( n <= 20 )) || printf '    ... and %d more\n' "$((n - 20))"
    return 0
}

# sync_codex_headless_prerenders <project_dir> <manifest> [<protected_lines>]
#   Deliver the manifest's .agents/skills/ files into <project_dir> from the
#   Codex staging dir (<data root>/metadata/codex_skills/), whether or not Codex
#   was ever set up. <protected_lines> is ait_manifest_changes' output taken
#   before this run wrote anything: those paths are never written. Each staging
#   source is verified first (regular file, no link beneath the resolved data
#   root, sha256 equal to the manifest); a failing one is reported and its
#   destination left untouched. No-op when the manifest is absent or invalid.
#   Never fails the caller.
sync_codex_headless_prerenders() {
    local project="$1" manifest="$2" protected="${3:-}"
    local hash mode path rest srel src dest reason h data_root
    local installed=0 unchanged=0 preserved=0 failed=0 issues="" protected_paths
    [[ -f "$manifest" ]] || return 0
    if ! ait_headless_manifest_valid "$manifest"; then
        warn "Codex headless prerenders not delivered: the manifest $manifest is malformed."
        return 0
    fi
    if ! declare -F ait_resolve_data_root >/dev/null; then
        # shellcheck source=data_symlinks.sh
        source "$_AIT_HEADLESS_LIB_DIR/data_symlinks.sh" || return 0
    fi
    protected_paths="$(ait_headless_protected_paths "$protected")"
    # Called directly: the result and the error travel in globals.
    if ! ait_resolve_data_root "$project" >/dev/null; then
        warn "Codex headless prerenders not delivered: the task-data root could not be verified (${AIT_DATA_DIR_ERR:-unknown}); staging was not read."
        info "  aitasks/ must be a real directory or the framework's link to .aitask-data/aitasks. 'ait setup' repairs the layout."
        return 0
    fi
    data_root="$AIT_DATA_ROOT"
    while IFS=' ' read -r hash mode path; do
        [[ -n "$path" ]] || continue
        if [[ -n "$protected_paths" ]] && printf '%s\n' "$protected_paths" | grep -qxF -- "$path"; then
            preserved=$((preserved + 1))
            continue
        fi
        rest="${path#.agents/skills/}"
        srel="metadata/codex_skills/$rest"
        src="$data_root/$srel"
        reason=""
        if ! ait_headless_ancestor_state "$data_root" "$srel" >/dev/null; then
            reason="staging-unverified"
        elif [[ -L "$src" ]]; then
            reason="staging-unverified"
        elif [[ ! -e "$src" ]]; then
            reason="staging-missing"
        elif [[ ! -f "$src" ]]; then
            reason="staging-unverified"
        elif ! h="$(ait_headless_sha256 "$src")"; then
            reason="staging-unverified"
        elif [[ "$h" != "$hash" ]]; then
            reason="staging-mismatch"
        fi
        dest="$project/$path"
        if [[ -z "$reason" ]]; then
            reason="$(ait_headless_ancestor_state "$project" "$path")" || true
            reason="${reason%%$'\t'*}"
        fi
        if [[ -z "$reason" ]] && { [[ -L "$dest" ]] || { [[ -e "$dest" ]] && [[ ! -f "$dest" ]]; }; }; then
            reason="not-a-file"
        fi
        if [[ -n "$reason" ]]; then
            issues="${issues}${path}"$'\t'"${reason}"$'\n'
            failed=$((failed + 1))
            continue
        fi
        if [[ -f "$dest" ]] && h="$(ait_headless_sha256 "$dest")" && [[ "$h" == "$hash" ]] \
            && _ait_headless_mode_matches "$dest" "$mode"; then
            unchanged=$((unchanged + 1))
            continue
        fi
        if _ait_headless_mkdirs "$project" "$path" && _ait_headless_publish "$src" "$project" "$path" "$hash" "$mode"; then
            installed=$((installed + 1))
        else
            issues="${issues}${path}"$'\t'"write-failed"$'\n'
            failed=$((failed + 1))
        fi
    done < <(ait_headless_codex_lines "$manifest")

    info "Codex headless prerenders (CODEX_PRERENDERS): installed=$installed unchanged=$unchanged preserved=$preserved failed=$failed"
    if [[ -n "$protected" ]]; then
        warn "Pre-existing changes to Codex headless prerenders — left as is and not committed; review and commit them yourself:"
        _ait_headless_print_list "$protected"
    fi
    if [[ -n "$issues" ]]; then
        warn "Codex headless prerenders not delivered — the destination was left unchanged:"
        _ait_headless_print_list "$issues"
        info "  'staging-*' means aitasks/metadata/codex_skills/ does not hold the release's file; 'ait setup' or 'ait upgrade' restores it."
    fi
    return 0
}
