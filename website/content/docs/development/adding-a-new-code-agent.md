---
title: "Adding a New Code Agent"
linkTitle: "Adding a Code Agent"
weight: 69
description: "Where the checklist for wiring a new coding agent into the framework lives, when to use it, and the pages it builds on"
depth: [advanced]
---

Supporting another coding agent means changing many framework files at once: the agent and model registries, skill rendering and wrappers, permission whitelists, monitor prompt detection, setup, install and release staging, seed files, tests and docs. The checklist for that work is [`aidocs/framework/adding_a_new_codeagent.md`](https://github.com/beyondeye/aitasks/blob/main/aidocs/framework/adding_a_new_codeagent.md) in the framework repository, with one section per concern and the files each one touches.

## When to use it

The checklist is for people changing the framework in its own repository. To set up aitasks in your project and configure a supported coding agent to work with it, see [Installation]({{< relref "/docs/installation" >}}); the agent's own CLI is installed from its vendor's instructions.

- Adding a new agent: sections 1 to 23 list where the framework registers it, including its identity, its model registry and the user-facing docs.
- A supported agent's CLI changing its major version or its TUI: section 24 lists the sites that depend on how the CLI behaves, such as its launch flags, its model listing, its config and permission formats and its TUI rendering. Re-check each of them against the new CLI.

## Related pages

- [Skill Templating and Dispatch]({{< relref "/docs/development/skill-templating" >}}): how a skill renders into a per-agent variant and where each agent finds it.
- [`/aitask-audit-wrappers`]({{< relref "/docs/development/skills/aitask-audit-wrappers" >}}): finds and adds missing skill wrappers and helper-script whitelist entries across the agent trees.
- [`/aitask-add-model`]({{< relref "/docs/skills/aitask-add-model" >}}): registers a model in an agent's model list.
- [`ait codeagent`]({{< relref "/docs/commands/codeagent" >}}): the wrapper that launches each supported agent with its configured model, and its per-agent CLI mapping.
