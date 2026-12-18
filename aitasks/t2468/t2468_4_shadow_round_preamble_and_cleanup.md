---
priority: medium
effort: medium
depends: [t2468_3]
issue_type: refactor
status: Ready
labels: [shadow, skills, skill_optiomizations]
gates: [risk_evaluated]
anchor: 2464
created_at: 2026-12-18 13:13
updated_at: 2026-12-18 13:13
---

## Context

Child 4 (last) of t2468 (the `aitask-shadow` deep review). It handles the
remaining findings and closes the parent's completion criteria:
- **Finding 7, `round-preamble.md:77`:** "**Fixed rule for the bottom line** —
  apply it, never re-judge it" forbids judgement with no reason given. Find out
  whether round-to-round comparability is the purpose (check the history with
  `aitask_explain_context.sh`). State the reason, or relax the rule.
- **Finding 8, `round-preamble.md:35`:** it prescribes a compose-then-restate
  order. State the outcome instead: the plain-words line says the same thing as
  the forwarded block body.
- **Finding 12:** "load-bearing" appears 28 times. Keep it only where a reason
  follows. The `load-bearing for minimonitor's parser` marker phrase stays if
  tests still key on it (`tests/test_concern_parser.py` `PRODUCER_MARKER`).
  Also check the claimed orphaned body at `plan-diagnose-errors.md:274–283`
  (Step 5 opens with a mis-indented "Ask / the user …"): fix it, or record why
  it is not orphaned.
- **Final cut list:** words before → after for every shadow file, the
  boundary-inventory status, and confirmation of t2468's completion criteria
  (cut list, measured emit decision, entry ≤ ~2,600 words).

Depends on t2468_1–3; read their archived plans. If t2468_1 shipped arm A, the
producers' emit text stays verbatim apart from forced citation edits, so the
"load-bearing" sweep must not change emit-section wording.

Do not renumber or split `round-preamble.md` §6 or `concern-triage.md` §2:
`plan-targeted.md` points at them (t2567).

Detailed steps: `aiplans/p2468/p2468_4_shadow_round_preamble_and_cleanup.md`
and the parent plan `aiplans/p2468_shadow_skill_unhobbling_deep_review.md`
(section "t2468_4").

## Key files

- `.claude/skills/aitask-shadow/round-preamble.md`
- `plan-diagnose-errors.md`
- every shadow file containing "load-bearing"
- the tests that pin the changed phrases

## Verification

- `bash tests/test_skill_render_aitask_shadow.sh`
- `python3 tests/test_concern_parser.py`
- `python3 tests/test_shadow_disposition_surfaces.py`
- `python3 tests/test_shadow_rule_citations.py`
- `bash tests/test_shadow_boundary_inventory.sh`
- `python3 tests/test_concern_dimensions.py`
- `python3 tests/test_concern_picker_modal.py`
- `./.aitask-scripts/aitask_skill_verify.sh`, with goldens regenerated
- the final word-count table
