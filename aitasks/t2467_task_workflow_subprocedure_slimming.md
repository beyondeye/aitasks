---
priority: medium
effort: high
depends: []
issue_type: refactor
status: Ready
labels: [task-workflow, skills, skill_optiomizations]
anchor: 2464
created_at: 2026-12-09 09:14
updated_at: 2026-12-09 09:40
---

## Goal

Slim the 44 sub-procedure files under `task-workflow/` (about 60,000 words).
All were read in full. Step order, exit-status rules and output-token
contracts are sound and are not findings; the excess is maintainer rationale
shipped in runtime prompts, rules stated two to five times, and rare branches
loaded on every run.

## Largest items

- **`planning.md` (6,554 words; ~45% load-bearing).** Child decomposition
  (298–378, 400–427, ~1,400 words) loads on every plan, including for child
  tasks where it cannot apply → move behind its "Yes" answer. Ad-hoc fold
  (253–281) and the cross-repo procedure (282–297 sends every run to a
  1,238-word file whose first step is "`xdeprepo` empty → return") → one-line
  triggers. The drift-check + parallel-admission paragraph appears three times
  (539, 548, 563); the Verify Decision sub-procedure is written twice in source
  (117–145 ≡ 154–182). **t804 already covers planning.md** — fold these into it
  or coordinate.
- **`risk-mitigation-followup.md` (4,350 words).** Three procedures for three
  workflow points (planning, Step 7, Step 8d), often in different sessions, in
  one file; each entry loads all of it. Split into design / create / shared
  record format. Part 3 says "exactly as in Part 2" and then re-narrates it
  (489–509). The inline-lines rule is stated five times; the two prompt rules
  at 162–163 and 182–185 read as opposites.
- **`merge-broker.md` (4,640 words; ~45–50% load-bearing).** Twelve
  identity-refusal bodies under cleanup / finish / abort say the same rule three
  times (460–483, 502–522, 579–598), and nearly every body recites its table
  row's cells as prose. This is enforced by
  `tests/test_merge_broker_rendered_verdicts.sh` (coverage item 7), so the test
  changes in the same commit. Move the recovery ladder (607–644) to a file read
  on a `recovery` row. The guard cure is written twice with different detail
  (133–134 vs 619–625; `tests/test_guard_contract_doc_drift.sh` pins it). Fix
  "after **3** declines" (253–254): the bound is on BUSY verdicts.
- **`doc-review.md` (4,584 words).** Lines 449–517 (561 words) are the Codex
  `commit-approved` receipt route, loaded by Claude Code on every doc-review
  run; `--basis` grammar is stated three times (193–196, 222, 268–278). Check
  whether the commit check (365–388) adds anything the final commit guard does
  not already fail on.
- **`gate-recording.md` (694 words; ~30% load-bearing).** Lines 9–61 tell skill
  authors where guards go; the executing agent needs 63–83. Loaded up to five
  times a run.
- **Notes sections that are design rationale:** `parallel-admission.md:112–148`
  (a third of the file), `resource-admission.md:91–117`, `plan-approved-stop.md`
  (four changelog passages: 17–23, 74–78, 141–143, 165–166; the stamp/clear rule
  stated four times at 92–131), `merge-target-sync.md:16–24, 123–126`,
  `profiles.md:91–121, 141–160, 177–188` (dated measurements). Move to `aidocs/`.
- **Orphans:** `execution-profile-selection-auto.md` says of itself "No shipped
  skill runs it"; `execution-profile-selection.md` is referenced only from the
  SKILL.md index (stubs resolve profiles through
  `aitask_skill_resolve_profile.sh`, whose header "mirrors" the file). 931 words
  for the pair. Deleting touches `tests/test_release_tarball.sh`,
  `tests/test_workflow_end_banner_contract.sh` and the retired-skills manifest.
- **`repo-structure.md` (331 words, read before every implementation):** "Do NOT
  be alarmed by `aitasks/` … appearing as symlinks" and rule 4 guard failure
  modes current models do not have; rules 19–21 duplicate CLAUDE.md and
  `ait-git` and lack "always name the paths". Reduce to detection plus the one
  non-obvious fact (plain `git log` shows no history for these paths).
- **`satisfaction-feedback.md:70–76`** is an older copy of
  `model-self-detection.md` without the `/model`-switch and verbatim-`[1m]`
  rules, reachable only when detection already failed. Delete.
- **`upstream-followup.md:45`** "Re-read the plan file end-to-end and answer this
  question explicitly" runs in the common case, minutes after the same agent
  wrote those notes (A1); plus two incident write-ups (104–110).
- **`manual-verification-followup.md:67`** keys candidates on this repo's file
  names ("`tui`, `brainstorm`, `codebrowser`, `monitor`…") although the skill
  ships to other projects.
- **`related-task-discovery.md:41, 51`** "first ~5 lines of body text" caps the
  evidence for the overlap judgment the procedure exists to make (C1).
- **`parallel-assessment.md:72–75`** "With more than 12 live rows" has no stated
  origin; keep the degrade-to-`not assessed` rule, state what is being conserved.
- Smaller: `task-creation-batch.md:164–170` (five notes restating the body),
  `manual-verification.md:231–237` (batch table restating four commands),
  `contributor-attribution.md` read on every commit although most tasks carry
  no contributor fields, stale caller inventories (`lock-release.md:3–7`,
  `task-abort.md:3`, `task-data-push.md:9–23`).

- **"IMPORTANT" prefixes** — `planning.md:306, 307, 319`,
  `model-self-detection.md:16`, `satisfaction-feedback.md:71` ("**IMPORTANT:**
  Use `claudecode` (not `claude`)"). Drop the prefix; each line already gives
  its rule or reason. Goldens and the `*.pre-rewrite` fixtures under
  `tests/fixtures/skills/task-workflow/` hold the old wording.

## Clean — leave alone

`build-verification.md` (apart from its loop bound), `workflow-end.md`,
`premise-staleness.md` (~80% load-bearing), `related-work-check.md`,
`parallel-admission-checker.md` rows 1–5, `gate-cli.md`,
`agent-attribution.md`, `model-self-detection.md`, `pr-close-decline.md`,
`task-data-push.md`.

## Completion criteria

Per file: one statement of each rule; no change history; rare branches behind
a trigger. Target sizes from the review: planning ~2,500 words per run,
merge-broker ~2,300 + a ~400-word recovery file, risk-mitigation ≤1,500 loaded
at any one point, plan-externalization ~850, plan-approved-stop ~700.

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

> **✉ note:t2466** id=2026-12-10T08:13:02Z.0dd55a7580223aa8e04ef078 from=t2466 at=2026-12-10T08:13:02Z base=a1fbb68c67ddada5e581e14c495484e6cca0d569 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2466's merged scope (items 11–13, added 2026-12-10): three helpers are planned that remove prose from files this task slims — do them first, per the trail's helpers-before-prose order, or this task rewrites text that then disappears.
> | - Item 11: a risk-mitigation helper takes over the mechanical parts of `risk-mitigation-followup.md` Parts 2–3 (partition, adoption probe, witness commits, list/link convergence). Your split into design / create / record format should be sized after it.
> | - Item 12: a guarded-commit helper replaces doc-review.md `## Final commit guard` and its SKILL.md Step 8 copy — which also bears on your "does the commit check add anything the final guard does not" question.
> | - Item 13: a merge-broker `release` verb plus `NEXT:` lines that would turn display-and-stop verdict sections into table rows — the same sections and the same `tests/test_merge_broker_rendered_verdicts.sh` your merge-broker item edits. Sequence the two.
> | Estimates only (from section sizes at the commit this note records); not yet planned.

> **✉ note:t2493** id=2026-12-13T13:15:09Z.55dae543a13ffceaba2af93e from=t2493 from_verified=yes at=2026-12-13T13:15:09Z base=d278f2c4a84a8b7f96c8a39545c5e5c5cf441848 base_branch=main dirty=yes host=omg16
>
> | Advisory (t2493, commit cd44aabd9): related-task-discovery.md is no longer a task-workflow/ procedure. It moved to .claude/skills/aitask-fold/related-task-discovery.md, because none of its users (explore, fold, contribution-review, note) is headless, and keeping it in task-workflow/ made remote rerenders write it into the committed task-workflow-remote- prerender dirs. The "first ~5 lines" lines you cite (41, 51) are now 43 and 53 there. If slimming would move it back under task-workflow/, aitask_skill_verify.sh will fail with PRERENDER_LOCAL_LEAK.
