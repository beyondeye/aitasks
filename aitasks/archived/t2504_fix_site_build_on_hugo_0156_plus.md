---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [documentation]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2499
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-12 23:42
updated_at: 2026-12-13 12:28
completed_at: 2026-12-13 12:28
---

## Origin
Spawned from t2499 during Step 8b review.

## Upstream defect
- `website/hugo.toml:22 — offlineSearch = true makes the site build fail on Hugo >= 0.156: Docsy v0.14.3 assets/json/offline-search-index.json uses the removed .Site.AllPages, while CLAUDE.md states only a lower bound (>=0.155.3)`
- `website/check_links.py:84-85 — the CTL_EXTRACT_HREF self-control expects a relative href that Hugo >= 0.156 rewrites to root-relative, so on newer Hugo the sweep reports SWEEP: FAILED even with 0 broken links`

## Diagnostic context
From t2499's Final Implementation Notes ("Issues encountered"): the local Hugo is 0.172. `hugo build --gc --minify` in `website/` fails with "ERROR deprecated: .Site.AllPages was deprecated in Hugo v0.156.0 and subsequently removed" from Docsy's offline-search template, so `check_links.py --build` fails too. A build with a scratch config override (`[params] offlineSearch = false` passed as `--config hugo.toml,<override>`) succeeds, and `check_links.py --public <dir>` over it resolves 53,268 links with 0 broken. Its self-controls still fail, because Hugo 0.172 renders the control link as `/docs/tuis/board/how-to/#how-to-mark-tasks` (root-relative), not `how-to/#how-to-mark-tasks`. CI is unaffected: `.github/workflows/hugo.yml:71` pins Hugo 0.155.3.

## Suggested fix
Either pin an upper bound (CLAUDE.md, `website/README.md`, and a version check in `serve.sh` / `check_links.py --build`), or upgrade Docsy to a release whose offline search no longer uses `.Site.AllPages`. Then make the `CTL_EXTRACT_HREF` control accept both the relative and the root-relative form.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-13T07:05:26Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-13T09:59:08Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-13T10:28:55Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:dbfcee48b79b6015

> **✅ gate:risk_evaluated** run=2026-12-13T10:28:55Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2504/risk_evaluated_2026-12-13T10:28:55Z-risk_evaluated-a1.log`
