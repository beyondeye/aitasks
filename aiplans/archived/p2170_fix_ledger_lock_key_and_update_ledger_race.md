---
Task: t2170_fix_ledger_lock_key_and_update_ledger_race.md
Base branch: main
Output branch: main
---

# t2170 — Normalize the gate lock key; make `aitask_update.sh` ledger-safe

## Context

aitasks_go#t22_4 rewrote 39 task files while other sessions appended notes and
had to wrap both defects below with its own lock-holding wrapper.

1. **Gate lock key follows the caller's spelling.** `aitask_gate.sh` builds the
   per-task lock key as `local key="${task_id//\//_}"`. **Line refs in the task
   are stale:** the sites are now `:560`, `:692`, `:1548` and `:1807`. Measured
   on the current tree: `:692/:1548/:1807` run `resolve_task_file` first, and
   that function rejects `t`-prefixed ids (`aitask_gate.sh status t2170` → "No
   task file found"). `:560` strips the `t` first (t1925). The divergence is
   latent; the need is **one canonical key derivation** shared by every writer
   of these locks.
2. **`aitask_update.sh` is a lock-free read-modify-write.**
   - Batch parses at `:2147` and writes at `:2635` with no ledger lock, so a
     note (`note_<id>`) or gate run (`gate_<id>`) appended in between is lost.
   - `write_task_file` re-emits the `active_gates*` tuple from the parse-time
     `CURRENT_ACTIVE_*` (`:907-911`).
   - `--description`/`--desc-file` replace `## Inbox` / `## Gate Runs` with the
     caller's copy; fold pipes a snapshot.
   - Interactive mode parses at session start (`:1843`) and saves minutes later
     (`:2036`).
3. **`materialize-active` spans two processes.** `cmd_materialize_active` holds
   `gate_<key>` (`:1549`) while a **child** `aitask_update.sh` writes the tuple
   (`:1654`) or clears a stale one (`:1566`).
   - If update simply takes note + gate, it deadlocks on its parent's lock.
   - Handing the parent's locks to the child is unsafe: the locks stay
     recorded under the *parent's* PID, so if the parent dies, `stale_lock.sh`
     reclaims them while the child is still writing.
   - **The writer must own the transaction.**

Intended outcome:
- Every task-file rewrite holds that task's note and gate locks, owned by the
  writing process, for the whole read-modify-write.
- One lock order everywhere: note → gate for a task, child → parent across
  tasks.
- Replaced descriptions keep the on-disk live ledgers.
- Deterministic tests prove a note, and separately a gate run, appended in the
  vulnerable window survive.

## Approach

### Pre-phase (risk mitigations)
- **baseline_existing_suites** — before any edit, run these on the clean tree
  and record each verdict in the plan: `test_gate_lock_characterization.sh`,
  `test_ledger_lock_exit_trap.sh`, `test_archive_rearm_exit_trap.sh`,
  `test_gate_active_gates.sh`, `test_web_merge_materialize.sh`,
  `test_note_append.sh`, `test_note_read_receipts.sh`,
  `test_note_section_order.sh`, `test_fold_content.sh`, the fold-mark tests,
  `test_release_notify.sh`, `test_task_data_writer_guard.sh`,
  `test_integration_fields_roundtrip.sh`, and all `tests/test_update_*.sh`.
  Failures already present are attributed as pre-existing.

### 1. `lib/ledger_block.sh` — shared key + an owned lock set (additive)

- **`ait_ledger_task_key <id>`**: strips one leading `t`, then applies today's
  `/`→`_`. Ids that reach a lock today map to themselves, so lock directory
  names are unchanged across versions.
- **Lock set** (single-lock callers are unchanged byte for byte):
  - `_AIT_LEDGER_LOCK_SET=()` holds `dir<TAB>token` entries in acquisition
    order, all owned by this process.
  - `ait_ledger_lock_set_acquire <ns> <key> <reclaim_label> <fail_label>
    [<ns> <key> <reclaim_label> <fail_label> …]`. Labels are given **per pair**,
    so each lock keeps its own diagnostics. The note pair uses
    `note lock`/`note append lock` (as `aitask_note.sh` does). The gate pair
    uses `gate lock`/`gate append lock` (as `acquire_gate_lock` does), so a held
    gate lock still reports `Failed to acquire gate append lock for <key> …`:
    - It **appends** and may be called again to *extend* a held set (the
      parent).
    - Each pair goes through `ait_ledger_lock_acquire`; the slot is moved into
      the set and cleared before the next pair. It dies if the slot is already
      occupied.
    - **The caller's EXIT trap must be armed before the first call.**
      Exhaustion on pair *k* dies before *k* is recorded, so the trap releases
      exactly the pairs already held and never a competitor's directory.
  - `ait_ledger_lock_release` also releases the set, in reverse order (rc 1 if
    any release failed). The `exit_trap` / `release_checked` contracts
    therefore cover it unchanged.
- **No cross-process sharing of any kind.** Every lock is acquired and released
  by the process that writes under it.
- **Lock order** (documented in the lib header): note before gate for a task,
  child before parent across tasks. The only multi-lock holder is
  `aitask_update.sh`.

### 2. `lib/active_gates.sh` — narrowly shared compute (new, small)

Moved, not rewritten. It is sourced by both `aitask_gate.sh` and
`aitask_update.sh`:
- `ait_active_profile_stamp <profile>`: today's `_profile_stamp_name` body
  (`aitask_gate.sh:1460-1469`).
- `ait_active_compute <task-file> <profile>`: today's `cmd_compute_active`
  (`:1476-1478`), i.e. `gate_ledger.py compute-active <file> <profile>
  <mv-allowlist csv>`, with the allowlist from `task_utils.sh`'s
  `MANUAL_VERIFICATION_REACHABLE_GATES`. It returns 1 when no python resolves.

`aitask_gate.sh`'s `cmd_compute_active` / `_profile_stamp_name` become one-line
calls to these, so `active-gates-status` keeps the **identical** compute rule.
The lib is sourced at startup in both scripts. Following the source-on-startup
rule in `aidocs/framework/shell_conventions.md`, any test scaffold that copies
these scripts gains the file. The baseline suites expose a missing copy.

### 3. `aitask_gate.sh`

- The three single-lock sites (`:560`, `:692`, `:1807`) use
  `key="$(ait_ledger_task_key "$task_id")"`. They are otherwise unchanged:
  `acquire_gate_lock`, then the trap.
- **`cmd_materialize_active` takes no lock any more.** It keeps:
  - argument parsing;
  - the no-`--profile` refusal (still nothing is written or cleared);
  - `resolve_task_file` / `refuse_bundled_gate_target`;
  - the post-unlock `_warn_unverifiable_active`;
  - `_persist_task_file`, the path-scoped commit after the lock.
- The protected read-compute-write moves into one call,
  `aitask_update.sh --batch <id> --materialize-active <profile>` (§4), whose
  single result line it maps **to today's stdout and messages exactly**:

  | update result | gate.sh does (unchanged contract) |
  |---|---|
  | `MATERIALIZE:NOOP\|<active>` | warn-unverifiable, persist → `NOOP:unchanged` / `NOOP_UNCOMMITTED:pending-persist` |
  | `MATERIALIZE:WRITTEN\|<active>` | warn-unverifiable, persist → `MATERIALIZED[_UNCOMMITTED]:<csv>\|(empty)` |
  | `MATERIALIZE_FAILED:<reason>\|<state>` | `die "materialize-active: <today's text for reason> — <today's state text>"` |
  | non-zero exit, no result line (lock exhaustion, a refusal, or a death mid-write) | **no recovery write of any kind.** `die "materialize-active: tuple write failed — WARNING: materialization did not complete and no stale-tuple clear was confirmed — the existing tuple (if any) may still govern; re-run materialize-active before relying on enforcement"`. Failures before acquisition leave the file untouched. Any clear that is owed happens only inside the writer's own transaction (the `MATERIALIZE_FAILED` row). |

  The `<reason>` codes map 1:1 to today's messages:
  - `profile_unreadable` → "profile not a readable file: \<p\>"
  - `compute_failed` → "compute failed (python unavailable or invalid profile?)"
  - `no_digest` → "compute produced no digest"

  The `<state>` codes are `absent` and `cleared`. They map to today's "no prior
  tuple present; …" and "stale tuple cleared; …" strings.
  - A clear that the writer attempted but could not complete dies inside the
    transaction with no result line, so it is reported through the
    "unconfirmed" row above. It is never reported as cleared.
  - `aitask_gate.sh` no longer invokes `--clear-active-gates` anywhere. The
    stale-tuple clear exists only inside the writer-owned transaction, where the
    gate lock is held across the failure cleanup, as `_materialize_fail` does
    today.
- Stderr is inherited, so the writer's lock diagnostics (`Failed to acquire gate
  append lock for <key> …`) reach the caller unchanged.
  `tests/test_gate_lock_characterization.sh` Test 4 (`:233-245`) is kept **as
  is** and must pass. It covers the contention message, the non-zero exit and
  the negative control, which still prints `MATERIALIZED:tests_pass`.

### 4. `aitask_update.sh` — lock the RMW, own materialization, preserve ledgers

**Helpers:**
- `update_ledger_lock <task-id>`:
  1. arms `trap 'ait_ledger_lock_exit_trap' EXIT` + `ait_archive_rearm_exit_trap`
     **first**;
  2. then calls `ait_ledger_lock_set_acquire note <k> "note lock" "note append
     lock" gate <k> "gate lock" "gate append lock"`, the same labels the
     single-lock writers use.
- `update_ledger_extend <task-id>` extends the held set (the parent).
- `update_ledger_unlock`: `ait_ledger_lock_release_checked`, `trap - EXIT`,
  `ait_archive_rearm_exit_trap`.
- These are the only acquire sites in the script.

**Batch (`run_batch_mode`):**
1. `resolve_task_file`; **buffer the `--desc-file` input** (file or stdin, moved
   up from `:2260`) **before any lock**.
2. `update_ledger_lock`; `parse_yaml_frontmatter`, now under the lock. Then the
   pause seam (below).
3. **`--materialize-active <profile>`** (new, mutually exclusive with every
   other update flag except `--silent`):
   - Under the held locks, the op computes against the file it just parsed:
     - unreadable profile, failed `ait_active_compute`, or no digest → if the
       tuple is present, set `BATCH_CLEAR_ACTIVE_GATES=true` and continue to
       the write; otherwise nothing to write. In both cases a
       `MATERIALIZE_FAILED:<reason>|<state>` result follows the write;
     - computed tuple equals the parsed `CURRENT_ACTIVE_*` (the same four
       comparisons as today's `:1627-1631`) → unlock, print
       `MATERIALIZE:NOOP|<active>`, exit 0. No rewrite and no `updated_at`
       bump;
     - otherwise set the four `BATCH_ACTIVE_GATES*` values and their `_SET`
       flags, which is exactly what the four flags do today.
   - The tuple then reaches the file only through the existing path (`:2310`
     → `write_task_file`) and its existing preflights.
   - The result line is printed after the write and after
     `handle_child_task_completion`: `MATERIALIZE:WRITTEN|<active>` (exit 0) or
     the failure line (exit 3). If the in-transaction clear write itself dies,
     the process exits non-zero with no result line, which gate.sh reports as
     *unconfirmed* and never retries.
   - **A dedicated result channel.** At the start of the op, `exec {res_fd}>&1
     1>&2`, so every other stdout write goes to stderr: child-completion
     `success`/`info` (`:1462-1464`), `Updated:` and any helper output. The
     result line alone goes to `>&"$res_fd"`. gate.sh's captured stdout
     therefore holds exactly one parseable line.
   - Behaviour is otherwise unchanged. A tuple write on an already-Done child
     still runs `handle_child_task_completion`, as today's `--active-gates*`
     call does, under the extended set.
   - No commit: gate.sh persists after the unlock, as today.
4. Existing checks, unchanged; every refusal is a `die`.
5. **All fallible description work happens before `--validate-only` returns:**
   with `--description`/`--desc-file` and without `--replace-ledgers`,
   `new_description = splice(BATCH_DESC, on-disk body)`. A missing python
   refuses with the same diagnostic in both modes (the `:360-364` /
   `:2599-2603` contract).
6. `_int_parent` (existing `parent_rewrite_target`; it needs the parsed
   `CURRENT_STATUS`). When a parent rewrite is due, **extend the held set with
   the parent's pairs** before any write. Exhaustion leaves both files
   untouched.
7. `--validate-only` → unlock and return.
8. Labels vocab, rename, `write_task_file`, then `handle_child_task_completion`
   (the parent's parse → write runs under the extended set), then unlock.
9. `--commit` after the unlock (as the note writer does).

**Interactive — re-read under the lock and merge three ways.** At session
start, snapshot the base of the editable fields: priority, effort, deps,
issue_type, status, labels, risk_code_health, risk_goal_achievement, the
description and the resolved path. `interactive_save_locked` (factored from
`:1990-2040`):
0. **Secure the edit first.** If the description was edited (the editor temp
   file is already gone), write it to a fresh
   `${TMPDIR:-/tmp}/aitask_update_t<id>_edit.XXXXXX.md`.
   - Every refusal from here on names that path.
   - **This attempt removes its own copy only after its task write succeeds.**
     A failed attempt's copy remains for the user. There is no cross-attempt
     tracking: a later successful save neither finds nor removes an earlier
     attempt's file.
1. `update_ledger_lock`; re-resolve and re-parse. All `CURRENT_*` values are
   fresh, including `CURRENT_ACTIVE_*`, so non-editable fields come from disk.
2. Merge each editable field three ways (`theirs` = fresh value):
   - mine == base → theirs;
   - theirs == base → mine;
   - both changed to different values → conflict.
3. Description:
   - unchanged in the session → theirs, whole;
   - otherwise, when `nonlive_equal(base, theirs)` → `splice(mine, theirs)`;
   - otherwise → conflict.
4. Rename: if the session renamed and the fresh path differs from the base
   path → conflict.
5. **Conflicts are refused here**, before the parent is touched: name each field
   with its three values, print the step-0 path, `die`.
6. Then `parent_rewrite_target` from the merged status, extending the set when
   it is due.
7. The existing save-time checks on the merged values
   (`validate_parent_completion`, the manual-verification invariant against the
   fresh `CURRENT_FOLLOWUP_KIND`, both `integration_preflight_or_die`), labels
   vocab, rename, write, remove this attempt's step-0 copy, parent completion,
   unlock.

The trailing `main "$@"` becomes an `if [[ "${BASH_SOURCE[0]}" == "$0" ]]` form,
so tests can source the script; behaviour when executed is unchanged.

**Ledger splice** (`lib/plan_paths.py`, beside `split_task_framework_sections`
and `split_folded_history`):
- "Live" = `## Inbox`, `## Gate Runs` and loose ledger blocks.
  `## Folded History` follows the caller's text.
- **Boundary normalization `_norm_part`:** strip a part's leading and trailing
  blank lines before comparing. Creating the first ledger section turns
  `'Task description'` into `'Task description\n\n'` (verified with the
  existing functions). `nonlive_equal` and the splice's live-equality both use
  it.
- `splice_live_ledgers(new, current)`:
  - normalized live parts equal → `new` **verbatim**;
  - otherwise → new declared + history, then the current live part, assembled
    as fold assembles (blank-line joins, `FRAMEWORK_RUN_SEPARATOR` before live
    text that opens without a `##` header).
- Shell wrapper:
  - python-free fast path when neither text names
    `Inbox`/`Gate Runs`/`Folded History` or contains `**`;
  - otherwise inline python;
  - no python → `die` with one fixed diagnostic naming `ait setup` /
    `--replace-ledgers`.

**`--replace-ledgers`** (batch only): write the supplied description verbatim,
still under the lock. It is refused without `--description`/`--desc-file`.
`--help` documents it and notes that `--description`/`--desc-file` keep the live
ledgers. `--materialize-active` is documented there too.

**Test-only seam `AIT_UPDATE_TEST_PAUSE_DIR`**, following
`AIT_NOTE_FAIL_AFTER_APPEND` / `AIT_LEDGER_FAIL_APPEND` and never set in normal
operation. Right after the under-lock parse (batch, including
`--materialize-active`, and `interactive_save_locked`) it touches `$dir/paused`
and polls for `$dir/resume` (0.1 s steps, bounded at 30 s, then `die`).

### 5. Docs

`website/content/docs/commands/task-management.md`:
- `ait update` batch table (`:244-245`): ledgers are kept; add a
  `--replace-ledgers` row.
- Interactive section (`:210-218`): one sentence saying a save re-reads the task,
  refuses when the same field also changed meanwhile, and keeps the edited text
  in a named file.

`--materialize-active` is internal plumbing behind `ait gates`/the workflow, so
it is documented in `--help` only. Run `python3 check_links.py --build` in
`website/`.

### 6. Tests

**`tests/test_gate_lock_characterization.sh` Test 8a** (`:388-394`): gate.sh now
has three gate-lock sections.
- The pairing check stays, with its count assertion set to `3`.
- A new assertion: `cmd_materialize_active`'s body contains no
  `acquire_gate_lock` / `ait_ledger_lock_set_acquire`, so its locked section
  lives in the writer.
- The new file pins the writer's own sites (below).

**New `tests/test_update_ledger_lock.sh`.**

Fixture:
- a bare-remote clone, legacy-mode data repo and `AIT_DIR` code repo (from
  `tests/test_note_append.sh`);
- profiles + `gates.yaml` as in `tests/test_gate_active_gates.sh:new_fixture`;
- a parent with two children;
- a private `AITASKS_LOCK_DIR`; file-backed counters.

Python is hidden with a scratch `HOME` plus a `PATH` without `python3`, and
`AIT_PYTHON` unset (the candidates in `lib/python_resolve.sh:62-73`).

1. **Key mapping:** `t1854_14`→`1854_14`, `1854_14`→`1854_14`, `42`→`42`.
2. **Lock set:**
   - acquire + release removes both directories (asserted by absence);
   - extend + release removes all four;
   - an occupied slot is refused;
   - a `die` with the set held exits with its own status and removes all.
3. **Structural arming:** the only `ait_ledger_lock_set_acquire` calls under
   `.aitask-scripts/` are inside `update_ledger_lock` / `update_ledger_extend`.
   Each follows `update_ledger_lock`'s trap line, and `update_ledger_extend` is
   reachable only with a set already held. A new call site elsewhere fails the
   test.
4. **materialize-active, real verb:**
   - (a) **success:**
     - `--profile fast.yaml` → `MATERIALIZED:<csv>` with the tuple in the file;
     - an immediate re-run → `NOOP:unchanged` with the file byte-identical (no
       `updated_at` bump);
     - `--profile default.yaml` → `MATERIALIZED:` with the new tuple;
     - stdout is exactly one line each time, and no lock directory is left.
   - (b) **failure:**
     - a missing profile with an existing tuple → non-zero, today's message
       with "stale tuple cleared; raw gates: fallback governs", and the tuple
       key removed;
     - with no prior tuple → "no prior tuple present…";
     - with python hidden → "compute failed (…)";
     - no `--profile` → refused and nothing written.
   - (c) **contention:** a live holder owns `gate_<key>`. materialize-active
     fails non-zero, and its output contains
     `Failed to acquire gate append lock` and the "unconfirmed" text, never
     "cleared". Immediately after: `note_<key>` is absent, the holder's gate
     lock and owner token are intact, and the file, including any existing
     tuple, is byte-identical.
   - (e) **failed contender, then successful materialization:**
     1. B (`--profile default.yaml`) is paused by the seam inside its
        transaction.
     2. A (`--profile fast.yaml`, over a task that already carries a stale
        tuple) exhausts and exits non-zero while B holds the locks.
     3. Resume B, which writes the default tuple. The default tuple is
        present.
     4. **Invocation record, not a timing wait.** Group 4 runs gate.sh from a
        scratch copy of the script tree. In it, `aitask_update.sh` is a shim
        that appends `<PPID> <argv>` to a log and then `exec`s the real script,
        kept beside it as `aitask_update.real.sh`; the real script resolves its
        libs from the same directory.
        - Filtered by A's gate.sh pid (`$!`), the log holds **exactly one**
          `--materialize-active` invocation and **no** `--clear-active-gates`
          invocation.
        - A synchronous recovery call that exhausted while B was paused would
          therefore still fail the test. No post-exit wait is needed.
     5. Structurally, `aitask_gate.sh` contains no `--clear-active-gates`
        invocation (kept as a second, static guard).
   - (f) **completed child with a parent:** materialize a child that is already
     `Done`.
     - Captured stdout is **exactly one** line, `MATERIALIZED:<csv>`, with the
       child-completion messages on stderr.
     - The child carries the tuple.
     - The parent's `children_to_implement` is consistent with today's
       behaviour of the `--active-gates*` call (asserted against a pre-fix run
       on the same fixture).
     - No lock directory is left.
   - (d) **parent termination:**
     1. run materialize-active with the pause seam;
     2. wait for `paused`, then read the lock dirs' recorded pid: it is the
        **update** process, not gate.sh's;
     3. `kill -9` the gate.sh process;
     4. a note append started now does **not** land while update is paused (no
        stale reclaim: the owner is alive);
     5. resume. The update's tuple write lands, then the note lands, and no
        lock directory is left.
5. **Partial acquisition (batch):**
   - A holder owns `gate_<key>`; `--priority low` exits non-zero. Immediately
     after, `note_<key>` is absent, the holder's lock is intact, and the file
     is byte-identical.
   - **Parent contention:** a holder owns the *parent's* `gate_<key>`;
     `--batch <child> --status Done` fails. Both files are byte-identical and no
     child lock is left. After release, the retry succeeds: the child is Done
     and the parent is updated.
6. **Controlled interleavings, separate scenarios:**
   - (a) update vs **note only**: pause the batch update with the seam; while
     paused the note has not landed; resume within ~1 s; both land.
   - (b) update vs **gate only**: the same with
     `aitask_gate.sh append <id> risk_evaluated pass type=machine`.
   - (c)/(d) the same two scenarios with `--desc-file` over a stale snapshot;
     the splice keeps the record.
   - Note and gate writers never run at the same time in these scenarios.
7. **Splice / validate-only parity:**
   - a stale-snapshot `--desc-file`, and `--description "<stale text>"`, keep a
     note and a gate block;
   - `--replace-ledgers` drops them (control);
   - equal live parts give a byte-identical description;
   - **with python hidden** and a ledger-bearing `--description`, both
     `--validate-only` and the real run exit non-zero and **print the splice's
     fixed missing-python diagnostic** (asserted by content in each run, so an
     option-parsing error cannot satisfy it), and the file is unchanged.
8. **Delayed stdin producer:** `{ sleep 3; cat desc; } | … --desc-file -` runs
   in the background. A note append, and in a separate run a gate append,
   finishes in under 2 s (timed) and is kept.
9. **Interactive save** (source the script in a subshell, no fzf):
   - (a) profile change while open:
     1. materialize with `fast.yaml`;
     2. parse and snapshot the base;
     3. materialize with `default.yaml`;
     4. save with a new priority.
     The file carries the default tuple and the new priority.
   - (b) the **first** `## Inbox` section, and separately the first
     `## Gate Runs` section, arrives while open, plus an edited description: no
     conflict, and both are kept.
   - (c) the same field changed on disk and in the session: refused, file
     byte-identical, no lock directory left, and this attempt's recovery file
     holds the edit.
   - (d) a change on disk only (status) plus a session change (priority): both
     land.
   - (e) completed child with the parent lock held:
     - a conflicting edit is refused **as a conflict**, and its recovery file
       holds the edit;
     - a non-conflicting edit dies on parent exhaustion; its recovery file holds
       the edit, both files are byte-identical, and no child lock is left;
     - after release, a retry succeeds and **removes its own** recovery copy,
       while the copies of the earlier failed attempts **remain**.
10. **Refusal path:** an invalid `--priority` leaves the file untouched and no
    lock directory.
11. **Supplementary stress, classified separately (not the guarantee):** run
    updates + note appends, then separately updates + gate appends. Every
    record is present and no lock directory is left. Mixed note + gate stress is
    excluded: those writers replace the whole file under independent locks
    (`ledger_block.sh` `_ait_ledger_swap_tmp`, `gate_ledger.py:2475-2478`) and
    can race each other without update. That is recorded as an upstream defect
    (Step 8b).

**Pre-fix control** (no stash and no restore in the shared tree):
- Copy HEAD's scripts into a scratch tree and patch in **only** the pause seam.
- Run 6a–6d, 7's preservation half and 8. All must lose the record pre-fix.
- 1–5, 7's parity half and 9 exercise new API or structure: classified as not
  applicable pre-fix.
- Record the classification table in the final notes.

### Post-phase (risk mitigations)
- **measure_lock_hold_window** — time the locked window (acquire → release)
  with a temporary stderr timestamp for:
  - a plain `--priority` update;
  - a `--desc-file` update over a ledger-bearing body;
  - a child `--status Done` (extended set);
  - `--materialize-active`, which includes the python compute;
  - `interactive_save_locked`.
  Each must sit well under the ~6 s writer retry budget; otherwise narrow the
  window before commit. Record the numbers in the final notes.

## Verification

- `bash tests/test_update_ledger_lock.sh` (last-line verdict).
- Every pre-phase baseline suite, compared verdict by verdict (notably
  `test_gate_active_gates.sh` and `test_web_merge_materialize.sh` for an
  unchanged materialize contract).
- `shellcheck .aitask-scripts/aitask_update.sh .aitask-scripts/aitask_gate.sh .aitask-scripts/lib/ledger_block.sh .aitask-scripts/lib/active_gates.sh`
- `bash tests/run_all_python_tests.sh`, verdict from the last line.
- `website/`: `python3 check_links.py --build`.

## Risk

### Code-health risk: medium
- Shared `lib/ledger_block.sh` gains a lock set; a release-path bug could wedge a key or alter a die's status · severity: medium · → mitigation: inline pre-phase baseline_existing_suites
- materialize-active's locked transaction moves into the writer behind a result-line protocol; a mapping slip would change the stdout/messages task-workflow Step 4 parses · severity: medium · → mitigation: inline pre-phase baseline_existing_suites
- Batch, materialize and interactive saves hold note+gate (and parent) locks across read→write; concurrent writers have a ~6 s retry budget (fail-safe, typed error) · severity: medium · → mitigation: inline post-phase measure_lock_hold_window
- Interactive save restructured (three-way merge, extracted function, source guard); the fzf menu wiring stays without automated coverage · severity: medium · → mitigation: none (accepted — group 9 drives the extracted save directly; menu wiring unchanged)

### Goal-achievement risk: low
- When live sections differ, the splice re-assembles ledgers at the end, reordering legacy bodies with text after their ledgers (fold does the same) · severity: low · → mitigation: none (accepted — only on the replaced/edited-description path; covered by groups 6–7)

### Planned mitigations
- timing: pre-phase | name: baseline_existing_suites | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: shared lock lib and materialize contract regressions | desc: Run the lock/note/fold/update/materialize suites on the clean tree before editing and record verdicts
- timing: post-phase | name: measure_lock_hold_window | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: lock-hold window vs writer retry budget | desc: Time every locked window (batch, extended parent set, materialize, interactive save) and confirm each is well under 6 s

## Step 9

Post-implementation: commit the code and plan separately (Step 8), then archive
via the standard Step 9 flow on `main` (current-branch mode, no worktree).
Upstream defect to surface at Step 8b: the note and gate append writers replace
the whole task file under independent locks and can lose each other's record.

## Post-Review Changes

### Change Request 1 (2026-12-21 19:17)
- **Requested by user:** verify and address eight review concerns (six blocking, two marked follow-up).
- **Changes made:**
  1. *Splice fast path narrower than the parser* (blocking, confirmed): `_ledger_text_may_carry` is now fold's conservative substring test (`Inbox`, `Gate Runs`, `Folded History`, `**`, the run separator), not a line-anchored grep. Python `str.splitlines()` splits on U+2028 and `\s` matches U+00A0, so an anchored shell pattern could miss a loose record. Test 7f covers both forms, counted by `gate_ledger.parse_gate_run_blocks` before and after.
  2. *Prose after a terminal ledger silently dropped* (blocking, confirmed; batch had the same hole):
     - the interactive editor is given only the editable part (`plan_paths.editable_part`: declared + Folded History), so text added at the end lands as description text;
     - in both modes, ledger-section lines in the supplied text that the file's live ledgers do not hold (`plan_paths.foreign_live_lines`; ledgers are append-only) are refused instead of dropped. The interactive refusal is a conflict that keeps and names the recovery copy; batch dies unless `--replace-ledgers`.
     - Tests: 9f, 9g, 7g; 3f pins the menu wiring.
  3. *materialize-active acted on a different file than gate.sh resolved* (blocking, confirmed):
     - gate.sh passes the file it resolved and validated (`--materialize-file`);
     - `aitask_update.sh` validates that the name and directory belong to the id, re-checks after the lock that the file still exists, and computes and writes on that file;
     - a target this script would not resolve itself (alternate `TASK_DIR`, loose archived) gets its tuple only, with no parent bookkeeping;
     - every batch write now refuses a file that vanished before the lock.
     - Test 4g: alternate `TASK_DIR` with a same-id default-tree task left untouched; unchanged loose archived task gives `NOOP:unchanged`; a mismatched target is refused.
  4. *Parent rewritten without its locks* (blocking, confirmed):
     - the parent pair is taken from `child_completion_due` (child id + resulting Done), never from whether a parent file exists;
     - `handle_child_task_completion` refuses to rewrite a parent whose locks this process does not hold (`ait_ledger_lock_set_holds`).
     - Tests: 5c, 5d, 3e.
  5. *Recovery path named only on conflict* (blocking, confirmed): `update_ledger_lock` arms the sanctioned explicit-status trap spelling with `update_exit_notice` in front, so every unsuccessful exit after the recovery copy exists names it, with the status and lock release unchanged. Tests: 9e (parent exhaustion), 9g, 9h (no usable lock base).
  6. *`--replace-ledgers` with empty input kept the old text and returned 0* (blocking, confirmed): an empty description with `--replace-ledgers` is refused; the ordinary empty-input fallback is unchanged. Test 7h.
  7. *Interactive child rename loses `t<parent>/`* (follow-up, confirmed pre-existing at HEAD line 2027): left as is here; one follow-up task at Step 8b.
  8. *Test synchronization misses not counted* (follow-up, confirmed): fixed here because it is in this task's own new test. `synced` counts a missed pause or holder as a failure, and the stress group asserts every writer exited 0.
  - Verification: every fix has a mutation that re-introduces the defect in a scratch copy and fails the new assertions (m1: 7f ×2; m2: 7g, 9g; m3: 4g ×4; m4: 5c, 5d; m5: 9c, 9e, 9g, 9h; m6: 7h ×3).
- **Files affected:** `.aitask-scripts/aitask_update.sh`, `.aitask-scripts/aitask_gate.sh`, `.aitask-scripts/lib/ledger_block.sh`, `.aitask-scripts/lib/plan_paths.py`, `tests/test_update_ledger_lock.sh`, `website/content/docs/commands/task-management.md`
- **Concern resolutions:**
  - 2 — fixed (`task-management.md`: the description menu item says notes and gate runs are not shown and are kept; the `--description` row states the refusal for lines after a ledger section);
  - 5 — fixed (Save step: "whenever a save is refused after you edited the description");
  - 6 — fixed (`--replace-ledgers` row: "An empty text is refused");
  - 1, 3, 4 — no documentation change needed (internal behaviour that matches what the page already states).

### Change Request 2 (2026-12-21 20:40)
- **Requested by user:** verify and address eight further review concerns (four blocking, four follow-up).
- **Changes made:**
  1. *Unchecked temp-file writes in `_ledger_py`* (blocking, confirmed): both `printf` writes are checked; on failure both files are removed and the call dies before python runs (the caller's `|| exit 1` keeps the status). Test 7i: a mktemp shim makes the second ledger temp file read-only, and the update is refused with the file and its gate record unchanged.
  2. *Batch parent lookup and preflight ran before the parent lock and outside the native check* (blocking, confirmed):
     - the lookup and `integration_preflight_or_die` on the parent now run only for a native target whose child completes, after `update_ledger_extend` and before any write (the interactive order);
     - test 5e changes the parent into an unpreservable file while the child waits on the parent's gate lock, synchronized on the parent's note lock; the child is not written;
     - test 4g materializes an alternate-tree Done child while an unrelated default-tree parent holds a quoted key.
  3. *An appended requirement landed inside Folded History* (blocking, confirmed):
     - `editable_part` is now the declared text only;
     - the interactive save composes edited declared text + the file's history + its live ledgers (`plan_paths.compose_edit`), refusing typed framework text the file does not hold;
     - test 9i asserts through `plan_paths.task_body_text`.
  4. *`echo "$description"` swallowed `-n` / `-e` / `-E`* (blocking, confirmed):
     - the writer uses `printf '%s\n'` (test 7j);
     - the "exact" wording is gone: help and docs say `--replace-ledgers` writes the text as given, and that a `--desc-file` input loses its trailing blank lines (`$(cat)`; `--description` keeps them).
     - The same `echo "$description"` exists in `aitask_create.sh` (lines 686, 832, 2353): recorded as an upstream defect.
  5. *Interactive child rename* (follow-up, confirmed again): stays a Step 8b follow-up.
  6. *GNU-only `sed -i` and `date +%s%N` in the new test* (follow-up): fixed here (own new test) with `sed_inplace` and a python monotonic clock.
  7. *Two python passes per ledger-bearing write* (follow-up): fixed here as part of item 3. `batch_splice` / `compose_edit` validate and assemble in one pass (`_ledger_one_pass`), so the locked window starts python once.
  8. *Dead `cmd_compute_active`* (follow-up, confirmed: no caller at HEAD either besides materialize): removed; the `aitask_gate.sh` and `lib/active_gates.sh` comments now say which part is shared (the profile stamp) and how each path reaches gate_ledger.py.
  - Verification: mutations m7 (7i ×3), m8 (4g ×2, 5e), m9 (9i ×2), m10 (7j ×3) each fail without their fix.
- **Files affected:** `.aitask-scripts/aitask_update.sh`, `.aitask-scripts/aitask_gate.sh`, `.aitask-scripts/lib/active_gates.sh`, `.aitask-scripts/lib/plan_paths.py`, `tests/test_update_ledger_lock.sh`, `website/content/docs/commands/task-management.md`
- **Concern resolutions:**
  - 3 — fixed (`task-management.md`: the menu item now names folded history among what the editor does not show);
  - 4 — fixed (`task-management.md`: the `--replace-ledgers` row no longer says "exactly"; it states the `--desc-file` trailing-blank-line rule);
  - 1, 2 — no documentation change (failure handling and ordering inside an existing refusal).

### Change Request 3 (2026-12-21 21:45)
- **Requested by user:** verify and address four further review concerns (one blocking, three follow-up).
- **Changes made:**
  1. *`_norm_part` collapsed internal blank lines, so the interactive save reverted another writer's blank-line edit* (blocking, confirmed):
     - `nonlive_equal` compares declared text with `_canonical_declared`, which normalizes only at the cuts where framework text was removed (blank lines on both sides reduced to one) and at the ends; every other line, internal blank lines included, compares exactly;
     - history is compared with only its end blank lines dropped;
     - `_norm_part` is now used only for live-part equality;
     - the partition loop moved into `_framework_picks`, shared by `split_task_framework_sections` and `_canonical_declared`, so both read lines the same way.
     - Test 9j: a fenced example in a task with a gate record; another writer adds a blank line inside it while the session is open; the session's save is a description conflict, the other writer's text and the gate record are kept, and the recovery file holds the edit. The first-ledger (9b) and editable-part (9f, 9i) cases still save.
  2. *Interactive child rename* (follow-up): stays the Step 8b follow-up task.
  3. *`batch_splice` partitioned both texts twice* (follow-up): fixed here; it partitions each text once and assembles through `_splice_parts`.
  4. *7i assumes a read-only file cannot be written* (follow-up, plausible): fixed here; the case first probes whether a mode-444 file can be written and skips with a message on a privileged runner.
  - Verification: mutation m11 (the old whole-text normalization) fails 9j ×4.
- **Files affected:** `.aitask-scripts/lib/plan_paths.py`, `tests/test_update_ledger_lock.sh`
- **Concern resolutions:** no documentation change (an internal comparison rule; the page's description of the save, which refuses when a field you edited also changed on disk, already covers it).

### Change Request 4 (2026-12-22 08:30)
- **Requested by user:** two follow-up concerns.
- **Changes made:**
  1. *Interactive child rename* (follow-up, confirmed): no change here; it stays the Step 8b follow-up task and will use the batch path's directory-preserving rule.
  2. *Unused `splice_live_ledgers` / `foreign_live_lines`* (follow-up, confirmed): both were added by this task, and a repository search finds no caller (tests included). Removed; the splice contract moved into `_splice_parts`'s docstring.
  - Verification: `test_update_ledger_lock.sh` 272/272, fold tests, and the 456 python tests importing `plan_paths` pass.
- **Files affected:** `.aitask-scripts/lib/plan_paths.py`
- **Concern resolutions:** no documentation change (internal helpers).

### Change Request 5 (2026-12-22 10:05)
- **Requested by user:** the interactive child rename concern, raised for the third round in a row.
- **Changes made:**
  1. *Interactive child rename moved a child to the top-level task directory* (pre-existing, confirmed):
     - fixed in this task rather than deferred, because the save path is the one this task restructured and the fix is one line;
     - `interactive_save_locked` now builds the new path from `dirname "$file_path"`, as the batch rename does;
     - test 9k renames child `t70_1` in a session; the file stays in `aitasks/t70/`, nothing lands at the top level, and a later `--batch 70_1` update finds and writes it;
     - mutation m12 (the old `$TASK_DIR` path) fails 9k ×4.
     - The Step 8b follow-up for this defect is dropped.
  2. *Stress group robustness* (found while verifying): `11 note: every writer exited 0` failed once under parallel load.
     - The failing writer was `ait note`, with `NOTE_APPENDED_UNCOMMITTED:…|git-commit-failed`: three notes committing the same file to one repository meet git's index lock after their ledger lock is released.
     - The record is on disk; this is the note writer's documented outcome, and the note writer is unchanged by this task.
     - The group now keeps every writer's output, prints it on failure, and accepts exactly that note outcome; every update and gate writer must still exit 0.
     - Reproduced in 4 of 8 runs at 8× concurrency; all 8 pass with the change.
- **Files affected:** `.aitask-scripts/aitask_update.sh`, `tests/test_update_ledger_lock.sh`
- **Concern resolutions:** no documentation change (the page does not describe where a renamed file is placed).

### Change Request 6 (2026-12-22 11:00)
- **Requested by user:** a committed rename leaves both filenames in the committed tree (blocking).
- **Changes made:**
  1. *The rename's scoped commit named only the new path* (confirmed; pre-existing in both the interactive and batch paths):
     - `mv` deletes the old file from the worktree only, so `commit -o -- <new>` added the new file and kept the old one; a fresh checkout held two files for one id and failed with "Multiple task files found";
     - new `renamed_from_tracked <old>`: true when the old path is gone from the worktree and the index still tracks it;
     - both commit sites then add the old path to the scoped commit's paths, so `task_git_commit_scoped` stages and commits the deletion; its staging and no-change guards are unchanged;
     - an old path the index never tracked is left out, because `git add` would refuse it.
  2. Test group 12:
     - drives the interactive menu (an `fzf` shim answering from a queue; stdin answers the name and commit prompts) and commits a child rename;
     - a batch `--name --commit` child rename;
     - a rename of a never-committed task;
     - each asserts the committed tree holds one file per id; for (a) and (b) an update in a fresh clone also finds the task.
  - Verification: mutation m13 (no old path) fails 12a ×3 and 12b ×2; m14 (old path added even when untracked) fails 12c ×2.
- **Files affected:** `.aitask-scripts/aitask_update.sh`, `tests/test_update_ledger_lock.sh`
- **Concern resolutions:** no documentation change (the page's `--name` row, "Rename task (changes filename)", stays accurate).

### Change Request 7 (2026-12-22 11:40)
- **Requested by user:** an already-staged deletion of the old path was read as "never tracked" (blocking).
- **Changes made:**
  1. *The tracked check read only the index* (confirmed):
     - once somebody staged the rename (both paths, or only the deletion) while the commit prompt was open, the index no longer held the old path, so it was left out of the commit, HEAD kept it, and a fresh clone found two files;
     - `renamed_from_tracked` is replaced by `update_commit_scoped <msg> <old> <paths…>`, used by both commit sites;
     - the old path is included when HEAD **or** the index has it;
     - `git add` cannot name a path in neither the worktree nor the index, so the existing paths are staged first (with `assert_data_worktree_clean`) and the commit runs `task_git_commit_scoped --no-stage` over all of them, old path included;
     - probed in a scratch repo first: `commit -o -- <new> <old>` records the removal whether the deletion was unstaged, staged with the new path, or staged alone, and an unrelated staged change stays staged;
     - a draft that git never tracked keeps the normal staged commit without its old path.
  2. Tests 12d and 12e:
     - the interactive menu renames a committed child;
     - while its commit prompt is open, a stdin producer stages both paths (d) or only the deletion (e), plus an unrelated change;
     - assertions: one file per id in the committed tree; nothing of the rename left staged or unstaged; the unrelated change still staged and not in the commit; a fresh clone finds the task.
  - Verification: mutation m15 (index-only check) fails 12d ×3 and 12e ×3; m16 (old path included even when untracked) fails 12c ×2.
- **Files affected:** `.aitask-scripts/aitask_update.sh`, `tests/test_update_ledger_lock.sh`
- **Concern resolutions:** no documentation change.

### Change Request 8 (2026-12-22 12:10)
- **Requested by user:** tests 12d/12e did not notice a failed setup in their stdin producer (follow-up; fixed here, own new test).
- **Changes made:**
  - The producer runs inside the pipe, so its failures were lost, and a failed `git add` turned the case into an ordinary unstaged rename that still passed.
  - It now records each step (the rename appeared; staging succeeded; the index then holds the deletion, plus the addition for (d), listed with `--no-renames`) and answers "n" to the commit prompt unless every step held.
  - The test asserts the exact record and that the session printed `Committed:`.
  - Verification:
    - with both staging commands forced to fail, group 12 fails 8 assertions, including both setup records (before this change it passed);
    - m15 still fails 12d/12e ×7;
    - the whole file passes 305/305.
- **Files affected:** `tests/test_update_ledger_lock.sh`
- **Concern resolutions:** no documentation change.


## Final Implementation Notes
- **Actual work done:**
  - `lib/ledger_block.sh`: `ait_ledger_task_key` (strip one leading `t`, then `/`→`_`) and an owned lock set (`ait_ledger_lock_set_acquire`, released in reverse order by `ait_ledger_lock_release`). Single-lock callers are unchanged. The header documents the lock order (note → gate; child → parent) and the ownership rule.
  - `lib/active_gates.sh` (new): `ait_active_profile_stamp`, `ait_active_compute`, `ait_active_tuple_present`, `ait_active_tuple_matches`, moved out of `aitask_gate.sh`.
  - `aitask_gate.sh`: its three single-lock sites use `ait_ledger_task_key`. `cmd_materialize_active` takes no lock; it delegates to `aitask_update.sh --batch <id> --materialize-active <profile>` and maps the one result line to its unchanged stdout and messages. It never calls `--clear-active-gates`.
  - `aitask_update.sh`:
    - batch and interactive saves hold the task's note and gate locks for the whole read-modify-write, and extend the set to the parent before a parent rewrite;
    - `--description` / `--desc-file` splice the on-disk `## Inbox` / `## Gate Runs` back in;
    - new flags `--replace-ledgers` and `--materialize-active`;
    - the interactive save re-reads under the lock and merges three ways, refusing a conflict and keeping the edited description in a recovery file;
    - new `AIT_UPDATE_TEST_PAUSE_DIR` test seam, and a source guard.
    - After review (Change Request 1):
      - the editor is given only the editable part;
      - ledger-section text the file does not hold is refused, not dropped;
      - `--materialize-file` carries gate.sh's resolved target;
      - the parent pair is decided by `child_completion_due`, and an unlocked parent is never rewritten;
      - every unsuccessful interactive save names its recovery copy (explicit-status EXIT trap);
      - `--replace-ledgers` refuses an empty description;
      - every batch write refuses a file that vanished before the lock.
    - After review (Change Requests 2–5):
      - the description editor is given the declared text only; the save puts back the file's own `## Folded History` and live ledgers (`compose_edit`);
      - the batch parent lookup and its integration preflight run under the parent's lock, and only for a native child completion;
      - both ledger temp-file writes are checked; each ledger write starts python once (`batch` / `compose` ops);
      - the description writer uses `printf`, so a description of `-n`, `-e` or `-E` is text;
      - the interactive rename keeps a child in its parent's directory, as the batch rename does (pre-existing defect, fixed here).
      - a committed rename, interactive or batch, also commits the removal of the old path when HEAD or the index tracks it, including a deletion somebody already staged (`update_commit_scoped`: stage the existing paths, then a `--no-stage` scoped commit over all of them), so a fresh checkout holds one file per id (pre-existing defect, fixed here).
  - `aitask_gate.sh` also lost the unused `cmd_compute_active` wrapper.
  - `lib/plan_paths.py`: `split_live_ledgers`, `nonlive_equal`, `editable_part`, `batch_splice`, `compose_edit`, all built on one shared partition (`_framework_picks`). `nonlive_equal` compares declared text exactly, except for the blank lines beside a cut-out ledger and at the ends (`_canonical_declared`), so another writer's blank-line edit is a conflict, not a ledger append.
  - Docs: `website/content/docs/commands/task-management.md`.
  - Tests:
    - new `tests/test_update_ledger_lock.sh`;
    - updated `test_gate_lock_characterization.sh` (8a), `test_integration_fields_roundtrip.sh`, `test_followup_kind_roundtrip.sh` and `test_atomic_task_file_writes.sh`;
    - `tests/lib/test_scaffold.sh` copies the `plan_paths` closure.
- **Deviations from plan:**
  - `lib/active_gates.sh` is sourced lazily, only where used, instead of at startup, so scaffolds that copy `aitask_update.sh` without it keep working.
  - The materialize result channel is a fixed fd 4 (`exec 4>&1 1>&2`), not `{res_fd}`, for bash 3.2.
  - The Test 4e shim tags invocations with an env var (`ULL_SHIM_TAG`) instead of filtering by PPID.
  - The scaffold gained the `plan_paths` closure (`test_auto_merge_file_ref.sh` needed it).
  - `test_atomic_task_file_writes.sh` was adjusted because the update now fails closed when no lock base is usable (see Key decisions).
  - The splice fast path uses fold's conservative substring test. A line-anchored grep was tried first and dropped in review: python's `splitlines()` and `\s` see record forms (U+2028, U+00A0) that no anchored shell pattern does.
  - The materialize writer takes the caller's resolved file (`--materialize-file`) rather than re-resolving the id. A target this script would not resolve itself gets its tuple only.
- **Issues encountered:**
  - Structural greps in two roundtrip tests referenced the moved interactive save code; they now read `interactive_save_locked`.
  - The 9e interactive test tripped `set -u` on the pre-existing unset `$parent_num` (upstream defect below); the sourced session runs `set +u`.
- **Key decisions:**
  - Ledgers are append-only, so ledger-section lines in a supplied description that the file does not hold are new text, never a stale copy. They are refused rather than spliced away.
  - The parent's locks are decided from the child id and the resulting status alone, so the later parent lookup always runs under them.
  - Every lock is owned by the process that writes under it; there is no lock handover from `aitask_gate.sh` to its child.
  - An update that cannot take its locks, including when no lock base directory is usable, refuses and writes nothing. It never rewrites unlocked.
  - The stale-tuple clear after a failed materialization runs only inside the writer's own transaction.
- **Verification:**
  - Pre-phase baseline: all 23 suites rc=0 on the clean tree; after the change all 23 rc=0.
  - 143-test shell sweep: everything passed except `test_task_workflow_reentry_drift.sh` (2 `pa-*` assertions), which fails identically on HEAD's tree and reads only skill files.
  - `tests/test_update_ledger_lock.sh`: all assertions pass.
  - Mutation checks after review (one per fix, each run in a scratch copy): m1 fails 7f ×2; m2 fails 7g and 9g; m3 fails 4g ×4; m4 fails 5c and 5d; m5 fails 9c, 9e, 9g and 9h; m6 fails 7h ×3; m7 fails 7i ×3; m8 fails 4g ×2 and 5e; m9 fails 9i ×2; m10 fails 7j ×3; m11 fails 9j ×4; m12 fails 9k ×4; m13 fails 12a ×3 and 12b ×2; m14 fails 12c ×2; m15 fails 12d/12e ×7 (with their setup records asserted); m16 fails 12c ×2. Forcing the 12d/12e producer's staging to fail fails 8 assertions, its setup records included.
  - Stress group 11: under 8× parallel load, a note writer sometimes reports `NOTE_APPENDED_UNCOMMITTED:…|git-commit-failed` (three notes committing one file meet git's index lock after their ledger lock is released). The record is on disk and the note writer is unchanged; the group accepts exactly that outcome and requires every update and gate writer to exit 0.
  - Python suite: PASSED (runner=pytest) after Change Request 2. After Change Request 3 it reported one failure, `test_sitrep_tui_actions.py::RestoreTests::test_restore_recovers_a_damaged_store` (a dialog's Close button not found at mount), which passed twice run alone and touches no file of this task. After Change Request 4 the 456 python tests importing `plan_paths` pass.
  - shellcheck: no new warnings.
  - `check_links.py --build`: PASSED.
- **Pre-fix control** (HEAD's scripts + only the pause seam, groups 6, 7, 8):

  | group | assertion | pre-fix | with fix | class |
  |---|---|---|---|---|
  | 6a–6d | record has not landed while paused | fail | pass | discriminating |
  | 6a–6d | note / gate record is kept | fail | pass | discriminating |
  | 7a/7b | stale-snapshot description keeps note and gate | fail | pass | discriminating |
  | 8 | delayed-stdin producer keeps note / gate | fail | pass | discriminating |
  | 6–8 | other assertions (exit status, field written) | pass | pass | non-discriminating |
  | 1–5, 7 parity, 9–11 | new API / structure | n/a | pass | not applicable pre-fix |

- **Lock hold window** (acquire → release, instrumented scratch copy; ~6 s writer retry budget):

  | operation | hold time |
  |---|---|
  | plain `--priority` | 122 / 152 / 135 ms |
  | `--desc-file` over a ledger-bearing body | 205 / 169 / 188 ms |
  | child `--status Done` (extended set) | 279 ms |
  | `--materialize-active` | 212 / 226 / 220 ms |
  | interactive save | 146 ms |

- **Documentation review:** `website/content/docs/commands/task-management.md`: level=ok, prose=ok, reader=not-run(not-beginner), claims=ok (basis `aitask_update.sh`, `lib/ledger_block.sh`, `lib/plan_paths.py`). The review tightened the conflict sentence ("changed on disk to a different value") and added a "Key features" bullet for the busy-task refusal. Re-reviewed after Change Request 2 (the editor also hides folded history; the `--replace-ledgers` row says "as given" and that a `--desc-file` input loses its trailing blank lines), and the claims re-checked after each later code change. No unresolved findings. `aidocs/framework/file_claims.md` was excluded from scope by the user (another session's work).
- **Upstream defects identified:**
  - `.aitask-scripts/lib/ledger_block.sh:286` / `.aitask-scripts/lib/gate_ledger.py:2478` — the note append (`note_<id>` lock) and gate append (`gate_<id>` lock) writers each replace the whole task file under independent locks, so a concurrent note and gate append can lose one another's record
  - `.aitask-scripts/aitask_update.sh:1556-1558` — `handle_child_task_completion` prints `$parent_num`, which is unset in that function, so the messages read "Updated parent t - remaining children…" (and abort under `set -u`)
  - `.aitask-scripts/aitask_create.sh:686`, `:832`, `:2353` — the description is written with `echo "$description"`, so a description of `-n`, `-e` or `-E` is taken as an echo option and written empty (the same defect this task fixed in `aitask_update.sh`)
