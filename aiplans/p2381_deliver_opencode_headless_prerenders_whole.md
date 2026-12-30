---
Task: t2381_deliver_opencode_headless_prerenders_whole.md
Base branch: main
Output branch: main
---

# t2381 — Deliver the OpenCode headless prerenders whole

## Context

t2365 made install, upgrade and `ait setup` deliver the release's exact headless
prerender list for Codex (`.agents/skills/`). OpenCode still follows the pre-fix path:

- `install.sh install_opencode_staging` (install.sh:965) only stages the release's
  `opencode_skills/` into `aitasks/metadata/opencode_skills/`. Nothing on install or
  upgrade writes `.opencode/skills/`.
- `setup_opencode` (aitask_setup.sh:5836) copies the `SKILL.md` of every staged
  `aitask-*` dir, the rendered `aitask-pickrem-remote-/` and `aitask-pickweb-remote-/`
  included, and nothing else. The remote skills are therefore half-installed: no
  `task-workflow-remote-/` or `ait-git-remote-/` closure, no `materialize-active.md`.
- It overwrites `opencode_tool_mapping.md` and `opencode_planmode_prereqs.md` with no
  check for local changes.

The release manifest (`seed/headless_prerenders.txt`, written by
`aitask_headless_manifest.sh`) already lists all 47 tracked files under the 4 OpenCode
prerender dirs. The release staging copies each `.opencode/skills/*/` dir whole
(release.yml:181-186), so the full closure is already in
`aitasks/metadata/opencode_skills/`. What is missing is consumer-side delivery: the
classifier, sync and rejected-manifest filter in `lib/headless_prerenders.sh` only look
at `.agents/skills/`.

Plan review found two more defects, both verified against the code and both fixed
here (Design, findings 1-2):
- Setup's protection snapshot can miss a manifest that only becomes available after
  `setup_data_branch`. This affects Codex today.
- The mapping-copy fallback in `setup_opencode` would overwrite local edits when the
  stored manifest comes from an older release.

**User decisions (2026-12-29):**
1. **Always deliver**, as for Codex. Every install and upgrade delivers the OpenCode
   set, and setup re-syncs it whether or not OpenCode is installed. OpenCode
   *configuration* (`opencode.json`, `.opencode/instructions.md`, `.opencode/commands/`,
   the `aitask-*` wrappers) stays behind setup's prompt.
2. **The two mapping files become manifest extras**, like `codex_tool_mapping.md`. The
   sync owns them, and a local edit is kept and reported.

**Out of scope (as in t2365):** automatic recovery of already-dirty checkouts (a
SKILL.md-only copy that the old setup left *untracked* is preserved and reported, not
converged). Pruning retired staging dirs is t2382. No OpenCode equivalent of
`refresh_codex_rendered_entries` exists or is needed. `setup_codex_cli`'s own copy of
`codex_tool_mapping.md` when no manifest is stored (rc 1, staging from before t2365) is
still unguarded. It is the same shape as finding 2, for Codex. It is left unchanged
here and reported at Step 8b as an upstream-defect follow-up.

**Advisory notes acknowledged at pick.** t2430's orphan guard scans only the files
*inside* `ait_headless_prerender_dirs`. The mapping extras sit directly in
`.opencode/skills/`, outside those dirs, exactly like `.agents/skills/codex_tool_mapping.md`,
so they do not trip it. This plan neither rerenders nor commits prerender dirs (t2392_3 /
t2493). t2511's fixture contract (subshell, fail-closed, status checked) is kept.

## Design

- **One delivery engine, two roots.** `lib/headless_prerenders.sh` gains a delivery-root
  list (`.agents/skills/`, `.opencode/skills/`). The classifier and the rejected-manifest
  filter cover both roots. The sync body becomes `_ait_sync_headless_prerenders`,
  parameterised by root, staging subdir, label and summary tag. `sync_codex_headless_prerenders`
  and the new `sync_opencode_headless_prerenders` are thin wrappers. Codex behaviour is
  unchanged.
- **Per-agent output.** Each sync counts and prints only the protected lines under its
  own top dir (`.agents` / `.opencode`, the dir itself included). A protected OpenCode
  path is therefore reported once, by the OpenCode sync, and never shows up in the
  Codex list.
- **Setup.** `setup_opencode` skips rendered `*-` dirs (the sync delivers them whole).
  It copies a mapping doc only when the stored-manifest lookup is genuinely absent
  (rc 1), or when the manifest is trusted (rc 0) but does not list that doc. A rejected
  lookup (rc 2) never writes over a shipped file. A new `setup_opencode_agent` runs
  `setup_opencode` when OpenCode is installed, then the OpenCode sync either way, like
  `setup_codex_agent`.
- **Baselines unchanged in shape.** `AIT_SETUP_PROTECTED_HEADLESS` and
  `AIT_INSTALL_PROTECTED_HEADLESS` now hold both roots' protected paths, and they are
  unioned into the dirty baselines exactly as before.
- **Protection follows the manifest that is actually delivered (review finding 1,
  verified).** `snapshot_pre_setup_dirty` runs before `setup_data_branch` (main(),
  aitask_setup.sh:7835-7836). In a fresh clone of a branch-mode project, `aitasks` is
  absent at snapshot time, so `ait_resolve_data_root` fails with `no-aitasks`. The lookup
  then reads as rejected (rc 2) and `AIT_SETUP_PROTECTED_HEADLESS` stays empty.
  `setup_data_branch` then connects the existing remote data branch, so the later lookup
  in `setup_codex_agent` is trusted. The sync then runs with an empty protection list and
  overwrites a tracked local edit on disk. The commit still keeps it out, because the
  main baseline lists it, but the bytes are already lost. This defect exists for Codex
  today, and this task would extend it to OpenCode. The fix:
  - The snapshot records the identity of the manifest it classified
    (`AIT_SETUP_HEADLESS_CLASSIFIED`: path plus sha256, empty when none) and its mode
    (`AIT_SETUP_HEADLESS_MODE`, from the same VERSION probe).
  - New `_setup_ensure_headless_protection`. When the stored manifest is now trusted and
    its identity differs from the recorded one (none, or another file), it classifies the
    current manifest in the recorded mode. It **unions** the result into
    `AIT_SETUP_PROTECTED_HEADLESS` and its paths into `AIT_SETUP_DIRTY_BASELINE` (in
    every mode, as the snapshot does), then records the new identity. Protections are
    never removed: the snapshot's own lines and the main baseline stay as they were.
  - **One narrow flag transition (review finding 1a, verified).** With
    `AIT_SETUP_HEADLESS_REJECTED=1`, `commit_framework_files` (aitask_setup.sh:6953)
    keeps every candidate in the static prerender scope out of the commit. A repair the
    sync delivered correctly after the data root appeared would therefore stay
    uncommitted.
    - The snapshot records **why** a rejected lookup happened:
      `AIT_SETUP_HEADLESS_REJECT_CAUSE=absent-data` only when `<project>/aitasks` is
      neither present nor a symlink (`[[ ! -e … && ! -L … ]]`), and empty for every
      other rejection.
    - `_setup_ensure_headless_protection` clears `AIT_SETUP_HEADLESS_REJECTED` (and the
      cause) only when all of these hold:
      - the cause is `absent-data`;
      - the lookup is now trusted (rc 0);
      - the recorded mode is `strict` or `bootstrap`;
      - `AIT_SETUP_BASELINE_UNVERIFIED` is not set;
      - the classification and the baseline union above both completed.
    - Every genuine verification failure keeps the flag: a foreign or dangling link, the
      wrong data branch, a malformed manifest, a link beneath the data root, an
      unverified mode.
    - The commit filter itself is unchanged, and no published-file registry is added.
    - After the clear, the run commits exactly what a run trusted from the start would
      commit. The late classification protects every manifest path (linked ancestors,
      staged removals and edits included), and the snapshot's main baseline still holds
      the framework changes that existed before the run.
  - It is called from `main()` immediately after `setup_data_branch`, the first point
    where a data root can appear, before anything writes a manifest path. It is also
    called from `_setup_deliver_headless_prerenders` right before each sync (idempotent
    by identity), so test drivers that skip `main()` are covered too.
  - Why this is still a pre-run state: between the snapshot and the first sync, no step
    writes a manifest path. `setup_data_branch`, the gitignore and config steps do not.
    `setup_codex_cli` and `setup_opencode` skip `*-` dirs and never write a listed mapping
    doc. The test (T1) pins it.
- **Mapping docs a trusted manifest does not list (review finding 2, verified).** A
  manifest stored by a t2365-era release lists the OpenCode prerender dirs but not the
  two OpenCode docs. In branch mode, new setup scripts on main can meet that older
  manifest on the data branch. So the copy that remains (manifest absent, or trusted but
  not listing the doc) is guarded, `_setup_copy_opencode_doc <doc>`:
  - Classify the destination with `ait_manifest_changes`, against a one-line manifest
    built from the staging file's hash (mode 100644), in the snapshot's mode.
  - Clean → publish it with the no-follow publish helper: an absent doc is installed, and
    a tracked, clean, stale doc is updated.
  - Any reason (modified, staged, untracked in strict, divergent in bootstrap, ignored,
    link, index-flag) → leave it byte-unchanged, report `<path> (<reason>)`, and union
    the path into `AIT_SETUP_DIRTY_BASELINE`. A bootstrap commit-all then cannot sweep it.
  - The staging file must be a regular file with no linked ancestor beneath the data
    root. Otherwise nothing is written and it is reported.

## Files to change

- `.aitask-scripts/lib/headless_prerenders.sh`
- `.aitask-scripts/aitask_setup.sh`
- `install.sh`
- `tests/lib/headless_release_fixture.sh`
- `tests/test_headless_prerender_delivery.sh`
- `aidocs/framework/skill_authoring_conventions.md`
- `aidocs/framework/adding_a_new_codeagent.md`
- `website/content/docs/installation/_index.md`

## Implementation steps

0. **Shared-file gate.** At pick time `aitask_setup.sh` carried another session's hunks
   (t2672). They are committed now (75d702f30) and every file above is clean against
   `HEAD`. Immediately before the **first** edit of each file, run
   `git diff --quiet HEAD -- <file>`. If it fails, do the other files first. If it still
   fails when they are done, stop and ask. Before the commit, review the full hunks of
   each file (`git diff HEAD -- <file>`) and commit by path only.

1. **`lib/headless_prerenders.sh`**
   - Header comment: delivery covers the manifest's `.agents/skills/` and
     `.opencode/skills/` parts. `.claude/skills/` still arrives through `install_skills`.
   - `ait_headless_extra_files` adds `.opencode/skills/opencode_planmode_prereqs.md` and
     `.opencode/skills/opencode_tool_mapping.md`. Comment: these are tracked files
     outside the dirs whose delivery the manifest owns (the per-agent tool-mapping docs).
   - New `ait_headless_delivery_roots`, which prints `.agents/skills/` and
     `.opencode/skills/`, and `ait_headless_root_lines <manifest> <root>`, which prints
     the manifest lines under `<root>` unchanged. `ait_headless_codex_lines` becomes
     `ait_headless_root_lines "$1" .agents/skills/` (kept: `ait_headless_shipped_dirs`
     and the Codex refresh use it). New `ait_headless_delivery_lines <manifest>`: the
     lines under any delivery root.
   - `_ait_manifest_changes_raw` reads `ait_headless_delivery_lines`. The comments say
     "delivery path" instead of "Codex manifest path".
   - `ait_headless_rejected_scope_filter` builds its scope from every prerender dir and
     extra under any delivery root, and from their ancestors (`.opencode`,
     `.opencode/skills`), as it already does for `.agents`.
   - New `ait_headless_manifest_lists <manifest> <path>`: returns 0 when the path column
     holds `<path>` exactly. Used by `setup_opencode`.
   - Move the `sync_codex_headless_prerenders` body into
     `_ait_sync_headless_prerenders <project> <manifest> <protected> <root> <staging> <label> <tag>`:
     - lines from `ait_headless_root_lines "$manifest" "$root"`; `rest="${path#"$root"}"`;
       `srel="metadata/$staging/$rest"`;
     - `protected` is first filtered to the lines whose path is the root's top dir or
       below it (`.agents` / `.agents/*`, `.opencode` / `.opencode/*`). That filtered
       list drives both the `preserved` count and the "Pre-existing changes" warning;
     - every message uses `<label>`. The summary is
       `<label> headless prerenders (<tag>): installed=… unchanged=… preserved=… failed=…`,
       and the staging hint names `aitasks/metadata/<staging>/`;
     - otherwise unchanged: verified data root, ancestor checks on both sides, staging
       hash check, no-follow publish with the manifest mode.
   - Wrappers: `sync_codex_headless_prerenders` (`.agents/skills/`, `codex_skills`,
     `Codex`, `CODEX_PRERENDERS`) and `sync_opencode_headless_prerenders`
     (`.opencode/skills/`, `opencode_skills`, `OpenCode`, `OPENCODE_PRERENDERS`).

2. **`install.sh`**
   - `prepare_headless_protection`: the fallback (classifier failed) protects every
     delivery path: awk `$3 ~ /^\.(agents|opencode)\/skills\/./`. The missing-lib warning
     says "headless prerenders will not be delivered".
   - Comment block at install.sh:1369 and the call-site comment at :2056: Codex and
     OpenCode.
   - After the Codex sync call (install.sh:2076-2081), add the same guarded block for
     `sync_opencode_headless_prerenders` (`declare -F` guard, not gated on
     `EXISTING_INSTALL`, before `commit_installed_files`).
   - `install_opencode_staging` is unchanged.

3. **`aitask_setup.sh`**
   - `setup_opencode` (5836):
     - in the wrapper loop, `[[ "$skill_name" == *- ]] && continue`, with the same
       comment as `setup_codex_cli`;
     - mapping docs: run `ait_headless_stored_manifest` once (`hp_rc`, `hp_manifest`).
       - rc 2 → write nothing.
       - rc 0 and the manifest lists `.opencode/skills/<doc>` → nothing here; the sync
         owns it.
       - Otherwise (rc 1, or rc 0 without the doc: an older manifest) →
         `_setup_copy_opencode_doc <doc>`, never a plain `cp`.
       - Comment as in `setup_codex_cli`, naming the older-manifest case.
   - New `_setup_copy_opencode_doc <doc>` (Design, finding 2):
     - resolve the staging file through `ait_resolve_data_root` and check that no
       ancestor is linked;
     - build a one-line manifest in a temp file: `<staging sha256> 100644 .opencode/skills/<doc>`;
     - classify with `ait_manifest_changes` in `${AIT_SETUP_HEADLESS_MODE}`. When unset
       (a driver without the snapshot), derive it from `_ait_framework_version_tracked`:
       0 strict, 1 bootstrap, otherwise unverified;
     - clean → `_ait_headless_mkdirs` + `_ait_headless_publish`;
     - otherwise warn "OpenCode mapping left as is, local change: <path> (<reason>)" and
       union the path into `AIT_SETUP_DIRTY_BASELINE`.

     Returns 0 in every case except a failed publish (warned). `setup_opencode` treats a
     failed publish as a non-fatal warning, as today's `cp` failure was.
   - `snapshot_pre_setup_dirty`: set `AIT_SETUP_HEADLESS_MODE` from `vrc` (also on the
     bootstrap return), and `AIT_SETUP_HEADLESS_CLASSIFIED` to `<path>|<sha256>` after a
     trusted classification (empty otherwise). On a rejected lookup (rc 2), set
     `AIT_SETUP_HEADLESS_REJECT_CAUSE=absent-data` only when `aitasks` is neither present
     nor a symlink; leave it empty otherwise. Declare the three globals beside
     `AIT_SETUP_PROTECTED_HEADLESS` with comments.
   - New `_setup_ensure_headless_protection` (Design, finding 1). Look the manifest up.
     When it is trusted and its `<path>|<sha256>` differs from
     `AIT_SETUP_HEADLESS_CLASSIFIED`:
     - set `mode = ${AIT_SETUP_HEADLESS_MODE:-unverified}`;
     - append `ait_manifest_changes` lines to `AIT_SETUP_PROTECTED_HEADLESS` (deduped);
     - union their paths into `AIT_SETUP_DIRTY_BASELINE`, unless
       `AIT_SETUP_BASELINE_UNVERIFIED` is set (the commit refuses then anyway);
     - update `AIT_SETUP_HEADLESS_CLASSIFIED`;
     - then the narrow flag transition from the Design (finding 1a): clear
       `AIT_SETUP_HEADLESS_REJECTED` and `AIT_SETUP_HEADLESS_REJECT_CAUSE` only for
       cause `absent-data`, a trusted lookup, mode `strict|bootstrap`, a verified
       baseline and a completed classification and union.

     It never clears a protected line or a baseline entry. Info line:
     "Headless prerenders: classified the manifest that became available after the data
     branch was connected."
   - `main()`: call `_setup_ensure_headless_protection` right after `setup_data_branch`.
     `_setup_deliver_headless_prerenders` calls it before its sync.
   - New `_setup_deliver_headless_prerenders <codex|opencode>`: the stored-manifest case
     now inline in `setup_codex_agent` (5992-6000), parameterised by the sync function
     and the label. rc 0 → `_setup_ensure_headless_protection`, then the sync with
     `AIT_SETUP_PROTECTED_HEADLESS`; rc 1 → nothing; else re-read the reason and warn
     "<Label> headless prerenders not delivered: the stored manifest was rejected (…)".
     `setup_codex_agent` calls it with `codex`, then `refresh_codex_rendered_entries` as
     before.
   - New `setup_opencode_agent`, beside `setup_codex_agent`: `if _is_agent_installed
     opencode; then echo ""; setup_opencode; fi`, then
     `_setup_deliver_headless_prerenders opencode`. Comment: delivered whether or not
     OpenCode is installed; configuration stays opt-in.
   - `setup_code_agents` (5964): the `if _is_agent_installed opencode …` block becomes
     `setup_opencode_agent`.
   - Comments only: `AIT_SETUP_PROTECTED_HEADLESS` / `AIT_SETUP_HEADLESS_REJECTED`
     (6634-6640), the `snapshot_pre_setup_dirty` block (6853) and the
     `commit_framework_files` rejected branch (6953) say "Codex and OpenCode".

4. **`tests/lib/headless_release_fixture.sh` `hr_build_tarball`.** Mirror release.yml:
   for each `$rc/.opencode/skills/*/`, copy it whole into `$stage/opencode_skills/`.
   Copy the two mapping docs into `$stage/opencode_skills/`, and
   `$rc/.opencode/commands/.` into `$stage/opencode_commands/` when present. Add both
   dirs to the `tar` list.

5. **`tests/test_headless_prerender_delivery.sh`** (header lists the new cases)
   - Helpers:
     - `OPENCODE_PATHS` / `OPENCODE_COUNT` from the manifest;
     - `set_mismatches <dir> <disk|HEAD> <root>`, which `codex_set_mismatches` and a new
       `opencode_set_mismatches` wrap;
     - `run_setup_codex` → `run_setup_agents`, which adds `setup_opencode_agent` after
       `setup_codex_agent` (both CLIs stubbed absent, like `setup_code_agents`);
     - `run_setup_opencode_cli`: snapshot, `setup_opencode_agent` with
       `_is_agent_installed` true only for `opencode`, then `commit_framework_files`.
   - **M1:** the two OpenCode mapping files are listed.
   - **C1b** (own fixture, so the existing C1 counts stay):
     - `.opencode/skills/d/` with tracked, modified and untracked files, plus a pristine
       untracked file → strict `modified` / `untracked`, bootstrap pristine → none;
     - a symlinked `.opencode/skills` → every OpenCode path is `linked-ancestor`, and the
       link itself is listed;
     - `.claude/skills/…` is still never classified.
   - **I0:**
     - flip "`.opencode/skills` not written" → every OpenCode manifest path is on disk,
       byte-equal;
     - the output carries `OPENCODE_PRERENDERS): installed=$OPENCODE_COUNT unchanged=0 preserved=0 failed=0`;
     - no `opencode.json`, `.opencode/instructions.md` or `.opencode/commands`, and no
       non-rendered `aitask-*` dir in `.opencode/skills`;
     - a clean clone of the user's first commit carries the OpenCode set.
   - **B1:** the first framework commit holds the OpenCode set, and `.opencode` is clean.
   - **B2:**
     - (f) a divergent edit to `.opencode/skills/task-workflow-remote-/planning.md`;
     - (g) an edited `.opencode/skills/opencode_tool_mapping.md`.

     Both are kept on disk, absent from the first commit, and reported (`divergent`)
     under the OpenCode heading, not the Codex one.
   - **B3:** under a rejected manifest, `git ls-tree HEAD -- .opencode/skills` is empty.
   - **make_consumer:**
     - with codex=1, also stage a pre-refresh OpenCode state: `aitask-pickrem-remote-/SKILL.md`
       made stale (one line removed), `task-workflow-remote-/` and `ait-git-remote-/`
       moved away (the SKILL.md-only state the old setup left), and an old mapping;
     - with codex=0, `.opencode` is moved away too.
   - **U1:** flip ".opencode/skills unchanged" → HEAD holds the OpenCode set, byte-equal.
     The repeat upgrade and the following setup make no commit.
   - **U1b:** the OpenCode set is created and committed. No `opencode.json` or
     `.opencode/instructions.md` appears.
   - **P1:** a tracked edit to an OpenCode closure file survives an upgrade: kept on disk,
     absent from the upgrade commit, reported.
   - **SV1:** a tampered `opencode_skills/task-workflow-remote-/planning.md` staging
     source is not published and is reported `staging-mismatch`.
   - **DB1:**
     - the main upgrade commit and the linked-checkout commit both hold the OpenCode set;
     - in the foreign-`aitasks` negative control, `sync_opencode_headless_prerenders`
       writes nothing and reports the unverified data root;
     - the rejected-lookup case also keeps an edited OpenCode mapping.
   - **OC1 (the defect, OpenCode CLI "installed"):** a converged consumer, then
     `run_setup_opencode_cli`:
     - (a) a locally edited tracked `opencode_tool_mapping.md` is kept, not committed,
       and reported;
     - (b) with `task-workflow-remote-/` and `ait-git-remote-/` deleted and committed
       away first, setup restores the whole closure byte-equal and commits it;
     - (c) a retired rendered dir planted in staging
       (`aitasks/metadata/opencode_skills/aitask-retired-remote-/SKILL.md`) is not
       copied into `.opencode/skills/`;
     - (d) the stored manifest removed (rc 1, legacy): a missing mapping is installed, a
       tracked clean stale one is updated, and a tracked edited one is kept and reported;
     - (e) a malformed stored manifest (rc 2) → an edited mapping is left unchanged;
     - (f) **an older valid manifest** (finding 2): the stored manifest is replaced with
       the current one minus its two `.opencode/skills/opencode_*.md` lines.
       `opencode_tool_mapping.md` is tracked and locally edited, and
       `opencode_planmode_prereqs.md` was deleted and committed away. After
       `run_setup_opencode_cli`:
       - the edited mapping is byte-unchanged, reported `(modified)`, and absent from the
         commit;
       - the missing doc is installed byte-equal to staging and committed;
     - (g) bootstrap variant of (f), with the framework not tracked yet: an untracked
       divergent `opencode_tool_mapping.md` is kept, reported `(divergent)`, and absent
       from the first setup commit.
   - **T1 (finding 1, both roots): a fresh clone of a branch-mode project.**
     - Push the converged DB1 consumer (main and `aitask-data`) to a bare scratch
       remote, then `git clone` it. Precondition: `aitasks` is absent, so the snapshot
       lookup is rejected with `no-aitasks`.
     - In the clone, edit the tracked `.agents/skills/codex_tool_mapping.md`,
       `.opencode/skills/opencode_tool_mapping.md`, and one closure file under each
       root (`task-workflow-remote-codex-/planning.md`,
       `task-workflow-remote-/planning.md`).
     - Run setup's real sequence from the clone: `snapshot_pre_setup_dirty`,
       `setup_data_branch` (non-interactive, connects the remote data branch),
       `_setup_ensure_headless_protection`, `setup_codex_agent` and
       `setup_opencode_agent` with the CLIs stubbed absent, then
       `commit_framework_files`.
     - Assert the precondition holds: after `setup_data_branch` the stored manifest is
       trusted.
     - Also, before setup and per root, one shipped file deleted and the deletion
       committed (an absent file: `.agents/skills/ait-git-remote-codex-/SKILL.md`,
       `.opencode/skills/ait-git-remote-/SKILL.md`).
     - All four edits are byte-unchanged on disk, absent from any new commit, and
       reported under their own agent heading.
     - Precondition and result of the transition: the snapshot recorded
       `AIT_SETUP_HEADLESS_REJECT_CAUSE=absent-data`, and the flag is `0` after the
       ensure.
     - Both absent files are delivered byte-equal and **committed** by
       `commit_framework_files` (in `HEAD`), while the four edits stay out.
     - Repeat convergence: a second run of the same sequence in the clone makes no
       commit, keeps the edits unchanged and reported, and leaves nothing else dirty
       under `.agents` or `.opencode`.
     - A second variant drives the same sequence **without** the `main()` call (only the
       deliver-time ensure) and gets the same result.
     - **Pre-fix control:** the same sequence with HEAD's `aitask_setup.sh` and lib must
       overwrite the Codex edits on disk. That is the Codex half of the defect today; the
       OpenCode half has no sync at HEAD. Record the result.
     - If `setup_data_branch` cannot run in the fixture (environment needs), stop and
       report. Never substitute a hand-built symlink, which would not reproduce the
       ordering.
   - **C1/ensure unit (finding 1):** call `_setup_ensure_headless_protection` twice on
     the same manifest: the second call classifies nothing new (identity unchanged).
     After a protected line was recorded by the snapshot, a later ensure keeps it even
     when the path now reads clean (union, never clear).
     - Flag transition, driven through the globals in a sourced shell over the
       converged DB1 consumer:
       - `REJECTED=1` with cause `absent-data` and mode `strict` → `0`;
       - the same with mode `unverified` → stays `1`;
       - the same with `AIT_SETUP_BASELINE_UNVERIFIED=1` → stays `1`;
       - `REJECTED=1` with an empty cause (a genuine failure) → stays `1`.
     - **B3** (malformed manifest) still keeps every shipped file out of the commit,
       with `.agents/skills` and `.opencode/skills` ls-tree empty. Its cause is empty
       because `aitasks` exists.
     - The snapshot's cause recording: `absent-data` for a missing `aitasks`; empty for a
       dangling `aitasks` symlink and for a foreign link.
   - **W1:**
     - in install.sh, `sync_opencode_headless_prerenders` comes after the setup source
       and before `commit_installed_files`, and is not gated on `EXISTING_INSTALL`;
     - `setup_code_agents` calls `setup_opencode_agent`;
     - in `main()`, `_setup_ensure_headless_protection` is called after
       `setup_data_branch` and before `setup_code_agents`;
     - `setup_opencode` has no plain `cp` of a mapping doc left;
     - `setup_codex_agent` and `setup_opencode_agent` call
       `_setup_deliver_headless_prerenders codex|opencode`, which names both sync
       functions.

6. **Docs**
   - `aidocs/framework/skill_authoring_conventions.md` (~line 32): "deliver exactly that
     list's `.agents/skills/` and `.opencode/skills/` parts".
   - `aidocs/framework/adding_a_new_codeagent.md` §18f: syncs for Codex and OpenCode
     (`sync_codex_headless_prerenders`, `sync_opencode_headless_prerenders` over
     `_ait_sync_headless_prerenders`), the entry refresh is Codex-only, and a new agent
     with headless variants adds a delivery root, a staging subdir and a wrapper.
   - `website/content/docs/installation/_index.md`: one bullet in the always-installed
     list. `.agents/skills/` and `.opencode/skills/` receive the remote (headless) skill
     folders and their tool-mapping docs in every project, so a fresh clone can run the
     remote pick skills without `ait setup`. The "Optional" sections keep describing the
     wrappers and config that setup installs. Then run `python3 check_links.py --build`
     in `website/`.

7. **Step 9 (Post-Implementation):** current-branch workflow, so no merge. Commit the
   code by path (`bug: Deliver the OpenCode headless prerenders whole (t2381)`), then
   archive with `aitask_archive.sh 2381` and push with `./ait git push`.

### Post-phase (risk mitigations)

1. [cross_root_isolation] In `tests/test_headless_prerender_delivery.sh`, add case
   **X1**:
   - In a converged consumer, make one tracked edit under `.agents/skills/` and one under
     `.opencode/skills/`, both protected.
   - Tamper one staging source in each of `aitasks/metadata/codex_skills/` and
     `opencode_skills/`.
   - Run `sync_codex_headless_prerenders` alone. Its preserved list names only the
     `.agents` path. Every `.opencode/` file is byte- and mode-unchanged (sha snapshot
     before and after). The OpenCode tampered source is not reported.
   - Run `sync_opencode_headless_prerenders` alone and assert the mirror image.
2. [opencode_adversarial_cases] Add three P1 cases on `.opencode/skills/` paths. Each one
   asserts the on-disk state and that the path is absent from the upgrade commit:
   - (a) a tracked manifest file the user deleted is not recreated, and its deletion is
     not committed;
   - (b) the source path of a staged `git mv` under a shipped OpenCode dir is preserved;
   - (c) a symlink or a directory where an OpenCode file ships is preserved and reported,
     never followed or replaced.

## Verification

- `bash tests/test_headless_prerender_delivery.sh`: all pass, both normally and with
  `AIT_ATOMIC_PORTABLE_MV=1`.
- **Pre-fix control:** run OC1 (a)/(b) and I0's OpenCode assertions against HEAD's
  `aitask_setup.sh` / `install.sh` / lib, in a scratch copy of the framework. Expected:
  the mapping edit is overwritten, the closure is missing, and nothing is delivered on
  install. Record which assertions went red.
- Regressions: `tests/test_opencode_setup.sh`, `tests/test_codex_entrypoints_tool_mapping.sh`,
  `tests/test_install_upgrade_dirty_baseline.sh`, `tests/test_release_tarball.sh`,
  `tests/test_skill_verify.sh`, `tests/test_setup_git.sh`, `tests/test_agent_instructions.sh`,
  `tests/test_prune_retired_skills.sh`, `tests/test_codex_edit_capture_setup.sh`,
  `tests/test_headless_release_fixture_git_selectors.sh`, `tests/test_init_data.sh`,
  `tests/test_data_branch_setup.sh`, `tests/test_gitignore_data_symlinks.sh`.
- **Release input:** in a scratch `git clone` of the commit, run
  `AIT_PYTHON=~/.aitask/venv/bin/python ./.aitask-scripts/aitask_release_verify.sh . --manifest <scratch>/m.txt`.
  It must exit 0, and `m.txt` must list both OpenCode mapping files.
- `./.aitask-scripts/aitask_skill_verify.sh` in the repo is OK (no orphan from the extras).
- `shellcheck` on `install.sh`, `aitask_setup.sh`, `lib/headless_prerenders.sh`, the
  fixture and the test.
- `python3 website/check_links.py --build` (run from `website/`).

## Risk

### Code-health risk: low
- The classifier and the commit baselines now cover `.opencode/skills/` on every install, upgrade and setup. A misclassified path (a linked ancestor, a staged entry, an ignored local render) would overwrite or commit a consumer's OpenCode change · severity: low (residual — addressed by inline post-phase opencode_adversarial_cases, plus C1b, B2, P1 and OC1) · → mitigation: inline post-phase opencode_adversarial_cases
- Moving the Codex sync into a shared body could regress Codex delivery, or let one agent's sync write the other's root or report the other's protected paths · severity: low (residual — addressed by inline post-phase cross_root_isolation; the existing Codex assertions stay unchanged and must pass) · → mitigation: inline post-phase cross_root_isolation
- The late classification (`_setup_ensure_headless_protection`) assumes no step between the snapshot and the first sync writes a manifest path. A future step that did would make an overwritten edit look clean · severity: low (residual — T1 drives the real `setup_data_branch` sequence, and a pre-fix control shows the old overwrite; protections are only ever added) · → mitigation: none
- Clearing the rejected flag on an absent-data recovery lets that run commit delivered files again. A wrong cause or clear condition would let a genuine verification failure commit shipped paths · severity: low (residual — the cause is recorded only for an `aitasks` entry that is neither present nor a link, the clear needs a trusted lookup and a verified mode and baseline, and the unit cases pin every keep-the-flag branch) · → mitigation: none
- The guarded mapping copy now refuses to overwrite a locally changed mapping in the legacy and older-manifest paths, which earlier overwrote it. A user who wanted the overwrite must revert their edit · severity: low · → mitigation: none (intended; reported with its reason)
- `install.sh` gains a second delivery call on every upgrade. It is non-fatal (`|| true`, returns 0) and guarded by `declare -F` · severity: low · → mitigation: none

### Goal-achievement risk: low
- Projects that never use OpenCode gain inert `.opencode/skills/` files, committed on upgrade · severity: low · → mitigation: none (explicit user decision; config stays opt-in)
- An existing consumer whose old setup left an *untracked* SKILL.md-only copy, or an ignored one, keeps it, and the path is preserved and reported rather than converged · severity: low · → mitigation: none (same scope as t2365)

### Planned mitigations
- timing: post-phase | name: cross_root_isolation | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — shared sync body crossing agents | desc: Each agent's sync writes and reports only its own root, with the other root's staging tampered
- timing: post-phase | name: opencode_adversarial_cases | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — OpenCode path misclassification | desc: Deleted-file, staged-rename and symlink/dir-destination preservation cases for .opencode/skills/
