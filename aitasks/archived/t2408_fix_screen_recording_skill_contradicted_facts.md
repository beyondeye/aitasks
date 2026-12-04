---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [documentation, doc_quality]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2258
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-01 17:55
updated_at: 2026-12-04 10:26
completed_at: 2026-12-04 10:26
---

## Origin

Spawned from t2258_13 (Screen Recordings workflow docs audit) during Step 8b review.

## Upstream defect

- `.claude/skills/aitask-screen-recording/SKILL.md:134-159` — still states facts the code contradicts: "Single-frame changes are listed as cuts" (a cut is a segment with fewer than `--min-frames` (2) changed frames; a segment starting the video is never a cut, video_prep.py:1719-1729), "Overshoot reads above 1" for any signal (only the edge signal `p_edge` does, vp_core.py:794-806), grow/shrink as "centred scaling" (both edges move, no centring required, vp_core.py:808-827), fade/blend "Exact for fades" (unsupported by the code), and visible duration "from the first changed frame to the settled frame" (it starts one frame interval before the first changed frame, D = B − A + F, vp_core.py:1185). The Codex/OpenCode ports (`.agents/skills/`, `.opencode/skills/`) carry the same text.
- `.aitask-scripts/screen_recording/video_prep.py:47` — `SHEET_MAX_EDGE = 1600` is commented "keeps a sheet under Claude's per-image downscale limit", but the standard tier's limit is 1568 px / 1568 tokens (`vp_core.py:26`): a measured `bug` sheet of a 1080×2400 recording was 1376×1600 ≈ 2900 tokens, so it is downscaled on the standard tier. The skill source repeats the claim ("sized to stay under the image downscale limit", SKILL.md ~:63-70), says a single frame costs "roughly as much as a sheet" (a saved `bug` frame of that recording was 450×1000 ≈ 612 tokens), and says the summary estimates the sheets' cost for every mode (only the `bug` and `sheet` summaries do, video_prep.py:1570, 2323; `anim` prints none).
- `website/content/docs/skills/aitask-screen-recording.md:137,432` (pre-existing) — untimed images are "labelled by index only", while line two of their label reads `no time in name` (video_prep.py:2221).

## Diagnostic context

t2258_13 restructured the nine Screen Recordings workflow pages and moved their behaviour detail to the skill page and a new `development/screen-recording-analysis.md`. Every moved fact was checked against the code; the formal evidence rounds reproduced runs with `tests/screen_recording_synth.py` and a 1080×2400 synthetic clip. The site pages were corrected (the skill page's own cost sentences included); the skill source, its ports and the code comment were out of scope for a docs task. The archived plan `aiplans/archived/p2258/p2258_13_audit_workflows_screen_recordings.md` lists every correction with evidence ("Moved-fact table", "Final Implementation Notes").

## Suggested fix

Align the skill source (Claude Code first, then suggest port tasks for `.agents/` and `.opencode/` per CLAUDE.md) with the corrected site pages; decide whether `SHEET_MAX_EDGE` should drop to 1568 (and the token budget) or the comment should change; fix the skill page's "labelled by index only" wording.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-03T07:58:04Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-04T07:52:35Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-04T08:26:18Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:861ca8faa5cf31f0

> **✅ gate:risk_evaluated** run=2026-12-04T08:26:18Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2408/risk_evaluated_2026-12-04T08:26:18Z-risk_evaluated-a1.log`
