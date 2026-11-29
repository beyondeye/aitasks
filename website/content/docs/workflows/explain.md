---
title: "Understanding Code with Explain"
linkTitle: "Explain"
weight: 85
description: "Use code evolution history to rebuild understanding of why code exists"
depth: [intermediate]
---

Use [`/aitask-explain`]({{< relref "/docs/skills/aitask-explain" >}}) when you need to know why a piece of code exists: it traces each part of a file back to the tasks that changed it and the plan notes that record their reasoning. Typical moments are taking over code an agent wrote over several tasks, coming back to a module after months, looking for the change behind a bug, preparing to review code you did not write, and picking up a feature when the person who built it is not available.

Technical debt is a problem in the code itself, such as missing error handling, duplicated logic or a security gap, and it builds up when implementation takes shortcuts. [`/aitask-review`]({{< relref "/docs/skills/aitask-review" >}}) finds it and turns its findings into tasks. When agents ship code faster than a team understands it, the team also builds up what Margaret Storey calls [cognitive debt](https://margaretstorey.com/blog/2026/02/09/cognitive-debt/): gaps in the team's understanding of why the code exists. Every task picked with [`/aitask-pick`]({{< relref "/docs/skills/aitask-pick" >}}) leaves a task file, and one that goes through planning also leaves a plan file (a manual-verification task skips planning, so it has none). Both stay in the repository after the task is archived, and `/aitask-explain` reads them to close those gaps.

## Explain a file and its history

In this example you want to understand `src/billing/invoice.py`, which several tasks have changed.

1. Run the skill with the file:

   ```
   /aitask-explain src/billing/invoice.py
   ```

   A directory such as `src/billing/` explains its git-tracked text files at once (binary files in it are skipped; a binary file you name directly is included), and `src/billing/invoice.py:40-90` focuses the explanation on those lines. Without an argument, the skill asks you to **Search for files** by keyword, name or what the code does, to **Enter paths directly**, or, when earlier runs exist, to **Use existing analysis**. [File Selection]({{< relref "/docs/skills/aitask-explain" >}}#file-selection) describes the search.
2. Choose one or more modes. **Functionality** explains what the code does, **Usage examples** finds where the project uses it, and **Code evolution** tells how it changed over time and why. If you pick only one, pick Code evolution: it is the only mode that reads the tasks and plans behind the code.
3. Wait while the skill collects the file's history: its recent commits, the commit that last touched each line, and the task and plan files behind those commits.
4. Read the explanation. Code evolution tells the story newest first. For this file it might say that the lines of the `apply_discount` function last changed in the task that added coupon stacking, and quote that task's plan on why rounding moved after tax.
5. Ask about one part of the code with **Ask about specific code section**, by line range, function name or description, such as `lines 40-72` or `apply_discount`. The answer draws on the commits and tasks behind those lines. You can also **Switch analysis mode** or **Analyze different files**.
6. Choose **Done**, then decide what to do with the collected data. **No, keep** saves it, so the next `/aitask-explain` run can offer **Use existing analysis** and skip collecting it again; you can still choose to refresh it there when the file has changed. **Yes, delete** removes it.

## Browse the history in the code browser

The [code browser]({{< relref "/docs/tuis/codebrowser" >}}) (`ait codebrowser`) shows the same history as a colour-coded gutter beside the source, with the tasks behind each section. Scan a file there, select the lines you want to understand better, and press **e** to start an `/aitask-explain` session on them. The detail pane (**d**) shows the task or plan for the current line without leaving the browser.

## Tips

- Explain a whole directory to understand a module: the commits and tasks its files share often show design decisions that no single file reveals.
- Use `/aitask-explain` to learn why code exists, then [`/aitask-review`]({{< relref "/docs/skills/aitask-review" >}}) to judge whether it should change.
- Kept data builds up over time, although each new run removes older runs for the same directory. `ait explain-runs --list` shows the runs, and `ait explain-runs` lets you delete them one by one; the flags are on [Explain Utilities]({{< relref "/docs/commands/explain" >}}).
