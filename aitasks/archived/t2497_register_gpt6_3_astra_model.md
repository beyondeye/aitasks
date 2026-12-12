---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: feature
status: Done
labels: [codeagent, models, codex]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_5
created_at: 2026-12-12 18:11
updated_at: 2026-12-12 22:10
completed_at: 2026-12-12 22:10
---

## Goal

Register OpenAI's GPT-6.3 Astra in the aitasks Codex model registry, and record
it as the successor of GPT-6.2 Astra so `ait upgrade` offers it to projects
that still use the older model.

## Evidence (checked 2026-12-12)

- codex-cli 0.177.1, `~/.codex/models_cache.json` (refreshed 2026-12-12):
  - `gpt-6.3-astra`: "Our most capable and intuitive model."
  - `gpt-6.2-astra`: now "Previous generation model for complex coding and professional work."
- `opencode models` lists **no** GPT-6.3 variant yet. Only `openai/gpt-6.2-{sol,astra}{,-fast,-ultrafast}`
  and `opencode/gpt-6.2-{sol,astra}` exist. This task therefore covers **Codex only**.
  Re-run `opencode models | grep gpt-6.3` at implementation time. If 6.3 Astra
  variants have appeared by then, ask the user whether to include an OpenCode
  refresh in this task, as in t2333 step 5–6.

## Precedent

t2333 (commit c443f811e, plan `aiplans/archived/p2333_register_gpt6_2_sol_and_astra_models.md`)
registered GPT-6.2 Sol/Astra through the existing helpers. Follow the same
mechanics. Write no JSON by hand except a notes-field tweak.

## Steps

1. **Add the model** (writes `seed/models_codex.json` and `aitasks/metadata/models_codex.json`;
   a dry run was confirmed during exploration):
   ```bash
   ./.aitask-scripts/aitask_add_model.sh add-json --agent codex --name gpt6_3_astra \
     --cli-id gpt-6.3-astra \
     --notes "Frontier-intelligence GPT-6.3 model for the most demanding work, successor to GPT-6.2 Astra"
   ```
2. **Record the supersession** `gpt6_2_astra → gpt6_3_astra` in
   `.aitask-scripts/lib/model_supersessions.json`:
   ```bash
   ./.aitask-scripts/aitask_add_model.sh record-supersession --agent codex --old gpt6_2_astra --new gpt6_3_astra
   ```
   Do a `--dry-run` first. Decide in planning whether the existing `gpt6_astra → gpt6_2_astra`
   edge should stay as is (a chain) or be repointed. Check how
   `ait upgrade` / the supersession resolver follows chains before deciding.
3. **Optional note tweak:** `gpt6_2_astra` notes read "Frontier-intelligence GPT-6.2 model …".
   That wording is fine for a predecessor, so leave it unless planning finds a reason to change it.
   If it is changed, use a targeted `jq` edit in both codex JSON files, then check `git diff`.
4. **No default promotion.** No op default in `seed/codeagent_config.json` or
   `aitasks/metadata/codeagent_config.json` uses an Astra model, so no `promote-config`,
   no `website/content/docs/commands/codeagent.md` table change and no `tests/lib/codeagent_defaults.sh`
   change are needed. If the user wants an op promoted to Astra, that is a separate decision.
5. **Starfield suppression check.** The Astra family animates a Braille "starfield" around the idle
   Codex input box. `.aitask-scripts/lib/agent_string.sh` (`CODEX_TUI_OVERRIDES`) switches it off
   for every Codex launch, and `website/content/docs/installation/known-issues.md` documents this.
   Confirm on codex-cli 0.177.1 with `gpt-6.3-astra` that the idle pane shows no Braille dots
   (`ait monitor` / minimonitor must still see it go idle). If the override keys changed in 0.177,
   fix that in a follow-up task and do not widen this one.

## Verification

- `bash tests/test_add_model.sh`, `bash tests/test_codeagent.sh`,
  `bash tests/test_install_superseded_models.sh`.
- Python: `test_model_supersession.py`, `test_settings_superseded_models.py`, run through
  `bash tests/run_all_python_tests.sh --test-dir <scratch dir holding them>` or `python3 -m pytest`.
  Read only the final verdict line.
- `./.aitask-scripts/aitask_codeagent.sh --agent-string codex/gpt6_3_astra --dry-run …` resolves
  without error.
- Seed/metadata parity: the sorted `.models[].name` sets of `seed/models_codex.json` and
  `aitasks/metadata/models_codex.json` are identical. The supersessions JSON parses, and the new edge's
  target is registered.
- Do **not** run `tests/test_codex_model_detect.sh` as a regression test. It is a live, billed probe
  (one `codex exec` per registered model). A single targeted ground-truth call against
  `gpt-6.3-astra` is enough to confirm the model answers.

## Commits

- Code: `feature: Register GPT-6.3 Astra Codex model (tNN)` naming exactly
  `seed/models_codex.json` and `.aitask-scripts/lib/model_supersessions.json`.
- Task data: `./.aitask-scripts/aitask_task_commit.sh -m "ait: Register GPT-6.3 Astra in project metadata (tNN)" aitasks/metadata/models_codex.json`.
- The worktree holds unrelated changes from other sessions (`.codex/config.toml`, `CLAUDE.md`,
  `.mark`). Never commit those.

## Follow-up to suggest

An OpenCode registration of the GPT-6.3 Astra variants once `opencode models` lists them
(full `aitask_opencode_models.sh --sync-seed` plus within-variant supersession edges, as in t2333).

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-12T16:45:41Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-12T16:56:29Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-12T20:10:04Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:bb06c3ed29ec4dec

> **✅ gate:risk_evaluated** run=2026-12-12T20:10:04Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2497/risk_evaluated_2026-12-12T20:10:04Z-risk_evaluated-a1.log`
