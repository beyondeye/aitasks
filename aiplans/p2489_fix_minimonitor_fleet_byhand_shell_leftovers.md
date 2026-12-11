---
Task: t2489_fix_minimonitor_fleet_byhand_shell_leftovers.md
Base branch: main
Output branch: main
---

# t2489 (+ merged t2490): one agent-pane rule; fleet despawn/respawn never leaves dead-looking shells or companions without an agent

## Context

`ait minimonitor --despawn-all` (t2460) only SIGTERMs a minimonitor started by
hand in a shell (`BY_HAND`), and keeps the pane. The result is an idle `-bash`
that still shows the last minimonitor frame, so it looks like a frozen
minimonitor. `--respawn-all` then treats that shell as "the agent", because
`classify()` ends with `return AGENT` for any other pane. It adds a companion
next to it, sometimes in the middle of the row, and gives a companion to a
window with no agent at all.

**t2490 (to be merged into this task)** is the same root cause, seen from the
other side. In `aitasks:agent-pick-2403` the agent exited on 2026-12-03. A
floating bare shell `%244`, created by a stray `prefix *` / `prefix Tab`, kept
the window alive. Then `--respawn-all` gave that shell a companion (`%955`) and
armed the agent-pane hook on it.

Checked on the live server (read-only):
- The leftovers `%814 %815 %836 %820 %244` and `thinkingapp %800` are `-bash`
  with no children and an empty start command.
- The hand-started `thinkingapp %1018` is a `-bash` whose only child is the
  minimonitor python. That python is the marker pid, because the `ait` →
  script → python chain uses `exec` at every step.
- Live agents carry `@aitask_agent_session` / `@aitask_record`, but these
  stamps are **not** evidence. Pane options survive `respawn-pane`; a stamped
  pane respawned as `bash --rcfile /dev/null -i` keeps its stamp (verified by
  the reviewer on tmux 3.8). The session store's `pane_pid` cannot bind a stamp
  to the live process either: `%171`'s record says `frozen` with pane_pid
  2365037 while the live pane pid is 239549, and `%530`'s record `7e77cc75` is
  not in the store. Frozen stand-ins carry `@aitask_frozen`.

## User decisions (2026-12-11)

- **Close by default.** When the minimonitor was the shell's only job and ran
  in the foreground, close the shell pane once the same shell is idle and
  another live pane is still present. If any check fails, keep the shell and
  report it. Shells that are already idle are reported only.
- **Accepted residuals, documented.** Text typed at the prompt between the
  monitor exiting and the close may be lost. A background job submitted in the
  scheduling-dependent interval between the final process-table read and the
  guarded `kill-pane` is not seen, and gets SIGHUP with the shell. No mechanism
  bounds that interval. The two operations are kept adjacent: no other read,
  sleep or hook between them. Everything else (the same shell, the last pane,
  the live sibling set) is enforced at dispatch.
- **Fold t2490, scoped.** One shared agent-pane rule in a lib module. The fleet
  uses it, and the fleet's spawn re-checks it under the spawn lock. Floating
  panes are never chosen as the agent. The launch path's companion spawn
  behaviour is unchanged. Send t2487 a note to reuse the rule for the monitor
  listing and an "agent gone" signal. Retention is unchanged
  (`helper_panes` / cleanup parity are not touched).

## Review concerns addressed (verified against the code)

- **R1** background monitor → foreground plus sole-job pre-check. Last pane →
  enforced in the guarded dispatch. Background or suspended agent → only
  foreground children count. Refused fill-in → occupancy pre-read plus a
  reported refusal reason.
- **R2** the close is ONE guarded `if-shell -F` with an exact live-sibling
  list. Stale-marked live shells count as candidates. An orphan companion is
  not restarted (`no_agent`). Stop results are told apart
  (`kill_failed` / `stop_unconfirmed` / confirmed).
- **R3**
  1. **New job before close.** Shell jobs are re-read **immediately before**
     the dispatch, after the pre-dispatch seam. A live case starts a job in
     the seam and must be refused. The residual gap is documented (above).
  2. **Agent exits mid-fleet.** Agent evidence is refreshed right before each
     action. Before a restart, the window is re-listed and its agents
     re-evaluated. Before a spawn, the rule is re-checked **under the spawn
     lock** inside `_companion_check_and_split`, through a caller-supplied
     check. A refusal → `SKIPPED:…|agent_gone`. Unit and live cases cover an
     agent run from a shell that exits after selection.
  3. **Dry-run last pane.** The dry-run projects the run's own removals:
     companions, plus hand-started panes projected to close earlier in listing
     order. A pane left as the last live pane → `shell_kept:last_pane`. Both
     modes are tested on the companion plus hand-started fixture.
- **R4**
  1. **Stale agent stamp.** Stamps are dropped as evidence entirely, because
     nothing binds them to the current process. The rule uses process evidence
     and `@aitask_frozen` only. The shell test is argv0 basename only (the
     `_codex_child_of_shell` convention), with no option-operand parsing. So
     `bash --rcfile /dev/null -i` and `bash /path/ait …` are both shell hosts,
     and only their foreground children can make them an agent. Tests cover a
     retained stamp on `bash --rcfile /dev/null -i`, which is not an agent,
     next to a legitimate stamped wrapper: `env … claude` exec'd, and a node
     wrapper whose child is codex. Both are still agents, through the process
     rungs.
  2. **Pre-fix control.** It is not committed. It runs once during
     implementation against the pinned pre-change commit `674723d9b`, and its
     output is recorded in the plan notes. The durable live test keeps only
     post-fix assertions.
  3. **Timing wording.** The residual is described as a scheduling-dependent
     interval, and the operations stay adjacent (see User decisions).
- **R5: a job group shared with the shell.** With no job control (`set +m`,
  or a script), a child stays in the shell's own pgrp, which equals tpgid
  while the shell sits at its prompt. So "pgrp == tpgid" is not foreground
  evidence. Only a child with its own group (== tpgid ≠ shell pgrp) counts as
  foreground. A shared-group child is ambiguous:
  - the close path keeps and reports the shell (`shell_kept:ambiguous_job`);
  - the respawn rule returns `unknown` unless rung 1 (tmux's foreground
    command) independently names an agent.

  Covered for close and for respawn in unit and live tests (D9, R13, R14).
- **R6: floating pane order.** The guard's expected sibling string is
  captured with the guard's own `P:` expansion (one shared constant), then
  validated: it parses, it contains the target, and it contains another pane.
  It is never rebuilt from `list-panes`. A unit test pins that the read and
  the guard use the same constant, and live D10 covers a mixed tiled/floating
  window. The
  live dry-run check confirms that `thinkingapp:agent-explore-1` `%936`
  (`ait codeagent invoke explore`, a script host) still resolves through
  rung 1.

## Implementation steps

0. **Fold first** (the first write after approval):
   ```bash
   ./.aitask-scripts/aitask_fold_content.sh aitasks/t2489_fix_minimonitor_fleet_byhand_shell_leftovers.md aitasks/t2490_fleet_treats_bare_shell_as_agent_in_agent_window.md \
     | ./.aitask-scripts/aitask_update.sh --batch 2489 --desc-file -
   ./.aitask-scripts/aitask_fold_mark.sh --commit-mode fresh 2489 2490
   ```
   Then **measure** on tmux 3.8 and on 3.3a (the Debian bookworm `.deb`
   extracted into the scratchpad, private servers only), and record a
   version/behaviour table here. Check:
   - inside `if-shell -F -t <pane>`, `#{P:#{?pane_dead,,#{pane_id}/}}` lists
     that pane's window only, in index order, without dead panes;
   - the `#{==:…}` exact match fires, and fails after a sibling is killed;
   - nested `#{&&:}` (as built by `helper_panes.all_of`) works;
   - `#{pane_floating_flag}` reads `1`/`0` on 3.8 and empty on 3.3a, so the
     exact-match `1` is safe there.

   Every guard is an exact match, so an unknown modifier fails closed. There
   is no non-atomic fallback.

1. **`.aitask-scripts/lib/agent_sessions.py`**: add public, fail-closed process
   evidence. It reuses `_direct_children`, `_proc_job` and
   `_codex_cmdline_argv` (generic argv: `/proc`, or KERN_PROCARGS2):
   - `shell_process(pid, *, proc_root) -> bool | None`. True when the argv0
     basename (`-` stripped) is in `_PANE_SHELLS`, the same test
     `_codex_child_of_shell` uses. Further arguments are not parsed. None means
     the argv could not be read.
   - `ShellJobs(pgrp, tty, tpgid, children=((pid, pgrp, tty), …))` with:
     - `foreground_is_shell()`: shell pgrp == tpgid;
     - `foreground_children()`: same tty, pgrp == tpgid **and pgrp ≠ the
       shell's pgrp**, so the child is a job the shell put in its own group;
     - `shared_group_children()`: children in the shell's own pgrp. With no
       job control (`set +m`, or a script) a background job looks exactly like
       a foreground one there, so such a child is **ambiguous**. This follows
       `_codex_child_of_shell`'s existing rule.
   - `shell_jobs(pid, *, proc_root) -> ShellJobs | None`. None unless the pid
     is a shell process AND its stat (tpgid > 0), its children list and
     every child's stat were all read. A script interpreter without job
     control keeps its children in its own pgrp, so those children are
     ambiguous. A script-run agent is still found through rung 1 of the rule:
     tmux's foreground command, which is independent evidence.

2. **New `.aitask-scripts/lib/agent_pane_rule.py`**, the one rule for t2489,
   t2490 and t2487 to reuse:
   - `PaneFacts(pane_id, pane_pid, current_command, frozen, dead, floating)`,
     plus `PANE_FACTS_FORMAT` and `read_pane_facts(run, pane_id)` (one
     `display-message -p -t`). No stamp fields, by design (R4.1).
   - `agent_verdict(facts) -> "agent" | "not_agent" | "unknown"`:
     1. dead → not_agent.
     2. frozen → agent.
     3. floating (`== "1"`) → not_agent. It is never chosen as the agent.
     4. `agent_key_from_command(current_command)` (tmux's foreground pgrp) →
        agent.
     5. `shell_process(pid)`:
        - None → unknown;
        - False (the pane process is the agent itself, or its wrapper) →
          agent if `agent_key_from_pane(...)` gives a key (own comm, then one
          wrapper level), else unknown;
        - True → `shell_jobs`: None → unknown; exactly one distinct key among
          the own-group foreground children
          (`agent_key_from_pane("", child, "")`) → agent;
          `foreground_is_shell()` with **no** shared-group children →
          not_agent; anything else, including shared-group children only,
          → unknown. A background agent in the shell's group is therefore
          never an agent unless rung 1 independently names one.

     Pane stamps (`@aitask_agent_session`, `@aitask_record`) are never read.
     They survive `respawn-pane`, and nothing binds them to the live process.
   - `is_idle_shell(facts)`: not dead, not frozen, `shell_jobs` shows no
     children and the shell in the foreground.
   - Probes are module-level so tests can patch them. Module docstring:
     consumers (fleet, the t2487 monitor listing). Retention is NOT governed
     by this rule.

3. **`.aitask-scripts/lib/agent_launch_utils.py`**:
   - `COMPANION_PANE_LIMIT = 3`, replacing the literal.
   - `companion_window_occupancy(pane) -> (present, real_panes) | None`
     (`companion_present` is rewritten on top of it).
   - `_companion_check_and_split` and `maybe_spawn_minimonitor` gain
     `agent_check: Callable[[str], bool] | None = None` and
     `outcome: dict | None = None`. When `agent_check` is given, it runs on
     `agent_pane` under the lock, after the scan and before the split. False →
     refusal. `outcome["reason"]` records which gate refused: `present`,
     `crowded`, `not_in_window`, `unreadable`, `agent_gone`, `auto_spawn_off`,
     `prefix`, `lock`, `split_failed`. Both default to None, so every existing
     caller behaves exactly as before.

4. **`.aitask-scripts/lib/minimonitor_fleet.py`**:
   - `_FIELDS`: add `#{pane_pid}`, `#{pane_current_command}` and
     `#{pane_floating_flag}` before `#{pane_start_command}`, which stays last. `Pane` gains these
     fields plus `helper`, and `.facts()` → `PaneFacts`. `classify()` and
     `parse_panes()` stay pure.
   - Candidates per window: live, not helper, kind in (AGENT, IGNORED). A live
     IGNORED pane is a stale marker; the marker is never agent evidence.
     `_window_agents(members)` keeps the panes with an `agent` verdict, frozen
     first. `full_height` is set by a sitrep pane, or by any candidate that is
     not the chosen agent and is not an agent. The `IDLE_SHELL` report covers
     idle candidates in agent windows.
   - **respawn_all**:
     - Restart pass: `_before_window_action(window_id)` (seam), then re-list
       the window (`list-panes -t <companion> -F _FORMAT`) and re-evaluate.
       No agent → `SKIPPED:<companion>|<where>|no_agent`, in dry-run and
       `--existing-only` too (the dry-run uses the initial listing).
     - Fill-in:
       - `no_agent` → `SKIPPED:<rep>|<where>|no_agent`;
       - the occupancy pre-read (`unreadable` / `present` / `crowded`) runs in
         both modes;
       - otherwise `WOULD_SPAWN:…[|full_height]`, or the seam and then
         `maybe_spawn_minimonitor(..., agent_check=<re-read PaneFacts →
         verdict == agent>, outcome=d)`. None →
         `SKIPPED:…|<d["reason"] or spawn_refused>`.
     - `IDLE_SHELL:` lines. Summaries append `idle_shells=J`.
   - **despawn_all**:
     1. Kill companions (unchanged).
     2. BY_HAND pre-check: `shell_jobs(pid)` with children == [marker] ==
        foreground_children, so the marker is in its own pgrp, equal to tpgid
        and different from the shell's. Otherwise the reason is:
        - `background`: the marker has its own group, but that group is not
          the foreground;
        - `ambiguous_job`: the marker shares the shell's group (no job
          control), so it cannot be shown to be in the foreground;
        - `other_jobs`;
        - `unreadable`.

        Every one of these keeps and reports the shell.
     3. SIGTERM. An `OSError` → `SKIPPED:…|kill_failed`.
     4. One loop, at most `_STOP_WAIT = 5.0` s in 0.1 s steps. Each pane is
        handled as soon as it is ready:
        - stop confirmed: `_pid_exists(marker)` is False;
        - for pre-checked panes, wait for idle: `read_pane_facts` shows the
          same pid, not dead, current command = the shell, and `is_idle_shell`;
        - the at-close read is ONE
          `display-message -p -t <pane> '<LIVE_LOOP>\t#{pid}'`, where
          `LIVE_LOOP = #{P:#{?pane_dead,,#{pane_id}/}}` is the **same string
          constant** the guard embeds. The expected value therefore comes from
          the expansion the guard compares against, never from `list-panes`.
          On tmux 3.8, `list-panes` orders a mixed tiled/floating window
          differently from the `P:` loop (measured by the reviewer:
          `%0/%2/%1/` vs `%0/%1/%2/`). The captured value must parse as
          `(%N/)+`, contain the target, and contain at least one other pane.
          Unparseable (for example an old tmux's literal) →
          `shell_kept:unreadable`. Only the target → `shell_kept:last_pane`;
        - the seam `_before_close_dispatch(pane)`;
        - **re-read `shell_jobs`**: any child, or the shell not in the
          foreground → `shell_kept:not_idle`. This is the final read. Nothing
          runs between it and the dispatch below (no other read, sleep or hook);
        - ONE `if-shell -F -t <pane>` with `helper_panes.all_of`: unfrozen,
          `pane_pid` and `pane_current_command` unchanged, not dead, the same
          server `#{pid}`, and the exact live list
          `#{==:#{P:#{?pane_dead,,#{pane_id}/}},<list>}` → `kill-pane`;
        - readback (`READBACK_FORMAT` / `readback_state`): `gone` →
          `pane_closed`, otherwise `shell_kept:guard_refused`.
     5. When the wait ends: a stop still unconfirmed →
        `UNVERIFIED:…|stop_unconfirmed` (exit 1, no close); a stop confirmed
        but the shell not idle → `shell_kept:not_idle`.

     Summary: `SUMMARY:despawned=N unverified=U skipped=M panes_closed=K
     shells_kept=L idle_shells=J`. **Dry-run** applies the pre-check and the
     projected removals (companions, and hand-started panes projected to
     close earlier in listing order). It prints `close_pane` or
     `shell_kept:last_pane|background|other_jobs|unreadable`, then the
     `IDLE_SHELL` lines, then `NOTE:` that the close is decided after the stop
     and at dispatch.
   - Docstring and `_USAGE`, including the two accepted residuals.

5. **Unit tests**:
   - `tests/test_agent_pane_rule.py` (new): every verdict branch. Includes:
     - floating → not_agent;
     - non-shell agent pane process, `current_command` momentarily `bash` →
       agent through its own comm (the t2490 case);
     - a stamp retained on `bash --rcfile /dev/null -i` with no children →
       not_agent (R4.1);
     - stamped wrappers: `env … claude` exec'd, and a node wrapper with a codex
       child → agent through the process rungs. Stamps are irrelevant to both
       results;
     - a script interpreter (`bash /path/ait …`) with claude in the
       interpreter's group and rung 1 = `claude` → agent; the same with rung 1
       = `bash` → unknown;
     - no job control: `set +m; codex &` (a child in the shell's group, shell
       at the prompt) → unknown, not an agent;
     - foreground (own group) vs background vs suspended codex;
     - unreadable → unknown.
   - agent_sessions tests: `shell_process` / `shell_jobs` over a fake
     `proc_root`. Covers `-bash`, `bash --rcfile /dev/null -i`, `bash /script`,
     a non-shell, an unreadable child stat, tpgid ≤ 0, an own-group foreground
     child, an own-group background child, a shared-group child (listed by
     `shared_group_children`, never by `foreground_children`), and another tty.
   - agent_launch_utils tests: `agent_check` False under the lock → no split
     and `outcome == agent_gone`. Without `agent_check` the argv and behaviour
     are unchanged. The limit constant still applies. `companion_window_occupancy`
     is pinned.
   - `tests/test_minimonitor_fleet.py`: fixture fields, probe fakes, and a
     `_FakeTmux` that evaluates the guarded `if-shell` against its own table.
     Update the summaries. New cases:
     - **fill-in**:
       - idle shell only → `no_agent`, no spawn (2403);
       - a floating shell only → `no_agent`;
       - a stale-marked shell beside an agent → `full_height`;
       - a stale-marked shell only → `no_agent`;
       - crowded in both modes;
       - unreadable;
       - `agent_gone` reported from the outcome;
       - the agent's verdict flips between selection and spawn → `agent_gone`;
       - a live agent plus a user shell → exactly one spawn, with
         `agent_pane` = the agent (the t2490 guard case);
     - **restart**:
       - idle shell plus companion → `no_agent`, in a full run,
         `--existing-only` and dry-run;
       - the agent exits after selection (re-list flips) → `no_agent` and no
         respawn-pane;
     - **despawn**:
       - `pane_closed` through one if-shell plus the readback;
       - `background`, `ambiguous_job` (marker in the shell's group: no job
         control), `other_jobs`, `unreadable`, in the real run and the
         dry-run;
       - `not_idle` (never idle, pid changed);
       - a job appears in the pre-dispatch re-read → `not_idle`, no if-shell;
       - a sibling removed in the seam → `guard_refused`;
       - `last_pane` (at-close);
       - companion plus hand-started → `last_pane` in **both** the real run
         and the dry-run;
       - two hand-started panes → one closed, one `last_pane`, in both modes;
       - `kill_failed`;
       - `stop_unconfirmed` → exit 1, no close;
       - dry-run touches nothing;
     - `IDLE_SHELL` only inside agent windows.

6. **Live test `tests/test_minimonitor_fleet_live.sh`** (new). It follows
   `test_companion_geometry_live.sh` and uses `tests/lib/tmux_isolation.sh`
   (`AITASKS_TMUX_SOCKET`). Seams: a sleeper companion command, a scratch
   project from `discover_aitasks_sessions`, `_before_close_dispatch` and
   `_before_window_action`. The process trees are real: the fake agent is a
   `codex` symlink to `sleep`, run from real bash panes, and the "monitor" is a
   marked foreground `sleep` child.
   - **D1** sole fg job → `pane_closed`; the agent remains.
   - **D2** background → kept; the sleep is gone.
   - **D3** a second job → `other_jobs`.
   - **D4** companion plus hand-started → `last_pane`, and the dry-run says the
     same.
   - **D5** two hand-started panes → one closed, one `last_pane` (both modes).
   - **D6** the seam kills the sibling → `guard_refused`; the pane survives.
   - **D7** SIGSTOPped monitor → `stop_unconfirmed`, exit 1.
   - **D8** the seam starts `sleep 30 &` in the shell (send-keys, waiting until
     the child exists) → `not_idle`; the pane and the job survive.
   - **R1** [fg fake codex | idle bash] → right edge, full height (read from
     `#{window_layout}`).
   - **R2** stale-marked bash beside an agent → right edge.
   - **R3** crowded → `crowded`, no pane.
   - **R4** background and **R5** suspended (`C-z`) fake codex → `no_agent`.
   - **R6** idle bash only → `no_agent` + `IDLE_SHELL`. **R7** stale-marked
     bash only → `no_agent`.
   - **R8** idle bash plus an existing sleeper companion → `no_agent` in a full
     run and in `--existing-only`; the companion pid is unchanged.
   - **R9** the seam kills the shell-hosted fake codex before spawn →
     `agent_gone`, no pane. **R10** the same before a restart → `no_agent`, the
     companion is not respawned.
   - **R11** (tmux ≥ 3.8 only, probed) a floating bash in an agent-named
     window with no other agent → `no_agent`.
   - **D10** (tmux ≥ 3.8, probed) a mixed tiled/floating window: an agent
     pane, then a floating pane, then a tiled hand-started bash (so
     `list-panes` order differs from the `P:` loop) → `pane_closed`. A variant
     where the seam kills the floating sibling → `guard_refused`.
   - **D9** (no job control, close path): in a bash pane beside an agent, run
     `set +m; sleep 600 &`, and mark that sleep. Bash sits at its prompt, and
     the sleep is its only child, in the shell's group (== tpgid). Expect
     `shell_kept:ambiguous_job` in the dry-run and the real run; the pane
     survives.
   - **R13** (no job control, respawn): an agent-named window whose only
     candidate is a bash with `set +m; codex 600 &` (the fake codex) →
     `no_agent`, no companion. **R14** a script host
     (`bash -c 'codex 600 & wait'`, with the bg agent stand-in in the script's
     group) → `no_agent`.
   - **R12** stale stamp: a pane stamped `@aitask_record` /
     `@aitask_agent_session`, then `respawn-pane -k` into
     `bash --rcfile /dev/null -i` (the stamp is kept, the pid is new), and no
     other agent → `no_agent`, no companion.

   The durable test holds **post-fix assertions only**.

   **One-off pre-fix control (not committed):** run the R4 and R12 scenarios
   once against the pre-change fleet module pinned to commit `674723d9b`
   (`git show 674723d9b:.aitask-scripts/lib/minimonitor_fleet.py` into the
   scratchpad, imported under another module name). Each should spawn a
   companion. Record the output in the plan notes.

7. **Docs**: in `website/content/docs/tuis/minimonitor/reference.md` (the
   options section and the output lines), cover:
   - the close rule, the kept-shell reasons and the documented residuals;
   - `UNVERIFIED` and the exit status;
   - `IDLE_SHELL`;
   - that a verified agent is required (`no_agent`, `agent_gone`), and that
     floating panes are never the agent;
   - `crowded` and `spawn_refused`;
   - right-edge placement.

   Then check `how-to.md` §"How to Restart Every Minimonitor" and run
   `cd website && python3 check_links.py --build`.

8. **Note to t2487** (Step 8e, `/aitask-note 2487 --from 2489`): the shared
   rule now lives in `lib/agent_pane_rule.py` (`agent_verdict`,
   `is_idle_shell`). Reuse it for the monitor listing. The
   "agent gone, shell left" monitor/sitrep signal from t2490 is handed over to
   t2487. Retention is untouched.

### Post-phase (risk mitigations)

1. [live_dry_run_check] On the real `ait` server, run both verbs with
   `--dry-run` (read-only). Confirm:
   - no `no_agent` for any window with a live claude/codex/opencode agent or a
     frozen stand-in;
   - `aitasks:agent-pick-2403`, if it still exists (it was closed by hand),
     gives `no_agent`;
   - the leftovers appear as `IDLE_SHELL`;
   - `thinkingapp %1018` would be `close_pane`.

   Record the output in the plan.
2. [isolated_tmux_close_check] `bash tests/test_minimonitor_fleet_live.sh`:
   record the PASS summary and the one-off pre-fix control's output (pinned to
   `674723d9b`).

## Verification

- The new and changed unit modules above, plus `python3 tests/test_helper_panes.py`.
- `bash tests/test_minimonitor_fleet_live.sh`,
  `bash tests/test_companion_geometry_live.sh` and
  `bash tests/test_cleanup_rule_parity.sh` (retention is unchanged).
- `bash tests/run_all_python_tests.sh` (last line); `bash tests/test_no_raw_tmux.sh`;
  `shellcheck tests/test_minimonitor_fleet_live.sh`.
- Final notes:
  - the side observation (`thinkingapp:agent-pick-630 %1018`) cannot be
    reproduced from the tmux state;
  - Upstream defects: `agent_keys.agent_key_from_pane` rung 3 accepts
    background or suspended shell children for its other consumers.
- Step 9: current-branch mode. Archival also deletes the merged t2490.

## Risk

### Code-health risk: medium
- Despawn closes panes by default. It is bounded by foreground and sole-job evidence before the stop, a confirmed stop and an idle shell after it, a jobs re-read immediately before dispatch, and ONE guarded `if-shell` (same shell, same server, exact live-sibling set). The documented residuals are prompt text, and a background job submitted in the scheduling-dependent interval between the last process read and the kill (the two are kept adjacent). · severity: medium · → mitigation: inline post-phase isolated_tmux_close_check
- Shared surfaces: a new rule module, public process helpers, and two optional kwargs on `maybe_spawn_minimonitor`. Existing callers are unchanged (the defaults are None), the limit keeps one definition, and retention is not touched (the parity test runs). · severity: low · → mitigation: none
- The guard relies on `#{P:}`, `#{&&:}` and `#{pane_floating_flag}`. Step 0 measures them on 3.8 and 3.3a, and the exact matches fail closed. · severity: low · → mitigation: none

### Goal-achievement risk: medium
- The rule can return `unknown` for a real agent: a shell host whose `/proc` cannot be read, or a non-shell agent whose name does not resolve (for example, one invoked by its versioned path). Its companion is then not restarted or added (`no_agent`). Stamps are deliberately not a fallback (R4.1). · severity: medium · → mitigation: inline post-phase live_dry_run_check
- t2490's monitor/sitrep "agent gone" signal is handed to t2487 by note, not done here. · severity: low · → mitigation: none (note in step 8)
- The side observation is not addressed. · severity: low · → mitigation: none (final notes)

Post-inline reassessment: both levels stay `medium`.

### Planned mitigations
- timing: post-phase | name: live_dry_run_check | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement — unresolved real agent reported no_agent | desc: dry-run both verbs on the live server; no false no_agent, leftovers listed as IDLE_SHELL
- timing: post-phase | name: isolated_tmux_close_check | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — wrong-positive kill-pane of a user shell | desc: private-socket run of despawn/respawn against real shell process trees (committed as tests/test_minimonitor_fleet_live.sh)

## Implementation notes (2026-12-11)

### Step 0 measurement (private servers only)

Harness: `measure.sh <tmux>` (scratchpad): panes %0, %1, and %2 left dead by
`remain-on-exit`; guards are dispatched with `if-shell -F -t %1` and read back
through a pane option.

| check | tmux 3.8 | tmux 3.3a (Debian bookworm .deb) |
|---|---|---|
| `#{P:#{?pane_dead,,#{pane_id}/}}` from %1 (dead %2 excluded, own window only) | `%0/%1/` | `%0/%1/` |
| exact `#{&&:…#{==:LOOP,expected}}` guard fires | fired | fired |
| wrong pane_pid half → refused | refused | refused |
| after the sibling %0 is killed → refused | refused | refused |
| unknown modifier `#{Q9:x}` | empty | empty |
| `#{pane_floating_flag}` | `0` | empty (the `== "1"` test stays false) |
| floating pane (`new-pane -d`) | supported; `list-panes` order `%2 %1 %4 %3` vs loop `%1/%3/%4/` | unsupported |

The order difference confirms R6: the expected list must be read with the
guard's own expansion.

### Deviations from the plan

- `full_height` is set by ANY other live occupant of the window (or a sitrep
  pane), not only by "a candidate that is not an agent". A second agent in the
  same row would otherwise also wedge the companion mid-row.
- A hand-started minimonitor that IS its pane's process (no shell around it) is
  only stopped and reported `process_only`; there is no shell to close.
- Dry-run despawn summary: `SUMMARY:would_despawn=N would_close=K shells_kept=L idle_shells=J`.
- `Pane.helper` is derived from the classified kind (frozen first), so a frozen
  stand-in carrying a stale helper target stays a candidate. This came up in a
  unit test.

### One-off pre-fix control (not committed)

The live driver's R4 (a shell-hosted background `codex`) and R12 (stamps kept
across `respawn-pane` into `bash --rcfile /dev/null -i`) were run against the
fleet module pinned at `674723d9b` and against the working tree:

```
--- R4 against old fleet (674723d9b)
SPAWNED:%1|proj:agent-x
CHECK:added=1
--- R4 against new fleet (working tree)
SKIPPED:%0|proj:agent-x|no_agent
CHECK:added=0
--- R12 against old fleet (674723d9b)
CHECK:stamp_kept=1
SPAWNED:%1|proj:agent-x
CHECK:added=1
--- R12 against new fleet (working tree)
CHECK:stamp_kept=1
SKIPPED:%0|proj:agent-x|no_agent
IDLE_SHELL:%0|proj:agent-x
CHECK:added=0
```

Mutant: `ShellJobs.foreground_children` without its `pgrp != shell pgrp`
condition (a scratch copy of `agent_sessions.py` first on PYTHONPATH). R13
catches it (`SPAWNED:%1`, `added=1`). D9 still keeps the shell, because the close
pre-check tests the shared group before the foreground test, so the close path
has two independent layers.

### Post-phase 1: live_dry_run_check (real `-L ait` server, read-only dry-runs)

- `--respawn-all --dry-run`: `SUMMARY:would_restart=66 would_spawn=0 skipped=2 idle_shells=0`.
  - Every window with a live or frozen agent would be restarted; there is no
    false `no_agent`.
  - `SKIPPED:%1018|thinkingapp:agent-pick-630|started_by_hand`.
  - `SKIPPED:%444|thinkingapp:agent-pick-624_2|no_agent`: `%444` is a dead
    frozen viewer pane (`pane_dead=1`). The old code made the same no-spawn
    decision silently.
  - `aitasks:agent-pick-2403` and `agent-explore-1` no longer exist, and the
    earlier leftovers were cleaned by hand, so `idle_shells=0`. The other
    explore window (`thinking_back:agent-explore-2`, a frozen viewer) resolves
    and would be restarted.
- `--despawn-all --dry-run`: `WOULD_DESPAWN:%1018|thinkingapp:agent-pick-630|close_pane`,
  `SUMMARY:would_despawn=67 would_close=1 shells_kept=0 idle_shells=0`.

### Post-phase 2: isolated_tmux_close_check

`bash tests/test_minimonitor_fleet_live.sh` → `Results: 67 passed, 0 failed (of 67)`
on tmux 3.8, with D10 and R11 included.

### Not run

- `tests/test_cleanup_rule_parity.sh` refuses to run inside tmux by design, and
  `AIT_LIVE_TMUX_TEST_FORCE` is for a dedicated CI box only. Retention code
  (`helper_panes.py`, `classify_window_panes`) is unchanged by this task.

### Step 8 review round 1: "Need more changes" (three concerns, all verified)

1. **Fleet helper classification (confirmed).** `classify` checks the marker
   before the helper binding, and `Pane.helper` was derived from the kind. So a
   shadow-bound shell running a hand-started minimonitor became `BY_HAND` with
   `helper=False`, and despawn closed it.
   - Fix: `helper` is read from the binding, independently of the monitor role
     (frozen first).
   - `precheck_by_hand` returns `helper`, so the pane is never closed.
   - The close guard requires every `BOUND_HELPER_TARGET_OPTIONS` to be exactly
     empty at dispatch.
   - Tests: a unit case for both helper options in both modes, a unit case
     where a binding added in the seam makes the guard refuse, and live D11.
2. **Fleet restart target (confirmed).** The fresh read checked only that an
   agent survived.
   - Fix: `_same_companion` requires the same pane to still be a COMPANION in
     the same window with the same `pane_pid` (`target_changed` otherwise).
   - The marker clear and `respawn-pane -k` run as ONE guarded `if-shell`
     (unfrozen, same `pane_pid`, same `window_id`). That command list first
     stamps a one-off token in `@aitask_fleet_restart`. The token is read back
     as positive proof that the dispatch fired, then unset.
   - A pid change alone could not separate a restart from a replacement. The
     first version used it, and the unit test caught that.
   - Outcomes: `not_restarted` (no token: the guard refused) and
     `respawn_failed` (the token is present but the process is the same, or the
     pane is unreadable).
   - The command list with `;` was measured on a private server, firing and
     refusing on 3.8 and firing on 3.3a.
   - Tests: units for replacement before the read and at dispatch, live R15,
     and live R17 (a positive restart: new pid, token cleared).
3. **Fleet spawn placement (confirmed).** `full_height` came from the initial
   scan.
   - Fix: a new `right_edge_if_shared` kwarg on `maybe_spawn_minimonitor` /
     `_companion_check_and_split`, decided from the LOCKED scan: any pane
     besides the agent means `-f`. `outcome["full_height"]` reports the
     decision.
   - The fleet passes only the sitrep flag as `full_height`, and prints
     `|full_height` from the outcome. The dry-run keeps the listing's
     prediction.
   - Tests: a unit case in `test_helper_panes.py`, fleet units, and live R16 (a
     shell added in the seam after selection, companion at the right edge, full
     height).

Mutant controls (scratch copies first on PYTHONPATH; the working tree was not
touched):

| case | mutant | result |
|---|---|---|
| D11 | `helper=kind == HELPER` | caught: `shell_kept:guard_refused`, not `helper`. The guard's binding halves still kept the pane, a second layer |
| R15 | `_same_companion` and the pid half removed | caught: the replacement shell was respawned (`UNVERIFIED`) |
| R16 | `right_edge_if_shared` ignored | caught: `right_edge=0` |

Live test after the round: `Results: 80 passed, 0 failed (of 80)`.

### Step 8 review round 2 (two concerns, both verified)

1. **Dead companion restart (confirmed).** `classify` keeps a
   `remain-on-exit` dead pane with the companion start command as a
   COMPANION, and tmux 3.8 renders its `#{pane_pid}` empty. Before this fix,
   `_same_companion` and `_restart_guarded` required a numeric pid, so the
   dry-run said `WOULD_RESTART` and the real run said `target_changed`.
   - Fix: a dead target's identity is `cur.dead` (anything respawned into it
     is alive) and its COMPANION kind (the start command).
   - Its guard is `pane_dead == 1` + `pane_start_command ==
     alu._COMPANION_START_COMMAND` + `window_id` + unfrozen, in place of the
     pid half.
   - `restarted` needs the token read back plus a numeric new pid that
     differs from the old one.
   - Tests:
     - units (`DeadCompanion`): both modes; replaced before the read; revived
       by someone else; replaced at dispatch; frozen;
     - live R18: SIGKILL a `remain-on-exit` companion → empty pid →
       `WOULD_RESTART`, then dispatched, alive again and running the
       companion.
2. **Fleet spawn placement (confirmed).** Round 1's locked-scan decision
   (`right_edge_if_shared`) ran before `agent_check`, and a manual split
   takes no spawn lock, so no scan can decide placement.
   - Fix (the reviewer's suggestion): the fleet always passes
     `full_height=True`. `right_edge_if_shared` and `outcome["full_height"]`
     are removed entirely: `agent_launch_utils.py` is back to its round-0
     content (digest `4136469c…`), so the launch path is unchanged. The
     `|full_height` output detail is gone.
   - Tests:
     - live R16b: a shell split in inside `agent_check`, after the locked
       scan → right edge, full height;
     - live R19: the reviewer's control, reproduced. In a lone-agent window,
       the fleet's `-f` companion has the launch path's geometry (both
       `160 0 40 50`).

Mutant controls (scratch copies, working tree untouched):

| case | mutant | result |
|---|---|---|
| R18 | dead branch removed | caught: reproduces the report exactly (`WOULD_RESTART`, then `target_changed`, `dead_after=1`) |
| R16b | `full_height=False` | caught: `right_edge=0` |

Live test after the round: `Results: 91 passed, 0 failed (of 91)`.

## Final Implementation Notes

- **Actual work done:**
  - **Shared agent-pane rule:** new `lib/agent_pane_rule.py`, with
    `agent_verdict`, `is_idle_shell` and `PaneFacts`/`read_pane_facts`. It is
    backed by new fail-closed process evidence in `agent_sessions.py`:
    `shell_process`, and `shell_jobs`/`ShellJobs` with own-group foreground,
    shared-group and pgrp/tpgid logic. Pane stamps are never evidence.
  - **`agent_launch_utils.py`:** `COMPANION_PANE_LIMIT`,
    `companion_window_occupancy`, and optional `agent_check` / `outcome` kwargs
    on `maybe_spawn_minimonitor` / `_companion_check_and_split`. Existing
    callers are unchanged.
  - **`minimonitor_fleet.py` rewrite:**
    - respawn acts only on windows with a verified agent (`no_agent` /
      `agent_gone`), and reports every refusal reason;
    - every fleet addition is split `-f` (right edge, full height);
    - a restart runs as one guarded `if-shell`: same process (or, for a dead
      companion, still dead with the companion start command), same window,
      unfrozen, with a one-off token read back as proof;
    - despawn closes a hand-started minimonitor's shell only when every check
      passes (foreground sole job, confirmed stop, idle shell, final jobs
      re-read, one guarded `kill-pane` on an exact live-sibling list), and
      never a bound shadow or scratchpad pane;
    - `IDLE_SHELL` reports.
  - **Tests:** unit tests (`test_agent_pane_rule.py`, a rewritten
    `test_minimonitor_fleet.py`, additions to `test_helper_panes.py`), and the
    new live `tests/test_minimonitor_fleet_live.sh` (91 checks over private
    sockets).
  - **Docs:** the minimonitor reference and how-to pages.
- **Deviations from plan:**
  - The two review rounds replaced the plan's scan-based `full_height`: every
    fleet addition is now `-f`, measured identical to a plain split in a
    lone-pane window.
  - `Pane.helper` now reads the helper binding, independently of the monitor
    role, so it is no longer derived from the kind. The close guard also
    requires the binding options to be empty.
  - Restarts became guarded and token-proved, with a dead-companion branch.
  - The other deviations are listed under "Deviations from the plan" above.
- **Issues encountered:** two Step 8 review rounds raised five concerns. All
  were confirmed and fixed with live cases, and every live case was checked to
  fail with its fix removed (tables above).
  - Full Python suite: run 1 was lost to a concurrent edit of
    `test_agent_freeze.py`. The later runs failed only in modules that import
    nothing changed here: `test_sitrep_tui_requests`, then also
    `test_monitor_status_server` and `test_applink_status_subscribe`. Each
    passes alone (load average 9–11 during the runs).
  - `test_cleanup_rule_parity.sh` refuses to run inside tmux and was not run.
    Retention code is unchanged.
- **Key decisions:**
  - Pane stamps are never agent evidence, because they survive
    `respawn-pane`.
  - A child that shares the shell's process group is ambiguous, never
    foreground.
  - The guard's expected sibling list is read with the same `P:` loop
    constant the guard uses.
  - Placement is never decided from a scan: a manual split takes no spawn
    lock.
  - The residual gaps accepted by the user are documented: prompt text typed
    after the monitor exits, and a background job started between the final
    read and the close.
- **Documentation review:**
  - `website/content/docs/tuis/minimonitor/reference.md` (advanced): level=ok
    prose=ok reader=not-run(not-beginner) claims=ok, 0 unresolved.
  - `website/content/docs/tuis/minimonitor/how-to.md` (intermediate): level=ok
    prose=ok reader=not-run(not-beginner) claims=ok, 0 unresolved.
  - Fixed during the review: a status token on the intermediate how-to; a
    wrong `spawn_refused` claim; a "short interval" timing promise; placement
    and restart prose after the review rounds.
  - `setup-install.md` and `installation/_index.md` belong to another session
    and were excluded at the user's request.
  - No pages were deleted or renamed.
- **Upstream defects identified:**
  - `.aitask-scripts/lib/agent_keys.py:194 — agent_key_from_pane rung 3 accepts background/suspended shell children as the pane's agent for its other consumers (no foreground/process-group check)`
