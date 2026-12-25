---
Task: t2554_4_concurrent_use_evaluation.md
Parent Task: aitasks/t2554_live_agent_edit_attribution_and_comment_policy.md
Sibling Tasks: aitasks/t2554/t2554_5_remaining_edit_adapters.md, aitasks/t2554/t2554_6_coordination_and_retrospective.md
Archived Sibling Plans: aiplans/archived/p2554/p2554_1_comment_guidance.md, aiplans/archived/p2554/p2554_2_edit_hook_feasibility.md, aiplans/archived/p2554/p2554_3_first_observed_edit.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_6 @ 2026-12-24 19:20
---

# Evaluate real concurrent use and decide whether to expand (t2554_4)

## Context

`ait who-edits` and its opt-in Claude Code hook exist (t2554_3), and the live test harness no longer reaches the real `~/.claude.json` (t2611). What is missing is evidence that the command helps: can a developer, or an agent, find the other live task **before** touching or committing a shared file? This task runs that trial, writes a report, and asks for one decision: expand, revise and repeat, or pause. t2554_5 and t2554_6 may proceed only on an explicit *expand*.

Parent design: `aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md` ("Checkpoint B").

### What verification changed in the existing plan

| Finding (2026-12-23) | Effect |
| --- | --- |
| The harness scenario `who_edits` works, but the harness runs the lookups, not the agents. | A new scenario lets each agent run the lookup itself and say whom to contact. |
| An interactive trial is killed when its turn ends. | The guided session needs both agents to stay open. |
| The earlier hook on/off figures compared interactive with headless runs. | Both sides now run interactively, with only the shipped hook. |
| The ledger allows 120 turns, more than was agreed here. | A budget option refuses turn 25. |
| The harness releases a held agent after 45 s. | Too short for B to edit and look up seven files. The hold gets its own, longer limit, and an early release invalidates the run. |
| Integration checkouts are recorded only with `AIT_INTEGRATION_PREVIEW=1`, and the existing capture test fakes the resolver's positive answer. | The shipped capture code gets an offline test in a real integration checkout. The setting is never forced for users. |
| Claude's `Edit` and `Write` touch one file per call. | Mixed calls, moves and partial patches do not apply to this pilot. The report says so. |
| `ait claims` now records plan declarations. | Declared targets come from a real approved plan in the scratch project. |

### Decisions by the user

- **Human account:** one guided session. The user looks at real files next to two live agents and says whom they would contact.
- **Budget:** at most 24 live Claude turns.
- **Models:** Haiku 5.5, plus one concurrent run with Sonnet 5.6.

## Files to change

- `aidocs/framework/edit_attribution_evaluation.md` (new)
- `aidocs/framework/edit_hook_feasibility.md`
- `tests/lib/edit_hook_live.py`
- `tests/lib/edit_hook_probe.py`
- `tests/test_edit_hook_probe.sh`
- `tests/data/edit_hooks/README.md`

`who-edits.md` changes only if the trial disproves something it says. It would then be added to this list first. A defect in the pilot itself gets its own task.

## The trial

One scratch project per run, with the harness's existing isolation, guard and turn ledger. The shipped hook is installed with `ait setup --with-edit-capture`. The harness decides who edits what, so it knows the true answer.

| File | What happens to it | Right answer |
| --- | --- | --- |
| `src/both.txt` | edited by A and B | the other session's task |
| `docs/user guide.md` | explicit target in A's approved plan, not edited | A, as a declared target only |
| `guide.md` | tracked decoy, untouched | nobody known |
| `docs/context.md` | only mentioned in A's plan | nobody known |
| `src/extra.py` | edited by A outside its plan, and changed in task T's own worktree | A observed. T only as possible merge overlap |
| `src/shell.txt` | changed by a shell command | unknown |
| `src/clean.txt` | untouched | nobody known |

| Run | Turns | Purpose |
| --- | --- | --- |
| `field:claude` twice, Haiku | 4 | Both agents look before any commit |
| The same with `--model claude-sonnet-5-6` | 2 | A larger model |
| `field_more:claude`, Haiku | 4 | Also a session with capture off, and a later session after the commit |
| `field_guided:claude`, Haiku | 2 | The user's account |
| `field_dest:claude`, Haiku | 1 | From a task worktree to a shared absolute path, and to its own file |
| `cost:claude`, 3 pairs, Haiku | 6 | Hook on and off |
| Reserve | 5 | Failed or unusable runs. Every attempt is reported |

## Implementation

### Pre-phase (risk mitigations)

1. [rehearse_guided_session] Build the guided parts first (`leave=True` from step 2, the question script and its waiting from step 5). Then run the whole guided session with two plain shells in place of the agents: attach command, all five Git-only answers before any `who-edits` output, the assisted answers, the unchanged-state check (once with a harmless index refresh, once with a real staged change), saved answers, early exit, timeout and cleanup. No turn is spent, and no live run starts until this passes.

### Main steps

1. **Budget** (`edit_hook_probe.py`, `edit_hook_live.py`). `ledger_reserve` gets an optional lower cap. `--budget N` (from `AITASKS_EDIT_HOOK_BUDGET` in the test script) passes it on. The existing caps stay.

2. **Harness options** (`edit_hook_live.py`).
   - `--model` replaces the Claude model for a batch and is written to every result.
   - `Lab.wait(..., leave=True)` returns at the end of an interactive turn without killing the pane. `check_covers()` keeps watching every open trial, and `Lab.close()` still ends them all.
   - Agents in field runs also get `Bash`, limited by `--allowedTools` to `./ait who-edits` and `git status`.

3. **Scenario `field`.** Build the files above, with A's plan declared through `aitask_claims.sh declare <id> --approved`. Reuse `install_edit_hook`, `worktree`, `judge_rows` and the hold-and-release callback of `who_edits`.
   - **Fixed order:** A edits `extra.py`, then `both.txt`, and is held there. B starts, edits `both.txt`, looks up all files and answers. B stays open (`leave=True`). A is released, looks up all files and answers. Only then is anything committed. The hold limit is 180 s, and the timeout of the harness's own hook entry is raised to match.
   - **Validity check:** existing events and both transcripts must show exactly this order, with no commit in between. B's process (pid and start time) must still be running when A's last lookup ends. A timeout, an early release or another order makes the run *invalid*: it is left out of the usefulness statistics, and the report lists it with its reason and turns.
   - Each prompt names the files and the command, never the other task. The agent ends with one line per file: `ANSWER <path>: t<id>` or `ANSWER <path>: unknown`.
   - **Evidence first:** an answer earns credit only if the session's own transcript holds a successful `ait who-edits` call for that file, made after its edits, whose result supports the answer. Otherwise it counts as `no_lookup` or `unsupported`, even when the task number is right.
   - **Scored automatically:** only the contact question for `both.txt`, as `useful` (right peer), `missed` (a known peer not named), `false` (wrong task), `no_lookup`, `unsupported` or `unreadable`.
   - **Read by hand:** all other files, where a declaration, a possible overlap or no evidence must not be taken for an observed writer. Each answer is compared with the output the agent saw. An interpretation that the output does not support is marked unknown and reported separately.
   - **Command output is judged on its own.** `judge_rows` checks every name that the command printed, in the harness's lookups and in the agents' transcripts. So a wrong command and a misread answer stay apart.
   - **Wrong writers are checked first, in every run, valid or not.** The true writer comes from what really happened: each session's own transcript, its process and the locks it held, not from the planned order. A printed name that contradicts this is a wrong writer, and stays one when the run is invalid. If the true writer cannot be established, the row is listed as *undetermined*: neither a wrong writer nor a correct one.
   - Record for every row its level and the reason line, so unknowns and `probably` can be counted by cause.

4. **Scenario `field_more`.** As `field`, plus:
   - Session C with `AIT_EDIT_CAPTURE=0` edits `src/nohook.txt` before the commit. Expected: no name, counted as a known miss.
   - Partial commit of one hunk of `both.txt` (`git apply --cached`), then a full commit. Look up after each. Expected: the same rows, with only "Git now" changing.
   - Session D, with a new task, edits another file. Expected: `both.txt` does not name D, and rows of ended sessions read "ended".

5. **Scenario `field_guided`.** Both agents finish their turns and stay open. The harness then opens a separate tmux window with a small question script, prints one attach command, and waits up to 45 minutes.
   - **Part 1, Git only:** for all five files, one after the other, the script shows `git status` and the diff and asks whom you would contact. No `who-edits` output appears before all five answers are saved.
   - **Part 2, assisted:** the same five files again, now with `ait who-edits --fetch`, plus "Did this help? What was unclear?". Answers from part 1 can no longer be changed.
   - **Unchanged state:** file contents, staged entries (`git ls-files --stage -z`), HEAD and edit records are hashed before part 1 and after part 2. A difference makes the comparison invalid. The index file itself is not hashed, because `git status` may rewrite it without any staged change.
   - **No hints from this plan:** the run uses its own file names, task numbers and order, assigned at random. The true answers appear only after the last question.
   - Answers and times are saved outside the repository. An unfinished session counts as missing, not as a result.
   - The chat gives you the command, and asks you to type only in that window: input to an agent window would spend a turn.

6. **Scenario `field_dest`.** An agent working in its own task worktree edits a shared file by absolute path, and a file of the same name in its worktree. Expected: the shared edit is observed, the other appears only as merge overlap.

7. **Scenario `cost`.** One interactive session per side makes 10 edits, each in its own small file, because the store keeps only the latest edit per file. Same model, prompt and launch mode, only the shipped hook on or absent, in the order on, off, off, on, on, off. That gives three neighbouring pairs. The time per edit comes from the transcript, as in `transcript_calls`. The scratch remote gets a copy of this repository's lock branch, fetched **from** the local checkout, so the hook reads a realistic one.
   - **Proof that the hook ran:** the shipped hook exits 0 even when it records nothing, so a fast call proves nothing. Before each session, `ait setup --edit-capture-status` must say *installed* or *missing*, as intended. Afterwards the store is read once, outside the timed calls:
     - *On:* every timed edit has a record for this session and file, with a time inside its call and a task read from the lock (`lock_state: read`). An edit without one is not a usable sample.
     - *Off:* the store holds no record for this session.
     - A pair that fails either check is left out of the figures and listed with its reason. No second hook is added to the timed calls.
   - **Included:** successful native `Edit` calls with both timestamps and, on the *on* side, a proven record. Excluded calls are listed with their count and reason. A session with fewer than 8 usable edits is dropped together with its partner.
   - **Main figure:** the median of each session, and for each pair the *on* median minus the *off* median. All three differences are shown, with every session's own spread and the system load.
   - **Second figure:** p50 and p95 of all edits per side, and the difference between them. It is labelled as a difference between two distributions, not as a percentile of paired differences. Edits are not matched one to one, so no such percentile is given.
   - **Stated limit:** three independent pairs. The roughly 30 edits per side come from three sessions each and are not independent samples. No confidence interval or significance is claimed.

8. **Offline tests** (`tests/test_edit_hook_probe.sh`), no agent needed:
   - Budget: the turn after the limit is refused and nothing is launched.
   - Answer scoring: each class above, a parent task's number, a missing line, a path with a space. Controls: a swapped name scores `false`. A right answer with no lookup, a failed lookup, a lookup of another file, or one made before the edit never scores `useful`.
   - Run validity: the intended order passes. B before `extra.py`, an early release, B gone before A's last lookup, and a commit in between are each *invalid*. Control: an invalid run whose output also names a provably wrong writer still fails the wrong-writer check. The same run without proof of the writer reads *undetermined*.
   - Capture by destination: extend the fixture that already creates a real integration checkout (preview on for the fixture only). Add a child of that parent with the `worktree` helper, then run the shipped hook. Expected: an edit in the integration checkout is recorded for that checkout. An edit in the child's own worktree is not recorded, neither from there nor from the shared root. An edit from the child's worktree to the shared root is recorded for the shared root. What this does not cover, such as naming a task there, goes into the report.
   - Cost figures: fixed sample times give the expected session medians, pair differences and exclusions. Controls: an *on* session whose hook exits 0 without recording, one with a missing record, one that never read the lock, and an *off* session with a record are each left out.
   - The scratch project of `field`: with synthetic hook events, every row of the file table gives the stated answer. This is the shared acceptance example, end to end through the real command.
   - `leave=True` keeps the pane, still reports a lost cover, and `close()` ends it.
   - Question script: normal run, no `who-edits` output before the fifth Git-only answer, early exit and timeout. The unchanged-state check passes after a metadata refresh that rewrites the index file, and fails after a real staged change.

9. **Run the trial** only after all offline tests pass. Ledger and output go to a new folder in the scratchpad. A guard finding stops the trial and comes back to you.
   - **Wrong writer:** an observed edit shown with the wrong task fails that case, whether the row says `confirmed` or `probably`, and also in an invalid run. No further live run starts until you have seen it.
   - An agent that misreads a correct output is a usefulness finding, not a wrong writer.

10. **Report** (`edit_attribution_evaluation.md`), current state only:
    - Setup, versions, models, and every run with its turns, failed ones included.
    - Useful contacts, known peers missed, false assignments and unknowns by reason, each with its denominator. Invalid runs are listed, and count only in the wrong-writer check. Shared edits separate from worktree, no-hook and shell cases.
    - Wrong writer names at both levels and undetermined rows, over all runs, separate from answers that agents misread.
    - The agents' answers, the user's account and the offline replays in three separate sections.
    - Hook cost, plus the steps needed to install and remove capture.
    - Limits: sample size, one machine, Linux, Claude Code only, a project path with a space not tested live.
    - No live data in the repository: totals and short, synthetic examples only.
    - `edit_hook_feasibility.md`: replace the on/off caveat with a link to the new figures. README: the new scenarios and options.

11. **Decision.** At review, show the measured tradeoffs and ask for exactly one of: expand, revise and repeat, pause.
    - After any wrong writer name, first ask for a support decision on that failure: narrow what is supported, fix it, or withdraw it. *Expand* is not offered until that decision is recorded.
    - Record the answer word for word, with date and evidence, under `### Expansion decision` in this plan's Final Implementation Notes, where t2554_5 and t2554_6 look for it.
    - *Expand:* nothing else changes.
    - *Revise* or *pause:* set t2554_5 and t2554_6 to `Postponed` and name the next experiment.
    - No answer, or no usable live run: the decision stays open and this task is not archived.

## Verification

- `bash tests/test_edit_hook_probe.sh`, `bash tests/test_who_edits.sh`, `python3 -m unittest tests.test_edit_observations`, and `shellcheck` on the test script.
- At least one *valid* live run in which both sessions looked up the shared file before any commit. Offline replays never count as a live trial.
- After the last run: guard clean, no more than 24 turns in the ledger, no new scratch record in the real `~/.claude.json`, and no lock or commit from the trial in this repository.
- Every figure in the report can be recomputed from the saved results.
- `ait` commands that t2554_5 uses to find this plan (`aitask_query_files.sh sibling-context 2554`) lead to the decision.

## Out of scope

Changes to the hook or the lookup, Codex and OpenCode adapters, use in real projects, a public data format, and any gate based on these results.

## Completion

Follow task-workflow **Step 9 (Post-Implementation)** for gates, cleanup and archival. Work is on the current branch, so there is no merge. The parent and the other children stay active.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: medium
- The guided session happens once. A fault in its window, script or waiting would waste your time and two turns · severity: low (residual: real agents may still behave differently from shells) · → mitigation: inline pre-phase rehearse_guided_session
- The sample is small: about 12 agent sessions and one person. A rare wrong name can go unseen, and one person's view is not general. The report states this and the decision stays yours · severity: medium · → mitigation: none needed

### Planned mitigations
- timing: pre-phase | name: rehearse_guided_session | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: the guided session happens only once | desc: Run the whole guided session with plain shells instead of agents before any live turn

## Final Implementation Notes

### Expansion decision

- **Decision: expand.** The user's answer, word for word: "Expand (Recommended)", given on 2026-12-25 at the Step 8 review.
- **The question was:** what should happen with the remaining work, t2554_5 (Codex and OpenCode adapters) and t2554_6 (coordination and retrospective)? The options were *Expand* ("t2554_5 and t2554_6 may proceed as planned"), *Revise and repeat* and *Pause*. Expand was marked as the agent's recommendation.
- **Evidence shown with it:** 11 of 12 agent sessions named the right task for the shared file. The command printed 60 names, none wrong, from 20 independent session and file pairs. The person named 0 of 3 tasks with Git alone and 2 of 3 with the command. The hook adds about 160 ms per edit. 21 of 24 agreed turns were spent.
- **Stated as not shown:** whether agents run the command without being told, and how people read a `probably`.
- No wrong writer was printed, so no support decision was needed first.
- Full evidence: `aidocs/framework/edit_attribution_evaluation.md`.

### Notes

- **Actual work done:** All 11 steps and the rehearsal. The trial code is `tests/lib/edit_field_trial.py`, with scenarios `field`, `field_more`, `field_dest`, `field_guided` and `cost`. `edit_hook_live.py` and `edit_hook_probe.py` got the turn budget, `--model`, `leave=True`, a longer hold and a marker for a hold that ran out. The report and the changes to the feasibility report and the harness README are written.
- **Deviations from plan:** The scenarios are in their own file instead of `edit_hook_live.py`. The guided session ran twice: the first one stopped after one answer, because the window showed an example task number that looked like an answer. It counts as missing, and its two turns are in the total. The agents' prompt now asks for a task's full number, after one answer gave the parent's number. That answer stays scored as wrong.
- **Files added during implementation:** `tests/lib/edit_field_trial.py`
- **Issues encountered:** The first session ended before the review. A second one took over the uncommitted work, spent no turns, recomputed every figure from the saved results, read all agent answers again and re-ran the offline tests. The question window could detach the tmux session that a test was started from. It now acts only on the trial's own tmux server, and a test covers that.
- **Key decisions:** Wrong writers are judged in every run, valid or not, from each session's own transcript, process and lock. An answer earns credit only after a lookup that supports it. The offline tests run every scenario with a scripted agent through the real hook, locks and command.
- **Verification results:** `test_edit_hook_probe.sh` 259 passed, `test_who_edits.sh` 48 passed, `test_edit_observations` 39 passed. Shellcheck reports only the five "not following" notes it already had. No guard change in any live run, no trial lock or commit in this repository, and no new scratch record in the real `~/.claude.json` (one before and after, from an older trial).
- **Documentation review:** `aidocs/framework/edit_attribution_evaluation.md` and `aidocs/framework/edit_hook_feasibility.md`: prose ok, reader not-run(untagged), claims ok, one level finding each (no `depth`), left as it is because contributor pages carry no frontmatter. No page was deleted or renamed.
- **Upstream defects identified:** None
- **Notes for sibling tasks:**
  - t2554_5: `field:<agent>` and the scoring work on Claude transcripts (`session_log`). Another agent needs its own reader. Judge names with `writer_rows` and keep the check that a wrong name stops the batch.
  - t2554_5: the cost method (on and off in the same launch mode, a stored record as proof for every timed edit) can be reused. Figures from different launch modes cannot be compared.
  - t2554_6: open questions are whether anyone runs the command unprompted, whether a declared-only row is understood (the person did not name that task), and how `probably` is read.
  - t2554_6: while any `PostToolUse` hook runs, Claude Code reports another session's edit as the work of a formatter. The user guide may need to say so.
  - The raw results are not in the repository and were only in a temporary folder.
