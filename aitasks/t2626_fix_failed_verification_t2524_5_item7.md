---
priority: low
effort: low
depends: [t2524_2]
issue_type: bug
status: Ready
labels: [verification, bug]
anchor: 2524
followup_kind: verification_failure
created_at: 2026-12-23 11:39
updated_at: 2026-12-23 11:40
---

## Failed verification item from t2524_2

> [t2524_2] the live runs under Codex (`e`) and Claude (`E`) described in child 2

### Source

- **Manual-verification task:** `aitasks/t2524/t2524_5_manual_verification_cached_plain_words_task_description.md` (item #7)
- **Origin feature task:** t2524_2
- **Origin archived plan:** `aiplans/archived/p2524/p2524_2_shadow_t_cached_description.md`

### Commits that introduced the failing behavior

- 5b2d1d426 feature: Save the shadow's plain-words description through tested flow verbs (t2524_2)

### Files touched by those commits

- aidocs/framework/plain_words_store.md
- aidocs/framework/shadow_agent.md
- .aitask-scripts/aitask_plain_words.sh
- .aitask-scripts/lib/plain_words_flow.py
- .aitask-scripts/lib/plain_words_store.py
- .claude/skills/aitask-shadow/SKILL.md.j2
- .claude/skills/aitask-shadow/task-summarize.md
- tests/golden/skills/aitask-shadow/SKILL-default-claude.md
- tests/golden/skills/aitask-shadow/SKILL-fast-claude.md
- tests/golden/skills/aitask-shadow/SKILL-remote-claude.md
- tests/test_plain_words_flow.py
- tests/test_skill_render_aitask_shadow.sh
- website/content/docs/skills/aitask-shadow.md
- website/content/docs/workflows/shadow-agent.md

### What failed

Low-severity display bug: in one of two live Codex sessions (gpt6_3_astra), the
shadow's `>tr` answer condensed the helper's `SAY:` status lines and left out
where the description came from, on all three refreshes of that session.

- Expected: "Saved; the next `>t` shows this without writing it again." /
  "Saved description, written <time> from the plan as shown on the followed
  screen." / "It is up to date."
- Actual: "Description refreshed and saved. Up to date as of <time>. The next
  `>t` will reuse it."

A fresh Codex session printed the lines word for word, and so did Claude
(sonnet5_6). Saving, reuse, staleness and refresh were correct throughout. The
same model omitted the plan-source line before (see "Saved text layout" in
t2524_2).

The source matters because "up to date" does not say how complete the basis
was: a saved plan, a draft, a full or partial screen capture, or the task text
alone.

### Likely cause (not proven)

`.claude/skills/aitask-shadow/task-summarize.md` step 7 asks for the saved text
"verbatim", but for the status lines only "the SAY lines, decoded, in order".
Later turns may then copy an earlier shortened answer.

### Proposed fix

Strengthen step 7, along these lines: print every SAY line verbatim after
decoding, in the order returned; never summarize, paraphrase, combine or omit
them; in particular keep the source and freshness sentences. Prompt wording
only: no new infrastructure unless the problem persists after this change.

### Verification

- `./.aitask-scripts/aitask_skill_verify.sh` and
  `bash tests/test_skill_render_aitask_shadow.sh` pass (regenerate goldens if
  the edit affects any).
- Several independent Codex sessions, each with a first `>t` and repeated
  `>tr`: every answer keeps all SAY lines word for word.
