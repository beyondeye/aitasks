---
priority: medium
effort: medium
depends: [t2258_18]
issue_type: documentation
status: Ready
labels: [documentation, web_site, doc_quality]
gates: [risk_evaluated]
anchor: 2258
created_at: 2026-12-04 10:00
updated_at: 2026-12-04 10:00
---

## Context

Child of t2258, split from t2258_5 (the TUIs audit) at its planning on
2026-12-03. The `tuis/` section has 35 pages and about 8,600 lines, far more
than one session can audit with the binding method (t2258_13 needed a full
session for 9 pages). The user split it into six parts by TUI family, run
strictly in sequence: t2258_5 (monitor + minimonitor), then board, codebrowser
+ trails, sitrep + frozenagent + scratchpad, settings + brainstorm, and finally
syncer + stats + applink + the section index. This child is the last part.
t2258_5 created `tuis/minimonitor/reference.md` and added agent cards, agent
marks and the shared status server to `tuis/monitor/reference.md`: link those
sections rather than restating them.

## Pages (measured at ef1db06ae)

| Page | Lines | depth |
|---|---|---|
| `tuis/syncer/_index.md` | 383 | intermediate (single page) |
| `tuis/stats/_index.md` | 138 | intermediate (single page) |
| `tuis/applink/_index.md` | 69 | main-concept |
| `tuis/applink/how-to.md` | 67 | **none** |
| `tuis/applink/reference.md` | 108 | **none** |
| `tuis/_index.md` | 96 | **none** (has content of its own) |

## Section-wide close-out (this child only)

- This child alone edits `tuis/_index.md`.
- It owns the section-wide `depth:` check: every leaf page under
  `website/content/docs/tuis/` must carry `depth:` when it closes, including
  pages the earlier TUI children audited (report, do not silently re-edit, a
  page another child left without one).
- Never add `diffviewer` to the TUI list.

## Notes handed over (advisory; earlier children's claims, check against the tree)

- t2258_4: `tuis/_index.md:29` omits the chatlink check panel and the `w`
  wizard. There is no chatlink TUI page; its keys (r, w, q, j, ?) and the
  check panel are on `commands/chatlink.md` § "Status TUI". Link that rather
  than adding a TUI page.
- t2258_5: the shared status server is now described on
  `tuis/monitor/reference.md`; the minimonitor has its own
  `tuis/minimonitor/reference.md`. Keep `tuis/_index.md`'s list in step with
  the pages that exist.

## Method (binding; the same as t2258_5's)

Read first:
- the parent task `aitasks/t2258_doc_audience_levels_and_readable_prose.md` and
  its plan `aiplans/p2258_doc_audience_levels_and_readable_prose.md` ("Common
  audit method");
- the archived plans of t2258_3 (concepts pilot, lessons), t2258_13 (the
  audit tools: shared-file `gate.sh`, `check_citations.py`,
  `check_retained.py`, `coverage.py`, fact classes A/B/X, the survival check)
  and t2258_5 (this split, the shipping-site link check, anchor preservation
  with pointer headings, the derived `commit_pathspec.txt`);
- the "Reader levels", "Page types", "How a subject spans levels" and "Prose
  rules" sections of `aitasks/metadata/doc_update_guide.md`.

The review skill is **`aitask-docs-review`** (`/aitask-docs-review <page>...
[--budget N] --caller audit`), not `aitask-doc-review`.

1. Inventory every page in the plan: lines, `depth`, page type, verdict,
   violations (Diátaxis anti-patterns 1/2/5 first, then 3/4; the guide's level
   contract; the prose rules).
2. Shared-file gate before each edit: diff the page against HEAD. A page dirty
   from another session is not edited; record it in a **skipped-page ledger**
   (path, reason, dirty state seen). Before closing, re-check each entry: now
   clean → audit it here (and re-run review, survival and link checks on the
   late change set); still dirty after the loop settles → create **one** child
   of t2258 with `--no-sibling-dep`, named `audit_deferred_pages_tuis_<group>`
   (here: `audit_deferred_pages_tuis_syncer_stats_applink_index`), listing pages, violations and reason, and reuse it if one
   already exists. Final Implementation Notes record each entry's outcome
   (`audited` / `follow-up t2258_<n>`).
3. Restructure: behaviour detail moves to the TUI's reference page, public
   architecture to `development/`, contributor-only internals to `aidocs/`.
   Keep a short overview that links out. Record every moved fact
   (source → destination#anchor) in the plan. A heading with inbound links
   stays as a pointer unless every link source ships its retarget.
4. `aitask-docs-review` on each edited page (fresh-reader runs only on
   `main-concept` pages, within the budget). Commit only after the workflow's
   Step 8 approval and documentation guard.
5. `cd website && python3 check_links.py --build` (mandatory) and
   `python3 check_link_relevance.py` for retargeted links, opening every
   reported target.
6. Rule refinements go back into the guide's examples, not ad-hoc page fixes.
7. `depth:` on every leaf page of this child's pages.

Never add `diffviewer` to any page. Only the last TUI child edits
`website/content/docs/tuis/_index.md`.

## Verification

- Inventory table, moved-fact table and skipped-page ledger outcomes are in the
  plan.
- `check_links.py --build` exits 0.
- Every leaf page of this child has `depth:`.
