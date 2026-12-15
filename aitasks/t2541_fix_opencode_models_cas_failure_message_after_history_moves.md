---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [codeagent, models, opencode]
gates: [risk_evaluated]
anchor: 2497
followup_kind: upstream_defect
created_at: 2026-12-15 10:44
updated_at: 2026-12-15 10:44
---

## Origin

Spawned from t2502 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_opencode_models.sh:1285-1288` — the CAS-exhaustion and CAS-failure messages after `move_stats_history` say "Nothing was written" even when `MOVED_RENAMES` is non-empty (aitask-stats history already moved); only the guard path (`GUARD_MSG` / `final_rename_message`) distinguishes this case (pre-existing from t2342).

## Diagnostic context

While adding t2502's receipt-based late refusal inside `render_refresh`, the refusal message was split on `MOVED_RENAMES` (the H16 distinction from t2342): with recorded moves it lists them via `earlier_rows_sentence` and never says "nothing was written". The two other failure exits of the same `ait_cas_rewrite` call do not make that split:

- `cas_rc == 2` (the registry kept changing for `MAX_SWAP_ATTEMPTS` attempts) → "… Nothing was written; re-run."
- any other non-zero `cas_rc` → "Failed to write $METADATA_FILE. Nothing was written."

Both run after `move_stats_history`, so when a cli_id-keyed rename moved aitask-stats history first, the claim is false: the history is already under the new name, and the next refresh finishes the rename (`aidocs/framework/model_stats_store.md`, "Renames").

## Suggested fix

When `MOVED_RENAMES` is non-empty, use the same wording as the guard path: say the registry was not swapped, list the recorded tuples with `earlier_rows_sentence`, and point at the re-run. Add a test next to H16/H20 in `tests/test_opencode_models_history.sh` (e.g. a CAS hook that keeps changing the registry so the swap exhausts its attempts after a move).
