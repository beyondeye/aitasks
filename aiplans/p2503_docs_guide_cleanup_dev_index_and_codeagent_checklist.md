---
Task: t2503_docs_guide_cleanup_dev_index_and_codeagent_checklist.md
Base branch: main
Output branch: main
---

# t2503: Bring the development index and the code-agent checklist in line with the doc-update guide

## Context

t2499's documentation review found that `website/content/docs/development/_index.md`
breaks `aitasks/metadata/doc_update_guide.md`: it is a long reference page sitting
in an overview slot with no `depth`, it carries contributor-only detail the guide
keeps off the site, it states wrong facts, and its prose uses em dashes and bold
emphasis. `aidocs/framework/adding_a_new_codeagent.md` needs a prose-only pass.

Facts checked against the code during planning (these get fixed, not copied):
- Archive bundles are `old<N>.tar.zst` (`lib/archive_utils.sh:8-13`), not `.tar.gz`
  (legacy `old.tar.zst`/`old.tar.gz` fallback still read).
- `aitask_lock.sh` **is** exposed: `ait lock` (`ait:259`), with its own page
  `commands/lock.md` (which already documents `--cleanup` exit 11/12).
- "Keeping Documentation in Sync" points to `website/content/docs/workflows.md`,
  which does not exist.
- `_task_git_cmd()` is already documented in `aidocs/framework/tui_conventions.md:796`.
- `create_new_release.sh` is fully documented in `aidocs/framework/release_process.md`;
  the user-facing release how-to is `workflows/releases.md` (which already covers
  `ait zip-old`).
- Hugo/Go/Sass/Node install per platform is already in `website/README.md`.
- Library functions listed in "Library Scripts" all exist; each lib has a
  double-source guard.

## Approach (decision: split, keep `_index.md` a short overview)

### 1. New reference page `website/content/docs/development/architecture.md`
`title: "Framework Architecture"`, `depth: [advanced]`, weight ~5 (first in section).
Public architecture only, moved from `_index.md` and corrected:
- **Dispatcher**: no generic name formula. Say most subcommands `exec` one
  script under `.aitask-scripts/`, with a real example (`ait zip-old` →
  `aitask_zip_old.sh`), and that some are handled inside `ait` itself
  (`ait git` → `task_git_gateway` from `lib/task_utils.sh`; `ait crew <verb>` →
  `aitask_crew_<verb>.sh`; `ait stats tui` → `aitask_stats_tui.sh`). Point to the
  `case` in `ait` as the authority.
- **Directory layout** table: bundles named `_b<N>/old<M>.tar.zst`, with a link
  to Task File Format → "Archive Storage" for the numbering, not a second copy
  of the formula.
- **Library scripts** (`lib/task_utils.sh`, `archive_utils.sh`, `archive_scan.sh`,
  `terminal_compat.sh`): the public functions, directory variables, color vars;
  replace the guard-syntax sentence with "each library is safe to source more than
  once". Add `task_git()` (public: routes git to the task-data worktree) here.
  Verify every function description against the code while moving (task_file_is_active,
  archive_path_for_id example → `.tar.zst`).
- **Task IDs**: `aitask-ids` branch, `next_id.txt`, compare-and-swap through push
  rejection, at most 5 attempts in total (`MAX_RETRIES=5` counts attempts, not
  retries: `aitask_claim_id.sh:31,260`) before it fails, initialized by
  `ait setup`, children numbered locally. Drop the git-plumbing implementation
  list (contributor-only).
- **Task locks**: short. `aitask-locks` branch; a lock is per task: one
  `t<id>_lock.yaml` per task recording the owner email, timestamp, hostname and,
  where available, the pid of the owning agent session
  (`aitask_lock.sh:299-300`); taken at pick and released at archive/abort.
  What happens when a pick meets a held lock (including the owning session
  refreshing its own lock, and another session of the same user being refused)
  is left to the command reference: link
  `commands/lock.md` for commands, cleanup exit codes and the held-lock case
  (no duplicate list). Drop the wrong "not exposed via `ait`" claim.
- **Task data branch**: short — orphan `aitask-data`, `.aitask-data/` worktree,
  symlinks, `ait git` routing; link `concepts/git-branching-model.md`. Drop
  `_task_git_cmd()`.
Prose rules applied from the start (no em-dash connectors, no emphasis bold).

### 2. Rewrite `website/content/docs/development/_index.md` as a short overview
Add `depth: [advanced]`; update `description`. Body:
- One opening paragraph: the section holds the framework's public architecture
  for users and integrators (file formats, where state lives, library scripts
  and extension points).
- Grouped bullet list linking the section's pages via `relref`
  (architecture, task-format, framework-session, gates, merge-mutex,
  premise-staleness, manual-verification, contribution-check, review-guide-format,
  skill-templating, screen-recording-analysis, pypy, adding-a-new-code-agent,
  skills/), one line each.
- "Changing the framework itself": one short paragraph saying the framework
  repository's contributor docs are `CLAUDE.md` and `aidocs/` (GitHub links, the
  pattern `adding-a-new-code-agent.md` already uses), naming where tests, linting,
  releases and doc conventions live there; link Adding a New Code Agent and
  Framework Development Skills. Release steps for the reader's own project:
  link `workflows/releases.md`.
No anchors on this page are referenced except `#testing-changes` (fixed in step 4).

### 3. Move contributor-only facts to their aidocs owners
- **Testing**: no second copy. `CLAUDE.md` § "Testing" already owns the bash
  counter opt-in, the backends, the verdict line, the piping caveat, the
  `AIT_TEST_WORKERS`/`AIT_TEST_PARALLEL` knobs, the two-part opt-out and
  `--test-dir`. Add a short section `## Running the suites` to
  `aidocs/framework/testing_conventions.md` that links to `CLAUDE.md` "Testing" for
  those and adds only the facts from the site page that `CLAUDE.md` lacks,
  each verified against `tests/run_all_python_tests.sh`: the runner picks its
  interpreter through `require_ait_python` (`lib/python_resolve.sh`
  `resolve_python`): the first **executable** candidate in the order
  `$AIT_PYTHON`, the aitask venv's `python` (the usual default),
  `~/.aitask/bin/python3`, then the system `python3`. A set but non-executable
  `$AIT_PYTHON` is skipped silently; the chosen interpreter must then meet the
  framework's minimum Python version or the runner stops with an error
  (`require_modern_python`, no further fallback). The pytest/xdist it sees are
  those of that interpreter (the marker-independence fact stays only in
  `CLAUDE.md`); worker-crash
  behaviour (`--max-worker-restart 0`, lines 29-40: crashed test fails, queued
  files do not run in that lane, a worker dying during collection fails the
  run, the serial carve-out still runs). Do not edit `CLAUDE.md` (it has
  uncommitted changes from another session). Syntax check example written as a
  per-file loop, since `bash -n a.sh b.sh` checks only `a.sh` (verified: exit 0
  with a broken second file), and one that returns non-zero on any failure:
  `rc=0; for f in .aitask-scripts/*.sh; do bash -n "$f" || { echo "FAIL: $f"; rc=1; }; done; [ "$rc" -eq 0 ]`.
- **Archive Storage fix (existing page)**: in
  `website/content/docs/development/task-format.md` "Archive Storage"
  (lines ~347-372) change the bundle examples, table and path formula to
  `.tar.zst`, and add that older `.tar.gz` bundles are still read
  (`archive_utils.sh:539-570`).
- **ShellCheck install table** → `aidocs/framework/shell_conventions.md` (short
  "Linting" section with the `shellcheck .aitask-scripts/aitask_*.sh` command).
  Hugo deps: already in `website/README.md`; nothing to move (pointer from the
  overview's contributor paragraph).
- **Release Process** → already in `aidocs/framework/release_process.md`; update
  its intro sentence (lines 14-16) that says the site's development index carries a
  "Release Process" summary — point only to `workflows/releases.md`.
- **Keeping documentation in sync** → `aidocs/framework/documentation_conventions.md`:
  short section saying `aitasks/metadata/doc_update_guide.md` ("Change-kind →
  doc-area map" and the workflows `_index.md` footgun) owns which page to update;
  carry over the README.md Documentation-section rule. Check what the file already
  says first and only add the missing part.
- `_task_git_cmd()`: dropped from the site; already owned by `tui_conventions.md`.

### 4. Redirect cross-references
- `website/content/docs/commands/setup-install.md:36`: the `#testing-changes`
  link → GitHub link to `aidocs/framework/testing_conventions.md` (contributor
  material), keeping the line's user-facing facts.
- `website/content/docs/development/skills/_index.md:35` "Framework architecture"
  → `relref "/docs/development/architecture"`.
- `README.md:128` Development Guide blurb → describe the new section contents
  (architecture, file formats, framework internals); drop "release process".
- `commands/crew.md:277` "Next: Development Guide" stays valid.
- grep again for `docs/development"` relrefs with anchors and for
  "Development Guide" mentions after the edit.

### 5. Prose pass on `aidocs/framework/adding_a_new_codeagent.md`
Delegate to a subagent (independent file, ~95 em dashes and ~62 bold spans in
1665 lines), with explicit constraints: apply only the guide's "Prose rules"
(em dash only for a real aside; bold kept only for a term at its definition,
keys and on-screen labels); never touch code blocks, inline code, tables' code
cells, headings, `§` numbers, section order, file paths or facts; no new
frontmatter. Then I review the whole diff hunk by hunk myself.

### Post-phase (risk mitigations)
- **codespan_invariance_check**: before the prose pass, snapshot the checklist
  (`git show HEAD:aidocs/framework/adding_a_new_codeagent.md` into the scratchpad).
  After it, a scratch Python script extracts from both versions the fenced code
  blocks, the inline backtick spans (as a multiset), the `#` heading lines and
  every `§`/section-number reference, and prints any difference. Expected: none.
  Any difference is either reverted or justified hunk by hunk before commit.

### 6. Step 9 reference
Post-implementation: commit (`documentation: ... (t2503)`), plan update,
archival per task-workflow Step 9.

## Verification
- `cd website && hugo build --gc --minify && python3 check_links.py --build`
  (Hugo 0.155.3 if the installed Hugo is >=0.156; check `hugo version`).
- `python3 website/check_link_relevance.py` (report only) for the new/retargeted links.
- `grep -c '^## ' aidocs/framework/adding_a_new_codeagent.md` prints 25.
- `git diff --word-diff aidocs/framework/adding_a_new_codeagent.md` reviewed: only
  punctuation/wording, no changed code spans (compare the set of backtick spans
  before/after with a small script).
- `grep -n '—' website/content/docs/development/{_index,architecture}.md` shows only real asides.
- `grep -rn 'workflows.md\|_task_git_cmd\|create_new_release\|assert_counters' website/content` returns nothing.
- `grep -rn 'tar\.gz' website/content/docs/development/` shows only the
  legacy-fallback mention.
- Run the documented syntax-check loop on the current tree (expect exit 0), and
  once on a scratch dir with one broken file (expect `FAIL:` and exit 1).

## Risk

### Code-health risk: low
- Moving sections breaks inbound links/anchors (setup-install `#testing-changes`, README, release_process.md pointer) · severity: low · → mitigation: covered by step 4 and `check_links.py`

### Goal-achievement risk: medium
- The delegated prose pass on the 1665-line checklist could change a technical meaning or a code span while rewording · severity: medium · → mitigation: inline post-phase codespan_invariance_check

### Planned mitigations
- timing: post-phase | name: codespan_invariance_check | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: prose pass could alter code spans or technical meaning | desc: diff code blocks, inline code spans, headings and § refs before/after the prose pass

## Post-Review Changes

### Change Request 1 (2026-12-13 08:10)
- **Requested by user:** five concerns from review: archive reader rules, `ait git` gateway vs `task_git`, ID allocation without a remote and child numbering, locks without a remote, ShellCheck command scope.
- **Changes made:** architecture.md now gives each archive reader's rule separately (`search_archived_task` reads both numbered formats; `iter_all_archived_files` and `scan_max_task_id` skip a `.tar.gz` twin and read only the first legacy archive; `resolve_task_file`/`resolve_plan_file` read one numbered bundle, `.tar.zst` preferred), and task-format.md's general sentence says readers differ and links there. `ait git` is described as a gateway on top of `task_git()` (refuses repository-redirecting globals, dedicated pull/push handlers, linked to commands/sync). Task IDs: remote vs local counter (auto-push on a later remote), child numbering from active, archived and compressed-archive children plus the per-parent lock. Locks: skipped entirely without a remote. shell_conventions.md: the command covers `aitask_*.sh` only, not `lib/`.
- **Files affected:** website/content/docs/development/architecture.md, website/content/docs/development/task-format.md, aidocs/framework/shell_conventions.md
- **Concern resolutions:** archive rules: fixed (architecture.md lib/archive_scan.sh; task-format.md Archive Storage), and a further error found while fixing (resolve_task_file reads only one numbered bundle) also fixed; ait git: fixed (architecture.md Dispatcher, task_git bullet, Task data branch); Task IDs: fixed (architecture.md Task IDs); locks: fixed (architecture.md Task locks); lint scope: fixed (shell_conventions.md Linting).

### Change Request 2 (2026-12-13 08:35)
- **Requested by user:** three concerns: counter auto-publish and uniqueness scope, locks keyed on `origin` (acquire vs check/init), the worktree guard allowing recovery commands.
- **Changes made:** Task IDs: names `origin`; uniqueness scoped to checkouts sharing the counter; the local counter is published only when `origin` has no `aitask-ids` branch, otherwise the remote counter is used and the local value is not carried over. Task locks: names `origin`; without it taking/releasing does nothing and succeeds, `--check` reports free, `--init` fails. `task_git()`: the guard applies only in data-branch mode, allows read-only and recovery commands, covers the six in-progress states, links `ait git-health`.
- **Files affected:** website/content/docs/development/architecture.md
- **Concern resolutions:** auto-publish: fixed (architecture.md Task IDs, verified aitask_claim_id.sh:247-290); lock origin: fixed (architecture.md Task locks, verified aitask_lock.sh:57-65,160,343,415); guard: fixed (architecture.md task_git bullet, verified task_utils.sh assert_data_worktree_clean and AIT_GIT_INPROGRESS_STATES).

## Final Implementation Notes
- **Actual work done:** `development/_index.md` is now a short `advanced` overview that groups and links the section's pages and points contributors to `CLAUDE.md`, `aidocs/framework/` and `website/README.md`. Its public architecture moved to the new `development/architecture.md` (dispatcher, directory layout, shell libraries, task IDs, task locks, task data branch), corrected against the code. Contributor-only facts went to their owners: test-runner details that CLAUDE.md lacked → `aidocs/framework/testing_conventions.md` "Running the suites" (interpreter selection, worker-crash behaviour, a per-file `bash -n` loop that returns non-zero); ShellCheck → `shell_conventions.md` "Linting"; the release pointer in `release_process.md` now names only the Releases workflow; the docs-sync rule → `documentation_conventions.md` "Which page a change updates". `task-format.md` Archive Storage now says `.tar.zst`. Cross-references were retargeted in `setup-install.md`, `development/skills/_index.md` and `README.md`. `adding_a_new_codeagent.md` got a prose pass (delegated, then reviewed): 85 of 95 em dashes and about 46 of about 62 bold spans removed; the rest sit in code blocks or a heading, or are term definitions and list labels.
- **Deviations from plan:** The setup-install link points to `CLAUDE.md#testing` (which owns the knobs and opt-out) rather than to testing_conventions.md. The `website/content/docs/` row of the directory table was dropped: that directory exists only in the aitasks repository, and CLAUDE.md lists it.
- **Issues encountered:** Hugo 0.172 fails on Docsy's removed `.Site.AllPages`, so verification used a checksum-verified Hugo 0.155.3 in the scratchpad. Two review rounds widened the architecture page's precision: archive readers follow three rules (`search_archived_task` reads both numbered formats; `iter_all_archived_files` and `scan_max_task_id` skip a `.tar.gz` twin and read only the first legacy archive; `resolve_task_file`/`resolve_plan_file` read one numbered bundle, `.tar.zst` preferred); the counter and locks key on `origin`; `ait git` is a gateway on top of `task_git()`; the `task_git` guard allows read-only and recovery commands, and only in data-branch mode.
- **Key decisions:** The t2504 inbox note (check_links.py constant rename) was not applied: the rename is not on HEAD, and t2504 updates the documentation_conventions.md passage after this commit. Split rather than reshape, so `_index.md` stays an overview. No second copy of the testing rules: CLAUDE.md remains their owner and aidocs adds only the gaps. Pre-existing prose patterns on pages this task only touched were left as they are, each with a disposition.
- **Documentation review:** setup-install.md level=ok prose=findings:1 (pre-existing em-dash list labels, left as is) reader=not-run(not-beginner) claims=ok; development/_index.md ok/ok/not-run(not-beginner)/ok; development/architecture.md ok/ok/not-run(not-beginner)/ok (rechecked over 3 rounds); development/skills/_index.md level=findings:1 (no depth, pre-existing) prose=findings:1 (pre-existing em dash) reader=not-run(untagged) claims=ok, both left as is; task-format.md ok/findings:1 (pre-existing list labels, left as is)/not-run(not-beginner)/ok; the six aidocs pages: level=findings:1 (no frontmatter by design; the level model applies to the website) reader=not-run(untagged) claims=ok, and documentation_conventions, shell_conventions and testing_conventions have prose=findings:1 for pre-existing bold or em dashes outside this task's lines (left as is). Facts moved, none deleted: test internals → CLAUDE.md (already there) and testing_conventions.md; ShellCheck → shell_conventions.md; release steps → release_process.md (already there); docs sync → documentation_conventions.md; `_task_git_cmd()` → tui_conventions.md (already there).
- **Upstream defects identified:** `.aitask-scripts/lib/archive_scan.sh:162 / .aitask-scripts/lib/task_utils.sh:3858 — archive readers disagree when a numbered .tar.zst and .tar.gz bundle coexist: search_archived_task finds a task held only in the .tar.gz bundle, while resolve_task_file, resolve_plan_file, scan_max_task_id and iter_all_archived_files never read it (and the iterators read only the first legacy archive)`
