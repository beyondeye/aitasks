---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: [t2392_2, t2392_3]
issue_type: documentation
status: Done
labels: [frozen_agents, documentation]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2392
implemented_with: claudecode/opus5_5
created_at: 2026-11-29 23:18
updated_at: 2026-12-13 09:09
completed_at: 2026-12-13 09:09
---

## Context

Parent t2392 adds an opt-in "Re-pick with context" to `ait frozenagent`
(key `C`): the repicked agent gets a bounded, advisory digest of the frozen
session. t2392_1 built the digest and handoff store, t2392_2 the restore
plumbing and the TUI key, t2392_3 the task-workflow consumption. This child
documents the feature as shipped.

The design is in the parent plan,
`aiplans/p2392_repick_with_prior_session_context.md`. Before writing, read the
**archived plans of t2392_1, t2392_2 and t2392_3**
(`aiplans/archived/p2392/`) — their Final Implementation Notes record what
actually shipped, which may differ from the parent plan. Document the shipped
behaviour, not the plan.

## What the reader needs
- **When to use it.** Plain Re-pick (`P`) stays the default and is usually
  enough, because the gate ledger, the plan file and git state already let the
  workflow re-enter the task. `C` is for a frozen agent that knew things it
  never wrote down: exploration findings, the user's answers to planning
  questions, an un-externalized draft plan, mid-implementation decisions.
- **Which agents support it.** Only a re-pick that will launch Claude Code,
  into a project that carries the consumer. Any other record is refused with a
  reason and the user presses `P`. The gate is on the agent the launch will
  run, which for a record with no stored agent string is the project default.
- **What the digest is and is not.** Bounded and source-tagged; built from the
  session transcript, falling back to the tail of the scrollback capture.
  Advisory only: the ledger, the plan and git stay authoritative. The agent
  treats it as untrusted historical evidence, re-confirms consequential
  decisions and prior answers with the user, and keeps raw excerpts out of
  plans, task files, notes and commit messages.
- **How the user knows it was read.** The TUI shows the normal restore result.
  The repicked agent states "Prior session: digest read — …" in its own
  summary, or says the context was requested but could not be read.
- **Privacy and lifetime.** Where the handoff lives, its permissions, that it
  is not redacted, when it is removed (workflow end, decline, definite launch
  failure, expiry), and that it can stay until expiry after an unconfirmed
  restore.
- **When it falls back.** A digest that cannot be built or published in time
  still launches a plain re-pick.

## Key files
- `website/content/docs/workflows/freeze-and-restore-agents.md` — the workflow
  page (steps 3–4 cover `R` vs `P` today).
- `website/content/docs/tuis/frozenagent/reference.md` — the key table and
  footer contents; `how-to.md` — "Bring an agent back"; `_index.md` —
  "Restore, re-pick and drop".
- `website/content/docs/development/framework-session.md` — where the state
  lives, cleanup rules.
- `aidocs/framework/agent_session_store.md` — contributor facts: why the
  handoff is not a session-store field, the nonce-keyed layout, the cleanup
  rule and the detached sweep.

## Rules to follow
- Read `aidocs/framework/documentation_conventions.md` and the configured doc
  guide `aitasks/metadata/doc_update_guide.md` first (current-state-only, no
  version history in doc bodies; genericize passages that name the supported
  coding agents where the guide says so; contributor facts belong in `aidocs`).
- Prefer `{{< relref "/docs/..." >}}` for internal links.
- A new key in the reference key table may need its TUI screenshot refreshed:
  read `aidocs/framework/docs_screenshots.md` and check whether a screenshot
  marker on these pages shows the footer.

## Implementation plan
1. Read the three archived sibling plans and note every deviation from the
   parent plan.
2. Update the workflow page, then the three TUI pages, then the development
   page, then `aidocs`.
3. Check screenshot markers on the edited pages.

## Verification
- In `website/`: `python3 check_links.py --build` (mandatory after editing any
  page under `website/content/`), `python3 check_screenshots.py`,
  `hugo build --gc --minify`.
- Offer `python3 check_link_relevance.py` if internal links were added or
  retargeted.
- `/aitask-docs-review` on the edited pages.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2392_3** id=2026-12-11T10:30:00Z.48848417a9579dd57480961d from=t2392_3 from_verified=yes at=2026-12-11T10:30:00Z base=9b0cba35b1b3aadd048b516142d638891dd4638d base_branch=main dirty=yes host=omg16
>
> | t2392_3 landed the task-workflow consumption of the prior-session digest (commit 9b0cba35b). Facts for the docs (advisory; verify against the source):
> | - The survey-line wording is in `.claude/skills/task-workflow/prior-session-context.md`, `## Survey line`. There are three forms: read, unreadable (with reason), and none (silent when no context was requested).
> | - Detection runs at the entry of `SKILL.md` Step 4, before the claim. Every banner releases the handoff unconditionally (`workflow-end.md` `## Prior-session release`); this is free (`NOOP:not_requested`) on ordinary picks.
> | - The digest is display-only, released right after the survey line, for:
> |   - a task still `Ready` (froze before its claim);
> |   - a `manual_verification` task;
> |   - every run under a headless profile (`remote`; pickrem/pickweb).
> | - Step 7's reconciliation decides from the current code. A `present` change is marked committed or uncommitted, and uncommitted work is not "done" until re-verified in the session.
> | - Digest text never goes into persistent artifacts. A fail-closed leak check (`aitask_repick_context.sh leak-check`) runs before the plan, child, cross-repo and Step 8 writes and the closing message.

> **👁 note:read** id=2026-12-12T20:13:08Z.b0ca8d1e78e4493f55749f99 by=t2392_4 at=2026-12-12T20:13:08Z mode=explicit ids=2026-12-11T10:30:00Z.48848417a9579dd57480961d

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-12T21:49:17Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-13T07:08:38Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-13T07:09:21Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:7a2819456e7feada

> **✅ gate:risk_evaluated** run=2026-12-13T07:09:21Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2392_4/risk_evaluated_2026-12-13T07:09:21Z-risk_evaluated-a1.log`
