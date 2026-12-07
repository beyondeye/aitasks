---
Task: t2432_share_minimonitor_key_hints_mode.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2432 — Share the minimonitor key-hint band mode across the tmux server

## Context

`x` collapses/expands the minimonitor key-hint band only in the pane where it is
pressed (`action_toggle_key_hints`, `.aitask-scripts/monitor/minimonitor_app.py`
~2065). The mode is persisted to `userconfig.yaml` (`minimonitor_key_hints`), so
NEW minimonitors inherit it, but running ones never follow. t2418 already shares
the status/phase filter through the server option `@aitask_minimonitor_filter`
with a read worker + publisher worker + gen/seq staleness machinery that lives
inline in `MiniMonitorApp`. This task extracts that machinery into one small
helper and uses it for both the filter and a new key-hint option, so `x` in one
pane collapses/expands every RUNNING minimonitor on the server at its first
refresh after the write has reached tmux, and a later minimonitor starts in the shared mode.

## Coordination (shared files — handoff before the first overlapping edit)

Files this plan edits that other live tasks also own:

| file | other task | state |
|---|---|---|
| `.aitask-scripts/monitor/minimonitor_app.py` | t2426 (Implementing) | **uncommitted hunks now** (`closes_current_pane` import ~92, kill decision ~4807) |
| same file | t2427 (Implementing since 2026-12-04, no hunks in tree) | touchpoints: `_STATUS_FILTERS`, `_build_list_entries` |
| `tests/test_minimonitor_shared_filter.py` | t2427 | touchpoint: the every-stop loop (~218) |
| `website/content/docs/tuis/minimonitor/reference.md`, `how-to.md` | t2427 | touchpoints: "List filter" / "How to Filter the List…" |

A clean-vs-HEAD check cannot serialize two sessions that both start from a clean
tree, and separate worktrees are not available under the `fast` profile
(`create_worktree: false`; the merge broker gates on the whole checkout). So the
order is agreed explicitly:

1. **Readiness is decided at the planning Checkpoint** (the result goes inside
   the question text). Required before ANY edit of the four files above:
   - t2426: its hunks have landed — `git show
     HEAD:.aitask-scripts/monitor/minimonitor_app.py | grep -qF
     closes_current_pane` AND `git diff --quiet HEAD -- <file>` — or t2426 is
     Done/archived.
   - t2427: a **confirmed** handoff — either t2427's changes have landed (it is
     Done/archived), OR the user confirms in chat that t2427's session is
     **paused** (not running, will not edit until t2432 has committed). Choosing
     an order is not enough, and a note is not a handoff: `ait note` only commits
     an advisory note (at review time endpoint resolution returned
     `LIVE_NONE:agent_unknown`), it delivers nothing and acknowledges no pause.
     After a confirmed pause, still send t2427 an informational note (`./ait
     note 2427 --from 2432`) so that when it resumes it starts from t2432's
     landed commit (stop names it uses are unchanged; the share state moves to
     `SharedServerOption`).
   - If neither condition holds, the Checkpoint answer is "Approve and stop
     here" (or wait for t2427 to land) — do not start overlapping edits. The
     non-overlapping work (Work order 2) still must not start before approval,
     so nothing is half-done when stopping.
2. **Work order:** non-overlapping work first (new helper module, new test
   files, `aidocs/framework/tmux_gateway.md`, `aidocs/framework/monitor_status_protocol.md`),
   then the four shared files.
3. **Write guard per shared file (last-accepted-state chain):** `begin` — `git
   diff --quiet HEAD -- P` immediately before my first write; `accept` — record
   sha256 after each of my writes; `check` — before every later write and before
   the commit: sha unchanged, `git rev-parse HEAD:P` unchanged, `git diff
   --cached --quiet -- P`. Any `check` failure = another writer touched the
   file → **stop and ask**.
4. **Mixed-file stop condition:** if at commit time any file I am committing
   carries hunks that are not mine, **stop and ask**. Never fall back to
   selective staging followed by `git commit -- <path>` — a pathspec commit
   takes the working-tree contents and ignores the staged selection.
5. At Step 8e also note t2421 / t2423 (Ready): the share state moved into
   `SharedServerOption` (`app._filter_share`), the read tail is
   `_on_shared_filter_read`, `_adopt_shared_filter` is unchanged, line numbers
   shifted.

## Implementation

### Pre-phase (risk mitigations)
1. [baseline_minimonitor_suites] Before any edit, run the five EXISTING suites
   individually — `tests/test_minimonitor_shared_filter.py`,
   `tests/test_minimonitor_shared_filter_live.py`,
   `tests/test_minimonitor_key_hints_modes.py`,
   `tests/test_minimonitor_top_chrome_render.py`,
   `tests/test_minimonitor_filter_and_jump.py` — and record per-file pass/fail
   counts plus failing test names in the plan's Final Implementation Notes. A
   post-change failure in these files is attributed to this task only if it is
   not in this baseline. (The two new key-hint files have no baseline; they are
   new and must pass.)

### 1. New helper `.aitask-scripts/monitor/shared_server_option.py`

`class SharedServerOption` — one server-scoped tmux user option shared by every
minimonitor; the mechanics lifted verbatim from t2418:

- `__init__(app, option, validate, *, read_group, publish_group, on_value,
  on_publish_failed, on_answered=None)`. Every app access is late-bound at call
  time (`app._monitor`, `app.run_worker`), and callbacks are lambdas that look up
  the app method at call time, so tests that patch `app.run_worker`,
  `app._on_filter_publish_failed`, `app._adopt_shared_filter` on the instance
  keep working.
- State (instance attrs): `seen`, `gen`, `publishing`, `want`, `want_seq`,
  `change_seq`, `shared_seq`, `read_inflight`.
- `publish(value)`: `gen += 1; change_seq += 1; want = value; want_seq =
  change_seq; _kick_publish()` — absolute values only.
- `_kick_publish()` / `async _publish_loop()`: exactly today's
  `_kick_filter_publish` / `_publish_filter_loop` (one writer, newest-wins by
  change number, `set-option -s <option> <value>` via
  `monitor.tmux_run_async(..., timeout=2)`, `seen`/`shared_seq` on success,
  `gen += 1` in `finally`; a launcher that cannot start closes the coroutine,
  clears `publishing`, and fails).
- `_publish_failed(reason)`: generic reconciliation (`seen = None; gen += 1`),
  then `on_publish_failed(reason)` (which only logs/notifies).
- `kick_read()` / `async _read()`: today's `_kick_shared_filter_read` /
  `_read_shared_filter` generic part — skip while a read is out or a publish is
  in flight; `show-options -sqv <option>`; drop on rc≠0, on `gen` moved, or while
  publishing; `value = validate(out)`; **`None` = not set / unknown → ignore**;
  unchanged vs `seen` → ignore; else `seen = value; on_value(value)`. `finally`:
  clear `read_inflight`; if tmux answered, `on_answered()`.
- `newest_shared()`: `shared_seq == change_seq` (quit's check).

Separate reads per option (not one combined `show-options -s` call): each keeps
the verified "unset = rc 0, empty" `-sqv` semantics the live test pins, needs no
parsing of tmux's quoting, and keeps each option's gen check independent. Cost is
one extra off-input-path read per refresh tick (default 3 s), skipped while one is
in flight.

### 2. Filter refactored onto the helper (minimonitor_app.py, after the handoff)

- Import `SharedServerOption`; `_filter_share` as a `functools.cached_property`
  (lazily built, so `__new__`-built test apps still work) with groups
  `mini-filter-read` / `mini-filter-share`, `on_value=_on_shared_filter_read`,
  `on_publish_failed=_on_filter_publish_failed`,
  `on_answered=_resolve_filter_sync`.
- Remove class attrs `_shared_filter_seen`, `_filter_share_gen`,
  `_filter_publishing`, `_filter_publish_want(_seq)`, `_filter_read_inflight`,
  `_filter_change_seq`, `_filter_shared_seq`; keep the filter-specific ones
  (`_filter_synced`, `_filter_pending_steps`, `_filter_sync_timer`,
  `_filter_request_seq`, `_quit_*`). Rewrite the comment block to point at the
  helper.
- `_step_status_filter`: the five share lines → `self._filter_share.publish(new)`.
- Delete `_kick_filter_publish`, `_publish_filter_loop`, `_read_shared_filter`;
  `_kick_shared_filter_read()` → `self._filter_share.kick_read()`.
- New `_on_shared_filter_read(value)`: today's read tail (equal to
  `_status_filter` → return; queued step pre-sync → set silently; else
  `_adopt_shared_filter`).
- `_on_filter_publish_failed`: log + warning only (reset moved to helper).
- `_filter_share_outstanding` / `_quit_when_filter_shared`: use
  `_filter_share.publishing` and `_filter_share.newest_shared()`.
- Every t2418 guarantee (first-read gate, `q` wait, adoption as navigation) stays
  filter-specific and unchanged.

### 3. Key-hint mode shared (minimonitor_app.py)

- `MINIMONITOR_KEY_HINTS_OPTION = "@aitask_minimonitor_key_hints"`;
  `_validate_shared_key_hints(raw) -> str | None`: stripped value if in
  `("collapsed", "full")`, else `None` (unset/empty/garbage = not set).
- Comment stating precedence: the server option is the live value when set;
  `userconfig.yaml` is the startup/cross-restart default when unset; `x` writes
  both; adopting a peer's value never writes userconfig (a repo-B pane must not
  rewrite repo A's default, and N panes must not all write the file).
- **Startup display (accepted, per the task's design decision 5 — no first-read
  gate):** `compose` renders the saved userconfig default; the first shared read
  runs from the first refresh tick, so a new minimonitor can show its saved
  default briefly (until that read answers, typically one tick) before switching
  to the server's mode. Stated in the code comment and in the reference doc, and
  pinned by a startup test.
- `_key_hints_share` cached_property: groups `mini-hints-read` /
  `mini-hints-share`, `on_value=_on_shared_key_hints_read`,
  `on_publish_failed=_on_key_hints_publish_failed`, no first-read gate.
- `_refresh_data`: kick `self._key_hints_share.kick_read()` next to the filter
  kick.
- `action_toggle_key_hints`: compute and apply the new mode locally as today,
  then `if self._monitor is not None: self._key_hints_share.publish("collapsed"
  if collapsed else "full")` (no tmux server → nothing to share, no warning —
  keeps `test_toggle_with_a_malformed_config_still_collapses_and_warns` at one
  note), then the userconfig write unchanged.
- **Propagation timing (stated in the code comment and docs):** `x` launches an
  asynchronous write; a peer adopts the new mode on its first refresh whose read
  is issued after that write has reached tmux — a read issued earlier still sees
  the old value. In practice that is within one refresh interval of the write
  landing.
- `_on_shared_key_hints_read(value)`: `collapsed = value == "collapsed"`; if it
  differs from `_hints_collapsed()`, `_adopt_shared_key_hints(collapsed)`.
- `_adopt_shared_key_hints(collapsed)`: set `_key_hints_collapsed`,
  `_sync_key_hints_text()` (suppress `NoMatches`), `_schedule_short_mode_refresh()`.
  No list refresh, no toast, no userconfig.
- `_on_key_hints_publish_failed(reason)`: log + one warning "Key-hint mode could
  not be shared with the other minimonitors"; local mode kept; next read
  reconciles (adopts the server's value if it holds one).

### 4. Tests

**Userconfig isolation (every test that can reach `action_toggle_key_hints`):**
`userconfig_persist._userconfig_path()` resolves `$TASK_DIR` (default
`./aitasks`) relative to the cwd. The new unit and live files use the
`_Workspace` pattern from `tests/test_minimonitor_key_hints_modes.py`: a
`tempfile.TemporaryDirectory` with `aitasks/metadata/userconfig.yaml`, `chdir`
into it, `TASK_DIR` pointed at it, both restored in `tearDown`. Each file also
asserts that the scratch `userconfig.yaml` is the one written (read it back), so a
leak to the repo's file would show as a missing write. (The unit file
additionally records calls through a wrapper around the real setter, to count
writes.)

- `tests/test_minimonitor_shared_filter.py`: mechanical renames only —
  `app._shared_filter_seen` → `app._filter_share.seen`, `app._filter_publishing`
  → `app._filter_share.publishing`, `app._filter_read_inflight` →
  `app._filter_share.read_inflight`. The negative control `_UnguardedHost` pins
  the generation on the helper instead of the app: an `_UnguardedShare` subclass
  with `gen = property(lambda s: 0, lambda s, v: None)`, installed via
  `self._filter_share.__class__ = _UnguardedShare` in `__init__`. Assertions
  unchanged. (The stub store raises on the hints read; the hints reader treats
  that as "no information", and `show_calls` only counts filter reads.)
- New `tests/test_minimonitor_shared_key_hints.py` on `F._Host` with a
  dict-backed two-option store (per-verb gates, per-write rcs):
  1. **two RUNNING instances, one store**: boot A and B (both full), tick both;
     press `x` in A; **wait until the write has landed** (A's
     `_key_hints_share.publishing` is False, `newest_shared()` is True, and the
     store holds `collapsed`); then exactly ONE tick of B → B's rendered band is
     collapsed (widget text = collapsed line, `collapsed` class, band region
     height 1). `x` again in A, same landing wait, one tick of B → full again.
     B wrote no userconfig.
  2. a peer's `collapsed` / `full` is adopted: band text, `collapsed` class,
     `_schedule_short_mode_refresh` called, no toast, no userconfig write;
  3. `x` publishes the absolute value (`collapsed` then `full`) and writes
     userconfig each time;
  4. garbage/unset values (`None`, `""`, `"  "`, `"bogus"`, `"a\tb"`,
     `"Collapsed"`) leave the local mode alone, from both starting modes;
  5. stale read dropped: read issued holding `full`, `x` publishes `collapsed`,
     read released → stays collapsed, no adoption; **negative control** with the
     gen pinned → the stale `full` is adopted;
  6. failed publish: one warning, local mode kept; next tick adopts the server's
     value when set, keeps local when unset;
  7. startup: before the first read the band shows the saved default (accepted,
     see §3); server unset → still the saved default after the first tick;
     server set → the server's mode after the first tick;
  8. filter and hint shares are independent (a hint write never touches the
     filter option and vice versa).
  Running two apps at once: each app runs `run_test` in its own asyncio task
  (`asyncio.gather`, so each task has its own context and active-app
  contextvar), coordinated by `asyncio.Event`s. Verify this first; if Textual
  cannot host two `run_test` apps in one loop, fall back to running A as the
  real app and driving A's `x` through its action in a second task without
  `run_test` (the publish path needs no DOM — `_sync_key_hints_text` is
  `NoMatches`-guarded), and record the fallback in the notes.
- New `tests/test_minimonitor_shared_key_hints_live.py` (private tmux server and
  short `TMUX_TMPDIR`, as the filter live test; scratch userconfig as above):
  option semantics (unset → `(0, "")` → `None`; a write by one client read back
  by another); then **both apps started before the press**, each wired to its
  own real `TmuxMonitor` on the private server (option calls routed to the real
  `tmux_run_async`): A presses `x`; wait until A's publish has finished with
  `newest_shared()` True AND a third client's `show-options -sqv` reads
  `collapsed` (the write is on the server); then exactly ONE refresh tick of the
  already-running B → B's rendered band is collapsed. `x` again, same landing
  wait, one tick → B full. A separate startup case boots a third app while the server holds
  `collapsed` and asserts saved default before the first read, collapsed after
  it.

### 5. Docs

- `website/content/docs/tuis/minimonitor/how-to.md` ("How to Collapse the Key
  Hints…") and `reference.md` ("Key hints") — edited only after the t2427
  handoff: mode shared live by every minimonitor on the tmux server (the others
  follow at their first refresh after the change has reached the tmux server); userconfig.yaml is the default a minimonitor
  starts with when the server holds no value, and it may show that default
  briefly before its first read; the server's value is lost when the server
  exits; the warning when a change cannot be shared.
- `aidocs/framework/tmux_gateway.md` (server-options paragraph) and
  `aidocs/framework/monitor_status_protocol.md` (client view state bullet): add
  `@aitask_minimonitor_key_hints` next to the filter option.
- `cd website && python3 check_links.py --build`.

### Post-phase (risk mitigations)
1. [helper_gen_mutant] Copy BOTH `tests/` and `.aitask-scripts/` into one
   scratch root (the filter fixture prepends `<repo>/.aitask-scripts…` computed
   from its own `__file__`, so the copied tests then import the copied code).
   In the copy, make `SharedServerOption._read`'s `gen != self.gen` check a
   no-op. Run, from the scratch root, only the assertions that detect stale
   adoption: `StaleReadRaceTests.test_a_stale_read_never_reverts_the_keypress`
   (filter) and the key-hint stale-read test (§4 test 5, non-control). A runner
   prints `monitor.shared_server_option.__file__` and asserts it lies under the
   scratch root before running. Both tests must FAIL on the mutant and PASS on
   the real tree. (`test_a_keypress_is_handled_while_a_read_is_blocked` is not
   used: it asserts before the stale reply is released.) Record results in Final
   Implementation Notes.

### 6. Commit

Code commit by path: `enhancement: Share the minimonitor key-hint mode across
instances (t2432)`, naming only my files, after the write-guard `check` passes
for every shared file. Mixed file → stop and ask (Coordination 4).

## Verification

- The five baselined suites plus the two new files, each run directly; compare
  against the pre-phase baseline.
- `bash tests/run_all_python_tests.sh` (whole suite, `set -o pipefail`); read the
  last-line verdict.
- `cd website && python3 check_links.py --build`.
- Mutant check: post-phase `helper_gen_mutant`.

Step 9 (Post-Implementation): archival via the standard workflow.

## Risk

### Code-health risk: medium
- Moving t2418's race-guarded share state (stale-read discard, failure reconciliation, quit's newest-change check) into a helper could silently drop a guarantee · severity: low (residual — addressed by inline pre-phase baseline_minimonitor_suites and inline post-phase helper_gen_mutant) · → mitigation: inline pre-phase baseline_minimonitor_suites; inline post-phase helper_gen_mutant
- Shared-file collision: t2426 has uncommitted hunks in minimonitor_app.py and t2427 (in flight) owns minimonitor_app.py, test_minimonitor_shared_filter.py and both minimonitor doc pages · severity: medium · → mitigation: handled by the Coordination section (confirmed handoff — t2427 landed or its session confirmed paused — before the first overlapping edit, write-guard chain, mixed-file stop)
- One extra off-input-path tmux read per tick per minimonitor; existing stubbed tests see that call fail and treat it as "no information" · severity: low · → mitigation: none
- A test reaching the real `x` action could overwrite the developer's saved mode · severity: low (residual — scratch TASK_DIR/cwd in every new test file, §4) · → mitigation: none

### Goal-achievement risk: low
- Two `run_test` apps in one event loop may not be supported by Textual; the fallback drives A's action without its own `run_test` · severity: low · → mitigation: none (fallback stated in §4)
- A new minimonitor shows its saved default until its first shared read (accepted per design decision 5) · severity: low · → mitigation: none (documented and tested)
- Separate per-option reads instead of the task's "ideally one combined read" · severity: low · → mitigation: none (rationale in step 1)

### Planned mitigations
- timing: pre-phase | name: baseline_minimonitor_suites | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: refactor drops a t2418 guarantee | desc: record per-file pass/fail of the minimonitor suites before any edit
- timing: post-phase | name: helper_gen_mutant | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: refactor drops a t2418 guarantee | desc: gen-check mutant in a scratch copy must fail the stale-read tests; real tree passes

## Final Implementation Notes

- **Actual work done:** as planned. New `.aitask-scripts/monitor/shared_server_option.py` (`SharedServerOption`: publisher worker, reader worker, gen/seq staleness, publish-failure reconciliation, caller-supplied validation). `minimonitor_app.py`: the filter's inline share state and workers replaced by `_filter_share` (cached_property); the filter-specific parts (first-read gate, quit wait, adoption as navigation) unchanged and now hooked in through `_on_shared_filter_read` / `_on_filter_publish_failed` / `_resolve_filter_sync`. New `MINIMONITOR_KEY_HINTS_OPTION` / `_validate_shared_key_hints` / `_key_hints_share`; `x` publishes the absolute mode (only when a monitor exists) and still writes userconfig; adoption (`_adopt_shared_key_hints`) re-lays out the band only. Docs: minimonitor how-to + reference ("Key hints"), `aidocs/framework/tmux_gateway.md`, `aidocs/framework/monitor_status_protocol.md`.
- **Coordination:** t2426 had landed (archived) before the first edit of `minimonitor_app.py`. t2427: the user confirmed at the Checkpoint that its session is paused; an informational note was sent to t2427 before the first shared edit. Every shared file went through the last-accepted-state write guard (begin clean vs HEAD, sha recorded after each write, checked before later writes).
- **Pre-phase baseline_minimonitor_suites (before any edit):** test_minimonitor_shared_filter 36 passed; test_minimonitor_shared_filter_live 4 passed; test_minimonitor_key_hints_modes 28 passed; test_minimonitor_top_chrome_render 35 passed; test_minimonitor_filter_and_jump 26 passed. After the change: identical counts, all pass.
- **New tests:** test_minimonitor_shared_key_hints.py 13 passed (incl. two RUNNING `run_test` apps in one loop, each in its own asyncio task — the planned fallback was not needed); test_minimonitor_shared_key_hints_live.py 4 passed (real private tmux server, two running apps on separate clients, write-landed wait then one tick).
- **Post-phase helper_gen_mutant:** scratch copy of `tests/` + `.aitask-scripts/` with the `gen != self.gen` check removed; runner asserted the helper loaded from the scratch root. Mutant: `StaleReadRaceTests.test_a_stale_read_never_reverts_the_keypress` FAILED (adopted `['all', 'active']`) and the key-hint `StaleReadTests.test_a_stale_read_never_reverts_the_keypress` FAILED (adopted `[False]`). Real tree: both PASS.
- **Deviations from plan:** none in design. The filter test file needed only the planned renames plus the `_UnguardedShare` negative-control swap. One addition: `tests/test_control_routed_explicit_targets.py` (t2051 audit) already failed at HEAD on t2418's untargeted `set-option -s` / `show-options -sqv` literals (verified by scanning HEAD's `minimonitor_app.py`); the refactor moved them into `shared_server_option.py`. Fixed here by adding both verbs to `TARGET_FREE` (required flags `-s` / `-sqv`: server options belong to the server, no session to name) plus a self-control test that `-g` variants are still flagged.
- **Full suite (`run_all_python_tests.sh`):** FAILED with 5 failures; 2 were the audit above (now 12/12 pass). The other 3 are unrelated to this task's files and fail at HEAD (see Upstream defects).
- **Issues encountered:** none beyond a test-harness slip (a sync lambda awaited) fixed while writing the new file.
- **Key decisions:** separate per-option `-sqv` reads instead of one combined read; adoption of the key-hint mode never writes userconfig; `x` without a tmux monitor publishes nothing (no warning).
- **Documentation review:** website/content/docs/tuis/minimonitor/how-to.md level=ok prose=ok reader=not-run(not-beginner) claims=ok; website/content/docs/tuis/minimonitor/reference.md level=ok prose=ok reader=not-run(not-beginner) claims=ok; aidocs/framework/tmux_gateway.md and aidocs/framework/monitor_status_protocol.md level=findings:1 (no `depth` field — left as is, aidocs are outside the site's reader-level model) prose=ok reader=not-run(untagged) claims=ok. One claim corrected during review: monitor_status_protocol.md said adoption "triggers no refresh at all"; it queues a layout pass, so it now says it starts no data refresh (no scan, no capture). Five other dirty doc paths (sitrep/shadow) were excluded from scope by the user.
- **Upstream defects identified:**
  - tests/test_repick_context.py:741 — SweepTests.test_failed_rollback_leaves_the_entry_ineligible fails deterministically (staging dir never removed) since t2392_1 (ce88e12f0)
  - tests/test_shadow_disposition_surfaces.py:142 — SITES anchor '### Review the implementation' matches 0 headings in website/content/docs/workflows/shadow-agent.md
  - tests/test_metadata_writer_inventory.py:377 — .aitask-scripts/aitask_skill_verify.sh and .aitask-scripts/lib/doc_review_record.py write under aitasks/metadata but are unclassified
  - tests/test_control_routed_explicit_targets.py:125 — `_literal_problem` accepts `-t` anywhere in the argv literal, so `['set-option', '--', '@x', '-t']` (a value, not a target) passes as targeted; same position weakness as the `-s` exemption fixed in Change Request 1, pre-existing for `-t`
- **Notes for sibling tasks:** t2421/t2423 adoption work: `_adopt_shared_filter` unchanged; reads now arrive via `_on_shared_filter_read`. t2427: test attributes moved to `app._filter_share.*` (note sent).

## Post-Review Changes

### Change Request 1 (2026-12-07 11:30)
- **Requested by user:** (1) the key-hint test workspace restored cwd/TASK_DIR only in tearDown, so a failing subclass setUp (e.g. private tmux startup) leaked them; (2) the minimonitor pages promised peers follow "at the first refresh after the write" and startup switches "at the first refresh", but a refresh skips its read while an earlier read is still out; (3) the new `-s` server-option exemption in the target audit matched `-s` anywhere in the literal (`['set-option', '--', '@p', '-s']` writes a session option and passed); (4) the two-app queue/task/shutdown driver was duplicated between the unit and live key-hint tests.
- **Changes made:** (1) `_Workspace.setUp` registers every restore with `addCleanup` as the resource is taken (tmpdir, cwd, TASK_DIR via `mock.patch.dict`); tearDown removed; new `HarnessTests.test_a_failing_subclass_setup_still_restores_cwd_and_task_dir` — negative control on the old tearDown shape leaves cwd inside the deleted scratch dir (`os.getcwd()` raises FileNotFoundError). (2) how-to: peers follow "when one of its refreshes reads the new mode from the server"; reference: takes it "when one of its refreshes reads the new value there", plus the read-still-waiting case, and startup switches "until its first read of the server is answered"; `action_toggle_key_hints` docstring aligned. (3) the exemption moved to `SERVER_OPTION_FORMS` (`set-option` → `-s`, `show-options` → `-sqv`) and counts only as the word right after the verb; new subtests flag `-s`/`-sqv` after `--`, after an operand, and after `-g`/`-q`. (4) one `drive_side_by_side(apps, script)` in the unit file, reused by the live file; a host whose `run_test` fails makes `call` raise instead of hanging, every host is stopped however the script ends, a host failure is re-raised; new test `test_a_host_that_cannot_start_fails_the_call_instead_of_hanging`.
- **Files affected:** tests/test_minimonitor_shared_key_hints.py, tests/test_minimonitor_shared_key_hints_live.py, tests/test_control_routed_explicit_targets.py, website/content/docs/tuis/minimonitor/how-to.md, website/content/docs/tuis/minimonitor/reference.md, .aitask-scripts/monitor/minimonitor_app.py (docstring only).
- **Concern resolutions:** (2) fixed on how-to.md and reference.md (behaviour detail on the reference page, the how-to keeps only the reader-visible rule); pages re-reviewed, level/prose/claims ok.
- **Verification:** 5 baseline suites unchanged (36/4/28/35/26 pass); key-hint unit 15/15, live 4/4; target audit 13/13; check_links SWEEP: PASSED.

### Change Request 2 (2026-12-07 12:00)
- **Requested by user:** (1) `drive_side_by_side` joined the hosts through sentinels even when the script was cancelled, so `asyncio.wait_for` stayed pending past its deadline while a host was blocked inside a callback; (2) the reference still said startup switches when the first read is answered, but a failed read (or an invalid value) leaves the saved mode shown and only a later valid reply switches it.
- **Changes made:** (1) normal completion keeps the graceful sentinel shutdown; a script that raises or is cancelled cancels the unfinished hosts, joins them, and re-raises. New `HarnessTests.test_a_timed_out_script_does_not_wait_for_a_blocked_callback` (callback released after 3 s, deadline 0.3 s, asserts elapsed < 1.5 s); negative control with the previous finally-join shape: FAILS with "joined the host: 3.00s". (2) reference: startup switches "until a read of the server returns a valid shared mode", plus "a read that fails, or finds no valid mode, leaves the shown mode as it is"; the failed-publish sentence uses the same rule; the code comment above `_on_shared_key_hints_read` aligned.
- **Files affected:** tests/test_minimonitor_shared_key_hints.py, website/content/docs/tuis/minimonitor/reference.md, .aitask-scripts/monitor/minimonitor_app.py (comment only).
- **Concern resolutions:** (2) fixed on reference.md (the how-to states no startup timing); page re-reviewed, level/prose/claims ok.
- **Verification:** key-hint unit 16/16 + live 4/4 + shared filter 36/36 (56 passed); check_links SWEEP: PASSED.
