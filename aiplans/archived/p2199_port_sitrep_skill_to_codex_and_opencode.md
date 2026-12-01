---
Task: t2199_port_sitrep_skill_to_codex_and_opencode.md
Base branch: main
Output branch: main
---

# t2199 — Port the sitrep skill to Codex and OpenCode

## Context

t2175_4 shipped `/aitask-sitrep` (`ait sitrep`) for Claude Code first. The skill
already **renders** for every agent: `.claude/skills/aitask-sitrep/SKILL.md.j2`
has no agent gate (Test 1b of `tests/test_skill_render_aitask_sitrep.sh` pins
byte-identical claude/codex/opencode renders), and the stubs exist
(`.agents/skills/aitask-sitrep/SKILL.md`, `.opencode/skills/aitask-sitrep/SKILL.md`,
`.opencode/commands/aitask-sitrep.md`). The one thing missing is **running** it
there: `aitask_codeagent.sh` refuses `invoke sitrep` for every agent but
claudecode (lines 536-541), so `ait sitrep` can't open a Codex or OpenCode agent.

Everything later inbox notes describe (crash-recovery items, the `crashed-agents`
theme, `>d`, `>n`, the Step 0 `case list --pending` read, and the "Recommended
next" line) lives in the shared template. It reaches Codex and OpenCode
automatically and needs no port. The end-to-end run below exercises it.

Survey findings that shape the plan:
- The only agent-specific behaviour in the rendered skill is `AskUserQuestion`
  (mapped by both tool-mapping files) and **nested slash commands**:
  `/aitask-trail --refresh <handle>` and `/aitask-trail` (`>tr`, `>d`), and
  `/aitask-backlog-roadmap --show` (`>p`). Neither
  `.agents/skills/codex_tool_mapping.md` nor
  `.opencode/skills/opencode_tool_mapping.md` says how to run a
  `/aitask-<name> <args>` call from inside a skill. Their "Sub-Skill References"
  sections cover only "read and follow `.claude/skills/<name>/SKILL.md`". Both
  target skills have Codex and OpenCode stubs.
- Codex questions now go through the `aitask_questions` MCP server (t2281), not
  `default_mode_request_user_input`, which the task text names.
- The sitrep TUI's request delivery (`monitor/agent_request_delivery.py`) is
  already agent-aware (`agent_keys`, composer proof measured on all three
  agents). The permission entries for the sitrep helpers are already on the five
  allow-lists (`tests/test_sitrep_skill_contract.sh` checks them).
- Other surfaces that still say "Claude Code only": the `aitask_codeagent.sh`
  help text (line 892), `settings/settings_app.py:158` (the sitrep model
  description), and the `test_codeagent_op_wiring.sh` exemption comment.

## Implementation

1. **`.aitask-scripts/aitask_codeagent.sh`**
   - Delete the sitrep gate and its comment (lines 536-541). Keep the
     `explore-relay` gate.
   - Codex composer case (≈line 722): add
     `sitrep)  prompt=$(build_skill_prompt "\$aitask-sitrep") ;;` after `explore`
     (no arguments, like `explore`).
   - OpenCode case (≈line 745): add `sitrep) CMD+=("--prompt" "/aitask-sitrep") ;;`
     after `explore`.
   - Help text (line 892): `sitrep: the repository's sitrep steward; \`ait sitrep\`
     opens it in its own tmux window.` (drop "(claudecode only)").

2. **`tests/test_codeagent_op_wiring.sh`**: remove `sitrep` from `EXEMPT_OPS`
   and its comment bullet. The wiring loop then requires claudecode and opencode
   to compose `/aitask-sitrep`. It isn't argument-bearing, so no
   empty-argument check is owed, the same as `explore`.

3. **`tests/test_codeagent.sh` Test 11d5**: rename it to "sitrep composes the
   argument-less prompt on every agent" and replace the refusal loop with:
   - codex: exit 0, `DRY_RUN:`, last argv contains `$aitask-sitrep` (use the
     existing `dry_run_last_arg` helper if it's defined before 11d5; otherwise
     `assert_contains_ci`), and `probe` is **not** carried (no arguments);
   - opencode: `--prompt` with last argv exactly `/aitask-sitrep`;
   - keep the claudecode assertions.
   Don't add sitrep to the 11d3 matrix: that matrix asserts `probe` is carried,
   and sitrep takes no arguments.

4. **Nested skill commands: tool-mapping files** (the only adaptation point; the
   template stays agent-invariant).
   - `.agents/skills/codex_tool_mapping.md`, "Sub-Skill References": add a
     paragraph, **Skill commands inside a skill.** The rule is **limited to
     explicit nested calls whose caller continues afterwards.** When a step
     says to run `/aitask-<name> [<args>]` and then carries on (e.g. sitrep's
     `>tr`: "run `/aitask-trail --refresh <handle>` … that skill asks again
     before it writes"), no slash command is dispatched inside a Codex turn.
     Instead, read `.agents/skills/aitask-<name>/SKILL.md` and follow it with
     `<args>` as its ARGUMENTS (the stub resolves the profile and renders the
     variant). Its questions go through the question server like any other.
     When it ends, return to the calling step. **Handoffs and restarts keep the
     caller's own control flow:** where the skill says to *restart with*,
     *hand off to* or *start* another skill invocation, or says the workflow
     ends there (e.g. task-workflow's "restart with `/aitask-pick <parent>_1`
     (do NOT proceed to Step 7)"), the calling skill does not resume. A
     `/aitask-…` the skill only *names* for the user to run elsewhere (e.g.
     `>p`'s "name `/aitask-pick <id>` for the user") is not run at all. Never
     type a skill command into the composer or launch a new agent for it. Also
     add a table row: `/aitask-<name>` run inside a skill → read the stub, as
     above.
   - `.opencode/skills/opencode_tool_mapping.md`, same section: the same rule,
     with the same three cases (nested call with continuation, handoff/restart,
     named-only), using `.opencode/skills/aitask-<name>/SKILL.md` (read the
     files it `@`-references too) and `$ARGUMENTS` = `<args>`. Note that the
     `skill` tool takes no arguments, so it isn't the route for an
     argument-bearing call.

5. **Docs** (current-state only, genericized: name no agent list where "any
   supported code agent" does):
   - `website/content/docs/commands/codeagent.md` row `sitrep`: drop
     "(Claude Code only)".
   - `website/content/docs/workflows/sitrep.md:25`: "The sitrep agent runs on any
     supported code agent. Its code agent and model are …".
   - `website/content/docs/skills/aitask-sitrep.md:17`: drop "The sitrep agent
     currently runs on Claude Code." (or say it runs on any supported code agent).
   - `aidocs/framework/sitrep.md` "## Code agents": rewrite. The operation runs
     on all three agents: claudecode `/aitask-sitrep`, codex `$aitask-sitrep`
     composer prompt, opencode `--prompt /aitask-sitrep`. Nested `/aitask-trail`
     and `/aitask-backlog-roadmap` calls resolve through each tool-mapping file's
     "Skill commands inside a skill" rule. Codex confirmations go through the
     `aitask_questions` server, OpenCode's through `ask`. Test pins:
     `test_codeagent.sh` 11d5 and `test_codeagent_op_wiring.sh`. Keep the default
     model line.
   - `.aitask-scripts/settings/settings_app.py:158`: drop ", Claude Code only".
   - Grep `website/content` and `aidocs` once more for any other "sitrep … Claude
     Code" claims and fix them. Run `python3 check_links.py --build` in `website/`.

6. **End-to-end runs (user chose: I drive both).** These run after steps 1-5
   and the post-phase, so the scratch project carries this task's assets.
   Never touch the real repository's `.aitask-sitrep/`, task data or tmux
   server.

   **6a. Scratch project, with this task's assets installed explicitly.** The
   screenshot builder alone is NOT enough. It copies only `ait` +
   `.aitask-scripts`, its `agents` dataset routes every operation to the
   stand-in, and sessions put the stand-in first on PATH. So:
   - Build a base sample project with the builder's data functions (tasks,
     trails) into a scratchpad directory, outside any screenshot session.
     Don't apply the `agents` / `settings` datasets' stand-in routing.
   - Copy from this checkout (working tree, i.e. with this task's edits):
     `.claude/skills/` (templates the renderer reads), `.agents/skills/`
     (stubs + `codex_tool_mapping.md`), `.opencode/skills/`,
     `.opencode/commands/`, `.opencode/instructions.md`, `.codex/instructions.md`.
   - Agent configs from the **seeds**, not the checkout's dirty
     `.codex/config.toml`: `.codex/config.toml` ← `seed/codex_config.seed.toml`
     (keeps the `[mcp_servers.aitask_questions]` table),
     `.codex/rules/default.rules` ← `seed/codex_rules.default.rules`,
     `opencode.json` ← `seed/opencode_config.seed.json`.
   - **Agent metadata**, which the base and trails builders do not write (only
     the `agents`/`settings` datasets do, with stand-in routing): copy
     `seed/models_claudecode.json`, `seed/models_codex.json`,
     `seed/models_opencode.json`, `seed/codeagent_config.json` (unmodified, so
     no stand-in routing) and `seed/profiles/` into `aitasks/metadata/`. An
     explicit `--agent-string` still resolves through the project's model
     catalog, and the stub renderer refuses a missing profile. The two agent
     strings used are chosen from the copied catalogs (`status: active`).
   - Commit the scratch project so it is a clean repository.

   **6b. Preflight, in the scratch root, each a recorded pass/fail before any
   walkthrough:**
   - *Model selection / binary:* `./ait codeagent --agent-string <a>
     --dry-run invoke sitrep` for both agents prints a command whose binary
     resolves (`command -v`) to the real `codex` / `opencode`, not a stand-in.
   - *Profile resolution:* `aitask_skill_resolve_profile.sh sitrep` prints a
     profile that exists under `aitasks/metadata/profiles/`.
   - *Skill discovery:* the rendered variants exist after
     `aitask_skill_render.sh aitask-sitrep --profile <p> --agent codex|opencode`
     in the scratch root. No global copy shadows them: list `~/.codex/skills`,
     `~/.agents/skills`, `~/.config/opencode/{skills,command,commands}` for
     `aitask-*` entries and record what exists. If any exists, confirm the
     agent read the project path, from the transcript in 6d.
   - *Codex form tool:* `.aitask-scripts/aitask_questions_mcp.sh` starts (the
     questions tier deps import from the framework venv). In the Codex session,
     the first thing checked is that `aitask_question_ask` is listed (`/mcp`).
   - *Permissions:* `.codex/rules/default.rules` and `opencode.json` carry
     allow entries for `aitask_sitrep_todo.sh`, `aitask_sitrep_refresh.sh`,
     `aitask_sitrep.sh`, `aitask_artifact.sh`, `aitask_trail_gather.sh` and
     `aitask_ls.sh` (grep). Codex also loads the project config only for a
     trusted project: accept the trust prompt once and record it.
   A failed preflight stops the walkthrough for that agent. It is reported as
   failed, never "not exercised".

   **6c. Seeded data (each branch must be reachable, not merely possible):**
   - A **harvested wrap-up that points to a stored trail**: pipe a Claude-shaped
     wrap-up capture naming the sample trail handle (`art:trail-checkout-launch`)
     and a task into `aitask_sitrep_harvest.sh capture --root <scratch>`. Confirm
     with `aitask_sitrep_todo.sh list` that it produced a triage item.
   - A **stored backlog roadmap** `art:trail-backlog-roadmap` via
     `aitask_artifact.sh`, the same route the builder uses for the sample trail,
     so `/aitask-backlog-roadmap --show` has a version to render.
   - **Directions flow input:** at least one unassigned pending item (the
     triaged task item, or one more harvested), so `>d` produces a proposal
     whose confirmation leads to a write.
   - **Fixture reset: a golden seeded repository, copied fresh per agent.**
     6a + 6c build ONE seeded repository (`<scratch>/golden`, committed, with its
     `.aitask-sitrep/` store and artifact refs). It is never run against.
     Each walkthrough starts from `cp -a <scratch>/golden <scratch>/run-<agent>`
     (a distinct path per agent, so path-keyed caches don't collide). The task
     edit that induces trail drift, any new trail version, and every store write
     stay in that agent's copy. The second agent reaches the same refresh branch
     as the first. The 6b preflight runs in each run copy.

   **6d. Walkthrough per agent** (`ait codeagent --agent-string <a> invoke
   sitrep` in a pane of a private-socket tmux server). For each check, record
   the pane excerpt AND the persisted outcome:
   - greeting: Step 0 reads incl. `case list --pending`, "Recommended next";
   - `>t`: exactly one confirmation (Codex `aitask_questions` form / OpenCode
     `ask`). Persisted: the triage item closed and a **trail watch** written
     (`list` + `read context` shows its `trail:` source);
   - `>q c<N> <question>`: persisted Q&A in `read qa` (or `qa.md`);
   - `>tr c<N>`: make the watch stale first (change a task in the trail's
     scope, then `aitask_sitrep_refresh.sh` so the watch reads drift), and accept
     the refresh offer. Persisted: the nested `/aitask-trail --refresh` was
     **entered** through the mapping rule, visible in the transcript as reading
     `.agents/skills/aitask-trail/SKILL.md` / `.opencode/skills/aitask-trail/SKILL.md`
     and reaching that skill's own confirmation. Answering its write
     confirmation is optional; record which;
   - `>p`: nested `/aitask-backlog-roadmap --show` renders the seeded roadmap,
     writes nothing (artifact `versions` unchanged);
   - `>d`: quoted-heredoc stdin to `snapshot`/`recheck` and the direction
     verbs; one confirmation carrying the whole proposal. Persisted:
     `directions` shows the confirmed write;
   - `>n`: ranked entries, no writes (store rev unchanged);
   - no permission prompt for any sitrep helper call.

   **6e. Window smoke (non-blocking).** In the same scratch environment,
   `ait sitrep open --agent-string <a>` for each agent (opens the agent window
   + sitrep TUI). Then send one request from the sitrep TUI (e.g. `n` → `>n`)
   and confirm it lands as `submitted`. A failure here is reported and becomes
   a follow-up task, not a blocker.

   **Evidence ledger and completion rule.** One table, agent × check: pass /
   fail / not exercised, with the excerpt and persisted-state line. **Every
   required row (6b-6d) must pass for BOTH agents before the task goes to Step
   8 review, commit and archival.** Reporting a row as pending is not enough:
   t2199 declares only `risk_evaluated`, so the archive guard would not hold
   the task open for it. A failure the mapping files can fix gets fixed here
   and re-run from a fresh copy of the golden repository. For any required row
   that still fails or can't be exercised (or needs template/helper work),
   **stop and ask the user** for an explicit scope decision: fix it in this
   task, or defer **that named check** to a follow-up task created before
   archival. Never archive with an unpassed required row that the user hasn't
   deferred by name. 6e (window smoke) stays non-blocking. Its failure becomes
   a follow-up task.

### Post-phase (risk mitigations)

7. **nested_skill_rule_pin**: in `tests/test_sitrep_skill_contract.sh`, add
   one check per tool-mapping file. `.agents/skills/codex_tool_mapping.md` must
   carry the "Skill commands inside a skill" rule naming
   `.agents/skills/aitask-<name>/SKILL.md`, and
   `.opencode/skills/opencode_tool_mapping.md` the same rule naming
   `.opencode/skills/aitask-<name>/SKILL.md`. Pin the **narrower wording**:
   each file must state (a) the rule applies to nested calls whose caller
   continues, (b) handoffs/restarts keep the caller's control flow (the
   "restart with" / "hand off" sentence), and (c) a command only named for the
   user is not run. Also check that the rendered sitrep skill still names
   `/aitask-trail` and `/aitask-backlog-roadmap` (the calls the rule serves),
   and that the task-workflow template still carries the "restart with
   `/aitask-pick <parent>_1`" handoff the rule must not override. Then the pin
   fails if any side drifts. Use the file's existing assert helpers and
   counters. Prove it red against scratch copies: one mapping file with the
   rule removed, and one with the old unconditional "continue the calling
   skill" wording (no handoff clause).

## Verification

- `bash tests/test_codeagent.sh`, `bash tests/test_codeagent_op_wiring.sh`,
  `bash tests/test_skill_render_aitask_sitrep.sh`,
  `bash tests/test_sitrep_skill_contract.sh`,
  `bash tests/test_codex_entrypoints_tool_mapping.sh`,
  `bash tests/test_agent_instructions.sh`, `./.aitask-scripts/aitask_skill_verify.sh`,
  `shellcheck .aitask-scripts/aitask_codeagent.sh`.
- `./ait codeagent --agent-string codex/<m> --dry-run invoke sitrep` and the
  OpenCode equivalent compose the prompts.
- `python3 website/check_links.py --build` (from `website/`).
- The end-to-end evidence table from step 6.

## Post-implementation

Step 9 of the task workflow: review, commit (`feature: … (t2199)`), archive.
Current-branch mode, so no merge. **Entry condition for Step 8:** the step-6
completion rule is satisfied (every required row passed for both agents, or
deferred by name by the user with its follow-up task created).

## Risk

### Code-health risk: low
- The new "Skill commands inside a skill" rule lives in the tool-mapping files every Codex/OpenCode skill reads, so it also governs other skills' `/aitask-…` lines (e.g. pick's restart line), in the intended direction but as shared text · severity: low · → mitigation: inline post-phase nested_skill_rule_pin

### Goal-achievement risk: medium
- The live runs may surface failures the mapping files cannot fix (question server not loading, nested dispatch followed loosely, heredoc writer calls hitting permission prompts), which would need template/helper work beyond this scope; step 6 routes those to the user · severity: medium · → mitigation: inline post-phase nested_skill_rule_pin (pins the nested-call route; the live run itself covers the rest)
- A scratch run that silently uses global skills/rules or the stand-in, or never reaches a branch (no stale trail watch, no stored roadmap), would read as a pass without proving the port · severity: medium · → addressed in-plan by 6a explicit asset install, 6b preflight, 6c seeded branches and the pending-row rule of the evidence ledger

### Planned mitigations
- timing: post-phase | name: nested_skill_rule_pin | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health (shared mapping rule drift) and goal-achievement (nested-call route) | desc: contract-test pin that both tool-mapping files carry the nested skill-command rule and the sitrep skill still names the calls it serves

## Final Implementation Notes

- **Actual work done:** Steps 1-5 and the post-phase 7 as planned.
  `aitask_codeagent.sh`: sitrep gate removed; codex `$aitask-sitrep` composer
  arm; opencode `--prompt /aitask-sitrep` arm; help text. Tests: op-wiring
  exemption dropped; Test 11d5 rewritten (all three agents compose, no argv
  carried). Tool-mapping files: "Skill commands inside a skill" rule (three
  cases: nested call with continuation / handoff or restart keeps the caller's
  control flow / named-only is not run) plus a table row in each. Docs:
  codeagent.md row, workflows/sitrep.md, skills/aitask-sitrep.md,
  aidocs/framework/sitrep.md "Code agents", settings_app.py description.
  Contract test gains check `n` (both mapping rules, the sitrep calls they
  serve, the task-workflow restart) with three red mutants.
- **Step 6 evidence ledger** (golden seeded repo, fresh `cp -a` per agent;
  codex/gpt6_2_sol, opencode/openai_gpt_6_2_sol; private `-L t2199` server):

  | check | codex | opencode |
  |---|---|---|
  | 6b model/binary, profile, render, no global shadow, permissions | pass | pass |
  | 6b questions server (tools/list has aitask_question_ask) | pass | n/a |
  | greeting (Step 0 reads incl. `case list --pending`, Recommended next) | pass | pass |
  | `>t`: one confirmation (MCP form / `ask`), trail watch c3 with `trail:` source | pass | pass |
  | `>q c3`: Q&A logged in `read qa` | pass | pass |
  | `>tr c3` (after t15 Ready→Postponed, `drift STALE (1)`): nested `/aitask-trail --refresh` entered via the stub (read stub → resolve → render → variant), own confirmation answered "Write new version", control returned to sitrep | pass | pass |
  | `>p`: nested `/aitask-backlog-roadmap --show` via the stub, roadmap versions unchanged (one, fca5027d), `/aitask-pick` only named | pass | pass |
  | `>d`: snapshot + recheck heredocs, one confirmation with the whole proposal, `directions` shows summary + rank | pass | pass |
  | `>n`: ranked entries, `todo.md` sha256 unchanged | pass | pass |
  | no permission prompt for any sitrep helper call | pass | pass (68 bash calls; one prompt for the trail skill's own `date … && printenv AITASK_AGENT_STRING`, not a sitrep helper) |
  | 6e window smoke (`ait sitrep open` + TUI `n`) — non-blocking | pass (`>n` submitted) | **fail**: `refused:not_ready:dialog` |

- **Deviations from plan:** none in the code. 6e's first attempt left
  `AITASKS_TMUX_SOCKET` unset, so the framework's gateway spawned the
  agent-sitrep window on the live `-L ait` server (session `aitasks`, window
  @115); it was identified by its scratch cwd and killed, and the smoke re-run
  with `AITASKS_TMUX_SOCKET=t2199`.
- **Issues encountered:** (1) OpenCode request delivery: `_OPENCODE_STATUS_ROW_RE`
  (monitor/review_loop.py) requires three `·` fields, but OpenCode 1.18.34 with
  openai/gpt-6.2-sol renders `Build · GPT-6.2 Sol OpenAI` (two), so the box check
  returns DIALOG for an idle agent and the sitrep TUI never sends a request →
  follow-up task. (2) Codex ignores the seed `.codex/config.toml`'s
  `[[rules.prefix_rules]]` table ("`rules` is ignored") → follow-up task.
  (3) Pre-existing failure outside this change:
  tests/test_metadata_writer_inventory.py flags lib/doc_review_record.py
  (t2369), untouched here.
- **Key decisions:** the nested-call route lives only in the tool-mapping files;
  the sitrep template stays agent-invariant (Test 1b).
- **Documentation review:** commands/codeagent.md, skills/aitask-sitrep.md,
  workflows/sitrep.md, tuis/sitrep/reference.md, tuis/sitrep/how-to.md:
  level=ok prose=ok reader=not-run(not-beginner) claims=ok.
  aidocs/framework/sitrep.md: level=findings:1 prose=ok reader=not-run(untagged)
  claims=ok; finding "the page sets no depth field" left as is (aidocs/ design
  docs are outside the site's reader-level model). No page deleted or renamed.
- **Upstream defects identified:**
  - .aitask-scripts/monitor/review_loop.py:634-635 — `_OPENCODE_STATUS_ROW_RE` requires three `·` fields; OpenCode 1.18.34 with openai/gpt-6.2-sol renders a two-field status row (`Build · GPT-6.2 Sol OpenAI`), so an idle agent classifies as a dialog and every sitrep TUI request (and likely shadow readiness) is refused `not_ready:dialog`
  - seed/codex_config.seed.toml:36-49 — Codex 0.172.0 warns "`rules` is ignored" for the project config's `[[rules.prefix_rules]]` tables, so the protective prompt rules (rm -rf, push --force, reset --hard) do not apply

## Post-Review Changes

### Change Request 1 (2026-12-01 09:00)
- **Requested by user:** (1) the mapping rule's introduction ("only the first runs anything") contradicted case 2, which runs the handoff target (task-workflow's "Start first child"); state the three outcomes plainly and make the contract test refuse the contradictory introduction. (2) The sitrep walkthrough presented the TUI request keys as working on every agent, but the OpenCode smoke run was refused with `not_ready:dialog`; qualify it and give the verified workaround (type the shortcode into the agent pane).
- **Changes made:** both tool-mapping intros now read "a nested call runs the named skill and returns to the caller; a handoff runs it and ends the caller; a command named for the user stays a suggestion and is not run", and case 2 says "run the named skill exactly as in case 1". Contract check `n` requires that intro and the case-2 sentence and refuses "only the first runs anything" (new red mutant restores the old intro). Docs: tuis/sitrep/reference.md states the OpenCode refusal and when it happens (status line with no effort level, e.g. `Build · GPT-6.2 Sol OpenAI`) and the workaround; tuis/sitrep/how-to.md "Not sent" bullet and workflows/sitrep.md step 2 give the workaround and link the reference.
- **Files affected:** .agents/skills/codex_tool_mapping.md, .opencode/skills/opencode_tool_mapping.md, tests/test_sitrep_skill_contract.sh, website/content/docs/tuis/sitrep/reference.md, website/content/docs/tuis/sitrep/how-to.md, website/content/docs/workflows/sitrep.md
- **Concern resolutions:** (1) fixed in both mapping files + contract test. (2) fixed: behaviour rule on the TUI reference page (its owner), workaround in the TUI how-to and the workflow page, both linking the reference; the readiness parser fix stays a follow-up task.

### Change Request 2 (2026-12-01 09:20)
- **Requested by user:** the walkthrough and TUI how-to link to `#request-results`, but the OpenCode exception sat just above that heading, so the link skipped it.
- **Changes made:** moved the OpenCode refusal paragraph under `## Request results` in tuis/sitrep/reference.md, right after the refusal-reasons table (where `not_ready:dialog` is listed). Text unchanged.
- **Files affected:** website/content/docs/tuis/sitrep/reference.md
- **Concern resolutions:** fixed (moved under the linked heading); done now instead of a follow-up since it was a paragraph move.
