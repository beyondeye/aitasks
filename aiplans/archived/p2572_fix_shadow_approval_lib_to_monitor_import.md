---
Task: t2572_fix_shadow_approval_lib_to_monitor_import.md
Base branch: main
Output branch: main
---

# t2572 — Move prompt_patterns / ansi_utils down into lib/

## Context

`tests/test_no_lib_to_tui_import.sh` fails (12/13). `lib/shadow_approval.py`
puts `monitor/` on `sys.path` so it can import `prompt_patterns`
(`PROMPT_PATTERNS_BY_AGENT`) and `ansi_utils` (`strip_ansi`). That makes lib/,
the base layer, depend on a TUI package. Both modules are pure and already
lib-level by nature. `monitor/prompt_patterns.py` is a regex registry whose only
dependency is `lib/agent_keys`. `monitor/ansi_utils.py` needs only `re`. The
user chose the move-down fix, following the precedent of t1217 (task_yaml),
t1235 (stats_data) and t1467 (agent_keys), over an allowlist entry.

Constraint: the lib modules need **new names**. Tests and the monitor modules
flat-import `prompt_patterns` / `ansi_utils` with `monitor/` on `sys.path`. A
monitor shim and a lib module with the same flat name would shadow each other,
and the shim would end up importing itself.

## Implementation

1. **Move (with `git mv`, so history follows):**
   - `.aitask-scripts/monitor/prompt_patterns.py` → `.aitask-scripts/lib/agent_prompt_patterns.py`
   - `.aitask-scripts/monitor/ansi_utils.py` → `.aitask-scripts/lib/ansi_strip.py`

2. **Fix the moved modules' headers.**
   - `agent_prompt_patterns.py`: replace the "`_LIB_DIR` = parent/lib" bootstrap
     (lines ~27-39) with an insert of the module's own directory. `agent_keys`
     is now a sibling. The insert stays so the module works however it is
     imported. Update the docstring: "This file is the only place to edit…"
     now names `lib/agent_prompt_patterns.py`, and the comment says lib/ is the
     home and `monitor/prompt_patterns.py` is an alias.
   - `ansi_strip.py`: docstring only. Say where it lives and why: shared by the
     monitor, the concern grammar and lib consumers.

3. **Alias shims in `monitor/`** (new files at the old paths). They keep every
   existing importer working with the *same module object*, private names
   included (`tests/test_review_loop.py` uses `pp._CLAUDE_PROCEED_HEADER`).
   `import *` would drop those private names, so the shims alias the module
   instead:
   ```python
   """Alias of lib/agent_prompt_patterns.py (the registry moved down into lib/).

   Existing importers — `from .prompt_patterns import …` in monitor_core /
   review_loop, `monitor.prompt_patterns` and flat `prompt_patterns` in tests —
   get the lib module object itself, so identity and private names are kept.
   Edit lib/agent_prompt_patterns.py, never this file.
   """
   import os
   import sys

   _LIB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
   if _LIB_DIR not in sys.path:
       sys.path.insert(0, _LIB_DIR)
   import agent_prompt_patterns as _impl  # noqa: E402

   sys.modules[__name__] = _impl
   ```
   `monitor/ansi_utils.py` follows the same shape, aliasing `ansi_strip`.
   Python's loader re-reads `sys.modules[name]` after exec, so both the
   relative import (`from .prompt_patterns import X`) and the flat import
   resolve to the alias.

4. **Repay the inversion in `lib/shadow_approval.py`.** Drop `MONITOR_DIR` and
   its `sys.path` loop entry, keeping the `LIB_DIR` insert. Then import
   `from ansi_strip import strip_ansi` and
   `from agent_prompt_patterns import PROMPT_PATTERNS_BY_AGENT`.
   Keep the "Reused, never copied" comment.

5. **Other lib consumers move to the canonical names** (same object, one fewer
   reach-up each):
   - `lib/agent_freeze.py:97` `from monitor.ansi_utils import strip_ansi` → `from ansi_strip import strip_ansi`
   - `lib/pane_state_probe.py:61` `from monitor.prompt_patterns import all_patterns`
     → `from agent_prompt_patterns import all_patterns`. Update the comment at
     :54-55: identity with monitor_core's relative import now holds because the
     shim aliases the module.

   The monitor-internal importers (`monitor_core`, `review_loop`,
   `concern_parser`, `monitor_shared`, `frozenagent_app`) stay unchanged and go
   through the shims.

6. **Guard test** `tests/test_no_lib_to_tui_import.sh`: extend Test 7 the way
   t1217/t1235 did. Assert `lib/agent_prompt_patterns.py` and `lib/ansi_strip.py`
   exist. Update the header prose to say this third repayment happened (no
   allowlist entry was added).

7. **Pointer sweep (path-qualified mentions → new lib path), clean files only.**

   **Ownership rule (applies to EVERY path this task touches, steps 1-8 and the
   post-phase).** Concurrent sessions are editing this worktree, and the dirty
   set changes during the session. A path-scoped commit takes a file's *whole*
   worktree content, so it would publish their work under this task's message.

   - **The clean check happens once per path, before this task's FIRST change
     to it**, and never again for that path. This task keeps a touched-paths
     ledger in the plan's working notes and records each path as it is first
     touched. After that, the path's changes are expected and the clean check is
     not re-run (otherwise step 1's `git mv` would block steps 2-3).
     - Step 1 (`git mv`): before the move, the sources
       (`monitor/prompt_patterns.py`, `monitor/ansi_utils.py`) must show empty
       `git status --porcelain`, and the destinations
       (`lib/agent_prompt_patterns.py`, `lib/ansi_strip.py`) must not exist
       (neither tracked nor untracked). After the move, all four paths are in
       the ledger. Step 2 edits the destinations and step 3 recreates the
       sources as shims. Both are expected follow-ups, not foreign work.
     - New files (`tests/test_monitor_lib_alias_shims.py`): the path must not
       exist before creation.
     - Every other file: empty `git status --porcelain -- <file>` immediately
       before its first edit.
   - **A failed check is resolved by kind of file:**
     - **Required implementation files** (steps 1-6 and 8: the moved modules,
       the shims, `shadow_approval.py`, `agent_freeze.py`,
       `pane_state_probe.py`, `test_no_lib_to_tui_import.sh`, the new shim
       test) are **never skipped**. A dirty one blocks the task: show its
       `git diff HEAD`, and ask whether to wait for its owner to commit or to
       proceed by another route. Do not edit it in the meantime.
     - **Optional pointer edits** (step 7's comment and doc sweep, and the
       `test_ansi_utils.py` / drift-test path mentions) can be skipped. Add the
       file to the skipped-dirty list and allow its references in
       `pointer_grep_check`.

       Exception: if the drift test's `PATTERNS_PY` existence check or the
       import line are dirty, they still work through the shim, so skipping
       them is safe.
   - **Before committing**, prove ownership from content, not counts.
     `--stat` cannot do that. For every path in the ledger:
     - modified files: review the full `git diff HEAD -- <file>`. Every hunk must
       be one this task made.
     - renames: `git diff HEAD -M --stat` must show the pair as a rename, and
       `git diff HEAD -M -- <old> <new>` must show only the step 2 header and
       docstring hunks.
     - new or recreated files (the shims, the new test): read the whole file.
       It must hold exactly what this task wrote.

     Any hunk this task did not make → **stop and ask**; commit nothing.

   Clean at planning time (re-verify at edit time):
   - `CLAUDE.md` (TUI section: "patterns live in …")
   - `aidocs/framework/adding_a_new_codeagent.md:842`, `aidocs/codeagents/codex_questions.md:479`
   - code comments: `lib/agent_keys.py:6`,
     `monitor/review_loop.py` (44, 617, 1495, 1508, 1510, 1628),
     `monitor/tmux_monitor.py:42`, `monitor/concern_parser.py:140`,
     `aitask_shadow_capture.sh:146,177`
   - tests: `test_workflow_phase_prompt_drift.sh` (`PATTERNS_PY` → lib path,
     `sys.path`/import → lib + `agent_prompt_patterns`, header comment),
     `test_workflow_phase_standalone.sh:12` comment, `review_loop_fixtures.py:18`,
     `test_review_loop.py:1144`, `test_shadow_strip_ansi.sh:4`,
     `test_ansi_utils.py` (docstring; import `ansi_strip` from lib).

   **Skipped, because they are dirty with other sessions' uncommitted work**
   (verified with `git status` / `git diff HEAD --stat`: for example,
   `monitor_core.py` +218 lines and `workflow_phase.py` +27 lines of unrelated
   workflow-completion tracking):
   - `aidocs/framework/shadow_agent.md` (294, 1677-1684, 1977, 1998, 2009, 2050)
   - `aidocs/framework/monitor_idle_and_prompt_detection.md` (9, 25, 28, 176)
   - `.aitask-scripts/lib/workflow_phase.py:254`
   - `.aitask-scripts/monitor/monitor_core.py:271`

   Their old-path mentions still resolve to a real file (the shim, whose
   docstring points at lib). Record each skipped file and line in the Final
   Implementation Notes "Upstream defects identified"/notes, and offer a
   follow-up at Step 8b/8e for repointing them once their owners have committed.

8. **Narrow AST import guard** (protects this repayment against a
   package-form regression that `scan_dir` cannot see), in
   `tests/test_no_lib_to_tui_import.sh`. It follows the
   `test_workflow_phase_standalone.sh` Guard 2 precedent: an AST walk over
   `ast.Import`/`ast.ImportFrom`, not a grep, so docstrings that mention
   `monitor` are not flagged. Scope is **only** `lib/shadow_approval.py`,
   `lib/agent_prompt_patterns.py` and `lib/ansi_strip.py`. A top-level module
   of `monitor`, `prompt_patterns` or `ansi_utils` is an offender. The existing
   package-form lib consumers (`agent_freeze`, `agent_restore`,
   `pane_state_probe`, …) are deliberately out of scope, and the test header
   documents that boundary. Negative control: run the same AST check on a
   temporary `shadow_approval.py` copy with `from monitor.prompt_patterns import
   PROMPT_PATTERNS_BY_AGENT` appended. It must report that file.

### Post-phase (risk mitigations)

1. [shim_identity_test] Add `tests/test_monitor_lib_alias_shims.py` (unittest).
   In a fresh subprocess per import form (each starts with clean
   `sys.modules`), assert:
   - `import monitor.prompt_patterns` (scripts root on path) is the same object
     as `import agent_prompt_patterns` (lib on path);
   - flat `import prompt_patterns` (monitor dir on path) is the same object;
   - `monitor.monitor_core`'s `all_patterns` is that module's `all_patterns`;
   - a private name (`_CLAUDE_PROCEED_HEADER`) is reachable through the alias;
   - the same identity checks hold for `ansi_utils` ↔ `ansi_strip`.

   Negative control: a temporary copy of the shim *without* the
   `sys.modules[__name__] = _impl` line yields a different module object, which
   proves the test can fail.
2. [pointer_grep_check] After the sweep, run
   `git grep -nE 'monitor/(prompt_patterns|ansi_utils)\.py' -- . ':!aitasks' ':!aiplans' ':!aidocs/testing_engine'`.
   The only hits allowed are:
   - the two shim docstrings;
   - the shim-test fixture paths;
   - the files on step 7's skipped-dirty list (`shadow_agent.md`,
     `monitor_idle_and_prompt_detection.md`, `workflow_phase.py`,
     `monitor_core.py`), plus any file added to that list at edit time, each
     documented the same way in the Final Implementation Notes.

   Any other hit is a missed pointer. Fix it, after applying the step 7
   ownership check to that file.

## Verification

- `bash tests/test_no_lib_to_tui_import.sh` → all pass (it was failing on the
  inversion), including the new AST guard and its negative control.
- Pre-commit ownership check (step 7) passes for every file in the code commit.
- `python3 tests/test_monitor_lib_alias_shims.py`
- Consumers of the moved modules: `python3 tests/test_shadow_approval.py`,
  `tests/test_shadow_rule_apply.py`, `tests/test_prompt_detection.py`,
  `tests/test_review_loop.py`, `tests/test_ansi_utils.py`,
  `tests/test_pane_state_probe.py`, `tests/test_agent_keys.py`,
  `bash tests/test_workflow_phase_prompt_drift.sh`,
  `bash tests/test_workflow_phase_standalone.sh`, `bash tests/test_shadow_strip_ansi.sh`
- Full suite: `bash tests/run_all_python_tests.sh`. Check the last-line verdict
  and `${PIPESTATUS[0]}`.
- `bash tests/test_no_raw_tmux.sh` (sanity) and
  `cd website && python3 check_links.py --build` is not needed (no website edits).
- Smoke: `./.aitask-scripts/aitask_shadow_approval.sh --help` (or its parse
  verb on a fixture) runs without ImportError.

## Step 9

Post-implementation: commit code (`bug: … (t2572)`) and plan separately, then
archive via Step 9 of task-workflow.

## Risk

### Code-health risk: medium
- The `sys.modules[__name__]` alias shim is an import-machinery idiom on a load-bearing path (monitor / minimonitor / review loop / shadow). A wrong alias would either break imports or silently create two module objects, so pattern edits would reach only one of them · severity: medium · → mitigation: inline post-phase shim_identity_test
- Wide comment and doc pointer sweep (~20 files). Edits are textual, but a missed or wrong path leaves a stale pointer · severity: low · → mitigation: inline post-phase pointer_grep_check
- Concurrent sessions hold uncommitted edits in files on this task's path (`monitor_core.py`, `workflow_phase.py`, two aidocs pages). A path-scoped commit of such a file would publish their work under this task's message · severity: high · → mitigation: step 7 ownership rule (clean check before each path's first change, touched-paths ledger, hunk-level and full-content review before the commit; only optional pointer files may be skipped, a dirty required file blocks the task and goes to the user)
- `scan_dir` cannot see package-form imports, so a later `from monitor.… import` in the repaid module would pass the guard · severity: medium · → mitigation: step 8 narrow AST guard

### Goal-achievement risk: low
- None identified.

### Planned mitigations
- timing: post-phase | name: shim_identity_test | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: alias shim could split module identity | desc: subprocess-isolated identity test for both alias shims, with a negative control
- timing: post-phase | name: pointer_grep_check | type: chore | priority: low | effort: low | inline_risk: low | added_complexity: low | addresses: stale path pointers after the sweep | desc: git grep for old monitor/ paths; only the shim docstrings and the skipped shadow_agent.md may remain

## Implementation notes (in progress)

### Verification adjustment: rename check (step 7 pre-commit)

The plan's "`git diff HEAD -M` must show the pair as a rename" check cannot pass.
Step 3 recreates each old path as an alias shim, so git sees two **modified**
files (`monitor/prompt_patterns.py`, `monitor/ansi_utils.py`) plus two **new**
files (`lib/agent_prompt_patterns.py`, `lib/ansi_strip.py`). That is not a
rename, and `-M` reports no pair.

This check replaces it for those four paths, giving the same ownership proof:
- **Moved content:** compare each original HEAD blob directly with its lib
  destination, `diff <(git show HEAD:<old>) <new>`. Result: only the step 2
  hunks. In `agent_prompt_patterns.py` these are the docstring paragraph on its
  lib/ home and alias, and the `_LIB_DIR` bootstrap now pointing at its own
  directory with a rewritten comment. In `ansi_strip.py` they are two docstring
  hunks. The code is otherwise identical. Before the edits, both moves were
  confirmed byte-identical by sha256.
- **Shims:** read in full as new content. Each holds only the docstring, the
  lib/ `sys.path` insert, the import and `sys.modules[__name__] = _impl`.

A related deviation: plain `mv` was used instead of `git mv`, so the rename is
not staged in the shared index, where another session's bare commit could absorb
it. Since the old paths stay as shims, git history records "modified + added"
either way. `git log --follow` on the lib files will not cross the move; the
`(t2572)` commit message names it.

## Post-Review Changes

### Change Request 1 (2026-12-17 21:40)
- **Requested by user:** (1) blocking: `tests/test_no_lib_to_tui_import.sh` captured the AST scanner's stdout without checking its exit status. A malformed earlier file made the scanner die before it reached a forbidden import, yet the test reported 18/18. Check the status and add a malformed-input control. (2) blocking: remove the task-ID attribution markers this task added to comments and docstrings. (3) follow-up: the alias test's negative control copied the whole lib/ directory (about 13 MB); copy only the two modules it needs.
- **Changes made:** (1) New `ast_verdict` wrapper. It checks the scanner's exit status before reading its output and yields `CLEAN` / `OFFENDERS:<list>` / `SCANNER_FAILED:<rc>`; only a completed scan can be `CLEAN`. The real scan and both existing controls assert through it. New controls: (c) a malformed `agent_prompt_patterns.py` copy scanned before an `ansi_strip.py` copy holding a forbidden import must yield `SCANNER_FAILED`; (d) so must a missing file. A mutant ignoring the status fails (c) and (d) (it reports `CLEAN`), proving they guard the bug. 20/20 pass. (2) Dropped "t2572" from the guard test's header, its Test 7 comment, the Test 8 heading and an assert label, and from the alias test's opening docstring. The ID stays in the commit message. (3) The negative control now copies only `agent_prompt_patterns.py` and `agent_keys.py` (agent_keys imports only the stdlib). 8/8 pass.
- **Files affected:** tests/test_no_lib_to_tui_import.sh, tests/test_monitor_lib_alias_shims.py

## Final Implementation Notes
- **Actual work done:** The prompt-pattern registry and the ANSI stripper moved down from `monitor/` into `lib/`: `monitor/prompt_patterns.py` became `lib/agent_prompt_patterns.py` and `monitor/ansi_utils.py` became `lib/ansi_strip.py`. Each move was byte-identical; only the docstrings changed, plus `agent_prompt_patterns` now putting its own directory on `sys.path`. The old `monitor/` paths are alias shims: each puts lib/ on `sys.path`, imports the lib module and runs `sys.modules[__name__] = _impl`, so the relative, package and flat import forms all get the same module object, private names included. `lib/shadow_approval.py` dropped `MONITOR_DIR` and now imports both lib modules directly, which repays the inversion. `lib/agent_freeze.py` and `lib/pane_state_probe.py` also switched to the lib names. `tests/test_no_lib_to_tui_import.sh` was failing at 12/13 and passes at 20/20. It gained Test 7 postconditions and a narrow Test 8 AST import guard over `shadow_approval.py`, `agent_prompt_patterns.py` and `ansi_strip.py`, with four negative controls. The new `tests/test_monitor_lib_alias_shims.py` (8 tests, each in its own subprocess) checks alias identity for both shims, plus a negative control. Path pointers moved to the lib paths in CLAUDE.md, `adding_a_new_codeagent.md`, `codex_questions.md`, code comments (`agent_keys`, `review_loop`, `tmux_monitor`, `aitask_shadow_capture.sh`) and tests: the drift test now imports the lib module, and the strip-ansi and ansi_utils tests import `ansi_strip`.
- **Deviations from plan:** (1) Plain `mv` instead of `git mv`, which keeps the rename out of the shared index. (2) The rename check was replaced by direct HEAD-blob comparisons (see "Verification adjustment" above). (3) Test 8 gained a scanner-status wrapper and malformed and missing-file controls (Change Request 1). (4) `concern_parser.py:140` was not edited: it names `ansi_utils` as a module it imports, which is still true through the shim.
- **Issues encountered:** Concurrent sessions held uncommitted edits in four files on this task's pointer list. They were skipped under the ownership rule and still point at the old paths, which now hold the shims. Their current lines are listed in the upstream-defects bullet below so a follow-up can repoint them. The full Python suite had two failures. `test_scratchpad_app` was a load flake: it passed 41/41 when re-run alone. `test_textual_markup_colours` is pre-existing and unrelated; see below.
- **Key decisions:** The user chose the move-down over an allowlist entry. The lib modules got new names because, with `monitor/` on `sys.path`, a shim with the same flat name would shadow its target and import itself. The shims alias the module rather than re-exporting it, which keeps private names (`import *` would drop them) and makes the two names one object. Test 8 is scoped to this repayment only; the other package-form lib→monitor importers are documented as out of scope.
- **Documentation review:** `aidocs/codeagents/codex_questions.md`: level=ok, prose=ok, reader=not-run(not-beginner), claims=ok (`codex_mcp_form` in `lib/agent_prompt_patterns.py`). `aidocs/framework/adding_a_new_codeagent.md`: level=findings:1, prose=ok, reader=not-run(untagged), claims=ok (`PROMPT_PATTERNS_BY_AGENT` in `lib/agent_prompt_patterns.py`). Unresolved finding: the page declares no `depth` field. Disposition: left as it is, since it is pre-existing and outside this task's one-path change. Other dirty doc paths (monitor_idle_and_prompt_detection.md, shadow_agent.md, ledger-driven-reentry.md and five website pages) were excluded from scope by the user.
- **Upstream defects identified:**
  - `.aitask-scripts/monitor/frozen_fleet_dialog.py:64 — style token "bold bright_blue" is unparsable by Textual, so tests/test_textual_markup_colours.py fails at HEAD (committed in 7fb93df56, t2570; unrelated to t2572)`
  - `.aitask-scripts/lib/agent_restore.py:179 — lib/ modules import TUI packages in package form (also agent_freeze.py:78,98, agent_frozen_ops.py:80, agent_reopen.py:131, pane_state_probe.py:58 → monitor.monitor_core; section_viewer.py:33 → brainstorm), layer inversions invisible to scan_dir in tests/test_no_lib_to_tui_import.sh`
  - `aidocs/framework/monitor_idle_and_prompt_detection.md:9 — still points at monitor/prompt_patterns.py / monitor/ansi_utils.py, now alias shims (also :41, :189; shadow_agent.md:294, :2015; lib/workflow_phase.py:260; monitor/monitor_core.py:272); skipped because other sessions hold uncommitted edits there, to be repointed to lib/agent_prompt_patterns.py / lib/ansi_strip.py once they commit`
