#!/usr/bin/env bash

# aitask_claims.sh - Declared file claims (advisory overlap signal).
#
#   declare <id> [--approved [--expect-plan-sha256 <hex>]]
#                               write the task's declaration from its plan's
#                               `## Files to change` list. With the digest the
#                               attended approval recorded for the plan, approval
#                               is granted only while the plan still has those
#                               bytes; otherwise APPROVAL_SKIPPED:<id>|plan_changed
#   add <id> <path>...          add runtime entries (proposed); never edits the plan
#   restamp <id>                re-declare; stamp approval ONLY when the plan equals
#                               the approved question-store snapshot
#   clear <id>                  remove the declaration (and nothing else)
#   show <id>                   the effective claim
#   path <path> [--checkout K]  every declaration touching a path
#   scan [--max-age N] [--wait S] [--refresh-timeout T]
#                               one verdict per live task (TASK:/PAIR:/UNCLAIMED:/SCAN:)
#
# Advisory only: nothing here blocks, sends keys or stops an agent. Contract:
# aidocs/framework/file_claims.md.
#
# The store lives in the MAIN checkout (`.aitask-gates/<id>/claims/`), so a call
# from a linked worktree reads and writes the same claims as every other one.
#
# EXIT STATUS: every content state exits 0; misuse exits 2; a refused or busy
# store exits 1 with CLAIMS_ERROR:<reason>.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/aitask_path.sh
source "$SCRIPT_DIR/lib/aitask_path.sh"
# shellcheck source=lib/python_resolve.sh
source "$SCRIPT_DIR/lib/python_resolve.sh"
# shellcheck source=lib/data_symlinks.sh
source "$SCRIPT_DIR/lib/data_symlinks.sh"

if ! ait_main_worktree_root "$PWD" --same-repo; then
    echo "CLAIMS_ERROR:no_main_root"
    exit 1
fi
root="$AIT_WT_MAIN_ROOT"

PYTHON="$(require_ait_python)"

if [[ "${1:-}" == "restamp" ]]; then
    if [[ $# -ne 2 ]]; then
        echo "usage: ait claims restamp <id>" >&2
        exit 2
    fi
    id="$2"
    # One approval-check, read here and handed to Python, which compares the
    # occurrence's snapshot with the single plan buffer it reads itself. The
    # project and state directory are the ones aitask_gate.sh's question-store
    # delegate uses, so both address the same occurrences.
    check_out="$("$SCRIPT_DIR/aitask_gate.sh" approval-check "$id" plan_approved 2>/dev/null || true)"
    approval_line=""
    while IFS= read -r line; do
        if [[ "$line" == APPROVAL:* ]]; then
            approval_line="$line"
            break
        fi
    done <<<"$check_out"
    questions_project="$(cd "$(dirname "${TASK_DIR:-aitasks}")" 2>/dev/null && pwd -P || true)"
    questions_state="${AIT_QUESTIONS_STATE_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/aitasks/questions}"
    exec "$PYTHON" "$SCRIPT_DIR/lib/file_claims.py" --root "$root" restamp "$id" \
        --approval-line "$approval_line" \
        --questions-project "$questions_project" \
        --questions-state "$questions_state"
fi

exec "$PYTHON" "$SCRIPT_DIR/lib/file_claims.py" --root "$root" "$@"
