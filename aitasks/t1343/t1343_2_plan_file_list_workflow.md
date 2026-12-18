---
priority: high
effort: high
depends: [t1343_1]
issue_type: feature
status: Ready
labels: [task_workflow, bash_scripts]
gates: [risk_evaluated]
anchor: 1343
created_at: 2026-12-18 12:45
updated_at: 2026-12-18 12:45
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

This child makes claims appear without anyone remembering to run a command: planning writes the `## Files to change` list, the commit helper records it, the Checkpoint approves it, and abort and archive clean up. It also carries the sibling-overlap check merged from t666. It unblocks t1719. It depends on child 1 (`aitask_claims.sh declare|add|restamp|clear`, `candidate_intent`); read child 1's archived plan and `aidocs/framework/file_claims.md` for the delivered interface before planning.

Note that `restamp` is specified here but implemented in `lib/file_claims.py`; if child 1 did not ship it, add it in this child.

## Key Files to Modify

- `.claude/skills/task-workflow/planning.md`: the list requirement in 6.1, the approval stamp in the Checkpoint, the sibling-overlap check in the Complexity Assessment.
- `.claude/skills/task-workflow/SKILL.md`: `restamp` on the Re-entry `IMPLEMENT` route, and the `add` rule in Step 7.
- `.claude/skills/task-workflow/plan-approved-stop.md`, `task-abort.md`.
- `.aitask-scripts/aitask_task_commit.sh`: best-effort post-commit `declare` hook.
- `.aitask-scripts/aitask_archive.sh`: remove `declared.json` only.
- `tests/test_claims_workflow.sh` (new), regenerated goldens and `remote` prerenders.
- `website/content/docs/concepts/plans.md`, `website/content/docs/concepts/locks.md`.

## Reference Files for Patterns

- `.claude/skills/task-workflow/parallel-admission.md`: where the preflight runs (Checkpoint after the Remote Drift Check, and the Re-entry `IMPLEMENT` route). The stamp must precede it.
- `.aitask-scripts/aitask_questions/projection.py` and `aitask_questions/store.py` (the verdict code near `plan_covers` / `plan_closed`).
- `.aitask-scripts/aitask_gate.sh`: `_approval_verdict`, `cmd_approval_check`, `resume-point`, `approvals-settled`.
- `tests/test_gate_codex_approvals.sh` sections 8 and 11: the fixture style and the expected verdicts.
- `aidocs/framework/skill_authoring_conventions.md` ("Regenerate goldens after any `.md.j2` or closure edit"), `aidocs/framework/stub-skill-pattern.md`, `aidocs/framework/documentation_conventions.md`.
- Other sessions had uncommitted changes in `task-workflow/SKILL.md`, `task-abort.md` and `aitask_archive.sh` on 2026-12-17. Check `git status` and the in-flight tasks before the first edit, and wait or ask if they are still dirty.

## Implementation Plan

**Files**
- `.claude/skills/task-workflow/planning.md`, `SKILL.md`, `plan-approved-stop.md`, `task-abort.md`
- `.aitask-scripts/aitask_task_commit.sh`, `.aitask-scripts/aitask_archive.sh`
- The helper allowlists are owned by child 1, which adds the script. Touch them here only if child 1 left a gap.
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

## Limits to state in the docs

- The signal starts mostly `unknown`. Today's plans have no list, and one undeclared live peer is enough to prevent `clear`.
- It shows intent, not edits. A file edited without the list or `add` is invisible until t2554_3.
- Until t1719 lands, nothing warns before implementation. `fast` keeps the preflight off until t1719 decides otherwise.
- Approval follows the plan text. Appended progress or closing notes turn a task's rows `unknown` until its next approval.
- It covers tasks on this machine's checkout. Claims made elsewhere are not visible.

## Verification Steps

- `bash tests/test_claims_workflow.sh`, `bash tests/test_gate_codex_approvals.sh`, the existing `aitask_task_commit.sh` and archive tests, `./.aitask-scripts/aitask_skill_verify.sh`, the golden tests, `shellcheck .aitask-scripts/aitask_*.sh`.
- In `website/`: `python3 check_links.py --build`.
- By hand: commit a plan with a list through `aitask_task_commit.sh`, then `./ait claims show <id>` shows the entries as `proposed`; after the Checkpoint stamp they are `approved`.
