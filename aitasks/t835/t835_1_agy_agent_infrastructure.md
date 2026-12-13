---
priority: medium
effort: high
depends: [2499]
issue_type: feature
status: Ready
labels: [codeagent]
premise_baseline: a546474b2f14d863318d9d0ca92e6c16807bdd34 @ 2026-12-12 18:45
created_at: 2026-05-28 12:17
updated_at: 2026-12-12 18:45
---

## Context

Inverse counterpart of t812_1. Adds `agy` (Antigravity CLI) to every
"agent identity" surface: the registries, the dispatch and launch
helpers, the model picker, stats, the settings TUI and the add-model
whitelist. Mirrors the **codex** branch at each touchpoint.

**Premise refreshed 2026-12-12 against agy 1.5.29. Read
`aidocs/codeagents/agy_cli.md` (§1 launch, §2 identity) before
planning.** The May plan (`p835_1`, verified on agy 1.0.2) was removed:
its central decisions (no model flag, a `none` model-flag sentinel, a
cli_id derived from the settings label with the effort suffix
stripped) are wrong for current agy. Plan from scratch.

The runtime-coupling sites (sessions and resume, freeze, permission
readers, shadow approval, monitor and review-loop patterns, questions
owner) are **not** in this child: they are t835_8.

Depends on t2499: take the touchpoint inventory and line numbers from
the refreshed `aidocs/framework/adding_a_new_codeagent.md` (§§2–10),
not from the May-era list below.

## Decisions to make (with measured inputs)

1. **Model flag.** `get_model_flag agy` → `--model` (`get_cli_binary`
   → `agy`). `--effort` is a separate flag; the slugs `agy models`
   lists already carry an effort suffix (`gemini-4-hydrogen-high`), and
   a base name without effort picks the model's default effort.
   Recommended: **`cli_id` = the agy slug, effort included, one
   `models_agy.json` entry per slug**, so `--model <cli_id>` alone
   reproduces the launch and `--effort` stays unused. Check that
   `name` derivation (`slugify_key`) and the stats display handle the
   slugs.
2. **Launch argv.** Measure how an interactive launch takes its initial
   prompt: `-i` / `--prompt-interactive "<prompt>"` is documented; check
   whether a bare positional prompt also works. Headless operations use
   `-p`. Decide the `--mode` an ait launch passes, together with t835_3's
   permission decision.
3. **Model self-detection** (absorbs the old t835_1 fold, from t345).
   Measured: the model is in no env var, not in
   `ANTIGRAVITY_SOURCE_METADATA`, and not in the `-p` JSON result.
   Surfaces, in order:
   a. `AITASK_AGENT_STRING` (set by `aitask_codeagent.sh` on every ait
      launch) — authoritative, as for the other agents.
   b. For sessions the user started: the label in
      `~/.gemini/antigravity-cli/settings.json` `.model` (e.g.
      `Gemini 4 Hydrogen (High)`), mapped to a slug through
      `agy models` (`slug<TAB>label`). It can be stale or name a model no
      longer listed; that resolves to the usual
      `AGENT_STRING_FALLBACK:` path. Same "configured default, not the
      runtime model" limitation as codex's `~/.codex/config.toml`.
   Agent identification: `ANTIGRAVITY_AGENT=1` is set in every agy shell.
   Update the agent list in `model-self-detection.md` (claudecode / codex
   / opencode today).
4. **Co-author label:** `Antigravity` (consistent with `Claude Code`,
   `Codex`, `OpenCode`).

## Touchpoints (May-era list — re-derive from the t2499 doc)

- `.aitask-scripts/lib/agent_string.sh` — `SUPPORTED_AGENTS`,
  `get_cli_binary()`, `get_model_flag()`.
- `.aitask-scripts/lib/agent_keys.py` — `AGENT_KEYS`; `lib/config_utils.py`
  model-file map (both newer than this list's first draft).
- `.aitask-scripts/aitask_resolve_detected_agent.sh`,
  `aitask_verified_update.sh`, `aitask_usage_update.sh`,
  `aitask_add_model.sh` — `SUPPORTED_AGENTS` arrays and help text.
- `.aitask-scripts/aitask_codeagent.sh` — co-author name/email,
  `build_invoke_command`, help examples.
- `.aitask-scripts/lib/agent_model_picker.py` — `MODEL_FILES`, `_MODES`
  (and the mode-count wording).
- `.aitask-scripts/lib/stats_data.py` — `AGENT_DISPLAY_NAMES` and the
  agent tuples.
- `.aitask-scripts/settings/settings_app.py` — `MODEL_FILES`,
  `CONFIG_FILE_DESCRIPTIONS`, the pickrem rerender loop and `root_map`,
  the `× N agents` string.
- `.aitask-scripts/aitask_review_detect_env.sh`.
- `aitasks/metadata/models_agy.json` — NEW. Seed it from `agy models` (real
  slugs), not with a placeholder; t835_5 then only refreshes it.
- `.claude/skills/task-workflow/model-self-detection.md` — agy branch.
  It is a closure source: rerender and regenerate goldens.
- `monitor/prompt_patterns.py` gets only an empty `"agy": []` entry
  here; the real patterns are t835_8.

Carried-over finding from the May verification (re-check): settings'
`_pickrem_rendered_paths` globbed `<root>/aitask-pickrem-remote-`
without the agent suffix t834 introduced, so it matched nothing for
codex.

## Verification Steps

- `bash tests/test_agent_string.sh tests/test_codeagent*.sh tests/test_resolve_detected_agent.sh`.
- `./.aitask-scripts/aitask_codeagent.sh list-agents` shows agy.
- `./.aitask-scripts/aitask_codeagent.sh --dry-run invoke …` for agy
  prints `agy --model <slug> …` (whatever argv shape step 2 settles).
- `./.aitask-scripts/aitask_resolve_detected_agent.sh --agent agy --cli-id <slug>`
  returns `AGENT_STRING:agy/<name>`. A label-only input maps
  through the `agy models` table (or falls back as designed).
- `ait settings`: the agy model tab lists the real catalogue.
- `grep -rn geminicli .aitask-scripts/` shows nothing new.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t835** id=2026-12-13T07:02:55Z.c4ee3d8cdadf2fb841aee1b4 from=t835 at=2026-12-13T07:02:55Z base=1910a13d289548f97448c91d16fae0024c80fecd base_branch=main dirty=yes host=omg16
>
> | Model supersession (lineage) is a touchpoint t835_1 does not list yet. When agy model names are decided, also decide agy's supersession tokenisation in .aitask-scripts/lib/model_supersession.py.
> | 
> | Measured on the current code (2026-12-13, HEAD 1910a13d2) with hypothetical agy-style names:
> | - Default (non-STRICT) rule: claude_opus_5_5_high -> line "claude", variant ""; claude_sonnet_5_5_low -> "claude", "". So an opus->sonnet or a high->low edge would pass the same-line check.
> | - STRICT_AGENTS rule (_split_prefixed): claude_opus_5_5_high -> ("claude_opus", "high"); gemini_4_hydrogen_high -> ("gemini", "hydrogen_high"). Line and effort tier then both have to match.
> | 
> | agy's catalogue (`agy models`) spans several vendors and carries effort in the slug, so adding "agy" to STRICT_AGENTS looks right. Things to check when you decide:
> | - Gemini codenames end up inside the variant ("hydrogen_high"), so a codename change between versions would need `variant_change`.
> | - aitask_add_model.sh record-supersession / validate_agent must accept agy (§10 of adding_a_new_codeagent.md).
> | - .claude/skills/aitask-refresh-code-models/supersession-lineages.md needs an agy row.
> | - Seed invariant: seed/codeagent_config.json must not default to a superseded agy model.
> | 
> | Advisory only. A separate task covers documenting the mechanism in the add-a-code-agent guide.

> **✉ note:t2505** id=2026-12-13T10:31:07Z.3b68c306815c69f89681b3e4 from=t2505 from_verified=yes at=2026-12-13T10:31:07Z base=50ac2fa61e2ffc4319269ce80ef30be03c4dedf6 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2505 (documentation only, committed as cb8bffa40): `aidocs/framework/adding_a_new_codeagent.md` now has §3a "Model supersession registry", which covers the supersession decision agy still has to make.
> | 
> | - Line/variant split (`STRICT_AGENTS` membership): §3a "Deciding how the agent's model names split into lines" gives the two rules, a measured split table and a copy-paste naming check (`family()`/`variant()` over old/new pairs under both rules). The strict rule (`_split_prefixed`) assumes a provider prefix, and on unprefixed names its result depends on token shape. Measured against the table as of cb8bffa40: under the strict rule, 4 of the 14 claudecode edges and 7 of the 12 codex edges would read as a change of line or variant. So decide agy's membership by running the check on agy's real predecessor pairs and on pairs that must stay forbidden, not by name shape. Example names such as `gemini_4_hydrogen_high` and `gemini_3_pro_256k` split as `gemini`/`hydrogen_high` and `gemini`/`pro` under strict. Neither rule keeps a digit-bearing token, so `gemini_3_pro_256k` and `gemini_3_pro_1m` are indistinguishable.
> | - Touchpoints if agy is CLI-discovered: `record-supersession` calls `validate_agent --allow-opencode`, and that carve-out matches the literal `opencode`, so it would need widening (§3a table, §10). `agents.agy` in `lib/model_supersessions.json` needs no seeding. The offer path (install.sh, `ait codeagent check-superseded`, settings TUI) needs nothing per agent.
> | - Recorder vs contract (as of cb8bffa40): a non-strict agent's cross-line edge is recorded with only `WARN:family` but fails `test_every_edge_meets_the_contract`. Follow-up t2509 is open for that disagreement.
> | 
> | This is context for your own planning, not an instruction.
