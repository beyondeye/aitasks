---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [codeagent, models]
anchor: 2505
followup_kind: upstream_defect
created_at: 2026-12-13 12:08
updated_at: 2026-12-13 12:08
---

## Origin

Spawned from t2505 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/model_supersession.py:563-582` — for an agent not in `STRICT_AGENTS` (claudecode, codex), `_declare` records a cross-line edge (`family(old) != family(new)`) with only `WARN:family`, while `edge_contract_problems` (run by `ShippedTableTests.test_every_edge_meets_the_contract` in `tests/test_model_supersession.py`) rejects every cross-line edge for every agent. A `promote-config` that moves an op's default across lines (e.g. claudecode `opus*` -> `sonnet*`) therefore writes a global supersession that is wrong in meaning (every op still on the old model is offered the other line) and that fails the shipped-table test afterwards.

## Diagnostic context

Found while documenting the supersession registry in `aidocs/framework/adding_a_new_codeagent.md` §3a (t2505). The module docstring says the recorder refuses, for a strict agent, every edge the contract would reject; for non-strict agents it only warns. `tests/test_model_supersession.py::RecordTests::test_family_warning_and_cross_agent_skip` pins the WARN behaviour, so the asymmetry may be deliberate. If so, the contract test is the only gate, and promote-config gives no refusal before it writes the seed, metadata and table. §3a currently documents the asymmetry ("Recorder, any other agent: a change of line is recorded with `WARN:family`" / contract test rejects it).

## Suggested fix

Decide which side is right. Either make `_declare` skip (`SKIPPED:cross_line`) or block a cross-line edge for every agent, so promote-config refuses or records nothing; or relax the contract for non-strict agents. Update `test_family_warning_and_cross_agent_skip` and the §3a "three gates" list in `aidocs/framework/adding_a_new_codeagent.md` to match.
