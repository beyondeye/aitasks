#!/usr/bin/env bash
# aitask_trail.sh - `ait trail`: read-only questions about implementation
# trails, for agents and people (t2540).
#
# Usage:
#   ait trail member-of <id> [<id>...] [--format lines|human]
#       Which of this project's trails each task is in. Ids: 2523, t2523,
#       2525_1, proj#42.
#   ait trail next <handle>
#       Every member of the trail that has not landed, in the trail's stored
#       order, with its live status and readiness, plus the trail's current
#       title and drift verdict.
#   ait trail drift <handle>
#       Is the trail still current: CURRENT, or STALE with the reasons.
#   ait trail --help
#       This usage, then the line protocol of all three (what every line means).
#
#   <handle> is `art:trail-<id>`; `trail-<id>` is accepted and normalized.
#
# A thin front over aitask_trail_gather.sh (`membership`, `critical-path
# --open-members`, `drift`, `protocol`). That helper validates the ids and owns
# the protocol text, which `--help` prints from it, so the two cannot disagree.
# Nothing here writes: creating or refreshing a trail is /aitask-trail.
#
# Exit: whatever the gatherer returns (0 for every answer, including a lone
# ERROR: line; 3 on an infrastructure failure), 2 for a usage error here.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GATHER="$SCRIPT_DIR/aitask_trail_gather.sh"

usage_text() {
    cat <<'EOF'
Usage:
  ait trail member-of <id> [<id>...] [--format lines|human]
      Which of this project's trails each task is in.
      Ids: 2523, t2523, 2525_1, proj#42.
  ait trail next <handle>
      The members still to land, in the trail's order, with live status,
      readiness, the trail's current title and its drift verdict.
  ait trail drift <handle>
      Is the trail still current: CURRENT, or STALE with the reasons.
  ait trail --help
      This text, then the line protocol of all three.

<handle> is art:trail-<id> (trail-<id> is accepted). All three are read-only;
create or refresh a trail with /aitask-trail.
EOF
}

usage_error() {
    printf 'ait trail: %s\n\n' "$1" >&2
    usage_text >&2
    exit 2
}

# One trail handle operand: refused when missing or dash-leading (a flag is
# never a handle), normalized to art:<trail-id>.
HANDLE=""
take_handle() {
    local verb="$1"; shift
    [[ $# -eq 1 ]] || usage_error "$verb takes exactly one trail handle"
    case "$1" in
        ""|-*) usage_error "$verb takes a trail handle, got '${1}'" ;;
        art:*) HANDLE="$1" ;;
        *)     HANDLE="art:$1" ;;
    esac
}

verb="${1:-}"
[[ $# -gt 0 ]] && shift

case "$verb" in
    member-of)
        format=""
        ids=()
        while [[ $# -gt 0 ]]; do
            case "$1" in
                --format)
                    [[ $# -ge 2 ]] || usage_error "--format needs lines or human"
                    case "$2" in
                        lines|human) format="$2" ;;
                        *) usage_error "--format takes lines or human, got '$2'" ;;
                    esac
                    shift 2
                    ;;
                --format=*)
                    case "${1#--format=}" in
                        lines|human) format="${1#--format=}" ;;
                        *) usage_error "--format takes lines or human, got '${1#--format=}'" ;;
                    esac
                    shift
                    ;;
                -*) usage_error "unknown flag '$1'" ;;
                *)
                    # A comma would split one operand into several ids in the
                    # gatherer's --tasks list; ask for separate operands.
                    [[ "$1" != *,* ]] || usage_error "give ids as separate arguments, not '$1'"
                    ids+=("$1")
                    shift
                    ;;
            esac
        done
        [[ ${#ids[@]} -gt 0 ]] || usage_error "member-of needs at least one task id"
        csv="$(IFS=,; printf '%s' "${ids[*]}")"
        if [[ -n "$format" ]]; then
            exec "$GATHER" membership --tasks "$csv" --format "$format"
        fi
        exec "$GATHER" membership --tasks "$csv"
        ;;
    next)
        take_handle next "$@"
        exec "$GATHER" critical-path --trail "$HANDLE" --open-members
        ;;
    drift)
        take_handle drift "$@"
        exec "$GATHER" drift --trail "$HANDLE"
        ;;
    -h|--help|help)
        [[ $# -eq 0 ]] || usage_error "--help takes no arguments"
        usage_text
        printf '\n'
        exec "$GATHER" protocol
        ;;
    "")
        usage_error "missing command"
        ;;
    *)
        usage_error "unknown command '$verb'"
        ;;
esac
