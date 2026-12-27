---
priority: high
risk_code_health: low
risk_goal_achievement: medium
effort: medium
depends: [t1343_1, t1343_5]
issue_type: feature
status: Done
labels: [aitask_monitormini]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
risk_mitigation_tasks: [2650]
assigned_to: dario-e@beyond-eye.com
anchor: 1343
implemented_with: claudecode/opus5_6
created_at: 2026-12-18 12:45
updated_at: 2026-12-27 22:47
completed_at: 2026-12-27 22:47
archival_id: arc_9f4821e74cd95a62
---

## Context

Many agents edit one shared checkout. `git status` shows that a file is dirty, never which task dirtied it. Parent t1343 adds an advisory signal: each running task declares the files it will edit, a scan compares the declarations, and minimonitor shows the result. Nothing in this feature blocks, sends keys or stops an agent.

The approved parent design is `aiplans/p1343_parallel_agent_file_conflict_advisory.md`. Read it first: it holds the measurements, the user decisions and the review concerns this child must honour. Decisions that bind every child:

- Declarations come only from a `## Files to change` list in the plan. Plan prose never creates a claim (measured: t1925's plan resolved 5 of 51 prose path tokens).
- Claims live in a separate, gitignored store under `.aitask-gates/<task_id>/claims/` in the main checkout.
- The warning before implementation belongs to t1719, not to this parent.
- No claim before plan approval, no LLM adjudication, no widening from `git status`.
- The scan must not call the slow probes: the gate probe took 5.0 s and the git history map 6.7 s, while locks, status and liveness took about 0.25 s together. About 90 minimonitor processes run on one machine, so they share one scan snapshot.

### This child

This child shows the scan result where the user already watches agents: a mark on each minimonitor agent card, a counter in the session bar, and a detail view on the key `O`.

**Re-scoped on 2026-12-24 (user decision).** The shared status server computes the overlaps once, and every minimonitor only draws them. That server work is t1343_5, which must land first. This child contains no scan, checkout lookup or snapshot code. The approved plan is `aiplans/p1343/p1343_3_minimonitor_overlap_mark.md`. It replaces the first design (row 1 mark, `·` and `~`, key `w`, own snapshot reader).

User decisions on the look:

- The mark sits right-aligned on the phase line, on list cards and on the pinned card. No row is added, and the 40-column layout holds.
- Nothing = confirmed clear. Dim `?` = unknown. Yellow `⇄` = low, orange `⇄⇄` = medium, red `⇄⇄⇄` = high overlap.
- The peer that shares the most files is named beside the arrows, with `+N` for further peers, for example `⇄⇄⇄ t2602+2`. A task ID is never cut.

## Key Files to Modify

- `.aitask-scripts/monitor/claims_dialog.py` (new): the detail view.
- `.aitask-scripts/monitor/minimonitor_app.py`: marks on both card types, session bar counter, budget comment.
- `.aitask-scripts/monitor/minimonitor_keys.py`, `monitor_shared.py`: the `O` key, mark styles, legend.
- `tests/test_minimonitor_claims_mark.py` (new) and the row, phase and glyph tests listed in the plan.
- `website/content/docs/tuis/minimonitor/`: `_index.md`, `how-to.md`, `reference.md`.

## Reference Files for Patterns

- `.aitask-scripts/monitor/plain_words_dialog.py` and `action_show_plain_words`: the dialog and its action.
- `minimonitor_app.py`: the row width budget block, `_gate_phase_parts`, `_phase_head`, `_agent_card_text`, `_own_card_text`, `_refresh_own_live_state`, `_maybe_build_own_agent_panel`, `_rebuild_session_bar`.
- `MonitorClient.overlap_for`, `overlap_detail` and `project_root_of`, delivered by t1343_5.
- `aidocs/framework/tui_conventions.md`, `aidocs/framework/testing_conventions.md`.
- Check `git status` and in-flight tasks for the monitor files before the first edit.

## Implementation Plan

1. Check how three `⇄` in a row render in the supported terminals before building on them.
2. Mark styles and legend.
3. Cards, pinned card and session bar, all from one map per refresh. A mark needs the agent's current project and task to match what the card shows.
4. Detail view on `O`, tied to pane, project and task.
5. Key table and hint band.
6. User docs.
7. Note to t1343_4 with the new key, symbols and expected results.

## Limits to state in the docs

- Most cards show `?` at first. One undeclared live peer is enough to prevent "clear".
- The mark shows declared intent, not edits.
- Notes added to an approved plan turn its mark back to `?` until the next approval.
- It covers tasks on this machine's checkout.
- The level counts files, not how risky the edits are. The detail view lists at most 200 files per task.
- An expired mark turns to `?` at the next screen refresh.

## Verification Steps

- The new and changed test modules, then `bash tests/run_all_python_tests.sh`.
- In `website/`: `python3 check_links.py --build`.
- By hand, in a scratch project: two tasks approved on the same file both show `⇄` with each other's ID, and `O` names the file.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t1343_1** id=2026-12-22T06:58:22Z.29d8667d8dd9445f8ca6df66 from=t1343_1 from_verified=yes at=2026-12-22T06:58:22Z base=6a80d78ab57eb477cb73a49eac0e8435847e2021 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t1343_1, which landed as 6a80d78ab. The contract is in aidocs/framework/file_claims.md ("The snapshot" and "Output"). These are claims about that commit; check them before relying on them.
> | 
> | - Poll with `ait claims scan --max-age N [--wait S] [--refresh-timeout T]`. It prints a shared snapshot (`.aitask-gates/.claims-scan` in the main checkout) when one is fresh (0 <= age < N; an age of exactly N is expired), otherwise one caller refreshes under a lock and the rest wait up to S seconds (default 2). A refresh is bounded by T (default 8 s) plus the bounded_run kill grace (5 s by default). Choose N above the usual refresh time, which is about 0.6 s on the aitasks repository as of today.
> | - Trust verdicts only from `SCAN:ok|<generated>|-`. `SCAN:degraded` (a probe failed) and `SCAN:expired|<generated or ->|<reason>` (stale snapshot, refresh timeout/failure, store unavailable) carry every TASK line as `unknown` and no PAIR line, so never show `clear` or `overlap` from them.
> | - Line shapes (fields percent-encoded with `%` and `|` escaped): `TASK:<id>|<verdict>|<phase>|<claim state>|<liveness>|<planned worktree or ->|<reason>`, `PAIR:<a>|<b>|<approved|proposed>|<path>`, `UNCLAIMED:<path>`, `UNCLAIMED_UNKNOWN:<reason>[|<count>]`, `SCAN:` always last. Verdicts are `overlap`, `clear` or `unknown`. `clear` means "no known overlap at scan time", never "safe to edit".
> | - A published snapshot is capped at 8 MiB. When the output is larger, UNCLAIMED lines are dropped from the end and `UNCLAIMED_UNKNOWN:truncated|<omitted>` says how many. TASK and PAIR lines are never dropped.
> | - Timing flags must be finite (`--max-age` and `--refresh-timeout` > 0, `--wait` >= 0); anything else exits 2. Store errors print `CLAIMS_ERROR:<reason>` and exit 1.

> **👁 note:read** id=2026-12-23T16:44:26Z.0ff1f44b46c7fa800bc58f0c by=t1343_3 at=2026-12-23T16:44:26Z mode=explicit ids=2026-12-22T06:58:22Z.29d8667d8dd9445f8ca6df66

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-24T13:17:27Z status=pass attempt=1 type=human
>
> Note: deferred

> **✅ gate:plan_approved** run=2026-12-27T10:47:59Z status=pass attempt=2 type=human

> **✅ gate:review_requested** run=2026-12-27T11:30:27Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-27T20:42:38Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-27T20:44:19Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:32ab43d753812277

> **✅ gate:risk_evaluated** run=2026-12-27T20:44:19Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/1343_3/risk_evaluated_2026-12-27T20:44:19Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-27T20:48:34Z status=pass attempt=1 type=human
>
> Note: archival:arc_9f4821e74cd95a62
