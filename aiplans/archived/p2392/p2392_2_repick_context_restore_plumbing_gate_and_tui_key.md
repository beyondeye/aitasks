---
Task: t2392_2_repick_context_restore_plumbing_gate_and_tui_key.md
Parent Task: aitasks/t2392_repick_with_prior_session_context.md
Sibling Tasks: aitasks/t2392/t2392_1_*.md, aitasks/t2392/t2392_3_*.md, aitasks/t2392/t2392_4_*.md, aitasks/t2392/t2392_5_*.md
Archived Sibling Plans: aiplans/archived/p2392/p2392_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-07 15:09
---

# t2392_2 — Restore plumbing, support gate, `ait frozenagent` key

## Context

This task wires t2392_1's digest builder and handoff store
(`.aitask-scripts/lib/repick_context.py`) into the restore engine and adds the
`C` key ("Re-pick with context") to `ait frozenagent`. Plain Restore (`R`) and
plain Re-pick (`P`) must behave exactly as they do today.

Shared design: `aiplans/p2392_repick_with_prior_session_context.md`,
Architecture §1 (gate), §2 (sweep placement), §3 (build under the lease) and
§3b (cleanup). **§3 steps 5–6 are superseded by t2392_1's API**: the archived
plan `aiplans/archived/p2392/p2392_1_*.md` ("Final Implementation Notes" →
t2392_2) and the acknowledged inbox note both apply.

Read first: `aidocs/framework/tmux_gateway.md`,
`aidocs/framework/tui_conventions.md` and
`aidocs/framework/testing_conventions.md`. The last one matters because a
Textual `@work`/thread worker still running when a `run_test` block exits fails
the enclosing test.

## Verification of this plan (2026-12-07)

The plan was checked against `main` at `3a607a439`:

- `agent_restore.py`:
  - `build_repick_argv`, `repick_blocker`, `_restore_env`, `_rollback`,
    `_launch_into_new_window`, `_Attempt`, `_restore_attempt` and `main` match
    the task description.
  - The dry-run command still starts with `env AITASK_AGENT_STRING=<v>`
    (`agent_launch_utils.resolve_dry_run_command`, `--with-agent-env`, t1850).
- `repick_context.py` (landed in t2392_1) exposes:
  - `prepare_context(record, record_id, nonce, *, budget, token=None) ->
    (ok, reason, token)`. It never raises, runs build and publish as child
    processes under one deadline and creates no file in the coordinator.
  - It requires `record["id"] == record_id` (otherwise `record_mismatch`), and
    it schedules its own token-bound staging discard on every path after the
    claim.
  - `spawn_sweep_detached()` and `spawn_discard_detached(record_id, nonce,
    token, published_too=…)`.
  - `ENV_CONTEXT = "AITASK_RESTORE_CONTEXT"`.
  - It defines no build budget of its own; this task defines it.
- The consumer marker `.claude/skills/task-workflow/prior-session-context.md`
  does not exist yet; t2392_3 creates it. Until it lands, the gate correctly
  refuses `C` in this repo with `context_unsupported:destination`. Tests use
  fixture roots that hold both markers.
- `respawn_if_stamped` has no explicit `ValueError` raise site.
  - A `ValueError` reaching `_restore_attempt` comes from the `subprocess`
    layer inside `frozen_ops.run` (e.g. an embedded NUL).
  - That can happen at the `if-shell` dispatch or at the later
    `display-message`, so it cannot be placed before or after the dispatch.
  - Decision: `ValueError` leaves `replacement` as `unknown`.
- `respawn_if_stamped` returns `"pane-gone"` both from a `_pre_read` miss
  (nothing dispatched) and from a failed or malformed after-read (dispatched).
  It returns `"server-restarted"` only after a dispatch. Its reason therefore
  cannot prove that nothing launched, which is why Step 4 adds a `dispatched`
  out-parameter.
- `frozen_ops.store` defaults to `timeout=20.0`, and `store_show` passes none,
  which is why Step 3 bounds the re-read inside the build budget.
- Textual `run_worker(exclusive=True)` cancels the other workers in the same
  group, which is why Step 6 uses one worker group per record.
- `prepare_context`'s `finally` schedules the staging discard whenever the
  coordinator survives. A build-child exit seam therefore never leaves an
  orphan, so the coordinator-death case needs the coordinator itself killed
  (post-phase).
- `agent_freeze.main` `drop` branch prints one line and returns. That is where
  the sweep spawn goes. `agent_freeze` must not import `agent_restore`;
  importing `repick_context` there is fine because it is standalone.
- `frozenagent_app._start_restore(repick=…)` runs the `resume_blocker`
  preflight synchronously.
  - `_poll_restore` recomputes the settle timeout only when it is `None`, and
    `_start_restore` always passes it, so a widened value reaches the poll.
  - `check_action` greys `("restore", "repick", "drop")`.

## Files

| File | Change |
|---|---|
| `.aitask-scripts/lib/agent_frozen_ops.py` | `CONTEXT_BUILD_DEADLINE`, `CONTEXT_BUILD_REAP`, `CONTEXT_BUILD_BUDGET`; optional `timeout` on `store_show`; optional `dispatched` out-parameter on `respawn_if_stamped` (both backward-compatible) |
| `.aitask-scripts/lib/agent_restore.py` | `repick_launch`, `context_blocker`, `--with-context`, `prepare_context` call, `replacement` fact, disposal, sweep spawn |
| `.aitask-scripts/lib/agent_freeze.py` | `drop` CLI branch spawns the detached sweep as its last action |
| `.aitask-scripts/aitask_frozen.sh` | usage text and header comment only |
| `.aitask-scripts/frozenagent/frozenagent_app.py` | `C` binding, off-thread preflight, `--with-context` dispatch, widened settle timeout |
| `tests/test_agent_restore.py`, `tests/test_frozenagent_app.py`, `tests/test_frozen_restore_verdict.py`, `tests/test_frozen_reopen_live.sh`, `tests/test_agent_freeze*.py` (drop CLI) | new and extended tests |

### Pre-phase (risk mitigations)

1. [pin_plain_repick_contract] Before touching any source file, add
   characterization tests that pass on the **unmodified** tree. Run them and see
   them pass; they must still pass, unchanged, at the end.
   - `tests/test_agent_restore.py` (class `TestPlainRepickContract`, using the
     existing `_SwapMixin` / `_RecordingStore` / `_FakeTmux`):
     - With `restore(<id>, repick=True)` on a same-pane record, the `-e` env
       set reaching `respawn_if_stamped` is exactly `AITASK_RESTORE_RECORD`,
       `AITASK_RESTORE_NONCE`, `AITASK_RESTORE_MODE` and
       `AITASK_RESTORE_EXPECT_SESSION`, plus `AITASK_AGENT_STRING` when the
       record's string is well formed. `AITASK_RESTORE_CONTEXT` is absent.
     - The dispatched `if-shell` branch has exactly 5 `" -e "` occurrences, or
       4 without an agent string.
     - `build_repick_argv(rec)` returns exactly what the patched
       `pick_launch_argv` returns, and calls it once with `agent_string=` the
       record's string or `None`.
     - `main(["restore", "x", "--repick", "--all"])`-style usage errors keep
       their current exit codes.
   - `tests/test_frozenagent_app.py`:
     - `P` dispatches `aitask_frozen.sh restore <id> --repick` with no further
       argument, and `R` dispatches `restore <id>`.
     - `DISPATCH_GRACE == 10.0`.
     - The `settle_timeout` captured for `P` and `R` equals
       `restore_settle_timeout(root, dispatch_grace=DISPATCH_GRACE)`.
       Capture it by patching `set_interval` and calling the lambda, or by
       patching `_poll_restore`.

## Step 1 — Constants

`agent_frozen_ops.py`, next to `restore_settle_timeout`:

```python
#: Re-pick with context (t2392): the build+publish budget inside the restore
#: lease. `repick_context.prepare_context` enforces it as one deadline; the
#: TUI adds it to a with-context dispatch's settle timeout only.
CONTEXT_BUILD_DEADLINE = 4.0
CONTEXT_BUILD_REAP = 1.0
CONTEXT_BUILD_BUDGET = CONTEXT_BUILD_DEADLINE + CONTEXT_BUILD_REAP
```

## Step 2 — Gate on the agent the launch will run

In `agent_restore.py`:

```python
CONTEXT_CONSUMER_KINDS = ("claudecode",)
CONTEXT_CONSUMER_MARKERS = (
    ".aitask-scripts/aitask_repick_context.sh",
    ".claude/skills/task-workflow/prior-session-context.md",
)

def repick_launch(rec: dict) -> tuple[str | None, str]:
    """(command, agent string that command launches) — one resolver call."""
    task_id = rec.get("task_id", "")
    if not frozen_ops.usable_identifier(task_id):
        return None, ""
    cmd, _window = pick_launch_argv(
        Path(rec["root"]), task_id, agent_string=rec.get("agent_string") or None)
    if not cmd:
        return None, ""
    try:
        head = shlex.split(cmd)[:2]
    except ValueError:
        return cmd, ""
    if (len(head) == 2 and head[0] == "env"
            and head[1].startswith("AITASK_AGENT_STRING=")):
        return cmd, head[1].split("=", 1)[1]
    return cmd, ""

def build_repick_argv(rec: dict) -> str | None:
    return repick_launch(rec)[0]

def context_blocker(rec: dict, cmd: str | None, launch_agent: str) -> str:
    """"" or why a with-context re-pick of ``rec`` must be refused. Read-only."""
```

`context_blocker` checks, in order:

1. `repick_blocker(rec)`;
2. `cmd is None` → `binary`;
3. an empty `launch_agent` → `context_unsupported:unknown_launch_agent`;
4. `agent_sessions.agent_kind_of(launch_agent)`: an empty result, or one not in
   `CONTEXT_CONSUMER_KINDS`, gives `context_unsupported:<kind or unknown>`;
5. any marker missing as a regular file under `rec.get("root")` →
   `context_unsupported:destination`.

Add `context_refusal_note(reason, repick_key)` beside `resume_refusal_note`. It
returns the TUI text:

- `context_unsupported:destination` → "Re-pick with context is not available:
  this project has no consumer — use P" (the active re-pick key);
- `context_unsupported:<kind>` → "Re-pick with context is not available: this
  record would relaunch as <kind> — use P";
- `context_unsupported:unknown_launch_agent` → "… the agent the re-pick would
  launch is unknown — use P";
- `no_task_id` / `binary` → the existing re-pick wording.

`main`:

- Set `with_context = "--with-context" in args` and filter the flag out like
  `--repick`.
- Exit 2, with a usage line, when `with_context` is given without `--repick`,
  or with `--all`.
- Thread `with_context` through `restore(...)`, `_restore_attempt(...)` and
  `restore_all` (unchanged: never with context).
- Update the module docstring and the `aitask_frozen.sh` usage and header lines:
  `restore <id> --repick --with-context [--session NAME]`.

`_restore_attempt(..., with_context=False)`:

- For a re-pick, the command step becomes `command, launch_agent =
  repick_launch(rec)`, called exactly once. A resume calls `build_resume_argv`
  as before.
- With `with_context`, run `reason = context_blocker(rec, command,
  launch_agent)` before the existing `if not command` check. A reason returns
  `RestoreResult(record_id, False, "context_unsupported",
  f"RESTORE_FAILED:{record_id}|{reason}")`. Map `binary` and `no_task_id` to
  their existing outcomes.
- Nothing is written and `restore-begin` is never reached.
- The launch later uses the same `command` object; it is never rebuilt.

## Step 3 — Build and publish under the lease

The call goes in `_restore_attempt` after the **under-lease**
`_survivor_refusal` passes and before `_restore_env`:

```python
context_token = ""
published = False
if with_context:
    published, why, context_token = _prepare_context(record_id, nonce)
    if not published:
        print(f"WARNING:{record_id}|context: none ({why})", file=sys.stderr)
if published:
    # The exact handoff identity, saved BEFORE the launch: `nonce` is a local
    # of `_restore_attempt`, and `restore()`'s finally must be able to dispose
    # of this handoff even when the attempt raised (review concern).
    attempt.context_nonce = nonce
    attempt.context_token = context_token
env = _restore_env(record_id, nonce, mode, session_id,
                   agent_string=rec.get("agent_string", ""),
                   with_context=published)
```

To make that possible, the `env = _restore_env(...)` line moves from just after
`restore-begin` to just after this block. It is not used in between: the
survivor-refusal rollback does not take `env`.

`_prepare_context(record_id, nonce) -> tuple[bool, str, str]`. **One budget
covers the re-read, the import, the build and the publish.** The
`CONTEXT_BUILD_BUDGET` clock starts before the re-read, so a slow store read
cannot add to the lease-to-launch time or eat the viewer's widened settle
timeout. (Review concern: `frozen_ops.store` defaults to a 20 s timeout.)

1. `t_end = time.monotonic() + frozen_ops.CONTEXT_BUILD_BUDGET`.
2. `current = _reread(record_id, timeout=min(CONTEXT_REREAD_MAX,
   t_end - time.monotonic()))`, with `CONTEXT_REREAD_MAX = 1.5` in
   `agent_restore`.
   - `_reread` gains an optional `timeout`, passed to a new optional `timeout`
     keyword on `frozen_ops.store_show` (default 20.0, so every existing caller
     is unchanged), which passes it on to `store(..., timeout=…)`.
   - A timed-out `store` already returns `(1, "ERROR:…")`, so `store_show`
     returns `{}`.
   - An empty result → `(False, "record_unreadable", "")`.
   - `current.get("op_nonce") != nonce` → `(False, "record_changed", "")`.
   - **This re-read, never the pre-lease `rec`, is the build input.**
3. Import `repick_context` lazily. An `Exception` → `(False,
   "module:<ExcName>", "")`.
4. `remaining = t_end - time.monotonic()`. If `remaining <
   CONTEXT_MIN_BUILD`, return `(False, "budget_exhausted", "")`, falling back
   promptly. Here `CONTEXT_MIN_BUILD = repick_context.PUBLISH_RESERVE +
   repick_context.REAP_SLICE + 0.25`, computed after the import: below it,
   `prepare_context` cannot even start a build.
5. `return repick_context.prepare_context(current, record_id, nonce,
   budget=remaining)`, wrapped in `try/except Exception` → `(False,
   "error:<ExcName>", "")`.

Do not drive the build child, write `meta.json` or touch staging. On every path
after the claim, `prepare_context` itself schedules the token-bound discard of
staging.

The TUI's extra settle time stays exactly `CONTEXT_BUILD_BUDGET`, because the
re-read now runs inside it.

`_restore_env(..., with_context=False)` adds `ENV_CONTEXT =
"AITASK_RESTORE_CONTEXT"` with the literal `"1"` only when `with_context` is
true. A fixed token is safe for the unquoted `-e` splice in
`respawn_if_stamped`.

No outcome of `_prepare_context` can become `RESTORE_FAILED`.

## Step 4 — Per-launch `replacement` facts and disposal

**One attempt can dispatch two launches.**

- The same-pane `respawn_if_stamped` can **dispatch** the respawn and still
  return `(False, "", 0, "pane-gone")` or `"server-restarted"`, when its
  after-read fails, is malformed, or sees another server (review concern,
  verified in `agent_frozen_ops.respawn_if_stamped`). `"pane-gone"` is also its
  answer when `_pre_read` finds no pane, before any dispatch, so the reason
  string alone cannot tell the two apart.
- `_restore_attempt` then falls back to a new window.

So the attempt tracks **one fact per launch candidate**, and the handoff is
discarded only when *every* candidate has positive evidence.

- `_Attempt` gains `launches: list[dict]` (one `{"replacement": …}` slot per
  launch dispatched or attempted, appended in order), plus `context_nonce: str
  = ""` and `context_token: str = ""`. The last two are set together, only on a
  successful publish and before any launch, and together they are the
  handoff's identity. `disposable()` returns `bool(launches) and
  all(slot["replacement"] in ("none", "removed") for slot in launches)`. No
  slots means retain.
- `frozen_ops.respawn_if_stamped(..., dispatched: dict | None = None)` is a new
  optional out-parameter. It sets `dispatched["sent"] = True` immediately before
  the `if-shell` `run(...)`, so a `_pre_read` miss leaves it unset. Its return
  value and its other callers (`agent_freeze` ×2, `_rollback`) are unchanged.
- **Same-pane slot**, appended before the call with `"unknown"`, after the
  call:
  - `fired` → stays `"unknown"`. The replacement runs there until a later
    rollback proves otherwise.
  - not fired and **not** `dispatched["sent"]` → `"none"`.
  - not fired, dispatched, and `why in ("stamp-mismatch", "respawn-failed")`
    → `"none"`. In both, the same server's after-read positively shows the
    branch did not respawn: no token, and the stamp is someone else's or still
    ours. `respawn-failed` means the respawn command failed and the sequence
    aborted.
  - not fired, dispatched, any other `why` (`pane-gone` after dispatch,
    `server-restarted`) → `"unknown"`. A replacement may be running in the old
    pane, which this attempt no longer tracks, so the handoff is retained.
- **New-window slot**, appended with `"unknown"` before calling
  `_launch_into_new_window(..., disposal=slot)`. That function sets
  `slot["replacement"]`:
  - `"none"` at the `target is None` return and at the `_find_attempt_pane`
    verdict `"none"` (`launch:rc=…`);
  - `"removed"` at the failed-stamp return **only when** `_kill_if_named`
    returned `"gone"`;
  - nothing at `launch_uncertain`, at a non-`gone` cleanup verdict, or at
    `abandon`.

  The `(pane_id, pane_pid, error)` return is unchanged, so existing equality
  tests keep passing.
- **`_fail_at("respawn")`** raises before any tmux call. In the `except`,
  `isinstance(exc, _StageFailure)` with `attempt.launches` empty appends a
  `"none"` slot. `ValueError` and `OSError` leave the slots as they are (see
  the verification section above).
- **Rollback:** `_rollback(..., disposal: dict | None = None)` sets
  `disposal["replacement"] = "removed"` when its guarded `respawn_if_stamped`
  **fired**. The string return and every existing call stay as they are.
  - Every `_rollback` / `_settle` call after the launch passes the slot that
    owns the `pane_id` being rolled back. That is always the **last** slot:
    `pane_id` is the fired same-pane or the new window. It is never an earlier
    uncertain same-pane slot, whose pane this attempt no longer addresses.
  - `_settle` gains an optional `disposal` parameter.
- **One decider**, `_dispose_context(record_id, attempt)`:
  - When `attempt.context_nonce` and `attempt.context_token` are both set and
    `attempt.disposable()`, it calls
    `repick_context.spawn_discard_detached(record_id, attempt.context_nonce,
    attempt.context_token, published_too=True)` (lazy import, `try/except
    Exception: pass`). Otherwise it does nothing.
  - `record_id` is `restore()`'s own argument. Nothing is re-read from the
    store to dispose: the identity is the pair saved at publish time.
  - It is called once, from a `try/finally` in `restore()` around
    `_restore_attempt`, so every return path and an escaping exception are
    covered.
  - No code derives `replacement` from an error string.

## Step 5 — Sweep as the last action

- `agent_restore.main`: after the final result line (single, or the `--all`
  summary) is printed and `sys.stdout.flush()`, call `_spawn_sweep()` just
  before `return`. This applies to every `restore` run, with or without
  `--repick` / `--with-context`. It does not apply to usage errors (exit 2).
  `_spawn_sweep` lazily imports `repick_context` and calls
  `spawn_sweep_detached()` inside `try/except Exception: pass`.
- `agent_freeze.main` `drop` branch: `print(line)`, `sys.stdout.flush()`, then
  the same lazy-import spawn, then `return`. It runs after `drop_record` has
  returned, so it is outside the observe window and after the final store verb.
- The engine never waits for the sweep and never scans the handoff store
  in-process.

## Step 6 — TUI

In `frozenagent_app.py`:

- Add `Binding("C", "repick_context", "Re-pick+ctx")` after `P`. Run
  `test_every_key_stays_visible_and_clickable_at_split_pane_widths`. If it
  overflows at 80 or 95 columns, use `show=False`; the key stays in the `?`
  shortcuts editor. Run `tests/test_shortcuts_registry_coverage.sh` either way.
- `action_repick_context()`:
  - Apply the same guards as `_start_restore(repick=True)`: a selected record,
    `_refuse_if_pending`, the record exists, and it has a `task_id`.
  - Set `self._pending[rid] = "re-pick+ctx"` so the keys grey out
    (`check_action`) and a second press **on this record** is refused while
    the preflight runs.
  - Mint `token = secrets.token_hex(8)` and store `self._ctx_tokens[rid] =
    token`. `self._ctx_tokens: dict[str, str] = {}` is initialised in
    `__init__`.
  - **Naming:** the token map (`_ctx_tokens`) and the worker callable
    (`_run_ctx_preflight`) have distinct names, so the instance attribute
    cannot shadow the method (review concern).
  - Start a thread worker **per record, never exclusive**:
    `self.run_worker(partial(self._run_ctx_preflight, rid, rec_dict, token),
    thread=True, group=f"ctx-preflight-{rid}", exit_on_error=False)`. A
    shared exclusive group would let a `C` on another row cancel this row's
    worker, stranding its pending marker, or let an already-running thread
    report after it was cancelled (review concern). `_pending` already
    prevents a second worker for the same record.
- `_run_ctx_preflight(rid, rec_dict, token)` runs on the worker thread:
  `cmd, agent = agent_restore.repick_launch(rec_dict)` and `reason =
  agent_restore.context_blocker(rec_dict, cmd, agent)`, inside `try/except
  BaseException`, where an exception becomes the reason
  `preflight:<ExcName>`. Every path ends in
  `self.call_from_thread(self._ctx_preflight_done, rid, token, reason)`,
  wrapped in `try/except Exception` for an app that is already shutting down.
- `_ctx_preflight_done(rid, token, reason)` runs on the UI thread:
  - If `self._ctx_tokens.get(rid) != token`, return. This is a stale or
    superseded completion, so nothing is touched.
  - Otherwise pop `_ctx_tokens[rid]`, and pop `_pending[rid]` **only if** it
    is still `"re-pick+ctx"`.
  - A reason → note it with `_set_note` and `notify(context_refusal_note(reason,
    self._active_key("repick")), severity="warning", markup=False)`. Nothing is
    dispatched.
  - Otherwise → `self._start_restore(repick=True, with_context=True, rid=rid)`.
    `_start_restore` gains an optional `rid` (default: the selected record), so
    the dispatch targets the record that was preflighted even if the selection
    moved.
- `on_unmount` / app exit needs no cleanup. The worker's thread finishes
  within the dry-run's own 10 s timeout, and a completion after unmount fails
  silently in its `try`.
- `_start_restore(..., with_context=False)`:
  - The argv gains `--with-context`.
  - `settle_timeout = self._settle_timeout_for(rec) +
    (agent_frozen_ops.CONTEXT_BUILD_BUDGET if with_context else 0.0)`.
  - The pending label becomes `"re-pick+ctx"`.
  - `DISPATCH_GRACE` does not change.
- `check_action`: the in-flight tuple gains `"repick_context"`.
- The app does not import `repick_context`. The final notify is whatever
  `restore_verdict` returns.

## Step 7 — Tests

`tests/test_agent_restore.py`. The store-backed cases point
`AITASKS_REPICK_CONTEXT_DIR` at a scratch base with no `.git` ancestor, reusing
the `scratch_base()` logic from `tests/test_repick_context.py` (import it, or
copy the small helper). Fixture roots hold both consumer markers.

- **Gate:**
  - A persisted `claudecode/<model>` record passes.
  - A blank `agent_string` with kind `claudecode` and `pick_launch_argv`
    patched to `env AITASK_AGENT_STRING=codex/<m> codex …` →
    `context_unsupported:codex`. The reverse (resolving to claudecode) passes.
  - A command without the prefix → `unknown_launch_agent`.
  - Stored `codex/…` and `opencode/…` strings are refused.
  - A root missing either marker → `destination`.
  - For every refusal: no `restore-begin` in the `_RecordingStore` log and an
    empty store root.
  - `pick_launch_argv` is called exactly once per attempt, and the command
    reaching the launch is the gated string.
  - Plain `--repick` on each of these records behaves as before.
- **CLI:**
  - `--with-context` without `--repick` → 2.
  - `--all --repick --with-context` → 2.
  - `restore <id> --repick --with-context` on a blocked record prints
    `RESTORE_FAILED:<id>|context_unsupported:…` and exits 1.
- **Build:**
  - The env carries `AITASK_RESTORE_CONTEXT=1` only when published.
  - Patch `prepare_context` to record call order. The order is `restore-begin`
    → under-lease survivor scan → `_reread` → `prepare_context` → launch.
  - With `_reread` patched to return a different `transcript_path` the second
    time, the record handed to `prepare_context` carries the re-read value.
  - A re-read whose `op_nonce` differs → no call, a `WARNING`, the launch still
    happens.
- **Real `prepare_context`, deadline** (seams under `AITASKS_TEST_MODE=1`):
  - `BUILD_DELAY=transcript:<long>` → the launch happens with context
    (capture stage).
  - `BUILD_DELAY=capture:<long>` → the launch happens with no env var and a
    `WARNING`.
  - The time from `restore-begin` to the launch call is at most
    `CONTEXT_BUILD_BUDGET + 0.6` in each of these cases:
    - build and publish both stalled (`BUILD_DELAY=transcript:…` plus
      `PUBLISH_DELAY=before_rename:…`);
    - **a stalled re-read**: the recording store's `show` sleeps
      `min(30, timeout)` and returns `(1, "ERROR:timeout")`, honouring the
      `timeout` kwarg like the real wrapper. The launch then happens with no
      env var and a `WARNING` naming `record_unreadable`;
    - **a slow re-read (1.2 s) plus a stalled build**, which proves the build
      got only the remaining budget;
    - a re-read that leaves less than `CONTEXT_MIN_BUILD` → `budget_exhausted`,
      with `prepare_context` never called.
  - `store_show(id)` without `timeout` still passes `timeout=20.0`, so existing
    callers are unchanged.
- **Leftovers:** pre-create `<id>/<oldnonce>/` and stale staging → the new
  attempt publishes and launches, and `aitask_repick_context.sh show <task>`,
  run as a subprocess with the launch env, prints the new digest.
- **Publication failure:** a file in place of `<id>/`, a store root `chmod
  0500`, and `os.replace` failing via the publish seam or a read-only record
  dir → the launch happens, no env var, a `WARNING`, never `RESTORE_FAILED`.
- **What "retained" asserts.** With real preparation, `prepare_context` itself
  always spawns a **staging-only** `spawn_discard_detached(...,
  published_too=False)` after a confirmed publish. That is normal housekeeping,
  and the engine must not suppress it. "Retained" and "no discard" in the cases
  below therefore mean:
  - the recorder of `spawn_discard_detached` (patched on the `repick_context`
    module) shows **no call with `published_too=True`** for this attempt's
    `(record_id, nonce, token)`;
  - the published `<record_id>/<nonce>/` handoff is still present after the
    staging-only discard child has run, by running the recorded staging-only
    discards synchronously, or a bounded poll.

  "Discarded" means exactly one `published_too=True` call carrying the
  attempt's token.
- **Retained:**
  - `AITASKS_RESTORE_FAIL_AT=ack` → `RESTORE_FAILED:<id>|ack:…`, no
    `published_too=True` discard, and the handoff is present.
  - Same for a refused `restore-confirm`, an `abort_refused` rollback, a
    rollback whose respawn did not fire, and `nonce_mismatch`.
- **Uncertain launch:**
  - Extend `test_an_unanswerable_lookup_names_the_attempt` to pass `disposal={}`
    and assert it stays empty.
  - Add `cleanup` and `abandon` seam cases the same way.
  - Add `test_frozen_reopen_live.sh` section `m5`: a `--with-context` variant
    where the handoff dir exists after `launch_uncertain:…`.
- **Definite:** each of these spawns a discard with `published_too=True`:
  - `AITASKS_RESTORE_FAIL_AT=respawn` (`none`);
  - no target session (`none`);
  - extend `test_an_uncertain_rc_with_nothing_created_is_a_plain_failure`
    (`none`);
  - a failed stamp with kill `gone` (`removed`, plus live section `m4`);
  - a rollback whose respawn fired (`removed`).
- **Disposal identity** (review concern):
  - For a definite failure (`AITASKS_RESTORE_FAIL_AT=respawn`), the recorded
    `published_too=True` call carries exactly `(record_id, <the nonce
    restore-begin minted>, <the token prepare_context returned>)`.
  - The number of store `show` calls is the same as in the same run with
    disposal stubbed out, so disposal re-reads nothing.
  - The same assertion holds when `_restore_attempt` is made to **raise**
    after the publish (patch `frozen_ops.pause_at("respawn")` to raise
    `RuntimeError`). `restore()`'s `finally` still has the pair, and with
    `launches` showing a dispatched launch whose slot is `unknown` it retains.
  - **An exception escaping after definitive evidence:**
    - `AITASKS_RESTORE_FAIL_AT=respawn` makes the existing `except` catch the
      `_StageFailure` and append the `"none"` slot. It does not propagate.
    - Patch `agent_restore._rollback` to raise `RuntimeError`, the next call
      in that handler.
    - Assert that `restore()` **propagates** the `RuntimeError`, with no change
      to restore's error handling, and that its `finally` still made exactly
      one `published_too=True` discard with the original `(record_id, nonce,
      token)`.
- **Unknown:** a launch patched to return a never-seen error string →
  `replacement` stays `unknown` and no `published_too=True` discard (see "What retained asserts").
- **Same-pane dispatched but unverified, then a fallback that starts nothing**
  (review concern):
  - A scripted `_FakeTmux` answers the same-pane `_pre_read` normally, accepts
    the `if-shell` dispatch, and fails the after-read `display-message` (rc 1).
    `respawn_if_stamped` therefore returns `(False, "", 0, "pane-gone")` with
    `dispatched["sent"]`.
  - The new-window fallback then finds no target session (`target is None`).
  - Expected: `RESTORE_FAILED`, `launches == [{"replacement": "unknown"},
    {"replacement": "none"}]`, **no `published_too=True` discard**, handoff present.
  - The same with a `server-restarted` after-read.
  - Controls:
    - the same-pane `_pre_read` miss (no dispatch) plus a no-target fallback →
      `published_too=True` discard spawned;
    - a `stamp-mismatch` after-read plus a no-target fallback → `published_too=True` discard spawned.
- `respawn_if_stamped`'s new `dispatched` out-parameter: unset on a
  `_pre_read` miss, set on every dispatched path. The `agent_freeze` callers'
  tests stay green, since they do not pass it.
- **Sweep:**
  - Patch `_spawn_sweep` (and the `agent_freeze` counterpart) to append to the
    recorded store-call log. It is the last entry for plain `restore`, plain
    `--repick`, `--with-context`, `--all` and `drop`, and absent for exit 2.
  - With the real spawn and `AITASKS_REPICK_CONTEXT_SWEEP_STARTUP_DELAY=60`, a
    plain `restore` CLI run returns in normal time.

`tests/test_frozenagent_app.py` / `tests/test_frozen_restore_verdict.py`:

- **Dispatch:**
  - `C` dispatches `restore <id> --repick --with-context`, with only
    `agent_restore.repick_launch` / `context_blocker` and `_TMUX` patched.
    The test drives the **real** `action_repick_context` → `run_worker` →
    `_run_ctx_preflight` → `_ctx_preflight_done` path by pressing the key,
    with no patched app methods, so a shadowed or miswired worker callable
    fails it.
  - It is refused without a task id.
  - It is greyed (`check_action` False) while pending, including while the
    preflight is in flight.
- **Preflight:**
  - The legacy record that relaunches as Codex gets the "would relaunch as
    codex" notify, and no `run-shell` is dispatched.
  - `destination` gets the consumer text.
  - `await app.workers.wait_for_complete()` before every `run_test` block exits.
- **Two rows, first lookup held** (review concern):
  - Setup: `repick_launch` is patched to block on a per-record
    `threading.Event` for row A and return immediately for row B. In list mode,
    press `C` on A, move to B, press `C` on B.
  - Expect:
    - B dispatches while A is still held, and A stays greyed;
    - after A's event is released, A dispatches exactly once, for A's record
      id, even though B is selected;
    - both preflight tokens are gone from `_ctx_tokens`, and each record
      dispatched exactly once;
    - each record's `_pending` entry is now the **restore** entry that
      `_start_restore` set, not the preflight one;
    - no worker is cancelled (`worker.state` is `SUCCESS` for both).
  - Then drive both restore verdicts: update the view's records to `live`
    with a bumped `restore_attempts` and tick `_poll_restore`. Assert that
    `_finish` ran for each and that both `_pending` entries are cleared.
  - A completion delivered with a stale token, simulating a superseded run,
    touches neither `_pending` nor dispatch.
  - A preflight raising an exception clears the pending marker and notifies,
    and nothing is dispatched.
- **Settle and notify:**
  - The captured settle timeout for `C` is the plain value plus
    `CONTEXT_BUILD_BUDGET`. `restore_verdict` with `elapsed` between the plain
    and the widened timeout, on a `restoring` record, is not done.
  - `frozenagent_app` does not import `repick_context` (`sys.modules` check
    after app import).
- **Footer:** the 80/95-column footer test passes.

### Post-phase (risk mitigations)

1. [handoff_privacy_audit] Last, add these tests (`tests/test_agent_restore.py`
   class `TestHandoffPrivacyAudit`, scratch store):
   - Handoff and staging dirs are 0700 and files 0600 after a real
     with-context restore.
   - An expired handoff, including one retained after an `ack` failure, is
     removed by the sweep that the next `restore` or `drop` spawns, and by the
     helper's `release` and requested `status`. Check it with a bounded poll
     (≤10 s), aging the handoff with `meta` `expires_at` / `os.utime`.
   - No returning attempt leaves a staging dir after its discard child
     finishes (bounded poll), and a killed build leaves none.
   - **Child exit (normal discard coverage):**
     `AITASKS_REPICK_CONTEXT_BUILD_EXIT=capture:after_digest`. The
     coordinator survives, so `prepare_context`'s `finally` schedules the
     token-bound discard, and the staging dir is gone within a bounded poll.
   - **Coordinator death (orphaned staging)** (review concern: the child-exit
     seam cannot cover this, because the surviving coordinator discards first):
     - Run the coordinator as its own process: a small driver run with
       `python -I` that imports `agent_restore`, points `frozen_ops.store` at
       a stub that answers `show` with the fixture record, and calls
       `_prepare_context(record_id, nonce)`.
     - Set `AITASKS_REPICK_CONTEXT_BUILD_DELAY=transcript:3`, so the build
       child commits the capture stage into private staging and then stalls.
     - **Child identity at spawn:** before calling `_prepare_context`, the
       driver wraps `repick_context.subprocess.Popen` in a subclass that
       prints `CHILD_PID:<pid>` (flushed) to the driver's stdout right after
       the spawn. The test reads it. The child runs with
       `start_new_session=True`, so its process group id is that pid. The test
       always `os.killpg(pid, SIGKILL)` in a `finally` (ignoring
       `ProcessLookupError`), which bounds the cleanup without a `pgrep`.
     - **Trigger on the committed path:** poll (bounded, ≤5 s) for
       `<record_id>/.staging-<nonce>-<token>/capture/digest.md`.
       `_commit_stage` renames the completed `.tmp-capture-*` dir to
       `capture/`, so this path proves a committed private write. Find the
       staging name by globbing `.staging-<nonce>-*`. Fail the test, not hang,
       if it never appears. Then `SIGKILL` the driver, which lands after a
       private staged write and before any `finally` can schedule the discard.
     - Kill the child's group, using the pid captured above, so nothing writes
       into staging afterwards, and wait for it to exit (bounded).
     - **Assert the orphan exists** before any sweep: the staging dir and
       `capture/` are 0700, and `capture/digest.md` and `capture/meta.json`
       are 0600.
     - **Age the whole staged tree:** the sweep judges by the newest mtime of
       any descendant (`_newest_mtime_fd`), so `os.utime` every file and dir
       under the staging dir, deepest first, then the staging dir itself, to
       `now - STAGING_MAX_AGE - 60`.
     - Run `repick_context.py sweep` and assert the staging dir is removed.
     - Control: the same run without the `SIGKILL` leaves no staging.
   - A table-driven test over every outcome in §3b asserts the handoff is
     present or absent.
   - With the store at a scratch dir, `git status --porcelain` of the project
     is unchanged by a full run.

## Verification

```bash
python3 -m pytest -q tests/test_agent_restore.py tests/test_frozenagent_app.py tests/test_frozen_restore_verdict.py tests/test_repick_context.py tests/test_pick_launch_argv.py
bash tests/run_all_python_tests.sh --test-dir tests   # verdict = last line
bash tests/test_frozen_reopen_live.sh
bash tests/test_restore_flows_live.sh
bash tests/test_no_raw_tmux.sh
bash tests/test_shortcuts_registry_coverage.sh
shellcheck .aitask-scripts/aitask_frozen.sh
```

The live tests need tmux on an isolated socket, per their headers. Manual
check: in `ait frozenagent`, press `C` on a frozen Claude record. Here it
refuses with "this project has no consumer" until t2392_3 lands. Then press it
on a record that would relaunch as another agent.

## Notes for sibling tasks

- The replacement gets `AITASK_RESTORE_CONTEXT=1` only when this attempt
  published a digest, beside `AITASK_RESTORE_RECORD` / `AITASK_RESTORE_NONCE`.
  Refusals are `RESTORE_FAILED:<id>|context_unsupported:<codex|opencode|unknown|unknown_launch_agent|destination>`,
  outcome `context_unsupported`, and nothing is written. Build failures are
  never a refusal: the re-pick goes ahead plain with
  `WARNING:<id>|context: none (<reason>)` on stderr (reasons include
  `record_unreadable`, `record_changed`, `budget_exhausted`, `module:<Exc>`,
  `error:<Exc>` and every `prepare_context` reason). t2392_3 and t2392_4 quote
  these.
- `C` is **visible** in the footer ("Re-pick+ctx"); it fits at 80 and 95
  columns, so there is no `show=False`. For t2392_4's key table and screenshot:
  while the preflight runs the header says "checking context support…", and a
  refusal names the active plain re-pick key ("— use P").
- `CONTEXT_CONSUMER_KINDS` and `CONTEXT_CONSUMER_MARKERS` live in
  `agent_restore.py`. t2392_5 adds `codex` there. The `destination` gate looks for
  `.claude/skills/task-workflow/prior-session-context.md`, which t2392_3 must
  create under exactly that path, or `C` keeps refusing in every project.
- The budget is `agent_frozen_ops.CONTEXT_BUILD_BUDGET` (5.0 s). It covers the
  bounded re-read too, and it is the only extra settle time a viewer adds.
- The launch command of a published attempt is prefixed with
  `env AITASKS_REPICK_CONTEXT_DIR=<the store it published to>` (shell-quoted).
  The replacement and its workflow helper therefore read the coordinator's
  store, whatever the tmux server's environment says. t2392_3's procedure needs
  nothing extra: it simply inherits the variable.

## Final Implementation Notes

- **Actual work done:** Steps 1–6 as planned, plus the Step 7 tests and both
  risk-mitigation phases.
  - New tests in `tests/test_agent_restore.py`: `TestPlainRepickContract`,
    `TestContextGate`, `TestContextRestoreGateAndCli`,
    `TestContextBuildUnderTheLease`, `TestContextDisposal`,
    `TestLaunchDisposalFacts`, `TestRespawnDispatchedOutParameter`,
    `TestStoreShowTimeout`, `TestContextBuildDeadline`,
    `TestSweepIsTheLastAction` and `TestHandoffPrivacyAudit`.
  - New tests in `tests/test_frozenagent_app.py`: `PlainKeysContractTests`,
    `RepickContextKeyTests` and `RepickContextTwoRowTests`.
  - Two `drop`-sweep tests in `tests/test_agent_freeze.py`.
- **Deviations from plan:**
  - A plain re-pick still calls `build_repick_argv`. Only `--with-context`
    calls `repick_launch` directly, which is the same single resolver call. The
    plain path's calls are therefore byte-identical, and existing tests that
    patch `build_repick_argv` keep their meaning.
  - `store_show(timeout=None)`: the kwarg reaches `store` only when it is given,
    so every existing caller and every test stub of `store` sees the pre-change
    call.
  - Launch slots are tracked only once a handoff is published. A plain or
    unpublished restore passes no new keyword argument to
    `respawn_if_stamped`, `_launch_into_new_window`, `_rollback` or `_settle`
    (`_slot_kw`). `restore()` forwards `with_context=True` only when it is set.
  - The engine test for "same pane dispatched but unverified" drives the slot
    logic through a fake `respawn_if_stamped`. The out-parameter itself is
    pinned against `_ScriptedTmux` in `TestRespawnDispatchedOutParameter`
    (pre-read miss: unset; failed after-read: set and `pane-gone`; fired: set).
  - The live with-context cases landed as new sections `m4c`/`m5c` of
    `test_frozen_reopen_live.sh` beside the plain `m4`/`m5` (Change Request 1).
  - Not planned: seven live shell tests that run `restore`/`drop`
    (`test_freeze_engine_live`, `test_frozenagent_standin_stamp`,
    `test_frozen_reopen_live`, `test_ide_frozen_all_projects_live`,
    `test_restore_flows_live`, `test_scratchpad_spawn_live`,
    `test_frozen_agents_acceptance`) now export `AITASKS_REPICK_CONTEXT_DIR`
    into their fixture dir, so the sweep those CLIs now spawn never touches the
    user's real handoff store. `tests/test_agent_restore.py` stubs
    `_spawn_sweep` in `setUpModule` for the same reason.
  - The "a restoring record inside the widened window is not done" check lives
    in `tests/test_frozenagent_app.py`; `test_frozen_restore_verdict.py` did not
    need changes.
- **Issues encountered:**
  - A test helper named `run` shadowed `TestCase.run` and was renamed
    `run_ctx`.
  - `test_repick_context.py::SweepTests::test_failed_rollback_leaves_the_entry_ineligible`
    failed only in this checkout. The cause was a **stale
    `.aitask-scripts/lib/__pycache__/repick_context.cpython-314.pyc`**, written
    in the same second as t2392_1's last source edit. The pyc's
    seconds-resolution mtime check accepted it, so the old code ran. Deleting
    the cache fixed it, and it now passes 57/57.
  - `tests/test_restore_flows_live.sh` refuses to run inside tmux by design, so
    it was not run here.
  - Under the 4-worker lane, two of t2392_1's wall-clock tests in
    `tests/test_repick_context.py` failed intermittently:
    `CleanupTokenTests::test_collision_during_publish_stall` and
    `SweepTests::test_failed_rollback_leaves_the_entry_ineligible`. Both wait a
    few seconds for a build or publish stage. Neither the file nor
    `repick_context.py` is modified here, and the file passes 57/57 in five
    isolated runs.
- **Key decisions:**
  - Disposal routes only on positive evidence per launch candidate (`none` /
    `removed`), never on error strings. `_rollback` reports `removed` only
    when its guarded respawn fired.
  - The `C` preflight runs on a per-record, non-exclusive thread worker, and a
    token guards its completion. While a record is pending, `check_action`
    returns `None`, so the keys stay visible but dimmed. Bindings refresh on
    preflight start and end, and on every list-row highlight.
  - A published attempt pins its store onto the launch command,
    `env AITASKS_REPICK_CONTEXT_DIR=<store>`, shell-quoted inside the command
    and never as a `-e` flag. A relative store is joined to the coordinator's
    cwd without normalizing, so the `realpath` resolution matches the build's.
- **Documentation review:** No documentation changed. The documentation set
  was empty. Three UNKNOWN website pages belong to another session's work
  (`website/content/docs/development/_index.md`,
  `website/content/docs/tuis/codebrowser/how-to.md` and
  `website/content/docs/tuis/codebrowser/reference.md`); the user chose to
  exclude them.
- **Upstream defects identified:** None.
- **Notes for sibling tasks:** see the section above.

## Step 9 (Post-Implementation)

Archive through the standard Step 9 of task-workflow.

## Risk

### Code-health risk: medium
- The change edits the restore engine's hot path (`_restore_attempt`,
  `_launch_into_new_window`, `_rollback`, `_settle`, `main`) and the `drop`
  CLI, which every plain `R` / `P` / drop also runs. A slip (the moved
  `_restore_env`, a changed argv or env, a new `-e`) would regress plain
  restores · severity: low (residual — addressed by inline pre-phase
  pin_plain_repick_contract; the blast radius itself remains, so the level
  stays medium) · → mitigation: inline pre-phase pin_plain_repick_contract
- Disposal routing could remove a handoff that a running replacement is
  reading (data loss for the consumer), or leave one past every cleanup
  (privacy) · severity: low (residual — addressed by inline post-phase
  handoff_privacy_audit) · → mitigation: inline post-phase
  handoff_privacy_audit
- The sweep or discard spawns could block or delay a restore or drop, or fail
  it · severity: low (designed in: detached `Popen` with
  `start_new_session`, lazy import inside `try/except`, spawned after the final
  line; timing test with a 60 s sweep delay) · → mitigation: none
- The off-thread TUI preflight can outlive a test block, race a second key
  press, or be cancelled by a press on another row · severity: low (designed
  in: per-record pending marker, per-record non-exclusive worker group,
  token-checked completion, a two-row held-lookup test, `wait_for_complete` in
  tests) · → mitigation: none
- New optional parameters on the shared `respawn_if_stamped` and `store_show`
  could change behaviour for the freeze engine or reconcile · severity: low
  (keyword-only, default preserves today's behaviour; the existing
  `agent_freeze` / reconcile tests run unchanged) · → mitigation: none
- A same-pane respawn that was dispatched but not verified, followed by a
  fallback, could be misread as "nothing started" and discard a handoff in
  use · severity: low (designed in: per-launch slots, discard only when every
  slot has positive evidence, `dispatched` out-parameter, a dispatched-then-
  unverified test with controls) · → mitigation: none

### Goal-achievement risk: low
- The support gate depends on the dry-run's `env AITASK_AGENT_STRING=` prefix
  (t1850). If that shape changes, every record reads
  `unknown_launch_agent` and `C` refuses (fails closed, never a wrong
  launch) · severity: low (pinned by
  `tests/test_launch_agent_string_env.py`) · → mitigation: none
- `C` refuses in this repo until t2392_3 ships the consumer procedure. That is
  by design, and the manual end-to-end check belongs to t2392_6 ·
  severity: low · → mitigation: none

### Planned mitigations
- timing: pre-phase | name: pin_plain_repick_contract | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: hot-path edits regressing plain R / P / drop | desc: characterization tests of the plain re-pick env, -e count, argv builder, TUI dispatch argv and graces, on the unmodified tree first
- timing: post-phase | name: handoff_privacy_audit | type: test | priority: high | effort: medium | inline_risk: low | added_complexity: low | addresses: disposal routing deleting an in-use handoff or leaking one | desc: perms, sweep-removes-expired, no leftover staging, per-outcome present/absent table, nothing under the project root

## Post-Review Changes

### Change Request 1 (2026-12-07 16:40)
- **Requested by user:** four review concerns.
  1. A store override set only on the coordinator never reached the
     replacement.
  2. The coordinator-death test drained stderr eagerly, so the coordinator
     could finish before the SIGKILL.
  3. The live with-context `m4`/`m5` variants were missing.
  4. The footer did not refresh on `C` preflight transitions.
- **Changes made:**
  1. `_prepare_context` now returns the store it published to (read
     before the build, from the environment the build children inherit). The
     published attempt's command becomes
     `env AITASKS_REPICK_CONTEXT_DIR=<shlex-quoted store> <command>`
     (`_pin_context_store`). Both launch paths already carry the command
     quoted, and nothing new goes on a `-e` flag. Plain and unpublished
     restores are unchanged.
     - Tests: `test_a_caller_only_store_override_rides_the_launch_command`
       (same pane and new window, a store path containing spaces, quotes, `$`
       and `;`) and `test_no_store_is_pinned_without_a_published_digest`.
     - Live: `m5c` with a caller-only store. Negative control: with the pin
       removed, `m5c` fails 2 assertions (`NO_PRIOR_CONTEXT:store_in_repo`).
  2. `_child_pid` now does a bounded `select` + `readline`, with no stderr
     drain. The test asserts that the driver is still running at the crash
     point, that it exits by `-SIGKILL`, and that it printed no `RESULT:`.
  3. Changes to `test_frozen_reopen_live.sh`:
     - a test-only consumer marker in the fixture project;
     - `.defaults.pick` pinned alongside `raw`;
     - a caller-only store on a scratch base with no `.git` ancestor (removed
       on exit);
     - `m4c`: failed stamp with the verified kill → the handoff is discarded;
     - `m5c`: launch uncertain → the handoff is retained, and the surviving
       fake agent's `aitask_repick_context.sh show 12` output equals this
       attempt's `digest.md`.

     The new `FAKE_AGENT_CONTEXT_SHOW` / `FAKE_AGENT_CONTEXT_TASK` knobs in
     `tests/lib/fake_agent.sh` make that read happen.
  4. `check_action` returns `None` (shown dimmed, not run) instead of
     `False` for a pending record, so the keys stay visible on a refresh.
     `action_repick_context` and `_ctx_preflight_done` call
     `refresh_bindings()`; plain R/P call sites are unchanged.
     - Test: the rendered footer is enabled → dimmed while held → enabled
       after the refusal. Textual marks a disabled `FooterKey` with the
       `-disabled` class.
     - Negative control: dropping the preflight refresh fails the test.
     - The split-pane footer test now requires `repick_context` too.
- **Files affected:** `.aitask-scripts/lib/agent_restore.py`,
  `.aitask-scripts/frozenagent/frozenagent_app.py`,
  `tests/test_agent_restore.py`, `tests/test_frozenagent_app.py`,
  `tests/test_frozen_reopen_live.sh`, `tests/lib/fake_agent.sh`

### Change Request 2 (2026-12-08)
- **Requested by user:** two review concerns.
  1. A relative `AITASKS_REPICK_CONTEXT_DIR` was pinned unchanged. The build
     resolves it against the coordinator's cwd, but the replacement resolves it
     against the frozen project's, which is a different directory.
  2. The footer was refreshed only on preflight transitions, while
     `check_action` follows the highlighted row, so moving to an idle row left
     its keys dimmed.
- **Changes made:**
  1. `_prepare_context` pins `os.path.abspath(repick_context.store_root())`,
     taken in the coordinator, whose cwd the build children inherit.
     - Test `test_a_relative_store_override_is_anchored_where_it_was_published`:
       real build in a separate caller directory, then the real helper `show`
       from the project directory returns the digest. Control: the raw
       relative value gives `NO_PRIOR_CONTEXT`.
     - Negative control: without `abspath`, the test fails.
  2. New `on_data_table_row_highlighted` calls `refresh_bindings()` for
     `#fa-list`.
     - The two-row test now checks the rendered footer: dimmed on A while its
       preflight is held, enabled on idle B, dimmed again back on A.
     - Negative control: without the handler, the test fails.
- **Verification:** affected Python suites ran 4 times. Three runs passed 866
  of 866. One earlier run had a single unnamed failure (not captured) that did
  not recur in the three later runs. The live reopen suite passes.
- **Files affected:** `.aitask-scripts/lib/agent_restore.py`,
  `.aitask-scripts/frozenagent/frozenagent_app.py`,
  `tests/test_agent_restore.py`, `tests/test_frozenagent_app.py`

### Change Request 3 (2026-12-08)
- **Requested by user:** `os.path.abspath` collapses `..` lexically, but
  the store resolves with `realpath`, which follows a symlink before applying
  a later `..`. With `link/../handoffs` the build wrote to
  `<link target's parent>/handoffs`, while the pinned path named
  `<caller>/handoffs`.
- **Changes made:**
  - A relative store is now joined to the coordinator's cwd with
    `os.path.join(os.getcwd(), store)`, never normalized, so every original
    component (`link/..` included) reaches the replacement unchanged.
  - The regression is now table-driven: `rel/store` and `link/../handoffs`,
    with a symlink to a sibling tree. For each, it checks that the pinned
    path equals `<caller>/<override>` verbatim, that the build wrote under
    the realpath-resolved directory, and that the real `show` from the
    project directory returns that digest. A control checks that the raw
    relative value finds nothing.
  - Negative control: with `abspath` restored, the test fails.
- **Verification:**
  - The live reopen suite passes.
  - The affected Python suites gave 865/866: the one failure was
    `test_repick_context.py::CleanupTokenTests::test_collision_during_publish_stall`.
    `test_repick_context.py` passes 57/57 in five isolated runs. That failure,
    and the earlier `SweepTests::test_failed_rollback_leaves_the_entry_ineligible`
    one, come from t2392_1's wall-clock waits (e.g. ≤4 s for the build to
    reach a stall) under 4-worker load. Neither `repick_context.py` nor its
    test file is modified by this task.
- **Files affected:** `.aitask-scripts/lib/agent_restore.py`,
  `tests/test_agent_restore.py`
