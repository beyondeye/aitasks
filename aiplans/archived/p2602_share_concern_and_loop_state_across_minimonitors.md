---
Task: t2602_share_concern_and_loop_state_across_minimonitors.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2602: derive shadow concerns once, share the `L` loop state

## Context

Every minimonitor parses every listed shadow's capture on every tick and keeps
its own stale verdict, so N minimonitors repeat the work and can disagree (a
freshly started one has no retained verdict). The `L` auto-recheck loop state
exists only in the minimonitor that armed it. This change derives the concern
count and stale verdict once, in the shared producer, publishes the loop state
through a pane option the producer already lists, and shows `∞` plus one status
glyph on every minimonitor's agent rows.

t2352 (frozen badge) has landed; its pattern is reused: the producer stamps
`PaneSnapshot`, an optional record member carries it, clients only render.

## Decisions

- **Producer layer = `TmuxMonitor`** (`monitor_core.py`). The status server and
  the in-process fallback both commit through it, so one derivation serves both.
- **Parsing runs off the event loop**, in the existing `_classify_batch` hop.
  The commit only applies the transition rule and the block-age compare.
- **No local derivation in clients.** The client refuses a server with another
  framework version, so a missing member means an older server in a dev checkout.
  The row then shows a yellow `?` (never a bare `◆`, which reads as "no concerns
  yet").
- **Loop state unknown is visible and differs from off.** `""` (off) renders
  nothing, byte-identical to today. `None` (the producer reported no loop state)
  renders one yellow `-`, for example `◆2-`. It is not a bare `∞`, which would
  look armed, nor `?`, which after `◆` already means an unreadable block. `∞?`
  stays "armed, with a status this version does not know".
- **A dispatch is not a landing.** `if-shell` answers 0 even when its guard
  skipped the write, so the publisher trusts only what it reads back from the
  pane.
- **Loop mark validation is the producer's.** The option names its owner
  process and its followed pane; the producer drops a value whose owner is gone
  or whose followed pane is not the shadow's current target.
- **Last successful publication wins.** With two armed minimonitors on one
  shadow, a real state change may replace the other's value. A retry or repair
  never replaces a live foreign owner. No election, lease or controller limit.
- **Row tolerance is per project.** It uses the refresh interval of the project
  the row belongs to, never the server's global (minimum) tick interval.
- **Display only.** Nothing reads the published state to arm, disarm or drive.
- `ait monitor` keeps its `◆!`; adopting the published tally is t1448.

## Implementation

### Pre-phase (risk mitigations)

**pin_row_verdicts_before_move.** Before any code moves, add
`tests/test_shadow_concern_producer.py` with one case table: the transition
cases of `tests/test_monitor_shadow_status.py` plus every
`tests/data/concern_wrap/*.raw` golden at its width, each with fresh, stale and
unknown last-change. Run it against today's `MiniMonitorApp._shadow_concern_mark`
and record the expected `(char, style)` literals. Step 2 re-points the same table
at the producer; the literals must not change.

### 1. New leaf module `monitor/shadow_status.py`

Pure, stdlib plus `concern_parser` and `lib/monitor_marker`; no `monitor_core`
import (core imports it).

- Move `_ConcernRowRecord` and `_next_concern_row_record` here from
  `minimonitor_app.py`, rules and docstring unchanged, as `ConcernRowRecord` /
  `next_concern_row_record`.
- `ShadowConcerns(tally, stale)`: what a snapshot carries. `tally=None` means
  "no complete block"; a `None` `ShadowConcerns` means "not known".
- `freshness_epsilon(refresh_seconds) -> max(2.0, float(refresh_seconds))`: the
  one definition of the tolerance.
- `normalize_refresh_seconds(value)`: the value rule now inside
  `status_server.refresh_seconds_of`, moved here so the server and `TmuxMonitor`
  accept the same values.
- Loop-state codec for the option value
  `1|<status>|<followed pane>|<pid>.<start>`:
  - `format_loop_state(status, followed, owner)`, `own_loop_owner()`.
  - `read_loop_state(value, bound_to) -> str`: the status, or `""` for an empty
    or malformed value, a followed pane other than `bound_to`, or a dead owner.
    A well-formed status this version does not know (`[a-z_]{1,32}`) passes
    through, to be rendered as unknown.
  - Owner check: `pid` in `1..2**31-1` (avoids the `os.kill` overflow t2396
    describes) and exists. On Linux one read of `/proc/<pid>/stat` must also give
    the same start time and a live state: `Z`, `X` and `x` are dead, so an exited
    but unreaped owner is rejected. Fields are split after the last `)`.
    Elsewhere `<start>` is `-` and only existence is checked; the residual (a
    reused or unreaped pid) is documented.

### 2. Producer: concerns (`monitor_core.py`)

- `ClassifyResult` gains `concerns: RawConcernView | None = None`. A helper used
  by `_classify_batch` and `refresh_shadow_snapshot` fills it with
  `read_raw_concerns(content, pane.width)` only when `pane.shadow_target` is set,
  fail-closed to `None`.
- `PaneSnapshot` gains `shadow_concerns: ShadowConcerns | None = None`.
- `TmuxMonitor` gains `refresh_seconds` (constructor keyword, default 3,
  normalized). `SESSION_CONFIG_KEYS` gains `"refresh_seconds"`, and the row
  tolerance is `freshness_epsilon(self._cfg(session, "refresh_seconds"))`:
  the project's interval, else the instance's.
- `_shadow_reviews`, keyed by followed pane id, retains for each shadow its pane
  id, last `RawConcernView`, width evidence and `ConcernRowRecord`.
- `_judge_shadow_concerns(key)` compares the retained view with
  `get_last_change_wall(key)`, applies `next_concern_row_record` and replaces the
  published snapshot's `shadow_concerns` (`dataclasses.replace`). It never parses
  the capture again. It runs wherever either side changes:
  - `commit_snapshots`: every merged shadow, after the agent panes' bookkeeping,
    including the branch that keeps a newer fast read;
  - `_merge_shadow_snapshot`: after its guards;
  - `commit_snapshot` and the sync `_finalize_capture`: after an agent pane's
    bookkeeping, so an agent-only refresh can turn its shadow stale at once.
- **Duplicate shadows.** `commit_snapshots` determines the newest bound pane per
  followed pane before looking at capture results, from this generation's shadow
  evidence (else from the batch), the same rule as `published_shadow`. When the
  published record is an older duplicate, its `shadow_concerns` and
  `pane.shadow_loop` are both `None` (unknown), and the newest pane's retained
  review is left untouched for its next good capture. `_merge_shadow_snapshot`
  applies the same check.
- Retention matches today: a review survives a tick whose shadow capture failed,
  and is dropped once its followed pane is not a live (non-parked, non-frozen)
  agent of the batch. Such a key gets `shadow_concerns=None`.
- The "prior snapshot is newer" branch keeps its content but takes `shadow_loop`
  from this tick's discovery. Without that, repeated fast refreshes could hold an
  old loop state indefinitely.

### 3. Producer: loop state (`monitor_core.py`)

- `SHADOW_LOOP_OPTION = "@aitask_shadow_loop"`. Append it as field 18 of
  `_LIST_PANES_FORMAT` and add 18 to `_LIST_PANES_ARITIES` in the same edit.
- `TmuxPaneInfo.shadow_loop: str | None = None`. The shadow branch of
  `_parse_list_panes` sets `read_loop_state(parts[17], bound_to)`, or `None` for
  a shorter legacy record.
- The write helper takes an optional `replacing` value for retries and repairs.
  Its guard then also requires the option to still hold exactly what was read
  (empty, ours, or a dead owner's), so a competing write in between is not lost.
- Three async helpers next to `refresh_shadow_phase_stamp_async`, never raising.
  The two writers return only "dispatched", as the phase stamp does:
  - `write_shadow_loop_state_async(monitor, shadow, followed, value)`: `if-shell`
    on `shadow_binding_condition(followed)`, as the phase stamp does.
  - `clear_shadow_loop_state_async(monitor, shadow, owner)`: unset guarded by
    `#{m:*|<owner>,#{@aitask_shadow_loop}}`, so a minimonitor clears only its own
    value, even after the shadow was re-bound.
  - `read_shadow_loop_state_async(monitor, shadow)`: `display-message -p` of
    `#{pane_id}`, the shadow target and the raw loop value. It tells apart
    "vanished" (empty pane id), "read" and "unreadable" (failed call).

### 4. Wire (`status_protocol.py`, `status_server.py`, `status_client.py`)

- Record member `shadow_concerns` (optional, nullable object): `state` (open
  string: `none`, `counted`, `unreadable`), `actionable`, `blocking`, `stale`
  (bool or null). An unknown `state` reads as `unreadable`.
- `pane` member `shadow_loop` (optional, nullable, at most 32 characters).
- Both are written on every shadow record and never on an agent record. A patch
  cannot remove a record member, so "not derived" is `null` and "off" is `""`.
- `pane_snapshot` rebuilds both; absent gives `None`. No `proto` bump.
- `ProjectConfigCache` adds the project's already-loaded `refresh_seconds` to the
  session config it publishes. Tick scheduling is unchanged. No client logic
  changes are expected.

### 5. Owner side (`review_loop.py`, `minimonitor_app.py`)

- `review_loop.published_status(ctrl, hold_reason) -> str | None`: `None` when
  disarmed, `delivering`, `fired`, `holding` (WAITING with a hold reason that has
  a banner), else `waiting`. Same precedence as the banner.
- `LoopStatePublisher` in new `monitor/shadow_loop_publisher.py`: holds the
  wanted `(shadow, followed, status)` and the panes that may carry our value.
  - `want(target)` is synchronous; one worker flushes. It clears any other pane
    first.
  - **A real transition** (changed status or target) dispatches one write, even
    over a foreign value.
  - **Confirm by read-back.** Every write or clear is followed by a read of the
    pane, with one of these results:
    - our exact value (for a clear: none of ours, or pane vanished): confirmed;
    - a live foreign owner: **yielded**, no retry;
    - anything else, an unreadable pane included: unconfirmed, retried next tick.
  - **Every retry and repair reads first.** It writes only over an empty value,
    our own, or one whose owner is dead, using the `replacing` guard.
  - **Reconcile afterwards.** `observe(status)` gets the producer's published
    `shadow_loop` on every tick. When it differs from the wanted status on 2
    consecutive ticks (one tick is normal stream lag), the publisher reads the
    pane and repairs under the rule above. This also resumes a yielded
    publication once the other owner is gone, because the producer then reports
    off. `None` is no evidence and triggers nothing.
  - A confirmed state that matches the producer costs no tmux call. `close()`
    clears with the same read-back, bounded to 1 s; owner validation covers a
    clear that fails.
- `_sync_loop_publication()` is called at the top of `_service_review_loop`
  (before the disarmed return, so a failed clear is retried), after its final
  banner update, right before `_fire_shadow_recheck` (this publishes
  `delivering`), on arm, on manual disarm and in `_loop_auto_disarm`. The pair is
  recorded at arm time and updated when the service resolves a shadow pane.
- `on_unmount` awaits `publisher.close()` before `close_control_client()`.

### 6. Rendering (`monitor_shared.py`, `minimonitor_app.py`)

- Beside `shadow_concern_mark`: `LOOP_GLYPH = "∞"`, `LOOP_STATUS_GLYPHS`
  (`waiting ·`, `delivering →`, `fired …`, `holding !`), and
  `format_loop_mark(status)`. It returns `""` for off, a yellow `-` for `None`,
  and `∞?` for an unknown status. `holding` and both unknown marks are yellow;
  the rest are unstyled.
- `format_shadow_glyph(..., loop="")` appends the mark after the concern cell,
  inside the `None` guard, so rows whose loop is known to be off stay byte-identical.
- `agent_line_legend()` gains an "Auto-recheck loop" block and the extra meaning
  of `?` (count not available this tick; if it stays, restart the status server),
  built from the same constants.
- `minimonitor_app.py`: remove `_concern_rows`, `_concern_row_state`,
  `_shadow_concern_mark` and the eviction in `_build_list_entries`; the row reads
  `shadow_snap.shadow_concerns` and `shadow_snap.pane.shadow_loop`. Pass
  `refresh_seconds` when building `TmuxMonitor`.
- `monitor_app.py`: pass `refresh_seconds` too. All four epsilon sites use
  `freshness_epsilon`.
- Row budget comment: prefix 11 with `◆`, a concern cell and the loop mark, so the
  name gets 12 cells, exactly `_MIN_NAME_CELLS`.

### 7. Fonts, fixtures, docs

- Add `∞ · → … !` evidence to `tests/data/font_coverage.json` and pin it in
  `tests/test_mark_glyphs_single_source.py`.
- Extend the synthetic scenario (a shadow with a tally and an armed loop) and
  regenerate `basic.jsonl` with `monitor_status_scenarios.py --write`.
- Docs: `shadow_agent.md` (concern cell moves to the producer; new "Published
  loop state" section), `monitor_status_protocol.md` (both tables, fixture
  table), and the minimonitor `reference.md` and `how-to.md` pages.

### Post-phase (risk mitigations)

**live_loop_mark_lifecycle.** Add `tests/test_shadow_loop_state_live.py` on a
private tmux socket (skips without tmux), using the isolation of
`tests/test_shadow_phase_stamp_guard_live.py`. It checks:

- a write is listed as field 18 and parsed;
- a write to a re-bound shadow does not land;
- a foreign owner's value is not cleared;
- the publisher treats a guard-skipped write (tmux exit 0) as unconfirmed, and
  confirms it once the shadow is bound to the followed pane again;
- a value removed behind the publisher's back is written again;
- a clear on a vanished pane ends as "vanished" and is not retried;
- an owner that exits removes the mark on the next listing, before its parent
  reaps it and after.

## Files to change

- `.aitask-scripts/monitor/shadow_status.py` (new)
- `.aitask-scripts/monitor/shadow_loop_publisher.py` (new)
- `.aitask-scripts/monitor/monitor_core.py`
- `.aitask-scripts/monitor/tmux_monitor.py`
- `.aitask-scripts/monitor/monitor_shared.py`
- `.aitask-scripts/monitor/monitor_app.py`
- `.aitask-scripts/monitor/minimonitor_app.py`
- `.aitask-scripts/monitor/review_loop.py`
- `.aitask-scripts/monitor/status_protocol.py`
- `.aitask-scripts/monitor/status_server.py`
- `aidocs/framework/shadow_agent.md`
- `aidocs/framework/monitor_status_protocol.md`
- `website/content/docs/tuis/minimonitor/reference.md`
- `website/content/docs/tuis/minimonitor/how-to.md`
- `tests/test_shadow_concern_producer.py` (new)
- `tests/test_shadow_loop_state.py` (new)
- `tests/test_shadow_loop_state_live.py` (new)
- `tests/test_monitor_shadow_status.py`
- `tests/test_minimonitor_row_budget.py`
- `tests/test_minimonitor_concern_action.py`
- `tests/test_minimonitor_concern_smoke.py`
- `tests/test_list_panes_arity_characterization.py`
- `tests/test_control_routed_explicit_targets.py`
- `tests/test_monitor_status_protocol.py`
- `tests/test_monitor_status_server.py`
- `tests/test_mark_glyphs_single_source.py`
- `tests/data/font_coverage.json`
- `tests/lib/monitor_status_scenarios.py`
- `tests/fixtures/monitor_status/basic.jsonl`

## Verification

- **One derivation:** with 1 and with 3 subscribers, a server tick calls
  `read_raw_concerns` once per shadow. A client that joins later shows the same
  verdict as one that saw the block go stale.
- **Verdict rules:** the pre-phase table passes unchanged against the producer. A
  failed shadow capture for one tick keeps a standing stale verdict.
- **Agent-only refresh:** a fresh block turns stale after a partial refresh of
  only the followed agent. The published shadow record carries the new verdict,
  the shadow is not captured and `read_raw_concerns` is not called. Repeated for
  the "newer fast read kept" branch.
- **Duplicate shadows:** two shadows on one agent, and the newest one's capture
  fails: the row shows unknown count and loop state, never the older pane's. The
  next good capture restores the newest pane's verdict, including a retained
  stale one. Run through the server and the in-process fallback.
- **Mixed projects:** project A (10 s) and B (1 s) on one server, with an agent
  change 5 s after A's block: A stays fresh while the server still ticks at 1 s,
  and the same case in B is stale. A fallback instance configured like A gives
  the same row as the server. `test_only_monitor_keys_reach_the_producer` now
  expects `refresh_seconds` to be published.
- **Loop state:** each controller state maps to its glyph pair. Owner death,
  normal exit, auto-disarm and a re-bound shadow each remove the mark.
- **Publisher regression test** (`tests/test_shadow_loop_state.py`): a fake tmux
  returns 0 for `if-shell` without applying it. The publisher must stay
  unconfirmed, retry on the next tick and confirm only after the value is really
  there. The same holds for a skipped clear, an overwritten value and an
  unreadable pane. A control that trusts the exit status must fail this test. One
  stale stream tick causes no write; a confirmed, unchanged state sends nothing.
- **Two publishers:** both armed on one shadow, the last transition is shown and
  the write count stays constant over 20 further ticks. An unconfirmed write whose
  read-back finds the other owner is not retried. A foreign write landing between
  the read and the repair survives. After the other owner exits, the remaining one
  publishes again.
- **Zombie owner:** a forked child that exited but was not reaped reads as off.
- **Unknown values:** a missing member shows a yellow `?` for concerns and a yellow `-`
  for the loop, while an explicit off shows nothing; an
  unknown loop status shows `∞?`; a legacy 17-field listing still yields agents.
- **Parity:** the server route and the in-process fallback render identical rows
  from the same panes and equivalent project configuration.
- **Width:** composited strip of the longest-prefix armed row at width 40 stays
  on one line with a 12-cell name.
- **Suites:** focused files first, then `bash tests/run_all_python_tests.sh` and
  the shell tests that touch the listing (`test_multi_agent_window_substrate.sh`,
  `test_multi_session_monitor.sh`, `test_no_raw_tmux.sh`, `test_shadow_*.sh`),
  independent parts in parallel.
- **Docs:** `python3 check_links.py --build` in `website/`.

## Known limits

- In the in-process fallback, rows of *other* projects use this instance's
  interval, because only the server publishes per-session configuration. The
  server uses each project's own.

## Coordination

- The worktree holds another session's uncommitted changes. None are in the files
  above; commit by explicit path only.
- t2396 and t2431 are marked Implementing and name `monitor_core.py` /
  `minimonitor_app.py`. Check for live edits before touching those files.
- After landing, offer notes to t2038_2 (Go server members and field 18), t1159_6
  (reuse `format_loop_mark`), t1448 (published tally) and t2485.

Cleanup, commit and archival follow **Step 9 (Post-Implementation)** of the task
workflow.

## Risk

### Code-health risk: medium
- Moving the retained-verdict rules into the producer could change what a row shows today · severity: medium · → mitigation: inline pre-phase pin_row_verdicts_before_move
- The pane listing format is central: a missed arity makes every monitor show no agents · severity: medium · → mitigation: none separate; step 3 changes both together and the existing arity characterization test pins it
- Verdicts are re-judged on several commit paths; a missed one would leave a row outdated until the next full tick · severity: low · → mitigation: none separate; one helper does the judging and the agent-only refresh test covers it

### Goal-achievement risk: low
- The mark relies on real tmux behaviour (guarded writes, clears on vanished panes, owner death) that mocks cannot prove · severity: medium · → mitigation: inline post-phase live_loop_mark_lifecycle

### Planned mitigations
- timing: pre-phase | name: pin_row_verdicts_before_move | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: changed row verdicts after the move | desc: Record today's concern cell for every transition case and golden capture, then require the producer to match
- timing: post-phase | name: live_loop_mark_lifecycle | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: real tmux behaviour behind the loop mark | desc: Private-socket tmux test of guarded write, re-bind, foreign clear, vanished pane and owner kill

## Final Implementation Notes
- **Actual work done:** All seven steps and both inline mitigations. The concern
  verdict is derived in `TmuxMonitor` and served as `shadow_concerns`; the loop
  state travels through `@aitask_shadow_loop` (listing field 18) as `shadow_loop`;
  minimonitor rows only draw both. The pinned verdict table (12 sequences, 50
  golden captures) passes unchanged against the producer.
- **Deviations from plan:**
  - The publisher's per-tick call is `tick(observed)`, not `observe(status)`: one
    call both retries what is unconfirmed and compares with the producer.
  - `_merge_shadow_snapshot` keeps the loop state of the record it replaces, so a
    fast read cannot bring back a state older than a full refresh that landed
    during its capture.
  - The publisher is created once per app, not per monitor, so replacing the monitor
    does not forget a pane that still carries this minimonitor's value.
  - `status_client.py`, `test_minimonitor_concern_action.py`,
    `test_minimonitor_concern_smoke.py` and `test_monitor_status_protocol.py`
    needed no change.
- **Files added during implementation:** `tests/tools/regen_font_coverage.py`
- **Issues encountered:** The row tests used a fake monitor with `last_change` only;
  they now run a real producer over scripted captures, so they test the derivation
  and not a copy of it.
- **Key decisions:** The writers report "dispatched" only, and the publisher is the
  single place that decides whether a state landed. Six mutants (agent-only
  re-judge, duplicate-shadow loop state, per-project tolerance, zombie owner,
  compare-and-set repair, fast-read loop state) each fail a named test.
- **Upstream defects identified:** None
- **Documentation review:** minimonitor `reference.md` and `how-to.md`: level ok,
  prose ok, claims ok, no reader test (not beginner pages).
  `aidocs/framework/shadow_agent.md` and `monitor_status_protocol.md`: prose ok,
  claims ok; one finding each (no `depth` field), left as it is because pages under
  `aidocs/framework` carry no site frontmatter. No page was deleted or renamed.
