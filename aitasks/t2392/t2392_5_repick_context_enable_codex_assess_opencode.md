---
priority: low
effort: medium
depends: [t2392_2, t2392_3]
issue_type: feature
status: Ready
labels: [frozen_agents, session_persistence, codex]
gates: [risk_evaluated]
anchor: 2392
created_at: 2026-11-29 23:19
updated_at: 2026-11-29 23:19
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
