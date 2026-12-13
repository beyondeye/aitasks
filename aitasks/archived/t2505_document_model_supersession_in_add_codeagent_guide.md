---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: documentation
status: Done
labels: [codeagent, documentation, models]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_5
created_at: 2026-12-13 09:03
updated_at: 2026-12-13 12:31
completed_at: 2026-12-13 12:31
---

## Goal

Give `aidocs/framework/adding_a_new_codeagent.md` a proper section on the model supersession registry: what it is, how it works, and what a new agent has to decide and change for it. Today the guide only mentions it in passing, so someone adding an agent cannot tell from the guide that they have a naming decision to make.

## What the guide says today (HEAD 1910a13d2)

- §3 (model registry): one bullet listing `lib/model_supersessions.json` / `lib/model_supersession.py` among the files that read the registry. It notes that `promote-config` and `record-supersession` write to them, and says to add the agent to `STRICT_AGENTS` if its ids are provider-qualified.
- §10 (`aitask add-model`): the `validate_agent --allow-opencode` special case that lets `record-supersession` record lineage for a CLI-discovered agent.
- The skill-file list names `.claude/skills/aitask-refresh-code-models/supersession-lineages.md` ("per-agent lineage rules") without saying what to change in it.
- The removal-sweep residue list names `lib/model_supersessions.json`.

## What is missing

1. **What the mechanism is for.** An edge `old -> new` (e.g. `gpt_5_5_sol -> gpt_5_6_sol`) makes `ait upgrade` and the settings TUI offer the successor to every operation still using the old model. Edges are global per agent and never cross agents. Chains are followed to the furthest successor the project has registered and that is not `status: unavailable`; a cycle gets no offer. `_1m` variants get matching edges (`sibling_eligibility`). The source of truth is the module docstring of `.aitask-scripts/lib/model_supersession.py`: summarise it and link to it, don't copy it.
2. **The seed invariant.** `seed/codeagent_config.json` must never default to a model that has a successor. Say which test enforces it and how `promote-config` keeps it true.
3. **The naming decision for a new agent.** An edge must stay within one model line (`family()`), and for `STRICT_AGENTS` the variant must match too (`variant()`, overridable only with a recorded `variant_change`). Without `STRICT_AGENTS`, the line is just the name's leading letters and the tier/effort suffix is ignored. Measured with hypothetical agy names:
   - default rule: `claude_opus_5_5_high` -> line `claude`, variant `""`, so opus->sonnet and high->low edges would pass;
   - `STRICT_AGENTS` rule: `claude_opus_5_5_high` -> (`claude_opus`, `high`); `gemini_4_hydrogen_high` -> (`gemini`, `hydrogen_high`).

   The guide should tell the author to choose deliberately, by running `family`/`variant` on the new agent's real model names. Multi-vendor catalogues and names carrying an effort/tier suffix point to `STRICT_AGENTS`.
4. **Every touchpoint for a new agent:**
   - `STRICT_AGENTS`;
   - the `agents.<new>` table in `lib/model_supersessions.json` (does it need seeding, or is it created by the first `record-supersession`?);
   - `aitask_add_model.sh` `validate_agent` / `record-supersession`, for both a manually registered agent and a CLI-discovered one;
   - the per-agent rule row in `supersession-lineages.md`;
   - the supersession tests (`tests/test_model_supersession.py`, `tests/test_add_model.sh`, `tests/test_install_superseded_models.sh`, `tests/test_settings_superseded_models.py`) and any per-agent fixtures they hold;
   - `edge_contract_problems` for the shipped table.

   Check each against the code rather than this list.
5. **Model-id shape changes on an existing agent** (cross-reference §24, runtime coupling): when a CLI changes its id format (e.g. OpenCode 2.x `provider/model#variant`, tracked in t2498), check the lineage tokenisation as well as the registry.

## Scope

Documentation only, in `aidocs/framework/adding_a_new_codeagent.md`. Add a dedicated section and turn the §3 bullet into a pointer to it. Also check whether the website page `website/content/docs/development/adding-a-new-code-agent.md` should mention it; if you edit it, run `check_links.py`. No code changes. If you find a code defect, create a follow-up task.

## Related

- t835_1 (agy agent infrastructure) has a note about deciding agy's `STRICT_AGENTS` membership. The guide section should let a future agent author make that same decision without being told.
- t2498 (OpenCode 2.x) already lists `lib/model_supersession.py` among the files to check.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-13T08:41:06Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-13T09:58:50Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-13T10:31:38Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:dbfcee48b79b6015

> **✅ gate:risk_evaluated** run=2026-12-13T10:31:38Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2505/risk_evaluated_2026-12-13T10:31:38Z-risk_evaluated-a1.log`
