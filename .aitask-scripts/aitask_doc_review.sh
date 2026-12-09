#!/usr/bin/env bash
# aitask_doc_review.sh - the documentation review record (t2369).
#
# Answers "is the documentation this task is about to commit the revision that
# was reviewed?" for task-workflow Step 8 (.claude/skills/task-workflow/
# doc-review.md) and the docs_updated gate. Each review result is bound to the
# exact bytes reviewed, the guide they were reviewed against, and the
# implementation files the checked claims rest on.
#
# Design record (page states, key inputs, refusals, the frozen-copy rule):
#   aidocs/framework/doc_review_record.md
# Implementation: lib/doc_review_record.py.
#
# Usage (run from the work tree root; pages and the record are relative to it):
#   status <task-id> [--mark-presented|--against-presented] [-- <path>...]
#   begin <task-id>
#   snapshot <task-id> [--from <file>] -- <path>
#   digest -- <file>...
#         (each <file> repo-relative, checked like a --basis path; any other
#         form prints DIGEST_FAILED:invalid_path|<file>)
#   stamp <task-id> --review-key <k> --snapshot <sha> --level <v> --prose <v>
#         --reader <v> --claims <v> [--basis <sha>:<path>]...
#         [--unresolved-file <json>] [--claim-findings-file <json>]
#         [--source step8|gate:<run-id>] -- <path>
#   stamp-claims <task-id> --claims <v> [--basis <sha>:<path>]...
#         [--claim-findings-file <json>] -- <path>
#   (--claims findings:N needs exactly N entries in --claim-findings-file)
#   dispose <task-id> --unresolved-file <json> -- <path>
#   prior <task-id> -- <path>
#   since-task-commit <task-id> -- <path>...
#   stamp-deleted <task-id> --review-key <k> --prior <spec> --facts-file <json>
#         -- <path>
#   budget <task-id> [--spend <n>|--grant <n>]
#   guard <task-id> [--committing <path>]... [--committing-deleted <path>]...
#         [--receipt <session_id>:<receipt_id>] [-- <path>...]
#
# Every verb prints KEY:value lines and exits 0 -- read the lines, not the
# status -- EXCEPT `guard`, the one decision verb: it exits 0 only for
# GUARD:clean, so a commit can be chained behind it.
#
# State: $AIT_DOC_REVIEW_DIR (default .aitask-gates)/<task-id>/doc_review/.
# The guide and the review procedure are resolved against the repository THIS
# script lives in; a linked worktree therefore runs the main checkout's copy.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/python_resolve.sh
source "$SCRIPT_DIR/lib/python_resolve.sh"

PY="$(require_ait_python)"
exec "$PY" "$SCRIPT_DIR/lib/doc_review_record.py" "$@"
