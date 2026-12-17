---
Task: t2524_1_plain_words_store_and_helper.md
Parent Task: aitasks/t2524_cached_plain_words_task_description.md
Sibling Tasks: aitasks/t2524/t2524_2_*.md, aitasks/t2524/t2524_3_*.md, aitasks/t2524/t2524_4_*.md
Archived Sibling Plans: aiplans/archived/p2524/p2524_*_*.md
Base branch: main
Output branch: main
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
- It prints `BASIS:<token>` and `PLAN_SOURCE:`, then the exact task description
  and plan text it hashed, between delimiters. The shadow writes only from
  these bytes ("paired facts from one fetch").
- `--plan-draft` accepts only a regular `.md` file.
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

**`observe <id> --expect-basis <token> (--plan-draft <path> | --plan-capture [--partial])`**
- The shadow reports plan evidence that the filesystem cannot show:
  - a draft plan visible on the followed screen before it is externalized;
  - a later screen capture of a screen-only plan.

  The capture text arrives on stdin, as in `inputs`.
- It applies the same `BAD_BASIS` checks (grammar, then task id, then
  incarnation) to `--expect-basis`.
- Under the lock, it refuses with `OBSERVE_SKIPPED:record_changed` unless the
  stored basis still equals `--expect-basis`.
- Then the new item is recorded as evidence. The helper normalizes captures
  with the capture normalizer below. It never regenerates the text.
  - A draft with the same path as a `draft` basis → `OBSERVE_UNCHANGED`. Code
    re-hashes that file anyway.
  - A complete capture whose digest equals a complete `capture` basis →
    `OBSERVE_CONFIRMED`. The latest screen look shows the basis is current, so
    any stored capture observation is cleared; if there was none, nothing is
    written.
  - Anything else replaces the stored observation of that kind
    (`OBSERVED:<kind>`). The verdict table below decides what it means.

**`show <id>`**
- Prints `STATE:<fresh|stale|unknown|absent>`.
- Prints one `REASON:<code>` per established reason. Every reason is kept; the
  first match does not hide the others.
- Then `GENERATED_AT:`, `PRODUCER:`, `PLAN_SOURCE:`, `BASIS:`, and finally
  `TEXT:` lines.

**`prune <id>`**
- Called at archival. Mirrors the scratchpad prune: an early exit before the
  lock when the root is missing, an own-root check, and only regular files are
  removed.

### Record

Format 1:

```
{format, task_id, task_created_at, generated_at, producer, agent,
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
    `created_at` and byte-identical bodies**. `save 1_3` and
    `observe 1_3 --expect-basis` with `t1_2`'s token both get
    `BAD_BASIS:task`, and nothing is written;
  - **draft appears:** a `none` record, then a draft is observed. Every reader
    gets `stale` with `plan_appeared`. `observe` with an old
    `--expect-basis` is skipped;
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
      `OBSERVE_CONFIRMED` (or `OBSERVE_UNCHANGED` when there is nothing to
      clear);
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
  - severity: medium
  - → mitigation: none beyond the child 1 test matrix and the aidocs page
    (both are deliverables, not optional)
- **Archival path.** The new helper touches `aitask_archive.sh`, which runs on
  every task completion, so a prune failure must stay best-effort (`|| true`,
  as `prune_scratchpad` does).
  - severity: low (residual — addressed by inline post-phase
    archive_prune_failure_test)
  - → mitigation: inline post-phase archive_prune_failure_test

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
- timing: after | name: issued_basis_token | type: enhancement | priority: low | effort: medium | inline_risk: low | added_complexity: medium | addresses: shadow ignoring `inputs` (goal-achievement) | desc: narrowed guarantee — `save` accepts only a basis the helper issued for this task incarnation, proving an `inputs` call preceded the save (never that the text was composed from its output); acceptance starts by weighing the issued-token state against that narrower benefit, and closing with that analysis and no code is an accepted outcome
