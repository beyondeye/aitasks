#!/usr/bin/env bash

# aitask_zip_old.sh - Archive old task and plan files to numbered tar.zst archives
# Groups files by 100-task bundles into _bN/oldM.tar.zst
#
# Numbering scheme:
#   bundle = task_id / 100
#   dir    = bundle / 10
#   path   = archived/_b{dir}/old{bundle}.tar.zst

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/terminal_compat.sh
source "$SCRIPT_DIR/lib/terminal_compat.sh"
# shellcheck source=lib/task_utils.sh
source "$SCRIPT_DIR/lib/task_utils.sh"
# shellcheck source=lib/archive_utils.sh
source "$SCRIPT_DIR/lib/archive_utils.sh"

# --- Constants ---
TASK_ARCHIVED_DIR="aitasks/archived"
PLAN_ARCHIVED_DIR="aiplans/archived"

# --- Flags ---
DRY_RUN=false
NO_COMMIT=false
VERBOSE=false

# --- Computed sets (populated in main) ---
ACTIVE_PARENTS=""
DEPENDENCY_IDS=""
SKIPPED_ACTIVE_PARENTS=""
SKIPPED_DEPS=""

# --- Helper Functions ---

verbose() {
    if $VERBOSE; then
        echo -e "${BLUE}[verbose]${NC} $1" >&2
    fi
}

usage() {
    cat << EOF
Usage: $(basename "$0") [OPTIONS]
       $(basename "$0") unpack <task_number>

Archive old task and plan files to numbered tar.zst archives.
Groups files by 100-task bundles into _bN/oldM.tar.zst.
Skips files still relevant to active work (siblings of active children, dependencies).

Options:
  -n, --dry-run    Show what would be archived without making changes
  --no-commit      Archive files but don't commit to git
  -v, --verbose    Show detailed progress output
  -h, --help       Show this help message

Examples:
  $(basename "$0")                  # Archive and commit
  $(basename "$0") --dry-run        # Preview what would be archived (shows bundle grouping)
  $(basename "$0") --no-commit      # Archive without git commit
  $(basename "$0") -v               # Verbose output
  $(basename "$0") unpack 42        # Extract task 42 from numbered archive
EOF
}

# --- Argument Parsing ---

parse_args() {
    while [[ $# -gt 0 ]]; do
        case "$1" in
            -n|--dry-run)
                DRY_RUN=true
                shift
                ;;
            --no-commit)
                NO_COMMIT=true
                shift
                ;;
            -v|--verbose)
                VERBOSE=true
                shift
                ;;
            -h|--help)
                usage
                exit 0
                ;;
            *)
                die "Unknown option: $1. Use --help for usage."
                ;;
        esac
    done
}

# --- Selection Functions (unchanged from v1) ---

# Get parent numbers that still have active children (aitasks/t*/ directories)
get_active_parent_numbers() {
    local result=""
    for dir in aitasks/t*/; do
        [ -d "$dir" ] || continue
        local num
        num=$(basename "$dir" | sed 's/t//')
        result="$result $num"
    done
    echo "$result"
}

# Get task IDs referenced by depends: fields in active task files
get_dependency_task_ids() {
    local result=""
    # shellcheck disable=SC2086
    local files
    files=$(ls aitasks/t*_*.md aitasks/t*/t*_*.md 2>/dev/null || true)
    for f in $files; do
        local deps_line
        deps_line=$(grep '^depends:' "$f" 2>/dev/null || true)
        [[ -z "$deps_line" ]] && continue
        # Extract content between [ and ]
        local deps_content
        deps_content=$(echo "$deps_line" | sed 's/.*\[\(.*\)\].*/\1/')
        [[ -z "$deps_content" || "$deps_content" == "$deps_line" ]] && continue
        # Split by comma, strip quotes/spaces/t-prefix
        local saved_ifs="$IFS"
        IFS=','
        for dep in $deps_content; do
            dep=$(echo "$dep" | tr -d "' \"" | sed 's/^t//')
            [[ -n "$dep" ]] && result="$result $dep"
        done
        IFS="$saved_ifs"
    done
    echo "$result"
}

# Check if a parent number has active children
is_parent_active() {
    local num="$1"
    echo " $ACTIVE_PARENTS " | grep -q " $num "
}

# Check if a task ID is referenced as a dependency
is_dependency() {
    local id="$1"
    echo " $DEPENDENCY_IDS " | grep -q " $id "
}

# Collect files to archive from an archived directory
# Args: $1=base_dir (e.g., aitasks/archived), $2=prefix (t or p)
# Sets: _COLLECT_RESULT (newline-separated file list, relative to base_dir)
# Side effects: appends to SKIPPED_ACTIVE_PARENTS and SKIPPED_DEPS
# NOTE: Must be called directly (not in command substitution) to preserve globals
collect_files_to_archive() {
    local base_dir="$1"
    local prefix="$2"
    local result=""

    # Parent-level files (e.g., aitasks/archived/t100_name.md)
    for f in "$base_dir"/${prefix}*_*.md; do
        [ -e "$f" ] || continue
        local basename_f
        basename_f=$(basename "$f")
        # Extract parent number: t100_name.md -> 100
        local parent_num
        parent_num=$(echo "$basename_f" | sed "s/^${prefix}\([0-9]*\)_.*/\1/")

        if is_dependency "$parent_num"; then
            verbose "Skipping (dependency of active task): $basename_f"
            SKIPPED_DEPS="$SKIPPED_DEPS $parent_num"
            continue
        fi

        # Add basename (relative to base_dir)
        if [[ -n "$result" ]]; then
            result="${result}"$'\n'"${basename_f}"
        else
            result="$basename_f"
        fi
    done

    # Child subdirectories (e.g., aitasks/archived/t129/)
    for subdir in "$base_dir"/${prefix}*/; do
        [ -d "$subdir" ] || continue
        local parent_num
        parent_num=$(basename "$subdir" | sed "s/^${prefix}//")

        if is_parent_active "$parent_num"; then
            verbose "Skipping (active siblings): ${prefix}${parent_num}/"
            SKIPPED_ACTIVE_PARENTS="$SKIPPED_ACTIVE_PARENTS $parent_num"
            continue
        fi

        # Check individual children for dependency references
        for f in "$subdir"/${prefix}${parent_num}_*_*.md; do
            [ -e "$f" ] || continue
            local basename_f
            basename_f=$(basename "$f")
            # Extract child ID: t129_3_name.md -> 129_3
            local child_id
            child_id=$(echo "$basename_f" | sed "s/^${prefix}\([0-9]*_[0-9]*\)_.*/\1/")

            if is_dependency "$child_id"; then
                verbose "Skipping (dependency of active task): $basename_f"
                SKIPPED_DEPS="$SKIPPED_DEPS $child_id"
                continue
            fi

            # Relative path from base_dir for child files
            local rel_path="${prefix}${parent_num}/${basename_f}"
            if [[ -n "$result" ]]; then
                result="${result}"$'\n'"${rel_path}"
            else
                result="$rel_path"
            fi
        done
    done

    _COLLECT_RESULT="$result"
}

# --- V2 Archive Functions ---

# Run manifest: what this run changed, for the commit and for failure reports.
ZIP_OLD_PUBLISHED=()   # bundles published (exist on disk)
ZIP_OLD_REMOVED=()     # paths removed after a publish (.tar.gz twins, loose sources)
ZIP_OLD_UNCERTAIN=()   # bundles whose replacement may have happened, unverified
ZIP_OLD_BACKUPS=()     # backups holding a corrupt original's bytes
ZIP_OLD_INPUTS_CLEAN=true
ZIP_OLD_PENDING=""
ZIP_OLD_COMMIT_ATTEMPTED=false
ZIP_OLD_COMMIT_SHA=""
ZIP_OLD_COMMIT_WEDGE=""
ZIP_OLD_NO_GIT=false
ZIP_OLD_ELIGIBLE=()    # set by _zip_old_classify_manifest: the paths a commit names
ZIP_OLD_RACING=()      # removed paths HEAD holds that the index no longer tracks

# The first free backup name for a corrupt bundle: <archive>.bak, then .bak.1,
# .bak.2, ... An existing backup is never overwritten.
_zip_old_backup_name() {
    local archive="$1" n=1 cand="$1.bak"
    while [[ -e "$cand" || -L "$cand" ]]; do
        cand="$archive.bak.$n"
        n=$((n + 1))
    done
    printf '%s\n' "$cand"
}

# Drop the loose inputs no bundle may take, before anything is staged:
#   * a child record outside its parent dir (<p><N>_<M>_*.md at the top level):
#     unpack refuses such a member, so bundling it would block the unpack of
#     its whole family. A parent whose name starts with <digits>_ reads as a
#     child by the same rule and is held back too (it stays loose and readable);
#   * every file of an id that has two or more loose files, a misplaced child
#     copy included: both would enter the bundle (or one would, beside the
#     other left loose), and unpack would then find two copies for the id.
# Args: $1=files (newline-separated, relative to base_dir), $2=base_dir,
#       $3=every loose record file of base_dir, selected or not (defaults to
#       $1). The duplicate count runs over $3: a copy the collector skipped (a
#       dependency, an active parent) is still a second loose copy of the id.
# Sets: _ZIP_OLD_KEEP (the files that may be bundled)
_zip_old_filter_loose() {
    local files="$1" base_dir="$2" all="${3-$1}" ids line id key canon
    local -A id_count=() names=() dup=()
    _ZIP_OLD_KEEP=""
    while IFS=$'\t' read -r id key; do
        [[ -n "$key" ]] || continue
        [[ "$id" != "-" ]] || id="key:$key"
        id_count[$id]=$(( ${id_count[$id]:-0} + 1 ))
        names[$id]+="${names[$id]:+, }$key"
    done < <(printf '%s\n%s\n' "$files" "$all" | sed '/^$/d' | LC_ALL=C sort -u | _archive_record_ids)
    ids=$(printf '%s\n' "$files" | sed '/^$/d' | _archive_record_ids)
    while IFS=$'\t' read -r id key; do
        [[ -n "$key" ]] || continue
        if [[ "$key" != */* && "$id" == *_* ]]; then
            canon="${id%_*}/$key"
            warn "Not archived: $base_dir/$key is a child task file outside its parent directory (it belongs at $base_dir/$canon); it stays loose"
            continue
        fi
        line="$id"; [[ "$line" != "-" ]] || line="key:$key"
        if (( ${id_count[$line]} > 1 )); then
            dup[$line]=1
            continue
        fi
        _ZIP_OLD_KEEP+="$key"$'\n'
    done <<< "$ids"
    for id in "${!dup[@]}"; do
        warn "Not archived: record $id has ${id_count[$id]} loose files ($base_dir: ${names[$id]}); they stay loose until one remains"
    done
    return 0
}

# Every loose record file of <base_dir> (relative), whatever the collector
# selects: top-level <p>*_*.md and child files under <p><N>/.
_zip_old_all_loose() {
    local base_dir="$1" prefix="$2" f d
    # Any entry named like a record counts, not only regular files: unpack
    # treats a directory or a symlink (dangling or not) at such a name as a
    # loose copy of the id, so bundling the other copy would block it.
    for f in "$base_dir"/${prefix}*_*.md; do
        [[ -e "$f" || -L "$f" ]] && printf '%s\n' "${f#"$base_dir"/}"
    done
    for d in "$base_dir"/${prefix}*/; do
        [[ -d "$d" && ! -L "${d%/}" ]] || continue
        for f in "$d"${prefix}*_*.md; do
            [[ -e "$f" || -L "$f" ]] && printf '%s\n' "${f#"$base_dir"/}"
        done
    done
    return 0
}

# Archive a group of loose files into their numbered bundle, merging the bundle
# pair that already exists:
#   existing .tar.zst | .tar.gz twin | stack              | twin afterwards
#   absent            | absent       | empty              | -
#   readable          | absent       | zst                | -
#   absent            | readable     | <empty> gz         | removed after publish
#   readable          | readable     | zst gz             | removed unless it held an AMBIG record
# A twin that fails to extract is left in place and not merged. A .tar.zst that
# fails to extract is rewritten only on positive evidence of corruption; then
# its bytes are first kept in the first free .bak name.
# Must be called directly (not in $( )): it publishes, and only the lock holder
# process may.
# Args: $1=archive_path, $2=files (newline-separated, relative to base_dir), $3=base_dir
# Sets: _AIT_BUNDLE_COUNT (loose files archived). Returns 1 on failure.
_archive_single_bundle() {
    local archive_path="$1" files="$2" base_dir="$3" work rc=0
    _AIT_BUNDLE_COUNT=0
    _archive_workdir_new ait_zip_old || { warn "cannot create a temp dir"; return 1; }
    work="$_AIT_WORKDIR"
    _zip_old_bundle_work "$archive_path" "$files" "$base_dir" "$work" || rc=$?
    rm -rf -- "${work:?}"
    return "$rc"
}

_zip_old_bundle_work() {
    local archive_path="$1" files="$2" base_dir="$3" work="$4"
    local gz_path="${archive_path%.tar.zst}.tar.gz"
    local stage="$work/stage" zst_dir="$work/zst" gz_dir="$work/gz" empty="$work/empty"
    local zst_state=absent gz_state=absent corrupt_old=false merged_gz=false
    local verdict f cls member id hpath count=0 bak="" rc=0 p
    local -a archived=()
    mkdir -p "$stage" "$zst_dir" "$gz_dir" "$empty" || return 1

    _zip_old_filter_loose "$files" "$base_dir"
    local loose=""
    while IFS= read -r f; do
        [[ -n "$f" ]] || continue
        [[ -f "$base_dir/$f" && ! -L "$base_dir/$f" ]] || continue
        loose+="$f"$'\n'
    done <<< "$_ZIP_OLD_KEEP"

    if [[ -e "$archive_path" || -L "$archive_path" ]]; then
        if [[ ! -f "$archive_path" || -L "$archive_path" ]]; then
            warn "Bundle path is not a regular file — not rewritten: $archive_path"
            return 1
        fi
        verbose "Merging with existing archive: $archive_path"
        if _archive_extract_checked "$archive_path" "$zst_dir" 2>/dev/null; then
            zst_state=readable
        else
            mkdir -p "$work/classify"
            verdict=$(_archive_classify_unreadable "$archive_path" "$work/classify")
            case "$verdict" in
                CORRUPT:*)
                    warn "Existing bundle is corrupted (${verdict#CORRUPT:}); its bytes are kept in a backup: $archive_path"
                    corrupt_old=true
                    zst_state=corrupt
                    ;;
                *)
                    warn "Existing bundle could not be read (${verdict#UNREADABLE:}) and shows no sign of corruption — not rewritten: $archive_path"
                    return 1
                    ;;
            esac
        fi
    fi

    if [[ "$zst_state" != corrupt && -e "$gz_path" ]]; then
        if [[ -f "$gz_path" && ! -L "$gz_path" ]] && _archive_extract_checked "$gz_path" "$gz_dir" 2>/dev/null; then
            gz_state=readable
        else
            warn "Bundle twin could not be read — left in place, not merged: $gz_path"
        fi
    fi

    case "$zst_state:$gz_state" in
        readable:readable) _archive_stack_dirs "$stage" "$zst_dir" "$gz_dir" || return 1 ;;
        readable:absent)   _archive_stack_dirs "$stage" "$zst_dir" || return 1 ;;
        absent:readable)   _archive_stack_dirs "$stage" "$empty" "$gz_dir" || return 1 ;;
        *)                 _AIT_STACK_AMBIG=""; _AIT_STACK_AMBIG_LAYERS=""; _AIT_STACK_SAMEID="" ;;
    esac
    # A bundle that already holds one record under two names is not repacked
    # (a repack could change which copy a lookup returns); its loose files stay
    # loose, and the other bundles of the run go ahead.
    if ! _archive_stack_refuse_sameid "not rewritten, its loose files stay loose: $archive_path"; then
        _AIT_BUNDLE_COUNT=0
        return 0
    fi
    if [[ "$gz_state" == readable ]]; then
        if _archive_stack_layer_ambig 1; then
            _archive_warn_ambig 1 "the .tar.gz is kept: $gz_path"
        else
            merged_gz=true
        fi
    fi

    # New loose files, classified by record id against the stack. The loose
    # files outrank the bundle; the roles are swapped only to reuse one
    # classifier. AMBIG (the bundle holds the id under another name) stays
    # loose: one .tar.zst holding both names would leave the winner to member
    # order.
    local stage_listing classified
    stage_listing=$(_archive_dir_files "$stage") || return 1
    if [[ -n "$loose" ]]; then
        classified=$(_archive_classify_lower "$stage_listing" "$loose") || return 1
        while IFS=$'\t' read -r cls member id hpath; do
            [[ -n "$cls" ]] || continue
            case "$cls" in
                MERGE|DUP)
                    verbose "  + $member -> $(basename "$archive_path")"
                    _archive_copy_file "$base_dir/$member" "$stage/$member" || return 1
                    archived+=("$member")
                    count=$((count + 1))
                    ;;
                AMBIG)
                    warn "Not archived: $base_dir/$member — $(basename "$archive_path") already holds record $id as '$hpath'; it stays loose"
                    ;;
                *) return 1 ;;
            esac
        done <<< "$classified"
    fi

    if (( count == 0 )) && ! $merged_gz; then
        _AIT_BUNDLE_COUNT=0
        return 0
    fi

    _archive_writer_hook after_read

    if $corrupt_old; then
        if ! cp -p -- "$archive_path" "$work/backup" 2>/dev/null; then
            warn "Could not copy the corrupted bundle for its backup: $archive_path"
            return 1
        fi
        bak=$(_zip_old_backup_name "$archive_path")
        rc=0
        _archive_place_file "$work/backup" "$bak" new || rc=$?
        if (( rc != 0 )); then
            warn "Could not write the backup of the corrupted bundle: $bak"
            (( rc == 2 )) && ZIP_OLD_UNCERTAIN+=("$bak")
            return 1
        fi
    fi

    rc=0
    _archive_publish_dir "$stage" "$archive_path" || rc=$?
    if (( rc == 1 )); then
        if [[ -n "$bak" ]]; then
            _archive_guarded_remove "$bak" || warn "Backup left in place: $bak"
        fi
        return 1
    elif (( rc != 0 )); then
        ZIP_OLD_UNCERTAIN+=("$archive_path")
        [[ -n "$bak" ]] && ZIP_OLD_BACKUPS+=("$bak")
        return 1
    fi
    ZIP_OLD_PUBLISHED+=("$archive_path")
    [[ -n "$bak" ]] && ZIP_OLD_BACKUPS+=("$bak")

    _archive_writer_hook after_publish

    local -a to_remove=()
    $merged_gz && to_remove+=("$gz_path")
    for f in "${archived[@]}"; do
        to_remove+=("$base_dir/$f")
    done
    rc=0
    _archive_guarded_remove "${to_remove[@]}" || rc=$?
    while IFS= read -r p; do
        [[ -n "$p" ]] && ZIP_OLD_REMOVED+=("$p")
    done <<< "$_AIT_REMOVED"
    if (( rc != 0 )); then
        warn "Could not remove every archived source of $archive_path"
        return 1
    fi
    for f in "${archived[@]}"; do
        p=$(dirname "$base_dir/$f")
        if [[ -d "$p" && "$p" != "$base_dir" ]]; then
            rmdir "$p" 2>/dev/null || true
        fi
    done

    _AIT_BUNDLE_COUNT="$count"
    return 0
}

# Archive files to numbered bundles. Must be called directly (not in $( )).
# Args: $1=files (newline-separated, relative to base_dir), $2=base_dir, $3=prefix (t or p)
# Sets: _AIT_ARCHIVE_FILES_COUNT. Returns 1 when a bundle write failed.
archive_files() {
    local files="$1"
    local base_dir="$2"
    local prefix="$3"
    local total=0
    _AIT_ARCHIVE_FILES_COUNT=0

    [[ -z "$files" ]] && return 0

    # Group by bundle using associative array
    declare -A bundle_groups

    while IFS= read -r f; do
        [[ -z "$f" ]] && continue
        local bname
        bname=$(basename "$f")
        # Extract parent number: t100_name.md -> 100, p129_name.md -> 129
        local num
        num=$(echo "$bname" | sed "s/^${prefix}\([0-9]*\).*/\1/")
        local apath
        apath=$(archive_path_for_id "$num" "$base_dir")
        if [[ -n "${bundle_groups[$apath]:-}" ]]; then
            bundle_groups[$apath]="${bundle_groups[$apath]}"$'\n'"$f"
        else
            bundle_groups[$apath]="$f"
        fi
    done <<< "$files"

    # Archive each bundle, in a stable order
    local apath
    while IFS= read -r apath; do
        [[ -n "$apath" ]] || continue
        verbose "Bundle: $apath"
        if ! _archive_single_bundle "$apath" "${bundle_groups[$apath]}" "$base_dir"; then
            warn "Bundle write failed: $apath"
            _AIT_ARCHIVE_FILES_COUNT="$total"
            return 1
        fi
        total=$((total + _AIT_BUNDLE_COUNT))
    done < <(printf '%s\n' "${!bundle_groups[@]}" | LC_ALL=C sort)

    _AIT_ARCHIVE_FILES_COUNT="$total"
    return 0
}

# --- Dry Run Display ---

# Show files grouped by target bundle archive
# Args: $1=files, $2=base_dir, $3=prefix (t or p), $4=label (Tasks or Plans)
_show_dry_run_bundles() {
    local files="$1"
    local base_dir="$2"
    local prefix="$3"
    local label="$4"
    [[ -z "$files" ]] && return

    declare -A groups
    while IFS= read -r f; do
        [[ -z "$f" ]] && continue
        local bname
        bname=$(basename "$f")
        local num
        num=$(echo "$bname" | sed "s/^${prefix}\([0-9]*\).*/\1/")
        local apath
        apath=$(archive_path_for_id "$num" "$base_dir")
        local bundle
        bundle=$(archive_bundle "$num")
        local range_lo=$((bundle * 100))
        local range_hi=$(( (bundle + 1) * 100 - 1 ))
        local key="${apath}|${range_lo}-${range_hi}"
        if [[ -n "${groups[$key]:-}" ]]; then
            groups[$key]="${groups[$key]}"$'\n'"    - $f"
        else
            groups[$key]="    - $f"
        fi
    done <<< "$files"

    echo ""
    echo "$label:"
    for key in $(echo "${!groups[@]}" | tr ' ' '\n' | sort); do
        local apath range
        IFS='|' read -r apath range <<< "$key"
        echo "  $apath (${prefix}${range}):"
        _zip_old_preview_bundle "$apath" "${groups[$key]}"
    done
}

# Print one bundle's preview lines. It lists the existing bundle pair (read
# only) to apply the checks a run makes against it: a loose file whose record
# the bundle holds under another name stays loose, and a bundle holding one
# record under two names is not rewritten. A pair that cannot be listed is
# left to the run, which reads it properly.
# Args: $1=bundle path, $2=its "    - <file>" lines
_zip_old_preview_bundle() {
    local apath="$1" lines="$2" gz="${1%.tar.zst}.tar.gz"
    local zst_keys="" gz_keys="" stack loose cls member id hpath sameid
    local -A ambig=()
    if [[ -f "$apath" ]] && ! zst_keys=$(_archive_list_checked "$apath" 2>/dev/null | _archive_norm_listing); then
        printf '%s\n' "$lines"
        echo "    (the existing bundle could not be listed; the run checks it)"
        return 0
    fi
    if [[ -f "$gz" ]] && ! gz_keys=$(_archive_list_checked "$gz" 2>/dev/null | _archive_norm_listing); then
        gz_keys=""
    fi
    stack=$(_archive_stack_listing "$zst_keys" "$gz_keys")
    sameid=$(printf '%s\n' "$stack" | _archive_sameid_listing)
    if [[ -n "$sameid" ]]; then
        printf '%s\n' "$lines" | sed 's/^    - \(.*\)$/    stays loose: \1/'
        while IFS=$'\t' read -r id hpath; do
            echo "    (not rewritten: the bundle holds record $id ($hpath) under two names)"
        done <<< "$sameid"
        return 0
    fi
    loose=$(printf '%s\n' "$lines" | sed -n 's/^    - //p')
    while IFS=$'\t' read -r cls member id hpath; do
        [[ "$cls" == AMBIG ]] && ambig[$member]="$id|$hpath"
    done < <(_archive_classify_lower "$stack" "$loose")
    while IFS= read -r member; do
        [[ -n "$member" ]] || continue
        if [[ -n "${ambig[$member]+x}" ]]; then
            echo "    stays loose: $member (the bundle holds record ${ambig[$member]%%|*} as '${ambig[$member]#*|}')"
        else
            echo "    - $member"
        fi
    done <<< "$loose"
}

# --- Unpack subcommand ---

# The loose records of one id at a restore location, found by id (so a renamed
# file counts), one path per line:
#   parent <p><N>:    <base>/<p><N>_*.md, excluding child names;
#   child <p><N>_<M>: <base>/<p><N>/<p><N>_<M>_*.md and a stray top-level
#                     <base>/<p><N>_<M>_*.md (it still holds that id).
# Args: $1=base_dir, $2=id
_unpack_loose_for_id() {
    local base_dir="$1" id="$2" parent child f rest
    if [[ "$id" == *_* ]]; then
        parent="${id%_*}"; child="${id##*_}"
        for f in "$base_dir/$parent/${parent}_${child}_"*.md "$base_dir/${parent}_${child}_"*.md; do
            [[ -e "$f" || -L "$f" ]] && printf '%s\n' "$f"
        done
    else
        for f in "$base_dir/${id}_"*.md; do
            [[ -e "$f" || -L "$f" ]] || continue
            rest="${f#"$base_dir/${id}_"}"
            [[ "$rest" =~ ^[0-9]+_ ]] && continue
            printf '%s\n' "$f"
        done
    fi
    return 0
}

# Unpack the requested family from one location's bundle pair (<zst>, <gz>).
# Returns 0 handled (restored and/or kept), 3 no family member here (a proven
# non-match: every listing read cleanly), 4 a conflict (the location is left
# exactly as it was). Any read or write failure dies.
# Args: $1=num, $2=base_dir, $3=prefix, $4=output_tag, $5=zst, $6=gz
_unpack_location() {
    local num="$1" prefix="$3" zst="$5" gz="$6"
    local fam_re="(^|/)${prefix}${num}_[^/]*\\.md\$|(^|/)${prefix}${num}/${prefix}${num}_[^/]*\\.md\$"
    local a listing matched=false
    for a in "$zst" "$gz"; do
        [[ -e "$a" || -L "$a" ]] || continue
        if ! listing=$(_archive_list_checked "$a"); then
            die "cannot read $a — not falling through to a lower-precedence copy; nothing was changed"
        fi
        if grep -qE "$fam_re" <<< "$listing"; then
            matched=true
        fi
    done
    $matched || return 3

    local work rc=0
    _archive_workdir_new ait_unpack || die "cannot create a temp dir"
    work="$_AIT_WORKDIR"
    _unpack_location_work "$@" "$work" || rc=$?
    rm -rf -- "${work:?}"
    return "$rc"
}

_unpack_location_work() {
    local num="$1" base_dir="$2" prefix="$3" output_tag="$4" zst="$5" gz="$6" work="$7"
    local zst_dir="$work/zst" gz_dir="$work/gz" merged="$work/merged"
    local fam="${prefix}${num}"
    mkdir -p "$zst_dir" "$gz_dir" "$merged" || die "cannot create a temp dir"
    if [[ -e "$zst" ]]; then
        _archive_extract_checked "$zst" "$zst_dir" || die "cannot extract $zst — nothing was changed"
    fi
    if [[ -e "$gz" ]]; then
        _archive_extract_checked "$gz" "$gz_dir" || die "cannot extract $gz — nothing was changed"
    fi
    _archive_stack_dirs "$merged" "$zst_dir" "$gz_dir" || die "cannot merge $zst and $gz — nothing was changed"
    # A neighbour held under two names would be repacked, which could change
    # which copy a lookup returns. (A family id held so is an `archive`
    # conflict below, which leaves the pair untouched.)
    local sameid_other="" sid
    while IFS=$'\t' read -r sid _; do
        [[ -n "$sid" ]] || continue
        [[ "$sid" == "$fam" || "$sid" == "${fam}_"* ]] && continue
        sameid_other+="${sameid_other:+ }$sid"
    done <<< "$_AIT_STACK_SAMEID"
    if [[ -n "$sameid_other" ]]; then
        _archive_stack_refuse_sameid "not rewritten" "$sameid_other" || true
        die "unpack: ${zst%.tar.zst} holds another record under two names, so its bundles cannot be rewritten — nothing was changed"
    fi
    local gz_ambig=false
    if _archive_stack_layer_ambig 1; then
        gz_ambig=true
        _archive_warn_ambig 1 "the .tar.gz is kept: $gz"
    fi

    _archive_writer_hook after_read

    # Decide every id of the requested family first, read-only. Ids come from
    # both raw extractions: the stack has already dropped same-name twin copies,
    # and a conflict must see every copy the pair holds.
    local zst_keys gz_keys merged_keys
    zst_keys=$(_archive_dir_files "$zst_dir") || die "cannot read the extraction of $zst"
    gz_keys=$(_archive_dir_files "$gz_dir") || die "cannot read the extraction of $gz"
    merged_keys=$(_archive_dir_files "$merged") || die "cannot read the merged bundle"

    local -A copies=() stray=() winners=() winner_key=() pinned=() decision=() loose_of=()
    local -a fam_ids=()
    local arch keys id key
    for arch in "$zst" "$gz"; do
        if [[ "$arch" == "$zst" ]]; then keys="$zst_keys"; else keys="$gz_keys"; fi
        while IFS=$'\t' read -r id key; do
            [[ -n "$key" ]] || continue
            [[ "$id" == "$fam" || "$id" == "${fam}_"* ]] || continue
            if [[ -z "${copies[$id]+x}" ]]; then
                fam_ids+=("$id")
                copies[$id]=""
            fi
            copies[$id]+="${copies[$id]:+ }$arch:$key"
            if [[ "$key" != */* && "$id" == *_* ]]; then
                stray[$id]+="${stray[$id]:+ }$arch:$key"
            fi
        done < <(printf '%s\n' "$keys" | sed '/^$/d' | _archive_record_ids)
    done
    while IFS=$'\t' read -r id key; do
        [[ -n "$key" && -n "${copies[$id]+x}" ]] || continue
        winners[$id]=$(( ${winners[$id]:-0} + 1 ))
        winner_key[$id]="$key"
    done < <(printf '%s\n' "$merged_keys" | sed '/^$/d' | _archive_record_ids)

    # Pinned ids: the .tar.gz holds a renamed copy of the id, so the .tar.gz is
    # kept; the winner then stays in the .tar.zst too, or a rerun would meet
    # the stale gz copy alone and report a false rename.
    local l member hpath
    while IFS=$'\t' read -r l member id hpath; do
        [[ "$l" == 1 && -n "$id" && -n "${copies[$id]+x}" ]] && pinned[$id]=1
    done <<< "$_AIT_STACK_AMBIG"

    local conflicts="" loose loose_n lp kind extra
    for id in "${fam_ids[@]}"; do
        kind=""
        loose=$(_unpack_loose_for_id "$base_dir" "$id")
        loose_n=0
        [[ -n "$loose" ]] && loose_n=$(printf '%s\n' "$loose" | wc -l | tr -d ' ')
        while IFS= read -r lp; do
            [[ -n "$lp" ]] || continue
            if [[ -L "$lp" || ! -f "$lp" ]]; then kind=nonregular; fi
        done <<< "$loose"
        if [[ -z "$kind" && -n "${stray[$id]:-}" ]]; then
            kind=stray_child
        elif [[ -z "$kind" ]]; then
            if (( ${winners[$id]:-0} >= 2 )); then
                kind=archive
            elif (( loose_n >= 2 )); then
                kind=loose
            elif (( loose_n == 1 )); then
                if [[ "${loose#"$base_dir/"}" == "${winner_key[$id]:-}" ]]; then
                    decision[$id]=keep
                    loose_of[$id]="$loose"
                else
                    kind=renamed
                fi
            else
                decision[$id]=restore
            fi
        fi
        if [[ -n "$kind" ]]; then
            extra=""
            [[ "$kind" == stray_child ]] && extra="|canonical=$base_dir/${id%_*}/"
            conflicts+="UNPACK_CONFLICT:${id}|${kind}|$(printf '%s' "$loose" | tr '\n' ',')|${copies[$id]}${extra}"$'\n'
        fi
    done

    if [[ -n "$conflicts" ]]; then
        printf '%s' "$conflicts"
        warn "unpack: conflicting copies — the bundles at ${zst%.tar.zst} and the loose files were left exactly as they were"
        return 4
    fi

    # Restore: the loose copy first, the bundle change after.
    local zst_changed=false dest tmpf prc
    for id in "${fam_ids[@]}"; do
        key="${winner_key[$id]}"
        case "${decision[$id]}" in
            restore)
                dest="$base_dir/$key"
                tmpf="$(dirname "$dest")/.$(basename "$dest").tmp.$$"
                _archive_copy_file "$merged/$key" "$tmpf" || die "cannot stage $dest — the bundles are unchanged"
                if [[ -n "$(_unpack_loose_for_id "$base_dir" "$id")" ]]; then
                    rm -f -- "${tmpf:?}"
                    die "a loose record for $id appeared during the unpack — the bundles are unchanged"
                fi
                prc=0
                _archive_place_file "$tmpf" "$dest" new || prc=$?
                if (( prc == 1 )); then
                    rm -f -- "${tmpf:?}"
                    die "cannot restore $dest — the bundles are unchanged"
                elif (( prc != 0 )); then
                    die "$dest may have been written, unverified — the bundles are unchanged, so the archived copy survives"
                fi
                cmp -s -- "$merged/$key" "$dest" || die "restored $dest does not match its archived copy — the bundles are unchanged"
                echo "${output_tag}:${dest}"
                ;;
            keep)
                echo "LOOSE_KEPT:${loose_of[$id]}"
                ;;
        esac
        if [[ -z "${pinned[$id]:-}" ]]; then
            rm -f -- "${merged:?}/${key:?}"
            if grep -qxF -- "$key" <<< "$zst_keys"; then
                zst_changed=true
            fi
        fi
    done
    find "$merged" -mindepth 1 -type d -empty -delete 2>/dev/null || true

    # Bundle step.
    local gz_deletable=false
    if [[ -e "$gz" ]] && ! $gz_ambig; then gz_deletable=true; fi
    if ! $zst_changed && ! $gz_deletable; then
        return 0        # nothing to change: a rerun is a no-op
    fi
    local remaining
    remaining=$(_archive_dir_files "$merged") || die "cannot read the merged bundle"
    if [[ -z "$remaining" ]]; then
        local -a gone=()
        [[ -e "$zst" ]] && gone+=("$zst")
        $gz_deletable && gone+=("$gz")
        if (( ${#gone[@]} )); then
            _archive_guarded_remove "${gone[@]}" || die "could not remove the emptied bundle(s): ${gone[*]}"
        fi
        local bdir
        bdir=$(dirname "$zst")
        if [[ "$(basename "$bdir")" == _b* && -d "$bdir" ]]; then
            rmdir "$bdir" 2>/dev/null || true
        fi
        return 0
    fi
    prc=0
    _archive_publish_dir "$merged" "$zst" || prc=$?
    if (( prc == 1 )); then
        die "could not publish $zst — the bundles are unchanged and the restored copies exist, so a rerun is safe"
    elif (( prc != 0 )); then
        die "$zst may have been replaced, unverified — the .tar.gz was kept"
    fi
    _archive_writer_hook after_publish
    if $gz_deletable; then
        _archive_guarded_remove "$gz" || die "could not remove $gz after its records moved into $zst"
    fi
    return 0
}

# Extract a task (and its children/plans) from its archives back to the
# filesystem. For each archived dir it walks the numbered pair, then the legacy
# pair, in read-rule order, and handles the first location that holds the
# family. Only the requested family is decided; every other record rides along.
# Args: $1=task_number. Returns 1 when any location had a conflict.
cmd_unpack() {
    local num="$1"
    local found=false conflict=false

    local archive_types=(
        "$TASK_ARCHIVED_DIR|t|UNPACKED_TASK"
        "$PLAN_ARCHIVED_DIR|p|UNPACKED_PLAN"
    )

    local entry base_dir prefix output_tag archive_path loc zst gz rc
    for entry in "${archive_types[@]}"; do
        IFS='|' read -r base_dir prefix output_tag <<< "$entry"
        archive_path=$(archive_path_for_id "$num" "$base_dir")
        for loc in "$archive_path|${archive_path%.tar.zst}.tar.gz" \
                   "$base_dir/old.tar.zst|$base_dir/old.tar.gz"; do
            IFS='|' read -r zst gz <<< "$loc"
            rc=0
            _unpack_location "$num" "$base_dir" "$prefix" "$output_tag" "$zst" "$gz" || rc=$?
            case "$rc" in
                0) found=true; break ;;
                3) continue ;;
                4) found=true; conflict=true; break ;;
                *) die "unpack failed for $zst" ;;
            esac
        done
    done

    if [[ "$found" == false ]]; then
        echo "NOT_IN_ARCHIVE"
    fi
    $conflict && return 1
    return 0
}

# --- Writer lock, preflight, failure reporting ---

# EXIT handler while the writer lock is held: unstage what this run staged (a
# no-op unless a commit attempt is in flight), then release the lock.
_zip_old_on_exit() {
    ait_unstage_staged_by_us
    _archive_workdirs_cleanup
    archive_writer_lock_release
}

# Take the archive writer lock in the main process, or die. Arms the EXIT
# handler that releases it.
_zip_old_take_lock() {
    local label="$1" rc=0
    archive_writer_lock_acquire "$label" "$TASK_ARCHIVED_DIR" "$PLAN_ARCHIVED_DIR" || rc=$?
    case "$rc" in
        0) ;;
        1) die "zip-old: $(archive_writer_lock_busy_message)" ;;
        *) die "zip-old: the task and plan archives live in different repositories — not supported" ;;
    esac
    trap '_zip_old_on_exit' EXIT
    ait_archive_rearm_exit_trap
}

# The bundle pairs a run will write, from its collected files.
# Args: $1=files, $2=base_dir, $3=prefix
_zip_old_target_bundles() {
    local files="$1" base_dir="$2" prefix="$3" f num
    while IFS= read -r f; do
        [[ -n "$f" ]] || continue
        num=$(basename "$f" | sed "s/^${prefix}\([0-9]*\).*/\1/")
        archive_path_for_id "$num" "$base_dir"
    done <<< "$files"
}

# Pending-changes preflight. zip-old reads each bundle from the working tree but
# commits only this run's paths, so a bundle that already carries an
# uncommitted change (an earlier unpack, a migrate-archives merge, a failed
# zip-old run) would be committed without the record that change moved
# elsewhere. Records ZIP_OLD_INPUTS_CLEAN / ZIP_OLD_PENDING; a committing run
# refuses on dirty inputs before anything is read or written.
_zip_old_preflight() {
    local task_files="$1" plan_files="$2" apath st f dir staged_del=""
    ZIP_OLD_INPUTS_CLEAN=true
    ZIP_OLD_PENDING=""
    # Task data outside any git repository: nothing to compare, nothing to
    # commit. Only a --no-commit run can do its job there.
    if ! task_git rev-parse --git-dir >/dev/null 2>&1; then
        ZIP_OLD_NO_GIT=true
        $NO_COMMIT || die "zip-old: the task data is not in a git repository, so there is nothing to commit to — rerun with --no-commit"
        return 0
    fi
    # A loose file whose deletion is already staged, and which was then
    # recreated on disk, is in HEAD but not in the index. This run's commit
    # names only the paths the index tracks, so HEAD would keep that old loose
    # record, which outranks the new bundle copy.
    # NUL-delimited with renames off: a path git would quote (non-ASCII) comes
    # out as its raw bytes, and a staged rename shows its source as deleted.
    local -A del=()
    local delf
    _archive_workdir_new ait_zip_preflight || die "zip-old: cannot create a temp dir"
    delf="$_AIT_WORKDIR/staged_deletions"
    if ! task_git diff --cached --name-only -z --no-renames --diff-filter=D -- "$TASK_ARCHIVED_DIR" "$PLAN_ARCHIVED_DIR" > "$delf" 2>/dev/null; then
        die "zip-old: could not read the git index for $TASK_ARCHIVED_DIR and $PLAN_ARCHIVED_DIR"
    fi
    while IFS= read -r -d '' f; do
        [[ -n "$f" ]] && del[$f]=1
    done < "$delf"
    rm -rf -- "${_AIT_WORKDIR:?}"
    for dir in "$TASK_ARCHIVED_DIR" "$PLAN_ARCHIVED_DIR"; do
        if [[ "$dir" == "$TASK_ARCHIVED_DIR" ]]; then st="$task_files"; else st="$plan_files"; fi
        while IFS= read -r f; do
            [[ -n "$f" && -n "${del[$dir/$f]+x}" ]] || continue
            staged_del+="$dir/$f"$'\n'
        done <<< "$st"
    done
    if [[ -n "$staged_del" ]]; then
        ZIP_OLD_INPUTS_CLEAN=false
        ZIP_OLD_PENDING+=$(printf '%s' "$staged_del" | sed 's/^/D  /')$'\n'
        if ! $NO_COMMIT; then
            die "zip-old: these loose files have a staged deletion in the git index but exist on disk again, so this run's commit could not replace them:
${staged_del%$'\n'}
Unstage the deletion (./ait git restore --staged -- <path>) or commit it, then rerun."
        fi
    fi
    while IFS= read -r apath; do
        [[ -n "$apath" ]] || continue
        # Status lines come from stdout only; git warns on stderr about a bundle
        # dir that does not exist yet, which is not a pending change.
        if ! st=$(task_git status --porcelain --untracked-files=all -- "$apath" "${apath%.tar.zst}.tar.gz" 2>/dev/null); then
            die "zip-old: could not read the git status of $apath"
        fi
        if [[ -n "$st" ]]; then
            ZIP_OLD_INPUTS_CLEAN=false
            ZIP_OLD_PENDING+="$st"$'\n'
        fi
    done < <({ _zip_old_target_bundles "$task_files" "$TASK_ARCHIVED_DIR" t
               _zip_old_target_bundles "$plan_files" "$PLAN_ARCHIVED_DIR" p; } | LC_ALL=C sort -u)
    if ! $ZIP_OLD_INPUTS_CLEAN && ! $NO_COMMIT; then
        die "zip-old: bundles this run would rewrite have uncommitted changes, left by an earlier zip-old unpack, migrate-archives or failed zip-old run. Commit them together with the loose files that run restored or removed (./ait git status -- $TASK_ARCHIVED_DIR $PLAN_ARCHIVED_DIR lists them), or restore them, then rerun.
${ZIP_OLD_PENDING%$'\n'}"
    fi
}

# Classify this run's manifest against one read of the index per removed path.
# The commit and the recovery command both use this result, and nothing
# else, so they can never disagree about what a commit of this run must name.
# Sets ZIP_OLD_ELIGIBLE: every published bundle, and every removed path the
# index tracks (commit -o records its deletion). Sets ZIP_OLD_RACING: every
# removed path HEAD holds that the index no longer tracks (a deletion staged
# by someone else). No commit of this run's paths can record that removal:
# the commit helper would try to add it, and aitask_task_commit.sh would skip
# it, leaving the old loose record in HEAD. A removed path neither tracked nor
# in HEAD has nothing to commit. Returns 1 when the index cannot be read.
_zip_old_classify_manifest() {
    local p idx
    ZIP_OLD_ELIGIBLE=("${ZIP_OLD_PUBLISHED[@]}")
    ZIP_OLD_RACING=()
    for p in "${ZIP_OLD_REMOVED[@]}"; do
        idx=$(task_git ls-files -- ":(literal)$p" 2>/dev/null) || return 1
        if [[ -n "$idx" ]]; then
            ZIP_OLD_ELIGIBLE+=("$p")
        elif task_git rev-parse --verify --quiet "HEAD:$p" >/dev/null 2>&1; then
            ZIP_OLD_RACING+=("$p")
        fi
    done
    return 0
}

# _zip_old_fail [--after-commit] <reason> -- end a run that holds the lock,
# stating what it really changed, then die.
_zip_old_fail() {
    local after_commit=false
    if [[ "${1:-}" == --after-commit ]]; then after_commit=true; shift; fi
    local reason="$1" msg p
    if $after_commit; then
        msg="zip-old: commit $ZIP_OLD_COMMIT_SHA was made, but $reason. The commit is kept; inspect it with ./ait git show --stat $ZIP_OLD_COMMIT_SHA and compare it with the working tree."
        die "$msg"
    fi
    msg="zip-old: $reason."
    if (( ${#ZIP_OLD_PUBLISHED[@]} + ${#ZIP_OLD_REMOVED[@]} )); then
        msg+=$'\n'"This run already published ${#ZIP_OLD_PUBLISHED[@]} bundle(s) and removed their loose files; they are in the working tree, uncommitted:"
        for p in "${ZIP_OLD_PUBLISHED[@]}" "${ZIP_OLD_REMOVED[@]}"; do
            msg+=$'\n'"  $p"
        done
    fi
    for p in "${ZIP_OLD_UNCERTAIN[@]}"; do
        msg+=$'\n'"$p may already hold an unverified new bundle; its loose sources and .tar.gz were kept."
    done
    for p in "${ZIP_OLD_BACKUPS[@]}"; do
        msg+=$'\n'"The original bytes are kept in $p."
    done
    if (( ${#ZIP_OLD_PUBLISHED[@]} + ${#ZIP_OLD_REMOVED[@]} + ${#ZIP_OLD_UNCERTAIN[@]} == 0 )); then
        msg+=$'\n'"Nothing was changed."
    fi
    if $ZIP_OLD_COMMIT_ATTEMPTED; then
        if [[ -n "$ZIP_OLD_COMMIT_WEDGE" ]]; then
            msg+=$'\n'"Some entries were left staged — follow the warning above before committing."
        else
            msg+=$'\n'"The entries this run staged were unstaged."
        fi
    fi
    if (( ${#ZIP_OLD_PUBLISHED[@]} + ${#ZIP_OLD_REMOVED[@]} )) && (( ${#ZIP_OLD_UNCERTAIN[@]} == 0 )) && ! $ZIP_OLD_NO_GIT; then
        # Guidance, never a ready-made commit command: a command fixed now
        # cannot see changes made before it is run (a later unpack restoring
        # into a bundle this run wrote, a deletion staged elsewhere), so it
        # could commit a bundle without a record that only a newer change holds.
        msg+=$'\n'"Nothing was committed. Review ./ait git status -- $TASK_ARCHIVED_DIR $PLAN_ARCHIVED_DIR before committing: it shows these files together with any related change made since (for example a file that ait zip-old unpack restored). Commit them all together, naming every path."
        if ! _zip_old_classify_manifest; then
            msg+=$'\n'"The git index could not be read just now, so it was not checked."
        elif (( ${#ZIP_OLD_RACING[@]} )); then
            msg+=$'\n'"These files this run removed are deleted in the git index but still in HEAD, so a commit of only this run's files would keep them in HEAD:"
            for p in "${ZIP_OLD_RACING[@]}"; do
                msg+=$'\n'"D  $p"
            done
        fi
        if ! $ZIP_OLD_INPUTS_CLEAN; then
            msg+=$'\n'"These bundles or loose files already had uncommitted changes before this run, so committing only this run's files could drop or shadow a record:"
            msg+=$'\n'"${ZIP_OLD_PENDING%$'\n'}"
        fi
    fi
    die "$msg"
}

# Commit exactly this run's paths through the owned-staging helper: it stages
# only the untracked ones (the new bundles) and never a deletion, which commit
# -o records from the worktree, and it unstages what it staged on failure.
_zip_old_commit() {
    local tasks_archived="$1" plans_archived="$2" crc=0 p
    local -a eligible=()
    # One classification for the whole commit. If the index changes after it,
    # the commit fails closed: a named path the index no longer tracks and the
    # disk no longer holds makes the helper's add fail, so nothing is
    # committed; the HEAD check below backs this up.
    if ! _zip_old_classify_manifest; then
        _zip_old_fail "could not read the git index for this run's files"
    fi
    if (( ${#ZIP_OLD_RACING[@]} )); then
        _zip_old_fail "the git index changed during this run: a file this run removed is now deleted in the index but still in HEAD, so this run's commit could not record its removal"
    fi
    eligible=("${ZIP_OLD_ELIGIBLE[@]}")
    _archive_writer_hook before_commit
    local commit_msg="ait: Archive old files to numbered bundles

Tasks archived: $tasks_archived
Plans archived: $plans_archived"
    if (( ${#eligible[@]} == 0 )); then
        warn "Nothing to commit (no changes detected)"
        return 0
    fi
    ZIP_OLD_COMMIT_ATTEMPTED=true
    ait_commit_paths_staging_untracked "$commit_msg" "${eligible[@]}" || crc=$?
    if [[ "$crc" -eq 2 ]]; then
        warn "Nothing to commit (no changes detected)"
        return 0
    elif [[ "$crc" -ne 0 ]]; then
        ZIP_OLD_COMMIT_WEDGE="$(ait_data_inprogress_state 2>/dev/null || true)"
        ait_unstage_staged_by_us
        _zip_old_fail "the bundle commit failed"
    fi
    ZIP_OLD_COMMIT_SHA=$(task_git rev-parse HEAD)
    _archive_writer_hook after_commit
    local head_blob disk_blob
    for p in "${ZIP_OLD_PUBLISHED[@]}"; do
        head_blob=$(task_git rev-parse --verify --quiet "HEAD:$p" 2>/dev/null || true)
        # hash-object is not on task_git's read-only list; the guard-free
        # runner targets the same repository.
        disk_blob=$(_ait_data_git hash-object -- "$p" 2>/dev/null || true)
        if [[ -z "$head_blob" || "$head_blob" != "$disk_blob" ]]; then
            _zip_old_fail --after-commit "HEAD does not match the published file: $p"
        fi
    done
    # Every removed path, not only the ones the commit named: a path HEAD still
    # holds is a record the commit failed to replace.
    for p in "${ZIP_OLD_REMOVED[@]}"; do
        [[ -e "$p" ]] && continue
        if task_git rev-parse --verify --quiet "HEAD:$p" >/dev/null 2>&1; then
            _zip_old_fail --after-commit "HEAD still holds a removed path: $p"
        fi
    done
}

# --- Main ---

main() {
    # Check for subcommands before the default archive flow
    if [[ $# -ge 1 && "$1" == "unpack" ]]; then
        shift
        if [[ $# -lt 1 ]]; then
            die "unpack requires a task number argument"
        fi
        local num="$1"
        # Strip optional t/p prefix
        num="${num#t}"
        num="${num#p}"
        if [[ ! "$num" =~ ^[0-9]+$ ]]; then
            die "Invalid task number: '$1' (expected a number like 42 or t42)"
        fi
        # unpack writes task/plan files back out of a bundle, so it is guarded
        # too (t1725_2).
        assert_task_data_writable
        _zip_old_take_lock "zip-old unpack"
        local urc=0
        cmd_unpack "$num" || urc=$?
        exit "$urc"
    fi

    parse_args "$@"

    if $DRY_RUN; then
        info "=== DRY RUN MODE ==="
    fi

    # --dry-run only previews (it exits before every mutation below), so it stays
    # usable on a wedged worktree; a real bundling run does not (t1725_2).
    $DRY_RUN || assert_task_data_writable

    # Every write run holds the archive writer lock from before its first read
    # until after its commit. A dry run writes nothing and takes none.
    $DRY_RUN || _zip_old_take_lock "zip-old"

    # Compute sets for selection rules
    ACTIVE_PARENTS=$(get_active_parent_numbers)
    DEPENDENCY_IDS=$(get_dependency_task_ids)
    verbose "Active parents:${ACTIVE_PARENTS:- (none)}"
    verbose "Dependency IDs:${DEPENDENCY_IDS:- (none)}"

    # Collect task files to archive
    verbose "Scanning $TASK_ARCHIVED_DIR..."
    collect_files_to_archive "$TASK_ARCHIVED_DIR" "t"
    local task_files="$_COLLECT_RESULT"

    # Collect plan files to archive
    verbose "Scanning $PLAN_ARCHIVED_DIR..."
    collect_files_to_archive "$PLAN_ARCHIVED_DIR" "p"
    local plan_files="$_COLLECT_RESULT"

    # Hold back the loose files no bundle may take (misplaced children, ids
    # with several loose files) before the preview, the preflight and the
    # writes, so all three see the same set.
    _zip_old_filter_loose "$task_files" "$TASK_ARCHIVED_DIR" "$(_zip_old_all_loose "$TASK_ARCHIVED_DIR" t)"
    task_files="${_ZIP_OLD_KEEP%$'\n'}"
    _zip_old_filter_loose "$plan_files" "$PLAN_ARCHIVED_DIR" "$(_zip_old_all_loose "$PLAN_ARCHIVED_DIR" p)"
    plan_files="${_ZIP_OLD_KEEP%$'\n'}"

    # Count files to archive
    local task_count=0
    local plan_count=0
    [[ -n "$task_files" ]] && task_count=$(echo "$task_files" | wc -l | tr -d ' ')
    [[ -n "$plan_files" ]] && plan_count=$(echo "$plan_files" | wc -l | tr -d ' ')

    # Check if anything to do
    if [[ $task_count -eq 0 && $plan_count -eq 0 ]]; then
        info "No files to archive. All archived files are still relevant to active work (or directories are empty)."
        exit 0
    fi

    # Deduplicate skipped lists for display
    local unique_active_parents
    unique_active_parents=$(echo "$SKIPPED_ACTIVE_PARENTS" | tr ' ' '\n' | sort -un | grep -v '^$' | tr '\n' ' ' | sed 's/^ *//;s/ *$//' || true)
    local unique_deps
    unique_deps=$(echo "$SKIPPED_DEPS" | tr ' ' '\n' | sort -u | grep -v '^$' | tr '\n' ' ' | sed 's/^ *//;s/ *$//' || true)

    # --- Dry run ---
    if $DRY_RUN; then
        # Show bundle grouping
        _show_dry_run_bundles "$task_files" "$TASK_ARCHIVED_DIR" "t" "Tasks"
        _show_dry_run_bundles "$plan_files" "$PLAN_ARCHIVED_DIR" "p" "Plans"
        # Show skipped
        if [[ -n "$unique_active_parents" || -n "$unique_deps" ]]; then
            echo ""
            info "Skipped (still relevant):"
            [[ -n "$unique_active_parents" ]] && echo "  Active parents: $unique_active_parents"
            [[ -n "$unique_deps" ]] && echo "  Dependencies: $unique_deps"
        fi
        exit 0
    fi

    _zip_old_preflight "$task_files" "$plan_files"

    # --- Archive ---
    # Direct calls, never $( ): the bundle writers publish, and only the lock
    # holder process may.
    local tasks_archived=0
    local plans_archived=0
    if [[ $task_count -gt 0 ]]; then
        info "Archiving $task_count task file(s) to numbered bundles..."
        archive_files "$task_files" "$TASK_ARCHIVED_DIR" "t" || _zip_old_fail "bundle write failed"
        tasks_archived="$_AIT_ARCHIVE_FILES_COUNT"
    fi
    if [[ $plan_count -gt 0 ]]; then
        info "Archiving $plan_count plan file(s) to numbered bundles..."
        archive_files "$plan_files" "$PLAN_ARCHIVED_DIR" "p" || _zip_old_fail "bundle write failed"
        plans_archived="$_AIT_ARCHIVE_FILES_COUNT"
    fi

    # --- Git commit ---
    if ! $NO_COMMIT; then
        verbose "Committing changes to git..."
        _zip_old_commit "$tasks_archived" "$plans_archived"
    else
        info "Skipping git commit (--no-commit)"
    fi
    archive_writer_lock_release

    # --- Summary ---
    echo ""
    success "=== Archive Complete ==="
    echo ""
    echo "Task files archived: $tasks_archived"
    echo "Plan files archived: $plans_archived"
    local bak
    for bak in "${ZIP_OLD_BACKUPS[@]}"; do
        echo "Corrupted bundle's original bytes kept (not committed): $bak"
    done

    if [[ -n "$unique_active_parents" || -n "$unique_deps" ]]; then
        echo ""
        echo "Skipped (still relevant):"
        [[ -n "$unique_active_parents" ]] && echo "  Active parents: $unique_active_parents"
        [[ -n "$unique_deps" ]] && echo "  Dependencies: $unique_deps"
    fi
}

main "$@"
