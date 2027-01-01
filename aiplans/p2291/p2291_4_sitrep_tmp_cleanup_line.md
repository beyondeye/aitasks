---
Task: t2291_4_sitrep_tmp_cleanup_line.md
Parent Task: aitasks/t2291_local_only_tmp_cleanup_claude_skill.md
Sibling Tasks: aitasks/t2291/t2291_1_tmp_cleanup_helper.md, aitasks/t2291/t2291_2_tmp_cleanup_skill.md, aitasks/t2291/t2291_3_automatic_tmp_cleanup.md
Archived Sibling Plans: aiplans/archived/p2291/p2291_*_*.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2291_4: the sitrep line

## Context

Needs t2291_1. Shows in sitrep how much space finished sessions still hold, and the command
that frees it. Sitrep only reports: it never deletes a folder or drops an agent.

The steps below are the text the user approved for t2291 on 2027-01-01. The whole design, with
every decision, is in `aiplans/p2291_local_only_tmp_cleanup_claude_skill.md`. "Child N" means
t2291_N.

## What planning found out

- **Test isolation:** `CLAUDE_CONFIG_DIR` does not isolate transcripts, because the
  lookup always adds `$HOME/.claude/projects`. `/tmp` is searched whatever `TMPDIR`
  says, and `test_maintenance_pass.py` runs with the real `HOME`. So a test needs one
  switch that replaces everything at once (child 1, step 8).
- **Cost:** one full evaluation took 11 s. Walking every folder takes 0.7 s of that, and
  the metadata digest below adds no measurable time.

## Files to change

- `.aitask-scripts/sitrep_tui/sitrep_tui_app.py`
- `.claude/skills/aitask-sitrep/SKILL.md.j2`
- `tests/golden/skills/aitask-sitrep/SKILL-default-claude.md`
- `tests/golden/skills/aitask-sitrep/SKILL-fast-claude.md`
- `tests/golden/skills/aitask-sitrep/SKILL-remote-claude.md`
- `aidocs/framework/sitrep.md`
- `website/content/docs/tuis/sitrep/reference.md`
- `website/content/docs/skills/aitask-sitrep.md`
- `tests/test_sitrep_tui_app.py`
- `tests/test_sitrep_skill_contract.sh`

## Implementation

- The TUI status row and the agent's greeting show the `summary` line, for example
  "151 finished folders, 3.8 GiB: `/aitask-tmp-cleanup`". Nothing is shown at zero;
  a failed check, or one blocked by an unidentified agent, says so.
- The TUI reads it off the UI thread, at start and on Refresh only.
- A test pins that the sitrep line and greeting never name the apply script. t2590
  redesigns this surface later, so the change stays this small.

### Also

If t2291_2 has not landed yet, `/aitask-tmp-cleanup` does not exist. Show the figures without
the command, and send t2291_2 a note to add it.

## Verification

- `python3 -m pytest tests/test_sitrep_tui_app.py`, `bash tests/test_sitrep_skill_contract.sh`,
  `bash tests/test_skill_render_aitask_sitrep.sh` and `aitask_skill_verify.sh`.
- Tests read a stubbed `summary` or a test world, never the real folders.
- `python3 check_links.py --build` in `website/`.

Then continue with Step 9 (Post-Implementation) of the task workflow.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- t2590 may redesign this surface and move the line · severity: low (the change is one status part and one greeting line) · → mitigation: none
