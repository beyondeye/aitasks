#!/usr/bin/env bash
# aitask_migrate_archives.sh - Convert old tar.gz archives to tar.zst
# and rebucket legacy root archives into numbered tar.zst bundles.

if [[ "${BASH_SOURCE[0]}" != "$0" ]]; then
    return 0
fi

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/lib/terminal_compat.sh"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/lib/archive_utils.sh"
# Added by t1725_2 for assert_task_data_writable: this script rewrites archive
# bundles under aitasks/archived/, so it needs the pre-write wedge guard.
# shellcheck source=lib/task_utils.sh
source "$SCRIPT_DIR/lib/task_utils.sh"

TASK_ARCHIVED_DIR="${TASK_DIR:-aitasks}/archived"
PLAN_ARCHIVED_DIR="${PLAN_DIR:-aiplans}/archived"

DRY_RUN=false
DELETE_OLD=false
VERBOSE=false

FOUND=0
CONVERTED=0
SKIPPED=0
FAILED=0

usage() {
    cat <<'EOF'
Usage: aitask_migrate_archives.sh [OPTIONS]

Convert numbered old*.tar.gz archives to old*.tar.zst, and rebucket legacy
old.tar.gz archives into numbered tar.zst bundles.

Options:
  --dry-run       Show what would be converted without changing files
  --delete-old    Delete old .tar.gz sources after successful migration
  --verbose       Show detailed progress output
  -h, --help      Show this help message
EOF
}

verbose() {
    if $VERBOSE; then
        info "$1"
    fi
}

parse_args() {
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --dry-run)
                DRY_RUN=true
                shift
                ;;
            --delete-old)
                DELETE_OLD=true
                shift
                ;;
            --verbose)
                VERBOSE=true
                shift
                ;;
            -h|--help)
                usage
                exit 0
                ;;
            *)
                die "Unknown argument: $1"
                ;;
        esac
    done
}

normalize_entry_path() {
    local entry="$1"
    entry="${entry#./}"
    echo "$entry"
}

path_parent_id() {
    local path
    path=$(normalize_entry_path "$1")
    local prefix="$2"
    if [[ "$path" =~ ^${prefix}([0-9]+) ]]; then
        echo "${BASH_REMATCH[1]}"
        return 0
    fi
    return 1
}

append_sorted_matches() {
    local search_root="$1"
    local pattern="$2"
    local -n target_ref="$3"
    local path
    while IFS= read -r path; do
        [[ -n "$path" ]] || continue
        target_ref+=("$path")
    done < <(find "$search_root" -type f -path "$pattern" 2>/dev/null | sort)
}

delete_source_if_requested() {
    local source="$1"
    if $DELETE_OLD && ! $DRY_RUN && [[ -f "$source" ]]; then
        if _archive_guarded_remove "$source"; then
            verbose "Deleted source archive: $source"
        else
            warn "Could not delete source archive: $source"
            FAILED=$((FAILED + 1))
        fi
    fi
}

# A numbered .tar.gz is merged into its .tar.zst twin, never skipped-and-deleted:
# the stack is <zst> <gz>, so the .tar.zst copy of a shared member wins and a
# member held only in the .tar.gz is carried over. Without a .tar.zst the stack
# is <empty> <gz>, a plain conversion. A .tar.gz holding a renamed copy of a
# record the .tar.zst holds (AMBIG) is kept even with --delete-old.
convert_numbered_archive() {
    local source="$1"
    local target="${source%.tar.gz}.tar.zst"
    local tmp_root="" had_target=false rc=0

    FOUND=$((FOUND + 1))
    [[ -e "$target" || -L "$target" ]] && had_target=true

    if $DRY_RUN; then
        # The same stack the write builds, from listings: a record held under
        # two names in one archive refuses here exactly as it would there.
        local gz_keys zst_keys=""
        if ! gz_keys=$(_archive_list_checked "$source" | _archive_norm_listing); then
            warn "Failed to read numbered archive: $source"
            FAILED=$((FAILED + 1))
            return 0
        fi
        if $had_target && ! zst_keys=$(_archive_list_checked "$target" | _archive_norm_listing); then
            warn "Failed to read existing target bundle: $target"
            FAILED=$((FAILED + 1))
            return 0
        fi
        if ! _archive_refuse_sameid "$(_archive_stack_listing "$zst_keys" "$gz_keys" | _archive_sameid_listing)" \
                "would not be converted, the source would be kept: $source"; then
            FAILED=$((FAILED + 1))
            return 0
        fi
        if $had_target; then
            info "Would merge numbered archive into existing target: $source -> $target"
        else
            info "Would convert numbered archive: $source -> $target"
        fi
        return 0
    fi

    _archive_workdir_new ait_migrate_numbered || { warn "cannot create a temp dir"; FAILED=$((FAILED + 1)); return 0; }
    tmp_root="$_AIT_WORKDIR"
    mkdir -p "$tmp_root/gz" "$tmp_root/zst" "$tmp_root/stage"

    if ! _archive_extract_checked "$source" "$tmp_root/gz"; then
        warn "Failed to extract numbered archive: $source"
        FAILED=$((FAILED + 1))
        rm -rf -- "${tmp_root:?}"
        return 0
    fi
    if $had_target && { [[ ! -f "$target" || -L "$target" ]] || ! _archive_extract_checked "$target" "$tmp_root/zst"; }; then
        warn "Failed to read existing target bundle: $target"
        FAILED=$((FAILED + 1))
        rm -rf -- "${tmp_root:?}"
        return 0
    fi

    _archive_writer_hook after_read

    if ! _archive_stack_dirs "$tmp_root/stage" "$tmp_root/zst" "$tmp_root/gz"; then
        warn "Failed to merge numbered archive: $source"
        FAILED=$((FAILED + 1))
        rm -rf -- "${tmp_root:?}"
        return 0
    fi
    if ! _archive_stack_refuse_sameid "not converted, the source is kept: $source"; then
        FAILED=$((FAILED + 1))
        rm -rf -- "${tmp_root:?}"
        return 0
    fi
    local gz_ambig=false
    if _archive_stack_layer_ambig 1; then
        gz_ambig=true
        _archive_warn_ambig 1 "the source is kept: $source"
    fi

    _archive_publish_dir "$tmp_root/stage" "$target" || rc=$?
    rm -rf -- "${tmp_root:?}"
    if (( rc == 1 )); then
        warn "Failed to write numbered archive: $target (unchanged)"
        FAILED=$((FAILED + 1))
        return 0
    elif (( rc != 0 )); then
        warn "Numbered archive $target may have been replaced, unverified — source kept: $source"
        FAILED=$((FAILED + 1))
        return 0
    fi

    _archive_writer_hook after_publish

    CONVERTED=$((CONVERTED + 1))
    if $had_target; then
        info "Merged numbered archive into existing target: $source -> $target"
    else
        info "Converted numbered archive: $source -> $target"
    fi
    if $gz_ambig; then
        $DELETE_OLD && warn "Keeping source archive (it holds ambiguous records): $source"
        return 0
    fi
    delete_source_if_requested "$source"
}

# The rebucket plan for a legacy old.tar.gz, from listings only (no extraction):
# what a dry run reports. A record moves only when no
# higher archive (old.tar.zst, the numbered .tar.zst, its .tar.gz twin) holds it
# by name or id. Sets:
#   _REB_TARGETS  the numbered bundles that would receive records (sorted)
#   _REB_KEEPS    members that keep the source (unplaceable, ambiguous), one per line
#   _REB_HAS_MD   true when the archive has any record (.md) member at all
#   _REB_SAMEID   "<id>\t<names>" for each record a rebuilt bundle would hold
#                 under two names (the write refuses those)
# Returns 1 on a read failure or an .md member whose id does not parse.
_rebucket_plan() {
    local source="$1" archived_dir="$2" prefix="$3"
    local legacy_zst="$archived_dir/old.tar.zst"
    local gz_list zst_list="" classified cls member id hpath key parent_id target
    local -A seen=()
    _REB_TARGETS=""
    _REB_KEEPS=""
    _REB_SAMEID=""
    _REB_HAS_MD=false
    gz_list=$(_archive_list_checked "$source") || { warn "Failed to read legacy archive: $source"; return 1; }
    if [[ -e "$legacy_zst" ]]; then
        zst_list=$(_archive_list_checked "$legacy_zst") || { warn "Failed to read legacy archive: $legacy_zst"; return 1; }
    fi
    gz_list=$(printf '%s\n' "$gz_list" | _archive_norm_listing)
    zst_list=$(printf '%s\n' "$zst_list" | _archive_norm_listing)
    grep -q '\.md$' <<< "$gz_list" && _REB_HAS_MD=true
    classified=$(_archive_classify_lower "$zst_list" "$gz_list") || return 1
    local -A bundle_members=()
    while IFS=$'\t' read -r cls member id hpath; do
        [[ -n "$cls" ]] || continue
        key="$member"
        case "$cls" in
            DUP) continue ;;
            AMBIG)
                _REB_KEEPS+="$key (ambiguous: $id is also $hpath)"$'\n'
                continue ;;
        esac
        if [[ "$key" != *.md ]]; then
            _REB_KEEPS+="$key"$'\n'
            continue
        fi
        if ! parent_id=$(path_parent_id "$key" "$prefix"); then
            warn "Could not determine parent id for legacy entry: $source:$key"
            return 1
        fi
        target=$(archive_path_for_id "$parent_id" "$archived_dir")
        bundle_members[$target]+="$key"$'\n'
    done <<< "$classified"
    # Filter each target's members against the numbered pair it would join,
    # and build the stack the write would publish, from listings.
    local num_list num_zst num_gz t
    for t in "${!bundle_members[@]}"; do
        num_zst=""; num_gz=""
        if [[ -e "$t" ]]; then
            num_zst=$(_archive_list_checked "$t") || { warn "Failed to read existing target bundle: $t"; return 1; }
        fi
        if [[ -e "${t%.tar.zst}.tar.gz" ]]; then
            num_gz=$(_archive_list_checked "${t%.tar.zst}.tar.gz") || { warn "Failed to read existing target bundle: ${t%.tar.zst}.tar.gz"; return 1; }
        fi
        num_zst=$(printf '%s\n' "$num_zst" | _archive_norm_listing)
        num_gz=$(printf '%s\n' "$num_gz" | _archive_norm_listing)
        num_list=$(printf '%s\n%s\n' "$num_zst" "$num_gz" | sed '/^$/d' | LC_ALL=C sort -u)
        while IFS=$'\t' read -r cls member id hpath; do
            case "$cls" in
                MERGE) seen[$t]=1 ;;
                AMBIG) _REB_KEEPS+="$member (ambiguous: $id is also $hpath)"$'\n' ;;
            esac
        done < <(_archive_classify_lower "$num_list" "${bundle_members[$t]}")
        _REB_SAMEID+=$(_archive_stack_listing "$num_zst" "$num_gz" \
            "$(printf '%s\n' "${bundle_members[$t]}" | _archive_norm_listing)" | _archive_sameid_listing)
        [[ -z "$_REB_SAMEID" ]] || _REB_SAMEID+=$'\n'
    done
    if (( ${#seen[@]} )); then
        _REB_TARGETS=$(printf '%s\n' "${!seen[@]}" | LC_ALL=C sort)
    fi
    return 0
}

# Move the records of a legacy old.tar.gz into numbered bundles, by the read rule:
# old.tar.gz is outranked by old.tar.zst and by every numbered bundle, and moving
# a record promotes it above old.tar.zst, so a record some higher copy already
# covers (by name or id) never moves. Every member is accounted for: a member
# with no destination (a non-record file) or an ambiguous one keeps the source,
# even with --delete-old. Every archive is read before anything is published.
rebucket_legacy_archive() {
    local source="$1"
    local archived_dir="$2"
    local prefix="$3"
    local legacy_zst="$archived_dir/old.tar.zst"
    local tmp_root="" keep_source=false

    FOUND=$((FOUND + 1))

    if $DRY_RUN; then
        if ! _rebucket_plan "$source" "$archived_dir" "$prefix"; then
            FAILED=$((FAILED + 1))
            return 0
        fi
        if ! $_REB_HAS_MD; then
            warn "Legacy archive has no markdown files to migrate: $source"
            FAILED=$((FAILED + 1))
            return 0
        fi
        if ! _archive_refuse_sameid "$_REB_SAMEID" "would not be rebucketed, the source would be kept: $source"; then
            FAILED=$((FAILED + 1))
            return 0
        fi
        info "Would rebucket legacy archive: $source"
        local line
        while IFS= read -r line; do
            [[ -n "$line" ]] && info "  -> $line"
        done <<< "$_REB_TARGETS"
        while IFS= read -r line; do
            [[ -n "$line" ]] && info "  keeps source: $line"
        done <<< "$_REB_KEEPS"
        return 0
    fi

    _archive_workdir_new ait_migrate_legacy || { warn "cannot create a temp dir"; FAILED=$((FAILED + 1)); return 0; }
    tmp_root="$_AIT_WORKDIR"
    mkdir -p "$tmp_root/legacy_gz" "$tmp_root/legacy_zst" "$tmp_root/staged"

    # Step A: read both legacy archives, then filter the gz against old.tar.zst.
    if ! _archive_extract_checked "$source" "$tmp_root/legacy_gz"; then
        warn "Failed to extract legacy archive: $source"
        FAILED=$((FAILED + 1))
        rm -rf -- "${tmp_root:?}"
        return 0
    fi
    if [[ -e "$legacy_zst" ]] && ! _archive_extract_checked "$legacy_zst" "$tmp_root/legacy_zst"; then
        warn "Failed to extract legacy archive: $legacy_zst"
        FAILED=$((FAILED + 1))
        rm -rf -- "${tmp_root:?}"
        return 0
    fi
    local gz_files zst_files classified cls member id hpath
    gz_files=$(_archive_dir_files "$tmp_root/legacy_gz")
    zst_files=$(_archive_dir_files "$tmp_root/legacy_zst")
    if ! grep -q '\.md$' <<< "$gz_files"; then
        warn "Legacy archive has no markdown files to migrate: $source"
        FAILED=$((FAILED + 1))
        rm -rf -- "${tmp_root:?}"
        return 0
    fi
    classified=$(_archive_classify_lower "$zst_files" "$gz_files")

    # Step B: group the surviving members by target bundle, accounting for each.
    declare -A bundle_stage_dirs=()
    declare -A bundle_targets=()
    local parent_id bundle target all_success=true
    while IFS=$'\t' read -r cls member id hpath; do
        [[ -n "$cls" ]] || continue
        case "$cls" in
            DUP) continue ;;
            AMBIG)
                warn "ambiguous record ${id}: '${member}' in $source and '${hpath}' in $legacy_zst hold the same id under different names — not moved, the source is kept"
                keep_source=true
                continue ;;
        esac
        if [[ "$member" != *.md ]]; then
            warn "legacy archive keeps unplaceable member(s): $source:$member"
            keep_source=true
            continue
        fi
        if ! parent_id=$(path_parent_id "$member" "$prefix"); then
            warn "Could not determine parent id for legacy entry: $source:$member"
            all_success=false
            continue
        fi
        bundle=$(archive_bundle "$parent_id")
        target=$(archive_path_for_id "$parent_id" "$archived_dir")
        bundle_stage_dirs["$bundle"]="$tmp_root/staged/$bundle"
        bundle_targets["$bundle"]="$target"
        if ! _archive_copy_file "$tmp_root/legacy_gz/$member" "$tmp_root/staged/$bundle/$member"; then
            all_success=false
        fi
    done <<< "$classified"

    if [[ "$all_success" == false ]]; then
        FAILED=$((FAILED + 1))
        rm -rf -- "${tmp_root:?}"
        return 0
    fi

    # Step C: build every bundle from one stack — the numbered .tar.zst, its
    # .tar.gz twin (filtered against it), then the legacy layer — before
    # anything is published.
    local bundle_key existing_zst existing_gz build_dir
    local -a order=()
    while IFS= read -r bundle_key; do
        [[ -n "$bundle_key" ]] || continue
        order+=("$bundle_key")
        target="${bundle_targets[$bundle_key]}"
        existing_zst="$target"
        existing_gz="${target%.tar.zst}.tar.gz"
        build_dir="$tmp_root/build_$bundle_key"
        mkdir -p "$tmp_root/num_zst_$bundle_key" "$tmp_root/num_gz_$bundle_key"
        if [[ -e "$existing_zst" ]]; then
            if ! _archive_extract_checked "$existing_zst" "$tmp_root/num_zst_$bundle_key"; then
                warn "Failed to extract existing target bundle: $existing_zst"
                all_success=false
                break
            fi
            if [[ -e "$existing_gz" ]] && ! _archive_extract_checked "$existing_gz" "$tmp_root/num_gz_$bundle_key"; then
                warn "Failed to extract existing target bundle: $existing_gz"
                all_success=false
                break
            fi
        elif [[ -e "$existing_gz" ]]; then
            warn "Cannot rebucket legacy archive while numbered tar.gz still exists: $existing_gz"
            all_success=false
            break
        fi
        if ! _archive_stack_dirs "$build_dir" "$tmp_root/num_zst_$bundle_key" \
                "$tmp_root/num_gz_$bundle_key" "${bundle_stage_dirs[$bundle_key]}"; then
            warn "Failed to build rebucketed archive: $target"
            all_success=false
            break
        fi
        if ! _archive_stack_refuse_sameid "not rebucketed, the source is kept: $source"; then
            all_success=false
            break
        fi
        if _archive_stack_layer_ambig 1; then
            _archive_warn_ambig 1 "it stays in $existing_gz"
        fi
        if _archive_stack_layer_ambig 2; then
            _archive_warn_ambig 2 "the source is kept: $source"
            keep_source=true
        fi
    done < <(printf '%s\n' "${!bundle_targets[@]}" | sort -n)

    if [[ "$all_success" == false ]]; then
        FAILED=$((FAILED + 1))
        rm -rf -- "${tmp_root:?}"
        return 0
    fi

    _archive_writer_hook after_read

    local target_count=0 rc
    for bundle_key in "${order[@]}"; do
        target="${bundle_targets[$bundle_key]}"
        rc=0
        _archive_publish_dir "$tmp_root/build_$bundle_key" "$target" || rc=$?
        if (( rc != 0 )); then
            if (( rc == 2 )); then
                warn "Rebucketed archive $target may have been replaced, unverified"
            else
                warn "Failed to create rebucketed archive: $target (unchanged)"
            fi
            all_success=false
            break
        fi
        target_count=$((target_count + 1))
    done
    rm -rf -- "${tmp_root:?}"

    if [[ "$all_success" == false ]]; then
        FAILED=$((FAILED + 1))
        return 0
    fi

    _archive_writer_hook after_publish

    CONVERTED=$((CONVERTED + 1))
    if (( target_count == 0 )); then
        info "Legacy archive has nothing to rebucket (every record is already held by a higher archive): $source"
    else
        info "Rebucketed legacy archive: $source -> $target_count numbered bundle(s)"
    fi
    if $keep_source; then
        $DELETE_OLD && warn "Keeping legacy archive (it holds members that were not moved): $source"
        return 0
    fi
    delete_source_if_requested "$source"
}

print_summary() {
    echo ""
    info "Migration summary:"
    echo "  found: $FOUND"
    echo "  converted: $CONVERTED"
    echo "  skipped: $SKIPPED"
    echo "  failed: $FAILED"
}

main() {
    parse_args "$@"

    # --dry-run only reports (see the DRY_RUN short-circuits below), so it stays
    # usable on a wedged worktree; a real migration does not (t1725_2).
    $DRY_RUN || assert_task_data_writable

    # Every write run holds the archive writer lock from before its first read
    # until after its last source deletion. A dry run writes nothing.
    if ! $DRY_RUN; then
        local lrc=0
        archive_writer_lock_acquire "migrate-archives" "$TASK_ARCHIVED_DIR" "$PLAN_ARCHIVED_DIR" || lrc=$?
        case "$lrc" in
            0) ;;
            1) die "migrate-archives: $(archive_writer_lock_busy_message)" ;;
            *) die "migrate-archives: the task and plan archives live in different repositories — not supported" ;;
        esac
        trap '_archive_workdirs_cleanup; archive_writer_lock_release' EXIT
        ait_archive_rearm_exit_trap
    fi

    local -a numbered_sources=()
    append_sorted_matches "$TASK_ARCHIVED_DIR" "*/_b*/old*.tar.gz" numbered_sources
    append_sorted_matches "$PLAN_ARCHIVED_DIR" "*/_b*/old*.tar.gz" numbered_sources

    local source
    for source in "${numbered_sources[@]}"; do
        convert_numbered_archive "$source"
    done

    local -a legacy_sources=()
    [[ -f "$TASK_ARCHIVED_DIR/old.tar.gz" ]] && legacy_sources+=("$TASK_ARCHIVED_DIR/old.tar.gz|$TASK_ARCHIVED_DIR|t")
    [[ -f "$PLAN_ARCHIVED_DIR/old.tar.gz" ]] && legacy_sources+=("$PLAN_ARCHIVED_DIR/old.tar.gz|$PLAN_ARCHIVED_DIR|p")

    local legacy_spec legacy_path archived_dir prefix
    for legacy_spec in "${legacy_sources[@]}"; do
        IFS='|' read -r legacy_path archived_dir prefix <<< "$legacy_spec"
        rebucket_legacy_archive "$legacy_path" "$archived_dir" "$prefix"
    done

    if [[ ${#numbered_sources[@]} -eq 0 && ${#legacy_sources[@]} -eq 0 ]]; then
        info "No tar.gz archives found to migrate."
    fi

    print_summary
    archive_writer_lock_release

    if [[ "$FAILED" -gt 0 ]]; then
        exit 1
    fi
}

main "$@"
