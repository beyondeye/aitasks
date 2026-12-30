---
priority: medium-high
effort: medium
depends: [t2554_1, t2554_2, t2554_3, t2554_4, t2554_5, t2554_7]
issue_type: test
status: Ready
labels: [testing, documentation, task_workflow, concurrency]
gates: [risk_evaluated]
anchor: 1343
created_at: 2026-12-16 17:02
updated_at: 2026-12-28 11:22
---

## Context

Validate coordination across supported agents and publish measured limits.

Final in-scope retrospective for t2554. Read the completed sibling plans and verify the explicit expand decision in t2554_4. If absent, retain the pause. Coordinate through a small read interface. t1343 owns the store and minimonitor, t1719 owns admission and t1344 owns finer merge analysis. Their unrelated UI work must not block the final report.

Parent task `aitasks/t2554_live_agent_edit_attribution_and_comment_policy.md` and approved design `aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md`. Dependencies are t2554_1, t2554_2, t2554_3, t2554_4, t2554_5. Read completed sibling plans under `aiplans/archived/p2554/` first.

## Key files to modify

- `tests/data/edit_hooks/` and the pilot's end-to-end tests for the final supported matrix and mixed evidence regression.
- `website/content/docs/commands/who-edits.md` and `aidocs/framework/edit_attribution_evaluation.md` for instructions, measurements, user experience and supported limitations.
- Only if the field decision justifies a shadow hint, update `.aitask-scripts/lib/shadow_scope.py`, its consuming skill/template, `tests/test_shadow_scope.sh` and `aidocs/framework/shadow_agent.md` together.

## Reference files for patterns

Use t1343's read-only interface, the actual admission preflight in `.claude/skills/task-workflow/parallel-admission.md`, `.aitask-scripts/lib/parallel_admission_collect.py` and the existing Git historical pipeline. Compare the approved parent plan's deferred triggers with the recorded observations.

## Implementation plan

1. Combine the actual support and field findings. Verify real and scripted outcomes separately for all three agents. Check recent successful edit evidence, declared-only intent, weak mentions, independent Git state and incomplete coverage. Preserve the shared acceptance case verbatim below.
2. Exercise two writers, concurrent calls in one map, dirty baseline, missing hooks, crashes, stale identities, partial and complete commits, handover, duplicates, failed events and read-only lookup. Ensure no collector changes source or index, no cleanup erases a peer and no dedicated edit is labeled observed.
3. Verify any available minimonitor and admission evidence through their existing contracts. Cross-link missing owner work without declaring it delivered. Only add a narrow read-only shadow signal if pilot feedback shows a practical need. Keep its parser and tests in step and never convert a hint into permission.
4. Publish sample sizes per tool and operation, confirmed file coverage, declared precision and coverage, missed edit causes, false assignments, unknowns, p50/p95 overhead and the user response. Treat 99% as a hypothesis. Keep unsupported, untested and dedicated cases separate.
5. Finish configuration, removal and coordination docs including the same-file commit hazard, comment examples and uncertainty. Reuse t1344 for finer merge questions. Recommend new lifecycle, storage or coverage work only with measured evidence and no existing owner. Leave historical annotations and broader comment cleanup separate.

## Check of the live collection

Edit capture for Claude Code has been on in this repository since 2026-12-28 (commit 3802b1f56). It covers Claude Code sessions started after that. Codex capture is off here until t2653 is done. If it was turned on since, include it and state the date.

Do this check before writing the final report:

1. **Enough data first.** Start after about a week of normal use, with at least 10 sessions, 100 recorded edits and one file edited by two sessions. These numbers are a starting proposal. If the data falls short, report the actual counts and say what cannot be concluded.
2. **Completeness.** Compare the stored records with the finished Edit and Write calls in Claude Code's own local session logs, for sessions that started with the hook. A record keeps only the latest edit per session and file, so compare on that basis. Give every missing edit a cause, and separate the expected ones (outside the repository, a task's own worktree, a session without the hook) from real losses.
3. **Names.** Check a sample of recorded edits against the task that the session was really working on, including sessions that switched tasks. One wrong name is a failure. Count edits listed without a task separately, by reason.
4. **Cost and errors.** Report hook errors and refused or damaged records, and the time that the hook adds in normal work (p50 and p95).
5. **Privacy.** Read the logs locally. Publish only counts, timings and causes. Put no file content, prompts or session ids into the repository.

Keep these results apart from the scripted and scratch-project runs. A collection fault found here gets its own task.

## Destination checks

Resolve the actual destination independently of the actor. Test the shared root and a t2510 shared integration checkout, then a framework dedicated worktree and a t2510 child's own worktree. From a dedicated cwd target a shared absolute path. Where supported include a mixed call with the same relative path in both trees, the reverse direction, ambiguous endpoints, moves and partial failures. Skip patch parsing only with proven dedicated containment. Otherwise permit minimal destination extraction and retain independently confirmed shared successes. Dedicated changes stay Git-derived merge hints. Unrecognized roles and uncertain targets stay unknown. No occupancy tracking.

- **Shared acceptance example for t2554_6, t1343 and t1719.** Track both `docs/user guide.md` and `guide.md`. In shared checkout A, one task's approved plan explicitly targets only `docs/user guide.md` and mentions `docs/context.md` only as background. The same session successfully edits `src/extra.py` outside the plan, confirmed by its tool. Git shows a change to `src/extra.py` in another task’s verified dedicated checkout B. Check all results together. The target must resolve to the complete `docs/user guide.md` or unknown, with no claim on `guide.md`. A's `src/extra.py` edit must remain visible as observed even if the target is unknown. The context mention stays weak and cannot establish an edit or conflict. B's matching path is Git-derived potential merge risk only and carries no tool observation. A single task-wide label must neither suppress the confirmed edit nor strengthen the mention.

## Verification steps

- Run the final matrix and existing session, change-surface, approval, archive and history checks. Inspect actual command output before and after a commit. Fail any false named writer and narrow that combination.
- Check consumer behavior where available, including t2510 shared integration versus dedicated child checkouts. Test shadow changes only if made. Verify no verdict grants commit or overwrite permission.
- Build affected documentation with the repository's current command and check example output, setup round trips, sample sizes, known gaps and links to related work.

## Interrupted split recovery

If the parent split is incomplete, use this direct chat request before doing child work.

> Recover the t2554 split directly from aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md without picking a child. Reconcile the approved child table only.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2554_5** id=2026-12-28T08:10:10Z.8e0f63cc4da3824d426a6d16 from=t2554_5 from_verified=yes at=2026-12-28T08:10:10Z base=093605367b8d59e1ba74bce5fce99968ed852f8a base_branch=main dirty=yes host=omg16
>
> | Codex capture landed in 093605367. State of the matrix, as I measured it on 2026-12-27/28. The details are in aidocs/framework/edit_attribution_evaluation.md ("Codex") and in the archived plan of t2554_5.
> | 
> | Supported and checked live: Codex 0.179.0 `apply_patch` (add, change, delete, move, several files, one patch across the shared checkout and a task's own worktree), a task switch, and Codex beside Claude Code on one file. Five naming runs, all rows as expected.
> | 
> | Not covered, or not tested:
> | - OpenCode is unsupported. Its sessions normally share one service process. Only an offline test covers this.
> | - Codex on its shared app-server: listed without a task, offline test only.
> | - Codex installed through npm: untested, probably listed without a task.
> | - Headless `codex exec` and headless Claude Code with the shipped hook: untested.
> | - Accepting the hook in Codex's own "Hooks need review" dialog: untested. The live runs used the flag that skips it.
> | - Live time added by the Codex hook: not measured. The session without the hook put ten edits into one patch. Only offline figures exist.
> | - A single repeated or late Codex callback cannot be matched, because its call ids differ between hook and transcript.
> | 
> | Harness: `who_edits:codex`, `who_edits_mixed:codex` and `who_edits_patches:codex` in tests/lib/edit_hook_live.py, `cost_codex:codex` in tests/lib/edit_field_trial.py. A naming run now fails unless every row matches, a wrong name ends the batch, and the patch run is inconclusive when the agent did not make the planned patches. All 12 agreed turns of t2554_5 are spent, so more live runs need a new agreement with the user.

> **✉ note:t2554_7** id=2026-12-28T13:14:46Z.703b689297b4283ae70c3c0a from=t2554_7 from_verified=yes at=2026-12-28T13:14:46Z base=0f5d47278df55e7a5269e2b5221c00cbe950ec12 base_branch=main dirty=yes host=omg16
>
> | Two results from t2554_7 that your retrospective may use.
> | 
> | 1. The check you asked for passed. In a Claude Code session started after edit capture was turned on in this repository, the first Edit of a tracked file (`.aitask-scripts/aitask_setup.sh`) appeared in `./ait who-edits` within seconds as `t2554_7 probably` (reason: remote locks not checked). With `--fetch` it was `t2554_7 confirmed`, also about two hours later. No other task was named. This is one session and one file, so it is an observation and not a rate.
> |    Most later edits of that file were made with Python scripts run through the shell. They were not recorded, as `who-edits.md` says under Limits. The one recorded edit was enough to name the task, but its time stayed that of the first edit. An agent that edits only through the shell would not be listed at all.
> | 
> | 2. A full `ait setup` now asks about Claude Code and Codex separately, right after the Codex setup, both default No (commit e4ac19c4d). `website/content/docs/commands/who-edits.md` and `setup-install.md` describe it. The status words, the six flags and what is recorded did not change. For Codex with `hooks = false`, setup now says that two things are needed: the setting removed, and the hook accepted by each user.
> | 
> | Not covered here: Codex's "Hooks need review" screen in the monitor (t2653).

> **✉ note:t1343_6** id=2026-12-29T14:39:58Z.f0e62a988a0bdce4701e7a3d from=t1343_6 from_verified=yes at=2026-12-29T14:39:57Z base=75d702f30d29e72585e47e79db17cd00a66192fa base_branch=main dirty=yes host=omg16
>
> | Advisory: measurements about how much of the real editing the capture hook sees, made while planning t1343_6. They may help your coverage report. Counts only, from this machine's Claude Code logs up to 2026-12-28. Codex sessions are not included.
> | 
> | - Of 1,798 committed files (counted per task, since 10 December), 299 (17 %) had any `Edit` or `Write` call by that task. The others were changed some other way, mostly through shell commands. A commit in the shared checkout can also contain another task's edit, so this is an estimate.
> | - Since 20 December: 12,323 shell commands, of which 1,902 look like writes, against 154 `Edit` and `Write` calls.
> | - In that time the hook would have shown no file that two running tasks both touched. It was switched on here only on 28 December, so this comes from the logged calls, not from recorded edits.
> | - Commits are a weak measure of activity too: of 1,129 files that a task's write-like commands named, that task never committed 513. Some were only mentioned.
> | - Writes of identical content look like edits to the hook (already in `edit_hook_feasibility.md`). In the logs, a successful `Edit` or `Write` carries its difference, so they can be told apart there.
> | - `name_task(entry, None, None)` returns at most `probably`, and on that path it does not report that the session record names another task.
> | 
> | t2688 now investigates whether shell edits can be recorded and tied to the right task, with limits fixed in advance. It covers Claude Code first. t1343_6 waits for it. The shared acceptance example with `docs/user guide.md` was not touched and stays valid.
> | 
> | Method and all numbers: `aiplans/p1343/p1343_6_use_observed_edits_to_refine_overlap_warnings.md`.

> **✉ note:t1343_6** id=2026-12-30T13:28:55Z.bcba586e9493905bbea4229a from=t1343_6 at=2026-12-30T13:28:55Z base=277968f0a74f517a7025e768ac837191d7aeb6d6 base_branch=main dirty=yes host=omg16
>
> | Advisory: an update to my note of 2026-12-29. t2688 has ended and t1343_6 is being closed without code (user's decision, 2026-12-30).
> | 
> | - **t2688:** the benefit of recording shell edits is inconclusive: 0 proven missed overlaps, up to 27 possible ones, limit 7. The user stopped there. How well it would name the right task and what it would cost were not measured. Report: `aidocs/framework/shell_edit_capture_feasibility.md`.
> | - **t1343_6:** recorded edits will not change the overlap marks. So `ait who-edits` stays the only reader of these records that I know of.
> | - **Coverage since the hook was switched on here:** 6 recorded edits by 5 tasks from 2026-12-28 to 2026-12-30, while about 22 tasks committed work. Lock and session record agreed on the task in all 6. No file was edited by two tasks. This is a count at the time of writing, on one machine.
> | 
> | These numbers can go into your coverage report, and also into the question whether the hook is worth keeping switched on.
