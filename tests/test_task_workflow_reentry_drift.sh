#!/usr/bin/env bash
# test_task_workflow_reentry_drift.sh - Structural guards for the t1380
# re-entry / stop-sequence wiring in .claude/skills/task-workflow/.
#
# These are prose contracts that no golden pins by name: goldens catch *any*
# byte change, but they cannot say which sentence is load-bearing. Each guard
# below names one.
#
# Coverage:
#   1-2. Both stop branches (planning.md "Approve and stop here",
#        remote-drift-check.md "Stop and re-verify plan") REFERENCE the shared
#        Approved-Plan Stop Sequence and no longer inline the revert — the
#        structural fix for Defect 1 (a reference cannot drop a step the way a
#        partial copy did).
#   3.   plan-approved-stop.md carries the guarded, once-only recording.
#   4.   Re-entry Routing resolves branches from the PLAN HEADER (never the
#        profile), fails closed on an unsafe ref, and dispatches the right
#        remote check per route (Defect 2).
#   5.   merge-target-sync.md syncs only through the broker and never reverts the task.
#   6.   Rendered zero-footprint: plan-approved-stop.md emits no gate-recording
#        machinery under a non-recording profile.
#   7.   remote-drift-check.md has a parsing rule for every token in the
#        helper's header protocol, captures each run's exit status, treats an
#        incomplete run (incl. `AHEAD:<n>` with no verdict) as a prompting
#        failure, and stops a check failure with `drift_check_failed` (t2061).
#
# NEGATIVE CONTROLS: every guard is proven to discriminate by mutating the real
# source file, re-running THIS script as a child (AIT_NEGCTRL_CHILD=1 so it
# runs guards only), and requiring the child to exit 1 AND to name the expected
# guard. The mutation is then reversed with its exact inverse — never
# `git checkout`, which would discard a concurrent session's edits to the same
# file. One mutation per control.
#
# Run: bash tests/test_task_workflow_reentry_drift.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
. "$PROJECT_DIR/tests/lib/asserts.sh"

PASS=0
FAIL=0
TOTAL=0

# Set by guards_parallel_admission_order: 1 when the POSTIMPL route anchor resolves.
POSTIMPL_ANCHOR_OK=0

WF="$PROJECT_DIR/.claude/skills/task-workflow"
PROFILES_DIR="$PROJECT_DIR/aitasks/metadata/profiles"

PY="$( . "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh" 2>/dev/null; require_ait_python 2>/dev/null || true)"
HAVE_JINJA=0
if [[ -n "$PY" ]] && "$PY" -c 'import minijinja' 2>/dev/null; then
    HAVE_JINJA=1
fi

render() {
    "$PY" "$PROJECT_DIR/.aitask-scripts/lib/skill_template.py" "$1" "$PROFILES_DIR/$2.yaml" claude 2>&1
}

# slice_between <file> <start-substring> <end-substring>
#
# Print the lines from the first line CONTAINING <start-substring> up to (not
# including) the next line containing <end-substring>. Several guards below are
# about what a SPECIFIC section must not contain — e.g. planning.md legitimately
# keeps `--status Ready --assigned-to ""` in its child-task and risk-mitigation
# branches, so a whole-file assertion would be false. Scope, don't over-claim.
#
# Matching is LITERAL (awk `index`), not regex: every useful anchor in these
# files starts with markdown bold (`- **Resolve …`), and `**` in an ERE is a
# stacked quantifier that silently matches nothing.
slice_between() {
    awk -v s="$2" -v e="$3" '
        index($0, s) { inside = 1 }
        inside && seen && index($0, e) { inside = 0 }
        inside { print; seen = 1 }
    ' "$1"
}

# ===========================================================================
# Guards
# ===========================================================================

guards_stop_sequence_shared() {
    local planning drift stop
    planning="$(cat "$WF/planning.md")"
    drift="$(cat "$WF/remote-drift-check.md")"
    stop="$(cat "$WF/plan-approved-stop.md")"

    # 1. planning.md delegates instead of inlining. Scope the "no inline
    #    revert" claim to the checkpoint branch: planning.md legitimately
    #    reverts to Ready elsewhere (child-task creation, risk-mitigation stop).
    local planning_stop
    planning_stop="$(slice_between "$WF/planning.md" 'If "Approve and stop here":' 'If "Abort"')"
    assert_contains "planning-references-stop-sequence" \
        'plan-approved-stop.md' "$planning_stop"
    assert_not_contains "planning-no-inline-revert" \
        '--status Ready --assigned-to ""' "$planning_stop"
    # The old inline copy is what dropped the recording; planning.md must no
    # longer carry its own record_gates-guarded plan_approved call either.
    assert_not_contains "planning-no-inline-gate-recording" \
        'gate_name=plan_approved' "$planning"

    # The delegating references must stay UNGUARDED: plan-approved-stop.md owns
    # the record_gates guard once, on both branches' behalf. Adding a second
    # guard at either reference is the plausible maintainer mistake here — it
    # would look harmless and would silently re-fork the two branches.
    assert_not_contains "planning-delegation-is-unguarded" \
        'record_gates' "$planning"
    assert_not_contains "drift-delegation-is-unguarded" \
        'record_gates' "$drift"
    # ...and gate-recording.md must name the real call-site files, so nobody
    # goes looking for a guard at a reference that has none.
    local recording
    recording="$(cat "$WF/gate-recording.md")"
    assert_contains "gate-recording-names-stop-sequence-callsite" \
        '`plan-approved-stop.md` — the deferred `plan_approved`' "$recording"
    assert_contains "gate-recording-says-delegators-are-unguarded" \
        'do NOT call this procedure and must' "$recording"

    # 2. remote-drift-check.md delegates to the SAME procedure.
    assert_contains "drift-references-stop-sequence" \
        'plan-approved-stop.md' "$drift"
    assert_not_contains "drift-no-inline-revert" \
        '--status Ready --assigned-to ""' "$drift"
    # It must pass a distinguishable stop_reason so the ledger records why.
    assert_contains "drift-passes-stop-reason" 'stop_reason=drift' "$drift"
    assert_contains "planning-passes-stop-reason" 'stop_reason=deferred' "$planning"

    # 3. The shared file carries the once-only recording and the revert.
    assert_contains "stop-sequence-has-recorded-pass-guard" \
        'aitask_gate.sh recorded-pass <task_id> plan_approved' "$stop"
    assert_contains "stop-sequence-records-plan-approved" \
        'gate_name=plan_approved' "$stop"
    assert_contains "stop-sequence-reverts-to-ready" \
        '--status Ready --assigned-to ""' "$stop"
    # Defect 3: the recording must NOT be described as a resume signal.
    assert_contains "stop-sequence-audit-not-routing" \
        'not a routing signal' "$stop"
    assert_not_contains "stop-sequence-no-resume-signal-claim" \
        'this is the resume signal' "$stop"
    assert_not_contains "planning-no-resume-signal-claim" \
        'this is the resume signal' "$planning"
}

guards_reentry_routing() {
    local skill
    skill="$(cat "$WF/SKILL.md")"

    # 4a. Branch resolution comes from the plan header, validated, fail-closed.
    assert_contains "reentry-parses-output-branch-header" \
        "output_branch=\$(sed -n 's/^Output branch: //p'" "$skill"
    assert_contains "reentry-parses-base-branch-header" \
        "base_branch=\$(sed -n 's/^Base branch: //p'" "$skill"
    assert_contains "reentry-validates-ref-format" \
        'git check-ref-format --branch' "$skill"
    assert_contains "reentry-fails-closed-on-unsafe-ref" \
        'UNSAFE_BRANCH' "$skill"
    # Never resolve either branch from the profile — a resumed session may run
    # under a different one (the same rule Step 9 states). Asserted positively
    # and scoped to the branch-resolution step: SKILL.md mentions
    # `profile.output_branch` legitimately in Step 5 and Step 9, so a whole-file
    # "must not contain" would be false rather than protective.
    local reentry_branches
    reentry_branches="$(slice_between "$WF/SKILL.md" \
        "- **Resolve the plan's branches:" '- **Environment setup')"
    assert_contains "reentry-forbids-profile-branch-resolution" \
        'never from `profile.base_branch` / `profile.output_branch`' "$reentry_branches"
    assert_contains "reentry-forbids-base-fallback-for-output" \
        'Never fall back to `Base branch:` for the output branch' "$reentry_branches"

    # 4b. Per-route remote checks (Defect 2).
    assert_contains "reentry-implement-runs-drift-check" \
        'Remote drift check (re-entry).' "$skill"
    assert_contains "reentry-postimpl-runs-merge-sync" \
        'Merge-Target Sync Pre-flight Procedure** (see `merge-target-sync.md`)' "$skill"
    # The loop-termination argument is the AC; it must be stated, not implied.
    assert_contains "reentry-documents-loop-termination" \
        'The loop terminates.' "$skill"
    # The POSTIMPL exemption must rest on the true reason (Step 9 never
    # fetches), not on the false "the merge surfaces it".
    assert_contains "reentry-postimpl-states-step9-never-fetches" \
        'Step 9 **never fetches**' "$skill"

    # 4c. Both new procedures are discoverable from the Procedures list.
    assert_contains "skill-lists-stop-sequence-procedure" \
        '**Approved-Plan Stop Sequence** (`plan-approved-stop.md`)' "$skill"
    assert_contains "skill-lists-merge-target-sync-procedure" \
        '**Merge-Target Sync Pre-flight Procedure** (`merge-target-sync.md`)' "$skill"
}

guards_merge_target_sync() {
    local sync
    sync="$(cat "$WF/merge-target-sync.md")"

    assert_contains "sync-uses-unsynced-flag" '--unsynced' "$sync"
    # The sync runs through the merge broker, under the merge mutex; the
    # fast-forward-only rule is enforced (and tested) in the broker's
    # sync-target verb - tests/test_merge_lock_broker.sh cases S2/S3.
    assert_contains "sync-routes-through-broker" \
        'aitask_merge_task.sh sync-target "<task_id>" "$output_branch"' "$sync"
    assert_not_contains "sync-no-raw-checkout-in-shared-root" 'git checkout' "$sync"
    assert_contains "sync-refuses-on-divergence" 'Do **not** rebase, reset, force' "$sync"
    # A POSTIMPL stop must never revert reviewed, committed work to Ready.
    assert_not_contains "sync-never-reverts-task" '--status Ready' "$sync"
}

guards_rendered_zero_footprint() {
    if [[ "$HAVE_JINJA" -ne 1 ]]; then
        echo "(skipping render guards: minijinja not installed in framework venv)"
        return
    fi
    local out p
    for p in default remote; do
        out="$(render "$WF/plan-approved-stop.md" "$p")"
        assert_not_contains "stop-sequence-zero-footprint-$p-procedure" \
            'Gate Recording Procedure' "$out"
        assert_not_contains "stop-sequence-zero-footprint-$p-recorder" \
            'aitask_gate_record.sh' "$out"
        assert_not_contains "stop-sequence-zero-footprint-$p-gatename" \
            'gate_name=plan_approved' "$out"
        assert_contains "stop-sequence-still-reverts-$p" \
            '--status Ready --assigned-to ""' "$out"
    done
    out="$(render "$WF/plan-approved-stop.md" fast)"
    assert_contains "stop-sequence-records-under-fast" 'gate_name=plan_approved' "$out"
}


# ---------------------------------------------------------------------------
# The parallel-admission preflight sits AFTER the drift check, at BOTH call
# sites, and on NEITHER the POSTIMPL route (t1569_4).
#
# Order is load-bearing: the drift check can pull the base branch, which changes
# what is in flight, so a preflight that ran first would be reasoning about a
# stale world. Positional, not just present-somewhere -- "the file mentions
# both" is exactly the assertion an inverted wiring would still satisfy.
# ---------------------------------------------------------------------------
guards_parallel_admission_order() {
    local planning skill pa
    planning="$(cat "$WF/planning.md")"
    skill="$(cat "$WF/SKILL.md")"
    pa="$(cat "$WF/parallel-admission.md")"

    # -- the procedure exists and is advisory -------------------------------
    assert_contains "pa-is-advisory" \
        'no verdict ever ends the workflow on its own' "$pa"
    assert_contains "pa-registers-its-stop-reason" \
        'stop_reason=parallel_admission' "$pa"
    assert_contains "pa-stop-reason-is-on-the-clearing-side" \
        '**or `parallel_admission`** (the preflight'"'"'s user-elected "Stop and re-plan")' \
        "$(cat "$WF/plan-approved-stop.md")"

    # -- planning.md: one preflight reference per drift-check reference ------
    local n_drift n_pre
    n_drift="$(grep -c 'Remote Drift Check Procedure' "$WF/planning.md")"
    n_pre="$(grep -c 'Parallel-Admission Preflight Procedure' "$WF/planning.md")"
    assert_eq_trim "pa-planning-covers-every-drift-site" "$n_drift" "$n_pre"

    # -- and each one FOLLOWS its drift-check reference ----------------------
    #
    # BYTE offsets, not line numbers: two of the three call sites put the
    # preflight sentence in the SAME line as the drift-check reference, where a
    # line-number comparison ties and the assertion becomes vacuous. `grep -bo`
    # orders them correctly whether or not they share a line.
    local drift_off pre_off ok i d_i p_i d_next
    mapfile -t drift_off < <(grep -bo 'Remote Drift Check Procedure' "$WF/planning.md" | cut -d: -f1)
    mapfile -t pre_off   < <(grep -bo 'Parallel-Admission Preflight Procedure' "$WF/planning.md" | cut -d: -f1)
    ok=1
    for i in "${!drift_off[@]}"; do
        d_i="${drift_off[$i]}"
        p_i="${pre_off[$i]:-}"
        [[ -n "$p_i" ]] || { ok=0; break; }
        [[ "$p_i" -gt "$d_i" ]] || { ok=0; break; }
        d_next="${drift_off[$((i + 1))]:-99999999}"
        [[ "$p_i" -lt "$d_next" ]] || { ok=0; break; }
    done
    assert_eq_trim "pa-planning-preflight-follows-drift" "1" "$ok"

    # -- SKILL.md IMPLEMENT route: preflight after the re-entry drift check --
    #
    # The POSTIMPL anchor is only the stable prefix of the route line: what the
    # route runs first may be reworded. The label alone would not do, because the
    # environment-setup bullets above use it too.
    local postimpl_anchor='**`POSTIMPL`** → **first run '
    local impl_drift impl_pre postimpl postimpl_line
    local -a postimpl_hits
    impl_drift="$(grep -bo '\*\*Remote drift check (re-entry)\.\*\*' "$WF/SKILL.md" | head -n1 | cut -d: -f1)"
    impl_pre="$(grep -bo '\*\*Parallel-admission preflight (re-entry)\.\*\*' "$WF/SKILL.md" | head -n1 | cut -d: -f1)"
    assert_eq_trim "pa-reentry-implement-has-preflight" "1" \
        "$([[ -n "$impl_pre" ]] && echo 1 || echo 0)"
    assert_eq_trim "pa-reentry-preflight-follows-drift" "1" \
        "$([[ -n "$impl_drift" && -n "$impl_pre" && "$impl_pre" -gt "$impl_drift" ]] && echo 1 || echo 0)"

    # The guards below read text located by the anchor. Without it they would
    # compare empty values, so name the missing anchor and stop here. Hits are
    # occurrences (`<line>:<byte offset>:<match>`), not matching lines.
    POSTIMPL_ANCHOR_OK=0
    mapfile -t postimpl_hits < <(grep -nboF -- "$postimpl_anchor" "$WF/SKILL.md")
    assert_eq_trim "pa-postimpl-route-anchor: SKILL.md has '$postimpl_anchor' exactly once" \
        "1" "${#postimpl_hits[@]}"
    [[ "${#postimpl_hits[@]}" -eq 1 ]] || return 0
    POSTIMPL_ANCHOR_OK=1
    IFS=: read -r postimpl_line postimpl _ <<<"${postimpl_hits[0]}"

    # The preflight comes BEFORE the POSTIMPL route begins, i.e. it is on the
    # IMPLEMENT arm.
    assert_eq_trim "pa-reentry-preflight-is-on-the-implement-arm" "1" \
        "$([[ -n "$impl_pre" && -n "$postimpl" && "$impl_pre" -lt "$postimpl" ]] && echo 1 || echo 0)"

    # -- POSTIMPL carries neither check, and says why ------------------------
    local postimpl_block
    postimpl_block="$(sed -n "${postimpl_line},\$p" "$WF/SKILL.md" | sed -n '1,/^### Step 5/p')"
    assert_contains "pa-postimpl-explains-the-omission" \
        'The **Parallel-Admission Preflight** is omitted here' "$postimpl_block"
    # Case-insensitive: the IMPLEMENT arm says "Then execute the ...".
    assert_not_contains_ci "pa-postimpl-does-not-execute-the-preflight" \
        'execute the **Parallel-Admission Preflight Procedure**' "$postimpl_block"
}

# ---------------------------------------------------------------------------
# remote-drift-check.md handles EVERY outcome the helper can produce, and a run
# that ended without a verdict is never read as a silent one (t2061).
#
# The token list is derived from the helper's own header protocol, so a token
# added there without a parsing rule here fails. Token presence alone cannot
# prove the fallback, though: `AHEAD:<n>` from a helper killed mid-scan is a
# recognised token with no verdict behind it. Hence the focused guards on the
# exit-status capture and the incomplete-run rule.
# ---------------------------------------------------------------------------
guards_drift_protocol_coverage() {
    local helper="$PROJECT_DIR/.aitask-scripts/aitask_remote_drift_check.sh"
    local proc="$WF/remote-drift-check.md"
    local tokens step2 step3 step4 step5 extract_rule incomplete_rule tok

    # Header protocol entries sit at shallow indentation; continuation lines are
    # indented far deeper (and can start with an uppercase word like "NOT").
    tokens="$(awk '/^# Output protocol/ { f = 1; next } /^# Exit code:/ { f = 0 } f' "$helper" \
        | grep -oE '^#[[:space:]]{1,6}[A-Z][A-Z_]+' | awk '{ print $2 }' | sort -u)"
    assert_eq_trim "drift-protocol-tokens-extracted" "yes" \
        "$([[ "$(printf '%s\n' "$tokens" | grep -c .)" -ge 10 ]] && echo yes || echo no)"

    step2="$(slice_between "$proc" '2. **Run the helper' '3. **Parse each run')"
    step3="$(slice_between "$proc" '3. **Parse each run' '4. **AskUserQuestion')"
    step4="$(slice_between "$proc" '4. **AskUserQuestion' '5. **Branches:**')"
    step5="$(slice_between "$proc" '5. **Branches:**' '## Classifying a helper run')"
    # The run classification is a named section, shared with
    # merge-target-sync.md; step 3 must route through it.
    local classify_sec
    classify_sec="$(slice_between "$proc" '## Classifying a helper run' '## Notes')"

    # Backtick-prefixed so `OVERLAP` is not satisfied by `NO_OVERLAP`.
    while IFS= read -r tok; do
        [[ -z "$tok" ]] && continue
        assert_contains "drift-procedure-handles-$tok" "\`$tok" "$step3"
    done <<< "$tokens"

    # Every helper call captures the exit status, so a complete outcome can be
    # told apart from one whose shape merely looks complete: base and output
    # pass, once in the integration-child block and once in the plain blocks.
    assert_eq_trim "drift-procedure-captures-exit-status" "4" \
        "$(printf '%s\n' "$step2" | grep -cF 'echo "DRIFT_RC:$drift_rc"')"
    assert_contains "drift-procedure-ahead-without-verdict-is-incomplete" \
        '`AHEAD:<n>` with no verdict after it' "$classify_sec"
    assert_contains "drift-procedure-step3-classifies-via-shared-section" \
        '**`## Classifying a helper run`**' "$step3"

    extract_rule="$(slice_between "$proc" '- `EXTRACT_FAILED` (exit 3), **on either pass**' '- **Incomplete run')"
    incomplete_rule="$(slice_between "$proc" '- **Incomplete run, on either pass**' '`OVERLAP` means')"
    assert_contains "drift-procedure-extract-failed-prompts" \
        'Proceed to AskUserQuestion below.' "$extract_rule"
    assert_contains "drift-procedure-extract-failed-names-repair" \
        '`ait setup`' "$extract_rule"
    assert_contains "drift-procedure-incomplete-run-prompts" \
        'Proceed to AskUserQuestion below.' "$incomplete_rule"

    # A failed check is not drift: neither its option text nor its stop may
    # tell the user to pull, and the ledger must not record `drift`.
    assert_contains "drift-procedure-failure-option-repairs" \
        'repair the failed check (see above), then re-pick the task' "$step4"
    assert_contains "drift-procedure-failure-stop-reason" \
        'stop_reason=drift_check_failed' "$step5"
    # A missing output branch alongside a failed check on the base pass: the
    # branch's wording must not REPLACE the whole message, or the repair hint
    # for the failed check is lost and the re-pick hits the same failure.
    local missing_rule
    missing_rule="$(slice_between "$proc" 'If the output pass reported `LOCAL_BRANCH_MISSING`, the `closing_message`' '- **"Continue anyway":**')"
    assert_contains "drift-procedure-missing-branch-keeps-repair" \
        'keep any failed-check repair guidance from the other pass, and the re-pick command' "$missing_rule"
}

run_all_guards() {
    guards_drift_protocol_coverage
    guards_stop_sequence_shared
    guards_reentry_routing
    guards_merge_target_sync
    guards_rendered_zero_footprint
    guards_parallel_admission_order
}

# ===========================================================================
# Child mode: guards only (the negative-control subject)
# ===========================================================================

if [[ -n "${AIT_NEGCTRL_CHILD:-}" ]]; then
    run_all_guards
    if [[ "$FAIL" -gt 0 ]]; then exit 1; fi
    exit 0
fi

# ===========================================================================
# Parent mode: guards, then negative controls
# ===========================================================================

echo "=== Guards ==="
run_all_guards

# --- negative-control machinery --------------------------------------------

PENDING_FILE=""
PENDING_INVERSE=""

# Literal-ish substitution via sed into a temp file, then written back through
# the SAME inode (`cat >`), so file mode and any open handles survive.
_sed_swap() {
    local f="$1" expr="$2" tmp
    tmp="$(mktemp "${TMPDIR:-/tmp}/ait_negctrl_XXXXXX")"
    if sed "$expr" "$f" > "$tmp"; then
        cat "$tmp" > "$f"
    fi
    rm -f "$tmp"
}

restore_pending() {
    if [[ -n "$PENDING_FILE" ]]; then
        _sed_swap "$PENDING_FILE" "$PENDING_INVERSE"
        PENDING_FILE=""
        PENDING_INVERSE=""
    fi
}
trap restore_pending EXIT

# mutation_problem <file> <break-expr> <restore-expr>
#
# Print why the mutation must not be applied to <file>, or nothing when it is
# safe. Reads only. The restore expression rewrites every match it finds, so it
# is safe only when break-then-restore reproduces the file: a marker that was
# already there (an interrupted or overlapping run) would be rewritten as well.
# "The marker is absent" would be the wrong test, because a restore expression
# may legitimately match text of the clean file.
mutation_problem() {
    local file="$1" break_expr="$2" restore_expr="$3" broken back
    broken="$(mktemp "${TMPDIR:-/tmp}/ait_negctrl_XXXXXX")"
    back="$(mktemp "${TMPDIR:-/tmp}/ait_negctrl_XXXXXX")"
    if ! sed "$break_expr" "$file" > "$broken" || ! sed "$restore_expr" "$broken" > "$back"; then
        echo "its sed expressions failed"
    elif cmp -s "$file" "$broken"; then
        echo "its break expression matches nothing"
    elif ! cmp -s "$file" "$back"; then
        echo "restoring would not reproduce the file (mutation marker left by another run?)"
    fi
    rm -f "$broken" "$back"
}

# negctrl <expected-guard-id> <file> <break-expr> <restore-expr>
negctrl() {
    local guard_id="$1" file="$2" break_expr="$3" restore_expr="$4"
    local out rc problem

    problem="$(mutation_problem "$file" "$break_expr" "$restore_expr")"
    if [[ -n "$problem" ]]; then
        TOTAL=$((TOTAL + 1))
        FAIL=$((FAIL + 1))
        echo "NEGCTRL FAIL: '$guard_id' not run, $file left untouched: $problem"
        return
    fi

    PENDING_FILE="$file"
    PENDING_INVERSE="$restore_expr"
    _sed_swap "$file" "$break_expr"

    out="$(AIT_NEGCTRL_CHILD=1 bash "$0" 2>&1)"; rc=$?

    restore_pending

    TOTAL=$((TOTAL + 1))
    if [[ "$rc" -eq 0 ]]; then
        FAIL=$((FAIL + 1))
        echo "NEGCTRL FAIL: breaking '$guard_id' did not fail the suite (exit 0)"
    elif ! printf '%s' "$out" | grep -qF "FAIL: $guard_id"; then
        FAIL=$((FAIL + 1))
        echo "NEGCTRL FAIL: suite failed, but not on '$guard_id' (wrong reason)"
        printf '%s\n' "$out" | grep -E '^(FAIL|NEGCTRL FAIL):' | head -5
    else
        PASS=$((PASS + 1))
    fi
}

echo "=== Negative controls (each must fail the suite, for the right reason) ==="

negctrl "drift-procedure-handles-EXTRACT_FAILED" "$WF/remote-drift-check.md" \
    's|`EXTRACT_FAILED|`EXTRACT_BROKEN|g' \
    's|`EXTRACT_BROKEN|`EXTRACT_FAILED|g'

negctrl "drift-procedure-captures-exit-status" "$WF/remote-drift-check.md" \
    's|echo "DRIFT_RC:\$drift_rc"|echo "DRIFT_BROKEN"|' \
    's|echo "DRIFT_BROKEN"|echo "DRIFT_RC:$drift_rc"|'

negctrl "drift-procedure-ahead-without-verdict-is-incomplete" "$WF/remote-drift-check.md" \
    's|`AHEAD:<n>` with no verdict after it|`AHEAD:<n>` BROKEN-NEGCTRL|' \
    's|`AHEAD:<n>` BROKEN-NEGCTRL|`AHEAD:<n>` with no verdict after it|'

negctrl "drift-procedure-failure-stop-reason" "$WF/remote-drift-check.md" \
    's|stop_reason=drift_check_failed|stop_reason=drift_BROKEN|g' \
    's|stop_reason=drift_BROKEN|stop_reason=drift_check_failed|g'

negctrl "drift-procedure-missing-branch-keeps-repair" "$WF/remote-drift-check.md" \
    's|keep any failed-check repair guidance from the other pass|say only that|' \
    's|say only that|keep any failed-check repair guidance from the other pass|'

negctrl "planning-references-stop-sequence" "$WF/planning.md" \
    's|plan-approved-stop\.md|plan-approved-stop-BROKEN.md|g' \
    's|plan-approved-stop-BROKEN\.md|plan-approved-stop.md|g'

negctrl "drift-references-stop-sequence" "$WF/remote-drift-check.md" \
    's|plan-approved-stop\.md|plan-approved-stop-BROKEN.md|g' \
    's|plan-approved-stop-BROKEN\.md|plan-approved-stop.md|g'

negctrl "planning-delegation-is-unguarded" "$WF/planning.md" \
    's|^If "Approve and stop here":$|If "Approve and stop here":\n{% if profile.record_gates is defined and profile.record_gates %}|' \
    '/^{% if profile.record_gates is defined and profile.record_gates %}$/d'

negctrl "gate-recording-says-delegators-are-unguarded" "$WF/gate-recording.md" \
    's|do NOT call this procedure and must|call this procedure and must|' \
    's|^\*\*`planning.md` and `remote-drift-check.md` call this procedure and must|**`planning.md` and `remote-drift-check.md` do NOT call this procedure and must|'

negctrl "stop-sequence-has-recorded-pass-guard" "$WF/plan-approved-stop.md" \
    's|aitask_gate\.sh recorded-pass|aitask_gate.sh recorded-pass-BROKEN|g' \
    's|aitask_gate\.sh recorded-pass-BROKEN|aitask_gate.sh recorded-pass|g'

negctrl "stop-sequence-audit-not-routing" "$WF/plan-approved-stop.md" \
    's|not a routing signal|not a BROKEN signal|g' \
    's|not a BROKEN signal|not a routing signal|g'

negctrl "reentry-forbids-profile-branch-resolution" "$WF/SKILL.md" \
    's|never from `profile.base_branch` / `profile.output_branch`|from the active profile|' \
    's|from the active profile|never from `profile.base_branch` / `profile.output_branch`|'

negctrl "reentry-fails-closed-on-unsafe-ref" "$WF/SKILL.md" \
    's|UNSAFE_BRANCH|SAFE_BRANCH_BROKEN|g' \
    's|SAFE_BRANCH_BROKEN|UNSAFE_BRANCH|g'

negctrl "reentry-implement-runs-drift-check" "$WF/SKILL.md" \
    's|Remote drift check (re-entry)\.|Remote drift check BROKEN.|g' \
    's|Remote drift check BROKEN\.|Remote drift check (re-entry).|g'

negctrl "reentry-postimpl-runs-merge-sync" "$WF/SKILL.md" \
    's|merge-target-sync\.md|merge-target-sync-BROKEN.md|g' \
    's|merge-target-sync-BROKEN\.md|merge-target-sync.md|g'

negctrl "reentry-postimpl-states-step9-never-fetches" "$WF/SKILL.md" \
    's|Step 9 \*\*never fetches\*\*|Step 9 **sometimes fetches**|g' \
    's|Step 9 \*\*sometimes fetches\*\*|Step 9 **never fetches**|g'

negctrl "pa-planning-preflight-follows-drift" "$WF/planning.md" \
    's|Then execute the \*\*Parallel-Admission Preflight Procedure\*\* (see `parallel-admission.md`) with `task_id`, `task_num`, `plan_file` and `active_profile`. It never ends the workflow on its own; if the \*\*user\*\* chose to stop or abort there, do NOT proceed to Step 7. Otherwise, skip the interactive|Otherwise, skip the interactive|' \
    's|Otherwise, skip the interactive|Then execute the **Parallel-Admission Preflight Procedure** (see `parallel-admission.md`) with `task_id`, `task_num`, `plan_file` and `active_profile`. It never ends the workflow on its own; if the **user** chose to stop or abort there, do NOT proceed to Step 7. Otherwise, skip the interactive|'

negctrl "pa-reentry-preflight-follows-drift" "$WF/SKILL.md" \
    's|\*\*Parallel-admission preflight (re-entry)\.\*\*|**Parallel-admission preflight BROKEN.**|g' \
    's|\*\*Parallel-admission preflight BROKEN\.\*\*|**Parallel-admission preflight (re-entry).**|g'

negctrl "pa-is-advisory" "$WF/parallel-admission.md" \
    's|no verdict ever ends the workflow on its own|a CONFLICT stops the workflow|' \
    's|a CONFLICT stops the workflow|no verdict ever ends the workflow on its own|'

# These three need the baseline anchor. Without it the guards already failed by
# name above, and these would only add wrong-reason reports.
if [[ "$POSTIMPL_ANCHOR_OK" -eq 1 ]]; then
    negctrl "pa-postimpl-explains-the-omission" "$WF/SKILL.md" \
        's|The \*\*Parallel-Admission Preflight\*\* is omitted here|The preflight is BROKEN here|' \
        's|The preflight is BROKEN here|The **Parallel-Admission Preflight** is omitted here|'

    negctrl "pa-postimpl-route-anchor" "$WF/SKILL.md" \
        's|\*\*`POSTIMPL`\*\* → \*\*first run |**`POSTIMPL`** → **BROKEN run |' \
        's|\*\*`POSTIMPL`\*\* → \*\*BROKEN run |**`POSTIMPL`** → **first run |'

    # The IMPLEMENT arm's own sentence, copied to the end of the POSTIMPL route.
    # The original and the omission sentence both stay, so only this guard can
    # notice.
    negctrl "pa-postimpl-does-not-execute-the-preflight" "$WF/SKILL.md" \
        's|^### Step 5: Environment and Branch Setup$|BROKEN-NEGCTRL: Then execute the **Parallel-Admission Preflight Procedure**\n&|' \
        '/^BROKEN-NEGCTRL: Then execute the \*\*Parallel-Admission Preflight Procedure\*\*$/d'
else
    echo "(skipping the POSTIMPL negative controls: the route anchor is missing or repeated)"
fi

negctrl "sync-routes-through-broker" "$WF/merge-target-sync.md" \
    's|aitask_merge_task.sh sync-target|aitask_merge_task.sh sync-BROKEN|g' \
    's|aitask_merge_task.sh sync-BROKEN|aitask_merge_task.sh sync-target|g'

# Insert a single whole line and delete that same whole line — an exact
# inverse. A blank-out inverse (s|…||) would leave a stray empty line behind.
negctrl "sync-never-reverts-task" "$WF/merge-target-sync.md" \
    's|^## Notes$|BROKEN-NEGCTRL: --status Ready --assigned-to ""\n## Notes|' \
    '/^BROKEN-NEGCTRL: --status Ready --assigned-to ""$/d'

if [[ "$HAVE_JINJA" -eq 1 ]]; then
    # Removing the record_gates guard would leak the recording into `default`.
    negctrl "stop-sequence-zero-footprint-default-gatename" "$WF/plan-approved-stop.md" \
        's|{% if profile.record_gates is defined and profile.record_gates %}|{% if true %}|' \
        's|{% if true %}|{% if profile.record_gates is defined and profile.record_gates %}|'
fi

echo ""
echo "========================="
echo "Results: $PASS/$TOTAL passed, $FAIL failed"
if [[ "$FAIL" -gt 0 ]]; then
    exit 1
else
    echo "All tests PASSED"
fi
