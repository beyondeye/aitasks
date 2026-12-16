---
Task: t2550_clarify_no_port_tasks_for_rendered_skills.md
Created by: aitask-wrap (retroactive documentation)
---

## Summary

CLAUDE.md's "Working on Skills / Custom Commands" section told agents to adapt
skills by hand "when porting" and to suggest separate aitasks to update the
corresponding skills in Codex CLI and OpenCode after every skill change. The
section now explains that those agents' skill files are stubs rendered from the
Claude source, so a skill change needs no port, and limits per-agent work to
agent-specific surfaces. The authoring-conventions doc got the matching fix.

## Files Modified

- `CLAUDE.md` — "Adapt from the Claude Code version when porting" replaced by a
  paragraph on how the stubs work: a plain skill's stub points at the Claude
  `SKILL.md`; a profile-aware skill's stub renders the Claude `.md.j2`, and the
  procedures it reads such as `task-workflow`, for that agent on demand
  (`aitask_skill_render.sh`); the tracked headless (`remote`) prerenders are
  re-rendered, never hand-edited. The IMPORTANT rule now says to make changes in
  `.claude/skills/`, not to suggest port tasks, and lists the agent-specific
  surfaces that do need per-agent work (a new skill's stubs, checked by the
  `aitask-audit-wrappers` skill; `{% if agent %}` blocks; helper allowlist
  entries in `.codex/rules/` and `seed/`; `.codex/` / `.opencode/commands/`
  config), done in the same task or as a task for exactly that surface.
- `aidocs/framework/skill_authoring_conventions.md` — "Before porting
  skill-wording fixes: check stub vs. full copy" implied that `.j2`-templated
  skills, unlike plain ones, need a port. It now says they render from the same
  Claude template and need re-rendering instead.

## Probable User Intent

At the end of t2540 the agent suggested Codex CLI / OpenCode port tasks for the
trail and workflow-end skill changes. The user pointed out that those agents use
the same task workflow; a check confirmed the rendered Codex and OpenCode
variants already contained the new sections. The user judged CLAUDE.md
misleading and asked for it to be fixed, so the guidance stops producing no-op
port suggestions.

## Final Implementation Notes

- **Actual work done:** two documentation edits, CLAUDE.md and
  `aidocs/framework/skill_authoring_conventions.md`, as listed above.
- **Deviations from plan:** N/A (retroactive wrap — no prior plan existed)
- **Issues encountered:** N/A (changes were already made before wrapping)
- **Key decisions:** the rule names the agent-specific surfaces explicitly
  rather than saying "never port", because new skills, `{% if agent %}` gates
  and allowlists are real per-agent work. Verified before writing: the rendered
  Codex and OpenCode `task-workflow` (default and fast) contain t2540's
  "Next in trail" section, the rendered Codex `aitask-trail` has its
  `member-of` check, and no test pins the old CLAUDE.md wording.
- **Upstream defects identified:** None
