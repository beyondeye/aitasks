---
Task: t2535_fix_cd_guard_lint_live_tree_offenders.md
Base branch: main
Output branch: main
---

# t2535 — Fix cd-guard lint live-tree offenders

## Context

`bash tests/test_cd_guard_lint.sh` fails on the live tree with 90 passed and 2 failed. The current tree gives the same offender list as the task description:

1. **cd/pushd guard violations** (`tests/lib/cd_guard_scan.py --check`):
   - `tests/test_codex_entrypoints_tool_mapping.sh:304`: unconfined-andchain. The `(cd … && git ls-files … | while …; do …; done)` group continues past a `;`.
   - `tests/test_merge_lock_broker.sh:752, 760, 796, 847, 936, 996`: unconfined-andchain. Some are `&&` chains that keep going after a second `cd`. Others are subshell `&&` chains that run across newlines, or continue past `||` / a pipe.
   - `tests/test_web_merge_cleanup.sh:69`: an unguarded `cd "$SEED"`. Lines `:137` and `:315` are multi-line `( cd … && … )` subshells that continue after a newline.
2. **Missing `enter_scratch_cwd`** (`--needs-helper` / `--helper-order`): `test_codex_entrypoints_tool_mapping.sh`, `test_tmpdir_guard.sh` and `test_web_merge_cleanup.sh`.

All four files are clean in the working tree, so no concurrent session has edits pending on them. Fixes follow the accepted forms in the `cd_guard_scan.py` header: `cd "$X" || exit 1`, or a `(`/`$(` group with a pure `&&` chain. When a cd fails, each fix gives the same outcome the original code gave.

## Implementation

### A. `cd` guard fixes (pattern: guard the cd, keep the rest of the chain unchanged)

Pattern: `( cd "$X" && rest… )` becomes `( cd "$X" || exit 1; rest… )`. The `exit` only leaves the subshell. When the cd succeeds, nothing changes. When it fails, `rest…` is skipped as before and the output stays empty. One exception is noted at L936/L996 below: there the exit status changes.

**tests/test_web_merge_cleanup.sh**
- L69: `cd "$SEED"` → `cd "$SEED" || exit 1`
- L137 (`seed_data`): `cd "$SEED" && git fetch --quiet origin && git checkout --quiet aitask-data` becomes two lines:
  `cd "$SEED" || exit 1`
  `git fetch --quiet origin && git checkout --quiet aitask-data`
- L315: the same split. `cd "$SEED" || exit 1` goes on its own line, then `git checkout --quiet main && git checkout --quiet -b treeplan`.

**tests/test_merge_lock_broker.sh**
- L752: `cd .. && git clone -q o.git w && cd w || exit 1` becomes three lines: `cd .. || exit 1` / `git clone -q o.git w || exit 1` / `cd w || exit 1`. The clone gets its own guard. Without it, a failed clone would carry on into any `w` that already exists, configure it and switch its branches. The original chain exited on any of the three failures, and the split must do the same.
- L760 (`advance`): `( cd "$1/w" && git checkout … &&` (multi-line) → `( cd "$1/w" || exit 1; git checkout -q "$2" && … && git push -q origin "$2" ) >/dev/null 2>&1`
- L796: `( cd "$L" && git checkout -q release && … ) ` → `( cd "$L" || exit 1; git checkout -q release && … )`
- L847: `cd ../lw && git rebase side` → `cd ../lw || exit 1` then `git rebase side`
- L936 (`root_dirty`): `( cd "$1" && git status … | grep -c . || true )` → `( cd "$1" || exit 1; git status --porcelain -uno | grep -c . || true )`. If the cd fails, the output stays empty, as before, rather than becoming a misleading `0`.
- L996: `"$( cd "$RH3/aiwork/tclean" && git status … | grep -c . || true )"` → `"$( cd "$RH3/aiwork/tclean" || exit 1; git status … | grep -c . || true )"`. Same reasoning.
- **Exit-status change at L936/L996.** In these two groups, a failed cd used to fall through to the trailing `|| true` and return **0** with empty output. With the guard it returns **1**, still with empty output. Nothing reads that status: the only callers, `:965` (`assert_eq … "$(root_dirty "$RH1")"`) and `:998` (`assert_eq … "$h3_left" …`), compare the captured output, and the file runs `set -u` without `-e`. The guards stay. The old status 0 hid the failed cd.

**tests/test_codex_entrypoints_tool_mapping.sh**
- L304: `(cd "$PROJECT_DIR" && git ls-files -co … \` → `(cd "$PROJECT_DIR" || exit 1; git ls-files -co … \`. The rest of the pipeline and the `> "$LIST"` stay as they are.

### B. Add `enter_scratch_cwd` (pattern from `tests/test_add_model.sh:10-12`)

Insert right after `PROJECT_DIR` is derived and `asserts.sh` is sourced, and before any `mktemp` or cwd capture:

```bash
# Start from an empty read-only dir, never the invoking one (t1826).
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd
```

- `test_codex_entrypoints_tool_mapping.sh`: after the `framework_copy.sh` source (about L38). Every relative path in this file (the Python heredocs, the `bash -c 'source .aitask-scripts/…'` call and the `git ls-files` list) already runs inside `cd "$PROJECT_DIR"`, `cd "$FX"` or `cd "$STAGE"` groups, so moving the start cwd is safe.
- `test_tmpdir_guard.sh`: after the `proc_fixtures.sh` source (about L21). All paths are absolute (`$PROJECT_DIR/…`, `$WORK/…`). `tmpdir_guard.sh` allowlists `ait-test-cwd-*`, so the scratch dir is never reported as a leftover.
- `test_web_merge_cleanup.sh`: after the `terminal_compat.sh` source (about L34). Every relative write is inside `cd "$SEED"`, `cd "$L"` or `cd "$ROOT/legacy"`, or uses `git -C`.

The final placement must satisfy `cd_guard_scan.py --helper-order`.

## Verification

1. `python3 tests/lib/cd_guard_scan.py --check tests/*.sh`: no output, exit 0.
2. `python3 tests/lib/cd_guard_scan.py --helper-order tests/*.sh`: exit 0.
3. `bash tests/test_cd_guard_lint.sh`: all pass (92/92).
4. Run each touched test and compare with its pre-change result: `bash tests/test_web_merge_cleanup.sh`, `bash tests/test_merge_lock_broker.sh`, `bash tests/test_codex_entrypoints_tool_mapping.sh`, `bash tests/test_tmpdir_guard.sh`. Record the before/after pass counts. Any failure must be shown to come from something other than this change before going on.
5. `shellcheck` the four touched files, with no new warnings compared to HEAD.

## Step 9 (Post-Implementation)

Commit with `bug: Fix cd-guard lint live-tree offenders (t2535)`, then archive per the workflow's Step 9.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.

## Final Implementation Notes

- **Actual work done:** All planned cd-guard fixes (sections A/B) applied as written, including the separate `git clone -q o.git w || exit 1` guard at `test_merge_lock_broker.sh` (review concern 1). `enter_scratch_cwd` added to `test_codex_entrypoints_tool_mapping.sh`, `test_tmpdir_guard.sh` and `test_web_merge_cleanup.sh`, with a `# shellcheck source=lib/scratch_cwd.sh` directive in the two files that already use source directives.
- **Deviations from plan:** One extra edit. With `enter_scratch_cwd` in place, `test_codex_entrypoints_tool_mapping.sh` section B failed 3/43. Its generator, `aitask_audit_wrappers.sh render-wrapper`, finds its repo root with `git rev-parse --show-toplevel` on the cwd. So the test had silently depended on being started from inside the repo, which is exactly the hidden cwd dependency the helper is meant to remove. The fix runs the generator as `ait` does, `$(cd "$PROJECT_DIR" && …)`, an accepted subshell-andchain. After the fix the file passes 43/43.
- **Issues encountered:** none beyond the above.
- **Key decisions:** The cd failures at L936/L996 of the broker test now exit the subshell with status 1 rather than falling through to `|| true` with status 0. The output stays empty, and callers read only the output.
- **Documentation review:** No documentation changed. Three pages from another session's monitor/shadow work (`aidocs/framework/shadow_agent.md`, `website/content/docs/tuis/minimonitor/reference.md`, `website/content/docs/tuis/monitor/reference.md`) were classified `UNKNOWN` and excluded at the user's Doc scope answer. The doc set was empty.
- **Upstream defects identified:** None
- **Verification:** `cd_guard_scan.py --check` and `--helper-order` both exit 0, and `test_cd_guard_lint.sh` passes 92/92. Each touched test was compared against a baseline taken before the edits:
  - `test_web_merge_cleanup.sh`: 151/151 before and after.
  - `test_merge_lock_broker.sh`: 260/260 before and after.
  - `test_codex_entrypoints_tool_mapping.sh`: 43/43 before and after.
  - `test_tmpdir_guard.sh`: 279/279 before and after.
  - Shellcheck: no new findings except one SC1091 "not following" note for each added source line.
