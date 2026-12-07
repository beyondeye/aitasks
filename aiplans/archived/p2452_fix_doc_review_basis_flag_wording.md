---
Task: t2452_fix_doc_review_basis_flag_wording.md
Base branch: main
Output branch: main
---

# t2452 — Write `--basis` as an optional, repeatable flag in doc-review.md

## Context

`.claude/skills/task-workflow/doc-review.md` (`## Review round`) shows the basis
argument as `--basis <sha>:<file>...`, which reads as one flag taking several
values. `aitask_doc_review.sh stamp` / `stamp-claims` take exactly one value per
`--basis`. Any further values are read as page paths, and the helper refuses with
`doc_review: <verb> takes exactly one path`
(`.aitask-scripts/lib/doc_review_record.py:1013`). An agent following the prose
literally hit this in thinking_app#t629.

The value is not `digest`'s output verbatim either. `digest` prints
`SHA:<sha>|<percent-encoded path>` (`doc_review_record.py:657`), while
`parse_basis` (`:463`) splits `<sha>:<path>` on the first colon and refuses a
malformed SHA with `invalid_basis`. The prose must say how to build the value.

`--basis` is also **optional**: `p.add_argument("--basis", action="append",
default=[])` for both verbs (`doc_review_record.py:975,982`). The tests already
stamp without it (`tests/test_doc_review_record.sh:412-432`), and step 3 records a
claim that rests on no implementation file (a design statement) "with its source
in place of a basis". The helper header (`.aitask-scripts/aitask_doc_review.sh:20,23`)
documents exactly that form, `[--basis <sha>:<path>]...`. So the prose should
show the option as zero-or-more and say when to leave it out.

Tracked files containing the wrong form: the source `doc-review.md`, the
canonical procedure golden `tests/golden/procs/task-workflow/doc-review-default.md`
(Test 1b, profile-invariant), and a needle in
`tests/test_doc_review_step8_contract.sh:179`. The rendered variants
(`.claude/skills/task-workflow-*-/`, `.agents/skills/task-workflow-*-codex-/`,
`.opencode/skills/task-workflow-*-/`) are gitignored renders of the same source,
so re-rendering refreshes them and no per-agent port task is needed.

## Steps

0. **Same file, step 3's `digest` bullet (~line 190).** After the `digest`
   command, add: "Give `digest` each implementation file as a path relative to
   the repository root, with no leading `/` and no `..`: step 6's `--basis`
   reuses that same path and refuses any other form (`invalid_basis`), even
   though `digest` itself accepts an absolute path."
   (Verified: `cmd_digest` at `doc_review_record.py:653` runs `file_state(path)`
   with no `safe_path` check, while `parse_basis` passes the path through
   `safe_path` (`:105`), which rejects a leading `/`, `..` segments and control
   characters.)

1. **`.claude/skills/task-workflow/doc-review.md`, step 3 (`stamp-claims`
   block, ~line 209)** — becomes:
   ```
        ./.aitask-scripts/aitask_doc_review.sh stamp-claims <task_id> \
            --claims <ok|findings:N> [--basis <sha>:<file>]... \
            [--claim-findings-file <file>] -- <page>
   ```
   Keep the first and last lines byte-identical: the existing mutants at test
   lines 433 and 445 key on them. After the block's existing paragraph, add
   "`--basis` takes the same zero-or-more form as in step 6."

2. **Same file, step 6 (`stamp` block, ~line 258)** — becomes:
   ```
      ./.aitask-scripts/aitask_doc_review.sh stamp <task_id> --review-key <k> \
          --snapshot <evidence sha> --level <…> --prose <…> --reader <…> \
          --claims <ok|findings:N> [--basis <sha>:<file>]... \
          [--unresolved-file <file>] [--claim-findings-file <file>] -- <page>
   ```
   Next to the `--unresolved-file` sentence, add this prose. It deliberately
   avoids writing the unbracketed flag literal, so the guard below stays
   unambiguous:
   "`--basis` is optional and repeatable, one flag per value: pass one for each
   implementation file a checked claim rests on. Its value is the hash from that
   file's `SHA:<sha>|<file>` line in step 3's `digest` output and the file's
   original path, joined with a colon (`<sha>:<file>`). Never pass the `SHA:`
   line itself, which is refused as `invalid_basis`, and take the path as you
   gave it to `digest`, not the line's percent-encoded field. Leave it out when no claim rests on an
   implementation file: the page has no claims of this task to check, or its
   claims are design statements recorded with their source (step 3). Values
   listed after a single `--basis` are read as page paths, and the stamp is
   refused (`takes exactly one path`)."

3. **`tests/test_doc_review_step8_contract.sh`**
   - Update the `P_claims_pending_without_key` needle (line 179) to the new
     block text:
     `'aitask_doc_review.sh stamp-claims <task_id> \ --claims <ok|findings:N> [--basis <sha>:<file>]... \ [--claim-findings-file <file>] -- <page>'`.
   - Add a check, `P_basis_optional_repeatable`, to `check_proc`. For each of
     the two blocks (`block_with "$round" 'aitask_doc_review.sh stamp <task_id>'`
     and `block_with "$round" 'aitask_doc_review.sh stamp-claims <task_id>'`):
     the block contains `[--basis <sha>:<file>]...`, and once every
     `[--basis <sha>:<file>]` is removed, no `--basis` is left. That second
     condition rejects both the old one-flag form and a mandatory-first form
     such as `--basis X [--basis X]...`. In `$round`, also require
     `one flag per value`, `joined with a colon`, `Never pass the \`SHA:\` line
     itself`, `Leave it out when no claim rests on an implementation file` and
     `as a path relative to the repository root`.
   - Add mutant controls after the existing procedure mutants. Each
     `expect_one … P_basis_optional_repeatable fail`:
     (a) `sed` the `stamp` block back to the old `--basis <sha>:<file>...` form;
     (b) `sed` the `stamp-claims` block to the mandatory form
         `--basis <sha>:<file> [--basis <sha>:<file>]...`;
     (c) drop the brackets only (`--basis <sha>:<file>...`), in either block;
     (d) delete the "Leave it out …" sentence;
     (e) replace "joined with a colon" with "copied from the `digest` line", so
         the prose tells reviewers to pass digest's output through;
     (f) delete the step-3 "relative to the repository root" sentence.
   - Add a header comment for t2452 next to the existing P_* description.

4. **Re-render and regenerate.** Regenerate the canonical golden
   `tests/golden/procs/task-workflow/doc-review-default.md`. Use the render
   Test 1b performs: `skill_template.py <doc-review.md> default.yaml claude`,
   the `$RENDER` invocation at `tests/test_skill_render_task_workflow.sh:262`.
   Review the diff: it should contain only the step-3 digest sentence, the two
   block changes and their two sentences. Then re-render the gitignored variants with
   `./.aitask-scripts/aitask_skill_render.sh task-workflow --profile <p>
   --agent <a>` for claude/codex/opencode × default/fast/remote.

## Verification

- `bash tests/test_doc_review_step8_contract.sh`: every check passes, and every
  new mutant fails `P_basis_optional_repeatable`.
- `bash tests/test_skill_render_task_workflow.sh`: **Test 1b** passes. It holds
  `doc-review.md` against its canonical `-default` golden and checks it is
  profile-invariant across default/fast/remote.
- `./.aitask-scripts/aitask_skill_verify.sh`.
- Check for stale wording, scoped to the procedure documents and their golden
  only. Tests are excluded: the contract test's mutants carry the old spelling
  on purpose.
  ```bash
  grep -n -e '--basis <sha>:<file>\.\.\.' -e '--basis <sha>:<file> \[--basis' \
    .claude/skills/task-workflow/doc-review.md \
    .claude/skills/task-workflow-*-/doc-review.md \
    .agents/skills/task-workflow-*-codex-/doc-review.md \
    .opencode/skills/task-workflow-*-/doc-review.md \
    tests/golden/procs/task-workflow/doc-review-default.md
  ```
  This must print nothing.
- Regression guard: `bash tests/test_doc_review_record.sh` (helper untouched;
  it exercises zero and one `--basis`).

## Step 9 (Post-Implementation)

Commit the code (`bug: … (t2452)`) on main (current-branch mode), then archive
per the workflow.

## Risk

### Code-health risk: low
None identified. The change is prose in one procedure file, its golden, and one
static contract test, and the helper is untouched.

### Goal-achievement risk: low
None identified. The new form is exactly the helper header's
`[--basis <sha>:<path>]...`, which matches the parser (`append`, default `[]`)
and the repeated-flag form the original agent confirmed works.

## Final Implementation Notes
- **Actual work done:** Implemented the plan as approved. `.claude/skills/task-workflow/doc-review.md` gained (a) a step-3 sentence requiring repo-relative paths for `digest` (step 6 reuses them as `--basis`), (b) `[--basis <sha>:<file>]...` in both the `stamp-claims` (step 3) and `stamp` (step 6) blocks, (c) a step-3 pointer "`--basis` takes the same zero-or-more form as in step 6", and (d) a step-6 paragraph covering: one flag per value; the value is digest's hash plus the original path joined with a colon (never the `SHA:` line, never the percent-encoded field); omit it when no claim rests on an implementation file; extra values after one flag are read as page paths and refused. `tests/test_doc_review_step8_contract.sh`: the `P_claims_pending_without_key` needle was updated; a new `basis_ok` helper and `P_basis_optional_repeatable` check were added (each block must hold the bracketed form, no bare `--basis` may remain once the bracketed ones are removed, and the five prose needles must be present); six mutants were added (both blocks back to the old form, the stamp block alone back, stamp-claims made mandatory-first, the omit sentence dropped, the value copied from the digest line, and the repo-relative requirement removed). The golden `tests/golden/procs/task-workflow/doc-review-default.md` was regenerated; its diff is exactly the source change.
- **Deviations from plan:** The plan said to re-render through `aitask_skill_render.sh task-workflow`, which fails: task-workflow has no `SKILL.md.j2`, and its procedures are rendered through an entry skill's closure. They were re-rendered via `aitask-pick` for claude/codex/opencode × default/fast/remote instead. The `fast` and `remote` variants picked up the change. The `default` variants (`.claude/skills/task-workflow-default-/doc-review.md`, plus the codex/opencode equivalents) still carry the old wording, but they are orphans: `default` has no `doc_review` key, so its closure no longer includes `doc-review.md`, and nothing in those trees references the file. They are gitignored leftovers dated before t2388 and were left untouched.
- **Issues encountered:** In the Step 8 documentation round, the `status --mark-presented` step was skipped before the first approval prompt, so the commit check returned `SCOPE:never_presented` and refused. Nothing was committed. The round was finished (`PRESENTED:stored`, empty set) and the approval prompt was issued again, as the procedure requires.
- **Key decisions:** The bracketed `[--basis <sha>:<file>]...` mirrors the helper header `[--basis <sha>:<path>]...` and the parser (`action="append", default=[]`). The plan review confirmed three facts against the code: zero `--basis` is accepted; `digest` prints `SHA:<sha>|<encoded path>`, which `parse_basis` refuses verbatim; and `digest` accepts absolute paths that `safe_path` rejects.
- **Documentation review:** No documentation changed. The task's own files are outside the guide's doc roots (`website/content/docs/`, `aidocs/`). The one changed doc page, `website/content/docs/development/_index.md` (UNKNOWN, another session's edit), was excluded by the user. Set empty, `OPEN_FINDINGS:0`.
- **Upstream defects identified:** None
