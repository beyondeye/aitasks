---
Task: t2462_1_engine_close_census_exited_respawn.md
Parent Task: aitasks/t2462_frozen_viewers_open_close_dialog.md
Sibling Tasks: aitasks/t2462/t2462_2_*.md, aitasks/t2462/t2462_3_*.md, aitasks/t2462/t2462_4_*.md
Archived Sibling Plans: aiplans/archived/p2462/p2462_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-11 11:42
---

# t2462_1 — engine close census exited respawn

## Context

This is the first child of t2462: open and close frozen agents' viewer windows per repository, and make `q` close a viewer. It builds the engine verbs that the viewer `q` (t2462_2) and the `F` dialog (t2462_3) dispatch through `aitask_frozen.sh`.

Today:
- the only per-agent way to remove a viewer is `drop`, which deletes the record;
- `q` in a viewer leaves a dead pane (`remain-on-exit`) that reconcile respawns;
- `kill-pane` fires no `pane-died`, so a close has to remove the minimonitor explicitly.

This plan was extracted from the approved parent plan `aiplans/p2462_frozen_viewers_open_close_dialog.md` (eight review rounds; its concern table is at the end). The design decisions below are binding.

## Plan verification (2026-12-09, against HEAD 96ac87359)

The design holds. No other session has uncommitted edits in any file this plan touches. The checks found the following; each is folded into the steps below.

| # | Finding | Effect on the plan |
|---|---|---|
| V1 | Symbols are where the plan says, except `agent_freeze.main`, which is now at :1925 (not :1996). The respawn callers are at :1263 / :1287 / :1352 / :1446. drop's read-only preflight is :1740-1769. `respawn_if_stamped` is :935, and its `dispatched` out-parameter already exists (t2392). `reopen_one` is :704; `_fresh` :560 spawns the companion at :626, `_adopt` :639 at :688. | Line references refreshed. Locate by symbol. |
| V2 | No test pins drop's full ordered call sequence (`call_sequence` has no hits). | The pre-phase adds `test_drop_call_sequence_is_pinned`. |
| V3 | `tests/test_sitrep_window.py:1626` calls `agent_freeze._other_real_agents` directly. It is a second consumer, not a patch. | Step 1 updates it too. |
| V4 | `tests/test_agent_freeze.py:2295` (`test_the_ready_mark_is_cleared_BEFORE_every_respawn`) calls `_respawn_standin(AGENT_PANE, rid, lease)`. A keyword-only `require_dead` with no default would turn it into a TypeError. | That one call gains `require_dead=False`. Its assertions are unchanged, and it is the only edit to an existing `ReconcileTableTests` row. |
| V5 | `_pre_read` returns the same `("", "")` for three different replies: rc≠0, malformed output, and rc 0 with an empty pane field. `TmuxClient.run` returns stdout only, so a non-zero reply cannot be classified from its stderr. Only rc 0 with a well-formed two-field reply (empty `#{pane_id}`, non-empty `#{pid}`) is verified absence; that is the measured tmux 3.6a answer for a gone pane (`_pre_read` docstring, K4). | Review round 9 (R3): a new `_pre_read_verdict` (`present` / `absent` / `unknown`) is used **only** in `require_dead` mode, and `_pre_read` and its callers are untouched. See decision 1c. |
| V6 | Lease release. Today `_respawn_standin` never releases the lease (the reconcile pid exits and the store's grace takes over). An `aborting` record's lease must not be dropped mid-rollback. | The core releases the lease **only in `require_dead` mode**, on every outcome that did not commit (`moved`, `pane_live`, `respawn_failed`, `unknown`, `store_failed`, `bad_command`). With `require_dead=False` it issues no `lease-release`, so the store calls stay byte-identical. |
| V7 | `tmux_exec` has no window-id helper; `window_target(session, window)` builds `=S:W`. | `close_minimonitor` targets `list-panes -t @N` with the window id directly, through `frozen_ops.run`. A `@N` id is exact and unambiguous, and the gateway still carries the call. |
| V8 | `agent_launch_utils` does not import `agent_frozen_ops`, and `agent_freeze` already imports `agent_launch_utils`. | `close_minimonitor` imports `_COMPANION_START_COMMAND` lazily from `agent_launch_utils`. No constant moves. |
| V9 | The wrapper header pins it: `agent_freeze` must not import `agent_restore`, and `agent_reopen` imports `agent_restore`. | `close_root` (in `agent_freeze`) lists `frozen_ops.store_records("--state", "frozen", "--root", root)` and calls `close_record` for each record. It does not use the census. |
| V10 | `auto_spawn: true` arms `attach_companion_cleanup_hook`, whose `aitask_companion_cleanup.sh` runs raw `tmux` outside the gateway. Per `tests/lib/tmux_isolation.sh` that puts the live test in the **refuse** class. | `tests/test_frozen_close_live.sh` calls `require_clean_ait_server` **before** `require_isolated_tmux`, as `tests/test_monitor_shadow_spawn_live.sh` does. The companion runs a fixture `ait` stub (see the live-test step). |

## Review round 9 (user, 2026-12-09) — all three confirmed against the code

| # | Concern | Confirmed because | Resolution |
|---|---|---|---|
| R1 | **Frozen recovery race** (high, blocking) | Reconcile keys the respawn on the pane it observed **before** the lease (`observed_by_pane.get(rec["pane_id"])`), and nothing re-reads the record under the lease. Pause at `reconcile_pre_lease`, `close` the old viewer `%A`, `reopen` into `%B`, then resume: the dispatch on `%A` finds it absent, `pane_gone` commits `standin-respawned --pane ""` with the freshly taken nonce, and the record forgets `%B`. | In `require_dead` mode the core **re-reads the record under the lease, before any tmux action**. It acts only if the record is still `frozen` and still tracks the observed pane. Otherwise it returns the new outcome **`moved`**: no tmux, no write, lease released. Reconcile → `KEEP:<id>|moved`. An unreadable re-read → `unknown`. The lease makes this re-read final: `close`, `reopen` and `drop` all need that lease, so nobody can move the record between the re-read and the write (decision 1c). |
| R2 | **Close partial failure** (medium, blocking) | Decision 1 killed the viewer, then the minimonitor. If the process dies between the two, the snapshot dies with it. A retry finds the viewer pane absent, takes the `already_gone` branch, and never looks for the window's minimonitor, which then holds an otherwise empty window open. | **Reverse the order: the minimonitor goes first, then the viewer** (decision 1, steps 6-7). Every intermediate state is benign and retryable. A viewer without a minimonitor is a normal shape (the same as `auto_spawn: false`), and a retry runs the full guarded path again, identity checks included, on a fresh snapshot. A viewer kill that then fails is reported explicitly: `CLOSE_FAILED:<id>|kill:…|minimonitor:closed`. Bound helpers (shadow / scratchpad) keep drop's rule of dying only after the viewer is verified gone. A retry that finds the pane **verified gone** (`probe_pane_strict` → `gone`, R4; never a recycled `%N`) also runs `kill_bound_helpers` for it, so a crash after the viewer kill cannot strand them either. A partial failure is tested at each seam. |
| R4 | **Close absence evidence** (round 10, medium, blocking) | `probe_pane` returns `gone` for rc≠0 and for a malformed or empty reply (`agent_frozen_ops.py:453`), and `kill_if_stamped`'s after-read does the same (`:1039`). Close used both to decide whether it may clear the stored location. | Close decides absence only from **positive** evidence: the new `probe_pane_strict` (decision 2b). It is used (a) in close's preflight, by passing it to `_standin_preflight(…, probe=…)`, while drop keeps `probe_pane`; and (b) **after** the viewer kill, to verify it. `kill_if_stamped`'s `gone` is accepted only when the strict probe then also answers `gone`. A strict `present` gives `CLOSE_FAILED:<id>\|kill:pane not verified gone(present)`, and a strict `unknown` gives `CLOSE_FAILED:<id>\|kill:unverified`. Both keep the location and release the lease. Existing callers are unchanged. |
| R5 | **Companion cleanup outcome** (round 10, medium, blocking) | Step 6 went on to the viewer kill when `window_snapshot` was `None` or the cleanup verdict was `unknown`. After the viewer is gone, a retry has no verified window anchor, and a leftover minimonitor or helper can hold the window open. | **The minimonitor step is a gate.** `window_snapshot` returns `("ok", snap)` or `("unknown", why)`. `close_minimonitor` returns a closed verdict set, and the viewer is killed **only** on a definitive one: `closed` (the kill was dispatched and the strict after-read proves the pane absent), `none` (a successful fresh listing holds no managed minimonitor), or `kept:other_agents` (a deliberate keep). Anything else (`unknown:*`, `present:identity_changed`, `present:window_changed`) gives the retryable `CLOSE_FAILED:<id>\|minimonitor:<verdict>`: the viewer is untouched, the record unchanged, the lease released. The candidate is identified from the **fresh** listing by window id, so the snapshot only supplies the verified anchor, the window id and the server pid. |
| R6 | **Live crash retry** (round 10, low, follow-up, addressed here) | `_lease_stale` (`agent_sessions.py:718`) requires grace elapsed **and** a dead owner; the grace defaults to 60 s. `AITASKS_STALE_OP_GRACE` is honoured only under `AITASKS_TEST_MODE=1`. | The live test exports `AITASKS_TEST_MODE=1 AITASKS_STALE_OP_GRACE=1` (as `test_freeze_engine_live.sh:105` does). After `kill -KILL`, it **reaps** the background close (`wait $pid`), sleeps past the grace (`sleep 2`), and only then asserts the retry. The record's `op_owner_pid` must name the killed pid, so a retry that ran too early (`CLOSE_REFUSED\|in_flight`) shows up as a test failure, never as a flake. |
| R7 | **Viewer moves during close** (round 11, medium, blocking) | `kill_if_stamped`'s guard is the stamp alone (`#{==:#{@aitask_frozen},<id>}`), and a pane id and its options survive `join-pane` / `break-pane`. A move at `close_pre_kill` would kill the viewer in its new window, using a cleanup verdict that was taken for the old window, and strand the new window's managed minimonitor. | **One window binds the whole close.** (a) `close_minimonitor` requires the **stamped viewer itself** in the fresh listing of `snap.window_id`; otherwise → `unknown:viewer_moved` (the gate fails, nothing is killed). (b) The final viewer kill is bound to that window at dispatch: `kill_if_stamped(…, window_id=W)` makes the condition `#{&&:#{==:#{@aitask_frozen},<id>},#{==:#{window_id},W}}`. The new keyword defaults to `None`, which leaves the condition and every legacy caller byte-identical. (c) The strict post-kill probe reads `#{window_id}` too: our stamp on a pane in a window other than W → `CLOSE_FAILED:<id>\|kill:viewer_moved`, with the viewer and the location kept and the lease released. A retry snapshots the viewer's **new** window, closes that window's minimonitor, and kills the viewer there. |
| R3 | **Recovery pre-read** (medium, blocking) | See V5: `_pre_read` folds a non-zero reply, malformed output and real absence into one answer, so a `require_dead` caller would read an inconclusive reply as verified absence and clear a valid location. | A new `_pre_read_verdict(pane_id) -> (verdict, pane, server_pid)`, used only in `require_dead` mode. The verdict is `absent` only for rc 0 with exactly two fields, an empty pane field and a non-empty server pid. It is `present` for a non-empty pane field, and **`unknown` for everything else** (unreachable, rc≠0, malformed). `unknown` → no dispatch, location kept, no write, lease released. `_pre_read` and all legacy callers (`kill_if_stamped`, freeze, restore, the `require_dead=False` path) are unchanged. Regression tests cover rc≠0 and malformed replies. |

## Round 12 (user, 2026-12-09): `q` when the viewer is in tmux's last window

**Reported:** in an isolated tmux 3.8 test, closing a viewer whose pane was the server's last one shut the server down (`exit-empty`) before the `run-shell -b` job could verify the kill and clear `pane_id`. The job died with the server, or survived with no server left to answer, so the kill went unverified and the record kept its stale location.

**Can close keep tmux alive just long enough? Yes, scoped to this close: a short-lived keepalive session (decision 1d).** It exists only for the few calls between the viewer kill and the store write, and only when that kill would otherwise empty the server. The three candidates:

| option | scope | verdict |
|---|---|---|
| **A. Keepalive session** (chosen) | This close, only when the viewer is the server's last pane | A detached `_ait_close_<rid>_<nonce8>` session (`-c /`, one `sleep 120` pane, an ownership marker, and the `_ait_control` style bounce hook) keeps the server up. The strict probe still has a session to resolve against, so "gone" stays positive evidence (R4). The close removes it as its last action. **It is self-limiting:** if the close is SIGKILLed, the `sleep` ends, the session dies, and the server exits as it would have. Cost: for at most a couple of seconds a terminal attached under `detach-on-destroy off` could land on it, and the hook detaches it at once, which is the same end state as today. |
| B. Toggle `exit-empty off` | Server-global option | Rejected. It changes server-wide state. A crashed close leaves an empty server that never exits. With zero sessions left, the strict `display-message` probe has nothing to resolve against, so the kill cannot be positively verified. |
| C. Write the store before the last-pane kill | Changes the close invariant | Rejected. It breaks verify-then-write: a declined or failed kill would leave a live viewer that the record no longer tracks. |

### Round 13 (user, 2026-12-10; reproduced on isolated tmux 3.8). All three are confirmed against the plan text.

| # | Concern | Why it holds | Resolution |
|---|---|---|---|
| K1 | **Final helper shutdown** (high, blocking) | 6b decided on the viewer's window alone (`window_panes == 1`). `kill_bound_helpers` runs after the viewer kill and before `standin-respawned`, and its targets can be the server's last panes, in any window or session (it is a whole-server sweep). The `already_gone` retry sweeps before saving too. | **The keepalive covers every removal up to the store write.** Its trigger is one strict whole-server read, `keepalive_needed(target)`: a `list-panes -a` in the native `bound_helper_sweep_format`. The removal set is the viewer (when present) plus `helper_panes.helpers_bound_to(<that listing minus the viewer row>, <target pane>)` (corrected in round 14, K4). The keepalive is needed iff **every** listed pane is in that set. It is evaluated (a) on the main path after the minimonitor gate, before the viewer kill, and (b) on the `already_gone` path before its helper sweep. An inconclusive listing → `CLOSE_FAILED:<id>\|keepalive:unverified`, with nothing removed and the lease released. `keepalive_stop` stays the very last action, **after** the store write, so the viewer kill, its verification, the helper sweep and the write all run with the server held up. |
| K2 | **Keepalive expiry** (medium, blocking) | An inherited `remain-on-exit on` keeps the expired `sleep` pane dead, so its session (and the server) outlive a crashed close. | Setup pins the keepalive's own options **locally**, and reads each one back before the keepalive counts as held: pane `remain-on-exit off` (`set-option -p -t <pane>`), and session `destroy-unattached off` (a never-attached keepalive must not be reaped early; Step 0 measures whether an inherited `on` applies). A failed set or read-back → the keepalive is torn down (guarded), and the close fails with `keepalive:setup`, before anything is removed. **Lifetime:** `KEEPALIVE_SECS = 120`, overridable only under `AITASKS_TEST_MODE=1` through `AITASKS_CLOSE_KEEPALIVE_SECS`, so the expiry can be tested in seconds. **Residual, stated:** a server running with `exit-unattached on` exits once its last client detaches, whatever sessions exist. No session-scoped fix exists for that, and close then reports `kill:unverified` / leaves the location for reconcile, as today. |
| K3 | **Move test fixture** (low, follow-up, addressed here) | `break-pane` of a window's sole pane leaves its window id unchanged (tmux 3.8, measured by the user), and at `close_pre_kill` the viewer is that window's sole pane, because its minimonitor was already removed. | Case 6b prepares a destination window W2 first, holding the fixture minimonitor stub. At the pause it runs `join-pane -d -s <viewer> -t <W2>` and **asserts the viewer's `#{window_id}` is now W2 (≠ W)** before `kill -CONT`. Without that the case fails as "fixture did not move the viewer". |

### Round 14 (user, 2026-12-11; both confirmed against the code)

| # | Concern | Why it holds | Resolution |
|---|---|---|---|
| K4 | **Helper prediction** (high, blocking) | `helpers_bound_to` (`helper_panes.py:170`) returns `[]` as soon as the target's own row is in the listing ("target alive ⇒ nothing"). Before the kill the viewer **is** listed, so the prediction always came back empty, and the viewer + bound helper case skipped the keepalive. `bound_helper_sweep_format` already starts with `#{pane_id}` (`_SWEEP_FIXED_FIELDS = 4` + targets), so prepending one made every row the wrong arity, and every row was silently skipped. | `keepalive_needed` lists with the **native** `bound_helper_sweep_format(FROZEN_OPTION)`, unchanged. It **validates the full listing**: rc 0, every line exactly the sweep arity, a well-formed `%N` pane id and numeric pids. Any bad row → `None` (unverified), never a skip. It then removes the viewer's own row (main path: the row must be there, else `None`) and passes the **remaining lines** to the unmodified `helpers_bound_to(…, viewer)`. Needed iff every remaining row is one of the returned helpers. `helpers_bound_to` and `kill_bound_helpers` are untouched, so the real sweep keeps its target-presence guard. The tests run the real parser on real-format listings before the kill (viewer row present → stripped → helper predicted) and after it (the sweep's own listing → the same helper). A pin test asserts `helpers_bound_to(<full listing incl. viewer>) == []`, so a regression to the unstripped call is caught. |
| K5 | **Keepalive setup ordering** (medium, blocking) | With an inherited `destroy-unattached on`, a detached `new-session` is reaped before the next separate tmux call can set the local override (measured by the user on tmux 3.8). | **Creation and every local setting go in one tmux command queue**, as `monitor_core`'s control-helper creation does (`monitor_core.py:1777-1782`): `new-session -d -P -F "#{session_id}\t#{pane_id}" -s <name> -c / "sleep <secs>" ; set-option -t =<name>: destroy-unattached off ; set-option -p -t =<name>: remain-on-exit off ; set-option -t =<name>: @aitask_close_keepalive <token> ; set-hook -t =<name>: client-session-changed <bounce>`. That is one gateway `run` call with `;` tokens. The targets are the fresh session's **exact name** (`session_target` → `=<name>`, gateway policy 2), unique through `<rid>_<nonce8>`. A duplicate name fails `new-session` and stops the queue, so nothing else is touched. The single pane of the new session is the active pane `=<name>:` resolves to. The read-backs stay separate, addressed by the `$ID` / `%P` the `-P` line returned: the marker, `destroy-unattached` = `off`, `remain-on-exit` = `off`, and that `%P` belongs to `$ID`. Tested with **both** inherited options `on`. |

No broader change is needed. drop has the same last-window shape (`kill-window` from a `run-shell -b` job), which is pre-existing and out of scope; offer it as a follow-up at Step 8b.

## Viewer lifecycle (the contract every child implements)

| Event | Viewer pane | Its minimonitor | Record |
|---|---|---|---|
| **Open**: `reopen <id>` from F or `ait ide` | Fresh window, or an adopted stranded viewer (existing `_fresh` / `_adopt`) | Started by `agent_restore._spawn_companion` → `maybe_spawn_minimonitor`. This is the normal launch path: it honours `tmux.minimonitor.auto_spawn` and the occupancy and lock gates, and arms the viewer pane's `pane-died` cleanup hook (`attach_companion_cleanup_hook`) | `frozen`, location set (`standin-respawned`) |
| **Close**: `close <id>` from F, or `q` in the stand-in | Stamp-guarded `kill-pane` | Guarded kill of the window's managed minimonitor when no other real occupant remains. The window goes with its last pane | `frozen`, location cleared, lease released |
| **Viewer process dies** (crash, or killed from outside; Ctrl+C stays the copy shortcut, `copy_or_quit_hint`) | Dead pane (`remain-on-exit`), still stamped | Kept: `aitask_companion_cleanup.sh` abstains for a dying frozen pane by design | `frozen`. The census reports **`exited`** right away. F's *Open* restarts it in place at once; otherwise a monitor's reconcile respawns it within one maintenance interval |
| **Drop** (`k`) | Killed | Goes with the window (existing drop) | Deleted |

`kill-pane` fires no `pane-died`, so close cannot rely on the hook. It removes the minimonitor explicitly. The hook still covers every exit that does fire it.

## Design decisions

### 1. `close` lives in `agent_freeze.py`, next to `drop`. It never runs `kill-window` and never harvests (the capture stays).

1. Take `_Lease`. `LEASE_HELD` → `CLOSE_REFUSED:<id>|in_flight`.
2. `store_show`. A missing record → `CLOSE_FAILED:<id>|no_record`.
3. The state must be `frozen`, else `CLOSE_SKIPPED:<id>|state:<s>`.
3b. **Expected pane** (`--expect-pane %N`, passed by both `q` and F). Under the lease, `rec.pane_id` must equal the expected pane. Otherwise → `CLOSE_REFUSED:<id>|not_tracked_pane`, and nothing is killed. This covers a stranded or stale viewer that carries the record's stamp while the record tracks another pane, and a record that moved between the caller's check and the dispatch. Every kill after this is still stamp-guarded on that same pane (`kill_if_stamped`), so the check and the kill name one pane.
4. Run `_standin_preflight(id, pane, probe=frozen_ops.probe_pane_strict)`, extracted from drop's read-only steps 0b and 1. drop calls it with the default `probe_pane`, so drop is unchanged (R4).
   - A survivor → `CLOSE_REFUSED:<id>|restore_survivor:…`.
   - The strict probe answers `unknown` (unreachable, rc≠0, malformed) → `CLOSE_FAILED:<id>|preflight:pane state unverified`, with the location kept.
5. Not ours (only on positive evidence):
   - an empty `pane_id` → `CLOSE_SKIPPED:<id>|already_closed`, with the lease released and no write;
   - a stale `pane_id` (strict `gone`, or strict `present` but not stamped with this id) goes straight to the write → `CLOSED:<id>|already_gone`. This is how a retry repairs a post-kill write failure. **When the probe verdict was `gone`** (verified absent on this server, so no live pane can be bound to that id), first run `kill_bound_helpers(stale_pane)` (R2). The keepalive check of step 6b (K1) comes before that sweep, and `keepalive_stop` comes after the write. A recycled `%N` (present, foreign stamp) gets no sweep.
6. **Minimonitor first, as a gate (R2, R5):** `_close_fail_at("minimonitor")`, then `(sv, snap) = window_snapshot(standin, expect_stamp=id)`.
   - `sv != "ok"` → `CLOSE_FAILED:<id>|minimonitor:unknown:<why>`. Nothing is killed, and the lease is released.
   - Otherwise `mv = close_minimonitor(snap, exclude={standin})`. Only `closed`, `none` or `kept:other_agents` lets the close continue. Every other verdict → `CLOSE_FAILED:<id>|minimonitor:<mv>`, with the viewer untouched, the record unchanged and the lease released. A retry redoes the whole sequence from a fresh, verified anchor.

   `pause_at("close_pre_kill")` comes after it.
7. `_close_fail_at("kill")`, then `kill_if_stamped(standin, window=False, window_id=snap.window_id)` (R7: the kill fires only while the viewer is still stamped **and** still in the window the cleanup verdict was taken for), then **`probe_pane_strict(standin)`** (R4). The viewer counts as gone only when `kill_if_stamped` says `gone` **and** the strict probe says `gone`. Otherwise → `CLOSE_FAILED:<id>|kill:<why>|minimonitor:<mv>`. `<why>` is:
   - `viewer_moved` when the strict probe shows our stamp in a window other than `snap.window_id` (R7);
   - otherwise the `kill_if_stamped` reason, `pane not verified gone(present)`, or `unverified`. The lease is released and the record and its location stay. A minimonitor already removed is named, so the partial result is explicit. Then `kill_bound_helpers(standin)` (only after the viewer is verified gone, as in drop).
6b. **Keepalive over the whole removal sequence (round 12, K1; decision 1d), between the minimonitor gate and the viewer kill.** `keepalive_needed(viewer, include_target=True)` does one strict whole-server `list-panes -a` in the native sweep format (rc 0 and every row well-formed, else `unknown`). The removal set is the viewer plus `helpers_bound_to(<listing minus the viewer row>, viewer)` (K4; decision 1d).
   - `unknown` → `CLOSE_FAILED:<id>|keepalive:unverified`, with the viewer untouched and the lease released.
   - **Needed** (every pane on the server is in the removal set) → `keep = keepalive_start(id, nonce)`. A failure (including K2's option setup) → `CLOSE_FAILED:<id>|keepalive:<why>`, with the viewer untouched.
   - Not needed → no keepalive (the common case: nothing changes).

   From here on, `keepalive_stop(keep)` runs in a `finally` on every exit path, as the **last** tmux action. It comes after the viewer kill and its verification, after the helper sweep, and after the store write. The `already_gone` branch (step 5) runs the same `keepalive_needed(stale_pane)` check (the viewer is absent, so the set is the bound helpers only) before its helper sweep, with the same `finally`.

   Residual: a pane removed by someone else between the listing and the removals could still empty the server. The window is a few tmux round trips, and the result is the pre-fix behaviour (an unverified kill, a location left for reconcile).
8. `pause_at("close_pre_store")`, `_close_fail_at("store")`, then `store("standin-respawned", id, --nonce, --pane "", --pane-pid 0)`. This is reconcile's gone-pane write: a legal `frozen → frozen` transition that clears the lease.

**Every crash point is recoverable (R2):**

| dies after | state left | retry |
|---|---|---|
| lease, before the minimonitor kill | unchanged (the lease is taken over: dead owner + elapsed grace) | full close |
| the viewer moved to another window after the cleanup (R7) | the old window's minimonitor gone; the viewer alive and stamped in its new window; the record unchanged (a reported `CLOSE_FAILED…\|kill:viewer_moved`) | full close against the new window: its minimonitor, then the viewer |
| an inconclusive snapshot, listing or minimonitor removal (R5) | unchanged, with the lease released (a reported `CLOSE_FAILED…\|minimonitor:…`, not a crash) | full close from a fresh, verified anchor |
| the minimonitor kill | viewer present without a minimonitor (a normal shape) | full close: fresh snapshot, no candidate, kill the viewer |
| the viewer kill, before helpers / store | viewer gone; the minimonitor already gone; helpers possibly left; the record names the dead pane | `already_gone` (probe `gone`) → helper sweep → write |
| the store write failed | the same, with the lease released | the same |
   - Nonce mismatch → `CLOSE_ABORTED:<id>|raced`.
   - Any other failure → `CLOSE_FAILED:<id>|store:…`, with the lease released.
   - Success → `CLOSED:<id>|<pane>|minimonitor:<closed|none|kept:other_agents>` (R5: an uncertain cleanup never reaches this line).

After a close, `reconcile` reads `KEEP:<id>|pane_gone`, and `reopen` classifies the record `gone` and opens it fresh, with its minimonitor.

Close acts on the record's **tracked** pane, live or exited. A dead stamped pane is still present, so `_standin_preflight` reports `must_kill`, and close removes the pane and its minimonitor. A stranded viewer is reported by the census, and F offers only *open* for it (open adopts it).

### 1d. The last-pane keepalive (round 12), in `agent_frozen_ops`

```
keepalive_needed(target_pane, *, include_target) -> bool | None   # None = unverified (K1)
keepalive_start(record_id, nonce) -> Keepalive(session_id, pane_id, name, token)
keepalive_stop(keep) -> None   # best effort; never raises
```
- **Need (K1, K4):** one `list-panes -a -F <helper_panes.bound_helper_sweep_format(FROZEN_OPTION)>`, the native format, unchanged; its first field is already `#{pane_id}`.
  1. **Validate everything:** rc≠0, or any line (split on `"\n"`, per line, dropping only the one trailing empty line) that is not exactly the sweep arity, or has a malformed `%N` / pid → `None`. A bad row is never skipped here.
  2. **Strip the target's row.** On the main path (`include_target=True`) the viewer's row must be present; a missing row → `None`. On the `already_gone` path (`include_target=False`) the target must be absent; a present row → `None`.
  3. `helpers = helpers_bound_to("\n".join(<remaining lines>), target)`: the unmodified parser, which would return `[]` if the target row were left in (K4).
  4. True iff every remaining row's pane id is in `helpers`. With no remaining rows it is True: the target is the server's last pane.

  `kill_bound_helpers` keeps its own listing and its target-presence guard, so after the kill it re-derives the same set from the server.
- **Create (K5): one tmux command queue, one gateway `run` call** with `;` tokens (`tmux_exec.creates_pane` sees `new-session` and routes it to a subprocess). This follows `monitor_core`'s control-helper creation (`monitor_core.py:1777-1782`). `<name>` is `_ait_close_<rid>_<nonce8>`, and `S` = `session_target(<name>)` = `=<name>`:
  ```
  new-session -d -P -F "#{session_id}\t#{pane_id}" -s <name> -c / "sleep <KEEPALIVE_SECS>" ;
  set-option -t S: destroy-unattached off ;
  set-option -p -t S: remain-on-exit off ;
  set-option -t S: @aitask_close_keepalive <token> ;
  set-hook -t S: client-session-changed <bounce>
  ```
  The local overrides (K2) therefore land before control returns to the server loop, so an inherited `destroy-unattached on` cannot reap the session first, and an inherited `remain-on-exit on` cannot retain its expired pane. `S:` is the fresh session's exact name. `<rid>_<nonce8>` makes it unique, and a duplicate fails `new-session`, which aborts the rest of the queue. The new session has one pane, which is the active pane `S:` resolves to for `-p`. `KEEPALIVE_SECS = 120`, overridable only under `AITASKS_TEST_MODE=1` through `AITASKS_CLOSE_KEEPALIVE_SECS`. The token is a fresh `secrets.token_hex(8)`. Every value spliced into the queue is validated first: the name `^[A-Za-z0-9_]+$`, the token hex, the seconds an integer.
- **The bounce hook** is a new `tmux_exec.close_keepalive_bounce_hook(name)` with the same shape as `AIT_CONTROL_BOUNCE_HOOK`: tmux commands only, guarded when the hook runs, not a control client, still in this session, `detach-client` when it is the only session, else `switch-client -n`. A terminal that tmux moves here when its session is destroyed under `detach-on-destroy off` is detached, which is today's end state.
- **Verify (separate calls, addressed by the `$ID` / `%P` the `-P` line returned, never by name):** the `-P` line must parse as `$N\t%N`. Then read back:
  - the marker, `show-options -qv -t $ID: @aitask_close_keepalive`;
  - **the two local overrides**, `show-options -pqv -t %P remain-on-exit` = `off` and `show-options -qv -t $ID: destroy-unattached` = `off` (K2);
  - that `%P` is in `$ID` (`display-message -p -t %P "#{session_id}"`). A mismatch, or any failed step → kill what was created (guarded, below), and `keepalive_start` raises. The close maps that to `CLOSE_FAILED:<id>|keepalive:setup:<why>`, before anything is removed.
- **Stop:** `if-shell -F -t $ID: "#{==:#{@aitask_close_keepalive},<token>}" "kill-session -t $ID"`. It is guarded on the token, so a recycled `$ID` is never killed. The server then exits on its own if this was its last session. That is expected, and it is why stop is the last action: tmux SIGTERMs a still-running job when it exits.
- **Self-limiting:** if the close process dies before stop, the `sleep` ends. Its pane is not retained (local `remain-on-exit off`, K2), so the session dies and the server exits as it would have. Nothing global is changed, so nothing outlives the close. Residual: under a server option `exit-unattached on`, the server exits once its last client detaches, and no session can prevent that (stated in the docstring).
- **Test-only control:** `AITASKS_CLOSE_NO_KEEPALIVE=1` under `AITASKS_TEST_MODE=1` skips the keepalive, so the live test can show the failure it fixes (the pre-fix control).

### 1b. Open restarts an exited viewer in place

`classify_record` returns `tracked` for the record's own stamped pane **without looking at `claim.dead`**, so `reopen <id>` answered a dead viewer with `REOPEN_SKIPPED|pane_present`.

- `classify_record` stays unchanged, because `gone` and the `ait ide` offer rely on it.
- `reopen_one(<id>)` handles `tracked` with `claim.dead` as a **respawn in place**:
  1. take the lease;
  2. re-read the record and re-classify under the lease (survivor is still decided first, with its refusal);
  3. respawn the stand-in into the dead pane with the core shared with reconcile (decision 1c);
  4. **only on `respawned`** (a verified respawn *and* a successful store write): read `window_facts(pane)` for the session and window, call `_spawn_companion` through the normal path (a no-op while the window's minimonitor is still there), and return `REOPENED:<id>|respawned|<s>:<w>|<pane>`.

     | core outcome | reopen line | store |
     |---|---|---|
     | `moved` | `REOPEN_SKIPPED:<id>\|moved` (unreachable while reopen holds the lease, which it re-classified under; defined for completeness) | untouched (lease released) |
     | `pane_live` | `REOPEN_SKIPPED:<id>\|pane_present` | untouched |
     | `pane_gone` | `REOPEN_SKIPPED:<id>\|pane_vanished` | the gone-pane pair is committed; the record now classifies `gone` |
     | `respawn_failed` | `REOPEN_FAILED:<id>\|respawn refused` | untouched (lease released) |
     | `unknown:<…>` | `REOPEN_FAILED:<id>\|outcome unknown` | untouched: location kept, lease released |
     | `store_failed:<out>` | `REOPEN_FAILED:<id>\|store:<out>` | unchanged; the next reconcile or open repairs the live viewer |
     | `bad_command:<why>` | `REOPEN_FAILED:<id>\|<why>` | untouched (lease released) |

  A live tracked viewer still answers `REOPEN_SKIPPED|pane_present`, both before and under the lease.

### 1c. The shared respawn core requires the pane to still be dead

Reconcile observes "frozen + pane dead" **before** it takes the lease. By then, F's *Open* (or another reconcile) may already have restarted the viewer in the same pane with an identical stamp, and today's stamp-only guard would `respawn-pane -k` a live viewer.

- **`respawn_if_stamped` gains `require_dead: bool = False`.** When set:
  - the `if-shell -F` condition becomes `#{&&:#{==:#{<option>},<expect>},#{pane_dead}}`, so the ready-mark clear and the respawn run only if the pane is still dead **at dispatch**;
  - the after-read appends `\t#{pane_dead}` (six fields; the five-field form is unchanged without the flag);
  - a miss where the stamp still matches on the same server but `pane_dead` is not `1` → reason **`pane-live`**. A miss with `pane_dead == 1` stays `respawn-failed`.
- **In `require_dead` mode, `pane-gone` means verified absence only** (V5, R3):
  - the pre-read goes through **`_pre_read_verdict(pane_id)`**, the strict reader of decision 2b (`gone` is the absent verdict below):
    - `absent` (`gone`) **only** for rc 0 with the exact field count, an empty pane field and a non-empty server pid (the measured tmux 3.6a answer for a gone pane);
    - `present` for a non-empty pane field;
    - `unknown` for everything else: unreachable, rc≠0, malformed (the wrong field count, an empty server pid).

    `absent` → `pane-gone`, with no dispatch. `unknown` → **`unknown`**, with no dispatch.
  - after the dispatch: an after-read with rc≠0, or one that cannot be parsed (not six fields) → **`unknown`** (`dispatched["sent"]` tells the caller it went out);
  - `server-restarted` and `stamp-mismatch` stay verified outcomes;
  - `_pre_read` itself is unchanged, and so is every legacy caller (`kill_if_stamped`, freeze, restore, `require_dead=False`).

  Without `require_dead`, every condition, reason and read is byte-identical to today (including `pane-gone` on an after-read failure).
- **`frozen_ops.respawn_standin_in_place(pane_id, record_id, nonce, *, require_dead) -> Outcome`** is the core, extracted from `agent_freeze._respawn_standin`. `require_dead` is **a keyword with no default**. The sequence:
  1. **`require_dead` only — re-read under the lease (R1).** The caller holds the lease (`nonce`) before calling. Run `store_show(record_id)`:
     - `{}` (unreadable or gone) → `unknown:reread`;
     - `state != frozen`, or `pane_id != <the pane passed in>` → **`moved`**.

     Both issue no tmux call and no write, and release the lease. Nobody else can move the record while this lease is held (`close`, `reopen`, `drop` and other reconciles all take it), so the check holds up to the write. With `require_dead=False` this step does not run (no extra store call).
  2. `standin_command` (a `ValueError` gives `bad_command`);
  3. `pause_at("respawn_in_place")`;
  4. `respawn_if_stamped(..., unset=STANDIN_READY_OPTION, require_dead=...)`;
  5. the write.

  The outcomes:
  - `moved`: the record no longer tracks this pane (or left `frozen`) under the lease; no tmux call, no write;
  - `respawned(pane, pid)`: fired, and `standin-respawned` committed;
  - `pane_live`: no write;
  - `pane_gone`: verified absence, and the gone-pane pair committed;
  - `respawn_failed`: no write;
  - **`unknown:<before|after>_dispatch`**: no write, and the location (`pane_id`) kept;
  - `store_failed:<out>`: fired, but the write failed;
  - `bad_command:<why>`.

  **Lease (V6):** with `require_dead=True`, every outcome that did not commit calls `lease-release --nonce`. With `False`, nothing is released (today's behaviour).

  | caller | `require_dead` | why |
  |---|---|---|
  | `_reconcile_frozen` (:1287) | **True** | recovery of an exited viewer; the race above |
  | `agent_reopen.reopen_one`, exited viewer (new) | **True** | the same recovery, started from F |
  | `_reconcile_freezing` (:1263) | False | completes a freeze; the pane is known dead and stamped |
  | `_reconcile_restoring` abort (:1352), incl. the session-mismatch rollback | False | **intentionally replaces a still-live restore process** |
  | `_reconcile_aborting` (:1446) | False | finishes that rollback; the pane may hold the live restore process |

  `_respawn_standin(pane_id, record_id, lease, *, require_dead)` keeps its job: `nonce = lease()` first, then the core, then the outcome mapped to today's wire lines. With `require_dead=False` the lines are identical to today: `STANDIN:` / `STANDIN:|pane_gone` / `RECONCILE_FAILED:|respawn refused` / `RECONCILE_FAILED:|<out>`.
- **Reconcile's mapping in `require_dead` mode:**
  - **`moved` → `KEEP:<id>|moved`** (R1), with no write and the lease released. The record's current location (for example a viewer reopened into a new pane while reconcile was paused) stays recorded;
  - `respawned` → `STANDIN:<id>`;
  - `pane_gone` → `STANDIN:<id>|pane_gone`;
  - `respawn_failed` → `RECONCILE_FAILED:<id>|respawn refused`;
  - `unknown` → `RECONCILE_FAILED:<id>|outcome unknown:<…>`, retried on the next pass;
  - `store_failed` / `bad_command` → `RECONCILE_FAILED:<id>|…`;
  - **`pane_live` → `KEEP:<id>|pane_live`**, with no store write. This is the fix: the old code would have committed the gone-pane pair over a live viewer.
- **Pause seam:** `pause_at("reconcile_pre_lease")` goes in `_reconcile_frozen` right after the dead-pane observation and before `_respawn_standin` (which takes the lease).
- `reopen --root` (and so `ait ide`) is unchanged: it still uses `classify()`, which skips tracked records.

### 2. Minimonitor cleanup is identity-carrying, managed-minimonitor-only, and guarded (in `agent_frozen_ops`)

```
window_snapshot(anchor, *, expect_stamp) -> ("ok", WindowSnapshot) | ("unknown", why)
```
One `list-panes -t <anchor> -F` with `FROZEN_AWARE_PANE_FORMAT`, `#{window_id}`, `#{window_panes}`, `#{pid}`, and `#{pane_start_command}` last. It is `unknown` (fail closed, R5) when:
- the listing fails (any rc≠0) or a row is malformed;
- the anchor is missing from the listing;
- the anchor's `@aitask_frozen` is not `expect_stamp` (a recycled or moved `%N` carries no matching stamp).

```
close_minimonitor(snap, *, exclude) -> (verdict, pane)
```
The verdict set is closed (R5). The definitive verdicts are `closed`, `none` and `kept:other_agents`; the inconclusive ones are `unknown:<why>`, `present:identity_changed` and `present:window_changed`.

1. **Fresh listing by window id:** `list-panes -t <snap.window_id>` (V7). Any rc≠0, a malformed row, or a server pid different from the snapshot's → `unknown:listing` / `unknown:server_changed`, and nothing is dispatched. **The verified viewer (the anchor, still carrying `expect_stamp`) must be a row of this fresh listing**; otherwise → `unknown:viewer_moved` (R7).
2. **Occupants:** `classify_window_panes` + `count_other_real_agents` over the fresh rows not in `exclude` (the verified viewer; frozen panes count as real). Any other real occupant, including another frozen viewer → `kept:other_agents`.
3. **The managed minimonitor, identified from the fresh listing:**
   - start command `== agent_launch_utils._COMPANION_START_COMMAND` (lazy import, V8), and not dead;
   - its marker parses (`parse_monitor_marker`) to kind **`minimonitor`** and is alive (`monitor_marker_alive`), or it is unmarked and still booting.

   Never a candidate: a `monitor`-kind marker, a hand-started minimonitor in a shell, or a keyword-only cmdline match. No candidate on a successful fresh listing → **`none`** (confirmed absence). A minimonitor moved to another window simply is not in this window's fresh listing, which also gives `none`.
4. **The kill is one dispatch:** `if-shell -F -t <pane> "<cond>" "kill-pane -t <pane>"`. `cond` requires all of:
   - `#{pid}` = the server pid;
   - `#{window_id}` = W;
   - `#{window_panes}` = the fresh count;
   - `#{pane_pid}` = the snapshot `pane_pid`;
   - `#{pane_start_command}` = `ait minimonitor`;
   - the marker, or an empty marker for a booting companion.

   Call `pause_at("minimonitor_dispatch")` before the dispatch, then do a **strict** after-read (`probe_pane_strict`, R4/R5):
   - `gone` → **`closed`**;
   - `present` with the same identity, and the window member count changed → `present:window_changed`;
   - `present` otherwise → `present:identity_changed`;
   - `unknown` → `unknown:after_read`.

   The formats are old-tmux-safe. The docstring states the residual risk: a pane joining while another leaves at the same instant keeps the count equal.

### 2b. Positive absence evidence (R3, R4) — one strict reader, legacy readers untouched

`_strict_pane_read(pane_id, fields) -> (verdict, values)` sits in `agent_frozen_ops`. It runs `display-message -p -t <pane> "#{pane_id}\t<fields…>\t#{pid}"`:
- `TMUX_UNREACHABLE`, rc≠0, or the wrong field count → `unknown`;
- rc 0, an empty `#{pane_id}` and a non-empty `#{pid}` → `gone`. This is the measured tmux 3.6a answer for a gone pane: pane-scoped fields are empty and server-scoped fields expand;
- an empty `#{pid}` → `unknown`;
- a non-empty `#{pane_id}` → `present` with the values.

It has two thin wrappers:
- `probe_pane_strict(pane_id)`: the `probe_pane` facts (`pane_id` / `frozen` / `dead`) plus `window_id` (R7), with the strict verdict, for close;
- `_pre_read_verdict(pane_id)`: `(pane, server_pid)` with the strict verdict, for `respawn_if_stamped(require_dead=True)`.

`probe_pane`, `_pre_read`, `kill_if_stamped` and every legacy caller (drop, restore, freeze, `require_dead=False`) keep their current semantics. `kill_if_stamped` gains only the keyword `window_id: str | None = None` (R7). When it is set, the dispatch condition becomes `#{&&:#{==:#{<option>},<expect>},#{==:#{window_id},<W>}}`; when it is `None`, the condition, reads and verdicts are byte-identical.

### 5. Census (`agent_reopen.py`), for F only

```
census --root <path> | --all-roots
CENSUS_ROOT:<state>|<name>|<open>|<exited>|<closed>|<stranded>|<survivor>|<errors>|<root>
CENSUS:<id>|<kind>|<pane>|<window>|<task_id>|<frozen_at>|<root>
CENSUS_ERROR:<id>|<reason>|<root>
CENSUS_COUNT:<n>
```
- It is built on `_classified(None)` (or `_classified(root)`) and `root_states()`, with one store read and one claims listing.
- `kind` is `classify_record`'s kind, refined: `tracked` + `claim.dead` → **`exited`**; other `tracked` → `open`; then `stranded` / `gone` / `survivor`. Survivor is still decided first. A stale `pane_id` with no viewer reads `gone`. `<closed>` counts the `gone` records.
- `<pane>` is the tracked claim's pane for `open` / `exited` records, and `-` otherwise. F passes it as `--expect-pane`.
- The root is the last field, verbatim. Text goes through `_field()`.
- The grouping and `root_unprintable` handling shared with `gone_all_roots` are factored into one helper (`_group_by_root`), and `gone_all_roots` output stays byte-identical.

### 6. One root-eligibility rule

`root_actionable(state, root, current_root) := state == "ok" or canonical(root) == canonical(current_root)`. This is the `ide_frozen_offer.sh` `_ide_frozen_actionable` rule, and the only predicate used to render, toggle and dispatch. It is consumed by t2462_3; nothing in this child needs it beyond the census's `<state>` field.

## Implementation

Files:
- `lib/agent_freeze.py`
- `lib/agent_frozen_ops.py`
- `lib/agent_reopen.py`
- `aitask_frozen.sh`
- tests

### Step 0 — feasibility check for the last-pane close (round 12, user-requested; before any code)

Measure on the installed tmux (3.8), in the isolated harness (`require_clean_ait_server`, then `require_isolated_tmux`). Use a scratch script under the session scratchpad, not a test file yet.
1. **Control (round 15, scratch driver only):** the `close` verb and its keepalive bypass do not exist before Step 4, so Step 0 never calls them. On a server whose only session and window holds a stamped `fake_standin.sh` pane, run a scratch driver script detached through `run-shell -b`. The driver kills that pane, then tries a `display-message` and writes a marker file after each step. Confirm the server exits and the driver's post-kill steps never complete, or find no server to answer. This reproduces the report. The exact detached `close` command and its `AITASKS_CLOSE_NO_KEEPALIVE=1` bypass control are exercised only in live case 9, after implementation.
2. **Keepalive:** by hand, create a detached session `-c / "sleep 120"`, then `kill-pane` the viewer. Confirm:
   - (a) the server survives;
   - (b) `display-message -p -t <gone pane> "#{pane_id}\t#{pid}"` answers rc 0 with an empty pane field and a pid. That is the strict `gone` shape R4 needs;
   - (c) a token-guarded `kill-session` of the keepalive then lets the server exit.
3. **Client:** if `script` is available, attach a real client under `detach-on-destroy off` and repeat 2. Confirm the bounce hook detaches it.
4. **K1, K4:** the viewer alone in its window, plus a bound helper (a pane carrying `@aitask_shadow_target=<viewer>`) as the server's only other pane, in another window. Confirm that a scratch driver killing the viewer and then the helper loses the server at the helper kill (no `close` verb yet). Then feed the real `list-panes -a -F <bound_helper_sweep_format>` output to the real parser:
   - `helpers_bound_to(<full>)` is `[]`;
   - `keepalive_needed` (viewer row stripped) is True;
   - after the viewer kill, the sweep's own listing yields the helper.
5. **K2, K5:** first give the fixture's own detached session a local `set-option -t <fixture>: destroy-unattached off`, so the global setting cannot reap it (round 15). Then, with **both** `set -g remain-on-exit on` and `set -g destroy-unattached on`:
   - **(a)** a creation followed by **separate** `set-option` calls finds the session already reaped (the user's observation, the control);
   - **(b)** the single-queue creation survives, its read-backs answer `off`, and with a 2 s lifetime and nothing else done it is gone after about 3 s;
   - **(c)** a single queue that **keeps** the local `destroy-unattached off` and omits **only** the local `remain-on-exit off` leaves a dead-pane session past the lifetime (the K2 control).

Record the measurements in the plan's Final Implementation Notes. **Contingency:** if 2b fails, the last-pane post-kill verification uses `list-panes -a` (rc 0 with no row carrying this pane id **and** this stamp) as its positive-absence evidence. If 2a fails, stop and report; do not widen the scope without asking.

### Pre-phase (risk mitigations)

1. [characterize_drop_kill_sequence] Run `python3 -m pytest tests/test_agent_freeze.py -k "DropVerbTests or DropHelperSweepTests or DropObservedDuringHarvestTests"` and record that it is green. No pin exists (V2), so add `test_drop_call_sequence_is_pinned` to `DropVerbTests`:
   - it records every `_FakeStore` verb and every `_FakeTmux` verb into one shared ordered log (wrap both `.run` / the store dispatch);
   - it asserts this order for a tracked, solo-window record: `lease-take` → harvest (`AITASK_SITREP_HARVEST_CMD` stub, or `skip_harvest=False` with the stubbed helper) → `show` → survivor `list-panes -a` → probe `display-message` → sibling `list-panes -t` → guarded `if-shell kill-window` → helper sweep `list-panes -a` → `drop`.

   Commit this test before steps 1-2, and re-run the selection after them: the log must be identical.

### Steps

1. Move `_other_real_agents` (`agent_freeze.py:1513`) to `agent_frozen_ops.other_real_agents`, called as `frozen_ops.other_real_agents` from drop. Update every test that patches the old name, plus `tests/test_sitrep_window.py:1626` (V3). `monitor_core`'s `classify_window_panes` / `count_other_real_agents` are already imported there or must be imported alongside the existing `monitor.monitor_core` import.
2. Extract `_standin_preflight(record_id, pane_id, *, probe=frozen_ops.probe_pane) -> (must_kill, probe_verdict, fail)` from drop's survivor scan and probe (:1740-1769). `fail` is `None` or the suffix (`restore_survivor:…` / `preflight:tmux unreachable` / `preflight:pane state unverified`); each caller turns it into its own `DROP_*` / `CLOSE_*` verb. drop passes nothing (the default `probe_pane`), so its output stays byte-identical and the pinned log is unchanged. Close passes `probe_pane_strict` (R4).
3. Add `_strict_pane_read`, `probe_pane_strict` and `_pre_read_verdict` (decision 2b), the `window_id` keyword on `kill_if_stamped` (R7), `keepalive_start` / `keepalive_stop` (decision 1d) plus `tmux_exec.close_keepalive_bounce_hook`, then `WindowSnapshot`, `window_snapshot` and `close_minimonitor` (decision 2, with R5's verdict set), to `agent_frozen_ops`.
   - Extend `_FakeTmux` in `tests/test_agent_frozen_ops.py` with `window_id`, `window_panes`, `pane_start_command`, `#{pid}` and `list-panes -t @W`.
   - Extend its `if-shell` evaluator for `#{&&:…}` chains of more than two operands (nest them binary, or teach the fake n-ary). The freeze fake already supports binary `&&`.
4. Add `close_record(record_id, *, expect_pane=None)` and `close_root(root)` (decisions 1, 3b; V9) to `agent_freeze.py`.
   - `_close_fail_at = frozen_ops.make_fail_at("AITASKS_CLOSE_FAIL_AT")` and `CLOSE_STAGES = ("claim", "preflight", "minimonitor", "kill", "store")`, in execution order (R2: the minimonitor goes before the viewer). Pause seams: `close_pre_kill` (between the two removals) and `close_pre_store`.
   - The `already_gone` branch runs `kill_bound_helpers` only when the probe verdict was `gone` (R2).
   - CLI in `main` (:1925): `close <id> [--expect-pane %N] | close <id> <id>… | close --root <path>`. `--expect-pane` takes exactly one id, and a value not matching `^%[0-9]+$` is a usage error (exit 2). Ids are validated with `agent_sessions.valid_id`.
   - Exit 1 when any line is `CLOSE_FAILED` / `CLOSE_REFUSED` / `CLOSE_ABORTED`.
4b. **Exited-viewer respawn** (decisions 1b, 1c):
   - `_pre_read_verdict` (from step 3) is used only here; `_pre_read` stays unchanged (R3);
   - add `require_dead` to `frozen_ops.respawn_if_stamped` (:935). In that mode it uses `_pre_read_verdict` and the six-field after-read;
   - add `pause_at("reconcile_pre_lease")` in `_reconcile_frozen` (:1281), before `_respawn_standin`;
   - move the respawn+commit core of `_respawn_standin` (:1191-1230) into `frozen_ops.respawn_standin_in_place`, with the `Outcome` type (a small dataclass: `kind`, `pane`, `pid`, `detail`), the R1 re-read under the lease (`require_dead` only), `pause_at("respawn_in_place")`, and the V6 lease rule;
   - `_respawn_standin(..., *, require_dead)`: only `_reconcile_frozen` passes True. Update the direct test call at `tests/test_agent_freeze.py:2295` with `require_dead=False` (V4);
   - reconcile maps the outcomes as in decision 1c, including `KEEP:<id>|pane_live`;
   - `agent_reopen.reopen_one`: route `tracked` + `claim.dead` to the core (inline lease, re-classification under the lease). Spawn the companion and report `REOPENED` only on `respawned`.
5. Add `census` (decision 5) to `agent_reopen.py`, plus the `_group_by_root` helper shared with `gone_all_roots`. Add `census` to the module's `_USAGE` and its `main` scope rules (the same exactly-one-scope rule as `gone`).
6. `aitask_frozen.sh`:
   - `close` → `$FREEZE_PY`, arity ≥2;
   - `census` joins the `gone|reopen|companions` case → `$REOPEN_PY`;
   - header: the verb list, the exit codes (`CLOSE_*`), and the `run-shell -b` note. Close kills the very pane a viewer runs in, so a viewer must dispatch it detached. When that pane is the server's last one, close holds a short-lived `_ait_close_*` keepalive session until the record is saved (decision 1d);
   - usage text.
7. **The open guarantee.** No code change is expected: `_fresh` (:626) and `_adopt` (:688) already call `_spawn_companion` → `maybe_spawn_minimonitor`, which arms the cleanup hook. Pin it with tests; if a test shows a gap, fix it here.
8. **Tests:**
   - `test_agent_frozen_ops.py`:
     - `KillIfStampedTests`, extended (R7): with `window_id=W`, a stamped pane in window W is killed; a stamped pane moved to W2 is **not** killed (the branch declines). Without `window_id`, the condition string is byte-identical to today's (pinned).
     - `StrictPaneReadTests` (R3/R4): unreachable / rc≠0 / the wrong field count / an empty `#{pid}` → `unknown`; rc 0 with an empty pane and a pid → `gone`; a pane id → `present`. `probe_pane` and `_pre_read` give their old answers on the same fake replies (legacy unchanged).
     - `WindowSnapshotTests`: an unstamped or recycled anchor → `unknown`; a listing failure → `unknown`; a malformed row → `unknown`; a stamped anchor → `ok`.
     - `CloseMinimonitorTests`:
       - viewer + managed minimonitor with `exclude={viewer}` → `closed` (the strict after-read says `gone`);
       - a live agent → `kept:other_agents`;
       - a second frozen viewer → `kept:other_agents`;
       - a booting managed minimonitor (no marker) → `closed`, with the empty-marker guard;
       - a `monitor`-kind marker, a hand-started minimonitor in a shell, or a keyword-only cmdline match is never a candidate → `none`;
       - the minimonitor moved to another window → `none`, and it is untouched;
       - a different `#{pid}` → `unknown:server_changed`, no dispatch;
       - **R5:** a failed fresh listing → `unknown:listing`, no dispatch;
       - **R7:** the viewer is absent from the fresh listing of `snap.window_id` (moved after the snapshot) → `unknown:viewer_moved`, no dispatch;
       - membership changed at `pause_at("minimonitor_dispatch")` (simulated by a fake hook) → `present:window_changed`;
       - the marker changed → `present:identity_changed`;
       - **R5:** after the dispatch, an inconclusive after-read (rc≠0 / malformed) → `unknown:after_read`.
     - `RespawnIfStampedTests`, extended:
       - `require_dead` with a live stamped pane → `pane-live`; nothing past the guard, the ready mark not cleared, no respawn;
       - a dead stamped pane fires;
       - the after-read fails after the dispatch (rc≠0), or is unparseable → `unknown` with `dispatched["sent"]`;
       - pre-read unreachable → `unknown`, no dispatch;
       - **R3:** a pre-read with rc≠0 (not unreachable) → `unknown`, no dispatch;
       - **R3:** a malformed pre-read (one field, three fields, or an empty server pid with rc 0) → `unknown`, no dispatch;
       - a pre-read with rc 0, two fields, an empty pane and a server pid → `pane-gone`, no dispatch. The fake needs a "gone pane answers rc 0 with empty pane-scoped fields" mode, which is the measured tmux 3.6a shape. The existing rc=1-for-missing behaviour stays the default, so legacy tests are untouched;
       - `_pre_read_verdict` unit table: each of the reply shapes above maps to its verdict;
       - `server-restarted` and `stamp-mismatch` unchanged;
       - without `require_dead`, the old behaviour (`pane-gone` on an after-read failure, the five-field after-read, the two-term condition) is unchanged.
     - `RespawnInPlaceTests`: each outcome (`moved`, `respawned`, `pane_live`, `pane_gone`, `respawn_failed`, `unknown`, `store_failed`, `bad_command`) with its store effect.
       - `unknown` after dispatch: no `standin-respawned`, one `lease-release` with the nonce, and `pane_id` kept.
       - **R1:** the record's `pane_id` differs from the passed pane → `moved`, **zero tmux calls**, no write, one `lease-release`. Also `state != frozen` → `moved`, and an unreadable re-read → `unknown:reread`, both with zero tmux calls.
       - **R3:** an inconclusive pre-read (rc≠0 / malformed) → `unknown:before_dispatch`, no write, `pane_id` kept.
       - `require_dead=False`: no re-read, and no `lease-release` on any outcome.
   - `test_agent_freeze.py`:
     - `CloseVerbTests`:
       - the record stays `frozen` with an empty `pane_id` and no lease;
       - no `kill-window` call; no harvest;
       - a recycled `%N` is left alone;
       - tmux unreachable → `CLOSE_FAILED`, lease released;
       - in flight → `CLOSE_REFUSED`;
       - a survivor is refused;
       - `--root`;
       - the grammar (usage errors, exit codes);
       - `--expect-pane` mismatch (stamped `%X`, `rec.pane_id == %Y`) → `CLOSE_REFUSED|not_tracked_pane`, nothing killed, record and lease unchanged;
       - the record moved at lease time → refused, nothing killed;
       - an exited (dead, stamped) tracked pane → the pane and its minimonitor are killed, and the record stays `frozen` with an empty `pane_id`;
       - **R2 order:** in the shared call log the minimonitor's guarded `kill-pane` comes before the viewer's guarded `kill-pane`, and helpers are swept after the viewer;
       - **R4, inconclusive absence keeps the location:**
         - a preflight strict probe with rc≠0 or a malformed reply → `CLOSE_FAILED|preflight:pane state unverified`; nothing is killed; `pane_id` and the lease are as before (the lease released);
         - `kill_if_stamped` reports `gone`, but the strict post-kill probe is `present` → `CLOSE_FAILED|kill:pane not verified gone(present)`, with `pane_id` kept;
         - the same with `unknown` → `CLOSE_FAILED|kill:unverified`, with `pane_id` kept;
         - drop over the same fake replies keeps its old verdicts (the pinned log is unchanged);
       - **R7, the viewer moves at `close_pre_kill`:** a fake pause hook moves the viewer into window W2, which holds a managed minimonitor. Expect `CLOSE_FAILED:<id>|kill:viewer_moved|minimonitor:closed`: the old window's minimonitor is gone, the viewer is alive and stamped in W2, W2's minimonitor is untouched, `pane_id` is kept and the lease released. A retry → `CLOSED:<id>|<pane>|minimonitor:closed`: W2's minimonitor is killed (by its window id), then the viewer, and no minimonitor is left. The viewer's dispatch condition in the log names W (first attempt) and then W2 (retry);
       - **Round 12, last-pane keepalive** (the fake gains `server_sessions` / `session_windows` / `window_panes`, plus `new-session` / `kill-session` / `set-hook` / `show-options`):
         - viewer + minimonitor as the server's only panes → in the log: minimonitor kill → keepalive `new-session` (marker set and read back, hook set) → the viewer's guarded kill → strict probe → `standin-respawned` → the token-guarded `kill-session`, **last**;
         - viewer beside a pane that is neither the viewer nor one of its bound helpers (anywhere on the server) → no `new-session`;
         - **K1:** the viewer plus a bound helper as the server's only panes, in different windows **or different sessions** → keepalive created. Order: keepalive → viewer kill → strict probe → **helper kill** → `standin-respawned` → `kill-session`, last;
         - **K1, `already_gone` retry** where the bound helper is the server's last pane → keepalive created before the sweep, write, then stop. A helper left beside another pane → no keepalive;
         - an inconclusive whole-server listing → `CLOSE_FAILED|keepalive:unverified`, nothing removed, no `new-session`;
         - `new-session` fails, or a read-back mismatches (the marker, `remain-on-exit`, `destroy-unattached`) → `CLOSE_FAILED|keepalive:setup:…`, the viewer untouched, and anything created is removed;
         - **K2, K5:**
           - the creation is **one** `run` call whose argv is `new-session … ; set-option -t =<name>: destroy-unattached off ; set-option -p -t =<name>: remain-on-exit off ; set-option … marker ; set-hook …` (pinned). No separate call sets `destroy-unattached` or `remain-on-exit`;
           - the read-backs that follow are addressed by `$ID` / `%P`, never by name;
           - a malformed `-P` line → `keepalive:setup`;
           - `AITASKS_CLOSE_KEEPALIVE_SECS` is honoured only under test mode;
           - an invalid name, token or seconds value never reaches argv;
         - **K4, the real parser over real-format rows** (no mock of `helpers_bound_to`; the fixture rows come from `bound_helper_sweep_format`'s field order):
           - the viewer and a bound helper as the only rows → `keepalive_needed` is True. The pin `helpers_bound_to(<full listing>, viewer) == []` documents why the viewer row is stripped;
           - plus one unrelated pane → False;
           - plus a frozen pane that names the viewer as its target (never a helper) → False;
           - one row of the wrong arity, or with a malformed id → `None` (not True, not False);
           - main path with the viewer row missing → `None`; `already_gone` path with the target row present → `None`;
           - after the fake viewer kill, `kill_bound_helpers`' own listing yields that same helper, and it is killed under the keepalive;
         - the viewer kill fails after the keepalive was created → `CLOSE_FAILED|kill:…`, and the keepalive is still removed (`finally`);
         - the stop guard names the token, and a session without it is never killed;
       - `tmux_exec` unit: `close_keepalive_bounce_hook(name)` has `AIT_CONTROL_BOUNCE_HOOK`'s shape (pinned string), naming only tmux commands;
       - **R5, an uncertain cleanup is a gate:**
         - an unknown snapshot (a listing failure, or an unstamped anchor) → `CLOSE_FAILED|minimonitor:unknown:…`;
         - `close_minimonitor` → `unknown:*` / `present:*` → `CLOSE_FAILED|minimonitor:<verdict>`.

         In each case the viewer is **not** killed (no viewer `kill-pane` in the log), `pane_id` is kept and the lease released. A retry with tmux healthy closes everything;
       - **R2, failure between the two removals** (`AITASKS_CLOSE_FAIL_AT=kill`, after the minimonitor is gone): `CLOSE_FAILED:<id>|kill…|minimonitor:closed`; the viewer is present and stamped; the record is unchanged (`pane_id` kept); the lease is released. A retry → `CLOSED:<id>|<pane>|minimonitor:none`, with the viewer gone and the window gone;
       - **R2, a viewer kill that is declined** (`kill_ok = False`) after the minimonitor kill → `CLOSE_FAILED…|minimonitor:closed`, with the record unchanged;
       - **R2, a crash after the viewer kill** (`AITASKS_CLOSE_FAIL_AT=store`): a retry → `CLOSED|already_gone` with an empty `pane_id`. No minimonitor is left in the fake window (it was removed first), and helpers bound to the gone pane are swept. On a recycled `%N` (present, foreign stamp) there is no sweep. Reconcile → `KEEP|pane_gone` (the census half lives in `TestCensus`);
       - `AITASKS_CLOSE_FAIL_AT` at each stage leaves a recoverable record.
     - `ReconcileTableTests`, new rows:
       - F has restarted the viewer before the lease (the pane is made live at `pause_at("reconcile_pre_lease")`, patched to a callback) → `KEEP|pane_live`, no `respawn-pane`, the ready mark kept, `pane_id` unchanged, the lease released;
       - the same at `pause_at("respawn_in_place")`;
       - **R1, the viewer moved before the lease:** at `pause_at("reconcile_pre_lease")` the test closes `%A` (removed from the fake, record `pane_id=""`), then reopens into `%B` (record `pane_id=%B`, `%B` stamped and live). Expect `KEEP:<id>|moved`; **the record still tracks `%B`**; no `standin-respawned` write; no tmux call against `%A` after the lease; the lease is released. Also the closed-only variant (record `pane_id=""`) → `KEEP|moved`, with `pane_id` still `""`;
       - the after-read fails after the dispatch → `RECONCILE_FAILED|outcome unknown`, the location kept, the lease released, no gone-pane pair;
       - **R3:** an inconclusive pre-read (rc≠0) → `RECONCILE_FAILED|outcome unknown:before_dispatch`, with the location kept.
     - `ReconcileRestoringTests`: the class is unchanged, plus a live-pane session-mismatch rollback row. Its condition has no `#{pane_dead}` term; `respawn-pane -k` is dispatched; `standin-respawned` is written; the record leaves `aborting` for `frozen`. Add the same live-pane row for `_reconcile_aborting`.
     - A call-site pin: patch `frozen_ops.respawn_standin_in_place`, drive the four handlers, and assert `require_dead` (True only from `_reconcile_frozen`).
   - `test_agent_reopen.py`:
     - `TestCensus`:
       - one store read;
       - the counts, including `exited`;
       - a dead stamped tracked pane → `exited` with no reconcile;
       - a dead pane with a survivor claim → `survivor`;
       - `<pane>` is set for `open` / `exited`;
       - tmux unreachable;
       - non-ok roots;
       - a verbatim root;
       - a stale `pane_id` → `gone`;
       - `gone_all_roots` output unchanged after the factoring.
     - `TestRespawnExited`:
       - `reopen <id>` on an exited viewer → the core with `require_dead`; `REOPENED|respawned` and `_spawn_companion` called;
       - the pane killed at `pause_at("respawn_in_place")` → `REOPEN_SKIPPED|pane_vanished`, no companion, and the record classifies `gone`;
       - the pane made live → `REOPEN_SKIPPED|pane_present`, no companion, no write;
       - `respawn_failed` / `unknown` / `store_failed` → `REOPEN_FAILED`, no companion; `unknown` keeps the location and releases the lease;
       - a survivor appearing under the lease → the survivor refusal, no respawn;
       - a live tracked viewer → `REOPEN_SKIPPED|pane_present`;
       - `reopen --root` leaves exited viewers alone.
     - `TestFresh` / `TestAdopt`: `_spawn_companion` is called with the new viewer pane as `agent_pane`.
   - `test_frozen_dry_run_wrapper.sh`: a fake `agent_reopen.py`, and the `close` / `census` routes and arity.
   - **Live, `tests/test_frozen_close_live.sh`.** Isolation (V10): `require_clean_ait_server`, then `require_isolated_tmux`.
     - Project: `tmux.minimonitor.auto_spawn: true`, `AITASKS_FROZEN_STANDIN_CMD=tests/lib/fake_standin.sh`, records seeded through the shipped store verbs (as in `test_frozen_reopen_live.sh`).
     - A fixture `bin/ait` stub on the isolated server's PATH (start the server with that PATH: panes inherit the SERVER env) answers `ait minimonitor` by stamping `@aitask_monitor_kind minimonitor:$$` on `$TMUX_PANE` and sleeping, so the start command stays `ait minimonitor`.

     Cases:
     1. **Open:** `reopen <id>` → a viewer and a minimonitor in one window, and the viewer's `pane-died` hook names `aitask_companion_cleanup.sh`.
     2. **Close:** `close <id>` → the viewer, the minimonitor and the window are gone; the record is `frozen` with an empty `pane_id`; `reconcile` does not respawn it; the census shows `gone`.
     3. **Reopen:** the viewer and minimonitor come back.
     4. Viewer + live agent + minimonitor: close removes only the viewer.
     5. A pane split in at the `minimonitor_dispatch` pause → `CLOSE_FAILED|minimonitor:present:window_changed`; the minimonitor **and the viewer** stay, and the record is unchanged (R5). A retry → `CLOSED|…|minimonitor:kept:other_agents`: only the viewer goes, and the split pane keeps the window.
     6. The minimonitor `break-pane`d away before the close → `minimonitor:none`; it is untouched in its own window, and the viewer's window closes.
     6b. **R7, the viewer moved mid-close (K3: a real move):**
        1. **Before** the close, prepare a destination window W2 in the same session, holding the fixture `ait minimonitor` stub (a managed companion in W2), and record the viewer's window W.
        2. Start `close <id> --expect-pane <pane>` in the background, paused at `close_pre_kill`.
        3. While it is stopped: `join-pane -d -s <viewer> -t <W2>`, then **assert** the viewer's `#{window_id}` is now W2 and ≠ W. Without that the case fails as "fixture did not move the viewer". Then `kill -CONT` and wait.
        3. Expect `CLOSE_FAILED|kill:viewer_moved`: the viewer is alive and stamped in W2, and W2's minimonitor is alive.
        4. Retry `close` → `CLOSED`: W2's minimonitor and the viewer are both gone, W2 is closed, and the record is `frozen` with an empty `pane_id`.
     7. **Crash recovery:**
        - Open, then `kill -KILL` the stand-in's process. The pane is dead and stamped, and the minimonitor is still there. Before any reconcile, the census shows `exited`.
        - `reopen <id>` respawns it in place: the same pane id, `open`, exactly one minimonitor.
        - Kill again, then `reconcile` respawns it.
        - **Stale reconcile:**
          1. Kill the process.
          2. Start `reconcile` in the background with `AITASKS_TEST_MODE=1 AITASKS_FROZEN_PAUSE_AT=reconcile_pre_lease`, and wait for `ps` to show it stopped.
          3. Run `reopen <id>`, and record the viewer pid and the stored `pane_id`.
          4. `kill -CONT` the reconcile and wait for it.

          Expect `KEEP|pane_live`, the pid and `pane_id` unchanged, and the ready mark still set.
        - **R1, stale reconcile across a close and a reopen:**
          1. Kill the viewer `%A`'s process.
          2. Start `reconcile` paused at `reconcile_pre_lease`.
          3. Run `close <id> --expect-pane %A`, then `reopen <id>`, which opens a fresh window with viewer `%B`. Record `%B`'s pid.
          4. Resume.

          Expect `KEEP:<id>|moved`. **The stored `pane_id` is still `%B`**; `%B` is alive with the same pid, stamp and ready mark; and its minimonitor is still there.
        - Kill again, then `close <id> --expect-pane <pane>`: the dead pane and the minimonitor go, and the record stays `frozen`.
     8. **R2, a close killed between its removals.** The whole file exports `AITASKS_TEST_MODE=1 AITASKS_STALE_OP_GRACE=1` (R6; `tests/test_freeze_engine_live.sh:105` does the same).
        1. Start `close <id> --expect-pane <pane>` in the background with `AITASKS_FROZEN_PAUSE_AT=close_pre_kill`, and wait until `ps -o stat=` shows it stopped (`T`).
        2. `kill -KILL` it, then **reap** it (`wait "$pid"`).
        3. Assert the record's `op_owner_pid` names that pid. The minimonitor is gone, the viewer is present, and `pane_id` is unchanged.
        4. Sleep past the grace (`sleep 2`), then run `close` again: `CLOSED`, and the window is gone.
        5. Repeat, paused at `close_pre_store` (the viewer and the minimonitor are both gone, and the record still names the pane). After the same kill / reap / grace sequence, the retry gives `CLOSED|already_gone`, no window is left, and no orphan minimonitor is left anywhere on the server.

        A retry run before the grace elapses would answer `CLOSE_REFUSED|in_flight`. The sequence above rules that out, so a failure there is a real failure, not a flake.
     9. **Round 12, `q` in the server's last window, through the same detached command `q` sends.** On its own fresh isolated server, whose environment carries what the job needs (`PATH` with the fixture `bin`, the store location, `AITASKS_FROZEN_STANDIN_CMD`):
        1. Set up one session and one window holding only the stamped viewer (opened by `reopen <id>`, so the fixture `ait minimonitor` stub companion is beside it), and confirm that shape.
        2. Issue `run-shell -b "<scripts>/aitask_frozen.sh close <id> --expect-pane <viewer>"` to that server, exactly as `q` will (t2462_2).
        3. Poll with a 20 s deadline until the store shows `state=frozen` and `pane_id=""`, then until the server has exited (its socket refuses `has-session`).

        Assert:
        - the record is `frozen`, `pane_id` is empty, and there is no lease (`op_nonce` empty);
        - the viewer and its companion are gone (the server is gone, and no `fake_standin` or stub process from this run is left);
        - no `_ait_close_*` session survived (the server exited).

     9b. **K1, the last pane is a bound helper.** As in case 9, but the server's only panes are the viewer (alone in its window, after its companion) and a bound helper in a second window (a fixture pane stamped `@aitask_shadow_target=<viewer>`, running `sleep`).
        1. Run `q`'s exact detached command.
        2. Expect the record to read `frozen` with `pane_id=""` and no lease, the helper to be gone, and the server to exit.

        **Control:** with `AITASKS_CLOSE_NO_KEEPALIVE=1`, the server dies at the helper kill and `pane_id` stays set. This is the user's reproduction.
     9c. **K2, keepalive expiry with the close interrupted.**
        1. Create the viewer fixture session and give it a local `set-option -t <fixture>: destroy-unattached off` **before** enabling the global options; otherwise the detached fixture itself is reaped (round 15, measured on tmux 3.8). Then, on that server with **both** `set -g remain-on-exit on` and `set -g destroy-unattached on` (K5), export `AITASKS_TEST_MODE=1 AITASKS_CLOSE_KEEPALIVE_SECS=2` and set up case 9's last-window layout. Additionally assert that, at the `close_keepalive_held` pause, the `_ait_close_*` session **exists**: it was not reaped by the inherited `destroy-unattached on`.
        2. Start the close detached, paused at a new seam `close_keepalive_held` (right after `keepalive_start`), and wait until it is stopped.
        3. `kill -KILL` it and reap it.
        4. Within the lifetime plus 2 s, assert that no `_ait_close_*` session is left (`list-sessions`), while the viewer's own session is still there (the close never got to the kill).

        **Control:** a keepalive created by the fixture with the same single queue, **keeping** its local `destroy-unattached off` and omitting only `remain-on-exit off`, stays present as a dead-pane session past the lifetime. The full queue expires normally. This pins the inherited behaviour the override defends against.

        **Pre-fix control (case 9):** the same run with `AITASKS_TEST_MODE=1 AITASKS_CLOSE_NO_KEEPALIVE=1` in the server environment ends with the server gone and `pane_id` **still set**. This proves the keepalive is what makes case 9 pass. (If the control unexpectedly passes, the case fails with a message saying the control did not reproduce the report.)

## Verification

- `python3 -m pytest tests/test_agent_freeze.py tests/test_agent_reopen.py tests/test_agent_frozen_ops.py tests/test_sitrep_window.py`, including `ReconcileTableTests` and `ReconcileRestoringTests` with only the V4 call edit, plus the new rows.
- `bash tests/test_frozen_dry_run_wrapper.sh`
- `bash tests/test_frozen_close_live.sh`
- Re-run `bash tests/test_frozen_reopen_live.sh`, `bash tests/test_freeze_engine_live.sh` and `bash tests/test_frozen_respawn_atomic_live.sh`.
- `bash tests/test_no_raw_tmux.sh`, and `bash tests/test_cleanup_rule_parity.sh` (the classifier is unchanged; this confirms it).
- `shellcheck .aitask-scripts/aitask_frozen.sh`

## Follow-up to offer at Step 8b (round 12)

`drop` of a record whose viewer window is the server's last one has the same shape: its `run-shell -b` job runs `kill-window`, and the server exits before the job writes `drop`. This is pre-existing and deliberately out of scope here. Offer a follow-up that reuses `keepalive_start` / `keepalive_stop`.

## Upstream defect noted (not fixed here)

`drop_verdict`'s callers (`frozenagent._poll_drop` and `monitor_shared._poll_frozen_outcome`) read through `SessionsView` (`load_safe`), so an unreadable store reads as "dropped". This is pre-existing. Offer an upstream-defect follow-up at Step 8b that reuses `read_record_strict`.

## Step 9 (Post-Implementation)

Follow the normal Step 9: review, commit, archival, and merge to main (current branch, no worktree). The parent archives when the last child is archived.

## Risk

### Code-health risk: low
- Two drop helpers are touched: `_standin_preflight` is extracted from `drop_record`, and `_other_real_agents` moves to `agent_frozen_ops` (two test consumers, V3). drop is order-sensitive and pinned by about 30 tests; a subtle reorder could weaken a recovery guarantee · severity: low (residual — addressed by inline pre-phase characterize_drop_kill_sequence) · → mitigation: inline pre-phase characterize_drop_kill_sequence
- Close (guarded per-pane kills) and drop (`kill-window`) collapse windows differently; both are documented in docstrings · severity: low · → mitigation: none
- The last-pane keepalive (round 12) adds a session-creating primitive. It is scoped to closes that would empty the server, is self-limiting (`sleep 120`), is removed by a token-guarded `kill-session`, and bounces a client that lands on it. For at most a couple of seconds it is visible to session listings · severity: low · → mitigation: none (Step 0 measures its tmux assumptions first, and unit plus live case 9 with a pre-fix control pin it)

### Goal-achievement risk: low
- Extracting `respawn_standin_in_place` and adding `require_dead` touches the repair path every monitor runs. Three of its four callers (freezing, restore rollback, aborting) must keep a live-pane respawn and their lease behaviour (V6). Reconcile's answer changes to `KEEP|pane_live` on a live pane and to `KEEP|moved` on a moved record (R1). In `require_dead` mode an inconclusive tmux reply now yields a retryable `unknown` instead of a clearing `pane-gone` (R3); a frozen record whose pane really vanished is still settled on the next pass, because reconcile then observes no pane (`KEEP|pane_gone`) and reopen classifies it `gone` · severity: low · → mitigation: none (ReconcileTableTests / ReconcileRestoringTests unchanged except the V4 call, new rows, call-site pin, live crash-recovery, stale-reconcile and moved-record cases)

### Planned mitigations
- timing: pre-phase | name: characterize_drop_kill_sequence | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — drop kill-sequence reorder during the `_standin_preflight` extraction | desc: pin drop's full ordered fake-tmux and fake-store call sequence before the extraction; it must be identical afterwards

## Review concerns: what carries over after the rescope

| Concern | Status |
|---|---|
| Window collapse / companion identity / occupant count / minimonitor process type | Kept, for close's minimonitor cleanup (decision 2). |
| Close after partial failure | Kept (decision 1, step 5; tests). |
| Viewer outcome evidence / poll always runs | Kept, now for `q` (Child 2). |
| Current-root eligibility | Kept (decision 6). |
| Dead viewer census (round 5) | Census kind `exited` (tracked + `claim.dead`), survivor first. Open respawns an exited viewer in place under the lease, with re-classification, through the core shared with reconcile. |
| Quit target pane (round 5) | `q` sends `close <id> --expect-pane $TMUX_PANE` only when the stamp matches and a strict read shows the record tracks this pane. The engine re-validates `rec.pane_id == expected` under the lease. F passes the census pane. |
| Ctrl+C shortcut (round 5) | Ctrl+C stays `copy_or_quit_hint`. Crash recovery is tested by an external `kill -KILL`. |
| Stale recovery snapshot (round 6) | `require_dead=True` puts `#{pane_dead}` in the guarded dispatch. `pane-live` → `KEEP|pane_live`, with no write. |
| Restore rollback regression (round 8) | `require_dead` is keyword-only with no default, and True only for frozen-viewer recovery. The other three callers keep today's dispatch, reasons, writes and (V6) lease behaviour. |
| Unknown tmux outcome (round 7) | In `require_dead` mode `pane-gone` is verified absence only. An unreachable pre-read, or any failed after-read following the dispatch → `unknown`: location kept, no write, lease released. |
| Restart race live test (round 7) | `pause_at("reconcile_pre_lease")`. Live and unit rows. |
| Restart outcome contract (round 6) | Distinct outcomes; `REOPENED` and the companion only on `respawned`. |
| Quit when check fails (round 6) | Child 2. |
| Frozen recovery race across close + reopen (round 9, R1) | A re-read under the lease in `require_dead` mode; the `moved` outcome → `KEEP|moved`. Unit and live rows assert the new pane stays recorded. |
| Close partial failure (round 9, R2) | Minimonitor before viewer; an explicit `CLOSE_FAILED…|minimonitor:closed`; helper sweep on a verified-gone retry. A crash-point table, plus unit and live kill-between-removals cases. |
| Close absence evidence (round 10, R4) | `probe_pane_strict` in close's preflight and after the viewer kill; inconclusive → `CLOSE_FAILED`, location kept. drop and the legacy readers are unchanged. |
| Companion cleanup outcome (round 10, R5) | The cleanup is a gate: the viewer is killed only after `closed` / `none` / `kept:other_agents`. An uncertain snapshot, listing or removal → retryable `CLOSE_FAILED…\|minimonitor:…`, with nothing else touched. |
| Live crash retry (round 10, R6) | `AITASKS_STALE_OP_GRACE=1` under test mode; reap the killed close, wait out the grace, assert `op_owner_pid` before the retry. |
| Viewer moves during close (round 11, R7) | The fresh listing must contain the stamped viewer; the final kill is bound to the snapshot's window id at dispatch (an optional `kill_if_stamped` keyword, legacy byte-identical); `kill:viewer_moved` is retryable from the new window. Unit and live move-at-`close_pre_kill` cases. |
| Expiry test fixture (round 15) | The fixture session gets a local `destroy-unattached off` before the globals are enabled. The expiry control keeps that override and omits only `remain-on-exit off` (Step 0.5c, live 9c). |
| Feasibility test order (round 15) | Step 0 reproduces the shutdown with a scratch driver only. The real detached `close` and its bypass control run in live case 9, after implementation. |
| Helper prediction (round 14, K4) | The native sweep format; a fully validated listing (a bad row → unverified); the target row stripped before the unmodified `helpers_bound_to`. Real-parser tests before and after the kill, plus a pin of the target-present `[]`. |
| Keepalive setup ordering (round 14, K5) | Creation, both local overrides, the marker and the hook in one `;` command queue on the fresh exact name (the `monitor_core` control-helper precedent); read-backs by `$ID` / `%P`. Tested with both inherited options on (unit argv pin, Step 0, live 9c). |
| Final helper shutdown (round 13, K1) | The keepalive trigger is a whole-server strict listing over the full removal set (viewer + bound helpers), on the main path and the `already_gone` retry. Stop is the last action, after the store write. Unit rows (cross-window and cross-session), live 9b with the user's reproduction as control. |
| Keepalive expiry (round 13, K2) | Local `remain-on-exit off` / `destroy-unattached off`, read back, before the keepalive counts as held; a test-mode lifetime knob; live 9c with an interrupted close under inherited `remain-on-exit on`, plus a control. `exit-unattached on` is a stated residual. |
| Move test fixture (round 13, K3) | 6b joins the viewer into a prepared W2 and asserts the window id changed before resuming. |
| `q` in the server's last window (round 12) | A keepalive session scoped to the last-pane close (decision 1d): created after the minimonitor gate, removed last, self-limiting. Step 0 measures the tmux behaviour first. Live case 9 runs `q`'s exact detached command, with a pre-fix control. drop's identical shape → Step 8b follow-up. |
| Recovery pre-read (round 9, R3) | `_pre_read_verdict` only in `require_dead` mode: absent only on a well-formed rc-0 empty-pane reply, everything inconclusive is `unknown`. Legacy `_pre_read` callers are unchanged. Regression tests. |
| Explicit companion spawn, spawn eligibility, hand-started process control | Removed by the user's rescope. |

## Final Implementation Notes

- **Actual work done:** All steps (0, pre-phase, 1-8) as planned.
  - `close <id> [--expect-pane %N] | close <id>... | close --root <p>` is in `agent_freeze.py`. Its order: minimonitor gate, keepalive, window-bound viewer kill, strict probe, helper sweep, then the `standin-respawned --pane ""` write.
  - `agent_frozen_ops` gained:
    - the strict readers (`_strict_pane_read`, `probe_pane_strict`, `_pre_read_verdict`);
    - `kill_if_stamped(window_id=)`;
    - `respawn_if_stamped(require_dead=)`;
    - `respawn_standin_in_place` with `Outcome`;
    - `window_snapshot` / `close_minimonitor`;
    - `keepalive_needed` / `keepalive_start` / `keepalive_stop`;
    - `other_real_agents`, moved here from agent_freeze.
  - `agent_reopen.py` gained `census` and the shared `_group_by_root` / `_sorted_roots` (`gone_all_roots` output unchanged). Its `reopen <id>` restarts an exited viewer in place, with the companion spawned only after `respawned`.
  - `aitask_frozen.sh` routes `close` (FREEZE engine) and `census` (REOPEN engine).
  - `tmux_exec.session_bounce_hook(name)` builds `AIT_CONTROL_BOUNCE_HOOK` (byte-identical) and the keepalive's hook.
- **Step 0 measurements (tmux 3.8):**
  - **0.1:** a detached driver is killed right after the last-pane `kill-pane`, because the server exits. This reproduces the report.
  - **0.2:**
    - with a keepalive session the server survives;
    - a gone pane answers `display-message` with rc 0 as `"\t<pid>"`;
    - a token-guarded kill of the keepalive then lets the server exit.
  - **0.4:**
    - `helpers_bound_to(<full listing>)` is `[]`;
    - with the viewer row stripped it is `['%1']`;
    - after the kill the sweep's own listing yields `['%1']`.
  - **0.5:**
    - a fixture session with a local `destroy-unattached off` survives the globals;
    - (a) separate `set-option` calls find the session already reaped;
    - (b) the single command queue survives, its read-backs say `off`, and it is gone after its lifetime;
    - (c) without the local `remain-on-exit off`, a dead-pane session lingers.
  - **0.3** (a real client bounced by the hook) was not measured: no `script`-driven client was set up. The hook is the `_ait_control` shape, through the shared builder.
- **Deviations from plan:**
  - `respawn_standin_in_place` takes `command_for` (a callable) instead of calling `agent_sessions.standin_command`. `agent_frozen_ops` may not import `agent_sessions` (seam/dependency rule), so `agent_freeze` and `agent_reopen` pass `agent_sessions.standin_command`.
  - The bounce-hook builder is `tmux_exec.session_bounce_hook(name)`, not `close_keepalive_bounce_hook`: the generic builder also produces the existing control hook.
  - **Live test isolation:** `tests/test_frozen_close_live.sh` is in the **isolated** class (`require_isolated_tmux` only), not the refuse class. The project sets `auto_spawn: false`, and the fixture places the managed companion itself (`split-window … ait minimonitor`, separate argv tokens like the real spawner, with an `ait` stub that self-stamps `minimonitor:$$`) and sets `remain-on-exit on` on the viewer. No `pane-died` hook is armed, so the suite runs alongside a live user server; the refuse-class version could not run on a developer machine inside tmux. The open guarantee (the companion spawned for the new viewer pane) is pinned by unit tests in `TestFresh` / `TestAdopt` / `TestRespawnExited`.
  - **9b control is reported, not asserted.** Without the keepalive the server exits at the helper kill, after the viewer kill was already verified, and the store write needs no tmux. Whether the orphaned `run-shell -b` job lives long enough to commit is a race with server teardown (observed: it usually does). Case 9's control is deterministic (the post-kill strict probe needs the server) and is asserted.
  - **Occupancy:** `close_minimonitor` removes its identified candidates before classifying occupants, so a booting companion is never counted as a real agent.
- **Issues encountered (real-tmux facts the fakes had hidden):**
  - **A dead pane renders `#{pane_pid}` EMPTY on tmux 3.8.** Three consequences, all fixed:
    - `_window_rows` rejected the exited viewer's own row (close of an exited viewer → `minimonitor:unknown:listing`): an empty pid is now accepted on a dead row only;
    - `keepalive_needed` read any dead pane as unverified: it now accepts it, as a non-helper that stays and keeps the server up;
    - `classify_window_panes` skips such rows, so `close_minimonitor` treats any other dead pane in the window as an occupant (`kept:other_agents`, the safe direction).
  - **Pre-existing:** `agent_freeze._enumerate_session` skipped dead rows for the same reason, so reconcile could never observe, and never respawn, an exited viewer on tmux 3.8 (`KEEP|pane_gone`). A **frozen-stamped** dead row is now observed with pid 0, which matches no recorded pid. An unstamped dead row stays skipped, exactly as before (Step 8 review, below). `test_freeze_engine_live.sh` Case 5 covers this, but it is a refuse-class suite and cannot run inside tmux, which is why it went unnoticed. `WindowTmux` and the reopen fake now render a dead pane's pid empty.
  - `#{pane_start_command}` is the joined argv: a single string argument renders quoted (`"ait minimonitor"`). The live fixture passes argv tokens, as the real spawner does.
- **Key decisions:** the shared `tests/lib/frozen_window_fake.py` (`WindowTmux`) models windows, sessions, server-scoped `#{pid}`, the rc-0 gone-pane reply, the nested `&&` / bare-field conditions, `;` command queues, and the keepalive verbs. It is used by both the close tests in `test_agent_freeze.py` and the new `test_agent_frozen_ops.py` classes.
- **Upstream defects identified:**
  - `drop` of a record whose viewer window is the server's last one: its `run-shell -b` job's `kill-window` empties the server before the `drop` write (the round-12 shape). It can reuse `keepalive_start` / `keepalive_stop`.
  - `frozenagent._poll_drop` and `monitor_shared._poll_frozen_outcome` read `drop_verdict` through `SessionsView` (`load_safe`), so an unreadable store reads as "dropped".
- **Notes for sibling tasks:**
  - t2462_2 (`q`): dispatch `close <id> --expect-pane $TMUX_PANE` through `run-shell -b`. The wrapper and engine handle the last-window case with the keepalive. `CLOSE_SKIPPED:` is a success (exit 0); `CLOSE_FAILED` / `CLOSE_REFUSED` / `CLOSE_ABORTED` exit 1.
  - t2462_3 (F dialog): `census --root|--all-roots` is the data source. Pass the `CENSUS:` pane field as `--expect-pane` for open/exited rows; *Open* on an `exited` row is `reopen <id>` (respawned in place).
- **Step 8 review round (user, 2026-12-11), all four verified and fixed:**
  1. **[high] Abandoned freeze with a dead unstamped agent.** Keeping every dead empty-pid row made `_reconcile_freezing` see a dead, unstamped row whose pid is 0, so it answered INDETERMINATE forever, where before it committed `FROZEN|pane_gone`. Enumeration now keeps an empty-pid dead row only when it carries `@aitask_frozen`. Regressions: the `ReconcileEnumerationTests` row through the real `reconcile()`, and live case 8c on a real dead unstamped pane (INDETERMINATE under the mutant).
  2. **[medium] A `require_dead` respawn whose replacement already exited.** A returned token is success only when the after-read shows the same pane alive (`pane_dead=0`) with a positive pid. Otherwise the result is `respawn-failed`: no write, the lease released, the location kept, so it is retryable. Tests: a `RespawnInPlaceTests` row and a `TestRespawnExited` row.
  3. **[medium] A linked window.** `list-panes -a` lists such a window's panes once per link, so `keepalive_needed` now dedupes identical rows by pane id, and two different rows for one id are unverified. `WindowTmux.linked` models it; tests cover both cases.
  4. **[medium] Two companions in one window.** `close_minimonitor`'s expected `window_panes` now drops by one after each verified-gone removal. Tests: a two-companion unit row (guards expect 3, then 2) and live case 4b.

  Every new unit test fails against its mutant (each fix reverted in place, then restored).
