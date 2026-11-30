---
Task: t2258_12_audit_workflows_git.md
Parent Task: aitasks/t2258_doc_audience_levels_and_readable_prose.md
Sibling Tasks: aitasks/t2258/t2258_*_*.md
Archived Sibling Plans: aiplans/archived/p2258/p2258_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-11-29 19:25
---

# t2258_12: Workflows audit, Git group

## Context

This child was split from t2258_4 at its planning (2026-11-12). It audits the six
Git-group pages of `website/content/docs/workflows/` (821 lines) against the
level model in `aitasks/metadata/doc_update_guide.md`, and reviews them with
`aitask-docs-review`. The binding method is the task body's "Method
(binding)". The plan reuses the t2258_11 machinery: change units behind a
per-file snapshot gate, parallel restructure agents on disjoint file sets
working from one brief, an independent review, and survival agents per file
set with frozen-origin claim ids, a verdict ledger and a coverage check. The
scratchpad tools come from t2258_11's session and are already copied into this
session's scratchpad: `gate.sh`, `removed_blocks.py`,
`revalidate_verdicts.py`, `coverage.py`, and that task's restructure and
step-review briefs for reference.

## Verification of the existing plan (verify path, 2026-11-29, main @ 3f3727f75)

The pending plan was a skeleton: the right steps, with no inventory or design.
Checked against the tree:

- **Shared-file gate at planning.** All six sources and every candidate
  destination are clean. Files dirty from other sessions:
  `commands/task-management.md`, `skills/aitask-{pickweb,web-merge}.md`,
  `tuis/sitrep/*`, `workflows/{claude-web,sitrep}.md` and
  `aidocs/framework/{cross_repo_references,sitrep}.md`. None of them is a
  destination here, and the gate runs again before every unit.
- **In-flight work.** t2264 (Implementing) fixes the GitHub label listing in
  `aitask_contribution_check.sh`, so that more than 200 labels are read. The
  page's rule ("only `area:`/`scope:` labels that already exist are applied")
  stays true. Re-read the script at edit time, and do not edit it.
- **t2251 (Ready, not in flight) owns Bitbucket issue retirement**, including
  the site's Bitbucket-issue mentions on `issue-tracker`,
  `contribute-and-manage/_index`, `commands/issue-integration`,
  `skills/aitask-contribute` and others. The issue scripts still accept
  `bitbucket`, while Bitbucket Cloud's issue API is gone (only the
  contribution check refuses it, from t2247). **Rule here:** a rewrite does not
  add any new claim that Bitbucket issues are supported. Where a page names
  the platforms of an issue feature and the step does not need the list, it
  says "your issue tracker". A Bitbucket-issue fact that moves keeps its
  wording, and its new location goes into an `ait note` to t2251 (Step 8).
  Bitbucket **pull requests** stay supported (`ait pr-import --source
  bitbucket`, decline on archival).
- **Fact error, releases (major).** The page presents the aitasks repository's
  own release scripts as the reader's steps: `./create_new_release.sh`,
  `./wait_release_and_notify.sh`, `./website/new_release_post.sh`,
  `.github/workflows/{release,hugo}.yml`, the blog post, the landing page, and
  a walkthrough of aitasks v0.4.0 with real task ids. None of these ship to a
  project (`seed/` and the release tarball do not contain them). `/aitask-changelog`, `/aitask-docs-gap` and
  `ait release-notify` (with its per-project publication policy in
  `project_config.yaml`, `lib/release_publication.sh`) work in any project.
  **User decision (2026-11-29):** rewrite the page as the how-to for any
  project, and move the aitasks-repo release mechanics to a new contributor doc,
  `aidocs/framework/release_process.md`.
- **Misplaced reference material, contribution-flow (AP5).** About two thirds
  of the page is reference material: the metadata block and its field table,
  scoring weights, thresholds, bot-comment contents, the `overlap-results`
  format and its idempotency rules, the `aitask_contribution_check.sh` flag
  table, per-platform CI triggers, concurrency and tokens, the platform matrix
  and "Programmatic Integration". `skills/aitask-contribute.md` and
  `skills/aitask-contribution-review.md` send readers to it for "technical
  details". The guide forbids that: a reference page must not depend on a how-to
  for its own rules. The site tells readers to run the script and the helper,
  so this is public architecture, not contributor-only. **User decision:**
  create `development/contribution-check.md` (`advanced`) and retarget both
  skill links.
- **Internal step numbers.** `pr-workflow` uses "Step 8 of task-workflow" and
  "Step 9 of task-workflow".
- **Facts with no owner page.** Multi-contributor attribution (`contributors:`
  list, "Also based on contributions from: …"; `contributor-attribution.md`
  §Multi-Contributor) is missing from `skills/aitask-pick/commit-attribution.md`,
  which owns commit attribution. `related_issues` / `contributors` are not in
  `development/task-format.md`; no rows are added there (vocabulary scan).
  Those fields go to `skills/aitask-contribution-review.md` and
  `commit-attribution.md` instead.
- **Facts to check during the edit** (sample, not exhaustive): issue-import's
  label-to-type list and `feature` fallback; the four issue-update choices;
  that the issue is not closed automatically (the workflow *offers* to update
  it); `skills/aitask-revert.md`'s `old.tar.gz` (the archive bundle is
  `old.tar.zst`); the disposition "also removes all archived child files";
  `/aitask-changelog`'s main-sync check and optional `CHANGELOG_HUMANIZED.md`
  entry, which the skill and workflow pages omit; the changelog headings
  (Features / Bug Fixes / Improvements / Documentation?); the platform
  noreply-email formats; and what the PR close comment contains.
- **Inbound anchors.** No page outside the group links to an anchor on these
  pages. Page-level links come from `overview.md`, `workflows/{_index,repo-maintenance,work-report}.md`,
  `commands/issue-integration.md` and seven `skills/` pages, and they are
  unaffected. The only internal anchors are `contribution-flow#manual-setup`
  and `#bitbucket`; they are retargeted with the edit. Re-grep
  `website/content aidocs` for `<page>[^)]*#` before any heading rename.
- **`commands/issue-integration.md:128`** says "In the aitasks repository
  itself this runs automatically at the end of `./create_new_release.sh` (see
  Releases)". `:259` says "`--check-version` used by `create_new_release.sh`".
  Both are contributor-only facts that move to aidocs (sentence rewrite, U-C2).
- **Guide prose example.** `revert-changes.md:42` is the source of the guide's
  "Inflated importance" Before. The rewrite fixes the page. The guide keeps its
  quote, which was taken from our pages (precedent: t2258_9 rewrote the
  freeze-page source of the staged-contrast example).
- **No fresh-reader runs.** No page is or becomes `main-concept`, so
  `--budget 0`.

### Plan review by the user (2026-11-29), four concerns, all confirmed

1. **Fallbacks (blocking).** U-A1 could cut the contribution reference while
   U-A2 failed its gate, and U-C3 could do the generic rewrite while U-C1 fell
   back. Both would leave links that promise material the source no longer has.
   Fixed: Step 1's conditional-cut table (each cut requires its destinations
   and promising-link retargets; defined fallbacks keep the passage, in a
   `## Details` section where needed), plus a combined-fallback check
   (`check_fallbacks.sh`) in the commit gate.
2. **Release notification tag (blocking).** Confirmed: `--tag` defaults to the
   latest `v*` tag (`aitask_release_notify.sh:69`), so a bare `--dry-run`
   could preview a different release. Fixed: preview and post use the same
   explicit `--tag vX.Y.Z`. The step is optional and states that it needs a
   release published on GitHub or GitLab (`lib/release_publication.sh:212-213`)
   and the designated machine.
3. **Changelog branch (blocking).** Confirmed: `aitask_changelog.sh:102-112`
   gathers `tag..HEAD`, and the skill checks only `main..origin/main`
   (`SKILL.md:20-29`). Fixed: step 1 tells the reader to switch to the
   release branch and update it from its remote.
4. **Changelog completion message (follow-up).** Confirmed
   (`SKILL.md:328`). Fixed: Step 8 creates a separate skill task, and this
   child leaves the skill unchanged.

### Plan review by the user, round 2 (2026-11-29), three concerns, all confirmed

5. **Contribution move order (blocking).** U-A1 both created the page and cut
   the source, while the fallback made the cut wait for U-A2. Fixed: U-A1 only
   creates the destination, U-A2 only updates the links, and U-A3 makes the
   conditional cut once both have reported. The releases units already have
   this order (U-C1 destination, U-C2 links, U-C3 cut).
6. **Outcome-aware verification (blocking).** The final check required the
   new skill links even when the supported fallback kept the old ones.
   Fixed: the Verification links/content item asserts per actual outcome
   (`unit_outcomes.tsv`): the new target only when the retarget landed, and the
   retained passages otherwise. `check_fallbacks.sh` implements the same
   assertions.

### Plan review by the user, round 3 (2026-11-29), one concern, confirmed

8. **Cut and creation outcomes (blocking).** The success row still asserted
   that the source material was gone even when the cut unit was deferred
   (contribution-flow dirty), and both new pages were required even when
   their creation fell back. Fixed: the cut units have their own recorded
   outcome (`landed` / `fallback` / `deferred`), source removal is asserted
   only for a landed cut, each new page is required only if its creation
   landed, and a deferred cut checks the links that landed and records the
   retained material in the skipped-page ledger.

### Plan review by the user, round 4 (2026-11-29), one concern, confirmed

9. **Creation fallback vs `claim-new` (blocking).** Requiring the target to
   be absent after a creation fallback could never pass when another session
   had created the path first, and that is exactly the case in which
   `claim-new` refuses (`gate.sh`: `exists` / tracked → `GATE_FAIL`). Fixed: a
   fallen-back creation is verified by this task's own footprint (no gate
   record, no write, no added link into the path), and the conflict goes to
   the skipped-page ledger, with the Step 7 re-check treating a clean
   committed file as an existing destination.

### Plan review by the user, round 5 (2026-11-29), one concern, confirmed

10. **Unused `expect-absent` claim (blocking).** Reproduced by the user with
    the copied gate: `claim-new` succeeds, another session creates the path,
    `check` returns `GATE_FAIL:appeared`, and `status` still lists
    `expect-absent`. Requiring no status entry would fail that valid
    fallback. Fixed: an unused `expect-absent` claim is accepted (never
    `created` / `existing`, so no audited write), the path must be outside the
    commit pathspec, and both the Verification rule and Step 1's
    combined-fallback link check are scoped to links this task added or
    retargeted.

### Plan review by the user, round 6 (2026-11-29), one concern, confirmed

11. **Destination retry after `appeared` (blocking).** Reproduced by the user:
    Step 7's `claim` on the now-clean path returned `GATE_FAIL:already-claimed`
    because the unused claim was still present. Fixed: a guarded
    `gate.sh release-unused` verb (expect-absent only, no `last`/`base`, not
    in the pathspec, no task-added link) clears just that scratch claim before
    a fresh `claim`; the other session's file and every recorded write are
    left alone.

### Plan review by the user, round 7 (2026-11-29), one concern, confirmed

12. **Retry order (blocking).** Verified by the user: a `claim-new` refused
    with `exists` leaves no gate entry, and a direct `claim` succeeds once the
    page is committed. `release-unused` refuses that case, so "always release
    first" would block. Fixed: Step 7's retry decision table (no entry →
    `claim`; eligible unused `expect-absent` → `release-unused` + `claim`;
    anything else → stop and ask, preserving the entry), and the Verification
    refers to that decision.
7. **Changelog base tag (blocking).** Confirmed (`aitask_changelog.sh:19-20,101-104`;
   the skill passes no `--from-tag`). Fixed: releases states the
   highest-local-tag scope before the procedure, and adds a short section for a
   maintenance line (`ait changelog --gather --from-tag …`) and a first release
   (manual entry). The skill's lack of a base-tag choice and its no-tag stop are
   added to the Step 8 follow-up task.

## Inventory (measured at 3f3727f75, before any edit)

rows/em/bold/### = table rows, em dashes, bold spans, `###` headings. AP = Diátaxis anti-pattern.

| Page | Lines | rows/em/bold/### | depth | Type | Verdict | Violations |
|---|---|---|---|---|---|---|
| `contribute-and-manage/contribution-flow` | 235 | 38/21/32/13 | advanced (kept) | how-to | **restructure** | AP5: metadata field table, scoring and thresholds tables, bot-comment contents and `overlap-results` format with the idempotency/read-failure rules, CLI flag table, per-platform CI trigger/concurrency/token lists, platform matrix, "Programmatic Integration" (format spec for third-party tools). Two skill pages depend on it for rules. "Reviewing with …" restates the skill's 10 steps (the skill page has them). The label-dropping explanation is repeated three times (L49, L102, L112). Prose: decorative bold (`**idempotent**`, `**or**`, "does **not**"), "Together they help…", em dashes. |
| `contribute-and-manage/_index` | 149 | 10/12/18/4 | **none** (must add) | overview | **restructure** (condense) | An overview with 149 lines of content: four `###` paths with flows and the `/aitask-contribute` six-step list (duplicates the skill page); a 35-line ASCII lifecycle that repeats the paths; an attribution section (behaviour detail of `skills/aitask-pick/commit-attribution`); a comparison table that argues for the feature; "When to use" repeats the paths. Fact to check: "Issue auto-closed" (the workflow offers it). Platforms of issue features named (t2251 rule). Prose: "complete toolkit", "streamlined contribution lifecycle", "**No fork required.**", relative links. |
| `pr-workflow` | 152 | 5/8/10/5 | advanced → **intermediate** | how-to | **restructure** | AP2: "Motivation" argues for the feature with two lists. Internal step numbers (Step 8, Step 9). The end-to-end diagram repeats the paths. The metadata field table is already on `development/task-format.md:69-71`. Platform email formats and PR-close comment contents are behaviour detail (→ `commit-attribution` / `commands/pr-import`). The platform examples repeat the batch block. Prose: "proper attribution", em dashes, relative links. |
| `releases` | 142 | 0/18/21/6 | advanced → **intermediate** | how-to | **rewrite** (generic) | The fact error above (the aitasks repo's own release scripts as the reader's steps); the walkthrough uses aitasks' real release and task ids (the guide requires generic example names); the "Where the Data Comes From" diagram repeats the steps; AP2: "most tedious tasks… The key insight". Missing: `ait release-notify` as the reader's own step with `--dry-run` and the publication policy; the skill's optional informal entry. Prose: "**The key insight:**", "automatically", relative links. |
| `revert-changes` | 116 | 8/29/23/3 | advanced → **intermediate** | how-to | **restructure** | Two walkthroughs (complete, partial) that differ by example and repeat the five-stage list (how-to growth sign); a "When to Use" list and a git-revert comparison table that argue for the feature; three `###` dispositions already on `skills/aitask-revert`; Tips repeat the body. Prose: the guide's inflated-importance example (L42), "This is the most common choice", "It costs nothing", bold labels, relative links. |
| `issue-tracker` | 27 | 0/4/4/0 | advanced → **intermediate** | how-to | **minor** | Opening "fully supports … seamless round-trip"; step 1 carries the label-to-type mapping, and step 3 the git-log commit detection (both behaviour detail for `commands/issue-integration`: keep them there as already-stated or moved); step 4 says "release ledger" with no link to its section; platform list (t2251 rule); relative links. |

**Retags.** `pr-workflow`, `releases`, `revert-changes` and `issue-tracker`
drop to `intermediate`, following the t2258_9 and t2258_10 precedent. Their
reader has taken tasks from pick to archive and now imports a PR, releases or
reverts. After the moves each page holds only what `intermediate` allows:
flags, config keys, the frontmatter fields the user reads, and failure cases
in prose. `contribution-flow` keeps `advanced`: its reader maintains the
project's CI setup (templates, tokens, setup's update rules), which is the
`advanced` persona. `contribute-and-manage/_index` gets `depth: [intermediate]`.
The new `development/contribution-check.md` is `advanced`.

## Steps

### Step 1: Shared-file gate, by change unit, against a per-file baseline

`scratchpad/gate.sh` (copied from t2258_11) provides `claim` / `claim-new` /
`check` / `record` / `status`, with a per-file `base` and `last` under
`scratchpad/gate/` and task-data files handled through `./ait git`. Before a
unit starts, `claim` / `claim-new` (first touch) or `check` (later touch) runs
on every file of the unit, and `record` runs after each edit. A unit with a
file that fails the gate applies its fallback and enters the skipped-page
ledger.

| Unit | Files | Content | Fallback when a file fails the gate |
|---|---|---|---|
| U-A1 | new `development/contribution-check.md` | **destination only:** create the reference page (design below) from the workflow's material and the code. The workflow is not edited in this unit | the page is not created (U-A2 and the U-A3 cut then fall back) |
| U-A2 | `skills/aitask-contribute.md`, `skills/aitask-contribution-review.md` | **link updates:** retarget the "technical details" links to `development/contribution-check` (only if U-A1 landed); add or check the skill facts the workflow drops (the `related_issues` / `contributors` fields of a merged import, "at most one task per run", the list-issues rule); correct wrong facts | the links stay on the workflow page |
| U-A3 | `workflows/contribute-and-manage/contribution-flow.md` | **the conditional source cut and the how-to rewrite**, run only after U-A1 and U-A2 have both reported an outcome. Both landed → cut the reference material and link the new page. Otherwise → the Step 1 conditional-cut fallback (U-A1 failed: nothing moves, prose/level fixes only; U-A1 landed and U-A2 failed: the material stays in a closing `## Details` section that links the new page) | see the conditional-cut table; if contribution-flow itself fails the gate, the cut is `deferred` and recorded in the ledger |
| U-A4 | `workflows/contribute-and-manage/_index.md` | condense the overview, add `depth: [intermediate]` | — |
| U-B1 | `skills/aitask-pick/commit-attribution.md`, `commands/pr-import.md` | add multi-contributor attribution (the `contributors:` list, the "Also based on contributions from" line, primary = `contributor`) to commit-attribution; check that the noreply-email formats and the PR close/decline comment contents exist on an owner page, and add them where missing (commit-attribution for the emails; `commands/pr-import` or commit-attribution for the close comment, wherever the closing code is documented) | the facts stay on the workflow pages |
| U-B2 | `workflows/pr-workflow.md` | the how-to rewrite and the retag | the page is dirty → the cut is `deferred` (no edit), recorded in the ledger; links that landed are kept and checked |
| U-B3 | `workflows/issue-tracker.md` | the minor rewrite and the retag | — |
| U-C1 | new `aidocs/framework/release_process.md` | the aitasks-repo release mechanics (design below) | — (new file; if it cannot be created, the facts stay on the site page and the ledger records it) |
| U-C2 | `commands/issue-integration.md` (L128 and L259 sentences only), `skills/aitask-changelog.md`, `skills/aitask-docs-gap.md` (facts only) | rewrite the two `create_new_release.sh` sentences in generic terms (run release-notify after you publish a release; `--check-version` tells a release script whether `CHANGELOG.md` has the entry); add the main-sync check and the optional informal entry to the changelog skill page if they are missing; check the facts | the sentences stay, and the ledger records them for t2258_6 |
| U-C3 | `workflows/releases.md` | the generic rewrite, the retag and the conditional cut (after U-C1 and U-C2 report) | the page is dirty → the cut is `deferred` (no edit), recorded in the ledger; links that landed are kept and checked |
| U-C4 | `skills/aitask-revert.md` (facts only), `workflows/revert-changes.md` | fix the `old.tar.gz` and child-removal facts on the skill page; rewrite and retag the workflow page | the skill facts stay unfixed; the ledger records them for t2258_6 |
| U-D | `workflows/_index.md` | Git bullets, only where a page's description changes (keep position and wording style) | leave the bullet; update the frontmatter `description` anyway |
| U-G | `aitasks/metadata/doc_update_guide.md` (task-data context) | the Step 3 lessons | the lessons go to Final Implementation Notes for t2258_8 |

**One writer per file at a time.** Every file has exactly one owner during
Step 2: Agent A owns U-A1 to U-A4, Agent B owns U-B1 to U-B3, Agent C owns
U-C1 to U-C4, and I own U-D, U-G and the plan. Before launching, I assert that
the three file lists are disjoint. **A link into another unit's output is
written only after that unit has landed**, and otherwise points where the
content still is. Each agent runs its units in table order, with its how-to
rewrites last.

**Cuts are conditional on their destinations and on the link updates they
need (plan review 2026-11-29, concern 1).** A source passage is removed only
when every destination it moves to has landed, **and** every inbound link
whose text promises that passage has been retargeted in the same pass. Each
pair is gated as one group before any cut: `claim`/`check` passes on all of
its files first, and if any file fails, the source keeps the passage.

| Source cut | Requires (all landed) | If a requirement fell back |
|---|---|---|
| contribution-flow: the reference material (metadata, scoring, comment format, CLI, CI per platform, matrix, programmatic blocks) | U-A1 (new page created) **and** U-A2 (both skill links retargeted) | U-A1 failed → nothing moves; the page keeps the material and only gets the prose/level fixes. U-A1 landed but U-A2 failed → the material stays on contribution-flow in a closing `## Details` section (the page is `advanced`), which links the new page; the skill links still resolve to that material, and the ledger records the owed retarget |
| contribution-flow step 10 and `_index` "Contributor Attribution": the merged-contributor facts (`contributors:`, secondary contributors line) | U-B1 (commit-attribution subsection), a **cross-agent** dependency: Agent A edits these two passages only after Agent B reports U-B1's outcome, and I relay it | U-B1 failed → the merged-contributor facts stay in place on both pages |
| pr-workflow: noreply-email formats, close/decline comment contents | U-B1 (owner page states them) | the facts stay on pr-workflow |
| releases: the aitasks-repo release mechanics (create_new_release, wait/notify script, workflows, blog, landing page) | U-C1 (aidocs page created) **and** U-C2 (the `issue-integration.md:128` sentence, which links Releases for `create_new_release.sh`, rewritten) | U-C1 or U-C2 failed → releases still gets the generic procedure, but keeps the aitasks-repo material in a closing `## Details` section titled for the aitasks repository's own release, so the `:128` link still reaches what it promises; the ledger records it |
| `issue-integration.md:259` `create_new_release.sh` mention | U-C1 | the sentence stays |
| revert-changes: disposition details | already stated on `skills/aitask-revert.md` (no dependency) | — |

**Combined-fallback check before the commit.** I write
`scratchpad/unit_outcomes.tsv` (unit → `landed` / `fallback`) and check every
row of the table above against the final files with a scratchpad
`check_fallbacks.sh`. When a requirement fell back, it checks that the source
still contains the passage (each passage is matched by a distinctive sentence
recorded at planning time). When all requirements landed, it checks that each
promising link now targets the destination. It also checks that no file links
to a page or anchor whose unit fell back. That last check is task-scoped in
the same way as the Verification's creation rule: it greps only the links
this task added or retargeted (each edited file's diff against its `base`),
never every link on the site, since another session's page may legitimately
link a destination that session created. The commit runs only when this
check exits 0.

### Step 2: Restructure (three parallel agents on disjoint file sets, one brief)

A scratchpad `restructure_brief.md`, adapted from t2258_11's brief, carries:
- the level contracts: `intermediate` sources, `advanced` for
  `contribution-flow` and the new development page, and `aidocs/` for
  contributor-only detail;
- the how-to shape: goal, one numbered procedure per job with the example
  inside, outcome;
- the moved-fact table format (source#section → fact → destination#anchor →
  `moved` / `already-stated` / `corrected` / `dropped(reason)`), with every
  moved fact checked in code and cited as file:line;
- links: `relref` for new and touched links, with the `#fragment` **outside**
  the shortcode (`aidocs/framework/documentation_conventions.md`);
- prose: no internal step numbers (name the moment the reader sees);
  generic example names (frontend / backend / the docs site), never aitasks'
  own tasks, releases or scripts as the reader's material; no table rows in
  `development/task-format.md`; status lines and exact tokens only on
  `advanced` pages or in a closing `## Details` section; current state only;
- the t2251 Bitbucket rule above;
- write files directly, never through `tee | head`; gate `check` before and
  `record` after every write.

Each agent returns the files it changed, its moved-fact rows, its code-verified
corrections and its open points. I review every diff before Step 3.

**Agent A: contributions (U-A1 to U-A4).** Source of truth:
`.aitask-scripts/aitask_contribute.sh` (metadata block),
`aitask_contribution_check.sh` (scoring, thresholds, comment, idempotency,
flags, platforms), `aitask_contribution_review.sh` (`list-issues`),
`aitask_issue_import.sh` (`--merge-issues`, `related_issues`, `contributors`),
`.aitask-scripts/ci_templates/`, the contribution part of `aitask_setup.sh`
(label creation, template install and update rules, outdated-job detection),
and `.claude/skills/aitask-contribute*/`.
- **New `development/contribution-check.md`** ("Contribution Metadata and
  Overlap Check", `depth: [advanced]`, shaped like
  `development/premise-staleness.md`). Sections:
  - The metadata block: format, placement at the end of the body, the field
    table, the parse rule.
  - Which issues count as contributions: label **or** block; platforms drop the
    labels of authors without push access or membership; the `list-issues`
    output with `HAS_METADATA`; why a label filter or a marker search misses
    issues.
  - The overlap check: the weights, the thresholds, the bot-comment contents,
    the auto-label namespace rule, the `overlap-results` block, the
    idempotency and read-failure rules, and the GitLab scan's failure handling.
  - Running it by hand: `aitask_contribution_check.sh` and its flag table.
  - CI behaviour per platform: GitHub trigger, concurrency, token and CLI;
    GitLab webhook and 6-hour scan, the `api`-scope project token, `glab` with
    curl fallback; Bitbucket not available, with the stale-pipeline note.
  - What `ait setup` installs and how it treats existing files.
  - The platform matrix.

  Each fact is checked in the scripts.
- **`contribution-flow.md` keeps** (how-to, `advanced`):
  - A two-sentence intro: the goal (review and import contribution issues
    safely), what the check and the skill each do, with links.
  - `## Set up the overlap check`: run `ait setup` (what it does per
    platform in one line each); GitLab needs the project access token as
    `GITLAB_TOKEN` and the `test` stage; an edited GitHub workflow or an
    existing `.gitlab-ci.yml` is left alone, so merge the template by hand;
    manual setup copies the template paths; Bitbucket is not supported; link
    the reference for triggers and the matrix.
  - `## Find contribution issues`: do not rely on the label;
    `/aitask-contribution-review` with no number lists them all.
  - `## Review and import an issue`: one numbered procedure of the decisions
    the maintainer makes (pick the issue, check the summary and the duplicate
    warning, review related issues and the AI diff analysis, choose merge /
    single / skip, handle overlapping tasks with fold / update / ignore, and
    the import runs); the outcome: a task carrying the contributor's
    metadata, credited at commit, with a link to `commit-attribution`. Link the
    skill page for the full step list.
- **`_index.md`** (overview, `intermediate`):
  - One sentence on what the section is for (both sides of a contribution).
  - `## Choose a path`: four entries of two or three sentences each, with
    who uses it, the goal, and a link (issue-tracker, pr-workflow,
    `/aitask-contribute` skill page, contribution-flow). The
    `/aitask-contribute` steps go to the skill page (already-stated or moved).
  - `## Attribution`: one short paragraph with a link to `commit-attribution`.
  - `## Which path to use`: merges the comparison table and "When to Use"
    into a short list of plain facts (no fork or branch; the change is
    re-implemented through the task workflow; overlap detection; several
    issues from one session).

  The ASCII lifecycle is dropped once each of its claims survives elsewhere.

**Agent B: PRs, issues, attribution (U-B1 to U-B3).** Source of truth:
`.claude/skills/task-workflow/{contributor-attribution,pr-close-decline,issue-update}.md`,
`aitask_pr_import.sh`, `aitask_pr_close.sh`, `aitask_issue_import.sh`,
`aitask_issue_update.sh`, `.claude/skills/aitask-pr-import/`.
- **`commit-attribution.md`**: a "Merged contributions" subsection (primary
  contributor trailer, secondary contributors line, `contributors:` shape)
  under the contributor section, plus any missing noreply format. Checked in
  `contributor-attribution.md` and the import scripts.
- **`pr-workflow.md`** (how-to, `intermediate`):
  - An intro: the goal (turn a PR you cannot merge as-is into a task, credit
    its author), with one sentence on why instead of the Motivation lists.
  - `## Import a PR with analysis` (`/aitask-pr-import`: one numbered
    procedure, ending with "save or continue").
  - `## Import directly` (`ait pr-import` interactive and batch, with one
    block that includes the `--source gitlab|bitbucket` and `--repo`
    examples).
  - `## After the task is done`: at commit the trailer credits the author
    (link `commit-attribution`); when the task is archived you are offered to
    close the PR (decline on Bitbucket) with a comment that links the task and
    its notes.
  - The diagram, the field table and the platform sections are removed, each
    claim moved or already-stated.
- **`issue-tracker.md`** (`intermediate`): a plain intro; a four-step cycle
  with the mapping and commit-detection detail linked to
  `commands/issue-integration`; the release-ledger link; the batch examples
  kept.

**Agent C: releases and reverts (U-C1 to U-C4).** Source of truth:
`create_new_release.sh`, `wait_release_and_notify.sh`,
`website/new_release_post.sh`, `.github/workflows/{release,hugo,release-packaging}.yml`,
`aitask_changelog.sh`, `.claude/skills/aitask-changelog/SKILL.md`,
`aitask_release_notify.sh`, `lib/release_publication.sh`,
`.claude/skills/aitask-revert/`, `aitask_revert_analyze.sh`.
- **New `aidocs/framework/release_process.md`** (contributor-only, plain
  engineering prose, no frontmatter):
  - what `create_new_release.sh` does in order (changelog `--check-version`,
    VERSION bump, tag, push, wait and notify through
    `wait_release_and_notify.sh`, the retry command);
  - the release workflow (version check, tarball contents, notes extraction
    and fallback) and the Hugo deploy trigger;
  - `new_release_post.sh` (`--auto`, the landing page keeps the 3 newest,
    `CHANGELOG_HUMANIZED.md`);
  - `ait zip-old` after a release.

  Each fact is checked in the scripts. `development/_index.md#release-process`
  stays as it is (t2258_7 owns it; send a note in Step 8).
- **`releases.md`** (how-to, `intermediate`):
  - An intro: the goal (release notes written from the task data you already
    have), with one sentence on where the data comes from (commit `(tNN)` ids
    and archived plans' Final Implementation Notes).
  - **Scope stated up front (plan review 2, concern 3).** `/aitask-changelog`
    always gathers from the **highest local `v*` tag across all branches**
    (`aitask_changelog.sh:19-20,101`, `git tag --list 'v*'
    --sort=-version:refname`, not limited to tags reachable from `HEAD`),
    and it stops when there is no tag (`:102-104`, "No release tags found").
    The skill passes no `--from-tag`. So the default procedure is written for
    a project whose highest local version tag is the previous release of the
    line being released, and the page says so in one sentence before the
    procedure.
  - `## Release a version`: one numbered procedure with a generic example (a
    `v1.4.0` of a backend project; a short generic changelog snippet):
    1. **switch to the branch you will release from and bring it up to date
       with its remote.** The changelog is gathered from the latest `v*` tag
       up to the commit you have checked out (`aitask_changelog.sh:102-112`,
       `tag..HEAD`). The skill's own sync check only compares `main` with
       `origin/main` (`SKILL.md:20-29`), so it cannot catch a stale or wrong
       release branch (plan review, concern 3);
    2. run `/aitask-changelog`: draft, pick a version (checked against the
       last), handle tasks already listed, review, write `CHANGELOG.md`,
       optional informal entry;
    3. optionally run `/aitask-docs-gap`;
    4. tag and publish the release with your project's own process; the new
       `CHANGELOG.md` section can be its notes;
    5. **optional:** tell the reporters of resolved issues. This works only
       with a release published on GitHub or GitLab
       (`lib/release_publication.sh:212-213` resolves no other platform), and
       only from the designated machine when the project sets
       `release_notify_host`. Preview and post with the **same explicit tag**:
       `ait release-notify --tag vX.Y.Z --dry-run`, then
       `ait release-notify --tag vX.Y.Z`. Without `--tag` the command takes
       the latest `v*` tag (`aitask_release_notify.sh:69`), so after a
       maintenance release the preview and the posting run could cover
       different releases (plan review, concern 2). The publication-policy
       keys and the designated machine get one sentence each, linked to
       their `commands/issue-integration` sections. Agent C checks the
       platform and designation facts in code at edit time.
  - `## Other release lines and a first release`: two short entries. **A
    maintenance release** (for example `v1.3.2` after `v1.4.0` exists):
    gather with `ait changelog --gather --from-tag v1.3.1` (the documented
    `--from-tag`, `commands/issue-integration#ait-changelog`) on the
    maintenance branch, and write the entry from that output, because the
    skill would gather from `v1.4.0`. **A first release** (no `v*` tag yet):
    the gatherer stops, so write the first entry by hand (or from `git log`).
    Agent C checks both against `aitask_changelog.sh` at edit time.
  - `## Tips`: review the AI summaries; `ait zip-old` after a release.
- **`revert-changes.md`** (how-to, `intermediate`):
  - An intro: the goal (undo a finished task, fully or partly, as a tracked
    revert task).
  - `## Revert a task`: one numbered procedure with both examples inside,
    complete on `t195`, then partial by child on `t180`, with the
    area-selection alternative; the three dispositions as a short list in the
    step where you choose (the details are already on the skill page); save
    or continue; the implementing agent shows a pre-revert summary before it
    changes anything.
  - `## When plain git revert is enough`: one paragraph carrying the table's
    facts (task scope, partial by area or child, task metadata, a planned
    revert task, traceability).

  The guide's inflated-importance sentence becomes the guide's After wording.
  Tips are merged into the steps.

**Me: `workflows/_index.md`** (U-D): bullets, only where a description
changes, and each changed page's frontmatter `description` (for example the
releases description loses "Automated").

### Step 3: Feed lessons into the guide (last planned guide change)

Short additions to existing sections, only for what this group showed:
- in "How a subject spans levels": the framework's **own** release and build
  scripts (scripts in the aitasks repository that `ait setup` does not
  install) are contributor-only, even on a page about the same feature. The
  page describes the reader's own process and links the command that works in
  any project.
- in "Page types" (how-to growth signs), only if not already covered by the
  existing walkthrough sign: a block that repeats a skill's whole step list
  belongs on the skill page; the workflow keeps the decisions the reader
  makes.

U-G: `gate.sh claim` the guide (task-data context) before the edit and
`record` after it. Keep the `## Reader levels` interface lines byte-identical
and each prose-rule bullet on one line. Run
`bash tests/test_docs_review_contract.sh`. Commit by path with
`aitask_task_commit.sh`.

### Step 4: Review under the final guide

An independent agent runs `/aitask-docs-review <every edited or created site
page> --caller audit --budget 0`, over the six sources, the new development
page and the changed regions of each destination. Fix findings within the
skill's invariants; a cut fact gets a moved-fact row. Re-review each page a
fix changed. Record `level=… prose=… reader=…` and the unresolved findings per
page. Pre-existing findings on destination pages that this child did not write
go to their owners (t2258_6 skills/commands, t2258_7 development) in notes,
not into this diff.

### Step 5: depth

`grep -L '^depth:'` over the six pages and the new development page is
empty. The retags are as listed above, and destination depths do not change.

### Step 6: Links

- `cd website && python3 check_links.py --build` exits 0.
- `python3 check_link_relevance.py`: open every reported target this child
  added or retargeted, and record a verdict for each.
- `bash tests/test_website_doc_lists.sh` (new development page) and
  `bash tests/test_docs_vocabulary_coverage.sh`.
- `grep -rn 'create_new_release\|wait_release_and_notify\|new_release_post' website/content`
  shows no reader-facing step, and any remaining mention is justified in the
  plan.

### Post-phase (risk mitigations)

1. [moved_fact_survival_check] The claim-level survival check before the
   commit (method step 8), run exactly as t2258_11's post-phase (a)–(f) with
   the copied tools:
   a. `removed_blocks.py removed` against each file's frozen `base` (the gate's
      recorded edits) plus the created list (`development/contribution-check.md`,
      `aidocs/framework/release_process.md`). Cross-check against
      `git status --porcelain` and `./ait git status --porcelain`, and
      investigate any mismatch.
   b. One fresh sub-agent per file set (A, B, C, plus mine: index + guide),
      never the editor. It gets the removed blocks verbatim and the full
      current text of its set, aidocs destinations included, and classifies
      every claim `preserved` (quote + file#section) / `weakened` / `missing`.
   c. Fix every `weakened` / `missing` claim, or record it `corrected` (with
      code evidence) or `dropped(reason)`.
   d. Run 2 recomputes against `base`. Its input is the fixed claims, the newly
      removed blocks, and each edited block's earlier text.
   e. A page changed by a fix goes back through Steps 4 and 6. Recompute until
      no new removed block appears.
   f. Frozen-origin claim identity (`<file>@<origin>#<ordinal>` with a content
      hash; a `preP` snapshot is taken by `removed_blocks.py snap P` before
      **every** edit pass); a verdict ledger `survival/verdicts.jsonl`, of
      which only the newest record per `claim_id` counts;
      `revalidate_verdicts.py` (integrity, quotes still present, no newest
      weakened or missing record) and `coverage.py` (every block removed from
      `base` or any `preP` has a verdict, directly or by same-file hash
      equivalence). The commit runs only when both exit 0 and the recompute
      adds nothing.

### Step 7: Ledger close-out

**Retrying a creation unit whose path appeared.** A fallen-back creation can
leave an unused `expect-absent` claim, and `gate.sh claim` refuses any path
that already has a claim (`GATE_FAIL:already-claimed`; reproduced by the user
on a clean committed destination after `check` returned `appeared`). Before
the retry, add one guarded verb to the scratchpad `gate.sh`:
`release-unused <path>`. It removes **only** that path's scratch claim
directory under `scratchpad/gate/`, and only when all of the following hold:
- `state` is `expect-absent`;
- no `last` or `base` file exists, so no `record` ever ran for it;
- the path is not in this task's commit pathspec;
- the task's diff adds no link to it.

Anything else prints `GATE_FAIL:not-unused:<path>` and changes nothing. It
never touches the file at that path, so the other session's page stays as it
is, and it never touches any other claim, so recorded writes are preserved.
**Retry decision** for a clean, committed destination path. The path's
`gate.sh status` entry decides it:

| Gate entry for the path | Action |
|---|---|
| none (the earlier `claim-new` refused with `exists` / tracked, so nothing was recorded) | `claim` directly |
| `expect-absent`, and `release-unused` accepts it (the earlier `check` returned `appeared`) | `release-unused`, then `claim` |
| `expect-absent` that `release-unused` refuses, or `created` / `existing` | stop and ask the user; leave the entry and the file as they are |

In every case `claim` takes a fresh `base` snapshot through the normal
existing-file guard (clean at HEAD), and the unit runs as an edit of an
existing destination. Any other path's entry is never touched.

Re-check each ledger entry as a whole unit with the Step 1 gate:
- every file passes → run the unit here through the full late loop (gate,
  edits, Step 4, Step 5, Step 6, post-phase runs);
- a file this task edited has diverged from `last` → stop and ask the user;
- a file is still dirty → create a child of t2258 with `--no-sibling-dep`
  named `audit_deferred_pages_workflows_git`, carrying each pending unit
  (files, the dirty file, the owed cut, the inventory row and the design).

**Commit gate:** `gate.sh check` passes for every edited or created file; `check_fallbacks.sh` (Step 1) exits 0; the
diff against `base` shows each unit fully applied or fully in fallback; commit
by path only (`git commit -- <site and aidocs files>` for the code branch,
`aitask_task_commit.sh` for the guide and plan). Never `git restore` in this
shared worktree. Final Implementation Notes record each ledger entry's outcome
(`audited` / `follow-up t2258_<n>`), or "ledger empty".

### Step 8: Follow-up task and notes to other tasks (after the commit, if the facts still hold)

**Follow-up task (plan review, concern 4).** The shipped `/aitask-changelog`
skill still ends by telling every user to run `./create_new_release.sh`
(`.claude/skills/aitask-changelog/SKILL.md:328`), a script that only exists in
the aitasks repository. A reader of the corrected page would get conflicting
advice. Create a standalone task (`issue_type: bug`, `followup_kind:
upstream_defect` through the upstream-defect offer, or a plain batch create if
that offer does not apply): align the completion message with the project's
own release process (for example "tag and publish the release with your
project's release process, then optionally `ait release-notify --tag
vX.Y.Z`"), and let the skill take a base tag (or ask for one when the
highest `v*` tag is not an ancestor of `HEAD`) and handle a first release
with no tag instead of stopping, Claude Code skill first, and suggest porting tasks for
`.agents/` and `.opencode/` per CLAUDE.md. The plan's upstream-defect bullet
names it. The docs in this child do not change the skill.

**Notes** — use `./ait note --from 2258_12` (the `/aitask-note` skill):
- **t2251:** the new locations of Bitbucket-issue wording (the
  development/contribution-check sections, the rewritten pages), and the
  pages that now say "your issue tracker".
- **t2258_6:** the new `commit-attribution` subsection; the `aitask-changelog`,
  `aitask-revert`, `aitask-contribute*` and `issue-integration` fact fixes;
  the open pre-existing findings.
- **t2258_7:** the new `development/contribution-check.md`;
  `development/_index.md#release-process` describes the aitasks repo's own
  release, which is contributor-only now that `aidocs/framework/release_process.md`
  exists.

## Skipped-page ledger

| Unit | Files | Dirty file(s) and reason | Dirty state seen | Fallback applied |
|---|---|---|---|---|
| (none at planning) | | | | |

**Close-out (Step 7):** ledger empty. Every unit landed on the first pass (U-A1–U-A4, U-B1–U-B3, U-C1–U-C4, U-D, U-G), every conditional cut landed with its requirements (`check_fallbacks.py`: FALLBACKS_OK), and no file failed the gate. No creation unit fell back, so the `release-unused` retry path was never needed and was not added. `workflows/freeze-and-restore-agents.md` and `workflows/sitrep.md` show changes from another session (sitrep work); they are not in this task's pathspec.

## Moved-fact table (condensed; the per-claim record is the survival ledger)

Every move was checked in code by the agent that made it; `corrected` rows carry their evidence.

| source#section | fact | destination | outcome |
|---|---|---|---|
| contribution-flow #fingerprint-metadata, #automated-overlap-analysis, #scoring-formula, #overlap-thresholds, #bot-comment, #cli-usage, #finding-contribution-issues, #per-platform-configuration, #platform-support-matrix, #programmatic-integration | metadata block, discovery rule, scoring, thresholds, comment and results block, idempotency, CLI flags, CI per platform, setup's existing-file rules, matrix | development/contribution-check (new, advanced) | moved; corrected: `based_on_version` (contributor's aitasks VERSION, informational), `change_type` adds `other`, `areas` is one value, only score 0 is skipped, comment lists only existing labels, `--limit` = newest N compared, GitHub has no schedule, GitLab CI always uses curl, the user creates the schedule/trigger, block allowed anywhere, label read capped at 200 on GitHub, platform detection by URL substring, `.gitlab-ci.yml` guard is "mentions `contribution-check`" (aitask_contribute.sh, aitask_contribution_check.sh, ci_templates/, aitask_setup.sh:5893-5985) |
| contribution-flow #workflow-steps | the review skill's 10 steps | contribution-flow #review-and-import-an-issue (the decisions) + skills/aitask-contribution-review | moved / already-stated; only `/aitask-contribution-review` needs the metadata block (corrected) |
| contribution-flow step 10, _index #contributor-attribution | merged-contributor attribution | skills/aitask-pick/commit-attribution #merged-contributions (new) | moved (sequenced cut after U-B1); `contributors:` = secondary only (corrected) |
| _index #the-four-paths, #end-to-end-lifecycle, #comparison, #when-to-use | four paths, lifecycle, comparison | _index #choose-a-path, #attribution; skill pages | moved; "auto-close" corrected to an offer at archival (task-workflow/issue-update.md:8-14) |
| pr-workflow #motivation, #end-to-end-flow, #automated-lifecycle, #task-metadata-fields, #platform-examples | motivation, diagram, attribution, close comment, fields, platform blocks | pr-workflow intro/#after-the-task-is-done; commit-attribution #contributor-email-formats (new); commands/pr-import #closing-the-source-pr (new); development/task-format | moved; corrected: GitLab/Bitbucket/GitHub noreply formats (aitask_pr_import.sh:119-127,305-313,441-450), close comment contents (aitask_pr_close.sh:262-329), closing is offered, `Co-Authored-By` casing; step numbers dropped |
| issue-tracker steps 1-4 | type mapping, update choices, commit detection, ledger | same page + commands/issue-integration | kept/linked; issue-integration mapping corrected to the full list, exact-word match (aitask_issue_import.sh:188-209); `feature` is the fallback |
| releases (whole page) | the aitasks repo's own release: create_new_release.sh, wait_release_and_notify.sh, release.yml / release-packaging.yml / hugo.yml, new_release_post.sh, blog, landing page | aidocs/framework/release_process.md (new) | moved (user decision); corrected: tarball contents, blog post generated by the release script, Hugo runs only on a successful Release run (create_new_release.sh:98-107, release.yml:196-237, hugo.yml:11-29) |
| releases #walkthrough, #where-the-data-comes-from | gather range, version checks, overlap, v0.4.0 example | releases #release-a-version (generic v1.4.0), #other-release-lines-and-a-first-release; skills/aitask-changelog | moved; corrected: base = highest local `v*` tag on any branch, `tag..HEAD`, stops with no tag (aitask_changelog.sh:19-21,101-112); release-notify made optional with one explicit `--tag`, GitHub/GitLab only, designated machine (aitask_release_notify.sh:155-159,524-548) |
| commands/issue-integration :128, :259 | `create_new_release.sh` mentions | aidocs/framework/release_process.md | moved; sentences made generic |
| revert-changes (whole page) | two walkthroughs, five stages, dispositions, git-revert table, tips | revert-changes #revert-a-task, #when-plain-git-revert-is-enough; skills/aitask-revert | moved; corrected: `old<N>.tar.zst` bundles (archive_utils.sh:59), status changes only with Move back to Ready (SKILL.md.j2:391-411), git revert does not conflict silently |
| skills/aitask-changelog | headings, sync check, humanized entry, base tag | same page | corrected: eight headings, `enhancement`/`manual_verification` have none, sync check is `main` only, `CHANGELOG_HUMANIZED.md` entry (SKILL.md:20-44,85-95,250-324) |
| skills/aitask-docs-gap | guide requirement (moved from releases) | same page step 3 | moved (SKILL.md:88-94) |

## Step results

- **Step 1 (gate):** `scratchpad/gate.sh`; 22 files claimed clean (19 site pages, the guide, two new files; `skills/aitask-pr-import.md` and `workflows/repo-maintenance.md` claimed during the pass for link-text fixes). Two agent slips (several edits under one `check` on a file only they wrote), each confirmed own-edit-only. `check_fallbacks.py` (outcome-aware: creation, link and cut units read from `unit_outcomes.tsv`): FALLBACKS_OK.
- **Step 2 (restructure):** all units landed. Lines: contribution-flow 235 → 52, contribute-and-manage/_index 149 → 20, pr-workflow 152 → 56, releases 142 → 76, revert-changes 116 → 47, issue-tracker 27 → 27. New: `development/contribution-check.md` (advanced, 196 lines), `aidocs/framework/release_process.md` (175 lines), commit-attribution `#merged-contributions` / `#contributor-email-formats`, pr-import `#closing-the-source-pr`.
- **Step 3 (guide):** two lessons (a numbered list that repeats a skill's own steps; aitasks-repo-only scripts and CI workflows are contributor-only and the page names the commands that work in the reader's project). `test_docs_review_contract.sh` 87/87.
- **Step 4 (review):** independent full review (31 findings, all on lines this task wrote fixed; pre-existing ones routed to owners), then re-reviews of every fix pass (pass 1: 12 findings, pass 2: 6, pass 3: 4, pass 4: 3 nits, pass 5: 1 side finding on the setup table), each fixed and re-checked.
- **Step 8 documentation evidence rounds** (doc-review.md, frozen guide/procedure, key `224aeff4…3da8b`, budget 0, no beginner page): set = the 19 pages this session wrote (`freeze-and-restore-agents.md` and `skills/aitask-sitrep.md` excluded: another session's sitrep edits). Round 1 stamped all 19 (10 open findings on task lines, 5 of them wrong claims on the new aidocs page; one pre-existing `workflows/_index.md:8` finding deferred to t2258_7). Rounds 2-6 re-reviewed each page a fix pass changed (10, 3, 1, 1, 0 open findings); `claims_pending` pages (aitask-revert, releases) finished with `stamp-claims`. Final: 19/19 `current`, `OPEN_FINDINGS:0`, `PRESENTED:stored`.
- **Step 5 (depth):** every group page has `depth:`; retags pr-workflow/releases/revert-changes/issue-tracker → intermediate; contribute-and-manage/_index gets intermediate; contribution-flow and the new page advanced.
- **Step 6 (links):** `check_links.py --build` SWEEP PASSED after every pass; `check_link_relevance.py` reports nothing in this task's files; `test_website_doc_lists.sh` 64/64; `test_docs_vocabulary_coverage.sh` 32/32 (issue-tracker is a registered issue-type vocabulary site, so its parenthesised type list stays). No reader-facing release-script mention remains; `development/_index.md#release-process` is t2258_7's (note).
- **Post-phase (moved_fact_survival_check):** frozen-origin claim ids (`base`, `pre1`…`pre7`), verdict ledger with newest-per-claim revalidation and coverage. Run 1: 625 claims (A 287, B 116, C 222) → 52 weakened/missing (5 restored on the pages, the rest `corrected`/`dropped` with evidence). Runs 2-17 classified each fix pass's changed blocks and reopened quotes (a `preP` snapshot before every one of the 16 fix passes). Final ledger (newest record per claim): 1129 claims, 1020 preserved, 77 corrected (each with code evidence), 32 dropped (headings, rhetoric, internal step numbers, retag metadata, aitasks-repo examples, unsupported inferences); integrity errors 0, reopened 0, unresolved 0; coverage 851 removed blocks (base + pre1…pre17), 0 uncovered (315 by same-file hash equivalence).

## Verification

- This plan holds the inventory, the moved-fact table, the survival counts and
  the ledger outcomes.
- `check_links.py --build` exits 0; `test_docs_review_contract.sh`,
  `test_website_doc_lists.sh` and `test_docs_vocabulary_coverage.sh` pass.
- Every leaf page in the group, and `contribute-and-manage/_index.md`, has
  `depth:`.
- No group page presents aitasks' own release scripts, tasks or releases as
  the reader's, uses internal step numbers, or makes a new claim that Bitbucket
  issues are supported.
- **Links and content are checked against the recorded outcome of every
  unit, the cut units included** (`unit_outcomes.tsv`: each creation, link
  and cut unit is `landed`, `fallback` or `deferred`). The checks never assume
  the all-landed design (plan review rounds 2 and 3):
  - **Creation units.** `development/contribution-check.md` is required (at
    `advanced`, listed by the development index, reviewed and
    survival-checked) only if U-A1 landed, and
    `aidocs/framework/release_process.md` (survival-checked) only if U-C1
    landed. A creation unit that fell back is checked for **what this task
    did**, never for whether the path exists, because `gate.sh claim-new`
    refuses exactly when another session has already created or tracked that
    path, and because a claim can succeed and the path appear before the first
    write (`gate.sh check` then returns `GATE_FAIL:appeared` and leaves the
    state at `expect-absent`). The checks: the gate's state for the path is
    either absent (`claim-new` refused) or an **unused** `expect-absent` claim,
    and never `created` or `existing` (no `record` ran, so no audited write
    exists); the path is not in this task's commit pathspec; no link this task
    added or retargeted
    targets the path or its anchors (grep the diff against each file's
    `base`), so nothing relies on its unverified content; the source keeps
    the material, as for any fallback; and a **skipped-page ledger** entry
    records the conflict (path, "created or tracked by another session", the
    `git status` / `git log -1 -- <path>` seen at `claim-new` time). At
    Step 7 that entry follows the normal close-out: if the path is now
    committed and clean, re-plan the unit against it as an existing
    destination, using Step 7's **retry decision** (which picks between a direct
    `claim` and `release-unused` + `claim` from the path's gate entry);
    otherwise create the deferred-pages follow-up.
  - **Link units.** A retarget is asserted only if its link unit landed:
    U-A2 → both skill pages link `development/contribution-check`; U-C2 →
    `issue-integration.md:128/:259` no longer name `create_new_release.sh`.
    A link unit that fell back → the old link still targets the source page,
    and the source still holds every passage that link promises (each matched
    by its recorded distinctive sentence).
  - **Cut units (U-A3, U-B2, U-C3).** Source removal is asserted only if the
    cut unit's own outcome is `landed`. If the source file failed its gate
    (dirty from another session), the cut is `deferred`: the source keeps the
    material untouched, every link that did land is still checked against its
    new target (whose content is then a duplicate of the source, which is
    acceptable), and the retained material goes into the **skipped-page
    ledger** (path, the owed cut, the dirty state seen) for the Step 7
    close-out. If the cut ran in its fallback form, the retained passages are
    asserted in the source's `## Details` section (or in place).
  - The same three rules apply to pr-workflow (U-B1 → U-B2) and releases
    (U-C1, U-C2 → U-C3).
  `check_fallbacks.sh` implements exactly these assertions and reads the
  outcomes; it never infers a cut from its requirements.
- The recompute adds nothing after the last edit, and `revalidate_verdicts.py`
  and `coverage.py` exit 0.
- `check_fallbacks.sh` exits 0: every conditional cut in Step 1 either
  happened with all its requirements landed and its promising links
  retargeted, or kept its passage.
- `releases.md` previews and posts `ait release-notify` with the same explicit
  `--tag`, marks the step optional with its GitHub/GitLab and
  designated-machine conditions, and has the reader switch to and update the
  release branch before `/aitask-changelog`.
- `releases.md` states the highest-local-`v*`-tag scope of the default
  procedure and gives the `--from-tag` route for a maintenance line and the
  manual route for a first release.
- The follow-up task for the `/aitask-changelog` completion message exists.

## Post-implementation

Step 9: review; commit the site and aidocs files as
`documentation: Audit and restructure the git workflow pages (t2258_12)`;
commit the guide and plan by path; archive; then the Step 8 notes.

## Risk

### Code-health risk: medium
- Restructuring could lose a rule, condition or exception while about 400 lines of reference detail move to a new development page, a new aidocs page and about eight destinations · severity: low (residual, addressed by inline post-phase moved_fact_survival_check) · → mitigation: inline post-phase moved_fact_survival_check
- A survival or review fix could remove or weaken another passage. Covered by the recompute loop and frozen-origin revalidation · severity: low (residual, addressed by inline post-phase moved_fact_survival_check) · → mitigation: inline post-phase moved_fact_survival_check
- A unit could land half-applied if one of its files becomes dirty from another session. Bounded by the per-unit gate, the defined fallbacks and the whole-unit commit gate · severity: low · → mitigation: none
- Two of this task's own editors could write the same file and mask each other through the whole-file snapshot. Bounded by disjoint single-owner file lists, asserted before launch · severity: low · → mitigation: none
- Edits land on pages that later siblings own (t2258_6 skills/commands, t2258_7 development). Bounded by region-limited edits and the Step 8 notes · severity: low · → mitigation: none

### Goal-achievement risk: medium
- Moved facts may be stale (one major fact error found already: the aitasks repo's own release scripts shown as the reader's; plus Bitbucket issue support, which the scripts still offer after the service was removed). Copying a wrong fact onto an `advanced` or aidocs page makes it look authoritative. Each moved fact is checked in code and recorded `corrected` when wrong · severity: medium (residual: the survival check confirms preservation; only the per-fact code check confirms correctness) · → mitigation: inline post-phase moved_fact_survival_check
- The Bitbucket-issue wording is owned by t2251. The rule here (no new support claims; moved wording kept and reported by a note) could leave a reader-facing inconsistency until t2251 lands · severity: low · → mitigation: none
- t2264 (in flight) edits `aitask_contribution_check.sh`. A label-listing fact on the new reference could go out of date if t2264 changes the applied-label rule. Re-read at edit time · severity: low · → mitigation: none

Reassessment after the inline post-phase: both levels stay **medium**. Code health stays there because of the blast radius, and goal achievement because correctness rests on the per-fact code checks.

### Planned mitigations
- timing: post-phase | name: moved_fact_survival_check | type: test | priority: medium | effort: medium | inline_risk: low | added_complexity: low | addresses: code-health restructure fact loss (sources and destination consolidations); goal-achievement stale moved facts | desc: claim-level comparison of every removed block (sources and edited destinations) with the current file set by an independent sub-agent, before commit

## Post-Review Changes

### Change Request 1 (2026-11-29)
- **Requested by user:** six concerns (verify, then address).
  1. releases.md:42 and the changelog skill page promise a commit that fails when a changelog file is untracked.
  2. release_process.md: a missing CHANGELOG.md does not reach the generated-notes fallback.
  3. release_process.md: the wrapper's failure is not always "notification only".
  4. The contribution duplicate check matches the issue number only and misses secondary sources.
  5. The GitLab email table hides the `null+<username>` case.
  6. releases.md: /aitask-docs-gap offers the task, it does not always create one.
- **Verified:** all six confirmed in code.
  - `.claude/skills/aitask-changelog/SKILL.md:318-324` (one `git commit -- CHANGELOG.md CHANGELOG_HUMANIZED.md`, no add).
  - `.github/workflows/release.yml:198-207` (tar takes `CHANGELOG.md` unconditionally) and `:213-219` (fallback only for a missing or empty section).
  - `wait_release_and_notify.sh:90-92` (`WORKFLOW_FAILED:`, exit 2).
  - `.aitask-scripts/aitask_contribution_review.sh:555-570` (`grep "^issue:.*/<N>$"`).
  - `.aitask-scripts/aitask_pr_import.sh:305-313` (`jq -r '.[0].id'` on an empty list gives `null`).
  - `.claude/skills/aitask-docs-gap/SKILL.md:133-141` (create / choose a subset / report only).
- **Changes made:** fix pass 12 (`pre13` snapshot).
  - releases.md: the commit qualification with a `git status` check before tagging, and the docs-gap offer.
  - skills/aitask-changelog.md: step 11.
  - aidocs/framework/release_process.md: the missing-file vs missing-section distinction, and exit 2 vs the other exits.
  - skills/aitask-contribution-review.md and contribution-flow.md: the number-only match, the missed secondary sources, and the advice to verify the named task.
  - skills/aitask-pick/commit-attribution.md: the GitLab `null+` case.
- **Files affected:** the six pages above; re-reviewed in an evidence round and survival run 13.
- **Re-review of the pass:** the evidence round found two precision issues in the new duplicate-check sentence of `skills/aitask-contribution-review.md`. A secondary source's URL is also in the `contributors` list (`aitask_issue_import.sh:897-920`), and `grep -r` cannot read `ait zip-old` bundles, so a bundled task is not detected either (`aitask_contribution_review.sh:554-571`). Fix pass 13 (`pre14`) covered both on that page and on `contribution-flow.md`. The evidence round then stamped both pages, and the set was presented (19/19 current, 0 open findings). Survival run 14: 12 preserved, 3 corrected.

### Change Request 2 (2026-11-29)
- **Requested by user:** two concerns (verify, then address):
  1. `release_process.md` still said a retry is always safe, although a quick retry can duplicate a comment.
  2. The contribution-review skill page presented the `contributors` entries and the merged-import comments as unconditional.
- **Verified:** both confirmed.
  1. The "Duplicate comments" section of `commands/issue-integration.md` names a quick retry as a duplicate source.
  2. `aitask_issue_import.sh:906` skips an entry with no contributor name, and `:925-931` only warns when a post fails. `related_issues` lists every source.
- **Changes made:** fix pass 14 (`pre15` snapshot).
  1. The retry guarantee is qualified, with a pointer to the duplicate-comment limits.
  2. Skill steps 3, 9 and 10 now name `related_issues` as the complete record, and state that the contributor entries and the comments are conditional.
- **Files affected:** aidocs/framework/release_process.md, website/content/docs/skills/aitask-contribution-review.md. They were re-reviewed in an evidence round and in survival run 15.

## Final Implementation Notes
- **Actual work done:** Audited and restructured the six Git-group workflow pages against the doc guide's level model. contribution-flow (235 → 52) is now a maintainer how-to (set up the check, find contribution issues, review and import); its reference material moved to the new `development/contribution-check.md` (advanced). contribute-and-manage/_index (149 → 20) is a short overview with `depth: [intermediate]`. pr-workflow (152 → 56), issue-tracker, revert-changes (116 → 47) and releases (142 → 76) are intermediate how-tos with one procedure each and generic examples. releases was rewritten for any project (changelog, optional docs-gap, your own tag and publish, optional `ait release-notify` with one explicit `--tag`), with the highest-local-tag scope and the maintenance-line / first-release routes; the aitasks repository's own release mechanics moved to the new contributor doc `aidocs/framework/release_process.md`. Destination fact fixes: `skills/aitask-pick/commit-attribution.md` (merged contributions, contributor email formats), `commands/pr-import.md` (closing the source PR), `commands/issue-integration.md` (generic release sentences, full label→type mapping, `--from-tag` default), `skills/aitask-{changelog,docs-gap,revert,contribute,contribution-review,pr-import}.md`, `workflows/repo-maintenance.md` (link texts, relref fragments), `workflows/_index.md` (releases bullet). Two lessons added to the doc guide.
- **Deviations from plan:** `skills/aitask-pr-import.md` and `workflows/repo-maintenance.md` were added as destinations (link texts that the rewrite broke). The issue-tracker type list stayed in parenthesised form because `tests/lib/docs_vocabulary_scan.py` registers that page as an issue-type vocabulary site. The Step-7 `release-unused` verb was never needed (no creation unit fell back), so it was not added. Survival ran 12 runs (one per fix pass, 11 passes) instead of 2-3; the formal evidence rounds alone found 14 further claim errors on lines this task wrote.
- **Issues encountered:** many moved facts were stale (26 corrected claims; e.g. noreply email formats, close comment contents, "auto-close" of issues/PRs, low-score filtering, GitHub schedule, tarball contents, archive bundle format, changelog headings). Two agents batched edits under one gate `check` on files only they wrote (confirmed own-edit-only). Another session's sitrep edits appeared in `workflows/freeze-and-restore-agents.md` and `workflows/sitrep.md`; they are outside this task's pathspec.
- **Key decisions:** releases describes the reader's own release process; the aitasks-repo release goes to aidocs (user decision). Contribution reference material goes to a new `development/` page, and both skill pages link there (user decision). Bitbucket-issue wording was not extended (owned by t2251); moved wording kept and reported.
- **Documentation review:** independent `/aitask-docs-review --caller audit --budget 0` over the six sources, the new page and the changed regions of ten destinations, then a re-review after each fix pass, then the formal Step 8 evidence rounds (stamped, frozen guide) over the 19-page set; no beginner page (no fresh-reader run). Final: 19/19 `current`, 0 open findings, presented. Pre-existing findings left to owners: Bitbucket-issue claims on `skills/aitask-contribute.md`, `commands/issue-integration.md:11/72/85/95`, the issue-tracker description and the workflows index bullet (t2251); relative links on skill pages (t2258_6); `development/_index.md#release-process` (t2258_7).
- **Upstream defects identified:**
  - `.claude/skills/aitask-changelog/SKILL.md:328,341` — tells every user to run the aitasks-only `./create_new_release.sh` (Step 8 follow-up task).
  - `.claude/skills/aitask-changelog/SKILL.md:51,141-156` — no base-tag choice (always the highest local `v*` tag across branches, not an ancestor check); stops with no tag; `cat VERSION` has no missing-file path.
  - `.claude/skills/aitask-changelog/SKILL.md:318-324` — `git commit -- CHANGELOG.md CHANGELOG_HUMANIZED.md` fails when either file is untracked (first run, skipped humanized entry).
  - `.claude/skills/aitask-changelog/SKILL.md:85-93` — no heading for `enhancement` or `manual_verification`.
  - `.claude/skills/aitask-changelog/SKILL.md:20-44`, `.claude/skills/aitask-docs-gap/SKILL.md:35-58` — sync check covers `main` only but pulls into the checked-out branch.
  - `.claude/skills/aitask-docs-gap/SKILL.md` Step 3 — release-window doc diff hardcodes `website/content/docs/ aidocs/`.
  - `.claude/skills/aitask-revert/SKILL.md.j2:26-29,40-92` — only the direct-argument path unpacks a deep-archived task.
  - `.aitask-scripts/aitask_archive.sh:478-481` + `aitask_issue_import.sh:892-898` — the primary issue of a merged import is offered twice at archival (`related_issues` includes it).
  - `.aitask-scripts/aitask_contribution_review.sh:554-571` — `check-imported` misses secondary sources of a merged import; same-numbered URLs from another repo match.
  - `.aitask-scripts/aitask_contribute.sh:268` — GitLab contributor email `<username>@users.noreply.gitlab.com` differs from pr-import's `noreply.gitlab.com` form; `:692,701` records one area while the skill allows several; `:921` defaults to github in project mode.
  - `.aitask-scripts/aitask_setup.sh:270`, `lib/task_utils.sh:3248` — URL substring detection order (gitlab → bitbucket → github) misclassifies a GitHub repo whose name contains "gitlab"/"bitbucket"; `aitask_setup.sh:5901` shows readers an aitasks-repo docs path.
  - `.aitask-scripts/ci_templates/gitlab/contribution-check-job.yml:8-9` — suggests a project webhook, but the rule needs `ISSUE_IID`.
  - `.claude/skills/aitask-contribution-review/SKILL.md:38,308,310` — claims Bitbucket works (for t2251).
  - `.aitask-scripts/aitask_contribution_review.sh:358-367,410-439` — the `#N` scan also reads the check's own analysis comment, whose table links every listed issue (`aitask_contribution_check.sh:712`), so every scored issue with metadata becomes a LINKED candidate whatever its score.
  - `.aitask-scripts/aitask_pr_import.sh:305-313` — `gitlab_resolve_contributor_email` yields `null+<user>@noreply.gitlab.com` when glab returns an empty user list; unverified: GitLab's own noreply format may be `<id>-<username>@users.noreply.gitlab.com`, not `<id>+<username>@noreply.gitlab.com`.
  - `.aitask-scripts/aitask_contribution_review.sh:554-571` — `check-imported` cannot see tasks in `ait zip-old` bundles.
- **Notes for sibling tasks:**
  - t2258_6 (skills/commands): commit-attribution `#merged-contributions` / `#contributor-email-formats`, pr-import `#closing-the-source-pr` are new; the aitask-changelog / aitask-revert / aitask-contribute* / issue-integration fact fixes landed; relative links remain on several skill pages.
  - t2258_7 (development): new `development/contribution-check.md` (advanced, weight 18); `development/_index.md#release-process` still describes the aitasks repo's own release, which now lives in `aidocs/framework/release_process.md`.
  - Method: the t2258_11 machinery (per-file gate, frozen-origin claim ids, `preP` snapshot before every pass, newest-per-claim revalidation, coverage) plus an outcome-aware `check_fallbacks.py` for conditional cuts. Each fix pass needed a snapshot, a survival run and a re-review; small passes converged in 7 runs.
  - Ledger outcome: ledger empty.

