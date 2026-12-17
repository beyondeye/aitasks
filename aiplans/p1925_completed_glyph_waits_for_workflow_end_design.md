---
Task: t1925_completed_glyph_waits_for_workflow_end_design.md
Base branch: main
Output branch: main
---

# t1925 — a `workflow_done` record, a DONE phase, and blue only at the real end

## Context

The monitor/minimonitor COMPLETED state comes from
`monitor_core.is_task_completed()`: `status: Done` or a path under
`aitasks/archived/`. That state drives:

- the blue `●`;
- the `DONE <t>` badge;
- the `N done` / `Nd` session-bar terms;
- the auto-switch exclusion.

`aitask_archive.sh` writes both conditions partway through Step 9. So the badge
turns blue while issue/PR follow-ups, the push, Step 9b and the Step 10 banner
are still to come.

The minimonitor's POSTIMPL `◉` also uses the DONE blue, and POSTIMPL starts
as soon as `review_approved` passes.

Outcome:

- a record-only `workflow_done` gate, written only by the last command of the
  Workflow End `## Complete` path and bound to the archival it ends;
- a `DONE` display phase;
- blue only for DONE, with POSTIMPL in a new non-blue colour;
- a distinct non-blue **ARCH** state for every archived task without a fresh
  end record. That covers legacy runs, other agents, crashes, wrap /
  web-merge / manual archival, and the current run between archival and its
  record. It uses facts only, with no idle or screen heuristic.

`resume_point` stays 3-state. `archive-ready`, archival success and the gate
sets do not depend on any of this.

**Scope bound.** Recording is **best-effort**:

- it never removes, overwrites or truncates existing task content;
- it may fail or be skipped, and then the task reads ARCH;
- framework-wide writer coordination, shared-index locking and ledger
  mutation serialization stay with **t1678** (data-index lock adoption) and
  **t2170** (ledger lock key / update-ledger race). This task adds no
  transaction mechanism.

## Decisions (user, 2026-12-16)

- **Gate name:** `workflow_done`.
- **Legacy and crashed runs:**
  - no claim-time stamp;
  - ARCH is non-blue and excluded from idle auto-switch like DONE;
  - **awaiting-input priority is kept:** a post-archive prompt reads PROMPT
    and is still surfaced.
- `aitask-web-merge` writes no record.
- A failed push still counts.
- Single task.

## Archival identity and freshness

A `workflow_done` pass ends **one archival**.

- **`archival_id`**, archive-only metadata like `archived_reason`:
  - `archive_metadata_update()` in `aitask_archive.sh` already rewrites every
    archived file (child, parent, auto-archived parent).
  - In that same rewrite, **inside the frontmatter only** (one awk pass
    bounded by the `---` lines; body bytes untouched), it drops any old
    `archival_id:` line and writes `archival_id: arc_<16 hex from /dev/urandom>`
    after `updated_at`.
  - The `arc_` prefix keeps YAML on a string: an unprefixed
    `0123456701234567` round-trips as an integer.
  - Bash and Python readers share the regex `^arc_[0-9a-f]{16}$`. Any other
    value reads as **no id**.
  - **Generation failure:** the old line is still dropped and no id is
    written. A warning is printed and **archival proceeds**; the task reads
    ARCH.
  - `--dry-run` writes nothing.
  - `aitask_update.sh` does not model the field, so a later rewrite drops it.
    That is DONE → ARCH, the safe direction.
- **Reader** `gate_ledger.workflow_end_recorded(text, task_path, *, bundled=False)`.
  It is true only when:
  - the task is archived (`status: Done`, a path under `/archived/`, or a
    bundle member);
  - `archival_id` is valid;
  - the last **well-formed** `workflow_done` block is `pass` with
    `note=archival:<that id>`.

  A truncated or malformed block is not a pass. A re-archival writes a new
  id, so an old pass is stale even in the same minute.
- **The only producers of DONE** are `phase_from_ledger_text(..., end_recorded=…)`
  and `TaskInfo.workflow_done`. Both take their input from this reader.
- **Consequences:**
  - a reverted task is never DONE;
  - a delayed earlier writer is refused (§2);
  - no claim-time reset is needed;
  - tasks archived before this change read ARCH.

## Per-case display

| case | dot / badge | session bar | phase row |
|---|---|---|---|
| current run, Steps 1–8 | live | live | PLAN…POSTIMPL |
| archived, before the end record (incl. a delayed or failed push) | umber `ARCH <t>` (PROMPT wins) | `N archived` / `Na` | ledger phase |
| fresh end record | blue `DONE <t>` (PROMPT wins) | `N done` / `Nd` | `✓ DONE`, blue |
| crashed / legacy / other agent / wrap / web-merge / manual / pre-change / no id / record skipped or failed | ARCH | `archived` | ledger phase |
| packed by `ait zip-old`, without / with a fresh record | ARCH / DONE | archived / done | ledger phase / `✓ DONE` |
| bundle unreadable | live (never blue) | live | UNKNOWN |
| reverted to Ready carrying an old pass | live | live | not DONE; not in-flight |

Ladder: `ASKED? > PROMPT > DONE > ARCH > IDLE > active`.

## Coordination

- **`aitask_archive.sh` is dirty from t2537.** Its edit is the **last** script
  edit:
  - before it, run `git diff --quiet HEAD -- .aitask-scripts/aitask_archive.sh`;
    if the file is dirty, **stop and ask**;
  - once it is clean, keep a sha-chain until the commit, and check t2517_1 at
    the same point.
- **t2285** (`workflow_phase.py`): edit-time gate and sha-chain. Send it a
  note after landing.
- **Monitor files** (`monitor_core.py`, `monitor_shared.py`, `monitor_app.py`,
  `minimonitor_app.py`, `minimonitor_keys.py`, `status_server.py`; t2352,
  t2396 and t2431): check all six before the first edit; if any is dirty,
  stop and ask.
- Every other file: `git diff --quiet HEAD -- <file>` before the first edit.
  Commit by path only.

## Implementation

### 1. Gate registry
- `gates_reference.yaml`: add `workflow_done` after `merge_approved`:
  - `type: human`;
  - description "The task-workflow run reached its final step for this
    archival (observation; written last on the Workflow End ## Complete path)";
  - `blocks_dependents: false`;
  - a comment: record-only, excluded from summaries, written unguarded under
    every profile, bound to `archival_id`, never `resume_point`, never in
    `gates:`.
- EDIT PROTOCOL: copy to the live `gates.yaml`, then commit it through
  `aitask_task_commit.sh`.
- Update the drift test and the gate-count pin.

### 2. Writer: append-only guarded record
- **`aitask_gate.sh append --only-if-archived-by <commit>`** (leading flag; it
  refuses a caller `note=`). Under the gate lock:
  1. **Bash pre-check:**
     - the task resolves to a **loose archived** file, and `resolve_task_file`
       returns that same path (no active copy);
     - the expected id `E` = `archival_id` in `task_git show <commit>:<path>`,
       read with a frontmatter-bounded awk reader, is valid.

     If either fails → `not_archived` / `commit_unreadable` /
     `no_archival_id`.
  2. **`gate_ledger.py append-guarded <path> <E> …`**, a small Python function.
     Both `AIT_GATES_BACKEND` settings route the guarded flag here; ordinary
     appends keep their current paths. Steps:
     - `fd = os.open(path, O_RDWR | O_APPEND | O_NOFOLLOW)`, with **no
       `O_CREAT`**. `ENOENT` → `target_moved`;
     - read the bytes `D` from `fd`. **Validate `D` itself:** `status: Done`
       and `archival_id == E`. Otherwise `not_done` / `stale_archival`;
     - build the block with the **existing formatter** (`append_block`), and
       take the suffix it adds to `D`;
     - if `os.stat(path)` is not the same device and inode as `fstat(fd)` →
       `target_replaced`, nothing written;
     - one `os.write(fd, suffix)`. `O_APPEND` places it at the current end, so
       it never overwrites;
     - a short write or an `OSError` → `GATE_APPEND_INCOMPLETE:<reason>`
       (persistence is skipped, and the reader rejects the partial block).
       **No rollback, no truncation, no retry.**
  3. Prints `GATE_APPENDED:<path>|<X>`, or `GATE_APPEND_SKIPPED:<reason>`
     (exit 0). No Python → `no_python`.
     - `X` is the **expected blob**: the git blob id of the original validated
       `D` + the formatted suffix.
     - It is computed in Python as `H(b"blob <len>\0" + bytes)`, where `H` is
       the repository's object format. Bash passes that format from
       `task_git rev-parse --show-object-format`; `sha1` or `sha256`.
     - `X` is never derived from the worktree after the write.
- **Accepted, documented bound:** a move or replacement between the identity
  check and the write can leave one stale observation on the moved inode.
  - It can never become DONE: that copy is active, or carries a different id,
    and the revert's `aitask_update` drops the id anyway.
  - It is never in-flight-eligible (§9).
- **`aitask_gate_record.sh`, guarded calls only:**
  - Forward the flag. `SKIPPED` / `INCOMPLETE` → echo it and return 0, with no
    commit and no push.
  - On `GATE_APPENDED:<path>|<X>`, **never re-resolve by id**:
    1. **Re-verify the target:** `<path>` exists, is loose archived,
       `resolve_task_file` still returns it, and **`git hash-object <path>`
       equals the expected `X`**. Otherwise →
       `GATE_RECORD_UNCOMMITTED:target_changed`.
       - The worktree is left as it is, so an independent edit stays intact.
       - There is no commit and no push.
       - Let `B = X`.
    2. **Commit with no staging and with git's candidate checked:**
       - run `assert_data_worktree_clean commit -- <path>`, then
         `AIT_GRC_EDITOR="$SCRIPT_DIR/lib/gate_record_candidate_check.sh" GIT_EDITOR='"$AIT_GRC_EDITOR"' AIT_GRC_PATH=<path> AIT_GRC_BLOB=<B> task_git commit --only --edit -m "ait: Record workflow_done gate for t<id>" -- <path>`;
       - all variables are command-local, and the quoting is safe for project
         roots containing spaces;
       - the helper is noninteractive and never edits the message. Using
         `$GIT_INDEX_FILE`, it runs `git ls-files -s -- "$AIT_GRC_PATH"`. It
         exits non-zero (the commit aborts) when the index is missing, the
         entry is missing, or the blob is not `B`;
       - on abort → `GATE_RECORD_UNCOMMITTED:candidate_mismatch`, with **no
         push**;
       - `--only` leaves other staged paths untouched.
    3. Run `task_push` best-effort, only after a commit.
  - No custom ref updates, no retries, no persistent hooks. Unguarded calls
    are unchanged.
- **One test seam**, `post_verify` in the recorder, between steps 1 and 2. It
  uses the two-condition pattern of `_ait_commit_scoped_seam_pregit`:
  `AIT_GATE_RECORD_SEAM_POST_VERIFY` **and** the marker
  `.ait_gate_record_test_seams` in the lock base. The env var alone is inert.
  `append-guarded` gets one seam of the same form, `after_read`, for the
  content-preservation tests.
- Document the flag in the usage text and in `gate-cli.md`.

### 3. `aitask_archive.sh` (gated; see Coordination)
- In `archive_metadata_update` only: the `archival_id` generation and the
  frontmatter-scoped awk drop/insert (temp file + `mv`, as `completed_at`
  does). No new output line.
- `board/aitask_merge.py`: add `archival_id` to `_BASE_AWARE_FIELDS` as
  `(normalize_opaque_scalar, True)`. It resolves before the one-sided-presence
  branch, so a deletion wins and causality decides, not `updated_at`.
  - **Ambiguous provenance** (both sides changed it, or there is no base and
    the sides differ) → the key is reported unresolved and **left absent**,
    through a small `_ABSENT_WHEN_UNRESOLVED` step with its reason.
- `website/content/docs/development/task-format.md`: an `archival_id` row
  beside `archived_reason`.

### 4. `lib/gate_ledger.py`
- `OBSERVATION_GATES = frozenset({"review_requested", "workflow_done"})`.
- `workflow_end_recorded(...)` (public, with the rule in its docstring);
  `has_checkpoint_markers(text)`; `TaskGateState.workflow_end_recorded`.
- CLI: `workflow-end-recorded <file>` (exit 0/1) and `append-guarded`.

### 5. `lib/workflow_phase.py`
- `PHASES` gains `DONE` (before UNKNOWN), and `PHASE_STAGE["DONE"] = "POSTIMPL"`.
- `phase_from_ledger_text(text, *, end_recorded=False)`: `end_recorded` →
  DONE; then no checkpoint markers → UNKNOWN; then the unchanged ladder.
- `phase_signal` passes the reader's result.

### 6. Monitor core (`monitor/monitor_core.py`)
- `TaskInfo` gains `workflow_done` and `bundled`.
- **`TaskInfoCache._resolve`:**
  - loose files first, unchanged; a loose hit sets `workflow_done` from the
    raw text;
  - on a miss, a **monitor-local packed memo**:
    - key `(project root, task id)`;
    - valid while the pre-read `(st_mtime_ns, st_size)`, or `ABSENT`, of the
      numbered `.tar.zst` (`archive_iter.archive_path_for_id`), its `.tar.gz`
      twin, and legacy `old.tar.zst` / `old.tar.gz` are all unchanged;
    - otherwise call `archive_iter.find_bundled_markdown_by_id(..., errors=errs)`
      (API unchanged);
    - memoize only a successful lookup. A clean miss → `None`; errors → the
      `_unreadable_info` sentinel. Neither is memoized.
  - A packed info has `bundled=True`, `task_file_abs=""` (never openable),
    `file_identity=None`, and its `workflow_done` from the reader.
  - Audit the `info is None` / `task_file_abs` consumers.
- **`task_completion(info)`** → `COMPLETION_DONE` / `COMPLETION_ARCHIVED` /
  `""`. It replaces `is_task_completed`, and `monitor_shared` re-exports it.
- **`GateSummaryCache._entry_for`** keys on `info.file_identity` (sampled
  before the body read), not a fresh `os.stat`. With `None`, it derives
  without caching.
  - The phase comes from `info.body` with `end_recorded=info.workflow_done`,
    packed infos included, so a packed DONE reaches the DONE filter.
  - Summaries come from loose files only.

### 7. Completion consumers
- `monitor_shared.py`:
  - `_state_color` / `format_state_dot` / `format_pane_status` take
    `completion: str`;
  - ladder `MAYBE > PROMPT > done > archived > IDLE > active`;
  - badge `ARCH <t>`;
  - `STATE_COLOUR_ARCHIVED = PHASE_COLOUR_POSTIMPL`;
  - legends gain `● archived`.
- `monitor_app.py` / `minimonitor_app.py`:
  - `_compute_completion()` runs once per tick;
  - `_completed_pane_ids` = done ∪ archived, used by auto-switch (keep-focus
    and idle candidates; the awaiting branch never consulted it);
  - session bar: `done` counts done; the new `N archived` / `Na`; `idle`
    excludes both.
- `status_server._completed()` = DONE only. The protocol shape is unchanged.

### 8. Marks, colour, filter
- `PHASE_COLOUR_POSTIMPL = "#9c5b13"` (umber, separated by hue; re-measure
  before committing). Planning measurements:
  - contrast 2.74 on #ffa62b, 3.50 on #121212 and 4.06 on #E0E0E0;
  - luminance ratio 1.16 against IMPLEMENT and 1.12 against REVIEW.
- `PHASE_MARKS`: POSTIMPL `◉` umber, DONE `✓` blue (U+2713 is already
  covered). Regenerate the font coverage entry.
- Minimonitor: a `DONE` stop after POSTIMPL in `_STATUS_FILTERS` /
  `_PHASE_FILTERS`; an older peer reads it as `all`. Update the help in
  `minimonitor_keys.py`.

### 9. In-flight query (`aitask_query_files.sh` `cmd_inflight`)
- One shared `_inflight_eligible` for the parent and child scans. When a file
  mentions `workflow_done`, run the existing `aitask_gate.sh status`:
  - every line is `workflow_done:` → not eligible;
  - mixed, `review_requested`, empty or failed → eligible.

### 10. Skill text (`.claude/skills/`)
- **`task-workflow/workflow-end.md`:** a new `## Record the workflow end
  (Complete only)` **after `## Sitrep harvest`**, as the last command before
  display.
  - Condition: the same as Next in trail; never `## Stopped`; a `pushed: no`
    run still records.
  - Command: `aitask_gate_record.sh --only-if-archived-by <commit> <task_id> workflow_done pass type=human`.
    Ignore its output.
  - Wording: blue starts at this command's **local** append, while its commit
    and push may still be running. A skip or failure leaves ARCH. Child
    tasks: the child only.
  - Adjust the Sitrep harvest wording and the intro sentence about the badge.
    No banner detection.
- `SKILL.md` Step 10: the same sentence.
- `gate-recording.md`: the "Deliberate non-guarded paths" entry and a
  `workflow_done` note.
- `gate-cli.md`: the flag.
- Shadow `SKILL.md.j2`: DONE in its phase list.
- pickrem: verify in its render.
- Then run `aitask_skill_verify.sh`, the goldens, the headless prerenders and
  walk-verify.

### 11. Audit (expected unchanged; verified)
- `review_loop` (`stage_of`), the shadow phase option, `board_workflow_phase`
  (resume_point), `trail_gather`, `compact_gate_summary`.
- Archived-file readers that may see `archival_id`: `relations_consume`,
  `obsolescence_evidence`, `stats_data`, the board.
- Grep the importers of `PHASES` / `PHASE_MARKS` / `is_task_completed` /
  `_compute_completed_panes`.

### 12. Docs (`check_links.py --build`)
- Monitor reference and how-to: the badge / ARCH rows, precedence, legend,
  session bar, phase table, packed tasks.
- Minimonitor reference and how-to: the glyphs and the DONE stop.
- **Board reference** (~507–511): `post_impl` = review passed with merge and
  archival remaining; DONE never appears on the board.
- `development/task-format.md`: `archival_id`.
- aidocs: `monitor_idle_and_prompt_detection.md` (where completed comes from,
  the ladder, the best-effort bound), `gates/ledger-driven-reentry.md`,
  `shadow_agent.md`, and the status-protocol doc for `completed`.
- The docs review covers every page above.

## Tests (focused)

- **`tests/test_workflow_done.py`:**
  - The reader matrix:
    - fresh → true;
    - same `updated_at` with a different id → false;
    - no, invalid or unprefixed numeric id → false;
    - no note → false;
    - pass then pending → false;
    - active / Ready → false;
    - a **truncated trailing block** → false;
    - a bundled member follows the same rule.
  - Serialization:
    - `arc_0123456701234567` round-trips through `task_yaml` as the same
      string;
    - the unprefixed control parses as non-string and reads as no id.
  - `OBSERVATION_GATES` leaves the summary unchanged (negative control
    included).
  - DONE only with `end_recorded`; a completion-only ledger → UNKNOWN;
    `stage_of`; the renderers.
  - **GateSummaryCache write-between-reads repro**, plus a fresh-stat control.
  - **Packed:**
    - built with a real `zip-old` pack and a spy: one decompression while the
      bundle is unchanged, a re-read on replacement, a loose copy winning
      immediately, errors and misses not memoized;
    - a packed fresh record → done, `phase_for` DONE, listed by the DONE stop
      and not by POSTIMPL; without a record → archived.
  - `task_completion` matrix.
- **`tests/test_workflow_done_record.sh`** (scratch repo + bare remote):
  - **Ordinary completion:**
    - after the real archive (`COMMITTED:hA`, a frontmatter `arc_` id, body
      byte-identical even with `archival_id:` / `updated_at:` example lines in
      it), the monitor check reads **archived**;
    - after the record with the remote unreachable: exit 0, the push failed,
      the pass committed, and the check reads **done**.
  - **Stale records** (same minute pinned with a `date` PATH shim; no
    sleeping):
    - revert, then record with hA → `not_archived`, no change;
    - re-archive (hB) → record with hA → `stale_archival`; record with hB
      lands;
    - an hA pass, then revert and re-archive → reader false, check archived.
  - **id generation failure** (an `od` shim) on a last-child + parent
    fixture: both archived, no ids (old ones dropped), warnings, exit 0.
  - **Content preservation** (the `after_read` seam, under both backend
    settings):
    - an independent edit appended to the file after the read → our block
      lands after it, and the edit is byte-intact. The worktree blob ≠ `X` →
      `GATE_RECORD_UNCOMMITTED:target_changed`, with **no commit and no push**
      (HEAD and the remote unchanged);
    - an independent edit appended after our write (through the recorder's
      `post_verify` seam) → the candidate ≠ `X` → `candidate_mismatch`, with no
      commit, no push and the edit intact;
    - a replacement by a newer archival that carries its own valid pass →
      `target_replaced`; the newer file is byte-identical and still reads
      done;
    - a move to active → `target_replaced` or `target_moved`; the archived
      path is absent and the active copy byte-identical;
    - the `before`-guard variant: the newer archival is in place before the
      helper opens → `stale_archival`, untouched.
  - **Commit candidate**, in legacy and data-worktree modes, each also under a
    **spaced project root**:
    - success commits exactly `B`, and an unrelated staged path stays staged
      and uncommitted;
    - the `post_verify` seam deletes or replaces the file →
      `candidate_mismatch`, HEAD unchanged, no push, and the unrelated staged
      path preserved.
  - Seam inert without the marker.
  - Bundled target untouched.
  - Codex fixture: the guarded pass is accepted, and an evidence-less
    `review_approved` is still refused.
  - `archive-ready` / `resume-point` are unchanged by the record.
- **`test_query_files_inflight.sh`:**
  - parent and child completion-only → not listed;
  - mixed / `review_requested` → listed;
  - a `status` failure → listed.
- **Merge** (the `aitask_merge` tests, with a base):
  - deletion beats a stale carrier, in both orders, including the
    older-carrying repro;
  - the same minute with different ids → the side that changed wins;
  - divergent archivals with completion history → absent and unresolved, and
    the reader on the merged text is false;
  - no base with differing sides → absent and unresolved;
  - negative control.
- **Updated suites:**
  - `test_monitor_completed_status.py` (ladder, ARCH width, session bars,
    auto-switch: archived idle excluded, archived and done awaiting chosen);
  - the rename-only monitor tests;
  - status_server, the minimonitor filter tests, the phase-row / glyph /
    colour contracts, `test_review_loop.py`, `test_workflow_phase.py`,
    `test_gate_ledger_public_api.py`;
  - the archive suite;
  - the existing ledger append suites, unchanged (ordinary appends are
    untouched).
- **Render tests** (default + fast):
  - in `workflow-end.md`, the record is the last command after the harvest,
    with `--only-if-archived-by` and unguarded;
  - the "local append" wording; no banner detection;
  - the t2536 guard stays scoped to SKILL.md;
  - pickrem and shadow.
- **Unchanged guards:** `test_gate_reentry.sh`,
  `test_review_hold_pick_sequence.sh`, `test_workflow_phase_review.py`,
  `test_workflow_phase_prompt_drift.sh`, `test_sitrep_harvest.py`,
  `test_board_workflow_phase.py`.
- **Pre-fix control** in a detached scratch worktree at HEAD, classifying
  each assertion; no stash or restore.

## Verification
- The targeted suites.
- The full Python suite with `pipefail`, reading the last line.
- shellcheck on the edited scripts.
- `aitask_skill_verify.sh`.
- `check_links.py --build`.
- Manual checks at 8c:
  - fast and default runs read ARCH through Step 9 and turn blue only at the
    record;
  - a post-archive prompt reads PROMPT;
  - a legacy pane reads ARCH;
  - `zip-old` with and without a record → ARCH / DONE (DONE stop).

## Risk

### Code-health risk: medium
- The completed set changes meaning across two TUIs and status_server ·
  medium · one predicate per tick, the bool → string change pinned,
  per-consumer tests · → mitigation: none
- A packed-lookup memo in `TaskInfoCache` · medium · loose files first, only
  successes memoized, keyed on every candidate identity, spy test ·
  → mitigation: none
- New archive-only scalar `archival_id` · low · `archived_reason` precedent,
  prefixed string, frontmatter-scoped writes, base-aware merge (absent when
  ambiguous), never blocks archival · → mitigation: none
- Guarded recording is append-only and best-effort, with a bounded stale
  observation possible on a concurrently moved inode (never DONE, never
  in-flight) · low · documented; wider writer coordination is t1678 / t2170 ·
  → mitigation: none
- The guarded commit depends on git's `--only` temporary index reaching
  `GIT_EDITOR` · low · fails closed (no commit, no push), pinned in both repo
  modes · → mitigation: none
- New `PHASES` member DONE; crowded palette; GateSummaryCache key change ·
  low · audit, measurements, repro test · → mitigation: none
- Shared in-flight files · medium · the archive edit is gated last with
  stop-and-ask; edit-time gates elsewhere · → mitigation: none

### Goal-achievement risk: low
- A run reads ARCH between archival and its record · low · chosen by the user
  · → mitigation: none
- If t2537 holds `aitask_archive.sh` for a long time, DONE waits on it · low ·
  everything is ARCH meanwhile · → mitigation: none
- applink carries only DONE · low · → mitigation: status_protocol_archived_member
- Older rendered skills end at ARCH · low · by design · → mitigation: none

### Planned mitigations
- timing: after | name: status_protocol_archived_member | type: enhancement | priority: low | effort: medium | inline_risk: medium | added_complexity: medium | addresses: applink/status_server carries only DONE; ARCH panes are not on the wire | desc: Add an `archived` pane-id set beside `completed` in the status-server stream frame (`monitor/status_protocol.py` validators/serializer, `status_server._build_frame` from `task_completion == COMPLETION_ARCHIVED`, `aidocs/applink/protocol.md`), version-compatible (optional member), plus a cross-repo note to the mobile app project so it can render the non-blue archived state | created: t2579

## Post-Review Changes (summary)
- **Rounds 1–2:**
  - the record runs last, after the harvest;
  - per-archival identity;
  - packed recognition and the memo, with a packed DONE through the filter;
  - the GateSummaryCache identity key;
  - in-flight eligibility;
  - the board docs page;
  - target-bound persistence.
- **Round 3:** `workflow_done` became record-only; identity is archive
  metadata that never blocks archival; the bespoke git plumbing was dropped;
  seams use the two-condition pattern.
- **Round 4:** base-aware `archival_id` merge (absent when ambiguous); the
  `arc_` prefix; frontmatter-scoped writes.
- **Round 5:** the commit uses a git candidate check (`--only --edit` +
  editor helper).
- **Round 6:**
  - validation runs on the exact bytes of the descriptor that is then
    written;
  - safe `GIT_EDITOR` quoting with a spaced-root fixture.
- **Round 7:**
  - the guarded writer is append-only (`O_APPEND`, no `O_CREAT`, the existing
    formatter). There is no rollback, truncation, rename or link; a mismatch
    or partial write skips persistence and the reader rejects it.
  - The stale-observation bound is documented.
  - Scope is bounded to best-effort recording; framework-wide coordination
    stays with t1678 / t2170.
  - The test matrix was cut to the focused cases.

- **Round 8:** restored `GATE_APPENDED:<path>|<expected blob>` (from `D` +
  suffix). The worktree re-verify and the git candidate are both compared to
  that blob, and a mismatch skips persistence without touching existing
  edits. The independent-edit fixture asserts no commit and no push.

## Implementation deviations

- `gate_ledger.has_checkpoint_markers` became `has_markers_beyond_workflow_end`:
  only a ledger made solely of `workflow_done` blocks reads UNKNOWN. A
  `review_requested`-only ledger keeps its existing PLAN reading (the phase
  lifetime table pins it).
- The DONE phase mark reuses `mark_glyphs.MARK_CHECKED` (already ratified), not
  a new `✓` literal; the single-source glyph test resolves the constant name.
- `GateSummaryCache` keeps the fail-closed missing-file path for an info with
  no `file_identity` (hand-built infos), alongside the identity key.
- The shadow `SKILL.md.j2` DONE line landed after the file became clean
  (DONE routes to `impl-challenge.md`, its stage being POSTIMPL).
- `archival_id` is stamped inside the required status rewrite
  (`archive_set_status_done`, replacing the `status:` sed): one awk pass sets
  `status: Done` and drops / inserts the id in the frontmatter (before its
  closing `---`, not after `updated_at`). A failed write leaves the file
  unchanged and stops archival, as the status sed always did; a failed id
  generation only warns. It runs in the write path, so t2537's
  `--validate-only` never generates one.
- Pre-existing, out of scope: `archive_metadata_update`'s `updated_at` /
  `completed_at` rewrite is not frontmatter-bounded (it rewrites a body
  `updated_at:` line too); the e2e fixture body therefore carries only an
  `archival_id:` example line.
- Pins updated: the gate-lock section count (4) in
  `test_gate_lock_characterization.sh`; `archival_id` registered as an
  `OTHER_WRITERS` field in `tests/lib/docs_vocabulary_scan.py`; Guard 6 in
  `test_workflow_end_banner_contract.sh`.
- The data-worktree fixture in `test_workflow_done_record.sh` is a hand-built
  orphan worktree with symlinks (no `info/exclude` entry, which every worktree
  shares).

## Implementation review fixes (round 1)

- The guarded entry point (`aitask_gate.sh append --only-if-archived-by`,
  `aitask_gate_record.sh --only-if-archived-by`, `gate_ledger.append_guarded`)
  accepts only `workflow_done pass`: it bypasses the attended-approval evidence
  check, so any other gate or status is refused before a write.
- Clean-path precondition: the writer skips (`target_dirty`) unless the
  archived path's index entry equals `HEAD`'s blob, and the Python writer
  requires the bytes it reads to hash to that blob (`base_blob`); the recorder
  re-checks the index entry before `commit --only`. A pre-existing draft or a
  staged-only edit is never carried into, or lost by, the record's commit.
- `_resolve_packed`: any lookup error voids a hit (a fallback `.tar.gz` hit
  beside a corrupt preferred `.tar.zst` is unreadable, never DONE, never
  memoized).
- The id stamping moved into the required status rewrite (see deviations).
- `cmd_inflight`: parameter expansion instead of a `basename` fork per file.
- Test fixes: shared explicit `run=` for the blob comparison; data-worktree
  fixture setup checked (no fatal pathspec on an untracked `aiplans/`), the
  data branch published; a pre-push hook marker asserts no push on every
  refusal / uncommitted path and a push on success; stale-archival fixtures
  commit the newer archival.

## Implementation review fixes (round 2)

- File modes: blob ids do not carry them, so a staged-only executable-bit
  change was lost and an unstaged one committed. The writer adds path-scoped
  `git diff --quiet HEAD` and `git diff --cached --quiet HEAD` checks (blob
  checks kept); the recorder requires a clean `--cached` diff and the
  worktree's mode to equal `HEAD`'s, and passes that mode to the candidate
  helper, which now checks blob and mode. Tests: unstaged and staged-only
  mode changes (both repo modes, when `core.filemode` is on) and a
  `post_verify` chmod; three mutants confirmed caught. Every mode case,
  the `post_verify` chmod included, runs only when `core.filemode` is on
  (124/124 with it forced off, 148/148 with it on).

## Post-implementation
Step 9: commit by path only, with
`enhancement: Turn the done glyph blue only when the workflow records its end (t1925)`.
Then run the gates and archive. After landing, send the note to t2285.

## Final Implementation Notes
- **Actual work done:** As planned. A record-only `workflow_done` gate
  (observation, `OBSERVATION_GATES`) is written last on the Workflow End
  `## Complete` path by `aitask_gate_record.sh --only-if-archived-by
  <commit> <id> workflow_done pass`, bound to a per-archival
  `archival_id: arc_<16 hex>` that `aitask_archive.sh` stamps inside its
  required status rewrite. Reader `gate_ledger.workflow_end_recorded`; DONE
  display phase (`stage_of` POSTIMPL); `task_completion()` (DONE / ARCHIVED)
  shared by monitor, minimonitor and status_server (`completed` = DONE only);
  ARCH badge, legends and session-bar counters; POSTIMPL mark in umber
  `#9c5b13`, DONE `✓` blue; minimonitor DONE filter stop; packed-task
  recognition with a bundle-identity memo; GateSummaryCache keyed on
  `info.file_identity`; in-flight skips `workflow_done`-only ledgers;
  base-aware `archival_id` merge (absent when ambiguous); skill text, goldens,
  remote prerenders, site docs and aidocs.
- **Deviations from plan:** see "Implementation deviations" and the two
  "Implementation review fixes" sections above (guarded path restricted to
  `workflow_done pass`; clean-path precondition including file modes; any
  bundle lookup error voids a hit; id stamping folded into the status
  rewrite; `has_markers_beyond_workflow_end`; `MARK_CHECKED` reuse).
- **Issues encountered:** nested heredoc terminators in edit scripts (moved
  to scratch files; one partial run had no side effects, verified);
  `git mv -q` / `git revert -q` are not valid options (fixtures fixed and
  setup steps now asserted); stale local renders of the default profile.
- **Key decisions:** append-only best-effort writer, no rollback; ARCH is
  non-blue and excluded from idle auto-switch while PROMPT still wins;
  aitask-web-merge writes no record; the record runs under every profile.
- **Documentation review:** 9 pages, one round, all `current`, link check
  passed. Site pages (monitor reference/how-to, minimonitor reference/how-to,
  board reference, development/task-format): level=ok prose=ok
  reader=not-run(not-beginner) claims=ok; claims corrected in the round:
  task-format ("every task file", the exact merge rule) and the monitor
  reference POSTIMPL row (also archived tasks without the record). aidocs
  (monitor_idle_and_prompt_detection, shadow_agent, gates/ledger-driven-reentry):
  level=findings:1 prose=ok reader=not-run(untagged) claims=ok; finding "no
  `depth` field" left as is (no aidocs page carries one; convention change out
  of scope); a stale packed-lookup claim and the archive-write claim were
  corrected, and emphasis/em-dash prose fixed.
- **Upstream defects identified:**
  - `.aitask-scripts/aitask_archive.sh:229-232` — `archive_metadata_update`'s `updated_at` / `completed_at` rewrite is not frontmatter-bounded: a body line starting `updated_at:` is rewritten and gets a `completed_at:` line inserted after it
  - `.aitask-scripts/monitor/frozen_fleet_dialog.py:64` — `"bold bright_blue"` is a Rich colour name Textual cannot parse, so the style is silently inert; fails `tests/test_textual_markup_colours.py::test_no_unparsable_style_token_outside_the_waivers`
