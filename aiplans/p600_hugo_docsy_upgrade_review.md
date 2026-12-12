---
Task: t600_hugo_docsy_upgrade_review.md
Base branch: main
Output branch: main
---

# t600 — Upgrade Hugo, Docsy, and the website build

## Baseline

| Component | Observed in December 2026 | Source |
|---|---|---|
| Hugo on GitHub Pages | 0.155.3, extended | `.github/workflows/hugo.yml` |
| Hugo in the local checkout | 0.172.0 | `hugo version` |
| Docsy | 0.14.3, imported as `github.com/google/docsy` | `website/go.mod`, `website/hugo.toml` |
| Build prerequisites on Pages | Go from `website/go.mod`, Node.js 20, Dart Sass 1.108.2 | `.github/workflows/hugo.yml` |

The April proposal to bump Hugo alone is out of date. With offline search
enabled, Docsy 0.14.3's search template calls `.Site.AllPages`, which fails
the local Hugo 0.172.0 build. t2504 also records that a root-relative URL can
fail the link checker's self-control even when the generated links resolve.

## Sequence with t2504

t2504 owns the immediate build and link-check fix. Start the upgrade from its
landed changes and reproduce the resulting baseline. If t2504 already moves
either pin, use that result as the starting point for the remaining work.
Keep any checker fix that still applies. Drop a temporary bound or theme
workaround only after the chosen pair passes the checks it protected.

## Plan

1. **Establish the baseline.** Record the pins and tool versions after t2504.
   Build in a clean checkout with the CI toolchain and save the results of the
   production build, link check, screenshot-marker check, and an offline-search
   smoke test. Use the Pages base URL for the production build and link check.
2. **Choose the target pair.** Read the current Hugo release notes and Docsy's
   supported-version guidance. Walk through each intervening Docsy upgrade
   guide from the installed version to the candidate. Record the tested pair,
   prerequisites, and migration decisions. The release guides inform the
   choice, and a build of this repository verifies it.
3. **Migrate the site.** Update `website/hugo.toml`, `website/go.mod`, and
   `website/go.sum`. Apply any required module-path and npm changes, updating
   `website/package.json` and its lockfile where needed. Compare local
   overrides under `website/layouts/` with their upstream counterparts,
   especially the navbar and Dart Sass stylesheet partial. Preserve their
   user-facing behavior and keep only overrides that still serve a purpose.
4. **Align CI and local setup.** Update `.github/workflows/hugo.yml` and the
   setup guidance in `website/README.md` and `CLAUDE.md`. State which exact
   toolchain CI uses and which local versions are supported. Check
   `website/serve.sh` and CI cache keys against the new install and build
   steps. Keep the Hugo compatibility floor distinct from the CI pin.
5. **Verify the candidate.** Run `hugo build --gc --minify`,
   `python3 check_links.py --build`, and `python3 check_screenshots.py` in
   `website/`. Run the same production build and link-check steps as Pages,
   including its base URL, in a build-only run. Confirm that offline search
   returns and opens an expected result. Spot-check the home, docs,
   installation, and a representative TUI page for navigation, styling,
   images, and code blocks. Record the results and update the setup guidance
   with the versions actually tested.

## Risks

- A newer theme can change or bypass a local override. Compare the overrides
  against the candidate and verify their visible effects in the built site.
- A build can pass while offline search or the link-check self-control fails.
  Exercise a known search query and require both the link checker and its
  self-controls to pass.
- The site can build locally while CI uses a different toolchain or base URL.
  Test with the selected CI versions and a Pages-equivalent build before merge.

## Upstream references

- [Docsy upgrade procedure](https://www.docsy.dev/docs/update/)
- [Docsy 0.15 migration from 0.14.3](https://www.docsy.dev/blog/2026/0.15.0/)
- [Docsy 0.18 module-path migration](https://www.docsy.dev/blog/2026/0.18.1/)
- [Hugo releases](https://github.com/gohugoio/hugo/releases)
