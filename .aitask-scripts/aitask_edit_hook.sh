#!/usr/bin/env bash
# aitask_edit_hook.sh [codex] - PostToolUse hook: record a finished edit.
#
# Opt-in. `ait setup --with-edit-capture` adds it to .claude/settings.json for
# Claude Code's Edit and Write tools, without an argument.
# `ait setup --with-codex-edit-capture` adds it to .codex/config.toml for Codex's
# apply_patch, with the argument `codex`. It reads the event on stdin and stores
# the paths, the time, the session and the process identity in the claim store,
# where `ait who-edits` finds them. No file content is stored.
#
# It must never disturb the agent: it ALWAYS exits 0 and prints nothing on
# stdout. An edit that cannot be recorded costs one line on stderr.
# AIT_EDIT_CAPTURE=0 in the agent's environment turns it off.

set -uo pipefail

# First, so the time is close to the edit. Empty on bash 3.2; Python then reads
# the clock itself.
export AIT_EDIT_HOOK_AT="${EPOCHREALTIME:-}"

[[ "${AIT_EDIT_CAPTURE:-1}" != "0" ]] || exit 0

case "${1:-}" in
    "")    AGENT=claudecode ;;
    codex) AGENT=codex ;;
    *)     echo "aitask_edit_hook: unknown agent; this edit was not recorded" >&2; exit 0 ;;
esac

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd -P)" || exit 0
# shellcheck source=lib/python_resolve.sh
source "$SCRIPT_DIR/lib/python_resolve.sh" 2>/dev/null || exit 0
PYTHON="$(resolve_python 2>/dev/null)" || PYTHON=""
if [[ -z "$PYTHON" ]]; then
    echo "aitask_edit_hook: no Python found; this edit was not recorded" >&2
    exit 0
fi

PYTHONDONTWRITEBYTECODE=1 "$PYTHON" "$SCRIPT_DIR/lib/edit_observations.py" \
    capture "$(dirname "$SCRIPT_DIR")" "$AGENT" >/dev/null
exit 0
