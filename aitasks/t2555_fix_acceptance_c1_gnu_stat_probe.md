---
priority: medium-low
effort: low
depends: []
issue_type: test
status: Ready
labels: [frozen_agents]
anchor: 2462
followup_kind: upstream_defect
created_at: 2026-12-16 12:00
updated_at: 2026-12-16 12:00
---

## Problem

`tests/test_frozen_agents_acceptance.sh` probe C1 (the capture files' 0600
at-rest mode, around lines 507-512) can never pass on GNU/Linux:

```bash
"$(stat -f '%OLp' "$f" 2>/dev/null || stat -c '%a' "$f" 2>/dev/null)"
```

GNU coreutils (measured on 9.12) reads `-f` as "file system status": it treats
`'%OLp'` as a file operand, prints the filesystem block for `$f`, and exits 1.
The `||` fallback then APPENDS `600`, so the captured string is the filesystem
block plus `600` and never equals `600`. Present since t1705_8 (80d5ea532).

Found while running the suite for t2495's live regression sweep: together with
the load-sensitive pause-seam probes, it makes a fully green acceptance run
impossible on Linux.

## Fix

Probe the GNU form first (`stat -c '%a'`) and fall back to BSD
(`stat -f '%Lp'`), or use one helper that tests which form this `stat`
accepts and reads only that form's output. Check
`aidocs/framework/shell_conventions.md` / `sed_macos_issues.md` for an
existing portable file-mode helper before adding one. Grep `tests/` for the
same `stat -f … || stat -c …` pattern and fix every occurrence.

## Verification

- Run probe C1 on Linux: it passes for a 0600 file and fails for a 0644 one
  (negative control).
- If a macOS runner is available, the BSD branch also passes.
