---
Task: t2510_12_fresh_attempt_gate_verification.md
Parent Task: aitasks/t2510_integration_branch_for_parent_tasks.md
Sibling Tasks: aitasks/t2510/t2510_3_child_inheritance_in_workflow.md (consumer), aitasks/t2510/t2510_9_activate_integration_mode.md
Archived Sibling Plans: aiplans/archived/p2510/p2510_1_*.md, aiplans/archived/p2510/p2510_2_*.md
Base branch: main
Output branch: main
---

# t2510_12 — `ait gates run <id> --fresh-attempt`

## Context

t2510_3 has to verify a shared-worktree integration child in the parent's
integration worktree before the child archives. A plain `ait gates run` can't do
that job, for three reasons:
- `compute_unlocked` skips gates that already passed, so a pass recorded before
  a repair or a sibling's commit is reused instead of re-checked.
- A gate whose retry budget is spent is `blocked: exhausted` and never runs again.
- `Engine.run` keeps looping within one call, so one call is not one attempt.

This task adds an orchestrator-only `--fresh-attempt` mode. It runs every machine
gate exactly once per call and ends with one `ATTEMPT:` line that the workflow
can bind. The task also makes an unknown `run` flag a usage error: today
`ait gates run <id> --fresh-attempt` silently prints `No gates declared` and
exits 0. t2510_3's plan
(`aiplans/p2510/p2510_3_child_inheritance_in_workflow.md`, rows at lines ~340-353)
binds the field names and the exit contract, so both stay exactly as the task
states them.

## Files to change

- `.aitask-scripts/lib/gate_orchestrator.py`: engine and CLI
- `.aitask-scripts/aitask_run_gates.sh`: help text and header only. `"$@"` already passes flags through.
- `website/content/docs/commands/gates.md`: option row and output line for `ait gates run`
- `aidocs/gates/aitask-gate-framework.md`: invocation block (~line 266)
- `tests/test_gate_fresh_attempt.sh` (new): end-to-end tests
- `tests/test_gate_fresh_attempt_unit.py` (new): pure helpers and CLI parsing

## Design decisions (beyond the task text)

1. **A gate that is not run gets a `pending` block.** For each machine gate that
   is `not_run`, the attempt appends `pending`, with run
   `<iso>-<gate>-nr-<run_tag>` and note `fresh-attempt:<id> not_run:<cause>`.
   Without that block a stale downstream pass would still satisfy
   `archive-ready`, and the required `BLOCKED:g_build,g_test` result would be
   impossible, because `archive_status` reads the last status for each gate.
   `pending` is a valid status (`VALID_STATUSES`). `_attempts_used` counts
   neither `pending` nor `running`, so the block uses no retry budget.
2. **How the verdict ranks mixed outcomes: `error` > `fail` > `pending` > `pass`.**
   - `error` comes first because it means the evidence can't be trusted (the
     consumer stops in flight).
   - `fail` beats `pending` because a failure whose predecessors were all met is
     real evidence the consumer can repair.
   - Each `not_run` cause maps to the same rank as its source: `upstream_error` →
     error, `upstream_failed` → fail, `upstream_pending` → pending.
   - `skip` counts as pass.
3. **How gates are classified.** Each active gate falls into one of three
   groups.
   - **Run set**: the registry has the gate with `type: machine` and it is not
     `kind: procedure`. A known machine gate with an empty or unresolvable
     verifier stays in the run set and records an explicit `error`.
   - **Ledger-read**: `type: human`, or `type: machine` + `kind: procedure`.
     These are never dispatched or written.
   - **Unclassifiable**: no registry entry (including a missing registry file),
     or an entry whose `type` is neither `machine` nor `human`.
     - An unclassifiable gate is **never dispatched and never written**. Its
       existing ledger entries stay as they are, so a human approval recorded
       earlier survives a missing registry entry.
     - It is listed in none of `ran=` / `not_run=` / `kept=`. It forces
       `verdict=error` through a separate `unclassified` set, with the report
       line `  ⚠ <g>: no usable registry entry — not classified; ledger left
       untouched`.
     - A run-set gate that depends on it is `not_run:upstream_error`.
   - `set=machine` means the run set **or** the unclassifiable set is non-empty,
     so an unclassifiable gate can never yield `set=nonmachine` (whose verdict is
     `pass`). `set=nonmachine` means every active gate is ledger-read.
4. **Order.** Kahn's topological waves over `predecessors_map(active, registry)`,
   in declared order within each wave. A wave's runnable gates are dispatched in
   parallel with the existing `ThreadPoolExecutor(max_parallel)`. Gates left in a
   cycle are `not_run:upstream_error`.
5. **When a predecessor is satisfied:**
   - A run-set predecessor counts only through its outcome in **this** attempt
     (pass/skip). Its cause otherwise is its failure (`fail` → `upstream_failed`,
     `error` → `upstream_error`) or the `not_run` cause it inherited.
   - A human or procedure predecessor counts through the ledger state after
     `demote_stale_signed`, which `_read_state` already applies. If it is not
     satisfied the cause is `upstream_pending`.
   - With several unmet predecessors, the cause is the worst of their causes,
     using the ranking in decision 2.
6. **`kept=`** lists the human and procedure gates that are satisfied in the
   ledger (after demotion), in declared order. The attempt never calls
   `_handle_human`, so it writes nothing for human or procedure gates.
7. **Writes are confirmed by reading the ledger back, not by the exit code.**
   `cmd_append --only-if-running` returns 0 *without writing* once the run is no
   longer `running` (`_gate_run_is_running`, `aitask_gate.sh:410`). A return code
   of 0 therefore doesn't prove the engine's status reached the ledger.
   - Every write the attempt makes names an explicit run id, and is then read
     back through `_current_run_status(file, run_id)`.
   - A `running` marker that does not read back means the verifier is not
     spawned and the outcome is `error`. The same applies to a `pending`
     not-run block.
   - In a fresh attempt, `reconcile_terminal` reads back after its guarded
     terminal append. If a concurrent terminal with a different status landed
     between its first read and the guarded append, that disagreement goes
     through the correction, the same as a contradicting self-report. The
     guarded write itself is unchanged, and the plain run's reconciliation is
     untouched (step 1).
   - **The field says whether the gate was dispatched; the verdict says whether
     the evidence can be trusted.**
     - `ran=` lists the gates whose turn came in this attempt (every
       predecessor met). Their outcome can be `error` without a spawn: an
       unresolvable verifier, or a `running` marker that did not read back.
     - `not_run=` lists only the gates whose predecessors were not met, with
       the upstream cause. A failed write never moves a gate between the two
       lists.
     - Any write the read-back can't confirm forces `verdict=error`, the
       conservative result (the consumer stops in flight).
8. **Every fresh-attempt correction has its own id, inside the attempt's suffix
   contract.** In a fresh attempt the correction passes an explicit
   `run=<iso>-<gate>-a<n>-mc-<run_tag>`. The plain run keeps today's id-less
   correction (`build_block` stamps a timestamp), so its behaviour does not
   change. A timestamp-only id is ambiguous across gates within one second,
   which the attempt's uniqueness contract cannot allow. No code parses the shape of a run id (grep of
   `.aitask-scripts`), and t1262's "a correction is its own run" contract (pinned
   by `tests/test_gate_ledger.sh:111`) still holds.
   **Run ownership.** A run id belongs to one gate. Reads used in
   reconciliation and confirmation look only at blocks whose gate name **and**
   run id both match: `_current_run_status(file, run_id, gate)`. This applies to
   fresh attempts only; the plain run keeps its current run-id-only read.
   A block for this run id under a **different** gate
   (`_foreign_run_gates(file, run_id, gate)`) is a conflict, and the outcome is
   `error`. **Recording the gate's error** (a correction under its own `-mc` id)
   and **closing the original run** (a terminal under the same run id and gate,
   which is what `gl.live_run` reads) are separate acts. Step 1's fresh branch
   says which one each case needs.
   **The uniqueness rule:** within one logical run, the `running` marker and its
   terminal marker share an id. Across logical runs (gate dispatches,
   corrections and not-run blocks), ids are distinct.
9. **Read failures exit 1 with no `ATTEMPT:` line.** A missing or undecodable
   task file (`OSError` / `UnicodeDecodeError` while reading state) prints
   `fresh-attempt: cannot read <file>: <err>` to stderr and returns 1. The
   wrapper's `resolve_task_file` `die` is already exit 1.
10. **Fresh-attempt failures do count against the plain run's budget**, because
   they are ordinary `fail`/`error` blocks. That is intended, and the docs say so.
   The `running` note is `stuckhash:<digest> fresh-attempt:<id>`, so the plain
   run's stuck heuristic keeps working (`_STUCKHASH_RE` uses `search`).

## Implementation steps

### Pre-phase (risk mitigations)

1. [plain_run_baseline] Before editing any file, run every regression suite listed under Verification (except the two new files) and write down each one's PASS/FAIL summary in the Final Implementation Notes. A suite that already fails before the change is recorded as pre-existing; it is not attributed to this task.

### 1. `gate_orchestrator.py`: shared helpers

- `import secrets`.
- `_gate_append(...)` is unchanged; its return value is still ignored.
- New `_append_confirmed(task_id, file, gate, status, run_id, **fields) -> bool`
  calls `_gate_append(..., run=run_id, ...)` and then returns
  `_current_run_status(file, run_id) == status`. The fresh attempt uses it for
  its `running` and not-run `pending` writes.
- `_current_run_status(file, run_id, gate=None)`: when `gate` is given, only
  blocks with `r.name == gate` count; `gate=None` keeps today's run-id-only
  read. New `_foreign_run_gates(file, run_id, gate) -> list[str]` returns the
  other gate names that wrote this run id. `_append_confirmed` passes `gate`, so
  its read-back is gate-filtered as well.
- `reconcile_terminal(task_id, file, gate, run_id, exit_status, attempt, reports,
  run_tag=None) -> str`. **When `run_tag is None` (plain run, `--gate`), the
  body is today's code, unchanged**:
  - the same run-id-only reads;
  - the same guarded append;
  - the same correction appended with no explicit `run=`;
  - nothing new when the guarded append turns out to be a no-op.

  The only difference is that it returns a value, and the plain caller ignores
  it. The plain run's report line stays `  <gate>: <exit-mapped status>
  (attempt N)`, exactly as today. Everything below applies only when `run_tag`
  is set (a fresh attempt).

  **The fresh-attempt branch** evaluates everything before it returns. It ends
  in one exit, and it writes at most one closing terminal and one correction.
  1. `own = _current_run_status(file, R, gate)`,
     `foreign = _foreign_run_gates(file, R, gate)`. Set `result = None`,
     `correct = False`.
  2. If `own` is `None` or `running`, do the guarded append of `exit_status`,
     then re-read `own` and `foreign`.
     - If `own` is **still** open, nothing closed this gate's run, because the
       bash guard ignores the gate name and a foreign terminal makes it a
       no-op. **Close the original run**: append `error` unguarded under the
       **same** run id `R` for this gate, with note `fresh-attempt:<id> terminal
       not recorded by guarded append`. That terminal closes the run for
       `gl.live_run` and is what derives the gate's status. Re-read
       (gate-filtered). If the run is still open, report the write failure.
       In either case set `result = "error"`. A correction is no longer needed
       for this gate, because its own terminal is already `error`.
  3. Otherwise, if `own != exit_status` (a self-report contradicting the exit
     code, or a concurrent same-gate terminal), set `correct = True`.
  4. If `foreign` is non-empty, report
     `  ⚠ <gate>: run id <R> also written by <others> — conflicting ownership`.
     Unless step 2 already closed the run with `error`, set `correct = True`.
     This check runs **after** steps 2–3 and before any return. A verifier that
     writes a matching pass under its own gate **and** a foreign pass under the
     same id is therefore caught.
  5. If `correct`, append **one** correction `error` with
     `run=<iso>-<gate>-a<n>-mc-<run_tag>` and the existing malformed-note
     wording (or `conflicting ownership` when the cause is foreign), and confirm
     it with a gate-filtered read-back. If that fails, report it.
     `result = "error"`.
  6. `result = result or exit_status`; return it. The tagged report line is
     `  <gate>: <result> (attempt N)`.

- `Engine._run_machine_gate(self, gate, runs_by_gate, run_tag=None) -> str`:
  - `run_id = f"{gl.iso_now()}-{gate}-a{attempt}" + (f"-{run_tag}" if run_tag else "")`.
  - Note: `stuckhash:<d>`, plus ` fresh-attempt:<attempt_id>` when tagged. The
    attempt id is passed as a separate keyword, `attempt_id=None`.
  - If `vcmd is None` (empty verifier or no registry entry), append a terminal
    `error` for this run id with note `no runnable verifier (<reason from
    gl.unverifiable_reason or 'empty verifier'>)`, report it and return
    `"error"`. Today this path leaves a dangling `running` block. The normal run
    and `_force_one` never reach it, because both filter on `verifier` first.
  - When tagged (fresh attempt), the `running` marker goes through
    `_append_confirmed`. If it fails, report it and return `"error"` without
    spawning the verifier. The untagged path keeps its current unchecked append.
  - Otherwise spawn as today, then return
    `reconcile_terminal(..., run_tag=run_tag)`. The report
    line stays `  <gate>: <status> (attempt N)`.

### 2. `gate_orchestrator.py`: pure fresh-attempt logic (unit-testable)

- `FRESH_RANK = {"pass": 0, "pending": 1, "fail": 2, "error": 3}`;
  `CAUSE_OF = {"fail": "upstream_failed", "error": "upstream_error", "pending": "upstream_pending"}`.
- `classify_gates(active, registry) -> (run_set, ledger_read, unclassifiable)`
  (decision 3).
- `classify_set(active, registry) -> "empty" | "nonmachine" | "machine"`.
- `topo_waves(active, registry) -> (waves: list[list[str]], cyclic: list[str])`.
- `combine_verdict(outcomes: dict[str, str], write_errors: set[str],
  unclassified: set[str]) -> str`. Either set being non-empty forces `error`.
  An outcome is `pass`, `skip`, `fail`, `error` or `not_run:<cause>`. Each is
  mapped to a rank and the maximum is returned. A non-empty `write_errors` forces
  `error`, because the ledger no longer matches the line. The per-gate fields
  are never rewritten to show this.
- `format_attempt_line(attempt_id, set_kind, verdict, ran, not_run, kept) -> str`
  gives exactly
  `ATTEMPT:<id>|set=<s>|verdict=<v>|ran=<g,…>|not_run=<g:cause,…>|kept=<g,…>`.
  An empty list renders as an empty value.

### 3. `gate_orchestrator.py`: `Engine.fresh_attempt() -> int`

1. `tok = secrets.token_hex(6)`, `attempt_id = f"{gl.iso_now()}-fa-{tok}"` and
   `run_tag = f"fa-{tok}"`.
2. Read the state, catching read errors (decision 8). The set kind comes from
   `classify_set`:
   - `empty`: report `No gates declared; nothing to do.` and then the line with
     `verdict=none`. Nothing runs.
   - `nonmachine`: the line with `verdict=pass` and `kept` filled in. Nothing runs.
3. `machine`: for each wave, decide each run-set gate from its predecessors
   (decision 5).
   - Gates with every predecessor met run in parallel through
     `_run_machine_gate(g, runs_by_gate, run_tag=run_tag, attempt_id=attempt_id)`.
   - Every other gate gets `not_run:<cause>`, the `pending` append from decision
     1, and a report line `  <g>: not run (<cause>)`. If that append can't be
     confirmed, the gate **stays** `not_run:<cause>` in its field, because it
     was never dispatched. It is also added to a separate `write_errors` set,
     with the report line `  ⚠ <g>: not-run record could not be written`.
   - Unclassifiable gates (decision 3) are skipped without any write, and
     they make their dependents `upstream_error`.
   - Human and procedure gates in a wave are never acted on.
     A procedure gate (`kind: procedure`) is a predecessor read from the ledger
     only. Its verifier is never resolved or spawned, in this mode or any other
     (`PROCEDURE_NEEDS_AGENT`).
4. Cyclic leftovers are `not_run:upstream_error`, which also appends `pending`.
5. The last report line is the attempt line, followed by `return 0`.
- In `Engine.run`, `fresh_attempt` is handled first. Combined with `gate` or
  `dry_run` it returns 2 with a message, before any state is read, like the
  existing `--gate`/`--dry-run` refusal. The module-level `run(...)` takes a
  `fresh_attempt=False` keyword.

### 4. `gate_orchestrator.py`: CLI strictness (`main`, `run`)

`_pop_opt` takes whatever token follows an option. So `--gate --bogus` sets
`gate="--bogus"`, and a trailing `--gate` is deleted, falling back to `None`.
`--fresh-attempt --gate` therefore runs a fresh attempt instead of being refused.
A check on leftover tokens can't see either case, so the parsing is replaced:

- New `_parse_args(argv, value_opts, flag_opts) -> (opts, positionals)`. It walks
  the tokens left to right and raises `_UsageError(msg)` on:
  - an unknown token that starts with `-`;
  - a value option that is last, or whose next token starts with `-` (`missing
    value for --gate`);
  - an option given twice;
  - an empty value.

  `--` is not special.
- `run`:
  - value options are `--registry --gate --task-id --max-parallel`; flags are
    `--dry-run --fresh-attempt`;
  - exactly one positional is required;
  - `--max-parallel` must parse with `int()`. A value of 0 or below is
    accepted and clamped by `Engine` as it is today (`max(1, min(n, cpus))`):
    the wrapper accepts `max_parallel_gates: 0`, and the plain run's behaviour
    must not change. Only a non-integer exits 2. Its value is the one exception
    to the "an option-shaped value is missing" rule: a next token matching
    `^-?[0-9]+$` counts as its value, so `--max-parallel -1` still works as
    before.
- `unlocked`: value option `--registry`, exactly one positional.
- `main` catches `_UsageError`, writes `Usage error: <msg>` plus the usage line
  to stderr, and returns 2. That happens before `Engine` is built, so nothing is
  read and nothing is written.
- The wrapper passes `--task-id`, `--max-parallel` and `--registry` before the
  user's `"$@"`. A user who repeats one of those gets exit 2 (duplicate), which
  is the intended strictness.
- `_pop_opt` and `_pop_flag` are removed (no other users: grep).
- Update the module docstring's CLI block.

### 5. `aitask_run_gates.sh`

Add `--fresh-attempt` to the header comment and to the `--help` text:
`run <task-id> [--gate <name> | --dry-run | --fresh-attempt]`. Explain one
attempt, the `ATTEMPT:` line, exit 0/1/2, and that unknown options exit 2. Make
no logic change.

### 6. Docs

- `website/content/docs/commands/gates.md`, in the `ait gates run` section:
  - an example line;
  - an option row for `--fresh-attempt`: runs every machine gate once, ignoring
    cached passes, retry budgets and the stuck heuristic; never runs human or
    procedure gates; can't be combined with `--gate`/`--dry-run`;
  - an output-table row for the `ATTEMPT:` line and its fields;
  - a sentence that unknown options are refused (exit 2) and that fresh-attempt
    failures count toward the normal retry budget.

  Current-state prose only. Then run `python3 check_links.py --build` in
  `website/`.
- `aidocs/gates/aitask-gate-framework.md`: add the flag to the invocation block
  and one bullet with the contract summary.

### 7. Tests

- **`tests/test_gate_fresh_attempt.sh`.** Its fixture helpers are modelled on
  `tests/test_gate_orchestrator.sh`: `new_fixture` via `fixture_mktemp_d`,
  `run_tmpdir_init`, a non-git cwd so the digest is None, and functions that
  don't run in subshells (so the file-backed counters aren't needed).
  - Stub verifiers append one line to an invocation log, `<dir>/inv_<gate>.log`.
    `delta()` counts the lines added.
  - Registry: `g_build` (machine, `unlocks: [g_test]`), `g_test` (machine,
    `unlocks: []`), and `g_ok` (human, `unlocks: []` in the independent case;
    `unlocks: [g_build]` in the upstream-pending case).
  - Explicit `max_retries`. Ledgers are seeded through `aitask_gate.sh append`.
  - Every case asserts the exact `ATTEMPT:` fields, the invocation deltas, and
    the full output of `aitask_gate.sh archive-ready`.

  Cases:
  1. **Budget controls, `max_retries` 0 and 1, with `g_build` always failing.**
     - Plain run: Δ1 (budget 0) or Δ2 (budget 1) within one call.
     - A second plain run: Δ0, `g_build: blocked: exhausted (retry budget spent)`,
       and `g_test: blocked: upstream g_build not satisfied`.
     - Fresh attempt: Δ1 for `g_build`, Δ0 for `g_test`, `verdict=fail`,
       `ran=g_build`, `not_run=g_test:upstream_failed`.
  2. **Stale downstream pass.** The ledger shows both machine gates passed.
     The fresh attempt re-runs both (Δ1 each), `verdict=pass`, and
     `archive-ready` gives `ALL_PASS` once `g_ok` is signed.
  3. **A predecessor broken by a repair.** The ledger shows both passed and the
     `g_build` stub now fails: `g_test` Δ0, `not_run=g_test:upstream_failed`, and
     `archive-ready` gives `BLOCKED:g_build,g_test` (`g_ok` pass is kept).
  4. **Interrupted re-entry.** Seed a `g_build` pass and a dangling `running` for
     `g_test` from an earlier `-fa-` run id. The re-entry runs both (Δ1), with a
     new attempt id, `verdict=pass`, and the old run id still non-terminal.
  5. **Human approvals are kept.** With `g_ok` passed in the ledger, the line has
     `kept=g_ok`, and the number of `g_ok` blocks is the same before and after.
  6. **`error` vs `fail`.** A verifier path that doesn't exist, and separately an
     empty `verifier:`, each give `verdict=error`, a ledger `status=error`, and
     `not_run=g_test:upstream_error`.
  7. **Upstream pending.** `g_ok` (unsigned human) unlocks `g_build`: Δ0
     everywhere, `verdict=pending`, `ran=` empty,
     `not_run=g_build:upstream_pending,g_test:upstream_pending`.
  8. **Set classification.** No gates gives `set=empty|verdict=none` after the
     `No gates declared` line. Only `g_ok` gives `set=nonmachine|verdict=pass`.
     Machine gates give `set=machine`. In all three the `ATTEMPT:` line is the
     single last line.
  9. **Uniqueness with a fixed clock.** An inline `"$PY" - <<'EOF'` imports the
     module, patches `gl.iso_now` to return a fixed second, and runs
     `Engine(...).fresh_attempt()` twice. The two attempt ids differ, and every
     `run=` id in the ledger is unique (running, terminal and `nr` blocks).
  10. **Usage.** Each case asserts exit 2, `Usage error` on stderr, and a task
      file that is byte-identical before and after (`cksum`). Invocation logs
      show Δ0.
      - `run <file> --bogus`
      - `--gate --bogus`
      - `--fresh-attempt --gate` (trailing, no value)
      - `--gate g_build --fresh-attempt`
      - `--fresh-attempt --dry-run`
      - `--registry` with no value
      - `--max-parallel x`
      - `--gate a --gate b`
      - two positionals
      - `unlocked <file> --bogus`
      - A missing task file with `--fresh-attempt`: exit 1, no `ATTEMPT:`.
      - Through the wrapper, `TASK_DIR=<fx>/aitasks aitask_run_gates.sh run <id>
        --fresh-attempt` prints the `ATTEMPT:` line, and `… --bogus` exits 2.
  11. **Correction ids and the guarded-append race.** These run in an inline
      Python block against a real fixture ledger.
      - (a) A stub that exits 0 but self-appends `fail` under its own run id.
        The attempt gives `verdict=error`. The correction's id ends with
        `-mc-fa-<hex>` of this attempt and differs from the dispatch id.
      - (b) The race, tested on `go.reconcile_terminal` directly with a
        `run_tag`, so no earlier read can consume the mock. Seed the ledger with a `running` marker and
        a verifier-written `fail` terminal for run id `R` (the concurrent
        completion).
        - Patch `go._current_run_status` with a fake that returns `running`
          **only** for the first call with `run_id == R`; every other call goes
          to the real function.
        - Wrap `go._gate_append` with a spy that records each call's
          `only_if_running` and `run` arguments, then calls the real function.
        - Call `reconcile_terminal(..., R, "pass", ..., run_tag="fa-<hex>")`.
        - Assert:
          - the spy saw a guarded append with `only_if_running == R`, which
            proves the no-op branch was reached (the fake answers only
            gate-filtered reads of `R` for this gate);
          - the real ledger's last status for `R` is still `fail` (the guarded
            write did nothing);
          - the spy then saw a correction with `run` ending
            `-mc-fa-<hex>`, and the ledger has `status=error` for it;
          - the return value is `"error"`.

        As a control, the same call with the fake removed (the real ledger
        already terminal) takes branch 4 directly, without a guarded append,
        and also returns `"error"`.
      - (c) Patch `go._gate_append` to drop writes. The `running` marker fails
        its read-back and the verifier is not spawned (invocation log Δ0). The
        gate is listed in `ran=` with outcome `error`, and `verdict=error`.
      - (d) Drop only the not-run `pending` write: wrap `_gate_append` so it
        refuses `status == "pending"`. Break `g_build` so that `g_test` is
        skipped. The line keeps `not_run=g_test:upstream_failed` (not `error`),
        `ran=g_build`, and `verdict=error` because of the write error.
      - **Uniqueness assertion** (also applied in case 9). Group every ledger
        block by `run=`. Each group holds one gate, at most one `running` and
        at most one terminal block. Every block the attempt wrote ends with that
        attempt's `fa-<hex>`.
  13. **Unclassifiable gates leave the ledger untouched.**
      - (a) `g_ok` was approved earlier (human `pass` in the ledger), then its
        registry entry is removed. The `g_ok` blocks are byte-identical before
        and after, and `archive-ready` still counts `g_ok` as satisfied. The
        line shows `set=machine`, `verdict=error`, and `g_ok` appears in none of
        `ran`/`not_run`/`kept`. `g_build` and `g_test` still run (Δ1) and pass,
        so the error comes only from the unclassifiable gate.
      - (b) The registry file is missing altogether: `set=machine`,
        `verdict=error`, every invocation log Δ0, and a byte-identical task
        file (`cksum`).
      - (c) A known machine gate with an empty verifier still records an
        explicit ledger `status=error` (case 6), unchanged.
  14. **Mismatched gate name under the same run id.** The `g_build` stub
      self-appends `pass` under gate **`g_test`** with run `$3` and exits 0.
      Expected:
      - `g_build` outcome is `error`, and its last ledger status is `error`
        (the correction);
      - the report has the `conflicting ownership` line;
      - `verdict=error`;
      - `archive-ready` lists `g_build`.
      The stray `g_test` pass is superseded by this attempt's own `g_test`
      record: `g_test` is `not_run:upstream_error` with a `pending` block.
      Two variants, each asserting `gl.live_run(text, "g_build")` is `None` (the
      run is closed) and exactly **one** engine-written `error` for `g_build` in
      this attempt:
      - (a) **Foreign only.** The stub writes only the foreign `g_test` pass.
        The guarded append is a no-op, so step 2 closes `R` with `error` under
        `R` itself and no `-mc` correction is written.
      - (b) **Own plus foreign.** The stub writes a matching `pass` under
        `g_build` **and** a foreign `pass` under `g_test`, both with `run=$3`.
        Step 3 matches, step 4 still catches the conflict, and exactly one
        `-mc-fa-<hex>` correction is appended. The result is `error`, not
        `pass`.
  15. **The plain run is unchanged.** Run the case-14(a) stub under the plain
      run, before and after the change, and diff the ledger with the volatile
      timestamps masked and the report lines. They must be identical: the
      foreign-block case is pre-existing plain behaviour, and this task does not
      change it.
      The pre-phase baseline runs this comparison before any edit.
  12. **Procedure-backed predecessor.** `g_doc` is `type: machine`,
      `kind: procedure`, `unlocks: [g_build]`, and has a logging stub verifier.
      Invocation logs show Δ0 for `g_doc` in every case.
      - (a) `g_doc` passed in the ledger: `kept=g_doc`, `g_build` and `g_test`
        run, `verdict=pass`.
      - (b) `g_doc` has no record (or `pending`): `kept=` is empty,
        `not_run=g_build:upstream_pending,g_test:upstream_pending`,
        `verdict=pending`.
      - (c) A registry with only `g_doc` gives `set=nonmachine|verdict=pass`,
        with no write for `g_doc`.
- **`tests/test_gate_fresh_attempt_unit.py`**, script-style like
  `test_gate_orchestrator_registry.py`. It covers:
  - `classify_gates` / `classify_set`: an unregistered gate and an entry with
    an unknown `type` are unclassifiable; a set of only unclassifiable gates
    gives `machine`; a set of only human/procedure gates gives `nonmachine`;
  - `combine_verdict` ranking;
  - `topo_waves`: linear, fan-out, and a cycle;
  - `format_attempt_line`, with exact strings including empty lists;
  - `_parse_args`: every usage error above as a raised `_UsageError`, and the
    accepted forms. They include `--max-parallel 0` and `--max-parallel -1`,
    both accepted and clamped to 1 worker (asserted on `Engine.max_parallel`).

### Post-phase (risk mitigations)

1. [consumer_contract_note] After the tests pass, send t2510_3 a note with `./ait note 2510_3 --from 2510_12 --file -` (quoted heredoc). It records three behaviours: (a) a machine gate the attempt does not run gets a `pending` block (`run=<iso>-<g>-nr-fa-<hex>`, note `fresh-attempt:<id> not_run:<cause>`), so a stale pass no longer satisfies `archive-ready`; (b) the verdict ranks error > fail > pending > pass, and each `not_run` cause takes the rank of its source; (c) fresh-attempt `fail`/`error` blocks count toward the plain run's retry budget; (d) any ledger write the attempt can't confirm by reading it back makes that gate `error`, and a malformed or duplicated `run` option exits 2 before anything is read. Check for `NOTE_APPENDED:`.

## Verification

- `bash tests/test_gate_fresh_attempt.sh`
- `python3 tests/test_gate_fresh_attempt_unit.py`
- Regression on the engine paths I touch (plain run, `--gate`, reconcile):
  - `bash tests/test_gate_orchestrator.sh`
  - `bash tests/test_gate_verifiers.sh`
  - `bash tests/test_gate_procedure_docs.sh`
  - `bash tests/test_gate_no_double_record.sh`
  - `bash tests/test_gate_risk_verifier.sh`
  - `bash tests/test_gate_cli_wiring.sh`
  - `bash tests/test_gate_reentry.sh`
  - `bash tests/test_gate_ledger.sh` (the t1262 correction-run contract)
  - `python3 tests/test_gate_orchestrator_registry.py`
- `shellcheck .aitask-scripts/aitask_run_gates.sh`
- `cd website && python3 check_links.py --build`

## Risk

### Code-health risk: medium
- `_run_machine_gate`, `reconcile_terminal` and the CLI parser are shared with the plain run and `--gate`. A change in their return or write behaviour could alter those paths. Every new reconciliation behaviour is gated on `run_tag`, so the plain body stays as it is today; the other changes are return values and the unreachable `vcmd is None` branch. Case 15 pins this. · severity: medium · → mitigation: inline pre-phase plain_run_baseline
- Rejecting unknown `run` flags could break a caller that passes extra arguments today. A grep of `.aitask-scripts`, `.claude/skills` and `tests` found none. · severity: low · → mitigation: inline pre-phase plain_run_baseline

### Goal-achievement risk: low
- The task text does not spell out two decisions this plan relies on: the `pending` block for gates that are not run (decision 1), and how the verdict ranks mixed outcomes (decision 2). The consumer t2510_3 might read them differently. · severity: low · → mitigation: inline post-phase consumer_contract_note

### Planned mitigations
- timing: pre-phase | name: plain_run_baseline | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health (shared helpers / CLI strictness) | desc: run the regression suites before editing and record a pass/fail baseline
- timing: post-phase | name: consumer_contract_note | type: chore | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement (decisions the task text does not state) | desc: send t2510_3 a note recording the not-run pending block, the verdict ranking and the shared retry budget

## Step 9 (Post-Implementation)

Commit the code (`feature: … (t2510_12)`) and the plan separately, then follow
task-workflow Step 9: archive the child. Its consumers t2510_3 and t2510_9
depend on it.

## Final Implementation Notes

- **Actual work done:**
  - `gate_orchestrator.py`:
    - `Engine.fresh_attempt()` and the pure helpers (`classify_gates`, `classify_set`, `topo_waves`, `worst_cause`, `combine_verdict`, `format_attempt_line`).
    - `_append_confirmed` and the gate-filtered `_current_run_status`, `_foreign_run_gates` and `_reconcile_fresh`. `reconcile_terminal` delegates to `_reconcile_fresh` only when a `run_tag` is set.
    - `_run_machine_gate` takes `run_tag`/`attempt_id` and closes the `vcmd is None` path with an explicit `error`.
    - The strict `_parse_args` replaces `_pop_opt`/`_pop_flag`: usage errors exit 2 before `Engine` is built.
  - `aitask_run_gates.sh`: header and `--help` only.
  - Docs:
    - `website/content/docs/commands/gates.md` gets an option row, the strict-parsing rule, and a "One verification attempt" section with the `ATTEMPT:` field table and exit codes.
    - `aidocs/gates/aitask-gate-framework.md` gets the invocation block and a "Fresh attempt" internals section.
  - Tests:
    - `tests/test_gate_fresh_attempt.sh`: 266 assertions, cases 1–4 and 6–18. Case 5 is folded into 2.
    - `tests/test_gate_fresh_attempt_unit.py`: 57 checks, wrapped for unittest discovery like `test_gate_orchestrator_registry.py`.
- **Deviations from plan:**
  - The plain-run body of `reconcile_terminal` is unchanged. This follows checkpoint round 4: correction ids, read-back and closing an open run apply only to tagged (fresh) runs. Plan steps 1.2–1.4 and decision 8's plain-run `-mc` id were therefore not applied to the plain run.
  - Gates with no registry entry or an unknown type are unclassifiable rather than run-set members (round 3). They are never dispatched or written, and they force `verdict=error`.
- **Issues encountered:**
  - A missing `import secrets` surfaced only on the first end-to-end run.
  - The case 1 fixture had to drop the human gate. An unlocked pending human gate stops the plain run before it prints its `blocked:` lines.
- **Review round 1 (Step 8, "Need more changes"; every concern verified valid):**
  - **Duplicate gates.** `fresh_attempt` deduplicates the active list in declared order before classification and dependency building. The plain run is untouched. Case 16 covers explicit and linear dependencies and run-id uniqueness.
  - **Verifier output.** `_spawn_verifier` captures output as bytes and never decodes it. Before, a verifier writing non-UTF-8 output raised `UnicodeDecodeError`, exited 1 with no `ATTEMPT:` line and left its run open; the plain run had the same crash. Case 17 covers exits 0 and 1 with non-UTF-8 stdout and stderr. The plain-run characterization output is byte-identical to the baseline.
  - **`--max-parallel` parsing.** It is converted with `int()` under `ValueError` handling, so `+2` and `1_0` parse as they did at HEAD, and an over-long value is a usage error instead of a traceback. It takes any next token that does not start with `--`.
  - **The wrapper.** A new engine verb, `check-args <run|unlocked>`, validates the exact command line the wrapper will exec, with the task id standing in for the task file, before the task is resolved. `run 999 --bogus` now exits 2. `unlocked` forwards its options to the engine, so `unlocked 42 --bogus` exits 2 instead of succeeding. No caller passes extra arguments to `unlocked` (grep).
  - **Single evaluation.** `fresh_attempt` classifies once through the shared `_set_kind` and passes its predecessor map to `topo_waves`.
  - **Full-block comparison.** Cases 2 and 13 seed the approval with a body field and compare whole blocks (`full_blocks`), not only marker lines.
  - **Case 15 comment.** It no longer claims a tracking task exists. The defect is offered as its own follow-up task at completion.
  - **Negative controls.** Removing the dedupe fails 8 assertions, restoring `text=True` fails 13, the HEAD wrapper fails 4, and regex-only `--max-parallel` fails 2 (the unit file aborts as well).
  - **Final counts.** test_gate_fresh_attempt 247/247, test_gate_fresh_attempt_unit 57, and all nine regression suites at baseline counts.
- **Review round 2 (both concerns verified valid):**
  - **Helper launch failure.** A missing or non-executable `aitask_gate.sh` raised `FileNotFoundError`/`PermissionError` out of `_append_confirmed` and out of the guarded append in `_reconcile_fresh`. The attempt then exited 1 with no `ATTEMPT:` line. Every fresh-attempt write now goes through `_fresh_append`, which returns False on `OSError`, so a helper that never started reads as an unconfirmed write: the gate keeps its `ran`/`not_run` placement and the verdict is `error`. The `vcmd is None` close now reports a failed closing write. The plain run still calls `_gate_append` directly, unchanged.
    - Case 18 covers a helper that is unavailable from the start (verifier never started), one that becomes unavailable after the running marker landed, and a plain-run control that still raises. The negative control (re-raising in `_fresh_append`) fails 12 assertions.
  - **Int digit limit.** The over-long `--max-parallel` checks pin the interpreter's int digit limit: `PYTHONINTMAXSTRDIGITS=4300` in the shell case, and `sys.set_int_max_str_digits` with restore in the unit file, with a skip where the interpreter has no limit. Both suites pass with the limit at its default, at 6400 and at 0.
  - **Final counts.** test_gate_fresh_attempt 266/266, unit 57, and the nine regression suites at baseline. The plain-run characterization is byte-identical to the baseline.
- **Documentation review:**
  - `website/content/docs/commands/gates.md`: level=ok prose=ok reader=not-run(not-beginner) claims=ok.
  - `aidocs/gates/aitask-gate-framework.md`: level=findings:1 prose=ok reader=not-run(untagged) claims=ok. The unresolved finding is the missing `depth` field, left as is: aidocs design docs are contributor-only and do not carry `depth`, and the frontmatter is not this task's.
  - Three unrelated dirty board/trails pages were excluded from scope by the user.
- **Key decisions:**
  - Fresh-attempt reconciliation evaluates its own status, the guarded terminal, the self-report mismatch and foreign ownership before its single return.
  - Closing a still-open run (a terminal under the run's own id) is kept separate from recording a gate error (a `-mc-fa-<hex>` correction).
- **Baseline (pre-phase plain_run_baseline, before any edit):**
  - test_gate_orchestrator 58/58, test_gate_verifiers 281/281, test_gate_procedure_docs 38/38, test_gate_no_double_record 9/9, test_gate_risk_verifier 27/27, test_gate_cli_wiring 16/16, test_gate_reentry 21/21, test_gate_ledger 37/37, test_gate_orchestrator_registry.py 41 passed. Every suite passed, so there were no pre-existing failures.
  - After the change, the same counts all pass.
  - The plain-run foreign-run-id characterization gives byte-identical output before and after the change.
- **Mutation check:**
  - Disabling the foreign-ownership check fails 8 assertions.
  - Dropping the not-run record fails 7.
  - Removing the gate filter from `_current_run_status` fails 2.
- **Post-phase consumer_contract_note:** sent to t2510_3 (`NOTE_APPENDED:2026-12-22T08:48:53Z.f8da298bd11e34171c4778da`).
- **Upstream defects identified:**
  - `.aitask-scripts/lib/gate_orchestrator.py:795` — the plain run's dispatch loop re-dispatches a gate whose run is still open. That happens when its verifier writes its result under another gate's name with the run's id. The loop goes on until the backstop (6 dispatches in the case 15 fixture), and run ids built within one second collide. Case 15 of `tests/test_gate_fresh_attempt.sh` pins the current behaviour.
- **Notes for sibling tasks:**
  - **t2510_3 (the consumer).** Bind only the last stdout line, `ATTEMPT:<id>|set=…|verdict=…|ran=…|not_run=…|kept=…`, and the exit status: 0 for every verdict, 1 for an unreadable or unresolvable task, 2 for usage. The contract points are in the note sent to t2510_3 (`NOTE_APPENDED:2026-12-22T08:48:53Z.f8da298bd11e34171c4778da`).
  - **Changes after that note.** A gate listed twice is one gate. Through `ait gates run`, a bad option is now exit 2 even for a task that does not exist. A missing `aitask_gate.sh` gives `verdict=error` with the `ATTEMPT:` line still printed.
  - **The plain run.** It still loops inside one call and still raises when `aitask_gate.sh` cannot be launched. Use `--fresh-attempt` wherever one call has to be one answer.
  - **Wrapper options.** `aitask_run_gates.sh` validates the full command line through the engine's `check-args` before it resolves the task. A sibling that adds a wrapper option must add it to the engine's `_parse_run_args`, never to a second grammar in the shell.
