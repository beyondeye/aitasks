---
Task: t2392_2_repick_context_restore_plumbing_gate_and_tui_key.md
Parent Task: aitasks/t2392_repick_with_prior_session_context.md
Sibling Tasks: aitasks/t2392/t2392_1_*.md, aitasks/t2392/t2392_3_*.md, aitasks/t2392/t2392_4_*.md, aitasks/t2392/t2392_5_*.md
Archived Sibling Plans: aiplans/archived/p2392/p2392_*_*.md
Base branch: main
Output branch: main
---

# t2392_2 — Restore plumbing, support gate, `ait frozenagent` key

## Context

Wires t2392_1's digest builder and handoff store into the restore engine and
adds the `C` key. Plain Restore (`R`) and plain Re-pick (`P`) must behave
exactly as today.

Shared design: `aiplans/p2392_repick_with_prior_session_context.md`,
Architecture §1 (gate), §2 (sweep placement), §3 (build under the lease), §3b
(cleanup). Read the archived plan of t2392_1 first for the real `build` CLI,
staging file names and seam names. Where this plan and the parent plan
disagree, the parent plan wins.

Read first: `aidocs/framework/tmux_gateway.md`,
`aidocs/framework/tui_conventions.md`, `aidocs/framework/testing_conventions.md`.

## Files

| File | Change |
|---|---|
| `.aitask-scripts/lib/agent_restore.py` | `repick_launch`, `context_blocker`, `--with-context`, build/publish steps, `replacement` fact, cleanup, sweep spawn |
| `.aitask-scripts/lib/agent_frozen_ops.py` | `CONTEXT_BUILD_DEADLINE`, `CONTEXT_BUILD_BUDGET` |
| `.aitask-scripts/lib/agent_freeze.py` | `drop` run spawns the detached sweep as its last action |
| `.aitask-scripts/aitask_frozen.sh` | usage text only |
| `.aitask-scripts/frozenagent/frozenagent_app.py` | `C` binding, preflight worker, settle timeout |
| `tests/test_agent_restore.py`, `tests/test_frozenagent_app.py`, `tests/test_frozen_restore_verdict.py`, `tests/test_frozen_reopen_live.sh` | new and extended tests |

## Step 1 — Pin the plain contract (parent mitigation `pin_plain_repick_contract`)

Before touching any source file, add characterization tests that pass on the
unmodified tree, and commit-order them first:

- `tests/test_agent_restore.py`: for `mode` `repick`, the env dict is exactly
  `AITASK_RESTORE_RECORD`, `AITASK_RESTORE_NONCE`, `AITASK_RESTORE_MODE`,
  `AITASK_RESTORE_EXPECT_SESSION` (+ `AITASK_AGENT_STRING` when well formed)
  and has no `AITASK_RESTORE_CONTEXT`; the same-pane `if-shell` branch has
  exactly 5 `" -e "` occurrences (4 without an agent string);
  `build_repick_argv(rec)` returns the `pick_launch_argv` command unchanged.
- `tests/test_frozenagent_app.py`: `P` dispatches
  `aitask_frozen.sh restore <id> --repick` with no further argument;
  `DISPATCH_GRACE == 10.0`; the settle timeout for `P` and `R` equals
  `restore_settle_timeout(root, dispatch_grace=DISPATCH_GRACE)`.

Run them, see them pass, then start Step 2. They must pass unchanged at the
end.

## Step 2 — Gate on the launch agent

In `agent_restore.py`:

```python
CONTEXT_CONSUMER_KINDS = ("claudecode",)
_CONSUMER_MARKERS = (
    ".aitask-scripts/aitask_repick_context.sh",
    ".claude/skills/task-workflow/prior-session-context.md",
)

def repick_launch(rec: dict) -> tuple[str | None, str]:
    """(command, agent string that command launches)."""
    # body of today's build_repick_argv, then:
    #   tokens = shlex.split(cmd)[:2]
    #   tokens == ["env", "AITASK_AGENT_STRING=<v>"]  ->  return cmd, v
    #   anything else                                 ->  return cmd, ""

def build_repick_argv(rec: dict) -> str | None:
    return repick_launch(rec)[0]

def context_blocker(rec: dict, cmd: str | None, launch_agent: str) -> str:
    """"" or a reason. Read-only."""
```

`context_blocker` order: `repick_blocker(rec)` → `cmd is None` → `"binary"` →
empty `launch_agent` → `context_unsupported:unknown_launch_agent` →
`agent_sessions.agent_kind_of(launch_agent)` not in `CONTEXT_CONSUMER_KINDS` →
`context_unsupported:<kind>` → a missing marker under `rec["root"]` →
`context_unsupported:destination`.

`main`: `with_context = "--with-context" in args` (filter it out like
`--repick`). Exit 2 unless `repick` is set and a single id is given (`--all`
with `--with-context` is a usage error). Update the usage text in
`aitask_frozen.sh` and the module docstring.

`_restore_attempt(…, with_context=False)`: where the command is built today
(the step that fails with `binary`), call `repick_launch` once for a re-pick.
With `with_context`, run `context_blocker` right there and return
`RestoreResult(record_id, False, "context_unsupported",
f"RESTORE_FAILED:{record_id}|{reason}")` — before `restore-begin`, nothing
written. Launch the same `cmd` string later; do not rebuild it.

## Step 3 — Build and publish under the lease

In `agent_frozen_ops.py`:

```python
CONTEXT_BUILD_DEADLINE = 4.0
CONTEXT_BUILD_REAP = 1.0
CONTEXT_BUILD_BUDGET = CONTEXT_BUILD_DEADLINE + CONTEXT_BUILD_REAP
```

New `agent_restore._prepare_context(record_id, nonce) -> tuple[bool, str]`
called after the under-lease `_survivor_refusal` passes and before
`_restore_env`:

1. `current = _reread(record_id)`; `None`, or a record whose `op_nonce` is not
   this `nonce` → `(False, "record_changed")`.
2. Validate the nonce and create the staging dir through `repick_context`
   (0700). Any `OSError` / invalid token → `(False, "staging:<why>")`.
3. Write `current` as JSON to a 0600 file inside staging;
   `subprocess.Popen([python, repick_context.py, "build", …],
   start_new_session=True, stdin=DEVNULL, stdout=DEVNULL, stderr=DEVNULL)`.
4. `proc.wait(timeout=CONTEXT_BUILD_DEADLINE)`; on `TimeoutExpired`:
   `proc.kill()`, then `proc.wait(timeout=CONTEXT_BUILD_REAP)` inside a
   `try` that swallows a second `TimeoutExpired` — never an unbounded wait.
5. If staging holds a complete `digest.md` (the builder only ever
   `os.replace`s complete files in), `repick_context.publish(...)` with the
   meta fields (`record_id`, `nonce`, `task_id`, `root`, `agent_kind`,
   `prior_session_id` = `current["codeagent_session_id"]`, the builder's
   `sources` / `truncation`, `created_at`, `expires_at`, `bytes`).
6. On any failure: remove staging best-effort, return `(False, reason)`.

Caller: `published, why = _prepare_context(...)` only when `with_context`;
on `False` print `WARNING:{record_id}|context: none ({why})` to stderr and
continue. `_restore_env(..., with_context=published)` adds
`ENV_CONTEXT = "AITASK_RESTORE_CONTEXT"` with the literal `"1"` — a fixed
token, safe for the unquoted `-e` splice in `respawn_if_stamped`.

`_prepare_context` never raises and never returns a `RestoreResult`: no
outcome of it can become `RESTORE_FAILED`.

## Step 4 — The `replacement` fact and cleanup

- The attempt object that carries `reused_pane` gains
  `replacement: str = "unknown"` and `context_published: bool = False`.
- `_launch_into_new_window(..., disposal: dict | None = None)`: set
  `disposal["replacement"] = "none"` at the two returns that prove nothing
  started (`target is None`; `_find_attempt_pane` verdict `"none"`), and
  `"removed"` at the failed-stamp return **only when** `_kill_if_named`
  returned `"gone"`. Leave it untouched at `launch_uncertain`, at a cleanup
  verdict other than `gone`, and at `abandon`. The return tuple is unchanged
  (existing tests compare it by equality).
- The `except` around the launch step: a `_StageFailure` from
  `_fail_at("respawn")` sets `replacement = "none"` (it is raised before any
  tmux call). An `OSError(error)` raised from the launch's own error keeps
  whatever the out-parameter says. A `ValueError`: trace each raise site
  inside `respawn_if_stamped` and set `"none"` only for one that is raised
  before the dispatch; otherwise leave `unknown`. Record the trace in Final
  Implementation Notes.
- `_rollback(...)` gains a way to report that its guarded respawn fired — an
  optional `disposal` out-parameter set to `"removed"` when `fired` is true.
  Its string return and every existing caller stay as they are.
- One function decides: `_dispose_context(attempt, record_id, nonce)`, called
  on every return path of `_restore_attempt` after the publish — remove the
  handoff dir when `attempt.context_published` and `attempt.replacement in
  ("none", "removed")`; otherwise do nothing. Wrap the returns in a
  `try/finally` (or route them through one exit helper) so a future return
  path cannot skip it.

No code derives `replacement` from an error string.

## Step 5 — Sweep as the last action

- `agent_restore.main`: after the result lines are printed and just before it
  returns its exit status, call `repick_context.spawn_sweep_detached()` — for
  every `restore` run, with or without `--repick` / `--with-context`.
- `drop`: find the engine function that prints the final `DROPPED:` /
  `DROP_REFUSED:` line (`agent_freeze.drop_record` and its `main` branch) and
  spawn the sweep after that line, outside the observe window.
- Import `repick_context` lazily inside those two call sites, in a
  `try/except Exception: pass`, so a missing or broken module can never affect
  a restore or drop.
- Nothing else in the engine imports the handoff store before the gate
  (Step 2) or the publish (Step 3).

## Step 6 — TUI

In `frozenagent_app.py`:

- `Binding("C", "repick_context", "Re-pick+ctx")` after the `P` binding. Run
  `test_every_key_stays_visible_and_clickable_at_split_pane_widths`; if the
  footer overflows at 80 or 95 columns, set `show=False` (the key stays in the
  `?` shortcuts editor and the docs table).
- `action_repick_context`: same guards as `action_repick` (pending action, no
  task id), then run the preflight in a thread worker
  (`self.run_worker(..., thread=True, exclusive=True, group="ctx-preflight")`):
  `cmd, agent = agent_restore.repick_launch(rec_dict)`;
  `reason = agent_restore.context_blocker(rec_dict, cmd, agent)`. Back on the
  UI thread (`call_from_thread`): a reason → `notify` with
  - `context_unsupported:destination` → "Re-pick with context is not
    available: this project has no consumer — use P";
  - `context_unsupported:<kind>` → "Re-pick with context is not available:
    this record would relaunch as <kind> — use P";
  - anything else → the existing re-pick refusal text;
  and dispatch nothing. No reason → `_start_restore(repick=True,
  with_context=True)`.
- `_start_restore(..., with_context=False)`: argv gains `--with-context`;
  `settle_timeout = self._settle_timeout_for(rec) +
  (agent_frozen_ops.CONTEXT_BUILD_BUDGET if with_context else 0)`. The
  with-context flag must reach `_poll_restore`'s own recomputation of the
  timeout too (it recomputes when `settle_timeout is None`).
  `DISPATCH_GRACE` is not changed.
- `check_action`: add `"repick_context"` to the in-flight tuple.
- No handoff-store import in the app. The final message is whatever
  `restore_verdict` returns.

## Step 7 — Tests

`tests/test_agent_restore.py`:
- gate: persisted `claudecode/<model>` record passes; blank `agent_string` +
  kind `claudecode` with `pick_launch_argv` patched to return
  `env AITASK_AGENT_STRING=codex/<m> codex …` → `context_unsupported:codex`;
  blank string resolving to `claudecode` passes; a command without the prefix
  → `unknown_launch_agent`; stored `codex/…` and `opencode/…` refused; a root
  without each marker → `destination`; every refusal: no `restore-begin` in
  the recorded store calls, store root empty; `repick_launch` called once and
  the launched command `is` the gated string; plain `--repick` on each record
  unchanged.
- build: env has the var only when published; recorded order is
  `restore-begin` → survivor scan → build → publish → launch; `_reread`
  patched to return a different `transcript_path` → the record JSON given to
  the builder carries the re-read value.
- deadline (builder seams from t2392_1): transcript delayed → launch happens,
  `sources == ["capture"]`; capture delayed → launch happens, no env var, a
  `WARNING`; elapsed from `restore-begin` to the launch call is at most
  `CONTEXT_BUILD_BUDGET` plus slack.
- leftover: pre-create `<id>/<oldnonce>/` and `<id>/.staging-<oldnonce>/` →
  publish and launch succeed; `show` under the new env prints the new digest;
  the old dirs are untouched.
- publication failure, four cases (file in place of `<id>/`, store root
  `chmod 0500`, `os.replace` patched to raise, nonce patched to `"../x"`) →
  launch happens, no env var, `WARNING`, result is not `RESTORE_FAILED`.
- retain: `AITASKS_RESTORE_FAIL_AT=ack` → `RESTORE_FAILED:<id>|ack:…`, handoff
  present, and `aitask_repick_context.sh show <task>` run in a subprocess with
  the launch env prints the digest; same for a refused `restore-confirm`, an
  `abort_refused` rollback, and a rollback whose respawn did not fire.
- uncertain launch: extend `test_an_unanswerable_lookup_names_the_attempt`
  (seams `identify,lookup`) to pass a `disposal` dict and assert it is still
  empty; add the `cleanup` and `abandon` seam cases the same way.
- definite: `AITASKS_RESTORE_FAIL_AT=respawn`; no target session; extend
  `test_an_uncertain_rc_with_nothing_created_is_a_plain_failure` (disposal
  `none`); failed stamp with kill `gone` (disposal `removed`); a rollback
  whose respawn fired → handoff dir gone in each.
- unknown failure: patch the launch to return a never-seen error string →
  `replacement` stays `unknown`, handoff kept.
- sweep: patch `spawn_sweep_detached` to record its position in the store-call
  log → it is the last entry for plain `restore`, plain `--repick`,
  `--with-context` and `drop`; with the real spawn and the sweep delay seam
  set to 60 s, each run returns in normal time and the child is not waited on.

`tests/test_frozen_reopen_live.sh`: section `m5` gains a `--with-context`
variant — after `launch_uncertain:aitask-restore-<id>-…`, assert the handoff
dir exists and `show` under the survivor's env prints the digest; section `m4`
gains one asserting the handoff dir is gone.

`tests/test_frozenagent_app.py` / `tests/test_frozen_restore_verdict.py`:
- `C` dispatches `restore <id> --repick --with-context`; refused without a
  task id; greyed while in flight;
- the legacy-record-relaunching-as-Codex preflight → the notify text, no
  `run-shell`;
- await the preflight worker before the `run_test` block exits
  (`await app.workers.wait_for_complete()`), per `testing_conventions.md`;
- `restore_verdict` with `elapsed` between the plain settle timeout and the
  extended one, record `restoring` → not done;
- notification: with the handoff present, released before the first poll, and
  never published, the notify is the same `restore_verdict` message and
  `repick_context` is not imported by the app module;
- footer widths.

**Last (parent mitigation `handoff_privacy_audit`):** perms of handoff and
staging dirs and files; an expired handoff (including one retained after an
`ack` failure) is removed by the sweep that the next `restore`, `drop`,
`release` or requested `status` spawns — wait with a bounded poll; no
returning attempt leaves staging, and a killed build leaves none; the
`AITASKS_REPICK_CONTEXT_BUILD_EXIT` seam leaves a 0700 / 0600 staging dir that
the next sweep removes once aged with `os.utime`; a table-driven test over
every outcome asserting present / absent per §3b; with the store pointed at a
scratch dir, `git status --porcelain` of the project is unchanged.

## Verification

```bash
bash tests/run_all_python_tests.sh --test-dir tests
bash tests/test_frozen_reopen_live.sh
bash tests/test_restore_flows_live.sh
bash tests/test_no_raw_tmux.sh
bash tests/test_shortcuts_registry_coverage.sh
shellcheck .aitask-scripts/aitask_frozen.sh
```

The live tests need tmux; run them from a shell that is not inside the tmux
server the user is working in if the test header says so. Manual check:
`ait frozenagent`, press `C` on a frozen Claude record, and on a record that
would relaunch as another agent.

## Notes for sibling tasks (fill in at Step 8)
- The final env var name and the refusal reason strings — t2392_3 and t2392_4
  quote them.
- Whether `C` ended up `show=False` — t2392_4's key table and screenshot.

## Step 9 (Post-Implementation)
Archive through the standard Step 9 of task-workflow.
