---
Task: t2688_shell_edit_capture_feasibility.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2688: Would capturing shell edits show overlaps that today's mark misses?

## Context

Minimonitor marks tasks whose plans list the same files. t1343_6 is meant to add the edits that agents really make, but the capture hook sees only `Edit` and `Write`, and agents here change most files through shell commands. This task measures whether capturing shell edits is worth it. The user approved the limits, labels and decision tables in the task on 2026-12-29. They stay as they are.

This plan covers part 1 (benefit), part 4 (planned warnings), the report and the decision in full. Parts 2 and 3 (attribution, overhead) run only if part 1 allows it or the user chooses to go on. They get their own detailed design then, for the user to approve before anything is run. No product code changes.

### Checked while planning

- `overlap_candidates.py` run again: 212 lines, all four groups and the hash match. The saved list is valid.
- The 72 pairs involve 205 combinations of task and file. 47 of them occur in several pairs, one in up to 5.
- The candidate script sees only part of the evidence: 506 matches in 349 commands. A search for the bare file names finds 2,781 matches in 1,567 calls, and 154 of the 205 combinations gain at least one command that may write. The candidate list stays fixed, but the labels need the wider search.
- For 45 of the 205 there is only a commit. Under the approved rules that proves nothing, so they start as unknown. The wider search may still find the command.
- Of 1,356 logged shell writes that name a repository file, 882 contain an `assert`. Many replacements therefore check themselves and can be proven.
- Logs of the whole period are still there, back to 29 November.

## How the approved rules are applied

The task text leaves these points open. The user settled the first one on 2026-12-29. The others can still be made clearer in the trial below, and are frozen before the first real label:

1. **"While both were running":** both changes lie between the later start and the earlier end of the two tasks. Pairs where one task changed the file before the other started do not count as real and are listed separately. The report says whether they would change the verdict.
2. **A checked replacement counts as a change** only if all of this holds: the command tests that the old text is there (`assert old in s`, a count, a printed number of replacements), old and new text differ, the write to this file follows the test without a condition, and the result shows that the write completed. A command that went on without an error to its end, or to a later output, shows that. An error in the write itself, or an output that stops before it, does not.
3. **Success alone is no proof.** Judge the whole call with all its options and its result, for this one working file. The log must show that this call changed its content or its name. What does not decide it stays unknown. Examples, not a list to match against:
   - Usually enough: `git mv`, `rm` without `-f` on a named file, `>>` with literal text, `git apply` with a content hunk for the file.
   - Usually no change to the working file: `git apply --check` or `--stat`, `--cached`, a dry run (`-n`).
   - Options can turn this around: `git apply --check --apply` does apply the patch. `--exclude` or `--include` can leave out this file although its hunk is in the patch, and `--reject` can leave out single hunks.
   - Not enough without more evidence in the same call: `rm -f` (succeeds on a missing file) and `git rm` (succeeds when the file is already gone).
4. **Unknown:** `sed -i` or `perl -pi` without a check, `cat >`, `cp`, `mv` over an existing file, `write_text` without a test of the old text, generators, background commands without output.
5. **"Did not change it" needs the wider search** from step 1: every call of the task that names the file has been read, and none can have changed it in the time window. If the task committed the file after the window began and no change inside it is proven, the answer is unknown, never "did not change it". This also holds for a card without any matching call.
6. **Calls that the user refused, that were skipped, or that failed before writing** change nothing. Commands of subagents belong to the task of their parent session.
7. **Path and checkout** come from the call's working directory, its `cd` and its paths, and are worked out by reading. A match that could mean several files, or an unclear checkout, stays unknown.
8. **Every pair is judged on its own, event by event.** An event runs from its call to its result.
   - Entirely inside the pair's window: it counts. Entirely outside: it does not.
   - Across a boundary, or without a known end (background): unknown for this pair, unless the log proves a narrower time for the change. That time is then entered with the label and used instead.
   - One proven change inside the window is enough, whatever happened outside.

## Steps

### Pre-phase (risk mitigations)

1. [trial_labelling_rules] Try the rules before the first real label.
   - Build `evidence.py` from step 1 first, and run it only for tasks that are in none of the 98 candidate pairs.
   - Pick about 15 logged writes from the same period with a fixed seed, so that each kind occurs: checked replacement, unchecked overwrite, append, script run, and a file that is only mentioned.
   - Add successful calls that change nothing: `rm -f` on a missing file, `git rm` of a file already gone, `git apply --check`, `git rm --cached`, a dry run, and a replacement with identical text. Add their counterparts: `git apply --check --apply`, a patch that excludes the file, and a checked replacement whose write fails. Run each once in a scratch repository, so that the real output is known.
   - Label them all, and make every unclear rule clearer. The approved limits and label definitions do not change.
   - Save the final rules with date and SHA-256 as `.aitask-gates/2688/rules.md`. They are frozen from then on. If a rule must still change later, the report names it, and every label that used it is done again.

### 1. Evidence cards

Write `.aitask-gates/2688/evidence.py`. It reuses the log reader, `named()` and the fixed versions of `.aitask-gates/1343_6/overlap_candidates.py`, and reads the logs with six processes.

- First run the candidate script again and compare the counts and the hash.
- One card per task and file. For each task, search all its `Bash`, `Edit` and `Write` calls for the names of its candidate files, without the filters `WRITES` and `RUNS`. The task of a call is determined as in the candidate script.
- Pair calls and results by call id, as `session_log` in `tests/lib/edit_field_trial.py` does, and count a call id only once.
- Each event shows time of call and result, session, call id, working directory, the statements around the name, the result, and flags for error, background and refused. Calls that look like writes come first, but every event is on the card.
- A match that fits several files appears on each of their cards, marked as ambiguous. Only 8 combinations of task and file name have several candidate files. I work out the real path while reading. No general path resolver is built.
- The candidate script keeps the time windows to itself and drops the commit times. So this script works them out again with the same rules and writes two files without log text to `.aitask-gates/2688/`:
  - `pairs.tsv`: group, both tasks, file, start and end of the common window
  - `commits.tsv`: task, file, commit, commit time
- It stops unless it also finds 446 pairs running at once and a window for each of the 98 candidate pairs. The cards show both kinds of facts too.
- Check the script first with a small made-up log: a relative path after `cd` (`cd .aitask-scripts && sed -i … lib/gate_ledger.py`), a write form that the candidate script leaves out (`cp`), and two calls whose results arrive in the other order.
- Cards contain log text, so they go to the session scratchpad only, never into the repository.

### 2. Label the 72 pairs

- Read the cards in the order "two lists" (56), then "missing list" (16). Judge each event by reading it. The script only collects.
- Write one line per event to `.aitask-gates/2688/labels.tsv`: task, file, call id, start, end, checkout, label, number of the rule used, and two fields that are normally empty: earliest and latest time of the change, filled only when the log proves a narrower time than the call. No log text and no label for the card as a whole.
- `.aitask-gates/2688/verdicts.py` reads exactly three files, `pairs.tsv`, `commits.tsv` and `labels.tsv`, and applies rules 5 and 8. For each pair and each of its files it works out from the single events and commits what each task did in that pair's window. From this it computes the pair verdicts and both ranges.
- It first runs small made-up cases and stops if one is wrong. They are three small files in the same format, read by the same code as the real ones:
  - a real pair, a pair that is not real, an unknown one, and two checkouts
  - a commit without any labelled event, once after the window began (unknown) and once before it (did not change it)
  - one card used by three pairs with different windows, with several edits inside and outside them, so that the same card gives different answers
  - three equal calls across a window boundary: without a proven time (unknown), with one inside the window (counts), and with one outside (does not count)
- Go beyond the card for an unknown pair only if that could change the result.

### 3. Second reading without my labels

One subagent gets the rules and the cards, but not my labels. It reads:

- every card that decides a real pair, and
- 30 other cards, picked at random with a fixed seed.

Where we differ, I read the log again. What stays arguable becomes unknown. The report gives the number of differences and how each ended.

### 4. Verdict on the benefit

| After the 72 pairs | Next |
|---|---|
| At least 7 real pairs with two lists | Reached. The 19 unclear pairs need no labels |
| Real and unknown pairs together below 7 in both calculations | Label the 19 unclear pairs, because they decide between missed and inconclusive |
| Anything else | Inconclusive. The 19 unclear pairs cannot change that |

For pairs with a missing list, also note whether the plan names the shared file anywhere. State the known gaps from the task beside the verdict.

### 5. Planned warnings (part 4)

Label the 7 "could be shown" pairs (26 files) the same way, after the verdict on the benefit is fixed. Report real, false alarm and unknown. With 7 pairs, below the required 30, the warning levels stay as they are.

### 6. Report and decision

Write `aidocs/framework/shell_edit_capture_feasibility.md`:

- the verdict and the decision first
- both ranges beside the limit of 7
- a table of all real and unknown pairs with the deciding file and the reason, and the pairs that are not real counted by reason
- the missing lists, the planned warnings, the second reading, and the gaps
- every limit of parts 2 and 3 marked reached, missed, inconclusive or not measured, with the reason
- the SHA-256 of the label file, which stays on this machine

Add one sentence with a link in `edit_hook_feasibility.md`, where it says that shell edits are invisible.

Then show the user the result and ask:

| Benefit | Question to the user |
|---|---|
| Reached | Go on with part 2, or stop here? |
| Missed | I recommend stopping. Agree? |
| Inconclusive | Stop, label the sessions since 29 December too, or go on with part 2? |

### 7. Only if the user goes on: parts 2 and 3

Return to plan mode, add the detailed design to this plan and get it approved before any run. Fixed already by the task: at most three mechanisms, the replay cases, the minimum numbers and all limits. To reuse:

- the scripted agents, scratch project and time measurement in `tests/lib/edit_hook_live.py` (`Stand`, `ownership`, `bench`)
- the naming rules in `.aitask-scripts/lib/edit_observations.py` (`identity`, `name_task`)

The live check with real agents (at most 20 turns) needs a separate yes to its cost.

### 8. Send the result

- `./ait note` to t1343_6 with the decision, whatever it is.
- `./ait note` to t2650 with the findings on missing lists.
- A capture task needs at least one mechanism that passes all three limits. Then there are two ways to it, as in the approved table: the benefit is reached and the user agrees to the proposal, or the benefit is not shown and the user explicitly asks for the task anyway. If all fail, there is none. If one stays open and none passes, the user chooses between the options that the table gives for that case: stop, measure that part again, or go on with the gap written down.
- Whether a capture task blocks t1343_6 is a separate question to the user.

Then commit, review and archive as in task-workflow **Step 9 (Post-Implementation)**.

## Files to change

- `aidocs/framework/shell_edit_capture_feasibility.md` (new)
- `aidocs/framework/edit_hook_feasibility.md`

The scripts and labels in `.aitask-gates/2688/` are ignored by Git.

## Verification

- The candidate script still prints the approved hash before labelling starts.
- `rules.md` is older than the first line in `labels.tsv`, and its hash is in the report.
- `evidence.py` and `verdicts.py` pass their made-up cases. Putting the old filters back makes the first fail, and one verdict per card instead of per pair makes the second fail.
- Every event on the 205 cards has a label, and all 72 pairs have a verdict of their own. The numbers in the report equal the output of `verdicts.py`.
- The report contains no log text, prompts or session ids.
- `git status` shows only the two report files as changed by this task.
- `NOTE_APPENDED:` is reported for t1343_6 and t2650.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: medium
- The result may be inconclusive: for 45 of 205 combinations the candidate script found only a commit, and unchecked overwrites also stay unknown · severity: medium · → mitigation: none. The user chooses the next step in that case (step 6)
- The labels are judgements. A rule that turns out unclear halfway through would have to be changed after results are visible · severity: low (residual, addressed by inline pre-phase trial_labelling_rules and the second reading in step 3) · → mitigation: inline pre-phase trial_labelling_rules

### Planned mitigations
- timing: pre-phase | name: trial_labelling_rules | type: chore | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: labelling rules that turn out unclear after results are visible | desc: Try the labelling rules on about 15 logged writes from tasks outside the candidate pairs, fix unclear rules there, then freeze them before the first real label

## Final Implementation Notes

- **Actual work done:** Part 1 (benefit) and part 4 (planned warnings) were measured and reported in `aidocs/framework/shell_edit_capture_feasibility.md`, with a pointer in `edit_hook_feasibility.md`. The benefit is **inconclusive**: 0 real pairs, range 0 to 19 with two lists and 0 to 27 with missing lists, against the limit of 7. The user chose to stop on 2026-12-30. Parts 2 and 3 were not run, no mechanism was built or compared, and there is no capture task.
- **Deviations from plan:**
  - The 19 unclear pairs were labelled although they could not change the result. Without labels some of them would have counted as "not real" only because nobody had looked.
  - Two agents did the second reading instead of one, on 6 deciding cards and 30 random ones.
  - A looser rule was calculated beside the frozen ones: a proven change outside the time window explains a later commit. It was added after the results were visible, and the report says so. It gives "missed" (0 to 3 and 0 to 4) and does not replace the result.
- **Files added during implementation:** None
- **Issues encountered:**
  - The approved candidate script counted a claim line printed by a test as a real claim, so 127 calls of t2510_5 went to a task that does not exist. `evidence.py` now accepts a claim only from the claim command itself. A corrected copy of the candidate script adds one file to four existing pairs and no new pair, and nobody changed that file in the period. The approved list stayed the reference.
  - The second reading found three calls in scratch copies that were labelled "unknown" instead of "did not change it" (6 of 351 labels). They were corrected, and no pair changed its result.
- **Key decisions:**
  - All doubt about the 72 pairs comes from the rule that a commit is no proof but also prevents "did not change it". Counting every unchecked shell write inside the window as a change still gives 0 real pairs.
  - Newer sessions were not labelled: the same doubt about commits would come up again.
  - Warning levels stay as they are: 7 labelled planned overlaps (4 real, 0 false alarms, 3 unknown), and 30 are needed.
- **Documentation review:** `shell_edit_capture_feasibility.md` (new): level=findings:1, prose=ok, reader=not-run(untagged), claims=ok. `edit_hook_feasibility.md` (one sentence): the same results. The one finding for both, no reader level set, was left as it is: `aidocs` pages are engineering documents outside the website, and none sets a level. Three website pages changed by another session were excluded at the user's decision.
- **Upstream defects identified:** None
