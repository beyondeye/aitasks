---
priority: low
effort: medium
depends: []
issue_type: chore
status: Ready
labels: [documentation]
created_at: 2026-04-20 10:12
updated_at: 2026-12-13 00:21
boardcol: backlog
boardidx: 80
artifacts:
  - handle: art:trail-hugo-docsy-website
    kind: implementation_trail
    name: Hugo, Docsy, and website build upgrade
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
