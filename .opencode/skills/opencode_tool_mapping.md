# Tool Mapping (Claude Code → OpenCode)

When the source skill references Claude Code tools, use these OpenCode equivalents.
Most tools have direct equivalents (same name, lowercase) and are not listed.
Only non-trivial differences are shown:

| Claude Code Tool | OpenCode Equivalent | Notes |
|---|---|---|
| `AskUserQuestion` | `ask` | Uses `follow_up` array with `options`, `header`, `multiple`. No option limit. |
| `Agent(...)` | `task` | Uses `subagent_type` ("general" or "explore"), `prompt`, `description` |
| `Skill(name)` | `skill` | Uses `name` parameter — invokes `.opencode/skills/<name>/SKILL.md` |
| `/aitask-<name> <args>` run inside a skill | Read `.opencode/skills/aitask-<name>/SKILL.md`, follow it with `<args>` | Only for a nested call whose caller continues — see "Skill commands inside a skill" |
| `EnterPlanMode` | _(not available)_ | Plan inline within the conversation |
| `ExitPlanMode` | _(not available)_ | Plan inline within the conversation |

## OpenCode Adaptations

### AskUserQuestion → ask

OpenCode's `ask` tool works in all modes (no plan mode restriction like Codex).
Use the `follow_up` array for structured questions:

```json
{
  "question": "Main question text",
  "follow_up": [{
    "question": "Select an option:",
    "header": "Choice",
    "multiple": false,
    "options": [
      {"label": "Option A", "description": "Description of A"},
      {"label": "Option B", "description": "Description of B"}
    ]
  }]
}
```

The `multiple` field corresponds to Claude Code's `multiSelect`.

### Plan Mode

OpenCode has no separate `EnterPlanMode`/`ExitPlanMode`. When the source
skill references plan mode, plan inline: describe your approach as part of
the conversation output before executing.

### Sub-Skill References

When the source skill says "read and follow `.claude/skills/<name>/SKILL.md`",
read that file directly and follow its instructions. You can also use the
`skill` tool to load `.opencode/skills/<name>/SKILL.md`.

**Skill commands inside a skill.** A skill line that names an
`/aitask-<name>` command is one of three cases: a nested call runs the
named skill and returns to the caller; a handoff runs it and ends the
caller; a command named for the user stays a suggestion and is not run.

1. **A nested call whose caller continues afterwards** — the step tells you
   to run `/aitask-<name> [<args>]` and then goes on (e.g. "run
   `/aitask-trail --refresh <handle>` … that skill asks again before it
   writes"). Read `.opencode/skills/aitask-<name>/SKILL.md` (and the files it
   `@`-references) and follow it with `<args>` as its `$ARGUMENTS` (the stub
   resolves the profile and renders the variant). The `skill` tool takes no
   arguments, so it is not the route for an argument-bearing call. Its
   questions go through `ask` like any other. When it ends, return to the
   calling step and carry on from there.
2. **A handoff or restart** — the skill says to *restart with*, *hand off
   to* or *start* another skill invocation, or says the workflow ends there
   (e.g. "restart with `/aitask-pick <parent>_1` (do NOT proceed to
   Step 7)"). The handoff and restart keep the calling skill's own control
   flow: run the named skill exactly as in case 1, and the calling skill
   does **not** resume afterwards.
3. **A command only named for the user** to run elsewhere (e.g. "name
   `/aitask-pick <id>` for the user") — it stays a suggestion: do not run it
   at all.

Never type a skill command into the composer or start a new session for it.

### Agent String

When recording `implemented_with` in task metadata, construct `opencode/<name>`.

1. Check `AITASK_AGENT_STRING` env var — if set, use it directly.
2. Otherwise, identify your model ID from system context.
3. Run: `./.aitask-scripts/aitask_resolve_detected_agent.sh --agent opencode --cli-id <model_id>`
4. Parse the output — the value after the colon is your agent string.

### Task-Workflow Adaptations

These adaptations apply to skills that hand off to the shared task-workflow
(`aitask-pick`, `aitask-create`, `aitask-explore`, `aitask-fold`,
`aitask-review`, `aitask-pr-import`).

**Plan file creation:** When `aitask_query_files.sh plan-file <taskid>`
returns `NOT_FOUND`, this means **no plan file exists yet** — it does NOT
mean "no plan needed" or "skip plan creation." Always create the plan file
in `aiplans/` before beginning implementation. Follow the planning workflow
in the source skill for the correct format and content.

**Post-implementation finalization:** After implementation is complete, you
MUST explicitly run all finalization steps from the task-workflow (Steps 8
and 9). Specifically:

1. **Consolidate the plan file** — update `aiplans/` with final
   implementation notes, deviations, and outcomes
2. **Commit changes** — follow the commit message format:
   `<issue_type>: <description> (t<task_id>)`
3. **Archive the task** — run the archival workflow from the source skill
