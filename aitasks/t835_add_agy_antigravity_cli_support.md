---
priority: medium
effort: high
depends: [834]
issue_type: feature
status: Ready
labels: [codeagent]
premise_baseline: a546474b2f14d863318d9d0ca92e6c16807bdd34 @ 2026-12-12 18:45
children_to_implement: [t835_1, t835_2, t835_3, t835_4, t835_5, t835_7, t835_8]
folded_tasks: [t835_1, t835_2]
created_at: 2026-05-26 12:13
updated_at: 2026-12-12 23:50
boardcol: backlog
boardidx: 100
artifacts:
  - handle: art:trail-agy-and-opencode2-support
    kind: implementation_trail
    name: agy (Antigravity CLI) support + OpenCode 2.x support
---

## Context

Sibling task of t812 (remove geminicli) and t834 (extend skill rendering
with agent-suffix). This task **adds Antigravity CLI (`agy`) as a
first-class supported code agent** in the aitasks framework.

`agy` is Google's replacement for `geminicli`.

## Premise refresh (2026-12-12, agy 1.5.29) — read first

**The agy facts this task tree was written against (May 2026, agy
1.0.2, via `aidocs/codeagents/geminicli_to_agy.md`) are out of date.**
The measured reference is now **`aidocs/codeagents/agy_cli.md`**:
cite it, not the old guide. What changed for this task:

- **Model and effort are command-line flags:** `--model <slug>`,
  `--effort …`; `agy models` lists `slug<TAB>label`. The "agy has no
  model flag" finding, and the `none` model-flag sentinel planned
  around it, no longer apply.
- **Security:** no `~/.gemini/policies/*.toml` (that is the gemini-cli
  format). Rules are `permissions.allow|ask|deny` entries of the form
  `action(target)`, kept in the user's
  `~/.gemini/antigravity-cli/settings.json`. **A repository cannot
  ship rules.** The default `auto` mode runs commands in a namespace
  sandbox (no network; `~/.config` and the tmux socket unreachable),
  and an AI reviewer escalates commands that need to leave it. Setup
  must decide how ait grants permissions (agy_cli.md §5).
- **Skills:** `.agents/skills/<folder>/SKILL.md` (frontmatter
  `name`/`description`), invoked as `/<name> args`, with arguments
  passed (measured). That is **the same physical root Codex reads, and
  today's shared stubs hard-code `--agent codex` and the Codex tool
  mapping**, so agy would run Codex variants. The t834 suffixes fix the
  output path collision but not this. Size limits (24 KB preload,
  46 KB / 800 lines per read) are far below the rendered
  `task-workflow` variants (133–149 KB).
- **Agent identity:** commands agy runs inherit `ANTIGRAVITY_AGENT=1`
  and `ANTIGRAVITY_CONVERSATION_ID` (the id `agy --conversation <id>`
  resumes). The model is exposed nowhere in a session.
- **Tools:** confirmed `run_command`, `read_url_content`,
  `ask_question`, `view_file`, `replace_file_content`, `write_to_file`,
  `grep_search`, `find_by_name`, `search_web` (mapping in agy_cli.md §3).
- **Runtime coupling:** since May the framework gained per-agent sites
  the children never listed: session classification, resume and freeze,
  shadow approval, monitor question and composer patterns, the review
  loop and the questions owner (the permission reader
  `lib/allowlist_effective.py` stays with the allowlist, in t835_3).
  `aidocs/framework/adding_a_new_codeagent.md` §24 (t2499) inventories
  them. They are now **t835_8**.
- **Plans:** the existing `aiplans/p835*.md` plans predate this
  refresh. p835_1 was removed (its central decisions were wrong). For
  the others, re-plan from the refreshed task text; do not run them in
  verify mode.

## Dependency

Depends on **t834** (agent-suffix skill rendering). Until t834 lands,
agy and codex would collide on the same `.agents/skills/<name>/SKILL.md`
output path.

## Primary historical context — t812 (remove geminicli)

**t812 removed every framework touchpoint that the geminicli agent
had. The agy addition reinstates the same touchpoints in inverse.**
When planning this task, **before exploring the codebase**, run:

```bash
./.aitask-scripts/aitask_explain_context.sh --max-plans 8 \
  <FILE_LIST_FROM_t812_PLANS>
```

where `<FILE_LIST_FROM_t812_PLANS>` is the union of "Key Files Modified"
across the t812 children's archived plans:

- `aiplans/archived/p812/p812_1_*.md` — agent infrastructure
- `aiplans/archived/p812/p812_2_*.md` — skill rendering
- `aiplans/archived/p812/p812_3_*.md` — setup/install/release
- `aiplans/archived/p812/p812_4_*.md` — documentation

Each of those archived plans contains a `### For t814 (add-agy):
inverse instructions` subsection in its Final Implementation Notes,
which spells out the exact inverse-direction recipe for each
removal. Read those first — they save a major exploration pass.

(Note: this task was originally referenced as "t814" in the t812
parent plan; it received its actual ID at creation time. The
inverse-instruction subsection inside each t812 child plan still
references "t814" by name — match by content, not ID.)

## Reference

- `aidocs/codeagents/agy_cli.md` — **the measured agy reference**
  (launch flags, identity env vars, tools, skills, security model,
  re-runnable probes). Update it when a fact changes.
- `aidocs/codeagents/geminicli_to_agy.md` — the old migration guide,
  marked out of date; kept only until t835_5 deletes it.
- `aidocs/framework/adding_a_new_codeagent.md` — the touchpoint map,
  refreshed for accuracy by t2499 (its §24 lists the runtime-coupling
  sites). Derive touchpoint lists and line numbers from it, not from
  the May-era lists in the children.
- **Codex CLI** is the closest live analogue (same `.agents/skills/`
  root, sandboxed execution, `-m`/model-flag launch). Most changes can
  mirror the codex pattern, then add what is specific to agy (shared
  stub dispatch, tool names, the permission model, model-slug ids).

## Scope (high level — planner refines)

1. **Code-agent identity layer** (inverse of t812_1): register `agy`
   in `agent_string.sh`, `aitask_resolve_detected_agent.sh`,
   `aitask_codeagent.sh`, `agent_model_picker.py`, `stats_data.py`,
   `monitor/prompt_patterns.py`, `settings_app.py`,
   `aitask_review_detect_env.sh`, `aitask_add_model.sh`. Create
   `aitasks/metadata/models_agy.json`. Launch with `--model <slug>`;
   model ids are agy slugs (t835_1).

1b. **Runtime coupling** (new since May; **t835_8**): session
   classification and resume, freeze, shadow approval, monitor and
   review-loop patterns, questions owner (the §24 sites).

2. **Skill rendering** (inverse of t812_2, layered on t834):
   register agy in `skill_template.py`, `agent_skills_paths.sh`,
   `aitask_skill_render.sh`, `aitask_skill_rerender.sh`,
   `aitask_skill_verify.sh`, `aitask_audit_wrappers.sh`,
   `aitask_contribute.sh`. Resolve the **shared-stub dispatch**
   problem (stubs in `.agents/skills/` hard-code codex) and the skill
   size limits; add an agy tool mapping (agy_cli.md §3) (t835_2).

3. **Setup/install/release** (inverse of t812_3): implement
   `setup_agy_cli()` modeled on `setup_codex_cli()`, plus a decision
   on how ait grants agy permissions (agy_cli.md §5; no policy files
   exist). Mirror `install_codex_*` in `install.sh`. Add agy
   packaging to `.github/workflows/release.yml`. Add
   `seed/agy_instructions.seed.md` and `seed/models_agy.json`.
   Author `tests/test_agy_setup.sh`.

4. **Documentation** (inverse of t812_4): add `Antigravity CLI (agy)`
   to agent-list prose in README, CLAUDE.md, the 14 website docs,
   and skill source `.md` / `.md.j2` files. Regenerate goldens.
   Add a new CHANGELOG entry. Optional: blog post.

5. **Refresh agy model list**: populate `models_agy.json` from
   `agy models` (a local, deterministic source, like `opencode models`).

6. **Cleanup**: delete `aidocs/codeagents/geminicli_to_agy.md`.

## Complexity assessment hint

This task is at least as large as t812 (parent of 5 children). The
planner should expect to split it into child tasks of comparable
shape, ideally **mirroring the t812 child structure** (1:1 inverse
correspondence). This makes side-by-side reading of paired archived
plans (t812 removal vs t814 addition) much easier for future
maintenance.

## Inherited concerns — agy model-id detection

Two child tasks (t835_1, t835_2) were created externally before this
parent's own planning pass; both target the model-self-detection
surface of scope item 1 ("Code-agent identity layer"). They have been
folded back into this parent so planning can decide where their
substance belongs in the final child split.

**From t835_1** *(migrated from t345 — geminicli-era)*: agy's reliable
model-id identification surface must be identified and wired into
`aitask_resolve_detected_agent.sh` and the Model Self-Detection
Sub-Procedure. *(Refreshed 2026-12-12: `agy --version` gives the CLI
version only, and the model appears in no env var or `-p` result.
Launches by ait carry `AITASK_AGENT_STRING`. For sessions the user
started, map the persisted label in `~/.gemini/antigravity-cli/settings.json`
`.model` to a slug through `agy models`; see t835_1.)* Detection must work headless (no interactive prompt). The
chosen surface must produce a valid `AGENT_STRING:agy/<name>` matching
an entry in `aitasks/metadata/models_agy.json`.

**From t835_2** *(migrated from t401_3 — geminicli-era)*: end-to-end
verification of the agy detection path: launch agy, trigger a workflow
that invokes model-self-detection (e.g. `/aitask-pick` on a test task),
confirm `./.aitask-scripts/aitask_parse_detected_agent.sh --agent agy
--cli-id <model_id>` returns the expected `AGENT_STRING:agy/<name>`,
and verify `implemented_with` is written correctly to the task
frontmatter. Presumes the t835_1 surface choice has landed first.

The planner is expected to either (a) carve a dedicated child for the
model-id detection surface plus its end-to-end verification, or
(b) absorb both concerns into the broader scope-item-1 child, depending
on the final child shape.

## Out of scope

- Anything to do with re-introducing geminicli.
- Changes to other agents (claude, codex, opencode) unless
  required for shared-path support inherited from t834.
