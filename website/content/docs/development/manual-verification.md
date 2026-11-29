---
title: "Manual Verification Rules"
linkTitle: "Manual Verification"
weight: 17
description: "The checklist format and its parser, where checklists are seeded, the verification loop's input rules, autonomous runs and their run record, the follow-up created for a failed item, and archival with deferred items"
depth: [advanced]
---

A task with `issue_type: manual_verification` holds a checklist of checks only a person can make, and picking it runs that checklist instead of planning and implementing. [Manual Verification]({{< relref "/docs/workflows/manual-verification" >}}) covers writing a checklist and running one; the stored fields are in [Task Format]({{< relref "/docs/development/task-format" >}}#frontmatter-fields).

## The checklist section

The checklist is the first section of the task body whose heading is `## Verification Checklist`, `## Verification` or `## Checklist`, in any letter case. It ends at the next `##` heading. An item is a line of the form `- [<marker>] <text>`, at any indent, and the marker gives its state:

| State | Line |
|---|---|
| pending | `- [ ] text` |
| pass | `- [x] text — PASS YYYY-MM-DD HH:MM` |
| fail | `- [fail] text — FAIL YYYY-MM-DD HH:MM follow-up t<new_id>` |
| skip | `- [skip] text — SKIP YYYY-MM-DD HH:MM <reason>` |
| defer | `- [defer] text — DEFER YYYY-MM-DD HH:MM` |

Pass, fail and skip are terminal; pending and defer are not. Any state can carry a note after the timestamp: a skip's reason, `follow-up t<new_id>` on a fail, `auto: <summary>` on an item an agent resolved.

- **The annotation is rewritten on every change.** Marking an item strips its old ` — STATE YYYY-MM-DD HH:MM …` suffix and writes the new one, so repeated marks do not pile up. An em dash inside the item's own text is kept. A ` — ` inside a note is written as ` -- `.
- **Group headings are not items.** A checkbox line whose text ends with `:` and is followed by a more deeply indented item only groups the items under it. It gets no number and cannot be marked.
- **Plain bullets are not items.** A `- text` line carries no state, so a section written only with plain bullets has zero items. Bullets written with `*`, and `- ` bullets whose text starts with `[` (a leading link, or a capital `[X]`), are neither items nor convertible.
- **Item numbers** count items from 1 in file order, skipping group headings.

Every write replaces the file atomically and sets the task's `updated_at`.

## The parser

`./.aitask-scripts/aitask_verification_parse.sh <subcommand> <task_file> [<arguments>]` reads and changes the checklist; a subcommand's own arguments, as listed below, follow the task file. On an error it prints `error: <message>` on stderr, exits 1 and leaves the file unchanged. An unknown subcommand or state is a usage error, which exits 2. `./.aitask-scripts/aitask_verification_parse.sh --help` lists the subcommands.

| Subcommand | Does | Output |
|---|---|---|
| `parse [--strip-annotations]` | Lists the items. `--strip-annotations` removes each item's state suffix from the text. | One `ITEM:<n>:<state>:<file line>:<text>` line per item |
| `summary` | Counts the items by state. | `TOTAL:<n> PENDING:<n> PASS:<n> FAIL:<n> SKIP:<n> DEFER:<n>` |
| `terminal_only` | Checks whether every item is terminal. | Nothing and exit 0 when all are; otherwise `PENDING:<n>` and/or `DEFERRED:<n>` and exit 2 |
| `set <n> <state> [--note <text>]` | Marks item `n` as `pass`, `fail`, `skip`, `defer` or `pending`, stamped with the current time. | Nothing; fails when there are no items or `n` is out of range |
| `seed --items <file>` | Appends a `## Verification Checklist` section at the end of the body, one pending item per non-blank line of the file. | Nothing; refuses when a checklist section already exists, or when the file is missing or blank |
| `convert` | Turns every plain `- ` bullet in the checklist section into a pending item, keeping its text and indent, except a bullet whose text starts with `[`. Checkbox items are left as they are, so a half-converted checklist is safe to convert. | Nothing; refuses when there is no checklist section, or no plain bullet in it |

`seed` and `convert` cover the two shapes of an empty checklist: `seed` the task with no checklist section, `convert` the section written with plain bullets. A section with neither checkbox items nor plain bullets, such as a bare heading, is refused by both; add its items by hand.

## Where checklists are seeded

The sibling of a split and the post-commit follow-up are created by `./.aitask-scripts/aitask_create_manual_verification.sh`, which creates the task and seeds its checklist in one call, then prints `MANUAL_VERIFICATION_CREATED:<new_id>:<path>`. The task it creates has `issue_type: manual_verification`, `followup_kind: manual_verification`, priority and effort `medium`, the labels `verification` and `manual`, and a `verifies` list. It commits the task and then the seeded checklist; when the second commit fails, it warns that the checklist is seeded but not committed.

### When a task is split into children

After the child plans of a split are committed, `/aitask-pick` offers a manual-verification sibling, unless the split created exactly one child. The choices are **No, not needed**, **Yes, add aggregate sibling covering all children (Recommended for TUI/UX-heavy work)**, and **Yes, but let me choose which children it verifies**, which then lists the children to select. After any answer, including **No, not needed**, planning continues to the child-task checkpoint.

For each selected child, the bullets under the `## Verification` heading of its plan become items, each prefixed with `[t<parent>_<child>] ` so a failure shows which child it came from. A child whose plan has no such heading contributes the stub item `TODO: define verification for t<parent>_<child>`. The sibling becomes the parent's last child, with `verifies` set to the selected children. It is named `manual_verification_<parent name>`, where `<parent name>` is the parent's file name without its `t<parent>_` prefix, so its file is `aitasks/t<parent>/t<parent>_<n>_manual_verification_<parent name>.md`.

### After a task is committed

After you approve **Commit changes** and the upstream-defect offer has run, `/aitask-pick` offers a manual-verification follow-up. It does not make the offer when:

- the profile sets `manual_verification_followup_mode: never` (the shipped `fast` and `remote` profiles do);
- the task is a child task, which the offer at the parent's split covers;
- the task is itself a manual-verification task;
- an aggregate manual-verification sibling was created for the work in the same session.

The candidate items come from four sources, in this order, with duplicates removed:

1. the bullets under the task's `## Verification Steps` heading;
2. the bullets under the plan's `## Verification` heading;
3. the plan's Final Implementation Notes, from the **Deviations from plan** and **Issues encountered** entries;
4. the files touched by the task's last 20 commits whose message contains `(t<id>)`. Each file that looks interactive yields a `TODO: verify <file> end-to-end in tmux` item: a file under the framework's `board/` directory, a file whose name contains `tui`, `brainstorm`, `codebrowser`, `monitor`, `stats`, `walker` or `switcher`, a Python file that imports Textual, or a shell script that calls `fzf` or `gum`.

When all four are empty, the single stub `TODO: define verification for t<id>` is used. Nothing fills a stub in later: when the follow-up is picked, the stub is an ordinary pending item. Replace it with real checks through **Yes, let me edit the list first**, or by editing the task's checklist before you pick it. The candidates are shown as a numbered list, and the question offers **No, skip**, **Yes, use candidates as-is**, and **Yes, let me edit the list first**, which names a temporary file to edit before the task is created.

The follow-up is a standalone task named `manual_verification_<name>_followup`. It depends on the committed task, so it becomes pickable once that task is archived. Its `verifies` list holds the committed task, its body carries a `**Related to:** t<id>` line, and it is anchored to the committed task's topic when that task resolves.

### When a picked task has no items

When a picked manual-verification task has no items, the workflow asks before the loop starts:

- **Seed from plan** runs `seed` with the bullets under the `## Verification` heading of the task's plan, preferring the active plan and falling back to the archived one.
- **Convert existing bullets** runs `convert`.
- **Abort** releases the task as any aborted pick does.

## The verification loop

A picked manual-verification task takes the task lock as any task does, then runs the checklist instead of planning, implementing and reviewing. It always runs on the current branch, even under a profile with `create_worktree: true`: the branch and worktree of a task are created at the start of implementation, which this path skips. The [premise staleness check]({{< relref "/docs/development/premise-staleness" >}}) skips manual-verification tasks.

Before each question the agent shows the whole numbered checklist with each item's state, then a one-line tip about batch input:

```
Verification checklist (4 items):
  1. ✓ pass    The settings dialog opens from the toolbar
  2. ✗ fail    Saving a profile with an empty name shows the validation message
  3. ⏳ pending The backend log shows one request per save
  4. ⏸ defer   The dialog keeps its size after a restart

Tip: in the Other field you can batch-resolve multiple items in one go,
e.g. "3 pass, 4 fail, 5 skip not applicable, 6 auto"
(verbs: pass / fail / skip / defer / auto).
```

A skipped item shows `⊘ skip`, and a terminal that cannot show these marks gets plain ASCII ones. The question is about the current item, the lowest-numbered pending item (item 3 above); deferred items wait for the end of the loop. It offers **Pass**, **Fail**, **Skip (with reason)** and **Defer**; Skip asks for the reason. After every change the checklist is shown again and the current item is chosen again. The loop ends when no item is pending.

Text typed in the free-text field is read by its intent, in this order:

1. **Pause.** Wording such as "stop", "pause" or "quit for today" ends the run. The current item keeps its state, the task stays `Implementing` with its lock held, and re-picking it continues the checklist. A re-pick by the same user asks to reclaim the lock first. A pick by another user, or by another session of the same user on the same host while the pausing session still runs, asks whether to force the lock over.
2. **Batch.** One or more `<n> <verb> [text]` entries, separated by commas, semicolons or new lines, where the verb is `pass`, `fail`, `skip`, `defer` or `auto`, in any letter case. A single entry with no number, such as `pass` or `skip not applicable`, applies to the current item. The text after `skip` is its reason; a `skip` with no text asks for one. Entries run in order, each exactly as its single-item counterpart. An entry naming an item that does not exist or is already terminal, or an unknown verb, stops the batch, and the problem entries are listed. Entries applied before it stay applied. The checklist is then shown again and you are asked again.
3. **Anything else** is a message to the agent: a question about the item, an investigation, a correction. The agent handles it, then asks about the same item again.

Item states are written to the task file as they change. The file is committed once the loop is done, before archival. Pausing, or stopping with deferred items, commits nothing: the states marked so far stay in the task file uncommitted until a later run commits it.

## Autonomous verification

Before the loop, the agent offers to work the checklist itself: **Yes, autonomous (Recommended)**, **Yes, design plan first and approve**, or **No, go straight to interactive**. The `manual_verification_mode` profile key pre-answers the offer:

| Value | The offer | What runs |
|---|---|---|
| `ask`, or the key absent | Shown | Your choice |
| `manual` | Skipped | The interactive loop |
| `autonomous` | Skipped | An autonomous run, then the loop |
| `autonomous_with_plan` | Skipped | A designed plan, approved by you, then the loop |

Any other value shows the offer. The key controls only this offer; the `auto` verb in the loop works under every value. No shipped profile sets the key.

- **An autonomous run** takes each pending or deferred item in order, picks how to check it (reading a file, running a command and checking its exit status and output, or driving a TUI in a detached tmux session and reading the pane), runs the check and marks the item. A check that needs test data creates it in a temporary directory that is removed afterwards, never in the task or plan files. An item it cannot automate, such as visual rendering, a judgement about the interface or a multi-screen flow, and an item it cannot decide, are marked `defer` with the reason.
- **A designed plan** lists, per item, the expected outcome, the approach, the command, the pass criterion and what makes it fail or defer, and the cleanup. The agent shows the plan for approval in plan mode before running anything. If you reject it, the plan file is deleted and no item changes.
- **The `auto` verb** runs one item autonomously, with no plan and no approval.
- **A failed check** creates the same follow-up as a **Fail** you choose by hand. Items left pending or deferred go on to the interactive loop.

Each run is recorded in `aiplans/p<id>_manual_verification_auto.md` (`aiplans/p<parent>/p<id>_manual_verification_auto.md` for a child task), which is committed. Its `## Execution Log` holds, per item, the item's text, the approach, the command run, the trimmed output and the verdict, and a `## Cleanup` section lists the scratch files and tmux sessions removed. An autonomous run writes the record when it ends. A run of the `auto` verb also writes this file, with an entry for its item, and commits it; the file is not guaranteed to keep the entries of an earlier run. A designed plan writes a `## Pre-built Auto-Execution Plan` section first and adds each item's log entry as it runs.

## Failed items

A **Fail** runs `./.aitask-scripts/aitask_verification_followup.sh --from <id> --item <n> [--origin <task>]`, which creates a bug task and marks the item `fail`. The origin, the task the failure is attributed to, is resolved in this order:

1. the task named by `--origin`;
2. the single task in the manual-verification task's `verifies` list;
3. the manual-verification task itself, when `verifies` is empty.

When `verifies` names two or more tasks and no `--origin` is given, the helper prints `ORIGIN_AMBIGUOUS:<ids>`, exits 2 and changes nothing. The agent then asks which task the failure belongs to and runs it again with `--origin`.

The bug task is named `fix_failed_verification_t<id>_item<n>`, with priority and effort `medium`, the labels `verification` and `bug`, a dependency on the origin, `followup_kind: verification_failure`, and an anchor to the origin's topic when the origin resolves. Its body quotes the item's text and lists:

- the manual-verification task's file and the item number, the origin, and the origin's archived plan when there is one;
- every commit, on any branch, whose message contains `(t<origin>)`;
- the files those commits touched.

The item is then marked `fail` with the note `follow-up t<new_id>`. When the origin has an archived plan, the line `- **Manual-verification failure:** item "<text>" failed; follow-up task t<new_id>.` is appended to the end of that plan, under a new `## Final Implementation Notes` heading when the plan has none, and committed; when that commit fails, a warning says so. On success the helper prints `FOLLOWUP_CREATED:<new_id>:<path>`, and the agent announces the new task's id. Every other failure exits 1: a missing item or a failed task creation prints `ERROR:<message>` on stdout, a usage error prints `Error: <message>` on stderr. The agent then shows the error and asks about the same item again.

## The verifies field

`verifies` lists the tasks a manual-verification task checks. The workflow fills it: the children a split's sibling covers, the committed task for a post-commit follow-up, and the original list for a carry-over task. It decides how a failed item finds its origin. Any task type may carry the field. Change it with `ait update --verifies`, `--add-verifies` or `--remove-verifies` ([`ait update`]({{< relref "/docs/commands/task-management" >}}#ait-update)).

## Gates

A manual-verification task skips the steps that record the planning and review gates, so it can carry only the gates recorded after its checklist runs: `build_verified`, `tests_pass` and `lint`. Every other gate, including any gate added to the registry later, is dropped from the task's `gates:` when the task is created, and from the enforced set computed when the task is claimed, whether the gate came from the task or from the profile's `default_gates` ([declared gates and the enforced set]({{< relref "/docs/development/gates" >}}#declared-gates-and-the-enforced-set)). Its archival is then gated by its checklist and those gates.

## Archival and carry-over

`./.aitask-scripts/aitask_archive.sh <id>` refuses a manual-verification task whose checklist is not all terminal. It prints the parser's `PENDING:<n>` / `DEFERRED:<n>` lines, then `VERIFICATION_PENDING: …` when any item is pending, or `VERIFICATION_DEFERRED: …` when only deferred items remain and `--with-deferred-carryover` was not given, and exits 2.

When the loop ends with deferred items, the workflow asks:

- **Archive with carry-over** archives with `--with-deferred-carryover`. The archive script first creates a carry-over task and prints `CARRYOVER_CREATED:<new_id>:<path>`, then archives the original as `Done`. The flag never covers pending items.
- **Stop without archiving** ends the run. The task stays `Implementing` with its lock held; re-pick it to continue the remaining items.

The carry-over task is a `manual_verification` task named `<original name>_carryover`, with priority `medium`, effort `low`, `followup_kind: carry_over` and an anchor to the original's topic. Its checklist holds only the deferred items, as pending items. It copies the original's `verifies` list, so a failure in it is attributed to the same tasks; when the original's list is empty, a failure is attributed to the carry-over task itself. It inherits its `verification_baseline` and `premise_baseline` unchanged.
