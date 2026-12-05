---
title: "Documentation Review"
linkTitle: "Documentation Review"
weight: 25
description: "How the review step checks the documentation a task changed before it is committed"
depth: [advanced]
---

When the execution profile turns it on, and a task changes documentation pages, the review step of `/aitask-pick` reviews those pages before it asks you to approve the commit, and again after every round of changes you request. The shipped `fast` profile turns it on; see [Turning the review on or off](#turning-the-review-on-or-off). It reviews them against your project's doc-update guide, the file named by `doc_update.guide` in `aitasks/metadata/project_config.yaml` (by default `aitasks/metadata/doc_update_guide.md`). A page that changes after its review is reviewed again before anything is committed.

A task that changed no documentation sees none of this.

## Which pages are reviewed

Only pages that belong to the task are covered, and only under the documentation locations your guide names. The agent decides which changed files are the task's the same way the [`docs_updated` gate]({{< relref "/docs/skills/aitask-gate-docs-updated" >}}) does, so another task's edits in the same checkout are left out. A file that cannot be assigned either way is put to you once, unless the agent itself created or edited it in this session. So is a page that the task's plan names but the agent did not change, because a plan also names files it only cites. The same holds for a page the task committed earlier when it has changed since that commit, through a later commit or an uncommitted edit, and the agent cannot account for the change.

A page that is a symbolic link is not reviewed, and it blocks the commit until it is a regular file or leaves the task's change.

A page the task deleted or renamed stays in the review. Its removal is reviewed too.

## What the review checks

For each page the agent runs [`/aitask-docs-review`]({{< relref "/docs/skills/aitask-docs-review" >}}), which checks the page's reader level and prose and, for beginner-level pages, runs the fresh-reader test.

It then checks the facts the task added or changed on the page against the code: commands, flags, paths, defaults, output and described behaviour. It checks only those facts, not the rest of the page. A fact found wrong is corrected, or dropped with the reason. A fact that cannot be verified is listed as a finding.

For a deleted page, the agent reads the page's last version and records where each of its facts now lives, or why it was dropped.

The review itself edits nothing. The agent applies the fixes, and every page it edits is reviewed again, including a page that received a fact moved from another one.

## What you see

The review prompt starts with a summary of the documentation review:

- for each page, its `level=`, `prose=`, `reader=` and `claims=` results ([Reading the report]({{< relref "/docs/skills/aitask-docs-review" >}}#reading-the-report) explains the first three);
- each finding that was not fixed, with what will happen to it: deferred to a named follow-up task or note, or left as it is with the reason;
- each deleted or renamed page, with where its facts went.

`claims=ok` means every fact the task added was verified. `claims=findings:<n>` counts the facts that could not be.

## When a page is reviewed again

Each result is tied to the exact text that was reviewed, the guide it was reviewed against, and the code files the checked facts rest on.

| What changed since the review | What is redone |
|---|---|
| The page's text | The whole review of that page |
| The guide, or the review skill's own instructions | The whole review of every page |
| A code file that a checked fact rests on | The fact check for that page |
| The page was deleted or renamed | The record of where its facts went |
| Nothing | Nothing; the earlier result is reused |

Edits to any other file do not affect these results.

## Feedback on documentation

When you choose **Need more changes**, the agent handles feedback about documentation the same way whether you typed it or forwarded concerns from a [shadow agent]({{< relref "/docs/workflows/shadow-agent" >}}):

- It first checks each point against the code. A point that is wrong is answered with the evidence and no edit.
- Wording you offer is a suggestion, unless you ask for that exact text.
- A confirmed fix goes on the page that owns that kind of detail under your guide, which may be a different page from the one the point quoted.
- It tells you how each point was resolved: fixed and where, already addressed, incorrect, or deferred.

The changed pages are then reviewed again before the next review prompt.

## Before the commit

After you choose **Commit changes**, the agent compares the task's documentation with what the review prompt showed. It does so twice: straight away, and again immediately before it creates the commit, because it updates the plan file in between.

If a page was edited, created, renamed or deleted in the meantime, or the guide or a code file behind a checked fact changed, nothing is committed. The agent reviews what changed and shows you the review prompt again. Your approval is still what allows the commit.

## Results from the docs_updated gate

When the `docs_updated` gate reviewed a page and applied it, the review step reuses the gate's level, prose and reader results for that page and runs only the fact check. It does so only when the page on disk is exactly the text the gate reviewed and the guide has not changed. A page edited after the gate ran is reviewed in full.

## When the guide is missing or unreadable

If the project has no doc-update guide, the documentation review does not run, and the review prompt says so.

If `aitasks/metadata/project_config.yaml` or the guide cannot be read, the agent asks whether to retry or to continue to the review prompt with the error shown. The commit stays blocked until the guide can be read.

## Turning the review on or off

The `doc_review` key of the [execution profile]({{< relref "/docs/skills/aitask-pick/execution-profiles" >}}) decides whether the review step runs this review. Set it to `true` to turn the review on. When the key is absent or `false`, the review is off. The shipped `fast` profile sets `true`; `default` and `remote` leave it out.

With the review off, the changed pages are not reviewed against your guide, the facts the task added to them are not checked against the code, and nothing checks before the commit that the documentation is the revision that was reviewed. The review prompt shows no documentation summary, and the plan file records no documentation results.

These stay the same either way:

- Your approval at the review prompt is still what allows the commit.
- The commit still includes only the task's own files. When a coding agent commits the approved change through its approval receipt, it still commits the files exactly as they were when you approved them.
- Whether the [`docs_updated` gate]({{< relref "/docs/skills/aitask-gate-docs-updated" >}}) runs does not depend on this key.
- You can still run [`/aitask-docs-review`]({{< relref "/docs/skills/aitask-docs-review" >}}) on any page yourself.

## Fresh-reader tests

Each task has three fresh-reader tests for its review step, counted across all its review rounds. When a beginner-level page is left untested because the three are used, the agent asks whether to test it anyway.

## Where the results are kept

`.aitask-gates/<task-id>/doc_review/` holds them, and it is not committed. The plan file's Final Implementation Notes keep a copy of the last results under **Documentation review**.

## Related

- [`/aitask-docs-review`]({{< relref "/docs/skills/aitask-docs-review" >}}): the review the step runs on each page
- [`/aitask-gate-docs-updated`]({{< relref "/docs/skills/aitask-gate-docs-updated" >}}): the gate that drafts documentation updates for a task
