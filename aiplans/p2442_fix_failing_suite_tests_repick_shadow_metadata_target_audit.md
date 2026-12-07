---
Task: t2442_fix_failing_suite_tests_repick_shadow_metadata_target_audit.md
Base branch: main
Output branch: main
---

# t2442 — Fix the failing suite tests (repick, shadow SITES, metadata inventory) and the `-t` audit position weakness

## Context

t2432's full Python suite run ended `FAILED` with three failures outside its scope,
plus a weakness it noticed in the target audit. Each item is independent.
Re-verified against HEAD `e46aa1a6c` (none of the target files is dirty in the shared
checkout):

| Item | Current state | Root cause |
|---|---|---|
| `test_repick_context.py` | 1 failed / 56 passed (`SweepTests::test_failed_rollback_leaves_the_entry_ineligible`, line 1079 — the task body's line/assertion quote was off) | **Stale local bytecode, not a code or test bug.** `.aitask-scripts/lib/__pycache__/repick_context.cpython-314.pyc` was written 82.7 ms *before* the last edit of `repick_context.py`, in the same second and at the same size (the edit swapped `_restore_quarantined` → `_abandon_quarantined` at line 511, two 20-char names). CPython's mtime+size check accepted the stale cache, so `_remove_judged` still calls `_restore_quarantined` and never re-labels the entry owner 0. Proven: `dis` of the loaded `_remove_judged` shows `LOAD_GLOBAL _restore_quarantined` at line 511, and the module passes 57/57 with `PYTHONPYCACHEPREFIX=<scratch>`. A scan of all 1166 `.pyc` files (header mtime/size equal to the source, file written before the source's last modification) finds this one only. |
| `test_shadow_disposition_surfaces.py` | 2 failed | t2258_11 (3f3727f75) promoted `### Review the implementation` to `## Review the implementation` in `website/content/docs/workflows/shadow-agent.md`. The section still lists "blocking first, then follow-up, then informational". |
| `test_metadata_writer_inventory.py` | 1 failed (`NewWriterTripwire`) | Two unclassified files. Both only **read** `aitasks/metadata`; neither writes there:<br>• `.aitask-scripts/aitask_skill_verify.sh` reads `aitasks/metadata/profiles/*.yaml`; every write goes to `$VERIFY_TMP` (`mktemp -d`), including `$TARGETS_FILE`. It was flagged after t2430 (411c32fe5) added the prerender-orphan check.<br>• `.aitask-scripts/lib/doc_review_record.py` reads `project_config.yaml` and the doc guide, and writes only the doc-review gate record under `.aitask-gates/<task>/doc_review/` (`AIT_DOC_REVIEW_DIR`): `record.json`, `record.lock`, `snapshots/`. Added in t2369 (251595ebb). |
| `test_control_routed_explicit_targets.py` | passes, but too permissive | `_literal_problem` accepts `"-t" in consts`, which tests membership and ignores position. `['send-keys', '--', '-t', p]` sends the literal key `-t` to the *current* pane and still passes. The `TARGET_FREE` required-flag check (`flag in consts`) has the same weakness. |

## Implementation

### 1. Repick — local cache repair (no source change)

```bash
rm .aitask-scripts/lib/__pycache__/repick_context.cpython-314.pyc
```

`__pycache__` is untracked, so nothing is committed for this item. The commit
message and Final Implementation Notes record the diagnosis: the code and test
are correct, and the fix is the cache repair. No re-baseline. Then rerun
`tests/test_repick_context.py` normally, without a cache prefix, and expect
57 passed.

### 2. `tests/test_shadow_disposition_surfaces.py`

In `SITES`, change `(WEBSITE, "### Review the implementation")` to
`(WEBSITE, "## Review the implementation")`. `extract_section` derives the
section's end bound from heading depth, so the slice now stops at
`## Forward or reject the shadow's concerns`. That is the correct site boundary.

### 3. `tests/test_metadata_writer_inventory.py`

Add both files to the extra `PINNED_FILES` set, each with a reason comment in the
style of the existing entries. That set is for files "flagged by the scan for
reasons unrelated to metadata ownership":

```python
    # Reads aitasks/metadata/profiles/*.yaml to enumerate profiles; every write
    # (target lists, find/ls captures, prerender dirs) goes to its own
    # `mktemp -d` ($VERIFY_TMP). Unclassified since t2430 (411c32fe5);
    # classified in t2442.
    ".aitask-scripts/aitask_skill_verify.sh",
    # Reads aitasks/metadata/project_config.yaml (doc_update.guide) and the doc
    # guide; writes only the doc-review gate record under
    # .aitask-gates/<task>/doc_review/ (AIT_DOC_REVIEW_DIR): record.json, its
    # lock and content-addressed snapshots. Unclassified since t2369
    # (251595ebb); classified in t2442.
    ".aitask-scripts/lib/doc_review_record.py",
```

### 4. `tests/test_control_routed_explicit_targets.py` — target credit only from parsed flags of a known grammar

Review round 1 raised three points, and each was checked on an isolated tmux 3.8
server:

- `display -p -F -t --` prints `-t`: `-F` consumed `-t` as its value, so no
  target was named.
- `display -pt%0 '#{pane_id}'` targets `%0`, so a combined flag word carries a
  real target.
- `has-session -t --` looks up a session literally named `--`.

The rule is therefore: **credit a flag only from a statically parsed position in
a known grammar.**

- **`VALUE_FLAGS: dict[str, str]`** maps a verb to the letters of the flags that
  take a value. Its source is the `tmux list-commands` usage strings
  (`[-x value]` forms, tmux 3.8), recorded for every verb the routed sites use:

  | verb | value flags |
  |---|---|
  | `capture-pane` | `bES` |
  | `delete-buffer` | `b` |
  | `display-message` | `cdF` |
  | `has-session` | (none) |
  | `if-shell` | (none) |
  | `join-pane` | `ls` |
  | `kill-pane` | `f` |
  | `kill-window` | `f` |
  | `list-clients` | `FfO` |
  | `list-panes` | `FfO` |
  | `list-sessions` | `FfO` |
  | `list-windows` | `FfO` |
  | `new-window` | `ceFn` |
  | `resize-pane` | `DLRUxy` |
  | `run-shell` | `cd` |
  | `select-pane` | `T` |
  | `select-window` | (none) |
  | `send-keys` | `cN` |
  | `set-environment` | (none) |
  | `set-option` | (none) |
  | `show-environment` | (none) |
  | `show-options` | `F` |

  `t` always takes a value.

  **A verb that is not in the table gets no flag credit at all.** That covers
  aliases such as `display`, whose flag grammar the scanner cannot know. Such a
  verb is reported as untargeted with a distinct message ("no grammar for
  `<verb>` in VALUE_FLAGS"). No fallback treats unknown flags as boolean, so the
  `display -p -F -t --` hole cannot recur.
- **`_flag_letters(node) -> set[str] | None`** walks the elements after the verb
  the way tmux's argument parser does and **records individual letters as they
  are parsed**:
  - It returns `None` for an unknown verb.
  - The walk stops at a constant `--` or a bare `-`, at a constant that does not
    start with `-` (the first operand), and at any non-constant element in flag
    position (an operand).
  - Within a flag word, the letters are read in order. A letter that does not
    take a value is recorded.
  - A letter that takes a value is recorded **only when its value is present**:
    - When the rest of the word is non-empty, that rest is the attached value
      (`-pt%553` → `p`, `t`). The word is finished.
    - When it is the last letter, the next element is its value. The letter is
      recorded and that element is skipped. If there is no next element, the
      letter is not recorded and the walk ends.
  - **Empty target:** a `t` whose separate value is the literal empty string is
    not recorded. The `''` is still consumed as its value, so the parse
    position stays correct. Review round 2 showed why: on tmux 3.8,
    `display -p -t '' '#{session_name}'` resolves to the same session as no
    target at all, while an explicit project pane resolves to the project
    session. An empty value cannot come attached, because `-pt` with nothing
    after it takes the next element. Only a literal `''` is recognised. A
    computed value (a name, a call, an f-string) is beyond static reach and
    keeps its credit, the same trust the scanner already gives `-t pane`.
  - **The last occurrence decides.** Review round 3 showed that tmux keeps the
    last `-t` (on tmux 3.8, `display -p -t <pane> -t ''` resolves to the
    helper session, the reverse order to the project, and `-t <pane> -pt ''`
    to the helper). So the walk keeps one verdict per value-taking letter, and
    each occurrence overwrites the previous one. A letter is credited when its
    last value is present and is not the literal `''`. A trailing value flag
    with no value overwrites with "no credit". Boolean letters are just
    collected. The result is the boolean letters plus the value letters whose
    final verdict is credited. The same rule covers the `TARGET_FREE` value
    flag (`delete-buffer -b`).
  - **Starred expansion:** a `*expr` met in a flag position or a value position
    makes the literal unverifiable, and **nothing** is credited. An expansion
    can supply zero or several elements, so later positions shift. Because the
    last occurrence decides, an expansion after a good `-t` could also carry a
    later `-t ''`, so even earlier credit cannot be kept.
    - Not targeted: `['send-keys', '-t', p, *keys]`, `['kill-pane', *extra,
      '-t', p]`, `['join-pane', '-s', *src, '-t', p]`, `['kill-pane', '-t',
      *tgt]`.
    - Targeted: `['send-keys', '-t', p, '--', *keys]`, because an expansion
      after `--` (or after the first operand) is operands only.
    - The problem message names the expansion, so the fix is clear.
    - No real routed literal contains an expansion today (the 53-literal
      inventory has none).
- **`_literal_problem`** is rewritten so every check reads `letters`:
  - It computes `letters = _flag_letters(node)`. A `None` result returns the
    no-grammar problem.
  - `"t" in letters` → targeted.
  - The `SERVER_OPTION_FORMS` exact-position check is unchanged (t2432).
  - For `TARGET_FREE`, the required flag `-a` / `-b` counts only if
    `flag[1:] in letters`, so `['list-panes', '--', '-a']` is flagged and
    `['list-panes', '-as', '-F', x]` passes.
- **Tripwire test:** every verb in `TARGET_FREE` and `SERVER_OPTION_FORMS` must
  have a `VALUE_FLAGS` entry, so an exemption can never be dead on arrival.
- **Prose:** the module docstring changes from "carries no `-t`" to "names no
  target that tmux would parse: `-t` (alone or ending/inside a combined flag
  word) whose last occurrence before `--` / the first operand carries a
  non-empty value, in a verb whose grammar is in VALUE_FLAGS and with no
  starred expansion in flag position". The
  `SERVER_OPTION_FORMS` comment points at the same rule.
- **Self-controls**, as subtests in the style of
  `test_a_server_flag_outside_the_flag_position_is_flagged`:
  - **flagged** (`untargeted`):
    - `['send-keys', '--', '-t', p]`
    - `['set-option', '--', '@x', '-t']`
    - `['display-message', '-p', '#S', '-t', p]`
    - `['kill-pane', '-t']` (no value)
    - `['display-message', '-p', '-t', '', '#{session_name}']` (empty target)
    - `['display-message', '-pt', '', '#S']` (combined flag, empty separate target)
    - `['join-pane', '-s', '-t', p]` (`-t` is `-s`'s value)
    - `['display-message', '-p', '-F', '-t', '--']` (dash-valued value, the reviewer's case)
    - `['display', '-p', '-F', '-t', '--']` (alias, no grammar)
    - `['frobnicate', '-t', p]` (unknown verb, no credit even at index 1)
    - `['display-message', '-p', '-t', p, '-t', '', '#S']` (a later empty `-t` wins)
    - `['display-message', '-t', p, '-pt', '', '#S']` (a later combined empty `-t` wins)
    - `['kill-pane', '-t', p, '-t']` (the last `-t` has no value)
    - `['send-keys', '-t', p, *keys]` (an expansion in flag position after the target)
    - `['kill-pane', *extra, '-t', p]` (starred in flag position)
    - `['join-pane', '-s', *src, '-t', p]` (starred as a value)
    - `['kill-pane', '-t', *tgt]` (starred as the target value)
    - `['list-panes', '--', '-a']` (`TARGET_FREE` flag out of position)
  - **pass**:
    - `['display-message', '-pt%553', '#{pane_id}']` (combined, attached target)
    - `['display-message', '-pt', p, '#S']` (combined, separate value)
    - `['join-pane', '-d', '-v', '-l', size, '-s', a, '-t', b]`
    - `['set-option', '-pu', '-t', p, '@x']`
    - `['list-panes', '-s', '-t', s, '-F', f]`
    - `['send-keys', '-t', p, '--', 'Enter']`
    - `['display-message', '-p', '-t', '', '-t', p, '#S']` (the reverse order: the later real target wins)
    - `['send-keys', '-t', p, '--', *keys]` (an expansion after `--` is operands)
    - `['list-panes', '-F', 'x', '-a']`
    - `['list-panes', '-as', '-F', 'x']`
    - `['capture-pane', '-p', '-J', '-t', p, '-S', f'-{n}']`
- **Check against the real code:**
  - All 53 routed `-t` literals use verbs that are in the table.
  - They have only boolean flags before `-t`, except `join-pane` (`-l`, `-s`,
    both in the table).
  - The target-free and server-option literals use table verbs too.
  - `test_every_control_routed_command_names_its_target` must stay green with no
    `REVIEWED` or allowlist change.

## Verification

- `~/.aitask/venv/bin/python -m pytest -q tests/test_repick_context.py tests/test_shadow_disposition_surfaces.py tests/test_metadata_writer_inventory.py tests/test_control_routed_explicit_targets.py`: all pass.
- **Pre-fix control for item 4, against the complete old predicate.**
  - Load `git show HEAD:tests/test_control_routed_explicit_targets.py` into a
    scratch module and use its whole `_literal_problem` and `scan` (`-t`
    membership **and** the `TARGET_FREE` / server-option exemptions). Run every
    new case through that copy.
  - Expected: **every new flagged case passes the old scanner**. That includes
    `['list-panes', '--', '-a']`, which passes through the `TARGET_FREE`
    exemption, not through `-t`, and `-t ''`. The one exception is
    `['display-message', '-pt', '', '#S']`. The old exact-word test already
    rejects it. It is there to stop the new combined-flag credit from
    reaching an empty value, and the control reports it as "old: flagged".
  - Expected: **`-pt%553` and `-pt p` fail the old scanner**, since the old exact
    `-t` word test rejects them. That proves the combined-flag credit is new.
  - The control script is recorded verbatim in the plan's Final Implementation
    Notes, so the closure evidence stays durable.
- Full suite: `bash tests/run_all_python_tests.sh`. Read the last-line verdict
  and keep `${PIPESTATUS[0]}`. Any remaining failure is attributed per test
  against HEAD before it is claimed or dismissed.

## Step 9 reference

Post-implementation: commit only the three test files, with path-scoped commits;
the shared checkout carries other sessions' work. The commit is
`bug: Fix stale suite guards and make the target audit position-aware (t2442)`.
Then do the plan commit via `./ait git`, then archival per Step 9.

## Risk

### Code-health risk: low
None identified. The change is confined to three test files plus a local cache
file. An unknown verb gets no credit, so a missing or wrong `VALUE_FLAGS` entry
for a real site shows up as a red
`test_every_control_routed_command_names_its_target`, which this plan's
verification runs. One residual sits outside the scanner's reach: a table entry
that marks a flag as boolean when it actually takes a value. It is bounded by
taking the table from tmux's own usage strings.

### Goal-achievement risk: low
None identified. Every failure was reproduced and root-caused against HEAD. The
repick item resolves without a code change; the evidence is the bytecode
disassembly, a green fresh-cache run and a repo-wide stale-cache scan.
