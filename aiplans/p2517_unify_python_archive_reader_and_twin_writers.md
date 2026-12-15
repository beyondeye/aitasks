---
Task: t2517_unify_python_archive_reader_and_twin_writers.md
Base branch: main
Output branch: main
---

# t2517 — The twin read rule in the Python reader, and writers that stop creating or damaging twins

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

## Parent-level steps (this session, after approval)

1. Create the two children with the Batch Task Creation Procedure:
   - `--parent 2517`, type `bug`, labels `documentation`, `--gates "risk_evaluated"`;
   - child 2 keeps the default dependency on child 1 (writers first);
   - descriptions per the Child Task Documentation Requirements, copied from the
     sections below.
2. Write `aiplans/p2517/p2517_1_*.md` and `p2517_2_*.md` from the sections below,
   and commit them with `aitask_task_commit.sh`, naming every file.
3. Revert the parent to `Ready` (`--assigned-to "" --plan-approved-at ""`) and
   release its lock (`lock-release.md`).
4. Run the child checkpoint (start child 1 or stop).

---

## Child t2517_1 — Shell writers, atomic publication, and the revert lookup

**Precedence every writer applies** is the read rule: a loose archived file >
numbered `.tar.zst` > numbered `.tar.gz` > `old.tar.zst` > `old.tar.gz`.

**One build rule for every bundle rebuild (the layer stack).** A rebuilt bundle
is built from **layers**, highest precedence first, through one helper
(`_archive_stack_dirs`, below):
- the **highest layer is copied whole**;
- **every lower layer contributes only its `MERGE` members**, meaning members
  whose key and record id appear in **no** higher layer. `DUP` and `AMBIG`
  members never enter the stack.

No writer ever copies a lower layer whole (`cp -R`) over or under a higher one.
That shortcut is how a retained `AMBIG` record re-enters a bundle later. A
lower-layer archive that held an `AMBIG` member is never deleted by the run.

**Where the layers come from:**
- **zip_old archive:** loose new files are copied over the stack afterwards,
  as today. The loose-over-bundle renamed case is a pre-existing upstream
  defect, listed below.
- **Rebucket:** a record moving out of `old.tar.gz` is first filtered against
  `old.tar.zst`, which stays behind and outranks it.

**Failure rule for every writer:** every staging step (`mkdir`, extract, `cp`)
and the publication are checked explicitly with `|| return 1` or
`|| { warn …; FAILED…; }`. Errexit is never relied on, because these functions
run inside `$( )` and nested subshells. Nothing is deleted (loose sources,
`.tar.gz` twins, legacy sources) until the new bundle has been published.

### 1. `lib/archive_utils.sh` — two shared helpers

- **`_archive_publish_dir <src_dir> <target.tar.zst>`** — atomic publish:
  1. `mkdir -p` the target's directory.
  2. `tmp="<dir>/.<stem>.tmp.$$.tar.zst"`, where `<stem>` is the target's
     basename without `.tar.zst` (e.g. `.old1.tmp.4242.tar.zst`).
     - It is a sibling, so the final `mv` is a rename.
     - It keeps the `.tar.zst` suffix, so any suffix-dispatching reader treats
       it as zstd. (`_archive_list` reads a `….tar.zst.tmp.N` name as gzip and
       fails.)
     - Its leading `.` keeps it out of every `_b*/old*.tar.zst` glob, bash and
       Python `fnmatch` alike, including `zip_old`'s `task_git add`.
  3. `tar -cf - -C src . | zstd -q -f -o "$tmp"`. Both `PIPESTATUS` entries
     must be 0.
  4. **List the temp explicitly as zstd**, never through suffix dispatch, and
     check the status:
     `actual=$(set -o pipefail; zstd -dc "$tmp" | tar -tf -) || fail`.
  5. The listing must name **exactly** the regular files under `src`:
     - expected: `(cd src && find . -type f)` with the leading `./` stripped,
       then `LC_ALL=C sort`;
     - actual: the listing with leading `./` stripped, dropping entries that
       end in `/` and empty lines, then sorted;
     - the two must be equal. This catches a truncated pipeline that still
       lists cleanly.
  6. `mv -f "$tmp" "$target"`.
  - On any failure: `rm -f "$tmp"`, leave `target` byte-identical, and return 1.
  - It stays bash-3-safe. Listings are compared as `$( )` captures and are
    never passed through argv or the environment.
- **`_archive_list_checked <archive>`** — lists an archive by its real format
  (`.tar.zst` → `zstd -dc | tar -tf -`, else `tar -tzf`) under
  `set -o pipefail` in its own subshell. It returns non-zero on any failure, so
  callers never trust a partial listing.
- **`_archive_extract_checked <archive> <dir>`** — the same format dispatch,
  extracting under `set -o pipefail`, and non-zero on any failure. Every writer
  extracts each archive into **its own** fresh dir with it, so a failed or
  partial extraction never reaches a stack.
- **`_archive_stack_dirs <stage_dir> <dir_highest> [<dir_lower> ...]`** — the
  layer stack:
  - it copies `dir_highest` whole into `stage_dir`;
  - for each lower dir, in order, it classifies the dir's files (relative paths
    from `find -type f`) against the union of the files of **every** higher dir
    with `_archive_classify_lower`, then copies only the `MERGE` files,
    `mkdir -p` + `cp` each, checked;
  - it sets `_AIT_STACK_AMBIG` to one line per `AMBIG` member,
    `<layer index>\t<path>\t<id>\t<the higher path holding that id>`, and
    `_AIT_STACK_AMBIG_LAYERS` to the indices of the layers that had any;
  - it returns 1 on any copy or classification failure.

  An empty highest layer (an empty dir) is allowed: then the first lower layer
  is all `MERGE`. Callers call it directly, never inside `$( )`, so the two
  variables survive. Callers map layer indices back to their archives for the
  warning and the keep-don't-delete decision.
- **`_archive_classify_lower <higher_listing> <lower_listing>`** — the
  **record-identity** check every twin/legacy merge runs. A record is
  identified by its **task/plan id**, never by its member name: a renamed task
  keeps its id under a new filename.
  - Both listings are passed as variables and fed to awk through
    `<(printf '%s\n' "$var")`. `printf` is a builtin, so the listings never
    reach argv or the environment.
  - The member key is the name with leading `./` stripped.
  - The record id comes from that key:
    - `<p><N>/<p><N>_<M>_*.md` → `<p><N>_<M>`;
    - a top-level `<p><N>_<M>_*.md` (a stray child) → `<p><N>_<M>`;
    - otherwise a top-level `<p><N>_*.md` → `<p><N>`;
    - `<p>` is `t` or `p`, so task and plan ids never collide;
    - a non-record member (no id) is classified by key alone.
  - Each lower member gets one line, `<class>\t<member as spelled>`:
    - **`MERGE`** — no higher member has its key or its id, so it moves or
      merges.
    - **`DUP`** — a higher member has the same key. The higher copy wins and
      this copy is never read, so dropping it is safe.
    - **`AMBIG`** — a higher member has the same id under a **different**
      name. Merging it would put two records for one id in one bundle (or two
      loose files on unpack), and could change which record a lookup returns.
      It is **never** merged or moved, and the archive holding it is **never
      deleted** by this run. The writer warns and names each ambiguous id and
      both filenames.
- **`archive_writer_lock_dir <archived_dir> [<other_archived_dir> ...]`** —
  derives the lock path from the **canonical archive data store**, never from
  the script's checkout.
  1. Canonicalize each archived dir: `(cd "$d" && pwd -P)`, with symlinks
     resolved. A dir that does not exist yet is resolved through its nearest
     existing ancestor (such as `aiplans/`). From a linked checkout,
     `aitasks/archived` resolves through the `.aitask-data` symlink into the
     main checkout's data worktree.
  2. Find the store's git admin dir:
     `git -C "<canon>" rev-parse --absolute-git-dir`, canonicalized with
     `pwd -P`. This is the same physical dir that `_ait_data_gitdir` returns
     and the pull mutex uses.
  3. Every given archived dir must resolve to the **same** admin dir. zip-old
     and migrate pass both the task and the plan archive. If they differ →
     return 1, and the caller `die`s with "task and plan archives live in
     different repositories — not supported". One lock is never split in two.
  4. Echo `<admin dir>/aitask-archive-writers.lock`.
  - **No git repo** (`rev-parse` fails): fall back to `ait_lock_dir
    "archive_writers_<cksum of the canonical task archived dir>"`. Without git
    there is no linked-worktree layout to share. This is said in the comment.
  - `AITASKS_LOCK_DIR` does not apply, as with the pull mutex: the lock lives
    with the data it protects, so a test needs no override and every checkout
    of one store meets in one place.
- **`archive_writer_lock_acquire <label> <archived_dir>...` /
  `archive_writer_lock_release`** — one lock for every bundle writer.
  - It reuses `lib/stale_lock.sh` unchanged:
    `dir="$(archive_writer_lock_dir …)"`, then
    `stale_lock_acquire "$dir" 3 0.2 "$label" "$_STALE_LOCK_GC_WINDOW_DEFAULT"`.
  - It copies the token into its own private slot,
    `_AIT_ARCHIVE_LOCK_DIR` / `_AIT_ARCHIVE_LOCK_TOKEN`, immediately, as
    `ait_pull_mutex_acquire` does. A later lock taken in the same process (for
    example during zip-old's commit) cannot then overwrite it.
  - It returns 1 when `stale_lock_acquire` is not defined (the caller did not
    source `task_utils.sh`) or the lock is held. The caller then `die`s with
    `"another archive writer (zip-old, zip-old unpack or migrate-archives) is
    running — retry when it finishes"` plus `stale_lock_describe`.
  - **Coverage:** the lock is taken in the main script process, never inside
    `$( )`, as `stale_lock.sh` requires:
    - before the first archive read of a write run;
    - released after the last cleanup step: the `.tar.gz` / loose / legacy
      deletion and, for zip-old, the commit.
  - The whole read → stage → publish → cleanup sequence is therefore inside it.
    `--dry-run` takes no lock: it writes nothing.
  - A writer that dies while holding the lock leaves it to the dead-pid
    reclaim, invariant 3 of `stale_lock.sh`. A live holder is never displaced.
  - **Linked checkouts are covered:** the main checkout and every
    `--link-worktree`'d checkout resolve to one lock path, even when each runs
    its own copy of the scripts.
  - **Remaining boundary,** said in the comment: a writer from a version older
    than this change takes no lock at all (the rolling-upgrade case
    `stale_lock.sh` already documents).
- **Test seam `AIT_ARCHIVE_WRITER_HOOK`** (unset = no-op, documented as
  test-only). Every writer calls it as `<cmd> <phase>`:
  - at `after_read`, once all inputs are extracted and before any publish;
  - at `after_publish`, after the bundle is published and before any cleanup.

  A non-zero hook status makes the writer exit 99 at once, leaving the lock to
  the dead-pid reclaim. This simulates an interruption at that point.
- **`archive_parent_member_regex <prefix> <id>`** — an ERE that matches only a
  parent record at the archive's top level:
  `^(\./)*<p><id>_([^0-9/][^/]*|[0-9]+([^0-9_/][^/]*)?)\.md$`.
  - It does **not** match `<p><id>/<p><id>_1_x.md`, nor a top-level child name
    `<p><id>_1_x.md`.
  - It does match names like `t150_3d_render.md` and `t150_12.md`.
  - Python's parent rule (`_is_child_filename`) excludes the same names.
- **`archive_child_member_regex <prefix> <parent> <child>`**:
  `(^|/)<p><parent>/<p><parent>_<child>_[^/]*\.md$`.
- Group tests for the helpers go in `tests/test_archive_utils.sh` (new Group M):
  - publish success, with a real `.tar.zst` temp that verifies. This is the
    regression for the suffix-dispatch trap: a pre-fix variant using a
    `.tar.zst.tmp.N` name is rejected;
  - the original kept when packing fails;
  - a missing staged file is detected;
  - the two regexes match and do not match the names above;
  - `_archive_classify_lower`:
    - `MERGE` / `DUP` / `AMBIG` for the parent, child and `./`-spelling cases;
    - a non-record member is classified by key alone;
    - an empty higher listing makes every member `MERGE`;
    - a higher listing over 128 KiB still works, showing the listings are not
      passed through argv;
  - `_archive_list_checked` and `_archive_extract_checked` fail on a truncated
    archive;
  - `_archive_stack_dirs` with three layers: the highest copied whole, a middle
    layer's `MERGE`/`DUP`/`AMBIG`, a lowest layer classified against **both**
    higher layers, and an empty highest layer;
  - `_AIT_STACK_AMBIG` / `_AIT_STACK_AMBIG_LAYERS` contents.

### 2. `aitask_migrate_archives.sh`

- **`main`:** after `assert_task_data_writable`, and only without `--dry-run`,
  call `archive_writer_lock_acquire "migrate-archives" "$TASK_ARCHIVED_DIR"
  "$PLAN_ARCHIVED_DIR"` (`|| die …`) before the
  numbered loop. Release it after `print_summary`, before the `FAILED` exit.
  The conversions, the rebuckets and every source deletion all run under it.
- **`convert_numbered_archive`:** merge, never skip-and-delete.
  - Remove the `if [[ -f "$target" ]]` skip block (l.122-127).
  - Extract the gz into `gz/`, and the target `.tar.zst` (if it exists) into
    `zst/`, each with `_archive_extract_checked`. A failure → `FAILED`, and
    nothing changes.
  - Stack: `_archive_stack_dirs stage zst gz`. Without a target, the stack is
    `stage <empty> gz`, which is all `MERGE` and equals today's conversion.
  - Publish with `_archive_publish_dir stage "$target"`.
  - After a successful publish, `delete_source_if_requested`, **unless the gz
    layer had an `AMBIG`**. Then the `.tar.gz` is kept, even with
    `--delete-old`, and a warning names each ambiguous id with both filenames.
  - Any failure: `warn`, `FAILED+=1`, the source is kept and the target is
    unchanged.
  - Messages:
    - dry run with an existing target: `Would merge numbered archive into
      existing target: …`;
    - success with an existing target: `Merged numbered archive into existing
      target: …`, counted in `CONVERTED`;
    - the no-target text is unchanged.
- **`rebucket_legacy_archive`:** a legacy record moves only when no record
  outranks it.
  - It rebuckets `old.tar.gz`, which is outranked by `old.tar.zst` and by every
    numbered bundle. Moving a record into a numbered bundle promotes it above
    `old.tar.zst`, so a record that some higher copy (same name or same id)
    already covers must **not** move.
  - **Extraction, fail closed:** every archive below is extracted with
    `_archive_extract_checked` before anything is published. Any failure →
    `warn`, `FAILED+=1`, and nothing is rebucketed or deleted: a partial read
    cannot prove what outranks what.
  - **Step A, filter against `old.tar.zst`**, which is not part of any numbered
    bundle but outranks `old.tar.gz`:
    - extract `old.tar.gz` into `legacy_gz/` and `old.tar.zst` (if present) into
      `legacy_zst/`, each with `_archive_extract_checked`;
    - classify `legacy_gz`'s files against `legacy_zst`'s files (both from
      `find -type f`, relative) with `_archive_classify_lower`, the same
      classifier the stack uses;
    - only the gz `MERGE` files move on. `legacy_zst` itself is never moved or
      rewritten; gz `AMBIG`/`DUP` members do not move.
  - **Step B, group** the surviving gz files by target bundle into
    `staged/<bundle>/`, as today.
  - **Step C, build each bundle with one stack:**
    `_archive_stack_dirs build_<bundle> num_zst num_gz staged/<bundle>`.
    - `num_zst` is the numbered `.tar.zst`, extracted.
    - `num_gz` is its `.tar.gz` twin, extracted, or an empty dir when absent.
    - The twin is therefore filtered against the `.tar.zst`: a renamed record
      it kept after a convert-phase `AMBIG` stays out, and **no layer is copied
      whole except the `.tar.zst`**.
    - The legacy layer is filtered against both numbered layers.
    - The refusal for a numbered `.tar.gz` **without** a `.tar.zst` stays.
  - **Step D, AMBIG handling:**
    - `AMBIG` in the legacy layer (step A or C) → `old.tar.gz` is kept;
    - `AMBIG` in the `num_gz` layer → warn only. Rebucket never deletes a
      numbered `.tar.gz`, and the convert phase already kept it.
  - **Publish** each bundle with `_archive_publish_dir`.
  - **Delete the legacy source** (`--delete-old`) only when every bundle
    published **and** the legacy layer had no `AMBIG`, in step A or C. With
    one, warn with each id and both filenames, and keep `old.tar.gz`.
  - Nothing to move (all `DUP`/`AMBIG`) → `info "… nothing to rebucket"`; the
    same deletion rule applies.
  - `legacy_targets_from_archive` (dry run) applies the same classification, so
    the preview names only the real targets and the ambiguous ids.

### 3. `aitask_zip_old.sh` — `_archive_single_bundle` and `archive_files`

- Temp layout: `stage/` (what gets archived), with `zst/` and `gz/` as separate
  extraction dirs (`_archive_extract_checked`).
- The four input cases for the existing bundle pair at `archive_path`:

  | existing `.tar.zst` | `.tar.gz` (`${archive_path%.tar.zst}.tar.gz`) | stack | gz afterwards |
  |---|---|---|---|
  | absent | absent | empty | — |
  | readable | absent | `zst` | — |
  | absent | readable | `<empty> gz`, all `MERGE` | **removed after publish** |
  | readable | readable | `zst gz` | removed after publish unless the gz layer had an `AMBIG` |

  - **The gz-only row** is what stops a new `.tar.zst` from appearing beside an
    existing `.tar.gz`: the gz records go into the new bundle, which is
    verified before the gz is removed.
  - **A `.tar.gz` that fails to extract** is left in place and not merged, with
    a warning; the readers still read it. Its row then reads as "absent".
  - **A `.tar.zst` that fails to extract (corrupt)** is **left in place**, and
    `corrupt_old=true`:
    - its partial extraction never reaches the stack, and a gz twin is left
      untouched and not merged, because there is no readable higher layer to
      classify it against;
    - there is no `mv` to `.bak` any more: today that `mv` empties the live
      path before the pack, and it overwrites an existing `.bak`.
- Set `merged_gz=true` only for the rows marked "removed".
- **New loose files:** `mkdir -p` and `cp` each one into `stage/`, each checked
  (`|| return 1`). They win. Replace `((count++))` with `count=$((count + 1))`.
- **Corrupt original, backup before publish:** when `corrupt_old`, `cp -p`
  the live bytes to the first free name of `<archive>.bak`, `<archive>.bak.1`,
  `<archive>.bak.2`, …. An existing backup is never overwritten. The copy is
  checked (`|| return 1`), and the live file is untouched.
- **Publish** with `_archive_publish_dir stage "$archive_path"`. On failure,
  `rm -f` only the backup this run just made and `return 1`. The live path
  still holds the original bytes, and earlier backups are unchanged.
- **Only then:**
  - `rm -f` the `.tar.gz` if `merged_gz`;
  - remove the loose originals, with each `rm` checked;
  - `echo "$count"`.
- **The lock in `main`:**
  - **Archive run (not dry-run):** `archive_writer_lock_acquire "zip-old"
    "$TASK_ARCHIVED_DIR" "$PLAN_ARCHIVED_DIR"` before `collect_files_to_archive`
    reads anything. Released after the git commit step, or after the
    `--no-commit` notice.
  - **Unpack branch:** `archive_writer_lock_acquire "zip-old unpack" …`, with
    the same dirs, before `cmd_unpack`, released after it returns.
- **Callers propagate the failure:**
  - in `archive_files`: `cnt=$(_archive_single_bundle …) || { warn "…"; return 1; }`;
  - in `main`, both `tasks_archived=$(archive_files …)` and the plans call get
    `|| die "zip-old: bundle write failed — nothing committed; earlier bundles
    in this run were written and their loose files removed"`. This prevents a
    commit after a failure.

### 4. `aitask_zip_old.sh` — `cmd_unpack`: one logical bundle per location

For each `base_dir`, walk two locations in read-rule order:
- the numbered pair (`archive_path_for_id`, and its `.tar.gz`);
- the legacy pair (`old.tar.zst`, `old.tar.gz`).

For one location:
1. **Preflight, fail closed.** List each existing archive of the pair with
   `_archive_list_checked`, then match the existing family pattern against the
   listing.
   - **A listing failure → `die`**, naming the archive. Do not fall through to
     the next location: an unreadable higher-ranked archive may hold the
     authoritative record, so restoring a lower copy could restore a stale one.
     Nothing is extracted, copied, rewritten or deleted.
   - Only a **successful listing with no match** for both archives moves on to
     the next location. This is the one non-match that proves absence.
2. Extract the `.tar.zst` (if present) into `zst/` and the `.tar.gz` (if
   present) into `gz/` with `_archive_extract_checked`.
   - **Any extraction failure → `die`** before anything is copied or rewritten.
   - Stack: `_archive_stack_dirs merged zst gz`, where an absent archive is an
     empty dir. A failure → `die`.
   - `AMBIG` gz members are never restored. Restoring one would leave two loose
     files for one id, which `resolve_task_file` rejects. The `.tar.gz` holding
     them is kept, untouched, and the warning names each id and both filenames.
3. **Decide every id first, read-only.** Nothing on disk changes in this step;
   it works on the temp extractions only.
   - **Record ids are collected from both raw extractions, `zst/` and `gz/`,**
     not from `merged/`. The stack has already dropped same-name gz copies as
     `DUP`, and a conflict must see every copy that the pair holds. Ids use the
     same rule as `_archive_classify_lower`.
   - For each id, find the **existing loose records** at the restore location,
     **by id, not by name**, so renamed files count:
     - a parent id `<p><N>`: `$base_dir/<p><N>_*.md`, excluding child names;
     - a child id `<p><N>_<M>`: `$base_dir/<p><N>/<p><N>_<M>_*.md`.
   - The **winner** for an id is its record in `merged/` (the zst copy, or the
     gz copy when the zst has none). gz `AMBIG` copies are never winners: they
     stay in the kept `.tar.gz` (step 2).

   | loose records for the id | winners in `merged/` | decision |
   |---|---|---|
   | 0 | exactly 1 | **restore** the winner |
   | 1, same name as the winner | exactly 1 | **keep** the loose bytes, never overwritten; the winner is dropped from `merged/` (the loose file outranks it, so it is never read); `LOOSE_KEPT:<path>` |
   | 1, different name from the winner | any | **conflict** (`renamed`) |
   | 2 or more | any | **conflict** (`loose`) |
   | any | 2 or more (one archive holds two names for the id) | **conflict** (`archive`) |

4. **Any conflict → the location is left exactly as it was.**
   - No loose file is written, no archive is rewritten, and no `.tar.gz` is
     deleted. Both archives stay byte-identical, so every source copy, the gz
     `DUP` copies included, is still there for a manual resolution.
   - For each conflicted id, print
     `UNPACK_CONFLICT:<id>|<kind>|<loose paths>|<archive>:<member> …`, listing
     every copy in both archives.
   - `found=true`: a lower location is never consulted. Skip steps 5-6. The
     command exits 1 at the end.
   - **Scope:** the guarantee covers this location's pair only. `cmd_unpack`
     goes on to the next `base_dir`. A task-pair restore that already completed
     stays, and so does a plan-pair restore that follows. The exit is 1 if any
     pair conflicted.
   - A test variant has a clean task pair and a conflicted plan pair. Expect
     `UNPACKED_TASK:`, then `UNPACK_CONFLICT:p50|…`, exit 1, and the plan pair
     byte-identical.
5. **Restore** (only when there is no conflict). For each id decided
   **restore**:
   - **Atomic loose publish:** `cp -p` the winner to the sibling
     `.<name>.tmp.$$`, checked. Re-check that no loose record for the id
     appeared, then `mv -n` the temp to the destination, then verify that the
     temp is gone and `cmp` the destination with the winner. Any failure →
     `rm -f` the temp and `die`, with the bundles still unchanged.
   - Remove the winner from `merged/` and print `UNPACKED_TASK:` /
     `UNPACKED_PLAN:` as today.
   - The loose copy comes first and the bundle change after: this is the order
     `aitask_archive.sh`'s stable-view comment relies on.
   - **Exit status:** any `UNPACK_CONFLICT` → exit 1. `UNPACKED_*` and
     `LOOSE_KEPT` alone → exit 0. `LOOSE_KEPT:` and `UNPACK_CONFLICT:` are new
     informational lines; `NOT_IN_ARCHIVE` keeps its meaning.
6. **Bundle step** (only when there is no conflict). Prune empty dirs.
   - **Nothing left** → `rm -f` both archives that exist, then `rmdir` the
     `_bN` dir.
   - **Otherwise** → `_archive_publish_dir merged "<location>.tar.zst"` (failure
     → `die`; the archives are unchanged and the loose copies exist, so a rerun
     is safe), then `rm -f` the `.tar.gz` if it existed **and held no `AMBIG`
     member**.
   - In both branches, a `.tar.gz` with an `AMBIG` member is never deleted.
7. `found=true` → stop for this `base_dir`, as today.

This makes the `aitask_archive.sh` l.311 comment accurate. Re-read it and adjust
it only if its wording no longer fits.

### 5. `aitask_revert_analyze.sh` — `_find_file_location` deep lookup

- Replace both legacy-only loops (l.445-453 and l.468-476) with
  `_lookup_numbered_then_legacy`:
  - **child:** `"$parent_num" "$archived_dir" "$(archive_child_member_regex "$prefix" "$parent_num" "$child_num")"`;
  - **parent:** `"$task_id" "$archived_dir" "$(archive_parent_member_regex "$prefix" "$task_id")"`.
- On a match, echo `${label}|archive|${_AIT_LOOKUP_MEMBER}`. The output format
  is unchanged, so the `aitask-revert` skill's parse is untouched.
- **Known boundary:** the shared lookup treats an unreadable archive as a
  non-match, which is recorded below as an upstream defect for the shared
  helper.
  - For this read-only, advisory output that is no regression: today it reads
    the legacy archives only.
  - The fix belongs in `_lookup_numbered_then_legacy` itself, because
    `resolve_task_file` shares it.

### 6. Docs

- `website/content/docs/commands/issue-integration.md` (`ait zip-old`,
  "How it works" items 4-5):
  - a `.tar.gz` bundle at the same path is merged in, with the `.tar.zst` copy
    of a shared file kept;
  - the new bundle is written beside the old one and verified before it
    replaces it;
  - the `.tar.gz` and the loose files are removed only after that.
- The same page, one more sentence: `ait zip-old` (including `unpack`) and
  `ait migrate-archives` refuse to start while another of them is running on
  the same task data, including from a linked worktree. Retry when the other
  finishes.
- `website/content/docs/skills/aitask-web-merge.md` (l.124):
  - unpack "rewrites or deletes the bundles it read from";
  - it never overwrites an existing loose file for the same task, so rerunning
    it is safe;
  - it prints `UNPACK_CONFLICT:` and exits 1 when a task has more than one
    loose file or archived copy to choose from. The bundle pair holding the
    conflict, and that task's or plan's loose files, are left exactly as they
    were. The task archives and the plan archives are handled separately, so
    the other side may already have been restored when the conflict is
    reported. Check the `UNPACKED_` lines.
- Run `python3 check_links.py --build` (in `website/`).
- Do **not** touch `.claude/skills/aitask-web-merge/SKILL.md`: another session
  has uncommitted edits there.

### 7. Tests (pre-fix control first)

Run every new case against the unmodified scripts and record which assertions
fail.

- **`tests/test_archive_utils.sh` Group M:** the helpers (see 1).
- **`tests/test_migrate_archives.sh`:**
  - **Test 10 rewritten.** Fixtures:
    - `.tar.gz` holds `t50_done.md` ("gz copy") and `t51_gzonly.md`;
    - `.tar.zst` holds `t50_done.md` ("zst copy").

    Run `--delete-old`. Expect the "Merged" message, `t50` = "zst copy", `t51`
    present, and the `.tar.gz` gone. Pre-fix: `t51` is lost.
  - Dry-run variant: "Would merge" and no file changed. A no-`--delete-old`
    variant keeps the `.tar.gz`.
  - **Rebucket precedence (new).** Fixtures:
    - `old.tar.gz` holds `t150_example.md` ("legacy stale") and
      `t160_legacyonly.md`;
    - `_b0/old1.tar.zst` holds `t150_example.md` ("numbered").

    Run `--delete-old`. Expect `t150` = "numbered", `t160` present, and
    `old.tar.gz` gone. Pre-fix: "legacy stale".
  - **Legacy twin precedence (new).** Fixtures, with no numbered copy of
    `t170`:
    - `old.tar.zst` holds `t170_x.md` ("legacy zst");
    - `old.tar.gz` holds `t170_x.md` ("legacy gz stale") and `t180_gzonly.md`.

    Before the migration, record `_lookup_numbered_then_legacy` (sourced
    `archive_utils.sh`) for 170 and 180: the archive, the member, and the
    extracted content. Run `--delete-old`. Expect:
    - 170 still resolves to "legacy zst";
    - 180 now resolves to its numbered bundle with the same content;
    - no numbered bundle lists `t170_x.md`;
    - `old.tar.gz` gone.

    Pre-fix: 170 resolves to the stale gz copy. Add an all-shadowed variant,
    where every gz record is in `old.tar.zst`: no numbered bundle is created,
    and the run counts as converted. Add a corrupt-`old.tar.zst` variant:
    `FAILED`, and both legacy archives byte-identical.
  - **Renamed records (same id, different filename): every merge path gets a
    before/after lookup test.** The lookup is `_lookup_numbered_then_legacy`
    with `archive_parent_member_regex`, plus the extracted content.
    - **Rebucket vs `old.tar.zst`:**
      - `old.tar.zst` holds `t170_new_title.md` ("auth");
      - `old.tar.gz` holds `t170_old_title.md` ("stale") and `t180_gzonly.md`.

      Run `--delete-old`. Expect:
      - lookup 170 → "auth", before and after;
      - no numbered bundle lists `t170_old_title.md`;
      - `t180` rebucketed;
      - `old.tar.gz` **kept**, with a warning naming `t170` and both
        filenames.
    - **Rebucket vs the numbered bundle:** `_b0/old1.tar.zst` holds
      `t150_new.md` ("auth"), `old.tar.gz` holds `t150_old.md` ("stale"). Lookup
      150 is unchanged, and `old1.tar.zst` does not list `t150_old.md`.
    - **Convert merge:**
      - the gz holds `t50_old_title.md` ("stale") and `t51`;
      - the zst holds `t50_new_title.md` ("auth").

      Run `--delete-old`. Expect lookup 50 → "auth" before and after, the zst
      lists `t50_new_title` and `t51` but not `t50_old_title`, and the gz is
      kept with a warning.
    - **A child id:** `t60/t60_1_old.md` in the gz versus `t60/t60_1_new.md` in
      the zst is classified `AMBIG`. A plan-archive variant (`p` prefix) is
      classified the same way.
    - **Both phases in one run** (convert, then rebucket, with a retained
      renamed conflict). Fixtures:
      - `_b0/old1.tar.zst` holds `t150_new.md` ("auth");
      - `_b0/old1.tar.gz` holds `t150_old.md` ("stale");
      - `old.tar.gz` holds `t160_legacyonly.md`, which targets the same bundle
        `old1`.

      Run `--delete-old`. Expect:
      - `old1.tar.zst` lists `t150_new.md` and `t160_legacyonly.md`, and
        **not** `t150_old.md`;
      - lookup 150 → "auth", before and after;
      - `_b0/old1.tar.gz` kept (the convert phase's `AMBIG`);
      - `old.tar.gz` deleted, since its only record moved and the legacy layer
        had no `AMBIG`.

      Pre-fix and with the earlier draft's whole-layer copy, `t150_old.md` lands
      in the `.tar.zst`. Run the draft as a scratch mutant to show this
      assertion catches it.
- **`tests/test_zip_old.sh`:**
  - Archive mode:
    - `old0.tar.zst` holds `t10_a`; its `.tar.gz` twin holds `t11_gzonly` and a
      stale `t10_a`; plus a new loose `t12_new`. Result: all three in the
      `.tar.zst`, `t10_a` with the zst content, and the `.tar.gz` removed.
    - A corrupt twin is left byte-identical, with a warning.
  - **Injected write failure:** a fake `zstd` early on `PATH` passes `-d` / `-t`
    calls through to the real one and, when compressing, writes garbage to
    `-o` and exits 1. Expect:
    - a non-zero exit, with no commit made;
    - the original `.tar.zst` and `.tar.gz` byte-identical (sha256);
    - every loose source still present;
    - no `.*.tmp.*` file left behind.
  - **Staging failure:** a loose source made unreadable (`chmod 000`; skipped
    when running as root). Same assertions as the write failure.
  - **Corrupt target:** the live `old0.tar.zst` holds garbage bytes, and an
    `old0.tar.zst.bak` already exists.
    - (i) **success:** the live path holds the new bundle, a new
      `old0.tar.zst.bak.1` holds the garbage bytes, and the pre-existing `.bak`
      is byte-identical;
    - (ii) **with the injected publish failure:** the live path still holds the
      garbage bytes, the pre-existing `.bak` is byte-identical, there is no
      `.bak.1`, no temp is left, and the loose sources are still present.
    - Pre-fix: the live path is missing and `.bak` is overwritten.
  - **Unpack:**
    - (a) **legacy clobber:** `old.tar.zst` holds `t60`, `old.tar.gz` holds
      `t50` and `t61`. `unpack 50` restores `t50`; `old.tar.zst` then holds
      `t60` and `t61`, and `old.tar.gz` is gone. Pre-fix: `t60` is lost.
    - (b) **numbered twin:** `old0.tar.zst` holds `t10`, the `.tar.gz` holds
      `t50`. `unpack 50` finds it; `t10` is kept and the `.tar.gz` is gone.
      Pre-fix: `NOT_IN_ARCHIVE`.
    - (c) **both hold `t50`** with different content: the zst copy is restored
      and neither archive lists `t50` afterwards.
    - (d) a corrupt member archive → `die`, and both archives byte-identical.
    - (e) an injected publish failure → the archives are byte-identical.
    - (g) **unreadable higher location:** `_b0/old0.tar.zst` holds garbage
      bytes, and `old.tar.gz` holds a stale `t50_x.md`. `unpack 50` exits
      non-zero, naming `old0.tar.zst`. Expect:
      - both archives byte-identical;
      - no loose `t50_*` created;
      - no output line starting `UNPACKED_`.

      Pre-fix: a listing error, then the stale legacy copy restored with
      exit 0. Add a control where `old0.tar.zst` is a **valid** bundle without
      `t50`: then the legacy copy is restored, which proves only a proven
      non-match falls through.
    - (h) **second unpack, gz retained for an unrelated conflict:**
      - the zst holds `t10_new.md`;
      - the gz holds `t10_old.md` (an `AMBIG`, so the gz is retained) and
        `t50_x.md` ("v1").

      `unpack 50` restores `t50_x` ("v1") and keeps the gz. Overwrite the loose
      `t50_x.md` with "edited", then `unpack 50` again. Expect:
      - the loose bytes are still "edited";
      - exactly one loose record for id 50 (`t50_*.md`, children excluded);
      - a `LOOSE_KEPT:` line;
      - the gz byte-identical;
      - the zst still holds `t10_new` and not `t50_x`.

      Pre-fix: the loose file is overwritten with "v1".
    - (i) **retry after an interruption between zst publish and gz cleanup:**
      - the zst holds `t10`, the gz holds `t50_x` ("v1") and `t60`;
      - run `unpack 50` with `AIT_ARCHIVE_WRITER_HOOK` failing at
        `after_publish`.

      The run exits 99 with the loose `t50_x` restored, the zst published, and
      the gz still present. Edit the loose file to "edited" and rerun
      `unpack 50` without the hook. Expect:
      - the loose bytes are "edited";
      - one loose record for id 50;
      - the zst holds `t10` and `t60`;
      - the gz removed;
      - exit 0;
      - the lock is reclaimed from the dead holder (the rerun is not refused).
    - (j) **renamed loose record:** a loose `t50_new.md` exists, the zst holds
      `t50_old.md` and `t10`, and the gz holds `t60`. Expect:
      - `UNPACK_CONFLICT:t50|renamed|…` and exit 1;
      - one loose record, byte-identical;
      - both archives byte-identical (sha256), so `t60` is **not** merged
        either: the location is all-or-nothing.
    - (k) **two loose records:** loose `t50_a.md` and `t50_b.md`, and the zst
      holds `t50_c.md`. Expect:
      - `UNPACK_CONFLICT:t50|loose|…` and exit 1;
      - no new loose file, and both loose files byte-identical;
      - both archives byte-identical.
    - (l) **conflict over a twin `DUP`** (the case where a stack-then-decide
      order loses data):
      - the zst holds `t50_x.md` ("zst bytes");
      - the gz holds `t50_x.md` ("gz bytes", which differ) and `t61`;
      - loose `t50_a.md` and `t50_b.md` both exist.

      Expect:
      - `UNPACK_CONFLICT:t50|loose|…` naming **both** archive copies of
        `t50_x.md`, and exit 1;
      - the zst **and** the gz byte-identical, with the gz still present;
      - both loose files byte-identical, and no `t50_x.md` written.

      Pre-fix: `t50_x` is restored from the zst, a third loose record for id 50.
      Mutant control: a scratch copy that decides after the stack and from
      `merged/` only reports the conflict but deletes the gz. The
      byte-identical gz assertion catches it.
    - (f) **renamed:** the zst holds `t50_new.md`, the gz holds `t50_old.md`.
      `unpack 50` restores only `t50_new.md`, the gz is byte-identical and
      kept, and a warning names `t50`. Pre-fix: both restored, or the gz copy
      missed.
  - **Archive mode, renamed twin record:** the twin gz holds `t10_old.md`, the
    zst holds `t10_new.md`. The new zst does not list `t10_old.md`, and the gz
    is kept with a warning.
  - **Archive mode, gz-only bundle:** `_b0/old0.tar.gz` holds `t11_gzonly.md`,
    there is no `.tar.zst`, plus a new loose `t12_new.md`. Expect:
    - the new `old0.tar.zst` holds both, with the gz content byte-identical;
    - the `.tar.gz` is removed;
    - the loose source is removed.

    Add an injected-publish-failure variant: the `.tar.gz` is byte-identical,
    no `.tar.zst` exists, and the loose file is still present. Pre-fix: a new
    `.tar.zst` with only `t12` appears beside the `.tar.gz`, creating a twin.
- **New `tests/test_archive_writer_lock.sh`** (writer serialization). It uses
  file-based waits for the hook (never sleeps), and **`AITASKS_LOCK_DIR` is
  unset** for every run: a shared override would hide exactly the defect under
  test.
  - **Fixture: two linked checkouts of one data store.** This follows
    `tests/test_task_git.sh` test 12:
    1. A scratch repo with `.aitask-scripts/` copied in and committed.
    2. `setup_data_branch` (from `aitask_setup.sh --source-only`) gives it a
       branch-mode `.aitask-data`.
    3. `git worktree add aiwork/tL`, then `aitask_init_data.sh --link-worktree
       aiwork/tL`.

    Each checkout then runs **its own copy** of the scripts.
  - **Preconditions:**
    - the two checkouts' `ait_lock_dir archive_writers` paths **differ**. This
      reproduces the reviewer's finding and shows the old key could not have
      serialized them;
    - `archive_writer_lock_dir` prints the **same** path from both checkouts.
  - **Interleaving across checkouts: migration cannot publish a stale bundle
    over zip-old.** Fixtures, in the shared store:
    - `_b0/old0.tar.zst` holds `t10_a`;
    - its `.tar.gz` twin holds `t11_gzonly`;
    - a loose archived `t12_new`.

    Steps:
    1. From the **main** checkout, start `migrate-archives --delete-old` in the
       background, with a hook that at `after_read` creates `reached` and waits
       for `go`.
    2. Once `reached` exists, run `zip-old --no-commit` from the **linked**
       checkout. Expect exit non-zero with the "another archive writer" message,
       and `old0.tar.zst`, the `.tar.gz` and the loose `t12_new`
       byte-identical.
    3. Create `go` and wait for migration to finish (exit 0).
    4. Rerun `zip-old --no-commit` from the linked checkout and expect exit 0.
       The final `old0.tar.zst` holds `t10_a`, `t11_gzonly` **and** `t12_new`;
       the `.tar.gz` and the loose `t12_new` are gone.

    **Mutant controls**, each a scratch copy of the scripts:
    - (i) `archive_writer_lock_acquire` stubbed to succeed;
    - (ii) the previous draft's key, `archive_writer_lock_dir` returning
      `ait_lock_dir archive_writers`.

    In both, step 2 succeeds, and after step 3 `t12_new` is missing from
    `old0.tar.zst`, overwritten by migration's stale publish. This proves the
    test catches an unserialized writer, and the per-checkout key in
    particular.
  - **Same checkout:** the interleaving also runs with both writers in the main
    checkout, to catch the ordinary case.
  - **Unpack is covered too:** while migration is held at `after_read`,
    `zip-old unpack 10` exits non-zero with the same message, and nothing
    changes.
  - **Dead holder:** a writer killed by the hook at `after_read` (exit 99)
    leaves a lock that the next writer reclaims, so the next run succeeds.
  - **`--dry-run`** of both scripts succeeds while the lock is held: dry runs
    take no lock.
- **`tests/test_revert_analyze.sh`:** for both task **and** plan records:
  - a parent held only in a numbered `.tar.gz` twin, while its child
    `t150/t150_1_x.md` is in the `.tar.zst`. `--find-task 150` returns the
    parent's member, never the child's. Pre-fix: the child, or `not_found`.
  - `--find-task 150_1` returns the child's member.
  - a parent held only in the numbered `.tar.zst` is found. Pre-fix:
    `not_found`.

### Post-phase (risk mitigations)

1. [writer_member_set_sweep] **Whole-archive state checks.** Give
   `test_migrate_archives.sh` and `test_zip_old.sh` a small helper that prints
   the (normalized member → sha256 of content) map of a location's archives,
   plus the loose files.
   - Use it in every new writer case: success cases expect the map before, plus
     the new files, minus the unpacked ones, by the precedence above. Failure
     cases expect the before map exactly.
   - Each case also records, before and after, the lookup winner (archive,
     member and content) of every id in the fixture. It must be unchanged,
     except for an id that intentionally moved into a numbered bundle, which
     keeps the same content.
   - Re-run every suite in the verification block.
   - On the real repo, capture `./ait migrate-archives --dry-run` and
     `./ait zip-old --dry-run` before editing and after. Both are read-only
     here. The outputs must be identical; any difference is a regression to fix
     before Step 8.

### Verification (child 1)

```bash
bash tests/test_archive_utils.sh
bash tests/test_migrate_archives.sh
bash tests/test_zip_old.sh
bash tests/test_archive_writer_lock.sh
bash tests/test_revert_analyze.sh
bash tests/test_revert_analyze_batch.sh
bash tests/test_archive_obsolete.sh
bash tests/test_task_data_writer_guard.sh
bash tests/test_archive_scan.sh
bash tests/test_resolve_tar_zst.sh
shellcheck .aitask-scripts/lib/archive_utils.sh .aitask-scripts/aitask_migrate_archives.sh .aitask-scripts/aitask_zip_old.sh .aitask-scripts/aitask_revert_analyze.sh
(cd website && python3 check_links.py --build)
```

### Upstream defect to record (Final Implementation Notes → Step 8b)

- `.aitask-scripts/lib/task_utils.sh:4182,4241,4290 — the resolve_task_file /
  task_archive_bundle / resolve_plan_file parent pattern (^|/)t<N>_.*\.md$ also
  matches t<N>/t<N>_<M>_*.md, so a parent lookup can return a child; switch to
  archive_parent_member_regex`.
- `.claude/skills/aitask-revert/SKILL.md.j2:28 — the skill runs
  aitask_zip_old.sh unpack and treats it as "no-op if already on filesystem",
  which stays true (LOOSE_KEPT); it does not yet explain the new
  UNPACK_CONFLICT:/exit 1 outcome, so a conflicted task surfaces only as a
  failed command (a skill edit with golden regeneration, plus ports to the
  other agents' skills — out of this child's shell scope)`.
- `.aitask-scripts/lib/archive_utils.sh:_lookup_numbered_then_legacy /
  _search_archive — an archive whose listing fails is treated as a non-match
  and the lookup falls through to lower-precedence archives, so an unreadable
  numbered bundle can make resolve_task_file / revert_analyze --find-task
  return a stale legacy copy; distinguish a listing failure from a proven
  non-match (_archive_list_checked)`.
- `.aitask-scripts/aitask_zip_old.sh:_archive_single_bundle — a loose archived
  file is copied over the existing bundle by member name only, so a renamed
  task (loose t<N>_new.md, bundled t<N>_old.md) ends with two records for one
  id in the bundle; it is pre-existing and outside the twin scope, and should
  apply _archive_classify_lower with the loose files as the higher layer`.

---

## Child t2517_2 — The read rule in the Python reader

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

---

Step 9 (Post-Implementation): each child archives itself through the shared
workflow; the parent auto-archives with its last child. Work stays on `main`
(current branch), and every commit names its paths: the working tree carries
other sessions' uncommitted edits.

## Risk

### Code-health risk: low
- The writer rewrites (unpack pair rewrite and rerun-safe restore, migrate merge and rebucket, zip_old twin merge, atomic publish, id-level classification, writer lock) touch the data-bearing bundles. A wrong precedence, a misclassified record id, an unchecked staging step or an early delete could still lose a member or change a lookup's winner · severity: medium · → mitigation: inline post-phase writer_member_set_sweep
- The trail-discovery owner cache could serve stale records for a `.tar.gz` twin unit if its key missed the twin's bytes · severity: medium · → mitigation: inline post-phase trail_cache_twin_mutant

(Reassessed after the inline mitigations: the level was medium before they were added, and is low with them.)

### Goal-achievement risk: low
- None identified.

### Planned mitigations
- timing: post-phase | name: writer_member_set_sweep | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — writer bundle rewrites | desc: whole-archive member→content map checks in every new writer test (success and failure), all archive suites, and identical real-repo dry-runs of migrate-archives and zip-old (child t2517_1)
- timing: post-phase | name: trail_cache_twin_mutant | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — owner-cache key for twin units | desc: red fixture fails against a gz-bytes-only key mutant, and real-repo trail owner records match before and after with cold caches (child t2517_2)
