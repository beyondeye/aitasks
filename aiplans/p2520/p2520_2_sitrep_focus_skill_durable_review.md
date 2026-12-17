---
Task: t2520_2_sitrep_focus_skill_durable_review.md
Parent Task: aitasks/t2520_sitrep_focus_long_capture_budget.md
Sibling Tasks: aitasks/t2520/t2520_1_*.md
Archived Sibling Plans: aiplans/archived/p2520/p2520_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-16 18:41
---

# t2520_2 — `>a` stores its findings and resumes (skill text, contract tests, docs)

## Context

Skill side of t2520 (parent plan `aiplans/p2520_sitrep_focus_long_capture_budget.md`,
approved 2026-12-14). `t2520_1` (archived) added `ait sitrep focus note | notes |
locate`, the `NOTED:` line of `focus show` and the lock around the coverage
ledger. Today `>a` keeps its "running list of findings" only in the session, so a
compaction partway through a typical capture (median 208 KiB, 40% over 256 KiB,
max 1.26 MB) loses every finding. This child makes the `>a` text use the new verbs:
findings are stored per chunk, a broken-off read resumes from the stored cursor,
the batch is built from the stored list page by page, passage checks go through
`locate`, and the long-read question moves to 512 KiB of unread output.

Decisions already taken with the user (do not reopen): the draft batch stays in
the session (a break redoes reconciliation only); no trailing-padding trim; one
approval for the whole batch; exact evidence ranges.

Authoritative wire: the header of `.aitask-scripts/lib/sitrep_focus.py` (lines
43–186), which matches the Design below plus the deltas in "Plan verification".

## Plan verification (2026-12-15, before implementation)

Checked against the code, t2520_1's archived plan (Final Implementation Notes,
Post-Review Changes) and this task's three inbox notes (acknowledged). The
design holds; these deltas are folded into the steps below:

1. **Outcomes after a delivered chunk / before a note writes** (note 1):
   `focus read` may end `FOCUS_STALE` (exit 3) or `FOCUS_REFUSED` (exit 1)
   **after** `CHUNK_END:`; `focus note` may end the same way before writing.
   Skill rule: discard that chunk (nothing was credited or noted) and restart
   from step 1. The existing text "a `FOCUS_REFUSED:` line → report it and stop"
   is narrowed to a refusal with **no** chunk before it.
2. **`findings_unreadable`** (note 2): `note`/`notes` can end
   `FOCUS_FAILED:<id>|findings_unreadable:<err>` (exit 1) and `show` prints
   `NOTED:unreadable`. The stored findings may be intact: stop and report, never
   start over with `note --after none`. `FINDINGS_DISCARDED` / the
   `findings_discarded:` warn keep their meaning (contents read and malformed or
   for other bytes → the next `note --after none` replaces them).
3. Finding text also refuses U+2028/U+2029 (`text_control`); `pointer_unreadable`
   covers more causes (same single reason). No skill change beyond naming them.
4. **A chunk with no findings cannot use the heredoc.** `split_lines(b"\n")` is
   one empty line → `bad_finding|…|range`. So a fifth example block,
   `focus-note-none` (no `--findings-file`), is the "nothing found in this chunk"
   form; `focus-note` keeps the heredoc.
5. A finding must end at or before the note's `--through`: a whole-line range
   needs `b < n` of `through=L<n>:<off>`. A finding is **never deferred** to a
   later note (see review round 1, concern 1): in the line a chunk ends inside it
   is saved as its served segment.
6. `complete`'s refusal handling stays in one place (step 5(d)), unchanged (note
   3: t2544 owns any change to `complete`).
7. Extra doc page: `website/content/docs/workflows/sitrep.md` ("Review a frozen
   agent before dropping it", step 2) says a declined review "reads the output
   again" — no longer true (the closed findings list is folded again, nothing is
   re-read).
8. g1d and g2g also check a passage with `grep` on the capture file; they move to
   `focus-locate` with g2b, since step 6 now checks passages that way.

## Plan review round 1 (2026-12-15) — concerns and resolutions

All five were checked against the code and are valid.

| Concern | Verified | Resolution |
|---|---|---|
| Split-line findings (high) | Valid. With "note it with the next chunk", a note advances `through` past a finding seen inside a partly served line; the resumed read starts after it, so a break loses it and `complete` still succeeds (it does not read findings). | Step 4: a finding is saved **in the note of the chunk where it was seen, never later**. Inside the line the chunk ends in, it is given as the served segment `L<n>@<s>-<e>` (bounds from the segment lines); one that spans whole lines into that line becomes two findings (whole lines + segment). `beyond_through` → narrow to what was served, never defer. A later chunk may add its own part. New regression **g1l** (below), with a pre-fix control. |
| First-page count (high) | Valid. `notes --from` pages a discarded list as an empty one (`of=0`, `eof`) with no discard line (t2520_1's noted deviation), and the old rule only compared pages with each other. | Step 5: bind `of=` on **every** page, the first included, to `count=` of the closed metadata read. A mismatch → re-read the metadata once and restart the fold from finding 1; a second mismatch, or a list no longer `state=closed` → stop, review not done, no approval. g1j exercises a list emptied after the metadata read. |
| Refusal precedence (high) | Valid: `note`'s own reasons all print `FOCUS_REFUSED:<reason>\|…` (`sitrep_focus.py:1219-1259`, `main` 1748). | One refusal table in step 4, keyed on the first token after `FOCUS_REFUSED:`: `stale_cursor`, `bad_finding`, `not_served`, `busy_review`, `findings_full` → their own handling; `not_after` → terminal (stop, not done, report — the skill only sends the chunk's own `next=`, so it means a mistake or another writer). **Any other reason** (`live:`, `in_flight:`, `capture_missing:`, `not_found`, `foreign:`, … — a binding or record refusal) → the record moved: discard the chunk, restart at step 1. `FOCUS_STALE` (exit 3) → the STALE rule. Step 1's paragraph points at this table instead of a blanket rule. |
| Multiple ranges per proposal (medium) | Valid: `retain` takes one range; the examples attach one `capture:`. The writer accepts several `  - capture:` lines under `- sources:` (the harvest writes four; `_parse_context_body`, `sitrep_todo.py:581`), bounded by `MAX_CONTEXT_BYTES` 2000. | Step 5: a proposal keeps every finding range it folded, separately (merging only ranges that overlap or touch, never across a gap). On write: one `retain` per range, and the item carries one `  - capture: <pointer>` line per range, in capture order, within the writer's context byte budget (round 2 replaced a fixed pointer cap with the measured budget). Identity (5(b)): **every** `capture:` pointer of a candidate locates (`found=` ≥ 1). Step 6: each pointer is checked on its own; the item is listed with the pointers found. g1i folds a two-range proposal across pages. |
| g1k order (medium) | Valid: the replacement capture has no credited coverage, so a note before reading it is `not_served\|…\|served=L1:0`. | g1k: re-bind, harvest, read the first chunk, **then** `note --after none` → `FOCUS_WARN findings_discarded:digest` + `FOCUS_NOTED`, and the page shows only the new findings; then the missing-coverage check. |

## Plan review round 2 (2026-12-15) — concerns and resolutions

Both checked against the code and valid.

| Concern | Verified | Resolution |
|---|---|---|
| Evidence budget (medium) | Valid: `_validate_context` (`sitrep_todo.py:1186`) measures the whole entry, `"\n".join(entry.body_lines(1))` in UTF-8, against `MAX_CONTEXT_BYTES` 2000. A 400-character background (`MAX_BACKGROUND` counts characters) can be 1200 bytes, so no pointer count is safe. | Drop the 16-pointer cap. Before the question, each item's exact context body is measured in bytes, as the writer does (lines joined by newlines, no final one; pointer lengths are known in advance: `sources/<16 hex>.txt#L1-L<k>`, `k` = the range's line count, `1` for a segment). New example `context-bytes` (the same body as `focus-item`, counted in the writer's spelling — see round 3). Over 2000: shorten the background first; ranges that still do not fit are **named in the question as not attached** (capture order kept for the ones that fit), so the approved batch is exactly what is written. Test (in g1i): with a 400-character CJK background, the example's byte count matches the writer: the largest fitting set is accepted, one more pointer is refused with `context entry is N bytes`, and N equals the example's count. |
| Completed review with unreadable findings (medium) | Valid: `show` prints `REVIEWED:` and `NOTED:` independently; the done path (5(e) + 6) never reads findings, and a directory at the findings path gives `REVIEWED:done` + `NOTED:unreadable`. | Step 1 order: `REVIEWED:done` first → the done path as today; a `NOTED:unreadable` beside it is reported in step 6 ("the saved findings cannot be read; left as they are") and nothing rewrites them. `NOTED:unreadable` stops only an unfinished review (`REVIEWED:no` / `stale`). Test in g2d (the direction-resume flow): after `complete`, a directory is put at R2's `.findings`; `show` reads both lines; `route_step1` (a helper mirroring step 1's order) gives `done_path`; the done path's `situation` write still clears the text; the directory is untouched. Control: a `REVIEWED:no` record with the same directory routes to `stop`. |

## Plan review round 3 (2026-12-16) — concern and resolution

| Concern | Verified | Resolution |
|---|---|---|
| `context-bytes` measures the wrong spelling (medium) | Valid: the writer measures `"\n".join(entry.body_lines(1))` (`sitrep_todo.py:1186`), and `direction_key(1)` is `LEGACY_DIRECTION_KEY = "theme"` (line 177/180), 4 bytes shorter than the `direction` key the input carries, so a raw `wc -c` overcounts by 4. `--check-only` is internal to `lib/sitrep_todo.py` (`aitask_sitrep_todo.sh` `precheck`, line 432); no public verb exposes it, and a direct `lib/` call is not on any permission allowlist. | Measure the canonical representation directly: the `context-bytes` example rewrites the key the way the writer measures it before counting — `printf '%s' "$(sed 's/^- direction: /- theme: /' <<'SITREP_CTX' … SITREP_CTX)" \| wc -c` (`$( )` drops the final newline, as the writer's join has none; portable, no `sed` end-of-file newline question). The body is the canonical writer input (single spaces in `origin`, `related` spelled `c<N>, c<M>`, no empty `related:` line), so its bytes equal `body_lines(1)`'s. Test (g1i) on **both sides of the real limit**: pad the CJK background with ASCII until `context-bytes` reads exactly 2000 → `focus-item` accepted; one more byte (2001) → refused (exit 2) with `context entry is 2001 bytes`; and a third body's refusal N equals its `context-bytes` count. Round 4: the fixture keeps the background ≤ 400 characters on both sides (16 pointer lines + a mixed CJK/ASCII background with headroom; both lengths asserted), since `MAX_BACKGROUND` is checked first. |

## Design (unchanged; full wire in `lib/sitrep_focus.py`)

- `<capture.txt>.findings`: analysed-through cursor + findings (range + text),
  append-only, numbered 1..count, bound to digest + instance; `through=eof`
  closes it. Its cursor is **not** the ledger's (ledger = delivered): resume at
  the findings' `through`; at most the un-noted chunk is read again.
- `note <id> … --after <L<n>:<off>|none> --through <L<n>:<off>|eof>
  [--findings-file -]` → `FOCUS_NOTED:<id>|through=<T>|added=<k>|count=<n>`;
  refusals `busy_review`, `stale_cursor|noted=<P>`, `not_after`,
  `not_served|through=<T>|served=<S>`, `bad_finding|<line>|<why>`,
  `findings_full|…`; `FOCUS_FAILED findings_unwritable|findings_unreadable`.
- `notes <id> …` → `[FINDINGS_DISCARDED:<id>|<why>]` then
  `FINDINGS:<id>|through=…|count=…|bytes=…|remaining=<bytes>|state=<open|closed>`.
- `notes <id> … --from <k> [--max-findings N]` → `FINDINGS_PAGE:<id>|from=<k>|of=<n>`,
  `FINDING:<k>|<range>|<text>`…, `FINDINGS_END:<id>|rows=<r>|next=<k+r>` or `|eof`.
- `locate <id> … --pointer sources/<hex>.txt#L<a>[-L<b>]` →
  `FOCUS_LOCATED:<id>|<ptr>|found=<n|9+>|first=<range>` or `found=0`; refusals
  `pointer_unreadable|<ptr>`, `empty_passage`.
- Limits: ≤ 2000 findings, ≤ 131072 row bytes; page ≤ row budget (default 100,
  1..500) and ≤ 24576 row bytes.
- **Page walk (= `walk_page` in `tests/test_sitrep_focus.py:1421`)**: header
  `FINDINGS_PAGE:<id>|from=<cursor>|of=<of>`; footer present; rows numbered
  `FINDING:<cursor>`, `<cursor+1>`, … ; `rows=` equals rows seen; `next=` equals
  cursor+rows, or `eof` with cursor+rows = of+1; every page of one pass has the
  same `of`.

## Implementation steps

### 1. `.claude/skills/aitask-sitrep/SKILL.md.j2` — `>a` (lines 348–676) and "Writing"

- **"Writing (load-bearing rules)"** (line ~158): the `>a` write verbs become
  `harvest`, `retain`, `note` and `complete`; add that `notes` and `locate` are
  read-only.
- **Intro paragraph**: "a full read of its capture" → "a full read of its
  capture, with each part's findings saved as it goes".
- **Step 1**: report `NOTED` with the other show lines. Order of the routing
  bullets: `REVIEWED:done` first (the done path, unchanged; a `NOTED:unreadable`
  beside it is only reported in step 6 — the saved findings cannot be read and
  are left as they are); then `REVIEWED:stale` / `no` with `NOTED:unreadable` →
  stop and report (the saved findings may be intact; never start over with
  `--after none`); then `CAPTURE:…|missing`. The STALE rule
  paragraph gains one pointer: a `FOCUS_REFUSED:` after a delivered chunk, or
  from `note`, is handled by step 4's refusal table (its own reasons first; any
  other reason means the record moved: drop the chunk, restart from step 1).
  Add the **session break rule** here (it governs every later step): when the
  context no longer holds the bound ID/INSTANCE/DIGEST, the current chunk, or
  the proposals folded so far — a compacted or resumed session — restart at
  step 1; step 4 resumes at the stored cursor, step 5 starts again at finding 1;
  the approval is asked only by a session that folded every page itself.
- **Step 4 (read)** — restructured, keeping `focus-read` and the span walk text:
  - First `focus notes` (new example `focus-notes`):
    `FINDINGS_DISCARDED` → say the saved list was for other bytes and start with
    `--after none` from cursor `1`; `through=none` → fresh read from `1`;
    `through=L<n>:<off>` → a resumed review: say so, cursor = that value;
    `through=eof` → nothing left to read, go to step 5. `findings_unreadable` →
    stop and report (as step 1).
  - **Long capture**: replace the 256 KiB bullet. Ask only when `remaining=` is
    above 524288 (512 KiB), once, before the next read: "Read the remaining N KiB
    (about K reads)?" (N = remaining/1024 rounded up, K = N/24 rounded up) —
    "Read it all" / "Not now". "Not now": step 6 reports the review as not done;
    what is noted stays for the next `>a`.
  - **Note every chunk before the next read**, after it passed the span walk and
    the ledger check: `focus-note` (findings on stdin, quoted heredoc
    `SITREP_FINDINGS`, `<FINDINGS>` placeholder) or `focus-note-none` when the
    chunk had none. `--after` = the previous `through` (`none` for the first),
    `--through` = the chunk's `next=L<n>:<off>` or `eof`.
  - **What a finding is** (replaces the "running list" bullet; the look-for list
    and the bannerless-capture sentence stay): one line `<range> <text>`, range
    `L<a>-L<b>` or `L<n>@<s>-<e>` (byte offsets from the segment lines), text one
    plain line ≤ 500 bytes, no control characters; it names something that may
    need an item, never a summary of the chunk.
  - **Save a finding with the chunk it was seen in — never later.** The note
    advances the resume point past the chunk, so a finding left for a later note
    is lost by a break. Its range ends at or before the chunk's end: inside the
    line the chunk ends in, give the served segment `L<n>@<s>-<e>` (take `s` and
    `e` from that line's segment bounds); a finding that runs from whole lines
    into that line is two findings, the whole lines `L<a>-L<n-1>` and the
    segment, each with the text. When the next chunk serves more of it, that
    chunk's note may add its own part.
  - **Refusal table — `focus read` after a chunk and `focus note`** (keyed on the
    first token after `FOCUS_REFUSED:`; the specific reasons take precedence):
    | reason | response |
    |---|---|
    | `stale_cursor\|noted=<P>` | another session noted: re-run `focus notes`, continue from its `through` |
    | `bad_finding\|<k>\|<why>` | fix input line `<k>` and resend the same note; `beyond_through` → narrow the range to what was served (never drop or defer the finding) |
    | `not_served\|…` | the bounded repair below |
    | `busy_review:<id>`, `findings_full\|…` | stop before any proposal: not done; what was noted stays |
    | `not_after\|…` | stop: not done (the skill only sends the chunk's own `next=`, so this is a mistake or another writer); report it |
    | any other reason (`live:`, `in_flight:`, `capture_missing:`, `not_found`, …) | the record moved or changed state: discard the chunk (nothing was credited or noted), restart from step 1, which reports it |
    `FOCUS_STALE` (exit 3) → the STALE rule. `FOCUS_FAILED:<id>|findings_unwritable:`
    twice at one cursor, or `findings_unreadable:` → stop before any proposal
    (never start over with `--after none` after `findings_unreadable`).
  - **`not_served|through=<T>|served=<S>` — repair, bounded**: `<S>` at or after
    `--after` → the chunk just read was not credited: read it once more, then
    note. `<S>` before it → read from `<S>` forward, noting nothing, until a
    chunk's `next=` reaches the `--after` cursor (or eof); then send the same
    note. The same `<S>` again → stop: coverage cannot be recorded; report `<S>`,
    go to step 6. One repair pass, never a loop.
  - Exit-1 bullet: "no `CHUNK:` line and no `FOCUS_` line → read again"; "a
    `FOCUS_REFUSED:` line with no chunk → report it and stop"; after a chunk →
    the step-1 rule.
- **Step 5 (one batch)** — new opening bullets before "Check each finding":
  - **Fold the stored list, page by page.** `focus notes` must read
    `state=closed`, else back to step 4; bind `<COUNT>` to its `count=`. From
    finding 1, one page at a time (`focus-notes-page`, `<MAX_FINDINGS>` 100):
    walk the page with **`of=<COUNT>` expected on every page, the first
    included** (the walk rule above, with `of` fixed by the metadata, not by the
    first page). An `of=` other than `<COUNT>` → the list changed since the
    metadata read: re-read the metadata once and restart the fold from finding
    1; a second mismatch, or a list no longer `state=closed` → stop, not done.
    A failed walk otherwise, or a truncation notice → the SAME `--from` with half
    the row budget (100, 50, … 1); a failure at 1 row → stop, the review is not
    done, no approval from an incomplete list. Fold each finding into the
    proposals: same work as a proposal → add its range to that proposal; a
    later resolution or cancellation → drop the proposal; already tracked →
    "covered by c<M>"; new work → a new proposal with the finding's exact range;
    nothing to track → nothing. After a page is folded, only the proposals are
    needed.
  - **A proposal keeps every range it folded**, each exact: merge only ranges
    that overlap or touch, never across a gap. On write, one `focus-retain` per
    range (`L<a>-L<b>` → `--lines <a>-<b>`; `L<n>@<s>-<e>` → `--lines
    <n>@<s>-<e>`), and the item carries one `  - capture: <POINTER>` line per
    range, in capture order (the `focus-item`, `push` and `trail-watch` examples
    show one; repeat the line). The question shows every range.
  - **Context budget, checked before the question.** The writer refuses a
    context entry over 2000 bytes, measured in UTF-8 over the whole entry
    (background, origin, direction, sources, related). For each item, fill its
    context body exactly as it will be sent — each pointer spelled
    `sources/<16 hex>.txt#L1-L<k>` (`k` = the range's line count, `1` for a
    segment; the hex is always 16 characters; `related` spelled `c<N>, c<M>`;
    an empty `related:` line left out) — and measure it with the new
    `context-bytes` example, which counts it as the writer does (lines joined by
    newlines, no final one, the direction key in its stored spelling `theme`):
    `printf '%s' "$(sed 's/^- direction: /- theme: /' <<'SITREP_CTX' …
    SITREP_CTX)" | wc -c`. Over
    2000: shorten the background first; ranges that still do not fit are named
    in the question as "not attached (context limit)", keeping capture order for
    the ones that fit — so the approved batch is exactly what (b) writes.
  - **Stated limit**: a break during this step redoes the fold from finding 1
    (the proposals live only in the session; no capture read); a review whose
    findings hit `findings_full` stops as not done.
  - 5(b) identity check: "its `capture:` passage reads as lines of THIS capture
    (read its `sources/` lines and find them in what step 4 read)" → "`focus
    locate` reports `found=` 1 or more for **every** `capture:` pointer it
    carries" (new example `focus-locate`); any `found=0` → another capture's
    text, the item stays distinct; `pointer_unreadable` → not a match.
- **Step 6**: on the done path, a `NOTED:unreadable` from step 1 is reported as
  "the saved findings cannot be read; left as they are" (no effect on the
  verdict). Fact 2 adds "the findings list had a write problem" /
  "`not_served` repeated" to the not-done reasons; when not done, name the
  number of findings kept and the resume point (`focus notes` `through=`).
  Retained passages: "When this run read the whole capture (step 4), check …
  against what you read" → "When this run reached step 5 from a closed list
  (read now or resumed) with `COVERAGE` full, check each `capture:` pointer of
  each candidate with `focus locate`: list the candidate with the pointers that
  report `found=` ≥ 1; a pointer with `found=0` is another capture's text and is
  left out; `pointer_unreadable` → unverified (the inventory is then
  incomplete)". Inventory completeness: "read the whole
  capture" → "reached step 5 from a closed findings list with full coverage".
  Early exits listed gain "a findings-list stop".
- New example blocks (bound args like the others):
  `focus-notes` (`focus notes <ID> --instance <INSTANCE> --digest <DIGEST>`),
  `focus-notes-page` (`… --from <FROM> --max-findings <MAX_FINDINGS>`),
  `focus-note` (`… --after <AFTER> --through <THROUGH> --findings-file - <<'SITREP_FINDINGS'` / `<FINDINGS>` / `SITREP_FINDINGS`),
  `focus-note-none` (`… --after <AFTER> --through <THROUGH>`),
  `focus-locate` (`… --pointer <POINTER>`),
  `context-bytes` (the `focus-item` context body in a quoted heredoc, same
  placeholders, through `sed 's/^- direction: /- theme: /'` inside `$( )`, then
  `printf '%s' … | wc -c`; read-only, names no helper).
- Keep step numbering 1–6 and every existing example name. Wording advisory; no
  promise beyond what the helper checks.

### 2. `tests/test_sitrep_skill_contract.sh` — section g

- **Call log shim**: `example()` takes its scripts dir from
  `${EX_SCRIPTS:-$SCRIPTS}`. A `$TMP/shim/` holds one exec wrapper per
  `$SCRIPTS/aitask_*.sh` (`exec "$SCRIPTS/<name>" "$@"`, so each helper still
  finds its own `lib/`); the `aitask_sitrep.sh` wrapper first appends `$*` to
  `$TMP/calls.log`. Helpers `log_mark` (line count) and
  `reads_since <mark>` (the `focus read` lines' `--from` values after it).
- **Helpers**: `findings_of <chunk>` (lines matching `TODO:|QUESTION:|deploy
  must|support must` → `L<k>-L<k> <trimmed text>`, only lines strictly before the
  chunk's next line); `note_chunk <after> <through> <chunk>` (runs `focus-note` or
  `focus-note-none`); `read_noted <from> <after>` (read + span walk + note per
  chunk to eof, using `read_all`'s halving; sets `NOTE_STOP`); `page_walk
  <cursor> <of>` (python, a line-for-line port of `walk_page`; prints OK or
  BAD:<why>); `fold_all <budget>` (pages from 1 with halving to 1, PAGE_STOP).
- **g1h** durable findings: fresh record of `$CAP` (agent-pick-71). Notes metadata
  reads `through=none|count=0|…|state=open`. Two chunks read and noted
  (findings A at L120). Break: unset every `SX_*` but `SX_ID`; redo step 1
  (`focus-show-id`, `bind_rec`); `focus-notes` gives `through=` = chunk 2's next.
  Continue to eof with a note per chunk; final `state=closed`, `count=4`,
  `COVERAGE:900/900`. Log: no `focus read` after the break whose cursor is before
  the resume cursor; each chunk cursor read exactly once overall.
  Variant (delivery-then-break): read chunk k, do not note, break → resume cursor
  is chunk k's start, and that one cursor is the only one read twice.
  Refusal table rows: resending a note with the old `--after` →
  `FOCUS_REFUSED:stale_cursor|noted=<P>` (exit 1, count unchanged), and
  `focus-notes` gives `<P>` to continue from; a `--through` before `--after` →
  `FOCUS_REFUSED:not_after|…`. A `classify_refusal` helper mirroring the table
  maps both to their own rows, and `FOCUS_REFUSED:live:<id>` /
  `capture_missing:<id>` to "restart from step 1".
- **g1i** paged reconciliation with a break: `focus-notes-page` with
  `SX_MAX_FINDINGS=2` → page 1 rows 1–2 `next=3`; break; restart at step 1, fold
  from finding 1 to eof (2 pages + walk). Zero `focus read` from the break on.
  Proposals' ranges = the findings' ranges: `focus-retain` with `SX_RANGE` from
  each finding keeps exactly those capture lines. **Two-range proposal across
  pages**: findings 1 (L120, "deploy the new index") and 3 (L300, "the deploy
  must go out tonight") sit on different pages and fold into one proposal; each
  range is retained on its own (two pointers, each passage exactly its capture
  line — no L120–L300 span), and `focus-item` (its capture line repeated) lands
  one item whose context carries both `capture:` lines in capture order; each
  locates `found=1`. **Context budget**: the fixture leaves character headroom,
  because `MAX_BACKGROUND` (400 characters) is checked before the byte limit:
  16 real retained pointer lines, a direction line, and a mixed background
  (a CJK run, so multi-byte characters are counted, plus ASCII) sized so that
  ASCII padding reaches exactly 2000 `context-bytes` with the background still
  ≤ 400 characters (asserted, e.g. ~372): `focus-item` accepts it; one ASCII
  character more (2001 bytes, still ≤ 400 characters, asserted): refused
  (exit 2) with `context entry is 2001 bytes`, not the background-length
  message; a body with a few more pointers: refused with `context entry is N
  bytes` where N equals its `context-bytes` count. Control: the raw `wc -c` of
  the 2000 body (no key rewrite) reads 2004 — the overcount the rewrite removes.
  No `complete` yet.
- **g1i2** resumed attempt after an item landed but before `complete`: break,
  step 1, `notes` reads closed, fold again; identity check: both of the landed
  item's pointers via `focus-locate` → `found=1`, reused (item count unchanged); a
  same-titled item of another capture (as in g2b) → `found=0`, stays distinct.
  Then `focus-complete` with the reused id → `written`. Log: no `focus read`.
  g2b's two passage assertions, g1d's and g2g's `grep -qF … "$CAP"` checks move to
  `focus-locate` (`found=` ≥ 1 / `found=0`), each with the record bound.
- **g1i3** an earlier coverage gap after its findings were saved: fresh record;
  read + note chunks 1–3; rewrite the ledger (`<capture.txt>.reviewing`) so its
  `L1-L<k>` entry is split around chunk 2's lines; read chunk 4, note →
  `not_served|…|served=<S>` with `<S>` inside chunk 2. Repair: read from `<S>`
  without notes until `next=` reaches the `--after` cursor; same note →
  `FOCUS_NOTED`. Log: exactly those repair reads between the refusal and the
  accepted note. Also: `not_served` naming the same `<S>` twice would stop (the
  helper is not re-run blind: assert the second refusal shape by re-splitting).
- **g1j** `page_walk`: a real page from `focus-notes-page` (`SX_MAX_FINDINGS=4`)
  passes; a middle row removed → BAD:numbering; footer removed (clipped tail) →
  BAD:footer; header removed → BAD:header; the same `--from` with half the row
  budget passes. `FORCE_PAGE_CLIP=1 fold_all 4` → budgets `4 2 1`, PAGE_STOP=floor,
  and `show` still `REVIEWED:no`. **First-page count**: on a fresh closed list
  (`count=1`), take the metadata, then empty the `.findings` file; `--from 1`
  returns a well-formed `of=0|rows=0|eof` page with no discard line, which
  `page_walk 1 <COUNT=1>` rejects (BAD:header); the metadata re-read reports
  `FINDINGS_DISCARDED:<id>|unreadable` and `state=open`, so `fold_all` stops
  (PAGE_STOP=changed) and no `complete` is run (`REVIEWED:no`). Control: the
  same page walked against its own `of=` (the old rule) passes — the hole.
- **g1k** STALE capture: fresh record, two chunks noted; rewrite `capture.txt`
  (300 new lines); re-bind; `focus-notes` → `FINDINGS_DISCARDED:<id>|digest`,
  `through=none|count=0`; harvest; read the **first chunk** of the new capture;
  then `focus-note --after none --through <its next>` → `FOCUS_WARN:<id>|findings_discarded:digest`
  and `FOCUS_NOTED:…|count=<new>`; the page holds only the new findings (none of
  the old texts). Continue read + note to eof (`state=closed`); delete the
  ledger's `L…` line → `focus-complete` refuses `not_fully_read`.
- **g1l** split-line finding, then a break: a capture whose line 2 is
  `TODO: deploy release` padded to ~700 bytes (line 1 short). Read at 256 bytes:
  chunk 1 ends inside L2 (`next=L2:<off>`). The skill's rule: note
  `L2@0-<off> TODO: deploy release` with chunk 1 → `FOCUS_NOTED`. Break; resume
  from `through=L2:<off>`; read + note the rest to eof; the fold's page holds
  that finding (`L2@0-<off>`, text with `TODO:`), and `focus-retain` with
  `2@0-<off>` keeps the bytes starting `TODO: deploy release`. **Pre-fix
  control** (a second record of the same capture): the old "note it with the
  next chunk" path — an empty note to `L2:<off>`, break, resume — reads no
  `TODO:` in any later chunk and closes the list with `count=0`, so the finding
  is gone.
- **g2d** (existing direction-resume flow) gains the combined state: after its
  `complete`, `mkdir "<capture.txt>.findings"` for R2; `show` reads
  `REVIEWED:done|…` and `NOTED:unreadable`; `route_step1` (helper mirroring
  step 1's order: done → `done_path`; no/stale + `NOTED:unreadable` → `stop`;
  missing → `step6`; else `read`) gives `done_path`; the existing done-path
  `situation` write still clears the text; the directory is still there.
  Control: a fresh `REVIEWED:no` record with the same directory routes to `stop`.
- Header comment list (lines 48–56) gains g1h–g1l; section m: a removed
  `focus-note` example → `NO_EXAMPLE:focus-note`.

### 3. Goldens

Regenerate `tests/golden/skills/aitask-sitrep/SKILL-{default,fast,remote}-claude.md`
with the loop in `aidocs/framework/skill_authoring_conventions.md` ("Regenerate
command"); review the diff: `>a` + "Writing" text only.

### 4. Docs (current-state prose only)

- `website/content/docs/skills/aitask-sitrep.md` "Reviewing one frozen agent":
  step 4 — findings are saved as each part is read; an interrupted review resumes
  where it stopped; it asks only when more than 512 KiB is left to read. Step 5 —
  the saved findings are worked through in parts and end in one confirmation.
  Closing paragraph — a review that was not recorded continues from the saved
  findings instead of starting over. Capability table row unchanged.
- `website/content/docs/workflows/sitrep.md` step 2: "Not now … the next `>a`
  reads the output again" → the next `>a` works through the saved findings again
  without reading the output again.
- `aidocs/framework/sitrep.md` "The skill side" bullet: note per chunk before the
  next read, resume from `notes` `through=`, the bounded `not_served` repair, the
  paged fold and its walk/halving (every page's `of=` bound to the metadata
  `count=`), a finding saved with the chunk it was seen in (split-line findings
  as segments), the refusal precedence, multi-range items, the session break rule, `locate` for passage
  checks, the stated limit; the 512 KiB decision with the measurements (62
  captures: median 208 KiB, p75 392, p90 637, max 1.26 MB / 12,484 lines; 40% >
  256 KiB, 18% > 512 KiB); the trim decision (≈22%; would change the reversible
  display contract and the span-walk grammar); the call-log evidence in section g.
- Then `cd website && python3 check_links.py --build`.

### Post-phase (risk mitigations)
1. [real_capture_smoke] Last step of t2520_2. Against scratch copies of the real
   frozen captures (copied under `$TMPDIR` into scratch records built with the
   sessions CLI under a scratch `HOME` / `AITASKS_FROZEN_DIR` — never the real
   store or registry), a throwaway driver (scratchpad, not committed): `read` at
   24576 bytes + `note` per chunk to eof with a synthetic finding per chunk, one
   break/resume at a random chunk, then every findings page walked. Expect no
   `not_served` / `FOCUS_RANGE`, full coverage, resume cursor == the last noted
   `through`, every page passing the walk. Counts and timings go in Final
   Implementation Notes.

## Verification

- `bash tests/test_sitrep_skill_contract.sh` passes, including g1h, g1i (with
  the two-range proposal), g1i2, g1i3, g1j (with the first-page count case and
  its control), g1k, g1l (with its pre-fix control) and the removed-`focus-note`
  mutant; every existing flow passes.
- The call log proves the "no re-read" claims (g1h, g1i, g1i2, g1i3).
- `bash tests/test_skill_render_aitask_sitrep.sh` and
  `./.aitask-scripts/aitask_skill_verify.sh` pass; goldens diff is `>a`/Writing
  text only.
- `python3 tests/test_sitrep_focus.py` still passes (no helper change).
- `shellcheck` is not run on tests by convention; `bash -n` on the test file.
- In `website/`: `python3 check_links.py --build` passes.
- The real-capture smoke (post-phase) results recorded.
- Live checks belong to sibling t2520_3 (forced compaction during the read and
  during reconciliation).

## Post-Implementation

Step 9 of the task workflow (cleanup, archival, merge) applies; the parent
t2520 archives with its last child (t2520_3).

## Risk

### Code-health risk: low
- A long, load-bearing skill section is rewritten in four steps and three goldens are regenerated · severity: low · → mitigation: none (the contract test runs every example block against the real helper; `aitask_skill_verify.sh` and the render test guard the template)

### Goal-achievement risk: medium
- The durability only helps if the agent really notes every chunk, walks every page, and after a compaction resumes from the metadata instead of memory — skill-text compliance cannot be enforced mechanically, and a real compaction cannot be reproduced in tests (they simulate it by dropping state) · severity: medium · → mitigation: sitrep_focus_live_compaction_check
- Served-prefix / segment-cursor math on real wide-line captures could refuse a legitimate `note` and stop a review · severity: low (residual — addressed by inline post-phase real_capture_smoke) · → mitigation: inline post-phase real_capture_smoke
- Reconciliation still lives in the session: a break there redoes it, and a review whose findings pass 128 KiB stops as not done · severity: medium · → mitigation: none (stated limit; owned by the follow-up task sitrep_focus_stored_draft_batch)
- Page-by-page folding can miss a late resolution of early work or keep duplicates · severity: low · → mitigation: none (owned by the follow-up tasks sitrep_focus_cross_chunk_reasoning and sitrep_focus_review_quality_benchmark)

Re-evaluated 2026-12-15 against the verified plan: the deltas (post-chunk
refusals, `findings_unreadable`, the `focus-note-none` form, one more doc page)
add no new risk and change no level. Re-evaluated again after review round 1:
the four rule changes (never defer a finding, `of=` bound to the metadata count,
the refusal table, multi-range items) and round 2's two (a measured context
budget before approval, `REVIEWED:done` before `NOTED:unreadable`) close
goal-achievement holes and each has a contract-test flow (g1l, g1j, the table's
rows in g1h/g1i3, g1i, g2d); they add
skill text the agent must follow, which is the existing compliance risk
(t2520_3). Levels unchanged.

### Planned mitigations
- timing: post-phase | name: real_capture_smoke | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: served-prefix / segment-cursor math on real captures | desc: read+note-to-eof, one break/resume and a full page walk over scratch copies of the 62 real frozen captures (last step of this task)
- timing: after | name: sitrep_focus_live_compaction_check | type: manual_verification | priority: medium | effort: medium | inline_risk: low | added_complexity: medium | addresses: agent compliance with note-per-chunk, paged folding and resume-after-compaction | desc: live >a on the largest real frozen agent with a forced compaction during the read and another during reconciliation; realised as the manual-verification sibling child created at split time | created: t2520_3

## Post-Review Changes

### Change Request 1 (2026-12-17 09:20)
- **Requested by user:** seven concerns from a review of the implementation, all verified and fixed.
- **Changes made:**
  1. (high) `through=eof` went to step 5 without coverage → step 4's **coverage gate** (`COVERAGE` `<n>/<n>` with n>0, or `0/0|eof`; one full re-read that notes nothing; still not full / repeated `ledger_unwritable` / 256-byte floor → stop before any proposal), re-checked in 5(a) before any write. Regression g1m (lost ledger → repaired; unwritable → stop, no item, `REVIEWED:no`; empty-capture `0/0` vs `0/0|eof`).
  2. (high) an item an interrupted attempt landed was folded as "covered" and left out of the marker → **recovered items** (origin names this agent, every pointer locates): no new proposal, revalidated in 5(b), listed in the question, added to `<ITEMS>` in 5(d).
  3. (medium) g1i2 rewritten: competing same-titled item persisted before the break, the attempt's ids unset, count taken before the attempt, candidates discovered from `read context` by origin and confirmed by `focus-locate`, `SX_ITEMS` derived from that, marker checked.
  4. (medium) touching ranges could merge past `retain`'s 65536 bytes → ranges never merge (duplicates/contained dropped); a finding's range lies inside one chunk, so it always retains; `too_large` is a failed write, never a narrowed range. Regression g1n (three 23000-byte lines: each retains, merged 1-3 is `too_large|…|65536`).
  5. (medium) step 6 with unreadable findings: count and cursor reported as unknown with the reason.
  6. (medium) GNU-only `sed -i` in g1k → the test's Python.
  7. (low) task ids removed from the new comments in both test files.
- **Files affected:** `.claude/skills/aitask-sitrep/SKILL.md.j2`, the three goldens, `tests/test_sitrep_skill_contract.sh` (402/402), `tests/test_skill_render_aitask_sitrep.sh` (303/303), `aidocs/framework/sitrep.md`.

### Change Request 2 (2026-12-17 09:45)
- **Requested by user:** six concerns, all verified and fixed (including the three marked follow-up).
- **Changes made:**
  1. (high) recovery accepted a pointerless item → recovery and the 5(b) identity check need at least one `capture:` pointer, every one found, at first and on revalidation. g1i2 gains a pointerless same-titled candidate, a direct assert on the check's result, and a control showing the old rule passes it.
  2. (medium) the one-chunk rule bounds size only → every `retain` refusal (`too_large`, `not_utf8`, `nul`, `empty_passage`) is a failed write; an approved range is never changed, and the next `>a` may propose an adjusted range in its question. Skill text and aidoc qualified. g1o: a NUL line reads and notes to eof, its approved range is refused `nul|L1`.
  3. (low) recovered ids are kept once in first-found order; `<ITEMS>` holds each id once. g1i2 maps findings 1 and 3 to the landed item, dedupes, and a control shows `complete --items c,c` exits 2 and records nothing.
  4. (low) aidoc no longer claims 5(a) prevents writes before a later ledger loss: it catches coverage already missing; a later loss surfaces at `complete` under the failed-write rules.
  5. (low) empty-file wording: the heredoc always sends a line, an empty line is a bad finding; a zero-byte file would be accepted (`added=0`).
  6. (low) the call-log shim is one wrapper for `aitask_sitrep.sh`, substituted by `example()` (`EX_SITREP`), not 166 wrappers.
- **Files affected:** `.claude/skills/aitask-sitrep/SKILL.md.j2`, the three goldens, `tests/test_sitrep_skill_contract.sh` (414/414), `tests/test_skill_render_aitask_sitrep.sh` (303/303), `aidocs/framework/sitrep.md`.

### Change Request 3 (2026-12-17 10:05)
- **Requested by user:** three low concerns, all verified and fixed.
- **Changes made:** g1i2's fold loop skips the empty last row (the `RANGE_OF: bad array subscript` diagnostic is gone; 414/414 with no stderr noise); the aidoc says the findings file sits beside the frozen capture (`<capture.txt>.findings`), that a late `not_fully_read` at `complete` is read-and-retry (only a failed write in 5(b)/(c) is terminal), and that the call log is one `aitask_sitrep.sh` wrapper substituted into the examples, with the test's own probes outside it.
- **Files affected:** `tests/test_sitrep_skill_contract.sh`, `aidocs/framework/sitrep.md`.

### Change Request 4 (2026-12-17 10:15)
- **Requested by user:** one low documentation concern, verified and fixed.
- **Changes made:** the aidoc's late-coverage passage no longer says only (b)/(c) failures are terminal: a `complete` that fails to write its marker (`marker_unwritable`) is terminal too, matching the skill's "A failed write in (b) to (d)".
- **Files affected:** `aidocs/framework/sitrep.md`.

## Final Implementation Notes
- **Actual work done:** `>a` (SKILL.md.j2 "Writing" + steps 1, 4, 5, 6) now saves each chunk's findings with `focus note` before the next read, resumes from `focus notes`' `through=`, folds the closed list page by page (every page's `of=` bound to the metadata `count=`, halving to a 1-row floor), keeps every finding range as its own pointer, measures each item's context with the writer's spelling before the question, and checks passages with `focus locate`. The long-read question moved to >512 KiB unread (`remaining=`). Review rounds added: a coverage gate before step 5 (closed list ≠ coverage; one notes-free re-read, then stop) re-checked in 5(a); recovered items (origin names this agent, ≥1 pointer, every pointer locates) carried into `complete --items` once each; every `retain` refusal is a failed write (never a changed approved range); unknown count/cursor reported when the findings list cannot be read. New example blocks: `focus-notes`, `focus-notes-page`, `focus-note`, `focus-note-none`, `focus-locate`, `context-bytes`. Contract test 279 → 414 assertions (new flows g1h–g1o, g1i2, g1i3; g2b/g1d/g2g passage checks via `focus-locate`; g2d unreadable-findings routing; `focus-note` mutant); render test 303 pins; three goldens regenerated; website skill + workflow pages and the aidoc updated.
- **Deviations from plan:** call log is one `aitask_sitrep.sh` wrapper substituted by `example()` (`EX_SITREP`) instead of a wrapper directory over all helpers (review round 2). Touching ranges are no longer merged (the plan allowed it): a merged range can exceed `retain`'s 65536 bytes. Coverage gate, recovered items, retain-refusal-as-failed-write and g1m/g1n/g1o were added in review, not planned.
- **Issues encountered:** a capture containing the literal text `FOCUS_` gave two false smoke problems (fixed by anchoring the check); bash command substitution hid `$OUT` from `located` inside g1i2's loop (called the example directly); a trailing blank row in `FOLD_ROWS` produced a `bad array subscript` diagnostic (guarded).
- **Key decisions:** finding ranges lie inside one chunk (a finding in the line a chunk ends in is saved as its served segment), so every range is within retain's size limit — size only, NUL/invalid UTF-8 still refuse; the coverage gate never runs twice; a recovered item is never rewritten.
- **Real-capture smoke (post-phase, scratch copies only):** 61 real captures at 24576 bytes: 766 chunks/notes, 1532 findings, 49 breaks with resume, 25 re-reads after delivery, 309 page walks, 16,814,692 bytes, 339.9 s, 0 problems (real lines ≤ 241 chars, so 0 segment findings). At 256 bytes on two captures: 358 chunks, 569 findings (65 segment findings), 88 pages, 2 breaks, 105.1 s, 0 problems.
- **Documentation review:** `website/content/docs/skills/aitask-sitrep.md` — level ok, prose ok, reader not-run (not-beginner), claims=ok (re-checked against the final skill text). `website/content/docs/workflows/sitrep.md` — level ok, prose ok, reader not-run (not-beginner), claims=ok. `aidocs/framework/sitrep.md` — level findings:1 (no `depth` field: aidocs pages carry no frontmatter; left as is), prose ok, reader not-run (untagged), claims=ok. No pages deleted or renamed.
- **Upstream defects identified:** None
- **Notes for sibling tasks:** t2520_3 (live compaction check) should exercise the coverage gate (lose the ledger after the list closes), a break between an item write and `complete` (recovered-item path; marker must list the id once), and a break mid-fold (the fold restarts at finding 1 with no `focus read`). The contract test's call log (`$TMP/calls.log`, `reads_since`) is the pattern for proving "nothing read again". `context-bytes` measures with `direction` rewritten to `theme`; a raw `wc -c` overcounts by 4.
