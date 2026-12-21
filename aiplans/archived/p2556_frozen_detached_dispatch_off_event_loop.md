---
Task: t2556_frozen_detached_dispatch_off_event_loop.md
Base branch: main
Output branch: main
---

# t2556 — Move the frozen detached dispatch (F batch + drop) off the event loop

## Context

Two dispatch helpers in `AgentMarksMixin` (`.aitask-scripts/monitor/monitor_shared.py`) call the
**synchronous** `self._monitor.tmux_run(...)` from Textual UI handlers:

- `_run_frozen_detached_batch` is used by the F frozen viewers dialog (t2462_3). It is reached
  through `_start_fleet_batch` from the dialog's choice handler (open) and from the close
  confirmation's callback (close).
- `_run_frozen_detached` is used by `_drop_frozen_record`. That covers `k` on a frozen agent
  (`_drop_frozen`, from both apps' `_confirm_drop_frozen` and from sitrep `_drop_after_harvest`)
  and the pick flows' opt-in drop (`_startup_tick`).

A slow tmux call blocks the UI for its whole duration. In the t2462_3 review, a 250 ms tmux call
held back a 20 ms heartbeat until 250 ms. The fix is to send both dispatches through the async
gateway `self._monitor.tmux_run_async` (`monitor_core.py:3183`), which has the same
`(rc, stdout)` contract. It must keep t2462_3's token ownership and one-batch-at-a-time rule, and
the drop's ordering: "Dropping…" and the poll start only after a successful dispatch.

Only `monitor_shared.py` and four test files change. `monitor_app.py`, `minimonitor_app.py` and
`sitrep_close.py` keep calling the sync `_drop_frozen(snap)`, which does not change.

## Coordination (shared file, before the first edit)

When planning started, `monitor_shared.py` held t2536's uncommitted REVIEW-phase hunk. That task
has since **landed and been archived** (commit 3d8e5ae90, and HEAD carries its
`PHASE_COLOUR_REVIEW` line). At the Checkpoint the file and all four test files are clean against
HEAD. Two later commits to the file (t2566, t1925) touch none of the planned functions.

- Right before the **first** write to each file, check `git diff --quiet HEAD -- <file>`. This
  checkout is shared with other sessions, and the planning-time snapshot is not the gate.
- If another session has dirtied a planned file by then, **stop and ask**: wait, send an
  `./ait note` handover, or Approve-and-stop and use a worktree.
- Commit only by path (`git commit -- <paths>`), never the shared index.

## Implementation steps (all in `.aitask-scripts/monitor/monitor_shared.py` unless noted)

1. **Make the gateway helpers async.**
   - `_run_frozen_detached` becomes `async def`. It runs
     `rc, _out = await self._monitor.tmux_run_async(self._frozen_detached_args(argv))` and returns
     `rc == 0`. Any `Exception` from the gateway counts as a failed dispatch (`False`).
     `CancelledError` is a `BaseException`, so it still propagates.
   - `_run_frozen_detached_batch` changes the same way, using
     `self._frozen_detached_batch_args(argvs)`.
   - The enclosing function names and argv expressions stay exactly as they are, so both
     `REVIEWED` entries in `tests/test_control_routed_explicit_targets.py:155-160` keep matching
     (the scanner keys on file, function and `ast.unparse(argv)`, and walks `async def` too). Only
     the comment above those entries changes: it now says the calls go through the async gateway.
   - Update the section note at about line 1696 ("HOW an action is dispatched"). It should say the
     detached `run-shell -b` job is sent through the async gateway so that a tmux stall never
     blocks the UI.

2. **Drop path.**
   - `_drop_frozen_record` becomes `async def`. It awaits `_run_frozen_detached(argv)`; on failure
     it shows "Could not dispatch the drop" (error) and returns `False`. Only after a successful
     dispatch does it show "Dropping…", call `self._poll_frozen_outcome(record_id)` and return
     `True`. The argv rules for `expect` do not change.
   - `_drop_frozen(snap)` stays **sync**, so the app callbacks and sitrep need no change. It now
     calls a new sync seam, `_dispatch_frozen_drop(record_id, expect=None)`. That seam runs
     `self._run_frozen_worker(self._drop_frozen_record(record_id, expect=expect),
     name="frozen_drop", on_fail=…)`. The helper (defined in step 3) is a nonfatal `frozen-ops`
     worker whose scheduling is exception-safe. If scheduling fails, `on_fail` shows "Could not
     dispatch the drop" (error).
   - `_startup_tick` changes to `if await self._drop_frozen_record(target.record_id, expect=target):`.
     That line is already inside the `try` whose `finally` calls `stop_timer()`, so the
     "no await after stop" rule still holds.
   - Audit: after the change, no un-awaited call to `_drop_frozen_record` may remain. A coroutine
     is truthy, so `if self._drop_frozen_record(...)` would report "dispatched" and never run. See
     post-phase [await_audit].

3. **Batch path: token ownership kept, now across an await.**
   - `_start_fleet_batch(action, targets, skipped, token)` becomes `async def`. It **owns** the
     token for the whole batch, dispatch **and** outcome poll, and **awaits the poll directly**
     (review round 2, concern 1):
     ```python
     if self._fleet_token is not token:          # not ours: refuse, never release
         self.notify("That frozen-viewer batch is no longer current — not dispatched", severity="warning")
         return
     try:
         if not await self._run_frozen_detached_batch([t.argv for t in targets]):
             self.notify("Could not dispatch the batch", severity="error")
             return
         verb = "Opening" if action == "open" else "Closing"
         self.notify(f"{verb} {len(targets)} viewer(s)…")
         await self._poll_census_outcome(action, targets, skipped, token)
     finally:
         self._fleet_release(token)   # every exit: failed dispatch, cancel, exception, poll done
     ```
   - **Remove `_dispatch_fleet_poll`.** Its only production caller was `_start_fleet_batch`
     (`monitor_shared.py:2310`), and nothing refers to the worker name `frozen_fleet_poll`. Once
     tmux has accepted the job, there is no second scheduling point that could fail and free the
     token while that job runs. The token is held until the poll ends: the grace period expires
     or every target settles.
   - The release in `finally` is unconditional and safe:
     - `_poll_census_outcome` already releases the token in its own `finally`.
     - `_fleet_release` only clears a **matching** token, so the second release is a no-op.
     - No `await` separates the poll's release from this one, so no other handler can reserve a
       new token in between.
   - `_poll_census_outcome` itself does not change. Its docstring now names
     `_start_fleet_batch` as its caller.
   - `_handle_fleet_choice`, open branch: set `handed = True` and then
     `await self._start_fleet_batch("open", ...)`. Ownership passes to `_start_fleet_batch` before
     the await, and its own `finally` releases the token on every exit.
   - Close branch: the `confirmed(yes)` callback stays sync. On `yes` it calls a new sync seam,
     `_dispatch_fleet_batch(action, targets, skipped, token)`, which runs
     `self._start_fleet_batch(...)` as a worker (`name="frozen_fleet_batch"`). On `no` it
     releases, as today.
   - **Exception-safe scheduling (review concern 1).** A coroutine handed to `run_worker` that
     never starts never runs its `finally`. Textual's `run_worker` creates the `Worker` and then
     starts it via `add_worker`, and it can raise in between. So every seam that hands work to a
     worker goes through one helper:
     ```python
     def _run_frozen_worker(self, work, *, name: str, on_fail) -> None:
         """Run ``work`` as a nonfatal `frozen-ops` worker; if scheduling raises, close the
         never-started coroutine and run ``on_fail`` (it would otherwise never run its finally)."""
         try:
             self.run_worker(work, name=name, group="frozen-ops",
                             exclusive=False, exit_on_error=False)
         except Exception:          # noqa: BLE001 - scheduling failed; work never ran
             work.close()
             on_fail()
     ```
     It keeps the existing workers' nonfatal policy (`exit_on_error=False`). Callers:
     - `_dispatch_fleet_batch`: `on_fail` releases the token with `_fleet_release(token)`, which
       releases **only the matching token**, and shows "Could not dispatch the batch" (error).
     - `_dispatch_fleet_choice` (from t2462_3) has the same hazard: the token is reserved just
       before it. It gets the same release plus "Could not handle the choice" (error).
     - `_dispatch_frozen_drop` (step 2): no token. `on_fail` shows "Could not dispatch the drop"
       (error).
   - One batch at a time still holds. The token stays reserved through the in-flight dispatch
     and the poll, so a choice that arrives meanwhile gets `_fleet_reserve() is None` and is
     refused with "still running".
   - The choice worker (open) and the `frozen_fleet_batch` worker (close) now last for the
     poll's grace period. Both are in group `frozen-ops` with `exclusive=False`, so nothing else
     is cancelled by them.
   - Update the docstrings of `_start_fleet_batch` and `_handle_fleet_choice` to describe the
     ownership handoff.

4. **Update the existing tests to the async contract** (no behavioural assertion is dropped).
   - `tests/test_frozen_fleet_dialog.py`, `_FakeMonitor`:
     - `tmux_run_async` records `run-shell` calls in `tmux_calls` and returns `(self.rc, "")` for
       them. Every other call keeps today's `own_window` behaviour.
     - The sync `tmux_run` becomes a trip-wire that raises `AssertionError`, so every existing
       batch test also proves that the sync gateway is never used.
     - `_MixinFixture.armed` stubs `_dispatch_fleet_batch` as
       `asyncio.run(app._start_fleet_batch(...))`, so `cb(True)` still dispatches inline.
     - The fixture's `_dispatch_fleet_poll` stub becomes an **async** stub of
       `_poll_census_outcome`. It records
       `(action, ids, token, app._fleet_token is token)`, so a test can still prove the poll
       received the batch's own, still-held token.
     - **The stub is opt-in, for the batch-dispatch tests only.** `_MixinFixture` gets a class
       attribute `STUB_POLL = False`, and `armed` installs the instance stub only when
       `self.STUB_POLL` is true. `FleetBatchTests` and the new `FleetDispatchOffLoopTests` set
       `STUB_POLL = True`.
     - `FleetPollTests.armed_poll` (`tests/test_frozen_fleet_dialog.py:1783`) inherits `armed`
       and keeps the default, so its tests still drive the **real** `_poll_census_outcome`. To
       catch a regression, `armed_poll` also asserts
       `"_poll_census_outcome" not in vars(app)`.
     - Adjust the tests that read the token after a batch:
       - `test_open_dispatches_one_job…` and `test_a_second_choice_is_refused…` assert that the
         poll saw the token held, and that afterwards the token is released (`None`), now by the
         batch's own `finally`.
       - The manual `app._fleet_release(token_a)` in the second test is removed.
       - "Refused while in flight" stays covered by the gated test 5(b).
     - `FleetPollTests` (around `tests/test_frozen_fleet_dialog.py:1813`) drives the real
       `_poll_census_outcome` directly. Its only change is the `armed_poll` guard assertion
       above, and its verdict and token-release assertions stay as they are.
   - `tests/test_pick_frozen_drop.py`:
     - In `BareDropArgvTests`, `_drop_frozen` runs through a `run_worker` stub that records
       name and group and runs the coroutine. `_drop_frozen_record` is driven with `asyncio.run`.
     - The `_Host._drop_frozen_record` override in the real-Textual-timer startup test becomes
       `async def`, and it **yields before recording**: `await asyncio.sleep(0.05)` first, then
       `self.dispatched.append(...)`, then `return True` (review concern 3). `Timer.stop()`
       cancels the task that runs the tick, so stopping the timer before the dispatch's await
       finishes would cancel it during that sleep, and the test's
       `[(RID, TARGET)] == app.dispatched` would fail. Negative control, run once and not
       committed: temporarily move `stop_timer()` ahead of the dispatch in `_startup_tick` and
       confirm the test fails.
   - `tests/test_monitor_frozen_filter.py`, `test_drop_uses_the_leased_frozen_verb…`: add
     `tmux_run_async` to the fake monitor (recording into `tmux_calls`), and set
     `app.run_worker = lambda w, **kw: asyncio.run(w)`.
   - `tests/test_control_routed_explicit_targets.py`: update the comment only. The entries stay
     as they are, and the test must keep passing with no change to them.

5. **New tests: the loop stays responsive** (tests that cannot pass vacuously).
   - The harness, a shared helper in each file: inside `asyncio.run`, schedule
     `loop.call_later(0.02, mark)`, then await the dispatch. The fake gateway's `tmux_run_async`
     does `await asyncio.sleep(0.25)` for `run-shell`, and its sync `tmux_run` raises. The test
     asserts that `mark` fired at under 0.1 s.
   - **Harness control:** run the same harness with a fake whose async method calls
     `time.sleep(0.25)`, which blocks like the old sync call. It must measure 0.2 s or more,
     which shows the harness does detect a stalled loop.
   - **Batch** (`test_frozen_fleet_dialog.py`, a new class `FleetDispatchOffLoopTests`, run for
     both apps):
     - (a) The heartbeat fires on time during `_start_fleet_batch`.
     - (b) With a fake gated on an `asyncio.Event`, a second choice that arrives mid-dispatch is
       refused ("still running") and dispatches nothing. Then the gate is released: the poll
       runs with the same token, which is still held during the poll and released only after it.
     - (c) A worker cancelled mid-dispatch (the task is cancelled while the fake awaits) releases
       the token and starts no poll.
     - (c2) A worker cancelled **during the poll** (an async poll stub that blocks on an event)
       also releases the token.
     - (c3) Once a dispatch succeeds, no scheduling call happens before the poll runs:
       `run_worker` is set to raise, and the batch still polls and then releases.
     - (d) A gateway that raises `RuntimeError` gives "Could not dispatch the batch" and releases
       the token.
     - (e) `rc=1` releases the token (the existing `test_a_failed_dispatch_releases` still covers
       this).
     - (f) A stale token passed to `_start_fleet_batch` is refused, and the current holder is
       not released.
   - **Drop** (`test_pick_frozen_drop.py`, a new class `DropDispatchOffLoopTests`):
     - (a) The heartbeat fires on time during `_drop_frozen_record`.
     - (b) Ordering: while the gated dispatch is in flight there is no "Dropping…" and no
       `_poll_frozen_outcome` call. After `rc=0`, both happen in that order. After `rc=1` there
       is an error toast and no poll.
     - (c) `_drop_frozen` hands a `frozen_drop` worker in group `frozen-ops` to `run_worker` and
       makes no synchronous tmux call.
   - **Scheduling-failure tests (review concern 1)**, in `FleetDispatchOffLoopTests` and
     `DropDispatchOffLoopTests`. In each, `run_worker` captures the coroutine and then raises
     `RuntimeError`, and the test calls the **real** seam (it deletes the fixture's instance stub
     with `del app._dispatch_fleet_batch`):
     - `_dispatch_fleet_batch` and `_dispatch_fleet_choice` with the
       current token: nothing escapes, the token is released, the error toast is shown, and the
       captured coroutine is `CORO_CLOSED` (`inspect.getcoroutinestate`), so no
       "never awaited" warning is emitted.
     - The same seams with a **stale** token, while a newer token B is reserved: B is still
       held afterwards, which shows that only the matching token is released.
     - `_dispatch_frozen_drop`: nothing escapes, "Could not dispatch the drop" is shown, the
       coroutine is closed, and no poll starts.

### Post-phase (risk mitigations)

1. [await_audit] Add a committed static test `AwaitedCallSitesTests` to
   `tests/test_pick_frozen_drop.py`:
   - It parses every `*.py` under `.aitask-scripts/` with `ast`, keeping parent links.
   - For every `Call` whose attribute name is in `{"_drop_frozen_record", "_run_frozen_detached",
     "_run_frozen_detached_batch", "_start_fleet_batch", "_poll_census_outcome"}`, it asserts the
     call is either the operand of an `Await` or the **first positional argument** of a
     scheduling call named `_run_frozen_worker`, `run_worker`, `asyncio.run` or `create_task`.
   - The intended sites are:
     - `_drop_frozen_record`: awaited in `_startup_tick`, and passed to `_run_frozen_worker` in
       `_dispatch_frozen_drop`.
     - `_start_fleet_batch`: awaited in `_handle_fleet_choice`, and passed to
       `_run_frozen_worker` in `_dispatch_fleet_batch`.
     - `_poll_census_outcome`: awaited in `_start_fleet_batch`.
     - Both `_run_frozen_detached*`: awaited.
   - It also asserts that `_run_frozen_worker` itself passes `work` straight to `run_worker`.
   - It also asserts that it found at least one site of each name. This guards against a vacuous
     pass, for example a renamed method that the scan never reaches.
   - Negative control, run once and not committed: add an un-awaited
     `if self._drop_frozen_record(x, expect=None):` to a scratch copy and confirm the scan flags
     it. Do this by pointing the scan's root at a temporary directory that holds the copied
     module.

   Then run the four touched suites with
   `python3 -m pytest -W error::RuntimeWarning -W error::pytest.PytestUnraisableExceptionWarning …`.
   The "never awaited" warning is raised while a coroutine is being finalized, and pytest 8.4
   turns it into `PytestUnraisableExceptionWarning`. With `error::RuntimeWarning` alone the run
   exits 0 (reproduced in review), so both flags are required (review concern 2). This runtime
   check works under pytest only. The static AST test above works with either test backend and
   is the primary guard.

## Follow-up task (review concern 4, out of scope here)

Sync **reads** still run on the event loop before a drop dispatch:
- `_frozen_drop_veto` → `get_pane_option_sync` (`monitor_shared.py` ~2020), reached from the
  async `_startup_tick`.
- `_kill_target_state` → `get_pane_option_sync` (~1284).
- sitrep `_drop_after_harvest` → `get_pane_option_sync` (`sitrep_close.py:661`).

After approval, at the start of Step 7 (plan mode is read-only), create a separate task with
`aitask_create.sh --batch`:
- performance, priority medium, effort medium;
- labels `frozen_agents,monitor,minimonitor,ui`;
- anchor 2462, `followup_kind: review_finding`.

Its scope is to move those reads to the async `get_pane_option` (`monitor_core.py:3222`) while
keeping their identity checks: the same record id, and fail-closed `"unverified"` on a failed
read. This changes the call shapes of `_kill_target_state` and `_drop_after_harvest` (sitrep, and
the kill path's callers), which is too wide for this task.

## Verification

- `python3 -m pytest -W error::RuntimeWarning -W error::pytest.PytestUnraisableExceptionWarning tests/test_frozen_fleet_dialog.py tests/test_pick_frozen_drop.py tests/test_monitor_frozen_filter.py tests/test_control_routed_explicit_targets.py -q`
  passes, including the new classes. Also run each file with `python3 -m unittest`.
- Also run `tests/test_monitor_sitrep_harvest_close.py`, `tests/test_monitor_pick_launch_sites.py`
  and `tests/test_monitor_markup_literal_sinks.py`. These stub or drive `_drop_frozen` and
  `_confirm_drop_frozen`.
- `bash tests/test_frozen_fleet_batch_live.sh`: real tmux, and the argv builder is unchanged.
- Negative control, run once during implementation and not committed: temporarily switch
  `_run_frozen_detached_batch` back to the sync gateway and confirm that the new heartbeat test
  and the trip-wire both fail. Then restore the async version.
- Step 9 (Post-Implementation): the code commit is made by path, and archival follows the
  task-workflow.

## Risk

### Code-health risk: low
- `_drop_frozen_record` and `_start_fleet_batch` change from sync to async. A missed `await` leaves a coroutine, which counts as true, so the caller reports "dispatched" and nothing runs · severity: low (residual: addressed by inline post-phase await_audit) · → mitigation: inline post-phase await_audit
- Token ownership now spans an await. A scheduling failure in `run_worker` is handled by `_run_frozen_worker` (step 3), which closes the coroutine and releases the matching token. One gap remains: a worker that is scheduled and then cancelled by Textual before its first step (app shutdown only) never runs its `finally`. That only matters at app exit · severity: low · → mitigation: none (accepted)
- With the poll awaited inline, the open/close workers stay alive for the grace period instead of handing off to a separate poll worker. This is the same lifetime the poll worker had, and the group is non-exclusive · severity: low · → mitigation: none (accepted)
- `_run_frozen_worker` also changes the existing `_dispatch_fleet_choice` seam from t2462_3. Its signature is unchanged and only its failure path is new. The fixture's instance stubs still apply, and the new scheduling-failure tests cover the real seam · severity: low · → mitigation: none (accepted)
- A dispatch that is cancelled or raises after tmux accepted the job releases the token without starting a poll, so a later batch could overlap with that job. Today's transport failure (rc=-1) has the same ambiguity · severity: low · → mitigation: none (accepted)
- The heartbeat timing thresholds (under 0.1 s vs 0.2 s or more) could flake on a loaded machine. The margin is wide (the fake stalls 0.25 s against a 0.02 s heartbeat), and the harness control proves the test can fail · severity: low · → mitigation: none (accepted)

### Goal-achievement risk: low
- None identified.

### Planned mitigations
- timing: post-phase | name: await_audit | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: un-awaited call to a now-async dispatch method (code-health, medium) | desc: static AST test that every call to the now-async dispatch/poll methods is awaited or passed to _run_frozen_worker/run_worker/asyncio.run/create_task, plus the touched suites run with -W error::RuntimeWarning -W error::pytest.PytestUnraisableExceptionWarning

## Post-Review Changes

### Change Request 1 (2026-12-21 15:20)
- **Requested by user:** (1) the `AwaitedCallSitesTests` scan parsed all ~345 production files although only one names an audited method — prefilter by source text before `ast.parse`, keeping the repository-wide search and the non-vacuity assertions; (2) the heartbeat helper was duplicated in two test files — extract one shared helper.
- **Changes made:** `scan_async_dispatch_calls` now skips a file whose text names none of the audited methods (a call `x.<name>(…)` always contains the name's text, so no call site can be skipped); 1.89 s → 0.09 s, same 7 sites, same empty violation list. `heartbeat_lateness` moved to the new `tests/lib/loop_heartbeat.py`; both suites import it with `tests/lib` APPENDED to `sys.path` so a test helper can never shadow a production module.
- **Files affected:** `tests/test_pick_frozen_drop.py`, `tests/test_frozen_fleet_dialog.py`, `tests/lib/loop_heartbeat.py` (new).

## Final Implementation Notes
- **Actual work done:** `_run_frozen_detached` and `_run_frozen_detached_batch` are now `async` and send their argv through `self._monitor.tmux_run_async`. A gateway exception counts as a failed dispatch, and `CancelledError` still propagates. `_drop_frozen_record` and `_start_fleet_batch` are now coroutines. `_drop_frozen(snap)` stays sync for its callers (both apps' `k` confirm and sitrep `_drop_after_harvest`) and hands the drop to the new `_dispatch_frozen_drop` seam. `_startup_tick` awaits the bound drop inside its existing `try/finally stop_timer()`. The new `_run_frozen_worker` helper schedules every frozen-ops worker (`frozen_drop`, `frozen_fleet_batch`, `frozen_fleet_choice`), keeps the nonfatal `exit_on_error=False` policy, and when `run_worker` raises it closes the never-started coroutine and runs `on_fail`. `_start_fleet_batch` refuses a stale token, owns the current token through the dispatch AND the awaited `_poll_census_outcome`, and releases it in `finally`. `_dispatch_fleet_poll` and the `frozen_fleet_poll` worker were removed, as was their only caller.
- **Deviations from plan:** None in behaviour. The heartbeat harness, which the plan placed "in each file", now lives once in `tests/lib/loop_heartbeat.py` (review change request 1). The AST audit prefilters files by source text (change request 1).
- **Issues encountered:** The live t2536 hunks in `monitor_shared.py` had landed and been archived before the first edit, so the per-file `git diff --quiet HEAD` gate was clean. At commit time `tests/test_monitor_sibling_row_render.py` carried another session's uncommitted edits. It is not this task's and was left out of the commit.
- **Key decisions:** The outcome poll is awaited inline rather than handed to a second worker. Once tmux has accepted the job there is no scheduling point that could fail and free the token while that job runs. Tests: the fake sync gateway raises on `run-shell` (trip-wire), and async fakes yield before recording so cancellation-sensitive paths are exercised. The startup-timer override sleeps 50 ms before it records. The suites run with `-W error::RuntimeWarning -W error::pytest.PytestUnraisableExceptionWarning`. In-memory negative controls (not committed) all failed as intended: sync batch gateway, blocking dispatch, `stop_timer()` moved before the drop, no `finally` release, naive scheduling without the `except`, and toast or poll before the dispatch reply. The AST audit's own control (a scratch module with an unawaited call) is committed as a test.
- **Documentation review:** No documentation changed.
- **Upstream defects identified:** None
