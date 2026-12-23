#!/usr/bin/env bash
# aitask_who_edits.sh - `ait who-edits`: who has been changing this file?
#
#   ait who-edits [--fetch] -- <path>
#
# Prints, each kind separately: edits observed by the opt-in Claude Code hook
# (aitask_edit_hook.sh), plan declarations (`ait claims`), the file's Git state,
# and other task worktrees that change it. Advisory: it blocks nothing.
#
# READ-ONLY AND OFFLINE. Without --fetch no network is used and nothing is
# written, not even an object of a partial clone. --fetch reads the remote's
# lock branch; it may add objects but moves no ref.
#
# EXIT STATUS: 0 for every answer, 2 for misuse, 1 when the main checkout
# cannot be found.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=lib/aitask_path.sh
source "$SCRIPT_DIR/lib/aitask_path.sh"
# shellcheck source=lib/python_resolve.sh
source "$SCRIPT_DIR/lib/python_resolve.sh"

PYTHON="$(require_ait_python)"
export PYTHONDONTWRITEBYTECODE=1
exec "$PYTHON" "$SCRIPT_DIR/lib/edit_observations.py" lookup \
    "$(dirname "$SCRIPT_DIR")" "${AIT_INVOCATION_PWD:-$PWD}" "$@"
