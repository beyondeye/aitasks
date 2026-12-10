---
priority: medium
effort: medium
depends: []
issue_type: refactor
status: Ready
labels: [doc_review, gates, skills]
anchor: 2464
created_at: 2026-12-09 09:14
updated_at: 2026-12-09 09:40
---

## Goal

Review the documentation-gate pair — `aitask-gate-docs-updated` (3,551 words,
read in full for this task) and `aitask-docs-review` (2,462 words) — together
with the Step 8 documentation review in `task-workflow/doc-review.md`, as one
pipeline. Individually each check is a completion check against stated
criteria; the question is the stack.

## The stack to evaluate (A2)

Under a profile with `doc_review` on and the `docs_updated` gate declared, one
documentation page can pass through: draft review in the gate (step 3b, with
fresh-reader sub-agent tests) → user confirmation (step 4) → apply → the Step 8
review round → the commit check → the final commit guard → the user's approval.
The stamp reuse ("only when the page that was applied is byte-identical to that
snapshot and the guide has not changed", gate skill 240–246) is what keeps the
later passes cheap. Confirm that holds in a real run, and whether the commit
check (`doc-review.md:365–388`) catches anything the final commit guard does
not.

## aitask-gate-docs-updated

1. **B2, high — step 5 (294–362, ~600 words) is a five-state apply table plus a
   three-way merge run by hand:** `cmp -s` against `.base`, `git merge-file`,
   `mv` the snapshot over `.base`, a conflict-marker grep. `aitask_doc_review.sh`
   has no `apply` verb (its usage lists `status`, `begin`, `snapshot`, `digest`,
   `stamp`, `stamp-claims`, `dispose`, `prior`, `since-task-commit`,
   `stamp-deleted`). The time-of-check boundary lives only in prose; a verb
   emitting a per-page verdict would enforce it.
2. **D1, medium — "## MUST NOT" (400–428):** of 14 bullets, 13 restate rules
   already given with reasons in steps 2–5, here without the reasons.
   Contested: a `/doctor prompt-audit` run (2026-12-09) classes one
   end-of-file restatement of the key constraints as a deliberate recap to
   keep. Do not delete the list on this finding alone — measure, or keep it
   and add the reasons.
3. **B2 — the fresh-reader budget is a counter file the agent maintains with
   its own arithmetic** (168–178, 202–207, 423–425). Let `begin` own it. Say why
   the default is 3 and whether to spend it freely (C1).
4. **D4, medium — `:291–292`** "follow the active profile's policy (apply per the
   spec, or record a deferral) instead of blocking": no named profile key, no
   deferral status in the terminal table (38–42), nothing on reporting problems.
   Step 2b's autonomous rule is precise by contrast.
5. Low: `:320` re-reads the agent's own write (partly justified as the guard
   before a delete); `:66` "**unchanged by this migration**" is history.

## aitask-docs-review

- **B3 — justified, keep as the example.** Delegation is confined to one place
  (`:200`), for beginner-level pages within a budget, with the reason stated
  (194–197: questions "must come from a context that has **not seen the page
  body**") and an honest `self-review` fallback (223–229).
- D1: six of the eight MUST NOT bullets (276–289) restate "Procedure
  invariants".
- A2, low: `:82` "The pass that changes nothing is the one whose snapshot you
  report" is a fix → re-snapshot → re-pass loop with no stated bound.

## task-workflow side

`doc-review.md:258` unbounded fixpoint (tracked in the task-workflow defect
task); `:449–517` Codex-only receipt logic; `:301–306` a non-skippable prompt
for a reversible choice.

## Justified — do not re-flag

`aitask_change_surface.sh` instead of raw `git diff` (85–89, reason: shared
dirty tree); the `.base` and snapshot rules; "compute no hash here"; the
conflict-marker grep (it changes control flow); the `UNKNOWN:` handling.
Design record: `aidocs/framework/doc_review_record.md`.

## Completion criteria

A measured statement of how many review passes a page gets end to end and
which are reused; an `apply` verb (or a written reason against it); a recorded
decision on each MUST NOT list (kept as the single closing recap, or reduced
to rules stated nowhere else), consistent with the closing-section policy
t2475 writes; the autonomous path specified.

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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2464** id=2026-12-09T07:23:36Z.ab4aaf2840c27fddda82fe05 from=t2464 at=2026-12-09T07:23:36Z base=fcb2a52b384de9271c10f08a2e371924165a512c base_branch=main dirty=yes host=omg16
>
> | Advisory, from a /doctor prompt-audit run on 2026-12-09: the audit guide treats a single end-of-file restatement of the key constraints as a deliberate recap to keep, not padding. That disagrees with this task's finding that the MUST NOT list in aitask-gate-docs-updated/SKILL.md (400-428) should go because it restates the body. Decide by measurement, or keep the list and drop that finding.

> **✉ note:t2466** id=2026-12-10T08:13:04Z.d78c403a318c329323719a96 from=t2466 at=2026-12-10T08:13:04Z base=a1fbb68c67ddada5e581e14c495484e6cca0d569 base_branch=main dirty=yes host=omg16
>
> | Advisory: t2466 item 12 (merged 2026-12-10) plans a guarded-commit helper that replaces the hand-assembled final commit guard in `task-workflow/doc-review.md` (`## Final commit guard`, ~133 lines) and its SKILL.md Step 8 copy with one command printing `COMMITTED:<sha>` / `GUARD_BLOCKED:` / `GUARD_FAILED:<rc>`. Your review of the commit check vs the final guard should account for the guard becoming a single helper call. Not yet planned.
