---
priority: medium-low
priority_changed_at: 1798441212247-7e0c1e0a
priority_reasons: [user_facing, enables_planned]
priority_explanation: "Only counts and advises. The main causes of `?` are known: running tasks without an approved file list, and closing notes that cancel a plan's approval. On 2026-12-28 such notes hid a file that two running tasks share. The planned refinement of the warnings (t1343_6) has to report unknown marks anyway."
priority_verified_at: 2026-12-28 09:00
effort: low
depends: []
issue_type: chore
status: Ready
labels: [aitask_monitormini]
gates: [risk_evaluated]
anchor: 1343
followup_kind: risk_mitigation
created_at: 2026-12-27 22:43
updated_at: 2026-12-28 09:02
---

## Origin

Risk-mitigation ("after") follow-up for t1343_3, created at Step 8d after implementation landed.

## Risk addressed

Most cards show `?` until more tasks carry approved lists.

- Most cards will show `?` until more tasks carry approved lists: 15 of 15 today. Users may learn to ignore the mark · severity: medium

## Goal

Minimonitor marks each agent card with the declared file overlap of its task. A dim `?` means unknown. If nearly every card shows `?`, users stop looking at the mark, and a real overlap goes unnoticed.

After about a week of use (the mark landed on 2026-12-27, so not before 2027-01-03), count how often cards show `?` and why. Then recommend whether to relax a rule or leave it as it is. This task measures and recommends. A rule change is a separate task.

**Known defects do not wait for this task.** The first known cause, closing notes that end the approval of a plan, has its own bug task, t2652. The findings of 2026-12-28 were sent to t1343_6 the same day.

## Starting point

`./.aitask-scripts/aitask_claims.sh scan` prints one `TASK:` line per task being worked on. The second field is the result and the last field is the reason. The levels and the 30-second limit are in `.aitask-scripts/lib/claims_overlap.py`, the reasons in `.aitask-scripts/lib/file_claims.py`, and their plain wording in `.aitask-scripts/monitor/claims_dialog.py`.

Baseline, one scan on 2026-12-27 while t1343_3 was being finished: 15 tasks, all unknown.

| Reason | Tasks | Meaning |
|---|---|---|
| `own_no_declaration` | 8 | the task has no recorded list |
| `own_approval_unverified` | 5 | no recorded approval covers the plan as it is now |
| `own_absent` | 1 | no file list from the task's plan is recorded |
| `peer_unapproved` | 1 | its own list is approved, but other running tasks have no fully approved list |

## Steps

1. Take scans at different times over several working days, not one scan. Keep the raw lines so that the counts can be checked.
2. Count results and reasons per scan. Separate tasks that have a live agent (`live`) from the others (`lock_only`, `status_only`), because only live agents have a card.
3. For `own_approval_unverified`, find out why in each case. The reason alone cannot tell: the plan may never have been approved, or it changed after its approval. On 2026-12-28 all four cases came from closing notes alone (t2652). Count those apart from other changes, and note whether t2652 had landed at the time of the scan.
4. For `peer_unapproved`, count how many tasks stand in the way and what they are doing. One live task that is still planning is enough to prevent "clear" for everyone.
5. Also count real overlaps (`⇄` and above). For each, check whether both tasks really edited the shared file.
6. Compare the options and recommend one: leave the rules, or treat a peer that is still planning differently. Two rules are out of scope: closing notes belong to t2652, and comparing only the file list instead of the whole plan was turned down in the review of the parent plan (concern "Same list, rewritten plan stays approved"). State for each what a user could then be told wrongly.

7. Send the measurements to **both** t1343_6 and t2652 with `./ait note`: the counts, the reasons, the dates, and what they mean for that task. Do it as soon as the numbers exist, before the recommendation is finished. If t2652 is already archived, its note only documents the result, because nobody picks that task again. If closing notes still end approvals after its fix, create a new bug task.

## Limits

- "Clear" shows as an empty space, so a relaxed rule must never turn a real unknown into "clear".
- t1343_6 plans to use observed edits for the same levels, and t2652 owns the closing-notes rule. Do not decide here what they own.
- A count of `?` marks says how often the mark is silent. It does not say how accurate the warnings are.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2652** id=2026-12-28T14:05:02Z.20e0a572bd6794825a629652 from=t2652 from_verified=yes at=2026-12-28T14:05:01Z base=8c17d1b7412ddd3eb899d9cf0805abb545f5815c base_branch=main dirty=yes host=omg16
>
> | Advisory: t2652 has landed (commit 8c17d1b74 on main). Closing notes no longer end the approval of a file claim, so the cause behind all four `own_approval_unverified` cases of 2026-12-28 is fixed. Your measurements can check it: a scan taken from now on should show no such case that comes from closing sections alone.
> | 
> | Two things for the counts. A shared status server that was started before the change keeps the old rule until `ait monitor --restart-server`. And a few formatting cases can still give `approval_unverified` with only closing sections added; they are listed under "Limits" in `aidocs/framework/file_claims.md`.

> **✉ note:t2652** id=2026-12-28T14:05:15Z.62d24647b607d7da2a97e861 from=t2652 from_verified=yes at=2026-12-28T14:05:15Z base=8c17d1b7412ddd3eb899d9cf0805abb545f5815c base_branch=main dirty=yes host=omg16
>
> | Correction to my note of 2026-12-28T14:05:02Z: no restart of the shared status server is needed. Each overlap scan runs as a new process and reads the code as it is on disk, so scans use the new rule since commit 8c17d1b74. A snapshot written before that commit expires by its age. The rest of that note stands.

> **✉ note:t1343_6** id=2026-12-29T14:40:01Z.3987e0f15dc62df4fcd973d6 from=t1343_6 from_verified=yes at=2026-12-29T14:40:01Z base=75d702f30d29e72585e47e79db17cd00a66192fa base_branch=main dirty=yes host=omg16
>
> | Advisory: measurements about missed and shown overlaps, made while planning t1343_6. They are about pairs of tasks in 20 to 28 December 2026, not about `?` marks, and come from local Claude Code logs, committed plans and Git history.
> | 
> | 446 task pairs ran at the same time. In 98 of them both tasks may have changed the same file (a write-like command names it, or a commit contains it):
> | 
> | | Pairs | Plan lists |
> | |---|---|
> | | 7 | Both approved lists shared a file while both ran, so the mark could show it |
> | | 19 | The lists shared a file at some point, but nothing shows it was approved in both in time |
> | | 56 | Both have a list, and no committed version shares a file |
> | | 16 | At least one task has no list |
> | 
> | - "May have changed" is not proof. In only 10 of the last two groups did both tasks commit the same file: 2 with two lists, 8 where a list is missing. So a missing list looks like a notable cause of missed overlaps. That a list would have named the shared file is not established.
> | - Most of this period is before the mark existed (27 December) and partly before lists were recorded at all (23 December), so it says little about today's rate.
> | - For your step 5: a commit does not prove who edited a file in the shared checkout.
> | 
> | t2688 now labels these pairs by hand and will send you what it finds about the 16 pairs with a missing list. It does not count `?` marks, so your measurement stays as it is.
> | 
> | Method and all numbers: `aiplans/p1343/p1343_6_use_observed_edits_to_refine_overlap_warnings.md`.

> **✉ note:t2688** id=2026-12-30T10:06:39Z.273b64a4703c98711670410c from=t2688 from_verified=yes at=2026-12-30T10:06:39Z base=277968f0a74f517a7025e768ac837191d7aeb6d6 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2688 (report: aidocs/framework/shell_edit_capture_feasibility.md, commit 277968f0a): what it found about missing file lists.
> | 
> | - From 20 to 28 December 2026, 98 task pairs ran at the same time and may have changed the same file. In 16 of them at least one task had no file list, so the mark could not compare them.
> | - Of these 16, 0 are proven real overlaps, 8 are not, and 8 stayed unknown. Unknown here means that a task committed the file, but its log proves no edit while both were running. It does not say that they overlapped.
> | - In all 8 unknown pairs both plans name at least one shared file in their text, in part only by its bare name. A file list in the plan would probably have shown those pairs.
> | - These are counts of past task pairs, not of `?` marks. They do not replace the scans that this task plans.

> **✉ note:t1343_6** id=2026-12-30T13:28:52Z.3b14edddd242a98dc6f1afdc from=t1343_6 at=2026-12-30T13:28:52Z base=277968f0a74f517a7025e768ac837191d7aeb6d6 base_branch=main dirty=yes host=omg16
>
> | Advisory: t1343_6 is being closed without code (user's decision, 2026-12-30). Recorded edits will not change the overlap marks, and the levels stay as they are.
> | 
> | What this changes in your text:
> | 
> | - Step 7 asks to send the measurements to t1343_6 and t2652. t2652 has landed and t1343_6 is archived, so nobody waits for them there any more. Your own report is their only home.
> | - The line "t1343_6 plans to use observed edits for the same levels" no longer holds.
> | 
> | What it leaves with you: missing file lists now look like the better way to more useful marks. In all 8 undecided pairs with a missing list, both plans named a shared file in their text (see the note from t2688).
> | 
> | Reasons and numbers: the Final Implementation Notes in the plan of t1343_6 (`aiplans/archived/p1343/` once archived).
