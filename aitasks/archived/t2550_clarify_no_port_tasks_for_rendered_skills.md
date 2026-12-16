---
priority: medium
effort: low
depends: []
issue_type: documentation
status: Done
labels: [documentation, claudeskills]
implemented_with: claudecode/opus5_5
created_at: 2026-12-16 09:01
updated_at: 2026-12-16 09:01
completed_at: 2026-12-16 09:01
---

CLAUDE.md told agents to suggest separate aitasks to "port" every skill change to
Codex CLI and OpenCode. Those agents' skill files are stubs that render the
Claude source (`.claude/skills/`), so such port tasks were no-ops. Rewrite the
guidance in CLAUDE.md ("Working on Skills / Custom Commands") and the matching
passage in `aidocs/framework/skill_authoring_conventions.md`: changes reach every
agent through rendering, and per-agent work exists only for agent-specific
surfaces (new skill stubs, `{% if agent %}` blocks, helper allowlist entries,
`.codex/` / `.opencode/commands/` config).
