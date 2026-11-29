---
priority: medium
effort: medium
depends: []
issue_type: bug
status: Implementing
labels: [documentation, doc_quality]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2258
followup_kind: upstream_defect
created_at: 2026-11-29 16:58
updated_at: 2026-11-29 17:09
---

## Origin
Spawned from t2258_11 during Step 8b review.

## Upstream defect
- `.claude/skills/task-workflow/manual-verification.md:122,161` — the loop's "current item" is the lowest-numbered pending item, but :272 says deferred items wait for the carry-over checkpoint; the two rules contradict for a deferred item.
- `.claude/skills/task-workflow/manual-verification.md:237` — says the run record "appends", while `auto-verification.md:122-133` writes it with the Write tool.
- `.claude/skills/task-workflow/manual-verification.md:258,281` — pause skips the commit of annotated states, and "only this user can resume" is inaccurate (another user is asked to take the lock over).
- `.aitask-scripts/aitask_archive.sh:945` — the carry-over task keeps the `DEFER` suffix on carried items.
- `.claude/skills/task-workflow/planning.md:343` — a single-child split gets no manual-verification offer.
- `.aitask-scripts/aitask_verification_parse.py:33` — `SECTION_RE` also matches a prose `## Verification` heading.
- `.claude/skills/task-workflow/SKILL.md:666` — promises forced re-verification under `use_current`, which only happens under `plan_preference: verify`.
- `.aitask-scripts/lib/profile_editor.py:405-410` — shadow tier help is wrong about the default profile (no mapping falls back to `default`).
- `.claude/skills/task-workflow/profiles.md:45` — lists old `qa_tier` values (quick/standard/exhaustive instead of q/s/e).
- `.aitask-scripts/lib/profile_editor.py:311` — the `review_default_modes` example is inaccurate.
- `.claude/skills/aitask-qa/change-analysis.md:52` — its source-extension list is inaccurate (found by the qa-page review).
- `.aitask-scripts/aitask_explain_extract_raw_data.sh:338-339` — help text's `dir_key` example is wrong.
- `.aitask-scripts/settings/settings_app.py:388,399` — help mentions only minimonitor's `e`.
- `.claude/skills/aitask-shadow/impl-challenge.md:323` — "Nothing routes to Quick" is inaccurate (found by the shadow-page review).
- `.aitask-scripts/monitor/monitor_shared.py:4507-4513` — docstring does not match the code (found by the picker-section review).
- `aidocs/framework/skill_authoring_conventions.md:160` — still cites the retired `profile.risk_evaluation`.
- `aitasks/metadata/task-format.md:62` / `.claude/skills/task-workflow/SKILL.md:148` — the manual-verification staleness pre-check is described but not wired.

## Diagnostic context
t2258_11 audited the Review & Quality workflow pages (shadow-agent, manual-verification, upstream-defect-followup, qa-testing, explain, risk-evaluation, code-review) and verified every moved fact against the code. 148 claims on the old pages turned out stale and were corrected on the website; while tracing them, reviewers found the procedure, help-text and docstring defects above in the framework sources the pages describe. The website now documents the current behaviour (for the deferred-items loop: the intent, i.e. the lowest-numbered pending item, with deferred items waiting for the carry-over checkpoint). See the archived plan `aiplans/archived/p2258/p2258_11_audit_workflows_review_quality.md` (Final Implementation Notes, Moved-fact table) for the evidence per item.

## Suggested fix
Most items are one-line text fixes in skill procedures, help strings or docstrings; re-check each line first, since the line numbers date from 2026-11-29. Three need a behaviour decision: the deferred-item loop rule (manual-verification.md), the carry-over `DEFER` suffix (aitask_archive.sh), and whether to wire or remove the staleness pre-check. After any `.md.j2` or procedure edit, regenerate goldens per `aidocs/framework/skill_authoring_conventions.md`.
