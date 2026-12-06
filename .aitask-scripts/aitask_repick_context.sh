#!/usr/bin/env bash
# aitask_repick_context.sh - agent-side front for the "Re-pick with context"
# handoff (t2392). A re-picked agent uses it to find, read, leak-check and
# release the prior-session digest that the restore engine built for it.
#
# Verbs (the whole agent surface; anything else exits 2 before Python starts):
#   status <task_id>                 PRIOR_CONTEXT:<record>|<nonce>|<sources>|<created_at>|<bytes>|<truncation>
#                                    or NO_PRIOR_CONTEXT:<reason>; exit 0
#   show <task_id>                   the digest (exit 0), or NO_PRIOR_CONTEXT:<reason> (exit 1)
#   leak-check <task_id> <file>...|--stdin
#                                    LEAK:<file>|<line> / UNREADABLE:<file> lines, or CLEAN;
#                                    NO_PRIOR_CONTEXT:<reason> when there is no handoff; exit 0
#   release <task_id>                RELEASED:<record>|<nonce> or NOOP:<reason>; exit 0
#   sweep                            remove expired handoffs and abandoned staging
#
# The handoff is found ONLY from this process's own environment
# (AITASK_RESTORE_RECORD / AITASK_RESTORE_NONCE); it never scans for "the
# latest" digest. Without AITASK_RESTORE_CONTEXT=1 the four task verbs answer
# from the environment check alone, in shell builtins, and start nothing — the
# workflow calls `status` on every pick.
#
# The internal verbs of lib/repick_context.py (build, publish, discard) are run
# by the restore engine through the Python entry point directly and are
# deliberately NOT reachable from here.
set -euo pipefail

case "${1:-}" in
    status|leak-check)
        [[ "${AITASK_RESTORE_CONTEXT:-}" == "1" ]] || { echo "NO_PRIOR_CONTEXT:not_requested"; exit 0; }
        ;;
    show)
        [[ "${AITASK_RESTORE_CONTEXT:-}" == "1" ]] || { echo "NO_PRIOR_CONTEXT:not_requested"; exit 1; }
        ;;
    release)
        [[ "${AITASK_RESTORE_CONTEXT:-}" == "1" ]] || { echo "NOOP:not_requested"; exit 0; }
        ;;
    sweep)
        ;;
    *)
        echo "usage: aitask_repick_context.sh status <task> | show <task> | leak-check <task> <file>...|--stdin | release <task> | sweep" >&2
        exit 2
        ;;
esac

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/python_resolve.sh disable=SC1091
source "$SCRIPT_DIR/lib/python_resolve.sh"

exec "$(require_ait_python)" "$SCRIPT_DIR/lib/repick_context.py" "$@"
