---
priority: high
effort: high
depends: []
issue_type: enhancement
status: Done
archived_reason: obsolete
labels: [shadow, aitask_monitormini, concern_format]
gates: [risk_evaluated]
anchor: 1636
created_at: 2026-08-31 16:38
updated_at: 2026-12-29 09:15
completed_at: 2026-12-29 09:15
archival_id: arc_9ca5b3615e607020
---

## Context

**Standalone task, parked from `t1636_5` on 2026-08-31** at the plan checkpoint —
work not started. Topic-anchored to t1636 (shadow concern impact-vector model)
but independent of it: it depends on no t1636 child, and no t1636 child depends
on it.

`review_loop.compose_recheck_prompt` (`.aitask-scripts/monitor/review_loop.py`)
injects "re-run the review sub-procedure end to end" every round, so each round
is a fresh unbounded search; reviews have been observed not to converge after
10 rounds. This task makes recheck rounds DELTA-SCOPED so the loop converges
by construction.

**The prerequisites are already in the tree.** The work this builds on —
t1636_3 (the producers' re-review entry) and t1636_4 (`monitor_shared.py`) —
landed and archived before this was parked, so nothing blocks it. Their records
are `aiplans/archived/p1636/p1636_3_producers_emit_impact_trailer.md` and
`p1636_4_picker_trade_profile_rendering.md`.

The **binding spec** is still the t1636_5 section of the parent plan,
`aiplans/p1636_shadow_concern_impact_vector_model.md` — the highlights below are
a summary, the plan text governs. The implementation plan lives beside this task
and was verified against the tree on 2026-08-31; its "Verification of the
pre-existing plan" section records the corrections found then (line-number drift,
a third scope-bearing surface, the website-docs boundary, and two
simplifications). Line numbers below are deliberately omitted — they rot; the
plan carries current ones.

## The delta contract (from the parent plan — binding)

- Unresolved/regressed prior concerns are RE-EMITTED as ordinary items, body
  opening on status (`Unresolved from round <N-1>: …` / `Regressed: …`) — the
  block is never metadata-only while anything actionable is outstanding
  (`is_metadata_only_block` would certify a false clean otherwise).
- Resolved prior concerns are named in prose, not re-emitted.
- New concerns carry their TRUE rubric disposition — NEVER relabeled for
  control flow ("informational is never a parking slot",
  impl-review-angles.md:238). Convergence comes from SCOPE: a delta round
  hunts only prior-status + new obligation-touching concerns; the scope is
  machine-readable (`| scope: delta` in the round header) and one incidentally
  noticed non-obligation finding is still emitted with its true disposition.
- Clean (delta) = identity-verified round record consulted + all prior
  actionable resolved + scoped search found nothing new. Fail-safe: an
  unavailable/mismatched record forces a FULL review, no `scope: delta`
  token, and never a metadata-only block.

## Key Files to Modify

- `.aitask-scripts/monitor/review_loop.py` — `compose_recheck_prompt` states
  the delta contract and names the record identity (not "end to end").
- `.aitask-scripts/monitor/minimonitor_app.py` (`_write_shadow_prompt`, the fire path) —
  persist the prior-round record at fire time from the authoritative -J
  capture; asyncio subprocess seam with a BOUNDED timeout (a sync helper
  waiting on the registry mutex would freeze the TUI); timeout/LOCK_BUSY →
  fire with no record named (fail-safe full review, never a frozen UI).
  Head-truncated/incomplete capture → NO record written.
- NEW helper (e.g. `.aitask-scripts/aitask_shadow_round_record.sh`) — modeled
  on `aitask_shadow_rejected.sh` INCLUDING its write discipline:
  `lib/registry_lock.sh` mutex around the RMW AND
  `lib/atomic_write.sh` `ait_atomic_render` for the landing write ("Never an
  open-coded mktemp-then-mv", aitask_shadow_rejected.sh:41). Items-only —
  never a fence. Record at `.aitask-shadow/<task_id>/prior_round.md` carries
  `round`, `reviewed_at`, and a digest of the wrap-joined block region:
  IDENTITY-BOUND per the t1448 pair contract (the `BlockMeta` docstring — round
  alone aliases across restarted shadows / second monitors). Reader contract:
  identity-matching record / `NO_RECORD` / anything else (mismatch, malformed)
  = "could not consult". One file + verify-on-read (per-identity files would
  accumulate unboundedly). Wire archival pruning like the rejected store.
- `.aitask-scripts/monitor/concern_parser.py` — `_META_LINE` gains optional
  `| scope: delta`; `BlockMeta.scope: str = ""`. Two-field compatibility
  contract (binding, from the parent plan): legacy headers parse to unchanged
  round/reviewed_at with scope ""; two-arg construction preserved;
  `parse_reviewed_at_epoch` tested on scoped headers (scope group must never
  leak into the timestamp — the strict round-trip would silently return None);
  t1448 key stays the (round, reviewed_at) attribute pair; whole-tuple
  identity documented as NOT backward compatible.
- `.aitask-scripts/monitor/monitor_shared.py` — CENTRALIZED scope-aware
  labeling: one shared `clean_round_msg(meta)` replacing the duplicated
  literals in `monitor_app.py` and `minimonitor_app.py` (scope
  delta → "Clean delta review (round N) — prior concerns resolved, no new
  obligation concerns"); `format_block_meta` gains the scope in
  its suffix so the picker context line carries it. The minimonitor
  auto-offer toast builds its OWN round suffix and does not route through
  `format_block_meta` — it is a third, separate site and needs its own edit.
- Producers (four docs) — the re-review entry adopts the delta contract +
  record reader + fail-safe, two-placement discipline, producer-rule guard.
- `.claude/skills/aitask-shadow/concern-format.md` — document the scope token
  and the round record.

## Verification (binding — from the parent plan's Verification section)

- Helper tests (mirror `tests/test_shadow_rejected.sh`): malformed record;
  truncated/fence-bearing input refused; failed/partial write leaves no record
  (`ait_atomic_render` refusal paths); concurrent writer → LOCK_BUSY (exit 3)
  nothing written; identity fields round-tripped exactly.
- Delivery tests: record written with the identity of the very block parsed;
  prompt names that identity; head-truncated capture writes NO record; helper
  timeout/LOCK_BUSY at fire time still fires with no record named and never
  blocks the event loop (fail-safe path, not an error).
- Surface tests: both apps' metadata-only messages, picker context line, and
  toast each show the scoped wording for a `scope: delta` block.
- The invariant end-to-end: an unavailable/mismatched/missing record forces a
  full review and can NEVER certify a clean round; negative control — a
  producer-doc mutation dropping the fail-safe rule trips the producer guard.
- `bash tests/run_all_python_tests.sh --test-dir tests` — read only the last
  line. `./.aitask-scripts/aitask_skill_verify.sh` for the doc changes.

## Closed as obsolete (2026-12-29)

The user reported that endless review rounds are much less of a problem now, and
confirmed closing this task. The round preamble (t1734), the cost-benefit triage (t2527)
and its automatic sending (t2651) address the same problem without narrowing the review.
A delta-only recheck would also give up the full re-review of every round, which the
review instructions rely on since t1873 ("Rechecks judge afresh").

Given up: cheaper, narrower recheck rounds.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t1873** id=2026-09-24T12:43:52Z.bafbb87f2ee5c19fdada0b5e from=t1873 from_verified=yes at=2026-09-24T12:43:52Z base=2d3376466a74df46d3f195779e988e4e6bffb014 base_branch=main dirty=yes host=omg16
>
> | t1873 (commit d97bc80d8) changed the shadow implementation-review contract that delta-scoped rechecks build on:
> | 
> | - The impl-review "diff" is now the SCOPED composite. `.claude/skills/aitask-shadow/impl-challenge.md` runs `./.aitask-scripts/aitask_shadow_scope.sh <task_id>`, which reports per-part ownership evidence (committed vs dirty parts; staged/unstaged hunks may be split). The shadow then judges which parts are the followed task's. The `--kind diff` snapshot saved each round contains only in-scope and tentative parts/hunks, not every dirty file.
> | - Rechecks judge afresh: every round re-runs the helper and makes a fresh ownership judgement; earlier decisions are context only. A prior concern whose part is now judged foreign or unrelated is named once as "outside t<id>'s scope, not carried" and never re-enters the block.
> | - Tentative-ownership findings are capped at informational and never block.
> | 
> | Implication (advisory): a delta between rounds should be computed over the scoped composite / in-scope parts, not the raw working tree. Otherwise another session's edits reappear as "changed since last round". The contract text is in impl-challenge.md ("Ownership judgement", "Rechecks judge afresh") and round-preamble.md ("Implementation rounds").
