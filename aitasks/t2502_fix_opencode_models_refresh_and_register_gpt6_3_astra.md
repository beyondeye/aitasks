---
priority: medium
effort: low
depends: []
issue_type: bug
status: Implementing
labels: [codeagent, models, opencode]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2497
followup_kind: upstream_defect
created_at: 2026-12-12 18:48
updated_at: 2026-12-14 11:21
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
