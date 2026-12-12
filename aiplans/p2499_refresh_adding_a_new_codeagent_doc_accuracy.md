---
Task: t2499_refresh_adding_a_new_codeagent_doc_accuracy.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2499 (remaining item): website wrapper page for the add-a-code-agent checklist

## Context

t2499's accuracy pass over `aidocs/framework/adding_a_new_codeagent.md` landed in
3782950bc / 4c86c1bed / d72cbd249. The one remaining item, carried over from the
merged t835_6 (item 2), is discoverability: the checklist lives only in `aidocs/`,
so a contributor browsing the website never finds it. The fix is a thin page under
`website/content/docs/development/` that says what the checklist is for and who
needs it, and links to the aidocs file without copying it.

Constraints from `aitasks/metadata/doc_update_guide.md`:
- `development/` pages are `reference` type; this one is `depth: [advanced]`.
- Contributor-only detail (the per-file touchpoints themselves) stays in `aidocs/`
  and never goes on the site, so the page must not re-list the 24 sections' contents.
  Precedent for linking aidocs from a `development/` page:
  `website/content/docs/development/skill-templating.md` ("Authoring" section) and
  `development/pypy.md`, both using `https://github.com/beyondeye/aitasks/blob/main/aidocs/...`.
- Genericize the supported-agent set in prose (no full enumeration).
- Prose rules: no em-dash connectors, no "This page…", no closing summary.

## Steps

1. **Create `website/content/docs/development/adding-a-new-code-agent.md`**
   Frontmatter:
   ```yaml
   ---
   title: "Adding a New Code Agent"
   linkTitle: "Adding a Code Agent"
   weight: 69
   description: "Where the checklist for wiring a new coding agent into the framework lives, when to use it, and the pages it builds on"
   depth: [advanced]
   ---
   ```
   Body (short, ~25 lines):
   - Opening paragraph: supporting another coding agent means changes across many
     framework files (agent identity and model registries, skill rendering and
     wrappers, permission whitelists, monitor prompt detection, setup/install/release
     staging, seed files, tests and docs). The engineering checklist for that work is
     `aidocs/framework/adding_a_new_codeagent.md` (GitHub link), one section per concern.
   - `## When to use it`: two bullets: adding a new agent (sections 1 to 23); a
     supported agent's CLI changing major version or TUI (section 24 lists the sites
     that depend on the CLI's runtime behaviour: launch flags, model discovery, config
     formats, monitor screen geometry). **No sequencing claim**: the wrapper says
     nothing about section order or dependencies between sections. The source says its
     sections are independent and gives its own order guidance, and that ordering is
     still under review (t835_5), so sequencing stays with the source.
     Note it is for people changing the framework in its own repository, not for
     installing an agent in a project (link `installation/` for that).
   - `## Related pages`: relref links to
     `/docs/development/skill-templating` (how skills render per agent),
     `/docs/development/skills/aitask-audit-wrappers` (audits wrappers and whitelist
     coverage across agent trees), `/docs/skills/aitask-add-model` (registers models
     for an agent), `/docs/commands/codeagent` (the per-agent CLI mapping).
   No section-by-section summary of the aidocs file.

2. **Discoverability hook in `website/content/docs/development/_index.md`**, section
   `## Modifying Scripts` (a long content page, not a link index, so one sentence in the
   relevant section rather than a list entry): append
   "Supporting another coding agent touches many of these files at once; see
   [Adding a New Code Agent]({{< relref "/docs/development/adding-a-new-code-agent" >}})
   for the checklist."
   The sidebar picks up the new page automatically (`development/` has no hand-curated
   body list like `workflows/_index.md`).

## Commit and completion order (Step 8 → Step 9)

- **Step 8 (review + commit), using the workflow's own Step 8 procedure, no
  hand-rolled commit:**
  - run the Documentation Review Procedure's `## Review round` (`doc-review.md`)
    before the approval prompt, and its `## Commit check` after "Commit changes";
  - commit the two website files with the Step 8 **"Code commit"** guarded command
    exactly as written in `.claude/skills/task-workflow-fast-/SKILL.md` (Step 8,
    "Commit code changes and plan file separately", item 1), with its guard
    arguments derived by `doc-review.md` `## Final commit guard`. That block keeps
    the guard's failure status (`rc=$?`, `DOC_GUARD_FAILED:$rc`, `exit "$rc"`) and
    runs the `git add` of the untracked new page only inside the success branch; it
    is used as-is, not abbreviated. Inputs: changed files
    `website/content/docs/development/adding-a-new-code-agent.md` (untracked) and
    `website/content/docs/development/_index.md`; message
    `documentation: Add website page pointing to the add-a-code-agent checklist (t2499)`.
    The pathspec keeps other sessions' dirty files (`CLAUDE.md`, `.codex/config.toml`,
    `.mark`) out. Success and failure are judged by that section's rule (exit 0 +
    `GUARD:clean` + git's `[main <sha>]` line); on failure follow its failed route and
    commit nothing else;
  - then the plan file commit via `./ait git` as the Step 8 procedure prescribes.
- **Only after that commit succeeds:** update the task file's `## Progress` section to
  move the website-page item from "Remaining" to "Done" (naming the commit), and commit
  it with `./.aitask-scripts/aitask_task_commit.sh -m "ait: Record t2499 progress" <task_file>`.
  If the review is stopped or rejected, the task file is not touched, so it never
  claims the item is done before the website files land.
- **Step 9:** archival only, per the workflow (current-branch mode on `main`, nothing
  to merge).

## Verification

- `cd website && hugo build --gc --minify` succeeds (relrefs resolve).
- `cd website && python3 check_links.py --build` reports no broken links/fragments.
- `cd website && python3 check_screenshots.py` still passes (no stray comments).
- `grep -c '^## ' aidocs/framework/adding_a_new_codeagent.md` still prints 25
  (no section lost; this task does not touch it in this step).
- **External link click-through** (`check_links.py` skips external origins): in the
  Step 8 review, open the rendered wrapper page (`cd website && ./serve.sh`) and click
  the checklist link; it must land on `aidocs/framework/adding_a_new_codeagent.md` in
  the `beyondeye/aitasks` repo on `main` (origin and the file's presence on
  `origin/main` were confirmed at planning).
- Fresh-context read of the new page: a contributor planning a new agent knows
  where to go and why within the first paragraph, and nothing on it implies an
  order between the checklist's sections.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.
