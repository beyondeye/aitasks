---
priority: medium
effort: medium
depends: []
issue_type: refactor
status: Ready
labels: [skills, skill_optiomizations]
anchor: 2464
created_at: 2026-12-09 09:14
updated_at: 2026-12-09 09:40
---

## Goal

Remove boilerplate that many skills each re-derive. A light sweep of all 43
source skills found the same handful of blocks repeated across them; each is
one fix rather than twenty.

## Repeated blocks

1. **`AskUserQuestion` pagination pseudo-code** — "max 4 options, 3 per page +
   Show more", often as `current_offset = 0` / `page_size = 3` loops:
   `aitask-reviewguide-merge` (232–247, 296), `-import` (272–282, 321),
   `aitask-pr-import` (49–60, 68), `aitask-review` (105–108, 162–166),
   `aitask-contribute` (97, 109, 144), `aitask-note` (69),
   `aitask-audit-wrappers` (56, 148), `aitask-fold` (61), `aitask-pick`
   (294–311), `aitask-revert` (50–59), `aitask-qa/task-selection.md` (85–89),
   `aitask-wrap` (55), `aitask-web-merge` (65), `aitask-work-report` (104–118),
   `task-workflow/related-task-discovery.md` (71–76). The four-option limit is
   real; the loop is something the model derives. One shared sentence.
   Two skills ignore the limit they work around elsewhere (`aitask-pick:156`,
   `aitask-create:20`).
2. **Trailing "Notes" / "MUST NOT" sections that restate the body** —
   `aitask-gate-docs-updated`, `aitask-docs-review`, `aitask-refresh-code-models`
   (226–232), `aitask-add-model` (346–387), `aitask-web-merge` (608–616),
   `aitask-explore`, `aitask-wrap`, `aitask-reviewguide-merge` (285–297),
   `-import` (311–321), `-classify` (241–249), `aitask-pr-import` (281–290),
   `aitask-review` (280–291), `aitask-contribute` (296–313), `aitask-explain`
   (198–207). Decide one policy. Two candidates: a closing section holds only
   rules stated nowhere else; or one short closing recap of the few key
   constraints is allowed and only scattered repetition goes (the position of
   the `/doctor prompt-audit` guide, run 2026-12-09).
3. **Scoped-commit block on `main`** — the `files=(…) … git ls-files
   --error-unmatch … git commit -- "${files[@]}"` block appears five times
   (reviewguide merge, import, classify ×2, audit-wrappers), and the pointer to
   "Never instruct a bare `git commit` on `main`" is in 21 skill files. The rule
   is a justified boundary; a main-branch analogue of `aitask_task_commit.sh`
   would enforce it in the tool.
4. **Remote-sync preamble** — `aitask-changelog` 8–44 ≡ `aitask-docs-gap` 24–60
   (37 lines); the `aitask_pick_own.sh --sync` Step 0c is repeated in pr-import,
   review, fold and resume.
5. **Vocabulary append one-liner** (`echo … >> X.txt && sort -o`) — seven copies
   across reviewguide merge / import / classify.
6. **Helper output grammars restated in prose** — `aitask-work-report` 15–45
   ("Split each record on `|` with **maxsplit = field-count − 1**"),
   `aitask-add-model` (status vocabulary decoded twice: 133–158, 170–180),
   `aitask-note` 62–66 (percent-decoding), `aitask-pick` 224–249 (`ait ls -v`
   shapes), `aitask-web-merge` 275–284 and 495–516 (helper internals the model
   cannot act on), `aitask-contribute`, `aitask-contribution-review`. Prefer
   structured output or the helper's `--help`; keep the output→action mapping.
7. **Scripted prompt wording** — exact Question / Header / Options text for
   every prompt is the bulk of most small skills (contribute 16
   `AskUserQuestion` mentions, review 11, create 10). Only three question
   prefixes are pinned by `.aitask-scripts/lib/workflow_phase.py`. Check which
   others goldens or tests pin, then decide a policy: state what the user must
   decide and the safe default; script the wording only where something
   matches on it.
8. **Stub `SKILL.md` files** for profile-aware skills are the same three steps —
   that is the generated stub pattern and is fine. Not a finding.

## Smaller per-skill items to pick up here

- `aitask-pick:256–260` runs `has-children <number>` per task (up to 15 calls)
  although the listing already shows "Has children" (`:222`).
- `aitask-explore:86–113` (and 8–18, 205–212, 295–306): ~70 lines of cross-repo
  material always loaded for a rare branch.
- `aitask-refresh-code-models:139` re-fetches every URL Step 3 already fetched.
- `aitask-screen-recording/SKILL.md:417–461`: a ~360-word test inventory for
  maintainers loaded on every use.
- `aitask-work-report:120–147`: other agents' multi-select fallback always
  loaded in the Claude skill.
- `aitask-explain:84` `--max-commits 50` with no reason or way to raise it;
  `aitask-pr-import:94` "first 500 chars"; `aitask-contribute:51` "Read 2-3
  representative files".
- `aitask-brainstorm-discuss/discuss-flaws.md:25` "**Form a model of the
  design.** In two or three sentences for yourself" — the one dedicated think
  step found outside `aitask-shadow`.

## Priority

The `/doctor prompt-audit` guide treats copies that agree and cause no errors
as working redundancy — a preference, not a defect. Start with blocks whose
copies have drifted apart, and justify merging agreeing copies by measurement
(t2186), not by size.

## Clean — use as models

`aitask-backlog-roadmap` (each constraint carries its failure mode),
`ait-git`, `aitask-note`, `aitask-docs-screenshots`, `aitask-docs-gap`,
`aitask-fold`, `aitask-audit-wrappers`, `aitask-stats`.

## Completion criteria

Each repeated block has one home and the copies point to it; a written policy
for closing sections and for scripted prompt wording in
`aidocs/framework/skill_authoring_conventions.md`.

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

> **✉ note:t2464** id=2026-12-09T07:23:38Z.9398f33c296ff0c419910387 from=t2464 at=2026-12-09T07:23:38Z base=fcb2a52b384de9271c10f08a2e371924165a512c base_branch=main dirty=yes host=omg16
>
> | Advisory, from a /doctor prompt-audit run on 2026-12-09: the audit guide counts duplicated text that agrees and causes no errors as working redundancy, a refactoring preference and not a defect, and proposes consolidation only where copies disagree. This task's consolidation is therefore a preference to justify by measurement (t2186), with priority on the copies that have already drifted apart.

> **✉ note:t2493** id=2026-12-13T13:15:07Z.6ecfc92aa4411377e16dcb7e from=t2493 from_verified=yes at=2026-12-13T13:15:06Z base=d278f2c4a84a8b7f96c8a39545c5e5c5cf441848 base_branch=main dirty=yes host=omg16
>
> | Advisory (t2493, commit cd44aabd9): your body cites task-workflow/related-task-discovery.md (71–76) for the pagination block. The file moved to .claude/skills/aitask-fold/related-task-discovery.md, and that block is now lines 73–78. Line numbers are as of cd44aabd9.
