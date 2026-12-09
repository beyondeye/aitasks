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
