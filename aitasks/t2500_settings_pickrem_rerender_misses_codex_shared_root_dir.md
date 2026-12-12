---
priority: low
effort: low
depends: []
issue_type: bug
status: Ready
labels: [ait_settings, codex]
created_at: 2026-12-12 18:37
updated_at: 2026-12-12 18:37
---

settings_app.py `_pickrem_rendered_paths(agent)` builds `<root>/aitask-pickrem-remote-` from a hardcoded root_map. For codex the root is the shared `.agents/skills` (AGENT_SHARED_SKILLS_ROOT in lib/skill_template.py), whose rendered dirs carry an agent segment: the real dir is `.agents/skills/aitask-pickrem-remote-codex-/`, and `.agents/skills/aitask-pickrem-remote-/` does not exist. So the function returns [] for codex: after a remote.yaml profile save, the codex re-render is never staged, while the notify still says "remote × 3 agents". Fix: derive the dir from the renderer's own naming (`skill_template._render_dir_name` / `AGENT_ROOTS`, not a duplicated root_map), so shared-root agents (codex now, agy later) get the `-<agent>-` segment. Add a test that fails pre-fix for codex. Found by the t2499 audit of aidocs/framework/adding_a_new_codeagent.md (§8b).
