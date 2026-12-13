# The agent session store (framework session) — contributor notes

Contributor-only detail behind the framework session store. The public
architecture (file locations and modes, the single-writer guarantee, record
identity, the five states, operation leases, the session hook's recording
rules, verified / unverified restores, cleanup reasons, the re-pick-with-context
handoff store and the override variables) is on the website at
`website/content/docs/development/framework-session.md`; the user-facing idea
is `website/content/docs/concepts/framework-session.md`. Keep public facts
there and only implementation detail here.

## How the single-writer guarantee is implemented

`aitask_agent_sessions.sh` is the only writer. It holds a lock
(`registry_lock.sh`) around each read-modify-write of
`~/.config/aitasks/agent_sessions.json` and replaces the file atomically
(`os.replace` of a freshly written temp file). That atomic replace is why the
readers (the viewer, `ait monitor`, `ait minimonitor`) take no lock: every
write lands whole. `lib/agent_sessions.py` is the lock-free primitive the
wrapper drives; see its module docstring.

## Pane options and the order they are stamped

`@aitask_record` is stamped on the pane only after the record has been written,
so a pane never points at a record that does not exist yet. Two more pane
options, `@aitask_frozen` and `@aitask_standin_ready`, mark a frozen pane and a
frozen-agent viewer that has finished starting up in it. Together they let the
framework tell "the agent is still here" from "the viewer has taken over"
without trusting a process name. The public page names only `@aitask_record`.

## What an operation lease holds

A lease is a one-time nonce, the coordinator's own process id and the time it
was taken (`op_nonce`, `op_owner_pid`, `op_started_at`). Every command that
changes a leased record must present the matching nonce; that is how a
coordinator that lost a race is made to write nothing. `reconcile` takes a lease
over only when 60 seconds have passed since it was taken and that process id is
no longer alive (`_lease_stale`).

## How the session hook decides it is in the agent's own pane

The hook records only when the pane's process is one of its ancestors and
every process between them can be identified and none is the Codex app-server
daemon. The daemon case is the one this
check exists for: a hand-started Codex agent routed through the shared
app-server daemon would otherwise report the pane that started the daemon.

## How the session hook reads the CLI from a transcript path

For an agent started by hand, the hook infers the CLI from the shape of the
transcript path the agent reports: a Claude Code transcript lives under
`projects/`, a Codex one is a `rollout-…` file. The path counts only when it
names the very session being reported.

## Codex hook timing (measured)

Codex's interactive TUI fires the SessionStart hook only at a session's first
turn, not at launch. That is the measured behaviour of Codex 0.163.0; Codex
0.153.4 fired it only under `codex exec`. It is why a resumed Codex agent is
verified from the transcript its process holds open rather than by waiting for
the hook, and why a late hook report can upgrade an unverified restore.

The public pages state only the rule (the hook fires at the first turn). Keep
version numbers here, and re-measure when a Codex release changes the timing.

## How the open transcript is read

The coordinator learns which session's transcript a resumed Codex process
holds open from `/proc` on Linux and from `lsof` on macOS (the macOS probes,
`ps` / `lsof` / `sysctl(KERN_PROCARGS2)`, are described in the comment block
above `_ps_probe` in `lib/agent_sessions.py`). On any other platform the read
finds nothing, so the restore falls back to liveness and reports unverified.
The same read captures an older Codex agent's session at freeze time.

## Overrides and the test suite

`AITASKS_AGENT_SESSIONS_FILE` and `AITASKS_FROZEN_DIR` are what the test suite
uses to keep every test off the real `~/.config/aitasks/` state. The
end-to-end fixtures for frozen agents are `tests/lib/frozen_fixtures.sh` (see
`testing_conventions.md`).

## Re-pick with context: the handoff store

`restore <id> --repick --with-context` (`lib/agent_restore.py`) hands the new
agent a digest of the frozen session through a private store owned by
`lib/repick_context.py`; the agent reads it with `aitask_repick_context.sh`
and the task-workflow procedure `prior-session-context.md`. The public page
documents the store's location, verbs, lifetime and overrides; this section
records why it is built this way.

### Why the handoff is not a session-store field

- The session store is global across projects, and older framework copies
  drop unknown record fields on write; an unknown `restore_mode` makes the
  whole store unreadable to them. A new field or mode would break every older
  project on the machine.
- The re-pick's own acknowledgement destroys the source: `agent_sessions.upsert`
  overwrites `codeagent_session_id` / `transcript_path` with the new session's
  and drops the captures within seconds of the launch. So the digest is built
  and published **before** the launch, under the restore's lease, from a
  bounded re-read of the record.

### Layout and publish

```
<root>/<record>/.staging-<nonce>-<token>/{capture,transcript}/{digest.md,meta.json}
<root>/<record>/<nonce>/{digest.md,meta.json}        (published)
```

- Each attempt has its own nonce (the restore lease's `op_nonce`), so a
  leftover from an earlier attempt can never block a later one: the agent finds
  its handoff by `AITASK_RESTORE_RECORD` + `AITASK_RESTORE_NONCE`, never by
  matching transcript text.
- `prepare_context` runs a `build` child (the record arrives on a capped stdin
  pipe; it does every read, format, hash and fsync) and a `publish` child (one
  `rename`). The coordinator does no filesystem work and enforces one deadline,
  `agent_frozen_ops.CONTEXT_BUILD_BUDGET`. Each build stage commits a complete
  `digest.md` + `meta.json` pair with one directory rename, only when it has
  usable content; `publish` prefers `transcript` over `capture`. Any failure
  returns not-published and the re-pick goes ahead plain, with a
  `WARNING:<id>|context: none (<why>)` line on stderr.
- Staging is token-scoped (`CLAIMED:` proof gates publish and discard), and a
  discard removes a published handoff only when its `meta.json` carries the
  attempt's token.
- Every access below the root goes through `O_NOFOLLOW|O_DIRECTORY|O_NONBLOCK`
  directory fds, and file opens are `fstat`-checked, so an in-store symlink,
  FIFO or swapped directory reads as `missing`. The root is refused when it, or
  an ancestor, holds `.git` (`store_in_repo`), and `_open_root(create=True)`
  `fchmod`s the root itself to `0700` — the reason the public page warns
  against a shared override directory.

### What rides the environment

- Only the fixed token `AITASK_RESTORE_CONTEXT=1`, and only when a digest was
  published. `respawn_if_stamped` splices every `-e NAME=value` unquoted into
  tmux's `if-shell` branch, so nothing variable may ride there.
- The store the coordinator wrote to is pinned onto the launch command as
  `env AITASKS_REPICK_CONTEXT_DIR=<shlex-quoted path>` (`_pin_context_store`),
  because the replacement runs in the tmux server's environment, not the
  coordinator's. A relative store is joined to the coordinator's cwd with
  `os.path.join` and **never normalised**: `abspath` would collapse `link/..`
  lexically, while the store resolves with `realpath`, which follows the link
  first.

### The support gate

`agent_restore.repick_launch` builds the re-pick command once and reads the
launch agent from that command's own leading `env AITASK_AGENT_STRING=<v>`
token (the wrapper prints it from the value it built the command with, t1850).
`context_blocker` gates on that string — never on the record's stored kind,
which only chooses the digest source — against `CONTEXT_CONSUMER_KINDS`
(`("claudecode", "codex")`) and that kind's entry in
`CONTEXT_CONSUMER_MARKERS`, which must all be files in the record's root. A
second resolver call could name a different agent than the one launched.

The markers are per kind because the consumers differ. Both need the helper
(`aitask_repick_context.sh`) and the procedure source
(`.claude/skills/task-workflow/prior-session-context.md`), because Codex renders
its task-workflow from that same source. Codex also needs its pick stub
(`.agents/skills/aitask-pick/SKILL.md`) and its tool mapping
(`.agents/skills/codex_tool_mapping.md`). A kind with no entry has no consumer.

Presence is not enough for Codex: an older framework ships all four files
without the rules its live run depended on. `CONTEXT_CONSUMER_CAPABILITIES`
lists versioned `ait-capability:` tokens that must appear in the destination's
own copies. The token `repick-new-invocation-not-restart-v1` sits in the tool
mapping beside the not-a-restart rule, and `repick-survey-line-verbatim-v1` sits
in the procedure beside the survey-line rule. A file that is a symlink, is not a
regular file, or is larger than 512 KiB counts as missing its token. A token
matches only as a whole: a letter, digit, `_`, `-` or `.` directly before or
after it fails the match, so `…-v10` never satisfies a `…-v1` requirement. Changing
either rule means bumping its token in the file and in the constant together;
`tests/test_agent_restore.py` checks that each token sits just before its rule.

**Digest source.** The record's kind picks the parser
(`repick_context.TRANSCRIPT_EXTRACTORS`): a Claude Code JSONL transcript, or a
Codex rollout, read only at its `event_msg` / `item_completed` layer (the pinned
shape and why the other layers are ignored: `tests/data/repick_context/README.md`).
Any other kind, or a transcript with no usable records, gets the capture tail.

**Adding a kind** requires a recorded live run in which a replacement of that
kind read the digest; rendered procedure text is not proof. Codex's run
(t2392_5) checked that the restore variables reach the agent's shell, that
`status` / `show` / `release` run unprompted under its `workspace-write`
sandbox against a store with the default store's sandbox permissions, that the
digest tags the typed reply `[user-typed]` and the questions-server answer
`[tool-output]`, that the survey line is shown, that a prior answer is asked
again with "Previously answered" on the chosen option only, and that the
handoff is released. The Codex tool mapping says a new skill invocation is not
a restart: without that rule a re-picked Codex can resume the frozen session's
open question through `aitask_question_outstanding` and skip Step 4, so it never
reads the digest.

**OpenCode and agy stay out.** Neither has a transcript parser, so their digest
would be the capture tail only; OpenCode records no session through a hook, and
its restore is `resume_unsupported:opencode`. Neither has a live run. Adding
them is the follow-up task t2508.

### Cleanup rules

- **Positive evidence only.** `_Attempt` keeps one `replacement` fact per
  launch candidate. The handoff is discarded (detached, token-bound) only when
  every candidate is `none` (nothing started) or `removed` (a started
  replacement was removed by a guarded respawn); anything uncertain keeps it
  for a replacement that may be reading it. Never route on error strings.
- **Quarantine never deletes.** Removal moves the directory to
  `.verifying-<owner>-<epoch>-<rand>-<orig>`, checks its (dev, inode), then
  renames it `.releasing-*` and clears it through the verified fd. A
  `.verifying-*` entry is restored once its owner is gone or
  `QUARANTINE_GRACE` has passed; recovery restores, it never deletes.
- **The sweep** (`spawn_sweep_detached`) is detached, self-limited (alarm armed
  before any filesystem access, `SWEEP_DEADLINE`), and takes a non-blocking
  lock. It is the last action of `restore` (every mode) and `drop`, after the
  final result line, never before `restore-begin`. It inherits the caller's
  environment, so it visits only that environment's store.
- `status` / `show` / `leak-check` / `release` short-circuit on
  `AITASK_RESTORE_CONTEXT` in the bash wrapper before any sourcing, so an
  ordinary pick touches nothing. `release` runs the full read checks first and
  is a `NOOP` when they refuse. `leak-check` exits 0 with
  `NO_PRIOR_CONTEXT:<reason>` when no digest is readable (`expired` included):
  a caller must test for `CLEAN`, never treat exit 0 as a passed check.

### Trust boundary and the leak check

The digest is untrusted historical evidence: the fixed header, the `> | `
excerpt prefix and the origin tags exist so the consumer can quote it without
obeying it (`prior-session-context.md` `## Trust rules`). `leak_check` flags a
line holding a byte-exact run of `LEAK_RUN` (48) characters from any excerpt
line, with no normalisation. It is a backstop, not a proof: a paraphrase, a
re-wrapped line or a shorter quote passes it.

### Tests

- Test seams (`AITASKS_REPICK_CONTEXT_BUILD_DELAY` / `_BUILD_EXIT` /
  `_PUBLISH_DELAY` / `_PUBLISH_MARK` / `_PIPE_SIZE` / `_SWEEP_*`) are honoured
  only with `AITASKS_TEST_MODE=1`.
- Every test that runs `restore` or `drop` must point
  `AITASKS_REPICK_CONTEXT_DIR` at a fixture directory with no `.git` ancestor,
  or the sweep those CLIs spawn reaches the real store; the live shell suites
  export it, and `tests/test_agent_restore.py` stubs `_spawn_sweep` in
  `setUpModule`.
- Coverage: `tests/test_repick_context.py`, `tests/test_repick_context_cli.sh`,
  the context classes in `tests/test_agent_restore.py` and
  `tests/test_frozenagent_app.py`, the `m4c` / `m5c` sections of
  `tests/test_frozen_reopen_live.sh`, and the consumer's
  `tests/test_prior_session_context_procedure.sh`.

## Related contributor docs

- Pane option names and who stamps or clears each one (`@aitask_record`,
  `@aitask_frozen`, `@aitask_standin_ready`): `tmux_gateway.md`, the pane
  option table.
- Frozen stand-in panes as a companion-pane case, and where the state machine,
  lease and reconcile table are specified: `tui_conventions.md`, "Frozen
  stand-in panes are a third companion-pane case".
- Adding or changing a session hook: `aitasks_extension_points.md`, "Adding a
  code-agent session hook".
