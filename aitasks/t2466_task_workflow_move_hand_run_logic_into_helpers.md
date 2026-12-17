---
priority: medium
effort: high
depends: []
issue_type: enhancement
status: Ready
labels: [task-workflow, skills, bash_scripts]
anchor: 2464
created_at: 2026-12-09 09:13
updated_at: 2026-12-09 09:13
---

## Goal

Move deterministic procedures the agent currently executes by hand from
`task-workflow` prose into helper verbs. The article's rule is "hard limits go
into tools": a boundary that only holds if the model performs a shell sequence
correctly, every time, is weaker than one the script enforces — and each one
also costs prompt words on every run.

## Candidates found (SKILL.md unless noted)

1. **Pick pre-checks, lines 35–162 (1,863 words).** Eight checks, up to seven
   separate helper calls before any work (`query_files plan-file`,
   `archived-children`, `gate archive-ready`, `gate resume-point`,
   `query_files inbox`, `premise_stale check`, `relations related-work`). One
   verb that emits a routed verdict (`ARCHIVE_READY`, `ORPHAN_PARENT`,
   `MANUAL_VERIFICATION`, `RESUME:<point>`, `INBOX:<n>`, `PREMISE:<state>`,
   `RELATED:<n>`) would replace the routing prose with a small table.
2. **Plan-header parsing and validation written as inline shell five times** —
   348–359 (base/output branch), 370–378 (worktree path; the text says these are
   "the same three checks `validate_worktree_path()` in
   `aitask_plan_externalize.sh` runs"), 554–564 (confirmed base), 571–575
   (agreement), 1039–1045 (output branch). The injection defence at 465 and
   555–556 ("Write the confirmed name with the Write tool (NOT a shell echo)")
   depends on the model's shell hygiene. One `resolve` verb returning validated
   values or `UNSAFE_*`.
3. **Email resolution, 164–217 (630 words).** A six-step priority list plus a
   userconfig sync prompt; a helper can return the email or "needs asking".
4. **Pre-implementation ownership guard, 494–522 (677 words).** The agent reads
   frontmatter, runs `aitask_lock.sh --check`, parses `hostname:` and compares
   it to the shell's. Its stated reason is "Step 4 should have done this, but
   this guard catches edge cases like plan mode deferral" — a patch for a model
   skipping a step. If the real purpose is "ownership can be lost during a long
   planning window", say that and make it one verify call.
5. **21 context variables held in the model's memory** (7–32), including guard
   flags such as `usage_collected` ("Set-before-call so a mid-procedure failure
   does not cause a retry double-bump"). These do not survive context
   compaction in a long session. Make the scripts idempotent per task/run, or
   keep run state in a file the helpers own.
6. **Remedy tables keyed on script-owned vocabularies** —
   `parallel-admission.md:66–78` (seven cause→remedy rows; "The table is the
   **only** place these strings are written") and `task-abort.md:124–139` (five
   RESIDUE reasons, one unreachable from that call site). Have the helpers emit
   a remedy line; `merge-broker`'s `CLEANED_PARTIAL` reports the same
   `WORKTREE_KEPT=<reason>` with no remedy at all, so the two exits disagree
   today.
7. **Consumer-side vocabulary check** — `parallel-admission-checker.md:80–84`
   has the agent validate each reason code against a dict in
   `lib/parallel_admission_vocab.py`; `format_reason()` already raises on an
   undeclared code. Confirm every emit goes through it, then drop the check.
8. **`aitask_task_commit.sh` has no "required path" flag.** `ait-git/SKILL.md:49–54`:
   a call "can exit 0 having silently dropped a file you named", so every call
   site must remember to treat `SKIPPED:` on a required path as a failure (about
   eight sites restate this). A `--require` flag makes it a non-zero exit.
9. **Task id after creation** — `task-creation-batch.md:50` derives it from
   `./ait git log -1 --name-only`, which on the shared data branch can be a
   concurrent session's commit; the script already prints `Created: <filepath>`.
   Confirm that line carries the final id under `--commit` and parse it instead.
10. **`plan-externalization.md:22–47`** restates about 700 words of
    `aitask_plan_externalize.sh`'s own header (lines 11–75). Keep the flag
    recipe and the three gotchas; point at `--help`.

## Not candidates (keep in the prompt)

Workflow routing a script cannot know (which step a verdict continues to),
user-facing wording, and the consumer-side "did the helper run at all" shape
checks (`if out="$(…)"; then rc=0; else rc=$?`) — a helper cannot report its
own crash. That capture idiom is explained four times
(`remote-drift-check.md:35`, `parallel-admission-checker.md:26–28`,
`resource-admission.md:30–44`, `build-verification.md:60–64`); state it once.

## Completion criteria

Each candidate either implemented as a verb with tests, or closed with the
reason it stays in prose. For every new verb: the prompt text it replaces is
removed in the same change, and the verb's refusal output names the remedy.
Plan this as a parent with children — items 1, 2 and 5 are each a task.

## Source and method

Found by a review of all framework skills against "Unhobbling agent harnesses"
(claude.dev blog, 2026-12-08, https://claude.dev/blog/unhobbling-agent-harnesses/)
and the pages it links (prompting guides for the Claude 5 family, "The new
rules of context engineering", "How the Claude Code team thinks about
verification", "When to fold subagents into your main agent loop").

Finding codes used below: **A1** verification ritual · **A2** redundant review
step / unbounded retry · **A3** reasoning scaffold · **B1** prescribed HOW where
goal + reason + completion criterion would do · **B2** logic or tool contract
carried in the prompt that belongs in the tool · **B3** mis-calibrated
sub-agents · **C1** arbitrary cap · **C2** no time/budget signal or backstop ·
**C3** emphasis instead of a reason · **D1** duplicated or clashing instruction ·
**D3** rare-branch content loaded on every run · **D4** unattended stop /
approval / problem-report handling.

Line numbers are as of commit `fcb2a52b384d`; re-locate by the quoted text.

## Constraints

- The article's own caveat applies: the guidance may not fit every harness, so
  measure before and after rather than cutting on opinion (t2186 is the generic
  prompt eval harness). Keep what enforces a real boundary: required user
  approvals, locks, path-scoped commits, order-sensitive git and state steps.
- Many of these texts are pinned by tests and goldens. Run
  `./.aitask-scripts/aitask_skill_verify.sh` and regenerate the affected
  goldens in the same commit (see "Regenerate goldens after any .md.j2 or
  closure edit" in `aidocs/framework/skill_authoring_conventions.md`).
- Change the Claude Code tree first; propose separate tasks for the
  `.agents/` and `.opencode/` ports.

## Merged from t2488

t2488 ("move mechanical workflow procedures to helpers", created at the end of
t2465 from a measurement of the procedure tree) duplicated items 1–3 above and
was merged here instead of kept as a second parent. Its estimates: the
procedure tree is ~8,775 lines, ~700 of them (range 550–850) algorithms written
as prose; expect ~400–600 lines of bash plus tests to come back, so report per
child: procedure lines removed, script lines added, tests added. Its items
that were not already here:

11. **Risk-mitigation creation and wiring** — `risk-mitigation-followup.md`
    Parts 2–3 (~260 lines, est. −180). Parse `### Planned mitigations`;
    partition into to_create / witnessed (landed vs unfinished) / stale witness
    / `dropped(t<old>)`; the adoption probe (exact `t<id>_<name>` stem plus the
    `## Origin` prefix with its trailing comma); write and commit the
    `created: t<id>` witness per item; converge `depends:` and
    `risk_mitigation_tasks` (add missing, subtract dropped, skip when
    unchanged) and the plan's `→ mitigation:` links; return
    `risk_before_blocking`. The stale-witness and multi-match prompts and each
    mitigation's Goal text stay in prose. Uses item 8 (`--require`) and item 9
    (`Created:` id). Land before t2467 splits the same file.
12. **Guarded code commit** — `doc-review.md` `## Final commit guard` (133
    lines) and its copy in SKILL.md Step 8 (est. −120). One command: derive the
    doc pages among the named paths (`--committing` / `--committing-deleted`),
    run the guard, `git add` only untracked named paths, `git commit -F - --
    <paths>`, and print `COMMITTED:<sha>`, `GUARD_BLOCKED:<reason>` (with the
    stale PAGE/COMMIT_PATH lines) or `GUARD_FAILED:<rc>`; nothing staged on
    failure. Cover the `aitask_gate.sh commit-approved` receipt route too.
    Test: exactly the named paths are committed while another path is staged.
13. **Merge-broker `release` verb** (est. −200; do last and alone — it touches
    the merge mutex). `release <task_id> --outcome complete|inflight
    [--repair-paths …]`: in-flight → `handoff-repair` (t2465) then `finish`,
    never cleanup; complete → `cleanup --task-complete` then `finish`. Any
    refusal keeps the lock held and names where the edits are. Add `NEXT:`
    lines to display-and-stop verdicts so their sections become table rows —
    this overlaps item 6 (remedy lines, `CLEANED_PARTIAL`) and t2467's
    merge-broker slimming (same sections, same
    `test_merge_broker_rendered_verdicts.sh`); sequence with t2467. t2486's
    fourth item (commit a successful repair round before cleanup) may land
    here. Baseline the three broker tests first; keep the I5/I5b invariants.
14. **Helpers print their own completeness class — contested.** Proposed for
    `aitask_resource_admission.sh` (replacing the fenced classifier t2465 added
    to `resource-admission.md`), `aitask_remote_drift_check.sh` and the
    crash-survey block in `crash-recovery.md` (est. −60): the helper prints a
    final class line; a missing or malformed line reads as incomplete. This
    departs from the "Not candidates" decision above (the consumer-side
    did-it-run check stays) — it keeps a presence check but moves the
    classification. Decide at planning whether to adopt it or close it with
    the reason. t2486 edits the same drift-check script.

t2488's narrower versions of items 1 (checks 1–5 only), 2 and 3 are covered by
those items and add nothing beyond the estimates above (item 1 ~−40 for checks
1–5, item 2 ~−60, item 3 ~−40).

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2486** id=2026-12-13T14:10:41Z.8c019a9d7985c9c7f8a9b809 from=t2486 from_verified=yes at=2026-12-13T14:10:41Z base=b0ec5c03335ce34dfa8724dab7bec43364e3f1b9 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2486 (committed b0ec5c033); claims about file contents are dated by that commit.
> | 
> | 1. Item 14 (helpers print their own completeness class): t2486 substantially rewrote `.aitask-scripts/aitask_remote_drift_check.sh`. It now fetches `refs/heads/<b>` into a run-private `refs/aitask-drift/<pid>-<time>-<rand>` (`--no-tags --no-recurse-submodules --refmap=`, plus `--no-write-fetch-head` only on git >= 2.29 via `_drift_git_version` / `_drift_fetch_head_flag`). It binds `remote_tip` / `local_tip` once, and runs the fetch as a waited background child with INT/TERM/HUP traps (`_drift_on_signal`) that reap the fetch before deleting the ref, including a deferred launch window (`DRIFT_LAUNCHING` / `DRIFT_PENDING_SIG`). The output protocol and exit codes are unchanged. Re-read the script before editing it; Tests 19a-19k in `tests/test_remote_drift_check.sh` pin this behaviour.
> |    The `EXTRACT_FAILED` prose in `remote-drift-check.md` now distinguishes the pre-fetch no-Python case (alone) from a post-fetch scan failure (after `AHEAD:<n>`). That matters if item 14 moves the classification into the helper.
> | 
> | 2. Item 13 (merge-broker `release` verb): t2486's fourth defect (a successful repair round leaves its edits uncommitted in the root before `cleanup --task-complete` / `finish`) was split out to t2507, not fixed in t2486. Item 13's `--outcome complete` path may absorb it; t2507's body asks its implementer to coordinate with item 13.
> | 
> | 3. Related, not in t2466's scope as far as I can tell: `aitask_merge_task.sh` sync-target (lines 393, 455) and `aitask_web_merge.sh` `fetched_ref_sha` (line 340) pass `--no-write-fetch-head` unconditionally and so fail on git < 2.29. This is now t2516. It matters only if item 13 or another item touches those fetches.

> **✉ note:t2542** id=2026-12-17T22:03:30Z.251fde45e9d1d1b7f79c8cba from=t2542 at=2026-12-17T22:03:30Z base=8aa0e8148490c61bbdeceac794d6b11deab13588 base_branch=main dirty=yes host=omg16
>
> | Coordination from t2542: t2542_4 rewrites the Step 9 merge block in task-workflow/SKILL.md (workspace merge, verify-begin/verify-end, publish, park/resume). If this task moves Step 9 hand-run logic into helpers, coordinate with t2542_4 to avoid editing the same block twice. Not implemented yet; gated on t2542_1's decision gate.
