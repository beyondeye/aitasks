---
priority: medium-high
risk_code_health: low
risk_goal_achievement: medium
effort: medium
depends: []
issue_type: feature
status: Done
labels: [sitrep, frozen_agents]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2584
implemented_with: claudecode/opus5_6
created_at: 2026-12-21 22:52
updated_at: 2026-12-22 17:45
completed_at: 2026-12-22 17:45
archival_id: arc_2368865aee252bf1
---

## Context

Part of t2584 (guided workflow for one frozen agent in the sitrep TUI). This
child builds the **status core** every other child consumes: one derivation, in
`lib/`, of a frozen agent's independent processing statuses. The shared design
(status model, attribution, "finished" rule, next-action order, decision loop,
discipline) is in the committed parent plan
`aiplans/p2584_sitrep_guided_frozen_agent_workflow.md` ("Architecture" and
"The decision loop"). That plan is the spec; this task restates the parts this
child owns.

Why: today drop eligibility (the badge), review state (`focus show`) and
triage state are scattered. An unharvested or unlinked frozen agent is
invisible in the sitrep TUI (`FrozenSourceIndex` skips it), and nothing
separates "eligible to drop" from "finished processing".

## Key files to modify

- `.aitask-scripts/lib/sitrep_focus.py`
  - add `ShowStatus` (frozen dataclass) and `show_status(snap)`; `cmd_show`
    (around line 1086) prints from it, byte-identically;
  - extract `record_matches(rec, arg)` from `resolve()` (around line 722):
    the id / window / `_task_matches` union. `resolve()` uses it.

  **GATE:** this file has uncommitted edits from t2544 (`complete` under the
  focus lock). Do not edit it until they land (`git status --short` on the
  file); rebase onto them.
- NEW `.aitask-scripts/lib/frozen_processing.py` (stdlib + lib only; never
  imports a TUI, per `tests/test_no_lib_to_tui_import.sh`). Public API:
  - `list_records(root)`: this repository's frozen records
    (`agent_sessions.load_safe()`, state frozen including unsettled ones,
    `sitrep_harvest.canonical_root(rec.root) == root`, memoised per distinct
    `rec.root` within a scan; excludes `sitrep_harvest.is_sitrep_window`);
  - `status(record_id, root, store_dir) -> AgentStatus`, `status_for(rec)`;
  - `FrozenProcessingTracker.scan(root) -> {id: AgentStatus}` (never raises);
  - `matches(status, query)`, `row_text`, `drop_confirm_lines(status)` (≤3
    plain lines);
  - tables `UNKNOWN_TEXT`, `RECOVERY`, `ELIGIBILITY_TEXT`, `NEXT_LABELS`.

  The module docstring is the contract, in `sitrep_focus` style.
- `aidocs/framework/sitrep.md`: a new section "Processing status of a frozen
  agent", plus a pointer from "Focused review of one frozen agent".
- NEW `tests/test_frozen_processing.py`; `tests/test_sitrep_focus.py`.

## The model (the parent plan is authoritative)

`AgentStatus` fields:

- `record` (id, window, task, frozen_at, instance, digest);
- `capture`: present / empty / missing / unknown;
- `harvest`: certified_linked / certified_unlinked / unharvested /
  not_needed / unknown;
- `review`: not_started / partial(covered,total,noted,through) /
  done(at,items) / stale(why) / unavailable(capture_missing) / unknown;
- `triage`: the `LINK:triage` and `LINK:review` items with their states;
- `outstanding`: open question/action items that are confirmed current and
  not linked;
- `candidates`: open items that match only by task or window;
- `tracked`: task and watch items;
- `drop`: eligible / harvest_first / unknown;
- `finished`: yes / no / unknown;
- `next`.

Rules:

- **Drop** uses the gate's predicate: `agent_sessions.receipt_certifies(lines,
  snap.data)` on the receipt read with `frozen_sitrep.read_versioned` inside
  the guarded window. An empty or missing capture is eligible. Never
  `snap.valid`, which is the strict harvest-ownership check that feeds only
  the `harvest` field.
- **Missing capture**: review is `unavailable`, finished is
  `unknown(capture_missing)`, never yes. **Empty capture**: reviewable (an eof
  read, then `complete`).
- **Attribution** follows the `>a` step-6 candidate rule: `LINK` items, the
  current marker's `items=`, items `related:` to those, and items whose origin
  names `task=t<N>` or `agent=<usable window>`. Only the first three are
  **confirmed current**. Task- or window-only matches are **candidates**: an
  open candidate gives finished `unknown(unconfirmed_item:c<N>)` and is never
  a `decide` target. A record with no task and no usable window gives
  `unknown(attribution_missing)`.
- **Decided** = `done` or `dismissed`. Task items and watches count as
  handled.
- **Finished = yes** only when the harvest is certified or not needed, the
  review is done (current instance + digest), every link is decided, there is
  nothing outstanding, no open candidate remains, attribution is possible and
  no input is unknown.
- **Next-action order**: wait (unsettled) → recovery of an unknown → review
  start/resume/again (`v` → `>a <id>`) → harvest (`r`, only when the receipt
  is gone after the review is done) → triage c<N> (`t`) → decide c<N>
  (confirmed current only) → none (missing capture) → drop_ready (advisory).
  Never recommend an action whose prerequisite is unknown.
- **Discipline**:
  - one `sitrep_focus.snapshot()` per record;
  - the WHOLE derivation is wrapped in a before/after version check of
    `frozen_sitrep.record_version(rec)` and the `stat_version` of the capture,
    the receipt, todo.md (always) and `.reviewing` / `.findings` /
    `.reviewed`. A mismatch gives an uncached `unknown(changed_during_read)`;
  - the cache is keyed on the same tokens; `unknown` is never cached;
  - no change to the snapshot API, no new retry loop.

## Pre-phase (risk mitigation, do first)

[characterize_focus_show] Before editing `sitrep_focus.py`, add
`ShowGoldenTests` to `tests/test_sitrep_focus.py` pinning the exact `focus
show` stdout for every route:

- capture present, empty and missing;
- HARVEST certified|linked, certified|unlinked, uncertified and
  receipt_unreadable;
- REVIEWED done, no, stale|digest and stale|instance;
- NOTED counted and unreadable;
- one LINK triage plus one LINK review.

They must pass before and after the extraction, unchanged.

## Reference files

- `tests/test_sitrep_focus.py` (real records and receipts, sessions file seam);
- `lib/frozen_sitrep.py`: `FrozenSitrepTracker` (the publish-gate pattern),
  `record_version`, `stat_version`, `settled`, `read_versioned`;
- `lib/agent_sessions.py`: `receipt_certifies`, `capture_harvested`;
- `lib/sitrep_todo.py`: items, origin, related;
- `sitrep_tui/sitrep_tui_directions.py` (a model-only module style).

## Verification

- `tests/test_frozen_processing.py` covers every case listed in the parent
  plan under t2584_1 "Tests": the version guard with a pause seam, the
  decision guard, the drop rule with reordered and store-less receipts, empty
  vs missing, the cache, and the next-action order.
- `bash tests/test_no_lib_to_tui_import.sh`;
  `bash tests/test_sitrep_skill_contract.sh`;
  `python3 tests/test_sitrep_focus.py`.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-22T14:19:39Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-22T14:34:41Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-22T15:45:23Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-22T15:45:44Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:413385d3b385f3b8

> **✅ gate:risk_evaluated** run=2026-12-22T15:45:44Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2584_1/risk_evaluated_2026-12-22T15:45:44Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-22T15:46:10Z status=pass attempt=1 type=human
>
> Note: archival:arc_2368865aee252bf1
