#!/usr/bin/env bash
# archive_scan.sh - Archive scanning functions for numbered archives
# Source this file from aitask scripts; do not execute directly.
#
# Provides:
#   scan_max_task_id()       - find highest task ID across all locations
#   search_archived_task()   - find a specific task in archives
#   iter_all_archived_files() - iterate all files in all archives
#
# All three follow the one read rule documented in archive_utils.sh (t2506):
# every numbered .tar.zst and its .tar.gz twin, then old.tar.zst and old.tar.gz.

# --- Guard against double-sourcing ---
[[ -n "${_AIT_ARCHIVE_SCAN_LOADED:-}" ]] && return 0
_AIT_ARCHIVE_SCAN_LOADED=1

SCRIPT_DIR="${SCRIPT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
# shellcheck source=terminal_compat.sh
source "${SCRIPT_DIR}/lib/terminal_compat.sh"
# shellcheck source=archive_utils.sh
source "${SCRIPT_DIR}/lib/archive_utils.sh"

# ============================================================================
# scan_max_task_id - Find the highest task number across all locations
# ============================================================================

# Find the highest task number across all task locations.
# Args: $1=task_dir, $2=archived_dir
# Output: integer (max task ID, or 0 if no tasks found)
scan_max_task_id() {
    local task_dir="$1"
    local archived_dir="$2"
    local max_num=0
    local num

    # Active tasks (parents)
    if ls "$task_dir"/t*_*.md &>/dev/null; then
        for f in "$task_dir"/t*_*.md; do
            num=$(basename "$f" | grep -oE '^t[0-9]+' | sed 's/t//')
            [[ -n "$num" && "$num" -gt "$max_num" ]] && max_num="$num"
        done
    fi

    # Active child tasks
    if ls "$task_dir"/t*/t*_*.md &>/dev/null; then
        for f in "$task_dir"/t*/t*_*.md; do
            num=$(basename "$f" | grep -oE '^t[0-9]+' | sed 's/t//')
            [[ -n "$num" && "$num" -gt "$max_num" ]] && max_num="$num"
        done
    fi

    # Archived loose tasks (parents)
    if ls "$archived_dir"/t*_*.md &>/dev/null; then
        for f in "$archived_dir"/t*_*.md; do
            num=$(basename "$f" | grep -oE '^t[0-9]+' | sed 's/t//')
            [[ -n "$num" && "$num" -gt "$max_num" ]] && max_num="$num"
        done
    fi

    # Archived loose tasks (children)
    if ls "$archived_dir"/t*/t*_*.md &>/dev/null; then
        for f in "$archived_dir"/t*/t*_*.md; do
            num=$(basename "$f" | grep -oE '^t[0-9]+' | sed 's/t//')
            [[ -n "$num" && "$num" -gt "$max_num" ]] && max_num="$num"
        done
    fi

    # Every archive, numbered and legacy, both formats (the read rule). A member
    # held by both twins is counted twice, which cannot change a maximum.
    local archive
    while IFS= read -r archive; do
        while IFS= read -r line; do
            num=$(echo "$line" | grep -oE 't[0-9]+' | head -1 | sed 's/t//')
            [[ -n "$num" && "$num" -gt "$max_num" ]] && max_num="$num"
        done < <(_archive_list "$archive" | grep -E 't[0-9]+')
    done < <(_all_archive_paths "$archived_dir")

    echo "$max_num"
}

# ============================================================================
# search_archived_task - O(1) lookup for a specific task in archives
# ============================================================================

# Search for a specific task number in archives by the read rule: its numbered
# bundle (computed via archive_path_for_id), that bundle's .tar.gz twin, then
# old.tar.zst and old.tar.gz. The first match wins.
# Args: $1=task_num (numeric, e.g., "150"), $2=archived_dir
# Output: "ARCHIVED_TASK_ARCHIVE:<archive_path>:<match>" or "NOT_FOUND"
search_archived_task() {
    local id="$1"
    local archived_dir="$2"

    # Parse child task format (e.g., "465_2") vs parent (e.g., "465")
    local bucket_id pattern
    if [[ "$id" =~ ^([0-9]+)_([0-9]+)$ ]]; then
        bucket_id="${BASH_REMATCH[1]}"
        pattern="(^|/)t${BASH_REMATCH[1]}/t${BASH_REMATCH[1]}_${BASH_REMATCH[2]}_.*\.md$"
    else
        bucket_id="$id"
        pattern="(^|/)t${id}_.*\.md$"
    fi

    # A non-numeric bucket id has no numbered bundle (archive_path_for_id
    # returns empty), so only the legacy archives are searched.
    local hit
    hit=$(_search_numbered_then_legacy "$bucket_id" "$archived_dir" "$pattern") || true
    if [[ -n "$hit" ]]; then
        echo "ARCHIVED_TASK_ARCHIVE:${hit}"
        return
    fi

    echo "NOT_FOUND"
}

# ============================================================================
# iter_all_archived_files - Iterate all files in all archives
# ============================================================================

# Iterate all files across every archive, by the read rule: each numbered
# .tar.zst and .tar.gz, then old.tar.zst and old.tar.gz. A .tar.gz member that
# its .tar.zst twin also holds is skipped, so each member is reported once and
# the .tar.zst copy wins.
# Args: $1=archived_dir, $2=callback_cmd
#   callback_cmd is invoked as: $callback_cmd "$archive_path" "$filename_in_tar"
# Returns: 0 on success
iter_all_archived_files() {
    local archived_dir="$1"
    local callback_cmd="$2"

    local archive entry
    while IFS= read -r archive; do
        while IFS= read -r entry; do
            [[ -z "$entry" || "$entry" == "." || "$entry" == "./" ]] && continue
            # Skip directory entries
            [[ "$entry" == */ ]] && continue
            "$callback_cmd" "$archive" "$entry"
        done < <(_archive_members_unique "$archive")
    done < <(_all_archive_paths "$archived_dir")
}
