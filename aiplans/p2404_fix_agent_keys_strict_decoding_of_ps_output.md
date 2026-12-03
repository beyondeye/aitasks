---
Task: t2404_fix_agent_keys_strict_decoding_of_ps_output.md
Base branch: main
Output branch: main
---

# t2404 — agent_keys: lenient decoding of ps / pgrep output

## Context

`.aitask-scripts/lib/agent_keys.py` reads process names with
`subprocess.run(..., text=True)` in three places: `_own_command` (`ps -o comm=`),
and `_child_commands` (`pgrep -P` and then `ps -o comm=`). With `text=True` the
output is decoded strictly in the **locale's preferred encoding**. That is UTF-8
here (`en_US.UTF-8`), but it depends on the environment. A process name is
arbitrary bytes on Linux (`prctl(PR_SET_NAME)`, a non-UTF-8 executable file
name), so `ps` can print one that is not valid UTF-8. The decode then raises
`UnicodeDecodeError`. That is a `ValueError`, so neither `OSError` nor
`subprocess.SubprocessError` catches it.

Both helpers promise that every failure means "unresolved" (`""` / `[]`). This
failure escapes instead, through `agent_key_from_pane` and into every caller.
The worst case is `monitor_core._classify_batch`, where `agent_key_from_pane(...)`
is an argument of `_classify_one`, so it runs outside that function's per-pane
`try`. One pane whose process (or child process) has such a name fails the whole
classified capture on every tick where its lookup is due. Other callers have the
same exposure: `prompt_patterns`, `pane_state_probe`, `agent_request_delivery`,
`workflow_phase` and `minimonitor_app`. So the fix goes at the source, not at
each call site.

## Approach

Decode leniently at the source. Change all three `subprocess.run` calls from
`text=True` to `text=True, encoding="utf-8", errors="replace"`.

Why this approach:
- **`errors="replace"` rather than catching `ValueError`.** It degrades per
  line, not per call. In `_child_commands`, one child with an undecodable name
  becomes a `U+FFFD…` entry. Its siblings still decode, so a wrapper pane whose
  real `codex` child sits beside a weirdly named sibling still resolves. Catching
  `ValueError` would throw away the whole child list.
- **The matching rule is per executable basename, not per name.** Agent keys are
  pure ASCII, and UTF-8 decoding never folds an invalid byte into an ASCII
  character. `/` (0x2F) is never part of a multibyte sequence, so the basename
  split in `agent_key_from_command` is unaffected. Two cases follow:
  - an undecodable byte in the **basename** leaves U+FFFD in it, so it can never
    equal `claude` / `codex` / `opencode`. That rung is unresolved and the ladder
    tries the next one, which is the documented contract;
  - an undecodable byte only in a **directory component** of a full-path comm
    (macOS reports full paths) is discarded by the existing basename split, so
    `/opt/<0xFF>/codex` still resolves to `codex`. This behaviour is kept on
    purpose; a `ValueError` catch would lose it.

  Docstrings and tests state the rule this way, never as "undecodable names are
  unresolved".
- **Pin `encoding="utf-8"` explicitly.** The *fixed* code then behaves the same
  in every locale, matching the Go port, which reads bytes and matches ASCII.
  Matching does not change, since only ASCII basenames can match. The pin does
  **not** make the *pre-fix* code deterministic, because that code picks its
  encoding from the environment. Step 3 forces UTF-8 for the pre-fix control.
- `pgrep` output: the same lenient decode. Non-digit tokens are already dropped
  by `tok.isdigit()`, and U+FFFD is not a digit.

## Steps

1. **`.aitask-scripts/lib/agent_keys.py`** (applied only after step 3.ii)
   - `_own_command` (`subprocess.run([ps, "-ww", "-o", "comm=", ...])`): add
     `encoding="utf-8", errors="replace"`.
   - `_child_commands`: same change on both the `pgrep` call and the `ps` call.
   - Add one docstring sentence to each helper: output is decoded as UTF-8 with
     replacement, because a process name is arbitrary bytes. A strict decode
     raised `UnicodeDecodeError`, which is a `ValueError`; it escaped the except
     clause and broke the "every failure is unresolved" contract (t2404). An
     undecodable byte can only stop a **basename** from matching, never make it
     match; one confined to a directory component of a full-path comm leaves the
     basename, and so the match, intact.

2. **`tests/test_agent_keys.py`**: add `class UndecodableCommTest(unittest.TestCase)`,
   modelled on `FullWidthCommTest`: a stub `ps` / `pgrep` dir placed first on
   `PATH` with `patch.dict(os.environ, ...)`, with both caches cleared in `setUp`.
   The stubs emit raw bytes with octal `printf '\377'`, which is POSIX-sh
   portable. A single stub `ps` branches on its `-p` value: `4242` is the
   own-comm call, and anything else is the children call. Each test sets the two
   outputs and the `pgrep` output through small files in the stub dir that the
   stubs `cat`.
   - **Positive control** `test_stub_emits_invalid_utf8`: run the stub `ps`
     directly with `capture_output=True` (bytes). Assert stdout contains
     `b"\xff"` and that strict `.decode("utf-8")` raises `UnicodeDecodeError`.
   - `test_own_command_undecodable_basename_is_unresolved`: own `ps` prints
     `\377`. Assert `_own_command(4242)` returns a string (no raise) and that
     `agent_key_from_command(...)` of it is `""`.
   - `test_undecodable_directory_component_keeps_basename`: own `ps` prints
     `/opt/\377/codex`. Assert `agent_key_from_command(_own_command(4242)) == "codex"`
     and `agent_key_from_pane("node", 4242, "%1") == "codex"`, which preserves
     the full-path (macOS-shape) behaviour.
   - `test_child_commands_undecodable_sibling_keeps_others`: `pgrep` prints
     `4243\n4244`; children `ps` prints `\377\ncodex`. Assert `"codex"` is in
     `_child_commands(4242)`.
   - `test_pgrep_undecodable_output_is_tolerated`: `pgrep` prints `\377\n4243`;
     children `ps` prints `codex`. Assert `_child_commands(4242) == ["codex"]`.
   - `test_agent_key_from_pane_undecodable_own_falls_to_children`: own `ps`
     prints `\377`, children `ps` prints `codex`, so
     `agent_key_from_pane("node", 4242, "%1") == "codex"`.
   - `test_classify_batch_survives_undecodable_comm`: import `monitor_core`
     inside the test, the way `tests/test_monitor_parked_capture.py` does
     (`.aitask-scripts` on `sys.path`, then `from monitor import monitor_core`),
     so the module stays standalone. Build a `TmuxPaneInfo` (`pane_pid=4242`,
     `current_command="node"`, the category that file's helper uses), with the
     own and children `ps` both printing `\377`. Assert that
     `monitor_core._classify_batch([(pane, "x", "stripped")], [])` returns one
     tuple and does not raise.

   Add item 9 to the module docstring's numbered list: an undecodable byte in a
   process name never raises. Matching is decided on the decoded executable
   basename. A bad byte in the basename leaves that rung unresolved, and one in
   a directory component does not affect the match (t2404).

3. **Order of work: tests first, then the pre-fix control, then the fix.** No
   scratch copy and no `PYTHONPATH`: `tests/test_agent_keys.py` prepends the
   checkout's own `.aitask-scripts/lib` to `sys.path`, so a scratch module on
   `PYTHONPATH` would be shadowed and the control would silently test the
   checkout module.
   1. Write the step 2 tests while `agent_keys.py` is still unmodified.
   2. **Pre-fix control.** Confirm that the module under test is the unmodified
      checkout file: `git diff --quiet -- .aitask-scripts/lib/agent_keys.py`
      must exit 0, and
      `python3 -X utf8 -c 'import sys; sys.path.insert(0,".aitask-scripts/lib"); import agent_keys; print(agent_keys.__file__)'`
      must name the checkout path. Then run with UTF-8 forced, so the old
      locale-dependent decode is strict whatever the environment:
      `python3 -X utf8 tests/test_agent_keys.py UndecodableCommTest -v`.
      Classify every assertion. The positive control passes. Every other case
      fails or errors with `UnicodeDecodeError`, including the
      directory-component case, which raises before the basename split under
      the old code. A case that passes pre-fix is vacuous and is fixed before
      going on.
   3. Apply step 1, then rerun the full file three ways: `python3`,
      `python3 -X utf8` and `LC_ALL=C python3 -X utf8=0`. All must pass. The
      `-X utf8=0` matters: under a bare `LC_ALL=C` Python turns UTF-8 mode on,
      measured here as `utf-8 1`, while with `-X utf8=0` the locale default is
      `ANSI_X3.4-1968`. Only that third run shows that the pinned
      `encoding="utf-8"` holds under a non-UTF-8 default. The original failure
      is covered by the forced-UTF-8 pre-fix control.

   Record the pre-fix classification in the Final Implementation Notes.

## Verification

- `python3 tests/test_agent_keys.py`, `python3 -X utf8 tests/test_agent_keys.py`
  and `LC_ALL=C python3 -X utf8=0 tests/test_agent_keys.py` (ASCII locale
  default, UTF-8 mode off) all pass.
- Pre-fix control per step 3.ii: the new cases fail with `UnicodeDecodeError`
  against the verified-unmodified checkout module under `-X utf8`, and the
  positive control passes.
- Regression: `python3 tests/test_monitor_parked_capture.py` and
  `python3 tests/test_monitor_frozen_capture.py`, the two existing
  `_classify_batch` users.

## Step 9 (Post-Implementation)

Current-branch mode on `main`: commit the code and tests with
`bug: Decode ps/pgrep output leniently in agent_keys (t2404)`, commit the plan
through `./ait git`, then archive per Step 9 of the task workflow.

## Risk

### Code-health risk: low
None identified. The change is three keyword arguments in one module plus new
tests. Matching semantics are unchanged because agent keys are ASCII and the
basename split is untouched.

### Goal-achievement risk: low
None identified. The fix sits at the single source every caller goes through, so
`_classify_batch` and all other `agent_key_from_pane` callers are covered. The
tests exercise the three levels the task requires, plus the full-path basename
case, with a pre-fix control that is forced to UTF-8 and pinned to the checkout
module.

## Final Implementation Notes

- **Actual work done:** All three `subprocess.run` calls in
  `.aitask-scripts/lib/agent_keys.py` (`_own_command`'s `ps`, `_child_commands`'
  `pgrep` and `ps`) now pass `encoding="utf-8", errors="replace"`. The docstrings
  state the rule per executable basename. `tests/test_agent_keys.py` gains
  `UndecodableCommTest` (7 tests) and docstring item 9.
- **Deviations from plan:** The stubs `cat` raw-byte `.out` files that the tests
  write from Python, rather than embedding octal `printf '\377'`. It is the same
  bytes and the same POSIX-sh portability, and each test can set its own outputs.
  `pgrep` exits 1 on an empty output file, like a real childless `pgrep`.
- **Pre-fix control (step 3.ii), recorded verbatim:** `git diff --quiet --
  .aitask-scripts/lib/agent_keys.py` exited 0 (`AGENT_KEYS_UNMODIFIED`).
  `agent_keys.__file__` was `/home/ddt/Work/aitasks/.aitask-scripts/lib/agent_keys.py`.
  `python3 -X utf8 tests/test_agent_keys.py UndecodableCommTest -v` gave
  `Ran 7 tests`, `FAILED (errors=6)`:
  - `test_stub_emits_invalid_utf8`: ok (positive control)
  - `test_own_command_undecodable_basename_is_unresolved`: ERROR, UnicodeDecodeError
  - `test_undecodable_directory_component_keeps_basename`: ERROR, UnicodeDecodeError (byte 0xff in position 5)
  - `test_child_commands_undecodable_sibling_keeps_others`: ERROR, UnicodeDecodeError
  - `test_pgrep_undecodable_output_is_tolerated`: ERROR, UnicodeDecodeError
  - `test_agent_key_from_pane_undecodable_own_falls_to_children`: ERROR, UnicodeDecodeError
  - `test_classify_batch_survives_undecodable_comm`: ERROR, UnicodeDecodeError

  No case passed vacuously.
- **Post-fix (before CR1):** `tests/test_agent_keys.py` gives 38 tests OK under `python3`,
  `python3 -X utf8`, and `LC_ALL=C python3 -X utf8=0`; the last has locale
  default `ANSI_X3.4-1968`. Regression: `test_monitor_parked_capture.py` (24 OK),
  `test_monitor_frozen_capture.py` (22 OK), `test_pane_state_probe.py` OK and
  `test_workflow_phase.py` OK. `pyflakes` is clean on both changed files.
- **Issues encountered:** none in the code. During review, the doc commit check refused once
  (`SCOPE:never_presented`) because the review round's `--mark-presented` step had been skipped.
  It was run, and the approval was re-asked before committing.
- **Key decisions:** lenient decoding at the source (`errors="replace"`, pinned `encoding="utf-8"`)
  rather than a `ValueError` catch, because it degrades per line and keeps an intact basename
  resolvable. The rule is stated per executable basename. After Change Request 1 there are
  39 tests in `tests/test_agent_keys.py`; the stub `ps` logs its `-p` argv, so the pgrep filter
  is pinned (mutant caught).
- **Documentation review:** No documentation changed (doc set empty). Four UNKNOWN doc paths
  from another session's shadow-agent work were excluded at the user's choice.
- **Upstream defects identified:** None.

## Post-Review Changes

### Change Request 1 (2026-12-03 08:05)
- **Requested by user:** (1) The malformed-pgrep test's `ps` stub answered any
  pid list, so it would still pass if the digit filter were removed. Check that
  `ps` receives only `4243`. (2) The `_child_commands` docstring stated the rule
  per name ("an undecodable name yields a non-matching entry"). State it per
  executable basename, as `_own_command` does.
- **Changes made:** The stub `ps` now appends each `-p` value to
  `ps_pids.log`, and `test_pgrep_undecodable_output_is_tolerated` asserts the
  log is exactly `["4243"]`. Mutant check: a scratch driver
  (`mutant_pgrep_filter.py`, in-process, no change to the shared tree) removed
  the `tok.isdigit()` filter. The test then failed with
  `Lists differ: ['�,4243'] != ['4243']` (MUTANT_CAUGHT).
  The `_child_commands` docstring now states the executable-basename rule. Added
  `test_child_undecodable_directory_component_keeps_basename`: child comm
  `/opt/<0xFF>/codex` resolves to `codex`.
  Result: 39 tests OK under `python3`, `python3 -X utf8`, and
  `LC_ALL=C python3 -X utf8=0`; pyflakes is clean.
- **Files affected:** `.aitask-scripts/lib/agent_keys.py`, `tests/test_agent_keys.py`
