---
Task: t2416_1_frozen_review_capture_and_evidence.md
Parent Task: aitasks/t2416_sitrep_focused_frozen_agent_review.md
Sibling Tasks: aitasks/t2416/t2416_2_sitrep_focused_agent_review_workflow.md, aitasks/t2416/t2416_3_sitrep_tui_request_frozen_agent_review.md
Archived Sibling Plans: aiplans/archived/p2416/p2416_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-13 09:03
---

# t2416_1 — Focused-review helper for one frozen agent (`ait sitrep focus`)

## Context

Parent t2416 adds `>a <agent>` to the sitrep agent: one action that harvests
one frozen agent, works through its linked triage and review items, reads the
WHOLE capture for missed follow-ups, and records that the review is done.
t2416_2 writes that skill flow. This child provides the mechanical interface it
needs. Each piece is code, not agent prose:

- resolve an argument (record id, window name or task id) to exactly one settled
  frozen record of THIS repository, refusing anything else;
- report the capture's identity (byte digest, line and byte counts), its harvest
  and link state, and whether a focused review is already recorded;
- bounded, chunked reads with an explicit EOF, each one checked against the
  same instance and digest;
- retain selected capture lines through the store's one writer and return a
  valid `sources/<hex>.txt#L1-L<n>` pointer;
- record completion in a sibling of the capture, bound to the record instance,
  the store and the digest. It is written only after the whole capture was read
  and the caller (the skill, after user approval) asks for it.

A record id survives restore + re-freeze, and agent_freeze rewrites
`capture.txt` in place. So every verb after `show` rechecks the instance and
the digest, and refuses with a distinct STALE result instead of acting on other
bytes.

## Verified premises (read during planning)

- `lib/frozen_sitrep.py` already has the primitives: the `Evidence` dataclass,
  `derive(rec, ev, todo_reader)` (badge state plus linked `(cid, state)` pairs),
  `settled`, `record_version`, `stat_version`, `parse_links`. The private
  `_read_versioned` / `_Changed` need public names for a second consumer.
  `read_evidence(rec)` is deliberately NOT reused: it opens the receipt for any
  existing capture, zero-byte included, and raises on an unusable receipt path.
- `agent_sessions.lease_take` / `lease_release` (CLI `aitask_agent_sessions.sh
  lease-take <id> --owner-pid <pid>` → `LEASED:<id>|<nonce>`, exit 8
  `LEASE_HELD`) is the existing record claim. `restore_begin` refuses a held
  lease (t1705_6), and `agent_freeze.drop_record` harvests under it "so no
  restore can change the capture meanwhile". Staleness = grace elapsed AND
  owner pid dead.
- `aitask_sitrep_harvest.sh` `run_source` forwards one arg list to both
  `plan` and the locked `apply`. `AITASK_SITREP_HARVEST_PAUSE_FIFO` pauses
  once the harvest mutex is held, after plan and before apply's reads.
- `agent_sessions.load()` raises `MalformedSessionsError` on corruption and
  returns an empty store when the file is missing. The path comes from
  `AITASKS_AGENT_SESSIONS_FILE` and the frozen dir from `AITASKS_FROZEN_DIR`,
  which is how the fixtures isolate.
- `sitrep_harvest`: `canonical_root()` maps one store to each repository,
  `receipt_state(path, data, store_dir)` returns `(certified, linked)`, and
  `Store(root, store_dir).retain(bytes)` runs `aitask_sitrep_todo.sh retain`
  with `AITASK_SITREP_DIR` and verifies the returned name. `record <id>
  --backfill-links` is the existing single-record route for a certified
  pre-link receipt.
- `aitask_sitrep_todo.sh retain`: at most 64 KiB, UTF-8 only, no NUL, a non-empty
  passage. It prints `RETAINED:sources/<hex>.txt#L1-L<n>`, where `n` counts `\n`
  plus a final unterminated line. `_check_pointer` accepts a sub-range
  `#L<x>-L<y>` within `1..n`.
- `lib/sitrep_cli.py` holds `root_arg` (the one `--root` check) and `_canonical`.
- The allow-lists already cover `./.aitask-scripts/aitask_sitrep.sh *` in all
  agents (`.claude/settings.local.json`, `seed/claude_settings.local.json`,
  `.codex/rules/default.rules`, `seed/codex_rules.default.rules`,
  `seed/opencode_config.seed.json`), so a new `focus` verb needs no allow-list
  edit.
- `.aitask-sitrep/` is git-ignored by `ait setup` (`.gitignore:34`).
- Only `agent_sessions.capture_harvested` and `frozen_sitrep` read
  `<capture.txt>.harvested`, and nothing enumerates a capture directory's files.
  `drop` / `purge` remove the whole directory, so new sibling files die with it.

## Design decisions

- **New stdlib module `lib/sitrep_focus.py`**, exposed as
  `ait sitrep focus <verb>` through `aitask_sitrep.sh`. That keeps the verb on
  the existing allow-list and on the same root resolution as `root` / `triage`.
- **Matching is a union of exact keys:** `arg == rec.id`, `arg == rec.window`,
  or `arg` with a leading `t` stripped equal to `rec.task_id`. Candidates are
  the records whose canonical root is this repository's. More than one distinct
  candidate means ambiguous. There is no precedence order: an 8-digit task id is
  also valid 8-hex, so precedence would make a guess. Ambiguity lists every
  candidate as `<id>:<state>:<window>`, so the caller can rerun with the record
  id.
- **Instance token** = `sha256("<id>\n<frozen_at>\n<capture_txt>")[:16]`. A
  restore + re-freeze changes `frozen_at`, so the token changes. A stand-in
  respawn while frozen changes only `standin_pid` and does not invalidate an
  ongoing review; the badge's instance tuple includes it for display binding,
  which is a different purpose. Bytes are bound separately by the full sha256
  `--digest`, so a capture changed in place is caught even under the same
  instance.
- **Identity is computed from the raw bytes** (sha256, byte count, line count
  as `count(b"\n") + unterminated tail`, the same rule the writer uses) before
  any decoding. Lines split on `b"\n"` only, never `str.splitlines`, so line
  numbers mean the same thing in reads, retains and the writer's pointer check.
- **One snapshot, one publish gate**, the same discipline as
  `FrozenSitrepTracker._attempt`. Each verb reads the registry, requires the
  record to be settled, reads the capture once (classify first; the receipt
  is read only for a `present` capture), builds `fs.Evidence` and calls
  `fs.derive`, then re-reads the registry and restats the capture, the receipt
  (present only) and (when consumed) `todo.md`. A
  mismatch retries once, then gives `FOCUS_STALE:<id>|changed_during_read`.
- **The coverage ledger** `<capture.txt>.reviewing` is written by `read`: a
  header, `sha256=`, `instance=`, then the served ranges: `L<a>-L<b>` for whole
  lines and `S<n>:<s>-<e>` for byte segments of a long line. It is rewritten
  atomically each time (tmp file, then replace) and reset when the digest or
  instance differs. `complete` refuses unless every line `1..total` is covered
  (a whole-line entry, or segments whose union is `[0, len)`). That turns "the whole capture was
  accounted for" into a checked fact rather than a claim. A lost race only
  shrinks coverage (fail-safe: read again).
- **The completion marker** `<capture.txt>.reviewed` is a sibling of the
  capture, not in `.aitask-sitrep/`, so it needs no store-writer route. It is
  written atomically (O_NOFOLLOW tmp file, fsync, replace, the same pattern as
  `write_receipt`). A digest/instance/store mismatch makes it stale (ignored),
  never deleted. It does not affect `receipt_certifies`, `capture_harvested`
  or any badge state.
- **Capture kinds, one consistent path each.** The snapshot classifies the
  capture by what one fstat-consistent read saw, under a record that is
  settled before and after (the publish gate; agent_freeze's O_TRUNC rewrite
  is why an empty read is only trusted there):
  - `present`: the file exists, at least 1 byte. This is the normal path.
    `complete` requires a receipt that certifies these bytes in this store.
  - `empty`: `capture_txt` is set, the file exists, 0 bytes. The harvester
    returns `HARVEST_NONE:<id>|no_capture` and writes NO receipt for it, and
    `capture_harvested` treats it as "no text to lose", so the focus path needs
    no receipt either. `harvest` runs no subprocess and prints
    `FOCUS_HARVEST:<id>|nothing_to_harvest`. `read` serves the single eof
    chunk and records `L0-L0` in the ledger. `complete` requires that `L0-L0`
    entry (bound to the sha256 of the empty input and the instance) instead of
    a receipt, then writes the marker as usual. A receipt left over from an
    earlier non-empty capture is ignored (other digest).
  - `missing`: `capture_txt` is empty or the file is absent. `show` reports
    it and refuses nothing. `read` / `retain` / `harvest` / `complete` refuse
    `FOCUS_REFUSED:capture_missing:<id>` (no file to bind a marker beside,
    nothing to read).
  - `unreadable`: any other OSError opening or reading the capture. Every
    verb, `show` included, refuses `FOCUS_REFUSED:capture_unreadable:<id>`.
    Never treated as empty.
- **The store check before retain:** in a git work tree, `git check-ignore -q
  .aitask-sitrep/todo.md` must succeed, otherwise
  `FOCUS_REFUSED:store_not_ignored` with "run `ait setup`" as the next step.
  This adds no second writer of `info/exclude`.

## Wire contract (`ait sitrep focus …`; every verb takes `--root <path>`, default `.`)

Exit codes: 0 ok · 1 refused / failed · 2 usage · 3 stale (instance or digest
changed: start again from `show`) · 4 store unusable.

`show <agent>`: resolves, then reports one snapshot:
```
FOCUS_RECORD:<id>|<window>|<t<task>|->|<frozen_at>
INSTANCE:<16 hex>
CAPTURE:<sha256>|bytes=<n>|lines=<n>|present
CAPTURE:<sha256 of b"">|bytes=0|lines=0|empty
CAPTURE:-|bytes=0|lines=0|missing
HARVEST:certified|linked | HARVEST:certified|unlinked | HARVEST:uncertified    (present)
HARVEST:receipt_unreadable                                                    (present; receipt path unusable; reported, never raised)
HARVEST:not_needed                                                            (empty / missing: no text to lose)
BADGE:<frozen_sitrep state>[|<reason>]
LINK:triage|c<N>|<state>     (0+; from derive)
LINK:review|c<N>|<state>     (0+)
COVERAGE:<covered>/<total>   (this digest+instance's ledger)
REVIEWED:done|<at>|items=<csv|none> | REVIEWED:no | REVIEWED:stale|<digest|instance|store> | REVIEWED:unreadable
```
Refusals (exit 1): `FOCUS_REFUSED:<reason>` where reason is one of
`registry_unreadable`, `not_found`, `ambiguous:<id>:<state>:<window>,…`,
`foreign:<id>` (an exact id from another repository; window/task matches in
other repositories are simply not candidates), `root_unresolved:<id>`,
`live:<id>`, `in_flight:<id>:<state>` (a transitional state or a held lease),
`sitrep_agent:<id>`, `foreign_store:<id>` (the receipt's `store=` is not this
repository's store), `capture_unreadable:<id>`.

`read <id> --instance T --digest D [--from <n>[:<off>]] [--max-lines L] [--max-bytes B]`
(defaults: from 1:0, 300 lines, 32768 bytes; caps 2000 / 65536; the minimum
`--max-bytes` is 256, so one display unit always fits and every chunk makes
progress). No line is ever cut off: a line that does not fit in what is left
of the chunk's budget is served in **segments**, and the cursor carries the
byte offset at which the next chunk resumes.
```
CHUNK:<id>|from=L<n>:<off>|of=<total>
L<n>\t<text>                       a whole line (served from byte 0 to its end in this chunk)
L<n>@<s>-<e>/<len>\t<text>         a segment: raw bytes [s, e) of line n, which is <len> bytes long (excluding "\n")
CHUNK_END:<id>|next=L<n>:<off>     more follows; <off> > 0 means the chunk ended mid-line n
CHUNK_END:<id>|eof                 every byte of the last line was served
```
(For an empty capture: `CHUNK:<id>|from=L0:0|of=0`, then `CHUNK_END:<id>|eof`.)
- **Display is exact and reversible.** Bytes are walked in units: a valid
  UTF-8 character, or one invalid byte. A unit is shown as itself, except `\`
  becomes `\\`, a control character (C0 except TAB, DEL, C1) becomes `\xNN` /
  `\u00NN`, and an invalid byte becomes `\xNN`. A segment boundary falls only
  between units, never inside a character. The module exposes `unescape()`,
  and the tests rebuild the raw bytes from served text.
- **Budget:** `--max-bytes` counts the UTF-8 bytes of the emitted lines,
  prefixes included; `--max-lines` counts emitted lines (whole or segment).
- `--from` accepts `<n>` or `<n>:<off>` (the `L` prefix optional) with
  `0 <= off < len(n)`, or `off == 0` for an empty line. An offset that is out
  of range for its line, or a line past the end of a non-empty capture, exits 2
  with `FOCUS_RANGE:<id>|from=<n>:<off>|of=<total>`.
- **Coverage:** after the post-read gate passes, the chunk's served ranges go
  into the ledger as `L<a>-L<b>` (whole lines) and `S<n>:<s>-<e>` (segments).
  A line counts as covered only when one whole-line entry covers it, or the
  union of its segments covers `[0, len)`. So a long line is covered only
  after every one of its segments was returned. A ledger write failure still
  serves the chunk and appends `FOCUS_WARN:<id>|ledger_unwritable:<err>`
  (exit 0). That is fail-safe: `complete` then refuses `not_fully_read`.

`retain <id> --instance T --digest D --lines a-b` (whole lines) or `--lines
<n>@<s>-<e>` (one byte segment of a single line, which must start and end on a
character boundary, else `not_utf8`): slices those bytes from the snapshot,
with their own `\n` terminators for whole lines and none for a segment, and
runs `sitrep_harvest.Store.retain`:
```
FOCUS_RETAINED:<id>|sources/<hex>.txt#L1-L<k>|capture=L<a>-L<b>     (k = b-a+1)
FOCUS_RETAINED:<id>|sources/<hex>.txt#L1-L1|capture=L<n>@<s>-<e>
```
Mapping: retained line k = capture line a+k-1. A narrower `#L<x>-L<y>` within
the file is valid. The segment form lets the agent keep evidence from inside a
line longer than the writer's 64 KiB cap. Refusals: `FOCUS_REFUSED:too_large|<bytes>|<limit>`,
`not_utf8|L<n>`, `nul|L<n>`, `empty_passage` (a blank range would be a
zero-length passage), `store_not_ignored`. A writer error gives
`FOCUS_FAILED:<id>|<harvest-style reason>` (exit 1, or 4 for
`writer:store_unusable`). A capture that changed after the writer ran gives
FOCUS_STALE (exit 3) and no pointer; the retained file is content-addressed
and harmless.

`harvest <id> --instance T --digest D`: an `empty` capture prints
`FOCUS_HARVEST:<id>|nothing_to_harvest` with no subprocess (the harvester
would return `no_capture` and write no receipt). Certified + linked prints
`FOCUS_HARVEST:<id>|already`, with no subprocess and no lease. Otherwise the
harvest is **bound to the requested instance and digest through its last
write**, in two layers:

1. **The record lease (reused, verified to cover the interval).**
   `agent_sessions.lease_take` is the existing claim, and `agent_freeze.drop_record`
   already harvests under it for exactly this reason ("with the lease held (so
   no restore can change the capture meanwhile)"). While the lease is held by
   a live owner:
   - `restore_begin` raises `LeaseHeld`. Restore is the only way out of
     `frozen`, so neither a restore nor a re-freeze (which rewrites
     `capture.txt` in place) can start;
   - the leased drop/close (`aitask_frozen.sh drop`, the monitor `h` → Drop,
     close) is refused at its own `lease-take`;
   - reconcile's lazy `lease-take` (the stand-in relaunch) is refused.
   Staleness needs the grace elapsed AND the owner pid dead (`_lease_stale`).
   The owner is the long-lived `sitrep_focus.py` process (never a wrapper),
   alive for the whole harvest, so the lease cannot be taken over mid-way.
   **What it does not cover:** the unconditional, nonce-less `drop` of
   `kill_agent_pane_smart` (an explicit user kill: the record and capture are
   removed, and the harvest then fails on the missing capture or receipt dir,
   writing nothing for any other bytes), and a raw in-place write of
   `capture.txt` that goes through no registry verb. Layer 2 covers the latter.
2. **A digest guard at the harvest write boundary.** New flags on
   `aitask_sitrep_harvest.sh record`, passed ONLY by `focus harvest`:
   `--expect-sha256 <64 hex>` and `--expect-lease <8 hex>`. The wrapper
   validates the formats and forwards them to both the `plan` and the `apply`
   phase (`run_source` already passes the same args to both). In
   `lib/sitrep_harvest.py`:
   - `plan`: after `read_capture`, a mismatch on `sha256(data)` →
     `HARVEST_FAILED:<id>|capture_changed`, and a record that is not `frozen`
     with `op_nonce == expected` → `HARVEST_FAILED:<id>|lease_lost`. Both run
     **before** every plan-phase write (the `sitrep_agent` and `nothing_found`
     receipt branches) and before `WORK:`.
   - `apply` (under the harvest mutex): the same two checks on its own
     `load_record` + `read_capture`, before `store.load()` and before any
     writer call. So a capture switched between wrapper validation and apply
     writes no item and no receipt. The lease check runs again right before
     `write_receipt` (the final write); a lost lease → `HARVEST_FAILED:<id>|lease_lost`
     with no receipt. Items already written came from bytes that matched the
     expected digest.
   - Without the flags, behaviour is byte-for-byte unchanged (the default
     paths: drop's pre-kill harvest, `all`, the monitor's `h`).

The sequence in `focus harvest`: pre-snapshot plus `check_bound` → `lease-take
<id> --owner-pid <own pid>` through `agent_frozen_ops.store` (`LEASE_HELD` →
`FOCUS_REFUSED:busy:<id>`) → under the lease, re-read the registry (`frozen`,
`op_nonce` == ours, same instance token) and re-hash the capture (== `--digest`),
else release and STALE → run `record <id> [--backfill-links] --expect-sha256 D
--expect-lease N` (cwd root, lines passed through) under **owned
process-group cleanup** (below) → `lease-release <id> --nonce N` by this live
process, **right after the ordinary bounded group shutdown and the short
advisory probe, whatever the probe reports** (no extended wait; an
inconclusive probe only adds `FOCUS_WARN:<id>|harvest_group_unconfirmed`; a
release failure appends `FOCUS_WARN:<id>|lease_release_failed`, and the stale
rule reclaims it once this process is gone) → post-snapshot plus `check_bound` →
`FOCUS_HARVEST:<id>|ran|backfilled`, or STALE (exit 3) when the harvest
reported `capture_changed` / `lease_lost` or the post-check moved.

**Owned process-group cleanup (the agent_freeze `_harvest_record` pattern,
through the shared helper).** `aitask_sitrep_harvest.sh` runs `plan` and the
locked `apply` as Python children of the bash wrapper. Killing only the
wrapper on timeout (what `subprocess.run(timeout=)` does) would leave an
`apply` that already passed validation writing after this process releases the
lease. So the harvest runs through `bounded_run.run_bounded(cmd, timeout,
cwd=root, on_start=…, cancelled=…)`. The child leads its own process group
(`_child_isolation`); on timeout, cancellation or any exception the whole
group gets SIGTERM, SIGCONT and then SIGKILL after the grace, with
SIGINT/SIGTERM/SIGHUP deferred during the cleanup (`_shielded_kill`).
`on_start` records the pgid.

**Signals become cancellation, not death (the bounded_run CLI pattern).**
Called as a library, `run_bounded` installs no handlers. A default SIGTERM or
SIGHUP would end this coordinator outright and leave the group writing. So
for the duration of the lease, `focus harvest` installs record-only handlers
for SIGINT, SIGTERM and SIGHUP, the same as `bounded_run.main`: the first
signal is recorded and nothing raises. It passes `cancelled=lambda:
bool(received)`, so `run_bounded` kills the group and raises `Cancelled`.
Cleanup then runs (below), and only at the very end does the process end by
the recorded signal (the `_die_by` pattern: SIG_DFL, then re-raise), so a
caller still sees a signal death. The previous handlers are restored when no
signal arrived.

**The owner stays alive through the ordinary bounded shutdown, then
releases.** `_lease_stale` measures the 60 s grace from `op_started_at` (the
acquisition), so a lease left behind by an exited owner can be reclaimable at
once. The lease is therefore released by this live process, and only after
the group shutdown has run: `run_bounded`'s own `kill_process_group`
(SIGTERM, SIGCONT, the grace, then SIGKILL, then the leader reaped). During
that grace the lease is still held, so `restore_begin` keeps refusing while a
TERM-ignoring writer may still run. After it, a short no-signal probe
(`os.killpg(pgid, 0)` every 0.1 s for up to 3 s) looks for ESRCH, advisory only.
The probe cannot tell a live member from an exited one that has not been
reaped yet, so it **decides nothing**. If members are still listed, the
process prints `FOCUS_WARN:<id>|harvest_group_unconfirmed` and releases the
lease anyway, because every non-zombie member has had SIGKILL delivered. There
is no extended wait: a slow reaper must not keep the record leased after the
writer has stopped. On a normal exit the group is never signalled (the
bounded_run contract), only probed.

**The worker-side guard: best effort against SUBSEQUENT writes.**
`--expect-lease` checks more than the nonce: the record must hold `op_nonce ==
expected` AND its `op_owner_pid` must be alive (`os.kill(pid, 0)`, the
`agent_sessions._pid_alive` rule). In `apply` that check runs before every
writer **launch**, not only at the start and before the receipt:
`sitrep_harvest.Store` takes an optional `guard` callable that `Store.run`
calls before starting each writer subprocess, and `cmd_apply` sets it only
when the flags are given. It covers what the cleanup cannot: a coordinator
killed with SIGKILL (no handler runs, no group shutdown) or an unconfirmed
group. An orphaned worker stops at its NEXT writer launch with
`HARVEST_FAILED:<id>|lease_lost`. **Not covered, and documented as such:** a
writer subprocess already launched when the lease or owner goes away runs to
completion. That is one `aitask_sitrep_todo.sh` call (one item, one retain or
one context write), atomic and dedup-keyed by the writer, and it may land.
The strong guarantee (no write after the lease is released) holds for
ordinary cancellation (SIGINT, SIGTERM, SIGHUP) and timeout, where the live
owner shuts the group down before releasing. SIGKILL of the coordinator gets
only the best-effort bound.

The budget is 180 s, overridable by `AITASK_SITREP_HARVEST_TIMEOUT` (the
variable that already sets agent_freeze's harvest budgets). A timeout prints
`FOCUS_FAILED:<id>|harvest_timeout:<s>s` (exit 1).

The coordination stays scoped: only `focus harvest` takes the lease or passes the
flags; `retain` and `complete` stay lease-free (their results are
digest-bound).

`complete <id> --instance T --digest D --items <c1,c2|none>`: preconditions in
order: snapshot matches; the capture is not `missing`
(`FOCUS_REFUSED:capture_missing:<id>`); for a `present` capture the receipt
certifies these bytes AND its `store=` is this store
(`FOCUS_REFUSED:not_harvested`), while an `empty` capture needs no receipt;
the ledger covers `1..total`, or for `empty` holds the `L0-L0` eof read
(`FOCUS_REFUSED:not_fully_read|missing=<ranges>`, where a range is
`L<a>-L<b>` for unserved whole lines or `L<n>@<s>-<e>` for an unserved byte
span of a partly served line, at most 8 named then `+<k> more`; `missing=eof`
for empty); every `--items` id
exists in `todo.md` (`FOCUS_REFUSED:unknown_item:c<N>`). An existing valid
marker gives `FOCUS_COMPLETE:<id>|exists|<at>` (no write). Otherwise the
marker is written, then the snapshot is rechecked: `FOCUS_COMPLETE:<id>|written|<at>`,
or STALE. A write failure gives `FOCUS_FAILED:<id>|marker_unwritable:<err>`
and leaves no marker. The marker file holds:
```
sitrep focused review v1
record=<id>
instance=<tok>
sha256=<digest>
store=<store dir>
lines=<total>
items=<csv|none>
at=<UTC ISO>
```

## Implementation steps

1. **`lib/frozen_sitrep.py`** (additive only, no behaviour change): public
   aliases `Changed = _Changed`, `read_versioned = _read_versioned`, and a
   module-level `read_todo_states(store_dir) -> (items {num: state}, version,
   sha256)` (no cache; raises `Changed` on a short read and `OSError` /
   `FormatError` otherwise). Mention the second consumer (`sitrep_focus`) in the
   module doc. The tracker is untouched.
2. **New `lib/sitrep_focus.py`** (stdlib; imports `agent_sessions`,
   `frozen_sitrep as fs`, `sitrep_harvest as sh`, `sitrep_todo as st`,
   `sitrep_cli` for `root_arg` / `_canonical`). Module doc = the wire contract
   above. Structure:
   - `Refused(reason)`, `Stale(reason)` exceptions; `@dataclass Snapshot(rec,
     kind, data, receipt_lines, receipt_unreadable, verdict, digest, total,
     instance, store_dir)`. **`fs.read_evidence` is NOT used.** For any
     existing capture, zero-byte included, it opens the receipt before
     returning, and only `FileNotFoundError` is tolerated there. So a leftover
     receipt that is a directory, unreadable or otherwise unusable would raise
     before an empty capture could be classified. The snapshot does its own
     classify-first read instead:
     1. The registry read; the record must be settled (unchanged).
     2. `capture_txt` empty → `missing`. Otherwise one
        `fs.read_versioned(capture_txt)`: `(None, None)` → `missing`; another
        OSError → Refused `capture_unreadable`; `b""` → `empty`; otherwise
        `present`. The read's `capture_ver` is kept for the gate.
     3. `empty` / `missing`: **no receipt processing at all**. Build
        `fs.Evidence(no_text=True, capture_ver=cver)` and call `fs.derive` (it
        returns `NOTHING` without touching a reader). The receipt path is
        neither opened nor statted, and is not part of the gate.
     4. `present`: read the receipt with `fs.read_versioned` inside a
        try. `FileNotFoundError` → no receipt. Another OSError or
        `UnicodeDecodeError` → `receipt_unreadable=True` (this is reported, never
        raised: `HARVEST:receipt_unreadable`, `BADGE:unknown|receipt_unreadable`,
        and `complete` refuses `not_harvested`). Build `fs.Evidence(...)` from
        these values and call `fs.derive(rec, ev, fs.read_todo_states)`.
     5. The publish gate: re-read the registry → same `record_version`, still
        settled; `_stat_token(capture_txt)` equals the pre-read token; for
        `present` also `_stat_token(receipt)` and (when consumed) the `todo.md`
        version. `_stat_token` returns the `stat_version`, `None` when absent,
        or `("err", errno)`, so a persistently unstattable path compares equal
        and does not loop. A mismatch retries once, then gives STALE
        `changed_during_read`.
   - `split_lines(data) -> list[bytes]`, `line_count(data)`,
     `slice_lines(data, a, b) -> bytes`, `instance_token(rec)`.
   - `local_root(root_arg) -> (root, store_dir)` via `sitrep_cli._canonical`.
   - `resolve(arg, root) -> rec`: `agent_sessions.load()` (raises → Refused
     `registry_unreadable`), the union match restricted to records whose
     `canonical_root(rec.root)` equals `root`, then the refusals in the order:
     not_found/foreign → ambiguous → sitrep_agent → live / in_flight.
   - `snapshot(rid, root, store_dir) -> Snapshot`: the classify-first
     publish-gate loop described above (2 attempts). It refuses
     `foreign_store` when a present capture's receipt names another store.
     `snapshot_leased(rid, nonce, …)` is the same read under a held lease: it
     requires `frozen` with `op_nonce == nonce` in place of `settled`.
   - `check_bound(snap, instance, digest)` → Stale `instance_changed` /
     `digest_changed`.
   - Display units: `units(line_bytes, start)` yields `(end_offset,
     display_text)` per unit (a valid UTF-8 char or one invalid byte),
     `escape_unit`, and `unescape(text) -> bytes`. `serve_chunk(lines, from_n,
     from_off, max_lines, max_bytes) -> (out_lines, served ranges, next cursor
     | eof)` packs whole lines while they fit and otherwise emits a segment up
     to the last unit that fits.
   - Ledger: `ledger_path`, `read_ledger(snap) -> (whole ranges, segments)`
     (empty when the header does not match), `add_served(snap, ranges,
     segments)` (atomic replace), `coverage(ledger, line_lens) -> (n_covered,
     missing)`, where `missing` merges unserved whole lines into `L<a>-L<b>`
     and gaps inside partly served lines into `L<n>@<s>-<e>`.
   - Marker: `marker_path`, `marker_state(snap) -> (state, fields)`,
     `write_marker(snap, items)`.
   - `cmd_show/read/retain/harvest/complete`, `build_parser()` (with
     `allow_abbrev=False`; `--root` uses `sitrep_cli.root_arg`; ids validated
     as 8 hex, instance as 16 hex, digest as 64 hex, `--lines` as `a`, `a-b` or
     `n@s-e`, `--from` as `[L]n[:off]`), and `main()` that maps the exceptions
     to the wire lines and exit codes.
   - harvest: lease through `agent_frozen_ops.store("lease-take", id,
     "--owner-pid", str(os.getpid()))` / `store("lease-release", id, "--nonce",
     n)`; the command `[sh.SCRIPTS_DIR/aitask_sitrep_harvest.sh, "record", id,
     (--backfill-links), "--expect-sha256", D, "--expect-lease", N]` runs via
     `bounded_run.run_bounded(cmd, timeout, cwd=root, on_start=record_pgid,
     cancelled=lambda: bool(received))`, inside a `with
     _cancellation_signals() as received:` block (record-only handlers for
     SIGINT, SIGTERM and SIGHUP, installed before `lease-take` and restored on
     exit). Its captured stdout is passed through line by line. A `finally`
     runs `_probe_group_gone(pgid, settle=3.0)` (no signals; it returns
     whether ESRCH was seen, and on False the caller prints
     `harvest_group_unconfirmed`), then releases the lease. After that, a
     recorded signal ends the process by that signal.
2b. **The harvest's write-boundary guard** (scoped: active only when the new
   flags are given):
   - `.aitask-scripts/aitask_sitrep_harvest.sh` `cmd_record`: accept
     `--expect-sha256 <64 lowercase hex>` and `--expect-lease <8 lowercase
     hex>` (format errors → exit 2) and append them to `flags`, which
     `run_source` already forwards to plan and apply. Header: document both
     flags as focus-only and add `capture_changed` / `lease_lost` to the
     `HARVEST_FAILED` reasons.
   - `lib/sitrep_harvest.py`: both flags on the `record` subparser for the
     `plan` and `apply` phases. A helper `_check_expected(args, rec, data)`
     raises `HarvestFailure("capture_changed")` /
     `HarvestFailure("lease_lost")`. The state must be `frozen`, `op_nonce`
     must equal the expected value, and `op_owner_pid` must be alive (the
     sessions CLI's `show --json` carries it; liveness via `os.kill(pid, 0)`,
     the same rule as `agent_sessions._pid_alive`). Call sites: `cmd_plan`
     record branch right after `read_capture`, before the `sitrep_agent` /
     `nothing_found` receipt writes and `WORK:`; `cmd_apply` record branch
     right after `read_capture`, before `store.load()`; a lease-only recheck
     (`load_record` again) before **every** writer call, through a new
     optional `Store(…, guard=None)` callable invoked at the top of
     `Store.run` (set only when the flags are given); and one immediately
     before `write_receipt`. With neither flag the helper and the guard are
     no-ops. Update the module doc's receipt paragraph.
   - A new test-only seam, `AITASK_SITREP_HARVEST_APPLY_PAUSE_FIFO`. In
     `cmd_apply`, right after `_check_expected` passed and before
     `store.load()`, it writes `apply:validated <pid>` to `<fifo>.reached`, then
     blocks reading one line from the fifo. With
     `AITASK_SITREP_HARVEST_APPLY_PAUSE_IGNORE_TERM=1` the paused worker also
     ignores SIGTERM, so a test can hold a writer alive through the group's
     TERM grace. It is documented beside the other TEST SEAMS in the wrapper
     header. The existing
     `AITASK_SITREP_HARVEST_PAUSE_FIFO` pauses the bash wrapper before apply
     starts, so it cannot show a Python worker that outlives a killed wrapper.
3. **`.aitask-scripts/aitask_sitrep.sh`**: add `focus` to the verb switch
   (`focus) shift; PY=$(require_ait_python); exec "$PY" "$SCRIPT_DIR/lib/sitrep_focus.py" "$@"`),
   a `usage` line, and a header block that summarizes the verbs and points at
   `lib/sitrep_focus.py` for the line grammar. Update the "Callers" paragraph
   (the skill's `>a`, coming in t2416_2).
4. **`aidocs/framework/sitrep.md`**: a Components-table row; a new section
   "Focused review of one frozen agent" covering resolution, instance vs
   digest, the capture kinds, the chunk/EOF protocol with segmented long lines
   and the `L<n>:<off>` cursor, line and segment mapping into retained
   passages, the coverage ledger (a line counts only once every segment was
   served), the lease-bound focused harvest and its write-boundary flags
   (focus-only; the default harvest is unchanged), the completion marker (which is never a certification and
   is invisible to the badge and the drop gate), and the STALE restart rule; a
   Tests-table row.
5. **Tests: new `tests/test_sitrep_focus.py`** (unittest; scratch
   `AITASKS_AGENT_SESSIONS_FILE` / `AITASKS_FROZEN_DIR`, scratch git repo with
   `.gitignore` = `.aitask-sitrep/`, records built through `agent_sessions.upsert`
   / `freeze_begin` / `freeze_commit` / `fill_task` as in
   `tests/test_frozen_sitrep.py::_TrackerCase`; the CLI run through
   `./.aitask-scripts/aitask_sitrep.sh focus … --root <repo>` so the real root
   resolution runs). Cases:
   - resolve: exact id, window, `t<id>` and bare task id; two frozen records
     with one task (ambiguous, lists both); a live record; a held lease /
     `freezing` (in_flight); missing; an exact id of another repository's
     record (foreign) and the same task id in another repository (not a
     candidate, so not_found); an `aiwork/<task>` root that maps to this
     repository (local); an `agent-sitrep` window; a malformed registry
     (`registry_unreadable`, never `not_found`).
   - show: digest/bytes/lines from raw bytes (incl. a non-UTF-8 byte and a
     missing final newline); HARVEST shapes uncertified / certified linked /
     certified unlinked (legacy base receipt) / none; LINK lines and states;
     foreign_store.
   - read: three chunks with `--max-lines`, ranges contiguous, last `eof`;
     `unescape` of the served text rebuilds the capture byte for byte
     (including `\`, ESC, CR, an invalid byte and multibyte characters); an
     empty capture gives one eof chunk; `--from` past the end, or an offset
     past its line, is exit 2; the capture is rewritten in place (same inode,
     new bytes) → exit 3 `digest_changed`; a restore + re-freeze (new
     `frozen_at`) → exit 3 `instance_changed`; a stand-in respawn alone → still
     ok.
   - **long lines (`LongLineTests`, real CLI):** a capture of line 1 short;
     line 2 = about 100 KB (ASCII mixed with 3-byte characters, `\` and ESC)
     that carries the finding `FOLLOW-UP: tell ops to rotate the deploy key`
     INSIDE it, at about byte 60000, well past the first chunk's cutoff (the
     missed-follow-up case continuation exists for); line 3 another short
     line; line 4 short. With the default 32768-byte budget:
     - the first chunk serves line 1 whole and a segment `L2@0-<e>/<len>`, and
       ends `next=L2:<e>`; no segment boundary splits a 3-byte character
       (asserted at every boundary);
     - `complete --items none` (after a harvest so the receipt certifies) at
       this point → `not_fully_read|missing=L2@<e>-<len>,L3-L4`, and `show`
       reports `COVERAGE:1/4`;
     - the first chunk's served text does NOT contain the finding;
     - following `next=` to `eof`: the segments of line 2 are contiguous and
       `unescape` of them equals the raw line 2; the finding is returned by
       the continuation. The unescaped text of the line-2 segments served after
       the first chunk contains it whole (asserted on their concatenation,
       since a segment boundary may fall inside the phrase), and the read that
       returns it comes BEFORE the `complete` that succeeds; no chunk's emitted
       bytes exceed the budget;
     - an extra read that repeats only a middle segment (`--from L2:<x>`) adds
       no coverage on its own (the coverage counter is unchanged until the
       gaps are served);
     - after the loop, `complete --items none` → `written`;
     - `retain --lines 2@<s>-<e>` of a slice containing a multibyte character
       → a pointer whose retained bytes equal that slice; a slice boundary
       inside a character → `not_utf8`; `retain --lines 2-2` → `too_large`
       (the writer cap) while the segment form works.
   - retain: lines a-b → pointer; delete the fixture capture, then
     `sources/<hex>.txt` lines 1..n are byte-equal to capture lines a..b; a
     narrowed pointer passes the writer (`add … --context-file` with
     `capture: sources/<hex>.txt#L2-L3`); too_large (via a big line),
     not_utf8, nul, empty_passage; a corrupt `todo.md` → FOCUS_FAILED exit 4
     with no pointer; a retry of the same range → same pointer (writer dedup).
   - harvest: uncertified → runs `record`, the receipt becomes certified and
     linked; a legacy certified receipt with no links → `ran|backfilled`, the
     receipt gains `links=1` and the store items are unchanged; already linked
     → `already` (no harvest process: assert the receipt mtime is unchanged);
     after every run the record's `op_nonce` is empty (lease released), and an
     injected harvest failure (`AITASK_SITREP_HARVEST_FAULT=receipt`) still
     releases it; a lease held by a live process → `FOCUS_REFUSED:busy`.
   - **harvest bound through its writes (`HarvestBindingTests`).** The capture
     holds a Complete banner with a `Created: aitasks/…` line, so a harvest
     writes items. Run `focus harvest` in the background with
     `AITASK_SITREP_HARVEST_PAUSE_FIFO`, which pauses once the harvest mutex is
     held, after wrapper validation and plan and before apply reads anything.
     At the pause:
     - **lease exclusion:** `aitask_agent_sessions.sh restore-begin <id>
       --owner-pid <live pid> --mode resume` exits 8 `LEASE_HELD`, and
       `lease-take` from another live pid exits 8 too. The record stays
       `frozen`;
     - **switch the capture:** rewrite `capture.txt` in place (same inode) with
       a different banner whose `Created:` names another task;
     - release the fifo. Assert: output carries `HARVEST_FAILED:<id>|capture_changed`
       and `focus harvest` exits 3; `todo.md` has no item for the replacement's
       task and is byte-identical to its pre-run state (or still absent), and
       `sources/` gained no file (the store directory itself may exist:
       `with_harvest_lock` creates it before apply); there is no receipt that certifies the replacement bytes
       (`capture_harvested` is False for the switched record); the lease is
       released.
     - **control, no switch:** the same paused run, released without a switch →
       `HARVESTED`, a certified and linked receipt, exit 0.
     - **pre-fix control:** plain `aitask_sitrep_harvest.sh record <id>` (no
       expect flags) with the same pause and switch DOES write the
       replacement's item and a receipt certifying it. That proves the test
       detects the race and that the flags are what prevent it.
     - **lease lost before apply:** a test-only release of the lease at the
       pause (`lease-release` with the nonce read from the registry), then let
       apply run → `HARVEST_FAILED:<id>|lease_lost`, no item and no receipt.
       The pre-receipt recheck uses the same helper, and a unit test calls
       `cmd_apply` with a stubbed `load_record` that returns the leased record
       first and a released one second → no receipt is written.
     - **timeout kills the whole group before the lease goes
       (`HarvestTimeoutTests`):** `AITASK_SITREP_HARVEST_TIMEOUT=2` and
       `AITASK_SITREP_HARVEST_APPLY_PAUSE_FIFO` set, on a capture whose
       harvest would add items. `focus harvest` runs; the apply worker reaches
       `apply:validated <pid>` and blocks; the timeout fires. Assert: `focus`
       exits 1 with `FOCUS_FAILED:<id>|harvest_timeout:2s`; the worker pid from
       `.reached` is dead by the time `focus` returns; the registry's
       `op_nonce` is empty only after that (the lease was released, not kept).
       Then the test opens the fifo with `os.open(fifo, O_WRONLY | O_NONBLOCK)`
       and asserts `ENXIO` (no reader is left; a blocking open would hang on
       exactly this success path). `todo.md` is byte-identical to its pre-run
       state, `sources/` gained nothing and no receipt exists. That is the
       "cannot write after lease release" assertion.
     - **pre-fix control (the naive runner, neither layer):** the same fixture
       and seam, the test takes the lease itself (a `sleep` helper as owner),
       starts the wrapper WITHOUT `--expect-*` flags via `subprocess.run(cmd,
       timeout=2)` (which kills only the bash leader), then releases the lease.
       That is the original sequence with neither the group ownership nor the
       worker guard. The orphaned worker is still alive, so the release is an
       ordinary fifo write (a reader exists). The worker then WRITES the items
       after the lease is gone, which proves the seam reproduces the hazard.
     - **guard-only control:** the same naive runner, but WITH the flags
       (expecting the test's lease). After the lease release and the fifo
       write, the orphan stops at its first store write with
       `HARVEST_FAILED:<id>|lease_lost`: no item, no receipt. So each layer is
       shown to work independently. Orphans are reaped in tearDown.
     - **termination after apply validation (`CancellationTests`):** with
       `AITASK_SITREP_HARVEST_APPLY_PAUSE_IGNORE_TERM=1`, run `focus harvest`;
       once `.reached` reports `apply:validated <pid>`, send SIGTERM to the
       `focus` process. During the group's TERM grace the worker is still
       alive (it ignores TERM). At that point, assert that the `focus` process
       is alive, the record is still leased with `focus`'s pid as owner, and
       `aitask_agent_sessions.sh restore-begin <id> --owner-pid <live pid>
       --mode resume` exits 8 `LEASE_HELD`. So restore stays excluded while a
       writer can still run. After the SIGKILL the worker pid is dead, the
       lease is released, and `focus` ends by SIGTERM (returncode -15). The
       fifo `O_NONBLOCK` open then gives `ENXIO`; no item and no receipt.
       Repeat with SIGHUP (same outcome) and SIGINT.
     - **coordinator SIGKILLed (worker-side guard, subsequent writes only):**
       start `focus harvest`, wait for `apply:validated` (the pause sits before
       the FIRST writer launch), then `SIGKILL` the `focus` process (no cleanup
       can run). The worker is alive, so a plain fifo write releases it, and it
       stops at its first writer launch with `HARVEST_FAILED:<id>|lease_lost`
       (the owner pid is dead): `todo.md` unchanged and no receipt. This
       fixture proves that later writer launches stop. It does not, and is not
       meant to, cover a writer already in flight at the kill: that case is
       documented as outside the guarantee. The leftover lease reads stale under
       `AITASKS_TEST_MODE=1 AITASKS_STALE_OP_GRACE=1`, so `lease-take` succeeds
       after the grace. The record is not stranded.
     - **unconfirmed group (unit level):** `os.killpg` is stubbed to keep
       reporting the group (a zombie that has not been reaped). The probe gives
       up after the patched settle of 0.3 s, `FOCUS_WARN:<id>|harvest_group_unconfirmed`
       is printed, and the lease IS released (no extended wait). The stub with
       ESRCH on its second call gives no warning.
     - **defaults unchanged:** `tests/test_sitrep_harvest.sh` / `.py` run
       unmodified and pass (no flag means no check).
   - complete: not_harvested; partial coverage refused with the missing ranges;
     full read + `--items none` → written; a repeat → exists; unknown item
     refused; a marker dir made read-only → FOCUS_FAILED and no marker; a
     re-freeze with changed bytes → show `REVIEWED:stale|digest` and complete
     demands a fresh full read.
   - capture kinds (`CaptureKindTests`, all through the real CLI and with NO
     pre-seeded receipt):
     - **empty** (zero-byte `capture.txt` on a settled record): `show` →
       `CAPTURE:…|empty` and `HARVEST:not_needed`; `complete --items none`
       before any read → `not_fully_read|missing=eof`; `harvest` →
       `nothing_to_harvest`, and no `.harvested` file appears; `read` → one
       eof chunk (`L0-L0`); `complete --items none` → `written`; `show` →
       `REVIEWED:done`. Control: the real `aitask_sitrep_harvest.sh record <id>`
       on the same fixture still prints `HARVEST_NONE:<id>|no_capture` and
       writes no receipt, which pins the premise the empty path rests on.
     - **missing** (the capture file deleted, `capture_txt` still set; and a
       record with empty `capture_txt`): `show` → `CAPTURE:-|…|missing`, exit
       0; `read` / `retain` / `harvest` / `complete` → `capture_missing`.
     - **unreadable** (capture `chmod 000`; skipped when running as root):
       `show` → `capture_unreadable`, exit 1, never `empty`.
     - **empty with an unusable leftover receipt** (receipt removal is
       separate; one case each: `capture.txt.harvested` as a directory, as a
       `chmod 000` file (skipped as root), and as non-UTF-8 bytes): `show` →
       exit 0, `CAPTURE:…|empty`, `HARVEST:not_needed`, `BADGE:nothing`;
       `harvest` → `nothing_to_harvest`; `read` → eof; `complete --items
       none` → `written`; the leftover receipt path is byte-for-byte untouched.
     - **present with an unusable receipt path** (a directory): `show` → exit 0,
       `HARVEST:receipt_unreadable`, `BADGE:unknown|receipt_unreadable`;
       `complete` → `not_harvested`.
     - **empty, then filled:** complete on the empty capture, then rewrite
       `capture.txt` in place with bytes (re-freeze) → `show` reports
       `REVIEWED:stale|digest` and `HARVEST:uncertified`.
   - gate parity: covered in full by the post-phase `gate_parity_characterization`
     step below.

### Post-phase (risk mitigations)

1. [gate_parity_characterization] In `tests/test_sitrep_focus.py` add
   `GateParityTests`, all on a NON-EMPTY capture fixture. The verdict triple is
   `agent_sessions.capture_harvested(rec)`, `FrozenSitrepTracker(...).states([rid])`
   (state, triage, review, safe) and `sitrep_harvest.receipt_state(path, data,
   store)`. For the flagless default path (drop's pre-kill `record <id>`),
   the evidence is the existing `tests/test_sitrep_harvest.sh` / `.py`, run
   unmodified. They pin its wire lines and receipt bytes, and they must pass
   with the guard in place. In addition, one flagless `record <id>` run on a
   capture switched at the pause still harvests the replacement (the
   pre-fix control above), which proves the guard is inert without its flags.
   - **Certified shapes** (legacy base receipt; linked with an open triage
     item; linked with a pending review): with the receipt in place, take the
     triple, then create the ledger (a full `read` loop) and a valid marker
     (`complete --items none`) through the real CLI, which works because the
     receipt certifies. Take the triple again and assert it is equal.
   - **No-receipt shape:** using a fixture whose marker and ledger were created
     while its receipt was valid, delete the receipt. Take the triple with the
     marker and ledger still present, then delete both and take it again:
     assert the two are equal. That is the "no receipt" verdict with and
     without the marker. Non-vacuous control: on the same non-empty fixture,
     `capture_harvested` must read True before the receipt is removed and False
     after, so the comparison runs on a verdict the receipt really drives. (An
     empty capture would read True either way, hence the non-empty fixture.)
   - Then rerun
   `tests/test_frozen_sitrep.py`, `tests/test_monitor_frozen_sitrep_badge.py`,
   `tests/test_sitrep_harvest.py`, `tests/test_sitrep_harvest.sh` and
   `tests/test_sitrep_tui_frozen_source.py` and record their verdicts.
2. [focus_contract_e2e] In `tests/test_sitrep_focus.py` add `ContractE2ETests`,
   driven only through `./.aitask-scripts/aitask_sitrep.sh focus …`. On a
   mid-work capture with no banner (about 900 lines, one non-UTF-8 byte, no
   final newline), run `show` (uncertified, `COVERAGE:0/<n>`) → `harvest`
   (`record` runs; `show` then reads `HARVEST:certified|linked`) → a `read`
   loop that follows `next=` until `eof` with `--max-lines 250` → `retain
   --lines` of a mid-capture range → add an agent item through
   `aitask_sitrep_todo.sh add` whose context points at that pointer → `complete
   --items c<N>` → `show` (`REVIEWED:done|…|items=c<N>`). A second run on the
   unchanged capture is a no-op at each stage (`already`, `exists`). Assert that
   only the wire lines documented in the module doc appear.

## Verification

- `python3 tests/test_sitrep_focus.py` (new)
- Existing suites, unchanged outcomes: `python3 tests/test_frozen_sitrep.py`,
  `python3 tests/test_monitor_frozen_sitrep_badge.py`,
  `python3 tests/test_sitrep_harvest.py`, `bash tests/test_sitrep_harvest.sh`,
  `bash tests/test_sitrep_skill_contract.sh`,
  `python3 tests/test_sitrep_tui_frozen_source.py`
- `shellcheck .aitask-scripts/aitask_sitrep.sh`
- Manual smoke against a scratch registry: `show` → `read` loop to eof →
  `retain` → `complete --items none` → `show` reports `REVIEWED:done`.

## Risk

### Code-health risk: medium
- New sibling files (`<capture.txt>.reviewing`, `.reviewed`) are written into the frozen capture directory that the freeze, drop and purge code owns. A future directory reader or gate could misread them · severity: medium · → mitigation: inline post-phase gate_parity_characterization
- `sitrep_focus` couples to badge internals (`derive`, `Evidence`) through the new public aliases, so a badge change silently changes `show` · severity: low · → mitigation: inline post-phase gate_parity_characterization
- `read` has a side effect (it writes the coverage ledger), which is surprising for a read verb · severity: low · → mitigation: documented in the module doc and aidocs (no separate mitigation)
- The guard touches `lib/sitrep_harvest.py` / `aitask_sitrep_harvest.sh record`, the shared core that drop's pre-kill harvest and the monitor's `h` also run. A mistake in the default (flagless) path would weaken the drop gate's harvest · severity: medium · → mitigation: inline post-phase gate_parity_characterization (the existing harvest suites unmodified, plus the pre-fix control)
- While `focus harvest` holds the record lease, a concurrent Drop or restore is refused with `LEASE_HELD` and the badge reads `unknown(operation_in_flight)`, for at most the 180 s harvest timeout plus the group's kill grace and a 3 s probe · severity: low · → mitigation: the same claim drop_record already uses, released by the live owner right after the bounded shutdown (no separate mitigation)
- Signal handling adds process-lifecycle code (record-only handlers, die-by-signal after cleanup) that is easy to get subtly wrong (a handler left installed, a signal swallowed) · severity: medium · → mitigation: covered by `CancellationTests` (SIGTERM, SIGHUP, SIGINT, SIGKILL of the coordinator) and the unit tests of the group probe; handlers are restored in a `finally`
- After a SIGKILL of the coordinator, a writer subprocess already in flight can still complete one atomic store write; the worker guard stops only subsequent writer launches · severity: low · → mitigation: documented as outside the guarantee (the strong guarantee covers ordinary cancellation and timeout)

### Goal-achievement risk: medium
- The wire contract is designed before its consumer t2416_2 exists, so a shape mismatch could force rework · severity: medium · → mitigation: inline post-phase focus_contract_e2e
- The coverage ledger proves chunks were served, not that they were analysed · severity: low · → mitigation: documented as inherent (the skill's approval step owns judgement)
- Union matching reports a task id with both a live re-pick and a frozen record as ambiguous, so the user has to give the record id · severity: low · → mitigation: the ambiguity line lists id:state:window (no separate mitigation)

### Planned mitigations
- timing: post-phase | name: gate_parity_characterization | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health sibling files / badge coupling | desc: assert drop gate, badge verdicts and harvest receipt_state are unchanged with ledger+marker present, with a non-vacuous control; rerun the badge/harvest suites
- timing: post-phase | name: focus_contract_e2e | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement contract-before-consumer | desc: drive the full >a sequence through the real CLI on a banner-less mid-work capture, incl. an idempotent second run

## Step 9 (Post-Implementation)

Commit the code (`feature: … (t2416_1)`) and the plan separately, then follow
task-workflow Step 9 for archival, so t2416_2 can use the published interface.
Send t2416_2 a note (`./ait note 2416_2 --from 2416_1`) that names the final
verb grammar if it differs from its task text's assumptions.

## Post-Review Changes

### Change Request 1 (2026-12-13 10:10)
- **Requested by user:** five review findings: (high) the versioned verbs validated the repository through the alias resolver and then opened the exact id; (high) `read` credited coverage before the chunk was delivered; (medium) the foreign-store check ran only for a receipt certifying the current bytes; (medium, follow-up) a whole-line boundary set and a full render per continuation; (low, follow-up) unclosed Popen streams in the tests.
- **Changes made:** `resolve_exact` for read/retain/harvest/complete; `_deliver` writes and flushes the chunk and only then calls `_record_served` (a failed delivery exits 1 and credits nothing, on the empty eof path too); the `store=` check runs before and independently of certification; `is_boundary` (≤3-byte lookback) and `pack` (budget-bounded) replace `unit_boundaries` and the full render; `_reap` closes stdin/stdout/stderr. Tests: the foreign id shadowed by a local window alias (all four verbs refuse `foreign`), closed-pipe delivery (non-empty and empty) with a delivered control, a stale foreign receipt, `is_boundary` vs a full walk (randomized), a unit-call bound on a 1 MB line.
- **Files affected:** `.aitask-scripts/lib/sitrep_focus.py`, `tests/test_sitrep_focus.py`, `aidocs/framework/sitrep.md`

### Change Request 2 (2026-12-13 10:40)
- **Requested by user:** (medium) an ambiguous `show` could not be rerun exactly through the public CLI; (medium) `snapshot` reloaded by id without revalidating the repository; (low) remove the unused `render()`.
- **Changes made:** `show --id <record id>` (exact; exactly one of `<agent>` / `--id`, else exit 2), named by the docs as the rerun after `ambiguous`; `snapshot(rid, root, store_dir)` checks the root on the record it reads (`_check_root`) and at the gate (the record version does not include the root); `render()` removed. Tests: ambiguous `show` → `show --id` → versioned read with the returned identity; `--id` with a window name / unknown / foreign id; a relocation before the read and one between read and gate (patched registry, same record version).
- **Files affected:** `.aitask-scripts/lib/sitrep_focus.py`, `.aitask-scripts/aitask_sitrep.sh`, `tests/test_sitrep_focus.py`, `aidocs/framework/sitrep.md`

## Final Implementation Notes
- **Actual work done:** `ait sitrep focus show|read|retain|harvest|complete` in the new stdlib module `lib/sitrep_focus.py`, dispatched by `aitask_sitrep.sh focus`. The harvester gained the focus-only `--expect-sha256` / `--expect-lease` guard (`lib/sitrep_harvest.py`: `check_expected`, `check_lease`, `lease_guard`, the `Store(guard=)` hook run before every writer launch, `GuardFailure`; wrapper flag validation; the `AITASK_SITREP_HARVEST_APPLY_PAUSE_FIFO` / `_IGNORE_TERM` test seam). `frozen_sitrep` exposes `Changed`, `read_versioned` and `read_todo_states`. The aidoc gained the "Focused review of one frozen agent" section plus Components/Tests rows. `tests/test_sitrep_focus.py`: 65 tests, through the real CLI wherever possible.
- **Deviations from plan:** the lease is taken and released through a direct `aitask_agent_sessions.sh` subprocess (`_sessions`) instead of `agent_frozen_ops.store` (same verbs and exit 8). `GuardFailure` is a `HarvestFailure` subclass, re-raised by `next_sibling` so a guard failure is never swallowed there. `sitrep_harvest.receipt_base` is a public alias. The `COVERAGE` line gains `|eof` for an empty capture's eof read. A held lease is refused as `in_flight:<id>:leased`; a bad `--root` gives `FOCUS_REFUSED:root:<why>`. A `--from` offset inside a character is a range error (exit 2). The retain "store unusable" fixture is `sources` as a regular file (the writer's retain never reads `todo.md`). Review-driven additions: `show --id`, exact resolution for the versioned verbs, root re-check in the snapshot, delivery-before-credit, the digest-independent foreign-store check, bounded boundary/rendering.
- **Issues encountered:** every snapshot was first `changed_during_read` because the record version variable was overwritten by the receipt read (renamed `receipt_ver`). The long-line fixture was below the 60000-byte finding offset (raised to 6000 repetitions).
- **Key decisions:** union matching with no precedence plus an explicit exact form; the ledger and the marker live beside the capture and are invisible to `capture_harvested`, the badge and the reverse index (pinned by `GateParityTests`); the live focus process releases the lease right after the bounded group shutdown, with the group probe advisory only; the worker guard is documented as best effort for later writes after a coordinator SIGKILL.
- **Documentation review:** `aidocs/framework/sitrep.md`: level=findings:1, prose=ok, reader=not-run(untagged), claims=ok (basis: `lib/sitrep_focus.py`, `lib/sitrep_harvest.py`, `aitask_sitrep_harvest.sh`, `aitask_sitrep.sh`, `lib/agent_sessions.py`, `tests/test_sitrep_focus.py`); reviewed again after each review round. Unresolved: "the page sets no `depth` field" → left as is: aidocs contributor design docs carry no depth frontmatter; the guide's reader-level model governs the website pages. Prose fixes made in review: em dashes removed, a staged contrast rewritten, the capture kinds turned into a list.
- **Upstream defects identified:** None
- **Notes for sibling tasks:** t2416_2 (skill): the grammar is `show <agent>` / `show --id <id>` → `INSTANCE` + `CAPTURE:<sha256>|…` are the `--instance` / `--digest` every later verb takes; exit 3 (`FOCUS_STALE`) always means "restart from `show`". `ambiguous:<id>:<state>:<window>,…` → rerun with `show --id <id>`. `read` follows `CHUNK_END:<id>|next=L<n>:<off>` to `eof` (pass the cursor as `--from`); a failed delivery exits 1 and must be re-read. `retain --lines a-b` or `n@s-e` → `FOCUS_RETAINED:<id>|sources/<hex>.txt#L1-L<k>|capture=…` (retained line k = capture line a+k-1). `harvest` → `ran[|backfilled]` / `already` / `nothing_to_harvest`, `FOCUS_REFUSED:busy:<id>` while another lease is held. `complete --items c<N>,…|none` only after harvest + full coverage; `not_fully_read|missing=…` names what to read. The full wire grammar is the header of `lib/sitrep_focus.py`. t2416_3 (TUI key): the TUI should type `>a <id>` with the record id, which the skill resolves with `show --id`.
