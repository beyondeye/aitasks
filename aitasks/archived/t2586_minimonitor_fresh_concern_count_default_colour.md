---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: enhancement
status: Done
labels: [minimonitor, shadow, tui]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_5
created_at: 2026-12-21 11:54
updated_at: 2026-12-21 16:20
completed_at: 2026-12-21 16:20
archival_id: arc_32e49f9f3c0a3fb6
---

## Goal

In `ait minimonitor`, a live agent row with a bound shadow shows `◆` (in the
shadow's own state colour), followed by one **concern cell** character: the
count of concerns that need addressing (`0`-`9`, `+`, `?`). The cell's colour
encodes only whether that feedback is still current:

- fresh → **green** today
- stale → red
- unknown → yellow

Green for "fresh" is confusing: the adjacent `◆` is green when the shadow
agent is **Active** (working), so a green count reads as part of the shadow's
status. Render a **fresh** count in the terminal's regular/default foreground,
the same as the agent name text (`pick-xxx`), which carries no markup at all.
Stale (red) and unknown (yellow) stay as they are.

## Where the encoding lives

- `.aitask-scripts/monitor/monitor_shared.py` (~line 364-406):
  `CONCERN_STYLE_FRESH = "green"`, used by `shadow_concern_mark()`. It is the
  one place the encoding lives. `STATE_STYLE_ACTIVE = "green"` (~line 244) is
  the colliding shadow-active colour.
- `format_shadow_glyph()` (~line 482-514) renders the cell as
  `f"{glyph}[{concern.style}]{concern.char}[/]"`. An empty-style tag `[]` is
  not valid markup. So either:
  - make "default foreground" an empty style and have the formatter emit the
    bare char when `concern.style` is empty (preferred, since it matches the
    unstyled name exactly), or
  - pick a style name valid in BOTH Rich and Textual markup that renders as
    the default foreground (check `tests/test_textual_markup_colours.py`,
    Rule B).

  Avoid plain `white`: ANSI white often renders greyish, not the regular text
  colour.
- The row is assembled in `MiniMonitorApp` (`minimonitor_app.py`, around
  `_shadow_concern_mark` ~line 3395-3404 and the row builder ~line 3465-3485);
  the agent name comes from `_row_name()` (`markup_literal`, no style).

## Also update

- The `H` help legend, `agent_line_legend()` in `monitor_shared.py`: the sample
  "Agent line" (`[{CONCERN_STYLE_FRESH}]2[/]`) and the
  "green: written after the agent last changed" line. Reword it, e.g. "plain:
  written after the agent last changed". The legend is built from the
  constants, so keep it that way.
- Tests: `tests/test_monitor_shadow_status.py`. `test_concern_colours_are_the_cell_constants`
  asserts that `CONCERN_STYLE_FRESH` appears as a span style in the legend, so
  it needs adjusting if fresh becomes unstyled. Add a test pinning that a
  fresh cell renders unstyled, plus a test that it is distinct from
  `STATE_STYLE_ACTIVE`. Grep other tests for `shadow_concern_mark` /
  `ShadowConcernMark` / fresh-colour expectations
  (e.g. `tests/test_minimonitor_concern_action.py`).
- Docs: `website/content/docs/tuis/minimonitor/reference.md` ~line 76
  ("green when the block was written after the agent last changed…"). Also
  check `aidocs/framework/shadow_agent.md` ("Feedback freshness") for colour
  wording. Run `python3 check_links.py --build` in `website/` after editing.

## Related

- t1448 (shadow-concern badge currency for `ait monitor`) may adopt
  `shadow_concern_mark` for `ait monitor`. The new fresh colour then carries
  over; no change to that task is needed.
- Out of scope, but noted: the unknown state is yellow, which is also the
  `◆` colour for an IDLE shadow. It was left unchanged on purpose because the
  user asked only about the fresh/green case.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-21T13:52:43Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-21T13:59:35Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-21T14:18:12Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-21T14:20:17Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:3812bf96a08f39cb

> **✅ gate:risk_evaluated** run=2026-12-21T14:20:17Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2586/risk_evaluated_2026-12-21T14:20:17Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-21T14:21:02Z status=pass attempt=1 type=human
>
> Note: archival:arc_32e49f9f3c0a3fb6
