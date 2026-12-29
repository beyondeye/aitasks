---
Task: t2672_setup_tmux_session_name_from_repo.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2672: `ait setup` explains the tmux session question and suggests the repo name

## Context

`setup_tmux_default_session` (`.aitask-scripts/aitask_setup.sh:7411`) asks only
`tmux session name [aitasks]:`. It never says what the name is for. Its default is the
framework's name, so two projects that both accept it collide: `ait ide` in the second
one refuses to start. After this change setup explains the question in three lines and
suggests the project's own repo name, everywhere it needs a default.

## Decisions

1. **Order of names.** `origin` repo name → `project.name` → directory name. The first
   one that is still usable after cleaning wins, and `aitasks` is the last resort. So a
   repo name with nothing usable left tries the next source before `aitasks`.
2. **Subdirectory installs skip the `origin` name.** Setup allows an install below the
   git root after a confirmation. Two such projects in one repo would both get the repo's
   name, which is the collision this task removes.
3. **Running session notice (left open by the task): yes, but only when it applies.**
   Setup says something only if it wrote a name other than `aitasks` and a running session
   `aitasks` carries this project's own stamp. Fresh installs see nothing. If tmux cannot
   be read, setup stays silent. It promises no new session: `ait ide` refuses to nest
   inside the old one, and it attaches when the new name already exists.
4. **The moved `project.name` reader is fixed for comments and null.** Measured today:
   `project: # identity` hides the whole block, `name: my-app  # note` reads as
   `my-app  # note`, `name:  # note` as `# note`, and `null` as `null`. Each gives a wrong
   suggestion. The reader is shared, so `ait projects add` / `group sync` read these
   values correctly too.
5. **A secret in the remote URL never becomes a name.** The query and fragment go first,
   for every URL form, before anything else is parsed. A last segment that holds `@` can be
   a real repo name (`feat@2026.git`) or what is left of a malformed `user:token@host`. It
   is kept only when it is clearly inside a path: a local path, a `file://` URL, or a
   well-formed `host/…` or `user@host:…` with at least one path segment before it.
   Otherwise the next source is used.
6. **A failed config write must leave the file whole.** Measured today: when the copy in
   `_set_tmux_default_session_config` fails, the function still reports success (the `rm`
   after it hides the failure) and `project_config.yaml` is left at 0 bytes. Reporting the
   failure alone would make it worse: the fallback write would start from the empty file
   and drop every other setting. So the write goes through `lib/atomic_write.sh`, as
   `record_codex_questions_decision` already does for this same file. The scratch directory
   before it is unchecked too: when `mktemp -d` fails, the function goes on to
   `mkdir -p /aitasks/metadata`, because its caller's `if !` turns off `set -e`.

## Implementation

### 1. New `.aitask-scripts/lib/project_name.sh`

No dependencies, no Python, no `info`/`warn`. It has a double-source guard and holds:

- `read_project_field <root> <key>` and `project_name_for_root <root>`, moved from
  `aitask_projects.sh:145` and `:196`. Two changes in the awk. The block header becomes
  `/^project:([[:space:]]+#.*|[[:space:]]*)$/`, so a trailing comment is accepted. The two
  quote-stripping `gsub` lines become: a value that starts with a complete `"…"` or `'…'`
  is the text inside it; otherwise drop a `#` comment (at the start or after whitespace),
  and read `~`, `null`, `Null`, `NULL` as empty.
- `repo_name_from_remote_url <url>`, prototyped on 53 forms:

  ```bash
  repo_name_from_remote_url() {
      # Query and fragment first, for every form: they can hold a token, a `/` or a `://`.
      local url="${1%%[?#]*}" path auth name in_path=0
      local auth_re='^(.*@)?([^:@]+|\[[^]]*\])(:[0-9]+)?$'    # [user@]host[:port]
      while [[ "$url" == */ ]]; do url="${url%/}"; done
      url="${url%/.git}"                         # a non-bare local repository
      while [[ "$url" == */ ]]; do url="${url%/}"; done
      case "$url" in
          *://*)
              path="${url#*://}"
              # Host only, no path: the rest can be `user:token@host`. Never a name.
              [[ "$path" == */* ]] || return 0
              auth="${path%%/*}"; path="${path#*/}"
              if [[ "$url" == file://* ]] || [[ "$auth" =~ $auth_re && "$path" == */* ]]; then
                  in_path=1
              fi
              name=$(printf '%s' "${path##*/}" | LC_ALL=C sed -E 's/%[0-9A-Fa-f]{2}/_/g')
              ;;
          /*|./*|../*) in_path=1; name="${url##*/}" ;;
          *)                                     # git@host:org/repo.git
              if [[ "$url" == *@*:*/* ]]; then in_path=1; fi
              name="${url##*/}"; name="${name##*:}"
              ;;
      esac
      # `@` outside a clear path can be the end of a malformed `user:token@host`.
      [[ $in_path -eq 1 || "$name" != *@* ]] || return 0
      printf '%s\n' "${name%.git}"
  }
  ```
- `repo_name_for_root <root>`: prints nothing unless both hold:
  - `git -C <root> rev-parse --show-prefix` succeeds and is empty (decision 2);
  - `git -C <root> config --get remote.origin.url` is not empty. Without a URL (a
    fetch-only or blank `origin`), `git remote get-url origin` prints the word `origin`
    and exits 0, which would suggest `origin` to every such project.

  Then it parses `git -C <root> remote get-url origin`, which also applies `insteadOf`
  aliases. Local git config only, no network.
- `tmux_safe_name <name>`: `LC_ALL=C tr -c 'A-Za-z0-9_-' '_'`, drop leading `-`, print
  nothing when no letter or digit is left.
- `session_name_candidates_for_root <root>`: resolves the root with `cd … && pwd` first
  (setup passes `…/.aitask-scripts/..`, whose `basename` is `..`), then prints the cleaned
  names in order, one per line, skipping empty ones.

### 2. `.aitask-scripts/aitask_projects.sh`

Delete the two functions and source `lib/project_name.sh` beside the other libs, in the
same `# shellcheck source=` + `source "$SCRIPT_DIR/lib/…"` form. No scaffold change is
needed: tests run the real script or copy the whole directory.

### 3. `.aitask-scripts/aitask_setup.sh`

- New `_suggest_tmux_session_name <project_dir>`: gets the candidates through an isolated
  `bash -c` that sources `$SETUP_LIB_DIR/project_name.sh`. It prints the first candidate
  that `_tmux_bootstrap_session_name_ok` accepts (this rejects `_ait_control`), or
  `aitasks` if there is none or the lib call fails. It never prints the URL.
- `setup_tmux_default_session`:
  - `default_name=$(_suggest_tmux_session_name "$project_dir")`. The existing Enter,
    non-interactive, invalid-name and failed-write paths already use `$default_name`.
  - Use the existing `_setup_stdin_is_tty` instead of `[[ -t 0 ]]`, so tests can drive the
    prompt. Before asking, print:

    ```
    This names the tmux session where 'ait ide' opens this project's windows.
    Every project needs its own name, so the repo name is a good choice.
    To change it later: 'ait settings' (Tmux tab) or aitasks/metadata/project_config.yaml.
    ```
  - The invalid-name warning also covers the reserved name: `Session name '<x>' cannot be
    used ('.' and ':' are not allowed, '_ait_control' is reserved); using '<default>'`.
  - The rule for typed names does not change.
- `_set_tmux_default_session_config`:
  - Check the scratch directory before anything uses it:

    ```bash
    tmproot=$(mktemp -d) || tmproot=""
    if [[ -z "$tmproot" ]] || ! mkdir -p "$tmproot/aitasks/metadata"; then
        [[ -z "$tmproot" ]] || rm -rf "$tmproot"
        warn "Could not create a scratch directory; leaving project_config.yaml unchanged"
        return 1
    fi
    ```
  - Replace the final `cat … > "$config_file"` with `ait_atomic_render "$config_file" cat
    "$tmproot/…/project_config.yaml"` (sourced from `$SETUP_LIB_DIR`). Keep its status
    across the `rm -rf "$tmproot"` and return it, so the existing fallback in the caller
    runs, on an intact file.
- New `_note_running_default_session <project_dir> <name>`, called after the success line
  (decision 3). It reads the stamp with `_setup_tmux_bootstrap_call
  _tmux_bootstrap_read_stamp aitasks`, so tmux is still reached only through the gateway,
  and compares physical paths. Message:

  ```
  '<name>' is now this project's default session name for future 'ait ide' launches.
  Its running session 'aitasks' is left as it is. Detach from it (Ctrl-b d) before you run 'ait ide'.
  ```

### 4. Text that describes the old default

- `seed/project_config.yaml`: say that setup suggests the repo name, that each project
  needs its own name, and use `default_session: my-project` as the example. The notes on
  the `aitasks` fallback stay: they are still true.
- `settings_app.py` `TMUX_CONFIG_SCHEMA["default_session"]`: the detail names `ait ide`,
  one name per project, and `aitasks` when unset.
- `minimonitor_app.py` `_session_is_ambiguous` docstring and the comment at
  `tests/test_minimonitor_own_header_session.py:468`: both say the seed documents
  `aitasks` as its example. Reword only; the logic does not change.
- `setup-install.md`: new step 7 "tmux session name", between the task ID counter and the
  Python venv (the real order). The later steps are renumbered.
- `terminal-setup.md`: line 37 (setup fills the name in), the `--session` flag line, the
  "two projects in parallel" part (plain `ait ide` in each project; `--session` or a
  different `default_session` when two names are equal), and the `attach -t` example.
- `tuis/monitor/how-to.md:14`: "`aitasks` by default" becomes "`aitasks` when unset".

### 5. Tests

`tests/test_setup_tmux_default_session.sh`:

- Put a fake `tmux` first on `PATH` (answers `list-sessions` from a variable, else exits 1),
  so the file never reads the developer's live server.
- The scaffold becomes a git repo. The existing "writes the default" cases get a real
  suggestion instead of `aitasks`.
- Suggestion cases, non-interactive: `origin` name; no remote → `project.name`; neither →
  directory name; `node.js` → `node_js`; subdirectory install ignores `origin`; an `origin`
  with only a `fetch` line, or a blank URL, uses `project.name`, never `origin`; a
  `project: # comment` header still gives `project.name`; nothing usable in any source →
  `aitasks`; `_ait_control` in the only usable source → `aitasks`.
- Prompt cases, `_setup_stdin_is_tty` stubbed: Enter takes the suggestion; the three lines
  come before the prompt; a typed name is kept; `a.b` and `_ait_control` fall back to the
  suggestion; an unwritable typed name (`a'b"c`) does too.
- Write failure, with `mv` stubbed. First write fails, second works: the suggestion is
  written, setup says it fell back, and every other key in the config survives. Both fail:
  setup reports the failure, prints no success line, and the config is byte-identical.
- Scratch failure, with `mktemp` and `mkdir` stubbed inside the test's own `bash -c`:

  ```bash
  mkdir() {
      local p="${!#}"
      printf '%s\n' "$p" >> "$REC"
      # Outside the fixture: stop the whole subprocess. The old writer goes on after a
      # failed mkdir and opens /aitasks/metadata/project_config.yaml for writing.
      [[ "$p" == "$FIXTURE"/* ]] || exit 97
      return 1
  }
  ```

  `mktemp` fails: the record file is empty (no path outside the fixture is attempted) and
  the subprocess does not exit 97. `mkdir` fails: the allocated directory is removed. In
  both, the config is byte-identical and setup reports the failure. `TMPDIR` points into
  the fixture, so an allocated directory is always inside it.
- A sentinel token never appears in the output or the config, at the prompt and without
  one, for `git@host:org/repo.git?token=…`, `…#…`, `…?next=https://x/…`,
  `https://user:…@host/o/repo`, and with no repo path: `https://user:…@host`,
  `user:…@host`, and the same two with a `/` inside the token.
- `feat@2026.git` gives `feat_2026` for the absolute path, `file://…/feat%402026.git`,
  `git@host:org/…`, and `https://host/org/…`.
- Notice: shown when `aitasks` is stamped with this project; not shown for another
  project's stamp, no stamp, no server, or when the name written is `aitasks`.

New `tests/test_project_name_lib.sh`: the URL table (the task's 13 forms plus the edge
cases above), the cleaning rules, `repo_name_for_root` with no URL and with an `insteadOf`
alias, and `read_project_field` for plain, quoted, commented, null, CRLF and absent values
and for a commented header.

`tests/test_projects_cmd.sh`: `add` on a project with a commented `name:` registers the
bare name.

## Not covered

- Two clones of one repo, or two repos with the same name, still get the same suggestion.
  The explanation tells the user to pick another name.
- `codecommit::region://repo` remotes have no path, so they use the next source. A local
  path that holds `?` or `#` is cut there, so its suggestion can be too short. An `@` name
  directly under the host (`git@host:feat@2026.git`) is ambiguous and also uses the next
  source.
- The reader handles the documented block form of `project:`, not a flow mapping.
- `_set_git_tui_config` also empties the config when its copy fails. It is a separate
  defect in a neighbouring step: offered as a follow-up task at Step 8b.
- As in the task: the `aitasks` fallback in the readers, validation in `ait settings`
  (t1834), and an unattended setup (t2326).

## Files to change

- `.aitask-scripts/lib/project_name.sh` (new)
- `.aitask-scripts/aitask_projects.sh`
- `.aitask-scripts/aitask_setup.sh`
- `.aitask-scripts/settings/settings_app.py`
- `.aitask-scripts/monitor/minimonitor_app.py`
- `seed/project_config.yaml`
- `website/content/docs/commands/setup-install.md`
- `website/content/docs/installation/terminal-setup.md`
- `website/content/docs/tuis/monitor/how-to.md`
- `tests/test_setup_tmux_default_session.sh`
- `tests/test_project_name_lib.sh` (new)
- `tests/test_projects_cmd.sh`
- `tests/test_minimonitor_own_header_session.py`

## Verification

Run independent parts at the same time:

- The three shell tests above, plus the other users of the changed code:
  `test_aitask_projects_{update,prune,doctor,remove}.sh`,
  `test_projects_{unreadable_registry,lock_released_on_die}.sh`,
  `test_registry_{reader_parity,concurrency}.sh`, `test_ide_session_override.sh`,
  `test_session_claim.sh`, `test_setup_git_tui.sh`, `test_data_branch_setup.sh`,
  `test_setup_help_flag.sh`, `test_setup_hooks_only.sh`, `test_no_raw_tmux.sh`.
- Python: `test_metadata_writer_inventory.py`, `test_minimonitor_own_header_session.py`,
  `test_tmux_default_session_resolvers.py`, `test_shell_startup_closure.py`.
- Pre-change control: run the new setup test against a scratch copy of `HEAD`'s scripts.
  The suggestion, prompt, notice, write-failure and scratch-failure cases must fail; the
  existing probe and writer cases must pass. The control never writes outside its fixture:
  in the `mktemp` case the stub ends the old writer (exit 97) before it opens any file.
- `shellcheck` on the three shell files, compared with `HEAD`.
- `python3 check_links.py --build` in `website/`.
- By hand, in a scratch project on a private tmux socket: run the step on a real terminal,
  press Enter, and check that the written name works with `has-session -t "=<name>"`.

Then Step 8 (review) and Step 9 (Post-Implementation) of the task workflow: commit,
gates, archival and push of the task data.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.

## Post-Review Changes

### Change Request 1 (2026-12-29 12:10)
- **Requested by user:** four concerns to verify and, if valid, address.
- **Changes made:** all four were reproduced and fixed.
  1. The Tmux tab in `ait settings` renders only each key's `summary`, so the new `detail` text was never visible. The explanation is now in the `summary`, kept to one line because the labels do not wrap and are cut at 80 columns. The section hint names the session too. A test checks the mounted labels at 80 columns.
  2. The new reading of comments, null and quotes applied to every `project:` field. It cut a quoted `git_remote` with an apostrophe short and turned the invalid group `"bad" group"` into the valid `bad`. It now applies to `name` only; the other fields are read as before. Finding the block (commented header, CRLF) stays shared: there the shell now agrees with Python discovery.
  3. A blank CRLF line ended the `project:` block. The CR is removed before a line is classified.
  4. New cases where a typed name and then the fallback both fail to save: two attempts, the failure reported, no success line, config byte-identical.
- **Files affected:** `.aitask-scripts/lib/project_name.sh`, `.aitask-scripts/settings/settings_app.py`, `tests/test_project_name_lib.sh`, `tests/test_projects_cmd.sh`, `tests/test_setup_tmux_default_session.sh`, `tests/test_settings_project_config_value_types.py`
- **Concern resolutions:** no item touched a documentation page. The pages' claims were checked again after the code change.

### Change Request 2 (2026-12-29 12:30)
- **Requested by user:** two concerns to verify and, if valid, address.
- **Changes made:** both were reproduced and fixed.
  1. `name: 'alpha''ops'` was read as `alpha`, so `ait projects add` silently moved the registry entry of the real `alpha` to the second project. The new reading now applies only to a plain value or to one complete quoted text without escapes, followed by at most a comment. Every other form is read as before. A test with two projects checks that the first entry survives. A one-off comparison with PyYAML over 63,835 values found no value where the reader differs from the old one and is not what YAML says (the looser rule had 7,026).
  2. The registry fixture for a `git_remote` with an apostrophe was not valid YAML. It is double-quoted now. The single-quoted spelling stays in `test_project_name_lib.sh`, labelled as malformed input that keeps its old reading.
- **Files affected:** `.aitask-scripts/lib/project_name.sh`, `tests/test_project_name_lib.sh`, `tests/test_projects_cmd.sh`
- **Concern resolutions:** no item touched a documentation page. The pages' claims were checked again after the code change.

## Final Implementation Notes
- **Actual work done:** as planned. New `lib/project_name.sh` holds the two readers moved from `aitask_projects.sh`, the repository name from a remote URL, the reduction to a usable tmux name, and the ordered candidates. `ait setup` explains the question, suggests the first usable candidate everywhere it needs a default, writes the config through `lib/atomic_write.sh`, checks its scratch directory, and mentions this project's own running `aitasks` session. Seed comment, settings help, three docs pages and the tests are updated.
- **Deviations from plan:** (1) comment, null and quote handling applies to `project.name` only, and only to a plain value or one complete quoted text; the plan had it for every field (see the two change requests). (2) The settings explanation is in the rendered `summary`, not in `detail`. (3) `terminal-setup.md`: the `systemd-run` example and its attach hint also used the session name `aitasks`, which `ait ide` no longer opens in a project set up with its own name, so they use `my-project` now.
- **Files added during implementation:** `tests/test_settings_project_config_value_types.py`
- **Issues encountered:** labels in the settings TUI do not wrap, so help text wider than the terminal is cut off; the new line is 66 characters to fit 80 columns. `tests/test_setup_tmux_default_session.sh` grew from about 7 s to 48 s or more on a loaded machine, because every case runs the real setup step (about eight isolated `bash -c` library loads each).
- **Key decisions:** the block header and CRLF fixes stay shared by all `project:` fields, because there the shell now agrees with Python discovery (`agent_launch_utils._resolve_config_project_group`). A value reading that differs from the old one is accepted only where YAML gives the same text.
- **Verification:** the new setup test against `HEAD`'s scripts fails in 86 of 189 checks, and its existing cases for configured and unreadable values and for the writer pass. A manual run on a private tmux server with a `node.js` remote suggested and wrote `node_js`, and `has-session -t "=node_js"` found it. The link check passes.
- **Documentation review:** `commands/setup-install.md`: level=findings:1, prose=findings:1, reader=not-run(not-beginner), claims=ok; both findings (status line names in the upgrade and per-user-root sections; em dashes) are in text this task did not change, left as is. `installation/terminal-setup.md`: level=ok, prose=findings:1 (older run-ups and em dashes, not changed by this task, left as is), reader=not-run(not-beginner), claims=ok. `tuis/monitor/how-to.md`: level=ok, prose=ok, reader=not-run(not-beginner), claims=ok.
- **Upstream defects identified:**
  - `.aitask-scripts/aitask_setup.sh:7220 — _set_git_tui_config copies its result over project_config.yaml with cat, so a failed copy leaves the shared config empty or cut short`
  - `.aitask-scripts/settings/settings_app.py:2081 — help lines in the settings TUI do not wrap: text wider than the terminal is cut off, for example the Tmux tab's hint at 80 columns`
