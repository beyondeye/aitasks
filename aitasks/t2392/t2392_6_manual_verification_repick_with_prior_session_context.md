---
priority: medium
effort: medium
depends: [t2392_4, t2392_5]
issue_type: manual_verification
status: Implementing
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
updated_at: 2026-12-13 15:43
---

## Manual Verification Task

This task is handled by the manual-verification module: run
`/aitask-pick <id>` and the workflow will dispatch to the
interactive checklist runner. Each item below must reach a
terminal state (Pass / Fail / Skip) before the task can be
archived; Defer is allowed but creates a carry-over task.

## Verification Checklist

- [ ] [t2392_1] Build a digest from one of your own real Claude session transcripts into a scratch store and read it: it is at most 16 KiB, every excerpt line starts with "> | ", tool output is tagged [tool-output] and never [user-typed], and what it kept is actually useful
- [ ] [t2392_1] Run "aitask_repick_context.sh status <task>" in an ordinary shell with no AITASK_RESTORE_CONTEXT set: it prints NO_PRIOR_CONTEXT:not_requested instantly and creates nothing under ~/.config/aitasks/repick_context
- [ ] [t2392_1] The handoff directory and its files under ~/.config/aitasks/repick_context are 0700 / 0600
- [ ] [t2392_2] In ait frozenagent, press C on a frozen Claude record that has a task id: the agent relaunches with /aitask-pick and the viewer shows the normal restore result
- [ ] [t2392_2] Press P on a frozen record: plain Re-pick behaves exactly as before, and no directory appears under ~/.config/aitasks/repick_context
- [ ] [t2392_2] Press C on a record that would relaunch as a non-Claude agent (or in a project without the consumer): the refusal message names the reason and tells you to use P, and nothing is dispatched
- [ ] [t2392_2] The footer of ait frozenagent still fits at a narrow split-pane width, and C is listed in the ? shortcuts editor
- [ ] [t2392_2] Freeze an agent with a very large transcript and press C: the replacement still launches within a few seconds
- [ ] [t2392_3] Freeze a Claude agent mid-planning after answering one of its questions, then press C: the replacement shows "Prior session: digest read" naming the record and attempt
- [ ] [t2392_3] In that same re-pick, the replacement asks the earlier planning question again, showing the previous answer, instead of silently reusing it
- [ ] [t2392_3] The plan the replacement writes contains no text copied verbatim from the old session
- [ ] [t2392_3] Freeze a Claude agent mid-implementation and press C: before continuing, the replacement shows a reconciliation of plan steps, git state and what the prior session reported, and does not treat an uncommitted step as done
- [ ] [t2392_3] After the replacement's workflow ends (or after you decline the reclaim), the handoff directory for that attempt is gone
- [ ] [t2392_3] An ordinary /aitask-pick with no frozen agent involved shows no "Prior session" line and asks nothing new
- [ ] [t2392_4] The freeze-and-restore workflow page explains when to use C instead of P, which re-picks support it, and that the agent, not the viewer, confirms the digest was read
- [ ] [t2392_4] The ait frozenagent reference page lists the C key, and any footer screenshot on these pages matches the real footer
- [ ] [t2392_5] A re-pick that launches Codex with C shows the "Prior session: digest read" line in the Codex replacement, or Codex is still refused with a documented reason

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
