---
priority: high
risk_code_health: low
risk_goal_achievement: medium
effort: medium
depends: [t2520_1]
issue_type: enhancement
status: Done
labels: [sitrep]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
risk_mitigation_tasks: [t2520_3]
assigned_to: dario-e@beyond-eye.com
anchor: 2416
implemented_with: claudecode/opus5_5
created_at: 2026-12-14 15:42
updated_at: 2026-12-17 15:16
completed_at: 2026-12-17 15:16
---

## Context

Child 2 of 2 of t2520 (parent plan: `aiplans/p2520_sitrep_focus_long_capture_budget.md`).
Depends on `t2520_1`, which added the helper verbs `ait sitrep focus
note | notes | locate`, the `NOTED:` line of `focus show`, and the lock around
the coverage ledger.

The sitrep skill's `>a <agent>` reads a frozen agent's whole capture chunk by
chunk and today keeps its "running list of findings" only in the agent's
context (step 4 of `>a`). Measured on 62 real frozen captures: median 208 KiB,
40% over 256 KiB, largest 1.26 MB. A compaction partway loses every finding.

This child changes the **skill text** so that `>a`:

- stores each chunk's findings with `focus note` before the next read, and
  resumes a broken-off read from the stored cursor (`focus notes`);
- asks the long-read question only above **512 KiB of unread** output (it was
  256 KiB of the whole capture);
- builds its one batch from the stored list, page by page, checking every page;
- checks a candidate item's passage with `focus locate` instead of "what step 4
  read" (a resumed session has no transcript text);
- repairs a coverage gap once, and otherwise stops with a clear reason.

Decisions already taken with the user — do not reopen:
- The draft batch of proposals stays in the session. A break during
  reconciliation redoes reconciliation only (never the capture read). Storing
  the batch is the follow-up task `sitrep_focus_stored_draft_batch`.
- Trailing-padding trim is not done (it would change the reversible display
  contract and the span-walk grammar); it belongs to the follow-up task
  `sitrep_focus_transcript_compression`.
- One user approval for the whole batch, and exact evidence ranges, stay as
  they are.

## Key Files to Modify

- `.claude/skills/aitask-sitrep/SKILL.md.j2` — the `>a` capability (starts at
  the heading ``### `>a <agent>` — review one frozen agent before dropping it``,
  about line 348, through about line 676): step 1 (show lines), step 4 (read;
  the "A long capture" bullet near line 463 and the "Keep a running list of
  findings" bullet near line 467), step 5 (the batch; the identity rule near
  line 530 that says "find them in what step 4 read"), step 6 (verdict). Also
  the "Writing (load-bearing rules)" section's list of `>a` verbs (line ~149).
  New example blocks: `<!-- sitrep-example:focus-notes -->`,
  `focus-notes-page`, `focus-note`, `focus-locate`.
- `tests/test_sitrep_skill_contract.sh` — section g (focused review), its
  header comment list (lines ~48–56), and section m (mutants, line ~1248).
- `tests/golden/skills/aitask-sitrep/SKILL-{default,fast,remote}-claude.md` —
  regenerated.
- `website/content/docs/skills/aitask-sitrep.md` — "Reviewing one frozen agent".
- `aidocs/framework/sitrep.md` — "The skill side" (under "Focused review of one
  frozen agent").

## Reference Files for Patterns

- `aidocs/framework/sitrep.md` (read first — CLAUDE.md requires it for this
  skill), `aidocs/framework/skill_authoring_conventions.md` (goldens
  regeneration command; "Regenerate goldens after any `.md.j2` or closure
  edit"), `aidocs/framework/stub-skill-pattern.md`,
  `aidocs/framework/documentation_conventions.md` and
  `aitasks/metadata/doc_update_guide.md` (current-state prose only).
- `tests/test_sitrep_skill_contract.sh` helpers: `example` / `run_example`
  (extracts an example block and fills `<[A-Z_]+>` placeholders from `SX_*`
  environment variables; a placeholder left unfilled fails as
  `PLACEHOLDER_LEFT`, so every `<UPPER>` token in a new example needs its
  `SX_*` variable in the test), `focus_repo`,
  `mk_record`, `bind_rec`, `span_walk`, `read_all`, `mutant`. Existing flows to
  model on: g1 (multi-chunk read with a clipped-chunk retry), g2 (a rerun),
  g2b (item identity), g1g (an unwritable ledger), g1e (an empty capture).
- `.aitask-scripts/lib/sitrep_focus.py` header grammar — the authoritative wire
  after `t2520_1` (check it against the Design below; if they differ, the code
  and `t2520_1`'s Final Implementation Notes win, and any note in this task's
  inbox says why).
- Codex and OpenCode render this skill from the same template (their trees
  hold stubs only), so there are no port tasks.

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


## Implementation Plan

Skill-text points fixed here (beyond "How the skill uses it" above):

- Example blocks carry the bound arguments like the existing ones
  (`<ID>`, `--instance <INSTANCE> --digest <DIGEST>`). `focus-note` passes the
  findings on stdin (`--findings-file -` with a quoted heredoc); its cursor
  placeholders are `<AFTER>` and `<THROUGH>`. `focus-notes-page` uses `<FROM>`
  and `<MAX_FINDINGS>`. `focus-locate` uses `<POINTER>`.
- Keep the existing step numbering (1–6) and the existing example names; the
  contract test and the goldens key on them.
- A finding line is `<range> <text>`: `L<a>-L<b>` or `L<n>@<s>-<e>`, then one
  line of plain text (≤ 500 bytes, no control characters). Say what a finding
  is (something that may need an item) and what it is not (a chunk summary).
- The page walk the text states must be exactly the rule in the Design
  ("Every page is verifiable"); the contract test's `page_walk` helper mirrors
  it line for line.
- State the limit plainly in the skill: reconciliation is redone after a break;
  a review whose findings reach the cap (`findings_full`) stops as not done.
- Wording stays advisory (the skill's guardrail section); nothing in the new
  text may promise more than the helper checks.

Steps and tests (from the approved plan):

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


## Verification Steps

- `bash tests/test_sitrep_skill_contract.sh` (new flows g1h, g1i, g1i2, g1i3,
  g1j, g1k and the mutant pass; every existing flow still passes).
- `bash tests/test_skill_render_aitask_sitrep.sh`.
- `./.aitask-scripts/aitask_skill_verify.sh` (before committing the template).
- Goldens regenerated in the same commit; `git diff --stat tests/golden/skills/aitask-sitrep/`
  shows only the three `-claude.md` files and the diff is `>a` text only.
- `python3 tests/test_sitrep_focus.py` still passes (no helper change expected
  here).
- In `website/`: `python3 check_links.py --build`.
- The real-capture smoke (Post-phase above): scratch copies only, under
  `$TMPDIR`; never the real `~/.config/aitasks/frozen` registry or a real
  `.aitask-sitrep/` store. Record counts and timings in Final Implementation
  Notes.

## Notes for sibling tasks

A manual-verification sibling checks a live `>a` on the largest real frozen
agent with a forced compaction during the read and another during
reconciliation. Anything this task could not prove mechanically (agent
compliance with note-per-chunk and the session-break rule) is listed in Final
Implementation Notes for that check.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2520_1** id=2026-12-15T07:53:53Z.3fc5740562ba43c66872ea5c from=t2520_1 from_verified=yes at=2026-12-15T07:53:53Z base=0bbc37f440c5cb6c12849ea05389a8f12f42bed3 base_branch=main dirty=yes host=omg16
>
> | Wire changes agreed in t2520_1's plan review (2026-12-15), after this task's
> | text was written. No output line was renamed or removed. Advisory: check them
> | against t2520_1's archived plan before relying on them.
> | 
> | 1. `focus read` can now end FOCUS_STALE:<id>|<reason> (exit 3) or
> |    FOCUS_REFUSED:<reason> (exit 1) AFTER a delivered chunk. The capture moved
> |    while the chunk was being served: nothing was credited, and the chunk just
> |    printed belongs to a capture that is no longer bound. The skill text should
> |    say: discard that chunk and start again from `show`, the same as for a
> |    FOCUS_STALE before a chunk.
> | 2. `focus note` can end the same way before it writes anything (the binding is
> |    re-checked under the lock).
> | 3. `focus locate`: pointer_unreadable now also covers a retained file that is
> |    not a regular file (symlink, directory), whose bytes do not hash to its
> |    name, or a reversed range (#L5-L3). Same single refusal reason.
> | 4. The findings file now carries a row count and a checksum; a mismatch (for
> |    example a file cut at a row boundary) is reported as the existing
> |    `unreadable` discard. No new output line.

> **✉ note:t2520_1** id=2026-12-15T09:33:44Z.cf17a5070d351023b95c8bfe from=t2520_1 from_verified=yes at=2026-12-15T09:33:44Z base=a3730b4946c095049f53ed370747d20bbb9940c0 base_branch=main dirty=yes host=omg16
>
> | Second note from t2520_1 (code review, 2026-12-15). It adds to the first note;
> | nothing in that one changed. Advisory: check against t2520_1's archived plan.
> | 
> | 1. The findings file can now fail to be READ, separately from being discarded.
> |    `focus note` and `focus notes` then end
> |    FOCUS_FAILED:<id>|findings_unreadable:<err> (exit 1), and `focus show`
> |    prints NOTED:unreadable in place of NOTED:<count>|through=<...>.
> |    The stored findings may be intact, so the skill text should stop and report
> |    it. It should not start the review over with `note --after none`.
> | 2. The discard word `unreadable` (FINDINGS_DISCARDED / FOCUS_WARN
> |    findings_discarded) keeps its meaning: the contents were read and are
> |    malformed, so the next `note --after none` replaces them.
> | 3. A finding's text is also refused (text_control) when it contains U+2028 or
> |    U+2029.

> **✉ note:t2520_1** id=2026-12-15T10:32:38Z.8dfee1b9a86b668db5abf6df from=t2520_1 at=2026-12-15T10:32:37Z base=45c4c73721a9ff8cea27d06e9e5f9ff77b02c9f6 base_branch=main dirty=yes host=omg16
>
> | Coordination with t2544 (stale `complete` marker, and a crash on very long
> | numbers in `retain --lines` / `complete --items`). Advisory.
> | 
> | t2544 now depends on this task, so write the `>a` text against `complete` as
> | it is today. Nothing needs to anticipate t2544: if it adds a busy refusal to
> | `complete`, it also owns the skill line, the goldens and the contract test for
> | it. Keeping the handling of `complete`'s refusals in one place in the skill
> | text would make that change small.
> | 
> | t2520_3 (manual verification) now waits for t2544 as well.

> **👁 note:read** id=2026-12-15T10:51:51Z.bb38f54b13d24980abb0c643 by=t2520_2 at=2026-12-15T10:51:51Z mode=explicit ids=2026-12-15T07:53:53Z.3fc5740562ba43c66872ea5c,2026-12-15T09:33:44Z.cf17a5070d351023b95c8bfe,2026-12-15T10:32:38Z.8dfee1b9a86b668db5abf6df

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-17T08:29:42Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-17T09:10:19Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-17T13:15:16Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-17T13:16:13Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:ead9d9fb838023ce

> **✅ gate:risk_evaluated** run=2026-12-17T13:16:13Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2520_2/risk_evaluated_2026-12-17T13:16:13Z-risk_evaluated-a1.log`
