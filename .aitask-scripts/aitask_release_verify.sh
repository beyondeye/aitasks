#!/usr/bin/env bash
# aitask_release_verify.sh - verify a clean release input and, on success,
# write the headless prerender manifest (t2365).
#
# Usage: aitask_release_verify.sh [<checkout>] [--manifest <out>]
#
# The release workflow and the local release fixture both run this, so the two
# cannot diverge. <checkout> (default .) must be a clean git checkout of the
# commit being released:
#   - it must be a git work tree: the wrapper-parity stage of the verifier reads
#     git metadata (a `git archive` export is refused);
#   - aitasks/ must NOT exist. A clean checkout has none (in this repository it
#     is the data-branch symlink, which is not committed); the script then
#     provisions aitasks/metadata/profiles/ from the shipped seed/profiles/, the
#     profiles a consumer receives. An existing aitasks/ means this is a working
#     repository, and the script refuses rather than write into its task data.
# It then runs the existing freshness check, aitask_skill_verify.sh, unchanged
# (AIT_PYTHON selects the interpreter, as everywhere). On a clean checkout a
# closure file that was rendered but never committed reads "(missing)" there,
# and a stale one reads "(stale)" — either blocks the release.
#
# With --manifest <out>, a passing verify is followed by
# aitask_headless_manifest.sh, written to <out> only when it succeeds.
#
# Exit status: the verifier's, or 1 for a refused input or a failed manifest.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/terminal_compat.sh
source "$SCRIPT_DIR/lib/terminal_compat.sh"

checkout="."
manifest_out=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --manifest)
            [[ $# -ge 2 ]] || die "aitask_release_verify: --manifest needs a path"
            manifest_out="$2"; shift 2 ;;
        -h|--help)
            sed -n '2,25p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
            exit 0 ;;
        -*) die "aitask_release_verify: unknown option: $1" ;;
        *) checkout="$1"; shift ;;
    esac
done

[[ -d "$checkout" ]] || die "aitask_release_verify: not a directory: $checkout"
checkout="$(cd "$checkout" && pwd -P)"
if [[ -n "$manifest_out" && "$manifest_out" != /* ]]; then
    manifest_out="$PWD/$manifest_out"
fi

git -C "$checkout" rev-parse --is-inside-work-tree >/dev/null 2>&1 \
    || die "aitask_release_verify: $checkout is not a git work tree (the verifier's wrapper-parity check needs git metadata; use a git clone, not an export)"
top="$(git -C "$checkout" rev-parse --show-toplevel)"
[[ "$(cd "$top" && pwd -P)" == "$checkout" ]] \
    || die "aitask_release_verify: $checkout is not the top of its git work tree"

if [[ -e "$checkout/aitasks" || -L "$checkout/aitasks" ]]; then
    die "aitask_release_verify: $checkout/aitasks exists — this is a working repository, not a clean release checkout; refusing to provision into it"
fi
[[ -d "$checkout/seed/profiles" ]] \
    || die "aitask_release_verify: $checkout/seed/profiles is missing"

mkdir -p "$checkout/aitasks/metadata/profiles"
cp "$checkout"/seed/profiles/*.yaml "$checkout/aitasks/metadata/profiles/"
info "Provisioned aitasks/metadata/profiles/ from seed/profiles/ (the shipped profiles)."

cd "$checkout"
verify_rc=0
./.aitask-scripts/aitask_skill_verify.sh || verify_rc=$?
if (( verify_rc != 0 )); then
    warn "aitask_release_verify: the freshness check failed (exit $verify_rc) — no manifest written."
    exit "$verify_rc"
fi

if [[ -n "$manifest_out" ]]; then
    tmp="$(mktemp "${manifest_out}.XXXXXX")" || die "aitask_release_verify: cannot stage $manifest_out"
    if ! ./.aitask-scripts/aitask_headless_manifest.sh "$checkout" > "$tmp"; then
        rm -f "$tmp"
        die "aitask_release_verify: the headless manifest could not be generated"
    fi
    mv -f "$tmp" "$manifest_out"
    info "Wrote the headless prerender manifest ($(wc -l < "$manifest_out" | tr -d ' ') files) to $manifest_out"
fi
exit 0
