---
priority: low
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: documentation
status: Done
labels: [minimonitor, website]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2418
followup_kind: carry_over
implemented_with: claudecode/opus5_5
created_at: 2026-12-02 23:40
updated_at: 2026-12-07 15:00
completed_at: 2026-12-07 15:00
---

## Context
t2418 removed the minimonitor's `P:parked/frozen` key hint; its filtering moved into the shift+arrow cycle (`active` / `inactive`). Two website screenshots still show the old hint: `website/static/imgs/aitasks_minimonitor_main_view.svg` and `website/static/imgs/aitasks_tui_switcher_from_minimonitor.svg`.

## Goal
Regenerate both through the `aitask-docs-screenshots` review/apply flow (real TUI, sample project, isolated tmux). Read `aidocs/framework/docs_screenshots.md` first.

## Verification
Neither SVG contains `parked/frozen`. `cd website && python3 check_screenshots.py` and `python3 check_links.py --build` pass.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-07T09:06:00Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-07T12:52:19Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-07T13:00:05Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:53f6af19e9ffca7a

> **✅ gate:risk_evaluated** run=2026-12-07T13:00:05Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2424/risk_evaluated_2026-12-07T13:00:05Z-risk_evaluated-a1.log`
