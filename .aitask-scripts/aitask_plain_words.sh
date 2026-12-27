#!/usr/bin/env bash
# aitask_plain_words.sh - the cached plain-words task description store.
#
# One locked writer for `.aitask-plainwords/<task_id>/record.json` (local,
# git-ignored, pruned at archival). Design record: the contract, the
# known-evidence rule and the staleness table are in
# aidocs/framework/plain_words_store.md. Implementation:
# lib/plain_words_store.py (TUIs import its read_entry() directly).
#
# Verbs:
#   inputs <id> [--plan-draft <path> | --plan-capture [--partial]]
#   save <id> --basis <token> --producer <shadow|sitrep|priority> [--agent <s>]   (text on stdin)
#   observe <id> --expect-record <token> (--plan-draft <path> | --plan-capture [--partial])
#   show <id>
#   prune <id>
#
# Producer flow (lib/plain_words_flow.py; the shadow's `>t` / `>tr`): each
# answers exactly one ACTION: line plus fixed SAY: sentences, always exit 0
# (2 only for a malformed invocation):
#   begin <id> --mode show|refresh
#   prepare <id> --mode show|refresh --expect-task <T> --expect-record <R|->
#           [--plan-draft <path> | --plan-capture [--partial]]      (capture on stdin)
#   finish <id> --expect-task <T> --basis <token> --producer <shadow|sitrep|priority>
#          [--agent <s>] [--plan-draft <path>] [--attempt 1|2]      (text on stdin)
#   readback <id> --expect-task <T> [--had-text]
#
# Every verb prints KEY:value lines; field text is percent-encoded
# (%25 %0D %0A %7C). Exit: 0 ok (refusals included), 2 usage error,
# 3 LOCK_BUSY, 4 write error.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/python_resolve.sh
source "$SCRIPT_DIR/lib/python_resolve.sh"

PY="$(require_ait_python)"
exec "$PY" "$SCRIPT_DIR/lib/plain_words_store.py" "$@"
