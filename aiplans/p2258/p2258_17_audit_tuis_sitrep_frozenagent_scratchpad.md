---
Task: t2258_17_audit_tuis_sitrep_frozenagent_scratchpad.md
Parent Task: aitasks/t2258_doc_audience_levels_and_readable_prose.md
Sibling Tasks: aitasks/t2258/t2258_5_*.md, aitasks/t2258/t2258_6_*.md, aitasks/t2258/t2258_7_*.md, aitasks/t2258/t2258_8_*.md, aitasks/t2258/t2258_14_*.md, aitasks/t2258/t2258_15_*.md, aitasks/t2258/t2258_16_*.md, aitasks/t2258/t2258_18_*.md, aitasks/t2258/t2258_19_*.md
Archived Sibling Plans: aiplans/archived/p2258/p2258_*_*.md
Base branch: main
Output branch: main
---

# t2258_17 — TUIs audit: sitrep + frozenagent + scratchpad

## Context

Split from t2258_5 (2026-12-03): the `tuis/` section is audited in six
sequential parts by TUI family. This part covers sitrep + frozenagent + scratchpad. Pages, depths and
the notes handed over are in the task description. Method: parent plan
`aiplans/p2258_doc_audience_levels_and_readable_prose.md` § "Common audit
method", with the tools and safeguards of the archived plans of t2258_13 and
t2258_5 (shared-file gate, fact classes, survival check, anchor preservation,
shipping-site link check, derived commit pathspec). This skeleton is verified
and expanded at pick time.

## Steps

1. **Inventory** every page (lines, depth, type, verdict, violations) into a
   table in this plan. Check each handed-over note against the tree.
2. **Shared-file gate** per page before editing (diff vs HEAD); dirty pages →
   skipped-page ledger (path, reason, dirty state seen).
3. **Restructure**: behaviour detail to the TUI's reference page, public
   architecture to `development/`, contributor-only detail to `aidocs/`;
   each how-to keeps its goal, steps and the reader's decisions; overviews
   link out. Inbound-linked headings stay as pointers unless every source
   ships its retarget. Record every moved fact.
4. **Review** each edited page with `/aitask-docs-review --caller audit`
   (fresh-reader only on `main-concept` pages), then a fix pass, and an
   independent moved-fact survival check before the commit.
5. **Links:** `cd website && python3 check_links.py --build`;
   `python3 check_link_relevance.py` for retargeted links, opening every
   reported target.
6. **Feed lessons** into the guide's examples, not ad-hoc page fixes.
7. **Ledger close-out:** re-check skipped pages; audit now-clean ones; after
   the loop settles, create one `audit_deferred_pages_tuis_sitrep_frozenagent_scratchpad` (child of
   t2258, `--no-sibling-dep`) for any still dirty, reusing an existing one.
   Record outcomes (`audited` / `follow-up t2258_<n>`) in Final
   Implementation Notes.

## Verification

- Inventory, moved-fact table and ledger outcomes are in this plan.
- `check_links.py --build` exits 0.
- Every leaf page of this child has `depth:`.
