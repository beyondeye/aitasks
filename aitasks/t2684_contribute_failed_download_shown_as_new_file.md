---
priority: medium
effort: low
depends: [2403_3]
issue_type: bug
status: Ready
labels: [contribution]
gates: [risk_evaluated]
anchor: 2258
followup_kind: upstream_defect
created_at: 2026-12-29 15:45
updated_at: 2026-12-29 15:45
---

## Origin

Found while planning t2403 (contribution defects).

## Upstream defect

- `.aitask-scripts/aitask_contribute.sh` (`fetch_upstream_file`, used by `list_changed_files` and
  `generate_diff`) — in a downstream project each local file is compared with a downloaded upstream
  copy. The download ends in `|| true`, so every failure (no network, rate limit, no access)
  becomes empty content, and empty content means "new file". The contribution then lists unchanged
  files as changed, and the issue shows whole files as additions.

Read from the code, not run against a real network failure.

## Relation to t2403_3

t2403_3 refuses upstream hosts that the download code does not support, and makes `--list-changes`
work in downstream projects. It does not tell a failed download from a missing file.

## Suggested fix

Tell "the file does not exist upstream" (a definite 404 from the platform) from every other
failure. Only the first means "new file". On any other failure stop, name the file and publish
nothing. An existing but empty upstream file is also not a new file. The download functions are in
`.aitask-scripts/lib/repo_fetch.sh`; check its other callers before changing their return codes.

## Verification

Stubbed downloads: 404, network error, access error, empty upstream file. Only 404 gives a
new-file diff.
