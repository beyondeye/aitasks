---
priority: medium-high
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: []
issue_type: bug
status: Done
labels: [concurrency, aitask_monitormini]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
premise_baseline: fb33bd70abc398344eda24eb323c776f80e5d9f7 @ 2026-12-28 09:01
file_references: [.aitask-scripts/lib/file_claims.py]
assigned_to: dario-e@beyond-eye.com
anchor: 1343
implemented_with: claudecode/opus5_6
created_at: 2026-12-28 09:01
updated_at: 2026-12-28 16:05
completed_at: 2026-12-28 16:05
archival_id: arc_e3af0746d97dbaa6
---

## Problem

A task's approved file claims stop counting as approved as soon as the workflow writes its own closing sections into the plan, `## Post-Review Changes` and `## Final Implementation Notes`. Every task writes at least one of them in Step 8. So a real overlap between two running tasks drops from `⇄` to `?` in minimonitor while both agents are in review, shortly before they commit the shared file.

The task was requested by the user on 2026-12-28, while the priority of t2650 was assessed. It is a known defect: do not wait for t2650's measurements.

## Cause

`read_claim` in `.aitask-scripts/lib/file_claims.py` treats the claim as approved only while `plan_digest(plan)` equals the recorded `approved_plan_digest`. The digest covers the whole plan with checkboxes reset, so any added text gives another digest. All entries then read `proposed`, with the reason `approval_unverified`.

The digest covers the whole plan on purpose. The parent plan (`aiplans/p1343_parallel_agent_file_conflict_advisory.md`, table of review concerns) records the concern "Same list, rewritten plan stays approved". Comparing only the file list would bring that back, so it is not the fix.

## Evidence, 2026-12-28

- Four running tasks read `own_approval_unverified`: t2457, t2525_2, t2554_5 and t2644. In all four the committed plan still matched the approval, and the only uncommitted change was closing sections at the end.
- t2554_5 and t2644 both have `tests/test_who_edits.sh` in their approved lists. The scan printed:

      TASK:2554_5|unknown|REVIEW|declared|live|-|own_approval_unverified
      TASK:2644|unknown|REVIEW|declared|live|-|own_approval_unverified
      PAIR:2554_5|2644|proposed|tests/test_who_edits.sh

- The same scan with an in-memory patch that ignores the closing sections printed:

      TASK:2554_5|overlap|REVIEW|declared|live|-|approved_overlap:2644
      TASK:2644|overlap|REVIEW|declared|live|-|approved_overlap:2554_5
      PAIR:2554_5|2644|approved|tests/test_who_edits.sh

- With that patch t2457 and t2525_2 read `own_runtime_proposed`, because they had used `ait claims add`. That is a separate rule and stays as it is.

## Goal

A claim stays approved when the plan is the approved plan, checkboxes aside, followed only by the workflow's closing sections. Any other change to the plan still ends the approval.

## Starting points

- The rule already exists: `plan_closed(approved, live)` and `CLOSING_HEADINGS` in `.aitask-scripts/aitask_questions/projection.py`. It demands the approved plan intact, a closing heading first, and no other first- or second-level heading after it, fenced code aside. Reuse it or share its definition. Do not write a second list of headings.
- `plan_closed` needs the approved text, but a claim record stores only its digest. Find a way that also works for records written before the fix, or say in the plan why they are left out.
- For approvals, that shape means "enough to archive, never enough to resume implementing". Keep it so: `approval-check`, `restamp` and `declare` must not grant or renew an approval because of it. Only reading an already approved claim changes.
- Readers of the result: the scan and `lib/claims_overlap.py`, `claims_for_path` and `ait who-edits` (`lib/edit_observations.py`), and later t1719.

## Tests

1. **Regression, the t2554_5 and t2644 case.** Build it as a fixture, because both real plans will change and be archived. Two running tasks have approved plans that list `tests/test_who_edits.sh`. One plan then gets `## Final Implementation Notes` and `## Post-Review Changes`, the other only `## Post-Review Changes` with several `### Change Request` entries. The scan must print `overlap` for both and `PAIR:…|approved|tests/test_who_edits.sh`. The test must fail on the code before the fix.
2. Minimonitor's overlap result for the two tasks names the other task and is not unknown.
3. Still not approved: text changed or added before the closing sections, a closing section followed by another second-level section, text glued to the last approved line, a changed `## Files to change` list, a second such list inside the notes, a claim that was never approved.
4. A plan that was approved again after it already had closing sections, and then got more of them, is handled on purpose, in one direction or the other.
5. A closing heading inside fenced code of the approved plan does not count as the start of the notes.
6. A runtime entry still keeps the claim unapproved, and its approved entries still count for an overlap.
7. `clear`: a peer with only closing sections no longer prevents it. A peer whose plan changed in any other way still does.

## Docs to update

These say that closing notes end the approval: `aidocs/framework/file_claims.md` ("Reading" and "Limits"), `website/content/docs/commands/claims.md`, and the minimonitor pages `how-to.md` and `reference.md`. Keep what they say about `ait claims add`: arrows stay, and an empty mark becomes `?`. The comments in `.aitask-scripts/monitor/claims_dialog.py` list the causes of `approval_unverified`.

## Coordination

- t2554_5 has uncommitted edits in `lib/edit_observations.py` and `aidocs/framework/file_claims.md` on 2026-12-28. Check `git status` before editing them.
- t1343_6 refines the warning levels on the same data, and t1719's inbox tells it to expect `unknown` peers late in a task's life. Tell both with `./ait note` when this lands.
- t2650 sends its measurements here. They show whether the cause is gone in practice.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-28T10:59:26Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-28T11:08:56Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-28T14:04:05Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-28T14:05:09Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:b2bee262a24a1385

> **✅ gate:risk_evaluated** run=2026-12-28T14:05:09Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2652/risk_evaluated_2026-12-28T14:05:09Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-28T14:05:40Z status=pass attempt=1 type=human
>
> Note: archival:arc_e3af0746d97dbaa6
