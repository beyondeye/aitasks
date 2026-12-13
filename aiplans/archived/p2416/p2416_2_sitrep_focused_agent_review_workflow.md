---
Task: t2416_2_sitrep_focused_agent_review_workflow.md
Parent Task: aitasks/t2416_sitrep_focused_frozen_agent_review.md
Sibling Tasks: aitasks/t2416/t2416_3_sitrep_tui_request_frozen_agent_review.md
Archived Sibling Plans: aiplans/archived/p2416/p2416_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-13 15:29
---

# t2416_2 — `>a <agent>`: focused review of one frozen agent in the sitrep skill

## Context

Parent t2416 wants one sitrep action that does every sitrep step for **one frozen
agent**, so everything worth keeping is in the list before the agent is dropped.
t2416_1 delivered the mechanical half, `ait sitrep focus show|read|retain|harvest|complete`
(grammar: header of `.aitask-scripts/lib/sitrep_focus.py`; the sibling's note
confirmed it). This child writes the skill half: the `>a <agent>` capability in
`.claude/skills/aitask-sitrep/SKILL.md.j2`, its docs, and the contract tests that
run its example blocks against the real helpers. t2416_3 adds the TUI key that
types `>a <record id>`.

## Plan review (2026-12-13): four findings, all verified and addressed
1. **Drop verdict** (high): certification ≠ nothing lost. The verdict reports
   three distinct facts plus a not-done warning (step 6); tested in g1b and the
   walkthrough.
2. **Item identity** (high): identity is the underlying work (ref / push /
   trail handle / the same action or decision); a passage or related link is
   only evidence; the retry key is the exact approved title (5(b)); tested in
   g2b.
3. **Completion order** (medium): the direction text is a resumable step with
   explicit outcomes, re-run on the done path (5(e)); tested in g2c and the
   walkthrough.
4. **Full-read coverage** (medium): 24 KiB chunks under the tool caps, advance
   only on a complete visible chunk, and on a clip retry the same cursor with
   half the bytes (step 4); g1 forces 4+ chunks, puts findings on both sides
   of a boundary, and exercises a clipped-chunk retry.

### Second round (all verified and addressed)
5. **Title short-circuit** (medium): a title only finds candidates. Reuse
   needs context confirmation (this agent's origin task, a passage found in this
   capture, the same work); the test is g2b, identical titles with distinct
   work.
6. **Direction resume** (medium): the affected set also comes from the
   receipt's `LINK` items (closures), so `items=none` cannot hide a direction.
   "Owed" uses the `>n` tier-4 state checks, not mere id presence; the test
   is g2d, a closure-only batch interrupted.
7. **Drop evidence** (medium): the capture kind is reported first
   (empty/missing); then verified raw copies (case hex = digest[:16], `INPUT
   ok`, `record=<ID>`) and passages, including those from earlier attempts.
   The loss statement is derived from that evidence, never from the badge;
   the test is g1d. If the harvest's raw case input turns out not to be the
   capture bytes, g1d records what does hold, and the rule names such a case
   "a copy of other bytes".
8. **Segmented reads** (medium): an exact span walk from `from=` to
   `next=L<n>:<off>` / eof, which accepts a valid mid-line end. A failure at
   the 256-byte minimum stops the review as incomplete; the test is g1c.

### Third round (verified and addressed)
9. **Empty-capture eof** (medium): the exact `from=L0:0|of=0` + `eof` shape is
   accepted as the whole read; the test is g1e, empty through to
   `REVIEWED:done`.
10. **Early-exit verdict** (medium): an inventory-completeness flag, a cheap
    origin-task scan on early exits, and "unverified, never lost" wording when
    the inventory is incomplete; the test is g1d's re-show, plus the
    walkthrough.

### Fourth round (verified and addressed)
11. **Verdict wording** (medium): the unconditional "unread parts are what a
    drop discards" sentence is removed. The evidence branches are the only
    loss wording; an unfinished review changes only the recommendation. The
    docs use the same branches. The walkthrough checks both an early exit with
    an incomplete inventory and an unfinished review with a verified raw copy.
    The render test pins that the old sentence is absent and "These three
    branches" is present.

## Verified premises (read during planning)

- The template is agent-invariant (only `{{ profile.name }}`). Codex and OpenCode
  render the same file through their stubs (`.agents/skills/aitask-sitrep/SKILL.md`,
  `.opencode/...`), so `>a` reaches all three agents with no port. The goldens are
  claude-only: `tests/golden/skills/aitask-sitrep/SKILL-{default,fast,remote}-claude.md`.
- `tests/test_sitrep_skill_contract.sh`:
  - (a) every `./.aitask-scripts/<helper>` the skill names must be on the allow-list;
    `aitask_sitrep.sh` already is. The skill must never name `aitask_sitrep_harvest.sh`;
    `focus harvest` goes through `aitask_sitrep.sh`, so that holds.
  - (b) `aitask_sitrep.sh focus` already passes, because the header holds
    `#   ait sitrep focus show|read|…`.
  - (r) **request parity**: the "Requests from the sitrep TUI" section may list
    only the codes in `AGENT_REQUESTS`. So `>a` is **not** added there in this
    child; t2416_3 adds the TUI request and the section line together.
  - (d) the advisory checks: a paragraph that names `git push` / `git commit`
    must say never.
- `tests/test_skill_render_aitask_sitrep.sh` Test 2s pins the shortcode headings and
  the load-bearing rule lines. The new heading and rules are added there.
- Evidence reads `>a` reuses:
  - `ait sitrep triage c<N>`: TRAIL_(UN)WATCHED / DERIVED / REVIEW_CASE /
    TRIAGE rev;
  - `case show/read`;
  - `aitask_sitrep_todo.sh read context` for the watch check `>n` step 1
    already does (a watch counts only if its own context carries `trail:`).
- The writer's `add` dedups only on refs (`EXISTS:`). Retain is content-addressed:
  the same range gives the same pointer, but a shifted range gives another one,
  and one passage can back several distinct findings. So a pointer, like a
  `related:` link, is **evidence, never an item's identity** (review finding 2).
- A capture with no recognizable wrap-up is certified by a `nothing_found`
  receipt that retains **nothing** (`lib/sitrep_harvest.py` around line 1531).
  So "the drop gate allows it" does not mean "nothing is lost": a drop deletes
  the only copy of whatever the review did not save (review finding 1).
- Claude Code's Bash tool truncates output past about 30k characters (other
  agents have similar caps). A 64 KiB chunk can arrive clipped while
  `CHUNK_END` survives, and the helper credits coverage at flush, not at what
  the agent saw (review finding 4).
- `focus complete` refuses until the receipt certifies these bytes and the
  ledger covers every line (`not_fully_read|missing=…`). The marker is never a
  certification, and the badge and drop gate ignore it.
- Drop routes: `h` → Drop in `ait monitor` / minimonitor, and `k` in the
  frozen-agent viewer (`website/content/docs/workflows/freeze-and-restore-agents.md`
  step 6). Restore and re-pick are the viewer's `R` / `P`.

## Implementation

### 1. Skill template `.claude/skills/aitask-sitrep/SKILL.md.j2`

Add a capability section `### \`>a <agent>\` — review one frozen agent before
dropping it` after `>t` (before `>w`). Its contents:

- **Argument**: a frozen record id, window name or task id (`t42`/`42`).
  Plain-word form: "review the frozen agent X". A missing argument → ask for one,
  write nothing.
- **Step 1 — Resolve and bind.**
  `./.aitask-scripts/aitask_sitrep.sh focus show <AGENT>` (example
  `focus-show`). Handle each line:
  - `FOCUS_REFUSED:ambiguous:<id>:<state>:<window>,…` → list the candidates and
    ask which one; then `focus show --id <ID>` (example `focus-show-id`).
  - Any other `FOCUS_REFUSED:` → say what it means (not_found, foreign, live,
    in_flight/leased "try again once the operation ends", sitrep_agent,
    capture_unreadable) and stop.
  - Bind `<ID>`, `<INSTANCE>` and `<DIGEST>` (the first field of `CAPTURE:`).
  - **Report the size up front**: lines, KiB, HARVEST, BADGE, LINK, COVERAGE and
    REVIEWED.
  - `REVIEWED:done|<at>|items=…` → the review of this exact capture is already
    recorded. Skip steps 2–4 and 5(a)–(d), run 5(e) (the direction step resumes
    there), then step 6.
  - `REVIEWED:stale|…` → a new capture since the last review; continue.
  - `CAPTURE:…|missing` → nothing to read. Go to step 6 and report it.
  - **The STALE rule, valid for every later focus call**: exit 3
    (`FOCUS_STALE:`) means the capture or instance moved. Stop, drop every
    proposal drafted from the old bytes, never run `complete`, and restart from
    step 1. Writes that already landed stay (each rests on a passage retained
    from the bytes it was read from).
- **Step 2 — Harvest (skipped when done).**
  `focus harvest <ID> --instance … --digest …` (example `focus-harvest`).
  - `already` / `nothing_to_harvest` → nothing ran.
  - `ran` / `ran|backfilled` → harvested now.
  - `FOCUS_REFUSED:busy:<id>` → another operation holds the record: stop, say
    try again later.
  - `FOCUS_FAILED:` → report and stop.
  - Then run `focus show --id <ID>` again. Harvest adds the LINK lines, and the
    binding must still match; a mismatch is the STALE rule.
- **Step 3 — Linked items (only this agent's).** For each `LINK:triage|c<N>|open`,
  run `./.aitask-scripts/aitask_sitrep.sh triage c<N>` and keep its facts
  (TASK/PLAN/COMMIT, TRAIL_*, DERIVED, rev). For each `LINK:review|c<N>|open`,
  that triage block's `REVIEW_CASE:<hex>`, then `case show <hex>` (the REASON
  ranges). Never touch another agent's triage item. Done or dismissed linked
  items are already handled: skip them.
- **Step 4 — Full read.** Read the whole capture as data:
  - Use `focus read <ID> --instance … --digest … --from <CURSOR> --max-lines 400 --max-bytes <BYTES>`
    (example `focus-read`). `<BYTES>` is 24576 by default. That stays below the
    tool-output caps the skill text names: a chunk must arrive whole. Start at
    `1`, and follow `CHUNK_END:…|next=L<n>:<off>` as the next `--from` until
    `|eof`.
  - **Advance only on a complete visible chunk: walk the exact span.** The
    position starts at the `CHUNK:` header's `from=L<a>:<o>`, which must equal
    the cursor. Each served line then moves it:
    - a whole line `L<k>` is valid only at position `k:0`, and moves it to
      `(k+1):0`;
    - a segment `L<k>@<s>-<e>/<len>` is valid only at position `k:s`, and moves
      it to `k:e`, or to `(k+1):0` when `e == len`.

    After the last served line, the position must equal `next=L<n>:<off>`
    exactly. That includes a chunk that ends mid-line (`next=L<n>:<off>`, with
    `off > 0`), which is valid. For `eof`, the position must equal
    `(total+1):0`. **An empty capture** (`CAPTURE:…|bytes=0|lines=0|empty`)
    has exactly one valid answer, whatever the cursor and budget:
    `CHUNK:<ID>|from=L0:0|of=0` then `CHUNK_END:<ID>|eof`, with no line between.
    Accept it as the whole read: it is the eof read `complete` requires. The
    batch is then empty, and the approval only records the review. Any other position, a missing header or `CHUNK_END`, or a
    truncation notice from the tool means the chunk was clipped. Read the SAME
    cursor again with half the bytes and keep the smaller budget. If the walk
    still fails at the 256-byte minimum, **stop**: the review is incomplete.
    Report the cursor, never run `complete`, and go to step 6. Coverage the
    helper credited for a clipped chunk is harmless: the agent re-reads it,
    and `complete` stays its own check.
  - Exit 1 on a read (a failed delivery) → read the same cursor again.
  - **Long-read confirmation**: when the capture is over 256 KiB, before the
    first read ask once, with `AskUserQuestion`, "Read all N lines (B KiB,
    about K reads)?" (K = KiB / 24), with options "Read it all" / "Not now".
    "Not now" → step 6 reports the review as not done.
  - While reading, keep a running list of findings, each with its capture range
    (`L<a>-L<b>`, or `L<n>@<s>-<e>` inside a long line). That way findings
    survive when earlier chunk text is no longer at hand.
  - Look for:
    - follow-ups mentioned but never created;
    - open decisions or questions left to the user;
    - commits not yet pushed;
    - manual steps, deploys, or someone to tell;
    - caveats and known breakage;
    - `art:trail-…` handles;
    - for a linked review case, what the harvest missed around its REASON
      ranges.

  A capture with no banner (frozen mid-work) is read the same way, and these
  findings are the whole yield.
- **Step 5 — One batch, one approval, then writes.**
  - **Check each finding against the current state** before proposing it:
    - re-read `list` and `read context`;
    - `git log` / `git branch -vv` / `git show --stat` (read-only) for a commit's
      push state;
    - `./.aitask-scripts/aitask_ls.sh -v --all-levels 9999`, or the task file,
      for a task.
  - **Item identity: the underlying work, never the passage.** An existing item
    covers a finding only when it names the same work:
    - a task finding → the same task ref (`t<N>`, `<project>#<N>`);
    - a push → the same `push:<branch>@<sha>` ref;
    - a trail → a watch whose own context carries that `trail:` handle;
    - anything else (an action, question or manual watch) → the same action or
      decision, judged from the existing item's title and background (read
      `context c<M>`).

    A shared `capture:` passage, a `related:` link or a `DERIVED:` line is
    **evidence** pointing at the candidates to compare, never proof of coverage
    on its own. Two findings in one passage (for example "deploy" and "notify
    support") are two items. When the same work is already tracked but the
    existing item misses a detail, list it in the batch as "covered by c<M>"
    with the difference stated, and propose nothing (`>a` never edits other
    items).
  - **Kinds**:
    - a missed follow-up that exists as a task → `--kind task --ref t<N>`;
    - one never created → an `action` "Create a follow-up task: …" (the
      skill never creates tasks);
    - a push with a known sha → an action with `--ref push:<branch>@<sha>`;
    - an open decision → a `question`;
    - an external wait → a `watch`.
  - **Trails**: a handle from a triage `TRAIL_UNWATCHED:` line, or one found
    in the read, gets ONE watch per handle across the batch. Check it is
    unwatched with `read context` (only a `kind=watch` item whose own context
    carries `trail: <handle>` counts) plus `list`. The watch is `related:` every
    linked triage item that names the handle (the existing trail-watch
    example). Name `TRAIL_WATCHED` handles, and propose nothing for them.
  - **Directions**: each new item takes a direction (reuse one from
    `directions`).
  - **Ask once**, with the batch inside the question text. Per proposed item:
    kind, group, direction, title and **source range**. Then each linked item
    to close with its rev and outcome, the review case outcome, the trail
    handles, the directions whose text will be rewritten, and the line "record
    the review of `<ID>` as done".
    - Question: "Write these N items, close M items and record the review of
      <ID> as done?"
    - Options: "Write all", "Let me adjust" (apply, rebuild, show the adjusted
      batch and ask again), "Not now" (write nothing, no marker; step 6 says the
      review is not recorded).
    - An empty batch still asks: "Nothing new found. Close M items and record
      the review as done?"
  - **Write order on "Write all"** (stop at the first refusal):
    - (a) `focus show --id <ID>` again. Its INSTANCE/digest must equal the bound
      ones, else apply the STALE rule. Re-read `list` and `read context`.
    - (b) Per item, **identity check first**, against the fresh `list` and
      `read context`:
      - ref items → the writer's own `EXISTS:c<M>` answer is the check;
      - a trail watch → a watch already carrying the handle;
      - any other item → **the title only finds candidates**: the existing
        open/unknown `derived=agent` items of the same kind with exactly the
        approved title. A candidate is reused only when its `context c<M>`
        confirms that it is this agent's same work:
        - its `origin` names this agent's task (or the same `pane` / `date`
          scope);
        - its `capture:` passage reads as lines of THIS capture (read the
          `sources/` lines and find them in the text read in step 4);
        - its background describes the same work and scope.

        A same-titled item from another agent or another release (say, a
        "Notify support" for a different deploy) is distinct work. The
        approved item is added beside it, and the batch summary names both.

      A confirmed match → reuse c<M> and write nothing. Otherwise `focus retain <ID> …
      --lines <range>` (example `focus-retain`) → pointer, then `add` (the
      full-read example `focus-item`, or the existing push/trail-watch
      examples) carrying `capture: <pointer>`. Retain refusals:
      - `too_large` → narrow the range, or use the segment form;
      - `not_utf8` / `nul` / `empty_passage` → adjust the range;
      - `store_not_ignored` → stop and name `ait setup`.
    - (c) Close each open linked triage item with the existing `close` example,
      `--outcome "triaged: <ids>"` or `"triaged: nothing to track"`. Close the
      pending review with the existing `case-review` example. `STALE:` → re-read
      and re-check, never retry blind.
    - (d) `focus complete <ID> … --items <ids written or reused | none>`
      (example `focus-complete`).
      - `not_fully_read|missing=…` → read those ranges, then retry.
      - `not_harvested` → back to step 2.
      - `unknown_item` → re-read `list`.
    - (e) **Direction text: a resumable step with its own outcome.** It runs
      here, and again on every later `>a` of this capture (the `REVIEWED:done`
      path, step 1).
      - **The affected set**, rebuilt from durable records only, so an
        interruption cannot lose it: the directions (from `context c<M>`) of
        every item in the marker's `items=`, plus every item in `show`'s
        `LINK:` lines (the receipt's links, which include the items this batch
        closed), plus `directions`' `DIRECTION_MEMBER:` lines for those ids.
        A closure-only batch (`items=none`) therefore still yields the
        directions of the items it closed.
      - **Which ones are owed text**: the `>n` tier-4 checks, applied to
        each direction in the set. These compare against the items' current
        states, not just the presence of their ids:
        - pending members but no text;
        - text that names an item `list` now shows done or dismissed;
        - text but no pending member;
        - a pending member of the set that the text does not name.

        Also, a record that reads `stale` or `unknown` with drift → name
        `>d <direction>`.
      - **The run**: `>w <direction>` for each owed direction, with its guard.
      - **The outcomes**, one per direction: `written`; `paused`, when `>w`'s
        summary check holds the write, quoting what differs and naming
        `>d <direction>`; `stale`, then re-read and retry once; or `failed`.

      A `paused` direction is an explicit, user-owned outcome. It is reported in
      the verdict and left to the user (`>d`), and the next `>a` raises it again
      while its text still misses the item. So nothing approved is ever
      silently skipped.
  - **Why `complete` precedes the direction step**: the marker records that the
    batch was decided and its items written. Running it last would make any
    `>w` pause or interruption re-read the whole capture on the next run. The
    direction step is idempotent and re-derived from the marker's items, so it
    resumes from the done path.
  - **Partial failure in (b)–(d)**: report what landed (ids, closed items,
    `REVIEW_NOT_CLOSED`) and what did not; never run `complete` after a failed
    write. A later `>a` (REVIEWED still `no`) re-reads, and the identity check
    in (b) finds the landed items. Closed links are skipped by step 3.
- **Step 6 — Verdict (always).** Run `focus show --id <ID>` and `list` again.
  Report:
  - **Three distinct facts, never merged:**
    1. **Drop-gate eligibility** from `HARVEST` / `BADGE`. `unharvested` /
       `unknown` means the drop gate harvests (or refuses) first. A certified
       state means the gate lets the drop through. This says only that the
       harvest ran over these bytes. **It never means nothing is lost**: a
       capture with no recognizable wrap-up is certified while retaining
       nothing.
    2. **Focused-review completion** from `REVIEWED`: `done` means the whole
       capture was read and its batch decided (with `at` and `items`); `no` /
       `stale` means not done, and why (declined, long read not confirmed,
       stopped by a failure or a STALE).
    3. **What survives a drop**, by its capture kind first:
       - `empty`: there was no text, so nothing can be lost.
       - `missing`: the capture is already gone; nothing is left to read or
         lose.
       - `present`: list the evidence that was **verified** to hold this
         agent's output:
         - **a raw copy**: a linked review case whose hex is the first 16 hex
           of `CAPTURE`'s digest, with `case show` printing `INPUT:…|ok` and an
           `ORIGIN:` with `record=<ID>`. That is the whole capture, kept in the
           store. A case from an earlier capture of this record is named as a
           copy of other bytes;
         - **retained passages**: those of the `LINK` items, of the marker's
           `items=`, and of any other item the step-5 identity scan confirmed
           as written from this capture (an earlier, interrupted attempt
           included), each with its id and pointer.
         - **Inventory completeness**: the list above is complete only when
           step 5's identity scan ran on this capture in this run. On any
           early exit (the long read declined, a STALE stop, a refused or
           failed harvest, a read stopped at the minimum budget, an
           ambiguity left unresolved), do a cheap candidate scan without
           reading the capture: in `read context`, the `derived=agent`
           items whose `origin` names this agent's task. List them as
           "possibly saved by an earlier attempt (unverified)", and mark the
           inventory **incomplete**.
  - **The loss statement is derived from 3, never from the badge.**
    - With a verified raw copy, a drop loses no text.
    - With a complete inventory and no raw copy, a drop deletes every part of
      the capture outside the listed passages.
    - With an incomplete inventory, name only the verified evidence. Say the
      rest is **unverified**: a drop may discard it, and only a finished `>a`
      can tell. Never call it lost or saved.
    - These three branches (for a `present` capture), together with the
      `empty` / `missing` kinds above, are the only loss wording. An unfinished review
      changes only the recommendation: when the branch is not "no text lost",
      recommend finishing `>a`, or keeping the agent, before a drop. It never
      adds a loss claim of its own, and it never contradicts a verified raw
      copy. Never call a certified harvest, `BADGE:nothing` or the absence of
      `LINK` lines evidence either way.
  - **What is still pending**: the linked items still open, this run's items,
    and the `paused` / `failed` directions of 5(e).
  - Name `h` → Drop in `ait monitor` / minimonitor and `k` in the frozen-agent
    viewer, and the viewer's `R` / `P` for restore and re-pick. Never drop,
    restore or re-pick anything yourself.

**Other template edits**
- **Writing rules**: add `./.aitask-scripts/aitask_sitrep.sh focus` `harvest`,
  `retain` and `complete` (for `>a` only) to the allowed verbs.
- **"Done in the sitrep TUI, not here"**: the `>a` focused harvest of one frozen
  agent is the second exception, beside `>ns`.
- **Guardrail**: never drop, restore, re-pick or close a frozen agent; name the
  keys.
- **Requests section**: unchanged (t2416_3).
- **New `sitrep-example` blocks**: `focus-show`, `focus-show-id`,
  `focus-harvest`, `focus-read`, `focus-retain`, `focus-item` (an action whose
  context carries `capture: <POINTER>`, `origin`, `direction`, optional
  `related`) and `focus-complete`.

### 2. Goldens
Regenerate `tests/golden/skills/aitask-sitrep/SKILL-{default,fast,remote}-claude.md`
with `skill_template.py` (the documented regenerate loop in
`aidocs/framework/skill_authoring_conventions.md`), in the same commit.

### 3. Tests
- `tests/test_skill_render_aitask_sitrep.sh` Test 2s:
  - add the heading `### \`>a <agent>\``;
  - add rule pins:
    - STALE restart;
    - "never run `complete`" after a failed write;
    - the three-facts verdict, including "never means nothing is lost";
    - the not-done drop warning;
    - REVIEWED:done skips to the direction step;
    - the span-walk rule with its same-cursor, half-bytes retry and the stop at
      the minimum budget;
    - the identity rule ("the underlying work, never the passage"; "the title
      only finds candidates");
    - "never from the badge" (the loss statement);
    - the affected set including the `LINK` closures, and the `paused`
      direction outcome;
    - the long-read question;
    - "Never drop, restore or re-pick".
- `tests/test_sitrep_skill_contract.sh`, a new section
  **g: one frozen agent, from the `>a` example blocks**. It works in a scratch
  repo; records are made with the sessions CLI (`upsert`, `freeze-begin`,
  `freeze-commit`), as in `tests/test_sitrep_focus.py::make_record`.
  - **g1 mid-work capture, no banner, several chunks.** About 900 lines,
    space-padded to about 120 bytes each (about 108 KB), with the example's
    default `<BYTES>` = 24576.
    - The read loop takes at least 4 chunks (asserted).
    - Finding A is at L120, the first chunk's range. Finding B is on the far
      side of the first boundary: the test reads chunk 1's `next=` line k and
      asserts B (at L250, chosen so k < 250 under these sizes) is absent from
      chunk 1 and present in chunk 2.
    - Every chunk is checked with the skill's "complete visible chunk" rule,
      implemented in the test as a helper: the `from=` equals the cursor, the
      served line numbers have no gap up to `next=`, and segments are
      contiguous.
    - **A clipped-chunk retry**: the test truncates chunk 2's output in the
      middle (keeping its `CHUNK_END`). The span-walk helper detects the
      mismatch. Reading the same cursor with half the bytes returns a chunk
      that passes.
  - **g1c segmented reads**: a capture whose line 2 is about 100 KB.
    - Every segment chunk, including one ending mid-line
      (`next=L2:<off>`, `off > 0`), passes the span walk.
    - A chunk whose middle segment line is removed fails it.
    - The same-cursor retry with half the bytes passes.
    - A chunk forged to end one unit short of its `next=` offset fails. So the
      boundary byte offset is checked, not just the line number.
    - The flow: `focus-show` → HARVEST uncertified, COVERAGE 0/900;
      `focus-harvest` → `ran`; `focus-complete` before reading → `not_fully_read`; the full
      loop; `focus-retain` L120-L122 → `focus-item` → `focus-complete`
      written; show REVIEWED:done items=c<N>. The retained source lines equal
      capture L120-L122.
  - **g1b the drop verdict's facts on a bannerless capture**: right after the
    harvest (before any read), and after a declined batch, `show` reads
    HARVEST `certified|linked`, BADGE `nothing` (the drop gate allows the drop)
    and REVIEWED `no`, while the store holds no item and no `sources/` file
    from this capture. This pins that "certified" and "evidence saved" are
    different facts. The render test pins the verdict sentence: certification
    never means nothing is lost.
  - **g2 second run, unchanged capture**: harvest → `already`, complete →
    `exists`; todo.md is byte-identical across the rerun.
  - **g2b item identity**:
    - Two same-kind findings in one passage ("deploy" and "notify support" on
      L300-L302): one retain gives one pointer, and two `focus-item` adds with
      different titles give TWO items carrying that same pointer (both kept).
      So a pointer is not an identity.
    - **A retry with shifted bounds**: retain L299-L302 gives a different
      pointer from L300-L302. The title candidate's context confirms the same
      work: its origin is this task, and its passage lines are found in this
      capture → reused, and the item count is unchanged.
    - **Identical titles, distinct work**: a pre-existing "Notify support"
      action from another task (another origin task, and a passage NOT found
      in this capture). The confirmation facts read false, so the approved
      item is added: two items with that title, distinct ids.
  - **g2c direction resume**: after the items and `focus-complete`, but before
    any `situation` write (an interruption between items and summaries), the
    facts 5(e) reads:
    - show `REVIEWED:done|…|items=c<N>`;
    - `context c<N>` names direction X;
    - `read todo` has no X text naming c<N> → the step is still owed.

    Then the `situation` example for X → its text names c<N>, and the check
    reports nothing owed. A `situation` with a stale `--expect-rev` → `STALE:`
    and no write (the explicit non-`written` outcome).
  - **g2d closure-only batch, interrupted**: on a `pick_complete_nofollowups.txt`
    record, the linked triage item c<T> is assigned to direction Y
    (`direction-assign`), and Y's text names c<T> as open. Then:
    - the batch writes no item;
    - the `close` example closes c<T>;
    - `focus-complete --items none`;
    - (interruption: no `situation` write).

    On the done path, the facts give:
    - the marker says `items=none`;
    - `show`'s `LINK:triage|c<T>|done` puts Y in the affected set (via
      `context c<T>` / `DIRECTION_MEMBER`);
    - `read todo`'s Y text names c<T>, which `list` shows done → owed.

    Then the `situation` example for Y clears it.
  - **g1d drop-verdict evidence**:
    - The `truncated_banner.txt` record has a linked review case. Its hex
      equals `CAPTURE`'s digest[:16], with `INPUT:…|ok` and `record=<ID>`: a
      verified raw copy.
    - On a bannerless record, a first `focus-retain` + `focus-item` succeeds,
      then the run stops before `complete`. On rerun, `show` has no `LINK`
      lines, yet the earlier item's passage is found in this capture: the
      evidence the verdict must list.
    - The same interrupted record, re-shown without any read (the early-exit
      path): the cheap scan (a `read context` item whose origin names the task)
      finds the earlier item, while `show` has no `LINK` and `REVIEWED:no`.
      That is the input of the "incomplete inventory, unverified" wording.
    - An `empty` capture and a `missing` capture both read `BADGE:nothing`,
      but report different `CAPTURE` kinds (the distinction the verdict uses
      before describing loss).
  - **g1e empty capture through to completion**: a zero-byte capture.
    - `focus-show` → `empty`, `HARVEST:not_needed`;
    - `focus-harvest` → `nothing_to_harvest`;
    - `focus-read --from 1` → exactly `CHUNK:<ID>|from=L0:0|of=0` and
      `CHUNK_END:<ID>|eof` (the span-walk helper accepts it as the empty
      shape);
    - `focus-complete --items none` → `written`;
    - show `REVIEWED:done`, `COVERAGE:0/0|eof`.
  - **g3 linked case plus wrap-up**: a frozen record of
    `fixtures/sitrep_harvest/truncated_banner.txt` → after harvest, a
    `LINK:review|c<N>|open` line. Then:
    - `triage c<N>` gives REVIEW_CASE;
    - `case-review` closes it;
    - show then reads LINK review closed;
    - BADGE is no longer `review_pending`.
    - Also a closed triage item (the `close` example on a
      `pick_complete_nofollowups.txt` record) → `LINK:triage|c<N>|done` and
      BADGE `triaged`.
  - **g4 repeated trail mentions**: a capture naming one `art:trail-…` handle
    several times, plus a linked triage item that names it. One trail-watch
    example related to the triage item → `triage c<N>` reports
    `TRAIL_WATCHED` for it, and the `read context` check finds exactly one
    watch carrying it.
  - **g5 declined batch**: no write calls; `complete` was never run, so show
    stays `REVIEWED:no` and the badge is unchanged. This pins that the marker
    comes only from the `complete` call.
  - **g6 changed capture**: rewrite the capture in place after binding →
    `focus-retain` / `focus-complete` exit 3, no pointer, no marker.
  - Extend the **m** mutants: removing the `>a` heading turns 2s red (the
    render test); `NO_EXAMPLE:focus-complete` when that block is removed.

### 4. Docs
- `website/content/docs/skills/aitask-sitrep.md`:
  - a Capabilities row `>a <agent>`;
  - "Done in the sitrep TUI": the `>a` exception;
  - "What it never does": drop, restore or re-pick a frozen agent.
- `website/content/docs/workflows/sitrep.md`: a new section "Review a frozen agent
  before dropping it", after step 7 / before "Work directions". It covers
  what to type, the evidence it reads, the one confirmation, what a rerun skips,
  the STALE restart and interrupted writes, and the verdict. Its three facts
  are drop-gate eligibility, review completion, and what survives. The docs
  give the same evidence branches as the skill, and no blanket warning:
  - a certified harvest is not evidence that text was saved;
  - a verified raw copy means a drop loses no text;
  - with a complete inventory, only the listed passages survive;
  - with an incomplete one, the rest is unverified.

  An unfinished review only changes the recommendation (finish `>a` first).
  Then `h` → Drop / `k`. An example: `>a t42`. A pointer from step 7.
- `website/content/docs/workflows/freeze-and-restore-agents.md` step 6: one
  sentence pointing to `>a` for reviewing before a drop.
- `aidocs/framework/sitrep.md` "Focused review" section: one paragraph on the skill
  side, consistent with steps 4–6:
  - one approved batch;
  - item identity is the underlying work (ref / push / trail handle / the same
    action or decision). A title only finds candidates, and a passage or
    `related:` link is evidence;
  - the write order: items, closures, then `complete`, then the resumable
    direction step (affected set from the marker items and the receipt's
    `LINK` items; tier-4 owed checks), re-run on the done path;
  - the span-walk read rule (including the empty-capture eof shape);
  - the evidence-derived drop verdict, with its inventory-completeness flag.
- Run `python3 website/check_links.py --build` (in `website/`).

### Post-phase (risk mitigations)
1. [skill_walkthrough_dryrun] Render the `fast` variant. Build two scratch frozen
   records in a scratch store (`AITASKS_AGENT_SESSIONS_FILE` /
   `AITASKS_FROZEN_DIR` / scratch git repo): a banner-less mid-work capture with
   one missed push and one trail handle, and `truncated_banner.txt`. Follow the
   rendered `>a` text literally through steps 1–6, playing the sitrep agent. The
   user's approval is simulated as "Write all". Then:
   - a rerun, which must skip harvest, the linked items and the read, and report
     REVIEWED:done;
   - a retry after a write deliberately refused at step 5(c) (a wrong
     `--expect-rev`), which must add no second item (the title/work identity
     reuse), even when the retry retains a shifted excerpt;
   - a run interrupted after `complete` and before the direction text, whose
     rerun must take the done path and write the owed text;
   - a declined batch on the bannerless capture, whose verdict must state the
     three facts with a complete inventory;
   - an early exit on retry after an interrupted approved attempt (the long
     read declined). The verdict must list the earlier item as "possibly saved
     (unverified)", mark the inventory incomplete, and call the rest
     unverified, never lost;
   - an unfinished review (the batch declined) on the `truncated_banner.txt`
     record, whose linked case is a verified raw copy. The verdict must say a
     drop loses no text, recommend finishing `>a` for the undecided findings,
     and make no loss claim;
   - an empty capture taken through the empty batch to `REVIEWED:done`.

   Record every place the text was ambiguous or wrong, and fix it in the
   template before Step 8. Write the outcome in the plan's Final Implementation
   Notes.
2. [contract_fixture_reuse] In section g of `tests/test_sitrep_skill_contract.sh`,
   the record builder issues exactly the sessions-CLI calls of
   `tests/test_sitrep_focus.py::FocusCase.make_record` (upsert →
   freeze-begin → freeze-commit), with a comment naming it. Run both suites.

## Verification
- `bash tests/test_skill_render_aitask_sitrep.sh`
- `bash tests/test_sitrep_skill_contract.sh`
- `./.aitask-scripts/aitask_skill_verify.sh`
- `python3 tests/test_sitrep_focus.py` and `python3 tests/test_sitrep_tui_requests.py`
  (unchanged outcomes)
- `cd website && python3 check_links.py --build`
- Inspect the rendered Claude menu: render `fast` and read the `>a` section and
  the Capabilities heading list.

## Risk

### Code-health risk: low
- The skill template grows by one long section, and the contract test by a section that builds frozen records through the sessions CLI. More fixture surface could flake or drift from `test_sitrep_focus.py`'s helper · severity: low (residual — addressed by inline post-phase contract_fixture_reuse) · → mitigation: inline post-phase contract_fixture_reuse
- New write verbs in the skill's allowed list (`focus harvest/retain/complete`) widen what the advisory agent may run · severity: low · → mitigation: none (scoped to `>a`, every write after the one approval; the guardrail is pinned)

### Goal-achievement risk: medium
- The flow is agent prose. The contract test proves the commands and their wire lines, but not that an agent following the text dedups correctly, keeps the one-approval rule, or survives a long read in its context · severity: low (residual — addressed by inline post-phase skill_walkthrough_dryrun) · → mitigation: inline post-phase skill_walkthrough_dryrun
- For items with no ref, cross-session identity is the agent's judgement of the work. Only the exact approved title (within one approved batch) is mechanical, so a fresh-session retry could still re-propose a reworded duplicate. The user sees it in the one approval, which names "covered by c<M>" candidates · severity: low · → mitigation: inline post-phase skill_walkthrough_dryrun
- The complete-visible-chunk rule is a check the agent applies, not one the helper enforces: coverage is credited at flush · severity: low · → mitigation: none (the chunk size stays under the tool caps; the rule and its retry are pinned; g1 tests the retry)
- A very long capture (up to 50000 padded lines) may not fit in one session's context even with the confirmation and running findings list · severity: medium · → mitigation: t2520 (sitrep_focus_long_capture_budget)

### Planned mitigations
- timing: post-phase | name: skill_walkthrough_dryrun | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement prose flow untested | desc: follow the rendered >a text on scratch frozen records incl. rerun and failed-write retry; fix the text
- timing: after | name: sitrep_focus_long_capture_budget | type: enhancement | priority: low | effort: medium | inline_risk: medium | added_complexity: medium | addresses: goal-achievement very long captures | desc: measure real capture sizes; decide on a findings-first chunked mode or a whitespace-trimmed focus read | created: t2520
- timing: post-phase | name: contract_fixture_reuse | type: test | priority: low | effort: low | inline_risk: low | added_complexity: low | addresses: code-health fixture drift | desc: contract section g builds records with exactly make_record's sessions-CLI calls; run both suites

## Step 9 (Post-Implementation)
Code commit `feature: Add >a focused review of one frozen agent to the sitrep skill
(t2416_2)` plus a separate plan commit, then Step 9 archival so t2416_3 can wire the
TUI key. Send t2416_3 a note: the Requests section line for `>a` must land with
its `AGENT_REQUESTS` entry (parity check r). Port follow-ups: the shared template
already carries `>a` into Codex and OpenCode, so only a live-verification
follow-up is worth suggesting.

## Post-Review Changes

### Change Request 1 (2026-12-13 16:10)
- **Requested by user:** four review concerns. All four were verified against
  the code, all valid: (1) `REVIEWED:done` was treated as proof of a complete
  evidence inventory; (2) the approval did not bind the linked items' revs;
  (3) halving 24576 reaches 384 → 192, so the 256-byte stop was unreachable
  (the helper refuses 192 with a usage error); (4) an unhandled
  `FOCUS_WARN:…|ledger_unwritable` (the chunk is served, coverage is not
  credited).
- **Changes made:**
  - **Template, step 4:**
    - the budget halves but never drops below 256 (`24576, 12288, … 384, then
      256`), and a walk that still fails at 256 stops the review as incomplete;
    - the chunk is the span from `CHUNK:` to `CHUNK_END:`;
    - a new rule, "Coverage must be recorded": read again once, and if the
      ledger warning repeats, stop before any proposal.
  - **Template, step 5:** the question shows each item to close with its rev.
    In (a) the fresh rev must equal it, or the agent rebuilds the batch and
    asks again; the closures pass the approved rev.
  - **Template, step 6:**
    - the candidates are the `LINK` items, the marker items, and every item
      whose origin names this agent's task or window;
    - the inventory is complete only when this run read the whole capture and
      checked each candidate's passage;
    - `REVIEWED:done` proves completion only, never a complete list, so the
      done path and every early exit are incomplete;
    - the complete branch now says that a drop deletes the capture and the
      listed passages are the only parts an item points at (a passage
      retained by a failed write stays in the store);
    - fact 2 names unrecordable coverage.
  - **Render pins:** updated.
  - **Contract test:**
    - `read_all` now clamps the budget, records `BUDGETS` and `READ_STOP`,
      and stops on a repeated ledger warning;
    - g1f: clipping down to the floor, with the budget sequence
      `… 384 256`, the helper accepting 256 and refusing 192;
    - g1g: an unwritable coverage ledger (chmod on the record directory): the
      chunk is served with the warning, the read stops, coverage is 0, and
      `complete` refuses;
    - g2e: after `REVIEWED:done`, an orphan retained passage and a later
      batch's item both lie outside the marker;
    - g2f: a linked item edited between the proposal and the approval reads a
      changed rev, and a closure with the approved rev gets `STALE`.
  - **Docs:** the skill page (unrecordable coverage, re-asking when an item
    changes, the inventory wording) and the aidocs paragraph.
- **Files affected:**
  - `.claude/skills/aitask-sitrep/SKILL.md.j2` and its 3 goldens;
  - `tests/test_skill_render_aitask_sitrep.sh`;
  - `tests/test_sitrep_skill_contract.sh`;
  - `website/content/docs/skills/aitask-sitrep.md`;
  - `aidocs/framework/sitrep.md`.
- **Concern resolutions:**
  - (1) fixed: template step 6, skill page step 7 and the rerun paragraph,
    the aidocs paragraph, test g2e;
  - (2) fixed: template step 5 and 5(a), skill page step 5, the aidocs
    paragraph, test g2f;
  - (3) fixed: template step 4, the aidocs paragraph, test g1f;
  - (4) fixed: template step 4 and fact 2, skill page step 4, the aidocs
    paragraph, test g1g.

### Change Request 2 (2026-12-13 16:40)
- **Requested by user:** two review concerns, both verified as valid.
  - (1) [medium] On a taskless frozen record, `>a` items carried
    `agent=sitrep` and no `task=`, so nothing named the frozen agent. An
    interrupted write was then unfindable, and a later full read could
    wrongly call the inventory complete.
  - (2) [low, follow-up] g1g relied on `chmod a-w`, which root ignores.
- **Changes made:**
  - **Template:**
    - the `focus-item` origin is now `agent=<WINDOW> task=<TASK> …`. In `>a`,
      the push and trail-watch examples also write `agent=<WINDOW>`;
    - a window of `-`, or one containing a space, is no usable name. This was
      probed: the writer rejects `agent=my win` as `origin token 'win' is not
      key=value`. The agent then writes `agent=sitrep`;
    - the 5(b) identity check matches on the task or the window;
    - the step 6 inventory is never complete for a record with neither key
      (the attribution is missing);
    - the candidate scan names `>a`'s own items too.
  - **Render pins:** the new origin line and the attribution rule.
  - **Contract tests:**
    - `bind_rec` binds `SX_WINDOW` from `FOCUS_RECORD:`;
    - new g2g, on a taskless record: `FOCUS_RECORD` shows `-` for the task,
      step 1 binds the window, and the interrupted write lands with origin
      `agent=agent-explore-7` and no `task=`, no LINK and `REVIEWED:no`. The
      retry's scan finds the item by the window, and its passage is in the
      capture. Before this fix, the window assertions in g2g failed against
      the old `agent=sitrep` example;
    - g1g is skipped under root, as `test_sitrep_focus.py` does.
  - **Docs:** the skill page (step 6 says items name the window; the verdict
    covers a record with neither a task nor a window) and the aidocs
    paragraph.
- **Files affected:**
  - the template and its 3 goldens;
  - `tests/test_skill_render_aitask_sitrep.sh` and
    `tests/test_sitrep_skill_contract.sh`;
  - `website/content/docs/skills/aitask-sitrep.md` and
    `aidocs/framework/sitrep.md`.
- **Concern resolutions:**
  - (1) fixed: the template's focus-item block, step 5(b), step 6, the skill
    page, the aidocs paragraph, test g2g;
  - (2) fixed inline in g1g, which is cheap; no follow-up task is needed.

### Change Request 3 (2026-12-13 17:05)
- **Requested by user:** one review concern, verified as valid. A taskless
  record with the window `review|ops` is accepted by the sessions CLI and
  shown by `focus show`, but the todo writer refuses `|` in origin values
  (exit 2, `origin values must not contain '|'`). The same name also shifts a
  positional split of `FOCUS_RECORD:`, so `ops` is read as the task.
- **Changes made:**
  - **Template, step 1:** read `FOCUS_RECORD:` from both ends: the first
    field is the id, the last two are the task and the frozen time, and the
    window is everything between. Bind `<TASK>` there. Bind `<WINDOW>` only
    when the window is made of `[A-Za-z0-9._-]`, otherwise to `sitrep`. This
    is a whitelist, so it covers every value the writer rejects: whitespace,
    `|` and the empty value.
  - **Template, elsewhere:** the placeholder note uses the step 1 bindings.
    The 5(b) identity check and the step 6 scan say that `agent=sitrep` names
    no agent.
  - **Contract tests:**
    - `bind_rec` uses the same end-anchored split and safe-name rule, and
      exports `REC_WINDOW` and `REC_TASK`;
    - g2g takes its task from `REC_TASK`;
    - new g2h, a taskless `review|ops` record. A positional split reads
      `ops` as the task; the end-anchored read gives the whole window and
      task `-`. `<WINDOW>` binds `sitrep`, and the `focus-item` write
      succeeds with origin `agent=sitrep` and no task. The control (the raw
      window in the origin) is refused with exit 2 and the writer's message.
  - **Render pins and docs:** the skill page now says "plain window name",
    and the aidocs paragraph names the rule and why.
- **Files affected:**
  - the template and its 3 goldens;
  - both test files;
  - `website/content/docs/skills/aitask-sitrep.md` and
    `aidocs/framework/sitrep.md`.
- **Concern resolution:** fixed in template step 1, the placeholder note,
  5(b), step 6, test g2h, the skill page and the aidocs paragraph.

### Change Request 4 (2026-12-13 17:20)
- **Requested by user:** one review concern, verified as valid. A window
  literally named `sitrep` passed the safe-name whitelist, but `agent=sitrep`
  is also the fallback that names no agent. An interrupted write on a
  taskless `sitrep` record therefore satisfied the "usable window" condition
  while being unfindable.
- **Changes made:**
  - **Template, step 1:** the window must also not be `sitrep`, the
    fallback itself. An `agent=sitrep` origin never names an agent, whatever
    the record's window was.
  - **Render pins:** updated.
  - **Contract test:**
    - `bind_rec` excludes `sitrep` and exports
      `REC_ATTRIB=yes|no` (a task, or a usable window);
    - g2g asserts `yes`, and g2h asserts `no`;
    - new g2i, a taskless `sitrep` record. The helper accepts it, `<WINDOW>`
      binds `sitrep`, and `REC_ATTRIB` is `no`, so the inventory is never
      complete. The interrupted write lands with `agent=sitrep`, no LINK and
      `REVIEWED:no`, and `agent=sitrep` is shared by items of different
      records. Under the old rule, `REC_ATTRIB` would read `yes`.
  - **Docs:** the skill page ("other than `sitrep`") and the aidocs
    paragraph.
- **Files affected:**
  - the template and its 3 goldens;
  - both test files;
  - `website/content/docs/skills/aitask-sitrep.md` and
    `aidocs/framework/sitrep.md`.
- **Concern resolution:** fixed in template step 1, test g2i and both doc
  pages.

## Final Implementation Notes
- **Actual work done:**
  - **Template:** the `>a <agent>` capability in
    `.claude/skills/aitask-sitrep/SKILL.md.j2`, steps 1–6 as planned, plus
    seven example blocks: `focus-show`, `focus-show-id`, `focus-harvest`,
    `focus-read`, `focus-retain`, `focus-item` and `focus-complete`. The
    writing rules admit `focus harvest|retain|complete` for `>a` only. The
    "Done in the sitrep TUI" section names the `>a` harvest exception, and a
    guardrail paragraph says never drop, restore or re-pick.
  - **Goldens:** regenerated (claude default/fast/remote).
  - **Render test (2s):** the heading, the rule pins, and the old "are what a
    drop discards" sentence pinned absent.
  - **Contract test, section g** (g1, g1b–g1g, g2, g2b–g2i, g3–g6): every
    `>a` example block is run against real frozen records built with the
    same sessions-CLI calls as `FocusCase.make_record`. Two section-m mutants
    were added (a removed `focus-complete` block, and the `focus` verb
    misspelled).
  - **Docs:** a capability row and a "Reviewing one frozen agent" section on
    the skill reference page; a how-to section in `workflows/sitrep.md` with
    three decision steps that links to the skill page; a pointer in
    `freeze-and-restore-agents.md` step 6; the "skill side" paragraph in
    `aidocs/framework/sitrep.md`.
- **Deviations from plan:**
  - In the doc review, the how-to section first restated the skill's steps
    and rules. Per the doc guide (reference vs how-to), the rules moved to
    the skill page, and the how-to keeps only the reader's decisions.
  - `>a` items carry `agent=<WINDOW>` (the frozen agent's own window) rather
    than `agent=sitrep` (Change Requests 2–4).
- **Issues encountered:**
  - **Walkthrough** (`skill_walkthrough_dryrun`), on real scratch records.
    It found six gaps in the text, all fixed:
    - the exit-1 / FOCUS_REFUSED / exit-2 FOCUS_RANGE handling during reads;
    - `EXISTS` means reuse for ref items;
    - the passage-only check for a record with no task;
    - dropping a `related:` or `task:` line that has nothing to name;
    - inventory completeness on the done path;
    - an early-exit scan that also finds the harvest's own `agent=<window>`
      items.
  - **Step 8 review rounds:** seven concerns across four rounds, all verified
    and fixed (see Post-Review Changes):
    - `REVIEWED:done` proves completion, not a complete inventory;
    - closures bind the approved revs;
    - the 256-byte floor is clamped (the halving sequence reaches 192, which
      the helper refuses);
    - a `ledger_unwritable` warning stops the review before any proposal;
    - the taskless attribution uses the window;
    - `FOCUS_RECORD` is read from both ends, and only safe window names are
      used;
    - a window literally named `sitrep` is excluded;
    - g1g skips under root.
- **Key decisions:**
  - `complete` runs before the direction text, and the direction step
    re-derives its affected set (marker items plus `LINK` items) and re-runs
    on the done path.
  - The drop verdict keeps three facts apart and derives the loss only from
    verified evidence (a raw-copy case matched by digest[:16] with
    `INPUT ok` and `record=<id>`; retained passages). A certified harvest or
    `BADGE:nothing` is never evidence.
  - The Requests section was not touched: parity check (r) requires the
    `>a` line to land together with its `AGENT_REQUESTS` entry (t2416_3).
- **Documentation review:**
  - `aidocs/framework/sitrep.md`: level findings:1, "the page sets no depth
    field", left as is (no `aidocs/` page carries a depth field; aidocs is
    the contributor design-doc surface, outside the site's reader-level
    model); prose ok; reader not-run(untagged); claims ok.
  - `website/content/docs/skills/aitask-sitrep.md`: level ok, prose ok,
    reader not-run(not-beginner), claims ok.
  - `website/content/docs/workflows/sitrep.md`: level ok, prose ok, reader
    not-run(not-beginner), claims ok.
  - `website/content/docs/workflows/freeze-and-restore-agents.md`: level ok,
    prose ok, reader not-run(not-beginner), claims ok.
  - No page was deleted or renamed. Six unrelated dirty doc pages from other
    sessions were excluded at the user's choice.
- **Upstream defects identified:** None
- **Notes for sibling tasks:**
  - **t2416_3:** the "Requests from the sitrep TUI" section must gain its
    `>a` line in the same commit that adds `>a` to `AGENT_REQUESTS`
    (`tests/test_sitrep_skill_contract.sh` check r fails otherwise). The TUI
    should type `>a <record id>`: a record id is never ambiguous, so it skips
    the `FOCUS_REFUSED:ambiguous` question.
  - **Test helpers:** section g's helpers (`focus_repo`, `mk_record`,
    `bind_rec` with its end-anchored `FOCUS_RECORD` split, `span_walk`,
    `read_all` with clamping) can be reused.
  - **Hazard:** the `FOCUS_REFUSED:ambiguous:<id>:<state>:<window>,…` list
    is display-only; a window holding `,` or `:` makes it hard to split.
    Show it to the user, never parse it.
