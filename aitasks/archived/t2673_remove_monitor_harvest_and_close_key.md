---
priority: medium
priority_changed_at: 1798563910268-1aeb4e3a
priority_reasons: [cleanup, user_facing]
priority_explanation: "The sitrep guide and the sitrep agent send people to a key that fails in the normal setup. Removing it and describing freeze, then drop, ends that. Doing it before t2592 and t2546 makes those smaller."
priority_verified_at: 2026-12-29 19:05
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: [t2584_3]
issue_type: enhancement
status: Done
labels: [sitrep, monitor, minimonitor]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2584
followup_kind: verification_failure
implemented_with: claudecode/opus5_6
created_at: 2026-12-29 09:33
updated_at: 2026-12-31 13:03
completed_at: 2026-12-31 13:03
archival_id: arc_f0017efc9c8dfb2d
---

## Goal

Remove the harvest-and-close key `h` from `ait monitor` and `ait minimonitor`,
and point every place that recommends it to the route the user actually uses:
freeze an agent you are not done with (`f`), then drop it when you are (`k`, or
from the sitrep Frozen tab).

## Why remove it and not repair it

Decided with the user on 2026-12-29:

- **Freezing is safer.** A frozen agent keeps its whole output and can be resumed.
  `h` on a running agent normally leaves only the todo items that the harvest
  recognised in the text, and then offers to close the agent before anyone has
  reviewed the output.
- **The rest is a duplicate.** On a frozen agent, `h` → **Drop** ends in the same
  `_drop_frozen` call as `k`, and that drop harvests by itself first.
- **Harvesting is automatic elsewhere:** at the end of a workflow, after a freeze,
  before a drop, and in the maintenance pass every 10 minutes.

It is also broken. With the monitor status server, which is the default, `h` stops
with `MonitorClient: '_tmux_async' is producer state, not served by the
subscription`. That was found by check 11 of the manual verification t2584_5.

**Accepted loss:** harvesting and closing a running agent in one step. `k` on a
running agent still kills it without saving anything, as before. Changing that is
not part of this task.

## What goes

Checked against the code at `dc01626af`.

- The `h` binding (`harvest_close`) in `monitor_app.py` and `minimonitor_app.py`,
  and in `minimonitor_keys.py` its hint segment and its help entry.
- In `monitor/sitrep_close.py`: `action_harvest_close` and everything only it
  reaches, which includes `HarvestResultDialog`, `parse_harvest_output` with its
  report classes, `item_titles`, the run-identity reads and the guarded close.
  Also `_close_live_after_harvest` in both apps.
- `TmuxMonitor.kill_agent_run_guarded` and its entry in `GATEWAY_NAMES`
  (`status_client.py`). `h` is its only caller. The condition helper it uses
  (`helper_panes.all_of`) is shared with the helper sweep and stays.
- The tests of these parts. `tests/test_monitor_sitrep_harvest_close.py` also
  covers `S`, the item count and the maintenance order: keep those.
  `tests/test_monitor_frozen_drop_line.py` uses the dialog for some of its checks.
  `tests/test_sitrep_window.py` has one, `test_h_refuses_the_tui_pane`.
  `tests/test_monitor_harvest_close_live.sh` and
  `tests/test_kill_agent_run_guarded.sh` test only the removed parts.

## What stays

- `S` (open sitrep), `SitrepNowCounter`, `format_sitrep_term` and the timeouts and
  script paths in `sitrep_close.py` that `monitor_shared.py` and the sitrep TUI
  import. The file name may then no longer fit.
- Every automatic harvest, and `k` in both monitors, `ait frozenagent` and the
  sitrep TUI.

## Text that sends people to `h`

- `lib/frozen_processing.py`, the "is still frozen … To drop it, press h" line.
- `.claude/skills/aitask-sitrep/SKILL.md.j2`, two places that name the drop routes.
  Regenerate the goldens in the same commit.
- `website/content/docs/`: `workflows/sitrep.md` (step 7 and the `>a` step),
  `tuis/monitor/reference.md` (key table and the "Harvest (h)" section, which other
  pages link to), `tuis/minimonitor/reference.md`, `tuis/frozenagent/reference.md`.
  Describe freeze, then drop, as the way to close an agent that is not done.
- `aidocs/framework/sitrep.md`, mainly the monitor-surface row, the section
  "`h` — harvest-and-close" and "Drop routes".
- Comments in `lib/frozen_sitrep.py`, `lib/sitrep_harvest.py`, `lib/helper_panes.py`,
  `monitor/monitor_shared.py` and `monitor/monitor_core.py`.
- Published pictures that show `h:harvest` in the minimonitor's key hints:
  `aitasks_minimonitor_main_view.svg`, `aitasks_sitrep_tui_main_view.svg` and
  `aitasks_tui_switcher_from_minimonitor.svg` in `website/static/imgs/`. Regenerate
  them with the `aitask-docs-screenshots` skill. t2669 already plans the sitrep one.

## To decide while planning

- `aitask_sitrep_harvest.sh capture` has no other caller than `h`, apart from its
  own tests. Remove it, or keep it as a command-line verb. See t2182 first, which
  is about harvesting other captures.
- What a saved user shortcut for `harvest_close` does once the action is gone. It
  must not break the start of either monitor.

## Related tasks

- **t2592** and **t2546** name the harvest-and-close path as one of the drop paths
  they change. Send both a note when this lands.
- **t2590** (sitrep redesign) should not bring the key back.
- The note in the Inbox was written when this task was still about repairing `h`.
  Its point 3 still holds: `tests/test_monitor_client_surface.py` does not read
  `sitrep_close.py`. Add the file to its list if it still uses the monitor after
  the removal.

## Verification

- `h` does nothing in either monitor and appears in no footer, hint or help.
- `S`, `k` on a running and on a frozen agent, and the maintenance harvest work as
  before, with the status server on and with `AITASKS_MONITOR_SERVER=0`.
- No remaining text in the code, the sitrep skill or the docs names `h` as a way to
  harvest or drop.
- `aitask_skill_verify.sh`, `check_links.py --build` and the affected tests pass.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2584_5** id=2026-12-29T16:59:59Z.a7fed02945047d810c6cd278 from=t2584_5 at=2026-12-29T16:59:59Z base=dc01626af65a98bea6cb0a4d0207257df25b924a base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2584_5, whose verification run created this task. Four things its text lacks. Checked against the code at dc01626af; I have not tried any fix.
> | 
> | 1. How long it has been broken. The two `_tmux_async` calls, the refusal in `MonitorClient.__getattr__` and the server mode being on by default are all in the v0.41.0 tag (2026-11-10). So `h` has probably failed in the default setup in every release since. This is read from the code, not from running the old versions.
> | 
> | 2. A probable earlier sighting. t2415 (done 2026-12-03) quotes `HARVEST FAILED: internal:AttributeError`, the same exception type this refusal raises. That task only made the dialog show the message, and its plan records no upstream defect. That it was the same failure is an inference.
> | 
> | 3. Why the guard test stayed green. `tests/test_monitor_client_surface.py` exists to catch exactly this: a monitor name that is neither defined on `MonitorClient` nor in `GATEWAY_NAMES`. It reads only the files in its `SCANNED` tuple, and `monitor/sitrep_close.py`, a mixin of both apps, is not in it. I ran its own extractor over the other tracked Python files under `.aitask-scripts/`: `sitrep_close.py` is the only unlisted file with matches, and `_tmux_async` the only name not served. The extractor sees `self._monitor`, `self._app._monitor` and local aliases of `self._monitor`, nothing else. Adding the file to `SCANNED` should make the test fail before the fix. A tuple kept by hand can miss the next mixin in the same way.
> | 
> | 4. Test doubles. `_Mon` in `tests/test_monitor_sitrep_harvest_close.py` defines `_tmux_async` and not `tmux_run_async`, so switching the calls to the public name needs that double updated. `tests/test_monitor_harvest_close_live.sh` replaces `_tmux_async` on the monitor instance; `TmuxMonitor.tmux_run_async` calls it internally, so that spy should still see the calls. Not run.

> **👁 note:read** id=2026-12-29T17:25:09Z.22f36290c4d98cb0cd993db4 by=t2673 at=2026-12-29T17:25:09Z mode=explicit ids=2026-12-29T16:59:59Z.a7fed02945047d810c6cd278

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-30T16:46:29Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-30T19:53:51Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-31T10:52:22Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-31T11:03:31Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:f0355181ecbaf7f8

> **✅ gate:risk_evaluated** run=2026-12-31T11:03:31Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2673/risk_evaluated_2026-12-31T11:03:31Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-31T11:03:56Z status=pass attempt=1 type=human
>
> Note: archival:arc_f0017efc9c8dfb2d
