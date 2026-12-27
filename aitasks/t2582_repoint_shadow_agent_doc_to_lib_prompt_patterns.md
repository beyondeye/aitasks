---
priority: low
effort: low
depends: [2524_1]
issue_type: bug
status: Ready
labels: [monitor]
gates: [risk_evaluated]
anchor: 2528
followup_kind: carry_over
created_at: 2026-12-21 09:34
updated_at: 2026-12-21 09:34
---

## Origin

Carry-over from t2577 (which fixed the lib→TUI layering leftovers after t2572).
t2577 repointed every stale mention of the alias shims
`monitor/prompt_patterns.py` / `monitor/ansi_utils.py` except those in
`aidocs/framework/shadow_agent.md`. That file held another session's
uncommitted work (t2524_1's plain-words store paragraph near line 152) when
t2577 committed, and a path-scoped commit of it would have published that work
under t2577's message. This task depends on t2524_1, so it becomes pickable once
that work has landed and the file can be committed by path.

## What to change

The prompt-pattern registry now lives in `.aitask-scripts/lib/agent_prompt_patterns.py`
(`monitor/prompt_patterns.py` is a `sys.modules` alias of it). Repoint these
current-state mentions in `aidocs/framework/shadow_agent.md`. Line numbers are as
of HEAD 60bc86a87 plus t2524_1's 4-line insertion, so re-locate each one by
its text:

| line | text | becomes |
|---|---|---|
| 298 | `` `monitor/prompt_patterns.py`: `LIVE` `` | `` `lib/agent_prompt_patterns.py` `` |
| 1698 | `**not** in `prompt_patterns.py`` | `agent_prompt_patterns.py` |
| 1699 | `the split is deliberate: `prompt_patterns.py`` | `agent_prompt_patterns.py` |
| 1705 | `the `prompt_patterns.py` practice (t1474)` | `agent_prompt_patterns.py` |
| 1970 | `every kind `prompt_patterns.scope_patterns` can report` | `agent_prompt_patterns.scope_patterns` |
| 1991 | `left `prompt_patterns.claude_proceed`` | `agent_prompt_patterns.claude_proceed` |
| 1998 | `built from one literal in `prompt_patterns.py`` | `agent_prompt_patterns.py` |
| 2019 | `the pattern in `monitor/prompt_patterns.py` had` | `lib/agent_prompt_patterns.py` |
| 2030 | `` `prompt_patterns.py` records its one known false positive `` | `agent_prompt_patterns.py` |
| 2071 | `the fix belongs in `prompt_patterns.py`, not here` | `agent_prompt_patterns.py` |

Check any `prompt_patterns.<attr>` reference against the real module before
renaming it: `claude_proceed` may be a pattern *name* rather than a module
attribute, and in that case keep it in the form the surrounding prose uses for
pattern names.

## Before editing

`git diff --quiet HEAD -- aidocs/framework/shadow_agent.md` must succeed: the
file must hold no other session's uncommitted changes. If it is dirty, do not
edit it. Stop and report.

## Verification

Run the widened sweep, which matches basenames and module references and not just
`monitor/` paths:

    git grep -nE '(^|[^_a-z])(prompt_patterns|ansi_utils)(\.py|\.[a-zA-Z_]+)' -- . ':!aitasks' ':!aiplans' | grep -v agent_prompt_patterns

Only these expected hits may remain:
- the shim docstrings in `lib/ansi_strip.py` and `lib/agent_prompt_patterns.py`;
- the shim/alias tests (`tests/test_ansi_utils.py`,
  `tests/test_monitor_lib_alias_shims.py`, `tests/test_no_lib_to_tui_import.sh`
  header, `tests/test_workflow_phase_standalone.sh`);
- references that name the alias as their module imports it:
  `monitor/monitor_core.py:378`, `tests/test_prompt_detection.py:442`;
- the historical `monitor/tmux_monitor.py:42`.

No hit in `shadow_agent.md` may remain.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2525_5** id=2026-12-27T07:04:13Z.e57b252dd4263ea244049fb4 from=t2525_5 from_verified=yes at=2026-12-27T07:04:13Z base=648c0b2556c80b89d84762289ecf1534cac23811 base_branch=main dirty=yes host=omg16
>
> | The task this one waits for, t2524_1, is finished and archived, so this can start.
> | 
> | All ten mentions are still in `aidocs/framework/shadow_agent.md`, but the lines have moved. As of commit 064c2691b they are at 302, 1762, 1763, 1769, 2034, 2055, 2062, 2083, 2094 and 2135. The file held no uncommitted edits when I looked on 2026-12-27; the check under "Before editing" is still needed.
> | 
> | `claude_proceed` (now line 2055) is the name of a pattern, not an attribute of the module.
