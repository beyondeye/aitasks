---
priority: low
effort: low
depends: []
issue_type: documentation
status: Implementing
labels: [minimonitor, website]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2418
followup_kind: carry_over
created_at: 2026-12-02 23:40
updated_at: 2026-12-03 08:25
---

## Context
t2418 removed the minimonitor's `P:parked/frozen` key hint; its filtering moved into the shift+arrow cycle (`active` / `inactive`). Two website screenshots still show the old hint: `website/static/imgs/aitasks_minimonitor_main_view.svg` and `website/static/imgs/aitasks_tui_switcher_from_minimonitor.svg`.

## Goal
Regenerate both through the `aitask-docs-screenshots` review/apply flow (real TUI, sample project, isolated tmux). Read `aidocs/framework/docs_screenshots.md` first.

## Verification
Neither SVG contains `parked/frozen`. `cd website && python3 check_screenshots.py` and `python3 check_links.py --build` pass.
