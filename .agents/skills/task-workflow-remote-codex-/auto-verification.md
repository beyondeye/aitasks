# Auto-Verification Procedure

Automated verification for `manual_verification` tasks. Invoked from
`manual-verification.md` Step 1.5 (whole checklist) and Step 2 (single item,
via the `auto` verb). Supports two strategies:

- **Autonomous** — execute each item inline, picking the verification
  approach on the fly. The plan file is written **at the end** as a
  retroactive record of what was actually run. This is the default the
  Step 1.5 prompt recommends.
- **Pre-built** — design a per-item execution plan up front, write it to
  the plan file, optionally request approval via `EnterPlanMode` /
  `ExitPlanMode`, then execute and append an Execution Log.

## Input context

| Variable | Type | Description |
|----------|------|-------------|
| `task_file` | string | path to the manual_verification task file |
| `task_id` | string | task identifier (e.g. `787` or `571_7`) |
| `is_child` | boolean | whether `task_id` is a child task |
| `parent_id` | string/null | parent number if `is_child`, else null |
| `strategy` | string | `"autonomous"` or `"prebuilt"` |
| `approval_required` | boolean | only meaningful when `strategy == "prebuilt"`; ignored otherwise. `true` → `EnterPlanMode` + `ExitPlanMode` |
| `single_item` | int/null | when set, restrict to that one item index (Step 2 per-item path); null = whole checklist. **Forces `strategy = "autonomous"`** regardless of the caller's value. |
| `active_profile` | object | loaded execution profile |
| `verification_dir` | string/null | set by `manual-verification.md` §0 for a child of an integration parent: the worktree that holds the change. When set, run every check as `( cd "$verification_dir" && … )`, file inspections and TUI launches included. The checklist, plan and follow-up helpers still run from the main checkout. |

## Plan file path

- parent task: `aiplans/p<task_id>_manual_verification_auto.md`
- child task: `aiplans/p<parent_id>/p<task_id>_manual_verification_auto.md`

Metadata header mirrors the parent / child header templates from
`planning.md`'s **Save Plan to External File** section.

## Procedure

### 1. Enumerate target items

```bash
./.aitask-scripts/aitask_verification_parse.sh parse <task_file>
```

If `single_item` is set, filter to that one index. Otherwise keep every
item currently in state `pending` or `defer`.

If no target items remain, return to the caller immediately (no plan file
written).

### 2. Strategy branch

#### 2a. Autonomous (`strategy == "autonomous"`)

For each target item, in order:

1. **Pick a verification approach on the fly.** Heuristics:
   - **File inspection** — text/YAML/JSON the item references → `cat` /
     `grep` / `head` / a Python one-liner.
   - **CLI invocation** — the item names a script, subcommand, or `ait`
     verb → invoke via Bash and check exit code / output.
   - **TUI interaction** — TUIs like `ait brainstorm` / `ait monitor` →
     drive them on a **private tmux server that belongs to this run alone**,
     never the live `-L ait` server and never the user's default server
     (`aidocs/framework/tmux_gateway.md`). A `-L` socket name is per user, not
     per project, so a name built from the task id would collide when two
     projects verify the same task number at once. Take the name from the
     run's scratch dir (below), which `mktemp` makes unique:
     ```bash
     printf 'ait_verify_%s\n' "$(basename "$vdir")" > "$vdir/socket"
     ```
     Shell state does not survive between tool calls, so every later call
     reads it back — `export AITASKS_TMUX_SOCKET="$(cat "$vdir/socket")"` —
     sources `.aitask-scripts/lib/tmux_exec.sh`, and sends every tmux command
     through `ait_tmux` (`new-session -d`, `send-keys`, `capture-pane -p`),
     never raw `tmux`. Target sessions with `ait_tmux_session_target` (exact
     match, not prefix). `tests/lib/tmux_isolation.sh` is the worked pattern
     for an isolated server.
   - **Test data fabrication** — when a verification needs seeded state,
     create scratch files under the run's scratch dir, made **once** per run:
     `vdir="$(mktemp -d "${TMPDIR:-/tmp}/auto_verify_<task_id>_XXXXXX")"`
     (removed at the end, step 4). Never mutate user-owned files in
     `aitasks/` / `aiplans/` other than the checklist itself.
   - **Not automatable** — UX judgement, visual rendering, multi-screen
     flows → mark `defer` with a reason. No execution attempted.

2. **Execute** and capture stdout / stderr / exit-code.

3. **Mark state** (same per-state helpers as the interactive loop):
   - Pass criterion met:
     ```bash
     ./.aitask-scripts/aitask_verification_parse.sh set <task_file> <idx> pass --note "auto: <one-line summary>"
     ```
   - Pass criterion violated — **only on reproducible evidence about the
     behaviour**: the check ran to completion, the item's own criterion was
     evaluated and is violated, and a second run gives the same result. An
     autonomous `fail` files a bug with no human look, so it must not be able
     to mean "my harness could not drive it":
     ```bash
     ./.aitask-scripts/aitask_verification_followup.sh --from <task_id> --item <idx>
     ```
     Parse `FOLLOWUP_CREATED` / `ORIGIN_AMBIGUOUS` / `ERROR` exactly as
     in `manual-verification.md` step 2 Fail branch.
   - Cannot decide / blocked — including every case where the harness, not
     the behaviour, failed (a crash before the item was reached, an empty
     capture, a timeout, a missing fixture) and a result that did not
     reproduce on the second run; name which in the note:
     ```bash
     ./.aitask-scripts/aitask_verification_parse.sh set <task_file> <idx> defer --note "auto: <why blocked>"
     ```

4. **Append to an in-memory execution log** (the actual file write happens
   in step 3 below).

#### 2b. Pre-built (`strategy == "prebuilt"`)

1. Read all target items.
2. Design a per-item plan using the same heuristics as 2a step 1, but
   write nothing yet.
3. Write the plan file (Write tool) with sections:
   - `## Pre-built Auto-Execution Plan` — numbered list, one entry per
     target item: `<idx>. [<expected_state>] <item text>` with indented
     bullets:
     - `- Strategy: <classification>`
     - `- Action: <bash / tmux command>`
     - `- Pass criterion: <how the agent decides Pass>`
     - `- Fail / defer fallback: <what triggers each>`
   - `## Cleanup` — scratch files / tmux sessions to remove afterwards.
4. **Approval gate.** If `approval_required == true`:
   - `EnterPlanMode`.
   - `ExitPlanMode` for user approval (the plan file content is what the
     user reviews).
   - If user rejects → delete the just-written plan file, return to the
     caller without mutating any item state.
5. Execute each item per the approved plan, marking state via the same
   helpers as 2a step 3. After each item, append a `### Item <idx>` block
   under a `## Execution Log` H2 of the plan file (Edit tool, growing the
   file in place).

### 3. Write or finalise the plan file

- **Autonomous path:** Write the plan file (Write tool) now, with sections:
  - Frontmatter header per "Plan file path" above.
  - `## Execution Log` — for each item processed: `### Item <idx>` with:
    - `- Item text: <text>`
    - `- Approach: <classification>`
    - `- Action run: <bash / tmux>`
    - `- Output (trimmed): <captured>`
    - `- Verdict: pass | fail | defer`
  - `## Cleanup` — scratch files / tmux sessions removed (or to remove if
    the next step is interrupted).
- **Pre-built path:** plan file already exists from step 2b; ensure the
  Execution Log appended in step 2b step 5 is complete.

### 4. Cleanup

Kill **only this run's** tmux server, and only when the recorded name is
non-empty and starts with `ait_verify_` — a blank `AITASKS_TMUX_SOCKET` makes
the gateway follow `$TMUX`, which is the user's own server:

```bash
sock="$(cat "$vdir/socket" 2>/dev/null)"
case "$sock" in
  ait_verify_?*) AITASKS_TMUX_SOCKET="$sock" bash -c \
      'source .aitask-scripts/lib/tmux_exec.sh && ait_tmux kill-server' 2>/dev/null || true ;;
esac
rm -rf "$vdir"
```

Match the `## Cleanup` list in the plan file.

### 5. Commit plan file

```bash
./.aitask-scripts/aitask_task_commit.sh -m "ait: Add manual-verification auto-execution plan for t<task_id>" aiplans/<plan_path>
```

`aiplans/<plan_path>` is **required**; parse the output per the **outcome
contract** in `.agents/skills/ait-git-remote-codex-/SKILL.md`.

### 6. Return

Return to `manual-verification.md`:
- Step 1.5 caller → fall through to step 2 (interactive loop); items
  still `pending` / `defer` are handled interactively.
- Step 2 single-item caller (the `auto` verb path) → return to step 2's
  loop top so the checklist re-renders with the new state.
