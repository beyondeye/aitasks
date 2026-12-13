---
priority: medium
effort: medium
depends: [t2392_4, t2392_5]
issue_type: manual_verification
status: Done
labels: [verification, manual]
active_gates: []
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.08c6f06389cd
verifies: [t2392_1, t2392_2, t2392_3, t2392_4, t2392_5]
premise_baseline: b64928a6413a8d60c30d2f96bd7d2c82ab170b8d @ 2026-11-30 09:30
assigned_to: dario-e@beyond-eye.com
anchor: 2392
followup_kind: manual_verification
created_at: 2026-11-30 09:30
updated_at: 2026-12-13 17:49
completed_at: 2026-12-13 17:49
---

## Manual Verification Task

This task is handled by the manual-verification module: run
`/aitask-pick <id>` and the workflow will dispatch to the
interactive checklist runner. Each item below must reach a
terminal state (Pass / Fail / Skip) before the task can be
archived; Defer is allowed but creates a carry-over task.

## Verification Checklist

- [x] [t2392_1] Build a digest from one of your own real Claude session transcripts into a scratch store and read it: it is at most 16 KiB, every excerpt line starts with "> | ", tool output is tagged [tool-output] and never [user-typed], and what it kept is actually useful — PASS 2026-12-13 15:56 auto: prepare_context on two real Claude JSONLs (2.3 MB, 15 MB) into a scratch store: 13383 and 15181 bytes (<=16384), every excerpt line '> | ', all 9 [user-typed] blocks trace to genuine user text/slash command, answers and rejection feedback tagged [tool-output]; kept latest plan, Q&A with answers, user feedback, last message - useful
- [x] [t2392_1] Run "aitask_repick_context.sh status <task>" in an ordinary shell with no AITASK_RESTORE_CONTEXT set: it prints NO_PRIOR_CONTEXT:not_requested instantly and creates nothing under ~/.config/aitasks/repick_context — PASS 2026-12-13 15:56 auto: status with AITASK_RESTORE_CONTEXT unset -> NO_PRIOR_CONTEXT:not_requested in 0.001s (3 runs, builtins-only short-circuit); find listing of ~/.config/aitasks/repick_context identical before/after
- [x] [t2392_1] The handoff directory and its files under ~/.config/aitasks/repick_context are 0700 / 0600 — PASS 2026-12-13 15:56 auto: real store ~/.config/aitasks/repick_context and a scratch-built store: every dir drwx------, every file -rw-------
- [x] [t2392_2] In ait frozenagent, press C on a frozen Claude record that has a task id: the agent relaunches with /aitask-pick and the viewer shows the normal restore result — PASS 2026-12-13 16:20 auto: live run A (scratch project, private tmux/stores, claudecode/sonnet5_5): froze a real agent on t1, C in its stand-in viewer -> dispatching..., claude '/aitask-pick 1' running in the pane within ~2 s; store outcome = restored (state live, restore_mode repick, ack hook, capture deleted)
- [x] [t2392_2] Press P on a frozen record: plain Re-pick behaves exactly as before, and no directory appears under ~/.config/aitasks/repick_context — PASS 2026-12-13 16:23 auto: P on a frozen claudecode record (t4): viewer 'dispatching...', claude '/aitask-pick 4' relaunched, restore env has no AITASK_RESTORE_CONTEXT, agent showed no Prior session line and claimed t4, store outcome restored (ack hook); repick_context store unchanged (no record dir)
- [x] [t2392_2] Press C on a record that would relaunch as a non-Claude agent (or in a project without the consumer): the refusal message names the reason and tells you to use P, and nothing is dispatched — PASS 2026-12-13 15:59 auto: private tmux + scratch session store, fabricated frozen records: C on opencode/openai_gpt_5_5 record -> 'Re-pick with context is not available: this record would relaunch as opencode - use P'; C on claudecode record in a project without the consumer -> '... this project has no consumer - use P'; both: no window spawned, record state/restore_attempts unchanged, no handoff dir created
- [x] [t2392_2] The footer of ait frozenagent still fits at a narrow split-pane width, and C is listed in the ? shortcuts editor — PASS 2026-12-13 15:59 auto: footer (MultiRowFooter) reflows onto 2-3 rows at 100/80/60/45 cols with every key incl. 'C Re-pick+ctx' visible; ? editor lists frozenagent repick_context C 'Re-pick+ctx'
- [x] [t2392_2] Freeze an agent with a very large transcript and press C: the replacement still launches within a few seconds — PASS 2026-12-13 16:22 auto: frozen claudecode record whose transcript is a 57 MiB concatenation of real Claude JSONLs; C -> claude running in a new agent-pick-3 window 632 ms after the keypress; digest 16303 bytes, truncation window:16MiB/57MiB, omitted:42
- [fail] [t2392_3] Freeze a Claude agent mid-planning after answering one of its questions, then press C: the replacement shows "Prior session: digest read" naming the record and attempt — FAIL 2026-12-13 17:48 follow-up t2518
- [x] [t2392_3] In that same re-pick, the replacement asks the earlier planning question again, showing the previous answer, instead of silently reusing it — PASS 2026-12-13 16:20 auto: live run A: replacement re-asked both planning questions; 'Previously answered: Hi there' / 'Previously answered: No argument' only on the earlier choices, cursor not pre-selected; fresh different answers were used in the new plan
- [x] [t2392_3] The plan the replacement writes contains no text copied verbatim from the old session — PASS 2026-12-13 16:20 auto: live run A: framework leak-check of aiplans/p1 vs the saved digest -> CLEAN (agent and independent run); only shared 8-word runs are the Step 9 reference sentence planning.md mandates in every plan, no session-specific text
- [fail] [t2392_3] Freeze a Claude agent mid-implementation and press C: before continuing, the replacement shows a reconciliation of plan steps, git state and what the prior session reported, and does not treat an uncommitted step as done — FAIL 2026-12-13 17:48 follow-up t2519
- [x] [t2392_3] After the replacement's workflow ends (or after you decline the reclaim), the handoff directory for that attempt is gone — PASS 2026-12-13 16:20 auto: live run A: after 'Approve and stop here' (Stopped banner), the handoff dir rcstore/7a5b6dec/ is gone, only .sweep.lock remains
- [x] [t2392_3] An ordinary /aitask-pick with no frozen agent involved shows no "Prior session" line and asks nothing new — PASS 2026-12-13 15:56 auto: this pick (/aitask-pick 2392_6, no frozen agent) ran Step 4 Detect: status -> NO_PRIOR_CONTEXT:not_requested, no Prior session line, no extra question
- [x] [t2392_4] The freeze-and-restore workflow page explains when to use C instead of P, which re-picks support it, and that the agent, not the viewer, confirms the digest was read — PASS 2026-12-13 15:59 auto: freeze-and-restore-agents.md 'Re-pick with the earlier session's context' covers when C pays off vs P (P default), which re-picks support it (Claude Code/Codex launch into a project with the consumer; ait ide and bulk re-pick plain only), and that only the agent's 'Prior session:' line confirms, the viewer never does
- [x] [t2392_4] The ait frozenagent reference page lists the C key, and any footer screenshot on these pages matches the real footer — PASS 2026-12-13 15:59 auto: reference.md key table has the C row; no screenshots on the frozenagent/workflow pages; the footer sentence (Keys, Quit, Plain/ANSI, Markdown, Search, Restore, Re-pick, Re-pick+ctx, Drop) matches the live footer captured at 200 cols
- [x] [t2392_5] A re-pick that launches Codex with C shows the "Prior session: digest read" line in the Codex replacement, or Codex is still refused with a documented reason — PASS 2026-12-13 16:25 auto: frozen codex record (codex/gpt6_2_sol, real rollout, Ready t5), C -> codex replacement printed 'Prior session: digest read -- record 0d000005, attempt e44d6c91, sources transcript:codex,capture, built ..., 4119 bytes, truncation none' verbatim, then RELEASED:0d000005|e44d6c91

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2392_5** id=2026-12-13T13:19:38Z.88fbf8df014a1c7f946369b4 from=t2392_5 from_verified=yes at=2026-12-13T13:19:38Z base=d278f2c4a84a8b7f96c8a39545c5e5c5cf441848 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2392_5 (commit d278f2c4a): Codex can now use "Re-pick with context".
> | 
> | Your checklist item "[t2392_2] Press C on a record that would relaunch as a non-Claude agent (or in a project without the consumer): the refusal message names the reason and tells you to use P" no longer holds as written. A Codex relaunch now passes the support gate. An OpenCode record (refused as context_unsupported:opencode) would exercise the refusal instead.
> | 
> | A Codex item may also be worth adding: freeze a Codex agent mid-planning after answering one of its questions, then press C. Check that the replacement:
> | - shows the prior-session survey line verbatim;
> | - asks the answered question again, with "Previously answered" on the chosen option only;
> | - releases the handoff.
> | 
> | Also new: a Codex destination project whose tool mapping (.agents/skills/codex_tool_mapping.md) or procedure (.claude/skills/task-workflow/prior-session-context.md) lacks its "ait-capability:" token line is refused as `destination`. That is the case for a project on an older framework.

> **👁 note:read** id=2026-12-13T13:43:03Z.bdcba8ee5ceb2bb8b7c734c6 by=t2392_6 at=2026-12-13T13:43:03Z mode=explicit ids=2026-12-13T13:19:38Z.88fbf8df014a1c7f946369b4
