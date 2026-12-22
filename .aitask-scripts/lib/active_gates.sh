#!/usr/bin/env bash
# active_gates.sh — the active-gates tuple helpers of aitask_update.sh's
# --materialize-active (stamp, compute, tuple comparison), which runs the
# read-compute-write under the writer's own ledger locks. aitask_gate.sh shares
# the profile stamp (active-gates-status records and compares it).
#
# The full computation lives in lib/gate_ledger.py: materialization reaches it
# through `compute-active` (ait_active_compute below), active-gates-status
# through `active-status`, and both pass the same manual-verification
# allowlist from task_utils.sh, so a freshness check applies the rule the
# materialization wrote with. This file owns only the argument shape.
#
# Sourced LAZILY by both callers, inside the code paths that compute a tuple:
# several tests scaffold a hand-picked lib/ subset, and a startup source would
# crash every other verb there (see the source-on-startup rule in
# aidocs/framework/shell_conventions.md).
#
# Depends on: lib/task_utils.sh (MANUAL_VERIFICATION_REACHABLE_GATES) and
# lib/python_resolve.sh (resolve_python), both sourced by every caller.

if [[ -z "${_AIT_ACTIVE_GATES_LOADED:-}" ]]; then
    _AIT_ACTIVE_GATES_LOADED=1

_AIT_ACTIVE_GATES_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# ait_active_profile_stamp <profile-path> -- the provenance stamp recorded as
# active_gates_profile: the path under .../profiles/ without the extension
# (`fast`, `local/fast`), or the basename for an out-of-tree path.
ait_active_profile_stamp() {
    local p="$1" name
    case "$p" in
        *"/profiles/"*) name="${p##*/profiles/}" ;;
        *) name="$(basename "$p")" ;;
    esac
    name="${name%.yaml}"
    name="${name%.yml}"
    printf '%s' "$name"
}

# ait_active_compute <task-file> <profile-file> -- print ACTIVE:<csv>,
# FILTERED:<csv> and DIGEST:<digest>. Returns 1 when no python resolves, and the
# compute's own status otherwise (an unreadable or invalid profile fails there).
ait_active_compute() {
    local py
    py="$(resolve_python 2>/dev/null || true)"
    [[ -z "$py" ]] && return 1
    "$py" "$_AIT_ACTIVE_GATES_LIB_DIR/gate_ledger.py" compute-active "$1" "$2" \
        "${MANUAL_VERIFICATION_REACHABLE_GATES// /,}"
}

# ait_active_tuple_present <task-file> -- whether the frontmatter carries an
# `active_gates:` key at all (an explicit empty tuple counts).
ait_active_tuple_present() {
    awk '
        NR == 1 && $0 == "---" { fenced = 1; next }
        fenced && $0 == "---" { exit }
        index($0, "active_gates:") == 1 { found = 1; exit }
        END { exit found ? 0 : 1 }
    ' "$1"
}

# ait_active_tuple_matches <task-file> <active> <filtered> <profile> <digest>
# -- whether the persisted tuple is exactly this one (the idempotence test of
# materialize-active: an identical tuple is not rewritten and updated_at is not
# bumped). Lists compare in the ",".join() form the digest inputs use.
ait_active_tuple_matches() {
    local file="$1"
    ait_active_tuple_present "$file" \
        && [[ "$(read_yaml_list "$file" active_gates | paste -sd, -)" == "$2" ]] \
        && [[ "$(read_yaml_list "$file" active_gates_filtered | paste -sd, -)" == "$3" ]] \
        && [[ "$(read_yaml_field "$file" active_gates_profile)" == "$4" ]] \
        && [[ "$(read_yaml_field "$file" active_gates_digest)" == "$5" ]]
}

fi
