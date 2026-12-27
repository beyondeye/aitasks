---
priority: low
effort: medium
depends: []
issue_type: enhancement
status: Ready
labels: [monitor, task_workflow]
gates: [risk_evaluated]
anchor: 2414
created_at: 2026-12-07 10:16
updated_at: 2026-12-07 10:16
---

## Goal

`ait ls`: validate every task file's frontmatter and surface malformed files.

## Background

t2426 made a malformed task file affect only itself in the dependency scan (`dep_resolution.scan`). Its guarantee is deliberately narrow (t2426 plan §5): `classify_text` keeps its `may_have_depends` prefilter, so the scan parses only files whose text has a `depends:` line.

- A file **the prefilter selects** whose frontmatter is malformed, truncated or missing becomes one `UNVERIFIED` row, and the scan still ends with `SCAN_OK`.
- A malformed **dependency target** is UNRESOLVABLE for its dependents.
- A malformed file **without** a `depends:` line is never parsed, and `ait ls` lists it by its other fields as before. For example, a Ready task with broken `labels:` stays Ready.

Evidence, t2426's probe shape (c): a Ready `t5_e.md` with `labels: [x` and no `depends`, next to a clean `t6`. `python3 .aitask-scripts/lib/dep_resolution.py scan <tree>/aitasks` printed only `SCAN_OK` (no row for t5), and `ait ls` showed `t5_e.md [Status: Ready, ...]`. The archived plan `aiplans/archived/p2426_monitor_sibling_lookup_skip_undecodable_child.md` holds the full probe output under "Post-phase mitigation evidence".

## What to decide

- Whether `ait ls` should parse every task file so that any malformed frontmatter is surfaced (for example as an `[unverified]` or `[malformed]` marker), not only files with `depends:`.
- The cost: the prefilter exists to amortize the scan (t1472). Measure a full parse on a large task tree against the prefiltered scan before choosing, or find a cheaper check (for example, validating only files whose mtime/size changed since a cached pass).
- Reuse `dep_resolution.parse_frontmatter_checked` / `FrontmatterError` (which uses `task_yaml.parse_frontmatter(require_mapping=True)`), so "malformed" means the same thing as in the monitor and the scan.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2525_5** id=2026-12-27T07:04:10Z.3f75cbad9261fa50c1fc7fc9 from=t2525_5 from_verified=yes at=2026-12-27T07:04:10Z base=648c0b2556c80b89d84762289ecf1534cac23811 base_branch=main dirty=yes host=omg16
>
> | The scan skips more than files without a `depends:` line. `may_have_depends` in `lib/dep_resolution.py` (line 221) also skips an explicit empty `depends: []`, and that is the common case: 528 of the 897 open task files were skipped on 2026-12-27, and all 897 have the line.
> | 
> | So a file with broken `labels:` and `depends: []` is not checked either, and the task's sentence about files "without a `depends:` line" describes only the smaller part.
> | 
> | For the cost question: the docstring there gives about 0.55 ms per file for a full parse. For the skipped files that would be roughly 0.3 s; measure it before relying on it.
