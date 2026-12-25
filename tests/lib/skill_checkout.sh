#!/usr/bin/env bash
# skill_checkout.sh - scratch checkouts for suites that write fixture skills.
# Sourced, after PROJECT_DIR is set; defines functions and two arrays, and
# installs no trap in the calling shell.
#
# Why. A fixture skill written into the live skill trees is visible to every
# suite, verifier run and agent session that walks them, and a killed run leaves
# it behind. The scripts under test take their root from their own location, so
# running a copy's scripts keeps every write inside the copy.
#
# skill_checkout_full <src> <out>
#   A git repository with everything the skill verifier reads: the release
#   inputs of <src> (hr_build_release_checkout: tracked and untracked-not-ignored
#   files, uncommitted edits included), its .gitignore, its top-level execution
#   profiles and its headless-prerender symlinks. Use it when the real skills are
#   under test.
# skill_checkout_scripts <src> <out>
#   Only .aitask-scripts and the top-level profiles, with empty skill roots. Use
#   it when the suite renders nothing but its own fixtures: it never reads the
#   live skill trees, so a suite changing them cannot break the copy.
#
# Both drop other suites' fixtures from the copy, leave the caller's environment
# alone, and return non-zero with a FATAL line on stderr when a step fails.
#
# A suite proves its isolation WHILE its fixtures exist, not after cleanup, when
# a suite that wrote into the live trees would look the same: fixture_paths on
# the copy names a fixture (the lister works), and fixture_state on the live
# checkout is what it was before the first fixture.

# shellcheck source=tests/lib/headless_release_fixture.sh
. "$PROJECT_DIR/tests/lib/headless_release_fixture.sh"
# shellcheck source=tests/lib/framework_copy.sh
. "$PROJECT_DIR/tests/lib/framework_copy.sh"
# ait_headless_prerender_dirs, ait_headless_ancestor_state
# shellcheck source=.aitask-scripts/lib/headless_prerenders.sh
. "$PROJECT_DIR/.aitask-scripts/lib/headless_prerenders.sh"

# The four stub surfaces' roots: the only places suites write fixture skills.
SKILL_SURFACE_ROOTS=(.claude/skills .agents/skills .opencode/skills .opencode/commands)

# Fixture names that older versions of these suites wrote into the live skill
# trees. A killed run left them there, git does not ignore the authoring files,
# and nothing removes them any more, so a copy would hold them as if they were
# this repository's skills. Exact prefixes only: any other `_t<digits>` name is a
# skill to verify. Literals only: a caller's variable could be empty here, and an
# empty prefix matches every skill.
FOREIGN_FIXTURE_PREFIXES=(
    _t777_2_test_           # test_skill_render.sh
    _t777_4_test_           # test_skill_verify.sh
    _t777_22_test_          # test_skill_render_uniform.sh, test_skill_template.sh
    _t1317_ctrl             # test_skill_dispatch_contract.sh
)

# drop_foreign_fixtures <root>: remove those fixtures, and the scratch profiles
# of the same names, from a scratch copy. The whole list is checked before the
# first deletion.
drop_foreign_fixtures() {
    local root="$1" surface prefix
    [[ -n "$root" ]] || { echo "FATAL: drop_foreign_fixtures: no root given" >&2; return 1; }
    for prefix in "${FOREIGN_FIXTURE_PREFIXES[@]}"; do
        if [[ ! "$prefix" =~ ^_t[0-9]+_ ]]; then
            echo "FATAL: drop_foreign_fixtures: unsafe fixture prefix '$prefix'" >&2
            return 1
        fi
    done
    for surface in "${SKILL_SURFACE_ROOTS[@]}" aitasks/metadata/profiles; do
        for prefix in "${FOREIGN_FIXTURE_PREFIXES[@]}"; do
            rm -rf -- "${root:?}/$surface/$prefix"* || return 1
        done
    done
}

# project_path <path>: <path>, made absolute against the project root when it is
# relative. Links are kept: a venv's python is a symlink, and following it would
# leave the venv.
project_path() {
    case "$1" in
        /*) printf '%s\n' "$1" ;;
        *)  printf '%s\n' "$PROJECT_DIR/$1" ;;
    esac
}

# clear_skill_env_overrides: unset, in the calling shell, the overrides that send
# aitask_scan_profiles.sh and aitask_skill_resolve_profile.sh to files outside
# the root they run in.
clear_skill_env_overrides() {
    unset PROFILES_DIR LOCAL_PROFILES_DIR USERCONFIG PROJECT_CONFIG
}

# fixture_paths <root> <prefix>: the entries named <prefix>* under <root>'s four
# surfaces, relative to <root>.
fixture_paths() {
    local surface p
    for surface in "${SKILL_SURFACE_ROOTS[@]}"; do
        for p in "$1/$surface/$2"*; do
            if [[ -e "$p" || -L "$p" ]]; then printf '%s\n' "${p#"$1"/}"; fi
        done
    done
}

# fixture_state <root> <prefix>: everything at and below those entries, with each
# file's checksum and each link's target. A name listing misses a file that was
# overwritten, or removed and written again.
# path_state <root> <path>: the same for the one entry <root>/<path>, or "absent".
#
# Both end with the line "complete", and only when everything was read. On a
# failure they say what could not be read, return non-zero and leave that line
# out. So take the first state with `|| exit`: a later one that failed can then
# never equal it. Names and targets are quoted (%q), one entry per line.
fixture_state() (
    root="$1" prefix="$2"
    export LC_ALL=C
    shopt -s nullglob dotglob
    for surface in "${SKILL_SURFACE_ROOTS[@]}"; do
        _state_dirs_readable "$root" "$surface" || exit 1
        for p in "$root/$surface/$prefix"*; do
            _state_entry "$root" "${p#"$root"/}" || exit 1
        done
    done
    echo complete
)

path_state() (
    export LC_ALL=C
    shopt -s nullglob dotglob
    _state_dirs_readable "$1" "$(dirname "$2")" || exit 1
    if [[ -e "$1/$2" || -L "$1/$2" ]]; then
        _state_entry "$1" "$2" || exit 1
    else
        echo absent
    fi
    echo complete
)

_state_failed() {
    printf 'FATAL: cannot read the state of %q\n' "$1" >&2
    return 1
}

# _state_dirs_readable <root> <dir>: <root> and each existing directory down to
# <root>/<dir> can be listed. A test or a glob below one that cannot finds
# nothing, which would read as "no entry there".
_state_dirs_readable() {
    local dir="$1" rest="$2/"
    [[ -d "$dir" ]] || { _state_failed "$dir"; return 1; }
    while [[ -e "$dir" || -L "$dir" ]]; do
        [[ -d "$dir" && -r "$dir" && -x "$dir" ]] || { _state_failed "$dir"; return 1; }
        [[ -n "$rest" ]] || return 0
        dir="$dir/${rest%%/*}"
        rest="${rest#*/}"
    done
}

# _state_entry <root> <path>: the lines of <root>/<path>. Needs nullglob and dotglob.
_state_entry() {
    local p="$1/$2" value child
    if [[ -L "$p" ]]; then
        # The x keeps the newlines a target may end with.
        value="$(readlink "$p" && echo x)" || { _state_failed "$p"; return 1; }
        printf 'link %q -> %q\n' "$2" "${value%$'\nx'}"
    elif [[ -d "$p" ]]; then
        [[ -r "$p" && -x "$p" ]] || { _state_failed "$p"; return 1; }
        printf 'dir %q\n' "$2"
        for child in "$p"/*; do
            _state_entry "$1" "${child#"$1"/}" || return 1
        done
    elif [[ -f "$p" ]]; then
        value="$(cksum < "$p")" || { _state_failed "$p"; return 1; }
        printf 'file %q %s\n' "$2" "$value"
    elif [[ -e "$p" ]]; then
        printf 'other %q\n' "$2"
    else
        _state_failed "$p"
    fi
}

# carry_symlinks <src> <dst>: hr_build_release_checkout skips symlinks, but the
# verifier's orphan guard counts them (dangling ones too) in the committed
# headless prerender dirs. Recreate those as they are, so the verifier judges
# them. Refuse any other symlink under the skill trees: recreated, it could route
# a suite's fixture writes and cleanup outside the copy; dropped, it could
# hide a wrapper from the parity check. Each link is also added to <dst>'s index:
# the guard lists tracked and not-ignored files, so a tracked link that matches an
# ignore rule would be invisible to it as an untracked one.
# Runs in a subshell: its git selectors and its EXIT trap are its own.
carry_symlinks() (
    src="$1" dst="$2"
    clear_git_local_env_vars || exit 1
    dirs="$(ait_headless_prerender_dirs)"
    [[ -n "$dirs" ]] || { echo "FATAL: no headless prerender dir list" >&2; exit 1; }
    list="$(mktemp)" || exit 1
    trap 'rm -f -- "$list"' EXIT
    git -C "$src" ls-files -z -co --exclude-standard -- .claude/skills .agents/skills .opencode \
        > "$list" || { echo "FATAL: cannot list the skill trees of $src" >&2; exit 1; }
    while IFS= read -r -d '' f; do
        [[ -L "$src/$f" ]] || continue
        inside=""
        while IFS= read -r d; do
            [[ "$f" != "${d%/}/"* ]] || inside=1
        done <<< "$dirs"
        if [[ -z "$inside" ]]; then
            echo "FATAL: unsupported symlink: $f" >&2
            exit 1
        fi
        if ! state="$(ait_headless_ancestor_state "$dst" "$f")" || [[ -e "$dst/$f" || -L "$dst/$f" ]]; then
            echo "FATAL: cannot recreate symlink: $f (${state:-path is taken})" >&2
            exit 1
        fi
        if ! mkdir -p "$dst/$(dirname "$f")" || ! cp -P "$src/$f" "$dst/$f" \
            || ! git --literal-pathspecs -C "$dst" add -f -- "$f"; then
            echo "FATAL: cannot recreate symlink: $f" >&2
            exit 1
        fi
    done < "$list"
)

# _skill_checkout_profiles <src> <out>: the live top-level profiles. profiles/local/
# is one machine's configuration and stays out.
_skill_checkout_profiles() {
    if ! mkdir -p "$2/aitasks/metadata/profiles" \
        || ! cp "$1"/aitasks/metadata/profiles/*.yaml "$2/aitasks/metadata/profiles/"; then
        echo "FATAL: cannot copy the execution profiles of $1" >&2
        return 1
    fi
}

skill_checkout_full() (
    # The user's global/system excludes must not decide what is ignored.
    export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
    hr_build_release_checkout "$1" "$2" || exit 1
    cp "$1/.gitignore" "$2/.gitignore" || { echo "FATAL: cannot copy $1/.gitignore" >&2; exit 1; }
    _skill_checkout_profiles "$1" "$2" || exit 1
    carry_symlinks "$1" "$2" || { echo "FATAL: copying symlinks" >&2; exit 1; }
    drop_foreign_fixtures "$2" || { echo "FATAL: dropping other suites' fixtures" >&2; exit 1; }
)

skill_checkout_scripts() (
    copy_framework_tree "$1/.aitask-scripts" "$2/.aitask-scripts" \
        || { echo "FATAL: cannot copy the framework scripts of $1" >&2; exit 1; }
    _skill_checkout_profiles "$1" "$2" || exit 1
    for surface in "${SKILL_SURFACE_ROOTS[@]}"; do
        mkdir -p "$2/$surface" || { echo "FATAL: cannot create $2/$surface" >&2; exit 1; }
    done
    drop_foreign_fixtures "$2" || { echo "FATAL: dropping other suites' fixtures" >&2; exit 1; }
)
