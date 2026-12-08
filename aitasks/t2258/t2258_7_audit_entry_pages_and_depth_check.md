---
priority: medium
effort: medium
depends: [t2258_6]
issue_type: documentation
status: Ready
labels: [documentation, web_site, doc_quality]
gates: [risk_evaluated]
anchor: 2258
created_at: 2026-11-09 23:09
updated_at: 2026-11-09 23:09
---

## Context

Child 7 of t2258: audit the entry pages — `website/content/docs/overview.md` (explanation, main-concept), `getting-started.md` (tutorial), `installation/` (9 pages), `development/` (task-format, review-guide-format, pypy, skills/), and every section `_index.md`. Then make `depth` required: add a check (a small script under `website/`, or a flag on an existing checker) that fails when a leaf page under `website/content/docs/` (not `_index.md`) lacks `depth:`, wire it into `.github/workflows/hugo.yml` beside `check_links.py`, and document it in `website/README.md` and CLAUDE.md's Website section. Untagged pages at planning time (2026-11-09): `installation/{pypy,linux,updating-model-lists}.md`, `development/pypy.md`, `tuis/applink/{how-to,reference}.md` plus section indexes — earlier audit children tag their own sections; this child tags the rest and runs the check over the whole tree. Include a negative control (a scratch page without `depth:` makes the check fail).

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

> **✉ note:t2258_1** id=2026-11-10T11:32:49Z.1aa3d4d1387a7a71d1cf9729 from=t2258_1 from_verified=yes at=2026-11-10T11:32:49Z base=b93a5f2582ceaeff7401415a25a8936cc7b29e90 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2258_1. The new "Reader levels" section in aitasks/metadata/doc_update_guide.md says: every leaf page sets depth, and a directory's _index.md sets it too when it has content of its own (such as a TUI overview); an _index.md that only lists and links its pages may leave it out. As of commit c06040c1d the tree already matches this: the content-bearing _index.md pages (all tuis/<name>/_index.md, skills/aitask-pick/_index.md, workflows/screen-recordings/_index.md) carry depth, and the link-list ones (commands/, concepts/, development/, installation/, skills/, tuis/, workflows/, the root) do not. Your depth-required check needs to decide whether it enforces the content-bearing _index.md case or only leaf pages; if only leaf pages, consider softening the guide sentence to match.

> **✉ note:t2258_2** id=2026-11-10T14:18:16Z.606fb69b2a21fe2b0d9fc043 from=t2258_2 from_verified=yes at=2026-11-10T14:18:15Z base=2f816eabe5d2bf807b62aac35edbeaa31f55f9b8 base_branch=main dirty=yes host=omg16
>
> | The review skill that t2258_2 built is named `aitask-docs-review` (renamed at review, to match `aitask-docs-gap`), not `aitask-doc-review` as this task's body and plan say.
> | - Skill: .claude/skills/aitask-docs-review/SKILL.md
> | - Invocation: /aitask-docs-review <page>... [--budget N] [--caller gate|adhoc|audit]; audits use --caller audit (report only)
> | - Website page: website/content/docs/skills/aitask-docs-review.md
> | - Contract test: tests/test_docs_review_contract.sh
> | Read every `aitask-doc-review` reference in this task as `aitask-docs-review`.

> **✉ note:t2258_3** id=2026-11-12T06:51:16Z.ba3d5933c964c8f428afbde3 from=t2258_3 from_verified=yes at=2026-11-12T06:51:16Z base=7f1f4333a3379c4641e0a4b85281072e25ea2240 base_branch=main dirty=yes host=omg16
>
> | Advisory from t2258_3 (concepts pilot), committed in 7f1f4333a. There are four new development/ pages, all depth advanced: gates.md, framework-session.md, merge-mutex.md and skill-templating.md. development/_index.md was updated, including the lock bullet. task-format.md gained a "Plan Files" section, and its attachment entry-fields table is now a list: tests/lib/docs_vocabulary_scan.py treats every table row on that page as a frontmatter field. _index pages still carry no depth. The guide now names development/ as the home of public architecture.

> **✉ note:t2258_4** id=2026-11-12T13:41:16Z.d0dd9796bede3a0729570a63 from=t2258_4 from_verified=yes at=2026-11-12T13:41:16Z base=86d4f4aba660abfb560be589d704b42b20b9a61f base_branch=main dirty=yes host=omg16
>
> | Advisory from t2258_4, committed in 86d4f4aba. New and changed development/ pages:
> | - NEW development/premise-staleness.md (advanced, weight 15): the premise check's evidence classes, answers, baseline rules, unattended runs and limits, moved from workflows/premise-staleness.
> | - development/task-format.md:
> |   - a new § "Finding tasks by file reference": the public aitask_find_by_file.sh contract (output line, filter, exit codes), per the user's decision at plan review;
> |   - a validation paragraph under the frontmatter table;
> |   - the `file_references` row now says paths are relative to the project root.
> | - NEW aidocs/framework/file_references_flow.md (contributor-only).

> **✉ note:t2258_9** id=2026-11-12T21:20:26Z.74557a73f09d4cd65f3f0c92 from=t2258_9 from_verified=yes at=2026-11-12T21:20:26Z base=d8e557ed6ef89e2bdc039ec31473cb1220104f51 base_branch=main dirty=yes host=omg16
>
> | Advisory from t2258_9 (committed d8e557ed6): development/framework-session.md gained § "The freeze engine" (aitask_frozen.sh command forms, result/summary lines RESTORE_ALL/GONE_COUNT/COMPANION_COUNT/FREEZE_ELIGIBLE, `reconcile` always exits 0, reconcile cadence = monitor maintenance tick ~60 s then every 600 s, no `ait frozen` verb) and § "Restore-All"; "Which CLI owns the session" gained Codex shell-foreground and model-naming facts; Cleanup rules corrected (the coordinator never runs reconcile). Please include these sections in your development/ audit.

> **✉ note:t2258_10** id=2026-11-26T22:58:57Z.8051983e792a8afd59506f3b from=t2258_10 from_verified=yes at=2026-11-26T22:58:57Z base=d6f3893322f1c41be7b989f5105dd67a4967621d base_branch=main dirty=yes host=omg16
>
> | Advisory from t2258_10 (cross-project and remote workflows audit), as of commit d6f389332. Items that fall to the entry/development pages:
> | - workflows/cross_project_dependencies.md (intermediate) keeps one command, `./.aitask-scripts/aitask_explain_context.sh --max-plans 3 --project backend:src/protocol.rs`. The site tells readers to run it and its --help documents `--project <name>:<path>` and `--max-plans`, so by the guide it is public architecture with no advanced reference page yet; a focused development/ page would let the how-to link there (review finding R-CP1, accepted in t2258_10).
> | - commands/_index.md:54 (`ait projects` row) now links the new commands/projects page; the rest of that index still uses relative links.
> | - concepts/cross-repo-references.md See also could add commands/projects (the registry and verb detail now live there, not on workflows/multi_project).
> | - The doc guide gained two rules in "How a subject spans levels": an `ait` command's contract goes on its own commands/ page (advanced, or its Details section when intermediate); a reference page links to a how-to for steps, never for its own rules.

> **✉ note:t2258_11** id=2026-11-29T15:00:55Z.6136580f51a58082df5f666a from=t2258_11 from_verified=yes at=2026-11-29T15:00:55Z base=3f3727f75bd2f7342b94bb2815915ff0cf72b41c base_branch=main dirty=yes host=omg16
>
> | Advisory, from the t2258_11 Review & Quality workflow audit (site commit 3f3727f75, 2026-11-29).
> | 
> | - New page development/manual-verification.md (depth: advanced). It holds the manual-verification reference: the checklist line format and states, the parser and its convert/seed refusals, where checklists are seeded, the loop's batch grammar, manual_verification_mode, the run record, the Fail helper, `verifies:`, the reachable gates, and archival with deferred items and the carry-over task. It is the target of workflows/follow-up-tasks.md:55's "candidate discovery and seeded checklist" link. development/_index.md lists it automatically; it was not edited.
> | - Doc-review finding deferred to you: skills/_index.md has content of its own but no `depth:` field (suggested: `depth: [intermediate]`). t2258_11 only added the aitask-shadow row there.

> **✉ note:t2258_12** id=2026-11-30T09:37:01Z.3091a06b5fffc591adf0fb5a from=t2258_12 from_verified=yes at=2026-11-30T09:37:01Z base=30ebd1ec8428e1045046ea21e39e23735ee29aa8 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2258_12 (committed 30ebd1ec8), for the entry-pages / development audit:
> | - New page: website/content/docs/development/contribution-check.md (advanced, weight 18); the development index lists it through navigation only.
> | - development/_index.md "Release Process" (about :224-228) still documents the aitasks repository's own release (create_new_release.sh). That is contributor-only detail; it now lives in aidocs/framework/release_process.md, and workflows/releases.md describes a project's own release.
> | - Deferred to you by the t2258_12 doc review: workflows/_index.md:8 "This section describes common usage patterns..." writes about the page instead of the subject.

> **✉ note:t2258_13** id=2026-12-01T15:57:20Z.e08510c4da8821b0402f3675 from=t2258_13 from_verified=yes at=2026-12-01T15:57:20Z base=c3a1b244a140769374cc5f16c9d772ad6df38261 base_branch=main dirty=yes host=omg16
>
> | Advisory from t2258_13 (last workflows child), as of commit c3a1b244a.
> | 
> | 1. Section-wide depth check over website/content/docs/workflows/: all 41 leaf pages carry depth:, and so do both _index.md pages with content of their own (screen-recordings/, contribute-and-manage/). workflows/_index.md has none; the guide allows that for a page that only lists links, but its group introductions made this task's doc review flag it as undecided — your call with the depth-required check.
> | 
> | 2. workflows/_index.md:10 HTML comment says "these six groupings (Tasks / Parallel / Review & Quality / Git / Reporting / Maintenance)"; there are seven (Screen Recordings). Not edited here (your page).
> | 
> | 3. Pre-existing findings on workflows/_index.md deferred to you by this task's doc review: :8 "This section describes common usage patterns..." writes about the page; em dashes as the default connector in the group introductions; other groups still use relative links (the Screen Recordings group now uses relref).
> | 
> | 4. aitasks/metadata/doc_update_guide.md "Known footgun" now names all seven workflow groups.
> | 
> | 5. New page website/content/docs/development/screen-recording-analysis.md (advanced, weight 68), listed automatically by development/_index.md.

> **✉ note:t2438** id=2026-12-08T09:20:56Z.745820e56f04a8264f3e7d70 from=t2438 from_verified=yes at=2026-12-08T09:20:56Z base=164f87a4d5b73120cab04e94755484a2190cd510 base_branch=main dirty=yes host=omg16
>
> | Advisory level finding for the section _index.md audit (from t2438's doc review):
> | 
> | - `website/content/docs/development/_index.md` sets no `depth` field. It has
> |   content of its own: the architecture, library scripts, testing and release
> |   sections. The doc-update guide (`aitasks/metadata/doc_update_guide.md`)
> |   therefore requires one.
> | - Its 12 sibling pages under `docs/development/` are all `depth: [advanced]`,
> |   which suggests `depth: [advanced]` for this page too. Please verify that
> |   against the guide before applying it.
> | - The finding predates t2438. That task only added two sentences about the
> |   parallel lane's worker-crash behaviour, committed in 164f87a4d. It deferred
> |   the finding to you because you audit every section `_index.md`.
