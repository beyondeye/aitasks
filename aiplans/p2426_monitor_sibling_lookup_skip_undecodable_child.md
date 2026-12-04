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
