---
priority: medium
effort: low
depends: []
issue_type: bug
status: Implementing
labels: [sitrep, monitor]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2175
followup_kind: upstream_defect
created_at: 2026-12-07 12:43
updated_at: 2026-12-07 15:01
---

## Origin

Spawned from t2405 during Step 8b review.

## Upstream defect

- `.aitask-scripts/monitor/agent_submit.py:151,156` — `payload_matches` uses
  `display_width` to decide whether a row break in a multi-row draft is a
  display wrap. That width is only an estimate for neighbour-dependent
  sequences: VS16, ZWJ, flags, skin tones, and U+FFA0/U+3164 on other tmux
  builds. A wrong width can accept an unjustified break, so a typed newline is
  read as a wrap. It discards no text, but it is the same width-trust class
  that t2405 closed for the OpenCode box edge.

## Diagnostic context

t2405 measured cell widths against tmux 3.8, printing `a<seq>` in a private
pane and reading `#{cursor_x}`. The results:
- Zero cells: U+FE0E, U+FFA0, U+3164, U+200B, U+200D, U+2060, U+FEFF.
- Two cells: U+115F.
- Widened: VS16 widens the character before it.
- Merged into one 2-cell glyph: a ZWJ family, a flag pair, a keycap and a
  skin-toned emoji.

Three per-character width tables in a row turned out wrong during t2405's
review. The OpenCode box-edge cut (`review_loop._clip_box_row`) therefore now
relies only on widths the reader establishes:
- `review_loop.width_certain`: printable ASCII plus OpenCode's measured glyphs.
- `display_width` stays an estimate. It is delegated to from
  `agent_submit.display_width`.

The wrap checks in `payload_matches` (lines 151 and 156, and `_hyphen_justified`
at 111) still compare estimated widths against `wrap_width` / `content_width`.
They are shared by the sitrep request delivery and the minimonitor shadow
recheck, for Claude Code, Codex CLI and OpenCode.

See the archived plan `aiplans/archived/p2405_*.md`, sections "Second review
round" and "Third review round".

## Suggested fix

Have a row-break check fail closed (`payload_matches` → False) when the row or
the moved piece is not `review_loop.width_certain`. A single-row payload needs
no width and is unaffected. Measure first whether common multi-row requests
(ASCII) keep matching, and add a negative control: a draft with a VS16 emoji
across a break must read as not matching.
