---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: []
issue_type: feature
status: Done
labels: [codeagent, models]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_5
created_at: 2026-12-22 07:50
updated_at: 2026-12-22 10:24
completed_at: 2026-12-22 10:24
archival_id: arc_51e668561ecfab01
---

## Goal

Add support for the new Claude Code models **Opus 5.6** (`claude-opus-5-6`) and
**Sonnet 5.6** (`claude-sonnet-5-6`), and make them the framework defaults in
place of `opus5_5` / `sonnet5_5`. This follows the same pattern as the Opus 5.5
bump (t1865) and the Sonnet 5.5 bump (t1886).

## Mechanism: use the existing tooling

All registry, config and fallback writes go through the `aitask-add-model`
skill / `.aitask-scripts/aitask_add_model.sh` (run `--dry-run` first). Do not
hand-edit the JSON registries. The full inventory of model references and the
add/promote contract is in `aidocs/framework/model_reference_locations.md`.

## Scope

### 1. Register four entries (`claudecode`)

| name | cli_id |
|---|---|
| `opus5_6` | `claude-opus-5-6` |
| `opus5_6_1m` | `claude-opus-5-6[1m]` |
| `sonnet5_6` | `claude-sonnet-5-6` |
| `sonnet5_6_1m` | `claude-sonnet-5-6[1m]` |

- Writes `aitasks/metadata/models_claudecode.json` and `seed/models_claudecode.json`.
- The `_1m` entries are the **same model** spelled with `[1m]`. They exist only so
  that self-detection resolves a `[1m]` session id to a registered entry instead
  of the `unregistered_*` fallback. Their notes must not present them as a
  different model, following the existing `opus5_5_1m` / `sonnet5_5_1m` notes.
- Take the notes text (context window, output limit, thinking) from the official
  Claude model docs. Do not copy it from the 5.5 entries without checking.
- Leave the predecessor models registered. Usage and verified counters live on
  the `aitask-stats` branch, keyed by name, so nothing migrates.

### 2. Promote to default

- Every operation in `aitasks/metadata/codeagent_config.json` and
  `seed/codeagent_config.json` that is now on `claudecode/opus5_5` moves to
  `claudecode/opus5_6`. Every one on `claudecode/sonnet5_5` moves to
  `claudecode/sonnet5_6`. Re-enumerate the operations from the live file at
  implementation time. Note that the seed and metadata files list different
  operations (the seed has no brainstorm ops). `shadow` / `discuss` stay on codex.
- Hardcoded fallback: `DEFAULT_AGENT_STRING` in `.aitask-scripts/lib/agent_string.sh`
  becomes `claudecode/opus5_6`. Update the matching "4. Hardcoded default" help
  line in `.aitask-scripts/aitask_codeagent.sh` too. Both are patched by
  `aitask_add_model.sh promote-default-agent-string`.

### 3. Replacement records (`.aitask-scripts/lib/model_supersessions.json`)

Record `opus5_5 → opus5_6`, `opus5_5_1m → opus5_6_1m`, `sonnet5_5 → sonnet5_6`
and `sonnet5_5_1m → sonnet5_6_1m`, so that `ait upgrade` /
`ait codeagent check-superseded` offers the switch to existing projects. Check
that the helper records the edges from a promotion and the `_1m` lineage the
way t1865/t1886 did. Add any missing `_1m` edge with `--supersedes`.

### 4. Leftover hardcoded references and docs

- `.aitask-scripts/lib/roadmap_run.py` hardcodes `claudecode/opus5_5` twice (the
  `run()` keyword default, ~line 280, and the `--agent-string` argparse default,
  ~line 562). Bump both, or better, derive them from the shared default so the
  next bump does not miss them.
- `website/content/docs/commands/codeagent.md`: the defaults table, the resolve
  example output, the "Hardcoded default" line and the example config JSON.
- `website/content/docs/tuis/codebrowser/how-to.md`: the QA default sentence.
- `aidocs/codeagents/claudecode_tools.md`: the `**Model:**` line, if it tracks
  the current pick default.
- Look at the other `opus5_5` examples in the docs (`tuis/syncer/_index.md`,
  `tuis/settings/_index.md`, `skills/aitask-pickweb.md`, the supersession example
  in `codeagent.md`) and decide case by case whether each is an example or a
  claim about the current default.
- Run `python3 check_links.py --build` in `website/` after the doc edits.

### 5. Tests

- Tests that depend on defaults must read the expected value from the config
  (the t1318 sentinel idiom, `tests/lib/codeagent_defaults.sh`), never hardcode a
  model name. Where a model name is still hardcoded and goes red on this
  promotion, switch the test to read it from the config. Do not just bump the
  name.
- Add resolution coverage for the new cli_ids, including the `[1m]` forms, in
  `tests/test_resolve_detected_agent.sh` (verbatim `[1m]` handling).
- Run at least `tests/test_codeagent.sh`, `tests/test_resolve_detected_agent.sh`,
  `tests/test_model_supersession.py`, `tests/test_install_superseded_models.sh`
  and `tests/test_settings_superseded_models.py`.

## Out of scope

- OpenCode (`models_opencode.json`): its Claude entries (`opencode/claude-opus-5-5`,
  ...) come from provider discovery via `aitask_opencode_models.sh` /
  `aitask-refresh-code-models`, not from this flow.
- Haiku 5.5 and Fable 5.2 stay as they are, since neither has a new version.
- Display labels: `format_claude_model_label` already strips `[1m]`. Do not add
  any "(1M)" distinction (see t1918).

## Commit shape

Follow the add-model commit strategy. Metadata files are committed through
`./ait git` / `aitask_task_commit.sh` with named paths. Seed and source files
use plain `git` with explicit pathspecs. The commit message must state the
seed behaviour change, as t1886's did.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-22T06:16:49Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-22T06:53:05Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-22T07:35:33Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-22T08:24:06Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:ba4a2ec60e9ec7e8

> **✅ gate:risk_evaluated** run=2026-12-22T08:24:06Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2598/risk_evaluated_2026-12-22T08:24:06Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-22T08:24:52Z status=pass attempt=1 type=human
>
> Note: archival:arc_51e668561ecfab01
