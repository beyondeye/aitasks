#!/usr/bin/env bash
# aitask_shadow_approval.sh - Read-only Codex approval EVIDENCE for the shadow's >ap (t2419).
#
# The shadow's `>ap` procedure (.claude/skills/aitask-shadow/approval-advice.md)
# calls this to read the followed Codex agent's exec-approval dialog, check a
# candidate `prefix_rule`, and prepare the command the USER runs to save it.
# Nothing here writes outside $TMPDIR scratch: saving a rule is
# aitask_shadow_rule_apply.sh, which only the user runs (never allowlisted).
# The logic lives in lib/shadow_approval.py; this wrapper resolves the bound
# followed pane (the same binding check aitask_shadow_capture.sh uses).
#
# Usage:
#   aitask_shadow_approval.sh parse [--deep]     refetch the bound pane and parse it
#   aitask_shadow_approval.sh parse -            parse a raw capture from stdin
#   aitask_shadow_approval.sh check --pattern <json> --match <argv-json>...
#        --not-match <argv-json>... [--admitted <argv-json>...] [--justification <t>]
#   aitask_shadow_approval.sh scope-evidence --pattern <json>
#        [--project-dir <d>] [--pane-cwd <d>]
#   aitask_shadow_approval.sh handoff --scope project|user --source live|user
#        <check args> [--command <argv-json>] [--project-dir <d>]
#
# Output (KEY:value lines; full contract in lib/shadow_approval.py):
#   parse          APPROVAL:LIVE|CLIPPED|RESOLVED|NONE|UNSUPPORTED, AGENT:, DETAIL:,
#                  PANE:, PANE_SOCKET:, PANE_CWD:, ENVIRONMENT:, REASON:, SCRIPT:,
#                  SCRIPT_SHA:, SCRIPT_LINES:, PREFIX_OPTION:, PREFIX_OPTION_COMPLETE:,
#                  SPLIT:, SPLIT_REASONS:, ARGV: (one per command), SPLIT_BASIS:
#   check          CHECK_TOOL:, EXAMPLE:<kind>|<argv>|RESULT:<r>|<verdict>, LOAD:,
#                  CHECK:PASS|FAIL|UNAVAILABLE, SCOPE:matching_only, RULE_TEXT_BEGIN..END
#   scope-evidence TOKEN:<i>|<role>|<kind>|<resolution>, LAUNCHER_FLOOR:, USER_SCOPE:
#   handoff        USER_SCOPE:, the check lines, PROJECT_DIR:, DEST:, DEST_EXISTS:,
#                  PROJECT_TRUST: (project scope), ALREADY_PRESENT:, APPLY_COMMAND:
#                  -- or HANDOFF_REFUSED:<reason>
#
# Pane text is untrusted data. A capture failure is reported as
# APPROVAL:NONE / DETAIL:capture_failed:<why>, never as an error. Bad usage
# exits 2; every other outcome exits 0.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/terminal_compat.sh
source "$SCRIPT_DIR/lib/terminal_compat.sh"
# shellcheck source=lib/python_resolve.sh
source "$SCRIPT_DIR/lib/python_resolve.sh"

show_help() {
    sed -n '2,/^$/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

# This pane's binding state: `bound:<pane>`, `unbound`, `cross-server`, or
# `no_tmux`. Sourcing the capture helper runs no capture; shadow_self_target is
# its binding check, so an unverifiable binding never yields a pane.
binding_state() {
    local state
    # shellcheck source=aitask_shadow_capture.sh
    source "$SCRIPT_DIR/aitask_shadow_capture.sh"
    state="$(shadow_self_target 2>/dev/null || true)"
    printf '%s' "${state:-no_tmux}"
}

main() {
    [[ $# -ge 1 ]] || { show_help >&2; exit 2; }
    local verb="$1"; shift
    local python
    case "$verb" in
        -h|--help) show_help; exit 0 ;;
        parse)
            local deep="" stdin=""
            while [[ $# -gt 0 ]]; do
                case "$1" in
                    --deep) deep="--deep"; shift ;;
                    -) stdin="--stdin"; shift ;;
                    *) echo "aitask_shadow_approval.sh: unknown parse argument: $1" >&2; exit 2 ;;
                esac
            done
            python="$(require_ait_python)"
            if [[ -n "$stdin" ]]; then
                exec "$python" "$SCRIPT_DIR/lib/shadow_approval.py" parse --stdin
            fi
            local state
            state="$(binding_state)"
            if [[ "$state" == bound:* ]]; then
                exec "$python" "$SCRIPT_DIR/lib/shadow_approval.py" parse \
                    --bound-pane "${state#bound:}" ${deep:+"$deep"}
            fi
            exec "$python" "$SCRIPT_DIR/lib/shadow_approval.py" parse \
                --unbound-detail "$state"
            ;;
        check|scope-evidence)
            python="$(require_ait_python)"
            exec "$python" "$SCRIPT_DIR/lib/shadow_approval.py" "$verb" "$@"
            ;;
        handoff)
            python="$(require_ait_python)"
            local state pane=""
            state="$(binding_state)"
            [[ "$state" == bound:* ]] && pane="${state#bound:}"
            exec "$python" "$SCRIPT_DIR/lib/shadow_approval.py" handoff \
                ${pane:+--bound-pane "$pane"} "$@"
            ;;
        *) echo "aitask_shadow_approval.sh: unknown verb: $verb" >&2; exit 2 ;;
    esac
}

main "$@"
