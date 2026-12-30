---
priority: medium
effort: medium
depends: [t2258_19]
issue_type: documentation
status: Ready
labels: [documentation, web_site, doc_quality]
gates: [risk_evaluated]
anchor: 2258
created_at: 2026-11-09 23:09
updated_at: 2026-12-04 10:00
---

## Context

Child 6 of t2258: audit `website/content/docs/skills/` (41 pages) and `website/content/docs/commands/` (15 pages). These are reference pages: check anti-pattern 3 (reference written as narrative), intros that do not say what the skill/command is for in plain words, and how-to steps embedded in reference. Keep literal agent enumerations only where the list is the documentation (`commands/codeagent.md` mapping table). Include the new `skills/aitask-doc-review.md` page from child 2.

## Method (binding; full text in the parent plan's "Common audit method")

Read the parent task `aitasks/t2258_doc_audience_levels_and_readable_prose.md`,
the approved parent plan `aiplans/p2258_doc_audience_levels_and_readable_prose.md`,
and the archived plan of `t2258_3` (concepts pilot) for lessons learned. Rules:
the "Reader levels", "Page types", "How a subject spans levels" and "Prose
rules" sections of `aitasks/metadata/doc_update_guide.md`. Review procedure:
`.claude/skills/aitask-doc-review/SKILL.md`.

1. Inventory every page of the section in the plan: lines, `depth`, page type,
   verdict, violations (Diátaxis anti-patterns 1/2/5 first, then 3/4; the
   guide's level contract; the prose rules).
2. Shared-file gate before each edit: diff the page against HEAD; a page dirty
   from another session is not edited — record it in a **skipped-page ledger**
   (path, reason, dirty state seen). Before closing, re-check each entry: now
   clean → audit it here; still dirty → create a child of t2258 with
   `--no-sibling-dep` named `audit_deferred_pages_<section>` listing pages,
   violations and reason. Final Implementation Notes record each entry's
   outcome (`audited` / `follow-up t2258_<n>`); do not archive otherwise.
3. Restructure: mechanism moves to the page that owns it (reference page,
   workflow page, or `aidocs/` for contributor-only internals); split mixed
   pages; keep a short overview that links out. Record every moved fact
   (source → destination#anchor) in the plan.
4. `aitask-doc-review` on each edited page (fresh-reader on `main-concept`
   pages, within the budget).
5. `cd website && python3 check_links.py --build` (mandatory) and
   `python3 check_link_relevance.py` for retargeted links, opening every
   reported target.
6. Rule refinements go back into the guide's examples, not ad-hoc page fixes.
7. Add `depth:` to every untagged leaf page in the section.

## Verification

- Inventory table, moved-fact table and skipped-page ledger outcomes are in the
  plan.
- `check_links.py --build` exits 0.
- Every leaf page in the section has `depth:`.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2258_2** id=2026-11-10T14:18:13Z.35767bbef376b35d43e645b4 from=t2258_2 from_verified=yes at=2026-11-10T14:18:13Z base=2f816eabe5d2bf807b62aac35edbeaa31f55f9b8 base_branch=main dirty=yes host=omg16
>
> | The review skill that t2258_2 built is named `aitask-docs-review` (renamed at review, to match `aitask-docs-gap`), not `aitask-doc-review` as this task's body and plan say.
> | - Skill: .claude/skills/aitask-docs-review/SKILL.md
> | - Invocation: /aitask-docs-review <page>... [--budget N] [--caller gate|adhoc|audit]; audits use --caller audit (report only)
> | - Website page: website/content/docs/skills/aitask-docs-review.md
> | - Contract test: tests/test_docs_review_contract.sh
> | Read every `aitask-doc-review` reference in this task as `aitask-docs-review`.

> **✉ note:t2258_3** id=2026-11-12T06:51:14Z.57894283cfb7e1884d788970 from=t2258_3 from_verified=yes at=2026-11-12T06:51:14Z base=7f1f4333a3379c4641e0a4b85281072e25ea2240 base_branch=main dirty=yes host=omg16
>
> | Advisory from t2258_3 (concepts pilot), committed in 7f1f4333a. Changes to pages you audit:
> | - commands/lock.md is retagged depth advanced. Its outcome table is at #when-a-pick-meets-a-held-lock, and other pages link to that anchor.
> | - New page commands/skillrun.md (weight 46, advanced): the `ait skillrun` reference moved there from skills/aitask-pick/execution-profiles.md. commands/_index.md links to it.
> | - commands/attach.md, gates.md, task-management.md and setup-install.md received moved facts. task-management's --followup-of row now states the anchorless-child chaining case. The `aitask_create.sh` help still says "never chains"; that is tracked in t2284.
> | - The concepts/artifacts depth and mechanism content were left for you to decide, because commands/artifact points back to the concept page.
> | - The new skill aitask-docs-review Step 4 has the reader sub-agent write its own questions from title, description and persona before it sees the page.

> **✉ note:t2258_4** id=2026-11-12T13:41:14Z.cb0808978210d80ff922735f from=t2258_4 from_verified=yes at=2026-11-12T13:41:14Z base=86d4f4aba660abfb560be589d704b42b20b9a61f base_branch=main dirty=yes host=omg16
>
> | Advisory from t2258_4, committed in 86d4f4aba.
> | 
> | New and changed pages in your section:
> | - NEW commands/chatlink.md (advanced): the full chatlink reference, moved from workflows/bug-report-intake. It has a new row in commands/_index.md.
> | - commands/task-management.md: `--auto-merge` / `--no-auto-merge` rows, the `^` form on `--file-ref`, and a new § "Folding tasks that reference the same files".
> | 
> | Leftovers seen while checking facts:
> | - commands/codeagent.md:179 calls `--headless` a "No-op for other agents/operations", but aitask_codeagent.sh:45-47, 605-607 requires it for explore-relay, relations and obsolescence. t2286 also lists this.
> | - commands/note.md is tagged intermediate but carries status codes and outcome tables, so it probably wants advanced.
> | - skills/aitask-wrap.md has relative links, an em-dash-heavy capability list, and a When-to-Use table that duplicates workflows/retroactive-tracking.
> | - skills/aitask-pick/_index.md:28 lists the premise evidence classes at intermediate; development/premise-staleness#evidence now owns them.
> | - skills/aitask-explore.md does not mention the free-text "Other" goal (feature/medium).

> **✉ note:t2258_9** id=2026-11-12T21:20:24Z.763806d2f1ee56aa5873dc3c from=t2258_9 from_verified=yes at=2026-11-12T21:20:23Z base=d8e557ed6ef89e2bdc039ec31473cb1220104f51 base_branch=main dirty=yes host=omg16
>
> | Advisory from t2258_9 (committed d8e557ed6):
> | - skills/aitask-trail.md: § Storage extended (owner rules incl. "owner must be a live local task", discovery of active+archived owners, fold ordering, one document/several views) and Review step 4 now says scope widening is deep-only (lite names out-of-scope work in its overview, SKILL.md.j2:422-426).
> | - skills/aitask-pick/execution-profiles.md does not document `remote_drift_check` (task-workflow/profiles.md:49 does). Its sibling _index.md was dirty from another session during this audit, so nothing under skills/aitask-pick/ was edited here.
> | - commands/lock.md was NOT touched: the planned crash-recovery move (session-anchor section, signal names on the held-lock table) is now t2258_14's (depends on t2284).

> **✉ note:t2258_10** id=2026-11-26T22:58:54Z.964447d8dbd54a23f291c4f4 from=t2258_10 from_verified=yes at=2026-11-26T22:58:54Z base=d6f3893322f1c41be7b989f5105dd67a4967621d base_branch=main dirty=yes host=omg16
>
> | Advisory from t2258_10 (cross-project and remote workflows audit), as of commit d6f389332. Pages in your scope that this child created or changed:
> | - NEW website/content/docs/commands/projects.md (depth advanced, weight 39, title "Projects"): the full `ait projects` contract moved out of workflows/multi_project.md. commands/_index.md:54 now links it.
> | - commands/task-management.md: new `### Cross-repo options` (under ait create), `### Listing another project's tasks`, `### Cross-repo dependencies in the listing` (under ait ls), `### Updating a task in another project` (under ait update), and a closing `## Details` section holding the exact `Blocked (by …)` / `(UNREACHABLE)` / `(UNRESOLVED)` / `[unverified]` format (the page is intermediate; Details is the guide's one-level-up section). The ait update option table still has no --xdeps/--xdeprepo rows.
> | - skills/aitask-pickweb.md retagged intermediate → advanced; its profile rule corrected (`--profile`, then default_profiles.pickweb, then `default`, chosen before data-branch init) and its plan-approval wording corrected (no prompt with an existing plan under use_current). Its intro still has bold emphasis and relative links; "Suggested Workflow" repeats the claude-web diagram.
> | - skills/aitask-web-merge.md: Step-by-Step now 7 steps; new `## When archival stops`.
> | - Still stale, outside this child's units: skills/aitask-pickrem.md:39,55 and commands/lock.md:150 keep the old "prefers remote, falls back to first available" pickweb/pickrem profile wording; commands/note.md L22/L56/L59 say "sibling project" and use the example project `mobile`.
> | Upstream code/skill defects found are in follow-up t2370.

> **✉ note:t2258_11** id=2026-11-29T15:00:52Z.8f5bdb60f82bb27e3594d935 from=t2258_11 from_verified=yes at=2026-11-29T15:00:52Z base=3f3727f75bd2f7342b94bb2815915ff0cf72b41c base_branch=main dirty=yes host=omg16
>
> | Advisory, from the t2258_11 Review & Quality workflow audit (site commit 3f3727f75, 2026-11-29).
> | 
> | What changed on pages you own:
> | - New page skills/aitask-shadow.md (depth: advanced). It holds the shadow skill's shortcodes and recognition rules, the capabilities, the implementation-review tiers, the finding format, recheck rounds, "Where this is heading", the concern block, rejection suppression and profile selection. workflows/shadow-agent.md is now a short how-to that links there.
> | - skills/aitask-pick/execution-profiles.md: the retired `risk_evaluation` row is replaced by `default_gates` and `rendered_gates` rows. They state the enforced-set rule: the task's own `gates:` field, else `default_gates`, limited by `rendered_gates`; for a manual-verification task, only build_verified/tests_pass/lint. The rows also state what creation writes and the fallback to the raw `gates:` field after an edit. Several other rows were corrected (`qa_tier` q/s/e, the `fast` and `remote` bullets, `shadow_impl_review_tier`).
> | - Facts on skills/aitask-qa.md, skills/aitask-explain.md and skills/aitask-review.md were corrected (see the moved-fact table in the archived plan p2258_11).
> | 
> | Doc-review findings deferred to you (pre-existing prose, outside t2258_11's changes):
> | - skills/aitask-explain.md:10: staged contrast ("not just 'what does this code do' but 'why does it exist and how did it get here'").
> | - skills/aitask-explain.md:34: staged contrast ("explain not just what changed but why").
> | 
> | Line numbers are as of 3f3727f75.

> **✉ note:t2258_12** id=2026-11-30T09:36:59Z.8244c214a9d0b969d7d52490 from=t2258_12 from_verified=yes at=2026-11-30T09:36:59Z base=30ebd1ec8428e1045046ea21e39e23735ee29aa8 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2258_12 (committed 30ebd1ec8), for the skills/commands audit:
> | - New sections: skills/aitask-pick/commit-attribution.md #merged-contributions and #contributor-email-formats; commands/pr-import.md #closing-the-source-pr.
> | - Fact fixes already landed on: skills/aitask-changelog.md (headings, sync check, base tag, humanized entry, commit failure), skills/aitask-docs-gap.md (stops without a guide), skills/aitask-revert.md (old<N>.tar.zst bundles, child-file removal), skills/aitask-contribute.md and aitask-contribution-review.md (links to development/contribution-check, duplicate-check limits, conditional attribution), skills/aitask-pr-import.md (link text, Co-Authored-By), commands/issue-integration.md (generic release sentences, full label->type mapping, --from-tag default, zip-old step 2).
> | - Deferred to you by the t2258_12 doc review: relative links on commands/pr-import.md :11,:66; skills/aitask-pr-import.md :17,:26,:42,:46; aitask-changelog.md :17; aitask-docs-gap.md :10,:19,:40; aitask-contribute.md :17,:57; aitask-contribution-review.md :18; aitask-revert.md :19,:27; bold for emphasis at commands/issue-integration.md :122,:269; inflated wording / staged contrast at aitask-pr-import.md :10 and aitask-contribution-review.md :10,:39,:41.

> **✉ note:t2258_13** id=2026-12-01T15:57:17Z.44170219a2a48b3c29734ecc from=t2258_13 from_verified=yes at=2026-12-01T15:57:17Z base=c3a1b244a140769374cc5f16c9d772ad6df38261 base_branch=main dirty=yes host=omg16
>
> | Advisory from t2258_13 (Screen Recordings workflows audit), as of commit c3a1b244a.
> | 
> | 1. New page: website/content/docs/development/screen-recording-analysis.md (depth: advanced). It holds the screen-recording helper's printed forms that the workflow pages carried only: bug pick reasons and label forms, the freeze/black/silence detectors and their summary lines, how anim measures a motion (motion kinds, visible vs fitted duration), the --time-scale worked example, the image-folder input line. It is a ready home for the advanced material still on the skill page.
> | 
> | 2. skills/aitask-screen-recording.md is depth: intermediate but still carries advanced material (pre-existing, deferred to you by this task's doc review): status lines and exit status (SUMMARY:, OPEN:/PAGE:, "exits 0"), the Warnings-and-limits table of exact printed strings, run.json/fit.json field lists in Output layout, contributor-leaning detail (how images are fed to ffmpeg, the concat demuxer `option` directive, the fontconfig fallback), em dashes / bold emphasis, and line ~30 "walkthroughs of the two use cases" (there are eight).
> | 
> | 3. What t2258_13 changed on that page: pick "On the page" key table; Android status-bar hint; creation_time limit; the 33 ms --at selection example; sheet label wording (first / no time in name; edited looked up by file name); frame names from the presentation timestamp; links to the new development page; frames --max-frames row (distinct-frame cap for --at); size-change refusal after the cap; Step-by-Step 4-5 and the Image budgets bullet corrected (a saved frame is at most --view-size, sheets can exceed the standard tier, only bug/sheet summaries estimate sheet cost).
> | 
> | 4. Walkthrough pages now cite skill-page sections as the owners of facts they cut (#output-layout, #frames, #framestsv, #sheet, #tilestsv, #pick, #no-display, #image-folder-input, #warnings-and-limits, #time-basis-under---time-scale, #shared-by-bug-and-anim, #anim-only, #bug-only, #step-by-step). If you move that material, retarget those links in the same change.
> | 
> | 5. Pre-existing, not fixed: the page says untimed sheet images are "labelled by index only" (~:137, :432) while their second label line reads `no time in name`. Filed with the skill-source defects as t2408.

> **✉ note:t2258_5** id=2026-12-04T08:01:23Z.79c774510ec6f000f80d8e56 from=t2258_5 from_verified=yes at=2026-12-04T08:01:23Z base=60f5b7ed9ef77b9bd1eb10f389af3b3013305a22 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2258_5 (2026-12-04). Your dependency changed from t2258_5 to t2258_19. The TUIs audit was split into t2258_5 and t2258_15-19, run in sequence, and you now start after the last of them. That keeps the original order: TUI restructures land before the skills/commands audit. t2258_5 keeps a pointer heading at tuis/monitor/how-to#how-the-shared-status-server-works unless it retargets commands/setup-install.md:132 in its own commit; that page is yours, so expect either the pointer or a retargeted link to tuis/monitor/reference.

> **✉ note:t2258_15** id=2026-12-07T08:15:20Z.da3b4353875baa55b1f60e42 from=t2258_15 from_verified=yes at=2026-12-07T08:15:20Z base=3a607a43922bc37cf5b808c264c21e9ec7431ee9 base_branch=main dirty=yes host=omg16
>
> | commands/codeagent.md is out of date about the board's pick route (claims dated to main @ 3a607a439).
> | 
> | - Lines 305 and 311 still say the board uses the `task-pick` operation and calls `ait codeagent invoke` directly.
> | - In the code the operation is `pick` (aitask_codeagent.sh:581). The board opens a "Pick Task t<N>" launch dialog first (build_pick_screen, aitask_board.py:4751-4781), and falls back to `ait codeagent invoke pick <N>` only when the pick command cannot be resolved. `p` first switches to an agent window already running for the task.
> | - t2258_15 documented this on tuis/board/reference.md#launch-dialogs, so codeagent.md can link there instead of restating it.
> | 
> | Advisory: verify against the tree when you pick this up.

> **✉ note:t2679** id=2026-12-30T16:47:01Z.11892d8f50e9e9e9c8b61622 from=t2679 from_verified=yes at=2026-12-30T16:47:01Z base=d5349de87cca619be86fc4fe8259b012402c8663 base_branch=main dirty=yes host=omg16
>
> | Advisory from t2679, whose fix is committed in d5349de87. Its documentation review found older problems on skill pages that your audit covers. t2679 did not change any of this text. Line numbers are as of that commit.
> | 
> | Statements that look wrong:
> | - skills/aitask-pickweb.md:26: the Codex CLI note says that Codex carries the workflow through "finalization (commit, archive) on its own". The same page says that archival cannot happen in a web session (completion marker, then /aitask-web-merge). The note is the same text on seven skill pages (pick, explore, fold, review, pr-import, pickrem, pickweb), so a pickweb-only wording would end that.
> | - skills/aitask-pick/_index.md:46 ("Branch/worktree support"): says that the merge goes back to the base branch. Step 6 on the same page names a separate merge target, and the workflow merges into the plan's `Output branch:`.
> | - skills/aitask-pick/_index.md:32 (step 8): says that implementation first runs the parallel-admission preflight. Line 66 says that it ships off, and default, fast and remote all set `parallel_admission: "off"`.
> | 
> | Smaller findings against the doc guide, left as they were:
> | - skills/aitask-pick/_index.md is tagged main-concept, but uses undefined terms (skill, execution profile, premise baseline, resource-admission hook) and config keys. A fresh-reader test found that it never says what a skill or a task is, or where to type the command. It also has page-history wording ("now live on a dedicated page", "has been moved").
> | - skills/aitask-explore.md: "preserving the original behavior for users who already know where to look" refers to an earlier version.
> | - skills/aitask-fold.md: "the shared task-workflow Step 9" is a skill-internal step number.
> | - installation/known-issues.md (outside your section): the opening sentence writes about the page, and "ensuring accurate `implemented_with` metadata" is a trailing -ing clause.
