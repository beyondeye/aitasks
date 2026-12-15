---
priority: high
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: []
issue_type: enhancement
status: Done
labels: [sitrep]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
risk_mitigation_tasks: [2545]
assigned_to: dario-e@beyond-eye.com
anchor: 2416
implemented_with: claudecode/fable5_2
created_at: 2026-12-14 15:41
updated_at: 2026-12-15 12:15
completed_at: 2026-12-15 12:15
---

## Context

Child 1 of 2 of t2520 (parent plan: `aiplans/p2520_sitrep_focus_long_capture_budget.md`).

The sitrep skill's `>a <agent>` (focused review of ONE frozen agent, t2416_2)
reads the agent's whole capture chunk by chunk through `ait sitrep focus read`
and keeps its findings **only in the reviewing agent's context**. Measured on
62 real frozen captures: median 208 KiB, 40% over 256 KiB, largest 1.26 MB
(about 53 reads, about 300k tokens). A compaction partway loses every finding,
and the read has to start over.

This child adds the **helper side**: a stored findings list beside the coverage
ledger, written chunk by chunk (`note`), read back as one metadata line or in
bounded, verifiable pages (`notes`), plus a read-only `locate` verb that tells
whether a retained passage is in the bound capture. Nothing user-visible
changes until child 2 (`t2520_2`, the skill text) uses these verbs.

Out of scope (decided with the user after four plan-review rounds): storing the
draft *batch* of proposals (`reconcile` / `batch` verbs, approval bound to a
batch revision). That is a separate follow-up task
(`sitrep_focus_stored_draft_batch`). Do not add it here.

## Key Files to Modify

- `.aitask-scripts/lib/sitrep_focus_notes.py` — **new**, stdlib only, pure (no
  import of `sitrep_focus`): findings file parse/render, position compare,
  finding validation, paging and frame rendering, limits.
- `.aitask-scripts/lib/sitrep_focus.py` — header grammar (WIRE block, from line
  ~42), the focus lock + pause seam, `served_prefix`, a shared cursor validator
  factored out of `cmd_read` (lines ~885–920), `cmd_note`, `cmd_notes`,
  `cmd_locate`, one new `NOTED:` line in `cmd_show` (line ~840), parser
  (`build_parser`, ~1260) and `_VERBS` (~1291). `add_served` (~700) takes the
  lock.
- `.aitask-scripts/aitask_sitrep.sh` — the verb list in the header comment
  (line 14) and the usage line (line 112):
  `show|read|note|notes|locate|retain|harvest|complete`.
  `tests/test_sitrep_skill_contract.sh` reads this header for its verb check.
- `tests/test_sitrep_focus.py` — new test classes (listed below).
- `aidocs/framework/sitrep.md` — section "Focused review of one frozen agent":
  one **findings list** bullet.

## Reference Files for Patterns

- `.aitask-scripts/lib/sitrep_focus.py`:
  - `Snapshot`, `snapshot()`, `check_bound()`, `_require_capture()`,
    `resolve_exact()` — every bound verb starts like `cmd_read` / `cmd_retain`.
  - The ledger: `ledger_path`, `read_ledger` (header lines
    `LEDGER_HEADER` / `sha256=` / `instance=`, ignored when for other bytes),
    `add_served`, `_merge`, `coverage` — `served_prefix` follows `coverage`'s
    rules (whole intervals, per-line segments, the `(0, 0)` eof entry of an
    empty capture).
  - `_atomic_write`, `write_marker` / `marker_state` — the pattern for a bound
    side file with `stale` / `unreadable` states.
  - `is_boundary`, `split_lines`, `line_spans`, `slice_lines`,
    `SEGMENT_RE`, `LINES_RE`, `FROM_RE`.
  - Exceptions and exits: `Refused` (1), `RangeRefused` (2), `Stale` (3),
    `Failed`.
  - `cmd_retain` + `_passage_checks`: a whole-line retain stores
    `slice_lines(...)` (terminators kept); a segment retain stores the raw
    bytes of `lines[n-1][s:e]` (no terminator). `locate`'s eligibility rule
    depends on exactly this.
- `.aitask-scripts/lib/sitrep_todo.py`: `CAPTURE_RE`
  (`sources/<16 hex>.txt#L<a>[-L<b>]`), imported as `st` in `sitrep_focus`.
- `.aitask-scripts/lib/sitrep_harvest.py`: the pause-FIFO seam and its
  `<fifo>.reached` protocol; `Store` (where `sources/` lives).
- `tests/test_sitrep_focus.py`: `FocusCase` (`make_record`, `bind`, `focus`,
  `read_all`, `fifo`, `wait_reached`, `release`, `focus_bg`, `with_env`,
  `add_item`, `rewrite_in_place`, `edit_record`), `CompleteTests`,
  `LongLineTests`, `RetainTests`.
- `fcntl.flock` use elsewhere under `.aitask-scripts/lib/` (grep `flock`) for
  the bounded-wait lock pattern.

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

**One lock, compare-and-swap.** `note` holds `<capture.txt>.focus.lock`
(`fcntl.flock`, bounded wait, default 10 s, `AITASK_SITREP_FOCUS_LOCK_TIMEOUT`;
timeout → `FOCUS_REFUSED:busy_review:<id>`) across its read-modify-write, and
names the cursor it continues from (`--after`); a mismatch is refused and writes
nothing. So two sessions can neither lose each other's findings nor interleave.
**The ledger's read-modify-write (`add_served`) takes the same lock**, so two
concurrent `read`s can no longer drop each other's coverage; a lock timeout
there is the existing `FOCUS_WARN:<id>|ledger_unwritable:busy` (chunk served,
not credited). The chunk is still delivered before the lock is taken. Test seam
`AITASK_SITREP_FOCUS_PAUSE_FIFO` + `AITASK_SITREP_FOCUS_PAUSE_AT=<note|ledger>`
(pause inside the lock after the state read; the `<fifo>.reached` protocol of
`sitrep_harvest`).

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
  refusals: pointer_unreadable|<pointer>   (no retained file, or the range is past its end)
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


## Implementation Plan

Details the wire above leaves to the implementer, fixed here:

- **Findings file** `<capture.txt>.findings` (text, UTF-8, written with
  `_atomic_write`):
  ```
  sitrep focused review findings v1
  sha256=<digest>
  instance=<instance>
  through=<none|L<n>:<off>|eof>
  <range>|<text>            one line per finding, in order (number = position)
  ```
  A file whose first line is not the header, or with a malformed `through` or
  finding line, is `unreadable`; other `sha256=` → `digest`; other `instance=`
  → `instance`. In all three cases the readers report the discard and behave
  as if the list were empty (`through=none`, `count=0`); the next
  `note --after none` replaces the file.
- **Order of checks in `note`** (first failure wins, nothing written):
  resolve + snapshot + `check_bound` → take the lock → read the file (a
  discard prints `FOCUS_WARN:<id>|findings_discarded:<why>` and continues with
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
- **Lock**: `<capture.txt>.focus.lock`, `fcntl.flock(LOCK_EX | LOCK_NB)` polled
  until the timeout (default 10 s, `AITASK_SITREP_FOCUS_LOCK_TIMEOUT`, a float).
  `note` → `FOCUS_REFUSED:busy_review:<id>` on timeout. `add_served` takes the
  same lock around its read-merge-write; on timeout it raises an `OSError`
  whose text is `busy`, so `_record_served` prints the existing
  `FOCUS_WARN:<id>|ledger_unwritable:busy`. The chunk is delivered (`_deliver`)
  before the lock is taken — keep that order. The lock file is never removed.
- **Pause seam**: `AITASK_SITREP_FOCUS_PAUSE_FIFO=<path>` with
  `AITASK_SITREP_FOCUS_PAUSE_AT=note|ledger`: inside the lock, after the state
  read, write `<fifo>.reached` then block on opening the FIFO for reading (the
  `sitrep_harvest` protocol, so `FocusCase.wait_reached` / `release` work
  unchanged).
- **`locate`**: parse `--pointer` with `st.CAPTURE_RE`; read
  `<store>/sources/<hex>.txt` (this store only — the same directory
  `sh.Store(root, store_dir)` writes to; never follow a pointer elsewhere);
  the passage is `slice_lines(file, a, b)`. It is *terminated* when it ends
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
- `.aitask-scripts/lib/sitrep_focus.py`: header grammar; the focus lock + pause
  seam, taken by `cmd_note` and by `add_served` (a timeout there returns the
  existing `ledger_unwritable` warning); `served_prefix`; the shared cursor
  validator (used by `cmd_read` and `cmd_note`); `cmd_note`, `cmd_notes`,
  `cmd_locate` (pointer by `sitrep_todo.CAPTURE_RE`, the retained file read from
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
    discarded and replaced.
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
    harmless. Two `read`s of different chunks, the first paused inside the
    ledger lock: the second waits, and afterwards the ledger holds **both**
    ranges; a pre-fix control (the lock stubbed out in a unit test) loses one.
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
    `empty_passage`; a stale binding exits 3. **Match boundaries:** in a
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
  - Unit tests for the notes module and `served_prefix` (whole and segment
    ledgers).
- `aidocs/framework/sitrep.md`, "Focused review of one frozen agent": a
  **findings list** bullet (file, binding, discards, the analysed-vs-served
  cursor, lock + compare-and-swap, caps, the paging frame, `complete` unchanged).
- Verify: `python3 tests/test_sitrep_focus.py`;
  `shellcheck .aitask-scripts/aitask_sitrep.sh`.


## Verification Steps

- `python3 tests/test_sitrep_focus.py` — every existing class still passes
  (ReadTests, LongLineTests, RetainTests, CompleteTests guard the read path
  and `complete`), and the new classes pass.
- `bash tests/test_sitrep_skill_contract.sh` — still passes unchanged (its verb
  check reads the `aitask_sitrep.sh` header; `show` gained one line).
- `shellcheck .aitask-scripts/aitask_sitrep.sh`.
- `bash tests/run_shell_test.sh tests/test_sitrep_skill_contract.sh` reports no
  `TMPDIR LEFTOVERS` from the new lock file (it lives beside the capture, in
  the test's scratch registry).
- Pre-fix controls: the ledger-lock test has a unit-level control with the lock
  stubbed out that loses one range; the `locate` boundary test would report a
  match inside `not ready` under a plain byte search.

## Notes for sibling tasks

`t2520_2` writes the skill text against this wire exactly as specified. If the
implementation has to deviate from any output line or refusal reason, record
the deviation in this task's Final Implementation Notes **and** send a note to
`t2520_2` (`./ait note 2520_2 --from 2520_1 --text "…"`).

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-15T07:53:44Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-15T10:02:23Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-15T10:10:13Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:ffeee6c47e261198

> **✅ gate:risk_evaluated** run=2026-12-15T10:10:13Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2520_1/risk_evaluated_2026-12-15T10:10:13Z-risk_evaluated-a1.log`
