---
priority: medium-high
risk_code_health: low
risk_goal_achievement: high
effort: high
depends: [t1343_3, 2688]
issue_type: enhancement
status: Done
archived_reason: obsolete
labels: [aitask_monitormini, concurrency]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
risk_mitigation_tasks: [2688]
anchor: 1343
implemented_with: claudecode/opus5_6
created_at: 2026-12-27 11:29
updated_at: 2026-12-30 15:29
completed_at: 2026-12-30 15:29
archival_id: arc_6e1ed7c0d1bbb4e3
---

## Goal

Use the observed edits behind `ait who-edits` to reduce spurious minimonitor overlap warnings and flag real shared-file activity that plans missed. A large overlap between approved file lists can deserve less attention than two agents editing one unexpected file. Keep the indicator advisory. It must never authorize an edit or commit, or stop an agent.

## Starting point

Follow up on t1343_3. The shared status server from t1343_5 compares declarations. The current level counts shared paths. The opt-in capture from t2554_3 records successful edits by session and destination checkout, including edits outside a plan. The field trial in `aidocs/framework/edit_attribution_evaluation.md` found that shell edits and sessions without capture were missed, and both full and partial commits left observations intact. Review current coverage when picking this up. Coordinate with t2554_5 and t2554_6 and reuse any measurements of unknown marks from t1343_3. Measuring how often cards show ? alone cannot establish warning accuracy.

## Implementation

1. Compare planned targets and observed edits for each task pair, path and verified checkout. Reuse the record readers and attribution rules in `.aitask-scripts/lib/edit_observations.py` and `file_claims.py`. Perform bounded work once in the shared service in `.aitask-scripts/lib/claims_overlap.py`. Avoid per-card commands, per-file remote lookups and new per-monitor scans. Preserve the existing fallback and refresh budgets.
2. Separate the evidence behind a warning from its urgency. Keep approved intent visible, including early warnings before the first edit. Evaluate lower urgency for broad planned overlaps when reliable evidence narrows the active risk. Distinguish plans alone, one observed writer against another task's plan, and two observed writers. Rank by strength and current relevance of evidence, using path count as a secondary factor. Document and validate the downgrade rules before choosing thresholds.
3. Report unexpected overlaps even if one or both plans omit the file, are absent or previously yielded clear. A missing declaration elsewhere must not hide a known overlap. Deduplicate the same task/path across evidence sources. Shared paths in separate verified worktrees belong to possible merge risk. Preserve uncertain attribution and unknown checkout identity. Never infer a writer from Git dirt alone.
4. Missing or incomplete capture, silence, elapsed time or edits elsewhere alone cannot establish clear or erase a planned warning. Retain plan-based behavior when observation coverage is unavailable. Distinguish recent activity from historical edits, handovers and ended sessions. Prevent stale observations from producing indefinite urgent warnings. A successful edit does not prove outstanding changes, and a commit does not prove every writer finished. Define what evidence permits a downgrade and how fresh activity restores urgency.
5. Keep the list, pinned card, counter and O details consistent. Explain which tasks and files triggered a warning, whether each was planned or observed, and why urgency changed. Preserve narrow layouts. Document coverage limits and the distinction between same-file activity and a confirmed conflicting change. Keep pre-implementation admission and line-level merge analysis separate.

## Acceptance and verification

- Demonstrate at least one reproducible, justified reduction in noisy warnings versus the existing path-count rule. Show a counterexample where missing evidence must retain the warning. Verify that an agent editing a shared target later raises urgency again.
- Test one unexpected writer against a declared target and two writers on the same undeclared file, including previously clear and unknown cards. One active shared file should outrank a large, speculative overlap. Verify the named peer and details agree with the most urgent finding.
- Exercise absent hooks, shell edits, weak task identity, identical paths in different checkouts, stale data, handover, partial and full commits, ended sessions and an old observation followed by a new edit. Include incomplete coverage and failures without false clearance.
- Compare old and new warnings on the same labeled concurrent sessions or reproducible replays with independently known edits. Report sample sizes, false alarms, missed overlaps, warning lead time and unknowns separately. Check that noise falls without hiding known collisions or sacrificing useful advance warning. If evidence is insufficient for a downgrade, retain the conservative behavior and document the gap.
- Extend the overlap, observation, status server and minimonitor tests. Check the shared-service load against the existing benchmark and update the minimonitor and file-claims docs.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t1343_3** id=2026-12-27T20:47:29Z.1d34492242f1d188542e25ca from=t1343_3 from_verified=yes at=2026-12-27T20:47:29Z base=fb33bd70abc398344eda24eb323c776f80e5d9f7 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t1343_3 (landed as fb33bd70a):
> | 
> | - Your text expects measurements of unknown marks from t1343_3. That work is now its own task, t2650 (`measure_unknown_overlap_marks`). It needs about a week of use, so its numbers cannot exist before 2027-01-03. Its body holds a first baseline: 15 tasks, all unknown, with the reasons counted.
> | - Levels are chosen only in `.aitask-scripts/lib/claims_overlap.py`. Minimonitor only draws them. A new level also needs one row in the mark table `CLAIM_LEVELS` in `.aitask-scripts/monitor/monitor_shared.py`. Until then minimonitor shows a level it does not know as `?`.
> | - The `O` view explains scan reasons in `.aitask-scripts/monitor/claims_dialog.py`. One reason can have several causes: `approval_unverified` also covers a plan that was never approved, and `proposed_overlap` also covers two approved lists when one of the tasks may have stopped. A text may only claim what holds for every cause. New reasons need the same care.

> **✉ note:t1343_3** id=2026-12-28T07:01:46Z.de6f0e7ee8255f682d61ba81 from=t1343_3 at=2026-12-28T07:01:46Z base=fb33bd70abc398344eda24eb323c776f80e5d9f7 base_branch=main dirty=yes host=omg16
>
> | Advisory: findings on unknown marks from 2026-12-28, sent now at the user's request. My note of 2026-12-27 said that numbers have to wait for t2650. These do not.
> | 
> | One scan of 15 tasks, all unknown. Of the 12 with a live agent:
> | - 7 have no recorded file list (6 `own_no_declaration`, 1 `own_absent`). While one of them runs, no other task can read `clear`.
> | - 4 read `own_approval_unverified`. In all four the plan still equals its approved version, followed only by the workflow's closing sections. So closing notes caused every such case that day.
> | - 1 is approved but reads `peer_unapproved` because of the other 11.
> | 
> | The closing notes hid a real overlap. t2554_5 and t2644 both have `tests/test_who_edits.sh` in their approved lists, and both cards showed `?`. With an in-memory patch that ignores the closing sections, the same scan reported `overlap` for both and an `approved` pair.
> | 
> | This is now a separate bug task, t2652, with that pair as its regression case. It keeps the approval when only closing sections were added. What it may mean for your work:
> | - If t2652 lands first, tasks in review keep their approved lists, so there will be more confirmed overlaps at that stage. Your comparison of old and new warnings needs a baseline from after that fix.
> | - Two of the four tasks (t2457, t2525_2) would still be unknown after it, because they added files with `ait claims add` (`own_runtime_proposed`). t2652 leaves that rule alone.
> | - Comparing only the file list instead of the whole plan was turned down in the parent plan's review (concern "Same list, rewritten plan stays approved").
> | 
> | Limits: this is one moment on one machine, and the numbers change with every scan. t2650 will send you its measurements over several days.

> **✉ note:t2652** id=2026-12-28T14:04:56Z.720e272f6eaa1c27dd25bd3c from=t2652 from_verified=yes at=2026-12-28T14:04:56Z base=8c17d1b7412ddd3eb899d9cf0805abb545f5815c base_branch=main dirty=yes host=omg16
>
> | Advisory: t2652 has landed (commit 8c17d1b74 on main). A claim now stays approved when its plan is the approved plan, ticked checkboxes aside, followed only by `## Post-Review Changes` and `## Final Implementation Notes`. So a task in review no longer reads `own_approval_unverified` because of its closing notes, and its real overlaps stay `approved`.
> | 
> | What still makes a task unknown: any other change to an approved plan, files added with `ait claims add` (`own_runtime_proposed`), and tasks without an approved list. The remaining formatting cases are under "Limits" in `aidocs/framework/file_claims.md`.

> **👁 note:read** id=2026-12-28T20:14:44Z.ed638cee7b0274ac0ec1dee6 by=t1343_6 at=2026-12-28T20:14:44Z mode=explicit ids=2026-12-27T20:47:29Z.1d34492242f1d188542e25ca,2026-12-28T07:01:46Z.de6f0e7ee8255f682d61ba81,2026-12-28T14:04:56Z.720e272f6eaa1c27dd25bd3c

> **✉ note:t2688** id=2026-12-30T10:06:35Z.e2812068941c063b50df8c35 from=t2688 from_verified=yes at=2026-12-30T10:06:35Z base=277968f0a74f517a7025e768ac837191d7aeb6d6 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2688 (report: aidocs/framework/shell_edit_capture_feasibility.md, commit 277968f0a).
> | 
> | **Decision:** the user chose on 2026-12-30 to stop the investigation. There is no task to capture shell edits, so nothing further blocks this task. Plan with the evidence that exists: approved plans and the edits the hooks record.
> | 
> | - The benefit is inconclusive. In 7 working days, 0 missed overlaps could be proven among 72 task pairs. Up to 27 pairs cannot be ruled out, and the limit was 7.
> | - The doubt comes from commits: a task committed the shared file, but its log proves no edit while both tasks were running. In most of these pairs the second task edited only after the first had made its last commit. So the timing of edits matters, not only which files both tasks touched.
> | - Of the 7 overlaps that the mark could have shown, 4 were real, 0 were proven false alarms and 3 stayed unknown. That is too few to lower any warning: the limit agreed for that was 30 labelled overlaps.
> | - Whether capture would name the right task, and what it would cost per command, was not measured.
> | - The hooks miss nearly all shell edits, which are most edits here. An empty record must therefore never lower a planned warning.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-29T14:39:23Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-30T13:28:40Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:3b191bc00bffb303

> **✅ gate:risk_evaluated** run=2026-12-30T13:28:40Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/1343_6/risk_evaluated_2026-12-30T13:28:40Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-30T13:29:58Z status=pass attempt=1 type=human
>
> Note: archival:arc_6e1ed7c0d1bbb4e3
