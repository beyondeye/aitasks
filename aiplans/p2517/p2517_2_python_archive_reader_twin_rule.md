---
Task: t2517_2_python_archive_reader_twin_rule.md
Parent Task: aitasks/t2517_unify_python_archive_reader_and_twin_writers.md
Sibling Tasks: aitasks/t2517/t2517_1_*.md
Archived Sibling Plans: aiplans/archived/p2517/p2517_*_*.md
Base branch: main
Output branch: main
---

# t2517_2 — The twin read rule in the Python reader

This is child 2 of t2517: the Python side. The Context section below is shared
with the parent plan. Sibling t2517_1 covers the shell writers, and this child
is safe to land with or without it.

## Context

t2506 gave every **shell** archive reader one rule (`lib/archive_utils.sh`):
each numbered `_bD/oldN.tar.zst` is read with its `_bD/oldN.tar.gz` twin, then
`old.tar.zst` and `old.tar.gz`. Lookups return the first match in that order.
Iterators read both twins but skip a `.tar.gz` member the `.tar.zst` twin also
holds (key = member name with leading `./` stripped). Four defects were left
for this task:

1. **Python reader** `lib/archive_iter.py`: `_numbered_archive_paths` drops a
   `.tar.gz` that has a `.tar.zst` twin, and `iter_legacy_archive` reads only
   the first legacy archive. `find_bundled_markdown_by_id` already reads the
   twin, so Python has the same three-rule split. `sitrep_refresh.py:632` works
   around it.
2. **`aitask_migrate_archives.sh --delete-old`**: when the `.tar.zst` target
   already exists, it skips the conversion and deletes the `.tar.gz`. Any task
   held only in the `.tar.gz` is lost.
3. **`aitask_zip_old.sh` `_archive_single_bundle`** writes the `.tar.zst` beside
   an existing `.tar.gz` without merging it. This is how twins appear.
4. **`aitask_revert_analyze.sh`** deep-archive lookup reads only the legacy
   `old.tar.*` and never the numbered bundles.

**Found during planning and review (all in scope; the user approved them):**

- **`cmd_unpack`** (`aitask_zip_old.sh unpack`):
  - its search list is the numbered `.tar.zst`, `old.tar.zst` and `old.tar.gz`,
    so a task held only in a numbered `.tar.gz` twin is `NOT_IN_ARCHIVE`;
  - unpacking from `old.tar.gz` rewrites the rest as `old.tar.zst` with
    `zstd -f`, which overwrites an existing `old.tar.zst`;
  - unpacking from a `.tar.zst` leaves the task's copy in the `.tar.gz` twin.
- **`rebucket_legacy_archive`** breaks precedence twice:
  - it extracts the numbered `.tar.zst` and then copies the staged legacy files
    over it (`aitask_migrate_archives.sh` l.283-293), so a stale legacy copy
    replaces the numbered copy, which the read rule says wins;
  - it rebuckets `old.tar.gz` while ignoring `old.tar.zst`, so a gz record that
    `old.tar.zst` outranks moves into a numbered bundle and then outranks the
    `old.tar.zst` copy.
- **Record identity is the task/plan id, not the filename.** A renamed task can
  leave `t170_old_title.md` in one archive and `t170_new_title.md` in a
  higher-ranked one. Merging or moving the stale copy by member name puts two
  records for one id together, and can change which one a lookup returns.
  Every merge therefore classifies by id first, and never deletes an archive
  that still holds an ambiguous record.
- **Archive writers are not serialized.**
  - `aitask_zip_old.sh` (archive and unpack) and
    `aitask_migrate_archives.sh` are the only bundle writers. `grep` finds no
    other `zstd -o` or `_archive_create` site, and neither script takes a lock.
  - Two writers can therefore interleave: migration reads a bundle, zip-old
    publishes a new one, then migration publishes its merge of the old read
    over it, and zip-old's records are lost.
  - The framework's one mutex protocol is `lib/stale_lock.sh`, sourced through
    `task_utils.sh`, which both scripts source.
  - **Its default lock base is per script checkout** (`ait_lock_dir` keys on
    `_AIT_STALE_LOCK_ROOT`, under `$TMPDIR`). `aitask_init_data.sh
    --link-worktree` points several checkouts at one data store (a
    `.aitask-data` symlink to the main checkout's data worktree), so a lock from
    `ait_lock_dir` would not serialize them.
  - The precedent for a lock keyed on the data store is
    `ait_pull_mutex_acquire` (`task_utils.sh`). It places its lock in the data
    worktree's git admin dir, which `_ait_data_gitdir` resolves from any linked
    checkout (`--absolute-git-dir`).
- **Unpack is not rerun-safe**: it restores with `cp` over any existing loose
  file. A second unpack, or a retry after an interruption between the
  `.tar.zst` publication and the `.tar.gz` cleanup, overwrites the loose record
  (possibly edited since) with an archive copy. A renamed loose record ends up
  with a second loose file for the same id.
- **Corrupt live bundle**: `zip_old` moves it to `.bak` before packing. A later
  failure leaves the live path empty, and an existing `.bak` is overwritten.
- **Publication is not atomic and failures are dropped:**
  - `_archive_single_bundle` and `cmd_unpack` write the live bundle with
    `zstd -f -o` and verify only afterwards, so a failed compression or a full
    filesystem truncates the only complete bundle.
  - `archive_files` runs inside `$( )` in `main`, and `_archive_single_bundle`
    inside `$( )` in `archive_files`, where bash clears errexit. Neither call
    site checks the status. A failed staging `cp` yields a readable but
    incomplete bundle, the loose sources are still deleted, and `main` goes on
    to commit.
  - `migrate` builds its archive in `$TMPDIR` and `mv`s it across filesystems,
    which is a copy, not an atomic rename.
- **Parent lookup pattern**: `(^|/)t150_.*\.md$` also matches
  `t150/t150_1_child.md`, so a parent lookup can return a child. The same
  pattern is in `task_utils.sh` `resolve_task_file` / `resolve_plan_file` /
  `task_archive_bundle` (l.4182, 4241, 4290). That file carries another
  session's uncommitted edits, so it is recorded as an upstream defect for a
  follow-up, not edited here.
- **Python failed reads**:
  - collecting the zst member keys before a member's body is read lets a
    truncated zst member hide a good gz copy;
  - trail discovery would drop every gz-only owner when the zst twin cannot be
    opened.

**Decomposition (user choice): two children.** The data-loss writers land
first.
- **t2517_1** — shell: shared publish/pattern helpers, `migrate_archives`
  (convert and rebucket), `zip_old` (archive and unpack), `revert_analyze`,
  plus their docs.
- **t2517_2** — Python: `archive_iter.py`, the trail-discovery cache, the sitrep
  workaround, plus `task-format.md`.

**Intermediate states are safe in either order.** No activation gate is needed.
- With only t2517_1 landed, writers merge twins instead of creating or damaging
  them. The Python reader still skips gz twins, as it does today.
- With only t2517_2 landed, Python reads twins by the rule, and writers behave
  as today.

Neither child changes an output format that the other child or a consumer
parses.


### 1. `.aitask-scripts/lib/archive_iter.py`

**Exclusion rule (failed reads):** a `.tar.zst` member hides its `.tar.gz` copy
**only when the `.tar.zst` copy was read in full**. A truncated or unreadable
zst member, or an unreadable zst twin, never hides the gz copy. A failure can
therefore produce a duplicate, never a loss, and it is still reported through
`errors`.

- **New public `twin_of(archive) -> Path | None`:** the `.tar.zst` at the same
  path for a `.tar.gz`, else `None`. It does not check that the file exists.
- **New `_member_key(name)`:** strips every leading `./`, the same key as the
  shell `_archive_members_unique`.
- **`_iter_single_archive(..., exclude=None, delivered=None)`**, in both the zst
  and gz branches:
  - for each `.md` regular-file member, compute `key = _member_key(member.name)`;
  - skip the member when `exclude` holds `key`;
  - otherwise read its body, and only **after** a successful read add `key` to
    `delivered` (when it is not `None`), then yield the basename, as today.
- **`iter_archive_file(path, fileobj=None, *, errors=None, exclude=None)`:**
  passes `exclude` through. This is the per-unit API.
- **New public `delivered_member_keys(path, fileobj=None, *, errors=None) -> set`:**
  drains `_iter_single_archive` with `delivered`. It has the same failure
  contract and returns the keys read in full.
- **New `_read_bundles(archives, errors)`:** reads the archives in order and
  keeps `held: {zst_path: delivered_keys}`.
  - For a `.tar.gz` whose `twin_of` exists (`_checked_exists`):
    `exclude = held.get(twin)`, falling back to `delivered_member_keys(twin,
    errors=errors)`.
  - A `.tar.zst` is read with `delivered=set()`, stored in `held` after its read.
- **`_numbered_archive_paths`:** every `.tar.zst`, then every `.tar.gz` with no
  twin skip. This is `_all_archive_paths`' numbered order.
- **Readers moved onto `_read_bundles`:**
  - `iter_numbered_archives`;
  - `iter_legacy_archive`: `[old.tar.zst, old.tar.gz]`, those that exist;
  - `iter_all_archived_tar_files`: numbered, then legacy;
  - `iter_all_archived_markdown`: its bundle units, in unit order.
- **`archived_markdown_sources`** now yields `.tar.gz` twin units. Its docstring
  says a consumer of such a unit applies the exclusion rule itself (trail
  discovery) or ranks the copies (sitrep).
- **`find_bundled_markdown_by_id`:** the code stays as it is. It already
  searches zst → gz → legacy, and legacy now reads both archives, first match
  wins. Refresh its docstring.
- The module docstring states the rule and the exclusion rule once, and names
  the shell twin.
- Unchanged consumers inherit the fix: stats, codebrowser, relations
  store/consume and board lookups.
- **Boundary, stated in the docstring:** like the shell iterators, the Python
  iterators deduplicate by member key. A renamed record (same id, different
  filename in the two twins) is yielded once per filename, exactly as
  `iter_all_archived_files` reports it. Lookups by id still return the
  higher-ranked copy (zst → gz → legacy, first match). After t2517_1, the
  writers no longer create such pairs; they leave and report them.

### 2. `lib/trail_discovery.py` — `_read_archived_unit`

For a `"bundle"` unit whose `twin_of(path)` is a path:

- **Opening the twin:**
  - `FileNotFoundError` → no twin; the digest is the unit's bytes alone, as
    today.
  - Any other `OSError`, or a failure while hashing it → note it in
    `unit_errors` and read the unit with **no exclusion**, so gz-only owners
    still appear. Because `unit_errors` is not empty, the result is not cached.
- **Twin open:**
  - **Digest:** the unit's bytes, then `b"\0twin\0"`, then the twin's bytes,
    each from the open fd. Seek both back to 0.
  - **Cache miss:**
    `exclude = archive_iter.delivered_member_keys(twin, twin_fh, errors=unit_errors)`,
    then `iter_archive_file(path, fh, errors=unit_errors, exclude=exclude)`.
  - It is cached only when `unit_errors` is empty, so a partial exclusion set
    is never cached.
- The `archive_iter` and `trail_discovery` source hashes are already in the
  cache's `OWNER_IDENTITY`, so old entries are discarded automatically.

### 3. `lib/sitrep_refresh.py` — remove the workaround

- Delete the extra `.tar.gz` loop (l.632-636). `archived_markdown_sources` now
  yields those units.
- Keep the ranks: the zst copy is rank 2, the gz copy rank 3, the legacy
  archives rank 4, first-wins. A truncated zst member is never `take`n, so the
  gz copy wins there, which is consistent with the exclusion rule.
- Update the `_build_folds` docstring.

### 4. Docs

- `website/content/docs/development/task-format.md` ("Archive Storage"):
  replace "the shared shell libraries' lookups and scans" with wording that
  covers the framework's archive readers, both the shell libraries and the
  Python reader.
- Run `check_links.py --build`.

### 5. Tests (pre-fix control first)

- **`tests/test_archive_iter_consolidated.py`, new `TestTwinReadRule`**,
  mirroring shell Test 13 and Group L:
  - Fixtures:
    - `_b0/old1.tar.zst` holds `t150_a` (zst);
    - `_b0/old1.tar.gz` holds `t150_a` (stale) and `t199_gzonly`;
    - `old.tar.zst` holds `t10_x`;
    - `old.tar.gz` holds `t5000_legacygz` and a duplicate `t10_x`.
  - **Each reader gets its own expected list.** Each name appears exactly
    once, with zst content winning. The legacy boundary each reader already has
    stays: `test_skips_legacy_tar` pins it.
    - `iter_numbered_archives` → `t150_a` (zst), `t199_gzonly`;
    - `iter_all_archived_markdown` → the same two. It reads no legacy archive;
    - `iter_legacy_archive` → `t10_x` (zst), `t5000_legacygz`;
    - `iter_all_archived_tar_files` → all four, numbered first.
  - Lookups (`find_archived_markdown_by_id` / `find_bundled_markdown_by_id`):
    `199` → the gz content, `150` → the zst content, `10` → the legacy zst
    content, `5000` → found.
  - **Empty twin:** a zero-record `.tar.zst` → every gz member is yielded.
  - **Spelling:** zst members `./t150_a.md`, gz members `t150_a.md` → yielded
    once.
  - **Truncated zst member** (a zst stream cut inside `t150_a`'s body) with a
    readable gz `t150_a` → the gz copy is yielded and `errors` is non-empty.
  - **Unreadable zst twin** (garbage bytes) → every gz member is yielded, and
    the error is reported.
  - The shell suite's large-listing case does not apply: Python has no argv
    path. Say so in a comment.
- **`tests/test_archive_iter_characterization.py`:** the intended change adds
  `("t200_g.md", _fm("200g"))` at the end of `EXPECTED_ALL` /
  `EXPECTED_NUMBERED` (`old2.tar.gz` is a twin with a gz-only member).
- **Trail discovery** (follow the existing helpers in
  `tests/test_trail_discovery_cache.py` / `test_trail_discovery.py`):
  - a gz-only trail owner in a twin is discovered;
  - a shared member's record comes from the zst, once;
  - **red fixture:** warm the cache, then rewrite the zst twin so it also holds
    the gz unit's member, with different `artifacts`. The next scan must not
    return the stale gz record;
  - **unreadable zst twin** (`chmod 000`, skipped as root; or garbage bytes)
    with a gz-only owner → the owner is discovered, `scan_errors` names the
    twin, and the unit is not cached: a rescan with `scan_errors` reports it
    again.
- **`tests/test_sitrep_refresh.py`:**
  `test_a_gzip_record_absent_from_the_coexisting_zstd_bundle_is_read` and
  `test_control_the_zstd_record_wins_…` must still pass with the workaround
  removed.

### Post-phase (risk mitigations)

1. [trail_cache_twin_mutant] **Cache-key mutant and real-repo parity.**
   - In a scratch copy, make `_read_archived_unit` digest only the unit's own
     bytes. The red fixture must fail against that mutant and pass against the
     real change. Record both results.
   - On the real repo, with a fresh `AIT_TRAIL_CACHE_DIR=<scratch>` for each
     run, compare the sorted `(handle, owner_id, owner_archived, owner_folded)`
     owner records before and after the change. They must be identical.

### Verification (child 2)

```bash
python3 -m pytest -q tests/test_archive_iter_consolidated.py tests/test_archive_iter_characterization.py \
  tests/test_trail_discovery.py tests/test_trail_discovery_cache.py tests/test_trail_discovery_sequencing.py \
  tests/test_sitrep_refresh.py tests/test_trail_links.py
bash tests/run_all_python_tests.sh        # read only the final verdict line
(cd website && python3 check_links.py --build)
```

Work stays on the current branch (`main`). Every commit names its paths: the
working tree carries other sessions' uncommitted edits.

## Risk

### Code-health risk: low
- The trail-discovery owner cache could serve stale records for a `.tar.gz` twin unit if its key missed the twin's bytes · severity: medium · → mitigation: inline post-phase trail_cache_twin_mutant

(Reassessed after the inline mitigation: the level was medium before it was added, and is low with it.)

### Goal-achievement risk: low
- None identified.

### Planned mitigations
- timing: post-phase | name: trail_cache_twin_mutant | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — owner-cache key for twin units | desc: red fixture fails against a gz-bytes-only key mutant, and real-repo trail owner records match before and after with cold caches
