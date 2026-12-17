---
Task: t2537_fix_update_writer_upstream_defects.md
Base branch: main
Output branch: main
---

# t2537 — Fix the aitask_update.sh writer's upstream defects

## Context

t2510_1 (integration_* frontmatter fields) had to harden its own paths in
`.aitask-scripts/aitask_update.sh` against four defects it found in the shared
writer, and it left the shared writer itself unfixed:

1. `normalize_premise_baseline` validates with `git cat-file -e <oid>^{commit}`.
   That accepts an annotated tag's object id (the `^{commit}` suffix peels the
   tag to its commit), and in a SHA-256 repository it accepts the first 40 digits
   of a 64-digit commit id (as an abbreviated name).
2. Batch mode registers supplied labels in `labels.txt` (`add_labels_csv_to_file`)
   **before** several refusals, so a refused call still changes the vocabulary.
   The task names the followup_kind / manual_verification invariant, but the same
   ordering bug also affects the `--plan-approved-at` format check, the
   file_references read guard, `validate_parent_completion`, and the empty-name
   check after sanitizing. Interactive mode has the same bug twice: it writes the
   label vocabulary inside its edit loop, and it renames the file (`mv`) before
   `validate_parent_completion` and the invariant.
3. `tests/test_verification_stale.sh` asserts `assert_not_contains "997"` (and
   `"999"` twice) against output that also prints the fixture's random baseline
   sha (on the `BASELINE:` and `DISPLAY:` lines), so the test fails whenever that
   sha happens to contain the digits. The output carries no culprit sha, so the
   task's suggestion ("assert against the neighbour's full sha") does not apply.
   The deterministic fix is to mask the one known sha before asserting.
4. The line parser (`parse_yaml_frontmatter`, regex `^([a-z_]+):`) cannot see
   quoted or escaped keys (`"priority": low`, `"pri\x6frity": low`), keys with a
   space before the colon, or keys split by a YAML-only line break. On rewrite
   the writer drops them, and for modeled fields it replaces them with defaults
   (priority becomes `medium`). The reverse also happens: a column-0 `key:` line
   inside another value's multi-line quoted scalar is a key only to the line
   parser, and a rewrite promotes it to a real key.

Intended outcome: every refusal writes nothing. The premise baseline accepts only
a full commit id. The test no longer depends on the sha's digits. A rewrite never
silently drops or invents a top-level key that YAML sees.

## Implementation

### Pre-phase (risk mitigations)

1. [measure_key_preflight_on_corpus] Before wiring the new key preflight
   (step 4) into the writer, run it standalone over every task file
   (`find aitasks/ -name 't*.md'`, active + archived, ~1336 files) and confirm
   **zero refusals**. The fast path was already measured during planning: 28
   files go to the parser (5 `assigned_to: ''`, 23 indented
   `artifacts:`/`attachments:` blocks), and all of them should agree. If any
   file disagrees, stop and report it before continuing. That would mean either
   a real hidden-key file or a false refusal on the hot update path
   (pick/gate transitions).

### 1. Premise baseline: exact full-id commit check

`.aitask-scripts/aitask_update.sh`, `normalize_premise_baseline` (~l.2648):
replace

```bash
if ! git cat-file -e "${oid}^{commit}" 2>/dev/null; then
```

with the shared rule already in `lib/integration_fields.sh`
(`integration_commit_exists`: `rev-parse --verify --quiet "<oid>^{object}"` must
equal the input, then `cat-file -t` = commit):

```bash
if ! integration_commit_exists "$oid"; then
    die "Invalid --premise-baseline value: '$oid' is not the full id of a commit in this repository (an annotated tag's id, or an abbreviated id, is refused; resolve with: git rev-parse --verify <rev>^{commit})"
fi
```

`oid` is already lowercased just above. The lib is already sourced by
`aitask_update.sh`. Update the comment above the function to state the
exact-match rule.

### 2. Batch mode: register labels only after every refusal

`run_batch_mode` (~l.2346–2390): keep the label normalization and
`process_label_operations` where they are (pure). **Move** only the
vocabulary-write block (`_stage_labels=false` … `add_labels_csv_to_file
"$_supplied_labels"` … `info "Added to label vocabulary…"`) down to just before
`# Handle rename` (~l.2533), i.e. after the followup invariant, the
`--plan-approved-at` check, the file_references guard, `validate_parent_completion`
and the sanitized-name check. Hoist the `sanitized_name` computation and its
empty-name `die` above the moved block, so every refusal precedes the first side
effect. `_stage_labels` is read only later at ~l.2596 (staging), so it is
unaffected. Update the comment so it says "registration runs after every
refusal, immediately before the first side effect (rename/write)". Also check the
nearby stage-B comment that says "before label registration"; it stays true.

### 3. Interactive mode: decide everything, then write

`run_interactive_mode` currently has two side effects that happen before refusals
which can still fire: the label-vocabulary write inside the edit loop (~l.1919,
`add_labels_csv_to_file`), and the rename `mv` (~l.1960), which runs before both
`validate_parent_completion` (~l.1973) and the followup invariant (~l.1980).
Restructure it so the loop only *decides*, and the tail validates, then writes:

- `labels)` branch: replace the `add_labels_csv_to_file` call with
  normalization only, using the two-call split `add_labels_csv_to_file` itself
  uses: `_dropped=$(normalize_labels_csv "$new_labels" 2>&1 >/dev/null)`,
  `new_labels=$(normalize_labels_csv "$new_labels" 2>/dev/null)`. Keep the
  existing dropped-label `warn` (reading `_dropped`), and set
  `labels_edited=true`. The display (`Labels updated to:`) is unchanged.
- `issue_type)` branch: check the invariant when the user picks a type. If the
  pair would be forbidden, `warn` and keep the previous type (the selection is
  refused, the session continues). The final check below stays as the backstop,
  for example for a file that already violates the invariant.
- Tail after the loop, in this order: `validate_parent_completion`, then
  `enforce_manual_verification_kind_invariant` (both moved above the rename),
  then **the first side effects**: the vocabulary write
  (`[[ $labels_edited == true ]] && add_labels_csv_to_file "$new_labels"`, setting
  `LABELS_VOCAB_DIRTY=true` when `AIT_LABELS_ADDED` is non-empty; the staging at
  ~l.2035 reads it unchanged), then the rename, then `write_task_file`.
- Comment the ordering rule at the tail: every refusal comes before the first
  write, matching the batch path.

### 4. Quoted / escaped keys: key-set agreement preflight

`.aitask-scripts/aitask_update.sh`:

- `parse_yaml_frontmatter`: reset `CURRENT_SEEN_KEYS=""`, and in the loop append
  every matched key (`CURRENT_SEEN_KEYS+="$key "`) before the `case`. Keys are
  `[a-z_]+`, so a space-separated list is safe.
- New `frontmatter_keys_canonical <file>`: a pure-awk fast path that **routes to
  the parser** rather than refusing. It is an **allowlist** of the line shapes the
  writer itself emits, never a denylist of known-bad forms. (The extension-points
  doc records that syntactic "simple form" shortcuts keep missing YAML edges; the
  first draft of this step skipped indented lines, so a uniformly indented
  mapping, a quote opened on an indented continuation line, and an anchor before
  a quote all got past it.) Return 0 only when:
  - the first line is not exactly `---` **and does not begin with `---\r`**.
    Then neither reader sees frontmatter: `task_yaml.FRONTMATTER_RE` needs
    `\A---\n` and the line parser needs `---`. A first line beginning `---\r`
    is a CRLF file, or a lone-CR file whose first awk "line" is the whole
    file; Python's universal newlines turn both into `---\n…`, so YAML reads
    them and they route to the parser. **Or:**
  - every line up to the first exact `---` passes the **line-break and byte
    check first**: no `\r` and no byte ≥ 0x80 (NEL, U+2028/2029, any
    non-ASCII), so no YAML-only line break can hide a second logical line
    behind an accepted one. Then the line is one of:
    - blank, or a column-0 `#` comment (accepted only after the check above:
      `# x<U+2028>"priority": low` is otherwise read by YAML as a quoted key);
    - `^[a-z_]+:$`;
    - `^[a-z_]+: <V>` where the line also has no tab, `"`, `'`, `\`, `{`,
      `}` or backtick; `<V>` does not start with a space or with any of
      `& * ! | > ? % @`; and when `<V>` starts with `[` the line ends with `]`
      (a single-line flow list).

  Anything else (an indented line, a tab-led line, `- item`, `? key`, a quoted
  or spaced key, a block scalar, an anchor, alias or tag, any quote) goes to the
  parser. Measured on the corpus during planning: 28 of 1336 task files go to the
  parser (5 `assigned_to: ''`, 23 indented `artifacts:`/`attachments:` blocks,
  which the writer keeps verbatim); the rest take the fast path. Use LC_ALL=C and
  process substitution, not a pipe, like `integration_frontmatter_unmentioned`.
- New `frontmatter_keys_preflight <file> <seen_keys>`: fast path → 0. Otherwise
  run an inline Python snippet (`resolve_python`; `sys.path` hygiene and
  `task_yaml` import as in `_AIT_INTEGRATION_GLUE`). It reads the file **the way
  the glue does** (`open(..., encoding="utf-8")`, universal newlines, so a CRLF
  or lone-CR file is seen as YAML consumers see it), parses it with
  `task_yaml.parse_frontmatter(text, require_mapping=True)`, and compares YAML's
  top-level key set with the seen keys (a non-string YAML key never matches).
  When YAML finds no frontmatter at all (`None`), it prints `AGREE`: YAML
  consumers read nothing from that file, so there is nothing to lose.
  Output `AGREE`, `DISAGREE:<yaml-only reprs>|<writer-only keys>` (repr'd, each
  capped) or `UNREADABLE:<reason>`. Mapping:
  - `AGREE` → 0.
  - `DISAGREE` → 1, with the message: "frontmatter keys: in <file> the YAML
    parser and this writer see different keys (YAML only: …; writer only: …) —
    quoted or escaped keys, a space before ':', YAML-only line breaks, or a
    key-like line inside another value; rewrite them as plain 'key: value'
    lines".
  - `UNREADABLE:parser_unavailable` → 0, with a one-line stderr warning. This
    matches the documented no-PyYAML limitation of the integration preflight.
  - `UNREADABLE:parse_error|not_mapping|…` → 0. YAML reads nothing from such a
    file, so there is no YAML view to lose, and refusing it would block every
    update of an already-broken task.
- Wire it into `integration_preflight_or_die`, the single choke point already
  run on every file a call rewrites: batch task (~l.2114), batch parent
  (~l.2117), interactive task/parent (~l.1824/1827) and the `write_task_file`
  backstop (~l.754). The subshell that captures the writer's view prints
  `CURRENT_SEEN_KEYS` as a 5th line. Run the key check **before** the
  integration check, and update the function's header comment (it is now the
  writer preflight for both checks). The name stays, to limit churn.
- Scope notes: plain unknown keys (`foo: x`) are still dropped on rewrite by
  design. Both readers see them, so they agree. A quoted unknown key is now
  refused, which is stricter but fails safe and never loses data. The check
  compares **key sets**, so a value both readers attribute to the same key but
  read differently (for example a block scalar `priority: |` on a modeled key)
  is not caught. That is a value-level gap outside this task's quoted-key scope.
  Step 8b will offer it as an upstream-defect follow-up with a concrete repro.

### 5. Test flake

`tests/test_verification_stale.sh`: add the helper
`mask_baseline() { printf '%s' "${1//$2/<BASELINE>}"; }` (base = the fixture's
`base` sha, the only sha the helper prints). In the three tests (~l.360, 383,
406), assert `999`/`997` against `"$(mask_baseline "$out" "$base")"`. Comment why:
the baseline sha is printed on the BASELINE and DISPLAY lines, and random hex can
contain the digits.

### 6. Tests (new + extended)

- `tests/test_premise_baseline_field.sh`: add a check that an annotated tag's
  object id is refused, with the task file byte-unchanged. In the SHA-256 block,
  add a check that the 40-digit prefix of a 64-digit commit id is refused (and
  that the full id is still accepted).
- New `tests/test_update_refusal_writes_nothing.sh` (fixture pattern from
  `test_premise_baseline_field.sh`). Each refused batch call carries
  `--add-label brandnew` and asserts that `labels.txt` and the task file are
  unchanged. The refused calls: `--followup-kind manual_verification` on a
  feature task, `--type feature` on an MV-kind task, an invalid
  `--plan-approved-at`, `--status Done` on a parent with pending children, and
  `--name '!!!'` (sanitizes to empty), which must also leave the filename
  unchanged.
- New interactive cases in `tests/test_update_refusal_writes_nothing.sh`,
  driven by a scripted menu fixture: an executable `fzf` stub on `PATH` that
  pops answers from a queue file (the queue pattern of
  `tests/test_label_yaml_words.sh` `run_picker`, but as a PATH script so the
  child process sees it), with stdin supplying the `read -rp` answers (new
  label, new name). Scenario A: a parent with pending children → labels
  (`>> Add new label`, `brandnew`, `>> Done with labels`), rename (`newname`),
  status `Done`, `Done - save changes` → non-zero exit, and the original
  filename still exists, the new name does not, the task bytes are unchanged and
  `labels.txt` is unchanged. Scenario B: a task that already violates the
  invariant (`followup_kind: manual_verification`, `issue_type: feature`) → add
  a label + rename + save → refused, nothing written. Scenario C:
  selection-time refusal. On an MV-kind MV task, pick type `feature` (refused
  with a warning), **then make a separate valid edit** (priority → `low`), then
  save. That reaches the real save path instead of "No changes made". Assert
  exit 0, `priority: low` written, `issue_type` still `manual_verification`,
  and the warning text present.
- New `tests/test_update_frontmatter_keys.sh`: general-field (not integration)
  regressions. Each refusal case updates with `--priority high --add-label
  brandnew` and asserts non-zero exit, the task file byte-identical and
  `labels.txt` untouched, and first asserts the precondition that `task_yaml`
  reads the hidden key (for example the quoted `priority` reads `low`), so the
  case is not vacuous. Refused:
  - `"priority": low`, `"pri\x6frity": low`, `priority : low`, `? priority\n: low`;
  - a **uniformly indented** mapping (`  "priority": low` / `  status: Ready` …);
  - a column-0 `status: Done` inside a double-quoted `contributor:` value
    opened on the same line, opened **after an anchor** (`contributor: &a "x`)
    or a tag (`!!str "x`), or opened on an **indented continuation line**
    (`contributor:\n  "x\nstatus: Done"`);
  - a U+2028-joined key, a NEL-joined key, a lone-CR-joined key, and a fully
    CRLF file;
  - a **column-0 comment** followed on the same physical line by U+2028, by
    NEL and by a lone CR, each followed by `"priority": low` (three fixtures);
  - a file that uses **lone CR throughout** (`---\rpriority: high\r"status":
    Done\r---\r\rBody\r`), which must not leave through the first-line
    shortcut;
  - a child `--status Done` whose **parent** has a quoted key (the child file
    must also be unchanged).

  Must succeed, and keep what YAML reads: a canonical file, `assigned_to: ''`
  (goes to the parser, keys agree), an `artifacts:` block, a non-ASCII
  `contributor: Åsa`, and a single-line flow list containing an apostrophe.
  Fast-path unit cases call `frontmatter_keys_canonical` directly (`source` the
  script's functions via the existing test pattern, or invoke it through a tiny
  shim) and assert that each refused fixture routes to the parser while the
  canonical one does not. **Routing-only** cases (no refusal asserted): a
  tab-led line (PyYAML raises a ScannerError on it, so under the documented
  parse-error fail-open it is not a refusal case), a `--- ` first line with a
  trailing space, and a BOM before `---` (both readers see no frontmatter, so
  these take the shortcut). One explicit **fail-open** case pins the policy: an
  unclosed `labels: [a` goes to the parser, YAML cannot parse it, and the
  update proceeds. If PyYAML is unavailable, the refusal cases print SKIP lines
  rather than passing silently.
- Pre-fix controls: run the new refusal and key tests against the unmodified
  script (`git stash` is forbidden, so copy the HEAD script into scratch with
  `git show HEAD:…`), and confirm the refusal cases FAIL there.

### 7. Docs

`aidocs/framework/aitasks_extension_points.md`, in the bullet "The line-oriented
writer must not drop or invent what YAML sees": add a sub-bullet for the general
key-set agreement check (the allowlist fast path and why it is an allowlist,
the comparison, the fail-open cases, the plain-unknown-key and value-level scope
notes). Also note that label registration and the rename now run after every
refusal, in both batch and interactive mode.

### Post-implementation

Step 9 (Post-Implementation): commit the code and test changes
(`bug: … (t2537)`), then archive through the workflow.

## Verification

- `bash tests/test_premise_baseline_field.sh`
- `bash tests/test_update_refusal_writes_nothing.sh`
- `bash tests/test_update_frontmatter_keys.sh`
- `bash tests/test_verification_stale.sh`
- Regression suite for the touched writer:
  `tests/test_integration_fields_roundtrip.sh`, `test_update_label_staging.sh`,
  `test_label_autoadd.sh`, `test_followup_kind_roundtrip.sh`,
  `test_followup_kind_seams.sh`, `test_update_multiline_yaml.sh`,
  `test_characterize_batch_label_frontmatter.sh`, `test_premise_check_workflow.sh`,
  `test_update_landing.sh`, `test_update_cross_repo.sh`, `test_anchor_update.sh`,
  `test_boardcol_update.sh`
- `shellcheck .aitask-scripts/aitask_update.sh`
- The corpus measurement from the pre-phase (zero refusals).

## Risk

### Code-health risk: medium
- The key preflight runs on every rewrite, including hot paths (pick claim, gate transitions, board moves); a false DISAGREE would halt workflows, and a triggered file pays a Python spawn · severity: low (residual — addressed by inline pre-phase measure_key_preflight_on_corpus) · → mitigation: inline pre-phase measure_key_preflight_on_corpus
- Reordering the label-vocabulary write and the interactive invariant inside a ~2900-line script could miss a later `die` or a hidden dependency on the write · severity: low · → mitigation: none (pinned by tests/test_update_refusal_writes_nothing.sh, part of the plan)

- The interactive restructure changes when the vocabulary write and the rename happen; a scripted-menu fixture is new ground for this script (fzf stub + stdin) and could pass vacuously if a menu answer is mis-sequenced · severity: low · → mitigation: none (each scenario asserts a positive control: scenario C must actually save, and A/B check that the refusal message names the expected rule)

### Goal-achievement risk: low
- Key-set agreement does not catch value-level disagreements on a key both readers see (YAML reads a value differently from what the writer re-emits, e.g. a block scalar on a modeled key) · severity: low · → mitigation: none (outside the task's quoted-key scope; offered as an upstream-defect follow-up at Step 8b)

### Planned mitigations
- timing: pre-phase | name: measure_key_preflight_on_corpus | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: false refusals of the key preflight on the hot update path | desc: run the new key preflight over every active + archived task file and require zero refusals before wiring it into the writer

## Implementation Progress

- [x] Pre-phase `measure_key_preflight_on_corpus`: 1337 task files (active +
  archived), 1309 fast path, 28 parser route, all 28 a positive `AGREE`
  (not fail-open), **0 refusals**. The writer's own `parse_yaml_frontmatter`
  (extracted from the script) supplied the seen keys.
- [x] Step 1: premise baseline uses `integration_commit_exists`.
- [x] Step 2: batch label-vocabulary write moved after every refusal; the
  sanitized-name check is hoisted above it.
- [x] Step 3: interactive loop only decides; type pick refused at selection
  (`manual_verification_kind_pair_ok`, new predicate in
  `lib/followup_kinds_sh.sh`, shared with `enforce_…`); tail validates, then
  vocabulary → rename → write.
- [x] Step 4: `lib/frontmatter_keys.sh` (new), `CURRENT_SEEN_KEYS`, wired into
  `integration_preflight_or_die` before the integration check.
- [x] Step 5: `mask_baseline` + a positive precondition per masked assertion.
- [x] Step 6: tests extended / created; pre-fix controls run against the HEAD
  scripts copied into scratch (all 18 key-refusal cases, both premise cases
  and every labels/rename refusal assertion FAIL there).
- [x] Step 7: extension-points doc updated (key-set check, refused-update
  ordering, and the premise-baseline rule, which still described the old
  `cat-file -e <oid>^{commit}` check).

### Deviations
- The key logic lives in a new `lib/frontmatter_keys.sh`, not inline in
  `aitask_update.sh`; `tests/lib/test_scaffold.sh` copies it (source-on-startup
  rule).
- `tests/test_integration_fields_roundtrip.sh`: the quoted-`"xdeprepo"` case is
  now refused first by the general key-set check (still refused, nothing
  written). Its `refused` helper takes `REFUSED_EXPECT` to name the expected
  check; that case expects `frontmatter keys`.
- The `--- ` (trailing space) and BOM cases take the fast-path shortcut (neither
  reader sees frontmatter), asserted with a YAML `NOFM` precondition.
- Added two "Key features" bullets to
  `website/content/docs/commands/task-management.md` (`ait update`): a refused
  update changes nothing, and the new key refusal a hand-edited task can hit.
  Not in the plan; the doc guide maps `ait` behaviour changes to `commands/`.
- Verification beyond the plan: all 86 shell tests that invoke the update
  writer pass (4-way parallel sweep); `check_links.py --build` passes.

### Deferred to the Step 8b upstream-defect follow-up
Both stay out of this task's quoted-key scope. They go into ONE upstream-defect
follow-up together (value-level / key-identity agreement):

1. **Value-level gap** (from the Risk section): a value both readers attribute
   to the same key but read differently, e.g. a block scalar `priority: |` on a
   modeled key.
2. **Key-identity collision** (raised in review): the key-set check compares
   key *sets*, so a key-like line inside a quoted value that shadows a REAL key
   of the same name passes. Repro (verified 2026-12-16 against the t2537 code):
   ```
   ---
   contributor: "x
   priority: high"
   "priority": low
   effort: medium
   ...
   ---
   ```
   YAML reads `priority='low'`, `contributor='x priority: high'`; the line
   parser sees `contributor`, `priority` (`high"`), and no quoted key, so both
   key sets are identical → `AGREE`. An unrelated `ait update --batch <id>
   --effort low` is **accepted** and rewrites `priority: high"`: priority
   changes from `low`, and the file no longer parses as YAML (unclosed quote).
   Impact is therefore corruption, not only a value change. Anchors:
   `.aitask-scripts/lib/frontmatter_keys.sh:78` (set comparison only) and
   `.aitask-scripts/aitask_update.sh:604` (line regex matches inside quoted
   scalars). A likely fix direction: compare per-key line positions / counts
   (or the writer's re-emitted block parsed by YAML against the original, as the
   integration glue does for its four fields), not only the key set.
3. **Inline comment inside a child list** (raised in review, round 5): the
   writer's value-level list parser keeps an inline comment as part of the last
   id. Repro: a parent with `children_to_implement: [t81_2, t81_1] # pending`;
   folding `t81_1` emits CHILD_REMOVED and commits
   `children_to_implement: [t81_2, t81_1#pending]` (anchor:
   `.aitask-scripts/aitask_update.sh:662`). Same value-level class as 1.

Further board follow-ups (raised in review round 8, outside this task):

5. **Board cascade leaves staged deletions outside the archive commit**
   (pre-existing; the original implementation behaves the same): after a
   successful cascade archive (`_do_archive`, `aitask_board.py`), the
   disposable child's task and plan files remain staged deletions, because the
   archive script's scoped commit does not name them. Fix direction: include
   the exact cascade deletion paths in the scoped commit, with an
   unrelated-staged-entry control.
6. **Retained-child warning is invisible on the board**: when an archival keeps
   a folded child because another task's file started listing it after the
   checks (`handle_folded_tasks`), the warning goes to stderr, and the board's
   success path shows only "Archived <id> as superseded". Fix direction: an
   explicit archive result record (e.g. `FOLDED_KEPT:<id>:<parent>`) that the
   board surfaces.

A SECOND, separate follow-up (pre-existing, exposed by the folded-task
eligibility work, raised in review round 5):

4. **Folded-task status is read line-wise**: `folded_task_kept`
   (`aitask_archive.sh`) uses `read_task_status`, a line reader, so archival
   deletes a folded child YAML reads as protected: a quoted `"status":
   Implementing` key, or a quoted `"Done"` value. Both emit FOLDED_DELETED and
   commit the deletion (the original code behaves the same). Fix direction:
   resolve the protected status from the YAML view, and do not delete when the
   status cannot be established.

## Post-Review Changes

### Change Request 1 (2026-12-16 09:20)
- **Requested by user:** record the deferred key-identity collision (a
  column-0 `priority: high` inside a multi-line quoted `contributor` value,
  followed by the real quoted `"priority": low`) with its reproduction, keep it
  deferred, and include it in the planned upstream-defect follow-up alongside
  the block-scalar case.
- **Changes made:** reproduced it against the implemented code (accepted
  update; priority rewritten to `high"`; file left unparseable by YAML) and
  recorded it above under "Deferred to the Step 8b upstream-defect follow-up",
  together with the value-level gap. No code change (disposition: follow-up).
- **Files affected:** `aiplans/p2537_fix_update_writer_upstream_defects.md`

### Change Request 2 (2026-12-16 10:30)
- **Requested by user:** four blocking concerns, all verified as valid:
  (1) the board's child delete (`aitask_board.py` `_do_delete`) and cascade
  archive (`_do_archive`) ignore `aitask_update.sh --remove-child`'s status, so
  a parent the new preflight refuses is left listing a deleted child while the
  board reports success; (2) `aitask_fold_mark.sh` swallows the parent cleanup
  and transitive repoint with `|| true` (fold exits 0, CHILD_REMOVED +
  COMMITTED, parent still lists both children), and archive's folded-child
  cleanup does the same; (3) interactive mode checks a hypothetical-Done parent
  before the menu (over-refuses child-only edits) and does not re-check at save
  time (a concurrent edit to the task or parent is refused only after the
  label and the child's Done were written); (4) `frontmatter_keys.sh` turns a
  validator crash / empty / malformed output into `parse_error` and accepts it
  (PYTHONIOENCODING=ascii + a non-ASCII quoted key reset priority).
- **Changes made:**
  - `aitask_update.sh`: new `--validate-only` batch flag (stops at the refusal
    boundary, writes nothing; refused without `--batch`; help text). Interactive
    mode drops the pre-menu Done-parent check and re-runs the preflight on the
    task and on the parent the FINAL status rewrites, right before the first
    write. Key-preflight message backslashes doubled before `die` (`echo -e`
    would turn `caf\xe9` back into a raw byte).
  - `lib/frontmatter_keys.sh`: `ascii()` key display; only `yaml.YAMLError`
    (parse_error), not_mapping and an explicit parser_unavailable fail open;
    any other exception / exit / output is `FAILED:` and refused.
  - `board/aitask_board.py`: `_remove_child_from_parent` helper; delete
    validates the parent rewrite before decref/unfold, checks the real rewrite
    (keeps files on a race refusal); cascade archive aborts at the first
    refused removal before any child file is removed.
  - `aitask_fold_mark.sh`: parent cleanup only when the parent lists the child
    (`children_list_contains`, new in `lib/task_utils.sh`), transitive repoint
    only for existing tasks; refusals `die` → transaction rollback; records only
    for completed rewrites. Header updated.
  - `aitask_archive.sh`: `folded_child_parent_file` + `validate_folded_parent_rewrites`
    (--validate-only) before the first write (top of `handle_folded_tasks`, and
    in `archive_child`'s decide-before-writing block for the child and the
    parent archived with it); the in-loop cleanup now dies on refusal.
  - Audit beyond the list: `aitask_pick_own.sh` wrote the claim status under
    `set -e` after taking the lock, so a refused write left the lock held — it
    now validates the status write before `acquire_lock` (Step 1d). Audited and
    left as is: `aitask_create.sh:559` (`--add-child` failure falls back to a
    narrow line edit that keeps the parent's other lines), `aitask_archive.sh:753`
    (first mutation of `archive_child`, errexit aborts cleanly), the board
    detail-screen writers and unfold (already checked), `obsolete`/`gate`/
    `premise_stale`/`followup_backfill` (already checked).
  - Tests: `tests/test_writer_refusal_callers.sh` (new: fold A1-A4, archive
    B1-B3), `tests/test_board_parent_update_refusal.py` (new), scenarios E-G +
    Part C (`--validate-only`) in `test_update_refusal_writes_nothing.sh`
    (fzf stub gained a `!cmd` mid-menu hook), Part D (validator failures) in
    `test_update_frontmatter_keys.sh`, case 11 in
    `test_pick_own_expect_status.sh`; `test_board_scoped_task_commit.py` wires
    the new helper; `test_integration_fields_roundtrip.sh` structural checks
    now pin the save-time, final-status parent check. Pre-fix controls (HEAD
    board / fold_mark / archive / pick_own, and the pre-round interactive and
    glue code, each in a scratch copy) fail exactly the new assertions.
  - Docs: aidocs extension points (save-time interactive check, glue failure
    policy, `--validate-only` + caller rules), website `ait update` option row.
- **Files affected:** `.aitask-scripts/aitask_update.sh`,
  `.aitask-scripts/lib/frontmatter_keys.sh`, `.aitask-scripts/lib/task_utils.sh`,
  `.aitask-scripts/board/aitask_board.py`, `.aitask-scripts/aitask_fold_mark.sh`,
  `.aitask-scripts/aitask_archive.sh`, `.aitask-scripts/aitask_pick_own.sh`,
  tests listed above, `aidocs/framework/aitasks_extension_points.md`,
  `website/content/docs/commands/task-management.md`.

### Change Request 3 (2026-12-16 11:40)
- **Requested by user:** three blocking concerns, all verified as valid:
  (1) `aitask_create.sh` fell back to `update_parent_children_inline` when
  `--add-child` was refused, committing invalid YAML for a wrapped list
  (`[t42_1, , t42_3]` + an orphaned continuation) and duplicate keys for a
  quoted `"children_to_implement"`, in both `--commit` and `--finalize`;
  (2) `children_list_contains` (line reader only) missed a quoted
  `"children_to_implement"`, so fold and archival skipped the parent rewrite,
  and with it the writer's refusal; (3) pick_own's pre-lock validation does not
  cover the under-lock sync: a quoted key synced in by `verify_expected_status`
  made the status write fail under `set -e` with the lock held.
- **Changes made:**
  - `aitask_create.sh`: the inline fallback is removed. `_parent_add_child_writer`
    (writer only; a missing writer is an error), `parent_add_child_check`
    (`--validate-only`) under the child lock before the first write of a child
    creation, in batch `--commit` and in `finalize_draft`. The parent is updated
    before label registration in both paths (batch child labels moved to
    `_batch_register_labels` after the parent update), and a refusal of the real
    update removes only the just-written child file. `_child_create_refused`
    releases the lock and dies; the draft is kept.
  - `lib/frontmatter_keys.sh`: `children_list_may_contain` replaces
    `children_list_contains` (removed from `lib/task_utils.sh`). "Absent" only
    when the line reader and YAML both say so; a list only YAML sees (a quoted
    key), or a file YAML cannot read, counts as listed. Sourced by fold_mark and
    archive. (A wrapped list is seen by both readers; A6/B5 are controls.)
  - `aitask_pick_own.sh`: a refused Step 3 status write releases the lock with
    `_release_claim_lock` and exits 1.
  - Tests: `test_writer_refusal_callers.sh` A5/A6 (fold: quoted key refused and
    rolled back; wrapped list removed), B4/B5 (archive), Part C (create: wrapped
    and quoted parents refused for `--commit` and `--finalize`, draft kept,
    labels untouched; wrapped-list control keeps all three ids) — 87/87;
    `test_pick_own_expect_status.sh` case 11b (in-window quoted key via the
    two-clone hook: exit 1, status Ready, lock free). Pre-fix controls fail
    every new refusal assertion (33 in the caller file, 11b's lock check).
  - Fixtures that create child tasks now ship `aitask_update.sh` (they relied
    on the removed fallback): `test_anchor_create.sh`,
    `test_followup_kind_roundtrip.sh`,
    `test_characterize_batch_label_frontmatter.sh`, `test_label_autoadd.sh`.
    `test_integration_fields_roundtrip.sh`'s t2510_1 case that pinned "create
    under a quoted-key parent still creates the child (via the line edit)" now
    pins the refusal: non-zero, no child, parent byte-unchanged.
  - Docs: aidocs caller list (create, provable absence, pick_own release).
- **Files affected:** `.aitask-scripts/aitask_create.sh`,
  `.aitask-scripts/lib/frontmatter_keys.sh`, `.aitask-scripts/lib/task_utils.sh`,
  `.aitask-scripts/aitask_fold_mark.sh`, `.aitask-scripts/aitask_archive.sh`,
  `.aitask-scripts/aitask_pick_own.sh`, `tests/test_writer_refusal_callers.sh`,
  `tests/test_pick_own_expect_status.sh`,
  `aidocs/framework/aitasks_extension_points.md`.

### Change Request 4 (2026-12-17)
- **Requested by user:** seven blocking concerns, all verified as valid:
  (1) archive_child's parent-archival decision ignored folded siblings
  handle_folded_tasks removes, so the parent's folded-parent check ran only
  after the child had moved; (2) a folded-child parent rewritten by archival was
  left out of the scoped commit (pre-existing, now reachable); (3) the glues
  treated any import failure (task_yaml raising, a shadowing module) as "no
  parser" and failed open; (4) fold committed every folded child's parent,
  rewritten or not, carrying another session's uncommitted edit; (5) the
  manual-verification carry-over was created and committed before the archival's
  refusals (pre-existing ordering); (6) the folded-parent check also covered
  folded tasks the cleanup keeps (Implementing/Done); (7) `--validate-only` and
  the interactive label menu created/touched task_types.txt and labels.txt.
- **Changes made:**
  - `aitask_archive.sh`: `folded_task_file` + `folded_task_kept` (one
    eligibility rule for checks and cleanup); `archive_child_preflight`
    (counts the folded siblings the run deletes, decides
    CHILD_RUN_ARCHIVES_PARENT, runs the parent approval guard, the parent
    --remove-child check and both folded-parent checks); main orders
    `verification_gate_and_carryover check` → gate/approval guards → preflight
    → `create` → archival; the parent is archived only when the preflight
    decision and the post-move list agree; `FOLDED_PARENT_PATHS` +
    `stage_folded_parent_paths` put every rewritten parent in the commit.
  - `aitask_fold_mark.sh`: folded-child parents are snapshotted
    (`fold_parent_candidates`) but join `fold_paths` only when Step 4b rewrote
    them.
  - `lib/frontmatter_keys.sh`, `lib/integration_fields.sh`: `task_yaml` from the
    framework lib dir first (`sys.path.insert(0, …)`); only
    `ModuleNotFoundError` for `yaml` is parser_unavailable; anything else
    propagates (refused). Membership glue also inserts the lib dir first.
  - `aitask_update.sh`: `get_valid_task_types` is a pure read
    (`ensure_task_types_file` removed); the interactive label menu uses the new
    pure `read_existing_labels` (`lib/task_utils.sh`). `get_existing_labels`
    keeps its create-if-missing (pinned by test_label_vocabulary_lib.sh).
  - Tests: `test_writer_refusal_callers.sh` A2b, B3/B5 HEAD + status checks,
    B6, B7 (Implementing/Done), B8 (carry-over stub never called, two attempts)
    — 113/113; `test_update_frontmatter_keys.sh` Part E (shadow task_yaml,
    task_yaml import error, broken vs missing PyYAML, integration glue) —
    153/153; `test_update_refusal_writes_nothing.sh` Part D (vocabulary files
    neither created nor touched) — 72/72; `test_metadata_writer_inventory.py`
    pins `aitask_update.sh` as a file (its only metadata write is labels.txt via
    the pinned lib helper). `test_integration_fields_roundtrip.sh`'s no-PyYAML
    seam now raises `ModuleNotFoundError(name="yaml")` (what a missing install
    raises) instead of a plain `ImportError`, which the glues now refuse.
    Pre-fix controls: every new assertion fails on the
    old code (HEAD archive/fold for A2b/B3/B5/B6/B8; the round-3 eligibility for
    B7; the old import block for Part E; the old vocabulary reads for Part D).
  - Docs: aidocs (glue import policy, archival decide-first order, fold commit
    set, pure vocabulary reads).
- **Files affected:** `.aitask-scripts/aitask_archive.sh`,
  `.aitask-scripts/aitask_fold_mark.sh`, `.aitask-scripts/aitask_update.sh`,
  `.aitask-scripts/lib/frontmatter_keys.sh`,
  `.aitask-scripts/lib/integration_fields.sh`, `.aitask-scripts/lib/task_utils.sh`,
  `tests/test_writer_refusal_callers.sh`, `tests/test_update_frontmatter_keys.sh`,
  `tests/test_update_refusal_writes_nothing.sh`,
  `tests/test_metadata_writer_inventory.py`,
  `aidocs/framework/aitasks_extension_points.md`.

### Change Request 5 (2026-12-17)
- **Requested by user:** three blocking concerns and three follow-ups, all
  verified as valid. Blocking: (1) fold snapshotted every candidate parent up
  front, so a later refusal restored a parent the fold had skipped, erasing a
  concurrent staged edit; (2) archival committed a rewritten folded-child parent
  whole, carrying another session's unrelated edit; (3) new comments carried the
  current task id. Follow-ups: (4) `folded_task_kept` reads status line-wise;
  (5) an inline comment in a child list is kept in the last id; (6)
  `read_existing_labels` duplicated `get_existing_labels`.
- **Changes made:**
  - `aitask_fold_mark.sh`: no up-front parent snapshot; Step 4b calls
    `txn_snap_add` on the parent right before its rewrite (a parent already
    snapshotted keeps its pre-fold snapshot).
  - `aitask_archive.sh`: `validate_folded_parent_rewrites <task_file>
    [owned_file...]` also refuses, before any change, a parent with changes that
    are not the archival's (`task_git status --porcelain`, staged or unstaged);
    files the archival owns (the archived task, a child run's parent) are exempt.
  - Comments: the current task id removed from every new or edited comment in
    the changed scripts and tests (a fixture tag renamed `premise-probe`).
  - (6) done here, not deferred: `get_existing_labels` = `ensure_labels_file`
    + `read_existing_labels` (test_label_vocabulary_lib.sh 50/50).
  - (4) and (5) recorded under "Deferred to the Step 8b upstream-defect
    follow-up" with their reproductions.
  - Tests: `test_writer_refusal_callers.sh` A7 (concurrent staged edit to a
    skipped parent survives a later rollback; injected through a writer wrapper,
    marker-file precondition), B9/B10 (unstaged/staged foreign edit → refused
    before any change, status unchanged), B11 control (owned parent with an edit
    archives) — 130/130. Pre-fix controls (round-4 fold and archive): A7, B9 and
    B10 fail.
- **Files affected:** `.aitask-scripts/aitask_fold_mark.sh`,
  `.aitask-scripts/aitask_archive.sh`, `.aitask-scripts/lib/task_utils.sh`,
  every changed script and test (comments), `tests/test_writer_refusal_callers.sh`.

### Change Request 6 (2026-12-17)
- **Requested by user:** two blocking concerns, both verified as valid.
  (1) The board's cascade archive edits the primary and deletes children before
  the archive script can refuse an external folded-child parent; asked for an
  archive validation-only mode exiting right before
  `verification_gate_and_carryover create`, called by `_do_archive` with
  `--superseded` before its first mutation (no cascade rollback, no Python
  copies of the checks, `--dry-run` unchanged). (2) The external-parent
  cleanliness check ran once; an edit landing after it (reproduced: a staged
  edit to t81 while t82 was being checked) was rewritten and committed with the
  archival.
- **Changes made:**
  - `aitask_archive.sh --validate-only`: runs the whole decision sequence and
    exits 0 (`VALIDATED:<id>`) just before the first write; refused with
    `--dry-run`. Board `_do_archive` calls it with `--superseded` first and
    stops on refusal with nothing changed.
  - External parents (folded-child parents the archival does not own): the
    checked state (worktree blob + index entry) is recorded and re-checked just
    before the first write (refusal, nothing changed). After that point a
    change does not stop the run half-way: the parent is rewritten from the
    expected content, the commit stages the archival's own rewrite, and the
    other version is set aside and put back uncommitted after the commit (an
    EXIT trap covers early exits), with a warning.
  - Tests: board `test_archive_refusal_is_checked_before_the_cascade`
    (primary, child, plan, folded child, index and commit count unchanged);
    callers B12 (edit during the checks → refused, the edit still staged, no
    commit), B13 unstaged/staged (edit after the parent's rewrite), B14 (edit
    after the checks, before the parent's rewrite) — HEAD has only the
    archival's change, the edit is back uncommitted, no set-aside copy left;
    archive `--validate-only` pass/refuse/`--dry-run` cases. The caller test
    now uses a run-level TMPDIR (it left per-repo lock bases behind).
    164/164; board refusal tests 4/4; `test_board_task_op_worker_groups.py`
    updated for the extra call (9/9).
  - Pre-fix controls: without the board pre-check the new board test fails;
    with the archive protections disabled B12 and B13 fail (10 assertions),
    reproducing the foreign edit in HEAD.
  - aidocs: the board pre-check, `--validate-only`, the external-parent rule.
- **Files affected:** `.aitask-scripts/aitask_archive.sh`,
  `.aitask-scripts/board/aitask_board.py`,
  `tests/test_board_parent_update_refusal.py`,
  `tests/test_board_task_op_worker_groups.py`,
  `tests/test_writer_refusal_callers.sh`,
  `aidocs/framework/aitasks_extension_points.md`.

### Change Request 7 (2026-12-17)
- **Requested by user:** one blocking concern, verified as valid. The CR6
  external-parent repair (set the other session's version aside, rewrite from
  the expected content, commit the archival's rewrite, put the other version
  back) can still commit another session's edit, loses a staged-only version
  (the restore puts back the worktree file only) and overwrites a newer
  worktree change made during the window. Asked to give up automatic repair of
  stale external parents: refuse instead, and remove the tracking and
  set-aside machinery.
- **Changes made** (`aitask_archive.sh`):
  - Removed `EXT_PARENT_*` / `EXT_SWAPPED_*`, `_parent_state`,
    `_ext_parent_index`, `recheck_external_parents`,
    `_set_aside_external_parent`, `restore_external_parent_edits` and their
    EXIT traps; `stage_folded_parent_paths` is plain `add -u` again.
  - New `folded_parent_owned`. `validate_folded_parent_rewrites <task_file>
    [owned...]` refuses before any change when a deleted folded child's parent
    may still list it (`folded_child_parent_file`) and is not owned, naming
    the child, the parent and the repair (`./ait update --batch <p>
    --remove-child t<c> --commit`, then archive again); an owned parent gets the
    writer `--validate-only` check as before. The uncommitted-changes check is
    gone (only owned parents are rewritten).
  - `handle_folded_tasks <num> <file> [owned...]` (same owned files as the
    checks) never rewrites an unowned parent: if one lists the child after the
    checks, the folded task is kept with a warning (before any FOLDED_ISSUE /
    FOLDED_PR output), never deleted.
  - Kept: owned-parent cleanup, protected (Implementing/Done) children, proven
    no-op skips, `--validate-only` and the board pre-check.
- **Tests** (`tests/test_writer_refusal_callers.sh`, 160/160): B3 (clean
  external parent → refused, names child/parent/repair; HEAD, index and files
  unchanged; after the named repair the archival succeeds), B5 (wrapped list:
  external → refused; owned → rewritten), B9/B10 (foreign edits → refused,
  untouched), B12 (parent lists the child only after the checks → child kept,
  parent never rewritten, the other edit left uncommitted, owned cleanup still
  done), `--validate-only` pass/refuse/`--dry-run`. B13/B14 removed with the
  machinery. Board test: the external parent is canonical now (refused by
  ownership), with an archive `--validate-only` precondition.
  Pre-fix control (every parent treated as owned): B3, B5, B9/B10, B12 and the
  validate-only refusal fail (31 assertions).
- **Docs:** aidocs archive bullet: the ownership rule, the diagnostic and why
  repair is not automatic; the CR6 set-aside description is removed.
- **Files affected:** `.aitask-scripts/aitask_archive.sh`,
  `tests/test_writer_refusal_callers.sh`,
  `tests/test_board_parent_update_refusal.py`,
  `aidocs/framework/aitasks_extension_points.md`.

### Change Request 8 (2026-12-17)
- **Requested by user:** two blocking concerns and three follow-ups, all
  verified as valid. Blocking: (1) an external parent whose reference was
  removed but not committed (staged or unstaged) passed the live-file check;
  the archival deleted the child while HEAD's parent still listed it (the
  archival commit never names that parent); (2) the refusal and warning
  recommended `ait update ... --remove-child ... --commit` unconditionally,
  which commits whatever else is uncommitted in that parent. Follow-ups:
  (3) board cascade leaves staged deletions outside the archive commit
  (pre-existing); (4) the retained-child warning is invisible on the board;
  (5) the board's pre-check ran even without a cascade.
- **Changes made:**
  - `aitask_archive.sh`: `folded_child_external_parent <id> <owned...>` prints
    `<parent>|live` or `<parent>|committed` for an unowned parent that may list
    the child in its working file or, failing that, in `HEAD:<parent>` (read
    through the same `children_list_may_contain` via a temporary file; an
    unreadable committed version refuses). Used by the checks (refusal) and
    the cleanup (keep + warn), each with an explicit `|| die` around the
    substitution.
  - `external_parent_guidance <parent> <id> <where> <next>`: clean parent →
    the `--commit` command; dirty parent → "Do NOT run ... now: it commits the
    whole file", coordinate first; uncommitted removal → commit that removal
    and only it. `<next>` is "archive again" (refusal) or "delete the folded
    task" (retained-child warning).
  - (5) done here: the board runs the archive pre-check only when there is a
    cascade (`test_board_task_op_worker_groups.py` back to its HEAD content).
  - (3) and (4) recorded under "Deferred to the Step 8b upstream-defect
    follow-up".
  - Tests: callers B15 unstaged/staged (both `--validate-only` and the
    archival refuse; parent, status and HEAD unchanged), B16 control
    (unrelated edit, no reference anywhere → succeeds, the edit untouched and
    uncommitted), B3 clean-parent wording, B9/B10 dirty-parent wording
    ("Do NOT run", never "no uncommitted changes"), B12 warning wording —
    192/192. Board: `test_uncommitted_removal_in_the_external_parent_is_refused`
    on the separate task-data checkout, via a shared setup/assert helper (5/5).
  - Pre-fix control (no committed check, round-7 guidance): B15 (including
    "no commit was made"), the B3/B9/B10 wording checks and the new board test
    fail (19 + 1).
  - aidocs: the committed-version rule and the state-dependent repair.
- **Files affected:** `.aitask-scripts/aitask_archive.sh`,
  `.aitask-scripts/board/aitask_board.py`,
  `tests/test_writer_refusal_callers.sh`,
  `tests/test_board_parent_update_refusal.py`,
  `tests/test_board_task_op_worker_groups.py` (restored),
  `aidocs/framework/aitasks_extension_points.md`.

### Change Request 9 (2026-12-17)
- **Requested by user:** two blocking concerns, both verified as valid.
  (1) `folded_child_external_parent` found the parent through the working
  directory only and checked HEAD at that live path: an uncommitted deletion
  or rename of the parent (staged or unstaged) hid the committed original, and
  a failed `cat-file -e` counted as absence. (2) The cleanup's rewrite target
  came from a second lookup with no ownership check: a reference appearing in
  an external parent between the two lookups made the archival rewrite and
  commit that file (with another session's unrelated edit).
- **Changes made** (`aitask_archive.sh`):
  - `folded_child_external_parent`: checks every live `t<p>_*.md`, then
    resolves committed parents by task id from
    `task_git ls-tree --name-only HEAD -- $TASK_DIR/` and reads each unowned
    one with `task_git show HEAD:<entry>`; either git read failing returns
    non-zero (with a warning), so the caller refuses. Guidance wording for the
    committed case covers removal, deletion or rename.
  - The path handed to the writer is ownership-checked again, in the checks
    (refuse) and in the cleanup (keep the folded child, warn).
- **Tests** (`tests/test_writer_refusal_callers.sh`, 248/248): B17 parent
  deleted / renamed × unstaged / staged (both `--validate-only` and the
  archival refuse, status and HEAD unchanged); B18 control (no parent anywhere
  → succeeds); B19 (`ls-tree` fails with 128 → refused; the same repo with a
  working git archives); B19b (`show` of the committed parent fails → refused);
  B20 (a reference and an unrelated edit injected into t81 during the
  cleanup's HEAD read → child kept with a warning, HEAD without the edit, the
  edit left uncommitted). Board: `test_uncommitted_deletion_of_the_external_parent_is_refused`
  on the separate task-data checkout (6/6).
  Pre-fix control (round-8 lookup, no ownership check on the rewrite target):
  B17, B19 and B20 fail (39 assertions), and the new board test fails.
- **Docs:** aidocs: committed parent by task id, failed reads refuse, ownership
  re-checked on the rewrite target.
- **Files affected:** `.aitask-scripts/aitask_archive.sh`,
  `tests/test_writer_refusal_callers.sh`,
  `tests/test_board_parent_update_refusal.py`,
  `aidocs/framework/aitasks_extension_points.md`.

### Change Request 10 (2026-12-17)
- **Requested by user:** one blocking concern, verified as valid: the
  committed-parent lookup read `ls-tree --name-only` as newline-separated
  text; git C-quotes a path with non-ASCII or special characters by default
  (`core.quotePath`), so a committed `t81_café.md` or `t81_a"b.md` parent was
  never matched, and an uncommitted removal there let the archival delete the
  child while HEAD still listed it.
- **Changes made** (`aitask_archive.sh`, `folded_child_external_parent`):
  `task_git ls-tree -z --name-only HEAD -- $TASK_DIR/` written to a checked
  temporary file (a git failure returns non-zero before anything is read),
  read with `read -r -d ''`; the loop records its result and failure, and the
  listing and every per-parent temporary file are removed on every path.
- **Tests** (`tests/test_writer_refusal_callers.sh`, 270/270): B17b for
  `t81_café.md` and `t81_a"b.md`, with the default quoting asserted as a
  precondition (no `core.quotePath`, `ls-tree` output quoted) and the reference
  removed by the real writer without a commit; both `--validate-only` and the
  archival refuse, nothing changes. Pre-fix control (newline-delimited
  listing): B17b fails for both names (14 assertions); the earlier deletion,
  rename, failed-read and intervening-edit cases still pass.
- **Files affected:** `.aitask-scripts/aitask_archive.sh`,
  `tests/test_writer_refusal_callers.sh`.

### Change Request 11 (2026-12-17)
- **Requested by user:** one low follow-up, verified as valid and done here (a
  test-only fix): B17b's precondition required `core.quotePath` to be absent, so
  an inherited setting failed it falsely.
- **Changes made** (`tests/test_writer_refusal_callers.sh`): B17b sets
  `core.quotePath true` in each disposable repository and keeps the behavioural
  precondition (plain `ls-tree` output quotes the name); the absence assertion
  is removed. 268/268 with no global setting and with a global
  `core.quotePath` of false or true (`GIT_CONFIG_GLOBAL`). An environment-level
  override (`GIT_CONFIG_COUNT`) outranks repository config, so it still makes
  the precondition fail loudly rather than pass vacuously.
- **Files affected:** `tests/test_writer_refusal_callers.sh`.

## Final Implementation Notes
- **Actual work done:** all four defects of the task are fixed in
  `aitask_update.sh`: (1) `--premise-baseline` accepts only the full id of a
  commit (`integration_commit_exists`), refusing an annotated tag's id and a
  40-digit prefix in a SHA-256 repository; (2) every refusal comes before the
  first write in batch and interactive mode (labels.txt, the rename and the
  task file), and batch mode gained `--validate-only`; (3) the
  test_verification_stale.sh flake is fixed by masking the fixture's baseline
  sha; (4) a new key-set agreement preflight (`lib/frontmatter_keys.sh`: an
  allowlist fast path, then a YAML comparison) refuses a file whose keys YAML
  and the line writer see differently, so quoted, escaped, spaced or
  YAML-only-line-break keys are neither dropped nor invented on rewrite. The
  review rounds widened the scope to every caller that rewrites another task
  through the writer and ignored its refusal: `aitask_fold_mark.sh` (refusal
  rolls the fold back; a parent is snapshotted and committed only when it is
  actually rewritten), `aitask_archive.sh` (decides everything before its first
  write; `--validate-only`; rewrites only parents it owns and refuses on any
  other task's parent that still references a folded child, live or in HEAD,
  with state-dependent repair advice), `aitask_create.sh` (the child's parent
  update is checked under the child lock before any write; the line-edit
  fallback that corrupted wrapped lists is removed), `aitask_pick_own.sh`
  (pre-lock `--validate-only`; a refused status write releases the lock), and
  the board (`_do_delete` validates first; `_do_archive` runs the archive
  `--validate-only` before a cascade and stops on a refused `--remove-child`).
- **Deviations from plan:** the plan covered the writer only; the callers
  above, the archive's ownership rule, `--validate-only` for the archive, the
  removal of `ensure_task_types_file` (vocabulary reads are now pure) and the
  `read_existing_labels` split were added in review rounds 2-11 (see
  Post-Review Changes). Round 6 added an automatic repair of other tasks'
  parents during archival; round 7 removed it again in favour of refusing,
  because it could commit or lose another session's edits.
- **Issues encountered:** `die`'s `echo -e` re-expanded escapes (message
  backslashes doubled); fixtures that copied only some scripts relied on the
  removed create fallback (they now copy `aitask_update.sh`); a test that left
  per-repo lock bases in `$TMPDIR` now uses `tests/lib/run_tmpdir.sh`; an EXIT
  trap in archive tripped the archive-sweep re-arm tripwire (moot after round
  7); `git ls-tree` without `-z` C-quotes non-ASCII names.
- **Key decisions:** the key preflight fails open only on parse errors,
  non-mappings and a missing PyYAML (every other glue failure refuses);
  membership "absent" needs both the line reader and YAML to agree; the
  archival never rewrites a file it does not own and treats a failed git read
  as a refusal, never as "not listed"; repair advice offers the committing
  command only for a clean parent.
- **Documentation review:**
  `aidocs/framework/aitasks_extension_points.md` — level=findings:1,
  prose=ok, reader=not-run(untagged), claims=ok; unresolved: the page has no
  `depth` field — left as it is (aidocs pages carry no frontmatter and sit
  outside the reader-level model; pre-existing, page-wide).
  `website/content/docs/commands/task-management.md` — level=ok, prose=ok,
  reader=not-run(not-beginner), claims=ok. No page deleted or renamed.
- **Upstream defects identified:**
  - .aitask-scripts/aitask_update.sh:662 — value-level parse of children_to_implement keeps an inline comment in the last id (`[t81_2, t81_1] # pending` → `t81_1#pending` after a fold); same value-level gap as a block scalar on a modeled key (`priority: |`) and the key-identity collision (a key-like line inside a quoted value shadowing a real key of the same name passes the key-SET comparison at `.aitask-scripts/lib/frontmatter_keys.sh:100` and a rewrite corrupts the file)
  - .aitask-scripts/aitask_archive.sh:613 — folded_task_kept reads status with the line reader (read_task_status), so archival deletes a folded child YAML reads as Implementing/Done under a quoted "status" key or a quoted "Done" value; should resolve the status from the YAML view and refuse deletion when it cannot be established
  - .aitask-scripts/board/aitask_board.py:6707 — a successful cascade archive leaves the disposable child's task and plan files as staged deletions outside the archive script's scoped commit (pre-existing)
  - .aitask-scripts/board/aitask_board.py:6736 — the archive's retained-folded-child warning (aitask_archive.sh:817) goes to stderr and the board's success path shows only "Archived <id> as superseded"; needs an explicit result record the board surfaces
