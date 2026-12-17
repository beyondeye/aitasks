---
priority: medium
issue_type: feature
status: Implementing
---

# t900 Export publication

## Goal

Publish the nightly data export to `exports/latest.csv`, which other
processes read at any time.

## Acceptance

- Readers always see a complete old or a complete new export, even if the
  exporting process crashes mid-write.
- A 1 GiB export should finish within 30 seconds.

## Environment

Local filesystem with atomic same-directory rename.
