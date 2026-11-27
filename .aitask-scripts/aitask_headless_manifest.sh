#!/usr/bin/env bash
# aitask_headless_manifest.sh - print the release's exact headless prerender
# file list (t2365).
#
# Usage: aitask_headless_manifest.sh [<checkout>]
#
# Prints one `<sha256> <git-mode> <path>` line per tracked file under the
# committed headless prerender dirs (lib/headless_prerenders.sh) plus the extra
# files those entry points load (the Codex tool mapping), sorted by path. The
# release writes it to seed/headless_prerenders.txt right after
# aitask_release_verify.sh proved the same checkout fresh; consumers deliver
# exactly these paths.
#
# Fails, printing nothing, when the list could not describe the release:
#   - <checkout> is not a git work tree;
#   - a prerender dir has no tracked file, or an extra file is not tracked;
#   - any listed path differs from HEAD, or an untracked file sits in a
#     prerender dir (`git status --porcelain` is not empty for them);
#   - an entry is not a regular file (mode other than 100644 / 100755);
#   - a hash cannot be computed.
#
# Internal release helper, not exposed through the `ait` dispatcher.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/terminal_compat.sh
source "$SCRIPT_DIR/lib/terminal_compat.sh"
# shellcheck source=lib/headless_prerenders.sh
source "$SCRIPT_DIR/lib/headless_prerenders.sh"

checkout="${1:-.}"
[[ -d "$checkout" ]] || die "aitask_headless_manifest: not a directory: $checkout"
cd "$checkout"
git rev-parse --is-inside-work-tree >/dev/null 2>&1 \
    || die "aitask_headless_manifest: not a git work tree: $checkout"

dirs=()
while IFS= read -r d; do dirs+=("$d"); done < <(ait_headless_prerender_dirs)
extras=()
while IFS= read -r e; do extras+=("$e"); done < <(ait_headless_extra_files)

for d in "${dirs[@]}"; do
    [[ -n "$(git --literal-pathspecs ls-files -- "$d")" ]] \
        || die "aitask_headless_manifest: no tracked file under $d"
done
for e in "${extras[@]}"; do
    git --literal-pathspecs ls-files --error-unmatch -- "$e" >/dev/null 2>&1 \
        || die "aitask_headless_manifest: extra file is not tracked: $e"
done

dirty="$(git --literal-pathspecs status --porcelain --untracked-files=all -- "${dirs[@]}" "${extras[@]}")" \
    || die "aitask_headless_manifest: git status failed"
if [[ -n "$dirty" ]]; then
    printf '%s\n' "$dirty" >&2
    die "aitask_headless_manifest: listed paths differ from HEAD — the hashes would not describe the release"
fi

out=""
while IFS= read -r -d '' rec; do
    meta="${rec%%$'\t'*}"
    path="${rec#*$'\t'}"
    mode="${meta%% *}"
    case "$mode" in
        100644|100755) ;;
        *) die "aitask_headless_manifest: not a regular file (mode $mode): $path" ;;
    esac
    case "$path" in
        *' '*|*$'\n'*) die "aitask_headless_manifest: unsupported character in path: $path" ;;
    esac
    hash="$(ait_headless_sha256 "$path")" || die "aitask_headless_manifest: cannot hash $path"
    out+="$hash $mode $path"$'\n'
done < <(git --literal-pathspecs ls-files -s -z -- "${dirs[@]}" "${extras[@]}")

[[ -n "$out" ]] || die "aitask_headless_manifest: empty list"
printf '%s' "$out" | LC_ALL=C sort -k3,3 -u
