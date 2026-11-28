---
priority: medium
effort: medium
depends: [2353]
issue_type: enhancement
status: Ready
labels: [documentation, website, go_engine, cross_repo]
gates: [risk_evaluated]
file_references: [.claude/skills/aitask-docs-gap/SKILL.md, aidocs/framework/go_engine.md]
premise_baseline: ea8484647a8146a9358a4304966d113543cab2f4 @ 2026-11-28 19:25
created_at: 2026-11-28 19:25
updated_at: 2026-11-28 19:25
---

## Problem

The website lives in aitasks. Most Go engine and Go TUI features are now built
in **aitasks_go**, a private repo, and reach aitasks as one goengines export
commit. No defined process writes website docs for those features.

- **aitasks_go's `docs_updated` gate cannot reach the website.**
  aitasks_go declares the gate in `aitasks/metadata/gates.yaml` (verifier
  `aitask-gate-docs-updated`). Its `aitasks/metadata/doc_update_guide.md`
  never mentions the website, and the gate only sees that repo. When an
  aitasks_go task passes it, at most aitasks_go's own aidocs are updated.
- **`aitask-docs-gap` does not see exported work.**
  `.claude/skills/aitask-docs-gap/SKILL.md` takes its release scope from
  `aitask_changelog.sh --gather` and detects only `(tNN)` / `(tNN_MM)` ids.
  An export is one commit, and its `(tNN)` suffix is an aitasks_go id that
  resolves to an unrelated local task (t2353, defect 1). The real exported
  features never become a docs gap.
- **Only some features have an aitasks-side task that owns their docs.**
  - The testmap docs milestone stayed here as t1860 (M9.4) when the engine
    work moved to aitasks_go (aitasks_go#22_4).
  - t2139 (`ait-tui` install and launcher routing) owns its own docs.
  - t2038 / t2358 (Go monitor server) are aitasks-side.
  - Features built only in aitasks_go have no docs owner. Examples are the
    `ait-taskquery` verbs (aitasks_go#93_x), `ait-monitord` (aitasks_go#47_x)
    and the completion policy (aitasks_go#65_x).

## Relation to t2353

t2353 fixes the **changelog** for exports. It plans:
- public-safe per-task notes kept in aitasks_go and shipped as
  `goengines/EXPORT_CHANGES.md`;
- an `=== EXPORT … ===` record in `--gather`.

It names `aitask-docs-gap` only as blast radius, which means the skill must
*tolerate* the new record. This task makes docs-gap *use* it.

This task depends on t2353, because it consumes the EXPORT record and the notes
format. Coordinate the notes-entry fields with t2353 before it is implemented. A
note was sent to t2353 asking it to add the needs-docs field to its producer-side
format.

## Scope

1. **Ownership rule.** Website docs for a feature built in aitasks_go are written
   **in aitasks**, by an aitasks task, once the export that enables the feature
   has shipped. The reason is the current-state-only rule in
   `aidocs/framework/documentation_conventions.md`: before that point the
   feature does not exist for a reader of the website.
   - Record this rule where docs and export work look:
     - `aidocs/framework/go_engine.md` (*Export mode*);
     - `aidocs/framework/documentation_conventions.md` or
       `aitasks/metadata/doc_update_guide.md`;
     - aitasks_go's `doc_update_guide.md`, through a cross-repo task or note,
       so that aitasks_go's `docs_updated` gate defers website work instead of
       silently skipping it.
   - "Shipped but not enabled" products (for example `ait-tui` today) get docs
     only when the enabling change lands.
2. **Needs-docs signal in the export notes.** Each per-task notes entry carries a
   docs marker: none / needs-docs, optionally with the website page or section it
   affects. Decide who sets it (the aitasks_go task at archival, the export-time
   drafting step, or the operator's review) and keep it public-safe. The
   producer-side half belongs to t2353's companion aitasks_go task.
3. **`aitask-docs-gap` consumes EXPORT records.**
   - Treat each public notes entry that is marked needs-docs as a docs-gap
     candidate, next to the local tasks.
   - Cite the cross-repo id (`aitasks_go#N`) in the created task.
   - Never read private plan content.
   - Report exports that t2353's gather leaves `UNEXPANDED:` as an explicit
     coverage hole, never silently.
   - Step 5-style overlap and duplicate checks must recognise cross-repo ids.
4. **Existing aitasks-side docs tasks.** When docs-gap finds an exported entry
   whose feature already has an aitasks-side docs owner (t1860, t2139, …), point
   at that task (`ait note`) instead of creating a duplicate.
5. **Backfill decision.** Decide what to do with the exports that landed before
   this process (t22, t25). Unexpanded or unreviewed entries should not produce
   docs tasks automatically.

## Follow-ups to suggest (per CLAUDE.md)

Port the `aitask-docs-gap` skill change to `.agents/skills/` (Codex) and
`.opencode/skills/` (OpenCode) as separate tasks.

## Acceptance

- docs-gap run over a fixture repo containing an export commit with a notes file
  lists the needs-docs entries as candidates, and does not mis-attribute the
  export's `(tNN)` suffix to a local task.
- The ownership rule is written in the aitasks docs above, and a matching
  task or note exists in aitasks_go.
