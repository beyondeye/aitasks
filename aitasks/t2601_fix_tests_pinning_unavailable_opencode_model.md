---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [codeagent, models]
gates: [risk_evaluated]
anchor: 2598
followup_kind: upstream_defect
created_at: 2026-12-22 09:47
updated_at: 2026-12-22 09:47
---

## Origin

Spawned from t2598 during Step 8b review.

## Upstream defect

- `tests/test_codeagent.sh:445-446`, `tests/test_codeagent_trail.sh` (Test 3), `tests/test_codeagent_discuss.sh` (Test 3) — these pin the literal `opencode/openai_gpt_5_4`. The opencode registry (`aitasks/metadata/models_opencode.json`) now marks that model `status: unavailable` (registry refresh in t2502), so each file's opencode dry-run exits non-zero (`Error: Model 'openai_gpt_5_4' is unavailable …`) and the file stops at that case. Every assertion after it goes unrun.

## Diagnostic context

While t2598 (Opus 5.6 / Sonnet 5.6 promotion) was being verified, all three files went red at their opencode case. Reproduced at HEAD before any t2598 edit, so the failure is not from that change. Swapping only the pinned model for an available one (`opencode/openai_gpt_5_6_luna`) in scratch copies made all three pass, `test_codeagent.sh` at 288/288. `tests/test_codeagent.sh:716` (`coauthor opencode/openai_gpt_5_4`) passes as is: coauthor resolution does not check availability.

## Suggested fix

Derive an available opencode model with `codeagent_active_model "$PROJECT_DIR/aitasks/metadata/models_opencode.json"` from `tests/lib/codeagent_defaults.sh`. That helper exists for exactly this rot (t1871). Assert the derived value is non-empty, fail-closed, rather than pinning a literal, so the next registry refresh cannot break the files again. Check the dry-run argv assertions that embed the model's CLI id, and derive that too.
