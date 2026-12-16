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

# Keep task IDs out of source comments that attribute edits

## Rule to distribute

When implementing a task, omit its ID from new or edited source-code comments
that label or attribute the edits. For example, omit `// t1234: Handle empty input`
and `// Added by t1234`. Record the task ID in the commit message using the
existing format.

## Scope

The user narrowed this child to task-ID tagging during plan review. Leave general comment style, existing source traces, historical cleanup and `aidocs/framework/code_conventions.md` unchanged. This child is independent of edit capture.

## Implementation

- [x] Add the rule beside the commit format in `seed/aitasks_agent_instructions.seed.md` and in hand-maintained `CLAUDE.md`. Preserve the existing commit format and keep CLAUDE.md markerless.
- [x] Use the existing setup functions in `.aitask-scripts/aitask_setup.sh` in scratch to regenerate `AGENTS.md`, `.codex/instructions.md` and `.opencode/instructions.md`. Review diffs and bring back only the new rule.
- [x] Extend `tests/test_agent_instructions.sh` with one disposable project using the old fixture metadata and four old managed blocks surrounded by project text. Stage the real instruction seeds under `seed/`. Check that the old metadata still takes precedence and the rule is absent.
- [x] Source `install.sh --source-only` in a subshell with `INSTALL_DIR` set to the fixture after sourcing. Run `install_seed_codex_config` and `install_seed_opencode_config`. Check that the installed shared seed matches the real one and move the fallback directory aside.
- [x] Run `update_agentsmd`, `update_claudemd_git_section` and the Codex/OpenCode `assemble_aitasks_instructions` and `insert_aitasks_instructions` calls twice. Assert that each file gets the task-ID rule once, retains project text and the applicable agent instructions, and remains byte-identical on the second run.

## Verification

Run `bash tests/test_agent_instructions.sh` and `git diff --check`. In scratch, confirm the upgrade check fails if the shared seed refresh is skipped. Inspect the two examples and the existing `<type>: <description> (tNN)` format in the resulting instructions, including this repository's CLAUDE.md.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.

## Completion

Record results in the final notes after review. Follow task-workflow Step 9 for gates, cleanup and archival of this child only.

## Final Implementation Notes

- **Actual work done:** Added the user's task-ID rule and both examples next to the commit format in the shared seed and hand-maintained CLAUDE.md. Regenerated the managed AGENTS.md, Codex and OpenCode instructions with the setup writers. Added an upgrade test that starts with stale metadata and four existing blocks, invokes both installer seed helpers, removes fallback access and checks the results of two setup runs.
- **Verification:** All 182 assertions in `bash tests/test_agent_instructions.sh` passed. The negative control failed at the metadata comparison when the shared seed copy was omitted. The upgraded blocks matched the shipped instructions, preserved project prose and remained byte-identical on the second run. Verified both examples and the commit format in all five files. `git diff --check` passed.
- **Deviations from plan:** None from the approved revision. The user narrowed the original scope to task-ID tagging. No general style changes or historical cleanup.
- **Issues encountered:** The first documentation check lacked a stored record for the empty set. Verified all six file hashes against the approval, recorded the empty scope and confirmed it matched.
- **Key decisions:** The fixture uses local setup writers and seed installers without downloading a release or requiring installed agent CLIs.
- **Documentation review:** No documentation changed under the guide's roots. The user excluded three unrelated pages.
- **Upstream defects identified:** None
- **Notes for sibling tasks:** The shared rule applies to new or edited source comments that label or attribute changes. Commit tags and help-source traces remain unchanged. This work adds no edit capture or enforcement.
