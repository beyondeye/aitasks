---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: enhancement
status: Done
labels: [codex_questions, codexcli]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2281
implemented_with: codex/gpt6_2_sol
created_at: 2026-12-02 08:57
updated_at: 2026-12-02 14:02
completed_at: 2026-12-02 14:02
---

## Goal

Make prompt-answer matching for `choice` questions in the attended-questions MCP
server (`aitask_questions`) intuitive. Replace the current fuzzy tier with a
word-start tier, where an unambiguous reply that names the start of a label is
accepted without having to spell out the whole label.

## Problem

Matching lives in `.aitask-scripts/aitask_questions/store.py`: `_resolve`,
`_align`, `_word_match` and `_osa`, behind `match_choice`. It was added by t2330.
There are three tiers today: `exact`, then `normalized`, then `fuzzy`. The fuzzy
tier requires **every** non-filler label word to be covered, in order, and each
reply word may be a prefix of at least 3 letters **or** a typo within an
edit-distance budget (OSA).

The result is counter-intuitive. With the plan-checkpoint options
`Start implementation / Revise plan / Approve and stop here / Abort task`, the
replies `approve` and `approve and` are **refused**, even though each picks
exactly one option. The typo tolerance also makes the rule hard to predict.

## Desired rule (decided with the user)

1. **Keep** the `exact` tier (id or label as written) and the `normalized` tier
   (case, spacing, `_`/`-`, surrounding quotes, trailing `.!,`). Both are
   unchanged.
2. **Remove** the fuzzy tier entirely: no typo / OSA matching. Delete `_osa`,
   `TYPO_BUDGET`, and the typo branch of `_word_match`.
3. **Add** a word-start tier, matched on the **label only** (never the id):
   - Each reply word must be equal to, or a word-start of, the label word it maps
     to. The minimum word-start length is **1 letter** (MIN_PREFIX 3 → 1).
   - Reply words map onto label words **in order**, **anchored at the label's
     first word** and **contiguous**. Only FILLER words (`a/an/the/and/to/of`)
     may be skipped between them.
   - The reply does **not** need to cover the whole label. A leading run of
     words is enough.
   - Refuse when more than one option matches (`ambiguous choice`, as today).
   - A reply with more words than the label is refused.
4. **Keep** the existing safety guards: no matching for replies that contain
   punctuation or symbols after normalization (`_hedged`), or that contain
   negation or hedge words. Keep the server-added `Other` out of this tier
   (`literal_only`).

Anchoring at the first word and requiring contiguity is what keeps a destructive
misread from being accepted. With options `Do not delete branch` / `Keep branch`,
`delete branch` must **not** pick `Do not delete branch`, because it is not
anchored. `do delete` must not pick it either, because `not` is not filler and so
cannot be skipped.

### Expected outcomes (PLAN = Start implementation / Revise plan / Approve and stop here / Abort task)

| reply | result |
|---|---|
| `start`, `s`, `start impl`, `st i` | Start implementation |
| `approve`, `approve and`, `approve stop`, `app s h` | Approve and stop here |
| `r`, `rev` | Revise plan |
| `a` | refused: ambiguous (Approve and stop here / Abort task) |
| `ab` | Abort task |
| `strat implementaion` | refused (typos no longer match) |
| `approve here` | refused (`stop` is not filler and cannot be skipped) |
| `stop implementation`, `plan` | refused (not anchored at the first label word) |
| `no`, `not now`, `start implementation?` | refused (hedge or punctuation guard) |

With NEGATIVE (`Do not delete branch` / `Keep branch`): `do` picks "Do not delete
branch", `delete branch` and `do delete` are refused, and `k` picks Keep branch.
Ids are never matched by word-start (`rev`, `del` must not match an id prefix).

## Touchpoints

- `.aitask-scripts/aitask_questions/store.py`: the matcher (`_word_match`,
  `_align`, `_resolve` docstring and tier name), plus the comment block above
  `MIN_PREFIX`. Rename the provenance tier from `fuzzy` to something like
  `word_start`. Drop the `via`/`edits` fields, or set them to fixed values, and
  decide what to do about stored answers that already carry `match: fuzzy`
  (they are provenance only, so leave them as written).
- `_choice_names`, the refusal hint, already runs replies through `_resolve`, so
  it follows the new rule on its own. Verify that the hint text is still right.
- `tests/test_aitask_questions.py` `ChoiceMatchTests`: rewrite
  `test_fuzzy_is_word_aligned_against_the_label`,
  `test_refusals_name_the_choices` (`approve` and `approve and` now match),
  `test_ids_are_never_fuzzy`,
  `test_record_and_resolution_on_accept_and_duplicate` (provenance shape),
  `test_fuzzy_plan_approval_still_passes_the_approve_prefix_check`, and
  `test_no_punctuation_or_symbol_is_absorbed_by_a_typo_edit`. Add the table
  above as tests.
- `aidocs/codeagents/codex_questions.md` (~lines 137-162): rewrite the tier
  description and its examples. Check line ~549 (Other / literal tiers) too.
- `tests/test_aitask_questions_mcp.py`: grep it for `fuzzy` / provenance
  assertions.
- Check whether any skill or procedure text tells the Codex agent how replies are
  matched (grep `.claude/skills`, `.agents/skills`, `.aitask-scripts/aitask_questions/server.py`
  tool descriptions for "fuzzy"/"prefix"/"typo").

## Notes

- The approval gate (`approval.py` `APPROVE_PREFIX`) checks the stored option
  **id**, so it is unaffected by the matcher change.
- Form (`mcp_form`) answers still require the exact option id, unchanged.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-02T08:35:19Z status=pass attempt=1 type=human
>
> Note: approval:3d6883dff1f04ddaa8adcf2b32cc2fad:13d73e1949e871ec

> **✅ gate:review_approved** run=2026-12-02T11:35:53Z status=pass attempt=1 type=human
>
> Note: approval:fb506b204f5449eda0cd5c0ce8b69c82:abd5bb9c6f321881

> **🔄 gate:risk_evaluated** run=2026-12-02T12:02:29Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:573599e7a3f5ec3b

> **✅ gate:risk_evaluated** run=2026-12-02T12:02:29Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2411/risk_evaluated_2026-12-02T12:02:29Z-risk_evaluated-a1.log`
