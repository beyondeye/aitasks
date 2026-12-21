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
