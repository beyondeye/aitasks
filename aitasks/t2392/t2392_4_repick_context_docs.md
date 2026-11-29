---
priority: medium
effort: low
depends: [t2392_2, t2392_3]
issue_type: documentation
status: Ready
labels: [frozen_agents, documentation]
gates: [risk_evaluated]
anchor: 2392
created_at: 2026-11-29 23:18
updated_at: 2026-11-29 23:18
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
