---
priority: medium-high
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: documentation
status: Done
labels: [documentation, codeagent]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1343
implemented_with: codex/gpt6_3_astra
created_at: 2026-12-16 17:02
updated_at: 2026-12-16 18:31
completed_at: 2026-12-16 18:31
---

## Context

Explain decisions in comments across all distributed agent instructions.

Independent of capture and the other children. In the motivating monitor example a task tag suggested a writer, but a copied comment, deletion or unrelated reference cannot establish authorship. Keep comments that explain decisions. Preserve the framework's source traces and commit tags. t1478 owns missing-CLI regeneration issues and t1757 owns wider instructions drift. Neither is a prerequisite for this targeted change.

Parent task `aitasks/t2554_live_agent_edit_attribution_and_comment_policy.md` and approved design `aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md`. This child has no prerequisites.

## Key files to modify

- `seed/aitasks_agent_instructions.seed.md` is the canonical shared guidance. Put the compact policy and example here once.
- `aidocs/framework/code_conventions.md` explains the rationale and required help-source exception. Align the hand-maintained `CLAUDE.md` section without adding a managed block.
- Refresh the managed portions of `AGENTS.md`, `.codex/instructions.md` and `.opencode/instructions.md` through the existing assembly path. Preserve agent-specific text.
- `tests/test_agent_instructions.sh` should exercise real shared seed text in a disposable project as well as the existing fixture.

## Reference files for patterns

Use `assemble_aitasks_instructions`, `insert_aitasks_instructions`, `update_claudemd_git_section` and `update_agentsmd` in `.aitask-scripts/aitask_setup.sh`. Read the current help source-trace rule and markerless CLAUDE.md exception first.

## Implementation plan

1. Compare the shared seed, installed metadata seed and all managed blocks. Identify the setup source for each agent. Reuse the common seed and keep unrelated local or concurrent differences outside the change.
2. Explain why, constraints, invariants and unusual tradeoffs. Prefer “Review is display-only because recovery has three states” over “t2536 added review”. Keep a task link if it leads to valuable reproduction or design evidence. Remove pure attribution only while touching that comment.
3. Preserve mandatory help source references, the existing `<type>: <description> (tNN)` convention and task-data rules. Exclude automatic markers, stripping hooks, lint requirements and general historical cleanup.
4. Exercise the real assembly functions in scratch with agent-specific sections and existing user prose. Run twice and compare bytes. Review generated diffs before bringing only intended managed sections into the checkout.

## Verification steps

- Run `bash tests/test_agent_instructions.sh` and `git diff --check`. Assert the policy is present once per assembled agent, even on a second update.
- Inspect the example in a managed installation and hand-maintained CLAUDE.md. Check that text outside the managed markers, commit formats and required help source traces survive.

## Interrupted split recovery

If the parent split is incomplete, use this direct chat request before doing child work.

> Recover the t2554 split directly from aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md without picking a child. Reconcile the approved child table only.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-16T15:55:14Z status=pass attempt=1 type=human
>
> Note: approval:1fda9e557e6147678d1a0a2ad97533e8:29bf3c36359f69d2

> **✅ gate:review_requested** run=2026-12-16T16:20:46Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-16T16:29:05Z status=pass attempt=1 type=human
>
> Note: approval:2b593ca3ffbc4760babbc34780012131:010d231b84b67fc3

> **🔄 gate:risk_evaluated** run=2026-12-16T16:31:36Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:ff4a6bd1fa01a96a

> **✅ gate:risk_evaluated** run=2026-12-16T16:31:36Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2554_1/risk_evaluated_2026-12-16T16:31:36Z-risk_evaluated-a1.log`
