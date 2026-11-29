---
title: "Upstream Defect Follow-up"
linkTitle: "Upstream Defect Follow-up"
weight: 78
description: "Automatic prompt to spawn a follow-up bug task when diagnosis surfaces a separate, pre-existing defect"
depth: [intermediate]
---

While fixing a bug you often find a second one: a pre-existing defect in other code, whether or not it caused the symptom you are fixing. After you commit, [`/aitask-pick`]({{< relref "/docs/skills/aitask-pick" >}}) offers to turn it into its own `bug` task, with the reasoning that found it copied into the new task. It reads the defect from one bullet in the task's plan. For follow-ups you ask for yourself, see [Follow-Up Tasks]({{< relref "/docs/workflows/follow-up-tasks" >}}); missing tests go through [`/aitask-qa`]({{< relref "/docs/skills/aitask-qa" >}}), which proposes a test plan and creates a `test` task.

## Record the defect in the plan

When you approve **Commit changes** at the review step, the agent completes the plan's `## Final Implementation Notes` section, which always includes the bullet **Upstream defects identified**. It lists each defect as `path/to/file.ext:LINE — short summary`:

```markdown
- **Upstream defects identified:**
  - src/sync/queue.py:88 — retry counter never resets after a successful send
  - backend/auth/session.go:140 — expired sessions are kept in the cache
```

When there is none, the bullet reads:

```markdown
- **Upstream defects identified:** None
```

Style or lint cleanups, refactoring ideas, missing tests, unrelated TODOs and future ideas do not belong in the bullet. The offer reads this bullet. A defect written anywhere else in the plan is found only by a re-read of the whole plan, and that re-read runs when the bullet names no defect (see [Details](#details)). If you noticed a defect during the work, tell the agent so it goes in this bullet and not in a side note or an "Out of scope" section. The new task's body copies the bullet's text, so a precise file and line help whoever picks it up.

## Answer the offer

1. Approve **Commit changes**. The code and the plan are committed.
2. The agent shows the first defect and asks whether to create a follow-up task for it, noting how many more there are when the bullet lists several. This happens before the manual-verification offer. No profile setting skips it, nor does telling the agent to work without stopping or not to ask; to settle it in advance, tell the agent before the question appears to skip the follow-up or to create it. There is no question when the plan names no defect.
3. Choose **Yes, create follow-up task** to create one `bug` task covering every listed defect, or **No, skip** to keep the defects only in the plan, which is archived with the task. Skip when the defect is already tracked elsewhere or is worth keeping only as information.

The agent shows the new task's file path. The task is grouped with the task it came from in the board's By-Topic view ([How to Filter by View Mode]({{< relref "/docs/tuis/board/how-to" >}}#how-to-filter-by-view-mode)), and you pick it later in a fresh session.

## Details

- **The plan file.** The offer reads `aiplans/p<id>_<name>.md`, or `aiplans/p<parent>/p<parent>_<child>_<name>.md` for a child task. With no plan file there is no offer.
- **How the bullet is read.** When the bullet lists defects, the offer uses them as listed and does not re-read the plan. When the bullet is missing, empty or reads `None` (in any letter case, with any spacing), the agent re-reads the whole plan, including **Issues encountered**, **Deviations from plan**, "Out of scope" sections, side bullets and free prose, for a pre-existing defect in other code. The re-read exists because a defect is easily lost when it is recorded elsewhere in the plan, or left out of the bullet because it did not cause the symptom. Each defect it finds is written in the bullet's form, without a line number when the plan gives none, and offered as above. The plan file is not changed. When the re-read finds nothing, there is no offer.
- **The question** reads "Diagnosis surfaced an upstream defect: `<first defect bullet verbatim>`. Create a follow-up aitask for it?". With more than one defect it ends with "(+`<N-1>` more — all will be folded into the new task body)".
- **The new task.** It is a new top-level (parent) task, never a child of the original. It has `issue_type: bug`, priority `medium` (`high` when the defect is breaking other flows), effort `low` unless the diagnosis suggests more, the topic labels of the original task, and a name derived from the first defect's summary. `followup_kind: upstream_defect` marks it as a follow-up of this kind, and its `anchor` is the original task's topic root, which is what groups the two on the board. It does not depend on the original task.
- **The new task's body** has an **Origin** section naming the original task, an **Upstream defect** section with every bullet copied verbatim, a **Diagnostic context** section with the plan's reasoning that surfaced the defect (typically its **Issues encountered** and **Deviations from plan** entries), and a **Suggested fix** section when the fix direction is known.
