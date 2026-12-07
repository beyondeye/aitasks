---
Task: t2436_fix_taskinfocache_pane_memo_and_plan_utf8.md
Base branch: main
Output branch: main
Worktree: aiwork/t2436_fix_taskinfocache_pane_memo_and_plan_utf8
Branch: aitask/t2436_fix_taskinfocache_pane_memo_and_plan_utf8
---

# t2436 — Fix TaskInfoCache pane memo and plan UTF-8 read

## Context

The Go monitord port (aitasks_go t47_4) found two defects in
`TaskInfoCache` (`.aitask-scripts/monitor/monitor_core.py`). Its reference
generator recorded both at 72bdd15db:

1. **Sticky pane memo.** `get_task_id_for_pane` fills
   `_pane_to_task_id[pane_id]` once and never invalidates it. A window
   renamed from `agent-pick-1` to `agent-pick-2` still resolves task 1, and
   entries for dead panes accumulate for the life of the process.
2. **Plan read leaks `UnicodeDecodeError`.** In `_resolve`'s plan loop,
   `read_text(encoding="utf-8")` catches only `OSError`. A plan file that is
   not UTF-8 makes `get_task_info` raise. `StatusServer._completed`
   (`status_server.py:1013`) swallows the error per pane, so a Done or
   archived task is never reported as completed to any subscriber.

## Isolation: standard task worktree + broker merge, coordinated with t2396

t2426 landed in a52f4176b; `monitor_core.py` is clean vs HEAD. **t2396 is still
Implementing** and will edit `TmuxMonitor._clean_stale` in the same file. Edits in
the shared checkout (or a hand-rolled blob write into it) can absorb or clobber its
edits, and no post-check can prove they did not. So this task uses the framework's
**standard task worktree** and lands only through the **Step 9 merge broker**
(`aitask_merge_task.sh`), which holds the merge lock across checkout + merge, refuses
`DIRTY_TREE` while any tracked file in the shared checkout is dirty, and lets `git
merge` refuse rather than overwrite local changes.

- **Worktree mode must come from Step 5, not from the header.** On a fresh run Step 7's
  fork block takes its mode from Step 5, and `fast`'s rendered Step 5 hard-selects the
  current branch (`create_worktree: false`); the `Worktree:` header is read only on
  re-entry. So this run does **not** implement under `fast`:
  1. **Externalize now in worktree mode:** `aitask_plan_externalize.sh 2436 --force
     --base-branch main --worktree aiwork/t2436_fix_taskinfocache_pane_memo_and_plan_utf8`
     — **without `--profile`** (the helper fails closed on `--worktree` against
     `fast`'s `create_worktree: false`). Header: `Worktree: aiwork/t2436_…`,
     `Branch: aitask/t2436_…`, `Base branch: main`, `Output branch: main`.
  2. **Checkpoint → "Approve and stop here"** (records `plan_approved`, releases the
     lock, task back to `Ready` with `plan_approved_at`). Nothing has been edited.
  3. **Re-pick under the `default` profile** — `/aitask-pick 2436 --profile default`
     (it sets no `create_worktree`, so its Step 5 asks): answer **"Yes, use a separate
     worktree"**, base `main`; at §6.0 choose **use the current plan**. Step 7's fork
     block then cuts `aitask/t2436_…` from `main` after the drift check, and its
     agreement check matches the header's `Base branch: main`.
  4. **Verify before the first edit** (stop if any fails):
     `./.aitask-scripts/aitask_task_worktree.sh resolve t2436_fix_taskinfocache_pane_memo_and_plan_utf8`
     prints `USABLE <path>`; `git -C <path> rev-parse --abbrev-ref HEAD` prints
     `aitask/t2436_fix_taskinfocache_pane_memo_and_plan_utf8`; `git -C <path>
     merge-base --is-ancestor main HEAD`; and every Edit/Write path and test `cd` is
     under `<path>`. The shared checkout is never written by this task until the broker
     merge.
- **Coordinate the landing window with t2396** (before Step 9):
  `./ait note 2396 --from 2436 --with-live` — "t2436 is about to merge a
  `TaskInfoCache` change into `monitor_core.py` (`get_task_id_for_pane`, the
  `_resolve` plan loop; `_clean_stale` untouched) via the merge broker; please commit
  or hold your `monitor_core.py` edits until it lands; line numbers will move."
- **Step 9 merge:** only through the broker. `DIRTY_TREE:<n>` (the shared checkout
  currently carries other sessions' tracked edits) or `BUSY` → do not force or work
  around it; report which files block and ask the user to wait for the owning
  sessions to commit, then retry. `MERGE_CONFLICT` in `monitor_core.py` (t2396 landed
  first) → resolve inside the broker's retained reservation per Step 9, re-running
  the tests below.
- After a successful merge, the worktree and branch are cleaned up by Step 9 as usual.

## Implementation (in `aiwork/t2436_…`)

### 1. Drop the pane memo — `monitor_core.py` `TaskInfoCache`

The memo caches one compiled-regex match (`task_id_from_window_name`).
That is cheap, and caching it is the cause of both symptoms, so remove the
state instead of adding invalidation. This also keeps clear of t2396's
`_clean_stale`.

- `__init__`: delete `self._pane_to_task_id` and its comment.
- `get_task_id_for_pane`: `return task_id_from_window_name(pane.window_name)`.
  Rewrite the docstring: keep the t986 pane-keyed seam rationale, and state
  that the id comes from the pane's *current* window name, uncached, so a
  renamed window resolves its new task and dead panes leave no state (t2436).
- `pane_still_holds_task` (from t2426, now committed): its docstring says
  "Deliberately not `get_task_id_for_pane`: that caches by pane id for the
  pane's lifetime." Change it to explain that the helper stays module-level
  because it needs no cache instance. Behaviour does not change.
- No code or test reads `_pane_to_task_id` (grepped `.aitask-scripts/` and
  `tests/`; test doubles stub `get_task_id_for_pane`). All ~30 call sites
  stay as they are.
- Out of scope: the window-keyed `_window_to_task_id`. A rename gives it a
  new key, so it never serves a stale hit.

### 2. Plan read — `_resolve` plan loop

- `except OSError: pass` becomes `except (OSError, UnicodeDecodeError):`.
  `plan_content` stays `None`, the same as an unreadable plan. A short
  comment says completion never reads the plan, so a bad plan must not hide
  the task (t2436). This is not the `_unreadable_info` sentinel, which is
  for the *task* file.

### 3. Unit tests — new `tests/test_task_info_cache_t2436.py`

Written in the style of `tests/test_task_info_cache_archived.py`.

- `pane_memo`: pane `%5` named `agent-pick-1` resolves `"1"`. After a
  `dataclasses.replace` to `agent-pick-2` it resolves `"2"`, and as
  `agent-explore-x` it resolves `None`. Also assert the cache has no
  `_pane_to_task_id` attribute.
- `plan_bad_utf8`: an active `t100` with status Done and a plan
  `p100` containing `b"---\nTask: x\n---\n\xff\xfe bad\n"`.
  `get_task_info` does not raise, `plan_content is None`, and
  `is_task_completed` is true.
- `plan_bad_utf8_archived_dir`: a Ready task under `aitasks/archived/`
  with a bad plan under `aiplans/archived/`. It is completed through the
  `/archived/` rule.
- `child_plan_bad_utf8`: `t7/t7_1_x.md` with status Done and a bad
  `aiplans/p7/p7_1_x.md`.

### 4. Server test with a real cache — `tests/test_monitor_status_server.py`

The existing `MembersTests.test_completed_*` uses `FakeTaskCache`, so it
cannot show that subscribers see the corrected result. Add
`RealTaskCacheCompletedTests(ServerCase)`. Its `asyncSetUp` builds the
server with `task_cache=TaskInfoCache(self.root)`, the real cache, over the
`FakeProducer` mapping `{SESSION: root}`. Cases:

- **Combined scenario (as requested):** write `aitasks/t1_a.md` (Ready),
  `aitasks/t2_b.md` (Done) and `aiplans/p2_b.md` (invalid UTF-8). Snapshot
  `%1` as `agent-pick-1`, subscribe, and expect `"%1"` **not** in
  `completed`. Then rename the same pane id to `agent-pick-2`, send
  `refresh`, apply the delta to `StreamState`, and expect
  `state.completed == {"%1"}`.
- **Attribution cases**, so a pre-fix control names the defect:
  - rename to a Done task whose plan is valid: needs only the memo fix;
  - a fresh pane on a Done task with a bad plan, no rename: needs only the
    plan fix.

### 5. Pre-fix control

Run both new test sets against `monitor_core.py` from the fork point, inside a
scratch copy of the task worktree (`git show <fork>:… >` the copy). Never use
`git stash` or `git restore` in either checkout.

| case | pre-fix outcome | defect it pins |
|---|---|---|
| `pane_memo`, server rename-only | FAIL | memo |
| `plan_bad_utf8*`, server bad-plan-only | FAIL | plan |
| server combined | FAIL | both |

## Verification (in the task worktree, before Step 8)

- The new unit file, and `python3 -m pytest tests/test_monitor_status_server.py`.
- Neighbours: `test_task_info_cache_archived.py`,
  `test_task_info_cache_freshness.py`, `test_task_info_cache_followup_kind.py`,
  `test_monitor_completed_status.py`, `test_applink_status_subscribe.py`,
  `test_monitor_unreadable_current_task.py`.
- Then `bash tests/run_all_python_tests.sh`, with `set -o pipefail`,
  reading only the final verdict line.
- After the broker merge: re-run the two new test files from the shared root.

## Step 8 / Step 9 / follow-through

- Step 8 commits in the task worktree (`bug: … (t2436)`); nothing is committed
  from the shared root's index.
- After the merge lands on `main`:
  - send a note to aitasks_go (`--project aitasks_go`). t47_4 is archived,
    so `/aitask-note` resolves the active owner (the t47 parent or t47_6).
    The note says both behaviours are fixed at `<sha>`, so the Go twin
    (`goengines/internal/monitord/taskstate`, `tasks_reference.json` cases
    `pane_memo_sticks`, `plan_bad_utf8`, `plan_bad_utf8_archived_dir`) can
    drop its reproduction and regenerate with `ci/monitord_tasks_refgen.sh`.
- Step 9 (Post-Implementation): broker merge into `main` (see Isolation), worktree
  cleanup, archival.

## Risk

### Code-health risk: low
None identified. Two local edits in one class: the memo removal deletes
state and changes no call site, and the plan read widens an existing
`except` with the same fallback.

### Goal-achievement risk: low
None identified. The reference cases map onto unit tests and a real-cache
server test, each with a pre-fix control.
