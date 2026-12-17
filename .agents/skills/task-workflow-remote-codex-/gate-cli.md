# Gate CLI Contract (`aitask_gate.sh`)

One reference for how workflow call-sites interact with the gate CLI, so no
call-site needs per-call parsing instructions. Two verb shapes exist:

## Decision verbs — branch on the EXIT CODE, never parse output

| Verb | Exit 0 | Exit 1 |
|------|--------|--------|
| `active <task-id> <gate>` | gate is in the task's **enforced active set** | not active |
| `has-gates-field <task-id>` | the `gates:` key is present (even `[]`) | absent |
| `should-self-record <task-id> <gate>` | workflow should self-record the gate | orchestrator records it — skip |
| `recorded-pass <task-id> <gate>` | the gate's **current recorded run** is `pass` | anything else — absent, `fail`, `skip`, `pending`, `running`, `error` |
| `review-hold <task-id>` | a `review_requested` pass is recorded and no approval stands after the latest one: no `review_approved` pass after it, or one re-opened since (the **review hold**) | no request, or an approval since that still stands |
| `review-requested <task-id>` | the review request is **display-fresh**: no `review_approved` pass after it, and the current `review_requested` pass comes after the current `plan_approved` pass | anything else |

The first four are pure bash (always available — no python-availability
ambiguity). Usage errors `die` with a nonzero exit and a message on stderr.

`review-hold` and `review-requested` (t2536) read the **order** of blocks across
the whole ledger history, so they need python and degrade to exit 1 without it
— today's behaviour for the hold, and a skipped (cosmetic) display re-open for
`review-requested`. The hold withholds pick-time archival only (Step 3 Check 4,
the aitask-pick in-flight label); it ignores `plan_approved`, so it survives a
re-approved plan, an abort and any number of re-entries, and only a
`review_approved` pass recorded after the request releases it. Neither verb
confirms that a write landed: see `status` below.

`recorded-pass` is the odd one out on *what it reads*: the other three ask about
the task's declared / enforced gate **set**; `recorded-pass` asks about the
**recorded ledger** — what the workflow actually witnessed. Its strict `== pass`
predicate mirrors `resume-point`, **not** the `{pass, skip}` satisfaction rule
`archive-ready` uses: a `skip` means "not applicable", which is not an approval.
It degrades to exit 1 ("not recorded"), which is the safe direction for both of
its consumers — see `plan-approved-stop.md` and `task-abort.md`.

The **enforced active set** is the validated `active_gates` tuple when present
and intact, else the raw `gates:` field (declared intent). Validation covers
the digest halves checkable without a profile: a stale (edited `gates:`) or
corrupt (hand-edited values) tuple is ignored — fail-closed to declared intent.

## Action verbs — run once, parse ONE status line

| Verb | Output (single line) |
|------|----------------------|
| `materialize-active <task-id> --profile <file>` | `MATERIALIZED:<csv>` \| `MATERIALIZED:(empty)` \| `NOOP:unchanged` |

`materialize-active` computes `resolve(task gates:, profile default_gates) ∩
profile rendered set` and persists the four-field tuple (`active_gates`,
`active_gates_filtered`, `active_gates_profile`, `active_gates_digest`) in one
atomic write plus a path-scoped commit. It hard-fails (nonzero, nothing
written) without a readable profile or compute backend — the raw-`gates:`
fallback then governs. Idempotent: unchanged inputs → `NOOP:unchanged`, zero
file diff, no commit.

### Guarded append — `append --only-if-archived-by <commit>`

`aitask_gate.sh append --only-if-archived-by <commit> <task-id> <gate> <status>
[k=v ...]` (and the same flag on `aitask_gate_record.sh`) is the workflow-end
record's writer, and it records only `workflow_done pass` (any other gate or
status is refused: this path has no attended-approval check). It appends one
block only to the task's **loose archived** file, only when that path is clean
(its index entry and worktree file equal `HEAD`'s, file mode included), and only when the file is
still `status: Done` with the `archival_id` that `<commit>`'s copy carries; the note `archival:<id>` is generated (a
caller `note=` is refused). It never creates, rewrites or truncates the file.
One status line, always exit 0:

| Output | Meaning |
|--------|---------|
| `GATE_APPENDED:<path>\|<blob>` | one block appended; `<blob>` is the git blob the file must hash to |
| `GATE_APPEND_SKIPPED:<reason>` | nothing written (`not_archived`, `commit_unreadable`, `no_archival_id`, `stale_archival`, `target_dirty`, `not_done`, `target_moved`, `target_replaced`, `not_append_only`, `no_python`, ...) |
| `GATE_APPEND_INCOMPLETE:<reason>` | a write was attempted and may be partial; readers reject a partial block |

The recorder then commits the file only when it still hashes to `<blob>`, and
otherwise prints `GATE_RECORD_UNCOMMITTED:<reason>` and leaves the worktree as
it is. The one caller (`workflow-end.md`) ignores all of this output.

## Introspection verbs — display, not decisions

| Verb | Shows |
|------|-------|
| `list <task-id>` | the DECLARED set (`gates:` intent) + registry metadata |
| `active-gates-status <task-id> --profile <file>` | first line `ABSENT` \| `FRESH` \| `STALE:<stamped>-><current>`; then the stored tuple as `ACTIVE:`/`FILTERED:`/`PROFILE:` lines |
| `effective-gates <task-id> [--profile <file>]` | the pre-ceiling resolve (task `gates:` else profile `default_gates`), one per line — debug only |
| `status <task-id>` | one `<gate>: <status> (attempt N, run <id>)` line per gate — the current run, derived in bash |

`list` = declared intent; `active-gates-status` = enforced set + freshness.
Never branch workflow behavior on introspection output — use the decision
verbs above. **One sanctioned exception:** Step 8 confirms its own
`review_requested` write landed by reading the `review_requested:` line of
`status` before and after the write — it landed iff the after-line reads `pass`
with an `attempt` greater than before (attempts are auto-numbered for every
terminal block, so a landed `pass` always raises it). `aitask_gate_record.sh`
exits 0 even when its append fails, so its exit status cannot answer that.
