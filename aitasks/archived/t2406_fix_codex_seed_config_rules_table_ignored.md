---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [codex, setup, codeagent]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2175
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-01 12:10
updated_at: 2026-12-11 14:41
completed_at: 2026-12-11 14:41
---

## Origin

Spawned from t2199 during Step 8b review.

## Upstream defect

- seed/codex_config.seed.toml:36-49 — Codex 0.172.0 warns "`rules` is ignored" for the project config's `[[rules.prefix_rules]]` tables, so the protective prompt rules (rm -rf, push --force, reset --hard) do not apply

## Diagnostic context

t2199 ran the sitrep agent under Codex CLI 0.172.0 in a scratch project whose
`.codex/config.toml` was copied verbatim from `seed/codex_config.seed.toml`. The
Codex startup warnings (F2) showed: "Codex is ignoring 1 unrecognized
configuration setting. Check for typos or deprecated settings. project
(<root>/.codex/config.toml): `rules` is ignored."

The seed's three `[[rules.prefix_rules]]` tables (recursive rm, `git push
--force`, `git reset --hard` → `decision = "prompt"`) are therefore inert in every
project `ait setup` configures. The helper allow-rules live separately in
`.codex/rules/default.rules` (Starlark `prefix_rule(...)`), which Codex did honour
in the same run (no permission prompts for the aitask helpers).

The repository's own `.codex/config.toml` carries the same tables.

## Suggested fix

Move the three protective rules into the `.codex/rules/default.rules` seed as
`prefix_rule(pattern = [...], decision = "prompt", ...)` entries (and the merge
in `aitask_setup.sh` `merge_codex_rules`), drop the `[[rules.prefix_rules]]`
tables from the config seed, and check the current Codex rules documentation
for the supported form first.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-11T09:53:04Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-11T12:38:09Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-11T12:41:20Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:06eb5a4176d59940

> **✅ gate:risk_evaluated** run=2026-12-11T12:41:20Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2406/risk_evaluated_2026-12-11T12:41:20Z-risk_evaluated-a1.log`
