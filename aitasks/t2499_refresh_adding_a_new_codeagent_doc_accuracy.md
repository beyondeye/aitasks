---
priority: medium
effort: medium
depends: []
issue_type: documentation
status: Ready
labels: [codeagent, documentation]
created_at: 2026-12-12 18:31
updated_at: 2026-12-12 18:31
---

Accuracy pass over aidocs/framework/adding_a_new_codeagent.md: verify every file path, function/array name, quoted snippet, line hint, touchpoint list, seed/test/doc reference against current code and fix what is stale; add the runtime-coupling surfaces the map does not list (monitor composer geometry in monitor/review_loop.py, monitor/agent_submit.py, lib/shadow_approval.py, model discovery, permission readers) found while auditing opencode 2.x support (t2498). Scope is correctness only — no reorganization: the section order, the website wrapper page and the agy-grounded restructure stay with t835_6, which keeps its scope. Section numbering is preserved so references in archived plans still resolve.
