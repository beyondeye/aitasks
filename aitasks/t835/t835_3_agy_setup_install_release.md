---
priority: medium
effort: high
depends: [t835_2]
issue_type: feature
status: Ready
labels: [codeagent]
premise_baseline: a546474b2f14d863318d9d0ca92e6c16807bdd34 @ 2026-12-12 18:45
created_at: 2026-05-28 12:18
updated_at: 2026-12-12 18:45
---

## Context

Inverse counterpart of t812_3. Wires `agy` into runtime install
(`install.sh`), project setup (`aitask_setup.sh`), release packaging,
seeds and tests, modeled on the **codex** path.

**Premise refreshed 2026-12-12 against agy 1.5.29. Read
`aidocs/codeagents/agy_cli.md` §5 (security model) first.** The May text
said "no local-policy install; agy reads `~/.gemini/policies/`
globally". That is the gemini-cli format, and agy does not use it. agy's
rules are `permissions.allow|ask|deny` entries of the form
`action(target)`, kept in the user's
`~/.gemini/antigravity-cli/settings.json`, and **a repository cannot ship
them**. So unlike claude (`seed/claude_settings.local.json`) and codex
(`seed/codex_rules.default.rules`), the framework's allowlist reaches agy
only through the user's side. The existing plan `p835_3` predates this:
re-plan, do not verify it.

## Decisions to make (with measured inputs)

1. **How ait grants agy its allowlist.** Options:
   a. **Pass it on each launch**: `agy --settings '{"permissions":{"allow":[…]}}'`
      from `build_invoke_command` (t835_1), with no user files touched.
      Unmeasured: does `--settings` take `permissions`, does it merge
      with or replace the user's own rules, and how does the argv length
      behave with ~100 entries (a file path is also accepted)?
   b. **Merge into the user's settings once**, at `ait setup`, with
      explicit consent. It writes user-global state, which this repo's
      setup otherwise avoids.
   c. **Print the rules** for the user to add through `/permissions`.
   **Measured 2026-12-12: (a) works.** Rules passed with `--settings`
   applied to that session only, and the user's `settings.json` was left
   untouched (agy_cli.md §5). Still to measure: whether they merge with
   or replace the user's own rules, and how a long rule list behaves
   (a file path is also accepted). Sessions the user starts by hand get
   no ait rules under (a): document this, or add (b) as an opt-in.
2. **Rule translation.** Build an agy allowlist from the canonical
   claude/codex seeds as `command(...)` entries. Matching is word by word:
   `command(./ait)` covers `./ait git …`, while the helper scripts need
   one entry each or a `command(regex:…)`. Lines with `$(…)`, backticks
   or redirections only match exactly. Honour the never-allow-listed
   helpers (t2419): add an agy reader to `lib/allowlist_effective.py`,
   and an agy file to `aitask_audit_wrappers.sh`'s check, wherever option 1
   puts the rules.
3. **Mode for ait launches.** In `auto` mode (agy's default) the namespace
   sandbox hides `~/.config` (the projects registry) and the tmux socket,
   and blocks the network. Nearly every `ait` command then needs the AI
   reviewer to escalate it (measured: it did, and approved without asking).
   `default` mode with explicit rules is predictable but prompts more
   (and issue #565 reports re-prompts despite rules). Pick the `--mode`
   ait passes, make it configurable, and write the trade-off up for
   t835_4's known-issues page.
4. **Instructions file.** agy reads workspace `AGENTS.md` (and
   `GEMINI.md`) as rules. Check what `update_agentsmd()` already writes for
   codex; `seed/agy_instructions.seed.md` may be unnecessary, or it may
   need an agy section in the shared `AGENTS.md`.
5. **Hooks.** If t835_8 binds sessions through a hook (agy reads
   `<workspace>/.agents/hooks.json`), setup installs that file; coordinate
   with t835_8. Codex reads its hooks from `.codex/config.toml`, so the
   two files do not collide.

## Touchpoints (May-era list — re-derive from the t2499 doc)

- `aitask_setup.sh` — `_is_agent_installed()`, NEW `setup_agy_cli()`
  (modeled on `setup_codex_cli()`), "other agents" orchestration,
  `assemble_aitasks_instructions()` / `update_agentsmd()` comments,
  `commit_framework_files()` check_paths.
- `install.sh` — `install_agy_staging()` (possibly a thin no-op: the
  skills root is shared with codex), `install_seed_agy_config()`,
  orchestration, `commit_installed_files()` check_paths.
- `.github/workflows/release.yml` — helper-doc copy loop
  (`agy_tool_mapping.md` from t835_2).
- `seed/models_agy.json` — copy the real catalogue t835_1 creates (from
  `agy models`), not a stub.
- `seed/` allowlist artifact chosen in decision 1 (an agy settings
  fragment, if any).
- `tests/test_agy_setup.sh` — NEW; run setup under a scratch HOME only
  (CLAUDE.md: tests never reach a real `~/.aitask` or `~/.gemini`).

## Verification Steps

- `bash tests/test_agy_setup.sh` passes: idempotent, expected files only,
  and nothing written under the real user's `~/.gemini`.
- `./ait setup` in a clean test repo with agy on PATH runs
  `setup_agy_cli()` cleanly, with no regression for claude, codex or
  opencode.
- **Live:** an ait-launched agy session runs a typical `ait` helper
  command without a prompt in the chosen mode, and a never-allow-listed
  helper still prompts.
- `bash install.sh` end-to-end in a throwaway dir succeeds.
