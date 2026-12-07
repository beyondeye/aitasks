---
priority: medium
effort: low
depends: []
issue_type: bug
status: Implementing
labels: [monitor]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
followup_kind: upstream_defect
created_at: 2026-12-06 17:56
updated_at: 2026-12-06 18:10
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

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-07T09:19:08Z status=pass attempt=1 type=human
>
> Note: deferred
