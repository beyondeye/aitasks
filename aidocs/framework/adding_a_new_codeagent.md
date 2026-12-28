# Adding a New Code Agent to the aitasks Framework

End-to-end checklist for wiring a new code agent (Claude Code, Codex CLI,
OpenCode, agy, …) into the aitasks framework. Each section covers one
architectural concern. Sections are independent and can be addressed in any
order, but the order presented here is the path of least friction (no
rework, no temporary inconsistency).

> **Scope.** This doc covers what is needed *inside the aitasks framework*
> to make a new agent first-class: skill discovery, rendering, command
> wrappers, prompt-pattern detection, model-stats config, etc. Sections
> 1–23 cover registering a new agent; §24 lists the sites that depend on
> an agent CLI's runtime behaviour, to re-audit when an existing agent's
> CLI changes. It does
> not cover installing the agent's CLI itself (that lives in the
> agent vendor's docs).

## Index

- [1. Writing skills for agents that share `.agents/skills/`](#1-writing-skills-for-agents-that-share-agentsskills)
- [2. Agent identity layer (registries, CLI binary, model flag)](#2-agent-identity-layer-registries-cli-binary-model-flag)
- [3. Model registry file (`models_<agent>.json`)](#3-model-registry-file-models_agentjson)
- [4. Model picker UI (settings TUI + launch dialog)](#4-model-picker-ui-settings-tui--launch-dialog)
- [5. Stats: display name, registry scan, canonical id, display label](#5-stats-display-name-registry-scan-canonical-id-display-label)
- [6. `ait codeagent` invocation block + coauthor metadata](#6-ait-codeagent-invocation-block--coauthor-metadata)
- [7. Monitor prompt-pattern detection](#7-monitor-prompt-pattern-detection)
- [8. Settings TUI: config-file description + auto-rerender loop](#8-settings-tui-config-file-description--auto-rerender-loop)
- [9. Review-env detection (`.<agent>/skills/` path matchers)](#9-review-env-detection-agentskills-path-matchers)
- [10. `aitask add-model` whitelist + help text](#10-aitask-add-model-whitelist--help-text)
- [11. Test fixtures and assertions](#11-test-fixtures-and-assertions)
- [12. Wrapper templates (`aitask_audit_wrappers.sh`)](#12-wrapper-templates-aitask_audit_wrapperssh)
- [13. Policy / whitelist touchpoints](#13-policy--whitelist-touchpoints)
- [14. Contribution-area registry (`aitask_contribute.sh`)](#14-contribution-area-registry-aitask_contributesh)
- [15. Codemap framework-dirs set](#15-codemap-framework-dirs-set)
- [16. Shared helper docs in `.agents/skills/`](#16-shared-helper-docs-in-agentsskills)
- [17. Setup CLI orchestration (`aitask_setup.sh`)](#17-setup-cli-orchestration-aitask_setupsh)
- [18. Install staging (`install.sh`)](#18-install-staging-installsh)
- [19. Release packaging (`.github/workflows/release.yml`)](#19-release-packaging-githubworkflowsreleaseyml)
- [20. Seed assets (`seed/<agent>_*`)](#20-seed-assets-seedagent_)
- [21. Helper-doc copy-loop fan-out (3 sites in lockstep)](#21-helper-doc-copy-loop-fan-out-3-sites-in-lockstep)
- [22. Per-agent runtime dotdir (gitignore-skip / framework-paths)](#22-per-agent-runtime-dotdir-gitignore-skip--framework-paths)
- [23. User-facing documentation & skill-closure files](#23-user-facing-documentation--skill-closure-files)
- [24. Runtime coupling: re-auditing after an agent CLI upgrade](#24-runtime-coupling-re-auditing-after-an-agent-cli-upgrade)

---

## 1. Writing skills for agents that share `.agents/skills/`

Some agents target the same physical skills directory as another
existing agent. Today that is Codex CLI (`.agents/skills/`); when agy
lands (t835) it will share that root too. Without disambiguation, two
agents writing their rendered SKILL.md into the same directory would
overwrite each other.

The framework solves this by adding an **agent-id segment** to the
rendered-dir name for any agent declared as `shared_skills_root: true`.
Non-shared agents (claude, opencode) keep the simpler
`<skill>-<profile>-/` form unchanged.

### 1a. Rendered-path naming

| Agent | `agent_skill_root` | Shared? | Rendered SKILL.md path |
|-------|-------------------|---------|-----------------------|
| claude | `.claude/skills` | no | `.claude/skills/<skill>-<profile>-/SKILL.md` |
| codex | `.agents/skills` | yes | `.agents/skills/<skill>-<profile>-codex-/SKILL.md` |
| opencode | `.opencode/skills` | no | `.opencode/skills/<skill>-<profile>-/SKILL.md` |
| *new shared-root agent* | (same as another) | yes | `<root>/<skill>-<profile>-<agent>-/SKILL.md` |

The trailing hyphen is preserved on both forms so the single `*-/`
gitignore glob per agent root still matches every rendered dir.

### 1b. Declare the shared-root flag

The "shared root" set is an explicit per-agent property (kept in
sync alongside `agent_skill_root` so adding a new agent is a single
diff in each file).

1. **Bash**, in `.aitask-scripts/lib/agent_skills_paths.sh`: add the new
   agent to both `agent_skill_root()` and `agent_shared_skills_root()`.

   ```bash
   agent_skill_root() {
       case "$1" in
           claude)   echo ".claude/skills" ;;
           codex)    echo ".agents/skills" ;;
           agy)      echo ".agents/skills" ;;        # NEW
           opencode) echo ".opencode/skills" ;;
           *)        echo "agent_skill_root: unknown agent: $1" >&2; return 1 ;;
       esac
   }

   agent_shared_skills_root() {
       case "$1" in
           claude)   echo "false" ;;
           codex)    echo "true"  ;;
           agy)      echo "true"  ;;                 # NEW (shares .agents/skills)
           opencode) echo "false" ;;
           *)        echo "agent_shared_skills_root: unknown agent: $1" >&2; return 1 ;;
       esac
   }
   ```

2. **Python**, in `.aitask-scripts/lib/skill_template.py`: add the
   matching entries to `AGENT_ROOTS` and `AGENT_SHARED_SKILLS_ROOT`.

   ```python
   AGENT_ROOTS = {
       "claude":   ".claude/skills",
       "codex":    ".agents/skills",
       "agy":      ".agents/skills",      # NEW
       "opencode": ".opencode/skills",
   }
   AGENT_SHARED_SKILLS_ROOT = {
       "claude":   False,
       "codex":    True,
       "agy":      True,                  # NEW
       "opencode": False,
   }
   ```

`_render_dir_name(skill, profile_name, agent)` consults
`AGENT_SHARED_SKILLS_ROOT` and automatically emits
`<skill>-<profile>-<agent>-` for shared-root agents,
`<skill>-<profile>-` otherwise. No other path-naming code needs to
special-case the new agent (the remaining per-agent sites are listed in
§1c).

### 1c. Update the renderer driver loop

`.aitask-scripts/aitask_skill_rerender.sh` iterates a hardcoded list of
agents. Add the new agent name to the `for agent in claude codex …`
loop. The script already picks the correct find-glob and suffix-strip
based on `agent_shared_skills_root`, so the loop body needs no further
changes.

```bash
for agent in claude codex agy opencode; do   # NEW agent inserted
    ...
done
```

The renderer driver loop is one of several places that hardcode the
full agent set, and these hardcoded agent enums must be updated in
lockstep. When adding (or retiring) an agent, update every site below.
There is no single source of truth that all of them consult at runtime:

- `.aitask-scripts/aitask_skill_render.sh`: `--agent` help text (the
  list shown by `--help`).
- `.aitask-scripts/aitask_skillrun.sh`: per-agent `CMD` `case`
  controlling how each agent's CLI is invoked (binary, model flag,
  argv shape).
- `.aitask-scripts/aitask_skill_rerender.sh`: outer agent loop.
- `.aitask-scripts/aitask_skill_verify.sh`: `agents=(...)` array
  (render, walk and headless-prerender checks), `surfaces=(...)` array
  (stub checks), and the `_surface_agent()` / `_stub_path_for()` cases
  that map each stub surface to its agent and path.
- `.aitask-scripts/aitask_audit_wrappers.sh`: the tree enum in
  `cmd_discover()` and `cmd_parity()`, the `wrapper_path()` /
  `tree_root()` / `cmd_render_wrapper()` cases, and the Codex-hardcoded
  `render_agents_skill()` (details in §12).
- `.aitask-scripts/lib/skill_template.py`: `AGENT_ROOTS`,
  `AGENT_SHARED_SKILLS_ROOT`, `AGENT_ENTRY_PREREQ_FRAGMENTS` (per-agent
  entry-prereq fragment, used by `walk_closure()`; see §12b), the
  `FULL_PATH_REF_RE` regex alternation, and the parts-validity tuple in
  `_skill_name_from_source()`.
- `.aitask-scripts/aitask_prune_retired_skills.sh`: the rendered-dir
  prune loop over agent roots (`for agent in claude codex opencode`).
- `.aitask-scripts/lib/headless_prerenders.sh`:
  `ait_headless_prerender_dirs()` and `ait_headless_extra_files()`
  (covered in §1e).
- `.aitask-scripts/lib/agent_skills_paths.sh`: `agent_skill_root()`
  and `agent_shared_skills_root()` cases (covered in §1b).

### 1d. Write the per-agent stub

Each skill needs a committed stub at the agent's authoring location
(see `aidocs/framework/stub-skill-pattern.md` §3g for the per-agent surface
table). For shared-root agents the stub MUST point at the
agent-suffixed Read path:

```markdown
3. **Dispatch via Read-and-follow.** Read the file at
   `.agents/skills/<skill>-<profile>-<agent>-/SKILL.md` and execute its
   instructions ...
```

The stub location for a second agent on a shared root is still open:
`.agents/skills/<skill>/SKILL.md` is the Codex stub (hardcoded
`--agent codex` and `-codex-` Read path, emitted by
`render_agents_skill()` in `aitask_audit_wrappers.sh`). The new agent's
stub must still read from `.agents/skills/<skill>-<profile>-<agent>-/SKILL.md`
and render with `--agent <agent>`, which keeps each agent's runtime
invocation independent of its siblings on the same physical root, but
its own file location has to be decided (agy: t835) before this step
can be done.

> Don't substitute runtime checks for prerendering. It is tempting
> to write a single shared stub body with `{% if agent == "agy" %}` /
> `{% if agent == "codex" %}` branches. The framework explicitly
> rejected that approach (recorded in
> `aitasks/archived/t834_extend_profile_rendering_with_agent_suffix.md`). The per-agent
> prerender is load-bearing: it is how each agent gets agent-specific
> tool names, paths, and workflow branches without conditional bloat in
> skill bodies. Extend the prerender mechanism; do not collapse to
> runtime checks.

### 1e. Pre-rendered headless variants (if applicable)

Skills that ship as headless (`prerender_for_headless: true` in the
`.j2`, paired with a `headless: true` profile; today these are
`aitask-pickrem` and `aitask-pickweb` with the `remote` profile) get their rendered
output committed to git so they work on machines where `ait setup` has
not run.

When you add a new shared-root agent:

1. Render each headless `(skill, profile)` pair for the new agent
   ```bash
   ./.aitask-scripts/aitask_skill_render.sh aitask-pickrem --profile remote --agent <agent> --force
   ./.aitask-scripts/aitask_skill_render.sh aitask-pickweb --profile remote --agent <agent> --force
   ```
   The walker also writes the transitive `task-workflow-remote-<agent>-/`
   and `ait-git-remote-<agent>-/` closures.

2. Add the four agent-suffixed dirs to `ait_headless_prerender_dirs()` in
   `.aitask-scripts/lib/headless_prerenders.sh` and to `.gitignore`'s
   negation block:
   ```
   !.agents/skills/aitask-pickrem-remote-<agent>-/
   !.agents/skills/aitask-pickweb-remote-<agent>-/
   !.agents/skills/task-workflow-remote-<agent>-/
   !.agents/skills/ait-git-remote-<agent>-/
   ```
   `ait_headless_prerender_dirs()` is the canonical list: it also feeds
   consumer `.gitignore` negations (`aitask_setup.sh`), the verify orphan
   guard and the release headless manifest (`aitask_headless_manifest.sh`),
   and `tests/test_headless_prerender_delivery.sh` pins `.gitignore`
   parity with it. If the agent's entry points load a tool-mapping helper
   doc, add it to `ait_headless_extra_files()` in the same file.

3. Commit the new directories.

`aitask_skill_verify.sh`'s `PRERENDER_FAIL` check composes the expected
path via `agent_skill_dir`, but it only iterates its hardcoded
`agents=(...)` array (§1c), so the new agent is validated once it is
added there; the `PRERENDER_ORPHAN` guard covers only dirs listed by
`ait_headless_prerender_dirs()`.

### 1f. Regenerate tests and goldens

Per `aidocs/framework/skill_authoring_conventions.md`, any change touching the
rendering pipeline must regenerate goldens in the same commit as the
source edit. Specifically:

- The per-skill `tests/test_skill_render_aitask_*.sh` files assert
  per-agent behaviour, but what each asserts varies. In most of them
  Test 4 checks per-agent reference rewriting via walk-write, and needs
  an `assert_contains` line for the new agent's rewritten ref path
  (e.g. `.agents/skills/task-workflow-fast-<agent>-/SKILL.md`); in others
  Test 4 checks closure completeness or the rendered entry points
  instead. Extend whichever per-agent assertions each file actually
  makes (see §11a).
- `tests/test_skill_template.sh` has explicit assertions for
  `agent_skill_dir`, `agent_shared_skills_root`, and `rewrite_ref` per
  agent; extend them with the new agent's expected values.
- Pre-rewrite goldens in `tests/fixtures/skills/**` are agent-invariant
  and do NOT change.

Run before committing:

```bash
./.aitask-scripts/aitask_skill_verify.sh
bash tests/test_skill_template.sh
bash tests/test_skill_render_uniform.sh
for t in tests/test_skill_render_aitask_*.sh tests/test_skill_render_task_workflow.sh; do bash "$t"; done
bash tests/test_skill_rerender.sh
bash tests/test_skill_verify.sh
bash tests/test_skill_parity_runtime_vs_rendered.sh
bash tests/test_skill_dispatch_contract.sh
bash tests/test_headless_prerender_delivery.sh
```

### 1g. Canonical reference

The full canonical pattern for stubs lives in
`aidocs/framework/stub-skill-pattern.md`. Read it for the stub body templates per
agent surface, the resolver-key convention, the argument-forwarding
contract, and the reference-resolution rules for `.j2` cross-skill
refs. This section is the *adding-a-new-agent* checklist; that doc is
the *what each stub must look like* spec.

---

## 2. Agent identity layer (registries, CLI binary, model flag)

The "agent identity layer" is the single source of truth for what agent
names exist, which CLI binary each one shells out to, and which flag is
used to pass the model id. Adding a new agent here is the prerequisite
for everything below: `aitask_codeagent.sh`, `aitask_skillrun.sh`,
stats, the picker UI, and the verified/usage trackers all parse agent
strings through this layer.

### 2a. `lib/agent_string.sh` (canonical agent registry)

`.aitask-scripts/lib/agent_string.sh` is sourced by every script that
needs to translate `<agent>/<model>` into a CLI invocation. Three
locations need a new branch per agent:

```bash
# 1. The canonical list of supported agent names
SUPPORTED_AGENTS=(claudecode codex opencode <new-agent>)

# 2. CLI binary mapping (used by `ait codeagent invoke`)
get_cli_binary() {
    case "$1" in
        claudecode) echo "claude" ;;
        codex)      echo "codex"  ;;
        opencode)   echo "opencode" ;;
        <new-agent>) echo "<binary-name>" ;;        # NEW
        *) die "Unknown agent: '$1'" ;;
    esac
}

# 3. Model-selection flag (passed before the model id)
get_model_flag() {
    case "$1" in
        claudecode) echo "--model" ;;
        codex)      echo "-m"      ;;
        opencode)   echo "--model" ;;
        <new-agent>) echo "<flag>" ;;                # NEW
        *) die "Unknown agent: '$1'" ;;
    esac
}
```

If the agent string format diverges (e.g. accepts a different model-id
character set), update the regex in `parse_agent_string` too. The
default `^[a-z]+/[a-z0-9_]+$` covers most real CLIs.

### 2b. Other `SUPPORTED_AGENTS` arrays (kept in lockstep)

`agent_string.sh` is the canonical list, but several files re-declare the
agent set locally, as a `SUPPORTED_AGENTS` array or an equivalent
per-agent table or tuple, for a self-contained iteration list or lookup:

| File | What it iterates |
|------|------------------|
| `.aitask-scripts/aitask_resolve_detected_agent.sh` | Validates `--agent` flag, walks `models_<agent>.json` for cli_id → name resolution |
| `.aitask-scripts/aitask_verified_update.sh` | Verified-score writer: `--agent NAME` help text + accept-list. Reads `models_<agent>.json` only to check the model is registered; the counters go to the `aitask-stats` branch through `aitask_model_stats.py record-verified` |
| `.aitask-scripts/aitask_usage_update.sh` | Usage writer, mirror of verified_update (`bump-usage`) |
| `.aitask-scripts/aitask_add_model.sh` | `add-json` / `promote-config` / `record-supersession` / `promote-default-agent-string` input validation. Holds only *manually registered* agents (today `claudecode codex`). A CLI-discovered agent like opencode is left out: registration and promotion (`add-json`, `promote-config`, `promote-default-agent-string`) refuse it in `validate_agent`, while `record-supersession` accepts it so its model lineage can be recorded (§10) |
| `.aitask-scripts/lib/stats_data.py` | `load_model_cli_ids()` and `load_verified_rankings()` / `load_usage_rankings()` agent loops |
| `.aitask-scripts/lib/config_utils.py` | `MODEL_FILES`: the per-agent registry path map (§3, §4) |
| `.aitask-scripts/lib/agent_keys.py` | `AGENT_KEYS`: the pane agent key, i.e. the CLI binary basename (`claude`, `codex`, `opencode`); the pane-identity counterpart of `get_cli_binary` (§7) |
| `.aitask-scripts/lib/agent_sessions.py` | `_ARGV0_AGENT_KIND`: argv0 → canonical agent name, used to recover blank session / freeze records |

Adding a new agent means adding it to all of these in the same
commit (`aitask_add_model.sh` only if the agent's models are registered
by hand). The verifier (`./.aitask-scripts/aitask_skill_verify.sh`) does
not currently cross-check these arrays against each other; tests are
the safety net (see §11).

### 2c. The agent-string resolver

`./.aitask-scripts/aitask_resolve_detected_agent.sh` is the script every
code-agent attribution flow calls to convert raw runtime metadata
(`--agent claudecode --cli-id claude-opus-4-7`) into the canonical
agent string (`claudecode/opus4_7`). Beyond the `SUPPORTED_AGENTS`
update from §2b, no agent-specific branching exists: the script reads
`models_<agent>.json` and looks for an exact `cli_id` match. The only
opt-in agent-specific behavior today is opencode suffix matching
(a registry `cli_id` of `<provider>/<id>` matches a detected bare `<id>`); document any new normalization rule the
new agent needs here if it deviates from the exact-match default.

---

## 3. Model registry file (`models_<agent>.json`)

Each first-class agent has a `aitasks/metadata/models_<agent>.json`
file listing the models the agent supports, along with `cli_id`,
`name`, optional `status`, `notes`, and the per-skill `verified` starting
scores. The usage and verified-score counters are not in this file:
they live on the `aitask-stats` branch as `<agent>.json`, keyed by model
`name` (`model_stats_store.md`). The store accepts any agent name matching
`[a-z][a-z0-9]*`, so a new agent needs no store change and no counter keys
in its registry. The next `ait setup` / `ait upgrade` records the agent's
migration marker (an empty baseline, since a new registry holds no
counters).

When adding a new agent:

1. Seed the file with at least one entry (`{"models": [...]}`).
   `ait codeagent list-models` only warns when the file is missing, but
   every launch dies in `get_cli_model_id` ("Model config not found", or
   "Unknown model …" once the file exists) until the file exists and
   names the model.
2. The file is read by:
   - `lib/agent_string.sh::get_cli_model_id` (jq): translates a `name`
     to the raw `cli_id` for invocation
   - `lib/config_utils.py::MODEL_FILES` (re-exported by
     `lib/agent_model_picker.py`): picker and headless catalog
     registration (`load_all_models`)
   - `lib/stats_data.py::load_model_cli_ids` and
     `load_verified_rankings` / `load_usage_rankings` (the rankings merge
     in the branch counters via `model_stats_store.overlay_rows`; any new
     reader of counters must do the same, never read them from the file)
   - `aitask_add_model.sh` for `add-json` mutation
   - `lib/model_supersession.py`: which models are offered as successors
     of superseded defaults, and which lineages may be recorded. The new
     agent has a naming decision to make here; see §3a.
3. **Refresh flow:** `aitask-refresh-code-models` is the supported way
   to populate the file from upstream sources (opencode is currently
   provider-gated and discovered via the CLI; other agents are added
   manually via `aitask_add_model.sh add-json`). Decide which path your
   new agent uses and document it under "Supported agents" in
   `aitask_add_model.sh`'s help text (§10 below).

### 3a. Model supersession registry

`.aitask-scripts/lib/model_supersessions.json` records, per agent, which
model replaced which. Each entry is an edge `old -> new`, for example
codex `gpt5_6_sol -> gpt6_sol`, stored as
`"gpt5_6_sol": {"by": "gpt6_sol", "source": "..."}` under
`agents.codex`. `ait upgrade` (`check_superseded_model_defaults` in
`install.sh`), `ait codeagent check-superseded` and the settings TUI's
Agent Defaults tab read it to offer the newer model to every operation
in a project that is still configured with the old one.

The module docstring of
[`.aitask-scripts/lib/model_supersession.py`](../../.aitask-scripts/lib/model_supersession.py)
is the source of truth for the semantics. In summary:

- An edge is global for its agent: every operation that uses `old`, in
  both the project layer (`codeagent_config.json`) and the per-user layer
  (`codeagent_config.local.json`), is offered `new`. Edges never cross
  agents.
- A chain is followed to its end. The offer is the furthest successor
  that the project's `models_<agent>.json` registers and does not mark
  `status: unavailable` (`offer_target`). A model on a cycle gets no
  offer.
- Recording `A -> B` also records `A_1m -> B_1m` when
  `sibling_eligibility` allows it (both siblings registered and offerable,
  that is not `status: unavailable`; the old one not a seed default; no
  conflicting edge or cycle). An unavailable old sibling gets
  `SKIPPED:sibling_unregistered` while the base edge is still recorded.
  Only the literal `_1m` suffix
  (`SIBLING_SUFFIX`) is handled: an agent that names its context-size
  variants differently gets no derived edges.
- An edge stays within one model line (`family()`). For an agent in
  `STRICT_AGENTS` the variant (`variant()`) must match as well, unless
  the edge records why it changes tier in `variant_change`.

The table is framework-owned: it ships in `.aitask-scripts/` and is
replaced on every upgrade. Edges are written only in the framework
repository, by `aitask_add_model.sh promote-config` and
`record-supersession`, through the one guarded edge-adder `_declare`.
Without `seed/codeagent_config.json`, `record-supersession` refuses to
run and `promote-config` records nothing (`SKIPPED:no_seed`).

Offers need nothing per agent. `load_registries` finds every
`aitasks/metadata/models_<agent>.json`, so `install.sh`, `ait codeagent
check-superseded` and the settings TUI pick up a new agent
automatically.

#### The seed invariant

`seed/codeagent_config.json` never defaults to a model that has a
successor, so a fresh install is never offered a switch.
`ShippedTableTests.test_seed_invariant_and_sibling_completeness` in
`tests/test_model_supersession.py` enforces it: `seed_violations`,
`missing_sibling_edges` and `find_offers` over the seed must all come
back empty. The recorder keeps it true:

- `promote-config` records the seed values it replaces as predecessors
  of the promoted model, and refuses with `BLOCKED:partial` when a
  replaced model is still the seed default of another operation;
- `record-supersession` refuses an old model that is still a seed
  default (`BLOCKED:in_seed`);
- both refuse a result that leaves any seed default superseded
  (`BLOCKED:seed_invariant`).

`promote-config --no-supersession` skips the recording and with it all
three checks, so it can make a seed default of a model the table already
supersedes. Before using it, check that the model it promotes has no
successor (no `agents.<agent>.<model>` key in
`lib/model_supersessions.json`). `ShippedTableTests` reports a violation
afterwards, but the recorder does not.

#### Deciding how the agent's model names split into lines

`family()` and `variant()` split a model name with one of two rules:

- Default rule (every agent not in `STRICT_AGENTS`): the line is the
  name's leading letters (`_FAMILY_RE`, `[a-z]+`) and the variant is
  always empty. `opus5_5` gives line `opus`; `gpt5_6_sol` gives `gpt`.
- `STRICT_AGENTS` rule (today only `opencode`): `_split_prefixed`
  treats the first `_` token as the provider. The line is the provider
  plus the alphabetic tokens before the first token that carries a
  digit, and the variant is the alphabetic tokens after the version.
  `opencode_gpt_5_4_mini` gives line `opencode_gpt`, variant `mini`.
  When the token that carries the digit comes first after the provider,
  its leading letters join the line: `opencode_qwen3_5_plus` gives line
  `opencode_qwen`, variant `plus`.

Measured splits:

| Name | Default rule (line, variant) | `STRICT_AGENTS` rule (line, variant) |
|---|---|---|
| `claude_opus_5_5_high` | `claude`, `""` | `claude_opus`, `high` |
| `claude_sonnet_5_5_low` | `claude`, `""` | `claude_sonnet`, `low` |
| `gemini_4_hydrogen_high` | `gemini`, `""` | `gemini`, `hydrogen_high` |
| `gpt5_6_sol` (codex) | `gpt`, `""` | `gpt5`, `sol` |
| `gpt6_sol` (codex) | `gpt`, `""` | `gpt6_sol`, `""` |
| `gpt6_1_sol` (codex) | `gpt`, `""` | `gpt6`, `sol` |
| `gemini_3_pro_256k` | `gemini`, `""` | `gemini`, `pro` |

What the table shows:

- The default rule keeps one line per leading word. A catalogue that
  puts the vendor first (`claude_opus_…`, `claude_sonnet_…`) becomes one
  line per vendor, and a tier or effort suffix is invisible, so an
  opus-to-sonnet or a high-to-low edge reads as the same line.
- The strict rule assumes a provider prefix. On names without one, the
  result depends on the token shape. A bump within one major version
  keeps the split (`gpt5_5_sol -> gpt5_6_sol` is `gpt5`, `sol` on both
  sides). A major bump changes the line (`opus4_8 -> opus5` is `opus4`
  to `opus5`). Whether a minor-version token is present changes the
  split itself (`gpt6_sol` against `gpt6_1_sol` above). Applied to the
  shipped table, 4 of the 14 claudecode edges and 7 of the 12 codex
  edges would read as a change of line or variant.
- Neither rule keeps a token that carries a digit after the version:
  `gemini_3_pro_256k` and `gemini_3_pro_1m` split identically under both
  rules.

Choose deliberately, from the agent's real model names:

1. List the predecessor pairs the agent's catalogue should be able to
   record, and the pairs that must never be recorded (another vendor,
   another line, another tier, another context size).
2. Run this naming check on both lists (from the repository root;
   replace the example pairs, which are codex's):

   ```bash
   printf '%s\n' "gpt5_5_sol gpt5_6_sol" "gpt5_6_sol gpt6_sol" "gpt5_5 gpt5_6_sol" |
   PYTHONPATH=.aitask-scripts/lib python3 -c '
   import sys, model_supersession as m
   for line in sys.stdin:
       old, new = line.split()
       for rule, a in (("default", None), ("strict", "opencode")):
           lo, ln = m.family(old, a), m.family(new, a)
           vo, vn = m.variant(old, a), m.variant(new, a)
           verdict = "ok" if lo == ln and vo == vn else ("line differs" if lo != ln else "variant differs")
           print(f"{old} -> {new} [{rule}]: ({lo},{vo!r}) -> ({ln},{vn!r}) {verdict}")
   '
   ```

   Passing `"opencode"` previews the strict rule because the two
   functions only test membership in `STRICT_AGENTS`. The check compares
   how the parser splits two names, nothing more. It does not run the
   recorder or the contract test, and it cannot see a token the parser
   drops.
3. Pick the rule under which every pair from the first list reads `ok`
   (or differs only in a tier change you mean to record with a reason)
   and every pair from the second list reads as differing.
   Multi-vendor catalogues and tier or effort suffixes are the usual
   reasons the default rule is too loose. The check decides whether the
   strict rule fits the names.
4. If neither rule satisfies both lists, do not record the affected
   edges until that is fixed: change the registry names, or open a task
   to extend `_split_prefixed` / `family()`. This happens when a
   forbidden pair reads `ok` under both rules, like the `256k` / `1m`
   pair above. It also happens when each rule fails a different list:
   to allow `gpt5_6_sol -> gpt6_sol` and forbid the tier change
   `gpt5_5 -> gpt5_6_sol`, the default rule accepts the forbidden pair
   and the strict rule refuses the intended one.

A pair that the check reports as differing meets three different gates:

- Recorder, agent in `STRICT_AGENTS`: refused with `BLOCKED:family`, or
  `BLOCKED:variant` unless a reason is recorded. An old model the
  registry does not list at all is refused with `BLOCKED:unlisted_old`.
- Recorder, any other agent: a change of line is recorded with
  `WARN:family`. The variant is always empty, so a tier change is not
  seen at all.
- Contract test: `test_every_edge_meets_the_contract` runs
  `edge_contract_problems` over the shipped table. It rejects a change of
  line for every agent, and a change of variant without
  `variant_change`. An edge a non-strict agent recorded with
  `WARN:family` therefore fails this test.

Tier changes for an agent in `STRICT_AGENTS`: only `record-supersession`
accepts `--variant-change "<reason>"` (stored on the edge as
`variant_change`). `promote-config` has no such flag, so a promotion
whose implied edge changes tier is refused with `BLOCKED:variant`. For a
manually registered strict agent, move the seed defaults with
`promote-config --no-supersession`, after checking that the promoted
model has no successor (see "The seed invariant"). Once the predecessor is no longer
any seed default (otherwise `BLOCKED:in_seed`), record the edge with
`record-supersession --agent <a> --old <old> --new <new> --variant-change "<reason>"`.
opencode, the only strict agent today, has no promotion path, so this
does not arise for it.

#### Touchpoints for a new agent

| Site | What to do |
|---|---|
| `STRICT_AGENTS` in `lib/model_supersession.py` | Add the agent if the decision above says so. The module docstring and the comment on `STRICT_AGENTS` name opencode; keep them accurate. |
| `lib/model_supersessions.json` | Nothing to seed. The first recorded edge creates `agents.<agent>`. The key is the agent-string name (`^[a-z]+$`, e.g. `claudecode`), the same name as in `models_<agent>.json`. |
| `seed/models_<agent>.json` | List both ends of every edge, at any status. The contract test checks edges against the `seed/models_*.json` registries, not against `aitasks/metadata/`. |
| `aitask_add_model.sh` | A manually registered agent goes in `SUPPORTED_AGENTS` (§10); `promote-config` and `record-supersession` then accept it. For a CLI-discovered agent, `record-supersession` passes `validate_agent "$agent" --allow-opencode`, and that carve-out matches the literal `opencode`: widen it (§10). |
| `.claude/skills/aitask-refresh-code-models/supersession-lineages.md` | Step 1 holds one candidate rule per agent (which registered model it proposes as the predecessor). Add the new agent's rule, consistent with the split chosen above. |
| `.claude/skills/aitask-add-model/SKILL.md` | The Lineage question proposes candidates that share the new model's leading letters, which is the default rule. Revisit it for a manually registered agent in `STRICT_AGENTS`. |
| `tests/test_model_supersession.py` | `ShippedTableTests` needs no change: it reads every `seed/models_*.json`. Add the agent's own split cases: a `FamilyTests`-style case for a strict agent, or an assertion in `test_other_agents_keep_leading_letters_and_no_variant` for a default one. |
| `tests/test_add_model.sh` | For a CLI-discovered agent, add a `record-supersession` acceptance case like Test 15 (opencode). |
| `tests/test_install_superseded_models.sh`, `tests/test_install_superseded_prompt_pty.py`, `tests/test_settings_superseded_models.py` | Nothing per agent: they test the offer mechanism with claudecode and opencode fixtures. |

#### When an existing agent changes its model-id format

The line and variant split and every edge use registry `name`s, so a
change that only alters the `cli_id` (the raw id passed to the CLI)
leaves the table alone. A change that renames registry entries does not.
opencode derives each `name` from its `cli_id` (the jq `derive_name`
in `aitask_opencode_models.sh`), so an id-format change such as OpenCode
2.x's `provider/model#variant` (t2498) renames its models. For renamed
models:

1. Re-run the naming check on each `old name -> new name` pair and on
   the existing lineage pairs written with the new names.
2. Keep the old names registered (`status: unavailable`) and keep every
   existing edge keyed by its old name. A project whose default still
   names an old model is offered a switch only through an edge keyed by
   that name. Renaming the key by hand passes the contract test, but that
   project then gets no offer.
3. Move every seed default to the new names first.
   `record-supersession` refuses an old name that is still a seed default
   (`BLOCKED:in_seed`).
4. Record `old name -> new name` with `record-supersession` only for a
   renamed model that has no successor in the table, the end of its
   chain. A renamed model that already has a successor is refused
   (`BLOCKED:conflict`) and needs no rename edge: its chain already leads
   to the renamed chain end, and an offer follows the chain to its
   furthest offerable model.
5. Record the existing lineage again among the new names
   (`new predecessor -> new successor`), so a project that is already
   on a new name gets the same offers.
6. A rename edge is held to the same contract as any other edge. If the
   naming check reads an `old name -> new name` pair as differing and no
   recorded `variant_change` can cover it (a change of line), no edge
   can carry the rename. Projects still on those old names then get no
   offer. Before the rename ships, open a task for that case: either
   extend the split so the pair reads as the same line, or migrate those
   defaults explicitly.
7. Keep every name an edge still uses in `seed/models_<agent>.json`, at
   any status. Removing one makes the contract test report `unlisted_old`
   or `unlisted_new`.
8. Run `tests/test_model_supersession.py`: `ShippedTableTests` checks the
   edge contract, the canonical file format and the seed invariant.
   Then check, with `offer_target`, that each old name still offers the
   new model you expect.

This is one of the runtime-coupling sites listed in §24.

---

## 4. Model picker UI (settings TUI + launch dialog)

`.aitask-scripts/lib/agent_model_picker.py` is the shared Textual
modal screen used by the settings TUI and the launch dialog to choose
an `<agent>/<model>` pair.

Two places need a new entry per agent (the first lives in
`lib/config_utils.py`, so headless callers can reach the catalog without
importing Textual):

```python
# 1. MODEL_FILES — lib/config_utils.py (re-exported by agent_model_picker.py)
MODEL_FILES = {
    "claudecode": metadata_dir() / "models_claudecode.json",
    "codex":      metadata_dir() / "models_codex.json",
    "opencode":   metadata_dir() / "models_opencode.json",
    "<new>":      metadata_dir() / "models_<new>.json",   # NEW
}

# 2. AgentModelPickerScreen._MODES — per-agent fuzzy-list tab
_MODES: list[tuple[str, str]] = [
    ("top_all_ops", "Top used models (recent, all ops)"),
    ("top_usage",   "Top by usage (recent, this op)"),
    ("all",         "All models"),
    ("codex",       "All codex models"),
    ("opencode",    "All opencode models"),
    ("claudecode",  "All Claude models"),
    ("<new>",       "All <Display> models"),            # NEW
]
```

Update the module and class docstrings' mode count and list too (today
`...cycles through six modes...` and `six model lists`; bump the count and
append the new key). The two top lists need no per-agent change: they iterate
every loaded `models_*.json`.

---

## 5. Stats: display name, registry scan, canonical id, display label

`.aitask-scripts/lib/stats_data.py` is the canonical stats engine for
`ait stats` and the board's stats pane. Four touchpoints per agent:

```python
# 5a. AGENT_DISPLAY_NAMES — human-readable name (per-agent leaderboard,
#     CSV exports, board pane headers)
AGENT_DISPLAY_NAMES = {
    "claudecode": "Claude Code",
    "codex":      "Codex",
    "opencode":   "OpenCode",
    "<new>":      "<Display Name>",   # NEW
    "unknown":    "Unknown",
}

# 5b. load_model_cli_ids() agent loop
for agent in ("claudecode", "codex", "opencode", "<new>"):   # NEW
    ...

# 5c. load_verified_rankings() / load_usage_rankings() agent tuples
agents = ("claudecode", "codex", "opencode", "<new>")        # NEW (TWO sites)
```

If the new agent's `cli_id` is not keyed or labelled well by the
defaults (`slugify_key` / `titleize_words`), add a regex branch in
`model_key_from_cli_id` and a matching one in `model_display_from_cli_id`.
`canonical_model_id` only normalises (drops the `provider/` prefix,
`-preview`, `-YYYYMMDD`); extend it only if the new agent's ids carry
another decoration that must collapse for all-providers aggregation.

```python
# 5d. Optional: model_key_from_cli_id branch (e.g. claude-opus-4-7 → opus4_7)
match = re.match(r"^<your-cli-id-shape>$", value)
if match:
    ...
    return f"<canonical_key>"

# 5d. Optional: model_display_from_cli_id branch
match = re.match(r"^<your-cli-id-shape>$", value)
if match:
    ...
    return "<Display Label>"
```

Only add these branches if the default behavior produces ugly or
ambiguous output. Most agents do fine with the fallback.

---

## 6. `ait codeagent` invocation block + coauthor metadata

`.aitask-scripts/aitask_codeagent.sh` is the unified wrapper that
launches a code agent for an `<operation>` (pick, explain, qa, …).
Three sites need a new branch per agent:

```bash
# 6a. get_agent_coauthor_name() — used for Co-Authored-By trailers
case "$agent" in
    codex)
        cli_id="$(lookup_cli_model_id_if_known "$agent" "$model_name")"
        if [[ -n "$cli_id" && "$cli_id" != "null" ]]; then
            echo "Codex/$(format_codex_model_label "$cli_id")"
        else
            echo "Codex/$model_name"
        fi
        ;;
    <new-agent>)                                            # NEW
        cli_id="$(lookup_cli_model_id_if_known "$agent" "$model_name")"
        if [[ -n "$cli_id" && "$cli_id" != "null" ]]; then
            echo "<Display>/$(format_<new>_model_label "$cli_id")"
        else
            echo "<Display>/$model_name"
        fi
        ;;
    ...
esac

# 6b. get_agent_coauthor_email() — Co-Authored-By email
case "$agent" in
    codex)      echo "codex@$domain"      ;;
    claudecode) echo "claudecode@$domain" ;;
    opencode)   echo "opencode@$domain"   ;;
    <new>)      echo "<new>@$domain"      ;;               # NEW
esac

# 6c. build_invoke_command() — how to launch the operation
case "$PARSED_AGENT" in
    claudecode) ... ;;
    codex)      ... ;;
    opencode)   ... ;;
    <new-agent>)                                            # NEW
        case "$operation" in
            pick|explain|qa|shadow|learn|work-report|trail|discuss)
                CMD+=("/aitask-<skill> ${args[*]}") ;;
            explore|sitrep)
                CMD+=("/aitask-<skill>") ;;
            batch-review|raw)
                # honour or refuse $OPT_RESUME_SESSION
                # (refusal: RESUME_UNSUPPORTED:<agent> on stderr, exit 2)
                CMD+=("${args[@]}") ;;
        esac
        ;;
esac
```

`explore-relay`, `relations` and `obsolescence` (also in
`SUPPORTED_OPERATIONS`) are refused for every agent except claudecode
before this `case` runs; widening them is a separate decision.

If the new agent labels cli_ids using a non-trivial shape (similar to
how Claude has `format_claude_model_label`), add a
`format_<agent>_model_label()` helper above `get_agent_coauthor_name`
and call it from §6a. Skip the helper if the bare `cli_id` is already
human-readable.

Also touch:
- The header comment at the top of `aitask_codeagent.sh`: list the new
  agent in the "Supports Claude Code, …" sentence and the agent-string
  example.
- The `--help` text near the bottom (`Agent string format: …`) and the
  `Examples:` list.
- The `--resume-session` paragraph in `--help`, which lists each agent's
  resume argv or refusal.

### 6d. The dispatch wrapper (`aitask_skillrun.sh`)

`.aitask-scripts/aitask_skillrun.sh` dispatches `ait skillrun <skill>
--agent-string <a>/<m> -- <args>` to the right CLI invocation. Add a
new branch to the `case "$PARSED_AGENT"` block that builds the per-agent
launch command (mirror of §6c). The header docstring also lists the
recognized agents; keep it in sync.

---

## 7. Monitor prompt-pattern detection

`ait monitor` flags agents stuck on a confirmation prompt
("awaiting user input" rather than "idle"). The detection layer is
`.aitask-scripts/lib/agent_prompt_patterns.py`. Add an entry to
`PROMPT_PATTERNS_BY_AGENT`:

```python
PROMPT_PATTERNS_BY_AGENT: dict[str, list[PromptPattern]] = {
    "claude":   [...],
    "codex":    [...],
    "opencode": [...],
    "<new>":    [],   # NEW — empty entry is fine for a first-pass add
    "all":      [],
}
```

The dict key is the **pane agent key** from
`.aitask-scripts/lib/agent_keys.py::AGENT_KEYS`, which is the agent's CLI
binary basename (`claude`, `codex`, `opencode`), not the `agent_string.sh`
name. Add the new key to `AGENT_KEYS` in the same change; otherwise
`agent_key_from_command` / `agent_key_from_pane` never resolve the pane
and `scope_patterns` falls back to the unscoped flat list.

Patterns are populated when an agent's prompt wording is observed in
practice; an empty list is a valid no-op until you have a pattern to
add. See `aidocs/framework/monitor_idle_and_prompt_detection.md` for the pattern
authoring spec.

### 7b. Monitor readiness, composer geometry and workflow phase

Prompt patterns only say "a dialog is up". Whether an agent pane is busy,
at rest, or holding typed text is decided by per-agent screen geometry in
four more modules, and that state gates the review loop, the shadow
agent and Enter injection. Each module reads the agent's TUI as rendered
by a specific CLI version, so every value here is measured live, never
guessed.

- `.aitask-scripts/monitor/review_loop.py`
  - composer / working regexes and geometry constants (e.g.
    `_CLAUDE_COMPOSER_RE`, `_CODEX_WORKING_RE`, the `_OPENCODE_*` set:
    gutter, box border, status row, working footer, hint span, padding);
  - `_<agent>_state()` and `_<agent>_ready()`, registered in
    `SHADOW_STATE_DETECTORS` and `SHADOW_READY_DETECTORS` (the
    minimonitor refuses to arm a shadow whose key is missing);
  - `REVIEW_LOOP_AGENTS`, gated on a live boundary measurement ("measure,
    then widen");
  - `PAYLOAD_GRAMMAR_AGENTS` plus a `_<agent>_payload()` branch in
    `composer_payload()`. The dispatch falls through to
    `_opencode_payload` for any key that is not claude or codex, so
    adding a key without its own branch silently uses OpenCode's grammar;
  - `NATIVE_DIALOG_BOUNDARIES` / `DELIBERATELY_UNANCHORED_KINDS` entries
    for every prompt kind the agent can report (the completeness guard in
    `tests/test_review_loop.py` enforces this).
- `.aitask-scripts/lib/shadow_approval.py`: `RE_<AGENT>_*` lookups via
  `_pattern(agent, name)` and the per-agent branches in `parse_capture()`
  for the question widget and permission dialog; without them the new
  agent's dialogs read as `no_dialog`.
- `.aitask-scripts/lib/workflow_phase.py`: `QUESTION_BLOCK_BOUNDARIES` /
  `QUESTION_BLOCK_STRATEGIES`, `QUESTION_WIDGET_KINDS` and
  `NATIVE_KIND_PHASE`; an agent with no entries degrades to the
  ledger-only phase.
- `.aitask-scripts/monitor/agent_submit.py`: no per-agent table; it
  reaches the agent through `review_loop.shadow_state` /
  `review_loop.composer_payload` and its own `payload_matches`. Only the
  wrap / hyphen-break handling in `payload_matches` is agent-specific,
  driven by the payload's `hyphen_breaks` flag that each
  `_<agent>_payload` in `review_loop.py` sets; revisit it if the new
  composer wraps differently.

These are also the sites to re-measure when the CLI of an agent that is
already supported changes its TUI (see §24).

---

## 8. Settings TUI: config-file description + auto-rerender loop

Two sites in `.aitask-scripts/settings/settings_app.py`:

```python
# 8a. CONFIG_FILE_DESCRIPTIONS — shown during the import-config picker
CONFIG_FILE_DESCRIPTIONS: dict[str, str] = {
    ...
    "models_claudecode.json": "Claude Code model list and verification scores",
    "models_codex.json":      "Codex CLI model list and verification scores",
    "models_opencode.json":   "OpenCode model list and verification scores",
    "models_<new>.json":      "<Display Name> model list and verification scores",  # NEW
}

# 8b. pickrem auto-rerender loop — re-renders aitask-pickrem when the
#     remote.yaml profile changes. Two parallel sites:

#     The agent tuple (also update the "× N agents" message string)
for agent in ("claude", "codex", "opencode", "<new>"):    # NEW
    ...

#     The root_map in _pickrem_rendered_paths (see the shared-root note below)
root_map = {
    "claude":   ".claude/skills",
    "codex":    ".agents/skills",
    "opencode": ".opencode/skills",
    "<new>":    "<.new/skills>",                          # NEW
}
```

The auto-rerender loop uses the agent name passed to
`aitask_skill_render.sh --agent` (the short name like `claude`,
`codex`), NOT the canonical `agent_string.sh` name (`claudecode`,
`codex`, `opencode`). Match the convention used by the renderer.

For shared-root agents, the rendered dir of an agent with
`AGENT_SHARED_SKILLS_ROOT` true is `aitask-pickrem-remote-<agent>-/`, but
`_pickrem_rendered_paths` globs `<root>/aitask-pickrem-remote-/` for every
agent, so it stages nothing for codex today (t2500 tracks the fix, which
derives the path from the renderer instead of a duplicated `root_map`).
A new shared-root agent hits the same gap until t2500 lands.

---

## 9. Review-env detection (`.<agent>/skills/` path matchers)

`.aitask-scripts/aitask_review_detect_env.sh` boosts the "aiagents"
language score when the diff touches an agent config directory. Extend
the path-match conditional:

```bash
if [[ "$f" == .claude/skills/*   || "$f" == .claude/commands/*    \
   || "$f" == .opencode/skills/* || "$f" == .opencode/commands/*  \
   || "$f" == .codex/prompts/*   || "$f" == .agents/skills/*      \
   || "$f" == .<new>/skills/*    || "$f" == .<new>/commands/* ]]; then  # NEW
    add_score "aiagents" "$weight"
    found_aiagents_dir=true
fi
```

Also update the comment one line above (`# AI Agent config directories
(.claude/, …)`).

If the new agent shares a directory with an existing one (e.g. agy
shares `.agents/skills/` with codex), the existing `.agents/skills/*`
branch already covers it, so no edit is needed here.

If the agent has its own top-level instruction file (a `<NAME>.md` like
`CLAUDE.md` / `AGENTS.md`), also add its basename to the instruction-file
checks in `test_project_root_files` and `test_file_extensions` in the same
script.

---

## 10. `aitask add-model` whitelist + help text

`.aitask-scripts/aitask_add_model.sh` registers a known model in a
`models_<agent>.json`. Add the new agent to:

```bash
# 10a. Input-validation array
SUPPORTED_AGENTS=(claudecode codex <new>)   # NEW

# 10b. --help text "Supported agents:" line
Supported agents: claudecode, codex, <new>; record-supersession also accepts opencode.
Use aitask-refresh-code-models to register opencode models (provider-gated,
CLI-discovered).
```

Decide whether the new agent's models come from `aitask add-model`
(manual) or from `aitask-refresh-code-models` (automated discovery) and
document the choice in the help text alongside the existing opencode
note. A CLI-discovered agent stays out of the array, like opencode, and
needs the matching special cases instead:

- `validate_agent()`: the opencode carve-out and its refusal messages;
- `cmd_record_supersession`'s `validate_agent "$agent" --allow-opencode`
  call: an internal argument, not a user flag, that lets a
  CLI-discovered agent's lineage be recorded (it matches the literal
  `opencode`; see §3a);
- the claudecode-only guard in `promote-default-agent-string`;
- the `record-supersession` help paragraph on opencode lineages.

---

## 11. Test fixtures and assertions

Several test files assert per-agent behavior. After a new-agent add,
regenerate / extend:

| Test file | What needs updating |
|-----------|---------------------|
| `tests/test_agent_string.sh` | `get_cli_binary <new>` / `get_model_flag <new>` assertions |
| `tests/test_resolve_detected_agent.sh` | `=== Test: exact match <new> ===` block with a known `cli_id` → canonical name |
| `tests/test_codeagent.sh` | `list-agents shows <new>` assertion, `coauthor <new>/<model>` test block (mirror of the Codex/OpenCode tests); the fixture picks up `aitasks/metadata/models_<new>.json` automatically via `codeagent_fixture_metadata` (`tests/lib/codeagent_defaults.sh`) |
| `tests/test_add_model.sh` | `promote-default-agent-string` rejection test (uses a non-claudecode agent argument; any of the supported non-claudecode agents works) |
| `tests/test_stats_data.sh`, `tests/test_stats_verified_rankings.sh` | Both pass without changes if the agent is added to `AGENT_DISPLAY_NAMES` and the loader tuples; add explicit assertions only if the agent has special canonical-id rules |
| `tests/test_contribute.sh` | `AREA\|<new>\|` assertion next to the existing `claude-skills` / `codex` / `opencode` ones (pairs with §14) |
| `tests/test_codex_entrypoints_tool_mapping.sh` | Pins Codex's tool-mapping pointer in stubs and rendered variants; a new agent with its own mapping fragment mirrors it (pairs with §12b, §16) |
| `tests/test_audit_wrappers_render_opencode_command.sh`, `tests/test_learn_wrappers.sh` | Per-tree wrapper tests; extend them when the agent adds a wrapper tree (§12) |
| `tests/test_review_loop.py` | Completeness guard: every prompt kind an armed agent can report must resolve to a boundary or be exempted (§7b) |

Run after editing:

```bash
bash tests/test_agent_string.sh
bash tests/test_resolve_detected_agent.sh
bash tests/test_codeagent.sh
bash tests/test_add_model.sh
bash tests/test_stats_data.sh
bash tests/test_stats_verified_rankings.sh
bash tests/test_contribute.sh
```

### 11a. Skill-rendering test footprint

The §1 (skill rendering) layer carries an additional test footprint
that is hit on every agent add/remove:

The per-skill render tests are one file per user-invokable skill, each
hard-coding the full agent set:

```
tests/test_skill_render_aitask_*.sh     # every per-skill render test
tests/test_skill_render_task_workflow.sh
```

(`ls tests/test_skill_render_aitask_*.sh` gives the current set; there is
one per templated user-invokable skill.)

Each per-skill `test_skill_render_aitask_*.sh` file contains an
`AGENTS=(claude codex opencode)` array, inner
per-agent loops (`for agent in codex opencode; …`, and in some files
`GOLDEN_AGENTS=(…)` or `for agent in claude codex`), and stub
assertions for the stub surfaces that skill ships (§1d). Both vary by
file: most assert the Claude (`.claude/skills/<skill>/SKILL.md`), Codex
(`.agents/skills/<skill>/SKILL.md`) and OpenCode command
(`.opencode/commands/<skill>.md`) stubs, and the files for skills that
also ship an OpenCode skill stub (e.g. `aitask-sitrep`,
`aitask-shadow`) assert that fourth surface too.
`test_skill_render_aitask_sitrep.sh` also uses its Test 4 for the
rendered entry points. When adding a new agent, extend `AGENTS=`,
extend every per-agent loop, stub block and Test 4 assertion the file
actually has for the new agent's surface, and, where the file checks
reference rewriting, add an assertion that refs from `.claude/skills`
are rewritten to the new agent's root. `test_skill_render_task_workflow.sh`
has only the `AGENTS=` array and its `for agent in "${AGENTS[@]}"` loops,
with no stub block; extending `AGENTS=` is enough there.

The framework-level skill tests touch the renderer / verifier itself:

```
tests/test_skill_template.sh           # agent_skill_root / agent_shared_skills_root / rewrite_ref
tests/test_skill_render.sh             # end-to-end render via aitask_skill_render.sh
tests/test_skill_render_uniform.sh     # cross-agent path-rewriting parity
tests/test_skill_rerender.sh           # AGENTS array + per-agent rerender loop
tests/test_skill_verify.sh             # stub-pattern + render + closure walk
```

These need updates whenever the agent enum changes; some assert specific
agent root paths (e.g. `.opencode/skills`), others enumerate `AGENT_ROOTS`
or the stub-path mapping directly.

---

## 12. Wrapper templates (`aitask_audit_wrappers.sh`)

For agents that ship as wrappers around the Claude Code source of
truth (today: Codex CLI, OpenCode), `aitask_audit_wrappers.sh`
renders and applies the per-agent stub `SKILL.md` (or `.md` command)
from a template embedded in the script.

### 12a. Per-tree renderer functions

Each "tree" (output flavor) has its own renderer:

| Tree | Output path | Renderer function |
|------|-------------|-------------------|
| `agents` | `.agents/skills/<skill>/SKILL.md` | `render_agents_skill()` |
| `opencode-skill` | `.opencode/skills/<skill>/SKILL.md` | `render_opencode_skill()` |
| `opencode-command` | `.opencode/commands/<skill>.md` | `render_opencode_command()` |

Adding a new agent that needs its own wrapper tree (e.g. a
`<agent>/commands/<skill>.<ext>` flavor) requires:

1. Add the tree name to the `tree in agents opencode-skill …` list in
   `cmd_discover()` and in `cmd_parity()`.
2. Add a `wrapper_path()` case mapping the tree to its on-disk path, and a
   `tree_root()` case naming the directory that holds it (both read a new
   `readonly TREE_<NAME>` constant), plus a `list_wrapper_skills()` case
   saying whether the tree's entries are `<skill>/SKILL.md` dirs or
   `<skill>.md` files (`cmd_parity()` depends on it).
3. Add a `render_<tree>_<kind>()` function emitting the stub body.
4. Add a `cmd_render_wrapper()` case routing the tree to the renderer.

Cross-tree parity is the enforced invariant: every wrapper tree must carry
the same set of skills; `./.aitask-scripts/aitask_audit_wrappers.sh parity`
reports `PARITY_GAP:<tree>:<skill>` when one tree is missing a skill the others
have, and `ORPHAN:<skill>` when a wrapper has no source-of-truth
`.claude/skills/<skill>/SKILL.md`. It is run by `aitask_skill_verify.sh` (the
mandated pre-commit check) and asserted as Test 0 of
`tests/test_opencode_setup.sh`. A tree whose root directory is absent is treated
as "that agent is not installed here" and dropped from the comparison, so a
Claude-only consumer project still passes. Wiring a new tree into `cmd_parity()`
is therefore what makes it guarded rather than merely writable; skipping step 1
leaves the new tree free to drift silently (t1325).

5. Add the tree to the Trees table in `usage()`.
6. Mirror steps 1–3 in `.aitask-scripts/aitask_learn_wrappers.sh` (the
   wrapper writer for `aitask-learn-skill`), which keeps its own per-tree
   `wrapper_path()`, `_tree_root_present()`, `render_stub()`, the
   `for tree in agents opencode-skill opencode-command` loop and its
   `usage()` text.

### 12b. Templated vs non-templated stubs

`render_agents_skill()`, `render_opencode_skill()` and
`render_opencode_command()` each branch on `_skill_is_templated()`. Templated skills (those with a
`.claude/skills/<skill>/SKILL.md.j2` entry-point) emit a
profile-aware stub (resolve profile → run renderer → Read-and-follow
the per-profile rendered file). Non-templated skills emit a legacy
"Source of Truth" stub pointing at the Claude SKILL.md, with optional
per-agent "If you are <Agent> CLI: read <agent>_tool_mapping.md" lines.

When adding an agent, decide which template you need:

- **Shared-root agent with per-agent prerender** (codex pattern): the
  templated branch already emits `--agent <name>` and reads from
  `.agents/skills/<skill>-<profile>-<agent>-/SKILL.md`. Just point the
  renderer at the new agent name in the stub literal. The Codex templated
  stub also carries a tool-mapping pointer, read from the fragment
  `.aitask-scripts/skill_templates/_codex_entry_prereq.md`. The renderer
  injects the same fragment after the frontmatter of every rendered
  `SKILL.md` for that agent (`AGENT_ENTRY_PREREQ_FRAGMENTS` in
  `lib/skill_template.py`), because a rendered variant can be entered
  directly. A new agent with its own mapping doc needs its own fragment, a
  table entry and the matching stub line. It also needs the setup/upgrade
  refresh that `refresh_codex_rendered_entries` provides for Codex (see
  `stub-skill-pattern.md` §3g).
- **Non-templated wrapper** (legacy "Source of Truth"): if the new
  agent needs a per-agent tool-mapping prereq doc, add an "**If you
  are <Agent> CLI:** read `.agents/skills/<agent>_tool_mapping.md`"
  line in `render_agents_skill()` (mirroring how Codex is wired
  today); see §16.

### 12c. Stub-refresh discipline

Editing any of the `render_*` functions affects future renders only.
Stubs already committed to git keep their old content. After such a
change, re-apply each affected wrapper:

```bash
./.aitask-scripts/aitask_audit_wrappers.sh apply-wrapper <tree> <skill> --force
```

Non-templated skills hit this most often (the legacy "Source of Truth"
stub embeds per-agent prose); templated stubs are largely
self-contained but still need a refresh when the resolver-key or
agent suffix changes.

---

## 13. Policy / whitelist touchpoints

`aitask_audit_wrappers.sh::touchpoint_file()` enumerates the
permission/policy files that gate aitasks helper scripts across
supported agents. The numbering is kept stable even when
touchpoints are retired so callers that pass numeric IDs don't
silently shift to a different file.

Current touchpoints:

```
1 = .claude/settings.local.json                   (claudecode Bash permission)
3 = .codex/rules/default.rules                    (codex prefix_rule)
4 = seed/claude_settings.local.json               (seed mirror of #1)
6 = seed/codex_rules.default.rules                (seed mirror of #3)
7 = seed/opencode_config.seed.json                (opencode bash permission)
```

(IDs 2 and 5 were the gemini runtime/seed policies, retired in t812_2.)

When adding an agent:

1. Pick the next free numeric ID (do not reuse a retired ID; keep
   them stable too). Add the file path in `touchpoint_file()`.
2. Add a matching case to `helper_present_in_touchpoint()` and to
   `helper_allowed_in_touchpoint()` (its ID → matcher-kind map), and teach
   `lib/allowlist_effective.py` the new kind if the file format is new.
3. Add the apply-side helper (e.g. a per-agent `insert_…_line()`) and
   route it in `cmd_apply_helper_whitelist()`.
4. Add the ID to all three `for touchpoint in 1 3 4 6 7; do …` loops:
   two in `cmd_audit_helper_whitelist()` (the FORBIDDEN and MISSING
   passes) and one in `cmd_apply_helper_whitelist()`.
   (`cmd_touchpoints()` needs no edit: it derives the live set by
   probing `touchpoint_file()` up to `TOUCHPOINT_ID_MAX`; raise that
   constant only if an ID ever exceeds it.)
5. Update the Touchpoints table in `usage()`, and the touchpoint table
   in `.claude/skills/aitask-audit-wrappers/SKILL.md` (pinned by Test 5 of
   the contract test in step 8).
6. Update the `Current touchpoints:` block in this section.
7. Update both halves of
   `aidocs/framework/aitasks_extension_points.md` "Adding a new helper
   script": the touchpoint table and the `N-touchpoint` count in the
   prose sentence below it (and the `1, 3, 4, 6, 7` ID list in that
   section's prose). The count is the half that has silently
   gone stale before: it survived the gemini retirement at 7 while the
   table dropped to 5 (t1717).
8. Update the live-ID list asserted by
   `tests/test_touchpoint_count_contract.sh`, which pins every surface
   above against `aitask_audit_wrappers.sh touchpoints`. It is meant
   to fail until you do.

When retiring an agent's touchpoint(s), zero out the cases (no
reuse) and drop the IDs from the iteration loops only. Leave the
numeric slots vacant. Steps 6-8 above apply unchanged: the
`Current touchpoints:` block, the table and its prose count in
`aitasks_extension_points.md`, and the guard test's live-ID list all
shrink with the set. Skipping the prose count is exactly what left a
stale "7-touchpoint" behind when gemini's two were retired.

---

## 14. Contribution-area registry (`aitask_contribute.sh`)

`aitask_contribute.sh` lets users file framework contributions against
a named area. Each area binds a name → directory roots → description.

```bash
AREAS=(
    "scripts|.aitask-scripts/|Core scripts (shell and Python)"
    "claude-skills|.claude/skills/|Claude Code skills"
    "codex|.agents/skills/|Codex CLI skills"
    "opencode|.opencode/skills/,.opencode/commands/|OpenCode skills and commands"
    "website|website/|Website documentation (clone/fork mode only)"
)
```

To register a new agent:

1. Add a `"<agent>|<comma-separated-paths>|<description>"` entry to
   `AREAS` at the alphabetical position alongside its siblings.
2. Update the `--area` choices in the help text (in `show_help()`) to
   include the new name, and the `AREA|…|` assertions in
   `tests/test_contribute.sh`.

To retire an agent: delete the matching entry and update the help text.

---

## 15. Codemap framework-dirs set

`.aitask-scripts/aitask_codemap.py`'s `FRAMEWORK_DIRS` set declares
the top-level directories `ait codemap` excludes by default (unless
`--include-framework-dirs` is passed). Any per-agent root that lives
at the repo root must be listed here:

```python
FRAMEWORK_DIRS = {
    ".aitask-scripts",
    "aitasks",
    "aiplans",
    "aireviewguides",
    ".claude",
    ".agents",
    ".opencode",
    "seed",
}
```

When adding an agent with a root at the repo top level
(`<root>/skills/...`, `<root>/commands/...`), add the root path here.
(`.codex/` is framework-installed but not in the set today; t2501 tracks
that gap.)
Also update the same enumeration in the usage doc string of the bash
wrapper (`aitask_codemap.sh`) so `--help` stays in sync.

---

## 16. Shared helper docs in `.agents/skills/`

Non-templated wrappers for codex (and future shared-root agents) read
per-agent tool-mapping docs (and plan-mode prereq docs where an agent
needs them) from `.agents/skills/`:

- `.agents/skills/codex_tool_mapping.md`: codex-specific tool-name
  translations from the Claude source (e.g., what `Read` maps to).

`render_agents_skill()` emits "If you are <Agent> CLI: read
`.agents/skills/<agent>_tool_mapping.md`" lines for each such agent.

When adding an agent that needs per-agent prereqs:

1. Create `.agents/skills/<agent>_tool_mapping.md` (and
   `<agent>_planmode_prereqs.md` if applicable). Mirror the structure
   of `.agents/skills/codex_tool_mapping.md`.
2. Add the matching "If you are …" line to `render_agents_skill()`
   (and to `render_opencode_skill()` if the agent also lands in
   opencode's tree).
3. Re-apply every affected non-templated wrapper stub
   (`apply-wrapper agents <skill> --force`) so the new "If you are …"
   line lands in the committed stubs.

4. If the agent's headless entry points load the doc, add it to
   `ait_headless_extra_files()` in `.aitask-scripts/lib/headless_prerenders.sh`
   (today it ships `.agents/skills/codex_tool_mapping.md`).

An agent with a root of its own keeps its helper docs there instead:
OpenCode's `.opencode/skills/opencode_tool_mapping.md` and
`.opencode/skills/opencode_planmode_prereqs.md` are @-included by
`render_opencode_skill()` / `render_opencode_command()`, and they have
their own three-site copy loop (§21).

When retiring an agent: `./ait git rm` its helper doc(s), remove
the "If you are …" line(s), and re-apply every affected stub to flush
the now-dangling references.

## 17. Setup CLI orchestration (`aitask_setup.sh`)

`.aitask-scripts/aitask_setup.sh` runs `ait setup` for the user. It
detects which agent CLIs are installed on PATH and invokes a per-agent
setup function for each one found (`setup_codex_cli`, via the
`setup_codex_agent` wrapper; `setup_opencode`). Claude's
`setup_claude_code` always runs. The lightest worked example is
`setup_opencode`: skills + commands + instructions + one JSON
settings merge. Codex is the heaviest (SessionStart hook in
`config.toml`, the `aitask_questions` server decision, `apply_codex_config`,
`merge_codex_rules`, and the headless prerender sync +
`refresh_codex_rendered_entries`).

### 17a. `_is_agent_installed()` case branch

Near the top of the script, the `_is_agent_installed()` helper has a `case` block mapping agent name to
a `command -v <cli>` check:

```bash
_is_agent_installed() {
    case "$1" in
        claude)    command -v claude &>/dev/null ;;
        codex)     command -v codex &>/dev/null ;;
        opencode)  command -v opencode &>/dev/null ;;
        *)         return 1 ;;
    esac
}
```

Add a `<agent>)` clause whose body is `command -v <cli> &>/dev/null`.
The `<cli>` is the binary name the user invokes (e.g., `codex`,
`opencode`).

### 17b. The per-agent setup function

Main per-agent installer (`setup_codex_cli`, `setup_opencode`). Resolves
staging dirs under `aitasks/metadata/<agent>_*`, copies them into the
agent's skill root (`.agents/skills` for shared-root agents, else
`.<agent>/skills` / `.<agent>/commands`), writes the assembled Layer-2
instructions to `.<agent>/instructions.md` via
`assemble_aitasks_instructions "$project_dir" "<agent>"`, and merges the
agent's config / rules seeds (§17c).

Use `setup_opencode` as the template if the new agent has no rules or
policy file; use `setup_codex_cli` if it has one.

### 17c. Config / rules merge helpers

Mirror whichever existing helper matches the new agent's config format:

- **Codex** ships a per-project rules file (`merge_codex_rules` →
  `.codex/rules/default.rules`, seed `seed/codex_rules.default.rules`)
  plus a TOML config merge (`merge_codex_settings` / `apply_codex_config`
  → `.codex/config.toml`).
- **OpenCode** merges its JSON permission seed into `opencode.json`
  (`merge_opencode_settings`).
- **Claude** installs `.claude/settings.local.json` from its permissions
  seed (`setup_claude_code`) and its SessionStart hook into
  `.claude/settings.json` (`setup_claude_hooks`, called separately).

Merges must deduplicate by tool / command identifier and never drop
user entries. A global (`$HOME`) policy sync is only acceptable behind
an explicit user prompt.

### 17d. Orchestration block

In `setup_code_agents()`, the "# Other agents" block calls each
non-Claude agent's setup:

```bash
if _is_agent_installed opencode; then
    echo ""
    setup_opencode
fi
```

Add an analogous block for the new agent. Two calls fix its position:

- `offer_edit_capture` asks about edit capture for Claude Code and Codex. It
  runs directly after the setup of the agents it covers, because their settings
  files must exist by then. If the new agent supports edit capture, put its
  block above that call. Otherwise put it below: a setup that fails can end the
  whole run, and must not cost the user those questions.
- `prune_retired_skills` runs after all agents, so keep the new block above it.

(Codex's block is wrapped in `setup_codex_agent`, which also runs the
`codex_questions_without_codex_setup` fallback when codex is absent.)

### 17e. Helper-doc copy-loop tuple

If the new agent ships helper docs (§16), add them to the matching copy
loop in its setup function. That loop is one of three lockstep sites; the sites,
tuples and conditions are listed once, in §21.

### 17f. Agent_type docstring comment

The `assemble_aitasks_instructions()` function has a docstring comment listing valid `agent_type` values:

```bash
# agent_type: claude, codex, opencode (omit for shared-only)
```

Add the new agent to that enumeration so the docstring stays in sync.

### 17g. Framework-paths list (`_ait_framework_paths`)

`_ait_framework_paths()` maintains a `check_paths=(...)` array of
repo-relative paths; it feeds both `commit_framework_files()` (the
auto-stage at the end of `ait setup`) and the dirty-baseline snapshot.
If the new agent has a top-level runtime dotdir (e.g. `.codex/`,
`.opencode/`) or a root-level instructions or config file (e.g.
`AGENTS.md`, `CLAUDE.md`, `opencode.json`), append the corresponding
entries here. The base list is duplicated in
`install.sh::_install_framework_paths()` (see §18e and §22).

## 18. Install staging (`install.sh`)

The top-level `install.sh` is what users run via `curl | bash`. It
unpacks the release tarball, then copies per-agent staging artifacts
into the user's `aitasks/metadata/<agent>_*` slots. `aitask_setup.sh`
(§17) consumes those slots later.

### 18a. `install_<agent>_staging()`

Pulls release-tarball staging dirs (`<agent>_skills/`,
`<agent>_commands/`, …) from `$INSTALL_DIR/` into
`aitasks/metadata/<agent>_*` and removes the originals. Mirror
`install_codex_staging` (or whichever staging function exists for an
agent with comparable structure). Skip clauses for assets the new
agent doesn't ship (e.g., no policies → no `<agent>_policies/`
clause).

### 18b. `install_seed_<agent>_config()`

Copies bundled seed files from `seed/<agent>_*` into
`aitasks/metadata/` (`install_seed_codex_config`,
`install_seed_opencode_config`; Claude's are `install_seed_claude_settings`
and `install_seed_claude_hooks`). At minimum:
`seed/<agent>_instructions.seed.md` →
`aitasks/metadata/<agent>_instructions.seed.md`. Add seed entries
only for asset types the agent actually ships (see §20).

Every config seed must also be listed in the source-tree counterpart,
the pairs list in `aitask_setup.sh::ensure_agent_config_seeds()`;
`tests/test_seed_manifest_drift.sh` fails when the two disagree.

### 18c. Orchestration calls

In the main install flow (`main()`), add invocations for both staging
and seed functions:

```bash
info "Storing <Agent> staging files..."
install_<agent>_staging

info "Storing <Agent> config seeds..."
install_seed_<agent>_config
```

### 18d. Helper-doc copy-loop tuple

If the new agent ships helper docs (§16), add them to the copy loop in
its staging function. That loop is one of three lockstep sites; see §21.

### 18e. Framework-paths list (`_install_framework_paths`)

`_install_framework_paths()` (used by `commit_installed_files()` and
`snapshot_pre_install_dirty`) carries the same base list as
`aitask_setup.sh::_ait_framework_paths()` (§17g); setup's copy
additionally lists `install.sh` and the CI files. `install.sh` runs
stand-alone via `curl|bash` before extraction and cannot source a shared
helper, so the duplication is intentional.
`tests/test_install_upgrade_dirty_baseline.sh` pins the two. If you
change one, change the other.

### 18f. Headless prerender delivery

`install.sh` also stores the release's headless prerender manifest and
syncs the pre-rendered dirs (`ait_headless_store_manifest`,
`sync_codex_headless_prerenders` in `lib/headless_prerenders.sh`), then
runs `refresh_codex_rendered_entries` (`aitask_setup.sh`); setup, from
`setup_codex_agent`, syncs from the already-stored manifest and refreshes
the entries the same way (only `install.sh` stores the manifest). These are Codex-specific today. A new
shared-root agent with headless variants (§1e) needs the equivalent sync
and entry refresh.

## 19. Release packaging (`.github/workflows/release.yml`)

The release workflow assembles the install tarball that `install.sh`
later consumes. For each per-agent staging asset that ends up in
`aitasks/metadata/<agent>_*` (§18a, §18b), a corresponding build step
must populate the matching staging dir at workflow-build time.

### 19a. "Build `<agent>` …" step

Modeled on the codex build step ("Build codex skills directory from
.agents/skills"). For shared-root agents
(those whose `agent_shared_skills_root` returns `true`, i.e. whose
`agent_skill_root` is `.agents/skills`),
the codex step already covers them, so no additional step is needed.

For agents with their own root (current example: opencode, "Build
opencode skills directory from .opencode/skills"): add a dedicated step
that mkdirs the staging dirs and copies from the in-repo runtime tree.

The earlier step "Verify the release input and write the headless
prerender manifest" reads `ait_headless_prerender_dirs()` /
`ait_headless_extra_files()` (§1e), so a new agent's headless dirs are
covered once they are listed there.

### 19b. Helper-doc copy-loop tuple

The helper-doc copy loop inside the agent's build step is one of
three lockstep sites; see §21.

### 19c. Tarball assembly

The "Create release tarball" step lists
all staging dirs that get bundled into
`aitasks-<version>.tar.gz`. If the new agent introduces new
top-level staging dirs (rare, since most agents reuse `codex_skills/` via
the shared-root mechanism), add them to the `tar -czf ...` argument
list.

## 20. Seed assets (`seed/<agent>_*`)

Per-agent seed files ship in the framework repo under `seed/` and are
the source-of-truth defaults for first-run setup. The release tarball
includes `seed/` verbatim; `install.sh::install_seed_<agent>_config`
(§18b) copies them into `aitasks/metadata/`.

### 20a. `seed/<agent>_instructions.seed.md`

The Layer-2 system prompt / instructions block that
the agent's setup function assembles together with the shared Layer-1
content (via `assemble_aitasks_instructions "$project_dir"
"<agent>"`) and writes to `.<agent>/instructions.md`. `AGENTS.md`
receives only the shared Layer-1 content, from
`seed/aitasks_agent_instructions.seed.md` (`update_agentsmd`).

### 20b. `seed/models_<agent>.json`

Per-agent model registry seed consumed by the stats/picker code.
Also referenced in §3 (model registry), §4 (model picker), §5
(stats). The seed is copied into `aitasks/metadata/` during install
if absent. It carries no `usagestats` / `verifiedstats` counters.

### 20c. `seed/<agent>_config.seed.<ext>` *(optional)*

Per-agent config / settings seed, merged by the §17c helpers:
`seed/codex_config.seed.toml`, `seed/opencode_config.seed.json`. Claude's
is `seed/claude_settings.local.json` (stored as
`aitasks/metadata/claude_settings.seed.json`) plus
`seed/claude_settings.hooks.json`. List every config seed in both
`install_seed_<agent>_config` and `ensure_agent_config_seeds()` (§18b).

### 20d. Rules / policy seed *(optional)*

No agent ships a policy *directory*. Codex ships a single rules file,
`seed/codex_rules.default.rules`, merged by `merge_codex_rules` (§17c),
and it is also policy touchpoint 6 (§13).

## 21. Helper-doc copy-loop fan-out (3 sites in lockstep)

Per-agent helper docs (§16) are copied by three independent copy
loops per agent root, which must carry the same file list. Adding a
new agent that ships helper docs requires editing all three of its
set; removing one requires the inverse. This section is the one place
the sites are listed; §17e, §18d and §19b point here.

Shared root (`.agents/skills/codex_tool_mapping.md`):

| Site | Loop |
|------|------|
| `.aitask-scripts/aitask_setup.sh::setup_codex_cli()` | `for doc in codex_tool_mapping.md; do`, which runs only when the stored release headless manifest is genuinely absent (a rejected lookup skips it too); with a manifest, the file ships through `ait_headless_extra_files()` (§1e) |
| `install.sh::install_codex_staging()` | (same tuple) |
| `.github/workflows/release.yml` (codex build step) | (same tuple) |

OpenCode's own root (`.opencode/skills/opencode_tool_mapping.md`,
`opencode_planmode_prereqs.md`):

| Site | Copy |
|------|------|
| `.aitask-scripts/aitask_setup.sh::setup_opencode()` | one `cp` per file |
| `install.sh::install_opencode_staging()` | one `cp` per file |
| `.github/workflows/release.yml` (opencode build step) | one `cp` per file |

Each shared-root loop has a preceding "shared helper docs (codex)"
comment that must be kept in sync with the tuple.

The three sites are intentionally independent: the workflow runs at
build time, the install script runs at install time, and `ait setup`
runs at user-setup time. None can source a shared helper.

## 22. Per-agent runtime dotdir (gitignore-skip / framework-paths)

If the new agent has a top-level runtime directory (e.g., `.codex/`,
`.opencode/`) that should be staged by `ait setup` / `install.sh`
and appear in user repos, two parallel `check_paths` arrays must
include `.<agent>/`:

- `.aitask-scripts/aitask_setup.sh::_ait_framework_paths()` (see §17g).
- `install.sh::_install_framework_paths()` (see §18e).

If the agent also introduces a root-level instructions or config file
(`AGENTS.md`, `CLAUDE.md`, `opencode.json`), add it to the same two
arrays.

Agents that share `.agents/skills/` via the shared-root mechanism
in §1 typically do not need their own dotdir: their rendered
skills live under `.agents/skills/<skill>-<profile>-<agent>-/` and
the `.agents/` entry already covers them. The dotdir convention is
for agents with their own private root (`.claude/`, `.codex/`,
`.opencode/`).

## 23. User-facing documentation & skill-closure files

Adding or retiring an agent touches a layer of prose that the
sections above do not: README/CLAUDE.md, the Hugo website, internal
`aidocs/` reference docs, and skill-closure `.md` files that enumerate
agent names. These do not break the framework if missed, but they
diverge from reality and confuse users. The first sweep (geminicli
removal in t812_4) revealed the pattern; codify it so future
adds/removes are mechanical.

### 23a. Top-level docs

- `README.md`: three current-state mentions of the supported-agent
  set (the tagline, the "Multi-agent support" feature blurb, and the
  Code Agent Skills documentation link). Use the genericization
  rule below.
- `CLAUDE.md`: "Working on Skills / Custom Commands" section. Three
  load-bearing references per agent:
  1. The `The framework also supports …` sentence listing the
     non-Claude agents.
  2. The bulleted dotdir list (`.codex/`, `.opencode/`, …) under
     that sentence: the per-agent stub-surface description.
  3. The `skill_authoring_conventions.md` pointer's agent-tree list
     (`.agents/skills/`, `.opencode/skills/`, `.opencode/commands/`).
     The per-agent surface table itself lives in
     `stub-skill-pattern.md` §3g (§23c), not in CLAUDE.md.
- `CHANGELOG.md`: append a new entry under the next pending release
  recording the add/remove. Do NOT rewrite historical entries.

### 23b. Genericization rule (load-bearing for prose stability)

When the supported-agent set appears in marketing / introductory /
blurb prose (README taglines, website overview / getting-started /
skills-index intros, in-paragraph examples), do not enumerate the
full list. Use the agent-set-agnostic phrasing instead:

- Preferred: `Claude Code and all other supported coding agents`
- Acceptable (when one or two anchors carry editorial weight):
  `Claude Code, Codex, and all other supported coding agents`

The rule exists because every fixed enumeration in prose is a churn
site each time the agent set changes. Marketing-style enumerations have
no normative value: the agent set IS the documentation only when each agent
contributes an agent-specific code path / instruction.

Apply the literal-enumeration rule (NOT the genericization rule) where
the list IS the documentation:

- CLI mapping tables (`website/content/docs/commands/codeagent.md`'s
  Agent / CLI Binary / Model Flag table).
- Per-agent install instructions
  (`website/content/docs/installation/windows-wsl.md`'s `npm install`
  block).
- Per-agent known-issue sections
  (`website/content/docs/installation/known-issues.md`'s `## <Agent>`
  H2 sections).
- Add-model support tables
  (`website/content/docs/skills/aitask-add-model.md`).
- Wrapper-tree audit tables
  (`website/content/docs/development/skills/aitask-audit-wrappers.md`).
- Settings-TUI value enumerations
  (`website/content/docs/tuis/settings/*.md`).
- Skill-closure model-self-detection lists (see §23d).
- Touchpoint and stub-surface tables in `aidocs/`.

### 23c. Internal `aidocs/` reference docs

These describe the current state of the codebase; outdated entries
mislead readers and the dep-walker. Audit per-agent rows on every
add/remove:

| File | Surface | Edit on add/remove |
|---|---|---|
| `aidocs/framework/aitasks_extension_points.md` | Helper-script whitelist touchpoint table and the `N-touchpoint` count in the prose sentence below it | Add/remove per-agent rows and update the count in the same edit; renumber only by leaving retired slots vacant (numbering is stable, so the highest ID is not the count). |
| `aidocs/framework/model_reference_locations.md` | Inventory tables (model registry, supported agents) | Add/remove rows for `aitasks/metadata/models_<agent>.json` and the seed mirror. |
| `aidocs/framework/stub-skill-pattern.md` | §3g per-agent surface table, §3b/§3d stub-form subsections, the §3f "one stub per (skill, agent surface)" count, the dep-walker reference-resolution roots list | Add/remove a row, a subsection, and the bare agent-root reference (`.<agent>` literal). |
| `aidocs/issue_type_vocabulary_duplication.md` | "agent-identification only" seed file list | Add/remove the `seed/<agent>_instructions.seed.md` entry. |
| `aidocs/framework/monitor_idle_and_prompt_detection.md`, `aidocs/framework/shadow_agent.md` | Per-agent prompt patterns, readiness and shadow behaviour (§7, §7b) | Add/remove the agent's measured patterns and notes. |

### 23d. Skill-closure `.md` files (Claude-Code source, fan-out via rerender)

Procedure files inside `.claude/skills/` closures that hardcode the
agent enumeration must be edited at the source
(`.claude/skills/<skill>/`). For a skill rendered per profile (one with a
`SKILL.md.j2`, or a closure skill such as `task-workflow` that a templated
skill reaches), then refresh every profile via
`./.aitask-scripts/aitask_skill_rerender.sh <profile>`. The rerender
fan-out applies the change to every per-profile, per-agent rendered
variant (`<.claude|.opencode|.agents>/skills/<skill>-<profile>-[<agent>-]/`).

Current sites (canonical list; after a removal, grep for the retired
agent's names to confirm none remain, see §23g):

- `.claude/skills/task-workflow/model-self-detection.md`: the
  "MUST be one of these exact strings" agent-identifier list.
- `.claude/skills/task-workflow/satisfaction-feedback.md`: same shape
  (Step 2 self-detection fallback).
- `.claude/skills/task-workflow/plan-externalization.md`: the
  "Other supported coding agents (OpenCode, Codex CLI, …) do not have an
  internal plan-mode file" enumeration.
- `.claude/skills/aitask-add-model/SKILL.md`: `--agent` validation
  list and the agent-options AskUserQuestion.
- `.claude/skills/aitask-refresh-code-models/SKILL.md`: agent
  filename pattern example, the git-add command line listing each
  `models_<agent>.json`, the research-URL bullets, and the model-
  naming-convention examples.
- `.claude/skills/aitask-audit-wrappers/SKILL.md`: wrapper-tree
  enumeration, helper-whitelist touchpoint table, and the per-phase
  apply commands.
- `.claude/skills/aitask-shadow/approval-advice.md`: the per-agent
  adapter table; `aitask-shadow/plan-challenge.md` and
  `aitask-shadow/concern-format.md`: `{% if agent == "opencode" %}`
  branches and OpenCode-specific rules.
- `.claude/skills/aitask-refresh-code-models/supersession-lineages.md`:
  per-agent lineage rules; add the new agent's candidate rule to step 1
  (§3a).
- `.claude/skills/aitask-learn-skill/generate.md`: per-agent tree
  detection.
- `.claude/skills/aitask-gate-template/SKILL.md`: the
  `for tree in agents opencode-skill opencode-command` loop.
- `.claude/skills/aitask-docs-review/SKILL.md`: per-agent enumeration.

`aitask-add-model`, `aitask-refresh-code-models` and
`aitask-audit-wrappers` are non-templated: they need only the source
edit, because their `.agents` / `.opencode` wrappers read
`.claude/skills/<skill>/SKILL.md` directly (the rerender loop skips dirs
with no authoring template).

**Fan-out rule:** one source edit × 3 profiles × N agents = up to
`3 × N` closure refreshes per source edit (e.g., 9 for the current
claude/codex/opencode set). Always invoke the rerender driver;
never hand-edit a rendered `*-/` directory.

### 23e. Golden snapshots — closure-edit trigger

Per `aidocs/framework/skill_authoring_conventions.md` and the CLAUDE.md
"Regenerate goldens after any `.md.j2` or closure edit" rule, any
edit to a closure `.md` file requires regenerating its goldens in
the same commit. For each affected procedure listed in
`WRAPPED_FILES_VARYING` (regenerate all three profiles) or
`WRAPPED_FILES_INVARIANT` (regenerate `-default` only) of
`tests/test_skill_render_task_workflow.sh`:

```bash
PYTHON="$(source .aitask-scripts/lib/python_resolve.sh && require_ait_python)"
for profile in default fast remote; do
  "$PYTHON" .aitask-scripts/lib/skill_template.py \
    .claude/skills/task-workflow/<procedure>.md \
    aitasks/metadata/profiles/$profile.yaml claude \
    > tests/golden/procs/task-workflow/<procedure>-$profile.md
done
```

Confirm with `bash tests/test_skill_render_task_workflow.sh`. Its Test 0
also fails on a missing or orphaned golden, so do not generate goldens
for procedures outside those two lists (of the §23d `task-workflow`
files, only `satisfaction-feedback.md` is listed).

Goldens for other skills live under `tests/golden/skills/<skill>/` and
`tests/golden/procs/<skill>/` (e.g. `aitask-brainstorm-discuss`,
`aitask-qa`, `aitask-shadow`). Some are per agent (e.g.
`tests/golden/procs/aitask-shadow/*-opencode.md`), so a new agent that
gets its own `{% if agent %}` branch needs its own goldens there.

### 23f. Website docs sweep

The Hugo source tree under `website/content/docs/` carries the
largest single surface of agent enumerations. The current canonical
file set is:

- **Blurb / tagline prose** (genericize per §23b):
  `overview.md`, `getting-started.md`, `skills/_index.md` (its intro;
  the per-agent wrapper-dir list in the same page is normative),
  `concepts/agent-attribution.md`,
  `concepts/verified-scores.md`,
  `skills/aitask-pick/commit-attribution.md`,
  `skills/aitask-refresh-code-models.md`.
- **Normative enumerations** (keep literal, add/remove a row per agent):
  `commands/codeagent.md`, `commands/setup-install.md` (per-agent
  setup, hooks, Codex command rules), `installation/_index.md` (the
  "Optional: <Agent> support" sections), `installation/known-issues.md`,
  `installation/updating-model-lists.md`,
  `installation/windows-wsl.md`,
  `skills/aitask-add-model.md`, `skills/aitask-docs-review.md`,
  `development/skills/aitask-audit-wrappers.md`,
  `development/skill-templating.md` (per-agent stub / rendered table),
  `development/framework-session.md`,
  `workflows/freeze-and-restore-agents.md`,
  `tuis/minimonitor/reference.md`, `tuis/sitrep/reference.md`,
  `tuis/settings/_index.md`, `tuis/settings/reference.md`.

After any add/remove, build the site and run the internal-link check
(`hugo build` does not fail a hand-written relative path or a dead
`#fragment`):

```bash
cd website && hugo build --gc --minify && python3 check_links.py --build
```

### 23g. Final grep sanity check

```bash
grep -rn '<old-agent>\|<old-agent-display-name>' \
  --include='*.md' --include='*.j2' --include='*.toml' \
  --include='*.json' . \
  | grep -v -E '^./(aitasks|aiplans)/archived/' \
  | grep -v '^./.claude/projects/'
```

Acceptable post-removal residue:
- `CHANGELOG.md` / `CHANGELOG_HUMANIZED.md` historical entries.
- Dated blog posts under `website/content/blog/`.
- `aidocs/codeagents/<old-agent>_to_<new-agent>.md` migration guides
  retained for follow-up tasks.
- Model ids of other providers that contain the vendor name (e.g.
  `opencode_gemini_*` in `models_opencode.json`,
  `lib/model_supersessions.json`, test fixtures).
- `seed/reviewguides/*/` / `aireviewguides/*/` `source_url:`
  provenance citations (NOT current-state framework prose).
- The new CHANGELOG entry recording the add/remove itself.

If the grep flags anything outside this list, the sweep is incomplete.

---

## 24. Runtime coupling: re-auditing after an agent CLI upgrade

Sections 1–23 are a registration checklist: where an agent's name,
paths and assets must be listed. This section is the complementary
behaviour checklist: the sites that depend on how an agent's CLI
actually behaves (its flags, its TUI rendering, its config and storage
formats). A new major version of an existing agent's CLI can break
these without any change to the framework's agent lists, so walk them
whenever a supported agent's CLI changes its major version or its TUI.
(Worked example: the OpenCode 2.x audit, t2498.)

| Behaviour | Sites | Section |
|---|---|---|
| Launch argv (flags, prompt passing, model selection) | `get_cli_binary` / `get_model_flag` (`lib/agent_string.sh`), `build_invoke_command` (`aitask_codeagent.sh`), the per-agent `case` in `aitask_skillrun.sh`, headless invocations of the pre-rendered variants | §2a, §6c, §6d, §1e |
| Resume support | the `raw` / `batch-review` arm's `--resume-session` handling, `lib/agent_restore.py` | §6c |
| Model discovery and id format | `aitask_opencode_models.sh`, which picks its discovery command from the `opencode --version` major: on 2.x `opencode api model.list --param location[directory]=$PWD` (the server's model list, an API surface OpenCode marks experimental; `cli_id` = `providerID/id`, never `modelID`), on 1.x `opencode models --verbose`. Both feed one record shape and one name rule, and an empty discovery is refused. Re-probe the command and the `id` field on each major; the `cli_id` shapes keyed by `lib/stats_data.py`, the suffix match in `aitask_resolve_detected_agent.sh`, `lib/model_supersession.py` (the line and variant split of model names) | §2c, §3, §3a, §5 |
| Config, permission and rules formats | the seeds (§20c, §20d), the setup merge helpers (§17c), and the touchpoint readers in `lib/allowlist_effective.py` (§13); a format change must keep reader and writer in step | §13, §17c, §20 |
| Skill, command and instruction discovery | the agent's skill / command roots (§1, §16) and how `.<agent>/instructions.md` is loaded (§17b, §20a); verify inside a live session, not only by listing files | §1, §16, §17b |
| TUI rendering | prompt patterns (§7) and readiness / composer geometry (§7b). Re-measure them from live captures: a stale working-indicator pattern makes a busy agent read as at rest, the fail-open direction for Enter injection | §7, §7b |
| Process identity | `AGENT_KEYS` (binary basename) in `lib/agent_keys.py`, `_ARGV0_AGENT_KIND` in `lib/agent_sessions.py`; check that any helper process the CLI now spawns (e.g. a background server) is not classified as an agent pane | §2b, §7 |
| Install detection | `_is_agent_installed` (`command -v`) cannot tell versions apart, and two installs can shadow each other on `PATH`; any version-dependent argv must probe the binary that will actually run | §17a |
| Runtime dotdir dependencies | e.g. `.opencode/package.json` pinning a plugin SDK version | §22 |

Probe safely: run the new CLI under a throwaway `HOME` / `XDG_*`
sandbox and in its most isolated mode, and do not submit prompts unless a
model call is intended. A CLI may start a per-user background service or
migrate shared on-disk state (as OpenCode 2.x does with its session
database) even from a help or version call.
