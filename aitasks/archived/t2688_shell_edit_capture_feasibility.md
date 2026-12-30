---
priority: medium-high
risk_code_health: low
risk_goal_achievement: medium
effort: medium
depends: []
issue_type: chore
status: Done
labels: [aitask_monitormini, concurrency]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1343
followup_kind: risk_mitigation
implemented_with: claudecode/opus5_6
created_at: 2026-12-29 16:39
updated_at: 2026-12-30 12:07
completed_at: 2026-12-30 12:07
archival_id: arc_33047216d5fad4c6
---

## Origin

Risk-mitigation ("before") for t1343_6, created at Step 7 from the approved plan's risk evaluation.

## Risk addressed

Unknown whether edits can be recorded well enough to help.

- It is not known whether edits can be recorded well enough to show overlaps that the plans miss. So far there are only candidates: 72 task pairs, 10 of them with a file that both tasks committed · severity: high · → mitigation: shell_edit_capture_feasibility
- The limits are judgements. One set wrongly could stop a useful capture or justify a useless one. The report shows the numbers beside each limit, and the user decides · severity: medium · → mitigation: shell_edit_capture_feasibility
- The logs for part 1 probably start to disappear on 19 January 2027. After that, more pairs become unknown and the result less certain · severity: medium · → mitigation: shell_edit_capture_feasibility

## Goal

Minimonitor marks tasks whose plans list the same files. t1343_6 is meant to add the edits that agents really make, but the capture hook sees only `Edit` and `Write` calls, and agents here change most files through shell commands. Measure whether capturing shell edits would show real overlaps that today's mark misses, whether it names the right task, and what it costs per command. Create a capture task only if the benefit justifies it and the user agrees.

**Do part 1 before 19 January 2027.** The logs it needs probably start to disappear then.

The full measurements, corrections and the rules for any later design are in the plan `aiplans/p1343/p1343_6_use_observed_edits_to_refine_overlap_warnings.md`. How reliably an edit can be tied to a task today is in `aidocs/framework/edit_hook_feasibility.md` and `aidocs/framework/edit_attribution_evaluation.md`.

When the decision is made, send it to t1343_6 with `./ait note`, whatever it is.

## Starting numbers

How many task pairs could today's mark have missed? From 20 to 28 December, with commits on 7 days:

| Task pairs | Pairs | Files | Both committed one of the files |
|---|---|---|---|
| Running at once | 446 | | |
| Of these, both may have changed the same file | 98 | 212 | 32 |
| - **Two lists:** no committed version of the two lists ever shared a file | 56 | 75 | 2 |
| - **Missing list:** at least one task has no list | 16 | 59 | 8 |
| - **Unclear:** the lists shared a file at some point, but nothing shows that it was approved in both lists while both tasks ran | 19 | 52 | 16 |
| - **Could be shown:** both approved lists shared a file while both tasks ran, with at least 86 minutes left | 7 | 26 | 6 |

From 20 December on, agents ran 12,323 shell commands, of which 1,902 look like writes, against 154 `Edit` and `Write` calls. The hook would have shown no file that two running tasks both touched.

## The investigation

Task `shell_edit_capture_feasibility`, for Claude Code first. It builds no product code. The user approved the limits below on 2026-12-29, before any measurement. They do not change afterwards.

**What counts as a change, in all parts:** after the command, the file's content or name is different, or the file is new or gone. Writing identical content is not a change. A change that is reverted later still counts.

### 1. Benefit: how many real overlaps does today's mark miss?

This comes first, because it needs no capture mechanism and can end the investigation early.

**What is counted:** task pairs, not files, because the mark warns about a pair. One pair alone has 32 files.

**No sample.** Label all 72 pairs in the groups "two lists" (56) and "missing list" (16), in this order. This leaves no sampling error to estimate, only the unknowns. "Candidate list" below defines the groups.

**Step 1: label each task and file** from the session log.

| Label | Needs |
|---|---|
| Changed it | The task's own command shows the change: an `Edit` or `Write` whose logged result has a difference or a new file, text appended to the file, a successful rename or deletion, or a replacement that itself checked or reported the change |
| Did not change it | The log shows that the file was only read, run or mentioned, that the command failed before writing, or that the content was identical |
| Unknown | Everything else, such as conditions, replacements that may have matched nothing, scripts or generators without visible results, and missing output. Also a shell command that overwrites a file (`cat >`, `write_text`) without showing that the content differed |

The logs keep the difference for every successful `Edit` and `Write`, so identical content is visible there. For shell commands it usually is not, and a successful overwrite alone proves no change. These cases count only at the high end of the range. Look at one more closely only if it could change the result, and only with what the log already contains.

A later diff, a later read or a commit is not proof. In a shared checkout the change can come from another task. Without a link to this task's own command, the label stays unknown.

**Step 2: judge each pair.**

- **Real:** both tasks changed the same file, in the same checkout, while both were running. One such file is enough.
- **Not real:** for every file, at least one of the two did not change it, or they changed it in different checkouts or at different times.
- **Unknown:** all other pairs.

**Step 3: work out the range** of missed pairs, twice.

| Calculation | Low end | High end |
|---|---|---|
| Two lists only (56 pairs) | Real pairs | Real and unknown pairs, plus the unclear ones |
| With missing lists (72 pairs) | Real pairs | Real and unknown pairs, plus the unclear ones |

The unclear ones are the 19 pairs from the table above. They count only at the high end. A pair leaves this group only with evidence that the shared file itself was in both approved lists in time. That holds for the 7 pairs that the mark could show, so they are in neither end. Label them only if that could change the result: a pair found not real leaves the high end, any other stays. Past locks, approvals and monitor states are not reconstructed.

**What the low end means:** the mark could not show these pairs according to every plan version that was committed. A list that was changed without a commit, or a file added with `ait claims add`, would not be visible here. The report states this beside the result.

**Step 4: compare with the limit,** which is one missed pair per working day, so 7 pairs in these 7 days. Below that, a hook on every shell command does not pay off.

| Result of one calculation | When | Example |
|---|---|---|
| Reached | The low end is at least 7 | 8 real |
| Missed | The high end is below 7 | 2 real, 1 unknown, 3 unclear left |
| Inconclusive | Anything else | 3 real, 5 unknown, 19 unclear: 0.4 to 3.9 per day |

Both results are reported, and together they decide:

- **Benefit reached:** already with two lists only.
- **Benefit missed:** missed in both calculations.
- **Inconclusive:** everything else, including a result that changes when the missing lists are added. The report then shows which pairs cause the change, and whether those plans name the shared file anywhere. If they do not, adding a list would probably not have helped. There is no recommendation against capture before this is explained.

The findings on missing lists also go to t2650. An inconclusive result is quite possible with old logs.

**Known gap:** a file that a script changed, that no command names and that was never committed is not among the candidates. "Missed" therefore holds only for changes the logs or commits can show, and the report says so.

### 2. Attribution: is the named task right?

Controlled replays in a scratch repository. Scripted writers keep a journal of every change they make, and this journal is the truth, not the commits.

- **Writes:** in-place edits, scripts, generators, formatters, background commands, renames, deletions.
- **No change:** commands that only mention or read a file, writes of identical content, commands that fail before writing.
- **Afterwards:** changes reverted by hand and by Git, partial and full commits, a commit made by the other task.
- **Together:** two writers in one checkout with overlapping commands, on the same file and on different files. Also the same path in a shared checkout and in a task's own worktree.
- **Identity:** no lock, two locks, an outdated session record, a handover, an ended session.

Test at most three mechanisms: files named in the command that changed while it ran, Git status before and after the command, and both combined. All of them run on the same replays, and each is scored on its own. The main danger is another agent's edit that falls into the same time window.

The records are compared with the journal in both directions: was every edit recorded, and does every record belong to an edit?

**Outcome per edit.** Every edit in the journal gets exactly one, and all of them count in the total. An edit is a change as defined above.

| Outcome | Meaning |
|---|---|
| Wrong task | Any record of this edit names a task that did not make it |
| Right task | Recorded, and only the right task is named |
| Without a name | Recorded, but no task is named |
| Missed | Not recorded at all |

**Outcome per record.** A record is supported when the journal shows a change of that file, in that checkout and in the time the record covers, by the task it names. Without a name, a change by anyone is enough.

| Unsupported record | Effect |
|---|---|
| Names a task | Counts as a wrong name, also when nobody changed the file. It would cause a false warning |
| Without a name | Reported separately with its cause, no failure |

This matters in practice: today's edit hook reports a write of identical content as an edit.

**Limits per edit and record,** with at least 100 edits made while the other writer is active, and at least 30 commands that change nothing:

- No wrong name, neither for a real edit nor in an unsupported record.
- At least 70 % of all edits have the outcome "right task".
- The other 30 % may be without a name or missed. Missed edits are allowed because a missing edit never clears or lowers a warning. The report shows both shares separately. For example, 80 right and 20 missed reaches the limit.

**Shared files, scored in the same replays.** A mechanism can do well on single edits and still fail where two tasks change one file. So take every case in which the journals show both writers changing the same file in the same checkout, at least 30 in total, and count:

| Outcome | Meaning |
|---|---|
| Found | At least one edit of each writer is recorded with the right task |
| Uncertain | Both writers' edits are recorded, but at least one writer only without a certain name |
| Missed | At least one writer's edits are not recorded at all |

A wrong name in such a case already rules the mechanism out through the limits above.

**Limit per shared file:** at least half are found. Below that, capture is not recommended, even if the limits above are reached. Uncertain and missed cases are reported separately, with their causes.

**What these limits mean.** They are practical minimums, not statistics. Scripted cases repeat each other, and edits made at the same time can fail together, so the results give no error rate for real use and are not applied to the historical pairs from part 1. The report therefore lists what the cases consist of: how many of each kind of write, how many commands without a change, with overlapping commands or not, and how many edits per writer.

Finally, check the best mechanism with real agents: at most 20 turns with a small model, and only after the user agrees to the cost.

### 3. Overhead

- **Per shell command:** at most 175 ms at the 95th percentile. This is a proposed budget.
  - **What decides:** the mechanism's own run time per command, before and after it together, because the agent waits for it. Measure it offline in a copy of this repository, 200 runs each for a command that changes nothing, one file and many files. Each of the three must stay within the budget.
  - **For comparison:** the edit hook's own run time had a 95th percentile of 175 ms, measured the same way in the first probe. Live, edits took 204 ms with it and 21 ms without at the 95th percentile. That gap of 183 ms compares two distributions and is not the 95th percentile of the added time. Live times of the new mechanism are reported, but do not decide.
- **Monitor refresh:** not judged here, because this investigation changes nothing in the monitor. The existing limits bind any later implementation: one scan per checkout every 15 to 20 s, the same number of scans, parses and lookups at 1, 30 and 90 subscribers, and at most 10 ms more at the 95th percentile of the refresh time. The last one is still unresolved at 30 and 90 subscribers in `results_overlaps.md`, and the implementation has to measure it again.

### 4. Planned warnings, evaluated separately

Count how often a planned overlap was a false alarm, labelled in the same way as in part 1. Unknown ones are listed, but do not count as evidence. This does not affect the capture decision. **Warning levels stay as they are** unless at least 30 labelled planned overlaps show that a proposed rule never lowers a real one. There are 7 today.

### Decision

The benefit (part 1) is one verdict for all mechanisms. Each mechanism is then judged on its own against three limits: edits and records, shared files (both part 2) and time per command (part 3).

| A mechanism | When |
|---|---|
| Passes | It reaches all three limits itself |
| Fails | It misses at least one. One wrong name is a miss, however few cases there are |
| Stays open | It misses none, but at least one limit is inconclusive or not measured, because there were too few cases or the runs were disturbed |

Limits reached by different mechanisms are never added together, and one that fails does not rule out another.

**After part 1**

| Benefit | Next step |
|---|---|
| Reached | Go on with part 2 |
| Missed | Recommend stopping. No capture task. Plan t1343_6 with the evidence that exists, or close it |
| Inconclusive | Pause and show the range and the reasons. The user chooses: stop, label the sessions since 29 December the same way, or go on with part 2 |

**After parts 2 and 3**

| Mechanisms | Benefit reached | Benefit not reached, but the user chose to go on |
|---|---|---|
| At least one passes | Propose a capture task for the simplest one that passes. It blocks t1343_6 only if the user agrees | Report "technically possible, benefit not shown". No proposal. The user chooses: stop, collect more evidence of the benefit, or explicitly ask for a capture task anyway |
| None passes, at least one stays open | No recommendation yet. Report what is missing and why. The user chooses: stop, measure that part again, or go on with the gap written down | The same, and the report names both gaps |
| All fail | No capture task. Report what evidence without a name could still show | The same |

The report always gives two separate verdicts, one for the benefit and one for each mechanism. A technical success never changes the benefit verdict. Only more labelled pairs can do that, with the same limit of one missed pair per working day, over all days labelled. If the verdict changes, the column for the new verdict applies.

The user decides in each case. The investigation is complete when the benefit, and each limit for each mechanism, is marked reached, missed, inconclusive or not measured with the reason, the report is in `aidocs/framework/`, and the decision is recorded. There is one round of measurement. A second one needs the user's agreement.

## Candidate list

The list has 212 lines, `group|task|task|file`, and no log content. It is saved with its script in `.aitask-gates/1343_6/` (`overlap_candidates.txt` and `overlap_candidates.py`), which Git ignores and the framework does not delete. SHA-256 of the sorted lines: `dacc46cdc59aebf2dc71d31812eded889e072462ddd77552fbb9d3ab5a310abb`.

**How it was made**

- **Period:** 20 December 2026 00:00 to 29 December 2026 00:00 UTC.
- **Fixed versions:** repository `75d702f30d29e72585e47e79db17cd00a66192fa`, task data `e05556b267bc1f81135cb90a6e086b701ba7babf`.
- **Sources:** this project's Claude Code logs, subagents included, and commits whose subject ends in `(t<ID>)`.
- **Task of a command:** the last `OWNED:<ID>` line before it in the same session.
- **Running:** from a task's first `OWNED:` line to its last commit in the period. A pair runs at once when these times overlap.
- **Files:** tracked in the fixed version, without `aitasks/` and `aiplans/`. A bare file name counts only if it is unique.
- **May have changed a file:** an `Edit` or `Write` of it, a commit with it, or a shell command that names it and contains a write. Writes are `sed -i`, `perl -pi`, `cat >`, `tee`, `write_text`, `.write(`, `open` for writing or appending, and `git mv`, `rm` or `apply`. A file that the command only runs does not count, and neither does `ait`.
- **Lists:** read with `parse_files_section` and compared with `intersection` from `file_claims.py`, so a shared directory counts as an overlap. The final list is the one in the fixed task data. Earlier ones are all versions committed before the pair stopped running at once.
- **Approved list:** a `DECLARED:` line gives the time of an approval and the number of approved files, but not their names. The names come from the last plan version committed before it. If its number of files differs, the approved list counts as not known.

| Group in the list | Rule |
|---|---|
| `shown-possible` (7) | At one moment while both ran, the approved lists of both tasks shared a file |
| `unclear` (19) | Not so, but any two committed versions of the lists share a file |
| `two-lists` (56) | Both have a final list, and no versions share a file |
| `missing-list` (16) | A task has no final list, and no versions share a file |

**Before labelling,** run the script again and compare the counts per group and the hash. If they differ, the saved list stays the reference. The report names the input that changed and the pairs that were added or dropped, and the user agrees before a decision is based on other pairs.

**Do part 1 before 19 January 2027.** Claude Code appears to delete logs after 30 days: the oldest one here is from 29 November. A pair whose log is gone is labelled unknown.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-30T09:12:15Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-30T09:58:45Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-30T10:06:32Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-30T10:07:17Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:27b8b2d852c27fb7

> **✅ gate:risk_evaluated** run=2026-12-30T10:07:17Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2688/risk_evaluated_2026-12-30T10:07:17Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-30T10:07:58Z status=pass attempt=1 type=human
>
> Note: archival:arc_33047216d5fad4c6
