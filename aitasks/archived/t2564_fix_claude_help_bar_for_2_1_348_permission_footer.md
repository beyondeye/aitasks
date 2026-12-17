---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [gates, minimonitor, task_workflow, aitask_board]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2536
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-16 19:23
updated_at: 2026-12-17 12:24
completed_at: 2026-12-17 12:24
---

## Origin
Spawned from t2536 during Step 8b review.

## Upstream defect
- `.aitask-scripts/monitor/prompt_patterns.py:225 — claude_help_bar no longer matches Claude Code 2.1.348's tool-permission footer ("tab to amend · ctrl+x r to report unwanted prompt · esc to cancel"); the dialog is flagged only via claude_proceed when its question line falls in the 6-line window`
- `tests/test_workflow_phase_standalone.sh:157 — "two documented shadow-side sites" fails at HEAD: minimonitor_app.py has no agent_key_from_command(shadow_command) call left`
- `tests/test_sitrep_focus.py:1051 — HarvestTimeoutTests pre-fix control fails under the parallel suite's load and passes alone (timing flake)`

## Diagnostic context
While fixing recognition of Claude Code 2.1.348's question widget (t2536), the
plan-approval and tool-permission dialogs were measured live with throwaway
haiku sessions on a private tmux socket (80-160 columns). Plan approval still
renders `ctrl+g to edit in … · esc to cancel` (claude_plan_approval fires). The
permission dialog now renders, as its bottom line,
`tab to amend · ctrl+x r to report unwanted prompt · esc to cancel`: lower case,
and `esc to cancel` moved to the end, so `claude_help_bar`
(`Esc to cancel\s+·\s+(?:Tab to amend|ctrl\+e to explain)`) matches nothing.
With 4 options the `Do you want to proceed?` line sat at distance 5, inside the
6-line window, so `claude_proceed` caught it; a dialog with more option rows or
wrapped options pushes it out and the pane reads as idle. The measured drift is
recorded in `aidocs/framework/monitor_idle_and_prompt_detection.md`
("Measured drift, 2.1.348").

The two test items were seen in the full-suite and bash runs for t2536 and are
unrelated to its code: the standalone check counts a call site that no longer
exists at HEAD (`git show HEAD:.aitask-scripts/monitor/minimonitor_app.py | grep
-c 'agent_key_from_command(shadow_command)'` → 0), and the sitrep pre-fix
control failed in four parallel runs while passing every isolated run.

## Suggested fix
Accept both footers in `claude_help_bar` (keep it bounded to the permission
dialog's own affordances, e.g. `tab to amend` / `ctrl+x r to report`), with a
captured-footer test in `tests/test_prompt_detection.py` and a review_loop
check; re-measure option-2 states. Re-point or retire the standalone site-count
check; give the sitrep timing test headroom under load.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-17T08:44:22Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-17T09:29:34Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-17T10:03:44Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-17T10:24:51Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:609d743b8894f98b

> **✅ gate:risk_evaluated** run=2026-12-17T10:24:51Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2564/risk_evaluated_2026-12-17T10:24:51Z-risk_evaluated-a1.log`
