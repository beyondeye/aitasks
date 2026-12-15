---
Task: t2528_drop_frozen_agent_option_in_pick_flows.md
Base branch: main
Output branch: main
---

# t2528 — Opt-in "drop frozen agent" in the pick flows

## Context

When the followed or focused agent is **frozen**, the pick flows (minimonitor
`n`, minimonitor `p`, full monitor `n`) refuse to retire it: they launch the
next agent and tell the user to press `k` and confirm `FreezeConfirmDialog`.
t2057 made that refusal because `kill_agent_pane_smart`'s frozen branch is an
unleased kill-then-drop. This task adds an **explicit opt-in** drop:
- routed through the leased `aitask_frozen.sh drop`;
- run only after the incoming agent is **verified running in its own pane**;
- run only against the **exact frozen instance** the user approved.

It also fixes `NextSiblingDialog` promising "Current agent pane will be killed
(task is Done)" for a frozen pane that the launch path keeps.

Two review rounds found these, all verified in the code:
1. **Instance identity.**
   - A restore + re-freeze keeps the record id but changes `standin_pid` and
     `frozen_at` (`agent_sessions.py:1220-1221`).
   - An **in-place restore** is worse. `restore_confirm` calls
     `_set_location(pane, pane_pid)`, sets state `live` and clears the lease, but
     leaves `standin_pid` (`agent_sessions.py:1360-1362`). `lease_take` accepts a
     record in any state (`:1437`).
   - So a restore finishing between the UI check and the detached claim leaves
     a `live` record with matching `pane_id` / `standin_pid`. `drop_record`'s
     preflight would then find no stamp (`must_kill=False`), skip the kill, and
     delete the live record and its retained capture. The same hole exists
     today for the bare `k` drop. This task closes it only on the new
     expectation-bound path, and leaves the bare path unchanged for its
     existing callers. The `k` fix becomes a follow-up task.
   - After harvest, the existing preflight can also return `must_kill=False`
     for a lost or unstamped viewer and fall through to deletion.
     `kill_if_stamped` reads any non-zero rc or malformed reply as `gone`.
2. **Startup evidence.** `launch_in_tmux` returns once tmux creates the pane.
   `_pid_alive` treats every non-ESRCH error as alive and never ties the pid to
   a pane.
3. **Short dialogs.**
   - Measured headless: `TaskPickConfirmDialog.narrow`'s docked area overflows
     **upward** at 40×16, clipping the readiness and dependency warnings.
   - The narrow `NextSiblingDialog` is 28 rows tall and already clips its
     buttons at 40×20.
   - Tests that pin only the bottom controls would pass with the decision text
     clipped.

## Design

- **Opt-in, default off.** Offered whenever the target pane is frozen when the
  dialog opens, for any task status.
- **Approved instance**: `FrozenDropTarget(pane_id, record_id, standin_pid)`, a
  frozen dataclass in `monitor_shared.py`.
  - Taken from the snapshot when the dialog opens: `snap.pane.pane_id`,
    `snap.frozen_record_id`, `snap.pane.pane_pid`. The pane pid IS the stand-in
    (`_frozen_sitrep_state`, `frozen_sitrep.instance_of`).
  - The drop is not offered if any of the three fields is empty or 0.
- **Distinct result channel.**
  - `DROP_FROZEN = "drop_frozen"`. A dialog whose drop box is ticked dismisses
    with a **third tuple element**, `DROP_FROZEN`.
  - `wants_frozen_drop(result)` tests exactly `len == 3 and result[2] == DROP_FROZEN`.
  - The kill payload `("pick", bool)` is unchanged. The drop variant of
    `TaskPickConfirmDialog` never renders the kill box (`ValueError` if both
    labels are given).
- **`n` with a frozen pane ⇒ `may_close=False`.** The dialog no longer promises a
  kill, and per the t2426 promise rule a pane described as kept stays kept.
- **Order:** launch with pane identity → bounded startup evidence on that pane
  → UI pre-check → leased coordinator.
  - The coordinator checks the instance against the store and the live pane
    before harvesting.
  - Its kill is bound to the stand-in pid.
  - Any unproven step keeps the capture and warns.

## Implementation steps

### 1. Coordinator: instance-bound drop (`lib/agent_freeze.py`, `lib/agent_frozen_ops.py`, `aitask_frozen.sh`)
- `drop_record(record_id, *, skip_harvest=False, expect_pane="", expect_standin_pid=0)`.
  Both expectations are given together or not at all.
  - **Without them (every existing caller: `k`, sitrep harvest-and-close,
    reconcile) the code path is byte-identical to today.** All new checks below
    apply only to an **expectation-bound** drop.
  - The bare-drop hole stays as it is: a record a completed in-place restore
    made `live` can still be dropped by `k`. It is out of scope here and
    becomes a follow-up task, offered at Step 8. Its suggested fix is to refuse
    `live` in bare drops, checking the sitrep-close and reconcile callers first.
- New helper `frozen_ops.standin_identity(pane_id, record_id, pid) -> "match" | "mismatch" | "unknown"`.
  - Built on the existing `_strict_pane_read(pane_id, ["#{@aitask_frozen}",
    "#{pane_pid}", "#{pane_dead}"])`, whose `gone` is positive evidence only.
  - `match` means present, stamped `record_id`, `pane_pid == pid` and
    `pane_dead == "0"`.
  - `gone` or any differing field → `mismatch`; unreachable or malformed →
    `unknown`.
- **Expectation-bound sequence** (every refusal or failure releases the lease
  and writes nothing):
  1. **0c, after the claim, before harvest.**
     - Store: `state == "frozen"`, `pane_id == expect_pane` and
       `standin_pid == expect_standin_pid`; otherwise
       `DROP_REFUSED:<id>|not_frozen` / `…|instance_changed`.
     - Live: `standin_identity` must be `match`. `mismatch` →
       `DROP_REFUSED:<id>|instance_changed`; `unknown` →
       `DROP_FAILED:<id>|instance:unverified`.
  2. Harvest, unchanged.
  3. **0d, revalidate after harvest.** Harvest can take seconds, and the viewer
     can be lost or unstamped meanwhile.
     - Re-read the store record with the same three checks, and require
       `standin_identity == match` again.
     - Then run `_standin_preflight` as today, and **require `must_kill`**. A
       `must_kill=False` (missing or unstamped pane) →
       `DROP_REFUSED:<id>|instance_changed`; it never falls through to the
       store delete.
     - The harvest receipt left behind is harmless: the capture and record are
       intact.
  4. **Pane-only retirement, never `kill-window`.**
     - The bare drop picks `kill-window` from a separate `other_real_agents`
       count. The reviewer reproduced this on tmux 3.8a: a pane moved into the
       viewer's window between the count and the dispatch keeps the viewer's
       stamp and pid, so the guard fires and **both** panes die.
     - So the expectation-bound path closes **only the viewer pane** (then its
       bound helpers), and makes no window decision at all:
       - **No minimonitor pre-close gate.** Making `close_minimonitor` a
         prerequisite turns a harmless join into a failed drop: a pane joining
         after its listing makes it return `present:window_changed`, while a
         pane-only viewer close in that same state is safe and keeps both the
         incoming agent and the minimonitor.
       - The companion is left to the minimonitor's own solitude auto-close,
         `_check_auto_close` (`minimonitor_app.py:2629`). It exits only after
         `AUTO_CLOSE_CONFIRMATIONS` back-to-back sightings of solitude plus a
         late re-listing. So once the viewer and its bound helpers are gone, a
         companion left alone closes itself, and one that has company stays.
       - The window id for the kill condition comes from the 0d revalidation
         read: `standin_identity` also returns `#{window_id}`. No separate
         window snapshot is taken.
       - **4a. keepalive**: `_close_keepalive(record_id, nonce, pane_id,
         include_target=True)`, removed last on every path. It keeps the server
         up when the viewer and its helpers are its last panes, so the ack
         readback below always has a server to ask. This is a separate
         short-lived session; it is not a pane in the viewer's window, so it
         cannot affect the companion's solitude check.
  5. **Acknowledged, pane-only, window-bound kill.** A new
     `frozen_ops.kill_standin_acked(pane_id, *, record_id, pid, window_id) -> (verdict, reason)`
     in `agent_frozen_ops.py`. It **only ever issues `kill-pane`**: it has no
     window parameter and no `kill-window` branch. `kill_if_stamped` stays
     untouched for every other caller.
     - The condition also binds `#{window_id}` to the snapshot's (the
       `kill_if_stamped(window_id=…)` clause), so a viewer moved after the 0d read is not
       killed in its new window.
     - `kill_if_stamped` is not usable here: it returns `gone`/`pane-gone` from
       its pre-read **before dispatching anything**, and a strict `gone`
       afterwards does not bind absence to the server that held the viewer.
     - One `if-shell -F -t <pane>` dispatch, with the condition
       `#{&&:#{==:#{@aitask_frozen},<id>},#{&&:#{==:#{pane_pid},<pid>},#{==:#{window_id},<window_id>}}}`.
       The branch is `kill-pane -t <pane> ; set-option -s @aitask_kill_ack_<token> 1`,
       and it is never `kill-window`. The window closes with its last pane.
     - `<token>` is a fresh `secrets.token_hex(8)`, the `respawn_if_stamped`
       pattern (`agent_frozen_ops.py:976-980`). The `set-option` is the
       **last** command of the matched branch, and an `if-shell` sequence aborts
       after a failing command, so the ack proves the condition matched **and**
       the kill succeeded.
     - The ack is **server-scoped**: it survives the killed pane, and it dies
       with a restarted server. So its presence is also the same-server
       evidence, which a pane option cannot give.
     - A per-call option name means concurrent drops cannot overwrite each
       other's ack.
     - Readback in one round trip: `show-options -sv @aitask_kill_ack_<token>`
       plus a strict pane read. Then `set-option -su` the ack, best-effort; a
       leftover is harmless.
     - Verdicts:
       - **`killed`**: ack seen and the strict read says `gone`.
       - **`not-fired`**: no ack. Covers a viewer that vanished between 0d and
         the dispatch (`-t` fails to resolve), a condition mismatch, and a
         server restart before the readback.
       - **`unverified`**: ack seen but the pane still present, or a malformed
         readback.
       - **`unknown`**: tmux unreachable.
     - **Spike first** (in `tests/test_frozen_respawn_atomic_live.sh`'s
       private-server harness): confirm that this tmux build accepts a
       server-scoped `@` user option (`set-option -s @x 1` / `show-options -sv
       @x`). If it does not, use the global session table (`set-option -g`),
       which also survives the pane and dies with the server. Record the
       result in the function's docstring.
  6. **0e, retire only on `killed`.** Any other verdict →
     `DROP_FAILED:<id>|kill:<verdict>:<reason>` with the lease and keepalive
     released and the record and capture intact; `k` or reconcile can retry.
     Nothing in the window was touched before the kill, so a failed drop leaves
     the viewer, its minimonitor and its helpers exactly as they were. No other
     path reaches the store delete for an expectation-bound drop.
  7. Bound helpers (`kill_bound_helpers`), then the nonce-gated store `drop`,
     then the keepalive is removed — as today.
- **Why holding the lease is enough between those reads**: restore and
  re-freeze both need the lease, and the nonce-gated store `drop` already
  aborts with `DROP_ABORTED|raced` if the lease was taken over. What the lease
  cannot stop — a tmux-side loss or unstamping of the viewer — is what 0d and
  0e re-read.
- `main()` drop grammar: `drop <id> [--skip-harvest] [--expect-pane <%N> --expect-standin-pid <N>]`.
  - The two expect flags are required together, each at most once. Pane must
    match `%\d+`, pid must be a positive int; otherwise exit 2 with usage.
  - Relax the gate in `aitask_frozen.sh` (`$# -eq 2 || …--skip-harvest`) to
    `[ $# -ge 2 ]` and let the module own the grammar, as `close` / `gone` do.
    Update the usage text.
- Docstring: add step 0c and the pid-bound kill (t2528).

### 2. Launch with pane identity (`lib/agent_launch_utils.py`)
- `launch_in_tmux_identified(command, config) -> (pane_id, pane_pid, err)`.
  - Same three branches and side effects as `launch_in_tmux` (`switch-client`
    for a new session, `_select_split_window` for a split).
  - Uses the same argv builders with fmt `#{pane_id}\t#{pane_pid}`. The new
    session lists panes with the same fmt.
  - Each field is validated on its own (`_PANE_ID_RE`, positive int), as in
    `launch_split_pane`.
  - Docstring cites the t1465 unwrapped-command contract.
- The pick flows call it **only when a drop is requested**. Every other pick
  keeps `launch_in_tmux` unchanged.

### 3. `monitor_shared.py`
- New names: `FrozenDropTarget`, `DROP_FROZEN`, `wants_frozen_drop()`,
  `frozen_drop_target(snap)`.
- `_drop_frozen_record(record_id, *, expect: FrozenDropTarget | None)`.
  - Dispatches `["drop", id, "--expect-pane", p, "--expect-standin-pid", str(pid)]`
    with `expect`, or `["drop", id]` without.
  - Then shows "Dropping…" and runs `_poll_frozen_outcome`.
  - `_drop_frozen(snap)` is shared by `k` (both apps) and sitrep harvest-and-close
    (`sitrep_close.py:667`). It keeps its exact behaviour: it delegates with
    **`expect=None`**, giving the same argv, messages and polling as today.
  - Only the three pick flows pass `expect`.
- `_frozen_drop_veto(target)` is a cheap UI pre-check: the live
  `@aitask_frozen` read must equal `record_id`.
  - Read failure → "could not confirm …".
  - Mismatch → "no longer frozen as that agent — not dropped".
  - The coordinator is the authority.
- **Startup evidence**: `_drop_after_startup(launched: tuple[pane_id, pane_pid] | None, label, target)`.
  - `launched` is `None` or has an invalid field → warn "Could not confirm the
    new agent started — frozen agent kept; drop it with k" and stop.
  - Otherwise sample every `_STARTUP_SAMPLE = 0.5` s for `_STARTUP_DWELL = 5.0` s
    with `self._monitor.tmux_run(["display-message", "-p", "-t", pane_id,
    "#{pane_id}\t#{pane_pid}\t#{pane_dead}"])`.
  - A sample is good only when rc is 0 and it shows the same pane id, the same
    pid, and `pane_dead == "0"`.
  - A bad sample is a non-zero rc, a different id or pid, or a dead pane. It
    stops the timer and warns "The new agent for t<N> is not running (exited,
    replaced or unverifiable) — frozen agent kept". Nothing is dropped.
  - Survived the dwell → one **more** identical read immediately before
    dispatch (the "recheck before dispatch") → `_frozen_drop_veto` →
    `_drop_frozen_record(…, expect=target)`.
  - Tick logic lives in a plain `_startup_tick(state)` so tests drive it without
    a timer.
  - If the app dies mid-dwell, nothing is dropped (fail-safe).
- `frozen_drop_detail_text(drop: bool)` is one row of at most 28 cells:
  unticked `"keeps its captured output"`, ticked `"DELETES its capture — no undo"`.
  Plain text in `Content(...)` (t2017). The sitrep badge (`"sitrep: " + badge`,
  only when `_frozen_sitrep_state` has a verdict for this instance) is
  **decision information**, so it goes in the scroll body (below).
- **Narrow layout model** (both dialogs): decision information goes in a
  focusable, scrollable body at the **top**; destructive controls go in ONE
  docked bottom wrapper with a **fixed row budget ≤ 7**. At 40×16 the content
  area is 10 rows, so the body keeps `min-height: 3` and the controls can never
  be the part that overflows.
  - Narrow buttons: `height: 1; border: none; margin: 0`, as stacked rows.
  - Never dock two siblings on one edge (t1563).
- **`TaskPickConfirmDialog`**: new kwargs `drop_target_label: str | None` and
  `drop_badge: str = ""`.
  - Narrow: the dialog has exactly **two** children, `#task-detail-scroll`
    (flow, `height: 1fr; min-height: 3`) and `#pick-bottom-dock` (docked).
    Nothing else is laid out in flow.
    - The inherited title (`#task-detail-header`) and metadata
      (`#task-detail-meta`) move **inside** the scroll. A long title wraps over
      several rows, so as separate flow widgets they ate the rows budgeted for
      the scroll and let the dock overlap it.
    - Scroll order: `Container#pick-decision` (the eligibility line, the
      running line, the badge), then the header, then the meta, then the
      `Markdown`.
    - Done by a narrow-only override of the composition, so the base
      `TaskDetailDialog` (`i` / `I`) and the wide variant are unchanged.
    - `action_toggle_plan` queries `#task-detail-header` by id, so it keeps
      working with the header inside the scroll.
    - `#pick-bottom-dock` keeps the checkbox (`"drop frozen t<id>"` / `"kill
      followed agent"`), its one-row detail, the buttons and the footer.
  - **Plan toggle keeps decision widgets mounted.**
    `TaskDetailDialog.action_toggle_plan` currently removes *every* child of
    `#task-detail-scroll`. Change it to remove only its `Markdown` children and
    mount the new `Markdown` at the end.
    - For `i` / `I` the scroll holds only the one `Markdown`, so the behaviour
      is identical.
    - In the pick dialog, `#pick-decision` survives every toggle, above the
      swapped content.
  - Budget: 1 margin + 1 checkbox + 1 detail + 3 buttons + 1 footer = 7.
  - Wide (unused by the apps, but tested) keeps today's order.
  - OK dismisses `("pick", False, DROP_FROZEN)` when ticked, else `("pick", False)`.
- **`NextSiblingDialog`**: new kwargs `current_frozen_label: str | None` and
  `frozen_badge: str = ""`.
  - Narrow restructure:
    - the header moves to the dialog's `border_title`;
    - `#next-sib-dialog { height: 90% }`;
    - `VerticalScroll#next-sib-body` (focusable, `height: 1fr; min-height: 3`)
      holds the Current/Suggested lines and the badge;
    - `#next-sib-bottom-dock` holds a one-row status line, then the drop
      checkbox and detail, then 3 compact buttons.
  - Status line: frozen `"frozen — kept unless dropped"`, otherwise today's
    kill/keep text shortened to one row (e.g. `"closes this pane (Done)"`), or
    two rows at most within the budget.
  - Budget: frozen 1 + 1 + 1 + 3 = 6; non-frozen at most 2 + 3 = 5.
  - Both "Pick t<N>" and "Choose sibling" append `DROP_FROZEN` when ticked.
  - Wide layout keeps today's look (header Static, no dock) and adds the
    frozen line and controls in flow.

### 4. `minimonitor_app.py`
- `action_pick_next_for_own`:
  - frozen ⇒ `target = frozen_drop_target(snap)`, `may_close=False`, frozen
    dialog kwargs;
  - the callback forwards `target`.
- `_on_own_next_result(..., drop_target=None)` reads `result[0], result[1]`.
  It forwards `drop = target if wants_frozen_drop(result) else None` on the pick
  **and** choose routes, through `_launch_pick_for_own(..., drop_target=drop)` to
  `_launch_pick(..., drop_target=drop)`.
- `_launch_pick(..., drop_target=None)`, in `on_pick_result`:
  - with `drop_target`, launch via `launch_in_tmux_identified`; otherwise
    `launch_in_tmux` as today;
  - on a launch error, return as today, with no drop;
  - after the existing kill branch, call `_drop_after_startup(launched, target_id, drop_target)`.
- `_on_pick_number_entered`:
  - a frozen `snap` gets the drop variant
    (`drop_target_label="t<id> · <status> · <window>"`, badge);
  - it captures `drop_target`;
  - rewrite the t2054 comment.
- `_on_pick_confirmed(..., drop_target=None)`:
  - `wants_frozen_drop(result)` with a captured target whose pane is still in
    `_snapshots` → pass the target on;
  - pane gone → warn "Followed agent no longer exists — launching without drop";
  - kill handling is unchanged (`pane_id` stays None for a frozen agent).

### 5. `monitor_app.py`
- `action_pick_next_sibling` → `_on_next_sibling_result` →
  `_launch_pick_for_sibling`: same target capture, `may_close=False` and
  forwarding (wide dialog).
- In `on_pick_result`: identified launch → `_drop_after_startup`. The full
  monitor survives the drop, so `_poll_frozen_outcome` surfaces the outcome.
- The pre-launch live-kill block is unchanged.

### 6. Docs
- `website/content/docs/tuis/minimonitor/how-to.md` (~l.66-69, and `n` if
  described there): the **drop frozen** box.
  - It is unticked by default and deletes the captured output.
  - It runs only once the new agent is confirmed running in its pane for a few
    seconds and the frozen agent is still the same one; otherwise that agent is
    kept.
- `website/content/docs/tuis/frozenagent/reference.md`: document the
  `drop --expect-pane/--expect-standin-pid` flags if that page lists the
  `drop` grammar.
- Run `python3 website/check_links.py --build`.

### 7. Tests
- **Coordinator** (`tests/test_agent_freeze.py`, plus the shell drop tests if
  any pin the gate):
  - Expectations match → `DROPPED`, and the kill condition carries the pid
    clause.
  - **Completed in-place restore between UI check and claim** (expectation-bound):
    record `live`, same `pane_id`/`standin_pid`, stamp cleared →
    `DROP_REFUSED|not_frozen`. The harvest stub is never called, the record and
    capture are intact, and the lease is released.
  - **Bare drop unchanged**: the same fixtures without expectations follow
    today's path exactly. Pin it on the existing bare-drop tests, which stay
    green untouched.
  - **Viewer lost during harvest**: the harvest stub removes the pane →
    refused at 0d, with no store write and the capture intact.
  - **Viewer unstamped during harvest**: the stub clears the stamp → refused at
    0d (`must_kill=False` never falls through).
  - **Viewer pid replaced during harvest** → refused at 0d.
  - **`kill_standin_acked`**, scripted gateway, each case also asserting the
    record and capture stay intact unless the verdict is `killed`:
    - ack plus strict gone → `killed` → `DROPPED`;
    - **viewer disappears between 0d and dispatch** (`if-shell -t` fails, no
      ack) → `not-fired` → `DROP_FAILED`;
    - **server restart before readback** (ack absent, strict read gone) →
      `not-fired` → `DROP_FAILED`;
    - condition mismatch (pid or stamp differs at dispatch) → `not-fired`;
    - ack seen with the pane still present, or a malformed readback →
      `unverified`;
    - tmux unreachable → `unknown`;
    - the ack option name is unique per call and unset after readback.
  - **Live** (private tmux server, in the `test_frozen_respawn_atomic_live.sh`
    style):
    - a real stamped stand-in is killed and acked;
    - a pane killed out of band before dispatch yields no ack;
    - a `kill-server` plus restart before readback yields no ack;
    - **An incoming pane moved into the viewer's window**, at **two intervals**
      (`join-pane` driven by new pause points; only `drop_pre_store` and
      `close_pre_kill` exist today):
      - **early**: at `drop_expect_post_revalidate`, right after the 0d read
        (the interval where a companion listing would have run);
      - **late**: at `drop_expect_pre_kill`, after 4a and immediately before the
        step-5 dispatch.
      - In both: `killed` is acked, the viewer alone is gone, and the moved
        pane **and** the minimonitor are alive afterwards. The minimonitor has
        company, so it stays.
      - This pins pane-only retirement and the absence of a pre-close gate.
    - `drop_expect_pre_kill` also drives the out-of-band viewer-kill case
      above.
    - A third new pause point, `drop_expect_post_harvest` (between harvest and
      0d), drives the lost/unstamped-during-harvest cases live.
    - **Companion solitude**: with no join, after `killed` the minimonitor pane
      is untouched by the coordinator, and the window holds only it.
      - The live test asserts exactly that state. The minimonitor app's own
        `_check_auto_close` then owns closing it.
      - Assert that on the app side with the existing auto-close unit tests:
        grep for `_check_auto_close` tests and add one for "viewer pane gone,
        only self left ⇒ exits after the confirmations" if none covers it.
    - Control on the same fixture: the bare drop's window rule. Record whether
      it takes the moved pane too. This documents the residual the follow-up
      task owns; it is not asserted as desired behaviour.
    - A viewer moved to another window after the 0d read → `not-fired` (window
      clause), with both panes alive.
    - The viewer as the server's last pane → the keepalive holds the server,
      the ack is read, and the result is `killed`.
  - `kill_if_stamped` behaviour is unchanged (its existing tests and K3 stay
    green).
  - Same-id re-freeze (`standin_pid` differs) → `instance_changed`.
  - Live pane pid ≠ expected, stamp ≠ id, pane dead, or pane gone →
    `instance_changed`.
  - tmux unreachable → `DROP_FAILED|instance:…`.
  - Record changed after dispatch, before the claim → refused.
  - `kill_standin_acked`: the exact `if-shell` condition string (stamp **and**
    pid), and the ack `set-option` as the branch's **last** command.
  - CLI grammar: lone expect flag, duplicates or bad values → exit 2; no flags
    → today's behaviour.
- **`launch_in_tmux_identified`**:
  - argv parity with `launch_in_tmux` per branch, except for `-F`;
  - parsing of the id and pid fields, including malformed output.
- **Startup evidence** (`tests/test_minimonitor_pick_by_number.py`):
  - good samples through the dwell plus the final recheck → dispatch argv
    `… drop 7f3a2c1d --expect-pane %own --expect-standin-pid <pid>`;
  - **pid still "alive" per `_pid_alive`, but the incoming pane is gone (rc≠0)
    or reports a different pane id or pid** → no dispatch plus a warning;
  - `pane_dead == 1` → none;
  - a failing final recheck → none;
  - `launched is None` → none;
  - a launch error → none;
  - a UI veto → none.
- **Dialog results**:
  - frozen `p` ⇒ drop label set, kill label None;
  - `("pick", True)` ⇒ neither kill nor drop;
  - `("pick", False, DROP_FROZEN)` ⇒ the target is forwarded;
  - a drop result with no captured target ⇒ no drop.
- **`n`, both apps** (`tests/test_monitor_pick_launch_sites.py`):
  - a frozen Done child ⇒ no "will be killed" text, `may_close=False`, nothing
    killed;
  - ticked ⇒ the drop goes only through `_drop_after_startup` after the launch;
  - unticked ⇒ neither kill nor drop.
- **Unrelated callers keep their dispatch**:
  `KillConfirmRecheckTests.test_frozen_at_open_still_routes_to_the_leased_drop`
  and the sitrep-close tests pass **unchanged**, so `_drop_frozen(snap)` still
  dispatches the bare `drop <id>`. Add one assertion that its argv has no
  `--expect-*` flag.
- **Plan toggle**:
  - `i` / `I` `TaskDetailDialog` toggle renders as before (one `Markdown`
    swapped).
  - In the narrow pick dialog, press `p` twice; `#pick-decision` and its
    warnings stay mounted in both the Plan and Task views.

### Post-phase (risk mitigations)
- **nextsib_narrow_fit_test** (expanded for review finding 3). Both dialogs,
  narrow, at 40×16, 40×20 and 40×50, with realistic content:
  - long titles, plus `status="Done"` + a blocker + an already-running line + a
    badge for `p`;
  - long titles for both Current and Suggested for `n`, frozen and non-frozen.
  - Assertions:
    - (a) `_assert_controls_inside` for every Button and Checkbox;
    - (b) composited text shows the checkbox label, the **ticked** deletion
      warning and the primary button together;
    - (c) **decision information renders and is reachable with the keyboard**,
      at **both 40×16 and 40×20**, with a long title (wrapping over at least
      3 rows), in **both the Task and Plan views** of `p` (toggled with `p`)
      and in `n`:
      - **No overlap**: the scroll region and the dock region do not
        intersect, and the scroll is at least 3 rows.
      - In the narrow variant the dialog's flow children are exactly the scroll
        and the dock.
      - From the initially focused OK button, `shift+tab` / `tab` reaches the
        body scroll.
      - Then `home` shows the first decision line **in the composited text of
        the scroll region's rows**. A region check alone is not enough, since
        an overlapped region still reports its size.
      - Successive `down` presses reveal each further decision line in turn:
        readiness → dependency → running → title (`p`), Current → Suggested (`n`).
      - The destructive controls stay visible throughout.
  - A wide-layout control renders as before.
- **result_unpack_audit**:
  - `grep -n "action, payload = result\|= result$"` over `monitor_app.py` and
    `minimonitor_app.py`, covering every consumer of `NextSiblingDialog`,
    `TaskPickConfirmDialog` and the `ChooseSiblingModal` route.
  - Each consumer must read `result[0], result[1]` and call `wants_frozen_drop`.
  - One test per consumer with a 3-tuple drop result and one with a 2-tuple.

## Verification
- Targeted:
  `~/.aitask/venv/bin/python -m pytest tests/test_agent_freeze.py tests/test_minimonitor_pick_by_number.py tests/test_monitor_pick_launch_sites.py tests/test_monitor_unreadable_current_task.py tests/test_monitor_markup_literal_sinks.py tests/test_monitor_sibling_row_render.py tests/test_monitor_frozen_filter.py -q`,
  plus any `tests/test_agent_launch*` module covering `launch_in_tmux`.
- `grep -l "aitask_frozen.sh.*drop\|kill_if_stamped" tests/*.sh`: run each,
  including `tests/test_frozen_respawn_atomic_live.sh` (K3 pins
  `kill_if_stamped`).
- `bash tests/run_all_python_tests.sh`, reading only the final verdict line.
- `shellcheck .aitask-scripts/aitask_frozen.sh`.
- `python3 website/check_links.py --build` after the doc edit.
- Step 9 (Post-Implementation): archival and gates per the shared workflow.

## Risk

### Code-health risk: medium
- NextSiblingDialog/TaskPickConfirmDialog narrow layout can clip controls or decision text on a short minimonitor pane (t1818 class) · severity: low (residual — addressed by inline post-phase nextsib_narrow_fit_test and the body/dock restructure) · → mitigation: inline post-phase nextsib_narrow_fit_test
- Optional third result element widens two dialogs' result contract; a 2-tuple unpack in a consumer would crash on a drop result · severity: low (residual — addressed by inline post-phase result_unpack_audit) · → mitigation: inline post-phase result_unpack_audit
- The irreversible-deletion coordinator gains an expectation-bound path: pre- and post-harvest instance checks, a pid-bound kill, positive retirement evidence. A wrong check could refuse legitimate opt-in drops or let a stale one through; bare drops are untouched · severity: medium · → mitigation: none (covered by the step 7 coordinator tests: completed-restore interval, viewer lost or unstamped during harvest, inconclusive readback, bare-drop parity)
- Pre-existing: a bare `k` drop can still delete a record that an in-place restore made `live` · severity: medium · → mitigation: none (out of scope by design; becomes a follow-up task at Step 8)

### Goal-achievement risk: low
- Drop-outcome toast is lost when the minimonitor dies with the collapsed window (accepted by the task; full monitor `n` surfaces it) · severity: low · → mitigation: none
- A bounded 5 s startup dwell cannot prove an agent that fails later (e.g. auth after 10 s) is healthy · severity: low · → mitigation: none (deliberate bound; drop still harvests the capture into the sitrep store before deleting)

### Planned mitigations
- timing: post-phase | name: nextsib_narrow_fit_test | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: narrow dialog overflow of controls and decision text | desc: region-fit, visible-control and reachable-decision-text tests for both narrow dialogs at 40x16/40x20/40x50
- timing: post-phase | name: result_unpack_audit | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: widened dialog result contract | desc: audit every dialog-result consumer for 2-tuple unpacks and test each with a 3-tuple drop result

## Implementation notes (Step 7)

All steps 1–7 and both post-phase mitigations are implemented. Deviations from
the plan text:

- **Spike result** (tmux 3.8a, private server): `set-option -s @x` accepts a
  user option at server scope; the branch's trailing set-option runs after its
  `kill-pane` of the very target; `show-options -sqv` on an unset option is rc 0
  and empty; `if-shell -t` on a gone pane is rc 1 and runs nothing. No `-g`
  fallback was needed. Recorded in `kill_standin_acked`'s docstring and pinned
  by `tests/test_frozen_bound_drop_live.sh` Part A.
- **`standin_identity` also returns `window_id`** (as the plan's step 4 said),
  so the kill's window clause comes from the 0d read; no separate snapshot.
- **Pause points**: `drop_expect_post_harvest`, `drop_expect_post_revalidate`,
  `drop_expect_pre_kill` (plus `kill_acked_dispatch` inside the helper).
- **Live coverage split**: the helper-level tmux facts (kill + ack,
  out-of-band kill, pid/stamp mismatch, join → pane-only, moved viewer, server
  option dies with a restart, `standin_identity`) run on a real private server
  (`tests/test_frozen_bound_drop_live.sh`, 24 assertions). The coordinator-level
  interval cases (join at `drop_expect_post_revalidate` and
  `drop_expect_pre_kill`, lost / unstamped / pid-replaced during harvest,
  server restart before readback, last-pane keepalive) run on the stateful
  `WindowTmux` fake (`BoundDropTests`, 24 tests), which gained server-scoped
  options and `restart_server()`. The bare drop's window-rule control on a live
  join was not added; the residual is the follow-up task's to measure.
- **Checkbox label** is the fixed `drop frozen agent`; the target
  (`t<id> · <status> · <window>`) is a decision line in the body scroll, so the
  nowrap label never truncates in the 30-cell narrow width.
- **`NextSiblingDialog(offer_drop=…)`**: a frozen pane whose instance cannot
  be named (missing pid / record) is still described as kept
  ("kept; drop it with k") but gets no box — without it the dialog would fall
  back to the "will be killed" text.
- **`frozen_sitrep_badge_text`** added (plain-text badge for dialog bodies).
- **Detail text** is `DELETES its capture, no undo` (28 cells; the em-dash form
  was 29).
- **Narrow button margins** are 0 in both dialogs, for every narrow use (the
  7-row dock budget); the pre-existing t2057 negative control in
  `test_minimonitor_pick_by_number.py` now asserts the long frozen note renders
  in full, since decision lines moved out of the dock.
- **`launch_in_tmux`'s new-session branch** was factored into
  `_spawn_new_session` / `_switch_to_new_session`, shared by
  `launch_in_tmux_identified`; behaviour unchanged (its tests pass untouched).
- Minimonitor solitude auto-close is already covered by
  `tests/test_minimonitor_auto_close_guard.py`
  (`test_exit_requires_two_consecutive_verified_empty`); no new test needed.
- Not run (refuse to run inside tmux by design; override is for dedicated CI
  boxes): `test_cleanup_rule_parity.sh`, `test_frozen_agents_acceptance.sh`,
  `test_restore_flows_live.sh`, `test_scratchpad_spawn_live.sh`.
- **`n` flow tests are one class.** `NextFlowTests` runs each case on both apps
  with `subTest`; a test-carrying `_NextFlow` base with two subclasses tripped
  `test_collection_structure`'s inherited-test rule. A mutant disabling
  monitor's drop forwarding failed 3 of its 5 tests.
- **Full suite** (`run_all_python_tests.sh`, -n 4): 3 failures, none from this
  change — the collection rule above (fixed); `test_sitrep_focus.py::
  HarvestTimeoutTests::test_pre_fix_control_naive_runner_orphan_writes`
  (timing control, passes alone 3/3); and
  `test_screenshots_session_live.py::AgentsDatasetTests::test_the_shipped_multi_pane_recipes_replay`
  (`sitrep_window|step 2|'harvest' never appeared within 30s`), which fails
  identically on a clean HEAD 45c4c7372 worktree.

## Post-Review Changes

### Change Request 1 (2026-12-15 12:10)
- **Requested by user:** five review concerns — new-session pane identity
  (blocking), sibling dialog initial focus (blocking), deletion wording in the
  docs (blocking), synchronous startup polling (follow-up), duplicated pane
  launchers (follow-up). All verified valid; all five addressed here.
- **Changes made:**
  1. `launch_in_tmux_identified` no longer lists panes after `new-session`
     (a hook-split pane could be returned and outlive the real agent): a
     new-session launch is launched but returns `(None, None, None)`, so the
     drop is withheld with "frozen agent kept". `new-session -P` is not used
     because the gateway's first-server rungs (systemd service / setsid) do not
     return the reply. The window and split branches now delegate to
     `launch_window_pane` / `launch_split_pane` (concern 5).
  2. `NextSiblingDialog.on_mount` focuses **Pick**; Enter on the untouched
     dialog (narrow 40×20 and wide, frozen and live) returns `("pick", id)`
     with no drop; Tab still reaches the body and the drop box.
  3. Docs: the drop deletes the kept capture; the harvest before it keeps
     only items from the agent's wrap-up, if any; the exit check covers only
     the startup check; a new-session launch always keeps the frozen agent.
  4. `_startup_tick` / `_startup_sample_ok` are async and sample through
     `tmux_run_async`; Textual awaits each tick before the next (probed: no
     overlap). A tick that finishes while a read is in flight returns `done`.
- **Files affected:** `.aitask-scripts/lib/agent_launch_utils.py`,
  `.aitask-scripts/monitor/monitor_shared.py`,
  `tests/test_launch_in_tmux_pane_pid.py`, `tests/test_pick_frozen_drop.py`,
  `website/content/docs/tuis/{minimonitor,monitor}/{how-to,reference}.md`.
- **Tests:** 92 affected modules 3353 passed; minimonitor pin live 10 passed.
  Mutant (no `on_mount` focus) fails the Enter test.
- **Concern resolutions:** deletion documentation — fixed (minimonitor and
  monitor how-to and reference pages).

### Change Request 2 (2026-12-15 13:00)
- **Requested by user:** (1) startup timer cancellation — `finish()` stopped
  the Textual timer before the final async read, and `Timer.stop()` cancels
  the task running the callback, so no drop was ever dispatched (blocking);
  (2) new-session drop support — identify a new session from
  `new-session -P` on the running-server path instead of always withholding
  (blocking). Both verified (probe: stop-then-await → `CancelledError`).
- **Changes made:**
  1. `_startup_tick` marks the state done after the dwell, then runs the
     final read, veto and dispatch, and stops the timer in a `finally` with no
     await after it; `not_running` stops it last too. New real-timer
     regression (real `set_interval`, yielding gateway, shortened dwell);
     re-adding the early stop fails it (nothing dispatched).
  2. `_new_session_identified`: with a server running, the gateway's
     `run(["new-session", "-d", "-P", "-F", fmt, …])` — the same argv, spawn
     env and binary spelling as `new_session_argv`'s attach rung, plus the
     print flags — and the identity comes from that reply. No server: the
     persistent rungs, unidentified (fail-safe kept). `tmux_exec.py` was not
     edited (another session's uncommitted t2522 hunk is in it).
     Live Part L in `tests/test_frozen_bound_drop_live.sh`: an
     `after-new-session` hook splits a long-running pane in front and the
     launched command exits early; the launcher reports the launched pane and
     pid (31/31). A mutant taking the first `list-panes` row fails L3/L4/L6.
  3. Docs: the "new tmux session always keeps the frozen agent" sentences
     were removed from the four pages (from a monitor the server is always
     running, so the case is identified).
- **Files affected:** `.aitask-scripts/lib/agent_launch_utils.py`,
  `.aitask-scripts/monitor/monitor_shared.py`,
  `tests/test_launch_in_tmux_pane_pid.py`, `tests/test_pick_frozen_drop.py`,
  `tests/test_frozen_bound_drop_live.sh`,
  `website/content/docs/tuis/{minimonitor,monitor}/{how-to,reference}.md`.
- **Tests:** 93 modules (incl. `test_tmux_exec.py`) 3506 passed;
  `test_no_raw_tmux.sh` 5/5; live drop test 31/31; link check passed.
- **Concern resolutions:** none touched documentation facts beyond item 3
  (fixed on the four pages).

## Final Implementation Notes
- **Actual work done:** An opt-in, unticked **drop frozen agent** box in
  minimonitor `n` / `p` and monitor `n`. A ticked box launches the new agent
  through `launch_in_tmux_identified` (pane id + pid from the launch's own
  `-P` reply, for window, split and — on a running server — new-session
  placements), samples that pane every 0.5 s for 5 s through the async
  gateway, re-checks it, runs the UI veto, then dispatches
  `aitask_frozen.sh drop <id> --expect-pane %N --expect-standin-pid N`.
  The coordinator's bound path checks the instance in the store and live
  before and after harvest, keeps a keepalive session, and retires the viewer
  with an acknowledged, pane-only, window-bound kill
  (`kill_standin_acked`); only `killed` reaches the store delete. The bare
  drop (`k`, sitrep close, reconcile) is byte-identical. `NextSiblingDialog`
  no longer promises a kill on a frozen pane, focuses **Pick** initially, and
  both narrow dialogs keep decision text in a focusable scroll above a docked
  control block of ≤7 rows.
- **Deviations from plan:** listed under "Implementation notes (Step 7)" and
  the two Post-Review change requests above. Notable: new-session identity
  comes from `new-session -P` on a running server and stays unidentified
  (drop withheld) with no server; the startup tick is async and stops its
  timer only after dispatch; `n` flow tests are one `subTest` class.
- **Issues encountered:** `Timer.stop()` inside its own async callback
  cancels it at the next await (probed); a test-carrying base tripped
  `test_collection_structure`; another session's uncommitted hunk in
  `lib/tmux_exec.py` (t2522) ruled out a gateway edit, so the identified
  new-session launch uses the gateway's public `run()`.
- **Key decisions:** pane-only retirement with a server-scoped ack set by the
  branch's last command; identity only ever from a launch reply, never a
  listing; every unproven step keeps the capture.
- **Documentation review:** minimonitor/how-to.md, monitor/how-to.md,
  minimonitor/reference.md, monitor/reference.md (all intermediate/advanced)
  and development/framework-session.md (advanced): level=ok prose=ok
  reader=not-run(not-beginner) claims=ok, 0 unresolved, after three rounds
  (round 2 corrected the deletion wording; round 3 removed the new-session
  caveat). No page deleted or renamed.
- **Upstream defects identified:**
  - `.aitask-scripts/lib/agent_freeze.py:1703 — the bare drop_record path (k, sitrep harvest-and-close, reconcile) can delete a record that a completed in-place restore made live (standin_pid kept, lease_take accepts any state); refuse live in bare drops after checking those callers`
  - `website/screenshots/scenes/sitrep_window.yaml:19-24 — the recipe's 'harvest' wait never appears within 30s, failing tests/test_screenshots_session_live.py on clean HEAD 45c4c7372 (a concurrent session had an uncommitted rewrite of these steps at commit time)`
