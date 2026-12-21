---
Task: t2577_fix_lib_to_tui_layering_leftovers_after_t2572.md
Base branch: main
Output branch: main
---

# t2577 — Fix lib→TUI layering leftovers after t2572

## Context

t2572 moved `monitor/prompt_patterns.py` → `lib/agent_prompt_patterns.py` and
`monitor/ansi_utils.py` → `lib/ansi_strip.py` (old paths are `sys.modules` alias
shims). It surfaced three leftovers, recorded as this upstream-defect task:

1. `monitor/frozen_fleet_dialog.py:64` — `"gone": "bold bright_blue"` is not a
   Textual colour, so the span is silently inert, and
   `tests/test_textual_markup_colours.py` fails at HEAD.
2. Seven package-form `lib/ → monitor|brainstorm` imports that the
   `scan_dir` grep in `tests/test_no_lib_to_tui_import.sh` cannot see. Test 8's
   AST guard covers only t2572's three repaid files.
3. Stale doc/comment pointers to the alias shims, in four files that were
   dirty with other sessions' work at t2572 time. Three are now clean (t1925,
   `b6ba28d67`). **`aidocs/framework/shadow_agent.md` is dirty again** with a
   foreign hunk at line 152 (the plain-words store paragraph, matching
   t2524_1's plan; t2524_1 is `Implementing`). It also has more stale mentions
   than the task listed: bare `prompt_patterns.py` and `prompt_patterns.<attr>`
   at 1698, 1699, 1705, 1970, 1991, 1998, 2030 and 2071, on top of the
   `monitor/`-prefixed 298 and 2019 (line numbers in the dirty tree).

Work happens on the current branch (`main`, profile `fast`), with no worktree.

## Pre-phase (risk mitigations)

- **shared_file_dirty_gate** — `git status` cannot tell my edits from a
  concurrent session's edits to the same file, so the gate compares content,
  not status:
  1. **Before the first edit of each file**, require it to be clean against HEAD
     (`git diff --quiet HEAD -- <file>`, nothing staged). A file that is not
     clean is **not edited**. Its step is deferred as a unit (see the deferral
     rule below).
     **New file:** before creating `lib/session_pane_options.py`, require it
     to be absent on disk (`test ! -e`) **and** unknown to git
     (`git ls-files --error-unmatch` fails, and `git log --all --oneline -1 --`
     on the path is empty). Otherwise do not create it: path B below.
  2. **After implementation**, snapshot the tracked files' patch (on path B the
     group files are excluded from `<touched tracked files>`):
     `git diff HEAD -- <touched tracked files> > <scratchpad>/t2577_mine.patch`,
     plus `git rev-parse HEAD`. **Path A only** (t2577 created the file):
     because `git diff HEAD` never shows an untracked file, also record the new
     file's `sha256sum` and `git status --porcelain -- <new file>` (must read
     `?? <path>`). Read the
     patch and the new file once, and confirm every hunk belongs to this plan.
  3. **Right before the Step 8 commit**, and as the last command before it:
     - regenerate the tracked diff and `cmp` it against the snapshot;
     - re-check that `git rev-parse HEAD` is unchanged;
     - **path A only** — re-check the new file: `sha256sum -c` against the
       recorded sum, still `?? <path>` in porcelain, and `git log -1 -- <path>`
       still empty (no other session committed it). On path B t2577 never
       created it, so these checks do not run, and the path is not in the commit
       pathspec.

     All identical → only my changes are in those paths, so commit by path,
     staging the new file explicitly (`git add -- <new file>`). Any difference
     means another session touched a file: it edited one (a foreign hunk),
     committed one (my hunk is gone from the diff because their path commit took
     it), or changed or committed the new file. Then **commit nothing**, read
     the actual diffs, and ask the user.
  - **Deferral rule.** A file that fails step 1 is deferred together with every
    edit that depends on it. The step-3 pointer edits are independent per file.
    Every deferral gets an **explicit carry-over task**, never just a note in
    the plan.
  - **Group preflight for step 2 (decide once, before ANY step-2 edit).** The
    interdependent group is the new `lib/session_pane_options.py` (absent check
    above) plus `monitor/monitor_core.py`, `lib/agent_reopen.py`,
    `lib/agent_restore.py`, `lib/agent_frozen_ops.py` and `lib/agent_freeze.py`
    (each clean against HEAD). Run the whole check first and **save the observed
    baseline**: `git rev-parse HEAD`, then per group file
    `git diff HEAD -- <file> > <scratchpad>/t2577_base_<name>.patch` (empty when
    clean), and for the new path its presence and, if present, `sha256sum` and
    porcelain line. Then bind the result:
    - **all pass → path A** (constant move): steps 2a–2d as written.
    - **any fail → path B** (no constant move): none of 2a–2c is edited, not
      even the clean members, so no half-applied move is left. Step 2d still
      widens Test 8, with the path-B variants marked **[B]** in 2d and in
      Verification. A carry-over task (`move_session_pane_options_to_lib`, bug,
      low effort) records the constant move and the file that blocked it.
    `test_no_lib_to_tui_import.sh` itself is in no group: if it is dirty, step
    2d is deferred to the carry-over task as well.

## Implementation steps

### 1. Markup token (bullet 1)
`.aitask-scripts/monitor/frozen_fleet_dialog.py:64`: `"bold bright_blue"` →
`"bold #1e90ff"`. This follows the `STATE_COLOUR_DONE` precedent in
`monitor/monitor_shared.py:228-240`: a hex literal (CSS dodgerblue, the
"bright blue" Rich meant), because plain CSS `blue` is too dark on the dark card
and `ansi_bright_blue` remaps through the theme. Add a one-line `#:` comment on
why it is spelled as hex. Verify with
`textual.markup.parse_style("bold #1e90ff")`, which already parses.

### 2. Package-form reach-ups (bullet 2) — per-module decision

| lib module | imports from monitor_core / brainstorm | decision |
|---|---|---|
| `agent_reopen.py:131` | `FROZEN_OPTION, STANDIN_READY_OPTION` | **repay** (constants only) |
| `agent_restore.py:179` | `FROZEN_OPTION, STANDIN_READY_OPTION` | **repay** (constants only) |
| `agent_frozen_ops.py:80` | 5 option consts + `FROZEN_AWARE_PANE_FORMAT, classify_window_panes, count_other_real_agents` | consts repaid; **allowlist** the rest (pane classifier is monitor_core's engine) |
| `agent_freeze.py:78,98` | `task_ref_from_window_name`, 4 option consts, `kill_bound_helpers, PaneCategory, TmuxMonitor` | consts repaid; **allowlist** the rest (drives a `TmuxMonitor`) |
| `pane_state_probe.py:58` | `COMPARE_MODE_STRIPPED, PaneCategory, _classify_one` | **allowlist** (a CLI probe of the monitor's own classifier) |
| `section_viewer.py:33` | `brainstorm.brainstorm_sections` | **allowlist** (moving it also drags `brainstorm_schemas`; a separate refactor) |

**2a. New `lib/session_pane_options.py`** (no imports, so no cycle risk) holding
`RECORD_OPTION`, `FROZEN_OPTION`, `STANDIN_READY_OPTION`, `AGENT_SESSION_OPTION`
and `RESPAWN_TOKEN_OPTION`, with their existing `#:` docs and the section
comment moved verbatim from `monitor_core.py:560-599`. That includes the
`lib/agent_sessions.sh` mirroring note, with "it lives here anyway because this
file is the pane-option vocabulary" adjusted to name the new file.

**2b. `monitor/monitor_core.py`**: replace those five definitions with
`from session_pane_options import (...)  # noqa: E402,F401  (re-export)`,
beside the other flat lib imports (lines 44-116). Every
`monitor_core.FROZEN_OPTION` user keeps working: `frozenagent_app`,
`applink/router`, `monitor_shared`, `sitrep_close`, `helper_panes` docs,
`tests/test_helper_panes.py:50`, and `tests/test_agent_sessions_stamp.sh:118`
(Test 6 imports through monitor_core and stays valid).

**2c.** Switch the constant imports to `from session_pane_options import …` in
`agent_reopen.py`, `agent_restore.py`, `agent_frozen_ops.py` and
`agent_freeze.py`. Trim their `monitor.monitor_core` imports to the non-constant
names, and drop them entirely in reopen/restore. Leave `sys.path` setup
untouched, since other imports need it.

**2d. `tests/test_no_lib_to_tui_import.sh` Test 8 → lib-wide:**
- `ast_monitor_imports` scans every `lib/*.py` (glob, sorted).
  `banned` = every `TUI_PACKAGES` entry plus the old flat names
  `prompt_patterns`/`ansi_utils`, passed in from bash so the list has one
  source.
- New `AST_ALLOWLIST` of exact `<file>:<module>` entries, each with a reason:
  `agent_freeze.py:monitor.monitor_core`,
  `agent_frozen_ops.py:monitor.monitor_core`,
  `pane_state_probe.py:monitor.monitor_core`,
  `section_viewer.py:brainstorm.brainstorm_sections`.
  **[B]** also `agent_reopen.py:monitor.monitor_core` and
  `agent_restore.py:monitor.monitor_core`, with the reason "pane-option
  constants only — repayable once the constants move (carry-over t<id>)".
- Verdict: `CLEAN` only on a completed scan whose offenders are all
  allowlisted. **A stale allowlist entry (matching no import) fails too**, so a
  future repayment must delete its entry, which pins that reopen/restore stay
  repaid. Keep the `SCANNER_FAILED` exit-status-first rule.
- Keep negative controls (a)–(d), adapted to a scratch lib dir. Add:
  (e) **[A only]** `agent_reopen.py` copy +
  `from monitor.monitor_core import FROZEN_OPTION` → flagged (the repayment is
  pinned). **[B]** omit (e), since reopen is allowlisted; (a) already covers a
  non-allowlisted file, and (g) covers per-module allowlisting;
  (f) a non-monitor TUI package (`from board.x import y`) in a scratch module →
  flagged;
  (g) an allowlisted file is NOT flagged, but the same file importing a
  *different* banned module IS (the allowlist is per-module);
  (h) the stale-allowlist detection fires when the allowlisted import is
  removed from a scratch copy.
- Rewrite the header paragraph about Test 8's scope (lines 23-29) to describe
  the lib-wide guard plus the allowlist (current state, no history).
  **[A only]** add `session_pane_options.py lives in lib/` to Test 7; **[B]**
  leave Test 7 unchanged.

### 3. Stale pointers (bullet 3)
Repoint to `lib/agent_prompt_patterns.py` / `lib/ansi_strip.py`, and
`prompt_patterns.<attr>` module references to `agent_prompt_patterns.<attr>`.
Fix the relative link targets to `../../.aitask-scripts/lib/…`. Keep a mention
only when it is intentionally historical, or when it names the alias exactly
as the surrounding code imports it (`monitor_core.py:378`'s
``prompt_patterns.scope_patterns``, since monitor_core does
`from .prompt_patterns import`).
- `aidocs/framework/monitor_idle_and_prompt_detection.md:9, 38 (heading
  "When to edit `agent_prompt_patterns.py`"; no inbound anchors found), 41,
  107 (`agent_prompt_patterns.CLAUDE_PERMISSION_HEADER_RE`), 189`. The
  `prompt_patterns=` ctor-parameter mentions (338+) stay.
- `aidocs/framework/shadow_agent.md`: 298, 1698, 1699, 1705, 1970, 1991, 1998,
  2019, 2030 and 2071. They state where detection lives now, including "the fix
  belongs in `prompt_patterns.py`", so they are current-state, not history.
  **Deferred while the file holds t2524_1's hunk.** Re-check with gate step 1
  at edit time. If it is clean by then (t2524_1 committed), do it here.
  Otherwise **carry-over**: after the Step 8 commit, create
  `repoint_shadow_agent_doc_to_lib_prompt_patterns` (bug, low effort,
  `depends: [2524_1]`, so it surfaces once t2524_1 lands and the file can be
  path-committed). Its body lists every line above with its target, plus the
  widened verification grep. Also send one `/aitask-note 2524_1 --from 2577`
  saying that a follow-up will edit `shadow_agent.md` after it lands, so it is
  not surprised by the dependency.
- `.aitask-scripts/lib/workflow_phase.py:260`,
  `.aitask-scripts/monitor/monitor_core.py:272`
Expected hits that remain: the shim docstrings in `lib/agent_prompt_patterns.py`
and `lib/ansi_strip.py`, the tests (`test_ansi_utils.py`,
`test_monitor_lib_alias_shims.py`, `test_no_lib_to_tui_import.sh` header,
`test_workflow_phase_standalone.sh`), and the historical
`monitor/tmux_monitor.py:42`.

## Files
(`shadow_agent.md` only if it is clean at edit time; see step 3.)
`monitor/frozen_fleet_dialog.py`, `monitor/monitor_core.py`,
`lib/session_pane_options.py` (new), `lib/agent_reopen.py`,
`lib/agent_restore.py`, `lib/agent_frozen_ops.py`, `lib/agent_freeze.py`
(**path A only** — see the group preflight),
`lib/workflow_phase.py`, `tests/test_no_lib_to_tui_import.sh`,
`aidocs/framework/monitor_idle_and_prompt_detection.md`,
`aidocs/framework/shadow_agent.md`. No website pages.

## Verification
- `bash tests/test_no_lib_to_tui_import.sh`: all pass, including new controls
  (e)–(h) (**[B]**: (f)–(h)). On path A, control (e) is the pre-fix control:
  it re-creates the old reopen import in a scratch copy rather than reverting
  the shared tree. On path B, the pre-fix control is a scratch tree with
  `section_viewer.py`'s allowlist entry removed → flagged.
- `~/.aitask/venv/bin/python -m pytest tests/test_textual_markup_colours.py -q`
  passes (it failed at HEAD).
- `bash tests/test_agent_sessions_stamp.sh`,
  `bash tests/run_all_python_tests.sh --test-dir` is not per-file, so run
  `~/.aitask/venv/bin/python -m pytest tests/test_monitor_lib_alias_shims.py -q`, plus the freeze/reopen/restore/frozen-ops/probe test
  files (`ls tests | grep -E 'agent_(freeze|reopen|restore|frozen)|frozen_fleet|pane_state_probe'`,
  each run individually).
- Import smoke: `python3 -c` importing `agent_reopen`, `agent_restore`,
  `agent_freeze`, `agent_frozen_ops` and `monitor.monitor_core`.
  **[A only]** also assert
  `monitor_core.FROZEN_OPTION is session_pane_options.FROZEN_OPTION`, and that
  `agent_reopen` / `agent_restore` no longer reference `monitor`.
  **[B]** no new-module assertions. Instead, verify that t2577 added nothing to
  the deferred move, **against the saved baseline rather than against HEAD**
  (a group file is dirty by definition on path B):
  - this session made no edit to any group file or to the new path;
  - per group file, regenerate `git diff HEAD -- <file>` and `cmp` it with its
    baseline patch (with HEAD unchanged). Identical → untouched. Different →
    another session is still working in the file, which is not a t2577 fault.
    Read the delta and confirm it contains no constant-move change (no
    `session_pane_options` import, no moved `*_OPTION` definitions), then
    report it;
  - the new path's state matches its baseline (absent stays absent; if
    present, the same sha and porcelain line);
  - after the commit, `git show --name-only <sha>` lists none of the group files
    and not the new path.
- Widened sweep (basenames and module references, not just `monitor/` paths):
  `git grep -nE '(^|[^_a-z])(prompt_patterns|ansi_utils)(\.py|\.[a-zA-Z_]+)' -- . ':!aitasks' ':!aiplans'`,
  excluding `agent_prompt_patterns` and the two shim files. Classify every hit
  as fixed, shim/test, historical, alias-as-imported, or deferred to the
  carry-over task. None may be unclassified.
- `shellcheck tests/test_no_lib_to_tui_import.sh`.
- Full `bash tests/run_all_python_tests.sh`, reading only the last verdict line.

## Step 9
Post-implementation: commit code by path (`bug: … (t2577)`) plus the plan via
`aitask_task_commit.sh`, then archive per task-workflow Step 9. The
`risk_evaluated` gate is recorded by the Step-9 orchestrator.

## Risk

### Code-health risk: low
- A concurrent session can edit or commit a shared file (`monitor_core.py`,
  the aidocs, lib engine modules) between planning and my commit. A path-scoped
  commit would then publish its work, or its commit would take mine.
  `shadow_agent.md` already shows this (t2524_1) · severity: high · → mitigation:
  inline pre-phase shared_file_dirty_gate
- The constant move changes where five names are defined. The re-export keeps
  every `monitor_core.X` reader working, and the new module has no imports (no
  cycle) · severity: low · → mitigation: covered by the import-smoke
  verification

### Goal-achievement risk: low
- Part of bullet 3 (`shadow_agent.md`) may land in a carry-over task rather
  than here, because t2524_1 holds the file · severity: low · → mitigation:
  carry-over task with `depends: [2524_1]` (step 3), plus the widened sweep
  classifying every remaining hit

### Planned mitigations
- timing: pre-phase | name: shared_file_dirty_gate | type: chore | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: concurrent session editing/committing a shared file before my commit | desc: clean-vs-HEAD check before each file's first edit; snapshot my own patch after implementation and cmp it (plus HEAD) right before the Step 8 commit; any mismatch → commit nothing and ask; a dirty file defers its dependent step set as a unit to an explicit carry-over task

## Post-Review Changes

### Change Request 1 (2026-12-21 10:00)
- **Requested by user:** `TUI_PACKAGES` in `tests/test_no_lib_to_tui_import.sh` omitted `sitrep_tui`, so a lib module importing `sitrep_tui.sitrep_tui_app` passed the AST scan unflagged (the user's report, which I confirmed). Add it and cover it with a negative control.
- **Changes made:** Added `sitrep_tui` to `TUI_PACKAGES` (which feeds both `scan_dir` and the Test 8 AST ban list). Added control (f2): a scratch module importing `SitrepTuiApp` from `sitrep_tui.sitrep_tui_app` → `OFFENDERS:rogue.py:sitrep_tui.sitrep_tui_app`. Checked every other `.aitask-scripts/*/` directory missing from the list: `aitask_questions`, `screen_recording`, `live_delivery`, `relations`, `ci_templates` and `skill_templates` have no Textual imports (helper/data dirs, not TUI layers), so `sitrep_tui` was the only gap. Pre-fix control: a copy of the test without `sitrep_tui` fails exactly the new assertion (26/27). The real test passes 27/27, and shellcheck is clean apart from the pre-existing SC1091 info.
- **Files affected:** `tests/test_no_lib_to_tui_import.sh`

## Final Implementation Notes
- **Actual work done:** All three bullets, except the `shadow_agent.md` part of bullet 3.
  - Bullet 1: `frozen_fleet_dialog.py` `gone` style → `bold #1e90ff`, which fixes `test_textual_markup_colours.py`.
  - Bullet 2, **path A** (the group preflight found `monitor_core.py` and the four lib importers clean and the new path absent):
    - New `lib/session_pane_options.py` holds the five session-store pane options, re-exported from `monitor_core`.
    - `agent_reopen.py` and `agent_restore.py` no longer import `monitor`.
    - `agent_frozen_ops.py` and `agent_freeze.py` keep only their engine imports.
    - Test 8 of `tests/test_no_lib_to_tui_import.sh` scans every `lib/*.py`, with an exact `<file>:<module>` `AST_ALLOWLIST` of four entries (freeze, frozen_ops, pane_state_probe → `monitor.monitor_core`; section_viewer → `brainstorm.brainstorm_sections`). A stale entry fails. It has controls (a)–(h) plus (f2), and Test 7 asserts that `session_pane_options.py` lives in lib/.
  - Bullet 3: pointers repointed in `monitor_idle_and_prompt_detection.md` (lines 9, 38 heading, 41, 107, 189), `lib/workflow_phase.py:260` and `monitor/monitor_core.py:272`.
- **Deviations from plan:**
  - `agent_freeze.py` imports `kill_bound_helpers` straight from `lib/helper_panes.py`. It is the same object `monitor_core` re-exports, so only `PaneCategory` and `TmuxMonitor` still come from monitor_core.
  - Test 8's control (d) uses a dangling symlink inside a scratch lib dir instead of a named missing file, because the scanner now globs a directory rather than taking a file list.
  - Post-review: `sitrep_tui` was added to `TUI_PACKAGES` (Change Request 1).
- **Issues encountered:**
  - `aidocs/framework/shadow_agent.md` was still dirty with t2524_1's uncommitted plain-words paragraph at edit time, so per the gate its 10 stale mentions (298, 1698, 1699, 1705, 1970, 1991, 1998, 2019, 2030, 2071) were **not edited** and go to a carry-over task that depends on t2524_1.
  - HEAD advanced twice during the work (t2569, the v0.45.0 release, t2548), and none of those commits touched this task's files.
  - The full Python suite reported failures that all trace to the environment:
    - an empty stray `/tmp/.git` directory (created 2026-12-18 13:04 by something else; left in place) makes `repick_context.check_store_root` read any `/tmp` store as in-repo, which fails `test_agent_restore.py::TestHandoffPrivacyAudit::test_control_a_…`. It passes with `TMPDIR` outside `/tmp`.
    - that workaround placed sandboxes under `$HOME`, which contains `.claude`, and the shadow_q harness refuses those by design (`test_shadow_q_harness.py`, `test_shadow_rule_apply.py`, `test_plain_words_store.py`, `test_sitrep_tui_app.py`). All 339 pass with the default `TMPDIR`.
    - `test_screenshots_session_live.py` passes alone (52/52).
- **Key decisions:**
  - Repaid only the constants-only reach-ups. The remaining four depend on monitor_core's engine (`TmuxMonitor`, the pane classifier), or on brainstorm's parser together with its schemas, so they are allowlisted with reasons rather than moved.
  - Mentions that name the alias exactly as their module imports it (`monitor_core.py:378`, `tests/test_prompt_detection.py:442`, `tests/test_workflow_phase_standalone.sh:126`) stay as they are, as do the shim docstrings, the shim tests and the historical `monitor/tmux_monitor.py:42`.
- **Documentation review:** `aidocs/framework/monitor_idle_and_prompt_detection.md` came out level=findings:1, prose=findings:2, reader=not-run(untagged), claims=ok, all three findings left as is:
  - no `depth` field: no aidocs/framework page carries one;
  - em dash connectors: pre-existing, and the edits are path-only;
  - bold emphasis in running text: pre-existing, and the edits are path-only.
- **Upstream defects identified:** None
