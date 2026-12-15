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
