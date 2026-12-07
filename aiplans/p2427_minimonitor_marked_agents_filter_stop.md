---
Task: t2427_minimonitor_marked_agents_filter_stop.md
Base branch: main
Output branch: main
---

# t2427 — minimonitor list filter: a `starred` stop

## Context

Minimonitor's list filter (`Shift+Left` / `Shift+Right`) cycles
`all → active → PLAN → IMPLEMENT → POSTIMPL → inactive`. There is no way to see
only the agents the user prioritized (★, `agent_marks.KIND_PRIORITY`). This
task adds one more stop that does.

Decisions taken in planning (confirmed by the user):
- The stop is named **`starred`**, not `marked`. A parked agent also carries a
  mark (`P`), so `marked` would read as "★ or P". `starred` matches the ★ glyph
  on the cards. The docs gloss it as "prioritized (★) agents".
- The how-to heading "How to Filter the List by Phase or State" becomes
  **"How to Filter the List"**, and every inbound anchor is updated.

## Coordination (shared dirty files) — gate before the first edit

State as re-checked on 2026-12-07, after the first plan round:

- **Landed**: t2426 (`a52f4176b`) and t2258_5 (`812489913`, which tracks
  `minimonitor/reference.md`). `minimonitor_keys.py`, `minimonitor/_index.md`,
  `workflows/freeze-and-restore-agents.md` and
  `tests/test_minimonitor_filter_and_jump.py` are clean against HEAD.
- **In flight: t2432** (share the minimonitor key-hint mode; Implementing,
  same user). Its uncommitted hunks are in five paths this task edits, and it
  sent t2427 an agreed-handoff note (`note:t2432`, from_verified=yes,
  base `3a607a43`, dirty=yes) asking t2427 to start from its landed commit:

| File | t2432's change (from `git diff HEAD`) |
|---|---|
| `.aitask-scripts/monitor/minimonitor_app.py` | filter sharing moved into `monitor/shared_server_option.py` (`SharedServerOption`, `app._filter_share`); ±302 lines |
| `tests/test_minimonitor_shared_filter.py` | harness renames: `_shared_filter_seen` / `_filter_publishing` / `_filter_read_inflight` → `app._filter_share.seen` / `.publishing` / `.read_inflight` |
| `website/content/docs/tuis/minimonitor/how-to.md` | key-hint sharing text |
| `website/content/docs/tuis/minimonitor/reference.md` | key-hint sharing text |
| `aidocs/framework/tmux_gateway.md` | the server-option paragraph becomes a two-option list (the filter values I extend live in it); not named in the note but dirty from the same change |

**Gate: the whole implementation starts from t2432's landed commit.** No edit
to any of the five paths, and no edit to the clean ones either. The clean files
(the filter test, keys, `_index.md`, freeze-and-restore) are not edited before
t2432 lands. Their tests run the real `minimonitor_app.py`, and a run against
t2432's uncommitted worktree would attribute its in-flight code to this task.

Step 7, after the ownership guard and before the first write:

1. **Handover check.** `git log --oneline --grep='(t2432)'` shows t2432's
   code commit, and for each of the five paths:
   - `git diff --quiet HEAD -- <path>` passes (clean vs HEAD, so staged and
     unstaged both count);
   - HEAD carries t2432's markers: `git cat-file -e HEAD:.aitask-scripts/monitor/shared_server_option.py`;
     `git show HEAD:.aitask-scripts/monitor/minimonitor_app.py | grep -qF '_filter_share'`;
     `git show HEAD:tests/test_minimonitor_shared_filter.py | grep -qF '_filter_share.seen'`;
     `git show HEAD:aidocs/framework/tmux_gateway.md | grep -qF '@aitask_minimonitor_key_hints'`.
   - **Docs: verified against the landed commit, not by a generic grep.**
     `key_hints` / "key-hint" already matched both pages before t2432, so
     those searches prove nothing. Instead:
     `git merge-base --is-ancestor 622ec2c2d HEAD` (t2432's commit, landed
     during planning), `git show --stat 622ec2c2d` lists both pages, and HEAD
     contains a line t2432 added to each, checked with `grep -qF`:
     - how-to.md: `Every other minimonitor on the tmux server follows when one of its refreshes reads`
     - reference.md: ``The mode is shared by every minimonitor on the tmux server: `x` in one moves them all.``
     If t2432 is later amended or rewritten (the ancestor check fails), re-derive
     the markers from its new commit's `git show <sha> -- <page>` added lines.

   **Status at plan time (re-checked 2026-12-07):** t2432 landed as
   `622ec2c2d`. All five paths are clean against HEAD, and its stat lists
   minimonitor_app.py, shared_server_option.py, tmux_gateway.md,
   test_minimonitor_shared_filter.py, both key-hint test modules and both doc
   pages. The gate is expected to pass at Step 7; it is still re-run there.
   If any check fails: **stop and ask the user** whether to wait or to "Approve
   and stop here" (the plan is kept and the task reverts to Ready). Never stash,
   never selectively stage t2432's hunks, never edit around them.
2. **Re-anchor.** Re-read every touchpoint at HEAD. Line numbers here are
   pre-t2432. Use only the names t2432 says are unchanged: `_STATUS_FILTERS`,
   `_validate_shared_filter`, `_build_list_entries`, `_adopt_shared_filter`.
   Check whether `_OTHER_PANE_FILTERS`, `_filter_banner_text` and
   `_step_status_filter` survived t2432 as they are, and adapt.
3. **Baseline on t2432's commit** (before any edit of mine). Run and record:
   ```bash
   python3 tests/test_minimonitor_shared_filter.py
   python3 tests/test_minimonitor_shared_filter_live.py
   python3 tests/test_minimonitor_shared_key_hints.py
   python3 tests/test_minimonitor_filter_and_jump.py
   ```
   Pre-existing failures there belong to t2432 and are reported, not fixed.
4. **Per-write chain** (memory: last-accepted-state chain). Before each later
   write and before the commit, check that the file's sha256 matches the value
   I recorded after my last write, `HEAD:<path>` is unchanged, and
   `git diff --cached --quiet -- <path>` passes. If another session dirties a
   path mid-task, stop and ask the user.

New shared-filter assertions go into t2432's harness as it landed: its
`_filter_share` attribute names, fixtures and helpers. Do not reintroduce the
old attribute names.

**Note acknowledgement**: t2432's note is shown in this plan and was read
during planning. Acknowledge it with
`./.aitask-scripts/aitask_note.sh read 2427 --by t2427 --ids 2026-12-07T08:34:25Z.4d521ec6c60b017dd47bf4e7 --mode explicit`
only after the user confirms (a write, so it runs after plan mode exits).

## Implementation

### 1. `.aitask-scripts/monitor/minimonitor_app.py` (after t2432 lands)

- `_STATUS_FILTERS` (~l.1198):
  `("all", "active", "PLAN", "IMPLEMENT", "POSTIMPL", "inactive", "starred")`.
  `starred` goes last, so `Shift+Left` from `all` reaches it in one press.
  `_OTHER_PANE_FILTERS` stays unchanged, which hides the OTHER section.
  `_validate_shared_filter` accepts the stop automatically. An older
  minimonitor reads `starred` as `all`, which fails safe.
- Add a bullet to the comment block above it:
  `starred` lists the agents whose mark is prioritized (★), via `_mark_kind`.
  The lookup fails closed (no resolvable root reads unmarked). Frozen starred
  agents are listed and render frozen. Parked agents cannot be starred, since a
  mark is one kind. OTHER is hidden.
- `_build_list_entries` (the AGENT branch, ~l.3838 now): at its top, add a
  `starred` arm before the existing `inactive` logic:
  ```python
  inactive = s.parked or s.frozen
  if status_filter == "starred":
      # Prioritized (★) agents only (t2427). Total and fail-closed: an
      # unresolvable root reads KIND_NONE and is hidden. A frozen starred
      # agent is listed and renders frozen. A PARKED snapshot is not listed
      # even when the mark now reads ★: the mark store is read every tick,
      # but the projection (client_view_snapshots) keeps an already-parked
      # placeholder until the producer captures the agent live again. That
      # card would print `P` / parked under a filter that names starred.
      # It joins the list on the tick its live snapshot arrives.
      if self._mark_kind(s) != agent_marks.KIND_PRIORITY:
          continue
      if s.parked and not s.frozen:
          continue
      if not s.frozen:
          phases[s.pane.pane_id] = self._live_task_phase(s)
      agents.append(s)
      continue
  if status_filter == "inactive":
      ...
  ```
  The check is verified against the code. `client_view_snapshots`
  (`monitor_core.py` ~l.2609) rewrites only snapshots that are *not yet* parked
  and passes `parked=True` snapshots through unchanged. `_agent_card_text`
  renders `snap.parked` as the parked row (~l.3191/3247). So a P → unmarked → ★
  transition seen by the marks reader before a fresh capture would otherwise
  list a parked card under `starred`. Frozen takes precedence as everywhere
  else: a snapshot that is frozen (with or without a parked flag) stays listed.
  Use `_mark_kind`, not `_is_marked`, so that tests stubbing `_is_marked` alone
  cannot mask this. The phase is resolved only for live rows, as under `all`.
  Frozen rows keep the unset phase, matching `all`. If `agent_marks` is not
  imported in the module yet, use its existing import route; the tests already
  reference it as `mm.agent_marks`.
- Update the `_build_list_entries` docstring/comment mention of the filter if it
  enumerates stops (it does not today; check).
- Mark changes: minimonitor's `Space` marks only the followed agent, which lives
  in the pinned card and never in the list. So a list change under `starred`
  always comes from another monitor or minimonitor via the store.
  `_refresh_marks()` runs before `_build_list_entries` in `_refresh_data`. A
  card appearing or disappearing changes the `(kind, key)` tuple, so
  `_plan_in_place_list_update` returns `None`, which forces a full rebuild. No
  code change is needed; step 4 pins it with a test.

### 2. `.aitask-scripts/monitor/minimonitor_keys.py` (clean; edited after t2432 lands)

- `filter_prev`/`filter_next` HelpEntry (~l.361):
  - Source comment: `# Source: how-to.md — "How to Filter the List"`.
  - Title: `"Filter the list"`.
  - Text: "…then only inactive (parked or frozen) agents, then only starred
    (★ prioritized) agents, and back to all — in either direction…"
- Run `tests/test_minimonitor_key_hints_modes.py` for any width/one-entry pins.

### 3. Docs (how-to.md / reference.md after t2432 lands; _index.md and freeze-and-restore are clean)

- `website/content/docs/tuis/minimonitor/reference.md` "List filter" table:
  add the row ``| `starred` | Agents with a prioritized mark (`★`), frozen ones included | Hidden |``.
- `how-to.md`: rename the heading to `### How to Filter the List`. Update the
  intro sentence (add "or to the ones you starred"). Update step 1's cycle
  (`… → inactive → starred → all`). In the paragraph after it, add "`starred`
  shows only the agents you [marked as prioritized](#how-to-mark-an-agent-as-prioritized),
  frozen ones included". Update the in-page links at ~l.44 and ~l.212 to
  `#how-to-filter-the-list`. In "How to Mark an Agent as Prioritized" (~l.154),
  **replace** the sentence "A prioritized mark only changes how the card
  looks." It would contradict the new stop. New wording: "A prioritized mark
  puts a **★** on the agent's card and lists it under the
  [`starred` filter](#how-to-filter-the-list); it changes nothing else about the
  agent." Re-read the whole section afterwards to check that nothing else says a
  prioritized mark is cosmetic only. Also check the reference "Agent marks"
  paragraph (reference.md ~l.210) and the monitor reference's "Agent marks"
  section for the same claim. If the monitor page has it, leave it: the
  monitor has no `starred` stop. Change only minimonitor-scoped text.
- reference.md "List filter" paragraph: add that a starred agent which was just
  unparked joins the `starred` list once its first live refresh arrives.
- `_index.md` l.33 and `workflows/freeze-and-restore-agents.md` l.23: change
  the anchor to `#how-to-filter-the-list`.
- Follow `aidocs/framework/documentation_conventions.md`: current state only,
  no "new in" wording.
- `cd website && python3 check_links.py --build`.

### 4. Tests

`tests/test_minimonitor_filter_and_jump.py`:
- Module docstring cycle: `… → inactive → starred → all`.
- `test_cycle_wraps_both_ways`: expect
  `["active","PLAN","IMPLEMENT","POSTIMPL","inactive","starred","all"]`, with
  back = `["starred"]`.
- `test_other_section_hidden_outside_all_and_active`: hiding list `+ "starred"`.
- New `StarredFilterTests` on a `_MarkHost(_Host)` that runs the **real** marks
  path end to end. Nothing on the mark side is stubbed:
  - `_mark_kind`, `_is_marked` and `_refresh_marks` delegate to the real
    `mm.MiniMonitorApp` methods. They undo `_Host`'s stubs, and
    `_refresh_marks` is real, so the tick's own store re-read is exercised.
  - `_marks_view = mm.agent_marks.MarksView(<tmp>/marks.json)`, an isolated
    temp store (`tempfile.TemporaryDirectory`, cleaned via `addCleanup`), and
    a temp project root `<tmp>/proj`.
  - The monitor's `get_session_to_project_mapping_async` returns
    `{"s1": <tmp>/proj}`, so the real `_set_session_root_map` resolves `s1`.
    Session `s9` has no root.
  - Marks are written with `agent_marks.load` / `cycle` / `dump`, one `dump`
    per change. To remove a star: load, cycle ★ → P → unmarked, then dump
    once. `dump` is an atomic `os.replace`, so the new inode changes
    `MarksView`'s `(mtime_ns, size, ino)` stamp, and the test never calls
    `invalidate()`. A guard assertion checks that the stamp changed, so a
    same-inode write cannot make the test vacuous.
  Cases (`_status_filter = "starred"`):
  1. starred live agent listed, card text carries its phase (IMPLEMENT);
  2. starred frozen agent listed, card renders `frozen`; starred
     frozen+parked snapshot (`%both` shape) listed and renders `frozen`;
  3. **stale parked placeholder**: mark ★ in the store, snapshot still
     `parked=True, frozen=False`. Hidden, and no card text contains the
     parked marker. Then swap in a fresh live snapshot for the same pane and
     run `_refresh_data()`: it is listed, with its phase. This is the
     regression pair for the projection lag;
  4. parked mark (kind PARKED) hidden; unmarked agent hidden;
  5. OTHER pane whose window is starred: hidden, no `other (N)` header;
  6. starred window in unmapped session `s9`: hidden (fail-closed);
  7. phase computed only for live starred rows (`phase_calls`);
  8. **refresh through a tick, asserting mounted cards**: under `starred`,
     `_refresh_data()` + settle, then read the mounted
     `[c.pane_id for c in container.query(mm.MiniPaneCard)]`. Write a star
     for a second agent to the store (no other call), run `_refresh_data()`,
     and check the mounted IDs gain it. Remove the first agent's star, run
     `_refresh_data()`, and check its card is unmounted. Run one variant with
     `_IN_PLACE_LIST_UPDATES = True` on the instance so the planner path is
     exercised: a card-set change must still reach the DOM.
  9. negative controls: patching `_mark_kind` to always return PRIORITY makes
     the case-4 panes appear (case 4 discriminates). Removing the parked
     guard (patching the snapshot check out by giving the stale placeholder
     `parked=False`) lists it (case 3 discriminates). Patching
     `_refresh_marks` back to a no-op makes case 8 fail (case 8 proves that
     the tick re-reads).
- Banner: `_filter_banner_text()` under `starred` starts with `filter: starred`.

`tests/test_minimonitor_shared_filter.py`, in **t2432's landed harness**:
`test_validate_shared_filter` already loops `_STATUS_FILTERS`, so `starred`
is covered without an edit. Add one assertion that
`_validate_shared_filter("marked")` returns `all`, so an unknown name still
fails safe. Add one adoption case written with t2432's fixtures and its
`_filter_share` attributes, never the pre-t2432 names: a peer publishes
`starred`, and this instance adopts it (`_status_filter == "starred"`). Also
check `_validate_shared_key_hints` and the key-hint option are untouched by
the new stop: the key-hints suite passes unchanged.

### 5. `aidocs/framework/tmux_gateway.md` (after t2432 lands)

In t2432's two-option list, add `starred` to the values of
`@aitask_minimonitor_filter` (`all`, `active`, `PLAN`, `IMPLEMENT`,
`POSTIMPL`, `inactive`, `starred`). Change nothing else in its text.

## Verification

```bash
python3 tests/test_minimonitor_filter_and_jump.py
python3 tests/test_minimonitor_shared_filter.py
python3 tests/test_minimonitor_shared_filter_live.py
python3 tests/test_minimonitor_shared_key_hints.py
python3 tests/test_minimonitor_key_hints_modes.py
python3 tests/test_shortcut_overrides_survive.py
bash tests/run_all_python_tests.sh --test-dir tests   # or the minimonitor subset; check last line
(cd website && python3 check_links.py --build)
```
Commit with `git commit -o -F - -- <my paths>` only after every gate holds and
`git diff HEAD -- <paths>` contains only my hunks. Name the paths from my own
edit list. Compare every result with the Step 7 baseline taken on t2432's
commit, and attribute only the delta to this task.

Step 9 (Post-Implementation): archival via the standard workflow on the
current branch (no merge).

## Plan review response (round 1)

- **Stale parked placeholder under `starred`** (blocking): confirmed in code.
  `client_view_snapshots` passes `parked=True` snapshots through unchanged.
  Fixed with the `s.parked and not s.frozen` guard in step 1. Frozen starred
  cards are kept. Covered by the stale/fresh pair, test case 3.
- **Contradictory marking how-to** (blocking): confirmed at how-to.md ~l.154
  ("only changes how the card looks"). That sentence is replaced, not
  appended to (step 3).
- **Vacuous refresh test** (follow-up, done in-task): case 8 now uses a temp
  store, the real `MarksView` and the real `_refresh_marks`, never calls
  `invalidate()`, and asserts mounted card IDs. A `_refresh_marks`-no-op
  negative control proves that it discriminates.

- **Shared-file handoff with t2432** (blocking, round 2): confirmed. t2432
  has uncommitted hunks in minimonitor_app.py, test_minimonitor_shared_filter.py,
  how-to.md and reference.md, plus tmux_gateway.md, and its verified note
  asks t2427 to start from its landed commit. The coordination section now
  gates the whole implementation on t2432's landed commit, with per-path
  HEAD-marker checks. New shared-filter tests use t2432's harness, and a
  shared-filter and key-hints baseline is taken on that commit before any edit.
  The first draft's claim that test_minimonitor_shared_filter.py and
  tmux_gateway.md were safe to edit at once was a stale snapshot. Both are dirty
  now.
- **Handoff doc checks** (follow-up, round 3): confirmed. Both pages matched
  `key_hints` / "key-hint" at HEAD before t2432. Replaced with an ancestor
  check on t2432's commit `622ec2c2d`, its `--stat`, and one exact line it
  added to each page.

## Risk

### Code-health risk: low
None identified. (The change is one tuple entry plus one filter arm that reuses
the total `_mark_kind`. The shared-dirty-file hazard is a coordination concern
handled by the gate above, not a code risk.)

### Goal-achievement risk: low
None identified.

## Implementation notes

- Handover gate passed at Step 7: t2432 landed as `622ec2c2d` (HEAD then
  `4aa311b8a`). All nine paths were clean vs HEAD and every marker was present.
  Note `note:t2432` was acknowledged.
- Baseline on t2432's commit, before any edit: shared_filter 36 OK,
  shared_filter_live 4 OK, shared_key_hints 16 OK, filter_and_jump 26 OK,
  key_hints_modes 28 OK, shortcut_overrides_survive 9 OK.
- Implemented as planned. `agent_marks` was already a module-level import in
  `minimonitor_app.py`. The phase is computed for `not s.frozen` rows, since
  parked rows never reach that line.
- Deviation in tests: the `_refresh_marks`-no-op negative control is its own
  test (`test_control_without_the_tick_reread_the_list_never_changes`). The
  case-3 control is the same stale snapshot listed under `all`, rendering
  `parked`, plus a check that the mark already reads ★. This replaces the
  planned "give it parked=False" control, which would not have discriminated.
- Test bug found and fixed while implementing: the store-change subtests
  share one temp store, so each run now resets both marks first.
- Mutation check (isolated scratch copy of `.aitask-scripts`): removing the
  `s.parked and not s.frozen` guard fails
  `test_a_stale_parked_snapshot_waits_for_its_live_capture`. The unmutated
  copy passes all 10 `StarredFilterTests`.
- After: filter_and_jump 36 OK, shared_filter 38 OK, all 28 non-live
  `tests/test_minimonitor*.py` modules OK, `check_links.py --build` PASSED.
- Monitor pages (`monitor/how-to.md` l.116, `monitor/reference.md` l.207)
  still say a prioritized mark "only changes how the card looks". Left
  unchanged per the plan: they describe the monitor, which has no `starred`
  stop.

## Post-Review Changes

### Change Request 1 (2026-12-07 15:40)
- **Requested by user:** four review concerns (all verified CONFIRMED against the code).
- **Changes made:**
  1. how-to.md (marking section): Space marks the *followed* agent, which the
     list builder excludes (`own_pane_id`) and the pinned card shows. The text
     now says the other minimonitors list it under `starred`, while this one
     keeps it in the pinned card, which no filter hides. reference.md: the
     capture-delay sentence is limited to live agents; a frozen one is listed
     at once (frozen snapshots never need a capture).
  2. freeze-and-restore-agents.md: the anchor moved outside the relref
     shortcode (`documentation_conventions.md` l.71, `website/README.md`
     l.131).
  3. minimonitor_app.py: the parked-placeholder guard now runs before
     `_mark_kind`, so a hidden row costs no project-path resolution. New
     test `test_a_parked_placeholder_costs_no_mark_lookup`; an isolated
     mutation restoring the old order fails it.
  4. minimonitor_app.py: the `inactive` comment bullet is qualified, since
     `starred` also lists a frozen agent whose mark is prioritized.
- **Files affected:** .aitask-scripts/monitor/minimonitor_app.py,
  tests/test_minimonitor_filter_and_jump.py,
  website/content/docs/tuis/minimonitor/how-to.md,
  website/content/docs/tuis/minimonitor/reference.md,
  website/content/docs/workflows/freeze-and-restore-agents.md
- **Concern resolutions:** (1) fixed: how-to.md marking paragraph +
  reference.md List filter paragraph; (2) fixed: freeze-and-restore-agents.md
  l.23; (3) fixed in code plus a test; (4) fixed in the code comment.
  Noticed, not changed: `minimonitor/_index.md` l.18 has a pre-existing
  anchor inside a relref shortcode (`settings#shortcuts-s`), owned by
  t2258_5's text.

## Final Implementation Notes
- **Actual work done:** A `starred` stop sits last in minimonitor's list
  filter (`_STATUS_FILTERS`), so `shift+left` from `all` reaches it in one
  press. Its `_build_list_entries` arm skips a parked, unfrozen snapshot
  first, then lists only rows whose total, fail-closed `_mark_kind` is
  `KIND_PRIORITY`. Frozen starred agents are listed and render frozen. Live
  ones get their phase. OTHER panes are hidden (`_OTHER_PANE_FILTERS` is
  unchanged). The shared server option accepts the new value through
  `_validate_shared_filter` with no code change, and an older minimonitor
  reads it as `all`. The help entry, how-to (heading renamed to "How to
  Filter the List", with every inbound anchor redirected), reference table,
  marking prose and the aidocs option list are updated. Tests: 11
  `StarredFilterTests` (real temp marks store, real `MarksView` and
  `_refresh_marks`, mounted card ids asserted) plus 3 shared-filter cases in
  t2432's harness.
- **Deviations from plan:** The parked guard runs *before* the mark lookup
  (review finding: no project-path resolution for a hidden row). The planned
  case-3 negative control was replaced by an `all`-filter control (see
  Implementation notes).
- **Issues encountered:** A test-isolation bug (a shared temp store between
  subtests) was fixed by resetting marks per run. Review found the how-to
  claim wrong for the followed agent (it lives in the pinned card, never the
  list) and the reference capture-delay sentence too broad (frozen rows need
  no capture). Both were corrected.
- **Key decisions:** The stop is named `starred`, not `marked`, because a
  parked mark is also a mark. `_mark_kind` is used rather than `_is_marked`,
  so stubs of the latter cannot mask the arm. Monitor pages keep "only
  changes how the card looks", since the monitor has no such stop.
- **Documentation review:** minimonitor/how-to.md, minimonitor/reference.md
  and workflows/freeze-and-restore-agents.md: level=ok prose=ok
  reader=not-run(not-beginner) claims=ok (round 2). minimonitor/_index.md:
  level=ok prose=ok reader=not-run(not-beginner), claims=ok (claims re-checked
  in round 2). aidocs/framework/tmux_gateway.md: level=findings:1 prose=ok
  reader=not-run(untagged) claims=ok. Its finding ("no `depth` field") was
  left as is: aidocs design docs are outside the site's reader-level model.
  The other sessions' dirty doc pages were excluded by the user (Doc scope:
  Exclude all). No pages were deleted or renamed.
- **Upstream defects identified:** None
