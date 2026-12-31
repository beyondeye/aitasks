---
priority: medium
effort: high
depends: []
issue_type: documentation
status: Done
labels: [website, documentation, web_site, screenshots]
implemented_with: claudecode/opus5_6
created_at: 2026-12-31 11:43
updated_at: 2026-12-31 11:44
completed_at: 2026-12-31 11:44
archival_id: arc_5264ab3673156d54
---

## Goal

Describe aitasks as a **software factory** in place of an "agentic IDE in your
terminal", everywhere a new reader meets the project, and give the website a
homepage that shows it.

## Scope

- **Framing:** the GitHub README, the package descriptions (AUR, Homebrew) and
  the website's overview, getting started, concept and workflow pages follow the
  way the framework is used now: `/aitask-explore`, trails, minimonitor with a
  shadow agent, and follow-up tasks triaged with sitrep and `/aitask-priority`.
  A new "Software factory" concept page explains the stages. The "IDE model"
  page becomes "Terminal workspace" and keeps its old address as a redirect.
- **Homepage:** a new design with a real TUI screenshot, the line every task
  goes down, review rounds, the living backlog, and an illustrated section on
  the advantages over other frameworks that names none of them.
- **Dark theme:** the default on every page, with a menu to switch, readable
  code colours in both themes, and printing in light.
- **Gap report:** `aidocs/feature_gaps_vs_other_frameworks.md` lists what
  comparable tools offer and aitasks lacks, with the closest existing feature
  and any open task for each gap.
