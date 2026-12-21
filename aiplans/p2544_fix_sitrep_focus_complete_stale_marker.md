---
Task: t2544_fix_sitrep_focus_complete_stale_marker.md
Base branch: main
Output branch: main
---

# t2544 — `focus complete` under the focus lock; bounded digit runs

## Context

Two upstream defects found during t2520_1 review, in `.aitask-scripts/lib/sitrep_focus.py`:

1. **Stale marker write.** `cmd_complete` checks coverage/items against a snapshot
   taken before the write and writes `<capture.txt>.reviewed` without the focus
   lock. An old session that passed its checks can land its marker after a
   restore + re-freeze and a newer session's `complete`, replacing the newer
   marker (it then reads `REVIEWED:stale` and the review must be completed again).
   The ledger and findings writes were already fixed the same way in t2520_1
   via `_locked_binding` (lock, then fresh snapshot re-checked against
   instance+digest).
2. **Digit crash.** `retain --lines` and `complete --items` pass argparse
   validation (`LINES_RE`/`SEGMENT_RE`/`ITEM_RE` accept any digit count) and then
   call `int()` in the verb, so a >4300-digit number ends in a `ValueError`
   traceback instead of a refusal. `sitrep_focus_notes.py` already bounds its
   grammar at 12 digits (`_NUM`/`_POS`); `locate --pointer` was fixed in t2520_1.

t2520_2 (landed, d2c839f39) wrote `>a` against today's `complete`; this task owns
the skill follow-up for the new busy refusal. t2520_3 (manual verification) waits
on this task.

## Changes

### 1. `.aitask-scripts/lib/sitrep_focus.py`

**a. Bounded digit runs** (near line 261). Add, with a one-line comment that
`int()` refuses very long digit strings with its own error:
```python
_NUM = r"[0-9]{1,12}"
_POS = r"[1-9][0-9]{0,11}"
FROM_RE = re.compile(rf"\AL?({_NUM})(?::({_NUM}))?\Z")
LINES_RE = re.compile(rf"\A({_POS})(?:-({_POS}))?\Z")
SEGMENT_RE = re.compile(rf"\A({_POS})@({_NUM})-({_NUM})\Z")
ITEM_RE = re.compile(rf"\Ac({_POS})\Z")
LEDGER_WHOLE_RE = re.compile(rf"\AL({_NUM})-L({_NUM})\Z")
LEDGER_SEG_RE = re.compile(rf"\AS({_POS}):({_NUM})-({_NUM})\Z")
```
Accepted forms are unchanged apart from length (leading zeros still allowed
where they were). Effects: `retain --lines`, `complete --items` with 13+ digits
→ argparse usage error (exit 2); `--from` gets a clean usage message instead of
argparse's generic one; an oversized ledger line is ignored (not credited —
fail-safe: coverage lags, `complete` refuses) instead of crashing `show`/`complete`.
12 digits is far above any real line count, offset or item number.

**b. `complete` under the lock.** New helper beside `_note_locked`:
```python
def _complete_locked(snap, root, items, nums) -> tuple:
    """`complete`'s checks and marker write; ``("written"|"exists", at)``."""
    with _locked_binding(snap, root, "complete") as cur:
        if cur.kind == "present" and not cur.valid:
            raise Refused("not_harvested")
        _covered, missing, eof = coverage(cur)
        ... same not_fully_read checks on cur ...
        ... same unknown_item check (read_todo_states(cur.store_dir)) ...
        state, fields = marker_state(cur)
        _pause("complete")
        if state == "done":
            return "exists", fields["at"]
        return "written", write_marker(cur, items)
```
`cmd_complete` keeps `resolve_exact` / `snapshot` / `_require_capture` /
`check_bound` before the lock (cheap early refusals, same order as `note`),
parses `nums` (pure), then:
```python
try:
    kind, at = _complete_locked(snap, root, items, nums)
except _Busy:
    raise Refused(f"busy_review:{rid}") from None
except OSError as e:
    raise Failed(rid, f"marker_unwritable:{_one_line(e.strerror or e)}") from None
```
then the existing post-`snapshot` + `check_bound`, and prints
`FOCUS_COMPLETE:<id>|<kind>|<at>`. Refusal order is unchanged
(capture_missing, not_harvested, not_fully_read, unknown_item); the
store-unusable `Failed` stays as is.

**c. Module docstring.** `complete` section: add `busy_review:<id>` (the focus
lock is held) to its refusals. State the guarantee **narrowly** (restore and
re-freeze take no focus lock): a stale `complete` never replaces a newer
review's marker, because the binding is re-checked under the lock and a newer
reviewer's reads, notes and `complete` all need that lock. A restore +
re-freeze that lands between the re-check and the write can still let the old
marker be written into the recreated directory; it reads `stale`, and
`complete` then ends `FOCUS_STALE` (exit 3) from its post-check — the same
shape as `read`'s "STALE after a chunk". "ONE LOCK" paragraph: every write to
the ledger, the findings file **or the completion marker**; pause points add
`complete|complete_prelock`.

### 2. `.claude/skills/aitask-sitrep/SKILL.md.j2` — `>a` step 5(d)

Re-read the `complete` step (t2520_2 rewrote it), then add to its refusal list:
`busy_review:<id>` → another session holds this record's review lock. Do not
retry. Report the busy refusal and what landed in (b) and (c) (item ids written
or reused, items and cases closed), skip (e), and go to step 6, whose **fresh**
`REVIEWED` decides the verdict: `done` (another session completed the review
meanwhile) or `no`/`stale` (not done, because of a busy `complete`). Never
assume `REVIEWED:no`. No recovery instructions of its own: the next `>a`
rebinds and follows step 1's existing routing, which resumes the saved findings
where they are still valid (a restore + re-freeze may have discarded them). In step 6's "not done, and why" list, add "a busy `complete`". Regenerate the three goldens
(`tests/golden/skills/aitask-sitrep/SKILL-{default,fast,remote}-claude.md`) with
the documented loop and check the diff is only these lines.

### 3. `aidocs/framework/sitrep.md` — "Focused review of one frozen agent"

"One lock for both side files" bullet → covers the ledger, the findings file and
the `.reviewed` marker; "A `note` or `complete` that waits longer than 10 s is
refused `busy_review`"; the narrow `complete` guarantee of 1(c) (never replaces
a newer review's marker; a restore + re-freeze inside the window can leave an
old-binding marker that reads `stale`, then `FOCUS_STALE`). In the `>a`
paragraph (~line 1490) add that a busy `complete` stops the attempt with the
items kept and the verdict taken from a fresh `REVIEWED`, which another session
may have made `done`.

### 4. Tests

`tests/test_sitrep_focus.py`:
- **FocusLockTests**
  - `test_complete_busy`: hold the lock (`fcntl.flock`, as `test_lock_timeout`),
    timeout `0.3` → `(1, ["FOCUS_REFUSED:busy_review:<rid>"])`, no `.reviewed`;
    control after release → `written`.
  - `test_stale_complete_writes_nothing`: A `complete` paused at
    `complete_prelock` after passing its pre-lock checks; re-freeze; B binds,
    harvests, reads all, completes; release A → `(3, ["FOCUS_STALE:<rid>|instance_changed"])`,
    marker bytes unchanged, `REVIEWED` starts `done|`.
  - `test_complete_paused_inside_the_lock_across_a_refreeze` (the post-check
    ordering): A paused at `complete` (inside the lock, after its re-check);
    `restore_and_refreeze(NEW)`; **release A first** (B's reads need the same
    lock, so waiting on B's coverage while A holds it would only time out) →
    A ends `(3, ["FOCUS_STALE:<rid>|instance_changed"])` and its old-binding
    marker is there and reads `stale|digest`. Then B binds, harvests, reads
    all and completes → `written`, `REVIEWED` starts `done|` with B's `at`.
  - `test_control_complete_without_the_recheck`: same bytes re-frozen with a
    new `frozen_at` (`refreeze(rid, OLD, at=…)`), so only the instance moves;
    B binds, reads all, completes. In-process with A's old snapshot: the real
    `_complete_locked` raises `Stale` and B's marker bytes are unchanged; with
    `_rebind` → old and `coverage` patched to A's pre-refreeze (full) result —
    the window the bug had — A replaces B's marker and `show` reads
    `REVIEWED:stale|instance`.
- **Digit bounds** (RetainTests / CompleteTests, or a small new class):
  `retain --lines "9"*5000`, `"1@" + "9"*5000 + "-1"`, `complete --items "c"+"9"*5000`,
  `read --from "9"*5000` → exit 2, no traceback in stderr; boundary: 12-digit
  values → `FOCUS_RANGE` (retain) / `unknown_item` (complete), 13 → exit 2.
  Ledger: a ledger line with a 5000-digit number → `show` works and the line is
  not credited.

`tests/test_sitrep_skill_contract.sh`, new case **g1o** on its own record
(`mk_record` + `bind_rec` + harvest + `read_all`, like g5), so g1's R1 flow is
untouched:
- `hold_focus_lock <id>` helper: background Python `flock` on
  `$AITASKS_FROZEN_DIR/.focus-locks/<id>.lock` (dir made `0700`), ready-file
  handshake; `release_focus_lock` kills and waits it.
- With the lock held and `AITASK_SITREP_FOCUS_LOCK_TIMEOUT=0.3`, the
  `focus-complete` example → `FOCUS_REFUSED:busy_review:<id>`.
- The rendered 5(d) text names `busy_review` and sends the verdict to step 6's
  fresh `REVIEWED`.
- `verdict_after_busy` mirrors that rule (reads `show`: `REVIEWED:done|` →
  `done`, anything else → `not_done_busy`): reads `not_done_busy` now.
- Release; a second session's `focus-complete` (same binding) → `written`;
  `verdict_after_busy` now reads `done` — the busy session must not report
  not-done when the capture was completed meanwhile.
- Add g1o to the header list.

### 5. Coordination

After the commit, send a note to t2545 (`./ait note 2545 --from 2544`):
`complete` now writes its marker inside `_locked_binding` (pause points
`complete_prelock` / `complete`), so the held-lock argument for deleting lock
files must cover it — confirms the advisory note t2520_1 left there.

## Verification

```bash
python3 -m pytest tests/test_sitrep_focus.py -q        # or the runner below
bash tests/run_all_python_tests.sh --test-dir <dir with test_sitrep_focus*>
bash tests/test_sitrep_skill_contract.sh
bash tests/test_skill_render_aitask_sitrep.sh
./.aitask-scripts/aitask_skill_verify.sh
```
Pre-fix control: the new stale/busy/digit tests fail against the unmodified
`sitrep_focus.py` (stash-free: run them against `git show HEAD:...` copied to
scratch, or confirm the in-process control test demonstrates the defect).

Step 9 (Post-Implementation): archival per task-workflow; no worktree/merge
(current-branch profile).

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.

## Post-Review Changes

### Change Request 1 (2026-12-21 10:40)
- **Requested by user:** moving `marker_state` and `read_todo_states` under the
  focus lock lets a FIFO at `.reviewed` or `todo.md` hang `complete` with the
  lock held (another `read` then warns `ledger_unwritable:busy`). Reuse
  `_open_regular` for the marker, make the versioned todo reader reject
  non-regular descriptors without blocking, keep ordinary error handling, add
  bounded regression cases. Verified: confirmed, and wider than `complete` —
  `frozen_sitrep._read_versioned` (plain `open()`) also reads the capture and
  receipt, and `_rebind` → `snapshot` runs it under the lock for every locked
  writer.
- **Changes made:**
  - `frozen_sitrep._read_versioned`: `os.open(O_RDONLY|O_NONBLOCK)` + `fstat`
    type check; a non-regular file raises `OSError` (`IsADirectoryError` for a
    directory, as `open()` did; `EINVAL "not a regular file"` otherwise).
    Symlinks are still followed. Existing handlers already treat `OSError`:
    capture → `capture_unreadable`, receipt → unreadable, todo → `derive`'s
    unknown / `complete`'s `store_unusable` (exit 4).
  - `sitrep_focus.marker_state`: reads through `_open_regular` (bytes, decoded
    UTF-8); a FIFO/symlink marker reads `unreadable` and `complete` replaces it.
  - Tests: `ReadVersionedTests` in `tests/test_frozen_sitrep.py` (regular,
    absent, FIFO, directory, symlink, FIFO `todo.md`; SIGALRM-bounded);
    `FocusLockTests.test_fifo_marker_does_not_hold_the_lock`,
    `test_fifo_todo_does_not_hold_the_lock`,
    `test_fifo_capture_found_under_the_lock_is_refused` (subprocess timeouts;
    each checks the lock is free afterwards).
  - Negative control (scratch worktree, this task's locked `complete` with only
    the two non-blocking reads undone): all 5 FIFO tests fail, bounded.
  - `aidocs/framework/sitrep.md` lock bullet: the record's files read under the
    lock are opened without blocking and refused unless regular.
- **Files affected:** `.aitask-scripts/lib/frozen_sitrep.py`,
  `.aitask-scripts/lib/sitrep_focus.py`, `tests/test_frozen_sitrep.py`,
  `tests/test_sitrep_focus.py`, `aidocs/framework/sitrep.md`
- **Concern resolutions:** the FIFO-hang concern — fixed
  (`frozen_sitrep.py`, `sitrep_focus.py`); documented on the lock bullet of
  `aidocs/framework/sitrep.md`. Not covered: the session registry
  (`agent_sessions.load`, plain `read_text`) is also read under the lock; it is
  the per-user store, not a record file — recorded as an upstream defect.

### Change Request 2 (2026-12-21 11:05)
- **Requested by user:** `os.open` + `os.fdopen` in `_read_versioned` leaks the
  descriptor when `fdopen` raises `IsADirectoryError` (20 reads of a directory
  → 20 leaked fds; the monitor retries uncached errors, so it accumulates).
  Verified: confirmed (20 leaked with fdopen, 0 with an owning `open()`).
- **Changes made:** `_read_versioned` opens with
  `open(path, "rb", opener=_nonblocking)` (`_nonblocking` adds `O_NONBLOCK`),
  so `open()` owns and closes the descriptor on any failure; the non-regular
  check stays on the descriptor (`EINVAL "not a regular file"`; a directory is
  `open()`'s own `IsADirectoryError`). `sitrep_focus._open_regular` checks the
  type before `fdopen`, so it does not leak. The directory test now reads a
  directory and a FIFO 20 times each and asserts `/proc/self/fd` is unchanged;
  control with the fdopen reader: fails `25 != 5`.
- **Files affected:** `.aitask-scripts/lib/frozen_sitrep.py`,
  `tests/test_frozen_sitrep.py`
- **Concern resolutions:** the descriptor leak — fixed (`frozen_sitrep.py`);
  docs: claims re-verified (`stamp-claims`, no page change).

## Final Implementation Notes
- **Actual work done:** `focus complete` runs its checks (not_harvested,
  coverage, unknown_item) and its marker write inside `_locked_binding`
  (`_complete_locked`, pause points `complete_prelock` / `complete`); a lock
  timeout is `FOCUS_REFUSED:busy_review:<id>`. Digit runs in `FROM_RE`,
  `LINES_RE`, `SEGMENT_RE`, `ITEM_RE` and the two ledger regexes are bounded at
  12 digits (`_NUM` / `_POS`, as in `sitrep_focus_notes`), so an oversized
  number is a usage error (exit 2) and an oversized ledger line is ignored.
  `>a` 5(d) handles `busy_review` (no retry; report what landed; verdict from
  step 6's fresh `REVIEWED`; the next `>a` follows step 1's routing); goldens
  regenerated; contract case g1p. Review round added non-blocking,
  regular-file-only reads for every record file read under the lock
  (`frozen_sitrep._read_versioned` via an owning `open()` with an `O_NONBLOCK`
  opener; `marker_state` via `_open_regular`).
- **Deviations from plan:** the contract case is g1p (g1o was taken). The
  FIFO / descriptor-leak hardening of `frozen_sitrep.py` came from review
  (Change Requests 1–2).
- **Issues encountered:** contract-test helper bugs (lock holder started in a
  `$( )` subshell, env prefix on a function call, a reused record id) — fixed.
  A first negative-control run of the FIFO tests hung (unbounded in-process
  open); the tests now carry a SIGALRM bound, and the control fails in bounded
  time.
- **Key decisions:** the guarantee is stated narrowly — restore and re-freeze
  take no focus lock, so one landing between the re-check and the write can
  still leave an old-binding marker, which reads `stale` and ends `complete`
  with `FOCUS_STALE`. Pre-lock checks are kept as cheap early refusals and
  repeated under the lock on the fresh snapshot.
- **Documentation review:** `aidocs/framework/sitrep.md` — level=findings:1
  (no `depth` field; left as is: aidocs design docs carry no frontmatter by
  repository convention), prose=ok, reader=not-run(untagged), claims=ok
  (re-verified with `stamp-claims` after Change Request 2).
- **Upstream defects identified:**
  - `.aitask-scripts/lib/agent_sessions.py:605 — load() reads the session registry with a blocking read_text(); sitrep_focus calls it under the focus lock (snapshot → _registry), so a FIFO at the registry path would hang a locked writer`
