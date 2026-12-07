---
priority: medium
risk_code_health: medium
risk_goal_achievement: low
effort: high
depends: [t2258_5]
issue_type: documentation
status: Done
labels: [documentation, web_site, doc_quality]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2258
implemented_with: claudecode/opus5_5
created_at: 2026-12-04 10:00
updated_at: 2026-12-07 10:15
completed_at: 2026-12-07 10:15
---

## Context

Child of t2258, split from t2258_5 (the TUIs audit) at its planning on
2026-12-03. The `tuis/` section has 35 pages and about 8,600 lines, far more
than one session can audit with the binding method (t2258_13 needed a full
session for 9 pages). The user split it into six parts by TUI family, run
strictly in sequence: t2258_5 (monitor + minimonitor), then board, codebrowser
+ trails, sitrep + frozenagent + scratchpad, settings + brainstorm, and finally
syncer + stats + applink + the section index. This child is the board part.
t2258_5 created `tuis/minimonitor/reference.md` and added agent cards, agent
marks and the shared status server to `tuis/monitor/reference.md`: link those
sections rather than restating them.

## Pages (measured at ef1db06ae)

| Page | Lines | depth |
|---|---|---|
| `tuis/board/_index.md` | 93 | main-concept |
| `tuis/board/how-to.md` | 510 | intermediate |
| `tuis/board/reference.md` | 840 | advanced |

`board/_index` is `main-concept`, so it gets a fresh-reader run within the
budget.

## Notes handed over (advisory; earlier children's claims, check against the tree)

- t2258_3 moved the By-Topic view description onto `board/reference.md`;
  "Has children" is described as `ait ls` output only.
  `tests/test_board_reference_doc_literals` pins literals on that page: run it
  after every edit.
- t2258_4 added § "Opening file references" (0/1/2+ Enter behaviour, session
  lookup, the no-session warning, `Codebrowser launch failed: <err>`, "last
  request wins") and a File Reference Picker row to `board/reference.md`, and
  made fact-only fixes on `board/how-to.md` (the board needs the project's tmux
  session).
- t2258_9 put the By-Trail classification glyph table and its maintainer drift
  comment on `board/reference.md`.
- t2258_10 added the `↗` card line, a "Cross-repo lines" paragraph and a `#`
  row; `board/how-to.md:256` still links workflow anchors
  (#cross-repo-dependencies-in-implementation-trails,
  #jumping-to-a-linked-trail-in-another-project) that are kept on purpose.
- t2258_5: the card's marks and status badges are described on
  `tuis/monitor/reference.md` (#agent-marks, #agent-cards); link them if the
  board describes agent cards.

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
   (here: `audit_deferred_pages_tuis_board`), listing pages, violations and reason, and reuse it if one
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

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-06T11:16:06Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-07T07:46:40Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-07T08:15:39Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:ba138b7754529784

> **✅ gate:risk_evaluated** run=2026-12-07T08:15:39Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2258_15/risk_evaluated_2026-12-07T08:15:39Z-risk_evaluated-a1.log`
