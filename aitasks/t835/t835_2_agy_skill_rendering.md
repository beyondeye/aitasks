---
priority: medium
effort: high
depends: [t835_1]
issue_type: feature
status: Ready
labels: [codeagent]
premise_baseline: a546474b2f14d863318d9d0ca92e6c16807bdd34 @ 2026-12-12 18:45
created_at: 2026-05-28 12:18
updated_at: 2026-12-12 18:45
---

## Context

Inverse counterpart of t812_2. Wires `agy` into the skill rendering
pipeline, layered on **t834** (agent-suffix rendering, archived): agy
maps to `.agents/skills`, the same root as codex, and rendered variants
are disambiguated as `<skill>-<profile>-agy-/SKILL.md`.

**Premise refreshed 2026-12-12 against agy 1.5.29. Read
`aidocs/codeagents/agy_cli.md` §3 (tools) and §4 (skills) first.**
The May text assumed the t834 suffixes were all agy needed, and took
tool names from the gemini-era guide. Both premises are now replaced by
the decisions below. The existing plan `p835_2` predates this: re-plan,
do not verify it.

## Decisions to make (with measured inputs)

1. **Shared-stub dispatch — the central one.** The stubs in
   `.agents/skills/<skill>/SKILL.md` are codex's. Today
   `.agents/skills/aitask-pick/SKILL.md` says "Read
   `.agents/skills/codex_tool_mapping.md`" and renders and dispatches
   with `--agent codex`. agy reads the same file, so as things stand
   **agy would run the codex variant of every skill.** Options:
   a. **Agent-neutral stub**: the stub's first step runs a helper that
      picks the agent (`ANTIGRAVITY_AGENT=1` is set in every agy shell;
      find codex's equivalent marker, or default to codex), then renders
      and dispatches for that agent and reads that agent's tool mapping.
      One stub, two agents; changes the codex stubs too (goldens,
      `aitask_skill_verify.sh`, `stub-skill-pattern.md`).
   b. **A location only agy reads**: agy-only stubs in
      `.agents/plugins/aitasks/skills/` (a workspace plugin) or the legacy
      `.agent/skills/`. First measure what agy does when the same skill
      name exists both there and in `.agents/skills/` (which one wins,
      is one dropped, is there a warning), and confirm codex ignores the
      location.
   Measure before choosing. Record the decision in
   `aidocs/framework/stub-skill-pattern.md`.
   **Measured 2026-12-12 (agy_cli.md §4):** a workspace plugin skill
   *loses* to the same name in `.agents/skills/`, so the plugin route
   cannot override the codex stubs. Legacy `.agent/skills/` *wins*, so
   1b is possible only there, on an undocumented precedence over a path
   agy calls legacy. Option a has no such dependency.
2. **Duplicate names and clutter.** The rendered codex variants keep
   `name: aitask-pick-fast` (and similar) in folders named
   `aitask-pick-fast-codex-`. agy lists every folder under
   `.agents/skills/` as `/<name>`, so it would offer the 50 codex
   variants, and the agy variants would add same-named entries. Measure
   how agy handles two same-named skills in one scope, and whether
   `name` ≠ folder causes problems beyond the `plugin validate` warning.
   Decide whether rendered variants need agent-unique names or should be
   hidden from agy (see 1b). **Measured:** a duplicate name in one scope
   resolves silently to the alphabetically first folder, so
   `aitask-pick-fast-agy-` would shadow `aitask-pick-fast-codex-` for the
   name `aitask-pick-fast`. Check that codex's own resolution of variant
   names does not change once agy variants exist (a regression risk for
   codex).
3. **Skill size limits.** agy preloads at most 24 KB of a skill body,
   and one read returns at most 800 lines / 46 KB. The rendered
   `task-workflow-*-codex-` variants are 133–149 KB (agy's will be
   similar). **Measured 2026-12-12: no split needed.** A 205 KB
   dispatched variant was followed to its last line in one turn. Repeat
   the check once on a real rendered agy variant.
4. **Tool mapping.** Add `.agents/skills/agy_tool_mapping.md`, the
   counterpart of `codex_tool_mapping.md`, using agy_cli.md §3
   (AskUserQuestion→`ask_question`, Bash→`run_command`,
   Read→`view_file`, Edit→`replace_file_content`/`multi_replace_file_content`,
   Write→`write_to_file`, Grep→`grep_search`, Glob→`find_by_name`,
   WebFetch→`read_url_content`, WebSearch→`search_web`). Measure
   `ask_question`'s option shape (multi-select, option count, free-text
   answers) against how the skills use AskUserQuestion. Add
   `{% if agent == "agy" %}` Jinja gates only where a mapping file
   cannot express the difference, and record each one in
   `aidocs/framework/agent_runtime_guards_audit.md`.

## Touchpoints (May-era list — re-derive from the t2499 doc)

- `.aitask-scripts/lib/skill_template.py` — `AGENT_ROOTS`
  (`"agy": ".agents/skills"`), `AGENT_SHARED_SKILLS_ROOT` (`"agy": True`).
- `.aitask-scripts/lib/agent_skills_paths.sh` — `agent_skill_root()`,
  `agent_shared_skills_root()`, doc comment.
- `.aitask-scripts/aitask_skill_render.sh`, `aitask_skillrun.sh`
  (per-agent command; agy's headless form is `agy -p`),
  `aitask_skill_rerender.sh`, `aitask_skill_verify.sh`.
- `.aitask-scripts/aitask_audit_wrappers.sh` — claim new touchpoint IDs
  (do NOT reuse the vacant gemini IDs 2/5).
- `.aitask-scripts/aitask_contribute.sh` — `AREAS`, `--area` help.
- `aitask_codemap.{py,sh}` `FRAMEWORK_DIRS` — no change if agy
  adds no directory of its own (option 1b would add one).
- Goldens for every touched `.md.j2` and stub, in the same commit.

## Verification Steps

- `./.aitask-scripts/aitask_skill_verify.sh` passes.
- `aitask_skill_render.sh aitask-pick --profile fast --agent agy` →
  `.agents/skills/aitask-pick-fast-agy-/SKILL.md`. The codex render of
  the same skill coexists and is not modified.
- **Live:** in an agy session, `/aitask-pick --profile fast` dispatches
  to the **agy** variant (not the codex one) and reads
  `agy_tool_mapping.md`. In a codex session the same stub still
  dispatches to codex.
- **Live:** the size test from decision 3 passes.
- `/skills` in agy does not list codex variants as runnable entries
  (or the decision records why that is acceptable).
- `bash tests/test_skill_template.sh` and the render suites pass.
