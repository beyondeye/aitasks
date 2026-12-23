---
priority: medium
effort: high
depends: []
issue_type: refactor
status: Ready
labels: [shadow, skills, skill_optiomizations]
gates: [risk_evaluated]
anchor: 2464
created_at: 2026-12-18 13:12
updated_at: 2026-12-18 13:12
---

## Context

Child 1 of t2468, the deep review of the `aitask-shadow` skill (42,370 words in
17 files). This child settles the largest item, finding 1. The four concern
producers each carry an emit-rules section of about 2,000–2,340 words, mostly
identical (about 8,700 words in total):
- `plan-challenge.md` "## Also emit the structured concern block"
- `plan-assumptions.md` (same section)
- `plan-diagnose-errors.md` (same section)
- `impl-challenge.md` (same section)

`concern-format.md` (7,049 words) says the duplication is deliberate: "an extra
file read is a rule the agent may skip" (lines 627–636, the two-placement
pattern for rejection suppression and the round header).

t2468 requires a **measured** comparison before consolidating, not an opinion.
This child runs a pre-registered A/B with Claude subagents, scored by the real
`concern_parser.py`. It then ships exactly the arm that wins, and moves the
consumer half of `concern-format.md` to `aidocs/` (finding 4).

The full step-by-step design, including every decision rule the user approved
after four review rounds, is in the child plan
`aiplans/p2468/p2468_1_shadow_emit_rules_ab_and_consolidation.md` and the
parent plan `aiplans/p2468_shadow_skill_unhobbling_deep_review.md`
(section "t2468_1"). **Follow the plan's rules exactly.** In particular:
- the D1–D4 disqualifiers;
- the per-class H1–H3 comparison;
- the producer-specific block/prose correspondence (`>pa` differs);
- the per-cell recovery bound `R_B ≥ R_A − 1` over `E_cell`;
- the 24 scoring slots, with replacements only for infrastructure faults;
- "what ships is exactly a measured arm" (byte identity at the Claude-fast
  rendered surface);
- the arm-A fallback that keeps the producers' emit text verbatim.

## Key files to modify

- `.claude/skills/aitask-shadow/plan-challenge.md`, `plan-assumptions.md`,
  `plan-diagnose-errors.md`, `impl-challenge.md`: emit sections (only if arm B
  wins; otherwise only forced citation edits).
- `.claude/skills/aitask-shadow/concern-emit.md` (new, only if B wins): keeps
  the OpenCode `{% if agent == "opencode" %}` gate.
- `.claude/skills/aitask-shadow/concern-triage.md` step 6: re-point and keep
  all **six** differences.
- `.claude/skills/aitask-shadow/concern-format.md`: the consumer half moves to
  `aidocs/framework/shadow_concern_format.md`.
- References to `concern-format.md` in `.aitask-scripts/monitor/concern_parser.py`,
  `concern_dimensions.py`, `monitor_shared.py`, `.aitask-scripts/aitask_shadow_capture.sh`,
  `aidocs/framework/shadow_agent.md`, and in the tests.
- `tests/test_concern_parser.py` (`TestProducer*Rule` guards; keep
  `test_the_triage_is_deliberately_not_a_producer`),
  `tests/test_shadow_disposition_surfaces.py` (`SITES`),
  `tests/test_skill_render_aitask_shadow.sh` (Tests 0, 1a, 2c, 4), and the
  goldens under `tests/golden/procs/aitask-shadow/`.
- New: `aidocs/framework/shadow_boundary_inventory.md`,
  `tests/test_shadow_boundary_inventory.sh`,
  `aidocs/benchmarks/shadow_emit/` (README with the pre-registration, fixtures,
  scorer, `test_scorer.py`, `runs/`, `audit.jsonl`, `report.md`).

## Reference files for patterns

- `aidocs/benchmarks/shadow_pt/pilot_report.md`: the subagent-as-shadow harness
  (stubbed capture, phase and context; `AITASK_SHADOW_DIR`; per-turn staging).
- `.aitask-scripts/monitor/concern_parser.py`: `parse_concerns`,
  `round_identity`, `unrecovered_markers`, `has_concern_block`,
  `parse_block_meta`. Probed: an invalid timestamp passes everything except
  `round_identity`; a missing `Improves:` parses as `improves=None`; an omitted
  `Worsens:` parses as `None`, and `Worsens: nothing.` as `()`.
- `.aitask-scripts/aitask_shadow_scope.sh --checkout <dir> <task_id>` (line 65):
  binds the `>i2` fixture checkout.

## Advisory constraints (from notes by t2527 and t2567)

- `plan-targeted.md` points to `round-preamble.md` §6 and `concern-triage.md`
  §2. Do not renumber or split them. Test 2t asserts that no other file names
  `plan-targeted.md`.
- `concern-triage.md` step 6 lists six differences, and all six stay.

## Verification

See the child plan's Verification section. In short:
- `bash tests/test_skill_render_aitask_shadow.sh`
- `python3 tests/test_concern_parser.py`
- `python3 tests/test_shadow_disposition_surfaces.py`
- `python3 tests/test_concern_dimensions.py`
- `python3 tests/test_concern_picker_modal.py`
- `bash tests/test_shadow_boundary_inventory.sh`
- `python3 aidocs/benchmarks/shadow_emit/test_scorer.py`
- `./.aitask-scripts/aitask_skill_verify.sh`, with goldens regenerated in the
  same commit
- if B ships: the rendered-surface identity check
- the live `>pc` / `>i2` spot check (post-phase)

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2608** id=2026-12-22T15:03:47Z.58b7c6c82486874d7490629f from=t2608 at=2026-12-22T15:03:47Z base=6e2f3b0994a017bf68898dc7dca2b4d2d850339b base_branch=main dirty=yes host=omg16
>
> | Advisory: t2608 (Ready, not started) will edit the emit rules of all four concern producers: every concern gets an id at the start of the region ('- [high | 2 label] ...') and the same id on its prose-list item. That text is what this task's A/B measures. If t2608 lands first, take the arm-A baseline after it; if it lands between measurement and shipping, the measured arms no longer match the shipped text. If this task lands first, t2608 should edit whichever emit file it left. t2608 also adds an id field and id-tolerant parsing to concern_parser.py, which scores the arms.

> **✉ note:t2608** id=2026-12-23T11:02:03Z.3dea4de97cc32aa7a4de9a4e from=t2608 from_verified=yes at=2026-12-23T11:02:03Z base=63767254e66da0688b681faf18bd9e97afe486b4 base_branch=main dirty=yes host=omg16
>
> | Advisory: t2608 landed as commit 63767254e. All four concern producers (plan-challenge, plan-assumptions, plan-diagnose-errors, impl-challenge) now carry a 'Give every concern an id' directive before the plain-words directive, a 'Concern id' bullet in the rules list, a sentence after the rejection-store consult, and numbered example rows. TestProducerConcernIdRule in tests/test_concern_parser.py requires the rule in both the prose step and the rules list of every known producer. This follows up the earlier note from t2608: the shipped text is now the numbered one, so an arm-A baseline taken before that commit no longer matches it. concern_parser.py has a new concern_id field and region still includes the id, so a scorer that compares region text sees the number.
