---
Task: t2549_fix_trail_skill_headless_bare_invocation_and_pyrun_tmpdir.md
Base branch: main
Output branch: main
---

## Diagnosis

- The remote trail render still reaches the attended scope selector for `MODE:create` without `TARGET:` or `TOPICS:`. A task ID already has a prompt-free scope path in Step 2a.
- Remote Step 2d still instructs the agent to ask “Create this trail as a versioned artifact?” after it prints the proposal. That instruction conflicts with the overview's headless stop and can stall the recommended active-local-task retry.
- The original t2540 suite log records `/tmp/ait_pyrun_3660202_zqkUgQ` in the failures (lines 29784 and 29811) and reports phase 2 running outside the guard after its metadata disappeared (lines 160676–160677). The task description copied a rendered excerpt with the PID missing. The original log path is `/tmp/claude-1000/s/525598188826/scratchpad/py_suite.log`.
- The concurrent t2540 review session's targeted Python runner explicitly logged reclaiming `ait_pyrun_3660202_zqkUgQ` at 15:57:58 UTC, before the original suite ended. The transcript is `~/.codex/sessions/2026/12/15/rollout-2026-12-15T09-37-42-01a278a2-c475-77d1-80bc-274668513cb2.jsonl`, lines 487 and 498. The guard version at t2540 skips empty or nonnumeric PID fields. The numeric PID in the raw log explains why this directory was eligible.
- Reproduced the mechanism with the current guard in a private scratch base. A second shell in a different Linux PID namespace logged reclaiming the first shell's `pyrun` directory while its phase was still running. The guard's owner, group, and holder checks all use the caller's process view. A shared `/tmp` lets one namespace discover directories whose live owners it cannot see.

## Implementation

1. In `.claude/skills/aitask-trail/SKILL.md.j2`, render an immediate stop before Step 2b for bare create under the headless profile, including depth-only invocations. Use the exact guidance “Run `/aitask-trail <active-local-task-id>` at the default depth for a read-only preview.” The active local ID bypasses Step 2b owner recovery and default lite depth bypasses Step 2c scope expansion. In Step 2d, keep the full proposal rendering shared, then render an explicit stop before Step 2e for headless runs. Render the non-skippable create confirmation and its question only for attended profiles. Keep the attended scope prompt and update the argument grammar and affected golden render.
2. In `tests/lib/tmpdir_guard.sh`, record the Linux PID namespace from `/proc/self/ns/pid` beside the owner PID. Parse it strictly and require a matching local namespace before owner, group, and holder evidence can authorize reclamation. Legacy Linux records and unverifiable or foreign namespaces stay on disk. Older guards already decline records with unfamiliar lines. Keep the existing off-Linux path and ordinary cleanup of the current run.
3. Extend `tests/test_trail_skill_contract.sh` to check that all of remote Step 2a is prompt-free, pin the exact retry sentence and stop, and verify attended scope selection remains available. For Step 2d, check that the remote render prints the proposal before explicitly stopping and omits both `AskUserQuestion` and the create-question text. Require the create confirmation and question in Step 2d for both attended renders. Replace the current whole-file confirmation-banner count with assertions scoped to each flow so the existing refresh check stays enforced. In `tests/test_tmpdir_guard.sh`, migrate the ordinary `dead_meta` and inline fixtures to the matching local namespace format. Keep special malformed fixtures and a dedicated unstamped legacy fixture. Add a same-label negative control with an otherwise complete process view and a foreign owner namespace, plus a same-namespace stale control. Assert distinct retention reasons for foreign, legacy, and unavailable namespace evidence. Keep the existing process and mount cases' reason assertions and add one where survival alone would hide a premature return.

## Verification

- Check the trail contract, renderer goldens and resolver behavior for bare and depth-only arguments.
- Run the TMPDIR guard, Python runner exit-status and worker crash suites. Verify the regression fails with the reclaim namespace check removed. Repeat the live two-namespace reproduction with the fix and confirm the first run retains its directory and can still write to it.
- Review and archive through task-workflow Steps 8 and 9. Scope code edits and the commit to the task paths, since the fast profile works on the current branch and the checkout has unrelated work in progress.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.

## Post-Review Changes

### Change Request 1 (2026-12-18)

- **Requested by user:** align the early argument grammar with the headless stop, prevent an old guard from accepting a partially written new Linux metadata record, and document the headless retry on both trail pages.
- **Concern resolutions:**
  - Grammar fixed in the skill template and remote golden. Remote bare and depth-only rows describe the stop, and both attended profiles retain their interactive rows. The contract tests check both outcomes.
  - Partial write fixed in the guard metadata writer/parser. An actual file-size-limited write reproduced a complete version-1 owner prefix that the previous parser accepted. Linux now writes version 2 and requires a valid namespace line, including the explicit unknown marker. A second file-size-limited write produced the new truncated prefix, which both parsers rejected. The guard suite tests the truncated record directly and ordinary fixtures use the correct format.
  - Documentation fixed in `website/content/docs/skills/aitask-trail.md` and `website/content/docs/workflows/implementation-trails.md`. Both explain how to request a read-only preview of an active local task at default depth; the reference also explains that writes require an attended session.
- **Verification:** 297 TMPDIR guard, 373 trail contract, 59 renderer, 72 resolver, 62 Python exit-status, and 19 Python worker-crash assertions passed. Both documentation pages passed the level, prose and claim checks (advanced level, no fresh-reader test required).

## Final Implementation Notes

- **Actual work done:** The headless template renders an immediate bare-create stop with active-local-task default-depth guidance, consistent mode grammar, and an explicit stop after rendering the preview. Attended renders retain both confirmations. Linux guard metadata version 2 records a PID namespace or explicit unknown marker, requires the namespace line when parsing, and permits stale reclaim only when the namespace matches. Version-1 Linux records remain protected and the non-Linux version-1 behavior is preserved. Updated the ordinary and malformed metadata fixtures, the remote golden, the scoped trail contract, and both trail documentation pages.
- **Deviations from plan:** The review found a valid partial-write window with the originally proposed version-1 namespace extension. Version 2 protects against old readers even when the write stops at the owner line. Added the earlier grammar table and documentation updates during review.
- **Issues encountered:** The original t2540 incident was traced to a concurrent guard scan of the numeric-PID directory, not the PID-less name in the rendered excerpt. The baseline reproduction deleted a live directory across two PID namespaces. With the fix, the second namespace retained the directory and the original phase wrote another file successfully. Removing the namespace comparison from an isolated copy made the regression assertions fail. A real file-size-limited write confirmed that old and new readers reject the version-2 truncated prefix.
- **Verification:** All 882 assertions in the six focused suites passed after review (297 guard, 373 trail contract, 59 renderer, 72 resolver, 62 runner exit-status, 19 worker-crash). The full Python suite was outside this run. No changes to the attended goldens were needed.
- **Key decisions:** Keep legacy or unverifiable Linux guard directories for manual cleanup. A matching namespace still requires the existing owner, group, holder, mount and socket evidence. The preview retry is scoped to an active local task at lite depth, avoiding owner selection and deep scope expansion.
- **Documentation review:** `website/content/docs/skills/aitask-trail.md` and `website/content/docs/workflows/implementation-trails.md` both level=ok, prose=ok, reader=not-run(not-beginner), claims=ok, unresolved=0.
- **Upstream defects identified:** None.
