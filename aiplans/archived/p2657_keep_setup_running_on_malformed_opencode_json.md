---
Task: t2657_keep_setup_running_on_malformed_opencode_json.md
Base branch: main
Output branch: main
plan_verified: []
---

# Keep `ait setup` running on a malformed `opencode.json` (t2657)

## Context

`merge_opencode_settings` (`.aitask-scripts/aitask_setup.sh:5741`) runs its Python merge in an unguarded `merged="$(…)"`. With a malformed `opencode.json`, `set -e` ends the whole `ait setup`. The user sees a traceback that does not name the file, and `prune_retired_skills` and the commit question never run.

Outcome wanted: setup warns with the file name and the reason, leaves `opencode.json` byte for byte as it was, and goes on.

Findings that shape the fix:

- **The write has the same problem.** `echo "$merged" > "$dest_file"` also ends setup when the file is read-only, and it truncates first, so a failed write cuts the user's config short. `merge_claude_hooks` (line 4055) already solves both with a `-w` check and `ait_atomic_write_text`. Reuse that pattern.
- **Valid JSON that is not an object is also mishandled.** `[]` is silently replaced by the seed (`dict([])` is `{}`); `null` and `"x"` end in a traceback. Refuse all of them.
- **Python's parser accepts more than it can write back.** `NaN` and `Infinity` load although they are not JSON, and `1e400` loads as infinity; `json.dumps` then writes `NaN` / `Infinity`, which is invalid JSON. Refuse them in both files (reproduced on Python 3.14).
- **Deep nesting raises `RecursionError`**, which is neither `OSError` nor `ValueError`. Reproduced in two places: in `json.load` (100,000 levels), and in `deep_merge` when both files share 2,000 levels and load fine.
- **`open(path)` decodes by locale.** With Python's UTF-8 mode off, a Latin-1 locale misreads a valid UTF-8 `café` and accepts an invalid byte, and the merge writes the altered text back; the C locale refuses the valid file. JSON is UTF-8, so both files are opened with `encoding='utf-8'`. The output needs nothing: `json.dumps` writes ASCII escapes.
- **The seed can be the broken file.** The reason must name the file that failed.
- **Going on is safe for the commit step.** `snapshot_pre_setup_dirty` keeps an already dirty `opencode.json` out of setup's commit.
- **Existing Test 7 in `tests/test_opencode_setup.sh` tests a pasted copy** of the merge code, not the function. It would stay green whatever this change does.

Out of scope: `merge_claude_settings` (line 3994) fails the same way on a malformed `.claude/settings.local.json`. t2645 (Ready) already rewrites that function's read/write path, so it gets a note (Step 8e), not an edit here.

## Files to change

- `.aitask-scripts/aitask_setup.sh`
- `tests/test_opencode_setup.sh`
- `tests/test_codex_edit_capture_setup.sh`

## Implementation

### 1. `merge_opencode_settings` in `.aitask-scripts/aitask_setup.sh`

Every branch that merges nothing returns 1, including the no-Python branch (its bare `return` becomes `return 1`). Add this to the function's header comment: returns non-zero on every failure and leaves the file unchanged.

In the Python code, replace the two `open`/`json.load` pairs with a loader that gives a one-line reason:

```python
import json, math, os, sys

def bad_constant(text):
    raise ValueError(f'{text} is not valid JSON')

def finite(text):
    value = float(text)
    if math.isinf(value):
        raise ValueError(f'the number {text} is too large')
    return value

def load(path):
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f, parse_constant=bad_constant, parse_float=finite)
        if not isinstance(data, dict):
            raise ValueError('not a JSON object')
    except RecursionError:
        sys.exit(f'  cannot read {os.path.basename(path)}: nested too deeply')
    except (OSError, ValueError) as e:
        sys.exit(f'  cannot read {os.path.basename(path)}: {e}')
    return data

existing = load(sys.argv[1])
seed = load(sys.argv[2])
```

and wrap the last two lines:

```python
try:
    print(json.dumps(deep_merge(existing, seed), indent=2))
except RecursionError:
    sys.exit(f'  cannot merge {os.path.basename(sys.argv[1])} with {os.path.basename(sys.argv[2])}: nested too deeply')
```

The phrase `cannot read <file>: <reason>` is the diagnostic. It appears nowhere else in setup's output, so a test can tell it from the "Existing opencode.json found" message and from the recovery advice below.

`ValueError` covers `JSONDecodeError` and `UnicodeDecodeError`. The code sits in a double-quoted `python -c "…"` string, so it must contain no `"`, `$` or backtick. `deep_merge` stays as it is.

Guard the assignment:

```bash
" "$dest_file" "$seed_file")" || {
        warn "  Could not merge aitask settings into opencode.json — file left unchanged"
        warn "  The merge reads plain JSON only (no comments). Fix the file named above and re-run 'ait setup', or add the settings from aitasks/metadata/opencode_config.seed.json by hand."
        return 1
    }
```

Replace the `echo … >` write with the `merge_claude_hooks` pattern:

- not writable (`[[ ! -w "$dest_file" ]]`) → warn "opencode.json is not writable — aitask settings not merged", return 1. The check is needed because an atomic rename would replace a read-only file.
- source `"$SETUP_LIB_DIR/atomic_write.sh"`, then `if ! ait_atomic_write_text "$dest_file" "$merged"` → warn "Could not write opencode.json — left unchanged", return 1.
- success → the existing `info` line. Empty output → the existing `warn`, then return 1.

### 2. Caller in `setup_opencode` (line 5878)

```bash
            # A failed merge leaves the file unchanged and warns; the rest of
            # setup does not depend on it.
            merge_opencode_settings "$seed_config" "$dest_config" || true
```

This is the same shape as `merge_codex_rules … || true`.

### 3. `tests/test_opencode_setup.sh`

- **Test 7:** drop the pasted Python and drive the real function through the file's existing `extract_fn` helper, with `VENV_DIR` pointing at a missing directory, `SETUP_LIB_DIR` at the repo's `lib`, and an `info` stub next to the `warn` one. Keep its five assertions and add: return status 0.
- **New Test 8, "a failed merge leaves the file alone".** For each case assert status 1, unchanged `cksum`, no `Traceback`, no leftover `.opencode.json.*` temp file, and the **diagnostic itself**: the full `cannot read <offending basename>: <expected reason>`, never the bare filename. When the seed is the broken file, also assert that the output has no `cannot read opencode.json`, and the reverse. The recovery advice gets its own separate assertion. Cases:
  - `opencode.json` is `{`, empty, `[]`, `null`, `{"a": 1} // note`, or invalid UTF-8 (a lone 0xFF byte in a string)
  - the seed holds the same invalid byte
  - `opencode.json` holds `NaN`, `-Infinity`, `1e400` or `-1e400` as a value
  - `opencode.json` is 1,000,000 × `[` (`RecursionError` while loading)
  - both files hold the same 5,000 nested objects (`RecursionError` while merging; an older Python already fails while loading, so accept either diagnostic with "nested too deeply")
  - the seed is `{`, or holds `NaN` or `1e400`
  - `opencode.json` is read-only (skipped when the user can write it anyway, as root can)
  - the write fails: `ait_atomic_write_text` cannot stage because the directory is read-only (same skip)
- **Encoding does not depend on the locale.** Run with `LC_ALL=C PYTHONUTF8=0 PYTHONCOERCECLOCALE=0`, which makes Python's default ASCII on every machine without an extra locale installed: a valid `café` in `opencode.json`, and one in the seed, merge and keep their value; the invalid byte is refused with the reason `'utf-8' codec can't decode byte 0xff`. No test sets `PYTHONUTF8=1`.
- **Ordinary numbers still merge:** `1.5`, `1e5` and a 23-digit integer keep their value.
- **Symlink case:** a symlinked `opencode.json` is merged through its link and stays a link.

### 4. `tests/test_codex_edit_capture_setup.sh`, "OpenCode's setup comes afterwards"

This case runs the real `setup_code_agents` under `set -e` with `opencode.json` = `{`, and accepts any exit status today. Add:

- `RC` is 0 and the output has "setup goes on", so everything after OpenCode's setup ran
- the output has `cannot read opencode.json: Expecting property name` and no `Traceback`
- the output has the separate "file left unchanged" warning
- `opencode.json` still contains `{`

## Behaviour that changes besides the bug

- An `opencode.json` with a number too large for a float (`1e400`) is refused instead of rewritten as `Infinity`.
- A read-only `opencode.json` now warns instead of ending setup.
- A writable `opencode.json` in a directory the user cannot write is no longer updated: staging the temp file fails, so it warns. This is the cost of never truncating the file.

## Verification

1. `bash tests/test_opencode_setup.sh`, `bash tests/test_codex_edit_capture_setup.sh`, `bash tests/test_edit_capture_setup.sh`, `bash tests/test_agent_instructions.sh`, run in parallel. All pass.
2. **Pre-fix control:** run the two edited tests in a scratch copy of the tree that has `aitask_setup.sh` from `HEAD`. The new failure cases and the end-to-end assertions must fail there; the Test 7 merge assertions must pass. The working tree is not touched.
3. **Assertion controls**, in the same scratch copy with the new code: (a) drop the `cannot read` diagnostic, (b) always print `opencode.json` as the offending name, (c) remove `parse_float` / `parse_constant`, (d) remove each `RecursionError` handler, (e) remove `encoding='utf-8'`. Every one must turn at least one assertion red.
4. `shellcheck .aitask-scripts/aitask_setup.sh`: no findings beyond those on `HEAD`.
5. Then the workflow's Step 8 (review), Step 8e (note to t2645) and Step 9 (Post-Implementation: gates, archival).

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.

## Post-Review Changes

### Change Request 1 (2026-12-28 16:10)
- **Requested by user:** (1) `ait_atomic_resolve` can overwrite an unrelated file when `opencode.json` links through a symlinked directory followed by `..`; fix it or refuse, with a sentinel test. (2) An atomic replace silently splits a hard-linked `opencode.json`; refuse with a warning, with a test.
- **Changes made:** both confirmed by reproduction. (1) Fixed in the shared library: all four `cd` calls in `lib/atomic_write.sh` are now `cd -P`. This also covers a destination path that itself holds `<link>/..`, and the no-follow writer. (2) `merge_opencode_settings` refuses a file with more than one link and leaves it unchanged.
- **Files affected:** `.aitask-scripts/lib/atomic_write.sh`, `.aitask-scripts/aitask_setup.sh`, `tests/test_atomic_write_sh.sh`, `tests/test_opencode_setup.sh`

### Change Request 2 (2026-12-28 16:45)
- **Requested by user:** (1) `$( )` strips trailing newlines, so a name or directory that ends in one resolves to its newline-free sibling, which is overwritten; add an identity check and a sentinel test. (2) The hard-link check could not tell a failed `find` from "one link".
- **Changes made:** both confirmed by reproduction. (1) `_ait_atomic_same_file` in `lib/atomic_write.sh` refuses when the given path and the resolved one are not the same file. Reproduction showed three more routes than reported: the no-follow writer, a dangling link whose sibling exists, and a missing-looking directory; all are covered. The check runs up to three times, because another writer's rename between its two lookups looks like a mismatch (6000 concurrent writes: no false refusal). (2) The link count now comes from `os.fstat` on the file the merge has open.
- **Files affected:** `.aitask-scripts/lib/atomic_write.sh`, `.aitask-scripts/aitask_setup.sh`, `tests/test_atomic_write_sh.sh`, `tests/test_opencode_setup.sh`

### Change Request 3 (2026-12-28 18:50)
- **Requested by user:** (1) the identity check accepts two paths that both do not exist, so a new name ending in a newline is still created without it (follow-up). (2) The newline test helper replaced a missing original file with the expected text (follow-up).
- **Changes made:** both confirmed. (2) fixed: the helper asserts that the named file exists and holds its text; only the dangling-link case names none. (1) not changed here: `HEAD` behaves the same, nothing is overwritten, and the OpenCode merge needs an existing file. Recorded under "Upstream defects identified".
- **Files affected:** `tests/test_atomic_write_sh.sh`

## Final Implementation Notes
- **Actual work done:** `merge_opencode_settings` returns non-zero on every failure, names the file and the reason, and leaves `opencode.json` unchanged; `setup_opencode` goes on after a failed merge. It refuses input that is not a plain JSON object, `NaN` / `Infinity` / overflowing numbers, invalid UTF-8, nesting that is too deep, a read-only file and a hard-linked file, and it writes through the atomic writer. After review, the shared `lib/atomic_write.sh` was fixed as well: it follows `<symlink>/..` the way the kernel does, and refuses when the resolved path is not the file that was named.
- **Deviations from plan:** the plan did not touch `lib/atomic_write.sh`. Review showed that writing through it could overwrite an unrelated file, for every caller and not only this one, so it was fixed there. The hard-link refusal was also added in review.
- **Files added during implementation:** `.aitask-scripts/lib/atomic_write.sh`, `tests/test_atomic_write_sh.sh`
- **Issues encountered:** (1) An intermediate run of `tests/test_aitasks_home.sh` failed its H34 case, then passed on a rerun. The matching cause was reproduced on the library from `HEAD`: the native-rename probe answers wrongly in 4 to 6 % of calls when 8 loops run at once, and never without `pipefail` (first defect below). (2) `tests/test_opencode_models_merge.sh` and `tests/test_opencode_models_collision.sh` fail now and then. Run in pairs, `HEAD` and this change failed equally often (merge 3 of 30 each, collision 8 of 30 each), so this change is not the cause. The merge logs show the "Could not tell whether ... is in a git work tree" refusal; why the check sees a `.git` entry was not found, and 48 later runs all passed. (3) `tests/test_atomic_task_file_writes.sh` hung once, waiting for an answer on stdin (last defect below).
- **Key decisions:** a hard-linked file is refused, not written in place, because an in-place write can cut the file short. The link count comes from `os.fstat` on the open file, so a failed lookup cannot pass for "one link". The identity check runs up to three times, because another writer's rename between its two lookups looks like a mismatch; 6000 concurrent writes gave no false refusal.
- **Verification:** `test_opencode_setup.sh` 204 passed, `test_atomic_write_sh.sh` 114 passed, `test_codex_edit_capture_setup.sh`, `test_edit_capture_setup.sh`, `test_registry_cas.sh`, `test_plan_externalize.sh` and `test_atomic_task_file_writes.sh` passed. Each guard was removed in a scratch copy, and the tests failed every time.
- **Documentation review:** No documentation changed
- **Upstream defects identified:**
  - `.aitask-scripts/lib/atomic_write.sh:303 — ait_atomic_nofollow_native pipes "mv --help" into "grep -q"; under pipefail an early close by grep makes the probe fail now and then under load, so the writer takes the portable fallback at random`
  - `.aitask-scripts/lib/atomic_write.sh:67 — a new file or a dangling link whose name ends in a newline is created without the newline, because the identity check accepts two paths that both do not exist`
  - `tests/test_atomic_task_file_writes.sh:603 — calls "aitask_projects.sh remove" without --force and without redirecting stdin, so the test waits forever when stdin is an open pipe or socket`
  - `.aitask-scripts/aitask_setup.sh:3994 — merge_claude_settings ends the whole setup on a malformed .claude/settings.local.json (function owned by t2645)`
  - `.aitask-scripts/aitask_setup.sh:4055 — merge_claude_hooks silently splits a hard-linked .claude/settings.json (function owned by t2622)`
