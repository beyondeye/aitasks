---
Task: t2428_fix_shadow_disposition_surfaces_heading_anchor.md
Base branch: main
Output branch: main
---

# t2428 — Fix the stale heading anchor in test_shadow_disposition_surfaces.py

## Context

`tests/test_shadow_disposition_surfaces.py` pairs the website page
`website/content/docs/workflows/shadow-agent.md` with the anchor
`"### Review the implementation"` (SITES, line 73). t2258_11 (3f3727f75) promoted
that section to a `##` heading (now line 38 of the page), so `extract_section`
matches 0 lines and raises its tripwire. Two tests fail at HEAD:
`test_every_site_lists_all_three_dispositions` and
`test_no_site_carries_a_two_value_enumeration` (confirmed: `2 failed, 11 passed`).

The section still carries the disposition sentence the guard looks for:
"They come blocking first, then follow-up, then informational." (step 3 of the
numbered list).

## Approach

Update the anchor to the current heading level. Keep the exact-level match
rather than making it level-agnostic: the "matched N lines, expected exactly 1"
tripwire is the guard's intended way of surfacing a restructured page, and it did
exactly that here. A level change is a structural edit worth a one-line test
update.

`"## Review the implementation"` cannot accidentally match a `###` heading
(`startswith` fails on the third `#`), and `extract_section` derives the end
bound from the matched heading's level (2), so the slice runs to the next `##`
heading (`## Forward or reject the shadow's concerns`) — the right span.

## Steps

1. `tests/test_shadow_disposition_surfaces.py:73` — change
   `(WEBSITE, "### Review the implementation"),` to
   `(WEBSITE, "## Review the implementation"),`.

## Verification

1. `python3 -m pytest -q tests/test_shadow_disposition_surfaces.py` → all 13 pass.
2. Negative control (guard is not vacuous): in a scratch copy, not the shared
   checkout, remove "informational" from the section's disposition sentence and
   run the site check against the copy — `test_every_site_lists_all_three_dispositions`
   must fail for the WEBSITE site. Concretely: copy the page to the scratchpad,
   edit the copy, and run a short Python snippet that imports the test module and
   calls `extract_section(<copy>, "## Review the implementation")`, asserting
   "informational" is absent and the section is non-empty (and that
   `stale_enumerations` reports an offender). No edit to the real docs page.
3. `shellcheck` not applicable (Python-only change).

## Step 9 (Post-Implementation)

Current-branch mode on `main`: commit the test change with
`bug: Fix stale shadow-agent heading anchor in disposition guard (t2428)`
(path-scoped), then archive via the standard Step 9 flow.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.
