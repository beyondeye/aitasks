---
Task: t2520_1_sitrep_focus_findings_list.md
Parent Task: aitasks/t2520_sitrep_focus_long_capture_budget.md
Sibling Tasks: aitasks/t2520/t2520_2_*.md
Archived Sibling Plans: aiplans/archived/p2520/p2520_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-15 09:11
---

# t2520_1 — stored findings list for `ait sitrep focus` (`note`, `notes`, `locate`)

## Context

Helper side of t2520 (parent plan `aiplans/p2520_sitrep_focus_long_capture_budget.md`,
approved 2026-12-14). `>a <agent>` keeps its findings only in the reviewing
agent's context; on real captures (median 208 KiB, largest 1.26 MB) a
compaction loses them and the read restarts. This child adds a findings list
stored beside the coverage ledger, read back as one metadata line or in
bounded, verifiable pages, plus a read-only `locate` so a resumed session can
check a retained passage against the bound capture. The skill text that uses
it is `t2520_2`; nothing user-visible changes here.

Not in scope: a stored draft batch (`reconcile` / `batch`) — separate follow-up
task `sitrep_focus_stored_draft_batch`.

Read `aidocs/framework/sitrep.md` before editing (CLAUDE.md rule for the sitrep
helpers).

## Design

One file beside the coverage ledger, `<capture.txt>.findings`, bound to the
capture digest and instance like `.reviewing`; `drop`/`purge` remove it with the
capture directory. It holds the **analysed-through cursor** and the findings
(range + text), append-only, numbered 1..count. `complete`, `read`, `retain` and
`harvest` are **unchanged**.

**Analysed-through cursor ≠ the ledger's.** The ledger credits a chunk when it was
*delivered*; a compaction between delivery and noting would make a ledger-based
resume skip that chunk's findings. Resume starts at the findings file's `through`
(never past the ledger's served prefix); at most the un-noted chunk is read again.
(Deliberate deviation from the task text; recorded in the docs.)

**One lock, compare-and-swap.** `note` holds the record's focus lock,
`<frozen root>/.focus-locks/<record id>.lock` — **outside** the capture
directory, see "The lock outlives the capture directory" below — (`fcntl.flock`, bounded wait, default 10 s, `AITASK_SITREP_FOCUS_LOCK_TIMEOUT`;
timeout → `FOCUS_REFUSED:busy_review:<id>`) across its read-modify-write, and
names the cursor it continues from (`--after`); a mismatch is refused and writes
nothing. So two sessions can neither lose each other's findings nor interleave.
**The ledger's read-modify-write (`add_served`) takes the same lock**, so two
concurrent `read`s can no longer drop each other's coverage; a lock timeout
there is the existing `FOCUS_WARN:<id>|ledger_unwritable:busy` (chunk served,
not credited). The chunk is still delivered before the lock is taken. Test seam
`AITASK_SITREP_FOCUS_PAUSE_FIFO` +
`AITASK_SITREP_FOCUS_PAUSE_AT=<note|ledger|note_prelock|ledger_prelock>`
(`note` / `ledger`: inside the lock after the state read; the `_prelock`
points: after the verb's first snapshot — for `read`, after delivery — and
before the lock is taken; the `<fifo>.reached` protocol of `sitrep_harvest`).

**The binding is re-checked under the lock (review round 1).** A lock alone
does not stop a *stale* writer: a `read` of capture A that was delivered before
a re-freeze can take the lock after capture B recorded coverage; `read_ledger`
then treats B's ledger as empty (other bytes) and the write replaces it
(reproduced by the reviewer: B's coverage 2/2 → 0/2). `note --after none` had
the same hole. So **every write to `.reviewing` and `.findings` happens inside
one context manager**, `_locked_binding(snap, root, point)`, which takes the
lock, then takes a **fresh** `snapshot()` and `check_bound`s it against the
caller's instance and digest, and only then lets the caller read state and
write. A moved binding raises before any side file is opened for writing.
Fresh progress can only land under the same lock, so a writer that passed the
re-check cannot overwrite it (a write that lands after a later re-freeze
carries the old header and is ignored by every reader). `add_served` stays the
pure read-merge-write and is called only from inside that context manager.

**The lock outlives the capture directory (review round 3).** That argument
needs the lock to be the *same* lock for the old and the new reviewer. A
verified restore deletes the record's whole capture directory
(`agent_sessions._drop_captures` → `remove_captures` → `shutil.rmtree`) and
the next freeze recreates it (`ensure_capture_dir`). A lock file inside it
would be a new inode after the re-freeze: an old reviewer that already passed
the re-check keeps its `flock` on the deleted file, the new reviewer locks the
new one without waiting, finishes (`COVERAGE:2/2`), and the old reviewer's
write then replaces its ledger (`0/2` — reproduced by the reviewer with the
repository's own removal and recreation functions). So the lock is keyed by
**record id**, which survives restore and re-freeze, and lives where neither
touches: `<agent_sessions.frozen_root()>/.focus-locks/<record id>.lock`
(directory 0700, file 0600, created on first use, the id already validated by
`RECORD_RE`). Nothing lists the frozen root's children (checked:
`agent_sessions.py`, `agent_sessions.sh`, `maintenance_pass.py` only build
`<root>/<id>` paths), so the hidden directory is invisible to every other
route. With it, the old reviewer's write lands first (old header, ignored) and
the new reviewer, which waited on the lock, writes after it. A lock file is
never removed, not even when its record is dropped: unlinking a held lock
would reopen exactly this hole. The cost is one empty file per record that was
ever reviewed (see Risk).

**Passage checks no longer depend on what the session remembers.** Today step
5(b) and step 6 check a candidate item's `capture:` passage "against what step 4
read". A resumed session starts at `through=eof` with no transcript text, so a
new read-only verb `locate` answers that question from the bound capture.

### Wire (added to the `lib/sitrep_focus.py` header grammar)

Both verbs take `<id> --instance T --digest D`, resolve/snapshot/bind like `read`;
`note` re-snapshots and `check_bound` after the write.

```
note <id> … --after <L<n>:<off>|none> --through <L<n>:<off>|eof> [--findings-file <path|->]
  input: one finding per line "<range> <text>"; <range> = L<a>-L<b> | L<n>@<s>-<e>
  FOCUS_WARN:<id>|findings_discarded:<digest|instance|unreadable>
  FOCUS_NOTED:<id>|through=<T>|added=<k>|count=<total>
  refusals (exit 1, nothing written):
    stale_cursor|noted=<P>              --after is not the recorded cursor
    not_after|through=<T>|noted=<P>     not_served|through=<T>|served=<S>
    bad_finding|<line>|<range|out_of_range|beyond_through|text_empty|text_control|text_too_long|not_utf8>
    findings_full|<count|bytes>|<have>|<limit>      busy_review:<id>
  FOCUS_FAILED:<id>|findings_unwritable:<err>;  FOCUS_RANGE (exit 2): invalid --through

notes <id> …                                   METADATA ONLY
  [FINDINGS_DISCARDED:<id>|<digest|instance|unreadable>]
  FINDINGS:<id>|through=<L<n>:<off>|eof|none>|count=<k>|bytes=<list bytes>|remaining=<unread capture bytes>|state=<open|closed>
notes <id> … --from <k> [--max-findings N]     ONE PAGE
  FINDINGS_PAGE:<id>|from=<k>|of=<count>
  FINDING:<k>|<range>|<text>                   numbered contiguously from <k>
  FINDINGS_END:<id>|rows=<n>|next=<k+n>  |  FINDINGS_END:<id>|rows=<n>|eof
  1 ≤ from ≤ count+1 (count+1: an empty eof page), else FOCUS_RANGE (exit 2)

locate <id> … --pointer <sources/<16 hex>.txt#L<a>[-L<b>]>     READ-ONLY, one line
  FOCUS_LOCATED:<id>|<pointer>|found=<n>|first=<L<a>-L<b> | L<n>@<s>-<e>>     (n ≥ 1; n is capped at 9, shown `9+`)
  FOCUS_LOCATED:<id>|<pointer>|found=0
  refusals: pointer_unreadable|<pointer>   (no regular retained file of that name in
                                           this store, its bytes do not hash to its
                                           name, or the range is reversed or past
                                           its end)
            empty_passage
  The passage is those lines of the retained file in THIS store, compared line by
  line (line content, split on "\n" like everywhere else). Only two kinds of
  match are eligible, and only eligible ones are counted and reported:
    whole lines   capture lines n..n+k-1 are byte-equal to the passage's k lines
                  → L<n>-L<n+k-1>. Always eligible.
    one segment   the passage sits inside ONE capture line at [s, e), both on
                  unit boundaries, and is not that whole line → L<n>@<s>-<e>.
                  Eligible only when the passage is exactly one line that is
                  NOT newline-terminated in the retained file — the form
                  `retain <n>@<s>-<e>` stores (`slice_lines` keeps terminators,
                  so a whole-line retain is terminated).
  So a retained line `ready` is never "found" inside `not ready`. `first` is the
  earliest eligible match in capture order. A passage whose lines are all empty
  is `empty_passage`. Known edge, stated: a capture's unterminated LAST line,
  retained whole, is stored unterminated and is therefore also tried as a
  segment; `locate` is one of the three identity conditions, never the only one.

show: one new line after COVERAGE
  NOTED:<count>|through=<L<n>:<off>|eof|none>

read: one new outcome, AFTER a delivered chunk (review round 1)
  FOCUS_STALE:<id>|<instance_changed|digest_changed|record_gone|changed_during_read>   exit 3
  FOCUS_REFUSED:<live|in_flight|capture_missing|…>                                     exit 1
  The binding moved while the chunk was being served: nothing was credited and
  no side file was touched. The chunk just printed is from a capture that is no
  longer bound: discard it and start again from `show`.
note: the same re-check runs under the lock, before the findings file is read
  (FOCUS_STALE exit 3 / FOCUS_REFUSED exit 1, nothing written).
```

Rules:
- `--through` is a valid `read` cursor (the `cmd_read` bound / `is_boundary` rule,
  factored into one shared function), after `--after`; every byte before it is
  covered in the ledger (`served_prefix(snap)`: first uncovered position, same
  rules as `coverage`; `eof` needs full coverage, or the empty capture's eof
  entry). `through=eof` closes the list: numbers are stable from then on.
- A finding's range is in bounds, on unit boundaries, entirely before `through`.
  Text: UTF-8, one line, non-empty, no C0/DEL/C1, ≤ 500 bytes.
- **Bounded by construction.** ≤ 2000 findings and ≤ 131072 bytes of finding rows
  (`findings_full`). That total is what one reconciliation pass can hold, so the
  list can never outgrow the session that has to fold it.
- **Pages.** A page ends at its row budget (default 100, 1..500) or at a fixed
  ceiling of 24576 row bytes, whichever comes first; rows are never cut, and a
  page always holds ≥ 1 row when one is left (a row is ≤ 560 bytes).
- **Every page is verifiable.** Header and footer present; `from=` equals the
  cursor asked; rows numbered contiguously from it; `rows=` equals the rows seen;
  `next=` equals cursor+rows, or `eof` with cursor+rows = of+1; every page of one
  pass carries the same `of`.
- **Discards** are reported, never silent: a file for another digest or instance,
  or an unreadable one, is ignored by the readers and replaced by the next
  `note --after none`.

## Implementation details

Details the wire above leaves to the implementer, fixed here:

- **Findings file** `<capture.txt>.findings` (text, UTF-8, written with
  `_atomic_write`):
  ```
  sitrep focused review findings v1
  sha256=<digest>
  instance=<instance>
  through=<L<n>:<off>|eof>
  count=<k>
  check=<64 hex>
  <range>|<text>            exactly k lines, in order (number = position)
  ```
  **Integrity (review round 1).** `check` is the sha256 of the UTF-8 bytes of
  the four lines `sha256=` … `count=` (each with its `\n`) followed by every
  finding line with its `\n` — everything in the file but the header line and
  `check` itself. The parser recomputes it and requires exactly `count` finding
  lines and a final newline. So a file cut at a row boundary, a file with a
  changed but well-formed row, and a file with an edited `through=` are all
  `unreadable`, never a shorter valid list. (Accident detection, not tamper
  proofing: whoever can write the file can recompute the check.)
  Classification, in order: first line is not the header → `unreadable`; line 2
  is not `sha256=<64 hex>` → `unreadable`, another digest → `digest`; line 3
  likewise → `unreadable` / `instance`; then a malformed or missing `through`,
  `count` or `check` line, a malformed finding line, a row count other than
  `count`, a `check` mismatch, or trailing bytes → `unreadable`. A stored
  `through=none` is malformed (a note always advances the cursor). In every
  discard case the readers report it and behave as if the list were empty
  (`through=none`, `count=0`); the next `note --after none` replaces the file.
- **Order of checks in `note`** (first failure wins, nothing written):
  resolve + snapshot + `check_bound` (a fast refusal, no lock) → take the lock
  → **fresh snapshot + `check_bound` under the lock** (`FOCUS_STALE` exit 3 /
  `FOCUS_REFUSED` exit 1; every later check uses this fresh snapshot) → read
  the file (a discard prints `FOCUS_WARN:<id>|findings_discarded:<why>` and continues with
  an empty list) → `--after` equals the recorded cursor, else `stale_cursor`
  (a closed list, `through=eof`, therefore refuses every note) → `--through`
  is a valid cursor (shared validator; `FOCUS_RANGE`, exit 2) → `--through` is
  after `--after`, else `not_after` → `served_prefix(snap)` is at or after
  `--through`, else `not_served|through=<T>|served=<S>` → every finding line
  valid, else `bad_finding|<input line number>|<why>` → limits, else
  `findings_full` → atomic write → release → re-snapshot + `check_bound` →
  `FOCUS_NOTED`.
- **Input**: lines split on `\n`; one trailing empty element is dropped; any
  other empty line is `bad_finding|<line>|range`. A finding line is
  `<range><one space><text>`. A note with no findings is valid (it advances the
  cursor). Text may contain `|` (the row is parsed with a bounded split).
- **"Entirely before through"**: `L<a>-L<b>` needs `b < n` for
  `through=L<n>:<off>` (any `off`), or anything in bounds for `eof`;
  `L<m>@<s>-<e>` needs `m < n`, or `m == n and e <= off`. Segment bounds
  `0 <= s < e <= len(line)`, both `is_boundary`.
- **`served_prefix(snap)`** returns the first position that is not covered:
  `(n, off)` or `eof`. Whole-line coverage and merged per-line segments from
  offset 0, same rules as `coverage`; an empty line covered by a whole
  interval counts; the empty capture is `eof` only with the `(0, 0)` entry.
- **`bytes=`** is the sum of the rendered `FINDING:<k>|<range>|<text>\n` rows
  (the same number the 131072 limit and the page ceiling use).
  **`remaining=`** is the capture bytes from the `through` position to the end
  (`none` → all bytes, `eof` → 0).
- **Lock**: `_lock_path(rid)` =
  `<realpath(agent_sessions.frozen_root())>/.focus-locks/<rid>.lock` — never
  derived from `capture_txt`, so it does not move or vanish with the capture
  directory. `os.makedirs(…, mode=0o700, exist_ok=True)` + `os.chmod` (the
  umask trap `ensure_capture_dir` documents); the file is opened
  `O_CREAT | O_RDWR | O_NOFOLLOW`, mode 0600, and never removed.
  `fcntl.flock(LOCK_EX | LOCK_NB)` polled until the timeout (default 10 s,
  `AITASK_SITREP_FOCUS_LOCK_TIMEOUT`, a float). `note` →
  `FOCUS_REFUSED:busy_review:<id>` on timeout. Because the lock no longer sits
  in the capture directory, a read-only capture directory (the existing
  `ledger_unwritable` tests, contract test line ~1059) still takes the lock
  and fails at the ledger write, as before.
- **`_locked_binding(snap, root, point)`** — the one context manager both
  writers use: (1) take the lock (timeout → a private `_Busy` exception);
  (2) `cur = _rebind(snap, root)`, a small function of its own:
  `snapshot(snap.rec.id, root, snap.store_dir)`, `_require_capture`,
  `check_bound(cur, snap.instance, snap.digest)` — `Stale` / `Refused`
  propagate to `main` unchanged; (3) yield `cur`; (4) release. `_rebind` is
  separate so the pre-fix controls can patch exactly the re-check and nothing
  else; there is no environment switch that disables it. `cmd_note` is split
  the same way for the tests: argument handling + the first snapshot, then
  `_note_locked(snap, root, after, through, lines)` which holds everything
  from the lock on. No code outside it writes `.reviewing` or `.findings`
  (assert with `grep -n '_atomic_write(' lib/sitrep_focus.py`: the marker
  write in `write_marker` is the only other caller, and it is unchanged).
  - `_record_served(snap, root, whole, segments, eof_empty)` wraps
    `add_served(cur, …)` in it. `_Busy` → the existing
    `FOCUS_WARN:<id>|ledger_unwritable:busy`; an `OSError` opening the lock
    file or writing the ledger → the existing
    `FOCUS_WARN:<id>|ledger_unwritable:<err>` (so
    `test_ledger_unwritable_still_serves` keeps passing); `Stale` / `Refused`
    from the re-check are **not** caught: the verb ends `FOCUS_STALE` (exit 3)
    or `FOCUS_REFUSED` (exit 1) after the chunk, with nothing credited. The
    chunk is delivered (`_deliver`) before the lock is taken — keep that order.
  - `cmd_note` runs its whole read-validate-write inside it. `_Busy` →
    `FOCUS_REFUSED:busy_review:<id>`; an `OSError` on the lock file or the
    write → `FOCUS_FAILED:<id>|findings_unwritable:<err>`.
  - The readers (`show`, `notes`, `locate`) take no lock: both side files are
    replaced atomically.
- **Pause seam**: `AITASK_SITREP_FOCUS_PAUSE_FIFO=<path>` with
  `AITASK_SITREP_FOCUS_PAUSE_AT=<point>`; one helper `_pause(point)` that
  writes `<point>\n` to `<fifo>.reached`, then reads one line from the FIFO
  (the `sitrep_harvest.spawn_test_pause` protocol, so `FocusCase.wait_reached`
  / `release` work unchanged). Points: `note` (in `cmd_note`, inside the lock,
  after the findings file was read), `ledger` (in `add_served`, after
  `read_ledger`), `note_prelock` (in `cmd_note`, after the first `check_bound`,
  before the lock) and `ledger_prelock` (in `cmd_read`, after `_deliver`,
  before the lock).
- **`locate`**: parse `--pointer` with `st.CAPTURE_RE` (argparse type; a
  non-matching value is a usage error, exit 2); the file is
  `<store_dir>/sources/<hex>.txt` (this store only — the path
  `sh.Store.read_retained` opens; never follow a pointer elsewhere).
  **Source validation (review round 1)** — the same guarantees the store's own
  writer gives (`sitrep_todo._retained_lines`, `op_retain`), each failure
  `pointer_unreadable|<pointer>`:
  - the path is a regular file and not a symlink (`os.lstat` + `S_ISREG`),
    opened `O_RDONLY | O_NOFOLLOW`, and its `realpath` is directly inside
    `realpath(<store_dir>/sources)`;
  - at most `st.MAX_RETAIN_BYTES` bytes (read `MAX + 1`; more → refused);
  - **content address**: `sh.hex16(<all file bytes>)` equals the pointer's
    `<hex>` — checked on the whole file before any slicing, so substituted
    contents under a valid name are refused, never matched;
  - the range: `a ≤ b` (the regex accepts `#L5-L3`) and `b ≤` the file's line
    count (`line_count`).
  Then the passage is `slice_lines(file, a, b)`. It is *terminated* when it ends
  with `\n`. Compare line content (`split_lines`) as the wire block says. The
  segment search walks every capture line, finds each occurrence of the
  passage bytes, keeps those where both ends are `is_boundary` and the match
  is not the whole line (that case is a whole-line match), and counts each
  kept occurrence. `first` is the earliest in capture order (line, then
  offset; a whole-line match at line n sorts at offset 0).
- **`show`**: after the `COVERAGE:` line print
  `NOTED:<count>|through=<…>` (a discarded or absent file → `NOTED:0|through=none`).
  Grep every consumer of `focus show` output before landing
  (`.claude/skills/aitask-sitrep/SKILL.md.j2`, `tests/test_sitrep_focus.py`,
  `tests/test_sitrep_skill_contract.sh`, `.aitask-scripts/`): parsers that
  index lines by position must not break.
- No permission / allow-list change: the code-agent allow-lists name the helper
  script, not its verbs. Confirm with
  `grep -rn 'aitask_sitrep.sh' .claude/settings*.json seed/ .codex .opencode 2>/dev/null`.

Steps and tests (from the approved plan):

- New `.aitask-scripts/lib/sitrep_focus_notes.py` (stdlib, pure; no import of
  `sitrep_focus`): findings file parse/render, position compare
  (`none` < `(n, off)` < `eof`), `validate_finding`, `page(rows, from_k,
  max_rows)` with the frame rendering, limits and header constants.
- `.aitask-scripts/lib/sitrep_focus.py`: header grammar (incl. `read`'s
  post-chunk outcome); the focus lock, `_pause` and `_locked_binding` (lock +
  fresh snapshot + `check_bound`), used by `cmd_note` and by `_record_served`
  (which gains a `root` argument; a lock timeout there returns the existing
  `ledger_unwritable` warning, a moved binding ends the verb stale);
  `served_prefix`; the shared cursor validator (used by `cmd_read` and
  `cmd_note`); `cmd_note`, `cmd_notes`, `cmd_locate` (pointer by
  `sitrep_todo.CAPTURE_RE`, the retained file validated as above and read from
  this store only, exact byte search in `snap.data`); `cmd_show` prints
  `NOTED:`; parser and `_VERBS` entries.
- `.aitask-scripts/aitask_sitrep.sh`: verb list in the header comment and the
  usage line (`show|read|note|notes|locate|retain|harvest|complete`; the
  contract test's verb check reads this header). No permission-file change: the
  allow-list is per helper script.
- Grep every consumer of `focus show` output for the new line (the skill and the
  two test files are the known ones).
- `tests/test_sitrep_focus.py`:
  - `FindingsTests`: a multi-chunk read with notes → **simulated session break**
    (only the record id kept) → metadata gives count and the resume cursor →
    continue to eof → `complete` succeeds; `stale_cursor`, `not_after`,
    `not_served`, every `bad_finding` reason, invalid `--through` (exit 2); a
    segment cursor mid-line with segment findings; empty and missing captures;
    the `show` line; a changed capture (rewrite + new `frozen_at`) → discarded,
    old bound args exit 3, the next note starts fresh; an unreadable file →
    discarded and replaced. **Integrity** (a closed list of ≥ 3 findings, each
    case on a fresh copy of the stored file): the last row deleted, all rows
    deleted, the last row deleted **and** `count=` lowered to match, one row's
    text changed to another well-formed text, `through=eof` changed to a valid
    earlier cursor → each is `FINDINGS_DISCARDED:<id>|unreadable` with
    `count=0`, `show` prints `NOTED:0|through=none`, a page request is the
    empty eof page of a zero-length list, and the untouched file still reads
    back whole (the control).
  - `FindingsPagingTests` (**oversized list**): a list at the byte cap
    (≈128 KiB) and one at the count cap; metadata is one line; every page is
    within its row budget and the byte ceiling, holds whole rows, and following
    `next=` yields 1..count exactly once, byte-equal to what was noted; one row
    at budget 1; `findings_full` for both limits; `count+1` is an empty eof
    page, `count+2` exit 2. A **reference walker** (the skill's rule) accepts
    every real page and rejects copies with a missing middle row, a missing
    header, a missing footer and a wrong `rows=`.
  - `FocusLockTests`: a second `note` started while the first is paused inside
    the lock is still running (asserted) until the first is released, then is
    refused `stale_cursor`, and the first one's findings are intact; a lock held
    past the timeout is `busy_review`; without contention the lock file is left
    harmless, and it is at `<frozen root>/.focus-locks/<id>.lock`, not in the
    capture directory.
    **Restore + re-freeze while a writer holds the lock** (review round 3),
    using the repository's own functions for the directory:
    `agent_sessions.remove_captures(rid)`, then
    `agent_sessions.ensure_capture_dir(rid)`, a new `capture.txt` and a new
    `frozen_at` (`edit_record`). (a) CLI: reader A is paused at `ledger` —
    inside the lock, **after** it passed the re-check; the directory is
    removed and recreated; reader B binds the new capture and starts its
    first `read`: its chunk is delivered and the process is **still running**
    (asserted — it waits on the lock, with a long
    `AITASK_SITREP_FOCUS_LOCK_TIMEOUT`); A is released and exits 0; B then
    finishes and reads on to eof → `COVERAGE:<n>/<n>`, and the lock file's
    inode is the same before and after the directory was recreated.
    (b) the same for `note`, A paused at `note`: B's two findings are intact
    (`NOTED:2`). **Pre-fix control**, in-process with threads (`flock` is per
    open file, so two descriptors in one process do contend): with
    `_lock_path` patched to `<capture.txt>.focus.lock` — the capture-directory
    lock this round removes — B does **not** wait, reaches `2/2`, and A's
    write then leaves B at `COVERAGE:0/<n>` (the reviewer's reproduction);
    with the real `_lock_path`, the same choreography has B's thread alive
    until A is released and ends `<n>/<n>`. The control asserts B's
    not-waiting explicitly, so it cannot pass for another reason. Two `read`s of different chunks, the first paused inside the
    ledger lock: the second waits, and afterwards the ledger holds **both**
    ranges; a pre-fix control (the lock stubbed out in a unit test) loses one.
    **Stale writer after fresh progress** (review round 1), both through the
    CLI: (a) a `read` of capture A paused at `ledger_prelock` (its chunk
    already delivered); the capture is rewritten in place with a new
    `frozen_at`; a second session binds capture B and reads it to eof
    (`COVERAGE:<n>/<n>`); the first is released → it exits 3 `FOCUS_STALE`
    after its chunk, and `show` still reads `COVERAGE:<n>/<n>` with the
    ledger file byte-identical to before the release. (b) session A reads
    chunk 1, then its `note --after none --through <chunk 1's next>` with one
    finding is paused at `note_prelock` while B reads to eof and notes two
    findings → the stale note exits 3 and B's findings file is byte-identical
    (`NOTED:2`).
    **Pre-fix controls**, in-process, with `_rebind` patched to return the
    stale snapshot (taken before the rewrite) — each asserts what really
    happens, per assertion (review round 2):
    - *Ledger* (the reviewer's reproduction): the stale
      `_record_served(snapA, …)` replaces B's ledger; B's `show` reads
      `COVERAGE:0/<n>`. With `_rebind` restored: `Stale`, ledger
      byte-identical.
    - *Note, ordinary* — **not** an overwrite: the stale
      `_note_locked(snapA, after=none, through=<chunk 1's next>, one finding)`
      is refused `not_served|through=…|served=L1:0`, because
      `read_ledger(snapA)` reads B's ledger as empty; B's findings file is
      byte-identical. The test asserts exactly that refusal and carries a
      comment: coverage validation blocks this sequence by accident of the
      shared ledger path, it is not the guard.
    - *Note, zero-advance* — the one stale note that passes coverage
      validation: `_note_locked(snapA, after=none, through=L1:0, no findings)`
      (`L1:0` is after `none`, and `served_prefix` of an empty ledger view is
      `L1:0`). Without the re-check it is written and B's two findings are
      gone (B's `notes` reports the file discarded, `count=0`). With `_rebind`
      restored: `Stale`, findings file byte-identical. This is the control
      that fails when the note's re-check is removed.
  - `CoverageRepairTests`: chunks 1–3 read and noted. Three consecutive
    whole-line chunks merge into ONE ledger entry (`L1-L<c>`), so the gap is
    built by rewriting that entry as two — `L1-L<a-1>` and `L<b+1>-L<c>`, with
    chunk 2 = `L<a>-L<b>` — keeping the header lines; the test first asserts the
    ledger really held a single merged entry. Then: the note for chunk 4 is
    `not_served` with `served=L<a>:0`; reading from that position **without a
    note** restores coverage; the same note then succeeds; the findings count
    shows no duplicate. With the ledger made unwritable the second `not_served`
    names the same position (the documented stop).
  - `LocateTests`: a whole-line passage and a one-line segment retained from
    this capture are found at their ranges; a subset range of a pointer; a
    passage retained from another capture is `found=0`; a passage occurring
    twice reports `found=2` and the first; `pointer_unreadable`,
    `empty_passage`; a stale binding exits 3. **Invalid sources** (review
    round 1), each `pointer_unreadable` and never a `found=`: the retained
    file replaced by a symlink to a file holding the same bytes; by a
    directory; its bytes substituted with another passage that **does** occur
    in the capture (content-address mismatch — the false-match case); a
    reversed range `#L2-L1`; a range past the file's end; a missing file.
    Control: the same pointer before the substitution is `found=1`.
    **Match boundaries:** in a
    capture `not ready` / `x` / `ready`, the retained whole line 3 is found
    once, at `L3-L3` — never inside line 1; a two-line passage matches only on
    whole lines; the segment `1@4-9` (unterminated in the store) counts both
    the segment in line 1 and the whole line 3, first `L1@4-9`; a segment
    match that would start or end inside a multi-byte character is not
    counted. **Resumed attempt:** an item
    written from a finding's range, then a break before `complete` (only the
    record id kept, `through=eof`); with no `read` call, `locate` finds that
    item's passage in this capture and reports `found=0` for a same-titled item
    whose passage was retained from another record's capture.
  - `CompleteUnchangedTests`: findings noted to eof but a ledger line removed →
    `not_fully_read`; fully read but nothing noted → `complete` still succeeds.
  - Unit tests for the notes module (render → parse round trip; the integrity
    cases above at the parser level) and `served_prefix` (whole and segment
    ledgers). **Budget walk** (committed, deterministic — review round 1): a
    synthetic capture holding a 28000-byte ASCII line, a 70000-byte line of
    2-, 3- and 4-byte characters, a run of invalid bytes, an empty line and an
    unterminated last line is walked in-process with `serve_chunk` +
    `add_served` under three budgets — the helper defaults (300 / 32768), the
    skill's (400 / 24576, `SKILL.md.j2` step 4) and the skill's floor
    (400 / 256). After every chunk `served_prefix` equals the chunk's `next`
    (`eof` after the last) and the shared validator accepts it as a
    `--through`. The test asserts **segment chunks > 0 under every budget**,
    and that the 28000-byte line is whole under 32768 but segmented under
    24576 (the reviewer's observation, pinned).
- `aidocs/framework/sitrep.md`, "Focused review of one frozen agent": a
  **findings list** bullet (file, binding, the count + check integrity rule,
  discards, the analysed-vs-served cursor, lock + compare-and-swap, where the
  lock lives and why it is keyed by record id and never removed, the
  binding re-check under the lock for both side files and `read`'s post-chunk
  stale outcome, caps, the paging frame, `locate`'s source validation,
  `complete` unchanged).
- Verify: `python3 tests/test_sitrep_focus.py`;
  `shellcheck .aitask-scripts/aitask_sitrep.sh`.

## Plan re-check against the codebase (2026-12-14, before implementation)

The plan was re-checked against the tree at pick time; it holds. Corrections
and precisions for the implementer:

- **Line references still match** `lib/sitrep_focus.py`: WIRE block from line
  43, `add_served` 700, `coverage` 719, `cmd_show` 840, `cmd_read` 885 (cursor
  checks 903–907 are what the shared validator factors out), `build_parser`
  1260, `_VERBS` 1291. `lib/sitrep_focus_notes.py` does not exist yet. No
  commit has touched `sitrep_focus.py` since t2416_1 (95bc6e5b7).
- **Pause seam pattern** is `sitrep_harvest.spawn_test_pause()` (line ~289,
  `AITASK_SITREP_SPAWN_PAUSE_FIFO`): write `<point>\n` to `<fifo>.reached`,
  then `open(fifo).readline()`. Mirror it exactly so `FocusCase.wait_reached`
  / `release` work unchanged. Add `AITASK_SITREP_FOCUS_PAUSE_FIFO`,
  `AITASK_SITREP_FOCUS_PAUSE_AT` and `AITASK_SITREP_FOCUS_LOCK_TIMEOUT` to
  the test module's `CLEAR_ENV` tuple (line ~46).
- **Bounded `flock` pattern**: `lib/sitrep_refresh.py` ~1715
  (`fcntl.flock(fd, LOCK_EX | LOCK_NB)` in a poll loop).
- **`locate` retained file**: `<store_dir>/sources/<hex>.txt`, the same path
  `sh.Store.read_retained` opens (sitrep_harvest.py ~860); read bytes, not
  text, so `slice_lines` / `split_lines` work.
- **`focus show` consumers** are all key-based, none positional:
  `parse_show` in `tests/test_sitrep_focus.py` (dict by prefix),
  `tests/test_sitrep_skill_contract.sh` (`assert_contains` / `grep '^REVIEWED…'`),
  and the skill text (prefix matches). A new `NOTED:` line breaks none.
- **Contract verb check** (`check_verbs`, contract test ~162) reads only the
  first word after `aitask_sitrep.sh` (`focus`), so the header/usage verb list
  update is documentation; still update both lines (14 and ~112).

### Post-phase (risk mitigations)

1. [real_capture_served_prefix_smoke] After the tests pass, run a one-off,
   in-process smoke script (kept in the scratchpad, **not** committed) over
   scratch copies of the 5 largest `~/.config/aitasks/frozen/*/capture.txt`
   (read-only source; nothing under `~/.config/aitasks/` or the repository's
   `.aitask-sitrep/` is written). For each copy: build a minimal `Snapshot`-like
   object whose `rec.capture_txt` points at the scratch copy, and walk it
   **once per budget** — the helper defaults (300 lines / 32768 bytes) and
   the budget the skill actually uses (400 / 24576) — with
   `serve_chunk(lines, n, off, max_lines, max_bytes)` from `(1, 0)` to eof,
   crediting each chunk through `add_served` (a fresh scratch ledger per
   walk), and after every chunk assert (a) `served_prefix(snap)` equals the
   chunk's `next` (or `eof` after the last), and (b) the shared cursor
   validator accepts that position as a `--through`. Sample selection: the 5
   largest captures **plus** the capture with the longest single line (if it
   is not already one of them), so wide lines are sought, not hoped for.
   Report per capture and budget: size, lines, longest line, chunks, segment
   chunks, pass/fail. **Segment coverage is required, not assumed:** the
   report states how many real walks produced ≥ 1 segment chunk under each
   budget; if a budget saw none on real data, say so explicitly in the notes
   — the committed synthetic budget walk (unit tests) is then the segment
   evidence for that budget, and the smoke is reported as whole-line-only
   for it. Any failure is a bug in `served_prefix` / the validator: fix it
   and add a unit test that reproduces the failing shape before Step 8.
   Record the results in Final Implementation Notes. (If no frozen captures
   exist on the machine, say so in the notes; the synthetic budget walk is
   then the only evidence.)


## Verification

- `python3 tests/test_sitrep_focus.py` passes: every existing class, plus FindingsTests, FindingsPagingTests, FocusLockTests, CoverageRepairTests, LocateTests, CompleteUnchangedTests and the unit tests of `sitrep_focus_notes` and `served_prefix`.
- `bash tests/test_sitrep_skill_contract.sh` still passes unchanged (verb list in the `aitask_sitrep.sh` header; one more `show` line).
- `shellcheck .aitask-scripts/aitask_sitrep.sh` is clean.
- `bash tests/run_shell_test.sh tests/test_sitrep_skill_contract.sh` reports no `TMPDIR LEFTOVERS` caused by the lock file (it lives under the test's scratch `AITASKS_FROZEN_DIR`, line ~110 of that test), and nothing is created under the real `~/.config/aitasks/frozen/` by any test (check: no `.focus-locks` entry appears there during the run).
- Restore + re-freeze control: with `_lock_path` patched back into the capture directory, a writer that already passed the re-check replaces a newer reviewer's coverage (`0/<n>`); with the record-keyed lock the newer reviewer waits and ends `<n>/<n>`.
- Pre-fix controls behave as stated: with the lock stubbed out, two concurrent ledger writes lose a range; a plain byte search would report `ready` inside `not ready`.
- Post-phase `real_capture_served_prefix_smoke` passes on the selected real captures under both budgets, with the per-budget segment coverage stated (results recorded in Final Implementation Notes).
- Stale-writer controls, with only `_rebind` patched out: a stale ledger write replaces fresh coverage; an ordinary stale note is refused `not_served` (coverage validation, not the guard); the zero-advance stale note (`--through L1:0`) replaces fresh findings. With `_rebind` in place all three end `Stale` and both files are byte-identical. A findings file cut at a row boundary is `unreadable`. A substituted retained file is `pointer_unreadable`.

## Plan review round 1 (2026-12-14) — concerns and resolutions

| Concern | Verified | Resolution in this plan |
|---|---|---|
| Delayed ledger writes (high) | Valid: `add_served` used the pre-delivery snapshot; `read_ledger` reads another capture's ledger as empty, so the write replaced it. `note --after none` had the same hole. | `_locked_binding`: fresh snapshot + `check_bound` under the lock before either side file is read or written; `read` gains a post-chunk `FOCUS_STALE` / `FOCUS_REFUSED`; two CLI tests + an in-process pre-fix control. |
| Findings integrity (high) | Valid: no count or checksum; a cut at a row boundary parsed as a shorter list. | `count=` and `check=` lines; any mismatch is `unreadable`; five integrity cases + a control. |
| Locate source validation (medium) | Valid: `sitrep_todo._retained_lines` / `op_retain` reject symlinks, non-regular files and mismatched content; the planned `locate` did not. | Regular file, no symlink, inside this store, size cap, content address checked on the whole file, range `a ≤ b ≤ lines`; six invalid-source cases + a control. Still one refusal reason (`pointer_unreadable`). |
| Real capture smoke (medium) | Valid: the skill reads with 400 / 24576 (`SKILL.md.j2:427-432`), not the 300 / 32768 defaults. | Smoke runs both budgets and reports segment coverage; a committed synthetic budget walk guarantees segments under three budgets. |

**Round 2** — *Stale note test control (medium)*: valid. With only the
re-check removed, an ordinary stale note is refused `not_served` before it
writes, because the stale snapshot reads the fresh ledger as empty. The
control now asserts that real refusal, and a second control uses the one
interleaving that passes coverage validation (the zero-advance note,
`--through L1:0`). The CLI assertions and the ledger control are unchanged.

**Round 3** — *Lock inside the disposable capture directory (blocking)*:
valid. A verified restore removes the capture directory and the next freeze
recreates it, so a lock file inside it changes identity and an old writer that
already passed the re-check no longer excludes the new reviewer. The lock is
now keyed by record id under `<frozen root>/.focus-locks/`, outside the
directory restore deletes; a CLI test and a pre-fix control use the
repository's own `remove_captures` / `ensure_capture_dir`.

Same shape, **not** changed here: `complete`'s marker write (`write_marker`)
is also done on a pre-write snapshot, so a stale `complete` can replace a
fresh `.reviewed` marker (the fresh session then reads `REVIEWED:stale` and
must run `complete` again — no evidence is lost, unlike the ledger case).
`complete` stays unchanged in this task by the earlier decision; record it
under "Upstream defects identified" so Step 8b offers the follow-up.

## Post-Implementation

Step 9 of the task workflow (cleanup, archival, merge) applies.

**Note to the sibling — required, not conditional.** `t2520_2`'s task text
was written against the wire before review round 1. Right after plan approval
(first implementation step, before any code), send it one advisory note
(`/aitask-note`, i.e. `./ait note 2520_2 --from 2520_1 …`) naming what its
skill text must account for: (1) `focus read` can now end `FOCUS_STALE`
(exit 3) or `FOCUS_REFUSED` (exit 1) **after** a delivered chunk — the chunk
must be discarded and `>a` restarts from `show`; (2) `focus note` can end the
same way before writing; (3) `pointer_unreadable` now also covers a retained
file that is not a regular file, whose bytes do not hash to its name, or a
reversed range; (4) an `unreadable` findings discard now also covers a count
or checksum mismatch. No output line was renamed or removed. If the
implementation deviates further from any output line or refusal reason,
record it in Final Implementation Notes and send a second note.

## Risk

### Code-health risk: low
- Three new verbs (one read-only), one new on-disk format, a file lock and a small new module beside a large, carefully-contracted one; `read`'s cursor validation is factored out to be shared, its ledger write now takes the lock, and `show` gains one line · severity: low · → mitigation: none (`complete`, `retain`, `harvest` untouched; the chunk is delivered before the lock, and a lock timeout degrades to the existing uncredited-chunk warning; the existing ReadTests / LongLineTests / contract section g guard the read path; pure logic isolated with unit tests)
- `read` now takes a second snapshot under the lock after delivery and can end `FOCUS_STALE` / `FOCUS_REFUSED` after a chunk it already printed — a new exit path on the load-bearing read route, and one more capture read + sha256 per chunk (≤ 1.3 MB, milliseconds) · severity: low · → mitigation: none (the outcome reuses the existing stale / refused lines and exit codes the skill already handles on every verb; ReadTests and the contract test's section g run the unchanged happy path; the stale-writer tests cover the new one; the sibling is told by note)
- Focus lock files are keyed by record id under `<frozen root>/.focus-locks/` and are never removed (removing a held lock would reopen the restore + re-freeze hole), so one empty 0600 file stays per record that was ever reviewed, also after the record is dropped or purged · severity: low · → mitigation: t2545 (sitrep_focus_lock_prune)

### Goal-achievement risk: low
- Served-prefix / segment-cursor math on real wide-line captures could refuse a legitimate `note` · severity: low · → mitigation: inline post-phase real_capture_served_prefix_smoke (also exercised end-to-end later by sibling t2520_2's real-capture smoke)

### Planned mitigations
- timing: after | name: sitrep_focus_lock_prune | type: enhancement | priority: low | effort: low | inline_risk: medium | added_complexity: low | addresses: code-health — focus lock files under <frozen root>/.focus-locks/ are never removed, one empty file per reviewed record | desc: remove a record's focus lock file (<frozen root>/.focus-locks/<id>.lock, written by lib/sitrep_focus.py) when the record itself is deleted (agent_sessions drop / purge), never on restore or re-freeze; show why a lock still held at that moment cannot let a writer replace newer coverage (the record is gone, so the re-check under the lock fails), and test it | created: t2545
- timing: post-phase | name: real_capture_served_prefix_smoke | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement — served-prefix / segment-cursor math on real wide-line captures could refuse a legitimate note | desc: in-process smoke over scratch copies of the 5 largest real frozen captures plus the one with the longest line, under the helper-default and the skill's read budgets: after every chunk, served_prefix equals the chunk's next cursor and the shared validator accepts it as --through; segment coverage reported per budget

## Post-Review Changes

### Change Request 1 (2026-12-15 11:33)
- **Requested by user:** five review concerns on `lib/sitrep_focus.py`. Each was reproduced by a failing regression test before it was fixed; all five were valid.
- **Changes made:**
  1. *Read failure replaced the findings list (high).* `read_findings` now raises `FOCUS_FAILED:<id>|findings_unreadable:<err>` when the file exists but cannot be read; `note` writes nothing, `notes` fails the same way, `show` prints `NOTED:unreadable`. Contents that were read and are malformed or stale are still discarded and replaceable.
  2. *Redirected `.focus-locks` (high).* `_focus_lock` opens the directory with `O_DIRECTORY | O_NOFOLLOW`, uses `fchmod`, and creates the lock file relative to that descriptor. A symlinked directory gives `ledger_unwritable` / `findings_unwritable`, and its target is untouched.
  3. *Redirected `sources/` (medium).* `_retained_bytes` opens `sources/` without following a symlink and the file through that descriptor, and checks the opened file is regular. `O_NONBLOCK` keeps a FIFO from blocking it.
  4. *Oversized pointer numbers (low).* More digits than any retained file has lines is `pointer_unreadable`, before `int()`.
  5. *Infinite lock timeout (low).* `_lock_timeout` needs a finite positive value, else the default.
- **Files affected:** `.aitask-scripts/lib/sitrep_focus.py`, `tests/test_sitrep_focus.py` (6 new tests), `aidocs/framework/sitrep.md`.
- **Concern resolutions:** documentation of 1, 2 and 3 fixed in `aidocs/framework/sitrep.md`, "Focused review of one frozen agent"; 4 and 5 need no documentation change.

### Change Request 2 (2026-12-15 11:56)
- **Requested by user:** one review concern (low): a FIFO at the findings path made `note` wait while it held the focus lock, so a competing `read` was `ledger_unwritable:busy`. Reproduced (the new test timed out) before the fix.
- **Changes made:** one helper, `_open_regular` (`O_NOFOLLOW | O_NONBLOCK`, then a regular-file check on the open descriptor), now opens the findings file, the retained evidence file and the coverage ledger. A FIFO, directory or symlink at the findings path is `findings_unreadable` and is left alone. The ledger was included because `note` reads it under the same lock; a ledger that is not a regular file still reads as no coverage, and the next `read` replaces it.
- **Files affected:** `.aitask-scripts/lib/sitrep_focus.py`, `tests/test_sitrep_focus.py` (1 new test), `aidocs/framework/sitrep.md`.
- **Concern resolutions:** documented in `aidocs/framework/sitrep.md`, the findings list's *Integrity* point.

## Final Implementation Notes

- **Actual work done:** `ait sitrep focus` gained `note`, `notes` and `locate`, and `show` prints `NOTED:`. The findings format, limits, validation and paging are in the new pure module `lib/sitrep_focus_notes.py`. `lib/sitrep_focus.py` owns the files, the record-keyed lock (`<frozen root>/.focus-locks/<id>.lock`), `_locked_binding` (lock, then a fresh snapshot checked against the caller's binding) for both the ledger and the findings file, `served_prefix`, the shared `valid_cursor`, and the `locate` matching. Docs: three bullets in `aidocs/framework/sitrep.md`. Tests: 41 new ones in `tests/test_sitrep_focus.py` (106 in the file, all passing); `tests/test_sitrep_skill_contract.sh` passes unchanged (277).
- **Deviations from plan:**
  - The plan said every consumer of `focus show` was key-based. `ContractE2ETests.test_full_sequence` held a list of every allowed output line, so `NOTED` was added to it.
  - Finding text also refuses U+2028 / U+2029 (`text_control`): many readers split lines on them.
  - After review: `findings_unreadable:<err>` and `NOTED:unreadable` are new outputs, and an OS read failure is no longer treated as a discardable list. See Post-Review Changes.
  - `notes --from` on a discarded list pages it as an empty list without a `FINDINGS_DISCARDED:` line, as the wire block shows. Only the metadata form names the reason.
- **Issues encountered:** none beyond the review findings above. Each was reproduced by a failing test before it was fixed.
- **Key decisions:**
  - The `--findings-file` input is read before the lock is taken, so waiting on stdin never holds it. An unreadable input file is a usage error (exit 2).
  - A findings file whose `through=` is not a valid cursor of the bound capture is `unreadable`, even with a correct checksum.
  - A `.reviewing` ledger that cannot be read still reads as no coverage and is replaced by the next `read`. Losing it only costs reading the capture again.
- **Post-phase smoke `real_capture_served_prefix_smoke`:** passed. 61 frozen captures on the machine; the 5 largest were walked (782,491 to 1,187,636 bytes; 8,564 to 12,933 lines) under 300/32768 and 400/24576, 10 walks, 29 to 52 chunks each. After every chunk `served_prefix` equalled the chunk's `next` and `valid_cursor` accepted it. The capture with the longest line (687 bytes) was already one of the five. **No real walk produced a segment chunk under either budget**, so for both budgets this smoke is whole-line evidence only. The segment evidence is the committed synthetic walk (`NotesUnitTests.test_every_chunk_end_is_a_valid_note_cursor`). The smoke ran once, before the review fixes; those did not touch chunking, `served_prefix` or `valid_cursor`.
- **Documentation review:** `aidocs/framework/sitrep.md`: level=findings:1 (no `depth`, like every page under `aidocs/framework/`; left as it is), prose=findings:1 (only this task's bullets were checked, the rest predates the task; left as it is), reader=not-run(untagged), claims=ok. No page was deleted or renamed.
- **Upstream defects identified:**
  - `.aitask-scripts/lib/sitrep_focus.py:1055 — write_marker / cmd_complete write the .reviewed marker from a snapshot taken before the write and without the focus lock, so a stale complete can replace a newer review's marker (it then reads REVIEWED:stale and complete must be run again)`
  - `.aitask-scripts/lib/sitrep_focus.py:1406 — retain --lines and complete --items (line 1443) call int() on an unbounded digit string, so a number over 4300 digits ends in a ValueError traceback instead of a refusal`
- **Notes for sibling tasks:**
  - t2520_2 was sent two notes with the wire changes: the outcomes after a `read` chunk, the wider `pointer_unreadable`, the count and checksum discard, `findings_unreadable`, `NOTED:unreadable`, and U+2028 / U+2029.
  - `findings_discarded` / `FINDINGS_DISCARDED` means the next `note --after none` replaces the list. `findings_unreadable` means stop and report: the stored findings may be intact.
  - `walk_page` in `tests/test_sitrep_focus.py` is the reference rule for accepting a page. The skill text should state the same rule.
  - Resume from `notes` `through=`, never from the ledger. On `not_served|…|served=<S>`, read again from `<S>` without a note in between, then repeat the same note.
