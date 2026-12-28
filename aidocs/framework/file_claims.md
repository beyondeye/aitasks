# Declared file claims

When several agents share one checkout, `git status` shows that a file is dirty
but not which task changed it. Declared claims add an advisory signal: each
running task declares the files it will edit, and a scan compares the
declarations of every live task.

Nothing here blocks, sends keys or stops an agent. A `clear` means "no known
overlap at scan time", never "safe to edit". An empty lookup never means a file
is free.

- Code: `.aitask-scripts/lib/file_claims.py`, wrapper `.aitask-scripts/aitask_claims.sh`
  (`ait claims`).
- Tests: `tests/test_file_claims.py`, `tests/test_claims_cli.sh`,
  `tests/test_claims_workflow.sh` (the writers below).

## Who writes declarations

| Writer | Call | When |
| --- | --- | --- |
| `aitask_task_commit.sh` | `declare <id>` | After a commit that carried an active plan file: the first save, every revision and every progress commit |
| `planning.md`, plan save | `declare <id>` | The plan commit reported `NOCHANGE`, so the hook did not run |
| `planning.md`, Checkpoint | `declare <id> --approved` | First action of every approving route |
| `SKILL.md`, Re-entry Routing | `restamp <id>` | A resumed task, before its drift check |
| `SKILL.md`, Step 7 | `add <id> <path>` | Before editing a file the list does not cover |
| `task-abort.md` | `clear <id>` | After the abort's commit, once ownership is proven again and before the lock is released |
| `aitask_archive.sh` | `clear <id>` | Parent, child, parent archived with its last child, folded task |

- The commit hook never grants approval, never changes the commit helper's
  stdout or exit status, and shares one 10 s budget with the commit, because
  `lib/task_commit.py` bounds the whole helper at 15 s. That caller also accepts
  a `COMMITTED:` line printed before its timeout. A rejected list, a failed
  declaration and a plan the budget left out are named on stderr.
- An abort clears after its commit because that commit names the plan file: the
  hook would otherwise re-create the claim. It keeps the task lock through the
  clear and the worktree cleanup, so an ordinary claim is refused until then. A
  forced takeover, or a reclaim by the same user from another host, is not.
- `aitask_premise_stale.sh abort-check` is asked before the abort writes
  anything, after its commit (before the clear and the cleanup), and before the
  release when the session holds the lock. When ownership is lost or cannot be
  read after the commit, the claim and the worktree are kept. The user's explicit
  "abort anyway" for an unprovable session covers only the lock it was given for
  (`--confirmed-record`): a changed or unreadable lock voids it. A lock without a
  session anchor is identified by its record and the lock-branch commit, so any
  lock taken or released in the project voids the answer too. No check is atomic
  with the step after it: a takeover between the second check and the clear or the
  cleanup still loses its declaration and the uncommitted files in the checkout.
- "Approve and stop here" keeps the claim. The released lock takes the task out
  of the scan.
- `aitask-pickrem` and `aitask-pickweb` have no Checkpoint and never stamp an
  approval, so their tasks read `unknown`.

## The list in a plan

```markdown
## Files to change

- `docs/user guide.md`
- `lib/new_helper.py` (new)
- `tests/golden/skills/` (everything below it)
```

- The section is a level-2 heading that is exactly `## Files to change`. It ends
  at the next level-1 or level-2 heading. A heading inside a fenced block
  (```` ``` ```` or `~~~`) does not count, and bullets inside a fence are ignored.
  A line that starts with inline code in three backticks opens no fence.
- Each `-` or `*` bullet's first code span is the path, taken literally, so
  spaces survive. After the span, only a `(new)` marker is read. Lines that are
  not bullets are ignored. Prose never creates a claim, even when it names a path
  in a code span.
- A trailing `/` claims a subtree; anything else claims one file.
- An empty declaration needs an explicit marker. A section whose only bullet
  is `- none` (any case) declares that the task changes no files. Any other
  section with no recognised entry is `malformed` with reason `empty_section`:
  a bare heading, prose only, fenced examples only, or bullets that were all
  rejected.
- The section is also `malformed` for a bullet without a code span, a rejected
  path, `none` with another bullet, `none` twice, or two such sections.
  Duplicates are merged. A step checklist (`- [ ] step`) therefore goes in its
  own section, never under this heading.
- With no section the plan declares nothing (`absent`).
- Line endings are normalized before the structure is read (CRLF and a lone CR
  become LF), so a CRLF or mixed-ending plan parses like its LF spelling. The
  approval digest is still taken over the plan's own bytes.

### Canonical paths

`canonical_path(raw) -> (path, kind)` gives every path one spelling. The parser,
`add`, lookups and the untracked-file comparison all use it, so `./src/a.py`,
`src//a.py` and `src/./a.py` all compare equal.

1. Reject an empty value, leading or trailing whitespace, a control character,
   a leading `/` and any `..` segment. Traversal is rejected before
   normalization, so `src/../x` is never folded to `x`. Interior spaces are kept.
2. A trailing `/` marks a subtree.
3. Normalize lexically, with no filesystem access: drop `.` segments (which also
   drops a leading `./`), collapse repeated `/`, and drop the trailing `/`.
4. Reject a result that is empty: `./` and `.` would claim the whole repository.
5. Check the result again against step 1. Normalization can expose interior
   whitespace at an edge (`./ file.py` would become ` file.py`), so such an
   input is rejected. Every accepted path is therefore accepted unchanged on a
   second pass.

Stored paths and output lines are always canonical. A subtree is shown with its
trailing `/`. When the same path is declared as both a file and a subtree, the
subtree wins.

At declare time each entry is checked against the tracked files of the code and
task-data branches. A file resolves when it is tracked or marked `(new)`, and a
subtree when it is a tracked directory or marked `(new)`. One unresolved entry
makes the claim `partial`.

## The store

`<main checkout>/.aitask-gates/<owner>/claims/<name>.json`. `.aitask-gates/` is
gitignored. The wrapper resolves the main checkout from any linked worktree, so
every caller on the machine reads and writes the same store.

- **Owner:** a task id (`42`, `42_3`) or the reserved `_untasked`, kept for
  evidence that has no task. No schema is defined for it here.
- **Name:** `^[a-z0-9][a-z0-9_.-]*\.json$`. `declared.json` holds declarations.
  Every other name belongs to the feature that writes it.
- A symlink at any level of the path (`.aitask-gates`, the owner, `claims`, the
  record or its lock) is refused.
- **Timestamps** are fixed-width ISO-8601 UTC, `YYYY-MM-DDTHH:MM:SS.ffffffZ`, so
  string order is time order (`now_ts()`, `valid_ts()`).

### The writer: `update_json(root, owner, name, fn, timeout_s=5)`

- It takes `claims/.<name>.lock` with an exclusive `flock`, polling until the
  timeout (`ClaimStoreBusy`).
- It reads the record. `fn` receives `None` only for a missing file. An
  unreadable file, invalid JSON, or JSON that is not an object (`null`, a list)
  raises `ClaimStoreUnreadable` and is left untouched. Records are read with
  `O_NOFOLLOW|O_NONBLOCK` and must be regular files (16 MiB at most), so a FIFO
  or device in the store is `not_regular_file`, a gap for `list_records`, and
  never blocks a read or a write. A value that would serialize larger than that
  limit is refused (`ClaimStoreRefused`, `too_large`) and the existing bytes stay.
- `fn` gets its own copy of the record, and the original `checkout` is kept
  aside before it runs, so a callback that edits its argument in place cannot
  change the key.
- `fn(old)` returns the new value, which is written to a temporary file in the
  same directory, fsynced and moved into place with `os.replace`. A `None` return
  removes the file.
- It touches only the one named file and its lock.

### The registry contract

Other features (the first is the observed-edit hook) store their own
records here through `update_json`. The contract they can rely on:

- One record file holds one checkout key. Every record is a JSON object with a
  top-level `checkout`. This is an absolute, normalized path with no control
  characters, or the literal `unknown`, and it is stored as given. A record's
  identity is its file, `(owner, name)`. `update_json` refuses a value with no
  valid key (`ClaimStoreRefused`) and refuses to change the key of an existing
  record (`ClaimStoreConflict`, file unchanged). The same relative path under two
  checkouts is therefore always two records. Writers keep them apart by giving
  each checkout its own record name. Declarations use `unknown`.
- The generic reader is `list_records(root, owner=None, checkout=None, prefix=None)`.
  It returns `(records, gaps)` and never writes. A record is
  `{owner, name, checkout, data}`, with `data` verbatim. With `checkout`, only
  records keyed by it or by `unknown` are returned. A gap names a file that is
  unreadable, invalid or has no key.
- Cleanup touches declarations only. `clear` removes `declared.json` under its
  own lock and nothing else. Other records, their locks and the directory stay,
  even when one of them is corrupt or locked. Nothing in the framework deletes
  `.aitask-gates/<id>/`. The archive step removes `declared.json`
  only.
- Record kinds stay apart. `claims_for_path` returns declaration rows only. A
  feature that adds its own record kind adds its own path lookup on top of
  `list_records`. One kind never raises, lowers or hides another.
- The latest timestamp of each path is stored together with the evidence for
  that same edit. A mutable, session-wide evidence field would attribute older
  paths to newer evidence. See "Observed edits" below.

### `declared.json`

| Field | Meaning |
| --- | --- |
| `schema`, `kind` | `1`, `"declared"` |
| `task`, `plan` | task id; repo-relative plan path |
| `section_digest` | sha256 of the section text after bookkeeping normalization |
| `planned_worktree` | the plan header's `Worktree:` value, or null (intent only) |
| `written_at`, `approved_at` | timestamps |
| `approved_plan_digest` | sha256 of the bookkeeping-normalized plan at approval |
| `checkout` | `unknown` |
| `state`, `reason` | `declared`, `partial`, `malformed` or `absent` |
| `entries` | `{path, kind, state, origin, resolved, new, declared_at}` |

An entry's `state` is `approved` or `proposed`, and its `origin` is `plan` or
`runtime`. `declared_at` is when the path first entered the record, and later
declarations keep it. Declarations store no process id: liveness comes from the
task lock.

Bookkeeping normalization is `aitask_questions.projection.normalize_bookkeeping`,
the same rule the Codex approval guard uses: every task-list checkbox is reset to
`[ ]`. Ticking a box therefore changes neither digest.

### Verbs

The plan file is read once into a buffer, and that buffer is both parsed and
digested.

- `declare <id>`: entries already approved stay approved while the plan still
  lists them, and new entries are `proposed`. The approval fields are left
  alone. A runtime entry stays `origin: runtime` and `proposed` even when the
  plan now lists it, so reverting a draft that listed it never drops it.
- `declare <id> --approved`: every plan entry becomes `approved`, and
  `approved_at` and `approved_plan_digest` are set from the same buffer. This is
  the only step that turns a runtime entry into `origin: plan`.
- `declare <id> --approved --expect-plan-sha256 <hex>`: binds the approval to
  the bytes the user approved. An attended question result carries the plan's raw
  SHA-256 in its `manifest`, and the Checkpoint passes that value. It is compared
  with the one buffer that is then declared. On a mismatch the call is a plain
  `declare`, followed by `APPROVAL_SKIPPED:<id>|plan_changed` (exit 0). A value
  that is not 64 lowercase hex digits, or the option without `--approved`,
  exits 2. It consumes no receipt and opens no question store.
- When a runtime entry and the plan list the same path with different kinds
  (file and subtree), every `declare`, approved or not, and so `restamp`, is
  refused with `CLAIMS_ERROR:kind_conflict:<path>` (exit 1) and the record is
  left as it was. A draft never changes a runtime entry's scope, and an approval
  never drops the file it lists. List the path with the runtime entry's kind to
  incorporate it.
- `add <id> <path>...`: adds runtime entries as `proposed`. A bad path is
  refused (exit 2). The plan is never edited. `add` never widens a plan entry:
  asking for `pkg/` when the plan lists the file `pkg` is refused with
  `widens_plan_entry:<path>` (exit 2) and the record is left as it was, so a
  runtime entry can never lower a confirmed overlap. The broader scope needs a
  revised, approved plan. A runtime file may be widened to a runtime subtree.
- `declare` and `add` validate the existing declaration under their lock, by the
  same rule `read_claim` uses: its structure, and its agreement with the plan
  section while that section is unchanged. A declaration whose plan section has
  changed is stale, not damaged, and may be redeclared. A damaged one is refused with
  `CLAIMS_ERROR:invalid_record:<problem>` (exit 1) and kept byte for byte;
  `clear` removes it.
- `restamp <id>`: grants approval only when the plan still equals the approved
  snapshot. The wrapper runs `aitask_gate.sh approval-check <id> plan_approved`
  once and passes that line to Python, together with the question-store project
  and state directory that the gate's own delegate uses. Only a `FRESH` or
  `BOOKKEEPING` verdict with a real occurrence, and an existing state database,
  leads to `Store.snapshot(occurrence, plan path)`. When that snapshot equals the
  plan buffer under bookkeeping normalization, the claim is stamped from that
  buffer. Anything else falls back to a plain `declare`, which keeps the
  recorded digest and grants nothing: a mismatch, an error, a missing database,
  or a `PROFILE`, `STALE`, `NOTES`, `UNBOUND` or `PREPARED` verdict. No approval
  storage, locking or lifecycle is added.
- `clear <id>`: see the registry contract above.

## Observed edits

The second record kind. An opt-in hook writes it after each finished `Edit` or
`Write` of Claude Code and each finished `apply_patch` of Codex, and
`ait who-edits` reads it. User-facing behaviour is in
`website/content/docs/commands/who-edits.md`. The evidence behind the rules is in
`edit_hook_feasibility.md`.

- Code: `lib/edit_observations.py` (capture, lookup, naming),
  `aitask_edit_hook.sh [codex]`, `aitask_who_edits.sh`,
  `lib/claude_edit_hook.{py,json}` (the settings entry;
  `ait setup --with-edit-capture`) and `lib/codex_edit_hook.py` (the entry in
  `.codex/config.toml`; `ait setup --with-codex-edit-capture`).
- Tests: `tests/test_edit_observations.py`, `tests/test_who_edits.sh`,
  `tests/test_edit_capture_setup.sh`, `tests/test_codex_edit_capture_setup.sh`,
  and the live scenarios `who_edits*` in `tests/lib/edit_hook_live.py`.

**The record** is `observed-<12 hex of agent+session>-<12 hex of checkout>.json`.
Its owner is the task whose lock the agent's process held at the edit, or
`_untasked`, so a session that switches tasks has one record per task.

| Field | Meaning |
| --- | --- |
| `schema`, `kind` | `1`, `"observed"` |
| `agent`, `session`, `checkout` | `claudecode` or `codex`, the native session id, the checkout's real path |
| `paths.<path>` | `{at, tool, host, pid, start, start_kind, session_task, lock_task, lock_state}` |

`lock_state` is `read`, `several`, `no_ref`, `unreadable`, `host_unknown`,
`no_agent`, `shared_service` or `delivery_unverified`. The path's whole entry is replaced, and only
by a later `at`. A record is validated as a whole, and only values that capture
can write pass. A damaged one is a gap for
readers, and the writer leaves it alone.

**Where an edit landed** comes from the file's real path, never from the agent's
directory. The main checkout and a confirmed integration checkout are recorded.
A task's own worktree is not: the lookup asks Git there.

**A Codex patch** can name several files. Only its header lines are read, never the
content. Each path is placed on its own, so one patch can be recorded in part. A
move records the old and the new path. A path that cannot be stored costs one line
on stderr and hides no other path. Each checkout has its own record, and one that is
busy or damaged does not stop the other. Codex sends no event for a failed patch, and an
event without its success text, or for a remote target, is ignored.

**Session label.** The lookup prints the first 8 characters of a Claude Code session
id and `…` with the last 8 of a Codex one. Codex ids start with a timestamp, so two
sessions started close together share their first characters.

**Shared services.** A lock names a task only when the process that holds it made the
edit. A Codex app-server can serve several panes, so an edit below it is stored as
`shared_service`, without a task. Codex started by the framework is not affected:
`tui.alternate_screen=never` in `CODEX_TUI_OVERRIDES` keeps it inside the pane's own
process.

**OpenCode is not supported.** In a normal launch all its sessions share one service
process. That service's environment holds the `TMUX_PANE` of whichever pane started
it, so an edit from another pane would be given to the wrong task. Only a
`--standalone` start has a process of its own, and the framework does not use it. A
test in `tests/test_edit_observations.py` builds this layout and checks that nobody
is named.

**Naming.** A session record alone never names a task. A lock matches on host,
process id and start time, and the lock branch's history is read for the second
of the edit (`LockHistory`). The commit to read is always passed in: the tracking
ref for an offline lookup, the commit `ls-remote` returned with `--fetch`. The
fetch leaves the tracking ref alone, so reading that ref afterwards would pass
stale evidence off as fresh. `name_task` holds the grading.

**Delivery.** Merging by time makes an older or equal event harmless. A callback
that the agent itself repeats gets a new time and is not recognized. A task is
therefore named only through the exact synchronous entry that setup installs;
otherwise the edit is stored as `delivery_unverified`. No call ids are stored.

**Git calls** go through one function, `git()`. Offline calls set
`GIT_NO_LAZY_FETCH=1` and an empty `GIT_ALLOW_PROTOCOL`, because reading a
missing object of a partial clone would otherwise download it. Every path is
passed with `--literal-pathspecs`. A failed call means "unavailable", never "no
lock" or "clean".

## Reading

- `read_claim(root, id)` never writes. Its `state` is `declared`, `partial`,
  `absent`, `stale` (the section changed, or the plan is gone), `malformed` or
  `unreadable`.
- A record is validated as a whole before it is used: every field above with
  its type, each entry's keys, a canonical path, no duplicate paths, and no
  approved runtime entry. When the section digest still matches the plan, the
  record must also agree with that section: the same state family, every listed
  path present with the same `(new)` marker, no plan entry the section does not
  list, and `declared` or `partial` exactly as the stored `resolved` flags of
  the listed entries say. Resolution is not re-run on a read. Any failure reads
  `unreadable` with reason `invalid_record:<problem>`, never as a smaller or
  empty declaration. So does a plan file that exists but cannot be read, and a
  store directory that cannot be searched.
- Approval follows the plan text. Entries read `approved` in two cases: the
  plan's normalized digest equals `approved_plan_digest`, or the plan is the
  approved text followed only by the workflow's closing sections
  (`## Post-Review Changes`, `## Final Implementation Notes`). Otherwise every entry
  reads `proposed` with reason `approval_unverified`. A stale, malformed or
  absent claim reads all-`proposed` as well. A claim counts as approved only when
  it is `declared`, its approval is verified, and every entry reads approved. A
  sole `none` counts. A runtime entry keeps the claim unapproved
  (`runtime_proposed`) until the plan lists it and is approved again.
- The closing-sections case is `plan-closing-notes/v1` of
  `aitask_questions/projection.py`. That rule compares texts, and the record holds
  only a digest. `closed_plan_approved_text` therefore cuts the plan before each
  closing heading until the part before the cut has the recorded digest. This
  reads an approval that is already recorded: `declare`, `restamp` and
  `approval-check` grant none because of it. When a plan was approved with closing
  sections in it, a further closing section keeps the approval, and text added
  inside an approved one ends it.
- A claim is stricter than that rule about the added text. The rule ends a fence
  at any fence marker and sees no indented heading, so it can take a new section
  for sample code or prose. `_adds_a_section` reads the added text with the fence
  rule of the list parser. Another first- or second-level heading outside a fence,
  indented by up to three spaces, ends the approval of the claim. A second
  `## Files to change` heading ends it inside a fence too. The verdict of
  `approval-check` does not change.
- When the file list is the approved plan's last section, closing sections change
  the blank lines at its end, and the section digest no longer matches. The record
  is then checked against the section of the recovered approved text, provided the
  current plan still has the same list. A changed or second list reads `stale`.
- `candidate_intent(root, plan_file, task_id=None)` returns a plan's list as
  `proposed` entries, resolved by the same rule as `declare`, so its `state`,
  `reason` and each entry's `resolved` match what a declaration of that plan
  would record. Plan entries never depend on the store. With `task_id`, it also
  returns that task's runtime entries, and `runtime_gap` names the reason when
  the declaration cannot be read. A runtime entry never changes a plan entry:
  when both name the same path with different kinds, the runtime one is returned
  as its own `origin: runtime` entry and the pair is listed in `kind_conflicts`
  (`{path, plan_kind, runtime_kind}`), the case `declare` refuses. It is meant for a pre-implementation check
  (t1719).
- `claims_for_path(root, path, checkout=None)` returns `(rows, gaps)`: one row
  for each declared entry that intersects `path`. A row carries `owner`, `path`,
  `entry_kind`, the effective `state`, `origin`, `checkout`, `declared_at`,
  `approved_at`, `written_at`, `claim_state` and `reason`. A gap names an
  unreadable declaration, or (owner `-`) a store directory that cannot be listed.
  A missing store is empty; an inaccessible one is never reported as empty.
  `list_records` reports the same store gap. A path that cannot be canonicalized raises
  `ValueError`, and the CLI exits 2.

Two entries intersect when they are the same file, when one file is under the
other's subtree, or when one subtree lies inside the other.

## The scan

The scan reads every live task's declaration and prints one verdict per task,
the intersections between them, and the changed files no task declared.

**Population.** Every task in the lock source or in `status: Implementing`. The
scan never calls the gate probe or the git history map. Liveness and age tier
come from the parallel-admission helpers (`classify_liveness`, `tier`).

- A provably dead holder is dropped.
- A claim older than 14 days is an advisory peer.
- Unknown liveness stays in. A lock on another host is never `dead`.

**Strict enumeration.** The status probe runs with
`probe_status_source(..., strict=True)`. An unreadable task file, an unreadable
directory, a missing or unterminated frontmatter, or a file with no `status:`
makes the whole probe unavailable (`incomplete:<n>`), never a partial `ok`.
Frontmatter is parsed by the framework's YAML reader (`task_yaml`), so a quoted
or commented `Implementing` counts, and a `status` that is empty, null or not
text is a failure. The
failing paths are in `parallel_admission_collect.last_status_failures`. The
default mode, which the admission checker uses, still reports `ok` with whatever
it could read.

**Degraded.** When either probe is unavailable, the scan line is
`SCAN:degraded`, every task reads `unknown` with reason
`probe_failed:<name>[:<reason>]`, and no `PAIR:` or `UNCLAIMED:` line is printed.
One `UNCLAIMED_UNKNOWN:population_incomplete` line stands in for the unclaimed
files.

**Pairs.** An intersection is `approved` only when both entries read approved
and both tasks are blocking-tier. Any other intersection is `proposed`.

| Order | Verdict | When |
| --- | --- | --- |
| 1 | `overlap` | The task has at least one approved intersection. |
| 2 | `clear` | Its own claim is approved, every blocking-tier peer's is too, and it has no intersection at all. |
| 3 | `unknown` | Everything else, with a reason. |

Proposed pairs, undeclared peers and unverified approvals elsewhere never lower
a confirmed `overlap`. Only a degraded or expired scan does. An advisory peer
never blocks `clear` by being undeclared, but its intersections are `proposed`,
and any intersection prevents `clear`.

**Unclaimed files.** The scan runs its own `git status --porcelain=v1 -z
--untracked-files=all` and reads the output as bytes. Each file inside a new
directory is listed separately, and both paths of a rename or copy are checked.
A dirty or untracked file that no scanned task's entries cover gets an
`UNCLAIMED:` line. A name that is not valid UTF-8, or that contains a control
character, is never printed. One `UNCLAIMED_UNKNOWN:unsupported_names|<n>` line
counts all such names. A git failure prints `UNCLAIMED_UNKNOWN:<reason>`.
Verdicts never depend on these lines.

### Output

Paths and reasons are encoded with `encode_path` (`%` and `|` escaped).

```text
TASK:<id>|<verdict>|<phase>|<claim state>|<liveness>|<planned worktree or ->|<reason>
PAIR:<a>|<b>|<approved or proposed>|<path>
UNCLAIMED:<path>
UNCLAIMED_UNKNOWN:<reason>[|<count>]
SCAN:<ok|degraded|expired>|<generated epoch or ->|<reason or ->
```

`PAIR:` lines are sorted, with `a < b`. `SCAN:` is always the last line. Every
content state exits 0. Misuse exits 2, and a refused or busy store exits 1 with
`CLAIMS_ERROR:<reason>`.

### The snapshot (`scan --max-age N [--wait S] [--refresh-timeout T]`)

The snapshot lets a poller read a shared result instead of scanning on every
tick. Its reader is `OverlapService` (`lib/claims_overlap.py`), which turns a scan
into overlap levels for a display. The shared status server runs it for all its
clients, and a monitor client runs its own only while no such server covers it
(`monitor_status_protocol.md`, "File overlaps"). The snapshot is
`.aitask-gates/.claims-scan`: a `GENERATED:<epoch>` line, then the protocol
lines.

- **One freshness predicate:** `is_fresh(generated, now, max_age)` holds when
  `0 <= now - generated < max_age`. An age of exactly N is expired, and a
  timestamp in the future is not fresh. Every check uses it: the first read, the
  re-check after taking the lock, each poll while waiting, and the result of a
  refresh.
- A snapshot is usable only when the store directories pass the symlink check,
  the file is a regular file (opened with `O_NOFOLLOW|O_NONBLOCK`, so a symlink
  or FIFO is never followed or waited on), and its `GENERATED` equals the
  timestamp on its own final `SCAN:ok` or `SCAN:degraded` line. Anything else is
  treated as no snapshot.
- A snapshot is never larger than the 8 MiB the reader accepts. When a scan's
  output is larger, `UNCLAIMED:` lines are dropped from the end and one
  `UNCLAIMED_UNKNOWN:truncated|<omitted>` line before `SCAN:` counts them. Every
  `TASK:` and `PAIR:` line is kept. If those alone do not fit, nothing is
  published and the fresh result is printed. A caller that refreshes prints the
  lines it published, so two calls inside the freshness window agree.
- A fresh snapshot is printed as-is.
- Otherwise the caller tries `.aitask-gates/.claims-scan.lock` without waiting.
  - **With the lock**, it checks again, then runs a fresh scan as a child under
    `bounded_run.run_bounded` with timeout T (8 s by default). The child's
    `GENERATED` is its own start time. The worst case is T plus `run_bounded`'s
    kill grace (`AIT_BOUNDED_RUN_GRACE`, 5 s by default).
  - Only complete output is published: exit 0, every line in the protocol, and
    exactly one `SCAN:` line at the end. It is written atomically. A timeout,
    a failure or incomplete output publishes nothing, and the caller prints the
    expired form (`refresh_timeout`, `refresh_failed`, `refresh_incomplete`).
  - Age is checked again before printing. A refresh that completes but is no
    longer fresh is still published, so a caller with a larger `--max-age` can
    use it. This caller prints the expired form with `refresh_too_slow`. Choose
    `--max-age` above the usual refresh time.
  - When the store cannot be opened for the lock, the caller prints the expired
    form with `store_unavailable:<reason>`.
  - **Without the lock**, it polls for a fresh snapshot for up to S seconds
    (2 by default), then prints the expired form with `snapshot_expired`.
- **The expired form** is `SCAN:expired|<old generated or ->|<reason>`. Every old
  `TASK:` line is rewritten to `unknown` with reason `snapshot_expired`, and no
  `PAIR:` line is printed. An expired snapshot never yields `clear` or `overlap`.
- **Callers that must be able to stop in time** pass the optional `cancelled`,
  `grace` and `may_start` arguments of `cached_scan`; `resolve_root` takes the same
  three and `timeout`. Without them both functions behave as described above.
  - `cancelled()` is polled. Once it is true, the child is stopped, nothing is
    published, and the answer is the expired form with reason `cancelled`.
    `resolve_root` raises `no_main_root`.
  - `grace` is the time between SIGTERM and SIGKILL for that child.
  - `may_start()` is asked once, by `run_bounded` itself, right before the child
    would start: the snapshot was read, the lock is held, and the runner has
    prepared its files. If it says no, nothing starts and the answer is the expired
    form with reason `not_started` (`resolve_root` raises `not_started`). It does
    not stop a child that already runs.
  - **The lock outlives a killed scan.** `run_bounded` waits only for the process
    it started, and a child of that process can live a little longer. With any of
    the three, the lock is released only once the whole process group is gone. If
    that takes more than 0.5 s, `cached_scan` returns and a small thread keeps the
    lock and releases it when the group ends, without another scan in that
    process. Until then a reader that needs a newer snapshot gets
    `snapshot_expired`.
  - **Known limit:** if that thread cannot be started, for example because the
    system is out of threads, the lock stays held until the process ends or
    calls `cached_scan` again. The answer then has reason `lock_cleanup_failed`,
    and `OverlapService` logs the process id to end.
- Without `--max-age`, the scan runs fresh in-process and leaves the snapshot
  alone.
- Every timing value must be finite: `--max-age` and `--refresh-timeout` above
  0, `--wait` 0 or more. Anything else exits 2.

## Limits

- The signal starts mostly `unknown`. A task with no declaration reads `unknown`,
  and one undeclared live peer is enough to prevent `clear`.
- An approved but incomplete list can read `clear` over a real overlap. Task A's
  approved list is `src/a.py` and task B's is `src/b.py`. A then edits `src/b.py`
  too, without `ait claims add`. Both keep reading `clear`: the scan reads
  declarations only, and does not consult observed edits.
- The scan shows what tasks intend to edit. A file edited without the list or
  `add` stays invisible to it. `ait who-edits` can show such an edit for one
  file, where the opt-in hook is installed.
- Until t1719 lands, nothing warns before implementation starts.
- Approval follows the plan text. Any change except ticked checkboxes and the
  closing sections at the end, appended progress notes included, turns a task's
  rows `unknown` until its next approval.
- A claim can read `approval_unverified` although only closing sections were
  added:
  - blank lines at the end of the approved plan were removed at the same time, so
    the digest no longer finds the approved text;
  - the last line of the approved plan ends in spaces or tabs;
  - the closing sections hold a nested code example that `plan-closing-notes/v1`
    misreads, for example a four-backtick block with a three-backtick block and a
    `##` heading inside it;
  - the closing sections quote a `## Files to change` heading in a code block.

  Approving the plan again restores the approval.
- Two kinds of new section in the added text are not noticed, and the approval
  stays: a heading written as a line of text underlined with `---` or `===`, and a
  heading after a list item or quote whose code block opens on the bullet's own
  line or is never closed. A second `## Files to change` heading is always noticed.
- When the file list is the plan's last section, a claim can read `stale`
  (`section_changed`) although the list is unchanged. It takes a plain `declare`
  after the closing sections were added, and then another change to the blank
  lines between the list and those sections. A plain `ait claims declare <id>`
  restores the match and keeps the approval.
- A declaration recorded before inline code in three backticks stopped opening a
  fence can lack a file that the list has below such a line. While the section is
  unchanged it reads `invalid_record:entry_missing`, and `declare` and `add`
  refuse it. To recover:
  1. Rewrite that line in the plan's `## Files to change` section, for example
     with single backticks. The claim then reads `stale` and can be declared again.
  2. Run a plain `ait claims declare <id>`. It adds the missing file as
     `proposed`; no file is approved by this.
  3. Have the plan approved in the normal way.

  Files added with `ait claims add` are kept as `proposed`. `ait claims clear`
  would drop them.
- It covers the tasks of this machine's checkout. Claims made elsewhere are not
  visible.
- A refresh can take its timeout plus the kill grace. A caller that cannot wait
  sees the expired form.
