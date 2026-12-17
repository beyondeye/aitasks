#!/usr/bin/env bash
# frontmatter_keys.sh - key-set agreement between the line-oriented task writer
# (aitask_update.sh) and the YAML parser every other reader uses.
#
# aitask_update.sh reads frontmatter with a line regex (`^([a-z_]+):`) and
# rebuilds the block from what it saw. A key YAML reads but the regex cannot see
# -- quoted (`"priority": low`), escaped (`"pri\x6frity": low`), spaced
# (`priority : low`), explicit (`? priority`), indented, or behind a YAML-only
# line break (lone CR, NEL, U+2028/2029) -- is dropped on rewrite, and a modeled
# one is replaced by its default (priority -> medium). The reverse also happens:
# a column-0 `key:` line inside another value's multi-line quoted scalar is a key
# only to the regex, and a rewrite promotes it to a real key.
#
# Exposes:
#   frontmatter_keys_canonical <file>
#       0 = every frontmatter line has a shape the writer itself emits, so both
#       readers see the same keys and no Python is needed; 1 = route to the
#       parser. An ALLOWLIST of canonical line shapes, never a denylist of known
#       bad forms: syntactic shortcuts that tried to enumerate the bad forms kept
#       missing YAML edges (aidocs/framework/aitasks_extension_points.md).
#   frontmatter_keys_preflight <file> <seen_keys>
#       0 = safe to rewrite; 1 = refuse, the reason on stdout. <seen_keys> is the
#       space-separated list of keys the line parser matched in <file>.
#   children_list_may_contain <parent_file> <child_id>
#       1 = <child_id> is provably NOT in children_to_implement (the line reader
#       and YAML both read the file and neither lists it); 0 = it is listed, or
#       that cannot be ruled out. For callers that skip a parent rewrite when the
#       child is absent: a skipped rewrite also skips the writer's refusal, so
#       "absent" must never be a reading one reader got wrong.
#
# Policy when the parser gives no key verdict:
#   no python/PyYAML  -> 0 plus one stderr warning (the documented no-PyYAML
#                        limitation, as in lib/integration_fields.sh);
#   YAML says it cannot parse the frontmatter, or it is not a mapping
#                     -> 0: YAML consumers read nothing from such a file, so
#                        there is no YAML view to lose, and refusing would block
#                        every update of an already-broken task;
#   anything else (the validator crashed, printed nothing, or printed something
#   outside its protocol) -> 1, REFUSE: no verdict is not an all-clear. Only
#   the explicit verdicts above fail open.
#
# Sourced at startup by aitask_update.sh, aitask_fold_mark.sh and
# aitask_archive.sh, after task_utils.sh (resolve_python, read_yaml_field).
# No `set` changes, no top-level side effects.
[[ -n "${_AIT_FRONTMATTER_KEYS_LOADED:-}" ]] && return 0
_AIT_FRONTMATTER_KEYS_LOADED=1
_AIT_FRONTMATTER_KEYS_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# argv: <lib_dir> <file> <seen key>... -> exactly one ASCII line:
#   AGREE | DISAGREE:<yaml-only>|<writer-only> | UNREADABLE:<reason>
# Exit 3 = no usable parser. Keys are shown with ascii(), so the line prints
# under any stdout encoding (PYTHONIOENCODING=ascii included): a key it could
# not print would otherwise crash the glue AFTER it found a disagreement.
# The file is opened exactly as
# lib/integration_fields.sh's glue opens it (universal newlines), which is how
# YAML consumers see a CRLF or lone-CR file.
_AIT_FRONTMATTER_KEYS_GLUE='
import sys
sys.path = [p for p in sys.path if p not in ("", ".")]
# The framework module comes from the framework lib dir, ahead of anything else
# on the path. Only a MISSING PyYAML is "no parser" (the documented fail-open);
# any other import failure -- a broken install, task_yaml raising at import --
# propagates, so the glue exits non-zero and the caller refuses.
sys.path.insert(0, sys.argv[1])
try:
    import yaml
except ModuleNotFoundError as e:
    if e.name != "yaml":
        raise
    print("UNREADABLE:parser_unavailable")
    sys.exit(3)
import task_yaml
path, seen = sys.argv[2], set(sys.argv[3:])
try:
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
except UnicodeDecodeError:
    print("UNREADABLE:parse_error"); sys.exit(0)
except Exception:
    print("UNREADABLE:io_error"); sys.exit(0)
# Only the YAML parser verdicts fail open. Any other exception is a validator
# failure: it propagates, the glue exits non-zero, and the caller refuses.
try:
    parsed = task_yaml.parse_frontmatter(text, require_mapping=True)
except yaml.YAMLError:
    print("UNREADABLE:parse_error"); sys.exit(0)
except ValueError as e:
    if "not a mapping" not in str(e):
        raise
    print("UNREADABLE:not_mapping"); sys.exit(0)
if parsed is None:
    # YAML sees no frontmatter: nothing a rewrite could drop from its view.
    print("AGREE"); sys.exit(0)
meta = parsed[0] if isinstance(parsed[0], dict) else {}
yaml_keys = set()
for k in meta:
    # A non-string key (yes -> True, null -> None, 1) never equals what the
    # line parser recorded, so it always counts as YAML-only.
    yaml_keys.add(k if isinstance(k, str) else ("\x00" + ascii(k)))
yaml_only = sorted(yaml_keys - seen, key=repr)
writer_only = sorted(seen - yaml_keys)
if not yaml_only and not writer_only:
    print("AGREE"); sys.exit(0)
def show(items):
    out = []
    for k in items[:5]:
        r = k[1:] if k.startswith("\x00") else ascii(k)
        out.append(r[:40])
    if len(items) > 5:
        out.append("...")
    return ", ".join(out) or "-"
print("DISAGREE:%s|%s" % (show(yaml_only), show(writer_only)))
'

frontmatter_keys_canonical() {
    local file="$1"
    [[ -r "$file" ]] || return 0
    # tr first: every byte >= 0x80 (NEL, U+2028/2029, any non-ASCII) and every
    # CR becomes \001, so awk never needs a byte range (BSD awk and gawk differ
    # there). A file that already holds \001 is routed too -- conservative.
    # Process substitution, not a pipe: awk exits early, and under a caller's
    # pipefail the SIGPIPE'd tr would fail the check at random.
    LC_ALL=C awk '
        NR == 1 {
            if ($0 == "---") next
            # A first line "---" + CR (CRLF, or a lone-CR file whose first awk
            # line is the whole file): universal newlines let YAML read it.
            if (substr($0, 1, 4) == "---\001") { bad = 1 }
            exit
        }
        $0 == "---" { exit }
        index($0, "\001") { bad = 1; exit }
        $0 == "" || /^#/ { next }
        /^[a-z_]+:$/ { next }
        /^[a-z_]+: [^ ]/ {
            if ($0 ~ /[\t"\047\\{}`]/) { bad = 1; exit }
            v = $0
            sub(/^[a-z_]+: /, "", v)
            if (v ~ /^[&*!|>?%@]/) { bad = 1; exit }
            if (v ~ /^\[/ && v !~ /\]$/) { bad = 1; exit }
            next
        }
        { bad = 1; exit }
        END { exit bad ? 1 : 0 }
    ' < <(LC_ALL=C tr '\200-\377\r' '\001' < "$file")
}

# _frontmatter_keys_glue <file> <seen key>... -- run the glue; prints its one
# line. Exit 3 when no usable python/PyYAML exists.
_frontmatter_keys_glue() {
    local py out rc=0
    py="$(resolve_python 2>/dev/null)" || py=""
    if [[ -z "$py" ]]; then
        echo "UNREADABLE:parser_unavailable"
        return 3
    fi
    out="$("$py" -B -c "$_AIT_FRONTMATTER_KEYS_GLUE" "$_AIT_FRONTMATTER_KEYS_LIB_DIR" "$@" 2>/dev/null)" || rc=$?
    if [[ $rc -eq 3 && "$out" == "UNREADABLE:parser_unavailable" ]]; then
        echo "$out"
        return 3
    fi
    # Anything but exit 0 with exactly one protocol line is a validator FAILURE,
    # never a verdict -- reported as such so the caller refuses (fail closed).
    if [[ $rc -ne 0 || "$out" == *$'\n'* ]]; then
        echo "FAILED:validator exit $rc"
        return 0
    fi
    case "$out" in
        AGREE|DISAGREE:*|UNREADABLE:parse_error|UNREADABLE:not_mapping|UNREADABLE:io_error)
            printf '%s\n' "$out" ;;
        *) echo "FAILED:unexpected validator output" ;;
    esac
}

frontmatter_keys_preflight() {
    local file="$1" seen="${2:-}" out
    [[ -f "$file" ]] || return 0
    frontmatter_keys_canonical "$file" && return 0
    local -a keys=()
    read -r -a keys <<< "$seen" || true
    out="$(_frontmatter_keys_glue "$file" ${keys[@]+"${keys[@]}"})" || true
    case "$out" in
        AGREE) return 0 ;;
        DISAGREE:*)
            local d="${out#DISAGREE:}"
            echo "frontmatter keys: in $file the YAML parser and this writer see different keys (YAML only: ${d%%|*}; writer only: ${d#*|}) -- quoted or escaped keys, a space before ':', an indented or explicit key, a YAML-only line break, or a key-like line inside another value; rewrite them as plain 'key: value' lines"
            return 1 ;;
        UNREADABLE:parser_unavailable)
            echo "Warning: cannot check the frontmatter keys of $file without python3 and PyYAML; quoted or escaped keys there may be dropped by this rewrite" >&2
            return 0 ;;
        # YAML's own verdict that it reads nothing from the frontmatter.
        UNREADABLE:parse_error|UNREADABLE:not_mapping) return 0 ;;
        *)
            echo "frontmatter keys: could not check $file (${out:-no validator output}); refusing to rewrite it unchecked"
            return 1 ;;
    esac
}

# argv: <lib_dir> <file> <child id> -> exactly one line, YES | NO | UNKNOWN.
# NO only when YAML parsed the frontmatter as a mapping and its
# children_to_implement is absent, null or a list without <child id>. Any other
# outcome (no parser, a parse error, a non-list value, a crash) is UNKNOWN.
_AIT_CHILDREN_MEMBERSHIP_GLUE='
import sys
sys.path = [p for p in sys.path if p not in ("", ".")]
sys.path.insert(0, sys.argv[1])
try:
    import task_yaml
    path, want = sys.argv[2], sys.argv[3]
    with open(path, encoding="utf-8") as fh:
        parsed = task_yaml.parse_frontmatter(fh.read(), require_mapping=True)
    meta = parsed[0] if parsed else {}
    value = meta.get("children_to_implement") if isinstance(meta, dict) else None
    if value is None:
        print("NO")
    elif isinstance(value, list):
        print("YES" if any(str(v) == want for v in value) else "NO")
    else:
        print("UNKNOWN")
except Exception:
    print("UNKNOWN")
'

children_list_may_contain() {
    local file="$1" want="$2" csv entry py out=""
    local -a entries=()
    # The line reader first: what the plain-key readers of this framework see.
    csv=$(parse_yaml_list "$(read_yaml_field "$file" "children_to_implement")")
    if [[ -n "$csv" ]]; then
        IFS=',' read -ra entries <<< "$csv"
        for entry in "${entries[@]}"; do
            [[ "$entry" == "$want" ]] && return 0
        done
    fi
    # The line reader cannot see a quoted key or the rest of a wrapped list, so
    # its "absent" stands only when YAML agrees.
    py="$(resolve_python 2>/dev/null)" || return 0
    out="$("$py" -B -c "$_AIT_CHILDREN_MEMBERSHIP_GLUE" "$_AIT_FRONTMATTER_KEYS_LIB_DIR" "$file" "$want" 2>/dev/null)" || return 0
    [[ "$out" == "NO" ]] && return 1
    return 0
}
