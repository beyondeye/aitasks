#!/usr/bin/env bash
# archive_state.sh - whole-archive state probes for the archive writer tests.
#
#   archive_state_map <archived_dir>
#       One sorted line per record copy the location holds:
#         <archive path relative to archived_dir>:<member>=<sha256>
#         loose:<path relative to archived_dir>=<sha256>
#       over every numbered pair (_b*/old*.tar.zst|.tar.gz), the legacy pair
#       (old.tar.zst|old.tar.gz) and the loose *.md files. An archive that cannot
#       be read prints "<archive>:UNREADABLE=<sha256 of its bytes>".
#
#   archive_lookup_winner <archived_dir> <prefix> <id>
#       The record a reader returns for <prefix><id> (a parent id such as 50, or
#       a child id such as 50_1): the loose file first, then the read rule
#       (_lookup_numbered_then_legacy). Prints "<where>|<member>|<content>",
#       or "none||".
#
# Both run archive_utils.sh in a child bash, so they never touch the test's
# own shell state. ARCHIVE_STATE_SCRIPTS_DIR names the .aitask-scripts tree
# whose archive_utils.sh to use (default: this checkout's).

_ARCHIVE_STATE_DEFAULT_SCRIPTS="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.aitask-scripts" && pwd)"

archive_state_map() {
    local dir="$1" a rel tmp m
    (
        cd "$dir" || exit 1
        for a in _b*/old*.tar.zst _b*/old*.tar.gz old.tar.zst old.tar.gz; do
            [[ -f "$a" ]] || continue
            tmp=$(mktemp -d)
            if { [[ "$a" == *.tar.zst ]] && zstd -dc -- "$a" 2>/dev/null | tar -xf - -C "$tmp" 2>/dev/null; } \
                || { [[ "$a" == *.tar.gz ]] && tar -xzf "$a" -C "$tmp" 2>/dev/null; }; then
                (cd "$tmp" && find . -type f | sed 's|^\./||') | while IFS= read -r m; do
                    printf '%s:%s=%s\n' "$a" "$m" "$(sha256sum "$tmp/$m" | cut -d' ' -f1)"
                done
            else
                printf '%s:UNREADABLE=%s\n' "$a" "$(sha256sum "$a" | cut -d' ' -f1)"
            fi
            rm -rf "$tmp"
        done
        find . -name '*.md' -type f -not -path './_b*' | sed 's|^\./||' | while IFS= read -r rel; do
            printf 'loose:%s=%s\n' "$rel" "$(sha256sum "$rel" | cut -d' ' -f1)"
        done
    ) | LC_ALL=C sort
}

archive_lookup_winner() {
    local dir="$1" prefix="$2" id="$3"
    "${BASH:-bash}" -c '
        dir="$1"; prefix="$2"; id="$3"; scripts="$4"
        export SCRIPT_DIR="$scripts"
        source "$scripts/lib/terminal_compat.sh"
        source "$scripts/lib/archive_utils.sh"
        if [[ "$id" == *_* ]]; then
            parent="${id%_*}"; child="${id#*_}"
            for f in "$dir/$prefix$parent/$prefix${parent}_${child}_"*.md; do
                [[ -f "$f" ]] && { printf "loose|%s|%s\n" "${f#"$dir/"}" "$(cat "$f")"; exit 0; }
            done
            re="(^|/)$prefix$parent/$prefix${parent}_${child}_[^/]*\.md\$"
            num="$parent"
        else
            for f in "$dir/$prefix${id}_"*.md; do
                [[ -f "$f" ]] || continue
                rest="${f#"$dir/$prefix${id}_"}"
                [[ "$rest" =~ ^[0-9]+_ ]] && continue
                printf "loose|%s|%s\n" "${f#"$dir/"}" "$(cat "$f")"; exit 0
            done
            re="^(\./)*$prefix${id}_([^0-9/][^/]*|[0-9]+([^0-9_/][^/]*)?)\.md\$"
            num="$id"
        fi
        if _lookup_numbered_then_legacy "$num" "$dir" "$re"; then
            if [[ "$_AIT_LOOKUP_ARCHIVE" == *.tar.zst ]]; then
                content=$(zstd -dc -- "$_AIT_LOOKUP_ARCHIVE" | tar -xOf - "$_AIT_LOOKUP_MEMBER")
            else
                content=$(tar -xzOf "$_AIT_LOOKUP_ARCHIVE" "$_AIT_LOOKUP_MEMBER")
            fi
            printf "%s|%s|%s\n" "${_AIT_LOOKUP_ARCHIVE#"$dir/"}" "${_AIT_LOOKUP_MEMBER#./}" "$content"
        else
            echo "none||"
        fi' _ "$dir" "$prefix" "$id" "${ARCHIVE_STATE_SCRIPTS_DIR:-$_ARCHIVE_STATE_DEFAULT_SCRIPTS}"
}
