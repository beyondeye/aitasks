---
priority: low
risk_code_health: medium
risk_goal_achievement: medium
effort: medium
depends: [t2392_2, t2392_3]
issue_type: feature
status: Done
labels: [frozen_agents, session_persistence, codex]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2392
implemented_with: claudecode/opus5_5
created_at: 2026-11-29 23:19
updated_at: 2026-12-13 15:29
completed_at: 2026-12-13 15:29
---

## Context

Parent t2392 adds an opt-in "Re-pick with context" to `ait frozenagent`
(key `C`). It ships gated to re-picks that launch Claude Code:
`agent_restore.CONTEXT_CONSUMER_KINDS = ("claudecode",)` (t2392_2). A re-pick
that would launch Codex or OpenCode is refused with
`context_unsupported:<kind>`. This child removes that limit for Codex, and
decides OpenCode, **only on proof**.

The design is in the parent plan,
`aiplans/p2392_repick_with_prior_session_context.md` (Architecture section 1,
"Support gate"). Read the archived plans of t2392_1, t2392_2 and t2392_3
(`aiplans/archived/p2392/`) for what actually shipped.

## What is and is not established
- The Codex and OpenCode `task-workflow` variants are rendered from the same
  Claude source (`.claude/skills/task-workflow/`; only path rewrites and a
  tool-mapping preamble differ), so the consumer procedure text already
  reaches them.
- **Not established:** that `AITASK_RESTORE_RECORD`, `AITASK_RESTORE_NONCE`
  and `AITASK_RESTORE_CONTEXT` reach the Codex shell tool (Codex has a shell
  environment policy that can filter variables), and that the consumer's
  prompts and steps work under `.agents/skills/codex_tool_mapping.md`.
- No Codex rollout **content** parser exists. `agent_sessions.py` only reads
  rollout identity (`_codex_meta_payload`, `_codex_session_meta`,
  `_codex_rollout_identity`; line 1 is `type: session_meta` with values under
  `payload`). t2392_1's builder uses the capture tail for a non-`claudecode`
  record.
- OpenCode has no session hook installed and no transcript; the restore
  engine already reports `resume_unsupported:opencode` for resume.
- The gate is on the agent the launch will run (read from the launch
  command's `env AITASK_AGENT_STRING=<resolved>` prefix), and the record's
  kind only chooses the digest source. A Codex record relaunched as Claude is
  already allowed and gets a capture-tail digest.

## What to build
1. **Rollout parser.** Repeat the parent's `real_transcript_fixtures` step for
   Codex: survey record types in real local rollouts
   (`$CODEX_HOME/sessions/**/rollout-*.jsonl`) with a throwaway script kept
   outside the repo, pin the observed table in
   `tests/data/repick_context/README.md`, and build synthetic fixtures only.
   Extract the same categories as the Claude parser where the format has them
   (typed user messages, assistant text, function-call names, patched files,
   last errors), with the same bounded reading and trust formatting. A Codex
   record's digest then comes from its rollout instead of the capture tail.
2. **Proof for Codex.** On a live re-pick that **launches** Codex: show that
   the three env vars reach its shell tool (`aitask_repick_context.sh status`
   answers `PRIOR_CONTEXT:`), that the rendered consumer runs under the Codex
   tool mapping (Check 9's survey line, the re-confirm prompts, the leak
   check, the release), and that the helper is allowed by
   `.codex/rules/default.rules`. Record the run in the plan's Final
   Implementation Notes.
3. **Only then** add `codex` to `CONTEXT_CONSUMER_KINDS`, with the gate tests
   updated.
4. **OpenCode.** Either enable capture-only with the same proof, or leave it
   gated and record why in `aidocs/framework/agent_session_store.md`.
5. Update the docs written by t2392_4 for the newly supported agent.

## Key files
- `.aitask-scripts/lib/repick_context.py` (rollout parser),
  `.aitask-scripts/lib/agent_restore.py` (`CONTEXT_CONSUMER_KINDS`),
  `tests/test_repick_context.py`, `tests/test_agent_restore.py`,
  `tests/data/repick_context/`.
- Possibly `.codex/config.toml` / `seed/codex_config.seed.toml` if the shell
  environment policy needs the variables allowed — check
  `aidocs/framework/aitasks_extension_points.md` before touching install
  files.

## Reference files for patterns
- `aidocs/framework/adding_a_new_codeagent.md`,
  `aidocs/framework/skill_authoring_conventions.md`.
- `tests/test_agent_sessions_transcripts.py` and
  `tests/data/session_hooks/transcript_layout.json` for rollout fixtures.

## Verification
- Parser tests against the pinned Codex fixtures, including the hostile
  fixture assertions from t2392_1.
- Gate tests: a record whose launch resolves to Codex now passes; OpenCode
  matches the decision taken.
- The live Codex run above, recorded.
- `./.aitask-scripts/aitask_skill_verify.sh`.

## Must not happen
Do not add an agent to `CONTEXT_CONSUMER_KINDS` on the strength of the
rendered text alone. The entry is the claim that a replacement of that kind
reads the digest; without the live proof it would let the feature report a
handoff nobody consumes.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2392_2** id=2026-12-08T09:20:06Z.d1a5d518d35be11dfc4221eb from=t2392_2 from_verified=yes at=2026-12-08T09:20:05Z base=164f87a4d5b73120cab04e94755484a2190cd510 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2392_2 (landed in 1a8080b4b), not an instruction.
> | 
> | As landed, `context_blocker` in `.aitask-scripts/lib/agent_restore.py` checks
> | the launch agent's kind against `CONTEXT_CONSUMER_KINDS` and then requires
> | every path in ONE kind-independent tuple, `CONTEXT_CONSUMER_MARKERS`, to be a
> | regular file under the record's project root:
> | 
> |     .aitask-scripts/aitask_repick_context.sh
> |     .claude/skills/task-workflow/prior-session-context.md
> | 
> | The second marker is the Claude Code tree's consumer procedure. If only `codex`
> | is added to `CONTEXT_CONSUMER_KINDS`, a Codex relaunch is gated on the Claude
> | procedure file existing, not on a Codex consumer under `.agents/skills/` —
> | it would pass in a project that ships the Claude procedure but no Codex one,
> | and fail in one that ships only the Codex one.
> | 
> | So enabling Codex likely also needs the markers keyed per kind (e.g. a
> | kind -> marker tuple map), with gate tests for: codex + Codex marker only,
> | codex + Claude marker only, and claudecode unchanged. Refusal reason today for a
> | missing marker is `context_unsupported:destination`.
> | 
> | Also relevant: a published attempt's launch command is prefixed with
> | `env AITASKS_REPICK_CONTEXT_DIR=<store>` (shell-quoted), so a Codex consumer
> | reading via `aitask_repick_context.sh show` inherits the right store with no
> | extra plumbing.

> **✉ note:t2392_4** id=2026-12-12T21:56:55Z.bb2ef921d3c261bbfa41713e from=t2392_4 from_verified=yes at=2026-12-12T21:56:55Z base=1910a13d289548f97448c91d16fae0024c80fecd base_branch=main dirty=yes host=omg16
>
> | t2392_4 documented "Re-pick with context" (key C). Advisory: these doc spots state the Claude-Code-only support gate (CONTEXT_CONSUMER_KINDS = ("claudecode",)) and need updating if t2392_5 widens it to Codex or OpenCode:
> | 1. website/content/docs/workflows/freeze-and-restore-agents.md: the "Limits" bullet "Re-pick with context works only when the re-pick will launch Claude Code…", and the sentence "The summary is built from … for a Claude Code agent, from its session transcript".
> | 2. website/content/docs/tuis/frozenagent/reference.md: "### Re-pick with context", refusal-table row "the re-pick would launch an agent other than Claude Code".
> | 3. website/content/docs/tuis/frozenagent/how-to.md: "### Re-pick with its earlier context", step 2 ("Only a re-pick that launches Claude Code…").
> | 4. website/content/docs/development/framework-session.md: "### Support check" ("It must be Claude Code…") and "### The summary" (only a Claude Code transcript is parsed; other kinds use the capture tail).
> | 5. aidocs/framework/agent_session_store.md: "### The support gate" (names CONTEXT_CONSUMER_KINDS and t2392_5).
> | A Codex rollout parser would also change the digest-source sentences in 1, 4 and the aidocs section.
> | As of this moment these edits are uncommitted in the working tree (t2392_4 commits them at its review step), so find them by heading, not line number.

> **👁 note:read** id=2026-12-13T07:17:15Z.953b33dedc5cd56f777972da by=t2392_5 at=2026-12-13T07:17:15Z mode=explicit ids=2026-12-08T09:20:06Z.d1a5d518d35be11dfc4221eb,2026-12-12T21:56:55Z.bb2ef921d3c261bbfa41713e

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-13T08:43:42Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-13T11:15:39Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-13T13:29:49Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:b6f638953f0d7356

> **✅ gate:risk_evaluated** run=2026-12-13T13:29:49Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2392_5/risk_evaluated_2026-12-13T13:29:49Z-risk_evaluated-a1.log`
