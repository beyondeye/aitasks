# Plan Externalization Procedure (Claude Code only)

This procedure copies the approved plan from Claude Code's **internal plan file** (`~/.claude/plans/<random-name>.md`) to the project's canonical external location in `aiplans/`. It is referenced from:

- `planning.md` Step 6 — proactive externalize right after `ExitPlanMode`.
- `SKILL.md` Step 8 — reactive safety fallback before the plan-file commit.

## Scope

**Run this only if running in Claude Code.** Other supported coding agents (OpenCode, Codex CLI, …) do not have an internal plan-mode file — they write plans directly to `aiplans/`, so there is nothing to externalize. When porting `task-workflow/` to those agent trees, omit this procedure file and its references in `planning.md` / `SKILL.md`.

## Background

Claude Code's `EnterPlanMode` writes the approved plan to `~/.claude/plans/<random-name>.md` (the exact path appears in the plan-mode system reminder you received when entering plan mode). `ExitPlanMode` does **not** copy the plan to `aiplans/` — that is your responsibility, and forgetting to do it causes the plan-file commit in Step 8 to fail with `pathspec 'aiplans/...' did not match any files`.

Prose reminders have historically been insufficient. Per the `feedback_guard_variables` memory, this procedure is expressed as an explicit bash command with structured output parsing, not just a sentence.

## Procedure

Run the externalize helper. **Step 6 (proactive, from `planning.md`) must pass `--force`**; **Step 8 (safety fallback, from `SKILL.md`) must not**. See the "When to use `--force`" note below.

**Both call-sites pass the resolved Step-5 branch context.** A profile path alone cannot describe it: the base branch may have been chosen interactively rather than read from the profile, and whether a worktree was created is a runtime fact.

- `--profile "aitasks/metadata/profiles/<active_profile_filename>"` — **only when `active_profile_filename` is set.** It is null on manual / resume invocations that carry no profile; passing a constructed path then would point at a file that does not exist, and the helper fails closed and aborts externalization. Omit the flag entirely in that case. When present, the helper reads `output_branch`, `base_branch` and `create_worktree` from it with a real YAML parser (so `output_branch: "dev"`, `'dev'` and `dev # comment` all resolve to `dev`), validates every scalar **inside the parser** before it is serialized, and fails closed on a missing, malformed or non-mapping file. Passing a *path* rather than a value keeps a user-authored branch name out of your command line. A profile `base_branch` is used for **both** header fields — it is recorded as `Base branch:` and it is the last-resort merge target.
- `--base-branch-file <path>` — when the base branch was chosen **interactively** rather than taken from the profile. Write the selected name to a scratch file with a **non-shell tool** (the Write tool), then pass the path. Do **not** use `--base-branch "<value>"` for an interactive answer: substituting it into a command line re-creates the injection sink, because git accepts refs like `release$(id -u)` and that expands *before* the helper can validate anything — even inside double quotes. Keep the scratch file until **Step 8** has run — Step 8 reuses the same `<branch-flags>`. Delete it only after Step 8 reaches a terminal result. (A no-op Step 8 tolerates a missing file and still returns `PLAN_EXISTS`, but any call that actually writes the header needs it.) This one flag covers both fields: it is recorded as `Base branch:` **and** becomes the merge target when the profile sets no `output_branch`.
- `--worktree aiwork/<task_name>` — when Step 5 resolved **worktree** mode. **Pass it even though the directory does not exist yet.** The fork is deferred to Step 7 while this call runs in Step 6, so the flag carries Step-5 *intent*; the helper records `Worktree:` from it and never probes the filesystem. Omitting it silently drops the field from the header (the helper warns on stderr when a call makes no worktree claim at all).
- `--no-worktree` — when Step 5 worked on the current branch. Neither `base_branch` nor `output_branch` applies outside worktree mode, since nothing is cut and nothing is merged; both fields are therefore **overwritten with the checked-out branch** — the one the work lands on (the detected primary only on a detached HEAD, where there is no branch to name) — so a stale value from an earlier worktree-mode run cannot survive for a later session to consume, and a resumed session is never pointed at a branch the work never touched. The lines are **not removed** — an absent `Base branch:` is what Re-entry Routing reads as a legacy plan, and Step 7 then confirms the guessed base with the user before cutting. `Worktree:` is the one field this flag genuinely deletes. (`Branch:` follows the same rule as a fresh header: the checked-out branch, omitted when it is the primary; with `--worktree` it is `aitask/<task_name>`.)

- `--integration-parent <N> --integration-worktree shared|own` — when `integration_mode` is set (`integration-child.md`). The pair **replaces** `--base-branch-file`, `--worktree` and `--no-worktree` and cannot be combined with them. The helper reads the branch from the parent's declaration, records it as both branch fields, and adds `Integration parent: t<N>`. `--profile` may still be passed; its branch and worktree keys are ignored.

`--worktree` and `--no-worktree` are **mutually exclusive**, and the helper fails closed on both a conflicting pair and on `--worktree` against a profile whose `create_worktree` is `false`.

If the helper exits non-zero (unsafe branch name, unreadable profile, empty value file), **stop** — do not fall back to a default and do not continue to Step 9.

`--base-branch <name>`, `--output-branch <name>` and `--output-branch-default <name>` remain available for values already known to be shell-safe (e.g. resolved from a profile by other tooling); all are validated identically.

**The splice is per-field opt-in — an invocation that supplies no base never rewrites one.** When the plan source already carries frontmatter, the helper updates only the fields the call actually claimed. `--output-branch`, `--output-branch-default[-file]`, and a `--profile` whose YAML has no `base_branch` all leave an existing `Base branch:` line **untouched** rather than overwriting it with the repository primary — that field is what Re-entry Routing reads to decide where the work is cut from, and a profile without `base_branch` means Step 5 asked the user, not that the base is the primary. To update the field you must say so: `--base-branch[-file]`, a profile that sets `base_branch`, or `--no-worktree`.

Passing these in Step 6 only is **not** sufficient: Step 8 is the one call that builds the header when Step 6 was skipped or returned `NOT_FOUND`, it runs immediately before Step 9 reads the header, and without them the configured branch context would be silently discarded.

Below, `<branch-flags>` stands for the resolution flags established above. Build it once, then reuse it verbatim in **every** invocation — including retries:

- With an active profile: `--profile "aitasks/metadata/profiles/<active_profile_filename>"`
- **Without one** (`active_profile_filename` is null — manual / resume invocations): omit `--profile` entirely. Do **not** construct a path from a null value; the helper fails closed on a missing profile and would abort externalization.
- Add `--base-branch-file <path>` when the base branch was chosen interactively.
- Add `--no-worktree` when Step 5 worked on the current branch.
- Add `--worktree aiwork/<task_name>` when Step 5 resolved worktree mode.
- For an integration child, add `--integration-parent <N> --integration-worktree <mode>` **instead of** the three bullets above.

Current-branch mode **always** includes `--no-worktree` — it is what tells the helper there is no merge target, and it is also what **resets** a stale `Output branch:` left in a plan's frontmatter by an earlier run **to the checked-out branch**. So the minimal set for a no-profile, current-branch invocation is `--no-worktree`, not an empty one. Symmetrically, **worktree mode always includes `--worktree aiwork/<task_name>`**: it is the only thing that puts `Worktree:` in the header, because the deferred fork means the directory is not on disk yet when this call runs. An empty `<branch-flags>` is only correct for a bare backward-compatible helper call that makes no claim about the merge target at all.

Step 6 form (proactive, after `ExitPlanMode`):

```bash
./.aitask-scripts/aitask_plan_externalize.sh <task_id> --force <branch-flags>
```

Step 8 form (safety fallback, idempotent):

```bash
./.aitask-scripts/aitask_plan_externalize.sh <task_id> <branch-flags>
```

If you still remember the exact internal plan path from the plan-mode system reminder, pass it explicitly to skip the auto-scan (combine with `--force` in Step 6 as needed):

```bash
./.aitask-scripts/aitask_plan_externalize.sh <task_id> --internal <path> --force <branch-flags>
```

Concrete example — the shipped `fast.yaml`, which sets `create_worktree: false` and no `base_branch`, so it is a current-branch profile:

```bash
./.aitask-scripts/aitask_plan_externalize.sh 42 --force \
  --profile "aitasks/metadata/profiles/fast.yaml" --no-worktree
```

Concrete example — a worktree profile that sets `output_branch`:

```bash
./.aitask-scripts/aitask_plan_externalize.sh 42 --force \
  --profile "aitasks/metadata/profiles/integration.yaml" \
  --worktree aiwork/t42_add_login
```

Concrete example — a worktree profile that sets `base_branch: develop` and no
`output_branch`. Nothing extra is needed: the profile supplies both fields, so the
header records `Base branch: develop` **and** `Output branch: develop`. The
worktree flag is still required — the profile says a worktree is wanted, but only
this flag says where it will be:

```bash
./.aitask-scripts/aitask_plan_externalize.sh 42 --force \
  --profile "aitasks/metadata/profiles/develop.yaml" \
  --worktree aiwork/t42_add_login
```

Concrete example — a worktree profile with **no** `base_branch`, so Step 5 asked
the user and the answer travels through the file channel. Write the chosen name
into `<scratch-file>` with the Write tool first, and keep it until Step 8 has run:

```bash
./.aitask-scripts/aitask_plan_externalize.sh 42 --force \
  --profile "aitasks/metadata/profiles/integration.yaml" \
  --base-branch-file <scratch-file> \
  --worktree aiwork/t42_add_login
```

Concrete example — no active profile, current branch (minimal `<branch-flags>` is `--no-worktree`):

```bash
./.aitask-scripts/aitask_plan_externalize.sh 42 --force --no-worktree
```

**Parse the output** (exactly one line, exit 0 in all non-argument-error cases):

- `PLAN_EXISTS:<path>` — already externalized (e.g., the Step 8 safety call after a successful Step 6 externalization). No action needed. Only emitted when `--force` is **not** passed.
- `EXTERNALIZED:<external>:<source>` — copied successfully (no existing file was overwritten). Proceed.
- `OVERWRITTEN:<external>:<source>` — existing external plan was replaced with the current internal plan (only possible when `--force` is passed). Treat identically to `EXTERNALIZED` — proceed to commit.
- `MULTIPLE_CANDIDATES:<p1>|<p2>|...` — multiple internal plan files fall within the recent-activity window. Use `AskUserQuestion` to let the user pick the right one (header: "Plan source"), then re-run with `--internal <chosen>`, **preserving `--force` and the full `<branch-flags>` from the original call**. Dropping them on the retry is silent and costly: the retry is the call that actually writes the header, so the configured base branch and merge target would both be replaced by the repository primary — Step 9 would merge to the wrong branch and a resumed session would resolve the wrong fork point — and the `Worktree:` field would vanish entirely, since nothing but `--worktree` produces it. Keep the `--base-branch-file` scratch file in place until the procedure reaches a terminal result (`EXTERNALIZED` / `OVERWRITTEN` / `PLAN_EXISTS` / `NOT_FOUND`), recreating it if it was already removed.
- `NOT_FOUND:<reason>` — handle per reason:
  - `no_internal_files` — no recent internal plan was found. In Step 6, write the plan manually with the Write tool using the naming convention and metadata header in `planning.md`. In Step 8 (safety fallback), warn the user: "No plan file exists in `aiplans/` and no recent internal plan was found. The implementation will be committed without a plan file update." and skip the consolidation/plan-commit sub-steps. Note: when `--force` is combined with this reason, the existing external plan file (if any) is left untouched.
  - `no_internal_dir` — `~/.claude/plans/` is missing. Same handling as `no_internal_files`.
  - `source_not_file` — the `--internal` path is wrong; re-run without it (or correct the path).
  - `no_task_file` — task id could not be resolved to a task filename; check the id and retry.

## When to use `--force`

- **Step 6 (proactive, from `planning.md`):** always pass `--force`. Step 6 runs immediately after `ExitPlanMode`, so the internal plan file is the new source of truth and must replace any pre-existing external plan (e.g., the "Verify plan" path in §6.0, or a child task whose profile sets `plan_preference_child: verify`). Without `--force` the script short-circuits with `PLAN_EXISTS` and the revisions never reach `aiplans/`.
- **Step 8 (safety fallback, from `SKILL.md`):** never pass `--force`. Step 8 is purely reactive — if the plan was already externalized in Step 6, leave it alone. `PLAN_EXISTS` is the expected outcome and is a no-op.

## Commit the externalized plan (Step 6 only)

In Step 6 (proactive call), after a successful `EXTERNALIZED:` or `OVERWRITTEN:` result, commit the plan file separately from code changes (task/plan files use `./ait git`, not plain `git`, per CLAUDE.md):

```bash
# EXTERNALIZED
./.aitask-scripts/aitask_task_commit.sh -m "ait: Add plan for t<task_id>" aiplans/<plan_file>
# OVERWRITTEN
./.aitask-scripts/aitask_task_commit.sh -m "ait: Update plan for t<task_id>" aiplans/<plan_file>
```

Use `Add` when the external file did not exist before this call, and `Update` when `--force` replaced an existing one.

The helper stages the plan file itself (it is untracked on a first externalization) and unstages it again if the commit fails, so there is **no separate `./ait git add`** — and must not be one: an `add` of a path another session already staged replaces their index entry.

`aiplans/<plan_file>` is **required**. Parse the whole output and branch on the exit status per the **outcome contract** in `.agents/skills/ait-git-remote-codex-/SKILL.md` — briefly: 0 committed, 2 nothing committed, 1 failed; and a `SKIPPED:unknown:` line naming a required path is a failure even at exit 0.

Step 8 handles its own plan commit as part of the "Commit changes" branch — do not double-commit.

## Encapsulation note

All `~/.claude/plans/` details — directory location, mtime-based recency filter, metadata-header construction, child-task sibling gathering — live inside `.aitask-scripts/aitask_plan_externalize.sh` (per `feedback_archive_encapsulation`). This procedure file only describes the caller's contract: what to invoke, how to parse the output, and what to do with each result.
