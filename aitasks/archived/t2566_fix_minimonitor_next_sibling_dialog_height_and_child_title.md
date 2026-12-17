---
priority: high
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [tui, monitor, minimonitor]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2528
implemented_with: claudecode/opus5_5
created_at: 2026-12-16 19:33
updated_at: 2026-12-17 15:00
completed_at: 2026-12-17 15:00
---

## Symptom (observed live)

In minimonitor (40x61 companion pane), the **Pick Next Sibling** dialog
(`n` on a finished child; observed on t2554_1) renders as a 54-row box. The
Current/Suggested lines sit at the top, the status line and the three buttons at
the bottom, and about 40 blank rows lie between them. The Current line also reads
`t2554_1: 1 comment guidance`, with the child number leaking into the title.

## Defect 1 — fixed 90% height in the narrow variant (regression from t2528)

`.aitask-scripts/monitor/monitor_shared.py`, `NextSiblingDialog.DEFAULT_CSS`:

```css
NextSiblingDialog.narrow #next-sib-dialog {
    width: 90%; min-width: 30; height: 90%;
    ...
}
NextSiblingDialog.narrow #next-sib-body { height: 1fr; min-height: 3; }
```

t2528 (commit 79a50a3ca) introduced the BODY / DOCK model so the buttons are
never clipped on a short pane (the old flow layout was 28 rows tall and clipped
its own buttons at 40x20). To make the `1fr` body work it fixed the dialog at 90%
of the screen height, so a tall pane now gets a mostly blank dialog. The wide
(monitor) variant stays `height: auto` and is unaffected.

### Fix validated by a headless probe

```css
NextSiblingDialog.narrow #next-sib-dialog { ... height: auto; max-height: 90%; }
NextSiblingDialog.narrow #next-sib-body  { height: auto; max-height: 100%; min-height: 3; }
```

Measured with `run_test` and the real dialog (dialog height / body height / dock):

| pane  | state  | now (90%)          | proposed           |
|-------|--------|--------------------|--------------------|
| 40x61 | plain  | 54 / 45 / 5        | 13 / 4 / 5         |
| 40x61 | frozen | 54 / 43 / 7        | 21 / 10 / 7        |
| 40x20 | plain  | 18 / 9 / 5         | 13 / 4 / 5         |
| 40x20 | frozen | 18 / 7 / 7         | 18 / 7 / 7         |
| 40x16 | plain  | 14 / 5 / 5         | 13 / 4 / 5         |
| 40x16 | frozen | 14 / 3 / 7         | 14 / 3 / 7         |

All three buttons stay inside the dialog at every size, so t2528's short-pane
guarantee still holds, and the body still gives up space first. Update the
t2528 CSS comment to describe the content-sized, capped dialog.

Before finishing, check `TaskPickConfirmDialog` (`height: 90%`, same BODY / DOCK
model). It shows a full task description, so a fixed height is probably
intended there. Leave it as is unless it shows the same mostly blank layout for
short content.

## Defect 2 — the filename title fallback keeps the child number (pre-existing)

`.aitask-scripts/monitor/monitor_core.py`, `TaskInfoCache._resolve`: when the
body has no `# ` heading, the title is derived as

```python
parts = stem.split("_", 1)
title = parts[1].replace("_", " ") if len(parts) > 1 else stem
```

For a child stem `t2554_1_comment_guidance` this gives `1 comment guidance`.
`lib/task_siblings._title`, which builds the dialog's Suggested line, correctly
uses `split("_", 2)` for children. That is why the Suggested line reads
`edit hook feasibility` while the Current line keeps the number. Every
`TaskInfo.title` consumer is affected, including the minimonitor agent list
(which also showed `1 comment guidance`), the kill dialog and the task-detail
dialog.

Fix: strip the full `t<parent>[_<child>]_` id prefix (parent stems must still
work, e.g. `t42_fix_login` gives `fix login`). Preferably share one helper with
`task_siblings._title` rather than keeping two derivations.

Related, not folded: t1329 fixes the *heading* scan in the same function (a
`# ` inside a code fence). Do not take over its scope. Just avoid conflicting
edits to that block.

## Tests

- Geometry regression in the style of `tests/test_monitor_sibling_row_render.py`
  (`_DialogHost`, `run_test`). Push the narrow dialog at 40x61 and assert the
  dialog height stays small (e.g. under 25 rows) for plain content. At 40x16
  and 40x20, with and without a frozen current agent, assert all three buttons
  are inside the dialog region. As a pre-fix control, the tall-pane assertion
  must fail against `height: 90%`.
- A title test for `_resolve` with a heading-less child file and a heading-less
  parent file.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-17T10:29:54Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-17T10:39:26Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-17T12:51:06Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-17T13:00:44Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:f91bfd3f92b3285b

> **✅ gate:risk_evaluated** run=2026-12-17T13:00:44Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2566/risk_evaluated_2026-12-17T13:00:44Z-risk_evaluated-a1.log`
