#!/usr/bin/env bash
# aitask_shadow_rule_apply.sh - Save a reviewed Codex approval rule. USER-RUN ONLY (t2419).
#
# The aitask-shadow `>ap` capability prints this command (with every argument
# spelled out) when the user picks "Save for this project" or "Save for my
# user". The USER runs it in their own terminal. The shadow never runs it, and
# it must never be added to any agent allowlist (aitask_audit_wrappers.sh
# reports it if it is). The workflow relies on the user running it and
# answering its prompt.
#
# What it does (lib/shadow_approval.py `apply`):
#   1. Refuses unless stdin AND stdout are a terminal (APPLY_REFUSED:not_interactive,
#      exit 3). This rejects non-interactive runs such as an agent's ordinary
#      captured tool call; it does not prove a person is typing (see Limit).
#   2. Re-checks the rule: the generic-launcher floor, a match / not-match /
#      admitted example, the user-scope shape rule, and that the evidence it
#      carries is consistent (script hash, the command inside the script).
#   3. Recomputes the destination in YOUR environment; if it differs from the
#      previewed --dest it asks you to type `use-current` first. That choice
#      never writes by itself.
#   4. Resolves `codex` on your PATH and shows its path before running it.
#   5. For a live-dialog source, re-captures the followed pane and compares the
#      command, Environment, pane cwd and socket. Only an unchanged live dialog
#      accepts a plain `y`; anything changed or unverifiable needs `confirm`.
#      A `y` is re-checked once more just before the write.
#   6. Shows the rule, destination, what else it allows, the source command and
#      context, and the validator; writes only after the required answer.
#   7. Appends under a per-destination lock, validates the whole new file with
#      that `codex`, and replaces the old file atomically.
#
# Outcome lines: APPLIED:<path> | APPLY_NOOP:<path> | APPLY_DECLINED[:<why>] |
#   APPLY_REFUSED:<why> | APPLY_ERROR:<why>.  Exit 0 written/no-op, 3 refused,
#   4 declined, 5 error. A written rule takes effect after Codex restarts.
#
# Limit: the terminal check is isatty(), not proof of a person: a program that
# drives a pseudo-terminal (as this script's own tests do) can answer it. Nor
# can it stop an agent that ignores the flow and edits rules files with its own
# shell. What keeps the agent out is the workflow: the shadow skill forbids
# running this command or writing rules files, and no allowlist names it.
#
# Usage: printed in full by `aitask_shadow_approval.sh handoff` (APPLY_COMMAND:).

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/terminal_compat.sh
source "$SCRIPT_DIR/lib/terminal_compat.sh"
# shellcheck source=lib/python_resolve.sh
source "$SCRIPT_DIR/lib/python_resolve.sh"

case "${1:-}" in
    -h|--help) sed -n '2,/^$/p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
esac

python="$(require_ait_python)"
exec "$python" "$SCRIPT_DIR/lib/shadow_approval.py" apply "$@"
