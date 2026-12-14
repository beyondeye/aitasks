#!/usr/bin/env bash
# headless_release_fixture.sh - build a release-style input and tarball for the
# headless prerender delivery tests (t2365). Sourced; defines functions only.
#
# hr_build_release_checkout <project_dir> <out_dir>
#   A scratch git repository holding this checkout's release inputs (tracked
#   and untracked-but-not-ignored files under the shipped roots), committed.
#   It stands in for the clean CI checkout release.yml runs in, tests/ included:
#   aitask_skill_verify.sh runs its runtime-vs-rendered parity stage only when
#   tests/test_skill_parity_runtime_vs_rendered.sh and its fixtures are present.
#   Runs in a subshell that first clears every inherited git repository selector
#   (tests/lib/git_selectors.sh), so neither the source listing nor the scratch
#   repository's add/commit can touch a caller's index or repository, and the
#   caller's own environment is left as it was (t2511). Fails closed: returns
#   non-zero, with a FATAL line on stderr, when a selector cannot be cleared or
#   any step fails -- before <out_dir> is touched in the first case.
#
# hr_build_tarball <release_checkout> <out.tar.gz> [<version>]
#   The release.yml layout: ait, CHANGELOG.md, .aitask-scripts/, packaging/,
#   seed/ (plus seed/headless_prerenders.txt from aitask_headless_manifest.sh),
#   skills/ (from .claude/skills), codex_skills/ (every .agents/skills/*/ dir
#   plus codex_tool_mapping.md). <version>, when given, replaces VERSION so an
#   upgrade has framework changes to commit.

# shellcheck source=tests/lib/git_selectors.sh
. "$(dirname "${BASH_SOURCE[0]}")/git_selectors.sh"

hr_build_release_checkout() {
    local src="$1" out="$2"
    (
        _hr_fail() { echo "FATAL: hr_build_release_checkout: $1 failed" >&2; exit 1; }
        clear_git_local_env_vars || exit 1
        local list tar_st
        list="$(mktemp)" || _hr_fail "mktemp"
        # Literal trap: the paths are expanded, quoted, at exit, so any TMPDIR
        # spelling (an apostrophe included) is removed.
        trap 'rm -f -- "$list" "$list.raw"' EXIT
        rm -rf "$out" || _hr_fail "removing $out"
        mkdir -p "$out" || _hr_fail "creating $out"
        [[ -d "$out" && -z "$(ls -A "$out")" ]] || _hr_fail "emptying $out"
        # NUL-delimited end to end: a newline listing quotes non-ASCII and
        # special paths (core.quotePath), which the filter would then miss.
        git -C "$src" ls-files -z -co --exclude-standard -- \
            ait CHANGELOG.md .aitask-scripts packaging seed .claude/skills .agents/skills .opencode tests \
            > "$list.raw" || _hr_fail "listing $src"
        # Symlinks and tracked-but-deleted paths are skipped on purpose; the
        # skip is a success, only a failed write is not.
        local f
        while IFS= read -r -d '' f; do
            if [[ -f "$src/$f" && ! -L "$src/$f" ]]; then
                printf '%s\0' "$f" || _hr_fail "writing the file list"
            fi
        done < "$list.raw" > "$list" || _hr_fail "filtering the file list"
        tar -C "$src" -cf - --null -T "$list" | tar -xf - -C "$out"
        tar_st=("${PIPESTATUS[@]}")
        [[ "${tar_st[0]}" -eq 0 && "${tar_st[1]}" -eq 0 ]] \
            || _hr_fail "copying the release inputs (tar ${tar_st[0]}/${tar_st[1]})"
        git -C "$out" init -q -b main || _hr_fail "git init"
        git -C "$out" add -A || _hr_fail "git add"
        git -C "$out" -c user.email=t@t -c user.name=t -c commit.gpgsign=false commit -q -m "release input" \
            || _hr_fail "git commit"
    )
}

hr_build_tarball() {
    local rc="$1" out="$2" version="${3:-}" stage
    stage="$(mktemp -d)"
    cp -a "$rc/ait" "$rc/CHANGELOG.md" "$rc/.aitask-scripts" "$rc/packaging" "$rc/seed" "$stage/"
    "$rc/.aitask-scripts/aitask_headless_manifest.sh" "$rc" > "$stage/seed/headless_prerenders.txt" \
        || { echo "FATAL: manifest generation failed" >&2; rm -rf "$stage"; return 1; }
    mkdir -p "$stage/skills" "$stage/codex_skills"
    cp -a "$rc/.claude/skills/." "$stage/skills/"
    local d
    for d in "$rc"/.agents/skills/*/; do
        cp -a "$d" "$stage/codex_skills/$(basename "$d")"
    done
    cp -a "$rc/.agents/skills/codex_tool_mapping.md" "$stage/codex_skills/"
    if [[ -n "$version" ]]; then
        printf '%s\n' "$version" > "$stage/.aitask-scripts/VERSION"
    fi
    tar -C "$stage" -czf "$out" ait CHANGELOG.md .aitask-scripts packaging seed skills codex_skills
    rm -rf "$stage"
}
