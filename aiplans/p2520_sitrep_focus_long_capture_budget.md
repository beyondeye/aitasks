---
Task: t2520_sitrep_focus_long_capture_budget.md
Base branch: main
Output branch: main
---

# t2520 — `>a` findings that survive compaction (stored findings list, paged)

## Context

`>a <agent>` (sitrep skill, t2416_2) reads a frozen agent's whole capture chunk by
chunk and keeps its "running list of findings" **only in the agent's context**.
Measured on the 62 real frozen captures: median 208 KiB, 40% over 256 KiB, largest
1.26 MB (≈53 reads, ≈300k tokens). A typical `>a` either stops at the 256 KiB
"Read all?" question or reads hundreds of KiB into one session, and a compaction
partway loses every finding.

Goal: the capture read — the expensive part — is never repeated and never lost:
findings are stored as they are found, a broken-off read resumes where it
stopped, and the stored list is only ever read in bounded, verifiable pages.

Decisions taken with the user:
- **Scope: the findings list only.** After three review rounds the stored *draft
  batch* (`reconcile` / `batch`, approval binding) kept growing; it moves to its
  own follow-up task with the ten review concerns as requirements. Here the
  batch stays in the session, as today.
- The 256 KiB question is **raised to 512 KiB**, asked about the *unread* bytes only.
- Trailing-padding trim (task item 3) is **not done**; it moves to follow-up 1.
- **Two children** (helper, then skill) plus a manual-verification sibling.
  Nothing user-visible changes until child 2 (the skill text) lands.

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

### How the skill uses it (`>a`)

- **Step 1** reports `NOTED` with the other show lines.
- **Step 4 (read).** `focus notes` metadata first. `through≠none` → a resumed
  review: say so, cursor = `through` (`eof` → no read). `FINDINGS_DISCARDED` →
  the list was for other bytes: start at 1. The long-read question is asked only
  when the unread bytes (`remaining=`) exceed **512 KiB**: "Read the remaining N
  KiB (about K reads)?". After each chunk passes the span walk and the ledger
  check, `focus note --after <prev> --through <next|eof>` with that chunk's
  findings (none is a valid note) **before** the next read. A finding is one
  line naming something that may need an item, never a summary of the chunk.
  Refusals: `stale_cursor` → another session noted: re-read the metadata and
  continue from it; `bad_finding` → fix that line and resend;
  `findings_unwritable` twice at one cursor, `findings_full` or `busy_review` →
  stop before any proposal: the review is not done, and what was noted stays for
  the next `>a`.
- **`not_served|through=<T>|served=<S>` — repair, bounded.** `<S>` is the first
  position whose coverage is missing. `<S>` at or after the `--after` cursor →
  the chunk just read was not credited: read it once more, then note. `<S>`
  before it → an earlier range lost its coverage: read from `<S>` forward to the
  `--after` cursor again **noting nothing** (its findings are already saved; the
  re-read only restores coverage), then send the same note. If `not_served`
  then names the same `<S>` again, **stop**: the review is not done because
  coverage cannot be recorded — report `<S>` and go to step 6. One repair pass,
  never a loop.
- **Step 5 (one batch, built from the stored list, page by page).** `focus notes`
  metadata must read `state=closed`, else back to step 4. Then from finding 1,
  ONE page at a time: walk it, fold each finding into the session's proposals
  (the same work as a proposal → add its range; a later resolution or
  cancellation → remove the proposal; already tracked → "covered by c<M>"; new
  work → a new proposal carrying the finding's exact range; nothing to track →
  nothing), checking against the current state as today. After a page is
  folded only the proposals are needed. The question, the identity check, the
  writes and `complete` stay as they are; a proposal's range is the finding's
  (`L<a>-L<b>` → `retain --lines <a>-<b>`, `L<n>@<s>-<e>` → `<n>@<s>-<e>`).
- **Page walk and retry.** A page that fails the walk above, or comes with a
  truncation notice, is read again at the SAME cursor with half the row budget
  (100, 50, … 1). A failure at one row → stop: the review is not done, and no
  approval is asked from an incomplete list.
- **Session break rule.** When the context no longer holds the bound
  ID/INSTANCE/DIGEST, the current chunk, or the proposals folded so far (a
  compacted or resumed session): restart at step 1. Step 4 resumes at the stored
  cursor and reads nothing twice; step 5 starts again at finding 1, because
  proposals live only in the session. The approval is asked only by a session
  that folded every page itself.
- **Passage checks use `focus locate`, in every run** (new example
  `focus-locate`). Step 5(b)'s candidate rule keeps its three conditions — the
  origin names this agent's task or window, the passage is in THIS capture, the
  background describes the same work — and the second one becomes
  `found=` ≥ 1 from `locate`, in place of "find them in what step 4 read". A
  same-titled candidate whose passage reads `found=0` is another capture's item
  and stays distinct. Step 6's retained-passage list is checked the same way.
- **Inventory wording stays conservative.** The inventory is complete only when
  this run reached step 5 from a closed findings list with `COVERAGE` full (read
  now or resumed), checked every candidate with `locate`, and the record has a
  task or a usable window. The `REVIEWED:done` path and every early exit keep
  today's "possibly saved (unverified)" / incomplete wording.
- **Step 6** names the kept findings and the resume point when the review is not
  done.

**Stated limit.** Reconciliation is redone after a break, and a review's findings
are capped at 128 KiB. Storing the batch itself is the follow-up task below.

## Children

Created: `t2520_1`, `t2520_2`, and the manual-verification sibling `t2520_3`
(plans in `aiplans/p2520/`).

Children auto-depend on their earlier siblings. Each child plan is written from
this plan after approval (`aiplans/p2520/…`), with the Design section copied in.

### t2520_1 — `sitrep_focus_findings_list` (enhancement, effort medium)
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

### t2520_2 — `sitrep_focus_skill_durable_review` (enhancement, effort medium)
- `.claude/skills/aitask-sitrep/SKILL.md.j2`, `>a`: steps 1, 4, 5, 6 as in "How
  the skill uses it"; the "Writing" section's list of `>a` verbs; new example
  blocks `focus-notes`, `focus-notes-page`, `focus-note`, `focus-locate`.
- `tests/test_sitrep_skill_contract.sh` section g, from the example blocks:
  - **A call log (how every "no re-read" claim below is observed).** For these
    flows `example()` points the commands at a shim `aitask_sitrep.sh` in `$TMP`
    that appends its arguments to a log file and execs the real helper. The
    assertions read the `focus read` lines and their `--from` cursors from that
    log. The ledger is **not** used as evidence: `add_served` merges overlapping
    and adjacent ranges, so a redundant read leaves it byte-identical.
  - **g1h** durable findings: two chunks of the 900-line capture noted with
    findings A/B; every shell variable but `SX_ID` dropped; `focus-notes` gives
    the resume cursor; the read continues to eof with a note per chunk. The log
    holds no `focus read` after the break whose cursor is before the resume
    cursor, and each chunk's cursor appears exactly once overall.
  - **g1i** paged reconciliation with a break: `focus-notes-page` with a small
    row budget; a break after page 1; the fold restarts at finding 1. The log
    holds **zero** `focus read` calls from the break to the approval. The
    proposals' ranges come from the findings and `focus-retain` keeps exactly
    those lines; `focus-item`, then `focus-complete`.
  - **g1i2** a resumed attempt after an item landed but before `complete`: the
    identity check finds the landed item with `focus-locate` (`found=` ≥ 1) and
    reuses it; a same-titled item of another agent reads `found=0` and stays;
    nothing is written twice, and the log holds no `focus read`. The existing
    g2b passage assertions move from `grep` on the capture file to the
    `focus-locate` example.
  - **g1i3** an earlier coverage gap after its findings were saved (the merged
    ledger entry split around chunk 2): the documented repair — read from
    `served=` without a note, then the same note — succeeds, and the log holds
    exactly the repair reads.
  - **g1j** a `page_walk` helper mirroring the skill's rule: a page with rows
    removed from the middle, a clipped tail and a missing header each fail; the
    same cursor at half the row budget passes; a failure at one row stops with
    the review not recorded.
  - **g1k** a STALE capture discards the list; `complete` still refuses with a
    ledger line removed.
  - Header comment list; section m mutant: a removed `focus-note` example is
    reported.
- Goldens: regenerate `tests/golden/skills/aitask-sitrep/SKILL-{default,fast,remote}-claude.md`
  (command in `aidocs/framework/skill_authoring_conventions.md`); the diff must
  be the `>a` text only. Codex / OpenCode render from the same template (their
  trees hold stubs), so no port tasks.
- Docs: `website/content/docs/skills/aitask-sitrep.md` "Reviewing one frozen
  agent" (findings are saved as it reads; an interrupted review resumes where it
  stopped; the findings are worked through in parts and end in one
  confirmation; the question is above 512 KiB of unread output), current-state
  prose only, then `python3 website/check_links.py --build`.
  `aidocs/framework/sitrep.md` "The skill side": note per chunk, resume, paged
  fold, the session break rule, the stated limit; the 512 KiB decision with the
  measurements (62 captures: median 208 KiB, p75 392, p90 637, max 1.26 MB /
  12,484 lines; 40% > 256 KiB, 18% > 512 KiB); the trim decision (≈22%, would
  change the reversible display contract and the span-walk grammar).
- Verify: `bash tests/test_sitrep_skill_contract.sh`;
  `bash tests/test_skill_render_aitask_sitrep.sh`;
  `./.aitask-scripts/aitask_skill_verify.sh`; the link check; the smoke below.

### Post-phase (risk mitigations)
1. [real_capture_smoke] Last step of t2520_2. Against scratch copies of the real
   frozen captures (copied under `$TMPDIR` into scratch records — never the real
   store or registry), a throwaway driver (scratchpad, not committed): `read` at
   24576 bytes + `note` per chunk to eof with a synthetic finding per chunk, one
   break/resume at a random chunk, then every findings page walked. Expect no
   `not_served` / `FOCUS_RANGE`, full coverage, resume cursor == the last noted
   `through`, every page passing the walk. Counts and timings go in Final
   Implementation Notes.

### Manual-verification sibling
Offered through the workflow's post-child-creation step: a live `>a` on the
largest real frozen agent with a forced compaction during the read and another
during reconciliation; it must resume the read from the stored cursor, redo only
the reconciliation, and finish with one approval. This is the confirmed
`sitrep_focus_live_compaction_check` mitigation.

## Follow-up tasks (created right after approval; task text only)

Standalone tasks, label `sitrep`, anchor 2416, `--deps 2520`; 5 and 6 also
depend on 4.

1. **sitrep_focus_transcript_compression** (t2529; performance, medium/medium) —
   reversible transcript compression and deduplication: repeated terminal
   redraws, identical output blocks, whitespace, decorative content. Preliminary
   experiment on the 62 captures: collapsing identical blocks of ≥ 8 lines saved
   18% of bytes overall, 26% across the 11 largest, 40% on the largest; trailing
   spaces ≈22%. Measure actual token savings. Keep original coordinates,
   occurrence order and exact evidence retrieval.
2. **sitrep_focus_stored_draft_batch** (t2530; enhancement, medium/high) — store the
   `>a` batch itself so reconciliation and the final approval survive a break
   and lift the 128 KiB findings cap. The task text records the design reached
   here (`reconcile` / `batch` verbs, entries in the todo writer's own grammar)
   and the ten review concerns as requirements: bounded entry rows with
   separately paged provenance; verifiable pages with a bounded retry; the
   writer's ref / source / related representations (long push refs, trail
   watches, cross-project tasks); serialized compare-and-swap writes; approval
   bound to a batch identity that a rebuilt batch cannot reuse, checked on every
   entry read during the writes; revalidation against current evidence that
   resumes after a break; field-preserving updates; a bounded approval summary
   for a near-maximum batch; one completion form with a defined zero-findings
   and empty-capture path; an evidence preflight (passage rules and the final
   context size with the real pointer) before approval.
3. **sitrep_focus_cross_chunk_reasoning** (t2531; feature, medium/high) — track
   commitments, decisions, questions, failures and their later resolutions,
   revisions or cancellations across the transcript, so obsolete findings do not
   become sitrep items.
4. **sitrep_focus_review_quality_benchmark** (t2532; test, high/high) — representative
   transcripts with known expected findings (distant resolutions, contradictory
   decisions, repeated output, interrupted sessions); measure recall, false
   positives, tokens and elapsed time. Mechanical coverage alone does not
   establish review quality.
5. **sitrep_focus_subagent_review** (t2533; feature, medium/high) — optional
   subagent-based review of large captures: logical sections with controlled
   overlap, independent reviewers returning structured findings with source
   ranges, a coordinator reconciling cross-section dependencies and duplicates.
   Evaluated against 4. The single-agent path stays.
6. **sitrep_focus_long_context_strategies** (t2534; feature, medium/medium) —
   hierarchical summarization and recursive/selective retrieval, evaluated
   against 4; keep the exhaustive-review guarantee or name any reduced-coverage
   mode explicitly.

Step 9 (Post-Implementation) runs per child; the parent archives with its last
child.

## Risk

### Code-health risk: low
- Three new verbs (one read-only), one new on-disk format, a file lock and a small new module beside a large, carefully-contracted one; `read`'s cursor validation is factored out to be shared, its ledger write now takes the lock, and `show` gains one line · severity: low · → mitigation: none (`complete`, `retain`, `harvest` untouched; the chunk is delivered before the lock, and a lock timeout degrades to the existing uncredited-chunk warning; the existing ReadTests / LongLineTests / contract section g guard the read path; pure logic isolated with unit tests)

### Goal-achievement risk: medium
- The durability only helps if the agent really notes every chunk, walks every page, and after a compaction resumes from the metadata instead of memory — skill-text compliance cannot be enforced mechanically, and a real compaction cannot be reproduced in tests (they simulate it by dropping state) · severity: medium · → mitigation: sitrep_focus_live_compaction_check
- Served-prefix / segment-cursor math on real wide-line captures could refuse a legitimate `note` and stop a review · severity: low (residual — addressed by inline post-phase real_capture_smoke) · → mitigation: inline post-phase real_capture_smoke
- Reconciliation still lives in the session: a break there redoes it, and a review whose findings pass 128 KiB stops as not done · severity: medium · → mitigation: none (stated limit; owned by follow-up task 2, the stored draft batch)
- Page-by-page folding can miss a late resolution of early work or keep duplicates · severity: low · → mitigation: none (owned by follow-up tasks 3 and 4)

### Planned mitigations
- timing: post-phase | name: real_capture_smoke | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: served-prefix / segment-cursor math on real captures | desc: read+note-to-eof, one break/resume and a full page walk over scratch copies of the 62 real frozen captures (last step of t2520_2)
- timing: after | name: sitrep_focus_live_compaction_check | type: manual_verification | priority: medium | effort: medium | inline_risk: low | added_complexity: medium | addresses: agent compliance with note-per-chunk, paged folding and resume-after-compaction | desc: live >a on the largest real frozen agent with a forced compaction during the read and another during reconciliation; realised as the manual-verification sibling child created at split time | created: t2520_3
