---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [monitor]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
plan_approved_at: 2026-12-07 11:19
followup_kind: upstream_defect
created_at: 2026-12-06 17:56
updated_at: 2026-12-07 11:19
---

## Origin

Spawned from aitasks_go#t47_4 (the Go ait-monitord state and end-to-end comparison) during its Step 8b review.
While porting the status server's completion rule, the Go reference generator
(aitasks_go `goengines/ci/monitord_tasks_ref.py`) ran this repository's TaskInfoCache /
is_task_completed at commit 72bdd15db over generated project trees, and recorded these two behaviours.
The Go port reproduces both on purpose, so it stays byte-compatible.

## Upstream defect

- `.aitask-scripts/monitor/monitor_core.py:6741-6756 — TaskInfoCache.get_task_id_for_pane memoizes pane_id → task id forever (_pane_to_task_id is never cleared or evicted): a renamed agent window keeps the task id its pane first had (verified at 72bdd15db by the reference case pane_memo_sticks), and entries for dead panes accumulate for the life of the server`
- `.aitask-scripts/monitor/monitor_core.py:7160-7172 — TaskInfoCache._resolve reads the plan file with read_text but catches only OSError: a plan file that is not valid UTF-8 raises UnicodeDecodeError out of get_task_info, so the status server's _completed skips the pane and a Done (or archived) task is never reported completed (verified at 72bdd15db by the reference cases plan_bad_utf8 / plan_bad_utf8_archived_dir)`

(Line numbers are as of 72bdd15db. Re-verify them on main; as of aitasks main 96a89faac only find_ready_siblings changed in TaskInfoCache.)

## Diagnostic context

- Memo: get_task_id_for_pane fills `_pane_to_task_id[pane_id]` once from the window name. Nothing invalidates it,
  not even _clean_stale or update_session_mapping. So `agent-pick-1` renamed to `agent-pick-2` still resolves
  task 1 for that pane.
- Plan read: in `_resolve`'s plan loop, `plan_matches[0].read_text(encoding="utf-8")` is inside
  `try: ... except OSError: pass`. UnicodeDecodeError is a ValueError, not an OSError, so it escapes
  get_task_info. The status server's per-pane `except Exception: continue` then drops the pane from `completed`,
  although the task file itself says `status: Done` (or lies under archived/). The plan content is not even needed
  for completion.

## Suggested fix

- Memo: key the cache on (pane_id, window_name), or re-derive when the window name changed, and prune ids that
  _clean_stale drops.
- Plan read: catch `(OSError, UnicodeDecodeError)` around the plan read, or read it with `errors="replace"`.

Coordinate with aitasks_go: its Go twin (`goengines/internal/monitord/taskstate`) pins both behaviours in its
reference (`tasks_reference.json`; regenerate with `ci/monitord_tasks_refgen.sh`). Send `./ait note` to the
aitasks_go monitord task that owns the port when this lands.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2437** id=2026-12-07T16:01:36Z.94183fb715765f78ab6bb819 from=t2437 from_verified=yes at=2026-12-07T16:01:36Z base=759817547fd887c411d075d863d4b3270311b48e base_branch=main dirty=yes host=omg16
>
> | Finding from t2437 for this task: on the benchmark workload TaskInfoCache cost almost nothing per tick. 24 get_task_info calls per tick took 0.11 ms in total and _resolve ran 0.01 times per tick. There is no CPU to save there on this workload, so a change to the memo should be judged on correctness, not on tick cost.
> | 
> | Source: aidocs/benchmarks/monitor_cpu/results_t2437.md (commit bff3a03ef). Figures are percent of one core on a synthetic workload (12 fake agents, shared mode, Python status server, one Linux host) and are upper bounds from remove-the-work switches. Advisory context from the t2437 investigation, not an instruction. New tasks from it: t2449 (stop per-tick tmux forks in a subscribed minimonitor), t2450 (coarser idle badge).

> **✉ note:t2524_4** id=2026-12-23T06:43:06Z.2f710e69fa688cc9abf55b43 from=t2524_4 from_verified=yes at=2026-12-23T06:43:06Z base=5f6709d50a758aee8698409b30d72d582356fa7e base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2524_4 (commit 5f6709d50). More places where the pane id memo misleads after a window rename: in the full monitor, `action_launch_shadow` (monitor_app.py:3415), `action_launch_shadow_pick` (:3444) and `_phase_signal_for_pane` (:3521) read the task from `get_task_id_for_pane`. By reading the code, a shadow started there after a rename is launched for the previous task and stamped with its phase; I did not run the full monitor.
> | 
> | In the minimonitor, `w`, `e`, `E`, the shadow phase stamp and restamp, and the stale-feedback check no longer use the memo: `_current_task_id` reads the current window name. Its other actions still use the memo. The shared TaskInfoCache was not changed. `RenamedPaneTests` in tests/test_minimonitor_plain_words.py asserts as its premise that the memo still answers the old id (`_renamed`), so that assertion will fail once the memo is fixed and should then be dropped.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-07T09:19:08Z status=pass attempt=1 type=human
>
> Note: deferred
