---
priority: medium-high
effort: high
depends: []
issue_type: enhancement
status: Ready
labels: [sitrep, ui, skills]
gates: [risk_evaluated]
anchor: 2584
created_at: 2026-12-21 16:43
updated_at: 2026-12-21 16:43
---

## Problem and outcome

Sitrep has two panes and many useful operations. Even with the next-action advisor, the user must translate a goal into a sequence of shortcuts, choose a pane, track what the agent did and ask again after each step. For example, a stale trail watch can say “nothing to do now” on its row while the agent recommends reviewing the trail. The TUI's `a` asks a question, `v` sends `>a`, `N` asks for pick advice and `p` launches or switches to work.

Redesign the TUI and sitrep agent around user goals. Someone should be able to start, pause, resume and finish ordinary work without memorizing codes or stitching the panes together. Keep direct access for experienced users. Split this parent into independently verifiable children during planning.

## Interaction model

- Start with an inventory of existing TUI actions, agent codes and plain-language requests. Map each to its goal, target, scope, effects, confirmation and result. Identify real duplicates and preserve distinctions such as one item vs a batch, advice vs launch and checking freshness vs rewriting content.
- Show one primary next action with its target, short reason and a direct way to start it. Keep the list-wide recommendation distinct from the action for the selected item. Expose alternatives through contextual actions and help. Shorten the startup greeting, retain the full menu on demand, existing shortcuts, remappings, plain-language use and detailed views. Decide layout during planning, including small panes.
- Reuse the TUI's existing actions and guarded agent requests. Make it clear where an answer is needed. Keep the selected workflow and target while the agent works. After a result, re-read current evidence, show what changed and offer the next relevant action or a clear end state. A submitted request alone proves only submission. Handle cancellations, busy or absent agents, ambiguous delivery, stale targets, unknown evidence and interrupted work without duplicating requests or claiming completion.
- Share deterministic facts and action eligibility between list rows, details, startup and agent advice. The agent explains and prioritizes where judgement is needed. A healthy watch may say to wait, a stale one should offer review, and an unreadable one should offer a way to check. Preserve explicit user initiation, existing confirmation boundaries, fresh reads and guarded writes.

## Workflows to cover

1. **Catch up.** Guide collection and refresh, wrap-up triage, exceptional output and watch updates. Route to the appropriate existing operation (`r`, `>t`, `>c`, `>tr`). Make the scope visible before a batch. Keep corpus inspection available for advanced use.
2. **Process frozen agents.** Integrate the guided workflow of t2584 and its existing `>a` review. Reuse its independent statuses, next action and distinction between drop eligibility and finished processing. Follow the current freeze through review and pending decisions. Avoid duplicating linked triage or inferring that a drop is safe.
3. **Recover interrupted work.** Connect the recovery list, evidence, recommended resume order and explicit launch. Distinguish a resumable task from a lock needing investigation or an unverified state.
4. **Organize work.** Give the user one entry to update directions and situation text (`>d`, `>w`). Let the current evidence determine the necessary steps. Clearly distinguish revising one account from regrouping or re-ranking the entire list. Show proposed changes before confirmation and recheck afterwards.
5. **Choose next task.** Connect list advice (`>n`), pick advice (`>p`), existing direction order, blockers, roadmap and parent-specific sibling checks (`>ns`). Let users go straight to task selection. Keep launching or switching to a task an explicit action.

Keep “Ask about this” available in context throughout. The layout and shortcut count are open design choices.

## Coordination and sequence

- **t2584 is the first example.** It owns the frozen-agent workflow, status evidence and drop surfaces. This task owns the common interaction and the other workflows. Planning can proceed in parallel. Check its latest plan and children before implementing shared UI or integration, and use its shipped behavior as the starting point. Account for t2583's header layout.
- Coordinate with t2470 on eligibility and advisor rules (sitrep items 3 and 4), procedure extraction and menus. Reuse whichever helpers land first. Its broader trail and skill refactoring stands independently.
- t2525_2 and t2525_4 own pending priority questions, task assessments and sweeps. Where available, surface those operations under Catch up and in task context with the existing confirmation flow. The priority model belongs to t2525.
- t2529–t2534 and t2545 concern focused-review internals. Consume their observable state when available. Keep performance work (t2492), shortcut fixes and existing manual checks independently verifiable.
- Suggested order after inventory and t2584 alignment starts with shared action rules and contextual presentation, direction updates, catch-up, recovery and picking. Revisit the split in planning.

## Acceptance and verification

- Walk through all five goals from the normal sitrep window. Record before/after steps, pane switches and codes the user has to remember. Demonstrate the next action after a result without requiring another `>n`. Show how to resume after interruption and how to reach advanced actions.
- Exercise stale and healthy watches, failed reads, batch vs single-item scope, a frozen capture eligible to drop with review pending, and a blocked task. Verify consistent advice across panes for the same evidence and scope, with no automatic launch, drop or unconfirmed write.
- Cover request parity, remapped shortcuts, standalone TUI and agent use, and narrow layouts. Add targeted regression checks and a live two-pane walkthrough. Update user docs, framework docs and applicable skill variants, tests and goldens.

## Starting points

Read `aidocs/framework/sitrep.md`, `aidocs/framework/tui_conventions.md`, `.aitask-scripts/sitrep_tui/` (model, actions, requests and app), `.claude/skills/aitask-sitrep/SKILL.md.j2` and `website/content/docs/tuis/sitrep/`. See t2391 for the original list advisor and t2211 for the two-pane design.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2584_2** id=2026-12-23T17:13:35Z.3c9bbba13dd2cff11865f158 from=t2584_2 from_verified=yes at=2026-12-23T17:13:35Z base=f32d9debacff60e5b7ce2c1303a93649027455aa base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2584_2 (landed on main): entry points into the sitrep TUI's new Frozen tab that a redesign can use.
> | - `SitrepTuiApp(initial_tab="frozen")` starts on the tab.
> | - `show_frozen_agent(record_id=None, open_details=False)` shows it with that agent highlighted, or with its details open. It acts only while the main screen is in front, and returns whether it did.
> | - The agent's details have one Next row that Enter starts. `k` drops an agent there only when it is eligible and finished; unfinished ones are still discarded from the monitor or `ait frozenagent`.
> | Described in `aidocs/framework/sitrep.md`, "The sitrep TUI".

> **✉ note:t2525** id=2026-12-24T06:03:05Z.3bb5e32d9b69514231207857 from=t2525 at=2026-12-24T06:03:05Z base=f32d9debacff60e5b7ce2c1303a93649027455aa base_branch=main dirty=yes host=omg16
>
> | Advisory from t2525: the ownership your "Coordination and sequence" section describes has changed (2026-12-24). The assessment and the priority question are now built by a new child, t2525_5, as a stand-alone skill `/aitask-priority`. t2525_2 keeps the harvest side, the pending-question item, the order and the walk-through; t2525_4 keeps the sweeps and the sitrep shortcut for one named task. Both run t2525_5's procedures.
> | 
> | Two effects on the redesign:
> | - A user can now decide a priority outside sitrep. A pending question is meant to be closed by the deterministic refresh once such a decision exists, so Catch up should re-read the list rather than assume only the walk-through closes questions.
> | - Tasks will carry a verified / unverified / assumed priority state (`priority_verified_at`, t2525_1), which list rows and task details could show.
> | 
> | None of this is implemented yet.

> **✉ note:t2525_2** id=2026-12-28T13:17:02Z.d31aed38a5d6f6866a160ee9 from=t2525_2 from_verified=yes at=2026-12-28T13:17:01Z base=0f5d47278df55e7a5269e2b5221c00cbe950ec12 base_branch=main dirty=yes host=omg16
>
> | Context from t2525_2, landed as 0f5d47278 (advisory; check against the code).
> | 
> | - Sitrep now has priority questions: `>i` (TUI key `i`, request `request_priorities`), and an
> |   assessment of up to 10 follow-ups at the end of `>t` and `>a`. A guided Catch up can call the same
> |   procedure, `.claude/skills/aitask-sitrep/priority-questions.md`.
> | - For any count or badge use `aitask_priority.sh pending --summary`, or `survey()` in
> |   `lib/priority_pending.py`. Not assessed, out of date and waiting for the user mean different things
> |   and are never added up. `SUMMARY_FAILED` is a failure, not zero. It took 0.4 s here, so keep it off
> |   the event loop.
> | - In `>n` the priorities line is optional: outside the tiers, not one of the five entries, no
> |   influence on "clean".
> | - A priority question never keeps a frozen agent unfinished (`tracked` in `frozen_processing.py`).
> | - The sitrep list is at format 5 now.

> **✉ note:t2673** id=2026-12-31T11:01:47Z.d7534b3bd20247830c4e144e from=t2673 from_verified=yes at=2026-12-31T11:01:47Z base=f04f8a1676888df88b7fc72b3fcc95982dfc5a82 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2673 (commit f3a4ab46a on local main). The harvest-and-close key `h` was removed from both monitors on purpose; it was not lost by accident. The user decided on 2026-12-29 to remove it instead of repairing it. The route described everywhere is now: freeze (`f`), whose capture is harvested by itself, then drop (`k`). Accepted loss: no one-step harvest and close of a running agent; `k` on a running agent closes it without saving its output. If the redesign wants a one-step close, that is a new decision for the user.
