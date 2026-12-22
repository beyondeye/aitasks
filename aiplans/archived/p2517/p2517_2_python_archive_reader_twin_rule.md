---
Task: t2517_2_python_archive_reader_twin_rule.md
Parent Task: aitasks/t2517_unify_python_archive_reader_and_twin_writers.md
Sibling Tasks: aitasks/t2517/t2517_1_*.md
Archived Sibling Plans: aiplans/archived/p2517/p2517_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-21 19:06
---

# t2517_2 — The twin read rule in the Python reader

This is child 2 of t2517: the Python side. The Context section below is shared
with the parent plan. Sibling t2517_1 (the shell writers) has landed
(`423b1585a`); this child does not depend on its output.

## Plan verification (2026-12-21)

Re-checked against the tree at `423b1585a`. All target files, including
`tests/test_frozen_fleet_dialog.py` (dirty at pick time, since committed by
its owner), are clean in the working tree. Re-check `git status` on each
target file before its first edit. The approach still holds; corrections:

- Line numbers moved in `archive_iter.py`: `_numbered_archive_paths` is l.304,
  `iter_numbered_archives` l.318, `_iter_legacy` l.337 (it takes a `decode`
  argument), `iter_all_archived_tar_files` l.346,
  `archived_markdown_sources` l.358, `iter_all_archived_markdown` l.399,
  `_iter_single_archive` l.496. `sitrep_refresh.py`'s workaround is l.632-636
  (unchanged); `trail_discovery._read_archived_unit` l.276-327 (unchanged).
- **Not in the original plan — bulk lookup error provenance (review
  finding, reproduced by reading `scan()` l.261-285):**
  `find_bundled_markdown_by_ids` charges a source's failures only to the ids
  still unfound when that source ends. Making `_iter_legacy` one source over
  both legacy archives would therefore drop a corrupt `old.tar.zst`'s failure
  for an id then found in `old.tar.gz`. The single lookup keeps that error, and
  `monitor/frozen_fleet_dialog.py` l.679-693 relies on it to answer
  "unreadable" rather than a possibly stale body. Fix in §1: both lookups
  search the legacy archives **one archive at a time**, the way they already
  search the numbered pair.
- **Not in the original plan — consumers keyed by task (review finding,
  reproduced by reading the loops):** the iterators keep yielding one entry
  per filename (the shell `iter_all_archived_files` contract), so a renamed
  record (same id, different names in the two twins) is yielded twice.
  `stats_data.collect_stats` (l.1282-1315) counts every dated filename, and
  `codebrowser/history_data.load_task_index_progressive` (l.226-238) appends
  one history row per filename, so both totals would go from one to two. The
  same inflation exists today for a loose copy plus a bundled copy of one id.
  Fix in §1b: a shared by-id filter, used by exactly those two consumers.
  Measured on the real repo (read-only): 2736 archived records, 2736 distinct
  ids, no `.tar.gz` bundle, no legacy archive. So the filter changes nothing
  here, and the post-phase parity run checks that.
- **Not in the original plan — twin replaced between reads (review finding,
  confirmed from the unit order):** every zst unit is read before any gz
  unit, so the planned exclusion re-read of a twin could see different bytes
  from the read that delivered its owners. Fixed in §2 (scan-local
  fingerprint match) and §1 (`_read_bundles` uses only the delivered keys it
  holds; the re-read fallback is removed).
- Consumers already keyed by id, which need nothing: `relations_store._add`
  (first-wins, and it reports `INDEX_DUPLICATE`), `sitrep_refresh` (ranked
  first-wins), and the first-match lookups `history_data` l.280 and l.313.
- **Docs, not in the original plan:** task-format.md links to
  `architecture.md#libarchive_scansh` as the place that "states the rule and
  the library functions that follow it". That section names only the shell
  functions, so it gets one sentence naming `lib/archive_iter.py` (see §4).
- Every other consumer only gains records (gz-only numbered members, and
  `old.tar.gz`-only members for the legacy readers): stats, codebrowser
  history, relations store/consume, board. `tests/test_frozen_fleet_dialog.py`
  l.1091 asserts `iter_legacy_archive` is empty on a tree with no legacy
  archive, so it is unaffected and is not edited (it is run in Verification).
- Existing `test_tar_zst_preferred_over_tar_gz` keeps passing (the shared
  member is excluded). The trail-cache `_Base` fixture counts decompressions
  by patching `iter_archive_file`; `delivered_member_keys` calls
  `_iter_single_archive` directly, so existing count assertions on trees
  without twins are unchanged.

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
  - A `.tar.zst` is read with `delivered=set()`, stored in `held` after its read.
  - For a `.tar.gz`, `twin = twin_of(gz)`:
    - `twin in held` → `exclude = held[twin]`: **only** the keys this same scan
      delivered from that twin. There is **no re-read** of the twin, so a twin
      replaced after its read cannot hide anything the scan did not deliver.
    - `twin` not in `held`, but `_checked_exists(twin)` → a twin that appeared
      after the listing. Read the gz with **no exclusion**, and note
      `"<twin>: appeared during the scan; <gz> read without exclusion"` through
      `_note`, so a diagnostic caller sees the possible duplicate.
    - Otherwise (no twin) → a standalone gz, read as today.
  - Consequence: `delivered_member_keys` has one caller, trail discovery (§2),
    which re-reads the twin on purpose and guards that read with a
    fingerprint.
- **`_numbered_archive_paths`:** every `.tar.zst`, then every `.tar.gz` with no
  twin skip. This is `_all_archive_paths`' numbered order.
- **New `_legacy_archive_paths(archived_dir) -> [old.tar.zst, old.tar.gz]`**
  (paths only; existence is checked by each caller with `_checked_exists`).
- **Readers moved onto `_read_bundles(archives, errors)`:**
  - `iter_numbered_archives`;
  - `iter_legacy_archive`: the `_legacy_archive_paths` that exist. `_iter_legacy`
    is deleted; its two lookup callers change as below;
  - `iter_all_archived_tar_files`: numbered, then legacy;
  - `iter_all_archived_markdown`: its bundle units, in unit order.
- **`archived_markdown_sources`** now yields `.tar.gz` twin units. Its docstring
  says a consumer of such a unit applies the exclusion rule itself (trail
  discovery) or ranks the copies (sitrep).
- **Lookups search one archive at a time.** For a lookup, the exclusion rule is
  a no-op: an id still unfound after its `.tar.zst` was read has no member in
  it whose key a `.tar.gz` member matching that id could share. So lookups
  read plain `_iter_single_archive`, with no exclusion, archive by archive:
  - `find_bundled_markdown_by_id`: its existing loop goes over the numbered
    pair and then `_legacy_archive_paths`, all four through the same
    `_checked_exists` + `_find_in_archive_iter` step. One shared `errors` list,
    as now.
  - `find_bundled_markdown_by_ids`: after the numbered pair,
    `remaining = scan(single(old.tar.zst), unfound)` and then
    `scan(single(old.tar.gz), remaining)` — two sources, the same shape as the
    numbered pair. A failure in `old.tar.zst` therefore stays charged to an id
    that `old.tar.gz` then answers ("failures AND a hit", per `BundledLookup`).
  - Both docstrings state the order: numbered `.tar.zst`, `.tar.gz`, then
    `old.tar.zst`, `old.tar.gz`, first match.
- The module docstring states the rule and the exclusion rule once, and names
  the shell twin.
- Consumers that inherit the fix without a code change: relations
  store/consume, board lookups, the frozen-fleet dialog's bulk lookup, and the
  codebrowser's first-match plan/task lookups. Stats and the codebrowser
  history index change in §1b.
- **Boundary, stated in the docstring:** like the shell iterators, the Python
  iterators deduplicate by member key. A renamed record (same id, different
  filename in the two twins) is yielded once per filename, exactly as
  `iter_all_archived_files` reports it. Lookups by id still return the
  higher-ranked copy (zst → gz → legacy, first match). After t2517_1, the
  writers no longer create such pairs; they leave and report them. A consumer
  that counts **tasks** applies `first_per_task_id` (§1b) instead of relying
  on filenames.

### 1b. One record per task id for the counting consumers

- **`archive_iter.archived_task_id(name) -> str | None`** (new, public): the
  id of a task file name, `t(\d+(?:_\d+)?)_` on the basename (`"200"`,
  `"200_1"`), else `None`. It is the same regex as
  `history_data._extract_task_id_from_filename`, which then delegates to it.
- **`archive_iter.first_per_task_id(entries)`** (new, public generator): yields
  `(name, payload)` from `entries`, keeping only the **first** entry for each
  `archived_task_id`. A name with no task id is passed through unchanged, so
  the consumers' handling of non-task `.md` files does not change. It holds
  only a set of ids, not the payloads, and it stays lazy.
  - **Why first is authoritative:** `iter_all_archived_markdown` yields loose
    files, then numbered `.tar.zst`, then numbered `.tar.gz`. That is
    `find_archived_markdown_by_id`'s precedence for every record held in its
    own bundle (`archive_path_for_id`), the only place a writer puts one. The
    docstring states the boundary: a copy in a foreign bundle can come first,
    which no writer produces.
  - Identity is the explicit id parsed from the name, never the decoded text.
- **`lib/stats_data.py` `iter_archived_markdown_files`** (l.912): returns
  `first_per_task_id(iter_all_archived_markdown(archive_dir))`. Its only
  caller is the `collect_stats` loop (l.1282); `aitask_stats.py` re-exports it,
  and the re-export inherits the change.
- **`codebrowser/history_data.py` `load_task_index_progressive`** (l.226):
  reads `first_per_task_id(iter_all_archived_markdown(archived_dir))` and parses
  each record with `archive_iter.parse_archived_frontmatter(name, text,
  _extract_metadata)` (`None` → skipped, as `iter_archived_frontmatter` does).
  Dedupe comes **before** parsing on purpose: if the authoritative copy has
  unparseable frontmatter, the task is dropped, as now, rather than replaced by
  a stale copy. The lookup reads that same copy.
- The archive iterators' per-filename contract is unchanged:
  `iter_all_archived_markdown`, `iter_archived_frontmatter`,
  `iter_all_archived_tar_files` and `iter_numbered_archives` still yield one
  entry per filename.

### 2. `lib/trail_discovery.py` — `_read_archived_unit`

**The race this guards (review finding, confirmed by reading the scan
order):** `archived_markdown_sources` yields every `.tar.zst` unit before any
`.tar.gz` unit. A gz unit's exclusion therefore reads its twin a **second**
time. A twin replaced between the two reads, now also holding a member its
first read lacked, would exclude that member's gz copy, and the owner would be
delivered by neither read. The fix is a scan-local fingerprint comparison that
reuses the SHA-256 the reader already computes. There are no persistent cache
fields, no archive lock and no scan retry.

- **Scan-local fingerprints:** `_iter_trail_frontmatter_records` keeps
  `zst_fingerprints: dict[Path, str]` for one scan and passes it to
  `_read_archived_unit`. After a `.tar.zst` unit is read **cleanly** — a cache
  hit, or a parse that left `unit_errors` empty — it records
  `zst_fingerprints[path] = sha`, the hex digest already computed from that
  open fd. A failed read (open error, hash error, any `unit_errors`) records
  nothing.
- **A `.tar.gz` unit, `twin = twin_of(path)`:**
  - **Opening the twin:**
    - `FileNotFoundError` and `twin not in zst_fingerprints` → no twin. The
      digest is the unit's bytes alone, and caching is as today (a standalone
      gz is unchanged).
    - `FileNotFoundError` but `twin in zst_fingerprints` → the twin vanished
      after its read: the "changed twin" route below.
    - Any other `OSError`, or a failure while hashing it → note it in
      `unit_errors` and read the unit with **no exclusion**, not cached.
  - **Twin open:** one pass over the twin's chunks feeds both the combined
    digest (unit bytes, `b"\0twin\0"`, twin bytes) and a standalone
    `hashlib.sha256` of the twin alone. Seek both fds back to 0.
    - **Match** (`standalone == zst_fingerprints.get(twin)`): the twin holds
      exactly the bytes this scan read cleanly. Look up the combined key in the
      cache. On a miss, `exclude = archive_iter.delivered_member_keys(twin,
      twin_fh, errors=unit_errors)`, then `iter_archive_file(path, fh,
      errors=unit_errors, exclude=exclude)`. Cache only when `unit_errors` is
      empty.
    - **No match** (a changed twin, one that appeared after the listing, or
      one whose earlier read failed so it has no fingerprint): note
      `"<twin>: changed or unread during the scan; <path> read without
      exclusion"` in `unit_errors`, so a diagnostic scan reports the
      uncertainty. Read the unit with **no exclusion**, skip the cache lookup,
      and do not cache (`unit_errors` is not empty). The result can be a
      duplicate owner, never a lost one.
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
- `website/content/docs/development/architecture.md` (`### lib/archive_scan.sh`,
  after the paragraph ending "so it reports each file once."): one sentence —
  the Python reader `lib/archive_iter.py` follows the same rule, and a file in
  a `.tar.zst` bundle hides its `.tar.gz` copy only when it was read in full,
  so a damaged `.tar.zst` bundle can yield a file twice but never loses it.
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
    content, `5000` → found. The same four ids through
    `find_bundled_markdown_by_ids` give the same answers with an empty
    `errors` map.
  - **Empty twin:** a zero-record `.tar.zst` → every gz member is yielded.
  - **Spelling:** zst members `./t150_a.md`, gz members `t150_a.md` → yielded
    once.
  - **Truncated zst member** (a zst stream cut inside `t150_a`'s body) with a
    readable gz `t150_a` → the gz copy is yielded and `errors` is non-empty.
  - **Unreadable zst twin** (garbage bytes) → every gz member is yielded, and
    the error is reported.
  - **Twin appears during the scan** (no re-read): a tree with
    `_b0/old0.tar.zst` (`t1_a`) and `_b0/old1.tar.gz` (`t150_a`). Take the
    first item of `iter_numbered_archives(errors=[...])` (the listing is done
    by then), create `_b0/old1.tar.zst` holding `t150_a`, then drain the rest.
    `t150_a` is still yielded from the gz, and `errors` names `old1.tar.zst` as
    having appeared during the scan. **Pre-fix control:** with a
    `delivered_member_keys` re-read fallback for twins not in `held`, `t150_a`
    is lost. Run it in a scratch copy and record the result.
  - The shell suite's large-listing case does not apply: Python has no argv
    path. Say so in a comment.
- **Same file, new `TestSingleBulkLookupEquivalence`** (concern 1). Each case
  runs `find_bundled_markdown_by_id(tid, errors=[...])` and
  `find_bundled_markdown_by_ids([tid, ...])`, with `raw=False` and `raw=True`,
  and asserts the same hit and the same "has errors" verdict per id:
  - corrupt `old.tar.zst` (garbage bytes) + valid `old.tar.gz` holding
    `t10_x`: both return the gz `t10_x`, **and both report the zst failure**
    for `10` (the bulk `errors` map has key `10`);
  - the same pair, id `11` held by neither: both `None` / not found, both with
    errors;
  - the numbered pair, the same shape (corrupt `_b0/old0.tar.zst`, `t20_y` in
    `_b0/old0.tar.gz`), as the control that already passes today;
  - a clean tree with a missing id: both `None`, no errors.
  - **Pre-fix control:** with `_iter_legacy` turned into one source over both
    archives, the corrupt-zst case must fail on the bulk side. Run it once in a
    scratch copy and record the result.
- **Same file, new `TestFirstPerTaskId`** (concern 2):
  - twin fixture: zst `t200_new.md` (a "new" body), gz `t200_old.md`, gz-only
    `t199_gz.md`, plus loose `t1_loose.md` and a loose child `t5/t5_1_kid.md`,
    plus a non-task `notes.md` inside the zst;
  - `iter_all_archived_markdown` still yields all of them, `t200_new.md` and
    `t200_old.md` both included (the filename contract);
  - `first_per_task_id(...)` yields `t1_loose`, `t5_1_kid`, `t200_new` (not
    `t200_old`), `t199_gz` and `notes.md`;
  - a loose `t200_x.md` before the bundles wins over both bundled copies;
  - `archived_task_id`: `t200_new.md` → `"200"`, `t5_1_kid.md` → `"5_1"`,
    `notes.md` → `None`.
- **`tests/test_aitask_stats_py.py`** (concern 2): a new test on the existing
  fixture adds `_b0/old0.tar.gz` holding a renamed `t2_renamed_task.md` (same
  id as the zst's `t2_old_task.md`, dated) and a gz-only, dated
  `t7_gzonly.md`. `collect_stats` totals rise by exactly one (for `t7`), not
  two. **Pre-fix control:** without the `first_per_task_id` wrapper, they rise
  by two.
- **`tests/test_history_data.py`** (concern 2): the same shape through
  `load_task_index_progressive`. `_merge_chunk` drops a bundled record that
  has no code-commit or archive-commit anchor, and `GitRepoTestBase` has no
  commits for ids `2` and `7`, so the test **supplies controlled commit maps**:
  `mock.patch.object(history_data, "_build_commit_map", return_value={"2":
  (<hash>, <iso date>, <msg>), "7": (...)})`, with `_build_archive_commit_map`
  patched to `{}`, on a fixture tree of its own (no git needed). The final
  index then holds exactly one row for `2`, named from the zst copy
  (`old_task`), and one for `7`. **Pre-fix control:** without
  `first_per_task_id`, it holds two rows for `2`. An assertion that rows for
  `2` and `7` **exist** comes first, so the test cannot pass vacuously on an
  index that dropped them.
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
    again;
  - **between-reads replacement, deterministic, cold and warm cache:**
    - Fixture: `_b0/old0.tar.zst` holds owner `t1_z` (`art:z`);
      `_b0/old0.tar.gz` holds owner `t2_g` (`art:g`). Both also hold
      `t3_shared.md`, the zst copy owning `art:s_new` and the gz copy
      `art:s_old`, so any fallback that skips the exclusion is visible as
      `art:s_old`.
    - **Unchanged warm diagnostic scan first (no hook):** a cold scan, then
      `reset_counts()`, then a second scan with `scan_errors=[]`. Assert:
      identical owners (`art:z`, `art:g`, `art:s_new`; never `art:s_old`);
      `scan_errors == []`; `(self.parses, self.decompressions) == (0, 0)`;
      and zero `delivered_member_keys` calls, counted by patching it the same
      way `_Base` patches `iter_archive_file`. This pins the fingerprint
      recorded on a clean zst **cache hit**: an implementation that records
      it only after a parse takes the mismatch route here and fails on the
      note, the re-parse and `art:s_old`.
    - Hook: wrap `archive_iter.archived_markdown_sources` (patched on
      `archive_iter`, which `trail_discovery` calls through the module) in a
      generator that passes units through. Just before it yields the
      `.tar.gz` unit, it atomically replaces `old0.tar.zst` (write to a temp
      file, `os.replace`) with a bundle holding `t1_z` **and** `t2_g`.
    - **Cold:** one diagnostic scan with the hook → `art:g` is discovered,
      `scan_errors` carries the "changed or unread during the scan" note for
      `old0.tar.zst`, and the owner cache has no entry for
      `archived:_b0/old0.tar.gz`.
    - **Warm:** restore the original zst, run a clean scan (both units
      cached), then run a scan with the hook. The zst is a cache hit
      (fingerprint of the old bytes), the gz unit sees a mismatching twin,
      skips the cache and the exclusion, and `art:g` is still discovered, with
      the same note (`art:s_old` may appear there too: that is the documented
      duplicate, never a loss).
    - **Pre-fix control:** against the unguarded design (exclusion from the
      twin re-read, no fingerprint check), `art:g` is missing in both runs.
      Run it in a scratch copy and record the result.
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
   - Same run, two more real-repo parity probes: `collect_stats(...)`'s
     `total_tasks` and the codebrowser history index's length and id set (final
     `load_task_index_progressive` chunk). They must be identical, because the
     measured archive has no duplicate id.
   - **The "before" values are captured first, before any edit** (the first
     implementation action), into the session scratchpad, from the untouched
     tree. Never stash or check out to get a baseline: the working tree carries
     other sessions' edits.

### Verification (child 2)

```bash
python3 -m pytest -q tests/test_archive_iter_consolidated.py tests/test_archive_iter_characterization.py \
  tests/test_trail_discovery.py tests/test_trail_discovery_cache.py tests/test_trail_discovery_sequencing.py \
  tests/test_sitrep_refresh.py tests/test_trail_links.py \
  tests/test_aitask_stats_py.py tests/test_history_data.py tests/test_history_progressive_reconcile.py \
  tests/test_frozen_fleet_dialog.py tests/test_relations_store.py
bash tests/run_all_python_tests.sh        # read only the final verdict line
(cd website && python3 check_links.py --build)
```

Work stays on the current branch (`main`). Every commit names its paths: the
working tree carries other sessions' uncommitted edits.

After review, Step 9 (Post-Implementation) archives this child and then the
parent t2517 (its last child).

## Implementation progress (2026-12-21)

All steps §1–§5 and the post-phase are done.

- **§1 `archive_iter.py`:** done. One deviation in shape, not behaviour:
  `_read_bundles` is backed by a small `_TwinReader` class, because
  `iter_all_archived_markdown` interleaves loose units with bundle units and
  needs the same `held` map across them. A `.tar.zst`'s delivered set is
  registered in `held` before its read and filled in place, so a consumer that
  stops early still leaves exactly the delivered keys. `_iter_legacy` is
  deleted, as planned.
- **§1b:** done. `history_data._extract_task_id_from_filename` delegates to
  `archived_task_id`. `iter_archived_frontmatter` is no longer imported by
  `history_data`.
- **§2 trail discovery:** done as planned. The twin-change note is
  `"<twin>: changed or unread during the scan; <gz name> read without
  exclusion"`.
- **§3 sitrep:** done. `checked_glob` is still imported (the rank-0 scan uses
  it).
- **§4 docs:** done. task-format.md: "every archive reader in the framework,
  in the shell libraries and in Python, reads both". architecture.md: one
  sentence after the iteration paragraph.
- **§5 tests:** done. Test-only deviation: the trail hook compares resolved
  paths (the scan yields cwd-relative paths), and each replacement test
  asserts the hook fired exactly once, so it cannot pass vacuously.

### Pre-fix controls (scratch copies, recorded)

| control | result |
|---|---|
| bulk lookup with both legacy archives as one source | fails only `test_corrupt_legacy_zst_and_a_legacy_gz_hit` |
| `_TwinReader` with a `delivered_member_keys` re-read for an unheld twin | fails only `test_a_twin_that_appears_during_the_scan_hides_nothing` |
| HEAD `archive_iter.py` under the new tests | 13 new tests fail (twin rule, bulk/legacy, `first_per_task_id`) |
| stats / history without `first_per_task_id` | stats `7 != 6`; history ids `['2', '2', '7']` |
| trail: exclusion without the fingerprint check | fails both between-reads replacement tests (cold, warm) |
| trail: no fingerprint recorded on a zst cache hit | fails only `test_an_unchanged_warm_twin_is_served_from_the_cache` |
| trail: cache key over the unit's own bytes (`trail_cache_twin_mutant`) | fails only `test_a_twin_rewrite_is_a_cache_miss_for_the_gz_unit` |

In the scratch copies, `EmptyDiscoveryTests` also failed for every variant,
real code included: it imports the sibling module `test_trail_discovery`,
which the copy lacked. It passes in the real tree.

### Real-repo parity (post-phase)

Probe: `/tmp/claude-1000/s/095432671542/scratchpad/parity_probe.py`, run with
a fresh `AIT_TRAIL_CACHE_DIR` for each run. The "before" values were captured
before any edit. The before and after JSON documents are byte-identical:
25 trail owner records with no scan errors, `collect_stats().total_tasks` 2735,
and a history index of 2585 rows with the same id set.

## Post-Review Changes

### Change Request 1 (2026-12-21 22:10)
- **Requested by user:** two review concerns. (high) `.tar.gz` twin records
  newly reach `trail_discovery._owner_records`, which iterated `artifacts`
  unchecked: `artifacts: 1` raised `TypeError` and aborted `discover_trails`,
  with or without `scan_errors`. (low) `TestFirstPerTaskId` put ids 200/199 in
  the foreign bundle `_b2/old2`, outside the precedence `first_per_task_id`
  documents.
- **Verified:** both CONFIRMED. The crash is the same for loose and `.tar.zst`
  records at HEAD (pre-existing), but this change newly exposes `.tar.gz` twin
  records to it. `archive_path_for_id(200)` is `_b0/old2.tar.zst`.
- **Changes made:**
  - `_owner_records` returns `None` when `artifacts` is set but is not a list
    (empty and missing values stay "no owners", as before). An archived member
    with such a value is noted as `"<member>: artifacts is not a list"` in
    `unit_errors`: its records are skipped, the unit's other records still
    count, and the unit is not cached, so every diagnostic scan reports it. An
    active task with such a value takes the existing unreadable route (listed
    in `unreadable`, not cached). On the real repo every `artifacts` value is a
    list or empty (4 archived lists, 1 `None`, 21 active lists), so nothing
    there changes.
  - New `TwinUnitTests` regressions: a mixed malformed/healthy gz twin
    (best-effort scan, then two diagnostic rescans), and the active-task
    route. **Pre-fix control:** without the list check, both fail with
    `TypeError: 'int' object is not iterable`.
  - `TestFirstPerTaskId` now uses the canonical `_b0/old2.tar.{zst,gz}` with a
    same-bundle gz-only id 201, plus `test_the_filter_agrees_with_the_lookup`
    (ids 1, 5_1, 200, 201), which asserts the lookup agrees before the loose
    override test.
- **Parity re-run:** the original baseline no longer matched (+1 stats task,
  +1 history row, both t2524_2, archived by another session at 21:38 after the
  baseline). Re-ran the probe with the HEAD code (`git archive HEAD
  .aitask-scripts`) and with the working code on the same current data:
  byte-identical (25 owners, no scan errors, stats 2736, history 2586).
- **Files affected:** `.aitask-scripts/lib/trail_discovery.py`,
  `tests/test_trail_discovery_cache.py`,
  `tests/test_archive_iter_consolidated.py`.

### Change Request 2 (2026-12-21 22:30)
- **Requested by user:** (low, pre-existing) `meta.get("artifacts") or []`
  turned an explicit `false` / `0` into an empty list before the type check,
  so such a value was cached silently, cold and warm, for active and archived
  tasks.
- **Verified:** CONFIRMED (also `""`). Fixed here rather than in a follow-up:
  the fix is two lines, and the real repo holds only lists and `None`, so it
  changes nothing there.
- **Changes made:** only a missing or null `artifacts` means "no owners";
  every other non-list value, falsy ones included, takes the malformed route
  from Change Request 1. Tests: the active regression now covers `1`, `false`,
  `0` and `""` over a cold and a warm scan; new
  `test_falsy_non_list_archived_artifacts_are_reported` (`false`, `0`, `""` in
  a gz twin, cold and warm); new `test_missing_null_and_empty_artifacts_mean_no_owners`
  (absent, `artifacts:` and `[]` stay cached and unreported). **Pre-fix
  control:** with `or []` restored, exactly the two falsy-value tests fail.
- **Re-verified:** targeted set 586 passed; current-data parity with the HEAD
  code byte-identical (25 owners, no scan errors, stats 2736, history 2586).
- **Files affected:** `.aitask-scripts/lib/trail_discovery.py`,
  `tests/test_trail_discovery_cache.py`.

## Risk

### Code-health risk: low
- The trail-discovery owner cache could serve stale records for a `.tar.gz` twin unit if its key missed the twin's bytes · severity: low (residual — addressed by inline post-phase trail_cache_twin_mutant; medium without it) · → mitigation: inline post-phase trail_cache_twin_mutant

- Reading both legacy archives as one source would drop a corrupt `old.tar.zst`'s failure from the bulk lookup's per-id errors, turning an "unreadable" frozen-fleet body into a possibly stale one · severity: low (designed out in §1: one archive per source, pinned by `TestSingleBulkLookupEquivalence` with a pre-fix control) · → mitigation: none (main-body design + test)
- Counting consumers would count a renamed twin record twice · severity: low (designed out in §1b: `first_per_task_id` in stats and history, with pre-fix-controlled tests and a real-repo parity probe) · → mitigation: none (main-body design + test)
- A `.tar.zst` replaced between its own read and a gz unit's exclusion read could hide an owner that neither read delivered · severity: low (designed out: §2 scan-local fingerprint match before any exclusion or cache reuse, and §1 `_read_bundles` uses only the delivered keys it holds, with no re-read; pinned by the deterministic cold/warm replacement test and the appeared-twin test, each with a pre-fix control) · → mitigation: none (main-body design + test)
- The by-id filter keeps the first copy in iteration order, which can differ from the lookup's answer only for a copy held in a foreign bundle; no writer produces one · severity: low · → mitigation: none (boundary stated in the docstring)

(Reassessed after the inline mitigation: the level was medium before it was added, and is low with it. Re-evaluated at plan verification on 2026-12-21: the additions found then — the bulk lookup's legacy read and the architecture-page sentence — add no new risk; mitigation re-confirmed by the user. Re-evaluated again after plan review: the bulk-lookup and per-task-count findings are fixed in the main body (§1, §1b), which widens the blast radius to `stats_data.py` and `codebrowser/history_data.py`; each change carries a pre-fix control and a real-repo parity probe, so the level stays low. No new mitigation candidate was proposed: the new bullets are covered by main-body steps. Third review round: the between-reads twin replacement is fixed in the main body within the scope the reviewer set (a scan-local fingerprint comparison, no re-read in the ordinary reader, a targeted regression; no persistent cache fields, locks or retries), and the history test now supplies controlled commit maps. Levels unchanged.)

### Goal-achievement risk: low
- None identified.

### Planned mitigations
- timing: post-phase | name: trail_cache_twin_mutant | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — owner-cache key for twin units | desc: red fixture fails against a gz-bytes-only key mutant, and real-repo trail owner records match before and after with cold caches

## Final Implementation Notes
- **Actual work done:** all of §1–§5 and the post-phase, as planned.
  - `lib/archive_iter.py` reads each numbered `.tar.zst`, its `.tar.gz` twin,
    then `old.tar.zst` and `old.tar.gz`. A `.tar.gz` member is skipped only when
    the twin delivered its key (leading `./` stripped) in full. Lookups and the
    bulk lookup read one archive per source.
  - New public helpers: `twin_of`, `delivered_member_keys`, `archived_task_id`,
    `first_per_task_id`.
  - `stats_data` and `codebrowser/history_data` count one record per task id.
  - `trail_discovery` keys a `.tar.gz` twin unit on both twins' bytes, and uses
    the exclusion only when the twin matches the fingerprint of a clean
    `.tar.zst` read in the same scan.
  - The sitrep `.tar.gz` workaround is removed.
  - Docs: task-format.md and architecture.md.
- **Deviations from plan:**
  - `_read_bundles` is backed by a small `_TwinReader` class, shared with
    `iter_all_archived_markdown`.
  - `_iter_legacy` is deleted.
  - In review (Change Requests 1 and 2), `trail_discovery._owner_records`
    gained validation of the `artifacts` field: only a missing or null value
    means "no owners", and any other non-list value is reported and skipped.
  - `TestFirstPerTaskId` moved to the canonical bundle.
- **Issues encountered:**
  - The trail replacement hook first never fired, because the scan yields
    cwd-relative paths. It now compares resolved paths and asserts that it
    fired.
  - Scratch pre-fix copies need `aidocs/implementation_trail_examples/` and the
    sibling module `test_trail_discovery.py`.
  - The real-repo parity baseline went stale mid-task: another session
    archived t2524_2. Parity was re-established by running the HEAD code and
    the working code on the same current data, which gave byte-identical
    results.
  - The first full suite run failed on an unrelated flaky test (see below).
    The next two runs PASSED.
- **Key decisions:**
  - Lookups need no exclusion: an id still unfound after its `.tar.zst` was
    read has no member there to share.
  - Dedupe comes before frontmatter parsing in history, so an authoritative
    copy that does not parse drops the task instead of falling back to a stale
    copy.
  - The documentation claim check corrected my own "can make a file appear
    twice" wording in architecture.md and in the module docstring. In
    `archive_iter` a damaged `.tar.zst` member is never delivered, so its gz
    copy is read once. Only a unit consumer that reads a `.tar.gz` without
    exclusion (trail discovery, for a twin it cannot vouch for) can see a file
    twice.
- **Documentation review:**
  - `website/content/docs/development/architecture.md` (advanced): level=ok,
    prose=ok, reader=not-run(not-beginner), claims=ok (one claim corrected,
    as above).
  - `website/content/docs/development/task-format.md` (advanced): level=ok,
    prose=ok, reader=not-run(not-beginner), claims=ok. "Every archive reader"
    was checked against the relations readers, sitrep, the monitor and
    parallel-admission.
  - No unresolved findings. Three other sessions' dirty pages were excluded by
    the user (task-management.md, skills/aitask-shadow.md,
    workflows/shadow-agent.md).
- **Upstream defects identified:**
  - `tests/test_frozenagent_app.py:2897` —
    `QuitClosesStandinTests.test_a_refused_close_settles_through_the_scheduled_timer`
    is flaky. It raises `textual.css.query.NoMatches: '#fa-header'` on
    `_ViewerScreen()` when queried before mount, and failed about 1 in 3 runs
    in isolation. It imports none of this task's modules.
- **Notes for sibling tasks:** this is the last child of t2517.
  - For Python code reading archives, use `archive_iter`: iterators keep one
    entry per FILENAME; wrap them in `first_per_task_id` to count tasks.
  - `archived_markdown_sources` now yields `.tar.gz` twin units. A per-unit
    consumer must apply the exclusion itself (`delivered_member_keys`) or rank
    the copies.
  - The trail cache's twin fingerprint map is scan-local by design: no
    persistent fields, locks or retries.
