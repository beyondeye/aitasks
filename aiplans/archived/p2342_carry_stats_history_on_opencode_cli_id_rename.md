---
Task: t2342_carry_stats_history_on_opencode_cli_id_rename.md
Base branch: main
Output branch: main
---

# t2342 — Carry aitask-stats history across the OpenCode cli_id-keyed rename

## Context

`aitask_opencode_models.sh:merge_with_existing` renames a registry row when it
matches a discovered model by `cli_id` under a different name (`legacy_foo_bar` /
`opencode/foo-bar` → `opencode_foo_bar`). The row's inline fields move with it.
The usage/verification history on the `aitask-stats` orphan branch stays keyed
`models.legacy_foo_bar` (`lib/model_stats_store.py`), so readers lose it and the
old entry is orphaned.

Second defect: `tests/test_opencode_models_merge.sh` and
`tests/test_opencode_models_reserved.sh` call `run_refresh` without pinning
`TASK_DIR`. An inherited value makes them write a real registry.

### Design (revised after two review rounds)

The rename is two separate writes, the stats move first and the registry rename
second. They are never made atomic. Every interrupted state is recoverable by
re-running the refresh, and each state's recovery is documented.

1. **An identity-bound forwarding record is always committed.** Every requested
   rename writes `"renamed": {"<old>": {"to": "<new>", "cli_id": "<cli_id>"}}`
   into `<agent>.json` in one leased commit. That includes a rename with **zero
   counters to move**: a writer that validated `old` before the registry swap
   must still land under `new`, even for the model's first count. Counter writes
   resolve their target through the record **inside the store's leased-write
   render callback**, so every retry re-resolves on the re-read tip. Routing
   follows a record only when the writer's `cli_id` matches. A different model
   that later takes the old name is never captured.
2. **Ownership must be proven on both sides of the move.** The only evidence
   the store has is what readers currently attribute to this model. Readers key
   on the registry name, and this refresh's registry row ties `old` to `cli_id`.
   - **Source, first move (no record yet):** the history under `old` is what
     readers show for this row today, so it moves.
   - **Source after the record exists:** a later `models[old]` (recreated) has no
     owner evidence. A different model may have taken the name and written
     there, unrouted, because its cli_id differs. A stale checkout retrying the
     rename must therefore not merge it. Stop, unless the operator explicitly
     passes `--adopt-source` (an older-framework writer of this model recreated
     it).
   - **Destination:** history already under `new` is merged only when this
     rename's own record `{to: new, cli_id}` already exists. Otherwise stop,
     unless the operator passes `--adopt-destination`. The stop applies even
     when `old` has no history, because the registry rename alone would make
     readers show foreign history as this model's.

   Every stop happens **before either store changes**. There is no set-aside
   option: a set-aside name cannot be reserved safely against live registry rows
   and forwarding targets inside this task. A foreign destination therefore
   stays refused until it is resolved by hand (see Docs, and the proposed
   follow-up).
3. **Bounded publication.** With an origin configured, the registry is renamed
   only once the record is on origin. A move held locally (`HELD_LOCAL`), or an
   already-recorded move whose base is not on origin, gives `RENAME_HELD` with
   publishing instructions. The record is what lets a retry tell "already moved"
   apart from "never existed".
4. **Self-healing re-run.** If the record is on origin but the registry edit
   failed or was discarded, the next refresh sees `RENAME_DONE`. Nothing is
   committed and nothing is counted twice.
5. **Honest totals.** A routed write's reported total includes the legacy
   counters of the registry row that matches the identity, under whichever name
   that row still has. If that row cannot be established, the total is reported as
   `unknown`.

## Steps

### 1. Store: record, move, routing (`.aitask-scripts/lib/model_stats_store.py`)

- Layout docstring: document the optional top-level `renamed` map in
  `<agent>.json`. It stays schema 1; older readers read only `models`. Step 8
  covers the limits for older writers.
- `resolve_model(blob, model, cli_id) -> str`: follows `renamed[model]` while the
  record's `cli_id == cli_id`, with a hop guard of `len(renamed) + 1`, after which
  it raises `StatsError("rename_cycle")`. An empty or `None` `cli_id` never
  routes. A malformed map or record raises `StatsError("malformed_renamed")`.
- `bump_usage(..., *, cli_id=None)` / `record_verified(..., *, cli_id=None)`
  resolve the model through `resolve_model` first and return `(new_blob, value,
  target)`. Callers are updated. Without a map the output is byte-identical,
  which the parity goldens pin.
- `move_model(blob, old, new, cli_id, *, adopt_source=False,
  adopt_destination=False) -> (new_blob, outcome)`, pure, input not mutated. Let
  `r = renamed.get(old)` and `ours = (r == {to: new, cli_id})`:
  1. `r` exists and is not `ours` → `StatsError("rename_conflict:<old>-><r.to>")`.
  2. `ours` and `old` in `models` (a source recreated after the record): without
     `adopt_source` → `StatsError("source_owner_unproven:<old>")`.
  3. Not `ours` and `new` in `models` (destination history of unknown
     ownership): without `adopt_destination` →
     `StatsError("destination_owner_unproven:<new>")`.
  4. `old` in `models` → move into `new` (`absorb_models({new: src}, {new: dst})[new]`
     when `dst` exists). The entry takes `old`'s position when `new` is absent.
     Outcome `moved` or `merged`.
  5. `old` absent → outcome `done` when `ours`, else `recorded`.
  6. Unless the outcome is `done`, write `renamed[old] = {to: new, cli_id}`,
     repoint every `{to: old, cli_id}` record to `new`, and drop `renamed[new]` only
     when its `cli_id == cli_id` (a rename back).
- `effective_total(..., *, routed_from=None, cli_id=None)`: when the agent is
  unmarked and the write was routed (`routed_from` set), the legacy counters for
  the target come from the **unique** registry row whose `cli_id == cli_id`,
  whatever its name. No matching row, or more than one →
  `TotalUnavailable("identity_unresolved")`, reported as `unknown`. A new
  `_read_legacy_rows` reads the raw rows and keeps the strict-read semantics.
  Unrouted writes keep today's lookup by name.

### 2. Store callers keep the map and route

- CLI `_write`: the render calls the store functions with `cli_id=args.cli_id`
  and records the target. `effective_total` is called for the target, passing
  `routed_from` / `cli_id`. The `UPDATED:<A>/<requested model>:…` echo is
  unchanged, because the bridge's echo check expects it.
- Migration absorb (`lib/model_stats_migrate.py:_absorb` render): keep every
  top-level key of the base blob (it rebuilds `{"schema", "models"}` today, which
  would drop `renamed`). Route each legacy row's counters through
  `resolve_model(base_blob, row name, row cli_id)`, taking `cli_id`s from the same
  `S1^` registry blob. Without a map the output is unchanged.

### 3. CLI (`.aitask-scripts/aitask_model_stats.py`)

- `bump-usage` / `record-verified` take an optional `--cli-id` (non-empty, no
  control characters).
- New verb `rename-model --agent A --from OLD --to NEW --cli-id C
  [--adopt-source] [--adopt-destination] [--root R]`. `OLD` / `NEW` must match
  `MODEL_RE` and differ. The adopt flags are explicit operator assertions, and
  only the refusal text names them.
  - `mss.write(root, render, message="ait: Move <A> stats <OLD> -> <NEW>")`. The
    render uses the `(changes, value)` contract on every path:
    `({agent_path: render_blob(blob)}, outcome)` for `moved` / `merged` /
    `recorded`, and `(None, "done")` for `done`. `move_model` errors raise inside
    the render, so nothing is committed or pushed.
  - With origin configured, and either `res.local_ref` starting with
    `HELD_LOCAL:` or the outcome being `done`, call `mss.publish(root)` without a
    gate. It is idempotent. A `StatsError` reason starting with
    `unvalidated_markers:` → `RENAME_HELD:<A>/<OLD>-><NEW>|<reason>`, exit 0.
    Other errors → `STATS_ERROR` / `STATS_DIVERGED`, exit 1.
  - Otherwise `RENAMED:<A>/<OLD>-><NEW>|<moved|merged|recorded>`, or
    `RENAME_DONE:<A>/<OLD>-><NEW>|already_recorded`.
  - `source_owner_unproven` / `destination_owner_unproven` / `rename_conflict` →
    `STATS_ERROR:<reason>`, exit 1.
- Update the docstring and the `a verb is required` list.

### 4. Writers pass the row's cli_id

`aitask_usage_update.sh` and `aitask_verified_update.sh` already read the
registry row to validate the name. Each extracts its `cli_id` and passes
`--cli-id` through `model_stats_write`, which forwards pairs generically; its echo
check is unchanged. An empty cli_id is not passed, so that write is not routed.

### 5. Refresh script (`.aitask-scripts/aitask_opencode_models.sh`)

- Source `lib/python_resolve.sh` at the top, at column 0.
- **One guarded snapshot drives every preflight decision.** Right after discovery,
  copy the live registry once into `REG_SNAPSHOT` (`mktemp` under `$TMPDIR`,
  removed by an EXIT trap; empty path when there is no registry yet). Writers
  replace the file by rename, so the copy is one consistent version.
  `reserved_guard_message`, `collision_guard_message`, the pre-write
  `merge_with_existing` (counts and dry-run) and `history_renames` all read
  `REG_SNAPSHOT`, never `$METADATA_FILE`. The rename tuples therefore come from
  exactly the rows the guards checked.
- **Identity check before every move.** Immediately before **each**
  `rename-model` call, `cmp -s "$REG_SNAPSHOT" "$METADATA_FILE"`, or test that the
  file is still absent when there was none. A mismatch → `die` "…changed during
  the refresh; the remaining history moves were not made", with the
  earlier-rows sentence: either "no history was moved", or the list of rows
  already recorded. A stale tuple therefore never drives a move.

  Test seam `AIT_OPENCODE_BEFORE_MOVE_HOOK` runs immediately before each check,
  with `AIT_OPENCODE_MOVE_INDEX` (1-based) exported. It mirrors
  `AIT_CAS_BEFORE_SWAP_HOOK`: `bash "$hook" >&2`, and a non-zero exit dies.
- **Final check at the swap (`render_refresh`, on every CAS snapshot), on top of
  both guards.** With `R_final = history_renames "$1"`:
  - every tuple in `R_final` must be in `MOVED_RENAMES` (no unhandled rename);
  - every tuple `(old, new, C)` in `MOVED_RENAMES` must be either still in
    `R_final` unchanged, or **completed concurrently**: the snapshot has a row
    `new` with `cli_id == C`, and no row carries `C` under another name. Anything
    else fails. That covers the tuple disappearing because `old` now has another
    cli_id, `C` now sits under a third name, or `new` belongs to another cli_id.
    `GUARD_MSG` then names the tuple, says its history was already recorded under
    `new` for `C`, says the registry was not swapped, and asks for a re-run; the
    next run's preflight sees the new state.

  With `STATS_STORE=none` both rules are skipped (there is no store).
- **The owning project for recovery commands.** `owning_project_root` resolves the
  project root of the registry from `METADATA_DIR`. Common dirs are compared as
  absolute physical paths through `abs_common_dir <dir>`, which is `(cd "<dir>" &&
  cd "$(git rev-parse --git-common-dir)" && pwd -P)`. Git prints a common dir
  relative to the directory it ran in (`.git` at a repository's top level, but an
  absolute path from a linked worktree), so the result is resolved inside that
  same directory, never against the caller's cwd. This works on any git version;
  `--path-format=absolute` needs git ≥ 2.31. Any failure → empty, which rejects
  the candidate. The reference is `REG_COMMON = abs_common_dir "$METADATA_DIR"`,
  the clone whose stats branch `rename-model --root "$METADATA_DIR"` operates on.
  A candidate is accepted **only** when it holds an executable `ait` **and**
  `abs_common_dir <candidate> == REG_COMMON` (both non-empty):
  1. the lexical (`pwd -L`) grandparent of the absolute `METADATA_DIR` (the normal
     layout, including the `.aitask-data` linked worktree);
  2. otherwise the parent directory of `REG_COMMON` (a registry reached through a
     symlink into a separate clone resolves to that clone);
  3. otherwise empty, and the messages then name the registry file and say "run
     it from the project that owns this registry".

  `TASK_DIR` that points at another repository therefore yields that
  repository's root, not the caller's cwd.
- `history_renames <registry_file>` prints `old<TAB>new<TAB>cli_id` for every
  discovered model whose derived name is not in the registry while a registry row
  holds its `cli_id` under another name. The registry goes in through
  `--slurpfile`.
- `move_stats_history` runs after both guards and after the `--dry-run` exit,
  before `ait_cas_rewrite`. It sets `STATS_STORE` and `MOVED_RENAMES`:
  - no renames → return;
  - `$METADATA_DIR` not inside a git work tree → `STATS_STORE=none` plus an `info`
    line; return;
  - no Python → `die`;
  - for each rename, run `rename-model --agent=opencode --from=… --to=… --cli-id=…
    --root="$METADATA_DIR"`:
    - `RENAMED:` / `RENAME_DONE:` → append to `MOVED_RENAMES` and print an `info`
      line;
    - `RENAME_HELD:` → `die` with the publish instructions. It names the owning
      project and gives a shell-safe `cd <owning root> && ./ait setup` (built with
      `printf %q`), then "re-run this refresh with the same TASK_DIR". The
      registry is not renamed;
    - `STATS_ERROR:destination_owner_unproven:<new>` /
      `STATS_ERROR:source_owner_unproven:<old>` → `die` with the refusal text below;
    - anything else → `die` naming the row and the line, with the same "earlier
      rows" sentence.
  - **Refusal text.** It is built by one helper, `rename_refusal_message`, which
    states:
    - that the registry was not written, and that this row's stats were not
      changed;
    - **which earlier rows of this refresh were already recorded**, read from
      `MOVED_RENAMES`: "Already recorded in this run (kept; the re-run finishes
      them): a -> b, …", or "No earlier row of this run changed the stats
      branch.";
    - for `destination_owner_unproven`: "<new> already has aitask-stats history
      that cannot be attributed to <cli_id>." If that history is this model's,
      adopt it with the printed command. If it belongs to a removed model, it
      must be resolved by hand first (`model_stats_store.md`, "Renames"); the
      refresh stays refused until then;
    - for `source_owner_unproven`: "<old> was renamed to <new> earlier, and
      history recorded under <old> since then cannot be attributed to
      <cli_id>." First sync the owning project (shell-safe `cd <owning root> && ./ait sync`, the
      same `printf %q` construction): if its registry was stale, the
      rename disappears after the sync. If the refresh still refuses and the
      history is this model's (written by an older framework version), adopt it
      with the printed command.
  - **The printed command** is shell-safe and uses the same explicit root as the
    automatic move. It is assembled with `printf '%q '` over the argv: the
    resolved Python, the absolute CLI path (`$SCRIPT_DIR/aitask_model_stats.py`),
    `rename-model --agent opencode --from <old> --to <new> --cli-id <cli_id>
    <--adopt-source|--adopt-destination> --root <absolute METADATA_DIR>`. It never
    relies on the cwd, so a `TASK_DIR` that names a registry in another repository
    still targets that repository's stats branch.
- `render_refresh`: recompute `history_renames "$1"` on the CAS snapshot. With
  `STATS_STORE=none`, accept every rename (the non-git fallback has no store).
  Otherwise any rename missing from `MOVED_RENAMES` sets `GUARD_MSG` and returns 1.
- After a swap with at least one rename: "commit $METADATA_FILE. If this registry
  change is discarded, re-run the refresh to finish the rename."
- `--dry-run` adds `[RENAME] <old> -> <new>` lines, noting that destination
  ownership is checked on the real run.
- Update the comment above the row-identity guard.

### 6. Test isolation fix (the task's second defect)

In `tests/test_opencode_models_merge.sh` and `tests/test_opencode_models_reserved.sh`:
pin `TASK_DIR=aitasks` in `run_refresh`, and add the outside-sentinel registry plus
its byte-identical check from `test_opencode_models_collision.sh`. All three
`test_opencode_models_*` fixtures copy `lib/python_resolve.sh`. T2 / T6b are
unchanged; they exercise the `STATS_STORE=none` path.

### 7. Tests

**`tests/test_model_stats_store.py`**
- `TestMoveModel` (pure):
  - `recorded`: zero counters; only the record changes, and `models` has no
    `old` / `new` entry;
  - `moved` keeps the position;
  - `destination_owner_unproven`, with input unchanged; with
    `adopt_destination` → `merged`;
  - **two-identity regression** (replaces the auto-merge case): record
    `old→{new, C}`, then a cli-Y writer writes `models[old]` unrouted. `move(old,
    new, C)` → `source_owner_unproven`, input unchanged, and Y's counters never
    reach `new`. With `adopt_source` → `merged`;
  - `done`; both `rename_conflict` cases; chain compression; a rename back keeps
    another cli's record; input not mutated.
- `TestRouting` (pure): matching cli_id routes; a mismatched or absent one does
  not; parity holds without a map; `malformed_renamed`; `rename_cycle`.
- **Paused-writer tests:** a writer for `old` with `cli_id` C is paused at
  `after_pin` (remote, where the move runs from a second clone) or at
  `after_render` (no remote, same repo). The rename lands, the writer's lease or
  CAS loses, and its retry routes. Variants:
  - (a) `old` had history: `new` = moved + 1;
  - (b) **first write, no prior history**: the rename was a record-only commit,
    and `new` = 1.

  Each variant asserts no `old` key and the record present (exactly once).
- **Routed totals:** no marker; the registry row `old` (cli C) still carries
  legacy usagestats with 2 runs this month; the branch has the `old→new` record.
  `bump-usage --model old --cli-id C` → `UPDATED:…:3`. With no matching row, or
  two matching rows, → `UPDATED:…:unknown` with the write recorded.
- CLI: `rename-model` lines (`RENAMED …|recorded`, then `RENAME_DONE` on a re-run
  with the stats tip unchanged), the flag exclusivity, usage errors, and
  `RENAME_HELD` (local ref with an unpublished migration marker, an empty bare
  origin added later; origin stays absent).

**`tests/test_model_stats_migrate.py`** — absorb keeps `renamed` and routes a legacy
row whose cli_id matches. Parity cases are unchanged.

**New `tests/test_opencode_models_history.sh`** — a real git repo with a bare
origin, `TASK_DIR` pinned, the outside sentinel, and an `OPENCODE_MODELS_SCRIPT`
override:
- H1: rename with history → registry renamed; history and record under `new` on the local ref and origin.
- H2: **destination-only history of unknown ownership** (`new` has history, `old` none, no record) → exit ≠ 0, the reconciliation text, registry byte-identical, stats tip unchanged on the local ref and origin.
- H2b: H2, then the **printed** adopt command run verbatim (`eval` of the captured line, from a different cwd, to prove it carries the root), then the refresh → the registry is renamed and the history is kept under `new`.
- H2d: two renames in one refresh, where the first row moves and the second is refused → the message lists the first row as already recorded; the registry is byte-identical; the first row's record is on origin; a re-run after adopting finishes both.
- H12 (**two identities**): after H1, a cli-Y write `bump-usage --model <old> --cli-id <Y>` lands under `old`, unrouted. Restore the pre-rename registry (a stale checkout) and run the refresh → `source_owner_unproven`; both stores unchanged; Y's runs are still under `old` and not in `new`.
- H3: **no history** → one record-only commit; `export` shows no `old` / `new` counter entry. A re-run with the registry restored gives `RENAME_DONE` and **no extra commit** (origin tip unchanged).
- H4: move fails (origin unreachable) → exit ≠ 0, registry byte-identical.
- H5: the registry edit is discarded after H1 → re-run → `RENAME_DONE`, registry renamed, runs not doubled.
- H6: `--dry-run` → a `[RENAME]` line, nothing written.
- H7: no rename pending → no stats commit.
- H8: a concurrent rename at the CAS swap → refused.
- H10: a late `bump-usage --model <old> --cli-id <id>` after the move → lands under `new`.
- H11: `RENAME_HELD` → exit ≠ 0, registry unchanged, message names `./ait setup` in the owning project.
- H13 (**unchecked conflicting row**): `AIT_OPENCODE_BEFORE_MOVE_HOOK` (index 1) rewrites the live registry after the snapshot. It adds a second `legacy_foo_bar` row with another cli_id, and turns `opencode_baz` into `legacy_baz`, which would be a new, unguarded rename. Expect exit ≠ 0 with "before any history was moved"; the `aitask-stats` tip is unchanged on the local ref and origin (no commit at all); no record for `legacy_baz` or `legacy_foo_bar`; and the registry holds only the hook's bytes (the script wrote nothing).
- H15 (**edit between two moves**): two renames, `legacy_a → opencode_a` (cli A) and `legacy_b → opencode_b` (cli B), each with history. The hook at index 2 reassigns the `legacy_b` row to cli D, as a sync would. Expect exit ≠ 0, a message listing `legacy_a -> opencode_a` as already recorded, and no record for `legacy_b`. `legacy_b`'s history stays under `legacy_b` on the local ref and on origin; the registry holds only the hook's bytes.
- H16 (**moved tuple changes identity at the swap**): one rename. `AIT_CAS_BEFORE_SWAP_HOOK` rewrites the registry so that `old` now carries another cli_id. The CAS re-merges, and the final check refuses: the registry is not swapped, and the message names the tuple as already recorded.
- H17 (**concurrent completion accepted**): one rename. `AIT_CAS_BEFORE_SWAP_HOOK` itself renames the row `old → new` with the same cli_id, as a concurrent refresh would. The final check accepts, exit 0, `new` is in the registry once, and history is not doubled.
- H14 (**cross-repository recovery**): the caller's cwd is project A, and `TASK_DIR` selects project B's registry. Both fixtures carry a stub executable `ait`, and B has its own origin. (a) `RENAME_HELD` in B: the message's command is `cd <B root> && ./ait setup`, never A's root; A's stats ref is untouched. (b) `source_owner_unproven` in B: the message's command is `cd <B root> && ./ait sync`, and the printed adopt command carries `--root <B metadata dir>`. Running it from A changes B's `aitask-stats` tip and leaves A's unchanged. (c) **Symlink into a separate clone:** A's `aitasks` is a symlink into clone B's `.aitask-data/aitasks`, with the default `TASK_DIR`. The lexical candidate A holds `ait`, but its common dir differs, so it is rejected; the commands name B's root, which matches the store `rename-model` touched. (d) **Normal linked worktree** (the H9 layout): the lexical candidate is accepted, and the commands name the project root, not `.aitask-data`. Every H14 variant runs the refresh **from project A's directory**, so a common dir resolved against the cwd instead of the directory that produced it would pick the wrong root, or reject the right one, and fail the test. A unit-style check also calls `abs_common_dir` on B's top level (relative `.git` output) from A's cwd and expects B's physical `.git` path.
- Negative control: H1 against the pre-fix script leaves the history under `old`.

**Writers:** `tests/test_usage_update.sh` / `tests/test_verified_update.sh` gain one
case each: `--cli-id` reaches the CLI and a routed write lands on the target.

### 8. Docs

(Step 8b: offer a follow-up task for a safe set-aside of foreign destination history — the name must be reserved against live registry rows of every checkout's registry and against incoming forwarding targets.)


- `aidocs/framework/model_stats_store.md`, new "Renames" section:
  - the record and its cli_id-gated routing;
  - records being written even with zero counters;
  - the ownership rules: source evidence is the current registry attribution
    before the record and none after it; destination evidence is this rename's
    record; the two adopt flags are explicit assertions; a foreign destination is
    resolved by hand;
  - the stats-first order;
  - an interrupted-state table:
    - move failed → re-run;
    - `RENAME_HELD` → `./ait setup` in the project that owns the registry (the
      message names it), then re-run with the same `TASK_DIR`;
    - destination or source refused → adopt with the printed command when the
      history is this model's, else resolve by hand; then re-run;
    - record on origin, registry edit failed or discarded → re-run from any checkout;
    - registry renamed but uncommitted → commit it;
  - routed totals, including `unknown`;
  - the mixed-version limit (an older framework neither routes nor keeps the map;
    a recreated `old` is refused as `source_owner_unproven`, and the operator who
    knows it is this model's recovers with `rename-model … --adopt-source`).

  Also add `rename-model` and `--cli-id` to the verb list and the tests table.
- `website/content/docs/installation/updating-model-lists.md`, "OpenCode-only quick
  path": a renamed model's history moves with it. If the refresh stops (stats to
  publish, or history already under the new name), follow its message, re-run,
  then commit the registry.

### Post-phase (risk mitigations)

1. [fixture_copier_sweep] Run `grep -rln 'aitask_opencode_models' tests/ .aitask-scripts/`, then run every test file it lists that executes the script, including `tests/lib/test_scaffold.sh` consumers that reach it. Confirm none fails with `python_resolve.sh: No such file or directory`, and add the lib to any fixture that copies the script without it.
2. [data_branch_layout_case] Add case H9 to `tests/test_opencode_models_history.sh`: put the registry in a `.aitask-data` git worktree (data branch) of the fixture clone and reach it through an `aitasks -> .aitask-data/aitasks` symlink, as in this repository. Seed history under the old name with `bump-usage --root <repo root>`, run the refresh, and assert that `aitask_model_stats.py export --agent opencode --root <repo root>` (the readers' view) shows the runs under the new name and none under the old.

## Verification

```bash
bash tests/test_opencode_models_history.sh
bash tests/test_opencode_models_merge.sh
bash tests/test_opencode_models_reserved.sh
bash tests/test_opencode_models_collision.sh
bash tests/test_usage_update.sh && bash tests/test_verified_update.sh && bash tests/test_verified_update_flags.sh
bash tests/test_model_stats_parity.sh && bash tests/test_stats_writers_leave_task_data.sh
bash tests/run_all_python_tests.sh --test-dir tests   # verdict = last line; covers model_stats_store/migrate/readers golden
shellcheck .aitask-scripts/aitask_opencode_models.sh .aitask-scripts/aitask_usage_update.sh .aitask-scripts/aitask_verified_update.sh tests/test_opencode_models_*.sh
cd website && python3 check_links.py --build
```

## Step 9 (Post-Implementation)

Standard archival through the task workflow's Step 9 (current-branch mode, no merge).

## Risk

### Code-health risk: medium
- The refresh script gains a cross-store write (a pushed `aitask-stats` commit) before the registry swap. A partial run leaves history under the new name while the registry keeps the old one until the next refresh. The order is chosen so a re-run heals this (H5 pins it), but the window exists · severity: medium (bounded by the stats-first order, `RENAME_DONE` / `RENAME_HELD`, and tests H3 / H5 / H11) · → mitigation: none
- The script now sources `python_resolve.sh` at startup, which every fixture that copies the script must also copy. The 3 `test_opencode_models_*` fixtures are updated in this plan, and `tests/lib/test_scaffold.sh` already copies the lib; any other copier would crash · severity: low (residual — addressed by inline post-phase fixture_copier_sweep) · → mitigation: inline post-phase fixture_copier_sweep
- Routing enters the shared counter-write path of every agent, `effective_total`, and the migration absorb render. It does nothing when the map is absent, which the parity goldens and readers golden pin · severity: medium · → mitigation: none (covered by the parity/golden runs in Verification and the routing unit tests)
- Mixed-version checkouts (older framework) neither route nor keep the map in a migration. That is a documented limit: the recreated entry is refused, never merged silently, and `rename-model … --adopt-source` recovers it · severity: low · → mitigation: none
- The preflight now reads one registry snapshot (a temp file plus an EXIT trap) and gains a per-move test seam (`AIT_OPENCODE_BEFORE_MOVE_HOOK`) in production code. The seam follows the existing `AIT_CAS_BEFORE_SWAP_HOOK` precedent, and H13 / H15–H17 pin the snapshot, per-move and final-swap contracts · severity: low · → mitigation: none
- The adopt flags are explicit human assertions the tool cannot verify; misuse merges foreign history · severity: low · → mitigation: none (only the refusal text names them, and it explains when each applies)
- A foreign destination (history under the derived name from a removed model) blocks that model's refresh until resolved by hand, because there is no safe set-aside in this task · severity: low · → mitigation: none (propose a follow-up task for a set-aside that reserves the name against live registry rows and forwarding targets)

### Goal-achievement risk: low
- `--root "$METADATA_DIR"` resolves to the `.aitask-data` worktree in data-branch mode. It shares the clone's refs and `origin`, so it should be the same store the readers use, but no planned test covered that layout · severity: low (residual — addressed by inline post-phase data_branch_layout_case) · → mitigation: inline post-phase data_branch_layout_case

### Planned mitigations
- timing: post-phase | name: fixture_copier_sweep | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — new startup source breaks script-copying fixtures | desc: run every test that copies or runs aitask_opencode_models.sh and add python_resolve.sh to any fixture missing it
- timing: post-phase | name: data_branch_layout_case | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement — move lands in a different store under the .aitask-data layout | desc: H9 history test with the registry in a .aitask-data worktree behind an aitasks symlink

## Implementation Notes

**Status:** Steps 1–8 and both post-phase mitigations are implemented.

**Deviations from the plan:**
- `bump_usage` / `record_verified` keep their `(new_blob, value)` return and take
  `cli_id=` only. The CLI's render resolves the target itself
  (`mss.resolve_model` on the same base blob inside the leased render, on every
  attempt), so no caller changed shape.
- The migration absorb routes legacy rows through a new store helper,
  `route_legacy(blob, legacy, cli_ids)`, and `registry_cli_ids()` in
  `model_stats_migrate.py`. Two legacy rows routed onto one name fail closed as
  `Failed("renamed:legacy_route_collision:<name>")` instead of being summed.
- Routed totals: `_read_registry` and `_identity_legacy` replace the planned
  `_read_legacy_rows`. The semantics are the same: a unique `cli_id` row, else
  `identity_unresolved`.
- Writers read the row's cli_id through a new `model_row_cli_id` in
  `lib/verified_update_lib.sh`. It prints nothing when the name's rows disagree,
  and the write is then not routed.
- Refresh messages never end with a printed command. `die` appends a colour
  reset to the last line, which ended up inside the last argument of a captured
  command; H14b caught this.
- `RENAME_HELD` and both refusals print the command on its own line, followed by
  a closing "Then re-run …" sentence.

**Mitigations:**
- `fixture_copier_sweep`: the only copiers of the script are the three
  `test_opencode_models_*` fixtures (all now copy `python_resolve.sh`) and the
  new history test. `tests/lib/test_scaffold.sh` already copied the lib, and
  `test_metadata_writer_inventory.py` passes.
- `data_branch_layout_case`: H9 in `tests/test_opencode_models_history.sh`.

**Controls:**
- With `OPENCODE_MODELS_SCRIPT` pointing at the pre-fix script (HEAD
  `4952425ef`), all H1 assertions fail (40 passed / 65 failed overall).
- With `resolve_model` mutated to the identity, all four paused-writer tests
  and the routing tests fail.
- With `route_legacy` mutated to the identity, the migrate routing test fails.

## Post-Review Changes

### Change Request 1 (2026-12-14)
- **Requested by user:** seven review findings. Five were blocking, and all seven were verified as valid:
  1. The writers read the registry twice (validate, then cli_id). A rename
     swapped in between those reads produced an unrouted write under the old name.
  2. Any failure of the git work-tree probe was treated as "not git", so the
     row was renamed without moving its history.
  3. The migration paired counters and cli_ids by different row rules, so a
     later same-name row lent its identity to an earlier row's counters.
  4. The `--cli-id` validator rejected spaces, which registration accepts.
  5. A routed total with no registry file reported a number instead of `unknown`.
  6. The docs gave no recovery for a dropped forwarding record (follow-up).
  7. The routing target was resolved twice per attempt (follow-up).
- **Changes made:**
  1. `model_row_identity` in `lib/verified_update_lib.sh` does ONE jq read that
     both validates the row and yields its cli_id. `ensure_model_exists` in both
     writers sets `MODEL_ROW_CLI_ID` from it (`model_row_cli_id` removed).
     Control-character cli_ids are not routed.
  2. `detect_stats_store`: a probe failure counts as `none` only when there is
     no `.git` entry on the registry's physical path and `GIT_DIR` is unset.
     Otherwise it is `unknown`: the refresh dies before writing, and the final
     swap check treats it like git.
  3. `mss.registry_counter_rows` returns `{name: (stats, cli_id of that same
     row)}`, and `registry_counters` is derived from it. The migration uses
     `legacy_counter_rows` (`registry_cli_ids` removed).
  4. `CLI_ID_RE = SKILL_RE`: any non-empty value without control characters.
  5. `_identity_legacy` raises `TotalUnavailable("identity_unresolved")` when
     there is no registry.
  6. The aidoc's "Mixed versions" section now covers both cases: record kept
     (`--adopt-source`) and record dropped (`--adopt-destination`).
  7. `_write` resolves the target once per attempt and passes it to the
     renderer. The counter helpers are called with the resolved name.
- **Files affected:** `lib/verified_update_lib.sh`, `aitask_usage_update.sh`,
  `aitask_verified_update.sh`, `aitask_opencode_models.sh`,
  `lib/model_stats_store.py`, `lib/model_stats_migrate.py`,
  `aitask_model_stats.py`, `aidocs/framework/model_stats_store.md`, and the tests.
- **Regression tests and controls:**
  - Writer race through both shell entry points (a jq shim swaps the registry
    after the first read). Control: rebuilding the writer with the old two-read
    form lands the write under the old name (`old:1, new:0`).
  - Spaced cli_id in both writers and the CLI.
  - H18 (a git shim fails only `--is-inside-work-tree`). Control: the old rule
    fails H18 (3 assertions).
  - Migrate same-row identity. Control: the old pairing rule fails it.
  - Routed total with no registry is `unknown`.
  - Dropped-record recovery with `adopt_destination`.

### Change Request 2 (2026-12-14)
- **Requested by user:** `resolve_model` validated the forwarding map before
  checking for a cli_id, so the CLI's already-resolved call to the counter
  helpers (no cli_id) validated the map a second time per attempt.
- **Changes made:** `resolve_model` returns at once when no cli_id is given.
  Instrumenting `bump-usage` and `record-verified` now shows one map validation
  per write.
- **Files affected:** `.aitask-scripts/lib/model_stats_store.py`

## Final Implementation Notes
- **Actual work done:**
  - When `aitask_opencode_models.sh` makes a cli_id-keyed rename, it now moves
    the row's aitask-stats history before the registry swap, with
    `aitask_model_stats.py rename-model`. That is one leased commit: the
    counters move, and an identity-bound forwarding record
    `renamed[old]={to,cli_id}` is written.
  - Counter writers pass the row's cli_id (`--cli-id`, read in the same registry
    read that validates the row), and the store routes them through the record
    inside the leased render.
  - The refresh reads one registry snapshot for both guards and the rename
    tuples, checks the live registry before each move, re-checks at the CAS
    swap, and prints shell-safe recovery commands that name the owning project.
  - The migration absorb keeps the map and routes legacy rows by the identity
    of the row that supplied their counters.
  - The merge and reserved tests pin `TASK_DIR` and gain the outside-sentinel
    check.
  - Docs: an aidoc "Renames" section and one paragraph on the website's
    model-lists page.
- **Deviations from plan:** listed under "Implementation Notes" and in the two
  Change Requests above. In short: the store keeps its 2-tuple returns, the CLI
  resolves the target once and passes it in, messages never end with a
  command line, a probe failure in a git path stops the refresh, and the writers
  do a single-read identity lookup.
- **Issues encountered:**
  - `die` appends a colour reset to the message's last line, which corrupted a
    copied command (H14b).
  - The python3 shim resolves through `$HOME`, so the tests pin `AIT_PYTHON`.
  - Review round 1 found two separate-read races (writer registry reads, and
    migration counters vs cli_id), an over-broad non-git fallback, an
    over-strict cli_id validator and an unknown-total gap; all are fixed, each
    with a regression test and a pre-fix control.
- **Key decisions:**
  - The stats move and the registry swap stay as two writes, never made atomic.
    Every interrupted state is finished by a re-run (record → `RENAME_DONE`).
  - Ownership is never assumed: both adopt flags are explicit operator
    assertions.
  - There is no set-aside for foreign destination history (proposed as a
    follow-up).
  - The full Python suite's remaining failures were attributed to other
    sessions' uncommitted board/task_levels/sitrep edits and to load flakes
    (purity, repick, screenshots), which pass when rerun alone.
- **Documentation review:**
  - `aidocs/framework/model_stats_store.md`: level=findings:1, prose=ok,
    reader=not-run(untagged), claims=ok.
  - `website/content/docs/installation/updating-model-lists.md`:
    level=findings:1, prose=ok, reader=not-run(untagged), claims=ok.
  - The one finding on each page is a missing `depth` tag that predates this
    task. It is left as is, because choosing a page level is outside t2342.
  - A wrong claim was corrected during review: older counter writers keep the
    map, and only an older migration drops it.
- **Upstream defects identified:** None
