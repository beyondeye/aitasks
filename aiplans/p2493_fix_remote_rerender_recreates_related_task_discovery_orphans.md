---
Task: t2493_fix_remote_rerender_recreates_related_task_discovery_orphans.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2493 — Keep local remote renders out of the committed prerender dirs

## Context

`aitask_skill_rerender.sh remote` re-renders every local `*-remote-` dir,
including the gitignored `aitask-explore-remote-` and `aitask-fold-remote-`.
Their templates reference `.claude/skills/task-workflow/related-task-discovery.md`.
The renderer always places a closure leaf in `<source-dir>-<profile>-/`
(`skill_template.py` `rewrite_ref` / `_target_path_for`), so the file lands in
`task-workflow-remote-/`. That dir is also the **committed headless prerender
dir** (`lib/headless_prerenders.sh`, un-ignored in `.gitignore`), so the file
appears untracked there. `aitask_skill_verify.sh` then reports it as
`PRERENDER_ORPHAN`, because no headless closure (pickrem/pickweb) renders it.

Findings that shaped the fix:
- **The file is needed.** The local explore/fold remote renders point at
  `task-workflow-remote-/related-task-discovery.md`. t2392_3 deleted it, so that
  reference dangles today. "Stop writing it" would break explore and fold under
  the `remote` profile.
- **It can live outside the committed dirs (the user's question): yes.**
  task-workflow itself never references the procedure. Its only users are
  explore, fold, contribution-review and note. If the source moves to
  `.claude/skills/aitask-fold/`, every render writes it to
  `aitask-fold-<profile>-/`, which `.gitignore` (`.claude/skills/*-/` etc.)
  ignores for every profile and agent. The procedure is about finding tasks to
  fold, so fold is its natural owner.
- **It is the only leak today.** Measured: walking every non-headless template's
  `remote` closure for all 3 agents, the only targets inside a committed
  prerender dir that no headless closure renders are the three
  `task-workflow-remote*/related-task-discovery.md` files, from explore and fold.

Outcome: a `remote` rerender writes nothing new into the release dirs. The
explore/fold references resolve. A new static verify check makes verify predict
what the rerender writes, so the two closure definitions cannot drift apart
again silently.

Working mode: current branch (`main`), profile `fast`, no worktree.

## Implementation

1. **Move the procedure** (keep its history):
   `git mv .claude/skills/task-workflow/related-task-discovery.md .claude/skills/aitask-fold/related-task-discovery.md`.
   In its intro sentence, add `aitask-note` to the list of users, and add one
   sentence saying it lives in `aitask-fold/` (not `task-workflow/`) so that the
   `remote` renders of its non-headless users stay out of the committed
   `task-workflow-remote-` prerender dirs.

2. **Repoint every reference** from `task-workflow/related-task-discovery.md` to
   `aitask-fold/related-task-discovery.md`:
   - `.claude/skills/aitask-explore/SKILL.md.j2:164`
   - `.claude/skills/aitask-fold/SKILL.md.j2:42`
   - `.claude/skills/aitask-contribution-review/SKILL.md:196` (non-templated, reads the source)
   - `.claude/skills/aitask-note/SKILL.md:78` (non-templated)
   - `tests/test_note_with_live_composition.sh:539` (asserts the path string)
   - `aidocs/codeagents/codex_questions_prototype.md:637` (path in a table)

   Codex and OpenCode need no separate port. Their explore/fold variants render
   from the same `.claude` source, and their contribution-review/note wrappers
   point at the `.claude` files.

3. **Regenerate the goldens** for `aitask-explore` and `aitask-fold`
   (`tests/golden/skills/<skill>/SKILL-{default,fast,remote}-claude.md`), using
   the command in `aidocs/framework/skill_authoring_conventions.md`
   ("Regenerate goldens…"). Expected diff: only the one path line per file.

4. **Static guard in `.aitask-scripts/aitask_skill_verify.sh`** — "a local
   closure leaks into a prerender dir":
   - In the template loop, for every template **without**
     `prerender_for_headless`, and for each `headless_profiles` × `agents`, run
     the existing read-only
     `"$PYTHON" "$SKILL_TEMPLATE_PY" walk-targets "$tpl" <profile.yaml> "$agent" "$REPO_ROOT"`.
     Append `skill<TAB>agent<TAB>profile<TAB>path` lines to a new
     `$VERIFY_TMP/local_targets`. A failing call →
     `VERIFY_FAIL: <skill> agent=<a> profile=<p> local closure targets unavailable — leak check skipped`,
     `failures+1`, and `local_targets_complete=0`. This fails closed: an
     incomplete set never gives an all-clear.
   - After the loop, next to `_headless_dirs_guard`, add `_local_leak_guard`. It
     runs only when the headless target union is complete (`targets_complete==1`)
     and the local set is complete. It reuses `ait_headless_prerender_dirs` for
     the dir list (exit status checked, same as the existing guard), builds the
     headless `target_set`, and prints one line for each local target that lies
     under a prerender dir and is not in the set:
     `PRERENDER_LOCAL_LEAK: <path>: the <p> render of <skill> (agent=<a>, not a headless skill) writes it into a committed headless prerender dir, but no headless closure renders it — a <p> rerender leaves it untracked there; move its source out of <source-dir>/ or make it part of a headless closure`.
     Each printed line counts as one failure. Deduplicate by path plus skill, so
     three agents do not each repeat one shared path.
   - **Scope: shipped profiles only, stated where it is enforced.** The guard
     walks the top-level `aitasks/metadata/profiles/<p>.yaml` (the same
     discovery `headless_profiles` already uses). `aitask_skill_render.sh`, and
     with it the rerender, resolves profiles through `aitask_scan_profiles.sh`,
     where a per-user `profiles/local/<p>.yaml` overrides the shipped one. Such
     an override can render different references into the same `-<p>-` dirs.
     So the static guarantee covers the shipped profiles only. The **on-disk
     `PRERENDER_ORPHAN` guard is kept unchanged** as the check of what a
     rerender actually wrote, whatever profile it resolved. Say this in the
     guard's code comment, in its message ("the shipped `<p>` profile's render
     of …"), and in the docs paragraph (step 5). No attempt is made to model
     local overrides.
   - The orphan guard is not changed. Cost: about 13 extra templates × 3
     `walk-targets` calls, roughly 2 s per verify run (measured: all remote
     walks together take 2.7 s).

5. **Docs** — `aidocs/framework/skill_authoring_conventions.md`, after the
   `PRERENDER_ORPHAN` paragraph: add a short paragraph on `PRERENDER_LOCAL_LEAK`.
   A procedure that only non-headless skills reference must not live in a dir
   whose `<dir>-<headless-profile>-` render is committed. Put it in its owning
   skill's dir instead (example: `aitask-fold/related-task-discovery.md`).
   State the scope: the check covers the shipped headless profiles; a
   `profiles/local/` override is covered only by the on-disk `PRERENDER_ORPHAN`
   guard. Also extend the `PRERENDER_ORPHAN` recovery sentence, in
   current-state wording. A leftover appears when a closure shrinks **or when a
   procedure's source moves to another dir**. Remove exactly the files the
   verifier names (`rm <path>`). Never `git clean` a prerender dir, because
   that also drops untracked files a headless closure does render and that are
   waiting to be committed.

## Tests

6. **New `tests/test_remote_rerender_prerender_clean.sh`**, self-contained, in
   the RV1 style of `tests/test_headless_prerender_delivery.sh`. It prints
   `SKIP` when no python with `minijinja` + `yaml` is available.
   - **Git config isolation:** at the top, `export GIT_CONFIG_GLOBAL=/dev/null
     GIT_CONFIG_NOSYSTEM=1`, so the user's global/system excludes cannot change
     what `git status`, `git check-ignore` or verify's `ls-files
     --exclude-standard` see. Commits pass `-c user.email/-c user.name`
     explicitly, as the fixture already does.
   - Build a scratch release checkout with `hr_build_release_checkout`
     (`tests/lib/headless_release_fixture.sh`). It captures this working tree,
     uncommitted edits included. **That fixture copies no root `.gitignore`**,
     so copy `$PROJECT_DIR/.gitignore` into the checkout and commit it. The
     shared helper stays unchanged, so the other tests are unaffected. Assert
     the rules are live with a precondition check:
     `git check-ignore -q .claude/skills/aitask-fold-remote-/x` is ignored, and
     `git check-ignore -q .claude/skills/task-workflow-remote-/x` is not. If this
     fails, abort the test and say why, so it cannot pass vacuously. Provision
     `aitasks/metadata/profiles/` from `seed/profiles/` as
     `aitask_release_verify.sh` does. It holds no `local/` override, so the run
     exercises the shipped profiles that the static guard covers.
   - In the checkout, run `aitask_skill_render.sh aitask-explore` and
     `aitask-fold --profile remote --agent <a>` for claude/codex/opencode (the
     local renders a developer has), then `aitask_skill_rerender.sh remote`.
   - Assert **no change in the release dirs**: `git status --porcelain
     --untracked-files=all -- <ait_headless_prerender_dirs>` is empty. That
     means no new untracked file and no modified committed prerender.
   - Assert **the local references resolve**: in each agent's
     `aitask-explore-remote*/SKILL.md` and `aitask-fold-remote*/SKILL.md`,
     extract the `related-task-discovery.md` path. It must exist, must not lie
     under a prerender dir, and must be gitignored (`git check-ignore`).
   - Assert **verify passes**: `aitask_skill_verify.sh` exits 0, with no
     `PRERENDER_ORPHAN` and no `PRERENDER_LOCAL_LEAK`.
   - **Negative control (the defect's shape):** in a fresh checkout, add
     `.claude/skills/task-workflow/zz-t2493-probe.md` and a scratch
     non-headless template that references it, with canonical stubs (as in
     `tests/test_skill_verify.sh`), and commit both. Verify must exit 1 with
     `PRERENDER_LOCAL_LEAK: .claude/skills/task-workflow-remote-/zz-t2493-probe.md`.
     Then render the probe for `remote` and run the rerender. Assert **both
     sides of the ignore boundary** with the project rules in place. The probe
     file is visible as untracked (`?? .claude/skills/task-workflow-remote-/zz-t2493-probe.md`
     in `git status --porcelain --untracked-files=all`, and `git check-ignore`
     exits 1). The relocated `aitask-fold-remote-/related-task-discovery.md` in
     the same checkout is ignored (`git check-ignore` exits 0). Verify must also
     report the probe as `PRERENDER_ORPHAN`, which shows the on-disk guard still
     catches the actual write. Together these show the static guard predicts the
     rerender's write before anyone runs it.
   - Uses `assert_counters_init` / `assert_counters_load` only if any block runs
     in a subshell. Plan: no subshells.

## Verification

- `bash tests/test_remote_rerender_prerender_clean.sh`
- `bash tests/test_skill_verify.sh`, `bash tests/test_skill_rerender.sh`,
  `bash tests/test_headless_prerender_delivery.sh`, `bash tests/test_note_with_live_composition.sh`
- Goldens, run explicitly. A bare `bash tests/test_skill_render_*.sh` would run
  only the first match and pass the rest as arguments:
  `bash tests/test_skill_render_aitask_explore.sh` and
  `bash tests/test_skill_render_aitask_fold.sh` (the two whose goldens change),
  then the full set with
  `for t in tests/test_skill_render_*.sh; do bash "$t" || echo "FAILED: $t"; done`.
  Any `FAILED:` line is a failure.
- `./.aitask-scripts/aitask_skill_verify.sh`
- `shellcheck .aitask-scripts/aitask_skill_verify.sh tests/test_remote_rerender_prerender_clean.sh`
- Real checkout: `./.aitask-scripts/aitask_skill_rerender.sh remote`, then
  `git status --short` on the three `task-workflow-remote*` dirs → nothing.

## Out of scope

- Installed projects keep the old `.claude/skills/task-workflow/related-task-discovery.md`
  (install is additive `cp`). After the change nothing references it, so it is
  inert. Removing it means a `retired_skills_manifest.txt` FILE/SHA record,
  which is pruning behaviour, kept separate per the "split deletion out of bug
  fixes" rule. See `## Risk`.
- Stale local `task-workflow-{fast,default}-/related-task-discovery.md` renders
  are gitignored and harmless. Deleting stale closure files is t2478's job.
- **Existing checkouts that already ran a `remote` rerender** still hold
  untracked `.claude/skills/task-workflow-remote-/related-task-discovery.md`,
  `.agents/skills/task-workflow-remote-codex-/related-task-discovery.md` and
  `.opencode/skills/task-workflow-remote-/related-task-discovery.md`. The
  changed rerender leaves them in place, and the unchanged guard keeps naming
  them as `PRERENDER_ORPHAN`. Cleanup stays manual, with no automated deletion
  in this task. Guidance: `rm` exactly those three named paths, if present and
  untracked. Never `git clean` the dir. This goes in the commit message body
  and the Final Implementation Notes, which are history surfaces. Step 5 gives
  the generic current-state rule in the docs. This checkout has none of the
  three files (t2392_3 removed them).

## Risk

### Code-health risk: low
- Installed projects keep an inert copy of the old `.claude/skills/task-workflow/related-task-discovery.md` (additive install; nothing references it after the change) · severity: low · → mitigation: retire_old_related_task_discovery_path
- The new `PRERENDER_LOCAL_LEAK` walk adds ~2 s to every verify run, and a non-headless template that no longer renders under a headless profile now fails verify (today all 13 render cleanly under `remote`) · severity: low · → mitigation: none

### Goal-achievement risk: low
None identified.

### Planned mitigations
- timing: after | name: retire_old_related_task_discovery_path | type: chore | priority: low | effort: low | inline_risk: low | added_complexity: low | addresses: installed projects keep an inert copy of the old task-workflow/related-task-discovery.md | desc: Add a FILE record for .claude/skills/task-workflow/related-task-discovery.md plus the SHA of every blob shipped at that path to .aitask-scripts/retired_skills_manifest.txt, with a tests/test_prune_retired_skills.sh case, so upgrades prune the inert old copy (spawned, not inlined: pruning is kept out of bug fixes)

## Step 9

Post-implementation: commit code (`bug: … (t2493)`) and plan separately, then
archive per Step 9 of the task workflow.
