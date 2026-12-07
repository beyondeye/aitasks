#!/usr/bin/env bash
# test_doc_review_step8_contract.sh - static contract test for the Step 8
# documentation review wiring (t2369).
#
# The behaviour of the review record itself is tested by running the helper
# (tests/test_doc_review_record.sh). This file pins the INSTRUCTIONS that make an
# agent call it at the right moments, in three files:
#
#   W_*  .claude/skills/task-workflow/SKILL.md, Step 8 - the review round runs
#        before the approval prompt; "Commit changes" starts with the commit
#        check; the code commit is the guarded form (guard -> git add ->
#        git commit inside one `if`, with the `else` branch that keeps the
#        failure); a failed guard commits neither code nor plan; the human
#        approval prompt and its three options are unchanged.
#   P_*  .claude/skills/task-workflow/doc-review.md - the procedure: attributed
#        set, frozen guide, claim check scoped to the task's changes, deletion
#        outcome, no open finding, both feedback paths, the commit check, both
#        guarded commit forms and what each receipt outcome means. The
#        `stamp` / `stamp-claims` blocks show `--basis` as optional and
#        repeatable, `[--basis <sha>:<file>]...`, matching the helper's one
#        value per flag (t2452).
#   M_*  .agents/skills/codex_tool_mapping.md - attended Codex commits through
#        `commit-approved` behind the same guard, keeps that helper's own
#        success and refusal handling, and delegates the guard-failure case to
#        the procedure instead of restating it.
#
# The rendered `fast` golden is checked for the same guarded block, so the
# command shape tests/test_doc_review_record.sh executes and the one an agent
# reads cannot drift apart unnoticed.
#
# The review is opt-in per execution profile (`doc_review`, t2388): SKILL.md is
# a template whose Step 8 holds both the reviewed form and the plain one, so the
# W_* checks read a RENDER of it under a profile that turns the review on (the
# shipped `fast`), never the raw template. O_* checks read renders under the two
# ways of having it off — the key absent (`default`) and `doc_review: false` —
# and pin what the plain form must still keep: the commit-then-plan order, and
# a retry that re-asks for approval when the fix changes the approved change set.
#
# Controls: every check is shown able to fail - against a missing file, and
# the load-bearing ones against a targeted mutant of the real text.
#
# Run: bash tests/test_doc_review_step8_contract.sh
# shellcheck disable=SC2016  # needles are literal markdown (backticks, $rc)
# shellcheck disable=SC1003  # needles end in a literal backslash (line continuations)
set -u
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd
. "$PROJECT_DIR/tests/lib/asserts.sh"
. "$PROJECT_DIR/tests/lib/fixture_root.sh"

PASS=0; FAIL=0; TOTAL=0
CLEANUP_DIRS=()
cleanup() { local d; for d in "${CLEANUP_DIRS[@]+"${CLEANUP_DIRS[@]}"}"; do rm -rf "$d"; done; }
trap cleanup EXIT

# shellcheck source=.aitask-scripts/lib/python_resolve.sh
source "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh"
PYTHON="$(require_ait_python)"
if ! "$PYTHON" -c 'import minijinja' 2>/dev/null; then
    echo "SKIP: minijinja not installed in framework venv ($PYTHON). Run 'ait setup' first."
    exit 0
fi
RENDER_PY="$PROJECT_DIR/.aitask-scripts/lib/skill_template.py"
PROFILE_ON="$PROJECT_DIR/aitasks/metadata/profiles/fast.yaml"
PROFILE_ABSENT="$PROJECT_DIR/aitasks/metadata/profiles/default.yaml"

SKILL="$PROJECT_DIR/.claude/skills/task-workflow/SKILL.md"
GOLDEN="$PROJECT_DIR/tests/golden/procs/task-workflow/SKILL-fast.md"
PROC="$PROJECT_DIR/.claude/skills/task-workflow/doc-review.md"
MAP="$PROJECT_DIR/.agents/skills/codex_tool_mapping.md"

# flat - collapse all whitespace runs, so a needle survives re-wrapped prose.
flat() { tr '\n' ' ' | tr -s ' '; }
# has <text> <needle> - fixed-string containment after flattening both.
has() { grep -qF -- "$(printf '%s' "$2" | flat)" < <(printf '%s' "$1" | flat); }
all_of() { local t="$1" n; shift; for n in "$@"; do has "$t" "$n" || { echo 0; return; }; done; echo 1; }
out_check() { if [[ "$2" == 1 ]]; then echo "CHECK:$1:ok"; else echo "CHECK:$1:fail"; fi; }
# between <file> <start-regex> <end-regex> - lines from the first start match up
# to (not including) the next end match.
between() { awk -v s="$2" -v e="$3" 'f && $0 ~ e { exit } !f && $0 ~ s { f = 1 } f { print }' "$1" 2>/dev/null; }
# lnum <text> <fixed needle> - first line number containing it, or empty.
lnum() { printf '%s\n' "$1" | grep -nF -- "$2" | head -n1 | cut -d: -f1; }
# block_with <text> <fixed marker> - the first fenced code block containing it.
block_with() {
    printf '%s\n' "$1" | awk -v m="$2" '
        /^[[:space:]]*```/ { if (inb) { if (index(buf, m)) { printf "%s", buf; exit } inb = 0; buf = "" } else { inb = 1; buf = "" } next }
        inb { buf = buf $0 "\n" }'
}
# ordered <text> <needle>... - 1 when every needle is present and their first
# lines are strictly ascending.
ordered() {
    local t="$1" prev=0 l n; shift
    for n in "$@"; do
        l="$(lnum "$t" "$n")"
        if [[ -z "$l" ]] || (( l <= prev )); then echo 0; return; fi
        prev="$l"
    done
    echo 1
}
# guarded_block_ok <block> <commit needle> - the shared shape of both guarded
# commit forms: the guard opens the `if`, the commit comes after it, and an
# `else` branch prints the marker and exits with the guard's own status.
guarded_block_ok() {
    local b="$1"
    [[ -n "$b" ]] || { echo 0; return; }
    [[ "$(printf '%s\n' "$b" | sed -n '1p' | sed 's/^[[:space:]]*//')" == 'if ./.aitask-scripts/aitask_doc_review.sh guard <task_id> \' ]] || { echo 0; return; }
    [[ "$(printf '%s\n' "$b" | sed '/^[[:space:]]*$/d' | tail -n1 | sed 's/^[[:space:]]*//')" == 'fi' ]] || { echo 0; return; }
    ordered "$b" 'aitask_doc_review.sh guard <task_id>' '--committing ' '--committing-deleted ' '; then' "$2" 'else' 'rc=$?' 'echo "DOC_GUARD_FAILED:$rc"' 'exit "$rc"'
}

# --------------------------------------------------------------------------
check_step8() {   # <skill file>
    local f="$1" s8 commit need blk lcons lattr1 lattr2 lblk
    s8="$(between "$f" '^### Step 8: User Review and Approval' '^### Step 8b: ')"
    commit="$(printf '%s\n' "$s8" | awk '/^- \*\*If "Commit changes":\*\*/ { f = 1 } /^- \*\*If "Need more changes":\*\*/ { f = 0 } f')"
    need="$(printf '%s\n' "$s8" | awk '/^- \*\*If "Need more changes":\*\*/ { f = 1 } /^- \*\*If "Abort":\*\*/ { f = 0 } f')"

    out_check W_round_before_prompt "$(ordered "$s8" '(see `doc-review.md`) section **`## Review round`**' '- **Ask for user approval using `AskUserQuestion`:**')"
    out_check W_round_every_pass "$(all_of "$s8" 'It runs before the first approval prompt and again after every "Need more changes" round' 'A task that changed no documentation gets no block and no extra prompt')"
    out_check W_prompt_carries_summary "$(all_of "$s8" '**at the start of the question text**' 'each unresolved finding with its disposition')"
    out_check W_human_approval_unchanged "$(all_of "$s8" '**⚠️ NON-SKIPPABLE — Auto mode and execution profiles do NOT bypass this review.**' '- "Commit changes" (description: "Changes reviewed and tested, ready to commit")' '- "Need more changes" (description: "Adjustments needed before committing")' '- "Abort task" (description: "Discard changes and revert task status")' 'The ONLY green light to commit is the user explicitly selecting "Commit changes"')"

    # The commit check is the FIRST sub-step of the Commit branch.
    local first
    first="$(printf '%s\n' "$commit" | sed -n '2p')"
    if [[ "$first" == '  - **Documentation commit check (first, before anything is written):**'* ]] \
        && has "$commit" '(see `doc-review.md`) section **`## Commit check`**' \
        && has "$commit" '**commit nothing**' \
        && has "$commit" 'you return to the top of Step 8 and issue the approval prompt again'; then
        out_check W_commit_check_first 1
    else
        out_check W_commit_check_first 0
    fi

    blk="$(block_with "$commit" 'git commit -F -')"
    out_check W_code_commit_is_guarded "$(guarded_block_ok "$blk" 'git commit -F - -- <changed_code_files>')"
    out_check W_git_add_between_guard_and_commit "$(ordered "$blk" 'aitask_doc_review.sh guard' 'git add -- <changed_code_files_git_does_not_track_yet> &&' 'git commit -F - -- <changed_code_files>')"
    # No unguarded code commit anywhere in Step 8: exactly one `git commit -F -`,
    # and it is the one inside the guarded block.
    if [[ "$(printf '%s\n' "$s8" | grep -cF -- 'git commit -F -')" == "1" \
        && "$(printf '%s\n' "$blk" | grep -cF -- 'git commit -F -')" == "1" ]]; then
        out_check W_no_unguarded_commit 1
    else
        out_check W_no_unguarded_commit 0
    fi
    # ... and it runs after the plan consolidation and both attribution steps.
    lcons="$(lnum "$commit" '- **Consolidate the plan file** before committing:')"
    lattr1="$(lnum "$commit" '- **Contributor attribution:**')"
    lattr2="$(lnum "$commit" '- **Code-agent attribution:**')"
    lblk="$(lnum "$commit" 'if ./.aitask-scripts/aitask_doc_review.sh guard <task_id>')"
    if [[ -n "$lcons" && -n "$lattr1" && -n "$lattr2" && -n "$lblk" ]] \
        && (( lcons < lblk && lattr1 < lblk && lattr2 < lblk )) \
        && has "$commit" '(see `doc-review.md`) section **`## Final commit guard`**'; then
        out_check W_guard_after_plan_and_attribution 1
    else
        out_check W_guard_after_plan_and_attribution 0
    fi
    out_check W_commit_happened_rule "$(all_of "$commit" "The commit happened only when the command's exit status is 0, its output has \`GUARD:clean\`, and it has git's \`[<branch> <sha>]\` line." 'no `GUARD:clean` line at all')"
    out_check W_failed_guard_no_code_no_plan "$(all_of "$commit" '**no code commit was made — and the plan file commit below is not run either**' 'return to the top of Step 8, issue the approval prompt again' 'never after a failed guard' 'a bare `if …; then …; fi` returns 0 on a failed guard')"
    out_check W_commit_approved_pointer "$(all_of "$commit" '`./.aitask-scripts/aitask_gate.sh commit-approved` instead of `git commit` uses item 5 of that section')"
    out_check W_feedback_rules_referenced "$(all_of "$need" '(see `doc-review.md`) section **`## Applying feedback to documentation`**' 'concerns forwarded from a shadow agent and for feedback typed here alike' '- **Concern resolutions:**')"
    out_check W_evidence_outlives_record "$(all_of "$commit" '- **Documentation review:**' 'this line is the durable copy')"
}

# basis_ok <round> - both stamp blocks show `--basis` as zero-or-more, one value
# per flag: each holds `[--basis <sha>:<file>]...`, and no `--basis` is left once
# those bracketed occurrences are removed (that rejects the one-flag-many-values
# form and a mandatory-first `--basis X [--basis X]...`). The prose must say how
# to build the value from `digest` and when to leave the flag out (t2452).
basis_ok() {
    local round="$1" marker blk
    for marker in 'aitask_doc_review.sh stamp <task_id>' 'aitask_doc_review.sh stamp-claims <task_id>'; do
        blk="$(block_with "$round" "$marker")"
        has "$blk" '[--basis <sha>:<file>]...' || { echo 0; return; }
        if printf '%s' "${blk//\[--basis <sha>:<file>\]/}" | grep -qF -- '--basis'; then echo 0; return; fi
    done
    all_of "$round" 'one flag per value' 'joined with a colon (`<sha>:<file>`)' 'Never pass the `SHA:` line itself' 'Leave it out when no claim rests on an implementation file' 'Give `digest` each implementation file as a path relative to the repository root'
}

# --------------------------------------------------------------------------
check_proc() {   # <doc-review.md>
    local f="$1" body round fb cc fg gitblk cdxblk
    body="$(cat "$f" 2>/dev/null)"
    round="$(between "$f" '^## Review round' '^## Applying feedback to documentation')"
    fb="$(between "$f" '^## Applying feedback to documentation' '^## Commit check')"
    cc="$(between "$f" '^## Commit check' '^## Final commit guard')"
    fg="$(between "$f" '^## Final commit guard' '^## Notes')"

    out_check P_four_sections "$(ordered "$(printf '%s\n' "$body" | grep -E '^## ')" '## Task-owned documentation set' '## Review round' '## Applying feedback to documentation' '## Commit check' '## Final commit guard')"
    out_check P_set_is_attributed "$(all_of "$body" './.aitask-scripts/aitask_change_surface.sh list <task_id>' 'Do **not** hand-roll this with `git diff` or `git status`' '`OTHER:` paths never are' 'It says **nothing about what happened to the path since that commit**' 'A clean `git status` does not settle it either' './.aitask-scripts/aitask_doc_review.sh since-task-commit <task_id> -- <page>...' '**everything after it is yours to account for exactly like a `TASK:` path below**' '`SINCE:unknown|…` is not "same"' '`TASK:` is a declared signal, not a proven one' 'is **not** reviewed or edited on that signal alone' 'under the documentation roots **the guide names**' '**stays in the set**')"
    out_check P_guide_error_is_not_none "$(all_of "$body" '`GUIDE:error|<reason>` → the documentation could not be checked, which is never the same as "there is none"' 'The `## Commit check` will refuse the commit while the error stands' 'never a second resolution')"
    out_check P_begin_opens_review_and_deletion_rounds "$(all_of "$round" '**Open the round with `begin` exactly when at least one page needs a full review or a deletion outcome**' './.aitask-scripts/aitask_doc_review.sh begin <task_id>' '**read the guide from `GUIDE_COPY`, never from its live path**' 'A round whose only work is `claims_pending` pages or dispositions runs no `begin`')"
    out_check P_full_review_through_frozen_procedure "$(all_of "$round" '**through the frozen copy `begin` printed as `PROCEDURE_COPY`**' '--caller audit --evidence <task_id> --review-key <k> --budget <BUDGET_LEFT>')"
    out_check P_claim_check_scoped_to_task "$(all_of "$round" '**this task introduced or changed** and no others' 'A claim found wrong is **corrected or dropped with the reason**' 'never recorded as a finding to defer' 'take its hash **before** verifying')"
    out_check P_claims_pending_without_key "$(all_of "$round" 'aitask_doc_review.sh stamp-claims <task_id> \ --claims <ok|findings:N> [--basis <sha>:<file>]... \ [--claim-findings-file <file>] -- <page>' 'is accepted only with exactly `<n>` entries there' '`stamp-claims` takes no key and needs no `begin`' 'works in a session that never saw the original review')"
    out_check P_basis_optional_repeatable "$(basis_ok "$round")"
    out_check P_deletion_outcome "$(all_of "$round" './.aitask-scripts/aitask_doc_review.sh prior <task_id> -- <page>' '`PRIOR:commit_parent|<sha>^:<path>`' 'aitask_doc_review.sh stamp-deleted <task_id> \ --review-key <k> --prior <PRIOR_SPEC> --facts-file <file> -- <page>' 'it is never silently deleted' 'names the **content** you read')"
    out_check P_gate_result_reused_only_when_identical "$(all_of "$round" 'byte-identical to the text the gate' 'An old gate pass is never evidence by itself')"
    out_check P_no_finding_stays_open "$(all_of "$round" '**No finding may stay `open`.**' './.aitask-scripts/aitask_doc_review.sh dispose <task_id>' 'It must end `SET:current` (or `SET:empty`) with `OPEN_FINDINGS:0`' '--mark-presented')"
    out_check P_refusals_not_worked_around "$(all_of "$round" '`STAMP_REFUSED:` is never worked around' 'Start the round again from `begin`')"
    out_check P_both_feedback_paths "$(all_of "$fb" 'concerns forwarded from a shadow agent and to feedback the user typed' '**Each item is a finding to investigate, not text to transcribe.**' '**Verify its factual claims against the implementation before editing anything.**' '**Wording offered in the item is advisory**' '**A confirmed fix goes on the page that owns that kind of detail**' 'Reference detail does not land in a how-to')"
    out_check P_four_resolutions "$(all_of "$fb" 'fixed (and where), already addressed (with the evidence), incorrect (with the evidence), or deferred (with its disposition)')"
    out_check P_feedback_revisits_claims "$(all_of "$fb" '**When the feedback changes the implementation, revisit what the task documented about it.**' '`claims_pending`')"
    out_check P_commit_check "$(all_of "$cc" 'aitask_doc_review.sh status <task_id> --against-presented -- <set>...' '`SCOPE:same`' '**commits nothing**' 'return to the top of Step 8 so the approval prompt is issued again')"

    gitblk="$(block_with "$fg" 'git commit -F -')"
    out_check P_git_block_guarded "$(guarded_block_ok "$gitblk" 'git commit -F - -- <changed_code_files>')"
    out_check P_git_paths_split_present_deleted "$(all_of "$fg" 'has its **content** committed → `--committing <page>`' 'has its **removal** committed → `--committing-deleted <page>`')"
    out_check P_commit_happened_rule "$(all_of "$fg" "**The commit happened only when all three hold:** the command's exit status is 0, its output has \`GUARD:clean\`, and it has git's \`[<branch> <sha>]\` line." '**there is no code commit, and the plan-file commit that follows is not run either.**' 'it is never worked around by committing unguarded' '**The `else` branch is load-bearing:**')"

    cdxblk="$(block_with "$fg" 'aitask_gate.sh commit-approved <task_id>')"
    out_check P_commit_approved_block_guarded "$(guarded_block_ok "$cdxblk" './.aitask-scripts/aitask_gate.sh commit-approved <task_id> \')"
    out_check P_commit_approved_block_has_receipt "$(all_of "$cdxblk" '--receipt <session_id>:<receipt_id> \' "--committing <doc page among the review question's artifacts>..." '--committing-deleted <doc page among its deleted paths>...')"
    # Only `applied` is exempt; `prepared` is guarded like `none`.
    local row_applied row_prepared
    row_applied="$(printf '%s\n' "$fg" | grep -F -- '| `applied\|<commit>` |')"
    row_prepared="$(printf '%s\n' "$fg" | grep -F -- '| `prepared\|<commit>` |')"
    if has "$row_applied" '`GUARD:clean\|existing_commit`' && has "$row_prepared" 'evaluates normally' \
        && ! has "$row_prepared" 'existing_commit'; then
        out_check P_only_applied_is_exempt 1
    else
        out_check P_only_applied_is_exempt 0
    fi
    out_check P_commit_approved_outcomes "$(all_of "$fg" '`COMMIT:committed|<commit>`' '`COMMIT:duplicate|<commit>`' '`COMMIT:committed_index_not_refreshed|<commit>`' '**`COMMIT_REFUSED:<reason>` (exit status 3, and no `DOC_GUARD_FAILED:` line)**' 'Its existing handling is unchanged')"
    out_check P_guard_failure_per_outcome "$(all_of "$fg" '**Do not conclude from that alone that the receipt is unclaimed or that no commit exists**' '`none` → nothing was committed for this receipt.' '`prepared|<commit>` → the receipt is claimed and its commit never landed.' '`unknown|<reason>`, or no `RECEIPT_OUTCOME:` line at all' '**Before asking the user anything**' './.aitask-scripts/aitask_gate.sh commit-outcome <task_id> <session_id>:<receipt_id>' 'In every `DOC_GUARD_FAILED:` case no gate is recorded and no plan commit is made in this call.')"
}

# --------------------------------------------------------------------------
check_map() {   # <codex_tool_mapping.md>
    local f="$1" bullet blk para
    bullet="$(between "$f" '^- [*][*]The review commit[.][*][*]' '^- [*][*]The merge[.][*][*]')"
    blk="$(block_with "$bullet" 'aitask_gate.sh commit-approved <task_id>')"
    para="$(printf '%s\n' "$bullet" | awk '/^  \*\*`DOC_GUARD_FAILED:<rc>`\*\*/ { f = 1 } f && /^[[:space:]]*$/ { exit } f')"

    out_check M_commit_approved_is_guarded "$(guarded_block_ok "$blk" './.aitask-scripts/aitask_gate.sh commit-approved <task_id> \')"
    out_check M_guard_has_receipt "$(all_of "$blk" '--receipt <session_id>:<receipt_id> \')"
    # No unguarded commit-approved invocation anywhere in the file.
    if [[ "$(grep -cF -- 'aitask_gate.sh commit-approved' "$f" 2>/dev/null)" == "1" \
        && "$(printf '%s\n' "$blk" | grep -cF -- 'aitask_gate.sh commit-approved')" == "1" ]]; then
        out_check M_no_unguarded_commit_approved 1
    else
        out_check M_no_unguarded_commit_approved 0
    fi
    out_check M_args_tied_to_bound_paths "$(all_of "$bullet" "documentation pages among the review question's \`artifacts\` go under \`--committing\`" 'those among its `deleted` paths under `--committing-deleted`' 'Keep the `else` branch')"
    # The helper's own success and refusal handling: needles from the text as it
    # was before this task, so the check fails if the edit dropped one.
    out_check M_existing_commit_handling_kept "$(all_of "$bullet" 'Do not run `git commit` for the reviewed change.' '`COMMIT:committed|<commit>` or `COMMIT:duplicate|<commit>` means the commit exists; then record the gate as above with the same `approval=`.' '`COMMIT_REFUSED:<reason>` (exit 3) means nothing was committed' '(`stale_approval`)' '(`target_changed`)' '(`hook_changed_index` — apply its changes to the files first)' 'A review gate is refused (`review_commit_missing`) for a change committed any other way.')"
    # The guard-failure case is delegated to the procedure and never restated as
    # "nothing happened".
    if [[ -n "$para" ]] && has "$para" 'Do not conclude that the receipt is unclaimed or that no commit exists.' \
        && has "$para" '`RECEIPT_OUTCOME:`' && has "$para" 'follow item 5 of that section' \
        && has "$para" '`none`, `prepared` and `unknown`' && has "$para" 'this file does not restate it' \
        && has "$bullet" '(`doc-review.md`, `## Final commit guard`, item 5)' \
        && ! has "$para" 'nothing was committed' && ! has "$para" 'means no commit' \
        && ! has "$para" 'receipt unclaimed' && ! has "$para" 'ask for the review again'; then
        out_check M_guard_failure_delegated 1
    else
        out_check M_guard_failure_delegated 0
    fi
    # Both modes (t2388): the profile condition is stated BEFORE the guarded
    # block, the unguarded route right after it, and the result handling both
    # modes share covers committed_index_not_refreshed (the commit landed).
    out_check M_disabled_route_stated "$(
        if [[ "$(ordered "$bullet" 'profile sets `doc_review: true`**' 'if ./.aitask-scripts/aitask_doc_review.sh guard <task_id>' '**Without `doc_review: true`**' "The guard's arguments come from")" == 1 ]] \
            && has "$bullet" 'Run the `commit-approved` line from that block on its own, without the `if`' \
            && has "$bullet" 'The result handling after them applies in both modes.'; then echo 1; else echo 0; fi)"
    local shared
    shared="$(printf '%s\n' "$bullet" | awk '/^  `commit-approved` commits exactly/ { f = 1 } f && /^[[:space:]]*$/ { exit } f')"
    out_check M_index_not_refreshed_shared "$(all_of "$shared" '`COMMIT:committed_index_not_refreshed|<commit>` means the same: the commit landed on the branch' 'Record the gate as above with the same `approval=`, and do not commit those paths again.')"
}

# --------------------------------------------------------------------------
check_off() {   # <SKILL.md rendered with the review off>
    local f="$1" whole s8 blk
    whole="$(cat "$f" 2>/dev/null)"
    s8="$(between "$f" '^### Step 8: User Review and Approval' '^### Step 8b: ')"
    blk="$(block_with "$s8" 'git commit -F -')"

    # Nothing of the review survives anywhere in the render.
    local n hit=0
    for n in 'doc-review.md' 'aitask_doc_review.sh' 'DOC_GUARD_FAILED' 'GUARD:clean' \
             'Documentation review' 'Documentation commit check' 'Concern resolutions' \
             'documentation review below' 'never after a failed guard'; do
        has "$whole" "$n" && hit=1
    done
    if [[ -n "$whole" && "$hit" == 0 ]]; then out_check O_no_review_text 1; else out_check O_no_review_text 0; fi

    # The plain by-name commit, and only one code commit in Step 8.
    if [[ "$(all_of "$blk" 'git add -- <changed_code_files_git_does_not_track_yet>    # skip if all are tracked' "git commit -F - -- <changed_code_files> <<'EOF'" 'git show --stat <sha>')" == 1 \
        && "$(printf '%s\n' "$s8" | grep -cF -- 'git commit -F -')" == "1" ]]; then
        out_check O_plain_block 1
    else
        out_check O_plain_block 0
    fi
    # The approval prompt is the base question with nothing appended.
    if printf '%s\n' "$s8" | grep -qxF -- '  - Question: "Implementation complete. Please review and test the changes. When ready, select an option:"' \
        && [[ "$(all_of "$s8" '- "Commit changes" (description: "Changes reviewed and tested, ready to commit")' '- "Need more changes" (description: "Adjustments needed before committing")' '- "Abort task" (description: "Discard changes and revert task status")')" == 1 ]]; then
        out_check O_prompt_unchanged 1
    else
        out_check O_prompt_unchanged 0
    fi
    out_check O_codex_route "$(all_of "$s8" '`./.aitask-scripts/aitask_gate.sh commit-approved` instead of `git commit` runs that call without a documentation guard' 'reads its result exactly as its tool mapping says, including when to record the review gate')"
    # A failed code commit stops before the plan commit.
    # The rule and its consequence share one paragraph line, so `ordered` (which
    # compares first-line numbers) takes the rule; the consequence is checked on
    # that same line.
    local rule="**The commit happened only when the command's exit status is 0 and its output has git's \`[<branch> <sha>]\` line.**"
    if [[ "$(ordered "$s8" 'git commit -F - -- <changed_code_files>' "$rule" '**Plan file commit** — only after the code commit above was made, or was legitimately skipped because there are no code changes. Stage and commit')" == 1 ]] \
        && printf '%s\n' "$s8" | grep -F -- "$rule" | grep -qF -- '**no code commit was made, and the plan file commit below is not run either**'; then
        out_check O_commit_then_plan_order 1
    else
        out_check O_commit_then_plan_order 0
    fi
    # A fix that changes the approved change set goes back to the prompt.
    if [[ "$(all_of "$s8" '**When the fix leaves the approved change set as it was**' 'run the commit again' "**When the fix changes any file's contents or the set of files to commit**" 'return to the top of Step 8 and issue the approval prompt again: the approval was for the change set as it stood')" == 1 ]] \
        && ! has "$s8" 'fix its cause, and run the commit again'; then
        out_check O_retry_reapproves_changed_set 1
    else
        out_check O_retry_reapproves_changed_set 0
    fi
}

# render_into <out> <template> <profile> <label> - render, and fail on a render
# that errored or printed nothing, so a broken template is its own failure and
# never a "caught" mutant. Not called in $( ): the counters must survive.
render_into() {
    local out="$1" rc=0
    "$PYTHON" "$RENDER_PY" "$2" "$3" claude > "$out" 2>"$out.err" || rc=$?
    assert_eq "render $4 exits 0" "0" "$rc"
    if [[ -s "$out" ]]; then assert_eq "render $4 is non-empty" "1" "1"; else assert_eq "render $4 is non-empty" "1" "0"; fi
}

expect_all() {
    local prefix="$1" want="$2" out="$3" line name val n=0
    while IFS= read -r line; do
        [[ "$line" == CHECK:* ]] || continue
        n=$((n + 1))
        name="${line#CHECK:}"; val="${name##*:}"; name="${name%:*}"
        assert_eq "$prefix $name" "$want" "$val"
    done < <(printf '%s\n' "$out")
    if [[ "$n" -eq 0 ]]; then assert_eq "$prefix produced checks" "≥1" "0"; fi
}
expect_one() {
    local got
    got="$(printf '%s\n' "$4" | grep -E "^CHECK:$2:" | head -n1)"
    assert_eq "$1" "CHECK:$2:$3" "$got"
}

# --- 0. preconditions ------------------------------------------------------
assert_file_exists "workflow skill present" "$SKILL"
assert_file_exists "rendered fast golden present" "$GOLDEN"
assert_file_exists "doc-review procedure present" "$PROC"
assert_file_exists "codex tool mapping present" "$MAP"
assert_eq "the 'on' profile opts in (doc_review: true)" "1" "$(grep -cx 'doc_review: true' "$PROFILE_ON")"
assert_eq "the 'absent' profile has no doc_review key" "0" "$(grep -c '^doc_review:' "$PROFILE_ABSENT")"

fixture_root_init
SKILL_ON="$FIXTURE_ROOT/skill_on.rendered.md"
render_into "$SKILL_ON" "$SKILL" "$PROFILE_ON" "SKILL.md (doc_review: true)"

# --- 1. real files: every check passes -------------------------------------
expect_all "step 8:" ok "$(check_step8 "$SKILL_ON")"
expect_all "step 8 (rendered fast golden):" ok "$(check_step8 "$GOLDEN")"
expect_all "procedure:" ok "$(check_proc "$PROC")"
expect_all "codex mapping:" ok "$(check_map "$MAP")"
assert_eq "the fast golden is the current fast render" "$(cat "$GOLDEN")" "$(cat "$SKILL_ON")"

# The block an agent reads in SKILL.md and the one in the procedure are the same
# command (modulo the list indentation), so neither can be edited alone.
norm_block() { sed 's/^[[:space:]]*//; s/[[:space:]]*#.*$//; /^$/d'; }
sk_blk="$(block_with "$(between "$SKILL_ON" '^### Step 8: User Review and Approval' '^### Step 8b: ')" 'git commit -F -' | norm_block)"
pr_blk="$(block_with "$(between "$PROC" '^## Final commit guard' '^## Notes')" 'git commit -F -' | norm_block)"
assert_eq "SKILL.md and doc-review.md carry the same guarded git block" "$pr_blk" "$sk_blk"
gd_blk="$(block_with "$(between "$GOLDEN" '^### Step 8: User Review and Approval' '^### Step 8b: ')" 'git commit -F -' | norm_block)"
assert_eq "the rendered golden carries that block unchanged" "$sk_blk" "$gd_blk"
mp_blk="$(block_with "$(between "$MAP" '^- [*][*]The review commit[.][*][*]' '^- [*][*]The merge[.][*][*]')" 'commit-approved' | norm_block)"
pc_blk="$(block_with "$(between "$PROC" '^## Final commit guard' '^## Notes')" 'aitask_gate.sh commit-approved <task_id>' | norm_block)"
assert_eq "the codex mapping and doc-review.md carry the same guarded commit-approved block" "$pc_blk" "$mp_blk"

# --- 2. control: a missing file fails every check ---------------------------
expect_all "control (no skill):" fail "$(check_step8 "$FIXTURE_ROOT/missing.md")"
expect_all "control (no procedure):" fail "$(check_proc "$FIXTURE_ROOT/missing.md")"
expect_all "control (no mapping):" fail "$(check_map "$FIXTURE_ROOT/missing.md")"
expect_all "control (no off render):" fail "$(check_off "$FIXTURE_ROOT/missing.md")"

# --- 3. control: targeted mutants -------------------------------------------
mut() { printf '%s' "$FIXTURE_ROOT/$1.md"; }

# Step 8
m="$(mut w_no_guard)"; grep -vF 'if ./.aitask-scripts/aitask_doc_review.sh guard <task_id>' "$SKILL" > "$m"
render_into "$m.rendered.md" "$m" "$PROFILE_ON" "mutant $(basename "$m")"
expect_one "mutant: the guard line removed from the commit block" W_code_commit_is_guarded fail "$(check_step8 "$m.rendered.md")"

m="$(mut w_no_else)"; awk '/^       else$/ { skip = 1 } skip && /^       fi$/ { skip = 0 } !skip' "$SKILL" > "$m"
render_into "$m.rendered.md" "$m" "$PROFILE_ON" "mutant $(basename "$m")"
expect_one "mutant: the else branch removed (a failed guard would read as 0)" W_code_commit_is_guarded fail "$(check_step8 "$m.rendered.md")"

m="$(mut w_exit_zero)"; sed 's/^         exit "\$rc"$/         true/' "$SKILL" > "$m"
render_into "$m.rendered.md" "$m" "$PROFILE_ON" "mutant $(basename "$m")"
expect_one "mutant: the else branch no longer exits with the guard's status" W_code_commit_is_guarded fail "$(check_step8 "$m.rendered.md")"

m="$(mut w_extra_commit)"
awk '{ print } /^  - \*\*Note:\*\* For test coverage analysis/ { print "    git commit -F - -- <other_files>" }' "$SKILL" > "$m"
render_into "$m.rendered.md" "$m" "$PROFILE_ON" "mutant $(basename "$m")"
expect_one "mutant: a second, unguarded code commit" W_no_unguarded_commit fail "$(check_step8 "$m.rendered.md")"

m="$(mut w_round_after_prompt)"; grep -vF 'section **`## Review round`**' "$SKILL" > "$m"
render_into "$m.rendered.md" "$m" "$PROFILE_ON" "mutant $(basename "$m")"
expect_one "mutant: no review round before the prompt" W_round_before_prompt fail "$(check_step8 "$m.rendered.md")"

m="$(mut w_no_commit_check)"; grep -vF '**Documentation commit check (first' "$SKILL" > "$m"
render_into "$m.rendered.md" "$m" "$PROFILE_ON" "mutant $(basename "$m")"
expect_one "mutant: Commit changes no longer starts with the commit check" W_commit_check_first fail "$(check_step8 "$m.rendered.md")"

m="$(mut w_guard_before_consolidation)"
# Move the "Consolidate the plan file" bullet to after the guarded commit block.
awk '
    { lines[NR] = $0 }
    /^  - \*\*Consolidate the plan file\*\* before committing:/ { s = NR }
    s && !e && /^  - \*\*Contributor attribution:\*\*/ { e = NR - 1 }
    /^    2\. \*\*Plan file commit\*\*/ { p = NR }
    END {
        for (i = 1; i <= NR; i++) {
            if (i >= s && i <= e) continue
            if (i == p) for (j = s; j <= e; j++) print lines[j]
            print lines[i]
        }
    }' "$SKILL" > "$m"
render_into "$m.rendered.md" "$m" "$PROFILE_ON" "mutant $(basename "$m")"
expect_one "mutant: the guard runs before the plan consolidation" W_guard_after_plan_and_attribution fail "$(check_step8 "$m.rendered.md")"

m="$(mut w_prompt_option_dropped)"; grep -vF '"Abort task" (description: "Discard changes and revert task status")' "$SKILL" > "$m"
render_into "$m.rendered.md" "$m" "$PROFILE_ON" "mutant $(basename "$m")"
expect_one "mutant: an approval option removed" W_human_approval_unchanged fail "$(check_step8 "$m.rendered.md")"

m="$(mut w_plan_commit_after_failed_guard)"; sed 's/ — and the plan file commit below is not run either//' "$SKILL" > "$m"
render_into "$m.rendered.md" "$m" "$PROFILE_ON" "mutant $(basename "$m")"
expect_one "mutant: the plan commit may run after a failed guard" W_failed_guard_no_code_no_plan fail "$(check_step8 "$m.rendered.md")"

# Procedure
m="$(mut p_prepared_exempt)"; sed '/^   | `prepared\\|<commit>` |/ s/evaluates normally/`GUARD:clean\\|existing_commit`/' "$PROC" > "$m"
expect_one "mutant: a prepared receipt exempted from the guard" P_only_applied_is_exempt fail "$(check_proc "$m")"

m="$(mut p_no_receipt)"; grep -vF -- '--receipt <session_id>:<receipt_id> \' "$PROC" > "$m"
expect_one "mutant: the commit-approved guard without --receipt" P_commit_approved_block_has_receipt fail "$(check_proc "$m")"

m="$(mut p_no_commit_in_block)"; grep -vF './.aitask-scripts/aitask_gate.sh commit-approved <task_id> \' "$PROC" > "$m"
expect_one "mutant: the commit-approved call missing from the guarded block" P_commit_approved_block_guarded fail "$(check_proc "$m")"

m="$(mut p_key_for_claims)"; sed 's/^     \.\/\.aitask-scripts\/aitask_doc_review\.sh stamp-claims <task_id> \\$/     .\/.aitask-scripts\/aitask_doc_review.sh stamp-claims <task_id> --review-key <k> \\/' "$PROC" > "$m"
expect_one "mutant: the claim-only update made to need a key" P_claims_pending_without_key fail "$(check_proc "$m")"

m="$(mut p_begin_only_for_reviews)"; sed 's/needs a full$/needs a full page/' "$PROC" > "$m"
expect_one "mutant: begin no longer covers the deletion-only round" P_begin_opens_review_and_deletion_rounds fail "$(check_proc "$m")"

m="$(mut p_task_signal_trusted)"; sed 's/is \*\*not\*\* reviewed or edited on that signal alone/is reviewed like any other/' "$PROC" > "$m"
expect_one "mutant: a plan-named path another session edited is reviewed unasked" P_set_is_attributed fail "$(check_proc "$m")"

m="$(mut p_committed_trusted)"; grep -vF 'aitask_doc_review.sh since-task-commit <task_id>' "$PROC" > "$m"
expect_one "mutant: a COMMITTED label trusted for newer working-tree edits" P_set_is_attributed fail "$(check_proc "$m")"

m="$(mut p_count_without_findings)"; grep -vF -- '[--claim-findings-file <file>] -- <page>' "$PROC" > "$m"
expect_one "mutant: a claim finding count with no findings passed" P_claims_pending_without_key fail "$(check_proc "$m")"

m="$(mut p_basis_one_flag_many)"; sed 's/--claims <ok|findings:N> \[--basis <sha>:<file>\]\.\.\. \\$/--claims <ok|findings:N> --basis <sha>:<file>... \\/' "$PROC" > "$m"
expect_one "mutant: both stamp blocks back to one --basis taking many values" P_basis_optional_repeatable fail "$(check_proc "$m")"

m="$(mut p_basis_stamp_only_old)"; sed '/aitask_doc_review\.sh stamp <task_id>/,/^   ```$/ s/\[--basis <sha>:<file>\]\.\.\./--basis <sha>:<file>.../' "$PROC" > "$m"
expect_one "mutant: only the stamp block back to the one-flag form" P_basis_optional_repeatable fail "$(check_proc "$m")"

m="$(mut p_basis_mandatory)"; sed '/aitask_doc_review\.sh stamp-claims <task_id>/,/^     ```$/ s/\[--basis <sha>:<file>\]\.\.\./--basis <sha>:<file> [--basis <sha>:<file>].../' "$PROC" > "$m"
expect_one "mutant: stamp-claims makes one --basis mandatory" P_basis_optional_repeatable fail "$(check_proc "$m")"

m="$(mut p_basis_no_omit)"; sed 's/Leave it$/Pass it/' "$PROC" > "$m"
expect_one "mutant: the prose no longer says when to leave --basis out" P_basis_optional_repeatable fail "$(check_proc "$m")"

m="$(mut p_basis_digest_verbatim)"; sed 's/joined with a colon (`<sha>:<file>`)/copied from the `digest` line/' "$PROC" > "$m"
expect_one "mutant: the prose passes digest's line through as the value" P_basis_optional_repeatable fail "$(check_proc "$m")"

m="$(mut p_digest_absolute_ok)"; sed 's/Give `digest` each implementation file as$/Give `digest` each implementation file in any form, not/' "$PROC" > "$m"
expect_one "mutant: digest paths no longer required repo-relative" P_basis_optional_repeatable fail "$(check_proc "$m")"

m="$(mut p_no_claim_scope)"; sed 's/\*\*this task introduced or changed\*\* and no others/on the page/' "$PROC" > "$m"
expect_one "mutant: the claim check loses its scope" P_claim_check_scoped_to_task fail "$(check_proc "$m")"

m="$(mut p_typed_feedback_dropped)"; sed 's/^and to feedback the user typed:/only:/' "$PROC" > "$m"
expect_one "mutant: the feedback rules cover only forwarded concerns" P_both_feedback_paths fail "$(check_proc "$m")"

m="$(mut p_unknown_reasks)"; sed 's/\*\*Before asking the user$/Then, after asking the user/' "$PROC" > "$m"
expect_one "mutant: an unknown receipt outcome goes straight back to the user" P_guard_failure_per_outcome fail "$(check_proc "$m")"

m="$(mut p_git_no_else)"; awk '/^   else$/ && !done { skip = 1 } skip && /^   fi$/ { skip = 0; done = 1; print; next } !skip' "$PROC" > "$m"
expect_one "mutant: the procedure's git block without the else branch" P_git_block_guarded fail "$(check_proc "$m")"

# Codex mapping
m="$(mut m_no_guard)"; grep -vF 'if ./.aitask-scripts/aitask_doc_review.sh guard <task_id>' "$MAP" > "$m"
expect_one "mutant: commit-approved without the guard" M_commit_approved_is_guarded fail "$(check_map "$m")"

m="$(mut m_no_else)"; awk '/^  else$/ { skip = 1 } skip && /^  fi$/ { skip = 0 } !skip' "$MAP" > "$m"
expect_one "mutant: the mapping block without the else branch" M_commit_approved_is_guarded fail "$(check_map "$m")"

m="$(mut m_no_receipt)"; grep -vF -- '--receipt <session_id>:<receipt_id> \' "$MAP" > "$m"
expect_one "mutant: the mapping guard without --receipt" M_guard_has_receipt fail "$(check_map "$m")"

m="$(mut m_second_call)"
awk '{ print } /^- \*\*The merge\.\*\*/ { print "  Or simply: ./.aitask-scripts/aitask_gate.sh commit-approved <task_id> <receipt> <file>" }' "$MAP" > "$m"
expect_one "mutant: a second, unguarded commit-approved in the mapping" M_no_unguarded_commit_approved fail "$(check_map "$m")"

m="$(mut m_restated)"
awk '
    /^  \*\*`DOC_GUARD_FAILED:<rc>`\*\*/ { print "  **`DOC_GUARD_FAILED:<rc>`** means nothing was committed and the receipt unclaimed:"; print "  ask for the review again under a new `opening`."; skip = 1; next }
    skip && /^[[:space:]]*$/ { skip = 0 }
    !skip' "$MAP" > "$m"
expect_one "mutant: the guard failure restated as 'nothing committed, receipt unclaimed'" M_guard_failure_delegated fail "$(check_map "$m")"

m="$(mut m_refusal_dropped)"; sed 's/(`stale_approval`)/(changed)/' "$MAP" > "$m"
expect_one "mutant: an existing refusal reason dropped from the mapping" M_existing_commit_handling_kept fail "$(check_map "$m")"

m="$(mut m_no_condition)"; sed 's/profile sets `doc_review: true`\*\*/profile allows it**/' "$MAP" > "$m"
expect_one "mutant: the guarded block no longer names the profile condition" M_disabled_route_stated fail "$(check_map "$m")"

m="$(mut m_no_disabled_route)"
awk '/^  \*\*Without `doc_review: true`\*\*/ { skip = 1 } skip && /^[[:space:]]*$/ { skip = 0; next } !skip' "$MAP" > "$m"
expect_one "mutant: the unguarded route for an off profile dropped" M_disabled_route_stated fail "$(check_map "$m")"

m="$(mut m_no_index_not_refreshed)"; grep -vF '`COMMIT:committed_index_not_refreshed|<commit>` means the same: the commit' "$MAP" > "$m"
expect_one "mutant: committed_index_not_refreshed missing from the shared result handling" M_index_not_refreshed_shared fail "$(check_map "$m")"

# --- 4. the review off: key absent, and doc_review: false ---------------------
PROFILE_FALSE="$FIXTURE_ROOT/doc_review_false.yaml"
{ grep -v '^doc_review:' "$PROFILE_ON"; echo 'doc_review: false'; } > "$PROFILE_FALSE"
PROFILE_ABSENT_FALSE="$FIXTURE_ROOT/absent_plus_false.yaml"
{ cat "$PROFILE_ABSENT"; echo 'doc_review: false'; } > "$PROFILE_ABSENT_FALSE"
SKILL_ABSENT="$FIXTURE_ROOT/skill_absent.rendered.md"
SKILL_FALSE="$FIXTURE_ROOT/skill_false.rendered.md"
SKILL_ABSENT_FALSE="$FIXTURE_ROOT/skill_absent_false.rendered.md"
render_into "$SKILL_ABSENT" "$SKILL" "$PROFILE_ABSENT" "SKILL.md (doc_review absent)"
render_into "$SKILL_FALSE" "$SKILL" "$PROFILE_FALSE" "SKILL.md (doc_review: false)"
render_into "$SKILL_ABSENT_FALSE" "$SKILL" "$PROFILE_ABSENT_FALSE" "SKILL.md (default + doc_review: false)"

expect_all "review off (key absent):" ok "$(check_off "$SKILL_ABSENT")"
expect_all "review off (doc_review: false):" ok "$(check_off "$SKILL_FALSE")"
assert_eq "an absent key renders exactly like doc_review: false" "$(cat "$SKILL_ABSENT_FALSE")" "$(cat "$SKILL_ABSENT")"
assert_eq "the default golden is the current key-absent render" "$(cat "$PROJECT_DIR/tests/golden/procs/task-workflow/SKILL-default.md")" "$(cat "$SKILL_ABSENT")"

# Controls: every off check fails on the review-on render ...
expect_all "control (on render under the off checks):" fail "$(check_off "$SKILL_ON")"
# ... and on targeted mutants of the off render.
m="$(mut o_plan_commit_unconditional)"
sed 's/^    2\. \*\*Plan file commit\*\* — only after the code commit above was made, or was legitimately skipped because there are no code changes\. Stage/    2. **Plan file commit** — Stage/' "$SKILL_ABSENT" > "$m"
expect_one "mutant: the plan commit no longer waits for the code commit" O_commit_then_plan_order fail "$(check_off "$m")"

m="$(mut o_no_failure_rule)"; sed "s/\*\*The commit happened only when the command's exit status is 0 and its output has git's \`\[<branch> <sha>\]\` line\.\*\* //" "$SKILL_ABSENT" > "$m"
expect_one "mutant: no rule for when the plain commit counts as made" O_commit_then_plan_order fail "$(check_off "$m")"

m="$(mut o_blind_retry)"
sed "s/ \*\*When the fix changes any file's contents or the set of files to commit\*\*, a hook's own rewrite included, return to the top of Step 8 and issue the approval prompt again: the approval was for the change set as it stood\.//" "$SKILL_ABSENT" > "$m"
expect_one "mutant: a fix that changed the approved set is retried without re-approval" O_retry_reapproves_changed_set fail "$(check_off "$m")"

m="$(mut o_review_leaks)"; sed 's/^- \*\*Show change summary:\*\*/- **Documentation review (every pass through Step 8):** see `doc-review.md`.\n\n&/' "$SKILL_ABSENT" > "$m"
expect_one "mutant: a doc-review reference left in the off render" O_no_review_text fail "$(check_off "$m")"

echo ""
echo "Tests: $TOTAL, Passed: $PASS, Failed: $FAIL"
[[ "$FAIL" -eq 0 ]]
