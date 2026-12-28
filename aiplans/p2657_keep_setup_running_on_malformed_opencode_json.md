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
