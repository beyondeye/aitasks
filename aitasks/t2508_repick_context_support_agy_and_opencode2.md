---
priority: low
effort: medium
depends: []
issue_type: feature
status: Ready
labels: [frozen_agents]
anchor: 2392
created_at: 2026-12-13 11:31
updated_at: 2026-12-13 11:31
---

Enable "Re-pick with context" (`ait frozenagent` key `C`, `aitask_frozen.sh restore <id> --repick --with-context`) for agy and OpenCode 2.x re-picks. Today `agent_restore.CONTEXT_CONSUMER_KINDS` is `("claudecode", "codex")`; a re-pick that launches agy or OpenCode is refused with `context_unsupported:<kind>`.

## Current state

- The gate checks the LAUNCH agent, and the record's root must ship that kind's entry in `agent_restore.CONTEXT_CONSUMER_MARKERS` (a per-kind map since t2392_5). A kind with no entry has no consumer.
- The digest source is chosen by the frozen record's kind through `repick_context.TRANSCRIPT_EXTRACTORS` (`claudecode` → `ClaudeExtract`, `codex` → `CodexExtract`). Any other kind gets a capture-tail-only digest.
- Background and rationale: `aidocs/framework/agent_session_store.md`, "### The support gate".

## The bar for adding a kind

A kind enters `CONTEXT_CONSUMER_KINDS` only after a recorded live run in which a replacement of that kind read the digest; rendered procedure text is not proof. Use t2392_5's run as the template (its plan's Final Implementation Notes record the checks): an isolated scratch project and private tmux server, a seeded planning question answered with an exact label, a separate typed canary message, freeze, re-pick with context, then from outside the agent:
- the restore env vars reach the agent's shell; `status` / `show` / `release` run with no approval prompt under the agent's sandbox, against a store with the default store's sandbox permissions;
- digest origins: the typed reply `[user-typed]`, the question answer `[tool-output]`, the marker message `[user-typed]`, the `transcript:<kind>` source;
- the survey line shown verbatim; the prior answer re-asked with "Previously answered" on the chosen option only, pending, then answered fresh;
- leak check before writes; `RELEASED:<record>|<nonce>` and the attempt directory gone.

Run it at least twice: t2392_5's second Codex run exposed a tool-mapping rule (outstanding-question recovery after a "restart") that let a re-pick skip Step 4.

## What each agent lacks

- **OpenCode 2.x** — no session hook records the session (no record identity or transcript path), restore is `resume_unsupported:opencode`, no transcript parser, no live run. Depends on the OpenCode 2.x support work (t2498).
- **agy** — no transcript parser, no live run; its consumer path (stub, tool mapping, how it reaches `prior-session-context.md`) needs its own `CONTEXT_CONSUMER_MARKERS` entry. Depends on agy support (t835).

## Work

1. Survey each agent's session log format (counts only, as `tests/data/repick_context/README.md` does) and add a parser plus synthetic fixtures, or decide on capture-only.
2. Add the kind's `CONTEXT_CONSUMER_MARKERS` entry and gate tests.
3. The live run above; only then add the kind to `CONTEXT_CONSUMER_KINDS` and update the docs that name the supported agents (`website/content/docs/workflows/freeze-and-restore-agents.md`, `website/content/docs/tuis/frozenagent/reference.md` and `how-to.md`, `website/content/docs/development/framework-session.md`, `aidocs/framework/agent_session_store.md`).

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2392_5** id=2026-12-13T13:19:49Z.8877ab8fe1ac59872fac7eac from=t2392_5 from_verified=yes at=2026-12-13T13:19:49Z base=d278f2c4a84a8b7f96c8a39545c5e5c5cf441848 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2392_5 (commit d278f2c4a): adding an agent kind now has to clear one more bar than your body describes.
> | 
> | Besides an entry in CONTEXT_CONSUMER_KINDS and per-kind CONTEXT_CONSUMER_MARKERS (.aitask-scripts/lib/agent_restore.py), a kind can declare versioned capability tokens in CONTEXT_CONSUMER_CAPABILITIES. That is a list of (file, "ait-capability: <name>-vN") pairs that must appear in the destination's own copies.
> | 
> | Codex declares two, each an HTML comment placed just before its rule:
> | - `repick-new-invocation-not-restart-v1` in .agents/skills/codex_tool_mapping.md;
> | - `repick-survey-line-verbatim-v1` in .claude/skills/task-workflow/prior-session-context.md.
> | 
> | Matching rules: a token must appear as a whole token, so no letter, digit, `_`, `-` or `.` directly before or after it. The file must be regular, not a symlink, and at most 512 KiB.
> | 
> | Why: presence alone admitted older frameworks. In t2392_5 live run 2, an older Codex tool mapping resumed the frozen session's open question and skipped the handoff read entirely.
> | 
> | For agy or OpenCode 2.x: if their live proof depends on a rule in a file the destination ships (for example a tool-mapping rule like the not-a-restart one), add a token for it. The tests to copy are in tests/test_agent_restore.py TestContextGate (`test_a_codex_destination_needs_the_capability_tokens`, `test_the_shipped_files_without_their_tokens_are_refused`, `test_a_token_must_match_completely`). The design is described in aidocs/framework/agent_session_store.md "The support gate".
