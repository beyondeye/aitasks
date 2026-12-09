---
priority: medium
effort: high
depends: []
issue_type: feature
status: Implementing
labels: [frozen_agents, minimonitor, monitor, tmux]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
created_at: 2026-12-09 09:02
updated_at: 2026-12-09 09:09
---

## Goal

Give the user per-repository control over frozen agents' **viewer windows** (the
`ait frozenagent --record <id>` stand-ins) and the **minimonitor companions**
beside them:

1. A dialog in **minimonitor** (and, keys being identical across the two apps,
   the full **monitor**) that lists every repository with frozen agents, shows
   per-repo counts, lets the user select / deselect repositories, and runs
   **spawn** / **despawn** actions on the selection.
2. A key in the **frozenagent viewer** that despawns *that* viewer while keeping
   its record, so it can be brought back later.

"Despawn" never deletes anything: the record stays `frozen`, the capture stays,
and the viewer can be reopened. Deleting is `drop` (`k`), which already exists.

User decision (2026-12-09): the dialog controls **both** the viewers and their
companions.

## What exists today (reuse, do not fork)

- **Spawn viewers:** `aitask_frozen.sh reopen --root <path> [--session NAME]`
  (`lib/agent_reopen.py` `reopen_all`). Recreates or adopts viewers of records
  whose viewer is not tracked; the agents stay frozen. `ait ide` uses it through
  `lib/ide_frozen_offer.sh` — read that header for the per-project rules: other
  projects are acted on only when their root is `ok`, and their viewers land in
  **their own** session (no `--session`), never the caller's.
- **Spawn companions:** `aitask_frozen.sh companions --root <path> | --all-roots`
  (idempotent; `maybe_spawn_minimonitor` decides under its per-server lock).
- **Listing:** `aitask_frozen.sh gone --all-roots` groups records whose viewer is
  NOT tracked by root, with a root state (`GONE_ROOT:<state>|<name>|<root>`,
  `root_states()`). It omits tracked viewers, so it cannot give "open vs closed"
  counts on its own.
- **Classification:** `agent_reopen.classify` / `_classified` already sorts every
  `frozen` record into tracked / stranded / gone / survivor from one
  `list-panes -a` pass.
- **Safe kill of a stand-in:** `agent_freeze.drop_record` steps 0 (lease-take),
  0b (refuse a restore survivor), 1 (probe the live pane — `pane_id` is durable
  but not authoritative), 2 (`frozen_ops.kill_if_stamped`, `kill-window` only
  when `_other_real_agents` is 0), 2b (`kill_bound_helpers`).
- **Companion fleet:** t2460's `lib/minimonitor_fleet.py` (`--despawn-all` /
  `--respawn-all`) acts on every companion on the server — server-wide, not
  per repo, not per frozen window. Its pane classification (`classify`,
  `agent_windows`) is reusable for "companions in windows holding a frozen
  viewer of root R".

## What is missing

### 1. Engine verb: close a viewer, keep the record

`aitask_frozen.sh close <id> | --root <path>` (name to be settled at planning;
`close` / `despawn`). Built from `drop_record` steps 0, 0b, 1, 2, 2b, then
**release the lease** — **no store write**. Afterwards the record classifies as
`gone` and `reopen` brings it back.

- The record must stay recoverable at every intermediate state, as drop's
  docstring requires. `reconcile` already keeps a `frozen` record with a gone
  pane (`_reconcile_frozen` → `KEEP:<id>|pane_gone`). But it **respawns a dead
  stand-in** (`observed.pane_dead`), so the verb must kill the pane, never just
  end the viewer process.
- That is also why the viewer's existing `q` is **not** a despawn: the agent
  pane has `remain-on-exit on` (`agent_launch_utils`), so quitting leaves a dead
  pane, and the next reconcile respawns the stand-in into it.
- `LEASE_HELD` (a restore/drop in flight) → refused, not waited on.
- A window holding only the stand-in and its companion goes with `kill-window`,
  so the companion goes too. In a window with other real agents only the pane
  goes, and the companion stays for those agents.
- Lives in the freeze module or the reopen coordinator. Respect the dependency
  arrow documented in `agent_frozen_ops.py` / `aitask_frozen.sh`: `agent_freeze`
  must not import `agent_restore`. Respect the seam rule as well: call
  `frozen_ops.store` / `frozen_ops.run` through the module.

### 2. Read-only census for the dialog

`aitask_frozen.sh census --all-roots` (or a `gone` flag): one line per root with
root state, name, and counts — viewers open (tracked), closed (gone), stranded,
survivors, errors, and companions present beside tracked viewers — in one
classification pass. Same wire-field rules as `gone_all_roots` (root last and
verbatim, `_field()` for text).

### 3. Companion despawn scoped to frozen windows of a root

Despawn the companion minimonitors in windows that hold a tracked viewer of the
selected root(s). Companion spawn is the existing `companions --root`. Reuse
`minimonitor_fleet`'s classification, and leave alone a hand-started
minimonitor (process only), a full monitor, helpers and agents, exactly as
`--despawn-all` does.

### 4. The dialog (monitor_shared, key `F` in both apps)

- `F` is free in both minimonitor and monitor (monitor binds `f` and `Z` for
  freeze, minimonitor the same). It must be a rebindable action, like every
  other: shortcut registry, minimonitor key-hint band and `H` help parity
  (test-pinned), and the monitor footer.
- Rows: repo name, root state, viewers open / closed, companions. Multi-select.
  Roots that are not `ok` are listed with their reason and cannot be selected.
  The current project's root counts as acted-on, as in `ide_frozen_offer.sh`.
- Actions: Spawn viewers, Despawn viewers, Spawn companions, Despawn
  companions. Each one runs per selected root and is dispatched through
  `tmux run-shell -b`, never as a child of the TUI: a despawn can kill the very
  window the minimonitor runs in. Same rule as `restore` / `drop`
  (`monitor_shared._FROZEN_SH` comment, frozenagent module docstring).
- Outcomes: `run-shell -b` returns nothing, so re-read the census, polling as
  the drop path does (`_FROZEN_POLL_INTERVAL` / `_FROZEN_DROP_GRACE`). Report
  the per-root change and any root that did not move.
- Session targeting for spawn: this project → the session the TUI is following
  (`--session`); other projects → no `--session` (their own session, per the
  ide offer's rule).

### 4b. Per-agent rows: description and selective spawn/despawn

User request (2026-12-09): the dialog must also list **each frozen agent**
under its repository, with a description, and let the user spawn or despawn
individual agents, not only whole repos.

- Show each record grouped under its root, collapsible or always expanded
  (settle at planning). Describe it with the task id **and the task title**,
  resolved from that root's task file (`aitask_query_files.sh` /
  `--project`; fall back to the id when the task is archived or unreadable),
  plus the record's window name, `frozen_at` and its viewer state
  (open / closed / stranded / survivor). The record fields already come from
  `gone_line` / the store `show`. The census (section 2) should emit them as
  one line per record, so the dialog does a single read.
- Selection works at both levels: selecting a repo selects all its records, and
  each record can be toggled on its own. Actions apply to the selected records:
  spawn → `reopen <id>`, despawn → `close <id>`. Companion actions per record →
  the window of that record's tracked viewer.
- A survivor (an agent an earlier restore left running) is shown and never
  selectable, as `reopen` already refuses it.
- Width: minimonitor is ~40 columns. The row layout must fit that, with an
  ellipsis on the title. Read the width rules in `tui_conventions.md` and the
  minimonitor row budget comments (`_row_name`, t2354).

A **re-pick with context** action in this dialog is deliberately NOT in this
task. It waits on t2392 (still in progress) and has its own follow-up task.

### 5. Despawn key in the frozenagent viewer

New binding (proposed `D`, "Despawn (keep record)") in record mode, next to
`R` / `P` / `C` / `k`. Dispatch `aitask_frozen.sh close <id>` through the viewer's
existing `_run_frozen` (`run-shell -b`), with the same `_pending` in-flight
guard as restore/drop. It needs a confirmation, because the viewer is the user's
current pane. In list mode, apply it to the selected record if the list makes
that natural.

## Docs

Update the current-state docs: `website/content/docs/tuis/frozenagent/`
(how-to + reference), `tuis/minimonitor/` and `tuis/monitor/` (how-to +
reference: the `F` dialog), and `workflows/freeze-and-restore-agents.md`
(despawn vs drop vs quit). Run `website/check_links.py --build`.

## Related

- t2445 (reduce minimonitor tick beside frozen agents): its measured motivation
  was 45 companions idling beside frozen placeholders. Despawning companions or
  viewers per repo is a user-driven complement to it, not a replacement.
- t2460 (`--despawn-all` / `--respawn-all`): server-wide companion fleet verbs.
- t1847 / t2039 (`gone` / `reopen` / `companions`, `ait ide` offer).

## Planning notes

Probably worth splitting into children at planning: (a) engine `close` verb +
census, with unit tests and a live tmux test of the kill/keep-record path;
(b) companion despawn scoped by root; (c) the dialog in monitor_shared plus both
apps' bindings and hint parity; (d) the viewer key; (e) docs. Read
`aidocs/framework/tmux_gateway.md`, `tui_conventions.md` and
`testing_conventions.md` before planning.
