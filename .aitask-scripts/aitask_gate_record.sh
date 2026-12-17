#!/usr/bin/env bash
# aitask_gate_record.sh - Record a workflow checkpoint into the gate ledger
# AND persist it so the gate state is visible from every PC (t635_2, Phase 1).
#
# Thin best-effort wrapper used by task-workflow's checkpoint recording (gated
# behind the `record_gates` execution-profile key). It:
#   1. appends a gate-run block via aitask_gate.sh (the substrate from t635_1), then
#   2. commits the single task file path-scoped via `task_git` and best-effort
#      pushes via `task_push` (task_utils.sh) so other machines/sessions see it.
#
# DESIGN: this is purely additive bookkeeping for the attended-mode D2 seed.
# It is best-effort and exits 0 on every recording or git failure — those must
# never block the workflow the user is driving. The single exception is exit 3
# (`GATE_RECORD_REFUSED:<gate>` on stdout): an attended Codex session tried to
# record a human approval without a receipt it may claim. See `append` in
# aitask_gate.sh. Concurrency is bounded by
# the per-task lock the workflow already holds (only the lock-holder records a
# task's gates) plus aitask_gate.sh's own append lock; the commit stages only
# the one task file ("stage specific paths only", per the shared aitask-data
# branch reconciliation rules).
#
# Usage:
#   aitask_gate_record.sh <task-id> <gate> <status> [k=v ...]
#   aitask_gate_record.sh --only-if-archived-by <commit> <task-id> <gate> <status> [k=v ...]
#
# The guarded form (the workflow-end record) is append-only and never commits
# anything but the exact bytes its writer produced — see record_guarded.
#
# <status>: pass | fail | pending | running | skip | error
# Keys are forwarded verbatim to `aitask_gate.sh append` (run/attempt/duration/
# type on the marker line; verifier/result/log/note in the body).

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/terminal_compat.sh
source "$SCRIPT_DIR/lib/terminal_compat.sh"
# shellcheck source=lib/task_utils.sh
source "$SCRIPT_DIR/lib/task_utils.sh"

TASK_DIR="${TASK_DIR:-aitasks}"

show_help() {
    cat <<'EOF'
Usage: aitask_gate_record.sh <task-id> <gate> <status> [k=v ...]
       aitask_gate_record.sh --only-if-archived-by <commit> <task-id> <gate> <status> [k=v ...]

Record a workflow checkpoint into the task's gate ledger and persist it so the
gate state is visible from every PC. Best-effort: always exits 0.

Steps:
  1. aitask_gate.sh append <task-id> <gate> <status> [k=v ...]
  2. commit the task file (path-scoped) and best-effort push to the data branch.

<status>: pass | fail | pending | running | skip | error
Keys: run, attempt, duration, type (marker line);
      verifier, result, log, note (body lines).

Guarded form (--only-if-archived-by <commit>): records only `workflow_done
pass` (any other gate or status is refused). It appends only to a loose
archived task whose path is clean (index and worktree equal HEAD, file mode
included) and whose
archival_id matches the one <commit> wrote, then commits
that file only if its content is exactly what the writer produced. Prints the
writer's GATE_APPEND_SKIPPED / GATE_APPEND_INCOMPLETE line, or
GATE_RECORD_UNCOMMITTED:<reason> when the block was written but not committed.

Example:
  aitask_gate_record.sh 42 plan_approved pass type=human
EOF
}

# Test seam between the recorder's re-verify and its commit. Active only with
# BOTH the env var and the marker file in the lock base, like
# task_utils.sh's _ait_commit_scoped_seam_pregit; the env var alone is inert.
_gate_record_seam_post_verify() {
    [[ -n "${AIT_GATE_RECORD_SEAM_POST_VERIFY:-}" ]] || return 0
    local base
    base="$(dirname "$(ait_lock_dir data_index)")" || return 0
    [[ -f "$base/.ait_gate_record_test_seams" ]] || return 0
    warn "gate-record: TEST SEAM ACTIVE - running post_verify hook"
    eval "$AIT_GATE_RECORD_SEAM_POST_VERIFY" || true
    return 0
}

# record_guarded <commit> <task-id> <gate> <status> [k=v ...]
#
# 1. `aitask_gate.sh append --only-if-archived-by` appends one block, or skips.
# 2. On GATE_APPENDED:<path>|<blob>, the path the writer used is re-verified —
#    never re-resolved by id: it is still the loose archived file the task
#    resolves to, and it hashes to <blob>. Anything else means another writer
#    touched it; the worktree is left as it is (their edit stays intact) and
#    nothing is committed or pushed.
# 3. The commit stages nothing in the shared index: `commit --only --edit`
#    builds its own temporary index, and lib/gate_record_candidate_check.sh, run
#    as the editor, aborts it unless that index holds exactly <blob>.
# 4. Push only after a commit. Always returns 0.
record_guarded() {
    local commit="$1" task_id="$2" gate="$3"
    shift
    local line
    line="$("$SCRIPT_DIR/aitask_gate.sh" append --only-if-archived-by "$commit" "$@" 2>/dev/null)" \
        || line="GATE_APPEND_SKIPPED:writer_failed"
    case "$line" in
        GATE_APPENDED:*) ;;
        GATE_APPEND_SKIPPED:* | GATE_APPEND_INCOMPLETE:*) echo "$line"; return 0 ;;
        *) echo "GATE_APPEND_SKIPPED:writer_failed"; return 0 ;;
    esac
    local rest="${line#GATE_APPENDED:}"
    local file="${rest%|*}" blob="${rest##*|}"
    task_id="${task_id#t}"

    local resolved="" actual=""
    resolved="$(resolve_task_file "$task_id" 2>/dev/null)" || resolved=""
    if [[ ! -f "$file" ]] \
            || ! task_file_is_loose_archived "$task_id" "$file" \
            || [[ "$resolved" != "$file" ]]; then
        echo "GATE_RECORD_UNCOMMITTED:target_changed"
        return 0
    fi
    actual="$(task_git hash-object -- "$file" 2>/dev/null)" || actual=""
    if [[ -z "$actual" || "$actual" != "$blob" ]]; then
        echo "GATE_RECORD_UNCOMMITTED:target_changed"
        return 0
    fi
    # `commit --only` rewrites the path's index entry: a staged-only edit made
    # since the writer's clean check would be lost, so the entry must still be
    # HEAD's blob.
    local head_blob="" idx_blob=""
    head_blob="$(task_git rev-parse -q --verify "HEAD:${file}" 2>/dev/null)" || head_blob=""
    idx_blob="$(task_git ls-files -s -- "$file" 2>/dev/null \
        | awk 'NR == 1 && $3 == 0 { b = $2 } NR > 1 { b = "" } END { print b }')" || idx_blob=""
    if [[ -z "$head_blob" || "$idx_blob" != "$head_blob" ]]; then
        echo "GATE_RECORD_UNCOMMITTED:target_changed"
        return 0
    fi
    # Modes, which blob ids do not carry: the index entry must not differ from
    # HEAD at all, and the worktree file must keep HEAD's mode (its content
    # differs by our block, so only the mode is compared). The commit candidate
    # is then held to that mode too.
    if ! task_git diff --cached --quiet HEAD -- "$file" >/dev/null 2>&1; then
        echo "GATE_RECORD_UNCOMMITTED:target_changed"
        return 0
    fi
    local head_mode="" wt_mode=""
    head_mode="$(task_git ls-tree HEAD -- "$file" 2>/dev/null | awk 'NR == 1 { print $1 }')" || head_mode=""
    wt_mode="$(task_git diff --raw HEAD -- "$file" 2>/dev/null | awk 'NR == 1 { print $2 }')" || wt_mode=""
    [[ -n "$wt_mode" ]] || wt_mode="$head_mode"
    if [[ -z "$head_mode" || "$wt_mode" != "$head_mode" ]]; then
        echo "GATE_RECORD_UNCOMMITTED:target_changed"
        return 0
    fi

    _gate_record_seam_post_verify

    # A wedged data worktree dies in the guard; keep that inside a subshell so
    # the recorder stays best-effort.
    if ! ( assert_data_worktree_clean commit -- "$file" ) >/dev/null 2>&1; then
        echo "GATE_RECORD_UNCOMMITTED:data_worktree_busy"
        return 0
    fi
    local top
    top="$(task_git rev-parse --show-toplevel 2>/dev/null)" || top=""
    if [[ -z "$top" ]]; then
        echo "GATE_RECORD_UNCOMMITTED:no_worktree"
        return 0
    fi
    # GIT_EDITOR is a shell command line: the helper path goes through a
    # variable so a project root containing spaces stays one word.
    # shellcheck disable=SC2016  # expanded by git's shell, not here
    if ! AIT_GRC_EDITOR="$SCRIPT_DIR/lib/gate_record_candidate_check.sh" \
            GIT_EDITOR='"$AIT_GRC_EDITOR"' \
            AIT_GRC_PATH="$file" AIT_GRC_BLOB="$blob" AIT_GRC_MODE="$head_mode" AIT_GRC_TOP="$top" \
            task_git commit --only --edit --quiet \
                -m "ait: Record ${gate} gate for t${task_id}" -- "$file" \
                >/dev/null 2>&1; then
        echo "GATE_RECORD_UNCOMMITTED:candidate_mismatch"
        return 0
    fi
    # No 2>/dev/null: task_push reports its own "not pushed" warning.
    ( task_push ) || true
    return 0
}

main() {
    case "${1:-}" in
        --help | -h | help | "") show_help; return 0 ;;
    esac

    if [[ "${1:-}" == "--only-if-archived-by" ]]; then
        shift
        if [[ $# -lt 4 || -z "${1:-}" ]]; then
            die "Usage: aitask_gate_record.sh --only-if-archived-by <commit> <task-id> <gate> <status> [k=v ...]"
        fi
        # The guarded path bypasses the attended-approval check: it records
        # the workflow-end observation and nothing else.
        [[ "$3" == "workflow_done" && "$4" == "pass" ]] || \
            die "--only-if-archived-by records only 'workflow_done pass' (got '$3 $4')"
        record_guarded "$@"
        return 0
    fi

    local task_id="${1:-}" gate="${2:-}" status="${3:-}"
    if [[ -z "$task_id" || -z "$gate" || -z "$status" ]]; then
        die "Usage: aitask_gate_record.sh <task-id> <gate> <status> [k=v ...] (try --help)"
    fi

    # 1. Append the gate-run block (best-effort — never block the workflow).
    local rc=0
    "$SCRIPT_DIR/aitask_gate.sh" append "$@" || rc=$?
    # The one outcome that is NOT best-effort: an attended Codex approval that
    # has no usable receipt. Nothing was recorded, and the caller must not act
    # as if the approval existed (t2281).
    if [[ "$rc" -eq 3 ]]; then
        echo "GATE_RECORD_REFUSED:${gate}"
        return 3
    fi
    if [[ "$rc" -ne 0 ]]; then
        warn "gate-record: append failed for t${task_id} gate '${gate}' — skipping persist"
        return 0
    fi

    # 2. Persist: commit the single task file path-scoped, then best-effort push.
    #    resolve_task_file returns the repo-relative aitasks/... path, which
    #    task_git resolves inside the data worktree (symlink-safe).
    local file
    if ! file="$(resolve_task_file "$task_id" 2>/dev/null)"; then
        warn "gate-record: could not resolve task file for t${task_id} — block appended but not committed"
        return 0
    fi

    task_git add -- "$file" 2>/dev/null || true
    task_git commit -m "ait: Record ${gate} gate for t${task_id}" -- "$file" 2>/dev/null || true
    # No 2>/dev/null here: task_push captures git's own noise internally, and
    # its stderr now carries the "N commit(s) not pushed" warning — muting it
    # would restore the silent-failure bug this call site depends on avoiding.
    task_push || true

    return 0
}

main "$@"
