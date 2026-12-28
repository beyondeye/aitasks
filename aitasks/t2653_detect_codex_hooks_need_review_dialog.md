---
priority: medium
priority_changed_at: 1798449540149-707f6c39
priority_reasons: [user_facing, enables_planned]
priority_explanation: "Full setup is planned to offer a Codex hook (t2554_7). Each user's next Codex start then waits for a trust answer, and the monitor should show that agent only as idle."
priority_verified_at: 2026-12-28 11:19
effort: medium
depends: []
issue_type: bug
status: Ready
labels: [monitor, codex]
gates: [risk_evaluated]
folded_tasks: [1798]
anchor: 1343
followup_kind: upstream_defect
created_at: 2026-12-28 10:24
updated_at: 2026-12-28 11:20
---

## Origin

Spawned from t2554_5 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/agent_prompt_patterns.py:320` — the monitor does not recognise Codex's "Hooks need review" screen, so an agent that waits there is not shown as waiting for input

## Diagnostic context

Codex shows this screen at its start when the project's `.codex/config.toml` holds a hook that is new or changed and that the user has not accepted. It waits there before it reads the prompt, also when the framework started the agent. `ait setup --with-codex-edit-capture` adds such a hook. The session hook in `seed/codex_config.seed.toml`, which `ait setup` ships for Codex, is a project hook too. So the screen can probably appear without edit capture. That the session hook alone triggers it was not observed.

Seen on Codex 0.179.0 on 2026-12-27, started with the framework's arguments. A heading says that hooks need review, followed by how many hooks are new or changed and a warning that trusted hooks can run outside the sandbox. After two blank rows come three numbered options: review the hooks, trust all of them and continue, or continue without trusting them. After one blank row, a single hint row names enter to confirm and esc to skip. The text sits at the top of the pane, and the rest of the pane below it is blank. The exact wording has to be captured again. Do not paste it into a task, plan or doc (rule 3 of `aidocs/framework/monitor_idle_and_prompt_detection.md`).

None of the `codex` patterns matches this text. About one second before, the normal composer was visible for a moment.

## Suggested fix

Add a pattern for this screen beside `codex_update_prompt`, which has the same shape: options at the top of the pane, one hint line, blank rows below (`skip_trailing_blank_rows`). Capture the screen again as a test fixture and add a negative case for the same text quoted in normal output. See `aidocs/framework/monitor_idle_and_prompt_detection.md`.

## Resume screen to cover as well

`codex resume` asks which working directory to use when it is started in another directory than the session's own. An agent that waits there is not shown as waiting for input either. Measured on Codex 0.160.0 on 2026-10-06 (note from t1902): the screen offers four numbered options (the session's or the current directory, once or always) and one hint row that names enter to continue, esc for the session's directory and ctrl+c to quit. Add a pattern, a captured fixture and negative cases for it like for the other screens. How it was reached is in the note under "Folded History".

This makes four screens in this task: hook review, sign-in, directory trust and the resume directory.

## Merged from t1798: codex presession screens undetected


## Origin

Spawned from t1522 during Step 8b review.

## Upstream defect

- `.aitask-scripts/monitor/monitor_core.py:676 — capture_raw_tail's docstring states every supported agent CLI runs on the alternate screen with no scrollback, so the capture is the whole visible pane; Codex's pre-TUI screens (update prompt, sign-in onboarding, directory-trust) were measured at alternate_on=0 with scrollback, so that premise does not hold for them`
- `.aitask-scripts/monitor/prompt_patterns.py:217 — Codex's sign-in onboarding and directory-trust screens are awaiting-input screens (same "press enter to continue" hint over different options, top-aligned pre-TUI) that no pattern matches, so a followed Codex pane parked on either reads idle`

## Diagnostic context

Measured live during t1522 on codex-cli 0.154.0 (npm-managed via
`CODEX_MANAGED_BY_NPM=1`), on a private tmux socket, captured with the
monitor's own `capture-pane -p -e -S -200` args and classified through
`TmuxMonitor._finalize_capture`:

- The update-available prompt, the sign-in onboarding screen (reached with no
  auth) and the directory-trust screen (reached with a dummy API key in a
  throwaway `CODEX_HOME`) are all **inline pre-TUI screens** (`alternate_on=0`,
  `history_size` 3-4) rendered **top-aligned**, with a run of blank rows below
  their bottom hint (14 / 20 / 40 rows at 80x24 / 120x30 / 120x50 for the
  update prompt).
- t1522 made the update prompt detectable (`codex_update_prompt`) via the new
  per-pattern `PromptPattern.skip_trailing_blank_rows` opt-in, which matches a
  pattern against the last 6 rows after dropping trailing blank rows. A global
  trim was rejected: it breaks Claude's kind-by-pane-height contract.
- The sign-in and directory-trust screens both end with the same bottom hint
  over different options, and report **no kind** — a followed Codex pane
  blocked on either reads idle. They are also what Codex advances to after the
  update prompt is dismissed, so their trimmed windows were observed directly.
- `capture_raw_tail`'s docstring premise (every agent runs on the alternate
  screen; the capture is the whole visible pane) is therefore false for these
  screens.

t1522's archived plan (`p1522_codex_update_prompt_not_flagged_as_awaiting_input.md`)
records the probe method and the full probe script (Appendix A), which can be
adapted to capture these two screens. Describe the screens in prose only —
never paste their option blocks into a task, plan or doc (rule 3 of
`aidocs/framework/monitor_idle_and_prompt_detection.md`).

## Suggested fix

Scope the `capture_raw_tail` docstring's alternate-screen claim to the agents'
main TUIs and name the pre-TUI exception. Add `codex` patterns for the sign-in
and directory-trust screens using `skip_trailing_blank_rows`, each anchored on
that screen's last option row plus the hint (measure live first), with negative
controls proving neither claims `codex_update_prompt` and vice versa, and a
live check that each kind clears when the screen is dismissed.


## Folded Tasks

The following existing tasks have been folded into this task. Their requirements are incorporated in the description above. These references exist only for post-implementation cleanup.

- **t1798** (`t1798_codex_presession_screens_undetected.md`)

## Folded History

Reference only: the notes and gate history these tasks carried before they were folded. Their markers are neutralized, so none of it is part of this task's inbox or gate ledger.

### t1798: codex presession screens undetected

#### Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> | **✉ note:t1902** id=2026-10-07T12:51:07Z.5ec068bd2d2d7d9876227dc6 from=t1902 from_verified=yes at=2026-10-07T12:51:07Z base=db06dfdf8cccb50099363e4a6f2ff2d482aa485c base_branch=main dirty=yes host=omg16
>
> | Another unpatterned Codex awaiting-input screen: the codex-cli 0.160.0 `codex resume` working-directory dialog (advisory, measured in t1902's live probe, 2026-10-06).
> | 
> | - **Where it came from.** It was reached by launching the real `ait codeagent --resume-session <sid> invoke raw` argv:
> |   - on a private tmux socket at 120x40,
> |   - with an isolated CODEX_HOME holding a copied rollout,
> |   - from a cwd different from the session's recorded cwd.
> |   Since t1902, every framework Codex launch runs inline (`-c tui.alternate_screen=never`, CODEX_TUI_OVERRIDES in lib/agent_string.sh), so this screen is inline too (alternate_on=0, history_size 3).
> | - **What it shows.** A "Working directory · resume" choice:
> |   - `› 1. Use session directory (<path>)`
> |   - `2. Use current directory (<path>)`
> |   - `3. Always use session directory`
> |   - `4. Always use current directory`
> |   - footer hint `enter continue · esc use session · ctrl+c quit`
> | - **What the classifiers said** on the `capture-pane -p -e -S -15` capture:
> |   - `monitor_core.classify_content(..., pp.all_patterns(), PaneCategory.AGENT, "codex")` → awaiting_input=False, kind "". So a followed Codex pane parked on this screen reads as not awaiting input.
> |   - `review_loop.shadow_state(raw, "codex")` → `dialog` (structural, via the option rows).
> | - **After answering it.** "Use current directory" replayed the transcript into history (history 35), and both classifiers read not-awaiting / `ready`.
> | - **Hedges.**
> |   - Pattern line numbers are as of base a796455b9 / c0da4acfe.
> |   - t1904 is changing `codex_update_prompt` concurrently. Its `enter continue · esc skip` wording differs from this dialog's `enter continue · esc use session` footer, but that is a moment-relative claim about in-flight work.
