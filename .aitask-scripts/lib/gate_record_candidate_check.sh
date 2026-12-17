#!/usr/bin/env bash
# gate_record_candidate_check.sh - GIT_EDITOR for aitask_gate_record.sh's guarded
# commit. Not a user command, and never an interactive editor.
#
# `git commit --only --edit -- <path>` stages <path> into a temporary index,
# then runs the editor on the commit message before it writes the commit. This
# helper is that editor: it leaves the message file (its argument) untouched
# and checks the candidate instead. In `$GIT_INDEX_FILE` (the temporary index
# git is about to commit) the entry for $AIT_GRC_PATH must be exactly the blob
# $AIT_GRC_BLOB — the bytes the guarded writer validated plus its own block —
# with HEAD's file mode $AIT_GRC_MODE. Anything else (index missing, entry
# missing, a different blob or mode because the file changed after the
# recorder's check) exits non-zero, and git aborts the commit without writing
# anything.
#
# Inputs (environment, set for the one commit command only):
#   AIT_GRC_PATH  the task file, relative to the worktree root
#   AIT_GRC_BLOB  the expected blob id
#   AIT_GRC_MODE  the expected file mode (HEAD's)
#   AIT_GRC_TOP   the worktree root the commit runs in
#   GIT_INDEX_FILE  set by git

set -uo pipefail

[[ -n "${AIT_GRC_PATH:-}" && -n "${AIT_GRC_BLOB:-}" && -n "${AIT_GRC_MODE:-}" && -n "${AIT_GRC_TOP:-}" ]] || exit 1
[[ -n "${GIT_INDEX_FILE:-}" && -f "$GIT_INDEX_FILE" ]] || exit 1

entry="$(git -C "$AIT_GRC_TOP" ls-files -s -- "$AIT_GRC_PATH" 2>/dev/null)" || exit 1
# One stage-0 entry: "<mode> <blob> 0\t<path>".
[[ -n "$entry" && "$entry" != *$'\n'* ]] || exit 1
read -r mode blob stage _rest <<<"$entry"
[[ "$stage" == "0" && "$blob" == "$AIT_GRC_BLOB" && "$mode" == "$AIT_GRC_MODE" ]] || exit 1
exit 0
