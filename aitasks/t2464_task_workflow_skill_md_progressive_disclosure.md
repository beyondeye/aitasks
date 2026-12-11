---
priority: high
effort: high
depends: []
issue_type: refactor
status: Ready
labels: [task-workflow, skills, skill_optiomizations]
created_at: 2026-12-09 09:13
updated_at: 2026-12-09 10:01
artifacts:
  - handle: art:trail-skills-unhobbling-review
    kind: implementation_trail
    name: "Skills unhobbling review: landing order"
---

## Goal

Cut what `task-workflow/SKILL.md` loads on every pick. The file is 1,376 lines
and 21,762 words in source (19,080 / 20,501 / 18,782 words rendered for the
default / fast / remote profiles), and most of it serves branches a normal run
never takes. The happy path is: status checks → claim → plan → implement →
review → commit → merge → archive. Everything else should be read on demand,
the way `crash-recovery.md` and `task-abort.md` already are.

The whole file was read line by line for this task.

## D3 — rare-branch blocks to move to on-demand files (measured)

| Lines | Words | Block | Runs when |
|---|---|---|---|
| 219–314 | 2,281 | Step 4 claim verdict handling (`LOCK_FAILED`, `LOCK_LIVE_HOLDER`, `LOCK_UNVERIFIABLE_HOLDER`, `LOCK_ERROR`, `STATUS_CHANGED`, `STATUS_UNVERIFIED` incl. the `BLOCKING_FILE:` record grammar at 295, `LOCK_REQUIRED`) | any output other than a plain `OWNED:` |
| 340–417 | 1,897 | Re-entry Routing | `resume_point` is `IMPLEMENT` / `POSTIMPL` |
| 530–617 | 1,459 | Deferred worktree fork | worktree mode only; a no-op on the current branch |
| 937–1011 | ~1,100 | Step 8e relations flow A→D | relations analysis enabled |
| 1215–1264 | 358 | `FOLDED_ISSUE` / `FOLDED_PR` inline prompts (two near-identical blocks) | archive output carries those lines |
| 1306–1340 | 1,009 | Procedures index — restates each call site's description | never needed at run time |
| 1357–1370 | ~400 | Project Configuration table (includes `attachments_gc_grace`, unrelated to the workflow) | never |
| 316–338 | 765 | active-gates materialization verdicts | only the non-`MATERIALIZED` branches |

Keep in the entry file, per block: the trigger, the one command, the
success verdict, and a pointer ("any other output → read `<file>`").

Also inline two fast paths that currently cost a whole file read for a no-op
(found in the sub-procedure review): `resource-admission.md` (960 words read at
Step 7 although `REASON:none_configured` is the default — line 526) and
`premise-staleness.md` (`SKIP`/`FRESH` is the common case — line 149).

## Maintainer notes and history rendered to the executing agent

These address whoever edits the skill next, not the agent running it. Move
them to Jinja comments (`{# #}`) or `aidocs/`:

- 334 "This claim-time materialization replaces the former Step-7 `gates:` backfill"
- 392 "Step 5 creates nothing any more"; 402 "(t1380 Defect 2)"
- 456 "The deferral belongs **inside the question text**, not in same-turn prose"
- 566 "verify that with a value **other than** `main`, since a handoff bug is
  invisible when the answer equals the guess" — a test instruction; the agent
  cannot do this at run time
- 661 "Do not "fix" this by mirroring the clear from the implementation body below"
- 684–691 "The boundary is here, not at the top of Step 7"
- 1026–1028 "Deliberately outside the `risk_evaluated` conditional above"
- 1077, 1130 "this step used to handle inline" / "used to run directly"
- 82, 1110, 1172 "the common case today"; 31 "wired by t1981_4"; 989 "t1981_2 has not landed"

Reasons for a rule stay (the article asks for them); change history goes.

## D1 — duplication inside the file

- The branch-name injection rule is explained five times (346, 465, 601,
  1036–1053, 1079).
- "⚠️ NON-SKIPPABLE — Auto mode and execution profiles do NOT bypass…" appears
  19 times across 8 files of the skill (SKILL.md 706, 1059, 1281; the rest in
  planning, premise-staleness, risk-mitigation-followup, doc-review,
  manual-verification-followup, satisfaction-feedback, upstream-followup).
  Define "user-owned prompt" once and tag sites with the term plus their
  one-sentence reason. Step 8 and Step 9 are real required approvals and must
  stay. Decide separately whether three sites are approvals at all: the Step 10
  closing banner (1281), the satisfaction rating (`satisfaction-feedback.md:40`)
  and the reader-budget extension (`doc-review.md:301`) — the last two force a
  stop in auto mode for a reversible, low-stakes choice.
- Step 7's ownership guard re-lists the Step 4 verdicts (508–514).
- Checks 1, 2 and 4 carry three near-identical "archive now?" prompts (47–54,
  64–71, 83–90).
- Commit-message format: 702, 822/845, 867–870 and CLAUDE.md.
- 700 "**IMPORTANT:** Do NOT commit changes automatically" restates the Step 8 gate.
- "**IMPORTANT**" used as a prefix at 798, 866, 1071 and 1350: drop the prefix
  and keep the sentence (each already states its rule; 1071 must keep its
  pinned "Proceed with merge of code changes into" text). The old wording is
  held in `tests/golden/procs/task-workflow/SKILL-{default,fast,remote}.md`
  and `tests/fixtures/skills/task-workflow/SKILL.md.pre-rewrite`.

## What must survive

- The three prompts whose leading text is a pinned phase anchor in
  `.aitask-scripts/lib/workflow_phase.py` ("Plan saved to", "Implementation
  complete. Please review and", "Proceed with merge of code changes into").
  The other ~34 scripted `AskUserQuestion` wordings are not pinned there —
  check goldens before rewording any.
- Step 8 / Step 9 approvals and their explicit-acceptance rule.
- Safe-option-first ordering on the live-holder prompts, and "no route claims
  without the verification".
- Path-scoped commits and the guarded commit form.

## Not found (good)

No reasoning scaffolds (A3) and no mandated sub-agents (B3) in this file.
Capitalised boosters are few (28 across the whole 82k-word skill) and mostly
carry a reason.

## Completion criteria

- Rendered `SKILL.md` for each shipped profile is under ~9,000 words, with no
  boundary rule lost (diff the rule inventory, not just the word count).
- Every moved block is reachable from a trigger line that names its condition.
- A before/after run of the pick → archive path on a sample project behaves
  the same on the happy path and on at least: a lock refusal, a POSTIMPL
  resume, a worktree-mode pick.

Related: the helper-verb task and the sub-procedure slimming task in this
topic group; t804 (planning.md review).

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

> **✉ note:t2466** id=2026-12-10T08:13:07Z.458aa5181e57553592069f84 from=t2466 at=2026-12-10T08:13:07Z base=a1fbb68c67ddada5e581e14c495484e6cca0d569 base_branch=main dirty=yes host=omg16
>
> | Advisory: your list of what stays in the entry file includes "Path-scoped commits and the guarded commit form". t2466 item 12 (merged 2026-12-10) plans a helper that performs the path-scoped, guard-chained commit itself, so that text would reduce to one call and its result lines. Items 1–3 (pick checks, plan-header resolve, email) likewise shrink Steps 3–4 and the plan-header blocks at several SKILL.md sites. The trail already orders t2466 before this task. Not yet planned.

> **✉ note:t2476** id=2026-12-11T10:35:43Z.dee25e42a8842f4289948beb from=t2476 from_verified=yes at=2026-12-11T10:35:43Z base=71405f8a8e5a4e38a9423c9d5fa7c592822c3424 base_branch=main dirty=yes host=omg16
>
> | Advisory: the items your note to t2476 duplicated have landed in t2476's code
> | commit 71405f8a8 on main (verify with `git show --stat 71405f8a8`):
> | - aitask-qa SKILL.md.j2: the "(formerly Step 8b in task-workflow, now
> |   deprecated)" line is deleted;
> | - task-workflow/code-agent-commit-attribution.md: the rule no longer names a
> |   model ("it replaces the agent's own default Co-Authored-By: trailer, and no
> |   other native or hardcoded coauthor trailer is added");
> | - task-workflow/plan-approved-stop.md: the t1380 history is gone, the reason kept.
> | The six committed headless prerenders of those two files
> | (task-workflow-remote-/ in .claude and .opencode, task-workflow-remote-codex-/
> | in .agents) and the plan-approved-stop / test-plan-proposal goldens were
> | refreshed in the same commit. The extra pointer in your note
> | (task-workflow/auto-verification.md:65-66 stale line refs) was already absent
> | from the tree when t2476 checked. Re-check against HEAD before editing these
> | passages again.
