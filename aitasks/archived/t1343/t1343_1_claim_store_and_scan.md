---
priority: high
risk_code_health: low
risk_goal_achievement: medium
effort: high
depends: []
issue_type: feature
status: Done
labels: [task_workflow, bash_scripts]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1343
implemented_with: claudecode/opus5_5
created_at: 2026-12-18 12:45
updated_at: 2026-12-22 08:58
completed_at: 2026-12-22 08:58
archival_id: arc_8a81dd2557be534d
---

## Context

Many agents edit one shared checkout. `git status` shows that a file is dirty, never which task dirtied it. Parent t1343 adds an advisory signal: each running task declares the files it will edit, a scan compares the declarations, and minimonitor shows the result. Nothing in this feature blocks, sends keys or stops an agent.

The approved parent design is `aiplans/p1343_parallel_agent_file_conflict_advisory.md`. Read it first: it holds the measurements, the user decisions and the review concerns this child must honour. Decisions that bind every child:

- Declarations come only from a `## Files to change` list in the plan. Plan prose never creates a claim (measured: t1925's plan resolved 5 of 51 prose path tokens).
- Claims live in a separate, gitignored store under `.aitask-gates/<task_id>/claims/` in the main checkout.
- The warning before implementation belongs to t1719, not to this parent.
- No claim before plan approval, no LLM adjudication, no widening from `git status`.
- The scan must not call the slow probes: the gate probe took 5.0 s and the git history map 6.7 s, while locks, status and liveness took about 0.25 s together. About 90 minimonitor processes run on one machine, so they share one scan snapshot.

### This child

This child is the foundation: the list parser, the claim store, the read interface, the scan and the `ait claims` command. It changes no workflow text and no TUI. Children 2 and 3 depend on it, and so do t2554_3 (which writes observed-edit records through the shared `update_json` helper and reads through `claims_for_path`) and t1719.

## Key Files to Modify

- `.aitask-scripts/lib/file_claims.py` (new): parser, store, reader, scan.
- `.aitask-scripts/aitask_claims.sh` (new): resolves the main checkout root and calls the module.
- `.aitask-scripts/aitask_questions/projection.py`: expose the checkbox normalization as one public function that `plan_covers` also calls.
- `ait`: dispatch and help for `claims`.
- `tests/test_file_claims.py`, `tests/test_claims_cli.sh` (new).
- `aidocs/framework/file_claims.md` (new) and a pointer in `CLAUDE.md`.
- The helper-script allowlists named in `aidocs/framework/aitasks_extension_points.md`, for the new helper. Other sessions had uncommitted changes in those files on 2026-12-17: check `git status` first, and wait or ask if they are still dirty.

## Reference Files for Patterns

- `.aitask-scripts/lib/parallel_admission_collect.py`: `probe_lock_source`, `probe_status_source`, `classify_liveness`, `resolve_corpora`. Do not call `probe_gate_source` or `_batch_map`.
- `.aitask-scripts/lib/parallel_admission.py`: `tier()`, `MAX_CLAIM_AGE_S`, and the percent-encoding of paths in output lines.
- `.aitask-scripts/lib/plan_paths.py`: the existing path grammar and `classify`.
- `.aitask-scripts/lib/relations_spool.py`: the `fcntl.flock` precedent.
- `.aitask-scripts/lib/data_symlinks.sh`: `ait_main_worktree_root --same-repo`.
- `.aitask-scripts/aitask_questions/projection.py`: `_CHECKBOX_RE`, `plan_covers`, `plan_closed`.
- `.aitask-scripts/lib/workflow_phase.py`: `phase_from_ledger_text`.
- `aidocs/framework/shell_conventions.md` and `aidocs/framework/aitasks_extension_points.md` for the new helper script.

## Implementation Plan

**Files**
- `.aitask-scripts/lib/file_claims.py` (new): parser, store, reader, scan
- `.aitask-scripts/aitask_claims.sh` (new): resolves the root, calls the module
- `ait` (dispatch and help)
- `tests/test_file_claims.py`, `tests/test_claims_cli.sh` (new)
- `aidocs/framework/file_claims.md` (new) and a pointer in `CLAUDE.md`

**1. The list in a plan**

```markdown
## Files to change
- `docs/user guide.md`
- `lib/new_helper.py` (new)
- `tests/golden/skills/` (everything below it)
```

- Each bullet's first code span is the literal path, so spaces survive. Text after it is ignored. Fenced blocks are ignored.
- A trailing `/` claims the subtree. `- none` declares that nothing will change.
- Paths are checked against `parallel_admission_collect.resolve_corpora` (code and task-data branches). An untracked path needs `(new)`. Otherwise it is stored as `unresolved` and the claim is `partial`.
- Absolute paths, `..`, or two such sections make the claim `malformed`.

**2. The store**: `<main checkout>/.aitask-gates/<task_id>/claims/declared.json`

- Root from `ait_main_worktree_root --same-repo`. If it cannot be resolved, refuse. Refuse symlinks that leave the store.
- Fields: schema version, task, plan path, digest of the section, `planned_worktree` (the plan header's value or null), written time, approved time, `approved_plan_digest`, and entries of `{path, kind: file|subtree, state: approved|proposed}`.
- `planned_worktree` is intent only, kept for t1344. It never identifies where an edit landed.
- Each entry also has `origin: plan|runtime`.
- `declare <id>` re-reads the plan. Paths already approved stay approved while listed. New paths are `proposed`. It never sets or changes `approved_plan_digest`.
- `declare <id> --approved` approves the current plan list and records `approved_plan_digest`: the SHA-256 of the whole plan file after the checkbox normalization `plan-bookkeeping/v2` uses. Expose that normalization from `aitask_questions/projection.py` as one public function that `plan_covers` also calls, so there is one rule.
- `clear <id>` removes the file.
- `add <id> <path>...` records a file the implementation needs beyond the approved list, as `proposed` with `origin: runtime`. It never touches the plan. Runtime entries survive later `declare` calls until `clear`, and become `plan` entries if a formally revised plan lists them.
- One helper, `update_json(task_id, name, fn)`, does a bounded `flock`, read, change and atomic rename. It never replaces an unreadable file with an empty one. t2554_3 uses it for its own files under `claims/`.
- **Checkout key.** Every record written or read through the shared helper carries `checkout`: the canonical, verified root of the checkout inside this repository, or the literal `unknown`. The caller supplies it. The store checks only its shape, keeps it unchanged, and keys on it, so the same relative path under two checkouts stays two records. This task adds no destination detection, checkout roles or worktree-aware verdicts: t2554_3 resolves real destinations, t1344 interprets them. Declarations carry `checkout: unknown`.
- No process id is stored. Liveness comes from the task lock, which already holds pid, start time and host.

**3. Reading**

- `read_claim(task)` returns `declared`, `partial`, `absent`, `stale` (the plan section no longer matches the digest), `malformed` or `unreadable`. Only `declared` can support a clear result. Reading never writes.
- **Approval is bound to the plan text.** On read, the current plan's normalized digest is compared with `approved_plan_digest`. If they differ, or no digest was recorded, every entry reads as `proposed` with reason `approval_unverified`, so the task can only be `unknown`. Ticking checkboxes keeps approval. Any other edit, including appended notes, drops it until the next approval. The comparison reads one local file and asks no approval service.
- `candidate_intent(plan_file, task_id=None)` parses and validates the list straight from a plan file and returns the same entry shape. It is for a task judging its own plan (t1719's preflight), so plan entries never depend on the store. With `task_id` it also merges that task's runtime `add` entries from the store, as `proposed` with `origin: runtime`. A resumed task therefore still sees a file it added before pausing.
- **What a proposed entry can do.** An intersection that rests on a `proposed` entry on either side is a possible overlap: it prints `PAIR:…|proposed|…` and is shown to the user. By itself it can only prevent `clear`, giving `unknown`. It never produces `overlap`, never removes one that an approved intersection established, and for t1719 it may be a caveat but never grades `CONFLICT`.
- `claims_for_path(path, checkout=None)` rows carry their `checkout` key.
- `claims_for_path(path)` returns evidence rows with a `kind` field. Only `declared` exists now. t2554_3 adds `observed`. Neither kind changes the other.

**4. Scan**

- Tasks: `probe_lock_source` and `probe_status_source`, without a fetch. Liveness: `classify_liveness`. Age rule: `parallel_admission.tier` (a dead holder is excluded, a claim older than 14 days is advisory, unknown liveness stays in).
- Phase: `workflow_phase.phase_from_ledger_text` on the task file. Do not call `aitask_query_files.sh inflight`.
- A failed probe makes every verdict `unknown`.

Verdicts are decided per task, in this order, on a valid scan:

| Order | Verdict | When |
| --- | --- | --- |
| 1 | `overlap` | The task has at least one approved entry that intersects an approved entry of a peer. |
| 2 | `clear` | Own claim is `declared` and approved, every live peer's is too, and nothing intersects, approved or proposed. |
| 3 | `unknown` | Everything else. The reason is given. |

- **A confirmed overlap wins.** Possible intersections, undeclared peers and unverified approvals elsewhere never lower an `overlap` to `unknown`. Only an invalid or expired scan does.
- Every intersection gets its own `PAIR:` line, approved or proposed, whatever the task's verdict. A task that is `overlap` keeps its proposed `PAIR:` lines and their caveats.

Output lines, with paths percent-encoded as in the admission checker:

```text
TASK:<id>|<verdict>|<phase>|<claim state>|<liveness>|<planned worktree or ->|<reason>
PAIR:<a>|<b>|<approved or proposed>|<path>
UNCLAIMED:<path>          dirty, claimed by no running task
SCAN:<ok or degraded>|<time>|<reason>
```

- `ait claims scan [--max-age N]`: with `--max-age`, print the shared snapshot `.aitask-gates/.claims-scan` if it was generated less than N seconds ago. Otherwise one caller refreshes it under a non-blocking lock, with a bounded run time.
- **An expired snapshot shows nothing.** A caller that cannot refresh (lock busy, or the refresh failed) gets `SCAN:expired|<generation time>|<reason>` and every `TASK:` line as `unknown` with reason `snapshot_expired`. No `clear` or `overlap` from an expired snapshot is ever printed.
- Age is always measured from the snapshot's own generation time, stored in the file. Rewriting, copying or caching it never resets that time.
- `ait claims show <id>` and `ait claims path <path>` are for people.

**5. Tests**
- Parser: spaces, `(new)`, subtree, `none`, fences, duplicates, traversal. From the shared t2554 example: claiming `docs/user guide.md` makes no claim on `guide.md`, and `docs/context.md` in prose makes none.
- Store: two concurrent writers both survive, a corrupt file is kept, and a linked worktree writes to the main checkout.
- Mixed precedence: A and B both have `shared.py` approved, and A has `extra.py` proposed against B's approved `extra.py`. Both must be `overlap`, with `PAIR:A|B|approved|shared.py` and `PAIR:A|B|proposed|extra.py` both printed. Three-peer variant: move the approved `extra.py` claim from B to C, so A and B are approved on `shared.py` only, C is approved on `extra.py` only, and A has `extra.py` proposed. A and B stay `overlap`, C is `unknown` (its only intersection is the possible one with A), and `PAIR:A|C|proposed|extra.py` is printed. There is no B-C pair.
- Scan: every verdict row above. An undeclared live peer blocks `clear`. A dead holder is excluded, while unknown liveness is kept (negative control). A failed probe is never `clear`.
- Snapshot: a snapshot that says `clear` expires, a new overlapping claim is added, and the refresh lock is held by another process. The caller must get `unknown`, never the old `clear`. Also: a stalled lock holder, and a re-read that must keep the original generation time.
- `add`: entries survive `declare`, and are promoted when the plan lists them.
- Resumed candidate, end to end: task A is approved, runs `add` for file X and pauses. Task B then gets X approved. `candidate_intent(A's plan, A)` must include X as `proposed`, the scan must print `PAIR:A|B|proposed|X`, and A's verdict must be `unknown`. Without `task_id` X is absent (control).
- Approval digest: the same list with changed plan text reads `approval_unverified`. Ticked checkboxes stay approved. A plain `declare` after the text change keeps the old digest and stays unverified. A claim with no digest is unverified.
- Checkout key: two records for the same relative path under two supplied keys are both kept and both returned, each with its key. `unknown` is kept as `unknown`. A malformed key is refused.
- Speed: 15 live tasks in under 1 s, with a check that the two slow probes are never called.

## Limits to state in the docs

- The signal starts mostly `unknown`. Today's plans have no list, and one undeclared live peer is enough to prevent `clear`.
- It shows intent, not edits. A file edited without the list or `add` is invisible until t2554_3.
- Until t1719 lands, nothing warns before implementation. `fast` keeps the preflight off until t1719 decides otherwise.
- Approval follows the plan text. Appended progress or closing notes turn a task's rows `unknown` until its next approval.
- It covers tasks on this machine's checkout. Claims made elsewhere are not visible.

## Verification Steps

- `bash tests/run_all_python_tests.sh --test-dir tests` restricted as needed, or run `tests/test_file_claims.py` directly; `bash tests/test_claims_cli.sh`; `bash tests/test_gate_codex_approvals.sh` (the projection refactor must not change it); `shellcheck .aitask-scripts/aitask_claims.sh`.
- On the real repository: `./ait claims scan` finishes in under 1 s and prints one `TASK:` line per locked task and a `SCAN:` line. Expect mostly `unknown`, since today's plans carry no list.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-21T15:16:14Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-21T16:13:13Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-22T06:33:25Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-22T06:58:48Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:e81f9d66d854938e

> **✅ gate:risk_evaluated** run=2026-12-22T06:58:48Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/1343_1/risk_evaluated_2026-12-22T06:58:48Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-22T07:00:16Z status=pass attempt=1 type=human
>
> Note: archival:arc_8a81dd2557be534d
