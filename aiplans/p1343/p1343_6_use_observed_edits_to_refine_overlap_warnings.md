---
Task: t1343_6_use_observed_edits_to_refine_overlap_warnings.md
Parent Task: aitasks/t1343_parallel_agent_file_conflict_advisory.md
Archived Sibling Plans: aiplans/archived/p1343/p1343_1_claim_store_and_scan.md, aiplans/archived/p1343/p1343_2_plan_file_list_workflow.md, aiplans/archived/p1343/p1343_3_minimonitor_overlap_mark.md, aiplans/archived/p1343/p1343_4_manual_verification_auto.md, aiplans/archived/p1343/p1343_5_status_server_overlap_results.md
Base branch: main
Output branch: main
plan_verified: []
---

# t1343_6: Use observed edits to refine overlap warnings

**Do not implement from this plan.** It approves an investigation and its limits. t1343_6 gets a new planning pass afterwards, based on the result.

## Context

Minimonitor marks an agent card when its task and another running task list the same files (`⇄`, `⇄⇄`, `⇄⇄⇄` by number of files). The mark compares plans only. t1343_6 is meant to add the edits that the capture hook records (`ait who-edits`), so that real shared edits missing from the plans show up too.

The hook reports only `Edit` and `Write` calls, and agents here change most files through shell commands. So first find out what evidence can be had, and whether it would show overlaps that today's mark misses. Until then, no warning changes.

### What approving this plan does now

1. Save the candidate list for part 1 and the script that produced it, only on this machine, and check them against the hash below.
2. Create the task `shell_edit_capture_feasibility` with the sections "The investigation" and "Candidate list" as its description. t1343_6 depends on it.
3. Send the measurements as notes to t2554_6 (reports capture coverage) and t2650 (counts real overlaps and `?` marks).
4. Set t1343_6 back to `Ready` and release it.

No code changes in this session.

## What was measured

Local Claude Code logs, plans and Git history up to 28 December 2026. Counts only. Codex sessions are not included.

| Question | Result |
|---|---|
| Committed files (per task) with any `Edit`/`Write` call, since 10 Dec | 299 of 1,798 (17 %) |
| Shell commands since 20 Dec | 12,323, of which 1,902 look like writes. `Edit`/`Write` calls: 154 |
| Files that two running tasks both touched, as the hook would see it | 0 |
| Pairs running at once after both lists were approved, and those that planned a shared file | 96, of which 7 |
| Time in which those 7 planned overlaps sat untouched (rough) | 69 of 3,187 minutes |
| Time until the same task edits the same file again | 90 % within 27 min, 95 % within 149 min |

How many task pairs could today's mark have missed? From 20 to 28 December, with commits on 7 days:

| Task pairs | Pairs | Files | Both committed one of the files |
|---|---|---|---|
| Running at once | 446 | | |
| Of these, both may have changed the same file | 98 | 212 | 32 |
| - **Two lists:** no committed version of the two lists ever shared a file | 56 | 75 | 2 |
| - **Missing list:** at least one task has no list | 16 | 59 | 8 |
| - **Unclear:** the lists shared a file at some point, but nothing shows that it was approved in both lists while both tasks ran | 19 | 52 | 16 |
| - **Could be shown:** both approved lists shared a file while both tasks ran, with at least 86 minutes left | 7 | 26 | 6 |

**What this supports**

- Missed activity looks like the better opportunity, but nothing is proven yet. The 72 pairs with two lists or a missing list are candidates, and only 10 have the stronger hint of a common committed file.
- Reducing planned warnings has little to gain here: the 7 overlaps were almost never idle.

**Corrections to the earlier drafts**

- "At most 38 files" (first draft) was no upper limit. It counted only files that both tasks had committed.
- "308 files in 144 pairs" and "5 files never shown" (second draft) were wrong too. The count included framework scripts that a command only ran, and left out some files that both tasks committed. The table above replaces both.
- "154 against about 1,735" compared repository edits with shell writes to any place, scratch files included.
- Commits are a poor measure of activity: of 1,129 files that a task's commands named, that task never committed 513. Some were only mentioned, others changed and reverted. The logs alone do not separate these.

## The investigation

Task `shell_edit_capture_feasibility`, for Claude Code first. It builds no product code. The limits below are fixed before any measurement and do not change afterwards. They are proposals, so change them at approval if they do not fit.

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

## The three issues in the first draft

**1. Uncertain writers.** `name_task(entry, None, None)` returns at most `probably`, and on that path it does not even report that the session record names another task. Any later design has to keep these apart:

| Evidence | Shown as |
|---|---|
| Lock and session record name the same task | `probably t42` |
| They name different tasks, or there is no session record | Uncertain, with the reason |
| No single task held a lock | An edit without a task |

Minimonitor never says "confirmed". That needs a remote lookup and stays in `ait who-edits --fetch`. The replays score the first two groups separately, and that decides which of them may name a task on a card.

**2. Coverage.** One recorded edit proves that this edit happened, and nothing about other edits. The idea "capture is proven for this task" is dropped. Missing edits never lower a warning or clear a card.

**3. Ground truth.** Journals from controlled replays and commands labelled by hand replace commits. Commits remain only as a cross-check.

## What is decided now, and what stays open

**Fixed for any later design,** from the task and the measurements:

- Warnings stay advisory. They never permit, block or stop anything.
- Planned overlaps still show before the first edit, at today's levels.
- Missing evidence never clears or lowers a warning.
- Separate checkouts are at most a possible merge conflict. Finer rules belong to t1344.
- Card, pinned card, counter and `O` details use one result from the shared service, without extra scans per card or monitor.

**Open until the result is in.** These are ideas from the first draft, not commitments:

| Idea | Depends on |
|---|---|
| A higher level while a shared file is being edited, and its symbol | Benefit and attribution |
| 30 minutes as "recent" | Labelled edits. The 27 minutes come from `Edit`/`Write` calls only |
| Lower urgency for untouched planned files | Part 4 |
| Output format, snapshot and files to change | The smallest version that is worth building |

This costs a second planning pass. In return, no rules are built on evidence that may not exist.

## Files to change

- none

## Verification

- The saved candidate list has 212 lines and the hash from this plan.
- The new task contains all four parts with their limits and the section "Candidate list", and t1343_6 lists it under `depends`.
- `NOTE_APPENDED:` is reported for t2554_6 and t2650.
- t1343_6 is `Ready`, its lock is released, and no source file was changed by this session.
- The later implementation pass follows task-workflow **Step 9 (Post-Implementation)**. This session ends before it.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: high
- It is not known whether edits can be recorded well enough to show overlaps that the plans miss. So far there are only candidates: 72 task pairs, 10 of them with a file that both tasks committed · severity: high · → mitigation: t2688
- The limits are judgements. One set wrongly could stop a useful capture or justify a useless one. The report shows the numbers beside each limit, and the user decides · severity: medium · → mitigation: t2688
- The logs for part 1 probably start to disappear on 19 January 2027. After that, more pairs become unknown and the result less certain · severity: medium · → mitigation: t2688

### Planned mitigations
- timing: before | name: shell_edit_capture_feasibility | type: chore | priority: medium-high | effort: medium | inline_risk: high | added_complexity: high | addresses: unknown whether edits can be recorded well enough to help | desc: Measure whether capturing shell edits would show real overlaps that today's mark misses, whether it names the right task, and what it costs per command. Limits, method and decision table are in the sections "The investigation" and "Candidate list" of the t1343_6 plan and are copied into the task. Creates a capture task only if the benefit justifies it and the user agrees. | created: t2688

## Final Implementation Notes

- **Actual work done:** None in code. The user closed this task on 2026-12-30, after t2688 ended. The overlap marks in minimonitor stay as they are: they compare approved file lists only.
- **Why it was closed:**
  - **Missed overlaps:** t2688 could prove none in seven working days. Up to 27 task pairs cannot be ruled out, so the benefit is inconclusive, not absent. The user stopped that investigation, so shell edits will not be recorded.
  - **Recorded edits:** the hook recorded 6 edits by 5 tasks from 28 to 30 December, all named by lock and session record. No file was edited by two tasks, so these records would not have changed any mark.
  - **Lower warnings:** 30 labelled planned overlaps were agreed as the minimum. There are 7: 4 real, 3 unknown, no proven false alarm.
- **Deviations from plan:** The plan expected a new planning pass after t2688. The user closed the task instead of planning a small version or waiting for t2650.
- **Not delivered:** all acceptance points of the task. No warning was raised or lowered from recorded edits, and nothing was compared in a replay.
- **When to look at this again:** if recorded edits show two running tasks changing the same file that their lists do not share, or if shell edits get recorded after all. "What is decided now, and what stays open" above then still holds, and so does the table of uncertain writers.
- **Better lever for now:** missing file lists. In all 8 undecided pairs with a missing list, both plans named a shared file in their text. t2650 covers this.
- **Files added during implementation:** None
- **Issues encountered:** None
- **Upstream defects identified:** None
