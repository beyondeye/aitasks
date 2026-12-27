---
name: aitask-priority
description: Assess how much tasks matter to the user right now. Explains each task in simple words, looks at the project around it, recommends a priority with reasons, asks the user and saves the confirmed answer. Use after a workflow created follow-up tasks, or for any tasks whose priority nobody has confirmed yet.
---

## Source of Truth

This is a Codex CLI skill wrapper. The authoritative skill definition is:

**`.claude/skills/aitask-priority/SKILL.md`**

Read that file and follow its complete workflow.

**If you are Codex CLI:** For tool mapping and adaptations, read **`.agents/skills/codex_tool_mapping.md`**.

## Arguments

Optional. Task ids in any form (`123`, `t123`, `123_4`), separated by spaces. Without
ids the skill takes the follow-ups that the workflow in this conversation created, and
otherwise asks which tasks to look at.
