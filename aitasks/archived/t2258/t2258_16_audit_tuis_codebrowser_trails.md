---
priority: medium
risk_code_health: medium
risk_goal_achievement: low
effort: high
depends: [t2258_15]
issue_type: documentation
status: Done
labels: [documentation, web_site, doc_quality]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
folded_tasks: [2258_20]
assigned_to: dario-e@beyond-eye.com
anchor: 2258
implemented_with: claudecode/opus5_5
created_at: 2026-12-04 10:00
updated_at: 2026-12-07 18:14
completed_at: 2026-12-07 18:14
---

## Context

Child of t2258, split from t2258_5 (the TUIs audit) at its planning on
2026-12-03. The `tuis/` section has 35 pages and about 8,600 lines, far more
than one session can audit with the binding method (t2258_13 needed a full
session for 9 pages). The user split it into six parts by TUI family, run
strictly in sequence: t2258_5 (monitor + minimonitor), then board, codebrowser
+ trails, sitrep + frozenagent + scratchpad, settings + brainstorm, and finally
syncer + stats + applink + the section index. This child is the codebrowser + trails part.
t2258_5 created `tuis/minimonitor/reference.md` and added agent cards, agent
marks and the shared status server to `tuis/monitor/reference.md`: link those
sections rather than restating them.

## Pages (measured at ef1db06ae)

| Page | Lines | depth |
|---|---|---|
| `tuis/codebrowser/_index.md` | 126 | intermediate |
| `tuis/codebrowser/how-to.md` | 217 | intermediate |
| `tuis/codebrowser/reference.md` | 180 | advanced |
| `tuis/trails/_index.md` | 53 | intermediate |
| `tuis/trails/how-to.md` | 115 | intermediate |
| `tuis/trails/reference.md` | 346 | advanced |

## Notes handed over (advisory; earlier children's claims, check against the tree)

- t2258_4 added § "Creating a task from the viewer" and § "Opening a file at a
  line range" to `codebrowser/reference.md` (the selection → `--file-ref`
  table; a multi-range span runs from the lowest start to the highest end),
  and made fact-only fixes on `codebrowser/how-to.md` and `_index.md` (no
  selection of two or more lines → the whole file; "Run in terminal" / "Run in
  tmux" buttons).
- t2258_10 added `## Cross-repo entries` and `## Linked trails and the jump` to
  `trails/reference.md`, retargeted `trails/how-to.md` L34/L82 to them;
  `trails/_index.md:24` still links the workflow anchors, which are kept.
  Unverified: whether `#` works in `ait trails` (its key table has no `#` row).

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
   (here: `audit_deferred_pages_tuis_codebrowser_trails`), listing pages, violations and reason, and reuse it if one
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

## Merged from t2258_20: audit deferred pages tuis codebrowser trails


## Context

Deferred from t2258_16 (TUIs audit: codebrowser + trails). One line on
`website/content/docs/tuis/board/reference.md` was in that task's plan (unit
U-L) but could not be edited: the file had uncommitted edits from another
session at claim time and still had them at the ledger close-out.

## Change

In the `#### By-Trail` section (around line 308 at t2258_16's commit), the
sentence

> It uses these same trail keys; `m`, `M` and `S` exist only on the board.

is incomplete. The board's By-Trail view also has `#`, `b`, `n`, `c` and the
search box, and `ait trails` has none of them (code: `aitask_board.py`
By-Trail bindings around 2315-2327 and 2506-2510; `trails_app.py` binds none).
Name them too, and link
`{{< relref "/docs/tuis/trails/reference" >}}#not-available-here`, which lists
every board-only key with its reason.

## Second change (same page, By-Trail cost table)

The `s` row says the last scan is kept in `.aitask-cache/`, "so only changed
task files are parsed again and, in most checkouts, only changed trails" are
fetched. The saving holds only for usable cache entries: a missing or invalid
entry, an entry for a file or trail the scan could not read cleanly, or a
cache turned off with `AIT_TRAIL_CACHE=0` means the work is done again, and
failures are never cached (`lib/trail_discovery_cache.py` module docstring;
the default directory is `.aitask-cache/trail_discovery/`, moved by
`AIT_TRAIL_CACHE_DIR`). Qualify the row the way
`website/content/docs/tuis/trails/reference.md#what-each-refresh-reads` does
after t2258_16.

## Before editing

- Confirm the file is clean against HEAD (`git status --short` on it). If it
  is still dirty, do not edit it; find which task owns the uncommitted edits
  and hand this change to that task with `./ait note`.
- Re-check the key list in code (the board may have changed).
- Run `python3 check_links.py --build` in `website/` and
  `python3 -m pytest tests/test_board_reference_doc_literals.py`.

## Folded Tasks

The following existing tasks have been folded into this task. Their requirements are incorporated in the description above. These references exist only for post-implementation cleanup.

- **t2258_20** (`t2258_20_audit_deferred_pages_tuis_codebrowser_trails.md`)

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2258_15** id=2026-12-07T08:15:23Z.61d17ab2e4b6db305948577c from=t2258_15 from_verified=yes at=2026-12-07T08:15:23Z base=3a607a43922bc37cf5b808c264c21e9ec7431ee9 base_branch=main dirty=yes host=omg16
>
> | New link targets on tuis/board/reference.md (t2258_15, main @ 3a607a439). Trails/codebrowser pages can link these instead of restating board detail:
> | 
> | - #launch-dialogs: the n / Pick / Brainstorm dialogs, Direct vs Tmux tabs, the minimonitor attempt, and when no dialog opens.
> | - #sync-results: the sync messages, the 10 s per network step vs the 30 s board deadline, and what sync on refresh still shows.
> | - #column-management, #marking-and-moving-tasks, #task-relationships.
> | - #by-trail and its refresh-cost table: `s` re-scans; in most checkouts only changed trails are fetched again, but a linked git worktree without the separate task-data branch fetches every trail. In By-Trail the sync key is `S`.
> | 
> | Board code internals (git calls, lock map, settings layers) now live in aidocs/framework/tui_conventions.md "Board code map", not on the site.
> | 
> | Advisory: check the anchors against the tree when you pick this up.

> **👁 note:read** id=2026-12-07T08:29:41Z.1a742a534c11c3b02ee3b667 by=t2258_16 at=2026-12-07T08:29:41Z mode=explicit ids=2026-12-07T08:15:23Z.61d17ab2e4b6db305948577c

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-07T10:22:14Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-07T16:09:42Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-07T16:14:32Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:ecc7512a65843add

> **✅ gate:risk_evaluated** run=2026-12-07T16:14:32Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2258_16/risk_evaluated_2026-12-07T16:14:32Z-risk_evaluated-a1.log`
