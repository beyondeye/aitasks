# The plain-words description store

A per-task cache of the **plain-words task description**: the text the shadow's
`>t`, `/aitask-priority` or sitrep's harvest assessment writes, kept so the
minimonitor, the board task detail and the trails task detail can show it without
an agent running. The store records **what the text was written from**, so whether
it is still current is decided by code, never by the agent that reads it.

- Writer and reader CLI: `.aitask-scripts/aitask_plain_words.sh` (the only
  writer; skills never write the file by hand).
- Library: `.aitask-scripts/lib/plain_words_store.py`. TUIs import its
  `read_entry(root, task_id)` directly.
- Tests: `tests/test_plain_words_store.py`,
  `tests/test_archive_plain_words_prune.sh`.

## Layout and lifecycle

```
<root>/.aitask-plainwords/<task_id>/record.json   the record (format 1)
<root>/.aitask-plainwords/.locks/<task_id>.lock    per-task fcntl lock
```

- `<root>` is the project root. `<task_id>` is the bare id (`N`, or `P_C` for
  a child).
- The store is **local and git-ignored** (`.aitask-plainwords/`, written by
  `ait setup` and by the upgrade path through the shared `.gitignore` group
  table). The text is derived and cheap to regenerate, so it does not follow
  the task across machines.
- **Written on request only.** The first `>t` (or a sitrep assessment) writes
  it; later reads show the saved text. Nothing writes it at task creation, and
  nothing regenerates it automatically. A stale entry stays visible with its
  mark until someone asks for a refresh.
- **Pruned at archival.** `aitask_archive.sh` calls `prune_plain_words` next to
  every `prune_scratchpad` call (parent, child, both folded-task branches,
  parent after its last child). The call is best-effort (`|| true`): a prune
  failure never blocks archival.
- **One lock per task**, outside the store dir (as in the scratchpad store), so
  `prune` can remove the whole store dir while holding it. It is taken
  non-blocking with a short bounded retry: a busy lock answers exit 3
  `LOCK_BUSY` and changes nothing.
- Every write is atomic (`atomic_write.atomic_write_text`). A symlinked store
  root, store dir or record is refused (exit 4). So is a symlinked or
  non-directory `.locks`, and a store root that is not a directory. The lock
  checks these **before** creating anything, so a refused call leaves a
  symlink's target untouched.

## Lookups, and why a failed one is never an absence

- **Task and plan files** are looked up under `aitasks/` and `aiplans/`
  (active files only). A child lives in its parent's directory
  (`t<P>/t<P>_<C>_*.md`, `p<P>/p<P>_<C>_*.md`), so every top-level
  `t<N>_*.md` / `p<N>_*.md` is a parent, whatever follows the id:
  `t42_2026_release.md` is task 42.
- Both lookups use `archive_iter.checked_glob`. A plain glob answers "no match"
  for a directory it cannot list, which would turn `plan_appeared` into
  `fresh`. A directory that exists but cannot be listed is an **error**: the
  verdict reads `unknown` / `read_error`, and `inputs`, `save` and `observe`
  answer `READ_ERROR:<message>`.
- **Draft files** live outside the store and outside git. A draft counts as
  **gone** only when the lookup positively finds nothing: `ENOENT` / `ENOTDIR`,
  or a path that is no longer a regular file. Any other failure is an
  **error**: a directory without search permission, or a file that is not
  UTF-8. An error never clears evidence (rule (b) accounts only for a gone
  draft) and reads `unknown` / `read_error`.
- An **observed draft** (an observation, not a basis) is looked up and read
  only while no plan is externalized, for every basis kind. Once a plan is
  externalized it is authoritative (rule (a)): the draft file's existence,
  contents and readability no longer affect the verdict, so it cannot make the
  record `unknown`, and a save from the file accounts for it. What was already
  recorded still counts: a `draft` record whose observation names another path
  keeps `plan_changed` (a recorded fact, no file read) until it is refreshed,
  even when the externalized plan matches its own draft.
- The **record** is "absent" only when its lookup positively finds nothing. A
  record that cannot be reached or read (a store directory without search
  permission, an unreadable file) reads `unknown` / `read_error`, and every
  verb that needs it answers `READ_ERROR`. A record that was read but is not
  valid (or is a symlink, or not a regular file) is `record_unreadable`, the
  state a save replaces.
- **Every file is read non-blocking and only if it is a regular file**, and the
  lock is opened the same way. A FIFO left where a file is expected fails at
  once, instead of blocking `prune` (and archival behind it) past the lock
  budget.
- **Newlines are read as text mode reads them:** CRLF and a lone CR become LF.
  The frontmatter parser expects LF delimiters, so without this a CRLF task
  would read an empty `created_at` and lose its incarnation.
- A plan's **YAML header** is a first line that is exactly `---` and the next
  line that is exactly `---` (trailing blanks allowed). A Markdown rule of four
  or more dashes is content.

## Output conventions

- Every verb prints `KEY:value` lines. Field text is percent-encoded
  (`%25 %0D %0A %7C`).
- Exit codes: **0** normally, refusals included; **2** usage error; **3**
  `LOCK_BUSY`; **4** write error (`WRITE_ERROR:<message>`).

## Identity

- **The task incarnation** `(task_id, task_created_at)`, the relations D2
  convention (`task_relations.md`). Deleting the highest-numbered child frees
  its number for reuse, so every record and every token carries
  `task_created_at`.
- A record whose `task_created_at` is not the live task's reads `absent` with
  `REASON:other_incarnation`. No surface displays it, and `save` treats it as
  absent: it contributes no evidence, triggers no `KEPT_*` refusal and is
  replaced. An unreadable record is treated the same way by `save`.
- Recreating a child within the same minute keeps the same pair. That case is
  accepted, as in relations: the new body digest differs.

### Basis token

`pw1|<task_id>|<task_created_at>|<body_sha256>|<plan_kind>|<plan_sha256|->|<draft_path|->|<complete|partial|->`,
each field percent-encoded.

- `<task_id>` is checked **first**, then the incarnation. The creation time
  alone cannot tell tasks apart, because many child tasks share their
  `created_at` minute.
- `plan_kind` is `file`, `draft`, `capture` or `none`. The last field records
  whether a capture was complete or partial.
- There is no timestamp in the token. No rule orders evidence by time.

### Record token

`pwr1|<task_id>|<task_created_at>|<revision>`, the precondition of `observe`.

- `<revision>` is a random 128-bit hex id written on **every** write of the
  record: every `save`, and every `observe` that writes. That includes every
  successful `OBSERVE_CONFIRMED`, even one with no observation to clear.
- It is **not** a hash of the contents. A content hash comes back when the
  evidence returns to an earlier state (C1 → C2 → C1), which would let a stale
  observe pass the guard again. A revision is never reused, and a confirmation
  is new evidence that any capture taken before it is older.
- Calls that change no evidence keep it: `OBSERVE_UNCHANGED`, every
  `OBSERVE_SKIPPED`, and every refusal.
- `show` and `inputs` print it as `RECORD:<token>`, or `RECORD:-` when no
  record of the live incarnation can be read.

## Normalizers

These belong to this store and deliberately differ from
`relations_schema.normalize_plan`, which stays unchanged.

| Input | Normalization | Effect |
|---|---|---|
| Task | `plan_paths.task_body_text` (drops frontmatter, `## Inbox`, `## Gate Runs`, `## Folded History`), then checkbox markers `[x]`/`[X]`/`[ ]` → `[ ]` | status flips, notes, gate runs and ticked boxes stay fresh; a description edit goes stale |
| Plan (file or draft) | YAML header dropped, checkbox markers normalized, everything else kept | a ticked step stays fresh; edited step text, an appended `## Post-Review Changes` or `## Final Implementation Notes` go stale |
| Screen capture | box-drawing characters (U+2500–U+257F) removed, checkboxes normalized, every whitespace run (newlines included) collapsed to one space | the same plan re-wrapped at another pane width hashes equal; an edited step does not |

`tests/test_plain_words_store.py` pins both the stays-fresh and the goes-stale
rows, and asserts that `relations_schema.normalize_plan` is unchanged on the
same fixtures.

## Known plan evidence (the one rule behind `save` and `observe`)

Plan evidence that the filesystem cannot re-check (a draft plan file, a screen
capture) is kept until a later basis **accounts for** it with positive,
comparable evidence. A failed lookup never clears it: the shadow finding no
plan on screen is not proof that none exists, and a plan that scrolled out of
the capture window is still the plan.

- **Items** are fingerprints, never plan text: a draft
  `{kind: draft, path, sha256}`, a capture
  `{kind: capture, sha256, capture: complete|partial}`.
- **Known evidence `K`** holds at most one item per kind, the latest: the
  record's stored observation of that kind, else the record's own basis plan
  when it is of that kind.
- **An item is accounted for by an incoming basis `B` only when:**
  - (a) `B.plan` is `file`. The externalized plan is authoritative.
  - (b) `B.plan` is a `draft` whose file exists, and the item is a draft with
    the same path, a draft whose file no longer exists, or a capture.
  - (c) The item is a capture and `B.plan` is a capture with the same sha.
- **Unaccounted evidence `U`** = `K` minus the accounted items. A save carries
  `U` onto the new record as its observations, so replacing a record never
  erases plan evidence.
- The rule is one function, `known_and_unaccounted()`. No time order, failed
  lookup or user statement clears anything, so errors lean towards `stale` or
  `unknown`.

## Verbs

**`inputs <id> [--plan-draft <path> | --plan-capture [--partial]]`** — the one
read a description is written from.
- Prints `BASIS:`, `RECORD:` and `PLAN_SOURCE:`. For a draft it adds
  `PLAN_PATH:` and `PLAN_KNOWN:yes|no`, and for a capture `PLAN_CAPTURE:`.
  Then it prints the task text and the plan text it hashed, between
  `TASK_TEXT_BEGIN:<nonce>` / `TASK_TEXT_END:<nonce>` and
  `PLAN_TEXT_BEGIN:<nonce>` / `PLAN_TEXT_END:<nonce>`. A producer writes only
  from these bytes.
- **Plan source precedence:**
  1. the externalized active plan;
  2. `--plan-draft` (a regular `.md` file);
  3. a known draft from `K` whose file still exists (`PLAN_KNOWN:yes`);
  4. `--plan-capture` (the capture text on stdin; `--partial` when it could not
     be verified complete);
  5. `none`.
- With source `none`, an item of `K` that cannot be re-read (a capture, or a
  draft whose file is gone) adds `KNOWN_PLAN_UNAVAILABLE:<kind>`. A producer
  then keeps the existing explanation and does not save.
- With `--plan-draft` **and** an externalized plan, the file still wins, and
  `DRAFT_STATUS:same|differs` compares the two with the plan normalizer. This
  is a read-only report: it compares the live draft with the saved file only,
  and says nothing about what an existing entry was built from.
- A known draft that cannot be re-read now (gone, or a read error) is never
  used; it is reported as `KNOWN_PLAN_UNAVAILABLE:draft`.
- Other answers: `NO_TASK` (no active task file), `NO_CAPTURE` (empty stdin),
  `READ_ERROR:<message>`. The last is given when the task, the plan, a lookup
  directory, the record or the `--plan-draft` file cannot be read. A
  `--plan-draft` that is not a `.md` path, is a symlink or does not exist is a
  usage error (exit 2); one that exists but cannot be reached is `READ_ERROR`.
- A known draft is read only when neither the file nor an explicit
  `--plan-draft` won. An unreadable
  `--plan-draft` is a read error even when an externalized plan wins, so no
  `DRAFT_STATUS` is ever computed from a failed read.

**`save <id> --basis <token> --producer shadow|sitrep|priority [--agent <s>]`** — the
text comes on stdin. Under the lock, in this order:
1. `ARCHIVED` — no active task file. `READ_ERROR:<message>` — a read the
   decision needs failed: the task file, the externalized plan, a lookup
   directory, the record, or a draft that the existing record's verdict or the
   incoming basis reads (an observed draft is not read once a plan is
   externalized, see "Lookups"). It is never answered as `ARCHIVED`, and nothing is
   written. Without it, an outage would make a fresh record look replaceable
   (`KEPT_NEWER` turning into `SAVED`).
2. `EMPTY` (blank text), `TOO_LARGE` (over 16 KiB).
3. `BAD_TEXT:heading|fence|encoding` — a Markdown heading (`^ {0,3}#{1,6} `),
   a code fence (`` ``` `` or `~~~`), or text that is not UTF-8. The surfaces
   show the text as plain text.
4. `BAD_BASIS:grammar|task|incarnation`, checked in that order.
5. `KEPT_COMPLETE` — the incoming basis is a **partial** capture and the
   existing record's own basis is a `file`, a `draft` or a **complete**
   capture, whatever that record's state. The complete summary and its mark
   stay until a comparable source arrives: a complete capture observed, or a
   save from a draft or the file.
6. `KEPT_NEWER` — the existing record is `fresh`, and either the incoming
   basis is not fresh or `U` is not empty.
7. Otherwise the record is written: `SAVED:<bytes>`, with `U` as its
   observations and a new revision. A stale basis is saved, and reads stale.

**`observe <id> --expect-record <token> (--plan-draft <path> | --plan-capture [--partial])`**
— records plan evidence that the filesystem cannot show (a draft on the
followed screen, a later capture of a screen-only plan). It never regenerates
the text.
- `BAD_RECORD:grammar|task|incarnation`; `READ_ERROR:<message>` when the task,
  the externalized plan, the record or the observed draft cannot be read
  (nothing is written, and the revision is unchanged);
  `OBSERVE_SKIPPED:no_record` when there
  is no record of the live incarnation; `OBSERVE_SKIPPED:record_changed` when
  the stored revision is not the token's.
- A draft with the same path as a `draft` basis → `OBSERVE_UNCHANGED`, with
  nothing written.
- A complete capture equal to a complete `capture` basis →
  `OBSERVE_CONFIRMED`. Any capture observation is cleared, and the record is
  rewritten with a new revision even when there was nothing to clear.
- Anything else replaces that kind's observation → `OBSERVED:<kind>`.
- **Producer rule** (the store cannot check it): read the token **before**
  taking the capture or reading the draft that is observed.

**`show <id>`** — `STATE:fresh|stale|unknown|absent`, one `REASON:` per
established reason, then `GENERATED_AT:`, `PRODUCER:`, `PLAN_SOURCE:`,
`BASIS:`, `RECORD:` and one `TEXT:` line per text line.

**`prune <id>`** — called at archival. Its only pre-lock exit is a missing store
root (`PRUNED:absent`). A store root that is a symlink or not a directory, a
symlinked store dir, or a dir resolving outside the root is refused (exit 4). Only regular files
are removed, then the dir is `rmdir`ed: `PRUNED:<id>`.

## Producer flow

`begin`, `prepare`, `finish` and `readback` (`lib/plain_words_flow.py`, same
wrapper) carry the order of a producer's store calls as code: which call comes
next, what each refusal or failure means, whether the saved entry or the
producer's own text is printed, and when a refresh is deferred. The shadow's
`>t` / `>tr` (`task-summarize.md`) runs them and keeps only what needs an
agent: looking at the screen, writing the text, and the live progress
paragraph. Tests: `tests/test_plain_words_flow.py`.

- **Built on the store's verb cores.** Each store verb is a core that takes
  its stdin text as a parameter and returns its lines (`_inputs_lines`,
  `_observe_lines`, `_save_lines`, `_show_lines`), plus the `cmd_*` wrapper
  that prints. The flow composes the cores and the readers (`Live`,
  `live_record`, `record_verdict`), and makes no staleness, evidence or refusal
  decision of its own.
- **Output.** Exactly one `ACTION:` line, then key lines, then `SAY:` sentences
  (fixed wording from code, percent-encoded), then for `show` the saved text
  between `SHOW_TEXT_BEGIN:<nonce>` / `SHOW_TEXT_END:<nonce>`, without its
  trailing newline. Always exit 0; 2 only for a malformed invocation. Every
  store exception is caught and becomes a decision.
- **Task token** `pwt1|<task_id>|<task_created_at>` — the incarnation, from
  `begin`. The record token is `-` when there is no record, so it cannot carry
  identity; the task token always does.

**`begin <id> --mode show|refresh`** — read only. `ACTION:stop` when the task is
not active or cannot be read, or the store cannot be read. Else
`ACTION:continue` with `TASK:`, `RECORD:`, `ENTRY:yes|no` and `SCREEN:`:
`draft` when a plan is externalized (look only for a draft path: the
revision-being-drafted check), `none` in show mode with an entry written from
`file` or `draft` (code re-hashes those), `plan` otherwise (§6 ladder: a draft
path, else the delimited on-screen plan).

**`prepare <id> --mode … --expect-task <T> --expect-record <R|-> [--plan-draft <p> | --plan-capture [--partial]]`**
— the capture on stdin, read once. In order:
1. **Identity and intake.** A malformed task token, or a live task of another
   incarnation, is `stop`: no evidence used, nothing written. A
   `--plan-draft` that is gone (or not a plain `.md`), one that cannot be
   reached, or an empty capture is terminal: the readback (below).
2. **Plan check.** No externalized plan, a record whose basis is `none` or
   `capture`, and evidence given → the `observe` core with the record token.
   Recorded → continue. `record_changed` (or a `-` token while a record now
   exists) → `show` of the winning record. `no_record` → continue without an
   entry. `BAD_RECORD:task|incarnation` → `stop`. `BAD_RECORD:grammar`, a read
   error, a busy lock or a write error → the readback. Nothing else runs.
3. **Show mode with an entry** → `show`, never a regeneration; with an
   externalized plan and a differing `--plan-draft`, plus the drafting
   sentence. A `--plan-draft` that cannot be read there is named ("could not
   be checked"), never taken as equal.
4. **Otherwise** the `inputs` core. Its `BASIS:` must name the task token's
   incarnation (a second, separate check: the inputs, not only the call, are
   bound to the task the screen was read for), else `stop`. With an entry, a
   `DRAFT_STATUS:differs` or a `KNOWN_PLAN_UNAVAILABLE` keeps it (`show` and
   the sentence). Else `ACTION:generate` with the `inputs` header lines, the
   plan-source sentence, and the `TASK_TEXT` / `PLAN_TEXT` blocks unchanged.

"The readback" in `prepare` is: the stored entry → `show` with the sentence;
none → `stop` with it. The producer's own text is never printed there.

Every readback first establishes the task: not active → `stop`; a task file
that cannot be read → `stop`, because its incarnation is unknown and nothing
written for the token's task may be shown for it; another incarnation →
`stop`. Every `show` of an entry adds `PROGRESS_SOURCE:file|draft` and
`PROGRESS_MARKS:<done>/<total>`, the checkboxes of the plan as it is now (the
externalized plan, else the draft the entry knows), so a repeated `>t` reports
current progress even when the screen is not looked at.

**`finish <id> --expect-task <T> --basis <B> --producer shadow|sitrep|priority [--agent <s>] [--plan-draft <p>] [--attempt 1|2]`**
— the text on stdin. Identity first, from the task token (and the basis's id
and incarnation when it parses), then the `save` core, then always a readback.
`SAVE_RESULT:<store answer>` (`-` when no save ran) follows the `ACTION:` line;
it is informational.

| Store answer | Decision |
|---|---|
| `SAVED:<n>`, `KEPT_NEWER`, `KEPT_COMPLETE` | `show` of what is stored, with the matching sentence |
| `ARCHIVED`, `BAD_BASIS:task\|incarnation` | `stop`, no text |
| `BAD_TEXT:*`, `TOO_LARGE`, `EMPTY`, `BAD_BASIS:grammar` (attempt 1) | `retry`, `RETRY:layout\|encoding\|too_long\|empty\|basis` |
| `BAD_BASIS:grammar` (attempt 2) | `stop`, no text: an unparsable basis binds the text to nothing |
| `LOCK_BUSY`, `WRITE_ERROR`, `READ_ERROR`, a text refusal at attempt 2 | the readback decides |

The readback after a save: a usable entry → `show` (with "could not be saved"
after a failure). Otherwise it depends on what the store answered:
- after `SAVED`, `KEPT_NEWER` or `KEPT_COMPLETE` the store took or refused the
  text on purpose, so it is `stop` with `READBACK:absent|unavailable` and a
  sentence saying what could not be read back — never the producer's text;
- after a failure: confirmed absent → `show_unsaved`, `UNSAVED:<reason>`,
  `READBACK:absent`; the store cannot be read → `show_unsaved`,
  `READBACK:unavailable`.

Only `show_unsaved` prints the producer's own text. A `--plan-draft` re-runs
the drafting check, so the sentence also follows a first save.

**`readback <id> --expect-task <T> [--had-text]`** — read only, for a later verb
that printed no `ACTION:` line (a crash, a lost answer after a save that may
have gone through). The stored entry is preferred over the producer's text
(`show`); confirmed absent or unavailable → `show_unsaved` with `--had-text`,
`stop` without. Never used without a task token: a `begin` that gave none is a
stop with no recovery.

## Staleness table

Every reason is collected; the first match does not hide the others.

| Evidence | Reason | Effect |
|---|---|---|
| Incarnation mismatch | `other_incarnation` | `absent` (checked first) |
| Record fails validation | `record_unreadable` | unknown |
| Live body digest differs | `task_changed` | stale |
| Task file gone | `task_unreadable` | unknown |
| Task, plan, record or draft file (basis, or an observation while no plan is externalized), or a lookup directory, cannot be read | `read_error` | unknown (other reasons kept) |
| Recorded `file`: live plan digest differs / plan gone | `plan_changed` / `plan_removed` | stale |
| Recorded `draft`, externalized plan exists: digest differs | `plan_changed` | stale |
| Recorded `draft`, no externalized plan: re-hashed draft changed | `plan_changed` | stale |
| A draft item of `K` whose file is confirmed gone, no externalized plan | `plan_source_gone` | unknown |
| Recorded `capture` or `none`: an externalized plan now exists | `plan_appeared` | stale |
| Recorded `none` with a stored observation (an existing draft, or a capture) | `plan_appeared` | stale |
| Recorded `capture` with a stored draft observation whose file exists | `plan_appeared` | stale |
| Recorded `capture` + capture observation, both complete, digests differ | `plan_changed` | stale |
| Recorded `capture` + capture observation, either partial | `plan_unverifiable` | unknown |
| Recorded `draft` with a draft observation of another path | `plan_changed` | stale |
| Recorded `capture` marked partial, no other plan reason | `plan_partial` | advisory only |

The verdict is `unknown` if any unknown reason exists, else `stale` if any stale
reason exists, else `fresh`.

## Library API for the TUIs

`read_entry(root, task_id) -> Entry(state, reasons, text, generated_at, producer, plan_source)`

- It never raises: any exception reads `unknown` with `read_error`.
- With no record (or an unreadable one) it reads no task or plan file: the
  verdict needs the live inputs only when there is a record to judge. `show`
  works the same way.
- `root` is always explicit. Bare ids collide across projects on one tmux
  server, which is why the minimonitor passes the followed session's root.
- **Wording:** `describe_state(state, reasons)` (one sentence: the state, then
  why), `describe_reason(reason)`, `describe_source(kind, capture)` (what a
  description was written from) and `STATE_LABELS` are the one copy of the
  user-facing wording. The flow's `SAY:` lines and every display use them.
- **Rendering rule:** the text is agent-written. Every surface renders it as
  plain text (`Static(Content(text))` or `markup=False`), never as Rich markup
  or Markdown. The stale mark names the reasons in plain words and says how to
  refresh: open a shadow on the agent working the task (`e`) and type `>tr`.

### Display helper

`display_for_task_file(root, task_path, created_at) -> Display | None` is what
the board's Task Detail and the trail detail modal call.
`Display(state, label, mark, text)` comes from `display_entry(entry)`:

- `absent` (including `other_incarnation`) → `None`: show nothing.
- `fresh` → no mark, except an advisory one for `plan_partial`.
- `stale` / `unknown` → the mark is `describe_state(...)` followed by
  `REFRESH_HINT` (open a shadow, `e`, type `>tr`), or by `READ_ERROR_HINT`
  when `read_error` is among the reasons, because a refresh cannot fix an
  unreadable file.
- `text` is `None` when no text could be read (an unreadable record). The
  surface then shows the mark alone.

`display_for_task_file` binds the entry to the task the surface **shows**, and
never raises:

- **Absent first**, like `read_entry`: with no record nothing else is read, so
  a task-lookup error never shows a section for a task that has no record.
- **Identity from the file's location**, `task_id_for_file(path)`. Inside
  `t<P>/` a `t<P>_<C>_*.md` is `P_C`; every other `t<N>_*.md` is `N`. The
  board's filename parser would read `t42_2026_release.md` as child `42_2026`.
  The id counts only when the store's own lookup resolves to **that same file**
  (`os.path.samefile`), so an archived copy or a foreign file shows nothing,
  and a path through a task-directory alias still matches.
  `task_id_for_file` lives in `lib/topic_semantics.py` (the store re-exports
  it). The trail surfaces key their live tasks by the same rule, through
  `task_location_id(task)` and `task_location_parts(task)` (number and name):
  the By-Trail mapping that turns a trail reference into a card, the cards'
  child flag, the task number and name on the card and in the detail modal,
  and the id `ait trails` launches `p` / `T` for. The board's Pick and
  Brainstorm (from the card and from the task detail dialog) launch for the
  same id. So the card whose detail is opened is the task the reference
  names, never a parent named `t42_1_*.md` for a reference to `42_1`.
- **The displayed object's incarnation.** `created_at` comes from
  `created_at_of(metadata)` over the displayed task object, the same
  convention `_created_at` uses. It must equal the live file's and the
  record's `task_created_at`. A task object loaded before its file was deleted
  and recreated at the same path shows nothing.
- A failed lookup while a record exists reads `unknown`, never absent.
- `root` is the project root the producers write under (the TUIs pass the
  cwd, where `ait` runs them). It is never derived from the task directory,
  which can be `.aitask-data/aitasks`.

The board and trail hosts skip archived task objects before calling it:
archival prunes the entry, and one left by a failed prune is obsolete.

### Minimonitor reader

`w` in the minimonitor has a pane, not a task object, so it calls `read_entry`
through `lookup_plain_words` (`monitor/plain_words_dialog.py`), off the UI
thread:

- **Task id:** the pane's current window name (`_current_task_id`), never
  `TaskInfoCache.get_task_id_for_pane`, which keeps the first id it saw for a
  pane. The shadow keys `e` / `E` use the same lookup, because the refresh hint
  sends the user there, and so does the phase stamped on the shadow
  (`_task_info_for_pane`), which outranks its task id.
- **Root:** `_strict_root_for_snap`. With no mapping for the session it
  declines; the `_root_for_snap` fallback could show another project's agent
  this project's task of the same number.
- **Inactive task:** when `find_task` answers `missing`, it says the task is no
  longer active and shows nothing, even if a failed prune left a record. A
  lookup error is not an absence: a saved record reads `unknown`, and with no
  record it reports the error instead of suggesting `>t`, which would stop on
  the same error.
- **Refresh key:** `display_entry(entry, shadow_key=...)` names the key bound to
  the shadow launch. The default is `e`.

## Saved text layout

The producers write `Goal: …`, `What changes: …` and (with a plan)
`Approach: …`, one paragraph each, as plain text. The store enforces only the
heading and fence rules (`BAD_TEXT`); the rest is the producers' rule. That rule
has one copy, in two files under `.aitask-scripts/skill_templates/`:
`_plain_words_layout.md` (the layout) and `_plain_words_audience.md` (who the text
is written for). The shadow includes both when it is rendered;
`aitask-priority/assess.md` tells its agent to read them. The plan-source line, the
progress paragraph and follow-up offers are printed live and never stored.
