---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [monitor, task_workflow]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2414
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-03 08:59
updated_at: 2026-12-07 10:16
completed_at: 2026-12-07 10:16
---

## Origin

Spawned from t2414 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/task_siblings.py` `ready_siblings` (the monitor path,
  formerly the inline scans in `monitor_core.find_next_sibling` /
  `find_ready_siblings`). The monitor's sibling lookups raise
  `UnicodeDecodeError` on a child file that is not valid UTF-8, and they
  propagate whatever `parse_frontmatter` raises on a malformed one, instead of
  skipping that file. Only `OSError` is caught.

## Diagnostic context

- t2414 moved both lookups into `lib/task_siblings.py`, which is shared with
  sitrep's next-sibling record.
  - The sitrep scan (`scan_children`, tolerant) now reports such files as
    `skipped` (`undecodable` / `unparseable`).
  - The monitor path (`ready_siblings`, `tolerant=False`) deliberately keeps
    the old behaviour. `tests/test_monitor_sibling_characterization.py` pins it
    byte for byte, so the extraction is a pure refactor.
- `find_next_sibling` never opens the calling child
  (`exclude_before_read=True`), so a bad caller file does not reach it.
  `find_ready_siblings` reads first and excludes afterwards.
  `test_the_calling_child_is_never_opened` pins both orders. In particular it
  asserts that `find_ready_siblings("7_1")` raises `UnicodeDecodeError` when
  `t7_1` itself is not UTF-8.
- Effect: one bad sibling file can make the monitor's / minimonitor's /
  applink router's next-sibling lookup raise instead of returning the other
  siblings.

## Suggested fix

Have the monitor path skip undecodable or unparseable files the way
`scan_children` does, and exclude the caller before reading in both lookups.
Update the characterization pin in the same change: it is the only test that
asserts the old raising behaviour.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2258_5** id=2026-12-06T08:18:06Z.762ea7ab5d058aab257b87ba from=t2258_5 from_verified=yes at=2026-12-06T08:18:06Z base=812489913073d3e0f1147e8d30012e58a9e46c52 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2258_5 (monitor/minimonitor docs audit), written against commit 812489913.
> | 
> | The `n` / next-sibling section of `website/content/docs/tuis/monitor/how-to.md` (the paragraph after the numbered steps, around line 79 at 812489913) now states when monitor closes the current agent's pane before the launch dialog: "When the current task is done or archived, or is a parent task, ... but only when it can confirm the agent is still live." It was checked against `monitor_app.py` `_launch_pick_for_sibling` at HEAD.
> | 
> | As of this moment the working tree holds an uncommitted `closes_current_pane` change in `monitor_core.py` (presumably yours, t2426) that adds: an unreadable current task file never closes the pane, even for a parent id. The docs do not mention that rule. If your change lands with that behaviour, that sentence (and minimonitor's `n` behaviour, if it shares the helper) may need the exception added. Claim only; please verify against your own diff.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-04T08:46:01Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-06T16:40:19Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-07T08:16:49Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:ba138b7754529784

> **✅ gate:risk_evaluated** run=2026-12-07T08:16:49Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2426/risk_evaluated_2026-12-07T08:16:49Z-risk_evaluated-a1.log`
