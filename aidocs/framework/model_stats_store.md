# Code-agent stats store (`aitask-stats`)

Maintainer reference for where the code-agent usage and verified-score counters
live, how they are read and written, and how a project's legacy counters move
there. The module docstrings are authoritative and this page points at them:
`.aitask-scripts/lib/model_stats_store.py` (layout, refs, write and read rules),
`.aitask-scripts/lib/model_stats_migrate.py` (migration protocol) and
`.aitask-scripts/aitask_model_stats.py` (CLI verbs and output lines).

## What lives where

| Data | Location |
|---|---|
| Model registry rows: `name`, `cli_id`, `notes`, `status`, `verified` | `aitasks/metadata/models_<agent>.json` on the task-data branch |
| Counters: `usagestats`, `verifiedstats` | `<agent>.json` on the orphan branch `aitask-stats` |
| Per-agent cutover marker | `migrations/<agent>.json` on `aitask-stats` |
| Model-rename forwarding records | `renamed` in `<agent>.json` on `aitask-stats` (see "Renames") |

`<agent>.json` is `{"schema": 1, "models": {"<model name>": {"usagestats": {…},
"verifiedstats": {…}}}}`. The per-skill entries keep the writers' bucket shape
(`all_time`, `prev_month`, `month`, `week`; periods `%Y-%m` and ISO `%G-W%V`).
The user-facing description of the buckets is on the website settings
reference ("Model Entry Schema").

`verified` in the registry is a **static prior**. No writer touches it. Readers
show the `all_time` average for a skill that has runs, and the prior for a skill
that has none (`aitask_codeagent.sh list-models`, `agent_model_picker`, the
settings app). `aitask_add_model.sh add-json` creates new rows with
`"verified": {}` only.

The store is agent-agnostic: an agent name is anything matching
`AGENT_RE = [a-z][a-z0-9]*`. Adding a code agent needs no store change and no
counter keys in its registry. See `adding_a_new_codeagent.md` §3.

## Refs and writes

- `refs/heads/aitask-stats` is the only ref readers read. Only
  `model_stats_store` moves it, and only by fast-forward.
  `refs/remotes/origin/aitask-stats` is never consulted; fetches go through
  `orphan_ref_store.fetch_pinned` into a private temp ref.
- Every write is plumbing only: trees are built through a private
  `GIT_INDEX_FILE`, so a write never touches any worktree, index or HEAD,
  including `.aitask-data` (pinned by `TestDataWorktreeUntouched` and
  `tests/test_stats_writers_leave_task_data.sh`).
- `write()` / `update()` do a leased read-modify-write. When a remote is
  configured, every attempt probes and fetches origin, renders on the newer of
  local and origin (diverged → `StatsDiverged`), and pushes with a lease,
  retrying a lost race up to `MAX_ATTEMPTS`. An unreachable origin raises
  `StatsError("unreachable:…")`. Without a remote the commit lands on the local
  ref only. Each commit carries a `Stats-Write-Id: <uuid4>` trailer, so two
  identical writes never build the same commit.
- **Publication gate.** A push that would newly publish a migration marker goes
  through `marker_gate`. Ordinary writers pass none, so such a write is held on
  the local ref and reported as `HELD_LOCAL:<agents>`. The CLI turns that into
  the stderr warning "stats recorded locally only …"; the write still counts as
  recorded. Only the validated migration route publishes the marker.

The counter writers are `aitask_usage_update.sh` and
`aitask_verified_update.sh`. Their CLI, validation and registry check (they
only read the registry) are unchanged shell. They write through
`model_stats_write` in `lib/verified_update_lib.sh`, which calls
`aitask_model_stats.py bump-usage` / `record-verified`, passing the registry
row's `cli_id` as `--cli-id` (see "Renames"). The row's check and its `cli_id`
come from one read of the registry (`model_row_identity`). Output:
`UPDATED:<agent>/<model>:<skill>:<value>` always means recorded. `<value>` is
the total readers now show, or the literal `unknown`. A failed write prints
`STATS_ERROR:<reason>` and exits non-zero. Each writer's `--help` states this
contract.

## Reads

- Library readers call `model_stats_store.overlay_rows(<dir the rows came from,
  or an explicit project root>, agent, rows)`, or `load_agent_stats` /
  `load_all_stats`. Shell and jq consumers use `aitask_model_stats.py overlay` /
  `export`. Never read `usagestats` / `verifiedstats` from the registry file
  directly, and never pass the cwd as the repository.
- **Marker rule.** When `migrations/<agent>.json` exists, readers use the branch
  counters only, and drop a key the branch lacks for that model. Without it,
  readers add the registry's legacy counters to the branch counters.
- Readers never fetch. A git failure reads as legacy-only and is reported once
  per project on stderr, because readers are display paths.
- `tests/test_stats_readers_golden.py` pins every reader's output; capture with
  `tests/lib/stats_reader_capture.py <root>`.

## Refresh routes

`refresh()` fast-forwards the local ref from origin, never raises, and leaves a
diverged ref where it is. It runs:

- after the fetch in `ait sync` (`aitask_sync.sh`) and in `aitask_pick_own.sh`'s
  `sync_remote`, through `ait_model_stats_refresh` (`lib/task_utils.sh`). The
  helper is silent for `REFRESHED`, `no_remote` and `absent`. It prints anything
  else to stderr as `model-stats refresh: …` and always returns 0. The timeout
  is `AIT_STATS_REFRESH_TIMEOUT`, 5s by default;
- as part of every write, which reads origin before it commits;
- by hand: `aitask_model_stats.py refresh`.

TUIs and the other readers never refresh. `tests/test_model_stats_refresh_routes.sh`
pins the routes.

## Renames

A model's counters are keyed by its registry name, so when a registry row is
renamed its history moves with it. Today only the OpenCode refresh renames rows,
in its cli_id-keyed rename (`aitask_opencode_models.sh`: registry `legacy_foo` /
`opencode/foo` → discovered `opencode_foo`). It moves the history with:

```bash
aitask_model_stats.py rename-model --agent A --from OLD --to NEW --cli-id C \
    [--adopt-source] [--adopt-destination] [--root R]
```

One leased commit (`model_stats_store.move_model` inside the render, so every
retry re-reads the tip) moves `OLD`'s counters to `NEW` and writes an
identity-bound **forwarding record** into `<agent>.json`:

```json
"renamed": {"OLD": {"to": "NEW", "cli_id": "C"}}
```

- **Records without counters.** The record is written even when `OLD` has no
  counters (`RENAMED:…|recorded`): a writer that validated `OLD` before the registry swap
  must still land under `NEW`, including for the model's first count.
- **Routing.** Counter writes resolve their target through the records inside
  the leased render (`resolve_model`), so a writer paused across the rename lands
  exactly once under `NEW`. Only a writer whose `--cli-id` matches the record is
  routed; a different model that later registers the name `OLD` keeps its own
  history. Writers without a `cli_id` are never routed. Readers ignore the map.
  Every blob rewrite keeps it, including the migration absorb, which also routes
  a legacy registry row whose `cli_id` matches a record.
- **Ownership.** A move needs evidence that the history belongs to this model.
  Before the record exists, the history
  under `OLD` is what readers attribute to this row, so it moves. After it,
  counters under `OLD` again have no owner evidence (another model may have taken
  the name and written there, unrouted), so the move stops with
  `STATS_ERROR:source_owner_unproven:OLD`. Counters already under `NEW` are
  merged only when this rename's own record exists; otherwise the move stops
  with `STATS_ERROR:destination_owner_unproven:NEW`, even when `OLD` has none.
  `--adopt-source` / `--adopt-destination` are the operator's assertion that the
  refused history is this model's; the tool cannot verify it. A destination that
  belongs to a removed model has no automatic resolution: move or delete that
  history by hand (a plumbing commit on `aitask-stats`, as `move_model` builds)
  before the refresh can rename the row. Every stop happens before either store
  changes.
- `RENAME_DONE:…|already_recorded` — the record exists and `OLD` has no
  counters: nothing is committed.
- `RENAME_HELD:…|<reason>` (exit 0) — origin is configured but the record cannot
  be published yet (the local history carries a migration marker only the
  migration may publish). Without a remote, a record on the local ref is final.
- **Routed totals.** The `UPDATED:` line keeps the requested name; its value is
  `NEW`'s total, with legacy counters (unmarked agents) taken from the one
  registry row whose `cli_id` matches, whatever its name. No registry, no such
  row, or several → `unknown`.

The refresh moves the stats first and swaps the registry second; the two are
never atomic. It reads one registry snapshot for both guards and the rename
tuples, checks the live registry still equals it before each move, and at the swap
refuses a rename it did not move or a moved rename the registry no longer makes.
It accepts a concurrent refresh that completed the same rename: `NEW` holds the
same `cli_id` and no other row does. When the registry is provably outside any
git repository (git says so, and no `.git` entry is on its path) there is no
store and the rename is accepted as is; when git cannot answer for a path that
does carry a `.git` entry, the refresh stops before writing. Interrupted states:

| State | Recovery |
|---|---|
| Move failed (origin unreachable, …) | Re-run the refresh |
| `RENAME_HELD` | `./ait setup` in the project that owns the registry (the message names it), then re-run with the same `TASK_DIR` |
| Destination or source refused | Adopt with the printed command when the history is this model's, otherwise resolve it by hand; then re-run. For a refused source, sync the owning project first: a stale registry there also causes this refusal, and the sync clears it |
| Record on origin, registry edit failed or discarded | Re-run from any checkout (`RENAME_DONE`, nothing counted twice) |
| Reviewed publish (`--receipt`) refused at the swap after its moves | Re-run the preview against the current registry and publish it; the recorded renames still show as `[RENAME]` lines, and that refresh finishes them. A receipt refused before the moves (changed registry, changed rendered output) recorded nothing |
| Registry renamed but not committed | Commit it |

The refusal text lists the rows this run already recorded; they stay recorded,
and the re-run finishes them.

**Mixed versions.** A checkout on an older framework does not route. Its counter
writers keep the `renamed` map, which they copy with the rest of the blob, but
they write under `OLD` and so recreate it. Its migration absorb rebuilds the blob
from `models` alone and drops the map. A recreated entry is never merged without
the operator, and the recovery depends on whether the record survived:

- **Record kept** (an older counter writer recreated `OLD`): the move is refused
  as `source_owner_unproven`. The operator who knows the history under `OLD` is
  this model's recovers with `rename-model … --adopt-source`.
- **Record dropped** (an older migration rewrote the blob): nothing proves the
  earlier move, so the counters already under `NEW` read as foreign and the move
  is refused as `destination_owner_unproven`; `--adopt-source` is refused the
  same way. The operator who knows both histories are this model's recovers with
  `rename-model … --adopt-destination`, which merges `OLD` into `NEW` and writes
  the record again. The refresh prints that command in this case.

## Migration (legacy registry counters → `aitask-stats`)

`aitask_model_stats.py migrate [--agent A] [--dry-run]` moves an agent's legacy
counters exactly once. The protocol is in the `model_stats_migrate.py`
docstring:

- One leased **baseline** commit per agent on the task-data branch, identified by
  `Stats-Migration-*` trailers, is the cutover. It strips the counters, or is an
  empty commit when the registry has none. It is found by a trailer scan with no
  pathspec, because an empty commit is TREESAME to its parent.
- The **absorb** reads the registry at `S1^` (the baseline's parent, immutable),
  merges it into the branch counters and writes the marker in one leased
  `aitask-stats` commit.
- Counters an older framework writes after the baseline are **residue**. They
  are stripped (`STRIPPED_RESIDUE:`) and never absorbed.
- In remote mode the strip is pushed to origin directly. The local
  `.aitask-data` worktree, index and branch ref are not touched, so the local
  registry keeps its keys until `./ait sync` brings the strip in. Readers ignore
  those keys once the marker exists.
- In no-remote mode the strip goes through `aitask_model_stats_strip.sh` (a CAS
  rewrite with `lib/model_stats_strip.jq`, then a path-scoped commit).
- `MarkerGate` validates every local-only marker against the task-data history
  it claims to cut before anything is published.
- `marker_not_in_source` (a local marker whose strip origin does not contain)
  fails closed and is not repaired automatically. The local `aitask-stats`
  history may hold held-local writes that exist nowhere else, so a manual repair
  must keep that history. A plain reset followed by a re-run is not lossless.

Result lines: `MIGRATED`, `MIGRATE_NOOP`, `MIGRATE_SKIPPED`,
`MIGRATE_DEFERRED` (retried on the next run), `MIGRATE_ERROR` (exit 1),
`MIGRATE_PLAN` (`--dry-run`, writes nothing) and `STRIPPED_RESIDUE`.

`setup_model_stats_migration` (`aitask_setup.sh`) runs the migration from
`ait setup` after the Python venv step, and from `install.sh`'s existing-install
block (the `ait upgrade` route). It is never fatal: it reports each line and
returns 0, so a deferral is retried on the next setup or upgrade.
`AIT_STATS_MIGRATE=0` skips it.

Other registry writers keep counters out:

- `aitask_opencode_models.sh --sync-seed` strips them from the seed copy, and
  the seeds carry none.
- The install-time registry merge (`aitask_install_merge.py json-models`)
  strips them from seed rows it appends and from a registry it creates from a
  seed, and leaves the destination's existing rows as they are.
- Config import (`config_utils._registry_without_bundle_stats`) drops a
  bundle's counters and keeps the destination's own unmigrated counters.

## Files and tests

| File | Role |
|---|---|
| `.aitask-scripts/lib/model_stats_store.py` | Store: pure bucket ports, write, refresh, loader, overlay |
| `.aitask-scripts/lib/model_stats_windows.py` | Current week/month periods |
| `.aitask-scripts/lib/orphan_ref_store.py` | Plumbing primitives shared with other orphan-branch stores |
| `.aitask-scripts/lib/model_stats_migrate.py` | Migration protocol |
| `.aitask-scripts/aitask_model_stats_strip.sh`, `.aitask-scripts/lib/model_stats_strip.jq` | No-remote strip |
| `.aitask-scripts/aitask_model_stats.py` | CLI (`bump-usage`, `record-verified`, `refresh`, `export`, `overlay`, `show`, `migrate`, `rename-model`) |
| `.aitask-scripts/aitask_opencode_models.sh` | OpenCode refresh: moves a renamed row's history (`rename-model`) before the registry swap |
| `.aitask-scripts/lib/verified_update_lib.sh` | Writers' bridge (`model_stats_write`) |

Tests: `tests/test_model_stats_store.py`, `test_model_stats_windows.py`,
`test_model_stats_parity.sh` (with `tests/golden/model_stats_parity/`),
`test_model_stats_refresh_routes.sh`, `test_model_stats_migrate.py`,
`test_setup_model_stats_migration.sh`, `test_stats_writers_leave_task_data.sh`,
`test_usage_update.sh`, `test_verified_update.sh`,
`test_verified_update_flags.sh`, `test_stats_readers_golden.py` (with
`tests/golden/stats_readers/`) and `test_opencode_models_history.sh` (renames
end to end).
