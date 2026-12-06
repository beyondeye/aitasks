---
Task: t2426_monitor_sibling_lookup_skip_undecodable_child.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2426 — undecodable / unparseable task files never abort the monitor or the dependency scan

## Context

t2414 moved the monitor's sibling scans into `.aitask-scripts/lib/task_siblings.py`.
The sitrep path (`scan_children`, `tolerant=True`) skips bad child files. The
monitor path (`ready_siblings`, `tolerant=False`) raises `UnicodeDecodeError`
on a non-UTF-8 child, and passes on whatever `parse_frontmatter` raises. One
bad sibling file therefore aborts the monitor's, minimonitor's and applink's
next-sibling actions, and none of those catch the exception.

Two review rounds and scratch-fixture repros widened the defect to the same
class of failure on four more paths. All four are confirmed:

1. **Dependency hint.** `find_ready_siblings` → `blocking_siblings` →
   `LocalDepResolver.facts()` → `_facts_from_text()` → `parse_frontmatter`
   raises `ParserError` when a valid Ready sibling depends on a malformed-YAML
   sibling. A non-UTF-8 dependency is already unresolvable, which came from
   t2379.
2. **Current task in the picker.** Every entry point calls
   `TaskInfoCache.get_task_info` first, and `_resolve` raises on a corrupt
   current-task file. Returning `None` instead would be wrong: the launch
   paths and `NextSiblingDialog` treat `None` / `"Done"` as finished, and
   **kill the live pane**.
3. **Desktop refresh/render.** `monitor_app._compute_completed_panes`,
   `minimonitor_app._compute_completed_panes` and card rendering call
   `get_task_info` on every tick, with no handler. A corrupt live child's
   file crashes the refresh.
4. **Dependency scan (`ait ls`).** `dep_resolution.scan` → `classify_text`
   parses each task's *own* frontmatter. A malformed task file that has a
   `depends:` key raises `ParserError`, the scan dies without `SCAN_OK`, and
   `ait ls` reports every task as unverified.

Intended outcome: a bad task file affects only itself. Every caller of
`get_task_info` gets an explicit **Unreadable** task. It is never `None`,
never `Done`, and never an exception. The sibling scan skips bad files. A
dependency on a bad file is an unresolved blocker hint. The scan isolates a bad
file as one `UNVERIFIED` row and still ends with `SCAN_OK`.

## Implementation

1. **`.aitask-scripts/lib/task_siblings.py`**: one tolerant scan
   - `_scan(tasks_dir, parent, *, exclude=None)`: remove `tolerant`. It always
     skips `UnicodeDecodeError` → `"undecodable"`, and a parse exception or
     non-dict metadata → `"unparseable"`. It uses the new
     `dep_resolution.parse_frontmatter_checked` from step 2, so the two
     modules share one definition of "unparseable".
   - `scan_children` → `_scan(tasks_dir, parent)`.
   - `ready_siblings(tasks_dir, task_id)`: remove `exclude_before_read`.
     Always exclude the caller before reading it, and drop the post-filter.
   - Docstrings (module header, `ready_siblings`, `Scan`): both consumers
     share the tolerant scan, the monitor ignores `skipped`, and bad files are
     left out (t2426).

2. **`.aitask-scripts/lib/dep_resolution.py`**: malformed frontmatter is
   per-file and fails closed
   - `class FrontmatterError(ValueError)`.
   - `parse_frontmatter_checked(text)` returns `parse_frontmatter(text)`
     (`None` = no frontmatter). It raises `FrontmatterError` when parsing
     raises (any `Exception`) or when the metadata is not a dict.
   - `_facts_from_text` and `lookup()` call it and map `FrontmatterError` to
     their existing `None` / `UNREADABLE "unparseable frontmatter"` results.
     That makes a malformed dependency unresolvable, and the dependency still
     blocks: the YAML twin of t2379. `prime()` inherits this, so the scan's
     priming caches `None` facts for that file.
   - `classify_text` uses it and lets `FrontmatterError` propagate. **Once the
     `may_have_depends` prefilter has selected the file**, a `None` parse (no
     frontmatter, or a truncated block whose `depends: [1]` line the
     prefilter saw) also raises `FrontmatterError("no usable frontmatter")`
     instead of returning `[]`. Today that case lists a dependent task as
     Ready.
   - `scan()`: add `FrontmatterError` to the per-file `except OSError` around
     prime/classify → `unverified(path, exc)` and `continue`. The scan still
     writes `SCAN_OK`. Dependents of the bad file get their own blocking row,
     because the facts are `None` → UNRESOLVABLE. Update the `scan()`
     docstring.

3. **`.aitask-scripts/monitor/monitor_core.py`**: an Unreadable `TaskInfo`,
   never an exception or `None`
   - `UNREADABLE_TASK_STATUS = "Unreadable"`. Add a new `TaskInfo` field,
     `unreadable: bool = False`, defaulted so the hand-built test stubs keep
     working.
   - `_resolve`: **only absence is `None`**. A missing file means the glob
     found nothing, or the read raised `FileNotFoundError` (the archive-move
     race; the negative-entry retry then finds the archived copy, as
     `test_archive_move_reresolves_to_archived` pins). In every other case
     where the file was **found but its metadata cannot be used**, `_resolve`
     returns the Unreadable sentinel:
     - any other `OSError` on read (permission, I/O);
     - `UnicodeDecodeError`;
     - `parse_frontmatter_checked` returning `None` (no frontmatter, or a
       truncated block: an opening `---` with no closing delimiter, the
       review's repro);
     - `FrontmatterError` (YAML error, or metadata that is not a dict).

     The sentinel is `TaskInfo(task_id, task_file, title=<stem-derived title>,
     priority="", effort="", issue_type="", status=UNREADABLE_TASK_STATUS,
     body="", plan_content=None, task_file_abs, depends=[],
     depends_malformed=True, unreadable=True, file_identity=None)`.
     - `depends_malformed=True` makes the pick-by-number blocker check fail
       closed.
     - `file_identity=None` is deliberate. `get_task_info` never serves a
       `None`-identity entry from cache (its `is not None` guard), so **every
       lookup re-resolves an Unreadable task**. A repair that does not change
       mtime or size (a `chmod`, a transient I/O error clearing) is therefore
       seen on the next call. The cost is one glob + read per lookup, only
       for corrupt files (rare). A transiently half-written file reads
       Unreadable until the write finishes, which is the safe direction.
     - Build it in one small helper, `_unreadable_info(task_id, task_path,
       root, identity, reason)`, so every branch fills it the same way.
   - Why this is safe for every consumer, checked against the code:
     - `is_task_completed` is `False` for this status (or `True` only via an
       `/archived/` path, which is unchanged), so the refresh never marks a
       live corrupt pane done.
     - `GateSummaryCache._entry_for` re-reads only when the body has gate
       markers, and `body` is `""`.
     - The pick-by-number dialog (`status != "Ready"`) warns.
     - The applink `current.status` is `"Unreadable"`.
   - **One shared kill rule in which Unreadable wins.** Today three sites
     close the pane for a parent id **whatever its status**:
     `NextSiblingDialog.compose` (`will_kill`), `monitor_app._launch_pick_for_sibling`
     and `minimonitor_app._launch_pick_for_own`. Add to `monitor_core`:
     ```python
     def closes_current_pane(task_id: str, status: str | None) -> bool:
         """Whether picking a sibling closes the current agent's pane.
         status None = task file absent (archived). Unreadable wins over every
         other rule: a corrupt file proves nothing about the task being finished."""
         if status == UNREADABLE_TASK_STATUS:
             return False
         return "_" not in task_id or status is None or status == "Done"
     ```
     - The launch sites call it with `current_info.status if current_info
       else None`.
     - `NextSiblingDialog.compose` calls it with `self._current_status`. Its
       callers already pass `"Done"` for an absent task, so the dialog and the
       launch agree. Import it through `monitor_shared` beside the
       `is_task_completed` re-export.
     - Parent and child behaviour is otherwise byte-identical, as the existing
       launch-site tests pin.
   - `find_next_sibling`: drop the `exclude_before_read=True` kwarg.
     Docstrings name the undecodable/unparseable skip and the Unreadable
     status.

4. **Docs**: `aidocs/applink/monitor_port_design.md` (the `NextSiblingDialog`
   row): `current.status` is `Unreadable` when the current task file exists
   but cannot be decoded or parsed, and suggestions are still returned.

5. **Scope of the dependency-scan guarantee** (stated, not widened).
   `classify_text` keeps its `may_have_depends` prefilter: the scan never
   parses a file whose text cannot carry a `depends:` key. So the guarantee
   this task gives `ait ls` is narrow:
   - a task file **the prefilter selects** (a `depends:` line anywhere) whose
     frontmatter is malformed, truncated or missing becomes one `UNVERIFIED`
     row, and the scan still ends with `SCAN_OK`;
   - a malformed **dependency target** is UNRESOLVABLE for its dependents;
   - a malformed file **without** a `depends` key is still not parsed, and is
     listed by its other fields as before. For example, a Ready task with
     broken `labels:` and no `depends` stays Ready.

   Write this in the `scan()` docstring. **Follow-up task** (created after
   implementation, at Step 8): "ait ls: validate every task file's frontmatter
   and surface malformed files". It must weigh the cost of parsing every file,
   which is the t1472 amortization the prefilter exists for. Create it with
   `aitask_create.sh --batch` (type `enhancement`, labels from this task),
   citing this plan's section 5 and the shape (c) probe output.

### Post-phase (risk mitigations)

1. [get_task_info_caller_audit] Run
   `grep -rn "get_task_info(\|\.status\b" .aitask-scripts/monitor .aitask-scripts/applink .aitask-scripts/board --include=*.py`.
   For each `get_task_info` consumer, check how it treats a `TaskInfo` with
   `status == "Unreadable"`, `body == ""`, `depends_malformed=True`. Expected:
   no consumer treats it as finished, Ready, or a kill target, and none
   re-parses the file unguarded. Record the list and the verdict in the plan's
   Final Implementation Notes. Fix any consumer that does any of those things
   in the same change.
2. [ls_malformed_dep_probe] Build a scratch tree under the session scratchpad
   in **both shapes**:
   - (a) `t1_a.md` `status: Ready, depends: [2]` + `t2_b.md`
     `status: [unclosed` (no `depends`);
   - (b) the same, but `t2_b.md` also has `depends: [3]` + `t3_c.md` Ready +
     an unrelated `t4_d.md` with `depends: [3]`.

   - (c) a Ready `t5_e.md` with malformed `labels: [x` and **no** `depends`.

   Run `python3 .aitask-scripts/lib/dep_resolution.py scan <dir>` on each.
   Expected:
   - in (c), **no** row for `t5_e.md`. This is the documented narrow
     guarantee (§5), recorded as the follow-up's evidence;
   - t1 gets a blocking row naming `2`;
   - in (b), `t2_b.md` gets one `UNVERIFIED` row and t4 is decided normally;
   - the last line is `SCAN_OK` in both.

   Also run `./.aitask-scripts/aitask_ls.sh -v 15` against shape (b) via its
   supported task-dir override, if one exists; otherwise the scan output is
   the evidence. Record commands and output verbatim in the Final
   Implementation Notes.

## Tests

- **`tests/test_monitor_sibling_characterization.py`** (the pin):
  - `test_the_calling_child_is_never_opened`: `find_ready_siblings("7_1")` →
    `[("7_2", "Next", [], "")]`.
  - New `test_bad_sibling_files_are_skipped`, with a parent `t7`: a Ready
    caller `t7_1`, an undecodable Ready `t7_2`, a malformed-YAML Ready `t7_3`,
    a good Ready `t7_4`, and a good Ready `t7_5` with `depends: [t7_3, t7_2]`.
    Assert:
    - `find_next_sibling("7_1") == ("7_4", "Four", "")`
    - `find_ready_siblings("7_1") == [("7_4", "Four", [], ""),
      ("7_5", "Five", ["7_3", "7_2"], "")]`. This preserves the malformed
      dependency's blocker hint.
  - New `test_corrupt_current_task_is_unreadable_not_missing`, subTest per
    shape. The shapes are an undecodable file, malformed YAML, a truncated
    block (`---\nstatus: Ready\n` with no closing `---`), no frontmatter at
    all, and (non-root only) a mode-000 file. For each, `get_task_info`
    returns `status == "Unreadable"`, `unreadable`, `depends_malformed`, and
    `is_task_completed(...) is False`. After fixing the file, the next
    `get_task_info` returns the real status. An **absent** id still returns
    `None`.
  - New `test_unreadable_recovers_without_a_rewrite` (non-root): a Ready
    task, `chmod 000`, then `get_task_info` → Unreadable. Restore 0644
    **without touching the content** (mtime and size unchanged; assert
    that). The same cache's next `get_task_info` → `Ready`.
  - New `closes_current_pane` table test: child with `Ready`/`Done`/`None`/
    `Unreadable` → F/T/T/F; parent with `Ready`/`Done`/`None`/`Unreadable` →
    T/T/T/**F**.
- **`tests/test_task_siblings.py`**: `test_undecodable_file_is_skipped` /
  `test_unparseable_file_is_skipped` now expect `ready_siblings(.., "5") ==
  ["5_1"]`, with no kwarg.
- **`tests/test_local_dep_parity.py`**:
  - Malformed-YAML dependency: `lookup` → `UNREADABLE`, `facts` → `None`, and
    `classify(["t400"])[0].blocking`.
  - Scan, shape (b) above: an `UNVERIFIED` row for the malformed file, a
    blocking row for its dependent, the unrelated task decided, and a final
    `SCAN_OK`. Model it on the existing `InvalidUtf8Tests`.
  - Scan, **truncated** input: `t6_f.md` = `---\nstatus: Ready\ndepends: [1]\n`
    with no closing delimiter, next to an unrelated blocked task and an
    unrelated clean task. Expect one `UNVERIFIED` row for `t6_f.md`, the
    unrelated rows unchanged, and the last line `SCAN_OK`.
    `classify_text` on that text raises `FrontmatterError`.
- **Refresh + picker on a corrupt live child**, the review's request. Use the
  real `TaskInfoCache` over a scratch tree whose child `t7_1` (the pane's
  task) is, per variant, invalid UTF-8, malformed YAML, or a **truncated
  frontmatter block**. All variants have a Ready sibling `t7_2`.
  - Monitor (`tests/test_monitor_pick_launch_sites.py` style app stub):
    `_compute_completed_panes()` does not raise and leaves the pane out of the
    set. `action_pick_next_sibling` pushes a `NextSiblingDialog` with status
    `Unreadable` and suggestion `7_2`. `_launch_pick_for_sibling("7_2")` does
    **not** kill the live pane and opens the pick screen.
  - Minimonitor (`tests/test_minimonitor_pick_next_characterization.py`
    style): the same three assertions for `_compute_completed_panes`,
    `action_pick_next_for_own` and `_launch_pick_for_own`.
  - **Parent and child, both sites.** Run each launch site with an Unreadable
    `TaskInfo` for a **child** id and for a **parent** id. Neither kills the
    live pane: in the minimonitor, `_launch_pick` receives
    `kill_pane_id=None` for both; in the monitor, no `kill` is in the log for
    either. A control asserts that a readable parent still closes the pane,
    as today.
  - `NextSiblingDialog`: build it with a parent id and status `Unreadable`.
    `compose` does not render the kill warning. With status `Ready` it does,
    as today.
- **`tests/test_applink_router.sh`**: a stub `get_task_info` returns an
  Unreadable `TaskInfo`. `pick_next_sibling` returns `res` with suggestions
  and `current.status == "Unreadable"`.

## Verification

```bash
for t in test_monitor_sibling_characterization test_task_siblings test_local_dep_parity \
         test_monitor_pick_launch_sites test_minimonitor_pick_next_characterization \
         test_minimonitor_pick_by_number test_task_info_cache_followup_kind test_sitrep_next_sibling; do
  python3 tests/$t.py || echo "FAIL $t"; done
bash tests/test_applink_router.sh
bash tests/test_ls*.sh 2>/dev/null | tail -3        # ait ls consumers of the scan, if present
bash tests/run_all_python_tests.sh 2>&1 | tail -1   # verdict line
grep -rn "exclude_before_read\|tolerant=" .aitask-scripts tests   # expect no hits
```

Step 9 (Post-Implementation): commit the code (`bug: … (t2426)`), then archive
and push through the standard workflow.

## Risk

### Code-health risk: low
- `_resolve` now returns an Unreadable sentinel `TaskInfo` to all ~30 `get_task_info` consumers, where it used to raise. A consumer that assumes a real status or body could misbehave. The known ones were checked (completion, gate summary, kill rule, pick-by-number, applink). · severity: low (residual — addressed by inline post-phase get_task_info_caller_audit) · → mitigation: inline post-phase get_task_info_caller_audit
- `dep_resolution` (`lookup` / `facts` / `scan`) changes from raising on malformed YAML to per-file UNREADABLE / `UNVERIFIED`. That affects `ait ls` and pick dependency checks beyond the monitor. The change fails closed and matches t2379. · severity: low (residual — addressed by inline post-phase ls_malformed_dep_probe) · → mitigation: inline post-phase ls_malformed_dep_probe

### Goal-achievement risk: low
None identified.

### Planned mitigations
- timing: post-phase | name: get_task_info_caller_audit | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — Unreadable sentinel reaches every get_task_info consumer | desc: audit every get_task_info consumer's handling of status Unreadable / empty body / depends_malformed; fix any that treats it as finished, Ready, a kill target, or re-parses unguarded
- timing: post-phase | name: ls_malformed_dep_probe | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — dep_resolution change reaches ait ls / pick dep checks | desc: scratch trees with a malformed dependency with and without its own depends; confirm per-file UNVERIFIED, dependent blocking row, final SCAN_OK

## Final Implementation Notes

- **Actual work done:** as planned.
  - `lib/dep_resolution.py`: added `FrontmatterError` and
    `parse_frontmatter_checked`. `_facts_from_text` / `lookup()` map malformed
    YAML to unresolvable / UNREADABLE. `classify_text` raises for unusable
    frontmatter on a pre-filter-selected file, and `scan()` isolates it as
    `UNVERIFIED` with `SCAN_OK` kept. The docstring states the narrow scope.
  - `lib/task_siblings.py`: one tolerant `_scan` (`tolerant` removed).
    `ready_siblings` always excludes the caller before reading
    (`exclude_before_read` removed).
  - `monitor/monitor_core.py`: `UNREADABLE_TASK_STATUS`, a new
    `TaskInfo.unreadable` field, and `_unreadable_info`, which `_resolve`
    returns for every found-but-unusable file. `file_identity=None`, so every
    lookup re-reads it. Only absence (`FileNotFoundError` / no glob match)
    is `None`. Added `closes_current_pane`, the shared kill rule.
  - `monitor_shared.NextSiblingDialog`, `monitor_app._launch_pick_for_sibling`
    and `minimonitor_app._launch_pick_for_own` use the shared rule.
  - The unused `parse_frontmatter` import was dropped from `monitor_core`.
  - `aidocs/applink/monitor_port_design.md` documents `current.status:
    Unreadable`.
- **Deviations from plan:**
  - `NextSiblingDialog` also renders "Current agent pane will be kept (its
    task file is unreadable)" for an Unreadable current task, so the dialog
    says why nothing closes.
  - `FrontmatterError` messages collapse PyYAML's multi-line caret diagram
    to one line. The scan's stderr diagnostic is single-line, and it surfaced
    multi-line in `ait ls` during the probe.
  - The refresh/picker tests live in a new file,
    `tests/test_monitor_unreadable_current_task.py`, which uses the real
    `TaskInfoCache` on a minimal host. The existing launch-site files keep
    their fake caches. The dialog warning tests are in
    `tests/test_monitor_sibling_row_render.py` (rendered screen).
- **Issues encountered:** `tests/test_no_lib_to_tui_import.sh` fails on
  `lib/shadow_approval.py`. That is an untracked file from a concurrent
  session, present before this task started, not part of this change.
- **Pre-fix control:** the new `test_monitor_unreadable_current_task.py`
  ran against `git archive HEAD .aitask-scripts` in a scratch dir, with only
  the constant import stubbed. All 12 corrupt-shape subtests failed:
  `UnicodeDecodeError` ×4 and `ParserError` ×4 raised, `'Done' !=
  'Unreadable'` ×2 for the truncated child, and a kill of the live pane ×2
  for the truncated parent. Both readable-parent controls passed.
- **Key decisions:**
  - Only absence is `None`. Every found-but-unusable file, and every directory
    that cannot be listed, is the `Unreadable` sentinel. It is never `Done`, it
    is never cached (`file_identity=None`), and it never has a resolved path
    when no file resolved, so `is_task_completed` cannot read an `archived/`
    directory as finished.
  - One kill rule, `closes_current_pane`, in which `Unreadable` wins over the
    parent rule. The dialog's warning is a promise. Both apps capture
    `may_close` when the dialog opens and carry it, with the dialog's pane and
    task, through both routes, and a kept pane stays kept. Where the close
    happens later than the choice (the minimonitor, after its launch dialog),
    the close conditions are checked again at that moment through a live tmux
    read and a fresh file read, and the earlier decision stays a veto. `p`'s
    ticked-box kill is unchanged.
  - The checked parser (`parse_frontmatter(require_mapping=True)`) accepts
    `None` only for a blank or comment-only block. Every other non-mapping,
    falsey ones and explicit `null` / `~` included, is unparseable.
  - `ait ls`'s guarantee is kept narrow (plan §5). The prefilter still skips
    files with no `depends:` line, so the cost of parsing every file is left to
    a follow-up task.
- **Documentation review:**
  - `website/content/docs/tuis/monitor/how-to.md`: level=ok, prose=ok,
    reader=not-run(not-beginner), claims=ok. Re-reviewed under the guide edit
    another session made mid-task; the new "state a guarantee only as far as
    the code gives it" rule was checked against every route into both launch
    paths.
  - `aidocs/applink/monitor_port_design.md`: level=findings:1, prose=ok,
    reader=not-run(untagged), claims=ok. Finding "the page sets no `depth`
    field" was left as is, because `aidocs/` is outside the site's reader-level
    model.
  - No page was deleted or renamed.
- **Upstream defects identified:**
  - `tests/test_shadow_disposition_surfaces.py` SITES — the anchor `### Review the implementation` in `website/content/docs/workflows/shadow-agent.md` matches 0 lines after a heading rename. The test fails on HEAD.
  - `.aitask-scripts/monitor/minimonitor_app.py:4085` — `_publish_filter_loop` runs `set-option -s` with no `-t`, which `tests/test_control_routed_explicit_targets.py` flags. It fails on HEAD and is not in this task's diff.
  - `.aitask-scripts/lib/doc_review_record.py` (and `aitask_skill_verify.sh`, which another session has dirty) — they write under `aitasks/metadata` but are not classified in `tests/test_metadata_writer_inventory.py`. The test fails on HEAD.
  - `tests/run_all_python_tests.sh` (pytest-xdist lane) — after worker gw0 crashed ("node down: Not properly terminated" during `test_sitrep_request_delivery.py::PrecheckTests`), the run stalled at 99% for over an hour with idle workers and never reached the serial carve-out. Observed once, under load.

### Post-phase mitigation evidence

**[get_task_info_caller_audit]** `grep -rn "get_task_info(" .aitask-scripts --include=*.py`
found 31 call sites in `monitor_app` ×10, `minimonitor_app` ×15,
`status_server` ×1, `applink/pusher` ×1, `applink/router` ×3 and
`frozenagent_app` ×1. Verdict for each consumer kind, handling a `TaskInfo`
with status `Unreadable`, an empty body and `depends_malformed`:

| Consumer | Handling of the sentinel |
|---|---|
| completion (`_compute_completed_panes` ×2, `status_server`) | `is_task_completed` → False |
| card / title rows, `TaskDetailDialog`, `KillConfirmDialog`, `RestartConfirmDialog`, applink pusher/router/`task_detail`, `frozenagent` | display only. `RestartConfirmDialog` warns "status is not Ready" |
| phase (`phase_for` / `_phase_for_snap`) | `phase_from_ledger_text("")` → `UNKNOWN` |
| gate summary | `has_gate_markers("")` False, so no re-read of the file |
| pick-by-number (minimonitor 4939) | `blocking_dependencies` fails closed via `depends_malformed`; status ≠ Ready warns. The own-kill checkbox is the user's choice, labelled with the status |
| sibling launch kill | `closes_current_pane` → False |

No consumer treats it as finished, Ready or a kill target, and none re-parses
the file unguarded. No fix was needed.

**[ls_malformed_dep_probe]** Scratch trees, run with
`python3 .aitask-scripts/lib/dep_resolution.py scan <tree>/aitasks`. The
stderr diagnostic is elided (now one line).

```
### (a) t1 depends [2]; t2 = `status: [unclosed` (no depends)
<tree>/a/aitasks/t1_a.md	2 (UNRESOLVED)
SCAN_OK
### (b) as (a) but t2 also `depends: [3]`; t3 Ready; t4 depends [3]
<tree>/b/aitasks/t1_a.md	2 (UNRESOLVED)
UNVERIFIED	<tree>/b/aitasks/t2_b.md
<tree>/b/aitasks/t4_d.md	3
SCAN_OK
### (c) t5 Ready with `labels: [x`, no depends; t6 clean
SCAN_OK
```

`ait ls` on (b), run with `cd <tree>/b && TASK_DIR=aitasks aitask_ls.sh -v -s all --all-levels 99`:

```
t3_c.md [Status: Ready, ...]
t1_a.md [Status: Blocked (by 2 (UNRESOLVED)), ...]
t2_b.md [Status: Blocked (by 3) [unverified], ...]
t4_d.md [Status: Blocked (by 3), ...]
```

On (c), `t5_e.md [Status: Ready, ...]`: this is the documented narrow
guarantee (§5) and the evidence for the follow-up task.

## Post-Review Changes

### Change Request 1 (2026-12-06)
- **Requested by user:** the user asked to verify four review concerns and, where valid, address them. All four were verified as valid:
  1. The "kept" promise was reversible. Both launch callbacks re-read the task, so repairing a truncated parent between the dialog and the pick closed the pane. This affected both monitors and both routes, direct and chooser.
  2. `parse_frontmatter` applies `yaml.load(...) or {}`, so `[]`, `false`, `0` and `''` became `{}`. That gives a blank status, and the parent rule then closed the pane.
  3. An unlistable task directory read as absence. `Path.is_dir`/`glob` swallow the error, so a parent lookup returned `None` while its children were still found.
  4. The how-to page for monitor `n` does not state the unreadable-file exception.
- **Changes made:**
  1. The two actions compute `may_close = closes_current_pane(...)` when the dialog is shown, which is the dialog's own warning. They pass it through `_on_next_sibling_result` / `_on_own_next_result` and the chooser's `_on_picked` to `_launch_pick_for_sibling(..., may_close=)` / `_launch_pick_for_own(..., may_close=)`. Those close only when `may_close and closes_current_pane(<re-read>)`, so the act never exceeds what the dialog promised. The default `True` keeps the behaviour of direct callers.
  2. `task_yaml.parse_frontmatter` gained the keyword-only `require_mapping=False` option. It checks the raw YAML value before the `or {}` default. `parse_frontmatter_checked` passes `True`. An empty block (YAML `null`) or `{}` is still `{}`. No other caller changes.
  3. A new `monitor_core._list_task_matches` uses `os.listdir` + `fnmatchcase`. A directory that does not exist gives `[]`. Any other `OSError` gives `None`, and `_resolve` then returns the Unreadable sentinel (title "(task directory unreadable)") instead of `None`.
  4. Disposition is follow-up through the owning task. That page is being rewritten by t2258_5 (monitor/minimonitor docs audit), which has uncommitted edits in it and sent this task a note about this exact rule. After this commit lands, the exact rule goes to t2258_5 via `/aitask-note`, rather than this task editing a page another live session owns. The applink design doc now also names the non-mapping and unlistable-directory cases.
- **Tests:**
  - `test_monitor_unreadable_current_task.py` now has falsey shapes (`[]`, `false`) in every parent/child subtest. It also has a repair-between-display-and-pick test per app, for each route (`pick`, `choose`), plus a control showing a close promise still closes through the dialog. It also tests an unlistable `aitasks/` (parent) and `aitasks/t7` (child).
  - `test_local_dep_parity.py` pins the checked parser: falsey and non-mapping blocks raise, and empty, `{}` or comment-only blocks are `{}`.
  - Mutants run in a scratch copy, each reverting one fix: promise → 4 failures (both apps × both routes); falsey → 8 failures; listing → 3 failures. Each is caught only by its own tests.
- **Files affected:** `.aitask-scripts/lib/task_yaml.py`, `.aitask-scripts/lib/dep_resolution.py`, `.aitask-scripts/monitor/monitor_core.py`, `.aitask-scripts/monitor/monitor_app.py`, `.aitask-scripts/monitor/minimonitor_app.py`, `aidocs/applink/monitor_port_design.md`, `tests/test_monitor_unreadable_current_task.py`, `tests/test_local_dep_parity.py`.
- **Concern resolutions:** for 4, the planned note to t2258_5 was overtaken because t2258_5 was archived. Change Request 2 fixes the page in this task instead. The applink design doc was updated in place, with claims re-verified (review re-stamped).

### Change Request 2 (2026-12-06)
- **Requested by user:** the user asked to verify four more concerns, and all were verified as valid:
  1. The full monitor's callbacks resolved the pane from `_focused_pane_id` at choice time. After a real `_maybe_auto_switch` to another agent, choosing closed THAT agent's pane.
  2. The unlistable-directory sentinel put the directory in `task_file_abs`. `is_task_completed` reads any `/archived/` path as finished, so an unlistable `aitasks/archived/t7` made the task complete.
  3. Explicit `null` / `~` blocks load as `None`, which the strict check exempted, so they became `{}`.
  4. t2258_5 was archived, so the how-to correction had no owner.
- **Changes made:**
  1. `action_pick_next_sibling` binds `pane_id` and `task_id` along with `may_close` into the callback. `_on_next_sibling_result` and `_launch_pick_for_sibling` take them as keyword arguments on both the direct route and the chooser route. The chooser lists siblings of the bound task. The launch revalidates the bound pane: if it is gone, nothing launches; if it no longer holds the task, it is not closed. A successful kill clears focus only when focus is still on that pane. When the arguments are absent (direct callers), the code falls back to the focused pane as before.
     - Revalidation uses the new `monitor_core.pane_still_holds_task`, which reads the pane's window name NOW. `TaskInfoCache.get_task_id_for_pane` caches by pane id and cannot see a renamed window.
     - Minimonitor's `_launch_pick_for_own` now applies the same revalidation.
  2. `_unreadable_info(task_id, root, *, task_path=None, title=None, detail="")`: only a resolved file fills `task_file` / `task_file_abs`. The new `TaskInfo.unreadable_detail` carries the reason (for example `cannot list aitasks/archived/t7: Permission denied`). `_list_task_matches` raises `OSError` for an unlistable directory, and `_resolve` builds the detail from it. A corrupt file that does resolve under `archived/` still counts as completed.
  3. `parse_frontmatter(require_mapping=True)` accepts `None` only when the block holds nothing but blank or comment lines (`_is_empty_yaml_block`). An explicit `null` / `~` raises `frontmatter is a null, not a mapping`.
  4. `website/content/docs/tuis/monitor/how-to.md` (the next-sibling section) now has one added paragraph. It says:
     - the dialog warns when the pane will close, and monitor never closes a pane the dialog did not warn about;
     - an unreadable task file (damaged, or in a folder that cannot be listed) keeps the pane, also for a parent;
     - the choice applies to the agent the dialog was opened for, even after a focus move.

     The minimonitor pages do not describe the close rule, so they needed nothing. `check_links.py --build`: SWEEP PASSED.
- **Tests:**
  - `test_monitor_unreadable_current_task.py` covers each fix:
    - `null`/`~` shapes;
    - a focus-switch regression driven by the REAL `_maybe_auto_switch`, on both routes. It asserts the dialog's pane `%7` is closed, the newly focused `%8` is not, and focus is untouched;
    - a bound pane renamed to another task is not closed (both apps);
    - an unlistable `archived/t7` is neither completed nor in `_compute_completed_panes`, with a control showing a resolved corrupt archived file is still completed.
  - `test_local_dep_parity.py` adds `null`, `~` and a comment-then-null block.
  - `test_minimonitor_pick_next_characterization.py`: the fixture pane's window name now matches the task it is launched for (`agent-pick-<task_id>`). The old fixture paired window `agent-pick-1` with task `123_4`, which the app cannot produce, since it derives the task from that name.
  - Mutants, each reverting one fix: focus binding gives 3 failures, archived path 1, null 8, holds-task 2.
- **Files affected:** `.aitask-scripts/lib/task_yaml.py`, `.aitask-scripts/monitor/monitor_core.py`, `.aitask-scripts/monitor/monitor_shared.py`, `.aitask-scripts/monitor/monitor_app.py`, `.aitask-scripts/monitor/minimonitor_app.py`, `website/content/docs/tuis/monitor/how-to.md`, `tests/test_monitor_unreadable_current_task.py`, `tests/test_local_dep_parity.py`, `tests/test_minimonitor_pick_next_characterization.py`.
- **Concern resolutions:** 4 is fixed on `website/content/docs/tuis/monitor/how-to.md` (level ok, prose ok, reader not-run(not-beginner), claims ok). The applink design doc's claims were re-checked against the changed `monitor_core.py` (claims ok).

### Change Request 3 (2026-12-06)
- **Requested by user:** the user asked to verify one more concern (high, blocking), and it was verified as valid. The minimonitor closes the outgoing pane only after its launch dialog is confirmed. `_launch_pick_for_own` checked the pane's task and the file's status before that dialog opened, then passed only `kill_pane_id` on. At confirmation, `_launch_pick` checked only liveness. So a window renamed from t7 to t9, or t7's file truncated, while the launch dialog was open, still produced a kill. The full monitor is not affected: it closes the pane at the choice, before its launch dialog opens.
- **Changes made:**
  1. `_launch_pick` takes an optional `close_check` callback. After a successful launch and before the liveness check, it calls the callback. A returned warning is shown (`markup=False`) and nothing is killed.
  2. Only `n` passes a `close_check`, and only when `should_kill` was true before the dialog opened, so that earlier decision stays a veto: a pane kept then is kept now. `p` passes none, so its kill is still the box the user ticked (pinned by a new test).
  3. The new `MiniMonitorApp._sibling_close_veto(pane_id, task_id, sess)` re-checks both conditions at kill time:
     - the pane's window still names `task_id`, read live from tmux;
     - `closes_current_pane` still holds for the task file as it reads now. An `Unreadable` file keeps the pane.

     Anything it cannot prove keeps the pane.
  4. The new `TmuxMonitor.get_pane_window_name_sync(pane_id)` runs `display-message -p -t <pane> "#{pane_id}\t#{window_name}"` through the `tmux_run` gateway. It returns a name only when tmux echoes the pane id back. A real tmux 3.8 probe showed that a pane that is gone answers exit 0 with `\t`, and the echo check rejects that.
- **Tests:**
  - `test_monitor_unreadable_current_task.py`:
    - the new `MiniMonitorKillTimeRecheckTests` drives the REAL `_launch_pick` and `_sibling_close_veto` on both routes: a control (unchanged pane closed), a rename between opening and confirming the launch dialog, every corrupt shape written between opening and confirming, a pane gone, and the kept promise still a veto after a repair;
    - the new `LiveWindowNameReadTests` covers the real reader over a scripted gateway, including the missing-pane answer.
  - `test_minimonitor_pick_by_number.py`: `test_p_kill_is_the_ticked_box_not_ns_task_recheck`.
  - The fakes in this file and `test_minimonitor_pick_next_characterization.py` answer the new read, by default with the snapshot's window name.
  - Mutant: `_sibling_close_veto` returning `None` gives 17 failures (14 damage subtests, 2 renames, the gone pane); the control and the veto test still pass.
- **Files affected:** `.aitask-scripts/monitor/minimonitor_app.py`, `.aitask-scripts/monitor/monitor_core.py`, `tests/test_monitor_unreadable_current_task.py`, `tests/test_minimonitor_pick_by_number.py`, `tests/test_minimonitor_pick_next_characterization.py`.
- **Docs:** no page describes `n`'s close rule in the minimonitor, so none changed. The two pages' claims were re-checked against the changed files (claims ok on both).

### Change Request 4 (2026-12-06)
- **Requested by user:** the user asked to verify one more concern (high, blocking), and it was verified as valid. The apps hold a `MonitorClient`, which in SERVER mode delegates only the names in `status_client.GATEWAY_NAMES`. `get_pane_window_name_sync` was not in that set, so in SERVER mode the kill-time veto raised `AttributeError` after the sibling had launched, with the close left undecided. `tests/test_monitor_client_surface.py` failed on exactly this name: `{'get_pane_window_name_sync': ['monitor/minimonitor_app.py']}`.
- **Changes made:** `get_pane_window_name_sync` was added to `GATEWAY_NAMES`, beside its twin `get_pane_option_sync`. No doc lists these names.
- **Tests:**
  - `test_monitor_client_surface.py` passes (6 OK).
  - The new `MiniMonitorKillTimeRecheckTests.test_through_a_server_mode_monitor_client` runs the real veto through a real `MonitorClient` forced into SERVER mode: the unchanged pane is closed, and the renamed pane is kept.
  - Mutant: removing the name from `GATEWAY_NAMES` makes both subtests error.
  - `test_monitor_status_client.py` and `test_monitor_client_agnostic.py` pass.
- **Files affected:** `.aitask-scripts/monitor/status_client.py`, `tests/test_monitor_unreadable_current_task.py`.
