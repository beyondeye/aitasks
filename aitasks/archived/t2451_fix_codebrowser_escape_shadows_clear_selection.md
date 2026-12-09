---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [codebrowser, trails, keybindings]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2258
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-07 18:12
updated_at: 2026-12-09 10:52
completed_at: 2026-12-09 10:52
---

## Origin

Spawned from t2258_16 during Step 8b review.

## Upstream defect

- `.aitask-scripts/codebrowser/codebrowser_app.py:416` — the priority Escape
  binding takes the key before `CodeViewer`'s own `escape` → `clear_selection`
  binding (`code_viewer.py:87`), which is therefore dead; Escape never clears a
  line selection.
- `.aitask-scripts/board/board_trail_screen.py:1321-1322` — the comment claims
  the palette and a remap reach `action_trail_linked` directly. Neither does
  (`check_action` hides `L`, and no palette command exists), so the
  `Trail not loaded — nothing to search from` notice it guards is unreachable.

## Diagnostic context

t2258_16 audited the codebrowser and trails doc pages against the code.

- **Escape:** the app's priority Escape handler (`codebrowser_app.py:749-764`)
  clears a focused, non-empty file-search box. Otherwise it calls the screen's
  `handle_escape`, dismisses a modal, or calls `action_dismiss_screen`. On the
  main screen none of those applies, so with the code viewer focused Escape
  does nothing, and the viewer's binding never runs. A Textual `run_test` probe
  confirmed it.
  - Within a loaded file, a click is the only way to clear a selection (loading
    a file also resets it, `code_viewer.py:127-133`, `:205`).
  - The docs now say "click a line to clear the selection"
    (`website/content/docs/tuis/codebrowser/how-to.md`, `#how-to-select-lines`),
    and the code map in `aidocs/framework/tui_conventions.md` records the dead
    binding.
- **Trails `L` comment:** the trails reference dropped the unreachable notice.
  If a fix makes it reachable, add it back to
  `website/content/docs/tuis/trails/reference.md`.

## Suggested fix

- Escape: in the priority handler, when the code viewer has focus and a
  non-empty selection, clear the selection (or let the key fall through to
  `CodeViewer`). Then update the codebrowser how-to and reference, and the
  tui_conventions code map.
- Comment: correct it to say the guard is defensive (no current route reaches
  it), or drop the guard.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-07T22:20:36Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-09T08:37:32Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-09T08:52:32Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:066e2f320d5b19e0

> **✅ gate:risk_evaluated** run=2026-12-09T08:52:32Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2451/risk_evaluated_2026-12-09T08:52:32Z-risk_evaluated-a1.log`
