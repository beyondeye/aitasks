---
name: aitask-pickweb
description: Pick and implement a task on Claude Code Web. Zero interactive prompts. No cross-branch operations — stores task data locally in .aitask-data-updated/.
---

This is a profile-aware skill stub. Pre-rendered variants for headless
profiles (currently `remote`) are committed to the repo so the skill works in
environments where the rendering toolchain (minijinja) is unavailable —
e.g., Claude Code Web. Other profiles render on demand. Execute these steps
in order, then stop:

1. **Initialize task data.** Run:
   `./.aitask-scripts/aitask_init_data.sh`
   On a fresh Claude Code Web clone of a project that keeps its task data on a
   separate branch, `aitasks/metadata/` (where `default_profiles.pickweb`
   lives) exists only after this. It is a no-op when the data is already set
   up. Read its last stdout line: `INITIALIZED`, `ALREADY_INIT` or
   `LEGACY_MODE` → continue. Anything else — `NO_DATA_BRANCH` (no task-data
   branch, or fetching it failed; it exits 0 either way), any other line, or a
   non-zero exit — means the task data is not available: display the output
   and stop, before choosing a profile.

2. **Resolve active profile.** Parse ARGUMENTS for `--profile <name>`. If
   found, use that as `<profile>` and remove the `--profile <name>` pair
   from ARGUMENTS. Otherwise run:
   `./.aitask-scripts/aitask_skill_resolve_profile.sh pickweb`
   and use the single-line stdout as `<profile>`.

3. **Render only if needed.** If the committed pre-rendered file at
   `.claude/skills/aitask-pickweb-<profile>-/SKILL.md` already exists, skip
   this step. Otherwise run:
   `./.aitask-scripts/aitask_skill_render.sh aitask-pickweb --profile <profile> --agent claude`
   (requires `ait setup` to have installed minijinja).

4. **Dispatch via Read-and-follow.** Read the file at
   `.claude/skills/aitask-pickweb-<profile>-/SKILL.md` and execute its
   instructions as if they were this skill, forwarding the (possibly
   stripped) ARGUMENTS unchanged.
