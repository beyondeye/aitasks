# Test Plan Proposal Procedure

Generates categorized test proposals based on change analysis and gap detection,
then determines the user's preferred action. Referenced from Step 5 of the main
workflow.

**Input:**
- Change analysis from Step 2 (categorized files, diff stats)
- Test coverage map from Step 3 (gaps identified)
- Test results from Step 4 (pass/fail, health score)
- `tier` — context variable: `s` (standard) or `e` (exhaustive). This procedure is never called when `tier = q`.
- Target task's `issue_type` from frontmatter

**Output:**
- Categorized test plan proposals
- User's chosen action (create task, implement, export, skip)

---

## 5a: Generate test proposals `[Tier: s, e]`

Based on change analysis (Step 2) and gap detection (Step 3), propose categorized test ideas:

- **Unit tests:** Individual function behavior, edge cases, error paths
- **Integration tests:** Cross-script interactions, end-to-end command flows
- **Edge cases:** Error handling, boundary conditions, platform compatibility (macOS/Linux)

Each proposal should include:
- What to test (specific function/behavior)
- Why (what risk it mitigates)
- How (test approach, framework to use)

### Regression test hints `[Tier: s, e]` (only for `issue_type: bug` tasks)

When the target task has `issue_type: bug` in its frontmatter, add a **Regression Testing** category to the test proposals:

- **Red-green verification cycle:**
  1. Write a test that reproduces the original bug (expected to fail without the fix)
  2. Verify the test fails without the fix — in a **standalone scratch clone**
     (recipe below), never in the shared checkout
  3. Verify the test passes with the fix in place, in the normal checkout

- Include this as a specific, actionable recommendation in the test plan

**Red side — standalone scratch clone.** Never `git stash` or temporarily revert
the fix in this checkout: other sessions share it, so a stash takes their
uncommitted edits and a temporary revert exposes them to broken code. Never use
a worktree of this repository either — even one not given the data layout
resolves the primary checkout's live `.aitask-data`, so a test that calls a
task-writing helper or `./ait git` would still reach live task records. Use a
clone with its own `.git`, outside the repository:

```bash
red="<scratch-dir>/qa-red"
git clone --quiet --no-hardlinks "$(git rev-parse --show-toplevel)" "$red"
git -C "$red" remote remove origin    # nothing can push back to this repository
git -C "$red" checkout --quiet --detach "$(git rev-parse HEAD)"
```

The clone has no `.aitask-data`, so task helpers inside it act on the clone
alone. A test that needs task data builds scratch-owned fixtures there.

1. **Establish a verified buggy state.** The fix commits come from Step 2b's
   `git log --all` search, so HEAD may not contain them. Every fix commit must
   be an ancestor of HEAD (`git merge-base --is-ancestor <commit> HEAD`), and
   `git -C "$red" revert --no-commit <fix commits, newest first>` must apply
   without conflicts. No fix commits, a commit outside HEAD, or a conflict
   leaves the red side **unverified** — say which, and do not improvise
   another baseline.
2. Copy the new test into the clone and run it there. It is **red** only when it
   fails on the regression assertion it was written for. A build error, an
   import or setup failure, or a different assertion leaves it **unverified**.
   If it passes, the test does not catch the bug.
3. Remove the clone (`rm -rf "$red"` — a directory this run created).
4. Report one of: verified (red on the expected assertion, green with the fix),
   does not catch the bug, or unverified (\<reason\>).

**When `tier = e`:** If the user selects "Implement tests now" in Step 5b, prompt them to actually perform the red-green cycle:
- Write the regression test first
- Offer to run the red side in a standalone scratch clone, using the recipe above
- Confirm the test passes with the fix in the normal checkout

### Edge case brainstorming `[Tier: e]`

**Skip when `tier = s`.** Only run when `tier = e`.

Go beyond standard proposals to brainstorm deeper edge cases:
- Concurrency and race conditions (if applicable)
- Resource exhaustion (large files, many tasks, deep nesting)
- Platform-specific quirks (macOS BSD tools vs GNU, shell version differences)
- Malformed input and corrupt data (broken YAML frontmatter, missing fields)
- Interaction effects between the changed code and other features

## 5b: Determine action `[Tier: s, e]`

{# ---------- qa_mode ---------- #}{% if profile.qa_mode is defined and profile.qa_mode == "create_task" %}
- Display: "Profile '{{ profile.name }}': qa_mode=create_task"
- Proceed to Step 6 (create follow-up test task).
{% elif profile.qa_mode is defined and profile.qa_mode == "implement" %}{# qa_mode: implement #}
- Display: "Profile '{{ profile.name }}': qa_mode=implement"
- Implement the proposed tests, commit them, then proceed to Step 7.
{% elif profile.qa_mode is defined and profile.qa_mode == "plan_only" %}{# qa_mode: plan_only #}
- Display: "Profile '{{ profile.name }}': qa_mode=plan_only"
- Write the test plan to `aiplans/qa_t<task_id>.md` and proceed to Step 7.
{% else %}{# qa_mode: "ask", unset, or empty — interactive #}
Use `AskUserQuestion`:
- Question: "How would you like to proceed with the test plan?"
- Header: "QA Action"
- Options:
  - "Create follow-up test task" (description: "Create an aitask with the test plan for later implementation")
  - "Implement tests now" (description: "Write and commit the proposed tests in this session")
  - "Export test plan only" (description: "Save the test plan to a file without creating a task")
  - "Skip" (description: "End QA analysis without further action")

**If "Skip":** Proceed to Step 7 (Satisfaction Feedback).
**If "Export test plan only":** Write the test plan to `aiplans/qa_t<task_id>.md` and proceed to Step 7.
**If "Implement tests now":** Implement the proposed tests, commit them, then proceed to Step 7.
**If "Create follow-up test task":** Proceed to Step 6.
{% endif %}{# ---------- end qa_mode ---------- #}
