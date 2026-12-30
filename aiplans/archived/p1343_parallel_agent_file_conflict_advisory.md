---
Task: t1343_parallel_agent_file_conflict_advisory.md
Base branch: main
Output branch: main
plan_verified: []
---

# t1343: declared file claims and an overlap signal for parallel agents

## Context

Many agents edit one shared checkout. `git status` shows that a file is dirty, never which task dirtied it, so two agents find out they share a file after time is lost. This task adds an advisory answer: each running task declares the files it will edit, a scan compares declarations, and minimonitor shows the result.

What changed since the task was written (2026-07-29):

| Finding (measured 2026-12-17) | Consequence |
| --- | --- |
| The path extractor is already shared (`lib/plan_paths.py`), and an admission checker exists (`lib/parallel_admission*.py`). | Reuse them. No hoisting work left. |
| Plan prose is weak evidence. t1925's plan resolves 5 of 51 path tokens because it writes `lib/x.py` for `.aitask-scripts/lib/x.py`. Earlier precision was about 0.41. | Plans get an explicit file list. Prose never creates a claim. |
| One admission check took 13.3 s. The gate probe is 5.0 s and the git history map 6.7 s. Locks, status and liveness take about 0.25 s together. | The scan uses only the cheap probes. |
| About 90 processes match `minimonitor_app` on this machine. | Monitors share one scan result instead of scanning separately. |
| A preflight already runs at the planning checkpoint, and t1719 will move it onto these claims. | No second check there. |

### Decisions (user, 2026-12-17)

1. Declarations come from a `## Files to change` list in the plan.
2. They are copied into a separate, gitignored claim store.
3. The warning before implementation is left to t1719. This replaces the "Peer Conflict Check" acceptance criterion.
4. Split into three children.

### Settled here

- No early claim before plan approval, and no LLM adjudication in this version.
- No widening of claims from `git status`: dirt does not identify a writer. This replaces "refreshed at pre-commit". Claims refresh whenever the plan is committed.
- Minimonitor only. `ait monitor` can follow once the mark proves useful.
- Ungated tasks take part fully. Their phase shows as `unknown`.

## Deliverable of this parent

Three child tasks with plans, then the coordination updates. The parent changes no code.

| Child | Depends on | Delivers |
| --- | --- | --- |
| `claim_store_and_scan` | none | List parser, store, read interface, scan, `ait claims`. Unblocks t2554_3. |
| `plan_file_list_workflow` | child 1 | Planning writes the list, claims are recorded and approved automatically, sibling-overlap check from t666. Unblocks t1719. |
| `minimonitor_overlap_mark` | child 1 | Row mark, bar counter, detail view. |

Children 2 and 3 are independent, so create child 3 without the automatic sibling dependency.

---

## Child 1: claim store and scan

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

## Child 2: planning workflow

**Files**
- `.claude/skills/task-workflow/planning.md`, `SKILL.md`, `plan-approved-stop.md`, `task-abort.md`
- `.aitask-scripts/aitask_task_commit.sh`, `.aitask-scripts/aitask_archive.sh`
- The five helper allowlists in `aidocs/framework/aitasks_extension_points.md`
- `tests/test_claims_workflow.sh` (new), regenerated goldens and `remote` prerenders
- `website/content/docs/concepts/plans.md`, `website/content/docs/concepts/locks.md`

**Steps**
1. `planning.md` §6.1: every plan that will be implemented carries `## Files to change`, with exact repository paths. A parent that only splits into children omits it.
2. `aitask_task_commit.sh`: after a successful commit that includes an active plan, run `declare` for its task. This one hook covers all agents, revisions and child plans. It is best effort, writes only to stderr, leaves the stdout contract and exit status alone, and is skipped when the helper is missing (test scaffolds).
3. **Approval happens at the Checkpoint, before the checks that read it.** Run `declare <id> --approved`:
   - in `planning.md`'s Checkpoint, when the user picks "Start implementation" or "Approve and stop here" and on the profile's `start_implementation` route. It runs before the Remote Drift Check and the Parallel-Admission Preflight, so peers and the preflight see approved intent;
   - in `SKILL.md` Re-entry Routing's `IMPLEMENT` route, before its drift check and preflight, run `aitask_claims.sh restamp <id>`. It approves the current text only when the standing approval is verified against the plan's bytes: `aitask_gate.sh approval-check <id> plan_approved` prints `APPROVAL:FRESH` or `BOOKKEEPING`. `APPROVAL:PROFILE` does not count: `_approval_verdict` only checks that the profile still pre-answers the gate and never looks at the plan text. In every other case, including profile-recorded approvals and sessions where the check has no evidence, it runs a plain `declare` and keeps the recorded digest. A profile that pre-answers the Checkpoint still stamps normally there, because that is a fresh approval decision about the current text. A resumed plan that changed since approval therefore reads `approval_unverified`. A task approved before this feature stays unverified until its next formal approval.
   - Never behind `record_gates`, or other profiles would have no approved claims.
   - Step 7 does not stamp again.
4. **Unexpected files never edit the approved plan.** `plan_covers` in `aitask_questions/projection.py` (`plan-bookkeeping/v2`) allows only checkbox changes, and `plan_closed` (`plan-closing-notes/v1`) needs the approved text intact. A changed list would void a Codex approval and block archival. So, in Step 7's "Follow the approved plan":
   - before editing an unlisted file, run `aitask_claims.sh add <id> <path>`. It shows to peers as `proposed`;
   - at Step 8, list the added files under `## Final Implementation Notes`, which the closing rule accepts;
   - the plan's list changes only through "Revise plan" at the Checkpoint, which is followed by a new approval.
5. Cleanup: `task-abort.md` runs `clear`. `aitask_archive.sh` removes `declared.json` only, leaving other evidence for t2554_3. A failure there never fails the archive.
6. **Sibling-overlap check (from t666)**, in the Complexity Assessment before children are designed: list tasks sharing labels or component names, read the child files of likely parents, then drop a redundant child, or defer to the other task with `depends:` and say so in Context. Keep an overlapping child only when it adds protection the other fix lacks. Use t650 and t653 as the example.

**Tests**
- Hook on a plan, task-only, archived-plan and failed commit, with unchanged stdout.
- **Checkpoint order, fresh task:** run the Checkpoint's actual command sequence against a peer with an approved claim on the same file. Before the preflight's call site the scan must print `PAIR:…|approved|…`, and `candidate_intent` must return the list. Repeat on the Re-entry `IMPLEMENT` route with no prior claim. Assert the rendered skill text places the stamp before both checks in all three profiles.
- **Unexpected file, real Codex checks**, in the style of `tests/test_gate_codex_approvals.sh` section 8. Assert on printed verdicts, never on `approval-check`'s exit status, which is 0 even for stale evidence.
  - Approve through the attended-approval store, tick a checkbox, run `add`, edit that file. Expect `APPROVAL:FRESH` or `APPROVAL:BOOKKEEPING`, `resume-point` = `IMPLEMENT`, and a plan identical apart from checkboxes.
  - Append `## Final Implementation Notes` listing the added file. Expect `APPROVAL:NOTES`, `resume-point` = `PLAN` before a review approval is recorded and `POSTIMPL` after one, and `approvals-settled` reporting settled.
  - Negative control: edit the plan's list instead. Expect `APPROVAL:STALE` and `resume-point` = `PLAN`.
- `restamp`: a verified standing approval establishes a new digest; an unverified session with a changed plan keeps the old digest and reads `approval_unverified`.
- `restamp` under a profile-recorded approval (`APPROVAL:PROFILE`): with an unchanged plan the claim stays approved on its original digest; with a changed plan the digest is not replaced and the claim reads `approval_unverified`. The initial Checkpoint under that profile still stamps.
- Approval with and without `record_gates`; abort and archive cleanup; then `aitask_skill_verify.sh` and the golden tests.

## Child 3: minimonitor mark

**Files**
- `.aitask-scripts/monitor/claims_summary.py` (new), modelled on `desync_summary.py`
- `.aitask-scripts/monitor/minimonitor_app.py`, `minimonitor_keys.py`, `monitor_shared.py`
- `tests/test_minimonitor_claims_mark.py` (new), `tests/test_minimonitor_row_budget.py`
- `website/content/docs/tuis/minimonitor/how-to.md`, `reference.md`

**Steps**
1. Reader: async only, one entry per project root. Read the snapshot file directly and start `ait claims scan --max-age 30` only when it is old. Keep the snapshot's generation time with the cached value and judge expiry from it at render time, so a row turns `~` when the data passes 30 s even if no refresh arrives. Errors, timeouts and `SCAN:expired` give `unknown` for every row.
2. Row mark after the compare-mode glyph, always present on live agent rows: `⇄` red for overlap, `·` green for clear, `~` dim for unknown. Shapes differ, so colour is not needed. Parked and frozen rows get none.
3. Width: the mark costs 2 cells. The widest prefix goes from 9 to 11, which leaves exactly the 12-cell name floor at width 40. Update the budget comment. If the prefix has grown by then, follow the recorded rule and shorten the status, never add a row.
4. Session bar: `N⇄` when N is above zero, counted from the same data as the rows.
5. Key `w` opens a detail view for the followed agent: shared paths with each task's phase and liveness, possible overlaps, and peers that declared nothing. `w` was free on 2026-12-17. Recheck.
6. Wording: "no declared overlap", never "safe". Nothing here changes a task, sends keys or stops an agent.

**Tests**: rendered text (`widget.render().plain`) for all three states; a planning agent without a claim is `~`, never `·`; two projects do not mix; a slow or failing scan does not block the refresh; a row shown as `·` turns `~` once its snapshot expires with the refresh lock held elsewhere, while a new overlap exists; name floor at width 40; counter matches rows.

---

## Coordination

After creating the children:
- **t2554_3**: change its dependency on t1343 to child 1. Send a note naming `update_json`, `claims_for_path` and the `claims/` directory, and proposing the checkout-key contract for it to confirm: observation records carry a canonical verified checkout root inside the shared repository namespace, or `unknown`; t2554_3 resolves it with the existing Git and `lib/data_symlinks.sh` helpers; the store only preserves it.
- **t1719**: depend on children 1 and 2. Send a note stating what it owns:
  - the only pre-implementation warning, so it should follow directly;
  - reading the candidate through `candidate_intent(plan_file, task_id)` and peers through the store, on both the fresh Checkpoint and the Re-entry route, with proposed overlaps as caveats only;
  - the decision whether to turn advisory warnings on in `fast`, which sets `parallel_admission: "off"` today, and the measurement that justifies it;
  - a test that takes a fresh overlapping candidate through the real preflight and gets the overlap reported.
- **t1344**: send a note that declarations carry `planned_worktree` (intent) and records carry a `checkout` key, and that version 1 gives no worktree-aware verdict.

**Files in use now.** Other sessions have uncommitted changes in `task-workflow/SKILL.md`, `task-abort.md`, `aitask_archive.sh`, `minimonitor_app.py`, `minimonitor_keys.py`, `monitor_shared.py` and all allowlist files. Child 1 avoids all of them. Children 2 and 3 must check `git status` and the in-flight tasks before their first edit, and wait or ask if those files are still dirty.

## Review concerns addressed (2026-12-18)

| Concern | Verified | Change |
| --- | --- | --- |
| Editing the plan's list mid-implementation voids approval | Yes: `plan_covers` and `plan_closed` | Runtime `add` verb; plan untouched; Codex approval test |
| Preflight runs before approval was stamped | Yes: Checkpoint precedes Step 7 | Stamp at the Checkpoint and on re-entry; `candidate_intent`; t1719 duties named |
| Expired snapshot could keep showing `clear` | Yes: no rule existed | Expired means `unknown`; generation time kept; contention tests |
| Same list, rewritten plan stays approved | Yes: approval followed the list only | Full-plan digest at approval; mismatch reads unverified; `restamp` |
| Resumed candidate misses its runtime additions | Yes: by construction | `candidate_intent` merges them as proposed; outcome defined; end-to-end test |
| `Worktree:` header is not an edit destination | Yes: it records intent | Checkout-key contract, preserved and tested; header renamed `planned_worktree` |
| Codex test asserted "still pass" after closing notes | Yes: existing test expects `NOTES` and `PLAN` | Stage-specific verdict assertions |
| `restamp` trusted `APPROVAL:PROFILE` | Yes: that verdict never reads the plan | Only `FRESH` and `BOOKKEEPING` restamp; profile tests |
| Approved and proposed intersections conflicted | Yes: rules contradicted | Ordered verdicts, confirmed overlap wins, pairs printed independently |
| Final check expected clear after an unapproved edit | Yes: digest rule makes it unknown | Three-step sequence |
| Three-peer fixture gave B and C an approved overlap | Yes: C would be `overlap` | Approved `extra.py` moved from B to C |

## Limits to state in the docs

- The signal starts mostly `unknown`. Today's plans have no list, and one undeclared live peer is enough to prevent `clear`.
- It shows intent, not edits. A file edited without the list or `add` is invisible until t2554_3.
- Until t1719 lands, nothing warns before implementation. `fast` keeps the preflight off until t1719 decides otherwise.
- Approval follows the plan text. Appended progress or closing notes turn a task's rows `unknown` until its next approval.
- It covers tasks on this machine's checkout. Claims made elsewhere are not visible.

## Steps after approval

1. Create the three children with full descriptions, and set the dependencies above.
2. Return the parent to Ready, release its lock, write the three child plans and commit them together.
3. Make the coordination updates.
4. Offer the manual-verification sibling, then the child checkpoint.
5. Each child ends with task-workflow Step 9 (Post-Implementation). The parent archives with its last child.

## Verification

- `./ait ls -v --children 1343 99` shows three children. Child 1 is unblocked, and children 2 and 3 depend only on it.
- All three child plans are tracked, and the parent is Ready and unlocked.
- t2554_3 and t1719 show the new dependencies, and all three notes report `NOTE_APPENDED:`.
- End to end, after child 3, with no other overlapping or unverified live peers:
  1. Two live tasks list the same file and get approved. Both rows show `⇄`, the bar shows `2⇄`, and `w` names the file.
  2. Remove the file from one plan and commit, without approval. That task's row turns `~` (approval unverified), and the other's turns `~` too, because a live peer is now unverified.
  3. Approve the revised plan through the Checkpoint. After the next successful refresh both rows show `·`.

## Risk

This covers the parent split only. Each child's plan is risk-evaluated when it is picked.

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.
