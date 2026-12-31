---
Task: t2696_rebrand_site_as_software_factory.md
Created by: aitask-wrap (retroactive documentation)
---

## Summary

The project described itself as an "agentic IDE in your terminal". It now
describes itself as a **software factory**: a fixed process that coding agents
carry work through, with people deciding what to build and what to accept. The
README, the package descriptions and the website follow that framing, the
homepage is redesigned, the whole site is dark by default, and a report in
`aidocs/` records what comparable tools have that aitasks lacks.

## Files Modified

**Framing**
- `README.md`: new introduction and feature list. The five earlier features keep
  their names (long-term memory, git coupling, decomposition and parallelism, AI
  code review, multi-agent support with verified scores).
- `packaging/aur/PKGBUILD.template`, `packaging/homebrew/aitasks.rb.template`:
  one-line descriptions.
- `website/content/docs/concepts/software-factory.md` (new): what a software
  factory is and the stages every task goes through.
- `website/content/docs/concepts/ide-model.md` renamed to
  `terminal-workspace.md`, with an alias for the old address.
- `website/content/docs/{_index,overview,getting-started}.md`,
  `docs/concepts/{_index,cross-repo-references,framework-session,tasks}.md`,
  `docs/tuis/_index.md`,
  `docs/workflows/{_index,exploration-driven,follow-up-tasks}.md`: lead with
  `/aitask-explore`, trails, minimonitor with a shadow, and the triage of
  follow-up tasks. `ait board`, `ait monitor` and `ait create` stay documented.

**Homepage**
- `website/content/_index.md`: hero, the line of stages with its follow-up loop,
  review rounds, the living backlog, trails, code browser, several agents in one
  repository, features by stage, advantages, questions, install, releases.
- `website/layouts/shortcodes/split-hero.html`: the hero layout and the script
  that starts the line's animation.
- `website/assets/scss/_styles_project.scss`: all homepage styles.
- `website/screenshots/scenes/home_workstation.yaml` (new),
  `website/screenshots/standin_agent.py`,
  `website/static/imgs/home/workstation.svg` (new): the hero screenshot, its
  recipe, and the stand-in agent and shadow output that it shows.

**Dark theme**
- `website/hugo.toml`: light/dark menu on; code highlighting uses classes.
- `website/layouts/_partials/hooks/head-end.html` (new): dark on a first visit,
  light while printing.
- `website/assets/scss/_variables_project.scss`: dark page colours.
- `website/assets/scss/_styles_project.scss`: `--home-*` colour variables with a
  value per theme, and syntax colours.
- `website/layouts/_partials/navbar.html`, `website/static/imgs/logo_dark.webp`
  (new): one logo per theme.
- `website/README.md`: a short section on the two themes.

**Gap report**
- `aidocs/feature_gaps_vs_other_frameworks.md` (new): 14 gaps and a table of
  smaller differences against seven projects, read on 2026-12-31.

## Probable User Intent

Stated by the user during the work:

- The IDE label dates from an early version and no longer fits. The way of
  working is a structured process: tracked tasks, gates, conflict checks, reviews
  by a shadow agent in rounds, and follow-up tasks that keep the backlog current.
- The living backlog is a main reason the factory model fits: tasks link to each
  other, change through notes, and are reordered through priorities and trails.
- The homepage should be attractive, show strengths without naming other
  frameworks, and be more visual. What other frameworks have and aitasks lacks
  belongs in a separate report for contributors.
- The docs should match the dark homepage by default.

## Final Implementation Notes

- **Actual work done:** as listed above. The GitHub repository description and
  topics were also changed, outside this commit, with the user's approval.
- **Deviations from plan:** N/A (retroactive wrap, no prior plan existed).
- **Issues encountered:**
  - Hugo needs `website/node_modules` to compile the stylesheet. Without it, a
    build silently reuses cached CSS from `website/resources/_gen`.
  - Docsy's `td/code-dark` puts an `@import` inside an `@if`, which Dart Sass
    rejects. `_styles_project.scss` imports the two chroma files directly.
  - Docsy follows the system theme until the reader chooses. The head hook stores
    `dark` on a first visit, so a later change of the default does not reach
    readers who have already visited.
- **Key decisions:**
  - Amber means "you decide" on the homepage and purple means aitasks.
  - The homepage says "free to use and change" and describes the licence, because
    the Commons Clause rules out calling it open source without qualification.
  - The advantages chart shows what each *kind* of tool is mainly built for.
- **Verification:** `check_links.py --build`, `check_screenshots.py`,
  `tests/test_update_landing.sh`, `tests/test_docs_readme_links.sh`,
  `tests/test_website_doc_lists.sh`, the unit tests of the website checkers and
  the live screenshot session tests pass. Text contrast was measured in both
  themes on a sample of pages. The homepage was viewed at desktop, tablet and
  phone widths.
- **Left as is:** the light logo has a checkerboard baked into the image, the
  LICENSE link on the About page is slightly under the contrast standard in
  light, and the About page still says "Open Source" and carries stale numbers.
