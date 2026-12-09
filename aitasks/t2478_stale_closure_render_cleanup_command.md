---
priority: medium
effort: medium
depends: []
issue_type: bug
status: Ready
labels: [skills, task_workflow]
gates: [risk_evaluated]
anchor: 2452
followup_kind: upstream_defect
created_at: 2026-12-09 10:43
updated_at: 2026-12-09 10:43
---

## Origin

Split out of t2453 at its plan review (2026-12-08). t2453 named two upstream
defects found during t2452. The user narrowed t2453 to the `digest` path-check
bug and moved this one into its own medium-effort task, with the shape below.

## Problem

The skill renderer (`aitask_skill_render.sh` → `skill_template.py walk-write`,
and `aitask_skill_rerender.sh`) only writes. A file that drops out of a
profile's closure stays on disk forever. Known case: `doc-review.md` in

- `.claude/skills/task-workflow-default-/`
- `.agents/skills/task-workflow-default-codex-/`
- `.opencode/skills/task-workflow-default-/`

has been stale since t2388 made `doc_review` opt-in (it is absent in
`default`). These copies still carry the pre-t2452 `--basis <sha>:<file>...`
wording, and re-rendering does not touch them. Nothing in the `default` variant
trees references them, but an agent grepping the tree still finds the stale
instructions.

## Design constraint (found while planning t2453)

A variant dir such as `task-workflow-default-` is shared by every entry
skill's closure (aitask-pick, aitask-explore, aitask-review, …), and those
closures differ. A file is orphaned only when **no** entry template's closure
for that profile and agent renders it. Pruning by a single entry's closure
would delete files another workflow needs, and could make a concurrent session
hit ENOENT.

## Required shape (user decision)

- **An explicit command** that previews the removals. Preview (dry-run) is the
  default; files are deleted only when the caller asks to apply.
- **Check every workflow** for the selected profile and agent: the closure of
  every `.claude/skills/*/SKILL.md.j2`. If any part of that check fails (a
  template that does not render, a discovery error, an unreadable dir), delete
  nothing.
- **Delete only files established to be renderer-owned.**
- **Out of scope:** committed headless prerenders (`lib/headless_prerenders.sh`
  dirs, whose orphans are already caught by `aitask_skill_verify.sh`'s
  `PRERENDER_ORPHAN` check) and symlinked directories.
- **Account for concurrent refreshes**: a render or rerender running while the
  command computes or applies its list.
- **First acceptance case**: the preview lists the three stale `doc-review.md`
  default copies above, apply removes them, and nothing else is touched.
- **Separate decision, not part of this task:** automatic pruning during
  normal renders.

## Pointers

- `skill_template.py walk-targets` (t2430) prints one closure's targets without
  writing anything. `_readonly_walk_plan` holds the shared profile and walk
  setup.
- `aitask_skill_verify.sh` `_headless_dirs_guard` already builds a union of
  closure targets and fails closed on an incomplete set. It is the closest
  existing pattern.
- `_render_dir_name()` / `AGENT_ROOTS` / `AGENT_SHARED_SKILLS_ROOT` in
  `skill_template.py` (mirrored in `lib/agent_skills_paths.sh`) define the
  variant dir names (`<skill>-<profile>-`, or `<skill>-<profile>-<agent>-` for
  the shared `.agents/skills` root).
- Measured during t2453 planning: an in-process union walk of all 15 entry
  templates takes about 0.6 s for one profile and agent.
- When the command lands, update the sentence "`aitask_skill_rerender.sh`
  overwrites without deleting" in
  `aidocs/framework/skill_authoring_conventions.md` (~line 40), and the
  `PRERENDER_ORPHAN` hint in `aitask_skill_verify.sh`, if they no longer hold.
