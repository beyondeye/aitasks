#!/usr/bin/env bash
# aitask_fold_mark.sh - Mark fold relationships in task frontmatter
#
# Mirrors task-fold-marking.md:
#   1. Read primary's existing folded_tasks
#   2. Collect transitive folded_tasks from each new folded task (unless --no-transitive)
#   3. Write the full deduped list to primary via aitask_update.sh --batch --folded-tasks
#   4. For each new folded task: set status=Folded, folded_into=<primary>
#   4b. For each new folded task that is a child (e.g. 16_2): remove from its
#       original parent's children_to_implement (only when the parent still
#       lists it; a writer refusal rolls the whole fold back)
#   5. For each transitive task that still exists: set folded_into=<primary>
#       (a writer refusal rolls the whole fold back)
#   6. Commit via task_git (respects branch-mode task-data worktree)
#
# Structured stdout (one per line):
#   PRIMARY_UPDATED:<primary_id>
#   FOLDED:<id>
#   CHILD_REMOVED:<parent>:<child>   only when the parent listed the child
#   TRANSITIVE:<id>                  only for a transitive task that exists
#   COMMITTED:<short_hash>  |  AMENDED  |  NO_COMMIT
#
# RECORDS MEAN "STEP 6 REACHED A TERMINAL SUCCESS" (t1661). Steps 3-5b mutate
# the task files, but Step 6 can still roll the whole transaction back (a failed
# commit, or an amend the guard refuses). So the four per-mutation records above
# are BUFFERED as they happen and flushed only on one of Step 6's three terminal
# SUCCESS outcomes -- in emission order, immediately before the terminal record:
#
#   COMMITTED:<hash>  this fold's own commit was created
#   AMENDED           the fold was folded into the preceding commit
#   NO_COMMIT         no commit was created, and that is still a SUCCESS --
#                     either --commit-mode none (the caller commits the
#                     mutations itself) or a verified no-op (git reports these
#                     paths unchanged). Nothing was rolled back either way.
#
# So NO_COMMIT is a valid flush outcome, not a failure, and a record does NOT
# imply durable git history -- it means that mutation SURVIVED Step 6 and is on
# disk, committed or handed to the caller to commit. Every Step 6 rollback path
# dies without flushing, so a consumer never sees progress for a transaction
# that was undone. Add a new record via _fold_emit, never a bare `echo`.
#
# THE WHOLE RUN IS ONE TRANSACTION (t1668). The fold's file set is assembled and
# snapshotted BEFORE the first mutation, and an EXIT trap rolls back on any
# abort from that point through Step 6 -- a folded id with no task file, a
# failed attachment merge, a refused amend, a failed commit. So an empty record
# set now means what it looks like: nothing landed.
#
# The rollback restores each snapshotted path's PRE-FOLD state -- working-tree
# bytes AND index entry (every stage, so an unresolved merge round-trips) -- not
# HEAD. That distinction is load-bearing: the ad-hoc fold flow runs
# `aitask_fold_content.sh | aitask_update.sh --desc-file -` immediately before
# this script and does not commit, so the primary is routinely dirty (and may be
# staged) on entry, and an aborted fold may discard none of it.
#
# WHAT THIS DOES NOT BUY: a signal that bypasses the EXIT trap (SIGKILL, power
# loss) still leaves the mutations on disk. THE EXIT STATUS REMAINS
# AUTHORITATIVE: on a non-zero exit, check the worktree rather than trusting an
# empty record set.
#
# Usage:
#   aitask_fold_mark.sh [--no-transitive] [--commit-mode fresh|amend|none] \
#                      <primary_id> <folded_id1> [<folded_id2> ...]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/terminal_compat.sh
source "$SCRIPT_DIR/lib/terminal_compat.sh"
# shellcheck source=lib/task_utils.sh
source "$SCRIPT_DIR/lib/task_utils.sh"
# children_list_may_contain (Step 4b).
# shellcheck source=lib/frontmatter_keys.sh
source "$SCRIPT_DIR/lib/frontmatter_keys.sh"
# The shared transaction boundary (t1698). Sourced EAGERLY, unlike the ledger
# libs below: txn_snap_init runs at top level when the fold transaction is
# armed, long before Step 5b's lazy sources exist.
# shellcheck source=lib/txn_snapshot.sh
source "$SCRIPT_DIR/lib/txn_snapshot.sh"
# The per-blob attachment ledger libs (attachment_lock.sh + attachment_meta.sh)
# are sourced LAZILY in Step 5b — only when a folded task actually carries an
# attachment — so a plain fold needs neither lib present (keeps the common path
# and minimal test fixtures dependency-free).

# --- Structured-record buffer (t1661) ----------------------------------------
# Holds the Steps 3-5b records until Step 6 reaches a terminal success.
# See the "RECORDS MEAN ..." note in the header above.
# Deliberately defined here, ABOVE Step 6: tests/test_fold_mark.sh's
# install_prefix_commit_block excises Step 6 to rebuild t1599_2's pre-fix
# commit block, and that rebuild must not take the buffer with it.
_fold_records=()
_fold_emit() { _fold_records+=( "$1" ); }
_fold_flush_records() {
    local r
    for r in ${_fold_records[@]+"${_fold_records[@]}"}; do printf '%s\n' "$r"; done
    _fold_records=()
}
# --- end structured-record buffer --------------------------------------------

usage() {
    cat <<EOF
Usage: $0 [--no-transitive] [--commit-mode fresh|amend|none] <primary_id> <folded_id1> [...]

Marks each <folded_id> as folded into <primary_id>, updates the primary's
folded_tasks list, handles transitive folds, and optionally commits.

Options:
  --no-transitive       Do not chase each folded task's own folded_tasks field
  --commit-mode MODE    fresh (default), amend, or none
EOF
    exit 1
}

handle_transitive=true
commit_mode="fresh"
primary_id=""
folded_ids=()

while [[ $# -gt 0 ]]; do
    case "$1" in
        --no-transitive)
            handle_transitive=false
            shift
            ;;
        --commit-mode)
            [[ $# -ge 2 ]] || die "--commit-mode requires an argument"
            commit_mode="$2"
            shift 2
            ;;
        --help|-h)
            usage
            ;;
        -*)
            die "unknown flag: $1"
            ;;
        *)
            if [[ -z "$primary_id" ]]; then
                primary_id="$1"
            else
                folded_ids+=("$1")
            fi
            shift
            ;;
    esac
done

[[ -z "$primary_id" ]] && usage
[[ ${#folded_ids[@]} -eq 0 ]] && die "need at least one folded id"

# Validated HERE, before anything is resolved or mutated. The Step 6 case
# statement below still has a default arm, but reaching it would mean rolling
# back a transaction that never needed to start.
case "$commit_mode" in
    fresh|amend|none) ;;
    *) die "invalid --commit-mode: '$commit_mode' (expected fresh, amend, or none)" ;;
esac

primary_id="${primary_id#t}"

resolve_file_by_id() {
    local id="$1" file=""
    if [[ "$id" =~ ^([0-9]+)_([0-9]+)$ ]]; then
        local p="${BASH_REMATCH[1]}" c="${BASH_REMATCH[2]}"
        file=$(ls "$TASK_DIR"/t"${p}"/t"${p}"_"${c}"_*.md 2>/dev/null | head -1 || true)
    elif [[ "$id" =~ ^[0-9]+$ ]]; then
        file=$(ls "$TASK_DIR"/t"${id}"_*.md 2>/dev/null | head -1 || true)
    fi
    echo "$file"
}

primary_file=$(resolve_file_by_id "$primary_id")
[[ -z "$primary_file" ]] && die "primary task file not found for id: $primary_id"

# Step 1: existing folded_tasks on the primary
existing_csv=$(parse_yaml_list "$(read_yaml_field "$primary_file" "folded_tasks")")

# Step 2: transitive ids from each new folded task
transitive_ids=()
if [[ "$handle_transitive" == true ]]; then
    for fid in "${folded_ids[@]}"; do
        fid="${fid#t}"
        f=$(resolve_file_by_id "$fid")
        [[ -z "$f" ]] && continue
        t_csv=$(parse_yaml_list "$(read_yaml_field "$f" "folded_tasks")")
        if [[ -n "$t_csv" ]]; then
            IFS=',' read -ra parts <<< "$t_csv"
            for p in "${parts[@]}"; do
                [[ -n "$p" ]] && transitive_ids+=("$p")
            done
        fi
    done
fi

# Step 3: build deduped full list = existing + new + transitive
declare -A seen=()
all_list=()

add_to_list() {
    local raw="$1"
    raw="${raw#t}"
    [[ -z "$raw" ]] && return 0
    if [[ -z "${seen[$raw]:-}" ]]; then
        seen[$raw]=1
        all_list+=("$raw")
    fi
}

if [[ -n "$existing_csv" ]]; then
    IFS=',' read -ra existing_parts <<< "$existing_csv"
    for e in "${existing_parts[@]}"; do
        add_to_list "$e"
    done
fi
for nid in "${folded_ids[@]}"; do
    add_to_list "$nid"
done
for tid in "${transitive_ids[@]}"; do
    add_to_list "$tid"
done

full_csv=""
if [[ ${#all_list[@]} -gt 0 ]]; then
    full_csv=$(IFS=','; echo "${all_list[*]}")
fi

# Collect file paths for direct folded tasks
folded_files=()
for fid in "${folded_ids[@]}"; do
    fid="${fid#t}"
    f=$(resolve_file_by_id "$fid")
    [[ -n "$f" ]] && folded_files+=("$f")
done

# Collect file paths for transitive folded tasks
transitive_files=()
for tid in "${transitive_ids[@]}"; do
    tid="${tid#t}"
    [[ -z "$tid" ]] && continue
    f=$(resolve_file_by_id "$tid")
    [[ -n "$f" ]] && transitive_files+=("$f")
done

# Compute deduped union of file_references across primary + folded + transitive.
# Passing primary first preserves its existing entries and order; folded entries
# are appended in fold-argument order via process_file_references_operations'
# exact-string dedup in aitask_update.sh.
# The union is read AS YAML and is NEWLINE-separated (an entry may hold a
# comma). An unreadable source refuses the fold here, before the transaction
# boundary below -- nothing has been mutated yet -- rather than silently
# dropping that task's scope.
union_rc=0
union_refs=$(union_file_references "$primary_file" \
    ${folded_files[@]+"${folded_files[@]}"} \
    ${transitive_files[@]+"${transitive_files[@]}"}) || union_rc=$?
if [[ $union_rc -ne 0 ]]; then
    die "cannot fold: a file_references: field among t${primary_id} and the folded tasks cannot be read as a list of path strings (status $union_rc); fix it by hand and retry"
fi

file_ref_args=()
if [[ -n "$union_refs" ]]; then
    while IFS= read -r entry; do
        [[ -z "$entry" ]] && continue
        file_ref_args+=(--file-ref "$entry")
    done <<< "$union_refs"
fi

# Step 3b: union verifies lists from primary + directly folded tasks.
# No transitive walk: verifies entries are feature-task references, not fold
# chains, so deep traversal would pull in unrelated references.
declare -A seen_verifies=()
verifies_list=()

add_to_verifies() {
    local raw="$1"
    raw="${raw#t}"
    [[ -z "$raw" ]] && return 0
    if [[ -z "${seen_verifies[$raw]:-}" ]]; then
        seen_verifies[$raw]=1
        verifies_list+=("$raw")
    fi
}

primary_verifies_csv=$(parse_yaml_list "$(read_yaml_field "$primary_file" "verifies")")
if [[ -n "$primary_verifies_csv" ]]; then
    IFS=',' read -ra primary_verifies_parts <<< "$primary_verifies_csv"
    for v in "${primary_verifies_parts[@]}"; do
        add_to_verifies "$v"
    done
fi
for ff in ${folded_files[@]+"${folded_files[@]}"}; do
    fv_csv=$(parse_yaml_list "$(read_yaml_field "$ff" "verifies")")
    [[ -z "$fv_csv" ]] && continue
    IFS=',' read -ra fv_parts <<< "$fv_csv"
    for v in "${fv_parts[@]}"; do
        add_to_verifies "$v"
    done
done

verifies_args=()
if [[ ${#verifies_list[@]} -gt 0 ]]; then
    verifies_csv=$(IFS=','; echo "${verifies_list[*]}")
    verifies_args=(--verifies "$verifies_csv")
fi

# Step 3c: union gates (declared gate set) from primary + directly folded tasks.
# Gate names are plain strings (no task-id normalization). Mirrors the verifies
# union: a merged task should carry the union of every folded task's gates so a
# declared checkpoint is never lost on fold (t635_1).
#
# The derived active_gates* tuple (t635_33) is deliberately NOT unioned — it is
# profile-filtered enforcement state, recomputed at the next claim; unioning
# would corrupt it. The aitask_update.sh write below preserves the primary's
# tuple as-is; when this union changes `gates:`, the tuple's gates-half digest
# stops matching and every reader falls back to the raw field (fail-closed)
# until re-materialization.
declare -A seen_gates=()
gates_list=()

add_to_gates() {
    local raw="$1"
    [[ -z "$raw" ]] && return 0
    if [[ -z "${seen_gates[$raw]:-}" ]]; then
        seen_gates[$raw]=1
        gates_list+=("$raw")
    fi
}

primary_gates_csv=$(parse_yaml_list "$(read_yaml_field "$primary_file" "gates")")
if [[ -n "$primary_gates_csv" ]]; then
    IFS=',' read -ra primary_gates_parts <<< "$primary_gates_csv"
    for g in "${primary_gates_parts[@]}"; do
        add_to_gates "$g"
    done
fi
for ff in ${folded_files[@]+"${folded_files[@]}"}; do
    fg_csv=$(parse_yaml_list "$(read_yaml_field "$ff" "gates")")
    [[ -z "$fg_csv" ]] && continue
    IFS=',' read -ra fg_parts <<< "$fg_csv"
    for g in "${fg_parts[@]}"; do
        add_to_gates "$g"
    done
done

gates_args=()
if [[ ${#gates_list[@]} -gt 0 ]]; then
    gates_csv=$(IFS=','; echo "${gates_list[*]}")
    gates_args=(--gates "$gates_csv")
fi

# Step 3d: union also_blocks_dependents (per-task extra unblock gates) the same
# way as gates above — a per-task unblock requirement must not be lost on fold
# (t635_3).
declare -A seen_abd=()
abd_list=()

add_to_abd() {
    local raw="$1"
    [[ -z "$raw" ]] && return 0
    if [[ -z "${seen_abd[$raw]:-}" ]]; then
        seen_abd[$raw]=1
        abd_list+=("$raw")
    fi
}

primary_abd_csv=$(parse_yaml_list "$(read_yaml_field "$primary_file" "also_blocks_dependents")")
if [[ -n "$primary_abd_csv" ]]; then
    IFS=',' read -ra primary_abd_parts <<< "$primary_abd_csv"
    for g in "${primary_abd_parts[@]}"; do
        add_to_abd "$g"
    done
fi
for ff in ${folded_files[@]+"${folded_files[@]}"}; do
    fa_csv=$(parse_yaml_list "$(read_yaml_field "$ff" "also_blocks_dependents")")
    [[ -z "$fa_csv" ]] && continue
    IFS=',' read -ra fa_parts <<< "$fa_csv"
    for g in "${fa_parts[@]}"; do
        add_to_abd "$g"
    done
done

abd_args=()
if [[ ${#abd_list[@]} -gt 0 ]]; then
    abd_csv=$(IFS=','; echo "${abd_list[*]}")
    abd_args=(--also-blocks-dependents "$abd_csv")
fi

# risk_mitigation_tasks is deliberately NOT unioned into the primary (unlike
# verifies above). Each task's mitigation list is instance-specific to its own
# risk evaluation — merging folded tasks' lists into the primary would attribute
# mitigations to a plan that never evaluated them. The folded tasks' lists are
# instead cleared below (Step 4) and the primary keeps only its own.

# anchor (t1016) is a scalar topic group key and is likewise NOT unioned/merged
# on fold — the primary keeps its own anchor; the folded task's file is deleted
# during archival, so its anchor simply disappears.

# boardgroup (t1243_8) is a scalar board-group slug and follows the same rule:
# NOT unioned/merged on fold. The primary keeps its own group membership. There
# is nothing to union — group identity is (column, slug), so adopting a folded
# task's slug could silently move the primary into a different group, and the
# folded file is deleted at archival anyway.

# followup_kind (t1468_1) is a scalar carrying instance-specific provenance and
# follows the same rule: NOT unioned/merged on fold. It answers "how was THIS
# task spawned", so adopting a folded task's kind would attribute the primary's
# origin to a task it merely absorbed — and the primary keeps its own. The
# folded file is deleted at archival anyway.

# plan_approved_at (t1595) is a scalar recording that THIS task's own plan was
# approved and deliberately deferred, so it follows the same rule: NOT
# unioned/merged on fold. Adopting a folded task's marker would claim the
# primary's plan is implementation-ready on the strength of a different task's
# approval; the primary keeps its own, and the folded file is deleted at
# archival anyway.

# premise_baseline (t1663_2) is a scalar recording the commit at which THIS
# task's premise was last known valid, so it follows the same rule: NOT
# unioned/merged on fold, and the fold never writes one. A folded task's
# baseline describes a different premise; adopting it would claim the primary's
# premise was reviewed at a commit nobody reviewed it at. The primary keeps its
# own (or none), and the folded file is deleted at archival anyway.

# integration_branch / _base / _target / _landing (t2510_1) are scalars that
# describe THIS parent's integration branch and whether it landed, so they follow
# the same rule: NOT merged on fold, and the fold never writes them. A folded
# task's declaration names another task's branch; adopting it would point the
# primary at a branch it never owned. The primary keeps its own (or none). The
# parent rewrites this script triggers go through aitask_update.sh, which keeps
# the primary's fields (lib/integration_fields.sh).

# === Transaction boundary (t1668) ============================================
# Everything below this line mutates. The fold's own file set and a snapshot of
# every path in it are assembled FIRST, so any abort from here through Step 6
# restores the repository to exactly its pre-fold state.

# The fold's own file set: every task file the fold mutates in place (deletion
# happens later, at archival) plus, once Step 5b discovers them, the rebound
# attachment-meta files. It is what Step 6 stages/commits and what
# _fold_amend_guard treats as owned; it is NOT what rollback restores -- that is
# the snapshot registry below. Paths are data-root-relative (the task_git
# contract), matching primary_file / folded_files entries.
fold_paths=( "$primary_file" )
for _f in ${folded_files[@]+"${folded_files[@]}"} ${transitive_files[@]+"${transitive_files[@]}"}; do
    fold_paths+=( "$_f" )
done
# A folded child's parent is NOT in this set up front. Step 4b snapshots it
# right before it rewrites it, and only then adds it to fold_paths: a parent the
# fold leaves alone is neither restored by a rollback nor committed, so another
# session's concurrent or uncommitted edit to it survives either way.

# --- fold transaction (t1668) ------------------------------------------------
# The rollback restores the exact PRE-FOLD state of every snapshotted path:
# both the working-tree bytes and the index entry. It is deliberately NOT a
# HEAD restore -- the fold's own primary is routinely dirty on entry
# (aitask_fold_content.sh merges the folded descriptions into it immediately
# before this script runs, and does not commit), the caller may have staged
# that, and an aborted fold may discard neither.
_fold_txn_active=false
_fold_meta_root=""           # set by _fold_snapshot_meta_tree (Step 5b only)
_fold_meta_pre=()            # meta files present before the attach transaction

# The snapshot primitive itself lives in lib/txn_snapshot.sh (t1698): this
# file's private _fold_snap_init / _fold_snap_add / _fold_restore_snapshots were
# promoted there verbatim-in-behaviour so `ait fold`, `ait attach` and
# `ait artifact` share ONE implementation. What stays here is the fold-specific
# wrapping: fold arms BEFORE the attach lock (the verbs arm inside it), and its
# rollback has an extra prune half.
#
# Fold gains the lib's dedup for free, and that is a strict improvement:
# fold_paths can name the same file twice, and the meta tree is snapshotted at
# Step 5b AFTER Steps 3-5 already mutated the task files. The dedup makes the
# second txn_snap_add a no-op, so restore yields the true pre-fold bytes rather
# than the post-Step-5 ones.

# _fold_prune_unsnapshotted_meta -- drop any meta file the attach transaction
# created (nothing in the shipped ledger does, but the snapshot must be able to
# represent absence in both directions). No-op unless Step 5b ran.
_fold_prune_unsnapshotted_meta() {
    [[ -n "$_fold_meta_root" && -d "$_fold_meta_root" ]] || return 0
    local p known
    while IFS= read -r p; do
        [[ -n "$p" ]] || continue
        known=false
        for k in ${_fold_meta_pre[@]+"${_fold_meta_pre[@]}"}; do
            [[ "$k" == "$p" ]] && { known=true; break; }
        done
        # Records rather than swallowing: a meta file the transaction created
        # and could not delete is residual drift exactly like a failed byte
        # restore, and _fold_rollback's verdict is derived from what is recorded.
        $known || rm -f -- "$p" 2>/dev/null \
            || txn_rollback_failed "meta: $p (created by this fold, not deleted)"
    done < <(find "$_fold_meta_root" -type f -name '*.json' 2>/dev/null)
}

# _fold_rollback -- undo the whole fold transaction. Idempotent: it disarms the
# transaction flag, so the EXIT trap below does not repeat what an explicit
# Step 6 failure arm already did.
# Returns non-zero when EITHER half left something un-restored.
#
# `_fold_prune_unsnapshotted_meta || rc=1` would be a NO-OP and must not be
# written: txn_rollback_failed returns 0 by design (so one failure does not skip
# the remaining restores) and sits in the prune loop's tail position, so the
# function returns 0 even having recorded a failure — a prune-only failure would
# sail through as a complete rollback. Measured with that exact shape: verdict
# rc=0, recorded=1. The verdict is DERIVED from what was recorded instead.
_fold_rollback() {
    _fold_txn_active=false
    txn_snap_restore || true               # recorded, not swallowed
    _fold_prune_unsnapshotted_meta         # records via txn_rollback_failed
    txn_rollback_ok
}

# _fold_rollback_report [<rc>] -- thin wrapper over the lib's single wording, so
# the EXIT handler and Step 6's three failure arms cannot drift from each other
# OR from what the eight attach/artifact verbs say about the same event. <rc> is
# the dying status; pass nothing for an explicit arm.
_fold_rollback_report() {
    local rc="${1:-}"
    txn_rollback_report "$_FOLD_ROLLBACK_OK" \
        "fold aborted before the commit step${rc:+ (exit ${rc})}"
}
_FOLD_ROLLBACK_OK=1

# _fold_abort_cleanup -- the EXIT handler. Rolls back an armed transaction and
# always removes the snapshot directory. It never calls exit and every command
# is guarded, so the script's own exit status survives it.
_fold_abort_cleanup() {
    local rc=$?
    if [[ "$_fold_txn_active" == true ]]; then
        _FOLD_ROLLBACK_OK=1; _fold_rollback || _FOLD_ROLLBACK_OK=0
        _fold_rollback_report "$rc"
    fi
    # txn_snap_cleanup, not a bare `rm -rf`: it RETAINS the directory when the
    # snapshot half failed to restore, because it is then the only surviving
    # copy of the pre-fold bytes and the message above just told the user to
    # look in it.
    txn_snap_cleanup
    return 0
}

txn_snap_init
# Armed BEFORE the snapshot loop: txn_snap_add can die, and a trap installed
# after it leaked the just-created snapshot directory (t2290). Until
# _fold_txn_active=true below, _fold_abort_cleanup only drops the directory --
# nothing has been mutated yet, so there is nothing to roll back.
trap '_fold_abort_cleanup' EXIT
ait_archive_rearm_exit_trap
for _p in "${fold_paths[@]}"; do txn_snap_add "$_p"; done
_fold_txn_active=true
# --- end fold transaction ----------------------------------------------------

"$SCRIPT_DIR/aitask_update.sh" --batch "$primary_id" \
    --folded-tasks "$full_csv" \
    ${file_ref_args[@]+"${file_ref_args[@]}"} \
    ${verifies_args[@]+"${verifies_args[@]}"} \
    ${gates_args[@]+"${gates_args[@]}"} \
    ${abd_args[@]+"${abd_args[@]}"} \
    --silent >/dev/null
_fold_emit "PRIMARY_UPDATED:${primary_id}"

# Step 4: mark each new folded task. Clear its risk_mitigation_tasks: the list
# is instance-specific (see note above) and a folded task no longer drives its
# own mitigation flow once merged into the primary.
for fid in "${folded_ids[@]}"; do
    fid="${fid#t}"
    "$SCRIPT_DIR/aitask_update.sh" --batch "$fid" --status Folded --folded-into "$primary_id" --risk-mitigation-tasks "" --silent >/dev/null
    _fold_emit "FOLDED:${fid}"

    # Step 4b: child task parent cleanup. Only a parent that may still list the
    # child is rewritten; a parent that provably no longer lists it (both the
    # line reader and YAML say so) is nothing to do and emits no record. A list
    # only YAML sees (under a quoted key) counts as listed. A writer refusal
    # there is a real failure: `die` rolls the whole fold back through the EXIT
    # trap, so the fold never reports CHILD_REMOVED while the parent still lists
    # the child.
    if [[ "$fid" =~ ^([0-9]+)_([0-9]+)$ ]]; then
        fp="${BASH_REMATCH[1]}"
        fc="${BASH_REMATCH[2]}"
        _fp_file="$(resolve_file_by_id "$fp")"
        if [[ -n "$_fp_file" ]] && children_list_may_contain "$_fp_file" "t${fid}"; then
            # Snapshot just before the first rewrite; a parent already
            # snapshotted (the primary, or an earlier child's parent) keeps its
            # pre-fold snapshot (txn_snap_add is a no-op the second time).
            txn_snap_add "$_fp_file"
            _upd_err="$("$SCRIPT_DIR/aitask_update.sh" --batch "$fp" --remove-child "t${fid}" --silent 2>&1 >/dev/null)" \
                || die "fold refused: could not remove t${fid} from the children_to_implement of parent t${fp}: ${_upd_err}"
            fold_paths+=( "$_fp_file" )
            _fold_emit "CHILD_REMOVED:${fp}:${fc}"
        fi
    fi
done

# Step 5: transitive tasks point at primary. A transitive id may name a task
# that is already gone (archived or deleted): there is nothing to repoint, and
# no record. A writer refusal on a task that exists rolls the fold back.
for tid in "${transitive_ids[@]}"; do
    tid="${tid#t}"
    [[ -z "$tid" ]] && continue
    [[ -n "$(resolve_file_by_id "$tid")" ]] || continue
    _upd_err="$("$SCRIPT_DIR/aitask_update.sh" --batch "$tid" --folded-into "$primary_id" --silent 2>&1 >/dev/null)" \
        || die "fold refused: could not point transitive task t${tid} at t${primary_id}: ${_upd_err}"
    _fold_emit "TRANSITIVE:${tid}"
done

# Step 5b (t1030_3, extended t1076_2): transfer folded tasks' attachments AND
# artifacts to the primary. For attachments: re-bind the refcount (so blobs
# survive the folded files' deletion at archival) AND merge the folded
# frontmatter entries into the primary (so they stay accessible via
# `ait attach ls/get <primary>` and are decref-discoverable). For artifacts:
# merge only the handle-only `artifacts:` frontmatter entries (dedupe by
# handle) — manifests are handle-keyed with no ownership field, so there is no
# ledger to re-bind. Processes direct + transitive folded tasks; both have
# their files deleted at archival. All under ONE global attach lock. Skipped
# entirely when no folded task carries an attachment or artifact (the common
# case) so a plain fold never touches the attach lock or creates the
# attachments/ tree.

# Data-root-relative meta paths touched by rebind, for staging + rollback.
fold_meta_relpaths=()

# _fold_unique_name <base_name> <hash> -> a name not already in seen_names.
# Deterministic: <stem>~<first8hex><ext>, lengthening the hex suffix (8->16->32
# ->64) until unique, then a numeric counter on the (astronomically unlikely)
# full-hash collision. Reads/uses the caller's seen_names assoc (dynamic scope).
_fold_unique_name() {
    local base="$1" hexall="${2#sha256:}" stem ext len cand i
    if [[ "$base" == *.* ]]; then ext=".${base##*.}"; stem="${base%.*}"; else ext=""; stem="$base"; fi
    for len in 8 16 32 64; do
        cand="${stem}~${hexall:0:$len}${ext}"
        [[ -z "${seen_names[$cand]:-}" ]] && { printf '%s' "$cand"; return 0; }
    done
    i=2
    while [[ -n "${seen_names[${stem}~${hexall}-${i}${ext}]:-}" ]]; do i=$((i + 1)); done
    printf '%s' "${stem}~${hexall}-${i}${ext}"
}

# _fold_transfer_attachments <primary_file> <folded_file...> -- merge each folded
# file's attachment frontmatter entries into the primary, skipping duplicate
# hashes and disambiguating same-name/different-hash entries.
_fold_transfer_attachments() {
    local primary_file="$1"; shift
    local py; py="$(require_python)"
    declare -A seen_hashes=() seen_names=()
    local f recs ln k v h n mime size added backend have

    # Seed seen sets from the primary's current attachments (no append).
    recs="$(read_yaml_mappings "$primary_file" attachments)" || true
    h=""; n=""; have=false
    while IFS= read -r ln; do
        if [[ -z "$ln" ]]; then
            $have && { [[ -n "$h" ]] && seen_hashes["$h"]=1; [[ -n "$n" ]] && seen_names["$n"]=1; }
            h=""; n=""; have=false; continue
        fi
        have=true; k="${ln%%=*}"; v="${ln#*=}"
        case "$k" in hash) h="$v" ;; name) n="$v" ;; esac
    done <<< "$recs"
    $have && { [[ -n "$h" ]] && seen_hashes["$h"]=1; [[ -n "$n" ]] && seen_names["$n"]=1; }

    for f in "$@"; do
        [[ -f "$f" ]] || continue
        recs="$(read_yaml_mappings "$f" attachments)" || true
        [[ -z "$recs" ]] && continue
        h=""; n=""; mime=""; size=""; added=""; backend=""; have=false
        while IFS= read -r ln; do
            if [[ -z "$ln" ]]; then
                $have && _fold_merge_one
                h=""; n=""; mime=""; size=""; added=""; backend=""; have=false; continue
            fi
            have=true; k="${ln%%=*}"; v="${ln#*=}"
            case "$k" in
                hash) h="$v" ;; name) n="$v" ;; mime) mime="$v" ;;
                size) size="$v" ;; added_at) added="$v" ;; backend) backend="$v" ;;
            esac
        done <<< "$recs"
        $have && _fold_merge_one
    done
}

# _fold_merge_one -- append the current folded attachment (dynamic-scope locals
# h/n/mime/size/added/backend from _fold_transfer_attachments) into the primary,
# updating the seen sets. Skips on missing hash or a hash already on the primary.
_fold_merge_one() {
    [[ -n "$h" ]] || return 0
    [[ -n "${seen_hashes[$h]:-}" ]] && return 0   # dup hash: rebind drops folded id
    local name="${n:-$h}"
    [[ -n "${seen_names[$name]:-}" ]] && name="$(_fold_unique_name "$name" "$h")"
    # Explicit `|| die`: errexit is OFF inside this transaction (see
    # _fold_attach_txn), and the seen_* assignments below would otherwise
    # overwrite a failed append's status with a successful one -- letting the
    # fold commit partial attachment state.
    "$py" "$SCRIPT_DIR/lib/frontmatter_patch.py" append "$primary_file" attachments \
        "hash=$h" "name=$name" \
        ${mime:+"mime=$mime"} ${size:+"size=$size"} \
        ${added:+"added_at=$added"} ${backend:+"backend=$backend"} \
        || die "fold: attachment merge failed for $h"
    seen_hashes["$h"]=1
    seen_names["$name"]=1
}

# _fold_transfer_artifacts <primary_file> <folded_file...> -- merge each folded
# file's `artifacts:` frontmatter entries into the primary, deduping by handle
# (t1076_2). Handles are the identity — one entry per handle per task, minted
# once by `ait artifact create` — so a handle the primary already lists is
# simply skipped. Names are advisory (get/rm are handle-addressed), so no name
# uniquing is needed. No ledger work: artifact manifests are handle-keyed with
# no ownership field.
_fold_transfer_artifacts() {
    local primary_file="$1"; shift
    local py; py="$(require_python)"
    declare -A seen_handles=()
    local f recs ln k v ah ak an have

    # Seed the seen set from the primary's current artifacts (no append).
    recs="$(read_yaml_mappings "$primary_file" artifacts)" || true
    ah=""; have=false
    while IFS= read -r ln; do
        if [[ -z "$ln" ]]; then
            $have && [[ -n "$ah" ]] && seen_handles["$ah"]=1
            ah=""; have=false; continue
        fi
        have=true; k="${ln%%=*}"; v="${ln#*=}"
        [[ "$k" == "handle" ]] && ah="$v"
    done <<< "$recs"
    $have && [[ -n "$ah" ]] && seen_handles["$ah"]=1

    for f in "$@"; do
        [[ -f "$f" ]] || continue
        recs="$(read_yaml_mappings "$f" artifacts)" || true
        [[ -z "$recs" ]] && continue
        ah=""; ak=""; an=""; have=false
        while IFS= read -r ln; do
            if [[ -z "$ln" ]]; then
                $have && _fold_merge_one_artifact
                ah=""; ak=""; an=""; have=false; continue
            fi
            have=true; k="${ln%%=*}"; v="${ln#*=}"
            case "$k" in
                handle) ah="$v" ;; kind) ak="$v" ;; name) an="$v" ;;
            esac
        done <<< "$recs"
        $have && _fold_merge_one_artifact
    done
}

# _fold_merge_one_artifact -- append the current folded artifact entry
# (dynamic-scope locals ah/ak/an from _fold_transfer_artifacts) into the
# primary, updating the seen set. Skips on missing handle or a handle already
# on the primary.
_fold_merge_one_artifact() {
    [[ -n "$ah" ]] || return 0
    [[ -n "${seen_handles[$ah]:-}" ]] && return 0   # dup handle: already owned
    "$py" "$SCRIPT_DIR/lib/frontmatter_patch.py" append "$primary_file" artifacts \
        "handle=$ah" ${ak:+"kind=$ak"} ${an:+"name=$an"} \
        || die "fold: artifact merge failed for $ah"
    seen_handles["$ah"]=1
}

# _fold_rebind_refs <primary_id> <folded_id...> -- rebind each folded id's refs
# to the primary; collect each changed blob's meta relpath for staging.
#
# The run is CAPTURED rather than piped through process substitution: errexit is
# disabled inside this transaction (see _fold_attach_txn), and a process
# substitution's exit status is not observable at all, so a failing rebind would
# otherwise be silently skipped and the fold would commit partial state.
_fold_rebind_refs() {
    local primary_id="$1"; shift
    local fid changed out _m
    for fid in "$@"; do
        fid="${fid#t}"
        [[ -z "$fid" ]] && continue
        # Fail-propagation must be visible in the line itself: `|| rc=$?` moves
        # the guarantee to a SEPARATE line that a later edit can weaken, and the
        # contract guard (tests/test_attach_lock_callback_contract.sh) cannot see
        # across lines. `$?` in the die ARGUMENT still holds the failed
        # substitution's status, so the message keeps its exit code (t1675).
        out="$(attach_meta rebind "$fid" "$primary_id")" \
            || die "fold: attachment rebind failed for t${fid} (exit $?)"
        while IFS= read -r changed; do
            [[ -n "$changed" ]] || continue
            _m="$(attach_meta_relpath "$changed")"
            fold_meta_relpaths+=( "$_m" )
            fold_paths+=( "$_m" )
        done <<< "$out"
    done
}

# _fold_snapshot_meta_tree -- snapshot every per-blob meta file before any
# rebind touches one. The tree, not a predicted subset: attachment_meta.py's
# rebind walks EVERY meta file and rewrites each one whose `refs` contain the
# folded id, so the touched set is a property of the ledger rather than of the
# task's `attachments:` frontmatter -- a drifted ref would be missed by a
# frontmatter-derived prediction and left unrestorable. Runs inside the attach
# lock, so no concurrent attach op can move the tree underneath it.
_fold_snapshot_meta_tree() {
    local d p
    d="$(attach_meta_dir)"
    [[ -d "$d" ]] || return 0
    _fold_meta_root="$d"
    _fold_meta_pre=()
    while IFS= read -r p; do
        [[ -n "$p" ]] || continue
        _fold_meta_pre+=( "$p" )
        txn_snap_add "attachments/meta/${p#"$d"/}"   # data-root-relative
    done < <(find "$d" -type f -name '*.json' 2>/dev/null | sort)
}

# _fold_attach_txn -- rebind + merge (attachments and artifacts), run as one
# transaction under the attach lock.
_fold_attach_txn() {
    # registry_lock_acquire (inside with_attach_lock) has just chained its
    # lock release IN FRONT of our handler (t2322): left alone, an abort here
    # would release the attach lock first and roll the fold back after it,
    # with the meta tree unprotected. Prepending puts the rollback first, under
    # the lock. The handler then runs a second time as the restored caller
    # trap; that run is a no-op, because _fold_rollback disarms
    # _fold_txn_active before restoring anything and txn_snap_cleanup is
    # idempotent.
    #
    # NOTE: with_attach_lock runs us as `"$@" || rc=$?`, so errexit is DISABLED
    # for everything below. Every mutating call must check its own status.
    # The full contract -- including the four ways of restoring errexit that were
    # measured and all fail -- is in lib/attachment_lock.sh under "CALLBACK
    # CONTRACT" (t1675). Note the suppression here is doubly determined: the
    # `|| _fold_attach_rc=$?` at THIS file's with_attach_lock call site
    # re-suppresses errexit through the whole callback chain regardless of what
    # the wrapper does, so no change to attachment_lock.sh can relax this rule
    # for the fold path.
    txn_chain_exit_trap '_fold_abort_cleanup'

    _fold_snapshot_meta_tree
    _fold_rebind_refs "$primary_id" \
        "${folded_ids[@]}" ${transitive_ids[@]+"${transitive_ids[@]}"}
    _fold_transfer_attachments "$primary_file" \
        ${folded_files[@]+"${folded_files[@]}"} \
        ${transitive_files[@]+"${transitive_files[@]}"}
    _fold_transfer_artifacts "$primary_file" \
        ${folded_files[@]+"${folded_files[@]}"} \
        ${transitive_files[@]+"${transitive_files[@]}"}
}

# Only enter the attach transaction if a folded/transitive task actually carries
# an attachment or an artifact — keeps the common bare fold off the attach lock
# and free of the attachment libs (detection uses read_yaml_mappings, already
# available; the libs are sourced lazily only when needed). Artifacts need no
# ledger rebind (manifests are handle-keyed) — only the frontmatter merge — but
# they share the same transaction and lock.
_fold_any_attach_or_artifacts=false
for _ff in ${folded_files[@]+"${folded_files[@]}"} ${transitive_files[@]+"${transitive_files[@]}"}; do
    [[ -f "$_ff" ]] || continue
    if read_yaml_mappings "$_ff" attachments 2>/dev/null | grep -q '^hash='; then
        _fold_any_attach_or_artifacts=true; break
    fi
    if read_yaml_mappings "$_ff" artifacts 2>/dev/null | grep -q '^handle='; then
        _fold_any_attach_or_artifacts=true; break
    fi
done
if [[ "$_fold_any_attach_or_artifacts" == true ]]; then
    # shellcheck source=lib/attachment_lock.sh
    source "$SCRIPT_DIR/lib/attachment_lock.sh"
    # shellcheck source=lib/attachment_meta.sh
    source "$SCRIPT_DIR/lib/attachment_meta.sh"
    # An explicit failure branch, not a bare call, so a callback that RETURNS
    # non-zero (rather than calling die) is reported with its own status.
    # registry_lock_release restores the fold's EXIT trap (t2322) before
    # with_attach_lock returns, so the die below still rolls the Step-5b
    # mutations back. (A die from inside with_attach_lock itself, on the
    # lock-busy path, happens before registry_lock_acquire touches the trap.)
    _fold_attach_rc=0
    with_attach_lock _fold_attach_txn || _fold_attach_rc=$?
    (( _fold_attach_rc == 0 )) \
        || die "fold: attachment transfer failed (exit ${_fold_attach_rc})"
fi

# _fold_task_id_of_path -- task/plan id owning a repo path, empty when the path
# is not a task/plan file.
#
# Only the CANONICAL direct locations count -- `<TASK_DIR>/t<N>_*.md` and
# `<TASK_DIR>/t<P>/t<P>_<C>_*.md` (same for `<PLAN_DIR>`/`p`). Matching on the
# basename alone was too loose: `aitasks/metadata/t10_unrelated.md` and
# `aitasks/archived/t10_old.md` both parsed as task 10 and would have been
# ACCEPTED by the guard when folding into t10 -- exactly the unknown-metadata
# class default-deny exists to refuse. A child's filename id must also agree
# with its enclosing directory, so `aitasks/t99/t10_2_x.md` is not task 10_2.
# Anything outside these shapes returns empty and falls to the deny branch.
_fold_task_id_of_path() {
    local p="$1" root pfx rest dir base pnum
    case "$p" in
        "$TASK_DIR"/*) root="$TASK_DIR"; pfx=t ;;
        "$PLAN_DIR"/*) root="$PLAN_DIR"; pfx=p ;;
        *) return 0 ;;
    esac
    rest="${p#"$root"/}"
    # Deeper than <dir>/<file> is never a canonical task/plan location.
    case "$rest" in */*/*) return 0 ;; esac
    if [[ "$rest" == */* ]]; then
        dir="${rest%%/*}"
        base="${rest#*/}"
        [[ "$dir" =~ ^${pfx}([0-9]+)$ ]] || return 0
        pnum="${BASH_REMATCH[1]}"
        [[ "$base" =~ ^${pfx}${pnum}_([0-9]+)_.*\.md$ ]] || return 0
        printf '%s_%s' "$pnum" "${BASH_REMATCH[1]}"
        return 0
    fi
    [[ "$rest" =~ ^${pfx}([0-9]+)_.*\.md$ ]] && printf '%s' "${BASH_REMATCH[1]}"
    return 0
}

# Refusal reason set by _fold_amend_guard; read by the amend arm.
_fold_amend_refusal=""

# _fold_amend_guard -- decide whether HEAD is this fold's commit to rewrite.
# 0 = safe to amend, 1 = refuse (reason in _fold_amend_refusal).
#
# DEFAULT-DENY. Every path in HEAD must match one of three accept branches;
# anything else refuses. There is deliberately no "warn and proceed" bucket: a
# warn-only branch would wave through the foreign `aitasks/metadata/gates.yaml`
# that commit 21219b0b4 actually swallowed, which is the failure this exists to
# stop.
#
# That default-deny extends to the HEAD probe itself (t1733): an unreadable HEAD
# and an empty path list both refuse, because neither is evidence of "nothing
# foreign" -- they are evidence that nothing was read. See the probe below.
#
# It never die()s. Steps 3-5b have already written every fold mutation to disk
# by the time Step 6 runs, so a bare die() here would leave the primary and
# folded task files dirty -- and a dirty task-file set is exactly what the next
# unscoped commit sweeps up, re-creating this task's own defect. The caller
# runs _fold_rollback first, matching the other two failure exits in this block.
_fold_amend_guard() {
    local ups="" head_short="" p pid
    local -A owned_ids=()
    local -a foreign=()

    # Ids whose task/plan files this fold legitimately touches.
    local _oid
    for _oid in "$primary_id" ${folded_ids[@]+"${folded_ids[@]}"} \
                ${transitive_ids[@]+"${transitive_ids[@]}"}; do
        _oid="${_oid#t}"
        owned_ids["$_oid"]=1
        # A child id also legitimises its parent: aitask_create.sh co-commits
        # the parent file when it creates a child (:861-862), and fold marking
        # edits it via --remove-child.
        [[ "$_oid" =~ ^([0-9]+)_[0-9]+$ ]] && owned_ids["${BASH_REMATCH[1]}"]=1
    done

    # The fold's own file set, including the attachment-meta rebinds, which are
    # not .md paths and would otherwise fall through to the deny branch.
    local -A own_paths=()
    for p in "${fold_paths[@]}"; do own_paths["$p"]=1; done

    local labels_path
    labels_path="$(labels_file_path)"

    head_short="$(task_git rev-parse --short HEAD 2>/dev/null || echo "HEAD")"

    # Capture the probe's exit status separately, and treat an EMPTY path list as
    # unverified rather than as "nothing foreign". Same rule as
    # task_git_commit_scoped's `git status` handling: a failing probe must never
    # read as clean. The `|| true` this replaces was fail-OPEN in both directions
    # -- a failed `git show` handed back an empty list, so `foreign` stayed empty
    # and the guard authorised rewriting a commit whose contents were never read;
    # and an empty list is also exactly what `git show --name-only` prints for a
    # MERGE commit, which measurably got rewritten (t1733). t1599_4 closed the
    # identical shape in aitask_issue_import.sh:657-666.
    local head_paths="" show_rc=0
    head_paths="$(task_git show --name-only --format='' HEAD 2>/dev/null)" || show_rc=$?
    if (( show_rc != 0 )); then
        _fold_amend_refusal="refusing --commit-mode amend: could not read the path list of HEAD (${head_short}); git exited ${show_rc}. Refusing to amend a commit whose contents are unverified.
Re-run with --commit-mode fresh."
        return 1
    fi
    if [[ -z "${head_paths//[[:space:]]/}" ]]; then
        _fold_amend_refusal="refusing --commit-mode amend: HEAD (${head_short}) reports no paths — an empty or merge commit, whose contents cannot be verified.
Re-run with --commit-mode fresh."
        return 1
    fi

    while IFS= read -r p; do
        [[ -n "$p" ]] || continue
        [[ -n "${own_paths[$p]:-}" ]] && continue
        pid="$(_fold_task_id_of_path "$p")"
        if [[ -n "$pid" ]]; then
            [[ -n "${owned_ids[$pid]:-}" ]] && continue
        elif [[ "$p" == "$labels_path" ]]; then
            # The one non-task path an amend-preceding step legitimately
            # co-commits: aitask_create.sh stages the label vocabulary at every
            # commit site. Refusing it would break the fold step of
            # aitask-explore / aitask-pr-import on their normal path.
            warn "amend will also carry ${p} (co-committed label vocabulary)"
            continue
        fi
        foreign+=( "$p" )
    done <<< "$head_paths"

    if (( ${#foreign[@]} > 0 )); then
        _fold_amend_refusal="refusing --commit-mode amend: HEAD (${head_short}) carries paths outside this fold:
$(printf '  %s\n' "${foreign[@]}")
Re-run with --commit-mode fresh."
        return 1
    fi

    # Rewriting a published commit changes its SHA under everyone who has it,
    # and aitask_sync.sh pushes non-force, so the next sync fails outright.
    #
    # ACCEPTED RESIDUAL: this reads the LOCAL remote-tracking ref and
    # deliberately does not fetch (a fold has no business doing network I/O).
    # A push made elsewhere since the last fetch is therefore missed. It can
    # under-detect a published commit; it can never wrongly refuse an
    # unpublished one.
    ups="$(task_git rev-parse --abbrev-ref --symbolic-full-name '@{u}' 2>/dev/null || true)"
    if [[ -n "$ups" ]] && task_git merge-base --is-ancestor HEAD "$ups" 2>/dev/null; then
        _fold_amend_refusal="refusing --commit-mode amend: HEAD (${head_short}) is already published on ${ups}; amending would rewrite pushed history and break the next sync.
Re-run with --commit-mode fresh."
        return 1
    fi

    return 0
}

# Step 6: commit
case "$commit_mode" in
    fresh)
        joined=""
        for fid in "${folded_ids[@]}"; do
            fid="${fid#t}"
            if [[ -n "$joined" ]]; then
                joined="${joined}, t${fid}"
            else
                joined="t${fid}"
            fi
        done
        # task_git_commit_scoped (lib/task_utils.sh) is the canonical scoped
        # commit: it stages only these paths, treats a failed `git status` as
        # unverified rather than clean, guards the empty pathspec, and passes
        # `-o` so an empty one is fatal instead of silently committing the whole
        # index. fold_paths is already exactly this fold's file set, so no
        # separate derivation -- or separate fold_meta_relpaths add -- is needed.
        crc=0
        task_git_commit_scoped \
            "ait: Fold tasks into t${primary_id}: merge ${joined}" \
            "${fold_paths[@]}" || crc=$?
        case "$crc" in
            0)
                hash=$(task_git rev-parse --short HEAD 2>/dev/null || echo "")
                _fold_flush_records
                echo "COMMITTED:${hash}"
                ;;
            2)
                # Verified nothing to commit for these paths -- benign no-op.
                # A terminal SUCCESS: nothing was rolled back and the
                # mutations stand, so the records are honest -- flush them.
                _fold_flush_records
                echo "NO_COMMIT"
                ;;
            *)
                _FOLD_ROLLBACK_OK=1; _fold_rollback || _FOLD_ROLLBACK_OK=0
                _fold_rollback_report
                if (( _FOLD_ROLLBACK_OK == 1 )); then
                    die "fold commit failed — rolled back the whole fold transaction"
                fi
                die "fold commit failed — see the incomplete-rollback report above"
                ;;
        esac
        ;;
    amend)
        # Guard BEFORE staging, and roll back on refusal: the fold's on-disk
        # mutations are already written, and leaving them dirty hands the next
        # unscoped commit exactly the bystander this task removes.
        if ! _fold_amend_guard; then
            _FOLD_ROLLBACK_OK=1; _fold_rollback || _FOLD_ROLLBACK_OK=0
            _fold_rollback_report
            die "$_fold_amend_refusal"
        fi
        (( ${#fold_paths[@]} )) || die "internal: empty fold path set"
        # `add` only so an untracked path can be named by the pathspec.
        task_git add -- "${fold_paths[@]}" >/dev/null 2>&1 || true
        if task_git commit --amend --no-edit -o --quiet -- "${fold_paths[@]}" >/dev/null 2>&1; then
            _fold_flush_records
            echo "AMENDED"
        else
            _FOLD_ROLLBACK_OK=1; _fold_rollback || _FOLD_ROLLBACK_OK=0
            _fold_rollback_report
            if (( _FOLD_ROLLBACK_OK == 1 )); then
                die "fold amend-commit failed — rolled back the whole fold transaction"
            fi
            die "fold amend-commit failed — see the incomplete-rollback report above"
        fi
        ;;
    none)
        # The caller stages and commits; the mutations stand on disk either
        # way, so this is a terminal success and the records are flushed.
        _fold_flush_records
        echo "NO_COMMIT"
        ;;
    *)
        # Unreachable: the mode is validated at argument-parse time, before
        # anything is resolved or mutated. Kept as a default-deny arm so a
        # future mode added to the parser without a Step 6 handler fails loudly
        # rather than falling through; the EXIT trap performs the rollback.
        die "internal: unvalidated --commit-mode: $commit_mode"
        ;;
esac

# The transaction reached a terminal SUCCESS -- all three failure arms die
# inside the case above, so only a success gets here. Disarm the EXIT trap's
# rollback (it still runs, to remove the snapshot directory).
_fold_txn_active=false
