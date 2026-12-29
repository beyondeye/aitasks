---
priority: low
priority_changed_at: 1798551900704-4d5e7ba4
priority_reasons: [edge_case, correctness_risk]
priority_explanation: "Setup skips this step once a git program is set, as in all 9 registered projects (2026-12-29). A new project loses its settings only if the write fails at that moment; seen only in a simulated failure. A committed file can be restored from git."
priority_verified_at: 2026-12-29 15:45
effort: low
depends: []
issue_type: bug
status: Ready
labels: [ait_setup, tmux]
gates: [risk_evaluated]
anchor: 2672
followup_kind: upstream_defect
created_at: 2026-12-29 12:56
updated_at: 2026-12-29 15:45
---

## Origin

Spawned from t2672 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_setup.sh:7220 — _set_git_tui_config copies its result over project_config.yaml with cat, so a failed copy leaves the shared config empty or cut short`

`aitasks/metadata/project_config.yaml` holds the settings of the whole project, and it is the file `ait setup` commits. `_set_git_tui_config` renders into a `mktemp` file and then runs `cat "$tmpf" > "$config_file"`. The redirection empties the real file before `cat` writes anything, so a full disk, a quota or an interrupted run loses every setting.

Reproduced on 2026-12-29 with `cat` replaced by a function that fails, for a config with a `git_tui:` line and one without: the function returned 1 and the config was 0 bytes. Read from the code, not run: the caller does not check the status, so with `set -e` setup stops there.

## Second problem in the same function

When the config has a `tmux:` block but no `git_tui:` line, the function appends a second `tmux:` block. YAML readers keep the last one. Reproduced: a config with `tmux:` / `default_session: my-app` came out with two `tmux:` blocks, and PyYAML read `{'tmux': {'git_tui': 'lazygit'}}`, so the session name was lost. A config made from the current seed has both keys, so this needs an older or hand-edited config.

Two smaller things to look at in the same place: the `git_tui:` match accepts that key at any indentation and in any block, and `mktemp` is not checked.

## Diagnostic context

t2672 found and fixed the same failed-copy defect in the neighbouring step, `_set_tmux_default_session_config`. That function now checks its scratch directory, writes through `ait_atomic_render` (`lib/atomic_write.sh`), keeps the status across its cleanup, and leaves the file byte-identical on failure. `record_codex_questions_decision` writes the same file the same way.

## Suggested fix

Write through `ait_atomic_render`, and set `git_tui` inside the existing `tmux:` block. `_tmux_bootstrap_render_default_session` in `lib/tmux_bootstrap.sh` already does that for `default_session` (nested keys, CRLF, a block without the key); see whether it can take the key as a parameter. The caller should report a failed write and go on. Tests: `tests/test_setup_git_tui.sh`; the `mv` / `cat` / `mktemp` stubs in `tests/test_setup_tmux_default_session.sh` can be copied.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2672** id=2026-12-29T13:47:58Z.c62f83d214499cd2734cb7ab from=t2672 at=2026-12-29T13:47:58Z base=75d702f30d29e72585e47e79db17cd00a66192fa base_branch=main dirty=yes host=omg16
>
> | Facts found on 2026-12-29 while the priority of this task was assessed. Offered as context; check them against the tree.
> | 
> | - `setup_git_tui` returns early when `git_tui:` already has a value, so `_set_git_tui_config` runs only while that value is empty. As of this moment all 9 projects registered on this machine have `git_tui: lazygit`, so in practice the step is reached by new projects.
> | - The same 9 configs each have exactly one `tmux:` block, so none of them shows the second problem (the duplicate block).
> | - In all 9 projects `aitasks/metadata/project_config.yaml` is tracked in git, so a committed version can be restored after a failed write. Values that were not committed yet would be lost.
> | - The failed write has only been seen with a simulated failure. No real case is known.
