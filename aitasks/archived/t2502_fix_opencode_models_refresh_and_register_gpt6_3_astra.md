---
priority: medium
risk_code_health: medium
risk_goal_achievement: medium
effort: low
depends: []
issue_type: bug
status: Done
labels: [codeagent, models, opencode]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2497
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-12 18:48
updated_at: 2026-12-15 10:48
completed_at: 2026-12-15 10:48
---

## Goal

1. Repair `.aitask-scripts/aitask_opencode_models.sh` for opencode v2.5.1.
2. Then register the OpenCode GPT-6.3 Astra variants, with their supersession edges.

t2497 registered GPT-6.3 Astra for **Codex only** (user decision during t2497 planning, 2026-12-12)
because the OpenCode refresh helper is broken.

## The defect (observed 2026-12-12, opencode v2.5.1)

`aitask_opencode_models.sh` discovers models with `opencode models --verbose`
(line 89, `verbose_output=$(opencode models --verbose ...)`; the header comment at line 4 says the same).
opencode v2.5.1 removed that flag:

```
$ opencode models --verbose
ERROR
  Unrecognized flag: --verbose in command opencode models
```

So `aitask_opencode_models.sh --dry-run` (and `--sync-seed`) dies with
`Error: Failed to run 'opencode models --verbose'`. Plain `opencode models` still works and lists ids.
`opencode models --help` on v2.5.1 shows only global flags (`--log-level`, `--print-logs`,
`--standalone`, `--server`, ...).

The script's `process_model` step parses the per-model verbose JSON (name, context length, provider)
to build each entry's `notes`, e.g. "GPT-6.2 Astra (1050k context, openai provider)". Find the
v2.5.1 replacement for that metadata (another subcommand or output format, the models.dev cache
opencode reads, or a `--format json` style flag) before rewriting the parser. Keep the t1919
contract: a refresh preserves usage counters and marks models that vanished as `unavailable`.
Check `tests/test_opencode_models_merge.sh` and `tests/test_opencode_models_reserved.sh`. Per
CLAUDE.md, a CLI major/behaviour change should also be checked against
`aidocs/framework/adding_a_new_codeagent.md` §24 (sites that depend on the CLI's runtime behaviour).

## Then: register GPT-6.3 Astra (OpenCode)

`opencode models` on 2026-12-12 listed exactly these 6.3 ids:
- `openai/gpt-6.3-astra`
- `openai/gpt-6.3-astra-fast`
- `opencode/gpt-6.3-astra`

(no `-ultrafast` or `-flex` 6.3 variant yet; re-check at implementation time).

Follow the t2333 precedent (plan `aiplans/archived/p2333_register_gpt6_2_sol_and_astra_models.md`,
steps 5-6):
1. `./.aitask-scripts/aitask_opencode_models.sh --sync-seed` (full refresh, writes metadata + seed
   `models_opencode.json`). Review the extra, unrelated additions and status flips with the user.
2. Within-variant supersession edges (`aitask_add_model.sh record-supersession --agent opencode`):
   - `openai_gpt_6_2_astra` -> `openai_gpt_6_3_astra`
   - `openai_gpt_6_2_astra_fast` -> `openai_gpt_6_3_astra_fast`
   - `opencode_gpt_6_2_astra` -> `opencode_gpt_6_3_astra`
   - plus `_ultrafast` only if a 6.3 ultrafast id has appeared.
3. Verify seed/metadata name-set parity, that the supersessions JSON parses, and the upgrade report
   (`python3 .aitask-scripts/aitask_model_supersession.py check --root <scratch project> --porcelain`
   with an opencode Astra default, plus a negative control without the 6.3 entries), as done in t2497.

## Commits

Code (script fix + `seed/models_opencode.json` + `.aitask-scripts/lib/model_supersessions.json`) with
`git commit -- <paths>`; `aitasks/metadata/models_opencode.json` via `aitask_task_commit.sh`.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2342** id=2026-12-14T15:36:47Z.8169bd86a69536f39499244f from=t2342 from_verified=yes at=2026-12-14T15:36:47Z base=b505c740cccb060bc5300c59c6956b4867c3d41a base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2342, which landed `aitask_opencode_models.sh` changes in b505c740c. These claims are tree-relative: check them against the tree you plan on.
> | 
> | - The script now sources `lib/python_resolve.sh` at startup. Any fixture that copies the script must also copy that lib, or it fails with "No such file". All three `test_opencode_models_*` fixtures and `tests/lib/test_scaffold.sh` already do.
> | - A new step, `move_stats_history`, runs after both guards and the `--dry-run` exit, before `ait_cas_rewrite`. When a discovered model's derived name is missing from the registry and a row holds its cli_id under another name, the step moves that row's aitask-stats history to the new name. It uses `aitask_model_stats.py rename-model`. The guards and the rename tuples read one registry snapshot (`REG_SNAPSHOT`); `render_refresh` re-checks the tuples at the swap.
> | - If your parser rewrite changes how names are derived from a cli_id (`convert_to_model_name`), every existing row becomes a rename, and the refresh will move its history. That may be correct, but it is visible: `--dry-run` prints `[RENAME]` lines.
> | - The new `tests/test_opencode_models_history.sh` pins this behaviour (H1–H18). Run it alongside the merge and reserved tests.
> | - The merge and reserved tests now pin `TASK_DIR=aitasks` in `run_refresh` and check an outside-sentinel registry. That was the second defect t2342 fixed, so the item in your task to "check" those tests may already be partly covered.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-14T16:54:04Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-15T08:43:34Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-15T08:48:33Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:ed21eeb14ede67c1

> **✅ gate:risk_evaluated** run=2026-12-15T08:48:33Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2502/risk_evaluated_2026-12-15T08:48:33Z-risk_evaluated-a1.log`
