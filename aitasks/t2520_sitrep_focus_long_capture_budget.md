---
priority: low
effort: medium
depends: []
issue_type: enhancement
status: Ready
labels: [sitrep]
gates: [risk_evaluated]
anchor: 2416
followup_kind: risk_mitigation
created_at: 2026-12-13 21:46
updated_at: 2026-12-13 21:46
---

## Origin

Risk-mitigation ("after") follow-up for t2416_2, created at Step 8d after implementation landed.

## Risk addressed

goal-achievement very long captures — "A very long capture (up to 50000 padded lines) may not fit in one session's context even with the confirmation and running findings list · severity: medium · → mitigation: sitrep_focus_long_capture_budget"

## Goal

The sitrep skill's `>a <agent>` capability (t2416_2) reads one frozen agent's whole capture through `ait sitrep focus read`, in chunks of 24576 bytes. It keeps a running findings list, and above 256 KiB it asks before reading. A capture near the frozen-capture ceiling (tens of thousands of padded lines) can still exhaust one agent session's context before the batch is proposed.

1. Measure real capture sizes: the distribution of bytes and lines across frozen records in `$AITASKS_FROZEN_DIR`, and how much of each is trailing-space padding versus text.
2. Decide on a fix, and record the decision with the measurements. The candidates:
   - a findings-first chunked mode, in which the agent writes its findings per chunk into a durable scratch list so the session can be compacted between chunks;
   - a whitespace-trimmed `focus read` that strips trailing padding before byte budgeting while keeping exact line/segment coordinates for the span walk and for coverage;
   - a documented size above which `>a` refuses and recommends another route.
3. Implement the chosen option in the helper and/or the skill text, and extend `tests/test_sitrep_skill_contract.sh` section g and `tests/test_sitrep_focus.py` accordingly. The `>a` span-walk and coverage contract must stay intact: `complete` still requires every line covered.
