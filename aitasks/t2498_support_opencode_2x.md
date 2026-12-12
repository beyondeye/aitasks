---
priority: medium
effort: high
depends: []
issue_type: enhancement
status: Ready
labels: [opencode, codeagent, model_selection, monitor]
created_at: 2026-12-12 18:29
updated_at: 2026-12-12 18:29
---

## Goal

Make the framework work with **OpenCode 2.x** (current upstream 2.5.1) while keeping
OpenCode 1.x working. Upstream has moved to 2.x: 1.x now gets only critical fixes
(data loss, security, breakage with no workaround — opencode-agent triage on
anomalyco/opencode#54477; thdxr: "development is focused on V2"). The last 1.x release
is v1.19.6 (2026-11-17). There is no official end-of-life date yet, but users will move
to 2.x, and with the framework as it is today every opencode agent launch fails on 2.x.

## Breakages measured against opencode 2.5.1 (2026-12-12)

Each item below was reproduced by running `/usr/bin/opencode` 2.5.1 (Arch package) under a
throwaway HOME/XDG sandbox, with `--standalone`.

1. **Agent launch fails — blocker.** `aitask_codeagent.sh` builds
   `opencode --model <cli_id> --prompt "/aitask-<op> …"` for pick, explain, qa, explore,
   sitrep, shadow, learn, work-report, trail and discuss (`get_model_flag` in
   `lib/agent_string.sh` returns `--model` for opencode). 2.x rejects it:
   `ERROR Unrecognized flag: --model in command opencode` (exit 1). In 2.x, `--model` /
   `--agent` exist only on `opencode run` and `opencode mini`; the root (TUI) command has
   only `--continue`, `--session`, `--prompt`, `--auto`, `--standalone` and `--server`.
   Upstream calls this a gap, not a policy: anomalyco/opencode#56218 (open; the
   maintainers' bot says "Maintainers will consider bringing them back"). A fix PR,
   #48163, adds `--model` to the root command; it went unreviewed and is now closed
   only because its author hit the open-PR limit.
2. **Model discovery fails.** `aitask_opencode_models.sh` runs `opencode models --verbose`,
   which 2.x rejects with `Unrecognized flag: --verbose in command opencode models`.
   2.x `opencode models` prints bare `provider/model` ids, without the per-model JSON
   metadata `process_model` parses. Find the replacement data source (the
   `opencode api` server routes / `GET /openapi.json` list the available endpoints)
   before changing the parser.
3. **Monitor palette pattern stale.** `monitor/prompt_patterns.py` `opencode_palette`
   (`Commands\s+esc\b`, consumed by `monitor/review_loop.py`) matched 0 times against a
   2.5.1 ctrl+p capture: the header now reads `Search commands … esc`.
4. **Unverified, probably stale:** `opencode_question`
   (`↑↓\s+select\s+enter\s+submit\s+esc\s+dismiss`) and `opencode_permission`
   (`Allow once\s+Allow always\s+Reject`), used by `lib/shadow_approval.py` and the
   monitor, were measured on 1.18.18. Re-measuring needs a live model turn that triggers
   each dialog. The TUI was redesigned in 2.x, so re-measure; do not assume.

## Still working on 2.5.1 (verified — no change needed)

- `seed/opencode_config.seed.json`'s v1 `"permission": {"bash": {…}}` map is accepted and
  converted on load into the 2.x `permissions` rule array (seen via `opencode debug config`).
  2.x does **not** rewrite the file, so `lib/allowlist_effective.py`'s
  `permission.bash` reader still sees it.
- Commands in `.opencode/commands/` are discovered: `/aitask-pick` appears in the TUI
  autocomplete, and `--prompt "/hello world"` expanded a test command's template.
- The pane's process name is still `opencode` (`pane_current_command`), so the argv0
  classification in `lib/agent_sessions.py` is unaffected.
- Resume: opencode is already `RESUME_UNSUPPORTED`, so nothing changes there.
- 1.x and 2.x share `~/.local/share/opencode/opencode.db`. 2.x adds its own tables
  (with a separate `migration` table) and 1.18.34 still lists its sessions afterwards.

**Not verified:** whether `.opencode/instructions.md` is loaded in a 2.x session, and
whether `.opencode/skills/<name>/SKILL.md` skills are visible to the agent at runtime.
`GET /api/skill` and `GET /api/command` returned empty lists even for a trivial control
project, so that probe is inconclusive; check inside a live session.

## Suggested approach (to be confirmed in planning)

- **Model selection on 2.x:** `OPENCODE_CONFIG_CONTENT='{"model":"provider/model"}' opencode --standalone --prompt …`
  — verified on 2.5.1: `debug config` shows it as an inline layer, and the TUI footer
  showed the chosen model. unsloth (unslothai/unsloth#13783, merged) and firstmate
  (kunchenguid/firstmate#7327) use the same approach. Caveat: in 2.x a shared background
  service owns configuration, so whether the env var takes effect *without*
  `--standalone` (when the TUI attaches to the shared service) is untested. One user
  reported no effect on 2.0.31 (#56218). Decide between `--standalone` (a private
  server per agent pane: memory, startup cost, and no shared sessions with the user's
  other clients) and the shared service. Also check how the review-loop / Enter-injection
  paths behave with either.
- **Version detection:** pick the 1.x or 2.x argv per installed version (for example, probe
  `opencode --help` for a root `--model` flag, as firstmate does, or parse `--version`).
  Keep it in one resolver shared by every launch path (see the "consumer resolvers
  enumerate every producer layout" rule). Re-check if upstream re-adds root `--model`
  (#48163 / #56218): prefer the flag again when present.
- 2.x model ids may carry a `#variant` suffix (`provider/model#variant`); check that
  `models_opencode.json` / `cli_id` handling tolerates it.
- **Docs:** user-facing website pages that describe installing or launching OpenCode should
  state which versions are supported.

## Reproduction notes

- Sandbox every 2.x probe:
  `HOME/XDG_CONFIG_HOME/XDG_DATA_HOME/XDG_STATE_HOME/XDG_CACHE_HOME=<scratch>` **and**
  `--standalone`. Without `--standalone`, even sandboxed help calls appear to reach a
  per-user background service that systemd starts with the *real* HOME, and that service
  migrates the real `opencode.db`.
- The 2.x TUI falls back to the free hosted model ("Big Pickle") when the configured
  model is unknown, so a submitted prompt goes out to the network. Use autocomplete /
  palette captures (no Enter) when no model call is wanted.
- The 2.x TUI shows a "What's new" dialog on first start; send Escape before typing.

## References

- https://anoma.ly/notes/opencode-2-0 (2.0 announcement: shared background service,
  new API, plugins rewritten; v1 plugins incompatible)
- https://opencode.ai/v2/docs/migrate-v1/
- https://github.com/anomalyco/opencode/issues/56218 , /issues/48163 , /issues/53728 ,
  /issues/61507 , /issues/54477
