---
title: "Code Review Workflow"
linkTitle: "Code Review"
weight: 70
description: "Systematic code review using review guides, separate from implementation"
depth: [intermediate]
---

Run [`/aitask-review`]({{< relref "/docs/skills/aitask-review" >}}) after you implement something to check the code against your project's [review guides]({{< relref "/docs/concepts/review-guides" >}}), each a checklist for one kind of quality such as security or error handling, and turn what it finds into tasks. The review runs in its own session, apart from the implementation, so each of them starts with a fresh context, and the fixes go through [`/aitask-pick`]({{< relref "/docs/skills/aitask-pick" >}}) like any other task.

## Review code and turn the findings into tasks

In this example you have added payment endpoints under a Python `backend/` directory and want to check them for security and error-handling problems.

1. Start the skill:

   ```
   /aitask-review
   ```

   Choose **Specific paths** and enter `backend/`. Paths, directories and glob patterns work, separated by spaces or commas. To review commits instead, choose **Recent changes**: the skill lists your latest commits ten at a time, leaving out `ait:` commits, and you pick the last 5, the last 10, or a selection such as `1,3-5`.
2. Select the review guides. The skill matches the files against each guide's environment, using project files such as `pyproject.toml`, file extensions, shebang lines and directory names, and lists the guides with their descriptions, best matches first, then the guides for any language, then the rest. For this backend the Python guides come first. Pick one or two guides, here **Security** and **Error Handling**.
3. Read the findings. They are grouped by guide and then by severity, and each one names a location, the problem and a suggested fix:

   ```
   ### Security (2 findings)
   High severity:
   1. backend/payments/refund.py:42 — SQL query built with string formatting. Suggested fix: use a parameterised query
   Medium severity:
   2. backend/payments/webhook.py:15 — Webhook signature is not verified. Suggested fix: check the signature header before parsing

   ### Error Handling (1 finding)
   Low severity:
   3. backend/payments/client.py:67 — Log message omits the order ID. Suggested fix: include it
   ```

   Select the findings to act on, or **Select all findings**. Here you select the first two. If a finding belongs to a task that already exists, the skill offers to send it there as a [note]({{< relref "/docs/concepts/task-notes" >}}).
4. Choose how the findings become tasks: **Single task**, **Group by review guide** or **Separate tasks**. More than one task creates a parent task with one child per guide or per finding. Each task gets the `review` label, and the priority comes from the highest-severity finding you selected. Here **Single task** creates one `high`-priority task with both findings in its description.
5. Choose **Continue to implementation** to plan and implement the fixes now, in the usual `/aitask-pick` workflow, or **Save for later** to pick the task up with `/aitask-pick <id>`. With several tasks, you pick one child to start or save them all.

## Manage the review guides

Review guides live in `aireviewguides/`, in one directory per environment such as `general/`, `python/` and `shell/`. To keep a guide out of the selection, add a pattern for it to `aireviewguides/.reviewguidesignore`, which uses gitignore syntax; [Review Guides]({{< relref "/docs/skills/aitask-review" >}}#review-guides) has an example.

To build up your guide library:

1. Bring in an external coding standard, style guide or checklist from a URL, a local file or a repository with [`/aitask-reviewguide-import`]({{< relref "/docs/skills/aitask-reviewguide-import" >}}). It turns the text into review instructions.
2. Assign each new guide its type, labels and environment with [`/aitask-reviewguide-classify`]({{< relref "/docs/skills/aitask-reviewguide-classify" >}}). The environment decides when the guide is listed first in step 2 above.
3. When classify reports that two guides overlap, combine them or remove the shared checks with [`/aitask-reviewguide-merge`]({{< relref "/docs/skills/aitask-reviewguide-merge" >}}).

## Tips

- Select one or two guides per session. A review against every guide produces more findings than you can act on. To cover other kinds of quality, such as performance or style, run the review again with other guides.
- Use **Recent changes** to review your own work before you move on, while you still remember it.
- For a periodic audit, choose **Specific paths** and review one directory or module at a time against the guides that match it.
- Import your team's own conventions as a guide, so reviews check rules no shipped guide contains.
- To skip the guide selection, set `review_default_modes` in an execution profile to the guides' names, such as `"Security,Error Handling"`. Set `review_auto_continue: true` to go straight on to implementation after the tasks are created. Both keys are described on [`/aitask-review`]({{< relref "/docs/skills/aitask-review" >}}#key-capabilities).
- When adopting a new standard, import it as a guide and review the existing code against it to get the tasks that bring the code in line.
