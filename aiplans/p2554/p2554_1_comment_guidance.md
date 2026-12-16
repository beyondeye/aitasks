---
Task: t2554_1_comment_guidance.md
Parent Task: aitasks/t2554_live_agent_edit_attribution_and_comment_policy.md
Sibling Tasks: aitasks/t2554/t2554_2_edit_hook_feasibility.md, aitasks/t2554/t2554_3_first_observed_edit.md, aitasks/t2554/t2554_4_concurrent_use_evaluation.md, aitasks/t2554/t2554_5_remaining_edit_adapters.md, aitasks/t2554/t2554_6_coordination_and_retrospective.md
Archived Sibling Plans: aiplans/archived/p2554/p2554_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - codex/gpt6_3_astra @ 2026-12-16 17:16
---

# Explain decisions in comments across all distributed agent instructions

Independent of capture and the other children. In the motivating monitor example a task tag suggested a writer, but a copied comment, deletion or unrelated reference cannot establish authorship. Keep comments that explain decisions. Preserve the framework's source traces and commit tags. t1478 owns missing-CLI regeneration issues and t1757 owns wider instructions drift. Neither is a prerequisite for this targeted change.

Parent task `aitasks/t2554_live_agent_edit_attribution_and_comment_policy.md` and approved design `aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md`. This child has no prerequisites.

## Scope and files

- `seed/aitasks_agent_instructions.seed.md` is the canonical shared guidance. Put the compact policy and example here once.
- `aidocs/framework/code_conventions.md` explains the rationale and required help-source exception. Align the hand-maintained `CLAUDE.md` section without adding a managed block.
- Refresh the managed portions of `AGENTS.md`, `.codex/instructions.md` and `.opencode/instructions.md` through the existing assembly path. Preserve agent-specific text.
- `tests/test_agent_instructions.sh` should exercise real shared seed text in a disposable project as well as the existing fixture.

## Existing interfaces

Use `assemble_aitasks_instructions`, `insert_aitasks_instructions`, `update_claudemd_git_section` and `update_agentsmd` in `.aitask-scripts/aitask_setup.sh`. Read the current help source-trace rule and markerless CLAUDE.md exception first.

This checkout has no installed instruction seeds under `aitasks/metadata/`, so assembly reads `seed/`. The three managed files match that output. In the disposable project, copy the real seeds into the metadata directory to exercise the installed path. Use the shared layer for AGENTS.md and managed CLAUDE.md, then include each agent's identification section for Codex and OpenCode. Keep this repository's CLAUDE.md markerless.

## Implementation

1. [ ] Compare the shared seed, installed metadata seed and all managed blocks. Identify the setup source for each agent. Reuse the common seed and keep unrelated local or concurrent differences outside the change.
2. [ ] Explain why, constraints, invariants and unusual tradeoffs. Prefer “Review is display-only because recovery has three states” over “t2536 added review”. Keep a task link if it leads to valuable reproduction or design evidence. Remove pure attribution only while touching that comment.
3. [ ] Preserve mandatory help source references, the existing `<type>: <description> (tNN)` convention and task-data rules. Exclude automatic markers, stripping hooks, lint requirements and general historical cleanup.
4. [ ] Exercise the real assembly functions in scratch with agent-specific sections and existing user prose. Run twice and compare bytes. Review generated diffs before bringing only intended managed sections into the checkout.

## Verification

- Run `bash tests/test_agent_instructions.sh` and `git diff --check`. Assert the policy is present once per assembled agent, even on a second update.
- Inspect the example in a managed installation and hand-maintained CLAUDE.md. Check that text outside the managed markers, commit formats and required help source traces survive.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.

## Completion

At review distinguish measured outcomes, exclusions and untested cases. Record decisions and deviations in the final notes. Follow task-workflow Step 9 for gates, merge if applicable, cleanup and archival. Leave other children and the parent active.
