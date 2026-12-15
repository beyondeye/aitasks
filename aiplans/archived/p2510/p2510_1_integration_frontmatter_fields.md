---
Task: t2510_1_integration_frontmatter_fields.md
Parent Task: aitasks/t2510_parent_integration_branch_for_child_tasks.md
Sibling Tasks: aitasks/t2510/t2510_*_*.md
Archived Sibling Plans: aiplans/archived/p2510/p2510_*_*.md
Worktree: aiwork/t2510_1_integration_frontmatter_fields
Branch: aitask/t2510_1_integration_frontmatter_fields
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-14 09:21
---

# t2510_1 — integration frontmatter fields (verified 2026-12-13, review rounds 1–6 applied, round-6 narrowing per user)

## Context

A parent task that owns an integration branch declares it in its own
frontmatter. `aitask_update.sh` rebuilds frontmatter from a fixed positional
list (`write_task_file`, currently positional 1–36) and silently drops any key
it does not model. `aitask_create.sh` has three serializers. So the fields must
be modeled in every writer before any later child relies on them. This child
adds the fields, their write-time rules, the sync-merge rule, and **one
read-side classifier** that later children must use. It adds nothing that acts
on the mode: the resolver, worktree and final merge belong to t2510_2–t2510_9.

Design source of truth: `aiplans/p2510_parent_integration_branch_for_child_tasks.md`,
with the changes below.

## Design changes (settled 2026-12-13)

### One landing record, bound to the declaration it was recorded against

The user chose to replace the parent plan's `integration_intent` and
`integration_landed` with **one field**. Review round 3 then showed that a
landing record that does not name its branch and target can be silently paired
with a different declaration. That happens through a clean Git merge, or
through per-field conflict resolution. So the record is **self-describing**:

| field | kind | written by |
|---|---|---|
| `integration_branch` | branch name | gated setter |
| `integration_base` | branch name | gated setter |
| `integration_target` | branch name | gated setter |
| `integration_landing` | `<intent\|landed> <full sha> @ YYYY-MM-DD HH:MM on <branch> into <target>` | workflow only (t2510_5's `final-land` / `reconcile`) |

`intent` is written before the fast-forward and rewritten in place to `landed`
after it. Reconcile promotes `intent` to `landed`, or clears the field. Branch
names contain no spaces, so the ` on ` / ` into ` separators parse without
ambiguity. The `integration_base` is not bound into the record: once the
integration branch is cut, the base no longer matters to whether the work
landed.

### Concurrent edits: the four fields are one unit, and inconsistency is a named state

- **Write time (one checkout):** stage B (below) refuses a landing whose
  `on`/`into` differ from the resulting declaration. It also refuses any change
  or clear of the declaration while a landing exists, unless the same call
  clears the landing. A single writer therefore cannot produce a mixed state.
- **Sync conflict path (`board/aitask_merge.py`):** the four keys are resolved
  **as one group**, base-aware. If local and remote groups are equal, take the
  group. If only one side changed the group relative to the base, take that
  side's whole group. If both changed it differently, or there is no base and
  they differ → **unresolved (PARTIAL)**, so sync reports a conflict and never
  writes a group mixed from both sides. This follows the
  `_ACTIVE_TUPLE_FIELDS` group precedent, plus base awareness. The keys are not
  in the per-field `_BASE_AWARE_FIELDS`.
- **Clean Git merge path:** when two edits land on non-adjacent lines, Git
  merges the file textually and the helper never runs, so no write-time or
  merge-time rule can stop the mixed result. It is caught at **read time**: the
  classifier below reports `INCONSISTENT:<reason>`, and every consumer must
  fail closed on it.
- **Classifier** `integration_state <task_file>` in `lib/integration_fields.sh`
  reads the file through the **shared parser** (`lib/task_yaml.parse_frontmatter`,
  via `resolve_python` plus a glue string, the `_AIT_PREMISE_SEED_GLUE`
  pattern). It never uses a line-oriented reader. Review round 4 showed that
  quoted keys (`"integration_branch": …`) are invisible to `read_yaml_field`
  but read by `task_yaml`, which would turn a declared parent into `NONE`. It
  prints exactly one line:
  - `NONE`: the frontmatter parsed to a mapping, and none of the four keys and
    no `xdeprepo` conflict is present. **This is the only route to `NONE`.**
  - `DECLARED:<branch>|<base>|<target>`: full, well-formed triple, no landing.
  - `LANDING:<intent|landed>|<sha>|<ts>|<branch>|<base>|<target>`: a full triple
    plus a landing whose `on`/`into` equal the declared branch and target.
  - `INCONSISTENT:<reason>`, where `<reason>` ∈ `partial_declaration`,
    `malformed_branch:<field>` (including a value that is not a string, such as
    a YAML bool, int, date, null or list), `malformed_landing`,
    `landing_without_declaration`, `landing_branch_mismatch`,
    `landing_target_mismatch`, `cross_repo` (a declaration or landing together
    with a non-empty `xdeprepo`), and `declared_on_child` (the file is a child
    task, `t<p>_<c>_*.md`).
  - `UNREADABLE:<reason>`, where `<reason>` ∈ `io_error`, `no_frontmatter`,
    `parse_error`, `not_mapping`, `parser_unavailable` (no Python, or the
    `task_yaml` import failed).

  **The contract for consumers** (recorded in "Notes for sibling tasks" and sent
  as notes): read the mode only through this classifier, via the resolver.
  `INCONSISTENT` and `UNREADABLE` are never "landed", never "free", and never
  `NONE`. The resolver refuses with the reason. The archive guard and
  final-land refuse. Child creation refuses. The fix is a human edit through the
  setters. `ait board` shows the raw values only and makes no verdict.
- **The bash writer must not silently drop what the shared parser sees: one
  presence rule, checked before any side effect.**
  `aitask_update.sh`'s `parse_yaml_frontmatter` is line-oriented. A quoted or
  escaped key (`"integration\x5fbranch":`, which `task_yaml` reads as
  `integration_branch`) is invisible to it, and `write_task_file` drops it on any
  rewrite. Review round 5 showed a whole-file `grep integration_` is not a
  presence check: it misses escaped keys, and it fires on body text. The rule is
  therefore defined on the **frontmatter's form**:
  - **Simple form** (`integration_frontmatter_simple <file>`: pure bash/awk
    under `LC_ALL=C`, no Python). Over the lines between the first two `---`:
    - **YAML-only line breaks force the parser route.** YAML 1.1's line breaks
      are `\n`, `\r`, NEL (`\x85`), U+2028 and U+2029. Round 6 showed that
      `priority: medium<U+2028>integration_branch: …` is one physical line to
      awk, while `task_yaml` reads four keys from it, and probes confirmed the
      same for U+2029, NEL and a lone `\r`. So the frontmatter is **not simple**
      if it contains a `\r` byte, the UTF-8 NEL **`\xC2\x85`** (the two-byte
      sequence, never a bare `\x85` byte: `Å` is `\xC3\x85`, so a bare-byte
      match would misread `contributor: Åsa` as a line break), or the byte
      sequences `\xE2\x80\xA8` / `\xE2\x80\xA9`. A UTF-8 BOM (`\xEF\xBB\xBF`) or
      a tab at the start of a line is also not simple. With those excluded, `\n`
      is the only line break and awk's lines are YAML's lines. "Not simple" only
      **routes** the file to the shared parser. The shell YAML reader
      (`parse_yaml_frontmatter`) is not extended.
    - Every line is then one of:
      - (a) a column-0 plain key line `^[A-Za-z0-9_-]+:( .*)?$`;
      - (b) a column-0 comment or a blank line;
      - (c) an indented (space-led) or `-`-led line, accepted only when a
        **preceding valid column-0 key line exists** and the most recent one is
        **not** one of the four integration keys. An indented or `-`-led line
        before any column-0 key is not simple, because a frontmatter indented as
        a whole is still a top-level mapping to YAML.

    In addition, each integration key line must have a **single-line plain
    value**: non-empty, no leading YAML indicator (`| > " ' & * ! [ { % @` and
    backtick), no ` #`, no `\r`, and the key occurs at most once.
  - **Why simple form is sound:** in simple form every top-level key YAML can
    see is a literal column-0 plain key. Quoted, escaped, `?`-explicit, anchored,
    tagged and `<<:` merge keys, flow mappings and directives all start with a
    character outside (a)/(b), so they break simple form. The integration values
    are single-line plain scalars, which the line parser reads and `write_task_file`
    re-emits byte-for-byte. The bash writer therefore sees and preserves exactly
    the integration keys `task_yaml` sees. A value YAML types differently (for
    example `yes`) is preserved byte-for-byte and flagged by the classifier.
  - **Preflight** `integration_preflight <file>`:
    - simple form → OK. No Python is needed, so an ordinary task, or one
      mentioning `integration_branch` only in its body, pays only an awk pass;
    - otherwise, with **PyYAML available** → the shared parser runs. A parsed
      mapping with none of the four keys → OK (today's behaviour). Any of the
      four keys present → **refuse** ("integration fields are written in a form
      this writer cannot preserve; rewrite them as plain `key: value` lines").
      A parse failure → **refuse**, failing closed;
    - otherwise, with **PyYAML unavailable** (no Python, or `import yaml` /
      `task_yaml` fails): the outcome depends on what the invocation does.
      - **Gate-off compatibility fallback:** when `AIT_INTEGRATION_PREVIEW` is
        off, **no** `--integration-*` flag is supplied, and the operation does
        not interpret or validate integration metadata, the preflight returns OK
        and the **existing shell update path** runs unchanged. That path still
        preserves the canonical integration fields, because they are modeled at
        positional 37–40. "Interpret or validate" means stage B would run (an
        `--integration-*` flag, `--xdeprepo` or `--xdeps`), or a consumer such
        as the classifier, the resolver or the archive guard is asking.
      - **Otherwise** (preview on, any `--integration-*` flag, or an operation
        that interprets the metadata) → **refuse** with
        `parser_unavailable`, the parser-based refusal.
    - **Explicit clears keep their current behaviour** for canonical fields:
      on a simple-form file, `--integration-* ""` needs no parser and is
      accepted with the gate closed, as specified above.
    - **Documented limitation** (in the library header, the extension-points
      worked example, and "Notes for sibling tasks"): *without PyYAML,
      hand-written integration metadata in a YAML form the shell reader cannot
      recognise (quoted or escaped keys, alternate line separators, and so on)
      has no preservation guarantee on the gate-off fallback path.* Canonical
      `key: value` lines are always preserved.

    The refusal happens **before any side effect** (see aitask_update.sh,
    below). Before the change lands, measure the rule against every task and plan
    file in `aitasks/` and `aitasks/archived/` (run the awk over all of them):
    the expected count of non-simple files is zero. A pre-implementation
    measurement on 2026-12-13, over every `*.md` under `aitasks/` and `aiplans/`
    except `metadata/`, found `NON_SIMPLE_FILES=0` for the column-0 rule and
    again for the round-6 additions (YAML-only line breaks, BOM, tab-led lines,
    indentation before the first key). Re-run it with the shipped awk and record the count in the Final
    Implementation Notes. Any non-zero hit is examined before shipping, because
    it is a task the preflight would start refusing.

  The same line-reader blind spot exists for every other field (a quoted
  `"priority":` is dropped too). That is recorded as an upstream defect and not
  fixed here.

### Isolation: a task worktree

This child runs in **worktree mode**: `aiwork/t2510_1_integration_frontmatter_fields`
on `aitask/t2510_1_integration_frontmatter_fields`, cut from `main` at Step 7.
That is a deliberate deviation from the `fast` profile's current-branch default,
approved with this plan. The root checkout carries another session's
uncommitted edits, including `CLAUDE.md` and `lib/task_utils.sh`. A private
checkout means no path is shared while editing, `CLAUDE.md` is updated in the
task's own copy, and Step 8 commits with the workflow's guarded, path-scoped
form inside the worktree.

**Consequence at Step 9:** the merge broker's `begin` refuses while the root
holds **any** dirty tracked file (`DIRTY_TREE`, `aitask_merge_task.sh:257-259`).
If the root is still dirty at Step 9, the task stays in flight (`POSTIMPL`),
and that is reported with the resume instruction `/aitask-pick 2510_1`. Others'
files are never stashed, restored or committed.

## Findings from verification

- `write_task_file` ends at positional 36 (`premise_baseline`). The new fields
  are appended as **37–40**.
- The helpers live in a **new library `.aitask-scripts/lib/integration_fields.sh`**,
  sourced **lazily** (only when an integration flag is present, and by later
  consumers). It is not added to `task_utils.sh`: about 45 tests copy
  `task_utils.sh` individually into fake repositories and would break on a new
  startup-sourced library. A separate file also keeps textual merge conflicts
  with the other session's `task_utils.sh` edits from arising.
- **The board's YAML round trip changes some valid branch names:** `yes`
  becomes `true`, `0755` becomes `493`, `null` reads back as `None`, and
  `2026-12-13` becomes a date. The branch validator therefore requires the
  project's own loader (`lib/task_yaml.py`) to read the value back as the
  identical string.
- **`git cat-file -e <oid>^{commit}` accepts an annotated tag's object id**
  (proven in a scratch repository). The landing writer requires
  `git cat-file -t <oid>` = `commit`. The same latent defect exists in
  `normalize_premise_baseline`. It is recorded under "Upstream defects", not
  fixed here.
- `run_batch_mode` resolves the **resulting** `xdeprepo` (`new_xdeprepo`, about
  line 2115) before it registers labels (`add_labels_csv_to_file`, about line
  2178). Checks that need the resulting task go between those two lines. (The
  existing `followup_kind` invariant, about line 2255, runs *after* the label
  write. That is recorded as an upstream defect, not fixed here.)
- `aitask_create.sh` takes labels only as `--labels`. `aitask_update.sh` takes
  `--add-label`. `--xdeprepo` resolves the name through
  `aitask_project_resolve.sh`, which reads the registry `AITASKS_PROJECTS_INDEX`,
  so a combined-request test needs a registered fixture project or it fails
  before the integration check runs.
- Legacy mode is detected the way `aitask_init_data.sh --link-worktree` does it:
  `<main root>/aitasks` is a real directory, not a symlink, with the main root
  taken from `ait_main_worktree_root`. The existing bash fixtures are legacy, so
  setter tests need a branch-mode fixture.
- Child creation (`--add-child`), child archival (`--remove-child`) and child
  completion (`handle_child_task_completion`) all rewrite the parent through
  `aitask_update.sh`.

## Pre-phase (risk mitigations)

1. [frontmatter_roundtrip_all_writers] Write `tests/test_integration_fields_roundtrip.sh`
   and `tests/test_integration_fields_board_roundtrip.py` **first**, and run them
   on the unmodified tree. They must be red on the durability assertions; that
   red run is the control, and the failing assertions are recorded in the Final
   Implementation Notes. Each writer runs over a parent carrying all four fields
   and asserts every line survives byte-for-byte:
   - `aitask_update.sh --batch` unrelated edits (`--status`, `--priority`,
     `--add-label`);
   - `handle_child_task_completion` (child `--status Done`);
   - child creation (`aitask_create.sh --batch --parent … --commit`);
   - child archival (`aitask_archive.sh <child>`), with the last child archiving
     the parent and the fields checked in the archived file;
   - `Task.save()`, `reload_and_save_board_fields({...})`, and
     `merge_frontmatter` with equal sides.

   Create serializers (branch-mode fixture, `AIT_INTEGRATION_PREVIEW=1`):
   `create_task_file` (`--batch --commit`) and `create_draft_file` (`--batch`)
   write the three branch lines, and a finalized draft keeps them.

## Implementation steps

### 1. `lib/integration_fields.sh` (new)

Source guard (`_AIT_INTEGRATION_FIELDS_LOADED`), no `set` changes, no top-level
side effects. It relies on `task_utils.sh`, which every caller has already
loaded, for `ait_main_worktree_root`, `resolve_python` and `get_timestamp`.

- `integration_branch_name_ok <v>`: all of (a) `^[A-Za-z0-9._/-]+$`,
  (b) `git check-ref-format --branch`, and (c) the YAML round trip. (c) uses
  `resolve_python` plus a glue string that imports only `task_yaml`, parses
  `k: <v>`, and requires `isinstance(x, str) and x == v`. It fails closed. rc:
  1 grammar, 2 ref-format, 3 YAML reads as non-string, 4 verifier unavailable.
- `integration_landing_parse <raw>`: matches
  `^(intent|landed) ([0-9a-fA-F]{40}|[0-9a-fA-F]{64}) @ YYYY-MM-DD HH:MM on (\S+) into (\S+)$`,
  lowercases the hex, and requires `integration_branch_name_ok` for both
  names. It prints the canonical record, or `state|sha|ts|branch|target` with
  `--fields`, or returns 1. Grammar only, so readers can reuse it.
- `integration_commit_exists <oid>`: `[[ "$(git cat-file -t "$oid" 2>/dev/null)" == commit ]]`.
  Never the `^{commit}` peel.
- `ait_task_data_is_legacy`: `ait_main_worktree_root "."` → `$AIT_WT_MAIN_ROOT`
  (else `.`) → `[[ -d "$root/aitasks" && ! -L "$root/aitasks" ]]`.
- `integration_setter_gate`: checks legacy first, always ("not supported when
  task data lives on the code branch (legacy mode): task-file commits would land
  on the merge target itself"). Then `AIT_INTEGRATION_PREVIEW=1` ("integration
  branches are not enabled yet"). Prints the refusal text and returns 1, or
  prints nothing and returns 0.
- `integration_state <task_file>`: the classifier defined above. It is a
  shared-parser glue: `task_yaml.parse_frontmatter`, with the type checks done in
  Python and the state line printed. Missing keys and empty-string values count
  as absent. A key present with a non-string value is `malformed_*`, never
  absent. `parse_frontmatter` returning `None`, raising, or yielding a
  non-mapping → `UNREADABLE:*`.
- `integration_frontmatter_simple <file>` and
  `integration_preflight <file> [--interprets]`: the presence rule and the
  preflight defined above. `integration_preflight` calls the classifier's glue
  only when the frontmatter is not simple. `--interprets` is passed by callers
  whose operation interprets or validates integration metadata: any
  `--integration-*` flag, or `--xdeprepo` / `--xdeps` in the update. Without
  that flag and with preview off, a `parser_unavailable` result takes the
  gate-off fallback (OK). Exit code: 0 OK; 1 refuse, with the message on
  stderr.

### 2. `aitask_update.sh`

Site by site, mirroring `premise_baseline`:
- `BATCH_INTEGRATION_{BRANCH,BASE,TARGET,LANDING}` plus `_SET`, and
  `CURRENT_INTEGRATION_*`.
- `parse_args`: four `--integration-*` flags. Only the three branch flags are in
  the usage text. `--integration-landing` is internal (t2510_5), with a comment
  saying so.
- The reset, the `parse_yaml_frontmatter` case arms, and `write_task_file`
  positional 37–40 (emit only when non-empty, after `premise_baseline`).
- All three `write_task_file` call sites, the save/restore in
  `handle_child_task_completion`, and `has_update`.
- **Preflight over every file this invocation will rewrite, before any side
  effect** (round 5: the batch path writes the child before
  `handle_child_task_completion` rewrites the parent, and interactive mode
  registers labels and renames before `write_task_file`):
  - **One predicate for "this invocation rewrites the parent".** It is extracted
    from `handle_child_task_completion` (child id `^([0-9]+)_([0-9]+)$`, the
    resulting status `Done`, and the parent file found by the same
    `ls "$TASK_DIR"/t<parent>_*.md | head -1` lookup) into
    `parent_rewrite_target <task_id> <resulting_status>`. It prints the parent
    path, or nothing. `handle_child_task_completion` calls it in place of its
    inline checks, so the preflight and the rewrite cannot drift apart.
  - **One resulting-status expression.** `batch_resulting_status` returns
    `${BATCH_STATUS:-$CURRENT_STATUS}` and replaces the inline expression at
    `run_batch_mode` (≈2098). The preflight uses the same function. Round 6
    showed that an already-`Done` child edited with only `--add-label` or
    `--priority` still rewrites its parent, which a `BATCH_STATUS_SET` test
    misses.
  - `run_batch_mode`: right after `parse_yaml_frontmatter "$file_path"`
    (≈1942), before the label registration, the rename `mv`,
    `write_task_file` and the child-completion parent rewrite, call
    `integration_preflight` on the task file, and on
    `$(parent_rewrite_target "$BATCH_TASK_NUM" "$(batch_resulting_status)")`
    when that is non-empty. `--interprets` is passed exactly when stage B will
    run (any `--integration-*` flag, `--xdeprepo` or `--xdeps`). Interactive mode
    and the parent rewrites that archive, create and fold trigger never pass it,
    so with preview off they keep the gate-off fallback when PyYAML is missing.
  - Interactive mode: right after its `parse_yaml_frontmatter`, before the edit
    loop (which registers labels and renames), preflight the task file and
    `$(parent_rewrite_target "$task_num" Done)`. This is conservative, because the
    resulting status is not known until the loop ends, so the parent is checked
    whenever it *could* be rewritten.
  - `write_task_file`: the same `integration_preflight` as a **backstop**
    (cheap, the awk pass only for simple files), with a comment saying a hit
    here means a caller skipped its preflight.
  - Callers in other scripts invoke `aitask_update.sh` on the parent, so the
    parent is that invocation's own task file and its preflight runs before that
    invocation's side effects:
    - `aitask_archive.sh` (`--remove-child`, line ≈753): the run writes nothing
      before that line. The test confirms the child is not archived.
    - `aitask_create.sh` (`--add-child`, line 510): the refusal is caught by its
      existing inline-`sed` fallback, which edits only the
      `children_to_implement` line and keeps the parent's other bytes. The test
      pins that the parent's classifier state is unchanged.
    - `aitask_fold_mark.sh` (`|| true`): pre-existing swallow semantics, left
      as they are.

  The source of the library is lazy, but the simple-form check is
  cheap enough to run on every rewrite, because it is awk over the frontmatter
  only.
- **Stage A, in `main()`, flag values only** (next to
  `normalize_premise_baseline`; lazy `source` of the library):
  - non-empty branch flag → `integration_setter_gate`, then
    `integration_branch_name_ok`;
  - non-empty `--integration-landing` → `integration_setter_gate`, then
    `integration_landing_parse`, then `integration_commit_exists`, then store
    the canonical value.
  - A `""` clear skips the gate for all four (so an inert hand-edited value can
    be removed, legacy included).
- **Stage B, `validate_integration_request` in `run_batch_mode`**, placed after
  `new_xdeprepo` is resolved and before `add_labels_csv_to_file`. The
  `new_integration_*` values are computed just above it. It runs when the call
  changes **either side of an invariant**: any `--integration-*` flag, **or**
  `--xdeprepo` / `--xdeps`. A project-only update on a declared parent is
  therefore checked. Otherwise it is skipped, so unrelated edits (`--priority`,
  `--status`, labels) on a hand-declared parent still work, and the
  preservation guard keeps their fields. The existing declaration it compares
  against is the one the line parser loaded into `CURRENT_*`; the preservation
  guard has already proved it agrees with the shared parser. Rules on the
  **resulting** values:
  - a non-empty declaration or landing → the task is a parent (`<p>_<c>` is
    refused), **including for the landing flag**, and the resulting `xdeprepo`
    is empty;
  - the triple is all-or-none;
  - a landing → its `on`/`into` equal the resulting branch and target;
  - the existing landing is non-empty and the declaration changes or clears →
    refuse, unless this call also clears the landing.

  Any failure → `die` with an integration-specific message (each message
  contains `integration`), and nothing has been written.

### 3. `aitask_create.sh`

- `--integration-branch|base|target` (globals in the `anchor` style, read by
  `create_task_file` and `create_draft_file`). `create_child_task_file`
  cannot be reached with these flags. `finalize_draft` moves the file as-is.
- Validation (lazy `source`) runs before **any** write: the task or draft file,
  `labels.txt`, the parent's `--add-child` rewrite, and the child lock. Order:
  `--parent` → refuse ("integration branches are declared on parent tasks
  only"); `--xdeprepo` → refuse (cross-repo); then `integration_setter_gate`,
  then `integration_branch_name_ok` for each value, then all-or-none. During
  implementation, confirm the call site is above create's first
  label-vocabulary write. No `--integration-landing` on create.

### 4. Fold, merge, board

- `aitask_fold_mark.sh`: a no-op comment (scalars; primary wins).
- `board/aitask_merge.py`: `_INTEGRATION_GROUP_FIELDS`, resolved in a pre-loop
  block as described above, and skipped in the per-key loop. **Not** through
  `normalize_opaque_scalar`: round 5 showed it equates "absent" with every
  non-string value, so a base with no landing and a local side with a malformed
  list landing compared equal, and a remote target change silently won the
  group. The group key is an **identity-preserving** 4-tuple: each element is
  `_ABSENT` (a module sentinel) when the key is missing, else
  `(type(v).__name__, v)` (lists and dicts made hashable through
  `json.dumps(..., sort_keys=True, default=str)`). Two further rules:
  - **A malformed group is never auto-resolved:** if any present value on the
    local, remote or base side is not a string, the group is unresolved
    (PARTIAL), even when the comparison would otherwise pick a side;
  - on unresolved, use the existing `unresolved` (PARTIAL) bookkeeping and keep
    the local group in the candidate text.

  A rationale comment cites the round 3 and round 5 reproductions.
- `board/board_widgets.py`: an `_integration_rows(meta)` render boundary that is
  total over type-honest values (non-strings render `(unreadable)`). It returns
  the raw declaration text and the raw landing text. No verdict.
- `board/board_detail_screen.py` `_build_tracking_fields`: two guarded,
  `escape()`d `ReadOnlyField` rows: `Integration: <branch> (<base> → <target>)`
  and `Integration landing: <raw value>`.

### 5. Docs surfaces (no `website/`, which t2510_10 owns)

- Seed "Task File Format" block: four commented lines (parent-only; landing is
  workflow-written and bound to the declaration). Regenerate `AGENTS.md`,
  `.codex/instructions.md` and `.opencode/instructions.md` with the generator
  loop in `aitasks_extension_points.md`. Then run `tests/test_agent_instructions.sh`.
- `CLAUDE.md` Task File Format block: the same four lines, edited in the task
  worktree's copy.
- `aidocs/framework/aitasks_extension_points.md`: a worked example
  `integration_*` (t2510_1) covering the gated setters, the legacy refusal, the
  YAML-string rule for branch-valued fields, the self-describing record, the
  group merge plus the read-time `INCONSISTENT` state (a clean Git merge never
  reaches the merge helper), stage A versus stage B validation, the lazily
  sourced library, and positional 37–40.
- No creation-contract or `aitask-create` SKILL flags (gated until t2510_9).

### 6. Tests (beyond the pre-phase)

`tests/test_integration_fields_roundtrip.sh` (fields, writers, rejection), a new
`tests/test_integration_fields_sync.sh` (real sync), and the Python file. Use
file-backed counters for any `( … )` bodies.

- **Gate:** each branch flag without `AIT_INTEGRATION_PREVIEW` is refused with
  "not enabled yet", and the file is byte-unchanged (update and create). The
  legacy fixture refuses even with the variable set. `""` clears succeed with
  the gate closed.
- **Inertness:** a hand-declared parent and an undeclared twin go through an
  unrelated update, a child completion and a child archival. The outputs are
  identical once the four lines are removed.
- **Validators:** a valid landing record is refused by
  `integration_branch_name_ok`, and a valid branch is refused by
  `integration_landing_parse`. Malformed records are refused byte-unchanged:
  `done …`, a short sha, a missing ` @ `, a missing `on`/`into`, a sha that
  names no commit. An annotated **tag object id** is refused, and its peeled
  commit id is accepted as the control. YAML-mangled branch names (`yes`, `no`,
  `on`, `null`, `0755`, `1.0`, `2026-12-13`) are refused, while
  `aitask/t600_hugo` and `release/1.2-x` are accepted.
- **Stage B and combined requests.** Every case asserts the integration-specific
  error substring, and that the task file, `labels.txt` and (for create) the
  parent file are byte-identical. Each refused case has a **control**: the same
  command without the integration flags succeeds, which proves the refusal comes
  from the integration check. The fixture registers a valid project through a
  scratch `AITASKS_PROJECTS_INDEX` registry pointing at a second scratch repo.
  - update `--integration-branch/base/target … --xdeprepo <registered> --add-label brandnew_1`;
  - update, a declaration on a parent that already carries `xdeprepo`, with
    `--add-label brandnew_2`;
  - update `--integration-landing "landed <sha> @ <ts> on <b> into <t>" --add-label brandnew_3`
    on a child id;
  - update with a landing whose `on`/`into` mismatch the declaration;
  - update that changes `--integration-target` while a landing exists. The
    variant that also passes `--integration-landing ""` succeeds;
  - update `--integration-branch` alone (all-or-none);
  - create `--parent N --integration-branch … --labels brandnew_4`, and create
    `--xdeprepo <registered> --integration-branch … --labels brandnew_5`.
- **Project-only update on a declared parent (round 4):**
  `--xdeprepo <registered> --add-label brandnew_6` on a declared parent is
  refused with the integration error, and the task file and `labels.txt` are
  byte-identical. Control: the same command on an undeclared parent succeeds.
  Unrelated edits keep working: `--priority low --add-label brandnew_7` on the
  declared parent succeeds and keeps all four lines byte-for-byte. A
  hand-written parent carrying both a declaration and `xdeprepo` classifies as
  `INCONSISTENT:cross_repo`.
- **Classifier:** every state and every `INCONSISTENT` / `UNREADABLE` reason is
  covered by a hand-written file. That includes:
  - **quoted keys**: `"integration_branch": …`, `'integration_target': …`, and
    all four quoted → `DECLARED` / `LANDING`, never `NONE`;
  - non-string values (`integration_branch: yes`, `: 0755`, `: [a]`, `: null`)
    → `INCONSISTENT:malformed_branch:<field>`;
  - malformed YAML (`priority: [`) → `UNREADABLE:parse_error`;
  - a file without frontmatter → `UNREADABLE:no_frontmatter`;
  - a mapping-less frontmatter (a scalar or a list) → `UNREADABLE:not_mapping`;
  - a missing file → `UNREADABLE:io_error`;
  - a `PATH` without Python, simulated with a scratch `bin/` and
    `AIT_PYTHON` pointed at a nonexistent interpreter, or the equivalent seam
    `resolve_python` honours → `UNREADABLE:parser_unavailable`;
  - a child file carrying a declaration → `INCONSISTENT:declared_on_child`.
- **Presence rule and preflight (round 5).** Each refusal pins the error text
  and, **byte-for-byte**: the task file, the parent file, `labels.txt`, the
  child's `status:` line, and the directory listing (no rename happened). Each
  refusal has a plain-key control that succeeds.
  - Simple-form unit cases. Simple: plain keys, attachments-style indented
    blocks under a non-integration key, a body that mentions
    `integration_branch:`. Not simple: a quoted key, the escaped key
    `"integration\x5fbranch": x`, `? integration_branch`, `<<: *a`, a flow
    mapping, `integration_branch: |` plus an indented line,
    `integration_branch: x # c`, a duplicated integration key, and a CRLF line.
  - Escaped key: a parent with `"integration\x5fbranch": aitask/t1_x` (the
    classifier reads `DECLARED`). An unrelated `--priority low --add-label
    brandnew_8` on it is refused before anything is written.
  - **Child `--status Done` with a quoted-key parent**: refused **before** the
    child is written. The child's `status:` is unchanged, the parent is
    byte-identical, and `labels.txt` is untouched (with `--add-label
    brandnew_9` in the same call).
  - **An already-`Done` child without a status flag (round 6):** a child whose
    file already says `status: Done`, edited with `--add-label brandnew_10`
    and, separately, `--priority low`, under an escaped-key parent. Both are
    refused before anything is written: the child, the parent and `labels.txt`
    are byte-identical. Control: under a plain-key parent, both succeed and the
    parent's four lines survive.
  - **The predicate is shared:** a unit check runs
    `parent_rewrite_target` for a parent id, a child with resulting `Ready`, a
    child with resulting `Done`, and a child whose parent file is missing. A
    grep-level assertion confirms `handle_child_task_completion` calls
    `parent_rewrite_target` and holds no inline `!= "Done"` check of its own.
  - **YAML-only line breaks, preview on, PyYAML available (round 6):** for each
    of U+2028, U+2029, NEL (`\xC2\x85`) and a lone `\r`, a parent whose
    `priority: medium` line is joined to the three integration keys by that
    separator.
    - Assert first that `integration_frontmatter_simple` says "not simple" and
      that `integration_state` (through `task_yaml`) reads `DECLARED`, so the
      shared-parser route is really taken and the case is not vacuous.
    - With `AIT_INTEGRATION_PREVIEW=1`, an unrelated
      `--priority low --add-label brandnew_11` is refused before any write. The
      task file and `labels.txt` are byte-identical.
    - The same file with `\n` separators is the succeeding control, and its
      four lines survive.
  - **Indentation without a preceding key:** a frontmatter whose lines are all
    indented by one space (task_yaml reads it as a top-level mapping) is not
    simple. It goes the parser route and, carrying integration keys, is refused.
    The same applies to a tab-led line and a BOM-prefixed frontmatter.
  - `--name newname` together with a refused preflight: no rename.
  - Interactive mode with a quoted-key parent, driven through the existing
    interactive-test seam (if `aitask_update.sh` interactive mode has no test
    seam, pin this through a direct call of the preflight function, and say so
    in the notes): refused before label registration.
  - Archive of a child whose parent has quoted keys: refused, and the child is
    neither moved nor modified.
  - Create `--parent` on a quoted-key parent: the child is created, and the
    parent's classifier state is unchanged (inline-`sed` fallback).
  - **Body-only mention without Python:** a task whose body mentions
    `integration_branch:` and whose frontmatter is simple succeeds on an
    unrelated update with `resolve_python` made to find nothing (same seam as
    the `parser_unavailable` case).
  - **Gate-off fallback without PyYAML** (preview unset; the seam makes the
    YAML parser unavailable; no `--integration-*` flag):
    - `--priority low` **succeeds** on an undeclared task carrying
      `contributor: Åsa`. That task is also simple form, so this pins the
      `\xC2\x85`-only NEL match, and a unit check asserts
      `integration_frontmatter_simple` accepts it.
    - `--priority low` **succeeds** on an undeclared task with one CRLF metadata
      line. This one is not simple, so it takes the fallback.
    - `--priority low` on a declared parent in canonical form succeeds and keeps
      all four lines.
    - With the same CRLF file and no PyYAML, `--integration-branch …`
      (preview on) and `--xdeprepo <registered>` are each **refused** with
      `parser_unavailable`, and the file and `labels.txt` are byte-identical.
    - A canonical `--integration-branch "" --integration-base ""
      --integration-target ""` clear on a simple-form declared parent succeeds
      with the gate closed and no PyYAML.
  - Unparseable non-simple frontmatter is refused and untouched.
- **Real sync** (`tests/test_integration_fields_sync.sh`, two branch-mode
  clones plus a bare remote, following the `test_sync_branch_mode_automerge.sh`
  fixture, with `AIT_INTEGRATION_PREVIEW=1`). Everything is asserted **only
  through the public `aitask_sync.sh --batch` output and the resulting checkout
  state**. Batch sync runs `rebase --abort` before it prints `CONFLICT:`, and the
  automerge wrapper discards the driver's own output, so neither an unmerged
  path nor a `PARTIAL:` line is observable there. Each scenario records the
  local data HEAD and the task file's bytes before the sync:
  1. *Clean merge, branch changed vs landing written:* the remote clone writes
     `integration_landing … on <old branch> into <target>` and pushes. The local
     clone, with no landing, changes `integration_branch` and runs sync. Assert:
     no `CONFLICT:`/`ERROR:` token, the success token, the merged file holding
     the new branch plus the old-branch landing, and `integration_state` →
     `INCONSISTENT:landing_branch_mismatch`.
  2. *Declaration cleared vs landing written:* the local clone clears all three,
     and the remote writes the landing. The scenario branches on the sync token,
     and each branch carries its own assertions so neither passes vacuously.
     Clean → state `INCONSISTENT:landing_without_declaration`. `CONFLICT:<task file>`
     → the restored-checkout assertions of scenario 3.
  3. *Conflict path, target changed vs landing written* (edits on adjacent
     lines). Assert:
     - the output carries `CONFLICT:` naming the task file;
     - no rebase is in progress (no `rebase-merge` / `rebase-apply` under the
       data worktree's git dir), and `git -C .aitask-data diff --name-only
       --diff-filter=U` is empty;
     - the data HEAD equals the pre-sync local HEAD, and the task file is
       byte-identical to its pre-sync bytes. A mixed group was never written.
  4. *Control:* both clones write the identical landing. Sync succeeds and the
     state is `LANDING:…`.
- **The merge driver, exercised directly** (`python3 .aitask-scripts/board/aitask_merge.py
  <conflicted file> --batch --base-file <base>`; also the `--rebase` side
  swap). The conflicted file and its base are built from the same three versions
  as scenario 3. Assert exit code 2, a `PARTIAL:` stdout line naming the
  integration group fields, and that the **candidate file the driver wrote**
  holds exactly one whole group. Parse it with `task_yaml`: the four values
  equal the local side's four. Neither side mixed, and none of the four
  dropped. Without `--base-file` and with differing groups, the same holds. With
  a base where only the remote changed the group, the driver exits 0 with
  `RESOLVED`, and the candidate holds the remote's whole group.
- Python (`merge_frontmatter` unit level): group equal; one side changed (with a
  base) takes that whole group; both changed → unresolved; no base and
  different → unresolved; a group cleared on one side with a base → the clear
  wins as a unit.
  - **Round 5 case:** the base has no landing, the local side has
    `integration_landing: [x]` (a list), and the remote changes
    `integration_target` → unresolved (PARTIAL), and the local target is not
    dropped.
  - Absent versus empty string versus `None` versus `false` are four distinct
    group values.
  - A non-string present on only the base side → unresolved. Also `_integration_rows` over `None`, a list, an int, and
  well-formed values.

## Isolation and committing

- Step 7 cuts the worktree from `main` and runs `aitask_init_data.sh --link-worktree`.
  Every edit and every test run happens inside it.
- Step 8 commits with the guarded form, unchanged and run from the worktree:
  `aitask_doc_review.sh guard … -- <doc set>`, then
  `git add -- <new files>`, then `git commit -F - -- <changed paths>`. The
  message is `feature: Add integration-branch frontmatter fields (t2510_1)`.
  Before committing, `git status --porcelain` in the worktree must list only
  this task's paths.
- Step 9: merge through the broker. On `DIRTY_TREE` (the root is still dirty
  from the other session), the task stays in flight and the user is told to
  re-pick it once the root is clean. Nothing in the root is touched.

## Verification

- The pre-phase red run is observed first. Afterwards
  `bash tests/test_integration_fields_roundtrip.sh`,
  `bash tests/test_integration_fields_sync.sh` and
  `python3 -m pytest tests/test_integration_fields_board_roundtrip.py` pass.
- Still passing: `tests/test_premise_baseline_field.sh`,
  `tests/test_premise_baseline_seeding.sh`, `tests/test_plan_approved_at_roundtrip.sh`,
  `tests/test_agent_instructions.sh`, `tests/test_sync_branch_mode_automerge.sh`,
  and `pytest tests/test_aitask_merge.py tests/test_board_persistence_seam.py`.
- `shellcheck .aitask-scripts/aitask_update.sh .aitask-scripts/aitask_create.sh .aitask-scripts/lib/integration_fields.sh`.
- `bash tests/run_all_python_tests.sh --test-dir tests`: read the last line
  only, and use `pipefail` if piped.

## Risk

### Code-health risk: medium
- A missed `write_task_file` call site, a missed save/restore, or a misnumbered positional (37–40) silently drops or shifts fields on some writer path · severity: low (residual — addressed by inline pre-phase frontmatter_roundtrip_all_writers) · → mitigation: inline pre-phase frontmatter_roundtrip_all_writers
- A reader or writer that disagrees with the shared parser (quoted or escaped keys, malformed YAML) reports `NONE` for a declared parent, or silently drops the declaration on rewrite, possibly after another file was already written · severity: low (residual — the classifier uses `task_yaml`, `NONE` only on a parsed mapping, `UNREADABLE:*` fails closed, one simple-form presence rule with a soundness argument, and a preflight over every file an invocation rewrites before any side effect, with a `write_task_file` backstop; measured against every existing task file) · → mitigation: none
- The simple-form preflight could start refusing existing task files that are not in simple form · severity: low (the measurement over `aitasks/` and the archive must show zero hits before shipping) · → mitigation: none
- The group merge comparison conflating absent and non-string values · severity: low (residual — an identity-preserving tuple, and a malformed group is always unresolved) · → mitigation: none
- A project-only (`--xdeprepo`) update makes a declared parent cross-repo without integration validation · severity: low (residual — stage B triggers on either side of the invariant; the classifier reports `cross_repo`) · → mitigation: none
- Concurrent edits pair a landing with a different declaration (a clean Git merge never reaches the merge helper; per-field resolution mixes the sides) · severity: medium (residual — group merge, a self-describing record, write-time binding, the read-time `INCONSISTENT` state, and real-sync tests; consumers in t2510_2/5/9 must honour the classifier, which notes carry) · → mitigation: none (built into the design)
- Committing alongside another session's uncommitted edits in the shared root · severity: low (residual — task worktree plus the guarded path-scoped commit; the Step 9 merge waits on a dirty root rather than touching it) · → mitigation: none
- Pre-write validation leaving `labels.txt` or the task file modified on a rejected combined request · severity: low (residual — stage B sits before label registration; byte-identical tests with controls) · → mitigation: none
- The `^{commit}` peel accepting tag objects · severity: low (residual — `cat-file -t`, plus a tag test) · → mitigation: none
- The Python dependency in the branch validator · severity: low (fails closed; the setter path is gated off by default) · → mitigation: none

### Goal-achievement risk: medium
- The Step 9 merge may be blocked by a dirty root (another session's edits) and leave the task in flight until that session commits · severity: medium · → mitigation: none (a safe stop; resume with `/aitask-pick 2510_1`)
- The record design departs from the parent plan's two-field wording, and t2510_2/5/9 must adopt the classifier contract · severity: low · → mitigation: none (Step 8e notes)
- The two-clone sync fixture may need adapting for frontmatter scenarios · severity: low · → mitigation: none (reuse `test_sync_branch_mode_automerge.sh`'s builder)

### Planned mitigations
- timing: pre-phase | name: frontmatter_roundtrip_all_writers | type: test | priority: high | effort: medium | inline_risk: low | added_complexity: low | addresses: silently dropped fields on an unmodeled writer path | desc: Write the every-writer round-trip test first and observe it red on the unmodified tree before modeling the fields

## Step 9 (Post-Implementation)

Review, then the guarded commit in the worktree and the plan commit via
`aitask_task_commit.sh`. The merge goes through the broker, or the task is left
in flight on `DIRTY_TREE`. Archive with `./.aitask-scripts/aitask_archive.sh 2510_1`,
then push.

Final Implementation Notes include "Notes for sibling tasks":
- the field set and the record encoding;
- the library and its helpers (`integration_state`, `integration_landing_parse`,
  `integration_branch_name_ok`, `integration_commit_exists`,
  `ait_task_data_is_legacy`, `integration_setter_gate`);
- the **classifier contract** (`INCONSISTENT` fails closed everywhere);
- that the parent plan's two-record wording is superseded.

"Upstream defects identified":
- the tag-peel acceptance in `normalize_premise_baseline`;
- the `followup_kind` invariant running after label registration;
- `aitask_update.sh`'s line-oriented `parse_yaml_frontmatter` silently dropping
  any quoted key, for every field, on rewrite.

At Step 8e, offer `/aitask-note` to:
- t2510_2 (the resolver maps `INCONSISTENT` to a refusal and reuses the legacy
  helper);
- t2510_5 (`final-land` and `reconcile` write the one bound record; the archive
  guard reads the classifier);
- t2510_9 (activation opens the gate and documents the flags).

## Final Implementation Notes

- **Actual work done:** all of steps 1–6 as planned. New `lib/integration_fields.sh`
  (gate, name/landing validators, commit check, legacy detection, classifier
  `integration_state`, fast-path check, agreement preflight); `aitask_update.sh` positionals
  37–40, four `--integration-*` flags, stage A (`validate_integration_flag_values`)
  and stage B (`validate_integration_request`), `parent_rewrite_target` +
  `batch_resulting_status`, preflight before any side effect (batch, interactive,
  parent) with a `write_task_file` backstop; `aitask_create.sh` three flags on
  `create_task_file` / `create_draft_file`; group merge in `board/aitask_merge.py`;
  `_integration_rows` + two detail rows on the board; fold no-op comment; docs
  (seed + three regenerated mirrors, `CLAUDE.md`, extension-points worked example).
- **Deviations from the plan:**
  - **Startup sourcing, not lazy.** The preflight runs on every update, so the
    library is sourced at startup by update and create, and added to
    `tests/lib/test_scaffold.sh::setup_fake_aitask_repo` (the
    source-on-startup ↔ scaffold rule). No fixture copies update/create without
    the scaffold (grep-checked); the 125 shell tests that touch update/create were
    re-run.
  - **The preflight is an agreement check, not the planned "simple form"
    grammar** (Change Request 2). The simple-form proof was patched twice
    (`value_closed`, then an anchor/tag rule and a quote scanner) and still let
    a quote opened on the next line through, while refusing valid files (an
    apostrophe in a flow list). The shipped preflight compares the two readers:
    `task_yaml` on the file versus `task_yaml` on the lines the writer would emit
    from `parse_yaml_frontmatter`'s view. Fast path without Python: no
    `integration` text and no backslash in the frontmatter.
  - **`website/content/docs/development/task-format.md` got four field rows.**
    `tests/test_docs_vocabulary_coverage.sh` fails any writable-but-undocumented
    field and has no exemption mechanism; the rows are minimal (t2510_10 still
    owns the user docs). They add no links.
  - **Interactive mode** has no test seam; its ordering is pinned structurally
    (line order of preflight vs label registration vs rename inside
    `run_interactive_mode`).
- **Issues encountered:**
  - `handle_child_task_completion`'s new early exit `[[ -n "$parent_file" ]] || return`
    returned 1 under `set -e`, so every non-child `--status Done` exited 1 after
    writing and skipped `--commit` (caught by `test_update_label_staging.sh` and
    `test_verification_stale.sh`). Fixed with explicit `return 0`; regression
    added (parent `--status Done --commit` exits 0 and commits), mutant-checked.
  - The roundtrip fixture first excluded `aitasks` via `.git/info/exclude`, which
    is shared by all worktrees and so hid `aitasks/` inside the data worktree,
    making `--commit` a silent no-op. Replaced by a tracked `.gitignore` on main.
  - `task_utils.sh` resolves sibling libraries through the caller's
    `SCRIPT_DIR`; test helpers that source it from a test file must set it.
- **Red control (unmodified tree):** `test_integration_fields_roundtrip.sh` Part A
  4 passed / 10 failed — every durability and create-serializer assertion red.
  The Python durability tests were **green** pre-change (board writers are
  generic YAML round-trips), which is expected, not a vacuous control.
  Mutants: preflight-always-OK → 46 failures; parent preflight using
  `$BATCH_STATUS` instead of the resulting status → exactly the two round-6
  already-Done cases fail; pre-change `aitask_merge.py` → sync scenario 2's clean
  path asserts the classifier verdict (fails on the old driver as expected).
- **Preflight measurement (shipped code):** of 1324 task files under `aitasks/`
  (active + archived), 13 mention `integration` in their frontmatter and take
  the parser route; 0 of them are refused. The rest take the fast path. Plan
  files are never written by `write_task_file`.
- **Verification (final):** `test_integration_fields_roundtrip.sh` 286/286,
  `test_integration_fields_sync.sh` 27/27, `test_integration_fields_board_roundtrip.py`
  18/18, premise/plan_approved/sync/fold/label-staging/verification-stale and
  `test_agent_instructions.sh` green, shellcheck clean on new files (remaining
  warnings in update/fold_mark pre-exist at HEAD). Pre-existing failures,
  identical on an untouched HEAD checkout: `test_find_files.sh`,
  `test_plan_approved_marker_contract.sh` (rendered skills absent in a worktree),
  `test_setup_failopen_probes.sh`.

### Notes for sibling tasks

- **Fields:** `integration_branch|base|target` (all three or none, parent-only,
  no `xdeprepo`) and `integration_landing` =
  `<intent|landed> <full sha> @ YYYY-MM-DD HH:MM on <branch> into <target>`,
  lowercase hex, workflow-written only (`--integration-landing` is internal).
  The parent plan's two-field (`integration_intent` / `integration_landed`)
  wording no longer applies.
- **Library** `lib/integration_fields.sh`: `integration_state`,
  `integration_landing_parse [--fields]`, `integration_branch_name_ok` (rc 1
  grammar / 2 ref-format / 3 YAML-mangled / 4 verifier unavailable),
  `integration_commit_exists` (`cat-file -t` = commit, never the `^{commit}`
  peel), `ait_task_data_is_legacy` (0 legacy / 1 branch / 2 unknown),
  `integration_setter_gate`, `integration_preflight [--interprets]`.
- **Classifier contract:** read the mode only through `integration_state`.
  `INCONSISTENT:*` and `UNREADABLE:*` are never "landed", never "free", never
  `NONE` — every consumer (resolver, archive guard, final-land, child creation)
  refuses with the reason. A clean Git merge can produce a mixed pair; only the
  classifier catches it.
- **Gate:** `AIT_INTEGRATION_PREVIEW=1`; activation (t2510_9) opens it and
  documents the flags. Legacy mode is always refused.
- **No-PyYAML limitation:** with the gate off and nothing interpreting the
  metadata, the plain shell path runs; canonical lines are preserved, other
  YAML spellings of the keys are not guaranteed.

- **Key decisions:** one self-describing landing record instead of two fields
  (user choice); the four keys merge as one identity-preserving group; the
  classifier is the only read path; the shell YAML reader is not extended (round 6
  narrowing) — the preflight compares `task_yaml` against the line parser's own
  output, with a gate-off fallback when PyYAML is missing.
- **Documentation review:** `website/content/docs/development/task-format.md`:
  level=ok prose=ok reader=not-run(not-beginner) claims=ok.
  `aidocs/framework/aitasks_extension_points.md`: level=findings:1 prose=ok
  reader=not-run(untagged) claims=ok; the finding (no `depth` field) is left as
  is, because no `aidocs/` page carries one and the guide's level model governs
  the site. No page was deleted or renamed.
- **Upstream defects identified:**
  - .aitask-scripts/aitask_update.sh:2599 — normalize_premise_baseline checks git cat-file -e <oid>^{commit}, which peels an annotated tag object id and accepts it as a commit, and also accepts a 40-digit prefix of a 64-digit commit id in a SHA-256 repository (no exact full-id match)
  - .aitask-scripts/aitask_update.sh:2396 — the followup_kind / manual_verification invariant runs after add_labels_csv_to_file (2319), so a call it refuses has already modified labels.txt
  - tests/test_verification_stale.sh:406 — assert_not_contains "997" fails whenever a generated commit sha happens to contain 997 (sha-dependent flake, seen once in the sweep, passes on rerun)
  - .aitask-scripts/aitask_update.sh:510 — the line-oriented parse_yaml_frontmatter skips quoted or escaped keys, so write_task_file silently drops them on any rewrite, for every field

## Post-Review Changes

### Change Request 1 (2026-12-14 11:40)
- **Requested by user:** verify and address seven review concerns.
- **Changes made:**
  1. Interactive `aitask_create.sh` reached `create_draft_file` with unvalidated
     `--integration-*` values (confirmed). Now refused before the mode split
     (`_INTEGRATION_FLAG_SEEN`, same pattern as `--premise-baseline`); tested in
     branch and legacy fixtures.
  2. `value_closed` accepted `&a "…` (confirmed) and, by the same reasoning, an
     unbalanced flow value ending in `]`. Replaced by a quote/bracket scanner;
     anchored or tagged values are not simple. Writer regression: three
     swallowing shapes are refused and stay `NONE`. Re-measured: 0 of 1314 task
     files non-simple.
  3. `integration_commit_exists` accepted a 40-digit prefix in a SHA-256 repo
     (confirmed). Now requires `rev-parse` of the name to equal the name, then
     the commit type. SHA-256 unit test (prefix refused, full id accepted).
  4. The classifier accepted `HEAD` (confirmed). `integration_state` now runs
     `git check-ref-format --branch` on the three branch-valued fields of a
     `DECLARED`/`LANDING` verdict; tests for a HEAD branch and a HEAD target.
  5. The seed example's inline comments made the documented lines non-simple
     (confirmed). Comments moved to their own lines in the seed and `CLAUDE.md`;
     mirrors regenerated; a test copies the seed's three lines into a task and
     updates it.
  6. Website scope: user chose minimal rows (format and meaning only); the CLI
     flags, the preview variable and the refusal rules are left to t2510_10.
  7. Merge group key simplified to raw values with a missing sentinel (the
     malformed check already runs first); `import json` dropped. Applied now
     rather than as a follow-up because the code is not yet committed.
  Every fix was mutant-checked: removing it fails its regression.
- **Files affected:** `.aitask-scripts/aitask_create.sh`,
  `.aitask-scripts/lib/integration_fields.sh`, `.aitask-scripts/board/aitask_merge.py`,
  `seed/aitasks_agent_instructions.seed.md`, `AGENTS.md`, `.codex/instructions.md`,
  `.opencode/instructions.md`, `CLAUDE.md`, `website/content/docs/development/task-format.md`,
  `aidocs/framework/aitasks_extension_points.md`, `tests/test_integration_fields_roundtrip.sh`,
  `tests/test_integration_fields_board_roundtrip.py`.
- **Concern resolutions:** 5 fixed (seed, mirrors, `CLAUDE.md`); 6 fixed
  (task-format.md trimmed, CLI guidance deferred to t2510_10 via Step 8e note);
  the worked example in `aitasks_extension_points.md` records 1–4.

### Change Request 2 (2026-12-14 12:40)
- **Requested by user:** verify and address three more review concerns.
- **Changes made:**
  1. A quote opened on the line after `extra:` swallowed a column-0
     integration trio that the writer then promoted (confirmed: NONE → DECLARED).
  2. An apostrophe in a flow list (`[docs/O'Brien.md]`) made a canonical
     declared parent unrewritable (confirmed). Both are the same defect class
     as round 5's: a syntactic "simple form" proof of YAML. Replaced it with an
     agreement check (see Deviations). `integration_frontmatter_simple` and the
     `present` glue mode are gone; `agree` mode and
     `integration_frontmatter_unmentioned` replace them;
     `integration_preflight_or_die` supplies the line parser's view from a
     subshell. "Needs the parser" is now a non-empty integration value or a
     cross-repo flag, so `""` clears keep the no-PyYAML fallback (stage B still
     runs on them). Tests: 7 disagree and 4 agree cases through the real
     updater, including both reproductions; fast-path unit cases; the
     unbalanced-flow swallow case is now an expected success (the line parser
     rejoins the flow list, so both readers agree and nothing is promoted); a
     BOM-prefixed file and an unparseable frontmatter without `integration` no
     longer refuse (neither reader sees an integration key; that is the
     writer's pre-existing behaviour). Mutants: accept DISAGREE (61 failures),
     drop the writer view (38), fast path for everything (72), parent not
     preflighted (4).
  3. The merge comment now describes the shipped rule order (follow-up
     disposition applied now; the code is uncommitted).
- **Files affected:** `.aitask-scripts/lib/integration_fields.sh`,
  `.aitask-scripts/aitask_update.sh`, `.aitask-scripts/board/aitask_merge.py`,
  `aidocs/framework/aitasks_extension_points.md`,
  `tests/test_integration_fields_roundtrip.sh`.
- **Concern resolutions:** the preservation bullet of the worked example in
  `aitasks_extension_points.md` was rewritten for the agreement check.

### Change Request 3 (2026-12-14 13:30)
- **Requested by user:** verify and address three more review concerns.
- **Changes made:**
  1. A fully CRLF file took the fast path (`---\r` is not `---`), while YAML
     reads its declaration through Python's universal newlines; a `--priority`
     update turned DECLARED into NONE (confirmed). The fast path now splits
     lines with `tr '\r' '\n'` (process substitution, because awk exits early
     and a SIGPIPE'd `tr` would fail a caller's pipefail), so such a file goes
     to the agreement check and is refused.
  2. Stage B compared a landing's `on`/`into` against the raw line value of a
     quoted `integration_branch: "aitask/x"`, refusing a matching landing
     (confirmed). 3. A quoted `"xdeprepo":` key is invisible to the line parser,
     so a declaration passed stage B and the rewrite dropped the cross-project
     setting (confirmed). Fix for both: on agreement the glue prints what YAML
     read for the four keys and `xdeprepo` (`AGREE:<\x1f-separated>`; `S<text>`
     string, `X` other, empty absent); `integration_preflight_or_die --capture`
     stores it as `PARSED_*`, and stage B (including the landing-exists rule)
     judges parsed values for every field the call does not set. Without a
     parser read (fast path, no-PyYAML fallback) the parsed values are the line
     parser's own.
  Tests: quoted declaration + matching landing accepted and bound, same-value
  re-set keeps the landing; quoted `xdeprepo` + declaration refused with the
  task, `labels.txt` and tree byte-identical; fully CRLF declared task refused
  and still DECLARED. Mutants: fast path without universal newlines (5
  failures), xdeprepo from the line parser (3), stage B on raw values (6).
- **Files affected:** `.aitask-scripts/lib/integration_fields.sh`,
  `.aitask-scripts/aitask_update.sh`, `aidocs/framework/aitasks_extension_points.md`,
  `tests/test_integration_fields_roundtrip.sh`.
- **Measurement:** unchanged, 1324 task files, 13 on the parser route, 0 refused.

### Post-merge verification (2026-12-15)

- Merged into `main` at `45c4c7372` through the broker, after `main` had moved
  on by t2523 (five priority levels; 10 shared files), t2535, t2526, t2462_2,
  t2502, t2520_1. The texts merged cleanly; the combined tree was tested under
  the held reservation.
- Gates: `risk_evaluated` pass. On the merged tree:
  `test_integration_fields_roundtrip.sh`, `test_integration_fields_sync.sh`,
  premise-baseline (field + seeding), `test_plan_approved_at_roundtrip.sh`,
  `test_agent_instructions.sh`, `test_sync_branch_mode_automerge.sh` (171/171),
  t2523's `test_priority_five_levels.sh`, `test_task_levels.sh` (36/36),
  `test_ls_display_and_filters.sh` all pass; pytest
  `test_integration_fields_board_roundtrip.py` + `test_aitask_merge.py` +
  `test_board_persistence_seam.py` 168 passed, `test_board_priority_cycle.py` +
  `test_roadmap_policy.py` 78 passed. `shellcheck -S warning`: only the
  pre-existing SC2034 (`ORIGINAL_ARGS`) in `aitask_update.sh`.
- The Step 9 merge was first blocked (`DIRTY_TREE`) by other sessions'
  uncommitted root files; it ran once those were committed, the last being the
  `ait setup`-written `[mcp_servers.aitask_questions]` registration in
  `.codex/config.toml`, committed at the user's request (`88025c004`).
