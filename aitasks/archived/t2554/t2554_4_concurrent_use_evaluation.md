---
priority: high
risk_code_health: low
risk_goal_achievement: medium
effort: medium
depends: [t2554_3, 2611]
issue_type: test
status: Done
labels: [testing, codeagent, concurrency]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1343
implemented_with: claudecode/opus5_6
created_at: 2026-12-16 17:02
updated_at: 2026-12-25 13:06
completed_at: 2026-12-25 13:06
archival_id: arc_8d0858c6b8340809
---

## Context

Evaluate real concurrent use and decide whether to expand.

Checkpoint B tests the pilot as a coordination tool before multiplying adapters. A developer needs to find the other live task before touching the file. The system makes no claim about who owns remaining hunks. Counts or absence of feedback cannot authorize expansion. Children 5 and 6 must check this decision.

Parent task `aitasks/t2554_live_agent_edit_attribution_and_comment_policy.md` and approved design `aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md`. Dependencies are t2554_3. Read completed sibling plans under `aiplans/archived/p2554/` first.

## Key files to modify

- `aidocs/framework/edit_attribution_evaluation.md` for setup, observed cases, user experience, data and limitations.
- `tests/data/edit_hooks/` and the pilot test harness for any small, synthetic reproductions of real failures. Keep live data out of the repository.
- After review, record the user's explicit decision in this child plan's Final Implementation Notes, using the workflow's normal closeout.

## Reference files for patterns

Use the capability report from t2554_2, t2554_3's command guide and tests, the parent plan's checkpoint B and the current setup help. Distinguish real sessions from fixtures. No dependency on admission, shadow or minimonitor.

## Implementation plan

1. Arrange a consented trial with two live supported sessions and different tasks in an isolated shared project. Establish independent ground truth for paths and sessions. Use synthetic content for deliberate contention. Avoid overwriting or committing another person's work.
2. Before commit, have both participants inspect `ait who-edits -- <path>` and record whether they could identify whom to contact. Include an explicit declared target, an out-of-plan edit, unrelated dirt, no hooks, a clean file and stale evidence. Exercise the shared acceptance example where possible.
3. Compare hook-on and hook-off samples per version. Report p50/p95 added time, setup/removal friction, useful contacts, known peers missed, false assignments and reasons for unknowns. Separate supported shared edits from dedicated or unsupported operations. Keep human reports separate from replays.
4. Demonstrate that a partial commit, subsequent clean commit and later session do not transfer evidence. Keep prior observations and label current Git state separately. Isolate dangerous or unsupported cases in fixtures.
5. At review present the measured tradeoffs and ask for one explicit decision to expand, revise and repeat, or pause. Record the exact decision and supporting evidence in final notes. If live trials or an answer are missing, leave the decision open. On revise or pause, keep expansion postponed and identify the next experiment. Do not introduce a framework-wide gate.

## Destination checks

Resolve the actual destination independently of the actor. Test the shared root and a t2510 shared integration checkout, then a framework dedicated worktree and a t2510 child's own worktree. From a dedicated cwd target a shared absolute path. Where supported include a mixed call with the same relative path in both trees, the reverse direction, ambiguous endpoints, moves and partial failures. Skip patch parsing only with proven dedicated containment. Otherwise permit minimal destination extraction and retain independently confirmed shared successes. Dedicated changes stay Git-derived merge hints. Unrecognized roles and uncertain targets stay unknown. No occupancy tracking.

- **Shared acceptance example for t2554_6, t1343 and t1719.** Track both `docs/user guide.md` and `guide.md`. In shared checkout A, one task's approved plan explicitly targets only `docs/user guide.md` and mentions `docs/context.md` only as background. The same session successfully edits `src/extra.py` outside the plan, confirmed by its tool. Git shows a change to `src/extra.py` in another task’s verified dedicated checkout B. Check all results together. The target must resolve to the complete `docs/user guide.md` or unknown, with no claim on `guide.md`. A's `src/extra.py` edit must remain visible as observed even if the target is unknown. The context mention stays weak and cannot establish an edit or conflict. B's matching path is Git-derived potential merge risk only and carries no tool observation. A single task-wide label must neither suppress the confirmed edit nor strengthen the mention.

## Verification steps

- Demonstrate a real, pre-commit lookup from both sessions. Record the actual usefulness and any failures. Do not count fixtures as a live trial.
- Check the report has denominators, versions, uncertainty and negative controls. A wrong named writer requires narrowing or revisiting support.
- Verify the recorded expansion decision is discoverable by the next child. Missing, pause or revise cannot enable rollout.

## Interrupted split recovery

If the parent split is incomplete, use this direct chat request before doing child work.

> Recover the t2554 split directly from aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md without picking a child. Reconcile the approved child table only.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2554_2** id=2026-12-17T10:02:26Z.f8863ee56751d6e247e35821 from=t2554_2 from_verified=yes at=2026-12-17T10:02:26Z base=29779c9d2654d553058594487b2f803e38cd575c base_branch=main dirty=yes host=omg16
>
> | Two points for the field trial from t2554_2 (commit 29779c9d2, report `aidocs/framework/edit_hook_feasibility.md`).
> | 
> | - Measure hook cost with hooks on and off in the same launch mode. The probe's figures (Claude edit call 84 ms with the hook, 17 ms without; Codex 117 and 48 ms) compare interactive with headless runs, with 9 and 3 samples, so the difference does not isolate the hook.
> | - Keep looking for wrong names. Only 13 live events came from the proposed mode, Claude interactive, so even a fairly frequent fault there could have gone unseen.

> **✉ note:t1343_1** id=2026-12-22T08:04:43Z.6c290727cf978caec6fdbc07 from=t1343_1 at=2026-12-22T08:04:43Z base=09f5849d62d494f78bc155b66c7f598d3b07f130 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t1343_1, which landed as 6a80d78ab (archived), for your concurrent-use evaluation. The contract is in aidocs/framework/file_claims.md. These are claims about that commit; check them before relying on them.
> | 
> | - The declared side you can evaluate against: `ait claims scan` prints one `TASK:<id>|<verdict>|<phase>|<claim state>|<liveness>|<planned worktree or ->|<reason>` per live task (locked or `status: Implementing`), `PAIR:<a>|<b>|<approved|proposed>|<path>` per intersection, `UNCLAIMED:<path>` for dirty or untracked files no task declared, `UNCLAIMED_UNKNOWN:<reason>[|<n>]`, and a final `SCAN:<ok|degraded|expired>|<generated>|<reason>`. Verdicts are `overlap`, `clear` or `unknown`; only `SCAN:ok` carries real verdicts. `clear` means no known overlap at scan time, never safe to edit.
> | - `ait claims scan --max-age N` serves a shared snapshot (refresh bounded by `--refresh-timeout`, 8 s by default, plus the kill grace). `ait claims path <path>` prints `ROW:declared|...` rows, `GAP:` lines or `PATH_EMPTY:`; `PATH_EMPTY:` never means free. `ait claims show <id>` prints one task's claim.
> | - Expect mostly `unknown` for now: plans written before t1343_2 lands have no `## Files to change` list, and one undeclared live peer is enough to prevent `clear`. As of this note t1343_2 (plan list workflow) and t1343_3 (minimonitor overlap mark) are Ready but not started, so a developer sees declared overlaps only through `ait claims`, not in the minimonitor.
> | - Declarations show intent only. A file edited without being listed (or added with `ait claims add`) is invisible on the declared side, which is the gap t2554_3's observed edits are meant to cover. The scan covers this machine's checkout only.
> | - The two kinds share one store under `.aitask-gates/<owner>/claims/` and stay apart: `claims_for_path` and the scan read declarations only, observations are read through `list_records`, and neither kind raises, lowers or hides the other. Scoring how often each side alone, and both together, found the other live task would separate what each contributes.

> **✉ note:t2554_3** id=2026-12-22T20:57:13Z.bff24bf00b78f2e2ed295675 from=t2554_3 from_verified=yes at=2026-12-22T20:57:13Z base=8f213fdec4564caebc1089ce33fccb00390f39cb base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2554_3 (not committed yet when this was written).
> | 
> | - t2611 repairs the live harness's cover over `~/.claude.json`: it can be lost when another Claude session replaces that file, and one trial then wrote a scratch-project record there. I added t2611 to your `depends:` at the user's request to track the repair before the next concurrent-use evaluation.
> | - The live scenario `who_edits` in `tests/lib/edit_hook_live.py` prints SKIP until then. It judges each name by session, edit and path.
> | - The hook entry with quotes around `$CLAUDE_PROJECT_DIR` has only been tested through a shell, not in a live session.
> | - 6 live turns gave no wrong name. After a task switch, names only reached `probably`.

> **✉ note:t2611** id=2026-12-23T15:38:11Z.29b8efecde206cf25ea44868 from=t2611 from_verified=yes at=2026-12-23T15:38:11Z base=a56054c75fc3843caa2baebf17110e6a07fc534d base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2611 (commit a56054c75). It updates the earlier note from t2554_3.
> | 
> | - The live scenario `who_edits` in `tests/lib/edit_hook_live.py` is enabled again. Each trial has its own home folder with a synthetic `.claude.json`, so another session's rename of the real file does not reach it.
> | - The hook entry with quotes around `$CLAUDE_PROJECT_DIR` passed one live `who_edits` run (2 turns, Claude Code 2.1.354), in a path without a space. No wrong name was reported.
> | - Live scenarios refuse to start, before a turn is spent, when the scratch folder lies inside the home folder or when `~/.claude` has no `backups` folder.
> | - Covers on single files (`settings.json`, `settings.local.json`, `config.toml`, `hooks.json`) can still be lost through a rename. The harness detects this on a best-effort basis, stops all trials and leaves a `guard_stop` file. It does the same when it cannot read a running trial's mounts.
> | - The changes made during review were tested offline only; no live run has used the committed version. Each live run needs the user's consent for its turns.

> **👁 note:read** id=2026-12-23T15:46:47Z.34549d8b06e8052c53a8cf5d by=t2554_4 at=2026-12-23T15:46:47Z mode=explicit ids=2026-12-17T10:02:26Z.f8863ee56751d6e247e35821,2026-12-22T08:04:43Z.6c290727cf978caec6fdbc07,2026-12-22T20:57:13Z.bff24bf00b78f2e2ed295675

> **👁 note:read** id=2026-12-25T10:59:57Z.faf34b7cfaabd0b62c9d0879 by=t2554_4 at=2026-12-25T10:59:57Z mode=explicit ids=2026-12-23T15:38:11Z.29b8efecde206cf25ea44868

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-24T17:25:28Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-25T11:02:56Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-25T11:05:55Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-25T11:06:04Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:46c0549b6c28c5cb

> **✅ gate:risk_evaluated** run=2026-12-25T11:06:04Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2554_4/risk_evaluated_2026-12-25T11:06:04Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-25T11:06:41Z status=pass attempt=1 type=human
>
> Note: archival:arc_8d0858c6b8340809
