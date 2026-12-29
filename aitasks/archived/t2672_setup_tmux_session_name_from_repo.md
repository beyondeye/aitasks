---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: enhancement
status: Done
labels: [ait_setup, tmux]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_6
created_at: 2026-12-29 09:01
updated_at: 2026-12-29 12:57
completed_at: 2026-12-29 12:57
archival_id: arc_13224fb7c8d1b16a
---

`ait setup` should explain its tmux session name question, and suggest the project's remote repo name instead of the fixed word `aitasks`.

## Problem

`setup_tmux_default_session` (`.aitask-scripts/aitask_setup.sh:7411`) prints "Configuring default tmux session name..." and then only:

```
  tmux session name [aitasks]:
```

- Nothing says what the name is for, or that it should be different for each project.
- The suggested default is hard-coded (`default_name="aitasks"`, line 7438). It is the framework's name, not the project's. It is also what a non-interactive run writes, and what an invalid typed name falls back to.
- Two projects that both accept the default collide. While the first project's session is running, `ait ide` in the second one refuses to start: "tmux session 'aitasks' belongs to project ...; not touching it. Start this project in its own session: ait ide --session NAME".
- `aitasks` also carries no information about the project. Minimonitor special-cases it as ambiguous (`_session_is_ambiguous`, `.aitask-scripts/monitor/minimonitor_app.py:571`).

## Wanted behaviour

1. **Explain the question** in 2-3 short lines before asking:
   - it names the tmux session where `ait ide` opens this project's windows;
   - every project needs its own name, so the repo name is a good choice;
   - it can be changed later in `ait settings` (Tmux tab) or in `aitasks/metadata/project_config.yaml`.
2. **Suggest the remote repo name**, in this order:
   1. the repo name from the `origin` remote URL, for any git host, not only GitHub. It is read from the local git config, so no network and no `gh`/`glab`;
   2. `project.name` from `project_config.yaml`, if set;
   3. the project directory's name.
3. **Make the suggestion usable by tmux.** Replace unusable characters, for example `node.js` -> `node_js`. If nothing usable is left, or the result is the reserved `_ait_control`, use `aitasks` as the last resort.
4. **Use the same suggestion everywhere setup needs a default**: when the user presses Enter, in a non-interactive run, and after an invalid typed name or a failed write.
5. A project that already has a readable `tmux.default_session` keeps it, with no question, as today. An unreadable value is still left untouched.

## Notes from exploration

- **URL parsing.** Taking the last path segment (after dropping a query/fragment, trailing slashes and `.git`, and splitting on `:` for the `git@host:repo.git` form) gave the right name for 13 forms: GitHub https and scp-like, `ssh://` with a port, GitLab subgroups, a URL with credentials, Azure `_git`, `file://`, and absolute and relative local paths. Never print the URL itself: it can hold a token.
- **Unusable names, measured on tmux 3.8a.** `example.com` and `#{x}` were created, but `has-session -t "=<name>"` could not find them afterwards. `_tmux_bootstrap_session_name_ok` rejects `.`, `:` and the reserved name, but accepts `#{x}`. So clean the *suggestion* down to a conservative set (letters, digits, `-`, `_`; no leading `-`), and do not rely on that check alone. A name the user types keeps today's rule.
- **Ordering.** The step runs before `setup_python_venv`, so the derivation has to be plain bash, without PyYAML.
- **Reuse.** `project_name_for_root` and `read_project_field` in `.aitask-scripts/aitask_projects.sh` (lines 145 and 196) already implement "project.name, else directory name". That script cannot be sourced because it ends in `main "$@"`. Move the two functions to a shared lib rather than copying them. `aitask_setup.sh` calls libs through an isolated `bash -c` (`_setup_tmux_bootstrap_call`) so that its own `info`/`warn` are not redefined.
- **Remote and directory names can differ.** One registered project has the directory `thinking_app` and the remote repo `thinking_frontend`. The remote name wins. It is also the same for every teammate, which matters because `project_config.yaml` is committed and shared.
- **Re-running setup with an unset name.** Such a project runs under the `aitasks` fallback today. Once setup writes the repo name, the next `ait ide` opens a new session, and a running `aitasks` session is left as it is. Decide in planning whether setup should say so.

## Also update

- `seed/project_config.yaml`: the `default_session` comment says 'with "aitasks" as default' and shows `aitasks` as the example.
- `.aitask-scripts/settings/settings_app.py` (`TMUX_CONFIG_SCHEMA["default_session"]`): the help text says it is used "from agent launch dialog", and does not mention `ait ide` or one name per project.
- `website/content/docs/commands/setup-install.md`: the list of setup steps does not mention this question.
- `website/content/docs/installation/terminal-setup.md`: "To work on two projects in parallel" is written around the shared default name; with this change a plain `ait ide` in each project normally works.
- `tests/test_setup_tmux_default_session.sh`: it pins `aitasks` as the written default. Add cases for the remote name, no remote, `project.name`, a dotted repo name, a name with nothing usable left, and an invalid typed name.

## Out of scope

- The `aitasks` name the tools use when nothing is configured (`DEFAULT_TMUX_SESSION` in `agent_launch_utils.py`, `_tmux_bootstrap_resolve_session`, `applink/server.py`). Changing it would move the running sessions of unconfigured projects.
- Validating the name in `ait settings`: t1834.
- A fully unattended setup: t2326. It will need to classify this step.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-29T08:51:02Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-29T09:01:03Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-29T10:53:39Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-29T10:56:57Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:0da310b3e11234d9

> **✅ gate:risk_evaluated** run=2026-12-29T10:56:57Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2672/risk_evaluated_2026-12-29T10:56:57Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-29T10:57:42Z status=pass attempt=1 type=human
>
> Note: archival:arc_13224fb7c8d1b16a
