---
priority: low
priority_changed_at: 1798494284269-59a56905
priority_reasons: [edge_case, user_facing]
priority_explanation: "Only the stage label can be wrong; the pane is still marked as waiting. It needs a Codex pane under about 70 columns and a run that did not record the review request. The fast profile records it, and then the label is right (checked 2026-12-28)."
priority_verified_at: 2026-12-28 23:44
effort: low
depends: []
issue_type: bug
status: Ready
labels: [codex_questions, codexcli, codeagent, shadow]
gates: [risk_evaluated]
anchor: 2281
followup_kind: upstream_defect
created_at: 2026-12-28 22:59
updated_at: 2026-12-28 23:44
---

## Origin

Spawned from t2656 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/workflow_phase.py:530 — in the non-Claude branch of phase_from_screen, Codex question lines are read without rejoining wrapped rows, so in panes under about 70 columns the Step 8 review question wraps inside its anchor text and the phase falls back to the ledger`

## Diagnostic context

t2656 made `codex_mcp_form` recognise every open Codex question form, so a narrow pane is now flagged as waiting. The phase shown for that pane can still be wrong. For Claude, `phase_from_screen` joins wrapped rows with `_claude_logical_lines`. For every other agent it matches each screen row on its own.

Checked during t2656 with the Step 8 question ("Implementation complete. Please review and test the changes. ..."): the anchor is found at a text width of 76 columns and wider, and nothing is found at 56 and 44. The phase then comes from the gate ledger, which can read IMPLEMENT while the review question is open.

OpenCode takes the same branch. Whether its question widget has the same problem was not checked.

## Suggested fix

Rejoin the wrapped rows of a Codex question before the anchors are matched, inside the current question block only. The real screens in `tests/codex_mcp_form_fixtures.py` show the layout: every row is indented by two columns, and the question text comes before the numbered options. Check OpenCode's widget in the same task.
