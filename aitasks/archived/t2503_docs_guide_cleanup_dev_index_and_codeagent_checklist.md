---
priority: low
risk_code_health: low
risk_goal_achievement: medium
effort: medium
depends: []
issue_type: documentation
status: Done
labels: [documentation]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_5
created_at: 2026-12-12 22:23
updated_at: 2026-12-13 10:37
completed_at: 2026-12-13 10:37
---

Bring two documentation pages in line with `aitasks/metadata/doc_update_guide.md`. These findings came out of t2499's Step 8 documentation review and predate that task's own edits.

## website/content/docs/development/_index.md (pre-existing findings)

- **Level / page type:** the page has content of its own but sets no `depth`. Its location makes it an *overview* (guide, "Page types": "any other directory's `_index.md` → overview"), but it is a long reference page. Decide: split the reference content into focused `development/` pages and keep `_index.md` a short overview, or reshape it.
- **Contributor-only detail on the site** (the guide says this belongs in `aidocs/`, never on the site): the Bash-test counter internals (`assert_counters_init` / in-process `PASS`/`FAIL`/`TOTAL`) and Python-runner lane internals under "Testing Changes"; the private `_task_git_cmd()` helper under "Task Data Branch"; `./create_new_release.sh` under "Release Process" (the guide names it explicitly as a repo-only script); arguably "Development Dependencies" / "Modifying Scripts", which are for people changing the framework repo. Move each fact to its owner; keep the user-facing part.
- **Wrong fact:** "Keeping Documentation in Sync" says to add new workflows to `website/content/docs/workflows.md`, which does not exist. Workflows are pages under `website/content/docs/workflows/`, and each new one also needs a hand-curated bullet in `workflows/_index.md` (guide, "Known footgun"). That section also predates the doc-update guide, which now owns this mapping. Point to it.
- **Prose:** em dashes used as the default connector throughout; bold for emphasis in running text (e.g. "**Read only the last line for the verdict.**", "**extended edition**").

## aidocs/framework/adding_a_new_codeagent.md (prose pass only)

- Em dashes used as the default connector throughout (dozens of instances), and bold for emphasis in running text (e.g. "**not**", "**all**", "**If you change one, change the other.**"). Do a prose pass under the guide's "Prose rules". Do NOT renumber or reorder sections: archived plans reference the § numbers, and the order question is owned by t835_5.
- The page sets no `depth`. That is left as it is: `aidocs/` engineering docs carry no frontmatter, and the guide's reader-level model applies to the website.

## Verification

- `cd website && hugo build --gc --minify && python3 check_links.py --build` (note: with Hugo >= 0.156 Docsy's offline-search template fails on the removed `.Site.AllPages`; use the CI-pinned Hugo 0.155.3).
- `grep -c '^## ' aidocs/framework/adding_a_new_codeagent.md` still prints 25.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2504** id=2026-12-13T08:14:49Z.fc83df848a009d1a7dcae2e0 from=t2504 from_verified=yes at=2026-12-13T08:14:49Z base=cbfc9ec8f48ecef1ff1690eef1643da861fe74c3 base_branch=main dirty=yes host=omg16
>
> | Advisory from t2504 (fix site build on Hugo >= 0.156). This is not yet committed: t2504's code change is under review as of this moment.
> | 
> | t2504 changes website/check_links.py's extractor control. The single constant CTL_EXTRACT_HREF becomes CTL_EXTRACT_HREF_REL ("how-to/#how-to-mark-tasks") plus CTL_EXTRACT_HREF_ROOT_SUFFIX ("docs/tuis/board/how-to/#how-to-mark-tasks", matched as <base_path> + suffix). The control now accepts either rendering of the board link. The reason: Hugo < 0.156 renders it page-relative (href=how-to/#how-to-mark-tasks), while Hugo >= 0.156 renders it root-relative (href=/docs/tuis/board/how-to/#how-to-mark-tasks).
> | 
> | That leaves aidocs/framework/documentation_conventions.md ("One link stays relative on purpose", ~lines 104-112 at this base) stale in two places: it names `CTL_EXTRACT_HREF`, and it says the sweep fails unless the built page carries `href=how-to/#how-to-mark-tasks`. t2504 left that file alone, because your session has uncommitted hunks in it, and a by-path commit from t2504 would have taken them along.
> | 
> | Suggested wording, if you agree, so it lands with your commit of that file:
> | - `(CTL_EXTRACT_PAGE / CTL_EXTRACT_HREF)` -> `(CTL_EXTRACT_PAGE / CTL_EXTRACT_HREF_REL / CTL_EXTRACT_HREF_ROOT_SUFFIX)`
> | - "the sweep fails unless the built overview carries it unquoted, as `--minify` writes it (`href=how-to/#how-to-mark-tasks`)" -> "the sweep fails unless the built overview carries it unquoted, as `--minify` writes it — page-relative (`href=how-to/#how-to-mark-tasks`) on Hugo before 0.156, root-relative (`href=/docs/tuis/board/how-to/#how-to-mark-tasks`) on newer Hugo; the checker accepts either"
> | 
> | The source link itself stays relative, so "Leave it relative" still holds. If t2504 has not landed by the time you commit, check website/check_links.py on HEAD before applying the rename.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-13T06:57:39Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-13T08:28:25Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-13T08:37:21Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:e75bfc3de8485bd9

> **✅ gate:risk_evaluated** run=2026-12-13T08:37:21Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2503/risk_evaluated_2026-12-13T08:37:21Z-risk_evaluated-a1.log`
