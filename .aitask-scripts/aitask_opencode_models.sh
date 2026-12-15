#!/usr/bin/env bash
# aitask_opencode_models.sh - Discover OpenCode models via CLI and update model config
#
# Discovers the models of the connected providers and updates
# aitasks/metadata/models_opencode.json. The discovery command depends on the
# installed OpenCode major version (`opencode --version`):
#   2.x and later: `opencode api model.list` — the server's model list, scoped to
#                  this project with location[directory]=$PWD
#   1.x:           `opencode models --verbose`
#
# Usage (there is no `ait` subcommand for this script; the
# /aitask-refresh-code-models skill runs it the same way):
#   bash .aitask-scripts/aitask_opencode_models.sh              # Discover and update model config
#   bash .aitask-scripts/aitask_opencode_models.sh --dry-run    # Show what would change without writing
#   bash .aitask-scripts/aitask_opencode_models.sh --list       # List discovered model names
#   bash .aitask-scripts/aitask_opencode_models.sh --sync-seed  # Also update seed/models_opencode.json
#
# Reviewed refresh (discover once, review, publish exactly what was reviewed):
#   ... --dump-discovery <file>                                       # capture the discovered rows
#   ... --from-discovery <file> --dry-run [--sync-seed] --write-receipt <receipt>   # preview
#   ... --from-discovery <file> --receipt <receipt> [--sync-seed]      # publish
# The receipt binds the discovery file, the registry before/after and (with
# --sync-seed) the seed before/after; the publish refuses when any differs.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/terminal_compat.sh
source "$SCRIPT_DIR/lib/terminal_compat.sh"
# shellcheck source=lib/atomic_write.sh
source "$SCRIPT_DIR/lib/atomic_write.sh"
# shellcheck source=lib/registry_cas.sh
source "$SCRIPT_DIR/lib/registry_cas.sh"
# shellcheck source=lib/python_resolve.sh
source "$SCRIPT_DIR/lib/python_resolve.sh"
# shellcheck source=lib/artifact_utils.sh
source "$SCRIPT_DIR/lib/artifact_utils.sh"

# --- Constants ---
METADATA_DIR="${TASK_DIR:-aitasks}/metadata"
METADATA_FILE="$METADATA_DIR/models_opencode.json"
SEED_FILE="seed/models_opencode.json"
# Attempts at the compare-and-swap write before giving up (see registry_cas.sh)
MAX_SWAP_ATTEMPTS=5

# --- Flags ---
DRY_RUN=false
LIST_ONLY=false
SYNC_SEED=false
DUMP_DISCOVERY=""
FROM_DISCOVERY=""
WRITE_RECEIPT=""
RECEIPT=""

usage() {
    echo "Usage: bash .aitask-scripts/aitask_opencode_models.sh [--dry-run] [--list] [--sync-seed]"
    echo "       [--dump-discovery <file> | --from-discovery <file> [--write-receipt <file> | --receipt <file>]]"
    echo ""
    echo "Discover OpenCode models via CLI and update model config."
    echo ""
    echo "Options:"
    echo "  --dry-run                 Show what would change, field by field, without writing"
    echo "  --list                    List discovered model names only"
    echo "  --sync-seed               Also update seed/models_opencode.json"
    echo "  --dump-discovery <file>   Write the discovered rows to <file> and stop (nothing else is written)"
    echo "  --from-discovery <file>   Use the rows in <file> (from --dump-discovery) instead of calling opencode"
    echo "  --write-receipt <file>    With --dry-run --from-discovery: record what the preview showed"
    echo "  --receipt <file>          With --from-discovery: publish only what that receipt's preview showed"
    echo "  -h, --help                Show this help"
}

# need_value <option> <value...> — the option's argument, or die.
need_value() {
    [[ $# -ge 2 && -n "$2" ]] || die "$1 needs a file argument"
}

# --- Argument parsing ---
while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run)  DRY_RUN=true; shift ;;
        --list)     LIST_ONLY=true; shift ;;
        --sync-seed) SYNC_SEED=true; shift ;;
        --dump-discovery) need_value "$@"; DUMP_DISCOVERY="$2"; shift 2 ;;
        --from-discovery) need_value "$@"; FROM_DISCOVERY="$2"; shift 2 ;;
        --write-receipt)  need_value "$@"; WRITE_RECEIPT="$2"; shift 2 ;;
        --receipt)        need_value "$@"; RECEIPT="$2"; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) die "Unknown option: $1" ;;
    esac
done

# --- Option combinations ---
if [[ -n "$DUMP_DISCOVERY" ]]; then
    if [[ -n "$FROM_DISCOVERY" || -n "$WRITE_RECEIPT" || -n "$RECEIPT" \
          || "$LIST_ONLY" == "true" || "$DRY_RUN" == "true" || "$SYNC_SEED" == "true" ]]; then
        die "--dump-discovery only captures the discovered rows; it cannot be combined with other options"
    fi
fi
if [[ -n "$WRITE_RECEIPT" && "$DRY_RUN" != "true" ]]; then
    die "--write-receipt records a preview: it needs --dry-run"
fi
if [[ -n "$RECEIPT" && "$DRY_RUN" == "true" ]]; then
    die "--receipt publishes a reviewed preview: it cannot be combined with --dry-run"
fi
if [[ -n "$WRITE_RECEIPT" && -n "$RECEIPT" ]]; then
    die "--write-receipt and --receipt cannot be combined"
fi
if [[ ( -n "$WRITE_RECEIPT" || -n "$RECEIPT" ) && -z "$FROM_DISCOVERY" ]]; then
    die "A receipt binds a captured discovery: --write-receipt and --receipt need --from-discovery"
fi
if [[ -n "$RECEIPT" && "$LIST_ONLY" == "true" ]]; then
    die "--receipt cannot be combined with --list"
fi

# --- Output paths never alias a managed file ---
# --write-receipt and --dump-discovery write wherever they are told. An output
# path is refused when it is, or resolves to, the registry, the seed or (for the
# receipt) the discovery file being read: the same file by inode (-ef: a hard
# link, or a symlink's target), the same path once the directory part is
# resolved (a relative or ".." spelling, a symlinked directory), or a symlink /
# directory itself. The check runs twice: before anything runs (so a bad path
# costs nothing), and again as the output writer's last-moment check, after the
# output is staged and immediately before its rename (write_output) — a path
# replaced while discovery or the preview ran is caught there. Like every
# check-then-rename here it is optimistic; the writer's rename never writes
# through a link, so a link swapped in after the last check is replaced, not
# followed.

# canon_path <path> — <path> with its directory part resolved physically; fails
# when that directory does not exist.
canon_path() {
    local dir base
    dir="$(dirname -- "$1")"
    base="$(basename -- "$1")"
    dir="$(cd -- "$dir" 2>/dev/null && pwd -P)" || return 1
    printf '%s/%s\n' "$dir" "$base"
}

# output_alias_check <output> <protected>... — 0 when <output> aliases none of
# the <protected> paths (empty entries are skipped); otherwise 1, with the
# reason in ALIAS_REASON. Runs in this shell (never inside $( )).
ALIAS_REASON=""
output_alias_check() {
    local out="$1" prot out_canon prot_canon
    shift
    ALIAS_REASON=""
    if [[ -L "$out" ]]; then
        ALIAS_REASON="$out is a symbolic link; give a regular file path"
        return 1
    fi
    if [[ -d "$out" ]]; then
        ALIAS_REASON="$out is a directory; give a file path"
        return 1
    fi
    if ! out_canon="$(canon_path "$out")"; then
        ALIAS_REASON="the directory of $out does not exist"
        return 1
    fi
    for prot in "$@"; do
        [[ -n "$prot" ]] || continue
        if [[ -e "$out" && -e "$prot" && "$out" -ef "$prot" ]]; then
            ALIAS_REASON="$out is the same file as $prot; write it somewhere else"
            return 1
        fi
        prot_canon="$(canon_path "$prot")" || continue
        if [[ "$out_canon" == "$prot_canon" ]]; then
            ALIAS_REASON="$out is the same path as $prot; write it somewhere else"
            return 1
        fi
    done
    return 0
}

# refuse_output_alias <option> <output> <protected>... — die on an alias.
refuse_output_alias() {
    local opt="$1"
    shift
    output_alias_check "$@" || die "$opt: $ALIAS_REASON. Nothing was written."
}

# write_output <option> <output> <content> <protected>... — publish <content>
# (plus a newline) at <output> through the atomic no-follow writer. The
# destination is resolved ONCE, physically (OUTPUT_PHYS), and checked; the
# writer stages beside it and renames to it. The writer's last-moment check
# (output_publish_check) validates the exact pathname the rename uses
# (AIT_ATOMIC_DEST, atomic_write.sh): it must be OUTPUT_PHYS, still resolve to
# itself (no directory on it became a link), and alias no protected path.
OUTPUT_PHYS=""
write_output() {
    local opt="$1" out="$2" content="$3" rc=0
    shift 3
    OUTPUT_PHYS="$(canon_path "$out")" \
        || die "$opt: the directory of $out does not exist. Nothing was written."
    output_alias_check "$OUTPUT_PHYS" "$@" \
        || die "$opt: $ALIAS_REASON (the path changed while this run was working). Nothing was written."
    AIT_ATOMIC_DEST=""
    ait_atomic_write_text_nofollow_if "$OUTPUT_PHYS" "$content" output_publish_check "$@" || rc=$?
    case "$rc" in
        0) return 0 ;;
        3) die "$opt: $ALIAS_REASON (the path changed while this run was working). Nothing was written to it." ;;
        *) die "$opt: failed to write $out" ;;
    esac
}

# output_publish_check <protected>... — the writer's last-moment check on the
# pathname its rename uses. Optimistic like every check-then-rename here.
output_publish_check() {
    local dest="${AIT_ATOMIC_DEST:-}" now
    if [[ -z "$dest" || "$dest" != "$OUTPUT_PHYS" ]]; then
        ALIAS_REASON="the destination resolved to ${dest:-an unknown path}, not $OUTPUT_PHYS"
        return 1
    fi
    if ! now="$(canon_path "$dest")" || [[ "$now" != "$dest" ]]; then
        ALIAS_REASON="a directory on $dest changed (it now resolves to ${now:-nothing})"
        return 1
    fi
    output_alias_check "$dest" "$@"
}

# A reviewed seed write needs the seed directory: a receipt never promises a
# seed it cannot write, and a publish never starts one it cannot finish.
if [[ ( -n "$WRITE_RECEIPT" || -n "$RECEIPT" ) && "$SYNC_SEED" == "true" && ! -d "seed" ]]; then
    die "--sync-seed: the seed/ directory does not exist here, so a reviewed seed write is impossible; preview and publish without --sync-seed. Nothing was written."
fi

if [[ -n "$WRITE_RECEIPT" ]]; then
    refuse_output_alias --write-receipt "$WRITE_RECEIPT" "$METADATA_FILE" "$SEED_FILE" "$FROM_DISCOVERY"
fi
if [[ -n "$DUMP_DISCOVERY" ]]; then
    refuse_output_alias --dump-discovery "$DUMP_DISCOVERY" "$METADATA_FILE" "$SEED_FILE"
fi

# --- Check prerequisites ---
if ! command -v jq &>/dev/null; then
    die "jq is required but not found"
fi

if [[ -z "$FROM_DISCOVERY" ]] && ! command -v opencode &>/dev/null; then
    die "opencode binary not found. Install OpenCode first: https://opencode.ai"
fi

# --- Private temporary files ---
# Every temp this run creates is listed here and removed on exit. Hashes are
# always taken from a private copy, so the bytes hashed are the bytes used.
# Templates start with ait_opencode_ (never aitask_opencode_seed_, which names
# the seed staging temp).
TMP_FILES=()
cleanup_tmp() {
    if (( ${#TMP_FILES[@]} > 0 )); then
        rm -f -- "${TMP_FILES[@]}"
    fi
}
trap cleanup_tmp EXIT

# new_tmp <var> <tag> — create a private temp file and store its path in <var>.
# Must run in this shell (never inside $( )), or the cleanup list loses it.
new_tmp() {
    local _path
    _path="$(mktemp "${TMPDIR:-/tmp}/ait_opencode_$2.XXXXXX")" \
        || die "Failed to create a temporary file"
    TMP_FILES+=("$_path")
    printf -v "$1" '%s' "$_path"
}

# One scratch file for hashing in-memory text (see sha_text).
HASH_TMP=""
new_tmp HASH_TMP hash

# sha_text <text> — the hash of printf '%s\n' <text>: the bytes the registry
# swap (ait_cas_rewrite of render_refresh's printf '%s\n') and the seed writer
# (atomic_write.sh, printf '%s\n') publish. Prints sha256:<hex>; fails (never
# dies in this shell) when hashing fails.
sha_text() {
    printf '%s\n' "$1" > "$HASH_TMP" || return 1
    artifact_sha256 "$HASH_TMP"
}

# sha_path_copy <path> <scratch> — the hash of <path> taken from a private copy
# in <scratch>, or `absent` when <path> does not exist. Fails when the copy
# cannot be made.
sha_path_copy() {
    if [[ ! -e "$1" ]]; then
        echo "absent"
        return 0
    fi
    cp -- "$1" "$2" 2>/dev/null || return 1
    artifact_sha256 "$2"
}

# --- Name derivation (the one definition) ---
# opencode/claude-opus-4-6 → opencode_claude_opus_4_6
# openai/gpt-5.3-codex     → openai_gpt_5_3_codex
#
# provider = the text before the first '/', raw = the text after it (both are
# the whole id when it has no '/'), and every '-' and '.' in raw becomes '_'.
# All providers get their own explicit prefix so runtime/model attribution stays
# aligned with the provider-qualified cli_id.
#
# Not injective: '-', '.' and '_' all become '_', so opencode/foo-bar,
# opencode/foo.bar and opencode/foo_bar derive the same name. Rows (and the
# aitask-stats history) are keyed by name, so the row-identity guard below
# (collision_guard_message) refuses any run where that would merge two models.
# shellcheck disable=SC2016  # a jq program: $p / $pr are jq variables
JQ_DERIVE_NAME='
def derive_name:
    split("/") as $p
    | (if ($p | length) == 1 then [$p[0], $p[0]] else [$p[0], ($p[1:] | join("/"))] end) as $pr
    | "\($pr[0])_\($pr[1] | gsub("[-.]"; "_"))";
'

# build_rows — read a JSON array of discovery records {cli_id, name, context}
# (name: string or null; context: number or null) on stdin and print the
# registry rows. Fields stay JSON values from the parser to the registry, so an
# empty name or one holding a tab, newline or backslash survives exactly.
build_rows() {
    jq -c "$JQ_DERIVE_NAME"'
        map(
            .cli_id as $id
            | ($id | split("/") | .[0]) as $provider
            | (.name // "") as $display
            | {
                "name": ($id | derive_name),
                "cli_id": $id,
                "notes": (if .context == null
                          then "\($display) (\($provider) provider)"
                          else "\($display) (\(.context / 1000 | floor)k context, \($provider) provider)"
                          end),
                "status": "active",
                "verified": {"pick": 0, "explain": 0, "batch-review": 0, "work-report": 0, "trail": 0}
              })'
}

# --- Discover models ---

# opencode_major_version — the major number of `opencode --version` (prints
# `opencode v2.5.1` on 2.x, a bare `1.14.0` on 1.x). Dies when the output names
# no version: the discovery command depends on it.
opencode_major_version() {
    local out=""
    out="$(opencode --version </dev/null 2>/dev/null)" || out=""
    if [[ "$out" =~ ([0-9]+)\.[0-9]+\.[0-9]+ ]]; then
        echo "${BASH_REMATCH[1]}"
        return 0
    fi
    die "Could not read the OpenCode version from 'opencode --version', so the discovery command cannot be chosen. Nothing was written."
}

# discover_models_api <major> — OpenCode 2.x: the server's model list for this
# project. Prints the discovery records. The raw response carries account
# headers, so it is never printed, and no error message includes it.
discover_models_api() {
    local major="$1" raw=""
    raw="$(opencode api model.list --param "location[directory]=$PWD" </dev/null 2>/dev/null)" \
        || die "Failed to run 'opencode api model.list' (OpenCode ${major}.x) — run it by hand to see the error. Nothing was written."
    [[ -n "${raw//[[:space:]]/}" ]] \
        || die "'opencode api model.list' printed nothing. Nothing was written."
    jq -s -c '
        if length != 1 then error("expected one JSON document") else .[0] end
        | if (type == "object" and (.data | type) == "array") then .data else error("no data array") end
        | map(
            if type == "object"
               and (.providerID | type) == "string" and (.providerID | length) > 0
               and (.id | type) == "string" and (.id | length) > 0
            then {
                cli_id: "\(.providerID)/\(.id)",
                name: (try (.name | if . == null or . == false then null else tostring end) catch null),
                context: (try (.limit.context | if type == "number" then . else null end) catch null)
            }
            else error("entry without providerID/id") end)
    ' <<< "$raw" 2>/dev/null \
        || die "Unexpected 'opencode api model.list' output (not one JSON object with a data array, or an entry without providerID/id). Nothing was written."
}

# legacy_record <cli_id> <json_block> — one discovery record from a
# `--verbose` block. name and context are extracted independently, so a
# malformed one never drops the other; a block that is not JSON at all keeps
# the id with no metadata.
legacy_record() {
    jq -c --arg id "$1" '{
        cli_id: $id,
        name: (try (.name | if . == null or . == false then null else tostring end) catch null),
        context: (try (.limit.context
                       | if type == "number" then .
                         elif type == "string" then (tonumber? // null)
                         else null end) catch null)
    }' <<< "$2" 2>/dev/null \
        || jq -cn --arg id "$1" '{cli_id: $id, name: null, context: null}'
}

# discover_models_legacy — OpenCode 1.x: parse `opencode models --verbose`
# (an id line, then that model's JSON block). Prints the discovery records.
discover_models_legacy() {
    local verbose_output
    verbose_output=$(opencode models --verbose 2>/dev/null) || die "Failed to run 'opencode models --verbose'"

    local current_cli_id=""
    local json_block=""
    local in_json=false
    local records=""

    while IFS= read -r line; do
        # Model ID line: starts with a provider prefix (e.g., opencode/ or openai/)
        if [[ "$line" =~ ^[a-zA-Z]+/ ]] && [[ "$in_json" == "false" ]]; then
            # Record the previous model if we have one
            if [[ -n "$current_cli_id" ]] && [[ -n "$json_block" ]]; then
                records+="$(legacy_record "$current_cli_id" "$json_block")"$'\n'
            fi
            current_cli_id="$line"
            json_block=""
            in_json=false
            continue
        fi

        # Start of JSON block
        if [[ "$line" == "{" ]] && [[ -n "$current_cli_id" ]]; then
            in_json=true
            json_block="{"
            continue
        fi

        # End of JSON block
        if [[ "$line" == "}" ]] && [[ "$in_json" == "true" ]]; then
            json_block="${json_block}}"
            in_json=false
            continue
        fi

        # Accumulate JSON lines
        if [[ "$in_json" == "true" ]]; then
            json_block="${json_block}${line}"
        fi
    done <<< "$verbose_output"

    # Record the last model
    if [[ -n "$current_cli_id" ]] && [[ -n "$json_block" ]]; then
        records+="$(legacy_record "$current_cli_id" "$json_block")"$'\n'
    fi

    jq -s -c '.' <<< "$records"
}

# discover_models — the registry rows of the models OpenCode reports, through
# the discovery command of the installed major version.
discover_models() {
    local major records
    major="$(opencode_major_version)" || exit 1
    if (( major >= 2 )); then
        records="$(discover_models_api "$major")" || exit 1
    else
        records="$(discover_models_legacy)" || exit 1
    fi
    build_rows <<< "$records"
}

# load_discovery_file <file> — the rows of a --dump-discovery file. The file is
# copied once into a private temp; DISC_SHA is the hash of that copy, and the
# rows are parsed from that same copy, so the bytes checked against a receipt
# are the bytes used. Sets DISC_ROWS and DISC_SHA.
DISC_ROWS=""
DISC_SHA=""
load_discovery_file() {
    local file="$1" copy=""
    [[ -f "$file" ]] || die "--from-discovery: $file is not a file. Nothing was written."
    new_tmp copy disc
    cp -- "$file" "$copy" || die "--from-discovery: cannot read $file. Nothing was written."
    DISC_SHA="$(artifact_sha256 "$copy")" || die "--from-discovery: cannot hash $file. Nothing was written."
    jq -e -s "$JQ_DERIVE_NAME"'
        length == 1 and (.[0] | type == "array" and length > 0
            and all(.[]; type == "object"
                and (.name | type) == "string" and (.cli_id | type) == "string"
                and (.notes | type) == "string" and (.status | type) == "string"
                and (.verified | type) == "object"
                and .name == (.cli_id | derive_name)))
    ' "$copy" >/dev/null 2>&1 \
        || die "--from-discovery: $file is not a non-empty array of discovered rows (name, cli_id, notes, status, verified; each name derived from its cli_id). Nothing was written."
    DISC_ROWS="$(jq -c '.' "$copy")" || die "--from-discovery: cannot read $file. Nothing was written."
}

# --- Receipt ---
# key=value lines written by --write-receipt; every value is sha256:<hex>, or
# `absent` for a file that did not exist (registry_before, seed_before), or
# yes/no (sync_seed).
RCPT_DISCOVERY=""
RCPT_REGISTRY_BEFORE=""
RCPT_REGISTRY_AFTER=""
RCPT_SYNC_SEED=""
RCPT_SEED_BEFORE=""
RCPT_SEED_AFTER=""

load_receipt() {
    local file="$1" line key value seen=" "
    [[ -f "$file" ]] || die "--receipt: $file is not a file. Nothing was written."
    while IFS= read -r line || [[ -n "$line" ]]; do
        [[ -n "$line" ]] || continue
        [[ "$line" == *=* ]] || die "--receipt: malformed line in $file: $line. Nothing was written."
        key="${line%%=*}"
        value="${line#*=}"
        [[ "$seen" != *" $key "* ]] || die "--receipt: duplicate key '$key' in $file. Nothing was written."
        seen+="$key "
        case "$key" in
            discovery|registry_after|seed_after)
                artifact_validate_hash "$value" \
                    || die "--receipt: '$key' is not a sha256 hash in $file. Nothing was written." ;;
            registry_before|seed_before)
                [[ "$value" == absent ]] || artifact_validate_hash "$value" \
                    || die "--receipt: '$key' is not a sha256 hash in $file. Nothing was written." ;;
            sync_seed)
                [[ "$value" == yes || "$value" == no ]] \
                    || die "--receipt: 'sync_seed' must be yes or no in $file. Nothing was written." ;;
            *) die "--receipt: unknown key '$key' in $file. Nothing was written." ;;
        esac
        case "$key" in
            discovery)       RCPT_DISCOVERY="$value" ;;
            registry_before) RCPT_REGISTRY_BEFORE="$value" ;;
            registry_after)  RCPT_REGISTRY_AFTER="$value" ;;
            sync_seed)       RCPT_SYNC_SEED="$value" ;;
            seed_before)     RCPT_SEED_BEFORE="$value" ;;
            seed_after)      RCPT_SEED_AFTER="$value" ;;
        esac
    done < "$file"
    [[ -n "$RCPT_DISCOVERY" && -n "$RCPT_REGISTRY_BEFORE" && -n "$RCPT_REGISTRY_AFTER" && -n "$RCPT_SYNC_SEED" ]] \
        || die "--receipt: $file lacks discovery, registry_before, registry_after or sync_seed. Nothing was written."
    if [[ "$RCPT_SYNC_SEED" == yes ]]; then
        [[ -n "$RCPT_SEED_BEFORE" && -n "$RCPT_SEED_AFTER" ]] \
            || die "--receipt: $file records sync_seed=yes without seed_before and seed_after. Nothing was written."
    else
        [[ -z "$RCPT_SEED_BEFORE" && -z "$RCPT_SEED_AFTER" ]] \
            || die "--receipt: $file records seed hashes with sync_seed=no. Nothing was written."
    fi
    local want=no
    [[ "$SYNC_SEED" == "true" ]] && want=yes
    [[ "$RCPT_SYNC_SEED" == "$want" ]] \
        || die "--receipt: the preview ran with sync_seed=$RCPT_SYNC_SEED but this run has sync_seed=$want; publish with the same --sync-seed setting. Nothing was written."
}

# render_registry_text <merged> — the registry text this refresh publishes:
# 2-space indent, rows sorted by name. The one renderer for the dry-run
# receipt, the pre-write output check and render_refresh.
render_registry_text() {
    jq --indent 2 '.models |= sort_by(.name)' <<< "$1"
}

# field_report <label> <before_file> <after_json> — a field-level diff over the
# union of row names: [ADD] / [REMOVE] / [STATUS] / [NOTES] / [FIELD] lines and
# a [SAME] count, or "no <label> change". <before_file> may be "" (no file).
field_report() {
    local label="$1" before="$2" after="$3"
    local -a before_input=(--argjson bdoc '[{"models": []}]')
    if [[ -n "$before" && -f "$before" ]]; then
        before_input=(--slurpfile bdoc "$before")
    fi
    # A key's presence is compared as well as its value: jq reads a missing key
    # as null, so an explicit null and an absent key would otherwise look equal.
    # (absent) marks a missing key in the report.
    jq -r "${before_input[@]}" --arg label "$label" '
        def rows: (.models // []) | map({key: .name, value: .}) | from_entries;
        def differs($o; $w; $k): (($o | has($k)) != ($w | has($k))) or ($o[$k] != $w[$k]);
        def shown($x; $k): if ($x | has($k)) then ($x[$k] | tojson) else "(absent)" end;
        def plain($x; $k): if ($x | has($k)) then ($x[$k] | if type == "string" then . else tojson end) else "(absent)" end;
        ($bdoc[0] | rows) as $bm |
        (rows) as $am |
        (([$bm | keys[]] + [$am | keys[]]) | unique) as $names |
        [ $names[] as $n
          | if ($bm | has($n) | not) then
                ["  [ADD] \($n) (\($am[$n].cli_id)): \($am[$n].notes | tojson)"]
            elif ($am | has($n) | not) then
                ["  [REMOVE] \($n) (\($bm[$n].cli_id)): \($bm[$n].notes | tojson)"]
            else
                $bm[$n] as $o | $am[$n] as $w
                | (if differs($o; $w; "status") then ["  [STATUS] \($n): \(plain($o; "status")) -> \(plain($w; "status"))"] else [] end)
                  + (if differs($o; $w; "notes") then ["  [NOTES] \($n): \(shown($o; "notes")) -> \(shown($w; "notes"))"] else [] end)
                  + [ (($o | keys) + ($w | keys)) | unique | .[]
                      | select(. != "status" and . != "notes") as $k
                      | select(differs($o; $w; $k))
                      | "  [FIELD] \($n).\($k): \(shown($o; $k)) -> \(shown($w; $k))" ]
            end ] as $per |
        ($per | map(select(length > 0)) | add // []) as $changes |
        ($per | map(select(length == 0)) | length) as $same |
        if ($changes | length) == 0 then "  no \($label) change (\($same) rows)"
        else ($changes[], "  [SAME] \($same) rows unchanged") end
    ' <<< "$after"
}

# --- Merge with existing config ---
# Preserves every field discovery does not own (verified priors, ...) and marks
# disappeared models as unavailable. <existing_file> is the registry to merge
# from (the CAS snapshot on the write path), or "" / a missing path when there is
# none.
#
# Legacy usagestats / verifiedstats counters on an existing row are CARRIED, never
# added and never dropped: until the stats migration (t1912_5) has absorbed them
# into the aitask-stats branch they are the only copy, and dropping them here
# would lose them. New rows get none (the counters live on aitask-stats).
#
# Other registry writers (the migration's no-remote strip, ...) can rewrite the
# same file, so the write path merges from a byte snapshot and swaps the result
# in only if the registry still matches it (ait_cas_rewrite, lib/registry_cas.sh):
# a write landing while this runs makes the swap re-merge on the fresh content.
merge_with_existing() {
    local discovered="$1"
    local existing_file="$2"

    if [[ ! -f "$existing_file" ]]; then
        # No existing file — wrap discovered in models object
        jq '{"models": .}' <<< "$discovered"
        return
    fi

    local existing
    existing=$(cat "$existing_file")

    # Use jq to merge:
    # 1. For each discovered model, carry over every existing field discovery does not own
    # 2. For existing models not in discovered, mark as unavailable
    jq --argjson discovered "$discovered" '
        # Build lookups of discovered models by name and cli_id
        ($discovered | map({(.name): .}) | add // {}) as $disc_name_map |
        ($discovered | map({(.cli_id): .}) | add // {}) as $disc_cli_map |

        # Build lookups of existing models by name and cli_id
        (.models | map({(.name): .}) | add // {}) as $exist_name_map |
        (.models | map({(.cli_id): .}) | add // {}) as $exist_cli_map |

        # Discovered models: discovery owns name/cli_id/notes/status; every
        # other field on the existing row (verified, verifiedstats, usagestats,
        # ...) is written by other updaters and is carried over, even when the
        # stored model name changes but cli_id remains stable. Null fields fall
        # back to the discovered defaults.
        ($discovered | map(
            .name as $n |
            .cli_id as $id |
            ($exist_name_map[$n] // $exist_cli_map[$id]) as $existing |
            if $existing then
                . + ($existing
                     | del(.name, .cli_id, .notes, .status)
                     | with_entries(select(.value != null)))
            else
                .
            end
        )) as $updated_discovered |

        # Existing models not in discovered: mark as unavailable
        (.models | map(
            .name as $n |
            .cli_id as $id |
            if $disc_name_map[$n] or $disc_cli_map[$id] then
                empty
            else
                . + {"status": "unavailable"}
            end
        )) as $unavailable |

        # Combine: discovered (updated) + unavailable
        {"models": ($updated_discovered + $unavailable)}
    ' <<< "$existing"
}

# --- Main ---

if [[ -n "$RECEIPT" ]]; then
    load_receipt "$RECEIPT"
fi

if [[ -n "$FROM_DISCOVERY" ]]; then
    info "Reading the discovered OpenCode models from $FROM_DISCOVERY..."
    load_discovery_file "$FROM_DISCOVERY"
    discovered="$DISC_ROWS"
else
    info "Discovering OpenCode models..."
    discovered=$(discover_models)
fi

# Receipt check 1: the discovery file is the one the preview read.
if [[ -n "$RECEIPT" && "$DISC_SHA" != "$RCPT_DISCOVERY" ]]; then
    die "--receipt: the discovery file is not the one previewed ($FROM_DISCOVERY hashes to $DISC_SHA, the receipt records $RCPT_DISCOVERY). Nothing was written."
fi

model_count=$(jq 'length' <<< "$discovered")

# --- Empty-discovery guard (fails closed BEFORE any write) ---
# An empty discovery would mark every registry row unavailable. Nothing here
# can tell a provider-less setup from a listing that failed silently, so an
# empty discovery is never published; rows are edited by hand in the rare case
# that every provider really was disconnected.
if (( model_count == 0 )); then
    die "OpenCode reported no models (no connected provider, or the listing failed silently). Refusing to mark every row of $METADATA_FILE unavailable. Nothing was written."
fi
info "Found $model_count models from connected providers"

# --- Dump mode ---
if [[ -n "$DUMP_DISCOVERY" ]]; then
    dump_text="$(jq --indent 2 '.' <<< "$discovered")" || die "Failed to render $DUMP_DISCOVERY"
    write_output --dump-discovery "$DUMP_DISCOVERY" "$dump_text" "$METADATA_FILE" "$SEED_FILE"
    success "Wrote $model_count discovered models to $DUMP_DISCOVERY (nothing else was written)"
    exit 0
fi

# --- List mode ---
if [[ "$LIST_ONLY" == "true" ]]; then
    jq -r '.[].name' <<< "$discovered" | sort
    exit 0
fi

# --- Reserved-name guard (fails closed BEFORE any write) ---
# Names starting with this prefix are reserved for agent-string fallbacks of
# unregistered models (aitask_resolve_detected_agent.sh). derive_name
# copies the provider verbatim, so a provider literally named "unregistered"
# would derive one. Renaming cannot escape it (any in-grammar rename is some
# other provider's derived name) and skipping/deleting would lose models and
# their verified stats, so refuse the whole run and leave the registry intact.
RESERVED_FALLBACK_PREFIX="unregistered_"

# reserved_guard_message <registry_file> — print the refusal message when the
# discovered set or <registry_file>'s rows carry a reserved name; print nothing
# when both are clean. <registry_file> may be "" (no registry yet).
reserved_guard_message() {
    local registry_file="$1"
    local reserved_discovered reserved_existing="" msg
    reserved_discovered=$(jq -r --arg p "$RESERVED_FALLBACK_PREFIX" \
        '.[] | select(.name | startswith($p)) | "  \(.name) (\(.cli_id))"' <<< "$discovered") || return 1
    if [[ -n "$registry_file" && -f "$registry_file" ]]; then
        reserved_existing=$(jq -r --arg p "$RESERVED_FALLBACK_PREFIX" \
            '.models[] | select(.name | startswith($p)) | "  \(.name) (\(.cli_id))"' "$registry_file") || return 1
    fi
    if [[ -z "$reserved_discovered" && -z "$reserved_existing" ]]; then
        return 0
    fi
    msg="Refusing to update $METADATA_FILE: model names starting with '${RESERVED_FALLBACK_PREFIX}' are reserved for agent-string fallbacks of unregistered models (see aitask_resolve_detected_agent.sh). Nothing was written."
    if [[ -n "$reserved_discovered" ]]; then
        # Editing the registry cannot fix these: the name is re-derived from
        # the provider id on every discovery run.
        msg+="
Discovered models whose provider id derives a reserved name:
$reserved_discovered
  Fix: the name comes from the OpenCode provider id, so editing $METADATA_FILE does not help. Rename that provider in your OpenCode configuration (a custom provider's id in opencode.json) or disconnect it, so no model id starts with 'unregistered/', then re-run."
    fi
    if [[ -n "$reserved_existing" ]]; then
        msg+="
Existing rows in $METADATA_FILE with a reserved name:
$reserved_existing
  Fix: rename or remove each listed row by hand, carrying its verified and verifiedstats over to the new name. If its cli_id is still discovered, fix the provider id first (see above), or the next run derives the reserved name again."
    fi
    printf '%s\n' "$msg"
}

# --- Row-identity guard (fails closed BEFORE any write) ---
# merge_with_existing selects rows through name -> row and cli_id -> row maps
# built with `add`, which silently keep the LAST row of a repeated key, and the
# usage/verification history on the aitask-stats branch (lib/model_stats_store.py)
# is keyed by model name too. So the merge is only sound when every name and
# every cli_id names one model. Refuse when:
#   (a) a name repeats in the discovered set (derive_name is not
#       injective: opencode/foo-bar and opencode/foo.bar both derive
#       opencode_foo_bar);
#   (b) a name repeats in the registry (even with one cli_id — the rows can hold
#       different verified values);
#   (c) a name is on both sides with different cli_ids (the discovered model
#       would take over the registry row's name and its aitask-stats history);
#   (d) a cli_id repeats in the registry under different names (the merge keeps
#       one row and drops the other).
# One matching row per side, and the cli_id-keyed rename (registry
# legacy_name/<id> -> discovered derived_name/<id>), break none of these: that
# rename is the one case this refresh moves the aitask-stats history for itself
# (move_stats_history below, before the registry swap).
# The advice never says to rename by hand: renaming or removing a row does not
# move the aitask-stats history recorded under its name.

# collision_guard_message <registry_file> — print the refusal message when any
# of (a)-(d) holds; print nothing when clean. <registry_file> may be "" (no
# registry yet). Returns 1 only when jq fails.
collision_guard_message() {
    local registry_file="$1"
    # The registry goes in as a jq file input, never as an argv string: a large
    # registry (thousands of unavailable rows) would exceed the per-argument
    # limit and fail with "Argument list too long". No registry yet is an
    # explicit empty document.
    local -a reg_input=(--argjson regdoc '[{"models": []}]')
    if [[ -n "$registry_file" && -f "$registry_file" ]]; then
        reg_input=(--slurpfile regdoc "$registry_file")
    fi
    jq -r "${reg_input[@]}" --arg file "$METADATA_FILE" '
        ($regdoc[0].models // [] | map({name, cli_id})) as $reg |
        def dups(f): group_by(f) | map(select(length > 1));
        def by_name: "  \(.[0].name): " + (map("\(.cli_id) (\(.src))") | join(", "));
        def by_cli: "  \(.[0].cli_id): " + (map("\(.name) (\(.src))") | join(", "));
        (map({name, cli_id, src: "discovered"})) as $d |
        ($reg | map(. + {src: "registry"})) as $r |
        ($d | dups(.name)) as $a |
        ($r | dups(.name)) as $b |
        ([$d[], $r[]] | group_by(.name)
            | map(select(length == 2
                         and (map(.src) | unique | length) == 2
                         and (map(.cli_id) | unique | length) == 2))) as $c |
        ($r | dups(.cli_id)) as $x |
        if ($a + $b + $c + $x | length) == 0 then empty else
            ["Refusing to update \($file): its rows (and the usage/verification history on the aitask-stats branch) are keyed by model name, and these models would be merged into one. Nothing was written."]
            + (if ($a | length) > 0 then
                ["Discovered models that derive the same name:"]
                + ($a | map(by_name))
                + ["  Fix: the name is derived from the cli_id (with every - and . replaced by _), so the naming scheme cannot tell these apart and editing \($file) cannot fix it. Disconnect one of them in OpenCode and report the collision."]
               else [] end)
            + (if ($c | length) > 0 then
                ["Discovered models that would take over the name of a registry row:"]
                + ($c | map(by_name))
                + ["  Fix: if the discovered cli_id is the same model under a new id, change the cli_id of that registry row to it and keep its name, so the history recorded under the name stays with the model it belongs to. Otherwise leave the row as it is: renaming or removing it would not move that history, and the discovered model would inherit it. A different model cannot be registered under this name."]
               else [] end)
            + (if ($b | length) + ($x | length) > 0 then
                ["Duplicate rows in \($file):"]
                + ($b | map(by_name))
                + ($x | map(by_cli))
                + ["  Fix: leave these rows in place. Each may carry its own verified values and legacy counters, and each name may have its own usage/verification history on the aitask-stats branch; this refresh cannot tell which is right. Do not delete either one until you have reconciled their metadata and any separate history by hand. The refresh changes nothing until then."]
               else [] end)
            | join("\n")
        end
    ' <<< "$discovered"
}

# --- Registry snapshot ---
# Every preflight decision (both guards, the pre-write merge and dry-run, and
# the history renames) reads ONE copy of the registry, so the rename tuples the
# history moves act on come from exactly the rows the guards checked. Writers
# replace the file by rename, so the copy is one consistent version. Before each
# history move the live file must still equal it (move_stats_history), and the
# swap re-runs every check on its own snapshot (render_refresh).
REG_SNAPSHOT=""
if [[ -e "$METADATA_FILE" ]]; then
    new_tmp REG_SNAPSHOT registry
    cp -- "$METADATA_FILE" "$REG_SNAPSHOT" || die "Failed to read $METADATA_FILE"
fi

# snapshot_sha — the hash of REG_SNAPSHOT, or `absent` when there is no registry.
snapshot_sha() {
    if [[ -n "$REG_SNAPSHOT" ]]; then
        artifact_sha256 "$REG_SNAPSHOT"
    else
        echo "absent"
    fi
}

# Receipt check 2 (early refusal): the registry is the one the preview read.
# Runs before the guards and before any aitask-stats history move.
if [[ -n "$RECEIPT" ]]; then
    reg_before_sha="$(snapshot_sha)" || die "Failed to hash $METADATA_FILE"
    if [[ "$reg_before_sha" != "$RCPT_REGISTRY_BEFORE" ]]; then
        die "--receipt: $METADATA_FILE changed since the preview (the receipt records $RCPT_REGISTRY_BEFORE, it now hashes to $reg_before_sha). Nothing was written (no history was moved); re-run the preview."
    fi
fi

reserved_msg="$(reserved_guard_message "$REG_SNAPSHOT")" || die "Failed to read $METADATA_FILE"
if [[ -n "$reserved_msg" ]]; then
    die "$reserved_msg"
fi
collision_msg="$(collision_guard_message "$REG_SNAPSHOT")" || die "Failed to read $METADATA_FILE"
if [[ -n "$collision_msg" ]]; then
    die "$collision_msg"
fi

# --- Stats history of renamed rows (t2342) ---
# The cli_id-keyed rename in merge_with_existing (registry legacy_name/<id> ->
# discovered derived_name/<id>) moves the row's inline fields with it. Its
# usage/verification history lives on the aitask-stats branch, keyed by the
# model name, so it is moved too: `aitask_model_stats.py rename-model` moves the
# counters and records an identity-bound forwarding (old -> new for <id>) in one
# leased commit, which also routes a writer that validated the old name before
# the registry swap. The stats move runs FIRST and the registry swap second; the
# two are never atomic, and every interrupted state is finished by a re-run
# (aidocs/framework/model_stats_store.md, "Renames").

# history_renames <registry_file> — print `old<TAB>new<TAB>cli_id` for every
# discovered model whose derived name is not in <registry_file> while one of
# its rows holds the model's cli_id under another name (the rename
# merge_with_existing makes). <registry_file> may be "" (no registry yet).
history_renames() {
    local registry_file="$1"
    [[ -n "$registry_file" && -f "$registry_file" ]] || return 0
    jq -r --slurpfile regdoc "$registry_file" '
        ($regdoc[0].models // []) as $reg |
        ($reg | map(.name)) as $names |
        .[] | . as $d |
        select(($names | index($d.name)) == null) |
        ($reg | map(select((.cli_id | type) == "string" and .cli_id == $d.cli_id
                           and .name != $d.name)) | first) as $row |
        select($row != null) |
        "\($row.name)\t\($d.name)\t\($d.cli_id)"
    ' <<< "$discovered"
}

# The history moves this run recorded, as history_renames lines (each with a
# trailing newline). STATS_STORE is `git`, `none` when the registry is provably
# not in a git repository (no aitask-stats branch exists to move anything on),
# or `unknown` when git could not answer for a path that looks like one.
MOVED_RENAMES=""
STATS_STORE="git"

# git_marker_above <dir> — whether <dir> (physically) or any parent holds a
# `.git` entry, or GIT_DIR is set: the evidence that a failed git probe is a
# failure, not a non-git directory. An unresolvable <dir> counts as git (the
# caller then stops rather than skip a history move).
git_marker_above() {
    local d
    [[ -n "${GIT_DIR:-}" ]] && return 0
    d="$(cd "$1" 2>/dev/null && pwd -P)" || return 0
    while :; do
        [[ -e "$d/.git" ]] && return 0
        [[ "$d" == "/" ]] && return 1
        d="$(dirname "$d")"
    done
}

# detect_stats_store — set STATS_STORE from the registry's location.
detect_stats_store() {
    local probe="" rc=0
    probe="$(git -C "$METADATA_DIR" rev-parse --is-inside-work-tree 2>/dev/null)" || rc=$?
    if (( rc == 0 )) && [[ "$probe" == "true" ]]; then
        STATS_STORE="git"
    elif git_marker_above "$METADATA_DIR"; then
        STATS_STORE="unknown"
    else
        STATS_STORE="none"
    fi
}

# tuple_listed <list> <line> — whether <line> is one of <list>'s lines.
tuple_listed() {
    [[ $'\n'"$1" == *$'\n'"$2"$'\n'* ]]
}

# earlier_rows_sentence — what this run already changed on the stats branch.
earlier_rows_sentence() {
    if [[ -z "$MOVED_RENAMES" ]]; then
        echo "No earlier row of this run changed the stats branch."
        return 0
    fi
    local old new cli list=""
    while IFS=$'\t' read -r old new cli; do
        [[ -n "$old" ]] || continue
        list+="${list:+, }$old -> $new"
    done <<< "$MOVED_RENAMES"
    echo "Already recorded in this run (kept; the re-run finishes them): $list."
}

# abs_common_dir <dir> — the absolute physical git common dir of <dir>'s
# repository, or nothing. git prints it relative to the directory it ran in
# (`.git` at a top level, absolute from a linked worktree), so it is resolved
# inside that same directory, never against the caller's cwd.
abs_common_dir() {
    (
        cd "$1" 2>/dev/null || exit 0
        common="$(git rev-parse --git-common-dir 2>/dev/null)" || exit 0
        [[ -n "$common" ]] || exit 0
        cd "$common" 2>/dev/null && pwd -P
    ) || true
}

# owning_project_root — the root of the project that owns this registry: the
# directory holding its `ait` whose repository shares the registry's git
# common dir (the clone whose aitask-stats branch the move used). Nothing when
# it cannot be established.
owning_project_root() {
    local md_abs reg_common cand
    md_abs="$(cd "$METADATA_DIR" 2>/dev/null && pwd -L)" || return 0
    reg_common="$(abs_common_dir "$METADATA_DIR")"
    [[ -n "$reg_common" ]] || return 0
    # 1. The lexical layout <root>/<TASK_DIR>/metadata (also the .aitask-data
    #    worktree, reached through the aitasks symlink); 2. the clone the
    #    registry's repository belongs to (a symlink into a separate clone).
    for cand in "$(dirname "$(dirname "$md_abs")")" "$(dirname "$reg_common")"; do
        if [[ -x "$cand/ait" && "$(abs_common_dir "$cand")" == "$reg_common" ]]; then
            echo "$cand"
            return 0
        fi
    done
    return 0
}

# project_command <verb> — a shell-safe `cd <owning root> && ./ait <verb>`, or
# the instruction to run it in the owning project when its root is unknown.
project_command() {
    local root
    root="$(owning_project_root)"
    if [[ -n "$root" ]]; then
        printf 'cd %q && ./ait %s' "$root" "$1"
    else
        printf "run './ait %s' from the project that owns %s" "$1" "$METADATA_FILE"
    fi
}

# adopt_command <old> <new> <cli_id> <--adopt-source|--adopt-destination> —
# the shell-safe rename-model command a refusal prints. It carries the same
# explicit store root as the automatic move, so it never depends on the cwd.
adopt_command() {
    local py md_abs cmd
    py="$(resolve_python)"
    md_abs="$(cd "$METADATA_DIR" 2>/dev/null && pwd -P)" || md_abs="$METADATA_DIR"
    cmd="$(printf '%q ' "${py:-python3}" "$SCRIPT_DIR/aitask_model_stats.py" rename-model \
        --agent opencode --from "$1" --to "$2" --cli-id "$3" "$4" --root "$md_abs")"
    echo "${cmd% }"
}

# rename_refusal_message <kind> <old> <new> <cli_id> — the refusal for an
# ownership the stats store could not prove (model_stats_store.move_model).
# A printed command is never a message's last line: die appends a colour reset
# there, which a captured or copied command would carry into its last argument.
rename_refusal_message() {
    local kind="$1" old="$2" new="$3" cli="$4" msg
    msg="Refusing to rename $old -> $new ($cli) in $METADATA_FILE: the registry was not written, and this row's aitask-stats history was not changed.
$(earlier_rows_sentence)"
    case "$kind" in
        destination)
            msg+="
$new already has aitask-stats history that cannot be attributed to $cli.
  If that history is this model's, adopt it, then re-run this refresh:
    $(adopt_command "$old" "$new" "$cli" --adopt-destination)
  If it belongs to a removed model, it must be resolved by hand first (aidocs/framework/model_stats_store.md, \"Renames\"); the refresh stays refused until then."
            ;;
        source)
            msg+="
$old was renamed to $new earlier, and history recorded under $old since then cannot be attributed to $cli.
  First sync the owning project, then re-run this refresh: if its registry was stale, the rename disappears after the sync:
    $(project_command sync)
  If the refresh still refuses and the history is this model's (written by an older framework version), adopt it:
    $(adopt_command "$old" "$new" "$cli" --adopt-source)
  Then re-run this refresh."
            ;;
    esac
    printf '%s\n' "$msg"
}

# registry_still_snapshot — the live registry still equals REG_SNAPSHOT.
registry_still_snapshot() {
    if [[ -n "$REG_SNAPSHOT" ]]; then
        cmp -s -- "$REG_SNAPSHOT" "$METADATA_FILE"
    else
        [[ ! -e "$METADATA_FILE" ]]
    fi
}

# move_stats_history — move the history of every rename REG_SNAPSHOT implies,
# one leased stats commit per row. Dies (registry untouched) on anything but a
# recorded move; sets MOVED_RENAMES / STATS_STORE.
move_stats_history() {
    local renames py idx=0 old new cli out hook="${AIT_OPENCODE_BEFORE_MOVE_HOOK:-}"
    detect_stats_store
    renames="$(history_renames "$REG_SNAPSHOT")" || die "Failed to read $METADATA_FILE"
    [[ -n "$renames" ]] || return 0
    case "$STATS_STORE" in
        none)
            info "$METADATA_DIR is not in a git repository: no aitask-stats history to move for the renamed rows"
            return 0
            ;;
        unknown)
            die "Could not tell whether $METADATA_DIR is in a git work tree ('git rev-parse --is-inside-work-tree' failed there, yet a .git entry is on its path), so the aitask-stats history of the renamed rows cannot be moved. Nothing was written; fix git there and re-run."
            ;;
    esac
    py="$(resolve_python)"
    [[ -n "$py" ]] || die "Python 3 is required to move the aitask-stats history of renamed rows (run 'ait setup'). Nothing was written."
    while IFS=$'\t' read -r old new cli; do
        [[ -n "$old" ]] || continue
        idx=$((idx + 1))
        if [[ -n "$hook" ]]; then
            # Test seam (mirrors AIT_CAS_BEFORE_SWAP_HOOK): runs right before
            # this move's identity check.
            AIT_OPENCODE_MOVE_INDEX="$idx" bash "$hook" >&2 \
                || die "AIT_OPENCODE_BEFORE_MOVE_HOOK failed"
        fi
        # The tuple is only as good as the registry it came from.
        if ! registry_still_snapshot; then
            if [[ -z "$MOVED_RENAMES" ]]; then
                die "$METADATA_FILE changed during the refresh, before any history was moved. Nothing was written; re-run the refresh."
            fi
            die "$METADATA_FILE changed during the refresh; the remaining history moves were not made and the registry was not written. $(earlier_rows_sentence) Re-run the refresh."
        fi
        out="$("$py" "$SCRIPT_DIR/aitask_model_stats.py" rename-model --agent=opencode \
            --from="$old" --to="$new" --cli-id="$cli" --root="$METADATA_DIR")" || true
        case "$out" in
            RENAMED:*|RENAME_DONE:*)
                MOVED_RENAMES+="$old"$'\t'"$new"$'\t'"$cli"$'\n'
                info "aitask-stats history of $old moved to $new ($cli): ${out#*|}"
                ;;
            RENAME_HELD:*)
                die "Refusing to rename $old -> $new ($cli) in $METADATA_FILE yet: its aitask-stats history move is recorded locally but cannot be published to origin (${out##*|}). The registry was not written.
$(earlier_rows_sentence)
  Publish the stats branch:
    $(project_command setup)
  Then re-run this refresh with the same TASK_DIR."
                ;;
            STATS_ERROR:destination_owner_unproven:*)
                die "$(rename_refusal_message destination "$old" "$new" "$cli")"
                ;;
            STATS_ERROR:source_owner_unproven:*)
                die "$(rename_refusal_message source "$old" "$new" "$cli")"
                ;;
            *)
                die "Could not move the aitask-stats history of $old -> $new ($cli): ${out:-no output}. The registry was not written.
$(earlier_rows_sentence) Re-run the refresh."
                ;;
        esac
    done <<< "$renames"
}

# final_rename_message <registry_file> — at the swap: refuse a rename this run
# did not move, and a moved rename the registry no longer makes (unless a
# concurrent refresh completed it: <new> holds the cli_id and nothing else does).
final_rename_message() {
    local file="$1" final line old new cli
    final="$(history_renames "$file")" || return 1
    while IFS= read -r line; do
        [[ -n "$line" ]] || continue
        if ! tuple_listed "$MOVED_RENAMES" "$line"; then
            IFS=$'\t' read -r old new cli <<< "$line"
            printf '%s\n' "Refusing to update $METADATA_FILE: it changed during the refresh and now renames $old -> $new ($cli), whose aitask-stats history this run did not move. The registry was not swapped; re-run the refresh. $(earlier_rows_sentence)"
            return 0
        fi
    done <<< "$final"
    while IFS=$'\t' read -r old new cli; do
        [[ -n "$old" ]] || continue
        tuple_listed "$final"$'\n' "$old"$'\t'"$new"$'\t'"$cli" && continue
        if jq -e --arg n "$new" --arg c "$cli" '
                (.models // []) as $m
                | ($m | any(.name == $n and .cli_id == $c))
                  and ($m | all(.cli_id != $c or .name == $n))' "$file" >/dev/null 2>&1; then
            continue
        fi
        printf '%s\n' "Refusing to update $METADATA_FILE: it changed during the refresh. The aitask-stats history of $old was already recorded under $new for $cli, but the registry no longer makes that rename. The registry was not swapped; re-run the refresh so it starts from the current registry."
        return 0
    done <<< "$MOVED_RENAMES"
    return 0
}

# --- Merge with existing ---
merged=$(merge_with_existing "$discovered" "$REG_SNAPSHOT")

unavailable_count=$(jq '
    .models | map(select(.status == "unavailable")) | length
' <<< "$merged")

total_count=$(jq '.models | length' <<< "$merged")

# The exact registry text this refresh would publish (from the snapshot the
# guards checked), and — when a seed render is needed now — its seed.
rendered_registry="$(render_registry_text "$merged")" || die "Failed to render $METADATA_FILE"
seed_render=""
if [[ "$SYNC_SEED" == "true" && ( "$DRY_RUN" == "true" || -n "$RECEIPT" ) ]]; then
    seed_render="$(jq -f "$SCRIPT_DIR/lib/model_stats_strip.jq" <<< "$rendered_registry")" \
        || die "Failed to render $SEED_FILE"
fi

# --- Dry run mode ---
if [[ "$DRY_RUN" == "true" ]]; then
    info "Dry run — showing what would be written to $METADATA_FILE"
    echo ""
    echo "Registry ($METADATA_FILE):"
    field_report registry "$REG_SNAPSHOT" "$rendered_registry"

    dry_renames="$(history_renames "$REG_SNAPSHOT")"
    if [[ -n "$dry_renames" ]]; then
        echo ""
        while IFS=$'\t' read -r old new cli; do
            echo "  [RENAME] $old -> $new ($cli): its aitask-stats history moves too (ownership of existing history under $new is checked on the real run)"
        done <<< "$dry_renames"
    fi

    seed_before_sha=""
    if [[ "$SYNC_SEED" == "true" ]]; then
        echo ""
        seed_copy=""
        new_tmp seed_copy seedcopy
        seed_before_sha="$(sha_path_copy "$SEED_FILE" "$seed_copy")" || die "Failed to read $SEED_FILE"
        if [[ ! -d "seed" ]]; then
            echo "Seed: seed/ directory not found — the seed would not be synced"
        elif [[ "$seed_before_sha" == absent ]]; then
            echo "Seed ($SEED_FILE, not present yet):"
            field_report seed "" "$seed_render"
        else
            echo "Seed ($SEED_FILE):"
            field_report seed "$seed_copy" "$seed_render"
        fi
    fi

    echo ""
    info "Total: $total_count models ($model_count active, $unavailable_count unavailable)"

    if [[ -n "$WRITE_RECEIPT" ]]; then
        receipt_text="discovery=$DISC_SHA"
        receipt_text+=$'\n'"registry_before=$(snapshot_sha)" || die "Failed to hash $METADATA_FILE"
        receipt_text+=$'\n'"registry_after=$(sha_text "$rendered_registry")" || die "Failed to hash the rendered registry"
        if [[ "$SYNC_SEED" == "true" ]]; then
            receipt_text+=$'\n'"sync_seed=yes"$'\n'"seed_before=$seed_before_sha"
            receipt_text+=$'\n'"seed_after=$(sha_text "$seed_render")" || die "Failed to hash the rendered seed"
        else
            receipt_text+=$'\n'"sync_seed=no"
        fi
        write_output --write-receipt "$WRITE_RECEIPT" "$receipt_text" "$METADATA_FILE" "$SEED_FILE" "$FROM_DISCOVERY"
        echo ""
        echo "Receipt ($WRITE_RECEIPT):"
        printf '  %s\n' "${receipt_text//$'\n'/$'\n'  }"
    fi
    exit 0
fi

# Receipt check 2b (output preflight): the bytes this run would publish are the
# bytes the preview showed. Still before any aitask-stats history move, so a
# changed script, renderer or input is refused while nothing is recorded yet.
if [[ -n "$RECEIPT" ]]; then
    reg_after_sha="$(sha_text "$rendered_registry")" || die "Failed to hash the rendered registry"
    if [[ "$reg_after_sha" != "$RCPT_REGISTRY_AFTER" ]]; then
        die "--receipt: the rendered registry differs from the preview (the script or its inputs changed). Nothing was written (no history was moved); re-run the preview."
    fi
    if [[ "$RCPT_SYNC_SEED" == yes ]]; then
        seed_after_sha="$(sha_text "$seed_render")" || die "Failed to hash the rendered seed"
        if [[ "$seed_after_sha" != "$RCPT_SEED_AFTER" ]]; then
            die "--receipt: the rendered seed differs from the preview (the script or its inputs changed). Nothing was written (no history was moved); re-run the preview."
        fi
    fi
fi

move_stats_history

# --- Write output ---
# Render for ait_cas_rewrite: re-merge from the snapshot it hands us. Runs once
# per attempt, so a row a concurrent writer changed is merged, never erased.
# Must return, never die (registry_cas.sh); GUARD_MSG tells the caller why.
# Both guards re-run on every snapshot, so a guarded row a concurrent writer
# lands between the pre-write check and the swap is still refused; so does the
# rename check (final_rename_message), so no rename is swapped in whose history
# this run did not move.
#
# RENDERED_REGISTRY keeps the exact bytes this render produced. ait_atomic_render
# runs the render in this shell ("$@" > tmp), and each retry overwrites it, so
# after a successful swap it holds the bytes that were swapped in — the bytes
# both guards checked. The seed sync below renders from them, never from a
# re-read of the live file.
GUARD_MSG=""
RENDERED_REGISTRY=""
render_refresh() {
    local rendered
    GUARD_MSG="$(reserved_guard_message "$1")" || return 1
    [[ -z "$GUARD_MSG" ]] || return 1
    GUARD_MSG="$(collision_guard_message "$1")" || return 1
    [[ -z "$GUARD_MSG" ]] || return 1
    # The renames this snapshot implies must be exactly the history moves this
    # run made (no store, no moves: only the proven non-git fallback accepts
    # them all; an undetermined store refuses like a git one).
    if [[ "$STATS_STORE" != "none" ]]; then
        GUARD_MSG="$(final_rename_message "$1")" || return 1
        [[ -z "$GUARD_MSG" ]] || return 1
    fi
    merged="$(merge_with_existing "$discovered" "$1")" || return 1
    # Consistent formatting: 2-space indent, sorted by name
    rendered="$(render_registry_text "$merged")" || return 1
    # Receipt check 3 (late refusal): this snapshot is the registry the preview
    # read, and the render is the text it showed. It runs after the guards and
    # final_rename_message, so their specific explanations win; when it fires
    # after this run already recorded history moves, it says so.
    if [[ -n "$RECEIPT" ]]; then
        local snap_sha out_sha
        if [[ -n "$1" ]]; then
            snap_sha="$(artifact_sha256 "$1")" || return 1
        else
            snap_sha="absent"
        fi
        out_sha="$(sha_text "$rendered")" || return 1
        if [[ "$snap_sha" != "$RCPT_REGISTRY_BEFORE" || "$out_sha" != "$RCPT_REGISTRY_AFTER" ]]; then
            if [[ -z "$MOVED_RENAMES" ]]; then
                GUARD_MSG="--receipt: $METADATA_FILE changed since the preview; the registry was not swapped and nothing was written. Re-run the preview."
            else
                GUARD_MSG="--receipt: $METADATA_FILE changed since the preview; the registry was not swapped. The aitask-stats history of these renames was already recorded: $(earlier_rows_sentence)
Re-run the preview against the current registry and publish it; that refresh finishes the recorded renames (aidocs/framework/model_stats_store.md, \"Renames\")."
            fi
            return 1
        fi
    fi
    RENDERED_REGISTRY="$rendered"
    printf '%s\n' "$rendered"
}

cas_rc=0
ait_cas_rewrite "$METADATA_FILE" "$MAX_SWAP_ATTEMPTS" render_refresh || cas_rc=$?
if [[ -n "$GUARD_MSG" ]]; then
    # A guarded row (reserved name or row-identity conflict) arrived after the
    # pre-write guard (e.g. through a pull or a concurrent writer).
    die "$GUARD_MSG"
fi
if (( cas_rc == 2 )); then
    die "$METADATA_FILE kept changing during the refresh ($MAX_SWAP_ATTEMPTS attempts) — a concurrent writer (usage/verified update, sync) is active. Nothing was written; re-run."
fi
if (( cas_rc != 0 )); then
    die "Failed to write $METADATA_FILE. Nothing was written."
fi
if (( AIT_CAS_ATTEMPTS > 1 )); then
    info "$METADATA_FILE changed while merging; re-merged on the fresh content ($AIT_CAS_ATTEMPTS attempts)"
fi

unavailable_count=$(jq '
    .models | map(select(.status == "unavailable")) | length
' <<< "$merged")
total_count=$(jq '.models | length' <<< "$merged")
success "Updated $METADATA_FILE ($total_count models: $model_count active, $unavailable_count unavailable)"
if [[ -n "$MOVED_RENAMES" ]]; then
    info "Renamed rows carry their aitask-stats history now: commit $METADATA_FILE. If this registry change is discarded, re-run the refresh to finish the rename."
fi

# --- Sync to seed if requested ---
# The seed never carries stats counters (t1912_5): they live on the
# aitask-stats branch, and a fresh project must start without any.
#
# It is rendered from the bytes this run's guards checked (RENDERED_REGISTRY),
# never from a re-read of the live registry, which a concurrent writer may have
# changed since the swap. And it is published only while the registry still
# holds those bytes: otherwise a newer refresh that already wrote both files
# would have its seed overwritten by this older one. The compare runs AFTER the
# seed is staged and immediately before the rename (registry_unchanged, via
# ait_atomic_write_text_nofollow_if), so a refresh completing during staging is
# still caught; only the rename itself is left (without a lock it cannot be
# closed).
#
# Published with the nofollow writer: staged beside the seed (so the rename
# never degrades into a cross-filesystem copy a reader could see half-written)
# and never dereferencing the seed path itself. A symlink at
# seed/models_opencode.json is REPLACED, as the plain `mv` this replaces did;
# following it could overwrite its target — e.g. the live registry — with the
# stripped seed, dropping its counters.
registry_unchanged() {
    local live
    live="$(cat "$METADATA_FILE" 2>/dev/null)" || return 1
    [[ "$live" == "$RENDERED_REGISTRY" ]]
}

# seed_publish_ok — the seed write's precondition, checked after staging and
# immediately before the rename: (with --receipt) the live seed is still the one
# the preview diffed against, and the registry still holds the bytes this run
# swapped in. The slow step comes first: the live seed is copied and the COPY is
# hashed against the receipt. The final compares then run back to back, right
# before the rename: the live seed against that verified copy (or still absent),
# and the registry against the swapped bytes. So neither the hashing nor a
# replacement of the live seed while it was hashed sits unnoticed between a
# compare and the rename. SEED_HOLD names the check that failed. Like the
# registry swap this is optimistic (compare, then rename): a writer landing
# between the final compares and the rename can still be overwritten.
SEED_HOLD=""
SEED_CHECK_COPY=""
seed_publish_ok() {
    SEED_HOLD=""
    if [[ -n "$RECEIPT" ]]; then
        local live_sha
        live_sha="$(sha_path_copy "$SEED_FILE" "$SEED_CHECK_COPY")" || live_sha="unreadable"
        if [[ "$live_sha" != "$RCPT_SEED_BEFORE" ]]; then
            SEED_HOLD="seed"
            return 1
        fi
        # Final seed compare: the live seed is still the verified copy.
        if [[ "$live_sha" == absent ]]; then
            if [[ -e "$SEED_FILE" ]]; then
                SEED_HOLD="seed"
                return 1
            fi
        elif ! cmp -s -- "$SEED_FILE" "$SEED_CHECK_COPY"; then
            SEED_HOLD="seed"
            return 1
        fi
    fi
    if ! registry_unchanged; then
        SEED_HOLD="registry"
        return 1
    fi
    return 0
}

seed_synced=true
if [[ "$SYNC_SEED" == "true" ]]; then
    if [[ -d "seed" ]]; then
        seed_synced=false
        [[ -z "$RECEIPT" ]] || new_tmp SEED_CHECK_COPY seedcheck
        seed_content=""
        seed_content="$(jq -f "$SCRIPT_DIR/lib/model_stats_strip.jq" <<< "$RENDERED_REGISTRY")" || seed_content=""
        if [[ -z "$seed_content" ]]; then
            warn "Could not render $SEED_FILE without stats counters — seed not synced"
        elif [[ -n "$RECEIPT" && "$(sha_text "$seed_content" || echo unhashable)" != "$RCPT_SEED_AFTER" ]]; then
            warn "The $SEED_FILE render differs from the preview — seed not synced; re-run the preview and publish"
        else
            seed_rc=0
            ait_atomic_write_text_nofollow_if "$SEED_FILE" "$seed_content" seed_publish_ok || seed_rc=$?
            case "$seed_rc:$SEED_HOLD" in
                0:*) seed_synced=true; success "Synced to $SEED_FILE (stats counters stripped)" ;;
                3:seed) warn "$SEED_FILE changed since the preview — not replaced; re-run the preview (it shows the seed diff again) and publish" ;;
                3:*) warn "$METADATA_FILE changed after this refresh wrote it (a concurrent refresh or writer) — $SEED_FILE not synced; re-run with --sync-seed" ;;
                *) warn "Could not write $SEED_FILE — seed not synced" ;;
            esac
        fi
    else
        warn "seed/ directory not found — skipping seed sync"
        # A reviewed publish checked seed/ before writing; one that vanished
        # since leaves the publication incomplete.
        [[ -z "$RECEIPT" ]] || seed_synced=false
    fi
fi

# A reviewed publish that could not sync the seed is incomplete: the registry
# holds the approved bytes, the seed lags until a re-run publishes it.
if [[ -n "$RECEIPT" && "$seed_synced" != "true" ]]; then
    die "--receipt: $METADATA_FILE was published, but $SEED_FILE was not (see the warning above). Re-run the preview: it shows the remaining seed change."
fi
