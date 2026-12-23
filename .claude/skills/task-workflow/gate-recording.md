# Gate Recording Procedure

Records a workflow checkpoint into the task's **gate ledger** (the append-only
`## Gate Runs` section in the task file) and persists it so the gate state is
visible from every PC. This is the attended-mode seed of the gate framework:
the existing interactive approval (ExitPlanMode / AskUserQuestion) is unchanged
— its outcome IS the gate signal, and this procedure just *witnesses* it.

Invoked only when the active profile sets `record_gates: true` — every call-site
of **this procedure** is wrapped in that Jinja guard, so it never runs for
profiles that have not opted in. There are exactly two files with such call
sites:

- `SKILL.md` — Step 7 (`plan_approved`, and the conditional `risk_evaluated`),
  Step 8 (`review_requested`, `review_approved`), Step 9 (`build_verified`,
  `merge_approved`).
- `plan-approved-stop.md` — the deferred `plan_approved` shared by both
  approved-plan stop branches.

**`planning.md` and `remote-drift-check.md` do NOT call this procedure and must
not carry a guard.** Their "Approve and stop here" / "Stop and re-verify plan"
branches delegate, unguarded, to the **Approved-Plan Stop Sequence**
(`plan-approved-stop.md`), which owns the guard once on their behalf. That
delegation is the whole point of the extraction (t1380): the recording lives in
exactly one place, so neither branch can drop it or double-guard it. Do not add
a `record_gates` conditional at either reference.

> **Recording is gated on `record_gates` ALONE.** It is *not* gated on the gate
> name appearing in the task's `gates:` / `active_gates` set. A task that
> declares no gates at all still gets `plan_approved` / `review_approved` /
> `merge_approved` recorded under a recording profile — the ledger is a record
> of what the workflow witnessed, which is why `resume_point()` can key off it
> without consulting the declared set. (The one exception is the conditional
> `risk_evaluated` self-record described below, which is about avoiding a
> *double*-record, not about eligibility.)

> **Deliberate non-guarded paths (t1380, t2536).** `task-abort.md` re-opens a
> previously recorded `plan_approved` by calling `aitask_gate_record.sh`
> **directly**, conditioned on `aitask_gate.sh recorded-pass` rather than on
> `record_gates`. Do **not** "fix" that by routing it through this procedure or
> wrapping it in the Jinja guard: a task recorded under `fast` can be aborted
> under `default`, and the guard would render the demotion away in exactly the
> case where a stale approval exists. It invalidates an existing entry rather
> than recording a new checkpoint, and being conditional on that entry existing
> already makes it a no-op wherever nothing was ever recorded.
>
> The review cycle (t2536) adds four more of the same shape, each a direct
> `aitask_gate_record.sh` call with a **non-pass** status, conditioned on the
> ledger and never on `record_gates`: `task-abort.md` also re-opens a recorded
> `review_approved`; `SKILL.md` Step 8 re-opens an earlier cycle's
> `review_approved` at its top; Re-entry Routing's `IMPLEMENT` route re-opens a
> display-fresh `review_requested` (`pending`); its `POSTIMPL` route repairs an
> approval that predates the latest request. Because the recorder is
> best-effort and exits 0 even when its append fails, every one of them that a
> later step depends on re-reads the ledger through a decision verb instead of
> trusting the exit status.
>
> `integration-child.md` adds one pair. Before a plan header is rewritten it
> records `plan_approved pending`, also when a non-recording profile left no pass
> to re-open; after the renewed approval it records the `pass`, only where that
> `pending` stands.

> **`review_requested` is an observation (t2536).** Step 8 records it once per
> session, immediately before the approval question, and confirms the write
> landed by comparing the `review_requested:` line of `aitask_gate.sh status`
> before and after (a landed `pass` always raises its `attempt`). It is not a
> sign-off: it is excluded from every gate count (`gate_ledger.OBSERVATION_GATES`)
> and never moves `resume-point`. Two predicates read it: the **review hold**
> (`aitask_gate.sh review-hold` — a request with no standing approval after it,
> none recorded or one re-opened since, withholds pick-time archival) and **display freshness**
> (`aitask_gate.sh review-requested` — the monitors' REVIEW phase).

> **`workflow_done` is an observation recorded outside this procedure.** The
> last command of `workflow-end.md`'s `## Complete` path appends it through
> `aitask_gate_record.sh --only-if-archived-by <commit>` under **every**
> profile, never through this procedure and never behind the `record_gates`
> guard: the monitors' blue DONE badge must not depend on the profile that
> ran. It is append-only and best-effort, bound to the task's `archival_id`,
> excluded from every gate count (`gate_ledger.OBSERVATION_GATES`), and never
> read by `resume-point` or `archive-ready`. Do not route it through this
> procedure or declare it in a task's `gates:`.

> **`risk_evaluated` is conditional (t635_14).** The Step-7 `risk_evaluated`
> self-record additionally fires **only when the task does not literally declare
> the gate** (checked via `aitask_gate.sh should-self-record <task_id>
> risk_evaluated`). For a task that *declares* `risk_evaluated` in `gates:`, the
> Step-9 gate orchestrator records it instead — self-recording here too would
> double-record. The other checkpoints (`plan_approved`, `review_approved`,
> `merge_approved`) are human gates the orchestrator never records, so they have
> no such guard.
>
> **Dual transport (t635_15).** `review_approved` / `merge_approved` carry an
> async `signal: file-touch` transport in `gates.yaml`. In an **attended**
> session this procedure records the pass directly from the interactive approval
> (the transport is unused). In the **headless/remote** lane the same gate pends
> until a human signs via `ait gate pass <task-id> <gate>` and the orchestrator
> observes it. One gate definition, two transports — attended recording here is
> unchanged.

## Inputs (from the calling context)

| Variable | Description |
|----------|-------------|
| `task_id` | The task being worked (`16` or `16_2`). |
| `gate_name` | One of the registered checkpoint gates: `plan_approved`, `risk_evaluated`, `build_verified`, `review_requested`, `review_approved`, `merge_approved`. |
| `status` | The checkpoint outcome: `pass` \| `fail` \| `skip`. |
| `fields` | Optional extra `k=v` fields. `type=human` for approvals (plan/review/merge), `type=machine` for verifications (risk/build); `verifier=<cmd>` and `note=<text>` where useful. |

## Procedure

Run (best-effort — a recording failure must never block the workflow):

```bash
./.aitask-scripts/aitask_gate_record.sh <task_id> <gate_name> <status> [k=v ...]
```

The script appends the gate-run block via `aitask_gate.sh`, commits the single
task file **path-scoped** (`ait: Record <gate_name> gate for t<task_id>`), and
best-effort pushes to the data branch. It always exits 0. Do **not** add a
separate commit for the recording — the script handles persistence.
