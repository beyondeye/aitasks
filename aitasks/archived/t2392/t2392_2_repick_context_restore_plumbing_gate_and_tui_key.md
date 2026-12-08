---
priority: medium
risk_code_health: medium
risk_goal_achievement: low
effort: high
depends: [t2392_1]
issue_type: feature
status: Done
labels: [frozen_agents, session_persistence, tui]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2392
implemented_with: claudecode/opus5_5
created_at: 2026-11-29 23:18
updated_at: 2026-12-08 11:20
completed_at: 2026-12-08 11:20
---

## Context

Parent t2392 adds an opt-in "Re-pick with context" to `ait frozenagent`.
t2392_1 built the digest builder, the handoff store and the agent-side helper
(`.aitask-scripts/lib/repick_context.py`,
`.aitask-scripts/aitask_repick_context.sh`). This child wires them into the
restore engine and adds the TUI key. Plain Restore (`R`) and plain Re-pick
(`P`) must stay byte-for-byte unchanged.

The full shared design is in the parent plan,
`aiplans/p2392_repick_with_prior_session_context.md` — read its
"Architecture" sections 1, 2, 3 and 3b before starting. This task's own plan
is `aiplans/p2392/p2392_2_*.md`.

## Facts from the parent's exploration
- Re-pick path today: `P` → `frozenagent_app._start_restore(repick=True)` →
  `aitask_frozen.sh restore <id> --repick` (dispatched with tmux `run-shell -b`)
  → `agent_restore.main` → `_restore_attempt` → `build_repick_argv` →
  `pick_launch_argv` → a bare `/aitask-pick <id>`.
- `_restore_env` builds `AITASK_RESTORE_RECORD`, `…_NONCE`, `…_MODE`,
  `…_EXPECT_SESSION` and `AITASK_AGENT_STRING`. The same-pane branch splices
  each `-e NAME=value` **unquoted** into tmux's `if-shell` branch
  (`agent_frozen_ops.respawn_if_stamped`), so a new env value must be a fixed
  safe token.
- The store's kind vocabulary is `claudecode` / `codex` / `opencode`.
- **The recorded kind is not the launched kind.** `build_repick_argv` passes
  `agent_string=rec.get("agent_string") or None`; with no stored string the
  wrapper resolves the destination project's default for `pick`. The dry-run
  command's own prefix, `env AITASK_AGENT_STRING=<resolved> …`, names what
  actually launches (`aitask_codeagent.sh` prints it from the same
  `INVOKE_AGENT_STRING` the command was built from).
- A record's `root` can be another project on an older framework.
- The TUI watches a dispatched restore with fixed graces:
  `DISPATCH_GRACE = 10.0` up to `restore-begin` ("restore did not start"), and
  `restore_settle_timeout = dispatch + restore_ack_grace + slack`.
- `BOOTSTRAP_TIMEOUT = 15` already runs inside the restore lease, below the
  60 s stale-op grace.
- `_launch_into_new_window` can return an empty pane after tmux may already
  have started the replacement: `launch_uncertain:<attempt>`, a
  `stamp|cleanup:<verdict>:…` whose kill did not land, and the `abandon` seam.
  `_rollback` returns `""` whether or not its stand-in respawn fired.
- Lowercase `p` is pinned to "dispatches nothing" by
  `tests/test_frozenagent_app.py`; `C` is free. A footer-width test requires
  the visible bindings to fit at 80 and 95 columns.

## What to build

### Support gate, on the agent the launch will run
- `agent_restore.repick_launch(rec)` → `(cmd, launch_agent_string)`: builds the
  re-pick command once (today's `build_repick_argv` body) and reads the agent
  string from that command's own leading `env AITASK_AGENT_STRING=<v>` token
  (`shlex.split`, first two tokens). No second resolver call.
  `build_repick_argv` becomes its thin wrapper.
- `agent_restore.context_blocker(rec, cmd, launch_agent_string)` → `None` or a
  reason, checked read-only before `restore-begin` and before anything is
  built or written:
  - any `repick_blocker` reason;
  - `context_unsupported:unknown_launch_agent` when the command has no
    parseable prefix;
  - `context_unsupported:<launch kind>` unless
    `agent_sessions.agent_kind_of(launch_agent_string)` is in
    `CONTEXT_CONSUMER_KINDS = ("claudecode",)`;
  - `context_unsupported:destination` unless the record's own root carries
    both `<root>/.aitask-scripts/aitask_repick_context.sh` and
    `<root>/.claude/skills/task-workflow/prior-session-context.md`.
- `_restore_attempt` calls `repick_launch` once, gates on its result, and
  launches that same string.
- `restore <id> --repick --with-context` on a blocked record prints
  `RESTORE_FAILED:<id>|context_unsupported:<…>`, exits 1 and writes nothing.
  It never silently downgrades.
- `main` accepts `--with-context` only with `--repick` and a single id; any
  other combination exits 2.

### Build and publish under the existing restore lease
Order inside `_restore_attempt` for a with-context re-pick:
1. preflight, `repick_launch`, support gate (before the lease);
2. `restore-begin` → lease and nonce (existing);
3. `_survivor_refusal` under the lease (existing);
4. `_reread` the record; the build reads the transcript path and capture
   fields from this read, never from the pre-lease `rec`;
5. build in a child process (`repick_context.py build`) within
   `CONTEXT_BUILD_DEADLINE` (4 s); then kill with a bounded 1 s reap, never an
   unbounded `wait()`; use whatever staging holds;
6. publish under `<record_id>/<nonce>/`;
7. `_restore_env(..., with_context)` adds `AITASK_RESTORE_CONTEXT=1` only when
   the publish succeeded; then launch, `restore-launched`, ack wait (existing).

Any failure in steps 4–6 continues the re-pick without context: no env var,
staging removed best-effort, `WARNING:<id>|context: none (<reason>)` on
stderr, never `RESTORE_FAILED`.

`agent_frozen_ops.CONTEXT_BUILD_BUDGET` (deadline + reap = 5 s) is the single
constant. A with-context dispatch adds it to the TUI's settle timeout only;
`DISPATCH_GRACE` and the plain `P` / `R` values are untouched.

### Cleanup by whether the replacement can still use the digest
No blanket cleanup on `RESTORE_FAILED`. The attempt carries one fact,
`replacement`, starting as `unknown` and changed only at a site with positive
evidence:
- `none`: `_fail_at("respawn")` raised before any tmux launch call;
  `_resolve_target_session` returned no target; `_find_attempt_pane` answered
  `none` (`launch:rc=…`).
- `removed`: `_kill_if_named` returned `gone`; `_rollback`'s guarded
  `respawn_if_stamped` fired.

`_launch_into_new_window` reports it through an optional out-parameter (its
pinned `(pane_id, pane_pid, error)` return stays); `_rollback` reports whether
its respawn fired. Nothing is derived from an error string. The engine removes
`<record_id>/<nonce>/` only on `none` or `removed`. Everything else retains
it: uncertain launch, a cleanup that did not land, `abandon`, `ack:…`, a
refused `restore-launched` / `restore-confirm`, `nonce_mismatch`,
`abort_refused:…`, a rollback whose respawn did not fire, `agent_exited`
without a fired respawn, and every success.

### Sweep placement
A `restore` or `drop` run spawns the detached sweep (from t2392_1) only as its
**last action**, after its final store verb and result line — never before
`restore-begin`, inside the lease, or inside the drop's observe window. The
engine never waits for it and never scans the handoff store in-process.

### TUI
- `Binding("C", "repick_context", "Re-pick+ctx")`; use `show=False` if the
  80/95-column footer test overflows.
- `action_repick_context` → preflight (`repick_launch` + `context_blocker`)
  **off the UI thread** (the dry-run is a subprocess with a 10 s timeout),
  then `_start_restore(repick=True, with_context=True)`. A blocked record gets
  "Re-pick with context is not available: this record would relaunch as
  <kind> / this project has no consumer — use P" and nothing is dispatched.
- Add the action to `check_action`'s in-flight tuple.
- After `C` the notify is the unchanged `restore_verdict` message. The app
  never reads the handoff store.

## Key files
- `.aitask-scripts/lib/agent_restore.py`, `.aitask-scripts/lib/agent_frozen_ops.py`,
  `.aitask-scripts/aitask_frozen.sh` (usage text),
  `.aitask-scripts/frozenagent/frozenagent_app.py`, and the `drop` engine path
  in `.aitask-scripts/lib/agent_freeze.py` (sweep spawn as last action).
- Tests: `tests/test_agent_restore.py`, `tests/test_frozenagent_app.py`,
  `tests/test_frozen_restore_verdict.py`, `tests/test_frozen_reopen_live.sh`,
  `tests/test_restore_flows_live.sh`, `tests/test_pick_launch_argv.py`.

## Reference files for patterns
- `agent_restore._resume_agent` / `resume_blocker` (a blocker function the TUI
  preflights with), `_fail_at` and the `_seam` names, `BOOTSTRAP_TIMEOUT`.
- `agent_frozen_ops.restore_settle_timeout`, `make_fail_at`, `test_mode`.
- `aidocs/framework/tui_conventions.md`, `aidocs/framework/tmux_gateway.md`,
  `aidocs/framework/testing_conventions.md` (a Textual `@work` worker still in
  flight at block exit fails the enclosing test).

## Implementation plan
1. **Risk pre-phase `pin_plain_repick_contract` (do this first, on unmodified
   code).** Characterization tests: the plain `restore <id> --repick` env
   carries exactly `AITASK_RESTORE_RECORD/NONCE/MODE/EXPECT_SESSION`
   (+ `AITASK_AGENT_STRING`) and no `AITASK_RESTORE_CONTEXT`; the `if-shell`
   branch has exactly 5 `-e` flags (4 without an agent string);
   `build_repick_argv` is unchanged; `P` dispatches `restore <id> --repick`
   with no extra flag, and its graces are the current values. They must still
   pass unchanged after the edit.
2. `repick_launch`, `context_blocker`, `--with-context` parsing.
3. Build / publish steps and the constants.
4. The `replacement` fact and cleanup.
5. Sweep spawn as the last action of `restore` and `drop`.
6. TUI binding, preflight worker, settle timeout.
7. **Risk post-phase `handoff_privacy_audit` (do this last).** Tests: handoff
   and staging dirs 0700, files 0600; an expired handoff is removed by the
   detached sweep the next `restore`, `drop`, `release` or requested `status`
   spawns (bounded poll); no attempt that returns leaves a staging dir, and a
   killed build leaves none; a coordinator that dies mid-build (a test-mode
   seam that exits after the first staged write) leaves a private staging dir
   that the next sweep removes once aged; every outcome's handoff state
   matches the cleanup rule; nothing lands under the project root.

## Verification
- Gate: a normal persisted Claude record passes; a legacy record with a blank
  `agent_string` and kind `claudecode` whose default resolves `pick` to Codex
  is refused with `context_unsupported:codex`; the reverse passes; a command
  without the prefix is refused; stored `codex` / `opencode` strings and a
  destination without the consumer are refused; every refusal writes nothing
  and never reaches `restore-begin`; the launched command is the exact string
  the gate saw and `repick_launch` ran once; plain `--repick` behaves as today
  on all of those records.
- Build: env var only when published; published after the survivor check and
  before the launch; the build input is the re-read record.
- Deadline: a delayed transcript stage → launch with the capture digest; a
  delay before the capture stage → launch as a plain re-pick; lease-to-launch
  time within budget plus slack.
- Leftover digest and stale staging under an old nonce → the new attempt
  publishes and launches; `show` under the new env prints the new digest.
- Publication failure (a file in place of the record dir, a read-only store,
  a failing rename, an invalid nonce) → a launched plain re-pick with a
  `WARNING`, never `RESTORE_FAILED`.
- `AITASKS_RESTORE_FAIL_AT=ack` → `RESTORE_FAILED:<id>|ack:…`, the handoff is
  still there, and `aitask_repick_context.sh show <task>` under the
  replacement's env prints the digest. Same for a refused `restore-confirm`,
  an `abort_refused` rollback and a rollback whose respawn did not fire.
- Uncertain launch, by extending the existing tests:
  `test_an_unanswerable_lookup_names_the_attempt` (`replacement` stays
  `unknown`) and section `m5` of `tests/test_frozen_reopen_live.sh` (handoff
  exists and `show` under the survivor's env prints the digest); the `cleanup`
  and `abandon` seams retain it.
- Definite failure, one test per site: `AITASKS_RESTORE_FAIL_AT=respawn`, no
  target session, `launch:rc=…`, a failed stamp whose kill returned `gone`
  (section `m4`), a rollback whose respawn fired.
- An unrecognised failure string leaves `replacement` `unknown`.
- Sweep: with the sweep seam sleeping far longer than `DISPATCH_GRACE`, plain
  `restore <id>` and plain `--repick` reach `restore-begin` and return in
  normal time; the call order shows no handoff-store access and no sweep spawn
  before the final store verb; same for `drop` and a with-context restore.
- TUI: `C` argv; refusal messages (including the legacy record that would
  relaunch as Codex); the preflight worker finished before the test block
  exits; a `restoring` poll inside the extended settle timeout is "still
  waiting"; the notify is the normal restore result with the handoff present,
  released before the first poll, and never published; footer widths.
- `tests/test_restore_flows_live.sh` and `tests/test_pick_launch_argv.py`
  stay green; `tests/test_no_raw_tmux.sh` passes.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2392_1** id=2026-12-07T07:02:45Z.1ded979fcfcd3c5f064ebacd from=t2392_1 from_verified=yes at=2026-12-07T07:02:45Z base=ce88e12f0b4050491c0b03300e3dd9a5d25e4a95 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2392_1 (landed in commit ce88e12f0): the repick_context API your plan builds on differs from parent plan §3 steps 5-6. These claims are dated to that commit. Verify them against .aitask-scripts/lib/repick_context.py before relying on them.
> | 
> | - Coordinator entry point: repick_context.prepare_context(record, record_id, nonce, *, budget, token=None) -> (ok, reason, token). One call runs build and publish as child processes under a single deadline. Pass budget=agent_frozen_ops.CONTEXT_BUILD_BUDGET; the module defines no budget of its own. The coordinator itself creates no files: the record goes to the build child on a stdin pipe. Your Step 3 (temp record file in staging, proc.wait, publish when digest.md is complete) is therefore replaced. Do not drive the build child, write meta.json or rename staging yourself.
> | - record["id"] must equal record_id. Otherwise the result is record_mismatch, before anything is spawned.
> | - Set AITASK_RESTORE_CONTEXT=1 only when ok is true, and keep the returned token.
> | - Staging is .staging-<nonce>-<token>/, created exclusively by the build child. Publish and discard run only after the build prints CLAIMED:<nonce>-<token>.
> | - Cleanup when the replacement is known not to be running (replacement none/removed): spawn_discard_detached(record_id, nonce, token, published_too=True). It removes <nonce>/ only if that handoff's meta.json carries the token.
> | - As the last action of restore and drop: spawn_sweep_detached(). (Your plan calls this spawn_sweep_detached(); that name exists.)
> | - prepare_context reasons: invalid_args, record_mismatch, record_too_large, not_claimed, staging_exists, bad_input, store_in_repo, store_unusable, io:<errno>, no_content, exists, rename_failed, missing, publish_timeout, publish_failed, error:<Exc>.
> | - Test seams (AITASKS_TEST_MODE=1 only): AITASKS_REPICK_CONTEXT_BUILD_DELAY=<input|capture|transcript>:<s>, _BUILD_EXIT=<capture|transcript>:<after_digest|after_meta|after_commit>, _PUBLISH_DELAY=<before_rename|after_rename>:<s>, _PUBLISH_MARK, _PIPE_SIZE, _SWEEP_{DELAY,DEADLINE,STARTUP_DELAY,MARK}.
> | - Your lease-to-launch timing test should cover build and publish both stalled. prepare_context stays within the budget; its own test allows budget + 0.6 s.
> | 
> | The full list is under "Notes for sibling tasks" in aiplans/p2392/p2392_1_*.md (archived with the task).

> **👁 note:read** id=2026-12-07T08:32:36Z.aeedd74ba2c75b225c9d4760 by=t2392_2 at=2026-12-07T08:32:36Z mode=explicit ids=2026-12-07T07:02:45Z.1ded979fcfcd3c5f064ebacd

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-07T13:10:32Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-08T08:59:31Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-08T09:20:23Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:054b560c4210e439

> **✅ gate:risk_evaluated** run=2026-12-08T09:20:23Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2392_2/risk_evaluated_2026-12-08T09:20:23Z-risk_evaluated-a1.log`
