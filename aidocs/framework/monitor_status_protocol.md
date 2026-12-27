# Monitor status protocol — one producer, many clients

`ait monitor`, `ait minimonitor` and applink each used to build their own
`TmuxMonitor` and scan every tmux pane on their own timer. The shared monitor
status server replaces that with **one producer per (tmux server, framework
`VERSION`)** whose output every client subscribes to. This document is the wire
between that server and its clients: newline-delimited JSON over a Unix socket,
a snapshot followed by per-generation deltas, a handful of requests, and a
recording format that doubles as the parity fixture for the Go monitor.

Read this when you edit `.aitask-scripts/monitor/status_protocol.py`,
`.aitask-scripts/monitor/status_recording.py`,
`.aitask-scripts/monitor/status_client.py`, the recorded fixtures under
`tests/fixtures/monitor_status/`, or the status server, or anything that speaks
this protocol in another language.

Read together with:

- `aidocs/framework/monitor_idle_and_prompt_detection.md` — what `is_idle`,
  `awaiting_input` and `awaiting_input_kind` mean, and the "verbatim
  reproduction" rule the fixtures obey.
- `aidocs/applink/protocol.md` — the mobile wire protocol. applink stays the
  remote path; this protocol is local only. The additive-versioning rule below
  is the same one.
- `aidocs/framework/tmux_gateway.md` — the server's tmux calls go through the
  gateways like every other caller.

The member tables in this document are pinned to the Python codec's schema
tables by `tests/test_monitor_status_protocol.py` (each table is preceded by a
`schema:` marker comment). Change a table and the codec together.

## Scope

- **Local only.** A Unix stream socket, no TCP, no TLS, no pairing. Server and
  clients run as the same user on the same host.
- **One server per (tmux server/socket, framework `VERSION`).** Prompt patterns
  change between releases, and several framework versions can share one tmux
  server, so a client only ever talks to the server of its own version.
- **What the server owns:** the producer (`TmuxMonitor`) — discovery and the
  session→project map, capture, ANSI stripping, prompt classification and
  `agent_key`, the idle clock, shadow pairing (`@aitask_shadow_target`), the
  completed set and the discovery facts.
- **What stays client-side:** the client's own pane and the multi-session `M`
  filter, the parked placeholder substitution, the minimonitor review loop's
  raw-tail captures, every action (send-keys, kill, pick, shadow spawn), the TUI
  switcher. See [Client-side settings](#client-side-settings).

## Transport and framing

- A Unix **stream** socket carrying UTF-8 JSON, **one object per line**, each
  line terminated by `\n`. A message is complete only when its `\n` arrives.
- Encoders write compact JSON with **sorted keys**, `ensure_ascii` off, and never
  NaN or Infinity. Lone UTF-16 surrogates in a string are replaced with U+FFFD
  before writing. Control characters (including the ESC of ANSI sequences)
  appear as JSON `\u` escapes, so no line ever contains a raw newline or ESC.
- Integers are JSON numbers **without a fraction or exponent**. A number that a
  member declares as an integer and is written `1.0` or `1e2` is malformed (a Go
  `int64` field refuses it too). Numbers declared as seconds may be integers or
  fractions; senders round them to milliseconds. Receivers range-check a number
  as the exact value it denotes — a 400-digit integer is out of range, never an
  overflow.
- **Line limits** (the terminating `\n` not counted): 64 KiB client→server,
  64 MiB server→client. A record's `content` is capped at 4 MiB characters;
  lists and maps at 4096 items.
- Each connection is ordered: the server writes one ordered outbound sequence per
  connection (see [Ordering](#ordering)).

## Envelope

Every message is an object with a `type` member naming its kind. Other members
depend on the type.

- Client requests may carry an `id`: a string of at most 128 characters, or an
  integer `0 … 2^53−1`. A `result`, an `error`, and a `snapshot` sent as a reply
  echo it.
- Every server message carries `ts`: wall-clock epoch seconds, rounded to
  milliseconds.

Message types by direction:

<!-- schema:list types-client -->
- `hello`
- `subscribe`
- `set_content`
- `set_pins`
- `refresh`
- `set_compare_mode`
- `cycle_compare_mode`
- `capture`
- `overlap_detail`

<!-- schema:list types-server -->
- `welcome`
- `snapshot`
- `delta`
- `result`
- `error`

<!-- schema:list types-recording -->
- `recording`
- `welcome`
- `snapshot`
- `delta`

## Versioning

- `proto` is an integer **major** version. This document defines `1`.
- `VERSION` equality (the framework version) is what makes a server "the right
  server" for a client. `proto` is what a codec, a recording and a replayer
  check.
- **Additive changes do not bump `proto`:** new optional members, new request
  types, new error codes, new values of an open string.
- **Open strings** — receivers must accept values they do not know:
  `awaiting_input_kind` (one value per prompt pattern; adding a pattern adds a
  value), `control_state`, and an error's `code`. *Renaming or removing* a value
  is the breaking edit, because a client keyed on that value silently stops
  matching.
- **Closed enums** — a new value requires a `proto` bump, because renderers
  branch on them:

<!-- schema:list category -->
- `agent`
- `tui`
- `other`

<!-- schema:list compare_mode -->
- `stripped`
- `raw`

- **Unknown members are ignored** at every level — top-level, inside records,
  inside `pane`, inside results. The Python decoder drops them from its
  normalized output.
- **Unknown message types:** a client ignores a server message type it does not
  know. A server answers an unknown request type with
  `error{code:"unknown_type"}` and keeps the connection.

## Malformed input

A line is **malformed** if it:

- is not valid UTF-8, not JSON, or not a JSON object;
- is empty;
- has a duplicated member name at any level;
- is missing `type` or a required member;
- has a member of the wrong type — a bool is not an integer, and neither is any
  number with a fraction or exponent;
- has a number out of range, or a pane id that is not, as a whole string, `%`
  followed by 1–10 ASCII digits (`"%1\n"` and `"%\u0661"` are malformed);
- has a closed-enum member with a value outside its list, or an oversize string
  or list;
- has a `pane` member whose `pane_id` (in `panes`) or `shadow_target` (in
  `shadows`) does not equal the map key;
- is a message type that is not valid in its direction (a client sending
  `snapshot`, a `recording` header on a socket).

A malformed client line **within the size limit** is answered with
`error{code:"bad_message"}` and the connection is kept, as applink does — except
before the handshake, where the server answers and closes. A malformed server
line is a protocol violation: the client disconnects and reconnects or falls
back to in-process scanning.

**Error replies stay correlated and bounded.** When the offending line is a JSON
object whose `id` is itself a valid id, the error reply echoes that `id` — even
though the rest of the request is malformed or its type unknown — so a client
with several requests outstanding can match the error to its request. Likewise
the object's `type` is echoed as `request` when it is a string of at most 64
characters. An invalid `id` and an over-long `type` are never echoed, and the
`message` diagnostic is capped at 4096 characters: an error reply must never
itself fail to encode.

### Oversized lines

A line longer than the receiver's limit is a **framing error**, not a malformed
message, because it cannot be re-framed safely: once the limit is crossed, the
rest of that line — which may arrive in later fragments — would otherwise be
parsed as a message of its own. So the receiver never tries to resynchronize
inside the stream:

- a server sends `error{code:"too_long"}` and **closes** the connection;
- a client closes the connection and reconnects or falls back.

This holds whether the oversized line arrives in one write or in fragments, and
requests that follow it on the same connection are never answered. An
unterminated tail at EOF is discarded, never parsed.

Python note: `asyncio.StreamReader.readline()` raises `ValueError` at the
reader's limit and, for a fragmented line, clears its buffer mid-line — exactly
the desync this rule avoids. `status_protocol.read_line()` treats that error as
terminal (`FramingError`), and both the replayer and the recorder use it.

## Handshake

The client speaks first. Before a `welcome`, any other request is answered with
an error and the connection is closed.

<!-- schema:message hello -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `proto` | integer | yes | The client's protocol major version. |
| `version` | string | yes | The client's framework `VERSION`. |
| `client` | object | yes | Who is connecting (below). Informational: logs and diagnostics. |

<!-- schema:object hello.client -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `kind` | string | yes | `monitor`, `minimonitor`, `applink`, `recorder`, … (open). |
| `pane` | pane id | no | The client's own tmux pane, when it has one. |
| `pid` | integer | no | The client's process id. |

The server answers with a `welcome`, or with an `error` and then closes:
`proto_mismatch` (carrying `server_proto`) or `version_mismatch` (carrying
`server_version`). A client that gets either falls back to in-process scanning
— it is talking to the wrong server.

<!-- schema:message welcome -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `ts` | seconds | yes | Server wall clock. |
| `proto` | integer | yes | The server's protocol major version. |
| `version` | string | yes | The server's framework `VERSION`. A replayer echoes the client's. |
| `server` | object | yes | Which implementation answered (below). |
| `replay` | object | no | Present only when a replayer answered (below). |

<!-- schema:object welcome.server -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `impl` | string | yes | `python`, `go`, `replay`, `scenario`, … (open). |
| `pid` | integer | no | The server's process id. |
| `jobs` | list of objects | no | The [shared jobs](#shared-jobs) this server runs for its subscribers (below). Absent or empty: none. |

<!-- schema:object welcome.server.job -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `name` | string | yes | The job, e.g. `maintenance`. |
| `identity` | string | yes | What this server's job works on. A client defers only to an identity equal to its own. |

<!-- schema:object welcome.replay -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `recorded_version` | string | yes | The `version` of the recording being replayed. |
| `source` | string | yes | The recording header's `source`. |

A replayer is a fixture server, not "the wrong server": it **echoes the
client's `version`** so any client of any version can replay any recording, and
marks itself with `replay`.

### Shared jobs

A shared job is periodic work that must run once for a set of stores, however
many monitors are open. The server runs it for its subscribers; a monitor runs
it only while no server covers its stores. The protocol carries one decision
and nothing else: who starts the job.

- **Server side.** A server that runs a job lists it in `welcome.server.jobs`
  with the `identity` of what its copy of the job works on.
- **Client side.** `MonitorClient.job_runner(job, identity)` answers:

  | Answer | When | The client |
  |---|---|---|
  | `server` | Mode `server`, and the last `welcome` lists the job with the client's own identity. | Starts nothing. |
  | `none` | A replay (historical data through a read-only client), or the first connection attempt is still pending. | Starts nothing. |
  | `local` | Everything else: `AITASKS_MONITOR_SERVER=0`, server unavailable, connection lost, job not listed, identity differs. | Starts the job itself. |

No message schedules or starts a job, and the answer may be
momentarily wrong on either side (a reconnect, a server that is just exiting).
That is safe because the job itself decides whether it runs: it takes a claim
beside the stores it writes and keeps its schedule there, so a second start
finds the work running or recently done and exits. Handoff in either direction
therefore needs no coordination.

There are two jobs, `maintenance` and `overlap`.

`overlap` finds the running tasks that declared the same files, and is the one
job whose results travel in the stream ([File overlaps](#file-overlaps)). Its
`identity` is the fixed string `claims-1`, the version of the overlap rules: it
changes with the levels or the rules, never with a store path, because every
result names the project it belongs to. Its claim is the scan lock of each
checkout (`file_claims.md`, "The snapshot").

`maintenance` is the marks and sessions purges, the frozen
reconcile, and the sitrep harvest, crash check and refresh, as one ordered pass
in its own process. Its contract — the command, the claims, the deadlines — is
the module docstring of `.aitask-scripts/lib/maintenance_pass.py`. Its
`identity` is printed by `python3 .aitask-scripts/lib/maintenance_pass.py
identity`: a digest of the canonical paths of the sessions store, the marks
store and the frozen directory, so a client whose environment points at other
stores never defers to this server. `monitor/maintenance.py` holds the driver
both runners use (`MaintenanceDriver.tick()`): it reads the next due time from
the claim records, writes the observation file from the runner's own discovery
and starts the pass detached.

A client also uses the `maintenance` identity to decide whether the server's
[frozen-agent badges](#frozen-agent-badges) describe its own stores.

## Subscription and generations

<!-- schema:message subscribe -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `id` | id | no | Echoed by the reply snapshot. |
| `content` | selection | no | Whose `content` this client receives: `"all"` (default), `"none"`, or an array of pane ids. See [Content selection](#content-selection). |
| `include_shadows` | bool | no | Whether shadow records are sent (default `true`). |
| `pins` | pins | no | This client's capture pins (default none): `"all"` or an array of `[session, window]` pairs. See [Client-side settings](#client-side-settings). |
| `overlaps` | bool | no | Whether this client shows file overlaps (default `false`). It only creates the demand that lets the server scan. The results go to every subscriber. A repeated `subscribe` without the member keeps the earlier value. |

There is no session filter: the multi-session `M` toggle is client view state
and the client filters by session itself.

The reply is a `snapshot` with every required member present:

<!-- schema:message snapshot -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `ts` | seconds | yes | Wall clock of the generation it describes. |
| `gen` | integer | yes | That generation. |
| `id` | id | no | The request's `id`, when the snapshot is a reply that carried one. |
| `panes` | map pane id → record | yes | Every agent-facing pane, full records. |
| `shadows` | map pane id → record | yes | Shadow records keyed by the **followed** pane id. |
| `completed` | array of pane ids | yes | Panes whose task is finished (below). |
| `sessions` | map name → session | yes | The session→project map. |
| `parked` | array of pairs | yes | The global parked set, `[session, window]` pairs. |
| `discovery` | object | yes | The producer's discovery facts for this generation. |
| `control_state` | string | yes | The producer's tmux control-channel state (open string). |
| `options` | options sample | no | The producer's dated sample of the shared tmux server options, re-aged to the reply's send time. Omitted when the producer has none or it has expired. |
| `overlaps` | map project root → overlap entry | no | The newest [file overlaps](#file-overlaps). Absent when the producer computes none: the receiver then holds none. |

After it, the server sends **one `delta` per producer commit** — a tick, or the
effects of a `refresh`:

<!-- schema:message delta -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `ts` | seconds | yes | Wall clock of this generation. |
| `gen` | integer | yes | This generation: the previous one plus one. |
| `panes` | map pane id → record or patch | no | Panes added (full record) or changed (patch). |
| `removed` | array of pane ids | no | Panes gone this generation. |
| `shadows` | map pane id → record or patch | no | Shadows added or changed, keyed by the followed pane id. |
| `shadows_removed` | array of pane ids | no | Followed pane ids whose shadow is gone. |
| `completed` | array of pane ids | no | Replaces the completed set. |
| `sessions` | map name → session | no | Replaces the session→project map. |
| `parked` | array of pairs | no | Replaces the global parked set. |
| `discovery` | object | no | Replaces the discovery facts. |
| `control_state` | string | no | Replaces the control state. |
| `options` | options sample | no | Replaces the options sample: present after every successful full tick, absent from a partial `refresh`'s delta. |
| `overlaps` | map project root → overlap entry | no | Replaces the whole map. Absent means unchanged. |

- A delta is sent **even when nothing changed** — it is also the heartbeat that
  keeps `gen` contiguous.
- One message describes exactly one generation; every member it carries is a
  fact of that generation. A pane whose capture failed in a tick is absent from
  that generation (it is `removed`, and comes back as a full record when it is
  captured again), exactly as it is absent from that tick's in-process snapshot
  dict.

### Generation rules

- `gen` counts per server process. Each connection starts with a fresh client
  state, so a restarted server resetting `gen` does no harm.
- A delta with `gen ≤ state.gen` is stale and is dropped.
- A delta with `gen == state.gen + 1` applies.
- A larger `gen` is a **gap**: the client sends `subscribe` again and gets a
  fresh snapshot.
- A delta that arrives before any snapshot is an error.
- A snapshot replaces the client's state wholesale.

### Initial and repeated subscription

The first `subscribe` on a connection starts that connection's **one** stream. A
later `subscribe` on the same connection is a **resync**:

- it changes `content` / `include_shadows` / `pins` when it carries them;
- it is answered with a snapshot of the **current** state — the state at the
  `gen` of the last delta already sent on this connection;
- the one existing stream then continues from `gen + 1`.

It never starts a second stream, never replays history, and never rewinds.
`set_content` follows the same rule.

### Ordering

Each connection has exactly one ordered outbound sequence. A reply snapshot (to
`subscribe` or `set_content`) is placed in that sequence **between two
deltas**: every delta before it was encoded under the old selection, its `gen`
equals the last delta sent, and every delta after it is encoded under the new
selection. The server never sends a delta whose `gen` is not the reply
snapshot's `gen + 1`. `result` and `error` replies go into the same sequence, so
`result{request:"refresh", gen}` always arrives after the delta that carries that
`gen`.

### Patches

- An entry in `panes` or `shadows` for an id the client does not hold must be a
  **full record**.
- For an id the client holds, the entry is a **patch**: each member present
  replaces the stored member wholesale. `pane` is one member — there is no deep
  merge. A patch cannot remove a member.
- `removed` / `shadows_removed` delete entries.
- The other top-level members, when present, replace the stored value wholesale.

### Content selection

- Selection affects **only** the `content` member of pane records and shadow
  records. Every pane, and every other member, is sent whatever the selection —
  status metadata is independent of it. A shadow's content follows its
  **followed** pane id.
- A record for an unselected pane carries no `content`; clients treat it as
  `""`. A patch that would carry only unselected content is not sent at all (the
  delta itself still is).
- `set_content` is answered with a fresh snapshot under the new selection, so
  newly selected panes arrive with their current content.

## Records

A pane record and a shadow record have the same shape. A **full record** has
every required member; a **patch** is any subset.

<!-- schema:object record -->
| Member | Type | Required | From (`PaneSnapshot` unless noted) |
|---|---|---|---|
| `pane` | object | yes | `pane` — every `TmuxPaneInfo` field (below). |
| `content` | string | no | `content`: the raw capture **with ANSI escapes** (`capture-pane -p -e -S -<capture_lines>`, scrollback plus the visible pane). Absent for an unselected pane; `""` for a parked or frozen placeholder. |
| `idle_seconds` | seconds | yes | `idle_seconds`: seconds since the content last changed, as of `ts`. `0` for a parked or frozen placeholder. |
| `is_idle` | bool | yes | `is_idle`: `idle_seconds` above the session's idle threshold (agent panes only). `false` means *no verdict* on a placeholder. |
| `awaiting_input` | bool | yes | `awaiting_input`. |
| `awaiting_input_kind` | string | yes | `awaiting_input_kind`: the first matching prompt pattern's name, or `""`. Open string. |
| `agent_key` | string | yes | `agent_key`: the resolved agent (`claude`, `codex`, `opencode`), or `""`. |
| `scoped` | bool | yes | `scoped`: matching was narrowed to that agent's patterns. `false` means the kind came from the unscoped list. |
| `parked` | bool | yes | `parked`: a placeholder for a pane the producer deliberately did not capture. |
| `frozen` | bool | yes | `frozen`: a frozen agent's stand-in viewer. Takes precedence over `parked`. |
| `frozen_record_id` | string | yes | `frozen_record_id`: the store record id when `frozen`, else `""`. |
| `frozen_sitrep` | string | no | `frozen_sitrep`: the frozen agent's sitrep badge state (a `lib/frozen_sitrep.py` state name), already bound to this stand-in. `""` or absent is "no verdict": show no badge. Open string: a client shows a value it does not know as *unknown*, never as safe to drop. A producer that sends it always sends it, with `""` for no verdict, because a patch cannot remove a member. See [Frozen-agent badges](#frozen-agent-badges). |
| `shadow_concerns` | object or null | no | `shadow_concerns` (below), on shadow records only: the producer's verdict on the shadow's newest concern block. `null` or absent is "no verdict": show it as unknown, never as "no concerns". Always sent on a shadow record, because a patch cannot remove a member. See [Shadow verdict and loop state](#shadow-verdict-and-loop-state). |
| `compare_mode` | enum | yes | Producer: `get_compare_mode(pane)` — `stripped` or `raw`. |
| `compare_override` | bool | yes | Producer: `is_compare_mode_overridden(pane)`. |
| `last_change` | seconds or null | yes | Producer: `get_last_change_wall(pane)` — wall clock of the last content change, or `null` if none was ever observed. |

<!-- schema:object pane -->
| Member | Type | Required | From `TmuxPaneInfo` |
|---|---|---|---|
| `window_index` | string | yes | `window_index` |
| `window_name` | string | yes | `window_name` |
| `pane_index` | string | yes | `pane_index` |
| `pane_id` | pane id | yes | `pane_id` |
| `pane_pid` | integer | yes | `pane_pid` |
| `current_command` | string | yes | `current_command` |
| `width` | integer | yes | `width` |
| `height` | integer | yes | `height` |
| `category` | enum | yes | `category.value` — `agent`, `tui` or `other` |
| `session_name` | string | yes | `session_name` |
| `shadow_target` | pane id or `""` | yes | `shadow_target`: on a shadow record, the followed pane id (equal to its key) |
| `history_size` | integer or null | yes | `history_size` |
| `frozen_record` | string | yes | `frozen_record` (`@aitask_frozen`) |
| `record_id` | string | yes | `record_id` (`@aitask_record`) |
| `standin_ready` | string | yes | `standin_ready` (`@aitask_standin_ready`) |
| `pane_dead` | bool | yes | `pane_dead` |
| `shadow_loop` | string or null | no | `shadow_loop`, on shadow records only: the status of the auto-recheck loop armed for the followed agent, already validated. `""` is "no loop armed"; `null` or absent is "not known" and must not be shown as off. Open string: `waiting`, `delivering`, `fired`, `holding`; show any other as armed with an unknown status. |

<!-- schema:object record.shadow_concerns -->
| Member | Type | Required | From `ShadowConcerns` |
|---|---|---|---|
| `state` | string | yes | `none`: no complete concern block. `counted`: the two counts are valid. `unreadable`: a block is there but could not be counted. Open string: read any other as `unreadable`. |
| `actionable` | integer | yes | Concerns that need addressing; `0` unless `counted`. |
| `blocking` | integer | yes | How many of those are blocking; `0` unless `counted`. |
| `stale` | bool or null | yes | `true` when the agent changed after the block was written, `null` when that cannot be told. |

Not on the wire:

- `PaneSnapshot.timestamp` — it is process-local monotonic time. A receiver
  stamps its own when it converts a record (`pane_snapshot(record,
  timestamp=…)`).
- The `@aitask_monitor_kind` and scratchpad discovery columns — companion and
  scratchpad panes never reach a snapshot.

## Top-level members

- **`shadows`** — the producer's shadow snapshots (`get_shadow_snapshot`), keyed
  by the followed pane id; each record's `pane.shadow_target` equals its key.
- **`completed`** — sorted pane ids of AGENT panes whose task (resolved from the
  window name, `agent-(pick|qa|resume)-<id>`) is `Done` or already archived.
  Excluded are panes that are parked or frozen in their record, **and** panes
  whose `[session, window]` is in the global parked set even when another
  subscriber's pin had them captured live. That keeps the set identical for every
  client. This is the clients' `_compute_completed_panes` rule
  (`is_task_completed`), moved server-side.
- **`sessions`** — the session→project map (`get_session_to_project_mapping`):

<!-- schema:object session -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `project_root` | string | yes | The session's project root. |
| `project_name` | string | yes | The project's display name. |

- **`parked`** — the **global** parked set: `agent_marks.parked_session_windows`
  of the per-user marks store and the session→root map, as sorted
  `[session, window]` pairs. It is the same for every client.
- **`discovery`** — the producer's discovery facts of this generation. Clients
  use them to tell "the agent is gone" from "its capture failed this tick" (the
  mark purge and the minimonitor's own-agent check fail closed without them).

<!-- schema:object discovery -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `enumerated` | array of strings | yes | `last_enumerated_sessions()`: the sessions scanned this generation. Not the same as the keys of `sessions`. |
| `agents` | array of pairs | yes | `last_discovered_agents()`: `[session, window]` of every agent window listed, captured or not. |
| `windows` | array of windows | yes | `last_discovered_panes()`: every pane of every agent window, helper panes included. |
| `shadow_evidence` | shadow evidence | no | `last_shadow_evidence()`: the shadow bindings this generation's listing showed. Omitted by a producer that has none; a client then cannot prove a shadow absent. |

<!-- schema:object discovery.window -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `session` | string | yes | Session name. |
| `window` | string | yes | Window name. |
| `panes` | array of panes | yes | The window's panes, sorted by pane number. |

<!-- schema:object discovery.pane -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `id` | pane id | yes | Pane id. |
| `pid` | integer | yes | The pane's process id. |
| `dead` | bool | yes | `#{pane_dead}`. |

<!-- schema:object discovery.shadow_evidence -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `scanned` | array of strings | yes | The sessions this pass tried to list. A session here but not in `enumerated` failed to list. |
| `complete` | bool | yes | False when the parse rejected a listing row (unexpected field count, e.g. a tab in a window name), so a marker may be missing. |
| `bindings` | map of pane id to pane id | yes | Every pane whose `@aitask_shadow_target` is a well-formed pane id once surrounding whitespace is removed, mapped to that id. Read from the listing before capture: a shadow whose capture failed, and a frozen stand-in with a retained marker, are included. Malformed markers are left out. |

A subscriber may treat "no shadow for followed pane `F`" as proven only when
it is not resynchronizing after a gap (the state it holds then predates the
gap), `shadow_evidence` is present, `complete` is true, every `scanned` session
is in `enumerated`, and no binding names `F`. It may use the `shadows` record for `F`
only when that record's pane is the newest (highest `%N`) pane bound to `F`.
In any other case it asks tmux directly. Sessions the producer does not scan
are not covered: a shadow moved by hand into one is not in `bindings`.

- **`control_state`** — `TmuxMonitor.control_state`: today one of `connected`,
  `reconnecting`, `fallback`, `stopped`. Open string; display it as given.
- **`options`** — a dated sample of the shared tmux **server** options the
  minimonitors keep their list filter and key-hint mode in
  (`@aitask_minimonitor_filter`, `@aitask_minimonitor_key_hints`), read by the
  producer once per full tick (see "Ticks"). It lets a subscribed minimonitor
  skip its own per-tick `show-options` reads.

<!-- schema:object options -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `ts` | seconds | yes | Wall clock when the reads started. Informational. |
| `ttl` | seconds | yes | How long after the reads the sample may vouch: twice the tick interval plus the read timeout. |
| `age` | seconds | yes | The sample's age when this message was built. |
| `values` | map of string to string | yes | Option name → its `show-options -sqv` output. A key is present only when its read succeeded this tick; a value that cannot cross the wire unchanged (over `MAX_TEXT_CHARS`, a lone surrogate) is left out. |

  - **A trigger, never a value to adopt.** A receiver may rely on the sample for
    `ttl − age` after receipt (its own clock), and only to decide whether to
    read the option itself. It re-reads before adopting, so its own staleness
    guards decide. An absent key is unknown.
  - **Freshness counts from the read.** A snapshot re-ages the sample at send
    time and omits it once `age` reaches `ttl`. A partial `refresh` reuses the
    published sample, so its delta does not carry `options`. Pings and deltas
    without `options` never renew it. A receiver whose full ticks stop arriving
    therefore stops trusting the sample within one `ttl`.
  - **Absent in a snapshot** means the receiver holds no sample. A delta never
    removes it, including one committed without its sample because the sample
    would not fit the line limit ("Ticks").
- **`overlaps`** — the [file overlaps](#file-overlaps) of each project: which
  running tasks declared files that another running task declared too.

<!-- schema:object overlaps.project -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `generated` | seconds | yes | Wall clock of the scan the entry comes from. Once that is 30 s ago by the receiver's own clock, or lies in its future, every task of the entry is unknown. |
| `tasks` | map task id → task overlap | yes | Every task whose state is known. A task that is not listed is unknown. |

<!-- schema:object overlaps.task -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `level` | string | yes | `clear`, `low`, `medium` or `high`. Open string: a receiver treats a value it does not know as unknown. |
| `peer` | task id | no | The task that shares the most files. Absent for `clear`. |
| `more` | integer | no | How many other tasks share a file. Absent for `clear`. |

## File overlaps

The `overlap` [shared job](#shared-jobs) compares the files that running tasks
declared (`file_claims.md`). It is advisory: `clear` never means "safe to edit".
`lib/claims_overlap.py` is the only code that turns a scan into levels, and its
module docstring states the rules.

- **Demand.** The server scans only while a subscriber that sent
  `overlaps: true` is connected. When the last one leaves, no further process is
  started, not even for a scan that was just being prepared. A scan process that
  already runs may finish, and its result expires by its own date.
- **Which projects.** The projects of the live agent windows of the adopted
  generation that name a task. Parked and frozen agents do not count. Projects
  that share a checkout share a scan.
- **Rhythm.** A checkout is scanned again when its result is 15 s old. At most two
  scans run at once, on their own threads. A tick copies whatever is finished,
  never waits for a scan, and no scan holds the producer lock.
- **Long task ids.** The wire carries ids of up to 64 characters. A task whose own
  id or whose `peer` is longer is left out of `tasks`, and such a peer is left out
  of an `overlap_detail` answer. The other tasks are not affected.
- **Slow ticks.** With a tick interval above 5 s, a finished scan is sent within
  about a second as a generation of its own. It is the last adopted generation
  with `overlaps` replaced, so its delta holds nothing else. It is not a full
  tick and does not postpone the next one.

**What replaces what.** A delta cannot remove a member, so every cleared state is
a value of its own:

| On the wire | Meaning |
|---|---|
| Delta without `overlaps` | Unchanged. The held entries stay and expire by their own dates. |
| `overlaps` present | Replaces the whole map. A project or task not in it is unknown from now on. |
| A project with empty `tasks` | Its newest scan proved nothing, for example because it was degraded. |
| `overlaps: {}` | No result for any project. |
| Snapshot without `overlaps` | No results. Older ones are dropped. |

A server that runs the job therefore always sends the member, empty if need be.
If a generation does not fit the line limit, `options` is dropped first and then
the map becomes `{}`, never absent, so that no old `clear` stays on a screen. The
next generation that fits carries the full map again.

## Requests

Every request may carry an `id`. Each is answered with a `result` (or, for
`set_content`, a `snapshot`) or with an `error`.

<!-- schema:message set_content -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `id` | id | no | Echoed by the reply snapshot. |
| `content` | selection | yes | The new selection. Answered with a snapshot under it. |

<!-- schema:message set_pins -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `id` | id | no | Echoed by the result. |
| `pins` | pins | yes | This client's capture pins, replacing the previous ones. |

<!-- schema:message refresh -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `id` | id | no | Echoed by the result. |
| `panes` | array of pane ids | no | Panes to capture and commit now (the monitor's fast preview path). |
| `shadows` | array of pane ids | no | Followed pane ids whose shadow to refresh now. |

With neither member, a full tick runs now (the keypress refresh sites). With
them, single-pane classified captures and commits run. Either way the effects are
broadcast as a delta to every subscriber — there is one idle clock — and the
request is then answered with `result{request:"refresh", gen}`.

<!-- schema:message set_compare_mode -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `id` | id | no | Echoed by the result. |
| `pane` | pane id | yes | The pane. |
| `mode` | enum or null | yes | `stripped`, `raw`, or `null` to follow the default again. |

<!-- schema:message cycle_compare_mode -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `id` | id | no | Echoed by the result. |
| `pane` | pane id | yes | The pane. |

The compare-mode override is **shared**: the change is visible to every client,
in the pane record of the next delta.

<!-- schema:message capture -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `id` | id | no | Echoed by the result. |
| `pane` | pane id | yes | The pane to read. |
| `lines` | integer | yes | How many lines, `1 … 10000`. |

`capture` is a raw-ANSI **one-off read**: it does not touch the idle clock and
commits nothing.

<!-- schema:message overlap_detail -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `id` | id | no | Echoed by the result. |
| `root` | string | yes | The project root, as in `sessions`. |
| `task` | task id | yes | The task. |

`overlap_detail` returns everything the newest scan says about one task. It is
answered from memory and starts no scan. `root` only selects a result the server
already holds; it is never opened as a path. A root without a result gets
`error{code:"not_found"}`, and a server that computes no overlaps answers
`unavailable`.

### Results and errors

<!-- schema:message result -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `ts` | seconds | yes | Server wall clock. |
| `id` | id | no | The request's `id`. |
| `request` | string | yes | The request type this answers. |

Members per request, beyond those three:

<!-- schema:result set_pins -->
No further members.

<!-- schema:result refresh -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `gen` | integer | yes | The generation that carries the refresh's effects. |

<!-- schema:result set_compare_mode -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `mode` | enum | yes | The pane's effective compare mode now. |
| `following_default` | bool | yes | Whether it follows the default (no override). |

<!-- schema:result cycle_compare_mode -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `mode` | enum | yes | The pane's effective compare mode now. |
| `following_default` | bool | yes | Whether it follows the default (no override). |

<!-- schema:result capture -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `pane` | pane id | yes | The pane read. |
| `content` | string | yes | Its last `lines` lines, raw ANSI. |

<!-- schema:result overlap_detail -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `root` | string | yes | The request's `root`. A client drops an answer to another question. |
| `task` | task id | yes | The request's `task`. |
| `generated` | seconds | yes | Wall clock of the scan. It expires like an entry of `overlaps`. |
| `verdict` | string | yes | `overlap`, `clear` or `unknown`. |
| `reason` | string | yes | The scan's reason. `not_listed` when the scan does not list the task, `scan_<state>:…` when it proved nothing. |
| `phase` | string | yes | The task's workflow phase; empty when unknown. |
| `peers` | array of overlap peers | yes | One entry per peer and pair state, `approved` first. |

<!-- schema:object overlap_detail.peer -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `task` | task id | yes | The other task. |
| `state` | string | yes | `approved` pairs count toward the level. `proposed` ones appear only here. |
| `phase` | string | yes | The other task's workflow phase; empty when unknown. |
| `paths` | array of strings | yes | The shared paths, at most 200. A directory ends in `/`. A path over 4096 characters is left out. |
| `total` | integer | yes | How many paths are shared, all counted. |

<!-- schema:message error -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `ts` | seconds | yes | Server wall clock. |
| `id` | id | no | The failing request's `id`, when it had one. |
| `code` | string | yes | Error code (open string; below). |
| `message` | string | yes | Human-readable detail. |
| `request` | string | no | The failing request's type. |
| `server_proto` | integer | no | Sent with `proto_mismatch`. |
| `server_version` | string | no | Sent with `version_mismatch`. |

Error codes this version defines:

<!-- schema:list error-codes -->
- `bad_message`
- `too_long`
- `unknown_type`
- `proto_mismatch`
- `version_mismatch`
- `not_subscribed`
- `not_found`
- `unavailable`
- `internal`

`too_long`, `proto_mismatch` and `version_mismatch` close the connection; so
does any error before the handshake completes. The others keep it.

## Client-side settings

Four per-client settings were taken out of the producer (t2034_2). Each one has
a rule, and each rule has a consequence for this protocol.

| Setting | Rule | Protocol consequence |
|---|---|---|
| Own pane | The producer excludes nothing and never reads `$TMUX_PANE`. Each client drops its own pane with `client_view_snapshots(own_pane=…)`. | Never reaches the server. `hello.client.pane` is informational only. |
| Multi-session (`M`) | The producer always scans every aitasks session. `M` is client view state. | No session filter in `subscribe`; the client filters with `client_view_snapshots(home_session=…, multi_session=…)`. |
| Parked agents | *Which* agents are parked is global. *What* is still captured depends on every subscriber's capture **pins**: a minimonitor pins the agent it follows, and pins everything while its identity is unconfirmed. | Clients send pins (`subscribe.pins`, `set_pins`), never a skip set. The server computes the skip set itself: `parked_capture_skip(global parked set, [every subscriber's pins])`. The global set is in the stream as `parked`. |
| Compare-mode override | One shared per-pane setting owned by the producer, so there is one idle clock. | `set_compare_mode` / `cycle_compare_mode` act for everyone. Overrides are reaped by producer discovery only. |

- **Parked placeholders are substituted client-side.** A parked agent pinned by
  *another* subscriber arrives as a live record. Each client turns a live record
  of a parked agent it does not pin into the parked placeholder with
  `client_view_snapshots(parked_pairs=<parked>, pins=<own pins>)`. Frozen takes
  precedence over parked.
- **Single-pane routes project too.** Every write of a record into a client's
  view goes through the same projection as the bulk path — including the
  monitor's fast preview route (`_project_snapshots`), whose `refresh` result is
  live whenever another subscriber pins that agent.
- **The minimonitor's list filter is not a protocol setting.** Its shift+arrow
  filter (`active`, a phase, `inactive`) is client view state applied by the
  client, like `M`, and is shared between minimonitors through the tmux server
  option `@aitask_minimonitor_filter` (see `tmux_gateway.md`), never through the
  status server — so it works the same in in-process fallback mode. Adopting a
  peer's change re-renders with a read-only refresh (`scan=False`), so it never
  asks the server for a scan; in in-process mode that refresh still captures
  every pane (follow-up t2421). The minimonitor's key-hint band mode (`x`) is
  client view state of the same kind, shared through the server option
  `@aitask_minimonitor_key_hints`; adopting a peer's mode only re-lays out the
  band. It starts no data refresh, so it neither asks for a scan nor captures a
  pane. The stream's `options` sample only tells a subscribed minimonitor
  *when* to read these options; the values still come from its own reads.
- **Behaviour change of a shared compare mode.** `d` in one client, or applink's
  `cycle_compare_mode`, changes that pane's idle verdict for every client.
- **applink's own pane.** applink never marks its own pane, so on every
  cache-backed route it treats it as the cache miss it used to be: roster and
  explicit subscribe drop it, push and history skip it, `restart_task` answers
  `not_found`, `focus` answers `ok:false`, and kill takes the cache-miss route
  that still sweeps bound helpers. The key verbs are unaffected.

## Timing fields and parity comparisons

`ts`, `idle_seconds` and `last_change` are **timing fields**. They depend on
when a stream was produced, so parity comparisons — a Go server's stream against
the Python server's, or the Go monitor's goldens against the Textual twin's —
ignore them or compare them only for order. Everything else in a record is
expected to match exactly.

## Recording format

A recording is a `.jsonl` file. Line 1 is a header, a message type that exists
only in files:

<!-- schema:message recording -->
| Member | Type | Required | Meaning |
|---|---|---|---|
| `rev` | integer | yes | Recording format revision (`1`). |
| `proto` | integer | yes | Protocol major version of the stream. |
| `version` | string | yes | Framework `VERSION` of the server that produced it. |
| `source` | string | yes | Where it came from: `connect:<socket>`, `scenario:<name>`, … |
| `created` | seconds | yes | When it was recorded. |
| `note` | string | no | Free text. |

After the header comes the stream exactly as a subscriber received it: the
`welcome`, the `snapshot`, then the `delta` messages with contiguous `gen`. Every
line is a valid protocol message, so a conformance test in any language only has
to decode each line and apply it.

**A recording always carries full content.** It is recorded with
`content:"all"` and `include_shadows:true`, and every full record in it — the
snapshot's records and each first appearance of a pane or shadow in a delta —
carries `content`. That is what lets a replay subscriber select any pane later
and get its real terminal text. There is no restricted-selection recording: the
recorder has no content option, and both the recorder and `check` reject a full
record without `content`. Selection is purely a replay-subscriber concern.

## Recorder and replayer

`status_recording.py` is a module with a CLI (framework Python; stdlib only
beyond the codec):

```bash
python3 .aitask-scripts/monitor/status_recording.py check FILE
python3 .aitask-scripts/monitor/status_recording.py replay FILE --socket SOCK [--speed X] [--exit-at-end]
python3 .aitask-scripts/monitor/status_recording.py record --connect SOCK --out FILE [--duration S] [--max-deltas N]
```

**`check`** validates a recording: the order, every line, the version gates
below, the stream applied with contiguous `gen`, and the full-content rule. It
exits 0 and prints a summary, or exits 1 naming the first bad line.

**Version gates.** A recording is refused when its header's `rev` is not a
revision this codec reads, its `proto` is not one this codec speaks, or its
header does not describe its welcome (the welcome's `proto` and `version` must
equal the header's). The recorded *framework* version itself may be anything —
replaying an old recording is what a fixture is for.

**`record`** connects to a server, sends `hello` and
`subscribe{content:"all", include_shadows:true}`, and writes the header, the
`welcome`, the `snapshot` and every delta verbatim to `<out>.partial`.

- It holds the server to the handshake: a `welcome` whose `proto` is not the
  recorder's, or whose `version` is not the version the recorder sent, stops
  it. A live server answers for its own version, so only the right server
  passes; a replayer echoes the client's version, so a replayed recording of any
  framework version still records (its recorded version travels in
  `welcome.replay`).
- It stops on `--duration`, on `--max-deltas` (deltas counted **after** the
  snapshot, so a count stop can never fall before it), on EOF, or on
  cancellation.
- **Every stop path passes through one completion guard.** `<out>.partial` is
  promoted to `<out>` only if a `welcome` and then an initial `snapshot` were
  received and every delta applied cleanly. Otherwise the partial file is
  deleted, nothing is published, and the recorder reports
  `no usable recording captured: <reason>`; the CLI exits non-zero.
- A malformed line, a framing error, a stream gap, a full record without
  `content`, or any unexpected error stops it the same way — nothing is
  published after malformed input, whatever was captured before it. A
  server-initiated second snapshot ends the recording cleanly at that point.

**`replay`** serves a recording on a Unix socket (it refuses to replace an
existing path). It validates the **whole** recording before serving it — the
same checks as `check`, stream included, also for a `Recording` object handed to
`ReplayServer` directly — so a gap or a stale delta is refused at start-up, not
discovered by a waiting client. Should playback still fail, the connection gets
`error{code:"internal"}` and is closed.

- Each connection gets its own playback. The first `subscribe` sends the recorded
  snapshot (projected for that subscriber) and starts the deltas, paced by their
  `ts` differences divided by `--speed` (`0` = no waiting). The speed must be a
  finite number ≥ 0; anything else is refused at start-up, before the socket
  is opened.
- A repeated `subscribe` and every `set_content` answer with a snapshot of that
  connection's **current** reconstructed state and never restart playback (see
  [Initial and repeated subscription](#initial-and-repeated-subscription)).
- Replay is read-only: `refresh` and `set_pins` answer `result` and change
  nothing; `set_compare_mode` / `cycle_compare_mode` answer
  `error{code:"unavailable"}`; `capture` answers from the content of the
  reconstructed record whose `pane.pane_id` is the requested pane — an ordinary
  pane or a shadow (shadows are keyed by the followed pane, so they are matched
  on their own id).
- At the end of the recording the connection stays open, like a quiet server,
  unless `--exit-at-end` is given.

The tests record a replayed stream and require the result to equal the source.
They also record the status server's own stream, both in-process and against a
live tmux server, and require `check` to accept it.

## Fixtures

| Fixture | What it is |
|---|---|
| `tests/fixtures/monitor_status/basic.jsonl` | Synthetic: header, welcome, snapshot at gen 1, deltas to gen 6. |

**The committed fixture is synthetic.** It is generated by
`tests/lib/monitor_status_scenarios.py` (`basic_frames()`) from hand-built
`PaneSnapshot` frames, through the same `StreamEncoder` a server uses. It is
deterministic — a fixed clock (2026-01-01T00:00:00Z, 3 s ticks) and the fixed
version string `synthetic`, so a release bump never changes it — and
`tests/test_monitor_status_recording.py` regenerates it and requires the result
to be byte-identical to the committed file. Regenerate it only when the scenario
or the wire format changes on purpose:

```bash
python3 tests/lib/monitor_status_scenarios.py --write
```

Coverage of `basic.jsonl`:

| State | Where |
|---|---|
| Two sessions | `aitasks`, `aitasks_go` |
| Active pane | `%1` — new content and `history_size` every generation |
| Idle pane crossing the threshold, with a raw compare-mode override | `%2` |
| Awaiting input, four kinds | `%3` plan approval, `%4` a question (cleared mid-stream), `%5` a permission (`codex`, scoped), `%6` a question with `scoped=false` |
| Completed | `%7` from the start; `%4` from gen 5 |
| Shadow bound to a pane | `%12` → `%1`, appearing at gen 2 |
| Shadow verdict | `%12` — `shadow_concerns` is `null`, then `none` at gen 3, two concerns from gen 4, stale from gen 5 |
| Auto-recheck loop state | `%12` — `shadow_loop` is `null`, `""` at gen 3, `waiting` at gen 4, `fired` from gen 5 |
| TUI and OTHER panes | `%10`, `%11` |
| Parked placeholder and the global parked set | `%8` |
| Frozen stand-in | `%9` — its `frozen_sitrep` is `""`, then `triage_open` from gen 3 and `triaged` from gen 5 |
| Removal and appearance | `%7` removed at gen 5; `%13` appears at gen 4 |
| Control-state change | `reconnecting` at gen 3 |
| Discovery changes, a helper pane | `%12` and the companion `%14` in `agent-pick-101`'s window |
| `options` sample every generation | the filter value changes at gen 3; the key-hint key is omitted (a failed read) at gen 5 |
| File overlaps | none at gen 1; `101` and `103` share one file from gen 2 and four at gen 6; `102` is clear at gen 2 and unlisted from gen 4; the second project's first scan proves nothing (gen 4) |

Pane content is prose-shaped, SGR-coloured text that names the state it stands
for. **It reproduces no dialog's line geometry.** A fixture that did would be
that dialog as far as captured text is concerned, and a pane displaying the file
would be flagged as awaiting input (see "A verbatim reproduction is
indistinguishable" in `monitor_idle_and_prompt_detection.md`). The recording
tests enforce it: every content string of every reconstructed state, and every
raw line of the file, is classified against every prompt pattern and must match
none, with a captured dialog as the negative control.

## Lifecycle and socket path

The Python server is `.aitask-scripts/monitor/status_server.py`:

```bash
python3 .aitask-scripts/monitor/status_server.py ensure [--version V] [--session S] [--grace G] [--deadline D]
python3 .aitask-scripts/monitor/status_server.py serve --socket SOCK [--lock-fd N] [--version V] [--tmux-socket-path P] [--session S] [--project-root R] [--grace G] [--interval I]
python3 .aitask-scripts/monitor/status_server.py path [--version V]
python3 .aitask-scripts/monitor/status_server.py restart [--version V] [--session S] [--deadline D] [--wait W]
python3 .aitask-scripts/monitor/status_server.py status
python3 .aitask-scripts/monitor/status_restart.py retire --all-keys --all-versions --owner-path P [--runtime-dir D] [--wait W]
```

`restart` and `status` are what `ait monitor --restart-server` and
`ait monitor --server-status` run; `status_restart.py retire` is the
`ait upgrade` hook's entry point. All three are described in
[Restart](#restart).

A client calls `ensure_server()`, or the `ensure` CLI. A client that gets
`UNAVAILABLE` falls back to its own in-process `TmuxMonitor`.

### Socket path

- **Directory.** `$XDG_RUNTIME_DIR/aitasks/` when `XDG_RUNTIME_DIR` names an
  existing directory, else `~/.aitask/run/`. It is created with mode 0700 and
  re-checked with `lstat`: it must be a real directory owned by the user, with no
  group or other bits. A directory the user owns with loose bits is tightened to
  0700. Anything else is refused (`unsafe_runtime_dir`). The directory is always
  absolute: a relative `XDG_RUNTIME_DIR` or `HOME` is anchored to the caller's
  working directory before any file name is derived, because the spawned server
  runs in the project root and must bind the path the caller probed and locked.
  Anchoring only prefixes the working directory. It never collapses `..`, so
  after a symlink `link/..` still names the directory that was checked to exist.
- **Key.** The answering tmux server is asked for its own socket path
  (`list-sessions -F '#{socket_path}'`, through the gateway). Every way of naming
  a server therefore converges on one key: `-L`, `AITASKS_TMUX_SOCKET`,
  `TMUX_TMPDIR`, ambient `$TMUX`. The key is the first 16 hex digits of that
  path's SHA-256. When no tmux server answers, `ensure` reports
  `no_tmux_server`: there is nothing to monitor.
- **Version.** `VERSION` is used verbatim when it matches
  `[A-Za-z0-9._+-]{1,64}`. Otherwise it is `v` followed by 12 hex digits of its
  SHA-256.
- **Files.** In the directory:
  - `monitor-<key>-<version>.sock` — the socket, mode 0600;
  - `monitor-<key>-<version>.lock` — the lock;
  - `monitor-<key>-<version>.log` — the server's stderr, truncated at each
    start.

  A socket path longer than 103 bytes, the macOS `sun_path` limit, is refused
  (`socket_path_too_long`).

### The lock means "a server is alive"

An exclusive `flock` on the `.lock` file is held for the server's whole life.
`ensure` takes it first, then spawns the server with that lock file descriptor
inherited. The child shares the open file description, so the lock stays held
after `ensure` closes its own descriptor. Process exit releases it. Nothing ever
calls `LOCK_UN`: on a shared description that would release the server's lock
too.

So whoever holds the lock knows no server is alive. A leftover `.sock` is then
stale and is removed, but only after `lstat` shows it is a socket the user owns
(`unsafe_socket_path` otherwise). Double start is impossible. A hung but alive
server keeps its lock and is never replaced, and clients fall back in-process.
`serve` started by hand without `--lock-fd` takes the lock itself. It exits with
status 3 (`ALREADY_RUNNING`) when another server holds the lock or already
answers.

### `ensure`

`ensure_server()` is synchronous, for a client's worker thread. It returns one of
three states:

| State | Meaning |
|---|---|
| `RUNNING:<sock>\|<pid>` | A server answered a `hello` probe with this version. |
| `STARTED:<sock>\|<pid>` | This call started it. |
| `UNAVAILABLE:<reason>` | Fall back in-process. Reasons: `no_tmux_server`, `unsafe_runtime_dir`, `socket_path_too_long`, `lock_failed:<e>` (opening the lock file, or a `flock` error other than contention), `lock_timeout`, `unsafe_socket_path`, `spawn_failed:<e>`, `server_failed:<last log line>`, `start_timeout`. |

The CLI prints exactly one of those lines and exits 0 or 1.

The steps:

1. Probe. A probe sends `hello` with `client.kind:"probe"` and never subscribes,
   so it never counts as a subscriber.
2. Take the lock non-blocking, retried for up to `--deadline` (default 10 s).
   Each retry probes again, because another caller may be starting the server.
3. With the lock held, remove a stale socket.
4. Spawn `serve` detached: `start_new_session`, so there is no controlling
   terminal, and stdio goes to the log. Its working directory is the project
   root, which is passed as `--project-root` too. A relative root is therefore
   anchored to the caller's working directory first, the same way as the runtime
   directory.
5. Poll the probe every 50 ms until the server's `welcome` arrives. The server
   binds its socket before it starts the tmux control client, so readiness does
   not wait for the control channel.

A server still starting at the deadline is left running. If it comes up and
nobody subscribes, its idle grace ends it.

`serve` refuses to start when the tmux server it would talk to has a different
socket path from the one it was keyed under (`--tmux-socket-path`, exit 4).

### Ticks

- **Producer.** The server builds one `TmuxMonitor` with default config. Each
  tick publishes every session's project `tmux.monitor` config to it with
  `set_session_configs`, via `load_monitor_config` through the session→project
  map. Prefixes, TUI names, capture lines, idle threshold and compare default are
  therefore per session.
- **When ticks run.** Only while at least one connection is subscribed. With no
  subscriber the producer does not scan.
- **Interval.** Each mapped project contributes its `tmux.monitor.refresh_seconds`.
  The value counts when it is a finite number above 0; a missing or invalid value
  counts as 3, as in `ait monitor`. The interval is the minimum over the mapped
  projects, clamped to [1, 60] seconds, and 3 when nothing is mapped.
- **Full scans keep their cadence.** The schedule counts from the last **full**
  tick. A partial `refresh` commits a generation but discovers nothing, so a
  client refreshing one pane fast never postpones discovery of the rest.
- **Fresh snapshots.** A `subscribe`, first or resync, that arrives when the last
  full tick is older than one interval runs a tick first. The reply therefore
  describes the current state, not the state before an idle period. That tick's
  delta reaches an already subscribed connection under its **old** selection;
  the new selection applies from the reply snapshot on.
- **Serialization.** One producer lock serializes ticks, `refresh`,
  `set_compare_mode` / `cycle_compare_mode`, `set_pins`, and control-client
  restarts. A compare-mode change therefore lands strictly between two captures
  and never between a capture and its commit, so a compare-mode `result` can wait
  up to one tick. `capture` neither reserves a generation nor changes a capture
  input, so it does not take the lock.
- **Skip set.** The skip set, `parked_capture_skip` of the global parked set and
  every subscribed connection's pins, is republished before **every** capture:
  each tick and each partial `refresh`. It is also republished whenever pins
  change, including when a connection closes. A pin therefore takes effect on the
  next capture.
- **Shared-option reads.** After a full tick's capture is committed to the
  producer and before its generation is encoded, the server reads each shared
  server option (`options`, above) with `show-options -sqv`. Each read is its
  own subprocess, never the control connection, so a stalled read can neither
  hold up nor tear down a capture queued there. The reads run concurrently, and
  the server waits at most 0.5 s for them in all, counted from before they
  launch: a read still running then is cancelled and its key left out, and its
  child is killed and reaped in the background (a server close waits for that
  cleanup). The gateway's own timeout cannot give this bound, since it starts
  only once the child is running and then waits for the reap. A failed or
  refused read leaves its key out too. The sample is published only with an
  adopted generation: if the generation fails to encode, the published sample
  stays the previous one, and so does the encoder. A failed tick therefore
  publishes no new sample.
- **The sample never costs a generation.** When a generation fits the line
  limit only without its `options` sample, it is committed without it: the
  delta has no `options`, and the published sample is cleared, so snapshots
  omit it. A receiver holding an earlier sample stops trusting it once its
  `ttl` runs out and reads the options itself again.
- **A failed tick** is logged and commits nothing, and `gen` does not advance.
  A generation that would not encode is a failed tick too. The next generation
  is built on a copy of the encoder and adopted only once both its delta and its
  largest legal snapshot reply encode within the server line limit. The largest
  reply is full content and shadows with a `MAX_ID_CHARS`-character id, since a
  subscribe or resync reply carries the request's id, and an `options` sample
  carrying the widest `age` a reply re-aged at send time may hold. So no subscriber ever
  misses a generation, and every later subscribe can be answered.
  The next attempt waits one interval, so a persistent failure is retried at the
  tick cadence rather than in a loop. The server keeps running.
- **Oversized values.** A `refresh_seconds` integer of any size is compared as an
  integer, and capped at the 60 s clamp before conversion.

### Shadow verdict and loop state

Both are derived by the producer, so every client shows the same thing for one
shadow. The rules are in `shadow_agent.md` ("The list-row concern cell" and
"Published loop state").

- **One parse per capture.** Each shadow capture is parsed once per tick,
  however many clients are subscribed. When only the agent changed, the verdict
  is judged again from the retained reading, without a capture or a parse.
- **Per-project tolerance.** `stale` allows for the change-detection lag of the
  project's own `refresh_seconds`, published in its session config. The tick
  interval, the minimum over all projects, does not tighten it.
- **Only the newest shadow speaks.** When an agent has two shadows and the newest
  one's capture failed, the older one's record is served with both members
  `null`.
- **Always present on a shadow record, never on an agent record.** "Not known" is
  `null` and "no loop" is `""`, because a patch cannot remove a member.

### Frozen-agent badges

The producer derives each frozen agent's sitrep badge once for all clients and
sends its state in `frozen_sitrep`. What the states mean, and the safety rules,
are in `sitrep.md` ("Frozen-agent badge").

- **Off the tick.** A commit stamps the last finished verdicts and starts a
  background pass over the frozen records it saw (`lib/frozen_sitrep_pass.py`).
  It never waits for one and the producer lock is never held for one, so a
  verdict arrives in a later generation. One pass runs at a time; commits during
  it queue one more.
- **Bound to the stand-in.** A verdict is stamped only on the pane it was
  derived for: the same record id, pane id and stand-in pid. A re-frozen agent
  therefore reads `""` until a pass has seen the new stand-in.
- **No verdict survives a pause.** With no subscriber nothing is scanned or
  derived, so an old verdict could be wrong by the time somebody looks. When the
  last subscriber leaves, the server drops its verdicts, and a tick or pass still
  in flight can add none. Before it answers the first `subscribe` after that, it
  clears any verdict left in the last generation, as a generation of its own
  (`gen + 1`): a later delta omits unchanged values, so the reply must equal the
  state the next delta is computed from. This holds whether that `subscribe` ran
  a fresh tick, was within one interval, or had its tick fail. If the clearing
  fails, the reply is `error{code:"internal"}`, the connection is not subscribed,
  its content selection is unchanged and its pins do not count.
- **Same stores, or no badge.** The server reads the stores of the environment
  that started it. A client shows its badges only when `welcome.server.jobs`
  lists `maintenance` with the client's own identity ([Shared
  jobs](#shared-jobs)); otherwise a "drop ok" could come from another session
  store. That identity also covers the marks file and the frozen directory, so a
  client that differs only there loses a valid badge. That is the safe direction.
  A server that lists no such job shows no badges. The Python client applies the
  rule where it builds snapshots, and logs once per connection when it hides them.
- **Fallback and replay.** In `fallback` the local instance derives its own
  badges; it is paused while the client is subscribed. A replay shows what was
  recorded.
- **One derivation per server.** Two framework versions on one tmux server run
  two status servers, and each derives the badges once.

### Connections

- A connection that has not completed `hello` within 10 s gets
  `error{code:"bad_message"}` and is closed.
- `set_pins` before `subscribe` is stored. Pins count only once the connection
  subscribes.
- Each connection has one outbound queue, bounded at 128 messages. A subscriber
  that falls further behind is disconnected, and it reconnects and resyncs.

### Exit

A watchdog checks every 0.5 s. The server exits:

- **Idle.** No subscriber for the grace period: `--grace`, default 30 s, counted
  from start and from each time the last subscriber leaves.
- **Socket replaced.** The socket path no longer has the inode it bound, because
  someone removed or replaced it, so the server no longer owns the address. It
  exits without touching the new file.
- **`%exit`.** The control client saw `%exit`. tmux sends that both when the
  server goes away and when only the attached session is destroyed. Under
  `detach-on-destroy off`, destroying the attached session moves the client onto
  another session instead; the control client treats that `%session-changed` to
  a different session id the same way, so it never serves another session's
  panes. Either way the server probes the tmux server:
  - Gone, or answering with a different socket path → the server exits.
  - Still there → it was a session detach. The server restarts the control client
    on a live aitasks session, picked from a fresh session query (the last tick's
    mapping still lists the session that went away); with none, it stays on the
    subprocess fallback.
- **Signal.** SIGTERM or SIGINT. This is the exit [Restart](#restart) relies on:
  `ait monitor --restart-server` and the `ait upgrade` hook stop a server with
  SIGTERM.

On exit it first cancels the `overlap` job, so that a scan still running is being
stopped during the rest of the shutdown. It then closes every connection and the
control client, waits at most 2 s for that job, and removes the socket only if it
still has the inode the server bound. A scan or a checkout lookup that ignores
SIGTERM is killed after 1 s, so it cannot use up the 5 s that a restart allows.

## Restart

A server keeps running the code it started with, and it is keyed on the tmux
server and `VERSION` only. A code change that leaves `VERSION` alone — any commit
in a development checkout — therefore never retires it, and it outlives every
change while one subscriber stays connected. Restarting it is an explicit act.

### The procedure

`.aitask-scripts/monitor/status_restart.py` stops the server of one socket. It
is stdlib-only (with `status_paths.py`), so it runs before the framework venv
can import `status_server.py`. Every outcome rests on evidence about the
server's **process**: socket silence and the lock are never used, because a
reconnecting client can take the lock for a fresh server while the procedure
runs.

1. **Find the process.** `ps -ww -eo pid=,args=` (`-ww`: args never truncated,
   on procps and BSD ps alike) lists the candidates. This process itself is
   excluded. The server is the one process whose argv holds `serve --socket
   <arg>`, adjacent, where `<arg>` names `<sock>`.

   The exact argv and working directory are read from the process itself.
   On Linux they come from `/proc/<pid>/cmdline` and `/proc/<pid>/cwd`. On
   macOS they come from `sysctl(KERN_PROCARGS2)` and the `cwd` line of
   `lsof -a -p <pid> -d cwd -Fn`. Both argv sources separate arguments with
   NUL, so a space in a path is never a boundary. With that argv, `<arg>` names
   `<sock>` when it is `<sock>` exactly or reaches the same file: both paths
   `stat` to one device and inode, so the socket must exist and every directory
   on the way must be one the kernel can walk. A relative `<arg>` comes from a
   server started with a relative runtime directory. It is resolved against
   the process's working directory, and matches nothing when that cannot be
   read.

   Where the exact argv cannot be read (no backend on the platform, or not
   permitted), only the exact spelling `serve --socket <sock>` in `ps`'s joined
   args matches. An alternate spelling is never guessed from joined args, so a
   server started with a relative runtime directory is not verified there.

   The outcomes:
   - None, and nothing accepts on the socket → `STALE:<sock>`. Not a failure:
     `ensure` removes a stale socket under the lock.
   - None, but something accepts → `RETIRE_FAILED:<sock>|unverified`. Nothing
     is signalled.
   - More than one → `RETIRE_FAILED:<sock>|ambiguous_pids:<p1>,<p2>`. Nothing is
     signalled.
2. **Owner filter** (`--owner-path P`, the upgrade hook only). The token right
   before `serve` must be exactly `P`, after `realpath`, or the target prints
   `SKIPPED:<sock>|other_owner`. With an owner, an unverified socket prints
   `SKIPPED:<sock>|unverified` instead of failing.
3. **Re-read that pid's evidence**, of the same kind that identified it (its
   exact argv and working directory, else `ps -ww -o args= -p <pid>`), then
   send SIGTERM. Exact argv that can no longer be read, or a relative socket
   argument whose working directory can no longer be read, stops here with
   `RETIRE_FAILED:<sock>|evidence_unavailable`, and nothing is signalled.
4. **Wait** (5 s by default) until the pid is gone: no such process, or one
   that no longer matches. A zombie has no argv (`[name] <defunct>` in `ps`),
   and a recycled pid runs something else, so both count as gone. Evidence that
   cannot be read never does. When the argv cannot be read, only `ps` args
   without `serve --socket` count as gone. A relative socket argument whose
   working directory cannot be read stays unknown. Evidence identical to the
   one verified in step 3 is that process still alive. This holds even after a
   graceful server has unlinked its socket, when there is no file left to
   compare.
5. **Report** `RETIRED:<sock>|pid=<p>`, or
   `RETIRE_FAILED:<sock>|pid=<p>|still_running`. There is no SIGKILL: a server
   that ignores SIGTERM is reported, and is ended by hand.

On SIGTERM the server takes its ordinary exit (see [Exit](#exit)). Every client
then takes the loss path of [Modes](#modes): fallback, then a reconnect whose
first delay is 0. Its `ensure` starts a fresh server from the files on disk.
That includes a client started before the change, because the server script
it spawns is a path, not code in memory.

### Entry points

| Entry point | Targets | Then |
|---|---|---|
| `ait monitor --restart-server [--version V]` (`status_server.py restart`) | Only the **current** tmux server's socket for V (default: the installed `VERSION`). The runtime directory is shared by every tmux server; theirs are never touched. | V = the installed `VERSION`: `ensure_server(version=V)` in-process, then a probe of the replacement: `REPLACEMENT:<sock>\|pid=<p>\|version=<v>`. Any other V: retire only, `RETIRE_ONLY:<sock>\|version=<V>\|installed=<v>`, and no ensure — it would spawn this tree's `status_server.py` under V's key, and V's clients would accept it because the handshake compares only the version string. V's clients respawn the server from their own files on reconnect. A `RETIRE_FAILED` stops before either, because an ensure would reuse the server that did not stop. |
| `ait monitor --server-status` (`status_server.py status`) | Read-only: every socket of the current tmux server, any version. | `SERVER:<sock>\|pid=<p>\|started=<ps lstart>\|version=<slug>\|script=<argv path>`, or `NO_SERVER`. |
| `ait upgrade` (`install.sh` → `report_monitor_server_restart`) | Every socket at any tmux server and version whose verified process was started from **this project's** `status_server.py` (`--all-keys --all-versions --owner-path`, all mandatory on that CLI). | Nothing: clients respawn from the new files. Prints `MONITOR_SERVER:<line>` per server stopped or not stopped. `AIT_MONITOR_RESTART=0` opts out. |

The upgrade hook is owner-scoped for two reasons:
- install-flow tests run with a scratch `HOME` but the real `XDG_RUNTIME_DIR`;
- another project's servers still run that project's unchanged files.

`ait setup` replaces no framework code, so it has no hook.

### The contract for any server implementation

The procedure is a process contract, so it covers every implementation that
serves the socket. An implementation, the Go `ait-monitord` included, must:

| Requirement | Python server | Go `ait-monitord` |
|---|---|---|
| `serve --socket <sock>` adjacent in its argv | `<python> <tree>/.aitask-scripts/monitor/status_server.py serve --socket …` | `<binary> serve --socket …` |
| SIGTERM → the graceful exit above; process exit releases the lock | yes | required |
| The token before `serve` is its owner path | the script path (resolved) | the installed binary (`$AITASKS_HOME/engine/v<V>/ait-monitord`, or `engine/dev/`) |
| An update that replaces it runs the owner-scoped retire | `install.sh` | the engine install (`ait setup`, `ait upgrade`, `ait engine build`), with `--owner-path <binary>` |
| A [shared job](#shared-jobs) it lists in `welcome.server.jobs` is one it actually starts, with the identity the job's own `identity` verb prints | `maintenance`, through `MaintenanceDriver`, and `overlap`, through `OverlapService` | required for each job it lists: put `{"name": "maintenance", "identity": <output of maintenance_pass.py identity>}` in `welcome`, and on its own timer write the observation file from its discovery and exec `maintenance_pass.py run --tmux-key <key> --observed <file> [--no-panes] [--root <R>]… --runner server`. A server that lists no job leaves the work to its clients. The same goes for `overlap`, whose identity is `claims-1`: list it only together with the `overlaps` member and `overlap_detail` |

No protocol message is involved in the restart. The shared-job row is the only
part of this contract a client reads from the wire.

### Limits

- Two trees at the same `VERSION` with different code share whichever server
  one of them started. A restart does not choose which tree starts the next
  one.
- Nothing detects that a server's code is out of date: after a commit that
  changes producer code, run `ait monitor --restart-server`.

## Python client

`.aitask-scripts/monitor/status_client.py` holds `MonitorClient`, the stand-in an
app uses in place of its `TmuxMonitor`. It wraps the `TmuxMonitor` the app
already builds (the *local* instance) and offers the same read surface. Its
`start_control_client()` / `close_control_client()` are the client's own start and
close, so an app's existing mount and unmount calls drive it.

### Modes

| Mode | Where reads come from | The local instance |
|---|---|---|
| `server` | The subscription (`StreamState`). | Action gateway only: no scan, no control client. |
| `fallback` | Delegated to the local instance: the in-process code. | The producer, with its own control client. |
| `replay` | A recording served by a `ReplayServer` on a temporary socket. | None. Actions raise `ReplayReadOnly`. |

Who starts a [shared job](#shared-jobs) follows from the mode:
`job_runner(job, identity)` is `server` only in mode `server` with a matching
advertisement, `none` in `replay` and while connecting, `local` otherwise.

`server` and `replay` are the *subscribed* modes. While the first attempt is still
`connecting`, async reads wait for its outcome, so an app's first refresh never
reads an empty state.

- **Starting.** `ensure_server()` runs in a worker thread with a short deadline
  (3 s by default). Any failure — `UNAVAILABLE`, a refused handshake
  (`version_mismatch`, `proto_mismatch`), an error reply, a malformed line, a
  timeout — means `fallback`.
- **`AITASKS_MONITOR_SERVER=0`** keeps the client in `fallback` for good. It
  never calls `ensure`.
- **Reconnect.** In `fallback` a reconnect loop calls `ensure` again, which starts
  a new server when the old one is gone. Its delays are 0, 0.5, 1, 2, 4, 8, 16 and
  then 30 s, repeating the last. When a server answers, the client subscribes,
  returns to `server` and closes the local control client.
- **Losing the server.** EOF, a protocol violation or framing error, a failed
  resync, or a failed `set_content` all go through one loss path, in this order:
  1. Fail every pending request.
  2. Close the socket.
  3. Release the seeded pane cache (below).
  4. Switch to `fallback` and start the local control client.
  5. Start the reconnect loop.

  A replay keeps its last state and reports the disconnect instead.
- **Liveness.** After 10 s with no server message the client sends `set_pins`
  with its current pins, as an idempotent ping. With no reply within 10 s the
  connection counts as lost. This detects a hung but alive server whatever the
  tick interval is.

### Requests and replies

Every request carries an integer `id`. The reader resolves it on a `result` or
an `error`, and on a `snapshot` with that `id`, because that is how
`subscribe` and `set_content` are answered. A reply snapshot is applied before
its request resolves, so a caller returns with the state already current.

One deadline covers the whole exchange: the write lock, the write, `drain()` (which
blocks under socket backpressure) and the reply. A stuck send therefore reaches the
same failure handling as a missing reply.

A request answered by a snapshot fails the connection when it gets an `error`
instead, or misses its deadline. The server may already have switched the
connection's selection: an unencodable reply arrives as `error{internal}` on a
connection that stays open. Fallback, reconnect and a clean resubscribe are then
the only way back to a known state.

**Gap recovery.** A delta that skips a generation starts a resync. That is an
ordinary `subscribe` request with its own deadline (10 s), sent from a task
other than the reader. The reader has to stay free to read the reply.

- Deltas that arrive before the reply snapshot are dropped, because the snapshot
  supersedes them.
- An `error` reply or a missed deadline is a lost connection. Ongoing traffic and
  successful pings never extend the drop window.
- The resync task keeps resubscribing for as long as a gap is pending. A gap that
  arrives right behind the reply snapshot finds the task still running, so the
  task, not a new one, sends the next `subscribe`. Every paused state therefore
  owns a live, bounded request.

### Connection setup and the local control client

- `start()` runs its work as a task the client owns. `close()` closes every socket
  still in its handshake, then cancels that task and the reconnect loop. A
  connection attempt that ends without being adopted, cancellation by `close()`
  included, closes its own socket.
- **A local control-client start is never cancelled.**
  `TmuxMonitor.start_control_client` runs `backend.start` in a worker thread. If
  the coroutine were cancelled at that point, it would never reach the
  stale-generation `backend.stop`, and the backend the thread goes on to start
  would stay live. Entering a subscribed mode, and `close()`, call
  `close_control_client()` instead. That bumps the generation, and each in-flight
  start retires its own backend when it finishes. `close()` waits up to 15 s for
  that.
- **Cancelling a caller never cancels the startup.** The startup task belongs to
  the client. The `start()` call that creates it awaits it through
  `asyncio.shield`, and every later `start()` only waits on the ready event. So a
  cancelled caller, the first one included, only stops waiting: the attempt still
  ends in a subscribed mode or in a fallback with its reconnect. Only `close()`
  cancels the startup. A client shared between several callers that can each be
  cancelled on their own (applink: one push loop per phone) is therefore safe
  with plain `start()`. Applink still calls the synchronous `start_detached()`
  from the owner of the client's lifetime, so the first attempt is already
  running before any push loop reads.
- **A closed client never starts.** After `close()`, `start()` returns at once
  and `start_detached()` does nothing. Neither runs an attempt, so neither calls
  `ensure` nor spawns the status server. Reads reach `start()` through their
  ready wait, so a read on a client closed before it started runs no attempt
  either.

### Reads

- **`capture_all_async()` reads the current state.** It never asks the server to
  scan. `request_refresh(panes=…, shadows=…)` does that: the keypress refresh
  sites. The fast-preview pair `capture_pane_classified_async` /
  `refresh_shadow_snapshot` sends `refresh` with `panes` / `shadows` and returns
  the refreshed record.
- **File overlaps** (a client built with `overlaps=True`; no other client asks for
  them or starts a scan). The three reads work the same in every mode:
  - `project_root_of(session)` is the project a session belongs to, or `None`.
  - `overlap_for(root, task_id)` is an `Overlap(level, peer, more)`, or `None` for
    unknown. It reads memory only and checks the 30 s limit on every call, so a
    result expires even when the server hangs.
  - `await overlap_detail(root, task_id)` is `(status, detail)`. The status is `ok`,
    `recording` (a replay holds no details) or `unavailable`. A `root` or `task_id`
    that the request could not carry is `unavailable` without a server too.

  `job_runner("overlap", "claims-1")` decides where the results come from:

  | Answer | The client |
  |---|---|
  | `server` | Reads the stream. It scans, looks up and parses nothing, and does not load `file_claims`. |
  | `local` | Runs the same `OverlapService` as the server, for the projects that `overlap_for` was asked about in the last 90 s. A result is due again after a random 15 to 25 s, so that many clients do not start together. |
  | `none` | Starts nothing. A replay shows what was recorded, judged by the recording's own time. |

  A client that loses its server keeps showing the server's results until they
  expire or its own scan of that project replaces them. It waits a random 5 to
  10 s before its own first scan, because a restart is over by then. When a
  capable server takes over, the client drops its own results and whatever a scan
  of its own still delivers, and starts no further process.
- **Generations.** `capture_generation` is the client's own token. It is bumped
  by every capture call, every applied message and every mode switch. A capture
  payload whose token is no longer current commits `None`, which is the
  "superseded, skip" contract the apps already honour.
- **Projection stays with the app.** The client returns producer-equivalent,
  unprojected snapshots. `client_view_snapshots(…)` still applies. Its inputs
  are on the client: `parked_pairs()` (the stream's `parked` set while serving,
  empty otherwise) and `capture_pins` (this client's current pins).
- **One pane's idle verdict.** `status_snapshot(pane_id)` answers from the
  subscription in a subscribed mode, or `None` when the state does not hold the
  pane. In `fallback` and while connecting it is the local `capture_pane`. It
  is never a local capture while subscribed: the local instance does not scan
  there, so its idle clock has never seen the pane.
- **Compare mode.** `cycle_compare_mode_async` / `set_compare_mode_async` return
  the server's answer. The synchronous `cycle_compare_mode` / `set_compare_mode`
  send the request and return a prediction from the record, and the next delta
  carries the server's value.
- **Pins and content.** `set_capture_pins()` sends `set_pins` only when the pins
  changed, without waiting for the reply. `flush_pins()` waits, bounded by the
  request timeout, for that reply. Because the server handles one connection's
  requests in order and answers `set_pins` only after applying it, a request
  sent after `flush_pins()` returns runs under the new pins. Every
  (re)subscribe carries the current pins and selection.
  `set_parked_agents()` always goes to the local instance: the server computes
  its own skip set. `set_content()` is sent in both subscribed modes, replay
  included.

### The gateway's pane cache

The local instance's actions read its pane cache: the window collapse in
`kill_agent_pane_smart`, `switch_to_pane`, `get_running_tuis`, the
`capture_pane*` lookups. In a subscribed mode the client therefore seeds that
cache from the subscription's agent-facing panes after every applied message
(`TmuxMonitor.seed_pane_cache`). Shadows are never seeded.

**A subscribed mode never coexists with an in-flight local capture.** A fallback
capture still running when the server comes back would otherwise write its
discovery into the cache after the seed. So the client counts its in-flight local
captures, and entering a subscribed mode works like this:

1. New local captures are refused while the switch is pending. They answer as
   superseded, which the apps already skip.
2. The captures already running must drain, within 5 s. Past that deadline the
   attach is abandoned: the client stays in `fallback` and the reconnect loop
   retries.
3. The client then switches mode and seeds the cache, with no `await` between the
   two.

After the switch, the client checks again that it still owns the connection and
that the mode is unchanged. Retiring the local control client awaits, and the
server can drop during that await. In that case the attempt reports failure, so
the reconnect loop keeps retrying instead of exiting on a stale success.

The cache then holds only seeded entries. The client releases it, as
`seed_pane_cache({})`, when it leaves a subscribed mode and on close. It releases
only a cache the subscription owns. A reconnect that is lost while still in
`fallback` (for example, while waiting for local captures to drain) never seeded
the cache, so the fallback producer's discovery stays in place. That release
is required: `_clean_stale` picks stale ids from the last-content map, which a
seeded pane never entered, so it would never reap them. Until the first fallback
discovery the cache is empty, as on a cold in-process start. Cache-backed actions
then take their cache-miss route, which is the fail-safe one: a plain pane kill,
never a window collapse.

### Delegation

Names the client does not define are delegated to the local instance in
`fallback`. In `server` mode only the action gateway is delegated
(`GATEWAY_NAMES`): actions, raw-tail captures, `tmux_run` and the instance
config. Any other name raises `AttributeError`, instead of silently answering
from the empty local producer. `tests/test_monitor_client_surface.py` keeps the
list complete. It extracts every monitor attribute that monitor, minimonitor and
applink use, and requires each one to be served or allowlisted.

### Consumers: monitor and minimonitor

Both TUIs build their `TmuxMonitor` as before and wrap it with
`monitor_shared.build_monitor_client`.

- **Reads and scans.** The interval tick and the first refresh only read the
  subscription, so N clients cost one scan per server tick. A user action
  (refresh, kill, pick, a mark, `M`, `d`) also asks the server to scan. It does
  so from a coalesced `scan-refresh` worker, never on the App message pump,
  because the action's `call_later` callback runs inline on the queue that
  dispatches keys. A stalled server therefore never holds input. The monitor's
  one-column fast refresh (typing into the preview or shadow, re-attaching a
  scrolled column, `t`, Enter's delayed refresh) sends `refresh{panes|shadows}`,
  and it too runs in a worker, coalesced per column, keeping its pinned-pane,
  generation and focus-identity guards. That route is chosen for any client
  whatever its current mode. A decision made at scheduling time would go stale:
  a client in `fallback` can reconnect before a queued callback runs.
- **Order inside a scan round.** A scan round is one ordinary guarded refresh:
  1. resolve marks and, in the minimonitor, this tick's own-window identity;
  2. publish the skip set and the pins;
  3. `flush_pins()`;
  4. `request_refresh()`;
  5. read.

  So the scan runs under this tick's pins. A followed agent that is parked is
  captured live, and an unconfirmed identity scans under `CAPTURE_PIN_ALL`.
- **Pins** are published every tick, alongside the local skip set.
- **`d`** uses `cycle_compare_mode_async` in a worker and reports the server's
  answer.
- **Shared options (minimonitor).** A subscribed minimonitor reads its shared
  filter and key-hint mode only when the stream's `options` sample is unknown
  or differs from the value it shows. A steady tick therefore forks no
  `show-options`. The check runs on every client tick and, through an update
  listener, as soon as a delta carrying `options` is applied; the listener
  never reads when no fresh sample vouches. A peer's change is adopted within
  one server period plus one tmux read. The period is the interval plus the
  tick's own duration, since the next full tick is scheduled one interval after
  the previous one completed. When ticks stop publishing a sample (failed ticks, or
  a sample dropped because it would not fit the line limit), the change is
  adopted at the latest one client tick after the held sample expires, about
  `ttl` after its read. Before the filter's first read has answered it
  reads unconditionally, since that read gates the filter. In fallback mode
  the client has no sample and reads every tick.
- **In-process instances.** An explicit `--interval` (both TUIs) or `--lines`
  (monitor) keeps that instance in-process: the server applies each project's
  `project_config.yaml` and cannot honour a per-instance override.
  `AITASKS_MONITOR_SERVER=0` does the same for every instance.

### Consumers: applink

applink (`applink/server.py`) holds a subscription only while a phone streams.
The mobile wire protocol is unchanged.

- **Lifecycle.** The first connection that starts a push loop builds ONE
  `MonitorClient` (`kind: applink`, no shadows) over a fresh local
  `TmuxMonitor`, and starts it detached. Every phone's push loop and the
  router then read through it. When the last push loop stops, the client is
  detached first and then closed. The router goes back to the in-process
  `TmuxMonitor`, which serves verbs from a connection without a push loop and
  the first `subscribe`'s roster expansion. An idle applink therefore holds no
  subscription, and the server scans nothing on its behalf.
  - **Why a fresh local per client.** Closing a client releases its seeded
    pane cache and closes its local control client. Two lifetimes sharing one
    local could therefore undo each other.
- **Routing.**

  | Call | Served by |
  |---|---|
  | `pane_status` and content frames | the subscription |
  | the router's `restart_task` idle gate | `status_snapshot` |
  | roster expansion and pane lookups | the subscription |
  | actions (`send_keys`, kill, focus, `spawn_tui`) | the local gateway |
  | the per-frame cursor (`capture_cursor_async`) | the local gateway |
  | history pulls (`capture_pane_content_async`, applink's own depth bound) | the local gateway |

  applink sends no wire `capture`.
- **Refresh cadence.** The subscription moves on the server's tick (≥ 1 s), and
  a phone asks for its own cadence: 300 ms for the focused pane, and a
  `cadence_idle_ms` down to 500 ms, which is how a read-only client, without
  `focus`, asks for speed. So before each read, a push pass sends one batched
  `refresh{panes}`.
  - **Which panes.** Every content pane the subscription holds that is forced,
    or whose cadence is due since the pane's last refresh **attempt**. Attempts
    are timed separately from content sends, so an unchanged pane is captured
    once per cadence, not once per pass.
  - Status-only panes stay on the background tick.
  - The pass publishes the pins, then calls `flush_pins()`, then sends the
    refresh, then reads.
  - The push loop is per connection, so a stalled server delays only that
    phone's next push, never its request loop.
- **Pins.** applink pins the `(session, window)` of every pane that a phone,
  not paused, streams content for. A parked agent a phone watches is therefore
  captured live. The pins are republished after every routed frame (subscribe,
  pause, resume, focus) and on every connection removal, not only from push
  passes, which a pause or an empty roster never runs.
- **The parked view.** Both the push loop and the restart gate project through
  `client_view_snapshots(parked_pairs=client.parked_pairs(),
  pins=client.capture_pins)`. A parked agent that only another subscriber pins
  shows as parked to applink.
  - A parked placeholder (empty content) gets its `pane_status` but never a
    content frame.
  - Suppressing one invalidates that pane's content baseline and marks it for
    resync. The first live snapshot after it therefore goes out as a forced
    keyframe, even when its content is unchanged. A recovery keyframe requested
    meanwhile is not lost, and the phone never gets a delta against a baseline
    it may not hold.
- **`cycle_compare_mode`.** The router hands it to the transport as a deferred
  reply. A task awaits `cycle_compare_mode_async` and sends the `res` (or
  `err INTERNAL`) when the server answers, while the read loop handles the next
  frame. That `res` can therefore arrive after replies to later requests; the
  envelope pairs replies by `id`.
  - **The bound.** A connection may have at most `MAX_DEFERRED_PER_CONN` (4)
    deferred replies in flight. The check runs before a task is created, and an
    excess request is answered at once with `err INTERNAL`,
    `detail.reason: too_many_pending`. A slow or silent status server therefore
    never grows tasks or pending requests without bound, and ordinary input stays
    responsive.
- **In-process.** `AITASKS_MONITOR_SERVER=0` means no client at all: applink
  runs on its in-process `TmuxMonitor` exactly as it did before the status
  server existed.

## Python codec reference

`.aitask-scripts/monitor/status_protocol.py`:

| Name | What it does |
|---|---|
| `decode(line, direction=…)` / `encode(msg, direction=…)` | One line ⇄ one validated, normalized message (known members only). Directions: `CLIENT`, `SERVER`, `RECORDING`. |
| `validate(msg, direction=…)` | The schema check `decode` and `encode` share. |
| `read_line(reader)` | One complete line from an asyncio stream; `FramingError` past the reader's limit; `None` at EOF. |
| `ProtocolError`, `UnknownMessageType`, `FramingError`, `StreamError`, `StreamGap` | Errors; `.code` is the wire error code. |
| `pane_record(snap, …)` / `monitor_pane_record(monitor, snap)` / `pane_snapshot(record, timestamp=…)` | `PaneSnapshot` ⇄ record. `monitor_pane_record` reads compare mode, override and last change from a `TmuxMonitor`. |
| `sessions_member(mapping)` / `discovery_member(enumerated, agents, panes_by_window)` | Build those members from the producer's shapes. |
| `StreamFrame` | One generation's wire-shaped state. |
| `StreamEncoder` | Server side: `update(frame, ts=…)` → the next delta; `snapshot(…)` → the current state; `copy()` → an independent encoder at the same state, for a tentative generation. Encodes full content. |
| `filter_message(msg, content=…, include_shadows=…)` | One subscriber's projection of a shared snapshot or delta. |
| `snapshot_message(frame, gen=…, ts=…, …)` | A snapshot of a frame for one subscriber. |
| `StreamState` | Client side: `apply(msg)` with the generation and patch rules; `snapshots()`, `shadow_snapshots()`, `completed`, `parked`, `sessions`, `discovery`, `control_state`, `options`, `overlaps`. |

`tail_lines(content, lines)` is the `capture` tail rule (split on `\n` only),
shared by the replayer and the server.

`.aitask-scripts/monitor/status_recording.py`: `read_recording`,
`check_recording`, `record_connect`, `ReplayServer`, `replay_delays`, and the CLI
above.

`.aitask-scripts/monitor/status_server.py`:
- `ensure_server` / `EnsureResult`;
- `probe` / `probe_async`;
- `StatusServer`;
- `server_paths` / `runtime_dir` / `tmux_socket_path`;
- `ProjectConfigCache` / `tick_interval`;
- the CLI in [Lifecycle and socket path](#lifecycle-and-socket-path).

`.aitask-scripts/monitor/status_client.py`:
- `MonitorClient` and `ClientMode`;
- `GATEWAY_NAMES` / `READ_SURFACE_NAMES`;
- `ConnectionLost`, `RequestFailed`, `ReplayReadOnly`;
- `pins_to_wire`.

See [Python client](#python-client).

## Known limits

- The delta and patch semantics are proven encoder-to-state, against the
  replayer, and against the server's real producer on a live tmux server
  (content changes, a shadow binding, a pane appearing and one disappearing).
  The live proof covers one host and those transitions only.
- A partial `refresh` (`panes` / `shadows`) recaptures only the named panes. In
  the generation it commits, every other record keeps the values of its last
  capture, including `idle_seconds`, even though the message's `ts` is new.
- `idle_seconds` is as of the message's `ts`. Clients display it as given; this
  version defines no extrapolation between deltas.
- A shadow's content selection follows its followed pane id; there is no way to
  select a shadow's content without its followed pane's.
