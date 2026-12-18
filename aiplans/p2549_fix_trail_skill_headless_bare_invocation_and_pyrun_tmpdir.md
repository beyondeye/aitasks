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
