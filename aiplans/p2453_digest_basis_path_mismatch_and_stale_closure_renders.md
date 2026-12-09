---
Task: t2453_digest_basis_path_mismatch_and_stale_closure_renders.md
Base branch: main
Output branch: main
---

# t2453 — `digest` uses the same path check as `--basis`

## Context

`doc_review_record.py cmd_digest` (`:653`) hashes any path. `parse_basis`
(`:463`) runs every `--basis <sha>:<path>` through `safe_path` (`:105`) and
refuses absolute paths and `..` segments as `invalid_basis`. So `digest` hands
out hashes that `stamp` / `stamp-claims` then reject. t2452 only worked around
this in the doc-review.md prose.

**Scope.** As the user decided at plan review, t2453 covers only the digest
bug. Cleaning up stale closure renders (the second defect in the task) moves to
a separate medium-effort follow-up task, created in Step 7 (spec below).
Automatic pruning during normal renders is left for a separate decision.

## Implementation

1. `.aitask-scripts/lib/doc_review_record.py` `cmd_digest` uses `safe_path`,
   the same check `parse_basis` uses:
   ```python
   def cmd_digest(args):
       for path in args.paths:
           norm = safe_path(path)
           if norm is None:
               out(f"DIGEST_FAILED:invalid_path|{enc(path)}")
               continue
           state, sha = file_state(norm)
           if state == "file":
               out(f"SHA:{sha}|{enc(path)}")
           else:
               out(f"DIGEST_FAILED:{state}|{enc(path)}")
       return 0
   ```
   Per-file output, in input order, is kept as it is today: one line per path,
   echoing the path **as given**. The verb still exits 0 whatever any path's
   outcome. It hashes `norm`, the same file `parse_basis` re-hashes at the stamp.

2. Documentation to match:
   - `.aitask-scripts/aitask_doc_review.sh` usage header: next to
     `digest -- <file>...`, note that each `<file>` must be repo-relative (the
     same check as `--basis`), and that `DIGEST_FAILED:invalid_path|<file>` is
     printed otherwise.
   - `aidocs/framework/doc_review_record.md`, "The basis of a claim" bullet
     (~line 149): add that `digest` applies `--basis`'s path check, so a path it
     hashes is one the stamp accepts (`DIGEST_FAILED:invalid_path` otherwise).
   - `.claude/skills/task-workflow/doc-review.md` step 3 (lines 193–196): keep
     the line ending `Give \`digest\` each implementation file as`. Both
     `tests/test_doc_review_step8_contract.sh:179` and its mutant at `:482`
     anchor on it. Replace the rest of the sentence ("…step 6's `--basis` reuses
     that same path and refuses any other form (`invalid_basis`), even though
     `digest` itself accepts an absolute path.") with:
     "a path relative to the repository root, with no leading `/` and no `..` —
     the same path step 6's `--basis` takes; `digest` refuses any other form
     (`DIGEST_FAILED:invalid_path`)."
   - Regenerate `tests/golden/procs/task-workflow/doc-review-default.md` with
     the loop in `tests/test_skill_render_task_workflow.sh`. Review the diff: it
     must show only that sentence. Run
     `./.aitask-scripts/aitask_skill_verify.sh`.

3. Tests in `tests/test_doc_review_record.sh`, section 5 (claims), after the
   existing `digest` / `stamp-claims` cases:
   - **Mixed batch**: `digest -- src/impl.sh "$FX/src/impl.sh" ../x src/../src/impl.sh ./src/impl.sh`
     must print exactly five lines, in input order: `SHA:<B>|src/impl.sh`,
     `DIGEST_FAILED:invalid_path|<abs>`, `DIGEST_FAILED:invalid_path|../x`,
     `DIGEST_FAILED:invalid_path|src/../src/impl.sh` and `SHA:<B>|./src/impl.sh`.
     Check this with `assert_eq` on the whole output, and check that the exit
     status is 0. The absolute path to an existing file is the negative
     control: before the fix it printed `SHA:`.
   - **Round trip**: take the `<sha>` from the `./src/impl.sh` line. Pass it to
     a full `stamp` (fresh `begin` key and snapshot, `--claims ok`,
     `--basis "<sha>:./src/impl.sh"`) and expect `STAMPED:docs/a.md`. Then
     `status` must report `BASIS:docs/a.md|same|src/impl.sh` and the page
     `current`.
   - Keep the existing `DIGEST_FAILED:absent` and `unreadable` (symlink) cases.
     They now go through `norm`.

## Follow-up task (created in Step 7, before the code edits)

Create it with `aitask_create.sh --batch` (see `task-creation-batch.md`):
issue_type `bug`, priority medium, effort **medium**, anchor 2452, labels as
t2453. Name: `stale_closure_render_cleanup_command`. Description:

- **Problem**: the skill renderer (`aitask_skill_render.sh` →
  `skill_template.py walk-write`, and `aitask_skill_rerender.sh`) only writes,
  so a file that drops out of a profile's closure stays on disk. Known case:
  `doc-review.md` in `.claude/skills/task-workflow-default-/`,
  `.agents/skills/task-workflow-default-codex-/` and
  `.opencode/skills/task-workflow-default-/` has been stale since t2388 made
  `doc_review` opt-in. These copies still carry the pre-t2452 `--basis`
  wording, and re-rendering does not touch them.
- **Design constraint**: a variant dir (e.g. `task-workflow-default-`) is shared
  by every entry skill's closure (pick, explore, review, …), and those closures
  differ. A file is orphaned only when no entry template's closure for that
  profile + agent renders it. Pruning by one entry's closure would delete files
  another workflow needs.
- **Required shape**:
  - An explicit command that **previews** removals (dry-run is the default)
    and applies them only on request.
  - It checks every workflow (every `.claude/skills/*/SKILL.md.j2` closure) for
    the selected profile and agent, and **skips deletion entirely** if any part
    of that check fails.
  - It deletes only files established to be renderer-owned.
  - Committed headless prerenders (`lib/headless_prerenders.sh`, owned by
    `aitask_skill_verify.sh`'s `PRERENDER_ORPHAN` check) and symlinked
    directories are out of scope.
  - It accounts for concurrent refreshes (a render running while the command
    runs).
- **First acceptance case**: the three stale `doc-review.md` default copies are
  listed by the preview and removed by apply, and nothing else is.
- **Out of scope**: automatic pruning during normal renders. That is a separate
  decision.
- Reference: `skill_template.py walk-targets` (t2430) and the
  `_headless_dirs_guard` union logic in `aitask_skill_verify.sh`. The existing
  doc sentence "`aitask_skill_rerender.sh` overwrites without deleting" in
  `aidocs/framework/skill_authoring_conventions.md` must be updated when the
  command lands.

## Verification

- `bash tests/test_doc_review_record.sh`
- `bash tests/test_doc_review_step8_contract.sh`
- `bash tests/test_skill_render_task_workflow.sh`
- `./.aitask-scripts/aitask_skill_verify.sh`
- Manual: `./.aitask-scripts/aitask_doc_review.sh digest -- "$PWD/CLAUDE.md" CLAUDE.md`
  → `DIGEST_FAILED:invalid_path|…` then `SHA:…|CLAUDE.md`, exit 0.

## Post-implementation

- **Traceability of the split.** The t2453 task body still describes both
  defects. Before archiving, record the follow-up's ID (from the
  `aitask_create.sh` output in Step 7) in this plan's
  `## Final Implementation Notes`: "Stale-render cleanup (the task's second
  defect) moved to t\<new_id\> by the user's plan-review decision; not done here."
  That way the archived record shows where the outstanding work went.
- Step 9 of task-workflow: commit the code (`bug: … (t2453)`), commit the plan
  with `./ait git`, then archive.

## Risk

### Code-health risk: low
- A caller that passed absolute paths to `digest` now gets `DIGEST_FAILED:invalid_path` instead of a hash. · severity: low · → mitigation: none (intended: those hashes were refused at the stamp anyway, and the only caller, doc-review.md, already asks for repo-relative paths)

### Goal-achievement risk: low
None identified.

## Post-Review Changes

### Change Request 1 (2026-12-09 09:05)
- **Requested by user:** the mixed-batch expectation used the raw absolute fixture path, but `cmd_digest` prints it through `enc()`. With a `|` (or `%`, CR, LF) in `TMPDIR` the correct output carries `%7C`, so the assertion failed. Apply the same escaping to the expected path.
- **Changes made:** the test escapes the expected absolute path the way `enc()` does (`%` first, then CR, LF, `|`). Verified with `TMPDIR='…/p|q%r'`: 317/317 pass, and with the default TMPDIR: 317/317.
- **Files affected:** `tests/test_doc_review_record.sh`

## Final Implementation Notes
- **Actual work done:** `cmd_digest` now runs each path through `safe_path`, the check `parse_basis` applies to `--basis`. A refused path prints `DIGEST_FAILED:invalid_path|<path as given>`. Accepted paths are hashed by their normalized form, and the echoed field stays the path as given. Output is still one line per path in input order, and the exit status is still 0. Documentation now matches the code: the `aitask_doc_review.sh` usage header, the "The basis of a claim" bullet in `aidocs/framework/doc_review_record.md`, and the step-3 sentence in `.claude/skills/task-workflow/doc-review.md` (golden `doc-review-default.md` regenerated; the diff is that sentence only). New test section 5a in `tests/test_doc_review_record.sh` covers a mixed batch (exact output, exit 0) and a `digest` → full `stamp` round trip via `./src/impl.sh`, recorded as `src/impl.sh`.
- **Deviations from plan:** none in scope. At plan review the user narrowed the task to the `digest` bug. **Stale-render cleanup (the task's second defect: orphaned `doc-review.md` copies in the `default` variant trees) moved to t2478 by the user's plan-review decision; it is not done here.** t2478 specifies a preview-first, fail-closed cleanup command; automatic pruning during renders is left for a separate decision.
- **Issues encountered:** at review the user found that the mixed-batch expectation used the raw fixture path while the helper escapes it with `enc()` (Change Request 1, fixed). Pre-fix control: running the new section against the old `cmd_digest` failed only the mixed-batch assertion (it printed `SHA:` for the absolute path and `DIGEST_FAILED:absent` for `../x`). The round trip passes on both versions, so it is a characterization test.
- **Key decisions:** the echoed path stays as given rather than normalized, so callers keep matching output lines to inputs. The doc-review.md line ending in "Give `digest` each implementation file as" was kept verbatim, because `test_doc_review_step8_contract.sh` and its mutant anchor on it.
- **Documentation review:** `aidocs/framework/doc_review_record.md`: level=findings:1, prose=ok, reader=not-run(untagged), claims=ok (basis: `.aitask-scripts/lib/doc_review_record.py`). The one finding, no `depth` field, is left as is because aidocs pages carry no frontmatter and sit outside the site's reader-level model (pre-existing). No user-facing site page describes the `digest` verb.
- **Upstream defects identified:** None
