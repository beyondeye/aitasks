---
priority: medium
effort: medium
depends: []
issue_type: feature
status: Implementing
labels: [shadow, minimonitor, board, trails, task_metadata]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
children_to_implement: [t2524_1, t2524_2, t2524_3, t2524_4]
assigned_to: dario-e@beyond-eye.com
created_at: 2026-12-14 10:34
updated_at: 2026-12-17 09:52
---

## Goal

Keep the plain-words description of a task once it has been generated, and show
it wherever the task is looked at, instead of regenerating it or scrolling back
through an agent pane to find it.

## Why

The shadow agent's `>t` shortcut ("the task in plain words",
`.claude/skills/aitask-shadow/task-summarize.md`) is used at the start of most
shadow sessions. Its output lives only in the shadow pane's scrollback: a few
exchanges later the user has to scroll up to the point where `>t` was issued to
read it again. The same plain-words explanation is what the user asks for, one
follow-up task at a time, after a workflow run reports the follow-ups it
created.

## Decisions taken with the user (2026-12-14)

- **Stored per task, reused everywhere.** Copying the text into the per-task
  scratchpad was the first idea and was rejected in favour of a store every
  surface reads.
- **Written on first request, then cached.** The first `>t` (or any other
  producer, e.g. the sitrep follow-up assessment) generates and saves it; later
  requests show the saved text. Not written at task creation.
- **Stored in a separate store, not in the task file** (the task file stays
  short; tools read the store, keyed by task id).
- **Marked stale, refreshed on request.** The saved text records what it was
  based on. When that changed, it is still shown, with an "out of date" mark,
  and is regenerated only when the user (or a sweep) asks. No silent automatic
  regeneration.
- **Shown in:** the minimonitor (for the followed agent's task), the board task
  detail, and the task detail in `ait trails`.

## Points the plan must settle

- **Which store.** Candidates to compare: a committed per-task store that
  follows the task across machines (compare the relations store on its own
  branch, `aidocs/framework/task_relations.md`, and `ait artifact`), versus a
  local git-ignored store like `.aitask-scratchpad/` / `.aitask-shadow/`. The
  text is derived and cheap to regenerate, but "reused everywhere" and board /
  trails display argue for something every surface on the host can read without
  an agent. State the choice and its lifecycle (archival prune, folded tasks,
  child tasks, cross-project id collisions on one tmux server — see the store
  identity note in the header of `aitask_scratchpad_store.sh`).
- **One locked writer.** A helper script owns writes (atomic, validated); the
  skill never writes the file by hand. Readers get a small read verb that
  returns text + freshness.
- **What "based on" means.** `>t` reads the task file and, when found, the plan
  (externalized plan, or a draft plan seen on the capture). Record the inputs
  so staleness can be decided by code: at least the task file content identity
  and the plan identity / "no plan found". A description written before a plan
  existed is stale once a plan exists. A capture-sourced (possibly partial)
  plan must be recorded as such.
- **The "roughly how far along" paragraph** of `>t` goes stale within minutes.
  Decide whether it is excluded from the cached text (generated live each time)
  or stored with its timestamp shown.
- **Shadow `>t` behaviour.** With a fresh cached text: print it and say it is
  the saved one, offer regeneration. With a stale one: show it marked, offer
  regeneration. With none: generate, save, print.
- **Regeneration trigger** from the TUIs: board / trails / minimonitor cannot
  write prose themselves; they display, show the stale mark, and say how to
  refresh (which agent shortcut).
- **Display.** Minimonitor: a key on the followed agent opens the text (check
  `minimonitor_keys.py` and the shortcut-scope registry; read
  `aidocs/framework/tui_conventions.md`). Board task detail and trails task
  detail: shown above the technical task body. Text is agent-written: treat it
  as untrusted when rendering (markup escaping).

## Related

- The sitrep follow-up priority assessment parent task consumes this store: its
  harvest-time assessment writes a plain-words description for each generated
  follow-up through the same writer.
- Skill changes land in the Claude Code version first; follow-up tasks for the
  other code agents as usual. Read `aidocs/framework/shadow_agent.md` before
  editing the shadow skill.

## Acceptance

- After one `>t`, the description is readable from the minimonitor, the board
  task detail and the trails task detail without any agent running.
- Editing the task file, or a plan appearing, marks the saved text out of date
  on every surface; it is not regenerated until asked.
- A second `>t` on an unchanged task prints the saved text.
- The store entry is removed when the task is archived.
