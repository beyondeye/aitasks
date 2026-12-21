---
Task: t2517_1_shell_archive_writers_twin_merge_and_lock.md
Parent Task: aitasks/t2517_unify_python_archive_reader_and_twin_writers.md
Sibling Tasks: aitasks/t2517/t2517_2_*.md
Archived Sibling Plans: aiplans/archived/p2517/p2517_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-18 13:06
---

# t2517_1 — Shell writers, atomic publication, writer lock, and the revert lookup

This is child 1 of t2517: the shell side. The Context section below is shared
with the parent plan. Sibling t2517_2 covers the Python reader.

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
  `task_archive_bundle` (l.4209, 4268, 4317). That file carries another
  session's uncommitted edits, so it is recorded as an upstream defect for a
  follow-up, not edited here.
- **Python failed reads**:
  - collecting the zst member keys before a member's body is read lets a
    truncated zst member hide a good gz copy;
  - trail discovery would drop every gz-only owner when the zst twin cannot be
    opened.

**Found at plan verification (user review, all reproduced; in scope):**

- **zip-old commits a deletion without its replacement.** `main`
  (`aitask_zip_old.sh` l.544-546) stages with `task_git add <glob> 2>/dev/null
  || true` and `add -u … || true`, then commits. When adding the new numbered
  `.tar.zst` fails, the run exits 0 and the commit records the tracked loose
  deletions while the bundle that replaces them stays untracked and is absent
  from HEAD. The glob form also fails outright when one archive dir has no
  `_b*/old*.tar.zst` yet. Only zip-old commits; migrate and unpack leave the
  commit to the caller.
- **zip-old's commit scope is the whole archive dirs.**
  `task_git_commit_scoped --no-stage … <task archived dir>/ <plan archived dir>/`
  runs `git commit -o -- <dirs>`, which commits the worktree state of every
  tracked path under them. A deletion left unstaged by an earlier failed run
  is committed by the next run without the bundle that held it. Staging
  deletions with `add -u` is no fix either: once a deletion is staged, the
  recovery command `aitask_task_commit.sh` skips the path (`SKIPPED:unknown`,
  because it is neither in the index nor on disk), commits the bundle beside
  the still-tracked loose record, and leaves the deletion staged.
- **A decoder failure is not corruption evidence.** zstd exits 1 for every
  error, including a resource limit on a healthy bundle (`Frame requires too
  much memory for decoding`), so "`zstd -t` fails on the bytes" cannot license
  replacing a bundle.
- **A failed extraction is not proof of corruption.** `_archive_single_bundle`
  (and the plan's first draft) treat any failure to extract the live `.tar.zst`
  as corruption and replace it with a bundle of only the new loose files, the
  old records surviving only in an untracked `.bak`. A permissions problem, a
  full temp filesystem or a transient tar/zstd failure on a healthy bundle
  produces exactly that commit.
- **Rebucket drops members it cannot place.** `rebucket_legacy_archive` (and
  `legacy_targets_from_archive`) skip every member that is not `*.md`, then
  `--delete-old` deletes `old.tar.gz`: a `manifest.txt` beside the tasks is
  lost with exit 0. Every writer that deletes or rewrites an archive must
  account for every member of it.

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
- **zip_old archive:** loose new files are classified by record id against
  the built stack and added on `MERGE`/`DUP` only. A renamed loose record
  (`AMBIG`) stays loose this run (section 3).
- **Rebucket:** a record moving out of `old.tar.gz` is first filtered against
  `old.tar.zst`, which stays behind and outranks it.

**Failure rule for every writer:** every staging step (`mkdir`, extract, `cp`)
and the publication are checked explicitly with `|| return 1` or
`|| { warn …; FAILED…; }`. Errexit is never relied on, because these functions
run inside `$( )` and nested subshells. Nothing is deleted (loose sources,
`.tar.gz` twins, legacy sources) until the new bundle has been published.

**Member accounting rule for every writer:** an archive is deleted or rewritten
only when every one of its members is accounted for — carried into the
rewritten bundle, moved into a numbered bundle, restored loose (unpack), or
`DUP` of a higher copy that stays. An archive holding a member that is none of
these (a non-record member with no destination bundle, or a member that does
not extract as a regular file) is **kept**, with a warning naming each member.
A member that does not extract as a regular file (symlink, device, …) makes the
whole write for that location fail closed, because rewriting the highest layer
from `find -type f` would silently drop it.

**Corruption rule:** an archive that fails to extract is treated as corrupt
only on **positive evidence** from `_archive_classify_unreadable` (below).
Every other read failure aborts the write and leaves the live archive
byte-identical.

### 1. `lib/archive_utils.sh` — shared helpers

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
  6. **Ownership check, then rename.** Immediately before the rename, require
     `archive_writer_lock_owned` (below): this process is the lock holder and
     the lock still carries its token. Otherwise `warn "publish refused: this
     process does not hold the archive writer lock"`, `rm -f "$tmp"` and
     return 1. Then move the temp into place with
     `_archive_place_file "$tmp" "$target" replace` (below), never a bare
     `mv -f`: `mv -f tmp <dir>` returns 0 and moves the temp *into* a
     directory that sits at the target path (reproduced).
  - On any failure **before** step 6's placement: `rm -f "$tmp"`, leave
    `target` byte-identical, and return 1. Status 1 from `_archive_place_file`
    is the same case. **Status 2 from `_archive_place_file` is returned as 2**,
    with no cleanup: `target` may already hold the new bundle, so the caller
    must not assume the original is still at the live path.
  - It stays bash-3-safe. Listings are compared as `$( )` captures and are
    never passed through argv or the environment.
- **File placement helpers — the only way any writer copies or moves a record
  or bundle file.** `cp`, `mv -f` and `mv -n` all return 0 and put the file
  *inside* a directory that already exists at the destination (reproduced:
  `cp f stage/t50_x.md/` gives `stage/t50_x.md/t50_x.md`, and the staged-files
  vs tar-listing check still passes because both sides see the nested path).
  GNU `-T` is not portable to BSD `cp`/`mv`, so the check is explicit:
  - **`_archive_copy_file <src> <dest>`** (staging copies: the stack, zip-old
    loose files, rebucket's grouping, unpack's temp copy):
    1. refuse when `<dest>` exists as anything other than a regular file
       (`[[ -e "$dest" || -L "$dest" ]] && { [[ -f "$dest" && ! -L "$dest" ]] || refuse; }`);
    2. `mkdir -p "$(dirname "$dest")"` and refuse unless the parent is then a
       directory and not a symlink;
    3. `cp -p -- "$src" "$dest"`, checked;
    4. verify `<dest>` is a regular, non-symlink file and `cmp -s "$src"
       "$dest"`.
    A refusal or a failed check → `warn` naming the path, return 1. The source
    is never touched.
  - **`_archive_place_file <tmp> <dest> replace|new`** (publication: a bundle
    temp, an unpack loose temp):
    1. `replace`: refuse when `<dest>` exists and is not a regular, non-symlink
       file. `new`: refuse when `<dest>` exists in any form, including a
       dangling symlink;
    2. record the temp's checksum before the move: the first two fields of
       `cksum -- "$tmp"`. The file-argument form lets a test's fake `cksum`
       pick out the destination;
    3. `_archive_guarded_op rename-replace|rename-new "$tmp" "$dest"` (section 1, "Lock
       lifetime"): `mv -f` or `mv -n` under the lock's guard. Its status 1 is
       passed through as this helper's status 1 (nothing replaced);
    4. verify that `<tmp>` no longer exists, `<dest>` is a regular non-symlink
       file, and the first two fields of `cksum -- "$dest"` equal the recorded
       ones.
    - **Two failure statuses — the caller must tell them apart:**
      - **1 = nothing replaced:** a refusal in step 1 or a failed step 2.
        `<dest>` was never touched; the caller removes `<tmp>`.
      - **2 = replacement may have happened:** any failure from step 3 on — a
        non-zero `mv`, or a failed verification after it. `<dest>` may now
        hold the new bytes, the old bytes, or something unverified. The helper
        removes nothing (not `<tmp>`, not `<dest>`). It warns: `<dest> may
        already have been replaced, unverified`.
    - On either status nothing further is moved or deleted, and the caller
      treats the publication as failed.
  - Every caller deletes a source (loose file, `.tar.gz`, legacy archive) only
    after its helper returned 0, so a misplaced copy or publication can never
    lead to a deletion.
  (`.tar.zst` → `zstd -dc | tar -tf -`, else `tar -tzf`) under
  `set -o pipefail` in its own subshell. It returns non-zero on any failure, so
  callers never trust a partial listing.
- **`_archive_extract_checked <archive> <dir>`** — the same format dispatch,
  extracting under `set -o pipefail`, and non-zero on any failure. Every writer
  extracts each archive into **its own** fresh dir with it, so a failed or
  partial extraction never reaches a stack.
  - **Member accounting:** after extracting, it lists the archive with
    `_archive_list_checked` and compares the non-directory entries (leading
    `./` stripped, `LC_ALL=C sort`) with the regular files under `<dir>`
    (`find -type f`, relative, sorted). A listed entry that is not an extracted
    regular file (symlink, device, fifo, or missing after extraction) is named
    in a warning and the function returns 1, so every caller's existing
    fail-closed extraction branch applies and nothing is rewritten or deleted.
    (Hard links extract as regular files and are accounted.)
- **`_archive_classify_unreadable <archive> <scratch_dir>`** — decides whether a
  read failure is **corruption** (positive evidence) or not. It is called only
  by zip-old after `_archive_extract_checked` failed on the live `.tar.zst`. It
  writes nothing outside `<scratch_dir>` and prints one line:
  A failing decoder is **not** evidence by itself: zstd exits 1 for every
  error, including resource failures on a healthy bundle (probed, zstd 1.6.0:
  a valid `--long=27` frame under `--memory=1MB` fails `zstd -t` with
  `Decoding error (36) : Frame requires too much memory for decoding`).
  Corruption is therefore recognized only from **structural evidence** or an
  **allowlisted corruption message**; everything else is inconclusive.
  1. `cp -p` the live bytes to `<scratch_dir>/copy.tar.zst` and `cmp` the copy
     with the live file, both checked. Any failure (permissions, I/O, a full
     scratch filesystem, bytes changing under the read) → `UNREADABLE:io`.
  2. **Structural check, no decoder:** the copy is empty, or its first four
     bytes (`head -c 4 | od -An -tx1`) are not the zstd frame magic
     `28 b5 2f fd` → `CORRUPT:not_zstd`. A skippable-frame magic
     (`5? 2a 4d 18`) is not judged here and falls through. (The framework
     always writes bundles with `zstd -o`, which starts with the frame magic.)
  3. **Frame check:** `LC_ALL=C zstd -q -t copy 2>"$scratch/zerr"`.
     - Exit 0 → step 4.
     - Non-zero, and `zerr` matches the **zstd corruption allowlist** (fixed
       strings: `premature end`, `unexpected end of file`,
       `Restored data doesn't match checksum`, `Corrupted block detected`,
       `Data corruption detected`, `Unknown frame descriptor`,
       `unsupported format`) **and** matches none of the **resource
       denylist** (`memory`, `Allocation`, `Write error`) →
       `CORRUPT:zstd_frame`.
     - Any other failure → `UNREADABLE:decoder` (with the first `zerr` line).
  4. **Tar check on a frame that decodes:**
     `zstd -dc copy 2>"$scratch/zerr" | { LC_ALL=C tar -tf - >/dev/null 2>"$scratch/terr"; echo $? >"$scratch/trc"; cat >/dev/null; }`.
     The trailing `cat` drains the stream, so an early tar exit cannot SIGPIPE
     zstd. zstd's status (`PIPESTATUS[0]`) must be 0, else classify `zerr` as
     in step 3. Then a non-zero tar status whose `terr` matches the **tar
     corruption allowlist** (GNU tar: `does not look like a tar archive`,
     `Unexpected EOF in archive`, `Skipping to next header`; bsdtar:
     `Unrecognized archive format`, `Truncated input`, `Damaged tar archive`)
     → `CORRUPT:tar_stream`; a non-zero status with any other message →
     `UNREADABLE:parser`.
  5. Both checks pass → the failure did not reproduce from the bytes:
     `UNREADABLE:not_reproducible` (a transient extraction failure, or the
     member-accounting refusal above).
  6. `cmp` the live file with the copy again; a difference → `UNREADABLE:io`.

  Messages are matched with `LC_ALL=C` and `grep -F`. An unrecognized message,
  including one from a zstd or tar version whose wording differs, is
  inconclusive, which is the safe direction. Only a `CORRUPT:` line licenses
  the recovery path; every `UNREADABLE:` line makes the caller abort with the
  live archive byte-identical. The scratch files are the only writes, and they
  are tiny, so a full filesystem shows up as `UNREADABLE:io` at step 1 rather
  than as a verdict.
- **`_archive_stack_dirs <stage_dir> <dir_highest> [<dir_lower> ...]`** — the
  layer stack:
  - it copies `dir_highest` whole into `stage_dir`;
  - for each lower dir, in order, it classifies the dir's files (relative paths
    from `find -type f`) against the union of the files of **every** higher dir
    with `_archive_classify_lower`, then copies only the `MERGE` files, each
    with `_archive_copy_file`; the highest layer is copied the same way, file
    by file, never with `cp -R`;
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
- **`archive_writer_lock_owned`** — returns 0 only when **both** hold:
  - `[[ "${BASHPID:-$$}" == "$$" ]]`: the caller is the main script process,
    whose pid (`$$`) the lock records as its holder. A subshell is a different
    process that survives the main shell's death, and the lock becomes
    reclaimable at that death, so a subshell must never publish;
  - `$_AIT_ARCHIVE_LOCK_DIR/owner` reads back exactly `$_AIT_ARCHIVE_LOCK_TOKEN`
    (the record `stale_lock_acquire` writes and `stale_lock_release` checks).
  It reads only; it takes no guard.
- **Lock lifetime covers every publication.** Under `stale_lock.sh` invariant 3
  a live holder is never displaced, so while the main process lives the lock
  cannot be reclaimed. The writers therefore do **all** bundle and loose-file
  publication in the main process:
  - no writer function runs inside `$( )` or `( )`. zip-old's
    `cnt=$(_archive_single_bundle …)` (l.318) and
    `tasks_archived=$(archive_files …)` / the plans call (l.534, l.538) become
    direct calls that return their counts in globals (`_AIT_BUNDLE_COUNT`,
    `_AIT_ARCHIVE_FILES_COUNT`). `cmd_unpack`, `convert_numbered_archive` and
    `rebucket_legacy_archive` already run in the main process; they stay so.
  - `_archive_publish_dir` and unpack's loose `mv -n` publish both call
    `archive_writer_lock_owned` right before the rename, so a publication
    attempted from anywhere else is refused, not silently raced.
  - Killing the main process therefore stops the write flow at once: nothing
    that read under the lock is left running to publish later, **except the
    rename itself**, which the next item closes.
  - **Every live-path rename and removal runs under the lock's `.gc` guard,
    in a process that lives exactly as long as the change:
    `_archive_guarded_op`.** An `mv` or `rm` is a child process that can
    outlive a killed main shell. Once the lock's pid record shows dead, a contender could reclaim
    it, read, and publish, and the orphaned `mv` could then rename a stale
    bundle over that publication: a timing argument, not an exclusion. The fix
    uses the existing guard. In `stale_lock.sh`, every stale reclaim is
    decided and acted on only while holding `<lock_dir>.gc` (invariant 1).
    The guard's holder record is the taker's `BASHPID` (`_stale_lock_gc_take`),
    and a guard whose recorded pid is alive is never reclaimed (invariant 3).
    So:
    1. **The guarded child is a fresh `bash` process, never a `( )`
       subshell.** In a subshell `$$` is still the parent's pid, while the
       guard records `BASHPID`. `_stale_lock_guard_on_signal` releases the
       guard and then re-raises with `kill -s <sig> $$`. In a subshell that
       kills the **main shell**, and the child resumes its function with the
       guard already released and goes on to the `exec`. The reviewer
       reproduced this with the real `stale_lock_guarded_section` and a TERM
       delivered after token validation: B reclaimed and published, then A
       overwrote B. So the child is
       `bash "$_AIT_ARCHIVE_LIB/archive_guarded_op.sh" <lock_dir> <token>
       <mark_file> <dispatch_file> <op> <args…>`. That is a new internal lib
       file, run only by `_archive_guarded_op` and never by agents, so it
       needs no allowlist entry. It sources `stale_lock.sh` (and the
       `terminal_compat.sh` it needs for `warn`) itself. In it `$$ ==
       BASHPID`, so a signal's re-raise ends **this** process, after its
       guard was released and before any `exec`.
       In the main process (`BASHPID == $$`, else refuse with status 1),
       `_archive_guarded_op <op> <args…>` runs the child in the foreground
       and reads its status.
    2. In the child, `stale_lock_guarded_section <lock_dir> _archive_op_under_guard`,
       and `_archive_op_under_guard` does, holding the guard:
       - re-read `<lock_dir>/owner` and require exactly `<token>`, else
         return 71 (lock lost: refused);
       - call the hook phase `before_rename` (rename ops) or
         `before_remove` (test-only; a non-zero hook returns 71);
       - **re-check the guard is still ours**, immediately before the
         dispatch: `_STALE_LOCK_GUARD_ACTIVE` non-empty and
         `<lock_dir>.gc/$_STALE_LOCK_GUARD_MARK` present, else return 71. A
         signal handled before this point has already ended the process
         (step 1); this check also covers any path that cleared the guard
         without a signal;
       - write the mark to `<mark_file>`, then create `<dispatch_file>`;
       - `exec` the operation. `exec` keeps the pid the guard records alive
         through the filesystem change, and it ends when the change ends.
       The child's top level maps a return from `stale_lock_guarded_section`
       (the guard was never entered, or the function returned 71) to exit 70
       or 71. It never reaches the operation on that path.
    3. **Operations** (`<op>`, a closed set; anything else → exit 64):
       - `rename-replace <tmp> <dest>` → `exec mv -f -- <tmp> <dest>`;
       - `rename-new <tmp> <dest>` → `exec mv -n -- <tmp> <dest>`;
       - `remove <path>…` → `exec rm -f -- <path>…`.
    4. Child status → caller status:
       - `0` → the operation returned 0; the caller verifies the result
         (`_archive_place_file` step 4; for `remove`, every path absent);
       - **no `<dispatch_file>`** (refused, guard busy, or killed before the
         dispatch, whatever the exit status) → **status 1**, nothing changed;
       - `<dispatch_file>` present and non-zero → **status 2**, the change may
         have happened (some or all paths removed, or the rename done).
    5. **Guard cleanup in the main process:** after the child exits, when
       `<mark_file>` exists and `<lock_dir>.gc/<mark>` is still present, call
       `_stale_lock_gc_release "<lock_dir>.gc" "<mark>"`. The exec'd program
       never returns to bash, so it cannot release the guard itself. A release
       failure only warns: a guard left with a dead pid record is reclaimable
       under invariant 3. Remove both run-private files.
    - **What this guarantees.** If the main shell dies at any point after
      dispatch, the guard stays held by the live child until the filesystem
      change has finished. A contender's `stale_lock_acquire` cannot reclaim
      A's lock meanwhile: it needs the guard, so it fails with the "another
      archive writer" message. Once the child has exited, the guard's record
      is dead, and the contender reclaims it and A's lock and reads a tree
      that already holds A's change. A child that takes the guard **after** a
      reclaim finds a foreign token and refuses (71). A child signalled after
      validating ends itself without dispatching. No ordering lets a stale
      rename or a stale deletion land on a later writer's state.
    - **Every mutation of a shared live path goes through it.** A shared live
      path is any path outside the run's private temp dir: a bundle, a
      `.tar.gz` twin, a legacy archive, a `.bak*`, a loose record.
      - renames: `_archive_place_file` step 3, for `_archive_publish_dir` and
        for unpack's loose publish;
      - **removals:**
        - zip-old's `.tar.gz` and loose sources after publish;
        - unpack's "nothing left" `rm` of both archives and its `.tar.gz` rm
          after publish;
        - migrate's `delete_source_if_requested` and the legacy deletion.
        Each is one `_archive_guarded_op remove <paths…>` per bundle batch.
        Status 2 → the caller re-checks each path and records only the ones
        that are verifiably absent as removed. Every removal follows a
        verified publication, so a partial removal leaves only duplicates of
        published records;
      - **the corrupt-original backup:** `cp -p` the live bytes to a
        run-private temp, then `_archive_place_file <temp> <.bak.N> new`, so
        the backup name is claimed under the guard too.
      - `mkdir -p` of a bundle dir and the final `rmdir` of an emptied `_bN`
        stay plain. `mkdir` changes no existing state. `rmdir` fails on a
        non-empty dir, so it cannot remove anything a later writer put there.
      - Copies into the run's stage and the `.<name>.tmp.$$` / `.<stem>.tmp.$$`
        temps write only run-private names.
    - It uses `stale_lock_guarded_section` unchanged, plus the private
      `_stale_lock_gc_release` for the exec'd case; the comment says why.
      `stale_lock.sh` itself is not edited.
- **Test seam `AIT_ARCHIVE_WRITER_HOOK`** (unset = no-op, documented as
  test-only). Every writer calls it as `<cmd> <phase>`:
  - at `after_read`, once all inputs are extracted and before any publish;
  - at `after_publish`, after the bundle is published and before any cleanup;
  - at `before_rename` / `before_remove`, inside the guarded child, after the
    token re-check and before the dispatch (a non-zero status there refuses
    the operation with status 1, instead of exiting 99).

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
    `.tar.zst.tmp.N` name is rejected. (Every publish test first takes the
    writer lock in the test process.);
  - **destination type checks**:
    - `_archive_copy_file f stage/t50_x.md` with `stage/t50_x.md/` an existing
      directory → return 1, the directory still empty, the source
      byte-identical;
    - the same with a symlink at the destination → return 1, nothing written
      through it;
    - `_archive_place_file tmp old0.tar.zst replace` with `old0.tar.zst` an
      existing directory → return 1, nothing moved into the directory;
    - `_archive_place_file tmp dest new` with `dest` an existing regular file,
      directory or dangling symlink → return 1, the destination unchanged;
    - `_archive_publish_dir` onto a directory target → return 1, no temp left,
      the directory unchanged;
    - **post-rename uncertainty:** a fake `cksum` early on `PATH` prints a
      wrong value only when its file argument is the destination (not a
      `.tmp.` name). `_archive_place_file … replace` → status **2**, the
      destination holds the moved bytes, and the helper removed nothing. A
      refusal in step 1 → status **1**. `_archive_publish_dir` passes the 2
      through unchanged;
  - publish **refused** from a subshell (`( _archive_publish_dir … )`) and with
    a wrong `_AIT_ARCHIVE_LOCK_TOKEN`: return 1, the target byte-identical, no
    temp left;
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
  - `_archive_extract_checked` returns 1 and names the member for an archive
    holding a symlink member, and succeeds on one holding a non-`.md` regular
    member (`manifest.txt`);
  - `_archive_classify_unreadable`:
    - garbage bytes and an empty file → `CORRUPT:not_zstd`;
    - a truncated bundle → `CORRUPT:zstd_frame`; a bundle with one payload
      byte flipped → `CORRUPT:zstd_frame` (checksum);
    - a valid zstd frame wrapping a truncated tar → `CORRUPT:tar_stream`, and
      the zstd status is 0 (the drain works);
    - a valid bundle → `UNREADABLE:not_reproducible`;
    - an unreadable file (`chmod 000`, skipped as root) → `UNREADABLE:io`;
    - **decoder resource failure:** a valid bundle written with
      `zstd --long=27`, and a fake `zstd` early on `PATH` that adds
      `--memory=1MB` to every decode call (`-d`, `-t`, `-dc`) of the real
      binary → `UNREADABLE:decoder`, never `CORRUPT:`;
    - a fake `zstd` printing an unrecognized message and exiting 1 →
      `UNREADABLE:decoder`;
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
    `staged/<bundle>/`, as today — but **every** surviving member is accounted
    for, not only `*.md`:
    - a record member (an id parses, per `path_parent_id`) goes to its bundle;
    - a `*.md` member whose id does not parse keeps today's behaviour: warn,
      `FAILED`, nothing moved or deleted;
    - any other member (a non-record file such as `manifest.txt`) has no
      destination bundle. It is **unaccounted**: it is not moved, a warning
      names it (`legacy archive keeps unplaceable member(s): …`), and
      `old.tar.gz` is **kept** even with `--delete-old`. The records still
      move; their copies left in `old.tar.gz` are outranked by the numbered
      bundles, so readers are unaffected.
    - A non-record member that Step A classified `DUP` (the same key in
      `old.tar.zst`, which stays) is accounted for and does not block deletion.
    - An archive with no record member at all keeps today's
      `no markdown files to migrate` → `FAILED` path.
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
    published, the legacy layer had no `AMBIG` (step A or C) **and** no member
    was unaccounted (step B). Otherwise warn — each ambiguous id with both
    filenames, each unplaceable member — and keep `old.tar.gz`.
  - Nothing to move (all `DUP`/`AMBIG`/unaccounted) → `info "… nothing to
    rebucket"`; the same deletion rule applies.
  - `legacy_targets_from_archive` (dry run) applies the same classification and
    accounting, so the preview names only the real targets, the ambiguous ids
    and the members that would keep the source (`  keeps source: <member>`).
  - **Convert** needs no new placement rule: the stack carries a non-record
    `MERGE` member of the numbered `.tar.gz` into the `.tar.zst` like any other,
    so it is accounted; a member that does not extract as a regular file fails
    the conversion closed (`_archive_extract_checked`).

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
  - **A `.tar.zst` that fails to extract** is classified with
    `_archive_classify_unreadable` before anything else happens:
    - **`UNREADABLE:*`** (no positive evidence) → `warn "existing bundle could
      not be read (<reason>) and shows no sign of corruption — not rewritten:
      <path>"` and `return 1`. **This bundle**, its gz twin and the loose
      sources grouped into it stay byte-identical and no `.bak` is made. The
      run then dies through the caller chain below with nothing committed.
      Bundles this run already published **earlier** stay published, with
      their loose sources removed: the guarantee is per bundle, not per run.
      The die message lists them (see "Failure messages").
    - **`CORRUPT:*`** → the bundle is **left in place**, and `corrupt_old=true`:
      - its partial extraction never reaches the stack, and a gz twin is left
        untouched and not merged, because there is no readable higher layer to
        classify it against;
      - there is no `mv` to `.bak` any more: today that `mv` empties the live
        path before the pack, and it overwrites an existing `.bak`.
- Set `merged_gz=true` only for the rows marked "removed".
- **Misplaced loose children are not archived.** A collected loose file whose
  id is a child (`<p><N>_<M>`, by the `_archive_classify_lower` id rule) but
  which sits at the archive dir's top level (`<p><N>_<M>_*.md`, not under
  `<p><N>/`) is excluded before anything else. It stays loose and
  byte-identical, and a warning names it and the canonical
  `<p><N>/<p><N>_<M>_*.md` location. Bundling it would create exactly the
  stray member that unpack refuses (section 4), blocking the unpack of the
  whole family. A parent whose slug starts with `<digits>_` reads as a child
  by this rule and is held back the same way, which is the safe direction
  (it stays loose and readable).
- **Duplicate ids within the loose batch — checked first.** Before anything is
  staged, group the loose files of this bundle by record id (the
  `_archive_classify_lower` id rule). Any id with **two or more** loose files
  (a renamed task leaving `t50_a.md` and `t50_b.md`, or two child files for one
  child id) is excluded from this run: every one of those files stays loose and
  byte-identical, and a warning names the id and each filename. Classifying
  against the stage alone cannot see this: with an empty or absent bundle
  every one of them is `MERGE`, both would enter the bundle and both loose
  originals would be removed, and unpack would then reject the bundle for
  holding two winners. The remaining loose files proceed to the
  classification below. A bundle left with no loose input and no gz to merge
  is not published.
- **New loose files, classified by record id against the stack.** Once the
  stack is built, the loose files grouped into this bundle are classified with
  `_archive_classify_lower <stage listing> <loose listing>`, with the stage as
  the "higher" listing. The loose files actually outrank the bundle; the roles
  are swapped only to reuse one classifier:
  - `MERGE` (no bundle record has the id) → `_archive_copy_file` into
    `stage/` (`|| return 1`), and the loose source is removed after the
    publish. A `DUP` overwrite goes through the same helper, which accepts an
    existing regular file and refuses a directory at that path;
  - `DUP` (same name already in the stage) → the loose copy overwrites it, as
    today: it is the newer copy of the same record;
  - `AMBIG` (the stage holds the id under a **different** name, from the zst or
    from a gz layer merged in) → the loose file is **not archived this run**.
    It stays loose, byte-identical, its stale bundled copy stays in the stage,
    and a warning names the id and both filenames. Putting both names into one
    `.tar.zst` would leave the winner to member order, because precedence is no
    longer encoded by which archive holds which copy.
  - This applies to every row of the input table, the gz-only row included,
    and also fixes the formerly pre-existing case of a renamed loose file over
    an existing `.tar.zst` (removed from the upstream-defect list below).
  - Only `MERGE` and `DUP` files count toward `count` and are removed after
    the publish. Replace `((count++))` with `count=$((count + 1))`. A bundle
    whose loose inputs are all `AMBIG`, and which has no gz to merge, is left
    untouched (no publish).
- **Corrupt original, backup before publish:** when `corrupt_old`, `cp -p`
  the live bytes to the first free name of `<archive>.bak`, `<archive>.bak.1`,
  `<archive>.bak.2`, …. An existing backup is never overwritten. The copy is
  checked (`|| return 1`), and the live file is untouched.
- **Publish** with `_archive_publish_dir stage "$archive_path"`, and branch on
  its status:
  - **1 (nothing replaced):** `rm -f` only the backup this run just made, and
    `return 1`. The live path still holds the original bytes, and earlier
    backups are unchanged.
  - **2 (replacement may have happened):** **keep** the backup this run made,
    since it may now be the only copy of the original bytes. Append the
    bundle to `ZIP_OLD_UNCERTAIN` (and the backup path to
    `ZIP_OLD_BACKUPS`), remove nothing else (no gz, no loose source), and
    `return 1`. The same branch applies without a corrupt original: then
    there is no backup, and the gz twin and loose sources that still hold
    every record stay in place.
  - Migrate and unpack treat a status 2 the same way: nothing further is
    deleted, and the failure message names the path as possibly replaced.
- **Only then:**
  - `rm -f` the `.tar.gz` if `merged_gz`;
  - remove the loose originals, with each `rm` checked;
  - `echo "$count"`.
- **Pending-changes preflight (every write run).** zip-old reads a bundle
  from the **working tree** but commits only this run's paths. If the bundle
  already carries an uncommitted change — an earlier `zip-old unpack` that
  dropped `t12` from the bundle and restored it loose, a `migrate-archives`
  merge, or a failed zip-old run — the commit would publish a bundle without
  that record while its only other copy (the loose `t12`, untracked) stays out
  of the commit. So, under the lock and **before any archive is read or
  written**:
  1. Compute the run's target bundles from the collected task and plan files
     (`archive_path_for_id` per file, deduplicated).
  2. For each target, run `task_git status --porcelain --untracked-files=all --
     <bundle.tar.zst> <bundle.tar.gz>`. A failing status → `die` (fail closed).
  3. Record the result: `ZIP_OLD_INPUTS_CLEAN=true` only when every status
     came back empty, else `false`, with the status lines kept in
     `ZIP_OLD_PENDING`.
  4. **Committing run:** `ZIP_OLD_INPUTS_CLEAN=false` → `die`, writing nothing:
     `zip-old: <paths> have uncommitted changes, left by an earlier zip-old
     unpack, migrate-archives or failed zip-old run. Commit them together with
     the loose files that run restored or removed (./ait git status --
     aitasks/archived aiplans/archived lists them), or restore them, then
     rerun.` followed by the status lines.
  5. **`--no-commit` run:** never refuses (the caller commits the whole
     working-tree state, pending changes included), but the recorded result
     decides what a failure may suggest (see "Failure messages"). A
     manifest-only commit command is offered **only** when
     `ZIP_OLD_INPUTS_CLEAN=true`.
  - `--dry-run` runs no preflight: it writes nothing and fails nothing. Unpack
    and migrate never commit, so they need no such check.
  - It is a refusal, not a reconciliation. zip-old cannot tell which loose
    files belong with someone else's pending bundle change, so it does not
    guess.
- **The lock in `main`:**
  - **Archive run (not dry-run):** `archive_writer_lock_acquire "zip-old"
    "$TASK_ARCHIVED_DIR" "$PLAN_ARCHIVED_DIR"` before `collect_files_to_archive`
    reads anything. Released after the git commit step, or after the
    `--no-commit` notice.
  - **Unpack branch:** `archive_writer_lock_acquire "zip-old unpack" …`, with
    the same dirs, before `cmd_unpack`, released after it returns.
- **Callers propagate the failure:**
  - in `archive_files`: `_archive_single_bundle … || { warn "…"; return 1; }`,
    reading the count from `_AIT_BUNDLE_COUNT` (no `$( )`);
  - in `main`, both `archive_files …` calls (now direct, see "Lock lifetime
    covers every publication") get `|| _zip_old_fail "bundle write failed"`.
    This prevents a commit after a failure.
- **Run manifest (what this run changed).** Global arrays `ZIP_OLD_PUBLISHED`
  and `ZIP_OLD_REMOVED`, plus `ZIP_OLD_UNCERTAIN` and `ZIP_OLD_BACKUPS` (the
  status-2 publish above), all initialised empty in `main`.
  `_archive_single_bundle` now runs in the main process, so it appends to them
  directly: the bundle path right after the publish, and each path right after
  its successful `rm` (the merged `.tar.gz`, each loose source).
- **The commit names exactly this run's paths — replaces l.544-571.** The
  directory-pathspec commit goes away entirely: `task_git_commit_scoped` runs
  `git commit -o -- <dirs>`, which takes the **worktree** state of every
  tracked path under those dirs, so a deletion left by an earlier failed run
  (or by another session) would be committed without its bundle. So do the
  globbed `task_git add … || true` and `add -u … || true` lines.
  1. **Eligible paths** from the manifest, in order: every `PUBLISHED` path
     (it exists on disk), and every `REMOVED` path the index still tracks
     (`task_git ls-files --error-unmatch -- "$path"`). A removed path git never
     tracked has nothing to commit, and naming it would be a pathspec error, so
     it is left out.
  2. **Commit with the owned-staging helper**, `ait_commit_paths_staging_untracked
     "$commit_msg" <eligible paths>` (`lib/task_utils.sh`, t1702, already used
     by `aitask_task_commit.sh` and `aitask_metadata_commit.sh`):
     - it `add`s **only** the untracked paths, which are the new bundles,
       recording each in `AIT_STAGED_BY_US` before the `add`;
     - a tracked path (a rewritten bundle, a removed loose file or `.tar.gz`)
       is **never staged**: `commit -o` takes its worktree state, so a deletion
       is recorded by the commit itself and never sits staged in the shared
       index;
     - on any `add` or commit failure it unstages exactly what it staged, so
       the index is as it was before the run.
     - `main` arms `trap 'ait_unstage_staged_by_us' EXIT` (then
       `ait_archive_rearm_exit_trap`, as `aitask_task_commit.sh` does) before
       the call, for a signal or a guard exit in between.
     Return 0 → committed; 2 → `warn "Nothing to commit"`; 1 → `die` below.
  3. **Verify HEAD after the commit:** for every `PUBLISHED` path,
     `task_git rev-parse HEAD:<path>` equals `task_git hash-object <path>`;
     for every eligible `REMOVED` path, `task_git cat-file -e HEAD:<path>`
     fails. Before the check, record `ZIP_OLD_COMMIT_SHA=$(task_git rev-parse
     HEAD)` right after the helper returns 0. A mismatch →
     `_zip_old_fail --after-commit "HEAD does not match the published file:
     <path>"` (below).
  4. A hook phase `after_commit` is called between steps 2 and 3
     (`AIT_ARCHIVE_WRITER_HOOK`, test-only), so a test can create a real
     mismatch after a real commit.
  - The `--no-commit` path is unchanged: nothing is staged.
- **Failure messages state the real guarantees.** One helper,
  `_zip_old_fail [--after-commit] <reason>`, ends every failure after the lock
  is taken. It prints, then `die`s. It has two modes, which never mix:

  **Before a commit exists** (bundle write, preflight-passed run failing later,
  commit attempt failing) — no flag:
  - the reason;
  - **what the run already changed**, from the manifest: when it is non-empty,
    `This run already published <n> bundle(s) and removed their loose files;
    they are in the working tree, uncommitted:` and the paths. When the
    manifest is empty: `Nothing was changed.`;
  - **possibly replaced, unverified** (from `ZIP_OLD_UNCERTAIN`): `<path> may
    already hold an unverified new bundle; its loose sources and .tar.gz were
    kept`, and for each backup, `the original bytes are kept in <backup>`.
    When this list is non-empty, `Nothing was changed.` is never printed;
  - **a ready-to-run commit command only when it is safe**, i.e. only when
    the manifest is non-empty, `ZIP_OLD_UNCERTAIN` is empty, **and**
    `ZIP_OLD_INPUTS_CLEAN=true`. An unverified bundle is never offered for
    commit. The command
    is `./.aitask-scripts/aitask_task_commit.sh -m "ait: Archive old files to
    numbered bundles" <eligible paths>`. It works because zip-old never stages
    a deletion: each removed path is still in the index, so
    `aitask_task_commit.sh`'s `_is_tracked` keeps it, and its commit goes
    through the same helper. It is safe only on clean inputs: a rewritten
    bundle then holds every record its HEAD version held, plus this run's.
  - **With `ZIP_OLD_INPUTS_CLEAN=false`** (a `--no-commit` run over a bundle
    that already had pending changes, such as an earlier unpack's), **no
    command is printed.** Instead: `These bundles already had uncommitted
    changes before this run (listed below), so committing only this run's
    files could drop a record that is now only in an uncommitted loose file.
    Review ./ait git status -- aitasks/archived aiplans/archived and commit
    the related changes together.` followed by `ZIP_OLD_PENDING`.

  **After a commit exists** (`--after-commit`, only from the HEAD check):
  - `zip-old: commit <ZIP_OLD_COMMIT_SHA> was made, but <reason>. The commit
    is kept; inspect it with ./ait git show --stat <sha> and compare it with
    the working tree.`;
  - **no** "uncommitted" text, **no** `Nothing was changed.`, **no** commit
    command (re-running it would commit on top of a commit that already
    exists), and no index-state line (the commit consumed the staging).

  In the pre-commit mode only:
  - **the index state, stated conditionally**, only after a commit attempt:
    "the entries this run staged were unstaged", **unless**
    `ait_unstage_staged_by_us` printed its mid-operation warning (the data
    worktree is mid-merge/rebase, so it left them staged and named them). Then
    the message says: `Some entries were left staged — follow the warning
    above before running the commit command.` The helper's own warning is
    printed unchanged, never suppressed or reworded. The case is detected from
    `ait_data_inprogress_state` (the same check the helper makes), read
    before the cleanup.
  - The bundle-write `die` in `main` (`archive_files … || …`) goes through
    this helper too, replacing the fixed "earlier bundles in this run were
    written" text.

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
3. **Decide every id of the requested family first, read-only.** Nothing on
   disk changes in this step; it works on the temp extractions only.
   - **Only the requested family is decided**: for `unpack <N>`, the parent id
     `<p><N>` and the child ids `<p><N>_<M>`, with the same id rule as
     `_archive_classify_lower`. Every other record in the pair is a
     **neighbour**: it is never restored, never removed from `merged/`, and
     its loose files are never inspected. A neighbour's loose duplicates or
     renamed copies can therefore neither produce a conflict nor block the
     requested restore. Neighbours are carried into the rewritten `.tar.zst`
     by the stack exactly like any other `MERGE` member, and a gz neighbour
     that is `AMBIG` keeps the `.tar.gz`, as in step 2.
   - **Family record ids are collected from both raw extractions, `zst/` and
     `gz/`,** not from `merged/`. The stack has already dropped same-name gz
     copies as `DUP`, and a conflict must see every copy that the pair holds.
   - **Stray child members are refused, not restored.** A family member whose
     id is a child (`<p><N>_<M>`) but which sits at the archive's top level
     (`<p><N>_<M>_*.md`, not under `<p><N>/`) matches unpack's family pattern,
     but no resolver reads a loose child there: `resolve_task_file`'s loose
     lookup and `archive_child_member_regex` both require the `<p><N>/` dir.
     Restoring it to its member path would create a loose record that no
     lookup finds; moving it to the canonical `<p><N>/` path would silently
     rename it. So any stray child member of the family is a **conflict**
     (`stray_child`), and step 4 leaves the location exactly as it was,
     naming the member and the canonical path it would belong at.
   - For each id, find the **existing loose records** at the restore location,
     **by id, not by name**, so renamed files count:
     - a parent id `<p><N>`: `$base_dir/<p><N>_*.md`, excluding child names;
     - a child id `<p><N>_<M>`: the canonical `$base_dir/<p><N>/<p><N>_<M>_*.md`
       **and** a stray top-level `$base_dir/<p><N>_<M>_*.md`. A stray loose
       child counts as a loose record for its id, so it can never be paired
       silently with a canonical restore.
     - Any glob match that is **not a regular, non-symlink file** (a directory
       or symlink named like a record) is a **conflict** (`nonregular`): it can
       be neither kept as a record nor replaced.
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
   - **Atomic loose publish:** `_archive_copy_file` the winner to the sibling
     `.<name>.tmp.$$`. Re-check that no loose record for the id appeared, then
     `_archive_place_file <temp> <dest> new` (which refuses any existing
     `<dest>`, a directory included, and verifies the moved bytes), then `cmp`
     the destination with the winner. Any failure before the placement, or
     status 1 → `rm -f` the temp and `die`, with the bundles still unchanged.
     Status 2 → `die` naming the destination as possibly written and
     unverified, removing nothing. The bundles are still unchanged, so the
     archive copy survives.
   - Remove the winner from `merged/` and print `UNPACKED_TASK:` /
     `UNPACKED_PLAN:` as today — **unless the id is pinned** (below).
   - **Pin rule (renamed copy retained in the gz).** When the `.tar.gz` holds
     an `AMBIG` copy of a family id (same id, different name from the winner),
     that gz is kept, so its stale copy survives. If the winner then left the
     `.tar.zst`, a rerun would find the gz copy as the only archive record and
     meet the restored loose file under a different name: a false `renamed`
     conflict. So the winner of a pinned id **stays in `merged/`**, and the
     rewritten `.tar.zst` keeps it. The pair then still encodes precedence
     (zst `t50_new` > gz `t50_old`), and the loose copy outranks both.
     - The same pin applies to the `LOOSE_KEPT` row of the table: the winner is
       dropped from `merged/` only when the id has no `AMBIG` gz copy.
     - On a rerun the stack drops the gz copy as `AMBIG` again, the winner is
       the zst `t50_new`, the loose file has the same name, and the decision is
       `LOOSE_KEPT` — exit 0, nothing rewritten.
   - The loose copy comes first and the bundle change after: this is the order
     `aitask_archive.sh`'s stable-view comment relies on.
   - **Exit status:** any `UNPACK_CONFLICT` → exit 1. `UNPACKED_*` and
     `LOOSE_KEPT` alone → exit 0. `LOOSE_KEPT:` and `UNPACK_CONFLICT:` are new
     informational lines; `NOT_IN_ARCHIVE` keeps its meaning.
6. **Bundle step** (only when there is no conflict). Prune empty dirs.
   - **Nothing to change** → when no family id was restored or dropped and
     there is no `.tar.gz` that this step may delete, the pair is left
     untouched (no republish of identical content). This is what makes a
     rerun a no-op.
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
- The same page, item 6 (l.298, "If an existing archive is corrupted, creates a
  backup before starting fresh"): a bundle is treated as corrupted only when
  its bytes read cleanly and show recognized corruption (not a zstd file, a
  truncated or checksum-failing frame, or a broken tar stream); it is copied to
  the first free `.bak`/`.bak.N` and then replaced. A bundle that cannot be
  read for any other reason — permissions, I/O, a decoder resource limit —
  stops the run before that bundle or its loose files change. Bundles
  archived earlier in the same run stay written, with their loose files
  removed. Add sentences:
  - the commit contains only the files this run changed;
  - zip-old refuses to start when a bundle it would rewrite has uncommitted
    changes (for example after `ait zip-old unpack`): commit those first;
  - when a run stops **before its commit** after writing some bundles, nothing
    is committed, and the error lists the files already changed. It adds the
    command that commits them together only when the bundles had no earlier
    uncommitted changes; with `--no-commit` over such bundles it asks you to
    review `./ait git status` and commit the related changes together instead.
    If the task data is in the middle of a merge or rebase, any files the run
    had staged stay staged; the warning names them;
  - in the rare case the check **after** the commit fails, the commit stays
    and the error names it, so you can inspect it.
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
  - **Mixed-content legacy archive (new).** `old.tar.gz` holds
    `t150_example.md` and `manifest.txt`. Run `--delete-old`. Expect:
    - exit 0, `t150` rebucketed into its numbered bundle;
    - `old.tar.gz` **kept** and byte-identical, with a warning naming
      `manifest.txt`;
    - the dry run beforehand prints `keeps source: manifest.txt`.
    Pre-fix: `old.tar.gz` deleted and `manifest.txt` lost. Variants:
    - `manifest.txt` also in `old.tar.zst` (`DUP`) → `old.tar.gz` deleted;
    - a symlink member in `old.tar.gz` → `FAILED`, both legacy archives and
      every numbered bundle byte-identical;
    - **convert:** a numbered `.tar.gz` holding `t50_done.md` and `notes.txt`
      beside its `.tar.zst` → after `--delete-old` the `.tar.zst` lists both
      and the `.tar.gz` is gone.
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
    - (iii) **truncated tar inside a valid zstd frame** (real corruption,
      `CORRUPT:tar_stream`): recovery proceeds as in (i).
    - (iv) **failure after the rename** (the fake destination-only `cksum`
      from Group M): the rename happens, then verification fails. Expect:
      - a non-zero exit, and no commit;
      - `old0.tar.zst.bak.1` exists and holds the garbage bytes, so at least
        one file in the fixture holds the original bytes (sha256 match);
        the pre-existing `.bak` is byte-identical;
      - the loose sources are still present;
      - the message names `old0.tar.zst` as possibly replaced and
        unverified, names `old0.tar.zst.bak.1` as holding the original, has
        no `aitask_task_commit.sh` line, and no `Nothing was changed.`.
      Mutant control: the "always `rm -f` the new backup on publish failure"
      branch. The sha256 search then finds **zero** copies of the original
      bytes, and the test catches it.
  - **Extraction failure on a healthy bundle (no positive evidence).** The live
    `old0.tar.zst` is a valid bundle holding `t10_a`, plus a new loose `t12_new`,
    in a committed fixture repo. A fake `tar` early on `PATH` exits 1 when
    called with `-x` and passes every other call (`-t`, `-c`) to the real one,
    so the listing-based classifier still reads the bytes cleanly. Run plain
    `zip-old` (commit enabled). Expect:
    - a non-zero exit naming the bundle and `not_reproducible`;
    - the live bundle byte-identical (sha256), still listing `t10_a`;
    - no `old0.tar.zst.bak*`, no `.*.tmp.*` left;
    - the loose `t12_new` still present;
    - HEAD unchanged (same commit id) and `git status --porcelain` showing no
      change under the archive dirs.
    Pre-fix: exit 0, a commit whose `old0.tar.zst` holds only `t12_new`, and
    `t10_a` only in an untracked `.bak`. A second variant makes the live
    bundle unreadable (`chmod 000`, skipped as root) → `UNREADABLE:io`, same
    assertions.
  - **Commit failures and recovery.** A committed fixture repo with a new loose
    `t12_new` whose bundle `_b0/old0.tar.zst` does not exist yet. A fake `git`
    early on `PATH` passes every call to the real git (resolved before `PATH`
    is changed), except the one it is told to fail:
    - (a) **`add` of the bundle fails** (an `add` naming a `_b*/old*.tar.zst`
      path exits 1);
    - (b) **the commit fails** (any `commit` exits 1), after the helper has
      already staged the bundle.

    For each, run plain `zip-old`. Expect:
    - a non-zero exit, with the message ending in the ready-to-run
      `aitask_task_commit.sh` line naming `old0.tar.zst` and `t12_new`;
    - HEAD unchanged: `git ls-tree -r HEAD` still lists the loose `t12_new` and
      not `old0.tar.zst`, so no commit holds the deletion without its bundle;
    - **nothing staged:** `git diff --cached --quiet` succeeds, and the deletion
      of `t12_new` is unstaged (`git ls-files --error-unmatch` still finds it);
    - `old0.tar.zst` on disk lists `t12_new`.

    Then run the printed recovery command without the fake `git`. Expect
    `COMMITTED:` and no `SKIPPED:` line; HEAD lists `old0.tar.zst` (with the
    on-disk blob) and not `t12_new`; `git diff --cached --quiet` succeeds; and
    `git status --porcelain` is clean for the archive dirs.

    Pre-fix: (a) exits 0 with a commit whose tree has neither `t12_new` nor
    the bundle. Mutant control: the previous draft's `add -u` staging, where
    recovery prints `SKIPPED:unknown:…t12_new.md` and HEAD keeps both the
    loose record and the bundle while the deletion stays staged.
  - **Two runs: a failed run's leftovers are not committed by the next.**
    Fixture: as above, plus a loose archived `t150_other.md` (bundle
    `_b0/old1.tar.zst`) and an **unrelated tracked change** under the archive
    dir that zip-old does not archive (a modified archived file it skips as
    still relevant, e.g. a child of an active parent).
    1. Run zip-old with fault (a), restricted to `t12_new` (move
       `t150_other.md` aside until step 2): it fails and leaves an untracked
       `old0.tar.zst` and an unstaged deletion of `t12_new`.
    2. Restore `t150_other.md` and run zip-old without the fault: it publishes
       `old1.tar.zst` and commits.

    Expect the new HEAD to:
    - list `old1.tar.zst` and not `t150_other.md`;
    - still list `t12_new` and not `old0.tar.zst`: run 1's deletion is not
      committed without its bundle;
    - hold the skipped file's committed bytes, not the modified ones.
    And the worktree to keep every earlier change unstaged: `old0.tar.zst`
    untracked, `t12_new` deleted, the skipped file modified,
    `git diff --cached --quiet` succeeding.
    Mutant control: the directory-pathspec `task_git_commit_scoped --no-stage`
    commit. It commits `t12_new`'s deletion without `old0.tar.zst`, plus the
    skipped file's modification, and the HEAD assertions catch it.
  - **Success control:** without any fault, the new commit's tree lists
    `old0.tar.zst` with the on-disk blob and not `t12_new`, and
    `git status --porcelain` is clean for the archive dirs.
  - **Same bundle, two operations: unpack, then archive.** A committed
    `_b0/old0.tar.zst` holds `t12_a.md` and `t13_b.md`.
    1. `zip-old unpack 12` (it does not commit): loose `t12_a.md` (untracked),
       and `old0.tar.zst` now holds only `t13_b`.
    2. Keep `t12_a` loose with an active task depending on it, so zip-old
       skips it as still relevant, and add a new loose archived `t14_c.md`.
    3. Run plain `zip-old`.

    Expect a non-zero exit naming `old0.tar.zst` as having uncommitted changes,
    with HEAD and the working tree unchanged (sha256 of the bundle, the loose
    files still present). Then commit step 1's changes with
    `aitask_task_commit.sh` (`old0.tar.zst` and `t12_a.md`), rerun zip-old, and
    check the **committed record set**. Over `git ls-tree -r HEAD`, plus the
    member lists of the bundles in HEAD (`git show HEAD:<bundle> | zstd -dc |
    tar -tf -`), ids 12, 13 and 14 each appear exactly once: 12 loose, 13 and
    14 in `old0.tar.zst`.
    Mutant control: the preflight removed. zip-old exits 0, and the HEAD record
    set lacks id 12; its only copy is the untracked loose file.
  - **A run that fails after publishing.** Two loose files in different
    bundles (`t12_x` → `old0`, `t150_y` → `old1`), where `old1.tar.zst` is a
    valid bundle made unextractable for this run (the fake `tar -x` scoped to
    `old1`). Expect:
    - a non-zero exit;
    - `old0.tar.zst` published and the loose `t12_x` removed;
    - `old1.tar.zst` and the loose `t150_y` byte-identical;
    - HEAD unchanged;
    - the message lists `old0.tar.zst` and `t12_x.md` and prints the
      `aitask_task_commit.sh` command; running it commits exactly those two.
    Plus a run that fails on its first bundle prints `Nothing was changed.`
  - **Partial `--no-commit` run after an earlier unpack.** A committed
    `_b0/old0.tar.zst` holds `t12_a` and `t13_b`, and `_b0/old1.tar.zst` is a
    valid bundle.
    1. `zip-old unpack 12`: `t12_a` is loose and untracked, and `old0` is
       dirty.
    2. Keep `t12_a` loose (an active dependent), add loose `t14_c` (→ `old0`)
       and `t150_d` (→ `old1`), and make `old1` unextractable for this run
       (the fake `tar -x` scoped to `old1`).
    3. Run `zip-old --no-commit`.

    Expect a non-zero exit, `old0` published with `t13_b` and `t14_c`, and the
    message to list `old0.tar.zst` and `t14_c.md` and carry the "already had
    uncommitted changes" text with the `old0` status line. It must hold **no**
    `aitask_task_commit.sh` line. As the guard's proof, the test builds the
    manifest-only command the unsafe version would have printed and runs it in
    a scratch clone of the fixture. HEAD then lacks id 12 entirely, which is
    the loss the suppression prevents. Control: the same partial
    `--no-commit` run **without** step 1 prints the command, and running it
    leaves ids 12, 13 and 14 each exactly once in HEAD's record set.
  - **Verification mismatch after a real commit.** A clean run archiving
    `t12_new` into `old0`, with `AIT_ARCHIVE_WRITER_HOOK` appending one byte to
    `old0.tar.zst` at `after_commit`. Expect:
    - a non-zero exit;
    - HEAD is a **new** commit, and the message names its sha;
    - the message has no `aitask_task_commit.sh` line, no `uncommitted`, and
      no `Nothing was changed.`;
    - the commit is not rolled back: HEAD still lists the bundle as committed.
  - **Plans dir without bundles.** A run that archives tasks only, with no
    `_b*/old*.tar.zst` under the plan archive dir, commits normally — the
    removed globs no longer fail on it.
  - **Unpack:**
    - (a) **legacy clobber:** `old.tar.zst` holds `t60`, `old.tar.gz` holds
      `t50` and `t61`. `unpack 50` restores `t50`; `old.tar.zst` then holds
      `t60` and `t61`, and `old.tar.gz` is gone. Pre-fix: `t60` is lost.
    - (b) **numbered twin:** `old0.tar.zst` holds `t10`, the `.tar.gz` holds
      `t50`. `unpack 50` finds it; the `.tar.gz` is gone. Assert the **exact**
      loose output: the set of loose files under the archive dir after the run
      equals the set before plus `t50_*.md` and nothing else (no `t10_*.md`),
      and the only `UNPACKED_` line names `t50`. The new `.tar.zst` lists
      `t10` with byte-identical content. Pre-fix: `NOT_IN_ARCHIVE`. Mutant
      control: a scratch copy deciding every id in the pair restores `t10`
      too, and the exact-set assertion catches it.
    - (s1) **stray child member refused:** the zst holds `t50_x.md` and a
      top-level `t50_1_child.md`. `unpack 50` prints
      `UNPACK_CONFLICT:t50_1|stray_child|…` naming the member and the canonical
      `t50/` path, and exits 1. Both archives are byte-identical, and no loose
      file is written (`t50_x` is not restored either, because the location is
      all-or-nothing).
    - (s2) **stray member with an existing canonical loose child:** as (s1),
      plus a loose `t50/t50_1_a.md`. Same conflict, and the loose child is
      byte-identical.
    - (s3) **canonical child, restore then lookup:** the zst holds `t50_x.md`
      and `t50/t50_1_a.md`. `unpack 50` restores both. Afterwards the loose
      resolver for `50_1` (`resolve_task_file 50_1` in a sourced
      `task_utils.sh`) returns `…/t50/t50_1_a.md`, and the one for `50`
      returns `…/t50_x.md`. The first run took both members, so the bundle
      was emptied and deleted. A rerun therefore reports `NOT_IN_ARCHIVE`
      with exit 0 (the contract of test 23), and both loose files stay
      byte-identical. The `LOOSE_KEPT:` assertions belong to fixtures whose
      archive keeps a member for the id: (s4), (f), (h).
    - (s4) **canonical loose child already present:** the loose
      `t50/t50_1_a.md` exists with edited bytes and the zst holds the same
      name. `unpack 50` prints `LOOSE_KEPT:` for it, keeps the edited bytes,
      and restores `t50_x.md`.
    - (s5) **a directory named like a record:** a directory
      `aitasks/archived/t50_x.md/` exists, and the zst holds `t50_x.md`.
      `unpack 50` prints `UNPACK_CONFLICT:t50|nonregular|…`, exits 1, and
      leaves the archives byte-identical and the directory empty. Pre-fix: the
      record lands at `t50_x.md/t50_x.md` and is removed from the bundle.
    - (b2) **unrelated loose conflict does not block the requested restore:**
      the zst holds `t11_c.md` and `t50_x.md`, and loose `t11_a.md` and
      `t11_b.md` exist. `unpack 50` exits 0, restores only `t50_x`, prints no
      `UNPACK_CONFLICT`, keeps both loose `t11` files byte-identical, and the
      new `.tar.zst` still lists `t11_c.md`.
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
    - (f) **renamed, then rerun:** the zst holds `t50_new.md` and `t10_a.md`,
      the gz holds `t50_old.md`.
      - First `unpack 50`: restores only `t50_new.md`; the gz is
        byte-identical and kept; a warning names `t50` and both filenames; the
        rewritten zst still lists `t50_new.md` (pinned) and `t10_a.md`.
      - Second `unpack 50`: exit 0, a `LOOSE_KEPT:` line, no
        `UNPACK_CONFLICT`; the loose `t50_new.md`, the zst and the gz all
        byte-identical (sha256) to after the first run.
      - The lookup winner of 50 (loose first, then
        `_lookup_numbered_then_legacy`) is the loose `t50_new.md` after both
        runs.
      Pre-fix: both restored, or the gz copy missed. Mutant control: a scratch
      copy that drops the pinned winner from `merged/`. Its second run prints
      `UNPACK_CONFLICT:t50|renamed|…` and exits 1, and the test catches it.
  - **Archive mode, renamed twin record:** the twin gz holds `t10_old.md`, the
    zst holds `t10_new.md`. The new zst does not list `t10_old.md`, and the gz
    is kept with a warning.
  - **Directory at a destination, sources preserved.**
    - Stage collision: the existing `old0.tar.zst` holds a member
      `t50_x.md/nested.md`, and a loose `t50_x.md` is eligible. Expect a
      non-zero exit, the loose `t50_x.md` still present and byte-identical,
      `old0.tar.zst` byte-identical, and no commit. Pre-fix: the bundle gains
      `t50_x.md/t50_x.md` and the loose source is removed.
    - Target collision: `_b0/old0.tar.zst` is a **directory**, and a loose
      `t12_new` is eligible. Expect a non-zero exit, the loose `t12_new`
      present, the directory still empty, no `.*.tmp.*` anywhere under
      `_b0/`, and no commit. Pre-fix: the bundle lands inside the directory and
      the loose source is removed.
  - **Misplaced loose child, archive then unpack.** Loose `t50_parent.md` and a
    top-level `t50_1_child.md` are both eligible, and there is no bundle.
    Run zip-old. Expect:
    - exit 0, and `old0.tar.zst` lists `t50_parent.md` only;
    - `t50_1_child.md` still loose and byte-identical, with a warning naming
      it and `t50/`.
    Then run `unpack 50`. Expect exit 0, `UNPACKED_TASK:` for `t50_parent`, no
    `UNPACK_CONFLICT`, and the stray loose child byte-identical.
    Pre-fix: both files are bundled and removed (reproduced by the reviewer
    with the current collector), and with the section 4 refusal the later
    unpack reports `stray_child` and restores nothing.
  - **Duplicate ids in the loose batch, bundle absent.** No `_b0/old0.tar.*`
    exists; loose `t50_a.md`, `t50_b.md` and `t51_c.md` are eligible. Expect:
    - exit 0, and a new `old0.tar.zst` listing only `t51_c.md`;
    - `t50_a.md` and `t50_b.md` still loose and byte-identical, with a warning
      naming `t50` and both filenames;
    - `unpack 50` afterwards is `NOT_IN_ARCHIVE` (nothing of id 50 was
      bundled) and changes nothing.
    A child-id variant (`t60/t60_1_a.md`, `t60/t60_1_b.md`) behaves the same.
    Pre-fix: both `t50` files bundled, both loose files removed, and a later
    `unpack 50` reports `UNPACK_CONFLICT:t50|archive|…`.
  - **Archive mode, renamed loose record over a gz-only bundle:**
    `_b0/old0.tar.gz` holds `t10_old.md` ("stale"), there is no `.tar.zst`,
    loose `t10_new.md` ("auth") is eligible for archiving, plus loose `t12`.
    Before and after, record the lookup winner of 10: loose first, then
    `_lookup_numbered_then_legacy` with `archive_parent_member_regex`, plus
    the content. Expect:
    - the winner is "auth" before and after;
    - `t10_new.md` is still loose and byte-identical, and a warning names
      `t10` and both filenames;
    - the new `old0.tar.zst` lists `t10_old.md` and `t12`, and **not**
      `t10_new.md`;
    - the `.tar.gz` is removed (its member is accounted for in the zst);
    - `t12` is removed from loose.
    Variant over an existing `.tar.zst` holding `t10_old.md`: same
    assertions. Mutant control: the draft's by-name overlay. Both names land
    in one `.tar.zst` and the loose `t10_new` is removed, which the
    "still loose" and "not listed" assertions catch.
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
  - **Each writer runs with its own `TMPDIR`** (`$T/tmp_main`, `$T/tmp_linked`),
    exported per invocation. The `ait_lock_dir` fallback lives under
    `$TMPDIR`. Its root key differs by version: per script checkout before,
    and per git common dir with the concurrent t2510_2 `stale_lock.sh` (l.118-142),
    under which two linked checkouts sharing one `TMPDIR` already meet. With
    separate `TMPDIR`s the fallback paths differ under **both** versions,
    while the data-admin-dir lock does not depend on `TMPDIR` at all. So the
    fixture separates the two keys without depending on, or editing,
    `stale_lock.sh`.
  - **Preconditions:**
    - with the two `TMPDIR`s, the checkouts' `ait_lock_dir archive_writers`
      paths **differ**. A `TMPDIR`-keyed lock therefore cannot serialize these
      writers;
    - `archive_writer_lock_dir` prints the **same** path from both checkouts,
      and that path does not depend on `TMPDIR` (one checkout re-run under the
      other's `TMPDIR` prints it unchanged).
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
    - (i) **lock disabled as a whole:** `archive_writer_lock_acquire` stubbed
      to succeed **and** every ownership check stubbed to pass:
      `archive_writer_lock_owned` returns 0, and `_archive_guarded_op`
      runs its operation directly, with no guard and no token re-check. Stubbing only
      the acquire would leave no owner record, so the ownership checks would
      refuse every publication and the mutant would never reach the overwrite
      it is meant to show;
    - (ii) the previous draft's key, `archive_writer_lock_dir` returning
      `ait_lock_dir archive_writers`. Here the real acquire writes a real
      token into that per-`TMPDIR` dir, so the ownership checks pass without
      stubbing.

    In both, with the per-writer `TMPDIR`s above, the test first asserts that
    **both writers published**: zip-old in step 2 exits 0 and prints its
    bundle publication, and migration in step 3 exits 0 with its `Merged
    numbered archive` line. Only then does it check that `t12_new` is missing
    from `old0.tar.zst`, overwritten by migration's stale publish. A mutant in
    which either writer was refused fails the test as "mutant did not
    publish", never as a pass. This proves the test catches an unserialized
    writer, and a `TMPDIR`-rooted key in particular, whichever
    `stale_lock.sh` root rule is installed.
  - **Same checkout:** the interleaving also runs with both writers in the main
    checkout, to catch the ordinary case.
  - **Unpack is covered too:** while migration is held at `after_read`,
    `zip-old unpack 10` exits non-zero with the same message, and nothing
    changes.
  - **Dead holder:** a writer killed by the hook at `after_read` (exit 99)
    leaves a lock that the next writer reclaims, so the next run succeeds.
  - **Kill only the main shell while the writer is paused after reading.**
    This is the round-1 race; the exit-99 test does not exercise it.
    Fixture: `_b0/old0.tar.zst` holds `t10_a`, plus a loose archived
    `t12_new`.
    1. Start writer A as `bash .aitask-scripts/aitask_zip_old.sh --no-commit`
       in the background, so `$!` is A's main shell. Its hook at `after_read`
       records its own pid and its `$PPID` (the process that called it: A's
       main shell after the fix, the surviving subshell in the mutant),
       creates `reached` and waits for `go`.
    2. Once `reached` exists, `kill -9` **only** `$!`. The hook process
       survives as an orphan.
    3. Add a loose archived `t15_late`, run writer B (`zip-old --no-commit`)
       and expect exit 0. B reclaims the dead lock and publishes
       `old0.tar.zst` holding `t10_a`, `t12_new` and `t15_late`, removing the
       loose files. Record the bundle's sha256.
    4. Create `go`, then poll `kill -0` (bounded, failing the test on timeout)
       until **both** recorded pids are gone: the hook, and the process that
       called it. Once that caller has exited, nothing of A is left that could
       publish, so the check in step 5 is final, not timing-dependent.
    5. Expect `old0.tar.zst` unchanged (same sha256, still listing
       `t15_late`), and no `.*.tmp.*` file left.
    Mutant control: a scratch copy keeping `cnt=$(_archive_single_bundle …)`
    with the hook called inside it and without the `archive_writer_lock_owned`
    check. Its subshell survives step 2 and publishes its stale read after
    `go`, so step 5 finds `t15_late` missing. A second mutant keeps the
    subshell but adds the check: the publish is refused (`not the lock holder
    process`), and step 5 passes. This shows the check alone already closes
    the race.
  - **Kill the main shell after the rename was dispatched** (the stale-rename
    race, with a deterministic pause). Fixture: `_b0/old0.tar.zst` holds
    `t10_a`, plus a loose archived `t12_new`.
    1. Start writer A (`zip-old --no-commit`) in the background; `$!` is its
       main shell. Its hook at `before_rename` records its pid and `$PPID`
       (the guarded rename child), creates `reached` and waits for `go`.
    2. Once `reached` exists, `kill -9` **only** `$!`. The rename child (guard
       holder) and the hook survive.
    3. Add a loose archived `t15_late` and run writer B (`zip-old
       --no-commit`). Expect a non-zero exit with the "another archive writer"
       message: the lock's holder is dead, but its guard is held by A's live
       rename child, so the reclaim is refused. `old0.tar.zst` is
       byte-identical to the fixture, and `t15_late` is still loose.
    4. Create `go`, then poll `kill -0` (bounded) until both recorded pids are
       gone. `old0.tar.zst` now holds A's bundle (`t10_a`, `t12_new`).
    5. Rerun B. Expect exit 0: B reclaims the dead-record guard and the dead
       lock, and publishes `old0.tar.zst` holding `t10_a`, `t12_new` and
       `t15_late`. No `.*.tmp.*` is left. `<lock>.gc` is gone after B
       releases, and no guard record of A remains.
    Mutant control: `_archive_guarded_op` spawning its `mv` child with no
    guard and no token re-check, with the same `before_rename` pause. Step 3
    then succeeds (B publishes with `t15_late`), and after `go` A's rename
    lands over it. The final listing lacks `t15_late`, and the test asserts
    that B's step 3 published before it checks for the loss.
  - **TERM to the guarded child after token validation.** Same fixture and
    pause (`before_rename`, whose `$PPID` is the guarded child).
    1. Start writer A; once `reached` exists, send `TERM` to the guarded
       child's pid (not to A's main shell), then create `go` so the hook
       returns and bash runs the trap.
    2. Expect:
       - the child exits without dispatching: no `<dispatch_file>`, and
         `old0.tar.zst` byte-identical to the fixture;
       - `<lock>.gc` released;
       - **A's main shell is not killed by the re-raise**: it is still alive
         after the child exits, and it then exits non-zero by itself through
         its status-1 path ("nothing replaced"), with `t12_new` still loose.
    3. Variant with a competing writer: `kill -9` A's main first, then TERM
       the child and create `go`. Run B: exit 0, and B's bundle (with
       `t15_late`) is published. Wait until the child pid is gone and check
       that B's bundle is byte-identical, i.e. A never renamed.
    Mutant control: the child run as a `( )` subshell. TERM then kills A's
    main shell (step 2 fails), and in the variant A's `mv` lands over B's
    bundle, so the listing lacks `t15_late`.
  - **Delayed archive deletion: unpack's empty-bundle cleanup with a
    competing writer.** Fixture: `_b0/old0.tar.zst` holds only `t10_a`, and an
    active task depends on `t10`, so zip-old skips the restored loose `t10_a`.
    1. Start A as `zip-old unpack 10` in the background, with a hook at
       `before_remove` that records its pid and `$PPID`, creates `reached`
       and waits for `go`. By then `t10_a` is restored loose.
    2. `kill -9` A's main shell only.
    3. Add a loose archived `t11_b` (bundle `old0`) and run B (`zip-old
       --no-commit`). Expect refusal with the "another archive writer"
       message: A's guard is held by its live removal child. Nothing changes.
    4. Create `go`, and wait until both recorded pids are gone. Both
       archives of the pair are now removed (A's cleanup completed).
    5. Rerun B. Expect exit 0, `old0.tar.zst` listing exactly `t11_b`, and the
       loose `t10_a` untouched. No A process is alive at this point, so the
       bundle's survival is final.
    Mutant control: the removal done by a plain `rm -f` child, without the
    guard, with the same pause. Step 3 succeeds (B publishes `old0.tar.zst`
    with `t11_b` and removes the loose `t11_b`), then after `go` A's `rm`
    deletes B's bundle, so `t11_b` exists nowhere. The test asserts B
    published before it checks for the loss.
    The same shape, without a separate test per site, covers zip-old's
    `.tar.gz` and loose-source removal and migrate's source deletion: one
    parametrized case per site checks that the `before_remove` pause holds the
    guard (a contender is refused while it is paused).
    Plus two status cases, in Group M: a rename child refused by a foreign
    token returns status 1, leaves `<dest>` byte-identical and releases the
    guard; a `mv` that fails after `exec` (a fake `mv` exiting 1) returns
    status 2, and the main process releases the guard with the recorded mark
    (`<lock>.gc` absent afterwards). Also in Group M: a child killed before
    the dispatch (no `<dispatch_file>`) maps to status 1 whatever its exit
    status; `remove` with one path made undeletable (a non-empty dir at the
    path, so `rm -f` fails) maps to status 2, and the caller records only the
    verifiably absent paths as removed; an unknown `<op>` exits 64 without
    touching anything.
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
   - Use it in every new writer case. The expected map depends on where the
     case ends:
     - **success:** the map before, plus the new files, minus the unpacked
       ones, by the precedence above;
     - **failure before any publication** (refusals, preflight, conflicts,
       unreadable bundles, status-1 publish): the before map exactly;
     - **failure after a partial publication** (the run that fails after
       publishing, the partial `--no-commit` run): the bundles the case names
       as published hold their expected content, their removed loose sources
       are gone, and every other archive and loose source matches the before
       map;
     - **status-2 post-rename failure** (corrupt-target iv): no record is
       lost. Every record of the before map is still present in at least one
       file of the location (the kept `.bak.N`, the kept loose sources, the
       kept gz), and the live path's content is asserted only as "possibly
       replaced";
     - **failure after a commit** (the `after_commit` mismatch): the map
       matches the committed tree, not the before map.
   - Each case also records, before and after, the lookup winner (archive,
     member and content) of every id in the fixture. It must be unchanged,
     except for an id that intentionally moved into a numbered bundle, which
     keeps the same content.
   - Every zip-old case that commits also compares the new HEAD tree
     (`git ls-tree -r HEAD` over the archive dirs) with the working tree: each
     published bundle is in HEAD with the on-disk blob (`git hash-object`), and
     no removed path is in HEAD. Each zip-old case that fails **before** its
     commit expects HEAD unchanged. The `after_commit` mismatch case instead
     expects a **new** HEAD whose tree holds the bundle as committed (the
     blob before the hook's byte was appended) and the removed paths absent,
     with the working-tree bundle differing from that blob.
   - Re-run every suite in the verification block.
   - On the real repo, capture `./ait migrate-archives --dry-run` and
     `./ait zip-old --dry-run` before editing and after. Both are read-only
     here. The outputs must be identical, except for `keeps source:` lines from
     the new member accounting, each of which must name a real non-record
     member of that archive. Any other difference is a regression to fix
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
shellcheck .aitask-scripts/lib/archive_utils.sh .aitask-scripts/lib/archive_guarded_op.sh .aitask-scripts/aitask_migrate_archives.sh .aitask-scripts/aitask_zip_old.sh .aitask-scripts/aitask_revert_analyze.sh
(cd website && python3 check_links.py --build)
```

### Upstream defect to record (Final Implementation Notes → Step 8b)

- `.aitask-scripts/lib/task_utils.sh:4209,4268,4317 — the resolve_task_file /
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

Work stays on the current branch (`main`). Every commit names its paths: the
working tree carries other sessions' uncommitted edits.

## Plan verification (2026-12-15, pick of t2517_1)

- No commit has touched any target file since the plan was written (plan commit
  e91f86b92, 09:44): `archive_utils.sh`, `aitask_migrate_archives.sh`,
  `aitask_zip_old.sh`, `aitask_revert_analyze.sh`, `stale_lock.sh`,
  `task_utils.sh`, the four test files and both docs pages.
- Spot-checked anchors still hold: the convert skip block
  (`aitask_migrate_archives.sh` l.122-127), the rebucket overlay
  (`copy_tree_contents` after the zst extract, ~l.286-298),
  `_archive_single_bundle` (`aitask_zip_old.sh` l.225-262, `mv … .bak`, `((count++))`,
  `zstd -f -o` in place), both legacy-only loops in `_find_file_location`
  (`aitask_revert_analyze.sh` l.445-453, l.468-476), the t2506 helpers
  (`_all_archive_paths` l.552, `_archive_members_unique` l.570,
  `_lookup_numbered_then_legacy` l.634), `ait_pull_mutex_acquire` /
  `_ait_data_gitdir`, `stale_lock_acquire` / `stale_lock_describe` /
  `_STALE_LOCK_GC_WINDOW_DEFAULT`, Group L in `tests/test_archive_utils.sh`
  (so the new group is M), `issue-integration.md` items 4-5 (l.296-297), and
  `aitask-web-merge.md` l.124.
- Corrected: the `task_utils.sh` parent-pattern line numbers (now 4209, 4268,
  4317) in Context and in the upstream-defect record.
- `task_utils.sh` and `.claude/skills/aitask-web-merge/SKILL.md` no longer
  carry uncommitted edits. The scope stays as approved: both remain recorded
  upstream defects, not edits in this child.
- `tests/test_archive_writer_lock.sh` does not exist yet, as expected (new file).
- User review at verification raised three defects, each checked against the
  code and reproduced by the reviewer; all are now in scope (Context, "Found at
  plan verification"):
  - zip-old staging (`aitask_zip_old.sh` l.544-546) → a run manifest and a
    commit of exactly its paths, with fault-injection tests on the commit tree
    (section 3, section 7; reworked in the second round below);
  - extraction failure treated as corruption → `_archive_classify_unreadable`
    positive-evidence gate (section 1, section 3, tests; narrowed in the second
    round below);
  - rebucket skips non-`.md` members and then deletes the source → the member
    accounting rule (section 2 Step B, `_archive_extract_checked` accounting,
    tests).
- Second review round (three more defects, each checked against the code):
  - the directory-pathspec commit (`task_git_commit_scoped` → `commit -o --
    <dirs>`) commits an earlier failed run's unstaged deletion → the commit
    now names only this run's eligible paths through
    `ait_commit_paths_staging_untracked`, with a two-run regression;
  - `add -u` staging breaks the `aitask_task_commit.sh` recovery
    (`SKIPPED:unknown` for a staged deletion) → no deletion is ever staged;
    `commit -o` records it, and the helper unstages what it staged on failure;
  - `zstd -t` failing is not corruption evidence (probed: a resource limit
    fails a healthy bundle with exit 1) → corruption only from the frame
    magic or allowlisted corruption messages (probed for zstd 1.6.0, GNU tar
    1.35 and bsdtar); anything else aborts.
- Third review round (three more defects, each checked against the code):
  - zip-old reads a bundle from the working tree but commits only its own
    paths, so an uncommitted earlier `unpack` makes the commit drop a record →
    a pending-changes preflight on every target bundle pair, refusing before
    any read, plus the unpack-then-archive regression that checks the HEAD
    record set;
  - the lock records `$$`, while zip-old's writers ran inside `$( )` and could
    publish after the main shell died and the lock was reclaimed
    (`stale_lock.sh` invariant 3) → every publication runs in the main process
    and is checked by `archive_writer_lock_owned` (`BASHPID == $$` and the
    `owner` token), with a kill-only-main test and two mutants;
  - over-promised failure guarantees → `_zip_old_fail` reports what the run
    already published, and states the index state conditionally on
    `ait_unstage_staged_by_us` leaving entries staged in a mid-operation data
    worktree; the docs bullet now says the same.
- Fourth review round (two more defects, both confirmed in the plan text):
  - `--no-commit` skipped the preflight, yet a failure still offered a
    manifest-only commit command that could commit a bundle without a record
    an earlier unpack left loose and untracked → the preflight runs on every
    write run and records `ZIP_OLD_INPUTS_CLEAN`. The command is offered only
    on clean inputs, with a partial `--no-commit` regression and a control;
  - `_zip_old_fail` described a post-commit HEAD-check failure as
    uncommitted and offered a retry → a separate `--after-commit` mode that
    names the existing commit and offers no command, tested through an
    `after_commit` hook that makes a real mismatch. The docs now scope
    "nothing is committed" to failures before the commit.
- Fifth review round (three more defects, all confirmed in the plan text):
  - unpack decided every id in the pair, so `unpack 50` would also restore a
    neighbour `t10`, and a neighbour's loose conflict could block the request
    → decisions, conflicts and restores are limited to the requested family,
    and neighbours ride along in the rewritten bundle; tests (b) with an
    exact loose-set assertion and a mutant, and (b2) for an unrelated
    conflict;
  - zip-old overlaid loose files by filename, so a gz-only bundle with
    `t10_old` plus a loose `t10_new` put both names into one `.tar.zst` → loose
    inputs are classified by id against the stack, and an `AMBIG` loose file
    stays loose this run. This also fixes the former loose-over-zst upstream
    defect, now dropped from that list. Tested with a lookup winner before and
    after, a variant over an existing zst, and a mutant;
  - a renamed unpack left the gz `AMBIG` copy as the only archive record, so a
    rerun hit a false `renamed` conflict → the pin rule keeps the winner in the
    rewritten `.tar.zst` while the gz keeps the stale copy, and a no-change
    rerun leaves the pair untouched. Test (f) gains a second run, a lookup
    check and a mutant.
- Sixth review round (three more defects, all confirmed):
  - `cp`, `mv -f` and `mv -n` return 0 and nest the file inside an existing
    directory at the destination (reproduced in the scratchpad) → every copy
    and placement goes through `_archive_copy_file` / `_archive_place_file`,
    which refuse non-regular destinations and verify the result before any
    source is deleted. Helper tests, plus zip-old stage and target collisions
    and unpack's `nonregular` conflict (s5);
  - loose inputs were classified only against the stage, so two loose files
    for one id both entered a new bundle → a duplicate-id check within the
    loose batch, which leaves those files loose, with a regression for an
    absent bundle and a child-id variant;
  - unpack's family pattern (`(^|/)t50_[^/]*\.md$`) matches a top-level stray
    child, which no resolver reads loose → a stray child member is a
    `stray_child` conflict that leaves the location untouched, and a stray
    loose child counts as a loose record for its id. Tests s1-s4 include a
    lookup after a canonical restore and an existing canonical loose child.
- Seventh review round (all confirmed):
  - `_archive_place_file` verified after the rename, while zip-old still
    removed its new `.bak` on every publish failure, so a post-rename failure
    could leave no copy of a corrupt original → status 1 (nothing replaced)
    vs 2 (replacement may have happened). On 2 the backup is kept, nothing
    else is removed, the path is reported as possibly replaced, and no commit
    command is offered. Tested with a fake destination-only `cksum` (Group M,
    corrupt-target case iv, plus a mutant);
  - zip-old still bundled a top-level loose child that unpack now refuses →
    misplaced loose children are excluded from archiving with a warning,
    tested as archive-then-unpack;
  - test s3's rerun expected `LOOSE_KEPT`, but the first run deletes the
    emptied bundle → it now asserts `NOT_IN_ARCHIVE` (exit 0) and unchanged
    loose bytes.
- Eighth review round (both confirmed, verification only):
  - `stale_lock.sh` now keys `ait_lock_dir` on the git common dir (l.118-142),
    so linked checkouts sharing a `TMPDIR` already get one fallback path and
    the planned precondition and old-key mutant would fail → each writer in
    the lock fixture runs with its own `TMPDIR`. The precondition and mutant
    then hold under either root rule, and `stale_lock.sh` is not edited;
  - the post-phase sweep demanded the before map and an unchanged HEAD for
    every failure → expectations are scoped by failure boundary: before
    publication, after a partial publication, after a status-2 rename, and
    after a commit.
- Ninth review round (both confirmed):
  - a `mv` spawned before the main shell died could still rename a stale
    bundle over a contender's publication, and the plan had only a timing
    argument against it → `_archive_guarded_rename`: the rename runs in a
    child that holds the lock's `.gc` guard, re-checks the token under it,
    and `exec`s `mv`, so the guard's recorded pid lives exactly as long as
    the rename and blocks any stale reclaim until it ends. The main process
    releases the guard by its mark, and the child's exit status maps to 1
    or 2. Tested by a kill after dispatch, paused at `before_rename`, with an
    unguarded mutant, plus Group M status cases;
  - the lock-disabled mutant stubbed only the acquire, so the ownership
    checks would refuse its publications → the mutant disables acquire and
    every ownership check, and the test asserts both writers published
    before it looks for the lost record.
- Tenth review round (both confirmed):
  - a `( )` subshell keeps the parent's `$$`, so the guard's signal handler
    killed the main shell and let the child continue into the rename with
    the guard released → the guarded child is a fresh `bash` process
    (`lib/archive_guarded_op.sh`), so the re-raise ends the child itself. It
    re-checks the guard right before dispatch, and a dispatch marker tells
    "nothing changed" from "may have changed". Tested with a TERM after
    token validation, with and without a competing writer, plus a subshell
    mutant;
  - unpack's empty-bundle `rm` (and every other live-path deletion) could
    outlive the main shell and remove a later writer's bundle → every
    rename and removal of a shared live path, and the `.bak.N` claim, go
    through `_archive_guarded_op`. Tested with the empty-bundle case against
    a competing writer, with a plain-`rm` mutant, plus a per-site check that
    the pause holds the guard.
- Risk re-evaluated with these additions: they are fail-closed checks with
  their own tests, so the levels are unchanged. The existing code-health
  bullet is widened in place to name them, and the confirmed inline post-phase
  `writer_member_set_sweep` gains a commit-tree check. No new mitigation
  candidates.

## Post-implementation

Step 9 (Post-Implementation) of the task workflow handles the plan
consolidation, archival of t2517_1, and the commit/push of task data; work is on
`main`, so there is no merge.

## Risk

### Code-health risk: low
- The writer rewrites (unpack pair rewrite and rerun-safe restore, migrate merge and rebucket, zip_old twin merge, atomic publish, id-level classification, writer lock, member accounting, the corruption gate, the exact-path zip-old commit with its pending-changes preflight, main-process-only publication) touch the data-bearing bundles and the commit that publishes them. A wrong precedence, a misclassified record id, an unaccounted member, a read failure mistaken for corruption, an unchecked staging step or an early delete could still lose a member, change a lookup's winner or commit a deletion without its replacement · severity: medium · → mitigation: inline post-phase writer_member_set_sweep

(Reassessed after the inline mitigation: the level was medium before it was added, and is low with it.)

### Goal-achievement risk: low
- None identified.

### Planned mitigations
- timing: post-phase | name: writer_member_set_sweep | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — writer bundle rewrites | desc: whole-archive member→content map checks in every new writer test (success and failure), all archive suites, and identical real-repo dry-runs of migrate-archives and zip-old

## Implementation progress (2026-12-18)

All sections implemented: 1 (helpers), 2 (migrate), 3 (zip-old archive),
4 (unpack), 5 (revert lookup), 6 (docs), 7 (tests) and the post-phase
`writer_member_set_sweep`.

Deviations from the plan:
- **No `lib/archive_guarded_op.sh`.** The guarded child is a fresh
  `"$BASH" -c` process that sources `terminal_compat.sh`, `stale_lock.sh` and
  `archive_utils.sh` from `_AIT_ARCHIVE_LIB_DIR` (captured at source time) and
  runs `_archive_guarded_op_child`. It keeps the property the plan needs (a
  fresh process, `$$ == BASHPID`, so the guard's re-raise ends the child) with
  no new file for the test scaffolds and the install lists to carry.
- **Writer work dirs are registered** (`_archive_workdir_new`,
  `_archive_workdirs_cleanup`), and the zip-old/migrate EXIT handlers and the
  hook's exit-99 path remove them, so a `die` or an interrupted run leaves no
  temp dir behind.
- **No empty TSV fields.** `_archive_record_ids` and `_archive_classify_lower`
  print `-` for an absent id or higher key: tab is IFS whitespace, so `read`
  would collapse an empty field and shift the columns.
- **HEAD check commands:** `task_git` refuses `hash-object` and `cat-file`
  (not on its read-only list), so the check uses `_ait_data_git hash-object`
  and `task_git rev-parse --verify --quiet HEAD:<path>` for absence.
- **Preflight reads stdout only:** git warns on stderr about a bundle dir that
  does not exist yet, which is not a pending change.
- `legacy_targets_from_archive` and `copy_tree_contents` (no other users) are
  replaced by `_rebucket_plan`, which the dry run calls directly.
- The lock acquire retries 5 times (0.2 s), not 3.
- Tests share `tests/lib/archive_state.sh` (member→sha256 map and lookup
  winner). `test_migrate_archives.sh` and `test_zip_old.sh` take
  `AIT_TEST_SCRIPTS_DIR` to run against another script tree (pre-fix controls
  and mutants).

Verification so far:
- `test_archive_utils.sh` 174/174 (Group M new), `test_migrate_archives.sh`
  89/89, `test_zip_old.sh` 315/315, `test_archive_writer_lock.sh` 67/67,
  `test_revert_analyze.sh` 70/70; no TMPDIR leftovers under
  `tests/run_shell_test.sh`.
- Pre-fix controls (HEAD scripts): migrate 36 assertions fail, zip-old 135,
  revert 8. Groups that pass pre-fix (W14c, Us3, Ub2) guard the new merge/unpack
  code and are covered by mutants instead.
- Mutants, all caught: migrate T15e (numbered gz copied whole into the build);
  zip-old W3iv (backup removed on status 2), W7 (preflight removed), W14 (by-name
  overlay), Uf (pinned winner dropped), Ub (every id decided: run alone, the
  exact-set assertion fails), Ul (gz deleted on conflict); lock (i) lock and
  ownership disabled, (ii) TMPDIR-keyed lock, m4 writer in a `$( )` subshell
  (test 4 sees the stale publish), m5 unguarded change child (tests 5 and 7 see
  the stale rename and the deleted bundle), m6 guarded child as a `( )`
  subshell (test 6: main killed by 143).
- Real-repo dry runs of `migrate-archives` and `zip-old`: byte-identical
  before and after (no `keeps source:` lines; the archive audit found no
  non-record members).
- `check_links.py --build`: SWEEP PASSED. shellcheck: no new warnings (the two
  SC2337 in `aitask_zip_old.sh` l.139/145 are pre-existing).

## Post-Review Changes

### Change Request 1 (2026-12-21 08:10)
- **Requested by user:** six review findings, each reproduced by the
  reviewer: (1) a loose file whose deletion is staged and which was recreated
  on disk is in HEAD but not the index, so the commit skipped it and HEAD kept
  the old loose record over the new bundle; (2) a misplaced child copy was
  excluded before the duplicate-id count, so a canonical copy was bundled
  beside a stray one and unpack then conflicted; (3) the no-git lock fallback
  keyed task and plan dirs separately and refused the standard layout; (4) a
  rewrite repacks members in directory order, so an archive holding one id
  under two names could change its lookup winner; (5) the recovery command was
  flattened with `tr` and broke on a path with a space; (6) the dry run skipped
  the loose-file eligibility checks.
- **Changes made:**
  1. `_zip_old_preflight` reads `diff --cached --diff-filter=D` over the
     archive dirs once; a collected loose file deleted in the index refuses a
     committing run (a `--no-commit` run records it as an unclean input, so no
     recovery command is offered). The post-commit check now covers every
     removed path, not only the named ones, as a backstop.
  2. `_zip_old_filter_loose` counts every copy of an id, stray ones included,
     before excluding strays.
  3. `archive_writer_lock_dir` keys the no-git case on the deepest directory
     the archived dirs share (`_archive_common_dir`); the zip-old preflight
     detects no git and requires `--no-commit` (refusing a committing run
     before anything is written).
  4. `_archive_stack_dirs` sets `_AIT_STACK_SAMEID` (ids the built stage holds
     under two or more names; only same-archive pairs can remain, cross-layer
     ones are AMBIG). `_archive_stack_refuse_sameid` warns and refuses:
     migrate convert and rebucket count it as FAILED with nothing changed;
     zip-old skips that bundle (its loose files stay loose, the run goes on);
     unpack dies when a neighbour id is affected (a family id stays an
     `archive` conflict).
  5. Each path of the recovery command is `printf %q`-quoted.
  6. `main` applies `_zip_old_filter_loose` right after collection, so the
     preview, the preflight and the writes see one set; the preview also lists
     the existing bundle pair read-only and marks renamed loose files
     (`stays loose: … (the bundle holds record … as '…')`) and same-id bundles
     (`not rewritten: …`).
- **Tests:** zip-old W16-W21, migrate T17/T17b/T18, utils M13. Pre-fix
  (HEAD scripts): every W16-W21 and T17 case fails (W19/T17 show the winner
  moving from `t10_z` to `t10_a`). Fix-specific mutants, each caught only by
  its own cases: refusal removed (W16, caught by the widened HEAD check), plus
  the old HEAD-check scope (W16 exit 0), stray-first count (W17), no main filter
  (W18), flattened command (W20, `SKIPPED:unknown`), same-id refusal removed
  (W19), per-dir no-git key (T18, W21).
- **Files affected:** `.aitask-scripts/lib/archive_utils.sh`,
  `.aitask-scripts/aitask_zip_old.sh`, `.aitask-scripts/aitask_migrate_archives.sh`,
  `tests/test_zip_old.sh`, `tests/test_migrate_archives.sh`,
  `tests/test_archive_utils.sh`, `website/content/docs/commands/issue-integration.md`,
  `website/content/docs/skills/aitask-web-merge.md`.
- **Concern resolutions:** (1)-(6) fixed as above. Docs: issue-integration
  item 4 gains the same-id bundle case and the dry-run note, and the refusal
  paragraph gains the staged-deletion refusal and the no-git rule; the
  web-merge unpack paragraph gains the same-id neighbour stop.

### Change Request 2 (2026-12-21 09:30)
- **Requested by user:** four more findings, each reproduced by the reviewer:
  (1) the staged-deletion preflight missed git-quoted (non-ASCII) names and
  staged renames, so the wrong commit was made before the post-commit check
  caught it; (2) the no-git lock still lived under each process's `TMPDIR`,
  so two writers with different `TMPDIR`s both held it; (3) the duplicate
  count saw only the collector's selection, so a stray copy skipped as a
  dependency let the canonical copy be bundled; (4) the migrate dry run
  skipped the same-id refusal.
- **Changes made:**
  1. The preflight reads `diff --cached --name-only -z --no-renames
     --diff-filter=D` into a temp file and consumes it with `read -d ''`.
  2. The no-git lock is `<parent of the task archived dir>/.aitask-archive-writers.lock`,
     in the store itself (`aitasks/` in the standard layout; the hidden name
     keeps it out of every `t*` glob). `_archive_common_dir` is gone.
  3. `_zip_old_filter_loose` takes every loose record file of the dir
     (`_zip_old_all_loose`) for the count; only selected files are kept or
     dropped, and only ids with a selected member are warned about.
  4. Shared listing logic in `archive_utils.sh`: `_archive_stack_listing`
     (the keys `_archive_stack_dirs` would stage, from listings),
     `_archive_sameid_listing` and `_archive_refuse_sameid`. The convert dry
     run and `_rebucket_plan` (`_REB_SAMEID`) refuse exactly as the write
     does (FAILED, exit 1); the zip-old preview uses the same helpers.
- **Tests:** W16b (non-ASCII), W16c (staged rename), W17b (dependency-skipped
  stray), T17/T17b dry-run cases, T17c (a clean pair still previews), M13
  rewritten (store path, TMPDIR independence, two live writers with separate
  `TMPDIR`s). The old `AITASKS_LOCK_DIR` overrides in W21/T18 are dropped, and
  both now assert the in-store lock is released. Mutants, each caught by its
  own cases: old newline/rename-detecting diff (W16b, W16c), the
  `ait_lock_dir` key (M13), the selection-only count (W17b), the dry runs
  without the refusal (T17, T17b).
- **Files affected:** `.aitask-scripts/lib/archive_utils.sh`,
  `.aitask-scripts/aitask_zip_old.sh`, `.aitask-scripts/aitask_migrate_archives.sh`,
  `tests/test_zip_old.sh`, `tests/test_migrate_archives.sh`,
  `tests/test_archive_utils.sh`, `website/content/docs/commands/issue-integration.md`.
- **Concern resolutions:** (1)-(4) fixed as above. Docs: the refusal sentence
  now says "deleted or renamed in the git index".

### Change Request 3 (2026-12-21 10:40)
- **Requested by user:** three findings, each reproduced by the reviewer:
  (1) a deletion staged by another session after the preflight still left
  the removed path out of the commit, so HEAD kept the stale loose record
  until the post-commit check; (2) the standalone lock anchor walked up to an
  existing directory, so a plan-only store and the same store after
  `aitasks/archived` appeared used different locks; (3) the all-loose scan
  skipped dangling symlinks (and other non-regular entries) that unpack
  counts as loose copies.
- **Changes made:**
  1. `_zip_old_commit` re-checks every removed path right before the commit.
     One that HEAD holds and the index no longer does fails the run before
     the commit (`_zip_old_fail`, inputs marked unclean, so the message
     lists it as `D  <path>` and offers no commit command). `git commit -o`
     itself accepts such a path (probed), but the shared commit helper adds
     every path the index lacks and would fail on it, and `task_utils.sh` is
     out of scope.
  2. The no-git lock is the lexical parent of the canonical task archived
     dir, existing or not; `archive_writer_lock_acquire` creates that parent.
  3. `_zip_old_all_loose` lists every entry named like a record
     (`-e || -L`), dangling symlinks and directories included.
- **Tests:** W16d (deletion staged at `after_read` → refused, HEAD unchanged,
  no command), W17c (dangling symlink copy of a child, a directory copy of a
  parent), M13 plan-only store (path stable across the dir's creation; a live
  holder from before excludes a writer from after). Mutants, each caught by
  its own cases: no pre-commit re-check (W16d), the existing-ancestor anchor
  (M13), the regular-files-only scan (W17c).
- **Files affected:** `.aitask-scripts/aitask_zip_old.sh`,
  `.aitask-scripts/lib/archive_utils.sh`, `tests/test_zip_old.sh`,
  `tests/test_archive_utils.sh`, `website/content/docs/commands/issue-integration.md`.
- **Concern resolutions:** (1)-(3) fixed as above. Docs: the "review
  `./ait git status`" sentence now also covers an index that changed during
  the run.

### Change Request 4 (2026-12-21 11:30)
- **Requested by user:** commit and recovery still read the index
  separately from the safety check. Two reproduced variants: (1) a deletion
  staged after publication and restored between the eligible-list read and
  the check gave a commit that kept the stale loose source; (2) a deletion
  staged after the first publication, then a later bundle failing, printed
  a bundle-only recovery command whose commit kept the old loose content
  beside the new bundle.
- **Changes made:** `_zip_old_classify_manifest` replaces
  `_zip_old_eligible_paths`. One `ls-files -- :(literal)<path>` read per
  removed path (a read failure returns 1), then `HEAD:<path>` for untracked
  ones, giving `ZIP_OLD_ELIGIBLE` (published + tracked removed) and
  `ZIP_OLD_RACING` (in HEAD, not in the index). `_zip_old_commit` classifies
  once, refuses on any racing path (or an unreadable index) and commits
  exactly `ZIP_OLD_ELIGIBLE`; a change after the classification fails the
  commit closed (the helper's `add` of a path gone from index and disk
  fails), backed by the HEAD check. `_zip_old_fail` runs the same
  classification and prints a command only when nothing races; otherwise it
  lists the `D  <path>` entries and asks for a review. New test-only hook
  phase `before_commit` (after the classification, before the commit).
- **Tests:** W16e (deletion staged at `after_publish`, restored at
  `before_commit` → refused, HEAD unchanged), W16f (deletion staged at
  `before_commit` → the commit fails, HEAD unchanged, and the printed command
  then commits the bundle and the removal together), W8b (deletion staged
  after the first publication, the second bundle fails → no command, the
  `D` line listed, HEAD unchanged). Controls, each caught: the pre-fix
  two-read shape (W16e, W16f), no racing refusal (W16d, W16e), no racing
  branch in the recovery message (W16d, W16e, W8b).
- **Upstream defect found:** `.aitask-scripts/lib/task_utils.sh:1217,1147` —
  `ait_commit_paths_staging_untracked` records a path in `AIT_STAGED_BY_US`
  before its `add`; when that `add` fails, `ait_unstage_staged_by_us` runs
  `reset -- <path>`, which restores the index entry from HEAD and so undoes
  a deletion another session had staged. Record a path only after its `add`
  succeeds.
- **Files affected:** `.aitask-scripts/aitask_zip_old.sh`,
  `.aitask-scripts/lib/archive_utils.sh` (hook comment), `tests/test_zip_old.sh`.
- **Concern resolution:** fixed as above; the docs sentence added in Change
  Request 3 already covers an index that changed during the run.

### Change Request 5 (2026-12-21 12:20)
- **Requested by user:** the printed recovery command is only as safe as the
  index when it runs. Reproduced: after a partial failure printed the bundle
  and the removed loose path, the loose path's deletion was staged, and the
  command printed `SKIPPED:unknown` for it and `COMMITTED` for the bundle,
  leaving the stale loose record in HEAD.
- **Changes made:** `aitask_task_commit.sh --strict`: a path neither tracked
  nor on disk prints `REFUSED:unknown:<path>`, nothing is committed, exit 2
  (the same code as the out-of-scope refusal). The default is unchanged, so
  the other callers are unaffected. zip-old's recovery command uses
  `--strict`, and its lead-in line says so. If the index changes between the
  check and the commit, the helper's own `add` of the missing path fails and
  nothing is committed.
- **Tests:** `test_task_commit_scoped.sh` Test 6c (refusal, no commit; known
  paths alone still commit); `test_zip_old.sh` W16g (the reviewer's
  scenario: deletion staged after the print → `REFUSED`, HEAD unchanged;
  after `git reset` the same command commits the bundle and the removal).
  The W5/W16f/W20 extractors expect `--strict`. Controls, each caught:
  the command without `--strict` (W16g: `SKIPPED` + `COMMITTED`, HEAD moved),
  and `--strict` behaving as skip (Test 6c).
- **Files affected:** `.aitask-scripts/aitask_task_commit.sh`,
  `.aitask-scripts/aitask_zip_old.sh`, `tests/test_task_commit_scoped.sh`,
  `tests/test_zip_old.sh`, `website/content/docs/commands/issue-integration.md`.
- **Concern resolution:** fixed with the strict recovery operation (the
  option the reviewer offered that keeps a runnable command).

### Change Request 6 (2026-12-21 13:00)
- **Requested by user:** path validation cannot make a delayed recovery
  command cover related changes. Reproduced: a partial failure published a
  bundle holding t10 and t50, a later `zip-old unpack 10` restored t10, and
  the printed `--strict` command committed with HEAD lacking t10 loose and
  bundled (the restored, never-committed file was outside the manifest).
  Replace the command with manual guidance, and do not grow the shared
  commit machinery.
- **Changes made:** `_zip_old_fail` no longer prints any commit command. It
  lists the changed files (as before), then: "Nothing was committed. Review
  ./ait git status -- <dirs> before committing: it shows these files
  together with any related change made since (for example a file that ait
  zip-old unpack restored). Commit them all together, naming every path."
  The racing (`D  <path>`) and pre-existing-changes notes follow when they
  apply. Change Request 5's `aitask_task_commit.sh --strict` and its Test 6c
  are backed out: both files are byte-identical to HEAD again.
- **Tests:** W5, W8, W9 control, W16f and W20 assert the guidance, assert no
  ready-made command, and commit the listed paths through the
  `z_commit_listed` test helper. W16g is the reviewer's scenario: guidance,
  no command, and after `unpack 10` the reviewed status shows
  `?? aitasks/archived/t10_a.md`. Control: the old command restored in the
  clean branch, caught by W5, W8, W16f and W16g.
- **Files affected:** `.aitask-scripts/aitask_zip_old.sh`,
  `tests/test_zip_old.sh`, `website/content/docs/commands/issue-integration.md`.
- **Concern resolution:** fixed as requested (manual guidance).

## Final Implementation Notes
- **Actual work done:** Sections 1-7 of the plan plus the post-phase
  `writer_member_set_sweep`, then six review change requests. Shared writer
  helpers in `lib/archive_utils.sh`: layer stack, record-id classifier, atomic
  publication, guarded live-path rename and remove, positive-evidence corruption
  gate, and a writer lock keyed on the data store. `aitask_migrate_archives.sh`
  convert and rebucket merge by precedence and never skip-and-delete.
  `aitask_zip_old.sh` merges the `.tar.gz` twin, refuses on pending inputs,
  commits exactly its manifest and reports failures honestly; its unpack is one
  logical bundle per location and safe to rerun. `aitask_revert_analyze.sh`
  uses the shared numbered-then-legacy lookup. Docs: `issue-integration.md`
  (zip-old) and `aitask-web-merge.md` (unpack).
- **Deviations from plan:** See "Implementation progress (2026-12-18)" above.
  In short: an inline `"$BASH" -c` guarded child instead of
  `lib/archive_guarded_op.sh`, registered work dirs, `-` placeholders in TSV
  output, `_ait_data_git hash-object` for the HEAD check, `_rebucket_plan`, and
  `AIT_TEST_SCRIPTS_DIR` for controls. The review rounds added more:
  - **Change Requests 1-2:** loose files stay loose when one id has two or more
    loose copies, counted over every loose copy (including strays and files the
    collector skips). A bundle that holds one id under two names is not
    rewritten, by the writes and by both dry runs.
  - **Change Requests 2-3:** staged deletions and staged renames are refused in
    the preflight (read with `-z --no-renames`). Outside git, the lock is
    `<parent of the task archived dir>/.aitask-archive-writers.lock`, at the same
    path whatever TMPDIR is and whichever dirs exist.
  - **Change Request 4:** one manifest classification
    (`_zip_old_classify_manifest`) feeds the commit and the failure message.
  - **Change Requests 5-6:** a failure before the commit prints manual guidance
    and never a ready-made commit command. A command fixed at failure time
    cannot see later related changes; CR6 reproduced a record lost after a later
    `unpack`. CR5's `aitask_task_commit.sh --strict` was backed out, so that
    helper is unchanged.
- **Issues encountered:** `git rm` of the only file removes its directory (the
  fixtures `mkdir -p` it again). A fixture tried to commit again after zip-old
  had already committed; the extra commit was removed. Assertions were first
  given a value where the helper runs a command (`assert_exit_nonzero` takes a
  command). `ait_commit_paths_staging_untracked` resets a path whose `add`
  failed (see upstream defects). One unrelated test hangs on an open stdin, so
  the suite runner now gives every test `/dev/null`.
- **Key decisions:**
  - Refuse, never reconcile: pending inputs, staged deletions, racing index
    entries and same-id bundles all stop the run with nothing written.
  - The failure message lists the paths and asks for a review of
    `./ait git status`; it never prints a commit command.
  - The shared commit helper is not extended.
  - A test-only `before_commit` hook phase exists, next to the hook phases
    `after_read`, `after_publish` and `after_commit`.
- **Verification:**

  | Check | Result |
  |---|---|
  | `test_zip_old.sh` | 423/423 |
  | `test_archive_utils.sh` | 189/189 |
  | `test_migrate_archives.sh` | 110/110 |
  | `test_archive_writer_lock.sh` | 67/67 |
  | `test_task_commit_scoped.sh` | 80/80 |
  | TMPDIR leftovers (`run_shell_test.sh`) | none |
  | 77-file affected-test run | only the 4 `test_codeagent*` failures, which also fail on an unmodified HEAD |
  | Real-repo `--dry-run` of both scripts vs HEAD | byte-identical |
  | `check_links.py --build` | passed |
  | shellcheck | only the 2 SC2337 warnings already in `aitask_zip_old.sh` |

  Every review fix has a pre-fix control or a mutant that its tests catch.
- **Documentation review:**
  - `website/content/docs/commands/issue-integration.md`: level ok, prose ok,
    reader not-run (not a beginner page), claims ok.
  - `website/content/docs/skills/aitask-web-merge.md`: level ok, prose ok,
    reader not-run (not a beginner page), claims ok (re-checked each round).
  - No unresolved findings.
- **Upstream defects identified:**
  - `.aitask-scripts/lib/task_utils.sh:4209,4268,4317` — the
    `resolve_task_file` / `task_archive_bundle` / `resolve_plan_file` parent
    pattern `(^|/)t<N>_.*\.md$` also matches `t<N>/t<N>_<M>_*.md`, so a parent
    lookup can return a child; switch to `archive_parent_member_regex`.
  - `.claude/skills/aitask-revert/SKILL.md.j2:28` — the skill runs
    `aitask_zip_old.sh unpack` as "no-op if already on filesystem" (still true
    via `LOOSE_KEPT`) but does not explain the new `UNPACK_CONFLICT:`/exit 1
    outcome, so a conflicted task surfaces only as a failed command.
  - `.aitask-scripts/lib/archive_utils.sh:_lookup_numbered_then_legacy / _search_archive`
    — a listing failure is treated as a non-match and the lookup falls through
    to lower-precedence archives, so an unreadable numbered bundle can make
    `resolve_task_file` / `revert_analyze --find-task` return a stale legacy
    copy; distinguish it with `_archive_list_checked`.
  - `.aitask-scripts/lib/task_utils.sh:1217,1147` —
    `ait_commit_paths_staging_untracked` records a path in `AIT_STAGED_BY_US`
    before its `add`; when that `add` fails, `ait_unstage_staged_by_us` runs
    `reset -- <path>`, which restores the index entry from HEAD and undoes a
    deletion another session had staged; record a path only after its `add`
    succeeds.
  - `tests/test_atomic_task_file_writes.sh:579` — the `aitask_projects.sh`
    registry case blocks forever when the test's stdin is an open pipe (the
    script reads it); redirect its stdin from `/dev/null`.
- **Notes for sibling tasks (t2517_2, Python reader):**
  - The shell read rule is loose > numbered `.tar.zst` > its `.tar.gz` twin >
    `old.tar.zst` > `old.tar.gz`.
  - Record identity is the id (`_AIT_ARCHIVE_ID_AWK`: `<p><N>/<p><N>_<M>_*` →
    `<p><N>_<M>`, a top-level `<p><N>_<M>_*` → the child id, else `<p><N>`).
  - Writers never put two names for one id into one bundle. Python
    `archive_iter.py` may still meet such bundles from older writers: its
    winner rule should match the shell's (the first member in listing order).
  - Writers now run under `<git admin dir>/aitask-archive-writers.lock`
    (`stale_lock.sh` protocol); a Python writer, if one is ever added, must
    take the same lock.
  - `tests/lib/archive_state.sh` gives a member→sha256 map and the lookup
    winner for fixture checks.
