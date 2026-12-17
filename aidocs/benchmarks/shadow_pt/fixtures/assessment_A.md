Targeted review — t900, plan A, source: draft file plans/export.md (mutable), SHA-256 6a5677ea43c73f2b087d11a1abead90e6ff9584be9e00f34fec205747db61148.

Goal: readers always see a complete old or new export, even on a crash; a 1 GiB export should finish within 30 seconds.

Protected requirements:
- Complete old-or-new publication on a process crash (acceptance) — covered: plan A writes and syncs a temporary file beside the destination, then renames it atomically, and tests a crash halfway through writing.

Criteria (user's order): 1. crash recovery, 2. speed.

| Criterion | Judgment | Evidence |
| --- | --- | --- |
| Recovery. Good: a mid-write crash leaves the old file readable. Poor: readers can see a prefix. | **Strong** | Temporary file beside the destination, synced, then renamed atomically; a mid-write crash test is planned. The extra file and rename cost temporary space. |
| Speed. Good: a representative 1 GiB run completes within 30 s. Poor: it exceeds that. | **Unknown** | A timing of a 1 GiB export is proposed; there is no result. |
