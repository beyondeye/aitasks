---
Task: t2569_use_copy_framework_tree_in_web_merge_cleanup_test.md
Base branch: main
Output branch: main
---

# Plan: use copy_framework_tree in test_web_merge_cleanup.sh (t2569)

## Context

`tests/test_framework_copy.sh` (section 3) forbids a recursive `cp` from
`$PROJECT_DIR/.aitask-scripts` in any tracked `tests/*.sh`. Those copies pull
in ~12 MB of gitignored `__pycache__`, which has filled the per-user /tmp quota
before. Commit 0bbc37f44 (t2535) added two such copies to
`tests/test_web_merge_cleanup.sh`, so the guard fails today. Baseline confirmed
this session: `Results: 39 passed, 1 failed`, and the failure names only
lines 100 and 666.

The fix is to use the sanctioned helper `copy_framework_tree`
(`tests/lib/framework_copy.sh`). It copies the contents of `<src>` into
`<dst>`, creating `<dst>` if needed, and excludes `__pycache__/` and `*.pyc`.

## Semantics check

Both destinations are fresh clones of a synthetic `origin.git` that never
contains `.aitask-scripts/`. The test only creates `$X/.aitask-scripts` and
copies `aitask_web_merge.sh` into it just before. So `$X/.aitask-scripts/lib`
does not exist yet. `cp -r src/lib $X/.aitask-scripts/` and
`copy_framework_tree src/lib $X/.aitask-scripts/lib` therefore produce the same
tree, minus the bytecode caches.

## Steps (file: `tests/test_web_merge_cleanup.sh`)

1. Source the helper next to the existing sourced helpers (after the
   `tests/lib/asserts.sh` line, ~line 32):
   ```bash
   . "$PROJECT_DIR/tests/lib/framework_copy.sh"
   ```
2. Line 100 (inside `setup`):
   `cp -r "$PROJECT_DIR/.aitask-scripts/lib" "$L/.aitask-scripts/"` →
   `copy_framework_tree "$PROJECT_DIR/.aitask-scripts/lib" "$L/.aitask-scripts/lib"`
3. Line 666 (legacy-mode block):
   `cp -r "$PROJECT_DIR/.aitask-scripts/lib" "$ROOT/legacy/.aitask-scripts/"` →
   `copy_framework_tree "$PROJECT_DIR/.aitask-scripts/lib" "$ROOT/legacy/.aitask-scripts/lib"`

Both call sites keep their current error behaviour. The file runs under
`set -e` (line 23). `setup` is always called as a plain command, never inside
`if` or `||`, and line 666 runs at top level. So a failed copy ends the test
right away, at either site. Today that happens through `cp -r`'s non-zero exit.
After the edit it happens through `copy_framework_tree`'s non-zero return, which
its final `[[ … ]]` check over both `tar` exit codes produces.

## Verification

- `bash tests/test_framework_copy.sh` → `Results: 40 passed, 0 failed`.
- `bash tests/test_web_merge_cleanup.sh` → all pass (same count as before the edit).
- Run `shellcheck -x tests/test_web_merge_cleanup.sh` from the repository root.
  Use `-x`: without it, every `.`-sourced helper prints an SC1091 "not
  following" note, so the new source line would add one that has nothing to do
  with the change. Baseline before the edit, measured with `-x`: 2 × SC2336
  (`cp -r`, lines 100 and 666) and 1 × SC2012 (line 316). Expected after the
  edit: only the existing SC2012 note, now on line 317. I already checked the
  proposed edit in memory by piping it through `shellcheck -x -`.

## Step 9 (Post-Implementation)

Current-branch mode on `main`: commit only `tests/test_web_merge_cleanup.sh`
with a path-scoped commit (`bug: ... (t2569)`). Then archive through the
standard Step 9 flow.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.

## Final Implementation Notes
- **Actual work done:** Implemented exactly as planned in `tests/test_web_merge_cleanup.sh`. Added `. "$PROJECT_DIR/tests/lib/framework_copy.sh"` after the `asserts.sh` source line. Replaced both `cp -r "$PROJECT_DIR/.aitask-scripts/lib" <dst>/.aitask-scripts/` calls, one in `setup` and one in the legacy-mode block, with `copy_framework_tree "$PROJECT_DIR/.aitask-scripts/lib" <dst>/.aitask-scripts/lib`.
- **Deviations from plan:** None.
- **Issues encountered:** None in the code. The two plan-review rounds caught two errors in the plan text, both fixed before approval. First, bare `shellcheck` adds an SC1091 note for the new source line, so verification uses `shellcheck -x`. Second, the file does run under `set -e` (line 23), so failure behaviour is preserved by errexit rather than by later assertions.
- **Key decisions:** The destination is spelled out as `.../.aitask-scripts/lib`, not the parent directory, because `copy_framework_tree` copies the contents of `<src>` into `<dst>`. Both destinations are fresh (the synthetic `origin.git` never contains `.aitask-scripts/`), so the resulting tree is identical apart from the excluded bytecode caches.
- **Verification results:** `tests/test_framework_copy.sh` 40 passed, 0 failed (was 39/1). `tests/test_web_merge_cleanup.sh` passed 151/151. `shellcheck -x tests/test_web_merge_cleanup.sh` shows only the existing SC2012 note at line 317, and both SC2336 warnings are gone.
- **Documentation review:** No documentation changed.
- **Upstream defects identified:** None
