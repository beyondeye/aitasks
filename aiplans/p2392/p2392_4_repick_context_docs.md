---
Task: t2392_4_repick_context_docs.md
Parent Task: aitasks/t2392_repick_with_prior_session_context.md
Sibling Tasks: aitasks/t2392/t2392_1_*.md, aitasks/t2392/t2392_2_*.md, aitasks/t2392/t2392_3_*.md, aitasks/t2392/t2392_5_*.md
Archived Sibling Plans: aiplans/archived/p2392/p2392_*_*.md
Base branch: main
Output branch: main
---

# t2392_4 — Docs for "Re-pick with context"

## Context

Documents the feature t2392_1–3 shipped: the `C` key in `ait frozenagent`,
what the digest is, which re-picks support it, and its privacy and lifetime.

Design reference: `aiplans/p2392_repick_with_prior_session_context.md`.
**Document what shipped, not the plan.**

Read first: `aidocs/framework/documentation_conventions.md`, the configured
doc guide `aitasks/metadata/doc_update_guide.md`, and
`aidocs/framework/docs_screenshots.md`.

## Step 1 — Establish what shipped

1. Read the Final Implementation Notes of the archived plans
   `aiplans/archived/p2392/p2392_1_*.md`, `p2392_2_*.md`, `p2392_3_*.md`.
2. Confirm in the code, and note the answers:
   - the key and its footer label; whether it is `show=False`
     (`frozenagent_app.py` BINDINGS);
   - the refusal messages (`action_repick_context`);
   - `CONTEXT_CONSUMER_KINDS` in `agent_restore.py`;
   - the store path, TTL and staging age (`repick_context.py` constants);
   - the env var name, the helper verbs;
   - the survey line wording (`prior-session-context.md`).
3. Any difference from the parent plan goes into the docs as it shipped.

## Step 2 — Pages

Write for the reader level each page already targets (the doc guide's `depth`
contract). Current state only — no "new", no version history.

### `website/content/docs/workflows/freeze-and-restore-agents.md`
In "Freeze an agent and bring it back", where `R` and `P` are contrasted, add
the third choice:
- what plain Re-pick already recovers (ledger, plan, git) and what it loses;
- when the context re-pick is worth it — give two concrete situations (an
  agent frozen mid-planning after the user answered questions; an agent frozen
  mid-implementation with decisions it had not written down);
- what the user sees: the normal restore result in the viewer, then the
  repicked agent's "Prior session:" line;
- that the agent re-asks prior answers rather than reusing them, and why;
- that it falls back to a plain re-pick when the digest cannot be prepared in
  time.
In "Limits": which re-picks support it and what the refusal says.
In "When something goes wrong": "context was requested but could not be read".

### `website/content/docs/tuis/frozenagent/`
- `reference.md`: the key table row for `C`; the footer description if `C` is
  visible; the refusal messages; a "Configuration" / storage note for the
  handoff directory and `AITASKS_REPICK_CONTEXT_DIR` if that section lists
  overrides.
- `how-to.md`: under "Bring an agent back", a short "with its earlier
  context" variant.
- `_index.md`: one sentence in "Restore, re-pick and drop" linking to the
  how-to.

### `website/content/docs/development/framework-session.md`
"Where the state lives" and "Cleanup rules": the handoff store, that it is
separate from the session store, when it is removed (workflow end, decline,
a launch that provably did not start or was provably removed, expiry), and
that a digest can remain until expiry after an unconfirmed restore.

### `aidocs/framework/agent_session_store.md`
Contributor facts that do not belong on the website:
- why the handoff is not a session-store field (global store, older writers
  drop unknown fields, an unknown `restore_mode` breaks older readers);
- the record + nonce layout and why a leftover cannot block a later attempt;
- the cleanup rule: delete only on positive evidence (`replacement` `none` /
  `removed`), retain on anything uncertain;
- the sweep: detached, self-limited, last action of `restore` / `drop`, never
  before `restore-begin`; unrequested `status` touches nothing;
- the gate reads the launch agent from the launch command's own
  `env AITASK_AGENT_STRING=` prefix;
- the trust boundary and the leak check's limit.
Add a pointer line from `CLAUDE.md`'s "Read … when" list only if an existing
entry covers frozen-agent internals and now needs the new files named — keep
`CLAUDE.md` minimal.

## Step 3 — Screenshots

`grep -n 'screenshot:' website/content/docs/tuis/frozenagent/*.md website/content/docs/workflows/freeze-and-restore-agents.md`.
If a marker's image shows the footer and `C` is visible there, the screenshot
is stale: follow the `aitask-docs-screenshots` skill to regenerate it (real
TUI, sample project, isolated tmux) and apply the reviewed batch. If `C` is
`show=False`, no screenshot changes.

## Step 4 — Links and review

- Use `{{< relref "/docs/..." >}}` for every internal link.
- In `website/`:
  ```bash
  python3 check_links.py --build
  python3 check_screenshots.py
  hugo build --gc --minify
  ```
- Offer `python3 check_link_relevance.py` (a report, not a gate) since links
  were added.
- Run `/aitask-docs-review` on the edited pages and fix what it finds; re-run
  the link check after any late edit.

## Verification
- The three commands above pass.
- Every factual statement on the pages traces to code or to an archived
  sibling plan (Step 1 notes).
- No page says the TUI confirms the digest was read; only the agent's line
  does.

## Step 9 (Post-Implementation)
Archive through the standard Step 9 of task-workflow.
