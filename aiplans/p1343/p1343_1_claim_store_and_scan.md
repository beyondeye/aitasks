---
Task: t1343_1_claim_store_and_scan.md
Parent Task: aitasks/t1343_parallel_agent_file_conflict_advisory.md
Sibling Tasks: aitasks/t1343/t1343_2_plan_file_list_workflow.md, aitasks/t1343/t1343_3_minimonitor_overlap_mark.md
Archived Sibling Plans: aiplans/archived/p1343/p1343_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-21 17:04
---

# t1343_1: Claim store, list parser and overlap scan

Written at the parent split on 2026-12-18, then verified against the code and revised after review on 2026-12-21. The approved parent design is `aiplans/p1343_parallel_agent_file_conflict_advisory.md`.

## Context

Many agents edit one shared checkout, and `git status` shows that a file is dirty but never which task dirtied it. Parent t1343 adds an advisory signal: each running task declares the files it will edit, a scan compares the declarations, and minimonitor shows the result. Nothing in this feature blocks, sends keys or stops an agent.

This child is the foundation: the list parser, the shared claim store, the read interface, the scan and the `ait claims` command. It changes no workflow text and no TUI. Children 2 and 3 depend on it. So do t2554_3, which adds its own observed-edit records through the generic `update_json` writer and extends the reader, and t1719.

Decisions from the parent that bind this child:

- Declarations come only from a `## Files to change` list in the plan. Prose never creates a claim.
- Claims live in a gitignored store under `.aitask-gates/<task_id>/claims/` in the main checkout (`.aitask-gates/` is already in `.gitignore`).
- The warning before implementation belongs to t1719.
- The signal is advisory. Nothing blocks, sends keys or stops an agent.
- The scan never calls the gate probe (`probe_gate_source`) or the git history map (`_batch_map`).

## Verification findings (2026-12-21)

- Every referenced helper still exists with the expected shape: `probe_lock_source`, `probe_status_source`, `classify_liveness`, `resolve_corpora`, `task_file_for` and `plan_path_for` (`lib/parallel_admission_collect.py`); `tier`, `InflightClaim` and `MAX_CLAIM_AGE_S` (`lib/parallel_admission.py`); `encode_path` (`lib/parallel_admission_vocab.py`, which encodes only `%` and `|`); `phase_from_ledger_text` (`lib/workflow_phase.py`, where no ledger gives `UNKNOWN`); `ait_main_worktree_root --same-repo` (`lib/data_symlinks.sh`); `_CHECKBOX_RE`, `plan_covers` and `plan_closed` (`aitask_questions/projection.py`); `Store(directory, project)` and `Store.snapshot(session_id, path)` (`aitask_questions/store.py`); and `run_bounded` (`lib/bounded_run.py`).
- Timings on this repository: the lock probe over 34 locks takes 0.04 s, the status probe 0.01 s, the corpora 0.01 s, liveness 0.12 s, and `git status` takes 8 ms in both untracked modes. The 1 s budget holds.
- `projection.py` is a package module (`from .errors import ...`). `file_claims.py` puts `.aitask-scripts/` on `sys.path` and imports `aitask_questions.projection` and `aitask_questions.store`. `aitask_questions/__init__.py` holds only a docstring.

**Changes from the split-time plan, each verified:**

1. **Allowlists move to t1343_2.** `aidocs/framework/aitasks_extension_points.md` says to allowlist a helper only when a skill invokes it, and t1343_2 adds the first skill calls. Another session also has uncommitted edits (`aitask_plain_words.sh`) in all five allowlist files.
2. **`restamp` ships here** (t1343_2 lists it as this child's interface). It is bound to the approved snapshot (section 6).
3. **`claims` joins the update-check skip list in `ait`**, because its stdout is a line protocol.
4. **Paths have one canonical spelling** (`canonical_path`, section 2). Traversal, absolute paths, outer whitespace and control characters are rejected before normalization. `./`, `.` segments and repeated `/` are folded, so equivalent spellings compare equal everywhere. This matches `plan_paths.extract`, which already strips a leading `./`. Output paths are encoded with `encode_path`.
5. **Shared registry contract.** The checkout acceptance criterion is reconciled: separation is shown through generic records and `list_records`, and observation path lookup belongs to t2554_3 (section 3). The contract was checked against t2554_3, `aiplans/p2554_...` "Minimal design" and `aidocs/framework/edit_hook_feasibility.md`. This child ships only the generic part: storage, owner and name rules, the `update_json` writer, checkout validation, declaration timestamps, a cleanup that touches nothing but declarations, and a declaration reader that reports gaps. **Deferred to t2554_3:** any observation schema, an observation writer or merge helper, an `observed` row kind, the hook itself, and grading. One requirement for t2554_3 is written down in the docs instead of being built here: each latest path timestamp must be stored with the evidence for that same edit. A mutable session-wide evidence field could attribute older paths to newer evidence. Nothing deletes `.aitask-gates/<id>/` today (checked with grep), so foreign records survive archival. Child 2's archive step removes `declared.json` only.
6. **The status probe can report `ok` while dropping tasks.** This was reproduced in a scratch tree: `_read_frontmatter` swallows `OSError`, and `os.walk` has no `onerror`, so an unreadable Implementing file and an unreadable child dir were silently omitted. The fix is an opt-in strict mode (section 5a). Existing callers keep the old behaviour.
7. **An empty section is not a declaration.** Only a sole `- none` bullet declares that nothing will change (section 2).
8. **`UNCLAIMED` lists each untracked file** with `--untracked-files=all`. The `normal` mode collapses a new dir to `?? dir/` (reproduced).
9. **`git status` output is read as bytes.** `_git` uses `text=True`, so a non-UTF-8 name raises `UnicodeDecodeError` outside its caught exceptions. A raw newline in a name would also break the line protocol, because `encode_path` encodes only `%` and `|` (section 5).
10. **The snapshot refresh runs under `run_bounded`** with an overall deadline. Before this change only the individual probes had timeouts (section 5).

## Files to change

- `.aitask-scripts/lib/file_claims.py` (new)
- `.aitask-scripts/aitask_claims.sh` (new)
- `.aitask-scripts/aitask_questions/projection.py`
- `.aitask-scripts/lib/parallel_admission_collect.py`
- `ait`
- `tests/test_file_claims.py` (new)
- `tests/test_claims_cli.sh` (new)
- `aidocs/framework/file_claims.md` (new)
- `CLAUDE.md`

## Reference files

- `.aitask-scripts/lib/parallel_admission_collect.py`: probes, `classify_liveness`, `resolve_corpora`, `task_file_for`, `plan_path_for`.
- `.aitask-scripts/lib/parallel_admission.py`: `tier()`, `InflightClaim`, `MAX_CLAIM_AGE_S`.
- `.aitask-scripts/lib/parallel_admission_vocab.py`: `encode_path`.
- `.aitask-scripts/lib/relations_spool.py`: the `fcntl.flock` precedent.
- `.aitask-scripts/lib/bounded_run.py`: `run_bounded`, `effective_grace`, `GRACE_ENV`.
- `.aitask-scripts/aitask_questions/store.py`: `Store`, `snapshot`. `.aitask-scripts/aitask_gate.sh`: `_approval_verdict`, `delegate_python_approval`, `_questions_project_dir`.
- `.aitask-scripts/aitask_parallel_admission.sh`: the wrapper shape.

## Implementation

### Pre-phase (risk mitigations)

1. [projection_equivalence_check] Before touching `projection.py`, run `bash tests/test_gate_codex_approvals.sh` and record its pass/fail summary as the baseline. Do not stash or restore anything to get it. Write `ProjectionEquivalenceTests` in `tests/test_file_claims.py` first. For every `aiplans/**/*.md` file and crafted checkbox cases (`- [x]`, `* [X]`, `1. [ ]`, `2) [x]`, indented boxes, a box in prose, `[x]` that is not a list item), assert `normalize_bookkeeping(b) == re.sub(old_pattern, rb"\1 \2", b)`, where `old_pattern` is a literal copy of the current `_CHECKBOX_RE`. Also assert that `plan_covers` and `plan_closed` give the same answers as reference copies of the old functions on pairs built from those files. After step 1, re-run the approvals test and confirm the summary matches the baseline.

### 1. `projection.py`: one normalization rule

Add `normalize_bookkeeping(data: bytes) -> bytes`, which is `_CHECKBOX_RE.sub(rb"\1 \2", data)`. Rewrite `plan_covers` and both normalization sites in `plan_closed` to call it. Behaviour stays byte-identical.

### 2. The list in a plan (`parse_files_section(text)`)

```markdown
## Files to change
- `docs/user guide.md`
- `lib/new_helper.py` (new)
- `tests/golden/skills/` (everything below it)
```

- The section is a level-2 heading that is exactly `## Files to change` and ends at the next heading of level 1 or 2. Fenced blocks (```` ``` ```` / `~~~`) are skipped when looking for the heading and inside the section.
- Each `-`/`*` bullet's first code span is the literal path, so spaces survive. After the span, only a `(new)` marker is read. Non-bullet lines are ignored.
- A trailing `/` makes a `subtree` entry, otherwise the entry is a `file`.
- **One canonical spelling: `canonical_path(raw) -> (path, kind)`**, used by the parser, `add`, `candidate_intent`, `claims_for_path` lookups and the `UNCLAIMED` comparison. The steps run in this order:
  1. Reject before any normalization: an empty value, leading or trailing whitespace, a control character, a leading `/` (absolute) and any `..` segment. Literal interior spaces are kept.
  2. Record the subtree marker: a trailing `/` means `subtree`.
  3. Normalize lexically, with no filesystem access and no symlink resolution. Drop `.` segments (which also strips a leading `./`), collapse repeated `/`, and drop the trailing `/`.
  4. Reject a result that is empty or `.`: a bare `./` would claim the whole repository by accident.
  5. **Re-validate the result with the step-1 checks** (outer whitespace, control characters, leading `/`, `..`). Normalization can expose interior whitespace at an edge: `./ file.py` becomes ` file.py`, and `a /.` becomes `a `. Such inputs are rejected. This makes the function idempotent: every accepted path is accepted unchanged on a second pass, so a stored path always passes a later lookup.

  So `./src/new.py`, `src//new.py` and `src/./new.py` all become `src/new.py`, and `./lib/` becomes subtree `lib`. Stored paths and output lines are always canonical. Duplicates are merged after canonicalization; when the same path appears as both file and subtree, the subtree wins.
- **An intentionally empty declaration needs an explicit marker.** Only a section whose sole bullet is `- none` (case-insensitive, nothing else on the line) is `declared` with zero entries. Any other section with zero recognized entries is `malformed` with reason `empty_section`: a bare heading, prose only, fenced examples only, or bullets that were all rejected. Such a section can never become an approved empty claim.
- `malformed` also results from an absolute path, a `..` segment, an empty path, a control character, a bullet without a code span (other than the sole `none`), `none` with any other bullet, `none` twice, or two such sections. Duplicates are merged.
- Resolution happens at declare time against `resolve_corpora` (code and task-data branches), with any exception from it caught. A file resolves when it is tracked or marked `(new)`; a subtree resolves when it is a tracked dir or marked `(new)`. Otherwise the entry gets `resolved: false` and the claim reads `partial`. A failed corpus is handled the same way.
- There is no section at all: `absent`.

### 3. The store (generic registry)

`<root>/.aitask-gates/<owner>/claims/<name>.json`, where `<root>` is the main checkout.

- The shell wrapper resolves `<root>` with `ait_main_worktree_root "$PWD" --same-repo` and passes `--root`. If that fails, it prints `CLAIMS_ERROR:no_main_root` and exits 1. Python callers use `resolve_root(start)`, which shells out to the same function.
- The owner is a task id (`^\d+(_\d+)?$`) or the reserved `_untasked`, which is set aside for task-less evidence with no schema defined here. The record name is `^[a-z0-9][a-z0-9_.-]*\.json$`. `declared.json` is reserved for declarations; every other name belongs to whichever feature writes it. Each component (`.aitask-gates`, `<owner>`, `claims`) and the target are checked with `lstat`, and a symlink is refused (`ClaimStoreRefused`).
- **Timestamps** are fixed-width ISO-8601 UTC, `YYYY-MM-DDTHH:MM:SS.ffffffZ`, so string order is time order. Use `now_ts()` and `valid_ts()`.
- **Writer:** `update_json(root, owner, name, fn, timeout_s=5)` takes `claims/.<name>.lock` with `LOCK_EX|LOCK_NB`, polling up to the timeout (then `ClaimStoreBusy`).
  - It reads the file. A missing file passes `None` to `fn`. Unreadable or invalid JSON raises `ClaimStoreUnreadable`, and the file is untouched.
  - It calls `fn(old) -> new` and writes a same-dir temp file, fsyncs it and calls `os.replace`. If `fn` returns `None`, the file is removed.
  - It touches only the one named file and its lock.
- **Checkout key and record identity (generic, no observation schema).**
  - `validate_checkout(value)` accepts an absolute normalized path with no control characters, or the literal `unknown`. The value is kept as given, never canonicalized or rewritten.
  - A record's identity is its file, `(owner, name)`, and **each record file holds exactly one checkout key**.
  - `update_json` enforces this. The new value must be a JSON object with a valid top-level `checkout`; otherwise `ClaimStoreRefused`. When the file already exists, a different `checkout` is refused with `ClaimStoreConflict`, and the file is left unchanged.
  - So the same relative path under two checkouts can only ever be two records. Writers keep them apart by giving each checkout its own record name.
  - Declarations write `unknown`.
- **Generic record reader:** `list_records(root, owner=None, checkout=None, prefix=None)` never writes and returns `(records, gaps)`.
  - Records are `{owner, name, checkout, data}` for every valid JSON object under `.aitask-gates/*/claims/` with a valid `checkout`. `data` is returned verbatim and never interpreted.
  - Given `checkout`, records with exactly that key or `unknown` are returned, each carrying its own key. `prefix` filters on name.
  - `gaps` lists `{owner, name, reason}` for unreadable, invalid or keyless files.
  - This is the public read path that demonstrates checkout preservation and separation. **Path lookup inside observation records, across checkouts, belongs to t2554_3**, which builds it on `list_records`.
- **`declared.json`:**
  - Record fields: `schema: 1`, `kind: "declared"`, `task`, `plan` (repo-relative), `section_digest` (sha256 of the raw section text), `planned_worktree` (the plan header's `Worktree:` value or null; intent only, for t1344), `written_at`, `approved_at`, `approved_plan_digest` (sha256 of `normalize_bookkeeping(plan bytes)`), `checkout`, `state` (`declared|partial|malformed`) and `reason`.
  - `entries` is a list of `{path, kind: file|subtree, state: approved|proposed, origin: plan|runtime, resolved, new, declared_at}`.
  - `declared_at` is when that path first entered the record. It is kept across later `declare` calls.
- **Verbs** (each one `update_json` on `declared.json`; the plan file is read once into a buffer, and that buffer is used for parsing and digests):
  - `declare(root, id, plan_bytes=None)`: entries already approved stay approved while the plan still lists them, and new entries are `proposed`. Runtime entries are kept; one the plan now lists becomes `origin: plan` and keeps its state. The approval fields are never touched.
  - `declare(root, id, approved=True, plan_bytes=None)`: every plan entry becomes `approved`, and `approved_at` and `approved_plan_digest` are set from that same buffer.
  - `add(root, id, paths)`: each path is passed through `canonical_path` and added as `proposed`/`runtime`. A bad path is refused (exit 2). It never edits the plan.
  - `clear(root, id)`: removes `declared.json` under its own lock and nothing else. Other files in `claims/`, their locks and the dir stay, even when one is corrupt or locked.
- Declarations store no process id; liveness comes from the task lock.

### 4. Reading

- `read_claim(root, id)` never writes. It returns a `Claim` whose state is one of `declared|partial|absent|stale|malformed|unreadable`. `stale` means the current section digest differs from `section_digest`, or the plan is missing.
- **Approval is bound to the plan text.** A missing `approved_plan_digest`, or one that differs from the current normalized digest, makes every entry read `proposed` with reason `approval_unverified`. Ticked checkboxes keep the approval.
- `candidate_intent(root, plan_file, task_id=None)` parses the plan directly, giving `proposed`/`plan` entries. With `task_id` it also merges that task's runtime entries from the store as `proposed`. It is for t1719's preflight.
- `claims_for_path(root, path, checkout=None)` returns `(rows, gaps)` and never writes. `path` is canonicalized first; a path that cannot be canonicalized raises `ValueError` (the CLI exits 2).
  - Rows are `{kind: "declared", owner, task, path, entry_kind, state, origin, checkout, declared_at, approved_at, written_at, claim_state, reason}`, one per entry matching `path` (equal, or `path` under a subtree). `state` is the effective state after the approval check.
  - Given `checkout`, rows with that key or `unknown` are returned, each carrying its key.
  - `gaps` lists `{owner, record: "declared.json", reason}` for each unreadable or invalid declaration.
  - Other record files are neither read nor reported here; `list_records` is their generic read path. t2554_3 adds its own path lookup for its kind, and the two kinds never change each other.

### 5a. Strict status enumeration (`parallel_admission_collect.py`)

- Add a keyword `strict=False` to `probe_status_source(root, task_dir="aitasks", strict=False)`. The default path stays byte-identical, so the admission checker, roadmap and replay are untouched.
- `strict=True`:
  - It walks with `os.walk(..., onerror=...)`, and the `onerror` records the failure.
  - It reads each task file with `_read_frontmatter_strict`, which calls the module-global `open`. These are the same access points the legacy path uses (`os.walk` and `open`), so a test can inject one failure into both modes by patching `parallel_admission_collect.open` (`create=True`) and `parallel_admission_collect.os.walk`. There are no strict-only seams. The reader fails on `OSError`, a decode error, a first line that is not `---`, an unterminated block, or a missing `status:` key. The status comparison itself is the existing one.
  - Any failure returns `SourceEvidence("status", "unavailable", None, "incomplete:<n>")` and an empty map. The failing paths go to a module-level `last_status_failures` list, so the `SourceEvidence` shape and the vocabulary do not change.
- The claims scan always uses `strict=True`.

### 5. Scan (`scan(root, now=None)`)

- **Population:** the union of `probe_lock_source` and `probe_status_source(root, strict=True)`, with no fetch. Each probe call is wrapped in `try/except Exception`, and an exception counts as unavailable.
  - Liveness comes from `classify_liveness(lock_meta, is_implementing, platform.node())`, then `pa.tier(InflightClaim(...), MAX_CLAIM_AGE_S, now)`.
  - `excluded` (a dead holder) drops the task. `advisory` (older than 14 days) keeps it as an advisory peer. Unknown liveness stays in.
  - The lock probe keeps a task whose lock blob is unreadable, with `{}` metadata, which reads as `unknown`. That is the safe direction.
- **Phase:** `phase_from_ledger_text(task file text)`.
- **Degraded:** if either probe is unavailable, the scan line is `SCAN:degraded` and every `TASK:` line is `unknown` with reason `probe_failed:<name>[:<reason>]`.
- **Intersections:** for each pair of tasks' effective entries, a match is file = file, a file under a subtree, or one subtree inside another. An intersection is `approved` only when both entries read approved and both tasks are blocking-tier; otherwise it is `proposed`.

| Order | Verdict | When |
| --- | --- | --- |
| 1 | `overlap` | The task has at least one `approved` intersection with a peer. |
| 2 | `clear` | Its own claim is `declared` and approved, every blocking-tier peer's is too, and it has no intersection at all. |
| 3 | `unknown` | Everything else, with a reason. |

- A confirmed overlap is never lowered by proposed pairs, undeclared peers or unverified approvals elsewhere; only a degraded or expired scan lowers it. An advisory peer never blocks `clear` by being undeclared, but its intersections are `proposed`. Every intersection gets its own sorted `PAIR:` line with `a < b`.
- **`UNCLAIMED:`**
  - It runs its own bytes-mode call, `subprocess.run(["git", "-C", root, "status", "--porcelain=v1", "-z", "--untracked-files=all"], capture_output=True, timeout=5)`, with no `text=True`.
  - Records are split on NUL. `R` and `C` records carry a second path, and both are checked.
  - Each path is decoded as strict UTF-8 and must contain no control characters. A path that fails is not printed. Instead, the scan emits one `UNCLAIMED_UNKNOWN:unsupported_names|<count>` line, and the valid paths are still listed.
  - A git failure, timeout or exception gives one `UNCLAIMED_UNKNOWN:<reason>` line and no `UNCLAIMED:` lines.
  - Each valid dirty or untracked file that intersects no scanned task's entries gets one line. Verdicts never depend on these lines.
- **Output** (paths encoded with `encode_path`):

```text
TASK:<id>|<verdict>|<phase>|<claim state>|<liveness>|<planned worktree or ->|<reason>
PAIR:<a>|<b>|<approved or proposed>|<path>
UNCLAIMED:<path>
UNCLAIMED_UNKNOWN:<reason>[|<count>]
SCAN:<ok|degraded|expired>|<generated epoch>|<reason or ->
```

- **Snapshot** (`ait claims scan --max-age N [--wait S] [--refresh-timeout T]`):
  - **One freshness predicate:** `is_fresh(generated, now, max_age) := 0 <= now - generated < max_age`. An age of exactly N is expired, and a `GENERATED` in the future (clock skew) is not fresh. Every check uses it, with `now` from the `_now` seam: the initial read, the re-check after taking the lock, each poll while waiting, and the result of a completed refresh.
  - `.aitask-gates/.claims-scan` holds `GENERATED:<epoch>` followed by the lines. A snapshot for which `is_fresh` holds is printed as-is.
  - Otherwise the caller tries `.aitask-gates/.claims-scan.lock` with `LOCK_NB`.
    - **Lock acquired:** the caller re-checks freshness, then refreshes. The parent holds the lock and runs a fresh scan as a child, `run_bounded([python, file_claims.py, "--root", root, "scan"], timeout=T)`; `T` defaults to 8. The child's `GENERATED` is its own start time. `run_bounded` adds its kill grace (`effective_grace()`, 5 s by default, less when nested via `AIT_BOUNDED_RUN_GRACE`), so the worst case is T plus the grace, and the docs say so.
    - **Publish only complete output:** exit 0, every line matching the protocol, and exactly one final `SCAN:` line. That output is written atomically (temp file plus `os.replace`) with the child's own `GENERATED`.
    - **Re-check age before printing a definitive answer.** After a successful refresh, and after any snapshot read (including one that turns fresh during `--wait`), apply `is_fresh`. If it fails, print the expired form with that original `GENERATED` and reason `refresh_too_slow` (or `snapshot_expired`). The complete result is still published, so a caller with a larger `--max-age` can use it. Only a result that passes `is_fresh` is printed with its verdicts. The docs note that `--max-age` should exceed the usual refresh time.
    - **Refresh failed:** on `TimeoutExpired`, a non-zero exit or incomplete output, nothing is published, the lock is released, and the caller prints the expired form with reason `refresh_timeout`, `refresh_failed` or `refresh_incomplete`.
    - **Lock busy:** the caller polls up to `--wait` seconds (default 2) for a fresh snapshot.
  - **Expired form:** `SCAN:expired|<old generated>|<reason>`, plus every old `TASK:` line rewritten to `unknown` with reason `snapshot_expired`, and no `PAIR:` lines. No `clear` or `overlap` from an expired snapshot is ever printed.
  - Without `--max-age`, the scan runs in-process, fresh, and leaves the snapshot alone.

### 6. `aitask_claims.sh`, `restamp` and `ait`

- `aitask_claims.sh` follows the `aitask_parallel_admission.sh` shape: `set -euo pipefail`; it sources `lib/aitask_path.sh`, `lib/python_resolve.sh` and `lib/data_symlinks.sh`, resolves the root, then calls `exec "$PYTHON" lib/file_claims.py --root "$root" <verb> ...`.
- **`restamp <id>`, bound to the approved snapshot.** This adds no new approval storage, locking or lifecycle.
  1. The shell runs `aitask_gate.sh approval-check <id> plan_approved` once and passes the line to Python, together with the same `--questions-project` (`_questions_project_dir` logic) and `--questions-state` (`AIT_QUESTIONS_STATE_DIR`, then `XDG_STATE_HOME`, then `~/.local/state/aitasks/questions`) that `delegate_python_approval` uses.
  2. Python reads the plan file **once** into `buf`.
  3. Only when the line is `APPROVAL:FRESH|<occ>|…` or `APPROVAL:BOOKKEEPING|<occ>|…` with a non-`-` occurrence, and the state database exists, does it open `Store(state_dir, project)` and call `snapshot(occ, <repo-relative plan path>)`.
  4. If `normalize_bookkeeping(snapshot) == normalize_bookkeeping(buf)`, it calls `declare(approved=True, plan_bytes=buf)`, so the digest it stamps is the one it compared.
  5. Anything else falls back to a plain `declare(plan_bytes=buf)`, which keeps the recorded digest and grants no new approval: a mismatch, a `QuestionError`, any other exception, a missing database, `PROFILE`, `STALE`, `NOTES`, `UNBOUND` or `PREPARED`.
  6. Output: `RESTAMPED:<id>|approved|<verdict>` or `RESTAMPED:<id>|unverified|<verdict or reason>`.
- **Other verbs:** `declare <id> [--approved]`, `add <id> <path>...`, `clear <id>`, `show <id>`, `path <path> [--checkout K]`, `scan [--max-age N] [--wait S] [--refresh-timeout T]`.
- `path` prints:
  - `ROW:declared|<owner>|<path>|<state>|<checkout>|<declared_at>|<approved_at or ->` for each row;
  - `GAP:<owner>|<record>|<reason>` for each gap;
  - `PATH_EMPTY:` when nothing matched. `PATH_EMPTY:` never means "free".
- Output lines: `DECLARED:<id>|<state>|<approved n>|<proposed n>`, `ADDED:<id>|<path>`, `CLEARED:<id>|<removed|absent>`. Content states exit 0, misuse exits 2, and a store refusal or busy store exits 1 with `CLAIMS_ERROR:<reason>`.
- In `ait`, add a `claims` dispatch line, a help line under Task Management, and `claims` in the update-check skip list.

### 7. Docs

- `aidocs/framework/file_claims.md` covers:
  - the list grammar, including the `none` rule and the canonical path rule;
  - the store layout and the owner, name and timestamp rules;
  - the `update_json` contract and the checkout key;
  - the generic registry contract: record identity and the one-checkout-per-file rule, `list_records`, what `clear` and archival keep, what stays in t2554_3 (observation schema, writer and cross-checkout path lookup), and the per-path evidence-binding requirement;
  - the read API, its gaps, and the verdict table, which uses declarations only;
  - the strict enumeration, the output protocol including `UNCLAIMED_UNKNOWN`, and the snapshot rules: the refresh deadline plus grace, and the single `is_fresh` predicate (age equal to N is expired) applied before any verdicts are printed;
  - `restamp`'s snapshot binding;
  - the limits below.
- Add a one-paragraph pointer to `CLAUDE.md` under "Planning / Testing / Code Conventions".

### Post-phase (risk mitigations)

1. [verdict_decision_table_test] In `VerdictDecisionTableTests`, run `scan` over every combination of five inputs:
   - the task's own claim state: `declared-approved`, `declared-none-approved`, `declared-unverified`, `partial`, `absent`, `stale`, `malformed`, or `malformed-empty-section`;
   - one peer's claim state, from the same set;
   - the intersection: `none`, `proposed` or `approved`;
   - the peer tier: `blocking` or `advisory`;
   - the scan state: `ok`, `degraded` or `expired`.

   Infeasible combinations are skipped by a stated rule (for example, an `approved` intersection needs both sides approved). Each case asserts:
   - (a) `clear` only when own is approved-declared (including a sole `none`), the peer is approved-declared or advisory, the intersection is `none` and the scan is `ok`;
   - (b) `overlap` only when the intersection is `approved`, both tiers are blocking and the scan is `ok`;
   - (c) a degraded or expired scan always gives `unknown`;
   - (d) one `PAIR:` line per intersection on an `ok` scan.

   The expected answers come from these rules written independently in the test, never from the module's own verdict function.
2. [collect_seam_contract_test] In `SeamContractTests`, use `inspect.signature` to check every name `file_claims.py` uses from other modules, listed in one `EXTERNAL_SEAMS` tuple:
   - `parallel_admission_collect`: `probe_lock_source(root)`, `probe_status_source(root, task_dir, strict)`, `classify_liveness(lock_meta, is_implementing, local_host)`, `resolve_corpora(root)`, `task_file_for(root, task_id)`, `plan_path_for(root, task_id)`;
   - `parallel_admission`: `tier(claim, max_claim_age_s, now)`, `InflightClaim` (fields `ref`, `liveness`, `claim_at_s`, `claim_age_reason`), `MAX_CLAIM_AGE_S`;
   - `parallel_admission_vocab.encode_path`, `workflow_phase.phase_from_ledger_text`, `aitask_questions.projection.normalize_bookkeeping`, `aitask_questions.store.Store.snapshot(session_id, path)` and `bounded_run.run_bounded(cmd, timeout)`.

## Tests

`tests/test_file_claims.py` uses unittest and calls the module directly. Git fixtures are scratch repos under a private `TMPDIR`. The probes are rebound through module seams (`_LIVENESS`, `_LOCAL_HOST`), the module-global `open` and `os.walk` access points shared by both enumeration modes, or monkeypatched functions.

- **Parser:** spaces, `(new)`, subtree, `none`, fences, duplicates, traversal, absolute paths, control characters, a bullet without a span, two sections. From the t2554 example: claiming `docs/user guide.md` makes no claim on `guide.md`, and `docs/context.md` in prose makes none.
- **Canonical paths:**
  - Two tasks, each with an approved `(new)` claim, one spelled `src/new.py` and the other `./src/new.py`, are both `overlap` with one `PAIR:…|approved|src/new.py`. With `src//new.py` and `src/./new.py` the result is the same.
  - An approved subtree `./src/` against an approved file `src/new.py` is an `overlap` on `src/new.py`.
  - `add <id> ./src/new.py` stores `src/new.py`, and `claims_for_path("./src/new.py")` finds it.
  - `docs/user guide.md` keeps its interior space.
  - Each of these is `malformed`: `../x`, `src/../x` (rejected before normalization, never folded to `x`), `/abs`, `./`, `.`, ` src/a.py` and `src/a.py ` (outer whitespace).
  - The same path declared as file and as subtree becomes one subtree entry.
  - **Round trip:** `./ file.py`, `a /.`, `./ dir/` and `x/./ ` are rejected (exposed edge whitespace). Every accepted case in this list and in the parser tests satisfies `canonical_path(canonical_path(x)) == canonical_path(x)`, with the subtree kind kept when the canonical subtree is passed back with its `/`. A stored path from `declare` and `add` passes `claims_for_path` unchanged.
- **Empty sections:**
  - A sole `- none` gives `declared` with zero entries.
  - Each of these gives `malformed`/`empty_section`: a bare heading, a heading followed directly by another heading, prose only, a fence holding only `- \`a.py\``, and bullets that were all rejected. So do `none` with a path and `none` twice.
  - In the scan, a peer whose approved record is an empty section prevents `clear`; an approved sole `none` allows it.
- **Strict enumeration** (failures simulated deterministically, injected the same way into both modes):
  - **Read failure:** patch `parallel_admission_collect.open` (`create=True`) with a wrapper that raises `PermissionError` for one lockless `Implementing` file and defers to the real `open` otherwise.
  - **Traversal failure:** patch `parallel_admission_collect.os.walk` with a wrapper around the real walk. It drops `aitasks/t5` from the walk and, if an `onerror` was passed, calls it with an `OSError` for that dir. Without `onerror`, that matches the legacy default of silently skipping.
  - **Real-file fixtures:** an unterminated frontmatter and one with no `status:`.
  - In strict mode each fixture gives `SCAN:degraded` and every `TASK:` `unknown` with reason `probe_failed:status:incomplete:<n>`.
  - A `chmod 000` variant runs in both modes too, skipped when `os.geteuid() == 0`.
  - **Negative control:** each fixture, under the same patches, is also run through the non-strict `probe_status_source(root)`, asserting its actual legacy result one fixture at a time:
    - unreadable file: `ok`, task omitted;
    - unreadable dir: `ok`, its tasks omitted;
    - unterminated frontmatter with `status: Implementing`: `ok`, task **included** (the old reader keeps parsing to end of file);
    - missing `status:`: `ok`, task omitted.

    Existing callers are not changed, and `tests/test_parallel_admission*.py` must still pass.
- **Untracked and odd filenames:**
  - A new `pkg/` holds `pkg/a.py` (approved-declared) and `pkg/b.py` (undeclared). The scan prints `UNCLAIMED:pkg/b.py`, with no line for `pkg/` or `pkg/a.py`.
  - A rename whose new path is declared prints no `UNCLAIMED`.
  - An untracked `bad\nname.py` and a non-UTF-8 name (`b"caf\xe9.py"`, created where the filesystem allows it) give exactly one `UNCLAIMED_UNKNOWN:unsupported_names|2`. Every other line still parses as protocol, the other `UNCLAIMED:` lines are unchanged, and every `TASK:` verdict equals the verdict without those files.
  - A failing `git status` (seam) prints `UNCLAIMED_UNKNOWN:` and leaves the verdicts unchanged.
- **Store:** two concurrent writers (processes using `update_json`) both survive. A corrupt file is kept and raises. A symlinked `claims` dir is refused. A linked worktree writes to the main checkout (in the CLI test).
- **Mixed precedence:** A and B both have `shared.py` approved, and A has `extra.py` proposed against B's approved `extra.py`. Both tasks are `overlap`, and both `PAIR:A|B|approved|shared.py` and `PAIR:A|B|proposed|extra.py` are printed. Three-peer variant: A and B are approved on `shared.py`, C on `extra.py`, and A has `extra.py` proposed. A and B are `overlap`, C is `unknown`, `PAIR:A|C|proposed|extra.py` is printed, and there is no B-C pair.
- **Scan:** each verdict row. An undeclared live peer blocks `clear`. A dead holder is excluded, while unknown liveness is kept (negative control). A failed probe is never `clear`. An undeclared advisory peer does not block `clear`.
- **Snapshot:**
  - A `clear` snapshot expires, then a new overlapping claim appears while another process holds the refresh lock. The caller gets `unknown`/`snapshot_expired`, never the old `clear`.
  - A stalled lock holder with `--wait` is bounded. A re-read keeps the original `GENERATED:`.
  - **Stalled worker:** patch `_refresh_cmd` to sleep, with `--refresh-timeout 1` and `AIT_BOUNDED_RUN_GRACE=1`. The call returns within T plus the grace plus 1 s, prints the expired form with `refresh_timeout`, publishes nothing, and leaves no child behind (the process group is gone). A second caller then acquires the lock and publishes a fresh snapshot.
  - **Incomplete output:** a child that exits 0 without a final `SCAN:` line is not published (`refresh_incomplete`).
  - **Exact boundary** (controlled `_now`): with `--max-age 10`, a snapshot aged 9.999 s prints as-is. One aged exactly 10 s takes the refresh path, and with the lock held elsewhere and no fresh result within `--wait` it prints the expired form. A completed refresh whose result is exactly 10 s old at return prints the expired form. One with a `GENERATED` 1 s in the future is not fresh. Each check site (initial read, re-check under the lock, wait poll, post-refresh) is driven to the boundary once.
  - **Slow success:** patch `_refresh_cmd` to a child that records its start, sleeps 2 s, then prints a complete `clear` result with `GENERATED` set to its start. Call with `--max-age 1 --refresh-timeout 10`.
    - Output: `SCAN:expired|<child start>|refresh_too_slow`, every `TASK:` `unknown`, and no `clear`.
    - The snapshot file is published with the child's original `GENERATED`.
    - An immediate call with `--max-age 60` prints that snapshot as-is, with the same `GENERATED`.
    - Time is driven by a patched `_now` seam, so the test is deterministic.
- **`add`:** entries survive `declare` and are promoted to `origin: plan` when the plan lists them.
- **Resumed candidate, end to end:** A is approved, runs `add X` and pauses, then B gets X approved. `candidate_intent(A's plan, A)` includes X as `proposed`. The scan prints `PAIR:A|B|proposed|X`, and A is `unknown`. Without `task_id`, X is absent (control).
- **Approval digest:** the same list with changed plan text reads `approval_unverified`. Ticked checkboxes stay approved. A plain `declare` after a text change keeps the old digest. A claim with no digest is unverified.
- **`restamp`** (a real `Store` in a scratch state dir, with a session bound to the plan):
  - An unchanged plan stamps `approved` with the digest of the compared buffer.
  - A checkbox-only change still stamps `approved`.
  - A concurrent revision, where the plan is rewritten between `approval-check` and the read (simulated by feeding a `FRESH` line for the old snapshot and writing new text), leads to a plain `declare`: the old digest is kept, the claim reads `approval_unverified`, and the output is `RESTAMPED:…|unverified|…`.
  - A missing snapshot, a missing database, a `-` occurrence, `PROFILE` and `STALE` each lead to a plain `declare`.
- **Checkout key** (the task's acceptance criterion, demonstrated through the generic contract with opaque fixtures):
  - Write `foreign_a.json` (`checkout: "/repo/A"`) and `foreign_b.json` (`checkout: "/repo/B"`) under task A through `update_json`. Both hold the same opaque payload, which names relative path `src/x.py`.
  - Both files are kept. `list_records(root)` returns both, each with its own key and its `data` verbatim. `list_records(checkout="/repo/A")` returns only `foreign_a.json`, plus any `unknown`-keyed record such as A's `declared.json`.
  - Rewriting `foreign_a.json` with `checkout: "/repo/B"` raises `ClaimStoreConflict`, and the file is unchanged.
  - A record written with `unknown` reads back as `unknown`.
  - A malformed key (relative, with `..`, with a control character, or empty) and a value with no `checkout` are refused, and nothing is written.
  - For declarations, `claims_for_path` rows carry `checkout: unknown`.
- **Registry compatibility** (`RegistryCompatibilityTests`, generic, with no observation schema):
  - **Foreign records are left alone.** Write `foreign_s1.json` under task A and `foreign_s2.json` under `_untasked` through `update_json` (opaque JSON with a `checkout`), then declare A, add a path, clear A and declare A again. Each foreign file stays byte-identical throughout.
  - **Corrupt and locked foreign records.** Repeat with one foreign file corrupt and one locked by another process: `clear` and `declare` still succeed, and both files are untouched.
  - **Independence.** `claims_for_path` rows are identical with and without foreign files present, and so is the scan output.
  - **Timestamps.** A declared row carries `declared_at`, `approved_at` and `written_at`. `declared_at` is unchanged by a later `declare` and fresh for a newly listed path. Every registry time passes `valid_ts`.
  - **Shared acceptance example, declaration side:** track `docs/user guide.md` and `guide.md`. A's approved plan lists only `docs/user guide.md` and mentions `docs/context.md` in prose. `docs/user guide.md` gives one declared row; `guide.md`, `docs/context.md` and `src/extra.py` give none.
- **Projection:** `normalize_bookkeeping` equals the old substitution on every plan under `aiplans/` and on crafted cases.
- **Speed:** 15 live tasks scan in under 1 s with strict enumeration and `--untracked-files=all`, over a fixture with 2,000 untracked files in nested new dirs. `probe_gate_source` and `_batch_map` are patched to raise.

`tests/test_claims_cli.sh` uses `tests/lib/asserts.sh` with a scratch repo and a linked worktree. It covers each verb's output line and exit code, `CLAIMS_ERROR:no_main_root` outside a repo, a write from a linked worktree landing in the main checkout's store, `restamp` with a stubbed `aitask_gate.sh` printing `PROFILE` (old digest kept) and printing `FRESH` with no state database (falls back to a plain `declare`), and `scan --max-age` publishing then re-reading a snapshot.

## Limits to state in the docs

- The signal starts mostly `unknown`. Today's plans have no list, and one undeclared live peer is enough to prevent `clear`.
- It shows intent, not edits. A file edited without the list or `add` stays invisible until t2554_3 lands.
- Until t1719 lands, nothing warns before implementation.
- Approval follows the plan text. Appended progress or closing notes turn a task's rows `unknown` until its next approval.
- It covers tasks on this machine's checkout. Claims made elsewhere are not visible.
- A refresh can take up to its timeout plus the kill grace. Callers that cannot wait see the expired form.

## Verification

- `python3 tests/test_file_claims.py`; `bash tests/test_claims_cli.sh`; `bash tests/test_gate_codex_approvals.sh`; each `tests/test_parallel_admission*.py`; `shellcheck .aitask-scripts/aitask_claims.sh`; `bash tests/run_all_python_tests.sh` (read the last-line verdict).
- On the real repository, `time ./ait claims scan` finishes in under 1 s with one `TASK:` line per locked or Implementing task and a `SCAN:` line, mostly `unknown`. If strict enumeration reports `degraded`, name the failing files rather than relaxing the rule.
- `./ait claims declare 1343_1` against this plan, then `./ait claims show 1343_1`, then `./ait claims clear 1343_1`.
- After the commit, send t1343_2 a note: the five allowlist entries are its job, `restamp` has shipped with snapshot binding, and the `none` rule applies to the list it writes.
- After the commit, send t2554_3 an advisory note:
  - the generic contract: owners including `_untasked`, record names, `update_json`, timestamps, the checkout key (one key per record file, immutable, so distinct checkouts need distinct names), and `list_records`, on which its cross-checkout path lookup builds;
  - `clear` and archival keep its files;
  - `claims_for_path` returns declared rows with their timestamps plus gaps, and t2554_3 adds its own kind;
  - the per-path evidence-binding requirement;
  - its dependency on t1343_1 is now satisfied.
- Finish with task-workflow Step 9 (Post-Implementation).

## Risk

### Code-health risk: low
- The projection refactor touches the Codex approval rule (`plan_covers` / `plan_closed`). A behaviour change would void or wrongly honour approvals · severity: medium · → mitigation: inline pre-phase projection_equivalence_check
- Adding `strict` to `probe_status_source` touches a function the admission checker and roadmap share · severity: low · → mitigation: per-fixture legacy-result negative controls plus the existing `tests/test_parallel_admission*.py`
- `file_claims.py` reaches into `parallel_admission_collect` internals, the `aitask_questions` package and `bounded_run`. That coupling is new and could break silently · severity: low · → mitigation: inline post-phase collect_seam_contract_test

### Goal-achievement risk: medium
- The generic registry contract is fixed before t2554_3 writes to it · severity: low · → mitigation: no observation schema here, the foreign-record compatibility tests, and the closing note to t2554_3
- The verdict rules have many states (approval binding, advisory peers, proposed/approved pairs, empty sections, expired snapshots), and a wrong precedence would show `clear` where it should not · severity: medium · → mitigation: inline post-phase verdict_decision_table_test

### Planned mitigations
- timing: pre-phase | name: projection_equivalence_check | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: projection refactor changes Codex approval behaviour | desc: byte-equivalence and verdict-equivalence test of normalize_bookkeeping vs the old substitution, with an approvals-test baseline before and after
- timing: post-phase | name: verdict_decision_table_test | type: test | priority: high | effort: medium | inline_risk: low | added_complexity: low | addresses: wrong verdict precedence shows clear | desc: exhaustive own×peer×intersection×tier×scan table with independently written expected verdicts
- timing: post-phase | name: collect_seam_contract_test | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: silent breakage from cross-module coupling | desc: signature contract over an EXTERNAL_SEAMS tuple of every imported collect/admission/projection/store/bounded_run name

## Implementation progress (2026-12-21)

- [x] Pre-phase `projection_equivalence_check`: approvals baseline 306/306 before and after; `ProjectionEquivalenceTests` pass over every `aiplans/**/*.md` plus crafted cases.
- [x] Sections 1–7 implemented; post-phases `verdict_decision_table_test` and `collect_seam_contract_test` written.
- [x] In-process mutants (age == N fresh, strict probe behaving like legacy, no step-5 re-check, `clear` ignoring unapproved peers, `normal` untracked mode) each fail their tests.

### Deviations from the plan

1. **`section_digest` is taken over the bookkeeping-normalized section text**, not the raw text. Found by a failing test: with a checkbox list (`- [ ] \`a.py\``), ticking a box changed the raw digest and turned the claim `stale`, while the approval digest (already normalized) still matched. Both digests now use the same rule.
2. **A degraded scan prints no `PAIR:` line**, and replaces the `UNCLAIMED:` lines with one `UNCLAIMED_UNKNOWN:population_incomplete`: with an incomplete population neither is trustworthy.
3. **A record's `state` may be `absent`**: a record created by `add` before any `declare`, or a plan with no section. `read_claim` already reports `absent` for these.
4. **The expired form with no earlier snapshot** is `SCAN:expired|-|<reason>`.
5. **`show` prints** `CLAIM:<id>|<state>|<reason>` and one `ENTRY:<path>|<state>|<origin>|<declared_at>` per entry (the plan named the verb but not its lines).
6. **`restamp` unverified details**: `snapshot_mismatch`, `snapshot_unavailable` (a `QuestionError`), `snapshot_error`, `no_state_db`, or the verdict itself.
7. A bullet in the section without a code span is rejected (`bullet_without_path`), so a task checklist must live in its own section. The docs say so implicitly through the grammar; plans written by t1343_2 put steps elsewhere.
8. **Review round at Step 8 (seven verified defects, all fixed with regressions and killed mutants):**
   - `read_claim` validates the whole record (`_record_problem`: every field and type, each entry's keys, canonical paths, no duplicates, no approved runtime entry) and, on a section-digest match, its agreement with the plan section (`_plan_consistency_problem`). A failure reads `unreadable` (`invalid_record:<problem>`) instead of silently dropping entries; a list-valued `plan` no longer raises `TypeError`. `RecordValidationTests`.
   - Runtime provenance: a plain `declare` that lists a runtime path leaves it `origin: runtime`/`proposed`; only an approved declare that covers it turns it `plan`. This replaces the planned "one the plan now lists becomes `origin: plan`", which lost the path when a draft was reverted. `add` widening an approved file to a subtree makes it runtime/proposed. `RuntimeProvenanceTests`.
   - `update_json` captures the original checkout before `fn` and hands `fn` a deep copy. `InPlaceCallbackTests`.
   - The strict status reader parses frontmatter with `task_yaml.parse_frontmatter(require_mapping=True)` (CRLF normalized first): quoted and commented `Implementing` count; empty, null or non-text status is a failure (`bad_status`). Legacy mode unchanged. `StrictStatusScalarTests`. Real-repo scan 0.64 s (was 0.41 s).
   - `parse_files_section` and `planned_worktree` normalize CRLF/CR for structure only; the approval digest stays over the raw bytes. `LineEndingTests`.
   - An inaccessible store is never empty: `_check_component` raises `ClaimStoreUnreadable` for non-ENOENT failures, `_list_owners` returns a store gap that `list_records` and `claims_for_path` report (owner `-`), `read_claim` returns `unreadable`, `cached_scan` prints the expired form `store_unavailable:<reason>`, and `main` turns a stray `OSError` into `CLAIMS_ERROR:os_error:<Type>`. `InaccessibleStoreTests`.
   - `candidate_intent` shares `_resolve_section` with `declare` (state, reason and per-entry `resolved` agree) and reports `runtime_gap` for an unreadable declaration. `CandidateAgreementTests`.
9. **Second Step-8 review round (seven verified defects, all fixed):**
   - `_plan_consistency_problem` also requires each listed entry's `new` to match the plan and the stored state to be `partial` exactly when a listed entry has `resolved: false` (no re-resolution on read). `ResolutionConsistencyTests`.
   - `declare` and `add` call `_require_valid` (the `read_claim` rule) inside the lock; `update_json` refuses an existing non-object (`null`, list) instead of passing `None` as if missing. Damaged bytes are kept; `clear` recovers. `WriterValidationTests`.
   - `read_snapshot` checks the store components, opens with `O_NOFOLLOW|O_NONBLOCK`, requires a regular file (8 MiB cap), finite `GENERATED`, and `GENERATED` equal to the final `SCAN:ok|degraded` timestamp. `SnapshotSourceTests` (symlinked file, symlinked store, FIFO bounded by a thread join, mismatched stamp, expired/nan/inf). The `S_ISREG` mutant survives: `O_NONBLOCK` already turns a FIFO into EOF/EAGAIN, so the check is defence in depth.
   - `scan` timing values must be finite, `--max-age`/`--refresh-timeout` > 0 and `--wait` >= 0. `ScanArgumentTests`.
   - `ProjectionEquivalenceTests` carries self-contained fixture plans, so a code-only checkout exercises it; real plans are added when present (checked with `aiplans` globbing disabled).
   - `VerdictDecisionTableTests` runs every feasible combination (678, asserted exactly); about 5 s.
   - `test_stalled_worker` records its own worker's pid and process group and checks those, not a machine-wide `pgrep`.
10. **Third Step-8 review round (three verified defects, all fixed):**
   - Writers share the full damage rule: `_damage(root, rec, task_id)` = `_record_problem` plus, while the recorded plan's section digest still matches, `_plan_consistency_problem`; `_require_valid` uses it under the lock. A changed plan section is stale, so redeclaring stays allowed; `clear` recovers. `WriterConsistencyTests` (four structurally valid inconsistent records × declare / declare --approved / add, bytes unchanged).
   - `fit_snapshot` keeps every `TASK:`/`PAIR:`/`SCAN:` line and drops `UNCLAIMED:` lines from the end with `UNCLAIMED_UNKNOWN:truncated|<n>` so the published file fits `_SNAPSHOT_MAX_BYTES`; verdicts that cannot fit are not published. `_publish` returns the published lines and the refreshing caller prints them. `OversizedSnapshotTests` (one refresh for two calls, equal outputs, size within the cap).
   - `_read_regular` (O_NOFOLLOW|O_NONBLOCK, regular file, size cap) is shared by `_read_json_file` (16 MiB, `not_regular_file`/`too_large` → `ClaimStoreUnreadable`, final symlink → refused) and `read_snapshot` (8 MiB, → no snapshot). `SpecialFileRecordTests` (FIFO declaration and foreign record, bounded by thread joins).
11. **Fourth Step-8 review round (three verified defects, all fixed):**
   - `add` refuses to widen a plan entry (file → subtree) with `ClaimsUsage("widens_plan_entry:<path>")`, record untouched; the earlier conversion to a runtime/proposed subtree lowered confirmed overlaps. Runtime file → runtime subtree is still allowed. Tests: the A/B on `pkg` + C on `pkg/x.py` scenario stays `overlap` with `PAIR:11|12|approved|pkg`, CLI exits 2, a revised approved plan reaches the subtree; proposed plan file refused; runtime widening allowed.
   - `update_json` serializes once and refuses (`ClaimStoreRefused("too_large")`) anything above `_RECORD_MAX_BYTES`, keeping existing bytes. `RecordSizeTests`: exactly 16 MiB round-trips (ASCII and two-byte UTF-8), one byte over is refused for new and existing records, later updates still work.
   - `_damage` reuses the writer's buffer when the record's plan path equals the plan being declared, so `declare`/`restamp` read the plan once; a different recorded plan is still read independently. `PlanReadCountTests`.
12. **Fifth Step-8 review round (one verified defect, fixed):** `declare` refuses (`ClaimStoreRefused("kind_conflict:<path>")`, under the lock, bytes unchanged) whenever a runtime entry and the plan name the same path with different kinds, for plain and approved declares and therefore `restamp` (which then exits 1 with no `RESTAMPED:` line). This replaces item 11's "a runtime subtree the plan lists as a file stays runtime", which let an approval succeed with the listed file unapproved, and the plain-declare kind override that let a discarded draft widen runtime scope. Tests: reverse order (runtime `pkg/`, then approved plan `pkg`), discarded draft (runtime `pkg`, draft `pkg/`, revert: no widening, no descendant pair), and `restamp` FRESH with a conflict.
13. **Sixth review round (one verified defect, fixed):** `candidate_intent` no longer widens a plan entry from a same-path runtime entry of another kind. The plan entry is returned unchanged, the runtime entry is added as its own `origin: runtime` entry, and `kind_conflicts` lists `{path, plan_kind, runtime_kind}`. Tests cover both directions (runtime subtree vs plan file, runtime file vs plan subtree) and the same-kind no-conflict control.

## Final Implementation Notes

- **Actual work done:** Sections 1–7 as planned. `lib/file_claims.py` holds the list parser, canonical paths, the generic claim store (`update_json`, `list_records`), the declaration verbs (`declare`, `add`, `clear`, `restamp`), the readers (`read_claim`, `candidate_intent`, `claims_for_path`), the scan and its shared snapshot. `aitask_claims.sh` is the wrapper and `ait claims` its dispatch. `projection.normalize_bookkeeping` is now the single checkbox rule, and `probe_status_source(strict=True)` the opt-in strict enumeration. The contract is in `aidocs/framework/file_claims.md`, and CLAUDE.md has a pointer to it. Tests: `tests/test_file_claims.py` (138) and `tests/test_claims_cli.sh` (38).
- **Deviations from plan:** items 1–13 under "Implementation progress" above. Items 8–13 are the six Step-8 review rounds: whole-record validation and its agreement with the plan, shared by readers and writers; runtime provenance kept until an approved declare covers the path; `add` never widens a plan entry; `declare` refuses a runtime/plan kind conflict; `candidate_intent` reports `kind_conflicts` instead of widening; the immutable checkout key taken before `fn`; strict status read through `task_yaml`; CRLF plans; inaccessible or special-file stores read as gaps, never as empty; snapshot sources checked (no symlink or FIFO, GENERATED equal to the SCAN timestamp, truncated publication within the read cap); record size capped at write; finite timing flags; one plan read per declare; a self-contained projection fixture; the full 678-case decision table; and the stalled-worker test checking its own pid and process group.
- **Issues encountered:** the reviews found 21 real defects across six rounds, all reproduced and fixed. For each fix, putting the bug back as a mutant made its test fail. The one exception is the `S_ISREG` check, which `O_NONBLOCK` already makes redundant for FIFOs, so it stays as defence in depth. The full Python suite passed on two runs. Other runs showed one unrelated, load-dependent failure each (`test_repick_context`, three sitrep tests while another session was editing sitrep, and a `test_frozenagent_app` timer test); each passed when run alone and none touches this code.
- **Key decisions:** claims are advisory only. Any doubt (a damaged record, an unreadable store, a degraded probe, an expired snapshot) reads `unknown` or `unreadable`, never `clear`. Conflicting scopes are refused, not merged. The record format is strict, so a damaged declaration is kept byte-for-byte for `clear` to remove. Strict status parsing costs about 0.2 s on this repository (a scan takes 0.64 s, inside the 1 s budget).
- **Documentation review:** `aidocs/framework/file_claims.md` got level=findings:1, prose=ok, reader=not-run(untagged) and claims=ok. Basis: `lib/file_claims.py`, `aitask_claims.sh`, `lib/parallel_admission_collect.py`, `lib/bounded_run.py`, `aitask_questions/projection.py` and `lib/task_yaml.py`; the page was re-stamped after every review round. One finding is unresolved: "the page sets no `depth` field", left as it is because pages under `aidocs/framework/` carry no site frontmatter. No page was deleted or renamed. Gap: the guide maps a new `ait` subcommand to `website/content/docs/commands/`, and no page there covers `ait claims` yet. That is handed to t1343_2, which adds the first user-facing workflow for it.
- **Upstream defects identified:** None
- **Notes for sibling tasks:**
  - t1343_2: it owns the five helper allowlist entries for `aitask_claims.sh` (not added here, because no skill calls the helper yet). `restamp` has shipped, bound to the approved snapshot. A plan's list must be a level-2 `## Files to change` section, and only a sole `- none` bullet declares that nothing will change. A step checklist must not sit inside that section (a bullet without a code span makes it malformed). A plan that lists a path with a different kind (file or subtree) than an existing runtime entry is refused (`kind_conflict:<path>`). It also needs a `website/content/docs/commands/` page for `ait claims`, and its archive step must remove only `declared.json`.
  - t1343_3: poll with `ait claims scan --max-age N` and trust only `SCAN:ok`. `degraded` and `expired` lines carry no verdicts. A snapshot may hold `UNCLAIMED_UNKNOWN:truncated|<n>`.
  - t2554_3: builds on the generic contract: owners (including `_untasked`), record names, `update_json` (each record file has one checkout key that never changes, 16 MiB cap, `fn` gets a copy), timestamps, and `list_records` with its gaps. `clear` and archival keep its files. `claims_for_path` returns declared rows plus gaps. The latest timestamp for each path must be stored with the evidence for that same edit.
