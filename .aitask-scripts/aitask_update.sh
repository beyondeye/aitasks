#!/usr/bin/env bash

# aitask_update.sh - Update existing AI tasks
# Supports interactive mode (fzf) and batch mode (CLI parameters)

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/terminal_compat.sh
source "$SCRIPT_DIR/lib/terminal_compat.sh"
source "$SCRIPT_DIR/lib/task_utils.sh"
# shellcheck source=lib/atomic_write.sh
source "$SCRIPT_DIR/lib/atomic_write.sh"
# shellcheck source=lib/followup_kinds_sh.sh
source "$SCRIPT_DIR/lib/followup_kinds_sh.sh"
# shellcheck source=lib/integration_fields.sh
source "$SCRIPT_DIR/lib/integration_fields.sh"
# shellcheck source=lib/frontmatter_keys.sh
source "$SCRIPT_DIR/lib/frontmatter_keys.sh"
# The per-task note/gate ledger locks every task-file rewrite holds. Sourced at
# startup, so it is in test_scaffold.sh's list.
# shellcheck source=lib/ledger_block.sh
source "$SCRIPT_DIR/lib/ledger_block.sh"

TASK_DIR="aitasks"
# Consumed by labels_file_path() in lib/task_utils.sh; also staged by variable
# at the commit sites, so the assignment must stay (see aitask_create.sh).
LABELS_FILE="${TASK_DIR}/metadata/labels.txt"
# Set by the interactive label editor when it appends to the vocabulary; read at
# the interactive commit to decide whether labels.txt joins the commit.
LABELS_VOCAB_DIRTY=false
TASK_TYPES_FILE="aitasks/metadata/task_types.txt"

# Batch mode variables
BATCH_MODE=false
BATCH_TASK_NUM=""
BATCH_PRIORITY=""
BATCH_PRIORITY_REASONS=""
BATCH_PRIORITY_REASONS_SET=false
BATCH_PRIORITY_EXPLANATION=""
BATCH_PRIORITY_EXPLANATION_SET=false
BATCH_PRIORITY_VERIFIED_AT=""
BATCH_PRIORITY_VERIFIED_AT_SET=false
# risk is a planning output (set later by the risk-evaluation step), not a
# creation input — it enters the framework here in update, never in create.
# Stored as two independent dimensions: code-health and goal-achievement.
BATCH_RISK_CODE_HEALTH=""
BATCH_RISK_CODE_HEALTH_SET=false
BATCH_RISK_GOAL_ACHIEVEMENT=""
BATCH_RISK_GOAL_ACHIEVEMENT_SET=false
BATCH_RISK_MITIGATION_TASKS=""
BATCH_RISK_MITIGATION_TASKS_SET=false
# gates: declared gate set (list, replaces-all). Registered for durability —
# without parse+serialize here, `ait update` would silently drop the field
# from any gated task (t635_1).
BATCH_GATES=""
BATCH_GATES_SET=false
# also_blocks_dependents: per-task extra gates required before dependents unblock
# (list, replaces-all). Registered for durability alongside gates: (t635_3).
BATCH_ALSO_BLOCKS_DEPENDENTS=""
BATCH_ALSO_BLOCKS_DEPENDENTS_SET=false
# active_gates tuple (t635_33): derived enforcement state written by
# `aitask_gate.sh materialize-active`. The four flags form an ATOMIC unit —
# validate_active_tuple_flags hard-rejects a strict subset (all four or none),
# so a partial invocation can never persist a mixed tuple.
BATCH_ACTIVE_GATES=""
BATCH_ACTIVE_GATES_SET=false
BATCH_ACTIVE_GATES_FILTERED=""
BATCH_ACTIVE_GATES_FILTERED_SET=false
BATCH_ACTIVE_GATES_PROFILE=""
BATCH_ACTIVE_GATES_PROFILE_SET=false
BATCH_ACTIVE_GATES_DIGEST=""
BATCH_ACTIVE_GATES_DIGEST_SET=false
# --clear-active-gates removes the whole tuple (grouped deletion — the only
# other legitimate tuple state besides all-four-present). Used by
# materialize-active's failure path so a stale snapshot from a previous
# profile can never silently keep governing after a failed re-derivation.
BATCH_CLEAR_ACTIVE_GATES=false
BATCH_EFFORT=""
BATCH_STATUS=""
BATCH_TYPE=""
BATCH_DEPS=""
BATCH_DEPS_SET=false
BATCH_XDEPS=""
BATCH_XDEPS_SET=false
BATCH_XDEPREPO=""
BATCH_XDEPREPO_SET=false
BATCH_VERIFIES=""
BATCH_VERIFIES_SET=false
BATCH_ADD_VERIFIES=()
BATCH_REMOVE_VERIFIES=()
BATCH_LABELS=""
BATCH_LABELS_SET=false
BATCH_ADD_LABELS=()
BATCH_REMOVE_LABELS=()
BATCH_ADD_FILE_REFS=()
BATCH_REMOVE_FILE_REFS=()
BATCH_DESC=""
BATCH_DESC_FILE=""
BATCH_REPLACE_LEDGERS=false
BATCH_MATERIALIZE_ACTIVE_SET=false
BATCH_MATERIALIZE_PROFILE=""
BATCH_MATERIALIZE_FILE=""
BATCH_NAME=""
BATCH_SILENT=false
BATCH_VALIDATE_ONLY=false
BATCH_ADD_CHILD=""
BATCH_REMOVE_CHILD=""
BATCH_CHILDREN=""
BATCH_CHILDREN_SET=false
BATCH_ASSIGNED_TO=""
BATCH_ASSIGNED_TO_SET=false
BATCH_ANCHOR=""
BATCH_ANCHOR_SET=false
BATCH_FOLLOWUP_KIND=""
BATCH_FOLLOWUP_KIND_SET=false
BATCH_VERIFICATION_BASELINE=""
BATCH_VERIFICATION_BASELINE_SET=false
BATCH_PLAN_APPROVED_AT=""
BATCH_PLAN_APPROVED_AT_SET=false
BATCH_PREMISE_BASELINE=""
BATCH_PREMISE_BASELINE_SET=false
# Parent-only integration fields (t2510_1; lib/integration_fields.sh).
BATCH_INTEGRATION_BRANCH=""
BATCH_INTEGRATION_BRANCH_SET=false
BATCH_INTEGRATION_BASE=""
BATCH_INTEGRATION_BASE_SET=false
BATCH_INTEGRATION_TARGET=""
BATCH_INTEGRATION_TARGET_SET=false
BATCH_INTEGRATION_LANDING=""
BATCH_INTEGRATION_LANDING_SET=false
BATCH_BOARDCOL=""
BATCH_BOARDCOL_SET=false
BATCH_BOARDIDX=""
BATCH_BOARDIDX_SET=false
BATCH_BOARDGROUP=""
BATCH_BOARDGROUP_SET=false
BATCH_ISSUE=""
BATCH_ISSUE_SET=false
BATCH_PULL_REQUEST=""
BATCH_PULL_REQUEST_SET=false
BATCH_CONTRIBUTOR=""
BATCH_CONTRIBUTOR_SET=false
BATCH_CONTRIBUTOR_EMAIL=""
BATCH_CONTRIBUTOR_EMAIL_SET=false
BATCH_FOLDED_TASKS=""
BATCH_FOLDED_TASKS_SET=false
BATCH_FOLDED_INTO=""
BATCH_FOLDED_INTO_SET=false
BATCH_IMPLEMENTED_WITH=""
BATCH_IMPLEMENTED_WITH_SET=false
BATCH_COMMIT=false

# Current values (parsed from file)
CURRENT_PRIORITY=""
CURRENT_PRIORITY_CHANGED_AT=""
CURRENT_PRIORITY_REASONS=""
CURRENT_PRIORITY_EXPLANATION=""
CURRENT_PRIORITY_VERIFIED_AT=""
CURRENT_RISK_CODE_HEALTH=""
CURRENT_RISK_GOAL_ACHIEVEMENT=""
CURRENT_RISK_MITIGATION_TASKS=""
CURRENT_GATES=""
CURRENT_ALSO_BLOCKS_DEPENDENTS=""
CURRENT_EFFORT=""
CURRENT_DEPS=""
CURRENT_XDEPS=""
CURRENT_XDEPREPO=""
CURRENT_VERIFIES=""
CURRENT_TYPE=""
CURRENT_STATUS=""
CURRENT_LABELS=""
CURRENT_CREATED_AT=""
CURRENT_DESCRIPTION=""
CURRENT_CHILDREN_TO_IMPLEMENT=""
CURRENT_ASSIGNED_TO=""
CURRENT_ANCHOR=""
CURRENT_FOLLOWUP_KIND=""
CURRENT_BOARDCOL=""
CURRENT_BOARDIDX=""
# Presence is tracked separately from value: `boardgroup: ""` is a TOMBSTONE
# (explicitly ungrouped), which is NOT the same as the key being absent.
CURRENT_BOARDGROUP=""
CURRENT_BOARDGROUP_PRESENT=false
CURRENT_ISSUE=""
CURRENT_PULL_REQUEST=""
CURRENT_CONTRIBUTOR=""
CURRENT_CONTRIBUTOR_EMAIL=""
CURRENT_FOLDED_TASKS=""
CURRENT_FOLDED_INTO=""
CURRENT_IMPLEMENTED_WITH=""
CURRENT_FILE_REFERENCES=""
CURRENT_VERIFICATION_BASELINE=""
CURRENT_PLAN_APPROVED_AT=""
CURRENT_PREMISE_BASELINE=""
CURRENT_INTEGRATION_BRANCH=""
CURRENT_INTEGRATION_BASE=""
CURRENT_INTEGRATION_TARGET=""
CURRENT_INTEGRATION_LANDING=""

# --- Helper Functions ---

show_help() {
    cat << 'EOF'
Usage: aitask_update.sh [OPTIONS] [TASK_NUMBER]

Update an existing AI task file.

Interactive mode (default):
  Run without --batch for interactive task selection and editing with fzf.
  If TASK_NUMBER is provided, skip task selection and edit that task directly.

Batch mode (for automation):
  --batch                Enable batch mode (non-interactive)
  TASK_NUMBER            Task number to update (required in batch mode)

Metadata options (batch mode):
  --priority, -p LEVEL   Priority: high, medium-high, medium, medium-low, low
  --risk-code-health LEVEL
                         Code-health risk: high, medium, low (planning output;
                         use "" to clear). Display-only — not a sort dimension.
  --risk-goal-achievement LEVEL
                         Goal-achievement risk: high, medium, low (planning
                         output; use "" to clear). Display-only.
  --risk-mitigation-tasks IDS
                         Risk-mitigation task IDs (comma-separated, replaces
                         all; use "" to clear). Written by the risk-mitigation
                         procedure via read-modify-write.
  --effort, -e LEVEL     Effort: low, medium, high
  --status, -s STATUS    Status: Ready, Editing, Implementing, Postponed, Done, Folded
  --type TYPE            Issue type (see aitasks/metadata/task_types.txt)
  --deps DEPS            Dependencies (comma-separated task numbers, replaces all)
  --xdeps DEPS           Cross-repo dependencies (comma-separated task numbers,
                         replaces all). Requires --xdeprepo. Pass "" to clear
                         both fields.
  --xdeprepo NAME        Cross-repo project name (resolved via the registry)
                         that --xdeps numbers refer to. Required when --xdeps
                         is set; both must be cleared together.

Verifies options (batch mode; usually manual-verification tasks, but any
issue_type may carry a verifies list):
  --verifies VERIFIES    Verifies list (comma-separated task IDs, replaces all)
  --add-verifies ID      Add a task ID to verifies (can be repeated)
  --remove-verifies ID   Remove a task ID from verifies (can be repeated)
  --verification-baseline VALUE
                         Commit a manual-verification checklist is known to
                         match, as "<sha> @ <YYYY-MM-DD HH:MM>" (use "" to
                         clear). Read by aitask_verification_stale.sh to decide
                         whether the checklist may have gone stale.

Priority record (batch mode):
  --priority-reasons KINDS
                         Why the task has its priority (comma-separated,
                         replaces all; "" clears): edge_case, blocks_in_flight,
                         correctness_risk, cleanup, user_facing,
                         enables_planned, current_focus, out_of_focus.
  --priority-explanation TEXT
                         The reasons in one line of plain text, at most 500
                         characters, an emoji counting as two ("" clears).
  --priority-verified-at TS
                         When the user confirmed this priority, as
                         "<YYYY-MM-DD HH:MM>" or "now" ("" clears). Pass it only
                         after the user has confirmed. A call that changes the
                         priority, its reasons or its explanation without this
                         flag clears the date; a changed priority also drops the
                         old reasons and explanation unless the call sets them.

Deferred-plan marker (batch mode):
  --plan-approved-at TS  Marks the task as "plan approved, implementation
                         deliberately deferred", as "<YYYY-MM-DD HH:MM>". Pass
                         the literal "now" to stamp the current time, or "" to
                         clear (the marker is invalidated whenever the approved
                         plan stops being implementation-ready). Written by the
                         task-workflow Approved-Plan Stop Sequence; read by
                         `ait ls -v` / --plan-approved and by the planning
                         step's existing-plan prompt. Display and prompting
                         only -- it never routes the workflow.

Premise baseline (batch mode):
  --premise-baseline VALUE
                         Commit at which the task's premise was last known
                         valid, as "<sha> @ <YYYY-MM-DD HH:MM>". A bare <sha>
                         is stamped with the current time; "" clears. <sha>
                         must be a full 40- or 64-hex commit id that exists in
                         this repository -- symbolic revisions (HEAD, a branch,
                         an abbreviation) are rejected, never resolved; pass
                         the output of `git rev-parse --verify <rev>^{commit}`.
                         Read by aitask_premise_stale.sh.

Integration branch (batch mode, parent tasks only; preview):
  --integration-branch BRANCH
  --integration-base BRANCH
  --integration-target BRANCH
                         Declare the parent's integration branch, the branch it
                         is cut from, and the branch it lands on. All three or
                         none; "" clears. Not enabled yet (requires
                         AIT_INTEGRATION_PREVIEW=1) and never in legacy mode;
                         clearing is always allowed.

Label options (batch mode):
  --labels, -l LABELS    Labels (comma-separated, replaces all existing labels).
                         Sanitized, and any new label is registered in
                         aitasks/metadata/labels.txt and committed with the task
                         — same as --add-label, so both ways of naming a label
                         grow the vocabulary identically.
  --add-label LABEL      Add a label (can be repeated). Sanitized and registered
                         in aitasks/metadata/labels.txt.
  --remove-label LABEL   Remove a label (can be repeated). Matched verbatim
                         against the current frontmatter so legacy raw labels
                         stay removable; never unregisters from labels.txt.

Gate options (batch mode):
  --gates GATES          Declared gate set (comma-separated names, replaces all;
                         empty clears it). See aitasks/metadata/gates.yaml.
  --also-blocks-dependents GATES
                         Per-task extra gates required before dependents unblock
                         (comma-separated, replaces all; empty clears it).
                         Augments the registry's blocks_dependents defaults.
  --active-gates CSV, --active-gates-filtered CSV,
  --active-gates-profile NAME, --active-gates-digest DIGEST
                         The derived active-gates tuple (t635_33), written by
                         `aitask_gate.sh materialize-active` — not intended for
                         manual use. ATOMIC: pass all four or none (a strict
                         subset is rejected with no file change). An empty
                         --active-gates CSV persists the load-bearing
                         `active_gates: []` (fully profile-filtered task).
  --clear-active-gates   Remove the whole active-gates tuple (grouped deletion;
                         raw `gates:` then governs). Mutually exclusive with
                         the --active-gates* flags.
  --materialize-active PROFILE
                         Internal (behind `aitask_gate.sh materialize-active`):
                         compute the tuple under PROFILE and write it, all
                         under the task's ledger locks; a failed compute drops
                         a stale tuple in the same locked write. Prints one
                         result line. Takes only --batch, the task id,
                         --materialize-file and --silent.
  --materialize-file FILE
                         With --materialize-active: the task file the caller
                         resolved (an active or loose archived file of that
                         task id). It is computed, written and re-checked under
                         the locks; this script's own lookup is not used.

Description options (batch mode):
  --description, -d DESC New description text (replaces the existing one). The
                         task's live ledgers on disk -- '## Inbox' notes and
                         '## Gate Runs' records -- are kept, whatever copy of
                         them DESC carries.
  --desc-file FILE       Read description from file (use - for stdin); the
                         live ledgers are kept the same way.
  --replace-ledgers      Write the given description as given, live ledgers
                         included, instead of keeping the ones on disk
                         (requires --description or --desc-file). Trailing
                         blank lines of a --desc-file input are dropped; an
                         empty description is refused.

Board options (batch mode):
  --boardcol COL           Board column ID (e.g., now, next, backlog)
  --boardidx IDX           Board sort index (integer)
  --boardgroup SLUG        In-column board group slug ([a-z0-9_]+); "" clears

Issue tracking options (batch mode):
  --issue URL              Issue tracker URL (e.g., GitHub issue URL; use "" to clear)

Assignment options (batch mode):
  --assigned-to, -a EMAIL  Email of assigned person (use "" to clear)
  --anchor ID            Topic-anchor task id / group key (use "" to clear).
                         Accepts N / N_M (leading "t" stripped); validated to
                         exist when non-empty.
  --followup-kind KIND   Auto-spawned follow-up provenance (use "" to clear).
                         One of: manual_verification, risk_mitigation,
                         upstream_defect, verification_failure, carry_over,
                         qa_test_gap, review_finding, docs_gap.
                         "manual_verification" requires issue_type
                         "manual_verification" (checked on the RESULTING pair).

Agent tracking options (batch mode):
  --implemented-with STR Agent string that implemented this task (e.g., "claudecode/opus4_6"; use "" to clear)

Folded task options (batch mode):
  --folded-tasks TASKS   Folded task IDs (comma-separated, e.g., "106,129_5"; use "" to clear)
  --folded-into NUM      Task number this task was folded into (use "" to clear)

Child task options (batch mode):
  --add-child CHILD_ID   Add child to children_to_implement list
  --remove-child CHILD_ID Remove child from children_to_implement list
  --children CHILDREN    Set children_to_implement (comma-separated, replaces all)

File reference options (batch mode):
  --file-ref REF         Append a file reference; repeatable. REF format:
                         PATH | PATH:N | PATH:N-M | PATH:N-M^N-M^... (^ joins ranges).
                         Dedup is exact-string only (order-sensitive).
  --remove-file-ref REF  Remove a file reference by exact-string match; repeatable.

Cross-repo options (batch mode only):
  --project NAME         Update a task in a sibling aitasks project resolved
                         via the per-user registry (~/.config/aitasks/projects.yaml).
                         Requires --batch. Only administrative fields can be
                         updated cross-repo: --xdeps, --xdeprepo, --labels,
                         --add-label, --remove-label, --priority, --effort,
                         --deps, --assigned-to, --boardcol, --boardidx, and
                         --status (Ready|Editing|Postponed only), plus
                         --commit and --silent. Any other option is refused
                         before anything runs in the other project; so are
                         --name (rename) and --status Implementing|Done|Folded
                         (workflow transitions go through the cross-repo
                         project's own /aitask-pick).
                         A lock-check inside the cross-repo project refuses
                         the update if the task is locked by a different
                         host/owner.

Other options:
  --name, -n NAME        Rename task (changes filename, sanitizes input)
  --commit               Automatically commit changes to git
  --silent               Output only filename on success (batch mode)
  --validate-only        Batch mode: run every check this update would run
                         (validators, refusals, and the writer preflight on
                         the task and on a parent it would rewrite), then exit
                         without writing anything. Exit 0 = the same call
                         without --validate-only would be accepted. For a
                         caller that must know before an irreversible step.
  --help, -h             Show this help

Examples:
  # Interactive mode - select task with fzf
  ./aitask_update.sh

  # Interactive mode - edit specific task
  ./aitask_update.sh 25

  # Batch mode - update priority
  ./aitask_update.sh --batch 25 --priority high

  # Batch mode - update multiple fields
  ./aitask_update.sh --batch 25 -p low -e high -s Editing

  # Batch mode - replace all labels
  ./aitask_update.sh --batch 25 --labels "ui,backend"

  # Batch mode - add/remove individual labels
  ./aitask_update.sh --batch 25 --add-label "urgent" --remove-label "low-priority"

  # Batch mode - update description
  ./aitask_update.sh --batch 25 -d "New description text"

  # Batch mode - rename task
  ./aitask_update.sh --batch 25 --name "new_task_name"

  # Batch mode - add child to parent's children_to_implement
  ./aitask_update.sh --batch 10 --add-child t10_1

  # Batch mode - remove child (when child is completed)
  ./aitask_update.sh --batch 10 --remove-child t10_1

  # Batch mode - update child task (use parent_child format)
  ./aitask_update.sh --batch 10_1 --status Done
EOF
}

parse_args() {
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --batch) BATCH_MODE=true; shift ;;
            --priority|-p) BATCH_PRIORITY="$2"; shift 2 ;;
            --priority-reasons) BATCH_PRIORITY_REASONS="$2"; BATCH_PRIORITY_REASONS_SET=true; shift 2 ;;
            --priority-explanation) BATCH_PRIORITY_EXPLANATION="$2"; BATCH_PRIORITY_EXPLANATION_SET=true; shift 2 ;;
            --priority-verified-at) BATCH_PRIORITY_VERIFIED_AT="$2"; BATCH_PRIORITY_VERIFIED_AT_SET=true; shift 2 ;;
            --risk-code-health) BATCH_RISK_CODE_HEALTH="$2"; BATCH_RISK_CODE_HEALTH_SET=true; shift 2 ;;
            --risk-goal-achievement) BATCH_RISK_GOAL_ACHIEVEMENT="$2"; BATCH_RISK_GOAL_ACHIEVEMENT_SET=true; shift 2 ;;
            --risk-mitigation-tasks) BATCH_RISK_MITIGATION_TASKS="$2"; BATCH_RISK_MITIGATION_TASKS_SET=true; shift 2 ;;
            --gates) BATCH_GATES="$2"; BATCH_GATES_SET=true; shift 2 ;;
            --also-blocks-dependents) BATCH_ALSO_BLOCKS_DEPENDENTS="$2"; BATCH_ALSO_BLOCKS_DEPENDENTS_SET=true; shift 2 ;;
            --active-gates) BATCH_ACTIVE_GATES="$2"; BATCH_ACTIVE_GATES_SET=true; shift 2 ;;
            --active-gates-filtered) BATCH_ACTIVE_GATES_FILTERED="$2"; BATCH_ACTIVE_GATES_FILTERED_SET=true; shift 2 ;;
            --active-gates-profile) BATCH_ACTIVE_GATES_PROFILE="$2"; BATCH_ACTIVE_GATES_PROFILE_SET=true; shift 2 ;;
            --active-gates-digest) BATCH_ACTIVE_GATES_DIGEST="$2"; BATCH_ACTIVE_GATES_DIGEST_SET=true; shift 2 ;;
            --clear-active-gates) BATCH_CLEAR_ACTIVE_GATES=true; shift ;;
            --effort|-e) BATCH_EFFORT="$2"; shift 2 ;;
            --status|-s) BATCH_STATUS="$2"; shift 2 ;;
            --type) BATCH_TYPE="$2"; shift 2 ;;
            --deps) BATCH_DEPS="$2"; BATCH_DEPS_SET=true; shift 2 ;;
            --xdeps) BATCH_XDEPS="$2"; BATCH_XDEPS_SET=true; shift 2 ;;
            --xdeprepo) BATCH_XDEPREPO="$2"; BATCH_XDEPREPO_SET=true; shift 2 ;;
            --verifies) BATCH_VERIFIES="$2"; BATCH_VERIFIES_SET=true; shift 2 ;;
            --add-verifies) BATCH_ADD_VERIFIES+=("$2"); shift 2 ;;
            --remove-verifies) BATCH_REMOVE_VERIFIES+=("$2"); shift 2 ;;
            --labels|-l) BATCH_LABELS="$2"; BATCH_LABELS_SET=true; shift 2 ;;
            --add-label) BATCH_ADD_LABELS+=("$2"); shift 2 ;;
            --remove-label) BATCH_REMOVE_LABELS+=("$2"); shift 2 ;;
            --file-ref) validate_file_ref "$2"; BATCH_ADD_FILE_REFS+=("$2"); shift 2 ;;
            --remove-file-ref) validate_file_ref "$2"; BATCH_REMOVE_FILE_REFS+=("$2"); shift 2 ;;
            --description|-d) BATCH_DESC="$2"; shift 2 ;;
            --desc-file) BATCH_DESC_FILE="$2"; shift 2 ;;
            --replace-ledgers) BATCH_REPLACE_LEDGERS=true; shift ;;
            --materialize-active) BATCH_MATERIALIZE_PROFILE="${2:-}"; BATCH_MATERIALIZE_ACTIVE_SET=true; shift 2 ;;
            --materialize-file) BATCH_MATERIALIZE_FILE="${2:-}"; shift 2 ;;
            --name|-n) BATCH_NAME="$2"; shift 2 ;;
            --add-child) BATCH_ADD_CHILD="$2"; shift 2 ;;
            --remove-child) BATCH_REMOVE_CHILD="$2"; shift 2 ;;
            --children) BATCH_CHILDREN="$2"; BATCH_CHILDREN_SET=true; shift 2 ;;
            --assigned-to|-a) BATCH_ASSIGNED_TO="$2"; BATCH_ASSIGNED_TO_SET=true; shift 2 ;;
            --anchor) BATCH_ANCHOR="$2"; BATCH_ANCHOR_SET=true; shift 2 ;;
            --followup-kind) BATCH_FOLLOWUP_KIND="$2"; BATCH_FOLLOWUP_KIND_SET=true; shift 2 ;;
            --verification-baseline) BATCH_VERIFICATION_BASELINE="$2"; BATCH_VERIFICATION_BASELINE_SET=true; shift 2 ;;
            --plan-approved-at) BATCH_PLAN_APPROVED_AT="$2"; BATCH_PLAN_APPROVED_AT_SET=true; shift 2 ;;
            --premise-baseline) BATCH_PREMISE_BASELINE="$2"; BATCH_PREMISE_BASELINE_SET=true; shift 2 ;;
            --integration-branch) BATCH_INTEGRATION_BRANCH="$2"; BATCH_INTEGRATION_BRANCH_SET=true; shift 2 ;;
            --integration-base) BATCH_INTEGRATION_BASE="$2"; BATCH_INTEGRATION_BASE_SET=true; shift 2 ;;
            --integration-target) BATCH_INTEGRATION_TARGET="$2"; BATCH_INTEGRATION_TARGET_SET=true; shift 2 ;;
            # Internal: written by the workflow's final-land / reconcile
            # (t2510_5), deliberately absent from the usage text.
            --integration-landing) BATCH_INTEGRATION_LANDING="$2"; BATCH_INTEGRATION_LANDING_SET=true; shift 2 ;;
            --boardcol) BATCH_BOARDCOL="$2"; BATCH_BOARDCOL_SET=true; shift 2 ;;
            --boardidx) BATCH_BOARDIDX="$2"; BATCH_BOARDIDX_SET=true; shift 2 ;;
            --boardgroup) BATCH_BOARDGROUP="$2"; BATCH_BOARDGROUP_SET=true; shift 2 ;;
            --issue) BATCH_ISSUE="$2"; BATCH_ISSUE_SET=true; shift 2 ;;
            --pull-request) BATCH_PULL_REQUEST="$2"; BATCH_PULL_REQUEST_SET=true; shift 2 ;;
            --contributor) BATCH_CONTRIBUTOR="$2"; BATCH_CONTRIBUTOR_SET=true; shift 2 ;;
            --contributor-email) BATCH_CONTRIBUTOR_EMAIL="$2"; BATCH_CONTRIBUTOR_EMAIL_SET=true; shift 2 ;;
            --folded-tasks) BATCH_FOLDED_TASKS="$2"; BATCH_FOLDED_TASKS_SET=true; shift 2 ;;
            --folded-into) BATCH_FOLDED_INTO="$2"; BATCH_FOLDED_INTO_SET=true; shift 2 ;;
            --implemented-with) BATCH_IMPLEMENTED_WITH="$2"; BATCH_IMPLEMENTED_WITH_SET=true; shift 2 ;;
            --commit) BATCH_COMMIT=true; shift ;;
            --silent) BATCH_SILENT=true; shift ;;
            --validate-only) BATCH_VALIDATE_ONLY=true; shift ;;
            --help|-h) show_help; exit 0 ;;
            -*)
                die "Unknown option: $1"
                ;;
            *)
                # Positional argument - task number or child task ID
                # Support formats: 25 (parent), 25_1 (child), t25_1 (child with prefix)
                if [[ "$1" =~ ^t?[0-9]+(_[0-9]+)?$ ]]; then
                    BATCH_TASK_NUM="${1#t}"  # Remove leading 't' if present
                    shift
                else
                    die "Invalid task number: $1 (use format: 25, 25_1, or t25_1)"
                fi
                ;;
        esac
    done
}

# --- Task Resolution ---

resolve_task_file() {
    local task_id="$1"
    local files

    # Check if it's a child task ID (e.g., "10_1" or "t10_1")
    if [[ "$task_id" =~ ^([0-9]+)_([0-9]+)$ ]]; then
        local parent_num="${BASH_REMATCH[1]}"
        local child_num="${BASH_REMATCH[2]}"
        local child_dir="$TASK_DIR/t${parent_num}"

        files=$(ls "$child_dir"/t${parent_num}_${child_num}_*.md 2>/dev/null || true)

        if [[ -z "$files" ]]; then
            die "No child task file found for t${parent_num}_${child_num}"
        fi
    else
        # Regular task
        files=$(ls "$TASK_DIR"/t${task_id}_*.md 2>/dev/null || true)

        if [[ -z "$files" ]]; then
            die "No task file found for task number $task_id"
        fi
    fi

    local count
    count=$(echo "$files" | wc -l)

    if [[ "$count" -gt 1 ]]; then
        die "Multiple task files found for task $task_id. Run 'ait setup' to initialize the atomic task ID counter and prevent future duplicates."
    fi

    echo "$files"
}

# materialize_target_or_die <task_id> <file> -- validate a caller-resolved task
# file for --materialize-active and print it. It must be a readable regular
# file whose name and directory belong to <task_id> (child files sit in
# t<parent>/), since the locks this script takes are keyed by the id.
materialize_target_or_die() {
    local task_id="$1" file="$2" base dir
    [[ -n "$file" && -f "$file" && -r "$file" ]] \
        || die "--materialize-file: not a readable task file: $file"
    base="$(basename "$file")"
    dir="$(basename "$(dirname "$file")")"
    if [[ "$task_id" =~ ^([0-9]+)_([0-9]+)$ ]]; then
        [[ "$base" == "t${BASH_REMATCH[1]}_${BASH_REMATCH[2]}_"*.md && "$dir" == "t${BASH_REMATCH[1]}" ]] \
            || die "--materialize-file: $file is not a file of task t${task_id}"
    else
        [[ "$base" == "t${task_id}_"*.md && "$dir" != "t${task_id}" ]] \
            || die "--materialize-file: $file is not a file of task t${task_id}"
    fi
    printf '%s\n' "$file"
}

# --- YAML Parsing ---

parse_yaml_frontmatter() {
    local file_path="$1"

    # Reset current values
    CURRENT_PRIORITY="medium"
    CURRENT_PRIORITY_CHANGED_AT=""
    CURRENT_PRIORITY_REASONS=""
    CURRENT_PRIORITY_EXPLANATION=""
    CURRENT_PRIORITY_VERIFIED_AT=""
    # risk has NO default — absent means unset (omit-by-default).
    CURRENT_RISK_CODE_HEALTH=""
    CURRENT_RISK_GOAL_ACHIEVEMENT=""
    CURRENT_RISK_MITIGATION_TASKS=""
    CURRENT_GATES=""
    # gates: is presence-tracked too (t635_33): an explicit `gates: []` is a
    # deliberate opt-out (never backfilled from a profile, and a resolve input
    # authenticated by the tuple's gates-half digest) — dropping the key on an
    # unrelated rewrite would both revoke the opt-out at the next resolve and
    # instantly stale every freshly written tuple.
    CURRENT_GATES_PRESENT=false
    CURRENT_ALSO_BLOCKS_DEPENDENTS=""
    # Active-gates tuple (t635_33). Presence-tracked: an explicit
    # `active_gates: []` is load-bearing (fully profile-filtered task) and must
    # survive unrelated rewrites — value emptiness cannot express that.
    CURRENT_ACTIVE_GATES=""
    CURRENT_ACTIVE_GATES_FILTERED=""
    CURRENT_ACTIVE_GATES_PROFILE=""
    CURRENT_ACTIVE_GATES_DIGEST=""
    CURRENT_ACTIVE_TUPLE_PRESENT=false
    CURRENT_EFFORT="medium"
    CURRENT_DEPS=""
    CURRENT_XDEPS=""
    CURRENT_XDEPREPO=""
    CURRENT_TYPE="feature"
    CURRENT_STATUS="Ready"
    CURRENT_LABELS=""
    CURRENT_CREATED_AT=""
    CURRENT_DESCRIPTION=""
    CURRENT_CHILDREN_TO_IMPLEMENT=""
    CURRENT_ASSIGNED_TO=""
    CURRENT_ANCHOR=""
    CURRENT_FOLLOWUP_KIND=""
    CURRENT_BOARDCOL=""
    CURRENT_BOARDIDX=""
    CURRENT_BOARDGROUP=""
    CURRENT_BOARDGROUP_PRESENT=false
    CURRENT_ISSUE=""
    CURRENT_FOLDED_TASKS=""
    CURRENT_FOLDED_INTO=""
    CURRENT_IMPLEMENTED_WITH=""
    CURRENT_FILE_REFERENCES=""
    CURRENT_VERIFICATION_BASELINE=""
    CURRENT_PLAN_APPROVED_AT=""
    CURRENT_PREMISE_BASELINE=""
    CURRENT_INTEGRATION_BRANCH=""
    CURRENT_INTEGRATION_BASE=""
    CURRENT_INTEGRATION_TARGET=""
    CURRENT_INTEGRATION_LANDING=""
    # Every key the line regex below matched, modeled or not, space-separated
    # (keys are [a-z_]+). frontmatter_keys_preflight compares it with the keys
    # YAML reads (lib/frontmatter_keys.sh).
    CURRENT_SEEN_KEYS=""

    # Read entire file content
    local file_content
    file_content=$(cat "$file_path")

    local first_line
    first_line=$(echo "$file_content" | head -n 1)

    # Check if it's YAML front matter
    if [[ "$first_line" != "---" ]]; then
        # No YAML front matter, entire file is description
        CURRENT_DESCRIPTION="$file_content"
        return
    fi

    # Find the end of YAML front matter (second ---)
    local yaml_end_line
    yaml_end_line=$(echo "$file_content" | tail -n +2 | grep -n "^---$" | head -1 | cut -d: -f1)

    if [[ -z "$yaml_end_line" ]]; then
        # No closing ---, treat as description
        CURRENT_DESCRIPTION="$file_content"
        return
    fi

    # Extract YAML content (between first and second ---)
    local yaml_content
    yaml_content=$(echo "$file_content" | head -n $((yaml_end_line + 1)) | tail -n +2 | head -n $((yaml_end_line - 1)))

    # Parse YAML key-value pairs. join_yaml_flow_lists first rejoins any
    # flow-sequence value (children_to_implement, depends, labels, ...) that
    # the board wrapped across multiple lines — otherwise the continuation
    # lines fail the key regex below and their entries are silently dropped.
    while IFS= read -r line; do
        if [[ "$line" =~ ^([a-z_]+):(.*)$ ]]; then
            local key="${BASH_REMATCH[1]}"
            local value="${BASH_REMATCH[2]}"
            CURRENT_SEEN_KEYS+="$key "
            # Trim leading/trailing whitespace
            value=$(echo "$value" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')

            case "$key" in
                priority) CURRENT_PRIORITY="$value" ;;
                priority_changed_at) CURRENT_PRIORITY_CHANGED_AT="$value" ;;
                priority_reasons) CURRENT_PRIORITY_REASONS=$(parse_yaml_list "$value") ;;
                # The raw YAML scalar, quotes included: re-emitted verbatim.
                priority_explanation) CURRENT_PRIORITY_EXPLANATION="$value" ;;
                priority_verified_at) CURRENT_PRIORITY_VERIFIED_AT="$value" ;;
                risk_code_health) CURRENT_RISK_CODE_HEALTH="$value" ;;
                risk_goal_achievement) CURRENT_RISK_GOAL_ACHIEVEMENT="$value" ;;
                risk_mitigation_tasks)
                    CURRENT_RISK_MITIGATION_TASKS=$(parse_yaml_list "$value")
                    CURRENT_RISK_MITIGATION_TASKS=$(normalize_task_ids "$CURRENT_RISK_MITIGATION_TASKS")
                    ;;
                effort) CURRENT_EFFORT="$value" ;;
                depends)
                    CURRENT_DEPS=$(parse_yaml_list "$value")
                    CURRENT_DEPS=$(normalize_task_ids "$CURRENT_DEPS")
                    ;;
                xdeps)
                    CURRENT_XDEPS=$(parse_yaml_list "$value")
                    CURRENT_XDEPS=$(normalize_task_ids "$CURRENT_XDEPS")
                    ;;
                xdeprepo) CURRENT_XDEPREPO="$value" ;;
                verifies)
                    CURRENT_VERIFIES=$(parse_yaml_list "$value")
                    CURRENT_VERIFIES=$(normalize_task_ids "$CURRENT_VERIFIES")
                    ;;
                issue_type) CURRENT_TYPE="$value" ;;
                status) CURRENT_STATUS="$value" ;;
                labels)
                    CURRENT_LABELS=$(parse_yaml_list "$value")
                    ;;
                gates)
                    CURRENT_GATES=$(parse_yaml_list "$value")
                    CURRENT_GATES_PRESENT=true
                    ;;
                also_blocks_dependents)
                    CURRENT_ALSO_BLOCKS_DEPENDENTS=$(parse_yaml_list "$value")
                    ;;
                active_gates)
                    CURRENT_ACTIVE_GATES=$(parse_yaml_list "$value")
                    CURRENT_ACTIVE_TUPLE_PRESENT=true
                    ;;
                active_gates_filtered)
                    CURRENT_ACTIVE_GATES_FILTERED=$(parse_yaml_list "$value")
                    ;;
                active_gates_profile) CURRENT_ACTIVE_GATES_PROFILE="$value" ;;
                active_gates_digest) CURRENT_ACTIVE_GATES_DIGEST="$value" ;;
                children_to_implement)
                    CURRENT_CHILDREN_TO_IMPLEMENT=$(parse_yaml_list "$value")
                    CURRENT_CHILDREN_TO_IMPLEMENT=$(normalize_task_ids "$CURRENT_CHILDREN_TO_IMPLEMENT")
                    ;;
                created_at) CURRENT_CREATED_AT="$value" ;;
                assigned_to) CURRENT_ASSIGNED_TO="$value" ;;
                anchor) CURRENT_ANCHOR="$value" ;;
                followup_kind) CURRENT_FOLLOWUP_KIND="$value" ;;
                boardcol) CURRENT_BOARDCOL="$value" ;;
                boardidx) CURRENT_BOARDIDX="$value" ;;
                boardgroup)
                    CURRENT_BOARDGROUP="$value"
                    CURRENT_BOARDGROUP_PRESENT=true
                    ;;
                issue) CURRENT_ISSUE="$value" ;;
                pull_request) CURRENT_PULL_REQUEST="$value" ;;
                contributor) CURRENT_CONTRIBUTOR="$value" ;;
                contributor_email) CURRENT_CONTRIBUTOR_EMAIL="$value" ;;
                folded_tasks)
                    CURRENT_FOLDED_TASKS=$(parse_yaml_list "$value")
                    ;;
                folded_into) CURRENT_FOLDED_INTO="$value" ;;
                implemented_with) CURRENT_IMPLEMENTED_WITH="$value" ;;
                file_references)
                    # Captured below from the UNJOINED text, verbatim.
                    ;;
                verification_baseline) CURRENT_VERIFICATION_BASELINE="$value" ;;
                plan_approved_at) CURRENT_PLAN_APPROVED_AT="$value" ;;
                premise_baseline) CURRENT_PREMISE_BASELINE="$value" ;;
                integration_branch) CURRENT_INTEGRATION_BRANCH="$value" ;;
                integration_base) CURRENT_INTEGRATION_BASE="$value" ;;
                integration_target) CURRENT_INTEGRATION_TARGET="$value" ;;
                integration_landing) CURRENT_INTEGRATION_LANDING="$value" ;;
            esac
        fi
    done < <(printf '%s\n' "$yaml_content" | join_yaml_flow_lists)

    # file_references: is carried as its ORIGINAL physical lines (t2209), so an
    # update that does not touch file refs leaves it byte-identical -- quoting,
    # wrapping and comments included. Re-serializing it from a parsed value used
    # to strip quotes and spaces (`["a,b.py"]` -> `[a, b.py]`). A field whose
    # value is empty or `[]` is still dropped, as before.
    CURRENT_FILE_REFERENCES=$(printf '%s\n' "$yaml_content" | yaml_field_block file_references)
    if [[ "$CURRENT_FILE_REFERENCES" != *$'\n'* ]]; then
        local _fr_value="${CURRENT_FILE_REFERENCES#file_references:}"
        _fr_value="${_fr_value#"${_fr_value%%[![:space:]]*}"}"
        _fr_value="${_fr_value%"${_fr_value##*[![:space:]]}"}"
        if [[ -z "$_fr_value" || "$_fr_value" =~ ^\[[[:space:]]*\]$ ]]; then
            CURRENT_FILE_REFERENCES=""
        fi
    fi

    # Extract description (everything after YAML block)
    local total_lines
    total_lines=$(echo "$file_content" | wc -l)
    local desc_start=$((yaml_end_line + 2))

    if [[ $desc_start -le $total_lines ]]; then
        # Get content after YAML and remove leading blank lines
        CURRENT_DESCRIPTION=$(echo "$file_content" | tail -n +$desc_start | sed -n '/./,$p')
    fi
}

# --- Name Sanitization ---

sanitize_name() {
    local name="$1"
    # Convert to lowercase, replace spaces with underscores, remove special chars
    echo "$name" | tr '[:upper:]' '[:lower:]' | tr ' ' '_' | tr -cd 'a-z0-9_' | sed 's/__*/_/g' | sed 's/^_//;s/_$//' | cut -c1-60
}

get_timestamp() {
    date '+%Y-%m-%d %H:%M'
}

# --- Priority group (lib/priority_state.py) ---

# priority_state_py <args...> -- run lib/priority_state.py. Status 3 when no
# Python is available; otherwise its own (1 = refused, reason on stderr).
priority_state_py() {
    local py
    py="$(resolve_python 2>/dev/null)" || py=""
    [[ -n "$py" ]] || return 3
    PYTHONDONTWRITEBYTECODE=1 "$py" "$SCRIPT_DIR/lib/priority_state.py" "$@"
}

# new_priority_stamp -- "<UTC epoch milliseconds>-<8 hex digits>". Bash 4 has no
# EPOCHREALTIME; there Python makes the stamp. Never whole seconds: a stamp that
# loses its milliseconds would order two changes wrongly.
new_priority_stamp() {
    local digits="${EPOCHREALTIME:-}"
    digits="${digits//[!0-9]/}"     # the decimal separator follows the locale
    if [[ ${#digits} -eq 16 ]]; then
        printf '%s-%04x%04x\n' "${digits:0:13}" "$RANDOM" "$RANDOM"
    else
        priority_state_py --stamp
    fi
}

# validate_priority_flag_values -- check the --priority-* values before any file
# is touched, and replace them with the form that is written.
validate_priority_flag_values() {
    local out rc
    if [[ "$BATCH_PRIORITY_REASONS_SET" == true && -n "$BATCH_PRIORITY_REASONS" ]]; then
        rc=0
        out="$(priority_state_py --check-reasons "$BATCH_PRIORITY_REASONS" 2>&1)" || rc=$?
        [[ $rc -ne 3 ]] || die "Cannot check --priority-reasons: no python interpreter found. Run 'ait setup' to repair it."
        [[ $rc -eq 0 ]] || die "Invalid --priority-reasons: $out"
        BATCH_PRIORITY_REASONS="$out"
    fi
    if [[ "$BATCH_PRIORITY_EXPLANATION_SET" == true && -n "$BATCH_PRIORITY_EXPLANATION" ]]; then
        rc=0
        out="$(priority_state_py --quote-explanation "$BATCH_PRIORITY_EXPLANATION" 2>&1)" || rc=$?
        [[ $rc -ne 3 ]] || die "Cannot check --priority-explanation: no python interpreter found. Run 'ait setup' to repair it."
        [[ $rc -eq 0 ]] || die "Invalid --priority-explanation: $out"
        BATCH_PRIORITY_EXPLANATION="$out"
    fi
    if [[ "$BATCH_PRIORITY_VERIFIED_AT_SET" == true && -n "$BATCH_PRIORITY_VERIFIED_AT" \
            && "$BATCH_PRIORITY_VERIFIED_AT" != "now" ]]; then
        # Checked by the reader's own rule: a date it does not accept, such as
        # 30 February, would read as "nobody confirmed this".
        rc=0
        priority_state_py --check-date "$BATCH_PRIORITY_VERIFIED_AT" >/dev/null 2>&1 || rc=$?
        [[ $rc -ne 3 ]] || die "Cannot check --priority-verified-at: no python interpreter found. Run 'ait setup' to repair it."
        [[ $rc -eq 0 ]] || die "Invalid --priority-verified-at value: '$BATCH_PRIORITY_VERIFIED_AT' (expected \"now\", \"\" to clear, or a valid \"YYYY-MM-DD HH:MM\")"
    fi
}

# resolve_priority_group <resulting level> -- set PG_* to the values to write, from
# CURRENT_PRIORITY* and the batch flags. The one place that applies the rule: a
# write that changes the group clears the verification date unless it sets one, and
# a changed level also drops the reasons and explanation of the old level. Nothing
# here guesses whether the user decided; only --priority-verified-at says so.
# Call it before the first write: it dies when no change stamp can be made.
resolve_priority_group() {
    local level="$1" changed=false
    PG_CHANGED_AT="$CURRENT_PRIORITY_CHANGED_AT"
    PG_REASONS="$CURRENT_PRIORITY_REASONS"
    PG_EXPLANATION="$CURRENT_PRIORITY_EXPLANATION"
    PG_VERIFIED_AT="$CURRENT_PRIORITY_VERIFIED_AT"
    if [[ "$level" != "$CURRENT_PRIORITY" ]]; then
        changed=true
        PG_REASONS=""
        PG_EXPLANATION=""
    fi
    if [[ "$BATCH_MODE" == true && "$BATCH_PRIORITY_REASONS_SET" == true ]]; then
        PG_REASONS="$BATCH_PRIORITY_REASONS"
    fi
    if [[ "$BATCH_MODE" == true && "$BATCH_PRIORITY_EXPLANATION_SET" == true ]]; then
        PG_EXPLANATION="$BATCH_PRIORITY_EXPLANATION"
        # The same text again is not a change, however the file quotes it.
        if [[ -n "$PG_EXPLANATION" && -n "$CURRENT_PRIORITY_EXPLANATION" \
                && "$(priority_state_py --requote-explanation "$CURRENT_PRIORITY_EXPLANATION" 2>/dev/null)" == "$PG_EXPLANATION" ]]; then
            PG_EXPLANATION="$CURRENT_PRIORITY_EXPLANATION"
        fi
    fi
    if [[ "$PG_REASONS" != "$CURRENT_PRIORITY_REASONS" \
            || "$PG_EXPLANATION" != "$CURRENT_PRIORITY_EXPLANATION" ]]; then
        changed=true
    fi
    if [[ "$BATCH_MODE" == true && "$BATCH_PRIORITY_VERIFIED_AT_SET" == true ]]; then
        PG_VERIFIED_AT="$BATCH_PRIORITY_VERIFIED_AT"
        [[ "$PG_VERIFIED_AT" == "now" ]] && PG_VERIFIED_AT=$(get_timestamp)
        # Setting a date is a new confirmation even when no value differs.
        if [[ -n "$PG_VERIFIED_AT" || -n "$CURRENT_PRIORITY_VERIFIED_AT" ]]; then
            changed=true
        fi
    elif [[ "$changed" == true ]]; then
        PG_VERIFIED_AT=""
    fi
    if [[ "$changed" == true ]]; then
        PG_CHANGED_AT=$(new_priority_stamp) \
            || die "Cannot record when the priority changed: this Bash has no millisecond clock and no python interpreter was found. Run 'ait setup' to repair it. Nothing was written."
    fi
}

# --- File Writing ---

# extract_frontmatter_block <file> <field> -- print the raw lines of a top-level
# frontmatter block field (the `<field>:` header plus its indented body), or
# nothing if absent. Used to PRESERVE fields write_task_file does not model
# (notably `attachments:`, a block list-of-mappings from t1030, and `artifacts:`
# from t1076_2) across a rewrite — without this, any aitask_update on a task
# bearing those fields would silently drop them.
extract_frontmatter_block() {
    local file="$1" field="$2"
    [[ -f "$file" ]] || return 0
    awk -v field="$field" '
        NR==1 && $0=="---" { infm=1; next }
        infm==1 && $0=="---" { exit }
        infm==1 {
            if ($0 ~ /^[^[:space:]]/) {           # a top-level key line
                capturing = ($0 ~ ("^" field ":")) ? 1 : 0
            }
            if (capturing) print
        }
    ' "$file"
}

write_task_file() {
    # The choke point. Guarding only the two run_*_mode entry points would leave
    # a future caller of this function unguarded; guarding here cannot be
    # bypassed (t1725_2). Both entry points ALSO guard, so a wedged worktree is
    # refused before any of the work below.
    assert_task_data_writable
    local file_path="$1"
    # Backstop (t2510_1): every entry point preflights each file it will rewrite
    # BEFORE its first side effect; a refusal here means a caller skipped that.
    integration_preflight_or_die "$file_path"
    local priority="$2"
    local effort="$3"
    local deps="$4"
    local issue_type="$5"
    local status="$6"
    local labels="$7"
    local created_at="$8"
    local description="$9"
    local children_to_implement="${10:-}"
    local assigned_to="${11:-}"
    local boardcol="${12:-}"
    local boardidx="${13:-}"
    local issue="${14:-}"
    local folded_tasks="${15:-}"
    local folded_into="${16:-}"
    local pull_request="${17:-}"
    local contributor="${18:-}"
    local contributor_email="${19:-}"
    local implemented_with="${20:-}"
    local file_references="${21:-}"
    local verifies="${22:-}"
    local xdeps="${23:-}"
    local xdeprepo="${24:-}"
    local risk_code_health="${25:-}"
    local risk_goal_achievement="${26:-}"
    local risk_mitigation_tasks="${27:-}"
    local gates="${28:-}"
    local also_blocks_dependents="${29:-}"
    local anchor="${30:-}"
    # APPENDED at the end rather than placed beside boardcol/boardidx: inserting
    # mid-list would silently renumber all 18 positional reads above.
    # `boardgroup_present` is what distinguishes the `""` tombstone (write the
    # key) from an absent key (write nothing) -- omit != clear.
    local boardgroup="${31:-}"
    local boardgroup_present="${32:-false}"
    # Appended for the same reason as boardgroup above (t1468_1). No
    # `_present` companion: followup_kind has no tombstone -- clearing it
    # removes the key, so empty means absent and the emit below skips it.
    local followup_kind="${33:-}"
    # Appended for the same reason (t1555_1). Same no-tombstone shape as
    # followup_kind: `--verification-baseline ""` removes the key.
    local verification_baseline="${34:-}"
    # Appended for the same reason (t1595). Same no-tombstone shape again:
    # `--plan-approved-at ""` removes the key, and an absent key is exactly
    # "no deferred approved plan".
    local plan_approved_at="${35:-}"
    # Appended for the same reason (t1663_2). Same no-tombstone shape:
    # `--premise-baseline ""` removes the key, and an absent key is exactly "no
    # stored premise baseline" (aitask_premise_stale.sh reads SKIP).
    local premise_baseline="${36:-}"
    # Appended for the same reason (t2510_1): the parent-only integration
    # fields. Same no-tombstone shape: `--integration-* ""` removes the key.
    local integration_branch="${37:-}"
    local integration_base="${38:-}"
    local integration_target="${39:-}"
    local integration_landing="${40:-}"
    # Appended for the same reason: the priority group, resolved by
    # resolve_priority_group or carried verbatim. Empty means absent.
    local priority_changed_at="${41:-}"
    local priority_reasons="${42:-}"
    local priority_explanation="${43:-}"
    local priority_verified_at="${44:-}"

    # Preserve the `attachments:` (t1030) and `artifacts:` (t1076_2) blocks
    # verbatim: write_task_file rebuilds frontmatter from a fixed field set and
    # would otherwise drop them. Capture them from the file BEFORE the rewrite
    # below replaces it. (The rewrite is atomic since t1379, so this no longer
    # races a truncation window — but the read must still come first, because
    # the rewrite renames a freshly rendered file over the original.)
    local preserved_attachments preserved_artifacts
    preserved_attachments="$(extract_frontmatter_block "$file_path" attachments)"
    preserved_artifacts="$(extract_frontmatter_block "$file_path" artifacts)"

    local updated_at
    updated_at=$(get_timestamp)

    local deps_yaml
    deps_yaml=$(format_yaml_list "$deps")

    local labels_yaml
    labels_yaml=$(format_yaml_list "$labels")

    # Write the file with YAML front matter.
    #
    # The body is a renderer for ait_atomic_render (lib/atomic_write.sh), which
    # stages it beside the target and renames it into place, so a concurrent
    # reader never sees a truncated task file. Renderer contract: it must NOT
    # rely on `set -e` — the calling context disables errexit inside it. Every
    # command below is an `echo` or a `[[ ]]` test, and the only way an `echo`
    # fails is a broken output fd, which fails the trailing one too. Any command
    # added here that can fail on its own needs an explicit `|| return 1`.
    _ait_write_task_file_body() {
        echo "---"
        echo "priority: $priority"
        # The stamp stays directly after priority: two diverging changes must
        # touch the same line, or git merges them without asking the merge rule.
        if [[ -n "$priority_changed_at" ]]; then
            echo "priority_changed_at: $priority_changed_at"
        fi
        if [[ -n "$priority_reasons" ]]; then
            echo "priority_reasons: $(format_yaml_list "$priority_reasons")"
        fi
        if [[ -n "$priority_explanation" ]]; then
            echo "priority_explanation: $priority_explanation"
        fi
        if [[ -n "$priority_verified_at" ]]; then
            echo "priority_verified_at: $priority_verified_at"
        fi
        # Only write risk fields if present (planning output; omitted by
        # default). Two independent dimensions, code-health then goal-achievement.
        if [[ -n "$risk_code_health" ]]; then
            echo "risk_code_health: $risk_code_health"
        fi
        if [[ -n "$risk_goal_achievement" ]]; then
            echo "risk_goal_achievement: $risk_goal_achievement"
        fi
        echo "effort: $effort"
        echo "depends: $deps_yaml"
        # Cross-repo fields. As of t832_10, `xdeprepo:` may appear alone
        # (intent-only mode); `xdeps:` still requires `xdeprepo:`
        # (enforced by validate_xdeps_pair).
        if [[ -n "$xdeps" ]]; then
            local xdeps_yaml
            xdeps_yaml=$(format_yaml_list "$xdeps")
            echo "xdeps: $xdeps_yaml"
        fi
        if [[ -n "$xdeprepo" ]]; then
            echo "xdeprepo: $xdeprepo"
        fi
        echo "issue_type: $issue_type"
        echo "status: $status"
        echo "labels: $labels_yaml"
        # gates: is presence-tracked (t635_33): a non-empty set always emits;
        # an explicit empty `gates: []` (deliberate opt-out, and a resolve
        # input authenticated by the tuple's gates-half digest) is preserved
        # via CURRENT_GATES_PRESENT. Only a truly absent key emits nothing.
        if [[ -n "$gates" ]]; then
            local gates_yaml
            gates_yaml=$(format_yaml_list "$gates")
            echo "gates: $gates_yaml"
        elif [[ "$CURRENT_GATES_PRESENT" == true ]]; then
            echo "gates: []"
        fi
        # Only write also_blocks_dependents if present (per-task extra unblock
        # gates; absent/empty means "registry defaults only", so never emit []).
        if [[ -n "$also_blocks_dependents" ]]; then
            local abd_yaml
            abd_yaml=$(format_yaml_list "$also_blocks_dependents")
            echo "also_blocks_dependents: $abd_yaml"
        fi
        # Active-gates tuple (t635_33): derived enforcement state, emitted as a
        # UNIT from the CURRENT_ACTIVE_* globals (parse_yaml_frontmatter fills
        # them; the batch --active-gates* path overrides them). PRESENCE-tracked,
        # NOT the `gates:` never-emit-[] pattern: `active_gates: []` is
        # load-bearing (a fully profile-filtered task) — dropping it on an
        # unrelated rewrite would fall enforcement back to raw `gates:` and
        # convert a filtered task back into a gated one.
        if [[ "$CURRENT_ACTIVE_TUPLE_PRESENT" == true ]]; then
            echo "active_gates: $(format_yaml_list "$CURRENT_ACTIVE_GATES")"
            echo "active_gates_filtered: $(format_yaml_list "$CURRENT_ACTIVE_GATES_FILTERED")"
            echo "active_gates_profile: $CURRENT_ACTIVE_GATES_PROFILE"
            echo "active_gates_digest: $CURRENT_ACTIVE_GATES_DIGEST"
        fi
        # Only write verifies if present
        if [[ -n "$verifies" ]]; then
            local verifies_yaml
            verifies_yaml=$(format_yaml_list "$verifies")
            echo "verifies: $verifies_yaml"
        fi
        # Only write verification_baseline if present (t1555_1). The commit a
        # manual-verification checklist is known to match, as "<sha> @ <ts>".
        # Omit-by-default, no tombstone: clearing removes the key.
        if [[ -n "$verification_baseline" ]]; then
            echo "verification_baseline: $verification_baseline"
        fi
        # Only write plan_approved_at if present (t1595). The moment an approved
        # plan was deliberately deferred; absent means there is no such plan.
        # Omit-by-default, no tombstone: clearing removes the key.
        if [[ -n "$plan_approved_at" ]]; then
            echo "plan_approved_at: $plan_approved_at"
        fi
        # Only write premise_baseline if present (t1663_2). The commit at which
        # the task's premise was last known valid, as "<sha> @ <ts>" -- the value
        # main() validated. Omit-by-default, no tombstone: clearing removes the key.
        if [[ -n "$premise_baseline" ]]; then
            echo "premise_baseline: $premise_baseline"
        fi
        # Only write the integration fields if present (t2510_1). Values were
        # validated by main() / validate_integration_request, or carried
        # verbatim after integration_preflight confirmed YAML reads them the same.
        if [[ -n "$integration_branch" ]]; then
            echo "integration_branch: $integration_branch"
        fi
        if [[ -n "$integration_base" ]]; then
            echo "integration_base: $integration_base"
        fi
        if [[ -n "$integration_target" ]]; then
            echo "integration_target: $integration_target"
        fi
        if [[ -n "$integration_landing" ]]; then
            echo "integration_landing: $integration_landing"
        fi
        # Only write risk_mitigation_tasks if present (list; omitted by default,
        # dropped on fold by aitask_fold_mark.sh)
        if [[ -n "$risk_mitigation_tasks" ]]; then
            local risk_mitigation_yaml
            risk_mitigation_yaml=$(format_yaml_list "$risk_mitigation_tasks")
            echo "risk_mitigation_tasks: $risk_mitigation_yaml"
        fi
        # Only write file_references if present. The argument is the complete
        # field text (t2209): the original lines passed through, or a freshly
        # formatted `file_references: [...]` line -- printed as-is.
        if [[ -n "$file_references" ]]; then
            printf '%s\n' "$file_references"
        fi
        # Only write children_to_implement if present
        if [[ -n "$children_to_implement" ]]; then
            local children_yaml
            children_yaml=$(format_yaml_list "$children_to_implement")
            echo "children_to_implement: $children_yaml"
        fi
        # Only write folded_tasks if present
        if [[ -n "$folded_tasks" ]]; then
            local folded_yaml
            folded_yaml=$(format_yaml_list "$folded_tasks")
            echo "folded_tasks: $folded_yaml"
        fi
        # Only write folded_into if present
        if [[ -n "$folded_into" ]]; then
            echo "folded_into: $folded_into"
        fi
        # Only write assigned_to if present
        if [[ -n "$assigned_to" ]]; then
            echo "assigned_to: $assigned_to"
        fi
        # Only write anchor (topic group key) if present
        if [[ -n "$anchor" ]]; then
            echo "anchor: $anchor"
        fi
        # Only write followup_kind (auto-spawned follow-up provenance) if present
        if [[ -n "$followup_kind" ]]; then
            echo "followup_kind: $followup_kind"
        fi
        # Only write issue if present
        if [[ -n "$issue" ]]; then
            echo "issue: $issue"
        fi
        if [[ -n "$pull_request" ]]; then
            echo "pull_request: $pull_request"
        fi
        if [[ -n "$contributor" ]]; then
            echo "contributor: $contributor"
        fi
        if [[ -n "$contributor_email" ]]; then
            echo "contributor_email: $contributor_email"
        fi
        if [[ -n "$implemented_with" ]]; then
            echo "implemented_with: $implemented_with"
        fi
        # Preserve any existing attachments block verbatim (t1030).
        if [[ -n "$preserved_attachments" ]]; then
            printf '%s\n' "$preserved_attachments"
        fi
        # Preserve any existing artifacts block verbatim (t1076_2).
        if [[ -n "$preserved_artifacts" ]]; then
            printf '%s\n' "$preserved_artifacts"
        fi
        echo "created_at: $created_at"
        echo "updated_at: $updated_at"
        # Board fields always written last
        if [[ -n "$boardcol" ]]; then
            echo "boardcol: $boardcol"
        fi
        if [[ -n "$boardidx" ]]; then
            echo "boardidx: $boardidx"
        fi
        # A bare `echo "boardgroup: $v"` with an empty $v emits
        # `boardgroup: `, which the YAML loader reads back as None -- NOT
        # the empty string the tombstone contract requires. Emit the quoted
        # literal so "cleared" round-trips as a str.
        if [[ -n "$boardgroup" ]]; then
            echo "boardgroup: $boardgroup"
        elif [[ "$boardgroup_present" == true ]]; then
            echo 'boardgroup: ""'
        fi
        echo "---"
        echo ""
        # printf, not echo: a description such as "-n" or "-e" is text.
        printf '%s\n' "$description"
    }
    ait_atomic_render "$file_path" _ait_write_task_file_body \
        || die "could not write task file: $file_path"
}

# --- Label Management ---
#
# sanitize_label / ensure_labels_file / get_existing_labels / add_label_to_file
# / normalize_labels_csv / add_labels_csv_to_file live in lib/task_utils.sh —
# do not re-define them here.

# --- Task Types Management ---

# A pure read (lib/task_utils.sh::read_valid_task_types): the writer never
# writes the type vocabulary, and validation -- --validate-only included --
# must not create or touch it.
get_valid_task_types() {
    read_valid_task_types "$TASK_TYPES_FILE"
}

validate_task_type() {
    local type="$1"
    if ! grep -qFx "$type" <(get_valid_task_types); then
        local valid
        valid=$(get_valid_task_types | tr '\n' ', ' | sed 's/,$//')
        die "Invalid type: $type (must be one of: $valid)"
    fi
}

# PURE frontmatter-list math: computes the resulting label list and nothing
# else. It runs inside command substitution at both call sites, so any
# vocabulary bookkeeping done here would be invisible to the caller (the
# AIT_LABELS_* globals die with the subshell) — registration and staging are
# the caller's job.
process_label_operations() {
    local current_labels="$1"
    local new_labels="$2"
    local -n add_labels_ref=$3
    local -n remove_labels_ref=$4
    local labels_flag_set="${5:-false}"

    # If --labels was specified, use it as base (replaces all)
    # This works even when new_labels is empty (to clear all labels)
    if [[ "$labels_flag_set" == true ]]; then
        current_labels="$new_labels"
    fi

    # Convert to array for manipulation
    local -a labels_array=()
    if [[ -n "$current_labels" ]]; then
        IFS=',' read -ra labels_array <<< "$current_labels"
    fi

    # Add labels
    for label in "${add_labels_ref[@]}"; do
        local found=false
        for existing in "${labels_array[@]}"; do
            if [[ "$existing" == "$label" ]]; then
                found=true
                break
            fi
        done
        if [[ "$found" == false ]]; then
            labels_array+=("$label")
        fi
    done

    # Remove labels
    local -a new_array=()
    for existing in "${labels_array[@]}"; do
        local should_remove=false
        for label in "${remove_labels_ref[@]}"; do
            if [[ "$existing" == "$label" ]]; then
                should_remove=true
                break
            fi
        done
        if [[ "$should_remove" == false ]]; then
            new_array+=("$existing")
        fi
    done

    # Convert back to comma-separated string
    local IFS=','
    echo "${new_array[*]}"
}

# --- Verifies Management ---

process_verifies_operations() {
    local current_verifies="$1"
    local new_verifies="$2"
    local -n add_verifies_ref=$3
    local -n remove_verifies_ref=$4
    local verifies_flag_set="${5:-false}"

    # If --verifies was specified, use it as base (replaces all)
    if [[ "$verifies_flag_set" == true ]]; then
        current_verifies="$new_verifies"
    fi

    local -a verifies_array=()
    if [[ -n "$current_verifies" ]]; then
        IFS=',' read -ra verifies_array <<< "$current_verifies"
    fi

    # Add ids (dedup)
    for vid in "${add_verifies_ref[@]}"; do
        local norm
        norm="${vid#t}"
        [[ -z "$norm" ]] && continue
        local found=false
        for existing in "${verifies_array[@]}"; do
            if [[ "$existing" == "$norm" ]]; then
                found=true
                break
            fi
        done
        [[ "$found" == false ]] && verifies_array+=("$norm")
    done

    # Remove ids
    local -a new_array=()
    for existing in "${verifies_array[@]}"; do
        local should_remove=false
        for vid in "${remove_verifies_ref[@]}"; do
            local norm
            norm="${vid#t}"
            if [[ "$existing" == "$norm" ]]; then
                should_remove=true
                break
            fi
        done
        [[ "$should_remove" == false ]] && new_array+=("$existing")
    done

    # Normalize (strip leading 't' on any remaining, ensure consistent CSV)
    local joined
    local IFS=','
    joined="${new_array[*]}"
    normalize_task_ids "$joined"
}

# --- Children Management ---

process_children_operations() {
    local current_children="$1"
    local new_children="$2"
    local add_child="$3"
    local remove_child="$4"
    local children_flag_set="${5:-false}"

    # If --children was specified, use it as base (replaces all)
    if [[ "$children_flag_set" == true ]]; then
        current_children="$new_children"
    fi

    # Convert to array
    local -a children_array=()
    if [[ -n "$current_children" ]]; then
        IFS=',' read -ra children_array <<< "$current_children"
    fi

    # Add child if specified
    if [[ -n "$add_child" ]]; then
        local found=false
        for existing in "${children_array[@]}"; do
            if [[ "$existing" == "$add_child" ]]; then
                found=true
                break
            fi
        done
        if [[ "$found" == false ]]; then
            children_array+=("$add_child")
        fi
    fi

    # Remove child if specified
    if [[ -n "$remove_child" ]]; then
        local -a new_array=()
        for existing in "${children_array[@]}"; do
            if [[ "$existing" != "$remove_child" ]]; then
                new_array+=("$existing")
            fi
        done
        children_array=("${new_array[@]}")
    fi

    local IFS=','
    echo "${children_array[*]}"
}

# --- File References Management ---

# process_file_references_operations <current-entries> <add-array> <remove-array>
# Entries are NEWLINE-separated in and out (an entry may hold a comma).
process_file_references_operations() {
    local current_refs="$1"
    local -n add_refs_ref=$2
    local -n remove_refs_ref=$3

    # Convert current to array
    local -a refs_array=()
    local _line
    if [[ -n "$current_refs" ]]; then
        while IFS= read -r _line; do
            [[ -n "$_line" ]] && refs_array+=("$_line")
        done <<< "$current_refs"
    fi

    # Append (exact-string dedup)
    local ref
    for ref in "${add_refs_ref[@]}"; do
        local found=false
        local existing
        for existing in "${refs_array[@]}"; do
            if [[ "$existing" == "$ref" ]]; then
                found=true
                break
            fi
        done
        if [[ "$found" == false ]]; then
            refs_array+=("$ref")
        fi
    done

    # Remove (exact-string match)
    if [[ ${#remove_refs_ref[@]} -gt 0 ]]; then
        local -a new_array=()
        local existing
        for existing in "${refs_array[@]}"; do
            local should_remove=false
            local r
            for r in "${remove_refs_ref[@]}"; do
                if [[ "$existing" == "$r" ]]; then
                    should_remove=true
                    break
                fi
            done
            if [[ "$should_remove" == false ]]; then
                new_array+=("$existing")
            fi
        done
        refs_array=("${new_array[@]}")
    fi

    [[ ${#refs_array[@]} -gt 0 ]] || return 0
    printf '%s\n' "${refs_array[@]}"
}

# Handle child task completion - update parent's children_to_implement
# parent_rewrite_target <task_id> <resulting_status>
# THE predicate for "this invocation rewrites the parent": a child task whose
# resulting status is Done. Shared by handle_child_task_completion (the rewrite)
# and the integration preflight (t2510_1), so the check made before any side
# effect and the rewrite itself cannot drift apart.
#   0 + path on stdout  -> the parent file that will be rewritten
#   0 + no output       -> no parent rewrite (not a child, or not Done)
#   1                   -> a rewrite is due but the parent file is missing
parent_rewrite_target() {
    local task_id="$1" status="$2" parent_file
    [[ "$task_id" =~ ^([0-9]+)_([0-9]+)$ ]] || return 0
    [[ "$status" == "Done" ]] || return 0
    parent_file=$(ls "$TASK_DIR"/t"${BASH_REMATCH[1]}"_*.md 2>/dev/null | head -1 || true)
    [[ -n "$parent_file" && -f "$parent_file" ]] || return 1
    printf '%s\n' "$parent_file"
}

# batch_resulting_status -- the status this batch call leaves the task in. The
# one expression run_batch_mode and its preflight both use: an already-Done
# child edited without a status flag still rewrites its parent.
batch_resulting_status() {
    printf '%s\n' "${BATCH_STATUS:-$CURRENT_STATUS}"
}

# integration_preflight_or_die <file> [--interprets] -- the WRITER PREFLIGHT, run
# on every file a call will rewrite, before any side effect (and again as the
# write_task_file backstop). Two checks: the key-set agreement for every field
# (frontmatter_keys_preflight, lib/frontmatter_keys.sh), then the
# integration_* agreement (lib/integration_fields.sh). The name predates the
# first check and is kept to limit churn.
# The writer's view is what parse_yaml_frontmatter reads from <file>, i.e. exactly
# what write_task_file re-emits; it is taken in a subshell so the caller's
# CURRENT_* state is untouched. A parse that fails leaves the view empty, which
# can only disagree with a YAML-visible declaration (fail closed).
# --capture: also record what YAML read (PARSED_INTEGRATION_* / PARSED_XDEPREPO)
# for stage B, which must compare parsed values: the raw line value keeps YAML
# quoting ("aitask/x"), and the line parser cannot see a quoted "xdeprepo" key.
# Without a parser-confirmed read (fast path, no-PyYAML fallback) the parsed
# values are the line parser's own.
PARSED_INTEGRATION_BRANCH="" PARSED_INTEGRATION_BASE="" PARSED_INTEGRATION_TARGET=""
PARSED_INTEGRATION_LANDING="" PARSED_XDEPREPO=""
integration_preflight_or_die() {
    local file="$1" interprets=false capture=false _msg b="" base="" t="" l="" arg
    shift
    for arg in "$@"; do
        case "$arg" in
            --interprets) interprets=true ;;
            --capture) capture=true ;;
        esac
    done
    [[ -f "$file" ]] || return 0
    local seen=""
    { IFS= read -r b; IFS= read -r base; IFS= read -r t; IFS= read -r l; IFS= read -r seen; } < <(
        parse_yaml_frontmatter "$file" >/dev/null 2>&1
        printf '%s\n' "$CURRENT_INTEGRATION_BRANCH" "$CURRENT_INTEGRATION_BASE" \
            "$CURRENT_INTEGRATION_TARGET" "$CURRENT_INTEGRATION_LANDING" \
            "$CURRENT_SEEN_KEYS"
    ) || true
    # Key-set agreement for EVERY field first (lib/frontmatter_keys.sh):
    # a key YAML reads that the line parser cannot see would be dropped (or reset
    # to its default) by the rewrite, and a key only the line parser sees would be
    # promoted into a real one.
    # Backslashes doubled: die() prints with `echo -e`, which would turn the
    # ascii()-escaped key names (caf\xe9) back into raw bytes.
    _msg="$(frontmatter_keys_preflight "$file" "$seen")" || die "${_msg//\\/\\\\}"
    _msg="$(integration_preflight "$file" "$interprets" "$b" "$base" "$t" "$l")" || die "$_msg"
    [[ "$capture" == true ]] || return 0
    PARSED_INTEGRATION_BRANCH="$b" PARSED_INTEGRATION_BASE="$base"
    PARSED_INTEGRATION_TARGET="$t" PARSED_INTEGRATION_LANDING="$l"
    PARSED_XDEPREPO="$CURRENT_XDEPREPO"
    if [[ "$_msg" == PARSED:* ]]; then
        local -a f=()
        local i v
        IFS=$'\x1f' read -r -a f <<< "${_msg#PARSED:}" || true
        for i in 0 1 2 3 4; do
            v="${f[$i]:-}"
            case "$v" in
                S*) v="${v#S}" ;;
                X) v="<non-string>" ;;   # never equal to a valid branch name
                *) v="" ;;
            esac
            case $i in
                0) PARSED_INTEGRATION_BRANCH="$v" ;;
                1) PARSED_INTEGRATION_BASE="$v" ;;
                2) PARSED_INTEGRATION_TARGET="$v" ;;
                3) PARSED_INTEGRATION_LANDING="$v" ;;
                4) PARSED_XDEPREPO="$v" ;;
            esac
        done
    fi
}

# child_completion_due <task_id> <resulting_status> -- true when a write with
# this status completes a child, so handle_child_task_completion will look for
# its parent. The only input to the parent-lock decision: it does not ask
# whether a parent file exists, so the parent is locked before it is looked up.
# An update's scoped commit, carrying a rename's old path when git tracks it.
#
# `mv` removes the old file from the worktree only: `commit -o -- <new>` alone
# adds the new file and keeps the old one in the committed tree, so a fresh
# checkout would hold two files for one task id. The old path is tracked when
# HEAD or the index has it -- the index alone misses a deletion somebody has
# already staged. `git add` cannot name a path that is in neither the worktree
# nor the index, so the existing paths are staged here (with the helper's own
# guard) and the commit runs --no-stage over all of them: `commit -o` records
# the removal whether or not it was staged, and leaves unrelated staged
# changes staged. An old path git never tracked (a draft) is left out.
# Returns task_git_commit_scoped's status (0 / 1 / 2 = nothing to commit).
update_commit_scoped() {  # <msg> <old-path or empty> <path>...
    local msg="$1" old="$2"; shift 2
    if [[ -n "$old" && ! -e "$old" ]] \
            && { task_git cat-file -e "HEAD:$old" 2>/dev/null \
                 || task_git ls-files --error-unmatch -- "$old" >/dev/null 2>&1; }; then
        assert_data_worktree_clean add -- "$@"
        task_git add -- "$@" || return 1
        task_git_commit_scoped --no-stage "$msg" "$@" "$old"
        return
    fi
    task_git_commit_scoped "$msg" "$@"
}

child_completion_due() {
    [[ "$1" =~ ^[0-9]+_[0-9]+$ && "$2" == "Done" ]]
}

handle_child_task_completion() {
    local task_id="$1"
    local new_status="$2"

    local parent_file rc=0
    parent_file=$(parent_rewrite_target "$task_id" "$new_status") || rc=$?
    if [[ $rc -ne 0 ]]; then
        warn "Parent task t${task_id%%_*} not found - cannot update children_to_implement"
        return 0
    fi
    # Explicit 0: a bare `return` would pass on the failed test's status, and
    # under set -e that aborts every non-child --status Done after its write.
    [[ -n "$parent_file" ]] || return 0  # not a child, or not completing

    # Never rewrite a parent whose ledger locks this process does not hold.
    local parent_key
    parent_key="$(ait_ledger_task_key "${task_id%%_*}")"
    if ! ait_ledger_lock_set_holds note "$parent_key" \
            || ! ait_ledger_lock_set_holds gate "$parent_key"; then
        warn "Parent task t${task_id%%_*} was not locked by this update - children_to_implement not updated; re-run: ait update --batch ${task_id} --status Done"
        return 0
    fi

    local child_id="t${task_id}"

    # Parse parent file
    local saved_priority="$CURRENT_PRIORITY"
    local saved_priority_changed_at="$CURRENT_PRIORITY_CHANGED_AT"
    local saved_priority_reasons="$CURRENT_PRIORITY_REASONS"
    local saved_priority_explanation="$CURRENT_PRIORITY_EXPLANATION"
    local saved_priority_verified_at="$CURRENT_PRIORITY_VERIFIED_AT"
    local saved_risk_code_health="$CURRENT_RISK_CODE_HEALTH"
    local saved_risk_goal_achievement="$CURRENT_RISK_GOAL_ACHIEVEMENT"
    local saved_risk_mitigation="$CURRENT_RISK_MITIGATION_TASKS"
    local saved_gates="$CURRENT_GATES"
    local saved_gates_present="$CURRENT_GATES_PRESENT"
    local saved_abd="$CURRENT_ALSO_BLOCKS_DEPENDENTS"
    local saved_active_gates="$CURRENT_ACTIVE_GATES"
    local saved_active_filtered="$CURRENT_ACTIVE_GATES_FILTERED"
    local saved_active_profile="$CURRENT_ACTIVE_GATES_PROFILE"
    local saved_active_digest="$CURRENT_ACTIVE_GATES_DIGEST"
    local saved_active_present="$CURRENT_ACTIVE_TUPLE_PRESENT"
    local saved_effort="$CURRENT_EFFORT"
    local saved_deps="$CURRENT_DEPS"
    local saved_xdeps="$CURRENT_XDEPS"
    local saved_xdeprepo="$CURRENT_XDEPREPO"
    local saved_type="$CURRENT_TYPE"
    local saved_status="$CURRENT_STATUS"
    local saved_labels="$CURRENT_LABELS"
    local saved_created="$CURRENT_CREATED_AT"
    local saved_desc="$CURRENT_DESCRIPTION"
    local saved_children="$CURRENT_CHILDREN_TO_IMPLEMENT"
    local saved_assigned_to="$CURRENT_ASSIGNED_TO"
    local saved_boardcol="$CURRENT_BOARDCOL"
    local saved_boardidx="$CURRENT_BOARDIDX"
    local saved_boardgroup="$CURRENT_BOARDGROUP"
    local saved_boardgroup_present="$CURRENT_BOARDGROUP_PRESENT"
    local saved_issue="$CURRENT_ISSUE"
    local saved_folded_tasks="$CURRENT_FOLDED_TASKS"
    local saved_folded_into="$CURRENT_FOLDED_INTO"
    local saved_implemented_with="$CURRENT_IMPLEMENTED_WITH"
    local saved_verification_baseline="$CURRENT_VERIFICATION_BASELINE"
    local saved_plan_approved_at="$CURRENT_PLAN_APPROVED_AT"
    local saved_premise_baseline="$CURRENT_PREMISE_BASELINE"
    local saved_integration_branch="$CURRENT_INTEGRATION_BRANCH"
    local saved_integration_base="$CURRENT_INTEGRATION_BASE"
    local saved_integration_target="$CURRENT_INTEGRATION_TARGET"
    local saved_integration_landing="$CURRENT_INTEGRATION_LANDING"

    parse_yaml_frontmatter "$parent_file"

    # Remove this child from parent's children_to_implement
    local new_children
    new_children=$(process_children_operations "$CURRENT_CHILDREN_TO_IMPLEMENT" "" "" "$child_id" false)

    # Write updated parent file
    write_task_file "$parent_file" "$CURRENT_PRIORITY" "$CURRENT_EFFORT" "$CURRENT_DEPS" \
        "$CURRENT_TYPE" "$CURRENT_STATUS" "$CURRENT_LABELS" "$CURRENT_CREATED_AT" \
        "$CURRENT_DESCRIPTION" "$new_children" "$CURRENT_ASSIGNED_TO" \
        "$CURRENT_BOARDCOL" "$CURRENT_BOARDIDX" "$CURRENT_ISSUE" "$CURRENT_FOLDED_TASKS" \
        "$CURRENT_FOLDED_INTO" "$CURRENT_PULL_REQUEST" "$CURRENT_CONTRIBUTOR" \
        "$CURRENT_CONTRIBUTOR_EMAIL" "$CURRENT_IMPLEMENTED_WITH" "$CURRENT_FILE_REFERENCES" \
        "$CURRENT_VERIFIES" "$CURRENT_XDEPS" "$CURRENT_XDEPREPO" \
        "$CURRENT_RISK_CODE_HEALTH" "$CURRENT_RISK_GOAL_ACHIEVEMENT" "$CURRENT_RISK_MITIGATION_TASKS" \
        "$CURRENT_GATES" "$CURRENT_ALSO_BLOCKS_DEPENDENTS" "$CURRENT_ANCHOR" \
        "$CURRENT_BOARDGROUP" "$CURRENT_BOARDGROUP_PRESENT" \
        "$CURRENT_FOLLOWUP_KIND" \
        "$CURRENT_VERIFICATION_BASELINE" \
        "$CURRENT_PLAN_APPROVED_AT" \
        "$CURRENT_PREMISE_BASELINE" \
        "$CURRENT_INTEGRATION_BRANCH" "$CURRENT_INTEGRATION_BASE" \
        "$CURRENT_INTEGRATION_TARGET" "$CURRENT_INTEGRATION_LANDING" \
        "$CURRENT_PRIORITY_CHANGED_AT" "$CURRENT_PRIORITY_REASONS" \
        "$CURRENT_PRIORITY_EXPLANATION" "$CURRENT_PRIORITY_VERIFIED_AT"

    if [[ -z "$new_children" ]]; then
        success "All children of t$parent_num are complete! Parent can now be completed."
    else
        info "Updated parent t$parent_num - remaining children: $new_children"
    fi

    # Restore original values
    CURRENT_PRIORITY="$saved_priority"
    CURRENT_PRIORITY_CHANGED_AT="$saved_priority_changed_at"
    CURRENT_PRIORITY_REASONS="$saved_priority_reasons"
    CURRENT_PRIORITY_EXPLANATION="$saved_priority_explanation"
    CURRENT_PRIORITY_VERIFIED_AT="$saved_priority_verified_at"
    CURRENT_RISK_CODE_HEALTH="$saved_risk_code_health"
    CURRENT_RISK_GOAL_ACHIEVEMENT="$saved_risk_goal_achievement"
    CURRENT_RISK_MITIGATION_TASKS="$saved_risk_mitigation"
    CURRENT_GATES="$saved_gates"
    CURRENT_GATES_PRESENT="$saved_gates_present"
    CURRENT_ALSO_BLOCKS_DEPENDENTS="$saved_abd"
    CURRENT_ACTIVE_GATES="$saved_active_gates"
    CURRENT_ACTIVE_GATES_FILTERED="$saved_active_filtered"
    CURRENT_ACTIVE_GATES_PROFILE="$saved_active_profile"
    CURRENT_ACTIVE_GATES_DIGEST="$saved_active_digest"
    CURRENT_ACTIVE_TUPLE_PRESENT="$saved_active_present"
    CURRENT_EFFORT="$saved_effort"
    CURRENT_DEPS="$saved_deps"
    CURRENT_XDEPS="$saved_xdeps"
    CURRENT_XDEPREPO="$saved_xdeprepo"
    CURRENT_ASSIGNED_TO="$saved_assigned_to"
    CURRENT_TYPE="$saved_type"
    CURRENT_STATUS="$saved_status"
    CURRENT_LABELS="$saved_labels"
    CURRENT_CREATED_AT="$saved_created"
    CURRENT_DESCRIPTION="$saved_desc"
    CURRENT_CHILDREN_TO_IMPLEMENT="$saved_children"
    CURRENT_BOARDCOL="$saved_boardcol"
    CURRENT_BOARDIDX="$saved_boardidx"
    CURRENT_BOARDGROUP="$saved_boardgroup"
    CURRENT_BOARDGROUP_PRESENT="$saved_boardgroup_present"
    CURRENT_ISSUE="$saved_issue"
    CURRENT_FOLDED_TASKS="$saved_folded_tasks"
    CURRENT_FOLDED_INTO="$saved_folded_into"
    CURRENT_IMPLEMENTED_WITH="$saved_implemented_with"
    CURRENT_VERIFICATION_BASELINE="$saved_verification_baseline"
    CURRENT_PLAN_APPROVED_AT="$saved_plan_approved_at"
    CURRENT_PREMISE_BASELINE="$saved_premise_baseline"
    CURRENT_INTEGRATION_BRANCH="$saved_integration_branch"
    CURRENT_INTEGRATION_BASE="$saved_integration_base"
    CURRENT_INTEGRATION_TARGET="$saved_integration_target"
    CURRENT_INTEGRATION_LANDING="$saved_integration_landing"
}

# Validate that parent cannot be completed with pending children
# validate_parent_completion <id> <status> <children> <file> [<branch> <target> <changed>]
# The last three describe the declaration this call would leave behind, when it can
# change one: <changed> is true when any integration field differs from the file.
validate_parent_completion() {
    local task_id="$1"
    local new_status="$2"
    local children="$3"

    # Only check for parent tasks being set to Done
    if [[ "$new_status" != "Done" ]]; then
        return 0
    fi

    # Check if this is a parent task (has children)
    if [[ -n "$children" ]]; then
        die "Cannot complete parent task: children_to_implement still contains: $children"
    fi

    # A parent whose children land on an integration branch is complete only once
    # that branch has landed on its target.
    [[ ! "$task_id" =~ ^t?[0-9]+_ ]] || return 0
    local answer num="${task_id#t}"
    if [[ "${7:-false}" == true ]]; then
        # The file does not say what the task will be. Without a declaration nothing
        # has to land. A declaration or record made here cannot have been checked
        # against the branches yet, so it never completes the parent by itself.
        [[ -n "$5" ]] || return 0
        answer="NOT_LANDED:$5|$6|changed_in_this_call"
    else
        answer=$(integration_landing_check "$num" "$4") \
            || die "Cannot complete parent task: cannot tell whether its integration branch has landed (see above)"
    fi
    case "$answer" in
        NONE|LANDED:*) return 0 ;;
    esac
    answer="${answer#NOT_LANDED:}"
    echo "INTEGRATION_NOT_LANDED:$(cut -d'|' -f1,2 <<<"$answer")"
    integration_not_landed_help "$num" "$answer" >&2
    exit 2
}

# --- Interactive Mode ---

interactive_select_task() {
    local tasks
    tasks=$("$SCRIPT_DIR/aitask_ls.sh" -v -s all 99 2>/dev/null || echo "")

    if [[ -z "$tasks" ]]; then
        die "No tasks found in $TASK_DIR"
    fi

    local selected
    selected=$(echo "$tasks" | fzf --prompt="Select task to update: " --height=20 --no-info --header="Select a task to update")

    if [[ -z "$selected" ]]; then
        die "No task selected"
    fi

    # Extract task number from selection (format: t10_name.md [...])
    echo "$selected" | grep -oE '^t[0-9]+' | sed 's/t//'
}

interactive_select_field() {
    local priority="$1"
    local effort="$2"
    local status="$3"
    local issue_type="$4"
    local deps="$5"
    local labels="$6"
    local risk_code_health="$7"
    local risk_goal_achievement="$8"

    local options="priority              [current: $priority]
risk_code_health      [current: ${risk_code_health:-unset}]
risk_goal_achievement [current: ${risk_goal_achievement:-unset}]
effort                [current: $effort]
status                [current: $status]
issue_type            [current: $issue_type]
dependencies          [current: ${deps:-None}]
labels                [current: ${labels:-None}]
description           [edit in editor]
rename                [change filename]
---
Done - save changes
Exit - discard changes"

    local selected
    selected=$(echo "$options" | fzf --prompt="Select field to update: " --height=18 --no-info --header="Select a field to update, Done to save, or Exit to discard")

    # Extract just the field name (before the bracket or spaces)
    echo "$selected" | sed 's/[[:space:]]*\[.*//' | sed 's/[[:space:]]*$//'
}

interactive_update_priority() {
    local current="$1"
    task_priority_lines | fzf --prompt="Priority (current: $current): " --height=10 --no-info --header="Select new priority"
}

interactive_update_risk_code_health() {
    local current="$1"
    task_levels_lines | fzf --prompt="Code-health risk (current: ${current:-unset}): " --height=10 --no-info --header="Select code-health risk level"
}

interactive_update_risk_goal_achievement() {
    local current="$1"
    task_levels_lines | fzf --prompt="Goal-achievement risk (current: ${current:-unset}): " --height=10 --no-info --header="Select goal-achievement risk level"
}

interactive_update_effort() {
    local current="$1"
    task_levels_lines_asc | fzf --prompt="Effort (current: $current): " --height=10 --no-info --header="Select new effort level"
}

interactive_update_status() {
    local current="$1"
    echo -e "Ready\nEditing\nImplementing\nPostponed\nDone\nFolded" | fzf --prompt="Status (current: $current): " --height=12 --no-info --header="Select new status"
}

interactive_update_type() {
    local current="$1"
    get_valid_task_types | fzf --prompt="Type (current: $current): " --height=10 --no-info --header="Select issue type"
}

interactive_update_deps() {
    local current="$1"
    local exclude_task="$2"  # Task number to exclude (the task being updated)

    local tasks
    tasks=$("$SCRIPT_DIR/aitask_ls.sh" -v -s all 99 2>/dev/null || echo "")

    if [[ -z "$tasks" ]]; then
        echo ""
        return
    fi

    # Filter out the current task from the list
    if [[ -n "$exclude_task" ]]; then
        tasks=$(echo "$tasks" | grep -v "^t${exclude_task}_")
    fi

    if [[ -z "$tasks" ]]; then
        echo ""
        return
    fi

    info "Current dependencies: ${current:-None}" >&2

    local options
    options=$(echo -e "Clear all dependencies\n$tasks")

    local selected
    selected=$(echo "$options" | fzf --multi --prompt="Dependencies (Tab to select): " --height=15 --no-info --header="Select task dependencies (Tab=select, Enter=confirm)")

    if [[ -z "$selected" ]] || echo "$selected" | grep -q "^Clear all"; then
        echo ""
        return
    fi

    # Extract task numbers
    echo "$selected" | grep -oE '^t[0-9]+' | sed 's/t//' | tr '\n' ',' | sed 's/,$//'
}

interactive_update_labels() {
    local current="$1"

    set +e  # Disable exit-on-error for fzf operations

    local -a labels_array=()
    if [[ -n "$current" ]]; then
        IFS=',' read -ra labels_array <<< "$current"
    fi

    info "Current labels: ${current:-None}" >&2

    while true; do
        local existing_labels
        # Pure read: choosing labels writes nothing; the vocabulary is written
        # only on save, after every refusal.
        existing_labels=$(read_existing_labels)

        local available_labels=""
        if [[ -n "$existing_labels" ]]; then
            while IFS= read -r lbl; do
                local is_selected=false
                for sel in "${labels_array[@]}"; do
                    if [[ "$sel" == "$lbl" ]]; then
                        is_selected=true
                        break
                    fi
                done
                if [[ "$is_selected" == "false" ]]; then
                    if [[ -n "$available_labels" ]]; then
                        available_labels="${available_labels}"$'\n'"${lbl}"
                    else
                        available_labels="$lbl"
                    fi
                fi
            done <<< "$existing_labels"
        fi

        local options=">> Done with labels"$'\n'">> Clear all labels"$'\n'">> Add new label"
        if [[ -n "$available_labels" ]]; then
            options="$options"$'\n'"$available_labels"
        fi

        # Show currently selected
        if [[ ${#labels_array[@]} -gt 0 ]]; then
            local IFS=','
            info "Selected: ${labels_array[*]}" >&2
        fi

        local selected
        selected=$(printf "%s" "$options" | fzf --prompt="Select label: " --height=15 --no-info --header="Manage labels")

        if [[ -z "$selected" || "$selected" == ">> Done with labels" ]]; then
            break
        elif [[ "$selected" == ">> Clear all labels" ]]; then
            labels_array=()
            info "Cleared all labels" >&2
        elif [[ "$selected" == ">> Add new label" ]]; then
            local new_label
            read -rp "Enter new label: " new_label
            if [[ -n "$new_label" ]]; then
                local sanitized
                sanitized=$(sanitize_label "$new_label")
                if [[ -n "$sanitized" ]]; then
                    # Selection only — this function runs inside command
                    # substitution, so the vocabulary write is deferred to the
                    # caller (which can then stage labels.txt). Consequence: a
                    # label minted here does not reappear in this session's
                    # picker; it is still selected and echoed.
                    labels_array+=("$sanitized")
                    success "Added: $sanitized" >&2
                else
                    warn "'$new_label' is not a valid label (no usable characters, or a word YAML reads as a non-string such as on / null / 010)"
                fi
            fi
        else
            labels_array+=("$selected")
            success "Added: $selected" >&2
        fi
    done

    set -e  # Re-enable exit-on-error

    local IFS=','
    echo "${labels_array[*]}"
}

# Global variable for description result (set by interactive_update_description_direct)
UPDATED_DESCRIPTION=""

# Direct call version - does NOT use stdout for result
interactive_update_description_direct() {
    local current="$1"

    echo ""
    info "Current description:"
    echo "---"
    echo "$current"
    echo "---"
    echo ""

    # fzf needs explicit terminal access when called from within case statement
    local choice
    exec 3<&0  # save stdin
    exec 0</dev/tty  # redirect stdin from tty
    choice=$(printf "Open in editor\nSkip (keep current)" | fzf --prompt="Edit description? " --height=8 --no-info 2>/dev/tty)
    exec 0<&3  # restore stdin
    exec 3<&-  # close fd 3

    if [[ "$choice" == "Open in editor" ]]; then
        # Create temp file with current description
        local tmpfile
        tmpfile=$(mktemp_suffixed "${TMPDIR:-/tmp}/aitask_XXXXXX.md")

        # Write content
        printf '%s' "$current" > "$tmpfile"

        # Determine editor and run with proper wait flag for GUI editors
        local editor="${EDITOR:-vim}"

        # Handle common GUI editors that need --wait flag
        case "$editor" in
            code|code-insiders)
                "$editor" --wait "$tmpfile"
                ;;
            subl|sublime_text)
                "$editor" --wait "$tmpfile"
                ;;
            atom)
                "$editor" --wait "$tmpfile"
                ;;
            gedit)
                "$editor" --wait "$tmpfile"
                ;;
            *)
                # For terminal editors and unknown editors, run normally
                "$editor" "$tmpfile"
                ;;
        esac

        # Read back the edited content into global variable
        UPDATED_DESCRIPTION=$(cat "$tmpfile")
        rm "$tmpfile"
    else
        UPDATED_DESCRIPTION="$current"
    fi
}

interactive_rename() {
    local current_file="$1"
    local current_name
    current_name=$(basename "$current_file" .md | sed 's/^t[0-9]*_//')

    echo "" >&2
    info "Current name: $current_name" >&2

    local new_name
    read -rp "Enter new name (or press Enter to keep current): " new_name

    if [[ -n "$new_name" ]]; then
        sanitize_name "$new_name"
    else
        echo ""
    fi
}

# --- Ledger locks around the read-modify-write ---
#
# Every rewrite of a task file replaces the WHOLE file, so it must exclude the
# two appenders of that file for the whole parse -> write: `ait note` (lock
# note_<key>) and the gate ledger (lock gate_<key>). This process acquires and
# owns both, in the documented order (note before gate; a parent's pair after
# the child's), and releases them before any commit.
#
# These three helpers are the only lock call sites in this script.

# update_ledger_lock <task-id> -- arm the EXIT trap FIRST, then take the task's
# note and gate locks. Exhaustion on the second dies with the first held; the
# trap releases exactly that one.
update_ledger_lock() {
    local key
    key="$(ait_ledger_task_key "$1")"
    # The explicit-status spelling: the recovery notice runs first, then the
    # release, and the dying status is passed through unchanged.
    # shellcheck disable=SC2154  # _update_exit_rc is assigned inside the trap text
    trap '_update_exit_rc=$?; update_exit_notice "$_update_exit_rc"; ait_ledger_lock_exit_trap "$_update_exit_rc"' EXIT
    ait_archive_rearm_exit_trap
    ait_ledger_lock_task "$key"
}

# update_ledger_extend <task-id> -- add another task's pair (the parent a
# completing child rewrites) to the held set, under the trap already armed.
# On an unsuccessful exit with the ledger locks held, name the interactive
# save's recovery copy (if this attempt made one): every refusal after it was
# written, not just the conflict, must tell the user where their edit is.
update_exit_notice() {
    if [[ "$1" != 0 && -n "${IS_RECOVERY_FILE:-}" && -f "$IS_RECOVERY_FILE" ]]; then
        warn "Your edited description is kept in: $IS_RECOVERY_FILE" || true
    fi
    return 0
}

update_ledger_extend() {
    (( ${#_AIT_LEDGER_LOCK_SET[@]} > 0 )) \
        || die "update_ledger_extend: no ledger lock set is held"
    local key
    key="$(ait_ledger_task_key "$1")"
    ait_ledger_lock_task "$key"
}

update_ledger_unlock() {
    ait_ledger_lock_release_checked
    trap - EXIT
    ait_archive_rearm_exit_trap
}

# Test-only seam, never set in normal operation: with the locks held and the
# task parsed, announce it and wait, so a test can start a competing writer
# inside the window deterministically.
update_test_pause() {
    local d="${AIT_UPDATE_TEST_PAUSE_DIR:-}"
    [[ -n "$d" ]] || return 0
    printf '%s\n' "$$" > "$d/paused"
    local i=0
    while [[ ! -e "$d/resume" ]]; do
        if (( i >= 300 )); then
            die "AIT_UPDATE_TEST_PAUSE_DIR: no resume within 30s"
        fi
        i=$((i + 1))
        sleep 0.1
    done
}

# --- Live-ledger preservation ---
#
# A description handed to this writer (--description, --desc-file, an editor
# session) can carry a stale copy of the live ledgers -- '## Inbox', '## Gate
# Runs' and loose ledger blocks -- or none at all. The live part read under the
# locks is kept instead (lib/plan_paths.py). '## Folded History' is inert text
# and follows the caller's description.

LEDGER_SPLICE_NO_PYTHON_MSG="cannot keep the task's live ledgers (## Inbox / ## Gate Runs): no python interpreter found. Run 'ait setup' to repair it, or pass --replace-ledgers to write the description verbatim."

# Whether a text may contain ledger structure. The same conservative substring
# test as aitask_fold_content.sh's split_fw: a section name anywhere, or "**"
# anywhere (every ledger marker line carries it). Deliberately not line
# anchored: the python partition splits lines as str.splitlines() does (U+2028,
# U+0085, form feed ...) and accepts more spacing than a POSIX class matches,
# so any anchored shell pattern can miss a record it would see. False means the
# python-free fast paths below are exact.
_ledger_text_may_carry() {
    [[ "$1" == *Inbox* || "$1" == *'Gate Runs'* \
        || "$1" == *'Folded History'* || "$1" == *'**'* \
        || "$1" == *'ledger records below'* ]]
}

# _ledger_py <op> <a> <b> -- run plan_paths' <op> on two texts. Prints the
# result followed by a sentinel 'x', so a caller keeps trailing newlines. Both
# texts reach python through temp files; a write that fails aborts here, before
# python could read a short or empty file as the task's description.
_ledger_py() {
    local py
    py="$(resolve_python 2>/dev/null || true)"
    [[ -n "$py" ]] || die "$LEDGER_SPLICE_NO_PYTHON_MSG"
    local ta tb out rc=0
    ta="$(mktemp "${TMPDIR:-/tmp}/aitask_update_ledger.XXXXXX")" || die "could not create a temp file"
    tb="$(mktemp "${TMPDIR:-/tmp}/aitask_update_ledger.XXXXXX")" || { rm -f "$ta"; die "could not create a temp file"; }
    if ! printf '%s' "$2" > "$ta" || ! printf '%s' "$3" > "$tb"; then
        rm -f "$ta" "$tb"
        die "could not write a temp file for the task's live ledgers — nothing was written"
    fi
    out="$("$py" - "$SCRIPT_DIR/lib" "$1" "$ta" "$tb" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import plan_paths
op = sys.argv[2]
with open(sys.argv[3], encoding="utf-8", newline="") as f:
    a = f.read()
with open(sys.argv[4], encoding="utf-8", newline="") as f:
    b = f.read()
if op in ("batch", "compose"):
    ok, r = (plan_paths.batch_splice if op == "batch" else plan_paths.compose_edit)(a, b)
    if ok:
        sys.stdout.write("OK\n" + (a if r is a else r.rstrip("\n")))
    else:
        sys.stdout.write("REFUSE\n" + r)
elif op == "editable":
    sys.stdout.write(plan_paths.editable_part(a))
else:
    sys.stdout.write("1" if plan_paths.nonlive_equal(a, b) else "0")
sys.stdout.write("x")
PY
)" || rc=$?
    rm -f "$ta" "$tb"
    [[ $rc -eq 0 ]] || die "could not compute the task's live ledgers (plan_paths $1 failed)"
    printf '%s' "$out"
}

# _ledger_one_pass <batch|compose> <new> <current> -- one python pass that
# validates and assembles. Sets LEDGER_OK (true/false) and LEDGER_RESULT: the
# body to write, or the first line of <new> that would be dropped. With no
# ledger structure on either side the result is <new> verbatim, without python.
_ledger_one_pass() {
    LEDGER_OK=true
    LEDGER_RESULT="$2"
    if ! _ledger_text_may_carry "$2" && ! _ledger_text_may_carry "$3"; then
        return 0
    fi
    local out
    out="$(_ledger_py "$1" "$2" "$3")" || exit 1
    out="${out%x}"
    case "$out" in
        OK$'\n'*) LEDGER_RESULT="${out#OK$'\n'}" ;;
        REFUSE$'\n'*) LEDGER_OK=false; LEDGER_RESULT="${out#REFUSE$'\n'}" ;;
        *) die "could not compute the task's live ledgers (unexpected plan_paths $1 output)" ;;
    esac
}

# ledger_batch_splice <new> <current> -- a batch replacement: <new> with
# <current>'s live ledgers, refused (LEDGER_OK=false) when <new> holds
# live-section text the file does not.
ledger_batch_splice() { _ledger_one_pass batch "$1" "$2"; }

# ledger_compose_edit <edited> <current> -- an interactive edit of the declared
# text: <edited>, then <current>'s Folded History and live ledgers; refused when
# the edit holds framework text the file does not.
ledger_compose_edit() { _ledger_one_pass compose "$1" "$2"; }

# ledger_editable_part <body> -- set EDITABLE_DESCRIPTION to <body>'s declared
# text (plan_paths.editable_part: no ledgers, no Folded History), trailing
# newlines dropped as the editor round trip drops them.
ledger_editable_part() {
    EDITABLE_DESCRIPTION="$1"
    if _ledger_text_may_carry "$1"; then
        local out
        out="$(_ledger_py editable "$1" "")" || exit 1
        EDITABLE_DESCRIPTION="${out%x}"
    fi
    while [[ "$EDITABLE_DESCRIPTION" == *$'\n' ]]; do
        EDITABLE_DESCRIPTION="${EDITABLE_DESCRIPTION%$'\n'}"
    done
}

# The refusal both modes give when the supplied text holds section text the
# file does not. $1 = the first such line; $2 = the sections that mode keeps
# from disk (batch: the live ledgers; interactive: those and Folded History).
foreign_live_message() {
    printf '%s' "the description holds text inside its $2 sections that the task file does not (a section runs to the next '##' heading, so text after it belongs to it): '$1'. Keeping the task's own sections would drop that text. Move it above those sections"
}

# nonlive_equal <a> <b> -- whether two bodies agree outside their live ledgers.
nonlive_equal() {
    [[ "$1" == "$2" ]] && return 0
    if ! _ledger_text_may_carry "$1" && ! _ledger_text_may_carry "$2"; then
        return 1
    fi
    local out
    out="$(_ledger_py nonlive_equal "$1" "$2")" || exit 1
    [[ "${out%x}" == "1" ]]
}

# --- Interactive save: re-read under the lock, merge three ways ---
#
# The menu can stay open for minutes; meanwhile notes, gate runs, a
# materialization or another update can land. The save therefore re-reads the
# task under the locks and merges each field the session can edit:
#   unchanged here -> the value on disk now; unchanged on disk -> this
#   session's value; changed on both sides to different values -> conflict.
# Every other field is taken from the fresh read. A conflict refuses the save
# before anything is written; the edited description is kept in a recovery file
# first, so no refusal loses it.
#
# The description editor is given only the declared text (no live ledgers, no
# Folded History): an edit replaces that text, and the file's own history and
# live ledgers, as they are on disk now, follow it. Section text typed into the
# edit that the file does not hold is refused, not dropped.
# After the recovery file exists, every unsuccessful exit names it.
#
# Inputs (globals set by run_interactive_mode, or by a test): IS_TASK_NUM,
# IS_BASE_PATH, IS_NEW_NAME, IS_LABELS_EDITED, IS_BASE_<F> / IS_MINE_<F> for
# F in PRIORITY EFFORT STATUS TYPE DEPS LABELS RISK_CH RISK_GA DESC, and for the
# description IS_DESC_EDITED (true once the editor ran) with IS_BASE_EDITABLE
# (the editable part it was first given; IS_MINE_DESC is then an edit of it).
# Outputs: IS_FINAL_PATH, IS_RENAMED_FROM (the old path when renamed, else
# empty), IS_OUT_<F> (the values written), IS_RECOVERY_FILE.

_is_merge_field() {  # <label> <base> <mine> <theirs>
    if [[ "$3" == "$2" ]]; then
        _IS_MERGED="$4"
    elif [[ "$4" == "$2" || "$4" == "$3" ]]; then
        _IS_MERGED="$3"
    else
        _IS_MERGED="$3"
        _IS_CONFLICTS+=("$1: was '$2' when the session opened; this session set '$3'; on disk it is now '$4'")
    fi
}

interactive_save_locked() {
    local task_num="${IS_TASK_NUM#t}"
    IS_RECOVERY_FILE=""
    _IS_CONFLICTS=()

    # 0. Secure the edit first. The editor was given the editable part only
    # (no live ledgers), so the edit is compared with that part.
    local _desc_changed=false
    if [[ "$IS_DESC_EDITED" == true && "$IS_MINE_DESC" != "$IS_BASE_EDITABLE" ]]; then
        _desc_changed=true
        IS_RECOVERY_FILE="$(mktemp_suffixed "${TMPDIR:-/tmp}/aitask_update_t${task_num}_edit.XXXXXX.md")" \
            || die "could not create a recovery file for the edited description"
        printf '%s\n' "$IS_MINE_DESC" > "$IS_RECOVERY_FILE"
    fi
    # From here on, any unsuccessful exit names that file (update_exit_notice).

    # 1. Lock, re-resolve, re-parse: every CURRENT_* is fresh from here on.
    update_ledger_lock "$task_num"
    local file_path
    file_path=$(resolve_task_file "$task_num")
    parse_yaml_frontmatter "$file_path"
    update_test_pause

    # 2-4. Merge.
    _is_merge_field priority "$IS_BASE_PRIORITY" "$IS_MINE_PRIORITY" "$CURRENT_PRIORITY"
    IS_OUT_PRIORITY="$_IS_MERGED"
    _is_merge_field effort "$IS_BASE_EFFORT" "$IS_MINE_EFFORT" "$CURRENT_EFFORT"
    IS_OUT_EFFORT="$_IS_MERGED"
    _is_merge_field status "$IS_BASE_STATUS" "$IS_MINE_STATUS" "$CURRENT_STATUS"
    IS_OUT_STATUS="$_IS_MERGED"
    _is_merge_field issue_type "$IS_BASE_TYPE" "$IS_MINE_TYPE" "$CURRENT_TYPE"
    IS_OUT_TYPE="$_IS_MERGED"
    _is_merge_field depends "$IS_BASE_DEPS" "$IS_MINE_DEPS" "$CURRENT_DEPS"
    IS_OUT_DEPS="$_IS_MERGED"
    _is_merge_field labels "$IS_BASE_LABELS" "$IS_MINE_LABELS" "$CURRENT_LABELS"
    IS_OUT_LABELS="$_IS_MERGED"
    _is_merge_field risk_code_health "$IS_BASE_RISK_CH" "$IS_MINE_RISK_CH" "$CURRENT_RISK_CODE_HEALTH"
    IS_OUT_RISK_CH="$_IS_MERGED"
    _is_merge_field risk_goal_achievement "$IS_BASE_RISK_GA" "$IS_MINE_RISK_GA" "$CURRENT_RISK_GOAL_ACHIEVEMENT"
    IS_OUT_RISK_GA="$_IS_MERGED"

    if [[ "$_desc_changed" != true ]]; then
        IS_OUT_DESC="$CURRENT_DESCRIPTION"
    elif nonlive_equal "$IS_BASE_DESC" "$CURRENT_DESCRIPTION"; then
        # The edit is declared text only; the file's Folded History and live
        # ledgers follow it. Framework text typed into the edit that the file
        # does not hold is refused, never dropped.
        ledger_compose_edit "$IS_MINE_DESC" "$CURRENT_DESCRIPTION"
        if [[ "$LEDGER_OK" == true ]]; then
            IS_OUT_DESC="$LEDGER_RESULT"
        else
            _IS_CONFLICTS+=("description: $(foreign_live_message "$LEDGER_RESULT" "'## Inbox', '## Gate Runs' or '## Folded History'"); notes, gate runs and folded history are kept without being in the edited text")
        fi
    else
        _IS_CONFLICTS+=("description: changed on disk since the session opened (beyond new notes or gate runs)")
    fi

    if [[ -n "$IS_NEW_NAME" && "$file_path" != "$IS_BASE_PATH" ]]; then
        _IS_CONFLICTS+=("name: the task was renamed on disk to $(basename "$file_path") since the session opened")
    fi

    # 5. Conflicts are refused before the parent is touched.
    if (( ${#_IS_CONFLICTS[@]} > 0 )); then
        local c
        for c in "${_IS_CONFLICTS[@]}"; do
            warn "conflict: $c"
        done
        die "save refused for t${task_num}, for the reason(s) above — nothing was written."
    fi

    # 6. A completing child rewrites its parent: extend the held set first,
    # decided from the id and the merged status alone (see the batch site).
    if child_completion_due "$task_num" "$IS_OUT_STATUS"; then
        update_ledger_extend "${task_num%%_*}"
    fi

    # 7. The save-time checks, on the merged values and the fresh file.
    validate_parent_completion "$task_num" "$IS_OUT_STATUS" "$CURRENT_CHILDREN_TO_IMPLEMENT" "$file_path"
    # Cross-field invariant on the RESULTING pair (t1468_1), same rule the batch
    # path applies. Interactive mode can edit issue_type but not followup_kind,
    # so the type-only violation is the reachable one here. The type menu
    # already refuses such a pick; this is the backstop (e.g. a file that
    # already holds the forbidden pair).
    enforce_manual_verification_kind_invariant "$IS_OUT_TYPE" "$CURRENT_FOLLOWUP_KIND"
    # The writer preflight, on the files as they are NOW (t2510_1). The parent
    # is checked only when this save actually rewrites it.
    integration_preflight_or_die "$file_path"
    local _int_parent="" _int_prc=0
    _int_parent=$(parent_rewrite_target "$task_num" "$IS_OUT_STATUS") || _int_prc=$?
    [[ $_int_prc -eq 0 && -n "$_int_parent" ]] && integration_preflight_or_die "$_int_parent"

    resolve_priority_group "$IS_OUT_PRIORITY"

    # ---- Every refusal is above this line; every write is below it. ----
    # A refused save leaves labels.txt, the filename and the task untouched.
    if [[ "$IS_LABELS_EDITED" == true && "$IS_OUT_LABELS" == "$IS_MINE_LABELS" ]]; then
        add_labels_csv_to_file "$IS_OUT_LABELS"
        if (( ${#AIT_LABELS_ADDED[@]} > 0 )); then
            LABELS_VOCAB_DIRTY=true
        fi
    fi

    IS_FINAL_PATH="$file_path"
    IS_RENAMED_FROM=""
    if [[ -n "$IS_NEW_NAME" ]]; then
        # Kept in the file's own directory, as the batch rename does: a
        # child stays under t<parent>/, where its lookup searches.
        IS_FINAL_PATH="$(dirname "$file_path")/t${task_num}_${IS_NEW_NAME}.md"
        if [[ "$file_path" != "$IS_FINAL_PATH" ]]; then
            mv "$file_path" "$IS_FINAL_PATH"
            IS_RENAMED_FROM="$file_path"
            success "Renamed to: $(basename "$IS_FINAL_PATH")"
        fi
    fi

    # Write updated file (preserve children_to_implement, assigned_to, board fields, issue, folded_tasks)
    write_task_file "$IS_FINAL_PATH" "$IS_OUT_PRIORITY" "$IS_OUT_EFFORT" "$IS_OUT_DEPS" \
        "$IS_OUT_TYPE" "$IS_OUT_STATUS" "$IS_OUT_LABELS" "$CURRENT_CREATED_AT" "$IS_OUT_DESC" \
        "$CURRENT_CHILDREN_TO_IMPLEMENT" "$CURRENT_ASSIGNED_TO" \
        "$CURRENT_BOARDCOL" "$CURRENT_BOARDIDX" "$CURRENT_ISSUE" "$CURRENT_FOLDED_TASKS" \
        "$CURRENT_FOLDED_INTO" "$CURRENT_PULL_REQUEST" "$CURRENT_CONTRIBUTOR" \
        "$CURRENT_CONTRIBUTOR_EMAIL" "$CURRENT_IMPLEMENTED_WITH" "$CURRENT_FILE_REFERENCES" \
        "$CURRENT_VERIFIES" "$CURRENT_XDEPS" "$CURRENT_XDEPREPO" \
        "$IS_OUT_RISK_CH" "$IS_OUT_RISK_GA" "$CURRENT_RISK_MITIGATION_TASKS" \
        "$CURRENT_GATES" "$CURRENT_ALSO_BLOCKS_DEPENDENTS" "$CURRENT_ANCHOR" \
        "$CURRENT_BOARDGROUP" "$CURRENT_BOARDGROUP_PRESENT" \
        "$CURRENT_FOLLOWUP_KIND" \
        "$CURRENT_VERIFICATION_BASELINE" \
        "$CURRENT_PLAN_APPROVED_AT" \
        "$CURRENT_PREMISE_BASELINE" \
        "$CURRENT_INTEGRATION_BRANCH" "$CURRENT_INTEGRATION_BASE" \
        "$CURRENT_INTEGRATION_TARGET" "$CURRENT_INTEGRATION_LANDING" \
        "$PG_CHANGED_AT" "$PG_REASONS" "$PG_EXPLANATION" "$PG_VERIFIED_AT"
    # This attempt's own copy only; a failed attempt's copy stays for the user.
    if [[ -n "$IS_RECOVERY_FILE" ]]; then
        rm -f "$IS_RECOVERY_FILE"
        IS_RECOVERY_FILE=""
    fi

    # Handle child task completion (the parent's pair is held when it is due).
    if [[ "$IS_OUT_STATUS" == "Done" ]]; then
        handle_child_task_completion "$task_num" "$IS_OUT_STATUS"
    fi

    update_ledger_unlock
}

run_interactive_mode() {
    local task_num="$BATCH_TASK_NUM"

    # FIRST, before the fzf dependency check and the task picker. Interactive mode
    # always ends in a write, so refusing up front beats making the user choose a
    # task and fill in a field for an edit that cannot land (t1725_2). It also
    # keeps the guard reachable without a terminal, which is what lets the writer
    # table cover this entry point.
    assert_task_data_writable

    # Check terminal capabilities (warn on incapable terminals)
    ait_warn_if_incapable_terminal

    # Check dependencies
    command -v fzf &>/dev/null || die "fzf is required but not installed"

    # Select task if not provided
    if [[ -z "$task_num" ]]; then
        task_num=$(interactive_select_task)
    fi

    # Resolve task file
    local file_path
    file_path=$(resolve_task_file "$task_num")

    info "Updating: $file_path"
    echo ""

    # Parse current values
    parse_yaml_frontmatter "$file_path"

    # Early refusal for the task itself (t2510_1): a file the writer cannot
    # preserve is refused before the user builds up edits it would throw away.
    # The parent is NOT checked here: whether it is rewritten depends on the
    # status the session ends with. Both are (re)checked against the files as
    # they are at save time, right before the first write (below the loop).
    integration_preflight_or_die "$file_path"

    # The base of the three-way merge the save performs (interactive_save_locked).
    IS_TASK_NUM="$task_num"
    IS_BASE_PATH="$file_path"
    IS_BASE_PRIORITY="$CURRENT_PRIORITY"
    IS_BASE_EFFORT="$CURRENT_EFFORT"
    IS_BASE_STATUS="$CURRENT_STATUS"
    IS_BASE_TYPE="$CURRENT_TYPE"
    IS_BASE_DEPS="$CURRENT_DEPS"
    IS_BASE_LABELS="$CURRENT_LABELS"
    IS_BASE_RISK_CH="$CURRENT_RISK_CODE_HEALTH"
    IS_BASE_RISK_GA="$CURRENT_RISK_GOAL_ACHIEVEMENT"
    IS_BASE_DESC="$CURRENT_DESCRIPTION"
    IS_BASE_EDITABLE=""

    # New values (start with current)
    local new_priority="$CURRENT_PRIORITY"
    local new_risk_code_health="$CURRENT_RISK_CODE_HEALTH"
    local new_risk_goal_achievement="$CURRENT_RISK_GOAL_ACHIEVEMENT"
    local new_effort="$CURRENT_EFFORT"
    local new_status="$CURRENT_STATUS"
    local new_type="$CURRENT_TYPE"
    local new_deps="$CURRENT_DEPS"
    local new_labels="$CURRENT_LABELS"
    local new_description="$CURRENT_DESCRIPTION"
    local desc_edited=false
    local new_name=""
    local changes_made=false
    local labels_edited=false

    # Main editing loop. The loop only DECIDES; nothing is written until every
    # refusal below it has passed.
    while true; do
        echo ""
        local field
        field=$(interactive_select_field "$new_priority" "$new_effort" "$new_status" "$new_type" "$new_deps" "$new_labels" "$new_risk_code_health" "$new_risk_goal_achievement")

        case "$field" in
            "Exit - discard changes"|"Exit")
                info "Exiting without saving."
                return
                ;;
            "Done - save changes"|"Done"|"---"|"")
                break
                ;;
            priority)
                local result
                result=$(interactive_update_priority "$new_priority")
                if [[ -n "$result" ]]; then
                    new_priority="$result"
                    changes_made=true
                    success "Priority updated to: $new_priority"
                fi
                ;;
            risk_code_health)
                local result
                result=$(interactive_update_risk_code_health "$new_risk_code_health")
                if [[ -n "$result" ]]; then
                    new_risk_code_health="$result"
                    changes_made=true
                    success "Code-health risk updated to: $new_risk_code_health"
                fi
                ;;
            risk_goal_achievement)
                local result
                result=$(interactive_update_risk_goal_achievement "$new_risk_goal_achievement")
                if [[ -n "$result" ]]; then
                    new_risk_goal_achievement="$result"
                    changes_made=true
                    success "Goal-achievement risk updated to: $new_risk_goal_achievement"
                fi
                ;;
            effort)
                local result
                result=$(interactive_update_effort "$new_effort")
                if [[ -n "$result" ]]; then
                    new_effort="$result"
                    changes_made=true
                    success "Effort updated to: $new_effort"
                fi
                ;;
            status)
                local result
                result=$(interactive_update_status "$new_status")
                if [[ -n "$result" ]]; then
                    new_status="$result"
                    changes_made=true
                    success "Status updated to: $new_status"
                fi
                ;;
            issue_type)
                local result
                result=$(interactive_update_type "$new_type")
                # Refuse a type the followup invariant would reject at save time,
                # here, so the session cannot build up edits the final check
                # (below the loop) is certain to throw away.
                if [[ -n "$result" ]] \
                    && ! manual_verification_kind_pair_ok "$result" "$CURRENT_FOLLOWUP_KIND"; then
                    warn "Type not changed: this task's followup_kind 'manual_verification' requires issue_type 'manual_verification' (picked '$result')."
                    result=""
                fi
                if [[ -n "$result" ]]; then
                    new_type="$result"
                    changes_made=true
                    success "Type updated to: $new_type"
                fi
                ;;
            dependencies)
                new_deps=$(interactive_update_deps "$new_deps" "$task_num")
                changes_made=true
                success "Dependencies updated to: ${new_deps:-None}"
                ;;
            labels)
                new_labels=$(interactive_update_labels "$new_labels")
                # Normalize only. The vocabulary write is deferred to the save,
                # after every refusal: writing here would leave labels.txt
                # changed by a session whose save is then refused or discarded.
                # Same two-call stdout/stderr split as add_labels_csv_to_file.
                local _label_dropped
                _label_dropped=$(normalize_labels_csv "$new_labels" 2>&1 >/dev/null)
                new_labels=$(normalize_labels_csv "$new_labels" 2>/dev/null)
                # The picker replays existing vocabulary entries and the task's
                # current labels unsanitized, so normalization can drop a legacy
                # word YAML misreads. Say so instead of dropping it silently.
                if [[ -n "$_label_dropped" ]]; then
                    warn "dropped invalid label(s): ${_label_dropped#DROPPED:}"
                fi
                labels_edited=true
                changes_made=true
                success "Labels updated to: ${new_labels:-None}"
                ;;
            description)
                # The editor gets the declared text only: the live ledgers
                # (notes, gate runs) and Folded History are kept from disk at
                # save time, and text typed after either would otherwise join
                # that section.
                if [[ "$desc_edited" != true ]]; then
                    ledger_editable_part "$IS_BASE_DESC"
                    IS_BASE_EDITABLE="$EDITABLE_DESCRIPTION"
                    new_description="$EDITABLE_DESCRIPTION"
                    desc_edited=true
                fi
                if [[ "$IS_BASE_EDITABLE" != "$IS_BASE_DESC" ]]; then
                    info "The task's notes (## Inbox), gate runs (## Gate Runs) and folded history (## Folded History) are not shown here; they are kept as they are on disk."
                fi
                # Call directly (not in subshell) so editor can access terminal
                interactive_update_description_direct "$new_description"
                new_description="$UPDATED_DESCRIPTION"
                changes_made=true
                success "Description updated"
                ;;
            rename)
                local result
                result=$(interactive_rename "$file_path")
                if [[ -n "$result" ]]; then
                    new_name="$result"
                    changes_made=true
                    success "Will rename to: t${task_num}_${new_name}.md"
                fi
                ;;
        esac
    done

    # Check if any changes were made
    if [[ "$changes_made" == false ]]; then
        info "No changes made."
        return
    fi

    # Save: re-read under the ledger locks, merge three ways, refuse a
    # conflict before anything is written (interactive_save_locked).
    IS_MINE_PRIORITY="$new_priority"
    IS_MINE_EFFORT="$new_effort"
    IS_MINE_STATUS="$new_status"
    IS_MINE_TYPE="$new_type"
    IS_MINE_DEPS="$new_deps"
    IS_MINE_LABELS="$new_labels"
    IS_MINE_RISK_CH="$new_risk_code_health"
    IS_MINE_RISK_GA="$new_risk_goal_achievement"
    IS_MINE_DESC="$new_description"
    IS_DESC_EDITED="$desc_edited"
    IS_NEW_NAME="$new_name"
    IS_LABELS_EDITED="$labels_edited"
    interactive_save_locked
    local final_path="$IS_FINAL_PATH"
    new_priority="$IS_OUT_PRIORITY"
    new_effort="$IS_OUT_EFFORT"
    new_status="$IS_OUT_STATUS"
    new_type="$IS_OUT_TYPE"
    new_deps="$IS_OUT_DEPS"
    new_labels="$IS_OUT_LABELS"
    new_risk_code_health="$IS_OUT_RISK_CH"
    new_risk_goal_achievement="$IS_OUT_RISK_GA"

    echo ""
    success "Task updated successfully!"
    echo ""
    echo "Updated values:"
    echo "  Priority:     $new_priority"
    echo "  CH-risk:      ${new_risk_code_health:-unset}"
    echo "  GA-risk:      ${new_risk_goal_achievement:-unset}"
    echo "  Effort:       $new_effort"
    echo "  Status:       $new_status"
    echo "  Type:         $new_type"
    echo "  Dependencies: ${new_deps:-None}"
    echo "  Labels:       ${new_labels:-None}"
    if [[ -n "$CURRENT_CHILDREN_TO_IMPLEMENT" ]]; then
        echo "  Children:     $CURRENT_CHILDREN_TO_IMPLEMENT"
    fi
    if [[ -n "$CURRENT_ISSUE" ]]; then
        echo "  Issue:        $CURRENT_ISSUE"
    fi
    echo "  File:         $final_path"

    # Git commit
    read -rp "Commit to git? [Y/n] " commit_choice
    if [[ "$commit_choice" != "n" && "$commit_choice" != "N" ]]; then
        local humanized_name
        humanized_name=$(basename "$final_path" .md | sed -E 's/^t[0-9]*_([0-9]*_)?//' | tr '_' ' ')
        # The pathspec must inherit the staging gate, not just the `add`:
        # `commit -- <paths>` commits WORKTREE content, so naming labels.txt
        # unconditionally would carry a concurrent session's append even when this
        # update did not touch the vocabulary (t1599_4).
        local -a commit_paths=( "$final_path" )
        if [[ "$LABELS_VOCAB_DIRTY" == true ]]; then
            commit_paths+=( "$LABELS_FILE" )
        fi
        local crc=0
        update_commit_scoped "ait: Update task t${task_num}: ${humanized_name}" \
            "$IS_RENAMED_FROM" "${commit_paths[@]}" || crc=$?
        if [[ "$crc" -eq 0 ]]; then
            local commit_hash
            commit_hash=$(task_git rev-parse --short HEAD)
            success "Committed: $commit_hash"
        elif [[ "$crc" -eq 2 ]]; then
            warn "nothing to commit for t${task_num}"
        else
            die "commit failed for t${task_num}"
        fi
    fi
}

# --- Batch Mode ---

run_batch_mode() {
    # Validate task number
    [[ -z "$BATCH_TASK_NUM" ]] && die "Batch mode requires a task number"

    # Cross-repo lock-check guard (t832_7). Only fires when this invocation
    # was re-exec'd from a remote --project caller (sentinel env var set in
    # main()). Plain local invocations skip the lock-fetch cost — local
    # callers go through aitask_pick_own.sh which already owns the lock.
    if [[ "${AIT_CROSS_REPO_REEXEC:-}" == "1" ]]; then
        local lock_state lock_exit=0
        lock_state=$("$SCRIPT_DIR/aitask_lock.sh" --check "$BATCH_TASK_NUM" 2>/dev/null) || lock_exit=$?
        if [[ "$lock_exit" -eq 0 && -n "$lock_state" ]]; then
            local locked_by locked_at locked_host
            locked_by=$(echo "$lock_state" | grep '^locked_by:' | sed 's/locked_by: *//' | head -1)
            locked_at=$(echo "$lock_state" | grep '^locked_at:' | sed 's/locked_at: *//' | head -1)
            locked_host=$(echo "$lock_state" | grep '^hostname:' | sed 's/hostname: *//' | head -1)
            local my_host my_email=""
            my_host=$(hostname 2>/dev/null || echo "unknown")
            if [[ -f "aitasks/metadata/userconfig.yaml" ]]; then
                my_email=$(grep '^email:' aitasks/metadata/userconfig.yaml | sed 's/^email: *//' | head -1)
            fi
            # Refuse only when a DIFFERENT host or DIFFERENT owner holds the
            # lock. Same-host + same-owner is fine (local administrative
            # update while picking is allowed).
            if [[ "$locked_host" != "$my_host" || ( -n "$my_email" && "$locked_by" != "$my_email" ) ]]; then
                die "cross-repo task t${BATCH_TASK_NUM} is locked by ${locked_by}@${locked_host} (since ${locked_at}); cannot update from this host. Pick the task there to release, or wait."
            fi
        fi
    fi

    # Refuse early on a wedged data worktree: batch mode always intends a write,
    # so failing here costs nothing and avoids doing the work first (t1725_2).
    assert_task_data_writable

    # --materialize-active prints exactly one result line on stdout; fd 4 is
    # that line's channel, and everything else this process writes to stdout
    # (child-completion messages included) goes to stderr.
    if [[ "$BATCH_MATERIALIZE_ACTIVE_SET" == true ]]; then
        exec 4>&1 1>&2
    fi

    # Resolve task file. --materialize-file names the file the caller resolved
    # (gate.sh honours TASK_DIR and loose archived files; this script does
    # not), so the compute, the write and the caller's persist all act on one
    # file. Only a file this script would resolve itself is "native": a foreign
    # target gets its tuple and nothing else (no parent bookkeeping).
    local file_path _target_native=true
    if [[ -n "$BATCH_MATERIALIZE_FILE" ]]; then
        file_path="$(materialize_target_or_die "$BATCH_TASK_NUM" "$BATCH_MATERIALIZE_FILE")" || exit 1
        local _own_path=""
        _own_path="$( (resolve_task_file "$BATCH_TASK_NUM") 2>/dev/null)" || _own_path=""
        [[ -n "$_own_path" && "$_own_path" -ef "$file_path" ]] || _target_native=false
    else
        file_path=$(resolve_task_file "$BATCH_TASK_NUM")
    fi

    # Buffer the description input BEFORE taking any lock: `--desc-file -` can
    # wait on a slow producer, and nothing may hold the ledger locks meanwhile.
    # A missing file is still refused where it always was, below.
    local _desc_file_missing=false
    if [[ -n "$BATCH_DESC_FILE" ]]; then
        if [[ "$BATCH_DESC_FILE" == "-" ]]; then
            BATCH_DESC=$(cat)
        elif [[ -f "$BATCH_DESC_FILE" ]]; then
            BATCH_DESC=$(cat "$BATCH_DESC_FILE")
        else
            _desc_file_missing=true
        fi
    fi
    # Verbatim replacement with nothing: an empty input usually means its
    # producer failed, and the ordinary fallback (keep the current text) would
    # report success for a write that did not happen.
    if [[ "$BATCH_REPLACE_LEDGERS" == true && "$_desc_file_missing" != true && -z "$BATCH_DESC" ]]; then
        die "--replace-ledgers: the description is empty — refusing to write an empty body; nothing was written"
    fi

    # From the parse to the write, hold the task's note and gate locks: a note
    # or gate run appended in between would otherwise be lost to this rewrite.
    update_ledger_lock "$BATCH_TASK_NUM"

    # The file may have moved (archived, renamed) between the lookup and the
    # lock; never parse or write a path that is no longer the task's file.
    [[ -f "$file_path" ]] \
        || die "task file $file_path is gone (moved or archived before the lock was taken) — nothing was written"

    # Parse current values
    parse_yaml_frontmatter "$file_path"
    update_test_pause

    # --materialize-active: compute the tuple against the file just parsed, in
    # this locked section, and route the result through the ordinary tuple
    # flags below. A failed compute drops a stale tuple in the same write.
    local _mat_result="" _mat_rc=0
    if [[ "$BATCH_MATERIALIZE_ACTIVE_SET" == true ]]; then
        # shellcheck source=lib/active_gates.sh
        source "$SCRIPT_DIR/lib/active_gates.sh"
        local _mp="$BATCH_MATERIALIZE_PROFILE" _mreason="" _mout=""
        local _m_active="" _m_filtered="" _m_digest="" _m_name
        _m_name="$(ait_active_profile_stamp "$_mp")"
        if [[ ! -f "$_mp" || ! -r "$_mp" ]]; then
            _mreason=profile_unreadable
        elif ! _mout="$(ait_active_compute "$file_path" "$_mp")"; then
            _mreason=compute_failed
        else
            _m_active="$(printf '%s\n' "$_mout" | sed -n 's/^ACTIVE://p')"
            _m_filtered="$(printf '%s\n' "$_mout" | sed -n 's/^FILTERED://p')"
            _m_digest="$(printf '%s\n' "$_mout" | sed -n 's/^DIGEST://p')"
            [[ -n "$_m_digest" ]] || _mreason=no_digest
        fi
        if [[ -n "$_mreason" ]]; then
            if ait_active_tuple_present "$file_path"; then
                BATCH_CLEAR_ACTIVE_GATES=true
                _mat_result="MATERIALIZE_FAILED:${_mreason}|cleared"
                _mat_rc=3
            else
                update_ledger_unlock
                printf 'MATERIALIZE_FAILED:%s|absent\n' "$_mreason" >&4
                exit 3
            fi
        elif ait_active_tuple_matches "$file_path" "$_m_active" "$_m_filtered" \
                "$_m_name" "$_m_digest"; then
            # Identical persisted tuple: no rewrite, no updated_at bump.
            update_ledger_unlock
            printf 'MATERIALIZE:NOOP|%s\n' "$_m_active" >&4
            return 0
        else
            BATCH_ACTIVE_GATES="$_m_active"
            BATCH_ACTIVE_GATES_FILTERED="$_m_filtered"
            BATCH_ACTIVE_GATES_PROFILE="$_m_name"
            BATCH_ACTIVE_GATES_DIGEST="$_m_digest"
            BATCH_ACTIVE_GATES_SET=true
            BATCH_ACTIVE_GATES_FILTERED_SET=true
            BATCH_ACTIVE_GATES_PROFILE_SET=true
            BATCH_ACTIVE_GATES_DIGEST_SET=true
            _mat_result="MATERIALIZE:WRITTEN|${_m_active}"
        fi
    fi

    # Integration preflight (t2510_1), before ANY side effect (label
    # registration, rename, the task write, the parent rewrite): every file this
    # call will rewrite with the line-oriented writer must be one it can
    # preserve. --interprets exactly when validate_integration_request will run.
    # _int_interprets: stage B runs (any integration flag, "" clears included, or
    # a cross-repo flag). _int_needs_parser: the preflight must consult the YAML
    # parser even without PyYAML's fallback -- a non-empty integration value, or a
    # cross-repo flag. A "" clear does not: it keeps the no-parser fallback.
    local _int_interprets="" _int_needs_parser=""
    if [[ "$BATCH_INTEGRATION_BRANCH_SET" == true || "$BATCH_INTEGRATION_BASE_SET" == true \
          || "$BATCH_INTEGRATION_TARGET_SET" == true || "$BATCH_INTEGRATION_LANDING_SET" == true \
          || "$BATCH_XDEPREPO_SET" == true || "$BATCH_XDEPS_SET" == true ]]; then
        _int_interprets="--interprets"
    fi
    if [[ -n "$BATCH_INTEGRATION_BRANCH$BATCH_INTEGRATION_BASE$BATCH_INTEGRATION_TARGET$BATCH_INTEGRATION_LANDING" \
          || "$BATCH_XDEPREPO_SET" == true || "$BATCH_XDEPS_SET" == true ]]; then
        _int_needs_parser="--interprets"
    fi
    integration_preflight_or_die "$file_path" $_int_needs_parser --capture
    # A completing child rewrites its parent too: hold the parent's pair
    # (child before parent) before anything is written. Decided from the id
    # and the resulting status alone, never from whether a parent file exists
    # now: the completion step looks the parent up again, later, and must find
    # it locked whatever appeared meanwhile. The parent is looked up and
    # preflighted only under that lock (as the interactive save does), so the
    # file checked is the file rewritten; a foreign --materialize-file target
    # has no parent here at all.
    if [[ "$_target_native" == true ]] \
            && child_completion_due "$BATCH_TASK_NUM" "$(batch_resulting_status)"; then
        update_ledger_extend "${BATCH_TASK_NUM%%_*}"
        local _int_parent="" _int_prc=0
        _int_parent=$(parent_rewrite_target "$BATCH_TASK_NUM" "$(batch_resulting_status)") || _int_prc=$?
        [[ $_int_prc -eq 0 && -n "$_int_parent" ]] && integration_preflight_or_die "$_int_parent"
    fi

    # Check that at least one update is specified
    local has_update=false
    [[ -n "$BATCH_PRIORITY" ]] && has_update=true
    [[ "$BATCH_PRIORITY_REASONS_SET" == true ]] && has_update=true
    [[ "$BATCH_PRIORITY_EXPLANATION_SET" == true ]] && has_update=true
    [[ "$BATCH_PRIORITY_VERIFIED_AT_SET" == true ]] && has_update=true
    [[ "$BATCH_RISK_CODE_HEALTH_SET" == true ]] && has_update=true
    [[ "$BATCH_RISK_GOAL_ACHIEVEMENT_SET" == true ]] && has_update=true
    [[ "$BATCH_RISK_MITIGATION_TASKS_SET" == true ]] && has_update=true
    [[ "$BATCH_GATES_SET" == true ]] && has_update=true
    [[ "$BATCH_ALSO_BLOCKS_DEPENDENTS_SET" == true ]] && has_update=true
    [[ -n "$BATCH_EFFORT" ]] && has_update=true
    [[ -n "$BATCH_STATUS" ]] && has_update=true
    [[ -n "$BATCH_TYPE" ]] && has_update=true
    [[ "$BATCH_DEPS_SET" == true ]] && has_update=true
    [[ "$BATCH_XDEPS_SET" == true ]] && has_update=true
    [[ "$BATCH_XDEPREPO_SET" == true ]] && has_update=true
    [[ "$BATCH_VERIFIES_SET" == true ]] && has_update=true
    [[ ${#BATCH_ADD_VERIFIES[@]} -gt 0 ]] && has_update=true
    [[ ${#BATCH_REMOVE_VERIFIES[@]} -gt 0 ]] && has_update=true
    [[ "$BATCH_LABELS_SET" == true ]] && has_update=true
    [[ ${#BATCH_ADD_LABELS[@]} -gt 0 ]] && has_update=true
    [[ ${#BATCH_REMOVE_LABELS[@]} -gt 0 ]] && has_update=true
    [[ -n "$BATCH_DESC" || -n "$BATCH_DESC_FILE" ]] && has_update=true
    [[ -n "$BATCH_NAME" ]] && has_update=true
    [[ -n "$BATCH_ADD_CHILD" ]] && has_update=true
    [[ -n "$BATCH_REMOVE_CHILD" ]] && has_update=true
    [[ "$BATCH_CHILDREN_SET" == true ]] && has_update=true
    [[ "$BATCH_ASSIGNED_TO_SET" == true ]] && has_update=true
    [[ "$BATCH_ANCHOR_SET" == true ]] && has_update=true
    [[ "$BATCH_FOLLOWUP_KIND_SET" == true ]] && has_update=true
    [[ "$BATCH_VERIFICATION_BASELINE_SET" == true ]] && has_update=true
    [[ "$BATCH_PLAN_APPROVED_AT_SET" == true ]] && has_update=true
    [[ "$BATCH_PREMISE_BASELINE_SET" == true ]] && has_update=true
    [[ "$BATCH_INTEGRATION_BRANCH_SET" == true ]] && has_update=true
    [[ "$BATCH_INTEGRATION_BASE_SET" == true ]] && has_update=true
    [[ "$BATCH_INTEGRATION_TARGET_SET" == true ]] && has_update=true
    [[ "$BATCH_INTEGRATION_LANDING_SET" == true ]] && has_update=true
    [[ "$BATCH_BOARDCOL_SET" == true ]] && has_update=true
    [[ "$BATCH_BOARDIDX_SET" == true ]] && has_update=true
    [[ "$BATCH_BOARDGROUP_SET" == true ]] && has_update=true
    [[ "$BATCH_ISSUE_SET" == true ]] && has_update=true
    [[ "$BATCH_PULL_REQUEST_SET" == true ]] && has_update=true
    [[ "$BATCH_CONTRIBUTOR_SET" == true ]] && has_update=true
    [[ "$BATCH_CONTRIBUTOR_EMAIL_SET" == true ]] && has_update=true
    [[ "$BATCH_FOLDED_TASKS_SET" == true ]] && has_update=true
    [[ "$BATCH_FOLDED_INTO_SET" == true ]] && has_update=true
    [[ "$BATCH_IMPLEMENTED_WITH_SET" == true ]] && has_update=true
    [[ ${#BATCH_ADD_FILE_REFS[@]} -gt 0 ]] && has_update=true
    [[ ${#BATCH_REMOVE_FILE_REFS[@]} -gt 0 ]] && has_update=true
    # Any tuple flag counts (atomicity is validated separately at parse time).
    [[ "$BATCH_ACTIVE_GATES_SET" == true ]] && has_update=true
    [[ "$BATCH_CLEAR_ACTIVE_GATES" == true ]] && has_update=true

    if [[ "$has_update" == false ]]; then
        die "No update parameters specified. Use --help for usage."
    fi

    # Validate enum values
    if [[ -n "$BATCH_PRIORITY" ]]; then
        is_valid_task_priority "$BATCH_PRIORITY" \
            || die "Invalid priority: $BATCH_PRIORITY (must be high, medium-high, medium, medium-low, or low)"
    fi

    # Validate risk fields only when a non-empty value is supplied ("" clears).
    if [[ "$BATCH_RISK_CODE_HEALTH_SET" == true && -n "$BATCH_RISK_CODE_HEALTH" ]]; then
        is_valid_task_level "$BATCH_RISK_CODE_HEALTH" \
            || die "Invalid risk-code-health: $BATCH_RISK_CODE_HEALTH (must be high, medium, or low)"
    fi
    if [[ "$BATCH_RISK_GOAL_ACHIEVEMENT_SET" == true && -n "$BATCH_RISK_GOAL_ACHIEVEMENT" ]]; then
        is_valid_task_level "$BATCH_RISK_GOAL_ACHIEVEMENT" \
            || die "Invalid risk-goal-achievement: $BATCH_RISK_GOAL_ACHIEVEMENT (must be high, medium, or low)"
    fi

    if [[ -n "$BATCH_EFFORT" ]]; then
        is_valid_task_level "$BATCH_EFFORT" \
            || die "Invalid effort: $BATCH_EFFORT (must be low, medium, or high)"
    fi

    if [[ -n "$BATCH_STATUS" ]]; then
        case "$BATCH_STATUS" in
            Ready|Editing|Implementing|Postponed|Done|Folded) ;;
            *) die "Invalid status: $BATCH_STATUS (must be Ready, Editing, Implementing, Postponed, Done, or Folded)" ;;
        esac
    fi

    if [[ -n "$BATCH_TYPE" ]]; then
        validate_task_type "$BATCH_TYPE"
    fi

    # Description from file: read before the locks were taken (above).
    if [[ "$_desc_file_missing" == true ]]; then
        die "Description file not found: $BATCH_DESC_FILE"
    fi

    # Apply updates (use current value if not specified)
    local new_priority="${BATCH_PRIORITY:-$CURRENT_PRIORITY}"
    resolve_priority_group "$new_priority"
    local new_effort="${BATCH_EFFORT:-$CURRENT_EFFORT}"

    # Risk: two scalar planning outputs. Use a BATCH value only when its flag
    # was passed (even if empty, to allow clearing); otherwise preserve current.
    local new_risk_code_health="$CURRENT_RISK_CODE_HEALTH"
    if [[ "$BATCH_RISK_CODE_HEALTH_SET" == true ]]; then
        new_risk_code_health="$BATCH_RISK_CODE_HEALTH"
    fi
    local new_risk_goal_achievement="$CURRENT_RISK_GOAL_ACHIEVEMENT"
    if [[ "$BATCH_RISK_GOAL_ACHIEVEMENT_SET" == true ]]; then
        new_risk_goal_achievement="$BATCH_RISK_GOAL_ACHIEVEMENT"
    fi

    # Risk-mitigation tasks: list, replaces-all. read-modify-write friendly for
    # t884_4 (caller reads current list, appends, passes the full set back).
    local new_risk_mitigation_tasks="$CURRENT_RISK_MITIGATION_TASKS"
    if [[ "$BATCH_RISK_MITIGATION_TASKS_SET" == true ]]; then
        new_risk_mitigation_tasks="$BATCH_RISK_MITIGATION_TASKS"
    fi
    new_risk_mitigation_tasks=$(normalize_task_ids "$new_risk_mitigation_tasks")

    # gates: list, replaces-all (batch). Defaults to current → preserved when
    # --gates is not passed (INCLUDING an explicit empty `gates: []` opt-out,
    # via CURRENT_GATES_PRESENT). `--gates ""` keeps its documented contract:
    # it clears the key entirely (presence false).
    local new_gates="$CURRENT_GATES"
    if [[ "$BATCH_GATES_SET" == true ]]; then
        new_gates="$BATCH_GATES"
        if [[ -n "$BATCH_GATES" ]]; then
            CURRENT_GATES_PRESENT=true
        else
            CURRENT_GATES_PRESENT=false
        fi
    fi
    # active_gates tuple (t635_33): atomic replace-all. validate_active_tuple_flags
    # (called at parse time) guarantees the four flags arrive together, so a
    # single presence check suffices. Not passed → the parsed CURRENT_ACTIVE_*
    # values flow through write_task_file untouched (preserve-by-default, incl.
    # an explicit empty tuple).
    if [[ "$BATCH_ACTIVE_GATES_SET" == true ]]; then
        CURRENT_ACTIVE_GATES="$BATCH_ACTIVE_GATES"
        CURRENT_ACTIVE_GATES_FILTERED="$BATCH_ACTIVE_GATES_FILTERED"
        CURRENT_ACTIVE_GATES_PROFILE="$BATCH_ACTIVE_GATES_PROFILE"
        CURRENT_ACTIVE_GATES_DIGEST="$BATCH_ACTIVE_GATES_DIGEST"
        CURRENT_ACTIVE_TUPLE_PRESENT=true
    elif [[ "$BATCH_CLEAR_ACTIVE_GATES" == true ]]; then
        # Grouped deletion: the merged result has NO tuple (raw gates: governs).
        CURRENT_ACTIVE_GATES=""
        CURRENT_ACTIVE_GATES_FILTERED=""
        CURRENT_ACTIVE_GATES_PROFILE=""
        CURRENT_ACTIVE_GATES_DIGEST=""
        CURRENT_ACTIVE_TUPLE_PRESENT=false
    fi
    # also_blocks_dependents: list, replaces-all (batch). Same preserve-by-default
    # semantics as gates: (t635_3).
    local new_abd="$CURRENT_ALSO_BLOCKS_DEPENDENTS"
    if [[ "$BATCH_ALSO_BLOCKS_DEPENDENTS_SET" == true ]]; then
        new_abd="$BATCH_ALSO_BLOCKS_DEPENDENTS"
    fi
    local new_status
    new_status=$(batch_resulting_status)
    local new_type="${BATCH_TYPE:-$CURRENT_TYPE}"
    local new_deps="${BATCH_DEPS:-$CURRENT_DEPS}"
    local new_description="${BATCH_DESC:-$CURRENT_DESCRIPTION}"
    # Keep the live ledgers read under the locks, whatever copy (if any) the
    # supplied description carries. Before --validate-only returns, so a call
    # that cannot do this is refused identically in both modes.
    if [[ -n "$BATCH_DESC" && "$BATCH_REPLACE_LEDGERS" != true ]]; then
        ledger_batch_splice "$BATCH_DESC" "$CURRENT_DESCRIPTION"
        [[ "$LEDGER_OK" == true ]] \
            || die "$(foreign_live_message "$LEDGER_RESULT" "'## Inbox' or '## Gate Runs'"), or pass --replace-ledgers to write the description verbatim. Nothing was written."
        new_description="$LEDGER_RESULT"
    fi

    # Special handling: if --deps was passed, use BATCH_DEPS even if empty
    if [[ "$BATCH_DEPS_SET" == true ]]; then
        new_deps="$BATCH_DEPS"
    fi
    new_deps=$(normalize_task_ids "$new_deps")

    # Cross-repo deps (xdeps + xdeprepo) — both-or-neither, replaces-all
    local new_xdeps="$CURRENT_XDEPS"
    local new_xdeprepo="$CURRENT_XDEPREPO"
    if [[ "$BATCH_XDEPS_SET" == true ]]; then
        new_xdeps="$BATCH_XDEPS"
    fi
    if [[ "$BATCH_XDEPREPO_SET" == true ]]; then
        new_xdeprepo="$BATCH_XDEPREPO"
    fi
    new_xdeps=$(normalize_task_ids "$new_xdeps")
    # Validate both-or-neither + cross-repo ID existence when either flag was
    # set in this invocation. Skip when neither flag is set (preserves existing
    # values without re-validating cross-repo on unrelated updates).
    if [[ "$BATCH_XDEPS_SET" == true || "$BATCH_XDEPREPO_SET" == true ]]; then
        # validate_xdeps_pair reads BATCH_XDEPS / BATCH_XDEPREPO globals. Point
        # those at the resolved new_* values for the duration of the call so
        # explicit "" clears (both flags set to empty) validate as a no-op.
        local _saved_batch_xdeps="$BATCH_XDEPS"
        local _saved_batch_xdeprepo="$BATCH_XDEPREPO"
        BATCH_XDEPS="$new_xdeps"
        BATCH_XDEPREPO="$new_xdeprepo"
        validate_xdeps_pair
        BATCH_XDEPS="$_saved_batch_xdeps"
        BATCH_XDEPREPO="$_saved_batch_xdeprepo"
    fi

    # Integration fields (t2510_1). main() validated the flag VALUES (stage A);
    # the rules on the RESULTING task (stage B) run here, after the resulting
    # xdeprepo is known and before label registration, so a refusal writes
    # nothing. They run whenever this call changes either side of an invariant.
    local new_integration_branch="$CURRENT_INTEGRATION_BRANCH"
    local new_integration_base="$CURRENT_INTEGRATION_BASE"
    local new_integration_target="$CURRENT_INTEGRATION_TARGET"
    local new_integration_landing="$CURRENT_INTEGRATION_LANDING"
    [[ "$BATCH_INTEGRATION_BRANCH_SET" == true ]] && new_integration_branch="$BATCH_INTEGRATION_BRANCH"
    [[ "$BATCH_INTEGRATION_BASE_SET" == true ]] && new_integration_base="$BATCH_INTEGRATION_BASE"
    [[ "$BATCH_INTEGRATION_TARGET_SET" == true ]] && new_integration_target="$BATCH_INTEGRATION_TARGET"
    [[ "$BATCH_INTEGRATION_LANDING_SET" == true ]] && new_integration_landing="$BATCH_INTEGRATION_LANDING"
    if [[ -n "$_int_interprets" ]]; then
        # Stage B judges the task YAML reads: parsed current values for every
        # field this call does not set (the writer still re-emits the raw lines,
        # which the preflight proved YAML reads the same way).
        local _sb_x="$PARSED_XDEPREPO" _sb_b="$PARSED_INTEGRATION_BRANCH"
        local _sb_ba="$PARSED_INTEGRATION_BASE" _sb_t="$PARSED_INTEGRATION_TARGET"
        local _sb_l="$PARSED_INTEGRATION_LANDING"
        [[ "$BATCH_XDEPREPO_SET" == true ]] && _sb_x="$new_xdeprepo"
        [[ "$BATCH_INTEGRATION_BRANCH_SET" == true ]] && _sb_b="$BATCH_INTEGRATION_BRANCH"
        [[ "$BATCH_INTEGRATION_BASE_SET" == true ]] && _sb_ba="$BATCH_INTEGRATION_BASE"
        [[ "$BATCH_INTEGRATION_TARGET_SET" == true ]] && _sb_t="$BATCH_INTEGRATION_TARGET"
        [[ "$BATCH_INTEGRATION_LANDING_SET" == true ]] && _sb_l="$BATCH_INTEGRATION_LANDING"
        validate_integration_request "$_sb_x" "$_sb_b" "$_sb_ba" "$_sb_t" "$_sb_l"
    fi

    # Process verifies
    local new_verifies
    new_verifies=$(process_verifies_operations "$CURRENT_VERIFIES" "$BATCH_VERIFIES" BATCH_ADD_VERIFIES BATCH_REMOVE_VERIFIES "$BATCH_VERIFIES_SET")

    # Process labels.
    #
    # Normalize the *supplied* labels first so the frontmatter this write emits
    # and the vocabulary it registers can never disagree. --remove-label args
    # are deliberately left verbatim: they are matched against the current
    # frontmatter, and removing a legacy raw label must keep working.
    local _supplied_labels=""
    if [[ "$BATCH_LABELS_SET" == true && -n "$BATCH_LABELS" ]]; then
        local _label_dropped
        _label_dropped=$(normalize_labels_csv "$BATCH_LABELS" 2>&1 >/dev/null)
        BATCH_LABELS=$(normalize_labels_csv "$BATCH_LABELS" 2>/dev/null)
        [[ -n "$_label_dropped" ]] && warn "dropped invalid label(s): ${_label_dropped#DROPPED:}"
        _supplied_labels="$BATCH_LABELS"
    fi
    if (( ${#BATCH_ADD_LABELS[@]} > 0 )); then
        local -a _clean_add=()
        local _raw_add _clean
        for _raw_add in "${BATCH_ADD_LABELS[@]}"; do
            _clean=$(sanitize_label "$_raw_add")
            if [[ -z "$_clean" ]]; then
                warn "dropped invalid label: $_raw_add"
                continue
            fi
            _clean_add+=("$_clean")
        done
        BATCH_ADD_LABELS=(${_clean_add[@]+"${_clean_add[@]}"})
        if (( ${#BATCH_ADD_LABELS[@]} > 0 )); then
            _supplied_labels="${_supplied_labels:+$_supplied_labels,}$(IFS=','; printf '%s' "${BATCH_ADD_LABELS[*]}")"
        fi
    fi

    local new_labels
    new_labels=$(process_label_operations "$CURRENT_LABELS" "$BATCH_LABELS" BATCH_ADD_LABELS BATCH_REMOVE_LABELS "$BATCH_LABELS_SET")
    # The supplied labels are registered in the vocabulary further down, after
    # every refusal and immediately before the first write.

    # Process children_to_implement
    local new_children
    new_children=$(process_children_operations "$CURRENT_CHILDREN_TO_IMPLEMENT" "$BATCH_CHILDREN" "$BATCH_ADD_CHILD" "$BATCH_REMOVE_CHILD" "$BATCH_CHILDREN_SET")
    new_children=$(normalize_task_ids "$new_children")

    # Process assigned_to
    local new_assigned_to="$CURRENT_ASSIGNED_TO"
    if [[ "$BATCH_ASSIGNED_TO_SET" == true ]]; then
        new_assigned_to="$BATCH_ASSIGNED_TO"
    fi

    # Process anchor (topic group key). BATCH_ANCHOR was already normalized to a
    # bare id and validated to exist (or left empty to clear) after parse_args.
    local new_anchor="$CURRENT_ANCHOR"
    if [[ "$BATCH_ANCHOR_SET" == true ]]; then
        new_anchor="$BATCH_ANCHOR"
    fi

    # Process followup_kind (auto-spawned follow-up provenance). Clearing is key
    # removal -- there is no tombstone, so `--followup-kind ""` simply yields an
    # empty value and the emit omits the line.
    local new_followup_kind="$CURRENT_FOLLOWUP_KIND"
    if [[ "$BATCH_FOLLOWUP_KIND_SET" == true ]]; then
        new_followup_kind="$BATCH_FOLLOWUP_KIND"
    fi

    # Process verification_baseline (the commit a manual-verification checklist
    # is known to match). Like followup_kind, clearing is key removal -- there is
    # no tombstone, so `--verification-baseline ""` yields an empty value and the
    # emit omits the line.
    local new_verification_baseline="$CURRENT_VERIFICATION_BASELINE"
    if [[ "$BATCH_VERIFICATION_BASELINE_SET" == true ]]; then
        new_verification_baseline="$BATCH_VERIFICATION_BASELINE"
    fi

    # Process plan_approved_at (the deferred-approved-plan marker, t1595). Like
    # followup_kind, clearing is key removal -- `--plan-approved-at ""` yields an
    # empty value and the emit omits the line. The literal "now" is resolved here
    # rather than by the caller so the timestamp format has exactly one home
    # (get_timestamp, which also stamps created_at/updated_at); any other value
    # must already be in that format, and is rejected rather than coerced -- a
    # malformed marker would be displayed verbatim by `ait ls -v` and parsed by
    # future consumers.
    local new_plan_approved_at="$CURRENT_PLAN_APPROVED_AT"
    if [[ "$BATCH_PLAN_APPROVED_AT_SET" == true ]]; then
        if [[ "$BATCH_PLAN_APPROVED_AT" == "now" ]]; then
            new_plan_approved_at=$(get_timestamp)
        elif [[ -z "$BATCH_PLAN_APPROVED_AT" ]]; then
            new_plan_approved_at=""
        elif [[ "$BATCH_PLAN_APPROVED_AT" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}\ [0-9]{2}:[0-9]{2}$ ]]; then
            new_plan_approved_at="$BATCH_PLAN_APPROVED_AT"
        else
            die "Invalid --plan-approved-at value: '$BATCH_PLAN_APPROVED_AT' (expected \"now\", \"\" to clear, or \"YYYY-MM-DD HH:MM\")"
        fi
    fi

    # Process premise_baseline (t1663_2). main() already validated and
    # canonicalised the flag value (normalize_premise_baseline), so it is taken
    # as-is here. Clearing is key removal, like plan_approved_at.
    local new_premise_baseline="$CURRENT_PREMISE_BASELINE"
    if [[ "$BATCH_PREMISE_BASELINE_SET" == true ]]; then
        new_premise_baseline="$BATCH_PREMISE_BASELINE"
    fi

    # Cross-field invariant on the RESULTING pair (t1468_1). It MUST be checked
    # here rather than beside the flag validation in main(): new_type is not
    # computed until this function runs, so a check up there cannot see the
    # resulting issue_type and would miss the type-only violation -- changing
    # only --type on a task that already carries followup_kind:
    # manual_verification, which orphans the kind.
    enforce_manual_verification_kind_invariant "$new_type" "$new_followup_kind"

    # Process board fields
    local new_boardcol="$CURRENT_BOARDCOL"
    if [[ "$BATCH_BOARDCOL_SET" == true ]]; then
        new_boardcol="$BATCH_BOARDCOL"
    fi
    local new_boardidx="$CURRENT_BOARDIDX"
    if [[ "$BATCH_BOARDIDX_SET" == true ]]; then
        new_boardidx="$BATCH_BOARDIDX"
    fi
    # Setting the field -- including clearing it to "" -- makes the key present
    # from now on, so a clear persists as a tombstone instead of vanishing.
    local new_boardgroup="$CURRENT_BOARDGROUP"
    local new_boardgroup_present="$CURRENT_BOARDGROUP_PRESENT"
    if [[ "$BATCH_BOARDGROUP_SET" == true ]]; then
        new_boardgroup="$BATCH_BOARDGROUP"
        new_boardgroup_present=true
    fi

    # Process issue
    local new_issue="$CURRENT_ISSUE"
    if [[ "$BATCH_ISSUE_SET" == true ]]; then
        new_issue="$BATCH_ISSUE"
    fi

    # Process pull_request
    local new_pull_request="$CURRENT_PULL_REQUEST"
    if [[ "$BATCH_PULL_REQUEST_SET" == true ]]; then
        new_pull_request="$BATCH_PULL_REQUEST"
    fi

    # Process contributor
    local new_contributor="$CURRENT_CONTRIBUTOR"
    if [[ "$BATCH_CONTRIBUTOR_SET" == true ]]; then
        new_contributor="$BATCH_CONTRIBUTOR"
    fi

    # Process contributor_email
    local new_contributor_email="$CURRENT_CONTRIBUTOR_EMAIL"
    if [[ "$BATCH_CONTRIBUTOR_EMAIL_SET" == true ]]; then
        new_contributor_email="$BATCH_CONTRIBUTOR_EMAIL"
    fi

    # Process folded_tasks
    local new_folded_tasks="$CURRENT_FOLDED_TASKS"
    if [[ "$BATCH_FOLDED_TASKS_SET" == true ]]; then
        new_folded_tasks="$BATCH_FOLDED_TASKS"
    fi

    # Process folded_into
    local new_folded_into="$CURRENT_FOLDED_INTO"
    if [[ "$BATCH_FOLDED_INTO_SET" == true ]]; then
        new_folded_into="$BATCH_FOLDED_INTO"
    fi

    # Process implemented_with
    local new_implemented_with="$CURRENT_IMPLEMENTED_WITH"
    if [[ "$BATCH_IMPLEMENTED_WITH_SET" == true ]]; then
        new_implemented_with="$BATCH_IMPLEMENTED_WITH"
    fi

    # Process file_references. Untouched -> the original lines pass through.
    # With --file-ref / --remove-file-ref the current list is read AS YAML
    # (get_file_references) and refused when it cannot be: re-writing a list we
    # could not read would silently drop or mangle entries.
    local new_file_references="$CURRENT_FILE_REFERENCES"
    if [[ ${#BATCH_ADD_FILE_REFS[@]} -gt 0 || ${#BATCH_REMOVE_FILE_REFS[@]} -gt 0 ]]; then
        local current_refs refs_rc=0 new_refs
        current_refs="$(get_file_references "$file_path")" || refs_rc=$?
        if [[ $refs_rc -ne 0 ]]; then
            local refs_why="it is not a list of path strings, or the frontmatter does not parse"
            [[ $refs_rc -eq 3 ]] && refs_why="no usable python (PyYAML) is available to read it"
            die "file_references: in $file_path cannot be read ($refs_why); fix it by hand before --file-ref/--remove-file-ref"
        fi
        new_refs=$(process_file_references_operations "$current_refs" BATCH_ADD_FILE_REFS BATCH_REMOVE_FILE_REFS)
        new_file_references=""
        if [[ -n "$new_refs" ]]; then
            new_file_references="file_references: $(format_yaml_path_list "$new_refs")" \
                || die "could not format file_references for $file_path"
        fi
    fi

    # Validate parent completion (cannot complete parent with pending children)
    # and, for a parent with an integration branch, on the declaration this call leaves.
    local _int_changed=false
    if [[ "$new_integration_branch" != "$CURRENT_INTEGRATION_BRANCH" \
        || "$new_integration_base" != "$CURRENT_INTEGRATION_BASE" \
        || "$new_integration_target" != "$CURRENT_INTEGRATION_TARGET" \
        || "$new_integration_landing" != "$CURRENT_INTEGRATION_LANDING" ]]; then
        _int_changed=true
    fi
    validate_parent_completion "$BATCH_TASK_NUM" "$new_status" "$new_children" "$file_path" \
        "$new_integration_branch" "$new_integration_target" "$_int_changed"

    local sanitized_name=""
    if [[ -n "$BATCH_NAME" ]]; then
        sanitized_name=$(sanitize_name "$BATCH_NAME")
        if [[ -z "$sanitized_name" ]]; then
            die "Invalid task name after sanitization"
        fi
    fi

    # ---- Every refusal is above this line; every write is below it. ----
    # --validate-only stops exactly here: every check has passed and nothing has
    # been written, so the same call without the flag would be accepted.
    if [[ "$BATCH_VALIDATE_ONLY" == true ]]; then
        update_ledger_unlock
        return 0
    fi
    # A refused call must leave labels.txt, the filename and the task untouched,
    # so the vocabulary write, the rename and the task write all come after the
    # last check.
    #
    # Register the supplied labels in the vocabulary — never the whole resulting
    # list, so a bare `--status Done` (every gate transition / board move) can
    # not drag a task's pre-existing labels into labels.txt.
    local _stage_labels=false
    if [[ -n "$_supplied_labels" ]]; then
        add_labels_csv_to_file "$_supplied_labels"
        if (( ${#AIT_LABELS_ADDED[@]} > 0 )); then
            _stage_labels=true
            info "Added to label vocabulary: $(IFS=','; echo "${AIT_LABELS_ADDED[*]}")" >&2
        fi
    fi

    # Handle rename
    local final_path="$file_path" renamed_from=""
    if [[ -n "$sanitized_name" ]]; then
        local new_filename="t${BATCH_TASK_NUM}_${sanitized_name}.md"
        local parent_dir
        parent_dir=$(dirname "$file_path")
        final_path="$parent_dir/$new_filename"

        if [[ "$file_path" != "$final_path" ]]; then
            mv "$file_path" "$final_path"
            renamed_from="$file_path"
        fi
    fi

    # Write updated file
    write_task_file "$final_path" "$new_priority" "$new_effort" "$new_deps" \
        "$new_type" "$new_status" "$new_labels" "$CURRENT_CREATED_AT" "$new_description" \
        "$new_children" "$new_assigned_to" "$new_boardcol" "$new_boardidx" "$new_issue" \
        "$new_folded_tasks" "$new_folded_into" "$new_pull_request" "$new_contributor" \
        "$new_contributor_email" "$new_implemented_with" "$new_file_references" \
        "$new_verifies" "$new_xdeps" "$new_xdeprepo" \
        "$new_risk_code_health" "$new_risk_goal_achievement" "$new_risk_mitigation_tasks" \
        "$new_gates" "$new_abd" "$new_anchor" \
        "$new_boardgroup" "$new_boardgroup_present" \
        "$new_followup_kind" \
        "$new_verification_baseline" \
        "$new_plan_approved_at" \
        "$new_premise_baseline" \
        "$new_integration_branch" "$new_integration_base" \
        "$new_integration_target" "$new_integration_landing" \
        "$PG_CHANGED_AT" "$PG_REASONS" "$PG_EXPLANATION" "$PG_VERIFIED_AT"

    # Handle child task completion (update parent if needed). A foreign
    # --materialize-file target (another task tree, or a loose archived file)
    # gets its tuple only.
    if [[ "$new_status" == "Done" && "$_target_native" == true ]]; then
        handle_child_task_completion "$BATCH_TASK_NUM" "$new_status"
    fi

    # Every write is done: release before any commit, as the appenders do.
    update_ledger_unlock

    if [[ -n "$_mat_result" ]]; then
        printf '%s\n' "$_mat_result" >&4
        [[ $_mat_rc -eq 0 ]] || exit "$_mat_rc"
        return 0
    fi

    # Git commit if requested
    if [[ "$BATCH_COMMIT" == true ]]; then
        local humanized_name
        humanized_name=$(basename "$final_path" .md | sed -E 's/^t[0-9]*_([0-9]*_)?//' | tr '_' ' ')
        # Only when this update actually appended to the vocabulary — otherwise
        # labels.txt would be left dirty for an unrelated commit to sweep up.
        # The same gate drives the PATHSPEC: `commit -- <paths>` commits worktree
        # content, so an unconditional labels.txt would re-open that hole (t1599_4).
        local -a commit_paths=( "$final_path" )
        if [[ "$_stage_labels" == true ]]; then
            commit_paths+=( "$LABELS_FILE" )
        fi
        local crc=0
        update_commit_scoped "ait: Update task t${BATCH_TASK_NUM}: ${humanized_name}" \
            "$renamed_from" "${commit_paths[@]}" || crc=$?
        if [[ "$crc" -eq 2 ]]; then
            warn "nothing to commit for t${BATCH_TASK_NUM}"
        elif [[ "$crc" -ne 0 ]]; then
            die "commit failed for t${BATCH_TASK_NUM}"
        fi
    fi

    # Output
    if [[ "$BATCH_SILENT" == true ]]; then
        echo "$final_path"
    else
        echo "Updated: $final_path"
    fi
}

# --- Main ---

# Active-gates tuple atomicity guard (t635_33): the four --active-gates* flags
# must be passed together (all four) or not at all — a strict subset would let
# a caller persist a mixed tuple (e.g. a new active set under a stale digest),
# which the outputs-half digest could then only classify as corrupt after the
# fact. Rejecting at the CLI makes the atomicity structural, not a convention.
validate_active_tuple_flags() {
    local n=0
    [[ "$BATCH_ACTIVE_GATES_SET" == true ]] && n=$((n + 1))
    [[ "$BATCH_ACTIVE_GATES_FILTERED_SET" == true ]] && n=$((n + 1))
    [[ "$BATCH_ACTIVE_GATES_PROFILE_SET" == true ]] && n=$((n + 1))
    [[ "$BATCH_ACTIVE_GATES_DIGEST_SET" == true ]] && n=$((n + 1))
    if [[ $n -gt 0 && $n -lt 4 ]]; then
        die "--active-gates* flags form an atomic tuple: pass all four (--active-gates, --active-gates-filtered, --active-gates-profile, --active-gates-digest) or none — task file unchanged"
    fi
    if [[ "$BATCH_CLEAR_ACTIVE_GATES" == true && $n -gt 0 ]]; then
        die "--clear-active-gates cannot be combined with the --active-gates* tuple flags — task file unchanged"
    fi
}

# Validate and canonicalise --premise-baseline in place (t1663_2). Sets
# BATCH_PREMISE_BASELINE to "<lowercase oid> @ <YYYY-MM-DD HH:MM>" or dies.
# Call it as a plain statement, never inside $( ): die must end the process.
#
# The value is checked, not accepted. aitask_premise_stale.sh reads anything but
# a full commit id as SKIP/invalid_baseline, and it reads a full id that names no
# commit as SKIP/history_rewritten -- either way the task would be silently never
# checked. A symbolic revision is rejected rather than resolved: callers must
# write the revision the evidence was checked against (the CHECKED: sha), never
# whatever HEAD happens to be at write time.
#
# The existence check is an EXACT full-id match (integration_commit_exists,
# lib/integration_fields.sh), never `cat-file -e <oid>^{commit}`: the peel accepts
# an annotated tag's own object id, and git resolves an abbreviated name too, so
# in a SHA-256 repository the first 40 digits of a commit id would pass.
normalize_premise_baseline() {
    local raw="$BATCH_PREMISE_BASELINE"
    local oid_re='^([0-9a-fA-F]{40}|[0-9a-fA-F]{64})$'
    local ts_re='^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}$'
    local oid ts
    if [[ "$raw" == *" @ "* ]]; then
        oid="${raw%% @ *}"
        ts="${raw#* @ }"
        [[ "$ts" =~ $ts_re ]] || oid=""
    else
        oid="$raw"
        ts=$(get_timestamp)
    fi
    if [[ ! "$oid" =~ $oid_re ]]; then
        die "Invalid --premise-baseline value: '$raw' (expected a full 40- or 64-hex commit id, optionally followed by ' @ YYYY-MM-DD HH:MM', or \"\" to clear; resolve a revision with: git rev-parse --verify <rev>^{commit})"
    fi
    oid=$(printf '%s' "$oid" | tr 'A-F' 'a-f')
    if ! integration_commit_exists "$oid"; then
        die "Invalid --premise-baseline value: '$oid' is not the full id of a commit in this repository (an annotated tag's id or an abbreviated id is refused; resolve with: git rev-parse --verify <rev>^{commit})"
    fi
    BATCH_PREMISE_BASELINE="$oid @ $ts"
}

# validate_integration_request <xdeprepo> <branch> <base> <target> <landing>
# Stage B (t2510_1): rules on the RESULTING task. Dies with an integration-
# specific message; called before any side effect of the batch update.
validate_integration_request() {
    local xdeprepo="$1" branch="$2" base="$3" target="$4" landing="$5"
    local n=0
    [[ -n "$branch" ]] && n=$((n + 1))
    [[ -n "$base" ]] && n=$((n + 1))
    [[ -n "$target" ]] && n=$((n + 1))
    if [[ $n -gt 0 || -n "$landing" ]]; then
        if [[ "$BATCH_TASK_NUM" =~ ^t?[0-9]+_[0-9]+$ ]]; then
            die "integration branches are declared on parent tasks only (t$BATCH_TASK_NUM is a child task)"
        fi
        if [[ -n "$xdeprepo" ]]; then
            die "integration branches cannot be declared on a cross-repo task (xdeprepo: $xdeprepo); clear the integration fields or the cross-repo dependency"
        fi
    fi
    if [[ $n -ne 0 && $n -ne 3 ]]; then
        die "integration_branch, integration_base and integration_target are set together: all three or none"
    fi
    if [[ -n "$landing" ]]; then
        [[ $n -eq 3 ]] || die "integration_landing requires a full integration declaration (branch, base, target)"
        local fields l_branch l_target
        fields=$(integration_landing_parse "$landing" --fields) \
            || die "integration_landing is malformed: '$landing'"
        l_branch=$(cut -d'|' -f4 <<<"$fields")
        l_target=$(cut -d'|' -f5 <<<"$fields")
        [[ "$l_branch" == "$branch" ]] \
            || die "integration_landing records branch '$l_branch' but the task declares integration_branch '$branch'"
        [[ "$l_target" == "$target" ]] \
            || die "integration_landing records target '$l_target' but the task declares integration_target '$target'"
    fi
    if [[ -n "$PARSED_INTEGRATION_LANDING" ]] \
        && ! [[ "$BATCH_INTEGRATION_LANDING_SET" == true && -z "$BATCH_INTEGRATION_LANDING" ]] \
        && [[ "$branch" != "$PARSED_INTEGRATION_BRANCH" || "$base" != "$PARSED_INTEGRATION_BASE" \
              || "$target" != "$PARSED_INTEGRATION_TARGET" ]]; then
        die "the integration declaration cannot change while an integration_landing is recorded; clear it in the same call (--integration-landing \"\")"
    fi
}

# validate_integration_flag_values -- stage A (t2510_1): the flag VALUES alone.
# A "" clear skips the gate, so an inert hand-edited value can always be removed
# (legacy mode included). Canonicalises a landing record in place.
validate_integration_flag_values() {
    local flag var setvar val gate_msg rc
    for flag in branch base target; do
        case "$flag" in
            branch) var=BATCH_INTEGRATION_BRANCH ;;
            base) var=BATCH_INTEGRATION_BASE ;;
            target) var=BATCH_INTEGRATION_TARGET ;;
        esac
        setvar="${var}_SET"
        val="${!var}"
        [[ "${!setvar}" == true && -n "$val" ]] || continue
        gate_msg=$(integration_setter_gate) || die "$gate_msg"
        rc=0
        integration_branch_name_ok "$val" || rc=$?
        [[ $rc -eq 0 ]] || die "$(integration_branch_name_error "integration-$flag" "$rc")"
    done
    if [[ "$BATCH_INTEGRATION_LANDING_SET" == true && -n "$BATCH_INTEGRATION_LANDING" ]]; then
        gate_msg=$(integration_setter_gate) || die "$gate_msg"
        local canon sha
        canon=$(integration_landing_parse "$BATCH_INTEGRATION_LANDING") \
            || die "Invalid --integration-landing value: '$BATCH_INTEGRATION_LANDING' (expected '<intent|landed> <full sha> @ YYYY-MM-DD HH:MM on <branch> into <target>')"
        sha=$(cut -d' ' -f2 <<<"$canon")
        integration_commit_exists "$sha" \
            || die "Invalid --integration-landing value: '$sha' is not a commit in this repository"
        BATCH_INTEGRATION_LANDING="$canon"
    fi
}

main() {
    # Cross-repo redirect (t832_7): if `--project <name>` appears, resolve
    # the name to a sibling aitasks project root, then re-exec that
    # project's own aitask_update.sh with `--project <name>` stripped.
    # Mirrors aitask_create.sh:1778-1838. Requires --batch; only the
    # administrative fields below are accepted cross-repo, and every other
    # option is refused here, before anything runs in the other project
    # (t2370). Workflow-state transitions (Implementing/Done/Folded) and
    # rename (--name) keep their own, more specific refusals.
    local project_name=""
    local has_batch=false
    local has_name=false
    local cross_status=""
    local cross_disallowed=""
    local forwarded=()
    local _i=0
    local _argv=("$@")
    while [[ $_i -lt ${#_argv[@]} ]]; do
        case "${_argv[$_i]}" in
            --project)
                project_name="${_argv[$_i+1]:-}"
                [[ -n "$project_name" ]] || die "--project requires a value"
                _i=$((_i + 2))
                ;;
            --batch)
                has_batch=true
                forwarded+=("${_argv[$_i]}")
                _i=$((_i + 1))
                ;;
            --name|-n)
                has_name=true
                forwarded+=("${_argv[$_i]}" "${_argv[$_i+1]:-}")
                _i=$((_i + 2))
                ;;
            --status|-s)
                cross_status="${_argv[$_i+1]:-}"
                forwarded+=("${_argv[$_i]}" "${_argv[$_i+1]:-}")
                _i=$((_i + 2))
                ;;
            # Administrative value options allowed cross-repo: forward the
            # option and its value untouched (the value may itself start
            # with "-", so it is never classified).
            --priority|-p|--effort|-e|--deps|--xdeps|--xdeprepo|--labels|-l|--add-label|--remove-label|--assigned-to|-a|--boardcol|--boardidx)
                forwarded+=("${_argv[$_i]}")
                if [[ $((_i + 1)) -lt ${#_argv[@]} ]]; then
                    forwarded+=("${_argv[$_i+1]}")
                fi
                _i=$((_i + 2))
                ;;
            --commit|--silent|--help|-h)
                forwarded+=("${_argv[$_i]}")
                _i=$((_i + 1))
                ;;
            -*)
                # Any other option (a bare "-" included, as parse_args treats
                # it): fine locally, refused with --project.
                [[ -n "$cross_disallowed" ]] || cross_disallowed="${_argv[$_i]}"
                forwarded+=("${_argv[$_i]}")
                _i=$((_i + 1))
                ;;
            *)
                forwarded+=("${_argv[$_i]}")
                _i=$((_i + 1))
                ;;
        esac
    done

    if [[ -n "$project_name" ]]; then
        [[ "$has_batch" == true ]] || die "--project requires --batch"
        [[ "$has_name" == false ]] || die "--project cannot be combined with --name (rename is not supported cross-repo)"
        case "$cross_status" in
            ""|Ready|Editing|Postponed)
                ;;
            Implementing|Done)
                die "cross-repo status transition to '$cross_status' must go through '$project_name's own /aitask-pick workflow (lock acquisition + plan externalization happen there)."
                ;;
            Folded)
                die "folding requires reading both task bodies and is not supported cross-repo."
                ;;
            *)
                die "--status '$cross_status' is not supported with --project (allowed cross-repo: Ready, Editing, Postponed)."
                ;;
        esac
        if [[ -n "$cross_disallowed" ]]; then
            die "'$cross_disallowed' is not supported with --project: only administrative fields can be updated in another project (--priority, --effort, --status Ready|Editing|Postponed, --labels, --add-label, --remove-label, --deps, --xdeps, --xdeprepo, --assigned-to, --boardcol, --boardidx, plus --commit and --silent)."
        fi

        local resolved
        resolved=$("$SCRIPT_DIR/aitask_project_resolve.sh" "$project_name")
        case "$resolved" in
            RESOLVED:*)
                local root="${resolved#RESOLVED:}"
                local target_script="$root/.aitask-scripts/aitask_update.sh"
                [[ -x "$target_script" ]] || die "Resolved $project_name → $root, but $target_script is missing or not executable"
                cd "$root"
                AIT_CROSS_REPO_REEXEC=1 exec "$target_script" "${forwarded[@]}"
                ;;
            STALE:*)
                die "Project '$project_name' is registered but its path is stale: ${resolved#STALE:}"
                ;;
            NOT_FOUND:*)
                die "$(project_unresolved_msg "$project_name")"
                ;;
            *)
                die "Resolver returned unexpected output: $resolved"
                ;;
        esac
    fi

    # Store original args for detecting --deps flag
    ORIGINAL_ARGS=("$@")

    parse_args "$@"

    # Active-gates tuple atomicity (t635_33): the four --active-gates* flags
    # are all-or-nothing — reject a strict subset BEFORE any file is touched,
    # so a partial invocation can never persist a mixed tuple.
    validate_active_tuple_flags

    if [[ "$BATCH_REPLACE_LEDGERS" == true ]]; then
        [[ "$BATCH_MODE" == true ]] || die "--replace-ledgers requires --batch"
        [[ -n "$BATCH_DESC" || -n "$BATCH_DESC_FILE" ]] \
            || die "--replace-ledgers requires --description or --desc-file"
    fi
    if [[ "$BATCH_MATERIALIZE_ACTIVE_SET" == true ]]; then
        [[ "$BATCH_MODE" == true ]] || die "--materialize-active requires --batch"
        [[ -n "$BATCH_MATERIALIZE_PROFILE" ]] || die "--materialize-active requires a profile path"
        # An operation of its own: the only other arguments are the task id
        # and the output flags.
        local _ma_a _ma_skip=false
        for _ma_a in "${ORIGINAL_ARGS[@]}"; do
            if [[ "$_ma_skip" == true ]]; then _ma_skip=false; continue; fi
            case "$_ma_a" in
                --batch|--silent) ;;
                --materialize-active|--materialize-file) _ma_skip=true ;;
                -*) die "--materialize-active cannot be combined with $_ma_a" ;;
            esac
        done
    elif [[ -n "$BATCH_MATERIALIZE_FILE" ]]; then
        die "--materialize-file requires --materialize-active"
    fi

    # Normalize + validate --anchor (topic group key): strip an optional leading
    # t, assert the id shape, and confirm the target exists. An empty value
    # (--anchor "") clears the field and skips validation. Mirrors create.sh.
    if [[ "$BATCH_ANCHOR_SET" == true && -n "$BATCH_ANCHOR" ]]; then
        BATCH_ANCHOR=$(normalize_anchor_id "$BATCH_ANCHOR")
    fi

    # Validate --followup-kind against the framework vocabulary. REJECT, never
    # coerce: the value is provenance identity. `--followup-kind ""` clears the
    # field and skips validation. The manual_verification cross-field invariant
    # is NOT checked here -- it needs the resulting issue_type (see
    # run_batch_mode).
    if [[ "$BATCH_FOLLOWUP_KIND_SET" == true && -n "$BATCH_FOLLOWUP_KIND" ]]; then
        if ! is_valid_followup_kind "$BATCH_FOLLOWUP_KIND"; then
            die "Invalid followup_kind: $BATCH_FOLLOWUP_KIND (must be one of: $(followup_kinds_pipe 2>/dev/null | tr '|' ' '))"
        fi
    fi

    # The --priority-* values. Same placement rule: before any file is touched.
    validate_priority_flag_values

    # Validate --premise-baseline (t1663_2). Same placement rule as above: after
    # parse_args, before any file (task file or labels.txt) is touched, so a
    # rejected value changes nothing. `--premise-baseline ""` clears the field
    # and skips validation.
    if [[ "$BATCH_PREMISE_BASELINE_SET" == true && -n "$BATCH_PREMISE_BASELINE" ]]; then
        normalize_premise_baseline
    fi

    # Validate the --integration-* flag values (t2510_1, stage A). Same placement
    # rule: before any file is touched. The rules on the resulting task (stage
    # B, validate_integration_request) run inside run_batch_mode.
    validate_integration_flag_values

    # Validate --boardcol against the configured columns (t1377_1). An unknown
    # id used to be written verbatim, leaving the task in no column at all. Same
    # placement rule as --anchor above: after parse_args, before any file is
    # touched. `--boardcol ""` still clears the field and skips validation.
    #
    # Note this runs only in the process that owns the task tree: the cross-repo
    # `--project` redirect near the top of main() re-execs the sibling's own
    # aitask_update.sh, so a cross-repo update validates against the TARGET
    # project's board_config.json, not this one's.
    # Validate --boardgroup (t1243_8). Same placement rule as --boardcol above.
    # REJECT, never coerce: group identity IS the slug, so lowercasing or
    # replacing separators would silently collapse two distinct inputs into one
    # group — and merging groups is a destructive act the design requires to be
    # confirmed, never silent. The board's group-create UI normalizes before
    # calling. `--boardgroup ""` is the tombstone and skips validation.
    if [[ "$BATCH_BOARDGROUP_SET" == true && -n "$BATCH_BOARDGROUP" ]]; then
        if [[ ! "$BATCH_BOARDGROUP" =~ ^[a-z0-9_]+$ ]]; then
            die "boardgroup '$BATCH_BOARDGROUP' is not a valid slug (expected [a-z0-9_]+)."
        fi
    fi

    if [[ "$BATCH_BOARDCOL_SET" == true && -n "$BATCH_BOARDCOL" ]]; then
        BATCH_BOARDCOL=$(normalize_board_column "$BATCH_BOARDCOL")
    fi

    if [[ "$BATCH_VALIDATE_ONLY" == true && "$BATCH_MODE" != true ]]; then
        die "--validate-only requires --batch"
    fi
    if [[ "$BATCH_MODE" == true ]]; then
        run_batch_mode
    else
        run_interactive_mode
    fi
}

# Executed, not sourced: tests source this file to drive interactive_save_locked
# directly.
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main "$@"
fi
