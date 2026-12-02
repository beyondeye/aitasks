---
Task: t2411_codex_questions_word_start_choice_matching.md
Base branch: main
Output branch: main
---

## Implementation

- [x] In `store.py`, preserve exact and normalized matching and replace fuzzy scoring with a boolean word-start match against labels. Require the first reply word to match the first label word. Track the reply positions that can be reached as label words are matched or filler is skipped, so a filler that also matches a reply abbreviation does not hide another valid alignment. Accept as soon as the reply is covered. Remove the edit-distance code.
- [x] Use `match: word_start` for new matches with no edit metadata. Preserve existing stored provenance. Keep the punctuation and hedge checks, the server-added Other handling, and the refusal hints on their current paths.
- [x] In `Store.submit`, recognize an exact replay of a recorded fuzzy prompt choice before validating it under the new matcher. Keep the occurrence validity and request-shape checks, and restrict the replay to the same question, stored raw text and prompt source on the ordinary choice route. Return the existing duplicate resolution and receipt without changing the answer. Continue to validate all other replies normally.
- [x] Update `ChoiceMatchTests` for the task's acceptance and refusal examples, including ambiguity, leading and intervening words, filler that can also match a prefix, extra words, id handling, and receipt eligibility. Assert that `approve stop` resolves by normalized id and `approve st` resolves to `approve_stop` with `word_start` provenance. Test that a stored typo is replayable with its original provenance and receipt, while the same typo leaves a fresh question unanswered. Update any affected Other or MCP assertions.
- [x] Update the Codex questions developer documentation, the MCP resume tool description and the Codex tool mapping with the new reply instructions. Check the skills and procedures for other copies of the old instructions.

## Verification

Run the attended-questions unit and MCP tests and `git diff --check`. Check refusal hints by submitting ambiguous and unknown replies, and check that the approved option id and literal form answers still behave as before.

## Risk

### Code-health risk: low

The matcher and legacy replay changes are confined to typed choices. The regression tests cover an exact legacy replay, a fresh typo refusal, form answers and approval receipt eligibility through their existing entry points.

### Goal-achievement risk: low

The plan covers the specified positive and negative examples and cases where a filler word and the word after it both start with the reply abbreviation. No separate mitigations are needed beyond this test coverage.

## Post-Review Changes

### Change Request 1 (2026-12-02 11:53)

The user reported that an invisible or digit-only abbreviation could produce an answer and that the reply guidance omitted tier precedence. Both results were reproduced before editing.

- Proper abbreviations now require at least one Unicode letter in `store.py`. Tests verify that a zero-width space and digit-only abbreviations leave fresh questions unanswered, and that a complete numeric word is accepted.
- The Codex tool mapping, the MCP resume tool description, and the developer reference now explain exact and normalized precedence. The regression test verifies that `restart` and `RESTART` select the matching option ID, and `rest` selects the other option by its label.

### Change Request 2 (2026-12-02 12:09)

The user reported that a zero-width space followed by a regular space in the label can match as a complete word. The store reproduced this result and issued a receipt.

- The word-start tier now requires a visible letter or number somewhere in the reply. The four default-ignorable Hangul filler characters do not count toward that requirement or the letter requirement for abbreviations.
- The store regression test covers the space-separated zero-width space, a reply consisting of two invisible tokens, and Hangul fillers. It also confirms that a complete numeric word and exact or normalized matches against a literal invisible label still work.
- The tool mapping, resume tool description, and developer reference document the new guard.

## Final Implementation Notes

- **Actual work done:** Replaced typo matching with anchored label word starts. New matches record `word_start` provenance, and exact replays of saved fuzzy replies return their original resolution and receipt.
- **Deviations from plan:** Added review-driven checks for invisible-only replies and required a visible Unicode letter in each abbreviated word. Documented that exact and normalized matches take precedence.
- **Issues encountered:** The store tests that inspect process ancestry require a parent shell. Running the suite from a shell that stays active resolved the test invocation failures.
- **Key decisions:** Preserve full numeric words and literal choice matches. Skip only defined filler words between matched words, keeping both alignments when a filler can itself match the reply.
- **Verification:** Passed 80 store tests, 9 selection tests, 26 MCP tests, 193 setup checks, and 306 approval-gate checks. Verified replay using an answer recorded by the previous implementation. `git diff --check` passed.
- **Documentation review:** `aidocs/codeagents/codex_questions.md` passed level, prose, and claims checks with zero open findings. The reader test applies to beginner pages, and this page is an advanced reference.
- **Upstream defects identified:** None
