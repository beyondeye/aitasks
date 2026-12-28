#!/usr/bin/env bash
# aitask_priority.sh - selection, evidence, question order and save for
# `/aitask-priority`. The judgement itself stays with the agent.
#
#   resolve [--from args|user|conversation] <id>...
#   resolve --run <task id>       the follow-ups that finished run created
#   facts <id>...                 current priority, SHOWN token, direct relations
#   context <id>...               the project around these tasks
#   order                         stdin: <id>|<level>|<sure|unsure>|<facts|user:<key>>
#   save <id> --shown <token> --priority <level> --reasons <kind,...>
#                                 stdin: the explanation. Commits that one task file.
#
# Assessments kept as questions in the sitrep list (lib/priority_pending.py):
#
#   pending [<id>...]             the follow-ups of finished runs and their state, or
#                                 these tasks with what is stored about them
#   pending --questions|--summary what waits for the user, in asking order | counts
#   pending --batch <n> [--run <task id>]... [--skip <id>,...]
#                                 which ones to assess next, oldest first
#   keep <id> --assessed <token> --priority <level> --reasons <kind,...>
#        --sure|--unsure --depends-on facts|user:<key>
#        [--named <id>=<status>/<level>/<state>,...]
#                                 stdin: WHY:, SCOPE:, UNCHECKED:, TEXT:, DUPLICATE:
#                                 and OTHER:<level>: lines. Changes no task
#   settle                        close the questions that are decided by now
#
# Every verb prints KEY:value lines with percent-encoded text (%25 %0D %0A %7C).
# Exit: 0 for every answer, refusals included; 2 for a malformed call.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/python_resolve.sh
source "$SCRIPT_DIR/lib/python_resolve.sh"

PY="$(require_ait_python)"
case "${1:-}" in
    pending|keep|settle) module=priority_pending.py ;;
    *) module=priority_assess.py ;;
esac
exec "$PY" "$SCRIPT_DIR/lib/$module" "$@"
