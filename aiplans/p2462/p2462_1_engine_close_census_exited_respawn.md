---
Task: t2462_1_engine_close_census_exited_respawn.md
Parent Task: aitasks/t2462_frozen_viewers_open_close_dialog.md
Sibling Tasks: aitasks/t2462/t2462_2_*.md, aitasks/t2462/t2462_3_*.md, aitasks/t2462/t2462_4_*.md
Archived Sibling Plans: aiplans/archived/p2462/p2462_*_*.md
Base branch: main
Output branch: main
---

# t2462_1 — engine close census exited respawn

This plan is extracted from the approved parent plan `aiplans/p2462_frozen_viewers_open_close_dialog.md`, which was reviewed through eight rounds of concerns; its "Review concerns" table is reproduced at the end. The design decisions below are binding. Line numbers were measured on 2026-12-09 and may have drifted; re-locate them by symbol name.

## Viewer lifecycle (the contract every child implements)

| Event | Viewer pane | Its minimonitor | Record |
|---|---|---|---|
| **Open**: `reopen <id>` from F or `ait ide` | Fresh window, or an adopted stranded viewer (existing `_fresh` / `_adopt`) | Started by `agent_restore._spawn_companion` → `maybe_spawn_minimonitor`. This is the normal launch path: it honours `tmux.minimonitor.auto_spawn` and the occupancy and lock gates, and arms the viewer pane's `pane-died` cleanup hook (`attach_companion_cleanup_hook`) | `frozen`, location set (`standin-respawned`) |
| **Close**: `close <id>` from F, or `q` in the stand-in | Stamp-guarded `kill-pane` | Guarded kill of the window's managed minimonitor when no other real occupant remains. The window goes with its last pane | `frozen`, location cleared, lease released |
| **Viewer process dies** (crash, or killed from outside; there is no key for this — Ctrl+C is the copy shortcut, `copy_or_quit_hint`, and stays so) | Dead pane (`remain-on-exit`), still stamped | Kept: `aitask_companion_cleanup.sh` abstains for a dying frozen pane by design | `frozen`. The census reports **`exited`** right away. F's *Open* restarts it in place at once; otherwise a monitor's reconcile respawns it within one maintenance interval |
| **Drop** (`k`) | Killed | Goes with the window (existing drop) | Deleted |

`kill-pane` fires no `pane-died`, so close cannot rely on the hook. It removes
the minimonitor explicitly. The hook still covers every exit that does fire
it.

## Design decisions

### 1. `close` lives in `agent_freeze.py`, next to `drop`. It never runs `kill-window` and never harvests (the capture stays).

The sequence:

1. Take `_Lease`. `LEASE_HELD` gives `CLOSE_REFUSED:<id>|in_flight`.
2. `store_show`. A missing record gives `CLOSE_FAILED:<id>|no_record`.
3. The state must be `frozen`, else `CLOSE_SKIPPED:<id>|state:<s>`.
3b. **Expected pane** (`--expect-pane %N`, which both `q` and F pass). Under
   the lease, `rec.pane_id` must equal the expected pane. Otherwise return
   `CLOSE_REFUSED:<id>|not_tracked_pane` and kill nothing. This covers a
   stranded or stale viewer that carries the record's stamp while the record
   tracks a different pane, and a record that moved between the caller's check
   and the dispatch. Every kill after this is still stamp-guarded on that same
   pane (`kill_if_stamped`), so check and kill name one pane.
4. Run `_standin_preflight`, extracted from drop's read-only steps 0b and 1.
   - A survivor gives `CLOSE_REFUSED:<id>|restore_survivor:…`.
   - tmux unknown gives `CLOSE_FAILED:<id>|preflight:tmux unreachable`.
5. Not ours:
   - an empty `pane_id` gives `CLOSE_SKIPPED:<id>|already_closed`, with the
     lease released and no write;
   - a stale `pane_id` (pane absent, or not stamped with this id) goes
     straight to the write and returns `CLOSED:<id>|already_gone`. That is how
     a retry repairs a post-kill write failure.
6. `snap = window_snapshot(standin, expect_stamp=id)`, then
   `kill_if_stamped(standin, window=False)`. A verdict other than `gone` gives
   `CLOSE_FAILED:<id>|kill:…`.
7. `kill_bound_helpers`, then `close_minimonitor(snap, exclude={standin})`.
   This is best effort; a `None` snapshot means pane-only.
8. `pause_at("close_pre_store")`, then
   `store("standin-respawned", id, --nonce, --pane "", --pane-pid 0)`. This is
   reconcile's gone-pane write: legal `frozen → frozen`, and it clears the
   lease.
   - A nonce mismatch gives `CLOSE_ABORTED:<id>|raced`.
   - Any other failure gives `CLOSE_FAILED:<id>|store:…`, with the lease
     released.
   - Success gives `CLOSED:<id>|<pane>|minimonitor:<closed|kept:<why>|none|unknown:<why>>`.

After close:
- `reconcile` reads `KEEP:<id>|pane_gone`;
- `reopen` classifies the record `gone` and opens it fresh, with its
  minimonitor.

Close acts on the record's **tracked** pane, whether live or exited. A dead
stamped pane is still present, so `_standin_preflight` reports `must_kill`
and close removes it and its minimonitor. A stranded viewer is reported by the
census, and F offers only *open* for it (open adopts it).

### 1b. Open restarts an exited viewer in place

`classify_record` returns `tracked` for the record's own stamped pane
**without looking at `claim.dead`**. A viewer that died is therefore not
`gone`, and `reopen <id>` used to answer it with
`REOPEN_SKIPPED|pane_present`.

- `classify_record` stays unchanged, because `gone` and the `ait ide` offer
  rely on it.
- `reopen_one(<id>)` handles `tracked` with `claim.dead` as a **respawn in
  place**:
  1. take the lease;
  2. re-read the record and re-classify under the lease. That keeps the
     restore-survivor rule (survivor is decided first, ahead of tracked) and
     its refusal;
  3. respawn the stand-in into the dead pane with the core that reconcile
     uses (decision 1c);
  4. **only on the outcome `respawned`**, which means a verified respawn
     *and* a successful store write, call `_spawn_companion` through the
     normal path (a no-op while the window's minimonitor is still there) and
     return `REOPENED:<id>|respawned|<s>:<w>|<pane>`. Every other outcome
     returns without spawning a companion and without claiming success:

     | core outcome | reopen line | store |
     |---|---|---|
     | `pane_live` | `REOPEN_SKIPPED:<id>\|pane_present` | untouched |
     | `pane_gone` | `REOPEN_SKIPPED:<id>\|pane_vanished` (open it again to get a fresh window) | the gone-pane pair is committed, and the record now classifies `gone` |
     | `respawn_failed` | `REOPEN_FAILED:<id>\|respawn refused` | untouched (the lease is released) |
     | `unknown:<…>` | `REOPEN_FAILED:<id>\|outcome unknown` | untouched: the location is kept and the lease released |
     | `store_failed:<out>` | `REOPEN_FAILED:<id>\|store:<out>` | unchanged; the live viewer is repaired by the next reconcile or open |
     | `bad_command:<why>` | `REOPEN_FAILED:<id>\|<why>` | untouched |

### 1c. The shared respawn core requires the pane to still be dead

Reconcile observes "frozen + pane dead" **before** it takes the lease. By the
time it holds the lease, F's *Open* (or another reconcile) may already have
restarted the viewer in that same pane. The stamp is identical afterwards, so
today's stamp-only guard would `respawn-pane -k` a live viewer. Two runs of
reconcile already share this pre-existing race; F's in-place restart makes it
more likely.

- **`respawn_if_stamped` gains `require_dead: bool = False`.** When set, the
  `if-shell -F` condition becomes
  `#{&&:#{==:#{<option>},<expect>},#{pane_dead}}`, so clearing the ready mark
  and the respawn run only if the pane is still dead **at dispatch**. The
  after-read gains `#{pane_dead}`. A miss where the stamp still matches on the
  same server but the pane is alive returns the new reason **`pane-live`**.
  It is not `respawn-failed`: the pane is ours but needs nothing, and is never
  retried or unstamped.
- The existing callers (freeze, restore) pass nothing and are unchanged; they
  respawn live panes on purpose.
- **In `require_dead` mode, `pane-gone` means verified absence only.**
  Today `respawn_if_stamped` returns `pane-gone` in three cases, and only the
  first one proves anything:
  1. the pre-read answered (rc 0) with an empty pane field. That is verified
     absence, and nothing was dispatched;
  2. the pre-read failed (`_pre_read` folds tmux-unreachable and other
     errors into `""`). Nothing was dispatched, but nothing was verified
     either;
  3. the after-read failed or could not be parsed **after the dispatch went
     out**. The respawn may well have succeeded.

  In `require_dead` mode, cases 2 and 3 return the new reason **`unknown`**
  instead (the `dispatched` out-parameter tells them apart for the message).
  Freeze and restore keep their current reasons.

  These after-dispatch misses stay verified outcomes:
  - `server-restarted` (a different server pid);
  - `stamp-mismatch` (the after-read answered and the pane is gone or not
    ours).
- **`frozen_ops.respawn_standin_in_place(pane_id, record_id, nonce, *,
  require_dead) -> Outcome`** is the core shared by reconcile and reopen. It
  is extracted from `agent_freeze._respawn_standin`, and `require_dead` is
  **a keyword without a default**, so every call site has to choose.
  `_respawn_standin` has four callers, and only the recovery of an exited
  `frozen` viewer requires a dead pane:

  | caller | `require_dead` | why |
  |---|---|---|
  | `_reconcile_frozen` (:1287) | **True** | recovery of an exited viewer; the race above |
  | `agent_reopen.reopen_one`, exited viewer (new) | **True** | the same recovery, started from F |
  | `_reconcile_freezing` (:1263) | False (unchanged) | completes a freeze; the pane is already known dead and stamped, and nothing else respawns it while the record is `freezing` |
  | `_reconcile_restoring` abort (:1352), e.g. session-mismatch rollback | False (unchanged) | **intentionally replaces a still-live restore process** with the frozen viewer |
  | `_reconcile_aborting` (:1446) | False (unchanged) | finishes that rollback; the pane may hold the live restore process |

  `_respawn_standin` gains the same keyword-only `require_dead` and passes it
  through. The `pane-live` / `unknown` reasons and the `pane_live` /
  `unknown` outcomes exist only in `require_dead` mode. With
  `require_dead=False`, the dispatch condition, the reasons and the store
  writes are byte-identical to today. Its outcomes are distinct:
  - `respawned(pane, pid)`: fired, and `standin-respawned` was committed;
  - `pane_live`: no write, lease released;
  - `pane_gone`: **verified** absence (pre-read empty, `server-restarted` or
    `stamp-mismatch`), and the gone-pane pair was committed;
  - `respawn_failed`: no write, lease released;
  - **`unknown:<before|after>_dispatch`**: no write, the location (`pane_id`)
    is kept, and the lease is released (`lease-release`). A respawn that
    succeeded behind a failed after-read leaves the record naming the right
    pane, with a stale `pane_pid`. That is the same state today's
    `store_failed` leaves, and the next pass finds the pane live and keeps it;
  - `store_failed:<out>`: fired, but the write failed;
  - `bad_command:<why>`.
- **Reconcile maps them:**
  - `respawned` → `STANDIN:<id>`;
  - `pane_gone` → `STANDIN:<id>|pane_gone`;
  - `respawn_failed` → `RECONCILE_FAILED:<id>|respawn refused`;
  - `unknown` → `RECONCILE_FAILED:<id>|outcome unknown:<…>`, retried on the
    next pass;
  - `store_failed` / `bad_command` → `RECONCILE_FAILED:<id>|…`;
  - **`pane_live` → `KEEP:<id>|pane_live`**, with the lease released and **no
    store write**. This is the fix: the old code would have committed the
    gone-pane pair and cleared a live viewer's location.
- **A pause seam between observation and lease.** Add
  `pause_at("reconcile_pre_lease")` in `_reconcile_frozen`, right after the
  dead-pane observation and before `_respawn_standin` takes the lease. This is
  the window in which F's restart lands, and the live test needs a seam there.
- `reopen --root` (and therefore `ait ide`) is unchanged; it still uses
  `classify()`, which skips tracked records.

### 2. Associated-minimonitor cleanup is identity-carrying, managed-minimonitor-only, and guarded

These primitives live in `agent_frozen_ops`. They keep every review fix that
still applies after the rescope.

```
window_snapshot(anchor, *, expect_stamp) -> WindowSnapshot | None
```

It runs one `list-panes -t <anchor> -F` with:
- `FROZEN_AWARE_PANE_FORMAT`;
- `#{window_id}`, `#{window_panes}`, `#{pid}` (the server pid);
- `#{pane_start_command}`, last.

It returns `None` (fail closed) when the listing fails, the anchor is missing,
or the anchor's `@aitask_frozen` is not `expect_stamp`. That last check is the
verified anchor: a recycled or moved `%N` carries no matching stamp.

```
close_minimonitor(snap, *, exclude) -> (pane, verdict, reason) | None
```

1. **Fresh listing by window id.** Run `list-panes -t <snap.window_id>` through
   the gateway window-target helper. If the server pid differs, or the listing
   fails, return `unknown|…` and do nothing.
2. **Occupants.** Count real occupants with `classify_window_panes` and
   `count_other_real_agents`, over the rows not in `exclude`. The exclusion
   is the verified viewer. It is needed because `classify_window_panes`
   counts frozen panes as real (frozen-first `pane_is_helper`). Any other
   real occupant, including another frozen viewer, gives
   `kept|other_agents`.
3. **The associated minimonitor** is the window's **managed** minimonitor:
   - start command `== alu._COMPANION_START_COMMAND`, and not dead;
   - its marker parses to kind **`minimonitor`** and is alive, or it is
     unmarked and still booting.

   Never a candidate:
   - a `monitor`-kind marker (a full monitor);
   - a minimonitor someone started by hand inside a shell;
   - any row identified only by the `_COMPANION_KEYWORDS` cmdline rule (which
     also matches `monitor_app`).

   It must reappear in the fresh listing in the same window, with the same
   `pane_pid`, marker and start command; otherwise `kept|identity_changed`.
   No candidate gives `None`.
4. **The kill is one dispatch:** `if-shell -F -t <pane> "<cond>"
   "kill-pane -t <pane>"`. `cond` requires all of:
   - `#{pid}` = the server pid;
   - `#{window_id}` = W;
   - `#{window_panes}` = the fresh count;
   - `#{pane_pid}` = the snapshot `pane_pid`;
   - `#{pane_start_command}` = `ait minimonitor`;
   - the marker, or an empty marker for a booting companion.

   Call `pause_at("minimonitor_dispatch")` before the dispatch, then do an
   after-read. The verdicts are `gone`, `present|identity_changed`,
   `present|window_changed` and `unknown`.

   The formats are old-tmux-safe. The residual risk is a pane joining while
   another leaves at the same instant, which keeps the count equal; state it
   in the docstring.

### 5. Census (`agent_reopen.py`), for F only

There are no companion fields.

```
census --root <path> | --all-roots
CENSUS_ROOT:<state>|<name>|<open>|<exited>|<closed>|<stranded>|<survivor>|<errors>|<root>
CENSUS:<id>|<kind>|<pane>|<window>|<task_id>|<frozen_at>|<root>
CENSUS_ERROR:<id>|<reason>|<root>
CENSUS_COUNT:<n>
```

- It is built on `_classified(None)` and `root_states()`, with one store read
  and one claims listing.
- `kind` is `open`, `exited`, `stranded`, `gone` or `survivor`. It is
  `classify_record`'s kind, refined: `tracked` with `claim.dead` →
  **`exited`**, other `tracked` → `open`. Survivor is still decided first,
  inside `classify_record`. The kind is claim-based, so a stale `pane_id`
  with no viewer reads `gone`.
- `<pane>` is the tracked claim's pane for `open` / `exited` records and `-`
  otherwise. F passes it as `--expect-pane`.
- The root is the last field and verbatim; text goes through `_field()`.
- Factor the grouping and `root_unprintable` handling shared with
  `gone_all_roots` into one helper.

### 6. One root-eligibility rule

`root_actionable(state, root, current_root) := state == "ok" or
canonical(root) == canonical(current_root)`. This is the
`ide_frozen_offer.sh` `_ide_frozen_actionable` rule. It is the only predicate
used to render, toggle and dispatch.

## Child 1 — t2462_1 engine: `close`, minimonitor cleanup, `census`, the open guarantee

### Pre-phase (risk mitigations)

1. [characterize_drop_kill_sequence] Before touching `agent_freeze.py`, run
   `python3 -m pytest tests/test_agent_freeze.py -k "DropVerbTests or
   DropHelperSweepTests or DropObservedDuringHarvestTests"` and record that it
   is green.
   - Check whether any test pins drop's full ordered call sequence across both
     fakes. If none does, add `test_drop_call_sequence_is_pinned` to
     `DropVerbTests`. It records every `_FakeStore` verb and every
     `_FakeTmux` verb in one shared ordered log, then asserts this order for a
     tracked, solo-window record:
     `lease-take` → harvest → `show` → survivor `list-panes -a` → probe →
     sibling `list-panes -t` → guarded `if-shell kill-window` → helper sweep
     `list-panes -a` → `drop`.
   - Commit that test before steps 1-2. Re-run the selection after them; the
     call log must be identical.

### Steps

Files:
- `lib/agent_freeze.py`
- `lib/agent_frozen_ops.py`
- `lib/agent_reopen.py`
- `aitask_frozen.sh`
- tests

1. Move `_other_real_agents` (`agent_freeze.py:1513`) to
   `agent_frozen_ops.other_real_agents`, called through the module. Update
   every test that patches the old name.
2. Extract `_standin_preflight(record_id, pane_id) -> (must_kill, fail)` from
   drop :1742-1768. drop's output stays byte-identical, and the pinned call
   log stays unchanged.
3. Add `window_snapshot` and `close_minimonitor` (decision 2) to
   `agent_frozen_ops`.
   - Reuse `parse_monitor_marker` (kind must be `minimonitor`),
     `monitor_marker_alive` and `alu._COMPANION_START_COMMAND`. Import the
     constant if the graph allows, else move it to a shared constants spot and
     re-export it.
   - Use the window-target helper from `tmux_exec`.
   - Extend `_FakeTmux` (`tests/test_agent_frozen_ops.py`) with `window_id`,
     `window_panes`, `pane_start_command`, `#{pid}` and `list-panes -t @W`.
4. Add `close_record(record_id, *, expect_pane=None)` and `close_root`
   (decisions 1 and 3b) to `agent_freeze.py`:
   - `AITASKS_CLOSE_FAIL_AT`, with
     `CLOSE_STAGES = ("claim","preflight","kill","minimonitor","store")`;
   - the grammar `close <id> [--expect-pane %N] | close <id> <id>… |
     --root <path>`. `--expect-pane` takes exactly one id; a value that is not
     a pane id is a usage error;
   - exit 1 on `CLOSE_FAILED`, `CLOSE_REFUSED` or `CLOSE_ABORTED`.
4b. **Exited-viewer respawn** (decisions 1b, 1c):
   - add `require_dead` to `frozen_ops.respawn_if_stamped` (:935), with
     `#{pane_dead}` in the condition and in the after-read. In that mode it
     returns the reasons `pane-live` and `unknown`, and `pane-gone` only on
     verified absence;
   - add `pause_at("reconcile_pre_lease")` in `_reconcile_frozen` (:1281),
     before `_respawn_standin`;
   - move the respawn+commit core of `agent_freeze._respawn_standin`
     (:1191-1230) into `frozen_ops.respawn_standin_in_place`, with the outcome
     enum and `pause_at("respawn_in_place")` before the dispatch;
   - `_respawn_standin(..., *, require_dead)` passes the flag through. Only
     `_reconcile_frozen` passes True; `_reconcile_freezing`,
     `_reconcile_restoring` (abort / session-mismatch rollback) and
     `_reconcile_aborting` pass False (decision 1c table);
   - reconcile maps the outcomes as in decision 1c, including the new
     `KEEP:<id>|pane_live`. The existing `ReconcileTableTests` **and
     `ReconcileRestoringTests`** rows stay green unchanged;
   - in `agent_reopen.reopen_one`, route `tracked` with `claim.dead` to the
     core (inline lease, re-classify under the lease). Spawn the companion and
     report `REOPENED` only on `respawned`.
5. Add `census` (decision 5) to `agent_reopen.py`.
6. `aitask_frozen.sh`:
   - `close` goes to `$FREEZE_PY`, with arity ≥2;
   - `census` joins the `gone|reopen|companions` case and goes to
     `$REOPEN_PY`;
   - update the header: the verb list, exit codes, and the `run-shell -b`
     note (close kills the pane a viewer runs in).
7. **The open guarantee.** No code change is expected: `_fresh` (`:626`) and
   `_adopt` (`:688`) already call `_spawn_companion` →
   `maybe_spawn_minimonitor`, which arms the cleanup hook. Pin it with tests
   (below). If a test shows a gap, fix it here.
8. **Tests:**
   - `test_agent_frozen_ops.py`:
     - `WindowSnapshotTests`: an unstamped or recycled anchor gives `None`; a
       listing failure gives `None`.
     - `CloseMinimonitorTests`:
       - viewer + managed minimonitor with `exclude={viewer}`: the minimonitor
         is killed;
       - a live agent gives `kept|other_agents`;
       - a second frozen viewer gives `kept|other_agents`;
       - a booting managed minimonitor (no marker) is killed, with the
         empty-marker guard;
       - a `monitor`-kind marker is never a candidate;
       - a hand-started minimonitor in a shell is never a candidate;
       - a keyword-only cmdline match is never a candidate;
       - the minimonitor moved to another window before the first lookup
         gives `identity_changed`, with no kill;
       - a different `#{pid}` gives `unknown|server_changed`, with no
         dispatch;
       - membership changed at `pause_at("minimonitor_dispatch")` gives
         `window_changed`;
       - the marker changed gives `identity_changed`.
   - `test_agent_freeze.py` `CloseVerbTests`:
     - the record stays `frozen` with an empty `pane_id` and no lease;
     - there is no `kill-window` in the call log;
     - no harvest;
     - a recycled `%N` is left alone;
     - tmux unreachable gives `CLOSE_FAILED` with the lease released;
     - in flight gives `CLOSE_REFUSED`;
     - a survivor is refused;
     - `--root`;
     - the grammar;
     - **`--expect-pane` mismatch**: a stamped pane `%X` that the record does
       not track (`rec.pane_id == %Y`) gives
       `CLOSE_REFUSED:<id>|not_tracked_pane`. Neither `%X` nor `%Y` is killed,
       and the record and lease are unchanged;
     - **the record moved between the caller's read and the lease** (the fake
       store changes `pane_id` at lease time): refused, nothing killed;
     - **an exited (dead, stamped) tracked pane**: close kills the dead pane
       and its minimonitor, and the record keeps `frozen` with an empty
       `pane_id`;
     - **post-kill store failure**, followed by: the census shows `gone`, a
       retry gives `CLOSED|already_gone` with an empty `pane_id`, and
       reconcile gives `KEEP|pane_gone`;
     - fail-at for each stage leaves a recoverable record.
   - `test_agent_reopen.py` `TestCensus`:
     - one store read;
     - the counts, including `exited`;
     - **a dead stamped tracked pane reads `exited`, not `open`**, with no
       reconcile run;
     - a dead pane with a restore-survivor claim still reads `survivor`;
     - `<pane>` is set for open and exited records;
     - tmux unreachable;
     - non-ok roots;
     - a verbatim root;
     - a stale `pane_id` reads `gone`.
   - `test_agent_frozen_ops.py` `RespawnIfStampedTests`, extended:
     - with `require_dead`, a **live** stamped pane gives `pane-live`;
       nothing is dispatched past the guard, the ready mark is **not**
       cleared, and the pane is not respawned;
     - a dead stamped pane fires;
     - **the after-read fails after the dispatch went out** (the fake
       returns rc≠0 for the after-read) gives `unknown`, with
       `dispatched["sent"]` set; an unparseable after-read gives the same;
     - a pre-read with tmux unreachable gives `unknown` and no dispatch;
     - a pre-read with rc 0 and an empty pane gives `pane-gone` and no
       dispatch;
     - `server-restarted` and `stamp-mismatch` are unchanged;
     - without `require_dead`, the old behaviour (including `pane-gone` on
       an after-read failure) is unchanged.
   - `test_agent_frozen_ops.py` `RespawnInPlaceTests`: every outcome
     (`respawned`, `pane_live`, `pane_gone`, `respawn_failed`, `unknown`,
     `store_failed`) with its store effect. For **`unknown` after dispatch**:
     no `standin-respawned` write, one `lease-release` with the nonce, and the
     record's `pane_id` still names the pane.
   - `test_agent_freeze.py` `ReconcileTableTests`, with new rows:
     - **Reconcile acts on an old observation after F has already restarted
       the viewer.** The fake world observes the pane dead at enumeration.
       At `pause_at("reconcile_pre_lease")`, before the lease, the test
       makes the pane live (the same stamp, the ready mark set by the "new"
       viewer). Assert `KEEP:<id>|pane_live`, no `respawn-pane` call, the
       ready mark kept, the record's `pane_id` unchanged, and the lease
       released.
     - The same at `pause_at("respawn_in_place")` (after the lease, at
       dispatch): the same assertions. The `#{pane_dead}` guard covers this
       window too.
     - The after-read fails after the dispatch: `RECONCILE_FAILED|outcome
       unknown`, the location kept, the lease released, and **no** gone-pane
       pair committed.
   - `test_agent_freeze.py` `ReconcileRestoringTests`: run the whole class
     unchanged, including
     `test_a_session_mismatch_aborts_and_restores_the_standin` (:2395).
     Add one explicit row: **a session-mismatch rollback over a pane whose
     restore process is still live** (`pane_dead` false). The `if-shell`
     condition carries no `#{pane_dead}` term, `respawn-pane -k` is
     dispatched, `standin-respawned` is written, and the record leaves
     `aborting` for `frozen`. Add the same live-pane row for
     `_reconcile_aborting`.
   - A call-site pin: patch `frozen_ops.respawn_standin_in_place`, drive each
     of the four reconcile handlers, and assert the `require_dead` value each
     passes (True only from `_reconcile_frozen`).
   - `test_agent_reopen.py` `TestRespawnExited`:
     - `reopen <id>` on an exited viewer goes through the core with
       `require_dead`. On `respawned`: `REOPENED|respawned` and
       `_spawn_companion` called;
     - **the pane disappears after classification** (killed at
       `pause_at("respawn_in_place")`): `REOPEN_SKIPPED|pane_vanished`,
       `_spawn_companion` **not** called, and the record classifies `gone`;
     - the pane becomes live after classification: `REOPEN_SKIPPED|pane_present`,
       no companion, no write;
     - `respawn_failed`, `unknown` and `store_failed` give `REOPEN_FAILED`,
       with no companion. On `unknown`, the location is kept and the lease
       released;
     - a survivor that appears under the lease gives the existing survivor
       refusal, with no respawn;
     - a live tracked viewer still gives `REOPEN_SKIPPED|pane_present`;
     - `reopen --root` does not touch exited viewers.
   - `test_agent_reopen.py` `TestFresh` / `TestAdopt`: assert that
     `_spawn_companion` is called with the new viewer pane as `agent_pane`
     (existing seam).
   - `test_frozen_dry_run_wrapper.sh`: a fake `agent_reopen.py`, and the
     routes.
   - **Live, `tests/test_frozen_close_live.sh`** (`require_isolated_tmux`,
     `fake_standin.sh`, the project with `minimonitor.auto_spawn: true`):
     1. **Open:** `reopen <id>` gives a viewer and a minimonitor in its window,
        and the viewer pane's `pane-died` hook names
        `aitask_companion_cleanup.sh`.
     2. **Close:** `close <id>` removes the viewer, the minimonitor and the
        window. The record is `frozen` with an empty `pane_id`; `reconcile`
        does not respawn it; the census shows `gone`.
     3. **Reopen:** `reopen <id>` gives the viewer and the minimonitor back.
     4. Viewer + live agent + minimonitor: close removes only the viewer.
     5. A pane split in at the `minimonitor_dispatch` pause: the minimonitor
        stays.
     6. The minimonitor `break-pane`d away before the close: untouched.
     7. **Crash recovery, with real external termination.** Open a viewer,
        then `kill -KILL` the stand-in's pane process from outside. The pane
        is dead and stamped (`remain-on-exit`), and the minimonitor is still
        there.
        - **Before any reconcile**, the census shows `exited`.
        - `reopen <id>` respawns it in place: the same pane id, the census
          shows `open`, and there is still exactly one minimonitor.
        - Repeat the kill, then run `aitask_frozen.sh reconcile` instead: it
          respawns the viewer as before (the shared core).
        - **A stale reconcile against a live viewer:**
          1. Kill the process.
          2. Start `reconcile` in the background with `AITASKS_TEST_MODE=1`
             and `AITASKS_FROZEN_PAUSE_AT=reconcile_pre_lease`. The process
             SIGSTOPs itself after its dead-pane observation and **before**
             taking the lease; wait until `ps` shows it stopped.
          3. While it is paused, run `reopen <id>`. It can take the lease
             (nobody holds it), restarts the viewer in place, and finishes;
             record the new viewer's pid and the stored `pane_id`.
          4. `kill -CONT` the reconcile and wait for it.

          Reconcile reports `KEEP|pane_live`. The viewer pid and the stored
          `pane_id` are exactly as recorded in step 3, and the ready mark is
          still set.
        - Repeat the kill, then run `close <id> --expect-pane <pane>`: the
          dead pane and the minimonitor go, and the record stays `frozen`.

## Upstream defect noted (not fixed here)

`drop_verdict`'s callers (`frozenagent._poll_drop` and
`monitor_shared._poll_frozen_outcome`) read through `SessionsView`
(`load_safe`), so an unreadable store reads as "dropped". This is
pre-existing. Offer an upstream-defect follow-up at Step 8b that reuses
`read_record_strict`.

## Verification (whole parent, for context)

- Unit tests:
  - `python3 -m pytest tests/test_agent_freeze.py tests/test_agent_reopen.py
    tests/test_agent_frozen_ops.py tests/test_frozenagent_app.py
    tests/test_monitor_frozen_filter.py
    tests/test_minimonitor_key_hints_modes.py
    tests/test_minimonitor_top_chrome_render.py
    tests/test_shortcut_overrides_survive.py`, plus the dialog tests;
  - `bash tests/test_shortcuts_registry_coverage.sh`.
- Shell and live:
  - `bash tests/test_frozen_dry_run_wrapper.sh`;
  - `bash tests/test_frozen_close_live.sh`;
  - re-run `bash tests/test_frozen_reopen_live.sh`,
    `bash tests/test_freeze_engine_live.sh` and
    `bash tests/test_frozenagent_standin_stamp.sh`;
  - `bash tests/test_no_raw_tmux.sh`;
  - `shellcheck .aitask-scripts/aitask_frozen.sh`.
- Docs: `python3 website/check_links.py --build`.
- Manual check, by the manual-verification sibling:
  1. freeze agents in two repos;
  2. open `F` in the minimonitor at 40 columns; close one repo's viewers and
     see the windows and minimonitors go and the records stay;
  3. open them again and see them land with their minimonitors in the right
     sessions;
  4. press `q` in a stand-in: it closes, and is still closed 10+ minutes
     later;
  5. `kill -KILL` a stand-in's process from another shell: F shows it
     `exited`, and Open restarts it in place with one minimonitor;
  6. press Ctrl+C with a selection in a viewer: it copies, and does not
     exit.

## Step 9 (Post-Implementation)

Follow the normal Step 9: review, commit, archival, and merge to main (current branch, no worktree). The parent archives when the last child is archived.

## Risk

### Code-health risk: low
- Two drop helpers are touched: `_standin_preflight` is extracted from `drop_record` and `_other_real_agents` moves to `agent_frozen_ops`. drop is order-sensitive and pinned by about 30 tests; a subtle reorder could weaken a recovery guarantee · severity: low (residual — addressed by inline pre-phase characterize_drop_kill_sequence) · → mitigation: inline pre-phase characterize_drop_kill_sequence
- Close (guarded per-pane kills) and drop (`kill-window`) collapse windows differently; both are documented in docstrings · severity: low · → mitigation: none

### Goal-achievement risk: low
- Extracting `respawn_standin_in_place` and adding `require_dead` touches the repair path every monitor runs; three of its four callers (freezing, restore rollback, aborting) must keep a live-pane respawn, and reconcile's answer on a live pane changes to `KEEP|pane_live` · severity: low · → mitigation: none (ReconcileTableTests / ReconcileRestoringTests unchanged, new rows, call-site pin, live crash-recovery and stale-reconcile cases)

### Planned mitigations
- timing: pre-phase | name: characterize_drop_kill_sequence | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — drop kill-sequence reorder during the `_standin_preflight` extraction | desc: pin drop's full ordered fake-tmux and fake-store call sequence before the extraction; it must be identical afterwards

## Review concerns: what carries over after the rescope

| Concern | Status |
|---|---|
| Window collapse / companion identity / occupant count / minimonitor process type | Kept, for close's associated-minimonitor cleanup (decision 2). |
| Close after partial failure | Kept (decision 1, step 5; Child 1 tests). |
| Viewer outcome evidence / poll always runs | Kept, now for `q` (decisions 3-4, Child 2). |
| Current-root eligibility | Kept (decision 6). |
| Dead viewer census (round 5) | The census kind `exited` (tracked + `claim.dead`), with survivor still decided first. Open on an exited viewer respawns it in place under the lease, with a re-classification, through the core shared with reconcile. Tested before any reconcile, in unit and live tests. |
| Quit target pane (round 5) | `q` sends `close <id> --expect-pane $TMUX_PANE` only when the stamp matches and a strict read shows that the record tracks this pane. The engine re-validates `rec.pane_id == expected` under the lease before any kill. F passes the census pane the same way. A stamped but untracked pane is tested in both the engine and the viewer. |
| Ctrl+C shortcut (round 5) | Ctrl+C stays `copy_or_quit_hint`, and every "hard exit" claim is removed. Crash recovery is tested by an external `kill -KILL` in an isolated tmux. |
| Stale recovery snapshot (round 6) | `respawn_if_stamped(require_dead=True)` puts `#{pane_dead}` in the same guarded dispatch, before the ready-mark clear and the respawn. The new `pane-live` miss leads reconcile to `KEEP|pane_live` with no write. Tested in unit (old observation, then a live pane at the pause) and live (paused reconcile, then F restart) (decision 1c). |
| Restore rollback regression (round 8) | Confirmed: `_respawn_standin` is also called from `_reconcile_freezing`, `_reconcile_restoring` (session-mismatch rollback over a live restore process) and `_reconcile_aborting`. `require_dead` is now a keyword with no default, True only for frozen-viewer recovery (reconcile and reopen). The other three callers keep today's dispatch byte-for-byte. Covered by `ReconcileRestoringTests` unchanged, new live-pane rollback rows, and a call-site pin. |
| Unknown tmux outcome (round 7) | In `require_dead` mode, `pane-gone` means verified absence only. A failed pre-read, or a failed or unparseable after-read following the dispatch, returns `unknown`. The core then keeps the location, writes nothing and releases the lease. Reconcile reports `RECONCILE_FAILED|outcome unknown`, and reopen reports `REOPEN_FAILED`. Tested: an unreadable after-read after the dispatch leaves the location in place (decision 1c, Child 1 tests). |
| Restart race live test (round 7) | A new `pause_at("reconcile_pre_lease")` sits between the dead-pane observation and the lease. The live test pauses there, lets `reopen` finish, resumes reconcile, and asserts that the viewer pid and stored pane are unchanged. A unit row covers the same ordering. |
| Restart outcome contract (round 6) | The core returns distinct outcomes. Reopen spawns the companion and reports `REOPENED` only on `respawned` (verified respawn plus store write). Pane disappearing after classification is tested (decision 1b table). |
| Quit when check fails (round 6) | A confirmed stamp with an unreadable store, an unreachable tmux, or a non-frozen state keeps the viewer open with the reason. The in-flight hint names no exit key. Tested (decision 3 table, Child 2). |
| Explicit companion spawn, companion spawn eligibility, hand-started process control | Removed by the user's rescope. Opening uses the normal launch path; F has no companion actions; hand-started minimonitors are never touched. |
