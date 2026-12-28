# Sitrep: the per-repo todo steward

Sitrep keeps **one persisted todo list per repository** so finished or frozen
agent windows can be closed without losing their follow-up information (follow-up
tasks, "push main", a trail's next wave). It is advisory-only: the sitrep agent
never picks a task, pushes, commits, edits code, or types into another pane. The
one pane anything types into is the sitrep agent's own, and only from the sitrep
TUI when the user presses a request key (`t` `a` `w` `T` `n` `N` `D` `v`). That delivery is
guarded: it refuses a busy or moded agent, uses an identity-checked, acked paste,
and proves the composer before every Enter
(`.aitask-scripts/monitor/agent_request_delivery.py`).

User-facing pages: `website/content/docs/workflows/sitrep.md`,
`website/content/docs/skills/aitask-sitrep.md` and the TUI's
`website/content/docs/tuis/sitrep/` (`_index`, `how-to`, `reference`).

## Components

| Piece | Entry point | Core | Role |
|---|---|---|---|
| store + writer | `.aitask-scripts/aitask_sitrep_todo.sh` | `lib/sitrep_todo.py` | the ONLY writer of `.aitask-sitrep/` (mutex, atomic writes, rolling backup, CAS by store-wide rev) |
| harvest | `.aitask-scripts/aitask_sitrep_harvest.sh` | `lib/sitrep_harvest.py` | finished agents' wrap-ups → triage, task and trail items + retained passages; the confidence check; receipts gate `drop` / `purge` |
| review corpus | `aitask_sitrep_harvest.sh case` (= `ait sitrep case`) | `lib/sitrep_corpus.py` | uncertain output kept verbatim with diagnostics and one review item; list / show / read / review / replay / export |
| next-sibling records | the harvest's hook; `aitask_sitrep_harvest.sh next-sibling --parent <P>` (= `ait sitrep next-sibling <P>`, the skill's `>ns`) | `lib/sitrep_next_sibling.py`, `lib/task_siblings.py` (shared with the monitor) | one record per parent with pending children: which child to pick next, its source, reason and evaluation time, with the initial recommendation kept as history |
| crash detector | `aitask_sitrep_harvest.sh crashed` | `lib/sitrep_crash.py` | one `recover:t<N>` recovery item per task whose agent is gone (crashed / orphan / stale lock), with a retained evidence survey; written only through `recovery-apply` |
| focused review | `ait sitrep focus <verb>` → `.aitask-scripts/aitask_sitrep.sh` | `lib/sitrep_focus.py` (stdlib; reuses `lib/frozen_sitrep.py`'s evidence and `lib/sitrep_harvest.py`'s writer route) | one frozen agent: resolve it, report its capture identity and harvest state, serve the whole capture in bounded chunks, keep passages, run its lease-bound harvest, record that the review is done |
| processing status | (library only) | `lib/frozen_processing.py` | where one frozen agent stands: drop eligibility, harvest, review, triage, open decisions, finished or not, and the next action; read-only |
| refresh | `.aitask-scripts/aitask_sitrep_refresh.sh` | `lib/sitrep_refresh.py`, `lib/sitrep_direction.py` | deterministic re-check of task, push, trail and recovery items, then the freshness of every direction (Part 1 only); `snapshot` and `recheck` for a direction proposal |
| priority questions | `.aitask-scripts/aitask_priority.sh pending\|keep\|settle` | `lib/priority_pending.py` (on `lib/priority_assess.py`) | which follow-up tasks need a priority assessment, which assessments wait for the user, and whether each still holds (see *Priority questions*); no model call |
| window + facts | `ait sitrep` → `.aitask-scripts/aitask_sitrep.sh` | `open`: `monitor/sitrep_open.py` → `monitor/monitor_core.py` `spawn_sitrep`; `root` / `triage`: `lib/sitrep_cli.py` (stdlib; lib/ never imports the monitor package) | opens the sitrep agent in its own window; read-only facts for the skill |
| TUI | `ait sitrep tui` → `.aitask-scripts/aitask_sitrep_tui.sh` | `sitrep_tui/` (`sitrep_tui_app.py`, `_model`, `_widgets`, `_actions`, `_requests`, `_trails`); delivery in `monitor/agent_request_delivery.py` | the list's read views, the deterministic actions (harvest + refresh, dismiss, restore, pick, board / trails jumps, push command), the guarded requests into the agent |
| agent | `/aitask-sitrep` | `.claude/skills/aitask-sitrep/SKILL.md.j2` | triage, situation text, trail reports, pick advice, answers from the sources, Q&A log; handles the requests the TUI types |
| monitor surface | `h` / `S` in `ait monitor` and `ait minimonitor`, `S` and the Sitrep row in the TUI switcher | `monitor/sitrep_close.py` (`SitrepCloseMixin`) | harvest-and-close, open the sitrep window, the `sitrep N now` count; the maintenance `harvest all` pass |

Each helper's header is its wire contract (verbs, result lines, exit codes); the
store's consumer contract is the fixture `tests/fixtures/sitrep/`. The
maintenance pass (`lib/maintenance_pass.py`) runs `harvest all`, then per
project root the crash detector and then refresh, so a pass re-checks the
recovery items it just wrote.

## The store

`<main worktree>/.aitask-sitrep/`, gitignored, never committed. `todo.md` holds
Part 1 (one block per direction, with its record and situation text; items
grouped Pick now / Next / Waiting / Recently done / Dismissed) and Part 2 (one
context entry per item: a **map, not a summary** — background, origin, the
item's direction, source pointers, related items). `qa.md` is the
dated Q&A log. `sources/<hex>.txt` are retained, content-addressed passages, so a
pointer survives the frozen capture being dropped. `raw/<hex>.txt` are whole
raw inputs of review cases (below), kept byte for byte; `cases/<hex>.txt` are
the trusted review-case records. `baselines/<hex>.txt` are direction baseline
snapshots (see *Directions*).

`todo.md` is **format 5**. Formats 1 to 4 are still read, byte for byte, and
the first write that changes such a file upgrades it. A checkout whose writer
is older than the store's format reads the store as unusable and writes
nothing (exit 4) until it is updated, and a monitor or sitrep TUI started
before the upgrade needs a restart. Two guards keep such a checkout's `restore`
from rolling the store back:

- The write that upgrades `todo.md` installs the previous generation,
  re-rendered in format 5, as `todo.md.bak`, and keeps the original bytes as
  `recovered/todo.md.format<N>.<timestamp>.<pid>`. An older `restore` installs
  any backup its own parser accepts, so no such backup may sit behind a format-5
  file.
- `restore`, in both forms, refuses a live file whose format is newer than the
  writer supports. Such a file is not damaged; the checkout is the old one.

One store per repository: every helper maps its root to the main worktree
(`sitrep_harvest.canonical_root`; a linked or removed `aiwork/<task>` worktree
maps to the repository that owns it). Harvest and refresh always write
`<canonical root>/.aitask-sitrep` and ignore an outer `AITASK_SITREP_DIR`; only
the writer honours that variable (relative to its cwd), so the skill runs from
the main worktree root (`ait sitrep root` checks it).

## Directions

A direction is a line of work: a slug (`[a-z0-9][a-z0-9_-]*`) that items name
in their context, with a record and situation text in Part 1. The store keeps
the records and the membership rules; the refresh, the skill and the TUI build
on what this section states. The wire lines of every verb are in the header of
`aitask_sitrep_todo.sh`.

### The record

A block in Part 1 has a heading, exactly nine header lines in a fixed order,
then the situation text:

```
#### sitrep | rev=14
- title: Sitrep work directions
- rank: 1
- trails: art:trail-sitrep-1
- next: t2335_2
- summary: Store format landed; skill and TUI children open.
- digest: 7c95381666ea18be
- freshness: stale
- checked_at: 2026-11-20T10:00:00Z
- drift: member_closed:2:c2+c5, trail_stale:1:art:trail-sitrep-1
Harvest is next; refresh waits on it.
```

An empty value is the bare key (`- title:`). The header always has nine lines,
so situation text is never read as a header field.

| Field | Value | Written by |
|---|---|---|
| `rev` | a stamp from the store-wide `next_rev` counter | every change to the block |
| `title` | one line, at most 120 characters | `direction-set` |
| `rank` | the ranked directions hold exactly 1..k | `direction-rank`; `direction-remove` closes a gap |
| `trails` | up to 8 `art:trail-…` handles (at most 132 characters each) | `direction-set` |
| `next` | a task ref or an item id `c<N>`; advisory | `direction-set` |
| `summary` | one line, at most 400 characters | `direction-set` |
| `digest` | the name of the baseline snapshot the summary was written from | `direction-set` |
| `freshness` | `current`, `stale` or `unknown` | `direction-freshness --batch` |
| `checked_at` | `never` or a timestamp | `direction-freshness --batch` |
| `drift` | up to 32 reasons, one per cause code | `direction-freshness --batch` |

The parser refuses a file that breaks one of these rules (exit 4):

- `summary` and `digest` are both set or both empty.
- `current` needs a digest and no drift reason. `stale` needs at least one
  reason. A freshness other than `unknown` needs a `checked_at`.
- A block that holds no situation text and no title, rank, trails, next or
  summary does not exist. A write that leaves one drops it.

The rev covers the block, header and situation text together. It does not
cover membership.

The situation text has two writers. `situation <slug>` sets or clears it and
takes an optional `--expect-rev absent|<rev>`, checked under the lock
(`STALE:` / `ABSENT:`, nothing written); the skill always passes it.
`direction-set --with-situation` writes it together with a summary: stdin is
the summary on line 1 and the text after it, and the two change in one write or
neither does.

### Membership

- An item is in the direction its context names (`- direction: <slug>`;
  formats 1 to 3 spell the key `theme`). Nothing about members is stored in the
  block.
- `crashed-agents` is reserved. Its members are the `recover:` items whose
  context names no direction. Context input that names it is refused, and
  `direction-assign` never moves a `recover:` item. It has a record, a rank and
  situation text like any other direction.
- A direction is known when it has a block or at least one member.
- `sitrep_todo.py` has the read helpers: `item_direction`, `direction_members`,
  `pending_members` (state `open` or `unknown`), `known_directions`,
  `unassigned_items` and `direction_stamp`.
- `direction-assign --batch` changes only the direction key, for several items
  in one all-or-nothing write guarded by each item's rev. An item with no
  context entry gets the minimal one that can hold the key.
- It checks item revs, not the directions'. Per block that gained or lost a
  member it prints `DIRECTION:<slug>|updated|<rev>`, or `…|unchanged|<rev>` when
  the block already read `unknown` and so was not rewritten. That rev says
  where the block is now. It does not say that nothing else changed the block
  since a caller's earlier read, so a caller that goes on to `direction-set`
  first compares the block's saved fields and situation text with what it read.
- A write that changes membership resets the freshness of every block that
  gained or lost a member to `unknown`.
- Clearing the situation text (`situation <slug>` with empty input) removes the
  text only. `direction-remove` deletes the block. In both cases the members
  keep naming the direction, and it stays listed from them with no record.

### Freshness and the membership stamp

`direction-set` can only reset freshness to `unknown`; it never writes
`current`. The refresh writes the verdict with `direction-freshness --batch`,
which sets `freshness`, `checked_at` and `drift` and nothing else.

A verdict also depends on inputs in the store that the direction's rev does
not cover. `direction_stamp` is 16 hex characters over all of them, and
`directions` prints it:

- the members' ids and item revs, so it moves when a member is added, removed
  or changed in any field;
- the rev of the item a `next: c<N>` points at. That item need not be a
  member, and closing it changes neither the block nor the member list.

Each batch line carries the stamp the verdict was computed from, and the writer
applies the line only while both the rev and the stamp still hold. Task files
and trail artifacts are outside the store and cannot be checked under its
lock, as for item refresh.

### Drift reasons

A reason is `<code>`, `<code>:<count>` or `<code>:<count>:<k1>[+<k2>[+<k3>]]`.
Each cause code appears once. The count is the number of causes that share the
code, and the sample names at most three of them, so `member_closed:17:c3+c5+c8`
stands for seventeen closed members. `sitrep_todo.aggregate_drift` builds
reasons from `(code, key)` pairs. A key that does not fit the key grammar (at
most 132 characters, the longest legal artifact handle) is left out of the
sample and still counted. The store checks the grammar; the refresh owns the
vocabulary of codes.

### Baseline evidence

The digest names a file, `baselines/<digest>.txt`, written by
`retain-baseline`: the snapshot of the inputs the summary was written from. A
hash could say that the inputs changed and nothing about what changed.

```
sitrep direction baseline v1
direction: sitrep
member: c1|open|t2175_2
member: c6|open|push:main@1a2b3c4d5e6f
task: t2175_2|Implementing
trail: art:trail-sitrep-1|3f9a1c0b77de:current
next: t2175_2|valid
```

- Lines are `<kind>: <key>|<value>`, kinds in the order `member`, `task`,
  `trail`, `next`, sorted by key within a kind, with at most one `next` line.
  Each input is one line with a stable key, so a specific drift reason is a
  difference between two lines.
- Only the pending members are listed. Items are never deleted, so listing the
  closed ones would make every snapshot grow with the direction's history.
- A member's value is `<state>|<ref>`. The store treats the other values as
  opaque; the refresh defines them.
- A snapshot is at most 256 KiB and is never truncated. Above that,
  `retain-baseline` refuses it and the direction keeps its record: no new
  summary can be saved, and the refresh reports `unknown` with
  `baseline_too_large`. An ordinary direction can then be split.
  `crashed-agents` cannot, so that outcome stands until its pending items
  shrink.
- A baseline is trusted only when `load_baseline` returns `ok`: a regular file
  whose bytes hash to its name, in the snapshot grammar, for this direction.
  `direction-set` refuses any other status. `direction-freshness` answers
  `KEPT:<slug>|baseline_<status>` to a `current` or `stale` line over one,
  and `check-sources` reports `SOURCE_INVALID`.

### The freshness verdict

The refresh computes the verdict (`lib/sitrep_direction.py`), never the agent.
After its item write it reads the store again, so a direction sees the item
states the same pass just wrote, and for every direction it builds the snapshot
of the inputs as they are now.

| Line | One line per | Value |
|---|---|---|
| `member` | pending member | `<state>\|<ref>` |
| `task` | task ref a pending member names (`t<N>[_<M>]` or `<project>#<N>[_<M>]`, any item kind) | the status of an active task; `archived:<status>`; `folded:t<N>` when the file is gone and another task's `folded_tasks` lists it; `missing`; `unreadable` |
| `trail` | handle in `trails` | `<12 hex>:current` or `<12 hex>:stale`: the content hash of the trail and its drift verdict; `unreadable` |
| `next` | the `next` pointer | `valid` (a pending item, or an active task that is not Done or Folded), `closed`, `missing`, `unreadable` |

- An input that cannot be read has the value `unreadable`. It is never left
  out, so a summary can be saved while a trail or a cross-repo task is out of
  reach.
- A trail is fetched once. Its hash and its drift verdict both come from the
  bytes of that one fetch (the drift helper gets them as a file). Resolving the
  handle a second time could pair one version's hash with another's verdict.
- `recover:` and `push:` refs get no task line.

The evidence has three parts. Each is collected by itself, so none hides
another:

| Part | When | Reasons |
|---|---|---|
| never summarised | the record has no digest | `never_summarized` |
| could not be read | the snapshot is above the size limit | `baseline_too_large` |
| | the record's baseline is not `ok` | `baseline_unreadable` |
| | a value is `unreadable` now | `trail_unreadable`, `task_unreadable` (one cause per key) |
| | the check did not finish (an error, the deadline) | `check_incomplete` |
| classified differences | the baseline is `ok` | the codes of the next table |

| Verdict | Condition | Reasons written |
|---|---|---|
| `unknown` | something could not be read | everything that was established: `never_summarized`, the unreadable inputs and the classified differences |
| `stale` | otherwise, no digest | `never_summarized` |
| `current` | otherwise, the snapshot's digest equals the record's | none |
| `stale` | otherwise | the classified differences, or `inputs_changed` when there is none |

So a baseline saved over an unreadable trail never reads `current`: while the
trail is unreadable the verdict is `unknown`, and once it can be read its line
differs from the saved one.

| Code | A baseline line and the line now |
|---|---|
| `member_added` | a member line that the baseline does not have |
| `member_closed` | a baseline member that is still a member and is now done or dismissed |
| `member_removed` | a baseline member that no longer names the direction |
| `task_completed` | a task value that became `Done` |
| `task_archived` | a task value that became `archived:…` |
| `task_deleted` | a task value that became `missing` |
| `trail_stale` | the trail's verdict became `stale`; the key is `<handle>=<the trail's first drift code>` when that fits, else the handle |
| `trail_new_version` | the trail's hash changed |
| `next_invalid` | the same `next` key, with a value that is no longer `valid` |
| `inputs_changed` | the digests differ and no line difference has a code (a task going from Ready to Implementing, a member's state or ref, a changed trail or `next` key) |

Reasons are written in the order of these tables.

- **`checked_at` means "verdict last changed".** A verdict equal to the stored
  one (freshness and reasons) sends no batch line, so the block keeps its rev
  and its stamp. A run reports such a direction as `unchanged`.
- A direction with no block cannot hold a verdict. The run reports it
  (`no_record`, stale with `never_summarized`) and writes nothing.
- Directions run in the check time the item pass leaves. The one the deadline
  interrupts is written `unknown` with `check_incomplete`. The ones after it
  are not reached, keep their stored verdict and are counted in a warning.
  They take turns by the refresh's attempt ledger, oldest attempt first, so a
  trail that never answers cannot starve the others.
- The pass never fails the run. Its failure is one warning line and the item
  results stand.
- Every run that reads the store also prints the number of pending items in no
  direction, with or without directions. Priority questions are left out of that
  number: they are not a line of work.

The wire lines (`REFRESH_DIRECTION`, `REFRESH_DIRECTIONS`,
`REFRESH_UNASSIGNED` and the direction warnings) are in the header of
`aitask_sitrep_refresh.sh`.

### Saving a proposal

The baseline must be the evidence the summary was written from.

1. When a proposal is drafted, the snapshot of each proposed member set is
   retained and each summary is written from its snapshot
   (`aitask_sitrep_refresh.sh snapshot`). A baseline is never taken again at
   write time.
2. The user confirms once.
3. Before the first write, every snapshot is computed again
   (`aitask_sitrep_refresh.sh recheck`, which exits non-zero unless every
   digest is the same and every retained baseline still loads as `ok`). A
   different digest means the evidence moved during the confirmation: nothing
   is written and the proposal is revised. This is the check that sees inputs
   outside the store, such as a task that closed. A baseline that no longer
   verifies fails it too, with `baseline_unreadable`, because `direction-set`
   would refuse it after the assignments had been written.
4. The writes run in this order: `direction-assign --batch`, then
   `direction-set` per direction, then `direction-rank`.
5. Under the lock, `direction-set` compares the baseline's member, trail and
   next lines with the store. A difference answers
   `EVIDENCE_CHANGED:<slug>|<kind>|<key>` and writes nothing.

Both verbs read one line per direction from stdin,
`<direction>|<members>|<trails>|<next>` (and `|<digest>` for `recheck`), where
each of the three inputs is `=` for "as stored", `-` for none, or a value. They
run under the refresh's deadline, and a prefix of results is never a success:
the final `SNAPSHOTS:` or `RECHECK:same` line needs a result for every
requested direction from a worker that finished. A run that was cut short names
the missing directions and ends `…_FAILED:incomplete|<done> of <requested>`
with exit 1. A proposal the writer would refuse is refused here first (exit
2): an unknown member, or a `next` item that does not exist.

Three rules keep every stop of that sequence consistent:

- **A move touches two directions.** One `direction-assign` line names the
  destination and takes the item out of its source. It is sent only while both
  are in the confirmed proposal. When one of them is dropped the move is
  cancelled, the other's member set changes back, and its snapshot is taken
  again before the user confirms.
- **A summary and the text that must agree with it are one write.**
  `direction-set --with-situation` saves both or neither. A separate
  `situation` call after the sets could be cut off by a refused
  `direction-rank`, leaving a new summary beside an old text.
- **A proposal that changes only the rank has no proposal line.** `snapshot`
  and `recheck` refuse empty input, and no summary is being saved, so such a
  save skips both; `--expect-ranked` and the revs guard it. Unranking every
  ranked direction is `direction-rank --expect-ranked <order> --clear` with no
  input: the verb refuses an empty order without `--clear`.

Leaving a direction out of a proposal drops the proposed edits to it, and
nothing else:

- No `direction-assign` line and no `direction-set` is sent for it, so its
  saved record, summary and members stay.
- Its rank stays too, and that needs care, because `direction-rank` replaces
  the whole order and unranks every ranked direction its input does not name
  (a block that held only its rank then goes). The rank input is therefore
  always the complete order to save: every direction that is ranked now, in
  its place, plus the newly ranked ones. A ranked direction is left out of the
  input only when the user explicitly asked to unrank it.
- `direction-remove` deletes a saved record and leaves its items assigned. It
  is for an explicit request to delete a direction.

Nothing is rolled back after a refusal, because each state is valid by itself:

| Refused step | Already saved | State |
|---|---|---|
| `direction-assign` | nothing | unchanged |
| `direction-set` for one direction | the assignments, and the records set before it | that direction has its new members, its previous record or none, and freshness `unknown` |
| `direction-rank` | the assignments and records | the previous order stands; each saved record's summary and situation text agree |

`direction-rank` replaces the whole order from one list and takes
`--expect-ranked`, the full ranked order the caller saw. A rank that another
session added changes no other direction's rev, so without that check it would
be cleared by not being named.

## The sitrep window

`ait sitrep` (default verb `open`) focuses the repository's sitrep agent or
launches it. `monitor_core.spawn_sitrep(monitor, target_root=, session=,
select_window=, agent_string=)` is the one implementation. The TUIs' `S` key
runs it through the CLI, `ait sitrep open --root <r> --session <s>`, naming the
selected agent's (or switcher session's) session; `--session` must name an
existing session (exact `has-session -t =<s>`), else `SITREP_REFUSED:no_session`.
It returns `SitrepSpawn(status, pane, window, detail, tui)` with status
`spawned`, `added_tui`, `respawned_agent`, `focused`, `focus_failed` (a sitrep
exists but the initiator was not moved to it, which the open reports instead
of claiming the focus; its detail is `focus_failed`, `focus_skipped`,
`focus_absent` or `focus_<reason>` for a missing inference, see **The initiator
is inferred**; `--no-select` /
`select_window=False` reuses it without switching) or `refused`.
`pane` is always the agent's pane; `detail` is a comma-joined warning list
(`companion_not_spawned`, `tui_not_spawned:<why>`, `tui_moved`, `tui_not_moved`,
`focus_failed`, `focus_skipped`), one `SITREP_WARN:`
line each. `--root` is
validated once, inside the Python parsers (`sitrep_cli.root_arg`: empty or a `..`
segment → exit 2, every spelling, abbreviations disabled).

- **Placement.** Its own window `agent-sitrep` (`-<n>` when the session already
  holds that name; `SITREP_WINDOW_RE` in `lib/sitrep_harvest.py`), cwd = the
  canonical root, holding two **roles** and a companion:

  ```
  +----------------+------+
  | sitrep agent   | mini |
  +----------------+ mon  |
  | sitrep TUI 40% |      |
  +----------------+------+
  ```

  The TUI (`ait sitrep tui --root <root>`, `monitor_core.sitrep_tui_command`) is
  a detached `split-window -v -l 40%` under the agent; the minimonitor is
  `maybe_spawn_minimonitor(..., agent_pane=, explicit=True,
  force_companion=True, full_height=True, detached=True)` — tmux `-f`, so it is
  a full-height right column rather than a split of the agent's cell, and `-d`
  with no refocus, so it never changes the window's active pane. The sitrep window always
  gets one, whatever `tmux.minimonitor.auto_spawn` or
  `companion_window_prefixes` say (the occupancy, pane-count and lock gates
  still apply). The `agent-` prefix keeps the agent a normal agent for the
  monitor.
- **Four-way spawn** (`find_sitrep_roles` → `(ok, agent, tui)`, one
  `list-panes -a` read; a TUI stamped for the root counts in ANY window):

  | agent | TUI | action | status |
  |---|---|---|---|
  | live | live | jump the inferred initiator to the agent | `focused` / `focus_failed` |
  | — | — | new window (`-d`): agent, then the TUI (a TUI failure is a warning) | `spawned` |
  | live | — | split the TUI under the agent | `added_tui` |
  | — | live, agent slot empty | `split-window -v -b -l 60%` above the TUI | `respawned_agent` |
  | — | live, slot occupied | new window with the agent; `join-pane -d` moves the TUI under it | `spawned` + `tui_moved` |

  The CLI prints one line per status (`aitask_sitrep.sh` header):
  `SITREP_SPAWNED:<pane>|<session>:<window>`, `SITREP_ADDED_TUI:…`,
  `SITREP_RESPAWNED_AGENT:…`, `SITREP_FOCUSED:<pane>` (exit 0, followed by 0+
  `SITREP_WARN:<item>` lines), `SITREP_FOCUS_FAILED:<pane>` and
  `SITREP_REFUSED:<reason>` (exit 1). `<pane>` is always the agent's.

  The agent slot is empty when the TUI's window holds nothing but the TUI and
  helpers (`classify_window_panes`). A **frozen** sitrep agent is an occupant
  (frozen first), and so are a dead pane or a user's shell: the replacement is
  never split over them. The frozen session stays untouched in its window with
  its companion, the one TUI moves to the new agent, and each window then lists
  exactly one agent pane — so each window's minimonitor follows the right one.
  A respawned agent gets the companion cleanup hook (`window_companion_pane`).
- **Focus contract.** tmux keeps one current window per session, shared by
  every client viewing it, and one active pane per window. So `spawn_sitrep`
  distinguishes a *client switch* (it chooses a client's session, window or
  pane) from a *shared-view change* (a session's current window or a window's
  active pane changes, and every viewer of it sees that).
  - **Never:** switching any client other than the inferred initiator, and
    changing any selection as a side effect of *creating* something. The new
    window (`new-window -d`), every role split
    (`TmuxLaunchConfig.split_detached`) and the companion (`detached=True`) are
    created detached; nothing is refocused and no active pane is restored, so a
    viewer who picks another pane during a repair keeps it.
  - **Expected shared-view changes:**
    1. The guarded jump (below) makes the agent's window the current window of
       its session and the agent its active pane. Every client viewing that
       session at that moment sees it: on a cross-session jump, the
       destination session's existing viewers; on a same-session one, every
       other viewer of it, including one that attached after the inference.
       No other client's session changes.
    2. The relocation (`join-pane -d`) takes the TUI out of its occupied
       window; a viewer whose active pane was the TUI falls back to another
       pane of that same window (tmux's choice). Its session and window are
       unchanged.
- **The initiator is inferred.** With `select_window`, `_sitrep_initiator`
  reads `list-clients` once, right after the role lookup and before anything
  is created (one server-wide read: it does not depend on `-t` or on which
  client routes the command, so a control-routed `monitor.tmux_run` is fine).
  - The candidates are the clients whose current pane is the caller's pane
    (`caller_pane`, the `TMUX_PANE` of the process that asked) and that are
    neither control clients nor read-only (`#{client_readonly}`; a read-only
    terminal reports control 0 but cannot type, so it never asked).
  - Exactly one candidate is the inferred initiator. None is `no_client`; two or
    more are `ambiguous` (clients of one session share the current window, so
    they cannot be told apart); a row that cannot be parsed fails the read
    closed (`unreadable`, because it could hide a second viewer); a missing or
    malformed caller pane is `no_pane`.
  - `display-message -t <caller pane>` is not used: with nobody viewing the
    caller's session it names a terminal in another session, and with two
    viewers it names the newest (measured on tmux 3.8 and 3.3a).
  - tmux records no trigger-time client, so the rule infers the requester and
    can be wrong. Between the key press and the read, the initiator can leave the pane while
    a writable bystander who was already viewing it stays, or leave while one
    other writable client arrives; input can also come from `send-keys`. The
    lone remaining viewer is then moved: still at most one client, and only one
    on the caller's pane.
  - Without an inference nothing is moved. `focused` then reports
    `focus_failed` with detail `focus_no_client` / `focus_ambiguous` /
    `focus_unreadable` / `focus_no_pane`; a spawn or repair warns
    `focus_skipped` for `ambiguous` / `unreadable` and is silent for
    `no_client` / `no_pane`.
- **The jump.** Every move is `switch_client_to_pane` of the inferred
  initiator: on `focused`; at the end of a repair (`added_tui` /
  `respawned_agent`); and on a cold spawn. There an initiator in the target
  session is moved immediately after the agent window exists and is stamped,
  before the TUI split, the relocation and the companion, and only while it is
  still in its inferred session and on the caller pane (`from_session` and
  `from_pane`, checked in the same dispatch as the move). The move is pinned to
  that session's id, so the initiator never changes session. A user who
  navigates during startup, including between the creation and the stamp,
  therefore stays where they went; the jump then reports `left`, silently. An initiator in another session is moved after the companion,
  wherever it went during startup.
  The identity check and the move are one tmux dispatch, `switch_client_to_pane`
  (`lib/agent_launch_utils.py`). It is an `if-shell -F` whose condition must
  EXACTLY match that client's name AND pid, followed by one
  `switch-client -c <name> -t $S:@W.%P`. The full target makes tmux refuse a
  pane that died or moved, without moving anything. As a result, a terminal
  that took the initiator's freed pty name is never moved.
  - On tmux 3.4 or newer the check loops over every attached client (`#{L:}`).
  - On older tmux it can only test the client tmux resolves for the
    dispatching process's context. That is the initiator in the normal
    `sitrep_open` call, which runs with the caller's `TMUX`/`TMUX_PANE`.
    When tmux resolves another client, nothing moves and the open warns
    `focus_skipped`.

  The outcomes:
  - The initiator is moved.
  - It is **confirmed** gone and nothing moves, silently. On 3.4+ the client
    loop no longer finds that name and pid. On older tmux this is confirmed only
    when no client at all resolves.
  - Its identity **cannot be confirmed** and nothing moves, with a
    `focus_skipped` warning. This happens on older tmux when it resolves another
    terminal, including when the initiator has detached while another terminal
    stays attached.
  - Only for the early same-session jump: the initiator is attached but no
    longer in its session on the caller pane (`left`), and nothing moves,
    silently. The pane test passes when the caller pane is its window's active
    pane and the initiator is in that window's `#{window_active_clients_list}`.
    It cannot use the `#{L:}` client loop, because inside it `#{pane_id}` is
    the dispatch target's pane, not each client's (measured on tmux 3.8 and
    3.3a). The session test is needed beside it: a session of the same group
    shares the window and its active pane, so a client that switched to it
    passes the pane test. It is `#{==:#{client_session},#{session_name}}`
    with the dispatch targeted at `$S:@W.%P` (the source session's id, the
    caller pane's window id): inside the loop `client_session` is each
    client's own and `session_name` the target's, both expanded by tmux, so no
    session name is spliced and any name tmux accepts works, spaces included.
    For the same reason the destination's session id is read from the session
    name (`tmux_session_scope_target`, passed as an argv value), not from the
    agent pane, whose read can name any session of the group.
  - A tmux error warns `focus_failed`.
- **Agent exit.** The TUI is a real sibling for the cleanup hook, so a dead
  agent pane is removed and the TUI and minimonitor stay (the minimonitor is
  not alone, so it does not auto-close). The next `ait sitrep` respawns the agent
  above the TUI.
- **Identity.** The agent pane is stamped `@aitask_sitrep_root=<canonical root>`
  (`lib/helper_panes.py` `SITREP_ROOT_OPTION`). It is **not** a helper marker and
  never joins `BOUND_HELPER_TARGET_OPTIONS`: the pane must stay in agent lists. A
  pane that cannot be stamped is removed (`_stamp_or_remove`).
- **The TUI's two predicates.** The TUI pane is stamped
  `@aitask_sitrep_tui_root=<canonical root>` (`SITREP_TUI_ROOT_OPTION`). It is
  **not an agent** for anything that lists agents — discovery drops it (like a
  scratchpad), the agent matcher skips it in both passes, the minimonitor never
  follows it (`WindowPane.is_sitrep_tui`), and `h` refuses it at the identity
  read (`RunIdentity.sitrep_tui_root` → `not_an_agent`, which also covers a
  status server older than this rule). It is **a real occupant** for retention —
  `is_helper` is unchanged, so the cleanup hook, smart kill / collapse, the freeze
  coordinator, the companion occupancy scan and auto-close all count it. Frozen
  first on every read (`is_sitrep_tui_pane`).
- **One per root — the live lookup** (`find_sitrep_pane_status` /
  `match_sitrep_pane`):
  - a query that cannot be answered **refuses** (`lookup_failed`), never reads
    as "none";
  - frozen and dead panes never match;
  - helper panes never match, by the shared `pane_is_helper` rule (the one
    `classify_window_panes` applies): the sitrep window's own minimonitor
    companion has the same window and cwd and no stamp, and must not pass for
    the agent — also when the agent beside it is frozen;
  - a pane stamped for the root wins over the **name+cwd fallback** (an unstamped
    pane in a sitrep-named window whose cwd maps to the root), in two passes so
    row order never decides. The fallback exists because a restore into a NEW
    window recreates the pane without custom options; a same-pane restore keeps
    the stamp.
- **Races.** Lookup, launches, the TUI move and both stamps run under a
  per-server `flock` beside the tmux socket (`_sitrep_spawn_lock`, the
  `_companion_spawn_lock` shape), so concurrent `ait sitrep` calls leave one
  agent and one TUI per root, whatever the starting state. Not held → `lock_busy`. The
  test seam `AITASK_SITREP_SPAWN_PAUSE_FIFO` (`sitrep_harvest.spawn_test_pause`,
  point `spawn:after_lookup`) holds a spawn inside the lock, so the live test
  proves a second spawn waits rather than racing it.
- **The TUI itself** — views, actions and requests: see *The sitrep TUI*
  below.
- **Known gaps, by design.** A frozen sitrep does not block a new spawn (frozen
  panes are never live identity), and `/aitask-sitrep` typed into an arbitrary
  agent pane is unstamped. At worst two stewards share one locked, CAS-guarded
  store.

All tmux goes through the gateways (`aidocs/framework/tmux_gateway.md`).

## The sitrep TUI

`ait sitrep tui [--root <path>]` (`aitask_sitrep_tui.sh` checks `textual` /
`pyyaml`, then runs `sitrep_tui/sitrep_tui_app.py`). `--root` goes through
`sitrep_cli.root_arg` (empty or a `..` segment → exit 2); an unresolvable root
prints `ROOT_FAILED:<why>` and exits 1. The store is
`<canonical root>/.aitask-sitrep`, the one every read-side consumer uses. The
TUI does the deterministic work itself; the agent keeps the agentic work.

### Reads

One small synchronous read at mount, so the first frame shows the store; then a
poll every `RELOAD_INTERVAL` (2.0 s), off the event loop. Each tick hashes
`todo.md` and `qa.md` (sha256; the digest is `(state, sha)` per file). An
unchanged digest re-renders only the age labels. A changed one parses the same
bytes it hashed, so a write between the hash and the parse cannot be missed.
The **last good parse** of each file is kept when a later read fails. The
banner then says `Store unusable: <err>` / `Q&A log unusable: <err>`, plus
`Showing the last good view.` and the `R` hint. With no good parse at all, the
header reads `store unusable`. The agent's state (`find_sitrep_roles`) is
polled every `AGENT_POLL_INTERVAL` (3.0 s).

### Views

- **Main list.** The groups come from `sitrep_todo`'s GROUPS, shown with the
  TUI labels (`now` → **Now**). Now / Next / Waiting are always shown; Recently
  done / Dismissed only behind `d`, whose footer label follows the state
  (`_set_binding_label`). A fixed column header (Item / Checked / Pri/Eff /
  Created / What to do) sits outside the list, so it never scrolls. Rows are
  one line, cut with an ellipsis.
- **Tabs** (t2334). A one-row strip above the column header filters the list
  by item type: All / Triage / Tasks / Recovery / Watches, then Directions
  and Frozen (below). The tabs are descriptors, `LIST_TABS` (`ListTab`: id, label, short
  label, one-character mark, item type; `None` = every item; `kind`: `items`,
  or `directions` / `frozen` for a tab that holds no item), not an enum. An item's type is `CLASS_ITEM_TYPE[classify(item)]`,
  the one table keyed by the guidance's own classification, so tabs and "What
  to do" never disagree. The closed, unknown and raw classes map to `BY_KIND`
  and resolve by store kind (`KIND_ITEM_TYPE`; a `recover:` task → Recovery). A
  test pins that every `NEXT_STEPS` key and every `sitrep_todo.KINDS` value
  lands in a type. A tab's count is its `state == "open"` items without the label filter
  (`tab_counts`; `None` store → 0). The header's done / filter notes count the
  active tab only (`_in_tab` / `_label_ok`). The active tab is session state,
  never written. A reload keeps it, and the selection follows the usual
  keep-by-cid / nearest-row rule inside it. A tab switch keeps a shown item,
  else goes to the first row, and an empty type tab shows one disabled
  `empty` line with nothing highlighted.
  The widget is `ItemTabStrip` (`sitrep_tui_widgets.py`), modelled on but not
  imported from `TrailTabStrip`, which lives in the trails App and calls its
  private selector. It posts `ItemTabStrip.Selected`. `strip_segments` picks
  the first layout that fits the measured width (full → short → compact →
  mark + exact count), else mark + a count capped to its equal share of the
  measured width: all seven targets fit at 30 columns whatever the counts (the
  capped layout needs 27 cells; a flagged count may be cut to `D+!`). A row may carry a seventh element, a `flag`
  drawn right after the count in every layout and budgeted in the capped one. `left` / `right` are `priority` bindings
  in `_MAIN_ACTIONS`. The focused list binds those keys too: without `priority`
  the footer resolves `right` to the list's hidden `scroll_right` (no "Next
  tab"), and a remap onto a key the list claims (`down`) runs the list's
  action. Off the main screen `check_action` returns False, `run_action`
  declines, and the key falls through, so a sub-screen's TextArea keeps the
  arrows.
- **Directions tab** (t2335_5, `sitrep_tui/sitrep_tui_directions.py`, the
  model, no Textual). Its count is `len(known_directions)`, with
  the flag `!` while any direction is not `current`. Rows follow
  `known_directions` (ranked by rank, then unranked by slug), two lines each,
  cut by the list's CSS ellipsis and never wrapped: line 1 is fixed cells (rank
  or `-`, freshness `current` / `STALE` / `unknown`, the checked age refreshed
  on the tick like the other ages, the open-item count, next step) then the
  title (the slug when untitled); line 2 is the summary, or, when `STALE`, the
  first drift reason in words (`REASON_TEXT`, one entry per code of
  `sitrep_direction.VOCABULARY`; an unknown code is shown raw). A direction
  with members and no block has no record and reads `STALE` / never
  summarised, the refresh's own verdict for it (`no_record`); a format 1-3
  block or a just-saved one shows what is stored (`unknown`). Row ids are
  `dir:<slug>` (never `c…`, so no item action sees one). A final line counts
  `unassigned_items`; Enter on it opens the All tab filtered to exactly those
  items (`_unassigned_only`, per-session, named in the header, cleared by `F`
  and by any tab switch). The situation pane and `d f F s` are hidden on this
  tab. Enter on a direction opens `DirectionDetailScreen`
  (`sitrep_tui.direction`): record, summary, drift reasons, situation text,
  then the open members grouped Now / Next / Waiting (Enter → item details)
  and one row per linked trail.
- **Frozen tab** (`sitrep_tui/sitrep_tui_frozen.py`, no Textual). The last tab:
  every frozen agent of the repository, linked to an item or not. Statuses,
  reasons and the next action come from `lib/frozen_processing.py` ("Processing
  status of a frozen agent" below); the TUI derives nothing itself.
  `StatusSource` is the one injected seam (`frozen_status=`; `None` = "not
  checked here"): `scan` (every agent), `fresh` (one agent, for the prechecks)
  and `count`. The count has its
  own timer, because the agent poll does not run outside tmux, and re-lists only
  when the registry file changed. The tab's `!` means an agent is not known
  to be finished, or the agents could not be listed; that failure never reads
  as "no agents".
  Row ids are `frz:<id>`. A row is the agent with its drop and finished facts,
  then its task's title and status when it has one (`task_text`, read from the
  task file in each scan, `ScanResult.tasks`), then its needs and next action.
  `f` / `F` find an agent there (exact
  window name, task id or record id; `FindAgentDialog`), apart from the label
  filter, and their footer labels say so; `d`, `s` and the situation pane are
  hidden. Enter opens `FrozenAgentScreen` (`sitrep_tui.frozen`): one line per
  status, `Drop` and `Processing` as two separate facts, then the links list,
  whose first row is **`▶ Next`** (`NEXT_ACTIONS`: review → `v`, triage → `t`,
  harvest / refresh → `r`; ready to drop → `k`; decide / inspect open the
  item; the others say why there is nothing to start). An item linked as triage and as review is one row.
  The screen has `frozen_record_id` and no `item_num`, so item actions stay off.
- **The decision loop.** An item opened from an agent lies on top of it, so
  Escape and a successful `x` both come back to the same agent, checked again
  (cancelling the `x` dialog stays on the item). Nothing in this view restores or
  re-picks an agent, and a sent request changes no status: only a scan does.
- **Drop** (`k`, frozen views only; `_drop_flow`) runs `aitask_frozen.sh drop
  <id>`, the lease-guarded drop the monitor's `k` uses, so it also works for an
  agent whose viewer is closed. It is the guided drop: only an agent that is
  `eligible` and finished (`drop_ready`); otherwise `drop_refusal` says why
  (`harvest first`, `not finished`, `n/a`), and discarding an unfinished agent
  stays with the monitor and `ait frozenagent`. The dialog starts on Cancel. It
  passes `--expect-instance` and `--expect-digest` of what it showed: under the
  record's lease and before the harvest, `agent_freeze._capture_mismatch`
  (`sitrep_focus.snapshot(nonce=)` + `check_bound`) refuses a restored, re-frozen
  or changed capture. A fresh status compared with `drop_facts` is only the cheap
  early refusal. The Next row names the effective key, or Enter alone when a
  saved shortcut took it. It needs
  no sitrep agent; one drop runs at a time (`dropping`). A result other than
  `DROPPED:` opens the result panel. Quitting the TUI can interrupt a running
  drop; the record and its output go last, so until that step both are kept.
- **Entry points for other callers**: `SitrepTuiApp(initial_tab="frozen")` and
  `show_frozen_agent(record_id=None, open_details=False)`, which acts only while
  the main screen is in front and returns whether it did.
- **"What to do" / "How".** `classify` + `NEXT_STEPS` in `sitrep_tui_model.py`
  are the single source. The `{k_*}` placeholders resolve to the **effective**
  keys (user overrides included), so a remap is what the text names. A recovery
  item takes its pair from `RECOVER_STEPS`, keyed by the outcome's leading
  label (`recover_category`); an unknown label falls back to
  `NEXT_STEPS["recover"]`.
- **Task fields** (priority, effort, status, labels, `created_at`) are read
  from the task files, never copied into the store. The **list** uses a cache
  built once per store generation (`model.task_metas` in `_apply`), so its
  Pri/Eff and Created cells and the label filter show a task-file edit at the
  next store change. **Opening details** reads the task file afresh
  (`model.task_meta` in `open_item`), so the details always show its current
  values.
  `created_at` is local wall-clock time with no zone; "today" compares calendar
  dates in the local zone (clock seam `AITASK_SITREP_NOW`).
- **Item details, direction details, source viewer, Q&A log and entry** are
  separate screens with their own shortcut scopes (`sitrep_tui.detail`,
  `.direction`, `.frozen`, `.viewer`, `.qa`, `.qa_entry`; `lib/shortcut_scopes.py`). Details are snapshots (a frozen agent's follow the scans). Every action
  re-resolves its item against the current store (see the actions below).
- **Mouse.** A click only selects, on every list (`SelectOnClickList`,
  `sitrep_tui_widgets.py`); Enter opens.

### Pointers

The links list renders each context source with a plain label
(`sitrep_tui_model.py`, `source_label`). Capture passages get labels by kind:
`Closing message`, `Workflow result`, `Excerpt of the unparsed output`, the
three `Review case:` records. **KEY receipts are hidden**: they stay in the
store, and the identity index still uses them. A trusted review case adds a
`Raw input (review case)` row, and its bytes are re-hashed against the case
record before they are shown.

The viewer renders task, plan and `.md` file pointers as Markdown (front matter
becomes a fenced yaml block) with `open_links=False`. A `#L` pointer or an
error starts raw, with line numbers; `m` toggles. A capture shows only its line
range. A commit is `git show --stat --format=fuller`. A URL is shown, never
opened. The size cap is 256 KiB. A refused pointer reads `Not followed: <why>`.

### Actions

- Writes go only through the writer, run with `cwd=<root>` and without
  `AITASK_SITREP_DIR`, which is the store the TUI reads.
- **Dismiss** passes `--expect-rev <the rev the user saw>`. `STALE:` re-reads
  and asks again; it never retries blind.
- **Restore** is `restore <kind> --if-damaged`. The writer re-checks the live
  file under its lock, so a repair that landed while the confirm dialog was
  open is never rolled back. Plain `restore` stays unconditional for the CLI.
- **Harvest + refresh** (`harvest all`, then `crashed` with timeout
  `HARVEST_CRASHED_TIMEOUT` (120 s), then refresh with budget 60 / timeout 75)
  runs once at startup and on `r`, one run at a time. Each step runs even when
  the one before it failed. The panel shows three verdict lines
  (`summarize_harvest_all`, `summarize_crashed`, `RefreshReport.verdict`); a
  refresh that succeeded but left items `unverified` or not reached, a
  direction `unknown` or not reached, or whose direction pass failed is
  `RefreshReport.partial`, and the startup toast is then a warning.
- **The agent's state** comes from `find_sitrep_roles`, polled off the event
  loop. A failed query reads as "unknown", never as "not running".
  **Respawn** is `aitask_sitrep.sh open --session <the TUI's own session>`,
  the one spawn path above.
- **Item launches** re-resolve the item against the current store. Details
  are snapshots, so a moved rev refreshes them and launches nothing:
  - **pick** is for pick items only (never triage) and works like the
    minimonitor's (tmux window only). A recovery item (`classify` → `recover`)
    is pickable only in the categories `RECOVER_PICKABLE` (`crashed`,
    `orphan`); a `stale_lock` item's How text shows `ait lock --unlock <N>`,
    which nothing ever runs;
  - **open in board** is `launch_or_focus_board` plus `switch-client` when
    the board lives in another session of the project;
  - **show in trails** (`z`, and Enter on a details trail row) is
    `launch_or_focus_trails(…, task_id)` with the same session rule: the
    trail opens in `ait trails` with the task's card focused (a running
    trails too old for the task form still opens the trail and says so);
  - **push** shows the command and never runs it;
  - **a direction in its trail** (`z` on a direction row or its details, and
    Enter on a details trail row) is `launch_or_focus_trails(…, highlight=,
    direction=, title=)` with the same session rule, for one of the
    direction's linked trails (a picker for two or more; none → a toast
    naming `>d <direction>`). The highlight set is the task refs of the
    pending members, filtered through the launcher's own
    `normalize_highlight_id` (`direction_task_ids`: a ref the sitrep grammar
    accepts and the launcher refuses, such as `Mobile#42`, is skipped and
    named, since one bad id would refuse the whole set). The title sent is the
    record's own title when `valid_highlight_title` accepts it, never the slug
    fallback. What limits the highlight and is known before the jump (some
    refs skipped, or nothing to highlight, when the trail opens bare and a
    running trails tab keeps the overlay it has) is confirmed first in
    `DirectionTrailDialog` (fixed short warning lines, the name only in the
    elided title, refs bounded with a total, buttons docked): after a jump to
    another session nothing reaches this TUI. "Open trail" runs the ordered
    reload, refuses on an unusable store (a parse failure keeps the last good
    one), and re-presents the dialog when the launch it would make differs.
- **Reload order.** The poll tick and `_reload_now` (the on-demand reload
  used after a refused `D` and before a confirmed jump) read and apply under
  one lock, so an older read is never applied over a newer store. `_apply`
  derives everything from the new store first (checks, task metadata, the
  direction views, the unassigned set) and commits it with the store, the
  digest last: a failure while deriving keeps the previous generation whole.
  A failed attempt also forgets the digest, so the next read parses and
  applies the same bytes again instead of skipping them as already applied.
- **Label filter** (`f` / `F`): task items whose task has any checked label;
  every non-task item, cross-repo item and missing task file is hidden while it
  is on. Per-session UI state, never written to the store.

**Trail membership** (`lib/trail_membership.py`, re-exported by
`sitrep_tui/sitrep_tui_trails.py`; the skill reads the same derivation through
`aitask_trail_gather.sh membership`) is one
`trail_links.export_project(root)` subprocess per scan, in a thread worker:
after a store change, when a task item's details open, and every 60 s. A
task is `in` some trails, in `none`, or `unknown` (the export failed,
`project.name` is unset, or a partial scan found nothing for it — never
shown as "in no trail"). A partial scan keeps the trails it did read.
The details show a `Trails` line and one links row per trail, keyed by
the trail's handle, so a rescan never re-points a selected row; `z` is
shown only for a task known to be in a trail.

### Requests into the agent

`AGENT_REQUESTS` (`sitrep_tui_requests.py`) is the one table: the bindings, the
How-text keys and the re-export the skill-parity test imports all come from it.

| Key | Typed | Fits |
|---|---|---|
| `t` | `>t c<N>` | `classify` → `triage` / `review` |
| `a` | `>q c<N> <text>` | any item (ask dialog: one line, ≤ 300 chars, no control characters, no trailing `@mention`) |
| `w` | `>w <direction>` | the item is in a direction: its context names one, or it is a crash-recovery item (`recover:` ref), which belongs to the reserved `crashed-agents` direction (`sitrep_todo.item_direction`; a read-side mapping only, the detector still writes no direction, and an explicit context direction wins) |
| `T` | `>tr c<N>` | `classify` → `watch` (a trail-checked watch) |
| `n` | `>n` | store-wide (t2391; it took `n` from Pick advice) |
| `i` | `>i` | store-wide |
| `N` | `>p` | store-wide |
| `D` | `>d <direction>`, or `>d` | the Directions tab or a direction's details: the highlighted direction, or the store-wide `>d` on the "in no direction" line and the empty state |
| `v` | `>a <record id>` | the agent in a frozen view (below); or an item's details (`FROZEN_REQUESTS`), while they show a `Frozen` line, `frozen_verify` is wired and the item is a question (t2416_3) |

In a frozen view (the Frozen tab, an agent's details) `t` and `v` act on the
agent, through the same table and delivery (`k` and `r` run scripts):

- **Scans** run one at a time (plus one rerun) every `FROZEN_STATUS_INTERVAL`
  (5 s), only while a frozen view is in front, and on activation, after a store
  change, a request result and `r`. Activation, a request result
  and `r` (`_frozen_facts_moved`) also raise the sequence a result must reach,
  so an older one is dropped; until one lands the last facts stay under
  `checking…` and no request starts.
- **`frozen_availability(action, status, row_id)`** is the one answer to "can
  this run now", as `(suffix, message)`: `offline`, `busy`, `checking`, `n/a`,
  and for `r` only `running`, since it types nothing into the agent. The footer
  label, the Next row, each tab row's key hint and the key press all ask it,
  each with its **own** agent and row, so what is shown and what a press does
  agree. The keys are therefore live there even when they cannot run:
  `check_action` returning False or None would keep Textual from calling the
  action that explains itself. Outside the frozen views each key follows its own
  rule: `t` and `v` show only where they can run, `r` also works on the main list
  and an item's details, and `k` does not exist.
- **Labels** are written by `_sync_frozen_labels`, run from the app's own
  `refresh_bindings`. A pushed screen that changes what a key acts on must call
  the app's, not only its own (`FrozenAgentScreen` does on a highlight move).
- **`t`** types `>t c<N>` for a `(cid, rev)` pair of
  `AgentStatus.triage_ready`: on an item row only that row's item, on Next only
  the recommended one. The store's item
  must have that rev, then a fresh status must still hold the same pair at the
  same freeze instance (`changed_since`), before the paste and before each
  Enter. `classify` gives `triage` and `review` only to items `>t` accepts, so
  the details of an item opened from here use the same rule.
- **`v`** sends `>a <record id>` for any reviewable agent, with the same fresh
  check. A refused target reloads and rescans; nothing is retried.

**Saved shortcuts win their key** (`_settle_displaced_defaults`, t2391). The
registry applies a saved override with no collision check, and the mixin's
relink appends it to the key's live bucket, where a default binding already on
that key fires first. The editor refuses such a collision, so it arises only
when a default moves or is introduced (t2391 moved Pick advice to `N` and gave
`n` to What now; t2416_3 added Review frozen on `v`). Right after the mixin
builds the live map, a binding whose effective key (`self.BINDINGS`, any scope
the registry resolved, `shared` included) differs from its class default is
*remapped*. Only the changed defaults are settled:
`CHANGED_DEFAULT_ACTIONS` (`MOVED_DEFAULT_ACTIONS` stays its alias), the
defaults that were moved or introduced after users could save shortcuts --
`request_what_now`, `request_pick_advice`, `request_frozen_review` and
`request_priorities`. When one
of them is not remapped and a remapped binding now holds its default key, it is
removed from that key. It moves to the remapped binding's own default key when
nothing is bound there any more (Textual's bindings count), else it is unbound.
For `request_frozen_review` that fallback key must also be free among the Item
details' effective keys, unchanged defaults included: a saved `open_item: v`
frees `enter` in the app's map, but on the details `enter` is the screen's own
Open (a priority binding), so review is unbound there instead of shadowed.

On an item's details Review frozen (`v`, t2416_3) competes with the details
screen's own bindings, which fire first, and
the editor checks collisions within one scope only. So a saved
`sitrep_tui.detail` shortcut on `v` would shadow it silently there. A second
step, `_settle_detail_scope`, settles **only** `DETAIL_ONLY_ACTIONS`
(`request_frozen_review`) against the details scope (`DETAIL_SCOPE`: the
details' bindings resolved through `keybinding_registry.resolve_key`). It
applies the same rule, but its fallback key must be free in the app's live map
*and* among the details' effective keys (e.g. `close: v` moves review to
`escape`), else review is unbound with a notice naming `>a`. What now and Pick
advice never consult the details scope: they are global keys that also act on
the main list, so a details-only shortcut on `n` moves nothing.

A frozen agent's details are the second screen `v` works on, with their own
scope. `_settle_frozen_scope` applies the same rule against `FROZEN_SCOPE`, and
every fallback key must be free on both screens. One case needs Enter instead: a saved
details `close: v` moves review to `escape`, which is Back on an agent's
details, so there the key is not shown and a startup notice names Enter on the
Next row and `>a`. Drop (`k`) is settled too, but it is only ever unbound, never
moved to the freed key (`UNMOVABLE_ACTIONS`): that key means something else to
the user, and a drop cannot be undone.

Every other collision is left exactly as the mixin built it: with a saved `shared.tui_switcher: r`, Refresh (whose default
never moved) stays first on `r` and keeps firing there. `key_for` / `action_keys` read
`self._displaced`, so the footer and the How texts name the key that really
fires. An unbound request gets a startup notice naming its typed code. The
shortcut editor still shows the registry's view, with the pair highlighted as
colliding. `SavedShortcutTests` in `tests/test_sitrep_tui_requests.py` (`n` /
`N`) and `tests/test_sitrep_tui_frozen_review.py` (`v`: app, shared and details
scopes, the occupied fallback, a fallback held by an unchanged details key
(`open_item: v`), and a details-only `close: n` that moves nothing)
press the keys for each case.

They apply only when `request_available()` holds (the TUI runs in a pane of the
gateway server and the agent state is `running`). One request is in flight at
a time: the keys are disabled meanwhile, and a second press is refused, never
queued. Every action re-checks the item: a moved rev sends nothing. `D`
compares the direction's rev as drawn (or as its details opened) with the
polled store, and again with a fresh read of the store from a `precheck` the
delivery awaits as its last step before the paste (after the readiness drain);
a mismatch or an unreadable store is `refused:stale_target` with nothing typed,
then the ordered reload and a "press D again" toast. `v` (t2416_3) uses the
same seam. Its source comes from the screen's `Frozen` lines (one is sent at
once, several go through `FrozenSourceDialog`), but those lines are only what
the user chose from, never proof: a covered screen gets no scans, and a resume
clears them. `_frozen_review_precheck` is the one authority: a fresh
`model.load_snapshot` (item gone, rev moved from the details as opened, kind no
longer `question`), then `frozen_verify` (`frozen_sitrep.verify_source`, a
fresh one-record index: the chosen record still links the item at the instance
it was chosen at). A reason is `refused:stale_target`; `on_stale` reloads, then
closes or replaces the details, or withholds the `Frozen` line until a fresh
scan. `v` also passes the same callable as the delivery's `enter_check`: it is
awaited after the paste and before each retried Enter, and its verdict reaches
`agent_submit`'s synchronous `pre_enter` checkpoint, so a source dropped or
re-frozen after the paste is never submitted
(`typed_not_submitted:stale_target`, `on_stale` runs too). The few tmux calls
between a check and the paste or Enter it guards are not covered; the skill
re-reads the store on every request.
The store's slug grammar is unbounded and the delivery's line is not: a slug
that makes `>d <slug>` longer than `REQUEST_MAX_CHARS` is never typed, and
`ManualRequestDialog` shows the line to type by hand (Copy / Close). The
no-tmux fallback command for a direction (`direction_trails_command`) is built
under the launcher's own bounds (`_prepare_trails_highlight`: 256 ids plus
`--highlight-total`, no slug over 512), so the trails parser accepts it. The
reload after a refusal or before a confirmed jump (`_reload_now`) returns its
own attempt's result: a failed read is never a usable store. The hint then
depends on the cause: a diagnosed store problem (`todo_error`) names Restore;
an attempt that raised (`_reload_error`, transient) names the key to try again,
since Restore is not offered without a store error.

Delivery (`monitor/agent_request_delivery.py`, `deliver_sitrep_request`) runs in
three observed phases:

1. **Readiness.** Two captures `COMPOSER_DRAIN_SECONDS` (0.5 s) apart must both
   show an empty, idle composer (`readiness_verdict` over `shadow_state`), and
   the pane must not be in a tmux mode. Otherwise the request is refused and
   nothing is typed. A caller's optional `precheck` (t2335_5, `D`; t2416_3, `v`) is awaited
   next, after the `after_readiness` pause, as the last step before the paste.
2. **Guarded paste.** The text goes to tmux on stdin (`load-buffer -`; argv
   mangles a trailing `;`, `TmuxClient.run_with_input`), then ONE
   `if-shell -F` on the run identity and `#{pane_in_mode}` = 0
   (`monitor_core.guarded_paste_text`). The `@aitask_dispatch_ack` nonce
   (`<nonce>:sent` / `<nonce>:skipped`, read back by `dispatch_ack_state`)
   reports which branch ran, since `if-shell` answers 0 either way.
3. **Submission.** Before every Enter, the first one and every retry, the
   current composer's **complete payload** must equal the request
   (`review_loop.composer_payload`, `payload_matches`; only justified display
   wraps are allowed), and the pane mode is the last read. The Enter itself is
   guarded and acked (`guarded_send_key`). A caller's optional `enter_check`
   (t2416_3, `v`) is awaited after the paste and before each retry, ahead of
   that attempt's reads; a reason stops the loop at its synchronous
   `pre_enter` checkpoint, with no Enter (`typed_not_submitted:stale_target`
   only when that attempt proved the composer holds exactly the request; the
   checkpoint's `Observation` carries that proof as `payload_matches`).
   After the Enter, `READY` / `WORKING` →
   submitted. A composer that still holds exactly the request → a swallowed
   Enter (retry). Anything else → `unknown`, because the request may have gone
   and "not submitted" would invite a duplicate.

   **OpenCode's box edge (t2405).** At wide panes, the sitrep pane among them,
   OpenCode draws its right-hand column (the project path) on the composer
   box's own lines, past the box's right edge. The reader cuts every box row
   at that edge (`review_loop._clip_box_row`), and it cuts only where it can
   place the edge exactly:
   - A row is cut only when every character before the edge takes exactly one
     cell by measurement (`_ESTABLISHED_ONE_CELL`). That set is printable
     ASCII plus OpenCode's own glyphs: the gutter, the border, the status
     row's middle dot and the placeholder's ellipsis. The cut is then the
     string index of the edge.
   - Any other character before the edge leaves the row uncut. Whatever lies
     past the box stays in the row and can only fail the match or read as
     typed text. Per-character width tables failed three review rounds on
     tmux 3.8: U+FE0E and U+FFA0 take no cell, VS16 widens the character
     before it, and a skin-toned emoji is one 2-cell glyph.
   - A non-blank character in the box's 2-cell right padding makes the row
     untrustworthy. The payload is unprovable and the state is busy.
   - The gray placeholder is blanked one space per character, so the cut
     decided on the row still applies to the blanked row.

   `tests/sitrep_composer_replay.py` rebuilds the tmux-laid-out captures these
   rules are tested against. `display_width` stays an estimate, and the wrap
   checks in `payload_matches` use it.

Results (`DeliveryResult`; user wording from `.message()`):

| Code | Returned when | Typed / submitted |
|---|---|---|
| `submitted` | the post-Enter capture is idle or working | yes / yes |
| `typed_not_submitted` | detail `composer_changed` (the first pre-Enter proof failed) or `submit_unconfirmed` (retries exhausted with the request still in the composer) | yes / no |
| `typed_not_submitted:in_mode` / `:mode_unreadable` | the last pre-Enter read found a mode / could not read it, or the guarded Enter skipped on `pane_in_mode` | yes / no |
| `typed_not_submitted:stale_target` | the caller's `enter_check` (t2416_3, `v`) returned a reason, or raised (`precheck_error`), after the paste: the submit loop's checkpoint stopped before an Enter, and that attempt's read proved the composer holds exactly the request (`Observation.payload_matches`, computed before the checkpoint with no await). Without that proof the stop is `typed_not_submitted` (detail `composer_changed:stale_target:<reason>`) on attempt 0, and `unknown` (`stale_target_after_enter:<reason>`) after an Enter, since ours may already have gone | yes / no |
| `refused:not_ready:<dialog\|draft\|working\|unknown\|in_mode\|mode_unreadable>` | readiness failed (an agent without a measured grammar is `not_ready:unknown`, detail `agent:<key>`) | no / no |
| `refused:identity_changed` | the guarded Enter skipped on run identity | **yes** (into the replaced run) / no |
| `refused:<no_agent\|frozen\|dispatch_failed\|invalid_request>` | before the paste | no / no |
| `refused:stale_target` | the caller's `precheck` (after readiness, last before the paste) returned a reason, or raised (`precheck_error`) | no / no |
| `skipped` | the guarded paste's condition failed | no / no |
| `unknown` | the paste or Enter ack was unreadable, the pre-Enter composer was unprovable, or the post-Enter state proves nothing | **unknown** — never read as sent, never as not sent |

Every result is toasted; anything but `submitted` also opens the result panel
(red only for `unknown`). Supported agents are
`review_loop.PAYLOAD_GRAMMAR_AGENTS` (claude, codex, opencode), whose composer
grammars were measured from real captures (`tests/sitrep_request_fixtures.py`).

## Unparsed output: the review corpus

The harvest certifies a capture for deletion only after a **confidence check**
(`sitrep_harvest.assess`). Each expected occurrence must be claimed by its own
success, never by "any success in scope":

| Reason | Fires for |
|---|---|
| `banner_incomplete` | a recognised banner first line whose fields are missing or invalid |
| `bad_followup` | a follow-ups token outside the grammar (an *unresolved* cross-repo token is valid) |
| `bad_next_sibling` | a Complete banner's `next sibling:` value outside `t<P>_<M> [— reason]` / `none [— reason]` |
| `passage_truncated` | a closing passage clipped to the retain cap |
| `banner_unparsed` | a banner first line no parsed banner starts on (also one quoted inside a field) |
| `created_unparsed` | a `Created: aitasks/…` reference with no grammar match at its offset (drafts under `aitasks/new/` excepted) |
| `marker_without_banner` | a `⎿ HARVEST_RUN:<id>` tool line no banner claims, by the same `pair_markers` the run identity uses |
| `pipe_without_banner` | a non-blank `banner` pipe with no banner |

No banner at all (an agent frozen mid-work) is **not** a reason. With a reason,
`apply` still writes every item it found, then `sitrep_corpus.record_case`
preserves the case **before the receipt**:

- `raw/<hex>.txt`: the input byte for byte (`retain-raw`, any non-NUL bytes up
  to 64 MiB). Above the cap, or when the writer's sha differs, the harvest fails
  and the capture stays protected. Nothing is truncated.
- One **origin** record per source identity (record / run / source mode /
  agent / task / capture path / capture time; no harvest timestamp, so a retry
  is a no-op), one **analysis** per origin and parser revision (class, reasons
  with raw line ranges, warnings, the partial items) and the case **key**.
  They live in the **trusted namespace `cases/`**, written only by the writer's
  `retain-case` (which accepts nothing but case-record headers). Their
  byte-identical `sources/` copies exist only because context pointers must be
  `sources/`. An **excerpt** around the first reason (its own header line, so
  it can never equal a record) is a plain `sources/` passage.
- **Trust.** `sources/` also holds harvested passages whose text an agent
  controls, so nothing reads a case from there by header. `scan_cases` reads
  `cases/` only. `triage` labels a pointer `CASE` / `ANALYSIS` / `REVIEW`, and
  emits `REVIEW_CASE`, only when its `cases/` twin exists. `check-sources`
  follows only a trusted origin, and identity counts only review items.
- ONE review item, `Analyze unparsed agent output …` (`kind=question
  derived=script group=now`), added last and only when no item owns the key yet.
  An existing item, in any state, is reported `exists` and never reopened, but
  a new origin's files are still written.

**Receipt contract.** Deletion is allowed after reliable extraction, or after
raw evidence plus a durable review item. Any failure before that is
`HARVEST_FAILED` with no receipt (fault seam `AITASK_SITREP_HARVEST_FAULT`).
Receipts carry `cert=2` (`HARVEST_CERT` = `agent_sessions.HARVEST_RECEIPT_CERT`).
A legacy receipt without it fails both `receipt_valid` (so `record`
re-harvests) and `capture_harvested` (so `drop` refuses and `purge` keeps), and
the re-harvest's identity keys make the old items `exists`.
`HARVEST_REVIEW:<src>|c<N>|added|exists|case=<hex>|<codes>` and
`HARVESTED:…|review=c<N>` report it; a cached `already_harvested` result
prints the same `HARVEST_REVIEW:…|exists|` line (a lock-free read), because the
automatic post-freeze or maintenance harvest usually runs first. `h` shows
"kept for sitrep review", which is still ok (`HarvestReport.reviews`).

**Receipt link lines.** After its three certification lines (`sha256=`,
`store=`, `cert=2`, always first) a record receipt carries `links=1`
(`RECEIPT_LINKS` = `agent_sessions.HARVEST_RECEIPT_LINKS`), then one
`triage=c<N>` per wrap-up triage question the harvest added **or matched**
(`Harvest.triage_ids`), then `review=c<N>` for its review case. These are the
ids the harvest itself resolved, so the record → item link holds on every match
path: a piped wrap-up's item is created with no `record=` passage key and later
matched by run or complete key, and a store scan for `record=` would miss it.
The `sitrep_agent` and `nothing_found` receipts carry `links=1` and no ids.
Only the base certifies. `receipt_valid` compares the first three lines and
ignores the rest, and `agent_sessions.receipt_certifies` is the one membership
rule behind `capture_harvested` and the badge. So a certified receipt from
before the link lines still short-circuits a plain `record <id>` without the
harvest mutex. That path is Drop's pre-kill harvest, which must never depend on
the lock. Only `record --backfill-links`, passed by `all` (the maintenance
pass), re-harvests such a receipt. That re-harvest is a store no-op, and the
rewritten receipt records the links (`receipt_state` reports both facts from one read).

**Lifecycle.** The sitrep agent finds the reviews in `triage --open`
(`REVIEW_CASE:<hex>|<codes>`, `CASE:` / `ANALYSIS:` labels), reads them with
`case show` / `case read`, writes the missed items through the writer, then runs
`case review --item`. That adds an append-only review record, then closes the
item. Status (`case list`) comes from the review ITEM: pending (open, also
when a record exists but the close was stale or failed:
`REVIEW_NOT_CLOSED:c<N>|<why>`, exit 1), dismissed (the user's dismissal always
wins), resolved or reviewed. Those last two come from the item's **accepted**
outcome (`reviewed: <outcome>`, which only a successful close writes). Review
records are history, so a failed `resolved` attempt never shows as resolved.
`case review` on a done item re-closes it with a new accepted outcome; on a
dismissed one it only adds the record. A case without an item is incomplete.
Cases are found by scanning the trusted `cases/` namespace, never `sources/`
and never through item contexts. `case list` reports a scan it could not
finish (`cases/` not a directory or not listable, a case file unreadable) as
`CASES_UNREADABLE:` lines and exit 1, never as `NO_CASES`; a missing `cases/`
is a corpus with no case yet. The review item is recognised by
**provenance**, never by its (editable) title: a script-derived question whose
context points at the case key and at a trusted origin or analysis of the same
case. Nothing prunes `raw/`, `cases/` or `sources/`.

**Improving the parser.** `case replay <hex>` re-runs the current grammar over
the kept input through a write-nothing `DryStore` (it mirrors the real store's
identity index as it simulates adds, so a repeated commit, run or passage key
matches exactly as it would for real): `REPLAY_ITEM:…|new` lines
show what it would recover, and `REPLAY_RESOLVED:` lines show the reasons a
change fixed. `--apply` (under the harvest mutex) writes the items and a new
`origin=replay` analysis and leaves the review item alone. `case export <hex>
--out <dir>` refuses a case the parser still classifies `review`, and writes
`input.txt` plus `case.json` (expected class, refs and kind counts). Redact the
input, then commit it under `tests/fixtures/sitrep_harvest/corpus/`.
`tests/test_sitrep_corpus_fixtures.py` runs `check-fixture` over every committed
fixture. The first one is the **joined banner** (displayed without its fence,
fields inline; `ACCEPT_JOINED_BANNER`, since `PARSER_REV` 2; the optional
`next sibling:` field made it 3). It is synthetic, built
from workflow-end.md's fence rule. `tests/test_sitrep_corpus.sh` case 8 proves
the fixture fails against a copy with the flag off.

## Next-sibling records

When a child task `t<P>_<N>` finishes, the monitor's "next sibling" suggestion is
computed live from the followed pane, so closing the finished agent's window
loses it. Sitrep keeps it instead: **one record per parent** with pending
children, written by the harvest and refreshed on demand.

**The agent's pick.** The Complete banner gains an optional line
`next sibling: t<P>_<M> — <reason>` (or `none [— <reason>]`), written by the
implementing agent for a child task whose archive printed no `PARENT_ARCHIVED:`
(workflow-end.md, **Next sibling**; pickweb omits it). It is parsed as a banner
field. A banner without it keeps its canonical form, so already-harvested runs
still match.

**The record** is the store item whose ref is the parent `t<P>` (`kind=task`),
so refresh already closes it when the parent is archived, and `p` in the TUI
opens the child picker. An existing `t<P>` item (a split parent's stopped item,
a reminder) is **attached to, never taken over**: its background, group, origin
and sources stay, its title becomes the *base* and the recommendation is
appended after ` ⟶ next: `. On first attachment the whole title is the base,
even one that already contains ` ⟶ next: `. Each write records the base and the
exact title it set. A title still byte-equal to that one keeps the recorded
base; an edited title that still ends with the suffix the record last generated
keeps what precedes it (a renamed base); any other edit makes the whole title
the base. The suffix is recorded by length (`suffix_chars=`) and removed as a
unit, because a child heading may itself contain ` ⟶ next: `. A
dismissed or done `t<P>` item is never touched, and neither is one of another
kind (an action, question or watch holding the ref): its intent is not a
pickable task, and refresh and the TUI's pick route serve only `kind=task`. The
harvest then warns `next_sibling_ref_taken:t<P>:c<N>:<kind>`. The title holds the current
recommendation, its source (`agent`, `agent, re-checked`, `mechanical`) and the
evaluation time, and fits `MAX_TITLE`: the detail list shrinks first, then the
child's name, then the base. Title, group and context change in one rev-guarded
write: the writer's `update` takes `--context-file -` for that.

**The evidence.** Every evaluation retains one immutable passage whose first line
is `sitrep next sibling v1` (`key=value` lines: trigger, archival commit or
observed task-data HEAD, wrap-up pointer, triage id, base and title, scan
completeness, skipped files, recommendation, eligibility, source, reason, the
agent's pick and its check, one `child=` line per pending child). The passage is
bounded far inside the writer's retain limit: each value, each list and the
whole passage have caps, and whatever is left out is counted in the passage
(`skipped_omitted=`, `child_omitted=`, `abbreviated=yes`), while the
recommendation and its time are always kept. The context is
a map, so it points at the **first** evidence (the initial recommendation, with
its wrap-up and commit) and the **latest**, never the ones in between. Its
`related` list keeps every link the record does not own, plus the initial and
latest evidence's triage items.

**The rules** (`sitrep_next_sibling.py`'s header has them in full):

- *Eligibility* is the picker's dependency rule (`task_siblings.eligibility`):
  every `depends:` entry through `lib/dep_resolution`, and every cross-repo
  `xdeps` entry probed `Done`. A dependency that is verifiably unfinished makes
  the child `blocked`. `UNRESOLVABLE`, malformed or unreachable makes it
  `unverified`, which the picker blocks too. A probe the budget did not let
  finish makes it `unchecked`. The monitor keeps its sibling-only blocker hint
  (`blocking_siblings`).
- *The agent's pick* must be a sibling, not the finished task, an active Ready
  file and eligible. Otherwise `HARVEST_WARN:<src>|next_sibling_invalid:t<id>:<why>`
  and the mechanical pick decides. `none` is respected on a complete scan; over
  an incomplete one the mechanical pick decides, because a file the scan could
  not use may be what remains.
- *The mechanical pick* is the lowest-numbered eligible Ready child. For it and
  for a valid agent pick, a skipped file (unreadable, not UTF-8, unparseable) or
  an unchecked child numbered below it adds a `check incomplete` note and never
  withholds it.
- *Undetermined*: no confirmed candidate while a skipped file or an unchecked
  child could change that. It never replaces an existing record. With no record
  yet it creates an `unverified` one, so the parent is never omitted.
- *Order*: a wrap-up replaces an initialized record only when its archival
  commit strictly descends, in task-data git history (`.aitask-data` in branch
  mode), from the record's latest order key: a wrap-up's commit, or a refresh's
  observed HEAD. An unprovable order keeps the record and warns
  `next_sibling_not_newer`. A refresh is always authorized; it carries only the
  latest evidence's agent pick and re-checks it.
- *Budget*: one `ProbeBudget` per locked apply (`NEXT_SIBLING_PROBE_BUDGET`,
  default 3 s), shared by every evaluation in it, each probe capped at 3 s.
- *Once per run*: only a new, unmatched Complete wrap-up evaluates. A matched
  capture of a piped run writes nothing.

**The refresh**, `aitask_sitrep_harvest.sh next-sibling --parent <P>`, runs a
lock-free plan, then the evaluation and write under the harvest mutex. It
prints one line: `NEXT_SIBLING:`, `NEXT_SIBLING_KEPT:`,
`NEXT_SIBLING_UNVERIFIED:`, `NEXT_SIBLING_NONE:` or `NEXT_SIBLING_FAILED:`
(exit 1). The grammar is in that script's header. A replay (`case replay`)
reads the evidence it retained in memory, so its next-sibling outcome matches
an apply of the same input. The hook in the harvest is
optional: any failure is `next_sibling_failed`, and the harvest goes on.

## Crash recovery items

After a tmux or host crash, tasks stay `Implementing` and locked while their
agents are gone, and a crashed agent leaves no wrap-up for the harvest. The
crash detector (`aitask_sitrep_harvest.sh crashed [--root] [--dry-run]`,
`lib/sitrep_crash.py`) keeps **one recovery item per task** for them, so the
crashed work is one list the user can resume from. It is advisory: nothing in
it reclaims, unlocks, edits task status or types into a pane.

**The item.** `kind=task`, `ref=recover:t<N>[_<M>]` (this ref and the
`incarnation` origin key need store format 3 or later). The outcome is `format_outcome(<label>,
<evidence>)`, `<label> · <evidence>`, and its label is the category: `crashed`,
`orphan` or `stale_lock`. The title is `Recover t<N> <slug> (<category>):
<phase>, <plan state> plan (<freshness>), <n> files[, overlaps t<a> …]`. The
context is a map like every other: background per category, origin `task=` +
`incarnation=` (+ agent / pane when known), the task and plan files, the
**survey** passage and, when a capture of the agent's pane survives, a tail of
it (`capture:` sources), plus up to five task commits.

**Two writers, two paths.** Only the detector and refresh write recovery items.
The **detector** writes through the writer's atomic `recovery-apply` (`ADDED` /
`APPLIED` / `UNCHANGED` / `REOPENED` / `KEPT` / `STALE` / `ABSENT`; the wrapper
header is the contract): it is the only path that creates an item, writes or
replaces its context, records a new incarnation or reopens a dismissed item.
**Refresh** writes through `set-state --batch`, like every other refresh target:
state, outcome and `checked_at` only, with the item's rev; context and
incarnation are left as they are, a dismissed item is `KEPT:`, and a newly
observed episode is never advanced there (it reads `unverified`, below).
`add` and `update` refuse a `recover:` ref (exit 2), and `upsert-context` on a
recovery item must keep its recorded incarnation. Two keys: with a context,
`--incarnation` is the newly observed episode; without one (a state-only
`done` / `unknown` verdict) it must be the item's recorded incarnation, so a
dismissal is never re-scoped to an episode whose evidence was not written.

**Episodes and dismissal.** The episode key (`incarnation=<12 hex>`) is minted
only from a lock that represents a claim: an anchored lock hashes the task id,
hostname, pid, pid_starttime and pid_starttime_kind (not `locked_at`, so a
session refreshing its own lock keeps its key); an unanchored one hashes the
task id, `locked_by`, hostname and `locked_at`. With no lock the recorded key
carries forward. A dismissed item is `KEPT:` by every write of the same episode
(`KEPT:c<N>|dismissed_no_incarnation` when it has none). The one exception to
"a dismissed item stays dismissed": a **different** incarnation with
`--state open` and its context reopens it, that is, the task was claimed again
and that new claim was abandoned too.

**The decision table** (`recovery_verdict`, shared by the detector and
refresh; the module header is the full table). Nine ordered rows, the first
match wins, and lock evidence comes before task completion: row 1, an unreadable
input, never writes (`CRASH_WARN`, the item stays byte-identical); the host
guard runs before the no-anchor check and before any `dead` verdict, so a lock
on another host is never a crash; a live holder is `done` whatever the task's
status; an unknown liveness is **never rounded up to crashed**; then no anchor
→ `stale_lock` whatever the task's status (the holder's liveness is not
checkable, not proven dead), dead holder on an `Implementing` task → `crashed`,
dead holder on any other status → `stale_lock`, no lock on an `Implementing` task → `orphan`,
and no lock on anything else → done. Strict inputs: locks from
`refs/remotes/origin/aitask-locks`, else the local `aitask-locks`, never
fetched; an unreadable ref, tree or task directory fails the whole pass with no
writes.

**Creation vs. an existing item.** Rows 2-4 and 9 never create an item; they
only move an existing one (`Pass.state_only`, a state-only `recovery-apply`
with the recorded incarnation): row 2 → `unknown` with outcome `other_host ·
held on <host>: not verifiable here`, row 4 → `unknown` with `unknown ·
liveness unknown`, rows 3 / 9 → `done`. The title and context, survey
included, stay as the last stored episode wrote them, so an `unknown` item can
show the crash evidence of a task that has since been reclaimed elsewhere. The
skill reports such an item as unverified and never treats its survey as current
proof of abandonment.

**The survey** (`Pass.survey_text`) is a retained passage whose first line is
`SITREP_RECOVERY_SURVEY v1`: task, category, incarnation, lock, `lock_age` (a
bucket: <1h, 1h-1d, 1d-7d, >7d), phase and its provenance (from the gate
ledger: `planning` / `implementing` / `post_impl`, else `unknown`, or `error`
for an unreadable ledger), `pending_gates` (for `post_impl`: the gates still
blocking archival), `plan`
(`none` / `draft` / `approved`), `plan_signature`, `plan_fresh`, worktree,
attributed and unattributed uncommitted files, `attributed:` and `overlap:`
lines, commits and `branch_head`, and a `warning:` line (surviving work,
unattributed shared-tree edits, incomplete evidence, or `none`). Evidence is
source-tagged and advisory: shared-tree files are attributed to a task only when
its plan or task text names them, and task/plan data is excluded.

**Rank and group** (`Pass.rank_of`, `Pass.group_of`). The rank is not stored;
the title and survey carry its inputs. Rank 1: an approved plan, phase
`implementing` or `post_impl`, signature not `stale`, `plan_fresh` `fresh`, and
surviving work; rank 2: any other approved plan; 3: a draft; 4: no plan.
Crashed items of rank 1-2 go to `now`, rank 3-4 to `next`; orphans to `next`;
stale locks to `waiting`.

**Idempotence.** Stored evidence holds only time-invariant facts (absolute
`locked_at`, bucketed lock age). An equal proposal writes nothing
(`unchanged`), so a recovery item's `checked_at` means **evidence last
changed**, not last scanned. The scan record is the pass's final line, plus
refresh's attempt ledger (below).

**Wire lines** (stdout; `aitask_sitrep_harvest.sh` header):
`CRASH_ITEM:t<N>|c<M>|<added|applied|unchanged|reopened|kept_dismissed|dry_run>|<category>`
(`-` for c<M> when no item exists yet), `CRASH_SKIP:t<N>|alive|unknown|other_host:<host>`,
`CRASH_WARN:t<N>|<reason>`, and one final line:
`CRASHED:crashed=<a>|orphans=<o>|stale_locks=<s>|skipped=<k>|added=<n>|reopened=<r>|warned=<w>`,
`CRASH_NONE:nothing_inflight`, or `CRASH_FAILED:<reason>` (exit 1). Test seams:
`AITASK_SITREP_CRASH_FAULT`, `AITASK_SITREP_CRASH_PAUSE_FIFO`,
`AITASK_SITREP_NOW`. A cold pass costs about 0.4 s per newly stored item; a
steady pass with nothing new is under a second.

**Refresh** (`lib/sitrep_refresh.py`). `recover:` items are `check="recovery"`
targets (`REFRESH_ITEM` kind `recovery`) that carry their recorded incarnation.
`recovery_refresh_verdict` maps the shared table: stored rows → `open`, rows
2 / 4 → `unknown`, rows 3 / 9 → `done`. Row 1, a missing recorded incarnation
or a **new episode** (the key differs; the detector owns new claims) →
`unverified`; an equal verdict → `unchanged`. Neither result word writes
anything, so the item keeps its rev and `checked_at`, and a run with any
`unverified` target prints `REFRESH_WARN:unverified|<n> not verified`.
Recovery targets take turns by an advisory attempt ledger,
`<git common dir>/aitask-sitrep/refresh_attempts.json` (entries pruned after
7 days; a lost or corrupt ledger only makes targets look older;
`REFRESH_WARN:attempts_unwritable|<reason>` when it cannot be stamped), not by
`checked_at`.

## Focused review of one frozen agent

`ait sitrep focus` is the mechanical half of the skill's `>a <agent>`: harvest
one frozen agent, read its whole capture for follow-ups the harvest missed,
keep evidence, and record that the review was done. The line grammar is in the
header of `lib/sitrep_focus.py`. What its results mean for the agent as a whole
is the next section, "Processing status of a frozen agent".

- **Resolution.** `show <agent>` takes a record id, a window name or a task id
  (`t42` / `42`). Candidates are the records whose root canonicalizes to this
  repository (`canonical_root`, so an `aiwork/` worktree is local). The match
  is the union of exact keys with no precedence, because an 8-digit task id is
  also a valid record id. Two candidates are `ambiguous`, listed as
  `<id>:<state>:<window>` for a rerun with `show --id <id>`, the exact form,
  which matches the record id only. A live record, a transitional state, a
  held lease, the sitrep agent's own record, another repository's record and
  an unreadable registry are each refused by name, never reported as
  `not_found`. Every other verb takes the record id and resolves exactly
  that record, so the record whose repository is checked is the one whose
  capture is opened. The snapshot checks the record's repository again on
  the record it reads and at the final recheck, because the record version
  does not include the root.
- **Instance and digest.** A record id survives restore + re-freeze, and the
  freeze rewrites `capture.txt` in place. `show` reports `INSTANCE` (a hash of
  id, `frozen_at` and the capture path; a stand-in respawn does not change it)
  and the capture's full sha256. Every later verb takes both back and exits 3
  (`FOCUS_STALE`) when either moved: the caller restarts from `show`.
- **One snapshot.** Each verb reads under the badge's publish-gate discipline:
  the record settled before and after, one versioned read of the capture, the
  receipt read only for a non-empty capture, then every consumed version
  re-checked (one retry, then `changed_during_read`). The capture is
  classified first:
  - `present`: at least one byte;
  - `empty`: 0 bytes. The harvester writes no receipt for it and the drop gate
    treats it as no text to lose, so completion needs an eof read instead of a
    receipt. A leftover receipt beside it is never opened;
  - `missing`: no capture path or no file, reported by `show` and refused by
    every other verb;
  - `unreadable`: refused everywhere, never taken for empty.

  For a present capture, a receipt that names another store is refused
  (`foreign_store`) whether or not it still certifies the current bytes.
- **Chunked reads.** `read` serves at most `--max-lines` / `--max-bytes` per
  chunk and ends with `next=L<n>:<off>` or `eof`. A line is never cut off: one
  that does not fit is served in byte segments `L<n>@<s>-<e>/<len>`, split only
  between characters, and the cursor resumes at the byte offset. The display is
  reversible (`unescape`): backslash, control characters and invalid bytes are
  escaped. Lines split on `\n` only, the store writer's rule, so a line number
  means the same thing in `read`, `retain` and a pointer.
- **The coverage ledger** `<capture.txt>.reviewing` records the served ranges,
  bound to the digest and instance. A line counts once a whole-line entry
  covers it or its segments cover every byte. `complete` refuses with the
  unserved ranges until the whole capture is covered. A chunk counts only
  after it was written and flushed to the caller; a failed delivery records
  nothing. The ledger shows that every byte was served; whether the agent
  analysed it is for the skill's approval step to judge. A ledger write failure still serves the chunk with a
  warning; coverage then lags, so `complete` refuses (fail-safe).
- **The findings list** `<capture.txt>.findings` (`note`, `notes`;
  `lib/sitrep_focus_notes.py`) keeps the reviewer's findings (a range and one
  line of text each, numbered, append-only) and how far the capture was
  analysed, so a review survives a lost context. This cursor is separate from
  the ledger: the ledger credits a chunk when it was delivered, and a session may
  end before noting it. A resumed review continues from the findings' `through`
  and reads at most the un-noted chunk again. `note` names the cursor it
  continues from (`--after`, else `stale_cursor`), and `--through` may not pass
  the ledger's served prefix (`not_served`, naming the position to read again).
  `through=eof` closes the list. `complete` does not read this file.
  - *Integrity.* The file is bound to the digest and instance and carries a row
    count and a sha256 over its content, so a file cut at a row boundary or with
    a changed row is `unreadable`, never a shorter list. It detects accidents,
    not tampering. A discarded list (`digest`, `instance`, `unreadable`) is
    reported by `notes` without `--from`, reads as empty, and is replaced by the
    next `note --after none`. Those three are verdicts on contents that were
    read. When the file cannot be read at all (permissions, an I/O error, or
    something other than a regular file under that name), `note` and `notes`
    fail with `findings_unreadable:<err>`, `show` prints `NOTED:unreadable`, and
    the file is left as it is.
  - *Size.* At most 2000 findings and 131072 bytes of rows, so one pass can hold
    the whole list. `notes` prints one metadata line; `notes --from <k>` prints
    one page of at most 24576 row bytes, never a cut row. A page is whole when
    its header and footer are there, its rows are numbered contiguously from
    `from=`, `rows=` equals the rows seen, and `next=` (or `eof`) follows.
- **One lock for the side files.** Every write to `.reviewing`, `.findings` and
  the `.reviewed` marker happens inside `_locked_binding`: take the record's
  focus lock, take a fresh snapshot and check it against the caller's instance
  and digest, then read, change and write. Without the second check a stale
  writer reads a newer reviewer's file as empty (the marker as stale) and
  replaces it. The lock is `<frozen root>/.focus-locks/<record id>.lock`,
  outside the capture directory: a restore deletes that directory and a
  re-freeze recreates it, so a lock file inside it would not exclude a writer
  from before the restore. Never remove a lock file while its record exists, for
  the same reason. A `.focus-locks` that is a symlink is refused and nothing
  behind it is touched. A `note` or a `complete` that waits longer than 10 s is
  refused `busy_review`. A `read` that waits that long warns
  `ledger_unwritable:busy` and its chunk is not credited. `read` delivers its
  chunk before it takes the lock, so it can end `FOCUS_STALE` or `FOCUS_REFUSED`
  after a chunk: nothing was credited, and the caller discards that chunk and
  restarts from `show`. `complete` runs its checks and its marker write under
  the lock, so a stale `complete` never replaces a newer review's marker: that
  reviewer's reads, notes and `complete` all need the same lock. Restore and
  re-freeze take no focus lock, so a restore and re-freeze between the second
  check and the write still lets the old marker be written into the new capture
  directory; it reads `stale`, and `complete` then ends `FOCUS_STALE`. The
  record's files read under the lock (the capture, its receipt, the side files,
  the marker and the store's `todo.md`) are opened without blocking and refused
  unless they are regular files (`_open_regular`,
  `frozen_sitrep.read_versioned`), so a FIFO at one of them is reported
  unreadable at once and cannot block a writer that holds the lock.
- **`locate`** (read-only) tells whether a retained passage is in the bound
  capture, for a resumed review that no longer has the text. Whole lines match
  only whole lines. A one-line passage retained as a byte segment also matches
  inside a line. The retained file must be a regular file in this store's own
  `sources/` directory (neither may be a symlink), its bytes must hash to its
  name, and the range must be in bounds; anything else is `pointer_unreadable`.
- **Retained passages.** `retain --lines <a>-<b>` (or one byte segment
  `<n>@<s>-<e>`, for evidence inside a line above the writer's 64 KiB cap)
  sends the exact bytes through the store writer and returns its pointer:
  retained line k is capture line a+k-1. It refuses non-UTF-8, NUL, empty and
  oversized passages before the writer, and a store that is not git-ignored.
- **The bound harvest.** `harvest` takes the record lease, the same lease Drop
  harvests under, so restore, the leased drop/close and reconcile are refused
  while it runs. It passes `--expect-sha256` / `--expect-lease` to
  `aitask_sitrep_harvest.sh record`: the harvest checks the digest and the
  lease before any plan write and before apply loads the store, the lease (and
  its owner being alive) before every writer launch, and the lease before the
  receipt. A capture switched in between writes no item and no receipt. The
  harvest runs in its own process group (`bounded_run.run_bounded`);
  SIGINT/SIGTERM/SIGHUP become cancellation. The focus process owns the lease
  and releases it itself, right after the ordinary bounded group shutdown and a
  short advisory probe, then ends by the recorded signal. The per-launch guard
  is best effort against later writes: after a SIGKILL of the focus process, a
  writer already launched may finish its one atomic, dedup-keyed write.
  Without the two flags the harvest is unchanged (Drop's pre-kill harvest,
  `all`, the monitor's `h`). The nonce-less drop of an explicit user kill is
  not excluded by the lease: it removes the capture, and the harvest then
  fails and writes nothing for other bytes.
- **The completion marker** `<capture.txt>.reviewed` is written atomically by
  `complete` after the snapshot, the harvest (non-empty capture), the full
  coverage and the named items (`--items c<N>,… | none`) are all checked. It
  records the record, instance, digest, store, line count, items and time. A
  marker for other bytes, another instance or another store is stale: ignored,
  never deleted. It is not a certification: `capture_harvested`, the badge and
  the reverse index never read it, and `drop` / `purge` remove it with the
  capture directory.
- **The skill side (`>a`, `SKILL.md.j2`).** One approved batch per capture. The
  read walks each chunk's exact span, from the cursor to
  `next=L<n>:<off>` or eof (the empty capture's one answer is
  `from=L0:0|of=0` then eof). A chunk that fails the walk is read again at the
  same cursor with half the bytes, clamped to the helper's 256-byte minimum
  (halving 24576 goes 384 → 192, which `read` refuses as a usage error); a
  failure at 256 stops the review incomplete. A `FOCUS_WARN:…|ledger_unwritable`
  chunk is served but not credited, so a repeated warning stops the review
  before any proposal. Item identity is the underlying work: a task ref, a push ref, a
  trail handle, or else the same action or decision. A title only finds
  candidates, and a passage or a `related:` link is evidence, never identity.
  The approval shows each item to close with its rev; step 5(a) requires the
  fresh rev to equal it (else rebuild and ask again), and the closures pass the
  approved rev, so a closure never lands on a version the user did not see.
  The write order is items, then closures, then `complete`, then the direction
  text. The direction step is resumable and re-runs on the `REVIEWED:done`
  path. Its affected set comes from the marker's items and the receipt's
  `LINK` items (so a closure-only batch keeps its directions), and what is
  owed comes from the `>n` tier-4 checks. The drop verdict keeps three facts
  apart: drop-gate eligibility, review completion, and what survives. A
  certified receipt can retain nothing (`nothing_found`), so loss is derived
  from verified evidence only: a review case whose hex is the digest's first
  16 hex with `INPUT …|ok` and `record=<id>` is a raw copy. The marker proves
  completion only: its `items=` are the ids of one `complete` call, so items of
  an interrupted or adjusted earlier batch, and passages retained by a failed
  write, lie outside it. The evidence candidates are therefore the `LINK`
  items, the marker items and every item whose origin names the agent's task
  or window. `>a` writes `agent=<window>` (not `agent=sitrep`) into every item
  it adds, so a taskless record's earlier items stay findable. It reads
  `FOCUS_RECORD:` from both ends (a window name may hold `|`, which shifts a
  positional split) and keeps the window only when it is made of
  `[A-Za-z0-9._-]` and is not `sitrep`, the fallback value itself; the writer
  refuses whitespace and `|` in an origin value, so any other window falls
  back to `agent=sitrep`, which never names an agent, and a record with neither
  a task nor a usable window has no such key. The inventory is complete only
  when the run reached step 5 from a closed findings list with full coverage,
  checked each candidate's `capture:` pointers with `focus locate`, and the
  record has one of those keys. The done path and
  every early exit list the candidates as possibly saved and call the rest
  unverified. The contract test
  `tests/test_sitrep_skill_contract.sh` section g runs each example block on
  frozen records.
- **`>a` keeps its findings beside the frozen capture
  (`<capture.txt>.findings`), so a review survives a lost context.** Each chunk that passed the walk and the coverage check is noted
  before the next read (`focus note --after <last through> --through
  <next=|eof>`, with the chunk's findings on stdin, or no file when it had
  none: the heredoc always sends a line, and an empty line is a bad finding,
  while a zero-byte file would be accepted with `added=0`). A finding is saved with the
  chunk it was seen in, never deferred: the note moves the resume point past
  the chunk, so a deferred finding is lost by a break while `complete`, which
  never reads findings, still succeeds. Inside the line a chunk ends in, the
  finding is the served segment `L<n>@<s>-<e>`. A resumed review starts at
  `focus notes`' `through=`, never at the ledger's coverage, so at most the one
  un-noted chunk is read again. Refusals of `note`, and of a `read` that
  delivered a chunk, go through one table keyed on the reason after
  `FOCUS_REFUSED:`: `note`'s own reasons first (`stale_cursor` → re-read the
  cursor; `bad_finding` → fix the line, narrowing `beyond_through` to what was
  served; `not_served` → one repair pass; `busy_review` / `findings_full` /
  `not_after` → stop), any other reason means the record moved (restart at step
  1). The `not_served` repair reads from `served=` to the noted cursor without
  noting (or re-reads the uncredited chunk); the same `served=` twice stops.
  Step 1 routes `REVIEWED:done` before `NOTED:unreadable`: the done path never
  reads findings, and an unfinished review with unreadable findings stops
  without `--after none`, which would replace a list that may be intact.
  A closed list never proves coverage (the ledger can be lost after it
  closed), so a coverage gate runs before step 5: `COVERAGE` must be
  `<n>/<n>` with `n` above 0, or `0/0|eof`; otherwise one full re-read that
  notes nothing, then a stop before any proposal if it is still not full. Step
  5(a) checks the coverage again, which catches coverage already missing at
  that point; a ledger lost after that check, while the writes run, still
  surfaces as `not_fully_read` at `complete`, and 5(d) reads the missing
  ranges and retries `complete` (the items already written stay). A failed
  write in (b) or (c) is terminal for the attempt (report what landed and
  never run `complete`), and so is a `complete` that fails to write its marker
  (`FOCUS_FAILED:…|marker_unwritable:`). A busy `complete` (`busy_review`) also
  ends the attempt with the items kept, but its verdict is read from a fresh
  `REVIEWED`: another session may have completed the review meanwhile.
  Step 5 folds the closed list page by page (`--from k --max-findings N`):
  every page's `of=` must equal the `count=` of the metadata read, the first
  page included, because a discarded list pages as an empty one with no discard
  line; a mismatch re-reads the metadata once and folds again from 1. Any other
  failed page walk halves the row budget to 1, then stops. The proposals live
  only in the session (a break folds again from finding 1, with no capture
  read), and the approval is asked only by a session that folded every page.
  A proposal keeps each range it folded and never merges two: every finding
  range lies inside one chunk, so it is within `retain`'s 65536-byte limit,
  while a merged range may not be (three 23000-byte lines merge to
  `too_large`). That bounds the size only: a NUL byte or invalid UTF-8 in an
  approved range is still refused, and any `retain` refusal is a failed write,
  never a silently changed range. One `retain` per range, one `capture:` line each, and identity
  needs at least one pointer and every pointer to locate. An item an
  interrupted attempt already wrote (its origin names this agent, it has at
  least one pointer and every pointer locates) is a recovered item, kept once
  however many findings lead to it (`complete` refuses a repeated id): no
  new proposal, revalidated in 5(b), and its id goes into `complete`'s
  `--items`, so the marker and the direction recovery in 5(e) include it. The writer measures a context entry as
  `"\n".join(entry.body_lines(1))` in UTF-8 against 2000 bytes, with the
  direction key in its stored spelling `theme` (4 bytes shorter than the
  `direction` the input carries), after checking the 400-character background;
  the `context-bytes` example counts the same form, and ranges that do not fit
  are named in the question as not attached. The long-read question is asked
  only above 512 KiB of unanalysed output (`remaining=`): over 62 real frozen
  captures the median is 208 KiB, p75 392 KiB, p90 637 KiB and the largest
  1.26 MB (12,484 lines); 40% are above 256 KiB and 18% above 512 KiB. A
  trailing-padding trim (about 22% of the bytes) was rejected: it would change
  the reversible display contract and the span-walk grammar. Section g of the
  contract test substitutes one logging wrapper for `aitask_sitrep.sh` in every
  example it runs, so each "nothing is read again" claim is proved from the
  calls the skill's examples make, not from the (idempotent) ledger; the
  test's own probes (`show_of`, `bind_rec`) call the helper directly and stay
  out of the log.

## Processing status of a frozen agent

`lib/frozen_processing.py` is the one derivation of where a frozen agent stands.
A surface that shows it must take both the values and the words from there. The
module docstring is the contract.

- **Eligible and finished are separate facts.** `drop` is the drop gate's own
  predicate (`agent_sessions.receipt_certifies`, on the same snapshot): is there
  text the drop would lose? `finished` asks whether the session was dealt with:
  harvested, reviewed, its triage decided, nothing outstanding. An agent nobody has reviewed
  is usually `eligible`, so the wording never calls a drop "safe". The stricter
  check that the receipt is this store's ordered base feeds `harvest` only.
- **Independent fields, one snapshot.** `focus show` and the status read the same
  `sitrep_focus.show_status`. The snapshot re-checks its own inputs, but the side
  files and the attribution read of `todo.md` come after it, so the whole
  derivation sits between two readings of the same versions. A difference is
  `unknown(changed_during_read)`, and an unknown is never cached. A scan lists the
  records once, so it checks the registry again just before it returns a cached
  status: another record's derivation may have run in between.
- **What cannot be read is reported.** An unreadable registry is
  `tracker.problem`, not an empty list. A missing `todo.md` means "no items" only
  in a store that was never initialized; in an established one it is `store_damaged`. A missing
  capture may be dropped (there is nothing to lose) but its review cannot be
  confirmed, so it is never finished. An empty capture can be. A failed second
  read of the receipt makes `drop` unknown, and then `finished` is unknown too.
- **Which items belong to the agent.** The receipt's links are confirmed. An
  item the harvest wrote (`derived=script`, whatever its kind is now) is owned,
  and vouches for related items, through a receipt link only. There are three
  reasons: the harvest relates each new wrap-up question to earlier runs with the
  same banner, with identical prose even its passage is found in both captures,
  and `focus complete --items` accepts any existing item id. An item the agent
  wrote is confirmed by the review marker, or by a `related:` line plus
  `capture:` pointers that are all found in this capture. Everything else that
  names the agent, or is related to one of these items or to a harvest-written
  item in the marker, is a *candidate*: listed, never the target of a next
  action, and while undecided it keeps `finished` unknown.
- **The next action is one the tools accept.** `triage` and `decide` name `open`
  items only, and `triage` only a harvest-written item still titled and typed as a
  wrap-up question or review case. Any other undecided linked item gets
  `inspect`, because Triage refuses it. The "Needs" text uses the same split.
- **Refresh does not repair every receipt.** The maintenance harvest skips a
  receipt that certifies the capture and has the current `links=1` line, unless
  the capture has nothing to extract. Damaged link ids under such a line
  (`receipt_links_damaged`) therefore offer no recovery action; the text names
  `record <id> --force`.

A priority question (a `priority:` ref) is about a task, not about the session
that created it. `_attribute` puts it under `tracked` before any other rule,
whether the review marker names it, an item of the agent is related to it or its
origin names the agent's task. So an agent can be finished and dropped while the
priority questions of its follow-ups are still open.

## Priority questions

A finished run's follow-up tasks carry a priority that an agent guessed. The
sitrep agent assesses them, and each assessment waits in the list as a question
until the user decides. `lib/priority_pending.py` is the one owner of who is
eligible and in which state; its module docstring is the contract.

**Eligible** is an open task of this project that the harvest's own records show
as created by a run (its completion banner, or a `Created:` line in the item's
passage), or that an approved `>t` / `>a` review added. Left out are manual
verification tasks, tasks with a confirmed priority, and tasks or questions the
user dismissed. Whether the run was triaged, whether its frozen agent still
exists and whether the task's own item is `done` play no part. For a dismissed one,
`pending <id>` answers `SETTLED` with that reason, so a question dismissed while it
was in a queue is left out. A task that a user names to `/aitask-priority` is assessed
all the same.

| State | Meaning | Who acts |
|---|---|---|
| `unassessed` | nobody has assessed it; there is no question | the agent |
| `outdated` | its question rests on facts that changed, or is over 7 days old | the agent, again |
| `waiting` | assessed and still valid | the user |
| `settled` | confirmed, picked, folded, finished or a manual verification task by now; the next refresh or `settle` closes the question | nobody |
| `unchecked` | something cannot be read; reported with the reason, never as zero work | |

**The item.** `kind=question`, `derived=agent`, `group=next`,
`ref=priority:t<N>[_<M>]`, one per task, reused when the task is assessed again.
The ref needs format 5. `add` and `update` refuse it; the only writer verb that
creates one is `priority-apply` (`--ref`, `--expect-rev absent|<rev>`, `--title`,
the context on stdin: one atomic write), and only `aitask_priority.sh keep` calls
it. `KEPT:c<N>|dismissed` means that the user's dismissal stands. The assessment
itself is one retained passage (`priority question v1`, `key=value` lines) that
the item's context points at. It holds everything a later conversation needs to
ask: level, reason kinds, explanation, certainty, the other plausible levels, the
comparison scope and time, what could not be checked, and the tasks that
influenced it. What the task is about, its current level and its save token are
read anew.

**When it is decided.** The passage also holds a digest of `priority_changed_at`, a
missing one included. Every framework write of the priority renews that field, so a
confirmed priority closes the question only when the digest differs. With the same
one, only the fields around it were edited: the question goes out of date, and `keep`
accepts the new assessment although the priority reads confirmed. When the passage of
such a question is damaged, nobody can tell which case it is: it reads `unchecked`
(`decision_unknown`), refresh reports `unverified`, and it is neither closed nor asked.

**When it goes out of date.** `facts` prints an `ASSESSED` token next to `SHOWN`:
the `SHOWN` token plus a digest of `depends`. `keep` compares it before storing.
It also compares each influencing task (`--named`) with the status, level and state
(`verified`, `unverified`, `assumed`) that the agent was shown. A second confirmation
of a level that was confirmed already is not noticed there. Later, `out_of_date` compares the token, the status, level and confirmation date of each
influencing task, and the age. `SHOWN` alone does not
cover `depends`, and the influencing tasks are in no token, so `save` would accept
an answer to a question whose reasoning no longer holds. That is why
`ask-and-save.md` checks every **stored** assessment with `pending <id>` directly
before each question, whoever stored it and however recently. It is the one owner
of that check, for sitrep and `/aitask-priority` alike.

**Limit and order.** `pending --batch 10` takes the oldest first and alternates
between `unassessed` and `outdated`; unused places go to the other kind, so neither
starves the other. `pending --questions` gives one question per task: levels of
disagreement, then uncertainty, then preference. (`order`, used by a standalone
`/aitask-priority`, sorts the same way and then groups up to five clear cases.)

**Refresh** (`check="priority"`): settled → `done` with the reason, otherwise
`open` with an empty outcome or `out of date: <what changed>`. A task that cannot
be read is `unverified` and nothing is written, as for recovery items. A stored
assessment that cannot be used is out of date, so the task is assessed again: the
passage is missing, its bytes do not match the fingerprint in its name, or it is
about another task.
Refresh creates no question.

**Where it runs.** Assessing is model work, so it happens only in the sitrep
agent's turn, by one shared procedure
(`.claude/skills/aitask-sitrep/priority-questions.md`): at the end of `>t`, after
the verdict of `>a`, and in `>i`, which also asks. Harvest and refresh make no
model call.

**For other surfaces.** Use `survey()`, or the `pending --summary` line, for any
count or badge. Never derive eligibility or freshness again, never add the
counts together, and show `SUMMARY_FAILED` as a failure.

## The agent never harvests itself

Harvest skips any session record whose window matches `SITREP_WINDOW_RE`:
`HARVEST_NONE:<id>|sitrep_agent`, with a receipt so `drop` and `purge` stay
unblocked. The sitrep screen only echoes the store (banners it is triaging, trail
handles it reports), so harvesting it would feed the store back into itself. The
match is the window name, so a hand-renamed sitrep window is harvested normally —
at worst duplicate, linked triage items, never lost ones.

## The monitor surface

`monitor/sitrep_close.py` (`SitrepCloseMixin`, mixed into both apps) owns `h`
and `S`; the TUI switcher's `S` lives in `lib/tui_switcher.py` and shares only
the result wording (`sitrep_cli.sitrep_open_message` — lib/ never imports the
monitor package).

**`h` — harvest-and-close.** The order is the contract: capture first, show what
was captured, then offer the close.

- **Target.** The full monitor's focused card or the minimonitor's followed
  agent — AGENT cards only (`_current_agent_snapshot` can return a TUI or shell
  card, which `_kill_target_state` would call `live`). `unverified` state or an
  unknown project root (`_strict_root_for_snap`) stops before anything runs.
- **Harvest.** A frozen agent: `harvest record <id> --force` (`--force`
  because the detached post-freeze harvest has usually written the receipt
  already, and a short-circuit prints no item lines). A live agent: one gateway
  `capture-pane -p -J -S -50000` (the freeze default depth), piped into
  `harvest capture --root --agent --task --operation`. A live
  `agent-sitrep[-n]` window is never captured or harvested (`capture` does not
  consult the window name); its report is `skipped`, which is ok.
- **Report.** `parse_harvest_output` reads the helper's lines; ok only when the
  exit is 0 AND the last final line is `HARVESTED` / `HARVEST_NONE`.
  `HARVEST_REVIEW:` lines become `reviews` (verdict "output kept for sitrep
  review"; still ok, since the case was saved before the receipt). Titles come
  from a lock-free store read (`item_titles`, display only).
- **Dialog.** `HarvestResultDialog` (a `GuardedModalScreen`, its own CSS, plain
  Content for every harvested string). A failed report renders only **Close** —
  no affirmative button — and the confirm callback re-checks `report.ok`.
- **Run identity.** A pane id is a container: a freeze or restore respawns
  another process into it. `RunIdentity(pane_id, pane_pid, server #{pid},
  @aitask_frozen)` is read before and after the harvest (a change fails the
  report). At confirm: a frozen close requires the snapshot's record AND the
  live `@aitask_frozen` option to still name the harvested record, then
  `_drop_frozen` (the leased `aitask_frozen.sh drop`, via `run-shell -b`, which
  harvests again under its lease); a live close re-reads `_kill_target_state`,
  then `TmuxMonitor.kill_agent_run_guarded` — ONE `if-shell -F` gated on
  unfrozen + the bound `pane_pid` + the bound server pid, then a read-back:
  `killed` / `changed` (pane still there: refused, "press h again") /
  `unknown` (never read as gone). **Pane only, never the window:** the
  condition is evaluated in the target pane's context, so nothing at dispatch
  can prove the window's other occupants — a single `swap-pane` (or a pane
  moved in) would hand a `kill-window` an unrelated, unharvested agent under an
  unchanged window id and pane count. The killed agent's bound helpers go with
  the guarded sweep, and a companion minimonitor closes itself once it is
  verifiably alone (`_check_auto_close`) — the "kill the companion only, never
  the window" rule. The condition grammar is `helper_panes.all_of`, shared with
  the helper sweep.
- **Runner.** `run_owned_group` (`AgentMarksMixin._run_sitrep_harvest`): its own
  process group, killed as a group on timeout AND on cancellation (Textual
  cancels workers at app exit; `wait_for` does not touch the child), the
  cancellation then re-raised. `_run_marks_cmd` would kill only the wrapper,
  leaving the Python child holding the store mutex.

**Maintenance.** The sitrep steps are part of the maintenance pass,
`lib/maintenance_pass.py`, one detached process per interval (600 s) and tmux
server, whose module docstring is the contract. After the sessions purge and
the frozen reconcile it runs one global `harvest all`, then for each observed
project root that already has a store `crashed --root <r>` (timeout
`HARVEST_CRASHED_TIMEOUT`) and only then the refresh, so a pass refreshes what
it harvested and detected, and kept records (`KEPT:…|unharvested_text`) become
droppable and purgeable. A failure in one root does not stop the next; the
next pass retries.

- **Who starts it.** The shared status server, for its subscribers; a monitor
  only while no server covers its stores (`MonitorClient.job_runner`, "Shared
  jobs" in `monitor_status_protocol.md`). Both use `MaintenanceDriver`
  (`monitor/maintenance.py`). A replay starts nothing.
- **Once per target.** The pass takes a claim beside the sessions store, per
  tmux server, and keeps its schedule in the claim record. Two more guards
  cover targets that several claims reach: `harvest all` (beside the sessions
  store) and each root's crash check and refresh
  (`<root>/.aitask-sitrep/maintenance-claims/v1/`). A root already served this
  interval by another pass is skipped and listed in that pass's record. A pass
  that finds another pass still harvesting after its bounded wait starts no
  crash check and no refresh, and records each root as `root_deferred:`.
- **Roots.** Every root is resolved with `sitrep_harvest.canonical_root`
  before the `store.init` check, so sessions in a linked Git worktree maintain
  their repository's one store. The resolution runs before the claim is taken,
  because it runs Git under no deadline.
- **Time.** The pass must be idle before it is next due. Each step's timeout
  is clamped to the time left, a root's refresh is reserved before its crash
  check starts, and roots are served oldest first, so a slow pass serves fewer
  roots and the rest come first next time. The refresh gets `--budget` from the
  same arithmetic (60 s when there is time).
- **Under a claim** the refresh's own-session workers keep the claim's lock
  descriptors, and its writer runs behind a deadline wrapper that holds them,
  so the claim lasts exactly as long as anything the pass started
  (`AITASK_MAINTENANCE_LOCK_FDS`; without it both spawn sites are unchanged).
- **Looking at it.** `python3 .aitask-scripts/lib/maintenance_pass.py status
  [--root <r>]…` prints one line per claim or guard: running or ended, age,
  runner, pid and the script copy that ran it. `AITASKS_MAINTENANCE_CLAIM=0`
  runs passes unclaimed.

**Indicator.** The full monitor's session bar shows `sitrep N now` — open items
in the Pick-now group of its own repository's store (`SitrepNowCounter`, read
off the pump with `asyncio.to_thread`, recounted only when the sha256 of
`todo.md` changed). No store, an unreadable one, or zero → no term. The
minimonitor has none (its session bar is hidden by default).

**Frozen-agent badge (t2337).** A frozen list row in both TUIs reads `frozen`
until a verdict is validated, then the advisory badge **in place of** the word
(`monitor_shared.format_frozen_state`, t2354): the row's cyan `F` already says
frozen, and word plus badge left the 40-column minimonitor name below
`_MIN_NAME_CELLS`. The docked own-agent card keeps `frozen <MM-DD HH:MMZ>` and
appends the badge, budgeted to its one row at the configured width
(`_own_frozen_line`, t2359): the stamp is shed first, then the word beside a
badge, then the badge is clipped. A pane narrower than its configured width
is t2007's. It is derived by `lib/frozen_sitrep.py` from the receipt and
the store, so nothing is marked by hand:

| badge | state | derived from |
|---|---|---|
| `unharvested` | `unharvested` | the receipt does not certify the current capture |
| `drop ok` | `nothing` | certified (or no text to lose), no linked item |
| `drop ok, triage` | `triage_open` | a linked triage question is open (or `unknown`) |
| `drop ok, triaged` | `triaged` | every linked triage question is `done` |
| `drop ok, closed` | `closed` | all closed, but a triage question was dismissed or only a review was linked |
| `drop ok, review` | `review_pending` | the linked review case is open |
| `drop ok, ?` | `unlinked` | certified by a receipt from before the link lines |
| `sitrep ?` | `unknown` | anything unreadable, malformed, in flight or changing |

- **Safety** comes only from `receipt_certifies`, the drop gate's own rule.
  Triage state never implies it, and `unknown` never reads as safe. Drop
  re-checks everything itself.
- **One snapshot, one publish gate.** The capture and the receipt are each read
  once (fstat on the fd), with todo.md only when an item is linked. A verdict is
  published, and cached, only after a post-read check that every consumed input
  is still at its version. The inputs are:
  - the record's `(state, op_nonce, capture_txt, pane_id, standin_pid,
    frozen_at)`;
  - the `(ino, size, mtime_ns, ctime_ns)` of the capture, the receipt and
    todo.md (ctime so a permission change alone invalidates a cached verdict).

  This gate covers the fresh read, the cache hit and the empty capture alike.
  The record must be settled (`frozen`, no lease), because the freeze engine
  rewrites `capture.txt` in place. A mismatch retries once, then gives
  `unknown(changed_during_read)`, uncached.
- **Derived once, by the producer.** `TmuxMonitor.commit_snapshots` stamps each
  frozen snapshot with the last finished verdict (`PaneSnapshot.frozen_sitrep`,
  `""` for none) and starts one background pass (`lib/frozen_sitrep_pass.py`)
  without waiting for it. A commit during a pass stores the newest ids for one
  queued pass, and the next ordinary tick shows what a pass published. The
  shared status server is that producer for every subscribed TUI, and a TUI
  without a server runs the same code itself. Only those two turn it on
  (`TmuxMonitor(frozen_sitrep=True)`). The wire member, the pause rule (no
  verdict survives a time without subscribers) and the same-stores rule are in
  `monitor_status_protocol.md` ("Frozen-agent badges").
- **Rendering.** `AgentMarksMixin._frozen_sitrep_state(snap)` is the one read.
  A state this version does not know shows `sitrep ?`.
- **Instance binding.** A verdict carries `(record id, pane id, stand-in pid)`,
  and the producer stamps it only on a pane that matches all three. A
  restore + re-freeze keeps the record id, so a verdict from an earlier freeze
  is withheld until a pass settles against the new stand-in.
- **`unknown` is never cached:** its cause (a store not yet readable, an item
  not yet written) can clear with no change to the versions a cache hit
  rechecks.

**Processing line on the drop surfaces.** `lib/frozen_drop_line.py`
(`ProcessingLine`) is one widget, placed by every dialog that leads to a drop
outside the sitrep TUI: the `k` confirms of `ait frozenagent`, the monitor and the
minimonitor, the `h` result dialog, and the record details of the `F` fleet
dialog. It shows the drop fact, the processing fact and the next step
(`frozen_processing.drop_confirm_lines`).

- **It never holds anything up.** The dialog opens at once with
  `Processing: checking…`, and the widget's own worker derives the status in a
  thread, bounded by `PROCESSING_LINE_TIMEOUT`. The buttons, the harvest and the
  guarded drop never read it. Closing the dialog cancels the worker.
- **It is checked again before it is shown.** At delivery the registry is read
  once more on the event loop, and `frozen_processing.publish_reason` compares
  the record with the one read when the dialog opened. Another freeze, a lease or
  restore that began meanwhile, or a record that is gone gives
  `Processing: unknown — <reason>`, never the finished verdict. The registry
  reads use `read_drop_record_strict`, so an unreadable or missing store is not
  reported as a vanished agent.
- **`k` starts on Cancel**, and shows the card's badge only beside a fresh
  "eligible" with nothing unknown: the badge comes from the snapshot and can be
  older than the line.
- **`h`** shows the line only after a successful harvest of a frozen agent.
- **`F`** shows it as the `Processing` field, for records without a task too. A
  record frozen again since the census reads as changed. The list rows carry no
  status, because deriving one reads that agent's saved output.
- **Wording.** A drop is "eligible", never "safe". `ELIGIBILITY_TEXT` is the only
  wording of that fact outside the badge, and the sitrep TUI's `Frozen` line
  (`frozen_processing.describe_source`) uses it too.
- **Small screens.** The text scrolls inside `max-height: 45vh` and the buttons
  sit outside it, so both stay on a 40x20 screen. The `h` dialog also has a
  header and a verdict that wrap to different heights, so it measures them and
  gives its scrolling body the rows that are left (`_fit_body`). Under 24 rows it
  drops its padding and margins (`-short`).
- **Lazy import.** `frozen_processing` is imported in the worker, so the
  `ait frozenagent` stand-in still starts fast.

**Reverse index (t2350).** The sitrep TUI asks the same question from the other
side: a question item's details carry a `Frozen` line per frozen record linked
to it. It names no pane; its `v` key (t2416_3) asks the sitrep agent for
`>a <record id>` (see "Requests into the agent").

- **Source.** `frozen_sitrep.FrozenSourceIndex.scan(store_dir)` runs the
  tracker above over `SessionsView.frozen()` and inverts the verdicts in
  `LINKED_STATES` (`triage_open`, `triaged`, `closed`, `review_pending`). It
  keeps a record only when its receipt's `store=` (carried on the verdict as
  `FrozenSitrepState.store`) has the TUI store's realpath, and when the verdict
  is bound to the record's current instance. Every other verdict, another store
  and any exception give no line: a missing hint is the fail-closed direction.
- **Registry stamp.** `SessionsView` re-reads on a ctime change too, because a
  `chmod` moves ctime only. Without that, a warm view would keep serving an
  unreadable registry, and the hint would outlive its evidence. `load_safe`
  turns the unreadable store into an empty one.
- **Scan only while shown.** The TUI's `sitrep-frozen` thread worker runs one
  scan at a time (a trigger during a scan reruns it once). The details
  screen's `on_screen_resume` is the only request path, because Textual also
  posts `ScreenResume` on the initial push. The 5 s interval rescans only while
  such a screen is active, and store reloads never scan.
- **Freshness.** Each activation withholds the shown line and sets a threshold:
  the sequence number of the next scan to start. A result counts only from a
  scan started at or after it. So neither a map from before the open nor one
  from before the screen was covered (when polling paused) can reappear.
  Delivery goes only to the active screen that opted in (`wants_frozen_sources`).
- **Drop routes.** The line names `h` (Harvest) on the agent's card in the
  monitor and, for a record whose card is missing (e.g. after a tmux restart),
  `ait frozenagent` list mode → Enter → `k` (Drop). List mode does not stamp its
  pane. It never names `ait frozenagent --record <id>`, which stamps its own
  pane as the record's stand-in.
- **One-record verification (t2416_3).** `scan(store_dir, record_ids=…)`
  derives only the named records; `None`, the default, is the full scan above.
  `verify_source(store_dir, num, record_id, instance)` builds a fresh index (it
  runs in a worker thread beside the scanner, so it never shares its tracker)
  and answers `""`, `not_frozen_or_unlinked`, `instance_changed` or
  `verify_error`; it never raises.

**`S`.** The selected agent's root and session, else the app's own; the switcher
uses its selected session. Result lines map to a toast; nothing is claimed for
`SITREP_FOCUS_FAILED` or a refusal.

## The skill

`/aitask-sitrep` (profile-aware stub + `SKILL.md.j2`, resolver key `sitrep`).
On start: `ait sitrep root`, then `list` + `read todo`, then a greeting built
from its Capabilities section. It does **not** harvest or refresh: the TUI does
both at its start and on `r`. `list` exit 4 (store unusable) → it names the
TUI's `R` and writes nothing until `list` reads again.

- **Codes:** `>t [c<N>]`, `>w [<direction>]`, `>d [<direction>]`, `>q [c<N>]`,
  `>tr [c<N>]`, `>p`, `>i`, `>n`, `>c`, `>?`. A bare `>t` triages every open triage item as
  one batch; `>t c<N>` only that item (it never reads, proposes for or closes
  another one). A bare `>w` / `>tr` covers every direction / trail watch. A bare
  `>d` proposes the whole set of directions; `>d <direction>` re-summarises one.
- **Writes only through writer verbs** (`add`, `set-state`, `situation`,
  `upsert-context`, `qa`; for directions `direction-assign`, `direction-set`,
  `direction-rank`, and `direction-remove` only on an explicit request to
  delete; plus `aitask_sitrep.sh case review`), with `--expect-rev` on every
  write to an existing item or direction (`--expect-ranked` for the order);
  `STALE:` means re-read and compare again, never retry blind. `dismiss` and
  `restore` are not the agent's: they are the TUI's `x` and `R`. Neither are
  `direction-freshness` and `retain-baseline`: the refresh writes the verdict,
  and `aitask_sitrep_refresh.sh snapshot` retains the baseline. Priority questions
  are written through `aitask_priority.sh keep` and `settle`. The one write outside
  the list is `aitask_priority.sh save`, for a priority the user has just confirmed.
- **Priorities (`>i`)** follow *Priority questions*. `>t` and `>a` end by
  assessing the follow-ups of their runs and ask nothing; `>a` does it after its
  verdict, which therefore never waits for it.
- **Directions (`>d`)** follow *Saving a proposal*. One read (`list`,
  `directions`, `read todo` for the situation text, every member's context),
  then the trail evidence for EVERY task ref (`aitask_trail_gather.sh
  membership` and `critical-path`; what their lines mean is read from
  `aitask_trail.sh --help`, the one owner of that protocol — the skill keeps
  only its judgement rules), then `snapshot`, one confirmation that
  carries the whole proposal and the full ranked order, `recheck`, and the
  writes: `direction-assign --batch`, `direction-set` per direction (the paired
  `--with-situation` form when the situation text changes with the summary),
  `direction-rank`. Points that are easy to get wrong, each stated in the skill:
  - a summary is written from its baseline file only; critical-path detail is
    not in the baseline, so it goes into the proposal text and `>q` answers;
  - a move is cancelled when either of its two directions is dropped, and the
    other one is snapshotted again;
  - the rev `direction-assign` prints is used for `direction-set` only after
    the block's saved fields and situation text were compared with the state
    the proposal was drafted from (see *Membership*);
  - a rank-only save skips `snapshot` and `recheck`, and unranking everything is
    the `--clear` form;
  - a refusal stops the sequence; what landed stays and is reported, and
    nothing is rolled back;
  - a saved direction reads `unknown` until the next refresh.
- **Next steps are judged by one eligibility rule**, in `>d` and in `>p`. A
  task that a `critical-path` call reports with a readiness other than `next`
  is not eligible, whatever else says so. Every other candidate, a trail's
  `NEXT:` included, needs `Status: Ready` in `aitask_ls.sh -v --all-levels
  9999`, the picker's own listing: `NEXT:` reads the task's status and the
  trail's blockers, so a Ready parent with pending children is `NEXT:` there
  and `Has children` in the picker. The Pick now group and a saved `next` are
  stored values, not evidence.
- **Trail coverage** is about the trails this project owns. The skill offers
  `/aitask-trail` for a direction only when it has at least one task ref, the
  `membership` scan was complete, and every ref came back `NO_TRAIL`. One
  `UNKNOWN` (a partial or failed scan, a task of another project) means the
  coverage is unknown and nothing is offered. The `ait trails --highlight`
  command it names for the user follows the launcher's bounds
  (`_prepare_trails_highlight`): at most `HIGHLIGHT_MAX` ids with
  `--highlight-total`, and no `--highlight-direction` for a slug over
  `HIGHLIGHT_DIRECTION_MAX`.
- **Situation text and summary never contradict.** `>w` reads the record,
  compares its draft with `DIRECTION_SUMMARY`, and pauses the write when a
  disagreement survives one re-read of the items, offering `>d <direction>`,
  which saves the pair in one write. Every `situation` call passes
  `--expect-rev`; on `STALE:` the comparison is repeated.
- **Requests from the sitrep TUI** ("Requests from the sitrep TUI" in the
  skill): the request lines of `AGENT_REQUESTS` (`>d <direction>` and a bare
  `>d` from `D`, `>n` from `n`, `>p` from `N`). For `>d` and `>n` their own
  step 1 is the fresh read; `>d <direction>` is also checked against
  `directions`. A request carries the
  authority of typed input and no more, so every write is still confirmed. Before
  each one the agent re-reads `list` (plus `context c<N>` for an item request,
  `directions` + `read todo` for `>w`) and checks the request on that fresh
  read: an open triage item for `>t`, any listed item for `>q`, a watch with a
  `trail:` source for `>tr`, a direction `directions` lists for `>w`. A failed
  check is reported and writes nothing.
- **Done in the TUI, not here:** show, harvest + refresh, dismiss and restore
  are TUI keys; asked for one, the agent names the key (`r` / `x` / `R`).
- **Guardrail:** the TUI may type into the agent at the user's request; the agent
  never types into the TUI or any other pane.
- **Triage** turns each selected open triage question (one per harvested wrap-up run; all of them for a bare `>t`, one for `>t c<N>`) into
  agent-derived action/watch items after ONE confirmation for the whole batch,
  then closes the question (`set-state … done --outcome "triaged: …"`). The
  mechanical facts come from `ait sitrep triage c<N>` (helpers report evidence;
  the agent judges): the passage pointer, the identity-key files, the copied
  task/plan/commit pointers, which trail handles a **watch** already covers
  (`TRAIL_WATCHED` / `TRAIL_UNWATCHED` — the question itself and non-watch items
  never count), and items an earlier triage of the same question already wrote.
  The skill reads the whole batch with `ait sitrep triage --open`, which ends
  with one `BATCH_TRAIL_UNWATCHED:<handle>|c<a>,c<b>` line per uncovered trail:
  every item is read before anything is written, so two pending wrap-ups naming
  one trail must be coalesced there into ONE watch related to both (empty-ref
  items have no writer-side dedup).
- **Trail watches** carry exactly one `trail:` source in their own context:
  harvest records in-passage handles only on the triage question, and refresh
  follows only a watch with exactly one `trail:` source.
- **Push reminders** use `--ref push:<branch>@<sha>` so refresh can mark them
  done when the commit reaches the push destination.
- **Answers come from the sources** through the context pointers, never from a
  remembered summary; a `checked_at` older than an hour is called out. Every Q&A
  goes to `qa.md`. A question about a direction is answered from a fresh
  `directions`, its members' sources and its trail evidence, never from the
  saved summary; a `stale` or `unknown` direction is called out before the
  answer.
- **What now (`>n`)** is a list-level advisor: a ranked list of the codes to
  run next, each with a reason from the evidence, and nothing run or written.
  No helper: it reads `list`, `directions`, `read todo` and `case list
  --pending` (the greet reads the same four), plus ONE `read context` whenever
  an open or unknown watch exists. A watch is a refresh target only through
  its own CURRENT `trail:` source, and a stored `drift …` outcome outlives a
  removed source, so the outcome never classifies a watch. Freshness entries
  come first: `unknown` refresh targets and refresh targets older than an
  hour go to the main list's Refresh action, items the refresh cannot verify go
  to `>q c<N>`, and `unknown` recovery items to "check the holder". Then the
  fixed tiers: crashed work (`>p`, stale-lock cleanup), triage (a bare `>t` by
  default; never an age, since harvest writes triage items with `checked_at`
  `never`), directions (`>d`; a direction with no record goes to
  `>d <direction>` first, and only one WITH a record that is unchecked since
  its last change goes to Refresh), situation text (`>w`), trails (`>tr` only on `drift STALE`;
  `next wave …` appears on every unfinished trail and no earlier wave is kept,
  so a wave is never called new). **Clean** (every read succeeded, where
  `read todo`'s exit 0 with empty output is a success, as on a first launch;
  no freshness entry; no tier entry) is the only state in which it goes on
  with `>p`. One more read, `aitask_priority.sh pending --summary`, gives an
  optional `>i` line with the three counts apart, also when the list holds no
  priority question yet. It is no tier, takes none of the five entries, and neither
  its counts nor its failure keep the list from being clean. A `case list` that could not read the corpus prints
  `CASES_UNREADABLE:<what>|<error>` and exits 1 (`scan_cases_checked`; a
  missing `cases/` is still `NO_CASES`), and that is a failed read. The
  greet's Recommended next line is the first entry of the same procedure,
  never the `>p` run.
- **Trails and picks** are reported and offered, never acted on: a stale trail
  is refreshed only by running `/aitask-trail --refresh` on the user's yes;
  `>p` follows the confirmed direction order (the first ranked direction with
  an eligible task) and then relates the result to
  `/aitask-backlog-roadmap --show`, never a ranking of its own; it never picks
  a task.
- **Recovery items** (see *Crash recovery items*) are read, never written: no
  `add` of a `recover:` ref (the writer refuses it), no `set-state` or
  `upsert-context` on one, and `recovery-apply` is not an agent verb. Their
  situation text is that of the **reserved direction** `crashed-agents`: no
  recovery context names a direction, so every `recover:` item belongs to it
  (it needs text while one is open or unknown, `>w crashed-agents` is accepted
  whenever `directions` lists it, which is what the TUI's `w` types on a
  recovery item, and the text is removed when none is left). `>p`
  first advises a resume order from the survey (the detector's four rank
  tiers), names `/aitask-pick <N>` and the cleanup commands
  (`ait lock --unlock <N>` for stale locks), and never reclaims, unlocks or
  picks. Its `>q` one-hour age rule does not apply to recovery items, whose
  `checked_at` is evidence age. It never suggests `git restore` / `git stash` /
  checkout on a tree whose survey `warning:` is not `none`, and it names
  overlaps between tasks.

## Code agents

The skill runs on every supported code agent. The template has no agent gate
(Test 1b of `tests/test_skill_render_aitask_sitrep.sh` pins byte-identical
renders), and the stubs live in `.agents/` and `.opencode/`. The `sitrep`
codeagent operation takes no arguments and composes:

| Agent | Launch |
|---|---|
| Claude Code | `claude --model <id> /aitask-sitrep` |
| Codex CLI | the `$aitask-sitrep` composer prompt |
| OpenCode | `opencode --model <id> --prompt /aitask-sitrep` |

The only agent-specific parts of a run are resolved by each agent's tool-mapping
file (`.agents/skills/codex_tool_mapping.md`,
`.opencode/skills/opencode_tool_mapping.md`), never by the template:

- the one confirmation of `>t` and `>d` goes through the `aitask_questions`
  server on Codex and through `ask` on OpenCode;
- the nested `/aitask-trail` (`>tr`, `>d`) and `/aitask-backlog-roadmap --show`
  (`>p`) calls follow the "Skill commands inside a skill" rule: read the
  target's stub and follow it with the arguments, then return to the calling
  step. The rule covers only nested calls whose caller continues; a handoff or
  restart keeps the caller's own control flow, and a command only named for
  the user is not run. `tests/test_sitrep_skill_contract.sh` pins the rule in
  both files.

`tests/test_codeagent.sh` Test 11d5 pins the three launches, and
`tests/test_codeagent_op_wiring.sh` checks the Claude Code and OpenCode arms
with every other skill operation. Default model: `defaults.sitrep` in
`codeagent_config.json`.

## Permissions

Every helper the skill calls is on the five code-agent allow-lists
(`aidocs/framework/aitasks_extension_points.md`, "Adding a new helper script"):
`aitask_sitrep_todo.sh`, `aitask_sitrep_harvest.sh`, `aitask_sitrep_refresh.sh`,
`aitask_sitrep.sh`, plus the trail readers `aitask_artifact.sh`,
`aitask_trail_gather.sh` and `aitask_trail.sh` (whose `--help` is the trail
line protocol), the picker's listing `aitask_ls.sh`, and `aitask_priority.sh`
with `aitask_plain_words.sh` for the priority questions. The skill
calls the refresh helper only for its two proposal reads, `snapshot` and
`recheck`, never as a refresh run. `tests/test_sitrep_skill_contract.sh` checks
that set, and that rule, against the rendered skill.

## Tests

| Test | Covers |
|---|---|
| `tests/test_sitrep_todo.sh`, `tests/test_sitrep_todo_format.py` | writer, format, recovery; directions (the record grammar, each verb, baselines, the membership stamp, the upgrade from formats 1 to 4 and the mixed-version guards); the `priority:` ref and `priority-apply` (Test 17d); Tests 18p and 18s of the `.sh`: the paired `direction-set --with-situation` (one write or none, with the old form pinned by a control) and the guarded `situation --expect-rev` (incl. the interleaving with another session's pair, and the unguarded control) |
| `tests/test_sitrep_harvest.sh`, `tests/test_sitrep_harvest.py` | harvest, receipts (incl. the link lines and the legacy lock-free short-circuit / backfill), the drop/purge gates, the self-harvest skip; cases 22 and 23 of the `.sh`: next-sibling records end to end and the `next-sibling` verb |
| `tests/test_sitrep_next_sibling.py`, `tests/test_task_siblings.py`, `tests/test_monitor_sibling_characterization.py` | next-sibling records: the evaluation rules, evidence, title fit, the git-order rule (incl. future-dated and diverged commits), the shared budget, attaching and renames, `related` ownership; the shared child scan and the picker-rule eligibility; the monitor's sibling values pinned byte for byte |
| `tests/test_frozen_sitrep.py`, `tests/test_frozen_sitrep_pass.py`, `tests/test_monitor_frozen_sitrep_badge.py`, `tests/test_monitor_client_frozen_sitrep.py`, `tests/test_monitor_status_server.py` (`FrozenSitrepTests`), `tests/test_monitor_status_server_live.py` (`FrozenBadgeTests`), `tests/test_agent_freeze.py` (`DropLegacyReceiptRealHarvestTests`) | the frozen-agent badge: receipt shapes vs `capture_harvested`, every state, the publish gate's races, the coalesced background pass and its pause, instance binding, an unknown state; reconnects that must not see an old verdict, the same-stores rule, the badge through a real status server; the real Drop of a certified legacy receipt under a held harvest mutex |
| `tests/test_sitrep_focus.py` | `ait sitrep focus` through the real CLI: resolution refusals, `show` shapes, chunked reads (reversible display, a finding inside a ~100 KB line read only through segment continuation), retain mapping and refusals, the bound harvest (a capture switched at the wrapper pause writes nothing, with a flagless pre-fix control; lease lost; timeout and SIGTERM/SIGHUP/SIGINT kill the whole group before the lease goes, with naive-runner and guard-only controls; coordinator SIGKILL stops later writes), completion, the capture kinds (empty without a receipt, unusable leftover receipts), gate parity with and without the ledger and marker, and the full `>a` sequence with an idempotent rerun |
| `tests/test_frozen_processing.py` | the processing status on real records, receipts and stores: each field, the unknown reasons and their recovery, drop eligibility against `capture_harvested`, attribution (two agents with matching banners, related items with and without passage evidence), a missing `todo.md`, the next-action order, renamed and retyped links, receipt recovery against the real harvest, writes during the derivation and during a scan, the cache |
| `tests/test_priority_pending.py` | priority questions through the real commands: eligibility per kind of evidence, the 10-per-pass queue, the order, each reason to go out of date with a control, the hand-over to another process, settling, refresh, and the skill texts' own commands. The frozen-agent case is in `tests/test_frozen_processing.py` |
| `tests/test_sitrep_corpus.sh`, `tests/test_sitrep_corpus.py`, `tests/test_sitrep_corpus_fixtures.py` | the confidence check (every reason, per-occurrence pairing, negatives), legacy receipts, case files and provenance, faults, the replay / export loop, committed fixtures |
| `tests/test_sitrep_crash.py`, `tests/test_sitrep_crash.sh` | the crash detector: the decision table per row (incl. the "unknown is not crashed" and other-host negative controls), the episode key, evidence extraction (phase, plan freshness, shared-tree attribution, overlaps), idempotence, the read-vs-dismiss race, end to end with real lock refs and real dead and live PIDs |
| `tests/test_sitrep_refresh.sh`, `tests/test_sitrep_refresh.py`, `tests/test_monitor_sitrep_refresh.py` | refresh and its place in the maintenance pass; Tests 15 (recovery items), 16 (fairness under a stalled check, with a delete-the-ledger negative control), 23 (a real refresh under a maintenance claim) and 24 (a surviving writer keeps both claims) of the `.sh` |
| `tests/test_maintenance_pass.py`, `tests/test_monitor_maintenance_driver.py`, `tests/test_monitor_maintenance_live.sh` | the maintenance pass: order, claims, deadlines, guards, root rotation, the status verb; who starts it (`job_runner`, the driver, replay); live with real monitors and the real status server — lone minimonitor, server ownership, takeover and handback, two tmux servers (run individually) |
| `tests/test_sitrep_direction.py`, Tests 17 to 22 of `tests/test_sitrep_refresh.sh` | direction freshness: the snapshot grammar, one case per reason, every combination of the verdict's evidence (incl. "unreadable is never current"), the one-fetch trail read under a handle repointed between reads, the unassigned count, the budget and the ledger rotation, the stamp race (incl. a `next` item that is not a member), and the proposal verbs with a recheck cut short |
| `tests/test_sitrep_window.py` | lookup matcher, spawn decisions, the CLI (mocks) |
| `tests/test_sitrep_window_live.sh` | the spawn against a private tmux server (cleanup hook stubbed) |
| `tests/test_sitrep_window_select_live.sh`, `tests/test_multi_session_primitives.sh` (Tier 1c) | the selecting spawn and its cold cross-session jump with real terminal clients: the client that asked moves, no other one — not a replacement on its freed pty, also in the gap just before the switch (case 8) — and the guarded jump itself (case 9: wrong pid, two terminals in two dispatch contexts, a destination killed or moved after the id read). `AIT_LIVE_TMUX_BIN=<tmux>` runs the whole file against another tmux, e.g. a 3.3a without the `#{L:}` client loop; the primitives tier pins the jump's argv and outcome grammar |
| `tests/test_sitrep_window_hook_live.sh` | the window under the REAL companion cleanup hook: the agent exits → its pane goes, the TUI and companion stay; `ait sitrep` respawns the agent above the TUI |
| `tests/test_sitrep_tui_app.py` | the TUI's read views over a fixture store built through the real writer: snapshots and last-good-parse, the What-to-do / How texts (incl. `test_recovery_guidance_per_category`), columns, pointers and the Markdown viewer, details, the Q&A screens, reload, header, click-selects |
| `tests/test_sitrep_tui_actions.py` | the actions (`r`, `x`, `R`, `A`, `p`, `b`, `P`) through the real writer: re-resolution against the current store, `STALE` handling, restore `--if-damaged`, the agent state; task metadata, the Created column, the `d` toggle and the label filter; `CrashDetectorStepTests` (the `r` crash step) and `RecoverPickTests` (`p` on recovery items) |
| `tests/test_sitrep_tui_requests.py` | the request keys, app side: `AGENT_REQUESTS` as the one table, availability, one in flight, re-checks, the ask dialog, the result panel; saved shortcuts against the moved defaults (`SavedShortcutTests`, real key presses) |
| `tests/test_sitrep_tui_frozen_review.py` | `v` on an item's details: where it shows, one source / the picker / Cancel, a source dropped while the picker covers the details, a valid choice during a gated resume scan, an item rewritten during readiness, a re-frozen record, a missing or busy agent, saved shortcuts on `v` (app, item details and frozen agent details scopes) |
| `tests/test_frozen_capture_bound_drop.py` | `drop --expect-instance --expect-digest` on real records: a match with the viewer closed; changed bytes, another freeze, a restored record and an unreadable one refused before the harvest with the lease given back; the grammar |
| `tests/test_sitrep_tui_frozen_tab.py` | the Frozen tab and an agent's details, by real key presses over a fake status source: the list, Find, selection across scans, the Next row and `v` / `t` / `r`, the suffix on labels and rows against the toast, targets that changed before the paste or the Enter, `k` with its dialog, fresh check, bound command and refusals, a late scan with an old rev; `FrozenWorkflowE2E` runs one agent from listed to ready to drop on real records and a real store |
| `tests/test_sitrep_request_delivery.py`, `tests/sitrep_request_fixtures.py` | delivery without tmux: the readiness table per `shadow_state`, the dispatch ack, the composer-payload proof over real captured composers of claude / codex / opencode, every result code |
| `tests/test_sitrep_request_delivery_live.sh` | delivery against a real tmux server and a scripted Claude-shaped agent: respawns, freezes, copy-mode and user typing interleaved between the phases |
| `tests/test_sitrep_tui_trails.py`, `tests/test_sitrep_tui_trails_actions.py` | trail membership (fail-closed `unknown`, partial scans), the trail picker, `z` and the details' trail rows |
| `tests/test_trail_membership.py` | the `membership` verb over the same derivation: one case per answer, `NO_TRAIL` only from a complete scan, a foreign ref never searched, the TUI re-exporting the same objects, the real wrapper over a fixture repository with two stored trails |
| `tests/test_board_focus.py`, `tests/test_board_focus_writer.py`, `tests/test_board_focus_mailbox_live.py` | `ait board --focus` and the board's pane mailbox (`launch_or_focus_board`) |
| `tests/test_trails_focus_writer.py`, `tests/test_trails_focus_mailbox_live.py` | `ait trails --trail --task` and the trails mailbox's task form |
| `tests/test_skill_render_aitask_sitrep.sh` | the skill's render, goldens, stubs |
| `tests/test_sitrep_skill_contract.sh` | the skill's documented commands against the real helpers; section f runs the `>d` example blocks end to end (snapshot, recheck, assign, set, rank, the `--clear` and rank-only edges, the paired write under a later rank refusal, the unverified `direction-assign` rev, the picker's listing, the bounds of the named `ait trails` command) |
| `tests/test_monitor_sitrep_harvest_close.py` | `h` / `S`: report parsing, the owned-group runner (timeout and cancel), target and sitrep-window guards, run identity, confirm callback, maintenance order, the count, the dialog, the real key presses, the switcher `S` |
| `tests/test_kill_agent_run_guarded.sh` | the guarded run kill against a private tmux server (respawned / frozen pane refused, always pane-only: the last agent's window and companion stay, a pane moved into another agent's window and a helper swapped for an unrelated agent leave that agent alive) |
| `tests/test_monitor_harvest_close_live.sh` | `h` end to end against a private tmux server: real gateway capture → real `harvest capture` → store items → guarded close of the pane only (window and companion stay), on both tmux routes; a failed harvest keeps the pane; `agent-sitrep` is never captured; a respawn after the harvest is refused. Opt-in: refuses inside tmux or with `-L ait` alive |
