---
Task: t2430_remove_orphaned_related_task_discovery_prerenders.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2430 — Remove orphaned related-task-discovery prerenders + add an orphan check

## Context

t2388's closure audit found three committed headless prerenders that no
headless closure renders any more:

- `.claude/skills/task-workflow-remote-/related-task-discovery.md`
- `.agents/skills/task-workflow-remote-codex-/related-task-discovery.md`
- `.opencode/skills/task-workflow-remote-/related-task-discovery.md`

Re-measured this session (read-only Python walk over `walk_closure` for
`aitask-pickrem` / `aitask-pickweb` × claude/codex/opencode under
`remote.yaml`, compared against `git ls-files` of `ait_headless_prerender_dirs`):
132 closure targets, 135 tracked files. **Exactly these three** are
tracked-not-in-closure, and **no** closure target is untracked. `git grep` finds no
reference to `task-workflow-remote*/related-task-discovery.md` anywhere, and no
uncommitted diff in the shared worktree adds one. The **source**
`.claude/skills/task-workflow/related-task-discovery.md` is still live (explore /
fold / note / contribution-review reference it by source path) and is **not**
touched.

Why they persist and ship: `aitask_skill_rerender.sh` overwrites and never
deletes, `walk-verify` only checks closure targets against their fresh render
(it never looks at files outside the closure), and `aitask_headless_manifest.sh`
ships every tracked file under those dirs. So this plan removes the files and
closes the detection gap: `aitask_skill_verify.sh` fails on a file in a headless
prerender dir that no headless closure renders. `aitask_release_verify.sh` runs
the verifier unchanged on the clean release checkout, so the same check also
blocks a release.

In-flight overlap: t2381 (OpenCode headless delivery) edits setup and the
delivery parts of `lib/headless_prerenders.sh`. This plan only **calls**
`ait_headless_prerender_dirs` and edits neither file. No in-flight task touches
`aitask_skill_verify.sh` or `skill_template.py`.

## Implementation

### 1. Delete the three orphans

`git rm` the three paths above. Following t2388's precedent for its
`doc-review.md` copies, there is no retired-manifest entry: install is additive,
so consumer projects keep an unreferenced copy, which is harmless. This is a
stated limit, not new work.

### 2. `skill_template.py`: new read-only `walk-targets` mode

`.aitask-scripts/lib/skill_template.py`: add `_main_walk_targets(argv)`, using the
same argument shape and validation as `_main_walk_verify` (`<entry> <profile.yaml>
<agent> <repo_root>`, the profile filename taken from the original argument).
It runs `walk_closure(..., write=False, force=False)` and prints each target's
path **relative to repo_root**, one per line. On a walk error it writes
`skill_template walk error: …` to stderr and returns 1. It writes nothing to disk.
Wire it into `__main__` and the usage string (`walk-write|walk-check|walk-verify|walk-targets`).

This is a separate mode rather than a stdout change to `walk-verify`, so the
existing contract (silent on success, diagnostics on stderr) stays intact.

### 3. `aitask_skill_verify.sh`: orphan check

- Source `lib/headless_prerenders.sh` for `ait_headless_prerender_dirs` (the
  same single source the manifest writer and `.gitignore` parity use). Do not
  restate the list.
- In the existing headless-prerender block (per prerender skill × headless
  profile × agent), run `walk-targets` **first, before the
  missing-committed-entry guard** (the guard's `continue` would otherwise drop
  that whole closure from the target set). `walk-targets` renders in memory, so
  it needs no committed file. The Claude pickrem closure alone owns
  `.claude/skills/aitask-pickrem-remote-/materialize-active.md` (one of 9
  single-owner targets measured), so a target set collected after the guard
  would tell the maintainer to delete a valid file.
  Capture stdout only; route stderr to a `mktemp` file that the EXIT trap
  removes. Append the output to a `closure_targets` accumulator and count
  `closures_walked++`. If it fails, print `VERIFY_FAIL: … closure targets
  unavailable …`, increment `failures` and set `orphan_check_ok=0`. **Fail
  closed**: the orphan comparison is then skipped, so an incomplete target set
  never reports every file as an orphan. The `failures` count still blocks the
  run.
- **The guard covers every success exit, including the no-template early
  exit.** Today the script exits 0 at "no .j2 templates found — nothing to
  verify." (`aitask_skill_verify.sh:40-43`) before the loop. A checkout with no
  templates and populated prerender dirs therefore passes, and
  `aitask_release_verify.sh` writes a manifest of stale files (reproduced in
  review). So the candidate listing and the zero-closure guard live in one
  function, `_headless_dirs_guard <closures_walked>`, defined, together with the
  `source lib/headless_prerenders.sh`, **above** the early exit. It prints its
  failures and returns the number of failures it found. It is called twice:
  - on the no-template path, before the early exit, with `closures_walked=0`.
    If it reports any failure, the script prints the failure count and exits 1
    instead of 0. With empty dirs the "nothing to verify" exit 0 is unchanged;
  - after the template loop, as below.
  It needs only git and the sourced lib, not `$PYTHON` or `default.yaml`, so it
  can run before either is resolved. Audited exits: the script has exactly two
  success exits, the no-template `exit 0` and the final `OK` line after the
  failure tally. Both are now preceded by the guard. Every other exit is a
  failure (`exit 1`).
- After the template loop, **always** list the candidates:
  `git --literal-pathspecs ls-files -co --exclude-standard -- <dirs>`. This is
  tracked plus untracked-not-ignored, the same input set
  `hr_build_release_checkout` treats as release input, so a stale file
  `aitask_skill_rerender.sh` left behind is caught before anyone commits it. If
  git fails, print `VERIFY_FAIL: orphan check could not list …` and count a
  failure (fail closed). Then:
  - **Zero closures, populated dirs**: if `closures_walked == 0` and there is at
    least one candidate, print `PRERENDER_FAIL: headless prerender dirs hold <N>
    file(s) but no headless closure was discovered (no profile with headless:
    true, or no prerender_for_headless template) — the release would ship them
    unverified` and count a failure. This catches a release whose
    `seed/profiles/remote.yaml` lost `headless: true`: freshness and orphan
    checks would both silently not run, while `aitask_headless_manifest.sh`
    still ships the dirs' tracked files. With zero closures and zero
    candidates, nothing ships, so the check passes.
  - **Normal case** (`closures_walked > 0`, `orphan_check_ok=1`): each candidate
    not in the target set → `PRERENDER_ORPHAN: <path>: in a headless prerender
    dir but rendered by no headless closure — delete it (aitask_skill_rerender.sh
    never deletes stale closure files)`, with `failures++`. Membership is
    exact-line matching via a sorted `comm -13` over `LC_ALL=C sort -u` lists.
- Update the header comment (exit codes and the check list) and the block comment
  that claims walk-verify "transitively covers every committed file". That claim
  is the gap: walk-verify covers the closure, and this check covers everything
  else in those dirs.

### 4. Tests

- `tests/test_headless_prerender_delivery.sh` RV1 (isolated scratch release
  clone, no shared-index writes). Mirror the existing "missing closure file"
  case:
  - **RV1 orphan (tracked)**: clone `RC_DIR`, add
    `.claude/skills/task-workflow-remote-/zz-orphan-probe.md`, commit, and run
    `aitask_release_verify.sh --manifest …`. Expect rc 1, output containing
    `PRERENDER_ORPHAN: .claude/skills/task-workflow-remote-/zz-orphan-probe.md`,
    and no manifest written.
  - **RV1 orphan (untracked)**: a fresh clone, with the same file written but not
    committed, run without `--manifest`. Expect rc 1 and the same
    `PRERENDER_ORPHAN:` line.
  - **RV1 zero closures**: clone, remove the `headless: true` line from
    `seed/profiles/remote.yaml`, commit, and run `aitask_release_verify.sh
    --manifest …`. Expect rc 1, output containing `no headless closure was
    discovered`, and **no manifest written**. Pre-fix control: against the
    current code this same case exits 0 and writes a manifest (the gap). Run it
    once before implementing and record the result.
  - **RV1 no templates**: clone, `git rm` every `.claude/skills/*/SKILL.md.j2`
    (prerender dirs left populated), commit, and run `aitask_release_verify.sh
    --manifest …`. Expect rc 1, `no headless closure was discovered`, and **no
    manifest written**. Pre-fix control: against the current code this case
    exits 0 and writes a manifest of the stale files. Record that result before
    implementing.
  - **RV1 missing entry point**: clone, `git rm
    .claude/skills/aitask-pickrem-remote-/SKILL.md`, commit, run. Expect rc 1
    with `PRERENDER_FAIL: .claude/skills/aitask-pickrem-remote-/SKILL.md:
    missing committed`. Also expect **`assert_not_contains`
    `PRERENDER_ORPHAN: .claude/skills/aitask-pickrem-remote-/materialize-active.md`**
    (and no `PRERENDER_ORPHAN:` at all): the valid single-owner companion must
    never be reported. A mutant that moves `walk-targets` after the guard must
    fail this assertion. Check that once during implementation.
  - The existing "a clean clone passes" case is the positive control. It passes
    only once step 1 deleted the real orphans.
- `tests/test_skill_verify.sh` Test 8 (scratch prerender skill with a missing
  committed entry): add `assert_not_contains "PRERENDER_ORPHAN"`.
- `tests/test_skill_verify.sh`: a read-only test of the new mode against the
  real repo. `walk-targets .claude/skills/aitask-pickrem/SKILL.md.j2
  aitasks/metadata/profiles/remote.yaml claude <repo>` exits 0. Its output
  contains `.claude/skills/aitask-pickrem-remote-/SKILL.md` and
  `.claude/skills/task-workflow-remote-/SKILL.md`, and no line starts with `/`.
  A bad agent exits 2. Test 1 (baseline verify passes) remains the
  whole-repo positive control.
- Whitelist touchpoints: `skill_template.py` is invoked via `$PYTHON`, and verify
  is already whitelisted, so no new helper script and no whitelist edit.

### 5. Docs

`aidocs/framework/skill_authoring_conventions.md` "Verifying `.j2` templates
before commit": add one paragraph. Any file in a headless prerender dir that no
headless closure renders (tracked or untracked) fails as `PRERENDER_ORPHAN`.
When a closure shrinks, delete the file, because rerender never deletes. Populated
prerender dirs with no discovered headless closure fail too. Also correct the
"no .j2 templates … exits 0" sentence: it now exits 0 only when the prerender
dirs are empty. Update the matching exit-code line in the script header. Add no
website change: this is contributor tooling with no user-facing surface.

### Pre-fix control (during implementation)

Before step 1's deletion, with steps 2–3 in place, run
`aitask_skill_verify.sh` on the working repo. It must fail with exactly three
`PRERENDER_ORPHAN:` lines naming the three files. After the deletion it must
pass. Record both outputs in the Final Implementation Notes.

## Verification

```bash
bash tests/test_skill_verify.sh
bash tests/test_headless_prerender_delivery.sh
./.aitask-scripts/aitask_skill_verify.sh          # OK after deletion
shellcheck .aitask-scripts/aitask_skill_verify.sh
bash tests/test_skill_render_aitask_pickweb.sh    # other walk-verify consumer, regression
```

Commit only the named paths: the shared worktree carries other sessions'
uncommitted edits, so never commit with `-a` or a bare index. Step 9
(Post-Implementation) handles archival. This is current-branch mode, so there is
no merge.

## Risk

### Code-health risk: low
- Target collection placed after the missing-entry guard would report a valid single-owner closure file as an orphan, telling the maintainer to delete it (raised in plan review) · severity: medium · → mitigation: addressed in the plan (collection before the guard + the RV1 missing-entry negative assertion + mutant check)
- The new check can fail verify (and a release) on a file someone intentionally keeps in a prerender dir that no closure renders. None exists today: the measured set is exactly the three orphans. A future legitimate case would surface loudly rather than ship silently, which is the intended direction · severity: low · → mitigation: none (by design; fail-closed on an incomplete target set prevents false all-orphan reports)
- Including untracked files means another session's uncommitted stale render in the shared worktree fails verify for everyone. That file is a genuine orphan, so the report is correct · severity: low · → mitigation: none

### Goal-achievement risk: low
- A release with no discovered headless closure (`headless: true` dropped from the seed profile) would skip every prerender check while the manifest still ships the dirs (raised in plan review) · severity: high before revision · → mitigation: addressed in the plan (explicit zero-closure PRERENDER_FAIL + the RV1 zero-closure case with a pre-fix control)
- The same bypass via the no-template early `exit 0`, which runs before the loop (raised in the second review round) · severity: medium before revision · → mitigation: addressed in the plan (`_headless_dirs_guard` runs on that path too + the RV1 no-templates case with a pre-fix control)
- Consumer projects keep their already-installed copies, because install is additive. These files are unreferenced and harmless, and this matches t2388's precedent. This is a stated limit, not a gap in the task's goal · severity: low · → mitigation: none

## Implementation progress

- [x] 1. Orphans deleted (plain `rm`; committed by pathspec in Step 8 so the shared index is never touched).
- [x] 2. `skill_template.py walk-targets` added.
- [x] 3. `aitask_skill_verify.sh` guard (`_headless_dirs_guard`) on both success exits; targets collected before the missing-entry `continue`.
- [x] 4. Tests: RV1 orphan/missing-entry (one clone), RV1 no-headless, RV1 no-templates; test_skill_verify Test 8 negative + Test 9 walk-targets.
- [x] 5. Docs: `aidocs/framework/skill_authoring_conventions.md`.

### Deviation

- **Candidates are filtered to paths that exist on disk.** `git ls-files -c` keeps
  listing an index entry whose file was deleted from the worktree (a pending
  `git rm`), so the first post-deletion run still flagged the three deleted
  files. The guard now judges the tree on disk, as walk-verify does. A clean
  release checkout has no such entries, so the release gate is unaffected.

### Controls recorded

- Pre-fix (old code, isolated release clones): dropping `headless: true` from
  `seed/profiles/remote.yaml` → `aitask_release_verify.sh` rc=0 and a 136-file
  manifest. Removing every `SKILL.md.j2` → rc=0 ("nothing to verify") and a
  136-file manifest that still listed the 3 orphans.
- Pre-deletion (new code, real repo): verify rc=1 with exactly three
  `PRERENDER_ORPHAN:` lines naming the three `related-task-discovery.md` copies.
  Post-deletion: `aitask_skill_verify.sh: OK`, rc=0.
- Mutant (isolated clone, walk-targets moved after the missing-entry guard,
  pickrem claude `SKILL.md` removed): reports
  `PRERENDER_ORPHAN: .claude/skills/aitask-pickrem-remote-/materialize-active.md`.
  The RV1 `assert_not_contains` would therefore catch that regression.

## Post-Review Changes

### Change Request 1 (2026-12-06 18:10)
- **Requested by user:** four review concerns: (1) git C-quotes names with `"`/`\` even under `core.quotepath=off`, so the existence filter dropped a real orphan; (2) the `comm`/`sort` comparison ran in a process substitution whose exit statuses never reached the guard; (3) the combined RV1 fixture let the exit/no-manifest assertions pass even if a tracked orphan alone did not block; (4) walk-verify and walk-targets duplicated their setup.
- **Changes made:**
  - (1) the guard reads `git ls-files -z` raw (NUL-delimited) from a file and tests existence on the exact name. Pre-fix control on the old guard: a committed `zz-orphan"q\b".md` passed release verify (rc 0) and was written into the manifest.
  - (2) no external command takes part in the comparison any more: the dir list and the git listing are written to files with their exit statuses checked (an empty dir list fails closed, since `git ls-files --` would list the whole repository), and membership is a bash associative-array lookup. A failing redirect aborts under `set -e`. `[[ … ]] && …` loop tails became `if` so errexit cannot fire on them.
  - (3) RV1 split: the missing-entry + companion assertions moved into the existing `rv_gap` fixture (plus "no PRERENDER_ORPHAN at all"); `rv_orph` holds only two committed orphans (a plain and a C-quotable name) in an otherwise healthy clone, asserting rc 1, both raw names, no manifest; `rv_untr` holds only an untracked leftover.
  - (4) `_readonly_walk_plan(mode, argv)` holds the shared validation, profile/provenance loading and in-memory `walk_closure`; both commands keep their own output and exit codes (usage 2, walk error 1).
- **Files affected:** `.aitask-scripts/aitask_skill_verify.sh`, `.aitask-scripts/lib/skill_template.py`, `tests/test_headless_prerender_delivery.sh`

### Change Request 2 (2026-12-06 19:05)
- **Requested by user:** template discovery still read a `find … 2>/dev/null | sort` process substitution, so an unreadable skill dir silently dropped its template, shrinking the closure set and producing false PRERENDER_ORPHAN deletion advice for that closure's valid files.
- **Changes made:** every discovery input of the closure set records its failure in `DISCOVERY_ERRORS`: the template scan (find → file, exit status and stderr checked; sort status checked), each template's readability (an unreadable `.j2` yields no `prerender_for_headless` marker), the profiles dir's readability (an unreadable dir makes the glob match nothing) and each profile's readability. Any entry is reported as `VERIFY_FAIL: discovery incomplete — …`, counted as a failure, and sets `targets_complete=0`; on the no-template path a failed scan exits 1 instead of the all-clear. In the guard, the incomplete-set check now precedes the zero-closure verdict, so a failed discovery yields neither orphan advice nor a "no closure" claim. A missing `.claude/skills/` stays "no template". Two new RV1 cases (non-root): `rv_disc` (only the pickrem skill dir unreadable — the reported scenario) → rc 1, failed template scan named, no PRERENDER_ORPHAN, no manifest; `rv_disc2` (pickrem dir + pickweb template unreadable) → rc 1, unreadable template named, no no-closure verdict, no orphan advice, no manifest. Pre-fix controls on fresh clones of the pre-round-3 release checkout: pickrem-only → rc 1 with six false PRERENDER_ORPHAN lines (pickrem's SKILL.md + materialize-active.md × claude/codex/opencode); both unreadable → rc 1 with the false `no headless closure was discovered` verdict (132 files). Doc page gained one sentence on this.
- **Files affected:** `.aitask-scripts/aitask_skill_verify.sh`, `tests/test_headless_prerender_delivery.sh`, `aidocs/framework/skill_authoring_conventions.md`
- **Concern resolutions:** doc page — fixed (`aidocs/framework/skill_authoring_conventions.md`, discovery-failure sentence added in the verifier section).

## Final Implementation Notes
- **Actual work done:** Deleted the three orphaned `related-task-discovery.md` remote prerenders (claude / codex / opencode). Added the read-only `skill_template.py walk-targets` mode, which shares `_readonly_walk_plan` with `walk-verify`. `aitask_skill_verify.sh` now has a headless-dirs guard that runs before both success exits. It reports `PRERENDER_ORPHAN` for any file on disk in the `ait_headless_prerender_dirs` that no headless closure renders, whether tracked or untracked-not-ignored. It reports `PRERENDER_FAIL` when the dirs are populated but no headless closure was discovered, including on the no-template early exit. Any incomplete input (a failed discovery step, a failed `walk-targets` call, a failed dir or git listing) is reported as a `VERIFY_FAIL` and withholds both verdicts. Closure targets are collected before the missing-committed-entry guard. `aitask_release_verify.sh` runs the verifier unchanged, so all of this also blocks a release.
- **Deviations from plan:** (1) Candidates are limited to paths that exist on disk, so a pending `git rm` does not count as an orphan. (2) After review, the comparison changed from `comm`/`sort` over process substitutions to NUL-delimited `ls-files -z` names and a bash associative-array lookup. The `comm`/`sort` version lost exit statuses and mismatched names that git C-quotes. (3) After review, template and profile discovery are checked step by step. (4) RV1 is split into single-cause fixtures: rv_gap (missing entry point + companion), rv_orph (committed orphans only), rv_untr (untracked only), and rv_disc / rv_disc2 (unreadable discovery inputs).
- **Issues encountered:** `git ls-files -c` still lists index entries for files already deleted from the worktree, which the on-disk filter handles. Git C-quotes names containing `"` or `\` even with `core.quotepath=off`; the pre-fix control showed such an orphan passing release verify and landing in the manifest. A silent `find 2>/dev/null` discovery led to six false orphan advisories (pre-fix control) or a false no-closure verdict. A reused clone had already been provisioned by an earlier run and was refused by release verify, so each control needs a fresh clone.
- **Key decisions:** The check fails closed on every incomplete input. Detection is a separate `walk-targets` mode, so `walk-verify`'s silent-on-success contract is unchanged. Untracked leftovers are included because they are the release fixture's input set. There is no retired-manifest entry for the deleted files: install is additive, and this follows t2388's precedent. The `chmod 000` discovery cases skip only under root.
- **Documentation review:** `aidocs/framework/skill_authoring_conventions.md`: level=findings:1, prose=ok, reader=not-run(untagged), claims=ok (re-reviewed after each review round). Unresolved: "the page sets no `depth` field" → left as is, because aidocs contributor pages carry no depth frontmatter and the reader-level model governs the website pages.
- **Upstream defects identified:** None
