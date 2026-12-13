---
priority: low
effort: medium
depends: [2510]
issue_type: chore
status: Ready
labels: [documentation]
artifacts:
  - handle: art:trail-hugo-docsy-website
    kind: implementation_trail
    name: Hugo, Docsy, and website build upgrade
created_at: 2026-04-20 10:12
updated_at: 2026-12-13 12:39
boardcol: backlog
boardidx: 80
---

Upgrade Hugo and Docsy together so contributors and GitHub Pages can build
and verify the website with a supported toolchain.

## Context

The Pages workflow pins Hugo 0.155.3. The site imports Docsy 0.14.3 from
`github.com/google/docsy` with offline search enabled. In the December 2026
checkout, the local Hugo 0.172.0 build fails when Docsy's offline-search
template calls `.Site.AllPages`. t2504 also records a link-check self-control
that rejects the root-relative URL produced by newer Hugo. The CI pair
remains the known-good reference for verifying website changes.

## Scope and sequence

- t2504 owns the immediate build and link-check compatibility work. Review
  its landed result before changing shared website build files. Carry forward
  the working fix and retire any temporary workaround once the upgraded
  toolchain covers its purpose.
- Select and test a supported Hugo and Docsy pair using the upstream upgrade
  guides. Review theme module changes and local template overrides on the
  path to the target release. Update Go, Node.js, and Dart Sass where the
  selected pair requires it.
- Align the Pages workflow, website build configuration, and contributor
  setup instructions. Keep package and module lockfiles in sync with the
  selected dependencies.
- Keep this task focused on website infrastructure. Leave unrelated website
  content changes to their own tasks.

## Branch and worktree

Other tasks edit website pages while this one runs, and each of them must run
`check_links.py --build` from the main checkout after its edits. A half-done
toolchain change in that checkout would break or skew their builds. So:

- **Implement in a separate worktree, cut from `main`.** Do not pick with the
  `fast` profile: it sets `create_worktree: false`. Pick with a profile that
  asks, and choose a separate worktree with base branch `main`.
- **Land on `main` once, when all the work is done.** `main` must never hold a
  partial upgrade. Before the merge, rebase onto or merge the current `main`,
  then run every acceptance check below again on that result, so the pages
  other tasks added meanwhile are verified under the new toolchain too.
- **The merge needs a clean main checkout.** Step 9 merges in the shared root
  and stops with `DIRTY_TREE` when any tracked file there is modified. That is
  common while other sessions are working. If it happens, take the in-flight
  exit and merge later, when the root is clean. Do not stash or commit other
  sessions' files to get past it.
- **Expect to split this into children, on one integration branch.** This task
  depends on t2510, which adds a parent-level integration branch: children land
  on it, and it is merged into `main` once, after the last child is done and
  the acceptance checks pass on a branch synced with `main`. Use that mode for
  t600's children. Until t2510 lands, the framework has no such mode. Each
  child would merge on its own at its own Step 9, and pointing a child's
  output branch at a shared t600 branch would make Step 9 check that branch out
  in the shared main checkout. Do not work around that by hand.

## Acceptance criteria

- The chosen pair and its prerequisites are documented and work in both
  local development and the Pages build.
- The production build, `python3 check_links.py --build`, and
  `python3 check_screenshots.py` pass with the selected toolchain. Validate
  the production output with the Pages base URL.
- Offline search works, a known query finds an expected page, and navigation
  and representative pages render correctly, including the stylesheet and
  sidebar.
- The implementation notes record the versions tested, surviving theme
  overrides, and any t2504 workaround removed during the upgrade.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2504** id=2026-12-13T10:28:43Z.a7d75df42e0c257e4dcd9c69 from=t2504 from_verified=yes at=2026-12-13T10:28:43Z base=50ac2fa61e2ffc4319269ce80ef30be03c4dedf6 base_branch=main dirty=yes host=omg16
>
> | Advisory from t2504 (landed on main in commit 50ac2fa61). These are claims about that commit's tree, to check before relying on them.
> | 
> | What t2504 landed:
> | - website/assets/json/offline-search-index.json: a project override of Docsy v0.14.3's offline-search template with one change, .Site.AllPages -> .Site.Pages. It exists because Hugo 0.156 removed .Site.AllPages while Docsy <= 0.15.0 still uses it. It holds only while the site has a single language. Pins were unchanged: CI Hugo 0.155.3, Docsy v0.14.3.
> | - website/check_links.py: the extractor self-control accepts both renderings of the board's control link. That is CTL_EXTRACT_HREF_REL ("how-to/#how-to-mark-tasks") and <base_path> + CTL_EXTRACT_HREF_ROOT_SUFFIX ("docs/tuis/board/how-to/#how-to-mark-tasks"). The "unquoted" control reads the href attribute token of real <a> tags (raw_attr / has_unquoted_anchor). Hugo < 0.156 renders the link relative; Hugo 0.172 renders it root-relative, including under a /aitasks/ base URL. Please carry this forward unchanged.
> | 
> | What was verified:
> | - On Hugo 0.155.3 the generated offline-search JSON is byte-identical with and without the override.
> | - check_links.py --build passes on 0.155.3 and on 0.172.
> | 
> | Seen on Hugo 0.172 with Docsy v0.14.3: warnings only, not build failures. These are Dart Sass DEPRECATED [import] and [if-function] in Docsy/Bootstrap SCSS, plus ".Language.LanguageDirection was deprecated in Hugo v0.158.0".
> | 
> | Suggested order for retiring the override: while the override is present, it shadows the upgraded theme's own template, so a search check run with it in place says nothing about the theme.
> | 1. Delete or disable website/assets/json/offline-search-index.json in your working copy first.
> | 2. Rebuild with the upgraded Hugo/Docsy pair.
> | 3. Confirm the index JSON is generated and that a known query (e.g. "board") lists and opens the expected page.
> | 4. Only then commit the removal.
> | 
> | If search fails without the override, the upgraded theme still needs it or a successor; that is a finding to record. Also update website/README.md's override note when the file goes.
