---
Task: t2561_codex_questions_remove_word_start_filter.md
Base branch: main
Output branch: main
---

## Implementation

1. [x] In `.aitask-scripts/aitask_questions/store.py`, remove `_hedged`, `HEDGE_WORDS`, the `unicodedata` import, and `and not _hedged(reply)` from `_resolve`. Keep the visible-character check, exact and normalized tiers, ordered label prefixes, filler skips, and literal-only handling of Other. Update the matcher docstring to describe surviving punctuation and symbols as part of the words being compared.
2. [x] Update the resume tool description in `.aitask-scripts/aitask_questions/server.py` and the rules in `aidocs/codeagents/codex_questions.md`. Document that `no` can select “Notify the team” and `approve no` can select “Approve now” when the match is unique. Under “Interactive checkpoints” in `website/content/docs/installation/known-issues.md`, show how `no` selects “No, skip” when it uniquely matches and how an ambiguous reply leaves the question open. Check `.agents/skills/codex_tool_mapping.md` against the revised semantics. Its existing wording already describes the general matching rule.
3. [x] Update `tests/test_aitask_questions.py`. Move `no merg` to the accepted cases, add the unique-prefix examples, and replace the punctuation veto test with examples where embedded punctuation or symbols match a label prefix. Verify that `no` remains pending with “No, skip” and “Notify the team” when neither ID matches. Retain coverage for typos, unmatched extra words, and skipped non-filler words such as `not` in “Do not delete branch”.
4. [x] In `tests/test_aitask_questions_mcp.py`, open fresh occurrences with the original t2551 options, “No, skip (Recommended)” (`skip`) and “Yes, I'll write the items” (`write_items`). Call `aitask_question_resume` with `no`, `NO.`, `no skip`, and `n` and expect `skip` with `word_start` provenance. Expect `yes` to select `write_items` with `word_start` provenance. Expect `skip` and `write_items` to select their respective options with `exact` provenance. For each reply, assert completion, the resolved ID and label, and the original raw reply in the recorded answer.

## Verification

- Run `tests/test_aitask_questions.py` and `tests/test_aitask_questions_mcp.py` with the repository's Python test environment.
- Check the scoped diff and run `git diff --check` on the changed paths.
- Follow shared workflow Step 9 for finalization and archival.

## Risk

### Code-health risk: low

None identified.

### Goal-achievement risk: low

None identified.

## Post-Review Changes

### Change Request 1 (2026-12-16 17:38)

- The user asked to qualify when `no` leaves a question open.
- The public example now limits ambiguity to competing label prefixes and states that a whole ID or label takes precedence.
- Fixed in `website/content/docs/installation/known-issues.md`. With the same two labels, verified ambiguity with ID `skip` and exact and normalized matches with ID `no`.

## Final Implementation Notes

- **Actual work done:** Removed the word-start veto and updated server help, the internal matching rules, and the public prompt example. The original manual-verification choices now accept `no`, `NO.`, `no skip`, `n`, and `yes` through MCP. The tests verify the raw replies and matching precedence.
- **Deviations from plan:** None. The public example was refined during review to clarify when ID and label matches take precedence over prefixes.
- **Issues encountered:** The initial store suite invocation ran with PID 1 as its parent and failed two process-ancestry tests. Preserving the shell as the test process's parent resolved both. All 82 store tests and 37 MCP tests passed. The scoped diff passed `git diff --check`.
- **Key decisions:** Used the original `skip` and `write_items` IDs in the MCP fixture. The matcher uses the same rules for every label.
- **Documentation review:** `website/content/docs/installation/known-issues.md` fits its intermediate level. The matching claims passed verification. The fresh-reader test applies to beginner pages. The review found that the existing introduction repeats the title and headings. Its rewrite is outside this task's scope.
- **Upstream defects identified:** None
