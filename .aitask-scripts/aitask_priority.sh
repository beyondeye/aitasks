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
# Every verb prints KEY:value lines with percent-encoded text (%25 %0D %0A %7C).
# Exit: 0 for every answer, refusals included; 2 for a malformed call.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/python_resolve.sh
source "$SCRIPT_DIR/lib/python_resolve.sh"

PY="$(require_ait_python)"
exec "$PY" "$SCRIPT_DIR/lib/priority_assess.py" "$@"
