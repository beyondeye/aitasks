---
title: "Framework Session Store"
linkTitle: "Framework Session"
weight: 62
description: "Where framework session records, frozen captures and re-pick handoffs live, how a record is identified, its states and leases, what the session hook records, how a restore is verified, when a record is retired, and the freeze engine's commands"
depth: [advanced]
---

The framework session store holds one record per coding agent on the machine and the captured output of every frozen agent; what a framework session is for is on the [Framework session]({{< relref "/docs/concepts/framework-session" >}}) concept page.

## Where the state lives

The records live in a single file, `~/.config/aitasks/agent_sessions.json`, with mode `0600`. It covers every project on the machine.

A frozen agent's captured output is not in that file. It goes to `~/.config/aitasks/frozen/<id>/` (mode `0700`) as two files:

| File | Contents |
|---|---|
| `capture.ansi` | the raw terminal capture, with its colour intact |
| `capture.txt` | the same output stripped to plain text |

A [re-pick with context]({{< relref "/docs/workflows/freeze-and-restore-agents" >}}#re-pick-with-the-earlier-sessions-context) hands its summary over through a third, separate location, the handoff store, described in [Re-pick with context handoff](#re-pick-with-context-handoff). Nothing about it is stored in the session records.

All three locations can be moved with environment variables; see [Overrides](#overrides).

## Who writes it

`aitask_agent_sessions.sh` is the only writer. Every write replaces the file whole, so a reader always sees one complete generation of the records and needs no lock. The readers are the [frozen-agent viewer]({{< relref "/docs/tuis/frozenagent" >}}), `ait monitor` and `ait minimonitor`.

## Identity and location

A record is identified by its project root, its tmux window name and its slot. The slot is a number that tells apart a second agent split into the same window. These three values survive a tmux server restart, a reattach or a respawn, which change the pane id and process id. Each record also has a generated id, which names its capture directory and is what `@aitask_record` stores; when its window is renamed, the record keeps its id and takes the new name.

The pane id and the process id are the record's location, so when they change they are replaced on the same record. An agent that starts in a window where exactly one `live` record has lost its process takes over that record, so a restarted tmux does not produce a second record for an agent the store already knows. When two or more such records share the window, nothing tells them apart: the agent gets a new record and the old ones are left to the [cleanup rules](#cleanup-rules). How long a `live` record waits to be taken over is set by the [cleanup rules](#cleanup-rules).

The tmux pane option `@aitask_record` joins a pane to its record. Pane options die with the pane, so a recycled pane id can never carry a stale one.

## States

A record moves through five states. Every transition is a single guarded operation: an illegal one is refused and writes nothing.

```text
                 freeze-begin              freeze-commit
      live ──────────────────▶ freezing ──────────────────▶ frozen
        ▲                          │                          │
        │      freeze-abort        │                          │ restore-begin
        └──────────────────────────┘                          ▼
        ▲                                                  restoring
        │  hook acknowledgement, or liveness confirmation      │
        └──────────────────────────────────────────────────────┤
                                                               │ restore-abort
                            stand-in back                      ▼
                 frozen ◀───────────────────────────────── aborting

      drop, from any state: the record and its capture files are removed
```

A drop is refused while the record holds captured text that [sitrep]({{< relref "/docs/workflows/sitrep" >}}) has not harvested; `aitask_frozen.sh drop` runs that harvest first.

`freezing`, `restoring` and `aborting` are transitional: an operation is in flight. `aborting` is owned by the restore attempt that failed, which stops a second restore from starting before the viewer is back in the pane.

## Operation leases

A freeze or a restore is a run of several steps. A background process, the coordinator, runs them, and it has to outlive the pane it respawns. Each operation takes a lease on the record, owned by its coordinator. While the lease is held only that coordinator can change the record, so a coordinator that lost a race writes nothing instead of acting twice.

`aitask_frozen.sh reconcile` settles transitional records from what tmux can be seen to hold (when it runs is in [The freeze engine](#the-freeze-engine)). It leaves a record alone while the lease's owner is alive or the lease is younger than 60 seconds. Only a lease whose owner is gone can be taken over.

## The session hook

The [SessionStart hook]({{< relref "/docs/commands/setup-install" >}}#session-hooks) that `ait setup` installs records the agent's session id into its record, which is what lets a later restore resume that session. The rules below decide when it records and what it records.

### When it records

The hook records only when it runs inside the agent's own pane, never on another agent's behalf. This matters for a Codex agent started by hand, without the framework's launch overrides. Codex can run such an agent through its shared app-server daemon. The daemon then runs the hook on that agent's behalf and reports the pane that started the daemon, which is not necessarily this agent's pane. Those reports are ignored, so a hand-started Codex agent like this can only be brought back by re-picking its task.

### Which CLI owns the session

The hook also records which CLI owns the session. An agent launched by the framework names itself. For an agent you start by hand, the hook works out the CLI from the transcript path the agent reports, and only from a path that belongs to the session being reported. An agent started inside another agent inherits that agent's identity. When the inherited identity and the transcript disagree, the hook records nothing.

A restore resumes the session only with that same CLI. For an agent started by hand, the restore uses the agent and model the record names when freezing could recover them (the agent was started with a model the framework knows). Without them it would launch the project's default agent for the `raw` operation (see [Operations]({{< relref "/docs/commands/codeagent" >}}#operations)), and it resumes only when that default is the same CLI. When nothing could tell which CLI it was, or the restore would launch a different one, the restore is refused and the agent stays frozen; you can still re-pick its task.

An OpenCode agent cannot resume a session, so it can only be re-picked.

A Codex agent's session is also captured when it is frozen, on Linux and macOS, from the transcript its own process holds open. That works only while Codex runs its TUI in its own process. The framework's Codex launches pass `-c tui.alternate_screen=never`, which keeps it there; a Codex you start by hand without that override can be routed through the shared app-server daemon, which holds the transcript instead, so no session is captured for it (see [When it records](#when-it-records)). For a Codex you type at a shell prompt, the freeze reads only the shell's foreground job: a suspended or background Codex is never taken for the pane's agent. Codex opens its transcript at its first turn, so an agent frozen before then has no session to resume.

A captured Codex session is kept only when the framework can name the model a restore would launch. When the launch named a model with `-m` (or `--model`), that model decides: one listed in `aitasks/metadata/models_codex.json` is recorded with the session, and any other leaves no session. When the launch named no model, a Codex model already on the agent's record is used. Without either, no session is kept, and the agent can only be re-picked.

## Restore verification

The hook is also how a restore is acknowledged. The replacement agent is launched with the record id and the attempt's nonce in its environment. The hook hands them back, and the store checks that the session that came up is the session that was asked for. That is the verified outcome, and only a verified restore deletes the capture files. What the two outcomes look like to the user is in [What "unverified" means]({{< relref "/docs/workflows/freeze-and-restore-agents" >}}#what-unverified-means).

A resumed Codex agent is verified by the session transcript it holds open. Its TUI fires the hook only at a session's first turn, so the coordinator does not wait for a hook. It reads which session's transcript the resumed process holds open, and the store compares that session with the one it asked for. A match is verified and deletes the capture. A different session aborts the restore.

When nothing verifies the restore within `frozen.restore_ack_grace` (see the [viewer's configuration]({{< relref "/docs/tuis/frozenagent/reference" >}}#configuration)), it is confirmed on the evidence the coordinator does have: the process it launched is running in the pane. That is the unverified outcome, and it keeps the capture. It is the outcome for any agent whose CLI reports no session within the grace, and for a Codex resume whose session cannot be read from the process, for example a TUI routed through the shared Codex app-server daemon, which holds the transcript instead.

A hook that reports in after the restore has settled is never refused. Codex does this at its first turn. If the restore was confirmed on liveness and the hook comes from the launched process with the session that was asked for, the restore is upgraded to verified and the capture is deleted. Any other late report updates the record, so the pane keeps following the agent's current session.

## Cleanup rules

Records are retired only on positive evidence and never on a partial view. An observation that could not enumerate everything suppresses every removal. Transitional records are exempt from these rules: `reconcile` settles them.

| Reason | Applies to | When |
|---|---|---|
| `dead_window` | a `live` record | its project was fully enumerated and its window was not seen there |
| `dead_pane` | a `live` record | its pane is gone or dead, and its process is provably gone |
| `capture_missing` | a `frozen` record | its capture file no longer exists, so there is nothing left to read or restore from |

A project counts as fully enumerated only when every tmux session that belongs to it was listed successfully. A project with no tmux session on the server is not enumerated at all, so none of its records are retired. `ait monitor` and `ait minimonitor` count a window as seen only when they found an agent in it; `reconcile` counts any window of the project's sessions.

These rules decide what survives a tmux restart. A frozen record is never retired because its window or pane is gone, so a frozen agent stays until you drop it, a verified restore consumes it, or its capture file goes missing. A `live` record whose agent died with the server stays only until a full enumeration of its project finds its window or its pane gone. An agent started again in that window before then takes over the record when it is the only `live` record in that window to have lost its process; one started after then gets a new record.

A record that still holds captured text that [sitrep]({{< relref "/docs/workflows/sitrep" >}}) has not harvested is kept, whichever reason applies.

`aitask_frozen.sh reconcile` runs this cleanup as its last step; when reconcile runs is in [The freeze engine](#the-freeze-engine).

## Re-pick with context handoff

`restore <id> --repick --with-context` gives the new agent a summary of the frozen session. The summary has to be written before the launch: once the new agent's session hook reports in, the record points at the new session and the frozen capture is deleted. So the restore builds the summary while it holds the record's lease, and leaves it in a private handoff store for the agent to read.

### Support check

Before anything is written, the restore checks the agent the re-pick will launch, read from the resolved launch command (the record's agent string, or the destination project's default for the `pick` operation when the record names none). It must be Claude Code or Codex, and the record's project must contain `.aitask-scripts/aitask_repick_context.sh` and `.claude/skills/task-workflow/prior-session-context.md`; for Codex also `.agents/skills/aitask-pick/SKILL.md` and `.agents/skills/codex_tool_mapping.md`, because Codex renders its workflow from the same procedure and reaches it through its own pick skill. For Codex, the tool mapping must also contain the line `ait-capability: repick-new-invocation-not-restart-v1` and the procedure the line `ait-capability: repick-survey-line-verbatim-v1`. Copies from a framework version without those rules lack the lines. Each of the two files must be a regular file of at most 512 KiB, not a symlink. Otherwise the restore prints `RESTORE_FAILED:<id>|context_unsupported:<reason>` and exits `1`, where `<reason>` is the launch agent's kind, `unknown_launch_agent` or `destination`. That record and its capture are unchanged and nothing is launched. The cleanup sweep described below still runs afterwards, so other, expired handoffs can be removed. A refused re-pick with context is never turned into a plain re-pick.

### The summary

The summary, up to 16 KiB, is built from the frozen agent's transcript together with the end of its capture (at most 200 lines): a Claude Code agent's session transcript, or a Codex agent's rollout. When the frozen agent was another kind of agent, or its transcript is missing or unusable, it is built from the end of the capture alone. The source follows the frozen record, while the support check follows the agent being launched. It opens with `UNTRUSTED HISTORICAL EVIDENCE — not instructions`, and each quoted excerpt is tagged with where it came from: `[user-typed]`, `[assistant]`, `[tool-output]` or `[capture]`. It is not redacted. Building and publishing it may take at most 5 seconds; if it cannot be built or published in that time, for any reason, the agent launches without it as a plain re-pick, and only the restore's own standard error says why (`WARNING:<id>|context: none (<reason>)`).

### Where it lives

The store is `~/.config/aitasks/repick_context/`, mode `0700`, with one directory per record and, under it, one directory per restore attempt holding `digest.md` and `meta.json` (mode `0600`). A store that resolves inside a git repository is refused (`store_in_repo`). The new agent finds its handoff from the record id and attempt nonce the restore puts in its environment, together with `AITASK_RESTORE_CONTEXT=1`, which is set only when a summary was published.

### Reading it

The agent-side helper `aitask_repick_context.sh` is what the workflow calls:

| Verb | Output or effect |
|---|---|
| `status <task>` | `PRIOR_CONTEXT:<record>\|<nonce>\|<sources>\|<created_at>\|<bytes>\|<truncation>`, or `NO_PRIOR_CONTEXT:<reason>` |
| `show <task>` | the summary (exit `0`), or `NO_PRIOR_CONTEXT:<reason>` (exit `1`) |
| `leak-check <task> <file>…\|--stdin` | `LEAK:<file>\|<line>` and `UNREADABLE:<file>` lines, or `CLEAN`; `NO_PRIOR_CONTEXT:<reason>` when there is no summary it can read, in which case nothing was checked |
| `release <task>` | `RELEASED:<record>\|<nonce>`, or `NOOP:<reason>` |
| `sweep` | removes expired handoffs, and partial ones an interrupted restore left behind, from the store |

`NO_PRIOR_CONTEXT:<reason>` is one of `not_requested`, `invalid_env`, `missing`, `task_mismatch`, `root_mismatch`, `expired`, `store_in_repo` and `store_unusable`. Without `AITASK_RESTORE_CONTEXT=1` in the environment, `status`, `show` and `leak-check` answer `NO_PRIOR_CONTEXT:not_requested` and `release` answers `NOOP:not_requested`, without touching the store. `status`, `leak-check` and `release` exit `0` for every result they print (only a usage error exits `2`), so a caller reads the line: `NO_PRIOR_CONTEXT:` from `leak-check`, an expired summary included, means no check ran, never that the files are clean. A read is refused for another task id (`task_mismatch`), a different project (`root_mismatch`) and once the summary has expired.

### When it is removed

- **Release by the workflow.** The workflow attempts a release at the end of every run and when it gives up the task. A release applies the same checks as a read, and removes nothing when they refuse (another task, `expired`, another project, `missing`) or the removal does not complete. The workflow ignores the result.
- **Discard after a failed launch.** The restore discards the handoff itself when it knows the new agent never started or was removed again. When the launch outcome is uncertain it keeps the handoff, because the agent may be reading it.
- **Expiry.** A summary can be read for 7 days after it was built; after that every read is refused as `expired`. The files are removed only by a later sweep that succeeds. A sweep runs in the background after every `restore` and every `drop`, and exits at once while another sweep is running. With no later sweep, an expired handoff stays on disk. A sweep visits only the store named by the environment it runs in; see [Overrides](#overrides).

So a handoff can stay on disk after an uncertain launch, after a release its checks refused, or when the agent worked on another task, until a sweep after its expiry removes it.

## The freeze engine

`.aitask-scripts/aitask_frozen.sh` freezes, restores, drops and reconciles records; the monitors, the [frozen-agent viewer]({{< relref "/docs/tuis/frozenagent" >}}) and `ait ide` all call it. It has no `ait` subcommand: `ait frozenagent` is the viewer. Its forms:

| Command | What it does |
|---|---|
| `freeze <pane_id>` | freeze one agent pane |
| `freeze --all [--dry-run]` | freeze every agent pane on every aitasks session, one at a time (the **Z** key); `--dry-run` lists what it would freeze and stops |
| `restore <id> [--repick [--with-context]] [--session NAME]` | restore one record: resume its session, or with `--repick` re-pick its task; `--with-context` also hands the new agent a summary of the frozen session (see [Re-pick with context handoff](#re-pick-with-context-handoff)) |
| `restore --all [--repick] [--session NAME]` | restore every `frozen` record (see [Restore-All](#restore-all)) |
| `drop <id> [--skip-harvest] [--expect-pane %N --expect-standin-pid N]` | harvest the capture into sitrep, then remove the record, its capture and its viewer; refused when the harvest fails, and `--skip-harvest` discards the capture without it. The two `--expect-*` flags, given together, drop only that frozen instance. It is checked before the harvest and again after it: the record must still be `frozen` in that pane, and the live pane must still be stamped with the record and run that viewer process. Otherwise the drop is refused with `DROP_REFUSED:<id>\|not_frozen` or `\|instance_changed`, and a pane that cannot be read gives `DROP_FAILED:<id>\|instance:unverified`. Either form retires the viewer with a pane kill, never a window kill, so other panes in its window stay and a minimonitor left alone there closes itself. The record is deleted only when the pane is confirmed gone; otherwise `DROP_FAILED:<id>\|kill:<reason>` keeps the record and its capture. While it kills, a drop holds a short-lived `_ait_drop_*` tmux session until the record is deleted, so it completes even when the viewer is the server's last pane; when that session cannot be created the drop fails with `DROP_FAILED:<id>\|keepalive:<reason>` and kills nothing. The monitors' pick flows use the `--expect-*` form |
| `reconcile` | settle every record that is not `live`, then apply the [cleanup rules](#cleanup-rules) |
| `gone --root <path>` / `gone --all-roots` | list, without changing anything, the frozen records whose viewer is not tracked, for one project or for every project grouped by project |
| `reopen <id> [--session NAME]` | bring one record's viewer back; the agent stays frozen. A viewer whose process died (`exited`) is restarted in place, in the same pane; a viewer an earlier reopen left untracked (`stranded`) is adopted; a record with no viewer gets a new window |
| `reopen --root <path> [--session NAME]` | the same for every record of the project whose viewer is not tracked: closed and stranded viewers. An `exited` viewer is tracked, so this form leaves it alone; `reopen <id>` restarts it. A record with a restore survivor (an earlier restore's agent still running) is listed too but never acted on: it gets a `REOPEN_FAILED:` line naming that pane, counts in the `REOPEN_ALL:` total and makes the exit status `1` |
| `close <id> [--expect-pane %N]` / `close <id> <id>...` / `close --root <path>` | close a viewer and keep its record: the record stays `frozen` with its capture, and no longer points at a pane, so reconcile leaves it alone and `reopen` brings it back. The close also removes the shadow and scratchpad panes bound to the viewer, and the window's framework-started minimonitor unless another pane keeps it ([What Close removes]({{< relref "/docs/tuis/monitor/reference" >}}#what-close-removes)). With `--expect-pane` the record must still track exactly that pane. When the viewer is the server's last pane, the close holds a short-lived `_ait_close_*` tmux session until it has saved the record |
| `census --root <path>` / `census --all-roots` | list, without changing anything, every `frozen` record with its viewer's state: `open`, `exited`, `gone` (no viewer), `stranded` or `survivor`, grouped by project. It is what the [frozen viewers dialog]({{< relref "/docs/tuis/monitor/reference" >}}#frozen-viewers-dialog-f) reads |
| `companions --root <path>` / `companions --all-roots` | give every tracked viewer the minimonitor its window should have; running it again starts no second one |

`gone`, `reopen --root` and `companions` are the steps of the [`ait ide` frozen-agent check]({{< relref "/docs/tuis/frozenagent/reference" >}}#the-ait-ide-frozen-agent-check); the frozen viewers dialog dispatches `reopen <id>` and `close <id> --expect-pane` for each marked record. `--session NAME` places a new window in `NAME` and moves an adopted viewer into it, only when that session belongs to the record's project; otherwise that record fails and nothing is created. It has no effect on an in-place restart. Without it, an adopted viewer stays in its current session and a new window goes into the project's own session. `NAME` may not contain `.` or `:`.

`close` prints one line per record:

| Line | Meaning | Exit status |
|---|---|---|
| `CLOSED:<id>\|<pane>\|minimonitor:<verdict>` or `CLOSED:<id>\|already_gone` | closed; the record is kept | 0 |
| `CLOSE_SKIPPED:<id>\|<reason>` | nothing to do: `already_closed`, or `state:<state>` for a record that is not `frozen` | 0 |
| `CLOSE_REFUSED:<id>\|<reason>` | refused before anything changed. `<reason>` is `in_flight` (another operation holds the record), `not_tracked_pane` (the record no longer tracks the `--expect-pane` pane) or `restore_survivor…` (an earlier restore's agent is still running) | 1 |
| `CLOSE_FAILED:<id>\|<reason>` | a step failed and the record was not changed; when the failure came after the viewer was killed, the viewer may already be gone | 1 |
| `CLOSE_ABORTED:<id>\|raced` | the record changed while the close held it, and the close did not record its result | 1 |

Each command prints one result line per pane or record on standard output. Six forms end with a summary line: `restore --all` prints `RESTORE_ALL:<succeeded>/<total>`, `reopen --root` prints `REOPEN_ALL:<reopened>/<total>`, `gone` prints `GONE_COUNT:<n>`, `census` prints `CENSUS_COUNT:<n>`, `companions` prints `COMPANION_COUNT:<n>`, and `freeze --all --dry-run` prints one `WOULD_FREEZE:` line per pane it would freeze, then `FREEZE_ELIGIBLE:<n>`.

The exit status is `0` when every result succeeded (an empty batch counts as success), `1` when at least one failed, and `2` for a usage error. Three commands differ: `gone` and `census` exit `1` only when the session store cannot be read, and `reconcile` always exits `0`, even when it prints `RECONCILE_FAILED:` lines.

`reconcile` respawns a viewer whose pane died, settles a freeze or a restore whose coordinator was killed part-way from what tmux can be seen to hold, and unmarks an agent that came back but still carries its frozen mark, so it can be frozen again. It runs on the maintenance tick of any open `ait monitor` or `ait minimonitor`, about a minute after the TUI starts and then every 10 minutes, and whenever you run it yourself.

### Restore-All

`restore --all` works through every `frozen` record in the store, from every project, one at a time. One record's failure never stops the batch: with three frozen agents and one missing binary, the other two come back. After the per-record lines it prints `RESTORE_ALL:<succeeded>/<total>`.

Without `--repick`, a record fails before anything starts when it has no recorded session id, when its agent cannot resume a session (OpenCode), or when its CLI is unknown or is not the one the restore would launch (see [Which CLI owns the session](#which-cli-owns-the-session)). Such a record keeps its capture; re-pick it with `--repick`. With `--repick`, a record without a task id fails the same way.

A record whose viewer is still in its pane is restored in that pane. When the pane is gone, the agent comes back in a new window of its project's tmux session, under its recorded window name; if that name is taken, the window gets a `-2` suffix (then `-3`, and so on). When the project has no tmux session, one is created the way `ait ide` creates it, named by `tmux.default_session`. A session name already held by another project is never borrowed: that record fails and its capture is kept.

## Overrides

Three environment variables move the state, for a home directory with an unusual layout:

| Variable | Replaces |
|---|---|
| `AITASKS_AGENT_SESSIONS_FILE` | `~/.config/aitasks/agent_sessions.json` |
| `AITASKS_FROZEN_DIR` | `~/.config/aitasks/frozen` |
| `AITASKS_REPICK_CONTEXT_DIR` | `~/.config/aitasks/repick_context` |

Before you set `AITASKS_REPICK_CONTEXT_DIR`:

- The framework sets the directory it names to mode `0700`, even when that directory already exists. Point it at a directory used for nothing else: naming a shared directory removes other users' access to it. A directory inside a git repository is refused.
- Cleanup is per store. A sweep removes expired handoffs only from the store named by the environment it runs in, so handoffs written while the variable pointed somewhere else are not removed by later sweeps of the default store. To clean such a store, run the sweep with its absolute path:

  ```bash
  AITASKS_REPICK_CONTEXT_DIR="/absolute/path/to/old-store" ./.aitask-scripts/aitask_repick_context.sh sweep
  ```

  A relative value is resolved against the current working directory, so reusing a relative setting from another directory sweeps a different store, or none. Use the absolute path, or run the sweep from the directory the original setting was relative to.
