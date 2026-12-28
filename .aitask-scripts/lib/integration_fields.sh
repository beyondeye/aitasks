#!/usr/bin/env bash
# integration_fields.sh - the parent-only integration frontmatter fields (t2510_1).
#
#   integration_branch   branch name   gated setter (aitask_update / aitask_create)
#   integration_base     branch name   gated setter
#   integration_target   branch name   gated setter
#   integration_landing  "<intent|landed> <full sha> @ YYYY-MM-DD HH:MM on <branch> into <target>"
#                        workflow-only (t2510_5's final-land / reconcile)
#
# The four keys are ONE unit. The landing record names the branch and target it
# was recorded against, so a record paired with a different declaration -- by a
# clean Git merge of two edits on non-adjacent lines, which never reaches the
# sync merge helper -- is detectable at read time. Every consumer reads the mode
# ONLY through `integration_state` and fails closed on INCONSISTENT / UNREADABLE.
#
# Preservation. aitask_update.sh reads frontmatter with a line-oriented parser
# and rebuilds it from a fixed field list, so a key it cannot see is dropped on
# rewrite. `integration_preflight` runs before any side effect of an update. A
# frontmatter that never mentions `integration` (and has no backslash that could
# spell it through an escape) has no integration key for either reader, so no
# Python runs. Otherwise the check is AGREEMENT, not a grammar: the shared YAML
# parser reads the file, it also reads the exact lines the writer would emit from
# what the line parser saw, and the rewrite is allowed only when the four fields
# come out identical. A form the line parser cannot see (quoted or escaped keys,
# YAML-only line breaks) and one it over-reads (a column-0 integration_* line
# inside another value's multi-line scalar) both disagree and are refused.
#
# Limitation: without PyYAML, and with the rollout gate off, an update that does
# not interpret integration metadata falls back to the plain shell update path.
# Canonical `key: value` integration lines are always preserved on that path;
# hand-written integration metadata in a YAML form the shell reader cannot
# recognise (quoted or escaped keys, YAML-only line separators, ...) has NO
# preservation guarantee there.
#
# Sourced at startup by aitask_update.sh and aitask_create.sh, after
# task_utils.sh (resolve_python, ait_main_worktree_root). No `set` changes, no
# top-level side effects.

[[ -n "${_AIT_INTEGRATION_FIELDS_LOADED:-}" ]] && return 0
_AIT_INTEGRATION_FIELDS_LOADED=1

_AIT_INTEGRATION_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# The shared-parser glue. Imports only task_yaml. argv: <lib_dir> <mode> <arg>.
#   mode state   <file>   -> exactly one classifier line (see integration_state)
#   mode agree   <file> <branch> <base> <target> <landing>
#                         -> AGREE:<parsed> | DISAGREE, or one UNREADABLE:<reason>
#                            line. The four values are the line parser's view;
#                            <parsed> is what YAML read for the four keys and
#                            xdeprepo, \x1f-separated ("" absent, S<text>, X other).
#   mode branch  <value>  -> OK, or NOTSTR (the YAML round trip changes it)
# Exit 3 = no usable parser (no python, or PyYAML is not installed). A failure
# to load the framework's task_yaml is a validator failure, not "no parser".
_AIT_INTEGRATION_GLUE='
import re, sys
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
mode, arg = sys.argv[2], sys.argv[3]
writer_view = sys.argv[4:8]

if mode == "branch":
    try:
        parsed = task_yaml.parse_frontmatter("---\nk: " + arg + "\n---\n")
        v = parsed[0].get("k") if parsed and isinstance(parsed[0], dict) else None
    except Exception:
        v = None
    print("OK" if isinstance(v, str) and v == arg else "NOTSTR")
    sys.exit(0)

KEYS = ("integration_branch", "integration_base", "integration_target",
        "integration_landing")
NAME_RE = re.compile(r"^[A-Za-z0-9._/-]+$")
LANDING_RE = re.compile(
    r"^(intent|landed) ([0-9a-fA-F]{40}|[0-9a-fA-F]{64}) @ "
    r"([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}) on (\S+) into (\S+)$")

def name_ok(v):
    if not NAME_RE.match(v) or v.startswith("-") or v.endswith((".", "/")):
        return False
    if ".." in v or "//" in v or "@{" in v:
        return False
    return all(c and not c.startswith(".") and not c.endswith(".lock")
               for c in v.split("/"))

try:
    with open(arg, encoding="utf-8") as fh:
        text = fh.read()
except UnicodeDecodeError:
    print("UNREADABLE:parse_error"); sys.exit(0)
except Exception:
    print("UNREADABLE:io_error"); sys.exit(0)
try:
    parsed = task_yaml.parse_frontmatter(text, require_mapping=True)
except ValueError as e:
    print("UNREADABLE:not_mapping" if "not a mapping" in str(e)
          else "UNREADABLE:parse_error")
    sys.exit(0)
except Exception:
    print("UNREADABLE:parse_error"); sys.exit(0)
if parsed is None:
    print("UNREADABLE:no_frontmatter"); sys.exit(0)
meta = parsed[0]
if not isinstance(meta, dict):
    print("UNREADABLE:not_mapping"); sys.exit(0)

if mode == "agree":
    def view(m):
        out = {}
        for k in KEYS:
            if k in m and not (isinstance(m[k], str) and m[k] == ""):
                out[k] = (type(m[k]).__name__, repr(m[k]))
        return out
    lines = "".join("%s: %s\n" % (k, v) for k, v in zip(KEYS, writer_view) if v != "")
    emitted = {}
    if lines:
        try:
            em = task_yaml.parse_frontmatter("---\n" + lines + "---\n")
            emitted = em[0] if em and isinstance(em[0], dict) else None
        except Exception:
            emitted = None
    if emitted is None or view(meta) != view(emitted):
        print("DISAGREE"); sys.exit(0)
    # What YAML read, for checks that must compare parsed values (stage B):
    # "" = absent or empty, "S<text>" = a one-line string, "X" = anything else.
    def enc(v):
        if v is None or v == "" or v == [] or v == {}:
            return ""
        if isinstance(v, str) and "\n" not in v and "\r" not in v and "\x1f" not in v:
            return "S" + v
        return "X"
    print("AGREE:" + "\x1f".join(enc(meta.get(k)) for k in KEYS + ("xdeprepo",)))
    sys.exit(0)

ABSENT = object()
def get(k):
    if k not in meta:
        return ABSENT
    v = meta[k]
    return ABSENT if v == "" and isinstance(v, str) else v

vals = {k: get(k) for k in KEYS}
present = [k for k in KEYS if vals[k] is not ABSENT]
if not present:
    print("NONE"); sys.exit(0)
fname = arg.rsplit("/", 1)[-1]
if re.match(r"^t[0-9]+_[0-9]+_", fname):
    print("INCONSISTENT:declared_on_child"); sys.exit(0)
for k in KEYS[:3]:
    v = vals[k]
    if v is not ABSENT and not (isinstance(v, str) and name_ok(v)):
        print("INCONSISTENT:malformed_branch:" + k); sys.exit(0)
land = vals["integration_landing"]
m = None
if land is not ABSENT:
    m = LANDING_RE.match(land) if isinstance(land, str) else None
    if not m or not name_ok(m.group(4)) or not name_ok(m.group(5)):
        print("INCONSISTENT:malformed_landing"); sys.exit(0)
decl = [vals[k] for k in KEYS[:3]]
ndecl = sum(1 for v in decl if v is not ABSENT)
if 0 < ndecl < 3:
    print("INCONSISTENT:partial_declaration"); sys.exit(0)
xrepo = meta.get("xdeprepo")
if xrepo not in (None, "", [], {}):
    print("INCONSISTENT:cross_repo"); sys.exit(0)
if ndecl == 0:
    print("INCONSISTENT:landing_without_declaration"); sys.exit(0)
branch, base, target = decl
if m is None:
    print("DECLARED:%s|%s|%s" % (branch, base, target)); sys.exit(0)
if m.group(4) != branch:
    print("INCONSISTENT:landing_branch_mismatch"); sys.exit(0)
if m.group(5) != target:
    print("INCONSISTENT:landing_target_mismatch"); sys.exit(0)
print("LANDING:%s|%s|%s|%s|%s|%s" % (m.group(1), m.group(2).lower(), m.group(3),
                                     branch, base, target))
'

# _integration_glue <mode> <arg> -- run the glue; prints its one line. Exit 3
# (and UNREADABLE:parser_unavailable) when no usable python/PyYAML exists.
_integration_glue() {
    local py out rc=0
    py="$(resolve_python 2>/dev/null)" || py=""
    if [[ -z "$py" ]]; then
        echo "UNREADABLE:parser_unavailable"
        return 3
    fi
    out="$("$py" -B -c "$_AIT_INTEGRATION_GLUE" "$_AIT_INTEGRATION_LIB_DIR" "$@" 2>/dev/null)" || rc=$?
    if [[ $rc -eq 3 ]]; then
        echo "UNREADABLE:parser_unavailable"
        return 3
    fi
    if [[ $rc -ne 0 || -z "$out" || "$out" == *$'\n'* ]]; then
        echo "UNREADABLE:parse_error"
        return 0
    fi
    printf '%s\n' "$out"
}

# integration_branch_name_ok <value>
#   0 ok; 1 grammar; 2 git check-ref-format --branch; 3 the YAML round trip does
#   not read the value back as the identical string (yes, 0755, 2026-12-13,
#   null, ...); 4 the verifier (python/PyYAML) is unavailable -- fails closed;
#   5 the reserved task-data branch (it is never an integration branch, base or
#   target).
integration_branch_name_ok() {
    local v="$1" out rc=0
    [[ "$v" =~ ^[A-Za-z0-9._/-]+$ ]] || return 1
    [[ "$v" != "${AIT_DATA_BRANCH_NAME:-aitask-data}" ]] || return 5
    git check-ref-format --branch "$v" >/dev/null 2>&1 || return 2
    out="$(_integration_glue branch "$v")" || rc=$?
    [[ $rc -eq 3 ]] && return 4
    [[ "$out" == OK ]] || return 3
    return 0
}

# integration_branch_name_error <field> <rc> -- the message for a refusal.
integration_branch_name_error() {
    case "$2" in
        1) echo "--$1: branch names may contain only letters, digits and . _ / -" ;;
        2) echo "--$1: not a valid git branch name" ;;
        3) echo "--$1: YAML would not read this value back as the same string; choose a different branch name" ;;
        5) echo "--$1: '${AIT_DATA_BRANCH_NAME:-aitask-data}' is the task-data branch and cannot be used for integration" ;;
        *) echo "--$1: cannot verify the branch name (python3 with PyYAML is required)" ;;
    esac
}

# integration_landing_parse <raw> [--fields]
#   Grammar only (no commit lookup), so readers can reuse it. Prints the
#   canonical record (hex lowercased), or `state|sha|ts|branch|target` with
#   --fields. Returns 1 on any mismatch.
integration_landing_parse() {
    local raw="$1" mode="${2:-}"
    local re='^(intent|landed) ([0-9a-fA-F]{40}|[0-9a-fA-F]{64}) @ ([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}) on ([^[:space:]]+) into ([^[:space:]]+)$'
    [[ "$raw" =~ $re ]] || return 1
    local state="${BASH_REMATCH[1]}" sha ts="${BASH_REMATCH[3]}"
    local branch="${BASH_REMATCH[4]}" target="${BASH_REMATCH[5]}"
    sha="$(printf '%s' "${BASH_REMATCH[2]}" | tr 'ABCDEF' 'abcdef')"
    integration_branch_name_ok "$branch" || return 1
    integration_branch_name_ok "$target" || return 1
    if [[ "$mode" == "--fields" ]]; then
        printf '%s|%s|%s|%s|%s\n' "$state" "$sha" "$ts" "$branch" "$target"
    else
        printf '%s %s @ %s on %s into %s\n' "$state" "$sha" "$ts" "$branch" "$target"
    fi
}

# integration_commit_exists <oid> -- <oid> is the repository's FULL object id
# of a commit. Never the `^{commit}` peel, which also accepts an annotated tag's
# object id; and an exact match, because git resolves an abbreviated name too:
# in a SHA-256 repository the first 40 digits of a commit id name that commit.
integration_commit_exists() {
    local oid="$1" full
    full="$(git rev-parse --verify --quiet "${oid}^{object}" 2>/dev/null)" || return 1
    [[ "$full" == "$oid" ]] || return 1
    [[ "$(git cat-file -t "$full" 2>/dev/null)" == commit ]]
}

# ait_task_data_is_legacy -- 0 legacy (task data on the code branch), 1 branch
# mode, 2 cannot tell. Same rule as aitask_init_data.sh --link-worktree:
# <main root>/aitasks is a real directory, not a symlink.
# shellcheck disable=SC2120  # <root> is optional; most callers omit it
ait_task_data_is_legacy() {
    # Optional <root>: an already validated main root (aitask_integration.sh
    # passes its same-repo one), so both decisions rest on the same root.
    [[ -n "${1:-}" ]] && { _ait_legacy_at "$1"; return; }
    local root="." rc=0
    ait_main_worktree_root "." || rc=$?
    case $rc in
        0) root="$AIT_WT_MAIN_ROOT" ;;
        1) root="." ;;
        *) return 2 ;;
    esac
    _ait_legacy_at "$root"
}
_ait_legacy_at() {
    if [[ -L "$1/aitasks" ]]; then
        return 1
    fi
    [[ -d "$1/aitasks" ]] && return 0
    return 2
}

# integration_setter_gate -- prints a refusal and returns 1, or prints nothing.
# Legacy mode is refused first and always; then the rollout gate.
integration_setter_gate() {
    local rc=0
    ait_task_data_is_legacy || rc=$?
    if [[ $rc -eq 0 ]]; then
        echo "integration branches are not supported when task data lives on the code branch (legacy mode): task-file commits would land on the merge target itself"
        return 1
    fi
    if [[ $rc -ne 1 ]]; then
        echo "integration branches: cannot determine where task data lives (legacy or branch mode)"
        return 1
    fi
    if [[ "${AIT_INTEGRATION_PREVIEW:-}" != "1" ]]; then
        echo "integration branches are not enabled yet"
        return 1
    fi
    return 0
}

# integration_state <task_file> -- the read-side classifier. Prints one line:
#   NONE                                     parsed mapping, no integration key
#   DECLARED:<branch>|<base>|<target>
#   LANDING:<intent|landed>|<sha>|<ts>|<branch>|<base>|<target>
#   INCONSISTENT:<reason>   partial_declaration, malformed_branch:<field>,
#                           malformed_landing, landing_without_declaration,
#                           landing_branch_mismatch, landing_target_mismatch,
#                           cross_repo, declared_on_child
#   UNREADABLE:<reason>     io_error, no_frontmatter, parse_error, not_mapping,
#                           parser_unavailable
# Consumers MUST treat INCONSISTENT and UNREADABLE as refusals: never landed,
# never free, never NONE. Always exits 0.
integration_state() {
    local file="$1"
    if [[ ! -r "$file" || -d "$file" ]]; then
        echo "UNREADABLE:io_error"
        return 0
    fi
    local out
    out="$(_integration_glue state "$file")" || true
    # The glue's grammar approximates Git's; the branch-valued fields also go
    # through `git check-ref-format --branch`, the same check the setters use,
    # so a hand-written `HEAD` is malformed on the read path too.
    case "$out" in
        DECLARED:*|LANDING:*)
            local rest field i=0 v
            rest="${out#*:}"
            [[ "$out" == LANDING:* ]] && rest="$(cut -d'|' -f4- <<<"$rest")"
            for field in integration_branch integration_base integration_target; do
                i=$((i + 1))
                v="$(cut -d'|' -f"$i" <<<"$rest")"
                if ! git check-ref-format --branch "$v" >/dev/null 2>&1; then
                    echo "INCONSISTENT:malformed_branch:$field"
                    return 0
                fi
            done
            ;;
    esac
    printf '%s\n' "$out"
    return 0
}

# integration_frontmatter_unmentioned <file> -- 0 when neither reader can see an
# integration key: the file has no frontmatter in either reader's sense (first
# line not exactly `---`), or its frontmatter contains neither the text
# `integration` nor a backslash (an escape could spell the key). 1 otherwise.
# Lines are split the way task_yaml's reader splits them (Python universal
# newlines: \n, \r\n and a lone \r), so a CRLF file's `---\r` delimiter
# opens a frontmatter here too.
integration_frontmatter_unmentioned() {
    local file="$1"
    [[ -r "$file" ]] || return 0
    # Process substitution, not a pipe: awk exits early, and under a caller's
    # pipefail the SIGPIPE'd tr would fail the check at random.
    LC_ALL=C awk '
        NR == 1 { if ($0 != "---") exit; next }
        $0 == "---" { exit }
        index($0, "integration") || index($0, "\\") { hit = 1; exit }
        END { exit hit ? 1 : 0 }
    ' < <(LC_ALL=C tr '\r' '\n' < "$file")
}

# integration_landing_check <parent_id> <parent task file>
#   May this parent be completed? The caller side of `aitask_integration.sh
#   landing-check` (its answer, one line: NONE, LANDED:..., NOT_LANDED:...), for the
#   scripts that complete a task. A file that never mentions integration is
#   answered here, so an ordinary task does not start the helper. 1 = unknown.
integration_landing_check() {
    if integration_frontmatter_unmentioned "$2"; then
        echo NONE
        return 0
    fi
    "$_AIT_INTEGRATION_LIB_DIR/../aitask_integration.sh" landing-check "$1"
}

# integration_not_landed_help <parent_id> <branch>|<target>|<reason>
#   What a user can do about a parent that must not be completed yet.
integration_not_landed_help() {
    local branch target reason
    IFS='|' read -r branch target reason <<<"$2"
    case "$reason" in
        not_in_target|commit_or_target_unknown)
            cat <<EOF
t$1 is recorded as landed, but the local branch '$target' does not contain its commit ($reason).
  It was probably landed in another clone. Bring '$target' up to date, then try again.
EOF
            return 0 ;;
        changed_in_this_call)
            cat <<EOF
t$1 cannot be Done with these integration fields: '$branch' has to be merged into '$target' first, and nothing has checked that yet.
  Nothing was written. Change the integration fields in a call of their own, while the task is not Done. Then merge and finish:  /aitask-pick $1
EOF
            return 0 ;;
    esac
    cat <<EOF
t$1 is not complete: its integration branch '$branch' has not been merged into '$target' ($reason).
  Merge it and finish the task:  /aitask-pick $1
EOF
    if [[ "$reason" == no_record ]]; then
        cat <<EOF
  If it never had children, or the work is abandoned, remove the declaration first.
  An existing branch is kept:
    ./.aitask-scripts/aitask_update.sh --batch $1 --integration-branch "" --integration-base "" --integration-target "" --commit
EOF
    fi
}

# integration_preflight <file> <interprets> <branch> <base> <target> <landing>
#   Run before ANY side effect of a call that will rewrite <file> with the
#   line-oriented writer. 0 = safe to rewrite; 1 = refuse, the reason printed on
#   stdout (callers: `msg=$(integration_preflight ...) || die "$msg"`).
#   <interprets> true|false: the call sets or validates integration metadata (a
#   non-empty --integration-* value, --xdeprepo/--xdeps); it always needs the
#   parser. The four values are what the line parser read from <file>, i.e. what
#   the writer will re-emit. Without the parser, a call that does not interpret,
#   with the rollout gate off, takes the compatibility fallback (OK).
#   On a parser-confirmed rewrite it prints one `PARSED:<parsed>` line (see the
#   glue's agree mode); on the fast path and the fallback it prints nothing.
integration_preflight() {
    local file="$1" interprets="${2:-false}" out
    shift 2 || shift $#
    [[ -f "$file" ]] || return 0
    if [[ "$interprets" != true ]] && integration_frontmatter_unmentioned "$file"; then
        return 0
    fi
    out="$(_integration_glue agree "$file" "${1:-}" "${2:-}" "${3:-}" "${4:-}")" || true
    case "$out" in
        AGREE:*) printf 'PARSED:%s\n' "${out#AGREE:}"; return 0 ;;
        DISAGREE)
            echo "integration fields: in $file the YAML parser and this writer read the integration_* fields differently (quoted or escaped keys, YAML-only line breaks, or an integration_* line inside another value); rewrite them as plain 'key: value' lines"
            return 1 ;;
        UNREADABLE:parser_unavailable)
            if [[ "$interprets" != true && "${AIT_INTEGRATION_PREVIEW:-}" != "1" ]]; then
                return 0
            fi
            echo "integration fields: cannot check $file without python3 and PyYAML (parser_unavailable)"
            return 1 ;;
        *)
            echo "integration fields: the frontmatter of $file cannot be read by the YAML parser (${out#UNREADABLE:}); fix it before updating this task"
            return 1 ;;
    esac
}
