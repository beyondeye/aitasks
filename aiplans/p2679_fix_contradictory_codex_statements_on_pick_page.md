---
Task: t2679_fix_contradictory_codex_statements_on_pick_page.md
Base branch: main
Output branch: main
plan_verified: []
---

# Correct the Codex "continue" guidance on the skill pages (t2679)

## Context

`website/content/docs/skills/aitask-pick/_index.md` contradicts itself:

- Line 21 (the Codex CLI note): Codex carries the workflow through implementation and finalization on
  its own. Prompt it only if it stops short.
- Line 34 (step 10, "Post-implementation"): in Codex wrappers you will most of the time need to
  continue to this phase explicitly.

Line 21 is the current statement. What the git history and the tree show:

- t317 (`80f977f5c`, 2026-03-05) added the "most of the times" wording in both places. The reason it
  gave was that Codex could ask questions only in plan mode.
- t862 (`22ecb76f9`, 2026-05-31) removed that reason and rewrote the note, but not step 10.
- t2281 (`530a62f96`, 2026-11-13) updated the note again for the question server, and again missed step 10.
- `seed/codex_config.seed.toml:82` registers the `aitask_questions` server today.

**The note is incomplete too (found in plan review, confirmed).** It says to prompt Codex to continue
whenever it stops short. One normal reason for a stop is an unanswered question:

- `.agents/skills/codex_tool_mapping.md:94-125`: after a timeout or Esc, Codex names the waiting question
  and ends its turn. It starts no work that depends on the answer (implementation, commit, archive). A
  reply that does not clearly answer the question leaves it open.
- Lines 439-444 of the same file say this for the review question before the commit.

So `Good, now continue` does not help while a question waits. The user must answer the question.

The note is identical, word for word, on seven skill pages. `known-issues.md:69` gives the same
unqualified advice. All of them are corrected, so that the copies stay the same.

This was checked from history, configuration, the Codex instructions and docs. No live Codex session
was run.

## Files to change

- `website/content/docs/skills/aitask-pick/_index.md`
- `website/content/docs/skills/aitask-explore.md`
- `website/content/docs/skills/aitask-fold.md`
- `website/content/docs/skills/aitask-review.md`
- `website/content/docs/skills/aitask-pr-import.md`
- `website/content/docs/skills/aitask-pickrem.md`
- `website/content/docs/skills/aitask-pickweb.md`
- `website/content/docs/installation/known-issues.md`

## Steps

1. **Step 10 of the pick page (line 34).** Delete the last sentence:

   > In Codex wrappers, after implementation, most of the times you will need to explicitly continue to
   > this phase (for example: `Good, now finish the workflow` or `Good, now continue`)

   Step 10 then ends at "…and merges the branch if a worktree was used", with no final period, like the
   other steps in the list.

2. **The Codex CLI note, on all seven skill pages.** Keep its first sentence. Replace the second one:

   Old:

   ```
   If it ever stops short, prompt it to continue — e.g., `Good, now finish the workflow` or `Good, now continue`.
   ```

   New:

   ```
   If it stops while a [question is waiting]({{< relref "/docs/installation/known-issues" >}}#interactive-checkpoints), answer that question: until you do, Codex does not start any work that depends on the answer. If it stops short and no question is waiting, prompt it to continue — e.g., `Good, now finish the workflow` or `Good, now continue`.
   ```

3. **`known-issues.md:69`.** Change "If it does, prompt it to" to:

   ```
   If it does and no [question is waiting](#interactive-checkpoints), prompt it to
   ```

   Line 17 of that page stays. It is about medium-effort models of any agent that skip steps, not about
   Codex questions.

## Verification

- `grep -rnE 'most of the times|In Codex wrappers|If it ever stops short' website/content` prints nothing.
- The Codex note is still identical on all seven pages (one distinct line from
  `grep -h 'Codex CLI note' … | sort -u`).
- `git diff --stat` lists only the eight files above: two changed lines on the pick page, one on each
  other page.
- `cd website && python3 check_links.py --build` passes. It also checks the `#interactive-checkpoints`
  fragment.

After approval of the change: Step 9 (Post-Implementation) of the task workflow archives the task and
plan. The work is on the current branch, so there is nothing to merge.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.

## Final Implementation Notes

- **Actual work done:** The three steps were done as planned. The outdated sentence was removed from step 10
  of the pick page. The Codex CLI note on seven skill pages, and the workaround in Known Issues, now tell
  the reader to answer a waiting question first, and to prompt Codex to continue only when no question is
  waiting.
- **Deviations from plan:** None.
- **Files added during implementation:** None
- **Issues encountered:** The first plan kept the Codex note as it was. The plan review pointed out that the
  note's "prompt it to continue" advice does not help while a question is waiting. This was confirmed in
  `.agents/skills/codex_tool_mapping.md`, and the plan was widened to all copies of the note.
- **Key decisions:** The seven copies of the note stay identical. No live Codex session was run: the
  evidence is the git history, the seed configuration and the Codex instructions.
- **Documentation review:** All facts this task added were checked (`claims=ok` on all eight pages).
  `aitask-pick`: level=findings:1, prose=findings:1, reader=subagent. `aitask-explore`, `aitask-fold` and
  `known-issues`: level=ok, prose=findings:1, reader=not-run(not-beginner). `aitask-review`,
  `aitask-pr-import`, `aitask-pickrem` and `aitask-pickweb`: level=ok, prose=ok, reader=not-run(not-beginner).
  Every finding is in older text. Left as they are: undefined terms and config keys on the beginner-level
  pick page, which also does not say what a skill or a task is or where to type the command; page-history
  wording on the pick and explore pages; a skill-internal step number on the fold page; two style points in
  Known Issues. Deferred: the three defects below.
- **Upstream defects identified:**
  - `website/content/docs/skills/aitask-pickweb.md:26 — the Codex note says that Codex archives the task on its own, while the page says that archival cannot happen in a web session`
  - `website/content/docs/skills/aitask-pick/_index.md:46 — says that the merge goes back to the base branch, while step 6 on the same page names a separate merge target`
  - `website/content/docs/skills/aitask-pick/_index.md:32 — step 8 says that the parallel-admission preflight always runs first, while line 66 says that it ships off (every shipped profile sets it to "off")`
