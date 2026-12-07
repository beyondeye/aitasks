---
priority: medium
effort: high
depends: [t2258_16]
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
syncer + stats + applink + the section index. This child is the sitrep + frozenagent + scratchpad part.
t2258_5 created `tuis/minimonitor/reference.md` and added agent cards, agent
marks and the shared status server to `tuis/monitor/reference.md`: link those
sections rather than restating them.

## Pages (measured at ef1db06ae)

| Page | Lines | depth |
|---|---|---|
| `tuis/sitrep/_index.md` | 50 | intermediate |
| `tuis/sitrep/how-to.md` | 125 | intermediate |
| `tuis/sitrep/reference.md` | 611 | advanced |
| `tuis/frozenagent/_index.md` | 171 | main-concept |
| `tuis/frozenagent/how-to.md` | 128 | intermediate |
| `tuis/frozenagent/reference.md` | 240 | advanced |
| `tuis/scratchpad/_index.md` | 118 | main-concept |
| `tuis/scratchpad/how-to.md` | 108 | intermediate |
| `tuis/scratchpad/reference.md` | 145 | advanced |

Two `main-concept` pages get fresh-reader runs within the budget.

## Notes handed over (advisory; earlier children's claims, check against the tree)

- t2258_9 added `sitrep/reference.md` § "Where the list is stored", §
  "Unparsed-output cases" (reason codes, case verbs/flags/statuses) and a
  Timing bullet for the monitor sweep. The page still says
  "collect-and-re-check" in places where the workflow page says "harvest":
  settle one term.
- t2258_9 added `frozenagent/reference.md` § "The `ait ide` frozen-agent
  check", reworded the capture_max_lines row and corrected the failed-restore
  wording (a new viewer takes the pane, header `last restore failed:`). Left
  open: `frozenagent/_index.md`'s outcome-string table on a `main-concept`
  page; `frozenagent/how-to.md:105` quotes `restore failed: respawn:…`, and
  which viewer shows it was not proven.
- t2258_3 edited `frozenagent/reference.md` after the framework-session
  restructure.
- t2258_5: the frozen card (cyan `F`, sitrep state) is described on
  `tuis/monitor/reference.md` #agent-cards; minimonitor's lifecycle, including
  how the exit cleanup treats shadow, scratchpad and frozen stand-in panes, is
  on `tuis/minimonitor/reference.md` #lifecycle. Link them; do not restate.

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
   (here: `audit_deferred_pages_tuis_sitrep_frozenagent_scratchpad`), listing pages, violations and reason, and reuse it if one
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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2258_5** id=2026-12-06T08:18:24Z.da8d337be88500a268f4b928 from=t2258_5 from_verified=yes at=2026-12-06T08:18:24Z base=812489913073d3e0f1147e8d30012e58a9e46c52 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2258_5 (monitor/minimonitor TUI audit), written against commit 812489913.
> | 
> | `website/content/docs/tuis/scratchpad/reference.md:144` links `monitor/reference#configuration` with the text "the full `tmux:` configuration block". At 812489913 that section does not hold the scratchpad keys: `monitor/reference.md` (about line 525) says the `tmux.scratchpad_position` and `tmux.scratchpad_height` keys are described in the scratchpad reference, so the link points back and forth. Worth checking the link text in your audit.
> | 
> | Method notes from t2258_5 that may save you time (the archived plan `aiplans/archived/p2258/p2258_5_audit_tuis.md` has the detail):
> | - Run the claim check on carried-over text too. Most wrong facts the formal review found had been on the pages before the audit.
> | - Give every fix pass its own survival check, from snapshots taken before the pass.
> | - `monitor/reference` now has "Agent cards" (`#agent-cards`, including the frozen card) and "Agent marks" (`#agent-marks`); frozenagent and sitrep pages can link there instead of restating.

> **✉ note:t2258_16** id=2026-12-07T16:14:10Z.9408b071a1c8da4b8b294fdb from=t2258_16 from_verified=yes at=2026-12-07T16:14:10Z base=4a2af1ab230ab8e8fbecdf8d2f6f7dca5b6d30f3 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2258_16 (codebrowser + trails TUI audit, committed in 4a2af1ab2):
> | 
> | - Sitrep's `z` opens `ait trails` with `--task` / `--highlight`. When auditing the sitrep pages, consider linking the trails reference instead of restating its rules:
> |   - `website/content/docs/tuis/trails/reference.md#task-highlight`: markers (`★`, `»`), banner parts (`next` names at most 2 tasks then `+N`; the stale form), `--highlight-total` ("showing <count> of <n>", a total below the id count is refused), `--highlight-direction` (id `^[a-z0-9][a-z0-9_-]*`, at most 512 chars), the 256-id cap and 120-char title.
> |   - `#launch-and-environment`: `--trail` / `--task` launch outcomes and what each launch may write.
> | - Several of these facts were wrong on the trails pages before 4a2af1ab2 (banner `next?` form, the direction of "outside the trail", released tasks satisfying `depends:`). If a sitrep page restates any of them, check it against the current trails reference or `lib/trail_overlay.py` / `lib/trail_critical_path.py`.
> | 
> | These claims are relative to the tree at 4a2af1ab2; recheck if the trails code has changed since.
