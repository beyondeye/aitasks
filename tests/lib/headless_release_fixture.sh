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
#
# hr_build_tarball <release_checkout> <out.tar.gz> [<version>]
#   The release.yml layout: ait, CHANGELOG.md, .aitask-scripts/, packaging/,
#   seed/ (plus seed/headless_prerenders.txt from aitask_headless_manifest.sh),
#   skills/ (from .claude/skills), codex_skills/ (every .agents/skills/*/ dir
#   plus codex_tool_mapping.md). <version>, when given, replaces VERSION so an
#   upgrade has framework changes to commit.

hr_build_release_checkout() {
    local src="$1" out="$2" list
    rm -rf "$out"; mkdir -p "$out"
    list="$(mktemp)"
    git -C "$src" ls-files -co --exclude-standard -- \
        ait CHANGELOG.md .aitask-scripts packaging seed .claude/skills .agents/skills .opencode tests \
        | while IFS= read -r f; do [[ -f "$src/$f" && ! -L "$src/$f" ]] && printf '%s\n' "$f"; done > "$list"
    tar -C "$src" -cf - -T "$list" | tar -xf - -C "$out"
    rm -f "$list"
    git -C "$out" init -q -b main
    git -C "$out" add -A
    git -C "$out" -c user.email=t@t -c user.name=t -c commit.gpgsign=false commit -q -m "release input"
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
