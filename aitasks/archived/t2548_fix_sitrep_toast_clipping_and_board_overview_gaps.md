---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [task_metadata]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2523
followup_kind: upstream_defect
implemented_with: codex/gpt6_3_astra
created_at: 2026-12-15 19:32
updated_at: 2026-12-18 13:14
completed_at: 2026-12-18 13:14
archival_id: arc_9e503fa1f294e859
---

## Origin
Spawned from t2539 during Step 8b review.

## Upstream defect
- `.aitask-scripts/sitrep_tui/sitrep_tui_actions.py:1179-1196 — under a pytest-started tmux server the startup harvest/refresh toast (and footer) is laid out wider than the pane and clipped at its right edge until a later reflow; a resize/layout race in the sitrep TUI (or Textual), worked around in the sitrep_window recipe by waiting on left-edge text`
- `website/content/docs/tuis/board/_index.md:48-56 — pre-existing main-concept gaps a fresh reader hit on every pass: the "From the board and from the details dialog you can:" lead-in covers actions that do not work from the dialog (marking, column editing, sync); views are never listed and the sync key is never named; "pick" and the lock email are unexplained; "?" reads as an editor, not a help screen; column vs status is unclear; several details are too fine for the level`

## Diagnostic context
From t2539's Final Implementation Notes:
- `tests/test_screenshots_session_live.py::AgentsDatasetTests::test_the_shipped_multi_pane_recipes_replay` failed with `FAILED:sitrep_window|step 2|'harvest' never appeared within 30s`. The replay passes from the CLI (also with the test's `AITASKS_LOCK_DIR`, a `/tmp` root, and all six scenes in order) and fails only under pytest. A timestamped pane probe under pytest showed the harvest completing (header `refreshed HH:MM ok`) and its toast appearing, but laid out as if the screen were wider than the pane: `▌ Nothing new to har` / `▌ Refreshed: 1 check`; the footer was clipped the same way until a later reflow. In the CLI run the same toast sits fully inside the pane.
- t2539 did not fix the TUI: it changed the recipe to wait on the header tail (`refreshed`), the toast leaving (`Refreshed:`) and a toast-covered row tail (`nothing to do now`), and added frame assertions to the pytest case. The layout race itself is still there.
- Board page: five fresh-reader passes on `website/content/docs/tuis/board/_index.md` (persona: knows git and a terminal, never heard of aitasks) all flagged the gaps above in text t2539 did not change; they were dispositioned "left as is, recorded as upstream defect" in t2539's documentation review.

## Suggested fix
Sitrep: reproduce with the pytest case and a pane probe, then find why the toast/footer width is computed against a size other than the pane's at startup (a resize event arriving before or after first layout?) and force a re-layout on the first size the TUI sees. Board page: a docs pass at main-concept level through the docs review (fresh-reader test), keeping key details on the how-to/reference pages.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-18T10:51:32Z status=pass attempt=1 type=human
>
> Note: approval:c23f78d2dac2436f85df7d6f5e97976d:5290a9669cfd7789

> **✅ gate:review_requested** run=2026-12-18T11:00:19Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-18T11:11:46Z status=pass attempt=1 type=human
>
> Note: approval:5c403514e7b0412c86fec381e614f4c4:c74722b63e7b771d

> **🔄 gate:risk_evaluated** run=2026-12-18T11:12:12Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:f02c49c9bc9053c4

> **✅ gate:risk_evaluated** run=2026-12-18T11:12:12Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2548/risk_evaluated_2026-12-18T11:12:12Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-21T07:06:08Z status=pass attempt=1 type=human
>
> Note: archival:arc_9e503fa1f294e859
