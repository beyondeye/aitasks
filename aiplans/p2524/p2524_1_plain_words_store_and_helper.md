---
Task: t2524_1_plain_words_store_and_helper.md
Parent Task: aitasks/t2524_cached_plain_words_task_description.md
Sibling Tasks: aitasks/t2524/t2524_2_*.md, aitasks/t2524/t2524_3_*.md, aitasks/t2524/t2524_4_*.md
Archived Sibling Plans: aiplans/archived/p2524/p2524_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-18 07:36
---

# Plan — t2524_1: plain-words store and helper

## Context

First child of t2524 (parent plan: `aiplans/p2524_cached_plain_words_task_description.md`).
It builds the store that the shadow `>t`/`>tr` (t2524_2), the board and trails
(t2524_3), the minimonitor (t2524_4) and sitrep (t2525_2) use. The contract
below was approved with the parent plan after several review rounds; implement
it exactly. Any deviation found necessary during implementation is a contract
change for every consumer and must be recorded in the plan and in
`aidocs/framework/plain_words_store.md`.

**Plan verification (2026-12-17, at pick).** Checked against the tree: the
reused helpers (`plan_paths.task_body_text`, `relations_store._find_plan`,
`atomic_write.atomic_write_text`, the scratchpad store's `task_is_active` /
`cmd_prune`), the five `prune_scratchpad` call sites in `aitask_archive.sh`
(parent, both folded-task branches, child, parent-after-last-child) and the
5 allowlist touchpoints all match. None of the new files exist yet. Updated:
the Setup step now names every site of the shared `.gitignore` group table
and the upgrade path, the lock is specified as non-blocking (exit 3), and plan
lookup is limited to active plans.

**Review concerns addressed at verification (2026-12-17).** The user raised
three concerns, all confirmed against this contract. Each changes it, so step 7
carries them to every consumer:
1. *Revised draft while a saved plan exists:* `inputs --plan-draft` reports
   `DRAFT_STATUS:same|differs` (read-only, precedence unchanged). Child 2 adds
   the targeted `task-summarize.md` check (a separate warning + defer `>tr`)
   and fixtures.
2. *Observation guard:* `observe` takes `--expect-record`, a token bound to
   the record's revision, so a delayed observe from a stale read is skipped
   instead of confirming an old capture. Regression test with a pre-fix
   control.
3. *Partial refresh:* `save` refuses a partial-capture basis over a record
   built from a complete source (`KEPT_COMPLETE`). The complete summary and its
   `unknown` / `plan_unverifiable` mark stay until a comparable source arrives.
   The observe → inputs → save sequence is tested.

**Second review round (2026-12-17).** Three more concerns, all confirmed:
1. *Draft warning label:* `DRAFT_STATUS` compares the draft with the saved
   file and says nothing about the entry's basis. Child 2 therefore keeps the
   source `show` reports and adds a separate "revision being drafted; refresh
   deferred" warning. Tested with a cached `PLAN_SOURCE:none` entry.
2. *Record token reuse:* a content hash comes back when the evidence returns to
   an earlier state (C1 → C2 → C1). The token now carries a random `revision`
   written on every record write, clears included. The A-B-A interleaving is
   tested.
3. *Partial save identity:* `KEPT_COMPLETE`, `KEPT_NEWER` and the evidence
   carry-forward consider only a valid record of the live incarnation. The
   reused-child fixture asserts that the new task's first partial save
   succeeds.

**Third review round (2026-12-17).** Two more concerns, both confirmed:
1. *Confirmation revision:* a successful `OBSERVE_CONFIRMED` now rotates the
   revision even when it has nothing to clear, so a capture taken before the
   confirmation can no longer pass with the old token. Interleaving test with
   a pre-fix control.
2. *Migration check scope:* the `--expect-basis` check is scoped to caller
   sites and code. This plan's own migration notes are named as the only
   allowed references. (Raised as a follow-up; it is a one-line verification
   change, so it is done here instead of in a separate task.)

**Fourth review round (2026-12-17).** *Regression test design* (raised as a
follow-up, done here): the observation tests run through the public commands
only, and the production guard has no test-only bypass parameters. The pre-fix
controls are a one-off mutant run during implementation, recorded in the Final
Implementation Notes.

Store decisions: local and git-ignored (`.aitask-plainwords/<task_id>/record.json`,
bare id), no progress paragraph cached, written on first request and then
cached, a stale entry stays visible with its mark, regeneration only on request.

## Shared contract (child 1 implements it; children 2-4 and t2525 consume it)

### Files and output conventions

- **Python library:** `.aitask-scripts/lib/plain_words_store.py`. TUIs import
  it directly.
- **CLI wrapper:** `.aitask-scripts/aitask_plain_words.sh`. It calls
  `require_ait_python` and then `exec`s the library, as `aitask_relations.sh`
  does.
- **Output:** every verb prints `KEY:value` lines.
- **Exit codes:** 0 normally; 2 on a usage error, 3 when the lock is busy, 4 on
  a write error.
- **Encoding:** field text is percent-encoded (`%25 %0D %0A %7C`).

### Identity and basis

- **Identity is the task incarnation:** `(task_id, created_at)`, the relations
  D2 convention (`aidocs/framework/task_relations.md`). Deleting the
  highest-numbered child frees its number for reuse, so every record and every
  basis carries `task_created_at`.
- **When the identity no longer matches:** a record whose `task_created_at` is
  not the live task's reads as `STATE:absent` with `REASON:other_incarnation`.
  No surface displays it. Recreating a child within the same minute keeps the
  same pair; that case is accepted, as it is in relations, because the new body
  digest differs.
- **Basis token:** a percent-encoded `pw1|<task_id>|<task_created_at>|<body_sha256>|<plan_kind>|<plan_sha256|->|<draft_path|->|<complete|partial|->`.
  - `<task_id>` is the canonical bare id (`N` or `N_M`). The creation time
    alone cannot tell tasks apart: in this checkout, 146 of 211 child tasks
    share their `created_at` minute with another child. So `save` and `observe`
    check the token's task id **first**, then the incarnation.
  - `plan_kind` is one of `file`, `draft`, `capture` or `none`.
  - The last field records whether a capture was complete or partial (`-`
    otherwise).
  - There is no timestamp in the token. No rule orders evidence by time.
- **Record token** (added at verification, concern 2; revised in the second
  round): a percent-encoded `pwr1|<task_id>|<task_created_at>|<revision>`.
  - `<revision>` is the record's `revision` field: a fresh random 128-bit hex
    id (`secrets.token_hex(16)`) written on **every** write of the record. That
    covers every `save`, and every `observe` that writes, including an
    `OBSERVE_CONFIRMED` that clears an observation.
  - It is not a hash of the contents. A content hash comes back when the
    evidence returns to an earlier state (C1 → C2 → C1), which would let a
    stale observe pass the guard again. A revision is never reused.
  - Every successful `OBSERVE_CONFIRMED` writes the record and so rotates the
    revision, **even when it has no observation to clear** (third round). A
    confirmation is new positive evidence that the screen shows the basis plan
    now, so any capture taken before it is older than that confirmation, and
    its observer's token must stop passing.
  - Only calls that change no evidence keep the revision: `OBSERVE_UNCHANGED`
    (a same-path draft, re-hashed by code anyway), every refusal and every
    `OBSERVE_SKIPPED`, and every refused save.
  - `show` and `inputs` print it as `RECORD:<token>`, or `RECORD:-` when no
    record of the live incarnation can be read. It is the precondition token
    of `observe` (below).

### Known plan evidence (the one rule behind `save` and `observe`)

Plan evidence that the filesystem cannot re-check (a draft plan file, a screen
capture) is kept until a later basis **accounts for** it with positive,
comparable evidence. A failed lookup never clears it: the shadow's ladder
finding no plan is not proof that none exists (`task-summarize.md`'s own rule),
and a plan that scrolled out of the capture window is still the plan.

- **Evidence item:** fingerprints only, never plan text.
  - a draft: `{kind: draft, path, sha256}`;
  - a capture: `{kind: capture, sha256, capture: complete|partial}`.
- **Known evidence `K`** (read under the lock) holds **at most one item per
  kind: the latest.** For each kind:
  - the record's stored observation of that kind, if any;
  - otherwise the record's own basis plan, when it is of that kind.

  An observation is always newer than the record's own basis, because
  `observe` writes against a stored record. So an older basis item never
  reappears as contradictory evidence once a newer observation of its kind
  exists. For example:
  - a record whose basis is capture C1 and whose observation is C2 has
    `K = {C2}`;
  - a refresh from C2 therefore accounts for all of `K`.
- **An item `k` is accounted for by an incoming basis `B` only when one of
  these holds:**
  - (a) `B.plan.kind` is `file`. The externalized plan is authoritative and is
    re-checked by code.
  - (b) `B.plan` is a `draft` whose file exists, and `k` is one of:
    - a draft with the same path (its content is re-hashed by code);
    - a draft whose file **no longer exists**, code-verified under the lock. A
      verifiable source has replaced one that can never be checked again;
    - a capture. The draft file is a verifiable source, and the ladder already
      prefers it over a screen rendering.
  - (c) `k` is a capture and `B.plan` is a `capture` with the same sha.
    Rule (c) never lets a partial capture replace a summary built from a
    complete source: `save` checks that first (`KEPT_COMPLETE`, below).

  There is no other way to clear evidence. A failed lookup, a time order or a
  user statement clears nothing.
- **Unaccounted evidence `U`** is `K` minus the items `B` accounts for.
- **`inputs` reuses only what it can re-read.**
  - With no plan flag and no externalized plan, it uses a known draft whose
    file still exists (`PLAN_SOURCE:draft`, `known=yes`). It reads that file
    itself, so the token carries the path and digest, and no plan bytes have to
    travel to `save`.
  - Otherwise, when `K` holds an item it cannot re-read (a capture, or a draft
    whose file is gone), it returns `PLAN_SOURCE:none` plus
    `KNOWN_PLAN_UNAVAILABLE:<kind>`.
  - A producer that receives `KNOWN_PLAN_UNAVAILABLE` while an entry exists
    **keeps the existing explanation and does not save** (shadow: child 2;
    sitrep: t2525). If it saves anyway, the result is still safe: `U` is not
    empty, so a fresh record answers `KEPT_NEWER`, and a non-fresh one keeps
    the evidence and its mark.
  - Explicit flags still apply first. The full precedence is:
    1. the externalized file;
    2. `--plan-draft`;
    3. a known existing draft;
    4. `--plan-capture`;
    5. `none`.

    A known draft beats a fresh screen capture because it is the verifiable
    document the screen renders.

### Cache-specific normalizers

These are owned by this module. Relations semantics stay untouched, and this
store does not use `relations_schema.normalize_plan`.

- **Task:** `plan_paths.task_body_text`, which drops the frontmatter,
  `## Inbox`, `## Gate Runs` and `## Folded History`. Then the checkbox markers
  are normalized: every `- [x]`, `- [X]` and `- [ ]` (with `*`, `+` and
  indentation variants) becomes `- [ ]`.
- **Plan:** drop the YAML header, normalize the checkbox markers the same way,
  and keep everything else.
  - `## Post-Review Changes` is kept, because the workflow records substantive
    requested changes there.
  - `## Final Implementation Notes` is kept too: excluding it would only ever
    produce a false "fresh".

  So ticking a step leaves the text fresh. Appending a review change, or
  editing step text, makes it stale.
- **Capture:** a plan read from the screen is a terminal rendering. Re-rendering
  at another pane width re-wraps its lines and moves its box borders. The
  capture normalizer therefore:
  - removes box-drawing characters (U+2500–U+257F);
  - collapses every whitespace run, newlines included, into one space;
  - normalizes checkbox markers as above.

  The ANSI codes are already stripped by `aitask_shadow_capture.sh`. Two
  captures of the same plan at different widths then hash equal, while an
  edited step does not.

### Verbs

**`inputs <id> [--plan-draft <path> | --plan-capture [--partial]]`**
- This is the one read the text is written from.
- It prints `BASIS:<token>`, `RECORD:<token>` and `PLAN_SOURCE:`, then the
  exact task description and plan text it hashed, between delimiters. The
  shadow writes only from these bytes ("paired facts from one fetch").
- `--plan-draft` accepts only a regular `.md` file.
  - **When an externalized plan also exists** (concern 1), the precedence does
    not change: the file is used and `PLAN_SOURCE:file` is printed. `inputs`
    additionally prints `DRAFT_STATUS:same|differs`, comparing the draft and
    the file with the plan normalizer (so the externalized file's YAML header
    and ticked checkboxes do not count as a difference). With no externalized
    plan the line is not printed, because the draft is the source. This is a
    read-only report: nothing is stored and no draft is tracked. The shadow
    uses it to tell "a revision is being drafted" from "the saved plan is on
    screen" (child 2).
- `--plan-capture` reads the plan text **on stdin**. That text is the shadow's
  delimited capture segment, produced by the existing `round-preamble.md` §6
  rung 3 (`SHADOW_PLAN_CAPTURE_LINES` widening and the heading check). The
  helper hashes it, echoes it back as the plan text, and records kind
  `capture`.
  - `--partial` is passed exactly when rung 3 says the segment could not be
    verified as complete.
  - Empty stdin is refused (`NO_CAPTURE`).

  A screen-only plan therefore enters generation through the same single read
  as a file plan.

**`save <id> --basis <token> --producer <shadow|sitrep> [--agent <s>]`**
- The text comes on stdin. Under the per-task lock, in this order:
  1. `ARCHIVED` when the task file is not active (the scratchpad
     `task_is_active` rule).
  2. `EMPTY` when the text is empty, `TOO_LARGE` above 16 KiB.
  2a. `BAD_TEXT:<why>` when the text carries Markdown structure that the
     plain-text surfaces would show literally: `heading` (a line matching
     `^ {0,3}#{1,6} `) or `fence` (a line starting with three backticks or
     tildes). The full layout (fixed labels, no emphasis markers) is the
     producers' rule, stated in the "Saved text layout" section below; the
     store enforces only these two, so every writer (shadow, sitrep) is held
     to them.
  3. `BAD_BASIS:<why>`, checked in this order:
     - `grammar`: the token is malformed;
     - `task`: the token's task id is not `<id>`;
     - `incarnation`: the token's `task_created_at` is not the live task's.
  **"The existing record" in steps 3a-5 means a valid record of the live
     incarnation** (second round, concern 3). A record from another
     incarnation (a reused child number still on disk) reads `absent`, so it
     contributes no `K`, triggers neither `KEPT_COMPLETE` nor `KEPT_NEWER`, and
     is replaced by the new record. An unreadable record (`record_unreadable`)
     is treated the same way: its evidence cannot be read, and a save is the
     way out of that state.
  3a. `KEPT_COMPLETE` (writes nothing; concern 3) when the incoming basis is a
     **partial** capture and the existing record's own basis plan is a `file`,
     a `draft` or a **complete** capture, whatever that record's state. A
     summary built from a complete source is never replaced by one built from
     a plan only partly visible. The record keeps its text, its observations
     and therefore its verdict (for example `unknown` / `plan_unverifiable`
     after a partial observation) until a comparable source arrives:
     - an `observe` of a complete capture (`OBSERVE_CONFIRMED` when it equals
       the basis, else it replaces the partial observation and the next save
       from it accounts for it by rule (c));
     - a save from a draft (rule (b)) or from the externalized file (rule (a)).

     A partial capture is still saved over a `none` record, a partial-capture
     record or an absent one: there it adds information.
  4. `KEPT_NEWER` (writes nothing) when the existing record is `fresh` against
     the live inputs computed under the lock, **and either** of these holds:
     - the incoming basis is not fresh;
     - the unaccounted evidence `U` is not empty. A fresh draft-based summary is
       never replaced by a basis that did not see that draft.

     Otherwise, when both are fresh and `U` is empty, the last writer wins.
  5. Otherwise the record is written atomically
     (`atomic_write.atomic_write_text`) and the verb prints `SAVED:<bytes>`.
     **`U` is carried onto the new record as its observations.** `K` already
     holds at most one item per kind, so `U` does too. A carried item may be
     the replaced record's own draft or capture basis, when no observation of
     that kind superseded it.

     So replacing a stale record never erases plan evidence. A late `none`
     save, after a draft-based record went stale, still reads `stale` /
     `plan_appeared`. A late capture with an older digest, after a newer
     revision was observed, still reads `stale` / `plan_changed`.

     The incoming basis's own staleness is preserved too: a stale basis is
     saved and reads stale.

**`observe <id> --expect-record <token> (--plan-draft <path> | --plan-capture [--partial])`**
- The shadow reports plan evidence that the filesystem cannot show:
  - a draft plan visible on the followed screen before it is externalized;
  - a later screen capture of a screen-only plan.

  The capture text arrives on stdin, as in `inputs`.
- It checks `--expect-record` as `save` checks a basis, in the same order:
  `BAD_RECORD:grammar`, then `BAD_RECORD:task`, then `BAD_RECORD:incarnation`.
- Under the lock it refuses with `OBSERVE_SKIPPED:no_record` when no record of
  the live incarnation can be read, and with `OBSERVE_SKIPPED:record_changed`
  unless the stored record's token still equals `--expect-record`. The token
  changes on every evidence write, clears included (concern 2). Example: shadows A
  and B both read the C1 record, A observes C2, then B submits its earlier C1
  capture. B's token no longer matches, so B is skipped, and the C2
  observation stays on the record (`stale` / `plan_changed`), instead of a
  delayed C1 being taken as `OBSERVE_CONFIRMED` and clearing it.
- **Producer rule (the store cannot check it):** read the record token
  (`show` or `inputs`) **before** taking the capture or reading the draft that
  is observed. Evidence gathered before the read could predate an observation
  the token already includes. Child 2 orders its calls this way.
- Then the new item is recorded as evidence. The helper normalizes captures
  with the capture normalizer below. It never regenerates the text.
  - A draft with the same path as a `draft` basis → `OBSERVE_UNCHANGED`. Code
    re-hashes that file anyway.
  - A complete capture whose digest equals a complete `capture` basis →
    `OBSERVE_CONFIRMED`. The latest screen look shows the basis is current, so
    any stored capture observation is cleared. The record is written in both
    cases, with a new revision, even when there was no observation to clear
    (see "Record token").
  - Anything else replaces the stored observation of that kind
    (`OBSERVED:<kind>`). The verdict table below decides what it means.

**`show <id>`**
- Prints `STATE:<fresh|stale|unknown|absent>`.
- Prints one `REASON:<code>` per established reason. Every reason is kept; the
  first match does not hide the others.
- Then `GENERATED_AT:`, `PRODUCER:`, `PLAN_SOURCE:`, `BASIS:`, `RECORD:`, and
  finally `TEXT:` lines.

**`prune <id>`**
- Called at archival. Mirrors the scratchpad prune: an early exit before the
  lock when the root is missing, an own-root check, and only regular files are
  removed.

### Record

Format 1:

```
{format, task_id, task_created_at, revision, generated_at, producer, agent,
 basis:{task_id, body_sha256, plan:{kind, sha256|null, path|null, capture:complete|partial|null}},
 observations:{draft:item|null, capture:item|null}, text}
```

A record that fails validation reads as `STATE:unknown` with
`REASON:record_unreadable`, never as `absent`.

### Staleness

Each evidence kind is collected on its own:

| Evidence | Reason | Effect |
|---|---|---|
| Incarnation mismatch | `other_incarnation` | `absent` (checked first) |
| Live body digest differs | `task_changed` | stale |
| Task file unreadable or gone | `task_unreadable` | unknown |
| Recorded plan `file`: live externalized plan's digest differs | `plan_changed` | stale |
| Recorded plan `file`: plan gone | `plan_removed` | stale |
| Recorded `draft`, externalized plan exists: digest differs | `plan_changed` | stale |
| Recorded `draft`, externalized plan exists: digest equal | — | fresh |
| Recorded `draft`, no externalized plan: re-hashed draft changed | `plan_changed` | stale |
| Any draft item in `K` (the basis or a carried observation) whose file is gone, with no externalized plan | `plan_source_gone` | unknown: the source cannot be checked any more, however the item is represented |
| Recorded `capture` or `none`: an externalized plan now exists | `plan_appeared` | stale |
| Recorded `none` with a stored observation (an existing draft, or a capture) | `plan_appeared` | stale |
| Recorded `capture` with a stored `draft` observation whose file exists | `plan_appeared` | stale |
| Recorded `capture` with a stored `capture` observation, both complete, digests differ | `plan_changed` | stale |
| Recorded `capture` with a stored `capture` observation, either side partial | `plan_unverifiable` | unknown |
| Recorded `draft` with a stored `draft` observation of another path | `plan_changed` | stale |
| Recorded `draft`, stored `capture` observation | — (draft file is authoritative and re-hashed) | — |
| Recorded `file`, any observation | — (externalized plan is authoritative) | — |
| Recorded `capture` marked `partial`, otherwise | `plan_partial` | advisory caveat only |

The verdict is `unknown` if any unknown reason exists, else `stale` if any stale
reason exists, else `fresh`.

### Library API for the TUIs

`read_entry(root, task_id) -> Entry(state, reasons, text, generated_at, producer, plan_source)`.

- It never raises: an exception becomes `unknown` with `read_error`.
- `root` is always explicit. Bare ids collide across projects, and this is what
  lets the minimonitor read via `_root_for_snap`.

### Rendering rule

- The text is agent-written. Every surface renders it as plain text, with
  `Static(Content(text))` or `markup=False`. Never as Rich markup or Markdown.
- The stale mark names the reasons in plain words and says how to refresh:
  "open a shadow on the agent working this task (`e`) and type `>tr`".

### Saved text layout (decided 2026-12-17, after the plan was approved)

Every surface shows the saved text as plain text, so the text itself carries no
Markdown. Every producer (shadow `>t`/`>tr`, sitrep) writes this layout:

```
Goal: <what this is trying to achieve, and why it is worth doing>

What changes: <the visible difference for someone using it>

Approach: <how the agent means to get there, as steps a non-expert can picture>
```

- One paragraph per label, the labels exactly as above, one blank line
  between paragraphs. `Approach:` only when a plan was found.
- No headings, no bold/italic markers, no bullets, no code fences, no hard
  line wrapping (each surface wraps to its own width).
- Not stored: the plan-source line, the progress paragraph and the follow-up
  offers. The shadow prints those live around the saved text.
- The store enforces only headings and fences (`BAD_TEXT`, above); the rest is
  the producers' rule.

## Implementation steps


- **Store code:** `lib/plain_words_store.py` and `aitask_plain_words.sh`, per
  the contract above. A fcntl lock at `.aitask-plainwords/.locks/<id>.lock`,
  outside the store dir, as in the scratchpad store. Take it with
  `LOCK_EX | LOCK_NB` (a short bounded retry is fine), so a busy lock answers
  exit 3 `LOCK_BUSY` instead of blocking: `doc_review_record.py`'s blocking
  `flock` is the pattern for the file handling, not for the wait. Stdlib only,
  so that `ait board` can import the library under PyPy (child 3).
  - `live_inputs` looks plans up only in `aiplans/` (active plans). An archived
    task is refused by `save` (`ARCHIVED`) and pruned, so archived plan bundles
    are never read. The glob and name regex come from `relations_store._find_plan`
    (`p<P>/p<P>_<C>_*.md` for a child, `p<N>_*.md` with no child-number prefix
    for a parent).
- **Archival:** a `prune_plain_words` in `aitask_archive.sh`, called next to
  every `prune_scratchpad` site:
  - parent;
  - child;
  - both folded-task branches;
  - parent-after-last-child.
- **Setup:** the `.gitignore` rule reaches a project by two routes (setup and
  the upgrade path), both read from one group table, so every site below is
  required:
  - `aitask_setup.sh` `_ait_gitignore_group`: a new `plainwords` case —
    comment `Plain-words task descriptions (per-task, local-only; pruned at archive)`,
    rule `.aitask-plainwords/`, what `Plain-words descriptions`, label
    `plain-words descriptions`;
  - `setup_plain_words_gitignore()`, modelled on `setup_scratchpad_gitignore`
    (`_ait_setup_gitignore_group plainwords "Plain-words store rule already in .gitignore" "plain-words description store"`,
    commit message `ait: Add .aitask-plainwords/ to .gitignore (plain-words descriptions)`,
    success `Plain-words store rule added to .gitignore`), called from setup's
    main sequence right after `setup_scratchpad_gitignore`;
  - `upgrade_store_gitignore_rules`: add `plainwords` after `scratchpad` in its
    group loop (setup's order), and the function name to the header comment
    listing the setup-only store rules;
  - `tests/test_setup_git.sh`: the `HELPERS` and `FAILING` heredoc rows, the
    `UPGRADE_COVERED` array (the 27h setup/upgrade parity check), and the
    `PINS` row with the strings above (27k); fix the "all nine" comment count;
  - `tests/test_install_upgrade_dirty_baseline.sh`: `.aitask-plainwords/` in
    `UPGRADE_RULES`;
  - the repo's own `.gitignore` entry (with the group comment line).
- **Allowlists:** the 5 touchpoints, because the helper is invoked from the
  shadow skill and from sitrep. Check them with
  `aitask_audit_wrappers.sh audit-helper-whitelist`.
- **Docs:** `aidocs/framework/plain_words_store.md` (contract, lifecycle,
  staleness table), linked from `aidocs/framework/shadow_agent.md`.
- **Tests:** `tests/test_plain_words_store.py` and
  `tests/test_archive_plain_words_prune.sh`. Cases:
  - every staleness row;
  - `inputs`, then an edit, then `save`: the result reads stale;
  - **reverse-order producers:** A takes basis B1, the task is edited, B takes
    B2 and saves (fresh), then A saves B1 and gets `KEPT_NEWER`. Run it with
    the opposite order as well;
  - a stale save with no fresh record is stored;
  - **reused child:** save for `t1_2`, delete it, recreate it with another
    `created_at`. The result is `absent` with `other_incarnation`, and `save`
    with the old token gets `BAD_BASIS:incarnation`.
    - Second round, concern 3: the old record has a **complete capture**
      basis and a stored observation, and is still on disk. The new task's
      **first partial-capture save** succeeds (`SAVED`, not `KEPT_COMPLETE`).
      It reads `fresh` + `plan_partial`, with `task_created_at` the new one,
      no observations carried from the old record, and a new revision.
    - Likewise a non-partial first save over that old record is stored, not
      `KEPT_NEWER`.
    - An unreadable record is replaced by a save, with nothing carried;
  - **cross-task token:** take two tasks `t1_2` and `t1_3` with the **same
    `created_at` and byte-identical bodies**. `save 1_3` with `t1_2`'s basis
    token gets `BAD_BASIS:task`, and `observe 1_3 --expect-record` with
    `t1_2`'s record token gets `BAD_RECORD:task`. Nothing is written;
  - **draft appears:** a `none` record, then a draft is observed. Every reader
    gets `stale` with `plan_appeared`. `observe` with an old
    `--expect-record` is skipped (`OBSERVE_SKIPPED:record_changed`), and with
    no record it gets `OBSERVE_SKIPPED:no_record`;
  - **record token covers observations (concern 2, observe-only interleaving):**
    - a fresh complete C1 record; shadows A and B both read `RECORD` (T0);
    - A observes C2 with T0 → `OBSERVED:capture`, `stale` / `plan_changed`,
      and `show` prints a new token T1 (the basis is unchanged);
    - B then observes its earlier C1 capture with T0 →
      `OBSERVE_SKIPPED:record_changed`. The record is byte-identical and
      still reads `stale` / `plan_changed`, with the C2 observation kept;
    - the sequence runs through the normal public commands only. A guard
      that compared the basis alone would answer `OBSERVE_CONFIRMED` at B's
      observe, so the `OBSERVE_SKIPPED` and still-`stale` assertions fail on
      that regression. There is no test-only parameter in the production
      guard;
    - B re-reads (T1) and observes C1 again → `OBSERVE_CONFIRMED`, `fresh`:
      a confirmation still works for an observer who saw the current state;
  - **revision is never reused (second round, concern 2, A-B-A interleaving):**
    - a fresh complete C1 record, token T0; shadow X reads T0 and captures C2
      (paused);
    - shadow Y observes C2 with T0 (→ T1, `stale`), re-reads T1, then
      observes the reverted C1 → `OBSERVE_CONFIRMED`, the observation cleared
      (→ T2, `fresh`);
    - the record's `{basis, observations}` now equals T0's. The test asserts
      this, and asserts that T2 ≠ T0;
    - X observes its C2 with T0 → `OBSERVE_SKIPPED:record_changed`. The
      record is byte-identical and still `fresh` on C1, and a later C2 save by
      X gets `KEPT_NEWER` (its `U` = `{C1 basis}`);
    - pre-fix control: a content-hash token would make T0 valid again. The
      test computes that hash for T0's state and for the current one and
      asserts they are equal, which shows why the token carries a revision;
    - `OBSERVE_UNCHANGED`, an `OBSERVE_SKIPPED` and a refused save leave the
      revision unchanged;
  - **no-op confirmation still rotates the revision (third round):**
    - a fresh complete C1 record, **no observations**, token T0;
    - shadow A reads T0 and captures C2 (paused before observing);
    - the plan reverts to C1; shadow B reads T0 and observes C1 →
      `OBSERVE_CONFIRMED`. The record is rewritten with a new revision T1
      (the test asserts T1 ≠ T0, the same `{basis, observations}`, and still
      `fresh`);
    - A observes C2 with T0 → `OBSERVE_SKIPPED:record_changed`, and the
      record stays `fresh` on C1;
    - A's C2 save then gets `KEPT_NEWER` (record fresh, `U` = `{C1 basis}`),
      so no C2 summary is saved as fresh;
    - the sequence runs through the normal public commands only. If the
      no-op confirmation stopped rotating the revision, the T1 ≠ T0 assertion
      and A's `OBSERVE_SKIPPED` assertion would fail. There is no test-only
      parameter in the production code;
  - **pre-fix controls for the two guards, done once at implementation (not
    shipped):** run both interleaving tests against a scratch copy of
    `plain_words_store.py` mutated to (i) compare the basis alone and (ii)
    skip the no-op confirmation rewrite. Each mutant must fail its test.
    Record the outcome in Final Implementation Notes;
  - **partial capture refresh (concern 3, observe → inputs → save):**
    - a fresh complete C1 record; `observe` of a partial capture P →
      `unknown` / `plan_unverifiable`;
    - `inputs --plan-capture --partial` with P, then `save` of that basis →
      `KEPT_COMPLETE`. The record is byte-identical: C1 text, P observation,
      still `unknown` / `plan_unverifiable`, never `fresh` with only
      `plan_partial`;
    - the same `KEPT_COMPLETE` on a draft-based and a file-based record, and
      on a stale complete-capture record;
    - controls: a partial capture is saved over a `none` record and over an
      absent one (`SAVED`, `fresh` + `plan_partial`);
    - recovery: `observe` of the complete C1 → `OBSERVE_CONFIRMED`, `fresh`;
      or `observe` of a complete C2 → `stale` / `plan_changed`, then a C2
      save → `fresh`;
  - **draft status (concern 1):** with an externalized plan, `inputs
    --plan-draft` with a draft equal to the plan body (no YAML header,
    different checkbox ticks) → `PLAN_SOURCE:file` + `DRAFT_STATUS:same`; with
    one step edited → `DRAFT_STATUS:differs`, still `PLAN_SOURCE:file` and the
    file's text. With no externalized plan → `PLAN_SOURCE:draft` and no
    `DRAFT_STATUS` line. Nothing is written in any case;
  - **observation persistence:**
    - producer A takes a `none` basis, then the shadow observes a draft
      against the existing `none` record, then A saves its `none` basis. The
      new record keeps the observation and reads `stale` / `plan_appeared`, not
      `fresh`.
    - Next, a save with a `draft` basis for the observed path clears the
      observation and reads `fresh`.
    - A save with a `file` basis also clears it.
  - **screen-only plan:** `inputs --plan-capture` with a capture on stdin
    echoes that text as the plan, records kind `capture` with its sha, and
    records `partial` only with `--partial`. Empty stdin gets `NO_CAPTURE`;
  - **fresh source downgrade:**
    - sitrep takes a `none` basis, then the shadow observes a
      draft, then the shadow saves a `draft` basis (`fresh`, observation
      cleared), then sitrep saves its `none` basis → `KEPT_NEWER`, and the
      draft-based text remains;
    - **control:** the draft file changes, so the draft record goes stale, then
      the same `none` save is stored. The test **asserts the resulting state**:
      `stale` / `plan_appeared`, with the old draft carried as an observation,
      never `fresh`;
    - with both fresh and `U` empty, the later save overwrites;
  - **known draft reused by sitrep:** with a draft-based record and no
    externalized plan, `inputs` without a plan flag returns
    `PLAN_SOURCE:draft` (`known=yes`). Its save accounts for the draft and
    reads `fresh`;
  - **known draft gone:** delete the draft file of a draft-based record.
    - `show` returns `unknown` / `plan_source_gone`.
    - `inputs` returns `PLAN_SOURCE:none` + `KNOWN_PLAN_UNAVAILABLE:draft`.
    - A `none` save is stored, because the record is not fresh. It carries the
      draft, and the result reads the **same** `unknown` / `plan_source_gone`.
      It never reads `plan_appeared` or `fresh`, so the representation does not
      change the verdict.
    - Recovery: a save whose `draft` basis names a **new, existing** draft
      accounts for the gone draft by rule (b) and reads `fresh`. A `file` basis
      does the same by rule (a);
  - **screen-only plan scrolls out of view:**
    - a complete capture-based record is saved (`fresh`);
    - then `inputs` is called with no plan flag, as the shadow does when its
      ladder finds nothing because the plan scrolled away;
    - it returns `PLAN_SOURCE:none` + `KNOWN_PLAN_UNAVAILABLE:capture`, and no
      plan text.

    Control: a `none` save against that fresh record gets `KEPT_NEWER`. The
    record is byte-identical afterwards and still reads `fresh`;
  - **revised capture refresh (`K` holds the latest per kind):**
    - a complete capture C1 is saved;
    - `observe` C2 → `stale` / `plan_changed`;
    - a save whose capture basis is C2 accounts for `K = {C2}` by rule (c) and
      reads `fresh`. The C1 basis item does not reappear as an observation (the
      test asserts `observations` is empty);
    - control, showing why the shadow observes first on a direct `>tr`: on a
      fresh C1 record **without** the C2 observation, a C2 save gets
      `KEPT_NEWER`. Then `observe` C2 followed by the same C2 save reads
      `fresh`;
  - **draft upgrades a capture:** a capture-based record, then a `draft` basis
    save. The capture is accounted for by rule (b), and the result reads
    `fresh`;
  - **screen-only plan revision:** a complete `capture` record, then
    `observe --plan-capture` with:
    - the same plan re-wrapped at another width and with box borders →
      `OBSERVE_CONFIRMED`, with a new revision even though nothing was
      cleared;
    - one step edited → `stale` / `plan_changed`;
    - then the original plan observed again → `OBSERVE_CONFIRMED`, the
      observation is cleared, and the record reads `fresh`;
    - a `--partial` capture → `unknown` / `plan_unverifiable`;
    - (on a record saved from a partial capture) a complete capture →
      `unknown` / `plan_unverifiable`;
  - **older capture after a newer revision:**
    - a complete capture C1 is saved, then revision C2 is observed;
    - then a save arrives whose capture basis has digest C1. It is stored, with
      C2 carried, and reads `stale` / `plan_changed` (not `fresh`);
    - control: a save whose capture basis is C2 reads `fresh`;
    - control: a save whose capture basis is a third digest C3 (the plan was
      revised again) carries C2 and reads `stale` / `plan_changed`. The next
      `observe` of C3 then confirms it: `OBSERVE_CONFIRMED`, and the record
      reads `fresh`. Recovery runs through positive comparison, never through
      time;
  - **failed save leaves the store untouched:**
    - `save` while another process holds the per-task lock → exit 3
      `LOCK_BUSY`;
    - `save` with an unwritable store dir → exit 4;
    - in both cases `show` still returns the previous state (or `absent` on a
      first save), byte-identical;
  - save after archival returns `ARCHIVED`;
  - **saved text layout:** a text containing `## Goal` → `BAD_TEXT:heading`;
    a text containing a fenced block → `BAD_TEXT:fence`; a `#` inside a
    paragraph (`issue #12`) and the labelled layout below are accepted. A
    refused save writes nothing (`show` byte-identical);
  - a malformed record reads `unknown`;
  - a read across roots.

Suggested order:
1. `lib/plain_words_store.py`: normalizers, token encode/parse, record
   read/validate, `live_inputs(root, task_id)` (body + plan digests, plan
   lookup as in `relations_store._find_plan`), the known-evidence function
   (K, accounting rules a/b/c, U) in ONE function, the verdict table, then the
   verbs and `read_entry`. A comment near the body normalizer notes that it
   reuses `plan_paths.task_body_text` on purpose and that the digest test pins
   both normalizers.
2. `aitask_plain_words.sh` wrapper.
3. Archive prune calls + setup gitignore + `.gitignore`.
4. Allowlists (5 touchpoints) + audit.
5. aidocs page + pointer from `shadow_agent.md`.
6. Tests (matrix above), then the post-phase steps below.
7. **Propagate the contract changes (the revision-bound record token and the
   `revision` field, `KEPT_COMPLETE`, the live-incarnation rule for "the
   existing record" in `save`, and `DRAFT_STATUS`) to every document that
   copies the contract.** Do this as one
   commit at the start of implementation, before the code, so the consumers
   never read a contract the store does not have:
   - parent plan `aiplans/p2524_cached_plain_words_task_description.md`,
     section "Shared contract": the same edits as this plan. That includes
     the copied verb text "if there was none, nothing is written", which
     becomes "the record is written in both cases, with a new revision", and
     the test-matrix copy's "(or `OBSERVE_UNCHANGED` when there is nothing to
     clear)". Child 2's copy of the `observe` verb gets the same edit;
   - child 2 plan `aiplans/p2524/p2524_2_shadow_t_cached_description.md` and
     task `aitasks/t2524/t2524_2_shadow_t_cached_description.md`:
     - every `observe --expect-basis <BASIS>` becomes
       `observe --expect-record <RECORD>`. The token comes from the `show` (or
       `inputs`) that runs **before** the ladder takes its capture or reads
       its draft. `BAD_RECORD:task|incarnation` is handled like
       `BAD_BASIS:task|incarnation`. `OBSERVE_SKIPPED:no_record` means there
       is no entry, so the no-entry path applies;
     - `KEPT_COMPLETE` is handled like `KEPT_NEWER`: show the kept record
       (readback rule), plus one line saying the plan is only partly visible,
       so the description built from the complete plan is kept. Bring the
       whole plan on screen, or wait until it is saved, and `>tr` again;
     - **targeted draft check in `task-summarize.md` (concern 1, child 2's
       scope only):** when the ladder reaches rung 2 (exactly one draft path)
       and `inputs --plan-draft <path>` answers `PLAN_SOURCE:file` with
       `DRAFT_STATUS:differs`, a revision is being drafted. `DRAFT_STATUS`
       compares the live draft with the saved file only. It says nothing
       about what an existing entry was built from, so it never relabels the
       entry (second round, concern 1):
       - Existing entry: print it under the source and the state `show`
         reports, unchanged (for example `PLAN_SOURCE:none` / `stale` /
         `plan_appeared`). Add a **separate** warning line: "a revised plan is
         being drafted on the followed screen; refresh is deferred until it is
         saved — `>tr` again then". On `>tr`, **defer**: do not regenerate or
         save.
       - No entry: generate and save from the `inputs` bytes (the saved plan,
         which is what the board and monitor track). The new record's own
         source is `file`, so printing it as `show` reports it is accurate.
         Add the same separate warning.

       The precedence, the store and the shared draft tracking are unchanged.
       Child 2 fixtures, each with both plans on hand (an externalized plan
       and a differing draft on screen):
       - **a cached `PLAN_SOURCE:none` entry:** `>t` and `>tr` print the entry
         with source `none` and its `show` state, never "based on the saved
         plan". The warning line is present, `>tr` saves nothing, and `show`
         is byte-identical;
       - a cached `file` entry: the same deferral and warning, with source
         `file`;
       - the `DRAFT_STATUS:same` control: no warning, and `>tr` saves
         normally.
   - `aitasks/t2524/t2524_5_*.md`: the "another writer wins" item's
     `--expect-basis <C1 basis>` becomes `--expect-record <C1 record>`. Add
     one `[t2524_2]` item: a revision drafted after plan approval, then `>tr`
     defers with the separate warning, the entry keeping the source `show`
     reports, and after externalization `>tr` saves and `show`
     returns `fresh`;
   - t2525 (sitrep) needs no change: it never sends a capture basis (no
     `KEPT_COMPLETE`) and never calls `observe`. Its inbox note already says
     to check the shipped helper for the final refusal names.
   - `aidocs/framework/plain_words_store.md` documents the three additions
     with the rest of the contract (step 5).

### Post-phase (risk mitigations)

Both steps belong to child t2524_1 and are copied into its plan.

1. [archive_prune_failure_test] Add a case to
   `tests/test_archive_plain_words_prune.sh` that runs `aitask_archive.sh` on
   a fixture task in two failure setups:
   - the store root is replaced by a regular file, so prune exits 4;
   - a stub `aitask_plain_words.sh` exits 1.

   Assert that archival still moves and commits the task and the plan in both
   setups, and that a later `prune` on a healthy root reports `PRUNED:absent`
   or `PRUNED:<id>`. Pre-fix control: the same fixture with the `|| true`
   removed from `prune_plain_words` must fail.
2. [digest_coupling_pin] Add a table test to `tests/test_plain_words_store.py`
   on one saved record.
   - **Stays `fresh`:**
     - a status flip and an `assigned_to` write;
     - an appended `## Inbox` note;
     - an appended `## Gate Runs` block;
     - a plan-verified frontmatter entry;
     - a ticked checkbox in the plan;
     - a ticked checkbox in the task.
   - **Goes `stale`:**
     - a one-word description edit (`task_changed`);
     - a plan step text edit (`plan_changed`);
     - an appended `## Post-Review Changes` entry (`plan_changed`);
     - an appended `## Final Implementation Notes` (`plan_changed`).

   Also assert that `relations_schema.normalize_plan` output is unchanged for
   the same fixtures, so relations semantics stay untouched. Add a comment in
   `plain_words_store.py` saying that the body reuses `plan_paths.task_body_text`
   on purpose and that this test pins both normalizers.

Step 9 (Post-Implementation) archives each child after its review. The parent
is archived when the last child lands.
## Verification

- `python3 -m pytest tests/test_plain_words_store.py`, which covers the cases
  listed under child 1;
- `bash tests/test_archive_plain_words_prune.sh`;
- `bash tests/test_setup_git.sh`;
- `bash tests/test_install_upgrade_dirty_baseline.sh`;
- **caller-site check (step 7 propagated the record token):**
  `grep -rn -- '--expect-basis' aiplans/p2524_cached_plain_words_task_description.md aiplans/p2524/p2524_2_*.md aitasks/t2524/ .claude/skills/aitask-shadow/ .aitask-scripts/`
  returns nothing.
  - The scope is every document that gives a consumer an executable
    `observe` call (the parent plan's shared contract, child 2's plan and
    task, the t2524_5 checklist, the shadow skill) plus the code.
  - This plan (`aiplans/p2524/p2524_1_*.md`) is excluded on purpose. Its
    migration notes (step 7), this check and the `## Risk` section name the
    old flag; those are the only allowed references.
  - Step 7's edits to the other documents state the new flag without
    mentioning the old one;
- `bash tests/test_archive_scratchpad_prune.sh` (the archive script changed
  next to its call sites);
- shellcheck;
- the allowlist audit.

## Risk

### Code-health risk: medium
- **Evidence-model complexity.** The known-evidence rule (accounting rules (a),
  (b) and (c), the latest item per kind, known-draft reuse in `inputs`) is a
  small state machine that a later edit can break in a way that reads "fresh"
  when it should not.
  - Every rule clears evidence only on positive comparison (an equal path, an
    equal digest, an authoritative file) or on a code-verifiable source
    transition (a gone draft replaced by an existing one).
  - No time ordering, failed lookup or user statement clears anything. Errors
    therefore lean towards "stale" or "unknown".
  - The store holds fingerprints only, never plan text, so no plan bytes have
    to travel between verbs.
  - It is kept in one function in `plain_words_store.py` and documented once
    in `aidocs/framework/plain_words_store.md`.
  - Every accounting rule and every carry-forward ordering above has a named
    test in child 1.
  - The verification round added three rules: the record token on `observe`,
    `KEPT_COMPLETE` on `save`, and the read-only `DRAFT_STATUS` report. Each
    one only refuses or reports; none clears evidence. Each has its own named
    test, and the observe guard also has a pre-fix control.
  - severity: medium
  - → mitigation: none beyond the child 1 test matrix and the aidocs page
    (both are deliverables, not optional)
- **Contract drift across copies.** The contract is copied into the parent
  plan, the child 2 plan and task, and the t2524_5 checklist. A copy left on
  `--expect-basis` would make child 2 call a flag the helper no longer
  accepts.
  - Step 7 updates every copy in one commit before the code.
  - The scoped caller-site check in Verification must come back empty
    afterwards.
  - severity: low
  - → mitigation: none (step 7 + the caller-site check)
- **Archival path.** The new helper touches `aitask_archive.sh`, which runs on
  every task completion, so a prune failure must stay best-effort (`|| true`,
  as `prune_scratchpad` does).
  - severity: low (residual — addressed by inline post-phase
    archive_prune_failure_test)
  - → mitigation: inline post-phase archive_prune_failure_test
- **Setup/upgrade `.gitignore` drift (found at verification).** The rule is
  written by two routes from one group table. A missed site leaves
  upgraded-only projects tracking `.aitask-plainwords/`.
  - The existing parity check (27h) and the upgrade baseline test catch it,
    provided the new helper is listed in `UPGRADE_COVERED` and the rule in
    `UPGRADE_RULES`. Both are now explicit steps of the Setup bullet.
  - severity: low
  - → mitigation: none (existing tests, made explicit in the plan steps)

### Goal-achievement risk: low
- **Normalizer behaviour.** The fresh/stale table may drift from what users
  consider a change.
  - severity: low (residual — addressed by inline post-phase
    digest_coupling_pin)
  - → mitigation: inline post-phase digest_coupling_pin
- **Text not written from `inputs`.** Only the skill text (t2524_2) makes a
  producer write from the `inputs` output. A non-matching basis saves as stale
  or is refused, so the residual is text quality, not a wrong verdict.
  - severity: low
  - → mitigation: issued_basis_token

### Planned mitigations
- timing: post-phase | name: archive_prune_failure_test | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: archival-path prune failure (code-health) | desc: archival completes when the plain-words prune fails; pre-fix control without `|| true`
- timing: post-phase | name: digest_coupling_pin | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: normalizer fresh/stale drift (goal-achievement) | desc: table test pinning fresh/stale per edit kind (checkbox ticks fresh, Post-Review Changes stale) plus relations normalize_plan unchanged
- timing: after | name: issued_basis_token | type: enhancement | priority: low | effort: medium | inline_risk: low | added_complexity: medium | addresses: shadow ignoring `inputs` (goal-achievement) | desc: narrowed guarantee — `save` accepts only a basis the helper issued for this task incarnation, proving an `inputs` call preceded the save (never that the text was composed from its output); acceptance starts by weighing the issued-token state against that narrower benefit, and closing with that analysis and no code is an accepted outcome | created: t2588

## Final Implementation Notes

- **Actual work done:** every step of the plan.
  - `lib/plain_words_store.py` holds the store: normalizers, both tokens, the
    record, `known_and_unaccounted()` (the one K/U function), `evaluate()`
    (the staleness table), the five verbs and `read_entry`.
  - `aitask_plain_words.sh` is the `require_ait_python` wrapper.
  - `prune_plain_words` is called next to each of the five `prune_scratchpad`
    calls in `aitask_archive.sh`.
  - The `plainwords` `.gitignore` group is in setup and the upgrade path, with
    the repo `.gitignore` entry and all setup-test lists (`HELPERS`, `FAILING`,
    `UPGRADE_COVERED`, `PINS`, the "ten" comment, `UPGRADE_RULES`).
  - Allowlist entries were added at all 5 touchpoints.
  - New page `aidocs/framework/plain_words_store.md`, with a pointer from
    `shadow_agent.md`.
  - New tests: `tests/test_plain_words_store.py` (55 cases, including the
    digest_coupling_pin table) and `tests/test_archive_plain_words_prune.sh`
    (8 cases, including archive_prune_failure_test and its pre-fix control).
  - Step 7 propagation was committed first, before the code.
- **Deviations from plan:**
  - *Not stdlib only.* `created_at` is read through `task_yaml.parse_frontmatter`
    (PyYAML, imported lazily), the same reader relations uses, so the
    incarnation string matches relations' convention. The board already
    imports PyYAML, and the PyPy venv has it (checked), so child 3's import
    under PyPy is unaffected.
  - *Edge-trimmed digests.* The task and plan normalizers fold CRLF and drop
    blank lines at the edges, as `relations_schema.normalize_body` does. The
    digest_coupling_pin table found the need: cutting `## Inbox` or
    `## Gate Runs` leaves the blank line that separated it, and without the
    trim an appended note read `task_changed`.
  - *Answers the contract left implicit:*
    - `inputs` prints `NO_TASK` for a missing task and `READ_ERROR:<msg>` (exit
      0) when the task or the plan exists but cannot be read;
    - `save` refuses non-UTF-8 text as `BAD_TEXT:encoding`;
    - `prune` refuses a store root that is not a directory (exit 4); only a
      missing root answers `PRUNED:absent`.

    All three are documented in the aidocs page.
- **Issues encountered:** two fixture mistakes in my own tests.
  - A box border's title text is real capture content, so the re-wrap fixture
    lost the title.
  - Because of inputs' plan-source precedence, a partial-capture basis over a
    draft or file record must be one taken before that record existed.
- **Pre-fix controls (one-off, not shipped).** Run against scratch copies of
  `plain_words_store.py`:
  - (i) **basis-only guard** (the revision check removed): 5 tests fail —
    record_token_covers_observations, revision_is_never_reused,
    noop_confirmation_rotates_revision, draft_appears,
    calls_that_change_nothing_keep_the_revision;
  - (ii) **no-op confirmation writes nothing**: 2 tests fail —
    noop_confirmation_rotates_revision, screen_only_plan_revision.

  The archive pre-fix control (`|| true` removed) ships as Case 8 of the
  archive-prune test.
- **Verification run:** all passed, with nothing new from any linter.
  - Test suites:
    - store tests 55/55;
    - archive-prune 66/66;
    - `test_archive_scratchpad_prune.sh` 42/42;
    - `test_setup_git.sh` 783/783;
    - `test_install_upgrade_dirty_baseline.sh` 206/206;
    - `test_helper_whitelist_coverage.sh` 15/15;
    - five neighbouring archive suites (folded, no_overbroad_add,
      shadow_prune, obsolete, carryover) all pass.
  - Checks:
    - `audit-helper-whitelist aitask_plain_words.sh` is silent (control: an
      unlisted helper reports `MISSING:` at each touchpoint);
    - the caller-site `--expect-basis` grep is empty;
    - shellcheck: no new findings against HEAD;
    - pyflakes: clean.
- **Step 8 review round (8 concerns, all verified valid and addressed).**
  Concerns 1–5 were reproduced against the pre-fix code with a scratch
  script before any change.
  1. *Lookup failures read as absence* (glob swallowed `EACCES`). Task and
     plan lookups now use `archive_iter.checked_glob`. A directory that cannot
     be listed reads `unknown` / `read_error`, and `inputs` / `save` /
     `observe` answer `READ_ERROR:`. `save` no longer answers `ARCHIVED` for an
     unreadable task.
  2. *Failed lookup erased a draft.* `draft_state()` is now three-state:
     exists, gone (only `ENOENT` / `ENOTDIR` or a non-regular file), or error.
     Rule (b) accounts only for a gone draft, so an error preserves the
     evidence.
  3. *Unreadable draft bytes.* `read_draft()` / `draft_digest()` return a
     state.
     - `evaluate` reads `read_error`, not `plan_changed`.
     - `inputs --plan-draft` answers `READ_ERROR`, even with an externalized
       plan, so there is no false `DRAFT_STATUS:differs`.
     - A known unreadable draft is `KNOWN_PLAN_UNAVAILABLE:draft`.
     - `observe` answers `READ_ERROR` (no crash, no write).
  4. *Numeric-prefix parent names.* The child-number exclusion was dropped for
     top-level lookups: children live in subdirectories. Relations needs the
     exclusion only for flat archive bundles.
  5. *YAML header by prefix.* The header now needs exact `---` delimiter
     lines.
  6. *Lock created through a symlinked root.* `TaskLock` checks the store
     root and `.locks` before creating anything, and opens the lock with
     `O_NOFOLLOW`. A follow-up disposition, low effort, done here.
  7. *Verdict read task files with no record.* `record_verdict` loads the
     record first. A follow-up disposition, done here.
  8. *Vacuous file-clearing branch* in `test_observation_persistence`. It now
     builds a real pending observation (prune, `none` save, `OBSERVED:draft`)
     and asserts it before the file save clears it.

  New regression tests are in the `TestFailedLookups` class (8 cases): store
  suite 63/63. Mutant controls, one-off and not shipped:
  - gone-on-error fails `test_draft_behind_an_inaccessible_dir_is_kept`;
  - ignored glob errors fail `test_unreadable_plan_dir`;
  - the prefix header fails `test_markdown_rule_is_not_a_yaml_header`.

  New answers for consumers: `READ_ERROR` from `save` and `observe`, and from
  `inputs` for an unreadable `--plan-draft`. They were carried into the
  consumer copies in the second round (item 7 below).
- **Second Step 8 review round (7 concerns, all verified valid and
  addressed).** Read failures are now uniformly a `ReadFailure` → `READ_ERROR`
  with nothing written.
  1. `save` / `observe` ignored plan read errors: an outage turned
     `KEPT_NEWER` into `SAVED`, and `observe` rotated the revision. Both now
     call `require_readable(live)`. `save` also refuses when the existing or
     the incoming verdict has `read_error`, which widens the reported case to
     unreadable drafts behind the decision.
     `test_draft_behind_an_inaccessible_dir_is_kept` was tightened
     accordingly: during the outage the save is refused and the record is
     byte-identical; afterwards the kept draft still gives `KEPT_NEWER`.
  2. `_resolve_draft_arg` used `isfile`. It now keeps the usage errors (not
     `.md`, a symlink, positively missing) and raises `READ_ERROR` for an
     unreachable draft.
  3. An observed draft that exists but cannot be read adds `read_error` (other
     reasons kept).
  4. `load_record` used `lexists`. It is now `lstat`-based, three-way
     (absent / error / unreadable), and an access failure is
     `unknown` / `read_error`.
  5. The lock and every file read are opened `O_NONBLOCK` and checked
     `S_ISREG` on the descriptor. A FIFO at the lock path now exits 4 in well
     under 3 s. The same class was fixed for the record, task, plan and draft
     reads: a FIFO there could block too.
  6. `inputs` reads a known draft only in the fallback branch, and `show` uses
     the lazy verdict.
  7. The consumer contract copies were updated: the parent plan (child 2
     section plus a new post-approval addition), child 2's plan (verb summary
     and refusal handling) and child 2's task. This replaces the proposed
     note.

  Regression tests: 8 more cases in the `TestFailedLookups` class; the store
  suite is 70/70. One-off mutant controls each fail exactly their target
  tests:
  - save ignoring read errors fails 2;
  - a blocking lock open fails `test_fifos_fail_fast`;
  - an `lexists`-style record lookup fails
    `test_record_dir_unreadable_is_not_absent`;
  - no observed-draft read fails `test_observed_draft_that_cannot_be_read`;
  - the original `isfile` argument check fails
    `test_draft_arg_in_an_unsearchable_dir`.
- **Third Step 8 review round (4 concerns, all verified valid and
  addressed).**
  1. The non-blocking `_read_text` decoded bytes directly and lost the
     newline translation that text-mode `open` gave. The frontmatter parser
     expects LF, so a CRLF task read an empty `created_at`: its identity
     changed on conversion, and a recreated child read fresh and accepted the
     old basis. `_read_text` now folds CRLF and a lone CR to LF after
     decoding, keeping the non-blocking regular-file checks.
  2. An unreadable observed draft on a `none` / `capture` record made the
     verdict `read_error` even after a readable plan was externalized, so
     `save` refused the authoritative file basis. An observed draft is now
     read only while no plan is externalized: rule (a) makes the file
     authoritative, so the observation is not an input of the verdict. The
     inaccessible-plan refusal is unchanged.
  3. That read check was confined to the `capture` / `none` branch. It now
     applies to every basis kind (one check, next to `plan_source_gone`), so a
     draft-based record carrying an unreadable other-path observation reads
     `unknown` with `plan_changed` and `read_error`, and a delayed `none` save
     answers `READ_ERROR` and writes nothing.
  4. `tests/test_archive_plain_words_prune.sh` failed under attended Codex
     (`CODEX_THREAD_ID` set): the fixture lacked `aitask_gate.sh`, which the
     archive's approval guard calls, and a missing gate script reads as a
     blocked approval (exit 2 at case 1). The real script is now copied in;
     the suite passes with and without `CODEX_THREAD_ID`.

  Regression tests: four more store cases (CRLF identity, CRLF child-number
  reuse, the authoritative-file recovery, the draft record with an unreadable
  other draft); the store suite is 74/74. Pre-fix control: all four failed
  against the code before this round, and the archive suite exited 2 under
  `CODEX_THREAD_ID` before the fixture change.
- **Fourth Step 8 review round (2 low concerns, both verified and
  addressed; no verdict change).**
  1. The aidocs "Lookups" bullet now says that once a plan is externalized the
     observed draft's existence, contents and readability no longer affect the
     verdict, while an already-recorded path difference on a `draft` record
     still gives `plan_changed` until a refresh (as the staleness table and
     `test_unreadable_other_draft_on_a_draft_record` pin).
  2. `evaluate`'s `capture` / `none` branch no longer looks up the observed
     draft when the externalized plan has already established
     `plan_appeared`. New test
     `test_externalized_plan_skips_the_observed_draft_lookup` counts the
     lookups (none with a plan, at least one without); a one-off mutant
     without the guard fails exactly that test. Store suite 75/75.
- **Notes for sibling tasks:**
  - `read_entry(root, task_id)` never raises, and `root` must be explicit
    (child 4: `_root_for_snap`).
  - Render `Entry.text` as plain text.
  - The stale reasons and refusal names are exactly those in the aidocs page.
