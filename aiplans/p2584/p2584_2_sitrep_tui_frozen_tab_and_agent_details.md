---
Task: t2584_2_sitrep_tui_frozen_tab_and_agent_details.md
Parent Task: aitasks/t2584_sitrep_guided_frozen_agent_workflow.md
Sibling Tasks: aitasks/t2584/t2584_3_frozen_drop_surfaces_processing_line.md, aitasks/t2584/t2584_4_frozen_agent_workflow_user_docs.md, aitasks/t2584/t2584_5_manual_verification_sitrep_guided_frozen_agent_workflow.md
Archived Sibling Plans: aiplans/archived/p2584/p2584_1_frozen_processing_status_core.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_6 @ 2026-12-23 13:47
---

# t2584_2 — Sitrep TUI: Frozen tab, agent details, decision loop

## Context

In the sitrep TUI a frozen agent is visible only through an item linked to it,
so an agent that is unharvested, unlinked or frozen mid-work cannot be found
there, and `>a` must be typed by hand. t2584_1 landed the status derivation
(`lib/frozen_processing.py`, "fp" below). This child adds the view: a **Frozen**
tab listing every frozen agent of the repository, a details screen with the
independent statuses, "Drop" and "Processing" as two separate facts, and one
startable next action. After each step the user is back on the same agent with
a fresh assessment. The design is in the parent plan
(`aiplans/p2584_sitrep_guided_frozen_agent_workflow.md`, "The decision loop",
"t2584_2"). Nothing here drops, restores or re-picks an agent.

## Files to change

- `.aitask-scripts/sitrep_tui/sitrep_tui_model.py`
- `.aitask-scripts/sitrep_tui/sitrep_tui_frozen.py` (new)
- `.aitask-scripts/sitrep_tui/sitrep_tui_app.py`
- `.aitask-scripts/sitrep_tui/sitrep_tui_actions.py`
- `.aitask-scripts/sitrep_tui/sitrep_tui_requests.py`
- `.aitask-scripts/lib/shortcut_scopes.py`
- `.aitask-scripts/lib/frozen_processing.py`
- `aidocs/framework/sitrep.md`
- `tests/test_sitrep_tui_frozen_tab.py` (new)
- `tests/test_sitrep_tui_frozen_review.py`
- `tests/test_sitrep_tui_app.py`
- `tests/test_frozen_processing.py`

## Verified against the current code (2026-12-22)

t2583 and t2584_1 are archived, and none of the files above has uncommitted
edits; re-check with `git status --short` just before the first edit. Another
session has uncommitted edits in `lib/frozen_sitrep.py` and `monitor/*`; this
task only reads those modules. Findings that change the old plan:

- **A seventh tab breaks pinned strip tests.** `test_sitrep_tui_app.py` pins six
  tabs, "Directions is last" and the 30-column layouts. Seven tabs need
  7×3 + 6 = 27 cells, so they still fit in 30, but two flagged tabs (`D`, `F`)
  may both be capped to `D+!`. Update those expectations; `strip_segments`
  itself does not change.
- **`fp.list_records` is not cheap enough for the 3 s agent tick**: it runs Git
  once per distinct repository. The count is therefore cached on the registry
  file's `stat_version` and re-listed only when that changes, off the event
  loop. It has its own timer, because the agent poll does not run outside tmux.
- **`_frozen_verify` is item-based** (`verify_source` takes an item number), so
  it cannot prove an agent that has no item. The new prechecks use a fresh
  `fp.status`.
- **`AgentStatus` has no item revs**, and reading them from the TUI's store when
  a result is applied could pick up a newer rev than the scan saw. The status
  itself must carry them (step 1).
- **`_item_action_ok("request_triage")` is wider than the real triage**
  (reproduced): `model.classify` returns `review` for an agent-written question
  with the review title, while `fp._triageable` and `sitrep_cli.is_triage`
  refuse it. Inspect opens the item's details, whose How text and `t` key come
  from that same `classify`, so the gap is closed there (step 1). With the
  tighter rule applied in memory, the existing guidance, tab, binding and
  frozen-line tests (29) pass unchanged. Frozen triage uses the fp rule only.
- **A hidden or disabled key cannot explain itself** (measured): when
  `check_action` returns False or None, Textual never calls the action.
- **A highlight move on a pushed screen never reaches the app**:
  `_OpenLinkMixin.on_option_list_option_highlighted` calls only the screen's
  `refresh_bindings`, and the app's own handler acts on `st-list` alone. The
  agent screen must sync the labels itself (step 4).
- **One item can be linked twice**: `parse_links` accepts `triage=c9` with
  `review=c9`, and two options with one id raise `DuplicateID`.
- **One app binding serves every place `v` works.** A saved details shortcut
  `close: v` moves review to `escape` today (pinned). On the agent screen
  `escape` is Back, so review has no key there. See step 5.
- **t2402** (locked since 2026-11-29, no plan yet) wants to retire
  `_settle_displaced_defaults`. So the shortcut change stays minimal, and t2402
  gets an `ait note` after this lands.

### Pre-phase (risk mitigations)

1. [frozen_scope_shortcut_tests] In `SavedShortcutTests`
   (`tests/test_sitrep_tui_frozen_review.py`), before touching the settling
   code: run the existing cases (app, shared and details scopes, the occupied
   fallback, `open_item: v`, `close: v`) and add any missing pin. They must pass
   on the unmodified code and stay unmodified afterwards. Then add the failing
   cases of step 5.

## Steps

1. **Status field and model**
   - `lib/frozen_processing.py`: `AgentStatus` gets one trailing field,
     `triage_ready: tuple = ()`: the `(cid, rev)` of each distinct linked item
     that is open and `_triageable`. `_derive` fills it from the store it has
     already parsed, inside the version-checked derivation. Nothing else changes
     there, and no other consumer is touched.
   - `sitrep_tui_model.py`: `FROZEN_KIND = "frozen"`; `ListTab("frozen", "Frozen", "Frz", "F", None,
     kind=FROZEN_KIND)` after Directions. `tab_counts` leaves it 0; the app
     fills in the count when it draws the strip.
   - `classify` returns `review` only when `sitrep_cli.is_triage(item)` also
     holds, as it already does for `triage`. An agent-written question with the
     review title becomes `decide`: its How offers ask and dismiss, and `t` is
     not offered anywhere. It stays on the Triage tab.
   - `NEXT_STEPS["decide"]` How: keep the ask, add "When it is decided, press
     {k_dismiss} and give the decision as the reason."

2. **`sitrep_tui_frozen.py`** (no Textual)
   - `StatusSource`, the one injected seam: `scan(root) -> ScanResult(statuses,
     problem)` over one `FrozenProcessingTracker`; `fresh(record_id, root,
     store_dir)` = `fp.status`; `count(root) -> int | None` with the cache
     above (`None` = registry unreadable; the last count is kept and the tab
     shows `!`).
   - Rows `frz:<id>` from `fp.row_text(status, keys)`. Filter with `fp.matches`
     (exact id, window or task; several matches are all listed). Distinct texts
     for: no frozen agent, no match, still checking, and `problem` (which never
     reads as "no agents").
   - Body fields for the details, one per status: saved output, harvest, review
     (with lines read and notes), triage, decisions. Then `Drop` and
     `Processing` on adjacent lines, taken from `fp.drop_confirm_lines` so the
     wording has one source. Unknowns show `?` plus `fp.reason_text`.
   - Links: `next`, then `link:`, `out:`, `cand:`, `trk:` + `c<N>` under
     disabled headings (Linked, Needs a decision, May belong to this agent,
     Tracked). An item linked as both triage and review is **one** `link:c<N>`
     row whose label names both kinds, so ids are unique and the selection
     survives a rescan.
   - `review_refusal(status)`: a reason when the review is `unavailable` or
     unknown, else `""`. So `v` works for any reviewable agent, not only when
     the review is the next action.
   - `triage_target(status, row_id) -> (cid, rev) | None`: on an item row, only
     that row's item; on the Next row, or on the tab, the next action's target
     only when its code is `triage`. In both cases only a pair in
     `status.triage_ready`. Never another item.

3. **App** (`sitrep_tui_app.py`)
   - Constructor: `frozen_status=None` (tests; the tab then says it is not
     checked) and `initial_tab=`. `main()` passes a `StatusSource`.
   - `_rebuild_frozen` beside `_rebuild_directions`: two-line rows, selection
     kept by record id, else the nearest row. Redraw only when a row changed.
     The column line shows the count, the active search and "checking…".
   - On the tab the situation pane, `d` and `s` are hidden. `f` / `F` become
     "Find agent" / "Clear find" through `_set_binding_label` and are restored
     on leaving. The search is kept separate from the label filter.
   - `FrozenAgentScreen(record_id)`: `_SPLIT_CSS`, `_OpenLinkMixin`, scope
     `sitrep_tui.frozen` (add to `lib/shortcut_scopes.py`), `_RefreshProgress`,
     `set_status()`; the row is kept by id, else the Next row. It exposes
     `frozen_record_id` and **no** `item_num`, so item actions stay off.
   - Row 0 is `▶ Next: <label> — <reason>`. Enter runs it: `review_*` → review;
     `triage` → triage; `harvest` / `refresh` → `r`; `decide` / `inspect` →
     `open_item`; `wait` / `none` / `drop_ready` → a toast with the reason.
     Enter on an item row opens its details on top.
   - A record that is gone from the scan shows `record_gone`, never old facts.
   - `show_frozen_agent(record_id=None, open_details=False) -> bool` for t2590.
     It acts only when the main screen is active, else returns False.

4. **Actions** (`sitrep_tui_actions.py`)
   - **Scan**: worker group `sitrep-frozen-status`, one at a time plus one
     rerun, every `FROZEN_STATUS_INTERVAL` (5 s) only while the tab or the agent
     screen is active. It also runs on activation (screen resume, tab switch),
     after a store change, after a request result and after `r`.
   - **Freshness**: each activation sets a threshold and only a scan started
     from then on is applied. Until it lands, the last facts stay visible under
     "checking…", Next reads "checking…", and Enter on it, `v` and `t` only say
     that the agent is being checked again. So no outdated action ever runs. A result for a closed or covered view is not drawn.
   - **One callback per action**, shared by Enter on Next and the direct key:
     - `r`: `action_harvest_refresh` and `check_action` also admit
       `FrozenAgentScreen`, no other screen.
     - `t`: the `(cid, rev)` pair from step 2, taken from the status on screen.
       The current store's item must have that rev, else a toast, a reload and a
       rescan, with nothing sent. Then `_send_request` with one callable as both
       `precheck` and `enter_check`: a fresh status with the same instance whose
       `triage_ready` still holds the same pair. `_item_action_ok` / `classify`
       is not used here. A missing or changed pair refuses and rescans.
     - `v`: `>a <id>`, with a fresh status as `precheck` and `enter_check`
       (same instance, `review_refusal` empty).
   - **Unavailable actions explain themselves.** In a frozen view with an agent
     selected, `check_action` returns True for `v`, `t` and `r`, so the key
     always reaches its callback, and Next is never a disabled row. One function,
     `frozen_availability(action, status, row_id)`, returns `(suffix, message)`
     for the first reason that applies, or an empty pair. It never looks up the
     highlight itself; each surface passes its own context:
       - footer and direct key on the agent screen: its status and the
         highlighted row;
       - the Next row and Enter on it: its status and `next`;
       - each tab row: that row's own status and `next`;
       - footer and direct key on the tab: the selected agent's status and `next`.
     The key press evaluates it again with the same context as the label it
     answers, so what is shown and what happens cannot disagree. Example: Next
     is Triage c42 and candidate c57 is highlighted. The footer says
     `Triage (n/a)`, and the Next row stays available for c42.
     - `v` and `t`, which type into the sitrep agent: no tmux / agent not
       running `(offline)`, a request in flight `(busy)`, still checking
       `(checking)`, then why this agent cannot be reviewed or this row cannot be
       triaged `(n/a)`. On the agent screen the "not
       running" text says to go back and press the respawn key, which works only
       on the main screen.
     - `r` runs local scripts and needs no agent, so its **only** guard stays
       "a harvest + refresh is already running" `(running)`. It works with the agent absent,
       with a request in flight and while checking. Enter on a Harvest or Refresh
       recommendation has the same guard, once the fresh result is in.

     Everywhere else the keys are hidden and disabled exactly as today.
   - **Shown before the key press**, with the mechanisms that exist:
     - Footer: `_set_binding_label` puts the suffix on the label, e.g.
       `Review (offline)`, `Triage (busy)`. It already updates the footer live on
       the main and on pushed screens (measured), so there is no footer code to
       write. `_sync_frozen_labels()` writes only the labels that changed.
       It runs from an override of the app's `refresh_bindings`, before the
       normal refresh; for this the label write is split out of
       `_set_binding_label`, so the sync cannot call itself again.
     - When it runs: agent, request, scan and harvest state changes already call
       the app's `refresh_bindings`; applying a status and the screen's resume
       call it too. For a highlight move, `FrozenAgentScreen` extends the mixin's
       handler: `super()` first (the screen refresh stays), then
       `self.app.refresh_bindings()`. The mixin and the other screens do not
       change. On the tab the existing `st-list` handler already does it.
     - Labels return to the plain text on leaving a frozen view, so other screens
       never show a suffix.
     - Next row on the agent screen: the same suffix and a dim style, e.g.
       `▶ Next: Start the review (offline)`. It is updated in place, so the
       highlight stays. The suffix belongs to the recommended action: Harvest and
       Refresh never read offline or busy.
     - Tab rows: the key hint carries it, e.g. `Next: Start the review
       (v, offline)`, through the `keys` map given to `fp.row_text` for that row.
   - `_start_request` routes exactly `request_triage` and
     `request_frozen_review` from a frozen view; every other request stays
     refused on `FrozenAgentScreen`. The item details' `v` path is unchanged.
   - A submitted request toasts "… — re-checking". Only a rescan changes a
     status. A refused one keeps the existing result panel, then rescans.
   - After a successful `x`, `_close_details_of` closes only the item details
     and reveals the agent screen. Expected to work as is; pinned by a test.
   - `FindAgentDialog`: one Input (window, record id or task id), laid out like
     `AskAgentDialog`; an empty value clears the search.

5. **Shortcut settling for `v`**
   - `FROZEN_SCOPE` beside `DETAIL_SCOPE`. A fallback key must now be free on
     both screens. Both use the same `_SPLIT_BINDINGS`, so nothing changes
     without a `sitrep_tui.frozen` override.
   - A saved `sitrep_tui.frozen` shortcut on `v` moves review when the freed key
     is free everywhere, else unbinds it with the startup notice naming `>a`.
   - When a details shortcut moved review to a key the agent screen uses
     (`escape`), the pinned behaviour stays. The agent screen then shows no key
     for review, and a startup notice says to use Enter on Next or type `>a`.

6. **Docs**: `aidocs/framework/sitrep.md` "The sitrep TUI": tabs (seven targets,
   27 cells), the Frozen tab and agent screen, freshness, the `t` and `v` rows,
   scopes and settling, the decision loop, the t2590 entry points. Also the
   module docstrings. User docs belong to t2584_4.

## Verification

Run the test files in parallel, a few processes at a time.

- NEW `tests/test_sitrep_tui_frozen_tab.py`, with a fake `StatusSource`, the
  existing `FakeDeliver`, and real key presses:
  - rows for unharvested, unlinked, in-flight, missing-capture and finished
    agents; an unreadable registry is not "no agents";
  - Find by id, window and task, including several matches and none;
  - Enter on Next and the direct keys for `v`, `t`, `r`, decide and inspect;
  - stale targets send nothing and rescan: rev moved, item gone, re-frozen,
    link gone; the same after the paste (typed, never submitted);
  - **a delayed result crossing a rev change**: a scan is held, the item is
    rewritten and the store reloaded, then the scan lands with the old rev →
    `t` sends nothing and rescans; after the fresh result `t` works;
  - **an agent-written question with the review title, linked and open**: Next
    is Inspect; `t` pressed on its row sends nothing and says why. Enter opens
    its details: the How text names ask and dismiss and not triage, `t` pressed
    there sends nothing, and Escape returns to the same agent;
  - **`r` without a running agent**: the direct key on the tab and the agent
    screen, and Enter on a Harvest and on a Refresh recommendation, each start
    the local run. A second press during a run starts nothing and says so;
  - **unavailable actions**, by real key presses: `v` and `t` on the tab and on
    the agent screen, and Enter on a review and on a triage recommendation on the
    agent screen (on the tab Enter opens the agent), with the agent absent and
    with a request in flight: a visible reason and no new submission. A control pins
    that the item details still hide those keys;
  - **the suffix before the press**: the rendered footer and the Next row show
    offline, busy, checking and n/a, and drop the suffix when the state clears.
    For every state, the shown suffix and the toast come from the same reason.
    Harvest as Next shows no suffix with the agent absent. The highlight stays
    when the Next row changes, and the item details opened from the agent show
    the plain labels;
  - **the footer follows the highlight**: real Up and Down presses between a
    triageable link and a candidate, with scans held and no agent change; the
    rendered footer goes `Triage` → `Triage (n/a)` → `Triage` at once;
  - **each surface has its own target**: Next is Triage c42 with candidate c57
    highlighted → the footer says n/a and `t` sends nothing, while the Next row
    has no suffix and Enter on it sends `>t c42`. Two agents on the tab, one with
    an available recommendation and one without, each show their own hint, and
    moving between them changes only the footer;
  - **one item linked as triage and review**: one row, no `DuplicateID`, `t`
    names it, and the selection survives a rescan;
  - `t` on a non-link row sends nothing and says why;
  - selection kept across rescans; no scan while hidden; a late result is not
    drawn; no action is offered while checking;
  - the count re-lists only when the registry file changed;
  - the decide How text names remapped `dismiss_item` / `request_ask` keys;
  - `show_frozen_agent` and `initial_tab`.
- `FrozenWorkflowE2E` in the same file: real store, scratch sessions file and
  focus side files (fixtures of `test_frozen_processing.Case`), and a fake
  delivery whose `>a` runs the real focus verbs. An unlinked agent is listed →
  `v` → partial, interrupted → Resume review → complete with one open question
  → Decide c<N> → Enter → `x` → Cancel writes nothing → Escape returns to the
  agent → `x` with a reason → the same agent, Finished: yes, Ready to drop.
  `>n` is never sent and the selected record never changes.
- `tests/test_frozen_processing.py`: `triage_ready` holds open script-written
  links with their revs, once per item; it is empty for an agent-written
  review title, a closed or unknown link, and an unknown status; a rewrite of
  the item changes the pair through the cache.
- `tests/test_sitrep_tui_frozen_review.py`: existing cases unmodified, plus the
  step 5 cases. `tests/test_sitrep_tui_app.py`: seven-tab expectations, and a
  `classify` case for the agent-written review title beside a script-written one.
- Also: the other `test_sitrep_tui_*.py` files, `test_frozen_processing.py`,
  `test_shortcut_scopes.py`, `test_shortcuts_registry_coverage.sh`,
  `test_no_lib_to_tui_import.sh`, `test_sitrep_skill_contract.sh`, then
  `bash tests/run_all_python_tests.sh --test-dir tests` (last-line verdict).
- The live two-pane walkthrough is t2584_5.

## Risk

### Code-health risk: medium
- `v` saved-shortcut settling in the new scope · severity: low (residual — addressed by inline pre-phase frozen_scope_shortcut_tests) · → mitigation: inline pre-phase frozen_scope_shortcut_tests
- Shared guards (`check_action`, `_start_request`, `action_harvest_refresh`) and the tab strip change for a new view, so an existing tab or the details could regress · severity: medium · → mitigation: none (narrow admissions; the existing suites run unmodified except the tab-count expectations)
- t2402 may change the same settling code · severity: low · → mitigation: none (minimal change, plus a note to t2402)

### Goal-achievement risk: low
- Guided actions silently doing nothing, or acting on a stale target · severity: low (residual — explicit `(cid, rev)` targets from the status itself, fresh prechecks, visible refusals, pressed-key tests) · → mitigation: none (designed in)
- The fake delivery cannot show how the live agent pane behaves · severity: low · → mitigation: none (covered by t2584_5)

### Planned mitigations
- timing: pre-phase | name: frozen_scope_shortcut_tests | type: test | priority: medium-high | effort: low | inline_risk: low | added_complexity: low | addresses: Code-health — `v` saved-shortcut settling in the new scope | desc: pin today's `v` settlement, then add the sitrep_tui.frozen scope cases

## Step 9 (Post-Implementation)

Commit `feature: Add sitrep TUI Frozen tab and guided agent details (t2584_2)`,
then archive through the shared workflow's Step 9. Work is on the current branch
(`main`), so there is no merge. Send the notes to t2402 (settling) and t2590
(entry points).

## Post-Review Changes

### Change Request 1 (2026-12-23)
- **Requested by user:** the list showed only the code agent's window title, with nothing about its task.
- **Changes made:** each row of an agent with a task has a `Task:` line (id, title, status, archived), read from the task file in each scan (`task_text`, `ScanResult.tasks`); the details' Task field shows the same.
- **Files affected:** `sitrep_tui_frozen.py`, `sitrep_tui_app.py`, `sitrep_tui_actions.py`, `sitrep.md`, `test_sitrep_tui_frozen_tab.py`

### Change Request 2 (2026-12-23)
- **Requested by user:** a drop shortcut in the sitrep TUI for a frozen agent that is ready to drop. This lifts the plan's "nothing here drops".
- **Changes made:** `k` on the Frozen tab and an agent's details, and Enter on a "Ready to drop" Next row, run the existing `aitask_frozen.sh drop <id>` after a confirmation (Cancel focused; drop and processing facts shown). Offered when the drop fact is eligible; a fresh status must match what the dialog showed. A saved shortcut on `k` unbinds it and never moves it.
- **Files affected:** the files above, `lib/frozen_processing.py` (the "Ready to drop" reason names this route)

### Change Request 3 (2026-12-23)
- **Requested by user:** six review concerns; all verified as valid and fixed.
- **Changes made:**
  1. A drop is bound to the approved capture: `drop <id> --expect-instance T --expect-digest D`, checked by `agent_freeze._capture_mismatch` (`sitrep_focus.snapshot(nonce=)` + `check_bound`) under the lease and before the harvest; a mismatch is refused and the lease released. The TUI compares all of `drop_facts` first. A drop without the pair is unchanged.
  2. `k` drops only an eligible, finished, `drop_ready` agent and says why otherwise; the irreversible warning is the dialog's first line.
  3. `show_frozen_agent` keeps the requested agent until a scan started for that request lands.
  4. The shared `drop_ready` reason names no key; the TUI's Next row names the effective one, or Enter alone.
  5. Moving the highlight redraws no row; keys are resolved once per draw; a shared task is read once per scan.
  6. `sitrep.md`: where `v` acts and which keys are hidden outside the frozen views.
- **Files affected:** also `lib/agent_freeze.py`, `aitask_frozen.sh`, `tests/test_frozen_capture_bound_drop.py`
- **Concern resolutions:** documentation item (6): fixed (request table, availability bullet, saved-shortcut paragraph).

## Final Implementation Notes
- **Actual work done:** steps 1–6 as planned (status field `triage_ready`, tighter `classify`, `sitrep_tui_frozen.py`, the Frozen tab, `FrozenAgentScreen`, scans, `frozen_availability`, shortcut settling, docs, tests), plus the three change requests above: a task line per row, the guided drop (`k`), and a capture-bound `ait frozen drop`.
- **Deviations from plan:** "nothing here drops" was lifted at the user's request. `FROZEN_REQUESTS` stayed as it was (comment only). The seven-tab strip fits 30 columns but shortens large flagged counts (`D+!`).
- **Files added during implementation:** `.aitask-scripts/lib/agent_freeze.py`, `.aitask-scripts/aitask_frozen.sh`, `tests/test_frozen_capture_bound_drop.py` (`tests/test_agent_freeze.py` was claimed but not changed)
- **Issues encountered:** a screen attribute named `_task` replaced Textual's own and broke the details; renamed. A row redraw while a requested selection was pending forced the highlight back; the request is now cleared as soon as it is met.
- **Key decisions:** the keys stay live in a frozen view and explain themselves, because `check_action` False/None stops Textual from calling the action. Every surface passes its own agent and row to `frozen_availability`. A saved shortcut on `k` unbinds Drop and never moves it. The capture expectation excludes the pane pair and reuses `sitrep_focus.snapshot(nonce=)`; it covers a closed viewer, which the pane pair cannot.
- **Documentation review:** `aidocs/framework/sitrep.md`: level=findings:1 (no `depth`; left as it is, no page under `aidocs/framework` sets one), prose=ok, reader=not-run(untagged), claims=ok. No page was deleted or renamed.
- **Upstream defects identified:**
  - `tests/test_frozen_bound_drop_live.sh:228 — L4 fails on unmodified HEAD too: it got tmux's own command line instead of 'sleep 2', apparently reading the pane pid's command before tmux execs the launched one`
- **Notes for sibling tasks:** t2584_3: `drop_confirm_lines` is shown in the sitrep drop dialog too; `fp`'s `drop_ready` reason names no key, so each surface adds its own; `--expect-instance` / `--expect-digest` are available to the other drop surfaces. t2584_4: document the Frozen tab, the task line, Find (`f` / `F`), and `k` (finished agents only; unfinished ones are discarded from the monitor or `ait frozenagent`). t2584_5: drop a real agent with an open viewer from the sitrep TUI; only closed viewers were tested on the real engine. A pushed screen must call the app's `refresh_bindings` when a highlight changes what a key acts on.
