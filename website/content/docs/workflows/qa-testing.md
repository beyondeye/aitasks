---
title: "QA and Testing Workflow"
linkTitle: "QA and Testing"
weight: 75
description: "Systematic test coverage analysis and follow-up task creation"
depth: [intermediate]
---

Run [`/aitask-qa`]({{< relref "/docs/skills/aitask-qa" >}}) on a task after it is implemented to find the changed code that no test covers, run the existing tests, and turn the missing tests into a follow-up task. A plan that [`/aitask-pick`]({{< relref "/docs/skills/aitask-pick" >}}) writes says how to test the change, so tests normally land together with the feature. `/aitask-qa` helps when that session had no room left for tests, when edge cases came to light after the work landed, or when your team works in two passes: a quick implementation first, then a round that hardens the tests. The skill never changes the task's status or takes its lock.

## Find and fill the test gaps of a task

In this example, task 42 added CSV export to a frontend app, and you want to know whether its tests are enough.

1. Run the skill with the task's ID:

   ```
   /aitask-qa 42
   ```

   Without an ID, it lists recently archived tasks and tasks that are Done or Implementing to choose from. It works on child tasks too, such as `/aitask-qa 16_2`.
2. Choose a tier. **Quick** runs the existing tests and lint only. **Standard** also analyses the task's changes, maps them to tests, scores the result and proposes tests. **Exhaustive** adds edge-case ideas and re-runs the tests to back each result with output. Only Standard and Exhaustive propose tests or create a task. The [three tiers]({{< relref "/docs/skills/aitask-qa" >}}#three-tiers) list what each one runs. For the export feature, choose Standard.
3. Read the change analysis. The skill finds the commits whose message carries `(t42)`, sorts the files they changed into source, tests and config, and looks for a test for each source file. Here `src/export/csv.ts` has `src/export/csv.spec.ts`, and `src/export/download.ts` has no test, so it is a gap. When the task has no commits yet, the skill works from its plan instead.
4. Read the test results. The skill runs your configured test and lint commands, or the tests it finds, and lists each one as passed, failed or not run. Standard and Exhaustive add a health score out of 100 that weighs lint, test results, test coverage of the changed files and edge cases. Here lint is clean, all tests pass and the edge cases are covered, but one of the two changed source files has no test, so coverage scores 50 of 100 and the total is 85.
5. Review the proposed tests. They target the gaps, such as unit tests for `download.ts` and an error-path test for a failed download. For a task whose `issue_type` is `bug`, they include a regression test that fails without the fix. Then choose what happens next: **Create follow-up test task**, **Implement tests now**, **Export test plan only** or **Skip**.
6. Choose **Create follow-up test task**. The new task has the test plan in its description, the `test` issue type and the labels `testing` and `qa`, and it groups with task 42 in the board's topic views. When the analysed task is a child, the follow-up is created as a sibling child under the same parent. Pick it up later in a fresh session with `/aitask-pick <new-id>`.

If a gap belongs to a different task that already exists, the skill offers to send it there as a [note]({{< relref "/docs/concepts/task-notes" >}}) instead.

## Configure the test and lint commands

Set the commands in `aitasks/metadata/project_config.yaml`:

```yaml
test_command: "npm test"
lint_command: "npm run lint"
```

When neither `test_command` nor `lint_command` is set, the skill looks for tests itself: `tests/test_*.sh` files, a `pytest.ini`, a `package.json` test script or a `Makefile` test target. The configured command is faster and more reliable. [Build Verification]({{< relref "/docs/skills/aitask-pick/build-verification" >}}) describes `test_command`, `lint_command` and `verify_build`.

To skip the prompts, set the QA keys in an execution profile:

```yaml
qa_tier: s            # q (Quick), s (Standard) or e (Exhaustive)
qa_mode: create_task  # or: ask, implement, plan_only
qa_run_tests: true    # false skips running the tests
```

The keys are listed on [Execution Profiles]({{< relref "/docs/skills/aitask-pick/execution-profiles" >}}).

## Tips

- Start with Quick for a confidence check while you develop, and stop there if the result satisfies you. Use Standard after you implement a task, and Exhaustive before a release or for security, data-integrity and high-traffic code paths.
- After a bug fix, use Standard or Exhaustive, so the proposals include a regression test.
- To catch test debt that built up over a sprint, run `/aitask-qa` on several recently archived tasks in turn.
- Set `test_command` early, so every run uses the same command.
