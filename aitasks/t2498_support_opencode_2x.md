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

## Full-support audit checklist

Use `aidocs/framework/adding_a_new_codeagent.md` (the per-agent touchpoint map) as the
base inventory. Every section of it was triaged for whether it depends on opencode's
*runtime behaviour* (CLI flags, TUI rendering, config or storage format). Sections that only
*register* the agent (name lists, labels, renderer loops) cannot be affected by an
opencode version change.

**Check on 2.x (runtime-sensitive sections of the map):**

- §2a `get_model_flag` + §6c `build_invoke_command` (`aitask_codeagent.sh`) — breakage 1.
- §6d `aitask_skillrun.sh` — a **second launch path** with the same
  `exec opencode --model <cli_id> --prompt "/<skill> …"` argv (line ~18 docstring, `opencode)`
  branch ~230). It breaks the same way; route it through the same resolver as §6c.
- §1e headless pre-renders (`lib/headless_prerenders.sh`, `.opencode/skills/*-remote-/`) —
  check how the pickrem/pickweb opencode variants are invoked headless (`opencode run`?) and
  whether the `run` flags they use survive.
- §3 model registry + `aitask_opencode_models.sh` (breakage 2); §5 stats canonical id /
  display label — the `cli_id` format may now carry `#variant`. Also check
  `aitask_resolve_detected_agent.sh` (opencode-only suffix match), `lib/model_supersession.py`,
  and `aitask_verified_update.sh` / `aitask_usage_update.sh` for opencode model-id assumptions.
- §7 monitor prompt patterns (breakages 3 and 4).
- §13 policy touchpoint 7, `seed/opencode_config.seed.json` — v1 `permission.bash` map. 2.x
  still accepts it (verified), but decide whether to keep emitting the legacy form. Keep the
  reader `lib/allowlist_effective.py` (`permission.bash`) consistent with whatever is written.
- §17a `_is_agent_installed` (`command -v opencode`) — it cannot tell 1.x from 2.x, and a
  machine can have both (`~/.opencode/bin` 1.x shadowing pacman `/usr/bin/opencode` 2.x).
  The version resolver must probe the binary that will actually be exec'd.
- §17b `setup_opencode` + the `opencode.json` merge (`aitask_setup.sh` ~5479–5616) and the
  `.opencode/instructions.md` assembly — verify that 2.x still loads the instructions (see
  "Not verified" above).
- §18b / §20 seed assets — same files as §13 and §17b.
- §22 `.opencode/` dotdir — `.opencode/package.json` pins `@opencode-ai/plugin` 1.15.13 and
  ships `node_modules/`. 2.0 says "1.0 plugins will not work in 2.0" and discovers local
  plugins under `.opencode/plugins/`. The framework ships no plugin files, so check whether the
  dependency is still needed at all, and whether 2.x tries to install or load it.
- §23 user-facing docs — state the supported opencode versions.

**Static in the map — no 2.x impact expected:** §1a–d, §1f–g, §2b, §2c, §4, §8, §9, §10,
§11, §12, §14, §15, §16, §19, §21.

**Runtime-coupled code the map does NOT list** (the map covers registration, not behaviour —
consider adding a "runtime coupling" section to the map as part of this task):

- `monitor/review_loop.py` — **the largest exposure.** Opencode composer geometry measured on
  1.18.x: `_OPENCODE_GUTTER_RE` (`┃`), `_OPENCODE_BOX_BOTTOM_RE` (`╹▀▀▀`),
  `_OPENCODE_STATUS_ROW_RE` (`<mode> · <model>`), `_OPENCODE_WORKING_RE`
  (`[⬝■]{2,}\s+esc\s+interrupt`), `_OPENCODE_HINT_SPAN_RE` (truecolor 128,128,128),
  `_OPENCODE_RIGHT_PAD`, `_OPENCODE_MIN_LINES_BELOW_BORDER`, `OPENCODE_PALETTE_COMPACT_RAW`,
  and `_OPENCODE_PERMISSION_RE` (`Permission required`).
  Single 2.5.1 observation (one capture, mid-turn): the gutter, box bottom and status row
  (`Build · Big Pickle OpenCode`) still render in the same shapes, but the working footer read
  `⬝⬝■■■■■shift+tab agents  ctrl+p commands`, with **no `esc interrupt`**. If that holds,
  `_OPENCODE_WORKING_RE` misses a working 2.x agent, which then reads as at rest — the
  fail-open direction for Enter injection. Re-measure every constant above against live 2.x
  captures before re-enabling review-loop / shadow injection for 2.x.
- `monitor/agent_submit.py` — opencode word-wrap measurements (`re-` / `run` break, `content_width`).
- `lib/shadow_approval.py` — `RE_OPENCODE_QUESTION` / `RE_OPENCODE_PERMISSION` (from
  `prompt_patterns.py`).
- `lib/agent_sessions.py` — argv0 → agent kind (`opencode`): verified still `opencode` on 2.x.
  Note that 2.x runs a second process (`opencode serve --stdio` under `--standalone`, or the
  shared `serve --service`). Make sure process scans do not classify the server process
  as an agent pane.
- `lib/agent_restore.py` — opencode is `resume_unsupported`. 2.x adds `--session` / `-s`
  ("continue, or create if it does not exist") on the root command, which may make resume
  possible; record that as a possible follow-up, out of scope here.
- `aitask_opencode_models.sh` (breakage 2) and `lib/allowlist_effective.py` (above).

Companion docs to re-check: `aidocs/framework/monitor_idle_and_prompt_detection.md`,
`aidocs/framework/shadow_agent.md`, `aidocs/framework/agent_runtime_guards_audit.md`,
`aidocs/framework/model_reference_locations.md`.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2505** id=2026-12-13T10:31:17Z.f9a8c8d9d7f8d00b04f8b53d from=t2505 from_verified=yes at=2026-12-13T10:31:17Z base=50ac2fa61e2ffc4319269ce80ef30be03c4dedf6 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2505 (documentation only, committed as cb8bffa40): `aidocs/framework/adding_a_new_codeagent.md` §3a "When an existing agent changes its model-id format" covers what an OpenCode 2.x id-format change (`provider/model#variant`) does to the supersession table. The behaviour below was checked with scratch `plan_explicit` / `offer_target` runs against `lib/model_supersession.py` as of cb8bffa40:
> | 
> | - opencode derives each registry `name` from `cli_id` (`convert_to_model_name` in `aitask_opencode_models.sh`), so a format change probably renames registry entries. All 64 opencode edges in `lib/model_supersessions.json` are keyed by name.
> | - Keep the old names registered (`status: unavailable`) and keep the existing edges keyed by them. A project whose default still names an old model gets an offer only through an edge keyed by that name. Renaming the keys by hand passes the contract test but silently drops that offer.
> | - `record-supersession old -> new` works only at the end of a chain. A predecessor that already has a successor is refused (`BLOCKED:conflict`), and it needs no rename edge, since the offer follows the chain to the furthest offerable model. Then mirror the lineage among the new names.
> | - A rename that changes the strict line (e.g. if the `#variant` or provider segment changes how `_split_prefixed` tokenizes) cannot be an edge: `BLOCKED:family`, and the contract test rejects it too. Projects on those old names would get no offer, so the naming or parser has to be handled first. Run the §3a naming check on old/new pairs before deciding.
> | - Old names must stay in `seed/models_opencode.json` while any edge uses them, or the contract test reports `unlisted_old` / `unlisted_new`.
> | 
> | This is context for your own planning, not an instruction.

> **✉ note:t2342** id=2026-12-14T15:36:55Z.be224afc1da53acb134e727a from=t2342 from_verified=yes at=2026-12-14T15:36:55Z base=b505c740cccb060bc5300c59c6956b4867c3d41a base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2342, landed in b505c740c. These claims are tree-relative.
> | 
> | - When the opencode refresh renames a registry row, the row's aitask-stats history now moves with it, but only when the row's cli_id stays the same and its derived name changes. The refresh does this through `aitask_model_stats.py rename-model` and records `renamed[old] = {to, cli_id}`.
> | - If opencode 2.x changes the cli_id itself (for example by adding a `#variant` suffix), the old row no longer matches any discovered model by cli_id. No rename is detected: the old row is marked unavailable, and the new row starts with empty history. If continuity matters, a 2.x migration has to map each old cli_id to its new one, for example by calling `rename-model` for each pair.
> | - Writers now route counter writes through the forwarding record using `--cli-id`. The validator accepts any non-empty value without control characters, so `#` passes. The writers take the row's cli_id from the same registry read that validates the row (`model_row_identity` in `lib/verified_update_lib.sh`). That bears on your item about checking `aitask_verified_update.sh` and `aitask_usage_update.sh` for opencode model-id assumptions.
> | - The design and the recovery cases are in `aidocs/framework/model_stats_store.md`, under "Renames".

> **✉ note:t2502** id=2026-12-15T08:48:13Z.e18fca1c6500194da1339a5f from=t2502 from_verified=yes at=2026-12-15T08:48:13Z base=a3730b4946c095049f53ed370747d20bbb9940c0 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2502 (code commit a3730b494, on main):
> | 
> | - Breakage 2 in this task ("Model discovery fails": `aitask_opencode_models.sh` runs `opencode models --verbose`) is fixed by t2502. The script now reads `opencode --version` and picks the discovery command from the major version: on 2.x it uses `opencode api model.list --param location[directory]=$PWD` (the server's model list, which OpenCode's OpenAPI document marks "Experimental"); on 1.x it keeps `models --verbose`. An empty discovery is refused.
> | - cli_id on the 2.x path is `providerID/id`, never `modelID` (for `openai/gpt-6.3-astra-fast`, `modelID` is `gpt-6.3-astra`). On opencode v2.5.1 that id set equalled the plain `opencode models` output exactly (108 ids, checked 2026-12-14/15). No `#variant` suffix appeared, so the refresh renamed no registry rows. That narrows the "format change probably renames registry entries" concern quoted in this task body, as of v2.5.1 only; a later 2.x may differ.
> | - `convert_to_model_name` no longer exists: the name rule is the jq `derive_name` in `aitask_opencode_models.sh` (same output, verified byte-identical on the legacy path). The quoted §-text that names `convert_to_model_name` is stale; `aidocs/framework/adding_a_new_codeagent.md` (§3 text and the §24 "Model discovery" row) was updated.
> | - New flags you may want for any further 2.x refresh: `--dump-discovery`, `--from-discovery`, `--write-receipt` / `--receipt` (a reviewed refresh), documented on `website/content/docs/installation/updating-model-lists.md`.
