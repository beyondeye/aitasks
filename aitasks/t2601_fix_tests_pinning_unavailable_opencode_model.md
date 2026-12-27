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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2525_5** id=2026-12-27T07:03:53Z.05ae5d84c69f4dad41cd2d41 from=t2525_5 from_verified=yes at=2026-12-27T07:03:53Z base=648c0b2556c80b89d84762289ecf1534cac23811 base_branch=main dirty=yes host=omg16
>
> | A fourth test file fails for the same reason: `tests/test_codeagent_op_wiring.sh`, line 62, `WIRING_AGENTS=(claudecode/opus5 opencode/openai_gpt_5_4)`. The task lists three, so the fix as written would leave this one failing.
> | 
> | On 2026-12-25 it ended with 18 of 21 checks passing and reported ten missing connections for OpenCode that are not real. With an available model filled in, all 21 pass. It runs to its end, so it looks like a different problem at first.
> | 
> | Line 716 of `tests/test_codeagent.sh` names the same model, passes, and can stay, as the task says.
