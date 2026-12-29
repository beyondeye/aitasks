---
Task: t2584_sitrep_guided_frozen_agent_workflow.md
Base branch: main
Output branch: main
---

### Pre-phase (risk mitigations)

These steps are carried into the named child's plan, ahead of its main steps.

1. [characterize_focus_show] (t2584_1, before any edit to `sitrep_focus.py`)
   Add `ShowGoldenTests` to `tests/test_sitrep_focus.py`. Build real records
   for each `show` route and pin the exact stdout of `focus show` against the
   current code: capture present, empty and missing; HARVEST certified|linked,
   certified|unlinked, uncertified and receipt_unreadable; REVIEWED done, no,
   stale|digest and stale|instance; NOTED counted and unreadable; one LINK
   triage plus one LINK review. They must pass before the extraction and,
   unchanged, after it.
2. [frozen_scope_shortcut_tests] (t2584_2, before changing
   `DETAIL_ONLY_ACTIONS` / `_settle_detail_scope`) Extend `SavedShortcutTests`
   in `tests/test_sitrep_tui_frozen_review.py`:
   - first pin today's settlement of `v`: the app, shared and details scopes,
     the occupied fallback, and the `open_item: v` / `close: v` cases;
   - then add failing cases for the Frozen tab (main scope) and the new
     `sitrep_tui.frozen` scope: a saved `sitrep_tui.frozen` shortcut on `v`
     moves review or unbinds it with a notice naming `>a`, and it is never
     silently shadowed;
   - implement until both sets pass.

# t2584 — Guided workflow for one frozen agent (parent plan, split into 5 children)

## Context

Processing one frozen agent today means stitching together surfaces that each
show one fact: the monitor badge (drop eligibility only), `>a`'s chat-only
step 6 verdict, an item's `Frozen` line (only for *linked* agents), and drop
confirms that show nothing. `h` even says "safe to drop" while triage or a
review case is still open (`frozen_sitrep.describe`). An agent frozen mid-work
or not yet harvested is invisible in the sitrep TUI. A drop can be
**eligible** (the receipt certifies the capture) while its review, triage or
decisions are still outstanding, and nothing puts those side by side.

Outcome: in the sitrep TUI's new **Frozen** tab, the user can find any frozen
agent of this repository and see four **independent** statuses (harvest,
review, triage, outstanding decisions). They also see **drop eligibility** and
**processing finished** as two separate facts, and one recommended next
action. The action can be started from the agent's details, and the workflow
returns to the same agent after each step. The drop confirms show the same
split. The existing `>a` review path is reused unchanged. This task is the
first example of t2590's guided interaction model, so the status model and the
view are built to be reused by t2590.

### Decisions taken with the user (planning Q&A and plan review)

- **Finished** = everything needing attention from this frozen session was
  reviewed, decided and handed off to durable tracking. Created **task** items
  and deliberately established **watches** count as handled, whatever their
  later completion. Open questions, pending triage and actions still needing a
  decision stay **outstanding**. Ongoing tracked work is shown separately
  ("Tracked"), for visibility only. Finished also requires `REVIEWED:done` for
  the current instance and digest. A missing capture cannot satisfy that, so
  it never reads finished.
- **View**: a new **Frozen** tab, built as a self-contained guided workflow.
  Each row shows what still needs attention and the next action. Enter opens
  the agent's details, where the recommended action is started directly.
  Selection is preserved and the agent is reassessed after each operation. A
  future dashboard (t2590) can open it directly. Existing actions are reused
  and no new shortcut is introduced (`f`/`F` become Find/Clear on this tab;
  `v`/`t`/`r`/`x`/`a`/Enter are reused).
- **Unknowns**: shown per field. A field that cannot be read shows `?` with a
  plain-language reason and a recovery when one exists. The workflow never
  recommends an action whose prerequisites are unknown, and never shows
  *finished* when required evidence is missing. The vocabulary lives in lib so
  t2590 can reuse it.
- **Drop confirms** (and `h`): they open immediately with **Cancel focused**.
  A visible `Processing: checking…` line fills in asynchronously; a failure or
  timeout shows an explicit *unknown*, and the line is never silently omitted.
  One eligibility wording is used everywhere: "Drop: eligible", never "safe to
  drop". The guarded drop and the harvest stay unchanged, and the line stays
  advisory.
- **No new CLI** in this task (deferred until a consumer needs it; t2590 is
  told about the library API instead).
- The task itself asks for the split into child tasks.

Advisory context (not an instruction): the t2590 inbox note (from=t2590,
claimed, base `b5abe3ff`, dirty=yes). It is to be acknowledged after plan
approval.

## Architecture (shared by all children)

**One derivation, in lib, consumed everywhere** (`lib/` never imports a TUI):

```
sitrep_focus.snapshot()  ─┐  (existing gated one-snapshot read, unchanged)
sitrep_focus.show_status()┤  NEW: the data cmd_show prints (cmd_show prints from it)
sitrep_focus.record_matches() NEW: the exact-key union predicate resolve() uses
                          ▼
lib/frozen_processing.py  NEW: list this repo's frozen records → per-record
                          AgentStatus (4 statuses + drop + finished + next
                          action + unknown reasons); cache; one wording table
        ▲                                         ▲
 sitrep TUI Frozen tab + FrozenAgentScreen   drop surfaces (frozenagent k,
 (and the item Frozen line wording)          monitor/minimonitor k + h, F detail)
```

### Status model (`lib/frozen_processing.py`, child 1)

`AgentStatus` (frozen dataclass), one per record:

| Field | Values | Source |
|---|---|---|
| `record` | id, window, task, frozen_at, `instance` (focus token), `digest` | `show_status` |
| `capture` | `present` · `empty` · `missing` · `unknown(reason)` | `CAPTURE` kind |
| `harvest` | `certified_linked` · `certified_unlinked` · `unharvested` · `not_needed` (empty/missing: no receipt is written) · `unknown(reason)` | `HARVEST` |
| `review` | `not_started` · `partial(covered,total,noted,through)` · `done(at,items)` · `stale(why)` · `unavailable(capture_missing)` · `unknown(reason)` | `COVERAGE` + `NOTED` + `REVIEWED` (marker bound to the current instance + digest) |
| `triage` | the linked items `(link, cid, state)` (`LINK:triage` + `LINK:review`), summary `none` / `open` / `answered` / `unknown` | `BADGE` verdict links |
| `outstanding` | attributed **open** `question`/`action` items, excluding the linked ones already under `triage` | todo.md + attribution |
| `tracked` | attributed `task` items (any state) and `watch` items; shown, never blocking | todo.md + attribution |
| `drop` | `eligible` (certified, or no text: empty **or** missing) · `harvest_first` (the drop harvests first) · `unknown(reason)` | the gate's own predicate on the **same** snapshot bytes and receipt: capture kind `empty`/`missing` → eligible; else `agent_sessions.receipt_certifies(lines, snap.data)`, where `lines` is the receipt read with `frozen_sitrep.read_versioned` inside the guarded window (its version must equal the token collected before the derivation; see "Discipline"): true → `eligible`, false/absent → `harvest_first`, unreadable → unknown. A receipt with malformed link lines still certifies here, as it does at the gate. **Never `snap.valid`**, which is the stricter harvest-ownership check (the ordered base with `store=`) and stays only in the `harvest` field. |
| `finished` | `yes` · `no(reasons)` · `unknown(reasons)` | derived (below) |
| `next` | `NextAction(code, target, reason)` | derived (below) |

**Empty vs missing capture.** An **empty** capture (0 bytes) is reviewable:
`>a` does one eof read and then `complete`. Its review is `not_started` until
the marker is written, then `done`, as for a present capture. A **missing**
capture is drop-eligible (no text to lose), but no review can be recorded. Its
review is `unavailable(capture_missing)` and `finished` is
`unknown(capture_missing)`: "the capture is gone, so this agent's review
cannot be confirmed". It is never `yes`, so missing evidence never satisfies
the original requirement.

**Attribution** follows the `>a` step-6 candidate rule exactly: the `LINK`
items, the marker's `items=`, items whose context `related:` names one of
those, and items whose `origin` names the record's task (`task=t<N>`) or
its usable window (`agent=<window>`, same `[A-Za-z0-9._-]` / not-`sitrep` rule).
Which of them are confirmed is a separate question ("Current vs candidate").
A record with **neither** a task nor a usable window cannot be attributed, so
`finished` is `unknown(attribution_missing)`. An item that matches only by
task or window (possibly an earlier session of the same task) is a
*candidate*. Per "Current vs candidate" below, an open candidate makes
`finished` `unknown(unconfirmed_item:c<N>)` and is never a `decide` target,
so over-attribution can never yield `finished: yes`. This is documented.

**Current vs candidate.** Attributed items fall into two sets:

- **Confirmed current**: the receipt's `LINK` items; the current marker's
  `items=` (a marker bound to this instance and digest); and an item whose
  `related:` names one of those **and** that has independent evidence. A
  harvest-written item (`derived=script`, whatever its kind is now) is confirmed,
  and can confirm others, **only**
  by a receipt link, never by the marker (`focus complete --items` accepts any
  existing id) or by `related:`. Independent evidence means the item has at least one `capture:` pointer, all of which `focus locate`'s rule finds
  in **this** capture. `related:` alone proves nothing: the harvest relates
  each new wrap-up question to earlier runs with the same banner, so it can
  name another record's question (reproduced in t2584_1).
- **Candidates**: every other item found by the marker, by a `related:` that
  names any linked **or marker** item (even one that cannot confirm it), `task=` or
  `agent=<window>`, which may belong to another session.

`decide c<N>` (the guided dismissal) is recommended **only** for a confirmed
current item. An open `question`/`action` candidate is not offered for
guided dismissal. It makes `finished` `unknown(unconfirmed_item:c<N>)` ("c<N>
may belong to this agent, but nothing ties it to this freeze; check it before
calling this agent finished"), through the existing unknown-reason
mechanism, and is listed with its id. Other independently supported actions
(review, triage of linked items, refresh) are still recommended in their
normal order. No persisted ownership, no new attribution subsystem, no new
command and no disambiguation screen.

**Decided** means an item's state is `done` or `dismissed`. A dismissal with
a reason is the supported way to record a resolved decision (see the decision
loop); `unknown` is never decided.

**finished = yes** only when all of these hold: `harvest ∈ {certified_*,
not_needed}`, `review = done` (current instance + digest), every triage link
is decided, `outstanding` is empty, no open unconfirmed candidate remains,
attribution is possible, and no input is unknown. A missing capture gives `unknown(capture_missing)`; any other unknown
input the rule needs gives `unknown(<reason>)`.

**Next action** — the first rule that applies, never one whose prerequisite is unknown:

1. record unsettled (in flight / leased) → `wait` ("a restore, drop or harvest
   holds this agent; it is re-checked when it ends")
2. a needed input is unknown → the reason's recovery (`refresh` = `r`, or
   `none` with the plain reason, e.g. unreadable findings → "left as they are;
   `>a` will stop")
3. review `not_started` / `partial` / `stale` → `review_start` / `review_resume`
   / `review_again` (`v` → `>a <id>`; `>a` harvests first, so it also covers
   `unharvested`)
4. harvest `unharvested` with the review done (receipt gone) → `harvest` (`r`)
5. a triage link in state `open` that the harvest wrote and that is still titled
   and typed as a wrap-up question or review case → `triage c<N>` (`t` → `>t c<N>`); then any other
   undecided link (state `unknown`, or renamed / retyped) → `inspect c<N>`
6. an outstanding **confirmed current** item in state `open` → `decide c<N>`
   (see the decision loop); then one in state `unknown` → `inspect c<N>`. An open unconfirmed candidate is never a `decide` target:
   it only makes `finished` unknown and is listed.
7. review `unavailable` with nothing outstanding → `none`: "Drop is eligible
   (no text to lose); the review cannot be confirmed because the capture is
   gone". No action is offered.
8. finished → `drop_ready`. This is advisory and names the drop routes (`h` in
   the monitor/minimonitor, `k` in `ait frozenagent`); nothing here drops.

`UNKNOWN_TEXT` / `RECOVERY` map each reason code (`in_flight`,
`changed_during_read`, `registry_unreadable`, `receipt_unreadable`,
`receipt_malformed`, `receipt_links_damaged` (malformed links under a current
`links=1` line: Refresh may skip that receipt, so no recovery is offered and the
text names the forced harvest), `receipt_store`, `foreign_store`,
`store_unreadable`, `store_damaged` (todo.md missing from an established store;
never "no items"), `item_missing`, `findings_unreadable`,
`marker_unreadable`, `capture_unreadable`, `record_gone`, `sitrep_agent`,
`foreign`, `unconfirmed_item`, `root_unresolved`, `attribution_missing`,
`capture_missing`, `instance_changed`, `timeout`, `error`) to one plain
sentence and an optional recovery code. `ELIGIBILITY_TEXT` holds the one drop
wording, e.g. "Drop: eligible — the harvest covers this capture (this does not
mean the agent is processed)". Every surface uses these tables.

**Discipline**: every status comes from ONE `sitrep_focus.snapshot()`, which
re-checks the registry, capture and receipt at their versions, and todo.md
only when an item is linked. The side files and the attribution read of
todo.md for an unlinked agent are read *after* it. So the **whole derivation**
is wrapped in one before/after version check, with no change to the focus
snapshot API, no shared parser and no new retry loop:

- before: collect the cache-key tokens (`frozen_sitrep.record_version` of the
  registry record, plus `frozen_sitrep.stat_version` of the capture, the
  receipt, todo.md, which is **always** included even when unlinked, and
  `.reviewing` / `.findings` / `.reviewed`);
- derive;
- after: collect the same tokens again. A mismatch gives an **uncached**
  `unknown(changed_during_read)`, and the existing 5 s rescan retries.
Its `instance` binds the review marker and the verdict to the current freeze,
so a verdict from an earlier freeze of the same record is never shown. The
cache (`FrozenProcessingTracker`) is keyed on `record_version` plus the stat
tokens of the capture, the receipt, todo.md and the `.reviewing` / `.findings`
/ `.reviewed` side files ([[cache keys cover every consumed input]]), and an
`unknown` is never cached. Unsettled records are listed, never skipped. The
sitrep agent's own record is excluded, as in harvest. `canonical_root` (which
runs Git) is memoised per distinct `rec.root` within one scan.

### The decision loop (how each outstanding thing is completed and how the user gets back)

All of it uses existing, user-confirmed operations. `FrozenAgentScreen`
stays on the stack under anything it opens, so the return always lands on the
same agent, and its `on_screen_resume` rescans and re-derives the next action.

| Next action | Started by | Completion (existing, confirmed) | Return / reassess |
|---|---|---|---|
| `review_*` | `v` or Enter on the Next row | the agent runs `>a <id>`; its step 5 approval writes the items, then `complete` writes the marker | the screen stays; a 5 s rescan shows COVERAGE/NOTED moving, then `done` |
| `triage c<N>` (linked triage question or review case) | `t` or Enter on the Next row | the agent's `>t c<N>` asks the user's approval, then closes the item | the screen stays; the rescan shows the link decided |
| `decide c<N>`: an open **question** | Enter on the Next row → the existing item details, whose How text (extended in t2584_2) names both the optional ask (`a`, `>q c<N>`) and recording the decision with `x` | `x` Dismiss with a reason (e.g. "answered: …"): rev-guarded, `STALE:` re-asks, a reason is required | success → the existing `_close_details_of` closes the item details, revealing the agent screen; rescan |
| `decide c<N>`: an open **action** | Enter → item details (its "What to do"/"How" text) | do the work, then `x` Dismiss with a reason (e.g. "done: …") | as above |
| `inspect c<N>`: a link or confirmed item in state `unknown`, or an open link that Triage does not accept | Enter → item details (which offer ask and dismiss for this state, never `>t`) | check its sources or ask the agent, then `x` Dismiss with a reason | as above |
| `harvest` / `refresh` | `r` | the existing harvest + refresh | the scan reruns when it finishes |
| any | Cancel / Escape | nothing is written | back on the agent screen; rescan; the item is still outstanding |

**Every Next-row action and its direct key run through one guarded callback
per action** (Enter on row 0 and the key call the same method):

- `r`: `action_harvest_refresh`'s screen guard is extended to admit
  `FrozenAgentScreen` **specifically**; no other screen gains permission.
- `t`: the screen carries the explicit target cid from its last status. The
  callback re-resolves that item against the current store (gone / rev moved /
  `_item_action_ok("request_triage", item)` false → a toast plus a rescan,
  nothing sent), then calls the existing `_send_request(req, item, "")` with a
  `precheck` / `enter_check` that re-reads the store (`model.load_snapshot`:
  the item's rev and kind are unchanged) and the frozen status (the record is
  still frozen at the shown instance, and c<N> is still one of its confirmed
  current items), modelled on `_frozen_review_precheck`. `_start_request`'s
  screen guard admits `FrozenAgentScreen` for exactly `request_triage` and
  `request_frozen_review`.
- `v`: the same pattern, with the planned instance check.

The target is never resolved from the underlying list, and there is no generic
dispatcher. Stale and unavailable targets refuse visibly (a toast and a
rescan), never silently.

A **submitted** request proves only submission: the toast says "sent —
re-checking", and only rescanned evidence changes a status. The two-pane flow
needs no manual `>n`: the agent screen polls while shown.

---

## Children

Each child is independently verifiable. Each child plan carries a
`## Files to change` section (`aidocs/framework/file_claims.md`). Before
editing any file that another session has uncommitted edits in, check it with
`git status --short <file>`. If the edits are not yours, wait for them to
land, then rebase onto them ([[shared-file gate before EDIT]]).

### t2584_1 — Status core: `frozen_processing` + focus extraction

**Files**
- `.aitask-scripts/lib/sitrep_focus.py`:
  - add a frozen `ShowStatus` dataclass and `show_status(snap) -> ShowStatus`
    (the record fields, instance, capture kind/bytes/lines, harvest, badge
    state/reason, links, coverage, NOTED, REVIEWED), and make `cmd_show` print
    from it, **byte-identically**;
  - extract `record_matches(rec, arg) -> bool` from `resolve()` (the id /
    window / `_task_matches` union), so `resolve()` and the TUI search use one
    predicate.

  **Gate:** the file has uncommitted t2544 edits (`complete` under the lock).
  Start only after they land. Nothing in the review path changes.
- NEW `.aitask-scripts/lib/frozen_processing.py` (stdlib + lib only):
  `list_records(root)`, `status(record_id, root, store_dir)`,
  `status_for(rec)` (which resolves the record's own root, for the fleet),
  `FrozenProcessingTracker.scan(root) -> {id: AgentStatus}` (never raises),
  `matches(status, query)` (wraps `record_matches`), `row_text`,
  `drop_confirm_lines(status)` (≤3 plain lines), `UNKNOWN_TEXT`, `RECOVERY`,
  `ELIGIBILITY_TEXT` and `NEXT_LABELS`. The module docstring is the contract,
  in `sitrep_focus` style.
- `aidocs/framework/sitrep.md`: a new section "Processing status of a frozen
  agent" (model, empty vs missing, attribution, finished rule, next-action
  order, the decision loop, unknown vocabulary), plus a pointer from "Focused
  review".
- Tests: NEW `tests/test_frozen_processing.py`. It uses real writer-built
  stores (`base.build_fixture` style), a scratch sessions file and real
  `harvest record` receipts (pattern: `tests/test_sitrep_focus.py`). Cases:
  - every field value and every unknown reason;
  - an unsettled record listed as `wait`;
  - a re-freeze changes the instance and hides the old marker;
  - **missing capture** → drop eligible, review unavailable, finished
    `unknown(capture_missing)` and never `yes`, even with nothing outstanding;
  - **empty capture** → review `not_started` until a real eof read plus
    `complete`, then finished `yes`;
  - finished is never `yes` with an unknown input or missing attribution;
  - a task item and a watch count as handled; an open action counts as
    outstanding; a dismissed item counts as decided;
  - the next-action order;
  - a cache hit equals a fresh derivation, and a side-file change invalidates
    the cache;
  - **version guard**, using a pause seam between the snapshot and the
    after-check: an attributed question written to todo.md for an **unlinked**
    agent mid-derivation, and a `.reviewed` marker written mid-derivation,
    each give an uncached `unknown(changed_during_read)` (never `finished:
    yes`), and the next scan then derives the new state;
  - **decision guard**: an older session's open question that matches only
    the reused task or window, together with a confirmed current item
    (`LINK` / marker item / `related:` with its own evidence) → `decide` targets only the current
    one; the candidate is listed, `finished` is `unknown(unconfirmed_item:…)`,
    and review/triage advice is unchanged;
  - **drop rule**: a reordered receipt and a receipt with no `store=` line
    (both certifying by `receipt_certifies`) → drop `eligible` while harvest
    reads uncertified; malformed link lines that still certify → `eligible`;
    plus the empty and missing captures.

  `tests/test_sitrep_focus.py`: `show` output is unchanged (the golden
  pre-phase).

### t2584_2 — Sitrep TUI: Frozen tab + agent details + decision loop (G1–G4)

Depends on t2584_1 and on **t2583** (header layout: compose/CSS) having landed.

- `sitrep_tui/sitrep_tui_model.py`: `FROZEN_KIND`; a new `ListTab("frozen",
  "Frozen", …, kind=FROZEN_KIND)` after Directions. The count is the number of
  this repository's frozen records from a cheap registry read on the
  agent-poll tick. The flag `!` is set from the last scan while any agent is
  not finished or unknown.
- NEW `sitrep_tui/sitrep_tui_frozen.py` (model, no Textual, like
  `sitrep_tui_directions.py`): two-line rows built from
  `frozen_processing.row_text`. Line 1: agent (window or id), task, frozen
  time, `Drop: eligible | harvest first | ?`, `Finished: yes | no | ?`. Line 2:
  `Needs: …` and `Next: <label> (<effective key>)`, with `?` and the plain
  reason for unknowns.
- `sitrep_tui_app.py`:
  - on the Frozen tab, reuse `#st-list` the way the Directions tab does (rows
    `frz:<id>`, never `c…`); the situation pane and `d` hidden; `f` opens
    **Find agent** (an Input dialog in `sitrep_tui_actions.py`, filtering with
    `frozen_processing.matches`) and `F` clears it, with labels via
    `_set_binding_label`; Enter opens the details;
  - NEW `FrozenAgentScreen(record_id)`, scope `sitrep_tui.frozen` (register it
    in `lib/shortcut_scopes.py`). It shows each status on its own line, then
    **Drop eligibility** and **Processing** side by side with their reasons,
    then a list: row 0 `▶ Next: <label> — <reason>` (Enter runs it, per the
    decision loop), then the linked, outstanding and tracked items (Enter opens
    the item's existing details, pushed on top);
  - a public entry point for t2590: `SitrepTuiApp.show_frozen_agent(record_id
    =None, open_details=False)` and a constructor `initial_tab=`.
- `sitrep_tui_actions.py`:
  - a scan worker (`sitrep-frozen-status` group, one scan at a time plus a
    dirty rerun), active only while the tab or a `FrozenAgentScreen` is shown.
    It rescans every 5 s, on resume (including the return from item details),
    after a request result and after `r` finishes. Results count only from a
    scan started after the activation (the `Frozen`-line freshness rule).
    Selection is kept by record id, else the nearest row, and inside the
    details by row key;
  - Next-row dispatch and the direct keys share one guarded callback per
    action, as specified under "Every Next-row action…" in the decision loop:
    the narrow `action_harvest_refresh` guard for `r`; the explicit-target
    `t`, through `_send_request` with `_item_action_ok` and fresh rev/source
    prechecks; `v` with the instance check; `decide` → push the item's
    details;
  - `_close_details_of` after a successful `x` must reveal the
    `FrozenAgentScreen` underneath (verify the screen stack; never pop past
    it).
- `sitrep_tui/sitrep_tui_model.py` `NEXT_STEPS["decide"]` How text: keep the
  optional ask (`{k_ask}`, `>q {cid} …`) and add how to record the outcome
  once decided: "when it is decided, press  {k_dismiss}  and give the decision
  as the reason" (the `do` text already names `{k_dismiss}`). The placeholder
  resolves to the **effective** key. No new command, state or screen. Test: the
  rendered How in the item details names the remapped keys under saved
  `dismiss_item` / `request_ask` overrides.
- `request_frozen_review` stops being details-only: update `FROZEN_REQUESTS`,
  `check_action` (`_MAIN_ACTIONS` on the Frozen tab), `DETAIL_ONLY_ACTIONS` and
  `_settle_detail_scope` so that saved shortcuts settle against the new
  `sitrep_tui.frozen` scope too (pre-phase `frozen_scope_shortcut_tests`). The
  existing item-details `v` keeps working.
- `aidocs/framework/sitrep.md` "The sitrep TUI" (Views, Actions, the `v` row
  of the requests table, the scope list, the decision loop).
- Tests: NEW `tests/test_sitrep_tui_frozen_tab.py` (`run_test`, a fake status
  scan seam injected like `frozen_scan`, plus real-store cases). Component
  cases:
  - rows for unharvested, unlinked, in-flight, missing-capture and finished
    agents;
  - Find by id, window and task, including ambiguous results;
  - Enter → details; the Next row **and** the real bindings (pressed keys, not
    method calls) run `v`, `t`, `r` and `decide` through fake delivery; for `t`
    and `v`, a stale target (rev moved, item gone, record re-frozen, c<N> no
    longer linked) and an unavailable one (agent not running, a request in
    flight) each refuse visibly with nothing sent; `r` from the agent screen
    starts the harvest;
  - the selection is kept across rescans and reloads; no scan while hidden; a
    late result after the screen closed is dropped.

  Plus saved-shortcut cases in `tests/test_sitrep_tui_frozen_review.py`.
- **End-to-end scenario test** (`FrozenWorkflowE2E`). It uses a real store,
  real frozen records in a scratch sessions file, the real `sitrep_focus` side
  files, and a fake delivery whose `>a` handler runs the real focus verbs:
  1. the Frozen tab lists an **unlinked** agent (not visible as an item's
     Frozen line); select it;
  2. Next = Start review → `v`; the fake reads half the capture and notes it,
     then "interrupts"; the rescan shows `partial` and Next = Resume review on
     the same selected record;
  3. `v` again; the fake reads the rest, writes one open question item
     attributed to the agent and runs `complete`; the rescan shows review
     `done`, Next = Decide c<N>;
  4. Enter → item details → `x` → Cancel → nothing written; Escape → back on
     the agent; still outstanding;
  5. Enter → `x` → reason → confirm → the real writer dismisses it; the item
     details close onto the same agent; the rescan shows Finished: yes and
     Next = drop_ready;
  6. at no point is `n`/`>n` sent, and the selected record never changes.

### t2584_3 — Drop surfaces and one eligibility wording (G5)

Depends on t2584_1. Coordinate with **t2352** (moves the badge pipeline in
`monitor_shared.py`) by sending it an `ait note`: this line is a separate
one-shot read at dialog open and does not use the badge pipeline.

- **Shared presentation**: the dialog opens at once with Cancel focused and
  the text `Processing: checking…`. A worker runs
  `asyncio.to_thread(frozen_processing.status…)` under
  `PROCESSING_LINE_TIMEOUT` (5 s) and fills in `drop_confirm_lines`:
  eligibility in `ELIGIBILITY_TEXT`; then finished, or what is outstanding;
  then the next action. A timeout or error shows `Processing: unknown — <plain
  reason>`.
  **Publication check**, on the event loop when the result is delivered: one
  small synchronous registry read (`agent_sessions.load_safe().by_id`). The
  current record's instance token must equal **both** the token read when the
  dialog opened and the returned status's instance, **and** the record must
  be `frozen_sitrep.settled(current)` (frozen, no `op_nonce`). The token
  survives `restore_begin` and `lease_take`, so settledness is checked on its
  own. A token mismatch reads "changed since this dialog opened" (unknown);
  an unsettled record reads the in-flight text (`UNKNOWN_TEXT["in_flight"]`). A result that arrives after the
  dialog is dismissed is dropped. A freeze after this check can still happen,
  but the line is advisory and the drop path is instance-bound itself. The buttons, the harvest and the guarded drop never depend on the
  line.
- `frozenagent/frozenagent_app.py` `action_drop` / local `ConfirmDialog`: an
  optional pending-line slot and an initial focus on Cancel. Import
  `frozen_processing` **lazily** inside the worker, so the stand-in's start
  stays fast; a test asserts the module is not imported at startup.
- `monitor/monitor_shared.py` `FreezeConfirmDialog`: an optional `status_slot`
  and `focus_cancel` (drop only; freeze is unchanged). The `_confirm_drop_frozen`
  sites in `monitor/monitor_app.py` and `monitor/minimonitor_app.py` show the
  badge beside the processing line. The line wraps inside the 40-column
  minimonitor's scrolling body.
- `monitor/sitrep_close.py` (`h`): **remove** the pre-open
  `await asyncio.wait_for(describe_record…)` and the `Sitrep:` line. The
  harvest still runs first and the dialog still opens with its report, now at
  once, and the successful frozen path gets the async presentation instead.
  The single source removes the contradictory advice.
- `lib/frozen_sitrep.py`: retire `describe` / `describe_record` (`h` was the
  only consumer) and reword `describe_source` (the item details' `Frozen`
  line) to `ELIGIBILITY_TEXT`, with no "safe to drop" left in the code; the
  badge texts (`drop ok, …`) stay. Gate on that file's uncommitted edits.
- `monitor/frozen_fleet_dialog.py` `FrozenDetailModal`: a separate
  `status_loader` (the record id plus the census root, independent of
  `body_loader`) and its own worker, so a **taskless** agent and an agent with
  a missing task file still get the `Processing` field. An unknown root reads
  `unknown(root_unresolved)`. The rows stay unchanged, to avoid hashing every
  capture per census.
- `aidocs/framework/sitrep.md` "The monitor surface" (`k` / `h` / `F`, the
  wording rule).
- Tests: extend `tests/test_frozenagent_app.py`,
  `tests/test_monitor_sitrep_harvest_close.py` (replace the `describe` /
  "safe to drop" cases), `tests/test_frozen_sitrep.py`,
  `tests/test_frozen_fleet_dialog.py`, and a monitor drop-confirm test. Cover:
  - pending → filled; timeout → unknown; error → unknown; instance moved →
    unknown; a result after dismissal;
  - Cancel focused; the Drop button behaves the same with and without the
    line;
  - `h` opens without waiting with a **slow** status read, and the combined
    visible messages never say "safe to drop" beside an open triage;
  - in the fleet, a taskless agent and an agent with a missing task file both
    get the field.

### t2584_4 — User docs (G6)

Depends on t2584_2 and t2584_3.

- `website/content/docs/tuis/sitrep/how-to.md`: a new "Process a Frozen Agent
  End to End" section. It covers finding the agent on the Frozen tab, the four
  statuses, that drop eligible ≠ finished, following Next (review → triage →
  decide with `x` and a reason → drop from the monitor or viewer), what `?`
  means, and the empty vs missing capture.
- `website/content/docs/tuis/sitrep/reference.md`: the Frozen tab, the agent
  details, the status, next-action and decision tables, and
  `f`/`F`/`v`/`t`/`r`/`x` on the tab. Replace "To review an agent that has no
  such item … type `>a`" with the Frozen tab route.
- `website/content/docs/workflows/sitrep.md`: the `h` Sitrep-line paragraph is
  reworded (no "safe to drop"; the processing line).
- `website/content/docs/tuis/frozenagent/{how-to,reference}.md`: the drop
  confirm's processing line, plus cross-links to the sitrep how-to. The
  monitor and minimonitor reference pages get the `k` line. Note that these
  files have uncommitted edits by another session, so gate before editing.
- Run `cd website && python3 check_links.py --build` (mandatory) and offer
  `check_link_relevance.py`. Follow `aidocs/framework/documentation_conventions.md`
  and the doc guide (current-state only, `{{< relref >}}` links).

### t2584_5 — Manual verification: live two-pane walkthrough (mandatory)

Created at the child checkpoint with
`./.aitask-scripts/aitask_create_manual_verification.sh --parent 2584 --name
manual_verification_sitrep_guided_frozen_agent_workflow --verifies
2584_1,2584_2,2584_3,2584_4 --items <checklist file>`. The checklist:
- the E2E scenario of t2584_2, live in `ait sitrep` (real agent pane, a real
  frozen agent of this repository), with `>a` interrupted by `Esc` and resumed;
- a triage `c<N>` answered via `t`;
- the agent returns to Finished without any `>n`;
- each drop confirm (`ait frozenagent` `k`, monitor `k`, minimonitor `k` at 40
  columns, `h`, `F` → detail on a taskless agent) shows `checking…` then the
  line and no "safe to drop". The drop confirms have Cancel focused; the `F`
  detail is a read-only view that closes with Enter / q / Escape;
- a missing-capture agent never reads finished.

## Step 9 (Post-Implementation)

Each child follows the shared workflow's Step 9: review, a commit per child
(`feature: … (t2584_<n>)`), and archival of the child task and plan. Once all
children are archived, the parent archives automatically. Before archiving,
send notes: to t2590 with the reusable entry points (the `frozen_processing`
API and vocabulary tables, `show_frozen_agent`, the decision loop; the
deferred CLI); to t2352 about the drop line.

### Post-phase (risk mitigations)

1. [drop_line_order_tests] (t2584_3, after the dialogs are wired) Drive each
   dialog's worker with a controllable fake `status` (an asyncio Event gate).
   Each ordering must be observed (no vacuous pass: assert the fake was
   called). Each dialog is tested with its **real** controls.
   - **Drop confirms** (the frozenagent `ConfirmDialog`, the monitor and
     minimonitor `FreezeConfirmDialog` drop):
     - result before Drop → the line is filled;
     - Drop while pending → the drop runs unchanged and the late result is
       dropped;
     - Cancel or Escape while pending → the late result is dropped and nothing
       raises;
     - Cancel holds the focus in every state.
   - **`HarvestResultDialog`**: it opens at once with a slow fake; the confirm
     and Close behave as today, with and without a filled line; dismissal while
     pending drops the late result.
   - **`FrozenDetailModal`** (read-only; Enter / q / Escape close it): close
     while the status worker is pending → no raise and no late update; the
     body worker and the status worker complete in either order; a taskless
     record still gets the field.
   - **All four**:
     - the instance moved before the result → "changed since this dialog
       opened";
     - **late publication**: the fake finishes deriving freeze A and is held;
       the test re-freezes the record (instance B), then releases A to the UI
       → the publication check shows "changed since this dialog opened",
       never A's verdict;
     - **operation began after the worker finished**: a completed positive
       result is held; the test runs `lease_take` (and, in a second case,
       `restore_begin`) on the same record, so the instance token is
       unchanged, then releases the result → in-flight / unknown, never the
       positive verdict; the guarded drop path is unchanged;
     - a timeout and an exception → an explicit unknown.

## Verification (overall)

- `bash tests/run_all_python_tests.sh --test-dir tests` (verdict on the last
  line); `bash tests/test_no_lib_to_tui_import.sh`;
  `bash tests/test_sitrep_skill_contract.sh` (focus show unchanged).
- `grep -rn 'safe to drop' .aitask-scripts website/content` should be empty,
  apart from the minimonitor code comment.
- The automated E2E (t2584_2) and the manual walkthrough (t2584_5).

## Risk

### Code-health risk: medium
- Extracting `show_status` from `cmd_show` touches the CLI that the `>a` skill and its contract test parse; any output drift breaks the review · severity: low (residual — addressed by inline pre-phase characterize_focus_show) · → mitigation: inline pre-phase characterize_focus_show
- `request_frozen_review` leaves `DETAIL_ONLY_ACTIONS`; the saved-shortcut settling (`_settle_displaced_defaults` / `_settle_detail_scope`) could silently shadow or unbind `v` in the new scope · severity: low (residual — addressed by inline pre-phase frozen_scope_shortcut_tests) · → mitigation: inline pre-phase frozen_scope_shortcut_tests
- Concurrent sessions hold uncommitted edits in `sitrep_focus.py` (t2544), `frozen_sitrep.py`, the TUI compose (t2583), `monitor_shared.py` (t2352) and the frozenagent/monitor docs; editing blindly would mix changes · severity: medium · → mitigation: none (per-child shared-file gate, built into each child)
- The scan hashes every frozen capture (median about 200 KiB, up to about 1.3 MB); without the cache it would cost noticeable CPU every 5 s · severity: low · → mitigation: none (stat-keyed cache, scan only while shown)
- Removing the `h` dialog's pre-open `describe_record` changes a tested path (`test_monitor_sitrep_harvest_close.py`) · severity: low · → mitigation: none (tests replaced in the same child)

### Goal-achievement risk: medium
- Follow-up attribution is inferred (origin task/agent, `related:`), so "finished" could be wrong; a record with no task and no usable window cannot be attributed at all · severity: low (residual — decide only for confirmed current items; task/window-only candidates make finished unknown; missing attribution → unknown; fixture tests in t2584_1) · → mitigation: none (designed in)
- The async drop line could show a verdict for another freeze, or arrive after the dialog closed or after Drop was pressed · severity: low (residual — addressed by inline post-phase drop_line_order_tests) · → mitigation: inline post-phase drop_line_order_tests
- Recording a resolved decision reuses Dismiss (state `dismissed` with a reason), so "resolved" and "not needed" differ only in the reason text · severity: low · → mitigation: none (shown in the outcome; a distinct verb is t2590's to decide, named in the note)
- Reads outside the focus snapshot (side files, todo.md for an unlinked agent) could combine two moments into a false "finished" · severity: low (residual — whole-derivation before/after version check → uncached unknown) · → mitigation: none (designed in, tested in t2584_1)
- Guided actions on the new screen could silently do nothing, or act on a stale target, because the existing guards do not know `FrozenAgentScreen` · severity: low (residual — narrow guard extensions + explicit-target prechecks, real-binding tests in t2584_2) · → mitigation: none (designed in)

### Planned mitigations
- timing: pre-phase | name: characterize_focus_show | type: test | priority: medium-high | effort: low | inline_risk: low | added_complexity: low | addresses: Code-health — cmd_show extraction output drift | desc: golden-pin every `focus show` route before extracting show_status (t2584_1)
- timing: pre-phase | name: frozen_scope_shortcut_tests | type: test | priority: medium-high | effort: low | inline_risk: low | added_complexity: low | addresses: Code-health — `v` saved-shortcut settling in new scopes | desc: pin today's `v` settlement, then add Frozen tab / sitrep_tui.frozen scope cases (t2584_2)
- timing: post-phase | name: drop_line_order_tests | type: test | priority: medium-high | effort: low | inline_risk: low | added_complexity: low | addresses: Goal-achievement — async drop line wrong instance / late result | desc: walk every completion order of the async processing line in each drop dialog (t2584_3)
