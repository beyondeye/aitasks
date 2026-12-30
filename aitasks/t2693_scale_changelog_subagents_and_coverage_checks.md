---
priority: medium
effort: high
depends: []
issue_type: enhancement
status: Ready
labels: [aitask_changelog, claudeskills, performance]
gates: [risk_evaluated]
anchor: 2258
created_at: 2026-12-30 17:48
updated_at: 2026-12-30 17:48
---

## Problem and goal

On releases with 60–90 tasks the user has seen missing or inaccurate changelog entries as the agent runs out of context. Follow-up to t2403_1. Keep its release selection, sync safeguards, review decisions and path-scoped commits. Coordinate with t2353 on exported changes and identities. This task concerns /aitask-changelog, not a rewrite of /aitask-docs-gap.

For v0.45.0..v0.46.0 the 66 task IDs in commit subjects matched 66 local plans containing about 1.64 million characters. All 66 IDs appear in that published entry, so this is a useful scale fixture, not proof of omissions on that release. CHANGELOG.md and CHANGELOG_HUMANIZED.md add about 525 KB together. The current skill loads all plans and tells the agent to read existing files before insertion.

## Deliver a bounded changelog workflow

- Start with .claude/skills/aitask-changelog/SKILL.md and .aitask-scripts/aitask_changelog.sh. Gather once against a fixed release base and tip. Store the detailed output locally, outside the model conversation. Hand the coordinator a compact inventory of stable IDs, categories and evidence locations. Keep the existing public gather interface compatible. Preserve child IDs and source identity, and the no-task/raw-commit path.
- Use isolated summarizers where the agent supports delegation. Group work by estimated input size with a concurrency limit. Start with about eight typical tasks per batch and three workers, then measure and tune. Give a large plan its own bounded treatment. Start with final implementation notes and commits, reading relevant plan sections for ambiguity. Distinguish shipped results from proposed work. Only the coordinator handles user questions, file edits and commits.
- Return one short user-facing summary per item, with its ID, heading/category and evidence pointers. Flag uncertain claims and missing evidence for review. Cache batch results locally against the release range and input identity so retries only redo missing, invalid or stale work. For runtimes without subagents, support a bounded serial path with checkpoints. Avoid accumulating previous batches of raw text in the same conversation.
- Have a script reconcile the expected IDs with the actual rendered formal entry before review and after edits. Catch missing, duplicate and unexpected IDs, and report intentional omissions separately (manual verification, already covered under the chosen overlap policy, user-directed exclusions). Repair or explicitly resolve discrepancies before saving. Show a short coverage count. Check accuracy separately by tracing a sample back to shipped evidence. Derive the optional informal highlights from the approved summaries, retaining the existing selective 3–5 highlight policy.
- Keep historical text out of context even for single-file projects. A script reads just enough to return the latest version and latest section's IDs, supplies that section on demand for overlap/replacement, and inserts or replaces the approved section without the agent reading or rewriting the rest. Handle missing files, preserve unrelated bytes, detect intervening edits, and avoid duplicate sections on retry. Recognize complete version headings only. Informal feature headings also use ##. Preserve skipped files, unrelated staged work and the existing user review flow. Update docs and verify rendered skills across supported agents.

## Separate design decision for growing history

Include a concrete archive design and exercise it on scratch copies. The context fix must work without moving any history. Do not migrate live files as a side effect of this change. Keep single-file behavior for other projects unless they opt in.

Suggested policy for aitasks: keep the newest 10 formal releases in the root files after the initial split. At 15 releases, move the oldest five together into a new immutable range file under changelog/archive/ and return to 10. Use a corresponding informal range file when entries exist. Match by version, never by position (v0.17.4 has no informal entry). Link a browsable index from the file headers outside release sections. Avoid a single ever-growing previous file. Specify a dry run, lossless and repeatable migration, and how readers locate older versions. Evaluate this against a size trigger without ever splitting one release.

Check create_new_release.sh, --check-version, website/new_release_post.sh, .github/workflows/release.yml and install.sh (show_upgrade_changelog). The installer reads a single CHANGELOG.md from the release tarball and must keep showing all intervening releases, including upgrades across archive boundaries. Proposed solution: assemble a full formal CHANGELOG.md in temporary packaging output, without changing the checkout or overwriting a user's project changelog. Preserve version lookups, blog fallback, and release-note extraction.

## Acceptance and verification

- Exercise a realistic 60–90 item fixture with one oversized plan, child IDs, missing notes, exclusions, duplicates, a failed worker, resume and changed inputs. Compare parallel and serial results by ID and category. Demonstrate complete accounting, evidence-backed summaries and bounded coordinator input. Record before/after input size and worker costs.
- Test prepend, replace, overlap filtering, user edits and skipped informal output against large histories. Prove that old sections remain byte-identical and never enter the coordinator prompt. Verify raw-commit and first-release paths.
- For the design, demonstrate the rollover boundary, a skipped informal release, repeatability and reconstruction of the full ordered history in a scratch release package. Include an upgrade crossing the boundary. Record the recommended policy and outstanding migration decisions for separate approval.
