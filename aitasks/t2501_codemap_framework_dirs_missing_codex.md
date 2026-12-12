---
priority: low
effort: low
depends: []
issue_type: bug
status: Ready
labels: [aitask_codemap, codex]
created_at: 2026-12-12 18:37
updated_at: 2026-12-12 18:37
---

aitask_codemap.py FRAMEWORK_DIRS excludes the per-agent roots .claude, .agents and .opencode from `ait codemap` (unless --include-framework-dirs), but not .codex, which is also framework-installed (config.toml, instructions.md, rules/default.rules, written by ait setup). So .codex/ shows up in a project's codemap as if it were project code. Confirm the exclusion is intended to cover every framework-installed per-agent root (aidocs/framework/adding_a_new_codeagent.md §15 says "any per-agent root that lives at the repo root must be listed here"), then add .codex and a test. Found by the t2499 doc audit.
