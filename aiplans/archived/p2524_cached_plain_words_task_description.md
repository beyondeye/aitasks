---
Task: t2524_cached_plain_words_task_description.md
Base branch: main
Output branch: main
---

# Plan — t2524: Cached plain-words task description

## Context

The shadow's `>t` ("the task in plain words",
`.claude/skills/aitask-shadow/task-summarize.md`) is used at the start of most
shadow sessions, but its output lives only in the shadow pane's scrollback.

This task saves that description per task and marks it out of date when its
inputs change. It also shows the description in the minimonitor, the board task
detail and the trails task detail, with no agent running. t2525_2 (sitrep
harvest assessment) writes through the same store.

## Decisions

These were confirmed with the user on 2026-12-15, on top of the task's
2026-12-14 decisions.

1. **Store: local and git-ignored.** Records live in
   `.aitask-plainwords/<task_id>/record.json` at the project root. The id is
   bare; a child is `<p>_<c>`.
   - The lifecycle copies the scratchpad store
     (`.aitask-scripts/aitask_scratchpad_store.sh`).
   - Nothing is committed or synced. Another machine regenerates the text on
     its first `>t`.
   - Every reader on the host (board, trails, minimonitor, sitrep) reads it
     without an agent.
2. **The progress paragraph is never cached.** The record holds only the goal,
   the visible change and the approach. The shadow writes "roughly how far
   along" live each time it runs `>t`.
3. **The task is split into 4 children** (listed below).
4. **Text is written on first request, then cached.** A stale entry stays
   visible with an "out of date" mark. Nothing regenerates it automatically.
   Only a user request, or a sweep (t2525_4), does.
5. **One procedure for every shadow agent.** The Codex and OpenCode shadow
   variants are rendered from `.claude/skills/aitask-shadow/` by
   `aitask_skill_render.sh`; the rendered Codex `task-summarize.md` is
   byte-identical to the Claude source. So child 2 reaches every agent in one
   commit, and no other-agent port is deferred.
   - The project's default shadow is Codex (`codeagent_config.json`:
     `shadow: codex/gpt6_2_sol`), so child 2 verifies `>t` and `>tr` live under
     that default, launched with `e`.
   - Child 2 also verifies a Claude shadow chosen with `E`. That is the
     explicit fallback route, which the surface hints can name if a Codex run
     cannot save.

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
- **Record token:** a percent-encoded
  `pwr1|<task_id>|<task_created_at>|<revision>`.
  - `<revision>` is the record's `revision` field: a fresh random 128-bit hex
    id written on **every** write of the record. That covers every `save`, and
    every `observe` that writes, including every successful
    `OBSERVE_CONFIRMED`, even one with no observation to clear.
  - It is not a hash of the contents: a content hash comes back when the
    evidence returns to an earlier state (C1 → C2 → C1). A revision is never
    reused, and a confirmation is new evidence that any capture taken before
    it is older.
  - Only calls that change no evidence keep the revision: `OBSERVE_UNCHANGED`,
    every refusal and every `OBSERVE_SKIPPED`, and every refused save.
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
  - **When an externalized plan also exists**, the precedence does not change:
    the file is used and `PLAN_SOURCE:file` is printed. `inputs` additionally
    prints `DRAFT_STATUS:same|differs`, comparing the draft and the file with
    the plan normalizer (the file's YAML header and ticked checkboxes do not
    count). With no externalized plan the line is not printed. This is a
    read-only report: nothing is stored and no draft is tracked. It compares
    the live draft with the saved file only, and says nothing about what an
    existing entry was built from.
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
  3. `BAD_BASIS:<why>`, checked in this order:
     - `grammar`: the token is malformed;
     - `task`: the token's task id is not `<id>`;
     - `incarnation`: the token's `task_created_at` is not the live task's.

  **"The existing record" in steps 3a-5 means a valid record of the live
  incarnation.** A record from another incarnation (a reused child number still
  on disk) reads `absent`: it contributes no `K`, triggers neither
  `KEPT_COMPLETE` nor `KEPT_NEWER`, and is replaced. An unreadable record is
  treated the same way: its evidence cannot be read, and a save is the way out
  of that state.
  3a. `KEPT_COMPLETE` (writes nothing) when the incoming basis is a **partial**
     capture and the existing record's own basis plan is a `file`, a `draft`
     or a **complete** capture, whatever that record's state. A summary built
     from a complete source is never replaced by one built from a plan only
     partly visible. The record keeps its text, its observations and its
     verdict (for example `unknown` / `plan_unverifiable` after a partial
     observation) until a comparable source arrives: an `observe` of a
     complete capture, or a save from a draft or from the externalized file.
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
- It checks `--expect-record` in this order: `BAD_RECORD:grammar`, then
  `BAD_RECORD:task`, then `BAD_RECORD:incarnation`.
- Under the lock it refuses with `OBSERVE_SKIPPED:no_record` when no record of
  the live incarnation can be read, and with `OBSERVE_SKIPPED:record_changed`
  unless the stored record's token still equals `--expect-record`. The token
  changes on every evidence write, clears and confirmations included, so a
  delayed observe from a stale read is skipped instead of confirming an old
  capture.
- **Producer rule (the store cannot check it):** read the record token
  (`show` or `inputs`) **before** taking the capture or reading the draft that
  is observed.
- Then the new item is recorded as evidence. The helper normalizes captures
  with the capture normalizer below. It never regenerates the text.
  - A draft with the same path as a `draft` basis → `OBSERVE_UNCHANGED`. Code
    re-hashes that file anyway.
  - A complete capture whose digest equals a complete `capture` basis →
    `OBSERVE_CONFIRMED`. The latest screen look shows the basis is current, so
    any stored capture observation is cleared. The record is written in both
    cases, with a new revision, even when there was no observation to clear.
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

## Children

### t2524_1 — store and helper

- **Store code:** `lib/plain_words_store.py` and `aitask_plain_words.sh`, per
  the contract above. A fcntl lock at `.aitask-plainwords/.locks/<id>.lock`,
  outside the store dir, as in the scratchpad store.
- **Archival:** a `prune_plain_words` in `aitask_archive.sh`, called next to
  every `prune_scratchpad` site:
  - parent;
  - child;
  - both folded-task branches;
  - parent-after-last-child.
- **Setup:** `setup_plain_words_gitignore` in `aitask_setup.sh`, plus the rows
  in `tests/test_setup_git.sh` and the `.gitignore` entry.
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
    with the old token gets `BAD_BASIS:incarnation`;
  - **cross-task token:** take two tasks `t1_2` and `t1_3` with the **same
    `created_at` and byte-identical bodies**. `save 1_3` with `t1_2`'s basis
    token gets `BAD_BASIS:task`, and `observe 1_3 --expect-record` with
    `t1_2`'s record token gets `BAD_RECORD:task`. Nothing is written;
  - **draft appears:** a `none` record, then a draft is observed. Every reader
    gets `stale` with `plan_appeared`. `observe` with an old
    `--expect-record` is skipped;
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
  - a malformed record reads `unknown`;
  - a read across roots.

### t2524_2 — shadow `>t` / `>tr`, one procedure for all agents

Rewrite `task-summarize.md`. Every branch starts by resolving the task id and
running `show`.

**Readback rule.** What the shadow prints as the description, its state and its
reasons comes from a `show` run **after** the last write attempt: a `save` (any
outcome) or an `observe` (any outcome). It never announces a verdict it
inferred from its own request. So:
- a stale basis saved as stale is reported as out of date;
- a lost `KEPT_NEWER` race shows the winning text;
- an `OBSERVE_SKIPPED:record_changed` shows whatever the other writer left.

This is what keeps the shadow agreeing with the board.

**Unsaved fallback.** This is the one case where the shadow prints its own
generated text. All three conditions must hold:
- generation succeeded;
- `save` failed **transiently**: exit 3 `LOCK_BUSY`, exit 4 write error,
  `READ_ERROR:<msg>` (a read the store's decision needs failed; nothing was
  written), `TOO_LARGE` after one shortened retry, or no structured output;
- the readback `show` has **no usable entry**: `absent`, or `unknown` with
  `record_unreadable` / `read_error`.

The shadow then prints the generated explanation under a clear
"**Not saved** — `<reason>`; the next `>t` will try again" label and reports the
failure. When the readback has a usable record, the readback rule still
applies, with one line saying the new save failed.

**Refusals are respected, never bypassed:**
- `ARCHIVED`: say the task was archived and the description was not kept.
- `BAD_BASIS:task` / `BAD_BASIS:incarnation`: say the id now names a different
  task, print no generated text (it may describe another incarnation), and
  offer `>tr`.
- **Read failures** (`NO_TASK` / `READ_ERROR` from `inputs`, `READ_ERROR` from
  `save` or `observe`) are never generation material and never a completed
  write; the full handling is in child 2's plan and in the post-approval
  addition below.

- **Any existing entry, whatever its state (fresh, stale or unknown):**
  - **Plan check.** Run this when no externalized plan exists and the recorded
    plan source is `none` or `capture`, or the record carries a capture
    observation. First read the `RECORD:` token from `show`, before the
    ladder takes its capture or reads its draft. Then run the existing
    plan-source ladder (`round-preamble.md` §6): exactly one draft path on the
    deep capture, else the delimited on-screen plan. Then call
    `observe --expect-record <RECORD>` when the ladder found:
    - any plan, for a `none` record;
    - a draft file, for a `capture` record;
    - a delimited capture, for a `capture` record. It goes on stdin, plus
      `--partial` when the heading check failed. The helper compares it with
      the stored capture: confirmed, unchanged, changed or unverifiable.
      `OBSERVE_CONFIRMED` is how a record recovers once the original complete
      plan is seen again after a changed or partial observation.

    A `draft` record needs no check: code re-hashes its file. When the ladder
    finds nothing, call nothing. A failed lookup is not evidence.
  - Never regenerate here.
  - Then run `show` again (readback rule) and print its text with its state and
    reasons. `plan_source_gone` reads as: "the plan this was based on no longer
    exists, so whether this is still current cannot be checked".
  - Add the live progress paragraph and offer `>tr`.
- **No entry, or `>tr`:**
  - **One capture for both calls.** When the ladder's result is a delimited
    capture (rung 3), write it once to a temporary file (`mktemp`), and pipe
    that same file into `observe` and into `inputs`. The observation and the
    generation then describe the same bytes. Remove the file at the end.
  - **On `>tr` for an existing entry, run the plan check above first**,
    whatever the entry's state, exactly as an ordinary `>t` would. This
    matters for a screen-only plan revised from C1 to C2 followed by a direct
    `>tr`: the C1 record still reads `fresh`, and without the observation a C2
    save would be answered `KEPT_NEWER`. Observing C2 first makes
    `K = {C2}`, which the C2 save then accounts for.
    - On `OBSERVE_SKIPPED:record_changed`, another writer saved after this
      shadow read the record. **End this refresh attempt.** Do not retry
      `observe`, and do not run `inputs` or `save`: this shadow's capture may
      be older than the record that won, and retrying it would mark the winner
      stale and let an older description overwrite it.
    - Run `show`, then print the winning record's text, state and reasons
      (readback rule), with one line: "another description was saved while
      this one was being prepared; showing that one — `>tr` again to refresh
      from the current screen".
    - Add the live progress paragraph and stop.
  - Then run `inputs`, with the plan-source flag from the ladder.
  - Rung 1 needs no flag (`file`).
  - Rung 2 passes `--plan-draft <path>`.
  - Rung 3 pipes the delimited capture segment on stdin with `--plan-capture`,
    plus `--partial` when the heading check failed.
  - **The ladder found nothing:** pass no flag. `inputs` reuses a known draft
    that still exists (`known=yes`).
  - **`inputs` reports `KNOWN_PLAN_UNAVAILABLE:<kind>` while an entry exists:**
    the plan the saved description was built from cannot be re-read (a capture
    that scrolled away, or a draft that is gone). **Do not regenerate and do
    not save.** Keep the existing explanation:
    - run `show`, print its text, state and reasons (readback rule);
    - add one line: "the plan this description was built from is not visible
      from here, so the saved description is kept. Bring the plan back on
      screen, or wait until it is saved to a file, and `>tr` again";
    - add the live progress paragraph.

  Otherwise, write the paragraphs from that output only, then `save --basis`.
  - Whatever the result (`SAVED`, `KEPT_NEWER`, a refusal), run `show` and
    print **its** text, state and reasons (readback rule). Name a `KEPT_NEWER`
    in one line ("another description written meanwhile was kept").
  - Then add the live progress paragraph.

Other changes in this child:
- Add `>tr` to the SKILL.md.j2 shortcode list. (`>tr` is free; two-letter codes
  already sit beside one-letter ones, as with `>q`/`>qd`.)
- Re-render the variants for **claude, codex and opencode**
  (`aitask_skill_render.sh`). Regenerate the shadow goldens under
  `tests/golden/` and run `aitask_skill_verify.sh`.
- Update `shadow_agent.md` and the website shadow docs.
- **Live acceptance under the actual default config:**
  - a Codex shadow via `e`: the first `>t` saves, the second `>t` prints the
    saved text, and `>tr` regenerates;
  - the same with a Claude shadow chosen via `E`.

  If the Codex run cannot save (sandbox or allowlist), the board, trails and
  minimonitor hints name the `E` → Claude route, and a follow-up task is
  created for the Codex gap.

### t2524_3 — board and trails display

- **Board** (`TaskDetailScreen`, `board/board_detail_screen.py`):
  - a `Collapsible` "Plain words" `meta-section`, placed just before
    `#md_view`;
  - the title carries the state, e.g. "Plain words — out of date";
  - the body is `Static(Content(text))`;
  - the section is absent when there is no entry or the incarnation differs,
    like the plan-approved marker.
- **Trails** (`TrailDetailScreen._sections()`, `board/board_trail_view.py`):
  - a block after `_task_header()`, built with plain `Text.append`;
  - the host passes the entry in (rule C2), and the block never inlines the
    task body.
- **Tests:** follow `tests/test_board_detail_gates_section.py` and the
  `_sections().plain` tests in `tests/test_board_bytrail_view.py`. Cover a
  bracket in the text rendering literally.
- Update the board and trails docs.

### t2524_4 — minimonitor key `w` ("words")

- `w` is free in both monitor and minimonitor.
- `action_show_plain_words` follows `action_open_scratchpad`:
  1. get the snapshot;
  2. resolve the task id and validate it;
  3. resolve the root with `_root_for_snap(snap)`;
  4. call `read_entry` in a worker.
- The view is a `GuardedModalScreen` sized for 40 columns, modelled on
  `HarvestResultDialog`.
- With no entry, it notifies with `markup=False`: "no saved description — open
  a shadow (`e`) and type `>t`".
- **Key band:** add a `HintSeg` on band line 7 (`c:concerns p:pick w:words`)
  within the 10-row and 38-cell budgets, plus a `KEY_HELP` entry.
- Update the minimonitor reference and how-to docs.
- Offer a manual-verification sibling for the live surfaces at the child
  checkpoint.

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

## Post-approval addition (2026-12-17): saved text layout

Added at the child checkpoint, after a GPT-6.3 Astra shadow's `>t` output was
reviewed: it used a Markdown heading, bullets and its own labels, which the
plain-text surfaces would show literally. The stored text now has a fixed
layout — `Goal:`, `What changes:`, `Approach:` (only with a plan), plain
paragraphs, no Markdown — and `save` refuses a heading or a code fence
(`BAD_TEXT:heading|fence`, after `EMPTY`/`TOO_LARGE`). The plan-source line,
the progress paragraph and the follow-up offers stay live. Details:
`aiplans/p2524/p2524_1_*.md` and `aiplans/p2524/p2524_2_*.md`, "Saved text
layout". Sitrep (t2525_2) writes the same layout.

## Post-approval addition (2026-12-18): contract changes from the t2524_1 verification

Raised in four review rounds while verifying t2524_1's plan, all confirmed and
folded into the "Shared contract" above. The full rationale and the store's
tests are in `aiplans/p2524/p2524_1_plain_words_store_and_helper.md`; child 2's
consumer side is in its own plan.

- **Record token:** `show` and `inputs` print `RECORD:<token>`
  (`pwr1|<task_id>|<task_created_at>|<revision>`), and `observe` takes it as
  `--expect-record`. The revision is random and rotates on every evidence
  write, clears and confirmations included, so a delayed observe from a stale
  read is skipped. Producers read the token before taking the capture they
  observe.
- **`KEPT_COMPLETE`:** a partial-capture basis never replaces a record built
  from a complete source; the complete summary and its mark stay until a
  comparable source arrives.
- **Live incarnation only:** `save` ignores a record of another incarnation
  (or an unreadable one) for `K`, `KEPT_COMPLETE` and `KEPT_NEWER`.
- **`DRAFT_STATUS:same|differs`:** a read-only line of `inputs --plan-draft`
  when an externalized plan also exists (precedence unchanged). Child 2 uses it
  for a targeted check: while a revision is being drafted it keeps the entry
  under its own source, adds a separate warning, and defers `>tr`.

## Post-approval addition (2026-12-18): read failures, from the t2524_1 review

Found in the Step 8 review of t2524_1 and implemented in the store. A read
that fails is never taken as an absence, and a verb whose answer depends on
it writes nothing:

- **`inputs`** answers `NO_TASK` (no active task file) or `READ_ERROR:<msg>`.
  The second covers a task, plan, lookup directory, record or `--plan-draft`
  file that cannot be read. Neither carries a basis or text, so nothing may be
  generated from it. A saved draft that cannot be re-read is never used; it is
  reported as `KNOWN_PLAN_UNAVAILABLE:draft`.
- **`save`** answers `READ_ERROR:<msg>` when the task, the externalized plan,
  the record, or a draft that the existing or the incoming verdict reads cannot
  be read. Nothing is written, and it is not a completed save: producers read
  back, and the shadow's unsaved fallback treats it as transient. (Without
  this refusal an outage would make a fresh record look replaceable.)
- **`observe`** answers `READ_ERROR:<msg>` for an unreadable task, plan,
  record or observed draft. Nothing is written and the revision is unchanged;
  the shadow ends that attempt as for `OBSERVE_SKIPPED:record_changed`.
- **Verdicts** read `unknown` / `read_error` for an unreadable lookup
  directory, record, draft basis or observed draft. Other established reasons
  are kept. Only a positively missing draft is "gone". An observed draft is read
  only while no plan is externalized, for every basis kind: once a plan is
  externalized it is authoritative (rule (a)), so an old unreadable
  observation never blocks a save from the file.

Child 2's plan and task carry the consumer handling. Sitrep (t2525) also
consumes `inputs` / `save`, and its inbox note already says to check the
shipped helper for the final answer names (`aidocs/framework/plain_words_store.md`).

## Verification

- **t2524_1:**
  - `python3 -m pytest tests/test_plain_words_store.py`, which covers the cases
    listed under child 1;
  - `bash tests/test_archive_plain_words_prune.sh`;
  - `bash tests/test_setup_git.sh`;
  - shellcheck;
  - the allowlist audit.
- **t2524_2:**
  - `aitask_skill_verify.sh` and the regenerated goldens for all three agents;
  - the live runs under Codex (`e`) and Claude (`E`) described in child 2;
  - a no-plan record, then a draft appears on the followed screen, then `>t`
    reports it out of date and `aitask_plain_words.sh show <id>` returns
    `stale` with `plan_appeared`. This checks the shared reader verdict, not a
    TUI;
  - a followed agent whose plan exists only on screen: `>tr` saves a
    description whose approach paragraph reflects that plan, with
    `PLAN_SOURCE:capture`. Then revise one step of that on-screen plan; the
    next `>t` reports `plan_changed`, and `show` agrees;
  - **readback agreement:**
    - edit the task file between `inputs` and `save` during a `>tr`: the shadow
      prints the saved text as out of date (`task_changed`), and `show`
      reports the same;
    - change the record between the shadow's `show` and its `observe` (another
      writer saves first): the shadow reports `OBSERVE_SKIPPED` and prints the
      other writer's state, not "a plan appeared". Fixture-driven: two
      sequential CLI calls, no live race needed;
  - **first-save failure:** on a task with no entry, hold the per-task lock
    (`flock .aitask-plainwords/.locks/<id>.lock sleep 60` in another pane)
    during `>t`. The shadow prints the explanation labelled "Not saved —
    lock busy", and a following `>t` without the lock saves it. Repeat with the
    store dir made read-only (`chmod a-w`): the label reads "write error";
  - **refusal respected:** a `>tr` on a task archived between `inputs` and
    `save` prints the archived message and no generated text;
  - **capture recovery end to end through ordinary `>t` requests:** a
    followed agent with a screen-only plan:
    1. `>tr` saves it as a complete capture, then `show` returns `fresh`.
    2. Revise one step on screen, then `>t` returns `stale` / `plan_changed`.
    3. Restore the original plan text on screen, then `>t` reports
       `OBSERVE_CONFIRMED`, and `show` returns `fresh`.

    Repeat with step 2 producing a partial capture (shrink the scroll window so
    the heading check fails): `unknown` / `plan_unverifiable`, then step 3
    recovers to `fresh`;
  - **revised capture refresh:** after step 2 above (`stale` /
    `plan_changed`), `>tr` with the revised plan on screen saves from it. `show`
    returns `fresh`, with no leftover observation;
  - **direct capture refresh (no intervening `>t`):**
    1. `>tr` saves a screen-only plan C1, and `show` returns `fresh`.
    2. Revise one step on screen (C2).
    3. Immediately `>tr`, with no `>t` in between.

    The shadow observes C2 first, then saves. The new description reflects C2,
    and `show` returns `fresh`, with no leftover observation and no
    `KEPT_NEWER`;
  - **another writer wins during a direct refresh** (fixture-driven:
    sequential CLI calls standing in for the two writers, no live race
    needed):
    1. a fresh C1 record exists;
    2. the shadow's `>tr` reads `show` (record token T0 of the C1 record) and
       captures C2;
    3. another writer then follows the same direct-refresh path: it runs
       `observe` C3 with T0, then saves a C3-based record. The
       fixture asserts `show` returns `fresh` with basis C3 before going on.
       Without that observe, the C3 save would itself get `KEPT_NEWER`;
    4. the shadow's `observe` C2 `--expect-record` T0 gets
       `OBSERVE_SKIPPED:record_changed`.

    The shadow runs no further `observe`, `inputs` or `save`. It prints the
    C3 record. `show` returns the C3 record, byte-identical and `fresh`, with
    no C2 observation on it;
  - **scrolled-out plan:** after step 1 above, scroll the plan out of the
    capture window (enough later output), then `>tr`. The ladder finds nothing,
    and `inputs` reports `KNOWN_PLAN_UNAVAILABLE:capture`. The shadow keeps the
    saved description, prints it with the "not visible from here" line, and
    saves nothing. `show` still returns `fresh`, with the record
    byte-identical;
  - **missing draft through the shadow entry point:**
    1. a draft-based record;
    2. the draft file is deleted;
    3. a `none` save through the CLI, standing in for sitrep, carries it;
    4. `>t` prints the text as `unknown` / `plan_source_gone`;
    5. `>tr` with no plan on screen keeps it, with `KNOWN_PLAN_UNAVAILABLE`;
    6. `>tr` with a new draft on screen saves from that draft, and `show`
       returns `fresh`.

    No abandonment question is asked at any step.
- **t2524_3 and t2524_4:**
  - the board and trails tests;
  - `tests/test_minimonitor_key_hints_modes.py`;
  - the row-budget tests;
  - `check_links.py --build` after the docs edits.
- **t2524_3:** a fixture record whose `show` verdict is `stale` /
  `plan_appeared` renders the "out of date" mark in the board section and the
  trails block.
- **End to end** (the last child's checkpoint, or the manual-verification
  sibling):
  - one `>t`, then board, trails and minimonitor show the text;
  - editing the task body shows "out of date" on all three;
  - a draft appearing and being observed shows "out of date" on all three;
  - archiving removes the store entry.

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
  - severity: medium
  - → mitigation: none beyond the child 1 test matrix and the aidocs page
    (both are deliverables, not optional)
- **Archival path.** The new helper touches `aitask_archive.sh`, which runs on
  every task completion, so a prune failure must stay best-effort (`|| true`,
  as `prune_scratchpad` does).
  - severity: low (residual — addressed by inline post-phase
    archive_prune_failure_test)
  - → mitigation: inline post-phase archive_prune_failure_test
- **Minimonitor key band.** Adding the key spends row and cell budgets that
  tests pin, and a band edit can break the 40-column layout.
  - severity: low
  - → mitigation: none (the existing budget tests already pin it)

### Goal-achievement risk: medium
- **Normalizer behaviour.** The staleness digests depend on normalizer
  behaviour. The cache now owns its own normalizers, so the remaining concern is
  that the fresh/stale table drifts from what users consider a change.
  - severity: low (residual — addressed by inline post-phase
    digest_coupling_pin)
  - → mitigation: inline post-phase digest_coupling_pin
- **Text not written from `inputs`.** A shadow agent that ignores the `inputs`
  output and reads the files itself would certify text against a basis it never
  read. Only the skill text enforces this.
  - A basis that matches the live digests is current whoever computed it.
  - A non-matching basis saves as stale, or is refused with `KEPT_NEWER`.
  - The residual is therefore text quality, not a wrong verdict.
  - severity: low
  - → mitigation: issued_basis_token
- **Draft plans the shadow does not report.** Draft-plan appearance reaches the
  shared verdict only when a shadow runs `>t` and reports it with `observe`. A
  draft that nobody's shadow looks at leaves the text marked fresh on the board
  until the plan is externalized. At that point the code detects it
  (`plan_appeared`).
  - severity: low
  - → mitigation: none (bounded by externalization; no other host-side signal
    links a draft file to a task)

- **Capture normalizer sees a rendering change as a plan change.** The
  normalizer can report `plan_changed` when only the rendering differs, for
  example the same plan shown inside the approval dialog's frame and then as a
  plain message with different decorations. The error runs in the conservative
  direction: a stale mark, never a false "fresh".
  - severity: low
  - → mitigation: none (the re-wrap/border test pins the common case; a false
    mark costs one `>tr`)

### Planned mitigations
- timing: post-phase | name: archive_prune_failure_test | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: archival-path prune failure (code-health) | desc: archival completes when the plain-words prune fails; pre-fix control without `|| true`
- timing: post-phase | name: digest_coupling_pin | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: normalizer fresh/stale drift (goal-achievement) | desc: table test pinning fresh/stale per edit kind (checkbox ticks fresh, Post-Review Changes stale) plus relations normalize_plan unchanged
- timing: after | name: issued_basis_token | type: enhancement | priority: low | effort: medium | inline_risk: low | added_complexity: medium | addresses: shadow ignoring `inputs` (goal-achievement) | desc: narrowed guarantee — `save` accepts only a basis the helper issued for this task incarnation, proving an `inputs` call preceded the save (never that the text was composed from its output); acceptance starts by weighing the issued-token state against that narrower benefit, and closing with that analysis and no code is an accepted outcome
