---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [tui, sitrep]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: codex/gpt6_2_sol
created_at: 2026-12-02 08:37
updated_at: 2026-12-02 14:39
completed_at: 2026-12-02 14:39
---

## Problem (user report)

In the sitrep TUI (`ait sitrep`), the refresh action (`r`, harvest + refresh):

1. **Shows no in-progress indicator** once started.
2. **Its result dialog has no visible OK/Close button** to dismiss it — although
   pressing Enter does dismiss it.

## Findings

### 1. No progress indicator

`.aitask-scripts/sitrep_tui/sitrep_tui_actions.py` — `action_harvest_refresh`
(~l.946) starts the worker `_harvest_refresh(show_panel=True)` (~l.956), which
runs three scripts in sequence through `self._runner`:

1. `aitask_sitrep_harvest.sh all` (`HARVEST_ALL_TIMEOUT`)
2. `aitask_sitrep_harvest.sh crashed` (`HARVEST_CRASHED_TIMEOUT`)
3. `aitask_sitrep_refresh.sh --budget 60` (`model.REFRESH_TIMEOUT` = budget + 15s)

The whole run can take a minute or more. The only in-flight signal today is
that `check_action` (`sitrep_tui_app.py` ~l.1456) returns `None` for
`harvest_refresh` while `_harvest_inflight` is set, which merely greys out the
`r` key in the footer. `_render_header` (`sitrep_tui_app.py` ~l.1042) shows only
the *last* run's `refreshed HH:MM ok|with errors`; nothing says a run is going
on. No start toast, no LoadingIndicator. The silent startup run
(`show_panel=False`, ~l.741) has the same gap.

Options to consider (pick one in planning):
- A visible "Refreshing… (harvest / crash check / refresh, step N/3)" line in
  the header (or banner) driven by the worker as each step starts, cleared in
  the `finally`. Lightweight, non-modal, keeps the list usable.
- A modal loading dialog with a `LoadingIndicator`, mirroring the board's
  pattern (`.aitask-scripts/board/board_widgets.py`, `#loading_dialog` CSS +
  `LoadingIndicator`). Heavier; blocks the TUI for up to ~75s+, so the
  non-modal option is probably preferable.
- Whichever is chosen, the startup (silent) run should show the same indicator.

### 2. Result dialog Close button clipped (not missing)

`ResultDialog` (`sitrep_tui_actions.py` ~l.379) DOES compose a `Close` button
(`#rd-close`) and focuses it in `on_mount` — that is why Enter dismisses it. The
button is **clipped off-screen** by the shared dialog CSS `_DIALOG_CSS`
(~l.280):

```
{cls} > Container { ... height: auto; max-height: 90%; ... }
{cls} .dlg-body   { height: auto; max-height: 24; margin: 0 0 1 0; }
{cls} .dlg-buttons { width: 100%; height: auto; ... }
```

The body has a fixed `max-height: 24` that does not shrink when the Container
hits its `max-height: 90%` cap, so with a long result (many `refreshed cN: …`
lines) the button row is laid out below the Container's bottom edge and is
clipped.

Reproduced with a headless probe (Textual `run_test`, pushing a `ResultDialog`
with 3 verdicts + N detail lines):

```
(120,30) N=10 cont y=3  h=24 body h=14 btnrow y=22  -> visible
(120,30) N=40 cont y=1  h=27 body h=24 btnrow y=30  -> CLIPPED
(80,24)  N=10 cont y=1  h=21 body h=14 btnrow y=20  -> CLIPPED
(80,24)  N=40 cont y=1  h=21 body h=24 btnrow y=30  -> CLIPPED
(120,40)/(120,50) all N -> visible
```

Probe script (run from repo root with `~/.aitask/venv/bin/python`):

```python
import asyncio, sys
sys.path[:0] = [".aitask-scripts", ".aitask-scripts/lib"]
from textual.app import App
from sitrep_tui import sitrep_tui_actions as actions

class A(App):
    pass

async def probe(size, nlines):
    app = A()
    async with app.run_test(size=size) as pilot:
        app.push_screen(actions.ResultDialog("Harvest + refresh",
            ["harvest: ok", "crashed: ok", "refresh: ok"],
            [f"refreshed c{i}: still pending" for i in range(nlines)]))
        await pilot.pause(); await pilot.pause()
        s = app.screen
        cont = s.query_one("Container"); btn = s.query_one("#rd-close")
        bc = s.query_one(".dlg-buttons")
        print(size, nlines, "cont", cont.region, "btnrow", bc.region,
              "visible", cont.region.contains_region(btn.region))

async def main():
    for size in [(120,30),(120,40),(120,50),(80,24)]:
        for n in [0,3,10,40]:
            await probe(size, n)
asyncio.run(main())
```

`_DIALOG_CSS` is shared by every sitrep dialog (`DismissDialog`,
`PushCommandDialog`, the restore confirm, …), so the fix belongs there and
should keep the button row always visible for every dialog: e.g. let the body
flex to the remaining height (body `height: 1fr` inside a bounded container, or
the button row `dock: bottom`) instead of a fixed `max-height: 24`. Verify the
body still scrolls (VerticalScroll) and short dialogs still size to content.

The user also expects an "OK" affordance; consider whether the button label
should read `OK` instead of `Close` for the result panel (small, optional).

## Acceptance

- Pressing `r` shows a visible in-progress indication (ideally naming the
  current step) until the run completes; same for the startup run.
- The ResultDialog's dismiss button is visible at 80x24 and 120x30 with a long
  (40+ line) result; the body scrolls instead of pushing the button out.
- Other dialogs using `_DIALOG_CSS` are unaffected for short content and also
  keep their buttons visible for long content.
- Regression tests in `tests/test_sitrep_tui_actions.py` (it already drives
  `ResultDialog` through `run_test` with a canned `Runner`): assert the Close
  button region lies inside the dialog Container and the screen for a long
  result at small sizes, and assert the in-progress indicator appears while a
  canned runner is blocked and disappears after. Pre-fix control: the button
  assertion must fail against the current `_DIALOG_CSS`.
- Read `aidocs/framework/tui_conventions.md` before editing.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-02T09:26:36Z status=pass attempt=1 type=human
>
> Note: approval:f4163a59697d4fd7a87df52240f1cade:13ffb0e909d238b3

> **✅ gate:review_approved** run=2026-12-02T12:04:41Z status=pass attempt=1 type=human
>
> Note: approval:6f6594af8331498e89106727b428f3cf:de272ee18f1ab313

> **🔄 gate:risk_evaluated** run=2026-12-02T12:39:45Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:e215a8080b0cfb23

> **✅ gate:risk_evaluated** run=2026-12-02T12:39:45Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2410/risk_evaluated_2026-12-02T12:39:45Z-risk_evaluated-a1.log`
