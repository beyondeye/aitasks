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
updated_at: 2026-12-28 09:00
---

## Origin

Risk-mitigation ("after") follow-up for t1343_3, created at Step 8d after implementation landed.

## Risk addressed

Most cards show `?` until more tasks carry approved lists.

- Most cards will show `?` until more tasks carry approved lists: 15 of 15 today. Users may learn to ignore the mark · severity: medium

## Goal

Minimonitor marks each agent card with the declared file overlap of its task. A dim `?` means unknown. If nearly every card shows `?`, users stop looking at the mark, and a real overlap goes unnoticed.

After about a week of use (the mark landed on 2026-12-27, so not before 2027-01-03), count how often cards show `?` and why. Then recommend whether to relax a rule or leave it as it is. This task measures and recommends. A rule change is a separate task.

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
3. For `own_approval_unverified`, find out why in each case. The reason alone cannot tell: the plan may never have been approved, or it changed after its approval, for example because notes were added.
4. For `peer_unapproved`, count how many tasks stand in the way and what they are doing. One live task that is still planning is enough to prevent "clear" for everyone.
5. Also count real overlaps (`⇄` and above). For each, check whether both tasks really edited the shared file.
6. Compare the options and recommend one: leave the rules, compare only the plan's file list instead of the whole plan when checking the approval, or treat a peer that is still planning differently. State for each what a user could then be told wrongly.

## Limits

- "Clear" shows as an empty space, so a relaxed rule must never turn a real unknown into "clear".
- t1343_6 plans to use observed edits for the same levels. Send it the measurements with `./ait note`, and do not decide here what it owns.
- A count of `?` marks says how often the mark is silent. It does not say how accurate the warnings are.
